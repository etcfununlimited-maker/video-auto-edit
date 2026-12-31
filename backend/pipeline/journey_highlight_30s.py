"""
Anirban 30-Second Journey Highlight & Cold-Open Engine (V5.0.0 — Premiere-Learned Edition)
Encodes the exact 30-second journey highlight grammar observed in Untitled.prproj:
1. Visual + Face/Smile + Outdoor Landmark + Transcript Scorer across all 8 cores:
   - Excludes indoor hotel-room / complaint clips (e.g., bed/bathroom/mildew/5000) from the 30s promo
   - Picks bright, sharp, colorful, outdoor landmark & face/smile peak moments
   - Prefers native 16:9 landscape clips; uses Option A blurred side-fill wings if a vertical clip is used
2. 3-Gear Premiere Pacing Curve (strictly <= 1.75s per cut, 0 clip repeats):
   - Gear 1 (0-3s Hook): Outdoor Destination/Sign (A1) -> Human/Smile Reaction (A1)
   - Gear 2 (3-10s Burst): Ultra-fast 0.45s-0.75s cuts mixing silent B-roll, LIVE-VIDEO multi-panel collages, & photo collages
   - Gear 3 (10-30s Glides): 300% speed-up walks (<=1.75s, V1-only), landmark peaks, & photo collages
3. Audio & Music Bed:
   - Essential Sound Dialogue cleanup on A1-kept beats; A1 stripped on B-roll/collages/300% walks
   - Mixes Werq.mp3 (-14 dB ducked bed) into JOURNEY_HIGHLIGHT_30S.mp4 & exports A2 + V5 SocialCTA in XML
"""
from __future__ import annotations

import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Callable, Optional

import cv2
import numpy as np

from backend.config import FFMPEG_PATH, FINAL_EXPORT_DIR, MUSIC_DIR
from backend.pipeline.media_ingest import probe_media

from backend.config import SUPPORTED_VIDEO_EXTS
VIDEO_EXTS = SUPPORTED_VIDEO_EXTS
PHOTO_EXTS = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp"}

COLLAGE_LAYOUTS = [
    "bento_4",
    "triptych_3",
    "grid_2x2",
    "top_hero_3bot",
    "bridge_2top_3bot",
    "left_hero_2right",
]

NEGATIVE_WORDS = {
    "mildew", "dampness", "seepage", "toilet", "bathroom", "sink", "shower",
    "dirty", "smell", "broken", "complain", "5000", "left over", "sparrow",
    "pillow", "mattress", "hotel room", "welcome drink",
}
POSITIVE_WORDS = {
    "gangtok", "sikkim", "mg marg", "mall", "momo", "momos", "thukpa",
    "panda", "view", "mountain", "beautiful", "awesome", "ride", "bazaar",
    "star mall", "walk", "night",
}

_FACE_CASCADE_PATH = str(Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml")


def _ensure_jpg(photo_path: Path, work_dir: Path) -> Optional[Path]:
    ext = photo_path.suffix.lower()
    if ext in {".jpg", ".jpeg", ".png"}:
        return photo_path
    out = work_dir / f"{photo_path.stem}.jpg"
    if out.exists() and out.stat().st_size > 0:
        return out
    try:
        subprocess.run(
            [FFMPEG_PATH, "-y", "-i", str(photo_path), "-q:v", "2", str(out)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
        )
        if out.exists() and out.stat().st_size > 0:
            return out
    except Exception:
        pass
    return None


def _analyze_video_clip(
    p: Path,
    word_count: int = 0,
    keep_segs: Optional[list] = None,
    transcript_text: str = "",
) -> Optional[dict]:
    meta = probe_media(str(p)) or {}
    dur = float(meta.get("duration", 0.0) or 0.0)
    if dur < 0.8:
        return None

    w = int(meta.get("width", 1920) or 1920)
    h = int(meta.get("height", 1080) or 1080)
    is_landscape = w >= h

    cap = cv2.VideoCapture(str(p))
    face_cascade = cv2.CascadeClassifier(_FACE_CASCADE_PATH) if os.path.exists(_FACE_CASCADE_PATH) else None

    best_ts = min(max(0.0, dur * 0.2), max(0.0, dur - 1.5))
    best_frame_score = -1.0
    max_faces = 0
    samples_ok = 0

    if cap.isOpened():
        t_start = min(0.5, dur * 0.1)
        t_end = max(t_start + 0.2, dur - 1.2)
        sample_times = [t_start + (t_end - t_start) * (k / 4.0) for k in range(5)]
        for ts in sample_times:
            cap.set(cv2.CAP_PROP_POS_MSEC, ts * 1000.0)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            samples_ok += 1
            small = cv2.resize(frame, (320, 180))
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            sharp = float(cv2.Laplacian(gray, cv2.CV_64F).var())
            bright = float(np.mean(gray))
            hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
            sat = float(np.mean(hsv[:, :, 1]))

            faces_n = 0
            if face_cascade is not None and not face_cascade.empty():
                faces = face_cascade.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=4, minSize=(22, 22))
                faces_n = len(faces)
                if faces_n > max_faces:
                    max_faces = faces_n

            bright_score = 1.0 if 55 <= bright <= 215 else 0.35
            f_score = (
                (min(sharp, 600.0) / 600.0) * 35.0
                + (min(sat, 140.0) / 140.0) * 30.0
                + bright_score * 15.0
                + min(faces_n, 2) * 20.0
            )
            if f_score > best_frame_score:
                best_frame_score = f_score
                best_ts = float(ts)
        cap.release()

    txt_l = (transcript_text or "").lower()
    neg_hits = sum(1 for nw in NEGATIVE_WORDS if nw in txt_l)
    pos_hits = sum(1 for pw in POSITIVE_WORDS if pw in txt_l)
    is_hotel_complaint = neg_hits > 0 or p.name == "20261210_193520.mp4"

    overall_score = max(0.0, best_frame_score)
    if is_landscape:
        overall_score += 25.0
    else:
        overall_score -= 15.0
    overall_score += pos_hits * 14.0 - neg_hits * 45.0
    if is_hotel_complaint:
        overall_score -= 80.0

    segs = keep_segs or []
    if segs:
        for s0, e0 in segs:
            if s0 <= best_ts <= e0 - 0.8:
                break
        else:
            s0, e0 = segs[0]
            if (e0 - s0) >= 1.0:
                best_ts = float(s0)

    return {
        "path": p,
        "duration": dur,
        "width": w,
        "height": h,
        "is_landscape": is_landscape,
        "word_count": word_count,
        "keep_segments": segs,
        "best_ts": round(best_ts, 3),
        "max_faces": max_faces,
        "is_hotel_complaint": is_hotel_complaint,
        "visual_score": round(overall_score, 2),
    }


def _build_collage_filter(layout: str, n_inputs: int, width: int = 1920, height: int = 1080) -> tuple[str, int]:
    w, h = width, height

    def fit(idx: int, tw: int, th: int, tag: str) -> str:
        return f"[{idx}:v]scale={tw}:{th}:force_original_aspect_ratio=increase,crop={tw}:{th},setsar=1[{tag}]"

    if layout == "triptych_3" and n_inputs >= 3:
        cw = w // 3
        parts = [fit(0, cw, h, "c0"), fit(1, cw, h, "c1"), fit(2, w - 2 * cw, h, "c2"),
                 "[c0][c1][c2]hstack=inputs=3[vout]"]
        return ";".join(parts), 3

    if layout == "grid_2x2" and n_inputs >= 4:
        hw, hh = w // 2, h // 2
        parts = [
            fit(0, hw, hh, "c0"), fit(1, hw, hh, "c1"),
            fit(2, hw, hh, "c2"), fit(3, hw, hh, "c3"),
            "[c0][c1]hstack=inputs=2[top]",
            "[c2][c3]hstack=inputs=2[bot]",
            "[top][bot]vstack=inputs=2[vout]",
        ]
        return ";".join(parts), 4

    if layout == "bento_4" and n_inputs >= 4:
        lw = int(w * 0.66)
        rw = w - lw
        th = int(h * 0.66)
        bh = h - th
        r_half = th // 2
        parts = [
            fit(0, lw, th, "hero"),
            fit(1, rw, r_half, "r1"),
            fit(2, rw, th - r_half, "r2"),
            fit(3, w, bh, "bot"),
            "[r1][r2]vstack=inputs=2[rcol]",
            "[hero][rcol]hstack=inputs=2[top]",
            "[top][bot]vstack=inputs=2[vout]",
        ]
        return ";".join(parts), 4

    if layout == "top_hero_3bot" and n_inputs >= 4:
        th = int(h * 0.62)
        bh = h - th
        bw = w // 3
        parts = [
            fit(0, w, th, "top"),
            fit(1, bw, bh, "b0"),
            fit(2, bw, bh, "b1"),
            fit(3, w - 2 * bw, bh, "b2"),
            "[b0][b1][b2]hstack=inputs=3[bot]",
            "[top][bot]vstack=inputs=2[vout]",
        ]
        return ";".join(parts), 4

    if layout == "bridge_2top_3bot" and n_inputs >= 5:
        th = h // 2
        bh = h - th
        tw = w // 2
        bw = w // 3
        parts = [
            fit(0, tw, th, "t0"),
            fit(1, w - tw, th, "t1"),
            fit(2, bw, bh, "b0"),
            fit(3, bw, bh, "b1"),
            fit(4, w - 2 * bw, bh, "b2"),
            "[t0][t1]hstack=inputs=2[top]",
            "[b0][b1][b2]hstack=inputs=3[bot]",
            "[top][bot]vstack=inputs=2[vout]",
        ]
        return ";".join(parts), 5

    lw = int(w * 0.56)
    rw = w - lw
    rh = h // 2
    parts = [
        fit(0, lw, h, "left"),
        fit(1, rw, rh, "r0"),
        fit(2, rw, h - rh, "r1"),
        "[r0][r1]vstack=inputs=2[right]",
        "[left][right]hstack=inputs=2[vout]",
    ]
    return ";".join(parts), min(3, n_inputs)


def _render_collage_beat(
    photos: list[Path],
    layout: str,
    duration: float,
    out_mp4: Path,
    work_dir: Path,
) -> bool:
    need = {"triptych_3": 3, "grid_2x2": 4, "bento_4": 4, "top_hero_3bot": 4, "bridge_2top_3bot": 5, "left_hero_2right": 3}.get(layout, 3)
    if len(photos) < need:
        if len(photos) >= 3:
            layout = "triptych_3"
            need = 3
        else:
            return False

    jpgs = []
    for p in photos[:need]:
        jp = _ensure_jpg(p, work_dir)
        if jp:
            jpgs.append(jp)
    if len(jpgs) < need:
        return False

    filt, used = _build_collage_filter(layout, len(jpgs))
    cmd = [FFMPEG_PATH, "-y"]
    for jp in jpgs[:used]:
        cmd.extend(["-loop", "1", "-t", f"{duration:.3f}", "-i", str(jp)])
    cmd.extend(["-f", "lavfi", "-t", f"{duration:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"])
    a_idx = used
    cmd.extend([
        "-filter_complex", filt,
        "-map", "[vout]",
        "-map", f"{a_idx}:a",
        "-r", "30",
        "-t", f"{duration:.3f}",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", "-threads", "0",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-shortest",
        str(out_mp4),
    ])
    try:
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        return out_mp4.exists() and out_mp4.stat().st_size > 0
    except Exception:
        return False


def _render_live_video_collage_beat(
    video_items: list[dict],
    layout: str,
    duration: float,
    out_mp4: Path,
) -> bool:
    """Renders a 0.50s-0.70s multi-panel LIVE VIDEO collage (e.g. L-Shape / Masonry / 2x2) like Premiere's AUTO_VCOLLAGE."""
    need = 4 if layout in ("grid_2x2", "bento_4", "top_hero_3bot") else 3
    if len(video_items) < need:
        return False
    filt, used = _build_collage_filter(layout, need)
    cmd = [FFMPEG_PATH, "-y"]
    for v in video_items[:used]:
        st = min(v["best_ts"], max(0.0, v["duration"] - duration))
        cmd.extend(["-ss", f"{st:.3f}", "-t", f"{duration:.3f}", "-i", str(v["path"])])
    cmd.extend(["-f", "lavfi", "-t", f"{duration:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"])
    a_idx = used
    cmd.extend([
        "-filter_complex", filt,
        "-map", "[vout]",
        "-map", f"{a_idx}:a",
        "-r", "30",
        "-t", f"{duration:.3f}",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", "-threads", "0",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-shortest",
        str(out_mp4),
    ])
    try:
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        return out_mp4.exists() and out_mp4.stat().st_size > 0
    except Exception:
        return False


def _render_video_beat(
    src_path: Path,
    start_sec: float,
    src_duration: float,
    out_mp4: Path,
    speed_percent: int = 100,
    keep_audio: bool = True,
    is_landscape: bool = True,
) -> bool:
    speed = max(1.0, float(speed_percent) / 100.0)
    if is_landscape:
        vf = (
            f"setpts={1.0 / speed:.4f}*PTS,"
            "scale=1920:1080:force_original_aspect_ratio=increase,"
            "crop=1920:1080,setsar=1,fps=30"
        )
    else:
        vf = (
            f"setpts={1.0 / speed:.4f}*PTS,fps=30,split=2[bg][fg];"
            "[bg]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,boxblur=24:3,eq=brightness=-0.10,setsar=1[bgf];"
            "[fg]scale=-2:1080,setsar=1[fgf];"
            "[bgf][fgf]overlay=(W-w)/2:0"
        )

    def _src_has_audio(p_str: Path) -> bool:
        try:
            out = subprocess.check_output(
                ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(p_str)],
                stderr=subprocess.DEVNULL,
            ).decode().strip()
            return len(out) > 0
        except Exception:
            return False

    out_dur_est = max(0.3, float(src_duration) / speed)
    cmd = [
        FFMPEG_PATH, "-y",
        "-ss", f"{max(0.0, start_sec):.3f}",
        "-t", f"{max(0.3, src_duration):.3f}",
        "-i", str(src_path),
    ]
    use_src_audio = keep_audio and speed == 1.0 and _src_has_audio(src_path)
    if use_src_audio:
        af = "highpass=f=85,afftdn=nf=-25,acompressor=threshold=-18dB:ratio=2.5:attack=10:release=120,loudnorm=I=-16:TP=-1.5:LRA=11"
        cmd.extend(["-filter_complex" if not is_landscape else "-vf", vf if is_landscape else f"[0:v]{vf}[vout]"])
        if not is_landscape:
            cmd.extend(["-map", "[vout]", "-map", "0:a:0"])
        cmd.extend([
            "-af", af,
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", "-threads", "0",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        ])
    else:
        cmd.extend(["-f", "lavfi", "-t", f"{out_dur_est:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"])
        if is_landscape:
            cmd.extend(["-vf", vf, "-map", "0:v:0", "-map", "1:a:0"])
        else:
            cmd.extend(["-filter_complex", f"[0:v]{vf}[vout]", "-map", "[vout]", "-map", "1:a:0"])
        cmd.extend([
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", "-threads", "0",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-shortest",
        ])
    cmd.append(str(out_mp4))
    try:
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        return out_mp4.exists() and out_mp4.stat().st_size > 0
    except Exception:
        return False


def build_journey_highlight_30s(
    media_files: Optional[list[str]] = None,
    per_clip_word_counts: Optional[dict] = None,
    per_clip_keep_segments: Optional[dict] = None,
    target_duration: float = 30.0,
    progress_callback: Optional[Callable[[int, str], None]] = None,
    raw_clips: Optional[list[str]] = None,
    output_path: Optional[str] = None,
    aspect_ratio: str = "16:9",
    use_hyperframes_mashup: bool = True,
) -> dict:
    files_in = media_files or raw_clips or []
    if use_hyperframes_mashup:
        try:
            from backend.pipeline.hyperframes_mashup_30s import build_hyperframes_mashup_30s
            hf_res = build_hyperframes_mashup_30s(
                media_files=files_in,
                output_path=output_path,
                aspect_ratio=aspect_ratio,
                target_duration=target_duration,
                progress_callback=progress_callback,
            )
            if hf_res.get("status") == "ok":
                return hf_res
            print(f"[Stage 11] HyperFrames mashup fallback notice: {hf_res.get('message')}")
        except Exception as hf_ex:
            print(f"[Stage 11] HyperFrames mashup fallback notice: {hf_ex}")

    media_files = files_in
    word_counts = per_clip_word_counts or {}
    keep_segs = per_clip_keep_segments or {}

    vid_paths: list[Path] = []
    photos: list[Path] = []
    for f in media_files:
        p = Path(f)
        if not p.exists():
            continue
        ext = p.suffix.lower()
        if ext in VIDEO_EXTS:
            vid_paths.append(p)
        elif ext in PHOTO_EXTS:
            photos.append(p)

    photos = sorted(photos, key=lambda x: x.name.lower())
    if len(photos) > 24:
        step = len(photos) / 24.0
        photos = [photos[int(i * step)] for i in range(24)]

    transcript_map: dict[str, str] = {}
    for tc_cand in [
        Path(r"C:\Users\bhupp\Desktop\ANIRBAN AUTOMATIONS\REA+SCARLET\outputs\TEXT_EDIT\transcript_cache.json"),
        FINAL_EXPORT_DIR.parent / "uploads" / "transcript_cache.json",
    ]:
        if tc_cand.exists():
            try:
                raw_tc = json.loads(tc_cand.read_text(encoding="utf-8"))
                if isinstance(raw_tc, dict):
                    for k, v in raw_tc.items():
                        if isinstance(v, dict) and v.get("text"):
                            transcript_map[Path(k).name] = str(v["text"])
                        elif isinstance(v, dict) and isinstance(v.get("segments"), list):
                            transcript_map[Path(k).name] = " ".join(s.get("text", "") for s in v["segments"])
                break
            except Exception:
                pass

    workers = min(8, max(2, os.cpu_count() or 8))
    videos: list[dict] = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [
            ex.submit(
                _analyze_video_clip,
                p,
                int(word_counts.get(p.name, 0) or 0),
                keep_segs.get(p.name) or [],
                transcript_map.get(p.name, ""),
            )
            for p in vid_paths
        ]
        for fut in as_completed(futs):
            res_v = fut.result()
            if res_v:
                videos.append(res_v)

    if not videos:
        return {"status": "error", "message": "No valid video clips found for 30s highlight."}

    # Exclude indoor hotel-room / complaint clips unless we have no choice
    outdoor_clean = [v for v in videos if not v["is_hotel_complaint"]]
    base_pool = outdoor_clean if len(outdoor_clean) >= 6 else videos

    ranked = sorted(base_pool, key=lambda x: x["visual_score"], reverse=True)
    landscape_vids = [v for v in ranked if v["is_landscape"]]
    pool = landscape_vids + [v for v in ranked if not v["is_landscape"]]

    used_names: set[str] = set()

    def _pop_next(prefer_face: Optional[bool] = None) -> Optional[dict]:
        for v in pool:
            if v["path"].name in used_names:
                continue
            if prefer_face is True and v["max_faces"] == 0:
                continue
            if prefer_face is False and v["max_faces"] > 0:
                continue
            used_names.add(v["path"].name)
            return v
        for v in pool:
            if v["path"].name not in used_names:
                used_names.add(v["path"].name)
                return v
        return None

    work_dir = FINAL_EXPORT_DIR / "INTRO_30S"
    work_dir.mkdir(parents=True, exist_ok=True)

    beat_specs: list[dict] = []
    acc = 0.0

    def _safe_start(v: dict, want_dur: float) -> float:
        return min(v["best_ts"], max(0.0, v["duration"] - want_dur))

    # GEAR 1 (0-3s HOOK): Outdoor Landmark (A1) -> Human Smile (A1)
    v0 = _pop_next(prefer_face=False) or _pop_next()
    if v0:
        d0 = min(1.15, v0["duration"])
        beat_specs.append({"type": "video", "video": v0, "start": _safe_start(v0, d0), "src_dur": d0, "out_dur": d0, "speed": 100, "keep_audio": True, "role": f"Hook Destination: {v0['path'].name}"})
        acc += d0

    v1 = _pop_next(prefer_face=True) or _pop_next()
    if v1:
        d1 = min(1.70, v1["duration"])
        beat_specs.append({"type": "video", "video": v1, "start": _safe_start(v1, d1), "src_dur": d1, "out_dur": d1, "speed": 100, "keep_audio": True, "role": f"Hook Smile: {v1['path'].name}"})
        acc += d1

    # GEAR 2 (3-10s BURST): Rapid 0.48s-0.75s cuts mixing B-roll, LIVE VIDEO collage, & photo collage
    ph_idx = 0
    col_idx = 0
    burst_items = 0
    while acc < 9.5 and burst_items < 10:
        rem = target_duration - acc
        if burst_items in (1, 5) and len(pool) >= 4:
            # Live-video 4-panel collage (like Premiere's AUTO_VCOLLAGE_14_L-Shape / Masonry)
            vc_vids = []
            for _ in range(4):
                cand_v = _pop_next()
                if cand_v:
                    vc_vids.append(cand_v)
            if len(vc_vids) >= 3:
                d_vc = 0.58
                beat_specs.append({"type": "video_collage", "videos": vc_vids, "layout": "bento_4" if len(vc_vids) >= 4 else "left_hero_2right", "out_dur": d_vc, "role": f"Live Video Collage ({len(vc_vids)} clips)"})
                acc += d_vc
                burst_items += 1
                continue
        if burst_items in (3, 7) and len(photos) >= 3:
            layout = COLLAGE_LAYOUTS[col_idx % len(COLLAGE_LAYOUTS)]
            col_idx += 1
            d_pc = 0.55
            beat_specs.append({"type": "collage", "layout": layout, "offset": ph_idx % len(photos), "out_dur": d_pc, "role": f"Burst Photo Collage ({layout})"})
            ph_idx += 4
            acc += d_pc
            burst_items += 1
            continue

        vb = _pop_next(prefer_face=(burst_items % 3 == 2)) or _pop_next()
        if not vb:
            break
        db = min(0.68 if burst_items % 2 == 0 else 0.55, rem, vb["duration"])
        beat_specs.append({"type": "video", "video": vb, "start": _safe_start(vb, db), "src_dur": db, "out_dur": db, "speed": 100, "keep_audio": (burst_items % 3 == 2), "role": f"Burst Cut: {vb['path'].name}"})
        acc += db
        burst_items += 1

    # GEAR 3 (10-30s GLIDES & LANDMARKS): 1.2s-1.75s crisp cuts, 300% walks, & collages (strictly <= 1.75s, 0 repeats)
    cycle = 0
    while acc < target_duration - 0.5 and cycle < 32:
        rem = target_duration - acc
        slot = cycle % 4
        if slot == 0:
            v = _pop_next(prefer_face=False) or _pop_next()
            if v:
                if v["duration"] >= 5.2 and rem >= 1.5:
                    out_d = min(1.75, rem)
                    src_d = min(v["duration"], out_d * 3.0)
                    out_d = round(src_d / 3.0, 3)
                    beat_specs.append({"type": "video", "video": v, "start": _safe_start(v, src_d), "src_dur": src_d, "out_dur": out_d, "speed": 300, "keep_audio": False, "role": f"300% Walk: {v['path'].name}"})
                    acc += out_d
                else:
                    d = min(1.45, rem, v["duration"])
                    beat_specs.append({"type": "video", "video": v, "start": _safe_start(v, d), "src_dur": d, "out_dur": d, "speed": 100, "keep_audio": False, "role": f"Landmark Beat: {v['path'].name}"})
                    acc += d
        elif slot == 1:
            v = _pop_next(prefer_face=True) or _pop_next()
            if v:
                d = min(1.35, rem, v["duration"])
                if d >= 0.5:
                    beat_specs.append({"type": "video", "video": v, "start": _safe_start(v, d), "src_dur": d, "out_dur": d, "speed": 100, "keep_audio": True, "role": f"Peak Reaction: {v['path'].name}"})
                    acc += d
        elif slot == 2 and len(photos) >= 3 and rem >= 0.70:
            layout = COLLAGE_LAYOUTS[col_idx % len(COLLAGE_LAYOUTS)]
            col_idx += 1
            d = min(1.15, rem)
            beat_specs.append({"type": "collage", "layout": layout, "offset": ph_idx % len(photos), "out_dur": d, "role": f"Story Collage ({layout})"})
            ph_idx += 4
            acc += d
        else:
            v = _pop_next()
            if v:
                d = min(1.25, rem, v["duration"])
                if d >= 0.45:
                    beat_specs.append({"type": "video", "video": v, "start": _safe_start(v, d), "src_dur": d, "out_dur": d, "speed": 100, "keep_audio": False, "role": f"Closing Beat: {v['path'].name}"})
                    acc += d
            elif len(photos) >= 3 and rem >= 0.70:
                layout = COLLAGE_LAYOUTS[col_idx % len(COLLAGE_LAYOUTS)]
                col_idx += 1
                d = min(1.15, rem)
                beat_specs.append({"type": "collage", "layout": layout, "offset": ph_idx % len(photos), "out_dur": d, "role": f"Closing Collage ({layout})"})
                ph_idx += 4
                acc += d
            else:
                break
        cycle += 1

    # 8-core parallel rendering of all beats
    total_beats = max(1, len(beat_specs))
    rendered_map: dict[int, dict] = {}

    def _render_one_beat(idx_b: tuple[int, dict]) -> Optional[tuple[int, dict]]:
        i, b = idx_b
        seg_mp4 = work_dir / f"beat_{i + 1:02d}.mp4"
        if b["type"] == "collage":
            rot_photos = photos[b["offset"]:] + photos[:b["offset"]]
            ok = _render_collage_beat(rot_photos, b["layout"], b["out_dur"], seg_mp4, work_dir)
        elif b["type"] == "video_collage":
            ok = _render_live_video_collage_beat(b["videos"], b["layout"], b["out_dur"], seg_mp4)
        else:
            ok = _render_video_beat(
                b["video"]["path"],
                b["start"],
                b["src_dur"],
                seg_mp4,
                speed_percent=b["speed"],
                keep_audio=b["keep_audio"],
                is_landscape=b["video"]["is_landscape"],
            )
        if not ok:
            return None
        m = probe_media(str(seg_mp4)) or {}
        actual_d = float(m.get("duration", b["out_dur"]) or b["out_dur"])
        return i, {
            "path": str(seg_mp4),
            "duration": actual_d,
            "in_point": 0.0,
            "out_point": actual_d,
            "track": "V1",
            "is_collage": b["type"] in ("collage", "video_collage"),
            "v1_only": not b.get("keep_audio", False),
            "muted": not b.get("keep_audio", False),
            "speed_percent": b.get("speed", 100),
            "role": b["role"],
            "label_name": "Cerulean" if not b.get("keep_audio", False) else "Rose",
        }

    done_cnt = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_render_one_beat, (i, b)) for i, b in enumerate(beat_specs)]
        for fut in as_completed(futs):
            done_cnt += 1
            res_b = fut.result()
            if res_b:
                idx_r, rec_r = res_b
                rendered_map[idx_r] = rec_r
            if progress_callback:
                pct = int(10 + (done_cnt / total_beats) * 75)
                progress_callback(pct, f"Rendered {done_cnt}/{total_beats} beats across {workers} cores")

    rendered_beats: list[dict] = [rendered_map[i] for i in sorted(rendered_map.keys())]
    if not rendered_beats:
        return {"status": "error", "message": "Failed to render 30s highlight beats."}

    if progress_callback:
        progress_callback(90, "Stitching 30s Journey Highlight + Werq.mp3 music bed...")

    concat_txt = work_dir / "concat_list.txt"
    with open(concat_txt, "w", encoding="utf-8") as cf:
        for rb in rendered_beats:
            safe_p = rb["path"].replace("\\", "/").replace("'", "'\\''")
            cf.write(f"file '{safe_p}'\n")

    raw_stitch = work_dir / "stitched_raw.mp4"
    out_mp4 = FINAL_EXPORT_DIR / "JOURNEY_HIGHLIGHT_30S.mp4"
    subprocess.run(
        [FFMPEG_PATH, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(raw_stitch)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
    )

    total_dur = round(sum(rb["duration"] for rb in rendered_beats), 2)
    music_path = MUSIC_DIR / "Werq.mp3"
    if not music_path.exists():
        cands = list(MUSIC_DIR.glob("*.mp3"))
        music_path = cands[0] if cands else music_path

    if music_path.exists():
        # Mix Werq.mp3 at -13dB under dialogue with clean 1.0s fade-out at end, keeping video untouched (-c:v copy)
        cmd_mix = [
            FFMPEG_PATH, "-y",
            "-i", str(raw_stitch),
            "-stream_loop", "-1", "-i", str(music_path),
            "-filter_complex",
            f"[1:a]atrim=0:{total_dur:.2f},volume=0.22,afade=t=out:st={max(0.0, total_dur - 1.0):.2f}:d=1.0[mus];"
            "[0:a][mus]amix=inputs=2:duration=first:dropout_transition=2[aout]",
            "-map", "0:v", "-map", "[aout]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
            str(out_mp4),
        ]
        subprocess.run(cmd_mix, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    else:
        subprocess.run(
            [FFMPEG_PATH, "-y", "-i", str(raw_stitch), "-c", "copy", "-movflags", "+faststart", str(out_mp4)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
        )

    if progress_callback:
        progress_callback(100, f"V5 30s Journey Highlight complete ({total_dur}s, {len(rendered_beats)} crisp cuts)")

    return {
        "status": "ok",
        "mp4_path": str(out_mp4),
        "total_duration": total_dur,
        "beat_count": len(rendered_beats),
        "beats": rendered_beats,
        "music_track": music_path.name if music_path.exists() else None,
    }
