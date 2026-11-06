import json
import re
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "memes.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS memes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    filename    TEXT NOT NULL,
    sha256      TEXT NOT NULL UNIQUE,
    status      TEXT NOT NULL DEFAULT 'pending',   -- pending | done | error
    error       TEXT,
    title       TEXT, description TEXT, ocr_text TEXT, template TEXT,
    category    TEXT, language TEXT, nsfw INTEGER DEFAULT 0,
    characters  TEXT DEFAULT '[]', emotions TEXT DEFAULT '[]',
    keywords_vi TEXT DEFAULT '[]', keywords_en TEXT DEFAULT '[]',
    use_cases   TEXT DEFAULT '[]', user_tags TEXT DEFAULT '[]',
    created_at  TEXT DEFAULT (datetime('now')),
    verified    INTEGER DEFAULT 0,   -- 1 = Claude đã kiểm tra/gắn tag thủ công
    verified_at TEXT
);
-- remove_diacritics 2: gõ "meo buon" vẫn tìm ra "mèo buồn"
CREATE VIRTUAL TABLE IF NOT EXISTS memes_fts USING fts5(
    title, description, ocr_text, template, category, characters,
    emotions, keywords, use_cases,
    tokenize = "unicode61 remove_diacritics 2"
);
"""

JSON_FIELDS = ("characters", "emotions", "keywords_vi", "keywords_en", "use_cases", "user_tags")


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    # Migration cho DB tạo trước khi có cột verified
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(memes)")}
    if "verified" not in cols:
        conn.execute("ALTER TABLE memes ADD COLUMN verified INTEGER DEFAULT 0")
        conn.execute("ALTER TABLE memes ADD COLUMN verified_at TEXT")
    if "phash" not in cols:  # perceptual hash chống trùng (xem app/imghash.py)
        conn.execute("ALTER TABLE memes ADD COLUMN phash TEXT")
        conn.execute("ALTER TABLE memes ADD COLUMN dhash TEXT")
    if "original_name" not in cols:  # tên file gốc - gợi ý hữu ích khi gắn tag
        conn.execute("ALTER TABLE memes ADD COLUMN original_name TEXT")
    if "width" not in cols:  # kích thước ảnh để giao diện xếp lưới masonry trước khi ảnh tải xong
        conn.execute("ALTER TABLE memes ADD COLUMN width INTEGER")
        conn.execute("ALTER TABLE memes ADD COLUMN height INTEGER")
    conn.commit()
    return conn


def image_size(path) -> tuple[int, int] | tuple[None, None]:
    from PIL import Image, ImageOps
    try:
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im) or im
            return im.size
    except Exception:
        return None, None


def backfill_sizes(conn: sqlite3.Connection, upload_dir: Path) -> int:
    rows = conn.execute("SELECT id, filename FROM memes WHERE width IS NULL").fetchall()
    for r in rows:
        w, h = image_size(upload_dir / r["filename"])
        conn.execute("UPDATE memes SET width=?, height=? WHERE id=?", (w, h, r["id"]))
    conn.commit()
    return len(rows)


def backfill_hashes(conn: sqlite3.Connection, upload_dir: Path) -> int:
    from . import imghash
    rows = conn.execute("SELECT id, filename FROM memes WHERE phash IS NULL").fetchall()
    for r in rows:
        try:
            ph, dh = imghash.compute(upload_dir / r["filename"])
            conn.execute("UPDATE memes SET phash=?, dhash=? WHERE id=?", (ph, dh, r["id"]))
        except Exception:
            pass
    conn.commit()
    return len(rows)


def find_duplicates(conn: sqlite3.Connection, data: bytes, exclude_id: int | None = None) -> dict:
    """Kiểm tra trùng cho ảnh mới. Trả về {"exact": id|None, "similar": [(id, distance)], "hashes": (ph, dh)}."""
    import hashlib
    import io

    from PIL import Image

    from . import imghash
    digest = hashlib.sha256(data).hexdigest()
    exact = conn.execute("SELECT id FROM memes WHERE sha256=?", (digest,)).fetchone()
    cands = imghash.compute_with_mirror(Image.open(io.BytesIO(data)))
    rows = conn.execute("SELECT id, phash, dhash FROM memes WHERE id IS NOT ?", (exclude_id,)).fetchall()
    similar = imghash.find_similar(cands, [(r["id"], r["phash"], r["dhash"]) for r in rows])
    return {"sha256": digest, "exact": exact["id"] if exact else None, "similar": similar, "hashes": cands[0]}


def row_to_dict(row: sqlite3.Row) -> dict:
    d = dict(row)
    for f in JSON_FIELDS:
        d[f] = json.loads(d.get(f) or "[]")
    d["nsfw"] = bool(d.get("nsfw"))
    d["verified"] = bool(d.get("verified"))
    d["approved"] = bool(d.get("approved", 1))
    d.pop("phash", None)
    d.pop("dhash", None)
    return d


def reindex(conn: sqlite3.Connection, meme_id: int) -> None:
    m = row_to_dict(conn.execute("SELECT * FROM memes WHERE id=?", (meme_id,)).fetchone())
    # Đ/đ không bị remove_diacritics xử lý -> thêm bản "d" để "dang yeu" khớp "đáng yêu"
    def j(items):
        s = " | ".join(items)
        return s + " | " + s.replace("đ", "d").replace("Đ", "D") if re.search("[đĐ]", s) else s

    conn.execute("DELETE FROM memes_fts WHERE rowid=?", (meme_id,))
    conn.execute(
        "INSERT INTO memes_fts(rowid, title, description, ocr_text, template, category,"
        " characters, emotions, keywords, use_cases) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            meme_id, j([m["title"] or ""]), j([m["description"] or ""]), j([m["ocr_text"] or ""]),
            m["template"] or "", m["category"] or "", j(m["characters"]), j(m["emotions"]),
            j(m["keywords_vi"] + m["keywords_en"] + m["user_tags"]), j(m["use_cases"]),
        ),
    )
    conn.commit()


def save_analysis(conn: sqlite3.Connection, meme_id: int, r: dict, verified: bool = False) -> None:
    """Lưu kết quả phân tích. Model tự động -> verified=0; Claude duyệt -> verified=1."""
    conn.execute(
        """UPDATE memes SET status='done', error=NULL, title=?, description=?, ocr_text=?,
           template=?, category=?, language=?, nsfw=?, characters=?, emotions=?,
           keywords_vi=?, keywords_en=?, use_cases=?, verified=?,
           verified_at=CASE WHEN ? THEN datetime('now') ELSE NULL END WHERE id=?""",
        (
            r["title"], r["description"], r["ocr_text"], r["template"], r["category"],
            r["language"], int(r["nsfw"]), json.dumps(r["characters"], ensure_ascii=False),
            json.dumps(r["emotions"], ensure_ascii=False), json.dumps(r["keywords_vi"], ensure_ascii=False),
            json.dumps(r["keywords_en"], ensure_ascii=False), json.dumps(r["use_cases"], ensure_ascii=False),
            int(verified), int(verified), meme_id,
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
