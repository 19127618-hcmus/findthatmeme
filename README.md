# FindThatMeme

Web lưu trữ và tìm kiếm meme: gõ "meo buon" vẫn ra "mèo buồn", tự phát hiện ảnh trùng khi tải lên.

```
Người dùng ──> Web trên Vercel ──> Supabase (Postgres + Storage ảnh)
                                        ▲
Máy của bạn: Claude Code ───────────────┘  thỉnh thoảng phân tích ảnh chưa có dữ liệu
```

Tìm kiếm là hybrid: khớp chữ, bảng nhóm nghĩa (`app/meanings.py`) và vector từ một model nhỏ chạy ngay trên Vercel
(`app/vectors.py`), không cần API key. Gõ "lo lắng" ra cả ảnh hoang mang, sợ hãi; gõ cả câu dài cũng được.
Kết quả được chấm điểm, ảnh hợp nhất lên đầu (`app/ranking.py`).

Web không tự phân tích ảnh. Ảnh mới nằm ở trạng thái "Chưa phân tích" cho đến khi bạn chạy phân tích ở máy local.

## Đưa lên Vercel (làm một lần)
1. **Supabase**: tạo project tại https://supabase.com/dashboard, vùng **Singapore** (gần web nhất, xem `vercel.json`). Lấy 3 giá trị:
   - `SUPABASE_DB_URL`: nút *Connect* → **Transaction pooler** (cổng 6543), thay mật khẩu database vào.
     Mật khẩu có ký tự đặc biệt thì phải mã hoá kiểu URL (`@` → `%40`, `#` → `%23`), nên tạo mật khẩu chỉ gồm chữ và số.
   - `SUPABASE_URL`: dạng `https://<project-ref>.supabase.co`.
   - `SUPABASE_SECRET_KEY`: *Settings → API Keys → Secret key* (`sb_secret_...`). Key này có toàn quyền, không để lộ.
2. Trên máy local, điền 3 giá trị đó vào `.env` (mẫu: `.env.example`).
3. Đẩy kho hiện có lên (tự tạo bảng, bucket, chép ảnh và tài khoản admin; bị ngắt thì chạy lại):
   `.venv/bin/python -m tools.push_cloud`
4. **Vercel**: *Add New → Project*, import repo này, đặt *Project Name* là `findthatmeme`, thêm 3 biến trên vào
   Environment Variables (và `ALLOW_REGISTER=0` nếu không muốn người lạ tạo tài khoản), rồi *Deploy*.

Gói miễn phí của Supabase có thể tạm dừng project ít hoạt động trong 7 ngày; mở dashboard Supabase để bật lại.

Từ đó mỗi lần push lên `main` là Vercel tự deploy.

## Phân tích ảnh ở máy local
Mở Claude Code trong thư mục này và nói "phân tích meme". Quy trình nằm trong `CLAUDE.md`; chỉ ảnh chưa có dữ liệu được xử lý.
Ảnh, video muốn thêm hàng loạt thì thả vào `inbox/` trước. Video cần ffmpeg (`brew install ffmpeg`); web chỉ nhận trực tiếp MP4 H.264 tối đa 4MB.
Kho Supabase tạo từ trước khi có video: chạy `.venv/bin/python -m tools.memes bucket` một lần.

## Ảnh trùng
Mỗi ảnh có SHA-256 và hai perceptual hash, nên ảnh bị nén lại, đổi cỡ, thêm viền, lật ngang vẫn bị nhận ra khi tải lên.
Cặp nghi trùng được ghi vào sổ; admin xem ở tab "🔁 Nghi trùng" để giữ một ảnh hoặc đánh dấu là khác nhau.

## Extension Chrome cho Facebook và Messenger (`extension/`)
Gõ bình luận hoặc tin nhắn thì một dải meme hợp nội dung hiện ngay trên ô gõ; bấm một cái là đính vào, bạn tự bấm gửi.
Chữ bạn gõ được dò ngay trên máy, không gửi đi đâu.

Cài đặt:
0. Người khác: bấm **Tải extension** trên web (chỉ hiện trên máy tính) rồi giải nén; ở máy này thì dùng luôn thư mục `extension`.
1. Mở `chrome://extensions`, bật **Developer mode** (góc trên bên phải).
2. Bấm **Load unpacked**, chọn thư mục đó.
3. Tải lại các tab Facebook, Messenger đang mở.

Muốn tắt tạm: bấm icon extension rồi bỏ tích. Sửa code extension thì bấm nút tải lại ở `chrome://extensions`, rồi tải lại tab Facebook.
Extension lấy danh sách từ khóa từ `/suggest.json` trên web (tự cập nhật khoảng 30 phút một lần khi đang dùng), nên web phải được deploy bản có đường này.

## Chạy web ở máy local
`./run.sh` → http://127.0.0.1:8000. Không có `SUPABASE_DB_URL` trong `.env` thì dùng `data/` (SQLite) như cũ.
