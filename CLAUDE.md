# FindThatMeme

Website lưu trữ và tìm kiếm meme (FastAPI). Web chạy trên **Vercel**; DB (Postgres) và ảnh (Storage, bucket `memes`) ở **Supabase**.
Web KHÔNG tự phân tích ảnh và không dùng API key nào; tìm kiếm chạy một model chữ nhỏ ngay trên Vercel. **Thỉnh thoảng Claude Code chạy ở máy này để phân tích
những ảnh trong kho chưa có dữ liệu (ảnh đã có dữ liệu thì bỏ qua), nhập ảnh từ `inbox/`, và xử lý ảnh trùng.**

## Cấu trúc
- `app/main.py` – API + phục vụ web (`/`); Vercel tự nhận `app` ở đây. Chạy local: `./run.sh` → http://127.0.0.1:8000
- `app/config.py` – chọn chế độ: có `SUPABASE_DB_URL` → cloud; không có → local (`data/memes.db` + `data/uploads/`)
- `app/db.py` – schema, tìm kiếm không dấu, sổ ảnh trùng · `app/pg.py` – kết nối Postgres, dịch cú pháp SQLite · `app/storage.py` – lưu ảnh
- `app/tagger.py` – 50 tag cố định (`TAGS`), thang trọng số và chuẩn hoá JSON nhãn
- `app/ranking.py` – chấm điểm xếp hạng kết quả tìm · `app/vectors.py` + `app/model/` – vector nghĩa · `app/semantic.py` + `app/meanings.py` – bảng nhóm nghĩa
- `app/mp4.py` – kiểm tra và làm sạch video (không cần ffmpeg) · `tools/video.py` – chuyển mã, ảnh bìa, tờ khung hình (ffmpeg, chỉ ở máy local)
- `tools/memes.py` – CLI cho Claude · `tools/push_cloud.py` – đẩy kho local lên cloud lần đầu
- `extension/` – extension Chrome tìm meme bằng `/meme` trên Facebook, Messenger · `app/suggest.py` – `/suggest.json` cho bản extension 1.0 cũ
- `data/uploads/` – ở chế độ cloud chỉ là cache/backup, CLI tự tải ảnh còn thiếu về · `inbox/` – nơi người dùng thả ảnh thủ công
- `.env` – chứa token: **không đọc, không in nội dung file này ra**; chỉ sửa đúng dòng cần sửa bằng `sed`
- SQL viết theo cú pháp SQLite nhưng phải chạy được cả trên Postgres (`RETURNING id`, `ON CONFLICT`, không `INSERT OR ...`).
- Giao dịch nhiều câu lệnh phải dùng `conn.batch([...])`: trên Postgres mỗi `execute()` tự commit riêng.
- Bảng mới trên Supabase phải bật RLS (danh sách trong `FTS_PG`, `app/db.py`), nếu không API công khai của Supabase đọc được.

## Hệ thống tag
- Chỉ có **50 tag cố định** (`TAGS` trong `app/tagger.py`), không còn danh mục, cảm xúc, ngoại hình hay tag thủ công tự do. Mỗi ảnh 1-5 tag, **tag nào cũng phải có trọng số 1-10**.
  Lưu ở bảng `meme_tags(meme_id, tag, weight)`; tag lạ hay thiếu trọng số thì `tagger.tags` báo lỗi và không lưu gì.
- `tools.memes tags` xem mỗi tag có bao nhiêu ảnh; `tools.memes tags <file.json>` thay tag của nhiều ảnh (`{"<id>": {"<tag>": 1..10}}`), không đụng nhãn khác.
- Mỗi tag khai báo các nhóm nghĩa nó gom (`app/meanings.py`), tên tag phải là cụm có trong bảng nghĩa. Thêm, đổi, bỏ tag là việc người dùng quyết; đổi tên thì phải đổi cả trong `meme_tags`.
- `keywords_vi`, `keywords_en` **không phải tag** mà là từ ẩn để tìm (hành động, câu nói, ngoại hình), không hiện trên web. Bỏ chúng thì mất khoảng 20% ảnh đáng ra phải tìm thấy (đã đo).
- Cột cũ `emotions`, `appearance`, `user_tags` chỉ còn được đọc gộp vào `keywords_vi` (`LEGACY_WORDS`, `app/db.py`), `save` thì xoá trắng. `category`, `scores` không dùng nữa.

## Trạng thái meme
| status | Nghĩa |
|---|---|
| `review` | chờ Claude gắn nhãn và vector; có thể trống nhãn hoặc mới có nhãn admin nhập tay |
| `done` | Claude đã làm xong |

Khách thấy mọi ảnh `approved=1`, **kể cả ảnh chưa có nhãn** (`visible_sql`).

## Quy trình khi người dùng nói "phân tích meme" / "duyệt meme" / "xử lý inbox" / "gắn tag meme mới"
Chạy lệnh từ thư mục gốc dự án bằng `.venv/bin/python -m tools.memes <lệnh>`.

1. `stats` – xem tổng quan. Dòng đầu cho biết đang làm trên kho CLOUD hay LOCAL; nếu là LOCAL mà web đã lên Vercel
   thì dừng lại báo người dùng (thiếu cấu hình trong `.env`).
2. `inbox` – nhập mọi ảnh trong `inbox/` vào kho (chống trùng: xem mục bên dưới).
3. `dupes` – xử lý ảnh trùng trước để khỏi phân tích hai lần.
4. `todo [số lượng]` – chỉ liệt kê ảnh `review`, kèm đường dẫn ảnh. Ảnh `done` thì không đụng vào.
   Dòng ghi "ĐÃ CÓ NHÃN NHẬP TAY" thì `show <id>` trước: `save` ghi đè toàn bộ, nên JSON phải **giữ nguyên tiêu đề, mô tả, tag, trọng số và từ khóa người dùng đã nhập**,
   chỉ điền chỗ trống và thêm tag, từ khóa còn thiếu. Đã đủ 5 tag thì không thêm tag.
5. Với từng ảnh: **mở ảnh bằng Read** và tự quan sát, rồi viết JSON đầy đủ và `save <id> -` (đọc từ stdin, dùng heredoc).
   Để tiết kiệm hạn mức, trước đó thu nhỏ ảnh (cạnh dài 800px, JPEG) vào thư mục tạm rồi Read bản thu nhỏ; chữ trên ảnh
   vẫn đọc rõ. Xem và `save` theo lô 5 ảnh. Với GIF chỉ thấy được frame đầu – ghi chú điều đó nếu nội dung có vẻ
   phụ thuộc chuyển động. Video thì xem mục "Video".
6. Cuối cùng báo cáo ngắn: nhập bao nhiêu, phân tích bao nhiêu, còn lại bao nhiêu, cặp trùng nào cần người dùng quyết.

Với lô lớn (>30 ảnh) nên báo người dùng trước vì xem ảnh tốn hạn mức sử dụng.

## Video
- Video là một dòng trong `memes` có `duration` (giây); ảnh thì `duration` = NULL. Trong kho luôn là `.mp4` H.264 + AAC, ảnh bìa nằm ở `thumb/<tên>.webp`.
- Web chỉ nhận MP4/MOV H.264 + AAC, tối đa 4MB và `mp4.MAX_SECONDS`, vì Vercel không có ffmpeg. Trình duyệt chụp ảnh bìa (`makePoster`) gửi kèm trong `poster`.
  File nặng hơn hoặc loại khác (HEVC, VP9, WebM...) thì thả vào `inbox/`: ffmpeg tự chuyển mã, thu về tối đa 1280px.
- `app/mp4.py` xoá GPS, ngày quay và track lạ bằng cách ghi đè số 0, không dời byte nào. Thêm loại hộp vào `KEEP` thì phải chắc nó không chứa thông tin riêng tư.
- Khi phân tích: `todo` trả về một tờ ghép 9 khung hình (trái sang phải, trên xuống dưới). Đọc cả mạch chuyện, không chỉ một khung. Claude không nghe được tiếng,
  nên `todo` in kèm **lời thoại do máy chép** (`video.transcript`, whisper-cli chạy ngay trên máy, không gửi đi đâu; lưu ở `data/previews/<tên>.txt`).
  - Lời chép có thể sai hoặc bịa ra khi chỉ có nhạc, nhất là khi ngôn ngữ đoán được không hợp với video (vd video Việt mà ra `en`, `ru`): đối chiếu với phụ đề, hình và tên gốc. Câu nói chính nghe hợp lý thì đưa vào `keywords_vi` và mô tả;
    `ocr_text` chỉ ghi chữ nhìn thấy trên hình. Không chắc thì đừng dùng, và báo người dùng những video cần họ bổ sung.
  - Cần `brew install whisper-cpp` và model `ggml-large-v3-turbo-q5_0.bin` (574MB, từ huggingface.co/ggerganov/whisper.cpp) đặt trong `data/models/`.
    Thiếu thì `todo` vẫn chạy, chỉ không có lời thoại; hỏi người dùng trước khi tải.
- Chống trùng: hash tính trên khung hình chính giữa, chỉ so video với video dài chênh nhau tối đa 1 giây. Video cùng hình có thể khác tiếng nên `inbox` luôn đưa vào
  `_nghi_trung/`, không tự kết luận là trùng. Không bắt được video bị cắt ngắn.
- Lưới chỉ hiện ảnh bìa và không ưu tiên tải nó lúc mở trang; file video chỉ tải khi bấm vào xem.
- Bucket trên Supabase phải cho phép `video/mp4`: chạy `tools.memes bucket` một lần (và mỗi khi đổi loại file trong `app/config.py`).

## Tài khoản & phân quyền (`app/auth.py`)
| Vai trò | Quyền |
|---|---|
| Khách | xem, tìm kiếm, copy/tải ảnh **đã duyệt** |
| user | + lưu ảnh yêu thích; xem & rút lại ảnh chờ duyệt mình đã đăng từ trước (không đăng ảnh mới được nữa) |
| admin | + đăng ảnh, duyệt/từ chối, sửa tay mọi nhãn, tag và trọng số (nút "Sửa nhãn"), yêu cầu phân tích lại, xử lý ảnh trùng, xoá bất kỳ ảnh nào; quản lý người dùng; ảnh admin đăng không cần duyệt |

- **Chỉ admin đăng được ảnh** (`POST /api/memes` dùng `require_admin`; nút "Tải lên", kéo thả, dán ảnh trên web cũng chỉ chạy với admin), nên ảnh mới luôn `approved=1`.
  Ảnh hiện công khai ngay dù chưa có nhãn. Đăng xong một ảnh thì web mở luôn chi tiết để admin nhập nhãn tay nếu muốn; nhập hay không thì ảnh vẫn ở `review`
  cho tới khi Claude chạy local gắn đủ nhãn và vector.
  Mục chờ duyệt chỉ còn cho ảnh thành viên đăng từ trước.
- Ảnh nhập từ `inbox/` (Claude làm) coi như admin đăng: `approved=1`.
- Ai đăng nhập cũng tự đổi được mật khẩu trên web (bấm tên tài khoản → Đổi mật khẩu); đổi xong thì các thiết bị khác bị đăng xuất.
- Admin quản lý tài khoản trên web (bấm tên tài khoản → Quản lý người dùng, API `/api/users`): chỉ tạo, đặt lại mật khẩu, xoá **thành viên**.
  **Web không được có đường nào tạo, cấp quyền hay sửa tài khoản admin**: việc đó chỉ làm từ terminal. Xoá tài khoản thì ảnh đã đăng vẫn ở lại kho (`uploaded_by` = NULL).
- Điều kiện tên/mật khẩu nằm ở `app/auth.py` và `RULES` trong `static/index.html`: sửa thì sửa cả hai.
- Tạo/quản lý admin: người dùng tự chạy `.venv/bin/python -m tools.users create-admin <tên>` (mật khẩu nhập ẩn).
  **Claude không tự đặt hay hỏi mật khẩu của người dùng.** Lệnh khác: `list`, `set-role`, `reset-password`.
- Nếu người dùng nhờ Claude duyệt ảnh chờ admin: `tools.memes approvals` → xem ảnh → `approve <id..>` / `reject <id..>`
  (reject xoá hẳn ảnh). Từ chối ảnh vi phạm (nội dung khiêu dâm thật, bạo lực thật, thông tin cá nhân người khác...),
  ảnh nsfw dạng chửi tục hài hước thì hỏi người dùng nếu chưa có quy định.
- `ALLOW_REGISTER=0` (Environment Variables trên Vercel) để đóng đăng ký công khai.
- URL ảnh trên Supabase Storage là công khai: ai biết đúng URL (tên là 16 ký tự hash, khó đoán) thì xem được cả ảnh chưa duyệt.

## Bảo mật
- Trang chủ có CSP chỉ cho chạy đúng các đoạn `<script>` trong `static/index.html` (`page_csp`): **không dùng `onclick="..."` hay thuộc tính `on*` nào trong HTML**,
  gắn sự kiện bằng JS. Thêm script, font, ảnh hay API từ tên miền khác thì phải thêm vào `page_csp`.
- Mọi giới hạn số lượt (đăng nhập, đăng ký, chạy model) khai báo ở `LIMITS` trong `app/auth.py`, đếm bằng `auth.allow`, lưu ở bảng `login_fails`.
- Ảnh tải lên: chỉ giải mã JPEG/PNG/GIF/WebP, tối đa `db.MAX_PIXELS`, đuôi file lấy theo nội dung thật, và làm sạch (`app/imgclean.py`) trước khi lưu:
  chỉ giữ các phần cần để hiện ảnh (danh sách `_KEEP`), nên GPS/EXIF, chú thích, khối lạ và mã nối đuôi file đều bị bỏ. Đừng đổi thành danh sách phần phải bỏ.
- Đăng xong là công khai ngay, nên web luôn cho xem lại và hỏi trước khi gửi (`pickFiles`), kể cả khi dán hay thả ảnh. Đừng bỏ bước này.
- API không trả người đăng và tên file gốc cho người không liên quan (`load_meme`); thêm trường riêng tư mới thì loại ở đó.
- Web không nhận URL từ người dùng. Nếu thêm tính năng tải ảnh từ link thì phải chặn IP nội bộ, kể cả sau chuyển hướng (SSRF).
- Kết nối Postgres bắt buộc TLS. Bản local chỉ nghe ở `127.0.0.1`; trong code và tài liệu ghi `127.0.0.1`, không ghi `localhost`.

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
    dữ liệu và tag tự chuyển sang ảnh giữ lại nếu nó chưa có.
  - Admin cũng làm được trên web ở tab "🔁 Nghi trùng".
- `original_name` (tên file gốc) thường chứa gợi ý nội dung – đọc nó khi gắn tag.

## Xếp hạng kết quả (`app/ranking.py`)
- DB chỉ lọc thô ảnh có ít nhất một từ, một cụm đồng nghĩa trong bảng nghĩa, hoặc nằm trong `NEAREST` ảnh gần nghĩa nhất; lọc thật và thứ tự do `ranking.search` làm, giống nhau ở SQLite và Postgres.
- Câu tìm được tách thành các ý (`semantic.Table.units`), bỏ từ đệm (`FILLER`): "con mèo đang ngủ" → mèo + ngủ.
  Khớp chặt: đủ mọi ý, đúng dấu, các từ của một ý nằm liền nhau. Khớp lỏng (rải rác, sai dấu, mới gõ nửa từ) chỉ dùng khi quá ít ảnh khớp chặt (`FEW`).
- Con vật (`SUBJECTS`) chỉ là điều kiện có/không, thứ tự do các ý còn lại quyết định.
- **Sửa thuật toán hay bảng nghĩa thì chạy `.venv/bin/python -m tools.search_eval` trước và sau** (`-v` xem từng câu), điểm không được giảm.
  Xoá ảnh có trong `JUDGED`, `SHORT` thì sửa lại đáp án ở đó.
- Người dùng chủ yếu tìm 1-2 từ về cảm xúc, hành động, ngoại hình: ưu tiên nhóm câu này (`SHORT`) hơn câu dài. Mỗi hành động, nét ngoại hình là một nhóm riêng
  trong `app/meanings.py`, đừng gộp vào nhóm cảm xúc ("trợn mắt" không phải "doạ nạt").
- Điểm cao: trùng khít tag có trọng số cao, có trong tiêu đề, từ khóa đứng **đầu** `keywords_vi`, đúng dấu, các từ liền cụm.
  Điểm thấp: chỉ nhắc trong mô tả/`use_cases`, hoặc nằm trong từ ghép khác nghĩa ("buồn" trong "buồn ngủ", theo `meanings.py`).
- Trọng số của tag nhân vào cả khớp chữ lẫn bảng nghĩa (`semantic.strength`), và vào mọi từ khóa thuộc tag đó (`semantic.keyword_strength`):
  từ khóa "rưng rưng" ở ảnh khóc 9 đứng trên ở ảnh khóc 5. Bấm một tag trên web thì ảnh xếp theo trọng số của tag đó.
- Vì vậy trọng số, từ trong `title` và thứ tự `keywords_vi` quyết định ảnh đứng ở đâu.

## Ảnh đã lưu và ảnh hay dùng
- Lưu (nút tim, tab "Đã lưu"): bảng `saves`, chỉ người đăng nhập. `PUT`/`DELETE /api/memes/{id}/save`.
- Mỗi lần copy, chia sẻ, tải **thành công**, web gọi `POST /api/memes/{id}/use`; đếm theo ngày trong `meme_uses`. Khách gộp chung `user_id = 0`
  (không lưu ai dùng ảnh nào ở đó), mỗi IP chỉ tính một lượt mỗi giờ cho mỗi ảnh.
- Trang chủ và hàng nút lọc khi không gõ câu tìm (bấm một tag thì trọng số xét trước hết): tối đa `HOT_MAX` ảnh hay dùng trong `HOT_DAYS` ngày lên đầu (ảnh chính mình hay dùng trước, rồi của mọi người),
  sau đó mới nhất trước (`db.hot_sql`). Kết quả tìm kiếm, tab duyệt và "Ảnh của tôi" không bị ảnh hưởng.
- Gộp ảnh trùng thì lượt lưu, lượt dùng chuyển sang ảnh giữ lại; xoá ảnh hay tài khoản thì xoá theo.

## Tìm kiếm hybrid (`/api/memes?q=`)
- Mọi câu tìm đều chấm bằng ba nguồn rồi cộng thành một điểm (`ranking.search`): khớp chữ, bảng nghĩa `app/meanings.py` (hiểu tiếng lóng),
  và vector (gte-multilingual-base int8, đã cắt từ vựng; hiểu câu dài và từ không có trong bảng). Không có nút hay chế độ riêng.
- Vector ảnh nằm ở bảng `meme_vectors` (pgvector trên Supabase, chữ JSON ở SQLite), tự tính lại trong `db.reindex` khi `save`, sửa nhãn, sửa tag.
  Thiếu hay lỗi thì ảnh vẫn tìm được bằng chữ; bù bằng `.venv/bin/python -m tools.memes vectors`.
- Chạy model trên Vercel chậm, nên vector câu tìm được lưu ở `query_vectors` (khoá là mã băm, không lưu nguyên văn). Câu chưa có vector thì API trả ngay
  ảnh khớp chữ kèm header `X-Partial`, web gọi lại với `full=1` để chạy model rồi sắp lại lưới.
  `tools.memes vectors` tính sẵn cho mọi tag, tình huống trong kho và từ trong bảng nghĩa: chạy sau mỗi đợt phân tích ảnh mới.
- Đổi model, `vectors.parts` thì chạy `tools.build_semantic --center` rồi `tools.memes vectors --all`, không thì vector cũ và mới không so được với nhau.
- Model lỗi thì tìm bằng chữ và bảng nghĩa. Bảng nghĩa không lưu gì trong DB nên sửa bảng là có hiệu lực ngay.
- Sau khi phân tích ảnh mới: `.venv/bin/python -m tools.build_semantic --missing` liệt kê từ khóa có ở nhiều ảnh mà chưa có trong bảng;
  thêm từ đáng thêm vào đúng nhóm.
- `app/model/model.onnx` chỉ có cấu trúc, trọng số nằm ở `weights.*` để onnxruntime map thẳng từ đĩa (nạp cả khối vào RAM tốn thêm ~250MB, đỉnh ~800MB).
  Đừng gộp lại, đừng bật lại prepacking/arena trong `vectors.py`.
- Model chỉ được nạp ở lượt tìm đầu tiên (`vectors._load`), không nạp lúc khởi động: mở trang chủ không cần tới nó.
- Vercel giới hạn 500MB mỗi function, hiện dùng khoảng 365MB; file trong `app/model/` phải dưới 100MB mỗi file (GitHub).

## Extension Chrome (`extension/`)
- Gõ `/meme mèo khóc` thì mới tìm (`COMMAND` trong `content.js`; nhận cả `/mêm` vì Telex tự bỏ dấu), dùng chung `/api/memes?q=` với web, gồm cả lượt `full=1` khi có `X-Partial`.
  Chỉ gõ `/meme` thì hiện ảnh hay dùng từ `/first.json`. Gọi với `credentials: "omit"` để không lộ ảnh chưa duyệt.
- **Chỉ phần chữ sau `/meme` được rời khỏi máy**, không gửi chữ khác trong ô. Không tự gửi tin: chỉ đính file, người dùng bấm gửi.
- Đang ở lệnh `/meme` thì Enter là chọn ảnh, không được để trang gửi chữ lệnh đi. Chọn xong phải xoá đoạn lệnh, giữ chữ gõ trước đó (`eraseCommand`):
  Facebook dùng Lexical, phải phát `beforeinput` chứ không chỉ `execCommand`. Sửa chỗ này thì thử cả ca trong ô chỉ có mỗi lệnh.
- `/suggest.json` không còn được bản mới dùng, giữ lại cho người còn cài bản 1.0; bỏ được thì bỏ cùng `app/suggest.py`.
- `content.js` tìm ô gõ bằng `EDITOR`, loại ô viết bài đăng bằng `POST` (theo nhãn tiếng Việt, tiếng Anh). Đính file bằng cách phát sự kiện `paste`; trang không nhận thì copy để người dùng tự dán.
- Ảnh trên dải vẽ bằng canvas từ dữ liệu do `background.js` tải, vì CSP của Facebook chặn ảnh từ tên miền khác.
- Nút "Tải extension" trên web tải `/extension.zip`, máy chủ đóng gói từ thư mục `extension/` nên đừng thêm thư mục này vào `.vercelignore`.
  Sửa code extension thì tăng `version` trong `manifest.json`; người đã cài tay phải tự tải lại bản mới.
- Đổi tên miền thì sửa `config.js`, `manifest.json`, `popup.html`, link trong `content.js`. Đổi dạng `/api/memes`, `/first.json` thì bản extension đã cài vẫn phải đọc được.

## JSON khi `save`
```json
{
  "title": "Tom cười gian tính kế",
  "description": "1-3 câu: nội dung + ý nghĩa + khi nào dùng",
  "ocr_text": "chép nguyên văn chữ trên ảnh, giữ xuống dòng; không có thì \"\"",
  "template": "tên mẫu meme nếu chắc chắn, không thì \"\"",
  "characters": ["Tom", "Tom and Jerry"],
  "tags": {"gian xảo": 10, "đắc ý": 8, "cà khịa": 5},
  "keywords_vi": ["10-20 từ ẩn để tìm"],
  "keywords_en": ["5-10 từ"],
  "use_cases": ["3-5 tình huống cụ thể"],
  "language": "vi | en | none",
  "nsfw": false
}
```
`tags` chỉ lấy trong 50 tag này: vui, buồn cười, buồn, khóc, đau lòng, cô đơn, tủi thân, tức giận, khó chịu, giận dỗi, cay cú, sợ hãi, lo lắng, bất ngờ, khó hiểu, ngơ ngác, nghi ngờ, khinh bỉ, chê bai, ghê tởm, cà khịa, gian xảo, đắc ý, tự tin, ngầu, bất lực, cạn lời, cam chịu, mệt mỏi, chán nản, buồn ngủ, lười, ngại ngùng, gượng cười, xin lỗi, bất cần, trầm tư, đáng yêu, cầu xin, yêu thương, thả thính, thèm thuồng, đồng tình, từ chối, hóng hớt, đánh nhau, doạ nạt, chào hỏi, công việc, lầy lội. Nghĩa của từng tag xem `tools.memes tags`.

## Tiêu chuẩn tag
- **Đọc theo nghĩa meme, không chỉ tả cảnh thật.** Với mỗi ảnh, trả lời đủ 3 câu trước khi viết JSON:
  1. *Nghĩa đen*: ai đang làm gì? Soi từng tay/chân, tư thế, ánh mắt; phóng to chỗ khó nhìn.
  2. *Nghĩa meme*: dáng/tay/mặt này giống động tác hay tình huống nào của người? Liên hệ văn hoá và mạng xã hội VN
     (hoà thượng chào "A Di Đà Phật", chào cờ/chào Đảng, vái lạy, khoanh tay xin lỗi, sếp mắng, đòi nợ, hóng drama…).
  3. *Nghĩa dùng*: người ta gửi ảnh này để nói câu gì? Câu đó phải có trong từ khóa.
- Nghĩa meme mạnh nhất lên `title` và đầu `description`; nghĩa đen và các cách hiểu khác vẫn phải có trong từ khóa và `use_cases`.
  Mỗi ảnh nên có từ 2 cách hiểu trở lên nếu ảnh thật sự gợi ra; không bịa nghĩa mà nhìn ảnh không thấy.
- **Bắt buộc có từ khóa hành động**: 3-6 động từ gọi đúng việc đang thấy trong ảnh, theo từ người ta buột miệng nói khi nhìn ảnh,
  kèm từ đồng nghĩa (vd: cắn, đớp, táp, ngoạm, há mồm). Hành động dễ thấy nhất phải đứng **đầu** `keywords_vi`, có trong `title`
  và `description`, có bản tiếng Anh trong `keywords_en`, và có ít nhất 1 `use_cases` dùng theo nghĩa đó. Đừng chỉ ghi cảm xúc suy ra từ hành động.
  Trước khi `save`, tự hỏi: "người chưa biết ảnh này nhìn 1 giây sẽ nói con này đang làm gì?" – từ đó đã đứng đầu chưa?
  Ảnh thật sự không có hành động (chỉ chữ, mặt đơ) thì dùng tư thế/ánh mắt (nhìn chằm chằm, ngồi im, nằm dài).
- Ví dụ đã sửa: chó há mồm to lao tới = cắn/đớp/táp (nghĩa phụ: gào thét, chửi); mèo dựng một chân trước ngực = hoà thượng chào (không phải "giơ tay xin chào");
  mèo con giơ tay ngang trán trước máy sưởi = chào Đảng (nghĩa phụ: sưởi ấm, che mặt vì chói).
- Quan sát mắt, miệng, tay, tương tác → xác định cảm xúc **chính xác** (đắc ý ≠ vui ≠ điên; ngơ ngác ≠ ngạc nhiên;
  bịt miệng = bảo im lặng ≠ an ủi). Từ khóa theo **ý nghĩa người dùng sẽ gõ**, không tả ngoại hình.
- `keywords_vi` ưu tiên: hành động dễ thấy nhất → ý nghĩa/cảm xúc → tiếng lóng mạng VN phù hợp (cạn lời, toang, hóng, ủa, hả, j zậy…)
  → cụm từ chính trong chữ trên ảnh → nhân vật/template → tình huống đời thường (deadline, sếp, crush…).
- Viết thường, đúng chính tả có dấu, 1-4 từ mỗi từ khóa; tối đa 3 từ khóa chứa tên nhân vật;
  không dùng từ vô nghĩa như "meme", "hình ảnh", "reaction image".
- **Chọn 1-5 tag và chấm trọng số riêng cho từng ảnh**, theo mức rõ khi nhìn ảnh: 9-10 = nhìn là thấy ngay, nghĩa chính; 7-8 = thấy rõ;
  5-6 = ý phụ, hoặc chỉ nhân vật phụ mang; 3-4 = thoáng qua; 1-2 = suy diễn (thường nên bỏ). Ít mà đúng hơn nhiều mà loãng: đa số ảnh chỉ cần 2-3 tag.
  Đừng cho mọi tag 10: mèo đầu dấu hỏi là khó hiểu 9, ngơ ngác 6, buồn 4. Không có tag nào hợp thì báo người dùng, không tự đặt tag mới.
- Ngoại hình nổi bật tới mức gây cười hoặc người ta sẽ tìm theo nó (béo, gầy, cơ bắp, hói, lùn, mặt to…) thì đưa 1-3 từ vào `keywords_vi`; không ghi màu lông, quần áo, giới tính.
- Type (`gif`, `video`) tự suy ra từ đuôi file (`TYPES`, `app/db.py`), không lưu trong DB và **không cần ghi vào từ khóa**.
- Meme có nhiều cách hiểu phổ biến → đưa từ khóa cho cả các cách hiểu đó.

## Ghi chú
- Tiết kiệm RAM và khởi động nguội: numpy, Pillow, `imghash`, httpx chỉ import bên trong hàm cần tới, không để ở đầu `main.py`/`db.py`/`storage.py`.
- `GET /api/memes` chỉ trả các trường của thẻ ảnh (`db.card`); web cần thêm trường nào trên lưới thì thêm vào `CARD_COLUMNS` và `CARD_FIELDS`.
  Thêm trường chấm điểm vào `ranking.WEIGHTS` thì phải có trong `SEARCH_COLUMNS`. Dữ liệu đầy đủ lấy ở `/api/memes/{id}`.
- Xem chi tiết trên PC (từ 701px) có ba bố cục theo tỉ lệ ảnh (`shapeOf` trong `static/index.html`): `tall` (< 0,8) và `square` (< 1,3) đặt ảnh bên trái,
  thông tin cuộn riêng bên phải; `wide` đặt ảnh trên, dưới là mô tả cạnh các nút rồi nhãn chia đều hai cột. Mobile dùng chung một cột.
- Trang chủ và logo được CDN của Vercel giữ sẵn, tự làm mới khi deploy. Không đặt cache kiểu đó cho `/api/*` (kết quả tuỳ người xem).
- Mở trang: web hiện tạm `/first.json` (trang đầu công khai, CDN giữ sẵn) vì máy chủ Vercel ngủ dậy mất tới 5 giây, rồi `/api/memes` trả về thì khớp lại lưới.
  `/first.json` không được đọc cookie hay chứa gì ngoài ảnh công khai. Lúc mở trang chỉ tải `FIRST` ảnh đầu, ảnh khác giữ chỗ và tải sau (`release` trong `static/index.html`).
- Nút chính của video và GIF (`FILE_KINDS` trong `static/index.html`): iPhone là "Copy" file thật (kèm nút phụ "Chia sẻ", "Copy link"), điện thoại khác là "Chia sẻ" file gốc,
  máy tính là "Copy link". `navigator.clipboard` không ghi được GIF, video; iPhone copy qua khung ảnh ẩn (`loadFrame`, `copyFile`; cần `frame-src blob:` trong `page_csp`).
  Đừng gửi kèm chữ hay tiêu đề khi chia sẻ video để ép mục Sao chép hiện ra: app chat chỉ dán ra phần chữ.
  Link là `/m/<id>` (`meme_page` trong `app/main.py`): trang chủ kèm thẻ xem trước của meme, ảnh thẻ ở `/m/<id>.jpg`. CDN giữ chung nên hai đường này
  không được đọc cookie, chỉ hiện ảnh công khai. Đổi tên miền thì sửa `SITE` và các thẻ `og:`/`canonical` trong `static/index.html`.
- Mở từ icon màn hình chính thì có service worker `static/sw.js` giữ `/` và `/first.json` trên máy: bản deploy mới hiện từ lần mở thứ hai.
  Không cho nó lưu `/api/*`. Muốn bỏ thì phải deploy một `sw.js` tự gỡ đăng ký, xoá file thôi thì máy người dùng vẫn chạy bản cũ.
- Mở từ icon mà đang chạy bản cũ thì hiện nút "Cập nhật" (`checkVersion`): so `data-version` của trang với `/version` (mã băm của `static/index.html`, `render_index` trong `app/main.py`)
  lúc mở và mỗi lần quay lại app. Chỉ sửa `index.html` mới tính là bản mới; `__VERSION__` phải nằm ngoài thẻ `<script>` vì CSP băm nội dung script.
  Đổi số `CACHE` trong `static/sw.js` thì mọi app đã lưu tự tải lại một lần sang bản mới, không cần bấm: chỉ dùng khi bản cũ không tự cập nhật được.
- Trên điện thoại, hộp thoại là thẻ nổi bo đủ bốn góc. Ở đầu trang chi tiết kéo xuống thì thoát về lưới (khối `touchstart` ngay sau `closeDialog`); đang sửa nhãn thì tắt để khỏi mất chữ vừa gõ.
- Trên điện thoại (tới 700px) ô tìm nằm dưới thanh trên đầu, trên PC nổi ở đáy. Hộp thoại `narrow` nằm giữa phần màn hình còn trống, bàn phím mở thì thu gọn (`fitKeyboard`, class `typing`).
- Kho thật nằm trên cloud. Thay đổi schema phải chạy được cho cả SQLite lẫn Postgres (`db.init`).
- Vercel giới hạn request 4,5MB: web nén ảnh tĩnh quá 4MB; GIF quá 4MB thì đưa vào `inbox/` để nhập từ máy local.
- Thẻ trên lưới chỉ có ảnh, không có chữ (tên và từ khóa xem trong chi tiết): điện thoại 2 cột, PC tới `COL_MAX` cột (`wantedColumns`). Nút copy nhanh: PC hiện khi di chuột, điện thoại luôn hiện ở mọi thẻ; bấm vào phải giống hệt nút chính trong chi tiết (`sendImage`).
  API vẫn phải trả `keywords_vi`, `user_tags` cho thẻ vì app đã lưu trên điện thoại có thể còn chạy bản cũ cần tới hai trường này.
- Lưới hiện ảnh thu nhỏ WebP (`thumb/<tên>.webp` cạnh ảnh gốc, `storage.make_thumb`; GIF thành WebP động), tự tạo khi đăng/nhập ảnh, thiếu thì web dùng ảnh gốc.
  Xem chi tiết, copy, chia sẻ, tải về phải luôn dùng ảnh gốc (`url`). Bù ảnh thiếu: `tools.memes thumbs`.
  GIF trên lưới là ảnh tĩnh `thumb/<tên>.still.webp` kèm nhãn "GIF", bấm vào mới chạy (`gridSrc`): nhiều GIF cùng chạy làm nóng máy.
  Đổi cỡ/chất lượng thì phải đổi tên thư mục vì trình duyệt giữ ảnh 1 năm.
- Admin bấm "Sửa nhãn" rồi lưu (`PUT /api/memes/{id}/labels`) thì trạng thái không đổi: ảnh `review` vẫn nằm trong `todo` để Claude bổ sung (`db.hand_labeled`). Nhãn và tag sửa tay **bị ghi đè**
  nếu `save` lại, nên chỉ phân tích lại ảnh `done` khi người dùng yêu cầu.
- Bấm "Yêu cầu phân tích lại" trên web đưa ảnh về `review`, lần chạy local sau `todo` sẽ liệt kê nó để phân tích lại từ đầu (không ghi "nhập tay").
