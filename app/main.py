import base64
import hashlib
import html as htmllib
import json
import re
import sqlite3
import threading
from contextlib import nullcontext
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Form, HTTPException, Request, Response, UploadFile
from fastapi import Path as UrlPath
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import auth, config, db, mp4, ranking, storage, suggest, tagger, vectors

MAX_FILES_PER_UPLOAD = 30

app = FastAPI(title="FindThatMeme", docs_url=None, redoc_url=None, openapi_url=None)  # không công khai bản đồ API
conn = db.connect()
# SQLite: một connection dùng chung giữa các thread nên phải khoá. Supabase: dùng pool, mỗi câu lệnh một kết nối riêng.
lock = nullcontext() if config.CLOUD else threading.Lock()


# Số lớn hơn thì DB báo lỗi 500
Id = Annotated[int, Field(ge=1, le=2**53)]
UrlId = Annotated[int, UrlPath(ge=1, le=2**53)]

# ---------- Header bảo mật ----------

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    # Trang chủ có CSP riêng (page_csp). Còn lại là JSON, ảnh, font: không được chạy gì cả
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'",
}


@app.middleware("http")
async def security(request: Request, call_next):
    # Trang khác không được gửi lệnh thay người dùng (CSRF), thêm một lớp ngoài cookie SameSite
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("sec-fetch-site") in ("cross-site", "same-site"):
        response = JSONResponse({"detail": "Yêu cầu từ trang khác bị chặn"}, 403)
    else:
        response = await call_next(request)
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "private, no-cache")
    return response


@app.exception_handler(RequestValidationError)
def bad_request(request: Request, error: RequestValidationError):
    """Mặc định FastAPI chép lại nguyên dữ liệu người gửi vào câu trả lời: lộ mật khẩu vừa gõ, và lỗi 500 nếu có ký tự hỏng."""
    return JSONResponse({"detail": "Dữ liệu gửi lên không hợp lệ"}, 422)


def client_ip(request: Request) -> str:
    # Vercel tự ghi đè x-forwarded-for bằng IP thật nên tin được; chạy local thì không dùng header này
    return auth.ip_key(request.headers.get("x-forwarded-for") if config.ON_VERCEL else request.client and request.client.host)


def limit(what: str, who, message: str = "Bạn thao tác quá nhiều, thử lại sau ít phút") -> None:
    if not auth.allow(conn, what, who):
        raise HTTPException(429, message)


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
        row = conn.execute(f"SELECT m.*, u.username AS uploader, {db.saved_sql(user)} FROM memes m LEFT JOIN users u ON u.id = m.uploaded_by "
                           f"WHERE m.id = ? AND {clause}", [meme_id] + params).fetchone()
    if not row:
        raise HTTPException(404, "Không tìm thấy meme")
    m = db.row_to_dict(row)
    m["saved"] = bool(m["saved"])
    if not (user and (user["role"] == "admin" or m["uploaded_by"] == user["id"])):  # ai đăng, tên file gốc là chuyện riêng
        for k in ("uploaded_by", "uploader", "original_name", "error"):
            m.pop(k, None)
    return m


# ---------- Tài khoản ----------

# Chặn chuỗi dài hàng MB trước khi băm hay ghi DB; độ dài hợp lệ thì auth.validate báo bằng tiếng Việt
Text = Annotated[str, Field(max_length=1000)]


class Credentials(BaseModel):
    username: Text
    password: Text


def _set_cookie(request: Request, response: Response, token: str) -> None:
    response.set_cookie(auth.COOKIE, token, max_age=auth.SESSION_DAYS * 86400, httponly=True,
                        samesite="lax", secure=config.ON_VERCEL or request.url.scheme == "https")


TAKEN = "Tên đăng nhập đã có người dùng"


def _check_free(username: str) -> None:
    if conn.execute("SELECT 1 FROM users WHERE lower(username) = lower(?)", (username,)).fetchone():
        raise HTTPException(409, TAKEN)


def _create_user(body: Credentials) -> int:
    err = auth.validate(body.username, body.password)
    if err:
        raise HTTPException(400, err)
    _check_free(body.username)
    try:
        return auth.create_user(conn, body.username, body.password)
    except sqlite3.IntegrityError:  # hai người cùng đăng ký một tên vào cùng lúc
        raise HTTPException(409, TAKEN)


@app.post("/api/auth/register")
def register(body: Credentials, request: Request, response: Response):
    if not config.ALLOW_REGISTER:
        raise HTTPException(403, "Đang tạm đóng đăng ký")
    ip, message = client_ip(request), "Tạo quá nhiều tài khoản, thử lại sau một giờ"
    with lock:
        limit("register-try", ip, message)
        err = auth.validate(body.username, body.password)
        if err:
            raise HTTPException(400, err)
        _check_free(body.username)
        limit("register", ip, message)
        uid = _create_user(body)
        _set_cookie(request, response, auth.create_session(conn, uid))
    return {"id": uid, "username": body.username, "role": "user"}


TOO_MANY = "Sai quá nhiều lần, thử lại sau 15 phút"


@app.post("/api/auth/login")
def login(body: Credentials, request: Request, response: Response):
    ip = client_ip(request)
    who = f"{ip}:{body.username.lower()[:64]}"
    with lock:
        limit("login-ip", ip, TOO_MANY)
        limit("login", who, TOO_MANY)
        row = auth.check_login(conn, body.username, body.password)
        if not row:
            raise HTTPException(401, "Sai tên đăng nhập hoặc mật khẩu")
        auth.reset_limit(conn, "login", who)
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
    old_password: Text
    new_password: Text


@app.post("/api/auth/password")
def change_password(body: PasswordChange, request: Request, user=Depends(require_user)):
    err = auth.validate_password(body.new_password)
    if err:
        raise HTTPException(400, err)
    if body.new_password == body.old_password:
        raise HTTPException(400, "Mật khẩu mới phải khác mật khẩu hiện tại")
    with lock:
        limit("password", user["id"], TOO_MANY)
        row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user["id"],)).fetchone()
        if not row or not auth.verify_password(body.old_password, row["password_hash"]):
            raise HTTPException(400, "Mật khẩu hiện tại không đúng")  # không dùng 401: phiên vẫn còn hiệu lực
        auth.reset_limit(conn, "password", user["id"])
        auth.change_password(conn, user["id"], body.new_password, request.cookies[auth.COOKIE])
    return {"ok": True}


@app.get("/api/auth/me")
def me(user=Depends(current_user)):
    return user or {}


# ---------- Quản lý người dùng (admin) ----------

class PasswordIn(BaseModel):
    password: Text


def member(user_id: UrlId, user=Depends(require_admin)) -> int:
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
def upload(files: list[UploadFile], force: bool = Form(False), poster: UploadFile | None = None, user=Depends(require_user)):
    """force=True: người dùng đã xác nhận ảnh "nghi trùng" không phải trùng (vẫn ghi vào sổ trùng để admin xem lại).
    Trùng y hệt thì luôn chặn. Ảnh mới ở trạng thái "review" cho đến khi Claude phân tích ở máy local.
    Video gửi từng cái một, kèm poster = ảnh khung hình chính giữa do trình duyệt chụp (Vercel không có ffmpeg)."""
    if len(files) > MAX_FILES_PER_UPLOAD:
        raise HTTPException(400, f"Tối đa {MAX_FILES_PER_UPLOAD} ảnh mỗi lần")
    approved = 1 if user["role"] == "admin" else 0
    if not approved:
        with lock:
            pending = conn.execute("SELECT COUNT(*) n FROM memes WHERE uploaded_by=? AND approved=0", (user["id"],)).fetchone()["n"]
        if pending + len(files) > auth.MAX_PENDING:
            raise HTTPException(429, f"Bạn đang có {pending} ảnh chờ duyệt, chờ admin duyệt bớt rồi đăng tiếp")
    if poster and len(files) > 1:
        raise HTTPException(400, "Mỗi lần chỉ đăng được một video")
    return [_upload_one(f, force, approved, user, poster) for f in files]


def _brief(meme_id: int, user: dict) -> dict:
    """Thông tin tối thiểu về ảnh trùng. Ảnh người này chưa được xem (chờ duyệt, của người khác) thì không kèm URL."""
    r = db.row_to_dict(conn.execute("SELECT * FROM memes WHERE id=?", (meme_id,)).fetchone())
    public = r["approved"] and r["status"] == "done"
    seen = public or user["role"] == "admin" or r["uploaded_by"] == user["id"]
    return {"id": r["id"], "url": r["url"] if seen else None, "thumb": r["thumb"] if seen else None, "duration": r["duration"], "approved": r["approved"],
            "title": r["title"] if public else "(ảnh đang chờ duyệt)"}


MAX_POSTER = 1024 * 1024


def _upload_one(f: UploadFile, force: bool, approved: int, user: dict, poster: UploadFile | None) -> dict:
    from PIL.Image import DecompressionBombError

    from . import imghash
    ext = Path(f.filename or "").suffix.lower()
    video = ext in config.VIDEO
    if not video and ext not in config.ALLOWED:
        return {"name": f.filename, "error": "Định dạng không hỗ trợ"}
    cover = poster.file.read(MAX_POSTER + 1) if video and poster else None
    if video and not 0 < len(cover or b"") <= MAX_POSTER:
        return {"name": f.filename, "error": "Trình duyệt không chụp được ảnh bìa của video này"}
    data = f.file.read(config.MAX_BYTES + 1)
    if len(data) > config.MAX_BYTES:
        return {"name": f.filename, "error": f"File quá lớn (>{config.MAX_BYTES // 1024 // 1024}MB)"}
    name = re.sub(r"[\x00-\x1f\x7f]", "", f.filename)[-200:]
    with lock:
        if user["role"] != "admin" and not auth.allow(conn, "upload", user["id"]):
            return {"name": f.filename, "error": "Bạn đăng quá nhiều ảnh, thử lại sau một giờ"}
        try:
            dup = db.find_duplicates(conn, data, cover)
        except mp4.VideoError as e:
            return {"name": f.filename, "error": str(e)}
        except (OSError, ValueError, SyntaxError, DecompressionBombError):  # Pillow không đọc được ảnh
            return {"name": f.filename, "error": "File ảnh bị hỏng hoặc không đọc được"}
        if not dup["exact"] and dup["similar"] and not force:
            return {"name": f.filename, "duplicate": "similar", "matches": [
                {"distance": d, "level": imghash.level(d), "meme": _brief(i, user)} for i, d in dup["similar"]]}
        if not dup["exact"]:
            try:
                meme_id = db.add_meme(conn, dup, name, approved, user["id"])
            except sqlite3.IntegrityError:  # hai người đăng cùng một ảnh cùng lúc
                dup["exact"] = conn.execute("SELECT id FROM memes WHERE sha256=?", (dup["sha256"],)).fetchone()["id"]
        if dup["exact"]:
            return {"name": f.filename, "duplicate": "exact", "matches": [{"distance": 0, "meme": _brief(dup["exact"], user)}]}
    return {"name": f.filename, "meme": load_meme(meme_id, user)}


# ---------- Xem & tìm kiếm ----------

ADMIN_FILTERS = {
    "approval": "m.approved = 0",                                   # chờ admin duyệt
    "done": "m.status = 'done'",                                    # đã có dữ liệu
    "review": "m.status != 'done'",                                 # chờ Claude phân tích
}


FIRST_PAGE = 60  # bằng PAGE trong static/index.html
# Bộ lọc theo loại file, nằm chung hàng với danh mục (tên không được trùng tagger.CATEGORIES).
# Mẫu LIKE phải đi qua tham số: ký tự % viết thẳng trong SQL sẽ hỏng trên Postgres
KINDS = {"GIF": "%.gif", "Video": "%.mp4"}
MAX_QUERY = 200  # ký tự; câu dài hơn chỉ tốn CPU, model cũng chỉ đọc 64 token


@app.get("/api/memes")
def search(request: Request, response: Response, q: str = "", category: str = "", review: str = "", mine: str = "", saved: str = "", full: str = "",
           limit: int = 60, offset: int = 0, user=Depends(current_user)):
    """Trả về danh sách rút gọn (db.card). Có q: tìm hybrid, lấy ảnh khớp chữ lẫn ảnh gần nghĩa
    (app/vectors.py) rồi xếp theo điểm chung của app/ranking.py; ảnh gần nghĩa kèm "near" = các tag gần nghĩa.
    Câu tìm chưa có vector: trả ngay kết quả khớp chữ kèm header X-Partial, web gọi lại với full=1 để chạy model."""
    limit, offset = max(1, min(limit, 200)), max(0, min(offset, 100_000))
    q = q[:MAX_QUERY]
    if category and category not in tagger.CATEGORIES and category not in KINDS:
        return []
    clause, params = visible_sql(user)
    where = [clause]
    if category:
        where.append("m.filename LIKE ?" if category in KINDS else "m.category = ?")
        params.append(KINDS.get(category, category))
    if review in ADMIN_FILTERS and user and user["role"] == "admin":
        where.append(ADMIN_FILTERS[review])
    if mine in ("1", "true") and user:
        where.append("m.uploaded_by = ?")
        params.append(user["id"])
    only_saved = saved in ("1", "true")
    if only_saved:
        if not user:
            return []
        where.append("m.id IN (SELECT meme_id FROM saves WHERE user_id = ?)")
        params.append(user["id"])
    found = db.search_sql(conn, q)
    if found:
        with lock:
            rows, partial = vectors.candidates(conn, f"{db.SEARCH_COLUMNS}, {db.saved_sql(user)}", " AND ".join(where), params, *found, q,
                                               lambda: full == "1" and auth.allow(conn, "model", client_ip(request)))
        if partial and full != "1":
            response.headers["X-Partial"] = "1"
        ranked = ranking.search(q, [db.row_to_dict(r) for r in rows])
        return [db.card(m) for m in ranked[offset:offset + limit]]
    if only_saved:
        return saved_memes(" AND ".join(where), params, limit, offset, user)
    # Tab duyệt ảnh và "Ảnh của tôi" giữ nguyên mới nhất trước
    return latest(" AND ".join(where), params, limit, offset, user, hot=not review and not mine)


def latest(where: str, params: list, limit: int, offset: int = 0, user: dict | None = None, hot: bool = True) -> list[dict]:
    """Không có câu tìm: ảnh người xem hay dùng, rồi ảnh mọi người hay dùng (db.hot_sql), rồi mới nhất trước; ảnh chưa có tag xuống cuối."""
    hot_query, hot_params = db.hot_sql(user, where if hot else "1=0", params if hot else [])
    with lock:
        rows = conn.execute(f"SELECT {db.CARD_COLUMNS}, {db.saved_sql(user)}, h.own, h.total FROM memes m "
                            f"LEFT JOIN ({hot_query}) h ON h.meme_id = m.id WHERE {where} "
                            "ORDER BY COALESCE(h.own, 0) DESC, COALESCE(h.total, 0) DESC, (m.status = 'done') DESC, m.id DESC LIMIT ? OFFSET ?",
                            [*hot_params, *params, limit, offset]).fetchall()
    return [db.card(db.row_to_dict(r) | {"hot": "own" if r["own"] else "all" if r["total"] else None}) for r in rows]


def saved_memes(where: str, params: list, limit: int, offset: int, user: dict) -> list[dict]:
    """Ảnh người này đã lưu, lưu sau đứng trước."""
    with lock:
        rows = conn.execute(f"SELECT {db.CARD_COLUMNS}, 1 AS saved FROM memes m JOIN saves s ON s.meme_id = m.id AND s.user_id = ? "
                            f"WHERE {where} ORDER BY s.created_at DESC, m.id DESC LIMIT ? OFFSET ?",
                            [user["id"], *params, limit, offset]).fetchall()
    return [db.card(db.row_to_dict(r) | {"saved": True}) for r in rows]


@app.get("/first.json", include_in_schema=False)
def first_page():
    """Trang đầu của khách, để CDN giữ sẵn: máy chủ Vercel ngủ lâu thì lượt gọi API đầu mất vài giây, web hiện tạm bản này trước.
    Luôn chỉ có ảnh công khai, KHÔNG được đọc cookie hay phụ thuộc người xem. Bản cũ hơn 1 phút vẫn trả ngay, CDN tự làm mới phía sau."""
    body = {"memes": latest(*visible_sql(None), FIRST_PAGE), "categories": categories(None)}
    return JSONResponse(body, headers={"Cache-Control": "public, max-age=0, s-maxage=60, stale-while-revalidate=604800"})


@app.get("/suggest.json", include_in_schema=False)
def suggest_index():
    """Từ khóa của mọi ảnh công khai cho extension Chrome bản 1.0 (bản mới tìm qua /api/memes). CDN giữ chung nên KHÔNG được đọc cookie hay phụ thuộc người xem."""
    clause, params = visible_sql(None)
    with lock:
        rows = conn.execute(f"SELECT {db.SEARCH_COLUMNS} FROM memes m WHERE {clause} ORDER BY m.id DESC", params).fetchall()
    return JSONResponse(suggest.build([db.row_to_dict(r) for r in rows]),
                        headers={"Cache-Control": "public, max-age=0, s-maxage=300, stale-while-revalidate=604800"})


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
    if user:
        counts["saved"] = f"m.id IN (SELECT meme_id FROM saves WHERE user_id = {int(user['id'])})"
    cols = [f"COUNT(CASE WHEN {w} THEN 1 END) AS \"{k}\"" for k, w in counts.items()]
    if user and user["role"] == "admin":
        cols.append("(SELECT COUNT(*) FROM dup_pairs WHERE status='open') AS dupes")
    with lock:
        return dict(conn.execute(f"SELECT {', '.join(cols)} FROM memes m WHERE {clause}", params).fetchone())


@app.get("/api/memes/{meme_id}")
def get_meme(meme_id: UrlId, user=Depends(current_user)):
    return load_meme(meme_id, user)


@app.put("/api/memes/{meme_id}/save")
def save_meme(meme_id: UrlId, user=Depends(require_user)):
    load_meme(meme_id, user)  # 404 nếu người này không được xem ảnh
    with lock:
        conn.execute("INSERT INTO saves(user_id, meme_id) VALUES (?,?) ON CONFLICT DO NOTHING", (user["id"], meme_id))
        conn.commit()
    return {"saved": True}


@app.delete("/api/memes/{meme_id}/save")
def unsave_meme(meme_id: UrlId, user=Depends(require_user)):
    with lock:
        conn.execute("DELETE FROM saves WHERE user_id=? AND meme_id=?", (user["id"], meme_id))
        conn.commit()
    return {"saved": False}


@app.post("/api/memes/{meme_id}/use")
def use_meme(meme_id: UrlId, request: Request, user=Depends(current_user)):
    """Web gọi sau khi copy, chia sẻ hoặc tải ảnh. Khách chỉ được cộng vào số đếm chung, không lưu ai đã dùng."""
    load_meme(meme_id, user)
    with lock:
        if user or auth.allow(conn, "use", f"{client_ip(request)}:{meme_id}"):
            db.add_use(conn, meme_id, user["id"] if user else 0)
    return {"ok": True}


@app.get("/api/categories")
def categories(user=Depends(current_user)):
    clause, params = visible_sql(user)
    with lock:
        rows = conn.execute("SELECT category, COUNT(*) n, COUNT(CASE WHEN m.filename LIKE ? THEN 1 END) gif, "
                            f"COUNT(CASE WHEN m.filename LIKE ? THEN 1 END) video FROM memes m WHERE {clause} "
                            "GROUP BY category ORDER BY n DESC", [KINDS["GIF"], KINDS["Video"], *params]).fetchall()
    # GIF và Video đứng đầu; đếm cả ảnh chưa có danh mục vì bấm vào vẫn thấy chúng
    kinds = [("GIF", sum(r["gif"] for r in rows)), ("Video", sum(r["video"] for r in rows))]
    cats = [(r["category"], r["n"]) for r in rows if r["category"]]
    return [{"name": name, "count": n} for name, n in kinds + cats if n]


# ---------- Quản trị ----------

class TagsIn(BaseModel):
    user_tags: list[str]


@app.put("/api/memes/{meme_id}/tags")
def set_tags(meme_id: UrlId, body: TagsIn, user=Depends(require_admin)):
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
    appearance: list[str] | None = None  # trang web bản cũ không gửi: giữ nguyên
    emotions: list[str]
    keywords_vi: list[str]
    keywords_en: list[str]
    use_cases: list[str]
    nsfw: bool


@app.put("/api/memes/{meme_id}/labels")
def set_labels(meme_id: UrlId, body: LabelsIn, user=Depends(require_admin)):
    """Admin sửa tay toàn bộ nhãn. Ảnh chưa phân tích được coi là đã có dữ liệu (Claude sẽ bỏ qua). Tag thủ công lưu riêng ở /tags."""
    if body.category not in tagger.CATEGORIES:
        raise HTTPException(400, "Danh mục không hợp lệ")
    labels = {k: v.strip() if isinstance(v, str) else v for k, v in body.model_dump().items()}
    with lock:
        row = conn.execute("SELECT language, appearance FROM memes WHERE id=?", (meme_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Không tìm thấy meme")
        if body.appearance is None:
            labels["appearance"] = json.loads(row["appearance"] or "[]")
        labels = tagger.normalize(labels | {"language": row["language"]})
        if not labels["title"] or not labels["keywords_vi"]:
            raise HTTPException(400, "Cần có tiêu đề và ít nhất một từ khóa tiếng Việt")
        db.save_analysis(conn, meme_id, labels, by_claude=False)
    return load_meme(meme_id, user)


@app.post("/api/memes/{meme_id}/reanalyze")
def reanalyze(meme_id: UrlId, user=Depends(require_admin)):
    """Đưa ảnh về hàng chờ để lần chạy local sau Claude phân tích lại."""
    with lock:
        conn.execute("UPDATE memes SET status='review', verified=0, verified_at=NULL WHERE id=?", (meme_id,))
        conn.commit()
    return load_meme(meme_id, user)


@app.post("/api/memes/{meme_id}/approve")
def approve(meme_id: UrlId, user=Depends(require_admin)):
    with lock:
        conn.execute("UPDATE memes SET approved = 1 WHERE id = ?", (meme_id,))
        conn.commit()
    return load_meme(meme_id, user)


@app.delete("/api/memes/{meme_id}")
def delete_meme(meme_id: UrlId, user=Depends(require_user)):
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
    a_id: Id
    b_id: Id
    keep_id: Id | None = None  # None = hai ảnh khác nhau, giữ cả hai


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


@app.get("/sw.js", include_in_schema=False)
def service_worker():
    # Service worker theo CSP của chính file này, không theo CSP của trang
    return FileResponse(config.ROOT / "static" / "sw.js", media_type="text/javascript", headers={
        "Cache-Control": f"public, max-age=0, must-revalidate, {CDN}", "Content-Security-Policy": "default-src 'none'; connect-src 'self'"})


@app.api_route("/extension.zip", methods=["GET", "HEAD"], include_in_schema=False)
def extension_zip():
    """Extension Chrome để tải về cài tay, đóng gói ngay từ thư mục extension/ nên luôn đúng bản đang deploy."""
    import io
    import zipfile
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted((config.ROOT / "extension").iterdir()):
            if f.is_file() and not f.name.startswith("."):
                z.write(f, f"findthatmeme-extension/{f.name}")
    return Response(out.getvalue(), media_type="application/zip", headers={
        "Content-Disposition": 'attachment; filename="findthatmeme-extension.zip"', "Cache-Control": f"public, max-age=0, must-revalidate, {CDN}"})


INDEX = config.ROOT / "static" / "index.html"


def render_index() -> tuple[str, str]:
    """(mã phiên bản, trang chủ đã ghi mã đó vào data-version). App trên màn hình chính so mã này với /version để biết có bản mới."""
    html = INDEX.read_text("utf-8")
    version = hashlib.sha256(html.encode()).hexdigest()[:32]
    return version, html.replace("__VERSION__", version, 1)


PAGE = render_index() if config.ON_VERCEL else None  # chạy local thì đọc lại mỗi lần để sửa là thấy ngay


@app.get("/version", include_in_schema=False)
def version():
    return Response((PAGE or render_index())[0], media_type="text/plain", headers={"Cache-Control": f"public, max-age=0, must-revalidate, {CDN}"})


def page_csp() -> str:
    """Chỉ cho chạy đúng các đoạn <script> có trong index.html (nhận diện bằng mã băm): mã lạ bị chèn vào trang sẽ không chạy.
    Vì vậy index.html không được dùng onclick="..." hay thuộc tính on* nào khác."""
    scripts = re.findall(r"<script>(.*?)</script>", INDEX.read_text("utf-8"), re.S)
    hashes = " ".join(f"'sha256-{base64.b64encode(hashlib.sha256(s.encode()).digest()).decode()}'" for s in scripts)
    images = config.SUPABASE_URL if config.CLOUD else ""
    # frame-src blob: và frame-ancestors 'self': khung ẩn để copy GIF, video trên iPhone (loadFrame). Khung blob: thừa hưởng CSP này nên 'none' sẽ chặn chính nó
    return (f"default-src 'none'; script-src {hashes}; style-src 'unsafe-inline'; font-src 'self'; manifest-src 'self'; "
            f"img-src 'self' blob: data: {images}; media-src 'self' blob: {images}; connect-src 'self' {images}; worker-src 'self'; frame-src blob:; "
            "base-uri 'none'; form-action 'self'; frame-ancestors 'self'")


PAGE_CSP = page_csp() if config.ON_VERCEL else None


def index_headers(cache: str) -> dict:
    headers = {"Cache-Control": f"public, max-age=0, must-revalidate, {cache}", "Content-Security-Policy": PAGE_CSP or page_csp()}
    if config.CLOUD:  # bắt tay sẵn với máy chủ ảnh trong lúc chờ danh sách
        headers["Link"] = f"<{config.SUPABASE_URL}>; rel=preconnect"
    return headers


@app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
def index():
    # Trình duyệt luôn hỏi lại để bản deploy mới hiện ngay; CDN của Vercel giữ sẵn (tự xoá khi deploy) nên khỏi đánh thức Python
    version, html = PAGE or render_index()
    return Response(html, media_type="text/html", headers=index_headers(CDN) | {"ETag": f'"{version}"'})


# ---------- Link riêng của từng meme (nút Copy link) ----------

SITE = "https://findthatmeme.vercel.app"  # app chat cần URL đầy đủ; đổi tên miền thì sửa cả trong static/index.html
LINK_CACHE = "s-maxage=300"  # ngắn, để ảnh vừa xoá hay sửa nhãn không còn hiện ở thẻ xem trước


# Phải đứng trước /m/{meme_id}, không thì "12.jpg" bị coi là số sai
@app.api_route("/m/{meme_id}.jpg", methods=["GET", "HEAD"], include_in_schema=False)
def meme_preview(meme_id: UrlId):
    m = load_meme(meme_id, None)
    try:
        data = storage.link_preview(m["filename"], m["url"])
    except Exception as e:  # thiếu ảnh thu nhỏ, kho ảnh lỗi
        print(f"Không tạo được ảnh xem trước #{meme_id}: {e}")
        return FileResponse(config.ROOT / "static" / "og.jpg", media_type="image/jpeg", headers={"Cache-Control": "no-store"})
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=300, s-maxage=86400"})


@app.api_route("/m/{meme_id}", methods=["GET", "HEAD"], include_in_schema=False)
def meme_page(meme_id: UrlId):
    """Trang chủ với thẻ xem trước của một meme; web đọc địa chỉ rồi tự mở chi tiết. CDN giữ chung cho mọi người nên KHÔNG được đọc cookie."""
    html = (PAGE or render_index())[1]
    try:
        m = load_meme(meme_id, None)
    except HTTPException:  # đã xoá hoặc chưa công khai: trang chủ thường, không lộ gì; admin vẫn mở được vì web tự hỏi API
        return Response(html, 404, media_type="text/html", headers=index_headers("no-store"))
    link, title = f"{SITE}/m/{meme_id}", m["title"] or "FindThatMeme"
    tags = {"og:type": "video.other" if m["duration"] else "website", "og:url": link, "og:title": title,
            "og:description": m["description"] or "", "og:image": f"{link}.jpg", "og:image:alt": title}
    extra = {}
    if m["width"] and m["height"]:
        tags |= {"og:image:width": m["width"], "og:image:height": m["height"]}
    if m["duration"]:
        file = m["url"] if m["url"].startswith("http") else SITE + m["url"]
        extra = {"og:video": file, "og:video:secure_url": file, "og:video:type": "video/mp4"}
        if m["width"] and m["height"]:
            extra |= {"og:video:width": m["width"], "og:video:height": m["height"]}
    esc = lambda v: htmllib.escape(str(v))
    head, end, body = html.partition("</head>")
    for name, value in tags.items():
        head = re.sub(rf'(<meta property="{name}" content=")[^"]*', lambda x: x[1] + esc(value), head, count=1)
    head = re.sub(r"<title>.*?</title>", lambda x: f"<title>{esc(title)} – FindThatMeme</title>", head, count=1)
    head = re.sub(r'(<link rel="canonical" href=")[^"]*', lambda x: x[1] + link, head, count=1)
    head += "".join(f'<meta property="{k}" content="{esc(v)}">\n' for k, v in extra.items())
    return Response(head + end + body, media_type="text/html", headers=index_headers(LINK_CACHE))
