// Auto Video Editor v4.0 — Warm Canvas Single-Screen Style Studio
function escapeHtml(val) {
    if (val === null || val === undefined) return "";
    return String(val)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
}

let v4Groups = [];
let v4RepoCatalog = {};
let v4ActiveRepoKey = null;
let v4RepoDraftSet = new Set();
let v4ActiveGroupId = "travel_vlog";
let v4SelectedTemplates = new Set(); // Persists across all 5 groups!
let v4SelectedClips = new Set();
let v4Clips = [];
let v4SourceFolder = "";
let v4StudioInitialized = false;
let v4OverlayTimes = {};
let v4OverlayTexts = {};

function parseV4TimecodeToSec(raw) {
    const s = String(raw || "").trim();
    if (!s) return null;
    if (s.includes(":")) {
        const parts = s.split(":").map(x => Number(x.trim()));
        if (parts.some(n => !Number.isFinite(n) || n < 0)) return null;
        if (parts.length === 2) return parts[0] * 60 + parts[1];
        if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2];
        return null;
    }
    const n = Number(s);
    return Number.isFinite(n) && n >= 0 ? n : null;
}

function formatV4SecToTimecode(sec) {
    if (sec === null || sec === undefined || !Number.isFinite(Number(sec))) return "";
    const total = Math.max(0, Math.round(Number(sec)));
    const m = Math.floor(total / 60);
    const s = total % 60;
    return `${m}:${String(s).padStart(2, "0")}`;
}
let v4Toggles = {
    cut_silences: true,
    cut_retakes: true,
    ambient_wings: true,
    blur_plates: true,
    music_ducking: true,
    loudness_norm: true,
    burn_captions: false,
    exclude_meta_stats: true,
};

async function initV4Studio() {
    const grid = document.getElementById("v4-groups-grid");
    if (!grid) return;
    try {
        const [grpRes, mediaRes, repoRes] = await Promise.all([
            fetch("/api/v4/style-groups"),
            fetch("/api/v4/media-summary"),
            fetch("/api/v4/repo-items"),
        ]);
        const data = await grpRes.json();
        const media = await mediaRes.json();
        const repoData = await repoRes.json();
        v4RepoCatalog = repoData.repos || {};

        v4Groups = data.groups || [];
        const saved = data.saved_plan;

        if (!v4StudioInitialized) {
            if (saved && saved.group_id) {
                v4ActiveGroupId = saved.group_id;
                v4SelectedTemplates = new Set(saved.selected_templates || []);
                v4SelectedClips = new Set(saved.selected_clips || []);
                v4Toggles = { ...v4Toggles, ...(saved.toggles || {}) };
                v4OverlayTimes = { ...(saved.overlay_times || {}) };
                v4OverlayTexts = { ...(saved.overlay_texts || {}) };
                const tEl = document.getElementById("v4-story-title");
                const sEl = document.getElementById("v4-story-subtitle");
                const legacy = new Set(["delhi to white rann", "anirban & aditi"]);
                if (tEl && saved.story_title && !legacy.has(saved.story_title.toLowerCase())) tEl.value = saved.story_title;
                if (sEl && saved.story_subtitle && !legacy.has(saved.story_subtitle.toLowerCase())) sEl.value = saved.story_subtitle;
            } else {
                // Seed with defaults from Travel Vlog without clearing on future switches
                const first = v4Groups[0];
                if (first) {
                    first.templates.filter(t => t.default).forEach(t => v4SelectedTemplates.add(t.id));
                    v4Toggles = { ...first.default_toggles };
                }
            }
            applyV4Media(media);
            v4StudioInitialized = true;
        }
        renderV4EngineBadges(data.engines_available || {});
        loadV4Favorites();
        renderV4Groups();
        renderV4GroupDetails();
        renderV4SelectedMix();
        pollV4ProgressOnce();
    } catch (e) {
        grid.innerHTML = `<div style="color:#dc2626;">Failed to load v4.1 Style Studio: ${e}</div>`;
    }
}

function applyV4Media(media) {
    v4SourceFolder = media.source_folder || "";
    v4Clips = media.clips || [];
    const validPaths = new Set(v4Clips.map(c => c.path));
    v4SelectedClips = new Set(Array.from(v4SelectedClips).filter(p => validPaths.has(p)));
    const folderInput = document.getElementById("v4-source-folder");
    if (folderInput) folderInput.value = v4SourceFolder;
    const expEl = document.getElementById("v4-export-folder-path");
    if (expEl) expEl.textContent = media.export_folder || "";
    renderV4Clips();
}

async function loadV4Folder(customPath) {
    const f = (customPath !== undefined ? customPath : (document.getElementById("v4-source-folder")?.value || "")).trim();
    const prevFolder = v4SourceFolder;
    const res = await fetch(`/api/v4/media-summary?folder=${encodeURIComponent(f)}`, { cache: "no-store" });
    const media = await res.json();
    const wEl = document.getElementById("v4-whisper-status");
    if (media.folder_error) {
        if (wEl) {
            wEl.style.display = "block";
            wEl.innerHTML = `<span style="color:#b91c1c;">✕ ${escapeHtml(media.folder_error)}</span>`;
        }
        return;
    }
    applyV4Media(media);
    if (media.source_folder !== prevFolder || v4SelectedClips.size === 0) {
        selectAllV4Clips(true);
    }
    if (wEl) {
        wEl.style.display = "block";
        wEl.innerHTML = `✓ Loaded <b>${v4Clips.length}</b> clips from <code>${escapeHtml(v4SourceFolder)}</code>`;
    }
}

function renderV4Clips() {
    const cnt = document.getElementById("v4-clips-count");
    if (cnt) cnt.textContent = `${v4SelectedClips.size} / ${v4Clips.length} selected`;
    if (typeof updateV4OverallEta === "function") updateV4OverallEta(v4LastProgress);
    const list = document.getElementById("v4-clips-list");
    if (!list) return;
    if (!v4Clips.length) {
        list.innerHTML = `<div style="padding:14px; text-align:center; color:#6b7280; font-size:12px; background:#f9fafb; border-radius:10px; border:1px dashed #d1d5db;">No video clips found in this folder.<br>Paste a folder path above (e.g. <code>C:\\Users\\bhupp\\Desktop\\OCT MANALU TRIP</code>) and click Load.</div>`;
        return;
    }
    list.innerHTML = v4Clips.map(c => {
        const checked = v4SelectedClips.has(c.path) ? "checked" : "";
        return `
        <label style="display:flex; align-items:center; justify-content:space-between; padding:7px 10px; border-radius:8px; background:#f9fafb; border:1px solid #e5e7eb; cursor:pointer; font-size:12px; color:#111827;">
            <span style="display:flex; align-items:center; gap:8px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">
                <input type="checkbox" ${checked} data-clip-path="${escapeHtml(c.path)}" style="accent-color:#2563eb;">
                <span title="${escapeHtml(c.name)}" style="overflow:hidden; text-overflow:ellipsis;">${escapeHtml(c.name)}</span>
            </span>
            <span style="color:#6b7280; font-size:11px; flex-shrink:0; margin-left:6px;">${c.size_mb} MB</span>
        </label>`;
    }).join("");
    if (!list.dataset.v4ClipsBound) {
        list.dataset.v4ClipsBound = "1";
        list.addEventListener("change", (ev) => {
            const cb = ev.target;
            if (cb && cb.matches && cb.matches("input[type='checkbox'][data-clip-path]")) {
                toggleV4Clip(cb.dataset.clipPath, cb.checked);
            }
        });
    }
}

function toggleV4Clip(path, checked) {
    if (checked) v4SelectedClips.add(path);
    else v4SelectedClips.delete(path);
    const cnt = document.getElementById("v4-clips-count");
    if (cnt) cnt.textContent = `${v4SelectedClips.size} / ${v4Clips.length} selected`;
    if (typeof updateV4OverallEta === "function") updateV4OverallEta(v4LastProgress);
}

function selectAllV4Clips(state) {
    v4SelectedClips.clear();
    if (state) v4Clips.forEach(c => v4SelectedClips.add(c.path));
    renderV4Clips();
    const cnt = document.getElementById("v4-clips-count");
    if (cnt) cnt.textContent = `${v4SelectedClips.size} / ${v4Clips.length} selected`;
    if (typeof updateV4OverallEta === "function") updateV4OverallEta(v4LastProgress);
}

async function openV4RawFolder() {
    const cur = (document.getElementById("v4-source-folder")?.value || "").trim();
    await loadV4Folder(cur);
    await fetch(`/api/v4/open-raw-folder?folder=${encodeURIComponent(v4SourceFolder || cur)}`, { method: "POST" });
}

async function browseV4Folder() {
    const cur = (document.getElementById("v4-source-folder")?.value || "").trim();
    const wEl = document.getElementById("v4-whisper-status");
    if (wEl) {
        wEl.style.display = "block";
        wEl.innerHTML = `📂 Opening Windows folder picker...`;
    }
    try {
        const res = await fetch(`/api/v4/browse-folder?folder=${encodeURIComponent(cur)}`, { method: "POST" });
        const data = await res.json();
        if (data.status === "selected" && data.folder) {
            await loadV4Folder(data.folder);
        } else if (data.status === "error" && wEl) {
            wEl.innerHTML = `<span style="color:#b91c1c;">✕ Folder picker error: ${escapeHtml(data.message || "")}</span>`;
        } else if (wEl && data.status === "cancelled") {
            wEl.style.display = "none";
        }
    } catch (e) {
        if (wEl) wEl.innerHTML = `<span style="color:#b91c1c;">✕ Browse failed: ${escapeHtml(e)}</span>`;
    }
}

async function openV4ExportFolder() {
    const res = await fetch("/api/v4/open-export-folder", { method: "POST" });
    const data = await res.json().catch(() => ({}));
    const wEl = document.getElementById("v4-whisper-status");
    if (wEl && data.export_folder) {
        wEl.style.display = "block";
        wEl.innerHTML = `📂 Opened export folder: <code>${escapeHtml(data.export_folder)}</code>`;
    }
}

function renderV4EngineBadges(engines) {
    const el = document.getElementById("v4-engine-status");
    if (!el) return;
    const pill = (name, ok) =>
        `<span style="padding:3px 10px; border-radius:999px; font-size:11px; font-weight:600; background:${ok ? '#ecfdf5' : '#fef2f2'}; color:${ok ? '#047857' : '#b91c1c'}; border:1px solid ${ok ? '#a7f3d0' : '#fecaca'};">${ok ? '✓' : '✕'} ${name}</span>`;
    el.innerHTML = [
        pill("Core v3.3", engines.auto_video_editor),
        pill("Motion Director (9)", engines.motion_director),
    ].join(" ");
}

// Switching Style Group NEVER erases templates picked from other groups!
function selectV4Group(groupId) {
    v4ActiveGroupId = groupId;
    renderV4Groups();
    renderV4GroupDetails();
}

function setV4GroupSelection(groupId, state, ev) {
    if (ev) ev.stopPropagation();
    const grp = v4Groups.find(g => g.id === groupId);
    if (!grp) return;
    grp.templates.forEach(t => {
        if (state) v4SelectedTemplates.add(t.id);
        else v4SelectedTemplates.delete(t.id);
        if (t.repo && v4RepoCatalog[t.repo]) {
            v4RepoCatalog[t.repo].items.forEach(it => {
                if (state) v4SelectedTemplates.add(it.id);
                else v4SelectedTemplates.delete(it.id);
            });
        }
    });
    v4ActiveGroupId = groupId;
    renderV4Groups();
    renderV4GroupDetails();
    renderV4SelectedMix();
}

function setAllV4Templates(state) {
    v4SelectedTemplates.clear();
    if (state) {
        v4Groups.forEach(g => g.templates.forEach(t => {
            v4SelectedTemplates.add(t.id);
            if (t.repo && v4RepoCatalog[t.repo]) {
                v4RepoCatalog[t.repo].items.forEach(it => v4SelectedTemplates.add(it.id));
            }
        }));
    } else {
        v4OverlayTimes = {};
        v4OverlayTexts = {};
    }
    renderV4Groups();
    renderV4GroupDetails();
    renderV4SelectedMix();
    if (typeof updateV4PreviewPickedBadge === "function") updateV4PreviewPickedBadge();
    if (typeof renderV4PreviewList === "function") renderV4PreviewList();
    if (typeof renderV4Timeline === "function") renderV4Timeline();
}

function renderV4Groups() {
    const grid = document.getElementById("v4-groups-grid");
    if (!grid) return;
    grid.innerHTML = v4Groups.map(g => {
        const active = g.id === v4ActiveGroupId;
        const pickedInGroup = g.templates.filter(t => {
            if (v4SelectedTemplates.has(t.id)) return true;
            if (t.repo && v4RepoCatalog[t.repo]) {
                return v4RepoCatalog[t.repo].items.some(it => v4SelectedTemplates.has(it.id));
            }
            return false;
        }).length;
        return `
        <div onclick="selectV4Group('${g.id}')" style="text-align:left; cursor:pointer; padding:8px 10px; border-radius:10px; background:${active ? '#eff6ff' : '#ffffff'}; border:2px solid ${active ? '#2563eb' : '#e5e7eb'}; transition:all 0.12s; min-width:0; overflow:hidden;">
            <div style="display:flex; justify-content:space-between; align-items:center; gap:6px; min-width:0;">
                <span style="font-weight:700; font-size:12px; color:#111827; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; min-width:0;">${g.name}</span>
                <span style="font-size:10px; font-weight:700; padding:2px 7px; border-radius:999px; background:${pickedInGroup ? '#dbeafe' : '#f3f4f6'}; color:${pickedInGroup ? '#1d4ed8' : '#6b7280'}; flex-shrink:0;">${pickedInGroup}/${g.templates.length}</span>
            </div>
            <div style="display:flex; justify-content:space-between; align-items:center; gap:6px; margin-top:4px; min-width:0;">
                <span style="font-size:10.5px; color:#6b7280; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; min-width:0;">${g.badge}</span>
                <span style="display:flex; gap:4px; flex-shrink:0;">
                    <button type="button" onclick="setV4GroupSelection('${g.id}', true, event)" style="padding:1px 6px; border-radius:5px; border:1px solid #bfdbfe; background:#eff6ff; color:#1d4ed8; font-size:9.5px; font-weight:700; cursor:pointer;">All</button>
                    <button type="button" onclick="setV4GroupSelection('${g.id}', false, event)" style="padding:1px 6px; border-radius:5px; border:1px solid #e5e7eb; background:#f9fafb; color:#4b5563; font-size:9.5px; font-weight:700; cursor:pointer;">Clear</button>
                </span>
            </div>
        </div>`;
    }).join("");
}

function renderV4GroupDetails() {
    const grp = v4Groups.find(g => g.id === v4ActiveGroupId);
    if (!grp) return;

    const tplList = document.getElementById("v4-templates-list");
    if (tplList) {
        tplList.innerHTML = grp.templates.map(t => {
            const isMD = t.source === "motion-director";
            const isHF = t.source === "hyperframes";
            const badgeColor = isMD ? "#6d28d9" : isHF ? "#c2410c" : "#0369a1";
            const badgeBg = isMD ? "#f3e8ff" : isHF ? "#fff7ed" : "#e0f2fe";
            const repoObj = t.repo ? v4RepoCatalog[t.repo] : null;
            const repoCount = repoObj ? repoObj.items.filter(it => v4SelectedTemplates.has(it.id)).length : 0;
            const isFavItem = v4Favorites.has(t.id) || (repoObj && repoObj.items.some(it => v4Favorites.has(it.id)));
            const rowBg = isFavItem ? "#fef9c3" : "#f9fafb";
            const rowBorder = isFavItem ? "#facc15" : "#e5e7eb";
            const checked = (v4SelectedTemplates.has(t.id) || repoCount > 0) ? "checked" : "";
            const repoBtn = repoObj
                ? `<button type="button" onclick="event.preventDefault(); event.stopPropagation(); openV4RepoModal('${t.repo}')" style="padding:2px 8px; border-radius:6px; border:1px solid #fed7aa; background:#fff7ed; color:#c2410c; font-size:10px; font-weight:700; cursor:pointer;">Pick (${repoCount}/${repoObj.items.length})</button>`
                : "";
            return `
            <label style="display:flex; align-items:center; justify-content:space-between; padding:7px 10px; border-radius:8px; background:${rowBg}; border:1px solid ${rowBorder}; cursor:pointer; gap:8px;">
                <span style="display:flex; align-items:center; gap:8px; color:#111827; font-size:12.5px; font-weight:500;">
                    <input type="checkbox" ${checked} onchange="toggleV4Template('${t.id}', this.checked)" style="width:15px;height:15px;accent-color:#2563eb;">
                    ${t.label}
                </span>
                <span style="display:flex; align-items:center; gap:6px; flex-shrink:0;">
                    ${repoBtn}
                    <span style="font-size:10px; font-weight:600; color:${badgeColor}; background:${badgeBg}; padding:2px 7px; border-radius:6px;">${t.source}</span>
                </span>
            </label>`;
        }).join("");
    }

    const togLabels = [
        ["cut_silences", "Auto-Cut Silences & Pauses"],
        ["cut_retakes", "Auto-Cut Retakes (Whisper)"],
        ["ambient_wings", "9:16 Vertical Ambient Wings"],
        ["blur_plates", "Blur Vehicle License Plates"],
        ["music_ducking", "Music Bed + Auto-Ducking"],
        ["loudness_norm", "YouTube -14 LUFS Loudness"],
        ["film_grain", "35mm Film Grain (Launch Kit)"],
        ["variety_audit", "Variety Audit (Alternate Sides)"],
        ["burn_captions", "Burn Captions (Off for Hinglish)"],
    ];
    const togEl = document.getElementById("v4-toggles-list");
    if (togEl) {
        togEl.innerHTML = togLabels.map(([k, lbl]) => `
            <label style="display:flex; align-items:center; gap:8px; padding:6px 9px; border-radius:8px; background:#f9fafb; border:1px solid #e5e7eb; color:#111827; font-size:12px; cursor:pointer;">
                <input type="checkbox" ${v4Toggles[k] ? "checked" : ""} onchange="v4Toggles['${k}']=this.checked" style="width:14px;height:14px;accent-color:#059669;">
                <span>${lbl}</span>
            </label>
        `).join("") + `
            <div style="padding:6px 9px; border-radius:8px; background:#ecfdf5; border:1px solid #a7f3d0; color:#047857; font-size:11.5px; font-weight:600;">
                ✓ Zero Meta/Edit Stats (Always Enforced)
            </div>`;
    }
}

function toggleV4Template(id, checked) {
    if (checked) v4SelectedTemplates.add(id);
    else v4SelectedTemplates.delete(id);
    renderV4Groups();
    renderV4SelectedMix();
}

function renderV4SelectedMix() {
    const mixEl = document.getElementById("v4-selected-mix");
    const countEl = document.getElementById("v4-mix-count");
    if (countEl) countEl.textContent = `${v4SelectedTemplates.size} picked across all ${v4Groups.length || 5} groups`;
    if (!mixEl) return;
    if (!v4SelectedTemplates.size) {
        mixEl.innerHTML = `<span style="color:#9ca3af; font-size:11.5px;">No templates selected yet — pick from any group below.</span>`;
        return;
    }
    mixEl.innerHTML = Array.from(v4SelectedTemplates).map(id => {
        const tPin = v4OverlayTimes[id] !== undefined ? ` @ ${formatV4SecToTimecode(v4OverlayTimes[id])}` : "";
        const isFav = v4Favorites.has(id);
        const chipBg = isFav ? "#fef9c3" : "#ede9fe";
        const chipColor = isFav ? "#92400e" : "#5b21b6";
        const chipBorder = isFav ? "#facc15" : "#ddd6fe";
        return `<span onclick="removeV4FromMix('${id}')" title="Click to remove" style="cursor:pointer; display:inline-flex; align-items:center; gap:4px; padding:3px 8px; border-radius:999px; font-size:11px; font-weight:600; background:${chipBg}; color:${chipColor}; border:1px solid ${chipBorder};">${isFav ? "★ " : ""}${id}${tPin ? `<span style="color:#0369a1; font-family:monospace;">${tPin}</span>` : ""} ✕</span>`;
    }).join(" ");
}

function removeV4FromMix(id) {
    v4SelectedTemplates.delete(id);
    renderV4Groups();
    renderV4GroupDetails();
    renderV4SelectedMix();
}

async function analyzeV4Clips() {
    const wEl = document.getElementById("v4-whisper-status");
    if (!v4SelectedClips.size) {
        if (wEl) {
            wEl.style.display = "block";
            wEl.innerHTML = `<span style="color:#b91c1c;">Select at least 1 clip first.</span>`;
        }
        return;
    }
    if (wEl) {
        wEl.style.display = "block";
        wEl.innerHTML = `⏳ Running <b>YouTube Studio (Whisper Large-v3-Turbo)</b> on ${v4SelectedClips.size} clips...`;
    }
    v4InFlightAction = true;
    startV4ProgressPolling();
    try {
        const res = await fetch("/api/v4/analyze-clips", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                selected_clips: Array.from(v4SelectedClips),
                source_folder: v4SourceFolder,
            }),
        });
        const data = await res.json();
        if (data.status === "success" && data.analysis) {
            const a = data.analysis;
            const tEl = document.getElementById("v4-story-title");
            const sEl = document.getElementById("v4-story-subtitle");
            if (tEl) tEl.value = a.suggested_title || "";
            if (sEl) sEl.value = a.suggested_subtitle || "";
            v4OverlayTimes = {};
            v4OverlayTexts = {};
            const totalWords = (a.clip_summaries || []).reduce((acc, c) => acc + (c.word_count || 0), 0);
            if (wEl) {
                wEl.innerHTML = `✓ <b>Whisper Large-v3-Turbo:</b> ${a.clip_summaries.length} clips, ${totalWords} words detected → <i>${escapeHtml(a.suggested_title || "")}</i>`;
            }
            const s1 = document.getElementById("v4-qs-1");
            if (s1) s1.style.boxShadow = "0 0 0 2px #10b981";
            if (v4SelectedTemplates.size === 0 && typeof setAllV4Templates === "function") {
                setAllV4Templates(true);
            }
            if (typeof openV4ContentPlanModal === "function") {
                openV4ContentPlanModal();
            }
        } else if (wEl) {
            wEl.innerHTML = `<span style="color:#b91c1c;">✕ ${escapeHtml(data.message || "Analysis failed")}</span>`;
        }
    } catch (e) {
        if (wEl) wEl.innerHTML = `<span style="color:#b91c1c;">✕ Error: ${escapeHtml(e)}</span>`;
    } finally {
        v4InFlightAction = false;
        stopV4ProgressPolling();
        pollV4ProgressOnce();
    }
}

let v4ProgressTimer = null;
let v4InFlightAction = false;
let v4LogStepFilter = null;
let v4LastProgress = null;
let v4LastLogSignature = "";
let v4HasRenderedInitialLogs = false;
let v4WasActive = false;
let v4LogPinnedToBottom = true;
let v4LogScrollBound = false;
let v4SuppressScrollTrack = false;

const V4_STEP_BADGE_STYLES = {
    1: { bg: "#dbeafe", color: "#1d4ed8", border: "#93c5fd" },
    2: { bg: "#ede9fe", color: "#6d28d9", border: "#c4b5fd" },
    3: { bg: "#cffafe", color: "#0e7490", border: "#67e8f9" },
    4: { bg: "#fef3c7", color: "#b45309", border: "#fcd34d" },
    5: { bg: "#d1fae5", color: "#047857", border: "#6ee7b7" },
};

function extractClipNamesFromText(text) {
    if (!text) return [];
    const src = String(text);
    const hits = [];
    let working = src;

    if (Array.isArray(v4Clips) && v4Clips.length) {
        const knownNames = v4Clips
            .map(c => (c && c.name ? String(c.name) : ""))
            .filter(Boolean)
            .sort((a, b) => b.length - a.length);
        const occupied = new Array(src.length).fill(false);
        const lowerSrc = src.toLowerCase();
        for (const name of knownNames) {
            const needle = name.toLowerCase();
            let pos = 0;
            while (pos < lowerSrc.length) {
                const idx = lowerSrc.indexOf(needle, pos);
                if (idx === -1) break;
                const end = idx + needle.length;
                const beforeOk = idx === 0 || /[\s:,;(\[\\\/]/.test(src[idx - 1]) || (idx >= 2 && src.slice(idx - 2, idx) === "->");
                const afterOk = end === src.length || /[\s:,;)\].\r\n<]/.test(src[end]);
                let overlaps = false;
                for (let k = idx; k < end; k++) {
                    if (occupied[k]) {
                        overlaps = true;
                        break;
                    }
                }
                if (beforeOk && afterOk && !overlaps) {
                    hits.push({ pos: idx, name: src.slice(idx, end) });
                    for (let k = idx; k < end; k++) occupied[k] = true;
                }
                pos = idx + 1;
            }
        }
        if (hits.length) {
            let masked = "";
            for (let i = 0; i < src.length; i++) {
                masked += occupied[i] ? "\n" : src[i];
            }
            working = masked;
        }
    }

    const delimRe = /(?:->|:|,|;|\\|\/|\r|\n)/g;
    const chunks = [];
    let lastIdx = 0;
    let dm;
    while ((dm = delimRe.exec(working)) !== null) {
        chunks.push({ offset: lastIdx, text: working.slice(lastIdx, dm.index) });
        lastIdx = dm.index + dm[0].length;
    }
    chunks.push({ offset: lastIdx, text: working.slice(lastIdx) });

    const clipRe = /([A-Za-z0-9_.\- ()\[\]&'+!@#$%~]+?\.(?:mov|mp4|mkv|avi|m4v|webm))\b/gi;
    for (const chunk of chunks) {
        clipRe.lastIndex = 0;
        let m;
        while ((m = clipRe.exec(chunk.text)) !== null) {
            let candidate = m[1].replace(/^[\s)\]]+/, "");
            const stack = [];
            for (let i = 0; i < candidate.length; i++) {
                if (candidate[i] === "(") stack.push(i);
                else if (candidate[i] === ")" && stack.length) stack.pop();
            }
            if (stack.length) {
                candidate = candidate.slice(stack[stack.length - 1] + 1).replace(/^[\s)\]]+/, "");
            }
            candidate = candidate.trim();
            if (candidate && /\.(?:mov|mp4|mkv|avi|m4v|webm)$/i.test(candidate)) {
                hits.push({ pos: chunk.offset + m.index, name: candidate });
            }
        }
    }

    hits.sort((a, b) => a.pos - b.pos);
    const seen = [];
    for (const h of hits) {
        if (!seen.includes(h.name)) seen.push(h.name);
    }
    return seen;
}

function extractStepNumFromLog(it) {
    if (it && it.step !== undefined && it.step !== null) {
        const n = Number(it.step);
        if (n >= 1 && n <= 5) return n;
    }
    const m = String(it?.text || "").match(/\bStep\s+([1-5])\b/i);
    return m ? Number(m[1]) : null;
}

function getLogClips(it) {
    const out = [];
    if (it && Array.isArray(it.clips)) {
        for (const c of it.clips) {
            if (c && !out.includes(String(c))) out.push(String(c));
        }
    }
    if (it && it.clip && !out.includes(String(it.clip))) {
        out.unshift(String(it.clip));
    }
    if (!out.length && it && it.text) {
        for (const c of extractClipNamesFromText(it.text)) {
            if (!out.includes(c)) out.push(c);
        }
    }
    return out;
}

function getStepClipInfo(s, prog) {
    const clips = [];
    if (Array.isArray(s.active_clips)) {
        for (const c of s.active_clips) {
            if (c && !clips.includes(String(c))) clips.push(String(c));
        }
    }
    if (s.active_clip && !clips.includes(String(s.active_clip))) {
        clips.unshift(String(s.active_clip));
    }
    if (!clips.length && s.detail) {
        for (const c of extractClipNamesFromText(s.detail)) {
            if (!clips.includes(c)) clips.push(c);
        }
    }
    if (!clips.length && prog && Array.isArray(prog.logs)) {
        for (let i = prog.logs.length - 1; i >= 0; i--) {
            const lg = prog.logs[i];
            if (extractStepNumFromLog(lg) === Number(s.step)) {
                const lClips = getLogClips(lg);
                if (lClips.length) {
                    lClips.forEach(c => { if (!clips.includes(c)) clips.push(c); });
                    break;
                }
            }
        }
    }

    let clipIdx = Number(s.clip_index || 0);
    let totalClips = Number(s.total_clips || 0);
    if (!totalClips && s.detail) {
        const m = String(s.detail).match(/\b(\d+)\s*\/\s*(\d+)\b/);
        if (m) {
            clipIdx = Number(m[1]);
            totalClips = Number(m[2]);
        }
    }
    if (!totalClips && prog && prog.total_clips) {
        totalClips = Number(prog.total_clips);
    }
    return { clips, clipIdx, totalClips };
}

function renderV4Steps(prog) {
    const list = document.getElementById("v4-steps-list");
    const elapsedEl = document.getElementById("v4-steps-elapsed");
    if (elapsedEl && prog) elapsedEl.textContent = `${prog.elapsed_sec || 0}s`;
    if (!list || !prog || !prog.steps) return;
    list.innerHTML = prog.steps.map(s => {
        const st = s.status || "pending";
        const icon = st === "done" ? "✓" : st === "running" ? "⏳" : st === "error" ? "✕" : "•";
        const color = st === "done" ? "#047857" : st === "running" ? "#2563eb" : st === "error" ? "#dc2626" : "#4b5563";
        const bg = st === "done" ? "#ecfdf5" : st === "running" ? "#eff6ff" : st === "error" ? "#fef2f2" : "#f9fafb";
        const border = st === "done" ? "#a7f3d0" : st === "running" ? "#bfdbfe" : st === "error" ? "#fecaca" : "#e5e7eb";
        const badgeBg = st === "done" ? "#d1fae5" : st === "running" ? "#dbeafe" : st === "error" ? "#fee2e2" : "#e5e7eb";
        const badgeLabel = st.toUpperCase();
        const barColor = st === "done" ? "#10b981" : st === "error" ? "#ef4444" : "#3b82f6";

        const { clips, clipIdx, totalClips } = getStepClipInfo(s, prog);
        const countBadge = totalClips > 0
            ? `<span style="font-size:9px; font-weight:700; padding:1px 5px; border-radius:999px; background:#ffffff; border:1px solid ${border}; color:${color}; flex-shrink:0;">${clipIdx}/${totalClips}</span>`
            : "";

        let clipPill = `<span style="font-size:9.5px; color:#9ca3af; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${st === "pending" ? "Waiting..." : "All clips"}</span>`;
        if (clips.length) {
            const extra = clips.length > 1 ? ` (+${clips.length - 1})` : "";
            const pillBg = st === "running" ? "#dbeafe" : st === "done" ? "#d1fae5" : st === "error" ? "#fee2e2" : "#f3f4f6";
            const pillTitle = escapeHtml(clips.join(", "));
            clipPill = `<span title="${pillTitle}" style="display:inline-flex; align-items:center; gap:3px; max-width:100%; padding:1px 6px; border-radius:999px; background:${pillBg}; border:1px solid ${border}; color:${color}; font-size:9.5px; font-weight:700; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">🎬 ${escapeHtml(clips[0])}${extra}</span>`;
        }

        const pct = st === "done"
            ? 100
            : (totalClips > 0 && clipIdx > 0 ? Math.min(100, Math.round((clipIdx / totalClips) * 100)) : (st === "running" ? 18 : 0));
        const detailEsc = escapeHtml(s.detail || "");

        return `
        <div data-v4-step="${Number(s.step)}" title="${detailEsc}" style="display:flex; flex-direction:column; justify-content:space-between; gap:3px; padding:5px 8px; border-radius:8px; background:${bg}; border:1px solid ${border}; color:${color}; min-width:0; overflow:hidden;">
            <div style="display:flex; align-items:center; justify-content:space-between; gap:4px; min-width:0;">
                <span style="font-weight:700; font-size:10.5px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; min-width:0;">${icon} ${Number(s.step)}. ${escapeHtml(s.title)}</span>
                <span style="display:flex; align-items:center; gap:3px; flex-shrink:0;">
                    ${countBadge}
                    <span style="font-size:8.5px; font-weight:800; padding:1px 4px; border-radius:4px; background:${badgeBg}; color:${color}; letter-spacing:0.3px;">${badgeLabel}</span>
                </span>
            </div>
            <div style="display:flex; align-items:center; min-width:0; min-height:17px;">
                ${clipPill}
            </div>
            <span style="font-size:9.5px; opacity:0.88; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${detailEsc}</span>
            <div style="height:3px; width:100%; border-radius:999px; background:rgba(15,23,42,0.08); overflow:hidden;">
                <div style="height:100%; width:${pct}%; background:${barColor}; border-radius:999px; transition:width 0.25s ease;"></div>
            </div>
        </div>`;
    }).join("");
}

function updateV4FilterButtons() {
    const wrap = document.getElementById("v4-log-filters");
    if (!wrap) return;
    wrap.querySelectorAll("button[data-v4-step-filter]").forEach(btn => {
        const val = btn.getAttribute("data-v4-step-filter");
        const isActive = (v4LogStepFilter === null && val === "all") || (v4LogStepFilter !== null && Number(val) === v4LogStepFilter);
        btn.style.background = isActive ? "#2563eb" : "#f9fafb";
        btn.style.color = isActive ? "#ffffff" : "#374151";
        btn.style.borderColor = isActive ? "#2563eb" : "#e5e7eb";
    });
}

function setV4LogFilter(step) {
    v4LogStepFilter = step === null || step === undefined ? null : Number(step);
    updateV4FilterButtons();
    v4LastLogSignature = "";
    if (v4LastProgress) {
        renderV4ActivityLog(v4LastProgress);
    }
}

function renderV4ActiveClipsStrip(prog) {
    const strip = document.getElementById("v4-active-clips-strip");
    if (!strip || !prog || !Array.isArray(prog.steps)) return;
    const runningSteps = prog.steps.filter(s => s.status === "running" || s.status === "error");
    const targetSteps = runningSteps.length ? runningSteps : prog.steps.filter(s => s.status === "done");
    const pills = [];
    for (const s of targetSteps) {
        const { clips } = getStepClipInfo(s, prog);
        if (!clips.length) continue;
        const stStyle = V4_STEP_BADGE_STYLES[s.step] || { bg: "#fef3c7", color: "#92400e", border: "#fcd34d" };
        const extra = clips.length > 1 ? ` (+${clips.length - 1})` : "";
        const prefix = s.status === "running" ? "⏳" : s.status === "error" ? "✕" : "✓";
        pills.push(
            `<span title="${escapeHtml(`Step ${s.step}: ${clips.join(', ')}`)}" style="display:inline-flex; align-items:center; gap:3px; max-width:100%; padding:1px 6px; border-radius:999px; background:${stStyle.bg}; border:1px solid ${stStyle.border}; color:${stStyle.color}; font-weight:700; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${prefix} S${Number(s.step)}: 🎬 ${escapeHtml(clips[0])}${extra}</span>`
        );
    }
    if (!pills.length) {
        strip.innerHTML = `<span style="font-weight:700; white-space:nowrap;">Active Clips:</span> <span style="color:#b45309;">Idle — waiting for job</span>`;
        return;
    }
    strip.innerHTML = `<span style="font-weight:700; white-space:nowrap;">Active Clips:</span> ${pills.join("")}`;
}

function renderV4ActivityLog(prog) {
    const logEl = document.getElementById("v4-activity-log");
    const cntEl = document.getElementById("v4-log-count");
    if (!logEl || !prog) return;
    if (!v4LogScrollBound) {
        v4LogScrollBound = true;
        logEl.addEventListener("scroll", () => {
            if (v4SuppressScrollTrack) return;
            if (logEl.scrollHeight <= logEl.clientHeight + 2) return;
            v4LogPinnedToBottom = (logEl.scrollHeight - logEl.scrollTop - logEl.clientHeight) < 40;
        });
    }
    renderV4ActiveClipsStrip(prog);

    let items = Array.isArray(prog.logs) && prog.logs.length ? prog.logs : [];
    if (!items.length && Array.isArray(prog.steps)) {
        items = prog.steps
            .filter(s => s.status !== "pending")
            .map(s => ({
                time: `${prog.elapsed_sec || 0}s`,
                status: s.status,
                step: s.step,
                clip: s.active_clip,
                clips: s.active_clips,
                text: `Step ${s.step} (${s.title}): ${s.detail}`,
            }));
    }
    const totalCount = items.length;
    const filtered = v4LogStepFilter !== null
        ? items.filter(it => extractStepNumFromLog(it) === v4LogStepFilter)
        : items;

    if (!totalCount) {
        v4LastLogSignature = "";
        v4HasRenderedInitialLogs = false;
        const emptyState = prog.active ? "starting" : "waiting";
        if (logEl.dataset.v4EmptyState !== emptyState) {
            logEl.dataset.v4EmptyState = emptyState;
            const placeholder = prog.active
                ? "Starting job..."
                : "Waiting for job — live step-by-step details will appear here as each clip, cut, and overlay runs.";
            logEl.innerHTML = `<div style="color:#6b7280;">${escapeHtml(placeholder)}</div>`;
        }
        if (cntEl) cntEl.textContent = "0 events";
        return;
    }

    delete logEl.dataset.v4EmptyState;
    if (cntEl) {
        cntEl.textContent = v4LogStepFilter !== null
            ? `${filtered.length} / ${totalCount} events`
            : `${totalCount} events`;
    }

    const lastIt = filtered[filtered.length - 1];
    const sig = `${v4LogStepFilter}|${totalCount}|${filtered.length}|${lastIt ? `${lastIt.time}|${lastIt.status}|${lastIt.text}` : "empty"}`;
    if (sig === v4LastLogSignature) return;

    const isInitial = !v4HasRenderedInitialLogs;
    const newJobStarted = Boolean(prog.active && !v4WasActive);
    const prevScrollTop = logEl.scrollTop;
    v4LastLogSignature = sig;

    if (!filtered.length) {
        v4SuppressScrollTrack = true;
        logEl.innerHTML = `<div style="color:#6b7280; padding:6px;">No events for Step ${v4LogStepFilter} yet.</div>`;
        setTimeout(() => { v4SuppressScrollTrack = false; }, 0);
        return;
    }

    v4SuppressScrollTrack = true;
    logEl.innerHTML = filtered.map(it => {
        const icon = it.status === "done" ? "✓" : it.status === "running" ? "⏳" : it.status === "error" ? "✕" : "•";
        const color = it.status === "done" ? "#047857" : it.status === "running" ? "#2563eb" : it.status === "error" ? "#dc2626" : "#374151";
        const stepNum = extractStepNumFromLog(it);
        const stStyle = stepNum ? V4_STEP_BADGE_STYLES[stepNum] : null;
        const stepBadge = stepNum && stStyle
            ? `<span style="display:inline-block; padding:0px 5px; border-radius:4px; background:${stStyle.bg}; border:1px solid ${stStyle.border}; color:${stStyle.color}; font-size:9.5px; font-weight:800; flex-shrink:0;">S${stepNum}</span>`
            : "";

        const clips = getLogClips(it);
        const clipBadge = clips.length
            ? `<span title="${escapeHtml(clips.join(", "))}" style="display:inline-flex; align-items:center; gap:2px; max-width:100%; padding:0px 5px; border-radius:999px; background:#f3f4f6; border:1px solid #d1d5db; color:#111827; font-size:9.5px; font-weight:700; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; flex-shrink:0;">🎬 ${escapeHtml(clips[0])}${clips.length > 1 ? ` (+${clips.length - 1})` : ""}</span>`
            : "";

        return `<div style="padding:4px 6px; border-radius:6px; background:#ffffff; border:1px solid #e5e7eb; color:${color}; line-height:1.35; display:flex; flex-direction:column; gap:2px; min-width:0; overflow-wrap:anywhere; word-break:break-word;">
            <div style="display:flex; align-items:center; flex-wrap:wrap; gap:4px; min-width:0;">
                <span style="color:#9ca3af; flex-shrink:0;">[${escapeHtml(it.time || "0s")}]</span>
                ${stepBadge}
                ${clipBadge}
            </div>
            <div style="min-width:0;">${icon} ${escapeHtml(it.text || "")}</div>
        </div>`;
    }).join("");

    v4HasRenderedInitialLogs = true;
    if (isInitial || v4LogPinnedToBottom || newJobStarted) {
        logEl.scrollTop = logEl.scrollHeight;
        v4LogPinnedToBottom = true;
    } else {
        logEl.scrollTop = Math.min(prevScrollTop, Math.max(0, logEl.scrollHeight - logEl.clientHeight));
    }
    setTimeout(() => { v4SuppressScrollTrack = false; }, 0);
}

function formatV4Eta(sec) {
    const s = Math.max(0, Math.round(sec || 0));
    if (s < 60) return `~${s}s`;
    const m = Math.floor(s / 60);
    const rem = s % 60;
    return rem ? `~${m}m ${rem}s` : `~${m}m`;
}

function updateV4OverallEta(prog) {
    const el = document.getElementById("v4-overall-eta");
    if (!el) return;
    const steps = Array.isArray(prog?.steps) ? prog.steps : [];
    const running = steps.find(s => s.status === "running");
    const doneSteps = steps.filter(s => s.status === "done");
    const nClips = Math.max(1, v4SelectedClips.size || v4Clips.length || 1);
    const nTpls = Math.max(1, v4SelectedTemplates.size || 9);

    if (running) {
        const elapsed = Number(prog?.elapsed_sec || 0);
        const curStep = Number(running.step || 1);
        const idx = Number(running.clip_index || 0);
        const tot = Number(running.total_clips || nClips);
        let remStepSec = 0;
        if (idx > 0 && tot > 0 && idx < tot && elapsed > 2) {
            remStepSec = ((tot - idx) / idx) * elapsed;
        } else {
            remStepSec = Math.max(15, nClips * 1.5);
        }
        // Estimate remaining steps after curStep across all segments
        let remLaterSec = 0;
        if (curStep < 2) remLaterSec += Math.round(nClips * 0.4);
        if (curStep < 3) remLaterSec += Math.round(nClips * 0.6);
        if (curStep < 4) remLaterSec += Math.round(nTpls * 18);
        if (curStep < 5) remLaterSec += Math.round(nClips * 3.5);
        const totalEta = remStepSec + remLaterSec;
        el.style.color = "#1d4ed8";
        el.style.background = "#eff6ff";
        el.style.borderColor = "#93c5fd";
        el.textContent = `⏱ Step ${curStep}/5 (${idx}/${tot}) • Elapsed ${formatV4Eta(elapsed).replace("~", "")} • Overall ETA ${formatV4Eta(totalEta)}`;
        return;
    }

    if (doneSteps.length >= 5) {
        el.style.color = "#047857";
        el.style.background = "#ecfdf5";
        el.style.borderColor = "#6ee7b7";
        el.textContent = `✓ All 5 Steps Done (${prog?.elapsed_sec || 0}s)`;
        return;
    }

    // Idle / ready estimate for all selected segments
    const whisperDone = steps.some(s => s.step === 1 && s.status === "done");
    const estWhisper = whisperDone ? 0 : Math.round(nClips * 18);
    const estXml = Math.round(nTpls * 18 + nClips * 0.8 + (whisperDone ? 0 : estWhisper));
    const estMp4 = Math.round(nTpls * 18 + nClips * 6.0 + (whisperDone ? 0 : estWhisper));
    el.style.color = "#4338ca";
    el.style.background = "#eef2ff";
    el.style.borderColor = "#c7d2fe";
    el.textContent = whisperDone
        ? `⏱ Overall ETA (${nClips} clips, Whisper cached): XML ${formatV4Eta(estXml)} • MP4 ${formatV4Eta(estMp4)}`
        : `⏱ Overall ETA (${nClips} clips, all 5 steps): XML ${formatV4Eta(estXml)} • MP4 ${formatV4Eta(estMp4)}`;
}

async function pollV4ProgressOnce() {
    try {
        const res = await fetch("/api/v4/progress", { cache: "no-store" });
        const prog = await res.json();
        v4LastProgress = prog;
        renderV4Steps(prog);
        renderV4ActivityLog(prog);
        updateV4OverallEta(prog);
        const status = document.getElementById("v4-save-status");
        const hasRunningStep = Boolean(prog && Array.isArray(prog.steps) && prog.steps.some(s => s.status === "running"));
        const isLive = Boolean((prog && prog.active) || hasRunningStep);
        if (isLive && Array.isArray(prog.steps)) {
            const cur = prog.steps.find(s => s.status === "running") || prog.steps[prog.steps.length - 1];
            if (status && cur) {
                const { clips } = getStepClipInfo(cur, prog);
                const clipHint = clips.length ? ` [🎬 ${clips[0]}${clips.length > 1 ? ` +${clips.length - 1}` : ""}]` : "";
                let etaHint = "";
                if (cur.clip_index > 0 && cur.total_clips > 0 && cur.clip_index < cur.total_clips && (prog.elapsed_sec || 0) > 2) {
                    const etaSec = ((cur.total_clips - cur.clip_index) / cur.clip_index) * (prog.elapsed_sec || 0);
                    etaHint = ` • ETA ${formatV4Eta(etaSec)}`;
                }
                status.innerHTML = `<span style="color:#2563eb; font-weight:600;">⏳ Step ${Number(cur.step)}/5 (${prog.elapsed_sec || 0}s${etaHint})${escapeHtml(clipHint)}: ${escapeHtml(cur.detail || "")}</span>`;
            }
            if (!v4ProgressTimer) {
                startV4ProgressPolling(true);
            }
        } else if (prog && !isLive) {
            if (v4WasActive && !v4InFlightAction && status && Array.isArray(prog.steps)) {
                const errStep = prog.steps.find(s => s.status === "error");
                const doneSteps = prog.steps.filter(s => s.status === "done");
                if (errStep) {
                    status.innerHTML = `<span style="color:#dc2626; font-weight:600;">✕ Step ${Number(errStep.step)}/5 failed (${prog.elapsed_sec || 0}s): ${escapeHtml(errStep.detail || "")}</span>`;
                } else if (doneSteps.length) {
                    const lastDone = doneSteps[doneSteps.length - 1];
                    status.innerHTML = `<span style="color:#047857; font-weight:600;">✓ Completed (${prog.elapsed_sec || 0}s): ${escapeHtml(lastDone.detail || "Done")}</span>`;
                    const s1Done = prog.steps.find(s => s.step === 1 && s.status === "done");
                    const s2Done = prog.steps.find(s => s.step === 2 && s.status === "done");
                    const s3Pending = prog.steps.find(s => s.step === 3 && s.status === "pending");
                    const modalEl = document.getElementById("v4-plan-modal");
                    if (s1Done && s2Done && s3Pending && modalEl && modalEl.style.display !== "flex" && typeof openV4ContentPlanModal === "function") {
                        openV4ContentPlanModal();
                    }
                }
            }
            if (v4ProgressTimer && !v4InFlightAction) {
                stopV4ProgressPolling();
            }
        }
        v4WasActive = isLive;
    } catch (_) {}
}

function startV4ProgressPolling(skipImmediate = false) {
    stopV4ProgressPolling();
    if (!skipImmediate) {
        pollV4ProgressOnce();
    }
    v4ProgressTimer = setInterval(pollV4ProgressOnce, 1000);
}

function stopV4ProgressPolling() {
    if (v4ProgressTimer) {
        clearInterval(v4ProgressTimer);
        v4ProgressTimer = null;
    }
}

async function saveV4Plan(exportMode) {
    const tEl = document.getElementById("v4-story-title");
    const sEl = document.getElementById("v4-story-subtitle");
    const title = tEl?.value || "";
    const sub = sEl?.value || "";
    const status = document.getElementById("v4-save-status");
    if (status) status.innerHTML = `<span style="color:#2563eb;">Running Whisper Large-v3-Turbo & ${escapeHtml(exportMode)} export...</span>`;
    v4InFlightAction = true;
    startV4ProgressPolling();
    try {
        const res = await fetch("/api/v4/execute", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                group_id: v4ActiveGroupId,
                selected_templates: Array.from(v4SelectedTemplates),
                selected_clips: Array.from(v4SelectedClips),
                source_folder: v4SourceFolder,
                toggles: v4Toggles,
                story_title: title,
                story_subtitle: sub,
                overlay_times: v4OverlayTimes,
                overlay_texts: v4OverlayTexts,
                export_mode: exportMode,
            }),
        });
        const data = await res.json();
        if (data.status === "success") {
            if (tEl && data.story_title) tEl.value = data.story_title;
            if (sEl && data.story_subtitle) sEl.value = data.story_subtitle;
            const extra = data.output_file ? ` → ${escapeHtml(data.output_file.split("\\").pop())} (${data.clip_count} clips, ${data.v4_overlays_count ?? 0} live V4 overlays)` : "";
            if (status) status.innerHTML = `<span style="color:#047857; font-weight:600;">✓ Exported${extra}</span>`;
            const doneModal = document.getElementById("v4-export-done-modal");
            const doneMsg = document.getElementById("v4-export-done-msg");
            if (doneMsg && data.output_file) {
                const fname = data.output_file.split("\\").pop();
                doneMsg.innerHTML = `Saved <strong>${escapeHtml(fname)}</strong> (${data.clip_count} clips, ${data.v4_overlays_count ?? 0} Motion Director overlays) to <code>final_export/</code>.`;
            }
            if (doneModal) doneModal.style.display = "flex";
        } else {
            if (status) status.innerHTML = `<span style="color:#dc2626; font-weight:600;">✕ ${escapeHtml(data.message || "Export failed")}</span>`;
        }
    } catch (e) {
        if (status) status.innerHTML = `<span style="color:#dc2626;">✕ Error: ${escapeHtml(e)}</span>`;
    } finally {
        v4InFlightAction = false;
        stopV4ProgressPolling();
        pollV4ProgressOnce();
    }
}

function openV4RepoModal(repoKey) {
    const repo = v4RepoCatalog[repoKey];
    const modal = document.getElementById("v4-repo-modal");
    if (!repo || !modal) return;
    v4ActiveRepoKey = repoKey;
    v4RepoDraftSet = new Set(
        repo.items.filter(it => v4SelectedTemplates.has(it.id)).map(it => it.id)
    );
    const tEl = document.getElementById("v4-repo-modal-title");
    const dEl = document.getElementById("v4-repo-modal-desc");
    if (tEl) tEl.textContent = repo.name;
    if (dEl) dEl.textContent = repo.description;
    renderV4RepoModal();
    modal.style.display = "flex";
}

function renderV4RepoModal() {
    const repo = v4RepoCatalog[v4ActiveRepoKey];
    const list = document.getElementById("v4-repo-modal-list");
    const cnt = document.getElementById("v4-repo-modal-count");
    if (!repo || !list) return;
    if (cnt) cnt.textContent = `${v4RepoDraftSet.size} / ${repo.items.length}`;
    list.innerHTML = repo.items.map(it => {
        const checked = v4RepoDraftSet.has(it.id) ? "checked" : "";
        return `
        <label style="display:flex; align-items:center; justify-content:space-between; gap:8px; padding:7px 10px; border-radius:8px; background:#ffffff; border:1px solid #e5e7eb; cursor:pointer; font-size:12px; color:#111827;">
            <span style="display:flex; align-items:center; gap:7px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">
                <input type="checkbox" ${checked} onchange="toggleV4RepoItem('${it.id}', this.checked)" style="accent-color:#c2410c;">
                <span title="${it.label}" style="overflow:hidden; text-overflow:ellipsis;">${it.label}</span>
            </span>
            <span style="font-size:9.5px; color:#9a3412; background:#ffedd5; padding:1px 6px; border-radius:5px; flex-shrink:0;">${it.category}</span>
        </label>`;
    }).join("");
}

function toggleV4RepoItem(itemId, checked) {
    if (checked) v4RepoDraftSet.add(itemId);
    else v4RepoDraftSet.delete(itemId);
    const repo = v4RepoCatalog[v4ActiveRepoKey];
    const cnt = document.getElementById("v4-repo-modal-count");
    if (cnt && repo) cnt.textContent = `${v4RepoDraftSet.size} / ${repo.items.length}`;
}

function selectAllV4RepoItems(state) {
    const repo = v4RepoCatalog[v4ActiveRepoKey];
    if (!repo) return;
    v4RepoDraftSet.clear();
    if (state) repo.items.forEach(it => v4RepoDraftSet.add(it.id));
    renderV4RepoModal();
}

function saveV4RepoModal() {
    const repo = v4RepoCatalog[v4ActiveRepoKey];
    if (repo) {
        repo.items.forEach(it => v4SelectedTemplates.delete(it.id));
        v4RepoDraftSet.forEach(id => v4SelectedTemplates.add(id));
    }
    renderV4Groups();
    renderV4GroupDetails();
    renderV4SelectedMix();
    closeV4RepoModal();
}

function closeV4RepoModal() {
    const modal = document.getElementById("v4-repo-modal");
    if (modal) modal.style.display = "none";
    v4ActiveRepoKey = null;
}

window.initV4Studio = initV4Studio;
window.selectV4Group = selectV4Group;
window.setV4GroupSelection = setV4GroupSelection;
window.setAllV4Templates = setAllV4Templates;
window.openV4RepoModal = openV4RepoModal;
window.toggleV4RepoItem = toggleV4RepoItem;
window.selectAllV4RepoItems = selectAllV4RepoItems;
window.saveV4RepoModal = saveV4RepoModal;
window.closeV4RepoModal = closeV4RepoModal;
window.toggleV4Template = toggleV4Template;
window.removeV4FromMix = removeV4FromMix;
window.loadV4Folder = loadV4Folder;
window.toggleV4Clip = toggleV4Clip;
window.selectAllV4Clips = selectAllV4Clips;
window.openV4ExportFolder = openV4ExportFolder;
window.analyzeV4Clips = analyzeV4Clips;
window.saveV4Plan = saveV4Plan;
window.setV4LogFilter = setV4LogFilter;

// =========================================================================
// TAB 5: v4.0 EFFECTS PREVIEW (LIVE ACTION SHOWCASE)
// =========================================================================
let v4PreviewCatalog = [];
let v4PreviewGroups = [];
let v4PreviewGroupFilter = "all";
let v4PreviewActiveId = null;
let v4PreviewBackdrop = "sample";
let v4PreviewRequestSeq = 0;
let v4Favorites = new Set();
let v4FavoritesLoaded = false;

async function loadV4Favorites() {
    if (v4FavoritesLoaded) return;
    try {
        const res = await fetch("/api/v4/favorites");
        const data = await res.json();
        if (data.status === "success" && Array.isArray(data.favorites)) {
            v4Favorites = new Set(data.favorites);
            v4FavoritesLoaded = true;
            updateV4FavoriteBadges();
            renderV4GroupDetails();
            renderV4SelectedMix();
        }
    } catch (err) {
        console.error("Failed to load favorites", err);
    }
}

async function persistV4Favorites() {
    try {
        await fetch("/api/v4/favorites", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ favorites: Array.from(v4Favorites) }),
        });
    } catch (err) {
        console.error("Failed to save favorites", err);
    }
}

function updateV4FavoriteBadges() {
    const cnt = v4Favorites.size;
    const b1 = document.getElementById("v4p-apply-favs-btn");
    const b2 = document.getElementById("v4-apply-favs-btn");
    if (b1) b1.textContent = `★ Apply Favourites (${cnt})`;
    if (b2) b2.textContent = `★ Favourites (${cnt})`;
    updateV4PreviewFavButton();
}

function updateV4PreviewFavButton() {
    const btn = document.getElementById("v4p-fav-btn");
    if (!btn || !v4PreviewActiveId) return;
    const isFav = v4Favorites.has(v4PreviewActiveId);
    btn.textContent = isFav ? "★ Favourited" : "☆ Favourite";
    btn.style.background = isFav ? "#f59e0b" : "#fffbeb";
    btn.style.color = isFav ? "#ffffff" : "#b45309";
    btn.style.borderColor = isFav ? "#d97706" : "#fcd34d";
}

function toggleV4PreviewFavorite(optId) {
    const id = optId || v4PreviewActiveId;
    if (!id) return;
    if (v4Favorites.has(id)) {
        v4Favorites.delete(id);
    } else {
        v4Favorites.add(id);
    }
    updateV4FavoriteBadges();
    renderV4PreviewFilters();
    renderV4PreviewList();
    persistV4Favorites();
}

function applyV4Favorites() {
    if (!v4Favorites.size) {
        const statusEl = document.getElementById("v4p-status");
        if (statusEl) statusEl.textContent = "No favourites tagged yet — click ☆ on any effect first.";
        return;
    }
    v4SelectedTemplates.clear();
    v4Favorites.forEach(id => v4SelectedTemplates.add(id));
    Object.keys(v4OverlayTimes).forEach(k => { if (!v4Favorites.has(k)) delete v4OverlayTimes[k]; });
    Object.keys(v4OverlayTexts).forEach(k => { if (!v4Favorites.has(k)) delete v4OverlayTexts[k]; });
    updateV4PreviewPickedBadge();
    updateV4PreviewUseButton();
    updateV4PreviewPinBadge();
    renderV4PreviewList();
    renderV4Timeline();
    renderV4Groups();
    renderV4GroupDetails();
    renderV4SelectedMix();
    const statusEl = document.getElementById("v4p-status");
    if (statusEl) statusEl.textContent = `★ Kept only ${v4Favorites.size} favourite effect(s) in Style Studio`;
}

async function initV4EffectsPreview() {
    if (!v4Groups.length) {
        await initV4Studio();
    }
    await loadV4Favorites();
    const listEl = document.getElementById("v4p-effects-list");
    if (!v4PreviewCatalog.length) {
        if (listEl) {
            listEl.innerHTML = `<div style="padding:12px; font-size:12px; color:#6b7280;">Loading v4.1 effects catalog...</div>`;
        }
        try {
            const res = await fetch("/api/v4/effects-catalog");
            const data = await res.json();
            if (data.status === "success") {
                v4PreviewCatalog = data.effects || [];
                v4PreviewGroups = data.groups || [];
            }
        } catch (err) {
            console.error("Effects catalog load failed", err);
        }
    }
    updateV4PreviewPickedBadge();
    syncV4PreviewTextFromStudio();
    renderV4PreviewFilters();
    renderV4PreviewList();
    await loadV4TimelineClips();
    bindV4TimelineEvents();

    if (!v4PreviewActiveId && v4PreviewCatalog.length) {
        const firstInstant = v4PreviewCatalog.find(e => e.instant) || v4PreviewCatalog[0];
        if (firstInstant) selectV4PreviewEffect(firstInstant.id);
    } else if (v4PreviewActiveId) {
        updateV4PreviewUseButton();
    }

    // Resume live progress box if a full-preview build is already active on the backend
    try {
        const pr = await fetch("/api/v4/full-preview-progress", { cache: "no-store" });
        if (pr.ok) {
            const p = await pr.json();
            if (p && p.active) {
                resumeV4FullPreviewPolling();
            }
        }
    } catch (_) {}
}

function resumeV4FullPreviewPolling() {
    if (v4PreviewTimer) clearInterval(v4PreviewTimer);
    const loadEl = document.getElementById("v4p-loading");
    const progBox = document.getElementById("v4p-progress-box");
    const progStep = document.getElementById("v4p-prog-step");
    const progCount = document.getElementById("v4p-prog-count");
    const progBar = document.getElementById("v4p-prog-bar");
    const progLogs = document.getElementById("v4p-prog-logs");
    const loadSubEl = document.getElementById("v4p-loading-sub");
    const fullBtn = document.getElementById("v4p-full-btn");
    if (loadEl) loadEl.style.display = "flex";
    if (progBox) progBox.style.display = "block";
    if (fullBtn) {
        fullBtn.style.background = "#7c3aed";
        fullBtn.textContent = "⏳ Building Full Edit...";
    }
    const t0 = Date.now();
    const tick = async () => {
        const s = Math.floor((Date.now() - t0) / 1000);
        try {
            const r = await fetch("/api/v4/full-preview-progress", { cache: "no-store" });
            if (!r.ok) return;
            const p = await r.json();
            let etaTxt = "";
            if (p.current > 0 && p.total > 0 && p.current < p.total && s > 2) {
                etaTxt = ` • ETA ${formatV4Eta(((p.total - p.current) / p.current) * s)}`;
            }
            if (progStep && p.step) progStep.textContent = `${p.step} (${s}s${etaTxt})`;
            if (progCount) progCount.textContent = `${p.current || 0}/${p.total || 0}${etaTxt}`;
            if (progBar) {
                const pct = p.total > 0 ? Math.min(100, Math.round((p.current / p.total) * 100)) : 8;
                progBar.style.width = `${pct}%`;
            }
            if (loadSubEl && p.detail) loadSubEl.textContent = p.detail;
            if (progLogs && Array.isArray(p.logs)) {
                progLogs.innerHTML = p.logs.map(l => `<div>${escapeHtml(l)}</div>`).join("");
                progLogs.scrollTop = progLogs.scrollHeight;
            }
            if (!p.active) {
                clearInterval(v4PreviewTimer);
                v4PreviewTimer = null;
                if (fullBtn) {
                    fullBtn.style.background = "#059669";
                    fullBtn.textContent = "▶ Play Full Edit";
                }
                if (loadEl) loadEl.style.display = "none";
                if (progBox) progBox.style.display = "none";
            }
        } catch (_) {}
    };
    tick();
    v4PreviewTimer = setInterval(tick, 1000);
}

function updateV4PreviewPickedBadge() {
    const badge = document.getElementById("v4p-picked-badge");
    if (badge) {
        badge.textContent = `${v4SelectedTemplates.size} picked in Studio`;
    }
}

function setV4PreviewGroupFilter(groupId) {
    v4PreviewGroupFilter = groupId || "all";
    renderV4PreviewFilters();
    renderV4PreviewList();
}

function renderV4PreviewFilters() {
    const box = document.getElementById("v4p-group-filters");
    if (!box) return;
    const total = v4PreviewCatalog.length;
    const pills = [
        { id: "all", name: `All (${total})` },
        { id: "favorites", name: `★ Favourites (${v4Favorites.size})` },
    ].concat(
        v4PreviewGroups.map(g => ({ id: g.id, name: `${g.name.split(" ")[0].replace(/,+$/, "")} (${g.count})` }))
    );
    box.innerHTML = pills.map(p => {
        const active = v4PreviewGroupFilter === p.id;
        const activeBg = p.id === "favorites" ? "#d97706" : "#6d28d9";
        const idleBg = p.id === "favorites" ? "#fffbeb" : "#f9fafb";
        const idleColor = p.id === "favorites" ? "#b45309" : "#374151";
        const idleBorder = p.id === "favorites" ? "#fcd34d" : "#e5e7eb";
        return `<button type="button" onclick="setV4PreviewGroupFilter('${p.id}')" style="padding:3px 9px; border-radius:999px; border:1px solid ${active ? activeBg : idleBorder}; background:${active ? activeBg : idleBg}; color:${active ? "#ffffff" : idleColor}; font-size:10.5px; font-weight:700; cursor:pointer;">${p.name}</button>`;
    }).join("");
}

function getFilteredV4PreviewEffects() {
    const q = (document.getElementById("v4p-search")?.value || "").trim().toLowerCase();
    return v4PreviewCatalog.filter(e => {
        if (v4PreviewGroupFilter === "favorites" && !v4Favorites.has(e.id)) return false;
        if (v4PreviewGroupFilter !== "all" && v4PreviewGroupFilter !== "favorites" && e.group_id !== v4PreviewGroupFilter) return false;
        if (!q) return true;
        return (
            (e.label || "").toLowerCase().includes(q) ||
            (e.id || "").toLowerCase().includes(q) ||
            (e.engine_label || "").toLowerCase().includes(q) ||
            (e.group_name || "").toLowerCase().includes(q) ||
            (e.description || "").toLowerCase().includes(q)
        );
    });
}

function renderV4PreviewList() {
    const listEl = document.getElementById("v4p-effects-list");
    const countEl = document.getElementById("v4p-list-count");
    if (!listEl) return;

    const items = getFilteredV4PreviewEffects();
    if (countEl) countEl.textContent = `${items.length} / ${v4PreviewCatalog.length}`;

    if (!items.length) {
        listEl.innerHTML = `<div style="padding:12px; font-size:12px; color:#6b7280;">No matching effects found.</div>`;
        return;
    }

    listEl.innerHTML = items.map(e => {
        const isActive = e.id === v4PreviewActiveId;
        const isPicked = v4SelectedTemplates.has(e.id);
        const isFav = v4Favorites.has(e.id);
        const pinLabel = v4OverlayTimes[e.id] !== undefined ? formatV4SecToTimecode(v4OverlayTimes[e.id]) : "";
        const safeIdArg = e.id.replace(/'/g, "\\'");
        const cardBg = isActive ? "#eff6ff" : (isFav ? "#fef9c3" : "#ffffff");
        const cardBorder = isActive ? "#2563eb" : (isFav ? "#facc15" : "#e5e7eb");
        return `<div onclick="selectV4PreviewEffect('${safeIdArg}')" style="text-align:left; padding:8px 10px; border-radius:9px; border:1px solid ${cardBorder}; background:${cardBg}; cursor:pointer; display:flex; justify-content:space-between; align-items:center; gap:8px;">
            <div style="min-width:0;">
                <div style="font-size:12px; font-weight:700; color:#111827; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${e.label}</div>
                <div style="font-size:10.5px; color:#6b7280; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${e.id} • ${e.engine_label}</div>
            </div>
            <div style="display:flex; align-items:center; gap:4px; flex-shrink:0;">
                <button type="button" onclick="event.stopPropagation(); toggleV4PreviewFavorite('${safeIdArg}')" title="${isFav ? "Remove from Favourites" : "Add to Favourites"}" style="border:none; background:transparent; cursor:pointer; font-size:14px; line-height:1; padding:1px 3px; color:${isFav ? "#f59e0b" : "#9ca3af"};">${isFav ? "★" : "☆"}</button>
                ${pinLabel ? `<span title="Pinned timeline start" style="font-size:10px; font-weight:700; color:#0369a1; background:#e0f2fe; padding:1px 6px; border-radius:999px; font-family:monospace;">🕒 ${pinLabel}</span>` : ""}
                ${e.instant ? `<span title="Cached & ready" style="font-size:10px; font-weight:700; color:#b45309; background:#fef3c7; padding:1px 6px; border-radius:999px;">⚡</span>` : ""}
                ${isPicked ? `<span style="font-size:10px; font-weight:700; color:#047857; background:#d1fae5; padding:1px 6px; border-radius:999px;">✓ Picked</span>` : ""}
            </div>
        </div>`;
    }).join("");
}

function updateV4PreviewUseButton() {
    const btn = document.getElementById("v4p-use-btn");
    if (!btn || !v4PreviewActiveId) return;
    const picked = v4SelectedTemplates.has(v4PreviewActiveId);
    btn.textContent = picked ? "✓ Picked in Style Studio (Click to Remove)" : "+ Use in Style Studio";
    btn.style.background = picked ? "#059669" : "#6d28d9";
}

let v4PreviewAbortCtrl = null;
let v4PreviewTimer = null;
let v4FullEditMode = false;

async function playV4FullEdit() {
    v4FullEditMode = true;
    if (v4SelectedClips.size === 0 && v4Clips.length > 0 && typeof selectAllV4Clips === "function") {
        selectAllV4Clips(true);
    }
    if (v4PreviewAbortCtrl) {
        try { v4PreviewAbortCtrl.abort(); } catch (_) {}
    }
    v4PreviewAbortCtrl = new AbortController();
    if (v4PreviewTimer) {
        clearInterval(v4PreviewTimer);
        v4PreviewTimer = null;
    }

    const titleEl = document.getElementById("v4p-active-title");
    const metaEl = document.getElementById("v4p-active-meta");
    const statusEl = document.getElementById("v4p-status");
    const videoEl = document.getElementById("v4p-video");
    const phEl = document.getElementById("v4p-placeholder");
    const loadEl = document.getElementById("v4p-loading");
    const loadSubEl = document.getElementById("v4p-loading-sub");
    const fullBtn = document.getElementById("v4p-full-btn");

    if (titleEl) titleEl.textContent = "Full Timeline Edit Preview";
    if (metaEl) metaEl.textContent = `${v4SelectedClips.size || "All"} clips • ${v4SelectedTemplates.size} Motion Director effects • Plays once (no loop)`;
    if (statusEl) statusEl.textContent = "Building full timeline preview...";
    if (phEl) phEl.style.display = "none";
    if (loadEl) loadEl.style.display = "flex";
    if (fullBtn) {
        fullBtn.style.background = "#7c3aed";
        fullBtn.textContent = "⏳ Building Full Edit...";
    }

    const progBox = document.getElementById("v4p-progress-box");
    const progStep = document.getElementById("v4p-prog-step");
    const progCount = document.getElementById("v4p-prog-count");
    const progBar = document.getElementById("v4p-prog-bar");
    const progLogs = document.getElementById("v4p-prog-logs");
    if (progBox) progBox.style.display = "block";
    if (progStep) progStep.textContent = "Step 1/4: Preparing...";
    if (progCount) progCount.textContent = "0/0";
    if (progBar) progBar.style.width = "4%";
    if (progLogs) progLogs.innerHTML = "";

    const tStart = Date.now();
    const updateSpinText = async () => {
        const s = Math.floor((Date.now() - tStart) / 1000);
        try {
            const pr = await fetch("/api/v4/full-preview-progress");
            if (pr.ok) {
                const p = await pr.json();
                let etaTxt = "";
                if (p.current > 0 && p.total > 0 && p.current < p.total && s > 2) {
                    etaTxt = ` • ETA ${formatV4Eta(((p.total - p.current) / p.current) * s)}`;
                } else if (p.step && p.step.includes("Step 4/4")) {
                    const estStep4 = Math.max(45, Math.round((v4TimelineTotalSec || 300) * 0.30));
                    etaTxt = ` • ETA ${formatV4Eta(Math.max(10, estStep4 - s))}`;
                }
                if (progStep && p.step) progStep.textContent = `${p.step} (${s}s${etaTxt})`;
                if (progCount) progCount.textContent = `${p.current || 0}/${p.total || 0}${etaTxt}`;
                if (progBar) {
                    const pct = p.total > 0 ? Math.min(100, Math.round((p.current / p.total) * 100)) : 8;
                    progBar.style.width = `${pct}%`;
                }
                if (loadSubEl && p.detail) loadSubEl.textContent = p.detail;
                if (progLogs && Array.isArray(p.logs)) {
                    progLogs.innerHTML = p.logs.map(l => `<div>${escapeHtml(l)}</div>`).join("");
                    progLogs.scrollTop = progLogs.scrollHeight;
                }
                return;
            }
        } catch (_) {}
        if (loadSubEl) loadSubEl.textContent = `Stitching ${v4SelectedClips.size || "selected"} clips & compositing ${v4SelectedTemplates.size} Motion Director effects... (${s}s)`;
    };
    updateSpinText();
    v4PreviewTimer = setInterval(updateSpinText, 1000);

    const seq = ++v4PreviewRequestSeq;
    const storyTitle = (document.getElementById("v4-story-title")?.value || "").trim();
    const storySub = (document.getElementById("v4-story-subtitle")?.value || "").trim();

    try {
        const res = await fetch("/api/v4/full-preview", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            signal: v4PreviewAbortCtrl.signal,
            body: JSON.stringify({
                group_id: v4ActiveGroupId || "travel_vlog",
                selected_templates: Array.from(v4SelectedTemplates),
                selected_clips: Array.from(v4SelectedClips),
                source_folder: v4SourceFolder || "",
                toggles: v4Toggles || { ambient_wings: true },
                story_title: storyTitle,
                story_subtitle: storySub,
                overlay_times: v4OverlayTimes,
                overlay_texts: v4OverlayTexts,
            }),
        });
        const data = await res.json();
        if (seq !== v4PreviewRequestSeq) return;
        if (!res.ok || data.status !== "success") {
            throw new Error(data.detail || data.message || "Full preview failed");
        }
        if (videoEl) {
            videoEl.loop = false;
            videoEl.muted = false;
            videoEl.ontimeupdate = () => {
                if (v4FullEditMode && !v4TimelineDragging && isFinite(videoEl.currentTime)) {
                    setV4PlayheadSec(videoEl.currentTime, true);
                }
            };
            let fullRetryCount = 0;
            videoEl.onerror = () => {
                if (fullRetryCount < 1) {
                    fullRetryCount += 1;
                    if (statusEl) statusEl.textContent = "Reloading full edit stream...";
                    setTimeout(() => {
                        videoEl.src = `${data.video_url}?t=${Date.now()}`;
                        videoEl.load();
                        videoEl.play().catch(() => {});
                    }, 600);
                    return;
                }
                if (statusEl) statusEl.textContent = "Video decode error for full edit";
            };
            videoEl.src = `${data.video_url}?t=${Date.now()}`;
            videoEl.style.display = "block";
            videoEl.load();
            videoEl.play().catch(() => {});
        }
        if (statusEl) {
            const mins = Math.floor(data.duration / 60);
            const secs = Math.round(data.duration % 60).toString().padStart(2, "0");
            statusEl.textContent = `${data.cached ? "⚡ Cached" : "🎬 Rendered"} • Full Edit ${mins}:${secs} • 1280x720 30fps`;
        }
    } catch (err) {
        if (err && err.name === "AbortError") return;
        if (seq !== v4PreviewRequestSeq) return;
        if (statusEl) statusEl.textContent = `Error: ${err.message}`;
    } finally {
        if (seq === v4PreviewRequestSeq) {
            if (v4PreviewTimer) {
                clearInterval(v4PreviewTimer);
                v4PreviewTimer = null;
            }
            if (loadEl) loadEl.style.display = "none";
            if (fullBtn) {
                fullBtn.style.background = "#059669";
                fullBtn.textContent = "▶ Play Full Edit";
            }
        }
    }
}

async function selectV4PreviewEffect(effectId) {
    v4FullEditMode = false;
    const progBoxReset = document.getElementById("v4p-progress-box");
    if (progBoxReset) progBoxReset.style.display = "none";
    const videoElReset = document.getElementById("v4p-video");
    if (videoElReset) {
        videoElReset.loop = true;
        videoElReset.muted = true;
        videoElReset.ontimeupdate = null;
    }
    const eff = v4PreviewCatalog.find(e => e.id === effectId);
    if (!eff) return;
    v4PreviewActiveId = effectId;
    updateV4PreviewPinBadge();
    const perTxt = v4OverlayTexts[effectId];
    if (perTxt) {
        const ct = document.getElementById("v4p-custom-title");
        const cs = document.getElementById("v4p-custom-subtitle");
        if (ct && perTxt.title !== undefined) ct.value = perTxt.title;
        if (cs && perTxt.subtitle !== undefined) cs.value = perTxt.subtitle;
    }
    renderV4PreviewList();
    updateV4PreviewUseButton();
    updateV4PreviewFavButton();

    if (v4PreviewAbortCtrl) {
        try { v4PreviewAbortCtrl.abort(); } catch (_) {}
    }
    v4PreviewAbortCtrl = new AbortController();
    if (v4PreviewTimer) {
        clearInterval(v4PreviewTimer);
        v4PreviewTimer = null;
    }

    const titleEl = document.getElementById("v4p-active-title");
    const metaEl = document.getElementById("v4p-active-meta");
    const statusEl = document.getElementById("v4p-status");
    const videoEl = document.getElementById("v4p-video");
    const phEl = document.getElementById("v4p-placeholder");
    const loadEl = document.getElementById("v4p-loading");
    const loadSubEl = document.getElementById("v4p-loading-sub");

    if (titleEl) titleEl.textContent = eff.label;
    if (metaEl) metaEl.textContent = `${eff.group_name} • ${eff.engine_label} • ID: ${eff.id}`;
    if (statusEl) statusEl.textContent = `Loading ${eff.id} (${v4PreviewBackdrop})...`;
    if (phEl) phEl.style.display = "none";
    if (loadEl) loadEl.style.display = "flex";
    const tStart = Date.now();
    const updateSpinText = () => {
        const s = Math.floor((Date.now() - tStart) / 1000);
        if (loadSubEl) loadSubEl.textContent = `Rendering ${eff.label} onto ${v4PreviewBackdrop} backdrop... (${s}s)`;
    };
    updateSpinText();
    v4PreviewTimer = setInterval(updateSpinText, 1000);

    const seq = ++v4PreviewRequestSeq;
    const customTitleEl = document.getElementById("v4p-custom-title");
    const customSubEl = document.getElementById("v4p-custom-subtitle");
    const storyTitle = (customTitleEl?.value ?? document.getElementById("v4-story-title")?.value ?? "").trim();
    const storySub = (customSubEl?.value ?? document.getElementById("v4-story-subtitle")?.value ?? "").trim();

    try {
        const res = await fetch("/api/v4/effect-preview", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            signal: v4PreviewAbortCtrl.signal,
            body: JSON.stringify({
                effect_id: eff.id,
                source: eff.source,
                backdrop: v4PreviewBackdrop,
                title: storyTitle,
                subtitle: storySub,
            }),
        });
        const data = await res.json();
        if (seq !== v4PreviewRequestSeq) return;

        if (!res.ok || data.status !== "success") {
            throw new Error(data.detail || data.message || "Preview failed");
        }
        eff.instant = true;
        renderV4PreviewList();
        if (videoEl) {
            videoEl.onerror = () => {
                if (statusEl) statusEl.textContent = `Video decode error for ${eff.id}`;
            };
            videoEl.src = `${data.video_url}?t=${Date.now()}`;
            videoEl.style.display = "block";
            videoEl.load();
            videoEl.play().catch(() => {});
        }
        if (statusEl) {
            statusEl.textContent = `${data.cached ? "⚡ Cached" : "🎬 Rendered"} • ${data.duration}s • 1280x720 30fps`;
        }
    } catch (err) {
        if (err && err.name === "AbortError") return;
        if (seq !== v4PreviewRequestSeq) return;
        if (statusEl) statusEl.textContent = `Error: ${err.message}`;
        if (phEl) {
            phEl.style.display = "block";
            phEl.innerHTML = `<div style="color:#fca5a5; font-weight:700;">Could not render preview for ${eff.id}</div><div style="font-size:12px; color:#cbd5e1; margin-top:4px;">${err.message}</div>`;
        }
    } finally {
        if (seq === v4PreviewRequestSeq) {
            if (v4PreviewTimer) {
                clearInterval(v4PreviewTimer);
                v4PreviewTimer = null;
            }
            if (loadEl) loadEl.style.display = "none";
        }
    }
}

function setV4PreviewBackdrop(mode) {
    v4PreviewBackdrop = mode || "sample";
    document.querySelectorAll("[data-v4p-bg]").forEach(btn => {
        const active = btn.getAttribute("data-v4p-bg") === v4PreviewBackdrop;
        btn.style.background = active ? "#2563eb" : "#ffffff";
        btn.style.color = active ? "#ffffff" : "#374151";
        btn.style.borderColor = active ? "#2563eb" : "#d1d5db";
    });
    if (v4PreviewActiveId) {
        selectV4PreviewEffect(v4PreviewActiveId);
    }
}

function stepV4Preview(delta) {
    const items = getFilteredV4PreviewEffects();
    if (!items.length) return;
    const idx = items.findIndex(e => e.id === v4PreviewActiveId);
    const nextIdx = idx < 0 ? 0 : (idx + delta + items.length) % items.length;
    selectV4PreviewEffect(items[nextIdx].id);
}

function toggleV4PreviewUse() {
    if (!v4PreviewActiveId) return;
    if (v4SelectedTemplates.has(v4PreviewActiveId)) {
        v4SelectedTemplates.delete(v4PreviewActiveId);
    } else {
        v4SelectedTemplates.add(v4PreviewActiveId);
    }
    updateV4PreviewPickedBadge();
    updateV4PreviewUseButton();
    renderV4PreviewList();
    renderV4Groups();
    renderV4GroupDetails();
    renderV4SelectedMix();
}

function syncV4PreviewTextFromStudio() {
    const tStudio = document.getElementById("v4-story-title")?.value || "";
    const sStudio = document.getElementById("v4-story-subtitle")?.value || "";
    const tPrev = document.getElementById("v4p-custom-title");
    const sPrev = document.getElementById("v4p-custom-subtitle");
    if (tPrev && !tPrev.value && tStudio) tPrev.value = tStudio;
    if (sPrev && !sPrev.value && sStudio) sPrev.value = sStudio;
}

function updateV4PreviewPinBadge() {
    const badge = document.getElementById("v4p-pin-badge");
    if (!badge) return;
    if (v4PreviewActiveId && v4OverlayTimes[v4PreviewActiveId] !== undefined) {
        const sec = v4OverlayTimes[v4PreviewActiveId];
        const clip = findV4ClipAtTime(sec);
        badge.textContent = `📍 Pinned @ ${formatV4SecToTimecode(sec)}${clip ? ` (${clip.name})` : ""}`;
        badge.style.background = "#dbeafe";
        badge.style.color = "#1d4ed8";
        badge.style.borderColor = "#93c5fd";
    } else {
        badge.textContent = "🤖 Auto (Content-Aware)";
        badge.style.background = "#e0f2fe";
        badge.style.color = "#0369a1";
        badge.style.borderColor = "#bae6fd";
    }
}

function applyV4PreviewText() {
    const tPrev = document.getElementById("v4p-custom-title")?.value || "";
    const sPrev = document.getElementById("v4p-custom-subtitle")?.value || "";
    const tStudio = document.getElementById("v4-story-title");
    const sStudio = document.getElementById("v4-story-subtitle");
    if (tStudio) tStudio.value = tPrev;
    if (sStudio) sStudio.value = sPrev;
    if (v4PreviewActiveId) {
        if (tPrev.trim() || sPrev.trim()) {
            v4OverlayTexts[v4PreviewActiveId] = { title: tPrev.trim(), subtitle: sPrev.trim() };
        } else {
            delete v4OverlayTexts[v4PreviewActiveId];
        }
        selectV4PreviewEffect(v4PreviewActiveId);
    }
}

// =========================================================================
// INTERACTIVE ZOOMABLE MULTI-CLIP TIMELINE + DRAGGABLE PLAYHEAD
// =========================================================================
let v4TimelineClips = [];
let v4TimelineTotalSec = 0;
let v4TimelinePlayheadSec = 0;
let v4TimelineZoom = 1;
let v4TimelineDragging = false;
let v4TimelineBound = false;

async function loadV4TimelineClips() {
    try {
        const qs = v4SourceFolder ? `?folder=${encodeURIComponent(v4SourceFolder)}` : "";
        const res = await fetch(`/api/v4/timeline-clips${qs}`);
        const data = await res.json();
        if (data.status === "success") {
            let clips = data.clips || [];
            if (v4SelectedClips.size > 0) {
                const filtered = clips.filter(c => v4SelectedClips.has(c.path) || v4SelectedClips.has(c.name));
                if (filtered.length > 0) clips = filtered;
            }
            // Recompute cumulative start/end for active selected clips
            let cur = 0;
            v4TimelineClips = clips.map(c => {
                const item = { ...c, start: cur, end: cur + Number(c.duration || 0) };
                cur = item.end;
                return item;
            });
            v4TimelineTotalSec = Math.max(1, cur);
            if (v4TimelinePlayheadSec > v4TimelineTotalSec) v4TimelinePlayheadSec = 0;
            renderV4Timeline();
        }
    } catch (err) {
        console.error("Failed to load multi-clip timeline", err);
    }
}

function findV4ClipAtTime(sec) {
    return v4TimelineClips.find(c => sec >= c.start && sec <= c.end) || v4TimelineClips[v4TimelineClips.length - 1] || null;
}

function renderV4Timeline() {
    const canvas = document.getElementById("v4p-tl-canvas");
    const rulerEl = document.getElementById("v4p-tl-ruler");
    const ovEl = document.getElementById("v4p-tl-overlays");
    const clipsEl = document.getElementById("v4p-tl-clips");
    if (!canvas || !rulerEl || !ovEl || !clipsEl) return;

    canvas.style.width = `${Math.round(v4TimelineZoom * 100)}%`;
    const total = Math.max(1, v4TimelineTotalSec);

    // 1. Dynamic Ruler ticks based on zoom
    const approxTicks = Math.max(6, Math.round(10 * v4TimelineZoom));
    const rawStep = total / approxTicks;
    const niceSteps = [0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300];
    const step = niceSteps.find(s => s >= rawStep) || 300;
    let rulerHtml = "";
    for (let t = 0; t <= total; t += step) {
        const pct = (t / total) * 100;
        rulerHtml += `<div style="position:absolute; left:${pct.toFixed(3)}%; top:0; bottom:0; border-left:1px solid #475569; padding-left:3px; font-size:9.5px; color:#94a3b8; font-family:monospace; pointer-events:none; white-space:nowrap;">${formatV4SecToTimecode(t)}</div>`;
    }
    rulerEl.innerHTML = rulerHtml;

    // 2. Multi-Clip Track V1
    const colors = ["#1e3a8a", "#312e81", "#0f766e", "#3f3f46"];
    clipsEl.innerHTML = v4TimelineClips.map((c, idx) => {
        const left = (c.start / total) * 100;
        const width = Math.max(0.2, ((c.end - c.start) / total) * 100);
        const bg = colors[idx % colors.length];
        return `<div title="${escapeHtml(c.name)} (${formatV4SecToTimecode(c.start)} - ${formatV4SecToTimecode(c.end)})${c.speech ? "\n" + escapeHtml(c.speech) : ""}" style="position:absolute; left:${left.toFixed(3)}%; width:${width.toFixed(3)}%; top:3px; bottom:3px; background:${bg}; border:1px solid rgba(255,255,255,0.22); border-radius:5px; padding:2px 5px; overflow:hidden; box-sizing:border-box;">
            <div style="font-size:10px; font-weight:700; color:#f8fafc; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${escapeHtml(c.name)}</div>
            <div style="font-size:9px; color:#cbd5e1; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${escapeHtml(c.speech || `${c.duration.toFixed(1)}s`)}</div>
        </div>`;
    }).join("");

    // 3. Pinned Overlays Track V2
    const pins = Object.entries(v4OverlayTimes);
    ovEl.innerHTML = pins.map(([id, sec]) => {
        const left = Math.min(98, Math.max(0, (Number(sec) / total) * 100));
        const active = id === v4PreviewActiveId;
        const safeId = id.replace(/'/g, "\\'");
        return `<button type="button" onclick="event.stopPropagation(); setV4PlayheadSec(${Number(sec)}); selectV4PreviewEffect('${safeId}');" title="${escapeHtml(id)} @ ${formatV4SecToTimecode(sec)}" style="position:absolute; left:${left.toFixed(3)}%; top:2px; height:20px; padding:0 6px; border-radius:4px; border:1px solid ${active ? "#fde047" : "#93c5fd"}; background:${active ? "#7c3aed" : "#2563eb"}; color:#ffffff; font-size:9.5px; font-weight:700; cursor:pointer; white-space:nowrap; z-index:10;">${escapeHtml(id)} @ ${formatV4SecToTimecode(sec)}</button>`;
    }).join("") || `<div style="font-size:10px; color:#64748b; padding:4px 8px;">V2 Overlays (Content-Aware Auto — or drag playhead &amp; click Pin at Playhead)</div>`;

    updateV4PlayheadVisual();
}

function updateV4PlayheadVisual() {
    const ph = document.getElementById("v4p-tl-playhead");
    const read = document.getElementById("v4p-tl-readout");
    const info = document.getElementById("v4p-tl-clip-info");
    const total = Math.max(1, v4TimelineTotalSec);
    const pct = Math.min(100, Math.max(0, (v4TimelinePlayheadSec / total) * 100));
    if (ph) ph.style.left = `${pct.toFixed(4)}%`;

    const m = Math.floor(v4TimelinePlayheadSec / 60);
    const s = (v4TimelinePlayheadSec % 60).toFixed(1).padStart(4, "0");
    if (read) read.textContent = `📍 ${m}:${s}`;

    const clip = findV4ClipAtTime(v4TimelinePlayheadSec);
    if (info) {
        info.textContent = clip
            ? `${clip.name} (${formatV4SecToTimecode(clip.start)}–${formatV4SecToTimecode(clip.end)})${clip.speech ? ` • "${clip.speech.slice(0, 60)}..."` : ""}`
            : "No clips loaded";
    }
}

function setV4PlayheadSec(sec, fromVideo = false) {
    v4TimelinePlayheadSec = Math.min(v4TimelineTotalSec, Math.max(0, Number(sec) || 0));
    updateV4PlayheadVisual();
    if (v4FullEditMode && !fromVideo) {
        const videoEl = document.getElementById("v4p-video");
        if (videoEl && isFinite(videoEl.duration)) {
            videoEl.currentTime = Math.min(videoEl.duration, v4TimelinePlayheadSec);
        }
    }
}

function setV4TimelineZoom(val) {
    const vp = document.getElementById("v4p-tl-viewport");
    const zEl = document.getElementById("v4p-tl-zoom");
    const lbl = document.getElementById("v4p-tl-zoom-label");
    v4TimelineZoom = Math.min(20, Math.max(1, Number(val) || 1));
    if (zEl) zEl.value = String(v4TimelineZoom);
    if (lbl) lbl.textContent = `${v4TimelineZoom.toFixed(1)}x`;
    renderV4Timeline();
    if (vp && v4TimelineTotalSec > 0) {
        const targetX = (v4TimelinePlayheadSec / v4TimelineTotalSec) * vp.scrollWidth - vp.clientWidth / 2;
        vp.scrollLeft = Math.max(0, targetX);
    }
}

function adjustV4TimelineZoom(delta) {
    setV4TimelineZoom(v4TimelineZoom + delta);
}

function pinV4EffectAtPlayhead() {
    if (!v4PreviewActiveId) return;
    v4OverlayTimes[v4PreviewActiveId] = Math.round(v4TimelinePlayheadSec * 10) / 10;
    if (!v4SelectedTemplates.has(v4PreviewActiveId)) {
        v4SelectedTemplates.add(v4PreviewActiveId);
        updateV4PreviewPickedBadge();
        updateV4PreviewUseButton();
        renderV4Groups();
        renderV4GroupDetails();
    }
    updateV4PreviewPinBadge();
    renderV4PreviewList();
    renderV4SelectedMix();
    renderV4Timeline();
}

function clearV4EffectPin() {
    if (!v4PreviewActiveId) return;
    delete v4OverlayTimes[v4PreviewActiveId];
    updateV4PreviewPinBadge();
    renderV4PreviewList();
    renderV4SelectedMix();
    renderV4Timeline();
}

async function resetV4PreviewPanel() {
    if (v4PreviewAbortCtrl) {
        try { v4PreviewAbortCtrl.abort(); } catch (_) {}
    }
    if (v4PreviewTimer) {
        clearInterval(v4PreviewTimer);
        v4PreviewTimer = null;
    }
    v4FullEditMode = false;
    v4OverlayTimes = {};
    v4OverlayTexts = {};
    v4ContentPlanDraft = [];
    const videoEl = document.getElementById("v4p-video");
    const phEl = document.getElementById("v4p-placeholder");
    const loadEl = document.getElementById("v4p-loading");
    const progBox = document.getElementById("v4p-progress-box");
    const statusEl = document.getElementById("v4p-status");
    ["v4p-custom-title", "v4p-custom-subtitle", "v4-story-title", "v4-story-subtitle", "v4p-search"].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.value = "";
    });
    if (videoEl) {
        videoEl.pause();
        videoEl.ontimeupdate = null;
        videoEl.removeAttribute("src");
        videoEl.load();
        videoEl.style.display = "none";
    }
    if (phEl) phEl.style.display = "block";
    if (loadEl) loadEl.style.display = "none";
    if (progBox) progBox.style.display = "none";
    if (statusEl) statusEl.textContent = "Resetting...";
    try {
        await fetch("/api/v4/reset-preview", { method: "POST" });
    } catch (_) {}
    setV4TimelineZoom(1);
    setV4PlayheadSec(0);
    await loadV4TimelineClips();
    updateV4PreviewPinBadge();
    renderV4PreviewList();
    renderV4Groups();
    renderV4GroupDetails();
    renderV4SelectedMix();
    if (statusEl) statusEl.textContent = "Reset complete • Clean slate ready";
}

async function resetV4FreshVlog() {
    v4SelectedClips.clear();
    renderV4Clips();
    const wEl = document.getElementById("v4-whisper-status");
    if (wEl) {
        wEl.style.display = "none";
        wEl.innerHTML = "";
    }
    const saveEl = document.getElementById("v4-save-status");
    if (saveEl) {
        saveEl.innerHTML = `<span style="color:#047857; font-weight:600;">↺ Clean slate ready — pick clips for your fresh vlog.</span>`;
    }
    ["v4-qs-1", "v4-qs-2", "v4-qs-3", "v4-qs-4"].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.style.boxShadow = "";
    });
    await resetV4PreviewPanel();
}
window.resetV4FreshVlog = resetV4FreshVlog;

function bindV4TimelineEvents() {
    if (v4TimelineBound) return;
    const vp = document.getElementById("v4p-tl-viewport");
    const canvas = document.getElementById("v4p-tl-canvas");
    if (!vp || !canvas) return;
    v4TimelineBound = true;

    const seekFromEvent = (e) => {
        const rect = canvas.getBoundingClientRect();
        if (!rect.width) return;
        const ratio = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
        setV4PlayheadSec(ratio * v4TimelineTotalSec);
    };

    canvas.addEventListener("mousedown", (e) => {
        v4TimelineDragging = true;
        seekFromEvent(e);
    });
    window.addEventListener("mousemove", (e) => {
        if (v4TimelineDragging) seekFromEvent(e);
    });
    window.addEventListener("mouseup", () => {
        v4TimelineDragging = false;
    });
    vp.addEventListener("wheel", (e) => {
        if (e.ctrlKey || Math.abs(e.deltaY) > Math.abs(e.deltaX)) {
            e.preventDefault();
            const step = e.deltaY < 0 ? 0.5 : -0.5;
            setV4TimelineZoom(v4TimelineZoom + step);
        }
    }, { passive: false });
}

function clearAllV4Preview() {
    v4SelectedTemplates.clear();
    v4OverlayTimes = {};
    v4OverlayTexts = {};
    const idsToClear = ["v4p-custom-title", "v4p-custom-subtitle", "v4-story-title", "v4-story-subtitle", "v4p-search"];
    idsToClear.forEach(id => {
        const el = document.getElementById(id);
        if (el) el.value = "";
    });
    v4PreviewGroupFilter = "all";
    updateV4PreviewPickedBadge();
    updateV4PreviewUseButton();
    updateV4PreviewPinBadge();
    renderV4PreviewFilters();
    renderV4PreviewList();
    renderV4Timeline();
    renderV4Groups();
    renderV4GroupDetails();
    renderV4SelectedMix();
    const statusEl = document.getElementById("v4p-status");
    if (statusEl) statusEl.textContent = "Cleared all picked effects, pins & custom words";
}

let v4ContentPlanDraft = [];

async function startV4FullProcess() {
    const btn = document.getElementById("v4-start-all-btn");
    if (btn) {
        btn.disabled = true;
        btn.textContent = "⏳ Running Process...";
        btn.style.opacity = "0.75";
    }
    try {
        if (v4SelectedClips.size === 0 && v4Clips.length > 0) selectAllV4Clips(true);
        if (v4SelectedTemplates.size === 0 && typeof setAllV4Templates === "function") setAllV4Templates(true);
        await analyzeV4Clips();
        const s1 = document.getElementById("v4-qs-1");
        if (s1) s1.style.boxShadow = "0 0 0 2px #10b981";
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.textContent = "▶ Start Full Process";
            btn.style.opacity = "1";
        }
    }
}
window.startV4FullProcess = startV4FullProcess;

async function runV4QuickStep1() {
    if (v4SelectedClips.size === 0) selectAllV4Clips(true);
    await analyzeV4Clips();
    const s1 = document.getElementById("v4-qs-1");
    if (s1) s1.style.boxShadow = "0 0 0 2px #10b981";
}

function runV4QuickStep2() {
    setAllV4Templates(true);
    openV4ContentPlanModal();
}

function previewFullEditFromModal() {
    applyV4ContentPlanEdits(true);
    if (typeof switchStudioTab === "function") switchStudioTab("v4-preview");
    setTimeout(() => { playV4FullEdit(); }, 150);
}

async function openV4ContentPlanModal() {
    const modal = document.getElementById("v4-plan-modal");
    const listEl = document.getElementById("v4-plan-modal-list");
    const sumEl = document.getElementById("v4-plan-modal-summary");
    if (!modal || !listEl) return;

    if (v4SelectedClips.size === 0 && v4Clips.length > 0 && typeof selectAllV4Clips === "function") {
        selectAllV4Clips(true);
    }
    if (v4SelectedTemplates.size === 0 && typeof setAllV4Templates === "function") {
        setAllV4Templates(true);
    }

    modal.style.display = "flex";
    listEl.innerHTML = `<div style="padding:20px; text-align:center; font-size:13px; color:#5b21b6;">Analyzing selected clips &amp; building Content-Aware plan...</div>`;

    const title = document.getElementById("v4-story-title")?.value || "";
    const sub = document.getElementById("v4-story-subtitle")?.value || "";
    try {
        const res = await fetch("/api/v4/preview-content-plan", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                group_id: v4ActiveGroupId,
                selected_templates: Array.from(v4SelectedTemplates),
                selected_clips: Array.from(v4SelectedClips),
                source_folder: v4SourceFolder,
                toggles: v4Toggles,
                story_title: title,
                story_subtitle: sub,
                overlay_times: v4OverlayTimes,
                overlay_texts: v4OverlayTexts,
                export_mode: "premiere_xml",
            }),
        });
        const data = await res.json();
        if (data.status !== "success") {
            listEl.innerHTML = `<div style="padding:16px; color:#dc2626; font-weight:600;">${escapeHtml(data.message || "Could not build plan")}</div>`;
            return;
        }
        v4ContentPlanDraft = data.items || [];
        if (sumEl) {
            sumEl.textContent = `${v4ContentPlanDraft.length} effects planned across ${data.clip_count} clips (${formatV4SecToTimecode(data.total_duration_sec)} total) • Story: "${data.story_title}"`;
        }
        renderV4ContentPlanRows();
    } catch (err) {
        listEl.innerHTML = `<div style="padding:16px; color:#dc2626; font-weight:600;">Error: ${escapeHtml(err.message)}</div>`;
    }
}

function renderV4ContentPlanRows() {
    const listEl = document.getElementById("v4-plan-modal-list");
    if (!listEl) return;
    if (!v4ContentPlanDraft.length) {
        listEl.innerHTML = `<div style="padding:16px; color:#6b7280;">No effects in plan.</div>`;
        return;
    }
    listEl.innerHTML = v4ContentPlanDraft.map((item, idx) => {
        const isPinned = item.mode === "pinned";
        const badge = isPinned
            ? `<span style="font-size:10px; font-weight:700; color:#1d4ed8; background:#dbeafe; padding:2px 7px; border-radius:999px;">📍 Pinned</span>`
            : `<span style="font-size:10px; font-weight:700; color:#047857; background:#d1fae5; padding:2px 7px; border-radius:999px;">🤖 Content-Aware</span>`;
        return `
        <div style="background:#ffffff; border:1px solid #e5e7eb; border-radius:10px; padding:10px 12px; display:grid; grid-template-columns:1.2fr 1.1fr 90px 1.1fr 1.1fr 32px; gap:8px; align-items:center;">
            <div style="min-width:0;">
                <div style="font-size:12.5px; font-weight:700; color:#111827; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${escapeHtml(item.label)}</div>
                <div style="display:flex; align-items:center; gap:5px; margin-top:2px; flex-wrap:wrap;">
                    ${badge}
                    <span style="font-size:10.5px; color:#6b7280;">${escapeHtml(item.reason)}</span>
                </div>
            </div>
            <div style="min-width:0;">
                <div style="font-size:11.5px; font-weight:700; color:#0f172a;">${escapeHtml(item.clip)}</div>
                <div style="font-size:10.5px; color:#64748b; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;" title="${escapeHtml(item.clip_speech)}">${escapeHtml(item.clip_speech || "No speech")}</div>
            </div>
            <div>
                <label style="font-size:9.5px; color:#6b7280; display:block;">Time</label>
                <input id="v4-plan-time-${idx}" type="text" value="${formatV4SecToTimecode(item.start_sec)}" style="width:100%; box-sizing:border-box; padding:4px 6px; border-radius:6px; border:1px solid #cbd5e1; font-family:monospace; font-size:12px;">
            </div>
            <div>
                <label style="font-size:9.5px; color:#6b7280; display:block;">Title</label>
                <input id="v4-plan-title-${idx}" type="text" value="${escapeHtml(item.title)}" style="width:100%; box-sizing:border-box; padding:4px 6px; border-radius:6px; border:1px solid #cbd5e1; font-size:12px;">
            </div>
            <div>
                <label style="font-size:9.5px; color:#6b7280; display:block;">Subtitle</label>
                <input id="v4-plan-sub-${idx}" type="text" value="${escapeHtml(item.subtitle)}" style="width:100%; box-sizing:border-box; padding:4px 6px; border-radius:6px; border:1px solid #cbd5e1; font-size:12px;">
            </div>
            <button type="button" onclick="removeV4PlanRow(${idx})" title="Remove from plan" style="padding:5px; border-radius:6px; border:1px solid #fecaca; background:#fef2f2; color:#b91c1c; font-weight:700; cursor:pointer;">✕</button>
        </div>`;
    }).join("");
}

function removeV4PlanRow(idx) {
    const item = v4ContentPlanDraft[idx];
    if (item) {
        v4SelectedTemplates.delete(item.tpl_id);
        delete v4OverlayTimes[item.tpl_id];
        delete v4OverlayTexts[item.tpl_id];
    }
    v4ContentPlanDraft.splice(idx, 1);
    renderV4ContentPlanRows();
}

function applyV4ContentPlanEdits(closeAfter) {
    v4ContentPlanDraft.forEach((item, idx) => {
        const tVal = document.getElementById(`v4-plan-time-${idx}`)?.value || "";
        const titleVal = (document.getElementById(`v4-plan-title-${idx}`)?.value || "").trim();
        const subVal = (document.getElementById(`v4-plan-sub-${idx}`)?.value || "").trim();
        const sec = parseV4TimecodeToSec(tVal);
        if (sec !== null && (item.mode === "pinned" || Math.abs(sec - Number(item.start_sec)) >= 0.5)) {
            v4OverlayTimes[item.tpl_id] = sec;
        }
        if (titleVal !== item.title || subVal !== item.subtitle || v4OverlayTexts[item.tpl_id]) {
            v4OverlayTexts[item.tpl_id] = { title: titleVal, subtitle: subVal };
        }
    });
    renderV4Groups();
    renderV4GroupDetails();
    renderV4SelectedMix();
    if (typeof updateV4PreviewPickedBadge === "function") updateV4PreviewPickedBadge();
    if (typeof renderV4PreviewList === "function") renderV4PreviewList();
    if (typeof renderV4Timeline === "function") renderV4Timeline();
    const st = document.getElementById("v4-save-status");
    if (st) st.innerHTML = `<span style="color:#5b21b6; font-weight:600;">✓ Content-Aware plan edits saved (${v4ContentPlanDraft.length} effects ready).</span>`;
    fetch("/api/v4/save-plan-draft", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
            group_id: v4ActiveGroupId,
            selected_templates: Array.from(v4SelectedTemplates),
            selected_clips: Array.from(v4SelectedClips),
            source_folder: v4SourceFolder,
            toggles: v4Toggles,
            story_title: document.getElementById("v4-story-title")?.value || "",
            story_subtitle: document.getElementById("v4-story-subtitle")?.value || "",
            overlay_times: v4OverlayTimes,
            overlay_texts: v4OverlayTexts,
        }),
    }).catch(() => {});
    if (closeAfter) closeV4ContentPlanModal();
}

function approveV4PlanAndExport(exportMode) {
    applyV4ContentPlanEdits(true);
    saveV4Plan(exportMode);
}

function closeV4ContentPlanModal() {
    const modal = document.getElementById("v4-plan-modal");
    if (modal) modal.style.display = "none";
}

window.openV4ContentPlanModal = openV4ContentPlanModal;
window.removeV4PlanRow = removeV4PlanRow;
window.applyV4ContentPlanEdits = applyV4ContentPlanEdits;
window.approveV4PlanAndExport = approveV4PlanAndExport;
window.closeV4ContentPlanModal = closeV4ContentPlanModal;
window.initV4EffectsPreview = initV4EffectsPreview;
window.setV4PreviewGroupFilter = setV4PreviewGroupFilter;
window.renderV4PreviewList = renderV4PreviewList;
window.selectV4PreviewEffect = selectV4PreviewEffect;
window.setV4PreviewBackdrop = setV4PreviewBackdrop;
window.stepV4Preview = stepV4Preview;
window.toggleV4PreviewUse = toggleV4PreviewUse;
window.toggleV4PreviewFavorite = toggleV4PreviewFavorite;
window.applyV4Favorites = applyV4Favorites;
window.applyV4PreviewText = applyV4PreviewText;
window.setV4TimelineZoom = setV4TimelineZoom;
window.adjustV4TimelineZoom = adjustV4TimelineZoom;
window.pinV4EffectAtPlayhead = pinV4EffectAtPlayhead;
window.clearV4EffectPin = clearV4EffectPin;
window.clearAllV4Preview = clearAllV4Preview;
window.setV4PlayheadSec = setV4PlayheadSec;

document.addEventListener("DOMContentLoaded", () => {
    const v4Ws = document.getElementById("workspace-v4");
    if (v4Ws && v4Ws.classList.contains("active")) {
        initV4Studio();
    }
});
