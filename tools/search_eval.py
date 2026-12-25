"""Chấm chất lượng tìm kiếm trên kho thật (chỉ đọc). Chạy trước và sau khi sửa app/ranking.py, app/vectors.py, app/semantic.py, app/meanings.py.

    .venv/bin/python -m tools.search_eval          # điểm tổng
    .venv/bin/python -m tools.search_eval -v       # kèm từng câu: ảnh bị sót và ảnh lạ trong 5 ảnh đầu

JUDGED: câu tìm -> (id ảnh rất hợp, id ảnh có liên quan), Claude chấm theo nội dung ảnh, không nhìn kết quả tìm.
Đã chấm tới ảnh #389 và #421; ảnh mới hơn không tính vào phần này. Chấm thêm ảnh thì sửa cả SEEN.
Các câu ở vị trí chẵn dùng để chỉnh thuật toán, vị trí lẻ chỉ để kiểm tra (điểm "kiểm tra" mới là điểm đáng tin).
- nDCG@10: ảnh hợp nhất có nằm trên đầu không · P@5: 5 ảnh đầu có bao nhiêu ảnh liên quan
- đủ: tìm ra bao nhiêu ảnh "rất hợp" · Câu dài: lấy một tình huống của ảnh (đã giấu khỏi ảnh đó) làm câu tìm, ảnh đó có ra trong 10 ảnh đầu không
- Ngắn: câu 1-2 từ về hành động, ngoại hình, cảm xúc (SHORT), gõ từ đồng nghĩa hay bỏ dấu cũng phải ra đúng ảnh
- Từ khóa: tìm đúng một từ khóa thì ảnh mang từ đó có ra không, có nằm trong nhóm đầu không
- 50 tag: gõ đúng tên tag thì trọng số trung bình của 10 ảnh đầu so với mức cao nhất có thể
"""

import math
import os
import sys
from concurrent.futures import ProcessPoolExecutor

from app import db, ranking, tagger, vectors

JUDGED = {
    "mèo khóc": ([38, 43, 230, 231, 233, 238, 241, 255, 259, 261, 263, 265, 270, 285, 286, 305, 308, 309, 310, 311, 312, 313, 314, 315, 316], [17, 67, 28, 143, 202, 266, 295, 276, 347, 338, 363]),
    "mệt mỏi quá": ([28, 21, 90, 41, 99, 421, 184, 187, 224, 228, 269, 279, 325], [110, 37, 39, 204, 236, 265, 274, 293, 300, 362]),
    "chó cười": ([47, 30, 147, 319], [56, 95, 159, 144]),
    "sếp mắng": ([111, 49], [116, 80, 44, 69, 120, 157, 166, 221, 225, 240]),
    "hết tiền cuối tháng": ([53, 35, 279], [52, 99, 118, 171, 148, 255, 265, 276, 338]),
    "không muốn đi làm": ([78, 99, 90, 169, 214, 325], [421, 6, 41, 110, 28, 172, 184, 204, 228, 279, 311, 300]),
    "con mèo đang ngủ": ([21, 185], [90, 41, 184, 204, 228, 203]),
    "xin lỗi": ([33, 17, 22, 183, 268, 313], [104, 56, 101, 113, 120, 199, 153, 243, 286, 347, 337]),
    "tức giận": ([60, 38, 115, 107, 103, 86, 150, 172, 222, 292, 326, 374, 382, 378, 364], [69, 45, 80, 111, 42, 20, 113, 178, 241, 155, 218, 235, 149, 328, 321, 290, 302, 273, 284, 373, 332, 375, 386, 376, 368, 358, 335, 387]),
    "giận dỗi": ([33, 14, 38, 160, 251, 292, 311, 280, 386, 373], [104, 42, 50, 105, 256, 166, 199, 250, 284, 374, 382]),
    "đói bụng": ([95, 51, 117, 35, 345], [98, 171, 195, 184, 310, 298, 351, 338, 352, 340]),
    "buồn ngủ": ([21, 90, 421, 41, 185, 204], [28, 78, 184, 187, 224, 228, 236]),
    "im đi": ([5, 97, 221, 183, 361], [80, 89, 189]),
    "khinh bỉ": ([40, 50, 82, 114, 85, 154, 180, 222, 232, 242, 280, 389], [127, 42, 19, 145, 160, 223, 250, 294, 284, 321, 373]),
    "sợ ma": ([66, 177], [115, 107, 43, 155]),
    "hóng chuyện": ([18, 36, 96, 121, 176, 196, 287], [35, 112, 59, 191, 190, 213, 234, 227]),
    "thất tình": ([76, 28, 37, 233, 244, 252, 305, 362], [110, 84, 30, 77, 173, 231, 238, 255, 265, 267, 263, 313, 311, 301, 308]),
    "nhớ em": ([129], [67, 76, 110, 173, 252, 301, 305]),
    "mèo tức giận": ([38, 115, 107, 103, 150, 222, 326, 328, 374, 382, 378, 364, 373], [20, 108, 87, 113, 178, 241, 155, 235, 218, 321, 302, 329, 289, 375, 332, 376, 335, 358]),
    "ghen": ([107], [97, 77, 63, 75, 13, 247, 355]),
    "đánh nhau": ([87, 113, 20, 103, 139, 197, 205, 306, 317, 320, 326, 329, 323, 327, 324, 332, 333, 335, 336, 375, 379, 358, 377, 331, 334], [60, 62, 86, 150, 210, 246, 217, 328, 319, 273, 368, 383, 380]),
    "lười": ([78, 71, 169, 184, 214, 228, 300], [99, 6, 23]),
    "chó buồn": ([30, 173, 252], [33, 56, 94, 187, 280, 300]),
    "trời ơi": ([24, 119, 266, 156, 234, 288, 342, 357, 359], [43, 48, 79, 123, 132, 170, 181, 190, 235, 287, 282, 283]),
    "kệ mày": ([78, 41, 237, 384], [126, 37, 71, 55, 169, 160, 257, 280, 389]),
    "toang rồi": ([100, 119, 56], [6, 48, 21, 170, 181, 188, 207, 213, 235, 274, 283]),
    "nhảy múa": ([22], [20, 57]),
    "mèo ăn": ([35, 98, 138], [51, 36, 345, 346]),
    "khoc": ([38, 43, 76, 173, 202, 230, 231, 233, 238, 241, 255, 259, 261, 263, 265, 270, 285, 286, 305, 308, 309, 310, 311, 312, 313, 314, 315, 316, 281, 330], [30, 17, 104, 118, 67, 143, 216, 226, 279, 295, 276, 363, 347, 371, 367, 338]),
    "cười đểu": ([4, 47, 96, 102, 70, 147, 158, 260, 277, 289, 341], [46, 83, 242, 193, 247, 303, 278, 319, 389, 343]),
    "ngại quá": ([22, 101, 72, 245, 343], [44, 68, 56, 91, 17, 253, 153, 135, 272]),
    "người yêu cũ": ([], [76, 77, 28, 37, 75, 252, 244, 233, 263, 283, 316]),
    "nịnh sếp": ([], [94, 11, 64, 203]),
    "deadline dí": ([6, 279], [126, 421, 100, 172, 269, 235, 224, 212, 325, 274]),
    "vkl": ([25, 249], [119, 24, 48, 79, 109, 132, 156, 234, 359]),
    "bị bắt quả tang": ([56, 101, 188, 130], [15, 51, 79, 17, 190, 191, 213, 207, 287, 319, 282, 357, 366]),
    "đòi nợ": ([45], [112, 121, 97, 205, 139, 176, 322, 321, 366]),
    "chó nghi ngờ": ([85, 29, 162, 227], [32, 79, 250, 366]),
    "không tin": ([19, 82, 179, 242], [24, 85, 29, 154, 162, 170, 288, 287, 282, 342, 359]),
    "xin ăn": ([117, 195, 345], [51, 95, 153, 167, 347]),
    "ế": ([69, 75, 77], [63, 108, 244]),
    "nhậu": ([84, 34, 200, 233, 267], [21, 269, 348, 352]),
    "bị đánh": ([113, 62, 120, 157, 225, 329, 306, 333, 377], [60, 103, 69, 166, 197, 139, 317, 324, 323, 327, 319, 335, 336, 332, 379, 375, 331]),
    "cô đơn": ([110, 76, 173, 244, 252, 301], [75, 84, 30, 267, 233, 209, 305, 311, 362, 372]),
    "dễ thương": ([93, 106, 14, 185, 192, 195, 220, 206, 245, 304, 344], [117, 104, 193, 194, 196, 198, 204, 256, 137, 292, 275, 347, 339]),
    "cạn lời": ([91, 41, 50, 31, 118, 223, 239, 318], [5, 82, 90, 123, 154, 170, 164, 229, 280, 290, 385]),
    "tỏ tình": ([116, 105, 206], [129, 92, 210]),
    "meo hoang mang": ([123, 26, 125, 140, 188, 191, 213, 262, 282, 287, 360, 365], [48, 119, 51, 133, 190, 219, 220, 229, 283, 288]),
}

# Câu ngắn về hành động, ngoại hình, cảm xúc: cách người ta tìm nhiều nhất. Đã chấm tới ảnh #510.
# Mỗi dòng: (các cách gõ cùng nghĩa, ảnh rất hợp, ảnh có liên quan); cách gõ nào cũng phải ra cùng nhóm ảnh.
SHORT = [
    (("cắn", "đớp", "ngoạm"), [86, 172, 197, 306, 309, 323, 324, 327, 331, 480], [87, 290, 317, 320, 371]),
    (("lườm", "liếc", "nhìn đểu"), [40, 42, 50, 85, 114, 154, 158, 160, 162, 180, 227, 232, 242, 250, 321, 373, 374, 393, 396, 446, 472],
     [24, 31, 82, 141, 170, 175, 207, 222, 223, 280, 283, 284, 289, 302, 366, 388, 389, 470, 479, 485]),
    (("nghiêng đầu", "ngoẹo đầu"), [106, 133, 220, 256, 344, 394, 459, 478], [131, 142, 162, 260, 275, 277, 389, 395, 449, 452, 485, 488]),
    (("lè lưỡi", "thè lưỡi"), [27, 46, 83, 131, 141, 146, 198, 380, 397, 491, 505], [52, 95, 278, 345, 346, 432, 402]),
    (("tát", "vả", "bạt tai"), [60, 69, 103, 113, 157, 326, 329, 358, 375, 377, 379, 383, 428, 439], [49, 62, 225, 273, 306, 332, 443]),
    (("ôm",), [108, 137, 197, 210, 320, 380], [75, 76, 87, 94, 173, 200, 205, 270, 307, 368, 429, 480, 509, 399, 400, 412, 414]),
    (("bỏ chạy", "chạy trốn", "chuồn"), [16, 465, 472, 500], [121, 191, 307, 405, 443, 473]),
    (("nằm", "nằm dài", "nằm ườn"), [23, 33, 78, 184, 228, 244, 265, 270, 300, 395, 414, 445, 419],
     [72, 76, 99, 185, 200, 203, 214, 219, 236, 305, 348, 349, 350, 351, 352, 353, 354, 420, 495, 331, 143, 152, 293]),
    (("khoanh tay",), [14, 286, 386], [382, 390, 444, 136, 322, 385, 247]),
    (("chống nạnh",), [136, 247, 322, 385], [14, 386]),
    (("che mặt", "bịt mắt"), [17, 135, 175, 333], [11, 362, 405]),
    (("nhe răng", "khoe răng"), [31, 47, 95, 155, 164, 168, 260, 289, 303, 319, 341, 343, 402, 447, 450, 451, 453], [15, 86, 276, 320, 323, 328, 390, 398, 172, 115]),
    (("giơ tay", "vẫy tay"), [11, 89, 120, 122, 151, 206, 273, 295, 345, 502, 508, 510], [103, 211, 326, 330, 331, 358, 367, 376, 439, 506, 4]),
    (("trốn", "núp", "nấp"), [121, 191, 287, 405, 406, 473], [16, 176, 465, 471, 472, 355, 401]),
    (("bắn súng", "cầm súng"), [97, 149, 150, 186, 271, 467], [75]),
    (("gầy", "ốm nhom", "còi"), [52, 165, 248, 441], []),
    (("hói", "đầu trọc", "trọc"), [201, 271, 385], [143]),
    (("cơ bắp", "lực lưỡng", "sáu múi"), [57, 246], []),
    (("bụng bự", "bụng to", "bụng phệ"), [22, 71, 105, 135, 218, 234, 270, 317, 468, 369], [184, 23, 228, 282, 288, 310]),
    (("mắt to", "mắt tròn"), [104, 123, 192, 194, 195, 196, 314, 339, 344, 403, 15, 59, 117, 342, 509],
     [27, 130, 140, 165, 179, 190, 191, 220, 224, 238, 249, 263, 268, 282, 287, 288, 304, 309, 316, 347, 397, 456, 458, 462, 473, 477, 508, 51, 48, 188, 213]),
    (("xấu", "xấu xí"), [79, 83, 124, 131, 164, 168, 369], [145, 169, 170, 466, 470, 388]),
    (("lùn", "chân ngắn"), [167], []),
    (("đắc ý", "vênh mặt"), [4, 47, 102, 147, 193, 289, 319, 341, 389, 396, 449, 451, 486],
     [23, 46, 96, 158, 159, 161, 242, 254, 260, 277, 336, 356, 391, 402, 447, 454, 455, 485, 278, 303, 398]),
    (("chán", "chán đời"), [41, 82, 90, 184, 187, 228, 274, 394, 395, 407, 414], [18, 21, 28, 37, 39, 84, 100, 110, 169, 189, 199, 214, 244, 258, 280, 284, 300, 301, 362, 385, 413, 444, 446, 492, 50]),
    (("lo lắng", "lo"), [32, 56, 91, 207, 258, 437], [37, 68, 97, 118, 149, 177, 188, 212, 269, 282, 291, 340, 347, 350, 363, 366, 370, 240]),
]

SEEN = lambda i: i <= 389 or i == 421  # noqa: E731


def ndcg(ids: list[int], good: list[int], ok: list[int]) -> float:
    gain = {**dict.fromkeys(ok, 1), **dict.fromkeys(good, 3)}
    dcg = lambda gains: sum(g / math.log2(i + 2) for i, g in enumerate(gains[:10]))
    return dcg([gain.get(i, 0) for i in ids]) / dcg(sorted(gain.values(), reverse=True))


STORE: list[dict] = []
VECS: list[dict] = []


def init(store: list[dict], vecs: list[dict]) -> None:
    STORE[:], VECS[:] = store, vecs


def run(q: str, memes: list[dict] | None = None, cos: dict | None = None) -> list[int]:
    cos = vectors.cosines(VECS, q) if cos is None else cos
    return [m["id"] for m in ranking.search(q, [m | {"cos": cos.get(m["id"])} for m in memes or STORE])]


def judge(q: str) -> tuple:
    good, ok = JUDGED[q]
    ids = run(q, [m for m in STORE if SEEN(m["id"])])
    p5 = sum(i in good + ok for i in ids[:5]) / min(5, len(good + ok))
    note = (f"[{q}] {len(ids)} ảnh; đầu: {ids[:6]}; sót: {[i for i in good if i not in ids]}; "
            f"lạ: {[i for i in ids[:5] if i not in good + ok]}")
    return (ndcg(ids, good, ok), p5, sum(i in ids for i in good) / len(good) if good else 1.0, len(ids)), note


def short(job: tuple) -> tuple:
    """Một cách gõ của câu ngắn: (nDCG@10, P@5, tìm đủ ảnh rất hợp chưa)."""
    q, good, ok = job
    ids = run(q)
    first = min(5, len(good + ok))
    note = f"[{q}] {len(ids)} ảnh; sót: {[i for i in good if i not in ids]}; lạ: {[i for i in ids[:first] if i not in good + ok]}"
    return (ndcg(ids, good, ok), sum(i in good + ok for i in ids[:5]) / first, sum(i in ids for i in good) / len(good)), note


def prefilter(conn) -> float:
    """Phần ảnh rất hợp lọt qua vòng lọc thô của DB ở lượt đầu, khi câu tìm chưa có vector. Các điểm khác chấm trên cả kho nên không thấy lỗi ở đây."""
    kept = []
    for qs, good, _ in SHORT:
        for q in {change(q) for q in qs for change in (str, db.fold)}:
            where, params = db.search_sql(conn, q)
            ids = {r["id"] for r in conn.execute(f"SELECT m.id FROM memes m WHERE {where}", params).fetchall()}
            kept.append(sum(i in ids for i in good) / len(good))
    return sum(kept) / len(kept)


def sentence(n: int) -> bool:
    """Ảnh thứ n: tìm bằng một tình huống của nó, sau khi giấu tình huống đó khỏi chữ và vector của ảnh."""
    m = STORE[n]
    q = m["use_cases"][n % len(m["use_cases"])]
    hidden = m | {"use_cases": [u for u in m["use_cases"] if u != q]}
    encoder, center, _ = vectors._model()
    own = {"meme_id": m["id"], "vec": vectors._text(vectors.raw(encoder, hidden) - center)}
    cos = vectors.cosines(VECS, q) | vectors.cosines([own], q)
    return m["id"] in run(q, [hidden if x is m else x for x in STORE], cos)[:10]


def tag(job: tuple[str, list[int]]) -> tuple[int, int, int]:
    q, want = job
    ids = run(q)
    return len(want), len(set(want) & set(ids)), len(set(want) & set(ids[:len(want)]))


def report(pool, verbose: bool) -> None:
    rows = []
    for (row, note) in pool.map(judge, JUDGED):
        rows.append(row)
        if verbose:
            print(f"  {row[0]:.2f} {note}")
    for name, part in ("chỉnh", rows[::2]), ("kiểm tra", rows[1::2]):
        a = [sum(c) / len(part) for c in zip(*part)]
        print(f"{name:8} | nDCG@10 {a[0]:.3f} | P@5 {a[1]:.3f} | đủ {a[2]:.3f} | TB {a[3]:.0f} ảnh/câu")

    for name, change in ("có dấu", str), ("bỏ dấu", db.fold):
        jobs = [(n, (change(q), good, ok)) for n, (qs, good, ok) in enumerate(SHORT) for q in qs]
        found = list(pool.map(short, [job for _, job in jobs]))
        if verbose:
            print(*(f"  {row[0]:.2f} {note}" for row, note in found), sep="\n")
        for half in 0, 1:
            part = [row for (n, _), (row, _) in zip(jobs, found) if n % 2 == half]
            a = [sum(c) / len(part) for c in zip(*part)]
            print(f"Ngắn {name}, {('chỉnh', 'kiểm tra')[half]:8} | nDCG@10 {a[0]:.3f} | P@5 {a[1]:.3f} | đủ {a[2]:.3f}")

    picked = [n for n, m in enumerate(STORE) if m["use_cases"]][::3]
    hits = list(pool.map(sentence, picked, chunksize=8))
    print(f"Câu dài ({len(hits)} câu): ảnh gốc nằm trong 10 ảnh đầu {sum(hits) / len(hits):.1%}")

    owners: dict[str, set[int]] = {}
    for m in STORE:
        for t in m["keywords_vi"]:
            owners.setdefault(" ".join(db.words(t)), set()).add(m["id"])
    sample = sorted(t for t in owners if t)[::4]
    for name, change in ("có dấu", str), ("bỏ dấu", db.fold):
        total, found, top = map(sum, zip(*pool.map(tag, [(change(t), sorted(owners[t])) for t in sample], chunksize=16)))
        print(f"Từ khóa {name} ({len(sample)} từ): tìm ra {found / total:.1%}, đứng nhóm đầu {top / total:.1%}")

    for name, change in ("có dấu", str), ("bỏ dấu", db.fold):
        weights = {t: {m["id"]: m["tags"][t] for m in STORE if t in m["tags"]} for t in tagger.TAGS}
        rates = {t: sum(w.get(i, 0) for i in ids[:10]) / sum(sorted(w.values())[-10:])
                 for (t, w), ids in zip(weights.items(), pool.map(run, map(change, weights))) if w}
        low = min(rates, key=rates.get)
        print(f"50 tag {name}: {sum(rates.values()) / len(rates):.1%} trọng số cao nhất, thấp nhất là '{low}' {rates[low]:.1%}")


if __name__ == "__main__":
    conn = db.connect()
    store = [db.row_to_dict(r) for r in conn.execute(
        f"SELECT {db.SEARCH_COLUMNS} FROM memes m WHERE approved = 1 AND status = 'done' ORDER BY id").fetchall()]
    cast = "vec::text" if conn.kind == "pg" else "vec"
    vecs = [dict(r) for r in conn.execute(f"SELECT meme_id, {cast} AS vec FROM meme_vectors").fetchall()]
    init(store, vecs)
    with ProcessPoolExecutor(min(8, os.cpu_count() or 4), initializer=init, initargs=(store, vecs)) as workers:
        report(workers, "-v" in sys.argv)
    print(f"Lọc thô: {prefilter(conn):.1%} ảnh rất hợp lọt qua ở lượt đầu")
