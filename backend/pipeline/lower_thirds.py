import re
import subprocess
from pathlib import Path
from typing import List, Optional
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from backend.config import FFMPEG_PATH, FINAL_EXPORT_DIR

# Regex patterns for English & Hinglish arrival / travel / location cues
_LOC_PATTERNS = [
    (re.compile(r"\b(?:we\s+(?:have\s+)?(?:reached|arrived\s+(?:at|in))|reached|arrived\s+(?:at|in)|welcome\s+to|entering|entered)\s+([A-Za-z0-9][A-Za-z0-9\s,'&-]{2,40})", re.I), "ARRIVED AT"),
    (re.compile(r"\b(?:on\s+the\s+way\s+to|heading\s+(?:to|towards)|going\s+(?:to|towards)|driving\s+to|leaving\s+for)\s+([A-Za-z0-9][A-Za-z0-9\s,'&-]{2,40})", re.I), "ON THE WAY TO"),
    (re.compile(r"\b(?:this\s+is|we\s+are\s+(?:at|in)|staying\s+at|night\s+(?:to|at))\s+([A-Z][A-Za-z0-9\s,'&-]{2,40})"), "LOCATION"),
    (re.compile(r"\b(?:pohoch\s+gaye|pahunch\s+gaye|aa\s+gaye)\s+(?:hain\s+)?([A-Za-z0-9][A-Za-z0-9\s,'&-]{2,40})", re.I), "ARRIVED AT"),
    (re.compile(r"\b(?:ja\s+rahe\s+hain|nikle\s+hain|chalte\s+hain)\s+([A-Za-z0-9][A-Za-z0-9\s,'&-]{2,40})", re.I), "ON THE WAY TO"),
]

_STOP_WORDS = {"the", "a", "an", "and", "or", "but", "which", "where", "that", "this", "here", "there", "now", "very", "so", "for", "with"}


def _clean_place_phrase(raw: str) -> str:
    # Stop at punctuation or trailing filler clauses
    s = re.split(r"[.,!?;]|(?:\s+(?:and|which|where|with|because|so|but|is|are|was|were)\b)", raw.strip(), maxsplit=1, flags=re.I)[0]
    words = [w for w in s.strip().split() if w]
    while words and words[-1].lower().strip(",.") in _STOP_WORDS:
        words.pop()
    return " ".join(words[:5]).strip(" ,.-")


def detect_location_lower_thirds(
    aligned_words: Optional[List[dict]] = None,
    srt_path: Optional[str] = None,
    min_gap_sec: float = 15.0,
    default_duration: float = 4.5,
) -> List[dict]:
    """
    Scans timeline-aligned speech (words list or SRT file) for spoken arrival,
    location, or 'on the way to' cues from Anirban/Aditi and returns editable
    lower-third items with sequence timestamps.
    """
    sentences: List[dict] = []

    if aligned_words:
        cur_words = []
        cur_start = None
        for w in aligned_words:
            txt = str(w.get("word") or w.get("text") or "").strip()
            if not txt:
                continue
            ws = float(w.get("start", 0.0) or 0.0)
            we = float(w.get("end", ws) or ws)
            if cur_start is None:
                cur_start = ws
            cur_words.append(txt)
            if txt.endswith((".", "!", "?")) or len(cur_words) >= 14 or (we - cur_start) >= 6.0:
                sentences.append({
                    "start": round(cur_start, 2),
                    "end": round(we, 2),
                    "text": " ".join(cur_words),
                })
                cur_words = []
                cur_start = None
        if cur_words and cur_start is not None:
            sentences.append({
                "start": round(cur_start, 2),
                "end": round(cur_start + 3.0, 2),
                "text": " ".join(cur_words),
            })
    elif srt_path and Path(srt_path).exists():
        raw = Path(srt_path).read_text(encoding="utf-8", errors="replace")
        blocks = [b.strip() for b in re.split(r"\r?\n\r?\n", raw) if b.strip()]
        def _srt_to_sec(ts: str) -> float:
            m = re.match(r"(\d+):(\d+):(\d+)[,.](\d+)", ts.strip())
            if not m:
                return 0.0
            h, mn, sc, ms = map(int, m.groups())
            return h * 3600 + mn * 60 + sc + ms / 1000.0

        parsed = []
        for b in blocks:
            lines = b.splitlines()
            if len(lines) >= 3 and "-->" in lines[1]:
                s_str, e_str = lines[1].split("-->", 1)
                parsed.append({
                    "start": _srt_to_sec(s_str),
                    "end": _srt_to_sec(e_str),
                    "text": " ".join(lines[2:]).strip(),
                })
        # Merge 2-block sliding pairs so phrases spanning SRT lines are caught cleanly
        for i, p in enumerate(parsed):
            nxt = parsed[i + 1]["text"] if i + 1 < len(parsed) else ""
            sentences.append({
                "start": round(p["start"], 2),
                "end": round(p["end"], 2),
                "text": f"{p['text']} {nxt}".strip(),
            })

    items: List[dict] = []
    last_t = -999.0
    for sent in sentences:
        t_sec = float(sent["start"])
        if t_sec - last_t < min_gap_sec:
            continue
        txt = sent["text"]
        for pat, default_sub in _LOC_PATTERNS:
            m = pat.search(txt)
            if not m:
                continue
            place = _clean_place_phrase(m.group(1))
            if len(place) < 3:
                continue
            items.append({
                "id": f"lt_{len(items) + 1}",
                "start_sec": round(t_sec, 2),
                "duration": float(default_duration),
                "title": place.upper(),
                "subtitle": default_sub,
                "spoken_context": txt[:140],
                "enabled": True,
            })
            last_t = t_sec
            break

    return items


def _load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    candidates = [
        r"C:\Windows\Fonts\segoeuib.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf",
    ]
    for fp in candidates:
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _build_lower_third_card(title: str, subtitle: str, width: int = 1920, height: int = 1080) -> Image.Image:
    """Renders the static RGBA lower-third card positioned in bottom-left safe zone."""
    card = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(card)

    font_sub = _load_font(22, bold=True)
    font_title = _load_font(40, bold=True)

    sub_txt = (subtitle or "LOCATION").strip().upper()
    tit_txt = (title or "").strip().upper()

    sub_bbox = draw.textbbox((0, 0), sub_txt, font=font_sub)
    tit_bbox = draw.textbbox((0, 0), tit_txt, font=font_title)
    text_w = max(sub_bbox[2] - sub_bbox[0], tit_bbox[2] - tit_bbox[0], 220)

    pad_x = 28
    bar_w = 10
    box_w = min(width - 180, bar_w + pad_x * 2 + text_w + 16)
    box_h = 114
    x0 = 86
    y0 = height - 240  # Safe above bottom edge & clear of centered captions

    # Frosted dark pill background + amber/gold left accent bar
    draw.rounded_rectangle([x0, y0, x0 + box_w, y0 + box_h], radius=14, fill=(12, 18, 32, 224), outline=(245, 158, 11, 180), width=2)
    draw.rounded_rectangle([x0, y0, x0 + bar_w + 4, y0 + box_h], radius=6, fill=(245, 158, 11, 255))

    # Subtitle (amber/cyan) + Main Title (crisp white)
    tx = x0 + bar_w + pad_x
    draw.text((tx, y0 + 16), sub_txt, font=font_sub, fill=(251, 191, 36, 255))
    draw.text((tx, y0 + 46), tit_txt, font=font_title, fill=(248, 250, 252, 255))
    return card


def render_animated_lower_third_mov(
    title: str,
    subtitle: str,
    output_path: str,
    duration: float = 4.5,
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
) -> str:
    """
    Renders a smooth slide-in / hold / slide-out animated transparent .MOV (qtrle argb)
    for Premiere Pro Track V4 (and Stage 12 overlay).
    """
    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    card = _build_lower_third_card(title, subtitle, width=width, height=height)
    card_np = np.array(card, dtype=np.uint8)

    total_frames = max(15, int(round(duration * fps)))
    in_frames = max(1, int(round(0.42 * fps)))
    out_frames = max(1, int(round(0.42 * fps)))

    cmd = [
        FFMPEG_PATH, "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-pix_fmt", "rgba", "-s", f"{width}x{height}", "-r", str(fps),
        "-i", "-",
        "-c:v", "qtrle", "-pix_fmt", "argb",
        str(out_p),
    ]
    import tempfile
    err_log = tempfile.TemporaryFile()
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err_log)
    try:
        for f_idx in range(total_frames):
            if f_idx < in_frames:
                p = f_idx / float(in_frames)
                ease = 1.0 - (1.0 - p) ** 3
                shift_x = int(round((1.0 - ease) * -140))
                alpha_scale = ease
            elif f_idx >= total_frames - out_frames:
                p = (total_frames - 1 - f_idx) / float(out_frames)
                ease = max(0.0, min(1.0, p))
                shift_x = int(round((1.0 - ease) * -100))
                alpha_scale = ease
            else:
                shift_x = 0
                alpha_scale = 1.0

            if shift_x == 0 and alpha_scale >= 0.999:
                frame = card_np
            else:
                frame = np.zeros_like(card_np)
                if shift_x < 0:
                    frame[:, :width + shift_x] = card_np[:, -shift_x:]
                else:
                    frame[:, shift_x:] = card_np[:, :width - shift_x]
                if alpha_scale < 0.999:
                    frame[:, :, 3] = (frame[:, :, 3].astype(np.float32) * alpha_scale).astype(np.uint8)
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        ret = proc.wait()
        err_log.seek(0)
        err_txt = err_log.read().decode("utf-8", errors="replace")
        err_log.close()
        if ret != 0:
            raise RuntimeError(f"Lower-third FFmpeg error ({ret}): {err_txt[-300:]}")
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
        raise

    return str(out_p)
