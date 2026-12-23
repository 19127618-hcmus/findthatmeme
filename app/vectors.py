"""Phần vector của tìm kiếm: mỗi ảnh có một vector nghĩa trong bảng meme_vectors, câu tìm cũng được đổi ra vector để so.
app/ranking.py cộng độ gần này với điểm khớp chữ. Model chạy ngay trên máy chủ, không gọi API nào.

Model: Alibaba-NLP/gte-multilingual-base (Apache-2.0), bản ONNX int8, đã bỏ các token không phải tiếng Việt/Latin
và tách trọng số ra các file weights.* dưới 100MB cho GitHub. Tạo lại bằng `tools/build_semantic.py`.
Trên Vercel chạy model mất vài trăm ms, nạp model còn lâu hơn, nên vector câu tìm được lưu lại ở bảng query_vectors.
Model lỗi thì tìm kiếm vẫn chạy bằng chữ và bảng nghĩa.
"""

import hashlib
import json
import logging
import random
import threading
from functools import lru_cache
from pathlib import Path

DIR = Path(__file__).parent / "model"
SIZE = 768
NEAREST = 100       # số ảnh gần nghĩa nhất được đưa vào chấm điểm, ngoài các ảnh khớp chữ
MAX_QUERIES = 15000 # số câu tìm được nhớ trong DB (~3KB mỗi câu)
_lock = threading.Lock()
_known: dict[str, str] = {}     # câu tìm -> vector, nhớ trong RAM của máy chủ này


class Encoder:
    def __init__(self, folder: Path = DIR):
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1  # Vercel chỉ có 1 vCPU
        # Trọng số được map thẳng từ file weights.*, không chép vào RAM: nạp model tốn ~20MB thay vì ~700MB lúc cao điểm.
        # Prepacking và arena sẽ tạo thêm bản sao trong RAM, tắt đi thì mỗi lần đoán chỉ chậm hơn khoảng 10ms.
        opts.add_session_config_entry("session.disable_prepacking", "1")
        opts.enable_cpu_mem_arena = opts.enable_mem_pattern = False
        self.session = ort.InferenceSession(str(folder / "model.onnx"), opts, providers=["CPUExecutionProvider"])
        self.vocab = {piece: (i, score) for i, (piece, score) in enumerate(json.loads((folder / "vocab.json").read_text("utf-8")))}
        self.max_len = max(map(len, self.vocab))
        self.unk = min(s for _, s in self.vocab.values()) - 10

    def tokens(self, text: str) -> list[int]:
        """Tách từ kiểu SentencePiece Unigram: chọn cách cắt có tổng điểm cao nhất. 0 = <s>, 2 = </s>, 3 = <unk>."""
        ids = [0]
        for word in text.split():
            w = "▁" + word
            best = [(0.0, 0, 0)] + [(-1e9, 0, 0)] * len(w)  # (điểm, đầu mảnh, id)
            for end in range(1, len(w) + 1):
                for start in range(max(0, end - self.max_len), end):
                    i, score = self.vocab.get(w[start:end], (3, self.unk) if end - start == 1 else (3, -1e9))
                    if best[start][0] + score > best[end][0]:
                        best[end] = (best[start][0] + score, start, i)
            cut, end = [], len(w)
            while end:
                cut.append(best[end][2])
                end = best[end][1]
            ids += reversed(cut)
        return ids[:63] + [2]

    def embed(self, text: str):
        import numpy as np
        ids = np.array([self.tokens(text)], dtype=np.int64)
        v = self.session.run(["token_embeddings"], {"input_ids": ids, "attention_mask": np.ones_like(ids)})[0][0][0]  # token <s>
        return v / np.linalg.norm(v)


@lru_cache(maxsize=1)
def _load():
    """(model, vector trung bình của ảnh, của câu tìm). Mọi vector đều na ná nhau; trừ phần chung đi thì mới phân biệt rõ."""
    import numpy as np
    center = np.load(DIR / "center.npz")
    return Encoder(), center["memes"].astype(np.float32), center["queries"].astype(np.float32)


def _model():
    with _lock:  # hai người cùng tìm lần đầu thì chỉ nạp model một lần
        return _load()


def _text(v) -> str:
    """Dạng chữ "[0.1,...]" mà cả pgvector lẫn json đều đọc được."""
    import numpy as np
    return "[" + ",".join(f"{x:.5f}" for x in v / np.linalg.norm(v)) + "]"


def parts(m: dict) -> list[list[str]]:
    """Các phần chữ nói lên nghĩa của ảnh (dict từ db.row_to_dict); chia nhỏ vì model chỉ đọc 64 token mỗi lần."""
    kw = m["keywords_vi"][:16]
    fields = [[m["title"]], [", ".join(m["emotions"] + m["user_tags"])], [", ".join(kw[:8]), ", ".join(kw[8:])],
              m["use_cases"][:5], [m["description"]]]
    return [texts for f in fields if (texts := [t.lower() for t in f if t and t.strip()])]


def raw(encoder: Encoder, m: dict):
    """Vector ảnh chưa trừ trung bình: mỗi phần chữ góp như nhau."""
    import numpy as np
    unit = lambda x: x / np.linalg.norm(x)
    return unit(sum(unit(sum(encoder.embed(t) for t in texts)) for texts in parts(m)))


def store_sql(conn, m: dict) -> list[tuple[str, tuple]]:
    """Các câu lệnh ghi lại vector của ảnh. Không tính được thì xoá vector cũ, vì nó không còn đúng với nhãn mới."""
    out = [("DELETE FROM meme_vectors WHERE meme_id=?", (m["id"],))]
    try:
        if parts(m):
            encoder, center, _ = _model()
            cast = "?::extensions.vector" if conn.kind == "pg" else "?"
            out.append((f"INSERT INTO meme_vectors(meme_id, vec) VALUES (?, {cast})", (m["id"], _text(raw(encoder, m) - center))))
    except Exception:
        logging.exception("Không tính được vector cho ảnh #%s, chạy `tools.memes vectors` để bù", m["id"])
    return out


def _normal(q: str) -> str:
    from .db import words
    return " ".join(words(q))


def _key(text: str) -> str:
    """Chỉ lưu mã băm, không lưu nguyên văn câu người dùng tìm."""
    return hashlib.sha256(text.encode()).hexdigest()[:32]


def _remember(text: str, vec: str) -> str:
    if len(_known) > 2000:
        _known.clear()
    _known[text] = vec
    return vec


def query(q: str) -> str | None:
    """Vector của câu tìm, chạy model nếu chưa có trong RAM; None nếu câu chưa đủ hai chữ cái hoặc model không chạy được."""
    text = _normal(q)
    if len(text) < 2:
        return None
    if text in _known:
        return _known[text]
    try:
        encoder, _, center = _model()
        return _remember(text, _text(encoder.embed(text) - center))
    except Exception:
        logging.exception("Không chạy được model, chỉ tìm theo chữ và bảng nghĩa")
        return None


def lookup(conn, q: str) -> str | None:
    """Vector đã lưu của câu tìm (RAM rồi tới DB), không chạy model."""
    text = _normal(q)
    if text in _known:
        return _known[text]
    cast = "vec::text" if conn.kind == "pg" else "vec"
    row = conn.execute(f"SELECT {cast} AS vec FROM query_vectors WHERE hash=?", (_key(text),)).fetchone()
    return _remember(text, row["vec"]) if row else None


def remember_sql(conn, pairs: list[tuple[str, str]]) -> tuple[str, list]:
    """Câu lệnh lưu nhiều (câu tìm, vector) cùng lúc."""
    row = "(?, ?::extensions.vector)" if conn.kind == "pg" else "(?, ?)"
    return (f"INSERT INTO query_vectors(hash, vec) VALUES {', '.join([row] * len(pairs))} ON CONFLICT DO NOTHING",
            [x for q, vec in pairs for x in (_key(_normal(q)), vec)])


def _store_query(conn, q: str, vec: str) -> None:
    try:
        conn.batch([remember_sql(conn, [(q, vec)])])
        if random.random() < 0.01:
            conn.batch([("DELETE FROM query_vectors WHERE hash NOT IN (SELECT hash FROM query_vectors ORDER BY created_at DESC LIMIT ?)",
                         (MAX_QUERIES,))])
    except Exception:
        logging.exception("Không lưu được vector câu tìm")


def candidates(conn, columns: str, where: str, params: list, match: str, match_params: list, q: str, run_model) -> tuple[list, bool]:
    """(ảnh, còn thiếu vector). Ảnh (bảng m, bộ lọc where) khớp chữ hoặc nằm trong NEAREST ảnh gần nghĩa nhất,
    kèm cột cos = độ gần với câu tìm. Câu tìm chưa có vector thì chỉ chạy model khi run_model() cho phép; không thì trả ngay ảnh khớp chữ."""
    vec = None
    if len(_normal(q)) >= 2:
        vec = lookup(conn, q)
        if vec is None and not run_model():
            return conn.execute(f"SELECT {columns} FROM memes m WHERE {where} AND {match}", [*params, *match_params]).fetchall(), True
        if vec is None and (vec := query(q)):
            _store_query(conn, q, vec)
    if vec is None:  # không có vector thì bảng nghĩa phải tự tìm trên cả kho
        return conn.execute(f"SELECT {columns} FROM memes m WHERE {where}", params).fetchall(), False
    if conn.kind == "pg":
        return conn.execute(
            f"WITH near AS (SELECT m.id, 1 - (v.vec <=> ?::extensions.vector) AS cos FROM memes m"
            f" JOIN meme_vectors v ON v.meme_id = m.id WHERE {where})"
            f" SELECT {columns}, near.cos FROM memes m LEFT JOIN near ON near.id = m.id"
            f" WHERE {where} AND ({match} OR m.id IN (SELECT id FROM near WHERE cos > 0 ORDER BY cos DESC LIMIT {NEAREST}))",
            [vec, *params, *params, *match_params]).fetchall(), False
    cos = cosines(conn.execute(f"SELECT v.meme_id, v.vec FROM meme_vectors v JOIN memes m ON m.id = v.meme_id WHERE {where}",
                               params).fetchall(), q)
    near = sorted((i for i in cos if cos[i] > 0), key=lambda i: -cos[i])[:NEAREST]
    rows = conn.execute(f"SELECT {columns} FROM memes m WHERE {where} AND ({match} OR m.id IN ({','.join(map(str, near)) or 'NULL'}))",
                        [*params, *match_params]).fetchall()
    return [dict(r) | {"cos": cos.get(r["id"])} for r in rows], False


def cosines(rows, q: str) -> dict[int, float]:
    """{id ảnh: độ gần với câu tìm}, tính ngay trong Python: cho SQLite và tools/search_eval.py."""
    import numpy as np
    vec = query(q)
    if vec is None or not rows:
        return {}
    return dict(zip([r["meme_id"] for r in rows], (_matrix(tuple(r["vec"] for r in rows)) @ np.array(json.loads(vec))).tolist()))


@lru_cache(maxsize=2)
def _matrix(vecs: tuple[str, ...]):
    import numpy as np
    return np.array([json.loads(v) for v in vecs])
