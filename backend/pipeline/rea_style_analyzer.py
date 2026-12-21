"""
rea-video Style Reference Analyzer (v4.14.0)
Analyzes a creator's reference vlog video shot-by-shot to extract:
- Cut pacing (scene changes, cuts/min, average shot length)
- Shot types (talking-head / face-centered vs scenic B-roll vs fast action)
- Audio rhythm (RMS energy profile, peak cadence, suggested music energy tier)
- Timecoded shot breakdown & caption pace

Outputs:
- final_export/STYLE_REFERENCE/VIDEO.md (structured AI-agent spec)
- final_export/STYLE_REFERENCE/report.html (visual HTML report)
"""

from __future__ import annotations

import json
import math
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

from backend.config import FFMPEG_PATH, FINAL_EXPORT_DIR

STYLE_REF_DIR = FINAL_EXPORT_DIR / "STYLE_REFERENCE"


def _load_face_cascade() -> Optional[cv2.CascadeClassifier]:
    try:
        xml_p = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
        if xml_p.exists():
            return cv2.CascadeClassifier(str(xml_p))
    except Exception:
        pass
    return None


def _compute_audio_energy_stats(video_path: Path, duration_sec: float) -> dict:
    """Quickly extract mono 8kHz audio via ffmpeg to compute RMS energy rhythm."""
    if not video_path.exists():
        return {"mean_rms": 0.0, "peak_rms": 0.0, "dynamic_range": 0.0, "energy_tier": "medium"}
    try:
        cmd = [
            FFMPEG_PATH, "-v", "error", "-i", str(video_path),
            "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le",
            "-t", str(min(180.0, max(10.0, duration_sec))), "-"
        ]
        res = subprocess.run(cmd, capture_output=True, timeout=30)
        if res.returncode != 0 or not res.stdout:
            return {"mean_rms": 0.0, "peak_rms": 0.0, "dynamic_range": 0.0, "energy_tier": "medium"}
        samples = np.frombuffer(res.stdout, dtype=np.int16).astype(np.float32) / 32768.0
        if samples.size < 8000:
            return {"mean_rms": 0.0, "peak_rms": 0.0, "dynamic_range": 0.0, "energy_tier": "medium"}
        win = 8000  # 1s windows
        n_win = samples.size // win
        rms_vals = np.sqrt(np.mean(samples[:n_win * win].reshape(n_win, win) ** 2, axis=1))
        mean_rms = float(np.mean(rms_vals))
        peak_rms = float(np.max(rms_vals))
        dyn = float(np.std(rms_vals))
        tier = "high" if mean_rms >= 0.14 else ("low" if mean_rms <= 0.05 else "medium")
        return {
            "mean_rms": round(mean_rms, 4),
            "peak_rms": round(peak_rms, 4),
            "dynamic_range": round(dyn, 4),
            "energy_tier": tier,
        }
    except Exception:
        return {"mean_rms": 0.0, "peak_rms": 0.0, "dynamic_range": 0.0, "energy_tier": "medium"}


def _format_ts(sec: float) -> str:
    sec = max(0.0, float(sec))
    mm = int(sec // 60)
    ss = sec - mm * 60
    return f"{mm:02d}:{ss:04.1f}"


def _download_url_for_analysis(url: str, tmp_dir: Path) -> Path:
    """Download a lightweight <=480p mp4 via yt-dlp into tmp_dir for fast style analysis."""
    import sys
    out_tmpl = str(tmp_dir / "ref_online.%(ext)s")
    cmd = [
        sys.executable, "-m", "yt_dlp",
        "--no-playlist",
        "--js-runtimes", "node",
        "-f", "bv*[height<=480]+ba/b[height<=480]/bv*+ba/b",
        "--merge-output-format", "mp4",
        "-o", out_tmpl,
        url,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if res.returncode != 0:
        raise RuntimeError(f"yt-dlp failed: {(res.stderr or res.stdout)[-300:]}")
    files = sorted(tmp_dir.glob("ref_online.*"), key=lambda p: p.stat().st_size, reverse=True)
    if not files:
        raise RuntimeError("yt-dlp completed but no video file was created.")
    return files[0]


def analyze_reference_video(video_path: str, max_analyze_sec: float = 180.0) -> dict:
    """
    Analyze a reference vlog video (local file OR online YouTube/Shorts/Reel URL via yt-dlp)
    and write VIDEO.md + report.html to final_export/STYLE_REFERENCE/.
    Returns structured pacing rules and file URLs.
    """
    import tempfile
    import shutil

    is_url = str(video_path).strip().lower().startswith(("http://", "https://"))
    tmp_dir_obj: Optional[tempfile.TemporaryDirectory] = None
    source_label = str(video_path).strip()
    if is_url:
        tmp_dir_obj = tempfile.TemporaryDirectory(prefix="rea_ref_")
        vp = _download_url_for_analysis(source_label, Path(tmp_dir_obj.name))
    else:
        vp = Path(video_path)
        if not vp.exists():
            raise FileNotFoundError(f"Reference video not found: {video_path}")

    STYLE_REF_DIR.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(str(vp))
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open video file: {video_path}")

    fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    total_dur = total_frames / fps if fps > 0 else 0.0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)

    sample_dur = min(max_analyze_sec, total_dur) if total_dur > 0 else max_analyze_sec
    step_sec = 0.5  # sample 2 frames/sec for fast shot/cut detection
    cascade = _load_face_cascade()

    prev_hist = None
    cut_times = [0.0]
    shots = []
    curr_shot_start = 0.0
    curr_shot_faces = 0
    curr_shot_samples = 0
    curr_shot_motion = []
    prev_gray = None

    t = 0.0
    while t < sample_dur:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
        ok, frame = cap.read()
        if not ok or frame is None:
            break
        small = cv2.resize(frame, (320, 180))
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        hist = cv2.calcHist([hsv], [0, 1], None, [24, 24], [0, 180, 0, 256])
        cv2.normalize(hist, hist)

        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        motion = 0.0
        if prev_gray is not None:
            motion = float(np.mean(cv2.absdiff(gray, prev_gray)))
        prev_gray = gray

        is_cut = False
        if prev_hist is not None and (t - cut_times[-1]) >= 1.0:
            corr = float(cv2.compareHist(prev_hist, hist, cv2.HISTCMP_CORREL))
            if corr < 0.62:
                is_cut = True
        prev_hist = hist

        if is_cut:
            avg_m = float(np.mean(curr_shot_motion)) if curr_shot_motion else 0.0
            face_ratio = curr_shot_faces / max(1, curr_shot_samples)
            shot_type = (
                "Talking Head (Vlogger)" if face_ratio >= 0.45
                else ("Fast Action / Transition" if avg_m >= 26.0 else "Scenic / B-Roll")
            )
            shots.append({
                "index": len(shots) + 1,
                "start_sec": round(curr_shot_start, 2),
                "end_sec": round(t, 2),
                "duration_sec": round(t - curr_shot_start, 2),
                "shot_type": shot_type,
                "face_ratio": round(face_ratio, 2),
                "motion_score": round(avg_m, 1),
            })
            cut_times.append(t)
            curr_shot_start = t
            curr_shot_faces = 0
            curr_shot_samples = 0
            curr_shot_motion = []

        curr_shot_samples += 1
        curr_shot_motion.append(motion)
        if cascade is not None:
            faces = cascade.detectMultiScale(gray, scaleFactor=1.18, minNeighbors=4, minSize=(20, 20))
            if len(faces) > 0:
                curr_shot_faces += 1
        t += step_sec

    cap.release()

    # Final shot
    if sample_dur > curr_shot_start + 0.3:
        avg_m = float(np.mean(curr_shot_motion)) if curr_shot_motion else 0.0
        face_ratio = curr_shot_faces / max(1, curr_shot_samples)
        shot_type = (
            "Talking Head (Vlogger)" if face_ratio >= 0.45
            else ("Fast Action / Transition" if avg_m >= 26.0 else "Scenic / B-Roll")
        )
        shots.append({
            "index": len(shots) + 1,
            "start_sec": round(curr_shot_start, 2),
            "end_sec": round(sample_dur, 2),
            "duration_sec": round(sample_dur - curr_shot_start, 2),
            "shot_type": shot_type,
            "face_ratio": round(face_ratio, 2),
            "motion_score": round(avg_m, 1),
        })

    n_cuts = max(0, len(shots) - 1)
    cuts_per_min = round((n_cuts / max(1.0, sample_dur)) * 60.0, 1)
    avg_shot_sec = round(sample_dur / max(1, len(shots)), 2)

    type_counts: dict[str, int] = {}
    for s in shots:
        type_counts[s["shot_type"]] = type_counts.get(s["shot_type"], 0) + 1

    audio_stats = _compute_audio_energy_stats(vp, sample_dur)

    # Derive actionable editing pacing rules for downstream Stages 3–11
    if avg_shot_sec <= 3.0:
        pacing_label = "Fast / High-Retention YouTube"
        recommended_silence_trim = 0.6
        recommended_collage_bias = "high"
    elif avg_shot_sec <= 6.5:
        pacing_label = "Balanced Travel / Lifestyle Vlog"
        recommended_silence_trim = 1.0
        recommended_collage_bias = "medium"
    else:
        pacing_label = "Relaxed / Cinematic Storytelling"
        recommended_silence_trim = 1.4
        recommended_collage_bias = "low"

    rules = {
        "reference_file": vp.name,
        "resolution": f"{width}x{height}",
        "fps": round(fps, 2),
        "analyzed_duration_sec": round(sample_dur, 1),
        "total_duration_sec": round(total_dur, 1),
        "total_shots": len(shots),
        "total_cuts": n_cuts,
        "cuts_per_min": cuts_per_min,
        "avg_shot_sec": avg_shot_sec,
        "pacing_label": pacing_label,
        "shot_type_breakdown": type_counts,
        "audio_rhythm": audio_stats,
        "recommended_silence_trim_sec": recommended_silence_trim,
        "recommended_collage_bias": recommended_collage_bias,
        "suggested_caption_pace": "fast_hormozi" if cuts_per_min >= 18 else "clean_story",
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }

    # 1. Write structured VIDEO.md for AI agents
    md_lines = [
        f"# VIDEO.md — Style Analysis: {vp.name}",
        "",
        f"- **Generated:** {rules['generated_at']}",
        f"- **Resolution / FPS:** `{rules['resolution']}` @ `{rules['fps']} fps`",
        f"- **Analyzed Duration:** `{rules['analyzed_duration_sec']}s` (of `{rules['total_duration_sec']}s`)",
        f"- **Pacing Profile:** **{pacing_label}**",
        f"- **Cut Pacing:** `{n_cuts}` cuts (`{cuts_per_min}` cuts/min), avg shot length **`{avg_shot_sec}s`**",
        f"- **Audio Rhythm:** Energy tier **`{audio_stats['energy_tier']}`** (mean RMS `{audio_stats['mean_rms']}`, peak `{audio_stats['peak_rms']}`, dynamic range `{audio_stats['dynamic_range']}`)",
        "",
        "## Actionable Editing Rules Extracted",
        f"- **Silence Trim Threshold:** `{recommended_silence_trim}s`",
        f"- **Collage Density Bias:** `{recommended_collage_bias}`",
        f"- **Suggested Caption Style:** `{rules['suggested_caption_pace']}`",
        "",
        "## Shot Type Breakdown",
        *[f"- **{k}:** `{v}` shots" for k, v in type_counts.items()],
        "",
        "## Timecoded Shot Breakdown",
        "| # | Start | End | Duration | Shot Type | Face Ratio | Motion |",
        "|---|---|---|---|---|---|---|",
        *[
            f"| {s['index']} | `{_format_ts(s['start_sec'])}` | `{_format_ts(s['end_sec'])}` | `{s['duration_sec']}s` | {s['shot_type']} | `{s['face_ratio']}` | `{s['motion_score']}` |"
            for s in shots[:120]
        ],
    ]
    md_path = STYLE_REF_DIR / "VIDEO.md"
    md_path.write_text("\n".join(md_lines), encoding="utf-8")

    # 2. Write visual report.html
    rows_html = "\n".join(
        f"<tr><td>{s['index']}</td><td>{_format_ts(s['start_sec'])}</td><td>{_format_ts(s['end_sec'])}</td>"
        f"<td>{s['duration_sec']}s</td><td><span class='pill'>{s['shot_type']}</span></td>"
        f"<td>{s['face_ratio']}</td><td>{s['motion_score']}</td></tr>"
        for s in shots[:120]
    )
    breakdown_html = "".join(
        f"<div class='stat'><div class='val'>{v}</div><div class='lbl'>{k}</div></div>"
        for k, v in type_counts.items()
    )
    html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>rea-video Style Report — {vp.name}</title>
<style>
  body {{ font-family: 'Segoe UI', system-ui, sans-serif; background: #0b101b; color: #e2e8f0; margin: 0; padding: 28px; }}
  .wrap {{ max-width: 1120px; margin: 0 auto; }}
  h1 {{ margin: 0 0 6px; font-size: 26px; color: #f8fafc; }}
  .sub {{ color: #38bdf8; font-size: 13px; margin-bottom: 22px; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 14px; margin-bottom: 22px; }}
  .stat {{ background: #141c2c; border: 1px solid #263248; border-radius: 14px; padding: 16px; }}
  .stat .val {{ font-size: 24px; font-weight: 800; color: #facc15; }}
  .stat .lbl {{ font-size: 12px; color: #94a3b8; margin-top: 4px; }}
  .card {{ background: #141c2c; border: 1px solid #263248; border-radius: 14px; padding: 18px; margin-bottom: 18px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ text-align: left; padding: 8px 10px; border-bottom: 1px solid #222e44; }}
  th {{ color: #94a3b8; font-weight: 600; }}
  .pill {{ background: rgba(56,189,248,0.16); color: #7dd3fc; padding: 3px 8px; border-radius: 999px; font-size: 12px; }}
</style>
</head>
<body>
<div class="wrap">
  <h1>rea-video Style Report: {vp.name}</h1>
  <div class="sub">{pacing_label} • {rules['resolution']} @ {rules['fps']} fps • Generated {rules['generated_at']}</div>
  <div class="grid">
    <div class="stat"><div class="val">{cuts_per_min}/min</div><div class="lbl">Cut Pacing ({n_cuts} cuts)</div></div>
    <div class="stat"><div class="val">{avg_shot_sec}s</div><div class="lbl">Avg Shot Length</div></div>
    <div class="stat"><div class="val">{audio_stats['energy_tier'].upper()}</div><div class="lbl">Audio Energy ({audio_stats['mean_rms']} RMS)</div></div>
    <div class="stat"><div class="val">{recommended_silence_trim}s</div><div class="lbl">Recommended Silence Trim</div></div>
    {breakdown_html}
  </div>
  <div class="card">
    <h3 style="margin-top:0;">Timecoded Shot Breakdown</h3>
    <table>
      <thead><tr><th>#</th><th>Start</th><th>End</th><th>Duration</th><th>Shot Type</th><th>Face Ratio</th><th>Motion</th></tr></thead>
      <tbody>{rows_html}</tbody>
    </table>
  </div>
</div>
</body>
</html>"""
    html_path = STYLE_REF_DIR / "report.html"
    html_path.write_text(html, encoding="utf-8")

    result = {
        "rules": rules,
        "shots": shots[:120],
        "video_md_path": str(md_path),
        "report_html_path": str(html_path),
        "video_md_url": "/media_final/STYLE_REFERENCE/VIDEO.md",
        "report_html_url": "/media_final/STYLE_REFERENCE/report.html",
    }
    (STYLE_REF_DIR / "rules.json").write_text(json.dumps(rules, indent=2), encoding="utf-8")
    if tmp_dir_obj is not None:
        try:
            tmp_dir_obj.cleanup()
        except Exception:
            pass
    return result
