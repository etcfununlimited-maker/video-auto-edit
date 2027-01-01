"""
PREMIERE PRO FCP-XML (xmeml v4) & SRT PROJECT EXPORTER
======================================================
Generates broadcast-compliant Apple Final Cut Pro XML (xmeml v4) projects
specifically engineered for seamless 1-click import into Adobe Premiere Pro 2024 / 2025 / 2026,
DaVinci Resolve, and Final Cut Pro.
"""

import os
import subprocess
import xml.etree.ElementTree as ET
from xml.dom import minidom
from pathlib import Path
from urllib.parse import quote
from concurrent.futures import ThreadPoolExecutor
from backend.config import FINAL_EXPORT_DIR, RAW_INPUT_DIR, UPLOADS_DIR, FFMPEG_PATH
from backend.pipeline.media_ingest import probe_media
from backend.pipeline.multi_clip_stitcher import extract_clip_timestamp


def to_pathurl(file_path: str) -> str:
    """Converts a local Windows or POSIX path into a standard file://localhost/ URL for Premiere Pro"""
    p = Path(file_path).resolve()
    clean_p = str(p).replace("\\", "/")
    if not clean_p.startswith("/"):
        clean_p = "/" + clean_p
    # For Windows drive paths /C:/..., quote spaces and special characters while preserving / and :
    encoded = quote(clean_p, safe="/:")
    return f"file://localhost{encoded}"


def render_title_overlay_png(title_text: str, width: int = 1920, height: int = 1080, output_path: str = None) -> str:
    """
    Renders a transparent PNG title overlay for Premiere Pro Track V2 with cyan neon halo glow.
    Stacks multi-line titles with pipe delimiter '|'.
    """
    if not output_path:
        output_path = str(FINAL_EXPORT_DIR / "PREMIERE_TITLE_OVERLAY.png")

    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    font_path = r"C:\Windows\Fonts\impact.ttf"
    if not Path(font_path).exists():
        font_path = r"C:\Windows\Fonts\arialbd.ttf"

    raw_text = (title_text or "RANN OF KUTCH | BHUJ | SOMNATH VLOG").strip()
    if "|" in raw_text:
        lines = [part.strip().upper() for part in raw_text.split("|") if part.strip()]
    else:
        lines = [raw_text.upper()]

    num_lines = len(lines)
    font_size = 90 if num_lines <= 2 else 72
    font = ImageFont.truetype(font_path, font_size)
    line_height = int(font_size * 1.18)
    start_y = int(height * 0.12)

    for i, line in enumerate(lines):
        bbox = draw.textbbox((0, 0), line, font=font)
        w = bbox[2] - bbox[0]
        x = (width - w) // 2
        y = start_y + (i * line_height)

        # Cyan halo glow outline
        for dx in range(-6, 7, 2):
            for dy in range(-6, 7, 2):
                if dx != 0 or dy != 0:
                    draw.text((x + dx, y + dy), line, font=font, fill=(0, 242, 254, 180))
        # Crisp white center text
        draw.text((x, y), line, font=font, fill=(255, 255, 255, 255))

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    img.save(str(output_path), "PNG")
    return str(output_path)


def render_soundtrack_bed_wav(music_track_path: Path = None, target_duration_sec: float = 5311.0, output_path: str = None, v1_clips: list[dict] = None) -> str:
    """
    Builds an energy/emotion/speed-matched multi-movement soundtrack bed from all tracks in raw_input/MUSIC/.
    Broadcast-standard 48kHz Stereo WAV for Premiere Pro Track A2.
    """
    if not output_path:
        output_path = str(FINAL_EXPORT_DIR / "PREMIERE_SOUNDTRACK_BED.wav")

    try:
        from backend.pipeline.beat_sync import build_emotion_matched_soundtrack_bed
        bed_p, _ = build_emotion_matched_soundtrack_bed(
            v1_clips=v1_clips or [],
            target_duration_sec=target_duration_sec,
            output_path=output_path,
        )
        if bed_p and Path(bed_p).exists() and Path(bed_p).stat().st_size > 0:
            return bed_p
    except Exception as e_emo:
        print(f"[render_soundtrack_bed_wav] Emotion matcher fallback: {e_emo}")

    music_dir = FINAL_EXPORT_DIR / "MUSIC"
    music_dir.mkdir(parents=True, exist_ok=True)

    curated_track_names = [
        "Airport_Lounge.mp3",
        "Daily_Beetle.mp3",
        "Clean_Soul.mp3",
        "Carpe_Diem.mp3",
        "Feelin_Good.mp3",
        "Groove_Grove.mp3",
        "Bossa_Antigua.mp3",
        "Life_of_Riley.mp3",
        "Call_to_Adventure.mp3"
    ]

    # Normalize each track to 48kHz stereo WAV in final_export/MUSIC/
    normalized_wavs = []
    for idx, t_name in enumerate(curated_track_names):
        src = RAW_INPUT_DIR / "MUSIC" / t_name
        if not src.exists():
            src = RAW_INPUT_DIR / "MUSIC" / "library" / t_name
        if not src.exists():
            continue
        dest_wav = music_dir / f"{idx+1:02d}_{Path(t_name).stem}.wav"
        if not dest_wav.exists() or dest_wav.stat().st_size == 0:
            try:
                import subprocess
                cmd = [
                    FFMPEG_PATH, "-y",
                    "-i", str(src),
                    "-vn",
                    "-c:a", "pcm_s16le",
                    "-ar", "48000",
                    "-ac", "2",
                    str(dest_wav)
                ]
                subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            except Exception as e_norm:
                print(f"Notice normalizing music {t_name}: {e_norm}")
        if dest_wav.exists() and dest_wav.stat().st_size > 0:
            normalized_wavs.append(dest_wav)

    if normalized_wavs:
        concat_txt = FINAL_EXPORT_DIR / "concat_soundtracks.txt"
        lines = []
        reps = max(3, int(target_duration_sec / 1500) + 1)
        for _ in range(reps):
            for w in normalized_wavs:
                p_str = str(w).replace("\\", "/")
                lines.append(f"file '{p_str}'")
        concat_txt.write_text("\n".join(lines), encoding="utf-8")

        import subprocess
        cmd = [
            FFMPEG_PATH, "-y",
            "-f", "concat", "-safe", "0",
            "-i", str(concat_txt),
            "-t", f"{target_duration_sec:.3f}",
            "-c", "copy",
            str(output_path)
        ]
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        concat_txt.unlink(missing_ok=True)
        return str(output_path)

    # Fallback to single track if library unavailable
    if music_track_path and Path(music_track_path).exists():
        import subprocess
        cmd = [
            FFMPEG_PATH, "-y",
            "-stream_loop", "-1",
            "-i", str(music_track_path),
            "-t", f"{target_duration_sec:.3f}",
            "-vn",
            "-c:a", "pcm_s16le",
            "-ar", "48000",
            "-ac", "2",
            str(output_path)
        ]
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    return str(output_path)


def format_srt_time(seconds: float) -> str:
    """Formats float seconds into SRT timestamp format: HH:MM:SS,mmm"""
    if seconds is None or seconds < 0:
        seconds = 0.0
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int(round((seconds - int(seconds)) * 1000))
    if ms >= 1000:
        ms = 999
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def get_sequence_aligned_words(clips: list[dict], model_tier: str = "large-v3-turbo") -> list[dict]:
    """
    Extracts and timeline-aligns spoken words for each clip in the sequence.
    Offsets each clip's word timestamps to its exact head position on the timeline.
    """
    import json
    aligned_words = []
    current_head = 0.0
    tier_tag = (model_tier or "large-v3-turbo").strip().replace("/", "_")
    for idx, c in enumerate(clips):
        c_path = c.get("path", "")
        orig_path = c.get("original_path") or c_path
        p_obj = Path(orig_path)
        stem = p_obj.stem
        dur = float(c.get("duration", 4.0))
        in_pt = float(c.get("in_point", 0.0))
        out_pt = in_pt + dur

        cache_candidates = []
        if tier_tag != "large-v3-turbo":
            cache_candidates.extend([
                UPLOADS_DIR / f".transcript_cache_{stem}_{tier_tag}_roman.json",
                UPLOADS_DIR / f".transcript_cache_{stem}_{tier_tag}.json",
            ])
        cache_candidates.extend([
            UPLOADS_DIR / f".transcript_cache_{stem}_roman.json",
            UPLOADS_DIR / f".transcript_cache_{stem}.json"
        ])
        clip_words = []
        for cand in cache_candidates:
            if cand.exists():
                try:
                    with open(cand, "r", encoding="utf-8") as f_c:
                        data = json.load(f_c)
                        if data and "words" in data:
                            clip_words = data["words"]
                            break
                except Exception:
                    pass

        for w in clip_words:
            w_start = float(w.get("start", 0.0))
            w_end = float(w.get("end", w_start + 0.3))
            w_txt = (w.get("word") or w.get("word_roman") or "").strip()
            if not w_txt:
                continue
            if w_end > in_pt and w_start < out_pt:
                t_start = round(current_head + max(0.0, w_start - in_pt), 3)
                t_end = round(current_head + min(dur, w_end - in_pt), 3)
                if t_end > t_start:
                    aligned_words.append({
                        "word": w_txt,
                        "start": t_start,
                        "end": t_end,
                        "clip_idx": idx,
                        "clip_name": p_obj.name
                    })
        current_head += dur
    return aligned_words


def export_project_srt(words: list[dict] = None, output_srt_path: str = None, clips: list[dict] = None, model_tier: str = "large-v3-turbo") -> str:
    """
    Exports synchronized speech transcript words into a standard .srt subtitle file.
    Groups words into punchy, high-retention 3-4 word chunks respecting clip boundaries.
    """
    if not output_srt_path:
        output_srt_path = str(FINAL_EXPORT_DIR / "CAPTIONS.srt")

    if not words and clips:
        words = get_sequence_aligned_words(clips, model_tier=model_tier)

    if not words:
        cache_files = sorted(
            list(UPLOADS_DIR.glob(".transcript_cache_*_roman.json")) + list(UPLOADS_DIR.glob(".transcript_cache_*.json")),
            key=lambda p: p.stat().st_size,
            reverse=True
        )
        if cache_files:
            try:
                import json
                with open(cache_files[0], "r", encoding="utf-8") as f_c:
                    d = json.load(f_c)
                    if d and "words" in d:
                        words = d["words"]
            except Exception:
                pass

    active_words = [w for w in (words or []) if not w.get("deleted")]

    chunks = []
    curr = []
    for w in active_words:
        # Break chunk if crossing into a new clip
        if curr and w.get("clip_idx") is not None and curr[-1].get("clip_idx") is not None and w.get("clip_idx") != curr[-1].get("clip_idx"):
            chunks.append(curr)
            curr = []
        curr.append(w)
        word_txt = w.get("word") or w.get("word_roman") or ""
        if len(curr) >= 4 or word_txt.endswith((".", "!", "?")):
            chunks.append(curr)
            curr = []
    if curr:
        chunks.append(curr)

    srt_blocks = []
    for idx, chunk in enumerate(chunks, 1):
        s_time = format_srt_time(chunk[0].get("start", 0.0))
        e_time = format_srt_time(chunk[-1].get("end", chunk[0].get("start", 0.0) + 1.5))
        text = " ".join((w.get("word") or w.get("word_roman") or "").strip() for w in chunk)
        srt_blocks.append(f"{idx}\n{s_time} --> {e_time}\n{text}\n")

    Path(output_srt_path).parent.mkdir(parents=True, exist_ok=True)
    with open(output_srt_path, "w", encoding="utf-8") as f:
        f.write("\n".join(srt_blocks))

    return str(output_srt_path)


def pre_render_xml_collages(
    v1_clips: list[dict],
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
    force_rerender: bool = True,
    progress_callback = None
) -> list[dict]:
    """
    Groups contiguous photo clips into clusters and pre-renders them into 1080p MP4
    motion collages cycling through the 20 approved collage styles with strict 4.0s holds.
    Replaces raw photo still items with native video items on Track V1, eliminating black bars!
    """
    from backend.pipeline.collage_engine import render_collage_segment, get_next_collage_style
    from concurrent.futures import ThreadPoolExecutor

    collages_dir = FINAL_EXPORT_DIR / "COLLAGES"
    collages_dir.mkdir(parents=True, exist_ok=True)
    # Purge stale collages only when force_rerender=True so test/non-destructive exports preserve COLLAGES/
    if force_rerender:
        for old_c in collages_dir.glob("COLLAGE_*.mp4"):
            try:
                old_c.unlink()
            except Exception:
                pass
    proxies_dir = FINAL_EXPORT_DIR / "PHOTO_PROXIES"
    proxies_dir.mkdir(parents=True, exist_ok=True)
    photos_dir = FINAL_EXPORT_DIR / "PHOTOS"

    def is_photo_path(p_str: str) -> bool:
        ext = Path(p_str).suffix.lower()
        return ext in {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp"}

    clusters = []
    curr_type = None
    curr_items = []

    for c in v1_clips:
        c_path = c.get("path", "")
        is_p = is_photo_path(c_path) or c.get("is_photo", False)
        t = "PHOTO" if is_p else "VIDEO"
        if t == curr_type:
            curr_items.append(c)
        else:
            if curr_items:
                clusters.append((curr_type, curr_items))
            curr_type = t
            curr_items = [c]
    if curr_items:
        clusters.append((curr_type, curr_items))

    tasks = []
    new_v1_clips = []
    photo_cluster_counter = 0

    for c_type, items in clusters:
        if c_type == "VIDEO":
            new_v1_clips.extend(items)
            continue

        photo_cluster_counter += 1
        n_photos = len(items)

        chunks = []
        if n_photos <= 6:
            chunks.append(items)
        else:
            chunk_size = 4
            for i in range(0, n_photos, chunk_size):
                chunks.append(items[i:i + chunk_size])

        for chunk_idx, chunk_items in enumerate(chunks, 1):
            chunk_paths = []
            for item in chunk_items:
                p_obj = Path(item.get("path", ""))
                proxy_p = proxies_dir / f"{p_obj.stem}.jpg"
                if proxy_p.exists() and proxy_p.stat().st_size > 0:
                    chunk_paths.append(str(proxy_p))
                elif (photos_dir / f"{p_obj.stem}.jpg").exists():
                    chunk_paths.append(str(photos_dir / f"{p_obj.stem}.jpg"))
                else:
                    chunk_paths.append(str(p_obj))

            style_id = get_next_collage_style(len(chunk_paths))
            if len(chunk_paths) == 1:
                style_id = 5

            collage_filename = f"COLLAGE_c{photo_cluster_counter:02d}_p{chunk_idx:02d}.mp4"
            out_collage_path = collages_dir / collage_filename

            tasks.append((chunk_paths, out_collage_path, style_id))

            new_v1_clips.append({
                "id": f"v1_collage_c{photo_cluster_counter:02d}_p{chunk_idx:02d}",
                "path": str(out_collage_path),
                "name": collage_filename,
                "track": "V1",
                "duration": 4.0,
                "in_point": 0.0,
                "out_point": 4.0,
                "volume": 0,
                "noise_suppression": 0,
                "muted": False,
                "is_photo": False,
                "is_collage": True
            })

    import threading
    prog_lock = threading.Lock()
    done_cnt = 0
    total_cnt = len(tasks)

    def render_one_task(task):
        nonlocal done_cnt
        c_paths, out_p, s_id = task
        if not force_rerender and out_p.exists() and out_p.stat().st_size > 50000:
            pass
        else:
            try:
                render_collage_segment(c_paths, str(out_p), duration=4.0, style_id=s_id, is_fast=False)
            except Exception as e:
                print(f"[pre_render_xml_collages] Error rendering {out_p.name}: {e}")
        with prog_lock:
            done_cnt += 1
            cur_d = done_cnt
        if progress_callback and total_cnt > 0:
            try:
                progress_callback(step=2, current=cur_d, total=total_cnt, item_name=out_p.name, label="Collage")
            except Exception:
                pass
        return str(out_p)

    print(f"[pre_render_xml_collages] Ensuring {len(tasks)} collage MP4 videos in {collages_dir.name}...")
    if progress_callback and total_cnt > 0:
        try:
            progress_callback(step=2, current=0, total=total_cnt, item_name=tasks[0][1].name, label="Collage")
        except Exception:
            pass
    with ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(render_one_task, tasks))

    return new_v1_clips


def pre_render_xml_vertical_ambient(
    v1_clips: list[dict],
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
    force_rerender: bool = False,
    progress_callback = None
) -> list[dict]:
    """
    Scans all clips destined for Premiere Pro Track V1.
    For any video take shot vertically (height > width, e.g. 9:16 mobile footage),
    pre-renders a broadcast-quality 1080p MP4 into final_export/VERTICAL_FILL/ambient_<name>.mp4:
      - Left & Right: Live moving ambient background clone blurred and subtly darkened (eliminating black pillarboxes)
      - Center: 100% razor-sharp original vertical footage centered at native aspect ratio
      - Audio: Studio-grade 320kbps AAC preserving pristine voice fidelity and sync
    Replaces the raw vertical video on Track V1 with the 1080p ambient composite,
    ensuring a consistent, 100% widescreen master timeline across all current and future projects.
    """
    vert_fill_dir = FINAL_EXPORT_DIR / "VERTICAL_FILL"
    vert_fill_dir.mkdir(parents=True, exist_ok=True)

    tasks = []
    updated_clips = []

    for c in v1_clips:
        c_item = dict(c)
        c_path = c_item.get("path", "")
        p_obj = Path(c_path)
        if not p_obj.exists():
            if (RAW_INPUT_DIR / p_obj.name).exists():
                p_obj = RAW_INPUT_DIR / p_obj.name
            elif (FINAL_EXPORT_DIR / p_obj.name).exists():
                p_obj = FINAL_EXPORT_DIR / p_obj.name
            elif (vert_fill_dir / p_obj.name).exists():
                p_obj = vert_fill_dir / p_obj.name

        ext = p_obj.suffix.lower()
        is_photo = c_item.get("is_photo") or ext in {".jpg", ".jpeg", ".png", ".heic", ".webp"}
        is_collage = c_item.get("is_collage", False)

        # Only process video takes (not photos, not already-generated collages)
        if is_photo or is_collage:
            updated_clips.append(c_item)
            continue

        meta = probe_media(str(p_obj)) if p_obj.exists() else {}
        w = int(meta.get("width", width))
        h = int(meta.get("height", height))
        from backend.pipeline.smart_orientation import analyze_clip_orientation
        orient = analyze_clip_orientation(str(p_obj)) if p_obj.exists() else {}
        is_vert = orient.get("is_vertical", False)
        pre_t = orient.get("pre_transpose", "")

        w = int(orient.get("original_w", meta.get("width", width)))
        h = int(orient.get("original_h", meta.get("height", height)))

        # Genuine vertical (including untagged rot=0 vertical clips like IMG_2933.MOV) -> ambient side-fill
        if width >= height and is_vert:
            ambient_filename = f"ambient_{p_obj.stem}.mp4"
            out_ambient_path = vert_fill_dir / ambient_filename

            fg_w = int(round(w * (height / float(max(1, h)))))
            fg_w = max(2, (fg_w // 2) * 2)

            tasks.append((p_obj, out_ambient_path, fg_w, height, width, pre_t, True))

            c_item["path"] = str(out_ambient_path)
            c_item["name"] = ambient_filename
            c_item["is_ambient_fill"] = True
            c_item["original_path"] = str(p_obj)
            c_item["original_width"] = w
            c_item["original_height"] = h
            updated_clips.append(c_item)
        # False-rotated horizontal clips (e.g. IMG_2875.MOV, IMG_2926.MOV) -> upright landscape proxy
        elif pre_t:
            upright_filename = f"upright_{p_obj.stem}.mp4"
            out_upright_path = vert_fill_dir / upright_filename
            tasks.append((p_obj, out_upright_path, width, height, width, pre_t, False))
            c_item["path"] = str(out_upright_path)
            c_item["name"] = upright_filename
            c_item["is_ambient_fill"] = False
            c_item["original_path"] = str(p_obj)
            c_item["original_width"] = width
            c_item["original_height"] = height
            updated_clips.append(c_item)
        else:
            updated_clips.append(c_item)

    if not tasks:
        return updated_clips

    import threading
    amb_lock = threading.Lock()
    amb_done = 0
    amb_total = len(tasks)

    def render_one_ambient_task(task):
        nonlocal amb_done
        src_p, dst_p, fg_w, tgt_h, tgt_w, pre_t, use_ambient = task
        # Check if already rendered and valid
        if not force_rerender and dst_p.exists() and dst_p.stat().st_size > 50000:
            with amb_lock:
                amb_done += 1
                cur_d = amb_done
            if progress_callback and amb_total > 0:
                try:
                    progress_callback(step=2, current=cur_d, total=amb_total, item_name=dst_p.name, label="Vertical Ambient")
                except Exception:
                    pass
            return str(dst_p)

        pre_prefix = f"{pre_t}," if pre_t else ""
        if not use_ambient:
            vf = f"[0:v]{pre_prefix}scale={tgt_w}:{tgt_h}:force_original_aspect_ratio=decrease,pad={tgt_w}:{tgt_h}:(ow-iw)/2:(oh-ih)/2,format=yuv420p[vout]"
        else:
            vf = (
                f"[0:v]{pre_prefix}split[fg][bg];"
                f"[bg]scale=480:270:force_original_aspect_ratio=increase,crop=480:270,boxblur=15:2,scale={tgt_w}:{tgt_h},eq=brightness=-0.15[bg_blur];"
                f"[fg]scale={fg_w}:{tgt_h}:force_original_aspect_ratio=decrease[fg_scaled];"
                f"[bg_blur][fg_scaled]overlay=(W-w)/2:(H-h)/2,format=yuv420p[vout]"
            )
        from backend.pipeline.voice_leveler import get_speaker_loudness_target
        _, target_lufs, _ = get_speaker_loudness_target(str(src_p))
        cmd = [
            FFMPEG_PATH, "-y",
            "-i", str(src_p),
            "-filter_complex", vf,
            "-map", "[vout]", "-map", "0:a:0?",
            "-af", f"highpass=f=85:poles=2,dynaudnorm=f=150:g=15:p=0.90:m=12.0:r=0.5,loudnorm=I={target_lufs:.1f}:TP=-1.5:LRA=7",
            "-r", "30", "-fps_mode", "cfr",
            "-c:v", "libx264", "-preset", "superfast", "-crf", "19",
            "-pix_fmt", "yuv420p", "-video_track_timescale", "30000",
            "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "192k",
            "-sn", "-dn",
            "-movflags", "+faststart",
            str(dst_p)
        ]
        try:
            subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            print(f"[pre_render_xml_vertical_ambient] Successfully rendered Premiere-clean MP4: {dst_p.name}")
        except Exception as e:
            print(f"[pre_render_xml_vertical_ambient] Error rendering {dst_p.name}: {e}")
        with amb_lock:
            amb_done += 1
            cur_d = amb_done
        if progress_callback and amb_total > 0:
            try:
                progress_callback(step=2, current=cur_d, total=amb_total, item_name=dst_p.name, label="Vertical Ambient")
            except Exception:
                pass
        return str(dst_p)

    print(f"[pre_render_xml_vertical_ambient] Rendering {len(tasks)} vertical video takes with ambient side-fill in {vert_fill_dir.name}...")
    if progress_callback and amb_total > 0:
        try:
            progress_callback(step=2, current=0, total=amb_total, item_name=tasks[0][1].name, label="Vertical Ambient")
        except Exception:
            pass
    with ThreadPoolExecutor(max_workers=6) as ex:
        list(ex.map(render_one_ambient_task, tasks))

    return updated_clips


def render_hormuzi_overlay_mov(
    clips: list[dict],
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
    output_path: str = None,
    caption_styles_active: list[str] = None,
    model_tier: str = "large-v3-turbo",
    force_rerender: bool = False
) -> str:
    """
    Renders an animated transparent QuickTime MOV (QuickTime Animation with 32-bit alpha)
    containing word-by-word bouncing Hormozi kinetic captions.
    Engineered for 1-click native compositing in Adobe Premiere Pro on Track V3!
    Guarantees both PREMIERE_HORMUZI_CAPTIONS.ass and PREMIERE_HORMUZI_CAPTIONS.mov
    are ALWAYS generated for the COMPLETE sequence duration.
    """
    if not output_path:
        output_path = str(FINAL_EXPORT_DIR / "PREMIERE_HORMUZI_CAPTIONS.mov")

    out_p_obj = Path(output_path)
    if not force_rerender and not caption_styles_active and out_p_obj.exists() and out_p_obj.stat().st_size > 100_000_000:
        meta_exist = probe_media(str(output_path))
        exist_dur = float(meta_exist.get("duration", 0.0))
        total_sec_check = sum(float(c.get("duration", 4.0)) for c in clips)
        if exist_dur > 100.0 and abs(exist_dur - total_sec_check) < 10.0:
            print(f"[render_hormuzi_overlay_mov] Reusing verified full-duration captions MOV: {output_path} ({exist_dur:.1f}s)")
            return str(output_path)

    from backend.pipeline.hyperframe_captions import generate_ass_subtitles
    import subprocess
    import re
    import math
    from concurrent.futures import ThreadPoolExecutor

    words = get_sequence_aligned_words(clips, model_tier=model_tier)
    if not words:
        cache_files = sorted(
            list(UPLOADS_DIR.glob(".transcript_cache_*_roman.json")) + list(UPLOADS_DIR.glob(".transcript_cache_*.json")),
            key=lambda p: p.stat().st_size,
            reverse=True
        )
        if cache_files:
            try:
                import json
                with open(cache_files[0], "r", encoding="utf-8") as f_c:
                    data = json.load(f_c)
                    words = data.get("words", [])
            except Exception:
                pass

    total_sec = sum(float(c.get("duration", 4.0)) for c in clips)
    total_sec = max(2.0, total_sec)

    # 1. ALWAYS generate PREMIERE_HORMUZI_CAPTIONS.ass for full scope
    ass_path = FINAL_EXPORT_DIR / "PREMIERE_HORMUZI_CAPTIONS.ass"
    if words:
        generate_ass_subtitles(
            words=words,
            style_name="hormozi",
            output_path=str(ass_path),
            cuts=None,
            video_path=None,
            style_names=caption_styles_active
        )
    else:
        ass_path.write_text(
            "[Script Info]\nTitle: PREMIERE_HORMUZI_CAPTIONS\nScriptType: v4.00+\nWrapStyle: 0\nPlayResX: 1920\nPlayResY: 1080\n\n"
            "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            "Style: Default,Impact,80,&H0000FFFF,&H00000000,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,5,2,2,10,10,120,1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n",
            encoding="utf-8"
        )

    # 2. ALWAYS generate PREMIERE_HORMUZI_CAPTIONS.mov for COMPLETE sequence duration
    # Complete scope matching the full master sequence duration!
    mov_dur = total_sec

    # Parse ASS file for parallel chunking
    content = ass_path.read_text(encoding="utf-8")
    header = []
    events = []
    is_events = False
    for line in content.splitlines():
        if line.strip() == "[Events]":
            is_events = True
            header.append(line)
            continue
        if not is_events:
            header.append(line)
        elif line.startswith("Format:"):
            header.append(line)
        elif line.startswith("Dialogue:"):
            events.append(line)

    def parse_ass_time(t_str: str) -> float:
        parts = t_str.split(":")
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])

    def fmt_ass_time(sec: float) -> str:
        h = int(sec // 3600)
        m = int((sec % 3600) // 60)
        s = sec % 60
        return f"{h}:{m:02d}:{s:05.2f}"

    def make_chunk_ass(start_sec: float, end_sec: float, out_p: Path):
        chunk_events = []
        for ev in events:
            m = re.match(r"Dialogue:\s*(\d+),([^,]+),([^,]+),(.*)", ev)
            if m:
                layer, s_str, e_str, rest = m.groups()
                s_val = parse_ass_time(s_str)
                e_val = parse_ass_time(e_str)
                if e_val >= start_sec and s_val < end_sec:
                    new_s = max(0.0, s_val - start_sec)
                    new_e = max(0.0, e_val - start_sec)
                    chunk_events.append(f"Dialogue: {layer},{fmt_ass_time(new_s)},{fmt_ass_time(new_e)},{rest}")
        full_text = "\n".join(header) + "\n" + "\n".join(chunk_events) + "\n"
        out_p.write_text(full_text, encoding="utf-8")

    # If short (<= 180s), render in one pass
    fonts_dir = Path(__file__).resolve().parent.parent / "assets" / "fonts"
    fonts_opt = ""
    if fonts_dir.exists():
        esc_fdir = str(fonts_dir.resolve()).replace("\\", "/").replace(":", r"\:")
        fonts_opt = f":fontsdir='{esc_fdir}'"

    if mov_dur <= 180.0:
        escaped_ass = str(ass_path.resolve()).replace("\\", "/").replace(":", r"\:")
        vf_arg = "ass=filename=" + chr(39) + escaped_ass + chr(39) + fonts_opt + ":alpha=1"
        cmd = [
            FFMPEG_PATH, "-y",
            "-threads", "0",
            "-f", "lavfi", "-i", f"color=c=black@0.0:s={width}x{height}:r={fps}:d={mov_dur:.2f},format=rgba",
            "-vf", vf_arg,
            "-c:v", "qtrle",
            "-pix_fmt", "argb",
            str(output_path)
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=int(mov_dur * 1.5) + 60)
            if res.returncode == 0 and Path(output_path).exists():
                return str(output_path)
        except Exception as e:
            print(f"[render_hormuzi_overlay_mov] Single-pass error: {e}")
    else:
        # Multi-chunk parallel render for maximum speed (chunk size ~120s across 6 workers)
        chunk_sec = 120.0
        n_chunks = max(2, math.ceil(mov_dur / chunk_sec))
        chunk_defs = []

        for k in range(n_chunks):
            t_start = k * chunk_sec
            t_end = min(mov_dur, (k + 1) * chunk_sec)
            c_dur = t_end - t_start
            if c_dur <= 0.05:
                continue
            chunk_ass = UPLOADS_DIR / f".tmp_chunk_{k:02d}.ass"
            chunk_mov = UPLOADS_DIR / f".tmp_chunk_{k:02d}.mov"
            make_chunk_ass(t_start, t_end, chunk_ass)
            chunk_defs.append((chunk_ass, chunk_mov, c_dur))

        def render_chunk_worker(c_def):
            c_ass, c_mov, c_dur = c_def
            esc = str(c_ass.resolve()).replace("\\", "/").replace(":", r"\:")
            vf = f"ass=filename=\'{esc}\'{fonts_opt}:alpha=1"
            cmd_c = [
                FFMPEG_PATH, "-y",
                "-threads", "0",
                "-f", "lavfi", "-i", f"color=c=black@0.0:s={width}x{height}:r={fps}:d={c_dur:.2f},format=rgba",
                "-vf", vf,
                "-c:v", "qtrle",
                "-pix_fmt", "argb",
                str(c_mov)
            ]
            subprocess.run(cmd_c, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            return str(c_mov)

        try:
            print(f"[render_hormuzi_overlay_mov] Rendering {len(chunk_defs)} caption chunks in parallel ({mov_dur:.1f}s total)...")
            with ThreadPoolExecutor(max_workers=min(len(chunk_defs), 6)) as pool:
                list(pool.map(render_chunk_worker, chunk_defs))

            # Fast lossless concat
            concat_list_file = UPLOADS_DIR / ".tmp_concat_captions.txt"
            concat_lines = [f"file \'{Path(c_mov).resolve()}\'" for _, c_mov, _ in chunk_defs]
            concat_list_file.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

            cmd_cat = [
                FFMPEG_PATH, "-y",
                "-f", "concat", "-safe", "0",
                "-i", str(concat_list_file),
                "-c", "copy",
                str(output_path)
            ]
            subprocess.run(cmd_cat, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)

            # Cleanup temp chunk files
            for c_ass, c_mov, _ in chunk_defs:
                try:
                    c_ass.unlink(missing_ok=True)
                    c_mov.unlink(missing_ok=True)
                except Exception:
                    pass
            concat_list_file.unlink(missing_ok=True)

            if Path(output_path).exists() and Path(output_path).stat().st_size > 0:
                print(f"[render_hormuzi_overlay_mov] Successfully rendered full-scope captions MOV: {output_path} ({Path(output_path).stat().st_size / (1024*1024):.1f} MB)")
                return str(output_path)
        except Exception as ex_chunks:
            print(f"[render_hormuzi_overlay_mov] Chunk parallel error: {ex_chunks}")

    # Fallback guarantee: if render failed or timed out, create a valid transparent MOV matching mov_dur so the file is never missing
    if not Path(output_path).exists() or Path(output_path).stat().st_size == 0:
        try:
            fallback_cmd = [
                FFMPEG_PATH, "-y",
                "-f", "lavfi", "-i", f"color=c=black@0.0:s={width}x{height}:r={fps}:d={mov_dur:.2f},format=rgba",
                "-c:v", "qtrle", "-pix_fmt", "argb",
                str(output_path)
            ]
            subprocess.run(fallback_cmd, capture_output=True, text=True, timeout=120)
        except Exception:
            pass

    return str(output_path) if Path(output_path).exists() else ""


def pre_render_xml_video_collages(
    v1_clips: list[dict],
    video_collage_count: int = 0,
    collage_duration: float = 4.0,
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
    force_rerender: bool = True,
    progress_callback = None,
) -> list[dict]:
    """
    Permanently integrates the Stage 0 user-selected video collages into Track V1.
    For each selected >10s video clip (evenly spaced across the vlog, cycling through the
    20 distinct vlogger-centered styles), renders a 1080p MP4 into final_export/VIDEO_COLLAGES/
    and places it cleanly at the head of that clip (0..4.0s) while keeping the remainder
    of the original clip right after it (preserving audio & sync).
    """
    count = max(0, min(20, int(video_collage_count or 0)))
    if count <= 0:
        return v1_clips

    from backend.pipeline.video_collage_engine import (
        VIDEO_COLLAGE_STYLES_CATALOG,
        render_video_collage_segment,
    )

    out_dir = FINAL_EXPORT_DIR / "VIDEO_COLLAGES"
    out_dir.mkdir(parents=True, exist_ok=True)
    if force_rerender:
        for old_vc in out_dir.glob("AUTO_VCOLLAGE_*.mp4"):
            try:
                old_vc.unlink()
            except Exception:
                pass

    # Collect eligible >10s non-photo, non-collage video clips in chronological order
    eligible_indices = []
    for i, c in enumerate(v1_clips):
        if c.get("is_photo") or c.get("is_collage") or c.get("is_video_collage"):
            continue
        p = Path(c.get("path", ""))
        if not p.exists():
            continue
        dur = float(c.get("duration", 0.0) or 0.0)
        if dur > 10.0:
            eligible_indices.append(i)

    if not eligible_indices:
        return v1_clips

    target_n = min(count, len(eligible_indices))
    chosen_map: dict[int, tuple[int, int, str]] = {}
    for k in range(target_n):
        pos = int((k * len(eligible_indices)) / max(1, target_n))
        clip_idx = eligible_indices[pos]
        style_id = (k % 20) + 1
        style_name = VIDEO_COLLAGE_STYLES_CATALOG[style_id]["name"]
        chosen_map[clip_idx] = (k + 1, style_id, style_name)

    # Parallelize 1080p video collage rendering (max_workers=4 keeps 8-thread CPU saturated ~3x faster)
    import threading
    from concurrent.futures import ThreadPoolExecutor

    vc_jobs = []
    for i, c in enumerate(v1_clips):
        if i not in chosen_map:
            continue
        order_idx, style_id, style_name = chosen_map[i]
        style_slug = style_name.replace(" ", "_").replace("/", "_")
        out_name = f"AUTO_VCOLLAGE_{order_idx:02d}_S{style_id:02d}_{style_slug}.mp4"
        out_path = out_dir / out_name
        vc_jobs.append((i, c, order_idx, style_id, style_name, out_name, out_path))

    vc_lock = threading.Lock()
    done = 0

    def _render_vc_worker(job):
        nonlocal done
        i, c, order_idx, style_id, style_name, out_name, out_path = job
        try:
            if force_rerender or not out_path.exists() or out_path.stat().st_size == 0:
                render_video_collage_segment(
                    [c["path"]],
                    output_path=str(out_path),
                    duration=float(collage_duration),
                    style_id=style_id,
                    is_fast=False,
                )
            ok = out_path.exists() and out_path.stat().st_size > 0
        except Exception as e:
            print(f"[VideoCollage] Skipped {out_name} for {Path(c.get('path','')).name}: {e}")
            ok = False
        with vc_lock:
            done += 1
            cur_d = done
        if progress_callback:
            try:
                progress_callback(step=2, current=cur_d, total=target_n, item_name=out_name, label="Video Collage")
            except Exception:
                pass
        return (i, ok)

    if progress_callback and target_n > 0:
        try:
            progress_callback(step=2, current=0, total=target_n, item_name=vc_jobs[0][5] if vc_jobs else "", label="Video Collage")
        except Exception:
            pass

    results_by_idx: dict[int, bool] = {}
    with ThreadPoolExecutor(max_workers=min(4, max(1, len(vc_jobs)))) as pool:
        for i_res, ok_res in pool.map(_render_vc_worker, vc_jobs):
            results_by_idx[i_res] = ok_res

    updated = []
    for i, c in enumerate(v1_clips):
        if i not in chosen_map:
            updated.append(c)
            continue

        order_idx, style_id, style_name = chosen_map[i]
        style_slug = style_name.replace(" ", "_").replace("/", "_")
        out_name = f"AUTO_VCOLLAGE_{order_idx:02d}_S{style_id:02d}_{style_slug}.mp4"
        out_path = out_dir / out_name

        if results_by_idx.get(i) and out_path.exists() and out_path.stat().st_size > 0:
            vc_item = {
                "id": f"vc_{order_idx:02d}",
                "path": str(out_path),
                "name": out_name,
                "track": "V1",
                "in_point": 0.0,
                "out_point": float(collage_duration),
                "duration": float(collage_duration),
                "volume": c.get("volume", 100),
                "noise_suppression": c.get("noise_suppression", 75),
                "muted": c.get("muted", False),
                "is_video_collage": True,
                "source_clip": Path(c.get("path", "")).name,
                "style_id": style_id,
                "style_name": style_name,
            }
            updated.append(vc_item)

            rem = dict(c)
            orig_dur = float(rem.get("duration", 0.0) or 0.0)
            if rem.get("keep_segments"):
                trimmed_ks = []
                for s_t, e_t in rem["keep_segments"]:
                    s_f, e_f = float(s_t), float(e_t)
                    if e_f <= float(collage_duration) + 0.1:
                        continue
                    trimmed_ks.append((max(s_f, float(collage_duration)), e_f))
                rem["keep_segments"] = trimmed_ks
                if trimmed_ks:
                    updated.append(rem)
            elif orig_dur > float(collage_duration) + 0.25:
                rem["in_point"] = float(collage_duration)
                rem["out_point"] = orig_dur
                rem["duration"] = round(orig_dur - float(collage_duration), 3)
                updated.append(rem)
        else:
            updated.append(c)

    return updated


def slice_continuous_tracks_to_v1_boundaries(seq: ET.Element) -> None:
    """
    Split continuous overlay/music clipitems on Track V2 (Title), Track V3 (Captions),
    and Track A2 (Music) at every Track V1 clip boundary so trimming/cutting/ripple-deleting
    V1+A1 keeps Title, Captions, and Music 100% locked and in sync.
    """
    import copy

    vtracks = seq.findall(".//video/track")
    atracks = seq.findall(".//audio/track")
    if not vtracks:
        return

    v1_bounds = []
    for ci in vtracks[0].findall("clipitem"):
        st = int(ci.findtext("start") or 0)
        en = int(ci.findtext("end") or 0)
        if en > st:
            v1_bounds.append((st, en))
    if not v1_bounds:
        return

    target_tracks = []
    if len(vtracks) >= 2:
        target_tracks.append(("v2", vtracks[1]))
    if len(vtracks) >= 3:
        target_tracks.append(("v3", vtracks[2]))
    if len(atracks) >= 2:
        target_tracks.append(("a2", atracks[1]))

    for tlabel, tr in target_tracks:
        orig_items = list(tr.findall("clipitem"))
        if not orig_items:
            continue
        new_items = []
        slice_idx = 1
        for ci in orig_items:
            c_st = int(ci.findtext("start") or 0)
            c_en = int(ci.findtext("end") or 0)
            c_in = int(ci.findtext("in") or 0)
            overlaps = [(max(c_st, vst), min(c_en, ven)) for vst, ven in v1_bounds if min(c_en, ven) > max(c_st, vst)]
            if len(overlaps) <= 1:
                new_items.append(ci)
                continue

            file_el = ci.find("file")
            file_id = file_el.get("id") if file_el is not None else None
            first_slice = True
            for seg_st, seg_en in overlaps:
                seg_dur = seg_en - seg_st
                seg_in = c_in + (seg_st - c_st)
                seg_out = seg_in + seg_dur
                sc = copy.deepcopy(ci)
                sc.set("id", f"clipitem-{tlabel}-slice-{slice_idx}")
                slice_idx += 1
                for tag, val in (("start", seg_st), ("end", seg_en), ("in", seg_in), ("out", seg_out)):
                    el = sc.find(tag)
                    if el is not None:
                        el.text = str(val)
                if not first_slice and file_id:
                    fe = sc.find("file")
                    if fe is not None:
                        for ch in list(fe):
                            fe.remove(ch)
                        fe.set("id", file_id)
                first_slice = False
                for param in sc.findall(".//filter//parameter"):
                    kfs = list(param.findall("keyframe"))
                    if kfs:
                        for kf in kfs:
                            w_el = kf.find("when")
                            if w_el is not None:
                                w_val = int(float(w_el.text or 0))
                                if seg_st <= w_val <= seg_en:
                                    w_el.text = str(w_val - seg_st)
                                else:
                                    param.remove(kf)
                new_items.append(sc)
        for ci in orig_items:
            tr.remove(ci)
        for ci in new_items:
            tr.append(ci)

    v1_list = list(vtracks[0].findall("clipitem"))
    v2_map = {(int(c.findtext("start") or 0), int(c.findtext("end") or 0)): (idx + 1, c) for idx, c in enumerate(vtracks[1].findall("clipitem"))} if len(vtracks) >= 2 else {}
    v3_map = {(int(c.findtext("start") or 0), int(c.findtext("end") or 0)): (idx + 1, c) for idx, c in enumerate(vtracks[2].findall("clipitem"))} if len(vtracks) >= 3 else {}
    a1_map = {(int(c.findtext("start") or 0), int(c.findtext("end") or 0)): (idx + 1, c) for idx, c in enumerate(atracks[0].findall("clipitem"))} if len(atracks) >= 1 else {}
    a2_map = {(int(c.findtext("start") or 0), int(c.findtext("end") or 0)): (idx + 1, c) for idx, c in enumerate(atracks[1].findall("clipitem"))} if len(atracks) >= 2 else {}

    for v1_idx, v1_ci in enumerate(v1_list, 1):
        key = (int(v1_ci.findtext("start") or 0), int(v1_ci.findtext("end") or 0))
        members = [("video", 1, v1_idx, v1_ci)]
        if key in v2_map:
            members.append(("video", 2, v2_map[key][0], v2_map[key][1]))
        if key in v3_map:
            members.append(("video", 3, v3_map[key][0], v3_map[key][1]))
        if key in a1_map:
            members.append(("audio", 1, a1_map[key][0], a1_map[key][1]))
        if key in a2_map:
            members.append(("audio", 2, a2_map[key][0], a2_map[key][1]))
        if len(members) <= 1:
            continue
        for _, _, _, target_ci in members:
            for old_lk in list(target_ci.findall("link")):
                target_ci.remove(old_lk)
            for mtype, tidx, cidx, m_ci in members:
                lk = ET.SubElement(target_ci, "link")
                ET.SubElement(lk, "linkclipref").text = m_ci.get("id", "")
                ET.SubElement(lk, "mediatype").text = mtype
                ET.SubElement(lk, "trackindex").text = str(tidx)
                ET.SubElement(lk, "clipindex").text = str(cidx)
                if mtype == "audio":
                    ET.SubElement(lk, "groupindex").text = "1"


def export_premiere_fcp_xml(
    clips: list[dict],
    output_xml_path: str = None,
    sequence_name: str = "Anirban_Premiere_Master_Sequence",
    fps: int = 30,
    aspect_ratio: str = "16:9",
    title_text: str = "",
    music_track_name: str = "Airport_Lounge.mp3",
    ducking_depth_pct: float = 75.0,
    ensure_min_clips: int = 10,
    force_rerender_collages: bool = True,
    force_rerender_vertical: bool = False,
    video_collage_count: int = 0,
    render_caption_mov: bool = True,
    lower_thirds: list[dict] = None,
    include_social_cta: bool = True,
    progress_callback = None,
    caption_styles_active: list[str] = None,
    model_tier: str = "large-v3-turbo"
) -> str:
    """
    Generates a full, 100% broadcast-compliant Apple Final Cut Pro XML (xmeml version 4/5)
    file specifically engineered for seamless 1-click import into Adobe Premiere Pro 2024 / 2025 / 2026.
    Includes:
    - Multi-cut video track (V1) with 10 clips
    - Graphic title overlay track (V2) referencing PREMIERE_TITLE_OVERLAY.png
    - Native editable text generator track (V3)
    - Cleaned dialogue track (A1) linked 1:1 with V1, equipped with Studio DeNoise & Audio Levels filters
    - Keyframed background music track (A2) with strictly-monotonic auto-ducking envelopes
    """
    if not output_xml_path:
        output_xml_path = str(FINAL_EXPORT_DIR / "PREMIERE_PRO_PROJECT.xml")

    # Dimensions
    if aspect_ratio == "9:16":
        width, height = 1080, 1920
    else:
        width, height = 1920, 1080

    v1_clips = [c for c in clips if c.get("track") == "V1"]
    if not v1_clips:
        v1_clips = [c for c in clips if not c.get("track") or c.get("track") in ("V1", "V2")]
    if not v1_clips:
        v1_clips = [dict(c) for c in clips]

    # Ensure at least 10 clips if raw_input directory has footage
    if len(v1_clips) < ensure_min_clips and RAW_INPUT_DIR.exists():
        existing_names = {Path(c.get("path", "")).name for c in v1_clips if c.get("path")}
        from backend.config import SUPPORTED_VIDEO_EXTS
        raw_vids = sorted([
            f for f in RAW_INPUT_DIR.iterdir()
            if f.is_file() and f.suffix.lower() in SUPPORTED_VIDEO_EXTS
        ])
        for f in raw_vids:
            if f.name not in existing_names:
                m_vid = probe_media(str(f))
                v_dur = float(m_vid.get("duration", 0.0)) if m_vid else 0.0
                actual_v_dur = v_dur if v_dur > 0.1 else 4.0
                v1_clips.append({
                    "id": f"v1_clip_{len(v1_clips)+1}",
                    "path": str(f),
                    "name": f.name,
                    "track": "V1",
                    "in_point": 0.0,
                    "duration": actual_v_dur,
                    "out_point": actual_v_dur,
                    "volume": 100,
                    "noise_suppression": 75,
                    "muted": False
                })
                existing_names.add(f.name)
                if len(v1_clips) >= ensure_min_clips:
                    break

    # Strictly enforce 100% chronological ordering for main vlog clips, keeping 30s intro pinned at 0:00
    from backend.pipeline.multi_clip_stitcher import extract_clip_timestamp
    intro_v1 = [c for c in v1_clips if c.get("is_intro_30s")]
    rest_v1 = sorted(
        [c for c in v1_clips if not c.get("is_intro_30s")],
        key=lambda c: (extract_clip_timestamp(Path(c.get("path", ""))), Path(c.get("path", "")).name.lower())
    )
    v1_clips = intro_v1 + rest_v1

    # Strictly enforce:
    # 1. Every video clip imports at its 100% full, uncut camera duration.
    # 2. Photos receive a standard 4.0-second hold.
    # 3. Apple HEIC photos are auto-converted to high-res JPGs for 100% Premiere Pro Windows compatibility.
    sanitized_v1 = []
    photos_dir = FINAL_EXPORT_DIR / "PHOTOS"
    photos_dir.mkdir(parents=True, exist_ok=True)

    for c in v1_clips:
        c_item = dict(c)
        c_path = c_item.get("path", "")
        p_obj = Path(c_path)
        if not p_obj.exists():
            if (RAW_INPUT_DIR / p_obj.name).exists():
                p_obj = RAW_INPUT_DIR / p_obj.name
                c_item["path"] = str(p_obj)
            elif (FINAL_EXPORT_DIR / p_obj.name).exists():
                p_obj = FINAL_EXPORT_DIR / p_obj.name
                c_item["path"] = str(p_obj)

        ext = p_obj.suffix.lower()
        is_photo = ext in {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp"}

        # Consolidate all photos into final_export/PHOTOS/ for a 100% self-contained export
        if is_photo:
            if ext in {".heic", ".heif", ".webp"}:
                jpg_target = photos_dir / f"{p_obj.stem}.jpg"
                if not jpg_target.exists() or jpg_target.stat().st_size == 0:
                    try:
                        import subprocess
                        cmd = [FFMPEG_PATH, "-y", "-i", str(p_obj), "-q:v", "2", str(jpg_target)]
                        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
                    except Exception as ex_conv:
                        print(f"Notice converting {p_obj.name} to JPG: {ex_conv}")
                if jpg_target.exists() and jpg_target.stat().st_size > 0:
                    p_obj = jpg_target
                    c_item["path"] = str(jpg_target)
                    c_item["name"] = jpg_target.name
                    ext = ".jpg"
            else:
                target_photo = photos_dir / p_obj.name
                if not target_photo.exists() or target_photo.stat().st_size == 0:
                    try:
                        import shutil
                        shutil.copy2(str(p_obj), str(target_photo))
                    except Exception as ex_cp:
                        print(f"Notice copying {p_obj.name} to PHOTOS: {ex_cp}")
                if target_photo.exists() and target_photo.stat().st_size > 0:
                    p_obj = target_photo
                    c_item["path"] = str(target_photo)
                    c_item["name"] = target_photo.name

        meta = probe_media(str(p_obj)) if p_obj.exists() else {}
        raw_dur = float(meta.get("duration", 0.0)) if meta else 0.0

        if is_photo:
            c_item["duration"] = 4.0
            c_item["in_point"] = 0.0
            c_item["out_point"] = 4.0
        else:
            actual_dur = raw_dur if raw_dur > 0.1 else float(c_item.get("duration", 4.0))
            c_item["duration"] = actual_dur
            c_item["in_point"] = 0.0
            c_item["out_point"] = actual_dur
        sanitized_v1.append(c_item)
    v1_clips = sanitized_v1

    # Pre-render photo clusters into 1080p MP4 collages cycling through the 20 approved styles
    # Replaces raw still photos on Track V1 with motion video collages (strict 4.0s hold each)
    v1_clips = pre_render_xml_collages(v1_clips, width=width, height=height, fps=fps, force_rerender=force_rerender_collages, progress_callback=progress_callback)

    # Pre-render vertical video takes into 1080p MP4s with ambient blurred side-fill wings (Option A)
    # Replaces raw vertical videos on Track V1 with 1080p widescreen composites (zero black bars!)
    v1_clips = pre_render_xml_vertical_ambient(v1_clips, width=width, height=height, fps=fps, force_rerender=force_rerender_vertical, progress_callback=progress_callback)

    # Pre-render user-selected Stage 0 vlogger-centered video collages (clips >10s, cycling 20 styles)
    # Placed at the head (0..4.0s) of evenly spaced clips while preserving remainder & A1 audio sync
    v1_clips = pre_render_xml_video_collages(
        v1_clips,
        video_collage_count=video_collage_count,
        collage_duration=4.0,
        width=width,
        height=height,
        fps=fps,
        force_rerender=force_rerender_collages,
        progress_callback=progress_callback,
    )

    # Expand approved keep_segments (fillers, >1s silences, & approved retakes already trimmed!)
    expanded_v1 = []
    for c in v1_clips:
        keep_segs = c.get("keep_segments")
        if keep_segs and not c.get("is_photo") and not c.get("is_collage") and not c.get("is_video_collage"):
            for seg_s, seg_e in keep_segs:
                seg_dur = round(float(seg_e) - float(seg_s), 3)
                if seg_dur < 0.1:
                    continue
                sub_c = dict(c)
                sub_c["in_point"] = float(seg_s)
                sub_c["out_point"] = float(seg_e)
                sub_c["duration"] = seg_dur
                sub_c.pop("keep_segments", None)
                expanded_v1.append(sub_c)
        else:
            expanded_v1.append(c)
    if expanded_v1:
        v1_clips = expanded_v1

    # Calculate total duration in frames
    total_frames = 0
    for c in v1_clips:
        dur_sec = float(c.get("duration", 4.0))
        total_frames += int(round(dur_sec * fps))
    total_frames = max(fps * 5, total_frames)

    root = ET.Element("xmeml", version="4")
    seq = ET.SubElement(root, "sequence", id="sequence-1")
    ET.SubElement(seq, "name").text = sequence_name
    ET.SubElement(seq, "duration").text = str(total_frames)

    rate = ET.SubElement(seq, "rate")
    ET.SubElement(rate, "timebase").text = str(fps)
    ET.SubElement(rate, "ntsc").text = "FALSE"

    tc = ET.SubElement(seq, "timecode")
    tc_rate = ET.SubElement(tc, "rate")
    ET.SubElement(tc_rate, "timebase").text = str(fps)
    ET.SubElement(tc_rate, "ntsc").text = "FALSE"
    ET.SubElement(tc, "string").text = "00:00:00:00"
    ET.SubElement(tc, "frame").text = "0"
    ET.SubElement(tc, "displayformat").text = "NDF"

    media = ET.SubElement(seq, "media")

    # ================= VIDEO TRACKS =================
    video = ET.SubElement(media, "video")
    v_format = ET.SubElement(video, "format")
    sample_char = ET.SubElement(v_format, "samplecharacteristics")
    sc_rate = ET.SubElement(sample_char, "rate")
    ET.SubElement(sc_rate, "timebase").text = str(fps)
    ET.SubElement(sc_rate, "ntsc").text = "FALSE"
    ET.SubElement(sample_char, "width").text = str(width)
    ET.SubElement(sample_char, "height").text = str(height)
    ET.SubElement(sample_char, "anamorphic").text = "FALSE"
    ET.SubElement(sample_char, "pixelaspectratio").text = "square"
    ET.SubElement(sample_char, "fielddominance").text = "none"
    ET.SubElement(sample_char, "colordepth").text = "24"

    # --- TRACK 1 (V1 Master Video) ---
    track_v1 = ET.SubElement(video, "track")
    ET.SubElement(track_v1, "enabled").text = "TRUE"
    ET.SubElement(track_v1, "locked").text = "FALSE"
    current_head_frame = 0

    # Store clip metadata for linking with audio track
    clip_records = []
    a1_counter = 0

    for idx, c in enumerate(v1_clips):
        c_path = c.get("path", "")
        p_obj = Path(c_path)
        if not p_obj.exists():
            if (RAW_INPUT_DIR / p_obj.name).exists():
                p_obj = RAW_INPUT_DIR / p_obj.name
            elif (FINAL_EXPORT_DIR / p_obj.name).exists():
                p_obj = FINAL_EXPORT_DIR / p_obj.name

        meta = probe_media(str(p_obj)) if p_obj.exists() else {}
        ext = p_obj.suffix.lower()
        is_photo = ext in {".jpg", ".jpeg", ".png", ".heic", ".webp"}
        dur_sec = float(c.get("duration", 4.0 if is_photo else 10.0))
        meta_dur = float(meta.get("duration", 0.0)) if meta else 0.0
        file_dur = meta_dur if meta_dur > dur_sec else dur_sec
        file_frames = max(1, int(round(file_dur * fps)))

        in_sec = float(c.get("in_point", 0.0))
        out_sec = in_sec + dur_sec

        in_frame = int(round(in_sec * fps))
        out_frame = int(round(out_sec * fps))
        dur_frame = max(1, out_frame - in_frame)

        start_frame = current_head_frame
        end_frame = current_head_frame + dur_frame
        current_head_frame = end_frame

        clip_id_v = f"clipitem-v1-{idx+1}"
        clip_id_a = f"clipitem-a1-{idx+1}"
        file_id = f"file-{idx+1}"
        master_id = f"masterclip-{idx+1}"

        is_vcollage = bool(c.get("is_video_collage", False)) or ("AUTO_VCOLLAGE_" in p_obj.name)
        has_zero_speech = (c.get("word_count") is not None and int(c.get("word_count", 0)) == 0)
        is_muted = bool(c.get("muted", False)) or is_vcollage or has_zero_speech
        vol_pct = float(c.get("volume", 100))
        # Roadside/ambient noise reduction preset: Premiere Reduce Noise 5.0, Rumble 3.0
        denoise_pct = float(c.get("noise_suppression", 80))
        has_a1_link = (not is_photo and not bool(c.get("is_collage", False)) and not bool(c.get("v1_only", False)))
        speech_spans = None
        if has_a1_link and not is_muted:
            from backend.pipeline.voice_leveler import compute_speech_gate_spans, get_speaker_loudness_target
            src_media = str(c.get("original_path") or p_obj)
            gate_status, gate_spans = compute_speech_gate_spans(
                src_media, in_frame / float(fps), out_frame / float(fps)
            )
            if gate_status == "MUTE_ALL":
                is_muted = True
                vol_pct = 0.0
            elif gate_status == "GATED_PARTIAL":
                speech_spans = gate_spans
            if not is_muted and c.get("volume") is None:
                _, _, spk_vol = get_speaker_loudness_target(src_media)
                if spk_vol <= 0.0:
                    is_muted = True
                    vol_pct = 0.0
                else:
                    vol_pct = round(spk_vol * 100.0, 1)
        if has_a1_link:
            a1_counter += 1
            a1_idx = a1_counter
        else:
            a1_idx = None

        is_trimmed_edit = (not is_photo and not bool(c.get("is_collage", False)) and not is_vcollage) and ((in_frame > 0) or (out_frame < file_frames - 1))
        label_name = c.get("label_name") or ("Mango" if is_vcollage else ("Rose" if is_trimmed_edit else None))

        clip_records.append({
            "idx": idx + 1,
            "a1_idx": a1_idx,
            "p_obj": p_obj,
            "meta": meta,
            "file_id": file_id,
            "master_id": master_id,
            "clip_id_v": clip_id_v,
            "clip_id_a": clip_id_a,
            "start_frame": start_frame,
            "end_frame": end_frame,
            "in_frame": in_frame,
            "out_frame": out_frame,
            "dur_frame": dur_frame,
            "file_frames": file_frames,
            "muted": is_muted,
            "volume": vol_pct,
            "noise_suppression": denoise_pct,
            "is_photo": is_photo,
            "is_collage": bool(c.get("is_collage", False)),
            "v1_only": bool(c.get("v1_only", False)),
            "is_video_collage": is_vcollage,
            "label_name": label_name,
            "speech_spans": speech_spans,
        })

        clipitem = ET.SubElement(track_v1, "clipitem", id=clip_id_v)
        ET.SubElement(clipitem, "masterclipid").text = master_id
        ET.SubElement(clipitem, "name").text = p_obj.name
        ET.SubElement(clipitem, "enabled").text = "TRUE"
        ET.SubElement(clipitem, "duration").text = str(dur_frame)
        if label_name:
            lbl_v = ET.SubElement(clipitem, "labels")
            ET.SubElement(lbl_v, "label2").text = label_name

        ci_rate = ET.SubElement(clipitem, "rate")
        ET.SubElement(ci_rate, "timebase").text = str(fps)
        ET.SubElement(ci_rate, "ntsc").text = "FALSE"

        ET.SubElement(clipitem, "start").text = str(start_frame)
        ET.SubElement(clipitem, "end").text = str(end_frame)
        ET.SubElement(clipitem, "in").text = str(in_frame)
        ET.SubElement(clipitem, "out").text = str(out_frame)

        # Full File Element Definition
        file_el = ET.SubElement(clipitem, "file", id=file_id)
        ET.SubElement(file_el, "name").text = p_obj.name
        ET.SubElement(file_el, "pathurl").text = to_pathurl(str(p_obj))

        f_rate = ET.SubElement(file_el, "rate")
        ET.SubElement(f_rate, "timebase").text = str(fps)
        ET.SubElement(f_rate, "ntsc").text = "FALSE"
        ET.SubElement(file_el, "duration").text = str(file_frames)

        if not is_photo:
            f_tc = ET.SubElement(file_el, "timecode")
            f_tc_rate = ET.SubElement(f_tc, "rate")
            ET.SubElement(f_tc_rate, "timebase").text = str(fps)
            ET.SubElement(f_tc_rate, "ntsc").text = "FALSE"
            ET.SubElement(f_tc, "string").text = "00:00:00:00"
            ET.SubElement(f_tc, "frame").text = "0"
            ET.SubElement(f_tc, "displayformat").text = "NDF"

        f_media = ET.SubElement(file_el, "media")
        
        # Video stream
        f_video = ET.SubElement(f_media, "video")
        f_sc = ET.SubElement(f_video, "samplecharacteristics")
        f_sc_r = ET.SubElement(f_sc, "rate")
        ET.SubElement(f_sc_r, "timebase").text = str(fps)
        ET.SubElement(f_sc_r, "ntsc").text = "FALSE"
        ET.SubElement(f_sc, "width").text = str(meta.get("width", width))
        ET.SubElement(f_sc, "height").text = str(meta.get("height", height))
        ET.SubElement(f_sc, "anamorphic").text = "FALSE"
        ET.SubElement(f_sc, "pixelaspectratio").text = "square"
        ET.SubElement(f_sc, "fielddominance").text = "none"

        if is_photo:
            ET.SubElement(f_video, "stillframe").text = "TRUE"
        else:
            # Audio stream in file (Videos only - prevents Premiere offline audio conforming errors on photos)
            f_audio = ET.SubElement(f_media, "audio")
            f_a_sc = ET.SubElement(f_audio, "samplecharacteristics")
            ET.SubElement(f_a_sc, "depth").text = "16"
            ET.SubElement(f_a_sc, "samplerate").text = "48000"
            ET.SubElement(f_audio, "channelcount").text = "2"

        # Sourcetrack on V1
        st = ET.SubElement(clipitem, "sourcetrack")
        ET.SubElement(st, "mediatype").text = "video"

        # Auto Fit-to-Frame Basic Motion scale for clips whose native resolution != sequence resolution
        clip_w = float(meta.get("width", width) or width)
        clip_h = float(meta.get("height", height) or height)
        if clip_w > 0 and clip_h > 0:
            fit_scale_pct = round(min(float(width) / clip_w, float(height) / clip_h) * 100.0, 2)
            if abs(fit_scale_pct - 100.0) > 0.1:
                flt = ET.SubElement(clipitem, "filter")
                eff = ET.SubElement(flt, "effect")
                ET.SubElement(eff, "name").text = "Basic Motion"
                ET.SubElement(eff, "effectid").text = "basic"
                ET.SubElement(eff, "effectcategory").text = "motion"
                ET.SubElement(eff, "effecttype").text = "motion"
                ET.SubElement(eff, "mediatype").text = "video"
                param_s = ET.SubElement(eff, "parameter")
                ET.SubElement(param_s, "parameterid").text = "scale"
                ET.SubElement(param_s, "name").text = "Scale"
                ET.SubElement(param_s, "valuemin").text = "0"
                ET.SubElement(param_s, "valuemax").text = "1000"
                ET.SubElement(param_s, "value").text = f"{fit_scale_pct:.2f}"

        # Links (Video clip linked to Voice Audio clip - Videos only)
        l_v = ET.SubElement(clipitem, "link")
        ET.SubElement(l_v, "linkclipref").text = clip_id_v
        ET.SubElement(l_v, "mediatype").text = "video"
        ET.SubElement(l_v, "trackindex").text = "1"
        ET.SubElement(l_v, "clipindex").text = str(idx + 1)

        if has_a1_link:
            l_a = ET.SubElement(clipitem, "link")
            ET.SubElement(l_a, "linkclipref").text = clip_id_a
            ET.SubElement(l_a, "mediatype").text = "audio"
            ET.SubElement(l_a, "trackindex").text = "1"
            ET.SubElement(l_a, "clipindex").text = str(a1_idx)
            ET.SubElement(l_a, "groupindex").text = "1"

    # --- TRACK 2 (V2 Title & Text Behind Person Overlay as Graphic clipitem) ---
    clean_title = (title_text or "RANN OF KUTCH | BHUJ | SOMNATH VLOG").strip()
    title_png_path = render_title_overlay_png(clean_title, width, height)
    track_v2 = ET.SubElement(video, "track")
    ET.SubElement(track_v2, "enabled").text = "TRUE"
    ET.SubElement(track_v2, "locked").text = "FALSE"

    title_dur_frames = total_frames
    clipitem_v2 = ET.SubElement(track_v2, "clipitem", id="clipitem-v2-title-1")
    ET.SubElement(clipitem_v2, "masterclipid").text = "masterclip-title-1"
    ET.SubElement(clipitem_v2, "name").text = f"Title: {clean_title}"
    ET.SubElement(clipitem_v2, "enabled").text = "TRUE"
    ET.SubElement(clipitem_v2, "duration").text = str(title_dur_frames)

    ci_rate_v2 = ET.SubElement(clipitem_v2, "rate")
    ET.SubElement(ci_rate_v2, "timebase").text = str(fps)
    ET.SubElement(ci_rate_v2, "ntsc").text = "FALSE"

    ET.SubElement(clipitem_v2, "start").text = "0"
    ET.SubElement(clipitem_v2, "end").text = str(title_dur_frames)
    ET.SubElement(clipitem_v2, "in").text = "0"
    ET.SubElement(clipitem_v2, "out").text = str(title_dur_frames)
    ET.SubElement(clipitem_v2, "alphatype").text = "straight"
    comp_v2 = ET.SubElement(clipitem_v2, "compositecharacteristic")
    ET.SubElement(comp_v2, "composite").text = "normal"

    file_v2 = ET.SubElement(clipitem_v2, "file", id="file-title-1")
    ET.SubElement(file_v2, "name").text = Path(title_png_path).name
    ET.SubElement(file_v2, "pathurl").text = to_pathurl(title_png_path)

    f_rate_v2 = ET.SubElement(file_v2, "rate")
    ET.SubElement(f_rate_v2, "timebase").text = str(fps)
    ET.SubElement(f_rate_v2, "ntsc").text = "FALSE"
    ET.SubElement(file_v2, "duration").text = str(title_dur_frames)

    f_tc_v2 = ET.SubElement(file_v2, "timecode")
    f_tc_rate_v2 = ET.SubElement(f_tc_v2, "rate")
    ET.SubElement(f_tc_rate_v2, "timebase").text = str(fps)
    ET.SubElement(f_tc_rate_v2, "ntsc").text = "FALSE"
    ET.SubElement(f_tc_v2, "string").text = "00:00:00:00"
    ET.SubElement(f_tc_v2, "frame").text = "0"
    ET.SubElement(f_tc_v2, "displayformat").text = "NDF"

    f_media_v2 = ET.SubElement(file_v2, "media")
    f_vid_v2 = ET.SubElement(f_media_v2, "video")
    f_sc_v2 = ET.SubElement(f_vid_v2, "samplecharacteristics")
    sc_r_v2 = ET.SubElement(f_sc_v2, "rate")
    ET.SubElement(sc_r_v2, "timebase").text = str(fps)
    ET.SubElement(sc_r_v2, "ntsc").text = "FALSE"
    ET.SubElement(f_sc_v2, "width").text = str(width)
    ET.SubElement(f_sc_v2, "height").text = str(height)
    ET.SubElement(f_sc_v2, "anamorphic").text = "FALSE"
    ET.SubElement(f_sc_v2, "pixelaspectratio").text = "square"
    ET.SubElement(f_sc_v2, "fielddominance").text = "none"
    ET.SubElement(f_sc_v2, "colordepth").text = "32"
    ET.SubElement(f_vid_v2, "alphatype").text = "straight"

    st_v2 = ET.SubElement(clipitem_v2, "sourcetrack")
    ET.SubElement(st_v2, "mediatype").text = "video"

    # --- TRACK 3 (V3 Hormozi Kinetic Animated Captions Overlay) ---
    track_v3 = ET.SubElement(video, "track")
    ET.SubElement(track_v3, "enabled").text = "TRUE"
    ET.SubElement(track_v3, "locked").text = "FALSE"

    hormuzi_mov_path = render_hormuzi_overlay_mov(v1_clips, width=width, height=height, fps=fps, caption_styles_active=caption_styles_active, model_tier=model_tier) if render_caption_mov else ""
    if hormuzi_mov_path and Path(hormuzi_mov_path).exists():
        meta_mov = probe_media(hormuzi_mov_path)
        mov_actual_dur = float(meta_mov.get("duration", 0.0))
        mov_frames = int(round(mov_actual_dur * fps)) if mov_actual_dur > 0.1 else total_frames

        clipitem_v3 = ET.SubElement(track_v3, "clipitem", id="clipitem-v3-captions-1")
        ET.SubElement(clipitem_v3, "masterclipid").text = "masterclip-captions-1"
        v3_label = ("Captions: " + " + ".join(caption_styles_active)) if caption_styles_active else "Captions: Hormozi Kinetic Dynamic Overlay"
        ET.SubElement(clipitem_v3, "name").text = v3_label
        ET.SubElement(clipitem_v3, "enabled").text = "TRUE"
        ET.SubElement(clipitem_v3, "duration").text = str(total_frames)

        ci_rate_v3 = ET.SubElement(clipitem_v3, "rate")
        ET.SubElement(ci_rate_v3, "timebase").text = str(fps)
        ET.SubElement(ci_rate_v3, "ntsc").text = "FALSE"

        ET.SubElement(clipitem_v3, "start").text = "0"
        ET.SubElement(clipitem_v3, "end").text = str(total_frames)
        ET.SubElement(clipitem_v3, "in").text = "0"
        ET.SubElement(clipitem_v3, "out").text = str(total_frames)
        ET.SubElement(clipitem_v3, "alphatype").text = "black"
        comp_v3 = ET.SubElement(clipitem_v3, "compositecharacteristic")
        ET.SubElement(comp_v3, "composite").text = "normal"

        file_v3 = ET.SubElement(clipitem_v3, "file", id="file-captions-1")
        ET.SubElement(file_v3, "name").text = Path(hormuzi_mov_path).name
        ET.SubElement(file_v3, "pathurl").text = to_pathurl(hormuzi_mov_path)

        f_rate_v3 = ET.SubElement(file_v3, "rate")
        ET.SubElement(f_rate_v3, "timebase").text = str(fps)
        ET.SubElement(f_rate_v3, "ntsc").text = "FALSE"
        ET.SubElement(file_v3, "duration").text = str(total_frames)

        f_tc_v3 = ET.SubElement(file_v3, "timecode")
        f_tc_rate_v3 = ET.SubElement(f_tc_v3, "rate")
        ET.SubElement(f_tc_rate_v3, "timebase").text = str(fps)
        ET.SubElement(f_tc_rate_v3, "ntsc").text = "FALSE"
        ET.SubElement(f_tc_v3, "string").text = "00:00:00:00"
        ET.SubElement(f_tc_v3, "frame").text = "0"
        ET.SubElement(f_tc_v3, "displayformat").text = "NDF"

        f_media_v3 = ET.SubElement(file_v3, "media")
        f_vid_v3 = ET.SubElement(f_media_v3, "video")
        f_sc_v3 = ET.SubElement(f_vid_v3, "samplecharacteristics")
        sc_r_v3 = ET.SubElement(f_sc_v3, "rate")
        ET.SubElement(sc_r_v3, "timebase").text = str(fps)
        ET.SubElement(sc_r_v3, "ntsc").text = "FALSE"
        ET.SubElement(f_sc_v3, "width").text = str(width)
        ET.SubElement(f_sc_v3, "height").text = str(height)
        ET.SubElement(f_sc_v3, "anamorphic").text = "FALSE"
        ET.SubElement(f_sc_v3, "pixelaspectratio").text = "square"
        ET.SubElement(f_sc_v3, "fielddominance").text = "none"
        ET.SubElement(f_sc_v3, "colordepth").text = "32"
        ET.SubElement(f_vid_v3, "alphatype").text = "black"

        st_v3 = ET.SubElement(clipitem_v3, "sourcetrack")
        ET.SubElement(st_v3, "mediatype").text = "video"

    # --- TRACK 4 (V4 Animated Location Lower Thirds — or Free Track if none) ---
    track_v4 = ET.SubElement(video, "track")
    ET.SubElement(track_v4, "enabled").text = "TRUE"
    ET.SubElement(track_v4, "locked").text = "FALSE"

    active_lts = [lt for lt in (lower_thirds or []) if lt.get("enabled", True) and str(lt.get("title", "")).strip()]
    if active_lts:
        from backend.pipeline.lower_thirds import render_animated_lower_third_mov
        from concurrent.futures import ThreadPoolExecutor

        lt_dir = FINAL_EXPORT_DIR / "LOWER_THIRDS"
        lt_dir.mkdir(parents=True, exist_ok=True)
        for old_lt in lt_dir.glob("LT_*.mov"):
            try:
                old_lt.unlink()
            except Exception:
                pass

        lt_jobs = []
        for idx_lt, lt in enumerate(active_lts, 1):
            lt_dur = max(1.5, min(12.0, float(lt.get("duration", 4.5) or 4.5)))
            lt_out = lt_dir / f"LT_{idx_lt:02d}.mov"
            lt_jobs.append((idx_lt, lt, lt_dur, lt_out))

        def _lt_worker(job):
            idx_lt, lt, lt_dur, lt_out = job
            render_animated_lower_third_mov(
                title=str(lt.get("title", "")).strip(),
                subtitle=str(lt.get("subtitle", "LOCATION")).strip(),
                output_path=str(lt_out),
                duration=lt_dur,
                width=width,
                height=height,
                fps=fps,
                style_id=int(lt.get("style_id", 1) or 1),
            )
            return (idx_lt, lt, lt_dur, lt_out)

        with ThreadPoolExecutor(max_workers=min(4, len(lt_jobs))) as lt_pool:
            rendered_lts = list(lt_pool.map(_lt_worker, lt_jobs))

        for idx_lt, lt, lt_dur, lt_out in rendered_lts:
            if not lt_out.exists() or lt_out.stat().st_size == 0:
                continue
            st_sec = max(0.0, float(lt.get("start_sec", 0.0) or 0.0))
            st_f = int(round(st_sec * fps))
            dur_f = max(1, int(round(lt_dur * fps)))
            en_f = min(total_frames, st_f + dur_f) if total_frames > st_f else (st_f + dur_f)
            actual_f = max(1, en_f - st_f)

            ci_lt = ET.SubElement(track_v4, "clipitem", id=f"clipitem-v4-lt-{idx_lt}")
            ET.SubElement(ci_lt, "masterclipid").text = f"masterclip-lt-{idx_lt}"
            ET.SubElement(ci_lt, "name").text = f"LowerThird: {str(lt.get('title', '')).strip()}"
            ET.SubElement(ci_lt, "enabled").text = "TRUE"
            ET.SubElement(ci_lt, "duration").text = str(actual_f)
            r_lt = ET.SubElement(ci_lt, "rate")
            ET.SubElement(r_lt, "timebase").text = str(fps)
            ET.SubElement(r_lt, "ntsc").text = "FALSE"
            ET.SubElement(ci_lt, "start").text = str(st_f)
            ET.SubElement(ci_lt, "end").text = str(st_f + actual_f)
            ET.SubElement(ci_lt, "in").text = "0"
            ET.SubElement(ci_lt, "out").text = str(actual_f)
            ET.SubElement(ci_lt, "alphatype").text = "straight"
            comp_lt = ET.SubElement(ci_lt, "compositecharacteristic")
            ET.SubElement(comp_lt, "composite").text = "normal"

            f_lt = ET.SubElement(ci_lt, "file", id=f"file-lt-{idx_lt}")
            ET.SubElement(f_lt, "name").text = lt_out.name
            ET.SubElement(f_lt, "pathurl").text = to_pathurl(str(lt_out))
            fr_lt = ET.SubElement(f_lt, "rate")
            ET.SubElement(fr_lt, "timebase").text = str(fps)
            ET.SubElement(fr_lt, "ntsc").text = "FALSE"
            ET.SubElement(f_lt, "duration").text = str(actual_f)
            fm_lt = ET.SubElement(f_lt, "media")
            fv_lt = ET.SubElement(fm_lt, "video")
            fsc_lt = ET.SubElement(fv_lt, "samplecharacteristics")
            fscr_lt = ET.SubElement(fsc_lt, "rate")
            ET.SubElement(fscr_lt, "timebase").text = str(fps)
            ET.SubElement(fscr_lt, "ntsc").text = "FALSE"
            ET.SubElement(fsc_lt, "width").text = str(width)
            ET.SubElement(fsc_lt, "height").text = str(height)
            ET.SubElement(fsc_lt, "anamorphic").text = "FALSE"
            ET.SubElement(fsc_lt, "pixelaspectratio").text = "square"
            ET.SubElement(fsc_lt, "fielddominance").text = "none"
            ET.SubElement(fsc_lt, "colordepth").text = "32"
            ET.SubElement(fv_lt, "alphatype").text = "straight"
            st_lt = ET.SubElement(ci_lt, "sourcetrack")
            ET.SubElement(st_lt, "mediatype").text = "video"

    # --- TRACK 5 (V5 Animated Social CTA & Scannable QR Codes every 3 min + Finale Outro) ---
    if include_social_cta and total_frames > 0:
        from backend.pipeline.social_cta_overlays import plan_social_cta_schedule, render_animated_social_cta_mov
        from concurrent.futures import ThreadPoolExecutor

        track_v5 = ET.SubElement(video, "track")
        ET.SubElement(track_v5, "enabled").text = "TRUE"
        ET.SubElement(track_v5, "locked").text = "FALSE"

        cta_dir = FINAL_EXPORT_DIR / "SOCIAL_CTA"
        cta_dir.mkdir(parents=True, exist_ok=True)
        for old_cta in cta_dir.glob("CTA_*.mov"):
            try:
                old_cta.unlink()
            except Exception:
                pass

        total_seq_sec = total_frames / float(fps)
        cta_plan = plan_social_cta_schedule(total_seq_sec, interval_sec=180.0, cta_duration=8.0)

        # Render each unique style_id needed once (or per item) in parallel, then reuse cleanly
        cta_jobs = []
        for item_c in cta_plan:
            cta_out = cta_dir / f"CTA_{item_c['index']:02d}_S{item_c['style_id']:02d}.mov"
            cta_jobs.append((item_c, cta_out))

        def _cta_worker(job):
            item_c, cta_out = job
            render_animated_social_cta_mov(
                style_id=item_c["style_id"],
                output_path=str(cta_out),
                duration=float(item_c["duration"]),
                width=width,
                height=height,
                fps=fps,
            )
            return (item_c, cta_out)

        with ThreadPoolExecutor(max_workers=min(4, max(1, len(cta_jobs)))) as cta_pool:
            rendered_ctas = list(cta_pool.map(_cta_worker, cta_jobs))

        for item_c, cta_out in rendered_ctas:
            if not cta_out.exists() or cta_out.stat().st_size == 0:
                continue
            st_f = int(round(item_c["start_sec"] * fps))
            dur_f = max(1, int(round(item_c["duration"] * fps)))
            en_f = min(total_frames, st_f + dur_f) if total_frames > st_f else (st_f + dur_f)
            actual_f = max(1, en_f - st_f)

            ci_c = ET.SubElement(track_v5, "clipitem", id=f"clipitem-v5-cta-{item_c['index']}")
            ET.SubElement(ci_c, "masterclipid").text = f"masterclip-cta-{item_c['index']}"
            ET.SubElement(ci_c, "name").text = f"SocialCTA: {item_c['style_name']}"
            ET.SubElement(ci_c, "enabled").text = "TRUE"
            ET.SubElement(ci_c, "duration").text = str(actual_f)
            r_c = ET.SubElement(ci_c, "rate")
            ET.SubElement(r_c, "timebase").text = str(fps)
            ET.SubElement(r_c, "ntsc").text = "FALSE"
            ET.SubElement(ci_c, "start").text = str(st_f)
            ET.SubElement(ci_c, "end").text = str(st_f + actual_f)
            ET.SubElement(ci_c, "in").text = "0"
            ET.SubElement(ci_c, "out").text = str(actual_f)
            ET.SubElement(ci_c, "alphatype").text = "straight"
            comp_c = ET.SubElement(ci_c, "compositecharacteristic")
            ET.SubElement(comp_c, "composite").text = "normal"

            f_c = ET.SubElement(ci_c, "file", id=f"file-cta-{item_c['index']}")
            ET.SubElement(f_c, "name").text = cta_out.name
            ET.SubElement(f_c, "pathurl").text = to_pathurl(str(cta_out))
            fr_c = ET.SubElement(f_c, "rate")
            ET.SubElement(fr_c, "timebase").text = str(fps)
            ET.SubElement(fr_c, "ntsc").text = "FALSE"
            ET.SubElement(f_c, "duration").text = str(actual_f)
            fm_c = ET.SubElement(f_c, "media")
            fv_c = ET.SubElement(fm_c, "video")
            fsc_c = ET.SubElement(fv_c, "samplecharacteristics")
            fscr_c = ET.SubElement(fsc_c, "rate")
            ET.SubElement(fscr_c, "timebase").text = str(fps)
            ET.SubElement(fscr_c, "ntsc").text = "FALSE"
            ET.SubElement(fsc_c, "width").text = str(width)
            ET.SubElement(fsc_c, "height").text = str(height)
            ET.SubElement(fsc_c, "anamorphic").text = "FALSE"
            ET.SubElement(fsc_c, "pixelaspectratio").text = "square"
            ET.SubElement(fsc_c, "fielddominance").text = "none"
            ET.SubElement(fsc_c, "colordepth").text = "32"
            ET.SubElement(fv_c, "alphatype").text = "straight"
            st_c = ET.SubElement(ci_c, "sourcetrack")
            ET.SubElement(st_c, "mediatype").text = "video"

    # ================= AUDIO TRACKS =================
    audio = ET.SubElement(media, "audio")
    ET.SubElement(audio, "numoutputchannels").text = "2"
    a_format = ET.SubElement(audio, "format")
    a_sc = ET.SubElement(a_format, "samplecharacteristics")
    ET.SubElement(a_sc, "depth").text = "16"
    ET.SubElement(a_sc, "samplerate").text = "48000"

    outputs = ET.SubElement(audio, "outputs")
    for g_idx in [1, 2]:
        grp = ET.SubElement(outputs, "group")
        ET.SubElement(grp, "index").text = str(g_idx)
        ET.SubElement(grp, "allowsmapping").text = "TRUE"

    # --- AUDIO TRACK 1 (A1 Voice Dialogue with DeNoise & Vocal Level per clip) ---
    track_a1 = ET.SubElement(audio, "track")
    ET.SubElement(track_a1, "enabled").text = "TRUE"
    ET.SubElement(track_a1, "locked").text = "FALSE"

    for rec in clip_records:
        if rec.get("is_photo") or rec.get("is_collage") or rec.get("v1_only"):
            continue  # Still images, Collages, and V1-only silent B-roll have NO voice dialogue audio streams; skip Track A1 clipitem

        vol_scalar = 0.0 if rec["muted"] else round(1.0 * (rec["volume"] / 100.0), 3)
        dur_sec = max(0.1, (rec["end_frame"] - rec["start_frame"]) / float(fps))
        spans = rec.get("speech_spans") if (not rec["muted"] and rec.get("speech_spans")) else None

        # Build razor-split sub-segments [(s_sec, e_sec, is_speech)] with NO keyframes for 1-drag override
        sub_segs = []
        if spans:
            cursor = 0.0
            for s_sec, e_sec in spans:
                s_c = max(cursor, min(dur_sec, float(s_sec)))
                e_c = max(s_c, min(dur_sec, float(e_sec)))
                if s_c - cursor >= 0.15:
                    sub_segs.append((cursor, s_c, False))
                if e_c - s_c >= 0.15:
                    sub_segs.append((s_c, e_c, True))
                cursor = max(cursor, e_c)
            if dur_sec - cursor >= 0.15:
                sub_segs.append((cursor, dur_sec, False))
        if not sub_segs:
            sub_segs = [(0.0, dur_sec, not rec["muted"])]

        for seg_idx, (s_sec, e_sec, is_sp) in enumerate(sub_segs):
            seg_st = rec["start_frame"] + int(round(s_sec * float(fps)))
            seg_en = rec["start_frame"] + int(round(e_sec * float(fps))) if seg_idx < len(sub_segs) - 1 else rec["end_frame"]
            seg_in = rec["in_frame"] + int(round(s_sec * float(fps)))
            seg_out = rec["in_frame"] + int(round(e_sec * float(fps))) if seg_idx < len(sub_segs) - 1 else rec["out_frame"]
            if seg_en <= seg_st:
                continue

            cid = rec["clip_id_a"] if seg_idx == 0 else f"{rec['clip_id_a']}_seg{seg_idx}"
            clipitem = ET.SubElement(track_a1, "clipitem", id=cid)
            ET.SubElement(clipitem, "masterclipid").text = rec["master_id"]
            ET.SubElement(clipitem, "name").text = f"Voice: {rec['p_obj'].name}"
            ET.SubElement(clipitem, "enabled").text = "TRUE"
            ET.SubElement(clipitem, "duration").text = str(rec["dur_frame"])
            if rec.get("label_name"):
                lbl_a = ET.SubElement(clipitem, "labels")
                ET.SubElement(lbl_a, "label2").text = rec["label_name"]

            ci_rate = ET.SubElement(clipitem, "rate")
            ET.SubElement(ci_rate, "timebase").text = str(fps)
            ET.SubElement(ci_rate, "ntsc").text = "FALSE"

            ET.SubElement(clipitem, "start").text = str(seg_st)
            ET.SubElement(clipitem, "end").text = str(seg_en)
            ET.SubElement(clipitem, "in").text = str(seg_in)
            ET.SubElement(clipitem, "out").text = str(seg_out)

            file_el = ET.SubElement(clipitem, "file", id=rec["file_id"])

            st = ET.SubElement(clipitem, "sourcetrack")
            ET.SubElement(st, "mediatype").text = "audio"
            ET.SubElement(st, "trackindex").text = "1"

            if seg_idx == 0:
                l_v = ET.SubElement(clipitem, "link")
                ET.SubElement(l_v, "linkclipref").text = rec["clip_id_v"]
                ET.SubElement(l_v, "mediatype").text = "video"
                ET.SubElement(l_v, "trackindex").text = "1"
                ET.SubElement(l_v, "clipindex").text = str(rec["idx"])

                l_a = ET.SubElement(clipitem, "link")
                ET.SubElement(l_a, "linkclipref").text = rec["clip_id_a"]
                ET.SubElement(l_a, "mediatype").text = "audio"
                ET.SubElement(l_a, "trackindex").text = "1"
                ET.SubElement(l_a, "clipindex").text = str(rec["a1_idx"])
                ET.SubElement(l_a, "groupindex").text = "1"

            # Flat Audio Levels (0.0 for ambient, vol_scalar for speech) with NO keyframes
            seg_vol = vol_scalar if is_sp else 0.0
            f_vol = ET.SubElement(clipitem, "filter")
            eff_vol = ET.SubElement(f_vol, "effect")
            ET.SubElement(eff_vol, "name").text = "Audio Levels"
            ET.SubElement(eff_vol, "effectid").text = "audiolevels"
            ET.SubElement(eff_vol, "effecttype").text = "audio"
            ET.SubElement(eff_vol, "mediatype").text = "audio"
            param_vol = ET.SubElement(eff_vol, "parameter")
            ET.SubElement(param_vol, "parameterid").text = "level"
            ET.SubElement(param_vol, "name").text = "Level"
            ET.SubElement(param_vol, "valuemin").text = "0"
            ET.SubElement(param_vol, "valuemax").text = "3.98109"
            ET.SubElement(param_vol, "value").text = str(seg_vol)

    # --- AUDIO TRACK 2 (A2 Soundtrack Bed with Dynamic Auto-Ducking) ---
    music_p = RAW_INPUT_DIR / "MUSIC" / music_track_name
    if not music_p.exists():
        from backend.pipeline.beat_sync import get_available_soundtracks
        avail = get_available_soundtracks()
        if avail:
            music_p = avail[0]

    if music_p.exists():
        track_a2 = ET.SubElement(audio, "track")
        ET.SubElement(track_a2, "enabled").text = "TRUE"
        ET.SubElement(track_a2, "locked").text = "FALSE"

        total_dur_sec = max(1.0, total_frames / float(fps))
        soundtrack_wav_path = render_soundtrack_bed_wav(music_p, total_dur_sec, v1_clips=v1_clips)

        clipitem = ET.SubElement(track_a2, "clipitem", id="clipitem-a2-music-1")
        ET.SubElement(clipitem, "masterclipid").text = "masterclip-music-1"
        ET.SubElement(clipitem, "name").text = "Music Bed: 9 Multi-Movement Soundtracks (Auto-Ducking)"
        ET.SubElement(clipitem, "enabled").text = "TRUE"
        ET.SubElement(clipitem, "duration").text = str(total_frames)

        ci_rate = ET.SubElement(clipitem, "rate")
        ET.SubElement(ci_rate, "timebase").text = str(fps)
        ET.SubElement(ci_rate, "ntsc").text = "FALSE"

        ET.SubElement(clipitem, "start").text = "0"
        ET.SubElement(clipitem, "end").text = str(total_frames)
        ET.SubElement(clipitem, "in").text = "0"
        ET.SubElement(clipitem, "out").text = str(total_frames)

        file_el = ET.SubElement(clipitem, "file", id="file-music-1")
        ET.SubElement(file_el, "name").text = Path(soundtrack_wav_path).name
        ET.SubElement(file_el, "pathurl").text = to_pathurl(str(soundtrack_wav_path))

        f_rate = ET.SubElement(file_el, "rate")
        ET.SubElement(f_rate, "timebase").text = str(fps)
        ET.SubElement(f_rate, "ntsc").text = "FALSE"
        ET.SubElement(file_el, "duration").text = str(total_frames)

        f_tc_a2 = ET.SubElement(file_el, "timecode")
        f_tc_rate_a2 = ET.SubElement(f_tc_a2, "rate")
        ET.SubElement(f_tc_rate_a2, "timebase").text = str(fps)
        ET.SubElement(f_tc_rate_a2, "ntsc").text = "FALSE"
        ET.SubElement(f_tc_a2, "string").text = "00:00:00:00"
        ET.SubElement(f_tc_a2, "frame").text = "0"
        ET.SubElement(f_tc_a2, "displayformat").text = "NDF"

        f_media = ET.SubElement(file_el, "media")
        f_audio = ET.SubElement(f_media, "audio")
        f_a_sc = ET.SubElement(f_audio, "samplecharacteristics")
        ET.SubElement(f_a_sc, "depth").text = "16"
        ET.SubElement(f_a_sc, "samplerate").text = "48000"
        ET.SubElement(f_audio, "channelcount").text = "2"

        st = ET.SubElement(clipitem, "sourcetrack")
        ET.SubElement(st, "mediatype").text = "audio"
        ET.SubElement(st, "trackindex").text = "1"

        # Grid 7: Breathing Music Ducking Filter with Strictly Monotonic Keyframes
        filt = ET.SubElement(clipitem, "filter")
        eff = ET.SubElement(filt, "effect")
        ET.SubElement(eff, "name").text = "Audio Levels"
        ET.SubElement(eff, "effectid").text = "audiolevels"
        ET.SubElement(eff, "effecttype").text = "audio"
        ET.SubElement(eff, "mediatype").text = "audio"

        param = ET.SubElement(eff, "parameter")
        ET.SubElement(param, "parameterid").text = "level"
        ET.SubElement(param, "name").text = "Level"
        ET.SubElement(param, "valuemin").text = "0"
        ET.SubElement(param, "valuemax").text = "3.98109"

        # User-locked Music Preset: Clip Volume -10.0 dB (0.316), Duck Amount -30.5 dB (~ -40.5 dB / 0.010), Fade 750 ms
        ducked_val = "0.010"  # -30.5 dB duck below -10.0 dB = -40.5 dB under dialogue
        normal_val = "0.316"  # -10.0 dB Clip Volume on B-roll
        fade_frames = max(1, int(round(0.75 * fps)))  # 750 ms fade duration
        ET.SubElement(param, "value").text = normal_val

        # Build keyframes list with strictly monotonic timestamps (no duplicate `when`)
        kfs = []
        if clip_records and clip_records[0]["start_frame"] == 0:
            kfs.append((0, ducked_val))
        else:
            kfs.append((0, normal_val))

        last_when = 0
        for i, rec in enumerate(clip_records):
            s_f = rec["start_frame"]
            e_f = rec["end_frame"]

            if s_f > 0:
                ramp_down = max(last_when + 1, s_f - fade_frames)
                if ramp_down > last_when:
                    kfs.append((ramp_down, normal_val))
                    last_when = ramp_down
                if s_f > last_when:
                    kfs.append((s_f, ducked_val))
                    last_when = s_f

            if e_f > last_when:
                kfs.append((e_f, ducked_val))
                last_when = e_f

            next_s = clip_records[i + 1]["start_frame"] if i + 1 < len(clip_records) else total_frames
            if next_s > e_f + 5:
                swell_f = min(total_frames, e_f + fade_frames)
                if swell_f > last_when:
                    kfs.append((swell_f, normal_val))
                    last_when = swell_f

        if total_frames > last_when:
            kfs.append((total_frames, normal_val))

        for w_val, v_val in kfs:
            kf = ET.SubElement(param, "keyframe")
            ET.SubElement(kf, "when").text = str(w_val)
            ET.SubElement(kf, "value").text = str(v_val)

    slice_continuous_tracks_to_v1_boundaries(seq)

    # Add Sequence Markers for AI cut points (Shift+M in Premiere Pro) and Video Collages,
    # and export CUT_REPORT.csv + CUT_REPORT.txt alongside PREMIERE_PRO_PROJECT.xml
    def _fmt_tc(f_val: int) -> str:
        sec_v, ff_v = divmod(max(0, int(f_val)), fps)
        m_v, s_v = divmod(sec_v, 60)
        h_v, m_v = divmod(m_v, 60)
        return f"{h_v:02d}:{m_v:02d}:{s_v:02d}:{ff_v:02d}"

    cut_rows = []
    prev_src_end: dict[str, int] = {}
    last_clip_by_src: dict[str, tuple[int, int, int]] = {}
    total_removed_f = 0

    for rec in clip_records:
        cname = rec["p_obj"].name
        st_f = rec["start_frame"]
        en_f = rec["end_frame"]
        in_f = rec["in_frame"]
        out_f = rec["out_frame"]
        f_dur_f = rec["file_frames"]

        if rec.get("is_video_collage"):
            m_vc = ET.SubElement(seq, "marker")
            ET.SubElement(m_vc, "name").text = f"VC: {cname.replace('AUTO_VCOLLAGE_', '').replace('.mp4', '')}"
            ET.SubElement(m_vc, "comment").text = f"Video Collage ({(en_f - st_f) / fps:.1f}s) at {_fmt_tc(st_f)}"
            ET.SubElement(m_vc, "in").text = str(st_f)
            ET.SubElement(m_vc, "out").text = "-1"
            continue

        if rec.get("is_photo") or rec.get("is_collage"):
            continue

        prev_out = prev_src_end.get(cname)
        gap_s, gap_e, cut_pos = None, None, None
        if prev_out is None and in_f > 1:
            if in_f != int(round(4.0 * fps)):  # ignore 4.0s video collage head split
                gap_s, gap_e, cut_pos = 0, in_f, "head_trim"
        elif prev_out is not None and in_f > prev_out + 1:
            gap_s, gap_e, cut_pos = prev_out, in_f, "mid_trim"

        if gap_s is not None and gap_e is not None:
            gap_f = gap_e - gap_s
            total_removed_f += gap_f
            m_cut = ET.SubElement(seq, "marker")
            ET.SubElement(m_cut, "name").text = f"AI Edit: {cname}"
            ET.SubElement(m_cut, "comment").text = f"Removed {gap_f / fps:.2f}s (retake/filler/silence) before {_fmt_tc(st_f)} [src in={_fmt_tc(in_f)}]"
            ET.SubElement(m_cut, "in").text = str(st_f)
            ET.SubElement(m_cut, "out").text = "-1"
            cut_rows.append({
                "clip_name": cname,
                "timeline_tc": _fmt_tc(st_f),
                "src_removed_from": _fmt_tc(gap_s),
                "src_removed_to": _fmt_tc(gap_e),
                "removed_sec": round(gap_f / fps, 2),
                "cut_position": cut_pos,
            })

        prev_src_end[cname] = max(prev_src_end.get(cname, 0), out_f)
        last_clip_by_src[cname] = (en_f, out_f, f_dur_f)

    for cname, (en_f, out_f, f_dur_f) in last_clip_by_src.items():
        if f_dur_f - out_f > 2:
            gap_f = f_dur_f - out_f
            total_removed_f += gap_f
            cut_rows.append({
                "clip_name": cname,
                "timeline_tc": _fmt_tc(en_f),
                "src_removed_from": _fmt_tc(out_f),
                "src_removed_to": _fmt_tc(f_dur_f),
                "removed_sec": round(gap_f / fps, 2),
                "cut_position": "tail_trim",
            })

    cut_rows.sort(key=lambda r: r["timeline_tc"])
    out_dir = Path(output_xml_path).parent
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        import csv
        csv_p = out_dir / "CUT_REPORT.csv"
        with open(csv_p, "w", newline="", encoding="utf-8") as cf:
            writer = csv.DictWriter(cf, fieldnames=["cut_num", "clip_name", "timeline_tc", "src_removed_from", "src_removed_to", "removed_sec", "cut_position"])
            writer.writeheader()
            for c_i, r_item in enumerate(cut_rows, 1):
                writer.writerow({"cut_num": c_i, **r_item})

        txt_p = out_dir / "CUT_REPORT.txt"
        tot_sec = round(total_removed_f / fps, 2)
        with open(txt_p, "w", encoding="utf-8") as tf:
            tf.write("AI AUTO VIDEO EDITOR — CUT REPORT (FROM PREMIERE_PRO_PROJECT.xml)\n")
            tf.write(f"Total Cuts: {len(cut_rows)} | Total Time Removed: {tot_sec:.2f}s ({tot_sec/60:.2f} min)\n")
            tf.write("=" * 96 + "\n")
            tf.write(f"{'#':>3}  {'Timeline TC':<12}  {'Removed (sec)':>13}  {'Source Range Removed':<27}  {'Type':<10}  Clip\n")
            tf.write("-" * 96 + "\n")
            for c_i, r_item in enumerate(cut_rows, 1):
                tf.write(f"{c_i:>3}  {r_item['timeline_tc']:<12}  {r_item['removed_sec']:>12.2f}s  {r_item['src_removed_from']} - {r_item['src_removed_to']}  {r_item['cut_position']:<10}  {r_item['clip_name']}\n")
    except Exception as cr_err:
        print(f"[export_premiere_fcp_xml] Warning: CUT_REPORT export failed: {cr_err}")

    # Export with standard XML header and DOCTYPE for Adobe Premiere Pro
    raw_xml_bytes = ET.tostring(root, encoding="utf-8")
    parsed = minidom.parseString(raw_xml_bytes)
    pretty_body = parsed.documentElement.toprettyxml(indent="  ")

    xml_header = '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n'
    final_xml = xml_header + pretty_body

    Path(output_xml_path).parent.mkdir(parents=True, exist_ok=True)
    with open(output_xml_path, "w", encoding="utf-8") as f:
        f.write(final_xml)

    # Automatically generate sequence-aligned CAPTIONS.srt alongside XML
    try:
        srt_sidecar = Path(output_xml_path).parent / "CAPTIONS.srt"
        export_project_srt(clips=v1_clips, output_srt_path=str(srt_sidecar), model_tier=model_tier)
    except Exception as srt_err:
        print(f"[export_premiere_fcp_xml] Warning: SRT export failed: {srt_err}")

    return str(output_xml_path)
