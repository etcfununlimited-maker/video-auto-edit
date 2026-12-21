"""
Scarlet-Style Natural-Language Prompt Editor (v4.14.0)
Provides two non-destructive prompt-driven passes over the vlog's transcript & clips:
1. Natural-Language Cut Box (trim / remove topics, tighten intro, keep specific topics)
2. Spin-Off Vertical Shorts / Reels Plan (build tight 60s 9:16 Reels plans from the same transcript)
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Optional

from backend.config import FINAL_EXPORT_DIR

STOP_WORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "about", "only",
    "keep", "cut", "remove", "drop", "skip", "delete", "trim", "make", "tighten",
    "build", "create", "reel", "reels", "short", "shorts", "vertical", "part",
    "section", "scene", "clip", "clips", "discussion", "talk", "talking", "please",
    "to", "of", "in", "on", "at", "a", "an", "is", "are", "me", "my", "our", "all",
    "60s", "30s", "45s", "seconds", "second", "sec", "min", "minute", "minutes",
}


def _extract_topic_terms(prompt: str) -> list[str]:
    tokens = re.findall(r"[A-Za-z0-9\-']+", (prompt or "").lower())
    terms = []
    seen = set()
    for tok in tokens:
        if len(tok) >= 3 and tok not in STOP_WORDS and tok not in seen:
            seen.add(tok)
            terms.append(tok)
    return terms


def _parse_target_seconds(prompt: str, default_sec: float = 60.0) -> float:
    low = (prompt or "").lower()
    m_sec = re.search(r"(\d+)\s*(?:s|sec|secs|second|seconds)\b", low)
    if m_sec:
        return max(10.0, min(180.0, float(m_sec.group(1))))
    m_min = re.search(r"(\d+)\s*(?:m|min|mins|minute|minutes)\b", low)
    if m_min:
        return max(15.0, min(180.0, float(m_min.group(1)) * 60.0))
    return default_sec


def _load_srt_segments(srt_path: Optional[Path] = None) -> list[dict]:
    sp = srt_path or (FINAL_EXPORT_DIR / "CAPTIONS.srt")
    if not sp.exists():
        return []
    raw = sp.read_text(encoding="utf-8", errors="ignore")
    blocks = [b.strip() for b in re.split(r"\r?\n\r?\n", raw) if b.strip()]
    segs = []
    for b in blocks:
        lines = b.splitlines()
        if len(lines) < 3 or "-->" not in lines[1]:
            continue
        t_parts = lines[1].split("-->")
        def _to_sec(ts: str) -> float:
            ts = ts.strip().replace(",", ".")
            p = ts.split(":")
            if len(p) == 3:
                return int(p[0]) * 3600 + int(p[1]) * 60 + float(p[2])
            return 0.0
        s_sec = _to_sec(t_parts[0])
        e_sec = _to_sec(t_parts[1])
        text = " ".join(ln.strip() for ln in lines[2:]).strip()
        if text:
            segs.append({"start_sec": round(s_sec, 2), "end_sec": round(e_sec, 2), "text": text})
    return segs


def run_scarlet_prompt_edit(
    prompt: str,
    mode: str = "trim",
    srt_path: Optional[Path | str] = None,
    surviving_words: Optional[list[dict]] = None,
) -> dict:
    """
    Interpret a natural-language edit prompt against the vlog's transcript.
    mode:
      - "trim": Remove matching topic sections or tighten intro to N seconds
      - "reel_spinoff": Extract a tight 9:16 vertical Reel / Shorts plan (~30–60s)
    """
    prompt_clean = (prompt or "").strip()
    if not prompt_clean:
        raise ValueError("Prompt cannot be empty.")

    low = prompt_clean.lower()
    terms = _extract_topic_terms(prompt_clean)
    segs = _load_srt_segments(Path(srt_path) if srt_path else None)

    # Fallback: build coarse segments from surviving_words if SRT not generated yet
    if not segs and surviving_words:
        chunk: list[dict] = []
        for w in surviving_words:
            chunk.append(w)
            if len(chunk) >= 8:
                segs.append({
                    "start_sec": round(float(chunk[0].get("start", 0.0)), 2),
                    "end_sec": round(float(chunk[-1].get("end", 0.0)), 2),
                    "text": " ".join(str(x.get("word", "")) for x in chunk).strip(),
                })
                chunk = []
        if chunk:
            segs.append({
                "start_sec": round(float(chunk[0].get("start", 0.0)), 2),
                "end_sec": round(float(chunk[-1].get("end", 0.0)), 2),
                "text": " ".join(str(x.get("word", "")) for x in chunk).strip(),
            })

    if mode == "reel_spinoff" or any(k in low for k in ["reel", "short", "vertical", "9:16"]):
        target_dur = _parse_target_seconds(prompt_clean, default_sec=60.0)
        scored = []
        for s in segs:
            t_low = s["text"].lower()
            hits = sum(1 for term in terms if term in t_low)
            scored.append((hits, s))
        # Prefer segments matching prompt topics; fill with energetic early highlights
        chosen = []
        acc_dur = 0.0
        for hits, s in sorted(scored, key=lambda x: (-x[0], x[1]["start_sec"])):
            dur = max(0.5, s["end_sec"] - s["start_sec"])
            if hits > 0 or not terms:
                if acc_dur + dur <= target_dur + 3.0:
                    chosen.append({**s, "reason": f"Matched topic ({hits} hit)" if hits > 0 else "Highlight hook"})
                    acc_dur += dur
            if acc_dur >= target_dur:
                break
        if not chosen and segs:
            for s in segs:
                dur = max(0.5, s["end_sec"] - s["start_sec"])
                if acc_dur + dur <= target_dur + 3.0:
                    chosen.append({**s, "reason": "Opening highlight"})
                    acc_dur += dur
        chosen.sort(key=lambda x: x["start_sec"])

        plan = {
            "mode": "reel_spinoff",
            "prompt": prompt_clean,
            "aspect_ratio": "9:16",
            "target_duration_sec": target_dur,
            "actual_duration_sec": round(acc_dur, 1),
            "terms": terms,
            "segments": chosen,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        FINAL_EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        out_json = FINAL_EXPORT_DIR / "SHORTS_SPINOFF_PLAN.json"
        out_txt = FINAL_EXPORT_DIR / "SHORTS_SPINOFF_PLAN.txt"
        out_json.write_text(json.dumps(plan, indent=2), encoding="utf-8")
        lines = [
            f"=== SCARLET 9:16 REEL SPIN-OFF PLAN ({round(acc_dur, 1)}s / target {target_dur}s) ===",
            f"Prompt: {prompt_clean}",
            "",
            *[f"- [{s['start_sec']:.1f}s -> {s['end_sec']:.1f}s] {s['text']}" for s in chosen],
        ]
        out_txt.write_text("\n".join(lines), encoding="utf-8")
        plan["plan_url"] = "/media_final/SHORTS_SPINOFF_PLAN.txt"
        plan["summary"] = f"Built {len(chosen)}-segment 9:16 Reel plan ({round(acc_dur, 1)}s) from '{prompt_clean}'."
        return plan

    # Mode: "trim" — natural-language cut/keep pass
    is_keep_only = "keep only" in low or "only keep" in low
    is_intro_tighten = "intro" in low and any(k in low for k in ["tight", "trim", "cut", "shorten"])
    intro_cap = _parse_target_seconds(prompt_clean, default_sec=15.0) if is_intro_tighten else 0.0

    matched_cuts = []
    kept_segs = []
    saved_sec = 0.0

    for s in segs:
        t_low = s["text"].lower()
        dur = max(0.0, s["end_sec"] - s["start_sec"])
        hit = any(term in t_low for term in terms) if terms else False
        should_cut = False
        reason = ""
        if is_intro_tighten and s["start_sec"] > intro_cap and s["start_sec"] < 45.0 and not hit:
            should_cut = False
        if is_intro_tighten and s["start_sec"] >= intro_cap and s["start_sec"] <= intro_cap + 15.0 and "intro" in t_low:
            should_cut = True
            reason = f"Tightened intro past {intro_cap:.0f}s"
        elif is_keep_only:
            should_cut = not hit
            reason = f"Outside keep-only terms ({', '.join(terms)})" if should_cut else ""
        elif hit:
            should_cut = True
            reason = f"Matched cut prompt ({', '.join(t for t in terms if t in t_low)})"

        if should_cut:
            matched_cuts.append({**s, "reason": reason})
            saved_sec += dur
        else:
            kept_segs.append(s)

    plan = {
        "mode": "trim",
        "prompt": prompt_clean,
        "terms": terms,
        "matched_cuts_count": len(matched_cuts),
        "kept_segments_count": len(kept_segs),
        "estimated_saved_sec": round(saved_sec, 1),
        "cuts": matched_cuts[:60],
        "summary": (
            f"Found {len(matched_cuts)} matching segment(s) (~{round(saved_sec, 1)}s saved) "
            f"for '{prompt_clean}'."
        ),
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    FINAL_EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    (FINAL_EXPORT_DIR / "SCARLET_PROMPT_CUTS.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    return plan
