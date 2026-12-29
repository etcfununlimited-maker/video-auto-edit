"""
YouTube Publish Pack Generator (v4.13.4)
Generates 5 distinct vlogger-centered 1280x720 YouTube thumbnails,
5 CTR-friendly YouTube titles, 1 structured YouTube description,
and ready-to-copy-and-paste hashtags for every 12-stage vlog export.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

BASE_DIR = Path(__file__).resolve().parent.parent.parent
FINAL_EXPORT_DIR = BASE_DIR / "final_export"
THUMB_DIR = FINAL_EXPORT_DIR / "THUMBNAIL_CHOICES"

_FACE_CASCADE: Optional[cv2.CascadeClassifier] = None


def _get_face_cascade() -> Optional[cv2.CascadeClassifier]:
    global _FACE_CASCADE
    if _FACE_CASCADE is None:
        xml_p = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
        if xml_p.exists():
            _FACE_CASCADE = cv2.CascadeClassifier(str(xml_p))
    return _FACE_CASCADE


def _detect_face_center(img_bgr: np.ndarray) -> Optional[tuple[float, float, float]]:
    """Return normalized (cx, cy, box_w_ratio) of the largest detected face, or None."""
    cascade = _get_face_cascade()
    if cascade is None or img_bgr is None or img_bgr.size == 0:
        return None
    h, w = img_bgr.shape[:2]
    scale = min(1.0, 640.0 / max(w, h))
    small = cv2.resize(img_bgr, (max(1, int(w * scale)), max(1, int(h * scale))))
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    faces = cascade.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=5, minSize=(28, 28))
    if len(faces) == 0:
        return None
    fx, fy, fw, fh = max(faces, key=lambda f: f[2] * f[3])
    sh, sw = small.shape[:2]
    return ((fx + fw / 2.0) / sw, (fy + fh / 2.0) / sh, fw / sw)


def _crop_cover_centered(pil_img: Image.Image, target_w: int, target_h: int, face_norm: Optional[tuple[float, float, float]] = None) -> Image.Image:
    """Resize & crop PIL image to (target_w, target_h) keeping detected face centered & never cut off."""
    iw, ih = pil_img.size
    if iw <= 0 or ih <= 0:
        return Image.new("RGB", (target_w, target_h), (20, 24, 34))
    scale = max(target_w / iw, target_h / ih)
    nw, nh = max(target_w, int(round(iw * scale))), max(target_h, int(round(ih * scale)))
    resized = pil_img.resize((nw, nh), Image.Resampling.LANCZOS)

    cx_norm, cy_norm = (face_norm[0], face_norm[1]) if face_norm else (0.5, 0.42)
    cx_px = int(cx_norm * nw)
    cy_px = int(cy_norm * nh)
    x0 = max(0, min(nw - target_w, cx_px - target_w // 2))
    y0 = max(0, min(nh - target_h, cy_px - int(target_h * 0.42)))
    return resized.crop((x0, y0, x0 + target_w, y0 + target_h))


def _load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        r"C:\Windows\Fonts\impact.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\seguibl.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf",
    ]
    for p in candidates:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _draw_text_with_outline(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    font: ImageFont.ImageFont,
    fill: tuple[int, int, int] = (255, 255, 255),
    outline: tuple[int, int, int] = (10, 12, 18),
    stroke_width: int = 5,
) -> None:
    draw.text(xy, text, font=font, fill=fill, stroke_width=stroke_width, stroke_fill=outline)


def _sample_vlog_frames(video_paths: list[str], photo_paths: list[str], max_frames: int = 8) -> list[dict]:
    """Sample sharp, diverse frames (preferring vlogger face frames + scenic frames) from current vlog."""
    frames: list[dict] = []
    # 1. Sample from video files evenly
    vids = [p for p in video_paths if p and Path(p).exists()]
    if vids:
        step = max(1, len(vids) // max_frames)
        picked_vids = vids[::step][:max_frames]
        for vp in picked_vids:
            cap = cv2.VideoCapture(str(vp))
            if not cap.isOpened():
                continue
            fc = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            if fc > 0:
                cap.set(cv2.CAP_PROP_POS_FRAMES, int(fc * 0.45))
            ok, bgr = cap.read()
            cap.release()
            if ok and bgr is not None:
                face = _detect_face_center(bgr)
                rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                frames.append({
                    "img": Image.fromarray(rgb),
                    "face": face,
                    "has_face": face is not None,
                    "source": Path(vp).name,
                })

    # 2. Fallback / supplement with photos
    for pp in photo_paths[:max(0, max_frames - len(frames) + 2)]:
        if pp and Path(pp).exists():
            try:
                pil = Image.open(pp).convert("RGB")
                bgr = cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)
                face = _detect_face_center(bgr)
                frames.append({"img": pil, "face": face, "has_face": face is not None, "source": Path(pp).name})
            except Exception:
                pass

    if not frames:
        placeholder = Image.new("RGB", (1280, 720), (24, 32, 48))
        frames.append({"img": placeholder, "face": None, "has_face": False, "source": "placeholder"})
    return frames


def _extract_locations_and_keywords(
    title_text: str,
    lower_thirds: list[dict] | None,
    transcript_text: str,
) -> tuple[list[str], list[str]]:
    locations: list[str] = []
    seen_loc = set()
    for lt in (lower_thirds or []):
        loc = str(lt.get("location") or lt.get("text") or "").strip()
        if loc and loc.lower() not in seen_loc and len(loc) <= 45:
            seen_loc.add(loc.lower())
            locations.append(loc)

    # Also check title_text for route/places like "GORAKPUR TO SILIGURI"
    for m in re.findall(r"\b([A-Z][A-Za-z]{2,}(?:\s+[A-Z][A-Za-z]{2,})?)\b", title_text or ""):
        if m.upper() not in {"EP", "TO", "THE", "AND", "VLOG", "ROADTRIP", "DRIVE"} and m.lower() not in seen_loc:
            seen_loc.add(m.lower())
            locations.append(m.title())

    keywords = []
    low = (transcript_text or "").lower() + " " + (title_text or "").lower()
    for kw in [
        "ramen", "korean", "k-town", "ktown", "vega mall", "mall", "noodles", "cooking",
        "food", "shopping", "cafe", "tea garden", "safari", "roadtrip", "highway",
        "border", "mountain", "dhaba", "hotel", "drive", "family",
    ]:
        if kw in low:
            keywords.append(kw.title())
    return locations[:6], keywords[:6]


def _build_titles_desc_hashtags(
    title_text: str,
    duration_sec: float,
    locations: list[str],
    keywords: list[str],
    lower_thirds: list[dict] | None,
    transcript_text: str,
) -> tuple[list[str], str, str]:
    clean_base = re.sub(r"^EP\s*\d+\s*[:\-]?\s*", "", (title_text or "").strip(), flags=re.I).strip()
    if not clean_base:
        clean_base = " & ".join(locations[:2]) if len(locations) >= 2 else (locations[0] if locations else "Full On Throttle Vlog")
    clean_base_tc = clean_base.title()
    loc_tag = locations[0] if locations else "Full On Throttle"
    mins = max(1, int(round(duration_sec / 60.0)))
    is_roadtrip = any(k.lower() in {"roadtrip", "highway", "drive"} for k in keywords)

    if is_roadtrip:
        titles = [
            f"{clean_base_tc} | The Real Highway Story Nobody Tells You!",
            f"We Drove {clean_base_tc} — Everything Changed At {loc_tag}!",
            f"{clean_base_tc} ({mins} Min Full Vlog) | Scenic Roads, Pitstops & Real Moments",
            f"DON'T Miss This On {clean_base_tc}! | Full On Throttle",
            f"{clean_base_tc} — Worth The Drive? Honest Experience & Route Guide",
        ]
    else:
        titles = [
            f"{clean_base_tc} | Our Honest Experience & Full Vlog!",
            f"Exploring {loc_tag} & {clean_base_tc} — Was It Worth The Hype?",
            f"{clean_base_tc} ({mins} Min Vlog) | Family Fun, Food & Real Moments",
            f"DON'T Miss This At {loc_tag}! | {clean_base_tc}",
            f"Inside {clean_base_tc} | Full On Throttle Vlog",
        ]

    # Build chapters from lower thirds
    chapter_lines = ["00:00 Intro"]
    for lt in (lower_thirds or [])[:8]:
        t_sec = float(lt.get("start_sec", lt.get("time_sec", 0.0)) or 0.0)
        if t_sec > 5.0:
            mm, ss = int(t_sec // 60), int(t_sec % 60)
            lbl = str(lt.get("location") or lt.get("text") or "Highlight").strip()
            chapter_lines.append(f"{mm:02d}:{ss:02d} {lbl}")

    loc_summary = ", ".join(locations[:5]) if locations else clean_base_tc
    chapters_block = "\n".join(chapter_lines)
    vibe_phrase = "unforgettable highway miles and pitstops" if is_roadtrip else "unfiltered moments, exploring, food, and fun"
    description = (
        f"Join us for {clean_base_tc}! From {vibe_phrase} around {loc_summary}, "
        f"here is the complete unscripted vlog with Full On Throttle.\n\n"
        f"Chapters:\n{chapters_block}\n\n"
        f"Subscribe & Follow Full On Throttle:\n"
        f"- YouTube: https://www.youtube.com/@fullonthrottle\n"
        f"- Instagram: https://www.instagram.com/full_on_throttle/\n\n"
        f"If you enjoyed this {mins}-minute vlog, hit LIKE, SHARE with your friends & family, and SUBSCRIBE for the next episode!"
    )

    # Ready-to-copy-and-paste hashtags
    base_tags = ["FullOnThrottle", "IndianVlogger", "DailyVlog", "FamilyVlog"]
    if is_roadtrip:
        base_tags.extend(["RoadTripIndia", "HighwayVlog", "TravelIndia"])
    else:
        base_tags.extend(["SiliguriVlog", "FoodVlog", "KoreanRamen", "WeekendVlog"])
    raw_tags = list(base_tags)
    for loc in locations[:5]:
        tag = re.sub(r"[^A-Za-z0-9]", "", loc.title())
        if tag and tag not in raw_tags:
            raw_tags.append(tag)
    for kw in keywords[:4]:
        tag = re.sub(r"[^A-Za-z0-9]", "", kw.title())
        if tag and tag not in raw_tags:
            raw_tags.append(tag)
    hashtags = " ".join(f"#{t}" for t in raw_tags[:14])
    # YouTube Studio Tags box requires comma-separated plain phrases (no #, <=30 chars each, <=500 total)
    studio_tags_list = []
    total_len = 0
    for t in raw_tags:
        spaced = re.sub(r"([a-z])([A-Z])", r"\1 \2", t).strip()[:30]
        if spaced and (total_len + len(spaced) + 2) <= 490:
            studio_tags_list.append(spaced)
            total_len += len(spaced) + 2
    youtube_tags = ", ".join(studio_tags_list)
    return titles, description, hashtags, youtube_tags


def _render_5_thumbnails(
    frames: list[dict],
    hook_top: str,
    hook_sub: str,
    location_badge: str,
) -> list[dict]:
    THUMB_DIR.mkdir(parents=True, exist_ok=True)
    W, H = 1280, 720

    # Pick distinct frames from different source files so split/collage panels never duplicate the same shot
    used_sources = set()
    distinct_frames = []
    for f in frames:
        if f["source"] not in used_sources:
            used_sources.add(f["source"])
            distinct_frames.append(f)
    if not distinct_frames:
        distinct_frames = frames

    face_frames = [f for f in distinct_frames if f["has_face"]]
    scenic_frames = [f for f in distinct_frames if not f["has_face"]]
    hero_f = face_frames[0] if face_frames else distinct_frames[0]
    alt_candidates = [f for f in scenic_frames if f["source"] != hero_f["source"]] or [f for f in distinct_frames if f["source"] != hero_f["source"]]
    alt_f = alt_candidates[0] if alt_candidates else hero_f
    f3_candidates = [f for f in distinct_frames if f["source"] not in {hero_f["source"], alt_f["source"]}]
    f3 = f3_candidates[0] if f3_candidates else alt_f

    # Auto-fit hook_top font so the full headline never clips
    hook_top_fit = hook_top[:34].strip()
    big_sz = 84
    font_big = _load_font(big_sz, bold=True)
    tmp_draw = ImageDraw.Draw(Image.new("RGB", (W, H)))
    while big_sz > 44 and tmp_draw.textlength(hook_top_fit, font=font_big) > (W - 100):
        big_sz -= 4
        font_big = _load_font(big_sz, bold=True)
    font_med = _load_font(48, bold=True)
    font_pill = _load_font(34, bold=True)

    outputs: list[dict] = []

    # 1. V1 Diagonal Split
    left = _crop_cover_centered(hero_f["img"], W, H, hero_f["face"])
    right = _crop_cover_centered(alt_f["img"], W, H, alt_f["face"])
    mask = Image.new("L", (W, H), 0)
    mdraw = ImageDraw.Draw(mask)
    mdraw.polygon([(int(W * 0.56), 0), (W, 0), (W, H), (int(W * 0.42), H)], fill=255)
    c1 = Image.composite(right, left, mask)
    d1 = ImageDraw.Draw(c1)
    d1.line([(int(W * 0.56), 0), (int(W * 0.42), H)], fill=(255, 214, 10), width=10)
    _draw_text_with_outline(d1, (48, 520), hook_top_fit, font_big, fill=(255, 224, 30), stroke_width=7)
    _draw_text_with_outline(d1, (52, 620), hook_sub[:36], font_med, fill=(255, 255, 255), stroke_width=5)
    p1 = THUMB_DIR / "YT_THUMB_01_DIAGONAL_SPLIT.jpg"
    c1.save(p1, quality=94)
    outputs.append({"style": "Diagonal Split", "filename": p1.name, "url": f"/media_final/THUMBNAIL_CHOICES/{p1.name}", "path": str(p1)})

    # 2. V2 Hero + Face-Centered Circular Inset + CTA Badge
    c2 = _crop_cover_centered(alt_f["img"], W, H, alt_f["face"])
    inset_sz = 300
    inset_src = _crop_cover_centered(hero_f["img"], inset_sz, inset_sz, hero_f["face"])
    circ_mask = Image.new("L", (inset_sz, inset_sz), 0)
    ImageDraw.Draw(circ_mask).ellipse((0, 0, inset_sz - 1, inset_sz - 1), fill=255)
    ix, iy = W - inset_sz - 45, H - inset_sz - 45
    d2 = ImageDraw.Draw(c2)
    d2.ellipse((ix - 8, iy - 8, ix + inset_sz + 8, iy + inset_sz + 8), fill=(255, 214, 10))
    c2.paste(inset_src, (ix, iy), circ_mask)
    d2.rounded_rectangle((42, 42, 460, 106), radius=18, fill=(220, 38, 38))
    _draw_text_with_outline(d2, (64, 52), "FULL ON THROTTLE", font_pill, fill=(255, 255, 255), stroke_width=2)
    _draw_text_with_outline(d2, (46, 515), hook_top_fit, font_big, fill=(255, 255, 255), stroke_width=7)
    _draw_text_with_outline(d2, (48, 615), hook_sub[:32], font_med, fill=(255, 224, 30), stroke_width=5)
    p2 = THUMB_DIR / "YT_THUMB_02_HERO_INSET_CTA.jpg"
    c2.save(p2, quality=94)
    outputs.append({"style": "Hero + Vlogger Inset", "filename": p2.name, "url": f"/media_final/THUMBNAIL_CHOICES/{p2.name}", "path": str(p2)})

    # 3. V3 Triple Collage (3 vertical panels, face-centered)
    c3 = Image.new("RGB", (W, H), (14, 16, 22))
    pw = (W - 24) // 3
    for idx, fr in enumerate([hero_f, alt_f, f3]):
        panel = _crop_cover_centered(fr["img"], pw, H, fr["face"])
        c3.paste(panel, (idx * (pw + 12), 0))
    d3 = ImageDraw.Draw(c3)
    d3.rectangle((0, H - 175, W, H), fill=(12, 14, 20))
    _draw_text_with_outline(d3, (50, H - 155), hook_top_fit, font_big, fill=(255, 224, 30), stroke_width=6)
    _draw_text_with_outline(d3, (52, H - 68), hook_sub[:36], font_pill, fill=(255, 255, 255), stroke_width=3)
    p3 = THUMB_DIR / "YT_THUMB_03_TRIPLE_COLLAGE.jpg"
    c3.save(p3, quality=94)
    outputs.append({"style": "Triple Collage", "filename": p3.name, "url": f"/media_final/THUMBNAIL_CHOICES/{p3.name}", "path": str(p3)})

    # 4. V4 Location Hero Spotlight
    c4 = _crop_cover_centered(hero_f["img"], W, H, hero_f["face"])
    d4 = ImageDraw.Draw(c4)
    d4.rounded_rectangle((46, 44, 620, 114), radius=20, fill=(15, 23, 42))
    _draw_text_with_outline(d4, (70, 56), f"LOC: {location_badge[:22].upper()}", font_pill, fill=(56, 189, 248), stroke_width=2)
    _draw_text_with_outline(d4, (48, 520), hook_top_fit, font_big, fill=(255, 255, 255), stroke_width=7)
    _draw_text_with_outline(d4, (50, 620), hook_sub[:36], font_med, fill=(255, 214, 10), stroke_width=5)
    p4 = THUMB_DIR / "YT_THUMB_04_LOCATION_HERO.jpg"
    c4.save(p4, quality=94)
    outputs.append({"style": "Location Hero", "filename": p4.name, "url": f"/media_final/THUMBNAIL_CHOICES/{p4.name}", "path": str(p4)})

    # 5. V5 Editorial Split
    c5 = Image.new("RGB", (W, H), (15, 18, 26))
    left5 = _crop_cover_centered(hero_f["img"], 636, H, hero_f["face"])
    right5 = _crop_cover_centered(alt_f["img"], 636, H, alt_f["face"])
    c5.paste(left5, (0, 0))
    c5.paste(right5, (644, 0))
    d5 = ImageDraw.Draw(c5)
    d5.rectangle((634, 0, 646, H), fill=(255, 255, 255))
    _draw_text_with_outline(d5, (48, 46), "@FULLONTHROTTLE", font_pill, fill=(255, 224, 30), stroke_width=3)
    _draw_text_with_outline(d5, (48, 520), hook_top_fit, font_big, fill=(255, 224, 30), stroke_width=7)
    _draw_text_with_outline(d5, (50, 620), hook_sub[:36], font_med, fill=(255, 255, 255), stroke_width=5)
    p5 = THUMB_DIR / "YT_THUMB_05_EDITORIAL_SPLIT.jpg"
    c5.save(p5, quality=94)
    outputs.append({"style": "Editorial Split", "filename": p5.name, "url": f"/media_final/THUMBNAIL_CHOICES/{p5.name}", "path": str(p5)})

    return outputs


def learn_context_from_xml_and_srt(xml_path: Optional[Path] = None, srt_path: Optional[Path] = None) -> dict:
    """
    Self-learn timeline clips, duration, lower-third chapters, and spoken topics
    directly from the generated Premiere Pro XML and CAPTIONS.srt.
    """
    import xml.etree.ElementTree as ET
    from urllib.parse import unquote

    ctx: dict = {
        "video_paths": [],
        "photo_paths": [],
        "duration_sec": 0.0,
        "lower_thirds": [],
        "transcript_text": "",
        "inferred_topic": "",
    }
    if xml_path and Path(xml_path).exists():
        try:
            root = ET.parse(xml_path).getroot()
            tb = int(root.findtext("./sequence/rate/timebase") or 30)
            seq_dur = int(root.findtext("./sequence/duration") or 0)
            if seq_dur > 0 and tb > 0:
                ctx["duration_sec"] = seq_dur / tb

            seen_paths = set()
            tracks = root.findall("./sequence/media/video/track")
            # Track V1: surviving timeline clips
            if tracks:
                for ci in tracks[0].findall("clipitem"):
                    pu = ci.findtext("./file/pathurl") or ""
                    if pu.startswith("file://localhost/"):
                        local_p = unquote(pu[len("file://localhost/"):])
                        if local_p not in seen_paths and Path(local_p).exists():
                            seen_paths.add(local_p)
                            ext = Path(local_p).suffix.lower()
                            if ext in {".jpg", ".jpeg", ".png", ".webp"}:
                                ctx["photo_paths"].append(local_p)
                            else:
                                ctx["video_paths"].append(local_p)

            # Track V4+: LowerThirds with exact timeline timestamps
            for tr in tracks[1:]:
                for ci in tr.findall("clipitem"):
                    name = (ci.findtext("name") or "").strip()
                    if "lowerthird:" in name.lower():
                        loc = name.split(":", 1)[1].strip()
                        s_sec = int(ci.findtext("start") or 0) / max(1, tb)
                        if loc:
                            ctx["lower_thirds"].append({"start_sec": s_sec, "location": loc})
        except Exception as ex:
            print(f"[youtube_pack] XML self-learn notice: {ex}")

    if srt_path and Path(srt_path).exists():
        try:
            raw_srt = Path(srt_path).read_text(encoding="utf-8", errors="ignore")
            # Strip SRT index numbers and timestamps to get clean spoken text
            spoken_lines = [
                ln.strip() for ln in raw_srt.splitlines()
                if ln.strip() and not ln.strip().isdigit() and "-->" not in ln
            ]
            ctx["transcript_text"] = " ".join(spoken_lines)
        except Exception as ex:
            print(f"[youtube_pack] SRT self-learn notice: {ex}")

    # Infer topic phrases directly from spoken transcript when helpful
    low = ctx["transcript_text"].lower()
    topic_hits = []
    for phrase, label in [
        ("vega mall", "Vega Mall"),
        ("k-town", "K-Town"),
        ("k town", "K-Town"),
        ("ktown", "K-Town"),
        ("ramen", "Making Ramen"),
        ("korean", "Korean Food"),
        ("tea garden", "Tea Garden"),
        ("safari", "Safari"),
        ("siliguri", "Siliguri"),
    ]:
        if phrase in low and label not in topic_hits:
            topic_hits.append(label)
    if topic_hits:
        ctx["inferred_topic"] = ", ".join(topic_hits[:3])

    return ctx


def generate_youtube_publish_pack(
    video_paths: list[str] | None = None,
    photo_paths: list[str] | None = None,
    title_text: str = "",
    duration_sec: float = 0.0,
    lower_thirds: list[dict] | None = None,
    transcript_text: str = "",
    xml_path: Optional[Path | str] = None,
    srt_path: Optional[Path | str] = None,
) -> dict:
    """
    Self-learn from the generated Premiere Pro XML + SRT (when available) and generate
    5 distinct vlogger-centered YouTube thumbnails, 5 CTR-friendly titles,
    1 structured description, and ready-to-copy-and-paste hashtags.
    """
    FINAL_EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    learned = learn_context_from_xml_and_srt(
        xml_path=Path(xml_path) if xml_path else (FINAL_EXPORT_DIR / "PREMIERE_PRO_PROJECT.xml" if (FINAL_EXPORT_DIR / "PREMIERE_PRO_PROJECT.xml").exists() else None),
        srt_path=Path(srt_path) if srt_path else (FINAL_EXPORT_DIR / "CAPTIONS.srt" if (FINAL_EXPORT_DIR / "CAPTIONS.srt").exists() else None),
    )

    eff_videos = list(video_paths or []) or learned["video_paths"]
    eff_photos = list(photo_paths or []) or learned["photo_paths"]
    eff_duration = duration_sec if duration_sec > 0 else learned["duration_sec"]
    eff_lts = list(lower_thirds or []) or learned["lower_thirds"]
    eff_transcript = transcript_text or learned["transcript_text"]
    eff_title = learned["inferred_topic"] or title_text

    locations, keywords = _extract_locations_and_keywords(eff_title, eff_lts, eff_transcript)
    titles, description, hashtags, youtube_tags = _build_titles_desc_hashtags(
        title_text=eff_title,
        duration_sec=eff_duration,
        locations=locations,
        keywords=keywords,
        lower_thirds=eff_lts,
        transcript_text=eff_transcript,
    )

    frames = _sample_vlog_frames(eff_videos, eff_photos)
    hook_top = (eff_title or (locations[0] if locations else "FULL ON THROTTLE")).upper().strip()
    hook_sub = f"{locations[0].upper()} VLOG" if locations else "FULL ON THROTTLE"
    loc_badge = locations[0] if locations else "SILIGURI"

    thumbnails = _render_5_thumbnails(frames, hook_top=hook_top, hook_sub=hook_sub, location_badge=loc_badge)

    chapter_cards: list[dict] = []
    try:
        from backend.pipeline.chapter_cards import generate_dynamic_chapter_cards
        chapter_cards = generate_dynamic_chapter_cards(
            frames=frames,
            lower_thirds=eff_lts,
            locations=locations,
            out_dir=FINAL_EXPORT_DIR / "CHAPTER_CARDS",
        )
    except Exception as ex:
        print(f"[youtube_pack] Dynamic chapter cards skipped: {ex}")

    pack = {
        "thumbnails": thumbnails,
        "chapter_cards": chapter_cards,
        "titles": titles,
        "description": description,
        "hashtags": hashtags,
        "youtube_tags": youtube_tags,
        "pack_txt_url": "/media_final/YOUTUBE_PUBLISH_PACK.txt",
    }

    txt_lines = [
        "=== 5 CTR-FRIENDLY YOUTUBE TITLES ===",
        *[f"{i}. {t}" for i, t in enumerate(titles, 1)],
        "",
        "=== YOUTUBE DESCRIPTION ===",
        description,
        "",
        "=== DESCRIPTION HASHTAGS (#tags) ===",
        hashtags,
        "",
        "=== YOUTUBE STUDIO TAGS BOX (COMMA-SEPARATED, READY TO PASTE) ===",
        youtube_tags,
        "",
        "=== 5 GENERATED THUMBNAILS (final_export/THUMBNAIL_CHOICES/) ===",
        *[f"{i}. [{th['style']}] {th['path']}" for i, th in enumerate(thumbnails, 1)],
    ]
    (FINAL_EXPORT_DIR / "YOUTUBE_PUBLISH_PACK.txt").write_text("\n".join(txt_lines), encoding="utf-8")
    (FINAL_EXPORT_DIR / "YOUTUBE_PUBLISH_PACK.json").write_text(json.dumps(pack, indent=2), encoding="utf-8")
    return pack
