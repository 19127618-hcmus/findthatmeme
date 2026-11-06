# Kho Meme

Website lưu trữ và tìm kiếm meme (FastAPI + SQLite FTS5, chạy local). Khi tải ảnh lên qua web,
tag được sinh tự động bằng model rẻ trên OpenRouter (cấu hình trong `.env`). **Claude Code có nhiệm vụ
kiểm duyệt (verify) chất lượng tag và tự xử lý ảnh người dùng bỏ vào thư mục `inbox/`.**

## Cấu trúc
- `app/main.py` – API + phục vụ web (`/`), chạy: `./run.sh` → http://127.0.0.1:8000
- `app/tagger.py` – prompt, danh mục (`CATEGORIES`), schema, gọi OpenRouter/Anthropic
- `app/db.py` – SQLite (`data/memes.db`), chỉ mục FTS5 không dấu
- `tools/memes.py` – CLI cho Claude: nhập inbox, liệt kê, lưu tag đã duyệt
- `data/uploads/` – ảnh trong kho · `inbox/` – nơi người dùng thả ảnh thủ công
- `.env` – chứa API key: **không đọc, không in nội dung file này ra**; chỉ sửa đúng dòng cần sửa bằng `sed`

## Trạng thái meme
| status | Nghĩa |
|---|---|
| `pending` | model tự động đang phân tích (ảnh tải qua web) |
| `review` | ảnh từ `inbox/`, chờ Claude gắn tag |
| `done` | đã có tag. `verified=1` nghĩa là Claude đã kiểm tra → web hiện ✓ Verified |
| `error` | model tự động lỗi → Claude gắn tag thay |

## Quy trình khi người dùng nói "duyệt meme" / "xử lý inbox" / "gắn tag meme mới"
Chạy lệnh từ thư mục gốc dự án bằng `.venv/bin/python -m tools.memes <lệnh>`.

1. `stats` – xem tổng quan.
2. `inbox` – nhập mọi ảnh trong `inbox/` vào kho (chống trùng: xem mục bên dưới).
3. `todo` – liệt kê meme chưa verified kèm đường dẫn ảnh để xem.
4. Với từng meme:
   - `show <id>` để xem tag hiện có, rồi **mở ảnh bằng Read** và tự quan sát. Để tiết kiệm hạn mức, trước đó thu nhỏ
     ảnh (cạnh dài 800px, JPEG) vào thư mục tạm rồi Read bản thu nhỏ; chữ trên ảnh vẫn đọc rõ. Xem và `save` theo lô 5 ảnh.
     Với GIF chỉ thấy được frame đầu – ghi chú điều đó nếu nội dung có vẻ phụ thuộc chuyển động.
   - Nếu tag hiện có đã đúng và đủ → gom lại, cuối cùng chạy `ok <id> <id> ...`.
   - Nếu sai/thiếu/chưa có tag → viết JSON đầy đủ rồi `save <id> -` (đọc từ stdin, dùng heredoc).
     Khi sửa tag của model, giữ lại từ khóa đúng và bổ sung/thay phần sai.
5. Cuối cùng báo cáo ngắn: bao nhiêu ảnh nhập, bao nhiêu `ok`, bao nhiêu sửa, sửa gì đáng chú ý.

Với lô lớn (>30 ảnh) nên báo người dùng trước vì xem ảnh tốn hạn mức sử dụng.

## Tài khoản & phân quyền (`app/auth.py`)
| Vai trò | Quyền |
|---|---|
| Khách | xem, tìm kiếm, copy/tải ảnh **đã duyệt** |
| user | + đăng ảnh (`approved=0`, chờ admin duyệt), xem & rút lại ảnh chờ duyệt của mình |
| admin | + duyệt/từ chối, sửa tag thủ công, phân tích lại, xoá bất kỳ ảnh nào; ảnh admin đăng hiện ngay |

- Ảnh user đăng: Flash Lite gắn tag ngay (để admin duyệt nhanh) → admin duyệt trên web → Claude kiểm tra tag theo lô như cũ.
- Ảnh nhập từ `inbox/` (Claude làm) coi như admin đăng: `approved=1`.
- Tạo/quản lý admin: người dùng tự chạy `.venv/bin/python -m tools.users create-admin <tên>` (mật khẩu nhập ẩn).
  **Claude không tự đặt hay hỏi mật khẩu của người dùng.** Lệnh khác: `list`, `set-role`, `reset-password`.
- Nếu người dùng nhờ Claude duyệt ảnh chờ admin: `tools.memes approvals` → xem ảnh → `approve <id..>` / `reject <id..>`
  (reject xoá hẳn ảnh). Từ chối ảnh vi phạm (nội dung khiêu dâm thật, bạo lực thật, thông tin cá nhân người khác...),
  ảnh nsfw dạng chửi tục hài hước thì hỏi người dùng nếu chưa có quy định.
- `ALLOW_REGISTER=0` trong `.env` để đóng đăng ký công khai.
- Ảnh trong `/uploads/` vẫn truy cập được nếu biết đúng tên file (tên là 16 ký tự hash, khó đoán) – khi public
  cần chặn ảnh chưa duyệt ở tầng file nếu muốn chặt chẽ hơn.

## Chống trùng ảnh (`app/imghash.py`)
- Trùng y hệt (SHA-256) → luôn chặn. Perceptual hash (pHash + dHash, có so cả bản lật ngang):
  khoảng cách ≤ 6 = **trùng** (nén lại, đổi cỡ, đổi định dạng, thêm viền, watermark, lật);
  7–14 = **nghi trùng** (bị cắt viền nhiều, HOẶC cùng ảnh gốc nhưng thêm chữ/ghép đồ khác – phải xem bằng mắt); ≥ 15 = ảnh khác (kể cả cùng template khác chữ).
- Web: ảnh trùng/nghi trùng bị giữ lại, hiện hộp thoại so sánh; người dùng có thể "vẫn tải lên" với ảnh nghi trùng.
- `inbox`: trùng → `inbox/_trung/`; nghi trùng → `inbox/_nghi_trung/`. Với ảnh nghi trùng, Claude **mở cả 2 ảnh
  bằng Read để so sánh**: nếu thật sự khác nhau thì `import <file> --force`, nếu trùng thì để nguyên trong `_nghi_trung/`
  và báo người dùng. Không tự xoá file trong `_trung/`/`_nghi_trung/` – người dùng tự dọn.
- `dupes` quét toàn kho tìm cặp trùng (nên chạy khi duyệt định kỳ).
- `original_name` (tên file gốc) thường chứa gợi ý nội dung – đọc nó khi gắn tag.

## JSON khi `save`
```json
{
  "title": "Tom cười gian tính kế",
  "description": "1-3 câu: nội dung + ý nghĩa + khi nào dùng",
  "ocr_text": "chép nguyên văn chữ trên ảnh, giữ xuống dòng; không có thì \"\"",
  "template": "tên mẫu meme nếu chắc chắn, không thì \"\"",
  "category": "một giá trị trong CATEGORIES của app/tagger.py",
  "characters": ["Tom", "Tom and Jerry"],
  "emotions": ["gian xảo", "đắc ý"],
  "keywords_vi": ["15-25 từ khóa"],
  "keywords_en": ["10-15 từ khóa"],
  "use_cases": ["3-5 tình huống cụ thể"],
  "language": "vi | en | none",
  "nsfw": false
}
```
Danh mục hợp lệ: hài hước, động vật, phim ảnh, anime, game, thể thao, chính trị, công việc, học tập,
tình yêu, gia đình, công nghệ, lập trình, đồ ăn, người nổi tiếng, reaction, wholesome, dark humor, khác.

## Tiêu chuẩn tag (giống prompt trong `app/tagger.py`)
- Quan sát mắt, miệng, tay, tương tác → xác định cảm xúc **chính xác** (đắc ý ≠ vui ≠ điên; ngơ ngác ≠ ngạc nhiên;
  bịt miệng = bảo im lặng ≠ an ủi). Từ khóa theo **ý nghĩa người dùng sẽ gõ**, không tả ngoại hình.
- `keywords_vi` ưu tiên: ý nghĩa/cảm xúc → tiếng lóng mạng VN phù hợp (cạn lời, toang, hóng, ủa, hả, j zậy…)
  → cụm từ chính trong chữ trên ảnh → nhân vật/template → tình huống đời thường (deadline, sếp, crush…).
- Viết thường, đúng chính tả có dấu, 1-4 từ mỗi từ khóa; tối đa 3 từ khóa chứa tên nhân vật;
  không dùng từ vô nghĩa như "meme", "hình ảnh", "reaction image".
- Meme có nhiều cách hiểu phổ biến → đưa từ khóa cho cả các cách hiểu đó.

## Ghi chú
- Mọi dữ liệu (`data/`) hiện chỉ ở máy local. Khi app public sẽ đưa DB + ảnh lên server sau (chưa làm).
- Tag thủ công của người dùng (`user_tags`) không bao giờ bị ghi đè khi `save`.
- Bấm "Phân tích lại" trên web sẽ gọi model tự động và bỏ cờ verified.
