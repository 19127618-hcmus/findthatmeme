import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import Depends, FastAPI, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import auth, db, imghash, tagger

ROOT = Path(__file__).resolve().parent.parent
UPLOAD_DIR = ROOT / "data" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
ALLOWED = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
MAX_BYTES = 20 * 1024 * 1024
MAX_FILES_PER_UPLOAD = 30
tagger._load_env()  # nạp .env ngay khi khởi động (ALLOW_REGISTER...)
ALLOW_REGISTER = os.environ.get("ALLOW_REGISTER", "1") != "0"

app = FastAPI(title="Meme Library")
conn = db.connect()
auth.init(conn)
lock = threading.Lock()  # một connection SQLite dùng chung giữa các thread
pool = ThreadPoolExecutor(max_workers=4)
limiter = auth.LoginLimiter()


# ---------- Phân quyền ----------

def current_user(request: Request) -> dict | None:
    with lock:
        return auth.user_from_token(conn, request.cookies.get(auth.COOKIE))


def require_user(user=Depends(current_user)) -> dict:
    if not user:
        raise HTTPException(401, "Cần đăng nhập")
    return user


def require_admin(user=Depends(current_user)) -> dict:
    if not user or user["role"] != "admin":
        raise HTTPException(403, "Chỉ admin mới được làm việc này")
    return user


def visible_sql(user: dict | None) -> tuple[str, list]:
    """Admin thấy tất cả. Công khai = đã duyệt VÀ đã có tag (status done).
    User thấy ảnh công khai + ảnh của chính mình (để theo dõi ảnh đang chờ)."""
    public = "(m.approved = 1 AND m.status = 'done')"
    if user and user["role"] == "admin":
        return "1=1", []
    if user:
        return f"({public} OR m.uploaded_by = ?)", [user["id"]]
    return public, []


def load_meme(meme_id: int, user: dict | None) -> dict:
    clause, params = visible_sql(user)
    with lock:
        row = conn.execute(f"SELECT m.*, u.username AS uploader FROM memes m LEFT JOIN users u ON u.id = m.uploaded_by "
                           f"WHERE m.id = ? AND {clause}", [meme_id] + params).fetchone()
    if not row:
        raise HTTPException(404, "Không tìm thấy meme")
    return db.row_to_dict(row)


# ---------- Tài khoản ----------

class Credentials(BaseModel):
    username: str
    password: str


def _set_cookie(request: Request, response: Response, token: str) -> None:
    response.set_cookie(auth.COOKIE, token, max_age=auth.SESSION_DAYS * 86400, httponly=True,
                        samesite="lax", secure=request.url.scheme == "https")


@app.post("/api/auth/register")
def register(body: Credentials, request: Request, response: Response):
    if not ALLOW_REGISTER:
        raise HTTPException(403, "Đang tạm đóng đăng ký")
    err = auth.validate(body.username, body.password)
    if err:
        raise HTTPException(400, err)
    with lock:
        if conn.execute("SELECT 1 FROM users WHERE username = ?", (body.username,)).fetchone():
            raise HTTPException(409, "Tên đăng nhập đã có người dùng")
        uid = auth.create_user(conn, body.username, body.password)
        _set_cookie(request, response, auth.create_session(conn, uid))
    return {"id": uid, "username": body.username, "role": "user"}


@app.post("/api/auth/login")
def login(body: Credentials, request: Request, response: Response):
    key = f"{request.client.host if request.client else '?'}:{body.username.lower()}"
    if limiter.blocked(key):
        raise HTTPException(429, "Sai quá nhiều lần, thử lại sau 15 phút")
    with lock:
        row = conn.execute("SELECT * FROM users WHERE username = ?", (body.username,)).fetchone()
        if not row or not auth.verify_password(body.password, row["password_hash"]):
            limiter.fail(key)
            raise HTTPException(401, "Sai tên đăng nhập hoặc mật khẩu")
        limiter.reset(key)
        _set_cookie(request, response, auth.create_session(conn, row["id"]))
    return {"id": row["id"], "username": row["username"], "role": row["role"]}


@app.post("/api/auth/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get(auth.COOKIE)
    if token:
        with lock:
            auth.delete_session(conn, token)
    response.delete_cookie(auth.COOKIE)
    return {"ok": True}


@app.get("/api/auth/me")
def me(user=Depends(current_user)):
    return user or {}


# ---------- Gắn tag tự động ----------

def run_tagging(meme_id: int) -> None:
    with lock:
        row = conn.execute("SELECT filename FROM memes WHERE id=?", (meme_id,)).fetchone()
    if not row:
        return
    try:
        result = tagger.analyze(str(UPLOAD_DIR / row["filename"]))
        with lock:
            if conn.execute("SELECT 1 FROM memes WHERE id=?", (meme_id,)).fetchone():  # có thể đã bị từ chối
                db.save_analysis(conn, meme_id, result)
    except Exception as e:  # lưu lỗi để admin bấm "phân tích lại"
        with lock:
            conn.execute("UPDATE memes SET status='error', error=? WHERE id=?", (str(e), meme_id))
            conn.commit()


@app.on_event("startup")
def resume_pending() -> None:
    with lock:
        db.backfill_hashes(conn, UPLOAD_DIR)
        db.backfill_sizes(conn, UPLOAD_DIR)
    for r in conn.execute("SELECT id FROM memes WHERE status='pending'").fetchall():
        pool.submit(run_tagging, r["id"])


# ---------- Đăng ảnh ----------

@app.post("/api/memes")
async def upload(files: list[UploadFile], force: bool = Form(False), user=Depends(require_user)):
    """force=True: người dùng đã xác nhận ảnh "nghi trùng" không phải trùng. Trùng y hệt thì luôn chặn.
    Ảnh của admin hiện công khai ngay; ảnh của user chờ admin duyệt."""
    if len(files) > MAX_FILES_PER_UPLOAD:
        raise HTTPException(400, f"Tối đa {MAX_FILES_PER_UPLOAD} ảnh mỗi lần")
    approved = 1 if user["role"] == "admin" else 0
    out = []
    for f in files:
        ext = Path(f.filename or "").suffix.lower()
        if ext not in ALLOWED:
            out.append({"name": f.filename, "error": "Định dạng không hỗ trợ"})
            continue
        data = await f.read()
        if len(data) > MAX_BYTES:
            out.append({"name": f.filename, "error": "File quá lớn (>20MB)"})
            continue
        with lock:
            try:
                dup = db.find_duplicates(conn, data)
            except Exception:
                out.append({"name": f.filename, "error": "File ảnh bị hỏng hoặc không đọc được"})
                continue

            def brief(i):  # chỉ trả thông tin tối thiểu về ảnh trùng (có thể là ảnh chưa duyệt của người khác)
                r = conn.execute("SELECT id, filename, title, approved FROM memes WHERE id=?", (i,)).fetchone()
                return {"id": r["id"], "filename": r["filename"],
                        "title": r["title"] if r["approved"] else "(ảnh đang chờ duyệt)", "approved": bool(r["approved"])}

            if dup["exact"]:
                out.append({"name": f.filename, "duplicate": "exact", "matches": [{"distance": 0, "meme": brief(dup["exact"])}]})
                continue
            if dup["similar"] and not force:
                out.append({"name": f.filename, "duplicate": "similar", "matches": [
                    {"distance": d, "level": "trùng" if d <= imghash.DUP_MAX else "nghi trùng", "meme": brief(i)}
                    for i, d in dup["similar"]]})
                continue
            filename = f"{dup['sha256'][:16]}{ext}"
            (UPLOAD_DIR / filename).write_bytes(data)
            w, h = db.image_size(UPLOAD_DIR / filename)
            cur = conn.execute(
                "INSERT INTO memes(filename, sha256, phash, dhash, original_name, approved, uploaded_by, width, height)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (filename, dup["sha256"], *dup["hashes"], f.filename, approved, user["id"], w, h))
            conn.commit()
            meme_id = cur.lastrowid
        pool.submit(run_tagging, meme_id)
        out.append({"name": f.filename, "meme": load_meme(meme_id, user)})
    return out


# ---------- Xem & tìm kiếm ----------

ADMIN_FILTERS = {
    "approval": "m.approved = 0",                                   # chờ admin duyệt
    "verified": "m.verified = 1",
    "auto": "m.verified = 0 AND m.status = 'done'",                 # model tự gắn, chưa kiểm tra
    "review": "m.verified = 0 AND m.status != 'done'",              # chờ Claude / đang chạy / lỗi
}


@app.get("/api/memes")
def search(q: str = "", category: str = "", review: str = "", mine: str = "",
           limit: int = 60, offset: int = 0, user=Depends(current_user)):
    limit = max(1, min(limit, 200))
    clause, params = visible_sql(user)
    where = [clause]
    if category:
        where.append("m.category = ?")
        params.append(category)
    if review in ADMIN_FILTERS and user and user["role"] == "admin":
        where.append(ADMIN_FILTERS[review])
    if mine in ("1", "true") and user:
        where.append("m.uploaded_by = ?")
        params.append(user["id"])
    fts = db.build_fts_query(q) if q.strip() else ""
    if fts:
        # bm25: trọng số cao cho template/keywords/ocr, thấp cho description
        sql = ("SELECT m.* FROM memes_fts f JOIN memes m ON m.id = f.rowid WHERE memes_fts MATCH ? AND "
               + " AND ".join(where) + " ORDER BY bm25(memes_fts, 3, 1, 4, 5, 2, 4, 2, 5, 2) LIMIT ? OFFSET ?")
        params = [fts] + params
    else:
        # Ảnh đã có tag lên trước, ảnh chưa có tag xuống cuối; trong mỗi nhóm mới nhất trước
        sql = ("SELECT m.* FROM memes m WHERE " + " AND ".join(where)
               + " ORDER BY (m.status = 'done') DESC, m.id DESC LIMIT ? OFFSET ?")
    with lock:
        rows = conn.execute(sql, params + [limit, offset]).fetchall()
    return [db.row_to_dict(r) for r in rows]


@app.get("/api/review-counts")
def review_counts(user=Depends(current_user)):
    with lock:
        if user and user["role"] == "admin":
            return {k: conn.execute(f"SELECT COUNT(*) FROM memes m WHERE {w}").fetchone()[0]
                    for k, w in ADMIN_FILTERS.items()} | {"all": conn.execute("SELECT COUNT(*) FROM memes").fetchone()[0]}
        clause, params = visible_sql(user)
        out = {"all": conn.execute(f"SELECT COUNT(*) FROM memes m WHERE {clause}", params).fetchone()[0]}
        if user:
            out["mine"] = conn.execute("SELECT COUNT(*) FROM memes WHERE uploaded_by = ?", (user["id"],)).fetchone()[0]
            out["mine_pending"] = conn.execute("SELECT COUNT(*) FROM memes WHERE uploaded_by = ? AND approved = 0",
                                               (user["id"],)).fetchone()[0]
        return out


@app.get("/api/memes/{meme_id}")
def get_meme(meme_id: int, user=Depends(current_user)):
    return load_meme(meme_id, user)


@app.get("/api/categories")
def categories(user=Depends(current_user)):
    clause, params = visible_sql(user)
    with lock:
        rows = conn.execute(f"SELECT category, COUNT(*) n FROM memes m WHERE category IS NOT NULL AND {clause} "
                            "GROUP BY category ORDER BY n DESC", params).fetchall()
    return [{"name": r["category"], "count": r["n"]} for r in rows]


# ---------- Quản trị ----------

class TagsIn(BaseModel):
    user_tags: list[str]


@app.put("/api/memes/{meme_id}/tags")
def set_tags(meme_id: int, body: TagsIn, user=Depends(require_admin)):
    tags = sorted({t.strip().lower() for t in body.user_tags if t.strip()})
    with lock:
        conn.execute("UPDATE memes SET user_tags=? WHERE id=?", (json.dumps(tags, ensure_ascii=False), meme_id))
        conn.commit()
        db.reindex(conn, meme_id)
    return load_meme(meme_id, user)


@app.post("/api/memes/{meme_id}/reanalyze")
def reanalyze(meme_id: int, user=Depends(require_admin)):
    with lock:
        conn.execute("UPDATE memes SET status='pending', error=NULL WHERE id=?", (meme_id,))
        conn.commit()
    pool.submit(run_tagging, meme_id)
    return load_meme(meme_id, user)


@app.post("/api/memes/{meme_id}/approve")
def approve(meme_id: int, user=Depends(require_admin)):
    with lock:
        conn.execute("UPDATE memes SET approved = 1 WHERE id = ?", (meme_id,))
        conn.commit()
    return load_meme(meme_id, user)


@app.delete("/api/memes/{meme_id}")
def delete_meme(meme_id: int, user=Depends(require_user)):
    """Admin xoá/từ chối bất kỳ ảnh nào; user chỉ rút lại ảnh chờ duyệt của chính mình."""
    with lock:
        row = conn.execute("SELECT filename, approved, uploaded_by FROM memes WHERE id=?", (meme_id,)).fetchone()
        if not row:
            raise HTTPException(404)
        if user["role"] != "admin" and not (row["uploaded_by"] == user["id"] and not row["approved"]):
            raise HTTPException(403, "Bạn chỉ có thể xoá ảnh đang chờ duyệt của mình")
        conn.execute("DELETE FROM memes WHERE id=?", (meme_id,))
        conn.execute("DELETE FROM memes_fts WHERE rowid=?", (meme_id,))
        conn.commit()
    (UPLOAD_DIR / row["filename"]).unlink(missing_ok=True)
    return {"ok": True}


app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")
