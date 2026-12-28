# Learning: Near-Field Speech Gating vs. Ambient / Street Noise Muting (`A1`)

**Recorded:** `12/28 11:08 P.M. IST`  
**Reference Project:** `Untitled_LINKED.prproj` (`158` `A1` clips analyzed; `116` resolved to local raw media)  
**Example Clip:** `IMG_2972.MOV` (dense, flat-envelope street/ambient noise on `A1` that must be muted)

---

## 1. Core Editorial Rule (Permanent for All Future Vlogs)

1. **Keep `A1` Audio ONLY for Near-Field Speech:**
   - **Anirban** (male, dominant F0 `< 168 Hz`, boosted `+30%` / `-11.7 LUFS` / `1.30x`)
   - **Aditi** (female, dominant F0 `>= 168 Hz`, baseline `-14.0 LUFS` / `1.00x`)
   - **Other Prominent Person Close to the Mic** (clear near-field dialogue/interview with high SNR & syllabic modulation)
2. **Mute `A1` Audio (`0.00x` / `-inf dB`) for All Ambient & Street Noise:**
   - Mute **entire clips** that contain only street noise, traffic, engine hum, wind, temple bells/crowd chatter, or distant unintelligible voices.
   - Mute **sub-clip segments within the SAME clip** immediately after Anirban, Aditi, or a prominent speaker finishes speaking (do **not** leave `A1` unmuted for trailing ambient/street noise at the end or in long pauses inside a clip).
3. **Razor-Split `A1` + `1.0s` Post-Speech Tail + `enabled=TRUE` (No Keyframes, No `<IsMuted>true</IsMuted>`):**
   - Leave **`1.0 second` (`post_pad_sec = 1.00s`)** unmuted after every spoken timestamp so trailing syllables/vocals are never cut off midway.
   - **Never disable `A1` (`<enabled>FALSE</enabled>` / `<IsMuted>true</IsMuted>`) and never bake `Level` keyframes:** Razor-split `A1` at speech boundaries with `enabled=TRUE` and a flat `0.0` `Audio Levels` value on ambient pieces, so dragging the volume bar up once in Premiere Pro restores sound immediately.

---

## 2. Why Current `voice_leveler.py` Missed This (Gap Identified)

- `backend/pipeline/voice_leveler.py` currently returns `("female_aditi", -14.0, 1.00)` whenever `f0 == 0.0` (non-speech), leaving pure ambient/street-noise clips at **full `1.00x` volume**.
- It only inspects the **first `12.0s`** at the **clip level** and does not emit **sub-clip mute keyframes / spans** for non-speech tails after a speaker finishes.
- **Flat-Envelope Street Noise Trap (`IMG_2972.MOV`):** Steady engine/traffic/horn noise can still produce harmonic autocorrelation peaks (`91.8%` F0 hits in a naive detector). Near-field speech must also pass:
  1. **Syllabic Modulation / Crest Check:** Near-field speech has strong dynamic range (`p90 - p10 >= 10 dB` RMS envelope spread), whereas steady street/engine noise (`IMG_2972.MOV`) has a flat, compressed noise floor.
  2. **Whisper / Silero-VAD Speech Probability:** Require actual transcribed speech tokens (Whisper word timestamps) or Silero VAD speech probability `>= 0.55` before keeping `A1` unmuted.

---

## 3. Audit Summary of `Untitled_LINKED.prproj` (`116` Resolved `A1` Clips)

| Category | Count | Meaning & Action |
| :--- | :---: | :--- |
| **`MUTE_ALL`** (`< 12%` vocal activity) | **27** | Pure ambient/street/crowd noise (`IMG_2982.MOV`, `IMG_2998.MOV`, `IMG_3016.MOV`, `IMG_3022.MOV`, `IMG_3031.MOV`, `IMG_3034.MOV`, `IMG_E3039.MOV`, `IMG_3042.MOV`, `IMG_3043.MOV`, `IMG_3045.MOV`, `IMG_3047.MOV`, `IMG_3048.MOV`, etc.) → **Mute 100% of `A1`**. |
| **`KEEP_PARTIAL_MUTE_TAIL`** (`12–80%` speech) | **59** | Contains real speech **plus** ambient/street-noise tails or gaps (e.g., `IMG_2956.MOV`: keep `0.0–3.7s`, mute `3.7–5.57s`; `IMG_2973.MOV`, `IMG_2976.MOV`, `IMG_2978.MOV`, `IMG_2980.MOV`, `IMG_2981.MOV`, `IMG_2995.MOV`, `IMG_3010.MOV`, `20261213_132741.mp4`) → **Keep speech spans, mute trailing/gap ambient noise via `A1` volume keyframes**. |
| **`KEEP_FULL`** (`>= 80%` harmonic activity) | **30** | Mostly continuous speech, **except** steady harmonic street/engine noise like `IMG_2972.MOV` (`72.5s–82.3s`) which must be filtered out using the **Syllabic Modulation + Whisper/Silero-VAD** check above. |

---

## 4. Planned Implementation Spec for `V5_PRO` Pipeline

1. **Upgrade `voice_leveler.py` & `xml_exporter.py` (Implemented `v5.5.6`):**
   - Cross-check each `A1` clip using **4 combined signals**:
     1. **Transcription-Based (`transcriber.py` cached Whisper words + RMS check)**
     2. **Close-to-Mic Vocal dB Rise (`>= +6.0 dB` speech-band `280–3400 Hz` rise + F0 harmonicity `>= 0.36`)**
     3. **YuNet Frontal-Face / Pose Detection (`detect_facing_camera_speaker`, lowers spike threshold to `+4.5 dB` when facing camera)**
     4. **`1.0` Second Post-Speech Unmute Tail (`post_pad_sec = 1.00s`)** so trailing vocals are never cut off midway.
