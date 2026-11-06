"""Công cụ dòng lệnh để Claude (Claude Code) nhập ảnh và duyệt/gắn tag meme.

    .venv/bin/python -m tools.memes stats
    .venv/bin/python -m tools.memes inbox            # nhập ảnh từ inbox/ vào kho (status=review)
    .venv/bin/python -m tools.memes todo             # liệt kê meme chưa verified
    .venv/bin/python -m tools.memes show <id>        # xem tag hiện tại + đường dẫn ảnh để xem
    .venv/bin/python -m tools.memes save <id> <file.json | ->   # ghi tag của Claude, đánh dấu verified
    .venv/bin/python -m tools.memes ok <id> [<id>...]           # tag hiện tại đã đúng -> verified
    .venv/bin/python -m tools.memes import <file> [--force]     # nhập 1 file (--force: bỏ qua cảnh báo nghi trùng)
    .venv/bin/python -m tools.memes dupes            # quét cả kho tìm ảnh trùng
"""

import json
import shutil
import sys
from pathlib import Path

from PIL import Image

from app import auth, db, imghash, tagger

ROOT = Path(__file__).resolve().parent.parent
INBOX = ROOT / "inbox"
UPLOADS = ROOT / "data" / "uploads"
PREVIEWS = ROOT / "data" / "previews"
ALLOWED = {".jpg", ".jpeg", ".png", ".gif", ".webp"}

conn = db.connect()
auth.init(conn)


def view_path(filename: str) -> str:
    """Ảnh webp/gif được đổi sang PNG để Claude xem được."""
    src = UPLOADS / filename
    if src.suffix.lower() in {".jpg", ".jpeg", ".png"}:
        return str(src)
    PREVIEWS.mkdir(parents=True, exist_ok=True)
    dst = PREVIEWS / (src.stem + ".png")
    if not dst.exists():
        with Image.open(src) as im:
            im.seek(0)
            im.convert("RGB").save(dst)
    return str(dst)


def cmd_stats():
    r = conn.execute("""SELECT COUNT(*) total, SUM(verified) verified,
        SUM(status='review') review, SUM(status='pending') pending, SUM(status='error') error FROM memes""").fetchone()
    inbox = [p for p in INBOX.iterdir() if p.suffix.lower() in ALLOWED] if INBOX.exists() else []
    print(f"Tổng: {r['total']} | verified: {r['verified'] or 0} | chờ Claude: {r['review'] or 0} | "
          f"đang chạy model: {r['pending'] or 0} | lỗi: {r['error'] or 0} | ảnh trong inbox/: {len(inbox)}")


def cmd_inbox():
    INBOX.mkdir(exist_ok=True)
    UPLOADS.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in INBOX.iterdir() if p.is_file() and not p.name.startswith("."))
    if not files:
        print("inbox/ trống")
        return
    for p in files:
        if p.suffix.lower() not in ALLOWED:
            print(f"BỎ QUA (định dạng không hỗ trợ): {p.name}")
            continue
        import_file(p)


def _move(p: Path, sub: str) -> Path:
    d = INBOX / sub
    d.mkdir(exist_ok=True)
    dst = d / p.name
    shutil.move(str(p), dst)
    return dst


def import_file(p: Path, force: bool = False):
    """Trùng chắc chắn -> inbox/_trung/. Nghi trùng -> inbox/_nghi_trung/ để Claude so sánh bằng mắt,
    nếu không phải trùng thì chạy: import <file> --force."""
    data = p.read_bytes()
    try:
        dup = db.find_duplicates(conn, data)
    except Exception:
        print(f"LỖI (không đọc được ảnh): {p.name} -> inbox/_loi/")
        _move(p, "_loi")
        return
    if dup["exact"]:
        print(f"TRÙNG Y HỆT meme #{dup['exact']}: {p.name} -> inbox/_trung/")
        _move(p, "_trung")
        return
    if dup["similar"] and not force:
        best_id, best_d = dup["similar"][0]
        others = ", ".join(f"#{i}(d={d})" for i, d in dup["similar"])
        best = conn.execute("SELECT filename FROM memes WHERE id=?", (best_id,)).fetchone()
        if best_d <= imghash.DUP_MAX:
            dst = _move(p, "_trung")
            print(f"TRÙNG (d={best_d}) với {others}: {p.name} -> {dst}")
        else:
            dst = _move(p, "_nghi_trung")
            print(f"NGHI TRÙNG với {others}: cần so sánh {dst}  <->  {view_path(best['filename'])}")
        return
    filename = f"{dup['sha256'][:16]}{p.suffix.lower().replace('.jpeg', '.jpg')}"
    shutil.move(str(p), UPLOADS / filename)
    w, h = db.image_size(UPLOADS / filename)
    cur = conn.execute("INSERT INTO memes(filename, sha256, phash, dhash, status, original_name, width, height)"
                       " VALUES (?,?,?,?,'review',?,?,?)", (filename, dup["sha256"], *dup["hashes"], p.name, w, h))
    conn.commit()
    print(f"NHẬP #{cur.lastrowid}: {p.name} -> {view_path(filename)}")


def cmd_import(path, *flags):
    import_file(Path(path), force="--force" in flags)


def cmd_approvals():
    """Ảnh user đăng đang chờ admin duyệt."""
    rows = conn.execute("""SELECT m.*, u.username FROM memes m LEFT JOIN users u ON u.id = m.uploaded_by
                           WHERE m.approved = 0 ORDER BY m.id""").fetchall()
    if not rows:
        print("Không có ảnh nào chờ admin duyệt")
    for r in rows:
        print(f"#{r['id']} [{r['status']}] bởi {r['username']} | nsfw={bool(r['nsfw'])} | {view_path(r['filename'])} | {r['title'] or '(chưa có tag)'}")


def cmd_approve(*ids):
    for i in ids:
        n = conn.execute("UPDATE memes SET approved = 1 WHERE id = ?", (i,)).rowcount
        print(f"#{i}: {'đã duyệt' if n else 'không tồn tại'}")
    conn.commit()


def cmd_reject(*ids):
    for i in ids:
        r = conn.execute("SELECT filename FROM memes WHERE id = ? AND approved = 0", (i,)).fetchone()
        if not r:
            print(f"#{i}: bỏ qua (không tồn tại hoặc đã được duyệt)")
            continue
        conn.execute("DELETE FROM memes WHERE id = ?", (i,))
        conn.execute("DELETE FROM memes_fts WHERE rowid = ?", (i,))
        (UPLOADS / r["filename"]).unlink(missing_ok=True)
        print(f"#{i}: đã từ chối và xoá")
    conn.commit()


def cmd_dupes():
    """Quét cả kho tìm các cặp ảnh trùng/nghi trùng (vd ảnh nhập trước khi có hệ thống chống trùng)."""
    db.backfill_hashes(conn, UPLOADS)
    rows = conn.execute("SELECT id, filename, phash, dhash FROM memes WHERE phash IS NOT NULL ORDER BY id").fetchall()
    found = 0
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            d = imghash.distance((a["phash"], a["dhash"]), (b["phash"], b["dhash"]))
            if d <= imghash.SIMILAR_MAX:
                found += 1
                level = "TRÙNG" if d <= imghash.DUP_MAX else "NGHI TRÙNG"
                print(f"{level} d={d}: #{a['id']} {view_path(a['filename'])}  <->  #{b['id']} {view_path(b['filename'])}")
    print(f"{found} cặp" if found else "Không có ảnh trùng trong kho")


def cmd_todo():
    rows = conn.execute("SELECT * FROM memes WHERE verified=0 AND status!='pending' ORDER BY id").fetchall()
    if not rows:
        print("Không còn meme nào cần duyệt")
    for r in rows:
        print(f"#{r['id']} [{r['status']}] {view_path(r['filename'])} | {r['title'] or '(chưa có tag)'}")


def cmd_show(meme_id):
    r = conn.execute("SELECT * FROM memes WHERE id=?", (meme_id,)).fetchone()
    if not r:
        sys.exit(f"Không có meme #{meme_id}")
    d = db.row_to_dict(r)
    d["view_path"] = view_path(d["filename"])
    for k in ("sha256", "error"):
        d.pop(k, None)
    print(json.dumps(d, ensure_ascii=False, indent=1))


def cmd_save(meme_id, src):
    if not conn.execute("SELECT 1 FROM memes WHERE id=?", (meme_id,)).fetchone():
        sys.exit(f"Không có meme #{meme_id}")
    raw = json.loads(sys.stdin.read() if src == "-" else Path(src).read_text(encoding="utf-8"))
    data = tagger._normalize(raw)
    if raw.get("category") and data["category"] != str(raw["category"]).lower().strip():
        print(f"CẢNH BÁO: category '{raw['category']}' không hợp lệ -> 'khác'. Hợp lệ: {', '.join(tagger.CATEGORIES)}")
    db.save_analysis(conn, meme_id, data, verified=True)
    print(f"Đã lưu & verified #{meme_id}: {data['title']} ({len(data['keywords_vi'])} vi / {len(data['keywords_en'])} en)")


def cmd_ok(*ids):
    for i in ids:
        r = conn.execute("SELECT status FROM memes WHERE id=?", (i,)).fetchone()
        if not r or r["status"] != "done":
            print(f"#{i}: bỏ qua (không tồn tại hoặc chưa có tag)")
            continue
        conn.execute("UPDATE memes SET verified=1, verified_at=datetime('now') WHERE id=?", (i,))
        conn.commit()
        print(f"#{i}: verified")


if __name__ == "__main__":
    cmds = {"stats": cmd_stats, "inbox": cmd_inbox, "todo": cmd_todo, "show": cmd_show, "save": cmd_save,
            "ok": cmd_ok, "import": cmd_import, "dupes": cmd_dupes,
            "approvals": cmd_approvals, "approve": cmd_approve, "reject": cmd_reject}
    if len(sys.argv) < 2 or sys.argv[1] not in cmds:
        sys.exit(__doc__)
    cmds[sys.argv[1]](*sys.argv[2:])
