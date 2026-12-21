"""
Smart Video Orientation Engine
Autodetects whether video clips filmed on smartphones (like iPhone, Android, DSLR)
are landscape widescreen or portrait selfie takes.
- For genuine portrait footage in 16:9 widescreen: Provides blurred ambient background padding (no harsh dead black bars).
- Always allows standard container display matrix auto-rotation so footage is never sideways.
"""
from pathlib import Path
import re
import subprocess
import tempfile
import cv2
from backend.config import BASE_DIR, FFMPEG_PATH
from backend.pipeline.media_ingest import probe_media

_YUNET_ONNX = BASE_DIR / "backend" / "models" / "face_detection_yunet_2023mar.onnx"


def _has_bogus_90_rotation(video_path: str, dur_v: float) -> bool:
    """Detect stale +/-90 displaymatrix tags by comparing upright YuNet face confidence."""
    if not _YUNET_ONNX.exists():
        return False
    try:
        probe = subprocess.run([FFMPEG_PATH, "-i", str(video_path)], capture_output=True, text=True, timeout=10)
        if not re.search(r"rotation of -?90\.00 degrees", probe.stderr or "", re.I):
            return False
        sa, sr = 0.0, 0.0
        with tempfile.TemporaryDirectory(prefix="orient_") as td:
            for frac in (0.15, 0.35, 0.60, 0.85):
                ts = f"{max(0.5, dur_v * frac):.2f}"
                pa, pr = f"{td}/a.jpg", f"{td}/r.jpg"
                subprocess.run([FFMPEG_PATH, "-y", "-ss", ts, "-i", str(video_path), "-frames:v", "1", pa], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
                subprocess.run([FFMPEG_PATH, "-y", "-noautorotate", "-ss", ts, "-i", str(video_path), "-frames:v", "1", pr], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
                for img_p, acc_a in ((pa, True), (pr, False)):
                    bgr = cv2.imread(img_p)
                    if bgr is not None and bgr.size > 0:
                        ih, iw = bgr.shape[:2]
                        det = cv2.FaceDetectorYN.create(str(_YUNET_ONNX), "", (iw, ih), 0.65, 0.3, 5000)
                        _, faces = det.detect(bgr)
                        sc = float(sum(float(f[-1]) for f in faces)) if faces is not None else 0.0
                        if acc_a:
                            sa += sc
                        else:
                            sr += sc
        return sr > (sa + 0.1)
    except Exception:
        return False


def analyze_clip_orientation(video_path: str) -> dict:
    """
    Analyzes metadata + YuNet upright face check to determine true orientation.
    Automatically bypasses stale +/-90 container rotation tags when raw pixels are upright.
    """
    meta = probe_media(video_path)
    w = meta.get("width", 1920)
    h = meta.get("height", 1080)
    dur_v = float(meta.get("duration", 10.0) or 10.0)
    use_noautorotate = _has_bogus_90_rotation(video_path, dur_v)
    if use_noautorotate:
        w, h = h, w

    is_horizontal = (w >= h)
    return {
        "is_horizontal": is_horizontal,
        "use_noautorotate": use_noautorotate,
        "vf_mode": "landscape_direct" if is_horizontal else "portrait_blurred_bg",
        "original_w": w,
        "original_h": h
    }

def get_orientation_video_filters(orient_info: dict, target_aspect: str = "16:9") -> tuple[list[str], str]:
    """
    Returns (ffmpeg_input_args, filter_str) appropriate for the detected orientation.
    - If portrait in 16:9: creates blurred background fill so no harsh black bars exist.
    - If landscape in 16:9: scales directly to 1920x1080.
    """
    input_args = ["-display_rotation:v:0", "0"] if orient_info.get("use_noautorotate") else []

    if target_aspect == "9:16":
        # Target 9:16 vertical
        filter_str = "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,format=yuv420p"
    else:
        # Target 16:9 horizontal
        if orient_info.get("is_horizontal", True):
            filter_str = "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,format=yuv420p"
        else:
            # Genuine portrait in 16:9: blurred background composite
            filter_str = (
                "split[fg][bg];"
                "[bg]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,gblur=sigma=25:steps=2,eq=brightness=-0.15[bg_blur];"
                "[fg]scale=1080:1920:force_original_aspect_ratio=decrease[fg_scaled];"
                "[bg_blur][fg_scaled]overlay=(W-w)/2:(H-h)/2,format=yuv420p"
            )

    return input_args, filter_str

