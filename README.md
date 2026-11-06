# Kho Meme

Web lưu trữ meme, tự động phân tích và gắn từ khóa khi tải ảnh lên.

## Chạy
```sh
export ANTHROPIC_API_KEY=sk-ant-...
./run.sh            # mở http://localhost:8000
```

## Cách hoạt động
1. Tải ảnh lên (nút, kéo thả, hoặc Ctrl+V) → lưu vào `data/uploads/`, chống trùng bằng SHA-256.
2. Chạy nền: Claude Vision (`app/tagger.py`) đọc ảnh và trả về JSON gồm: tiêu đề, mô tả, chữ trên ảnh (OCR),
   template meme, phân loại, nhân vật, cảm xúc, từ khóa tiếng Việt + tiếng Anh, và tình huống dùng.
3. Lưu vào SQLite (`data/memes.db`) và đánh chỉ mục full-text FTS5 không dấu: gõ "meo buon" vẫn tìm ra "mèo buồn".
4. Tìm kiếm khớp tiền tố trên mọi trường, xếp hạng bm25 (template/từ khóa/OCR nặng ký hơn mô tả).

Có thể thêm tag thủ công, phân tích lại, hoặc xoá meme trong màn hình chi tiết.
Danh mục và prompt sửa trong `app/tagger.py` (`CATEGORIES`, `SYSTEM_PROMPT`).
