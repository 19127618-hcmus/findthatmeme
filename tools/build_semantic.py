"""Bảo trì bảng nghĩa và model tìm kiếm trong app/model/.

  python -m tools.build_semantic --missing     liệt kê từ khóa có ở nhiều ảnh mà bảng nghĩa chưa có
  python -m tools.build_semantic --center      tính lại vector trung bình (center.npz). Chỉ cần khi đổi model hay vectors.parts;
                                               xong phải chạy `python -m tools.memes vectors --all` để tính lại cả kho
  python -m tools.build_semantic --trim <dir>  tạo lại model từ <dir>/model_quantized.onnx + <dir>/tokenizer.json
                                               (gte-multilingual-base bản ONNX int8); cần `pip install onnx`
"""

import json
import re
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from app import semantic, vectors

PART = 70 * 1024 * 1024     # GitHub chặn file trên 100MB
LETTERS = "a-z0-9àáảãạăằắẳẵặâầấẩẫậđèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵ"
MAX_ASCII_ID = 60000        # token không dấu xếp theo độ phổ biến; phần sau hầu hết là mảnh từ của ngôn ngữ khác
MAX_TOKENS = 64
COMMON = 3                  # từ khóa có ở từ ngần này ảnh mới đáng đưa vào bảng nghĩa


def write_model(model) -> None:
    """model.onnx chỉ chứa cấu trúc; trọng số nằm riêng ở weights.* để onnxruntime map thẳng từ đĩa thay vì chép vào RAM."""
    import onnx
    from onnx.external_data_helper import set_external_data
    vectors.DIR.mkdir(exist_ok=True)
    for old in (*vectors.DIR.glob("model.onnx*"), *vectors.DIR.glob("weights.*")):
        old.unlink()
    parts = [bytearray()]
    for t in model.graph.initializer:
        raw = t.raw_data
        if len(raw) < 1024:
            continue
        if len(parts[-1]) + len(raw) > PART:
            parts.append(bytearray())
        part = parts[-1]
        part += bytes(-len(part) % (65536 if len(raw) >= 1 << 20 else 64))  # canh lề cho mmap
        offset = len(part)
        part += raw
        set_external_data(t, f"weights.{len(parts) - 1}", offset=offset, length=len(raw))
        t.ClearField("raw_data")
        t.data_location = onnx.TensorProto.EXTERNAL
    for n, part in enumerate(parts):
        (vectors.DIR / f"weights.{n}").write_bytes(part)
    (vectors.DIR / "model.onnx").write_bytes(model.SerializeToString())


def trim(src: Path) -> None:
    import onnx
    from onnx import numpy_helper
    vocab = json.loads((src / "tokenizer.json").read_text("utf-8"))["model"]["vocab"]
    keep = [i for i, (p, _) in enumerate(vocab)
            if i < 4 or re.fullmatch(f"▁?[{LETTERS}]*", p) and (i < MAX_ASCII_ID or not p.isascii() and re.search("[^▁a-z0-9]", p))]
    model = onnx.load(src / "model_quantized.onnx")
    for t in model.graph.initializer:
        if t.name.endswith("word_embeddings.weight_quantized"):
            t.CopyFrom(numpy_helper.from_array(numpy_helper.to_array(t)[keep], t.name))
        elif "rotary_emb" in t.name and list(t.dims) == [65536, 64]:
            t.CopyFrom(numpy_helper.from_array(numpy_helper.to_array(t)[:MAX_TOKENS], t.name))
    size = model.ByteSize()
    write_model(model)
    (vectors.DIR / "vocab.json").write_text(json.dumps([vocab[i] for i in keep], ensure_ascii=False, separators=(",", ":")), "utf-8")
    print(f"Giữ {len(keep)}/{len(vocab)} token, model còn {size / 1e6:.0f}MB")


_encoder = None


def _raw(m: dict):
    """(vector ảnh, vector một tình huống dùng ảnh - thay cho câu tìm thật)."""
    global _encoder
    _encoder = _encoder or vectors.Encoder()
    return vectors.raw(_encoder, m), _encoder.embed((m["use_cases"] or [m["title"]])[0].lower())


def center() -> None:
    from app import db
    from tools.search_eval import JUDGED
    rows = db.connect().execute(f"SELECT {db.ALL_COLUMNS} FROM memes m WHERE status='done' ORDER BY id").fetchall()
    with ProcessPoolExecutor(4) as pool:
        docs, uses = zip(*pool.map(_raw, [db.row_to_dict(r) for r in rows], chunksize=16))
    enc = vectors.Encoder()
    short = np.mean([enc.embed(q) for q in JUDGED], axis=0)  # câu tìm có cả loại ngắn lẫn loại dài
    np.savez(vectors.DIR / "center.npz", memes=np.mean(docs, axis=0).astype(np.float32),
             queries=((short + np.mean(uses, axis=0)) / 2).astype(np.float32))
    print(f"Đã tính trung bình từ {len(docs)} ảnh")


def missing() -> None:
    from app import db
    rows = db.connect().execute("SELECT keywords_vi FROM memes WHERE status='done'").fetchall()
    used = Counter(t for r in rows for t in json.loads(r["keywords_vi"] or "[]"))
    tags = {t for t, n in used.items() if n >= COMMON}
    print("\n".join(sorted(t for t in tags if not semantic.table().tag(t))) or "Bảng đã có đủ.")


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["--missing"]: missing()
        case ["--center"]: center()
        case ["--trim", src]: trim(Path(src))
        case _: sys.exit(__doc__)
