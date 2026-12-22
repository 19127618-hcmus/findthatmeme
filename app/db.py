import hashlib
import io
import json
import re
import sqlite3
from pathlib import Path

from PIL import Image, ImageOps

from . import config, imghash, storage

SCHEMA = """
CREATE TABLE IF NOT EXISTS memes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    filename    TEXT NOT NULL,
    sha256      TEXT NOT NULL UNIQUE,
    status      TEXT NOT NULL DEFAULT 'review',    -- review = chờ Claude phân tích | done = đã có dữ liệu
    error       TEXT,
    title       TEXT, description TEXT, ocr_text TEXT, template TEXT,
    category    TEXT, language TEXT, nsfw INTEGER DEFAULT 0,
    characters  TEXT DEFAULT '[]', emotions TEXT DEFAULT '[]',
    keywords_vi TEXT DEFAULT '[]', keywords_en TEXT DEFAULT '[]',
    use_cases   TEXT DEFAULT '[]', user_tags TEXT DEFAULT '[]',
    created_at  TEXT DEFAULT (datetime('now')),
    verified    INTEGER DEFAULT 0,
    verified_at TEXT,
    phash TEXT, dhash TEXT,                        -- perceptual hash chống trùng (app/imghash.py)
    original_name TEXT,                            -- tên file gốc, gợi ý khi gắn tag
    width INTEGER, height INTEGER,
    approved    INTEGER NOT NULL DEFAULT 1,
    uploaded_by INTEGER,
    blob_url    TEXT                               -- URL trên Vercel Blob, NULL = ảnh nằm ở data/uploads
);
-- Sổ ghi chú các cặp ảnh trùng/nghi trùng, luôn lưu a_id < b_id
CREATE TABLE IF NOT EXISTS dup_pairs (
    a_id        INTEGER NOT NULL,
    b_id        INTEGER NOT NULL,
    distance    INTEGER NOT NULL,
    status      TEXT NOT NULL DEFAULT 'open',      -- open | different (đã xem, không trùng) | merged (đã xoá bớt 1 ảnh)
    note        TEXT,
    created_at  TEXT DEFAULT (datetime('now')),
    resolved_at TEXT,
    PRIMARY KEY (a_id, b_id)
);
-- remove_diacritics 2: gõ "meo buon" vẫn tìm ra "mèo buồn"
CREATE VIRTUAL TABLE IF NOT EXISTS memes_fts USING fts5(
    title, description, ocr_text, template, category, characters,
    emotions, keywords, use_cases,
    tokenize = "unicode61 remove_diacritics 2"
);
"""

JSON_FIELDS = ("characters", "emotions", "keywords_vi", "keywords_en", "use_cases", "user_tags")
# Cột thêm dần sau này -> tự bổ sung cho DB cũ
LATER_COLUMNS = {
    "verified": "INTEGER DEFAULT 0", "verified_at": "TEXT", "phash": "TEXT", "dhash": "TEXT",
    "original_name": "TEXT", "width": "INTEGER", "height": "INTEGER",
    "approved": "INTEGER NOT NULL DEFAULT 1", "uploaded_by": "INTEGER", "blob_url": "TEXT",
}


class LocalConnection(sqlite3.Connection):
    def batch(self, stmts) -> list:
        """Chạy các (sql, params) trong một giao dịch - cùng giao diện với TursoConnection.batch."""
        try:
            out = [self.execute(sql, params) for sql, params in stmts]
            self.commit()
            return out
        except Exception:
            self.rollback()
            raise


def split_sql(script: str) -> list[str]:
    out, buf = [], ""
    for line in script.splitlines():
        buf += line.split("--")[0] + "\n"
        if sqlite3.complete_statement(buf):
            out.append(buf.strip())
            buf = ""
    return out


def connect_local(path: Path | None = None) -> LocalConnection:
    path = path or config.DATA_DIR / "memes.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False, factory=LocalConnection)
    conn.row_factory = sqlite3.Row
    return conn


def connect():
    """Kho đang dùng: Turso nếu có TURSO_DATABASE_URL, không thì SQLite local."""
    if config.CLOUD:
        from .turso import TursoConnection
        conn = TursoConnection(config.TURSO_URL, config.TURSO_TOKEN)
    else:
        conn = connect_local()
    init(conn)
    return conn


def init(conn) -> None:
    from . import auth
    column_sql = "SELECT name FROM pragma_table_info('memes')"
    if "blob_url" in {r["name"] for r in conn.execute(column_sql)}:
        return  # đã là schema mới nhất - khởi động nguội trên Vercel chỉ tốn 1 lượt mạng
    conn.batch([(s, ()) for s in split_sql(SCHEMA + auth.SCHEMA)])
    cols = {r["name"] for r in conn.execute(column_sql)}
    for name, decl in LATER_COLUMNS.items():
        if name not in cols:
            conn.execute(f"ALTER TABLE memes ADD COLUMN {name} {decl}")
    if "blob_url" not in cols:  # DB từ bản cũ: không còn model tự động, ảnh đang chờ/lỗi chuyển cho Claude
        conn.execute("UPDATE memes SET status='review', error=NULL WHERE status IN ('pending', 'error')")
    conn.commit()


def image_size(data: bytes) -> tuple[int, int] | tuple[None, None]:
    try:
        with Image.open(io.BytesIO(data)) as im:
            return (ImageOps.exif_transpose(im) or im).size
    except Exception:
        return None, None


def find_duplicates(conn, data: bytes) -> dict:
    """Kiểm tra trùng cho ảnh mới. Trả về {"exact": id|None, "similar": [(id, distance)], "hashes": (ph, dh)}."""
    digest = hashlib.sha256(data).hexdigest()
    cands = imghash.compute_with_mirror(Image.open(io.BytesIO(data)))
    rows = conn.execute("SELECT id, sha256, phash, dhash FROM memes").fetchall()
    exact = next((r["id"] for r in rows if r["sha256"] == digest), None)
    similar = imghash.find_similar(cands, [(r["id"], r["phash"], r["dhash"]) for r in rows])
    return {"sha256": digest, "exact": exact, "similar": similar, "hashes": cands[0]}


def add_meme(conn, data: bytes, ext: str, dup: dict, original_name: str, approved: int = 1,
             uploaded_by: int | None = None) -> int:
    """Lưu ảnh + thêm vào kho ở trạng thái chờ Claude. Nếu giống ảnh có sẵn (đã được --force) thì ghi vào sổ trùng.
    Ném sqlite3.IntegrityError nếu vừa có người đăng đúng ảnh này."""
    filename = f"{dup['sha256'][:16]}{ext.lower().replace('.jpeg', '.jpg')}"
    url = storage.put(filename, data)
    w, h = image_size(data)
    meme_id = conn.execute(
        "INSERT INTO memes(filename, sha256, phash, dhash, status, original_name, approved, uploaded_by, width, height,"
        " blob_url) VALUES (?,?,?,?,'review',?,?,?,?,?,?)",
        (filename, dup["sha256"], *dup["hashes"], original_name, approved, uploaded_by, w, h, url)).lastrowid
    conn.commit()
    note_pairs(conn, [(meme_id, other, d) for other, d in dup["similar"]])
    return meme_id


def delete_meme(conn, meme_id: int) -> bool:
    row = conn.execute("SELECT filename, blob_url FROM memes WHERE id=?", (meme_id,)).fetchone()
    if not row:
        return False
    conn.batch([
        ("DELETE FROM memes WHERE id=?", (meme_id,)),
        ("DELETE FROM memes_fts WHERE rowid=?", (meme_id,)),
        ("DELETE FROM dup_pairs WHERE status != 'merged' AND (a_id=? OR b_id=?)", (meme_id, meme_id)),
    ])
    storage.delete(row["filename"], row["blob_url"])
    return True


# ---------- Sổ ảnh trùng ----------

def note_pairs(conn, pairs) -> None:
    """Ghi các cặp (id, id, khoảng cách); cặp đã ghi/đã xử lý thì giữ nguyên."""
    if pairs:
        conn.batch([("INSERT OR IGNORE INTO dup_pairs(a_id, b_id, distance) VALUES (?,?,?)",
                     (min(a, b), max(a, b), d)) for a, b, d in pairs])


def scan_duplicates(conn) -> int:
    """So mọi cặp ảnh trong kho, ghi cặp mới vào sổ. Trả về số cặp mới."""
    rows = conn.execute("SELECT id, phash, dhash FROM memes WHERE phash IS NOT NULL ORDER BY id").fetchall()
    known = {(r["a_id"], r["b_id"]) for r in conn.execute("SELECT a_id, b_id FROM dup_pairs")}
    items = [(r["id"], int(r["phash"], 16), int(r["dhash"], 16)) for r in rows]
    new = []
    for i, (a, pa, da) in enumerate(items):
        for b, pb, dd in items[i + 1:]:
            d = max((pa ^ pb).bit_count(), (da ^ dd).bit_count())
            if d <= imghash.SIMILAR_MAX and (a, b) not in known:
                new.append((a, b, d))
    note_pairs(conn, new)
    return len(new)


def open_pairs(conn) -> list[dict]:
    pairs = conn.execute("SELECT * FROM dup_pairs WHERE status='open' ORDER BY distance, a_id").fetchall()
    ids = sorted({i for p in pairs for i in (p["a_id"], p["b_id"])})
    if not ids:
        return []
    rows = conn.execute(f"SELECT * FROM memes WHERE id IN ({','.join('?' * len(ids))})", ids).fetchall()
    memes = {r["id"]: row_to_dict(r) for r in rows}
    return [{"distance": p["distance"], "level": imghash.level(p["distance"]), "a": memes[p["a_id"]], "b": memes[p["b_id"]]}
            for p in pairs if p["a_id"] in memes and p["b_id"] in memes]


def mark_different(conn, x: int, y: int) -> bool:
    """Đã xem bằng mắt: hai ảnh khác nhau -> không báo lại cặp này nữa."""
    n = conn.execute("UPDATE dup_pairs SET status='different', resolved_at=datetime('now') WHERE a_id=? AND b_id=?"
                     " AND status != 'merged'", (min(x, y), max(x, y))).rowcount
    conn.commit()
    return n > 0


TAG_COLUMNS = ("title", "description", "ocr_text", "template", "category", "language", "nsfw", "characters", "emotions",
               "keywords_vi", "keywords_en", "use_cases", "verified", "verified_at", "status")


def merge_duplicate(conn, keep: int, drop: int) -> bool:
    """Giữ một ảnh, xoá ảnh kia. Ảnh giữ lại nhận dữ liệu phân tích (nếu nó chưa có) và tag thủ công của ảnh bị xoá."""
    k, d = (conn.execute("SELECT * FROM memes WHERE id=?", (i,)).fetchone() for i in (keep, drop))
    if not k or not d or keep == drop:
        return False
    tags = sorted(set(json.loads(k["user_tags"] or "[]")) | set(json.loads(d["user_tags"] or "[]")))
    sets = {"user_tags": json.dumps(tags, ensure_ascii=False), "approved": max(k["approved"], d["approved"])}
    if k["status"] != "done" and d["status"] == "done":
        sets |= {c: d[c] for c in TAG_COLUMNS}
    conn.batch([
        (f"UPDATE memes SET {', '.join(c + '=?' for c in sets)} WHERE id=?", (*sets.values(), keep)),
        ("INSERT INTO dup_pairs(a_id, b_id, distance, status, note, resolved_at) VALUES (?,?,?,'merged',?,datetime('now'))"
         " ON CONFLICT(a_id, b_id) DO UPDATE SET status='merged', note=excluded.note, resolved_at=excluded.resolved_at",
         (min(keep, drop), max(keep, drop), imghash.distance((k["phash"], k["dhash"]), (d["phash"], d["dhash"])),
          f"giữ #{keep}, xoá #{drop} ({d['original_name'] or d['filename']})")),
    ])
    reindex(conn, keep)
    return delete_meme(conn, drop)


def row_to_dict(row) -> dict:
    d = dict(row)
    for f in JSON_FIELDS:
        d[f] = json.loads(d.get(f) or "[]")
    d["nsfw"] = bool(d.get("nsfw"))
    d["verified"] = bool(d.get("verified"))
    d["approved"] = bool(d.get("approved", 1))
    d["url"] = d.pop("blob_url", None) or f"/uploads/{d['filename']}"
    for k in ("phash", "dhash", "sha256"):
        d.pop(k, None)
    return d


def fts_insert(row) -> tuple[str, list]:
    """(sql, params) thêm một meme vào chỉ mục tìm kiếm."""
    m = row_to_dict(row)

    # Đ/đ không bị remove_diacritics xử lý -> thêm bản "d" để "dang yeu" khớp "đáng yêu"
    def j(items):
        s = " | ".join(items)
        return s + " | " + s.replace("đ", "d").replace("Đ", "D") if re.search("[đĐ]", s) else s

    return ("INSERT INTO memes_fts(rowid, title, description, ocr_text, template, category,"
            " characters, emotions, keywords, use_cases) VALUES (?,?,?,?,?,?,?,?,?,?)", [
                m["id"], j([m["title"] or ""]), j([m["description"] or ""]), j([m["ocr_text"] or ""]),
                m["template"] or "", m["category"] or "", j(m["characters"]), j(m["emotions"]),
                j(m["keywords_vi"] + m["keywords_en"] + m["user_tags"]), j(m["use_cases"])])


def reindex(conn, meme_id: int) -> None:
    row = conn.execute("SELECT * FROM memes WHERE id=?", (meme_id,)).fetchone()
    conn.batch([("DELETE FROM memes_fts WHERE rowid=?", (meme_id,)), fts_insert(row)])


def save_analysis(conn, meme_id: int, r: dict) -> None:
    """Lưu dữ liệu phân tích do Claude viết."""
    conn.execute(
        """UPDATE memes SET status='done', error=NULL, title=?, description=?, ocr_text=?,
           template=?, category=?, language=?, nsfw=?, characters=?, emotions=?,
           keywords_vi=?, keywords_en=?, use_cases=?, verified=1,
           verified_at=datetime('now') WHERE id=?""",
        (
            r["title"], r["description"], r["ocr_text"], r["template"], r["category"],
            r["language"], int(r["nsfw"]), json.dumps(r["characters"], ensure_ascii=False),
            json.dumps(r["emotions"], ensure_ascii=False), json.dumps(r["keywords_vi"], ensure_ascii=False),
            json.dumps(r["keywords_en"], ensure_ascii=False), json.dumps(r["use_cases"], ensure_ascii=False),
            meme_id,
        ),
    )
    conn.commit()
    reindex(conn, meme_id)


def build_fts_query(q: str) -> str:
    """Biến chuỗi người dùng gõ thành truy vấn FTS5 an toàn: mỗi từ khớp tiền tố, AND với nhau."""
    q = q.replace("đ", "d").replace("Đ", "D")
    words = re.findall(r"\w+", q, flags=re.UNICODE)
    # Từ ngắn (vd "hả", "ủa") khớp chính xác; từ dài mới khớp tiền tố, tránh "ha" khớp cả "hàng", "hành"...
    return " ".join(f'"{w}"*' if len(w) >= 3 else f'"{w}"' for w in words)
