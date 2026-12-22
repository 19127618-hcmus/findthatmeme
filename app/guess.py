"""Model nhỏ đoán nghĩa của từ không có trong bảng (app/meanings.py). Chạy ngay trên máy chủ, không gọi API nào.

Model: Alibaba-NLP/gte-multilingual-base (Apache-2.0), bản ONNX int8, đã bỏ các token không phải tiếng Việt/Latin
và tách trọng số ra các file weights.* dưới 100MB cho GitHub. Tạo lại bằng `tools/build_semantic.py`.
Chỉ nạp vào bộ nhớ ở lần đầu có người tìm một từ lạ.
"""

import json
import logging
import threading
from functools import lru_cache
from pathlib import Path

DIR = Path(__file__).parent / "model"
MIN_COS = 0.90      # đo bằng cách giấu từ khỏi bảng: từ 0.90 trở lên đoán đúng khoảng 80%, 0.88 còn 68%
NEIGHBORS = 5       # số từ gần nhất được bỏ phiếu chọn nhóm
_lock = threading.Lock()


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
        v = self.session.run(["token_embeddings"], {"input_ids": ids, "attention_mask": np.ones_like(ids)})[0][0].mean(0)
        return v / np.linalg.norm(v)


@lru_cache(maxsize=1)
def _load():
    import numpy as np
    data = np.load(DIR / "terms.npz")
    vectors = data["vectors"].astype(np.float32)
    return Encoder(), data["terms"].tolist(), vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


@lru_cache(maxsize=512)
def nearest(text: str) -> tuple[tuple[str, float], ...]:
    """Các từ trong bảng gần nghĩa nhất với text, kèm cosine."""
    with _lock:  # hai người cùng bấm lần đầu thì chỉ nạp model một lần
        encoder, terms, vectors = _load()
    cos = vectors @ encoder.embed(text)
    return tuple((terms[i], float(cos[i])) for i in cos.argsort()[::-1][:NEIGHBORS])


def groups(text: str, table) -> set[str]:
    """Nhóm nghĩa mà model đoán cho text; rỗng nếu không đủ chắc hoặc model không chạy được."""
    try:
        found = nearest(text)
    except Exception:
        logging.exception("Không chạy được model tìm nâng cao, chỉ dùng bảng nghĩa")
        return set()
    if found[0][1] < MIN_COS:
        return set()
    votes: dict[str, float] = {}
    for term, cos in found:
        for g in table.terms.get(tuple(term.split()), ()):
            votes[g] = votes.get(g, 0) + max(cos, 0) ** 8
    return {max(votes, key=votes.get)} if votes else set()
