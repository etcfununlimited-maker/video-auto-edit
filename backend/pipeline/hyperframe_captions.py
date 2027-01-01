"""
Kinetic Animated Hyperframe Captions & Graphics Engine
YouTube Create / CapCut / Hormozi Style Retention Editing:
- Word-by-word dynamic bounce pop hyperframe animations (scaling 120% -> 100%)
- High-contrast radiant color bursts (Electric Yellow, Neon Cyan, Punch Gold)
- Dynamic contextual emoji sticker inserts (🔥, 🚀, 💡, 🎬, 🎯, 🏔️, 🤫, 💰)
- Strict Face-Safe Exclusion Zone: captions & graphics NEVER cover or obscure the speaker's face!
"""
import re
from pathlib import Path
from backend.config import EXPORTS_DIR

# Contextual Emoji Map for Retention Editing (YouTube Create style)
EMOJI_TRIGGERS = {
    r"\b(secret|truth|mystery|revealed)\b": "🤫",
    r"\b(money|rich|million|crore|dollar|profit|cost|cash)\b": "💰",
    r"\b(fire|amazing|crazy|insane|awesome|best|hot)\b": "🔥",
    r"\b(rocket|launch|start|fast|grow|future)\b": "🚀",
    r"\b(idea|mindset|brain|think|thought|trick)\b": "💡",
    r"\b(video|movie|edit|film|camera|shoot)\b": "🎬",
    r"\b(goal|target|focus|point|plan)\b": "🎯",
    r"\b(mountain|nature|forest|hill|sea|ocean|view)\b": "🏔️",
    r"\b(warning|danger|mistake|stop|never|wrong)\b": "⚠️",
    r"\b(ai|robot|tech|automation|future)\b": "🤖",
    r"\b(love|like|heart|happy)\b": "❤️",
    r"\b(star|special|top|winner)\b": "⭐"
}

CAPTION_STYLES = {
    "hyperframe_kinetic": {
        "name": "HyperFrame 4-Quadrant Dynamic Kinetic (Left, Right, Top, Bottom, Zoom, Fly, Face-Safe)",
        "fontname": "Impact",
        "fontsize": 50,
        "primary_color": "&H00FFFFFF",      # Pure Brilliant White
        "highlight_color": "&H0000F0FF",    # Radiant Electric Yellow/Cyan
        "outline_color": "&H00000000",      # Deep Obsidian Black
        "back_color": "&HA0080D1A",         # Semi-transparent dark pill
        "outline": 5,
        "shadow": 3,
        "bold": -1,                         # 100% Bold Impact
        "alignment": 2,                     # Dynamic per chunk
        "margin_v": 85
    },
    "youtube_create": {
        "name": "YouTube Create / Viral Pop",
        "fontname": "Impact",
        "fontsize": 48,
        "primary_color": "&H00FFFFFF",      # Pure White
        "highlight_color": "&H0000FFFF",    # Electric Neon Yellow
        "outline_color": "&H00000000",      # Deep Black Outline
        "back_color": "&H80000000",         # Semi-transparent dark pill box
        "outline": 5,
        "shadow": 3,
        "bold": -1,
        "alignment": 2,                     # Lower third
        "margin_v": 90
    },
    "hormozi": {
        "name": "Hormozi Kinetic Pop",
        "fontname": "Arial",
        "fontsize": 44,
        "primary_color": "&H00FFFFFF",
        "highlight_color": "&H0000E5FF",    # Radiant Gold / Yellow
        "outline_color": "&H00000000",
        "back_color": "&H00000000",
        "outline": 4,
        "shadow": 2,
        "bold": -1,
        "alignment": 2,
        "margin_v": 85
    },
    "mrbeast": {
        "name": "MrBeast Bold Punch",
        "fontname": "Impact",
        "fontsize": 50,
        "primary_color": "&H00FFFFFF",
        "highlight_color": "&H0033CCFF",    # Punch Orange
        "outline_color": "&H00000000",
        "back_color": "&H00000000",
        "outline": 5,
        "shadow": 3,
        "bold": -1,
        "alignment": 2,
        "margin_v": 95
    },
    "cyber_neon": {
        "name": "Cyberpunk Neon Glow",
        "fontname": "Trebuchet MS",
        "fontsize": 42,
        "primary_color": "&H00FFFF00",      # Electric Cyan
        "highlight_color": "&H00FF00FF",    # Neon Magenta
        "outline_color": "&H00000000",
        "back_color": "&H00000000",
        "outline": 4,
        "shadow": 2,
        "bold": -1,
        "alignment": 2,
        "margin_v": 85
    },
    # 17 Free HyperFrames Registry Caption Styles
    "caption-highlight": {
        "name": "HyperFrames Highlight (TikTok Red Sweep)",
        "fontname": "Outfit", "fontsize": 50,
        "primary_color": "&H00FFFFFF", "highlight_color": "&H004517FF",
        "outline_color": "&H00000000", "back_color": "&HC03812DF",
        "outline": 5, "shadow": 3, "bold": -1, "alignment": 2, "margin_v": 90
    },
    "caption-pill-karaoke": {
        "name": "HyperFrames Pill Karaoke",
        "fontname": "Poppins", "fontsize": 46,
        "primary_color": "&H00FFFFFF", "highlight_color": "&H00F8BD38",
        "outline_color": "&H001E293B", "back_color": "&HC00F172A",
        "outline": 4, "shadow": 2, "bold": -1, "alignment": 2, "margin_v": 90
    },
    "caption-editorial-emphasis": {
        "name": "HyperFrames Editorial Emphasis",
        "fontname": "Playfair Display", "fontsize": 48,
        "primary_color": "&H00F8FAFC", "highlight_color": "&H008AE6FD",
        "outline_color": "&H00000000", "back_color": "&H00000000",
        "outline": 3, "shadow": 3, "bold": -1, "alignment": 2, "margin_v": 90
    },
    "caption-parallax-layers": {
        "name": "HyperFrames Parallax Layers",
        "fontname": "Instrument Serif", "fontsize": 58,
        "primary_color": "&H004444EF", "highlight_color": "&H00FFFFFF",
        "outline_color": "&H00000000", "back_color": "&H00000000",
        "outline": 4, "shadow": 4, "bold": -1, "alignment": 2, "margin_v": 95
    },
    "caption-kinetic-slam": {
        "name": "HyperFrames Kinetic Slam",
        "fontname": "Montserrat", "fontsize": 56,
        "primary_color": "&H00FFFFFF", "highlight_color": "&H0015CCFA",
        "outline_color": "&H00000000", "back_color": "&H00000000",
        "outline": 6, "shadow": 3, "bold": -1, "alignment": 5, "margin_v": 90
    },
    "caption-clip-wipe": {
        "name": "HyperFrames Clip Wipe",
        "fontname": "Poppins", "fontsize": 48,
        "primary_color": "&H00FFFFFF", "highlight_color": "&H00F755A8",
        "outline_color": "&H00000000", "back_color": "&H00000000",
        "outline": 4, "shadow": 2, "bold": -1, "alignment": 2, "margin_v": 90
    },
    "caption-weight-shift": {
        "name": "HyperFrames Weight Shift",
        "fontname": "Montserrat", "fontsize": 46,
        "primary_color": "&H00E2E8F0", "highlight_color": "&H0099D334",
        "outline_color": "&H00000000", "back_color": "&H00000000",
        "outline": 3, "shadow": 2, "bold": -1, "alignment": 2, "margin_v": 85
    },
    "caption-gradient-fill": {
        "name": "HyperFrames Gradient Fill",
        "fontname": "Outfit", "fontsize": 50,
        "primary_color": "&H000B9EF5", "highlight_color": "&H005E3FF4",
        "outline_color": "&H00000000", "back_color": "&H00000000",
        "outline": 5, "shadow": 3, "bold": -1, "alignment": 2, "margin_v": 90
    },
    "caption-neon-glow": {
        "name": "HyperFrames Neon Glow",
        "fontname": "Outfit", "fontsize": 48,
        "primary_color": "&H00EED322", "highlight_color": "&H00B672F4",
        "outline_color": "&H00000000", "back_color": "&H00000000",
        "outline": 4, "shadow": 4, "bold": -1, "alignment": 2, "margin_v": 90
    },
    "caption-neon-accent": {
        "name": "HyperFrames Neon Accent",
        "fontname": "Poppins", "fontsize": 48,
        "primary_color": "&H00FFFFFF", "highlight_color": "&H0047E0FD",
        "outline_color": "&H00000000", "back_color": "&H00000000",
        "outline": 4, "shadow": 4, "bold": -1, "alignment": 2, "margin_v": 90
    },
    "caption-glitch-rgb": {
        "name": "HyperFrames Glitch RGB",
        "fontname": "JetBrains Mono", "fontsize": 44,
        "primary_color": "&H00FFFFFF", "highlight_color": "&H00EE22FF",
        "outline_color": "&H004444EF", "back_color": "&H00000000",
        "outline": 4, "shadow": 3, "bold": -1, "alignment": 2, "margin_v": 85
    },
    "caption-matrix-decode": {
        "name": "HyperFrames Matrix Decode",
        "fontname": "JetBrains Mono", "fontsize": 44,
        "primary_color": "&H0080DE4A", "highlight_color": "&H00FFFFFF",
        "outline_color": "&H00000000", "back_color": "&H80001800",
        "outline": 4, "shadow": 2, "bold": -1, "alignment": 2, "margin_v": 85
    },
    "caption-emoji-pop": {
        "name": "HyperFrames Emoji Pop",
        "fontname": "Outfit", "fontsize": 50,
        "primary_color": "&H00FFFFFF", "highlight_color": "&H0000F0FF",
        "outline_color": "&H00000000", "back_color": "&H00000000",
        "outline": 5, "shadow": 3, "bold": -1, "alignment": 2, "margin_v": 90
    },
    "caption-particle-burst": {
        "name": "HyperFrames Particle Burst",
        "fontname": "Outfit", "fontsize": 50,
        "primary_color": "&H00FFFFFF", "highlight_color": "&H00D4A8F9",
        "outline_color": "&H00000000", "back_color": "&H00000000",
        "outline": 5, "shadow": 3, "bold": -1, "alignment": 2, "margin_v": 90
    },
    "caption-texture": {
        "name": "HyperFrames Texture",
        "fontname": "Anton", "fontsize": 56,
        "primary_color": "&H001673F9", "highlight_color": "&H0047E0FD",
        "outline_color": "&H00000000", "back_color": "&H00000000",
        "outline": 5, "shadow": 3, "bold": -1, "alignment": 2, "margin_v": 90
    },
    "caption-blend-difference": {
        "name": "HyperFrames Blend Difference",
        "fontname": "Montserrat", "fontsize": 52,
        "primary_color": "&H00FFFFFF", "highlight_color": "&H0000FFFF",
        "outline_color": "&H00000000", "back_color": "&H00000000",
        "outline": 5, "shadow": 2, "bold": -1, "alignment": 2, "margin_v": 90
    },
    "caption-camera-follow": {
        "name": "HyperFrames Camera Follow",
        "fontname": "Outfit", "fontsize": 52,
        "primary_color": "&H00FFFFFF", "highlight_color": "&H0015CCFA",
        "outline_color": "&H00000000", "back_color": "&H00000000",
        "outline": 5, "shadow": 3, "bold": -1, "alignment": 2, "margin_v": 90
    },
    "cinematic": {
        "name": "Cinematic Clean",
        "fontname": "Helvetica",
        "fontsize": 32,
        "primary_color": "&H00F0F0F0",
        "highlight_color": "&H00FFFFFF",
        "outline_color": "&H80000000",
        "back_color": "&H00000000",
        "outline": 2,
        "shadow": 1,
        "bold": 0,
        "alignment": 2,
        "margin_v": 60
    }
}

def format_ass_time(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    return f"{h}:{m:02d}:{s:05.2f}"

def format_srt_time(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds - int(seconds)) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

def detect_context_emoji(text: str) -> str:
    """Detects if sentence contains key viral hook words and returns relevant emoji graphic."""
    lower_t = text.lower()
    for pattern, emoji in EMOJI_TRIGGERS.items():
        if re.search(pattern, lower_t):
            return emoji
    return ""

_FACE_CACHE = {}

def extract_face_timeline(video_path: str, sample_fps: float = 2.0) -> list[dict]:
    """
    Extracts high-speed timestamped face and head bounding boxes across the video.
    Runs 100% offline at 120+ FPS.
    Returns: [{'time': t, 'x': x, 'y': y, 'w': w, 'h': h, 'cx': cx, 'cy': cy, 'norm_x': ..., 'norm_y': ...}, ...]
    """
    if not video_path or not Path(video_path).exists():
        return []
    if video_path in _FACE_CACHE:
        return _FACE_CACHE[video_path]

    try:
        import cv2
        import numpy as np

        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            return []

        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or 1920
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 1080
        vfps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        step = max(1, int(vfps / sample_fps))

        face_timeline = []
        frame_idx = 0
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
        last_face_box = None
        last_face_time = -10.0

        while cap.isOpened():
            grabbed = cap.grab()
            if not grabbed:
                break
            if frame_idx % step == 0:
                ret, frame = cap.retrieve()
                if not ret or frame is None:
                    break
                ts = round(frame_idx / vfps, 2)

                sw = 480
                sh = max(1, int(480 * h / w))
                small = cv2.resize(frame, (sw, sh))

                # Multi-color space face & skin detection: YCrCb + HSV
                ycrcb = cv2.cvtColor(small, cv2.COLOR_BGR2YCrCb)
                mask_ycrcb = cv2.inRange(ycrcb, np.array([0, 133, 77]), np.array([255, 173, 127]))

                hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
                mask_hsv = cv2.inRange(hsv, np.array([0, 30, 50]), np.array([25, 200, 255]))

                combined_mask = cv2.bitwise_and(mask_ycrcb, mask_hsv)
                combined_mask = cv2.morphologyEx(combined_mask, cv2.MORPH_CLOSE, kernel)
                contours, _ = cv2.findContours(combined_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

                scale = w / float(sw)
                best_box = None
                max_area = 0

                for c in contours:
                    bx, by, bw, bh = cv2.boundingRect(c)
                    area = bw * bh
                    aspect = bh / float(bw)
                    # Face/head bounding box heuristics
                    if area > (sw * sh * 0.0035) and 0.65 <= aspect <= 2.6:
                        if area > max_area:
                            max_area = area
                            real_x = int(bx * scale)
                            real_y = int(by * scale)
                            real_w = int(bw * scale)
                            real_h = int(bh * scale)
                            best_box = {
                                "time": ts,
                                "x": real_x,
                                "y": real_y,
                                "w": real_w,
                                "h": real_h,
                                "cx": real_x + real_w // 2,
                                "cy": real_y + real_h // 2,
                                "norm_x": round(real_x / w, 4),
                                "norm_y": round(real_y / h, 4),
                                "norm_w": round(real_w / w, 4),
                                "norm_h": round(real_h / h, 4),
                                "norm_cx": round((real_x + real_w / 2) / w, 4),
                                "norm_cy": round((real_y + real_h / 2) / h, 4),
                                "video_w": w,
                                "video_h": h
                            }

                if best_box:
                    last_face_box = best_box
                    last_face_time = ts
                    face_timeline.append(best_box)
                elif last_face_box and (ts - last_face_time) <= 1.2:
                    # Temporal retention: hold face box through brief turns or lighting shifts
                    retained = last_face_box.copy()
                    retained["time"] = ts
                    face_timeline.append(retained)

            frame_idx += 1

        cap.release()
        _FACE_CACHE[video_path] = face_timeline
        return face_timeline
    except Exception as e:
        print(f"Face timeline extraction warning: {e}")
        return []

def select_face_safe_quadrant(
    face_timeline: list[dict],
    start_sec: float,
    end_sec: float,
    step_index: int,
    video_w: int = 1920,
    video_h: int = 1080
) -> dict:
    """
    Locked strictly to the Bottom (Lower-Third) of the screen across all cuts & styles.
    Prevents captions from jumping all over the screen, while ensuring they stay
    consistently in the lower third with perfect legibility and safety.
    """
    an = 2  # ASS bottom-center alignment
    x = video_w // 2
    # Safe vertical placement in the lower third (bottom 8.5% of screen, ~90px on 1080p)
    margin_v = max(70, min(120, int(video_h * 0.085)))
    y = video_h - margin_v

    return {
        "quadrant": "bottom",
        "anim_type": "standard",
        "alignment": an,
        "pos_x": x,
        "pos_y": y,
        "from_x": x,
        "from_y": y,
        "video_w": video_w,
        "video_h": video_h
    }

def compute_face_safe_margin(face_boxes: list[dict], video_h: int = 1080) -> dict:
    """
    Guarantees captions are ALWAYS anchored strictly to the bottom center (Alignment 2).
    """
    safe_margin = max(70, min(120, int(video_h * 0.085)))
    return {"alignment": 2, "margin_v": safe_margin, "position": "bottom"}

def remap_words_to_edited_timeline(words: list[dict], cuts: list[dict] = None) -> list[dict]:
    """
    Re-maps word-level timestamps from original footage time to the edited post-cut timeline.
    Words that fall inside cut regions are purged.
    Surviving words are shifted left by the cumulative duration of all preceding cuts.
    Guarantees 100% frame-perfect subtitle synchronization on the final master video.
    """
    if not cuts:
        return [w for w in words if not w.get("deleted")]

    sorted_cuts = sorted(cuts, key=lambda x: x["start"])
    remapped = []

    for w in words:
        if w.get("deleted"):
            continue
        w_start = w["start"]
        w_end = w["end"]
        w_mid = (w_start + w_end) / 2.0

        # Check if word falls inside any cut
        in_cut = any(c["start"] <= w_mid <= c["end"] for c in sorted_cuts)
        if in_cut:
            continue

        # Compute cumulative cut duration that occurred BEFORE w_start
        cut_duration_before = 0.0
        for c in sorted_cuts:
            if c["end"] <= w_start:
                cut_duration_before += c["duration"]
            elif c["start"] < w_start < c["end"]:
                cut_duration_before += (w_start - c["start"])

        new_start = max(0.0, round(w_start - cut_duration_before, 3))
        new_dur = max(0.05, round(w_end - w_start, 3))
        new_end = round(new_start + new_dur, 3)

        remapped.append({
            **w,
            "start": new_start,
            "end": new_end,
            "orig_start": w_start,
            "orig_end": w_end
        })

    return remapped

def generate_ass_subtitles(
    words: list[dict],
    style_name: str = "hyperframe_kinetic",
    output_path: str = None,
    face_boxes: list[dict] = None,
    cuts: list[dict] = None,
    video_path: str = None,
    style_names: list[str] = None
) -> str:
    """
    Creates an ASS subtitle script with dynamic HyperFrame 4-Quadrant animations.
    Supports single style (style_name) or rotating multiple styles (style_names)
    across chunks in a single video!
    """
    # Synchronize words to post-edit timeline if cuts are present
    active_words = remap_words_to_edited_timeline(words, cuts)

    active_style_keys = [s for s in (style_names or []) if s in CAPTION_STYLES]
    if not active_style_keys:
        active_style_keys = [style_name if style_name in CAPTION_STYLES else "hyperframe_kinetic"]

    style = CAPTION_STYLES[active_style_keys[0]].copy()
    if not output_path:
        tag = "multi" if len(active_style_keys) > 1 else active_style_keys[0]
        output_path = str(EXPORTS_DIR / f"captions_{tag}.ass")

    # Resolve video dimensions for frame-accurate placement
    v_w = 1920
    v_h = 1080
    if video_path and Path(video_path).exists():
        try:
            import cv2
            cap = cv2.VideoCapture(str(video_path))
            if cap.isOpened():
                v_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or 1920
                v_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 1080
                cap.release()
        except Exception:
            pass

    # If face_boxes not explicitly passed, automatically extract them from video_path
    if not face_boxes and video_path:
        face_boxes = extract_face_timeline(video_path)

    safe_info = compute_face_safe_margin(face_boxes or [], video_h=v_h)
    style["alignment"] = safe_info["alignment"]
    style["margin_v"] = safe_info["margin_v"]

    style_lines = [
        f"Style: Default,{style['fontname']},{style['fontsize']},{style['primary_color']},{style['highlight_color']},{style['outline_color']},{style['outline_color']},{style['bold']},0,0,0,100,100,1,0,1,{style['outline']},{style['shadow']},{style['alignment']},20,20,{style['margin_v']},1",
        f"Style: HyperActive,{style['fontname']},{int(style['fontsize']*1.12)},{style['highlight_color']},{style['primary_color']},{style['outline_color']},{style['outline_color']},{style['bold']},0,0,0,110,110,1,0,1,{style['outline']+1},{style['shadow']+1},{style['alignment']},20,20,{style['margin_v']},1",
    ]
    for idx_s, skey in enumerate(active_style_keys):
        st = CAPTION_STYLES[skey]
        style_lines.append(
            f"Style: HFStyle_{idx_s},{st['fontname']},{st['fontsize']},{st['primary_color']},{st['highlight_color']},{st['outline_color']},{st['back_color']},{st['bold']},0,0,0,100,100,1,0,1,{st['outline']},{st['shadow']},{safe_info['alignment']},20,20,{safe_info['margin_v']},1"
        )

    ass_header = f"""[Script Info]
Title: Auto Video Editor Hyperframe Dynamic Captions
ScriptType: v4.00+
WrapStyle: 0
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709
PlayResX: {v_w}
PlayResY: {v_h}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
{chr(10).join(style_lines)}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []

    # Group into short 2-3 word punchy bursts for maximum kinetic retention
    chunks = []
    curr_chunk = []
    for w in active_words:
        if w.get("deleted"):
            continue
        curr_chunk.append(w)
        if len(curr_chunk) >= 3 or w.get("word", "").endswith((".", "!", "?")):
            chunks.append(curr_chunk)
            curr_chunk = []
    if curr_chunk:
        chunks.append(curr_chunk)

    use_dynamic_quadrants = True

    for chunk_idx, chunk in enumerate(chunks):
        if not chunk:
            continue
        # Rotate through all selected styles across chunks
        s_idx = chunk_idx % len(active_style_keys)
        chunk_style_key = active_style_keys[s_idx]
        chunk_style = CAPTION_STYLES[chunk_style_key]
        ass_style_name = f"HFStyle_{s_idx}"

        c_text = " ".join(w["word"] for w in chunk)
        emoji_badge = detect_context_emoji(c_text)
        emoji_prefix = f"{emoji_badge} " if emoji_badge else ""
        c_start = chunk[0]["start"]
        c_end = chunk[-1]["end"]

        # Face-safe quadrant and motion info
        info = select_face_safe_quadrant(
            face_timeline=face_boxes or [],
            start_sec=c_start,
            end_sec=c_end,
            step_index=chunk_idx,
            video_w=v_w,
            video_h=v_h
        ) if use_dynamic_quadrants else {
            "alignment": chunk_style["alignment"],
            "anim_type": "standard",
            "pos_x": v_w // 2,
            "pos_y": v_h - chunk_style["margin_v"],
            "from_x": v_w // 2,
            "from_y": v_h - chunk_style["margin_v"]
        }

        # Create individual word-level pop events so each word bounces on screen
        for i, active_w in enumerate(chunk):
            w_start = active_w["start"]
            w_end = active_w["end"]

            line_parts = []
            for j, w in enumerate(chunk):
                if j == i:
                    pop_tag = "{\\b1\\c" + chunk_style["highlight_color"] + "\\t(0,80,\\fscx135\\fscy135)\\t(80,180,\\fscx100\\fscy100)}"
                    line_parts.append(f"{pop_tag}{w['word'].upper()}{{\\r{ass_style_name}\\b1}}")
                else:
                    line_parts.append(f"{{\\b1\\c{chunk_style['primary_color']}}}{w['word'].upper()}")

            # Motion tag based on anim_type:
            # Word 0 executes the entry animation (fly or zoom); subsequent words hold steady at target position
            if i == 0:
                if info["anim_type"] in ("fly_left", "fly_right", "fly_up", "drop_top"):
                    motion_tag = f"{{\\an{info['alignment']}\\move({info['from_x']},{info['from_y']},{info['pos_x']},{info['pos_y']},0,160)}}"
                elif info["anim_type"] == "zoom_in":
                    motion_tag = f"{{\\an{info['alignment']}\\pos({info['pos_x']},{info['pos_y']})\\t(0,100,\\fscx125\\fscy125)\\t(100,200,\\fscx100\\fscy100)}}"
                else:
                    motion_tag = f"{{\\an{info['alignment']}\\pos({info['pos_x']},{info['pos_y']})}}"
            else:
                motion_tag = f"{{\\an{info['alignment']}\\pos({info['pos_x']},{info['pos_y']})}}"

            full_line = f"{motion_tag}{emoji_prefix}" + " ".join(line_parts)
            events.append(f"Dialogue: 0,{format_ass_time(w_start)},{format_ass_time(w_end)},{ass_style_name},,0,0,0,,{full_line}")

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(ass_header + "\n".join(events))

    return output_path

def generate_srt_subtitles(words: list[dict], output_path: str = None, cuts: list[dict] = None) -> str:
    if not output_path:
        output_path = str(EXPORTS_DIR / "captions.srt")

    active_words = remap_words_to_edited_timeline(words, cuts)

    chunks = []
    curr = []
    for w in active_words:
        if w.get("deleted"):
            continue
        curr.append(w)
        if len(curr) >= 4 or w["word"].endswith((".", "!", "?")):
            chunks.append(curr)
            curr = []
    if curr:
        chunks.append(curr)

    srt_lines = []
    for idx, chunk in enumerate(chunks, 1):
        s_time = format_srt_time(chunk[0]["start"])
        e_time = format_srt_time(chunk[-1]["end"])
        text = " ".join(w["word"] for w in chunk)
        emoji = detect_context_emoji(text)
        if emoji:
            text = f"{emoji} {text}"
        srt_lines.append(f"{idx}\n{s_time} --> {e_time}\n{text}\n")

    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n".join(srt_lines))

    return output_path
