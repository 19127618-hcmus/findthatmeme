"""Kiểm tra video MP4/MOV và xoá thông tin ẩn (GPS, máy quay, ngày giờ) mà không cần ffmpeg, vì Vercel không có.

Không dời byte nào: phần phải bỏ được đổi thành hộp "free" và ghi đè số 0, nên các bảng vị trí trong file vẫn đúng.
Chỉ nhận H.264 8-bit + AAC, loại mọi trình duyệt đều phát được; loại khác thì nhập qua inbox/ để ffmpeg chuyển mã (tools/video.py)."""

import struct

MAX_SECONDS = 120
CONTAINERS = {b"moov", b"trak", b"mdia", b"minf", b"stbl"}
KEEP = {  # hộp được giữ, theo hộp cha; ngoài ra đều xoá (udta, meta, uuid là nơi chứa GPS)
    b"": {b"ftyp", b"moov", b"mdat"},
    b"moov": {b"mvhd", b"trak"},
    b"trak": {b"tkhd", b"edts", b"mdia"},
    b"mdia": {b"mdhd", b"hdlr", b"minf"},
    b"minf": {b"vmhd", b"smhd", b"hdlr", b"dinf", b"stbl"},
    b"stbl": {b"stsd", b"stts", b"ctts", b"cslg", b"stss", b"sdtp", b"stsc", b"stsz", b"stco", b"co64", b"sgpd", b"sbgp"},
}


class VideoError(ValueError):
    """Lời báo hiện thẳng cho người dùng."""


BROKEN = "File video bị hỏng hoặc không đọc được"


def _boxes(buf, at: int, end: int):
    """(loại, đầu hộp, đầu nội dung, cuối hộp) của từng hộp trong đoạn [at, end)."""
    while at + 8 <= end:
        size, kind = struct.unpack_from(">I4s", buf, at)
        body = at + 8
        if size == 1:
            size, body = struct.unpack_from(">Q", buf, at + 8)[0], at + 16
        stop = end if size == 0 else at + size
        if stop < body or stop > end:
            raise VideoError(BROKEN)
        yield kind, at, body, stop
        at = stop


def _wipe(buf: bytearray, at: int, body: int, stop: int) -> None:
    buf[at + 4:at + 8] = b"free"
    buf[body:stop] = bytes(stop - body)


def _child(buf, box, *path):
    for name in path:
        box = next((b for b in _boxes(buf, box[2], box[3]) if b[0] == name), None)
        if not box:
            raise VideoError(BROKEN)
    return box


def _clean_boxes(buf: bytearray, parent: bytes, at: int, end: int) -> None:
    for kind, start, body, stop in list(_boxes(buf, at, end)):
        if kind not in KEEP[parent]:
            _wipe(buf, start, body, stop)
        elif kind in CONTAINERS:
            _clean_boxes(buf, kind, body, stop)
        elif kind in (b"mvhd", b"tkhd", b"mdhd"):  # ngày quay
            dates = 16 if buf[body] == 1 else 8
            buf[body + 4:body + 4 + dates] = bytes(dates)


def _samples(buf, stbl) -> list[tuple[int, int]]:
    """Các đoạn byte trong file mà một track thật sự dùng."""
    tables = {b[0]: b for b in _boxes(buf, stbl[2], stbl[3])}
    if not {b"stsc", b"stsz"} <= tables.keys():
        raise VideoError(BROKEN)

    def table(name: bytes, skip: int, fmt: str, count: int):
        size = struct.calcsize(">" + fmt)
        first = tables[name][2] + skip
        if first + count * size > tables[name][3]:
            raise VideoError(BROKEN)
        return list(struct.iter_unpack(">" + fmt, bytes(buf[first:first + count * size])))

    def count(name: bytes, at: int = 4) -> int:
        return struct.unpack_from(">I", buf, tables[name][2] + at)[0]

    name, fmt = (b"co64", "Q") if b"co64" in tables else (b"stco", "I")
    if name not in tables:
        raise VideoError(BROKEN)
    chunks = [o for o, in table(name, 8, fmt, count(name))]
    runs = table(b"stsc", 8, "III", count(b"stsc"))
    same, total = count(b"stsz"), count(b"stsz", 8)
    sizes = None if same else [s for s, in table(b"stsz", 12, "I", total)]
    out, done, run = [], 0, -1
    for i, offset in enumerate(chunks, 1):
        while run + 1 < len(runs) and runs[run + 1][0] <= i:
            run += 1
        if run < 0:
            raise VideoError(BROKEN)
        n = min(runs[run][1], total - done)
        length = same * n if same else sum(sizes[done:done + n])
        done += n
        if offset + length > len(buf):
            raise VideoError(BROKEN)
        out.append((offset, offset + length))
    if not total or done < total:
        raise VideoError(BROKEN)
    return out


def _clean(data: bytes) -> dict:
    buf = bytearray(data)
    top = list(_boxes(buf, 0, len(buf)))
    if not top or top[0][0] not in (b"ftyp", b"wide", b"mdat", b"moov", b"free", b"skip"):
        raise VideoError(BROKEN)
    if any(b[0] == b"moof" for b in top):
        raise VideoError("Video này lưu dạng phân mảnh, web chưa nhận được")
    moov = [b for b in top if b[0] == b"moov"]
    if len(moov) != 1:
        raise VideoError(BROKEN)
    moov = moov[0]

    size, used, kinds = None, [], []
    for trak in [b for b in _boxes(buf, moov[2], moov[3]) if b[0] == b"trak"]:
        hdlr = _child(buf, trak, b"mdia", b"hdlr")
        kind = bytes(buf[hdlr[2] + 8:hdlr[2] + 12])
        if kind not in (b"vide", b"soun"):  # track vị trí, mã thời gian của điện thoại, máy quay
            _wipe(buf, *trak[1:])
            continue
        stbl = _child(buf, trak, b"mdia", b"minf", b"stbl")
        dref = _child(buf, trak, b"mdia", b"minf", b"dinf", b"dref")
        if any(not buf[body + 3] & 1 for _, _, body, _ in _boxes(buf, dref[2] + 8, dref[3])):
            raise VideoError("Video này trỏ tới dữ liệu ở nơi khác, web không nhận")
        stsd = _child(buf, stbl, b"stsd")
        entries = [b for b in _boxes(buf, stsd[2] + 8, stsd[3])]
        codecs = {b[0] for b in entries}
        if kind == b"vide":
            conf = buf.find(b"avcC", stsd[2], stsd[3])
            if not codecs or not codecs <= {b"avc1", b"avc3"} or conf < 0 or buf[conf + 5] not in (66, 77, 88, 100):
                raise VideoError("Web chỉ nhận video H.264 (MP4 thường)")
            tkhd = _child(buf, trak, b"tkhd")
            w, h = (v >> 16 for v in struct.unpack_from(">II", buf, tkhd[3] - 8))
            turned = struct.unpack_from(">i", buf, tkhd[3] - 44)[0] == 0  # ma trận xoay 90 độ: quay dọc bằng điện thoại
            size = (h, w) if turned else (w, h)
        elif not codecs or not codecs <= {b"mp4a"}:
            raise VideoError("Web chỉ nhận video có tiếng dạng AAC (MP4 thường)")
        kinds.append(kind)
        used += _samples(buf, stbl)
    if kinds.count(b"vide") != 1 or not size or not all(size):
        raise VideoError(BROKEN)

    mvhd = _child(buf, moov, b"mvhd")
    scale, length = struct.unpack_from(">IQ", buf, mvhd[2] + 20) if buf[mvhd[2]] == 1 else struct.unpack_from(">II", buf, mvhd[2] + 12)
    seconds = length / scale if scale else 0
    if seconds <= 0:
        raise VideoError(BROKEN)
    if seconds > MAX_SECONDS:
        raise VideoError(f"Video dài quá {MAX_SECONDS // 60} phút")

    # Dữ liệu không thuộc hình hay tiếng (vd toạ độ ghi theo từng giây) cũng nằm trong mdat
    used.sort()
    media = [b for b in top if b[0] == b"mdat"]
    if len(media) > 16:  # video thật chỉ có 1-2; hàng nghìn hộp là file cố tình làm máy chủ chạy lâu
        raise VideoError(BROKEN)
    if any(not any(m[2] <= a and z <= m[3] for m in media) for a, z in used if z > a):
        raise VideoError(BROKEN)
    for _, _, body, stop in media:
        at = body
        for a, z in used:
            if z <= at or a >= stop:
                continue
            if a > at:
                buf[at:a] = bytes(a - at)
            at = z
        if at < stop:
            buf[at:stop] = bytes(stop - at)
    _clean_boxes(buf, b"", 0, len(buf))
    return {"data": bytes(buf), "width": size[0], "height": size[1], "duration": round(seconds, 2)}


def clean(data: bytes) -> dict:
    """{"data": video đã sạch, "width", "height", "duration" (giây)}. Ném VideoError nếu không dùng được."""
    try:
        return _clean(data)
    except (struct.error, IndexError, RecursionError) as e:
        raise VideoError(BROKEN) from e
