"""Perceptual hash để phát hiện ảnh trùng dù đã bị nén lại, đổi kích thước, đổi định dạng,
thêm/bớt viền. Dùng 2 hash 64-bit: pHash (DCT) và dHash (gradient)."""

import numpy as np
from PIL import Image, ImageChops, ImageOps


def _dct_matrix(n: int) -> np.ndarray:
    k = np.arange(n)
    m = np.cos(np.pi * (2 * k[None, :] + 1) * k[:, None] / (2 * n)) * np.sqrt(2 / n)
    m[0] /= np.sqrt(2)
    return m


_DCT32 = _dct_matrix(32)


def _trim_border(im: Image.Image) -> Image.Image:
    """Cắt viền một màu (viền trắng/đen khi chụp màn hình, repost)."""
    bg = Image.new(im.mode, im.size, im.getpixel((0, 0)))
    diff = ImageChops.difference(im, bg).convert("L").point(lambda p: 255 if p > 24 else 0)
    box = diff.getbbox()
    if box:
        w, h = box[2] - box[0], box[3] - box[1]
        if w > im.width * 0.3 and h > im.height * 0.3 and (w < im.width * 0.98 or h < im.height * 0.98):
            return im.crop(box)
    return im


def _load(path_or_img) -> Image.Image:
    im = path_or_img if isinstance(path_or_img, Image.Image) else Image.open(path_or_img)
    try:
        im.seek(0)  # GIF/WebP động: lấy frame đầu
    except (AttributeError, EOFError):
        pass
    im = ImageOps.exif_transpose(im) if not isinstance(path_or_img, Image.Image) else im
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        im = Image.alpha_composite(bg, im)
    im = im.convert("RGB")
    for _ in range(3):  # cắt nhiều lớp viền (vd viền đen bao ngoài nền trắng)
        trimmed = _trim_border(im)
        if trimmed.size == im.size:
            break
        im = trimmed
    return im


def phash(im: Image.Image) -> int:
    g = np.asarray(im.convert("L").resize((32, 32), Image.Resampling.LANCZOS), dtype=np.float64)
    d = (_DCT32 @ g @ _DCT32.T)[:8, :8].flatten()[1:]  # bỏ thành phần DC
    bits = d > np.median(d)
    return int("".join("1" if b else "0" for b in bits), 2)


def dhash(im: Image.Image) -> int:
    g = np.asarray(im.convert("L").resize((9, 8), Image.Resampling.LANCZOS), dtype=np.int16)
    bits = (g[:, 1:] > g[:, :-1]).flatten()
    return int("".join("1" if b else "0" for b in bits), 2)


# Ngưỡng (đã đo: nén/resize/đổi định dạng/watermark 0-4, cắt 8% viền 7-14,
# cùng template khác chữ >= 15, ảnh khác nhau >= 28)
DUP_MAX = 6        # <= 6: chắc chắn trùng (biến thể thật đo được 0-6; d=8 từng là 2 meme ghép khác đồ)
SIMILAR_MAX = 14   # 7-14: nghi trùng, cần người xác nhận


def level(d: int) -> str:
    return "trùng" if d <= DUP_MAX else "nghi trùng"


def compute(path_or_img) -> tuple[str, str]:
    im = _load(path_or_img)
    return f"{phash(im):016x}", f"{dhash(im):016x}"


def compute_with_mirror(path_or_img) -> list[tuple[str, str]]:
    """Hash của ảnh và bản lật ngang - để bắt cả ảnh repost bị lật."""
    im = _load(path_or_img)
    m = ImageOps.mirror(im)
    return [(f"{phash(im):016x}", f"{dhash(im):016x}"), (f"{phash(m):016x}", f"{dhash(m):016x}")]


def distance(a: tuple[str, str], b: tuple[str, str]) -> int:
    """Khoảng cách tổng hợp (0 = giống hệt). Lấy giá trị lớn hơn của 2 hash để tránh báo trùng nhầm."""
    dp = bin(int(a[0], 16) ^ int(b[0], 16)).count("1")
    dd = bin(int(a[1], 16) ^ int(b[1], 16)).count("1")
    return max(dp, dd)


def find_similar(candidates: list[tuple[str, str]], rows, limit: int = 3) -> list[tuple[int, int]]:
    """rows: [(id, phash, dhash)]. Trả về [(id, distance)] có distance <= SIMILAR_MAX, gần nhất trước."""
    out = []
    for mid, ph, dh in rows:
        if not ph:
            continue
        d = min(distance(c, (ph, dh)) for c in candidates)
        if d <= SIMILAR_MAX:
            out.append((mid, d))
    return sorted(out, key=lambda x: x[1])[:limit]
