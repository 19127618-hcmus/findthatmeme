import hashlib
import json
import sqlite3
import threading
from contextlib import nullcontext
from pathlib import Path

from fastapi import Depends, FastAPI, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import auth, config, db, ranking, tagger, vectors

MAX_FILES_PER_UPLOAD = 30

app = FastAPI(title="FindThatMeme")
conn = db.connect()
# SQLite: một connection dùng chung giữa các thread nên phải khoá. Supabase: dùng pool, mỗi câu lệnh một kết nối riêng.
lock = nullcontext() if config.CLOUD else threading.Lock()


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
                        samesite="lax", secure=config.ON_VERCEL or request.url.scheme == "https")


def _create_user(body: Credentials) -> int:
    err = auth.validate(body.username, body.password)
    if err:
        raise HTTPException(400, err)
    taken = HTTPException(409, "Tên đăng nhập đã có người dùng")
    if conn.execute("SELECT 1 FROM users WHERE lower(username) = lower(?)", (body.username,)).fetchone():
        raise taken
    try:
        return auth.create_user(conn, body.username, body.password)
    except sqlite3.IntegrityError:  # hai người cùng đăng ký một tên vào cùng lúc
        raise taken


@app.post("/api/auth/register")
def register(body: Credentials, request: Request, response: Response):
    if not config.ALLOW_REGISTER:
        raise HTTPException(403, "Đang tạm đóng đăng ký")
    with lock:
        uid = _create_user(body)
        _set_cookie(request, response, auth.create_session(conn, uid))
    return {"id": uid, "username": body.username, "role": "user"}


@app.post("/api/auth/login")
def login(body: Credentials, request: Request, response: Response):
    # Vercel tự ghi đè x-forwarded-for bằng IP thật nên tin được; chạy local thì không dùng header này
    ip = request.headers.get("x-forwarded-for") if config.ON_VERCEL else request.client and request.client.host
    key = f"{ip or '?'}:{body.username.lower()}"
    with lock:
        if auth.login_blocked(conn, key):
            raise HTTPException(429, "Sai quá nhiều lần, thử lại sau 15 phút")
        row = conn.execute("SELECT * FROM users WHERE lower(username) = lower(?)", (body.username,)).fetchone()
        if not row or not auth.verify_password(body.password, row["password_hash"]):
            auth.login_failed(conn, key)
            raise HTTPException(401, "Sai tên đăng nhập hoặc mật khẩu")
        auth.login_ok(conn, key)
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


class PasswordChange(BaseModel):
    old_password: str
    new_password: str


@app.post("/api/auth/password")
def change_password(body: PasswordChange, request: Request, user=Depends(require_user)):
    err = auth.validate_password(body.new_password)
    if err:
        raise HTTPException(400, err)
    if body.new_password == body.old_password:
        raise HTTPException(400, "Mật khẩu mới phải khác mật khẩu hiện tại")
    key = f"password:{user['id']}"
    with lock:
        if auth.login_blocked(conn, key):
            raise HTTPException(429, "Sai quá nhiều lần, thử lại sau 15 phút")
        row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user["id"],)).fetchone()
        if not row or not auth.verify_password(body.old_password, row["password_hash"]):
            auth.login_failed(conn, key)
            raise HTTPException(400, "Mật khẩu hiện tại không đúng")  # không dùng 401: phiên vẫn còn hiệu lực
        auth.login_ok(conn, key)
        auth.change_password(conn, user["id"], body.new_password, request.cookies[auth.COOKIE])
    return {"ok": True}


@app.get("/api/auth/me")
def me(user=Depends(current_user)):
    return user or {}


# ---------- Quản lý người dùng (admin) ----------

class PasswordIn(BaseModel):
    password: str


def member(user_id: int, user=Depends(require_admin)) -> int:
    """Web chỉ quản lý tài khoản thành viên. Tạo, cấp quyền hay đụng tới admin phải làm từ terminal (tools/users.py)."""
    with lock:
        row = conn.execute("SELECT role FROM users WHERE id=?", (user_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Tài khoản này không còn nữa")
    if row["role"] != "user":
        raise HTTPException(403, "Tài khoản admin chỉ quản lý được từ terminal")
    return user_id


@app.get("/api/users")
def list_users(user=Depends(require_admin)):
    with lock:
        return auth.list_users(conn)


@app.post("/api/users")
def add_user(body: Credentials, user=Depends(require_admin)):
    with lock:
        uid = _create_user(body)
    return {"id": uid, "username": body.username, "role": "user"}


@app.put("/api/users/{user_id}/password")
def reset_password(body: PasswordIn, user_id: int = Depends(member)):
    err = auth.validate_password(body.password)
    if err:
        raise HTTPException(400, err)
    with lock:
        auth.change_password(conn, user_id, body.password)
    return {"ok": True}


@app.delete("/api/users/{user_id}")
def delete_user(user_id: int = Depends(member)):
    with lock:
        if not auth.delete_user(conn, user_id):
            raise HTTPException(404, "Tài khoản này không còn nữa")
    return {"ok": True}


@app.get("/api/config")
def public_config():
    return {"max_bytes": config.MAX_BYTES, "allow_register": config.ALLOW_REGISTER,
            "categories": tagger.CATEGORIES}


# ---------- Đăng ảnh ----------

@app.post("/api/memes")
def upload(files: list[UploadFile], force: bool = Form(False), user=Depends(require_user)):
    """force=True: người dùng đã xác nhận ảnh "nghi trùng" không phải trùng (vẫn ghi vào sổ trùng để admin xem lại).
    Trùng y hệt thì luôn chặn. Ảnh mới ở trạng thái "review" cho đến khi Claude phân tích ở máy local."""
    if len(files) > MAX_FILES_PER_UPLOAD:
        raise HTTPException(400, f"Tối đa {MAX_FILES_PER_UPLOAD} ảnh mỗi lần")
    approved = 1 if user["role"] == "admin" else 0
    return [_upload_one(f, force, approved, user) for f in files]


def _brief(meme_id: int) -> dict:
    """Thông tin tối thiểu về ảnh trùng (có thể là ảnh chưa duyệt của người khác)."""
    r = db.row_to_dict(conn.execute("SELECT * FROM memes WHERE id=?", (meme_id,)).fetchone())
    return {"id": r["id"], "url": r["url"], "approved": r["approved"],
            "title": r["title"] if r["approved"] else "(ảnh đang chờ duyệt)"}


def _upload_one(f: UploadFile, force: bool, approved: int, user: dict) -> dict:
    from PIL.Image import DecompressionBombError

    from . import imghash
    ext = Path(f.filename or "").suffix.lower()
    if ext not in config.ALLOWED:
        return {"name": f.filename, "error": "Định dạng không hỗ trợ"}
    data = f.file.read(config.MAX_BYTES + 1)
    if len(data) > config.MAX_BYTES:
        return {"name": f.filename, "error": f"File quá lớn (>{config.MAX_BYTES // 1024 // 1024}MB)"}
    with lock:
        try:
            dup = db.find_duplicates(conn, data)
        except (OSError, ValueError, SyntaxError, DecompressionBombError):  # Pillow không đọc được ảnh
            return {"name": f.filename, "error": "File ảnh bị hỏng hoặc không đọc được"}
        if not dup["exact"] and dup["similar"] and not force:
            return {"name": f.filename, "duplicate": "similar", "matches": [
                {"distance": d, "level": imghash.level(d), "meme": _brief(i)} for i, d in dup["similar"]]}
        if not dup["exact"]:
            try:
                meme_id = db.add_meme(conn, data, ext, dup, f.filename, approved, user["id"])
            except sqlite3.IntegrityError:  # hai người đăng cùng một ảnh cùng lúc
                dup["exact"] = conn.execute("SELECT id FROM memes WHERE sha256=?", (dup["sha256"],)).fetchone()["id"]
        if dup["exact"]:
            return {"name": f.filename, "duplicate": "exact", "matches": [{"distance": 0, "meme": _brief(dup["exact"])}]}
    return {"name": f.filename, "meme": load_meme(meme_id, user)}


# ---------- Xem & tìm kiếm ----------

ADMIN_FILTERS = {
    "approval": "m.approved = 0",                                   # chờ admin duyệt
    "done": "m.status = 'done'",                                    # đã có dữ liệu
    "review": "m.status != 'done'",                                 # chờ Claude phân tích
}


@app.get("/api/memes")
def search(response: Response, q: str = "", category: str = "", review: str = "", mine: str = "", full: str = "",
           limit: int = 60, offset: int = 0, user=Depends(current_user)):
    """Trả về danh sách rút gọn (db.card). Có q: tìm hybrid, lấy ảnh khớp chữ lẫn ảnh gần nghĩa
    (app/vectors.py) rồi xếp theo điểm chung của app/ranking.py; ảnh gần nghĩa kèm "near" = các tag gần nghĩa.
    Câu tìm chưa có vector: trả ngay kết quả khớp chữ kèm header X-Partial, web gọi lại với full=1 để chạy model."""
    limit, offset = max(1, min(limit, 200)), max(0, offset)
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
    found = db.search_sql(conn, q)
    if found:
        with lock:
            rows, partial = vectors.candidates(conn, db.SEARCH_COLUMNS, " AND ".join(where), params, *found, q, full == "1")
        if partial:
            response.headers["X-Partial"] = "1"
        ranked = ranking.search(q, [db.row_to_dict(r) for r in rows])
        return [db.card(m) for m in ranked[offset:offset + limit]]
    # Không có câu tìm: ảnh đã có tag lên trước, ảnh chưa có tag xuống cuối; trong mỗi nhóm mới nhất trước
    with lock:
        rows = conn.execute(f"SELECT {db.CARD_COLUMNS} FROM memes m WHERE {' AND '.join(where)} "
                            "ORDER BY (m.status = 'done') DESC, m.id DESC LIMIT ? OFFSET ?", params + [limit, offset]).fetchall()
    return [db.card(db.row_to_dict(r)) for r in rows]


@app.get("/api/review-counts")
def review_counts(user=Depends(current_user)):
    counts = {"all": "1=1"}
    if user and user["role"] == "admin":
        clause, params = "1=1", []
        counts |= ADMIN_FILTERS
    else:
        clause, params = visible_sql(user)
        if user:  # visible_sql đã gồm mọi ảnh của chính user
            counts |= {"mine": f"m.uploaded_by = {int(user['id'])}",
                       "mine_pending": f"m.uploaded_by = {int(user['id'])} AND m.approved = 0"}
    cols = [f"COUNT(CASE WHEN {w} THEN 1 END) AS \"{k}\"" for k, w in counts.items()]
    if user and user["role"] == "admin":
        cols.append("(SELECT COUNT(*) FROM dup_pairs WHERE status='open') AS dupes")
    with lock:
        return dict(conn.execute(f"SELECT {', '.join(cols)} FROM memes m WHERE {clause}", params).fetchone())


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
        n = conn.execute("UPDATE memes SET user_tags=? WHERE id=?", (json.dumps(tags, ensure_ascii=False), meme_id)).rowcount
        conn.commit()
        if n:
            db.reindex(conn, meme_id)
    return load_meme(meme_id, user)


class LabelsIn(BaseModel):
    title: str
    description: str
    ocr_text: str
    template: str
    category: str
    characters: list[str]
    emotions: list[str]
    keywords_vi: list[str]
    keywords_en: list[str]
    use_cases: list[str]
    nsfw: bool


@app.put("/api/memes/{meme_id}/labels")
def set_labels(meme_id: int, body: LabelsIn, user=Depends(require_admin)):
    """Admin sửa tay toàn bộ nhãn. Ảnh chưa phân tích được coi là đã có dữ liệu (Claude sẽ bỏ qua). Tag thủ công lưu riêng ở /tags."""
    if body.category not in tagger.CATEGORIES:
        raise HTTPException(400, "Danh mục không hợp lệ")
    labels = {k: v.strip() if isinstance(v, str) else v for k, v in body.model_dump().items()}
    with lock:
        row = conn.execute("SELECT language FROM memes WHERE id=?", (meme_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Không tìm thấy meme")
        labels = tagger.normalize(labels | {"language": row["language"]})
        if not labels["title"] or not labels["keywords_vi"]:
            raise HTTPException(400, "Cần có tiêu đề và ít nhất một từ khóa tiếng Việt")
        db.save_analysis(conn, meme_id, labels, by_claude=False)
    return load_meme(meme_id, user)


@app.post("/api/memes/{meme_id}/reanalyze")
def reanalyze(meme_id: int, user=Depends(require_admin)):
    """Đưa ảnh về hàng chờ để lần chạy local sau Claude phân tích lại."""
    with lock:
        conn.execute("UPDATE memes SET status='review', verified=0, verified_at=NULL WHERE id=?", (meme_id,))
        conn.commit()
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
        row = conn.execute("SELECT approved, uploaded_by FROM memes WHERE id=?", (meme_id,)).fetchone()
        if not row:
            raise HTTPException(404)
        if user["role"] != "admin" and not (row["uploaded_by"] == user["id"] and not row["approved"]):
            raise HTTPException(403, "Bạn chỉ có thể xoá ảnh đang chờ duyệt của mình")
        db.delete_meme(conn, meme_id)
    return {"ok": True}


# ---------- Ảnh trùng ----------

class ResolveIn(BaseModel):
    a_id: int
    b_id: int
    keep_id: int | None = None  # None = hai ảnh khác nhau, giữ cả hai


@app.get("/api/duplicates")
def duplicates(user=Depends(require_admin)):
    with lock:
        return db.open_pairs(conn)


@app.post("/api/duplicates/scan")
def scan_duplicates(user=Depends(require_admin)):
    with lock:
        return {"new": db.scan_duplicates(conn)}


@app.post("/api/duplicates/resolve")
def resolve_duplicate(body: ResolveIn, user=Depends(require_admin)):
    pair = {body.a_id, body.b_id}
    if len(pair) != 2 or (body.keep_id is not None and body.keep_id not in pair):
        raise HTTPException(400, "Cặp ảnh không hợp lệ")
    with lock:
        if body.keep_id is None:
            ok = db.mark_different(conn, body.a_id, body.b_id)
        else:
            ok = db.merge_duplicate(conn, body.keep_id, (pair - {body.keep_id}).pop())
    if not ok:
        raise HTTPException(404, "Không tìm thấy cặp ảnh này (có thể đã được xử lý)")
    return {"ok": True}


if not config.ON_VERCEL:  # trên Vercel ảnh được tải thẳng từ Supabase
    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    app.mount("/uploads", StaticFiles(directory=config.UPLOAD_DIR), name="uploads")


# Logo, favicon, icon màn hình chính và ảnh xem trước khi chia sẻ link. HEAD: vài bot chia sẻ hỏi trước khi tải.
BRAND_FILES = {
    "logo.svg": "image/svg+xml", "favicon.ico": "image/x-icon", "apple-touch-icon.png": "image/png",
    "icon-192.png": "image/png", "icon-512.png": "image/png", "og.jpg": "image/jpeg",
    "site.webmanifest": "application/manifest+json",
}
# Font Inter (Google Fonts v21, giấy phép static/fonts/OFL.txt). Trình duyệt giữ 1 năm: đổi font thì phải đổi tên file.
FONT_FILES = [f"fonts/inter-v21-{subset}.woff2" for subset in ("latin", "latin-ext", "vietnamese")]


CDN = "s-maxage=31536000"


def _brand_route(name: str, media_type: str, cache: str = "max-age=86400") -> None:
    @app.api_route(f"/{name}", methods=["GET", "HEAD"], include_in_schema=False)
    def brand_file():
        return FileResponse(config.ROOT / "static" / name, media_type=media_type,
                            headers={"Cache-Control": f"public, {cache}, {CDN}"})


for _name, _type in BRAND_FILES.items():
    _brand_route(_name, _type)
for _name in FONT_FILES:
    _brand_route(_name, "font/woff2", "max-age=31536000, immutable")


# ETag theo nội dung: ngày sửa file trên Vercel luôn là một hằng số, dùng ETag mặc định thì hai bản cùng cỡ bị coi là một
INDEX = config.ROOT / "static" / "index.html"
INDEX_ETAG = f'"{hashlib.sha256(INDEX.read_bytes()).hexdigest()[:32]}"' if config.ON_VERCEL else None


@app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
def index():
    # Trình duyệt luôn hỏi lại để bản deploy mới hiện ngay; CDN của Vercel giữ sẵn (tự xoá khi deploy) nên khỏi đánh thức Python
    headers = {"Cache-Control": f"public, max-age=0, must-revalidate, {CDN}"}
    return FileResponse(INDEX, headers=headers | ({"ETag": INDEX_ETAG} if INDEX_ETAG else {}))
