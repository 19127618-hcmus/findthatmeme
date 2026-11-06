"""Tài khoản người dùng + phiên đăng nhập (cookie). Vai trò: admin | user.

- Khách (chưa đăng nhập): xem, tìm kiếm, copy ảnh.
- user: + đăng ảnh (ảnh chờ admin duyệt mới hiện công khai), xoá ảnh chờ duyệt của chính mình.
- admin: + duyệt/từ chối, sửa tag, phân tích lại, xoá bất kỳ ảnh nào.
"""

import hashlib
import hmac
import re
import secrets
import sqlite3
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
"""

USERNAME_RE = re.compile(r"^[a-zA-Z0-9_.]{3,32}$")


def init(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(memes)")}
    if "approved" not in cols:
        # Ảnh có sẵn coi như đã duyệt; ảnh user đăng sau này chèn approved=0
        conn.execute("ALTER TABLE memes ADD COLUMN approved INTEGER NOT NULL DEFAULT 1")
        conn.execute("ALTER TABLE memes ADD COLUMN uploaded_by INTEGER REFERENCES users(id)")
    conn.commit()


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
    if len(password or "") < 8:
        return "Mật khẩu tối thiểu 8 ký tự"
    return None


def create_user(conn: sqlite3.Connection, username: str, password: str, role: str = "user") -> int:
    cur = conn.execute("INSERT INTO users(username, password_hash, role) VALUES (?,?,?)",
                       (username, hash_password(password), role))
    conn.commit()
    return cur.lastrowid


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(conn: sqlite3.Connection, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    conn.execute("DELETE FROM sessions WHERE expires_at < ?", (int(time.time()),))
    conn.execute("INSERT INTO sessions VALUES (?,?,?)",
                 (_token_hash(token), user_id, int(time.time()) + SESSION_DAYS * 86400))
    conn.commit()
    return token


def delete_session(conn: sqlite3.Connection, token: str) -> None:
    conn.execute("DELETE FROM sessions WHERE token_hash=?", (_token_hash(token),))
    conn.commit()


def user_from_token(conn: sqlite3.Connection, token: str | None) -> dict | None:
    if not token:
        return None
    row = conn.execute(
        "SELECT u.id, u.username, u.role FROM sessions s JOIN users u ON u.id = s.user_id "
        "WHERE s.token_hash=? AND s.expires_at > ?", (_token_hash(token), int(time.time()))).fetchone()
    return dict(row) if row else None


class LoginLimiter:
    """Chống dò mật khẩu: tối đa 10 lần sai / 15 phút cho mỗi IP + username."""

    def __init__(self, max_fail: int = 10, window: int = 900):
        self.max_fail, self.window, self.fails = max_fail, window, {}

    def blocked(self, key: str) -> bool:
        now = time.time()
        self.fails[key] = [t for t in self.fails.get(key, []) if now - t < self.window]
        return len(self.fails[key]) >= self.max_fail

    def fail(self, key: str) -> None:
        self.fails.setdefault(key, []).append(time.time())

    def reset(self, key: str) -> None:
        self.fails.pop(key, None)
