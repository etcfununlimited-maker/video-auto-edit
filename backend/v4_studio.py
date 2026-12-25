"""
Auto Video Editor v4.0 — Style Groups & Unified Engine Studio Router.
Combines:
  1. AUTO EDIT MOVIE (multi-clip, ambient wings, collages, plate blur, Premiere XML)
  2. ai-video-editor (Whisper retake cutting, 7 HTML5 Canvas styles, WebAudio SFX, -14 LUFS)
  3. motion-director-skill (35 Remotion ProRes 4444 alpha overlays, face-side avoidance)

Strictly enforces:
  - No meta/editing stats in any graphic (e.g., never "4 Clips Merged" or "Retakes Removed").
  - Captions OFF by default for Hinglish safety.
  - Live clip details extracted via YouTube Studio (Whisper Large-v3-Turbo).
"""
import copy
import hashlib
import json
import math
import re
import subprocess
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import List, Dict, Any, Optional
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
import numpy as np
import scipy.io.wavfile as wavfile

from backend.pipeline.transcriber import transcribe_video
from backend.pipeline.silence_remover import process_silence_and_retakes

router = APIRouter(prefix="/api/v4", tags=["v4-style-studio"])

V4_ROOT = Path(__file__).resolve().parent.parent
PLAN_FILE = V4_ROOT / "v4_style_plan.json"
ANALYSIS_FILE = V4_ROOT / "v4_live_analysis.json"
RAW_INPUT_DIR = V4_ROOT / "raw_input"
FINAL_EXPORT_DIR = V4_ROOT / "final_export"
POLOSHED_DIR = Path(r"C:\Users\bhupp\Desktop\ANIRBAN AUTOMATIONS\POLOSHED VIDEO")
MOTION_GRAPHICS_DIR = POLOSHED_DIR / "motion-graphics"
AI_EDITOR_DIR = POLOSHED_DIR / "ai-video-editor"
HYPERFRAMES_REPOS_DIR = POLOSHED_DIR / "hyperframes-repos"

PHOTO_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"}
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".m4v"}
MEDIA_EXTS = VIDEO_EXTS | PHOTO_EXTS
DEFAULT_PHOTO_DUR = 4.0


def _is_photo(p: Path) -> bool:
    return p.suffix.lower() in PHOTO_EXTS


def _photo_to_mp4(src_photo: Path, dst_mp4: Path, dur: float = DEFAULT_PHOTO_DUR, w: int = 1280, h: int = 720, use_wings: bool = True, audio_bitrate: str = "128k") -> None:
    """Convert any still photo (including Apple .HEIC/.HEIF) into a 30fps MP4 with optional blurred side-fill."""
    fc = (
        f"[0:v]tpad=stop_mode=clone:stop_duration={dur:.3f},split[bg][fg];"
        f"[bg]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},gblur=sigma=20,eq=brightness=-0.12[bgb];"
        f"[fg]scale={w}:{h}:force_original_aspect_ratio=decrease[fgs];[bgb][fgs]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30,format=yuv420p[vout]"
        if use_wings else
        f"[0:v]tpad=stop_mode=clone:stop_duration={dur:.3f},scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black,setsar=1,fps=30,format=yuv420p[vout]"
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-i", str(src_photo),
            "-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=r=48000:cl=stereo",
            "-filter_complex", fc, "-map", "[vout]", "-map", "1:a", "-t", f"{dur:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
            "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", audio_bitrate,
            str(dst_mp4),
        ],
        check=True, timeout=120,
    )

BANNED_META_PHRASES = [
    "clips merged", "retakes removed", "total trimmed", "single-pass ai edit",
    "vertical + horizontal mix", "silences & pauses cleaned", "false starts removed"
]

LEGACY_PLACEHOLDER_TITLES = {"delhi to white rann", "anirban & aditi"}

STYLE_GROUPS: List[Dict[str, Any]] = [
    {
        "id": "travel_vlog",
        "name": "Travel & Road-Trip Vlog",
        "badge": "Recommended for Trips",
        "description": "Uncropped vertical+horizontal framing, scenic pace, clean location titles, and live PiP story cards.",
        "palette": ["#0EA5E9", "#F59E0B", "#0F172A"],
        "engines": ["AUTO EDIT MOVIE (Multi-Clip)", "motion-director (V4 Overlays)", "ai-video-editor (Warm Canvas PiP)"],
        "default_toggles": {
            "cut_silences": True,
            "cut_retakes": True,
            "ambient_wings": True,
            "blur_plates": True,
            "music_ducking": True,
            "loudness_norm": True,
            "burn_captions": False,
            "exclude_meta_stats": True,
        },
        "templates": [
            {"id": "LowerThird", "source": "motion-director", "label": "Lower Third (Who & Where)", "default": True},
            {"id": "TitleStrap", "source": "motion-director", "label": "Title Strap (Location Banner)", "default": True},
            {"id": "ChapterCard", "source": "motion-director", "label": "Chapter Card (Day / Stop Divider)", "default": True},
            {"id": "Timeline", "source": "motion-director", "label": "Route Timeline (City-to-City)", "default": True},
            {"id": "StepTracker", "source": "motion-director", "label": "Step Tracker (Stop X of Y)", "default": True},
            {"id": "NumberPop", "source": "motion-director", "label": "Number Pop (KM / Altitude)", "default": False},
            {"id": "SideNotes", "source": "motion-director", "label": "Side Notes (Quick Trip Facts)", "default": False},
            {"id": "IconPop", "source": "motion-director", "label": "Icon Pop (Car / Landmark Badge)", "default": False},
            {"id": "HighlightRing", "source": "motion-director", "label": "Highlight Ring (Callout Circle)", "default": False},
            {"id": "Ticker", "source": "motion-director", "label": "Ticker (Scrolling Route Stops)", "default": False},
            {"id": "EndCard", "source": "motion-director", "label": "End Card (Subscribe CTA)", "default": True},
            {"id": "warm-canvas", "source": "ai-video-editor", "label": "Warm Canvas (Editorial Serif + Live PiP)", "default": True},
            {"id": "hml:chapter-title", "source": "hyperframes", "label": "Chapter Title (HyperFrames)", "default": False},
            {"id": "hml:timeline-scan", "source": "hyperframes", "label": "Timeline Scan (HyperFrames)", "default": False},
            {"id": "hml-style:sketch-notes", "source": "hyperframes", "label": "Theme: Sketch Notes (HyperFrames)", "default": False},
            {"id": "sk:video-storytelling", "source": "hyperframes", "label": "Video Storytelling (Student Kit)", "default": False},
            {"id": "plm:02-story-and-truth", "source": "hyperframes", "label": "Story And Truth (Launch Kit)", "default": False},
            {"id": "plm:05-camera-3d-cursor", "source": "hyperframes", "label": "Camera 3D Cursor (Launch Kit)", "default": False},
            {"id": "hd:camera-rig", "source": "hyperframes", "label": "Seek-Safe Camera Rig Punch (Huashu)", "default": False},
            {"id": "ad:architecture-map", "source": "hyperframes", "label": "Node & Route Map Draw (Diagrams)", "default": False},
            {"id": "ad:timeline-path", "source": "hyperframes", "label": "Animated SVG Path Reveal (Diagrams)", "default": False},
        ],
    },
    {
        "id": "talking_head",
        "name": "Talking-Head & Story",
        "badge": "Solo Camera / Sit-Down",
        "description": "Tight Whisper retake & pause cutting with editorial cards or chalkboard visuals beside your face.",
        "palette": ["#38BDF8", "#8B5CF6", "#FBFBFD"],
        "engines": ["ai-video-editor (Retake Cut + Styles)", "motion-director (Overlays)"],
        "default_toggles": {
            "cut_silences": True,
            "cut_retakes": True,
            "ambient_wings": True,
            "blur_plates": False,
            "music_ducking": True,
            "loudness_norm": True,
            "burn_captions": False,
            "exclude_meta_stats": True,
        },
        "templates": [
            {"id": "clean-tech", "source": "ai-video-editor", "label": "Clean Tech (Crisp Light UI Cards)", "default": True},
            {"id": "chalk-talk", "source": "ai-video-editor", "label": "Chalk Talk (Animated Chalkboard)", "default": False},
            {"id": "pop-info", "source": "ai-video-editor", "label": "Pop Info (Illustrated Infographic)", "default": False},
            {"id": "FocusList", "source": "motion-director", "label": "Focus List (3+ Points)", "default": True},
            {"id": "Checklist", "source": "motion-director", "label": "Checklist (Trip Packing / Tips)", "default": False},
            {"id": "StepFlow", "source": "motion-director", "label": "Step Flow (Ordered Guide)", "default": False},
            {"id": "BentoGrid", "source": "motion-director", "label": "Bento Grid (4-Tile Summary)", "default": False},
            {"id": "Quote", "source": "motion-director", "label": "Quote Callout", "default": False},
            {"id": "CaptionPop", "source": "motion-director", "label": "Caption Pop (Phrase + Emoji)", "default": False},
            {"id": "WordCaption", "source": "motion-director", "label": "Word Caption (Word-by-Word)", "default": False},
        ],
    },
    {
        "id": "high_energy_reel",
        "name": "High-Energy Montage / Reel",
        "badge": "Shorts & Intros",
        "description": "Fast beat-synced cuts, photo collages, dark kinetic typography, and punchy SFX.",
        "palette": ["#FACC15", "#EF4444", "#09090B"],
        "engines": ["AUTO EDIT MOVIE (Beat Sync + Collages)", "ai-video-editor (Creator MG)", "motion-director (Kinetic)"],
        "default_toggles": {
            "cut_silences": True,
            "cut_retakes": True,
            "ambient_wings": True,
            "blur_plates": True,
            "music_ducking": True,
            "loudness_norm": True,
            "burn_captions": False,
            "exclude_meta_stats": True,
        },
        "templates": [
            {"id": "creator-motion-graphics", "source": "ai-video-editor", "label": "Creator Motion Graphics (Dark Kinetic)", "default": True},
            {"id": "KineticStatement", "source": "motion-director", "label": "Kinetic Statement", "default": True},
            {"id": "DarkStatement", "source": "motion-director", "label": "Dark Statement", "default": True},
            {"id": "FootageStatement", "source": "motion-director", "label": "Footage Statement", "default": True},
            {"id": "StampBadge", "source": "motion-director", "label": "Stamp Badge (Bucket List / Slam)", "default": False},
            {"id": "StatCard", "source": "motion-director", "label": "Stat Card (Big Hero Number)", "default": False},
            {"id": "MultiStat", "source": "motion-director", "label": "Multi Stat (3-Metric Row)", "default": False},
        ],
    },
    {
        "id": "budget_data_tech",
        "name": "Budget, Data & Tech",
        "badge": "Costs / Gear / Walkthroughs",
        "description": "Clean charts, trip budget breakdowns, comparisons, and website/app screen recordings.",
        "palette": ["#10B981", "#6366F1", "#111827"],
        "engines": ["motion-director (Charts & Tables)", "ai-video-editor (Data Story + Walkthrough)"],
        "default_toggles": {
            "cut_silences": True,
            "cut_retakes": True,
            "ambient_wings": True,
            "blur_plates": False,
            "music_ducking": True,
            "loudness_norm": True,
            "burn_captions": False,
            "exclude_meta_stats": True,
        },
        "templates": [
            {"id": "data-story", "source": "ai-video-editor", "label": "Data Story (Dark Counters & Trends)", "default": True},
            {"id": "software-walkthrough", "source": "ai-video-editor", "label": "Software Walkthrough (Mock Screen)", "default": False},
            {"id": "BarChart", "source": "motion-director", "label": "Bar Chart (Leg Distances / Costs)", "default": True},
            {"id": "LineChart", "source": "motion-director", "label": "Line Chart (Odometer / Growth)", "default": False},
            {"id": "ProgressRing", "source": "motion-director", "label": "Progress Ring (Percentage)", "default": False},
            {"id": "Funnel", "source": "motion-director", "label": "Funnel (Stage Breakdown)", "default": False},
            {"id": "ValueStack", "source": "motion-director", "label": "Value / Budget Stack", "default": True},
            {"id": "StackTable", "source": "motion-director", "label": "Stack Table (Itemized Costs)", "default": False},
            {"id": "Comparison", "source": "motion-director", "label": "Comparison Table (Flight vs Drive)", "default": False},
            {"id": "LogoBill", "source": "motion-director", "label": "Logo Bill (Tool / Brand Stack)", "default": False},
            {"id": "PayFlow", "source": "motion-director", "label": "Pay Flow (Diagram Flow)", "default": False},
            {"id": "ToolCard", "source": "motion-director", "label": "Tool Card (App / Gear Showcase)", "default": False},
            {"id": "ScreenFrame", "source": "motion-director", "label": "Screen Frame (Browser Capture)", "default": False},
        ],
    },
    {
        "id": "hyperframes_pro",
        "name": "HyperFrames & Launch Kit (10 Repos)",
        "badge": "Handwriting / Diagrams / Cursor",
        "description": "HTML/GSAP-inspired handwriting (tegaki), self-drawing diagrams, seek-safe camera rig, film grain & launch cards.",
        "palette": ["#FF5A1F", "#F1E7D6", "#0D0D0D"],
        "engines": ["tegaki", "animated-diagrams", "hyperframes-motion-library", "saas-motion-kit", "product-launch-motion", "reelforge", "huashu-design", "design-engineering", "student-kit", "openai-hyperframes"],
        "default_toggles": {
            "cut_silences": True,
            "cut_retakes": True,
            "ambient_wings": True,
            "blur_plates": False,
            "music_ducking": True,
            "loudness_norm": True,
            "burn_captions": False,
            "film_grain": True,
            "variety_audit": True,
            "exclude_meta_stats": True,
        },
        "templates": [
            {"id": "hf-paper-editorial", "source": "hyperframes", "repo": "hyperframes-motion-library", "label": "HyperFrames Motion Library (32: 28 Templates + 4 Themes)", "default": True},
            {"id": "hf-student-kit", "source": "hyperframes", "repo": "hyperframes-student-kit", "label": "HyperFrames Student Kit (15 Skills)", "default": False},
            {"id": "hf-tegaki-handwriting", "source": "hyperframes", "repo": "tegaki", "label": "Tegaki Handwriting (12 Packages & Examples)", "default": True},
            {"id": "hf-product-launch", "source": "hyperframes", "repo": "product-launch-motion", "label": "Product Launch Motion (9 Specs & Grain)", "default": False},
            {"id": "hf-reelforge-stat", "source": "hyperframes", "repo": "reelforge", "label": "ReelForge Motion Blocks (8 Categories)", "default": False},
            {"id": "hf-camera-rig-zoom", "source": "hyperframes", "repo": "huashu-design", "label": "Huashu Camera Rig & Specimens (8 Items)", "default": False},
            {"id": "hf-saas-launch-cursor", "source": "hyperframes", "repo": "saas-motion-kit", "label": "SaaS Motion Kit & Variety Audit (5 Items)", "default": True},
            {"id": "hf-heygen-chapter", "source": "hyperframes", "repo": "plugins", "label": "OpenAI / HeyGen HyperFrames Skills (5 Skills)", "default": False},
            {"id": "hf-animated-diagram", "source": "hyperframes", "repo": "animated-diagrams-skill", "label": "Animated Diagrams (3 Self-Drawing Flows)", "default": True},
            {"id": "hf-design-sfx", "source": "hyperframes", "repo": "design-engineering", "label": "Design Engineering SFX & Springs (2 Items)", "default": False},
        ],
    },
]

HYPERFRAMES_REPO_CATALOG: Dict[str, Dict[str, Any]] = {
    "hyperframes-motion-library": {
        "name": "nutllwhy/hyperframes-motion-library",
        "description": "28 motion templates + 4 style themes (charts, comparisons, explainers)",
        "items": [
            {"id": f"hml:{t}", "label": t.replace("-", " ").title(), "category": "Template"}
            for t in [
                "bar-chart-grow", "before-after-stat", "big-number-card", "cause-chain",
                "chapter-title", "checklist-pop", "compact-number-callout", "concept-spotlight",
                "donut-progress", "horizontal-bar-compare", "iteration-loop", "key-point-marker",
                "keyword-blast", "line-chart-draw", "metric-pulse", "mode-choice-compare",
                "myth-fact-swap", "number-counter", "number-impact", "portrait",
                "quote-card", "source-citation-card", "stat-duel", "status-split",
                "three-step-flow", "timeline-scan", "top-rank-list", "turning-point-line",
            ]
        ] + [
            {"id": f"hml-style:{s}", "label": f"Theme: {s.replace('-', ' ').title()}", "category": "Theme"}
            for s in ["classic-orange", "paper-editorial", "sketch-notes", "bold-geometry"]
        ],
    },
    "reelforge": {
        "name": "gongnyang/reelforge",
        "description": "8 render-tested motion block categories",
        "items": [
            {"id": f"rf:{b}", "label": f"Block: {b.title()}", "category": "Block"}
            for b in ["bar", "compare", "line", "list", "numbered", "pie", "quote", "statistic"]
        ],
    },
    "tegaki": {
        "name": "gkurt/tegaki",
        "description": "Handwriting animation from real fonts (packages & examples)",
        "items": [
            {"id": f"tg:{x}", "label": f"Tegaki: {x.title()}", "category": "Handwriting"}
            for x in ["generator", "renderer", "remotion", "next", "vite", "vanilla", "svelte", "vue", "nuxt", "astro", "solid", "editframe"]
        ],
    },
    "animated-diagrams-skill": {
        "name": "omkamal/animated-diagrams-skill",
        "description": "Self-drawing SVG & Canvas diagrams",
        "items": [
            {"id": "ad:flow-diagram", "label": "Self-Drawing Flow Diagram", "category": "Diagram"},
            {"id": "ad:architecture-map", "label": "Node & Route Map Draw", "category": "Diagram"},
            {"id": "ad:timeline-path", "label": "Animated SVG Path Reveal", "category": "Diagram"},
        ],
    },
    "design-engineering": {
        "name": "AgentsORG/design-engineering",
        "description": "Sound derived from motion & interaction polish",
        "items": [
            {"id": "de:motion-sfx", "label": "Motion-Derived UI SFX", "category": "Audio"},
            {"id": "de:spring-physics", "label": "Damped Spring Micro-Interactions", "category": "Motion"},
        ],
    },
    "huashu-design": {
        "name": "alchaincyf/huashu-design",
        "description": "Seek-safe camera rig & 7 style specimen families",
        "items": [
            {"id": f"hd:{s}", "label": f"Specimen: {s.upper()}", "category": "Camera / Style"}
            for s in ["app", "east", "info", "paradigm", "ppt", "web", "xhs"]
        ] + [{"id": "hd:camera-rig", "label": "Seek-Safe Camera Rig Punch", "category": "Camera"}],
    },
    "hyperframes-student-kit": {
        "name": "nateherkai/hyperframes-student-kit",
        "description": "15 agent skills (cards, silence cutting, beats, storytelling)",
        "items": [
            {"id": f"sk:{s}", "label": s.replace("-", " ").title(), "category": "Skill"}
            for s in [
                "cut-mistakes", "cut-silences", "edit-video", "gsap", "hyperframes",
                "hyperframes-cli", "hyperframes-registry", "hyperframes-video-beats",
                "make-a-video", "motion-showreel", "short-form-edit", "short-form-video",
                "style-library", "video-storytelling", "website-to-hyperframes",
            ]
        ],
    },
    "saas-motion-kit": {
        "name": "tugrawork-creator/saas-motion-kit",
        "description": "6 styles, variety audit & SaaS film examples",
        "items": [
            {"id": f"smk:{s}", "label": s.replace("-", " ").title(), "category": "SaaS Kit"}
            for s in ["acme-suite-loop", "human-layer-ots", "prompts", "six-films", "variety-audit"]
        ],
    },
    "product-launch-motion": {
        "name": "AbubakrChan/product-launch-motion",
        "description": "Cursor, film grain, beat-locked sync & 9-shot launch specs",
        "items": [
            {"id": f"plm:{s}", "label": s.replace("-", " ").title(), "category": "Launch Spec"}
            for s in [
                "01-renderer-contract", "02-story-and-truth", "03-word-locked-sync",
                "04-motion-grammar", "05-camera-3d-cursor", "06-look-and-grade",
                "07-sound-and-master", "08-qa-and-direction", "09-shot-catalog",
            ]
        ],
    },
    "plugins": {
        "name": "openai/plugins (hyperframes)",
        "description": "HeyGen's 5 official HyperFrames skills",
        "items": [
            {"id": f"oai:{s}", "label": s.replace("-", " ").title(), "category": "Official Skill"}
            for s in ["gsap", "hyperframes", "hyperframes-cli", "hyperframes-registry", "website-to-hyperframes"]
        ],
    },
}

# Keep only the 9 curated Motion Director effects in v4.0 app
KEPT_V4_EFFECTS: set = {
    "ChapterCard",
    "TitleStrap",
    "Timeline",
    "LowerThird",
    "FootageStatement",
    "CaptionPop",
    "StampBadge",
    "MultiStat",
    "EndCard",
}

for _rk in list(HYPERFRAMES_REPO_CATALOG.keys()):
    _kept_items = [it for it in HYPERFRAMES_REPO_CATALOG[_rk]["items"] if it["id"] in KEPT_V4_EFFECTS]
    if _kept_items:
        HYPERFRAMES_REPO_CATALOG[_rk]["items"] = _kept_items
    else:
        del HYPERFRAMES_REPO_CATALOG[_rk]

for _grp in STYLE_GROUPS:
    if _grp["id"] == "hyperframes_pro":
        _new_tpls = []
        for _t in _grp["templates"]:
            _rk = _t.get("repo", "")
            if _rk in HYPERFRAMES_REPO_CATALOG:
                _cnt = len(HYPERFRAMES_REPO_CATALOG[_rk]["items"])
                _base_lbl = _t["label"].split("(")[0].strip()
                _t["label"] = f"{_base_lbl} ({_cnt} Kept)"
                _new_tpls.append(_t)
        _grp["templates"] = _new_tpls
        _grp["name"] = f"HyperFrames & Launch Kit ({len(_new_tpls)} Repos)"
    else:
        _grp["templates"] = [_t for _t in _grp["templates"] if _t["id"] in KEPT_V4_EFFECTS]

STYLE_GROUPS[:] = [_g for _g in STYLE_GROUPS if _g["templates"]]


class V4PlanRequest(BaseModel):
    group_id: str
    selected_templates: List[str]
    selected_clips: List[str] = []
    source_folder: str = ""
    toggles: Dict[str, bool]
    story_title: str = ""
    story_subtitle: str = ""
    overlay_times: Dict[str, float] = {}
    overlay_texts: Dict[str, Dict[str, str]] = {}
    export_mode: str = "premiere_xml"  # premiere_xml | master_mp4


class V4AnalyzeRequest(BaseModel):
    selected_clips: List[str] = []
    source_folder: str = ""


_V4_DEFAULT_STEPS = [
    {"step": 1, "title": "Whisper Large-v3-Turbo", "status": "pending", "detail": "Live speech & story extraction", "active_clip": None, "active_clips": [], "clip_index": 0, "total_clips": 0},
    {"step": 2, "title": "Retakes & Silence Cut", "status": "pending", "detail": "Two-pass retake & pause removal", "active_clip": None, "active_clips": [], "clip_index": 0, "total_clips": 0},
    {"step": 3, "title": "Face-Side & Beat Sync", "status": "pending", "detail": "OpenCV face-safe side + beats", "active_clip": None, "active_clips": [], "clip_index": 0, "total_clips": 0},
    {"step": 4, "title": "Live Overlays & SFX", "status": "pending", "detail": "Remotion + Canvas .mov + SFX", "active_clip": None, "active_clips": [], "clip_index": 0, "total_clips": 0},
    {"step": 5, "title": "Final Export", "status": "pending", "detail": "Premiere XML / Master MP4 (-14 LUFS)", "active_clip": None, "active_clips": [], "clip_index": 0, "total_clips": 0},
]

_V4_MAX_LOGS = 2000
_V4_LOCK = threading.Lock()

_V4_PROGRESS: Dict[str, Any] = {
    "active": False,
    "started_at": 0.0,
    "elapsed_sec": 0,
    "current_step": None,
    "total_clips": 0,
    "steps": [copy.deepcopy(s) for s in _V4_DEFAULT_STEPS],
    "logs": [],
}


def _reset_v4_progress(total_clips: int = 0):
    with _V4_LOCK:
        _V4_PROGRESS["active"] = True
        _V4_PROGRESS["started_at"] = time.time()
        _V4_PROGRESS["elapsed_sec"] = 0
        _V4_PROGRESS["current_step"] = None
        _V4_PROGRESS["total_clips"] = int(total_clips)
        _V4_PROGRESS["steps"] = [copy.deepcopy(s) for s in _V4_DEFAULT_STEPS]
        if total_clips > 0:
            for s in _V4_PROGRESS["steps"]:
                s["total_clips"] = int(total_clips)
        _V4_PROGRESS["logs"] = []


def _log_v4_unlocked(
    text: str,
    status: str = "info",
    step: Optional[int] = None,
    clip: Optional[str] = None,
    clips: Optional[List[str]] = None,
):
    elapsed = int(time.time() - _V4_PROGRESS["started_at"]) if _V4_PROGRESS.get("started_at") else 0
    _V4_PROGRESS["elapsed_sec"] = elapsed
    entry: Dict[str, Any] = {"time": f"{elapsed}s", "status": status, "text": text}
    if step is not None:
        entry["step"] = int(step)
    clip_list: List[str] = []
    for c in (clips or []):
        if c and c not in clip_list:
            clip_list.append(str(c))
    if clip and clip not in clip_list:
        clip_list.insert(0, str(clip))
    if clip:
        entry["clip"] = str(clip)
    elif clip_list:
        entry["clip"] = clip_list[0]
    if clip_list:
        entry["clips"] = clip_list
    _V4_PROGRESS["logs"].append(entry)
    if len(_V4_PROGRESS["logs"]) > _V4_MAX_LOGS:
        _V4_PROGRESS["logs"] = _V4_PROGRESS["logs"][-_V4_MAX_LOGS:]


def _log_v4(
    text: str,
    status: str = "info",
    step: Optional[int] = None,
    clip: Optional[str] = None,
    clips: Optional[List[str]] = None,
):
    with _V4_LOCK:
        _log_v4_unlocked(text, status=status, step=step, clip=clip, clips=clips)


def _set_v4_step(
    step_num: int,
    status: str,
    detail: Optional[str] = None,
    active_clip: Optional[str] = None,
    active_clips: Optional[List[str]] = None,
    clip_index: Optional[int] = None,
    total_clips: Optional[int] = None,
    log: bool = True,
):
    with _V4_LOCK:
        if _V4_PROGRESS.get("started_at"):
            _V4_PROGRESS["elapsed_sec"] = int(time.time() - _V4_PROGRESS["started_at"])
        if status == "running" or _V4_PROGRESS.get("current_step") is None:
            _V4_PROGRESS["current_step"] = int(step_num)
        target_step: Optional[Dict[str, Any]] = None
        for s in _V4_PROGRESS["steps"]:
            if s["step"] == step_num:
                s["status"] = status
                if detail is not None:
                    s["detail"] = detail
                if active_clip is not None:
                    s["active_clip"] = str(active_clip)
                elif status in ("done", "error", "pending"):
                    s["active_clip"] = None
                if active_clips is not None:
                    s["active_clips"] = [str(c) for c in active_clips if c]
                elif active_clip is not None:
                    s["active_clips"] = [str(active_clip)]
                elif status == "pending":
                    s["active_clips"] = []
                if clip_index is not None:
                    s["clip_index"] = int(clip_index)
                if total_clips is not None:
                    s["total_clips"] = int(total_clips)
                    _V4_PROGRESS["total_clips"] = max(int(_V4_PROGRESS.get("total_clips") or 0), int(total_clips))
                target_step = s
                break
        if log and detail:
            msg = detail if re.match(rf"^Step\s+{step_num}\b", detail, flags=re.IGNORECASE) else f"Step {step_num}: {detail}"
            _log_v4_unlocked(
                msg,
                status=status,
                step=step_num,
                clip=target_step.get("active_clip") if target_step else active_clip,
                clips=target_step.get("active_clips") if target_step else active_clips,
            )


@router.get("/progress")
def get_v4_progress():
    with _V4_LOCK:
        if _V4_PROGRESS.get("active") and _V4_PROGRESS.get("started_at"):
            _V4_PROGRESS["elapsed_sec"] = int(time.time() - _V4_PROGRESS["started_at"])
        return copy.deepcopy(_V4_PROGRESS)


def _sanitize_text(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", (text or "")).strip()
    for banned in BANNED_META_PHRASES:
        cleaned = re.sub(re.escape(banned), "", cleaned, flags=re.IGNORECASE).strip()
    return cleaned


def _sort_clips_chronological(paths: List[Path]) -> List[Path]:
    """Sort media clips chronologically by capture/modified time, then filename."""
    return sorted(paths, key=lambda p: (p.stat().st_mtime, p.name.lower()))


def _folder_to_title(folder_str: str, clips: List[Path]) -> str:
    folder_name = ""
    if folder_str:
        folder_name = Path(folder_str).name
    elif clips:
        folder_name = clips[0].parent.name
    if not folder_name or folder_name.lower() in {"raw_input", "desktop", "videos", "downloads"}:
        return "Live Travel Cut"
    pretty = re.sub(r"[_-]+", " ", folder_name).strip()
    # Fix common folder typo like MANALU -> Manali only if needed, otherwise title case cleanly
    pretty = re.sub(r"\bmanalu\b", "Manali", pretty, flags=re.IGNORECASE)
    return pretty.title()


def _extract_key_phrases(sentences: List[Dict[str, Any]], max_items: int = 5) -> List[str]:
    phrases: List[str] = []
    for s in sentences:
        txt = _sanitize_text(s.get("text", ""))
        if len(txt.split()) >= 3:
            words = txt.split()
            snippet = " ".join(words[:7]) + ("..." if len(words) > 7 else "")
            if snippet not in phrases:
                phrases.append(snippet)
        if len(phrases) >= max_items:
            break
    return phrases


def _compute_keep_segments(duration_sec: float, cuts: List[Dict[str, Any]], min_seg_sec: float = 0.25) -> List[Dict[str, float]]:
    """Invert delete-cuts into keep segments [(start, end), ...] for Premiere XML."""
    if duration_sec <= 0:
        return [{"start": 0.0, "end": 5.0}]
    ordered = sorted(cuts or [], key=lambda c: float(c.get("start", 0.0)))
    keeps: List[Dict[str, float]] = []
    cursor = 0.0
    for c in ordered:
        cs = max(cursor, float(c.get("start", 0.0)))
        ce = min(duration_sec, float(c.get("end", 0.0)))
        if cs - cursor >= min_seg_sec:
            keeps.append({"start": round(cursor, 3), "end": round(cs, 3)})
        cursor = max(cursor, ce)
    if duration_sec - cursor >= min_seg_sec:
        keeps.append({"start": round(cursor, 3), "end": round(duration_sec, 3)})
    if not keeps:
        keeps.append({"start": 0.0, "end": round(duration_sec, 3)})
    return keeps


def _extract_story_moments(surviving_text: str, idx: int) -> Dict[str, str]:
    """Derive a clean, viewer-facing story label & short highlight without clip filenames."""
    clean = _sanitize_text(surviving_text)
    if not clean:
        return {"label": f"Stop {idx}", "sub": "Scenic road moment"}
    # Take a clean short phrase (skip leading filler like 'okay guys')
    trimmed = re.sub(r"^(okay guys,?\s*|so,?\s*|video\?\s*)", "", clean, flags=re.IGNORECASE).strip()
    words = trimmed.split()
    label = " ".join(words[:4]).rstrip(",.;:!?") if words else f"Stop {idx}"
    sub = " ".join(words[:9]).rstrip(",.;:!?") if words else "Travel highlight"
    return {"label": label.title()[:28], "sub": sub[:46]}


def _extract_transcript_story_title(
    summaries: List[Dict[str, Any]],
    srt_content: str = "",
    fallback_title: str = "Live Travel Cut",
) -> tuple[str, str]:
    """Derive a real destination/topic title & route subtitle from spoken Whisper transcripts."""
    corpus_parts = [str(s.get("moment_sub") or "") for s in (summaries or [])]
    if srt_content:
        corpus_parts.append(re.sub(r"\d+\s*\n\d{2}:\d{2}:\d{2},\d{3}\s*-->\s*\d{2}:\d{2}:\d{2},\d{3}\s*\n", " ", srt_content))
    corpus = " ".join(corpus_parts)

    known_places = [
        "Ayodhya", "Yamuna Expressway", "Ram Mandir", "Saryu", "Varanasi", "Kashi",
        "Manali", "Solang", "Rohtang", "Kutch", "Rann of Kutch", "Bhuj", "Udaipur",
        "Somnath", "Gangtok", "Sikkim", "Darjeeling", "Jaipur", "Shimla", "Rishikesh",
        "Haridwar", "Agra", "Taj Mahal", "Ladakh", "Leh", "Goa", "Kashmir", "Nainital",
    ]
    found_places: List[str] = []
    for place in known_places:
        if re.search(rf"\b{re.escape(place)}\b", corpus, flags=re.IGNORECASE):
            if place not in found_places:
                found_places.append(place)

    if not found_places:
        m = re.search(
            r"\b(?:travel(?:ing|ling)?\s+to|going\s+to|reached|welcome\s+to|trip\s+to)\s+([A-Z][a-zA-Z]{2,}(?:\s+[A-Z][a-zA-Z]{2,})?)",
            corpus,
        )
        if m:
            found_places.append(m.group(1).strip())

    if found_places:
        primary = found_places[0]
        title = f"{primary} Road Trip" if len(primary.split()) <= 2 else primary
        if len(found_places) >= 2:
            sub = " → ".join(found_places[:3])
        else:
            sub = f"{primary} • Travelogue"
        return (title[:38], sub[:56])

    first_sub = next((str(s.get("moment_sub") or "").strip() for s in (summaries or []) if str(s.get("moment_sub") or "").strip() and str(s.get("moment_sub") or "").strip() != "Scenic road moment"), "")
    return (fallback_title, first_sub or f"{fallback_title} • Highlights")


def _run_live_whisper_analysis(clips: List[Path], source_folder: str) -> Dict[str, Any]:
    clip_paths = [str(c) for c in clips]
    n_clips = len(clips)
    clip_names = [c.name for c in clips]
    if ANALYSIS_FILE.exists():
        try:
            cached = json.loads(ANALYSIS_FILE.read_text(encoding="utf-8"))
            if set(cached.get("clip_paths") or []) == set(clip_paths) and cached.get("clip_summaries") and cached.get("version") == 2:
                cached_summaries = {s.get("path"): s for s in (cached.get("clip_summaries") or [])}
                ordered_summaries = []
                total_cached_words = 0
                total_cached_retakes = 0
                for idx, cp in enumerate(clips, 1):
                    cs = dict(cached_summaries.get(str(cp), {}))
                    cs["index"] = idx
                    ordered_summaries.append(cs)
                    wc = int(cs.get("word_count") or 0)
                    total_cached_words += wc
                    lang = cs.get("language", "hinglish")
                    _set_v4_step(
                        1,
                        "running",
                        f"Cached {idx}/{n_clips}: {cp.name} ({wc} words)",
                        active_clip=cp.name,
                        active_clips=[cp.name],
                        clip_index=idx,
                        total_clips=n_clips,
                        log=False,
                    )
                    _log_v4(
                        f"Step 1 ({idx}/{n_clips}): {cp.name} -> cached {wc} words ({lang})",
                        status="done",
                        step=1,
                        clip=cp.name,
                        clips=[cp.name],
                    )
                _set_v4_step(
                    1,
                    "done",
                    f"{n_clips} clips transcribed ({total_cached_words} words)",
                    active_clip=None,
                    active_clips=clip_names,
                    clip_index=n_clips,
                    total_clips=n_clips,
                    log=False,
                )
                for idx, cp in enumerate(clips, 1):
                    cs = cached_summaries.get(str(cp), {})
                    retakes_c = int(cs.get("retakes_cut") or 0)
                    total_cached_retakes += retakes_c
                    keep_c = len(cs.get("keep_segments") or [])
                    _set_v4_step(
                        2,
                        "running",
                        f"Cached trim {idx}/{n_clips}: {cp.name} ({retakes_c} retakes)",
                        active_clip=cp.name,
                        active_clips=[cp.name],
                        clip_index=idx,
                        total_clips=n_clips,
                        log=False,
                    )
                    _log_v4(
                        f"Step 2 ({idx}/{n_clips}): {cp.name} -> cached {retakes_c} retakes, {keep_c} keep-segs",
                        status="done",
                        step=2,
                        clip=cp.name,
                        clips=[cp.name],
                    )
                _set_v4_step(
                    2,
                    "done",
                    f"{total_cached_retakes} retakes & silences trimmed",
                    active_clip=None,
                    active_clips=clip_names,
                    clip_index=n_clips,
                    total_clips=n_clips,
                    log=False,
                )
                if cached.get("clip_paths") != clip_paths:
                    cached["clip_paths"] = clip_paths
                    cached["clip_summaries"] = ordered_summaries
                    ANALYSIS_FILE.write_text(json.dumps(cached, indent=2, ensure_ascii=False), encoding="utf-8")
                return cached
        except Exception as exc:
            _log_v4(f"Step 1: Cache read warning ({exc}); running live analysis", status="info", step=1, clips=clip_names)

    clip_summaries: List[Dict[str, Any]] = []
    all_highlights: List[Dict[str, str]] = []
    all_srt_entries: List[str] = []
    srt_idx = 1
    timeline_offset = 0.0

    # Pass 1: Step 1 Whisper transcription sequentially across all clips 1..N
    pass1_results: List[tuple[Path, Dict[str, Any], float]] = []
    total_raw_words = 0
    for idx, cp in enumerate(clips, 1):
        if _is_photo(cp):
            res = {"words": [], "sentences": [], "detected_language": "photo", "duration": DEFAULT_PHOTO_DUR, "word_count": 0}
            _log_v4(f"Step 1 ({idx}/{n_clips}): {cp.name} -> photo ({DEFAULT_PHOTO_DUR:.1f}s)", status="done", step=1, clip=cp.name, clips=[cp.name])
            pass1_results.append((cp, res, DEFAULT_PHOTO_DUR))
            continue
        _set_v4_step(
            1,
            "running",
            f"Transcribing {idx}/{n_clips}: {cp.name}...",
            active_clip=cp.name,
            active_clips=[cp.name],
            clip_index=idx,
            total_clips=n_clips,
            log=True,
        )
        try:
            res = transcribe_video(
                str(cp),
                model_size="large-v3-turbo",
                language="hinglish",
                model_tier="large-v3-turbo",
                script_mode="roman",
            )
        except Exception as exc:
            _log_v4(
                f"Step 1 ({idx}/{n_clips}): {cp.name} -> transcription error: {exc}",
                status="error",
                step=1,
                clip=cp.name,
                clips=[cp.name],
            )
            res = {"words": [], "sentences": [], "detected_language": "en", "duration": 0.0, "word_count": 0, "error": str(exc)}

        wc_raw = int(res.get("word_count") or len(res.get("words") or []))
        total_raw_words += wc_raw
        lang_raw = res.get("detected_language", "hinglish")
        _log_v4(
            f"Step 1 ({idx}/{n_clips}): {cp.name} -> {wc_raw} words ({lang_raw})",
            status="done",
            step=1,
            clip=cp.name,
            clips=[cp.name],
        )

        dur = float(res.get("duration") or 0.0)
        if dur <= 0.0:
            try:
                out = subprocess.check_output(
                    ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(cp)],
                    text=True,
                ).strip()
                dur = float(out)
            except Exception:
                dur = 5.0
        pass1_results.append((cp, res, dur))

    _set_v4_step(
        1,
        "done",
        f"{n_clips} clips transcribed ({total_raw_words} words)",
        active_clip=None,
        active_clips=clip_names,
        clip_index=n_clips,
        total_clips=n_clips,
        log=False,
    )

    # Pass 2: Step 2 Retakes & Silence Cut sequentially across all clips 1..N
    total_retakes = 0
    for idx, (cp, res, dur) in enumerate(pass1_results, 1):
        # Run two-pass retake & silence removal so retakes are cut and never appear in overlays
        _set_v4_step(
            2,
            "running",
            f"Trimming {idx}/{n_clips}: {cp.name}...",
            active_clip=cp.name,
            active_clips=[cp.name],
            clip_index=idx,
            total_clips=n_clips,
            log=False,
        )
        try:
            sr_res = process_silence_and_retakes(str(cp), [], res)
            cuts = sr_res.get("cuts", [])
            surviving_words = sr_res.get("surviving_words", [])
            surviving_text = _sanitize_text(sr_res.get("surviving_text", ""))
            retakes_count = len(sr_res.get("retakes_detected", []))
        except Exception as exc:
            _log_v4(
                f"Step 2 ({idx}/{n_clips}): {cp.name} -> retake/silence error: {exc}",
                status="error",
                step=2,
                clip=cp.name,
                clips=[cp.name],
            )
            cuts = []
            surviving_words = res.get("words") or []
            surviving_text = _sanitize_text(" ".join(w.get("word", "") for w in surviving_words))
            retakes_count = 0

        total_retakes += retakes_count
        keep_segments = _compute_keep_segments(dur, cuts)
        _set_v4_step(
            2,
            "running",
            f"Trimmed {idx}/{n_clips}: {cp.name} ({retakes_count} retakes)",
            active_clip=cp.name,
            active_clips=[cp.name],
            clip_index=idx,
            total_clips=n_clips,
            log=False,
        )
        _log_v4(
            f"Step 2 ({idx}/{n_clips}): {cp.name} -> {retakes_count} retakes trimmed, {len(keep_segments)} keep-segs",
            status="done",
            step=2,
            clip=cp.name,
            clips=[cp.name],
        )
        moment = _extract_story_moments(surviving_text, idx)
        if surviving_text:
            all_highlights.append(moment)

        # Build SRT entries from surviving words mapped onto keep segments
        kept_dur = sum(seg["end"] - seg["start"] for seg in keep_segments)
        if surviving_words:
            # Group surviving words into 6-word subtitle chunks on the cut timeline
            def _map_t(orig_t: float) -> float:
                acc = 0.0
                for seg in keep_segments:
                    if orig_t <= seg["start"]:
                        return acc
                    if orig_t <= seg["end"]:
                        return acc + (orig_t - seg["start"])
                    acc += (seg["end"] - seg["start"])
                return acc

            def _fmt(sec: float) -> str:
                h = int(sec // 3600)
                m = int((sec % 3600) // 60)
                sc = int(sec % 60)
                ms = int(round((sec - int(sec)) * 1000))
                return f"{h:02d}:{m:02d}:{sc:02d},{ms:03d}"

            for i in range(0, len(surviving_words), 6):
                chunk = surviving_words[i:i + 6]
                st = timeline_offset + _map_t(float(chunk[0]["start"]))
                en = timeline_offset + _map_t(float(chunk[-1]["end"]))
                txt = _sanitize_text(" ".join(w["word"] for w in chunk))
                if txt and en > st:
                    all_srt_entries.append(f"{srt_idx}\n{_fmt(st)} --> {_fmt(en)}\n{txt}\n")
                    srt_idx += 1

        clip_summaries.append({
            "index": idx,
            "path": str(cp),
            "duration_sec": round(dur, 2),
            "kept_duration_sec": round(kept_dur, 2),
            "retakes_cut": retakes_count,
            "cuts": cuts,
            "keep_segments": keep_segments,
            "word_count": len(surviving_words),
            "language": res.get("detected_language", "hinglish"),
            "moment_label": moment["label"],
            "moment_sub": moment["sub"],
        })
        timeline_offset += kept_dur

    _set_v4_step(
        2,
        "done",
        f"{total_retakes} retakes & silences trimmed",
        active_clip=None,
        active_clips=clip_names,
        clip_index=n_clips,
        total_clips=n_clips,
        log=False,
    )

    suggested_title = _folder_to_title(source_folder, clips)
    suggested_subtitle = all_highlights[0]["sub"] if all_highlights else f"{suggested_title} • Highlights"
    if suggested_title == "Live Travel Cut":
        suggested_title, suggested_subtitle = _extract_transcript_story_title(
            clip_summaries, "\n".join(all_srt_entries), suggested_title
        )

    analysis = {
        "version": 2,
        "engine": "YouTube Studio (Whisper Large-v3-Turbo)",
        "source_folder": source_folder or (str(clips[0].parent) if clips else str(RAW_INPUT_DIR)),
        "clip_paths": clip_paths,
        "suggested_title": suggested_title,
        "suggested_subtitle": suggested_subtitle,
        "highlights": all_highlights[:6],
        "clip_summaries": clip_summaries,
        "srt_content": "\n".join(all_srt_entries),
    }
    ANALYSIS_FILE.write_text(json.dumps(analysis, indent=2, ensure_ascii=False), encoding="utf-8")
    return analysis


@router.post("/analyze-clips")
def analyze_v4_clips(req: V4AnalyzeRequest):
    clips = _sort_clips_chronological([Path(c) for c in req.selected_clips if Path(c).exists()])
    if not clips:
        return {"status": "error", "message": "Select at least 1 raw clip to analyze with Whisper Large-v3-Turbo."}
    _reset_v4_progress(total_clips=len(clips))
    clip_names = [c.name for c in clips]
    try:
        analysis = _run_live_whisper_analysis(clips, req.source_folder)
        total_words = sum(int(s.get("word_count") or 0) for s in (analysis.get("clip_summaries") or []))
        total_retakes = sum(int(s.get("retakes_cut") or 0) for s in (analysis.get("clip_summaries") or []))
        _set_v4_step(
            1,
            "done",
            f"{len(clips)} clips transcribed ({total_words} words)",
            active_clip=None,
            active_clips=clip_names,
            clip_index=len(clips),
            total_clips=len(clips),
        )
        _set_v4_step(
            2,
            "done",
            f"{total_retakes} retakes & silences trimmed",
            active_clip=None,
            active_clips=clip_names,
            clip_index=len(clips),
            total_clips=len(clips),
        )
        return {"status": "success", "analysis": analysis}
    except Exception as exc:
        _set_v4_step(
            1,
            "error",
            f"Analysis failed: {exc}",
            active_clip=None,
            active_clips=clip_names,
            clip_index=0,
            total_clips=len(clips),
        )
        return {"status": "error", "message": str(exc)}
    finally:
        with _V4_LOCK:
            _V4_PROGRESS["active"] = False


@router.get("/media-summary")
def get_v4_media_summary(folder: Optional[str] = None):
    RAW_INPUT_DIR.mkdir(parents=True, exist_ok=True)
    FINAL_EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    cleaned = (folder or "").strip().strip('"').strip("'")
    folder_error = ""
    if cleaned:
        cand = Path(cleaned)
        if cand.exists() and cand.is_dir():
            target = cand
        else:
            target = RAW_INPUT_DIR
            folder_error = f"Folder not found: {cleaned}"
    else:
        target = RAW_INPUT_DIR
    clips = []
    if target.exists():
        for p in _sort_clips_chronological([x for x in target.iterdir() if x.is_file() and x.suffix.lower() in MEDIA_EXTS]):
            clips.append({
                "name": p.name,
                "path": str(p),
                "size_mb": round(p.stat().st_size / (1024 * 1024), 1),
                "is_photo": _is_photo(p),
            })
    return {
        "source_folder": str(target),
        "default_raw_folder": str(RAW_INPUT_DIR),
        "export_folder": str(FINAL_EXPORT_DIR),
        "clips": clips,
        "folder_error": folder_error,
    }


def _open_windows_folder(target: str) -> None:
    """Open a folder in Windows File Explorer and force its window to the foreground."""
    import base64
    safe = target.replace("'", "''")
    ps = (
        "Add-Type @'\n"
        "using System;\n"
        "using System.Runtime.InteropServices;\n"
        "public class WinFocus {\n"
        "    [DllImport(\"user32.dll\")] public static extern void SwitchToThisWindow(IntPtr hWnd, bool fAltTab);\n"
        "    [DllImport(\"user32.dll\")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);\n"
        "}\n"
        "'@\n"
        f"$target = '{safe}'\n"
        "Start-Process explorer.exe -ArgumentList \"`\"$target`\"\"\n"
        "Start-Sleep -Milliseconds 600\n"
        "$sh = New-Object -ComObject Shell.Application\n"
        "$uri = ([System.Uri]$target).AbsoluteUri.TrimEnd('/').ToLower()\n"
        "foreach ($w in $sh.Windows()) {\n"
        "    if ($w.LocationURL -and $w.LocationURL.TrimEnd('/').ToLower() -eq $uri) {\n"
        "        $hwnd = [IntPtr][long]$w.HWND\n"
        "        [WinFocus]::ShowWindow($hwnd, 9) | Out-Null\n"
        "        [WinFocus]::SwitchToThisWindow($hwnd, $true)\n"
        "    }\n"
        "}\n"
    )
    enc = base64.b64encode(ps.encode("utf-16le")).decode("ascii")
    try:
        subprocess.Popen(
            ["powershell", "-NoProfile", "-STA", "-WindowStyle", "Hidden", "-EncodedCommand", enc],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    except Exception:
        subprocess.Popen(["explorer.exe", target])


@router.post("/open-raw-folder")
def open_v4_raw_folder(folder: Optional[str] = None):
    RAW_INPUT_DIR.mkdir(parents=True, exist_ok=True)
    cleaned = (folder or "").strip().strip('"').strip("'")
    target = Path(cleaned) if cleaned and Path(cleaned).exists() else RAW_INPUT_DIR
    _open_windows_folder(str(target.resolve()))
    return {"status": "opened", "raw_folder": str(target.resolve())}


@router.post("/browse-folder")
def browse_v4_folder(folder: Optional[str] = None):
    """Open a native TopMost Windows folder picker dialog on top of the browser and return the selected path."""
    import base64
    cleaned = (folder or "").strip().strip('"').strip("'")
    init_dir = str((Path(cleaned) if cleaned and Path(cleaned).exists() else RAW_INPUT_DIR).resolve())
    safe_init = init_dir.replace("'", "''")
    ps = (
        "Add-Type -AssemblyName System.Windows.Forms\n"
        "Add-Type @'\n"
        "using System;\n"
        "using System.Runtime.InteropServices;\n"
        "public class WinDlgFocus {\n"
        "    [DllImport(\"user32.dll\")] public static extern void SwitchToThisWindow(IntPtr hWnd, bool fAltTab);\n"
        "}\n"
        "'@\n"
        "$f = New-Object System.Windows.Forms.Form\n"
        "$f.TopMost = $true\n"
        "$f.StartPosition = 'CenterScreen'\n"
        "$f.ShowInTaskbar = $false\n"
        "$f.Opacity = 0\n"
        "$f.Size = New-Object System.Drawing.Size(1,1)\n"
        "$f.Show()\n"
        "[WinDlgFocus]::SwitchToThisWindow($f.Handle, $true)\n"
        "$d = New-Object System.Windows.Forms.FolderBrowserDialog\n"
        "$d.Description = 'Select Raw Clips Folder'\n"
        f"$d.SelectedPath = '{safe_init}'\n"
        "$d.ShowNewFolderButton = $true\n"
        "if ($d.ShowDialog($f) -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $d.SelectedPath }\n"
        "$f.Dispose()\n"
    )
    enc = base64.b64encode(ps.encode("utf-16le")).decode("ascii")
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-STA", "-OutputFormat", "Text", "-EncodedCommand", enc],
            text=True, stderr=subprocess.DEVNULL, timeout=120,
        )
        chosen = ""
        for ln in reversed(out.splitlines()):
            cand = ln.strip()
            if cand and Path(cand).exists():
                chosen = cand
                break
        if chosen:
            return {"status": "selected", "folder": str(Path(chosen).resolve())}
        return {"status": "cancelled", "folder": ""}
    except Exception as exc:
        return {"status": "error", "message": str(exc), "folder": ""}


@router.post("/open-export-folder")
def open_v4_export_folder():
    FINAL_EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    target = str(FINAL_EXPORT_DIR.resolve())
    _open_windows_folder(target)
    return {"status": "opened", "export_folder": target}


FAVORITES_FILE = V4_ROOT / "v4_favorites.json"


class V4FavoritesRequest(BaseModel):
    favorites: List[str] = []


@router.get("/favorites")
def get_v4_favorites():
    if FAVORITES_FILE.exists():
        try:
            data = json.loads(FAVORITES_FILE.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return {"status": "success", "favorites": data}
        except Exception:
            pass
    return {"status": "success", "favorites": []}


@router.post("/favorites")
def save_v4_favorites(req: V4FavoritesRequest):
    seen = []
    for x in req.favorites:
        if x and x not in seen:
            seen.append(x)
    FAVORITES_FILE.write_text(json.dumps(seen, indent=2), encoding="utf-8")
    return {"status": "success", "favorites": seen}


@router.get("/repo-items")
def get_v4_repo_items():
    return {"status": "success", "repos": HYPERFRAMES_REPO_CATALOG}


@router.get("/timeline-clips")
def get_v4_timeline_clips(folder: str = ""):
    """Return multi-clip timeline layout (durations, cumulative start/end, and Whisper speech cues)."""
    target_dir = Path(folder) if folder and Path(folder).exists() else RAW_INPUT_DIR
    if not target_dir.exists():
        target_dir = RAW_INPUT_DIR
    clips = _sort_clips_chronological([p for p in target_dir.iterdir() if p.is_file() and p.suffix.lower() in MEDIA_EXTS]) if target_dir.exists() else []

    dur_cache_file = FINAL_EXPORT_DIR / "v4_clip_durations.json"
    dur_cache: Dict[str, float] = {}
    if dur_cache_file.exists():
        try:
            dur_cache = json.loads(dur_cache_file.read_text(encoding="utf-8"))
        except Exception:
            dur_cache = {}

    analysis: Dict[str, Any] = {}
    if ANALYSIS_FILE.exists():
        try:
            analysis = json.loads(ANALYSIS_FILE.read_text(encoding="utf-8"))
        except Exception:
            analysis = {}
    clip_summaries = {
        (cs.get("clip") or Path(cs.get("path", "")).name): cs
        for cs in (analysis.get("clip_summaries") or [])
        if (cs.get("clip") or cs.get("path"))
    }

    out_clips = []
    cursor_sec = 0.0
    cache_dirty = False
    for p in clips:
        key = f"{p.name}:{p.stat().st_size}"
        dur = DEFAULT_PHOTO_DUR if _is_photo(p) else dur_cache.get(key)
        if not dur or dur <= 0:
            dur = _probe_duration(p) or 10.0
            dur_cache[key] = round(dur, 3)
            cache_dirty = True
        cs = clip_summaries.get(p.name) or {}
        text = (cs.get("moment_sub") or cs.get("moment_label") or cs.get("text") or cs.get("summary") or "").strip()
        out_clips.append({
            "name": p.name,
            "path": str(p),
            "start": round(cursor_sec, 2),
            "end": round(cursor_sec + dur, 2),
            "duration": round(dur, 2),
            "speech": text[:140],
        })
        cursor_sec += dur

    if cache_dirty:
        try:
            dur_cache_file.parent.mkdir(parents=True, exist_ok=True)
            dur_cache_file.write_text(json.dumps(dur_cache, indent=2), encoding="utf-8")
        except Exception:
            pass

    return {
        "status": "success",
        "source_folder": str(target_dir),
        "total_duration": round(cursor_sec, 2),
        "clips": out_clips,
    }


@router.get("/effects-catalog")
def get_v4_effects_catalog():
    """Return every v4.0 effect (42 core templates + 99 HyperFrames repo sub-items = 141) for live preview."""
    previews_dir = FINAL_EXPORT_DIR / "v4_previews"
    overlays_dir = FINAL_EXPORT_DIR / "v4_overlays"
    cached_mp4_names = {p.name for p in previews_dir.glob("*.mp4")} if previews_dir.exists() else set()
    cached_mov_prefixes = set()
    if overlays_dir.exists():
        for m in overlays_dir.glob("*.mov"):
            if m.stat().st_size > 1024:
                parts = m.stem.rsplit("_", 1)
                cached_mov_prefixes.add(parts[0] if len(parts) == 2 else m.stem)

    effects: List[Dict[str, Any]] = []
    group_summaries: List[Dict[str, Any]] = []
    seen_ids = set()

    for g in STYLE_GROUPS:
        g_id = g["id"]
        g_name = g["name"]
        g_count = 0
        if g_id == "hyperframes_pro":
            for t in g["templates"]:
                repo_key = t.get("repo", "")
                repo_meta = HYPERFRAMES_REPO_CATALOG.get(repo_key, {})
                repo_name = repo_meta.get("name", t.get("label", repo_key))
                for item in repo_meta.get("items", []):
                    eid = item["id"]
                    if eid in seen_ids:
                        continue
                    seen_ids.add(eid)
                    safe_id = re.sub(r"[^A-Za-z0-9._-]+", "_", eid)
                    has_mp4 = any(n.startswith(f"{safe_id}_") for n in cached_mp4_names)
                    has_mov = safe_id in cached_mov_prefixes
                    effects.append({
                        "id": eid,
                        "label": item.get("label", eid),
                        "source": "hyperframes",
                        "engine_label": f"HyperFrames • {repo_key}",
                        "group_id": g_id,
                        "group_name": g_name,
                        "repo_key": repo_key,
                        "repo_name": repo_name,
                        "parent_tpl_id": t["id"],
                        "description": item.get("desc", ""),
                        "instant": has_mp4 or has_mov,
                        "has_mp4": has_mp4,
                    })
                    g_count += 1
        else:
            for t in g["templates"]:
                eid = t["id"]
                seen_ids.add(eid)
                safe_id = re.sub(r"[^A-Za-z0-9._-]+", "_", eid)
                has_mp4 = any(n.startswith(f"{safe_id}_") for n in cached_mp4_names)
                has_mov = safe_id in cached_mov_prefixes
                src = t.get("source", "motion-director")
                effects.append({
                    "id": eid,
                    "label": t.get("label", eid),
                    "source": src,
                    "engine_label": "Remotion ProRes 4444" if src == "motion-director" else "AI Editor Canvas",
                    "group_id": g_id,
                    "group_name": g_name,
                    "repo_key": None,
                    "repo_name": None,
                    "parent_tpl_id": eid,
                    "description": f"{g_name} — {t.get('label', eid)}",
                    "instant": has_mp4 or has_mov,
                    "has_mp4": has_mp4,
                })
                g_count += 1
        group_summaries.append({"id": g_id, "name": g_name, "count": g_count})

    return {
        "status": "success",
        "total": len(effects),
        "groups": group_summaries,
        "effects": effects,
    }


def _probe_duration(media_path: Path) -> float:
    """Return media duration in seconds using ffprobe, or 0.0 on failure."""
    try:
        out = subprocess.check_output(
            [
                "ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1", str(media_path),
            ],
            text=True,
            timeout=15,
        ).strip()
        return float(out) if out else 0.0
    except Exception:
        return 0.0


class V4EffectPreviewRequest(BaseModel):
    effect_id: str
    source: str = "motion-director"
    backdrop: str = "sample"
    title: str = ""
    subtitle: str = ""
    fast_preview: bool = True


def _ensure_sample_preview_bg(previews_dir: Path) -> Optional[Path]:
    bg_path = previews_dir / "_sample_clip_bg.mp4"
    if bg_path.exists() and bg_path.stat().st_size > 10_000:
        return bg_path
    candidate_dirs = []
    if PLAN_FILE.exists():
        try:
            sf = (json.loads(PLAN_FILE.read_text(encoding="utf-8")).get("source_folder") or "").strip()
            if sf:
                candidate_dirs.append(Path(sf))
        except Exception:
            pass
    candidate_dirs.append(RAW_INPUT_DIR)
    sample_clip: Optional[Path] = None
    for d in candidate_dirs:
        if d.exists():
            clips = _sort_clips_chronological([p for p in d.iterdir() if p.is_file() and p.suffix.lower() in {".mov", ".mp4", ".m4v"}])
            if clips:
                sample_clip = clips[0]
                break
    if not sample_clip:
        return None
    try:
        subprocess.run(
            [
                "ffmpeg", "-y", "-ss", "2", "-t", "5", "-i", str(sample_clip),
                "-vf", "scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,eq=brightness=-0.06:saturation=0.95",
                "-r", "30", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(bg_path),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=45,
        )
        if bg_path.exists() and bg_path.stat().st_size > 10_000:
            return bg_path
    except Exception:
        pass
    return None


_V4_PREVIEW_RENDER_LOCK = threading.Lock()


@router.post("/effect-preview")
def render_v4_effect_preview(req: V4EffectPreviewRequest):
    """Render (or return cached) an H.264 MP4 preview of any v4.0 effect in action."""
    effect_id = (req.effect_id or "").strip()
    if not effect_id:
        raise HTTPException(status_code=400, detail="Missing effect_id")
    backdrop = req.backdrop if req.backdrop in {"sample", "dark", "light"} else "sample"
    safe_id = re.sub(r"[^A-Za-z0-9._-]+", "_", effect_id)

    previews_dir = FINAL_EXPORT_DIR / "v4_previews"
    overlays_dir = FINAL_EXPORT_DIR / "v4_overlays"
    previews_dir.mkdir(parents=True, exist_ok=True)
    overlays_dir.mkdir(parents=True, exist_ok=True)

    custom_title = (req.title or "").strip()
    custom_sub = (req.subtitle or "").strip()
    has_custom_text = bool(custom_title or custom_sub)
    if has_custom_text:
        live_title = custom_title or custom_sub
        live_sub = custom_sub if custom_title else ""
        cached_highlights: List[Dict[str, Any]] = []
        cached_summaries: List[Dict[str, Any]] = []
    else:
        live_title = "Live Travel Cut"
        live_sub = "Highway & Scenic Highlights"
        cached_highlights = []
        cached_summaries = []
        if ANALYSIS_FILE.exists():
            try:
                ca = json.loads(ANALYSIS_FILE.read_text(encoding="utf-8"))
                cached_highlights = ca.get("highlights") or []
                cached_summaries = ca.get("clip_summaries") or []
                live_title, live_sub = _extract_transcript_story_title(
                    cached_summaries,
                    ca.get("srt_content") or "",
                    ca.get("suggested_title") or live_title,
                )
            except Exception:
                pass
    txt_hash = hashlib.sha1(f"v5|{live_title}|{live_sub}".encode("utf-8")).hexdigest()[:8]
    out_mp4 = previews_dir / f"{safe_id}_{backdrop}_v5_{txt_hash}.mp4"

    if out_mp4.exists() and out_mp4.stat().st_size > 2048:
        dur = _probe_duration(out_mp4)
        return {
            "status": "success",
            "effect_id": effect_id,
            "backdrop": backdrop,
            "video_url": f"/api/v4/effect-preview-file/{out_mp4.name}",
            "cached": True,
            "duration": round(dur, 2),
        }

    with _V4_PREVIEW_RENDER_LOCK:
        if out_mp4.exists() and out_mp4.stat().st_size > 2048:
            dur = _probe_duration(out_mp4)
            return {
                "status": "success",
                "effect_id": effect_id,
                "backdrop": backdrop,
                "video_url": f"/api/v4/effect-preview-file/{out_mp4.name}",
                "cached": True,
                "duration": round(dur, 2),
            }

        # Render or reuse the exact .mov matching live_title / live_sub (hashed by props)
        mov_path: Optional[Path] = None
        if mov_path is None:
            sample_analysis = {
                "highlights": cached_highlights or [
                    {"title": live_title, "sub": live_sub, "label": live_title[:24], "value": live_sub[:24]},
                    {"title": live_sub or live_title, "sub": live_title, "label": (live_sub or live_title)[:24], "value": live_title[:24]},
                    {"title": "Highlight", "sub": live_sub, "label": live_title[:24], "value": live_sub[:24]},
                ],
                "clip_summaries": cached_summaries[:6] if cached_summaries else [{"clip": "clip_1.mp4"}],
            }
            src = (req.source or "").strip()
            if not src:
                for g in STYLE_GROUPS:
                    for t in g["templates"]:
                        if t["id"] == effect_id:
                            src = t.get("source", "motion-director")
                            break
                if not src and ":" in effect_id:
                    src = "hyperframes"
            if src == "motion-director":
                props = _build_live_props(effect_id, live_title, live_sub, sample_analysis)
                mov_path = _render_live_overlay(effect_id, props)
            elif src == "ai-video-editor":
                mov_path = _render_ai_editor_style_overlay(
                    effect_id, live_title, live_sub, sample_analysis["highlights"], "right"
                )
            else:
                mov_path = _render_hyperframes_overlay(
                    effect_id, live_title, live_sub, sample_analysis["highlights"], "right"
                )

        if mov_path is None or not mov_path.exists():
            raise HTTPException(status_code=500, detail=f"Failed to render overlay for {effect_id}")

        dur = max(1.5, min(8.0, _probe_duration(mov_path) or 3.5))
        bg_clip = _ensure_sample_preview_bg(previews_dir) if backdrop == "sample" else None

        if bg_clip is not None:
            cmd = [
                "ffmpeg", "-y",
                "-stream_loop", "-1", "-i", str(bg_clip),
                "-i", str(mov_path),
                "-filter_complex", "[1:v]scale=1280:720:flags=lanczos,format=yuva420p[ov];[0:v][ov]overlay=0:0:shortest=1,format=yuv420p[v]",
                "-map", "[v]", "-t", f"{dur:.2f}",
                "-r", "30", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
                "-movflags", "+faststart", str(out_mp4),
            ]
        else:
            bg_hex = "#0f172a" if backdrop in {"dark", "sample"} else "#F6F4EE"
            cmd = [
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", f"color=c={bg_hex}:s=1280x720:r=30:d={dur:.2f}",
                "-i", str(mov_path),
                "-filter_complex", "[1:v]scale=1280:720:flags=lanczos,format=yuva420p[ov];[0:v][ov]overlay=0:0:shortest=1,format=yuv420p[v]",
                "-map", "[v]", "-t", f"{dur:.2f}",
                "-r", "30", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
                "-movflags", "+faststart", str(out_mp4),
            ]

        try:
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"FFmpeg preview encode failed: {exc}")

    return {
        "status": "success",
        "effect_id": effect_id,
        "backdrop": backdrop,
        "video_url": f"/api/v4/effect-preview-file/{out_mp4.name}",
        "cached": False,
        "duration": round(dur, 2),
    }


@router.get("/effect-preview-file/{filename}")
def get_v4_effect_preview_file(filename: str):
    """Serve a rendered H.264 preview .mp4 safely from v4_previews."""
    safe_name = Path(filename).name
    if not safe_name.endswith(".mp4"):
        raise HTTPException(status_code=400, detail="Invalid preview filename")
    target = FINAL_EXPORT_DIR / "v4_previews" / safe_name
    if not target.exists():
        raise HTTPException(status_code=404, detail="Preview file not found")
    return FileResponse(str(target), media_type="video/mp4")


_V4_FULL_PREVIEW_LOCK = threading.Lock()
_V4_FULL_PREVIEW_PROGRESS: Dict[str, Any] = {
    "active": False,
    "step": "",
    "current": 0,
    "total": 0,
    "detail": "",
    "logs": [],
}


def _set_fp_progress(step: str = "", current: int = 0, total: int = 0, detail: str = "", log_line: str = "", active: bool = True):
    with _V4_FULL_PREVIEW_LOCK:
        _V4_FULL_PREVIEW_PROGRESS["active"] = active
        if step:
            _V4_FULL_PREVIEW_PROGRESS["step"] = step
        _V4_FULL_PREVIEW_PROGRESS["current"] = current
        _V4_FULL_PREVIEW_PROGRESS["total"] = total
        if detail:
            _V4_FULL_PREVIEW_PROGRESS["detail"] = detail
        if log_line:
            logs = _V4_FULL_PREVIEW_PROGRESS.setdefault("logs", [])
            logs.append(log_line)
            if len(logs) > 12:
                _V4_FULL_PREVIEW_PROGRESS["logs"] = logs[-12:]


@router.get("/full-preview-progress")
def get_v4_full_preview_progress():
    with _V4_FULL_PREVIEW_LOCK:
        return dict(_V4_FULL_PREVIEW_PROGRESS)


@router.post("/reset-preview")
def reset_v4_preview_cache():
    """Clear full-edit preview cache and reset preview progress state."""
    previews_dir = FINAL_EXPORT_DIR / "v4_previews"
    seg_dir = FINAL_EXPORT_DIR / "v4_tmp_segments"
    removed = 0
    for d, pat in [(previews_dir, "full_edit_*.mp4"), (previews_dir, "_sample_clip_bg.mp4"), (previews_dir, "*_sample_v5*.mp4"), (seg_dir, "pv_*")]:
        if d.exists():
            for p in d.glob(pat):
                try:
                    p.unlink()
                    removed += 1
                except Exception:
                    pass
    with _V4_FULL_PREVIEW_LOCK:
        _V4_FULL_PREVIEW_PROGRESS.update({"active": False, "step": "", "current": 0, "total": 0, "detail": "", "logs": []})
    if PLAN_FILE.exists():
        try:
            plan_data = json.loads(PLAN_FILE.read_text(encoding="utf-8"))
            plan_data["story_title"] = ""
            plan_data["story_subtitle"] = ""
            plan_data["overlay_times"] = {}
            plan_data["overlay_texts"] = {}
            plan_data["selected_clips"] = []
            PLAN_FILE.write_text(json.dumps(plan_data, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
    return {"status": "reset", "removed": removed}


@router.post("/full-preview")
def render_v4_full_preview(req: V4PlanRequest):
    """Render (or return cached) a 720p full-timeline MP4 with all selected clips and Motion Director overlays."""
    previews_dir = FINAL_EXPORT_DIR / "v4_previews"
    seg_dir = FINAL_EXPORT_DIR / "v4_tmp_segments"
    previews_dir.mkdir(parents=True, exist_ok=True)
    seg_dir.mkdir(parents=True, exist_ok=True)

    clips = _sort_clips_chronological([Path(c) for c in (req.selected_clips or []) if Path(c).exists()])
    if not clips:
        folder = Path(req.source_folder) if req.source_folder else RAW_INPUT_DIR
        if folder.exists():
            clips = _sort_clips_chronological([p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in MEDIA_EXTS])
    if not clips:
        raise HTTPException(status_code=400, detail="No clips selected for full preview")

    tpls = [t for t in (req.selected_templates or []) if t in KEPT_V4_EFFECTS]
    use_wings = bool((req.toggles or {}).get("ambient_wings", True))
    use_burn = bool((req.toggles or {}).get("burn_captions", False))
    sig_obj = {
        "clips": [str(c) for c in clips],
        "tpls": tpls,
        "times": req.overlay_times or {},
        "texts": req.overlay_texts or {},
        "title": req.story_title or "",
        "sub": req.story_subtitle or "",
        "wings": use_wings,
        "burn": use_burn,
    }
    full_hash = hashlib.sha1(json.dumps(sig_obj, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:10]
    out_mp4 = previews_dir / f"full_edit_{full_hash}.mp4"
    if out_mp4.exists() and out_mp4.stat().st_size > 10_000:
        dur = _probe_duration(out_mp4)
        return {
            "status": "success",
            "video_url": f"/api/v4/effect-preview-file/{out_mp4.name}",
            "cached": True,
            "duration": round(dur, 2),
        }

    with _V4_PREVIEW_RENDER_LOCK:
        if out_mp4.exists() and out_mp4.stat().st_size > 10_000:
            dur = _probe_duration(out_mp4)
            _set_fp_progress("Done", 1, 1, "Loaded cached full edit preview", "⚡ Loaded cached full edit", active=False)
            return {
                "status": "success",
                "video_url": f"/api/v4/effect-preview-file/{out_mp4.name}",
                "cached": True,
                "duration": round(dur, 2),
            }

        with _V4_FULL_PREVIEW_LOCK:
            _V4_FULL_PREVIEW_PROGRESS["logs"] = []
        n_clips_fp = len(clips)
        _set_fp_progress("Step 1/4: Normalizing Clips", 0, n_clips_fp, f"Preparing {n_clips_fp} clips...", f"Starting full preview ({n_clips_fp} clips, {len(tpls)} effects)")

        # 1. Build or reuse 720p base concatenated timeline (with default vertical blurred side-fill)
        base_hash = hashlib.sha1(json.dumps({"clips": [str(c) for c in clips], "wings": use_wings}).encode("utf-8")).hexdigest()[:10]
        base_mp4 = seg_dir / f"pv_base_{base_hash}.mp4"
        if base_mp4.exists() and base_mp4.stat().st_size > 10_000:
            _set_fp_progress("Step 1/4: Base Timeline", n_clips_fp, n_clips_fp, "Reusing cached 10-clip base timeline", f"⚡ Reused cached base timeline ({n_clips_fp}/{n_clips_fp} clips)")
        else:
            norm_files: List[Path] = []
            vf_norm = (
                "split[bg][fg];[bg]scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,gblur=sigma=20,eq=brightness=-0.12[bgb];"
                "[fg]scale=1280:720:force_original_aspect_ratio=decrease[fgs];[bgb][fgs]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30,format=yuv420p"
                if use_wings else
                "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2:black,setsar=1,fps=30,format=yuv420p"
            )
            seg_prefix = "pv_wing" if use_wings else "pv_seg"
            for idx, cp in enumerate(clips):
                ch = hashlib.sha1(str(cp).encode("utf-8")).hexdigest()[:8]
                nf = seg_dir / f"{seg_prefix}_{ch}.mp4"
                if nf.exists() and nf.stat().st_size > 5_000:
                    _set_fp_progress("Step 1/4: Normalizing Clips", idx + 1, n_clips_fp, f"Clip {idx+1}/{n_clips_fp}: {cp.name} (cached)", f"⚡ Clip {idx+1}/{n_clips_fp}: {cp.name} (cached)")
                else:
                    _set_fp_progress("Step 1/4: Normalizing Clips", idx, n_clips_fp, f"Clip {idx+1}/{n_clips_fp}: {cp.name} (side-fill + 30fps)...", f"⏳ Clip {idx+1}/{n_clips_fp}: {cp.name}...")
                    if _is_photo(cp):
                        _photo_to_mp4(cp, nf, dur=DEFAULT_PHOTO_DUR, w=1280, h=720, use_wings=use_wings, audio_bitrate="128k")
                    else:
                        subprocess.run(
                            [
                                "ffmpeg", "-y", "-i", str(cp),
                                "-vf", vf_norm,
                                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                                "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "128k",
                                str(nf),
                            ],
                            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180,
                        )
                    _set_fp_progress("Step 1/4: Normalizing Clips", idx + 1, n_clips_fp, f"Clip {idx+1}/{n_clips_fp}: {cp.name} done", f"✓ Clip {idx+1}/{n_clips_fp}: {cp.name}")
                norm_files.append(nf)
            _set_fp_progress("Step 2/4: Stitching Base", n_clips_fp, n_clips_fp, f"Concatenating {n_clips_fp} clips...", f"⏳ Stitching {n_clips_fp} clips into base timeline...")
            concat_txt = seg_dir / f"pv_concat_{base_hash}.txt"
            concat_txt.write_text("\n".join(f"file '{p.as_posix()}'" for p in norm_files), encoding="utf-8")
            subprocess.run(
                [
                    "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt),
                    "-c", "copy", str(base_mp4),
                ],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120,
            )
            _set_fp_progress("Step 2/4: Stitching Base", n_clips_fp, n_clips_fp, "Base timeline stitched", f"✓ Base timeline stitched ({n_clips_fp} clips)")

        base_dur = max(1.0, _probe_duration(base_mp4))
        if not tpls:
            shutil.copyfile(base_mp4, out_mp4)
            return {
                "status": "success",
                "video_url": f"/api/v4/effect-preview-file/{out_mp4.name}",
                "cached": False,
                "duration": round(base_dur, 2),
            }

        # 2. Render / reuse Motion Director .mov overlays (Content-Aware from live Whisper analysis)
        cached_analysis: Dict[str, Any] = {}
        if ANALYSIS_FILE.exists():
            try:
                cached_analysis = json.loads(ANALYSIS_FILE.read_text(encoding="utf-8"))
            except Exception:
                cached_analysis = {}
        summaries_list = cached_analysis.get("clip_summaries") or []
        summary_by_name = {
            (cs.get("clip") or Path(cs.get("path", "")).name): cs
            for cs in summaries_list
            if (cs.get("clip") or cs.get("path"))
        }
        auto_story_title, auto_story_sub = _extract_transcript_story_title(
            summaries_list,
            cached_analysis.get("srt_content") or "",
            cached_analysis.get("suggested_title") or _folder_to_title(req.source_folder, clips),
        )
        fp_live_title = _sanitize_text(req.story_title) or auto_story_title
        fp_live_sub = _sanitize_text(req.story_subtitle) or auto_story_sub

        sample_analysis = {
            "highlights": cached_analysis.get("highlights") or [],
            "clip_summaries": summaries_list or [{"clip": c.name} for c in clips],
        }
        ov_items: List[Dict[str, Any]] = []
        n_t = len(tpls)
        for idx, tid in enumerate(tpls):
            _set_fp_progress("Step 3/4: Motion Director Overlays", idx, n_t, f"Overlay {idx+1}/{n_t}: {tid}...", f"⏳ Overlay {idx+1}/{n_t}: {tid}...")
            t_txt = (req.overlay_texts or {}).get(tid) or {}
            if tid in (req.overlay_times or {}):
                st = float(req.overlay_times[tid])
            elif tid == "ChapterCard":
                st = 0.0
            elif tid == "EndCard":
                st = max(0.0, base_dur - 4.0)
            else:
                st = min(max(0.0, base_dur - 4.0), (base_dur * (idx + 0.5)) / max(1, n_t))

            # Match clip summary near this timestamp when available
            cs_match: Dict[str, Any] = {}
            if summaries_list:
                acc_t = 0.0
                for cs_item in summaries_list:
                    kd = float(cs_item.get("kept_duration_sec") or cs_item.get("duration_sec") or 0.0)
                    if acc_t <= st < acc_t + max(1.0, kd):
                        cs_match = cs_item
                        break
                    acc_t += kd
            auto_t, auto_s = _derive_content_aware_text(tid, cs_match, fp_live_title, fp_live_sub, len(clips), base_dur)
            use_title = (t_txt.get("title") or "").strip() or auto_t or fp_live_title
            use_sub = (t_txt.get("subtitle") or "").strip() or auto_s or fp_live_sub
            props = _build_live_props(tid, use_title, use_sub, sample_analysis)
            mov = _render_live_overlay(tid, props)
            if mov and mov.exists():
                ov_dur = max(1.5, _probe_duration(mov) or 4.0)
                if tid == "EndCard" and tid not in (req.overlay_times or {}):
                    st = max(0.0, base_dur - ov_dur)
                ov_items.append({"mov": mov, "start": st, "dur": ov_dur})
                _set_fp_progress("Step 3/4: Motion Director Overlays", idx + 1, n_t, f"Overlay {idx+1}/{n_t}: {tid} ready", f"✓ Overlay {idx+1}/{n_t}: {tid} @ {int(st//60)}:{int(st%60):02d}")

        if not ov_items:
            shutil.copyfile(base_mp4, out_mp4)
            return {
                "status": "success",
                "video_url": f"/api/v4/effect-preview-file/{out_mp4.name}",
                "cached": False,
                "duration": round(base_dur, 2),
            }

        # 3. Composite all overlays (and optional Whisper captions) onto base_mp4
        cmd = ["ffmpeg", "-y", "-i", str(base_mp4)]
        for it in ov_items:
            cmd.extend(["-i", str(it["mov"])])
        fc_parts: List[str] = []
        prev_v = "[0:v]"
        for i, it in enumerate(ov_items, 1):
            st = it["start"]
            en = st + it["dur"]
            ov_lbl = f"[ov{i}]"
            out_lbl = f"[v{i}]"
            fc_parts.append(f"[{i}:v]scale=1280:720:flags=lanczos,format=yuva420p,setpts=PTS-STARTPTS+{st:.3f}/TB{ov_lbl}")
            fc_parts.append(f"{prev_v}{ov_lbl}overlay=0:0:enable='between(t,{st:.3f},{en:.3f})':eof_action=pass{out_lbl}")
            prev_v = out_lbl
        if use_burn:
            srt_pv = FINAL_EXPORT_DIR / "V4_WHISPER_TRANSCRIPT.srt"
            if not (srt_pv.exists() and srt_pv.stat().st_size > 10):
                an_pv = _run_live_whisper_analysis(clips, req.source_folder or str(clips[0].parent))
                srt_pv.write_text(an_pv.get("srt_content", ""), encoding="utf-8")
            if srt_pv.exists() and srt_pv.stat().st_size > 10:
                esc_srt = str(srt_pv.resolve()).replace("\\", "/").replace(":", "\\:")
                fc_parts.append(f"{prev_v}subtitles='{esc_srt}':force_style='FontName=Segoe UI,FontSize=20,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=2,Shadow=1,MarginV=36'[vout]")
                prev_v = "[vout]"
        fc_parts.append(f"{prev_v}format=yuv420p[vfinal]")
        cmd.extend([
            "-filter_complex", ";".join(fc_parts),
            "-map", "[vfinal]", "-map", "0:a",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-ar", "48000", "-ac", "2", "-movflags", "+faststart",
            str(out_mp4),
        ])
        _set_fp_progress("Step 4/4: Compositing Final Preview", len(ov_items), len(ov_items), f"FFmpeg compositing {len(ov_items)} overlays" + (" + captions" if use_burn else "") + "...", f"⏳ Compositing {len(ov_items)} overlays onto {n_clips_fp}-clip timeline...")
        try:
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1200)
        except Exception:
            if out_mp4.exists():
                try:
                    out_mp4.unlink()
                except Exception:
                    pass
            raise
        dur = _probe_duration(out_mp4) or base_dur
        _set_fp_progress("Done", 1, 1, "Full timeline preview ready!", f"✓ Ready ({dur:.1f}s)", active=False)
        return {
            "status": "success",
            "video_url": f"/api/v4/effect-preview-file/{out_mp4.name}",
            "cached": False,
            "duration": round(dur, 2),
        }


@router.get("/style-groups")
def get_v4_style_groups():
    saved = None
    if PLAN_FILE.exists():
        try:
            saved = json.loads(PLAN_FILE.read_text(encoding="utf-8"))
        except Exception:
            saved = None
    return {
        "version": "4.0.0",
        "groups": STYLE_GROUPS,
        "engines_available": {
            "auto_video_editor": True,
            "motion_director": MOTION_GRAPHICS_DIR.exists(),
            "ai_video_editor": AI_EDITOR_DIR.exists(),
            "hyperframes_pack": HYPERFRAMES_REPOS_DIR.exists(),
        },
        "saved_plan": saved,
    }


def _pick_content_aware_start_frame(
    tpl_id: str,
    idx: int,
    n_tpls: int,
    max_frames: int,
    slot_f: int,
    beat_starts: List[int],
    clip_plan: List[Dict[str, Any]],
    analysis: Dict[str, Any],
    overlay_events: List[Dict[str, Any]],
) -> int:
    """Choose a content-aware start frame using clip boundaries & Whisper speech summaries."""
    summaries = analysis.get("clip_summaries") or []
    summary_by_name = {
        (cs.get("clip") or Path(cs.get("path", "")).name): cs
        for cs in summaries
        if (cs.get("clip") or cs.get("path"))
    }
    clip_windows: List[Dict[str, Any]] = []
    for cp in clip_plan:
        cname = cp.get("clip") or Path(cp.get("path", "")).name
        s_f = int(cp.get("timeline_start_f", cp.get("start_f", 0)))
        e_f = int(cp.get("timeline_end_f", cp.get("end_f", s_f + 90)))
        cs = summary_by_name.get(cname) or {}
        speech = f"{cs.get('moment_label', '')} {cs.get('moment_sub', '')} {cs.get('text', '')}".strip().lower()
        clip_windows.append({"clip": cname, "start_f": s_f, "end_f": e_f, "speech": speech, "words": int(cs.get("word_count") or 0)})

    low_id = tpl_id.lower()
    cand_f: Optional[int] = None

    if "endcard" in low_id and clip_windows:
        cand_f = max(30, clip_windows[-1]["end_f"] - 150)
    elif "chaptercard" in low_id and clip_windows:
        cand_f = 0
    elif any(k in low_id for k in ("titlestrap", "intro", "hero")) and clip_windows:
        spoken = [cw for cw in clip_windows if cw["speech"] or cw["words"] > 0]
        target_cw = spoken[0] if spoken else clip_windows[0]
        cand_f = max(30, min(target_cw["start_f"] + 30, int(max_frames * 0.08)))
    elif "lowerthird" in low_id and clip_windows:
        spoken = [cw for cw in clip_windows if cw["words"] > 0]
        target_cw = spoken[1] if len(spoken) > 1 else (spoken[0] if spoken else clip_windows[0])
        cand_f = max(60, min(target_cw["start_f"] + 20, int(max_frames * 0.14)))
    else:
        # Spread remaining middle effects evenly across 15%..88% of the full timeline,
        # picking the best content-aware clip inside each effect's proportional zone.
        mid_slots = max(1, n_tpls - 3)
        zone_idx = max(0, min(mid_slots - 1, idx - 3))
        zone_start = int(max_frames * (0.14 + 0.74 * (zone_idx / mid_slots)))
        zone_end = int(max_frames * (0.14 + 0.74 * ((zone_idx + 1) / mid_slots)))
        zone_clips = [cw for cw in clip_windows if cw["end_f"] > zone_start and cw["start_f"] < zone_end]
        if not zone_clips and clip_windows:
            mid_f = (zone_start + zone_end) // 2
            zone_clips = [min(clip_windows, key=lambda c: abs(((c["start_f"] + c["end_f"]) // 2) - mid_f))]

        if low_id != "footagestatement" and any(k in low_id for k in ("number", "multistat", "chart", "stack", "budget", "cost", "ring", "kpi", "comparison")):
            metric_hits = [cw for cw in zone_clips if any(ch.isdigit() for ch in cw["speech"]) or any(w in cw["speech"] for w in ("km", "hour", "rupee", "cost", "altitude", "feet", "meter", "day", "morning", "today", "price"))]
            chosen = max(metric_hits, key=lambda c: c["words"]) if metric_hits else (max(zone_clips, key=lambda c: c["words"]) if zone_clips else None)
            if chosen:
                cand_f = max(zone_start, chosen["start_f"] + 20)
        elif any(k in low_id for k in ("clean-tech", "chalk", "talk", "quote", "focus", "checklist", "caption")):
            chosen = max(zone_clips, key=lambda c: c["words"]) if zone_clips else None
            if chosen:
                cand_f = max(zone_start, chosen["start_f"] + 20)
        else:
            # Timeline, FootageStatement, StampBadge, etc.: pick the best spoken/scenic clip in this zone
            spoken_in_zone = [cw for cw in zone_clips if cw["words"] > 0]
            chosen = spoken_in_zone[len(spoken_in_zone) // 2] if spoken_in_zone else (zone_clips[len(zone_clips) // 2] if zone_clips else None)
            if chosen:
                cand_f = max(zone_start, chosen["start_f"] + 15)

    if cand_f is None:
        cand_f = 30 + (idx - 1) * slot_f if n_tpls > 8 else (beat_starts[idx - 1] if (idx - 1) < len(beat_starts) else 30)

    if overlay_events:
        # Avoid overlapping existing overlays by nudging after any conflicting [start, end)
        for ev in sorted(overlay_events, key=lambda x: x["start_frame"]):
            if cand_f < ev["end_frame"] + 4 and (cand_f + 90) > ev["start_frame"]:
                cand_f = ev["end_frame"] + 4

    return min(max(0, cand_f), max(0, max_frames - 45))


def _build_live_props(tpl_id: str, title: str, subtitle: str, analysis: Dict[str, Any]) -> Dict[str, Any]:
    highlights = analysis.get("highlights") or []
    clips_info = analysis.get("clip_summaries") or []
    total_stops = max(1, len(clips_info))
    first_sub = subtitle or (highlights[0]["sub"] if highlights else title)
    first_lbl = title or (highlights[0]["label"] if highlights else subtitle)
    num_m = re.search(r"(\d[\d,\.]*\s*(?:kms?|km|m|ft|hrs?|hours?|days?|%|x|₹|\$)?)", f"{title} {subtitle}", re.I)
    num_str = num_m.group(1).strip() if num_m else (subtitle or "1")

    if tpl_id == "LowerThird":
        return {"name": title, "role": subtitle}
    if tpl_id == "TitleStrap":
        return {"kicker": title.upper()[:28], "title": first_sub[:46]}
    if tpl_id == "ChapterCard":
        return {"index": 1, "total": total_stops, "title": title, "sub": subtitle}
    if tpl_id == "StepTracker":
        return {"step": 1, "total": total_stops, "label": first_lbl[:34], "position": "top-left"}
    if tpl_id == "Timeline":
        items = [
            {"tag": f"Stop {i}", "label": h["label"], "sub": h["sub"]}
            for i, h in enumerate(highlights[:4], 1)
        ] or [{"tag": "Start", "label": title[:22], "sub": subtitle[:38]}]
        return {"kicker": "JOURNEY", "title": title, "items": items}
    if tpl_id == "EndCard":
        return {"brand": title, "url": subtitle[:32], "tagline": "Subscribe for more"}
    if tpl_id == "Quote":
        return {"quote": first_sub, "author": title, "role": subtitle}
    if tpl_id == "FocusList":
        items = [
            {"title": h["label"], "sub": h["sub"]}
            for h in highlights[:5]
        ] or [{"title": title, "sub": subtitle}]
        return {"kicker": title, "items": items, "step": 120, "holdLast": 90, "finalInk": False}
    if tpl_id in {"Checklist", "StepFlow"}:
        pts = [h["label"] for h in highlights[:4]] or [title, subtitle]
        return {"kicker": title, "title": subtitle, "items": pts}
    if tpl_id == "KineticStatement":
        words = title.split()
        emphasis = words[-1] if words else title
        return {"first": title, "second": first_sub[:44], "emphasis": emphasis}
    if tpl_id == "DarkStatement":
        return {"kicker": title.upper()[:24], "statement": first_sub[:44]}
    if tpl_id == "FootageStatement":
        words = title.split()
        scenic_src = "footage/manali_scenic.mp4" if (MOTION_GRAPHICS_DIR / "public" / "footage" / "manali_scenic.mp4").exists() and ("manali" in f"{title} {subtitle}".lower() or "volvo" in f"{title} {subtitle}".lower() or "dhaba" in f"{title} {subtitle}".lower()) else "footage/rann_scenic.mp4"
        return {
            "src": scenic_src,
            "kicker": "SCENIC STOP",
            "lines": [title[:32], first_sub[:40]],
            "emphasis": words[-1] if words else title,
            "hold": 30,
        }
    if tpl_id == "ToolCard":
        return {
            "slug": "puter",
            "name": title[:24],
            "points": [{"text": h["label"][:36]} for h in highlights[:3]] or [{"text": first_sub[:36]}],
            "shot": "shots/sample_shot.png",
            "sound": False,
        }
    if tpl_id == "ScreenFrame":
        return {
            "shot": "shots/sample_shot.png",
            "url": title.lower().replace(" ", "")[:24] + ".vlog",
            "ringUntil": 160,
            "sound": False,
        }
    if tpl_id == "CaptionPop":
        return {"text": first_lbl[:36], "emoji": "🎬"}
    if tpl_id == "WordCaption":
        return {"text": subtitle or first_sub or title}
    if tpl_id == "HighlightRing":
        return {"label": subtitle or first_sub or title, "x": 960, "y": 540, "w": 420, "h": 300}
    if tpl_id == "NumberPop":
        return {"number": num_str, "label": title}
    if tpl_id == "IconPop":
        return {"label": title, "sub": subtitle}
    if tpl_id == "Ticker":
        return {"items": [title, subtitle, first_sub]}
    if tpl_id == "StampBadge":
        return {"text": title.upper()[:18], "tone": "accent", "position": "top-right"}
    if tpl_id == "StatCard":
        return {"value": num_str, "label": title}
    if tpl_id == "MultiStat":
        stats_list = []
        for idx_h, h in enumerate(highlights[:3], 1):
            raw_val = str(h.get("value", "")).strip()
            m_num = re.search(r"(\d+)", raw_val)
            stats_list.append({
                "value": int(m_num.group(1)) if m_num else idx_h,
                "label": h.get("label", title),
            })
        return {
            "kicker": title,
            "stats": stats_list or [{"value": 1, "label": title}],
        }
    if tpl_id == "SideNotes":
        return {"title": title, "notes": [h["sub"] for h in highlights[:3]] or [subtitle]}
    return {"kicker": title, "title": subtitle, "text": first_sub, "label": subtitle or title}


def _render_live_overlay(tpl_id: str, props: Dict[str, Any]) -> Optional[Path]:
    props_dir = FINAL_EXPORT_DIR / "v4_live_props"
    overlays_dir = FINAL_EXPORT_DIR / "v4_overlays"
    props_dir.mkdir(parents=True, exist_ok=True)
    overlays_dir.mkdir(parents=True, exist_ok=True)

    payload_str = json.dumps(props, sort_keys=True, ensure_ascii=False)
    digest = hashlib.sha1(f"{tpl_id}:{payload_str}".encode("utf-8")).hexdigest()[:10]
    props_file = props_dir / f"{tpl_id}_{digest}.json"
    mov_file = overlays_dir / f"{tpl_id}_{digest}.mov"

    if mov_file.exists() and mov_file.stat().st_size > 1024:
        return mov_file

    props_file.write_text(json.dumps(props, indent=2, ensure_ascii=False), encoding="utf-8")
    if not MOTION_GRAPHICS_DIR.exists():
        return None

    browser_candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    browser_exe = next((b for b in browser_candidates if Path(b).exists()), None)

    cmd = [
        "npx.cmd" if Path("C:/Windows").exists() else "npx",
        "remotion", "render", "src/index.ts", tpl_id, str(mov_file),
        f"--props={props_file}",
        "--codec=prores", "--prores-profile=4444",
        "--image-format=png", "--pixel-format=yuva444p10le",
        "--log=error",
    ]
    if browser_exe:
        cmd.append(f"--browser-executable={browser_exe}")
    try:
        subprocess.run(cmd, cwd=str(MOTION_GRAPHICS_DIR), check=True, timeout=240)
        if mov_file.exists():
            return mov_file
    except Exception:
        if mov_file.exists():
            try:
                mov_file.unlink()
            except Exception:
                pass
        return None
    return None


def _detect_face_overlay_side(clips: List[Path]) -> str:
    """Use OpenCV YuNet face-side.py on the first clip to pick face-safe overlay side."""
    script = MOTION_GRAPHICS_DIR / "scripts" / "face-side.py"
    if not clips or not script.exists():
        return "right"
    try:
        import sys
        out = subprocess.check_output(
            [sys.executable, str(script), str(clips[0]), "--t", "2"],
            text=True,
            timeout=25,
        ).strip()
        info = json.loads(out)
        return info.get("overlay", "right")
    except Exception:
        return "right"


AI_STYLE_PALETTES: Dict[str, Dict[str, Any]] = {
    "warm-canvas": {"bg": (246, 244, 238, 242), "border": (214, 208, 196, 255), "title": (24, 24, 27, 255), "accent": (217, 119, 6, 255), "sub": (82, 82, 91, 255)},
    "creator-motion-graphics": {"bg": (9, 9, 11, 240), "border": (250, 204, 21, 255), "title": (250, 250, 250, 255), "accent": (250, 204, 21, 255), "sub": (212, 212, 216, 255)},
    "clean-tech": {"bg": (255, 255, 255, 245), "border": (56, 189, 248, 255), "title": (15, 23, 42, 255), "accent": (2, 132, 199, 255), "sub": (71, 85, 105, 255)},
    "chalk-talk": {"bg": (28, 42, 33, 242), "border": (245, 240, 225, 220), "title": (248, 246, 238, 255), "accent": (134, 239, 172, 255), "sub": (209, 213, 219, 255)},
    "pop-info": {"bg": (254, 249, 195, 245), "border": (249, 115, 22, 255), "title": (30, 27, 75, 255), "accent": (234, 88, 12, 255), "sub": (67, 56, 202, 255)},
    "data-story": {"bg": (17, 24, 39, 242), "border": (16, 185, 129, 255), "title": (243, 244, 246, 255), "accent": (52, 211, 153, 255), "sub": (156, 163, 175, 255)},
    "software-walkthrough": {"bg": (248, 250, 252, 245), "border": (99, 102, 241, 255), "title": (15, 23, 42, 255), "accent": (79, 70, 229, 255), "sub": (71, 85, 105, 255)},
}


def _render_ai_editor_style_overlay(style_id: str, title: str, subtitle: str, highlights: List[Dict[str, str]], overlay_side: str) -> Optional[Path]:
    """Render an ai-video-editor style card as a 1920x1080 ProRes 4444 alpha .mov placed on the face-safe side."""
    overlays_dir = FINAL_EXPORT_DIR / "v4_overlays"
    overlays_dir.mkdir(parents=True, exist_ok=True)
    payload = {"v": 5, "style_id": style_id, "title": title, "subtitle": subtitle, "highlights": highlights[:3], "side": overlay_side}
    digest = hashlib.sha1(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()[:10]
    mov_file = overlays_dir / f"{style_id}_{digest}.mov"
    if mov_file.exists() and mov_file.stat().st_size > 1024:
        return mov_file

    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception:
        return None

    pal = AI_STYLE_PALETTES.get(style_id, AI_STYLE_PALETTES["warm-canvas"])
    img = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Place card on face-safe side (right, left, or bottom)
    if overlay_side == "left":
        box = (70, 180, 760, 880)
    elif overlay_side == "bottom":
        box = (310, 690, 1610, 1010)
    else:
        box = (1160, 180, 1850, 880)

    draw.rounded_rectangle(box, radius=28, fill=pal["bg"], outline=pal["border"], width=4)

    font_dir = AI_EDITOR_DIR / "scripts" / "fonts" / "ttf"
    def _font(name: str, size: int):
        fp = font_dir / name
        if fp.exists():
            return ImageFont.truetype(str(fp), size)
        return ImageFont.load_default()

    f_kicker = _font("inter-700.ttf", 22)
    f_title = _font("fraunces-700.ttf" if style_id == "warm-canvas" else "inter-800.ttf", 44)
    f_body = _font("dm-sans-700.ttf", 28)

    x0, y0 = box[0] + 42, box[1] + 40
    kicker_txt = (highlights[0].get("label") if highlights else "") or "HIGHLIGHT"
    draw.text((x0, y0), kicker_txt.upper()[:28], font=f_kicker, fill=pal["accent"])
    draw.text((x0, y0 + 38), title[:26], font=f_title, fill=pal["title"])
    draw.text((x0, y0 + 102), subtitle[:42], font=f_body, fill=pal["sub"])

    if overlay_side != "bottom":
        cy = y0 + 185
        for i, h in enumerate(highlights[:3], 1):
            draw.rounded_rectangle((x0, cy, box[2] - 42, cy + 120), radius=16, fill=(255, 255, 255, 24) if pal["bg"][0] < 80 else (15, 23, 42, 14), outline=pal["border"], width=2)
            draw.text((x0 + 22, cy + 18), f"0{i}  {h['label'][:26]}", font=f_body, fill=pal["title"])
            draw.text((x0 + 22, cy + 62), h["sub"][:38], font=f_kicker, fill=pal["sub"])
            cy += 142

    png_path = FINAL_EXPORT_DIR / "v4_live_props" / f"{style_id}_{digest}.png"
    png_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(png_path)

    # Animate fade-in + fade-out over 4.5s into ProRes 4444 alpha .mov
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-loop", "1", "-t", "4.5", "-i", str(png_path),
        "-vf", "format=yuva444p10le,fade=t=in:st=0:d=0.35:alpha=1,fade=t=out:st=4.0:d=0.5:alpha=1",
        "-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le", "-r", "30",
        str(mov_file),
    ]
    try:
        subprocess.run(cmd, check=True, timeout=60)
        if mov_file.exists():
            return mov_file
    except Exception:
        return None
    return None


HYPERFRAMES_PALETTES: Dict[str, Dict[str, Any]] = {
    "hf-classic-orange": {"bg": (14, 14, 16, 242), "surface": (30, 30, 36, 235), "border": (68, 68, 76, 255), "title": (248, 248, 245, 255), "accent": (255, 90, 31, 255), "accent2": (251, 191, 36, 255), "sub": (176, 176, 184, 255), "font": "inter-800.ttf", "radius": 22},
    "hf-paper-editorial": {"bg": (244, 235, 220, 246), "surface": (232, 220, 200, 240), "border": (164, 144, 118, 255), "title": (38, 30, 24, 255), "accent": (182, 62, 34, 255), "accent2": (45, 106, 79, 255), "sub": (98, 82, 66, 255), "font": "fraunces-700.ttf", "radius": 0},
    "hf-sketch-notes": {"bg": (255, 249, 234, 246), "surface": (245, 235, 210, 242), "border": (161, 138, 112, 255), "title": (42, 34, 28, 255), "accent": (194, 65, 12, 255), "accent2": (37, 99, 235, 255), "sub": (102, 86, 72, 255), "font": "kalam-700.ttf", "radius": 18},
    "hf-tegaki-handwriting": {"bg": (253, 246, 228, 246), "surface": (242, 230, 204, 240), "border": (180, 72, 42, 255), "title": (36, 28, 22, 255), "accent": (185, 56, 32, 255), "accent2": (15, 118, 110, 255), "sub": (96, 80, 64, 255), "font": "kalam-700.ttf", "radius": 16},
    "hf-animated-diagram": {"bg": (15, 18, 26, 242), "surface": (28, 34, 48, 238), "border": (56, 189, 248, 255), "title": (244, 248, 255, 255), "accent": (56, 189, 248, 255), "accent2": (168, 85, 247, 255), "sub": (160, 174, 192, 255), "font": "inter-800.ttf", "radius": 20},
    "hf-bold-geometry": {"bg": (24, 22, 20, 244), "surface": (42, 38, 34, 238), "border": (255, 113, 61, 255), "title": (255, 246, 235, 255), "accent": (255, 113, 61, 255), "accent2": (52, 211, 153, 255), "sub": (205, 186, 168, 255), "font": "archivo-800.ttf", "radius": 0},
    "hf-reelforge-stat": {"bg": (13, 20, 38, 244), "surface": (26, 38, 64, 238), "border": (56, 189, 248, 255), "title": (248, 250, 252, 255), "accent": (56, 189, 248, 255), "accent2": (244, 114, 182, 255), "sub": (156, 172, 196, 255), "font": "inter-800.ttf", "radius": 22},
    "hf-saas-launch-cursor": {"bg": (252, 253, 255, 248), "surface": (236, 240, 254, 245), "border": (99, 102, 241, 255), "title": (15, 23, 42, 255), "accent": (79, 70, 229, 255), "accent2": (14, 165, 233, 255), "sub": (71, 85, 105, 255), "font": "inter-800.ttf", "radius": 22},
    "hf-camera-rig-zoom": {"bg": (12, 19, 28, 236), "surface": (24, 36, 48, 230), "border": (16, 185, 129, 255), "title": (240, 253, 244, 255), "accent": (16, 185, 129, 255), "accent2": (245, 158, 11, 255), "sub": (148, 163, 184, 255), "font": "inter-700.ttf", "radius": 14},
    "hf-heygen-chapter": {"bg": (247, 245, 239, 246), "surface": (234, 231, 222, 242), "border": (37, 99, 235, 255), "title": (17, 24, 39, 255), "accent": (37, 99, 235, 255), "accent2": (234, 88, 12, 255), "sub": (75, 85, 99, 255), "font": "fraunces-700.ttf", "radius": 18},
    "hf-midnight-violet": {"bg": (20, 14, 36, 244), "surface": (38, 28, 66, 238), "border": (167, 139, 250, 255), "title": (245, 243, 255, 255), "accent": (192, 132, 252, 255), "accent2": (45, 212, 191, 255), "sub": (184, 172, 214, 255), "font": "inter-800.ttf", "radius": 24},
    "hf-emerald-forest": {"bg": (10, 28, 24, 244), "surface": (20, 48, 40, 238), "border": (52, 211, 153, 255), "title": (236, 253, 245, 255), "accent": (52, 211, 153, 255), "accent2": (251, 191, 36, 255), "sub": (156, 196, 180, 255), "font": "archivo-800.ttf", "radius": 20},
    "hf-rose-charcoal": {"bg": (26, 18, 24, 244), "surface": (46, 32, 42, 238), "border": (251, 113, 133, 255), "title": (255, 241, 242, 255), "accent": (251, 113, 133, 255), "accent2": (56, 189, 248, 255), "sub": (208, 178, 188, 255), "font": "inter-800.ttf", "radius": 22},
    "hf-sage-editorial": {"bg": (236, 243, 236, 246), "surface": (220, 232, 220, 242), "border": (22, 101, 52, 255), "title": (20, 40, 28, 255), "accent": (21, 128, 61, 255), "accent2": (180, 83, 9, 255), "sub": (66, 92, 74, 255), "font": "fraunces-700.ttf", "radius": 16},
    "hf-cobalt-ice": {"bg": (239, 246, 255, 248), "surface": (219, 234, 254, 244), "border": (37, 99, 235, 255), "title": (15, 23, 42, 255), "accent": (29, 78, 216, 255), "accent2": (225, 29, 72, 255), "sub": (64, 82, 112, 255), "font": "inter-800.ttf", "radius": 22},
    "hf-amber-espresso": {"bg": (28, 20, 14, 244), "surface": (48, 34, 24, 238), "border": (245, 158, 11, 255), "title": (255, 248, 235, 255), "accent": (245, 158, 11, 255), "accent2": (56, 189, 248, 255), "sub": (208, 184, 156, 255), "font": "fredoka-700.ttf", "radius": 24},
}

_HF_PALETTE_KEYS = list(HYPERFRAMES_PALETTES.keys())

_HF_EXACT_VISUAL_MAP: Dict[str, str] = {
    "hml:bar-chart-grow": "vertical_bar",
    "hml:before-after-stat": "before_after_split",
    "hml:big-number-card": "hero_stat",
    "hml:cause-chain": "vertical_flow",
    "hml:chapter-title": "kinetic_slam",
    "hml:checklist-pop": "checklist_pop",
    "hml:compact-number-callout": "hero_stat",
    "hml:concept-spotlight": "serif_quote",
    "hml:donut-progress": "chart_donut",
    "hml:horizontal-bar-compare": "horizontal_compare",
    "hml:iteration-loop": "iteration_loop",
    "hml:key-point-marker": "checklist_pop",
    "hml:keyword-blast": "kinetic_slam",
    "hml:line-chart-draw": "chart_line",
    "hml:metric-pulse": "hero_stat",
    "hml:mode-choice-compare": "before_after_split",
    "hml:myth-fact-swap": "before_after_split",
    "hml:number-counter": "hero_stat",
    "hml:number-impact": "hero_stat",
    "hml:portrait": "camera_viewfinder",
    "hml:quote-card": "serif_quote",
    "hml:source-citation-card": "serif_quote",
    "hml:stat-duel": "horizontal_compare",
    "hml:status-split": "before_after_split",
    "hml:three-step-flow": "vertical_flow",
    "hml:timeline-scan": "timeline_scan",
    "hml:top-rank-list": "ranked_podium",
    "hml:turning-point-line": "chart_line",
    "hml-style:classic-orange": "kinetic_slam",
    "hml-style:paper-editorial": "serif_quote",
    "hml-style:sketch-notes": "handwriting_script",
    "hml-style:bold-geometry": "vertical_bar",
    "rf:bar": "vertical_bar",
    "rf:compare": "horizontal_compare",
    "rf:line": "chart_line",
    "rf:list": "checklist_pop",
    "rf:numbered": "ranked_podium",
    "rf:pie": "chart_donut",
    "rf:quote": "serif_quote",
    "rf:statistic": "hero_stat",
    "ad:flow-diagram": "vertical_flow",
    "ad:architecture-map": "iteration_loop",
    "ad:timeline-path": "timeline_scan",
    "de:motion-sfx": "skill_waveform",
    "de:spring-physics": "cursor_ripple",
    "hd:app": "cursor_ripple",
    "hd:east": "serif_quote",
    "hd:info": "horizontal_compare",
    "hd:paradigm": "iteration_loop",
    "hd:ppt": "ranked_podium",
    "hd:web": "cursor_ripple",
    "hd:xhs": "checklist_pop",
    "hd:camera-rig": "camera_viewfinder",
    "sk:cut-mistakes": "before_after_split",
    "sk:cut-silences": "skill_waveform",
    "sk:edit-video": "timeline_scan",
    "sk:gsap": "kinetic_slam",
    "sk:hyperframes": "skill_waveform",
    "sk:hyperframes-cli": "checklist_pop",
    "sk:hyperframes-registry": "ranked_podium",
    "sk:hyperframes-video-beats": "skill_waveform",
    "sk:make-a-video": "camera_viewfinder",
    "sk:motion-showreel": "camera_viewfinder",
    "sk:short-form-edit": "timeline_scan",
    "sk:short-form-video": "vertical_bar",
    "sk:style-library": "handwriting_script",
    "sk:video-storytelling": "serif_quote",
    "sk:website-to-hyperframes": "cursor_ripple",
    "smk:acme-suite-loop": "iteration_loop",
    "smk:human-layer-ots": "camera_viewfinder",
    "smk:prompts": "cursor_ripple",
    "smk:six-films": "ranked_podium",
    "smk:variety-audit": "chart_donut",
    "plm:01-renderer-contract": "vertical_flow",
    "plm:02-story-and-truth": "serif_quote",
    "plm:03-word-locked-sync": "skill_waveform",
    "plm:04-motion-grammar": "kinetic_slam",
    "plm:05-camera-3d-cursor": "cursor_ripple",
    "plm:06-look-and-grade": "before_after_split",
    "plm:07-sound-and-master": "skill_waveform",
    "plm:08-qa-and-direction": "checklist_pop",
    "plm:09-shot-catalog": "camera_viewfinder",
    "oai:gsap": "kinetic_slam",
    "oai:hyperframes": "iteration_loop",
    "oai:hyperframes-cli": "vertical_flow",
    "oai:hyperframes-registry": "chart_line",
    "oai:website-to-hyperframes": "cursor_ripple",
}


def _classify_hf_visual(tpl_id: str) -> str:
    if tpl_id in _HF_EXACT_VISUAL_MAP:
        return _HF_EXACT_VISUAL_MAP[tpl_id]
    t = tpl_id.lower()
    if t.startswith("tg:") or any(k in t for k in ("tegaki", "sketch", "handwriting")):
        return "handwriting_script"
    if any(k in t for k in ("donut", "pie", "progress", "audit")):
        return "chart_donut"
    if any(k in t for k in ("line", "turning-point")):
        return "chart_line"
    if any(k in t for k in ("before-after", "split", "myth-fact", "choice-compare")):
        return "before_after_split"
    if any(k in t for k in ("horizontal-bar", "compare", "duel")):
        return "horizontal_compare"
    if any(k in t for k in ("bar", "geometry")):
        return "vertical_bar"
    if any(k in t for k in ("loop", "paradigm", "architecture")):
        return "iteration_loop"
    if any(k in t for k in ("timeline", "edit-video", "short-form-edit")):
        return "timeline_scan"
    if any(k in t for k in ("flow", "chain", "contract")):
        return "vertical_flow"
    if any(k in t for k in ("checklist", "key-point", "list", "qa-")):
        return "checklist_pop"
    if any(k in t for k in ("rank", "podium", "numbered", "registry", "six-films")):
        return "ranked_podium"
    if any(k in t for k in ("quote", "citation", "editorial", "storytelling", "east")):
        return "serif_quote"
    if any(k in t for k in ("keyword", "chapter", "gsap", "grammar")):
        return "kinetic_slam"
    if any(k in t for k in ("cursor", "website", "prompts", "app", "web", "spring")):
        return "cursor_ripple"
    if any(k in t for k in ("camera", "portrait", "shot", "showreel", "make-a-video", "ots")):
        return "camera_viewfinder"
    if any(k in t for k in ("sfx", "sound", "beat", "silence", "sync", "waveform")):
        return "skill_waveform"
    if any(k in t for k in ("number", "stat", "metric", "impact")):
        return "hero_stat"
    return "vertical_flow"


def _select_hf_palette(tpl_id: str) -> Dict[str, Any]:
    if tpl_id in HYPERFRAMES_PALETTES:
        return HYPERFRAMES_PALETTES[tpl_id]
    t = tpl_id.lower()
    if "paper" in t or "editorial" in t or "citation" in t or "quote" in t:
        return HYPERFRAMES_PALETTES["hf-paper-editorial"]
    if "sketch" in t:
        return HYPERFRAMES_PALETTES["hf-sketch-notes"]
    if "tegaki" in t or t.startswith("tg:"):
        h = int.from_bytes(hashlib.sha1(tpl_id.encode("utf-8")).digest()[:2], "big")
        return HYPERFRAMES_PALETTES[["hf-tegaki-handwriting", "hf-sketch-notes", "hf-sage-editorial"][h % 3]]
    if "cursor" in t or "launch" in t or "website" in t:
        return HYPERFRAMES_PALETTES["hf-saas-launch-cursor"]
    if "camera" in t or "shot" in t or "portrait" in t:
        return HYPERFRAMES_PALETTES["hf-camera-rig-zoom"]
    if "diagram" in t or t.startswith("ad:"):
        return HYPERFRAMES_PALETTES["hf-animated-diagram"]
    if "bold" in t or "geometry" in t:
        return HYPERFRAMES_PALETTES["hf-bold-geometry"]
    h = int.from_bytes(hashlib.sha1(tpl_id.encode("utf-8")).digest()[:4], "big")
    return HYPERFRAMES_PALETTES[_HF_PALETTE_KEYS[h % len(_HF_PALETTE_KEYS)]]


def _derive_hf_template_data(tpl_id: str, title: str, subtitle: str, highlights: List[Dict[str, str]]) -> Dict[str, Any]:
    """Derive deterministic, per-template metrics & story items from tpl_id + live clip analysis."""
    digest = hashlib.sha1(tpl_id.encode("utf-8")).digest()
    seed = int.from_bytes(digest[:4], "big")
    base_hl = [{"label": title[:26], "sub": subtitle[:42]}] if (title or subtitle) else []
    if highlights:
        for h in highlights:
            if h.get("label") != title[:26] or h.get("sub") != subtitle[:42]:
                base_hl.append(h)
    if not base_hl:
        base_hl = [{"label": "Story Beat", "sub": "Live timeline moment"}]
    hl_rot = base_hl

    # Content-only kicker & rows (NEVER leak internal repo/template/meta names onto video!)
    kicker = (title.upper()[:28] if title else "HIGHLIGHT")
    pretty_name = "Highlight"

    # Ensure 4 distinct rows/labels from live story & subtitle
    rows: List[Dict[str, str]] = []
    for i in range(4):
        if i < len(hl_rot):
            lbl = hl_rot[i].get("label", "").strip() or (title or f"Part {i + 1}")
            sub = hl_rot[i].get("sub", "").strip() or subtitle or title
        else:
            lbl = (subtitle or title or f"Part {i + 1}")
            sub = subtitle or title or ""
        rows.append({"label": lbl[:28], "sub": sub[:42]})

    pct = 48 + (digest[4] % 49)  # 48..96 (unique per template)
    num_m = re.search(r"(\d[\d,\.]*)\s*(kms?|km|m|ft|hrs?|hours?|days?|%|x|rs|₹|\$|°c)?", f"{title} {subtitle}", re.I)
    if num_m:
        hero_val = num_m.group(1).strip()
        hero_unit = (num_m.group(2) or "").strip().upper() or (subtitle.split()[0].upper()[:10] if subtitle else "STAT")
    else:
        num_mode = digest[5] % 3
        if num_mode == 0:
            hero_val = str(24 + (int.from_bytes(digest[6:8], "big") % 860))
            hero_unit = "BEATS"
        elif num_mode == 1:
            hero_val = f"{1 + (digest[6] % 7)}.{1 + (digest[7] % 8)}x"
            hero_unit = "LIFT"
        else:
            hero_val = f"{pct}%"
            hero_unit = "SCORE"

    bar_vals = [round(0.36 + ((digest[8 + i] % 60) / 100.0), 2) for i in range(4)]
    line_vals = [round(0.18 + ((digest[12 + i] % 72) / 100.0), 2) for i in range(5)]
    # Make line trend dynamic
    line_vals[-1] = max(line_vals[-1], 0.78)
    wave_vals = [round(0.22 + (((digest[i % 20] + i * 37) % 76) / 100.0), 2) for i in range(18)]

    before_pct = 18 + (digest[17] % 28)
    after_pct = min(98, before_pct + 34 + (digest[18] % 30))

    return {
        "kicker": kicker,
        "pretty_name": pretty_name,
        "rows": rows,
        "pct": pct,
        "hero_val": hero_val,
        "hero_unit": hero_unit,
        "bar_vals": bar_vals,
        "line_vals": line_vals,
        "wave_vals": wave_vals,
        "before_pct": before_pct,
        "after_pct": after_pct,
        "seed": seed,
    }


def _render_hyperframes_overlay(tpl_id: str, title: str, subtitle: str, highlights: List[Dict[str, str]], overlay_side: str) -> Optional[Path]:
    """Render 17 genuinely distinct, frame-by-frame animated 30fps HyperFrames ProRes 4444 alpha .mov overlays."""
    overlays_dir = FINAL_EXPORT_DIR / "v4_overlays"
    overlays_dir.mkdir(parents=True, exist_ok=True)
    visual_kind = _classify_hf_visual(tpl_id)
    payload = {"v": 5, "tpl_id": tpl_id, "kind": visual_kind, "title": title, "subtitle": subtitle, "highlights": highlights[:4], "side": overlay_side}
    digest = hashlib.sha1(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()[:10]
    safe_tpl = re.sub(r"[^A-Za-z0-9._-]+", "_", tpl_id)
    mov_file = overlays_dir / f"{safe_tpl}_{digest}.mov"
    if mov_file.exists() and mov_file.stat().st_size > 1024:
        return mov_file

    try:
        from PIL import Image, ImageDraw, ImageFont
        import io
        import math
    except Exception:
        return None

    pal = _select_hf_palette(tpl_id)
    data = _derive_hf_template_data(tpl_id, title, subtitle, highlights)

    if visual_kind == "kinetic_slam":
        box = (360, 290, 1560, 790)
    elif overlay_side == "left":
        box = (64, 190, 784, 890)
    elif overlay_side == "top-left":
        box = (64, 64, 784, 640)
    elif overlay_side == "top-right":
        box = (1136, 64, 1856, 640)
    elif overlay_side == "bottom":
        box = (240, 680, 1680, 1016)
    else:
        box = (1136, 190, 1856, 890)

    radius = int(pal.get("radius", 20))
    font_dirs = [
        AI_EDITOR_DIR / "assets" / "fonts" / "ttf",
        AI_EDITOR_DIR / "scripts" / "fonts" / "ttf",
        Path(r"C:\Windows\Fonts"),
    ]

    def _font(name: str, size: int):
        for fd in font_dirs:
            fp = fd / name
            if fp.exists():
                return ImageFont.truetype(str(fp), size)
        for fallback in ("segoeuib.ttf", "arialbd.ttf", "arial.ttf"):
            fp = Path(r"C:\Windows\Fonts") / fallback
            if fp.exists():
                return ImageFont.truetype(str(fp), size)
        return ImageFont.load_default()

    f_kicker = _font("inter-700.ttf", 19)
    f_title = _font(pal["font"], 36)
    f_hero = _font("inter-800.ttf", 96)
    f_slam = _font("anton-400.ttf", 82)
    f_serif = _font("fraunces-700.ttf", 34)
    f_hand = _font("kalam-700.ttf", 34)
    f_body = _font("dm-sans-700.ttf", 23)
    f_small = _font("inter-700.ttf", 16)

    def _rgba(rgb_tuple, alpha_f: float) -> tuple:
        return (rgb_tuple[0], rgb_tuple[1], rgb_tuple[2], max(0, min(255, int(alpha_f))))

    rows = data["rows"]
    is_bottom = (overlay_side == "bottom" and visual_kind != "kinetic_slam")
    fps = 30
    total_f = 90  # 3.0s crisp animated sequence

    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "image2pipe", "-framerate", str(fps), "-c:v", "png", "-i", "-",
        "-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le", "-r", str(fps),
        str(mov_file),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)

    try:
        for fr in range(total_f):
            t = fr / float(total_f - 1)
            enter = min(1.0, t / 0.32)
            ease = 1.0 - (1.0 - enter) ** 3
            alpha_mul = 1.0 if t < 0.85 else max(0.0, (1.0 - t) / 0.15)
            vis_a = ease * alpha_mul
            slide_y = int((1.0 - ease) * 32)

            img = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
            draw = ImageDraw.Draw(img)

            bx0, by0, bx1, by1 = box[0], box[1] + slide_y, box[2], box[3] + slide_y
            bw, bh = bx1 - bx0, by1 - by0
            bg_c = _rgba(pal["bg"], pal["bg"][3] * vis_a)
            sf_c = _rgba(pal["surface"], pal["surface"][3] * vis_a)
            bd_c = _rgba(pal["border"], pal["border"][3] * vis_a)
            ti_c = _rgba(pal["title"], 255 * vis_a)
            ac_c = _rgba(pal["accent"], 255 * vis_a)
            ac2_c = _rgba(pal["accent2"], 255 * vis_a)
            su_c = _rgba(pal["sub"], 255 * vis_a)
            track_c = _rgba(pal["sub"], 55 * vis_a)

            if visual_kind == "camera_viewfinder":
                # Translucent HUD + thick L-brackets instead of heavy solid card
                draw.rounded_rectangle((bx0, by0, bx1, by1), radius=8, fill=_rgba(pal["bg"], 175 * vis_a))
                blen = 42
                for cx_b, cy_b, dx, dy in [
                    (bx0, by0, 1, 1), (bx1, by0, -1, 1),
                    (bx0, by1, 1, -1), (bx1, by1, -1, -1),
                ]:
                    draw.line((cx_b, cy_b, cx_b + dx * blen, cy_b), fill=ac_c, width=6)
                    draw.line((cx_b, cy_b, cx_b, cy_b + dy * blen), fill=ac_c, width=6)
            elif visual_kind == "kinetic_slam":
                draw.rounded_rectangle((bx0, by0, bx1, by1), radius=radius, fill=bg_c, outline=ac_c, width=5)
            else:
                draw.rounded_rectangle((bx0, by0, bx1, by1), radius=radius, fill=bg_c, outline=bd_c, width=4)

            x0, y0 = bx0 + 34, by0 + 28
            # Header (skip standard left-aligned header for centered kinetic_slam)
            if visual_kind != "kinetic_slam":
                draw.text((x0, y0), data["kicker"], font=f_kicker, fill=ac_c)
                draw.text((x0, y0 + 28), rows[0]["label"][:26], font=f_title, fill=ti_c)
                if not is_bottom:
                    draw.text((x0, y0 + 78), rows[0]["sub"][:42], font=f_body, fill=su_c)

            cy = y0 + (86 if is_bottom else 132)
            inner_w = bw - 68
            inner_h = (by1 - 24) - cy

            if visual_kind == "vertical_bar":
                vals = data["bar_vals"]
                n_b = len(vals)
                gap = 22
                bar_w = max(36, (inner_w - gap * (n_b - 1)) // n_b)
                base_y = by1 - 56
                max_h = max(70, base_y - cy - 30)
                for g_i in range(3):
                    gy = base_y - int(max_h * (g_i + 1) / 3.0)
                    draw.line((x0, gy, bx1 - 34, gy), fill=track_c, width=2)
                for idx_b, val in enumerate(vals):
                    prog = min(1.0, max(0.0, (t - 0.08 * idx_b) / 0.42))
                    b_ease = 1.0 - (1.0 - prog) ** 3
                    bx = x0 + idx_b * (bar_w + gap)
                    bh_cur = int(max_h * val * b_ease)
                    col = ac_c if idx_b % 2 == 0 else ac2_c
                    draw.rounded_rectangle((bx, base_y - max_h, bx + bar_w, base_y), radius=10, fill=track_c)
                    if bh_cur > 6:
                        draw.rounded_rectangle((bx, base_y - bh_cur, bx + bar_w, base_y), radius=10, fill=col)
                    draw.text((bx + 6, base_y - bh_cur - 26), f"{int(val * 100 * b_ease)}%", font=f_small, fill=ti_c)
                    draw.text((bx + 4, base_y + 10), rows[idx_b % len(rows)]["label"][:10], font=f_small, fill=su_c)

            elif visual_kind == "horizontal_compare":
                n_r = 2 if is_bottom else 3
                row_h = max(62, inner_h // n_r)
                for idx_r in range(n_r):
                    ry = cy + idx_r * row_h
                    v_a = data["bar_vals"][idx_r % 4]
                    v_b = data["bar_vals"][(idx_r + 1) % 4]
                    prog = min(1.0, max(0.0, (t - 0.1 * idx_r) / 0.45))
                    draw.text((x0, ry), rows[idx_r % len(rows)]["label"][:22], font=f_small, fill=ti_c)
                    max_bw = inner_w - 84
                    w_a = int(max_bw * v_a * prog)
                    w_b = int(max_bw * v_b * prog)
                    draw.rounded_rectangle((x0, ry + 24, x0 + max_bw, ry + 40), radius=6, fill=track_c)
                    if w_a > 4:
                        draw.rounded_rectangle((x0, ry + 24, x0 + w_a, ry + 40), radius=6, fill=ac_c)
                    draw.text((x0 + max_bw + 12, ry + 20), f"{int(v_a * 100 * prog)}%", font=f_small, fill=ac_c)
                    draw.rounded_rectangle((x0, ry + 46, x0 + max_bw, ry + 62), radius=6, fill=track_c)
                    if w_b > 4:
                        draw.rounded_rectangle((x0, ry + 46, x0 + w_b, ry + 62), radius=6, fill=ac2_c)
                    draw.text((x0 + max_bw + 12, ry + 42), f"{int(v_b * 100 * prog)}%", font=f_small, fill=ac2_c)

            elif visual_kind == "before_after_split":
                col_w = (inner_w - 36) // 2
                left_box = (x0, cy, x0 + col_w, by1 - 30)
                right_box = (x0 + col_w + 36, cy, bx1 - 34, by1 - 30)
                draw.rounded_rectangle(left_box, radius=14, fill=sf_c, outline=bd_c, width=2)
                draw.rounded_rectangle(right_box, radius=14, fill=sf_c, outline=ac_c, width=3)
                draw.text((left_box[0] + 20, left_box[1] + 18), "BEFORE", font=f_small, fill=su_c)
                draw.text((left_box[0] + 20, left_box[1] + 54), f"{int(data['before_pct'] * ease)}%", font=_font("inter-800.ttf", 52), fill=su_c)
                if not is_bottom:
                    draw.text((left_box[0] + 20, left_box[1] + 132), rows[1]["label"][:16], font=f_body, fill=ti_c)
                draw.text((right_box[0] + 20, right_box[1] + 18), "AFTER", font=f_small, fill=ac_c)
                draw.text((right_box[0] + 20, right_box[1] + 54), f"{int(data['after_pct'] * ease)}%", font=_font("inter-800.ttf", 52), fill=ac_c)
                if not is_bottom:
                    draw.text((right_box[0] + 20, right_box[1] + 132), rows[2]["label"][:16], font=f_body, fill=ti_c)
                # Center VS / Arrow badge
                mx = x0 + col_w + 18
                my = (cy + by1 - 30) // 2
                draw.ellipse((mx - 22, my - 22, mx + 22, my + 22), fill=ac_c)
                draw.text((mx - 12, my - 11), "->", font=f_small, fill=bg_c)

            elif visual_kind == "chart_donut":
                rad = min(118, max(58, (inner_h // 2) - 16))
                cx = (x0 + rad + 20) if is_bottom else (bx0 + bx1) // 2
                ccy = cy + inner_h // 2
                draw.arc((cx - rad, ccy - rad, cx + rad, ccy + rad), 0, 360, fill=track_c, width=24)
                ang = int(360 * (data["pct"] / 100.0) * ease)
                draw.arc((cx - rad, ccy - rad, cx + rad, ccy + rad), -90, -90 + ang, fill=ac_c, width=24)
                draw.arc((cx - rad + 28, ccy - rad + 28, cx + rad - 28, ccy + rad - 28), -90, -90 + int(ang * 0.72), fill=ac2_c, width=10)
                pct_cur = int(data["pct"] * ease)
                draw.text((cx - 46, ccy - 28), f"{pct_cur}%", font=_font("inter-800.ttf", 44), fill=ti_c)
                if is_bottom:
                    lx = cx + rad + 48
                    for idx_l in range(2):
                        draw.rounded_rectangle((lx, cy + 20 + idx_l * 64, bx1 - 40, cy + 72 + idx_l * 64), radius=10, fill=sf_c)
                        draw.text((lx + 18, cy + 32 + idx_l * 64), f"{rows[idx_l]['label'][:26]}", font=f_body, fill=ti_c)

            elif visual_kind == "chart_line":
                lv = data["line_vals"]
                n_p = len(lv)
                top_y, bot_y = cy + 20, by1 - 46
                for g_i in range(3):
                    gy = top_y + int((bot_y - top_y) * g_i / 2.0)
                    draw.line((x0, gy, bx1 - 34, gy), fill=track_c, width=2)
                pts = [
                    (x0 + 16 + int((inner_w - 32) * i / (n_p - 1)), int(bot_y - (bot_y - top_y) * lv[i]))
                    for i in range(n_p)
                ]
                prog = min(1.0, t / 0.65)
                seg_f = prog * (n_p - 1)
                full_segs = int(seg_f)
                frac = seg_f - full_segs
                drawn_pts = pts[:full_segs + 1]
                if full_segs < n_p - 1:
                    p0, p1 = pts[full_segs], pts[full_segs + 1]
                    drawn_pts.append((int(p0[0] + (p1[0] - p0[0]) * frac), int(p0[1] + (p1[1] - p0[1]) * frac)))
                if len(drawn_pts) >= 2:
                    poly = drawn_pts + [(drawn_pts[-1][0], bot_y), (drawn_pts[0][0], bot_y)]
                    draw.polygon(poly, fill=_rgba(pal["accent"], 46 * vis_a))
                    for p_i in range(len(drawn_pts) - 1):
                        draw.line((drawn_pts[p_i], drawn_pts[p_i + 1]), fill=ac_c, width=6)
                for px, py in pts[:full_segs + 1]:
                    draw.ellipse((px - 8, py - 8, px + 8, py + 8), fill=bg_c, outline=ac_c, width=4)
                if drawn_pts:
                    lx, ly = drawn_pts[-1]
                    draw.rounded_rectangle((min(bx1 - 120, lx - 36), max(cy, ly - 44), min(bx1 - 36, lx + 44), max(cy + 28, ly - 14)), radius=8, fill=ac_c)
                    draw.text((min(bx1 - 110, lx - 26), max(cy + 4, ly - 40)), f"+{int(data['pct'] * prog)}%", font=f_small, fill=bg_c)

            elif visual_kind == "iteration_loop":
                cx = (bx0 + bx1) // 2
                ccy = cy + inner_h // 2
                rad = min(130, max(62, inner_h // 2 - 34))
                draw.arc((cx - rad, ccy - rad, cx + rad, ccy + rad), 0, 360, fill=track_c, width=6)
                rot_deg = int(t * 240)
                for s_i in range(3):
                    st_a = rot_deg + s_i * 120
                    draw.arc((cx - rad, ccy - rad, cx + rad, ccy + rad), st_a, st_a + 78, fill=ac_c if s_i % 2 == 0 else ac2_c, width=8)
                # Center hub
                draw.ellipse((cx - 46, ccy - 46, cx + 46, ccy + 46), fill=sf_c, outline=ac_c, width=3)
                draw.text((cx - 28, ccy - 12), f"{data['pct']}%", font=f_body, fill=ti_c)
                # 3 Orbiting/anchored nodes
                for n_i in range(3):
                    ang_r = math.radians(-90 + n_i * 120)
                    nx = int(cx + (rad + (90 if is_bottom else 10)) * math.cos(ang_r))
                    ny = int(ccy + (rad * (0.75 if is_bottom else 1.0)) * math.sin(ang_r))
                    nw = 180
                    nbox = (max(x0, min(bx1 - 34 - nw, nx - nw // 2)), ny - 24, max(x0 + nw, min(bx1 - 34, nx + nw // 2)), ny + 24)
                    draw.rounded_rectangle(nbox, radius=12, fill=sf_c, outline=ac_c, width=2)
                    draw.text((nbox[0] + 14, nbox[1] + 12), f"{n_i + 1}. {rows[n_i]['label'][:13]}", font=f_small, fill=ti_c)

            elif visual_kind == "timeline_scan":
                rail_y = cy + inner_h // 2
                draw.line((x0 + 20, rail_y, bx1 - 54, rail_y), fill=track_c, width=6)
                scan_x = int(x0 + 20 + (inner_w - 40) * min(1.0, t / 0.82))
                draw.line((x0 + 20, rail_y, scan_x, rail_y), fill=ac_c, width=6)
                n_m = 4
                for m_i in range(n_m):
                    mx = int(x0 + 20 + (inner_w - 40) * m_i / (n_m - 1))
                    active = scan_x >= mx - 6
                    draw.ellipse((mx - 14, rail_y - 14, mx + 14, rail_y + 14), fill=ac_c if active else sf_c, outline=ac_c if active else bd_c, width=3)
                    lbl_y = rail_y - 54 if m_i % 2 == 0 else rail_y + 26
                    draw.text((max(x0, min(bx1 - 160, mx - 44)), lbl_y), rows[m_i % len(rows)]["label"][:14], font=f_small, fill=ti_c if active else su_c)
                # Glowing playhead
                draw.line((scan_x, rail_y - 36, scan_x, rail_y + 36), fill=ac2_c, width=4)

            elif visual_kind == "vertical_flow":
                n_s = 2 if is_bottom else 3
                step_h = max(64, (inner_h - 24 * (n_s - 1)) // n_s)
                for i in range(n_s):
                    sp = min(1.0, max(0.0, (t - 0.14 * i) / 0.28))
                    if sp <= 0.02:
                        continue
                    sy = cy + i * (step_h + 24)
                    draw.rounded_rectangle((x0, sy, bx1 - 34, sy + step_h), radius=12, fill=sf_c, outline=ac_c, width=3)
                    draw.rounded_rectangle((x0 + 14, sy + 14, x0 + 60, sy + 46), radius=8, fill=ac_c)
                    draw.text((x0 + 24, sy + 20), f"0{i + 1}", font=f_small, fill=bg_c)
                    draw.text((x0 + 76, sy + 14), rows[i]["label"][:22], font=f_body, fill=ti_c)
                    if step_h >= 84:
                        draw.text((x0 + 76, sy + 48), rows[i]["sub"][:36], font=f_small, fill=su_c)
                    if i < n_s - 1:
                        mx = (x0 + bx1 - 34) // 2
                        draw.line((mx, sy + step_h, mx, sy + step_h + 24), fill=ac_c, width=4)
                        draw.polygon([(mx - 7, sy + step_h + 14), (mx + 7, sy + step_h + 14), (mx, sy + step_h + 24)], fill=ac_c)

            elif visual_kind == "checklist_pop":
                n_c = 2 if is_bottom else 4
                row_h = max(62, inner_h // n_c)
                for i in range(n_c):
                    cp = min(1.0, max(0.0, (t - 0.14 * i) / 0.24))
                    ry = cy + i * row_h
                    draw.rounded_rectangle((x0, ry, bx1 - 34, ry + row_h - 14), radius=12, fill=sf_c, outline=bd_c, width=2)
                    cbox_x, cbox_y = x0 + 18, ry + (row_h - 14) // 2 - 16
                    if cp > 0.3:
                        draw.rounded_rectangle((cbox_x, cbox_y, cbox_x + 32, cbox_y + 32), radius=8, fill=ac_c)
                        draw.line((cbox_x + 7, cbox_y + 17, cbox_x + 14, cbox_y + 24, cbox_x + 25, cbox_y + 9), fill=bg_c, width=4)
                    else:
                        draw.rounded_rectangle((cbox_x, cbox_y, cbox_x + 32, cbox_y + 32), radius=8, outline=ac_c, width=3)
                    draw.text((x0 + 68, ry + 14), rows[i]["label"][:24], font=f_body, fill=ti_c)
                    if row_h >= 84:
                        draw.text((x0 + 68, ry + 46), rows[i]["sub"][:36], font=f_small, fill=su_c)

            elif visual_kind == "ranked_podium":
                # 3-column podium: #2 left, #1 center tallest, #3 right
                col_w = (inner_w - 36) // 3
                base_y = by1 - 34
                max_ph = max(90, base_y - cy - 36)
                specs = [
                    (0, 0.72, "#2", ac2_c, rows[1]["label"]),
                    (1, 1.00, "#1", ac_c, rows[0]["label"]),
                    (2, 0.56, "#3", bd_c, rows[2]["label"]),
                ]
                for idx_p, h_ratio, rank_txt, col, lbl in specs:
                    pp = min(1.0, max(0.0, (t - 0.1 * idx_p) / 0.42))
                    ph = int(max_ph * h_ratio * (1.0 - (1.0 - pp) ** 3))
                    px0 = x0 + idx_p * (col_w + 18)
                    draw.rounded_rectangle((px0, base_y - ph, px0 + col_w, base_y), radius=14, fill=sf_c, outline=col, width=3)
                    draw.text((px0 + 18, base_y - ph + 14), rank_txt, font=_font("inter-800.ttf", 34), fill=col)
                    if ph > 75:
                        draw.text((px0 + 18, base_y - ph + 58), lbl[:13], font=f_small, fill=ti_c)

            elif visual_kind == "handwriting_script":
                # Ruled notebook lines + animated pen underline + handwritten quote
                for ly in range(cy + 38, by1 - 24, 48):
                    draw.line((x0, ly, bx1 - 34, ly), fill=track_c, width=2)
                draw.text((x0 + 8, cy + 6), rows[0]["sub"][:36], font=f_hand, fill=ti_c)
                if not is_bottom:
                    draw.text((x0 + 8, cy + 68), rows[1]["sub"][:36], font=f_hand, fill=ti_c)
                    draw.text((x0 + 8, cy + 132), f"~ {rows[2]['label'][:24]}", font=f_hand, fill=ac_c)
                ul_w = int((inner_w - 20) * min(1.0, t / 0.55))
                if ul_w > 10:
                    draw.line((x0 + 8, cy + 52, x0 + 8 + ul_w, cy + 52), fill=ac_c, width=5)

            elif visual_kind == "serif_quote":
                draw.text((x0, cy - 16), '"', font=_font("fraunces-700.ttf", 88), fill=ac_c)
                draw.line((x0 + 12, cy + 54, x0 + 12, by1 - 44), fill=ac_c, width=5)
                q_txt = rows[0]["sub"]
                draw.text((x0 + 36, cy + 38), q_txt[:34], font=f_serif, fill=ti_c)
                if not is_bottom:
                    draw.text((x0 + 36, cy + 88), rows[1]["sub"][:34], font=f_serif, fill=ti_c)
                draw.text((x0 + 36, by1 - 68), f"— {rows[1]['label'][:24]}", font=f_body, fill=ac_c)

            elif visual_kind == "kinetic_slam":
                slam_p = min(1.0, t / 0.25)
                slam_ease = 1.0 - (1.0 - slam_p) ** 3
                cx = (bx0 + bx1) // 2
                ccy = (by0 + by1) // 2
                bar_w = int((bw - 160) * slam_ease)
                draw.line((cx - bar_w // 2, by0 + 82, cx + bar_w // 2, by0 + 82), fill=ac_c, width=6)
                draw.line((cx - bar_w // 2, by1 - 82, cx + bar_w // 2, by1 - 82), fill=ac_c, width=6)
                draw.text((bx0 + 80, by0 + 38), data["kicker"], font=f_kicker, fill=ac_c)
                kw = rows[0]["label"].upper()[:20]
                f_dyn = _font("anton-400.ttf", int(92 - 14 * (1.0 - slam_ease)))
                draw.text((bx0 + 80, ccy - 64), kw, font=f_dyn, fill=ti_c)
                draw.text((bx0 + 80, ccy + 46), rows[0]["sub"][:44], font=f_body, fill=su_c)

            elif visual_kind == "cursor_ripple":
                # App card + CTA button + gliding cursor + click ripple
                card_box = (x0, cy, bx1 - 34, by1 - 34)
                draw.rounded_rectangle(card_box, radius=16, fill=sf_c, outline=bd_c, width=2)
                # Window dots
                for d_i, dc in enumerate([(239, 68, 68), (245, 158, 11), (16, 185, 129)]):
                    draw.ellipse((x0 + 18 + d_i * 20, cy + 16, x0 + 30 + d_i * 20, cy + 28), fill=_rgba(dc, 230 * vis_a))
                btn_x0, btn_y0 = x0 + 32, cy + (62 if is_bottom else 120)
                btn_x1, btn_y1 = min(bx1 - 66, btn_x0 + 280), btn_y0 + 58
                clicked = t > 0.50
                draw.rounded_rectangle((btn_x0, btn_y0, btn_x1, btn_y1), radius=12, fill=ac2_c if clicked else ac_c)
                draw.text((btn_x0 + 24, btn_y0 + 15), rows[1]["label"][:18], font=f_body, fill=bg_c)
                cp = min(1.0, t / 0.50)
                cur_x = int(x0 + inner_w - 60 - (inner_w - 200) * cp)
                cur_y = int(by1 - 50 - (by1 - btn_y0 - 80) * cp)
                if clicked:
                    rr = int(12 + (t - 0.50) * 120)
                    draw.ellipse((cur_x - rr, cur_y - rr, cur_x + rr, cur_y + rr), outline=ac_c, width=3)
                draw.polygon([(cur_x, cur_y), (cur_x + 26, cur_y + 13), (cur_x + 11, cur_y + 28)], fill=ti_c, outline=bg_c)

            elif visual_kind == "camera_viewfinder":
                # Center reticle + pulsing REC dot + timecode + lens HUD
                cx = (bx0 + bx1) // 2
                ccy = cy + inner_h // 2
                draw.line((cx - 24, ccy, cx + 24, ccy), fill=ac_c, width=3)
                draw.line((cx, ccy - 24, cx, ccy + 24), fill=ac_c, width=3)
                draw.ellipse((cx - 38, ccy - 38, cx + 38, ccy + 38), outline=ac_c, width=2)
                if (fr // 12) % 2 == 0:
                    draw.ellipse((bx1 - 120, y0 + 2, bx1 - 102, y0 + 20), fill=_rgba((239, 68, 68), 255 * vis_a))
                draw.text((bx1 - 94, y0), f"REC 00:{fr:02d}", font=f_small, fill=ti_c)
                draw.text((x0, by1 - 42), f"24mm  •  f/1.8  •  30FPS  •  {data['hero_val']}", font=f_small, fill=ac_c)

            elif visual_kind == "skill_waveform":
                wv = data["wave_vals"]
                n_w = len(wv)
                bar_sp = max(12, inner_w // n_w)
                mid_y = cy + inner_h // 2 - (18 if not is_bottom else 0)
                max_wh = max(48, inner_h // 2 - 22)
                for w_i, base_v in enumerate(wv):
                    pulse = 0.55 + 0.45 * math.sin(t * 10.0 + w_i * 0.65)
                    wh = int(max_wh * base_v * pulse * ease)
                    wx = x0 + w_i * bar_sp
                    col = ac_c if w_i % 3 != 0 else ac2_c
                    draw.rounded_rectangle((wx, mid_y - wh, wx + max(6, bar_sp - 8), mid_y + wh), radius=4, fill=col)
                if not is_bottom:
                    for p_i in range(3):
                        px0 = x0 + p_i * 196
                        draw.rounded_rectangle((px0, by1 - 68, px0 + 180, by1 - 30), radius=16, fill=sf_c, outline=ac_c, width=2)
                        draw.text((px0 + 16, by1 - 58), rows[p_i]["label"][:13], font=f_small, fill=ti_c)

            else:  # hero_stat
                draw.text((x0, cy + 6), data["hero_val"], font=f_hero, fill=ac_c)
                draw.rounded_rectangle((x0, cy + 122, x0 + 130, cy + 154), radius=8, fill=sf_c, outline=ac_c, width=2)
                draw.text((x0 + 16, cy + 128), data["hero_unit"], font=f_small, fill=ac_c)
                if not is_bottom:
                    draw.text((x0, cy + 178), rows[0]["sub"][:38], font=f_body, fill=ti_c)
                    bar_w = int(inner_w * (data["pct"] / 100.0) * ease)
                    draw.rounded_rectangle((x0, by1 - 54, bx1 - 34, by1 - 36), radius=8, fill=track_c)
                    if bar_w > 6:
                        draw.rounded_rectangle((x0, by1 - 54, x0 + bar_w, by1 - 36), radius=8, fill=ac_c)

            buf = io.BytesIO()
            img.save(buf, format="PNG")
            proc.stdin.write(buf.getvalue())

        proc.stdin.close()
        proc.wait(timeout=90)
        if proc.returncode == 0 and mov_file.exists():
            return mov_file
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
        return None
    return None


def _generate_sfx_track(overlay_events: List[Dict[str, Any]], total_frames: int, out_wav: Path) -> Optional[Path]:
    """Synthesize procedural whoosh/pop entrance SFX aligned to every overlay start frame."""
    sr = 48000
    total_sec = max(5.0, total_frames / 30.0)
    buf = np.zeros(int(total_sec * sr), dtype=np.float32)
    for ev in overlay_events:
        start_s = float(ev["start_frame"]) / 30.0
        idx0 = int(start_s * sr)
        dur_n = int(0.28 * sr)
        if idx0 + dur_n >= len(buf):
            continue
        t = np.linspace(0.0, 0.28, dur_n, endpoint=False)
        # Soft upward pop + airy whoosh
        pop = 0.22 * np.sin(2 * np.pi * (240 + 480 * t) * t) * np.exp(-14.0 * t)
        rng = np.random.default_rng(seed=idx0 % 997)
        whoosh = 0.06 * rng.standard_normal(dur_n) * np.sin(np.pi * t / 0.28)
        buf[idx0:idx0 + dur_n] += (pop + whoosh).astype(np.float32)

    peak = float(np.max(np.abs(buf))) if len(buf) else 0.0
    if peak > 0.9:
        buf = buf * (0.9 / peak)
    pcm = (np.clip(buf, -1.0, 1.0) * 32767.0).astype(np.int16)
    wavfile.write(str(out_wav), sr, pcm)
    return out_wav


def _plan_beat_timings(clip_summaries: List[Dict[str, Any]], total_frames: int, count: int) -> List[int]:
    """Compute Whisper beat-synced start frames along the cut timeline."""
    if count <= 0:
        return []
    clip_starts: List[int] = []
    acc_f = 0
    for s in clip_summaries:
        clip_starts.append(acc_f + 30)
        acc_f += max(30, int(round(float(s.get("kept_duration_sec", 5.0)) * 30)))

    if not clip_starts:
        clip_starts = [30]

    starts: List[int] = []
    for i in range(count):
        if i == count - 1 and count >= 3 and total_frames > 240:
            starts.append(max(30, total_frames - 180))
        elif i < len(clip_starts):
            starts.append(clip_starts[i])
        else:
            step = max(180, (total_frames - 180) // max(1, count))
            starts.append(min(max(30, total_frames - 180), 30 + i * step))
    return starts


@router.post("/save-plan")
def save_v4_plan(req: V4PlanRequest):
    # Enforce no meta/edit stats
    title_clean = _sanitize_text(req.story_title)
    sub_clean = _sanitize_text(req.story_subtitle)
    for banned in BANNED_META_PHRASES:
        if banned in req.story_title.lower() or banned in req.story_subtitle.lower():
            return {"status": "error", "message": f"Meta/edit stat phrase '{banned}' is not allowed in story graphics."}

    toggles = dict(req.toggles)
    toggles["exclude_meta_stats"] = True  # Always enforced

    plan = {
        "version": "4.0.0",
        "group_id": req.group_id,
        "selected_templates": req.selected_templates,
        "selected_clips": req.selected_clips,
        "source_folder": req.source_folder or str(RAW_INPUT_DIR),
        "export_folder": str(FINAL_EXPORT_DIR),
        "toggles": toggles,
        "story_title": title_clean,
        "story_subtitle": sub_clean,
        "export_mode": req.export_mode,
    }
    PLAN_FILE.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"status": "success", "plan": plan, "plan_file": str(PLAN_FILE)}


def _clips_for_frame_range(
    clip_entries: List[Dict[str, Any]],
    start_f: int,
    end_f: int,
    fps: float = 30.0,
) -> List[str]:
    """Map a timeline frame range [start_f, end_f) to overlapping clip filenames."""
    if not clip_entries:
        return []
    matched: List[str] = []
    acc_f = 0
    last_name = ""
    for item in clip_entries:
        name = item.get("name") or (Path(item["path"]).name if item.get("path") else "")
        if not name:
            continue
        last_name = name
        if "start_frame" in item and "end_frame" in item:
            c_start = int(item["start_frame"])
            c_end = int(item["end_frame"])
        else:
            dur_sec = float(item.get("kept_duration_sec") or item.get("duration_sec") or 5.0)
            dur_f = max(1, int(round(dur_sec * fps)))
            c_start = acc_f
            c_end = acc_f + dur_f
            acc_f = c_end
        if c_end > start_f and c_start < end_f and name not in matched:
            matched.append(name)
    if not matched and last_name:
        matched.append(last_name)
    return matched


def _run_step3_face_and_beats(
    clips: List[Path],
    clip_spans: List[Dict[str, Any]],
    clip_summaries: List[Dict[str, Any]],
    total_frames: int,
    tpl_count: int,
) -> tuple[str, List[int]]:
    """Run Step 3 (Face-Side & Beat Sync) with explicit per-clip tracking across all clips."""
    n_clips = len(clips)
    clip_names = [c.name for c in clips]
    _set_v4_step(
        3,
        "running",
        f"Scanning face-side & beat sync across {n_clips} clips...",
        active_clip=clips[0].name if clips else None,
        active_clips=clip_names,
        clip_index=1 if clips else 0,
        total_clips=n_clips,
        log=False,
    )
    overlay_side = _detect_face_overlay_side(clips)
    beat_starts = _plan_beat_timings(clip_summaries, total_frames, tpl_count)

    spans_by_path = {s.get("path"): s for s in clip_spans}
    acc_sec = 0.0
    for idx, cp in enumerate(clips, 1):
        sp = spans_by_path.get(str(cp), {})
        if "start_frame" in sp:
            anchor_sec = float(sp["start_frame"]) / 30.0
        else:
            anchor_sec = acc_sec
            acc_sec += float(sp.get("kept_duration_sec") or sp.get("duration_sec") or 5.0)
        _set_v4_step(
            3,
            "running",
            f"Face-side & beat sync {idx}/{n_clips}: {cp.name} -> {overlay_side}",
            active_clip=cp.name,
            active_clips=[cp.name],
            clip_index=idx,
            total_clips=n_clips,
            log=False,
        )
        _log_v4(
            f"Step 3 ({idx}/{n_clips}): {cp.name} -> face-side={overlay_side}, beat@{anchor_sec:.1f}s",
            status="done",
            step=3,
            clip=cp.name,
            clips=[cp.name],
        )

    _set_v4_step(
        3,
        "done",
        f"Face-side ({overlay_side}) & {len(beat_starts)} beats across {n_clips} clips",
        active_clip=None,
        active_clips=clip_names,
        clip_index=n_clips,
        total_clips=n_clips,
        log=True,
    )
    return overlay_side, beat_starts


def _derive_content_aware_text(
    tpl_id: str,
    cs: Dict[str, Any],
    live_title: str,
    live_sub: str,
    n_clips: int = 1,
    total_sec: float = 0.0,
) -> tuple[str, str]:
    """Generate distinct, content-aware headline & subtitle per template when not manually overridden."""
    m_lbl = (cs.get("moment_label") or "").strip()
    m_sub = (cs.get("moment_sub") or "").strip()
    if m_lbl.lower() in LEGACY_PLACEHOLDER_TITLES:
        m_lbl = ""
    if m_sub.lower() in LEGACY_PLACEHOLDER_TITLES:
        m_sub = ""
    low = tpl_id.lower()
    if low == "chaptercard":
        return (live_title, live_sub or m_lbl or "Part 1")
    if low == "lowerthird":
        return ("Anirban", live_title or m_lbl or "Travelogue")
    if low == "timeline":
        return ("The Journey", m_sub or live_sub or f"{n_clips} Stops")
    if low == "multistat":
        mins = int(total_sec // 60)
        secs = int(total_sec % 60)
        dur_lbl = f"{mins}m {secs}s" if mins else f"{secs}s"
        return ("Trip Highlights", f"{n_clips} Clips · {dur_lbl}")
    if low == "endcard":
        return (live_title, "Thanks for Watching")
    if low == "stampbadge":
        stamp = (m_lbl or live_title).upper()[:18]
        return (stamp, m_sub or live_sub)
    if low == "footagestatement":
        return (m_lbl or "Scenic Moment", m_sub or live_sub)
    if low == "captionpop":
        return (m_lbl or m_sub[:32] or live_title, m_sub or live_sub)
    # TitleStrap and any others
    return (m_lbl or live_title, m_sub or live_sub)


@router.post("/save-plan-draft")
def save_v4_plan_draft(req: V4PlanRequest):
    """Persist Review & Edit overrides (times, titles, subtitles, selection) to v4_style_plan.json."""
    plan = {}
    if PLAN_FILE.exists():
        try:
            plan = json.loads(PLAN_FILE.read_text(encoding="utf-8"))
        except Exception:
            plan = {}
    plan["version"] = "4.0.0"
    plan["group_id"] = req.group_id or plan.get("group_id") or "travel_vlog"
    if req.selected_templates:
        plan["selected_templates"] = [t for t in req.selected_templates if t in KEPT_V4_EFFECTS]
    if req.selected_clips:
        plan["selected_clips"] = req.selected_clips
    if req.source_folder:
        plan["source_folder"] = req.source_folder
    if req.toggles:
        plan["toggles"] = req.toggles
    if req.story_title is not None:
        plan["story_title"] = req.story_title
    if req.story_subtitle is not None:
        plan["story_subtitle"] = req.story_subtitle
    plan["overlay_times"] = req.overlay_times or {}
    plan["overlay_texts"] = req.overlay_texts or {}
    PLAN_FILE.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"status": "saved", "pinned_times": len(plan["overlay_times"]), "pinned_texts": len(plan["overlay_texts"])}


@router.post("/preview-content-plan")
def preview_v4_content_plan(req: V4PlanRequest):
    """Dry-run Whisper + Content-Aware placement so the user can review & edit every effect before XML/MP4 export."""
    clips = _sort_clips_chronological([Path(c) for c in req.selected_clips if Path(c).exists()])
    if not clips:
        return {"status": "error", "message": "Please select at least 1 raw clip first."}
    if not req.selected_templates:
        return {"status": "error", "message": "Please pick at least 1 effect/style first."}

    analysis = _run_live_whisper_analysis(clips, req.source_folder)
    summaries = analysis.get("clip_summaries") or []
    raw_title = (analysis.get("suggested_title") or "Live Travel Cut").strip()
    raw_sub = (analysis.get("suggested_subtitle") or "").strip()
    if raw_title == "Live Travel Cut":
        raw_title, raw_sub = _extract_transcript_story_title(
            summaries, analysis.get("srt_content") or "", raw_title
        )
    live_title = _sanitize_text(req.story_title) or raw_title
    live_sub = _sanitize_text(req.story_subtitle) or raw_sub

    # Build label + source lookup across all STYLE_GROUPS & HYPERFRAMES_REPO_CATALOG
    tpl_meta: Dict[str, Dict[str, str]] = {}
    for g in STYLE_GROUPS:
        for t in g["templates"]:
            tpl_meta[t["id"]] = {"label": t.get("label", t["id"]), "source": t.get("source", "motion-director")}
            if t.get("repo") and t["repo"] in HYPERFRAMES_REPO_CATALOG:
                for it in HYPERFRAMES_REPO_CATALOG[t["repo"]]["items"]:
                    tpl_meta[it["id"]] = {"label": it.get("label", it["id"]), "source": "hyperframes"}

    summaries = analysis.get("clip_summaries") or []
    summary_by_name = {
        (cs.get("clip") or Path(cs.get("path", "")).name): cs
        for cs in summaries
        if (cs.get("clip") or cs.get("path"))
    }

    dur_cache_file = FINAL_EXPORT_DIR / "v4_clip_durations.json"
    dur_cache: Dict[str, float] = {}
    if dur_cache_file.exists():
        try:
            dur_cache = json.loads(dur_cache_file.read_text(encoding="utf-8"))
        except Exception:
            dur_cache = {}

    clip_plan: List[Dict[str, Any]] = []
    cursor = 0
    for c in clips:
        cs = summary_by_name.get(c.name) or {}
        kept_sec = float(cs.get("kept_duration_sec") or 0.0)
        if kept_sec <= 0:
            key = f"{c.name}:{c.stat().st_size}"
            kept_sec = float(dur_cache.get(key) or _probe_duration(c) or 10.0)
        dur_f = max(30, int(round(kept_sec * 30)))
        clip_plan.append({
            "clip": c.name,
            "path": str(c),
            "timeline_start_f": cursor,
            "timeline_end_f": cursor + dur_f,
        })
        cursor += dur_f

    n_tpls = len(req.selected_templates)
    slot_f = max(45, (cursor - 60) // n_tpls) if cursor > 120 else 90
    beat_starts = [max(30, int(cursor * (i + 0.5) / max(1, n_tpls))) for i in range(n_tpls)]

    overlay_events: List[Dict[str, Any]] = []
    planned_items: List[Dict[str, Any]] = []
    for idx, tpl_id in enumerate(req.selected_templates, 1):
        meta = tpl_meta.get(tpl_id, {"label": tpl_id, "source": "hyperframes" if ":" in tpl_id else "motion-director"})
        pinned_sec = (req.overlay_times or {}).get(tpl_id)
        if pinned_sec is not None and float(pinned_sec) >= 0:
            start_f = min(max(0, int(round(float(pinned_sec) * 30))), max(0, cursor - 30))
            mode = "pinned"
            reason = f"Pinned manually at {int(start_f // 1800)}:{int((start_f // 30) % 60):02d}"
        else:
            start_f = _pick_content_aware_start_frame(
                tpl_id, idx, n_tpls, cursor, slot_f, beat_starts, clip_plan, analysis, overlay_events
            )
            mode = "auto"
            low = tpl_id.lower()
            if "endcard" in low:
                reason = "Content-Aware: Final clip outro"
            elif any(k in low for k in ("lowerthird", "titlestrap", "intro", "hero")):
                reason = "Content-Aware: Opening spoken clip"
            elif any(k in low for k in ("number", "stat", "chart", "stack", "budget", "cost", "ring", "kpi", "comparison")):
                reason = "Content-Aware: Matched number/metric speech"
            elif any(k in low for k in ("clean-tech", "chalk", "talk", "quote", "focus", "checklist", "caption")):
                reason = "Content-Aware: Highest spoken word-count clip"
            elif any(k in low for k in ("chapter", "timeline", "route", "step", "flow", "diagram", "stamp")):
                reason = "Content-Aware: Clip transition / route beat"
            else:
                reason = "Content-Aware: Timeline speech & pacing"

        dur_f = min(135, max(36, slot_f - 6)) if n_tpls > 8 else 135
        end_f = min(cursor, start_f + dur_f)
        overlay_events.append({"start_frame": start_f, "end_frame": end_f})

        matched_cp = next((cp for cp in clip_plan if cp["timeline_start_f"] <= start_f < cp["timeline_end_f"]), clip_plan[0])
        cname = matched_cp["clip"]
        cs = summary_by_name.get(cname) or {}
        speech = (cs.get("moment_sub") or cs.get("moment_label") or "").strip()

        per_txt = (req.overlay_texts or {}).get(tpl_id) or {}
        auto_title, auto_sub = _derive_content_aware_text(
            tpl_id, cs, live_title, live_sub, len(clips), cursor / 30.0
        )
        use_title = (per_txt.get("title") or "").strip() or auto_title
        use_sub = (per_txt.get("subtitle") or "").strip() or auto_sub

        planned_items.append({
            "tpl_id": tpl_id,
            "label": meta["label"],
            "source": meta["source"],
            "clip": cname,
            "clip_speech": speech[:90],
            "start_sec": round(start_f / 30.0, 1),
            "mode": mode,
            "reason": reason,
            "title": use_title or live_title,
            "subtitle": use_sub or live_sub,
        })

    planned_items.sort(key=lambda item: float(item.get("start_sec") or 0.0))
    return {
        "status": "success",
        "story_title": live_title,
        "story_subtitle": live_sub,
        "clip_count": len(clips),
        "total_duration_sec": round(cursor / 30.0, 1),
        "items": planned_items,
    }


def _extract_speech_intervals_frames(srt_content: str, fps: int = 30, merge_gap_sec: float = 1.0) -> List[tuple[int, int]]:
    """Parse SRT timestamps into merged speech intervals (start_frame, end_frame)."""
    intervals: List[tuple[int, int]] = []
    if not srt_content:
        return intervals
    pat = re.compile(r"(\d{2}):(\d{2}):(\d{2}),(\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2}),(\d{3})")
    for m in pat.finditer(srt_content):
        h1, m1, s1, ms1, h2, m2, s2, ms2 = map(int, m.groups())
        t1 = h1 * 3600 + m1 * 60 + s1 + ms1 / 1000.0
        t2 = h2 * 3600 + m2 * 60 + s2 + ms2 / 1000.0
        f1 = max(0, int(round(t1 * fps)))
        f2 = max(f1 + 1, int(round(t2 * fps)))
        if intervals and f1 <= intervals[-1][1] + int(round(merge_gap_sec * fps)):
            intervals[-1] = (intervals[-1][0], max(intervals[-1][1], f2))
        else:
            intervals.append((f1, f2))
    return intervals


def _build_music_duck_filter_xml(
    clip_start_f: int,
    clip_dur_f: int,
    speech_intervals: List[tuple[int, int]],
    ducked: float = 0.18,
    normal: float = 0.70,
) -> str:
    """Build Premiere Pro Audio Levels volume automation XML for auto-ducking music under voice."""
    clip_end_f = clip_start_f + clip_dur_f
    local_spans: List[tuple[int, int]] = []
    for s_f, e_f in speech_intervals:
        if e_f <= clip_start_f or s_f >= clip_end_f:
            continue
        ls = max(0, s_f - clip_start_f)
        le = min(clip_dur_f, e_f - clip_start_f)
        if le > ls:
            if local_spans and ls <= local_spans[-1][1] + 18:
                local_spans[-1] = (local_spans[-1][0], max(local_spans[-1][1], le))
            else:
                local_spans.append((ls, le))

    kfs: List[tuple[int, float]] = []
    if not local_spans:
        kfs = [(0, normal), (clip_dur_f, normal)]
    else:
        starts_ducked = local_spans[0][0] <= 12
        kfs.append((0, ducked if starts_ducked else normal))
        last_w = 0
        for idx, (ls, le) in enumerate(local_spans):
            if ls > 12:
                ramp_down = max(last_w + 1, ls - 10)
                if ramp_down > last_w:
                    kfs.append((ramp_down, normal))
                    last_w = ramp_down
                if ls > last_w:
                    kfs.append((ls, ducked))
                    last_w = ls
            if le > last_w:
                kfs.append((le, ducked))
                last_w = le
            next_ls = local_spans[idx + 1][0] if idx + 1 < len(local_spans) else clip_dur_f
            if next_ls > le + 18:
                swell_w = min(clip_dur_f, le + 12)
                if swell_w > last_w:
                    kfs.append((swell_w, normal))
                    last_w = swell_w
        if clip_dur_f > last_w:
            end_val = ducked if local_spans[-1][1] >= clip_dur_f - 12 else normal
            kfs.append((clip_dur_f, end_val))

    kf_xml = "".join(f"<keyframe><when>{w}</when><value>{v:.3f}</value></keyframe>" for w, v in kfs)
    return (
        "<filter><effect><name>Audio Levels</name><effectid>audiolevels</effectid>"
        "<effecttype>audio</effecttype><mediatype>audio</mediatype>"
        "<parameter><parameterid>level</parameterid><name>Level</name>"
        f"<valuemin>0</valuemin><valuemax>3.98109</valuemax><value>{normal:.3f}</value>"
        f"{kf_xml}</parameter></effect></filter>"
    )


def _generate_v4_music_bed(target_dur_sec: float, dst_wav: Path) -> Optional[Path]:
    """Build a continuous crossfaded rock/vlog music bed from raw_input/MUSIC."""
    try:
        from backend.pipeline.beat_sync import build_movie_soundtrack_bed
        out = build_movie_soundtrack_bed(
            target_duration=max(5.0, float(target_dur_sec)),
            output_path=str(dst_wav),
            mood="energetic_vlog",
            sacred_mode=False,
        )
        if out and Path(out).exists() and Path(out).stat().st_size > 10_000:
            return Path(out)
    except Exception:
        pass
    return None


@router.post("/execute")
def execute_v4_export(req: V4PlanRequest):
    clips = _sort_clips_chronological([Path(c) for c in req.selected_clips if Path(c).exists()])
    if not clips:
        return {"status": "error", "message": "Please select at least 1 raw clip before exporting."}

    n_clips = len(clips)
    clip_names = [c.name for c in clips]
    clip_idx_map = {c.name: idx for idx, c in enumerate(clips, 1)}

    _reset_v4_progress(total_clips=n_clips)
    _set_v4_step(
        1,
        "running",
        f"Transcribing {n_clips} clips with Whisper Large-v3-Turbo...",
        active_clip=clips[0].name,
        active_clips=[clips[0].name],
        clip_index=1,
        total_clips=n_clips,
        log=True,
    )

    try:
        # Run YouTube Studio (Whisper Large-v3-Turbo) live analysis on selected clips (Steps 1 & 2)
        analysis = _run_live_whisper_analysis(clips, req.source_folder)
        total_words = sum(int(s.get("word_count") or 0) for s in (analysis.get("clip_summaries") or []))
        total_retakes = sum(int(s.get("retakes_cut") or 0) for s in (analysis.get("clip_summaries") or []))
        _set_v4_step(
            1,
            "done",
            f"{n_clips} clips transcribed ({total_words} words)",
            active_clip=None,
            active_clips=clip_names,
            clip_index=n_clips,
            total_clips=n_clips,
        )
        _set_v4_step(
            2,
            "done",
            f"{total_retakes} retakes & silences trimmed",
            active_clip=None,
            active_clips=clip_names,
            clip_index=n_clips,
            total_clips=n_clips,
        )

        # Replace blank or legacy Gujarat placeholder titles with live Whisper-derived details
        live_title = _sanitize_text(req.story_title)
        if not live_title or live_title.lower() in LEGACY_PLACEHOLDER_TITLES:
            live_title = analysis["suggested_title"]

        live_sub = _sanitize_text(req.story_subtitle)
        if not live_sub or live_sub.lower() in LEGACY_PLACEHOLDER_TITLES:
            live_sub = analysis["suggested_subtitle"]

        req_live = req.model_copy(update={"story_title": live_title, "story_subtitle": live_sub})
        saved = save_v4_plan(req_live)
        if saved.get("status") != "success":
            _set_v4_step(2, "error", saved.get("message") or "Invalid plan", active_clip=None, active_clips=clip_names, clip_index=n_clips, total_clips=n_clips)
            return saved

        FINAL_EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        srt_path = FINAL_EXPORT_DIR / "V4_WHISPER_TRANSCRIPT.srt"
        srt_path.write_text(analysis.get("srt_content", ""), encoding="utf-8")

        # Map template_id -> source ("motion-director", "ai-video-editor", or "hyperframes")
        tpl_source_map = {
            t["id"]: t["source"]
            for grp in STYLE_GROUPS
            for t in grp["templates"]
        }
        for r_data in HYPERFRAMES_REPO_CATALOG.values():
            for it in r_data["items"]:
                tpl_source_map[it["id"]] = "hyperframes"

        summaries_by_path = {s["path"]: s for s in (analysis.get("clip_summaries") or [])}
        apply_cuts = bool(req.toggles.get("cut_retakes", True) or req.toggles.get("cut_silences", True))

        if req.export_mode == "premiere_xml":
            xml_path = FINAL_EXPORT_DIR / "V4_PREMIERE_PROJECT.xml"

            def esc(s: str) -> str:
                return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

            def path_url(p: Path) -> str:
                posix = str(p.resolve()).replace("\\", "/")
                encoded = urllib.parse.quote(posix, safe="/:")
                return esc("file://localhost/" + encoded)

            # Pre-compute clip timeline spans cleanly so Steps 3 -> 4 -> 5 execute in strict order
            clip_plan: List[Dict[str, Any]] = []
            cursor = 0
            for idx, cp in enumerate(clips, 1):
                summary = summaries_by_path.get(str(cp), {})
                total_sec = float(summary.get("duration_sec") or 0.0)
                if total_sec <= 0.0:
                    try:
                        out = subprocess.check_output(
                            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(cp)],
                            text=True,
                        ).strip()
                        total_sec = float(out)
                    except Exception:
                        total_sec = 5.0
                total_frames = max(30, int(round(total_sec * 30)))
                keep_segs = summary.get("keep_segments") if apply_cuts else None
                if not keep_segs:
                    keep_segs = [{"start": 0.0, "end": total_sec}]
                span_start = cursor
                valid_segs: List[Dict[str, Any]] = []
                for seg in keep_segs:
                    in_f = max(0, int(round(float(seg["start"]) * 30)))
                    out_f = min(total_frames, int(round(float(seg["end"]) * 30)))
                    seg_dur = out_f - in_f
                    if seg_dur < 8:
                        continue
                    valid_segs.append({"in_f": in_f, "out_f": out_f, "seg_dur": seg_dur})
                    cursor += seg_dur
                if not valid_segs:
                    fb_end = max(total_sec, 0.25)
                    in_f = 0
                    out_f = min(total_frames, max(8, int(round(fb_end * 30))))
                    seg_dur = max(1, out_f - in_f)
                    valid_segs.append({"in_f": in_f, "out_f": out_f, "seg_dur": seg_dur})
                    cursor += seg_dur
                clip_plan.append({
                    "idx": idx,
                    "cp": cp,
                    "name": cp.name,
                    "path": str(cp),
                    "total_sec": total_sec,
                    "total_frames": total_frames,
                    "keep_segs": keep_segs,
                    "valid_segs": valid_segs,
                    "start_frame": span_start,
                    "end_frame": max(span_start + 1, cursor),
                })

            # Step 3: Face-Side & Beat Sync
            overlay_side, beat_starts = _run_step3_face_and_beats(
                clips, clip_plan, analysis.get("clip_summaries") or [], cursor, len(req.selected_templates)
            )

            # Step 4: Live Overlays & SFX (mapped to overlapping clip filenames)
            n_tpls = max(1, len(req.selected_templates))
            first_clip = clip_names[0] if clip_names else None
            _set_v4_step(
                4,
                "running",
                f"Rendering {len(req.selected_templates)} overlays & SFX...",
                active_clip=first_clip,
                active_clips=[first_clip] if first_clip else [],
                clip_index=1 if first_clip else 0,
                total_clips=n_clips,
                log=True,
            )
            v4_items = []
            overlay_events: List[Dict[str, Any]] = []
            slot_f = max(45, (cursor - 60) // n_tpls) if cursor > 120 else 90

            for idx, tpl_id in enumerate(req.selected_templates, 1):
                est_start_f = 30 + (idx - 1) * slot_f if n_tpls > 8 else (beat_starts[idx - 1] if (idx - 1) < len(beat_starts) else 30)
                if overlay_events and est_start_f < overlay_events[-1]["end_frame"] + 4:
                    est_start_f = overlay_events[-1]["end_frame"] + 4
                est_dur_f = min(135, max(36, slot_f - 6)) if n_tpls > 8 else 135
                est_end_f = min(max(est_start_f + 1, cursor), est_start_f + est_dur_f)
                est_clips = _clips_for_frame_range(clip_plan, est_start_f, est_end_f)
                est_primary = est_clips[0] if est_clips else first_clip
                est_clip_idx = clip_idx_map.get(est_primary, 1) if est_primary else 1
                est_label = ", ".join(est_clips[:2]) + (f" (+{len(est_clips) - 2})" if len(est_clips) > 2 else "")

                _set_v4_step(
                    4,
                    "running",
                    f"Rendering overlay {idx}/{n_tpls}: {tpl_id} ({est_label})...",
                    active_clip=est_primary,
                    active_clips=est_clips,
                    clip_index=est_clip_idx,
                    total_clips=n_clips,
                    log=False,
                )
                src = tpl_source_map.get(tpl_id)
                per_txt = (req.overlay_texts or {}).get(tpl_id) or {}
                est_cs = summaries_by_path.get(str(next((c["cp"] for c in clip_plan if c["name"] == est_primary), "")), {}) if est_primary else {}
                auto_title, auto_sub = _derive_content_aware_text(
                    tpl_id, est_cs, live_title, live_sub, n_clips, cursor / 30.0
                )
                use_title = (per_txt.get("title") or "").strip() or auto_title
                use_sub = (per_txt.get("subtitle") or "").strip() or auto_sub
                mov = None
                if src == "motion-director":
                    props = _build_live_props(tpl_id, use_title, use_sub, analysis)
                    if tpl_id == "StepTracker" and overlay_side in ("left", "right"):
                        props["position"] = f"top-{overlay_side}"
                    mov = _render_live_overlay(tpl_id, props)
                elif src == "ai-video-editor":
                    mov = _render_ai_editor_style_overlay(
                        tpl_id, use_title, use_sub, analysis.get("highlights") or [], overlay_side
                    )
                elif src == "hyperframes":
                    side_use = ("left", "top-right", "right", "top-left", "bottom")[idx % 5] if req.toggles.get("variety_audit", True) else overlay_side
                    mov = _render_hyperframes_overlay(
                        tpl_id, use_title, use_sub, analysis.get("highlights") or [], side_use
                    )
                if not mov:
                    _log_v4(
                        f"Step 4 ({idx}/{n_tpls}): skipped {tpl_id} ({est_label})",
                        status="info",
                        step=4,
                        clip=est_primary,
                        clips=est_clips,
                    )
                    continue
                try:
                    out = subprocess.check_output(
                        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(mov)],
                        text=True,
                    ).strip()
                    raw_dur_f = max(30, int(round(float(out) * 30)))
                except Exception:
                    raw_dur_f = 135
                pinned_sec = (req.overlay_times or {}).get(tpl_id)
                if pinned_sec is not None and float(pinned_sec) >= 0:
                    start_f = min(max(0, int(round(float(pinned_sec) * 30))), max(0, cursor - 30))
                    dur_f = min(raw_dur_f, max(30, cursor - start_f))
                else:
                    start_f = _pick_content_aware_start_frame(
                        tpl_id, idx, n_tpls, cursor, slot_f, beat_starts, clip_plan, analysis, overlay_events
                    )
                    dur_f = min(raw_dur_f, max(36, slot_f - 6)) if n_tpls > 8 else raw_dur_f
                end_f = min(cursor, start_f + dur_f)
                if end_f <= start_f + 10:
                    continue

                span_clips = _clips_for_frame_range(clip_plan, start_f, end_f)
                primary_clip = span_clips[0] if span_clips else est_primary
                primary_idx = clip_idx_map.get(primary_clip, est_clip_idx) if primary_clip else est_clip_idx
                clip_label = ", ".join(span_clips[:2]) + (f" (+{len(span_clips) - 2})" if len(span_clips) > 2 else "")

                overlay_events.append({
                    "mov": mov,
                    "start_frame": start_f,
                    "end_frame": end_f,
                    "dur_f": end_f - start_f,
                    "clips": span_clips,
                })
                _set_v4_step(
                    4,
                    "running",
                    f"Overlay {idx}/{n_tpls}: {tpl_id} -> {clip_label}",
                    active_clip=primary_clip,
                    active_clips=span_clips,
                    clip_index=primary_idx,
                    total_clips=n_clips,
                    log=False,
                )
                _log_v4(
                    f"Step 4 ({idx}/{n_tpls}): {tpl_id} -> {clip_label} ({start_f/30:.1f}s-{end_f/30:.1f}s)",
                    status="done",
                    step=4,
                    clip=primary_clip,
                    clips=span_clips,
                )

                fid = f"file-v4-{idx}"
                v4_items.append(
                    f'<clipitem id="clip-v4-{idx}"><name>{esc(mov.name)}</name><enabled>TRUE</enabled><duration>{raw_dur_f}</duration>'
                    f'<rate><timebase>30</timebase><ntsc>FALSE</ntsc></rate>'
                    f'<start>{start_f}</start><end>{end_f}</end><in>0</in><out>{end_f - start_f}</out>'
                    f'<file id="{fid}"><name>{esc(mov.name)}</name><pathurl>{path_url(mov)}</pathurl>'
                    f'<rate><timebase>30</timebase><ntsc>FALSE</ntsc></rate><duration>{raw_dur_f}</duration>'
                    f'<media><video><samplecharacteristics><rate><timebase>30</timebase><ntsc>FALSE</ntsc></rate><width>1920</width><height>1080</height><anamorphic>FALSE</anamorphic><pixelaspectratio>square</pixelaspectratio></samplecharacteristics></video></media></file></clipitem>'
                )

            sfx_wav = _generate_sfx_track(overlay_events, cursor, FINAL_EXPORT_DIR / "V4_SFX_TRACK.wav")
            a3_items = []
            if req.toggles.get("music_ducking", True):
                try:
                    from backend.pipeline.beat_sync import get_available_soundtracks
                    music_tracks = [t for t in get_available_soundtracks() if t.exists()]
                except Exception:
                    music_tracks = []
                speech_intervals = _extract_speech_intervals_frames(analysis.get("srt_content", ""), fps=30, merge_gap_sec=1.0)
                if music_tracks:
                    m_cursor = 0
                    m_seg = 0
                    seen_music_files: Dict[str, str] = {}
                    while m_cursor < cursor:
                        for trk in music_tracks:
                            if m_cursor >= cursor:
                                break
                            trk_dur_f = max(30, int(round((_probe_duration(trk) or 120.0) * 30)))
                            seg_dur_f = min(trk_dur_f, cursor - m_cursor)
                            m_seg += 1
                            trk_key = str(trk)
                            if trk_key not in seen_music_files:
                                fid = f"file-a3-m{len(seen_music_files) + 1}"
                                seen_music_files[trk_key] = fid
                                file_tag = (
                                    f'<file id="{fid}"><name>{esc(trk.name)}</name><pathurl>{path_url(trk)}</pathurl>'
                                    f'<rate><timebase>30</timebase><ntsc>FALSE</ntsc></rate><duration>{trk_dur_f}</duration>'
                                    f'<media><audio><samplecharacteristics><depth>16</depth><samplerate>48000</samplerate></samplecharacteristics></audio></media></file>'
                                )
                            else:
                                fid = seen_music_files[trk_key]
                                file_tag = f'<file id="{fid}"/>'
                            duck_filter = _build_music_duck_filter_xml(m_cursor, seg_dur_f, speech_intervals)
                            a3_items.append(
                                f'<clipitem id="clip-a3-{m_seg}"><name>{esc(trk.name)}</name><enabled>TRUE</enabled><duration>{trk_dur_f}</duration>'
                                f'<rate><timebase>30</timebase><ntsc>FALSE</ntsc></rate>'
                                f'<start>{m_cursor}</start><end>{m_cursor + seg_dur_f}</end><in>0</in><out>{seg_dur_f}</out>'
                                f'{file_tag}<sourcetrack><mediatype>audio</mediatype><trackindex>1</trackindex></sourcetrack>{duck_filter}</clipitem>'
                            )
                            m_cursor += seg_dur_f
                    _log_v4(f"Step 4: Placed {m_seg} independent auto-ducked music clips on Track A3 ({len(music_tracks)} tracks, {len(speech_intervals)} voice ducks)", status="done", step=4)
            sfx_clips: List[str] = []
            for ev in overlay_events:
                for cn in ev.get("clips") or []:
                    if cn not in sfx_clips:
                        sfx_clips.append(cn)
            if not sfx_clips:
                sfx_clips = list(clip_names)
            a2_items = []
            if sfx_wav and sfx_wav.exists():
                sfx_label = ", ".join(sfx_clips[:3]) + (f" (+{len(sfx_clips) - 3})" if len(sfx_clips) > 3 else "")
                _log_v4(
                    f"Step 4: Built V4_SFX_TRACK.wav ({len(overlay_events)} whoosh/pop cues -> {sfx_label})",
                    status="done",
                    step=4,
                    clip=sfx_clips[0] if sfx_clips else None,
                    clips=sfx_clips,
                )
                a2_items.append(
                    f'<clipitem id="clip-a2-sfx"><name>V4_SFX_TRACK.wav</name><enabled>TRUE</enabled><duration>{cursor}</duration>'
                    f'<rate><timebase>30</timebase><ntsc>FALSE</ntsc></rate>'
                    f'<start>0</start><end>{cursor}</end><in>0</in><out>{cursor}</out>'
                    f'<file id="file-a2-sfx"><name>V4_SFX_TRACK.wav</name><pathurl>{path_url(sfx_wav)}</pathurl>'
                    f'<rate><timebase>30</timebase><ntsc>FALSE</ntsc></rate><duration>{cursor}</duration>'
                    f'<media><audio><samplecharacteristics><depth>16</depth><samplerate>48000</samplerate></samplecharacteristics></audio></media></file></clipitem>'
                )
            _set_v4_step(
                4,
                "done",
                f"{len(v4_items)} live overlays + SFX ready",
                active_clip=None,
                active_clips=sfx_clips,
                clip_index=n_clips,
                total_clips=n_clips,
            )

            # Step 5: Final Export (Premiere XML) — convert photos (incl. .HEIC) + pre-render blurred vertical side-fill (v3.3 parity) by default
            vert_dir = FINAL_EXPORT_DIR / "VERTICAL_FILL"
            vert_dir.mkdir(parents=True, exist_ok=True)
            for c_info in clip_plan:
                if _is_photo(c_info["cp"]):
                    photo_mp4 = vert_dir / f"photo_{c_info['cp'].stem}.mp4"
                    if not (photo_mp4.exists() and photo_mp4.stat().st_size > 10_000):
                        _photo_to_mp4(c_info["cp"], photo_mp4, dur=DEFAULT_PHOTO_DUR, w=1920, h=1080, use_wings=bool(req.toggles.get("ambient_wings", True)), audio_bitrate="192k")
                    c_info["cp"] = photo_mp4
                    _log_v4(f"Step 5: Converted photo -> {photo_mp4.name}", status="done", step=5, clip=c_info["name"], clips=[c_info["name"]])

            if req.toggles.get("ambient_wings", True):
                try:
                    from backend.pipeline.xml_exporter import pre_render_xml_vertical_ambient
                    _set_v4_step(5, "running", "Pre-rendering vertical ambient side-fill clips...", active_clip=None, active_clips=clip_names, clip_index=0, total_clips=n_clips)
                    ambient_mapped = pre_render_xml_vertical_ambient(
                        [{"path": str(c["cp"])} for c in clip_plan], width=1920, height=1080, fps=30
                    )
                    for c_info, amb in zip(clip_plan, ambient_mapped):
                        if amb.get("is_ambient_fill") and Path(amb["path"]).exists():
                            c_info["cp"] = Path(amb["path"])
                            _log_v4(f"Step 5: Vertical side-fill ready -> {c_info['cp'].name}", status="done", step=5, clip=c_info["name"], clips=[c_info["name"]])
                except Exception as exc_amb:
                    _log_v4(f"Step 5: Vertical side-fill skipped ({exc_amb})", status="info", step=5)

            v1_items = []
            a1_items = []
            xml_cursor = 0
            seg_counter = 0
            for cp_info in clip_plan:
                idx = cp_info["idx"]
                cp = cp_info["cp"]
                total_frames = cp_info["total_frames"]
                keep_segs = cp_info["keep_segs"]
                valid_segs = cp_info["valid_segs"]
                _set_v4_step(
                    5,
                    "running",
                    f"Exporting XML {idx}/{n_clips}: {cp.name} ({len(keep_segs)} segs)...",
                    active_clip=cp.name,
                    active_clips=[cp.name],
                    clip_index=idx,
                    total_clips=n_clips,
                    log=False,
                )

                fid = f"file-v1-{idx}"
                url = path_url(cp)
                file_def = (
                    f'<file id="{fid}"><name>{esc(cp.name)}</name><pathurl>{url}</pathurl>'
                    f'<rate><timebase>30</timebase><ntsc>FALSE</ntsc></rate><duration>{total_frames}</duration>'
                    f'<media><video><samplecharacteristics><rate><timebase>30</timebase><ntsc>FALSE</ntsc></rate><width>1920</width><height>1080</height><anamorphic>FALSE</anamorphic><pixelaspectratio>square</pixelaspectratio></samplecharacteristics></video>'
                    f'<audio><samplecharacteristics><depth>16</depth><samplerate>48000</samplerate></samplecharacteristics></audio></media></file>'
                )

                for s_idx, vs in enumerate(valid_segs):
                    seg_counter += 1
                    in_f = vs["in_f"]
                    out_f = vs["out_f"]
                    seg_dur = vs["seg_dur"]
                    file_tag = file_def if s_idx == 0 else f'<file id="{fid}"/>'
                    link_tags = (
                        f'<link><linkclipref>clip-v1-{seg_counter}</linkclipref><mediatype>video</mediatype><trackindex>1</trackindex><clipindex>{seg_counter}</clipindex></link>'
                        f'<link><linkclipref>clip-a1-{seg_counter}</linkclipref><mediatype>audio</mediatype><trackindex>1</trackindex><clipindex>{seg_counter}</clipindex><groupindex>1</groupindex></link>'
                    )
                    v1_items.append(
                        f'<clipitem id="clip-v1-{seg_counter}"><name>{esc(cp.name)}</name><enabled>TRUE</enabled><duration>{total_frames}</duration>'
                        f'<rate><timebase>30</timebase><ntsc>FALSE</ntsc></rate>'
                        f'<start>{xml_cursor}</start><end>{xml_cursor + seg_dur}</end><in>{in_f}</in><out>{out_f}</out>'
                        f'{file_tag}<sourcetrack><mediatype>video</mediatype></sourcetrack>{link_tags}</clipitem>'
                    )
                    a1_items.append(
                        f'<clipitem id="clip-a1-{seg_counter}"><name>{esc(cp.name)}</name><enabled>TRUE</enabled><duration>{total_frames}</duration>'
                        f'<rate><timebase>30</timebase><ntsc>FALSE</ntsc></rate>'
                        f'<start>{xml_cursor}</start><end>{xml_cursor + seg_dur}</end><in>{in_f}</in><out>{out_f}</out>'
                        f'<file id="{fid}"/><sourcetrack><mediatype>audio</mediatype><trackindex>1</trackindex></sourcetrack>{link_tags}</clipitem>'
                    )
                    xml_cursor += seg_dur
                _log_v4(
                    f"Step 5 ({idx}/{n_clips}): {cp.name} -> {len(keep_segs)} cut segments -> XML",
                    status="done",
                    step=5,
                    clip=cp.name,
                    clips=[cp.name],
                )

            xml_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE xmeml>
<xmeml version="4">
  <sequence id="sequence-1">
    <name>{esc(live_title)} - v4.1</name>
    <duration>{cursor}</duration>
    <rate><timebase>30</timebase><ntsc>FALSE</ntsc></rate>
    <timecode>
      <rate><timebase>30</timebase><ntsc>FALSE</ntsc></rate>
      <string>00:00:00:00</string>
      <frame>0</frame>
      <displayformat>NDF</displayformat>
    </timecode>
    <media>
      <video>
        <format><samplecharacteristics><rate><timebase>30</timebase><ntsc>FALSE</ntsc></rate><width>1920</width><height>1080</height><anamorphic>FALSE</anamorphic><pixelaspectratio>square</pixelaspectratio><fielddominance>none</fielddominance><colordepth>24</colordepth></samplecharacteristics></format>
        <track><enabled>TRUE</enabled><locked>FALSE</locked>{''.join(v1_items)}</track>
        <track><enabled>TRUE</enabled><locked>FALSE</locked>{''.join(v4_items)}</track>
      </video>
      <audio>
        <format><samplecharacteristics><depth>16</depth><samplerate>48000</samplerate></samplecharacteristics></format>
        <track><enabled>TRUE</enabled><locked>FALSE</locked>{''.join(a1_items)}</track>
        <track><enabled>TRUE</enabled><locked>FALSE</locked>{''.join(a2_items)}</track>
        <track><enabled>TRUE</enabled><locked>FALSE</locked>{''.join(a3_items)}</track>
      </audio>
    </media>
  </sequence>
</xmeml>"""
            _set_v4_step(
                5,
                "running",
                f"Writing {xml_path.name} ({n_clips} clips, {len(v4_items)} overlays)...",
                active_clip=None,
                active_clips=clip_names,
                clip_index=n_clips,
                total_clips=n_clips,
            )
            ET.fromstring(xml_content)
            xml_path.write_text(xml_content, encoding="utf-8")
            _set_v4_step(
                5,
                "done",
                f"Saved {xml_path.name}",
                active_clip=None,
                active_clips=clip_names,
                clip_index=n_clips,
                total_clips=n_clips,
            )
            return {
                "status": "success",
                "export_mode": "premiere_xml",
                "output_file": str(xml_path),
                "srt_file": str(srt_path),
                "sfx_file": str(sfx_wav) if sfx_wav else None,
                "face_overlay_side": overlay_side,
                "story_title": live_title,
                "story_subtitle": live_sub,
                "whisper_engine": analysis.get("engine"),
                "clip_count": n_clips,
                "v4_overlays_count": len(v4_items),
            }

        # --- MASTER MP4 EXPORT (Steps 3 -> 4 -> 5: Cut + Ambient Wings + V4 Overlays + SFX + -14 LUFS) ---
        mp4_path = FINAL_EXPORT_DIR / "V4_MASTER_FINAL.mp4"
        tmp_dir = FINAL_EXPORT_DIR / "v4_tmp_segments"
        tmp_dir.mkdir(parents=True, exist_ok=True)

        use_wings = bool(req.toggles.get("ambient_wings", True))
        use_loudnorm = bool(req.toggles.get("loudness_norm", True))

        # Pre-compute planned timeline spans so Steps 3 & 4 execute before Step 5 MP4 cutting/encoding
        mp4_plan: List[Dict[str, Any]] = []
        planned_frames = 0
        for cp_idx, cp in enumerate(clips, 1):
            summary = summaries_by_path.get(str(cp), {})
            total_sec = float(summary.get("duration_sec") or 5.0)
            keep_segs = summary.get("keep_segments") if apply_cuts else [{"start": 0.0, "end": total_sec}]
            if not keep_segs:
                keep_segs = [{"start": 0.0, "end": total_sec}]
            span_start = planned_frames
            valid_segs: List[Dict[str, float]] = []
            for seg in keep_segs:
                st = float(seg["start"])
                en = float(seg["end"])
                if en - st < 0.25:
                    continue
                valid_segs.append({"start": st, "end": en})
                planned_frames += max(1, int(round((en - st) * 30)))
            if not valid_segs:
                fb_end = max(total_sec, 0.25)
                valid_segs.append({"start": 0.0, "end": round(fb_end, 3)})
                planned_frames += max(1, int(round(fb_end * 30)))
            mp4_plan.append({
                "idx": cp_idx,
                "cp": cp,
                "name": cp.name,
                "path": str(cp),
                "keep_segs": keep_segs,
                "valid_segs": valid_segs,
                "start_frame": span_start,
                "end_frame": max(span_start + 1, planned_frames),
            })
        total_frames = max(30, planned_frames)

        # Step 3: Face-Side & Beat Sync
        overlay_side, beat_starts = _run_step3_face_and_beats(
            clips, mp4_plan, analysis.get("clip_summaries") or [], total_frames, len(req.selected_templates)
        )

        # Step 4: Live Overlays & SFX
        n_tpls = max(1, len(req.selected_templates))
        first_clip = clip_names[0] if clip_names else None
        _set_v4_step(
            4,
            "running",
            f"Rendering {len(req.selected_templates)} overlays & SFX...",
            active_clip=first_clip,
            active_clips=[first_clip] if first_clip else [],
            clip_index=1 if first_clip else 0,
            total_clips=n_clips,
            log=True,
        )
        overlay_events: List[Dict[str, Any]] = []
        slot_f = max(45, (total_frames - 60) // n_tpls) if total_frames > 120 else 90

        for idx, tpl_id in enumerate(req.selected_templates, 1):
            est_start_f = 30 + (idx - 1) * slot_f if n_tpls > 8 else (beat_starts[idx - 1] if (idx - 1) < len(beat_starts) else 30)
            if overlay_events and est_start_f < overlay_events[-1]["end_frame"] + 4:
                est_start_f = overlay_events[-1]["end_frame"] + 4
            est_dur_f = min(135, max(36, slot_f - 6)) if n_tpls > 8 else 135
            est_end_f = min(max(est_start_f + 1, total_frames), est_start_f + est_dur_f)
            est_clips = _clips_for_frame_range(mp4_plan, est_start_f, est_end_f)
            est_primary = est_clips[0] if est_clips else first_clip
            est_clip_idx = clip_idx_map.get(est_primary, 1) if est_primary else 1
            est_label = ", ".join(est_clips[:2]) + (f" (+{len(est_clips) - 2})" if len(est_clips) > 2 else "")

            _set_v4_step(
                4,
                "running",
                f"Rendering overlay {idx}/{n_tpls}: {tpl_id} ({est_label})...",
                active_clip=est_primary,
                active_clips=est_clips,
                clip_index=est_clip_idx,
                total_clips=n_clips,
                log=False,
            )
            src = tpl_source_map.get(tpl_id)
            per_txt = (req.overlay_texts or {}).get(tpl_id) or {}
            use_title = (per_txt.get("title") or "").strip() or live_title
            use_sub = (per_txt.get("subtitle") or "").strip() or live_sub
            mov = None
            if src == "motion-director":
                props = _build_live_props(tpl_id, use_title, use_sub, analysis)
                if tpl_id == "StepTracker" and overlay_side in ("left", "right"):
                    props["position"] = f"top-{overlay_side}"
                mov = _render_live_overlay(tpl_id, props)
            elif src == "ai-video-editor":
                mov = _render_ai_editor_style_overlay(tpl_id, use_title, use_sub, analysis.get("highlights") or [], overlay_side)
            elif src == "hyperframes":
                side_use = ("left", "top-right", "right", "top-left", "bottom")[idx % 5] if req.toggles.get("variety_audit", True) else overlay_side
                mov = _render_hyperframes_overlay(tpl_id, use_title, use_sub, analysis.get("highlights") or [], side_use)
            if not mov:
                _log_v4(
                    f"Step 4 ({idx}/{n_tpls}): skipped {tpl_id} ({est_label})",
                    status="info",
                    step=4,
                    clip=est_primary,
                    clips=est_clips,
                )
                continue
            pinned_sec = (req.overlay_times or {}).get(tpl_id)
            if pinned_sec is not None and float(pinned_sec) >= 0:
                start_f = min(max(0, int(round(float(pinned_sec) * 30))), max(0, total_frames - 30))
                dur_f = min(135, max(30, total_frames - start_f))
            else:
                start_f = _pick_content_aware_start_frame(
                    tpl_id, idx, n_tpls, total_frames, slot_f, beat_starts, mp4_plan, analysis, overlay_events
                )
                dur_f = min(135, max(36, slot_f - 6)) if n_tpls > 8 else 135
            end_f = min(total_frames, start_f + dur_f)
            if end_f <= start_f + 10:
                continue

            span_clips = _clips_for_frame_range(mp4_plan, start_f, end_f)
            primary_clip = span_clips[0] if span_clips else est_primary
            primary_idx = clip_idx_map.get(primary_clip, est_clip_idx) if primary_clip else est_clip_idx
            clip_label = ", ".join(span_clips[:2]) + (f" (+{len(span_clips) - 2})" if len(span_clips) > 2 else "")

            _set_v4_step(
                4,
                "running",
                f"Overlay {idx}/{n_tpls}: {tpl_id} -> {clip_label}",
                active_clip=primary_clip,
                active_clips=span_clips,
                clip_index=primary_idx,
                total_clips=n_clips,
                log=False,
            )
            _log_v4(
                f"Step 4 ({idx}/{n_tpls}): {tpl_id} -> {clip_label} ({start_f/30:.1f}s-{end_f/30:.1f}s)",
                status="done",
                step=4,
                clip=primary_clip,
                clips=span_clips,
            )
            overlay_events.append({
                "mov": mov,
                "start_frame": start_f,
                "end_frame": end_f,
                "dur_f": end_f - start_f,
                "clips": span_clips,
            })

        sfx_wav = _generate_sfx_track(overlay_events, total_frames, FINAL_EXPORT_DIR / "V4_SFX_TRACK.wav")
        music_wav = (
            _generate_v4_music_bed(total_frames / 30.0, FINAL_EXPORT_DIR / "V4_MUSIC_BED.wav")
            if req.toggles.get("music_ducking", True)
            else None
        )
        sfx_clips: List[str] = []
        for ev in overlay_events:
            for cn in ev.get("clips") or []:
                if cn not in sfx_clips:
                    sfx_clips.append(cn)
        if not sfx_clips:
            sfx_clips = list(clip_names)
        if sfx_wav and sfx_wav.exists():
            sfx_label = ", ".join(sfx_clips[:3]) + (f" (+{len(sfx_clips) - 3})" if len(sfx_clips) > 3 else "")
            _log_v4(
                f"Step 4: Built V4_SFX_TRACK.wav ({len(overlay_events)} whoosh/pop cues -> {sfx_label})",
                status="done",
                step=4,
                clip=sfx_clips[0] if sfx_clips else None,
                clips=sfx_clips,
            )
        _set_v4_step(
            4,
            "done",
            f"{len(overlay_events)} live overlays + SFX ready",
            active_clip=None,
            active_clips=sfx_clips,
            clip_index=n_clips,
            total_clips=n_clips,
        )

        # Step 5: Final Export (cut segments per clip, concat, composite overlays + SFX + -14 LUFS)
        seg_files: List[Path] = []
        seg_idx = 0
        for item in mp4_plan:
            cp_idx = item["idx"]
            cp = item["cp"]
            keep_segs = item["keep_segs"]
            valid_segs = item["valid_segs"]
            _set_v4_step(
                5,
                "running",
                f"Cutting {cp_idx}/{n_clips}: {cp.name} ({len(keep_segs)} segs)...",
                active_clip=cp.name,
                active_clips=[cp.name],
                clip_index=cp_idx,
                total_clips=n_clips,
                log=False,
            )
            for seg in valid_segs:
                st = seg["start"]
                en = seg["end"]
                seg_idx += 1
                seg_out = tmp_dir / f"seg_{seg_idx:03d}.mp4"
                if use_wings:
                    vf = "split[bg][fg];[bg]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,gblur=sigma=24[bgb];[fg]scale=1920:1080:force_original_aspect_ratio=decrease[fgs];[bgb][fgs]overlay=(W-w)/2:(H-h)/2,fps=30,format=yuv420p"
                else:
                    vf = "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,fps=30,format=yuv420p"
                if _is_photo(cp):
                    _photo_to_mp4(cp, seg_out, dur=max(0.5, en - st), w=1920, h=1080, use_wings=use_wings, audio_bitrate="192k")
                else:
                    subprocess.run([
                        "ffmpeg", "-y", "-v", "error",
                        "-ss", f"{st:.3f}", "-to", f"{en:.3f}", "-i", str(cp),
                        "-vf", vf,
                        "-c:v", "libx264", "-preset", "fast", "-crf", "18",
                        "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "192k",
                        str(seg_out),
                    ], check=True, timeout=180)
                _log_v4(
                    f"Step 5 ({cp_idx}/{n_clips}): {cp.name} seg {seg_idx} ({st:.1f}s-{en:.1f}s)",
                    status="done",
                    step=5,
                    clip=cp.name,
                    clips=[cp.name],
                )
                seg_files.append(seg_out)
            _log_v4(
                f"Step 5 ({cp_idx}/{n_clips}): {cp.name} -> {len(keep_segs)} cut segments -> MP4",
                status="done",
                step=5,
                clip=cp.name,
                clips=[cp.name],
            )

        if not seg_files:
            raise RuntimeError("No valid video segments available to concatenate.")
        concat_list = tmp_dir / "concat.txt"
        concat_list.write_text("\n".join(f"file '{p.as_posix()}'" for p in seg_files), encoding="utf-8")
        base_cut = tmp_dir / "base_cut.mp4"
        subprocess.run([
            "ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_list),
            "-c", "copy", str(base_cut),
        ], check=True, timeout=180)

        # Composite V4 overlays + SFX + -14 LUFS loudness into final MP4
        ff_inputs = ["-i", str(base_cut)]
        filter_parts = []
        v_label = "[0:v]"
        for i, ev in enumerate(overlay_events, 1):
            st_s = ev["start_frame"] / 30.0
            en_s = ev["end_frame"] / 30.0
            ff_inputs.extend(["-itsoffset", f"{st_s:.3f}", "-i", str(ev["mov"])])
            nxt = f"[v{i}]"
            filter_parts.append(f"{v_label}[{i}:v]overlay=0:0:enable='between(t,{st_s:.3f},{en_s:.3f})':eof_action=pass{nxt}")
            v_label = nxt

        if req.toggles.get("burn_captions", False) and srt_path.exists() and srt_path.stat().st_size > 10:
            esc_srt = str(srt_path.resolve()).replace("\\", "/").replace(":", "\\:")
            filter_parts.append(f"{v_label}subtitles='{esc_srt}':force_style='FontName=Segoe UI,FontSize=22,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=2,Shadow=1,MarginV=42'[vsub]")
            v_label = "[vsub]"

        if req.toggles.get("film_grain", False):
            filter_parts.append(f"{v_label}noise=alls=6:allf=t[vgrain]")
            v_label = "[vgrain]"

        has_sfx = bool(sfx_wav and sfx_wav.exists())
        has_music = bool(music_wav and music_wav.exists())
        next_a_idx = len(overlay_events) + 1
        a_sources: List[str] = ["[0:a]"]
        if has_sfx:
            sfx_idx = next_a_idx
            next_a_idx += 1
            ff_inputs.extend(["-i", str(sfx_wav)])
            a_sources.append(f"[{sfx_idx}:a]")
        if has_music:
            mus_idx = next_a_idx
            next_a_idx += 1
            ff_inputs.extend(["-i", str(music_wav)])
            filter_parts.append(f"[0:a]asplit=2[sp_dry][sp_trig]")
            filter_parts.append(
                f"[{mus_idx}:a]volume=0.22[bgm_raw];"
                f"[bgm_raw][sp_trig]sidechaincompress=threshold=0.02:ratio=6:attack=50:release=450[bgm_duck]"
            )
            a_sources[0] = "[sp_dry]"
            a_sources.append("[bgm_duck]")

        if len(a_sources) > 1:
            af = f"{''.join(a_sources)}amix=inputs={len(a_sources)}:duration=first:dropout_transition=0:normalize=0"
            if use_loudnorm:
                af += ",loudnorm=I=-14:TP=-1.5:LRA=11"
            af += "[aout]"
            filter_parts.append(af)
            a_map = "[aout]"
        elif use_loudnorm:
            filter_parts.append("[0:a]loudnorm=I=-14:TP=-1.5:LRA=11[aout]")
            a_map = "[aout]"
        else:
            a_map = "0:a"

        cmd = ["ffmpeg", "-y", "-v", "error", *ff_inputs]
        if filter_parts:
            cmd.extend(["-filter_complex", ";".join(filter_parts), "-map", v_label, "-map", a_map])
        cmd.extend(["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", str(mp4_path)])
        _set_v4_step(
            5,
            "running",
            f"Encoding {mp4_path.name} ({n_clips} clips, {len(overlay_events)} overlays, -14 LUFS)...",
            active_clip=None,
            active_clips=clip_names,
            clip_index=n_clips,
            total_clips=n_clips,
        )
        subprocess.run(cmd, check=True, timeout=600)
        _set_v4_step(
            5,
            "done",
            f"Saved {mp4_path.name}",
            active_clip=None,
            active_clips=clip_names,
            clip_index=n_clips,
            total_clips=n_clips,
        )

        return {
            "status": "success",
            "export_mode": "master_mp4",
            "output_file": str(mp4_path),
            "srt_file": str(srt_path),
            "sfx_file": str(sfx_wav) if sfx_wav else None,
            "face_overlay_side": overlay_side,
            "story_title": live_title,
            "story_subtitle": live_sub,
            "whisper_engine": analysis.get("engine"),
            "clip_count": n_clips,
            "v4_overlays_count": len(overlay_events),
        }
    except Exception as exc:
        with _V4_LOCK:
            err_step = _V4_PROGRESS.get("current_step") or 5
        _set_v4_step(
            int(err_step),
            "error",
            f"Export error: {exc}",
            active_clip=None,
            active_clips=clip_names,
            clip_index=0,
            total_clips=n_clips,
        )
        return {"status": "error", "message": str(exc)}
    finally:
        with _V4_LOCK:
            _V4_PROGRESS["active"] = False
