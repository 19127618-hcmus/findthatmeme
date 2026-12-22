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
    guess.DIR.mkdir(exist_ok=True)
    for old in guess.DIR.glob("model.onnx.*"):
        old.unlink()
    data = model.SerializeToString()
    for n, i in enumerate(range(0, len(data), PART)):
        (guess.DIR / f"model.onnx.{n}").write_bytes(data[i:i + PART])
    (guess.DIR / "vocab.json").write_text(json.dumps([vocab[i] for i in keep], ensure_ascii=False, separators=(",", ":")), "utf-8")
    print(f"Giữ {len(keep)}/{len(vocab)} token, model còn {len(data) / 1e6:.0f}MB")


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
