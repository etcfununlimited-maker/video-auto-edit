"""
Smart Video Orientation & Aspect Normalization Engine
Detects horizontal vs vertical videos, catches false rotation metadata
(where vertical-tagged clips actually contain horizontal scenes, or
rotation=0 clips were physically shot vertically), and routes them to
the right FFmpeg un-rotation + framing filter.
"""
import json
import shutil
import subprocess
import cv2
import numpy as np

from backend.config import FFMPEG_PATH
from backend.pipeline.media_ingest import probe_media

FFPROBE_BIN = shutil.which("ffprobe") or "ffprobe"


def _probe_coded_rotation(video_path: str) -> tuple[int, int, int]:
    """Return (coded_w, coded_h, rotation_deg) from ffprobe stream metadata."""
    try:
        r = subprocess.run(
            [FFPROBE_BIN, "-v", "quiet", "-print_format", "json", "-show_streams", str(video_path)],
            capture_output=True, text=True, timeout=10
        )
        d = json.loads(r.stdout or "{}")
        vs = [s for s in d.get("streams", []) if s.get("codec_type") == "video"]
        if not vs:
            return 0, 0, 0
        s = vs[0]
        cw = int(s.get("width", 0) or 0)
        ch = int(s.get("height", 0) or 0)
        rot = 0
        for sd in s.get("side_data_list", []):
            if "rotation" in sd:
                rot = int(round(float(sd["rotation"])))
                break
        if rot == 0 and isinstance(s.get("tags"), dict) and "rotate" in s["tags"]:
            rot = int(round(float(s["tags"]["rotate"])))
        return cw, ch, rot
    except Exception:
        return 0, 0, 0


def _sample_frames(video_path: str, duration: float, fracs: tuple[float, ...], include_1_5: bool = False) -> list[np.ndarray]:
    dur = max(1.0, float(duration or 3.0))
    times = [min(dur - 0.3, max(0.2, dur * f)) for f in fracs]
    if include_1_5:
        times = sorted(set([min(dur - 0.3, 1.5)] + times))
    imgs = []
    for t in times:
        try:
            r = subprocess.run(
                [FFMPEG_PATH, "-y", "-v", "quiet", "-ss", f"{t:.2f}", "-i", str(video_path),
                 "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "pipe:1"],
                capture_output=True, timeout=8
            )
            if not r.stdout:
                continue
            img = cv2.imdecode(np.frombuffer(r.stdout, np.uint8), cv2.IMREAD_COLOR)
            if img is not None:
                imgs.append(img)
        except Exception:
            continue
    return imgs


def _detect_false_rotation_90(video_path: str, duration: float) -> bool:
    """
    For clips with coded_w > coded_h and abs(rot) == 90, check whether autorotate
    produced a sideways scene (horizontal-dominant or near-zero edge ratio).
    """
    imgs = _sample_frames(video_path, duration, (0.10, 0.30, 0.50, 0.75), include_1_5=True)
    edge_ratios = []
    for img in imgs:
        small = cv2.resize(img, (240, 240))
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.float32)
        gx = float(np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)).mean())
        gy = float(np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)).mean())
        edge_ratios.append((gx - gy) / (gx + gy + 1e-6))
    if not edge_ratios:
        return False
    return (max(edge_ratios) > -0.02) or (float(np.mean(edge_ratios)) > -0.12)


def _detect_untagged_vertical(video_path: str, duration: float) -> str:
    """
    For rot=0 landscape clips (w > h) that were physically shot vertically,
    sky/bright half and ground/dark half appear LEFT vs RIGHT.
    Returns 'transpose=1' (CW) or 'transpose=2' (CCW) if tilted, else ''.
    """
    imgs = _sample_frames(video_path, duration, (0.15, 0.45, 0.75), include_1_5=False)
    lr_diffs, tb_diffs = [], []
    for img in imgs:
        g = cv2.cvtColor(cv2.resize(img, (180, 180)), cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
        lr_diffs.append(float(g[:, :60].mean() - g[:, 120:].mean()))
        tb_diffs.append(float(g[:60, :].mean() - g[120:, :].mean()))
    if not lr_diffs:
        return ""
    mlr = float(np.median(lr_diffs))
    mtb = float(np.median(tb_diffs))
    if abs(mlr) > 0.25 and abs(mlr) > 2.5 * abs(mtb):
        # Bright on left -> CW (transpose=1) puts bright/sky on top
        return "transpose=1" if mlr > 0 else "transpose=2"
    return ""


def analyze_clip_orientation(video_path: str) -> dict:
    """
    Analyze video orientation. Catches both false 90/-90 rotation tags and
    untagged rot=0 clips shot physically sideways/vertically.
    """
    meta = probe_media(video_path)
    w = meta.get("width", 1920)
    h = meta.get("height", 1080)
    dur = meta.get("duration", 0.0)
    is_horizontal = (w >= h)
    pre_transpose = ""

    cw, ch, rot = _probe_coded_rotation(video_path)
    if not is_horizontal and cw > ch and abs(rot) in (90, 270):
        if _detect_false_rotation_90(video_path, dur):
            pre_transpose = "transpose=2" if rot in (-90, 270) else "transpose=1"
            is_horizontal = True
            w, h = cw, ch
    elif is_horizontal and rot == 0:
        untagged_t = _detect_untagged_vertical(video_path, dur)
        if untagged_t:
            pre_transpose = untagged_t
            is_horizontal = False
            w, h = h, w

    return {
        "is_horizontal": is_horizontal,
        "is_vertical": not is_horizontal,
        "use_noautorotate": False,
        "pre_transpose": pre_transpose,
        "vf_mode": "landscape_direct" if is_horizontal else "portrait_blurred_bg",
        "original_w": w,
        "original_h": h
    }


def get_orientation_video_filters(orient_info: dict, target_aspect: str = "16:9") -> tuple[list[str], str]:
    """
    Return (input_args, filter_complex_or_vf_string) for ffmpeg.
    """
    input_args = []
    pre_t = orient_info.get("pre_transpose", "")
    prefix = f"{pre_t}," if pre_t else ""
    if orient_info["is_horizontal"]:
        filter_str = f"{prefix}scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,format=yuv420p"
    else:
        filter_str = (
            f"{prefix}split=2[bg][fg];"
            "[bg]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,boxblur=40:5,eq=brightness=-0.12[bg_blur];"
            "[fg]scale=-2:1080[fg_scaled];"
            "[bg_blur][fg_scaled]overlay=(W-w)/2:(H-h)/2,format=yuv420p"
        )
    return input_args, filter_str
