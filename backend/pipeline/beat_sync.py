"""
Beat Sync & Music Auto-Ducking Engine
Detects musical tempo and downbeat timestamps for rhythmic video pacing.
Applies real-time auto-ducking to lower music levels when dialogue is active.
"""
import numpy as np
import scipy.io.wavfile as wavfile
import scipy.signal as signal
import subprocess
from pathlib import Path
from backend.config import FFMPEG_PATH, EXPORTS_DIR

def detect_music_beats(music_wav_path: str) -> dict:
    """
    Computes onset strength envelope and detects musical beats and estimated BPM.
    """
    try:
        sr, audio = wavfile.read(music_wav_path)
    except Exception as e:
        print(f"Error reading music wav: {e}")
        return {"bpm": 120, "beats": []}

    if len(audio.shape) > 1:
        audio = audio.mean(axis=1)

    audio = audio.astype(np.float32)
    max_val = np.max(np.abs(audio))
    if max_val > 0:
        audio /= max_val

    # Downsample to 22050 for faster beat tracking
    hop_length = int(sr * 0.02)  # 20ms
    frames = [np.mean(np.abs(audio[i:i + hop_length])) for i in range(0, len(audio) - hop_length, hop_length)]
    envelope = np.array(frames)

    # Compute first difference for onset flux
    flux = np.diff(envelope)
    flux = np.maximum(0, flux)

    # Find peaks in onset flux
    min_dist_frames = int(0.35 / 0.02)  # max ~170 BPM
    peaks, _ = signal.find_peaks(flux, distance=min_dist_frames, prominence=np.std(flux) * 0.6)

    beat_times = [round(p * 0.02, 2) for p in peaks]

    # Estimate BPM from median beat intervals
    if len(beat_times) >= 2:
        intervals = np.diff(beat_times)
        median_interval = np.median(intervals)
        estimated_bpm = round(60.0 / median_interval) if median_interval > 0 else 120
    else:
        estimated_bpm = 120

    return {
        "bpm": estimated_bpm,
        "total_beats": len(beat_times),
        "beat_timestamps": beat_times
    }

def snap_timeline_to_beats(cut_timestamps: list[float], beat_timestamps: list[float], tolerance: float = 0.25) -> list[float]:
    """
    Snaps video cuts and transitions to the nearest musical beat for rhythm-synced editing.
    """
    if not beat_timestamps:
        return cut_timestamps

    snapped = []
    for cut in cut_timestamps:
        # Find closest beat
        closest = min(beat_timestamps, key=lambda b: abs(b - cut))
        if abs(closest - cut) <= tolerance:
            snapped.append(closest)
        else:
            snapped.append(cut)
    return sorted(list(set(snapped)))

ROCK_AND_HEAVY_BEAT_TRACKS = {
    "Big_Rock", "Cool_Rock", "Funkorama", "Protofunk", "Werq", "Poppers_and_Prosecco"
}

MOOD_TRACK_PREFERENCES = {
    "sacred_temple": [
        # Spiritual, serene, peaceful ambient, acoustic, sublime reverent tones
        'Truth_of_the_Legend', 'Clean_Soul', 'Mining_by_Moonlight', 'Overcast',
        'Airport_Lounge', 'Wallpaper', 'Somewhere_Sunny', 'Dispersion_Relation',
        'Bossa_Antigua', 'District_Four'
    ],
    "calm_travel": [
        'Somewhere_Sunny', 'Life_of_Riley', 'Clean_Soul', 'Carefree', 'Carpe_Diem',
        'Daily_Beetle', 'Bossa_Antigua', 'Airport_Lounge', 'Mining_by_Moonlight', 'Overcast'
    ],
    "scenic_drive": [
        'Call_to_Adventure', 'Daily_Beetle', 'Somewhere_Sunny', 'Clean_Soul',
        'District_Four', 'Airport_Lounge', 'Mining_by_Moonlight', 'Overcast'
    ],
    "energetic_vlog": [
        'Carefree', 'Somewhere_Sunny', 'Life_of_Riley', 'Upbeat_Forever', 'Carpe_Diem',
        'Call_to_Adventure', 'Daily_Beetle', 'Clean_Soul', 'Cool_Rock', 'Big_Rock',
        'Groove_Grove', 'Funkorama', 'Poppers_and_Prosecco', 'Protofunk', 'Feelin_Good', 'Werq',
        'Bossa_Antigua', 'Airport_Lounge', 'District_Four', 'Mining_by_Moonlight', 'Overcast'
    ]
}

def get_available_soundtracks() -> list[Path]:
    """Returns all available royalty-free background music tracks from raw_input/MUSIC."""
    from backend.config import RAW_INPUT_DIR, SAMPLE_MEDIA_DIR
    music_dir = RAW_INPUT_DIR / "MUSIC"
    tracks = []
    if music_dir.exists():
        tracks = sorted(list(music_dir.glob("*.mp3")) + list(music_dir.glob("*.wav")))
    if not tracks and SAMPLE_MEDIA_DIR.exists():
        tracks = sorted(list(SAMPLE_MEDIA_DIR.glob("*.mp3")) + list(SAMPLE_MEDIA_DIR.glob("*.wav")))
    return tracks

def build_movie_soundtrack_bed(
    target_duration: float,
    output_path: str = None,
    mood: str = "sacred_temple",
    sacred_mode: bool = True
) -> str:
    """
    Builds a continuous background music bed matching target_duration by sequencing
    at least 10 (or up to 20+) curated soundtrack tracks with smooth 2.5-second crossfades.
    Supports context-aware mood selection and strict Sacred Mode filtering:
      - 'sacred_temple': Spiritual & temple serenity (Strictly excludes rock/heavy beats)
      - 'calm_travel': Acoustic, gentle, warm travel tones
      - 'scenic_drive': Balanced open highway & landscape exploration
      - 'energetic_vlog': High tempo & beat sync
    """
    tracks = get_available_soundtracks()
    if not tracks:
        return None

    # Filter out rock and heavy beat tracks if sacred_mode is active or sacred_temple mood selected
    if sacred_mode or mood == "sacred_temple":
        filtered_tracks = [t for t in tracks if t.stem not in ROCK_AND_HEAVY_BEAT_TRACKS]
        if filtered_tracks:
            tracks = filtered_tracks

    if not output_path:
        output_path = str(EXPORTS_DIR / f"soundtrack_bed_{int(target_duration)}s.wav")

    by_stem = {t.stem: t for t in tracks}
    preferred_order = MOOD_TRACK_PREFERENCES.get(mood, MOOD_TRACK_PREFERENCES["sacred_temple"])
    ordered_tracks = []

    # 1. Add matching curated tracks for chosen mood
    for name in preferred_order:
        if name in by_stem and (not sacred_mode or name not in ROCK_AND_HEAVY_BEAT_TRACKS):
            ordered_tracks.append(by_stem[name])
    # 2. Add remaining royalty-free tracks
    for t in tracks:
        if t not in ordered_tracks and (not sacred_mode or t.stem not in ROCK_AND_HEAVY_BEAT_TRACKS):
            ordered_tracks.append(t)

    if not ordered_tracks:
        ordered_tracks = tracks

    # If single track or short video (< 90 seconds), loop primary mood track
    if len(ordered_tracks) == 1 or target_duration <= 90:
        sel_track = ordered_tracks[0]
        cmd = [
            FFMPEG_PATH, "-y",
            "-stream_loop", "-1",
            "-i", str(sel_track),
            "-t", f"{target_duration:.2f}",
            "-c:a", "pcm_s16le",
            "-ar", "48000",
            str(output_path)
        ]
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        return str(output_path)

    # Probe duration of tracks and pick enough tracks to cover target_duration
    selected_tracks = []
    track_durs = []
    cum_duration = 0.0
    import re

    idx = 0
    while cum_duration < target_duration:
        t = ordered_tracks[idx % len(ordered_tracks)]
        idx += 1
        res = subprocess.run([FFMPEG_PATH, "-i", str(t)], stderr=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True)
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", res.stderr)
        d = (int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))) if m else 180.0

        selected_tracks.append(t)
        track_durs.append(d)
        cum_duration += (d - 2.5) # with 2.5s crossfade overlap
        if idx >= len(ordered_tracks) * 2:
            break

    # If long feature movie (>= 30 mins) ensure at least 10 tracks are represented
    if target_duration >= 1800 and len(selected_tracks) < 10 and len(ordered_tracks) >= 10:
        for t in ordered_tracks:
            if t not in selected_tracks and len(selected_tracks) < 10:
                selected_tracks.append(t)
                res = subprocess.run([FFMPEG_PATH, "-i", str(t)], stderr=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True)
                m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", res.stderr)
                d = (int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))) if m else 180.0
                track_durs.append(d)

    # Build FFmpeg filter complex with smooth crossfades
    inputs = []
    for t in selected_tracks:
        inputs.extend(["-i", str(t)])

    filter_parts = []
    for i, d in enumerate(track_durs):
        fade_out_st = max(0.5, d - 2.5)
        filter_parts.append(f"[{i}:a]afade=t=in:st=0:d=2.0,afade=t=out:st={fade_out_st:.2f}:d=2.5[a{i}]")
    concat_in = "".join(f"[a{i}]" for i in range(len(selected_tracks)))
    filter_str = ";".join(filter_parts) + f";{concat_in}concat=n={len(selected_tracks)}:v=0:a=1[outa]"

    cmd = [
        FFMPEG_PATH, "-y",
        *inputs,
        "-filter_complex", filter_str,
        "-map", "[outa]",
        "-t", f"{target_duration:.2f}",
        "-c:a", "pcm_s16le",
        "-ar", "48000",
        str(output_path)
    ]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    return str(output_path)

def mix_with_auto_ducking(
    speech_audio_path: str,
    music_path: str,
    output_path: str = None,
    duck_level_db: float = -14.0,
    music_volume: float = None,
    speech_boost: float = None,
    ducking_depth_pct: float = 75.0,
    music_level_pct: float = 40.0
) -> str:
    """
    Uses FFmpeg sidechain compression to automatically duck background music
    whenever voice dialogue is detected, with smooth attack and release curves.
    When dialogue stops (driving pauses, scenic B-roll), music smoothly swells up!
    Supports interactive ducking depth percentage and background music volume sliders.
    """
    sp_p = Path(speech_audio_path)
    if not output_path:
        output_path = str(EXPORTS_DIR / f"ducked_mix_{sp_p.stem}.wav")

    # Scaled parameters from user sliders:
    if music_volume is None:
        music_volume = max(0.05, min(1.0, float(music_level_pct) / 100.0))
    if speech_boost is None:
        speech_boost = 1.25 + (float(ducking_depth_pct) / 100.0) * 0.35

    threshold = max(0.015, 0.050 - (float(ducking_depth_pct) / 100.0) * 0.030)
    ratio = 2.0 + (float(ducking_depth_pct) / 100.0) * 8.0
    release_ms = int(350 + (float(ducking_depth_pct) / 100.0) * 300)

    # Dynamic Breathing Sidechain Compressor:
    # 1. Baseline music volume scaled to user-selected level.
    # 2. Sidechain compressor monitors human vocal frequencies via boosted highpassed key [sp_trigger].
    #    When speech is detected, music decisively ducks according to user ratio & threshold.
    #    When speech pauses, music smoothly swells back up over release_ms.
    # 3. Clean speech is boosted prominently forward and mixed with normalize=0!
    filtergraph = (
        f"[1:a]volume={music_volume:.2f}[bgm];"
        f"[0:a]asplit=2[sp_raw][sp_key];"
        f"[sp_key]highpass=f=120,volume=2.5[sp_trigger];"
        f"[bgm][sp_trigger]sidechaincompress=threshold={threshold:.3f}:ratio={ratio:.1f}:attack=15:release={release_ms}[ducked_bgm];"
        f"[sp_raw]volume={speech_boost:.2f}[sp];"
        f"[sp][ducked_bgm]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[out]"
    )

    cmd = [
        FFMPEG_PATH,
        "-y",
        "-i", str(speech_audio_path),
        "-stream_loop", "-1",
        "-i", str(music_path),
        "-filter_complex", filtergraph,
        "-map", "[out]",
        "-c:a", "pcm_s16le",
        "-ar", "48000",
        str(output_path)
    ]

    subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    return str(output_path)


_TRACK_MOOD_HINTS = {
    "calm": ("life_of_riley", "parasail", "watch_it_glow", "airport_lounge", "clean_soul", "somewhere_sunny", "lilac", "love_me"),
    "road_groove": ("world_map", "open_highway", "carpe_diem", "stalling", "marvin", "our_distance", "bossa", "daily_beetle"),
    "upbeat": ("funkorama", "protofunk", "werq", "carefree", "upbeat", "groove", "sunset_strut", "get_tough"),
    "high_energy": ("hot_heat", "heavy", "desert_brawl", "rock", "blast_off", "march", "fire_breather", "ruthless"),
}

_EMOTION_KEYWORDS = {
    "calm": {"temple", "mandir", "peace", "calm", "morning", "sunrise", "tea", "garden", "sleep", "night", "hotel", "relax", "quiet"},
    "road_groove": {"highway", "road", "drive", "driving", "ride", "way", "siliguri", "forbes", "ayodhya", "gorakhpur", "journey", "km", "view", "bridge"},
    "upbeat": {"awesome", "fun", "good", "happy", "food", "eat", "enjoy", "friends", "collage", "laugh", "nice", "boba", "matcha", "safari"},
    "high_energy": {"fast", "throttle", "speed", "tiger", "wow", "amazing", "rush", "heavy", "action", "crazy", "epic", "race", "boom"},
}


def profile_music_library() -> list[dict]:
    """
    Analyzes every track in raw_input/MUSIC (BPM, RMS energy, and emotion category)
    and caches the profile in raw_input/MUSIC/.music_energy_cache.json.
    """
    import json
    from backend.config import RAW_INPUT_DIR

    tracks = get_available_soundtracks()
    if not tracks:
        return []

    cache_path = RAW_INPUT_DIR / "MUSIC" / ".music_energy_cache.json"
    cache = {}
    if cache_path.exists():
        try:
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
        except Exception:
            cache = {}

    profiles = []
    dirty = False
    for t in tracks:
        key = f"{t.name}:{t.stat().st_size}"
        if key in cache:
            profiles.append({**cache[key], "path": str(t)})
            continue

        # Fast 30s sample probe via FFmpeg -> 16kHz mono float32 for RMS + onset pace
        rms = 0.12
        bpm = 105.0
        try:
            cmd = [FFMPEG_PATH, "-y", "-t", "30", "-i", str(t), "-ac", "1", "-ar", "16000", "-f", "s16le", "-"]
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=15)
            if res.stdout:
                samples = np.frombuffer(res.stdout, dtype=np.int16).astype(np.float32) / 32768.0
                if len(samples) > 1600:
                    rms = float(np.sqrt(np.mean(samples ** 2)))
                    # Frame onset energy every 50ms -> estimate tempo
                    hop = 800
                    n_fr = len(samples) // hop
                    env = np.sqrt(np.mean(samples[:n_fr * hop].reshape(n_fr, hop) ** 2, axis=1))
                    diff = np.maximum(0.0, np.diff(env))
                    peaks = int(np.sum(diff > (np.mean(diff) + 1.2 * np.std(diff))))
                    dur_s = len(samples) / 16000.0
                    est_bpm = (peaks / max(1.0, dur_s)) * 60.0
                    while est_bpm > 155:
                        est_bpm /= 2.0
                    while est_bpm < 70 and est_bpm > 1:
                        est_bpm *= 2.0
                    bpm = round(float(est_bpm), 1)
        except Exception:
            pass

        low_stem = t.stem.lower()
        mood_cat = None
        for cat, hints in _TRACK_MOOD_HINTS.items():
            if any(h in low_stem for h in hints):
                mood_cat = cat
                break
        if not mood_cat:
            if rms >= 0.22 or bpm >= 128:
                mood_cat = "high_energy"
            elif rms >= 0.15 or bpm >= 112:
                mood_cat = "upbeat"
            elif rms >= 0.09:
                mood_cat = "road_groove"
            else:
                mood_cat = "calm"

        energy_score = round(min(1.0, (rms / 0.28) * 0.65 + ((bpm - 70.0) / 80.0) * 0.35), 3)
        entry = {
            "name": t.name,
            "stem": t.stem,
            "rms": round(rms, 4),
            "bpm": bpm,
            "energy": energy_score,
            "category": mood_cat,
        }
        cache[key] = entry
        profiles.append({**entry, "path": str(t)})
        dirty = True

    if dirty:
        try:
            cache_path.write_text(json.dumps(cache, indent=2), encoding="utf-8")
        except Exception:
            pass

    return profiles


def analyze_vlog_energy_blocks(v1_clips: list[dict], target_duration_sec: float, block_sec: float = 90.0) -> list[dict]:
    """
    Divides the vlog timeline into ~90s chapters and scores each chapter's
    Speed (speech/cut pace), Emotion (spoken keywords), and Energy (0..1),
    then assigns the best matching track from raw_input/MUSIC/.
    """
    profiles = profile_music_library()
    if not profiles:
        return []

    total_dur = max(10.0, float(target_duration_sec or 60.0))
    n_blocks = max(1, int(round(total_dur / max(45.0, block_sec))))
    actual_block_sec = total_dur / n_blocks

    # Map v1_clips onto timeline [start, end]
    timeline_clips = []
    cur_t = 0.0
    for c in (v1_clips or []):
        d = float(c.get("duration", 4.0) or 4.0)
        timeline_clips.append((cur_t, cur_t + d, c))
        cur_t += d

    by_cat = {"calm": [], "road_groove": [], "upbeat": [], "high_energy": []}
    for p in profiles:
        by_cat.setdefault(p["category"], []).append(p)
    for cat in by_cat:
        by_cat[cat].sort(key=lambda x: x["energy"])

    assignments = []
    last_track_name = None

    for b_idx in range(n_blocks):
        b_start = b_idx * actual_block_sec
        b_end = (b_idx + 1) * actual_block_sec
        b_clips = [c for (cs, ce, c) in timeline_clips if ce > b_start and cs < b_end]

        n_cuts = len(b_clips)
        n_words = sum(len(c.get("words", []) or []) for c in b_clips)
        words_per_sec = n_words / max(1.0, actual_block_sec)
        cuts_per_min = n_cuts / max(0.25, actual_block_sec / 60.0)

        # Speed score (0..1)
        speed_score = min(1.0, (words_per_sec / 2.6) * 0.6 + (cuts_per_min / 14.0) * 0.4)

        # Emotion keyword vote
        cat_votes = {"calm": 0, "road_groove": 0, "upbeat": 0, "high_energy": 0}
        for c in b_clips:
            txt_words = {str(w.get("word") or w.get("text") or "").lower().strip(".,!?") for w in (c.get("words") or [])}
            for cat, kws in _EMOTION_KEYWORDS.items():
                cat_votes[cat] += len(txt_words & kws)

        # Determine dominant emotion/energy bucket
        best_kw_cat = max(cat_votes, key=cat_votes.get)
        if cat_votes[best_kw_cat] >= 2:
            chosen_cat = best_kw_cat
        elif speed_score >= 0.72:
            chosen_cat = "high_energy"
        elif speed_score >= 0.46:
            chosen_cat = "upbeat"
        elif speed_score >= 0.22:
            chosen_cat = "road_groove"
        else:
            chosen_cat = "calm"

        # Pick track from chosen_cat (or nearest neighbor) without repeating last track
        pool = list(by_cat.get(chosen_cat) or [])
        if not pool:
            pool = sorted(profiles, key=lambda x: abs(x["energy"] - speed_score))
        candidates = [p for p in pool if p["name"] != last_track_name] or pool
        picked = candidates[b_idx % len(candidates)]
        last_track_name = picked["name"]

        assignments.append({
            "chapter": b_idx + 1,
            "start_sec": round(b_start, 2),
            "end_sec": round(b_end, 2),
            "duration_sec": round(b_end - b_start, 2),
            "speed_score": round(speed_score, 2),
            "cuts_in_block": n_cuts,
            "emotion": chosen_cat,
            "track_name": picked["name"],
            "track_path": picked["path"],
            "track_bpm": picked["bpm"],
            "track_energy": picked["energy"],
        })

    return assignments


def build_emotion_matched_soundtrack_bed(
    v1_clips: list[dict],
    target_duration_sec: float,
    output_path: str = None,
) -> tuple[str, list[dict]]:
    """
    Normalizes assigned tracks from raw_input/MUSIC/ to 48kHz stereo WAV, trims each
    chapter to its exact block duration, builds PREMIERE_SOUNDTRACK_BED.wav, and writes
    final_export/MUSIC_ASSIGNMENT_LOG.txt.
    """
    from backend.config import FINAL_EXPORT_DIR

    if not output_path:
        output_path = str(FINAL_EXPORT_DIR / "PREMIERE_SOUNDTRACK_BED.wav")

    assignments = analyze_vlog_energy_blocks(v1_clips, target_duration_sec, block_sec=90.0)
    if not assignments:
        return ("", [])

    music_out_dir = FINAL_EXPORT_DIR / "MUSIC"
    music_out_dir.mkdir(parents=True, exist_ok=True)

    seg_wavs = []
    for a in assignments:
        seg_p = music_out_dir / f".tmp_chap_{a['chapter']:02d}_{Path(a['track_name']).stem}.wav"
        cmd = [
            FFMPEG_PATH, "-y",
            "-stream_loop", "-1",
            "-i", a["track_path"],
            "-t", f"{a['duration_sec']:.3f}",
            "-vn",
            "-af", "afade=t=in:st=0:d=0.6,afade=t=out:st=" + f"{max(0.0, a['duration_sec']-0.8):.3f}:d=0.8",
            "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2",
            str(seg_p),
        ]
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        if seg_p.exists() and seg_p.stat().st_size > 0:
            seg_wavs.append(seg_p)

    if not seg_wavs:
        return ("", assignments)

    concat_txt = FINAL_EXPORT_DIR / ".tmp_emo_music_concat.txt"
    concat_txt.write_text("\n".join([f"file '{str(w).replace(chr(92), '/')}'" for w in seg_wavs]) + "\n", encoding="utf-8")
    subprocess.run(
        [FFMPEG_PATH, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-t", f"{target_duration_sec:.3f}", "-c", "copy", str(output_path)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True
    )
    concat_txt.unlink(missing_ok=True)
    for w in seg_wavs:
        w.unlink(missing_ok=True)

    # Write human-readable assignment log
    log_p = FINAL_EXPORT_DIR / "MUSIC_ASSIGNMENT_LOG.txt"
    lines = [
        "AI AUTO VIDEO EDITOR — SPEED / EMOTION / ENERGY MUSIC ASSIGNMENT",
        f"Source: raw_input/MUSIC/ ({len(profile_music_library())} tracks) | Chapters: {len(assignments)}",
        "=" * 92,
    ]
    for a in assignments:
        lines.append(
            f"Ch {a['chapter']:02d} | {a['start_sec']:6.1f}s - {a['end_sec']:6.1f}s | "
            f"Emotion={a['emotion']:<11} | Speed={a['speed_score']:.2f} | "
            f"Track={a['track_name']} ({a['track_bpm']} BPM, E={a['track_energy']:.2f})"
        )
    log_p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return (str(output_path), assignments)

