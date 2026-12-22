"""Chấm chất lượng tìm kiếm trên kho thật (chỉ đọc). Chạy trước và sau khi sửa app/ranking.py, app/semantic.py, app/meanings.py.

    .venv/bin/python -m tools.search_eval          # điểm tổng
    .venv/bin/python -m tools.search_eval -v       # kèm từng câu: ảnh bị sót và ảnh lạ trong 5 ảnh đầu

JUDGED: câu tìm -> (id ảnh rất hợp, id ảnh có liên quan), Claude chấm theo nội dung ảnh, không nhìn kết quả tìm.
Đã chấm tới ảnh #269 và #421. Thêm nhiều ảnh mới thì bổ sung vào đây, không thì ảnh mới đúng nghĩa cũng bị tính là sai.
Các câu ở vị trí chẵn dùng để chỉnh thuật toán, vị trí lẻ chỉ để kiểm tra (điểm "kiểm tra" mới là điểm đáng tin).
- nDCG@10: ảnh hợp nhất có nằm trên đầu không · P@5: 5 ảnh đầu có bao nhiêu ảnh liên quan
- đủ: tìm ra bao nhiêu ảnh "rất hợp" · Tag: tìm đúng một từ khóa/cảm xúc thì ảnh mang tag đó có ra không, có nằm trong nhóm đầu không
"""

import math
import sys

from app import db, main

JUDGED = {
    "mèo khóc": ([38, 43, 230, 231, 233, 238, 241, 255, 259, 261, 263, 265], [17, 67, 28, 143, 202, 266]),
    "mệt mỏi quá": ([28, 21, 90, 41, 99, 421, 184, 187, 224, 228, 269], [110, 37, 39, 204, 236, 265]),
    "chó cười": ([47, 30, 147], [56, 95, 159, 144]),
    "sếp mắng": ([111, 49], [116, 80, 44, 69, 120, 157, 166, 221, 225, 240]),
    "hết tiền cuối tháng": ([53, 35], [52, 99, 118, 171, 148, 255, 265]),
    "không muốn đi làm": ([78, 99, 90, 169, 214], [421, 6, 41, 110, 28, 172, 184, 204, 228]),
    "con mèo đang ngủ": ([21, 185], [90, 41, 184, 204, 228, 203]),
    "xin lỗi": ([33, 17, 22, 183, 268], [104, 56, 101, 113, 120, 199, 153, 243]),
    "tức giận": ([60, 38, 115, 107, 103, 86, 150, 172, 222], [69, 45, 80, 111, 42, 20, 113, 178, 241, 155, 218, 235, 149]),
    "giận dỗi": ([33, 14, 38, 160, 251], [104, 42, 50, 105, 256, 166, 199, 250]),
    "đói bụng": ([95, 51, 117, 35], [98, 171, 195, 184]),
    "buồn ngủ": ([21, 90, 421, 41, 185, 204], [28, 78, 184, 187, 224, 228, 236]),
    "im đi": ([5, 97, 221, 183], [80, 89, 189]),
    "khinh bỉ": ([40, 50, 82, 114, 85, 154, 180, 222, 232, 242], [127, 42, 19, 145, 160, 223, 250]),
    "sợ ma": ([66, 177], [115, 107, 43, 155]),
    "hóng chuyện": ([18, 36, 96, 121, 176, 196], [35, 112, 59, 191, 190, 213, 234, 227]),
    "thất tình": ([76, 28, 37, 233, 244, 252], [110, 84, 30, 77, 173, 231, 238, 255, 265, 267, 263]),
    "nhớ em": ([129], [67, 76, 110, 173, 252]),
    "mèo tức giận": ([38, 115, 107, 103, 150, 222], [20, 108, 87, 113, 178, 241, 155, 235, 218]),
    "ghen": ([107], [97, 77, 63, 75, 13, 247]),
    "đánh nhau": ([87, 113, 20, 103, 139, 197, 205], [60, 62, 86, 150, 210, 246, 217]),
    "lười": ([78, 71, 169, 184, 214, 228], [99, 6, 23]),
    "chó buồn": ([30, 173, 252], [33, 56, 94, 187]),
    "trời ơi": ([24, 119, 266, 156, 234], [43, 48, 79, 123, 132, 170, 181, 190, 235]),
    "kệ mày": ([78, 41, 237], [126, 37, 71, 55, 169, 160, 257]),
    "toang rồi": ([100, 119, 56], [6, 48, 21, 170, 181, 188, 207, 213, 235]),
    "nhảy múa": ([22], [20, 57]),
    "mèo ăn": ([35, 98, 138], [51, 36]),
    "khoc": ([38, 43, 76, 173, 202, 230, 231, 233, 238, 241, 255, 259, 261, 263, 265], [30, 17, 104, 118, 67, 143, 216, 226]),
    "cười đểu": ([4, 47, 96, 102, 70, 147, 158, 260], [46, 83, 242, 193, 247]),
    "ngại quá": ([22, 101, 72, 245], [44, 68, 56, 91, 17, 253, 153, 135]),
    "người yêu cũ": ([], [76, 77, 28, 37, 75, 252, 244, 233, 263]),
    "nịnh sếp": ([], [94, 11, 64, 203]),
    "deadline dí": ([6], [126, 421, 100, 172, 269, 235, 224, 212]),
    "vkl": ([25, 249], [119, 24, 48, 79, 109, 132, 156, 234]),
    "bị bắt quả tang": ([56, 101, 188, 130], [15, 51, 79, 17, 190, 191, 213, 207]),
    "đòi nợ": ([45], [112, 121, 97, 205, 139, 176]),
    "chó nghi ngờ": ([85, 29, 162, 227], [32, 79, 250]),
    "không tin": ([19, 82, 179, 242], [24, 85, 29, 154, 162, 170]),
    "xin ăn": ([117, 195], [51, 95, 153, 167]),
    "ế": ([69, 75, 77], [63, 108, 244]),
    "nhậu": ([84, 34, 200, 233, 267], [21, 269]),
    "bị đánh": ([113, 62, 120, 157, 225], [60, 103, 69, 166, 197, 139]),
    "cô đơn": ([110, 76, 173, 244, 252], [75, 84, 30, 267, 233, 209]),
    "dễ thương": ([93, 106, 14, 185, 192, 195, 220, 206, 245], [117, 104, 193, 194, 196, 198, 204, 256, 137]),
    "cạn lời": ([91, 41, 50, 31, 118, 223, 239], [5, 82, 90, 123, 154, 170, 164, 229]),
    "tỏ tình": ([116, 105, 206], [129, 92, 210]),
    "meo hoang mang": ([123, 26, 125, 140, 188, 191, 213, 262], [48, 119, 51, 133, 190, 219, 220, 229]),
}


def ndcg(ids: list[int], good: list[int], ok: list[int]) -> float:
    gain = {**dict.fromkeys(ok, 1), **dict.fromkeys(good, 3)}
    dcg = lambda gains: sum(g / math.log2(i + 2) for i, g in enumerate(gains[:10]))
    return dcg([gain.get(i, 0) for i in ids]) / dcg(sorted(gain.values(), reverse=True))


def run(memes: list[dict], q: str, smart: bool) -> list[int]:
    return [m["id"] for m in main.rank_memes(q, memes, smart)]


def judged(memes: list[dict], smart: bool, verbose: bool) -> None:
    rows = []
    for q, (good, ok) in JUDGED.items():
        ids = run(memes, q, smart)
        p5 = sum(i in good + ok for i in ids[:5]) / min(5, len(good + ok))
        rows.append((ndcg(ids, good, ok), p5, sum(i in ids for i in good) / len(good) if good else 1.0, len(ids)))
        if verbose:
            print(f"  {rows[-1][0]:.2f} [{q}] {len(ids)} ảnh; đầu: {ids[:6]}; sót: {[i for i in good if i not in ids]}; "
                  f"lạ: {[i for i in ids[:5] if i not in good + ok]}")
    for name, part in ("chỉnh", rows[::2]), ("kiểm tra", rows[1::2]):
        a = [sum(c) / len(part) for c in zip(*part)]
        print(f"{'nâng cao' if smart else 'thường  '} | {name:8} | nDCG@10 {a[0]:.3f} | P@5 {a[1]:.3f} | đủ {a[2]:.3f} | TB {a[3]:.0f} ảnh/câu")


def tags(memes: list[dict]) -> None:
    owners: dict[str, set[int]] = {}
    for m in memes:
        for t in m["keywords_vi"] + m["emotions"] + m["user_tags"]:
            owners.setdefault(" ".join(db.words(t)), set()).add(m["id"])
    sample = sorted(t for t in owners if t)[::4]
    for name, change in ("có dấu", str), ("bỏ dấu", db.fold):
        found = top = total = 0
        for t in sample:
            ids, want = run(memes, change(t), False), owners[t]
            total += len(want)
            found += len(want & set(ids))
            top += len(want & set(ids[:len(want)]))
        print(f"Tag {name} ({len(sample)} tag): tìm ra {found / total:.1%}, đứng nhóm đầu {top / total:.1%}")


if __name__ == "__main__":
    store = [db.row_to_dict(r) for r in main.conn.execute(
        f"SELECT {db.SEARCH_COLUMNS} FROM memes m WHERE approved = 1 AND status = 'done'").fetchall()]
    for mode in (False, True):
        judged(store, mode, "-v" in sys.argv)
    tags(store)
