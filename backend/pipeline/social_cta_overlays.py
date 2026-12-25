import math
import subprocess
import tempfile
from pathlib import Path
from typing import List
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from backend.config import BASE_DIR, FFMPEG_PATH

ASSETS_DIR = BASE_DIR / "backend" / "assets"
YT_QR_PATH = ASSETS_DIR / "qr_youtube.jpg"
IG_QR_PATH = ASSETS_DIR / "qr_instagram.jpg"

SOCIAL_CTA_STYLES = {
    1: {
        "id": 1,
        "name": "YouTube Crimson Glass",
        "mode": "yt",
        "accent": (239, 68, 68, 255),
        "bg": (14, 18, 30, 232),
        "pill_text": "YOUTUBE • @FullOnThrottle",
        "headline": "LIKE • SHARE • SUBSCRIBE",
        "subline": "Scan QR to join the ride!",
    },
    2: {
        "id": 2,
        "name": "Instagram Sunset Card",
        "mode": "ig",
        "accent": (236, 72, 153, 255),
        "bg": (22, 14, 30, 232),
        "pill_text": "INSTAGRAM • @full_on_throttle",
        "headline": "FOLLOW FOR DAILY REELS",
        "subline": "Scan QR for behind-the-scenes!",
    },
    3: {
        "id": 3,
        "name": "Dual Social Hub (YT + IG)",
        "mode": "dual",
        "accent": (56, 189, 248, 255),
        "bg": (12, 19, 34, 234),
        "pill_text": "FULL ON THROTTLE",
        "headline": "LIKE • SHARE • SUBSCRIBE • FOLLOW",
        "subline": "YT: @FullOnThrottle   |   IG: @full_on_throttle",
    },
    4: {
        "id": 4,
        "name": "Cyan Speedometer Scan",
        "mode": "yt",
        "accent": (6, 182, 212, 255),
        "bg": (8, 16, 26, 236),
        "pill_text": "SCAN TO SUBSCRIBE",
        "headline": "@FullOnThrottle",
        "subline": "Hit Like & Share if you love road trips!",
    },
    5: {
        "id": 5,
        "name": "Gold Finale Dual-QR End-Card",
        "mode": "outro_dual",
        "accent": (245, 158, 11, 255),
        "bg": (12, 16, 28, 240),
        "pill_text": "THANKS FOR WATCHING!",
        "headline": "LIKE • SHARE • SUBSCRIBE",
        "subline": "YT: @FullOnThrottle   •   IG: @full_on_throttle",
    },
}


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


def _load_qr(path: Path, size: int) -> Image.Image:
    if path.exists():
        im = Image.open(path).convert("RGBA").resize((size, size), Image.LANCZOS)
        # Round corners subtly
        mask = Image.new("L", (size, size), 0)
        d = ImageDraw.Draw(mask)
        d.rounded_rectangle([0, 0, size, size], radius=14, fill=255)
        im.putalpha(mask)
        return im
    ph = Image.new("RGBA", (size, size), (255, 255, 255, 255))
    return ph


def _build_cta_card(style_id: int, width: int = 1920, height: int = 1080) -> Image.Image:
    """
    Renders a modern, high-contrast scannable Social CTA + QR card onto a 1920x1080 RGBA canvas.
    Mid-roll styles (1-4) sit cleanly in bottom-right safe zone; Style 5 (outro) sits centered-lower.
    """
    st = SOCIAL_CTA_STYLES.get(int(style_id or 1), SOCIAL_CTA_STYLES[1])
    card = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(card)

    f_pill = _load_font(20, bold=True)
    f_head = _load_font(34, bold=True)
    f_sub = _load_font(21, bold=False)
    f_lbl = _load_font(17, bold=True)

    mode = st["mode"]
    accent = st["accent"]
    bg = st["bg"]

    if mode == "outro_dual":
        # Centered modern Dual-QR End-Card at lower-center
        box_w, box_h = 980, 300
        x0 = (width - box_w) // 2
        y0 = height - box_h - 110
        draw.rounded_rectangle([x0, y0, x0 + box_w, y0 + box_h], radius=24, fill=bg, outline=accent, width=3)
        draw.rounded_rectangle([x0 + 24, y0, x0 + box_w - 24, y0 + 6], radius=3, fill=accent)

        # Left text column
        tx = x0 + 44
        draw.rounded_rectangle([tx, y0 + 36, tx + 310, y0 + 74], radius=18, fill=accent)
        draw.text((tx + 20, y0 + 43), st["pill_text"], font=f_pill, fill=(15, 23, 42, 255))
        draw.text((tx, y0 + 96), st["headline"], font=_load_font(36, bold=True), fill=(255, 255, 255, 255))
        draw.text((tx, y0 + 150), "Scan to Subscribe & Follow:", font=_load_font(22, bold=True), fill=(251, 191, 36, 255))
        draw.text((tx, y0 + 186), "YouTube: @FullOnThrottle", font=f_sub, fill=(226, 232, 240, 255))
        draw.text((tx, y0 + 218), "Instagram: @full_on_throttle", font=f_sub, fill=(226, 232, 240, 255))

        # Two large crisp QR codes on the right
        qr_sz = 196
        yt_qr = _load_qr(YT_QR_PATH, qr_sz)
        ig_qr = _load_qr(IG_QR_PATH, qr_sz)
        qx1 = x0 + box_w - (qr_sz * 2) - 70
        qx2 = x0 + box_w - qr_sz - 36
        qy = y0 + 36
        draw.rounded_rectangle([qx1 - 6, qy - 6, qx1 + qr_sz + 6, qy + qr_sz + 6], radius=16, outline=(239, 68, 68, 220), width=3)
        draw.rounded_rectangle([qx2 - 6, qy - 6, qx2 + qr_sz + 6, qy + qr_sz + 6], radius=16, outline=(236, 72, 153, 220), width=3)
        card.paste(yt_qr, (qx1, qy), yt_qr)
        card.paste(ig_qr, (qx2, qy), ig_qr)
        draw.text((qx1 + 36, qy + qr_sz + 14), "YOUTUBE", font=f_lbl, fill=(248, 113, 113, 255))
        draw.text((qx2 + 32, qy + qr_sz + 14), "INSTAGRAM", font=f_lbl, fill=(244, 114, 182, 255))
        return card

    if mode == "dual":
        box_w, box_h = 910, 224
        x0 = width - box_w - 64
        y0 = height - box_h - 140
        draw.rounded_rectangle([x0, y0, x0 + box_w, y0 + box_h], radius=20, fill=bg, outline=accent, width=2)
        tx = x0 + 32
        draw.rounded_rectangle([tx, y0 + 24, tx + 240, y0 + 58], radius=14, fill=accent)
        draw.text((tx + 16, y0 + 29), st["pill_text"], font=f_pill, fill=(15, 23, 42, 255))
        draw.text((tx, y0 + 76), st["headline"], font=_load_font(24, bold=True), fill=(255, 255, 255, 255))
        draw.text((tx, y0 + 118), "YT: @FullOnThrottle", font=f_sub, fill=(186, 230, 253, 255))
        draw.text((tx, y0 + 148), "IG: @full_on_throttle", font=f_sub, fill=(249, 168, 212, 255))

        qr_sz = 152
        yt_qr = _load_qr(YT_QR_PATH, qr_sz)
        ig_qr = _load_qr(IG_QR_PATH, qr_sz)
        qx1 = x0 + box_w - (qr_sz * 2) - 52
        qx2 = x0 + box_w - qr_sz - 26
        qy = y0 + 22
        card.paste(yt_qr, (qx1, qy), yt_qr)
        card.paste(ig_qr, (qx2, qy), ig_qr)
        draw.text((qx1 + 28, qy + qr_sz + 8), "YOUTUBE", font=f_lbl, fill=(248, 113, 113, 255))
        draw.text((qx2 + 22, qy + qr_sz + 8), "INSTAGRAM", font=f_lbl, fill=(244, 114, 182, 255))
        return card

    # Single-QR compact modern card (Styles 1, 2, 4) in bottom-right safe zone
    box_w, box_h = 680, 214
    x0 = width - box_w - 64
    y0 = height - box_h - 140
    draw.rounded_rectangle([x0, y0, x0 + box_w, y0 + box_h], radius=20, fill=bg, outline=accent, width=2)
    draw.rounded_rectangle([x0, y0, x0 + 12, y0 + box_h], radius=6, fill=accent)

    tx = x0 + 34
    pill_w = min(400, max(240, len(st["pill_text"]) * 12 + 30))
    draw.rounded_rectangle([tx, y0 + 26, tx + pill_w, y0 + 60], radius=14, fill=accent)
    draw.text((tx + 14, y0 + 31), st["pill_text"], font=f_pill, fill=(255, 255, 255, 255) if style_id in (1, 2) else (15, 23, 42, 255))
    draw.text((tx, y0 + 80), st["headline"], font=f_head, fill=(255, 255, 255, 255))
    draw.text((tx, y0 + 132), st["subline"], font=f_sub, fill=(203, 213, 225, 255))
    draw.text((tx, y0 + 164), "Point phone camera at QR →", font=f_lbl, fill=accent)

    qr_sz = 172
    qr_im = _load_qr(IG_QR_PATH if mode == "ig" else YT_QR_PATH, qr_sz)
    qx = x0 + box_w - qr_sz - 22
    qy = y0 + (box_h - qr_sz) // 2
    draw.rounded_rectangle([qx - 5, qy - 5, qx + qr_sz + 5, qy + qr_sz + 5], radius=16, outline=accent, width=2)
    card.paste(qr_im, (qx, qy), qr_im)
    return card


def render_animated_social_cta_mov(
    style_id: int,
    output_path: str,
    duration: float = 8.0,
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
) -> str:
    """
    Renders an 8.0s smooth animated Social CTA + Scannable QR transparent .MOV (qtrle argb).
    Includes 0.55s spring-slide in, 6.9s steady QR hold so viewers can scan easily, and 0.55s slide out.
    """
    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    card = _build_cta_card(style_id=style_id, width=width, height=height)
    card_np = np.array(card, dtype=np.uint8)

    total_frames = max(30, int(round(duration * fps)))
    in_frames = max(1, int(round(0.55 * fps)))
    out_frames = max(1, int(round(0.55 * fps)))

    cmd = [
        FFMPEG_PATH, "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-pix_fmt", "rgba", "-s", f"{width}x{height}", "-r", str(fps),
        "-i", "-",
        "-c:v", "qtrle", "-pix_fmt", "argb",
        str(out_p),
    ]
    err_log = tempfile.TemporaryFile()
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err_log)
    try:
        for f_idx in range(total_frames):
            if f_idx < in_frames:
                p = f_idx / float(in_frames)
                ease = 1.0 - (1.0 - p) ** 3
                shift_y = int(round((1.0 - ease) * 90))
                alpha_scale = ease
            elif f_idx >= total_frames - out_frames:
                p = (total_frames - 1 - f_idx) / float(out_frames)
                ease = max(0.0, min(1.0, p))
                shift_y = int(round((1.0 - ease) * 90))
                alpha_scale = ease
            else:
                shift_y = 0
                alpha_scale = 1.0

            if shift_y == 0 and alpha_scale >= 0.999:
                frame = card_np
            else:
                frame = np.zeros_like(card_np)
                frame[:height - shift_y, :] = card_np[shift_y:, :]
                frame[:, :, 3] = (frame[:, :, 3].astype(np.float32) * alpha_scale).astype(np.uint8)
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        ret = proc.wait()
        err_log.seek(0)
        err_txt = err_log.read().decode("utf-8", errors="replace")
        err_log.close()
        if ret != 0:
            raise RuntimeError(f"Social CTA FFmpeg error ({ret}): {err_txt[-300:]}")
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
        raise
    return str(out_p)


def plan_social_cta_schedule(
    total_duration_sec: float,
    interval_sec: float = 180.0,
    cta_duration: float = 8.0,
) -> List[dict]:
    """
    Schedules modern QR Social CTA overlays at least every 3 minutes (180s),
    plus ALWAYS one final Dual-QR End-Card at the very last!
    Example (10 min = 600s): 3 mid-rolls (~150s, ~330s, ~510s) + 1 outro (~591.5s).
    """
    dur = max(1.0, float(total_duration_sec))
    outro_start = max(0.5, dur - cta_duration - 0.5)
    schedule: List[dict] = []

    n_mid = int(dur // interval_sec)
    if n_mid > 0 and outro_start > 25.0:
        # Spread n_mid CTAs evenly before the outro (at most every 180s)
        usable_end = max(10.0, outro_start - cta_duration - 15.0)
        step = usable_end / float(n_mid + 1)
        for k in range(1, n_mid + 1):
            t_s = round(k * step, 2)
            sid = ((k - 1) % 4) + 1  # Cycle Styles 1..4 for mid-rolls
            schedule.append({
                "index": len(schedule) + 1,
                "style_id": sid,
                "style_name": SOCIAL_CTA_STYLES[sid]["name"],
                "start_sec": t_s,
                "duration": min(cta_duration, max(3.0, outro_start - t_s - 2.0)),
                "is_outro": False,
            })

    # Always append the Dual-QR Finale End-Card at the very end
    schedule.append({
        "index": len(schedule) + 1,
        "style_id": 5,
        "style_name": SOCIAL_CTA_STYLES[5]["name"],
        "start_sec": round(outro_start, 2),
        "duration": min(cta_duration, max(2.0, dur - outro_start)),
        "is_outro": True,
    })
    return schedule
