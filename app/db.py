import hashlib
import io
import json
import re
import sqlite3
import unicodedata
from pathlib import Path

from . import config, storage

# Pillow, numpy (và imghash dùng chúng) chỉ được import bên trong hàm: xem và tìm kiếm không cần, đỡ RAM và khởi động nhanh hơn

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
    blob_url    TEXT,                              -- URL trên Supabase Storage, NULL = ảnh nằm ở data/uploads
    duration    REAL                               -- số giây của video, NULL = ảnh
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
"""

# Chỉ mục tìm kiếm không dấu: gõ "meo buon" vẫn tìm ra "mèo buồn"
FTS_SQLITE = """
CREATE VIRTUAL TABLE IF NOT EXISTS memes_fts USING fts5(
    title, description, ocr_text, template, category, characters,
    emotions, keywords, use_cases,
    tokenize = "unicode61 remove_diacritics 2"
);
CREATE TABLE IF NOT EXISTS meme_vectors (meme_id INTEGER PRIMARY KEY, vec TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS query_vectors (hash TEXT PRIMARY KEY, vec TEXT NOT NULL, created_at TEXT DEFAULT (datetime('now')));
"""
# Postgres: chữ được bỏ dấu sẵn trong Python (fold). Bật RLS không kèm policy để API công khai của Supabase
# không đọc được bảng nào; app kết nối bằng chủ sở hữu bảng nên không bị ảnh hưởng.
FTS_PG = """
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;
CREATE TABLE IF NOT EXISTS meme_vectors (meme_id BIGINT PRIMARY KEY, vec extensions.vector(768) NOT NULL);
CREATE TABLE IF NOT EXISTS query_vectors (hash TEXT PRIMARY KEY, vec extensions.vector(768) NOT NULL, created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS memes_fts (rowid BIGINT PRIMARY KEY, doc TSVECTOR NOT NULL);
CREATE INDEX IF NOT EXISTS memes_fts_doc ON memes_fts USING gin(doc);
CREATE UNIQUE INDEX IF NOT EXISTS users_username_lower ON users(lower(username));
""" + "".join(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY;\n"
              for t in ("memes", "memes_fts", "meme_vectors", "query_vectors", "dup_pairs", "users", "sessions", "login_fails"))

JSON_FIELDS = ("characters", "emotions", "keywords_vi", "keywords_en", "use_cases", "user_tags")
# Cột thêm dần sau này -> tự bổ sung cho DB cũ
LATER_COLUMNS = {
    "verified": "INTEGER DEFAULT 0", "verified_at": "TEXT", "phash": "TEXT", "dhash": "TEXT",
    "original_name": "TEXT", "width": "INTEGER", "height": "INTEGER",
    "approved": "INTEGER NOT NULL DEFAULT 1", "uploaded_by": "INTEGER", "blob_url": "TEXT",
    "duration": "REAL",
}


class LocalConnection(sqlite3.Connection):
    kind = "sqlite"

    def columns(self, table: str) -> set[str]:
        return {r["name"] for r in self.execute(f"PRAGMA table_info({table})")}

    def batch(self, stmts) -> list:
        """Chạy các (sql, params) trong một giao dịch - cùng giao diện với PgConnection.batch."""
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
    """Kho đang dùng: Supabase nếu có SUPABASE_DB_URL, không thì SQLite local."""
    if config.CLOUD:
        from .pg import PgConnection
        conn = PgConnection(config.SUPABASE_DB_URL)
    else:
        conn = connect_local()
    init(conn)
    return conn


def init(conn) -> None:
    from . import auth
    if "duration" in conn.columns("memes"):  # cột thêm sau cùng
        return  # đã là schema mới nhất - khởi động nguội trên Vercel chỉ tốn 1 lượt mạng
    script = SCHEMA + auth.SCHEMA + (FTS_PG if conn.kind == "pg" else FTS_SQLITE)
    # Khoá để hai máy chủ khởi động cùng lúc không tạo bảng chồng nhau
    lock = [("SELECT pg_advisory_xact_lock(7463)", ())] if conn.kind == "pg" else []
    conn.batch(lock + [(s, ()) for s in split_sql(script)])
    cols = conn.columns("memes")
    guard = "IF NOT EXISTS " if conn.kind == "pg" else ""
    conn.batch(lock + [(f"ALTER TABLE memes ADD COLUMN {guard}{name} {decl}", ())
                       for name, decl in LATER_COLUMNS.items() if name not in cols])
    if "blob_url" not in cols:  # DB từ bản cũ: không còn model tự động, ảnh đang chờ/lỗi chuyển cho Claude
        conn.execute("UPDATE memes SET status='review', error=NULL WHERE status IN ('pending', 'error')")
    conn.commit()


# Pillow chỉ được giải mã đúng các định dạng này; bộ đọc của định dạng lạ (TIFF, EPS...) hay có lỗ hổng
FORMATS = {"JPEG": ".jpg", "MPO": ".jpg", "PNG": ".png", "GIF": ".gif", "WEBP": ".webp"}
MAX_PIXELS = 40_000_000  # ảnh vài trăm KB có thể bung ra hàng trăm triệu điểm ảnh, làm máy chủ hết RAM


def image_size(data: bytes) -> tuple[int, int] | tuple[None, None]:
    from PIL import Image, ImageOps
    try:
        with Image.open(io.BytesIO(data)) as im:
            return (ImageOps.exif_transpose(im) or im).size
    except Exception:
        return None, None


SAME_LENGTH = 1.0  # giây: hai video chỉ được coi là có thể trùng khi dài gần bằng nhau


def _comparable(a: float | None, b: float | None) -> bool:
    """Ảnh chỉ so với ảnh, video với video cùng độ dài: nhiều video dùng chung một cảnh nhưng khác tiếng, khác lời."""
    return a is None and b is None or a is not None and b is not None and abs(a - b) <= SAME_LENGTH


def find_duplicates(conn, data: bytes, poster: bytes | None = None) -> dict:
    """Kiểm tra trùng cho ảnh mới. Trả về {"exact": id|None, "similar": [(id, distance)], "hashes": (ph, dh),
    "sha256", "ext", "data", "size", "duration", "poster"};
    data là file đã bỏ thông tin ẩn, ext theo nội dung thật. Ném ValueError/OSError nếu không dùng được.
    poster: ảnh khung hình chính giữa, có nghĩa data là video; hash tính trên ảnh này."""
    from PIL import Image

    from . import imgclean, imghash, mp4
    video = mp4.clean(data) if poster else None
    with Image.open(io.BytesIO(poster or data), formats=["JPEG", "PNG", "GIF", "WEBP"]) as im:  # JPEG gồm cả MPO
        if im.width * im.height > MAX_PIXELS:
            raise ValueError("Ảnh có quá nhiều điểm ảnh")
        ext = ".mp4" if video else FORMATS[im.format]
        clean = video["data"] if video else imgclean.clean(data, ext, im.getexif().get(0x0112, 1))
        cands = imghash.compute_with_mirror(im)
    digest = hashlib.sha256(clean).hexdigest()
    same = {digest, hashlib.sha256(data).hexdigest()}  # ảnh cũ trong kho được băm khi còn nguyên thông tin ẩn
    rows = conn.execute("SELECT id, sha256, phash, dhash, duration FROM memes").fetchall()
    duration = video and video["duration"]
    exact = next((r["id"] for r in rows if r["sha256"] in same), None)
    similar = imghash.find_similar(cands, [(r["id"], r["phash"], r["dhash"]) for r in rows if _comparable(duration, r["duration"])])
    return {"data": clean, "ext": ext, "sha256": digest, "exact": exact, "similar": similar, "hashes": cands[0], "poster": poster,
            "size": (video["width"], video["height"]) if video else image_size(clean), "duration": duration}


def add_meme(conn, dup: dict, original_name: str, approved: int = 1,
             uploaded_by: int | None = None) -> int:
    """Lưu ảnh (dup: kết quả của find_duplicates) + thêm vào kho ở trạng thái chờ Claude. Nếu giống ảnh có sẵn (đã được --force) thì ghi vào sổ trùng.
    Ném sqlite3.IntegrityError nếu vừa có người đăng đúng ảnh này."""
    data, filename = dup["data"], f"{dup['sha256'][:16]}{dup['ext']}"
    url = storage.put(filename, data, dup["poster"])
    meme_id = conn.execute(
        "INSERT INTO memes(filename, sha256, phash, dhash, status, original_name, approved, uploaded_by, width, height,"
        " blob_url, duration) VALUES (?,?,?,?,'review',?,?,?,?,?,?,?) RETURNING id",
        (filename, dup["sha256"], *dup["hashes"], original_name, approved, uploaded_by, *dup["size"], url,
         dup["duration"])).fetchone()["id"]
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
        ("DELETE FROM meme_vectors WHERE meme_id=?", (meme_id,)),
        ("DELETE FROM dup_pairs WHERE status != 'merged' AND (a_id=? OR b_id=?)", (meme_id, meme_id)),
    ])
    storage.delete(row["filename"], row["blob_url"])
    return True


# ---------- Sổ ảnh trùng ----------

def note_pairs(conn, pairs) -> None:
    """Ghi các cặp (id, id, khoảng cách); cặp đã ghi/đã xử lý thì giữ nguyên."""
    if pairs:
        conn.batch([("INSERT INTO dup_pairs(a_id, b_id, distance) VALUES (?,?,?) ON CONFLICT DO NOTHING",
                     (min(a, b), max(a, b), d)) for a, b, d in pairs])


def scan_duplicates(conn) -> int:
    """So mọi cặp ảnh trong kho, ghi cặp mới vào sổ. Trả về số cặp mới."""
    from . import imghash
    rows = conn.execute("SELECT id, phash, dhash, duration FROM memes WHERE phash IS NOT NULL ORDER BY id").fetchall()
    known = {(r["a_id"], r["b_id"]) for r in conn.execute("SELECT a_id, b_id FROM dup_pairs")}
    items = [(r["id"], int(r["phash"], 16), int(r["dhash"], 16), r["duration"]) for r in rows]
    new = []
    for i, (a, pa, da, ta) in enumerate(items):
        for b, pb, dd, tb in items[i + 1:]:
            d = max((pa ^ pb).bit_count(), (da ^ dd).bit_count())
            if d <= imghash.SIMILAR_MAX and (a, b) not in known and _comparable(ta, tb):
                new.append((a, b, d))
    note_pairs(conn, new)
    return len(new)


def open_pairs(conn) -> list[dict]:
    from . import imghash
    pairs = conn.execute("SELECT * FROM dup_pairs WHERE status='open' ORDER BY distance, a_id").fetchall()
    ids = sorted({i for p in pairs for i in (p["a_id"], p["b_id"])})
    if not ids:
        return []
    rows = conn.execute(f"SELECT {CARD_COLUMNS} FROM memes m WHERE id IN ({','.join('?' * len(ids))})", ids).fetchall()
    memes = {r["id"]: card(row_to_dict(r)) for r in rows}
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
    from . import imghash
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


# Danh sách ảnh chỉ lấy và trả về những gì thẻ ảnh trên web cần; bấm vào ảnh thì web gọi /api/memes/{id} lấy đủ
CARD_COLUMNS = ", ".join("m." + c for c in ("id", "filename", "blob_url", "title", "keywords_vi", "user_tags", "status",
                                            "approved", "verified", "width", "height", "duration"))
# Thêm các cột mà app/ranking.py chấm điểm
SEARCH_COLUMNS = CARD_COLUMNS + "".join(", m." + c for c in ("description", "ocr_text", "template", "category", "characters",
                                                             "emotions", "keywords_en", "use_cases"))
CARD_FIELDS = ("id", "url", "thumb", "title", "user_tags", "status", "approved", "verified", "width", "height", "duration", "near")
CARD_KEYWORDS = 10


def card(m: dict) -> dict:
    """Rút gọn dict từ row_to_dict cho danh sách."""
    return {k: m[k] for k in CARD_FIELDS if k in m} | {"keywords_vi": m["keywords_vi"][:CARD_KEYWORDS]}


def row_to_dict(row) -> dict:
    d = dict(row)
    for f in JSON_FIELDS:
        d[f] = json.loads(d.get(f) or "[]")
    d["nsfw"] = bool(d.get("nsfw"))
    d["verified"] = bool(d.get("verified"))
    d["approved"] = bool(d.get("approved", 1))
    d["url"] = d.pop("blob_url", None) or f"/uploads/{d['filename']}"
    d["thumb"] = storage.thumb_name(d["url"])
    for k in ("phash", "dhash", "sha256"):
        d.pop(k, None)
    return d


def fold(s: str) -> str:
    """Viết thường, bỏ dấu, chỉ giữ chữ và số."""
    s = unicodedata.normalize("NFD", s.lower().replace("đ", "d"))
    return " ".join(re.findall(r"[^\W_]+", "".join(c for c in s if not unicodedata.combining(c))))


def fts_insert(conn, row) -> tuple[str, list]:
    """(sql, params) thêm một meme vào chỉ mục tìm kiếm."""
    m = row_to_dict(row)
    title, desc, ocr = ([m[k] or ""] for k in ("title", "description", "ocr_text"))
    template, category = [m["template"] or ""], [m["category"] or ""]
    keywords = m["keywords_vi"] + m["keywords_en"] + m["user_tags"]
    if conn.kind == "pg":
        # Trọng số A > B > C > D hiện không dùng tới, thứ tự do app/ranking.py chấm
        groups = (template + keywords, title + ocr + m["characters"], category + m["emotions"] + m["use_cases"], desc)
        doc = " || ".join(f"setweight(to_tsvector('simple', ?), '{w}')" for w in "ABCD")
        return f"INSERT INTO memes_fts(rowid, doc) VALUES (?, {doc})", [m["id"], *(fold(" ".join(g)) for g in groups)]

    # Đ/đ không bị remove_diacritics xử lý -> thêm bản "d" để "dang yeu" khớp "đáng yêu"
    def j(items):
        s = " | ".join(items)
        return s + " | " + s.replace("đ", "d").replace("Đ", "D") if re.search("[đĐ]", s) else s

    return ("INSERT INTO memes_fts(rowid, title, description, ocr_text, template, category,"
            " characters, emotions, keywords, use_cases) VALUES (?,?,?,?,?,?,?,?,?,?)",
            [m["id"], *map(j, (title, desc, ocr, template, category, m["characters"], m["emotions"], keywords, m["use_cases"]))])


def reindex(conn, meme_id: int) -> None:
    """Cập nhật chỉ mục chữ và vector. Gọi sau mỗi lần đổi nhãn hay tag."""
    from . import vectors
    row = conn.execute("SELECT * FROM memes WHERE id=?", (meme_id,)).fetchone()
    conn.batch([("DELETE FROM memes_fts WHERE rowid=?", (meme_id,)), fts_insert(conn, row),
                *vectors.store_sql(conn, row_to_dict(row))])


def save_analysis(conn, meme_id: int, r: dict, by_claude: bool = True) -> None:
    """Lưu dữ liệu phân tích do Claude viết, hoặc nhãn admin sửa tay (by_claude=False: giữ nguyên dấu "Claude đã kiểm tra")."""
    verified = ", verified=1, verified_at=datetime('now')" if by_claude else ""
    conn.execute(
        f"""UPDATE memes SET status='done', error=NULL, title=?, description=?, ocr_text=?,
           template=?, category=?, language=?, nsfw=?, characters=?, emotions=?,
           keywords_vi=?, keywords_en=?, use_cases=?{verified} WHERE id=?""",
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


# Hai kiểu đặt dấu thanh: "hoà" và "hòa" là một, đưa hết về "hoà"
_TONES = {u + w: v + t for v, w, marks in (("o", "a", "àáảãạ"), ("o", "e", "èéẻẽẹ"), ("u", "y", "ỳýỷỹỵ"))
          for t, u in zip(marks, {"o": "òóỏõọ", "u": "ùúủũụ"}[v])}
_TONE_RE = re.compile("|".join(_TONES))
_WORD_RE = re.compile(r"[^\W_]+")


def words(s: str) -> tuple[str, ...]:
    """Viết thường, giữ dấu, thống nhất cách đặt dấu thanh (hoà = hòa)."""
    return tuple(_WORD_RE.findall(_TONE_RE.sub(lambda m: _TONES[m[0]], unicodedata.normalize("NFC", s.lower()))))


def search_sql(conn, q: str) -> tuple[str, list] | None:
    """(điều kiện, tham số) lọc thô ảnh (bảng m) có ít nhất một từ trong câu tìm; None nếu q không có chữ nào.
    app/ranking.py mới quyết định ảnh nào thật sự khớp. Từ ngắn khớp nguyên từ, từ dài khớp cả tiền tố."""
    terms = fold(q).split()
    if not terms:
        return None
    if conn.kind == "pg":
        match, query = "doc @@ to_tsquery('simple', ?)", " | ".join(f"{w}:*" if len(w) >= 3 else w for w in terms)
    else:
        match, query = "memes_fts MATCH ?", " OR ".join(f'"{w}"*' if len(w) >= 3 else f'"{w}"' for w in terms)
    return f"m.id IN (SELECT rowid FROM memes_fts WHERE {match})", [query]
