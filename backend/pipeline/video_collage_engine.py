"""
Advanced Video Collage Engine - 20 Distinct Layout Styles with Vlogger-Center Protection
ANIRBAN AUTOMATIONS - AUTO VIDEO EDITOR

Features:
- All 20 multi-clip video collage layouts (Split-Screen, Uniform Grid, Bento, PiP, Scrapbook,
  Filmstrip, Dynamic Split, Horizontal Stack, 3-Col Triptych, Diagonal Split, Bubble Inset,
  Spotlight Focus, Masonry, L-Shape, Quadrant + Hub, Stacked Cards, Accordion Strips,
  Geometric/Hex, Mirror Symmetry, Timeline Reel).
- Vlogger-Center & Face Saliency Protection: detects speaker face center via OpenCV Haar
  Cascade across sampled frames (defaulting to centered upper-middle 0.50, 0.42) so the
  vlogger is ALWAYS kept centered and NEVER cut off in any tile or mask.
- Streams composited frames directly to FFmpeg H.264 (YUV420P, 30fps CFR, 48kHz stereo AAC).
"""

import os
import math
import subprocess
from pathlib import Path
import numpy as np
import cv2

from backend.config import FFMPEG_PATH, FINAL_EXPORT_DIR

VIDEO_COLLAGE_STYLES_CATALOG = {
    1:  {"id": 1,  "name": "Split-Screen",      "desc": "2-3 side-by-side",    "clips": (2, 3)},
    2:  {"id": 2,  "name": "Uniform Grid",      "desc": "2x2 / 3x3 tiles",     "clips": (4, 9)},
    3:  {"id": 3,  "name": "Bento Grid",        "desc": "Hero + small clips",  "clips": (3, 4)},
    4:  {"id": 4,  "name": "Picture-in-Picture","desc": "Main + corner inset", "clips": (2, 2)},
    5:  {"id": 5,  "name": "Scrapbook",         "desc": "Tilted Polaroids",    "clips": (2, 3)},
    6:  {"id": 6,  "name": "Filmstrip",         "desc": "Scrolling reel",      "clips": (3, 5)},
    7:  {"id": 7,  "name": "Dynamic Split",     "desc": "Moving dividers",     "clips": (2, 2)},
    8:  {"id": 8,  "name": "Horizontal Stack",  "desc": "Top/bottom bars",     "clips": (3, 3)},
    9:  {"id": 9,  "name": "3-Col Triptych",    "desc": "3 vertical panels",   "clips": (3, 3)},
    10: {"id": 10, "name": "Diagonal Split",    "desc": "Angled action cut",   "clips": (2, 2)},
    11: {"id": 11, "name": "Bubble Inset",      "desc": "Circular facecam",    "clips": (2, 2)},
    12: {"id": 12, "name": "Spotlight Focus",   "desc": "Center hero + blur",  "clips": (1, 2)},
    13: {"id": 13, "name": "Masonry",           "desc": "Staggered heights",   "clips": (4, 6)},
    14: {"id": 14, "name": "L-Shape",           "desc": "Stage + sidebar/bar", "clips": (3, 4)},
    15: {"id": 15, "name": "Quadrant + Hub",    "desc": "4 corners + center",  "clips": (4, 5)},
    16: {"id": 16, "name": "Stacked Cards",     "desc": "Layered deck cascade","clips": (3, 3)},
    17: {"id": 17, "name": "Accordion Strips",  "desc": "Active panel expands","clips": (4, 4)},
    18: {"id": 18, "name": "Geometric / Hex",   "desc": "Masked polygon tiles","clips": (3, 3)},
    19: {"id": 19, "name": "Mirror Symmetry",   "desc": "Reflected twin frames","clips": (1, 2)},
    20: {"id": 20, "name": "Timeline Reel",     "desc": "Chapter progress bar","clips": (3, 3)},
}

_V_STYLE_IDX = 0


def get_next_video_collage_style(n_clips: int = 2) -> int:
    global _V_STYLE_IDX
    _V_STYLE_IDX = (_V_STYLE_IDX % 20) + 1
    return _V_STYLE_IDX


def _get_face_cascade():
    cascade_path = os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml")
    if os.path.exists(cascade_path):
        return cv2.CascadeClassifier(cascade_path)
    return None


def detect_vlogger_center(video_path: str) -> tuple[float, float]:
    """
    Samples up to 3 frames from video_path and returns normalized (cx, cy) of the vlogger's
    face/upper-body. Falls back to (0.50, 0.42) so centered vloggers stay centered and heads
    are never cut off.
    """
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return (0.50, 0.42)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    cascade = _get_face_cascade()
    centers_x, centers_y = [], []

    sample_indices = [0] if total <= 3 else [int(total * 0.15), int(total * 0.45), int(total * 0.75)]
    for idx in sample_indices:
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, frame = cap.read()
        if not ok or frame is None:
            continue
        fh, fw = frame.shape[:2]
        if cascade is not None:
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = cascade.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=5, minSize=(40, 40))
            if len(faces) > 0:
                # Pick largest detected face (primary vlogger)
                x, y, w, h = max(faces, key=lambda b: b[2] * b[3])
                centers_x.append((x + w * 0.5) / fw)
                # Bias slightly below top of head so head + shoulders stay framed
                centers_y.append((y + h * 0.55) / fh)
    cap.release()

    if centers_x:
        cx = float(np.median(centers_x))
        cy = float(np.median(centers_y))
        return (max(0.15, min(0.85, cx)), max(0.15, min(0.80, cy)))
    return (0.50, 0.42)


def vlogger_safe_cover_crop(frame: np.ndarray, tw: int, th: int, cx: float = 0.50, cy: float = 0.42, center_y_bias: float = 0.44) -> np.ndarray:
    """
    Resizes frame to cover (tw, th) and crops around (cx, cy) so the vlogger is kept centered
    and never cut off at edges.
    """
    ih, iw = frame.shape[:2]
    if ih <= 0 or iw <= 0:
        return np.zeros((th, tw, 3), dtype=np.uint8)
    scale = max(tw / float(iw), th / float(ih))
    nw = max(tw, int(round(iw * scale)))
    nh = max(th, int(round(ih * scale)))
    resized = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_LINEAR)

    target_x = int(round(cx * nw - tw * 0.5))
    target_y = int(round(cy * nh - th * center_y_bias))
    x0 = max(0, min(nw - tw, target_x))
    y0 = max(0, min(nh - th, target_y))
    return resized[y0:y0 + th, x0:x0 + tw]


def _probe_has_audio(media_path: str) -> bool:
    try:
        res = subprocess.run([FFMPEG_PATH, "-hide_banner", "-i", str(media_path)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return "Audio:" in res.stderr.decode("utf-8", errors="replace")
    except Exception:
        return False


class _ClipReader:
    def __init__(self, path: str, target_fps: float = 30.0, start_offset: float = 0.0, center_override: tuple[float, float] = None):
        self.path = str(path)
        self.cx, self.cy = center_override if center_override is not None else detect_vlogger_center(self.path)
        self.cap = cv2.VideoCapture(self.path)
        self.src_fps = float(self.cap.get(cv2.CAP_PROP_FPS) or 30.0)
        if self.src_fps <= 1.0 or self.src_fps > 120.0:
            self.src_fps = 30.0
        self.total_frames = max(1, int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT) or 1))
        self.target_fps = target_fps
        self.start_offset_frames = int(round(max(0.0, float(start_offset)) * self.src_fps))
        self.last_frame = None
        self.cur_pos = -1

    def get_frame_at_t(self, t_sec: float) -> np.ndarray:
        idx = (self.start_offset_frames + int(round(t_sec * self.src_fps))) % self.total_frames
        if idx == self.cur_pos and self.last_frame is not None:
            return self.last_frame
        if idx < self.cur_pos or idx > self.cur_pos + 3:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ok, frame = self.cap.read()
            self.cur_pos = idx
        else:
            ok, frame = True, self.last_frame
            while self.cur_pos < idx:
                ok, frame = self.cap.read()
                self.cur_pos += 1
                if not ok:
                    break
        if ok and frame is not None:
            self.last_frame = frame
            return frame
        if self.last_frame is not None:
            return self.last_frame
        return np.zeros((720, 1280, 3), dtype=np.uint8)

    def close(self):
        if self.cap is not None:
            self.cap.release()


def _paste_rounded(canvas: np.ndarray, tile: np.ndarray, x: int, y: int, border_color=None, border_w: int = 3):
    th, tw = tile.shape[:2]
    H, W = canvas.shape[:2]
    x1, y1 = max(0, x), max(0, y)
    x2, y2 = min(W, x + tw), min(H, y + th)
    if x2 <= x1 or y2 <= y1:
        return
    canvas[y1:y2, x1:x2] = tile[(y1 - y):(y2 - y), (x1 - x):(x2 - x)]
    if border_color is not None and border_w > 0:
        cv2.rectangle(canvas, (x1, y1), (x2 - 1, y2 - 1), border_color, border_w)


def _paste_masked(canvas: np.ndarray, src_full: np.ndarray, mask_u8: np.ndarray):
    m = mask_u8 > 127
    canvas[m] = src_full[m]


def _paste_polaroid(canvas: np.ndarray, tile: np.ndarray, center_xy: tuple[int, int], angle_deg: float):
    th, tw = tile.shape[:2]
    pad = 14
    card = np.full((th + pad * 2 + 22, tw + pad * 2, 3), (245, 245, 245), dtype=np.uint8)
    card[pad:pad + th, pad:pad + tw] = tile
    ch, cw = card.shape[:2]
    M = cv2.getRotationMatrix2D((cw / 2.0, ch / 2.0), angle_deg, 1.0)
    cos_a, sin_a = abs(M[0, 0]), abs(M[0, 1])
    nw = int(ch * sin_a + cw * cos_a)
    nh = int(ch * cos_a + cw * sin_a)
    M[0, 2] += nw / 2.0 - cw / 2.0
    M[1, 2] += nh / 2.0 - ch / 2.0
    rot_img = cv2.warpAffine(card, M, (nw, nh), borderValue=(0, 0, 0))
    mask = np.full((ch, cw), 255, dtype=np.uint8)
    rot_mask = cv2.warpAffine(mask, M, (nw, nh), borderValue=0)

    H, W = canvas.shape[:2]
    x0 = center_xy[0] - nw // 2
    y0 = center_xy[1] - nh // 2
    x1, y1 = max(0, x0), max(0, y0)
    x2, y2 = min(W, x0 + nw), min(H, y0 + nh)
    if x2 <= x1 or y2 <= y1:
        return
    sub_m = rot_mask[(y1 - y0):(y2 - y0), (x1 - x0):(x2 - x0)] > 127
    roi = canvas[y1:y2, x1:x2]
    sub_img = rot_img[(y1 - y0):(y2 - y0), (x1 - x0):(x2 - x0)]
    roi[sub_m] = sub_img[sub_m]


def _render_frame_for_style(style_id: int, readers: list[_ClipReader], t_sec: float, duration: float, W: int, H: int) -> np.ndarray:
    n = len(readers)
    def get_cropped(idx: int, tw: int, th: int) -> np.ndarray:
        r = readers[idx % n]
        fr = r.get_frame_at_t(t_sec)
        return vlogger_safe_cover_crop(fr, tw, th, r.cx, r.cy)

    canvas = np.full((H, W, 3), (14, 18, 28), dtype=np.uint8)
    gap = max(6, W // 160)
    prog = max(0.0, min(1.0, t_sec / max(0.1, duration)))

    if style_id == 1:  # Split-Screen (2-3 side-by-side)
        cols = 3 if n >= 3 else 2
        cw = (W - gap * (cols + 1)) // cols
        ch = H - gap * 2
        for i in range(cols):
            _paste_rounded(canvas, get_cropped(i, cw, ch), gap + i * (cw + gap), gap, (255, 255, 255), 2)

    elif style_id == 2:  # Uniform Grid (2x2 or 3x3)
        grid = 3 if n >= 5 else 2
        cw = (W - gap * (grid + 1)) // grid
        ch = (H - gap * (grid + 1)) // grid
        for r_i in range(grid):
            for c_i in range(grid):
                idx = r_i * grid + c_i
                _paste_rounded(canvas, get_cropped(idx, cw, ch), gap + c_i * (cw + gap), gap + r_i * (ch + gap), (240, 240, 240), 2)

    elif style_id == 3:  # Bento Grid (Hero left + 2 small right)
        hw = int(W * 0.62) - gap * 2
        sw = W - hw - gap * 3
        sh = (H - gap * 3) // 2
        _paste_rounded(canvas, get_cropped(0, hw, H - gap * 2), gap, gap, (255, 255, 255), 2)
        _paste_rounded(canvas, get_cropped(1, sw, sh), hw + gap * 2, gap, (255, 255, 255), 2)
        _paste_rounded(canvas, get_cropped(2, sw, sh), hw + gap * 2, gap * 2 + sh, (255, 255, 255), 2)

    elif style_id == 4:  # Picture-in-Picture
        canvas[:] = get_cropped(0, W, H)
        pw, ph = int(W * 0.30), int(H * 0.32)
        _paste_rounded(canvas, get_cropped(1, pw, ph), W - pw - 28, H - ph - 28, (255, 255, 255), 4)

    elif style_id == 5:  # Scrapbook (Tilted Polaroids)
        bg = cv2.GaussianBlur(get_cropped(0, W, H), (55, 55), 0)
        canvas[:] = (bg * 0.35).astype(np.uint8)
        pw, ph = int(W * 0.38), int(H * 0.44)
        _paste_polaroid(canvas, get_cropped(0, pw, ph), (int(W * 0.28), int(H * 0.48)), 7.0)
        _paste_polaroid(canvas, get_cropped(1, pw, ph), (int(W * 0.71), int(H * 0.50)), -6.5)
        if n >= 3:
            _paste_polaroid(canvas, get_cropped(2, int(pw * 0.75), int(ph * 0.75)), (int(W * 0.50), int(H * 0.28)), 2.5)

    elif style_id == 6:  # Filmstrip (Scrolling reel)
        canvas[:] = (18, 18, 22)
        strip_y, strip_h = int(H * 0.14), int(H * 0.72)
        tw, th = int(W * 0.34), strip_h - 24
        offset = int(prog * (tw + 20) * 1.5)
        for k in range(5):
            px = 20 + k * (tw + 20) - offset
            if px + tw > 0 and px < W:
                _paste_rounded(canvas, get_cropped(k, tw, th), px, strip_y + 12, (230, 230, 230), 2)
        # Sprocket holes
        for hx in range(16, W, 36):
            cv2.rectangle(canvas, (hx, strip_y - 26), (hx + 18, strip_y - 10), (200, 200, 210), -1)
            cv2.rectangle(canvas, (hx, strip_y + strip_h + 10), (hx + 18, strip_y + strip_h + 26), (200, 200, 210), -1)

    elif style_id == 7:  # Dynamic Split (Moving angled divider)
        canvas[:] = get_cropped(1, W, H)
        left_img = get_cropped(0, W, H)
        shift = int(math.sin(prog * math.pi * 2) * W * 0.08)
        x_top = int(W * 0.54) + shift
        x_bot = int(W * 0.44) + shift
        mask = np.zeros((H, W), dtype=np.uint8)
        pts = np.array([[0, 0], [x_top, 0], [x_bot, H], [0, H]], dtype=np.int32)
        cv2.fillPoly(mask, [pts], 255)
        _paste_masked(canvas, left_img, mask)
        cv2.line(canvas, (x_top, 0), (x_bot, H), (255, 255, 255), 5)

    elif style_id == 8:  # Horizontal Stack (3 bars)
        bh = (H - gap * 4) // 3
        bw = W - gap * 2
        for i in range(3):
            _paste_rounded(canvas, get_cropped(i, bw, bh), gap, gap + i * (bh + gap), (255, 255, 255), 2)

    elif style_id == 9:  # 3-Col Triptych
        cw = (W - gap * 4) // 3
        ch = H - gap * 2
        for i in range(3):
            _paste_rounded(canvas, get_cropped(i, cw, ch), gap + i * (cw + gap), gap, (255, 255, 255), 2)

    elif style_id == 10:  # Diagonal Split
        canvas[:] = get_cropped(1, W, H)
        left_img = get_cropped(0, W, H)
        mask = np.zeros((H, W), dtype=np.uint8)
        pts = np.array([[0, 0], [int(W * 0.68), 0], [int(W * 0.32), H], [0, H]], dtype=np.int32)
        cv2.fillPoly(mask, [pts], 255)
        _paste_masked(canvas, left_img, mask)
        cv2.line(canvas, (int(W * 0.68), 0), (int(W * 0.32), H), (250, 204, 21), 6)

    elif style_id == 11:  # Bubble Inset (Circular facecam - face dead-center inside round circle)
        canvas[:] = get_cropped(0, W, H)
        rad = int(min(W, H) * 0.21)
        cx_b, cy_b = W - rad - 36, H - rad - 36
        bub_r = readers[1 % n]
        bub_fr = bub_r.get_frame_at_t(t_sec)
        bub = vlogger_safe_cover_crop(bub_fr, rad * 2, rad * 2, bub_r.cx, bub_r.cy, center_y_bias=0.50)
        mask = np.zeros((H, W), dtype=np.uint8)
        cv2.circle(mask, (cx_b, cy_b), rad, 255, -1)
        full_bub = np.zeros_like(canvas)
        full_bub[cy_b - rad:cy_b + rad, cx_b - rad:cx_b + rad] = bub
        _paste_masked(canvas, full_bub, mask)
        cv2.circle(canvas, (cx_b, cy_b), rad, (255, 255, 255), 5)

    elif style_id == 12:  # Spotlight Focus (Center hero + blur bg)
        bg = cv2.GaussianBlur(get_cropped(0, W, H), (65, 65), 0)
        canvas[:] = (bg * 0.45).astype(np.uint8)
        hw, hh = int(W * 0.68), int(H * 0.72)
        hx, hy = (W - hw) // 2, (H - hh) // 2
        _paste_rounded(canvas, get_cropped(1 if n > 1 else 0, hw, hh), hx, hy, (255, 255, 255), 4)

    elif style_id == 13:  # Masonry (Staggered 3 cols)
        cw = (W - gap * 4) // 3
        layout = [
            [(0, int(H * 0.56)), (1, H - int(H * 0.56) - gap * 3)],
            [(2, int(H * 0.36)), (3, H - int(H * 0.36) - gap * 3)],
            [(4, int(H * 0.62)), (5, H - int(H * 0.62) - gap * 3)],
        ]
        for col_i, cells in enumerate(layout):
            cy_cur = gap
            cx_cur = gap + col_i * (cw + gap)
            for clip_idx, ch in cells:
                _paste_rounded(canvas, get_cropped(clip_idx, cw, ch), cx_cur, cy_cur, (255, 255, 255), 2)
                cy_cur += ch + gap

    elif style_id == 14:  # L-Shape (Stage + sidebar + bottom bar)
        sw = int(W * 0.72) - gap * 2
        sh = int(H * 0.74) - gap * 2
        rw = W - sw - gap * 3
        rh = (sh - gap) // 2
        bh = H - sh - gap * 3
        _paste_rounded(canvas, get_cropped(0, sw, sh), gap, gap, (255, 255, 255), 2)
        _paste_rounded(canvas, get_cropped(1, rw, rh), sw + gap * 2, gap, (255, 255, 255), 2)
        _paste_rounded(canvas, get_cropped(2, rw, sh - rh - gap), sw + gap * 2, gap * 2 + rh, (255, 255, 255), 2)
        _paste_rounded(canvas, get_cropped(3 if n > 3 else 0, W - gap * 2, bh), gap, sh + gap * 2, (255, 255, 255), 2)

    elif style_id == 15:  # Quadrant + Center Hub
        cw = (W - gap * 3) // 2
        ch = (H - gap * 3) // 2
        for r_i in range(2):
            for c_i in range(2):
                _paste_rounded(canvas, get_cropped(r_i * 2 + c_i, cw, ch), gap + c_i * (cw + gap), gap + r_i * (ch + gap), (255, 255, 255), 2)
        rad = int(min(W, H) * 0.22)
        cx_h, cy_h = W // 2, H // 2
        hub = get_cropped(4 if n > 4 else 0, rad * 2, rad * 2)
        mask = np.zeros((H, W), dtype=np.uint8)
        cv2.circle(mask, (cx_h, cy_h), rad, 255, -1)
        full_hub = np.zeros_like(canvas)
        full_hub[cy_h - rad:cy_h + rad, cx_h - rad:cx_h + rad] = hub
        _paste_masked(canvas, full_hub, mask)
        cv2.circle(canvas, (cx_h, cy_h), rad, (250, 204, 21), 5)

    elif style_id == 16:  # Stacked Cards
        bg = cv2.GaussianBlur(get_cropped(0, W, H), (55, 55), 0)
        canvas[:] = (bg * 0.35).astype(np.uint8)
        cw, ch = int(W * 0.56), int(H * 0.62)
        for idx, (ox, oy) in enumerate([(int(W * 0.10), int(H * 0.08)), (int(W * 0.22), int(H * 0.18)), (int(W * 0.34), int(H * 0.28))]):
            _paste_rounded(canvas, get_cropped(idx, cw, ch), ox, oy, (255, 255, 255), 4)

    elif style_id == 17:  # Accordion Strips (Active panel expands)
        active_idx = int(prog * 3.99) % 4
        widths = [int(W * 0.14)] * 4
        widths[active_idx] = W - sum(widths) + widths[active_idx] - gap * 5
        cx_cur = gap
        for i in range(4):
            _paste_rounded(canvas, get_cropped(i, widths[i], H - gap * 2), cx_cur, gap, (250, 204, 21) if i == active_idx else (200, 200, 200), 3 if i == active_idx else 1)
            cx_cur += widths[i] + gap

    elif style_id == 18:  # Geometric / Hex
        rad = int(min(W, H) * 0.34)
        centers = [(int(W * 0.27), int(H * 0.48)), (int(W * 0.53), int(H * 0.52)), (int(W * 0.78), int(H * 0.48))]
        for i, (hx, hy) in enumerate(centers):
            angles = [math.radians(60 * k + 30) for k in range(6)]
            pts = np.array([[int(hx + rad * math.cos(a)), int(hy + rad * math.sin(a))] for a in angles], dtype=np.int32)
            mask = np.zeros((H, W), dtype=np.uint8)
            cv2.fillPoly(mask, [pts], 255)
            tile = get_cropped(i, rad * 2, rad * 2)
            full_t = np.zeros_like(canvas)
            x1, y1 = max(0, hx - rad), max(0, hy - rad)
            x2, y2 = min(W, hx + rad), min(H, hy + rad)
            full_t[y1:y2, x1:x2] = tile[(y1 - (hy - rad)):(y2 - (hy - rad)), (x1 - (hx - rad)):(x2 - (hx - rad))]
            _paste_masked(canvas, full_t, mask)
            cv2.polylines(canvas, [pts], True, (255, 255, 255), 4)

    elif style_id == 19:  # Mirror Symmetry
        hw = (W - gap * 3) // 2
        ch = H - gap * 2
        left_t = get_cropped(0, hw, ch)
        right_t = cv2.flip(left_t, 1) if n == 1 else cv2.flip(get_cropped(1, hw, ch), 1)
        _paste_rounded(canvas, left_t, gap, gap, (255, 255, 255), 2)
        _paste_rounded(canvas, right_t, hw + gap * 2, gap, (255, 255, 255), 2)

    else:  # 20: Timeline Reel (3 panels + live chapter progress bar)
        cw = (W - gap * 4) // 3
        ch = int(H * 0.72)
        active = min(2, int(prog * 3))
        for i in range(3):
            tile = get_cropped(i, cw, ch)
            if i != active:
                tile = (tile * 0.55).astype(np.uint8)
            _paste_rounded(canvas, tile, gap + i * (cw + gap), gap + 14, (56, 189, 248) if i == active else (100, 116, 139), 4 if i == active else 2)
        bar_y = H - int(H * 0.12)
        cv2.line(canvas, (40, bar_y), (W - 40, bar_y), (51, 65, 85), 8)
        cur_x = int(40 + (W - 80) * prog)
        cv2.line(canvas, (40, bar_y), (cur_x, bar_y), (56, 189, 248), 8)
        cv2.circle(canvas, (cur_x, bar_y), 12, (250, 204, 21), -1)

    return canvas


def render_video_collage_segment(
    video_paths: list[str],
    output_path: str = None,
    duration: float = 4.0,
    style_id: int = None,
    is_fast: bool = False,
) -> str:
    """
    Renders a multi-clip video collage using any of the 20 VIDEO_COLLAGE_STYLES_CATALOG layouts
    while keeping the vlogger centered in every tile.
    """
    valid = [str(p) for p in video_paths if Path(p).exists()]
    if not valid:
        raise ValueError("No valid video paths provided for video collage")

    if style_id is None:
        style_id = get_next_video_collage_style(len(valid))
    style_id = max(1, min(20, int(style_id)))

    if not output_path:
        out_dir = FINAL_EXPORT_DIR / "VIDEO_COLLAGES"
        out_dir.mkdir(parents=True, exist_ok=True)
        style_slug = VIDEO_COLLAGE_STYLES_CATALOG[style_id]["name"].replace(" ", "_").replace("/", "_")
        output_path = str(out_dir / f"VIDEO_COLLAGE_{style_id:02d}_{style_slug}.mp4")
    else:
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)

    W, H = (960, 540) if is_fast else (1920, 1080)
    fps = 30.0
    total_frames = max(30, int(round(duration * fps)))

    if len(valid) == 1:
        cap_chk = cv2.VideoCapture(valid[0])
        c_fps = float(cap_chk.get(cv2.CAP_PROP_FPS) or 30.0)
        c_frames = int(cap_chk.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        cap_chk.release()
        clip_dur = (c_frames / c_fps) if (c_fps > 1.0 and c_frames > 0) else 0.0
        if clip_dur <= 10.0:
            raise ValueError(f"Single-clip video collages require a clip longer than 10s (this clip is {clip_dur:.1f}s). Select a longer clip or multiple clips.")
        n_slots = min(6, max(2, int(VIDEO_COLLAGE_STYLES_CATALOG[style_id]["clips"][1])))
        usable_span = max(0.0, clip_dur - duration)
        shared_center = detect_vlogger_center(valid[0])
        readers = [
            _ClipReader(
                valid[0],
                target_fps=fps,
                start_offset=usable_span * (i / max(1, n_slots - 1)),
                center_override=shared_center,
            )
            for i in range(n_slots)
        ]
    else:
        readers = [_ClipReader(p, target_fps=fps) for p in valid]
    audio_src = next((p for p in valid if _probe_has_audio(p)), None)

    cmd = [
        FFMPEG_PATH, "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", "30",
        "-i", "-",
    ]
    if audio_src:
        cmd.extend(["-i", audio_src, "-map", "0:v:0", "-map", "1:a:0"])
    else:
        cmd.extend(["-f", "lavfi", "-t", f"{duration:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000", "-map", "0:v:0", "-map", "1:a:0"])

    cmd.extend([
        "-t", f"{duration:.3f}",
        "-c:v", "libx264", "-preset", "veryfast" if is_fast else "faster", "-crf", "22" if is_fast else "19",
        "-pix_fmt", "yuv420p", "-r", "30",
        "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "192k",
        "-shortest", "-movflags", "+faststart",
        str(output_path),
    ])

    import tempfile
    err_log = tempfile.TemporaryFile()
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err_log)
    try:
        for f_idx in range(total_frames):
            t_sec = f_idx / fps
            frame = _render_frame_for_style(style_id, readers, t_sec, duration, W, H)
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        ret = proc.wait()
        err_log.seek(0)
        stderr_out = err_log.read().decode("utf-8", errors="replace")
        err_log.close()
        if ret != 0:
            raise RuntimeError(f"FFmpeg video collage failed ({ret}): {stderr_out[-400:]}")
    finally:
        for r in readers:
            r.close()

    return str(output_path)


def plan_auto_video_collages(video_paths: list[str], collage_duration: float = 4.0) -> dict:
    """
    Dynamically analyzes the entire vlog duration across all video clips and creates a
    balanced video collage plan (cycling through the 20 distinct styles without repeating):
      - Clips <= 10s are skipped for single-clip collages.
      - < 2 min total: up to 1 collage
      - 2 - 10 min total: ~1 collage every 90-120s (2-6 collages)
      - 10 - 45 min total: ~1 collage every 2 min (10-20 collages, e.g. ~15 for a 30-min vlog)
      - > 45 min total: capped at 20 collages (all 20 styles used once)
    """
    eligible = []
    total_dur = 0.0
    for vp in video_paths:
        p = Path(vp)
        if not p.exists():
            continue
        cap = cv2.VideoCapture(str(p))
        if not cap.isOpened():
            continue
        c_fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        c_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        cap.release()
        dur = (c_frames / c_fps) if (c_fps > 1.0 and c_frames > 0) else 0.0
        total_dur += dur
        if dur > 10.0:
            eligible.append({"path": str(p), "name": p.name, "duration": round(dur, 2)})

    if total_dur < 120:
        target_count = 1 if eligible else 0
    elif total_dur <= 600:
        target_count = max(2, min(6, int(round(total_dur / 100.0))))
    elif total_dur <= 2700:
        target_count = max(6, min(20, int(round(total_dur / 120.0))))
    else:
        target_count = 20

    if not eligible:
        return {"total_duration_sec": round(total_dur, 1), "target_count": 0, "eligible_clips": 0, "plan": []}

    plan = []
    for i in range(target_count):
        # Spread evenly across eligible >10s clips
        clip_idx = int((i * len(eligible)) / max(1, target_count)) if len(eligible) >= target_count else (i % len(eligible))
        chosen_clip = eligible[clip_idx]
        style_id = (i % 20) + 1
        plan.append({
            "index": i + 1,
            "clip_name": chosen_clip["name"],
            "clip_path": chosen_clip["path"],
            "clip_duration": chosen_clip["duration"],
            "style_id": style_id,
            "style_name": VIDEO_COLLAGE_STYLES_CATALOG[style_id]["name"],
            "duration": float(collage_duration),
        })

    return {
        "total_duration_sec": round(total_dur, 1),
        "total_duration_min": round(total_dur / 60.0, 2),
        "target_count": len(plan),
        "eligible_clips": len(eligible),
        "plan": plan,
    }


def render_auto_video_collages(video_paths: list[str], collage_duration: float = 4.0, is_fast: bool = False, selected_indices: list[int] = None) -> dict:
    """Executes plan_auto_video_collages() and writes selected outputs to final_export/VIDEO_COLLAGES/."""
    plan_info = plan_auto_video_collages(video_paths, collage_duration=collage_duration)
    out_dir = FINAL_EXPORT_DIR / "VIDEO_COLLAGES"
    out_dir.mkdir(parents=True, exist_ok=True)
    # Clean stale previous-vlog video collages
    for old in out_dir.glob("AUTO_VCOLLAGE_*.mp4"):
        try:
            old.unlink()
        except Exception:
            pass

    allowed = set(selected_indices) if selected_indices else None
    outputs = []
    for item in plan_info["plan"]:
        if allowed is not None and item["index"] not in allowed:
            continue
        style_slug = item["style_name"].replace(" ", "_").replace("/", "_")
        out_name = f"AUTO_VCOLLAGE_{item['index']:02d}_S{item['style_id']:02d}_{style_slug}.mp4"
        out_path = str(out_dir / out_name)
        render_video_collage_segment(
            [item["clip_path"]],
            output_path=out_path,
            duration=item["duration"],
            style_id=item["style_id"],
            is_fast=is_fast,
        )
        outputs.append({"filename": out_name, "path": out_path, "style_name": item["style_name"], "clip_name": item["clip_name"]})

    return {**plan_info, "generated": outputs}
