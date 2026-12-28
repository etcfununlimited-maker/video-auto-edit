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


def detect_facing_camera_speaker(media_path: str, in_sec: float, out_sec: float) -> bool:
    """
    Uses YuNet frontal-face + eye/nose symmetry pose check at the midpoint of [in_sec, out_sec]
    to detect if a person is speaking directly facing the camera.
    """
    try:
        import cv2
        from pathlib import Path
        yunet = Path(__file__).resolve().parent.parent / "models" / "face_detection_yunet_2023mar.onnx"
        if not yunet.exists():
            return False
        t_mid = max(0.0, float(in_sec) + (float(out_sec) - float(in_sec)) * 0.45)
        cap = cv2.VideoCapture(str(media_path))
        cap.set(cv2.CAP_PROP_POS_MSEC, t_mid * 1000.0)
        ok, frame = cap.read()
        cap.release()
        if not ok or frame is None:
            return False
        h, w = frame.shape[:2]
        scale = 480.0 / max(w, h)
        small = cv2.resize(frame, (int(w * scale), int(h * scale)))
        sh, sw = small.shape[:2]
        det = cv2.FaceDetectorYN.create(str(yunet), "", (sw, sh), 0.65, 0.3, 50)
        _, faces = det.detect(small)
        if faces is None:
            return False
        for f in faces:
            fw = float(f[2])
            re_x, le_x, nose_x, conf = float(f[4]), float(f[6]), float(f[8]), float(f[14])
            eye_span = abs(le_x - re_x)
            if eye_span > 4.0 and (fw / sw) >= 0.065:
                nose_ratio = (nose_x - min(re_x, le_x)) / eye_span
                if 0.22 <= nose_ratio <= 0.78 and conf >= 0.72:
                    return True
        return False
    except Exception:
        return False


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

    # Even if local_words is empty, continue to fast PCM vocal-dB spike check below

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

    # Hybrid fallback: catch un-transcribed Hindi/soft vocal dB spikes above clip noise floor
    # If YuNet confirms a person is directly facing the camera, use a slightly more sensitive +4.5 dB threshold.
    is_facing_cam = detect_facing_camera_speaker(media_path, in_sec, out_sec)
    db_rise_req = 4.5 if is_facing_cam else 6.0
    f0_req = 0.34 if is_facing_cam else 0.36
    if audio is not None and len(audio) >= 1600:
        win, hop = 1600, 800
        sp_dbs = []
        f0_pks = []
        freqs = np.fft.rfftfreq(win, 1.0 / sr)
        hann = np.hanning(win)
        sp_mask = (freqs >= 280) & (freqs <= 3400)
        for i in range(0, len(audio) - win + 1, hop):
            seg = audio[i:i + win]
            spec = np.abs(np.fft.rfft(seg * hann))
            sp_rms = float(np.sqrt(np.mean(spec[sp_mask] ** 2))) + 1e-9
            sp_dbs.append(20.0 * np.log10(sp_rms))
            sub = seg[544:1056] - float(np.mean(seg[544:1056]))
            ac = np.correlate(sub, sub, mode="full")[511:]
            pk = float(np.max(ac[53:214])) / float(ac[0]) if ac[0] > 1e-8 else 0.0
            f0_pks.append(pk)
        if sp_dbs:
            sp_arr = np.array(sp_dbs)
            sp_floor = float(np.percentile(sp_arr, 25))
            spike_ts = [
                idx * 0.05
                for idx in range(len(sp_arr))
                if (sp_arr[idx] - sp_floor >= db_rise_req) and (f0_pks[idx] >= f0_req)
            ]
            spike_spans = []
            for t in spike_ts:
                if spike_spans and t <= spike_spans[-1][1] + 0.60:
                    spike_spans[-1][1] = t + 0.10
                else:
                    spike_spans.append([t, t + 0.10])
            for s_sp, e_sp in spike_spans:
                if e_sp - s_sp >= 0.25:
                    kept.append((max(0.0, s_sp - pad_sec), min(dur, e_sp + post_pad_sec)))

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
