# FindThatMeme

Website lưu trữ và tìm kiếm meme (FastAPI). Web chạy trên **Vercel**; DB (Postgres) và ảnh (Storage, bucket `memes`) ở **Supabase**.
Web KHÔNG tự phân tích ảnh và không dùng API key của model nào. **Thỉnh thoảng Claude Code chạy ở máy này để phân tích
những ảnh trong kho chưa có dữ liệu (ảnh đã có dữ liệu thì bỏ qua), nhập ảnh từ `inbox/`, và xử lý ảnh trùng.**

## Cấu trúc
- `app/main.py` – API + phục vụ web (`/`); Vercel tự nhận `app` ở đây. Chạy local: `./run.sh` → http://127.0.0.1:8000
- `app/config.py` – chọn chế độ: có `SUPABASE_DB_URL` → cloud; không có → local (`data/memes.db` + `data/uploads/`)
- `app/db.py` – schema, tìm kiếm không dấu, sổ ảnh trùng · `app/pg.py` – kết nối Postgres, dịch cú pháp SQLite · `app/storage.py` – lưu ảnh
- `app/tagger.py` – danh mục (`CATEGORIES`) và chuẩn hoá JSON tag
- `tools/memes.py` – CLI cho Claude · `tools/push_cloud.py` – đẩy kho local lên cloud lần đầu
- `data/uploads/` – ở chế độ cloud chỉ là cache/backup, CLI tự tải ảnh còn thiếu về · `inbox/` – nơi người dùng thả ảnh thủ công
- `.env` – chứa token: **không đọc, không in nội dung file này ra**; chỉ sửa đúng dòng cần sửa bằng `sed`
- SQL viết theo cú pháp SQLite nhưng phải chạy được cả trên Postgres (`RETURNING id`, `ON CONFLICT`, không `INSERT OR ...`).
- Giao dịch nhiều câu lệnh phải dùng `conn.batch([...])`: trên Postgres mỗi `execute()` tự commit riêng.
- Bảng mới trên Supabase phải bật RLS (danh sách trong `FTS_PG`, `app/db.py`), nếu không API công khai của Supabase đọc được.

## Trạng thái meme
| status | Nghĩa |
|---|---|
| `review` | chưa có dữ liệu, chờ Claude phân tích (khách chưa thấy ảnh này) |
| `done` | đã có dữ liệu → hiện công khai nếu `approved=1` |

## Quy trình khi người dùng nói "phân tích meme" / "duyệt meme" / "xử lý inbox" / "gắn tag meme mới"
Chạy lệnh từ thư mục gốc dự án bằng `.venv/bin/python -m tools.memes <lệnh>`.

1. `stats` – xem tổng quan. Dòng đầu cho biết đang làm trên kho CLOUD hay LOCAL; nếu là LOCAL mà web đã lên Vercel
   thì dừng lại báo người dùng (thiếu cấu hình trong `.env`).
2. `inbox` – nhập mọi ảnh trong `inbox/` vào kho (chống trùng: xem mục bên dưới).
3. `dupes` – xử lý ảnh trùng trước để khỏi phân tích hai lần.
4. `todo [số lượng]` – chỉ liệt kê ảnh CHƯA có dữ liệu, kèm đường dẫn ảnh. Ảnh đã có dữ liệu thì không đụng vào.
5. Với từng ảnh: **mở ảnh bằng Read** và tự quan sát, rồi viết JSON đầy đủ và `save <id> -` (đọc từ stdin, dùng heredoc).
   Để tiết kiệm hạn mức, trước đó thu nhỏ ảnh (cạnh dài 800px, JPEG) vào thư mục tạm rồi Read bản thu nhỏ; chữ trên ảnh
   vẫn đọc rõ. Xem và `save` theo lô 5 ảnh. Với GIF chỉ thấy được frame đầu – ghi chú điều đó nếu nội dung có vẻ
   phụ thuộc chuyển động.
6. Cuối cùng báo cáo ngắn: nhập bao nhiêu, phân tích bao nhiêu, còn lại bao nhiêu, cặp trùng nào cần người dùng quyết.

Với lô lớn (>30 ảnh) nên báo người dùng trước vì xem ảnh tốn hạn mức sử dụng.

## Tài khoản & phân quyền (`app/auth.py`)
| Vai trò | Quyền |
|---|---|
| Khách | xem, tìm kiếm, copy/tải ảnh **đã duyệt** |
| user | + đăng ảnh (`approved=0`, chờ admin duyệt), xem & rút lại ảnh chờ duyệt của mình |
| admin | + duyệt/từ chối, sửa tag thủ công, yêu cầu phân tích lại, xử lý ảnh trùng, xoá bất kỳ ảnh nào; ảnh admin đăng không cần duyệt |

- Ảnh user đăng: admin duyệt trên web → Claude phân tích ở lần chạy local sau → ảnh hiện công khai.
- Ảnh nhập từ `inbox/` (Claude làm) coi như admin đăng: `approved=1`.
- Tạo/quản lý admin: người dùng tự chạy `.venv/bin/python -m tools.users create-admin <tên>` (mật khẩu nhập ẩn).
  **Claude không tự đặt hay hỏi mật khẩu của người dùng.** Lệnh khác: `list`, `set-role`, `reset-password`.
- Nếu người dùng nhờ Claude duyệt ảnh chờ admin: `tools.memes approvals` → xem ảnh → `approve <id..>` / `reject <id..>`
  (reject xoá hẳn ảnh). Từ chối ảnh vi phạm (nội dung khiêu dâm thật, bạo lực thật, thông tin cá nhân người khác...),
  ảnh nsfw dạng chửi tục hài hước thì hỏi người dùng nếu chưa có quy định.
- `ALLOW_REGISTER=0` (Environment Variables trên Vercel) để đóng đăng ký công khai.
- URL ảnh trên Supabase Storage là công khai: ai biết đúng URL (tên là 16 ký tự hash, khó đoán) thì xem được cả ảnh chưa duyệt.

## Chống trùng ảnh (`app/imghash.py`)
- Trùng y hệt (SHA-256) → luôn chặn. Perceptual hash (pHash + dHash, có so cả bản lật ngang):
  khoảng cách ≤ 6 = **trùng** (nén lại, đổi cỡ, đổi định dạng, thêm viền, watermark, lật);
  7–14 = **nghi trùng** (bị cắt viền nhiều, HOẶC cùng ảnh gốc nhưng thêm chữ/ghép đồ khác – phải xem bằng mắt); ≥ 15 = ảnh khác (kể cả cùng template khác chữ).
- Web: ảnh trùng/nghi trùng bị giữ lại, hiện hộp thoại so sánh; người dùng có thể "vẫn tải lên" với ảnh nghi trùng.
- `inbox`: trùng → `inbox/_trung/`; nghi trùng → `inbox/_nghi_trung/`. Với ảnh nghi trùng, Claude **mở cả 2 ảnh
  bằng Read để so sánh**: nếu thật sự khác nhau thì `import <file> --force`, nếu trùng thì để nguyên trong `_nghi_trung/`
  và báo người dùng. Không tự xoá file trong `_trung/`/`_nghi_trung/` – người dùng tự dọn.
- **Sổ ảnh trùng** (bảng `dup_pairs`): ghi mọi cặp trùng/nghi trùng, gồm cả ảnh được "vẫn tải lên".
  Trạng thái `open` (chưa xử lý) · `different` (đã xem, không trùng, không báo lại) · `merged` (đã giữ 1, xoá 1, có ghi chú).
  - `dupes` quét toàn kho, ghi cặp mới và liệt kê cặp `open` → **mở cả 2 ảnh để so sánh**.
  - Khác nhau thật (khác chữ, khác đồ ghép): `different <id> <id>`.
  - Trùng thật: `merge <id giữ> <id xoá>` xoá hẳn một ảnh nên **phải hỏi người dùng trước**. Đề xuất giữ ảnh nét hơn;
    dữ liệu và tag thủ công tự chuyển sang ảnh giữ lại.
  - Admin cũng làm được trên web ở tab "🔁 Nghi trùng".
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

## Tiêu chuẩn tag
- Quan sát mắt, miệng, tay, tương tác → xác định cảm xúc **chính xác** (đắc ý ≠ vui ≠ điên; ngơ ngác ≠ ngạc nhiên;
  bịt miệng = bảo im lặng ≠ an ủi). Từ khóa theo **ý nghĩa người dùng sẽ gõ**, không tả ngoại hình.
- `keywords_vi` ưu tiên: ý nghĩa/cảm xúc → tiếng lóng mạng VN phù hợp (cạn lời, toang, hóng, ủa, hả, j zậy…)
  → cụm từ chính trong chữ trên ảnh → nhân vật/template → tình huống đời thường (deadline, sếp, crush…).
- Viết thường, đúng chính tả có dấu, 1-4 từ mỗi từ khóa; tối đa 3 từ khóa chứa tên nhân vật;
  không dùng từ vô nghĩa như "meme", "hình ảnh", "reaction image".
- Meme có nhiều cách hiểu phổ biến → đưa từ khóa cho cả các cách hiểu đó.

## Ghi chú
- Kho thật nằm trên cloud. Thay đổi schema phải chạy được cho cả SQLite lẫn Postgres (`db.init`).
- Vercel giới hạn request 4,5MB: web nén ảnh tĩnh quá 4MB; GIF quá 4MB thì đưa vào `inbox/` để nhập từ máy local.
- Tag thủ công của người dùng (`user_tags`) không bao giờ bị ghi đè khi `save`.
- Bấm "Yêu cầu phân tích lại" trên web đưa ảnh về `review`, lần chạy local sau `todo` sẽ liệt kê nó.
