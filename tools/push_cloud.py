"""Đẩy kho local (data/) lên cloud lần đầu: tài khoản + meme -> Turso, ảnh -> Vercel Blob.

    .venv/bin/python -m tools.push_cloud

Cần TURSO_DATABASE_URL, TURSO_AUTH_TOKEN, BLOB_READ_WRITE_TOKEN trong .env. Bị ngắt giữa chừng thì chạy lại:
ảnh đã lên rồi được bỏ qua. Không sửa/xoá gì trong data/ và không ghi đè dữ liệu đã có trên cloud.
"""

import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

from app import config, db, storage


def main() -> None:
    if not config.CLOUD or not os.environ.get("BLOB_READ_WRITE_TOKEN"):
        sys.exit("Thiếu TURSO_DATABASE_URL / TURSO_AUTH_TOKEN / BLOB_READ_WRITE_TOKEN trong .env")
    if not (config.DATA_DIR / "memes.db").exists():
        sys.exit("Không thấy data/memes.db")
    src = db.connect_local()
    db.init(src)
    dst = db.connect()

    cloud = {r["sha256"]: r["id"] for r in dst.execute("SELECT id, sha256 FROM memes")}
    used_ids = set(cloud.values())
    users = src.execute("SELECT * FROM users").fetchall()
    cloud_users = {r["id"]: r["username"] for r in dst.execute("SELECT id, username FROM users")}
    for u in users:
        if u["id"] not in cloud_users:
            insert(dst, "users", dict(u))
        elif cloud_users[u["id"]].lower() != u["username"].lower():
            sys.exit(f"Tài khoản #{u['id']} trên cloud là người khác với local. Dừng lại để không gán nhầm ảnh.")
    print(f"Tài khoản: {len(users)}")

    rows = [dict(r) for r in src.execute("SELECT * FROM memes ORDER BY id")]
    todo = [r for r in rows if r["sha256"] not in cloud]
    clash = [r["id"] for r in todo if r["id"] in used_ids]
    if clash:
        sys.exit(f"{len(clash)} ảnh local có id trùng với ảnh khác trên cloud (vd #{clash[0]}). "
                 "Kho cloud đã được dùng riêng, hãy nhập ảnh mới qua inbox/ thay vì lệnh này.")
    print(f"Meme: {len(rows)} trong kho local, cần đẩy {len(todo)}")

    failed = []
    with ThreadPoolExecutor(6) as pool:
        jobs = {pool.submit(push_one, dst, r): r for r in todo}
        for n, job in enumerate(as_completed(jobs), 1):
            if err := job.exception():
                failed.append(f"#{jobs[job]['id']}: {err}")
            if n % 25 == 0 or n == len(todo):
                print(f"  {n}/{len(todo)}", flush=True)

    pairs = [dict(p) for p in src.execute("SELECT * FROM dup_pairs")]
    for p in pairs:
        insert(dst, "dup_pairs", p)
    total = dst.execute("SELECT COUNT(*) n FROM memes").fetchone()["n"]
    print(f"Xong. Cloud có {total} meme.")
    if failed:
        sys.exit(f"{len(failed)} ảnh lỗi, chạy lại lệnh này để thử tiếp:\n" + "\n".join(failed[:10]))


def insert(dst, table: str, row: dict) -> None:
    dst.execute(f"INSERT OR IGNORE INTO {table}({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values()))


def push_one(dst, row: dict) -> None:
    """Ảnh trước, DB sau: dòng đã có trên cloud nghĩa là ảnh chắc chắn đã lên."""
    row["blob_url"] = storage.put(row["filename"], (config.UPLOAD_DIR / row["filename"]).read_bytes())
    cols = ", ".join(row)
    dst.batch([(f"INSERT INTO memes({cols}) VALUES ({', '.join('?' * len(row))})", list(row.values())),
               db.fts_insert(row)])


if __name__ == "__main__":
    main()
