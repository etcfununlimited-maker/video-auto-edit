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
    """
    f0 = estimate_dominant_pitch_hz(media_path)
    if 0.0 < f0 < 168.0:
        return ("male_anirban", -11.7, 1.30)
    return ("female_aditi", -14.0, 1.00)
