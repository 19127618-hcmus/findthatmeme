"""Bỏ thông tin ẩn trong ảnh (vị trí GPS, máy chụp, ghi chú...) mà không nén lại, nên ảnh không giảm chất lượng.
Ảnh gốc nằm ở URL công khai, để nguyên thì ai tải về cũng đọc được nơi chụp."""

import re
import struct

_MARKER = re.compile(rb"\xff+([^\x00\xd0-\xd7\xff])")  # mốc thật trong dữ liệu ảnh, bỏ qua FF00 và RST
_PNG_DROP = {b"eXIf", b"tEXt", b"zTXt", b"iTXt", b"tIME"}


def _orientation(value: int) -> bytes:
    """Đoạn EXIF chỉ có hướng xoay, thiếu nó thì ảnh chụp dọc bị nằm ngang."""
    body = b"Exif\0\0MM\0*" + struct.pack(">IHHHIHHI", 8, 1, 0x0112, 3, 1, value, 0, 0)
    return b"\xff\xe1" + struct.pack(">H", len(body) + 2) + body


def _jpeg(data: bytes, orientation: int) -> bytes:
    out, at = [b"\xff\xd8"], 2
    exif = _orientation(orientation) if orientation in range(2, 9) else b""
    while m := _MARKER.search(data, at):
        marker = m[1][0]
        if marker == 0xD9:
            break  # bỏ cả phần sau ảnh: ảnh phụ của điện thoại có EXIF riêng
        size = struct.unpack_from(">H", data, m.end())[0]
        end = m.end() + size
        if size < 2 or end > len(data):
            raise ValueError("JPEG hỏng")
        body = data[m.end() + 2:end]
        # Giữ APP0 (JFIF), APP14 (hệ màu Adobe) và hồ sơ màu ICC; các APP khác và chú thích đều bỏ
        extra = 0xE1 <= marker <= 0xEF and marker != 0xEE and not body.startswith(b"ICC_PROFILE\0")
        if not extra and marker != 0xFE:
            if marker != 0xE0 and exif:
                out.append(exif)
                exif = b""
            out.append(b"\xff" + m[1] + data[m.end():end])
        at = end
        if marker == 0xDA:  # sau SOS là dữ liệu ảnh, kéo tới mốc kế tiếp
            nxt = _MARKER.search(data, end)
            at = nxt.start() if nxt else len(data)
            out.append(data[end:at])
    return b"".join(out) + b"\xff\xd9"


def _png(data: bytes) -> bytes:
    out, at = [data[:8]], 8
    while at + 12 <= len(data):
        size, kind = struct.unpack_from(">I4s", data, at)
        end = at + 12 + size
        if end > len(data):
            raise ValueError("PNG hỏng")
        if kind not in _PNG_DROP:
            out.append(data[at:end])
        at = end
        if kind == b"IEND":
            break
    return b"".join(out)


def _webp(data: bytes) -> bytes:
    out, at, stop = [], 12, min(len(data), 8 + struct.unpack_from("<I", data, 4)[0])
    while at + 8 <= stop:
        kind, size = struct.unpack_from("<4sI", data, at)
        end = at + 8 + size + size % 2
        chunk = data[at:end]
        if kind == b"VP8X":  # tắt cờ báo có EXIF (0x08) và XMP (0x04)
            chunk = chunk[:8] + bytes([chunk[8] & ~0x0C]) + chunk[9:]
        if kind not in (b"EXIF", b"XMP "):
            out.append(chunk)
        at = end
    body = b"WEBP" + b"".join(out)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def clean(data: bytes, kind: str, orientation: int = 1) -> bytes:
    """kind: đuôi file theo nội dung thật. Ném ValueError nếu file hỏng."""
    try:
        if kind == ".jpg":
            return _jpeg(data, orientation)
        return _png(data) if kind == ".png" else _webp(data) if kind == ".webp" else data
    except (struct.error, IndexError) as e:
        raise ValueError("File ảnh bị hỏng") from e
