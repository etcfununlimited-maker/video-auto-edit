"""
Dynamic Collage-Style Chapter Cards Generator (YT_THUMB_03_TRIPLE_COLLAGE style).

Generates 5-second 1920x1080 animated MP4 chapter cards into final_export/CHAPTER_CARDS/
dynamically from each vlog's own sampled photos/video frames, face cutouts, and
detected chapter titles (from XML lower-thirds / transcript / locations).
"""
import math
import subprocess
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FPS = 30
DURATION = 5.0
N_FRAMES = int(FPS * DURATION)
W, H = 1280, 720
OUT_W, OUT_H = 1920, 1080

PALETTES = [
    [(14, 165, 233), (88, 28, 135), (20, 184, 166), (190, 24, 93)],
    [(234, 88, 12), (124, 45, 18), (220, 38, 38), (30, 58, 138)],
    [(6, 182, 212), (109, 40, 217), (16, 185, 129), (219, 39, 119)],
    [(219, 39, 119), (79, 70, 229), (13, 148, 136), (245, 158, 11)],
    [(5, 150, 105), (15, 23, 42), (37, 99, 235), (217, 119, 6)],
    [(124, 58, 237), (30, 41, 59), (236, 72, 153), (14, 165, 233)],
    [(37, 99, 235), (15, 23, 42), (16, 185, 129), (245, 158, 11)],
]
BORDER_COLORS = [
    (250, 204, 21),
    (34, 211, 238),
    (255, 255, 255),
    (236, 72, 153),
]
ANGLES = [2.5, 1.0, -1.0, -2.5]


def _get_font(size: int) -> ImageFont.FreeTypeFont:
    for p in (r"C:\Windows\Fonts\impact.ttf", r"C:\Windows\Fonts\arialbd.ttf"):
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def _fit_cover(im: Image.Image, tw: int, th: int, focus=(0.5, 0.38)) -> Image.Image:
    ir = im.width / float(max(1, im.height))
    tr = tw / float(max(1, th))
    if ir > tr:
        nh = th
        nw = int(round(th * ir))
    else:
        nw = tw
        nh = int(round(tw / ir))
    rs = im.resize((nw, nh), Image.Resampling.LANCZOS)
    ox = max(0, min(nw - tw, int(nw * focus[0] - tw / 2)))
    oy = max(0, min(nh - th, int(nh * focus[1] - th / 2)))
    return rs.crop((ox, oy, ox + tw, oy + th))


def _make_framed_card(im: Image.Image, cw: int, ch: int, border_color: tuple, angle: float, focus=(0.5, 0.38)) -> Image.Image:
    crop = _fit_cover(im.convert("RGB"), cw, ch, focus=focus)
    hsv = cv2.cvtColor(np.array(crop), cv2.COLOR_RGB2HSV).astype(np.float32)
    hsv[..., 1] = np.clip(hsv[..., 1] * 1.18, 0, 255)
    hsv[..., 2] = np.clip(hsv[..., 2] * 1.04, 0, 255)
    crop = Image.fromarray(cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2RGB))

    bw = 9
    framed = Image.new("RGBA", (cw + bw * 2, ch + bw * 2), (*border_color, 255))
    framed.paste(crop.convert("RGBA"), (bw, bw))

    pad = 24
    canvas = Image.new("RGBA", (framed.width + pad * 2, framed.height + pad * 2), (0, 0, 0, 0))
    shadow = Image.new("RGBA", framed.size, (0, 0, 0, 175))
    canvas.paste(shadow, (pad + 8, pad + 10))
    canvas = canvas.filter(ImageFilter.GaussianBlur(7))
    canvas.paste(framed, (pad, pad), framed)
    return canvas.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)


def _make_white_border_cutout(im: Image.Image, target_h: int = 335) -> Optional[Image.Image]:
    try:
        from rembg import remove
    except Exception:
        return None
    rgb = im.convert("RGB")
    scale = min(1.0, 900.0 / max(rgb.width, rgb.height))
    if scale < 1.0:
        rgb = rgb.resize((int(rgb.width * scale), int(rgb.height * scale)), Image.Resampling.LANCZOS)
    rgba = remove(rgb).convert("RGBA")
    arr = np.array(rgba)
    ys, xs = np.where(arr[..., 3] > 30)
    if len(xs) == 0:
        return None
    rgba = rgba.crop((max(0, int(xs.min()) - 6), max(0, int(ys.min()) - 6), min(rgba.width, int(xs.max()) + 6), min(rgba.height, int(ys.max()) + 6)))

    nh = target_h
    nw = max(1, int(round(rgba.width * (nh / float(rgba.height)))))
    rgba = rgba.resize((nw, nh), Image.Resampling.LANCZOS)

    border_px = 9
    pad = border_px + 14
    padded = Image.new("RGBA", (nw + pad * 2, nh + pad * 2), (0, 0, 0, 0))
    padded.paste(rgba, (pad, pad), rgba)
    a = np.array(padded)[..., 3]
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (border_px * 2 + 1, border_px * 2 + 1))
    outline = Image.new("RGBA", padded.size, (255, 255, 255, 255))
    outline.putalpha(Image.fromarray(cv2.dilate(a, k)))

    sh_k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (border_px * 2 + 7, border_px * 2 + 7))
    sh_alpha = cv2.GaussianBlur(cv2.dilate(a, sh_k), (15, 15), 5)
    shadow = Image.new("RGBA", padded.size, (0, 0, 0, 150))
    shadow.putalpha(Image.fromarray((sh_alpha * 0.6).astype(np.uint8)))

    out = Image.new("RGBA", padded.size, (0, 0, 0, 0))
    out.alpha_composite(shadow, (6, 6))
    out.alpha_composite(outline)
    out.alpha_composite(padded)
    return out


def _ease_out_back(x: float) -> float:
    x = max(0.0, min(1.0, x))
    c1 = 1.70158
    c3 = c1 + 1.0
    return 1.0 + c3 * ((x - 1.0) ** 3) + c1 * ((x - 1.0) ** 2)


def _render_single_card_task(args):
    ch_num, subtitle, palette, card_imgs_bytes, card_sizes, cutout_bytes, cutout_size, out_mp4 = args
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    dx, dy = xx - 640.0, yy - 420.0
    ang_base = np.arctan2(dy, dx)
    dist = np.sqrt(dx * dx + dy * dy) / 900.0
    glow = np.clip(1.18 - dist * 0.42, 0.72, 1.18)[..., None]
    pal_arr = np.array(palette, dtype=np.float32)

    cards = [
        _make_framed_card(
            Image.frombytes("RGB", sz, raw),
            285, 342,
            BORDER_COLORS[i % len(BORDER_COLORS)],
            ANGLES[i % len(ANGLES)],
        )
        for i, (raw, sz) in enumerate(zip(card_imgs_bytes, card_sizes))
    ]
    xs = [32, 336, 640, 944]
    ys = [20, 14, 14, 20]

    cutout = Image.frombytes("RGBA", cutout_size, cutout_bytes) if cutout_bytes else None
    cut_x = W - cutout.width - 8 if cutout else W - 80
    cut_y_target = H - cutout.height + 8 if cutout else H

    safe_w = max(580, cut_x - 44)
    title_text = f"CHAPTER {ch_num}"
    title_font = _get_font(104)
    sub_sz = 38
    sub_font = _get_font(sub_sz)
    tmp_d = ImageDraw.Draw(Image.new("RGB", (W, H)))
    while sub_sz > 22 and tmp_d.textlength(subtitle, font=sub_font) > safe_w:
        sub_sz -= 2
        sub_font = _get_font(sub_sz)

    cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{W}x{H}", "-pix_fmt", "rgb24", "-r", str(FPS), "-i", "-",
        "-vf", f"scale={OUT_W}:{OUT_H}:flags=lanczos",
        "-c:v", "libx264", "-preset", "fast", "-crf", "17",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    num_rays = 28
    for f in range(N_FRAMES):
        t = f / float(FPS)
        rot = t * 0.14
        ray_idx = np.floor((((ang_base + rot + math.pi) % (2 * math.pi)) / (2 * math.pi)) * num_rays).astype(np.int32) % len(palette)
        bg_rgb = np.clip(pal_arr[ray_idx] * glow, 0, 255).astype(np.uint8)
        canvas = Image.fromarray(bg_rgb, mode="RGB").convert("RGBA")

        for idx in (0, 3, 1, 2):
            delay = idx * 0.09
            if t >= delay:
                p = _ease_out_back((t - delay) / 0.55)
                y_off = int((1.0 - p) * -120)
                float_y = int(math.sin(t * 2.2 + idx) * 4) if t > delay + 0.55 else 0
                canvas.alpha_composite(cards[idx], (xs[idx] - 20, ys[idx] - 10 + y_off + float_y))

        if cutout is not None and t >= 0.18:
            cp = _ease_out_back((t - 0.18) / 0.55)
            cy = int(cut_y_target + (1.0 - cp) * 180)
            canvas.alpha_composite(cutout, (cut_x, cy))

        rgb = canvas.convert("RGB")
        draw = ImageDraw.Draw(rgb)
        if t >= 0.12:
            tp = _ease_out_back((t - 0.12) / 0.50)
            tx = int(38 - (1.0 - tp) * 160)
            for off in range(8, 2, -1):
                draw.text((tx + off, 456 + off), title_text, font=title_font, fill=(0, 0, 0), stroke_width=6, stroke_fill=(0, 0, 0))
            draw.text((tx, 456), title_text, font=title_font, fill=(255, 218, 65), stroke_width=6, stroke_fill=(0, 0, 0))

        if t >= 0.28:
            sp = _ease_out_back((t - 0.28) / 0.50)
            sx = int(42 - (1.0 - sp) * 160)
            draw.text((sx + 3, 579), subtitle, font=sub_font, fill=(0, 0, 0), stroke_width=5, stroke_fill=(0, 0, 0))
            draw.text((sx, 576), subtitle, font=sub_font, fill=(255, 255, 255), stroke_width=5, stroke_fill=(0, 0, 0))

        proc.stdin.write(rgb.tobytes())

    proc.stdin.close()
    _, err = proc.communicate()
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg failed for CHAPTER {ch_num}: {err.decode(errors='ignore')}")
    return str(out_mp4)


def generate_dynamic_chapter_cards(
    frames: list[dict],
    lower_thirds: list[dict],
    locations: list[str],
    out_dir: Path,
    max_chapters: int = 8,
) -> list[dict]:
    """
    Dynamically builds YT_THUMB_03_TRIPLE_COLLAGE-style animated chapter cards
    from the current vlog's sampled frames, face cutouts, and chapter titles.
    """
    if not frames:
        return []
    out_dir.mkdir(parents=True, exist_ok=True)

    # Deduplicate chapter titles from lower_thirds, falling back to locations
    seen = set()
    chapter_titles: list[str] = []
    for lt in lower_thirds or []:
        loc = (lt.get("location") or "").strip().upper()
        if loc and loc not in seen:
            seen.add(loc)
            chapter_titles.append(loc)
    for loc in locations or []:
        u = loc.strip().upper()
        if u and u not in seen:
            seen.add(u)
            chapter_titles.append(u)
    if not chapter_titles:
        chapter_titles = ["JOURNEY BEGINS", "ON THE ROAD", "MAIN HIGHLIGHTS", "MEMORABLE MOMENTS"]
    chapter_titles = chapter_titles[:max_chapters]

    # Precompute up to 4 white-border cutouts from face frames
    face_frames = [f for f in frames if f.get("has_face")] or frames
    cutouts: list[Optional[Image.Image]] = []
    for f in face_frames[:4]:
        cut = _make_white_border_cutout(f["img"], target_h=335)
        if cut is not None:
            cutouts.append(cut)

    tasks = []
    n_frames = len(frames)
    for idx, sub in enumerate(chapter_titles):
        ch_num = idx + 1
        start_i = (idx * n_frames) // max(1, len(chapter_titles))
        picked = [frames[(start_i + k) % n_frames]["img"].convert("RGB") for k in range(4)]
        raw_bytes = [im.tobytes() for im in picked]
        sizes = [im.size for im in picked]
        cut = cutouts[idx % len(cutouts)] if cutouts else None
        out_mp4 = out_dir / f"CHAPTER_{ch_num:02d}.mp4"
        tasks.append((
            ch_num, sub, PALETTES[idx % len(PALETTES)],
            raw_bytes, sizes,
            cut.tobytes() if cut else None, cut.size if cut else (0, 0),
            str(out_mp4),
        ))

    results: list[dict] = []
    with ProcessPoolExecutor(max_workers=min(4, len(tasks))) as ex:
        futs = {ex.submit(_render_single_card_task, t): t[0] for t in tasks}
        for fut in as_completed(futs):
            ch_num = futs[fut]
            path_str = fut.result()
            results.append({"chapter": ch_num, "title": chapter_titles[ch_num - 1], "path": path_str})
    results.sort(key=lambda r: r["chapter"])
    return results
