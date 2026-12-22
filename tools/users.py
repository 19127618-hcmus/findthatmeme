"""Quản lý tài khoản từ dòng lệnh (chạy trong terminal của bạn, mật khẩu nhập ẩn):

    .venv/bin/python -m tools.users create-admin <username>
    .venv/bin/python -m tools.users list
    .venv/bin/python -m tools.users set-role <username> admin|user
    .venv/bin/python -m tools.users reset-password <username>
"""

import getpass
import sys

from app import auth, db

conn = db.connect()


def ask_password() -> str:
    p1 = getpass.getpass("Mật khẩu (tối thiểu 8 ký tự): ")
    p2 = getpass.getpass("Nhập lại: ")
    if p1 != p2:
        sys.exit("Hai lần nhập không khớp")
    return p1


def cmd_create_admin(username):
    if conn.execute("SELECT 1 FROM users WHERE lower(username)=lower(?)", (username,)).fetchone():
        sys.exit(f"'{username}' đã tồn tại – dùng set-role để nâng quyền")
    pw = ask_password()
    err = auth.validate(username, pw)
    if err:
        sys.exit(err)
    auth.create_user(conn, username, pw, role="admin")
    print(f"Đã tạo admin '{username}'")


def cmd_list():
    for r in conn.execute("""SELECT u.id, u.username, u.role, u.created_at,
            (SELECT COUNT(*) FROM memes m WHERE m.uploaded_by = u.id) n FROM users u ORDER BY u.id"""):
        print(f"#{r['id']:<4} {r['username']:<20} {r['role']:<6} {r['n']:>4} ảnh   tạo {r['created_at']}")


def cmd_set_role(username, role):
    if role not in ("admin", "user"):
        sys.exit("role phải là admin hoặc user")
    n = conn.execute("UPDATE users SET role=? WHERE lower(username)=lower(?)", (role, username)).rowcount
    conn.commit()
    print(f"Đã đổi '{username}' thành {role}" if n else f"Không có user '{username}'")


def cmd_reset_password(username):
    if not conn.execute("SELECT 1 FROM users WHERE lower(username)=lower(?)", (username,)).fetchone():
        sys.exit(f"Không có user '{username}'")
    pw = ask_password()
    if len(pw) < 8:
        sys.exit("Mật khẩu tối thiểu 8 ký tự")
    conn.execute("UPDATE users SET password_hash=? WHERE lower(username)=lower(?)", (auth.hash_password(pw), username))
    conn.execute("DELETE FROM sessions WHERE user_id = (SELECT id FROM users WHERE lower(username)=lower(?))", (username,))
    conn.commit()
    print(f"Đã đặt lại mật khẩu và đăng xuất mọi phiên của '{username}'")


if __name__ == "__main__":
    cmds = {"create-admin": cmd_create_admin, "list": cmd_list, "set-role": cmd_set_role,
            "reset-password": cmd_reset_password}
    if len(sys.argv) < 2 or sys.argv[1] not in cmds:
        sys.exit(__doc__)
    cmds[sys.argv[1]](*sys.argv[2:])
