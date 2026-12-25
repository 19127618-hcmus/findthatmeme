import hashlib
import io
import json
import random
import re
import sqlite3
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config, storage

# Pillow, numpy (và imghash dùng chúng) chỉ được import bên trong hàm: xem và tìm kiếm không cần, đỡ RAM và khởi động nhanh hơn

SCHEMA = """
CREATE TABLE IF NOT EXISTS memes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    filename    TEXT NOT NULL,
    sha256      TEXT NOT NULL UNIQUE,
    status      TEXT NOT NULL DEFAULT 'review',    -- review = chờ Claude phân tích (có thể đã có nhãn admin nhập tay) | done = Claude làm xong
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
    duration    REAL,                              -- số giây của video, NULL = ảnh
    appearance  TEXT DEFAULT '[]'                  -- cùng emotions, user_tags, category: nhãn kiểu cũ, xem LEGACY_WORDS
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
-- Ảnh mỗi người đã lưu (yêu thích)
CREATE TABLE IF NOT EXISTS saves (
    user_id     INTEGER NOT NULL,
    meme_id     INTEGER NOT NULL,
    created_at  TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, meme_id)
);
-- Số lần copy/chia sẻ/tải mỗi ảnh theo ngày, để đưa ảnh hay dùng lên đầu. user_id = 0: gộp chung mọi khách
CREATE TABLE IF NOT EXISTS meme_uses (
    meme_id     INTEGER NOT NULL,
    user_id     INTEGER NOT NULL,
    day         TEXT NOT NULL,
    n           INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (meme_id, user_id, day)
);
"""

# Tag của ảnh: chỉ 50 tag trong tagger.TAGS, tag nào cũng phải có trọng số. Tạo sau cùng (init dựa vào nó để biết schema đã đủ)
TAG_TABLE = '''
CREATE TABLE IF NOT EXISTS meme_tags (
    meme_id     INTEGER NOT NULL,
    tag         TEXT NOT NULL,
    weight      INTEGER NOT NULL CHECK (weight BETWEEN 1 AND 10),
    PRIMARY KEY (meme_id, tag)
);
CREATE INDEX IF NOT EXISTS meme_tags_tag ON meme_tags(tag, weight);
'''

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
              for t in ("memes", "memes_fts", "meme_vectors", "query_vectors", "dup_pairs", "saves", "meme_uses", "users", "sessions", "login_fails"))

JSON_FIELDS = ("characters", "keywords_vi", "keywords_en", "use_cases")
# Nhãn tự do trước khi có 50 tag cố định. Không còn là tag, chỉ được đọc gộp vào keywords_vi để vẫn tìm ra; save xoá trắng
LEGACY_WORDS = ("appearance", "user_tags", "emotions")
# Cột thêm dần sau này -> tự bổ sung cho DB cũ
LATER_COLUMNS = {
    "verified": "INTEGER DEFAULT 0", "verified_at": "TEXT", "phash": "TEXT", "dhash": "TEXT",
    "original_name": "TEXT", "width": "INTEGER", "height": "INTEGER",
    "approved": "INTEGER NOT NULL DEFAULT 1", "uploaded_by": "INTEGER", "blob_url": "TEXT",
    "duration": "REAL", "appearance": "TEXT DEFAULT '[]'",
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
    if conn.columns("meme_tags"):  # bảng tạo sau cùng
        return  # đã là schema mới nhất - khởi động nguội trên Vercel chỉ tốn 1 lượt mạng
    script = SCHEMA + auth.SCHEMA + (FTS_PG if conn.kind == "pg" else FTS_SQLITE)
    # Khoá để hai máy chủ khởi động cùng lúc không tạo bảng chồng nhau
    lock = [("SELECT pg_advisory_xact_lock(7463)", ())] if conn.kind == "pg" else []
    conn.batch(lock + [(s, ()) for s in split_sql(script)])
    cols = conn.columns("memes")
    guard = "IF NOT EXISTS " if conn.kind == "pg" else ""
    conn.batch(lock + [(f"ALTER TABLE memes ADD COLUMN {guard}{name} {decl}", ())
                       for name, decl in LATER_COLUMNS.items() if name not in cols]
               + [(s, ()) for s in split_sql(TAG_TABLE)]
               + ([("ALTER TABLE meme_tags ENABLE ROW LEVEL SECURITY", ())] if conn.kind == "pg" else []))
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
            raise imgclean.ImageError("Ảnh có quá nhiều điểm ảnh")
        if im.width * im.height * getattr(im, "n_frames", 1) > storage.MAX_ANIMATED_PIXELS:
            raise imgclean.ImageError("Ảnh động quá lớn hoặc quá nhiều khung hình")
        ext = ".mp4" if video else FORMATS[im.format]
        clean = video["data"] if video else imgclean.clean(data, ext, im.getexif().get(0x0112, 1))
        cands = imghash.compute_with_mirror(im)
    if not video:  # bản đã làm sạch mới là bản được lưu, nên phải chắc nó còn mở được
        with Image.open(io.BytesIO(clean), formats=["JPEG", "PNG", "GIF", "WEBP"]) as im:
            im.load()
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
        ("DELETE FROM meme_tags WHERE meme_id=?", (meme_id,)),
        ("DELETE FROM memes_fts WHERE rowid=?", (meme_id,)),
        ("DELETE FROM meme_vectors WHERE meme_id=?", (meme_id,)),
        ("DELETE FROM saves WHERE meme_id=?", (meme_id,)),
        ("DELETE FROM meme_uses WHERE meme_id=?", (meme_id,)),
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


LABEL_COLUMNS = ("title", "description", "ocr_text", "template", "language", "nsfw", "characters", "keywords_vi", "keywords_en",
                 "use_cases", *LEGACY_WORDS, "verified", "verified_at", "status")


def merge_duplicate(conn, keep: int, drop: int) -> bool:
    """Giữ một ảnh, xoá ảnh kia. Ảnh giữ lại nhận dữ liệu phân tích và tag (nếu nó chưa có nhãn), lượt lưu và lượt dùng của ảnh bị xoá."""
    from . import imghash
    k, d = (conn.execute("SELECT * FROM memes WHERE id=?", (i,)).fetchone() for i in (keep, drop))
    if not k or not d or keep == drop:
        return False
    sets, tags = {"approved": max(k["approved"], d["approved"])}, []
    if not k["title"] and d["title"]:
        sets |= {c: d[c] for c in LABEL_COLUMNS}
        tags = [("DELETE FROM meme_tags WHERE meme_id=?", (keep,)), ("UPDATE meme_tags SET meme_id=? WHERE meme_id=?", (keep, drop))]
    conn.batch([
        (f"UPDATE memes SET {', '.join(c + '=?' for c in sets)} WHERE id=?", (*sets.values(), keep)),
        *tags,
        ("INSERT INTO dup_pairs(a_id, b_id, distance, status, note, resolved_at) VALUES (?,?,?,'merged',?,datetime('now'))"
         " ON CONFLICT(a_id, b_id) DO UPDATE SET status='merged', note=excluded.note, resolved_at=excluded.resolved_at",
         (min(keep, drop), max(keep, drop), imghash.distance((k["phash"], k["dhash"]), (d["phash"], d["dhash"])),
          f"giữ #{keep}, xoá #{drop} ({d['original_name'] or d['filename']})")),
        ("INSERT INTO saves(user_id, meme_id, created_at) SELECT user_id, CAST(? AS INTEGER), created_at FROM saves WHERE meme_id=?"
         " ON CONFLICT DO NOTHING", (keep, drop)),
        ("INSERT INTO meme_uses(meme_id, user_id, day, n) SELECT CAST(? AS INTEGER), user_id, day, n FROM meme_uses WHERE meme_id=?"
         " ON CONFLICT(meme_id, user_id, day) DO UPDATE SET n = meme_uses.n + excluded.n", (keep, drop)),
    ])
    reindex(conn, keep)
    return delete_meme(conn, drop)


# Danh sách ảnh chỉ lấy và trả về những gì thẻ ảnh trên web cần; bấm vào ảnh thì web gọi /api/memes/{id} lấy đủ
CARD_COLUMNS = ", ".join("m." + c for c in ("id", "filename", "blob_url", "title", "keywords_vi", "status",
                                            "approved", "verified", "width", "height", "duration"))
# Tag kèm trọng số của ảnh (bảng m), dạng JSON {tag: trọng số}
TAGS_SQL = "(SELECT json_group_object(t.tag, t.weight) FROM meme_tags t WHERE t.meme_id = m.id) AS tags"
ALL_COLUMNS = f"m.*, {TAGS_SQL}"
# Thêm các cột mà app/ranking.py chấm điểm
SEARCH_COLUMNS = CARD_COLUMNS + "".join(", m." + c for c in ("description", "ocr_text", "template", "characters", "keywords_en",
                                                             "use_cases", *LEGACY_WORDS)) + f", {TAGS_SQL}"
CARD_FIELDS = ("id", "url", "thumb", "title", "status", "approved", "verified", "width", "height", "duration", "near")
CARD_KEYWORDS = 10


def card(m: dict) -> dict:
    """Rút gọn dict từ row_to_dict cho danh sách."""
    marks = {k: m[k] for k in ("saved", "hot") if m.get(k)}  # chỉ gửi khi có
    # keywords_vi, user_tags: chỉ để app đã lưu trên điện thoại còn chạy bản cũ khỏi lỗi
    return {k: m[k] for k in CARD_FIELDS if k in m} | {"keywords_vi": m["keywords_vi"][:CARD_KEYWORDS], "user_tags": []} | marks


# ---------- Ảnh đã lưu, ảnh hay dùng ----------

HOT_DAYS = 30   # chỉ tính lượt dùng gần đây, để ảnh hết thời tự tụt xuống
HOT_MIN = 2     # dùng từ mấy lần mới gọi là "hay dùng"
HOT_MAX = 12    # số ảnh được đưa lên đầu; phần còn lại vẫn xếp mới nhất trước


def _hot_since() -> str:
    return (datetime.now(timezone.utc) - timedelta(days=HOT_DAYS)).date().isoformat()


def saved_sql(user: dict | None) -> str:
    """Cột saved: người đang xem đã lưu ảnh (bảng m) này chưa."""
    return f"EXISTS(SELECT 1 FROM saves s WHERE s.meme_id = m.id AND s.user_id = {int(user['id']) if user else 0}) AS saved"


def hot_sql(user: dict | None, where: str, params: list) -> tuple[str, list]:
    """(truy vấn, tham số) chọn ảnh hay dùng trong bộ lọc where: own = số lần chính người xem dùng (0 nếu chưa đủ HOT_MIN),
    total = lượt dùng của mọi người, mỗi thành viên chỉ tính một lượt mỗi ngày cho mỗi ảnh."""
    own = f"SUM(CASE WHEN u.user_id = {int(user['id']) if user else -1} THEN u.n ELSE 0 END)"
    total = "SUM(CASE WHEN u.user_id = 0 THEN u.n ELSE 1 END)"
    return (f"SELECT u.meme_id, CASE WHEN {own} >= {HOT_MIN} THEN {own} ELSE 0 END AS own, {total} AS total "
            f"FROM meme_uses u JOIN memes m ON m.id = u.meme_id "
            f"WHERE {where} AND m.approved = 1 AND u.day > ? GROUP BY u.meme_id "
            f"HAVING {own} >= {HOT_MIN} OR {total} >= {HOT_MIN} ORDER BY own DESC, total DESC, u.meme_id DESC LIMIT {HOT_MAX}",
            [*params, _hot_since()])


def add_use(conn, meme_id: int, user_id: int) -> None:
    """Ghi một lượt dùng. user_id = 0: khách."""
    stmts = [("INSERT INTO meme_uses(meme_id, user_id, day) VALUES (?,?,?)"
              " ON CONFLICT(meme_id, user_id, day) DO UPDATE SET n = meme_uses.n + 1",
              (meme_id, user_id, datetime.now(timezone.utc).date().isoformat()))]
    if random.random() < 0.02:
        stmts.append(("DELETE FROM meme_uses WHERE day <= ?", (_hot_since(),)))
    conn.batch(stmts)


# Tag "type" suy ra từ đuôi file nên luôn đúng, không lưu trong DB. Từ đầu là tên hiện trên web, từ sau là cách gọi khác khi tìm
TYPES = {".gif": ("gif",), ".mp4": ("video", "clip")}


def row_to_dict(row) -> dict:
    d = dict(row)
    for f in JSON_FIELDS:
        d[f] = json.loads(d.get(f) or "[]")
    appearance, user_tags, emotions = (json.loads(d.pop(f, None) or "[]") for f in LEGACY_WORDS)
    d["keywords_vi"] = list(dict.fromkeys(appearance + user_tags + d["keywords_vi"] + emotions))
    tags = d.get("tags") or {}  # Postgres trả sẵn dict, SQLite trả chữ JSON
    d["tags"] = dict(sorted((json.loads(tags) if isinstance(tags, str) else tags).items(), key=lambda x: (-x[1], x[0])))
    d["nsfw"] = bool(d.get("nsfw"))
    d["verified"] = bool(d.get("verified"))
    d["approved"] = bool(d.get("approved", 1))
    d["url"] = d.pop("blob_url", None) or f"/uploads/{d['filename']}"
    d["thumb"] = storage.thumb_name(d["url"])
    d["type"] = list(TYPES.get(Path(d["filename"]).suffix, ()))
    for k in ("phash", "dhash", "sha256", "category", "scores"):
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
    template = [m["template"] or ""]
    keywords = m["keywords_vi"] + m["keywords_en"]
    if conn.kind == "pg":
        # Trọng số A > B > C > D hiện không dùng tới, thứ tự do app/ranking.py chấm
        groups = (template + keywords, title + ocr + m["characters"], m["use_cases"], desc)
        doc = " || ".join(f"setweight(to_tsvector('simple', ?), '{w}')" for w in "ABCD")
        return f"INSERT INTO memes_fts(rowid, doc) VALUES (?, {doc})", [m["id"], *(fold(" ".join(g)) for g in groups)]

    # Đ/đ không bị remove_diacritics xử lý -> thêm bản "d" để "dang yeu" khớp "đáng yêu"
    def j(items):
        s = " | ".join(items)
        return s + " | " + s.replace("đ", "d").replace("Đ", "D") if re.search("[đĐ]", s) else s

    # Cột category, emotions của bảng chỉ mục là của nhãn kiểu cũ nên để trống; tag được lọc thẳng ở bảng meme_tags
    return ("INSERT INTO memes_fts(rowid, title, description, ocr_text, template, category,"
            " characters, emotions, keywords, use_cases) VALUES (?,?,?,?,?,?,?,?,?,?)",
            [m["id"], *map(j, (title, desc, ocr, template, [], m["characters"], [], keywords, m["use_cases"]))])


def reindex(conn, meme_id: int) -> None:
    """Cập nhật chỉ mục chữ và vector. Gọi sau mỗi lần đổi nhãn hay tag."""
    from . import vectors
    row = conn.execute(f"SELECT {ALL_COLUMNS} FROM memes m WHERE m.id=?", (meme_id,)).fetchone()
    conn.batch([("DELETE FROM memes_fts WHERE rowid=?", (meme_id,)), fts_insert(conn, row),
                *vectors.store_sql(conn, row_to_dict(row))])


def tag_sql(meme_id: int, tags: dict[str, int]) -> list[tuple[str, tuple]]:
    """Các câu lệnh thay toàn bộ tag của một ảnh. tags: kết quả của tagger.tags."""
    return [("DELETE FROM meme_tags WHERE meme_id=?", (meme_id,)),
            *(("INSERT INTO meme_tags(meme_id, tag, weight) VALUES (?,?,?)", (meme_id, t, w)) for t, w in tags.items())]


def hand_labeled(m) -> bool:
    """Ảnh đang chờ Claude mà admin đã nhập nhãn tay: Claude bổ sung chứ không viết lại."""
    return m["status"] != "done" and bool(m["title"]) and not m["verified_at"]


def save_analysis(conn, meme_id: int, r: dict, by_claude: bool = True) -> None:
    """Lưu dữ liệu phân tích do Claude viết, hoặc nhãn admin sửa tay.
    by_claude=False: giữ nguyên trạng thái, nên ảnh đang chờ vẫn nằm trong `todo` để Claude bổ sung. Khi đó verified_at bị xoá:
    ảnh chờ có nhãn mà verified_at trống = nhãn nhập tay, phải giữ (hand_labeled); có verified_at = Claude từng làm, admin yêu cầu làm lại."""
    state = ("status='done', verified=1, verified_at=datetime('now')" if by_claude
             else "verified_at=CASE WHEN status='done' THEN verified_at ELSE NULL END")
    sets = {k: r[k] for k in ("title", "description", "ocr_text", "template", "language")} | {"nsfw": int(r["nsfw"])}
    sets |= {k: json.dumps(r[k], ensure_ascii=False) for k in JSON_FIELDS} | dict.fromkeys(LEGACY_WORDS, "[]")
    conn.batch([(f"UPDATE memes SET {state}, error=NULL, {', '.join(k + '=?' for k in sets)} WHERE id=?",
                 (*sets.values(), meme_id)), *tag_sql(meme_id, r["tags"])])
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
    """(điều kiện, tham số) lọc thô ảnh (bảng m) có ít nhất một từ trong câu tìm hoặc một cụm đồng nghĩa (app/meanings.py); None nếu q không có chữ nào.
    app/ranking.py mới quyết định ảnh nào thật sự khớp. Từ ngắn khớp nguyên từ, từ dài khớp cả tiền tố."""
    terms = fold(q).split()
    if not terms:
        return None
    from . import semantic
    others = sorted(semantic.table().synonyms(words(q)))
    if conn.kind == "pg":
        match = "doc @@ to_tsquery('simple', ?)"
        query = " | ".join([f"{w}:*" if len(w) >= 3 else w for w in terms] + [" <-> ".join(t) for t in others])
    else:
        match = "memes_fts MATCH ?"
        query = " OR ".join([f'"{w}"*' if len(w) >= 3 else f'"{w}"' for w in terms] + [f'"{" ".join(t)}"' for t in others])
    tags = semantic.table().tags_near(words(q))
    exts = [f"%{ext}" for ext, names in TYPES.items()
            if any(n == t or len(t) >= 3 and n.startswith(t) for n in names for t in terms)]
    where = f"m.id IN (SELECT rowid FROM memes_fts WHERE {match})" + " OR m.filename LIKE ?" * len(exts)
    if tags:
        where += f" OR m.id IN (SELECT meme_id FROM meme_tags WHERE tag IN ({','.join('?' * len(tags))}))"
    return f"({where})", [query, *exts, *tags]
