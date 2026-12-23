"""Tài khoản người dùng + phiên đăng nhập (cookie). Vai trò: admin | user.

- Khách (chưa đăng nhập): xem, tìm kiếm, copy ảnh.
- user: + lưu ảnh, đăng ảnh (ảnh chờ admin duyệt mới hiện công khai), xoá ảnh chờ duyệt của chính mình.
- admin: + duyệt/từ chối, sửa tag, yêu cầu gắn tag lại, xử lý ảnh trùng, xoá bất kỳ ảnh nào,
  tạo/xoá tài khoản thành viên và đặt lại mật khẩu cho họ. Admin chỉ tạo được từ terminal (tools/users.py).
"""

import hashlib
import hmac
import ipaddress
import random
import re
import secrets
import time

SESSION_DAYS = 30
COOKIE = "meme_session"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL DEFAULT 'user',   -- admin | user
    created_at    TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,                  -- chỉ lưu hash của token, lộ DB cũng không chiếm được phiên
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS login_fails (          -- mọi lượt bị giới hạn (đăng nhập, đăng ký, đăng ảnh...), xem allow(); lưu trong DB vì trên Vercel mỗi request có thể vào máy chủ khác nhau
    key TEXT NOT NULL,
    at  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS login_fails_key ON login_fails(key, at);
"""

USERNAME_RE = re.compile(r"[a-zA-Z0-9_.]{3,32}")  # luôn dùng fullmatch: "$" cho lọt ký tự xuống dòng ở cuối
MAX_PASSWORD = 128


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt, dk = stored.split("$")
        calc = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
        return hmac.compare_digest(calc.hex(), dk)
    except ValueError:
        return False


def check_login(conn, username: str, password: str):
    """Dòng users nếu đúng mật khẩu. Tên không tồn tại vẫn băm một lần, để thời gian trả lời không lộ tên nào có thật."""
    row = conn.execute("SELECT * FROM users WHERE lower(username) = lower(?)", (username,)).fetchone() \
        if USERNAME_RE.fullmatch(username) else None
    ok = verify_password(password, row["password_hash"] if row else _NO_USER)
    return row if row and ok else None


_NO_USER = f"scrypt${'00' * 16}${'00' * 64}"


def validate(username: str, password: str) -> str | None:
    if not USERNAME_RE.fullmatch(username or ""):
        return "Tên đăng nhập 3-32 ký tự, chỉ gồm chữ không dấu, số, dấu _ hoặc ."
    return validate_password(password)


def validate_password(password: str) -> str | None:
    if len(password or "") < 8:
        return "Mật khẩu tối thiểu 8 ký tự"
    return f"Mật khẩu tối đa {MAX_PASSWORD} ký tự" if len(password) > MAX_PASSWORD else None


def create_user(conn, username: str, password: str, role: str = "user") -> int:
    cur = conn.execute("INSERT INTO users(username, password_hash, role) VALUES (?,?,?) RETURNING id",
                       (username, hash_password(password), role))
    uid = cur.fetchone()["id"]
    conn.commit()
    return uid


def list_users(conn) -> list[dict]:
    return [dict(r) for r in conn.execute("""SELECT u.id, u.username, u.role, u.created_at,
        (SELECT COUNT(*) FROM memes m WHERE m.uploaded_by = u.id) AS memes,
        (SELECT COUNT(*) FROM memes m WHERE m.uploaded_by = u.id AND m.approved = 0) AS pending
        FROM users u ORDER BY CASE WHEN u.role = 'admin' THEN 0 ELSE 1 END, u.id DESC""")]


def delete_user(conn, user_id: int) -> bool:
    """Xoá tài khoản và đăng xuất ngay. Ảnh người đó đã đăng vẫn ở lại kho, chỉ không còn tên người đăng."""
    return conn.batch([("UPDATE memes SET uploaded_by=NULL WHERE uploaded_by=?", (user_id,)),
                       ("DELETE FROM sessions WHERE user_id=?", (user_id,)),
                       ("DELETE FROM saves WHERE user_id=?", (user_id,)),
                       ("DELETE FROM meme_uses WHERE user_id=?", (user_id,)),
                       ("DELETE FROM users WHERE id=?", (user_id,))])[-1].rowcount > 0


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(conn, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    conn.execute("DELETE FROM sessions WHERE expires_at < ?", (int(time.time()),))
    conn.execute("INSERT INTO sessions VALUES (?,?,?)",
                 (_token_hash(token), user_id, int(time.time()) + SESSION_DAYS * 86400))
    conn.commit()
    return token


def delete_session(conn, token: str) -> None:
    conn.execute("DELETE FROM sessions WHERE token_hash=?", (_token_hash(token),))
    conn.commit()


def change_password(conn, user_id: int, password: str, keep_token: str = "") -> None:
    """Đổi mật khẩu và đăng xuất mọi thiết bị khác, chỉ giữ phiên đang dùng (admin đặt lại hộ thì không giữ phiên nào)."""
    conn.batch([("UPDATE users SET password_hash=? WHERE id=?", (hash_password(password), user_id)),
                ("DELETE FROM sessions WHERE user_id=? AND token_hash<>?", (user_id, _token_hash(keep_token)))])


def user_from_token(conn, token: str | None) -> dict | None:
    if not token:
        return None
    row = conn.execute(
        "SELECT u.id, u.username, u.role FROM sessions s JOIN users u ON u.id = s.user_id "
        "WHERE s.token_hash=? AND s.expires_at > ?", (_token_hash(token), int(time.time()))).fetchone()
    return dict(row) if row else None


# ---------- Giới hạn số lượt ----------

HOUR = 3600
# việc: (số lượt, trong bao nhiêu giây)
LIMITS = {
    "login": (10, 900),             # mỗi IP + tên đăng nhập, đăng nhập đúng thì tính lại từ đầu
    "login-ip": (100, 900),         # mỗi IP, chống thử một mật khẩu trên nhiều tên
    "password": (10, 900),          # đổi mật khẩu, mỗi tài khoản
    "register-try": (30, HOUR),     # mỗi IP, tính cả lần lỗi: chống dò xem tên nào đã có
    "register": (5, HOUR),          # mỗi IP, tài khoản tạo thành công
    "upload": (60, HOUR),           # ảnh mỗi thành viên
    "use": (1, HOUR),               # mỗi IP + ảnh, lượt dùng của khách: chống một người bấm nhiều để đẩy ảnh lên đầu
    "model": (120, 900),            # mỗi IP, câu tìm mới phải chạy model
}
MAX_PENDING = 100                   # ảnh chờ duyệt của mỗi thành viên


def allow(conn, what: str, who) -> bool:
    """Ghi một lượt, trả về False nếu đã hết lượt. Đếm và ghi trong cùng một khoá, nên gửi nhiều request cùng lúc cũng không lách được."""
    limit, window = LIMITS[what]
    key, now = f"{what}:{who}", int(time.time())
    stmts = [("SELECT pg_advisory_xact_lock(hashtext(?))", (key,))] if conn.kind == "pg" else []
    stmts.append(("INSERT INTO login_fails(key, at) SELECT CAST(? AS TEXT), CAST(? AS INTEGER) "
                  "WHERE (SELECT COUNT(*) FROM login_fails WHERE key=? AND at > ?) < ?", (key, now, key, now - window, limit)))
    if random.random() < 0.02:
        stmts.append(("DELETE FROM login_fails WHERE at < ?", (now - HOUR,)))
    return conn.batch(stmts)[1 if conn.kind == "pg" else 0].rowcount > 0


def reset_limit(conn, what: str, who) -> None:
    conn.execute("DELETE FROM login_fails WHERE key=?", (f"{what}:{who}",))
    conn.commit()


def ip_key(ip: str | None) -> str:
    """Một nhà mạng cấp cho mỗi khách cả dải IPv6 /64, nên đếm theo dải chứ không theo từng địa chỉ."""
    try:
        addr = ipaddress.ip_address((ip or "").split(",")[0].strip())
    except ValueError:
        return "?"
    return str(ipaddress.ip_network((addr, 64), strict=False)) if addr.version == 6 else str(addr)
