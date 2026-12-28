"""
Speaker Pitch & Voice Energy Leveler (Anirban +30% over Aditi)
Detects dominant vocal fundamental frequency (F0) per clip using numpy
autocorrelation on 16 kHz mono PCM audio:
- Male voice (Anirban, median F0 < 168 Hz): boosted +30% (+2.28 dB, -11.7 LUFS, 1.30x XML volume)
- Female voice (Aditi, median F0 >= 168 Hz) or non-speech: baseline (-14.0 LUFS, 1.00x XML volume)
"""
import subprocess
import numpy as np
from backend.config import FFMPEG_PATH


def estimate_dominant_pitch_hz(media_path: str, max_sec: float = 12.0) -> float:
    """Return median voiced fundamental frequency (Hz) in [75, 300], or 0.0 if no speech."""
    try:
        sr = 16000
        cmd = [
            FFMPEG_PATH, "-y", "-v", "quiet",
            "-i", str(media_path),
            "-t", f"{max_sec:.1f}",
            "-vn", "-ac", "1", "-ar", str(sr),
            "-f", "f32le", "pipe:1"
        ]
        r = subprocess.run(cmd, capture_output=True, timeout=12)
        if not r.stdout or len(r.stdout) < sr * 2:
            return 0.0
        audio = np.frombuffer(r.stdout, dtype=np.float32)
        frame_len = 512  # 32 ms
        hop = 256
        min_lag = sr // 300  # 300 Hz
        max_lag = sr // 75   # 75 Hz
        pitches = []
        for i in range(0, len(audio) - frame_len, hop):
            frame = audio[i:i + frame_len]
            rms = float(np.sqrt(np.mean(frame * frame)))
            if rms < 0.015:
                continue
            frame = frame - float(np.mean(frame))
            ac = np.correlate(frame, frame, mode="full")[frame_len - 1:]
            if ac[0] <= 1e-8:
                continue
            ac_slice = ac[min_lag:max_lag + 1]
            peak_idx = int(np.argmax(ac_slice))
            peak_val = float(ac_slice[peak_idx]) / float(ac[0])
            if peak_val > 0.35:
                f0 = sr / float(min_lag + peak_idx)
                pitches.append(f0)
        if len(pitches) < 5:
            return 0.0
        return float(np.median(pitches))
    except Exception:
        return 0.0


def get_speaker_loudness_target(media_path: str) -> tuple[str, float, float]:
    """
    Returns (speaker_label, target_lufs, xml_volume_scalar).
    Anirban (male, F0 < 168 Hz) gets +30% (+2.28 dB) energy over Aditi (-14.0 LUFS, 1.00x).
    Pure ambient/non-speech (F0 == 0.0) returns ("ambient_mute", -60.0, 0.00).
    """
    f0 = estimate_dominant_pitch_hz(media_path)
    if f0 <= 0.0:
        return ("ambient_mute", -60.0, 0.00)
    if f0 < 168.0:
        return ("male_anirban", -11.7, 1.30)
    return ("female_aditi", -14.0, 1.00)


def load_cached_transcript_words(media_path: str) -> list[dict] | None:
    """Reuse existing transcriber.py word-level timestamps from UPLOADS_DIR cache (zero extra Whisper cost)."""
    import json
    from pathlib import Path
    from backend.config import UPLOADS_DIR
    stem = Path(media_path).stem
    for cand in (
        UPLOADS_DIR / f".transcript_cache_{stem}_roman.json",
        UPLOADS_DIR / f".transcript_cache_{stem}.json",
    ):
        if cand.exists():
            try:
                data = json.loads(cand.read_text(encoding="utf-8"))
                if isinstance(data, dict) and "words" in data:
                    return data["words"]
            except Exception:
                pass
    return None


def compute_speech_gate_spans(
    media_path: str,
    in_sec: float,
    out_sec: float,
    word_items: list[dict] | None = None,
    rms_thresh: float = 0.012,
    pad_sec: float = 0.15,
    post_pad_sec: float = 1.00,
    merge_gap_sec: float = 0.60,
) -> tuple[str, list[tuple[float, float]]]:
    """
    Reuses transcriber.py word timestamps + a fast <1s numpy RMS energy check
    to separate near-field speech from ambient/street noise (including post-speech tails).
    Leaves `post_pad_sec` (default 1.0s) unmuted after each spoken timestamp so vocals
    are never cut off midway.
    Returns (status, merged_local_spans):
      - ("NO_CACHE", []) when no cached word timestamps exist
      - ("MUTE_ALL", []) when no near-field speech words exist in [in_sec, out_sec]
      - ("KEEP_FULL", spans) when speech covers >= 85% of the clip
      - ("GATED_PARTIAL", spans) when speech + ambient tail/gaps exist
    """
    if word_items is None:
        word_items = load_cached_transcript_words(media_path)
    if word_items is None:
        return ("NO_CACHE", [])

    dur = max(0.1, float(out_sec) - float(in_sec))
    local_words = []
    for w in word_items:
        ws = float(w.get("start", 0.0))
        we = float(w.get("end", 0.0))
        if we <= in_sec or ws >= out_sec:
            continue
        ls = max(0.0, ws - in_sec)
        le = min(dur, we - in_sec)
        if le > ls:
            local_words.append((ls, le))

    if not local_words:
        return ("MUTE_ALL", [])

    # Fast single-pass 16 kHz PCM RMS check per word window
    sr = 16000
    audio = None
    try:
        r = subprocess.run(
            [FFMPEG_PATH, "-y", "-v", "quiet", "-ss", f"{in_sec:.3f}", "-t", f"{dur:.3f}",
             "-i", str(media_path), "-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "pipe:1"],
            capture_output=True, timeout=12,
        )
        if r.stdout and len(r.stdout) >= 640:
            audio = np.frombuffer(r.stdout, dtype=np.float32)
    except Exception:
        audio = None

    kept = []
    for ls, le in local_words:
        if audio is not None:
            i0 = max(0, int(ls * sr))
            i1 = min(len(audio), int(le * sr))
            if i1 > i0 and float(np.sqrt(np.mean(audio[i0:i1] ** 2))) < rms_thresh:
                continue
        kept.append((max(0.0, ls - pad_sec), min(dur, le + post_pad_sec)))

    if not kept:
        return ("MUTE_ALL", [])

    merged: list[tuple[float, float]] = []
    for s0, e0 in sorted(kept):
        if merged and s0 <= merged[-1][1] + merge_gap_sec:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e0))
        else:
            merged.append((round(s0, 3), round(e0, 3)))

    cov = sum(e - s for s, e in merged) / dur
    if cov >= 0.85 and merged[0][0] <= 0.30 and merged[-1][1] >= dur - 0.35:
        return ("KEEP_FULL", merged)
    return ("GATED_PARTIAL", merged)
