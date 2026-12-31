"""
Dynamic 30-Second HyperFrames Pop-Art Mashup Intro (16:9 & 9:16)
ANIRBAN AUTOMATIONS - AUTO VIDEO EDITOR V5_PRO

Strictly sources raw clips and photos from RAW_INPUT_DIR
(C:\\Users\\bhupp\\Desktop\\ANIRBAN AUTOMATIONS\\AUTO EDIT MOVIE\\raw_input)
so every intro is 100% relevant and dynamic to the current vlog only.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Callable, Optional

import cv2
import numpy as np
from PIL import Image, ImageEnhance, ImageOps

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except Exception:
    pass

from backend.config import (
    FFMPEG_PATH,
    FINAL_EXPORT_DIR,
    MUSIC_DIR,
    RAW_INPUT_DIR,
    SUPPORTED_IMAGE_EXTS,
    SUPPORTED_VIDEO_EXTS,
)

HYPERFRAMES_CLI = Path(r"C:\Users\bhupp\.gemini\config\skills\hyperframes\scripts\plugin-cli.mjs")
IMPACT_FONT_CANDIDATES = [
    Path(r"C:\Users\bhupp\Desktop\ANIRBAN AUTOMATIONS\AUTO VIDEO EDITOR V5_PRO\hf_best_30s_mashup\assets\fonts\Impact.ttf"),
    Path(r"C:\Users\bhupp\Desktop\ANIRBAN AUTOMATIONS\AUTO VIDEO EDITOR V5_PRO\hf_roadtrip_intro\assets\fonts\Impact.ttf"),
    Path(r"C:\Windows\Fonts\impact.ttf"),
]


def _collect_current_vlog_media(media_files: Optional[list[str]] = None) -> tuple[list[Path], list[Path]]:
    """Collect video clips and photos strictly from RAW_INPUT_DIR for the current vlog."""
    raw_root = RAW_INPUT_DIR.resolve()
    vids: list[Path] = []
    photos: list[Path] = []

    if media_files:
        for f in media_files:
            p = Path(f)
            if not p.exists() or not p.is_file():
                continue
            try:
                p.resolve().relative_to(raw_root)
            except ValueError:
                continue
            ext = p.suffix.lower()
            if ext in SUPPORTED_VIDEO_EXTS:
                vids.append(p)
            elif ext in SUPPORTED_IMAGE_EXTS:
                photos.append(p)

    # Always scan RAW_INPUT_DIR directly if videos or photos are missing (e.g., stitcher passed only videos)
    if not vids or not photos:
        for p in sorted(raw_root.iterdir(), key=lambda x: x.name.lower()):
            if not p.is_file():
                continue
            ext = p.suffix.lower()
            if not vids and ext in SUPPORTED_VIDEO_EXTS:
                vids.append(p)
            elif not photos and ext in SUPPORTED_IMAGE_EXTS:
                photos.append(p)

    # Deduplicate preserving order
    vids = list(dict.fromkeys(vids))
    photos = sorted(list(dict.fromkeys(photos)), key=lambda x: x.name.lower())
    return vids, photos


def _find_best_window(video_path: Path, win_dur: float) -> tuple[float, float, float]:
    """Return (best_start, total_dur, visual_score) using fast sparse sampling."""
    cap = cv2.VideoCapture(str(video_path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    total_dur = total_frames / fps if fps > 0 else 0.0
    if total_dur <= 0.2:
        cap.release()
        return 0.0, 0.0, 0.0
    if total_dur <= win_dur + 0.2:
        cap.release()
        return 0.0, total_dur, 50.0

    # Sample ~8 evenly-spaced timestamps (instead of every 0.5s) for ~50x faster scoring
    usable = max(0.2, total_dur - win_dur)
    n_samples = min(8, max(3, int(usable / 1.5) + 1))
    sample_times = [round(i * usable / max(1, n_samples - 1), 2) for i in range(n_samples)]
    best_t, best_score = 0.0, -1.0
    prev_gray = None
    for t in sample_times:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
        ok, frame = cap.read()
        if not ok:
            continue
        small = cv2.resize(frame, (320, 180))
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        sharp = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        sat = float(hsv[:, :, 1].mean())
        motion = 0.0 if prev_gray is None else float(np.abs(gray.astype(np.float32) - prev_gray.astype(np.float32)).mean())
        prev_gray = gray
        score = sharp * 0.4 + sat * 1.2 + motion * 2.5
        if score > best_score:
            best_score = score
            best_t = t
    cap.release()
    return min(best_t, max(0.0, total_dur - win_dur)), total_dur, max(0.0, best_score)


def _make_sticker_cutout(src_jpg: Path, dst_png: Path, border_px: int = 12) -> bool:
    """Create a crisp white-border foreground sticker cutout via rembg."""
    try:
        from rembg import remove
    except Exception:
        return False

    im = Image.open(src_jpg).convert("RGBA")
    im.thumbnail((960, 960), Image.Resampling.LANCZOS)
    cut = remove(im)
    arr = np.array(cut)
    alpha = arr[:, :, 3].copy()

    num, labels, stats, _ = cv2.connectedComponentsWithStats((alpha > 35).astype(np.uint8))
    if num > 1:
        areas = [(i, int(stats[i, cv2.CC_STAT_AREA])) for i in range(1, num)]
        areas.sort(key=lambda x: x[1], reverse=True)
        keep_ids = {areas[0][0]}
        if len(areas) > 1 and areas[1][1] > areas[0][1] * 0.25:
            keep_ids.add(areas[1][0])
        alpha[~np.isin(labels, list(keep_ids))] = 0

    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (border_px * 2 + 1, border_px * 2 + 1))
    dilated = cv2.dilate(alpha, kernel, iterations=1)
    ys, xs = np.where(dilated > 15)
    if len(ys) == 0:
        return False
    y1, y2 = max(0, int(ys.min()) - 4), min(arr.shape[0], int(ys.max()) + 4)
    x1, x2 = max(0, int(xs.min()) - 4), min(arr.shape[1], int(xs.max()) + 4)
    out = np.zeros((y2 - y1, x2 - x1, 4), dtype=np.uint8)
    d_sub = dilated[y1:y2, x1:x2]
    a_sub = alpha[y1:y2, x1:x2]
    rgb_sub = arr[y1:y2, x1:x2, :3]
    white_mask = d_sub > 20
    out[white_mask] = [255, 255, 255, 255]
    out[white_mask, 3] = d_sub[white_mask]
    fg_a = (a_sub.astype(np.float32) / 255.0)[:, :, None]
    out[:, :, :3] = (rgb_sub * fg_a + out[:, :, :3] * (1.0 - fg_a)).astype(np.uint8)
    out[:, :, 3] = np.maximum(out[:, :, 3], a_sub)
    Image.fromarray(out, "RGBA").save(dst_png)
    return True


def _pick_music_file() -> Optional[Path]:
    preferred = MUSIC_DIR / "Silent_Partner_-_Open_Highway.mp3"
    if preferred.exists():
        return preferred
    for ext in ("*.mp3", "*.wav"):
        found = sorted(MUSIC_DIR.glob(ext))
        if found:
            return found[0]
    return None


def _detect_video_face_boxes(video_path: Path, target_w: int, target_h: int) -> list[tuple[int, int, int, int]]:
    """Detect face bounding boxes (x, y, w, h) in target canvas coordinates from a sample frame."""
    boxes: list[tuple[int, int, int, int]] = []
    try:
        model_p = Path(__file__).resolve().parent.parent / "models" / "face_detection_yunet_2023mar.onnx"
        cap = cv2.VideoCapture(str(video_path))
        total_f = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, total_f // 2))
        ok, frame = cap.read()
        cap.release()
        if not ok or frame is None or not model_p.exists() or not hasattr(cv2, "FaceDetectorYN"):
            return boxes
        fh, fw = frame.shape[:2]
        # Scale frame to match object-fit: cover in target_w x target_h
        scale = max(target_w / float(fw), target_h / float(fh))
        nw, nh = int(round(fw * scale)), int(round(fh * scale))
        resized = cv2.resize(frame, (nw, nh))
        x_off = max(0, (nw - target_w) // 2)
        y_off = max(0, (nh - target_h) // 2)
        cropped = resized[y_off:y_off + target_h, x_off:x_off + target_w]
        det = cv2.FaceDetectorYN.create(str(model_p), "", (target_w, target_h), 0.35, 0.3, 20)
        _, faces = det.detect(cropped)
        if faces is not None:
            for f in faces:
                fx, fy, fbw, fbh = int(f[0]), int(f[1]), int(f[2]), int(f[3])
                # Add generous head/chin padding (35px)
                boxes.append((max(0, fx - 35), max(0, fy - 45), fbw + 70, fbh + 80))
    except Exception:
        pass
    return boxes


def _rect_overlap(r1: tuple[int, int, int, int], r2: tuple[int, int, int, int]) -> int:
    x1, y1, w1, h1 = r1
    x2, y2, w2, h2 = r2
    ix = max(0, min(x1 + w1, x2 + w2) - max(x1, x2))
    iy = max(0, min(y1 + h1, y2 + h2) - max(y1, y2))
    return ix * iy


def _pick_face_safe_card_rects(
    n_cards: int,
    w: int,
    h: int,
    face_boxes: list[tuple[int, int, int, int]],
) -> list[tuple[int, int, int, int]]:
    """
    Choose Polaroid card (x, y, cw, ch) rects that avoid covering at least the
    primary face in the background video (falling back to compact edge rails).
    """
    if n_cards <= 0:
        return []
    # Candidate layout strategies for 16:9 (1920x1080)
    cw, ch = 235, 295
    candidates: list[list[tuple[int, int, int, int]]] = []
    # Strategy A: Right-side 2-column grid (leaves left/center faces clear)
    candidates.append([
        (1340 + (j % 2) * 260, 48 + (j // 2) * 315, cw, ch) for j in range(n_cards)
    ])
    # Strategy B: Left-side 2-column grid (leaves center/right faces clear)
    candidates.append([
        (56 + (j % 2) * 260, 48 + (j // 2) * 315, cw, ch) for j in range(n_cards)
    ])
    # Strategy C: Split side rails (2 on far left, rest on far right — leaves entire center clear!)
    rail: list[tuple[int, int, int, int]] = []
    for j in range(n_cards):
        if j % 2 == 0:
            rail.append((44, 52 + (j // 2) * 315, cw, ch))
        else:
            rail.append((w - cw - 44, 52 + (j // 2) * 315, cw, ch))
    candidates.append(rail)
    # Strategy D: Compact bottom strip above pill (leaves upper faces clear)
    candidates.append([
        (60 + j * 255, h - 355, 230, 275) for j in range(n_cards)
    ])

    if not face_boxes:
        return candidates[2]  # Split side rails leave center open by default

    # Score each candidate: heavily penalize overlapping the largest (main) face
    main_face = max(face_boxes, key=lambda b: b[2] * b[3])
    best_layout = candidates[2]
    best_penalty = float("inf")
    for layout in candidates:
        pen = 0
        for rect in layout:
            pen += _rect_overlap(rect, main_face) * 10
            for fb in face_boxes:
                pen += _rect_overlap(rect, fb)
        if pen < best_penalty:
            best_penalty = pen
            best_layout = layout
    return best_layout


def _build_mashup_html(
    is_shorts: bool,
    video_items: list[dict],
    photo_files: list[str],
    cutout_files: list[str],
    has_audio: bool,
    video_dir: Optional[Path] = None,
) -> str:
    w, h = (1080, 1920) if is_shorts else (1920, 1080)
    comp_id = "vlog-mashup-shorts-30s" if is_shorts else "vlog-mashup-30s"

    # Distribute all available photos evenly across 8 beats
    n_beats = len(video_items)
    buckets: list[list[str]] = [[] for _ in range(n_beats)]
    for i, pf in enumerate(photo_files):
        buckets[i % n_beats].append(pf)

    banners = [
        "ROAD TRIPS • MILES • TRAVEL",
        "HOTEL REVIEWS • PLACES",
        "VIBRANT JOURNEYS",
        "MEMORIES ON THE ROAD",
        "EXPLORE • DISCOVER • DRIVE",
        "PLACES • CULTURE • STAYS",
        "MILES OF SMILES",
        "AND THE JOURNEY CONTINUES...",
    ]

    beats_html: list[str] = []
    trans_html: list[str] = []
    tweens_js: list[str] = []
    acc = 0.0
    p_counter = 1

    # Allocate 1.25s per Car-Over-World-Map transition (with 1.0s bridge between beats -> ~40s total)
    total_dur_sec = round(sum(float(v["dur"]) for v in video_items) + max(0, n_beats - 1) * 1.0 + 1.0, 2)
    # Snap cleanly to 40.0s when 8 beats
    if n_beats == 8:
        total_dur_sec = 40.0

    for idx, v in enumerate(video_items):
        dur = v["dur"]
        start = round(acc, 2)
        acc += dur
        is_last = idx == n_beats - 1
        vis_dur = round(max(1.2, total_dur_sec - start - 3.0) if is_last else dur, 2)
        if not is_last:
            cut_t = round(acc, 2)
            t_dur = 1.30
            rtl = (idx % 2 == 1)
            from_x = w + 260 if rtl else -(w + 260)
            to_x = -(w + 260) if rtl else w + 260
            car_flip = ' transform="scale(-1,1) translate(-220,0)"' if rtl else ""
            tid = f"trans-{idx+1}"

            if idx % 2 == 0:
                # Even transitions: Cel-Shaded Hokusai/Anime Wave flowing WITHIN the current clip (no black gap)
                t_start = round(max(0.0, cut_t - 0.85), 2)
                trans_html.append(
                    f'  <div id="{tid}" class="clip map-wipe-layer" data-start="{t_start}" data-duration="{t_dur}" data-track-kind="graphics" data-layout-allow-overlap="true">\n'
                    f'    <div id="{tid}-curtain" class="splash-wipe-curtain">\n'
                    f'      <svg viewBox="0 0 1920 1080" preserveAspectRatio="none" style="position:absolute;inset:0;width:100%;height:100%;">\n'
                    f'        <!-- Left curling Hokusai wave crest + hollow -->\n'
                    f'        <path d="M-40,1080 L-40,40 Q140,80 280,140 C420,200 470,60 540,120 C590,160 520,230 430,220 C310,205 240,340 280,520 C320,690 480,750 740,770 C920,785 1120,760 1320,820 L1960,860 L1960,1080 Z" fill="#0b5280"/>\n'
                    f'        <!-- Left foam cap curling inward -->\n'
                    f'        <path d="M-40,0 L420,0 C510,0 590,45 570,115 C555,165 480,175 435,145 C390,115 350,155 295,140 C220,120 195,210 110,220 C40,228 -40,180 -40,120 Z" fill="#c9f2fa"/>\n'
                    f'        <path d="M-40,110 C60,190 160,185 240,130 C320,75 400,140 465,125 C520,110 550,60 570,115 C550,180 460,210 380,185 C290,155 220,260 140,360 C70,450 90,640 210,740 L-40,760 Z" fill="#22cce8"/>\n'
                    f'        <!-- Mid-teal layered wave body across bottom -->\n'
                    f'        <path d="M-40,760 C120,640 310,610 470,690 C610,760 760,805 980,765 C1190,725 1380,835 1620,885 L1960,850 L1960,1080 L-40,1080 Z" fill="#168ab5"/>\n'
                    f'        <!-- Deep ocean under-trough -->\n'
                    f'        <path d="M-40,910 C220,830 460,880 740,860 C1020,840 1280,780 1560,840 L1960,820 L1960,1080 L-40,1080 Z" fill="#0b5280"/>\n'
                    f'        <!-- Right billowing anime foam splash plumes (leaving center character window open) -->\n'
                    f'        <path d="M780,760 C760,670 840,600 940,625 C980,550 1070,540 1125,595 C1090,460 1150,310 1255,215 C1355,125 1475,180 1495,305 C1595,280 1690,340 1675,445 C1775,410 1885,350 1960,310 L1960,870 C1760,850 1620,890 1520,970 C1485,840 1370,795 1230,825 C1060,860 880,835 780,760 Z" fill="#c9f2fa"/>\n'
                    f'        <!-- Negative-space splash cutouts & bright cyan highlights on right plume -->\n'
                    f'        <path d="M840,785 C980,770 1080,680 1170,645 C1245,615 1220,730 1330,740 C1450,750 1540,630 1665,610 C1780,590 1880,640 1960,680 L1960,875 C1760,840 1600,900 1520,990 C1470,860 1340,810 1190,835 C1030,860 910,830 840,785 Z" fill="#22cce8"/>\n'
                    f'        <polygon points="1245,395 1315,435 1255,485" fill="#22cce8"/>\n'
                    f'        <polygon points="1535,445 1575,465 1545,490" fill="#168ab5"/>\n'
                    f'        <!-- Bottom-left & bottom-center foam tongues -->\n'
                    f'        <path d="M160,720 C240,660 350,670 430,725 C540,730 660,750 780,760 C680,810 520,825 380,795 C270,770 190,775 160,720 Z" fill="#22cce8"/>\n'
                    f'        <path d="M510,745 C580,705 680,715 760,765 C840,750 930,760 1005,805 C910,845 770,845 670,815 C590,790 530,785 510,745 Z" fill="#c9f2fa"/>\n'
                    f'      </svg>\n'
                    f'    </div>\n'
                    f'  </div>'
                )
                tweens_js.append(
                    f'  tl.fromTo("#{tid}-curtain", {{ y: {round(h * 0.65)}, scale: 0.92, opacity: 0.0 }}, {{ y: 0, scale: 1.0, opacity: 1.0, duration: 0.48, ease: "power2.out" }}, {t_start});\n'
                    f'  tl.to("#{tid}-curtain", {{ y: -18, x: -32, scale: 1.06, duration: 0.42, ease: "sine.inOut" }}, {round(t_start + 0.48, 2)});\n'
                    f'  tl.to("#{tid}-curtain", {{ y: {round(h * 0.72)}, opacity: 0.0, duration: 0.40, ease: "power2.in" }}, {round(t_start + 0.90, 2)});'
                )
            else:
                # Odd transitions: Illustrated India Map + Anime Travelers + Flowing Rivers + Building Lights + Rising Sun + Popping Car
                t_start = round(max(0.0, cut_t - 0.15), 2)
                acc += 1.00
                trans_html.append(
                    f'  <div id="{tid}" class="clip map-wipe-layer" data-start="{t_start}" data-duration="{t_dur}" data-track-kind="graphics" data-layout-allow-overlap="true">\n'
                    f'    <div id="{tid}-curtain" class="map-wipe-curtain">\n'
                    f'      <svg viewBox="0 0 1920 1080" preserveAspectRatio="none" style="position:absolute;inset:0;width:100%;height:100%;">\n'
                    f'        <defs>\n'
                    f'          <linearGradient id="sky{idx}" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#e8f6fc"/><stop offset="55%" stop-color="#cbeefa"/><stop offset="100%" stop-color="#96dcf4"/></linearGradient>\n'
                    f'          <linearGradient id="indN{idx}" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#17c39c"/><stop offset="100%" stop-color="#22b554"/></linearGradient>\n'
                    f'          <linearGradient id="indC{idx}" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#6eb72b"/><stop offset="100%" stop-color="#48a832"/></linearGradient>\n'
                    f'          <linearGradient id="carG{idx}" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#ffe033"/><stop offset="100%" stop-color="#ff9900"/></linearGradient>\n'
                    f'          <filter id="sticker{idx}" x="-12%" y="-12%" width="124%" height="124%"><feDropShadow dx="0" dy="8" stdDeviation="7" flood-color="rgba(8,30,50,0.38)"/></filter>\n'
                    f'        </defs>\n'
                    f'        <!-- Ocean & Sky Backdrop matching user India Map -->\n'
                    f'        <rect width="1920" height="1080" fill="#e9ecef"/>\n'
                    f'        <path d="M0,520 Q480,470 960,520 T1920,500 L1920,1080 L0,1080 Z" fill="#bfe9f8" opacity="0.88"/>\n'
                    f'        <!-- User India Map AS-IS (unchanged) -->\n'
                    f'        <image href="assets/india_map.jpg" x="485" y="18" width="950" height="1044" preserveAspectRatio="xMidYMid meet" filter="url(#sticker{idx})"/>\n'
                    f'        <!-- Animated Popping WELCOME TO INDIA Sticker -->\n'
                    f'        <g transform="translate(1070,155)">\n'
                    f'          <g id="{tid}-welcome" filter="url(#sticker{idx})">\n'
                    f'            <rect x="-155" y="-58" width="310" height="116" rx="18" fill="#ffbe0b" stroke="#ffffff" stroke-width="8"/>\n'
                    f'            <text x="0" y="-12" text-anchor="middle" font-family="Impact, Arial Black, sans-serif" font-size="36" letter-spacing="2" fill="#111827">WELCOME TO</text>\n'
                    f'            <text x="0" y="38" text-anchor="middle" font-family="Impact, Arial Black, sans-serif" font-size="48" letter-spacing="4" fill="#ff006e" stroke="#ffffff" stroke-width="4" paint-order="stroke">INDIA</text>\n'
                    f'          </g>\n'
                    f'        </g>\n'
                    f'        <!-- Rising Sun with Rotating Rays behind Hills (top-right) -->\n'
                    f'        <g transform="translate(1585,385)">\n'
                    f'          <g id="{tid}-sun" filter="url(#sticker{idx})">\n'
                    f'            <g id="{tid}-sun-rays" stroke="#ffbe0b" stroke-width="14" stroke-linecap="round">\n'
                    f'              <line x1="0" y1="-150" x2="0" y2="-112"/><line x1="106" y1="-106" x2="80" y2="-80"/>\n'
                    f'              <line x1="150" y1="0" x2="112" y2="0"/><line x1="106" y1="106" x2="80" y2="80"/>\n'
                    f'              <line x1="-106" y1="106" x2="-80" y2="80"/><line x1="-150" y1="0" x2="-112" y2="0"/>\n'
                    f'              <line x1="-106" y1="-106" x2="-80" y2="-80"/><line x1="58" y1="-138" x2="43" y2="-103"/>\n'
                    f'              <line x1="-58" y1="-138" x2="-43" y2="-103"/>\n'
                    f'            </g>\n'
                    f'            <circle cx="0" cy="0" r="84" fill="#ff9f1c" stroke="#ffffff" stroke-width="10"/>\n'
                    f'            <circle cx="0" cy="0" r="62" fill="#ffd166"/>\n'
                    f'          </g>\n'
                    f'        </g>\n'
                    f'        <!-- Rolling Lush Hills (right side) -->\n'
                    f'        <g filter="url(#sticker{idx})">\n'
                    f'          <path d="M1350,760 Q1510,365 1680,490 Q1825,355 1960,575 L1960,1120 L1300,1120 Z" fill="#2a9d8f" stroke="#ffffff" stroke-width="9"/>\n'
                    f'          <path d="M1410,830 Q1570,480 1745,605 Q1860,500 1960,660 L1960,1120 L1350,1120 Z" fill="#52b788" stroke="#ffffff" stroke-width="8"/>\n'
                    f'        </g>\n'
                    f'        <!-- Real Flowing Animated Rivers across India -->\n'
                    f'        <path d="M895,295 Q975,345 1060,375 T1185,420" fill="none" stroke="#0077b6" stroke-width="10" stroke-linecap="round"/>\n'
                    f'        <path id="{tid}-river-1" d="M895,295 Q975,345 1060,375 T1185,420" fill="none" stroke="#90e0ef" stroke-width="5" stroke-dasharray="20 16" stroke-linecap="round"/>\n'
                    f'        <path d="M775,620 Q895,610 1015,665 T1115,685" fill="none" stroke="#0077b6" stroke-width="9" stroke-linecap="round"/>\n'
                    f'        <path id="{tid}-river-2" d="M775,620 Q895,610 1015,665 T1115,685" fill="none" stroke="#caf0f8" stroke-width="4" stroke-dasharray="18 15" stroke-linecap="round"/>\n'
                    f'        <path d="M835,775 Q915,765 995,805" fill="none" stroke="#0096c7" stroke-width="8" stroke-linecap="round"/>\n'
                    f'        <path id="{tid}-river-3" d="M835,775 Q915,765 995,805" fill="none" stroke="#caf0f8" stroke-width="3.5" stroke-dasharray="14 14" stroke-linecap="round"/>\n'
                    f'        <!-- Animated Skyscrapers with Glowing/Twinkling Lights (Left) -->\n'
                    f'        <g filter="url(#sticker{idx})">\n'
                    f'          <rect x="55" y="340" width="125" height="470" rx="8" fill="#1d3557" stroke="#ffffff" stroke-width="8"/>\n'
                    f'          <rect x="165" y="200" width="145" height="610" rx="8" fill="#112240" stroke="#ffffff" stroke-width="8"/>\n'
                    f'          <polygon points="237,115 205,200 270,200" fill="#ff006e" stroke="#ffffff" stroke-width="6"/>\n'
                    f'          <circle id="{tid}-beacon" cx="237" cy="108" r="10" fill="#00f5ff"/>\n'
                    f'          <rect x="295" y="395" width="115" height="415" rx="8" fill="#2b4c7e" stroke="#ffffff" stroke-width="8"/>\n'
                    f'          <!-- Animated Window Lights Group A (warm gold) -->\n'
                    f'          <g id="{tid}-win-a" fill="#ffd166">\n'
                    f'            <rect x="82" y="380" width="24" height="30" rx="4"/><rect x="126" y="440" width="24" height="30" rx="4"/>\n'
                    f'            <rect x="195" y="245" width="26" height="32" rx="4"/><rect x="245" y="310" width="26" height="32" rx="4"/>\n'
                    f'            <rect x="195" y="375" width="26" height="32" rx="4"/><rect x="320" y="440" width="24" height="28" rx="4"/>\n'
                    f'            <rect x="362" y="505" width="24" height="28" rx="4"/>\n'
                    f'          </g>\n'
                    f'          <!-- Animated Window Lights Group B (cyan neon) -->\n'
                    f'          <g id="{tid}-win-b" fill="#00f5ff">\n'
                    f'            <rect x="126" y="380" width="24" height="30" rx="4"/><rect x="82" y="440" width="24" height="30" rx="4"/>\n'
                    f'            <rect x="245" y="245" width="26" height="32" rx="4"/><rect x="195" y="310" width="26" height="32" rx="4"/>\n'
                    f'            <rect x="245" y="375" width="26" height="32" rx="4"/><rect x="362" y="440" width="24" height="28" rx="4"/>\n'
                    f'            <rect x="320" y="505" width="24" height="28" rx="4"/>\n'
                    f'          </g>\n'
                    f'        </g>\n'
                    f'        <!-- Animated Swaying Trees -->\n'
                    f'        <g id="{tid}-trees-l" filter="url(#sticker{idx})" stroke="#ffffff" stroke-width="6" stroke-linejoin="round">\n'
                    f'          <rect x="435" y="695" width="20" height="85" fill="#7f4f24"/>\n'
                    f'          <circle cx="445" cy="655" r="54" fill="#2d6a4f"/><circle cx="412" cy="680" r="38" fill="#40916c"/><circle cx="478" cy="680" r="38" fill="#52b788"/>\n'
                    f'          <rect x="528" y="720" width="16" height="65" fill="#7f4f24"/><polygon points="536,580 486,725 586,725" fill="#1b4332"/>\n'
                    f'        </g>\n'
                    f'        <g id="{tid}-trees-r" filter="url(#sticker{idx})" stroke="#ffffff" stroke-width="6" stroke-linejoin="round">\n'
                    f'          <rect x="1695" y="675" width="20" height="90" fill="#7f4f24"/>\n'
                    f'          <circle cx="1705" cy="630" r="56" fill="#2d6a4f"/><circle cx="1665" cy="660" r="40" fill="#40916c"/><circle cx="1745" cy="660" r="40" fill="#74c69d"/>\n'
                    f'          <rect x="1798" y="705" width="16" height="70" fill="#7f4f24"/><polygon points="1806,555 1756,710 1856,710" fill="#1b4332"/>\n'
                    f'        </g>\n'
                    f'        <!-- Anime-Style Expressive Travelers (white sticker outline, hair, sunglasses, waving) -->\n'
                    f'        <g transform="translate(555,585)">\n'
                    f'          <g id="{tid}-anime-1" filter="url(#sticker{idx})">\n'
                    f'            <path d="M12,95 L-4,155 L22,165 L35,105 Z" fill="#1d3557" stroke="#ffffff" stroke-width="6"/>\n'
                    f'            <rect x="30" y="168" width="20" height="68" rx="8" fill="#1e293b" stroke="#ffffff" stroke-width="5"/>\n'
                    f'            <rect x="58" y="168" width="20" height="68" rx="8" fill="#1e293b" stroke="#ffffff" stroke-width="5"/>\n'
                    f'            <path d="M22,88 Q54,76 86,88 L94,172 L16,172 Z" fill="#ff006e" stroke="#ffffff" stroke-width="7" stroke-linejoin="round"/>\n'
                    f'            <path d="M26,104 L-12,56" stroke="#ff006e" stroke-width="18" stroke-linecap="round"/><path d="M26,104 L-12,56" stroke="#ffffff" stroke-width="4" stroke-linecap="round" opacity="0.35"/>\n'
                    f'            <circle cx="-14" cy="52" r="11" fill="#ffcdb2" stroke="#ffffff" stroke-width="4"/>\n'
                    f'            <circle cx="54" cy="48" r="32" fill="#ffcdb2" stroke="#ffffff" stroke-width="6"/>\n'
                    f'            <path d="M22,42 Q26,8 56,10 Q86,12 88,44 Q74,26 54,28 Q34,26 22,42 Z" fill="#111827" stroke="#ffffff" stroke-width="4"/>\n'
                    f'            <rect x="32" y="40" width="18" height="11" rx="4" fill="#0f172a"/><rect x="56" y="40" width="18" height="11" rx="4" fill="#0f172a"/>\n'
                    f'            <line x1="50" y1="45" x2="56" y2="45" stroke="#0f172a" stroke-width="3"/>\n'
                    f'            <path d="M44,62 Q54,71 65,62" fill="none" stroke="#9b2226" stroke-width="3.5" stroke-linecap="round"/>\n'
                    f'          </g>\n'
                    f'        </g>\n'
                    f'        <g transform="translate(1310,595)">\n'
                    f'          <g id="{tid}-anime-2" filter="url(#sticker{idx})">\n'
                    f'            <rect x="30" y="168" width="20" height="68" rx="8" fill="#0f172a" stroke="#ffffff" stroke-width="5"/>\n'
                    f'            <rect x="58" y="168" width="20" height="68" rx="8" fill="#0f172a" stroke="#ffffff" stroke-width="5"/>\n'
                    f'            <path d="M20,88 Q54,74 88,88 L96,172 L14,172 Z" fill="#00b4d8" stroke="#ffffff" stroke-width="7" stroke-linejoin="round"/>\n'
                    f'            <path d="M84,104 L120,54" stroke="#00b4d8" stroke-width="18" stroke-linecap="round"/>\n'
                    f'            <circle cx="122" cy="50" r="11" fill="#ffcdb2" stroke="#ffffff" stroke-width="4"/>\n'
                    f'            <circle cx="54" cy="48" r="32" fill="#ffcdb2" stroke="#ffffff" stroke-width="6"/>\n'
                    f'            <path d="M18,52 Q18,6 54,8 Q90,6 90,52 Q76,24 54,26 Q32,24 18,52 Z" fill="#3a0ca3" stroke="#ffffff" stroke-width="4"/>\n'
                    f'            <ellipse cx="42" cy="48" rx="5.5" ry="7" fill="#111827"/><ellipse cx="66" cy="48" rx="5.5" ry="7" fill="#111827"/>\n'
                    f'            <circle cx="40" cy="45" r="2" fill="#ffffff"/><circle cx="64" cy="45" r="2" fill="#ffffff"/>\n'
                    f'            <path d="M45,63 Q54,72 64,63" fill="none" stroke="#9b2226" stroke-width="3.5" stroke-linecap="round"/>\n'
                    f'          </g>\n'
                    f'        </g>\n'
                    f'        <!-- Dashed Highway Route across India -->\n'
                    f'        <path d="M-80,610 Q480,460 960,560 T2000,520" fill="none" stroke="#ffffff" stroke-width="24" stroke-linecap="round" opacity="0.48"/>\n'
                    f'        <path d="M-80,610 Q480,460 960,560 T2000,520" fill="none" stroke="#ff006e" stroke-width="14" stroke-dasharray="36 22" stroke-linecap="round"/>\n'
                    f'        <g filter="url(#sticker{idx})">\n'
                    f'          <circle cx="775" cy="525" r="18" fill="#ff006e" stroke="#ffffff" stroke-width="6"/>\n'
                    f'          <circle cx="1155" cy="565" r="18" fill="#00e5ff" stroke="#ffffff" stroke-width="6"/>\n'
                    f'        </g>\n'
                    f'      </svg>\n'
                    f'      <!-- Popping 3D-Sticker Yellow SUV with Headlight Glow -->\n'
                    f'      <div id="{tid}-car" class="map-car-wrap">\n'
                    f'        <svg viewBox="0 0 280 140" width="320" height="160">\n'
                    f'          <g{car_flip}>\n'
                    f'            <ellipse cx="128" cy="122" rx="102" ry="12" fill="rgba(0,0,0,0.45)"/>\n'
                    f'            <polygon points="222,72 278,52 278,98 222,88" fill="#fff3b0" opacity="0.55"/>\n'
                    f'            <path d="M26,84 L40,44 Q50,30 72,30 L152,30 Q172,30 188,50 L224,62 Q238,66 238,84 L238,102 L18,102 Z" fill="url(#carG{idx})" stroke="#ffffff" stroke-width="8" stroke-linejoin="round"/>\n'
                    f'            <path d="M64,40 L146,40 L172,62 L52,62 Z" fill="#023047" stroke="#ffffff" stroke-width="3"/>\n'
                    f'            <circle cx="226" cy="76" r="8" fill="#ffffff"/>\n'
                    f'            <circle cx="68" cy="104" r="20" fill="#111827" stroke="#ffffff" stroke-width="6"/><circle cx="68" cy="104" r="8" fill="#94a3b8"/>\n'
                    f'            <circle cx="190" cy="104" r="20" fill="#111827" stroke="#ffffff" stroke-width="6"/><circle cx="190" cy="104" r="8" fill="#94a3b8"/>\n'
                    f'          </g>\n'
                    f'        </svg>\n'
                    f'      </div>\n'
                    f'    </div>\n'
                    f'  </div>'
                )
                car_from_x = 840 if rtl else -840
                car_to_x = -840 if rtl else 840
                tweens_js.append(
                    f'  tl.fromTo("#{tid}-curtain", {{ x: {from_x} }}, {{ x: 0, duration: 0.25, ease: "power2.out" }}, {t_start});\n'
                    f'  tl.fromTo("#{tid}-welcome", {{ scale: 0.35, opacity: 0.0, y: -24 }}, {{ scale: 1.10, opacity: 1.0, y: 0, duration: 0.55, ease: "back.out(2.1)" }}, {round(t_start + 0.14, 2)});\n'
                    f'  tl.fromTo("#{tid}-sun", {{ y: 165, scale: 0.65 }}, {{ y: 0, scale: 1.04, duration: 0.90, ease: "back.out(1.6)" }}, {round(t_start + 0.12, 2)});\n'
                    f'  tl.to("#{tid}-sun-rays", {{ rotation: 40, transformOrigin: "center center", duration: 1.15, ease: "none" }}, {round(t_start + 0.10, 2)});\n'
                    f'  tl.to("#{tid}-river-1, #{tid}-river-2, #{tid}-river-3", {{ strokeDashoffset: -120, duration: 1.15, ease: "none" }}, {round(t_start + 0.08, 2)});\n'
                    f'  tl.fromTo("#{tid}-win-a", {{ opacity: 0.25 }}, {{ opacity: 1.0, duration: 0.35, repeat: 2, yoyo: true, ease: "sine.inOut" }}, {round(t_start + 0.10, 2)});\n'
                    f'  tl.fromTo("#{tid}-win-b", {{ opacity: 1.0 }}, {{ opacity: 0.30, duration: 0.35, repeat: 2, yoyo: true, ease: "sine.inOut" }}, {round(t_start + 0.10, 2)});\n'
                    f'  tl.fromTo("#{tid}-beacon", {{ scale: 0.6, opacity: 0.4 }}, {{ scale: 1.5, opacity: 1.0, duration: 0.30, repeat: 3, yoyo: true }}, {round(t_start + 0.08, 2)});\n'
                    f'  tl.to("#{tid}-trees-l, #{tid}-trees-r", {{ rotation: 3.5, transformOrigin: "bottom center", duration: 0.45, repeat: 1, yoyo: true, ease: "sine.inOut" }}, {round(t_start + 0.15, 2)});\n'
                    f'  tl.fromTo("#{tid}-anime-1, #{tid}-anime-2", {{ y: 38, scale: 0.85 }}, {{ y: -8, scale: 1.06, duration: 0.50, repeat: 1, yoyo: true, ease: "back.out(1.7)" }}, {round(t_start + 0.15, 2)});\n'
                    f'  tl.fromTo("#{tid}-car", {{ x: {car_from_x}, y: 26, scale: 0.65 }}, {{ x: {car_to_x}, y: -18, scale: 1.16, duration: 1.10, ease: "back.out(1.3)" }}, {round(t_start + 0.10, 2)});\n'
                    f'  tl.to("#{tid}-curtain", {{ x: {to_x}, duration: 0.25, ease: "power2.in" }}, {round(t_start + 1.05, 2)});'
                )
        is_port_vid = v["aspect"] == "portrait"

        if is_shorts:
            vid_cls = "port-vid" if is_port_vid else "land-vid"
        else:
            vid_cls = "port-vid" if is_port_vid else "bg-vid"

        if not is_shorts and is_port_vid:
            beats_html.append(
                f'  <div id="b{idx+1}-bg" class="clip" data-start="{start}" data-duration="{dur}" data-track-kind="graphics"><div class="rich-bg"></div></div>'
            )

        beats_html.append(
            f'  <video id="vid-{idx+1:02d}" class="clip {vid_cls}" data-start="{start}" data-duration="{vis_dur}" src="assets/videos/{v["file"]}" muted playsinline preload="auto"></video>'
        )

        layer_items: list[str] = ['    <div class="color-wash"></div>']
        # 3-Layer Depth: Traveling car & road-trip props passing BEHIND the foreground character (L->R & R->L)
        bg_car_svg = '<svg viewBox="0 0 220 110" width="190" height="95"><path d="M24,68 L36,36 Q44,24 62,24 L132,24 Q148,24 162,40 L194,50 Q208,54 208,68 L208,82 L18,82 Z" fill="#ffbe0b" stroke="#ffffff" stroke-width="5"/><path d="M56,32 L126,32 L148,50 L46,50 Z" fill="#023047"/><circle cx="58" cy="84" r="16" fill="#111827" stroke="#ffffff" stroke-width="5"/><circle cx="164" cy="84" r="16" fill="#111827" stroke="#ffffff" stroke-width="5"/></svg>'
        bg_props = [
            (bg_car_svg, int(h * 0.62), True),
            ('<span style="font-size:92px;">🧳</span>', int(h * 0.24), False),
            ('<span style="font-size:84px;">📸</span>', int(h * 0.42), True),
            ('<span style="font-size:84px;">🧭</span>', int(h * 0.74), False),
        ]
        for p_idx, (p_html, p_top, ltr) in enumerate(bg_props):
            pid = f"b{idx+1}-prop-{p_idx}"
            sx = -260 if ltr else w + 260
            ex = w + 260 if ltr else -260
            rot = 12 if ltr else -12
            layer_items.append(f'    <div id="{pid}" class="bg-travel-prop" style="top:{p_top}px; left:0px;">{p_html}</div>')
            tweens_js.append(
                f'  tl.fromTo("#{pid}", {{ x: {sx}, rotation: {-rot} }}, {{ x: {ex}, rotation: {rot}, duration: {round(vis_dur, 2)}, ease: "none" }}, {start});'
            )

        beat_photos = buckets[idx]
        card_ids: list[str] = []
        face_boxes = (
            _detect_video_face_boxes(video_dir / v["file"], w, h)
            if (video_dir is not None and not is_shorts and not is_port_vid)
            else []
        )
        safe_rects = (
            _pick_face_safe_card_rects(len(beat_photos), w, h, face_boxes)
            if (not is_shorts and not is_port_vid)
            else []
        )

        for j, pf in enumerate(beat_photos):
            cid = f"p{p_counter:02d}"
            p_counter += 1
            card_ids.append(f"#{cid}")
            if is_shorts:
                cols = min(4, max(1, len(beat_photos)))
                row = j // cols
                col = j % cols
                cw = int((1000 - (cols - 1) * 16) / cols)
                ch = int(cw * 1.25)
                cx = 40 + col * (cw + 16)
                cy = 120 + row * (ch + 16)
            else:
                if is_port_vid:
                    cols = 2
                    row = j // cols
                    col = j % cols
                    cw, ch = 500, 360
                    cx = 720 + col * 540
                    cy = 90 + row * 400
                else:
                    cx, cy, cw, ch = safe_rects[j]
            layer_items.append(
                f'    <div id="{cid}" class="photo-card" style="left:{cx}px; top:{cy}px; width:{cw}px; height:{ch}px;"><img src="assets/photos/{pf}" alt="{cid}" /></div>'
            )

        if cutout_files and not is_last:
            cut_f = cutout_files[idx % len(cutout_files)]
            cut_id = f"cut-{idx+1:02d}"
            if is_shorts:
                layer_items.append(
                    f'    <div id="{cut_id}" class="fg-cutout" style="right:16px; bottom:210px; width:440px; height:500px;"><img src="assets/cutouts/{cut_f}" alt="cutout" /></div>'
                )
            else:
                # Place foreground cutout away from main background face
                cut_side = "right:30px;"
                if face_boxes:
                    mf = max(face_boxes, key=lambda b: b[2] * b[3])
                    if (mf[0] + mf[2] / 2.0) > w * 0.55 and (mf[1] + mf[3]) > h * 0.45:
                        cut_side = "left:30px;"
                layer_items.append(
                    f'    <div id="{cut_id}" class="fg-cutout" style="{cut_side} bottom:0px; width:400px; height:460px;"><img src="assets/cutouts/{cut_f}" alt="cutout" /></div>'
                )
            tweens_js.append(
                f'  tl.from("#{cut_id}", {{ y: 140, scale: 0.85, opacity: 0, duration: 0.45, ease: "back.out(1.4)" }}, {round(start + 0.18, 2)});'
            )

        pill_left = 720 if (not is_shorts and is_port_vid) else (44 if is_shorts else 70)
        pill_bottom = 185 if is_shorts else 58
        layer_items.append(
            f'    <div class="banner-pill" style="left:{pill_left}px; bottom:{pill_bottom}px;">{banners[idx % len(banners)]}</div>'
        )

        beats_html.append(
            f'  <div id="b{idx+1}-layer" class="clip" data-start="{start}" data-duration="{vis_dur}" data-track-kind="graphics" data-layout-allow-overlap="true">\n'
            + "\n".join(layer_items)
            + "\n  </div>"
        )
        if card_ids:
            tweens_js.append(
                f'  tl.from("{", ".join(card_ids)}", {{ scale: 0.65, y: 50, opacity: 0, rotation: -4, duration: 0.38, stagger: 0.12, ease: "back.out(1.6)" }}, {round(start + 0.08, 2)});'
            )

    fin_c1 = cutout_files[0] if cutout_files else ""
    fin_c2 = cutout_files[1] if len(cutout_files) > 1 else fin_c1
    fin_cut_html = ""
    if fin_c1:
        b_px = 120 if is_shorts else 0
        fin_cut_html += f'    <div id="fin-c1" class="fg-cutout" style="left:20px; bottom:{b_px}px; width:440px; height:380px;"><img src="assets/cutouts/{fin_c1}" alt="c1" /></div>\n'
    if fin_c2:
        b_px = 120 if is_shorts else 0
        fin_cut_html += f'    <div id="fin-c2" class="fg-cutout" style="right:20px; bottom:{b_px}px; width:380px; height:430px;"><img src="assets/cutouts/{fin_c2}" alt="c2" /></div>\n'

    audio_tag = (
        f'  <audio id="bgm-main" class="clip" data-start="0" data-duration="{total_dur_sec}" src="assets/audio/bgm.mp3" data-volume="0.95" data-fade-out="1.2"></audio>'
        if has_audio
        else ""
    )

    land_css = (
        """  video.land-vid { position: absolute; left: 40px; top: 560px; width: 1000px; height: 562px; border-radius: 24px; border: 6px solid #ffd166; box-shadow: 0 22px 60px rgba(0,0,0,0.8); object-fit: cover; background: #000; }
  video.port-vid { position: absolute; inset: 0; width: 1080px; height: 1920px; object-fit: cover; background: #000; }"""
        if is_shorts
        else """  video.bg-vid { position: absolute; inset: 0; width: 1920px; height: 1080px; object-fit: cover; }
  video.port-vid { position: absolute; left: 90px; top: 70px; width: 560px; height: 940px; border-radius: 28px; border: 8px solid #ffd166; box-shadow: 0 24px 70px rgba(0,0,0,0.75); object-fit: cover; background: #000; }"""
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width={w}, height={h}" />
<title>Full On Throttle — 30s Dynamic Vlog Intro</title>
<script src="https://cdn.jsdelivr.net/npm/gsap@3.12.5/dist/gsap.min.js"></script>
<style>
  @font-face {{
    font-family: "ImpactLocal";
    src: url("assets/fonts/Impact.ttf") format("truetype");
    font-weight: 400;
    font-style: normal;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{ width: {w}px; height: {h}px; overflow: hidden; background: #070913; font-family: "ImpactLocal", "Arial Black", sans-serif; }}
  #scene {{ position: relative; width: {w}px; height: {h}px; overflow: hidden; background: radial-gradient(circle at 30% 30%, #162447 0%, #0b1020 55%, #05070e 100%); }}
  .clip {{ position: absolute; inset: 0; }}
  .rich-bg {{ position: absolute; inset: 0; background: radial-gradient(circle at 20% 25%, rgba(255,179,0,0.35), transparent 48%), radial-gradient(circle at 80% 70%, rgba(0,229,255,0.28), transparent 52%), linear-gradient(135deg, #0c142c 0%, #1a0f2e 50%, #0a1f24 100%); }}
{land_css}
  .color-wash {{ position: absolute; inset: 0; background: linear-gradient(180deg, rgba(8,12,26,0.30) 0%, rgba(8,12,26,0.06) 45%, rgba(8,12,26,0.58) 100%); pointer-events: none; }}
  .photo-card {{ position: absolute; z-index: 14; background: #ffffff; padding: 10px 10px 20px 10px; border-radius: 12px; box-shadow: 0 18px 42px rgba(0,0,0,0.7), 0 0 0 2.5px rgba(255,209,102,0.75); overflow: hidden; }}
  .photo-card img {{ width: 100%; height: 100%; object-fit: cover; border-radius: 6px; display: block; }}
  .bg-travel-prop {{ position: absolute; z-index: 6; pointer-events: none; filter: drop-shadow(0 10px 20px rgba(0,0,0,0.65)); }}
  .fg-cutout {{ position: absolute; z-index: 22; pointer-events: none; filter: drop-shadow(0 16px 30px rgba(0,0,0,0.8)) drop-shadow(0 0 16px rgba(255,196,0,0.35)); }}
  .fg-cutout img {{ width: 100%; height: 100%; object-fit: contain; display: block; }}
  .banner-pill {{ position: absolute; padding: 14px 32px; border-radius: 999px; background: linear-gradient(90deg, #ff6b00 0%, #ffbe0b 55%, #00e5ff 100%); border: 4px solid #ffffff; box-shadow: 0 14px 32px rgba(0,0,0,0.78); color: #090d1a; font-size: {"30px" if is_shorts else "38px"}; letter-spacing: 1.5px; text-transform: uppercase; }}
  .finale-bg {{ position: absolute; inset: 0; background: radial-gradient(circle at 50% 45%, #ffb703 0%, #fb8500 38%, #023047 92%); }}
  .comic-rays {{ position: absolute; left: 50%; top: 50%; width: 2600px; height: 2600px; margin-left: -1300px; margin-top: -1300px; background: repeating-conic-gradient(from 0deg, rgba(255,255,255,0.16) 0deg 10deg, rgba(0,0,0,0.08) 10deg 20deg); }}
  .finale-card {{ position: absolute; left: 50%; top: {"38%" if is_shorts else "50%"}; transform: translate(-50%, -50%); width: {"940px" if is_shorts else "1460px"}; padding: 48px 50px; border-radius: 34px; background: rgba(9,14,32,0.93); border: 7px solid #ffd166; box-shadow: 0 28px 80px rgba(0,0,0,0.85); text-align: center; }}
  .finale-kicker {{ font-size: {"30px" if is_shorts else "36px"}; color: #00e5ff; letter-spacing: 3px; margin-bottom: 14px; }}
  .finale-main {{ font-size: {"66px" if is_shorts else "82px"}; line-height: 1.06; color: #ffd166; text-shadow: 4px 4px 0 #ff006e, 7px 7px 0 #000; letter-spacing: 2px; margin-bottom: 22px; }}
  .finale-sub {{ display: inline-block; padding: 12px 34px; border-radius: 999px; background: linear-gradient(90deg, #ff006e, #ffbe0b); color: #090d1a; font-size: {"32px" if is_shorts else "38px"}; border: 4px solid #ffffff; margin-bottom: 20px; }}
  .finale-topics {{ font-size: {"25px" if is_shorts else "32px"}; color: #ffffff; letter-spacing: 2px; }}
  .map-wipe-layer {{ z-index: 40; pointer-events: none; overflow: hidden; }}
  .map-wipe-curtain {{ position: absolute; inset: 0; box-shadow: 0 0 60px rgba(0,229,255,0.65); border-left: 8px solid #ffd166; border-right: 8px solid #00e5ff; }}
  .splash-wipe-curtain {{ position: absolute; inset: 0; }}
  .map-car-wrap {{ position: absolute; left: 50%; top: 50%; transform: translate(-50%, -50%); filter: drop-shadow(0 14px 24px rgba(0,0,0,0.65)); }}
</style>
</head>
<body>
<div id="scene" data-composition-id="{comp_id}" data-duration="{total_dur_sec}" data-width="{w}" data-height="{h}" data-fps="30" data-layout-allow-overlap="true">
  <div class="rich-bg"></div>
{audio_tag}
{chr(10).join(beats_html)}
{chr(10).join(trans_html)}
  <div id="finale-layer" class="clip" data-start="{round(total_dur_sec - 3.2, 2)}" data-duration="3.2" data-track-kind="graphics" data-layout-allow-overlap="true">
    <div class="finale-bg"></div>
    <div id="comic-rays" class="comic-rays"></div>
    <div id="finale-card" class="finale-card">
      <div class="finale-kicker">ROAD TRIPS • MILES • TRAVEL</div>
      <div class="finale-main">SUBSCRIBE TO FULL ON THROTTLE</div>
      <div class="finale-sub">YOUTUBE &nbsp;•&nbsp; INSTAGRAM</div>
      <div class="finale-topics">ROAD TRIPS • MILES • TRAVEL • HOTEL REVIEWS • PLACES</div>
    </div>
{fin_cut_html}
  </div>
</div>
<script>
  window.__timelines = window.__timelines || {{}};
  const tl = gsap.timeline({{ paused: true }});
{chr(10).join(tweens_js)}
  tl.to("#comic-rays", {{ rotation: 28, duration: 3.2, ease: "none" }}, {round(total_dur_sec - 3.2, 2)});
  tl.from("#finale-card", {{ scale: 0.65, opacity: 0, duration: 0.45, ease: "back.out(1.7)" }}, {round(total_dur_sec - 3.15, 2)});
  tl.set({{}}, {{}}, {total_dur_sec});
  window.__timelines["{comp_id}"] = tl;
</script>
</body>
</html>
"""


def build_hyperframes_mashup_30s(
    media_files: Optional[list[str]] = None,
    raw_clips: Optional[list[str]] = None,
    output_path: Optional[str] = None,
    aspect_ratio: str = "16:9",
    target_duration: float = 30.0,
    progress_callback: Optional[Callable[[int, str], None]] = None,
) -> dict:
    """
    Build a 30s HyperFrames Pop-Art Mashup Intro strictly from RAW_INPUT_DIR
    (current vlog's raw clips + photos) and Werq.mp3.
    """
    if not HYPERFRAMES_CLI.exists() or not shutil.which("node"):
        return {"status": "error", "message": "HyperFrames CLI or Node.js unavailable"}

    vid_paths, photo_paths = _collect_current_vlog_media(media_files or raw_clips)
    if not vid_paths:
        return {"status": "error", "message": f"No raw video clips found in {RAW_INPUT_DIR}"}

    is_shorts = str(aspect_ratio).strip() == "9:16"
    work_dir = FINAL_EXPORT_DIR / "INTRO_30S" / ("hf_auto_shorts" if is_shorts else "hf_auto_master")
    if work_dir.exists():
        shutil.rmtree(work_dir, ignore_errors=True)

    # Init HyperFrames project
    subprocess.run(
        ["node", str(HYPERFRAMES_CLI), "init", str(work_dir), "--skip-skills", "--skill=hyperframes"],
        check=True, timeout=120, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    assets = work_dir / "assets"
    for sub in ("photos", "videos", "cutouts", "audio", "fonts"):
        (assets / sub).mkdir(parents=True, exist_ok=True)

    # Copy local Impact.ttf
    for fc in IMPACT_FONT_CANDIDATES:
        if fc.exists():
            shutil.copy2(fc, assets / "fonts" / "Impact.ttf")
            break

    # Copy safe YouTube Audio Library music track (no Content ID claims)
    music_src = _pick_music_file()
    has_audio = False
    if music_src and music_src.exists():
        shutil.copy2(music_src, assets / "audio" / "bgm.mp3")
        has_audio = True

    # Convert up to 34 current vlog photos (upright + vibrant color boost)
    chosen_photos = photo_paths[:34]
    photo_files: list[str] = []
    photo_scores: list[tuple[float, str]] = []
    for idx, p in enumerate(chosen_photos, 1):
        try:
            im = ImageOps.exif_transpose(Image.open(p)).convert("RGB")
            im.thumbnail((1440, 1440), Image.Resampling.LANCZOS)
            im = ImageEnhance.Color(im).enhance(1.22)
            im = ImageEnhance.Contrast(im).enhance(1.10)
            im = ImageEnhance.Sharpness(im).enhance(1.08)
            out_name = f"photo_{idx:02d}.jpg"
            im.save(assets / "photos" / out_name, quality=90)
            photo_files.append(out_name)
            hsv = cv2.cvtColor(np.array(im), cv2.COLOR_RGB2HSV)
            photo_scores.append((float(hsv[:, :, 1].mean()), out_name))
        except Exception:
            continue

    # Generate up to 5 foreground cutouts from top vibrant photos
    photo_scores.sort(reverse=True)
    cutout_files: list[str] = []
    for idx, (_, pf) in enumerate(photo_scores[:5], 1):
        if progress_callback:
            progress_callback(10 + idx * 4, f"Cutout {idx}/5: {pf}")
        dst = assets / "cutouts" / f"cutout_{idx:02d}.png"
        if _make_sticker_cutout(assets / "photos" / pf, dst):
            cutout_files.append(dst.name)

    # Score & pick top 8 clips in parallel across 8 threads
    scored_vids = []
    workers = min(8, max(2, os.cpu_count() or 8))
    total_vids = len(vid_paths)
    with ThreadPoolExecutor(max_workers=workers) as ex:
        fut_map = {ex.submit(_find_best_window, vp, 3.75): vp for vp in vid_paths}
        done_cnt = 0
        for fut in as_completed(fut_map):
            vp = fut_map[fut]
            done_cnt += 1
            try:
                best_s, tot_d, sc = fut.result()
                if tot_d >= 0.8:
                    scored_vids.append((sc, vp, best_s, tot_d))
                if progress_callback and (total_vids <= 20 or done_cnt % 3 == 0 or done_cnt == total_vids):
                    progress_callback(30 + int((done_cnt / max(1, total_vids)) * 40), f"Scored {done_cnt}/{total_vids}: {vp.name}")
                if done_cnt % 10 == 0 or done_cnt == total_vids:
                    print(f"[Stage 11 Mashup] Scored {done_cnt}/{total_vids} clips ({vp.name})", flush=True)
            except Exception:
                pass
    scored_vids.sort(key=lambda x: x[0], reverse=True)
    if not scored_vids:
        return {"status": "error", "message": "No usable raw video clips >= 0.8s"}

    selected = scored_vids[:8]
    # Expand/cycle up to 8 beats if fewer than 8 clips so photo buckets stay <= 5/beat and clips never freeze
    beat_sources = [selected[i % len(selected)] for i in range(max(len(selected), 8))]
    n_sel = len(beat_sources)
    base_dur = round(target_duration / n_sel, 2)
    video_items: list[dict] = []
    remaining = target_duration
    for idx, (_, vp, best_s, tot_d) in enumerate(beat_sources, 1):
        want_dur = round(remaining if idx == n_sel else base_dur, 2)
        dur = round(min(want_dur, tot_d), 2)
        # If last beat still needs time beyond a single short clip, split into extra cycled beat instead of freezing
        if idx == n_sel and dur < remaining - 0.1 and tot_d >= 0.8:
            pass
        remaining = round(max(0.0, remaining - dur), 2)
        start = round(min(best_s, max(0.0, tot_d - dur)), 2)
        out_name = f"v{idx:02d}.mp4"
        dst_v = assets / "videos" / out_name
        subprocess.run(
            [
                FFMPEG_PATH, "-y", "-ss", str(start), "-t", str(dur), "-i", str(vp),
                "-an", "-r", "30",
                "-vf", "scale='if(gte(iw,ih),min(1280,iw),-2)':'if(gte(iw,ih),-2,min(1080,ih))',eq=saturation=1.20:contrast=1.07",
                "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
                str(dst_v),
            ],
            check=True, timeout=120, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        cap = cv2.VideoCapture(str(dst_v))
        vw = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 1280)
        vh = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 720)
        cap.release()
        video_items.append({
            "file": out_name,
            "dur": dur,
            "aspect": "landscape" if vw >= vh else "portrait",
        })
    # If total clip duration was still < target_duration (very short 1-2s clips), append cycled beats up to 30.0s
    extra_idx = len(video_items) + 1
    while remaining > 0.25 and extra_idx <= 20:
        _, vp, best_s, tot_d = beat_sources[(extra_idx - 1) % len(beat_sources)]
        dur = round(min(remaining, tot_d), 2)
        if dur < 0.25:
            break
        remaining = round(max(0.0, remaining - dur), 2)
        start = round(min(best_s, max(0.0, tot_d - dur)), 2)
        out_name = f"v{extra_idx:02d}.mp4"
        dst_v = assets / "videos" / out_name
        subprocess.run(
            [
                FFMPEG_PATH, "-y", "-ss", str(start), "-t", str(dur), "-i", str(vp),
                "-an", "-r", "30",
                "-vf", "scale='if(gte(iw,ih),min(1280,iw),-2)':'if(gte(iw,ih),-2,min(1080,ih))',eq=saturation=1.20:contrast=1.07",
                "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
                str(dst_v),
            ],
            check=True, timeout=120, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        cap = cv2.VideoCapture(str(dst_v))
        vw = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 1280)
        vh = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 720)
        cap.release()
        video_items.append({
            "file": out_name,
            "dur": dur,
            "aspect": "landscape" if vw >= vh else "portrait",
        })
        extra_idx += 1

    html_str = _build_mashup_html(is_shorts, video_items, photo_files, cutout_files, has_audio, video_dir=assets / "videos")
    (work_dir / "index.html").write_text(html_str, encoding="utf-8")

    out_mp4 = Path(output_path) if output_path else (FINAL_EXPORT_DIR / ("JOURNEY_HIGHLIGHT_30S_SHORTS.mp4" if is_shorts else "JOURNEY_HIGHLIGHT_30S.mp4"))
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    subprocess.run(
        ["node", str(HYPERFRAMES_CLI), "render", "-o", str(out_mp4)],
        cwd=str(work_dir),
        check=True,
        timeout=3600,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    beats = [{
        "path": str(out_mp4),
        "name": out_mp4.name,
        "track": "V1",
        "in_point": 0.0,
        "out_point": target_duration,
        "start": 0.0,
        "end": target_duration,
        "duration": target_duration,
        "speed": 100,
        "muted": False,
        "is_intro_30s": True,
        "role": "HyperFrames 30s Pop-Art Mashup Intro",
    }]
    return {
        "status": "ok",
        "mp4_path": str(out_mp4),
        "total_duration": target_duration,
        "beat_count": len(beats),
        "beats": beats,
        "music_track": music_src.name if music_src else "Silent_Partner_-_Open_Highway.mp3",
    }
