# FindThatMeme

Web lưu trữ và tìm kiếm meme: gõ "meo buon" vẫn ra "mèo buồn", tự phát hiện ảnh trùng khi tải lên.

```
Người dùng ──> Web trên Vercel ──> Turso (dữ liệu) + Vercel Blob (ảnh)
                                        ▲
Máy của bạn: Claude Code ───────────────┘  thỉnh thoảng phân tích ảnh chưa có dữ liệu
```

Web không gọi model AI nào. Ảnh mới nằm ở trạng thái "Chưa phân tích" cho đến khi bạn chạy phân tích ở máy local.

## Đưa lên Vercel (làm một lần)
1. **Turso**: tạo database tại https://app.turso.tech, vùng **Tokyo** (`aws-ap-northeast-1`), loại **libSQL**
   (không chọn engine "Turso Database" bản beta vì nó không có FTS5). Lấy Database URL và tạo token đọc-ghi.
2. **Vercel**: *Add New → Project*, import repo GitHub này, đặt *Project Name* là `findthatmeme`. Trước khi deploy, thêm Environment Variables:
   `TURSO_DATABASE_URL`, `TURSO_AUTH_TOKEN`, và `ALLOW_REGISTER=0` nếu không muốn người lạ tạo tài khoản.
3. **Blob**: trong project Vercel → *Storage* → tạo Blob store kiểu **Public**, nối vào project, tích
   *Add a read-write token env var to this connection*.
4. Trên máy local, điền `TURSO_DATABASE_URL`, `TURSO_AUTH_TOKEN`, `BLOB_READ_WRITE_TOKEN` vào `.env` (mẫu: `.env.example`).
5. Đẩy kho hiện có lên (gồm cả tài khoản admin; bị ngắt thì chạy lại): `.venv/bin/python -m tools.push_cloud`
6. Trên Vercel bấm *Redeploy* để web nhận Blob store.

Từ đó mỗi lần push lên `main` là Vercel tự deploy.

## Phân tích ảnh ở máy local
Mở Claude Code trong thư mục này và nói "phân tích meme". Quy trình nằm trong `CLAUDE.md`; chỉ ảnh chưa có dữ liệu được xử lý.
Ảnh muốn thêm hàng loạt thì thả vào `inbox/` trước.

## Ảnh trùng
Mỗi ảnh có SHA-256 và hai perceptual hash, nên ảnh bị nén lại, đổi cỡ, thêm viền, lật ngang vẫn bị nhận ra khi tải lên.
Cặp nghi trùng được ghi vào sổ; admin xem ở tab "🔁 Nghi trùng" để giữ một ảnh hoặc đánh dấu là khác nhau.

## Chạy web ở máy local
`./run.sh` → http://localhost:8000. Không có `TURSO_DATABASE_URL` trong `.env` thì dùng `data/` (SQLite) như cũ.
