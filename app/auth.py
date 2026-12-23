"""Tài khoản người dùng + phiên đăng nhập (cookie). Vai trò: admin | user.

- Khách (chưa đăng nhập): xem, tìm kiếm, copy ảnh.
- user: + đăng ảnh (ảnh chờ admin duyệt mới hiện công khai), xoá ảnh chờ duyệt của chính mình.
- admin: + duyệt/từ chối, sửa tag, yêu cầu gắn tag lại, xử lý ảnh trùng, xoá bất kỳ ảnh nào,
  tạo/xoá tài khoản thành viên và đặt lại mật khẩu cho họ. Admin chỉ tạo được từ terminal (tools/users.py).
"""

import hashlib
import hmac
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
CREATE TABLE IF NOT EXISTS login_fails (          -- lưu trong DB vì trên Vercel mỗi request có thể vào máy chủ khác nhau
    key TEXT NOT NULL,
    at  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS login_fails_key ON login_fails(key, at);
"""

USERNAME_RE = re.compile(r"^[a-zA-Z0-9_.]{3,32}$")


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


def validate(username: str, password: str) -> str | None:
    if not USERNAME_RE.match(username or ""):
        return "Tên đăng nhập 3-32 ký tự, chỉ gồm chữ không dấu, số, dấu _ hoặc ."
    return validate_password(password)


def validate_password(password: str) -> str | None:
    return "Mật khẩu tối thiểu 8 ký tự" if len(password or "") < 8 else None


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


# Chống dò mật khẩu: tối đa 10 lần sai / 15 phút cho mỗi IP + username
MAX_FAILS, FAIL_WINDOW = 10, 900


def login_blocked(conn, key: str) -> bool:
    n = conn.execute("SELECT COUNT(*) n FROM login_fails WHERE key=? AND at > ?",
                     (key, int(time.time()) - FAIL_WINDOW)).fetchone()["n"]
    return n >= MAX_FAILS


def login_failed(conn, key: str) -> None:
    now = int(time.time())
    conn.batch([("DELETE FROM login_fails WHERE at < ?", (now - FAIL_WINDOW,)),
                ("INSERT INTO login_fails VALUES (?,?)", (key, now))])


def login_ok(conn, key: str) -> None:
    conn.execute("DELETE FROM login_fails WHERE key=?", (key,))
    conn.commit()
