"""Bỏ thông tin ẩn trong ảnh (vị trí GPS, máy chụp, ghi chú...) và dữ liệu lạ giấu kèm (mã độc nối đuôi, khối riêng) mà không nén lại,
nên ảnh không giảm chất lượng. Chỉ giữ những phần cần để hiện ảnh (KEEP), không liệt kê phần phải bỏ: loại lạ tự động bị bỏ.
Ảnh gốc nằm ở URL công khai, để nguyên thì ai tải về cũng đọc được nơi chụp."""

import re
import struct

_MARKER = re.compile(rb"\xff+([^\x00\xd0-\xd7\xff])")  # mốc thật trong dữ liệu ảnh, bỏ qua FF00 và RST
_JPEG_KEEP = {*range(0xC0, 0xD0), 0xDA, 0xDB, 0xDC, 0xDD}
_PNG_KEEP = {b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"cHRM", b"gAMA", b"iCCP", b"sBIT", b"sRGB", b"cICP", b"pHYs", b"bKGD",
             b"acTL", b"fcTL", b"fdAT"}
_WEBP_KEEP = {b"VP8 ", b"VP8L", b"VP8X", b"ALPH", b"ANIM", b"ANMF", b"ICCP"}


class ImageError(ValueError):
    """Lời báo hiện thẳng cho người dùng."""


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
        # Ngoài dữ liệu ảnh chỉ giữ JFIF (bỏ ảnh nhỏ bên trong), hệ màu Adobe và hồ sơ màu ICC
        if marker == 0xE0 and body.startswith(b"JFIF\0"):
            body = body[:12] + b"\0\0"
        elif marker == 0xEE and body.startswith(b"Adobe"):
            body = body[:12]
        elif marker not in _JPEG_KEEP and not (marker == 0xE2 and body.startswith(b"ICC_PROFILE\0")):
            body = None
        if body is not None:
            if marker != 0xE0 and exif:
                out.append(exif)
                exif = b""
            out.append(b"\xff" + m[1] + struct.pack(">H", len(body) + 2) + body)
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
        if kind in _PNG_KEEP:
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
        if kind in _WEBP_KEEP:
            out.append(chunk)
        at = end
    body = b"WEBP" + b"".join(out)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def _gif(data: bytes) -> bytes:
    """Giữ khung hình, độ trễ và số lần lặp; bỏ chú thích, khối ứng dụng lạ và mọi thứ sau ảnh."""
    def table(flags: int) -> int:
        return 3 * 2 ** ((flags & 7) + 1) if flags & 0x80 else 0

    def blocks(at: int) -> int:  # vị trí sau chuỗi khối con
        while size := data[at]:
            at += size + 1
        return at + 1

    at = 13 + table(data[10])
    out = [data[:at]]
    while at < len(data) and data[at] != 0x3B:
        start = at
        if data[at] == 0x2C:
            at = blocks(at + 11 + table(data[at + 9]))
        elif data[at] == 0x21:
            at = blocks(at + 2)
            loop = data[start + 1] == 0xFF and data[start + 3:start + 14] in (b"NETSCAPE2.0", b"ANIMEXTS1.0")
            if loop and data[start + 14:start + 16] == b"\x03\x01":
                out.append(data[start:start + 18] + b"\0")
            if data[start + 1] != 0xF9 or data[start + 2] != 4:
                continue
        else:  # byte rác giữa các khối, trình duyệt cũng bỏ qua
            at += 1
            continue
        if at > len(data):
            raise ValueError("GIF hỏng")
        out.append(data[start:at])
    return b"".join(out) + b"\x3b"


def clean(data: bytes, kind: str, orientation: int = 1) -> bytes:
    """kind: đuôi file theo nội dung thật. Ném ValueError nếu file hỏng."""
    try:
        if kind == ".jpg":
            return _jpeg(data, orientation)
        return _png(data) if kind == ".png" else _webp(data) if kind == ".webp" else _gif(data)
    except (struct.error, IndexError) as e:
        raise ValueError("File ảnh bị hỏng") from e
