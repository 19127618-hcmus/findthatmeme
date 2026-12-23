"""Xử lý video bằng ffmpeg trên máy này (web không có ffmpeg): đổi về MP4 H.264 + AAC, lấy ảnh bìa, ghép khung hình cho Claude xem."""

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from app import config, mp4

VIDEO_IN = {".mp4", ".m4v", ".mov", ".webm", ".mkv", ".avi", ".3gp"}
MAX_SIDE = 1280
MAX_RATE = 2_500_000        # bit/giây; nặng hơn thì nén lại, vì băng thông Supabase có hạn
WHISPER = config.DATA_DIR / "models" / "ggml-large-v3-turbo-q5_0.bin"  # model nhận dạng giọng nói, chạy ngay trên máy
SHEET = 3                   # tờ khung hình 3x3


def _run(*args) -> bytes:
    if not shutil.which(args[0]):
        raise mp4.VideoError(f"Máy này chưa có {args[0]} (brew install ffmpeg whisper-cpp)")
    p = subprocess.run([str(a) for a in args], capture_output=True, stdin=subprocess.DEVNULL)
    if p.returncode:
        raise mp4.VideoError((p.stderr.decode(errors="replace").strip().splitlines() or [mp4.BROKEN])[-1])
    return p.stdout


def _ffmpeg(*args) -> bytes:
    return _run("ffmpeg", "-v", "error", "-nostdin", "-y", *args)


def _url(path: Path) -> str:
    return f"file:{Path(path).resolve()}"  # tên file có dấu ":" hay "-" ở đầu không bị hiểu thành tuỳ chọn


def probe(path: Path) -> dict:
    d = json.loads(_run("ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", _url(path)))
    pick = lambda kind: next((s for s in d["streams"] if s["codec_type"] == kind and not s["disposition"].get("attached_pic")), None)
    video = pick("video")
    if not video:
        raise mp4.VideoError("File không có hình")
    return {"video": video, "audio": pick("audio"), "duration": float(d["format"].get("duration") or 0),
            "rate": int(d["format"].get("bit_rate") or 0)}


def to_mp4(src: Path, dst: Path) -> None:
    """Video đã đúng loại và đủ nhẹ thì chỉ chép sang vỏ mới, không nén lại."""
    info = probe(src)
    if info["duration"] > mp4.MAX_SECONDS:
        raise mp4.VideoError(f"Video dài quá {mp4.MAX_SECONDS // 60} phút, cắt ngắn rồi thả lại vào inbox/")
    v, a = info["video"], info["audio"]
    fine = (v["codec_name"] == "h264" and v.get("pix_fmt") in ("yuv420p", "yuvj420p")
            and max(v["width"], v["height"]) <= MAX_SIDE and info["rate"] <= MAX_RATE)
    video = ["-c:v", "copy"] if fine else [
        "-c:v", "libx264", "-preset", "slow", "-crf", "24", "-maxrate", "2M", "-bufsize", "4M", "-pix_fmt", "yuv420p", "-vf",
        f"scale='min(iw,{MAX_SIDE})':'min(ih,{MAX_SIDE})':force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1"]
    audio = ["-c:a", "copy"] if a and a["codec_name"] == "aac" else ["-c:a", "aac", "-b:a", "128k", "-ac", "2"]
    _ffmpeg("-i", _url(src), "-map", f"0:{v['index']}", *(["-map", f"0:{a['index']}", *audio] if a else []), *video,
            "-map_metadata", "-1", "-map_chapters", "-1", "-fflags", "+bitexact", "-movflags", "+faststart", "-f", "mp4", _url(dst))


def poster(path: Path) -> bytes:
    """Khung hình chính giữa, cùng chỗ với ảnh bìa trình duyệt chụp (makePoster trong static/index.html) để so trùng được với nhau."""
    out = _ffmpeg("-ss", f"{probe(path)['duration'] / 2:.3f}", "-i", _url(path), "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "-")
    if not out:
        raise mp4.VideoError("Không lấy được ảnh bìa")
    return out


def sheet(path: Path, dst: Path) -> None:
    """Ghép 9 khung hình cách đều, đọc từ trái sang phải, trên xuống dưới."""
    n = SHEET * SHEET
    seconds = max(probe(path)["duration"], 0.1)
    _ffmpeg("-i", _url(path), "-vf", f"fps={n / seconds:.5f}:round=up,scale=400:400:force_original_aspect_ratio=decrease,"
            f"pad=400:400:-1:-1:gray,tile={SHEET}x{SHEET}:padding=6", "-frames:v", "1", "-q:v", "3", "-update", "1", _url(dst))


# Câu Whisper hay bịa ra khi chỉ có nhạc hay tiếng động, học từ phụ đề YouTube
MADE_UP = re.compile(r"subscribe|suscr[ií]b|bỏ lỡ những video|đăng ký kênh|(thanks|thank you) for watching|cảm ơn các bạn đã (xem|theo dõi)", re.I)


def transcript(path: Path) -> str:
    """Lời thoại máy nghe được, mỗi câu một dòng kèm mốc giây, dòng đầu là ngôn ngữ máy đoán. Rỗng nếu không nghe thấy lời. Có thể sai, nhất là khi nhạc to."""
    with tempfile.TemporaryDirectory() as tmp:
        wav, out = Path(tmp) / "a.wav", Path(tmp) / "a"
        _ffmpeg("-i", _url(path), "-vn", "-ac", "1", "-ar", "16000", _url(wav))
        # auto: ép "vi" thì gặp nhạc hay tiếng Anh là bịa câu tiếng Việt (đã thử trên 20 video).
        # -mc 0: không lấy câu trước làm gợi ý, đỡ bị lặp mãi một câu khi gặp nhạc
        _run("whisper-cli", "-m", WHISPER, "-l", "auto", "-mc", "0", "-np", "-oj", "-of", out, "-f", wav)
        heard = json.loads(out.with_suffix(".json").read_text("utf-8", errors="replace"))
    lines = [f"[{s['offsets']['from'] / 1000:.0f}s] {s['text'].strip()}" for s in heard["transcription"]
             if s["text"].strip() and not MADE_UP.search(s["text"])]
    return "\n".join([f"(ngôn ngữ đoán: {heard['result']['language']})", *lines]) if lines else ""
