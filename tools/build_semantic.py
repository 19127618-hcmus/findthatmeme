"""Tạo dữ liệu cho "Tìm nâng cao" trong app/model/.

  python -m tools.build_semantic               tính lại vector các từ trong app/meanings.py (chạy sau khi sửa bảng)
  python -m tools.build_semantic --missing     liệt kê cảm xúc và tag thủ công trong kho mà bảng chưa có
  python -m tools.build_semantic --trim <dir>  tạo lại model từ <dir>/model_quantized.onnx + <dir>/tokenizer.json
                                               (gte-multilingual-base bản ONNX int8); cần `pip install onnx`
"""

import json
import re
import sys
from pathlib import Path

import numpy as np

from app import guess, semantic

PART = 70 * 1024 * 1024     # GitHub chặn file trên 100MB
LETTERS = "a-z0-9àáảãạăằắẳẵặâầấẩẫậđèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵ"
MAX_ASCII_ID = 60000        # token không dấu xếp theo độ phổ biến; phần sau hầu hết là mảnh từ của ngôn ngữ khác
MAX_TOKENS = 64


def write_model(model) -> None:
    """model.onnx chỉ chứa cấu trúc; trọng số nằm riêng ở weights.* để onnxruntime map thẳng từ đĩa thay vì chép vào RAM."""
    import onnx
    from onnx.external_data_helper import set_external_data
    guess.DIR.mkdir(exist_ok=True)
    for old in (*guess.DIR.glob("model.onnx*"), *guess.DIR.glob("weights.*")):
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
        (guess.DIR / f"weights.{n}").write_bytes(part)
    (guess.DIR / "model.onnx").write_bytes(model.SerializeToString())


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
    (guess.DIR / "vocab.json").write_text(json.dumps([vocab[i] for i in keep], ensure_ascii=False, separators=(",", ":")), "utf-8")
    print(f"Giữ {len(keep)}/{len(vocab)} token, model còn {size / 1e6:.0f}MB")


def vectors() -> None:
    terms = sorted(" ".join(t) for t, groups in semantic.table().terms.items() if groups)
    enc = guess.Encoder()
    v = np.array([enc.embed(t) for t in terms])
    np.savez_compressed(guess.DIR / "terms.npz", terms=np.array(terms), vectors=v.astype(np.float16))
    print(f"Đã tính vector cho {len(terms)} từ")


def missing() -> None:
    from app import db
    rows = db.connect().execute("SELECT emotions, user_tags FROM memes WHERE status='done'").fetchall()
    tags = {t for r in rows for f in ("emotions", "user_tags") for t in json.loads(r[f] or "[]")}
    print("\n".join(sorted(t for t in tags if not semantic.table().tag(t))) or "Bảng đã có đủ.")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--missing"]:
        sys.exit(missing())
    if sys.argv[1:2] == ["--trim"]:
        trim(Path(sys.argv[2]))
    vectors()
