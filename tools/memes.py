"""Công cụ dòng lệnh để Claude (Claude Code) nhập ảnh, phân tích ảnh chưa có dữ liệu và xử lý ảnh trùng.
Làm việc trên kho cloud nếu .env có SUPABASE_DB_URL, không thì trên data/ ở máy local.

    .venv/bin/python -m tools.memes stats
    .venv/bin/python -m tools.memes inbox            # nhập ảnh từ inbox/ vào kho (status=review)
    .venv/bin/python -m tools.memes todo [số lượng]  # ảnh chờ Claude + đường dẫn để xem (kể cả ảnh mới có nhãn nhập tay)
    .venv/bin/python -m tools.memes show <id>        # xem dữ liệu hiện tại + đường dẫn ảnh
    .venv/bin/python -m tools.memes save <id> <file.json | ->   # ghi dữ liệu phân tích
    .venv/bin/python -m tools.memes tags             # 50 tag cố định, mỗi tag có bao nhiêu ảnh
    .venv/bin/python -m tools.memes tags <file.json | ->        # thay tag của nhiều ảnh: {"<id>": {"<tag>": 1..10}}, không đụng nhãn khác
    .venv/bin/python -m tools.memes import <file> [--force]     # nhập 1 file (--force: bỏ qua cảnh báo nghi trùng)
    .venv/bin/python -m tools.memes dupes            # quét cả kho, ghi vào sổ trùng, liệt kê cặp chưa xử lý
    .venv/bin/python -m tools.memes different <id> <id>         # đã xem: không trùng, đừng báo lại
    .venv/bin/python -m tools.memes merge <id giữ> <id xoá>     # trùng thật: giữ 1, XOÁ HẲN ảnh kia
    .venv/bin/python -m tools.memes thumbs           # tạo ảnh thu nhỏ WebP cho ảnh còn thiếu
    .venv/bin/python -m tools.memes vectors [--all]  # tính vector cho ảnh còn thiếu và cho mọi tag, để tìm tag khỏi chờ model (--all: tính lại hết)
    .venv/bin/python -m tools.memes bucket           # cập nhật loại file mà kho ảnh trên Supabase được nhận
    .venv/bin/python -m tools.memes approvals | approve <id..> | reject <id..>
"""

import json
import shutil
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

from app import config, db, imgclean, imghash, mp4, semantic, storage, tagger, vectors
from tools import video

INBOX = config.ROOT / "inbox"
PREVIEWS = config.DATA_DIR / "previews"
ALLOWED = config.ALLOWED.keys() | video.VIDEO_IN

conn = db.connect()


def view_path(row) -> str:
    """Đường dẫn ảnh trên máy (tự tải từ cloud nếu chưa có); webp/gif được đổi sang PNG để Claude xem được,
    video thành một tờ ghép 9 khung hình."""
    src = storage.local_path(row["filename"], row["blob_url"])
    if src.suffix.lower() in {".jpg", ".jpeg", ".png"}:
        return str(src)
    PREVIEWS.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() == ".mp4":
        dst = PREVIEWS / (src.stem + ".jpg")
        if not dst.exists():
            video.sheet(src, dst)
        return str(dst)
    dst = PREVIEWS / (src.stem + ".png")
    if not dst.exists():
        with Image.open(src) as im:
            im.seek(0)
            im.convert("RGB").save(dst)
    return str(dst)


def spoken(row) -> str:
    """Lời thoại của video, lưu lại cạnh tờ khung hình để lần sau khỏi nghe lại."""
    if not video.WHISPER.exists():
        return "(chưa chép được lời: thiếu model, xem mục Video trong CLAUDE.md)"
    f = PREVIEWS / (Path(row["filename"]).stem + ".txt")
    if not f.exists():
        try:
            text = video.transcript(storage.local_path(row["filename"], row["blob_url"]))
        except mp4.VideoError as e:
            return f"(không chép được lời: {e})"
        PREVIEWS.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    return f.read_text(encoding="utf-8") or "(không nghe thấy lời)"


def cmd_stats():
    r = conn.execute("""SELECT COUNT(*) total, COUNT(CASE WHEN status='done' THEN 1 END) done,
        COUNT(CASE WHEN approved=0 THEN 1 END) waiting,
        (SELECT COUNT(*) FROM dup_pairs WHERE status='open') dupes FROM memes""").fetchone()
    inbox = [p for p in INBOX.iterdir() if p.suffix.lower() in ALLOWED] if INBOX.exists() else []
    print(f"Kho: {'CLOUD (Supabase)' if config.CLOUD else 'LOCAL (data/)'}")
    print(f"Tổng: {r['total']} | đã có dữ liệu: {r['done']} | chưa phân tích: {r['total'] - r['done']} | "
          f"chờ admin duyệt: {r['waiting']} | cặp nghi trùng chưa xử lý: {r['dupes']} | ảnh trong inbox/: {len(inbox)}")


def cmd_inbox():
    INBOX.mkdir(exist_ok=True)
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
    try:
        if p.suffix.lower() in video.VIDEO_IN:
            with tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / "video.mp4"
                video.to_mp4(p, out)
                data = out.read_bytes()
                if len(data) > config.MAX_BYTES:
                    raise mp4.VideoError("Video vẫn quá nặng sau khi nén")
                dup = db.find_duplicates(conn, data, video.poster(out))
        else:
            dup = db.find_duplicates(conn, p.read_bytes())
    except (mp4.VideoError, imgclean.ImageError) as e:
        print(f"LỖI ({e}): {p.name} -> inbox/_loi/")
        _move(p, "_loi")
        return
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
        best = conn.execute("SELECT filename, blob_url FROM memes WHERE id=?", (best_id,)).fetchone()
        if best_d <= imghash.DUP_MAX and not dup["duration"]:  # video cùng hình vẫn có thể khác tiếng, để người xem lại
            dst = _move(p, "_trung")
            print(f"TRÙNG (d={best_d}) với {others}: {p.name} -> {dst}")
        else:
            dst = _move(p, "_nghi_trung")
            print(f"NGHI TRÙNG với {others}: cần so sánh {dst}  <->  {view_path(best)}")
        return
    meme_id = db.add_meme(conn, dup, p.name)
    p.unlink()  # ảnh đã nằm trong kho (và trong data/uploads/)
    row = conn.execute("SELECT filename, blob_url FROM memes WHERE id=?", (meme_id,)).fetchone()
    print(f"NHẬP #{meme_id}: {p.name} -> {view_path(row)}")


def cmd_import(path, *flags):
    import_file(Path(path), force="--force" in flags)


def cmd_approvals():
    """Ảnh user đăng đang chờ admin duyệt."""
    rows = conn.execute("""SELECT m.*, u.username FROM memes m LEFT JOIN users u ON u.id = m.uploaded_by
                           WHERE m.approved = 0 ORDER BY m.id""").fetchall()
    if not rows:
        print("Không có ảnh nào chờ admin duyệt")
    for r in rows:
        print(f"#{r['id']} [{r['status']}] bởi {r['username']} | nsfw={bool(r['nsfw'])} | {view_path(r)} | {r['title'] or '(chưa có tag)'}")


def cmd_approve(*ids):
    for i in ids:
        n = conn.execute("UPDATE memes SET approved = 1 WHERE id = ?", (i,)).rowcount
        print(f"#{i}: {'đã duyệt' if n else 'không tồn tại'}")
    conn.commit()


def cmd_reject(*ids):
    for i in ids:
        if not conn.execute("SELECT 1 FROM memes WHERE id = ? AND approved = 0", (i,)).fetchone():
            print(f"#{i}: bỏ qua (không tồn tại hoặc đã được duyệt)")
            continue
        db.delete_meme(conn, int(i))
        print(f"#{i}: đã từ chối và xoá")


def cmd_dupes():
    """Quét cả kho; cặp đã đánh dấu 'different' không hiện lại."""
    print(f"Cặp mới phát hiện: {db.scan_duplicates(conn)}")
    pairs = conn.execute("""SELECT p.distance, a.id a_id, a.filename a_f, a.blob_url a_u, b.id b_id, b.filename b_f, b.blob_url b_u
                            FROM dup_pairs p JOIN memes a ON a.id = p.a_id JOIN memes b ON b.id = p.b_id
                            WHERE p.status = 'open' ORDER BY p.distance, p.a_id""").fetchall()
    for p in pairs:
        a, b = ({"filename": p[f"{k}_f"], "blob_url": p[f"{k}_u"]} for k in "ab")
        print(f"{imghash.level(p['distance']).upper()} d={p['distance']}: #{p['a_id']} {view_path(a)}  <->  #{p['b_id']} {view_path(b)}")
    print(f"{len(pairs)} cặp cần xem" if pairs else "Không có cặp trùng nào chưa xử lý")


def cmd_thumbs():
    """Ảnh mới tự có ảnh thu nhỏ khi nhập/đăng; lệnh này bù cho ảnh cũ hoặc lần tạo bị lỗi."""
    have = storage.existing_thumbs()
    rows = [r for r in conn.execute("SELECT id, filename, blob_url FROM memes ORDER BY id").fetchall()
            if storage.thumb_name(r["filename"]) not in have or storage.has_still(r["filename"]) and storage.still_name(r["filename"]) not in have]

    def make(r) -> bool:
        try:
            src = storage.local_path(r["filename"], r["blob_url"])
            if storage.thumb_name(r["filename"]) in have:  # GIF cũ, chỉ thiếu bản tĩnh
                return storage.put_still(r["filename"], src.read_bytes())
            return storage.put_thumb(r["filename"], video.poster(src) if src.suffix == ".mp4" else src.read_bytes())
        except Exception as e:
            print(f"#{r['id']}: không đọc được ảnh gốc: {e}")
            return False

    with ThreadPoolExecutor(6) as pool:
        ok = list(pool.map(make, rows))
    print(f"Đã có sẵn {len(have)}, tạo mới {sum(ok)}/{len(rows)}")
    if not all(ok):
        print("Chưa có ảnh thu nhỏ (web dùng ảnh gốc): " + ", ".join(f"#{r['id']}" for r, o in zip(rows, ok) if not o))


def cmd_vectors(*flags):
    """`save` và sửa nhãn tự cập nhật vector; lệnh này bù cho ảnh cũ hoặc lần tính bị lỗi."""
    missing = "" if "--all" in flags else " AND id NOT IN (SELECT meme_id FROM meme_vectors)"
    rows = conn.execute(f"SELECT {db.ALL_COLUMNS} FROM memes m WHERE COALESCE(title, '') != ''{missing} ORDER BY id").fetchall()
    with ThreadPoolExecutor(4) as pool:
        jobs = list(pool.map(lambda r: vectors.store_sql(conn, db.row_to_dict(r)), rows))
    done = [j for j in jobs if len(j) > 1]
    for i in range(0, len(done), 50):
        conn.batch([stmt for job in done[i:i + 50] for stmt in job])
    print(f"Đã tính vector cho {len(done)}/{len(rows)} ảnh")

    if "--all" in flags:
        conn.execute("DELETE FROM query_vectors")
        conn.commit()
    have = {r["hash"] for r in conn.execute("SELECT hash FROM query_vectors")}
    memes = [db.row_to_dict(r) for r in conn.execute(f"SELECT {db.ALL_COLUMNS} FROM memes m WHERE COALESCE(title, '') != ''").fetchall()]
    texts = {vectors._normal(t) for m in memes for t in
             [*m["keywords_vi"], *m["tags"], *m["characters"], *m["type"], *m["use_cases"], m["template"] or ""]}
    texts |= {" ".join(term) for term, groups in semantic.table().terms.items() if groups}
    texts = sorted(t for t in texts if len(t) >= 2 and vectors._key(t) not in have)
    with ThreadPoolExecutor(4) as pool:
        pairs = [(t, v) for t, v in zip(texts, pool.map(vectors.query, texts)) if v]
    for i in range(0, len(pairs), 200):
        conn.batch([vectors.remember_sql(conn, pairs[i:i + 200])])
    print(f"Đã lưu sẵn vector cho {len(pairs)} câu tìm")


def cmd_bucket():
    if not config.CLOUD:
        sys.exit("Kho đang là LOCAL, không có bucket")
    storage.setup_bucket()
    print("Đã cập nhật: bucket nhận ảnh và video MP4")


def cmd_different(a, b):
    print("Đã ghi: không trùng" if db.mark_different(conn, int(a), int(b)) else "Cặp này không có trong sổ (chạy dupes trước)")


def cmd_merge(keep, drop):
    ok = db.merge_duplicate(conn, int(keep), int(drop))
    print(f"Đã giữ #{keep}, xoá #{drop}" if ok else "Không tìm thấy một trong hai ảnh")


def cmd_todo(limit="1000000"):
    rows = conn.execute("SELECT * FROM memes WHERE status != 'done'"
                        " ORDER BY id LIMIT ?", (int(limit),)).fetchall()
    if not rows:
        print("Mọi ảnh trong kho đều đã có dữ liệu")
    for r in rows:
        path = view_path(r)
        sound = r["duration"] and video.probe(storage.local_path(r["filename"], r["blob_url"]))["audio"]
        kind = f" | VIDEO {r['duration']:.1f}s, {'CÓ TIẾNG' if sound else 'không tiếng'}, 9 khung hình" if r["duration"] else ""
        print(f"#{r['id']} {path}{kind} | tên gốc: {r['original_name'] or '?'}")
        if db.hand_labeled(r):
            print(f"    ĐÃ CÓ NHÃN NHẬP TAY: giữ lại, chỉ bổ sung (xem bằng `show {r['id']}`)")
        if sound:
            print("    LỜI THOẠI (máy nghe, có thể sai):\n" + "\n".join("    " + s for s in spoken(r).splitlines()))


def cmd_show(meme_id):
    r = conn.execute(f"SELECT {db.ALL_COLUMNS} FROM memes m WHERE m.id=?", (meme_id,)).fetchone()
    if not r:
        sys.exit(f"Không có meme #{meme_id}")
    d = db.row_to_dict(r)
    d["view_path"] = view_path(r)
    if r["duration"]:
        d["spoken"] = spoken(r)
    print(json.dumps(d, ensure_ascii=False, indent=1))


def cmd_save(meme_id, src):
    if not conn.execute("SELECT 1 FROM memes WHERE id=?", (meme_id,)).fetchone():
        sys.exit(f"Không có meme #{meme_id}")
    raw = json.loads(sys.stdin.read() if src == "-" else Path(src).read_text(encoding="utf-8"))
    try:
        data = tagger.normalize(raw)
    except ValueError as e:
        sys.exit(f"Chưa lưu gì. {e}")
    db.save_analysis(conn, int(meme_id), data)
    print(f"Đã lưu #{meme_id}: {data['title']} | {', '.join(f'{t} {w}' for t, w in data['tags'].items())}")


def cmd_tags(*src):
    """Không tham số: thống kê 50 tag. Có file: thay tag của nhiều ảnh, không đụng nhãn khác. Sai một chỗ thì không lưu gì."""
    if not src:
        rows = {r["tag"]: r for r in conn.execute("SELECT tag, COUNT(*) n, COUNT(CASE WHEN weight >= 7 THEN 1 END) strong FROM meme_tags GROUP BY tag").fetchall()}
        for t, (about, _) in tagger.TAGS.items():
            print(f"{t:12} {rows[t]['n'] if t in rows else 0:4} ảnh, {rows[t]['strong'] if t in rows else 0:4} ảnh từ 7 điểm | {about}")
        lost = conn.execute("SELECT id FROM memes WHERE status = 'done' AND id NOT IN (SELECT meme_id FROM meme_tags) ORDER BY id").fetchall()
        print("Ảnh có dữ liệu mà chưa có tag: " + (", ".join(f"#{r['id']}" for r in lost) or "không có"))
        return
    raw = json.loads(sys.stdin.read() if src[0] == "-" else Path(src[0]).read_text(encoding="utf-8"))
    known = {r["id"] for r in conn.execute("SELECT id FROM memes")}
    new, bad = {}, []
    for key, tags in raw.items():
        try:
            if int(key) not in known:
                raise ValueError("không có ảnh này")
            new[int(key)] = tagger.tags(tags)
        except ValueError as e:
            bad.append(f"#{key}: {e}")
    if bad:
        sys.exit("Chưa lưu gì.\n" + "\n".join(bad[:20]))
    if new:
        conn.batch([stmt for i, tags in new.items() for stmt in db.tag_sql(i, tags)])
    print(f"Đã gắn tag cho {len(new)} ảnh")


if __name__ == "__main__":
    cmds = {"stats": cmd_stats, "inbox": cmd_inbox, "todo": cmd_todo, "show": cmd_show, "save": cmd_save, "tags": cmd_tags,
            "different": cmd_different, "merge": cmd_merge, "import": cmd_import, "dupes": cmd_dupes, "thumbs": cmd_thumbs, "vectors": cmd_vectors, "bucket": cmd_bucket,
            "approvals": cmd_approvals, "approve": cmd_approve, "reject": cmd_reject}
    if len(sys.argv) < 2 or sys.argv[1] not in cmds:
        sys.exit(__doc__)
    cmds[sys.argv[1]](*sys.argv[2:])
