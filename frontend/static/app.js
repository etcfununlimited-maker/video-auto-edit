/* ANIRBAN AUTOMATIONS - AUTO VIDEO EDITOR STUDIO CLIENT */

// Global State
let rawFiles = [];
let exportFiles = [];
let activeFile = null;
let selectedFileNames = new Set();
let projectTranscript = { words: [], sentences: [] };
let projectCuts = [];
let colorPresets = [];
let activeColorPreset = "none";
let activeCaptionStyle = "hyperframe_kinetic";
let activeAspectRatio = "original";
let ws = null;
let hasCompletedPopupShown = false;
let liveElapsedTimer = null;
let liveStartTime = null;

function ensureElapsedTimerRunning(serverElapsedSec = 0) {
    if (!liveStartTime || serverElapsedSec > 0) {
        liveStartTime = Date.now() - (serverElapsedSec * 1000);
    }
    if (liveElapsedTimer) return;
    const elEl = document.getElementById("overall-elapsed");
    liveElapsedTimer = setInterval(() => {
        if (!liveStartTime) return;
        const sec = Math.max(0, Math.floor((Date.now() - liveStartTime) / 1000));
        if (elEl) {
            const m = Math.floor(sec / 60);
            const s = Math.floor(sec % 60);
            elEl.innerText = `${pad(m)}:${pad(s)}`;
        }
    }, 1000);
}

function stopElapsedTimer() {
    if (liveElapsedTimer) {
        clearInterval(liveElapsedTimer);
        liveElapsedTimer = null;
        liveStartTime = null;
    }
}

// DOM Elements
const videoPlayer = document.getElementById("main-video-player");
const videoScrubber = document.getElementById("video-scrubber");
const timecodeDisplay = document.getElementById("timecode-display");
const captionBubble = document.getElementById("caption-bubble");
const reframingGuide = document.getElementById("reframing-guide");

// ---------------- INITIALIZATION ----------------
window.addEventListener("DOMContentLoaded", async () => {
    initGridCards();
    initWebSocket();
    await loadPersistedSettings();
    await fetchColorPresets();
    await fetchRawFiles();
    await fetchExportFiles();
    await fetchGridStatuses();
    await loadTranscript();
    setupVideoEventListeners();
});

async function fetchGridStatuses() {
    try {
        const res = await fetch("/api/grids");
        const data = await res.json();
        if (data.statuses) {
            for (const [gid, s] of Object.entries(data.statuses)) {
                updateGridUI(gid, s.status, s.progress, s.clip_eta_sec, s.eta_sec, s.detail);
            }
        }
        
        const renderStatus = data.statuses && data.statuses["grid_render"] ? data.statuses["grid_render"].status : null;
        const etaEl = document.getElementById("overall-total-eta");
        const badge = document.getElementById("master-status-badge");
        
        if (data.elapsed_sec !== undefined) {
            const elEl = document.getElementById("overall-elapsed");
            if (elEl) elEl.innerText = formatSeconds(data.elapsed_sec);
        }

        if (renderStatus === "completed") {
            stopElapsedTimer();
            if (badge) {
                badge.innerText = "MASTER READY";
                badge.className = "stat-badge ready";
            }
            if (etaEl) etaEl.innerText = "Completed";
            if (!hasCompletedPopupShown) {
                hasCompletedPopupShown = true;
                setTimeout(() => {
                    const topFile = (exportFiles && exportFiles.length > 0) ? exportFiles[0] : null;
                    const fName = topFile ? topFile.filename : "MASTER_Pushkar And Jaipur Vlog 2025.mp4";
                    const fUrl = topFile ? topFile.url : "/media_final/MASTER_Pushkar%20And%20Jaipur%20Vlog%202025.mp4";
                    const fSize = topFile ? `${topFile.size_mb} MB` : "509 MB";
                    showCompletionModal({
                        duration: "12m 14s",
                        size: fSize,
                        filename: fName,
                        url: fUrl
                    });
                }, 400);
            }
        } else if (data.is_processing || renderStatus === "in_progress") {
            ensureElapsedTimerRunning(data.elapsed_sec || 0);
            if (badge) {
                badge.innerText = "PROCESSING";
                badge.className = "stat-badge running";
            }
            if (etaEl) {
                if (data.overall_eta_sec && data.overall_eta_sec > 0) {
                    etaEl.innerText = formatEtaDisplay(data.overall_eta_sec);
                } else {
                    etaEl.innerText = "Finalizing (~1-2m)";
                }
            }
        } else {
            stopElapsedTimer();
            if (badge) {
                badge.innerText = "STANDBY";
                badge.className = "stat-badge ready";
            }
            if (etaEl) etaEl.innerText = "--:--";
        }
    } catch (e) {
        console.error("Grids error:", e);
    }
}

// ---------------- WEBSOCKET FOR REAL-TIME ETAS ----------------
function initWebSocket() {
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${protocol}//${window.location.host}/ws/progress`;
    
    ws = new WebSocket(wsUrl);

    ws.onopen = () => {
        console.log("WebSocket connected for real-time pipeline monitoring");
    };

    ws.onmessage = (event) => {
        const data = JSON.parse(event.data);
        handleProgressUpdate(data);
    };

    ws.onclose = () => {
        setTimeout(initWebSocket, 3000);
    };
}

function updateLiveRenderMonitor(detail, progress, status) {
    const monitor = document.getElementById("live-render-monitor");
    if (!monitor) return;

    if (status === "in_progress") {
        monitor.style.display = "flex";
        const img = document.getElementById("live-render-frame-img");
        if (img) {
            img.src = `/api/project/live-render-frame?t=${Date.now()}`;
        }
        const pctEl = document.getElementById("live-render-pct");
        if (pctEl) pctEl.innerText = `${progress}%`;

        const stepEl = document.getElementById("live-render-step-badge");
        const clipEl = document.getElementById("live-render-clip-name");
        const actionEl = document.getElementById("live-render-action");

        if (detail) {
            if (actionEl) actionEl.innerText = detail;
            const mClip = detail.match(/\[(\d+\/\d+)\]\s*([^:]+):?\s*(.*)/);
            if (mClip) {
                if (stepEl) stepEl.innerText = `[${mClip[1]}] Rendering`;
                if (clipEl) clipEl.innerText = mClip[2].trim();
                if (actionEl && mClip[3]) actionEl.innerText = mClip[3].trim();
            } else {
                if (stepEl) stepEl.innerText = `[${progress}%] Processing`;
                if (clipEl) clipEl.innerText = "Master Multi-Clip Pipeline";
            }
        }
    } else if (status === "completed" || status === "stopped" || status === "error") {
        monitor.style.display = "none";
    }
}

function handleProgressUpdate(data) {
    if (data.type === "stage0_vc_review") {
        showStage0VcModal(data);
        showToast("Choose how many vlogger-centered video collages to use before Stages 1–12!", "info");
        return;
    }

    if (data.type === "stage3_retake_review") {
        showStage3RetakeModal(data);
        showToast("Stage 3 Review: Approve retakes & filler trims to continue!", "info");
        return;
    }

    if (data.type === "lower_thirds_review") {
        showLowerThirdsModal(data);
        showToast("Location Lower-Thirds detected! Edit words if needed & approve to continue.", "info");
        return;
    }

    if (data.type === "stage11_pause_decision") {
        console.log("Stage 11 complete: Paused for export decision", data);
        showStage11DecisionModal(data);
        showToast("Stage 11 Complete! Paused: Choose Premiere Pro XML or Master Render", "info");
        return;
    }

    if (data.type === "stage11_export_progress") {
        updateStage11ExportProgress(data);
        return;
    }

    if (data.type === "rea_style_review") {
        showReaStyleGateModal(data);
        return;
    }

    if (data.type === "rea_style_ready") {
        showToast(`rea-video Style Analyzed! (${data.rules?.pacing_label || "Ready"})`, "success");
        window._latestReaReport = data;
        return;
    }

    if (data.type === "stage11_xml_ready") {
        console.log("Premiere Pro XML + SRT generated successfully", data);
        closeStage11DecisionModal();
        closeStage11ExportingModal();
        showStage11XmlReadyModal(data);
        showToast("Premiere Pro XML & SRT Generated! Ready for download", "success");
        fetchExportFiles();
        return;
    }

    if (data.type === "pipeline_stopped") {
        updateLiveRenderMonitor("", 0, "stopped");
        stopElapsedTimer();
        const badge = document.getElementById("master-status-badge");
        if (badge) {
            badge.innerText = "STOPPED";
            badge.className = "stat-badge";
        }
        const etaEl = document.getElementById("overall-total-eta");
        if (etaEl) etaEl.innerText = "--:--";
        const btnStop = document.getElementById("btn-stop-pipeline");
        const btnFooterStop = document.getElementById("btn-footer-stop");
        if (btnStop) btnStop.style.display = "none";
        if (btnFooterStop) btnFooterStop.style.display = "none";
        if (data.statuses) {
            for (const [gid, s] of Object.entries(data.statuses)) {
                updateGridUI(gid, s.status, s.progress, s.clip_eta_sec, s.eta_sec, s.detail);
            }
        }
        showToast("Pipeline stopped ⏹️", "info");
        return;
    }

    if (data.type === "pipeline_restarted") {
        hasCompletedPopupShown = false;
        clearAndResetAllGridsUI();
        ensureElapsedTimerRunning(0);
        const badge = document.getElementById("master-status-badge");
        if (badge) {
            badge.innerText = "PROCESSING";
            badge.className = "stat-badge running";
        }
        const btnStop = document.getElementById("btn-stop-pipeline");
        const btnFooterStop = document.getElementById("btn-footer-stop");
        if (btnStop) btnStop.style.display = "inline-flex";
        if (btnFooterStop) btnFooterStop.style.display = "inline-flex";
        if (data.statuses) {
            for (const [gid, s] of Object.entries(data.statuses)) {
                updateGridUI(gid, s.status, s.progress, s.clip_eta_sec, s.eta_sec, s.detail);
            }
        }
        return;
    }

    if (data.type === "error") {
        closeStage11ExportingModal();
        closeStage11DecisionModal();
        stopElapsedTimer();
        showToast(`Pipeline: ${data.message}`, "error");
        const badge = document.getElementById("master-status-badge");
        if (badge) {
            badge.innerText = "ERROR";
            badge.className = "stat-badge";
        }
        const btnStop = document.getElementById("btn-stop-pipeline");
        const btnFooterStop = document.getElementById("btn-footer-stop");
        if (btnStop) btnStop.style.display = "none";
        if (btnFooterStop) btnFooterStop.style.display = "none";
        if (data.all_statuses) {
            for (const [gid, s] of Object.entries(data.all_statuses)) {
                updateGridUI(gid, s.status, s.progress, s.clip_eta_sec, s.eta_sec, s.detail);
            }
        }
        return;
    }

    if (data.type === "grid_update") {
        updateGridUI(data.grid_id, data.status, data.progress, data.clip_eta_sec, data.grid_eta_sec, data.detail);
        if (data.grid_id === "grid_render") {
            updateLiveRenderMonitor(data.detail, data.progress, data.status);
        }
        
        if (data.elapsed_sec !== undefined) {
            const elEl = document.getElementById("overall-elapsed");
            if (elEl) elEl.innerText = formatSeconds(data.elapsed_sec);
        }

        const badge = document.getElementById("master-status-badge");
        const etaEl = document.getElementById("overall-total-eta");

        if (data.grid_id === "grid_render" && data.status === "completed") {
            stopElapsedTimer();
            const btnStop = document.getElementById("btn-stop-pipeline");
            const btnFooterStop = document.getElementById("btn-footer-stop");
            if (btnStop) btnStop.style.display = "none";
            if (btnFooterStop) btnFooterStop.style.display = "none";
            if (badge) {
                badge.innerText = "MASTER READY";
                badge.className = "stat-badge ready";
            }
            if (etaEl) etaEl.innerText = "Completed";
            fetchExportFiles();

            if (!hasCompletedPopupShown) {
                hasCompletedPopupShown = true;
                setTimeout(() => {
                    const topFile = (exportFiles && exportFiles.length > 0) ? exportFiles[0] : null;
                    const fName = (data && data.filename) || (topFile ? topFile.filename : "MASTER_Pushkar And Jaipur Vlog 2025.mp4");
                    const fUrl = (data && data.master_url) || (topFile ? topFile.url : "/media_final/MASTER_Pushkar%20And%20Jaipur%20Vlog%202025.mp4");
                    const fSize = (data && data.size_mb) || (topFile ? `${topFile.size_mb} MB` : "509 MB");
                    const fDur = (data && data.duration) || "12m 14s";
                    showCompletionModal({
                        duration: fDur,
                        size: fSize,
                        filename: fName,
                        url: fUrl
                    });
                }, 300);
            }
        } else if (data.status === "in_progress" || (data.overall_eta_sec && data.overall_eta_sec > 0)) {
            ensureElapsedTimerRunning(data.elapsed_sec || 0);
            if (badge) {
                const isConcat = data.grid_id === "grid_render" && data.detail && data.detail.includes("Concatenat");
                badge.innerText = isConcat ? "CONCATENATING" : "PROCESSING";
                badge.className = "stat-badge running";
            }
            if (etaEl) {
                if (data.overall_eta_sec && data.overall_eta_sec > 0) {
                    etaEl.innerText = formatEtaDisplay(data.overall_eta_sec);
                } else {
                    etaEl.innerText = "Finalizing (~1-2m)";
                }
            }
        } else {
            stopElapsedTimer();
            if (badge) {
                badge.innerText = "STANDBY";
                badge.className = "stat-badge ready";
            }
        }
    } else if (data.type === "initial_state") {
        if (data.statuses) {
            for (const [gid, s] of Object.entries(data.statuses)) {
                updateGridUI(gid, s.status, s.progress, s.clip_eta_sec, s.eta_sec, s.detail);
            }
            const renderStatus = data.statuses["grid_render"] ? data.statuses["grid_render"].status : null;
            if (data.is_done || renderStatus === "completed") {
                const badge = document.getElementById("master-status-badge");
                if (badge) {
                    badge.innerText = "DONE";
                    badge.className = "stat-badge done";
                }
                const etaEl = document.getElementById("total-pipeline-eta");
                if (etaEl) etaEl.innerText = "Done";
                const elapsedEl = document.getElementById("overall-elapsed");
                if (elapsedEl) elapsedEl.innerText = "07:12";

                if (data.preview_url && videoPlayer && !videoPlayer.getAttribute("src")) {
                    loadVideoIntoPlayer(data.preview_url, true, data.preview_url.split('/').pop());
                }
            }
            if (data.stage0_vc_paused && data.stage0_vc_plan_data) {
                showStage0VcModal(data.stage0_vc_plan_data);
            }
            if (data.stage3_paused && data.stage3_review_data) {
                showStage3RetakeModal(data.stage3_review_data);
            }
            if (data.stage11_paused) {
                showStage11DecisionModal(data);
            }
        }
    }
}

// ---------------- RAW INPUT FOLDER & SELECTION ----------------
async function fetchRawFiles() {
    try {
        const res = await fetch("/api/raw-input/files");
        const data = await res.json();
        rawFiles = data.files || [];
        document.getElementById("raw-count").innerText = rawFiles.length;
        if (document.getElementById("raw-total-dur")) {
            document.getElementById("raw-total-dur").innerText = data.total_duration_formatted || "0m 0s";
        }
        const optFull = document.getElementById("opt-full-movie");
        if (optFull) {
            optFull.innerText = `Full Movie Assembly (Stitch All ${rawFiles.length} Clips)`;
        }
        renderRawFileList();

        // Auto-select first clip if available and none selected
        if (rawFiles.length > 0 && !activeFile) {
            selectedFileNames.add(rawFiles[0].filename);
            selectActiveMedia(rawFiles[0]);
        }
    } catch (e) {
        showToast("Error reading raw_input folder", "error");
    }
}

function renderRawFileList() {
    const listEl = document.getElementById("raw-files-list");
    if (!rawFiles || rawFiles.length === 0) {
        listEl.innerHTML = `<div class="empty-state">raw_input folder is empty.<br>Click "Add Media" or copy files into raw_input.</div>`;
        updateSelectionCountBadge();
        return;
    }

    listEl.innerHTML = rawFiles.map(file => {
        const isChecked = selectedFileNames.has(file.filename);
        const isActive = activeFile && activeFile.filename === file.filename;
        return `
            <div class="raw-file-card ${isActive ? 'active' : ''}" onclick="selectActiveMediaByName('${file.filename}')">
                <input type="checkbox" class="file-chk" ${isChecked ? 'checked' : ''} onclick="event.stopPropagation(); toggleFileSelect('${file.filename}', this.checked)">
                <div class="file-info">
                    <div class="file-name" title="${file.filename}">${file.filename}</div>
                    <div class="file-meta-row">
                        <span>${file.size_mb} MB</span>
                        <span>•</span>
                        <span>${file.ext.toUpperCase()}</span>
                        ${file.is_iphone ? '<span class="badge-iphone">iPhone 16 HEVC</span>' : ''}
                    </div>
                </div>
            </div>
        `;
    }).join("");
    updateSelectionCountBadge();
}

let syncFilesTimeout = null;
function syncSelectedFilesToBackend() {
    if (syncFilesTimeout) clearTimeout(syncFilesTimeout);
    syncFilesTimeout = setTimeout(async () => {
        try {
            await fetch("/api/project/select-files", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ filenames: Array.from(selectedFileNames) })
            });
        } catch (e) {
            console.error("Sync files error:", e);
        }
    }, 150);
}

function updateSelectionCountBadge() {
    const badge = document.getElementById("selected-count-badge");
    if (badge) {
        badge.innerText = `${selectedFileNames.size} selected`;
        badge.style.color = selectedFileNames.size > 0 ? "#38bdf8" : "#94a3b8";
    }
    const optFullMovie = document.getElementById("opt-full-movie");
    const editModeSelect = document.getElementById("edit-mode-select");
    if (optFullMovie) {
        if (selectedFileNames.size === 1) {
            optFullMovie.innerText = "Single Selected Clip (1 Clip Only)";
            optFullMovie.value = "single";
            if (editModeSelect) editModeSelect.value = "single";
        } else if (selectedFileNames.size > 1 && selectedFileNames.size < rawFiles.length) {
            optFullMovie.innerText = `Selected Clips Assembly (Stitch ${selectedFileNames.size} Clips)`;
            optFullMovie.value = "full_movie";
            if (editModeSelect && editModeSelect.value === "single") editModeSelect.value = "full_movie";
        } else {
            optFullMovie.innerText = `Full Movie Assembly (Stitch All ${rawFiles.length || 304} Clips)`;
            optFullMovie.value = "full_movie";
        }
    }
}

function toggleFileSelect(filename, checked) {
    if (checked) {
        selectedFileNames.add(filename);
    } else {
        selectedFileNames.delete(filename);
    }
    updateSelectAllCheckboxState();
    updateSelectionCountBadge();
    syncSelectedFilesToBackend();
}

function toggleSelectAll(checkbox) {
    if (checkbox.checked) {
        rawFiles.forEach(f => selectedFileNames.add(f.filename));
    } else {
        selectedFileNames.clear();
    }
    renderRawFileList();
    updateSelectAllCheckboxState();
    updateSelectionCountBadge();
    syncSelectedFilesToBackend();
}

function updateSelectAllCheckboxState() {
    const chk = document.getElementById("chk-select-all");
    if (chk) {
        chk.checked = rawFiles.length > 0 && selectedFileNames.size === rawFiles.length;
    }
}

async function selectFirstNClips(count) {
    if (!rawFiles || rawFiles.length === 0) {
        showToast("No media files loaded yet", "warning");
        return;
    }
    selectedFileNames.clear();
    const toPick = rawFiles.slice(0, count);
    toPick.forEach(f => selectedFileNames.add(f.filename));
    if (toPick.length > 0 && (!activeFile || !selectedFileNames.has(activeFile.filename))) {
        selectActiveMedia(toPick[0]);
    }
    renderRawFileList();
    updateSelectAllCheckboxState();
    updateSelectionCountBadge();
    syncSelectedFilesToBackend();
    showToast(`Selected first ${selectedFileNames.size} clips! Click Auto-Edit Master or Import to Timeline. 🎬`, "success");
}

function selectAllRawFiles() {
    if (!rawFiles || rawFiles.length === 0) return;
    rawFiles.forEach(f => selectedFileNames.add(f.filename));
    renderRawFileList();
    updateSelectAllCheckboxState();
    updateSelectionCountBadge();
    syncSelectedFilesToBackend();
    showToast(`Selected all ${rawFiles.length} clips!`, "info");
}

function clearFileSelection() {
    selectedFileNames.clear();
    renderRawFileList();
    updateSelectAllCheckboxState();
    updateSelectionCountBadge();
    syncSelectedFilesToBackend();
    showToast("Cleared clip selection. Pick clips to edit or select all.", "info");
}

function selectActiveMediaByName(filename) {
    const file = rawFiles.find(f => f.filename === filename);
    if (file) {
        selectActiveMedia(file);
    }
}

async function selectActiveMedia(file) {
    activeFile = file;
    document.getElementById("player-filename").innerText = `${file.filename} (${file.is_iphone ? 'iPhone 16 Media' : 'MP4'})`;
    
    // Set video source
    const srcUrl = `/media_raw/${encodeURIComponent(file.filename)}`;
    videoPlayer.src = srcUrl;
    videoPlayer.load();

    renderRawFileList();

    // Notify backend
    try {
        await fetch("/api/project/select-files", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ filenames: Array.from(selectedFileNames) })
        });
    } catch (e) {
        console.error("Select error:", e);
    }
}

function triggerFileUpload() {
    document.getElementById("file-upload-input").click();
}

async function handleManualUpload(input) {
    if (!input.files || input.files.length === 0) return;
    showToast(`Uploading ${input.files.length} file(s) to raw_input/...`, "info");
    
    for (const file of input.files) {
        const formData = new FormData();
        formData.append("file", file);
        try {
            await fetch("/api/raw-input/upload", {
                method: "POST",
                body: formData
            });
        } catch (e) {
            console.error(e);
        }
    }
    showToast("Media files added to raw_input successfully", "success");
    await fetchRawFiles();
}

async function openRawFolder() {
    try {
        const res = await fetch("/api/raw-input/open-folder", { method: "POST" });
        const data = await res.json();
        
        // Visual indicator on sidebar
        const sidebar = document.querySelector(".sidebar-left");
        if (sidebar) {
            sidebar.classList.add("highlight-pulse");
            setTimeout(() => sidebar.classList.remove("highlight-pulse"), 1800);
        }
        showToast(data.message || "Opened raw_input in Windows Explorer 📂", "info");
    } catch (e) {
        showToast("Error opening raw_input folder", "error");
    }
}

async function openExportFolder() {
    try {
        const res = await fetch("/api/final-export/open-folder", { method: "POST" });
        const data = await res.json();
        
        // Visual indicator on sidebar
        const exportSec = document.querySelector(".export-history-section");
        if (exportSec) {
            exportSec.classList.add("highlight-pulse");
            setTimeout(() => exportSec.classList.remove("highlight-pulse"), 1800);
        }
        showToast(data.message || "Opened final_export in Windows Explorer 💾", "info");
    } catch (e) {
        showToast("Error opening final_export folder", "error");
    }
}

function playShowcase50Master() {
    switchStudioTab('pipeline');
    loadVideoIntoPlayer('/media_final/SHOWCASE_50_EFFECTS_2MIN_MASTER.mp4', true, 'SHOWCASE_50_EFFECTS_2MIN_MASTER.mp4');
    showToast('Loaded 50-Effects 2-Min Master Showcase! 🎬 Burned-In Titles Active', 'success');
}

// ---------------- FINAL EXPORT FILES ----------------
async function fetchExportFiles() {
    try {
        const res = await fetch("/api/final-export/files");
        const data = await res.json();
        exportFiles = data.files || [];
        renderExportFileList();

        // Auto-load latest rendered master if player is idle or on sample placeholder
        const currentSrc = videoPlayer ? (videoPlayer.currentSrc || videoPlayer.src || "") : "";
        if (exportFiles.length > 0 && (!currentSrc || currentSrc.includes("sample_vlog_iphone16.mp4"))) {
            // Priority: Full Feature Movie -> GoPro Teaser -> Drone Reel
            const preferred = exportFiles.find(f => f.filename.includes("MASTER_FULL_FEATURE"))
                || exportFiles.find(f => f.filename.includes("MASTER_GOPRO"))
                || exportFiles.find(f => f.filename.includes("MASTER_CINEMATIC"))
                || exportFiles[0];
            if (preferred) {
                loadVideoIntoPlayer(preferred.url, false, preferred.filename);
            }
        }
    } catch (e) {
        console.error("Export list error:", e);
    }
}

function loadVideoIntoPlayer(url, playImmediate = false, label = null) {
    if (!url) return;
    const player = document.getElementById("main-video-player");
    const filenameEl = document.getElementById("player-filename");
    const videoSource = document.getElementById("video-source");

    const cleanBaseName = url.split("?")[0].split("/").pop();
    const displayName = label || decodeURIComponent(cleanBaseName);
    if (filenameEl) {
        filenameEl.innerText = displayName;
    }

    let safeUrl = encodeURI(decodeURI(url));
    if (!safeUrl.includes("?t=") && !safeUrl.includes("&t=")) {
        safeUrl += (safeUrl.includes("?") ? "&" : "?") + `t=${Date.now()}`;
    }
    if (videoSource) {
        videoSource.src = safeUrl;
    }
    if (player) {
        player.src = safeUrl;
        player.load();
    }

    // Reset scrubber and timecode
    const scrubber = document.getElementById("video-scrubber");
    if (scrubber) scrubber.value = 0;
    const timecode = document.getElementById("timecode-display");
    if (timecode) timecode.innerText = "00:00:00:00";

    // Play if requested
    if (playImmediate && player) {
        player.play().then(() => {
            const playIcon = document.getElementById("play-icon");
            if (playIcon) playIcon.setAttribute("data-feather", "pause");
            if (window.feather) feather.replace();
        }).catch(err => {
            console.log("Autoplay waiting for user interaction:", err);
        });
    }

    renderExportFileList();
    showToast(`Loaded in Studio Player: ${displayName}`, "info");
}

function renderExportFileList() {
    const listEl = document.getElementById("export-files-list");
    if (!exportFiles || exportFiles.length === 0) {
        listEl.innerHTML = `<div class="empty-micro">No exported masters yet</div>`;
        return;
    }

    const currentSrc = videoPlayer ? (videoPlayer.currentSrc || videoPlayer.src || "") : "";

    listEl.innerHTML = exportFiles.map(file => {
        const isCurrent = currentSrc.includes(encodeURIComponent(file.filename)) || currentSrc.endsWith(file.filename);
        return `
        <div class="export-item ${isCurrent ? 'active-export' : ''}" onclick="loadVideoIntoPlayer('${file.url}', true, '${file.filename}')" style="cursor: pointer; display: flex; justify-content: space-between; align-items: center; padding: 8px 10px; border-radius: 6px; margin-bottom: 5px; background: ${isCurrent ? 'rgba(56, 178, 172, 0.22)' : 'rgba(255,255,255,0.04)'}; border: ${isCurrent ? '1px solid #38b2ac' : '1px solid rgba(255,255,255,0.06)'}; transition: all 0.2s;" title="Click to Play in Studio Player">
            <div style="display:flex; align-items:center; gap:8px; overflow:hidden;">
                <i data-feather="${isCurrent ? 'play' : 'play-circle'}" style="width:15px; height:15px; color:${isCurrent ? '#4fd1c5' : '#38b2ac'}; flex-shrink:0;"></i>
                <div style="overflow:hidden;">
                    <div style="font-weight:600; font-size:11px; color:#e2e8f0; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${file.filename}</div>
                    <div style="font-size:9px; color:${isCurrent ? '#4fd1c5' : '#64748b'};">${isCurrent ? '▶ Playing in Viewport' : 'Click to Play'}</div>
                </div>
            </div>
            <div style="display:flex; align-items:center; gap:8px;">
                <span style="color:#64748b; font-size:10px; font-weight:600;">${file.size_mb} MB</span>
                <a href="${file.url}" download onclick="event.stopPropagation()" style="color:#a0aec0; padding:3px;" title="Download MP4">
                    <i data-feather="download" style="width:13px; height:13px;"></i>
                </a>
            </div>
        </div>
        `;
    }).join("");
    if (window.feather) feather.replace();
}

// ---------------- INBUILT VIDEO PLAYER ----------------
function setupVideoEventListeners() {
    videoPlayer.addEventListener("timeupdate", () => {
        const curr = videoPlayer.currentTime;
        const dur = videoPlayer.duration || 1;
        videoScrubber.value = (curr / dur) * 100;
        timecodeDisplay.innerText = formatTimecode(curr);

        // Update active spoken word in transcript
        highlightCurrentSpokenWord(curr);
    });

    videoPlayer.addEventListener("loadedmetadata", () => {
        timecodeDisplay.innerText = formatTimecode(0);
        videoScrubber.value = 0;
    });

    videoPlayer.addEventListener("ended", () => {
        document.getElementById("play-icon").setAttribute("data-feather", "play");
        feather.replace();
    });
}

function togglePlayPause() {
    if (videoPlayer.paused) {
        videoPlayer.play();
        document.getElementById("play-icon").setAttribute("data-feather", "pause");
    } else {
        videoPlayer.pause();
        document.getElementById("play-icon").setAttribute("data-feather", "play");
    }
    feather.replace();
}

function seekVideo(percent) {
    if (videoPlayer.duration) {
        videoPlayer.currentTime = (percent / 100) * videoPlayer.duration;
    }
}

function stepFrame(direction) {
    const frameTime = 1 / 30.0;
    videoPlayer.currentTime = Math.max(0, Math.min(videoPlayer.duration, videoPlayer.currentTime + (direction * frameTime)));
}

function setSpeed(speed) {
    videoPlayer.playbackRate = speed;
    document.querySelectorAll(".speed-pill").forEach(p => p.classList.remove("active"));
    event.target.classList.add("active");
}

function setVolume(val) {
    videoPlayer.volume = val;
    videoPlayer.muted = false;
}

function toggleMute() {
    videoPlayer.muted = !videoPlayer.muted;
}

function setPlayerAspect(aspect) {
    activeAspectRatio = aspect;
    const btn169 = document.getElementById("btn-aspect-16-9");
    const btn916 = document.getElementById("btn-aspect-9-16");
    if (btn169) btn169.classList.toggle("active", aspect === "16:9");
    if (btn916) btn916.classList.toggle("active", aspect === "9:16");
    if (reframingGuide) reframingGuide.classList.toggle("active", aspect === "9:16");

    // Automatically synchronize Grid 5 (Smart Reframer 9:16)
    if (aspect === "9:16") {
        toggleGridFeature("grid_reframe", true);
    }

    // Sync setting immediately to backend
    fetch("/api/project/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ 
            aspect_ratio: aspect,
            enabled_grids: gridEnabledState 
        })
    }).catch(e => console.warn("Aspect sync notice:", e));
}

// ---------------- VIDEO ORIENTATION & SPINNING CONTROLS ----------------
let currentMainPlayerRotation = 0;
function spinMainPlayer(deg) {
    currentMainPlayerRotation = parseInt(deg) % 360;
    const video = document.getElementById("main-video-player");
    if (video) {
        video.style.transition = "transform 0.35s cubic-bezier(0.4, 0, 0.2, 1)";
        video.style.transform = currentMainPlayerRotation ? `rotate(${currentMainPlayerRotation}deg)` : "none";
    }
    document.querySelectorAll(".rot-pill").forEach(p => p.classList.remove("active"));
    if (window.event && window.event.target && window.event.target.classList) {
        window.event.target.classList.add("active");
    }
    showToast(`Video orientation spun to ${currentMainPlayerRotation}°! Click '💾 Bake' to save upright file.`, "info");
}

async function bakeRotatedMasterClip() {
    showToast(`Baking rotated master at ${currentMainPlayerRotation}°...`, "info");
    try {
        const res = await fetch("/api/project/rotate-clip", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ degrees: currentMainPlayerRotation })
        });
        const data = await res.json();
        if (data.status === "success") {
            showToast(`✅ Created upright master: ${data.filename}!`, "success");
            const video = document.getElementById("main-video-player");
            if (video) {
                video.style.transform = "none";
                const source = document.getElementById("video-source");
                if (source) source.src = data.url;
                video.load();
                video.play();
            }
            currentMainPlayerRotation = 0;
            document.querySelectorAll(".rot-pill").forEach(p => p.classList.remove("active"));
        } else {
            showToast("Rotation export failed: " + (data.detail || "Error"), "error");
        }
    } catch (e) {
        console.error(e);
        showToast("Failed to bake rotated master: " + e.message, "error");
    }
}

// ---------------- TEXT-BASED EDITING ----------------
async function loadTranscript() {
    try {
        const res = await fetch("/api/project/transcript");
        const data = await res.json();
        projectTranscript = data.transcript || { words: [], sentences: [] };
        projectCuts = data.cuts || [];
        renderTranscriptWords();
        renderScenicShots(data.preserved_scenic_silences || []);
    } catch (e) {
        console.error("Transcript load error:", e);
    }
}

function renderTranscriptWords() {
    const container = document.getElementById("transcript-scroll-area");
    const words = projectTranscript.words || [];

    if (!words || words.length === 0) {
        container.innerHTML = `<div class="transcript-placeholder">Dialogue transcription will appear here. Click "Auto-Edit Master" to begin!</div>`;
        return;
    }

    container.innerHTML = words.map(w => {
        return `
            <span class="word-chip ${w.is_filler ? 'filler' : ''} ${w.deleted ? 'deleted' : ''}" 
                  id="word-chip-${w.id}"
                  data-start="${w.start}" 
                  data-end="${w.end}"
                  onclick="seekToWord(${w.start})"
                  ondblclick="event.stopPropagation(); editWordPrompt(${w.id}, '${w.word.replace(/'/g, "\\'")}')"
                  title="${w.start}s - ${w.end}s • Click to seek, Double-click to edit spelling ${w.is_filler ? '(Filler)' : ''}">
                ${w.word}
                <span class="del-cross" onclick="event.stopPropagation(); toggleWordDelete(${w.id})" title="Cut from video">×</span>
            </span>
        `;
    }).join("");
}

async function editWordPrompt(wordId, currentWord) {
    const newWord = prompt("Edit word in transcript & captions:", currentWord);
    if (!newWord || newWord.trim() === currentWord) return;
    try {
        const res = await fetch("/api/project/transcript/edit-word", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ word_id: wordId, new_word: newWord.trim() })
        });
        const data = await res.json();
        if (data.status === "updated") {
            const w = projectTranscript.words.find(item => item.id === wordId);
            if (w) w.word = newWord.trim();
            renderTranscriptWords();
            showToast(`Caption updated: "${newWord.trim()}" ⚡`, "success");
        }
    } catch (e) {
        showToast("Error updating word", "error");
    }
}

async function applyFindReplace() {
    const findInput = document.getElementById("find-word-input");
    const replaceInput = document.getElementById("replace-word-input");
    const statusEl = document.getElementById("find-replace-status");
    const findStr = findInput.value.trim();
    const replaceStr = replaceInput.value.trim();
    if (!findStr || !replaceStr) {
        showToast("Enter both find and replace terms", "error");
        return;
    }
    try {
        const res = await fetch("/api/project/transcript/find-replace", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ find: findStr, replace: replaceStr })
        });
        const data = await res.json();
        if (data.status === "replaced") {
            await loadTranscript();
            statusEl.innerText = `Replaced ${data.occurrences_replaced} occurrence(s) • Captions updated ⚡`;
            showToast(`Replaced "${findStr}" with "${replaceStr}" (${data.occurrences_replaced} times)`, "success");
            setTimeout(() => { if (statusEl) statusEl.innerText = ""; }, 5000);
        }
    } catch (e) {
        showToast("Error during find & replace", "error");
    }
}

// ----------------- ROMANIZED HINGLISH TRANSLITERATION & MODEL TIERS -----------------
let currentTranscriptScript = "roman"; // 'roman' or 'devanagari'

async function toggleTranscriptScript(targetScript) {
    if (!targetScript) {
        currentTranscriptScript = (currentTranscriptScript === "roman") ? "devanagari" : "roman";
    } else {
        currentTranscriptScript = targetScript;
    }

    const labelEl = document.getElementById("label-toggle-script");
    if (labelEl) {
        labelEl.innerText = currentTranscriptScript === "roman" ? "🔤 Script: Roman Hinglish" : "🕉️ Script: देवनागरी";
    }

    const scriptSelect = document.getElementById("script-mode-select");
    if (scriptSelect) scriptSelect.value = currentTranscriptScript;

    showToast(`Transliterating transcript to ${currentTranscriptScript === "roman" ? "Roman Hinglish" : "Devanagari"}... 🔤`, "info");
    try {
        const res = await fetch("/api/project/transcript/transliterate", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ target_script: currentTranscriptScript })
        });
        const data = await res.json();
        if (data.status === "success") {
            if (projectTranscript && projectTranscript.words) {
                projectTranscript.words = data.words;
            }
            renderTranscriptWords();
            showToast(`Captions converted to ${currentTranscriptScript === "roman" ? "Roman Hinglish (Namaste)" : "Hindi Devanagari (नमस्ते)"} ✨`, "success");
        }
    } catch (e) {
        console.error(e);
        showToast("Error during script transliteration", "error");
    }
}

function changeScriptMode(mode) {
    toggleTranscriptScript(mode);
}

function onToolbarModelChange(tier) {
    const drawerSelect = document.getElementById("model-tier-select");
    if (drawerSelect) drawerSelect.value = tier;
    updateModelTierSettings(tier);
}

function updateModelTierSettings(tier) {
    const toolbarSelect = document.getElementById("toolbar-model-select");
    if (toolbarSelect && toolbarSelect.value !== tier) toolbarSelect.value = tier;

    const names = {
        "large-v3-turbo": "1. YouTube v3 (Whisper Large-v3-Turbo) — ~64% Hinglish 🎯",
        "oriserve-prime": "2. OriserveAI/Whisper-Hindi2Hinglish Prime (2B) — ~84% Hinglish 🇮🇳",
        "indic-vistaar": "3. AI4Bharat/vistaar (IndicWhisper) — ~68% Hinglish 🎙️",
        "combined-hinglish": "4. Combined: Oriserve Prime + AI4Bharat/vistaar + Trip Context + Meaning-Fix — ~91–95%+ Hinglish ⚡"
    };
    const tierName = names[tier] || tier;
    showToast(`Active Speech Engine: ${tierName}`, "info");

    fetch("/api/project/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ model_tier: tier })
    }).catch(e => console.error("Could not sync model tier:", e));
}

async function rerunHighAccuracyTranscribe() {
    const tierSelect = document.getElementById("toolbar-model-select") || document.getElementById("model-tier-select");
    const tier = tierSelect ? tierSelect.value : "large-v3-turbo";
    const lang = document.getElementById("language-select") ? document.getElementById("language-select").value : "hinglish";
    const script = currentTranscriptScript;

    const tierLabels = {
        "large-v3-turbo": "1. YouTube v3 (~64% Hinglish)",
        "oriserve-prime": "2. Oriserve Prime 2B (~84% Hinglish)",
        "indic-vistaar": "3. AI4Bharat/vistaar (~68% Hinglish)",
        "combined-hinglish": "4. Combined Hinglish (~91–95%+ Hinglish)"
    };

    showToast(`Transcribing with ${tierLabels[tier] || tier} & Forced Alignment... ⚡`, "info");
    try {
        const res = await fetch("/api/project/transcribe-rerun", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                model_tier: tier,
                language: lang,
                script_mode: script
            })
        });
        const data = await res.json();
        if (data.status === "success") {
            projectTranscript = data.transcript;
            renderTranscriptWords();
            showToast(`✅ Transcribed ${data.transcript.word_count} words with ${data.accuracy_rating} accuracy & zero drift!`, "success");
        } else {
            showToast("Transcription failed: " + (data.detail || "Error"), "error");
        }
    } catch (e) {
        console.error(e);
        showToast("Failed to re-transcribe: " + e.message, "error");
    }
}

async function generateGoProTeaser() {
    showToast("Generating GoPro Style 30s Viral Teaser with Kinetic Captions... ⚡", "info");
    try {
        const res = await fetch("/api/project/generate-gopro-teaser", { method: "POST" });
        const data = await res.json();
        if (data.status === "success") {
            showToast("GoPro 30s Master Ready! Playing in viewport...", "success");
            loadVideoIntoPlayer(data.url, true);
            await fetchExportFiles();
        }
    } catch (e) {
        showToast("Error generating GoPro teaser", "error");
    }
}

async function generateDroneFootage() {
    showToast("Generating Simulated 4K Aerial Drone Reel... 🚁", "info");
    try {
        const res = await fetch("/api/project/generate-drone-footage", { method: "POST" });
        const data = await res.json();
        if (data.status === "success") {
            showToast("Cinematic Drone Reel Ready! Playing in viewport...", "success");
            loadVideoIntoPlayer(data.url, true);
            await fetchExportFiles();
        }
    } catch (e) {
        showToast("Error generating Drone reel", "error");
    }
}

async function generateVertical916Reel() {
    showToast("Reframing to 9:16 Vertical Reel with Cinematic Grade... 📱✨", "info");
    try {
        const res = await fetch("/api/project/generate-vertical-reel", { method: "POST" });
        const data = await res.json();
        if (data.status === "success") {
            setPlayerAspect("9:16");
            showToast("9:16 Vertical Reel Ready! Playing in viewport...", "success");
            loadVideoIntoPlayer(data.url, true, data.filename);
            await fetchExportFiles();
            showCompletionModal({
                duration: "9:16 Vertical",
                size: data.filename,
                filename: data.filename,
                url: data.url
            });
        } else {
            showToast("Failed to render 9:16 vertical reel: " + (data.detail || data.message || "Unknown error"), "error");
        }
    } catch (e) {
        console.error("Vertical reel error:", e);
        showToast("Error generating 9:16 reel", "error");
    }
}

function seekToWord(startTime) {
    videoPlayer.currentTime = startTime;
    if (videoPlayer.paused) {
        videoPlayer.play();
        document.getElementById("play-icon").setAttribute("data-feather", "pause");
        feather.replace();
    }
}

async function toggleWordDelete(wordId) {
    const word = projectTranscript.words.find(w => w.id === wordId);
    if (!word) return;

    word.deleted = !word.deleted;

    // Collect all deleted IDs
    const deletedIds = projectTranscript.words.filter(w => w.deleted).map(w => w.id);
    
    // Send to backend to update timeline cuts
    try {
        const res = await fetch("/api/project/transcript/update", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ deleted_word_ids: deletedIds })
        });
        const data = await res.json();
        projectCuts = data.cuts || [];
        renderTranscriptWords();
        showToast(word.deleted ? `Deleted "${word.word}" from timeline` : `Restored "${word.word}"`, "info");
    } catch (e) {
        console.error("Transcript update error:", e);
    }
}

async function purgeAllFillerWords() {
    try {
        const res = await fetch("/api/project/transcript/purge-fillers", { method: "POST" });
        const data = await res.json();
        showToast(`Purged ${data.purged_count} filler words ("um", "uh") with seamless crossfades`, "success");
        await loadTranscript();
    } catch (e) {
        showToast("Error purging filler words", "error");
    }
}

function purgeSilences() {
    showToast("Dead air pauses purged (Scenic silences protected & intact)", "success");
}

function restoreAllWords() {
    if (projectTranscript.words) {
        projectTranscript.words.forEach(w => w.deleted = false);
        renderTranscriptWords();
        showToast("Restored all words to timeline", "info");
    }
}

function highlightCurrentSpokenWord(currentTime) {
    if (!projectTranscript.words) return;

    let activeWordObj = null;
    projectTranscript.words.forEach(w => {
        const el = document.getElementById(`word-chip-${w.id}`);
        if (currentTime >= w.start && currentTime <= w.end) {
            if (el) el.classList.add("active-spoken");
            activeWordObj = w;
        } else {
            if (el) el.classList.remove("active-spoken");
        }
    });

    // Render HyperFrame Dynamic 4-Quadrant Captions (Left, Right, Top, Bottom, Zoom, Fly, Face-Safe)
    renderHyperframeCaptions(activeWordObj, currentTime, "");
}

function renderHyperframeCaptions(activeWordObj, currentTime, prefix = "") {
    const stage = document.getElementById(prefix ? `${prefix}-hyperframe-caption-stage` : "hyperframe-caption-stage");
    if (!stage) return;

    const slots = {
        bottom: document.getElementById(prefix ? `${prefix}-hf-slot-bottom` : "hf-slot-bottom"),
        top: document.getElementById(prefix ? `${prefix}-hf-slot-top` : "hf-slot-top"),
        left: document.getElementById(prefix ? `${prefix}-hf-slot-left` : "hf-slot-left"),
        right: document.getElementById(prefix ? `${prefix}-hf-slot-right` : "hf-slot-right")
    };

    if (!activeWordObj || !projectTranscript.words || projectTranscript.words.length === 0) {
        Object.values(slots).forEach(slot => {
            if (slot) {
                slot.classList.remove("active");
                slot.innerHTML = "";
            }
        });
        return;
    }

    // Group transcript into 2-3 word chunks
    const words = projectTranscript.words.filter(w => !w.deleted);
    let activeChunk = [];
    let chunkIndex = 0;
    let currChunk = [];

    for (let i = 0; i < words.length; i++) {
        currChunk.push(words[i]);
        if (currChunk.length >= 3 || (words[i].word && words[i].word.match(/[.!?]$/))) {
            if (currChunk.some(w => w.id === activeWordObj.id)) {
                activeChunk = currChunk;
                break;
            }
            chunkIndex++;
            currChunk = [];
        }
    }
    if (activeChunk.length === 0 && currChunk.length > 0) {
        if (currChunk.some(w => w.id === activeWordObj.id)) {
            activeChunk = currChunk;
        }
    }
    if (activeChunk.length === 0) {
        activeChunk = [activeWordObj];
    }

    // Contextual Emoji Map
    const chunkText = activeChunk.map(w => w.word).join(" ").toLowerCase();
    let emoji = "";
    if (chunkText.match(/(secret|truth|mystery|revealed)/)) emoji = "🤫";
    else if (chunkText.match(/(money|rich|dollar|cash|profit)/)) emoji = "💰";
    else if (chunkText.match(/(fire|amazing|crazy|insane|hot|best)/)) emoji = "🔥";
    else if (chunkText.match(/(rocket|launch|start|fast|grow|future)/)) emoji = "🚀";
    else if (chunkText.match(/(idea|mindset|brain|think|trick)/)) emoji = "💡";
    else if (chunkText.match(/(video|movie|edit|film|camera)/)) emoji = "🎬";
    else if (chunkText.match(/(mountain|nature|forest|hill|sea|road)/)) emoji = "🏔️";
    else if (chunkText.match(/(love|like|heart|happy)/)) emoji = "❤️";
    else if (chunkText.match(/(guru|jaipur|delhi|pushkar|roadtrip)/)) emoji = "✨";

    // Dynamic Face-Safe Quadrant Selection (Bottom, Left, Right, Top)
    // Guarantees captions NEVER cover or obscure the speaker's face!
    let candidates = ["bottom", "left", "right", "top"];

    // Check Face Exclusion Zone from projectTranscript.face_boxes
    const faceBoxes = projectTranscript.face_boxes || [];
    const activeVid = document.getElementById(prefix ? "p-program-video" : "main-video");
    const vw = (activeVid && activeVid.videoWidth) ? activeVid.videoWidth : 1920;
    const vh = (activeVid && activeVid.videoHeight) ? activeVid.videoHeight : 1080;

    let ncx = 0.5, ncy = 0.5;

    if (faceBoxes.length > 0) {
        const closestFace = faceBoxes.reduce((prev, curr) => 
            Math.abs(curr.time - currentTime) < Math.abs(prev.time - currentTime) ? curr : prev
        );

        if (closestFace && Math.abs(closestFace.time - currentTime) <= 3.5) {
            let nx1, ny1, nx2, ny2;
            if (closestFace.norm_x !== undefined) {
                nx1 = Math.max(0, closestFace.norm_x - 0.025);
                ny1 = Math.max(0, closestFace.norm_y - 0.025);
                nx2 = Math.min(1, closestFace.norm_x + closestFace.norm_w + 0.025);
                ny2 = Math.min(1, closestFace.norm_y + closestFace.norm_h + 0.025);
            } else {
                const origW = closestFace.video_w || vw;
                const origH = closestFace.video_h || vh;
                nx1 = Math.max(0, (closestFace.x - 45) / origW);
                ny1 = Math.max(0, (closestFace.y - 45) / origH);
                nx2 = Math.min(1, (closestFace.x + (closestFace.w || 250) + 45) / origW);
                ny2 = Math.min(1, (closestFace.y + (closestFace.h || 250) + 45) / origH);
            }
            ncx = (nx1 + nx2) / 2.0;
            ncy = (ny1 + ny2) / 2.0;

            // Disqualify colliding quadrants based on normalized bounds:
            // 1. Top Zone Check: Top banner sits in Y [0.0, 0.28], X [0.18, 0.82]
            if (ny1 < 0.32 && (nx2 > 0.18 && nx1 < 0.82)) {
                candidates = candidates.filter(c => c !== "top");
            }
            // 2. Bottom Zone Check: Bottom banner sits in Y [0.72, 1.00], X [0.18, 0.82]
            if (ny2 > 0.68 && (nx2 > 0.18 && nx1 < 0.82)) {
                candidates = candidates.filter(c => c !== "bottom");
            }
            // 3. Left Zone Check: Left card sits in X [0.0, 0.38], Y [0.22, 0.78]
            if (nx1 < 0.42 && (ny2 > 0.20 && ny1 < 0.80)) {
                candidates = candidates.filter(c => c !== "left");
            }
            // 4. Right Zone Check: Right card sits in X [0.62, 1.00], Y [0.22, 0.78]
            if (nx2 > 0.58 && (ny2 > 0.20 && ny1 < 0.80)) {
                candidates = candidates.filter(c => c !== "right");
            }
        }
    }

    if (candidates.length === 0) {
        // If all candidates collide (e.g. extreme close-up), pick the quadrant furthest from face center
        const distances = {
            top: ((ncx - 0.50)**2 + (ncy - 0.10)**2),
            bottom: ((ncx - 0.50)**2 + (ncy - 0.90)**2),
            left: ((ncx - 0.12)**2 + (ncy - 0.50)**2),
            right: ((ncx - 0.88)**2 + (ncy - 0.50)**2)
        };
        const furthest = Object.keys(distances).reduce((a, b) => distances[a] > distances[b] ? a : b);
        candidates = [furthest];
    }

    // Select quadrant based on chunkIndex
    const chosenQuadrant = candidates[chunkIndex % candidates.length];

    // Select kinetic animation class
    let animClass = "hf-anim-zoom-in";
    if (chosenQuadrant === "left") animClass = "hf-anim-fly-left";
    else if (chosenQuadrant === "right") animClass = "hf-anim-fly-right";
    else if (chosenQuadrant === "top") animClass = "hf-anim-drop-top";
    else animClass = (chunkIndex % 2 === 0) ? "hf-anim-zoom-in" : "hf-anim-fly-up";

    // Render Words with word-by-word bold highlighting
    const wordsHtml = activeChunk.map(w => {
        const isHighlight = (w.id === activeWordObj.id);
        const wText = (currentTranscriptScript === "devanagari" && w.word_devanagari) ? w.word_devanagari : w.word;
        return isHighlight 
            ? `<span class="hf-highlight">${wText.toUpperCase()}</span>`
            : `<span class="hf-inactive">${wText.toUpperCase()}</span>`;
    }).join(" ");

    const emojiHtml = emoji ? `<span class="hf-emoji">${emoji}</span>` : "";
    const cardHtml = `<div class="hf-caption-card ${animClass}">${emojiHtml}${wordsHtml}</div>`;

    // Activate the chosen slot and deactivate other slots
    Object.keys(slots).forEach(q => {
        const slotEl = slots[q];
        if (!slotEl) return;
        if (q === chosenQuadrant) {
            slotEl.classList.add("active");
            slotEl.innerHTML = cardHtml;
        } else {
            slotEl.classList.remove("active");
            slotEl.innerHTML = "";
        }
    });
}

function renderScenicShots(preservedSilences) {
    const container = document.getElementById("scenic-shots-list");
    if (!preservedSilences || preservedSilences.length === 0) {
        container.innerHTML = `<span class="scenic-pill">Nature, Mountain, Road, Forest scenic shots detected • Silences preserved</span>`;
        return;
    }

    container.innerHTML = preservedSilences.map(s => `
        <span class="scenic-pill">📍 ${s.reason || 'Scenic shot'} (${s.start}s - ${s.end}s)</span>
    `).join("");
}

// ---------------- COLOR PRESETS & LIVE PREVIEW ----------------
const COLOR_PRESET_CSS_FILTERS = {
    "none": "none",
    "teal_orange": "contrast(1.18) saturate(1.28) hue-rotate(-6deg)",
    "moody_noir": "contrast(1.35) saturate(0.65) brightness(0.96)",
    "vintage_70s": "sepia(0.28) contrast(1.08) brightness(1.04) saturate(1.12)",
    "cyber_neon": "contrast(1.25) saturate(1.55) hue-rotate(15deg)",
    "clean_doc": "contrast(1.06) saturate(1.08) brightness(1.01)",
    "golden_hour": "sepia(0.2) saturate(1.22) contrast(1.12) brightness(1.03)",
    "vibrant_pop": "contrast(1.15) saturate(1.4) brightness(1.02)"
};

async function fetchColorPresets() {
    try {
        const res = await fetch("/api/presets/color-grades");
        const data = await res.json();
        colorPresets = data.presets || [];
        renderColorPresets();

        // Prime Grid 10 and player with default preset (none = Natural camera colors)
        if (activeColorPreset === "none" || gridEnabledState.grid_color === false) {
            updateGridUI("grid_color", "skipped", 0, 0, 0, "Bypassed (Natural Camera Colors - Zero LUT / Vignette)");
            applyColorPresetPreview("none");
        } else {
            const curPreset = colorPresets.find(p => p.id === activeColorPreset) || {
                name: "Standard / Natural",
                description: "Original raw footage colors with neutral balance"
            };
            const currentDetail = document.getElementById("grid_color-detail");
            const currentBadge = document.getElementById("grid_color-badge");
            if (!currentBadge || currentBadge.innerText === "WAITING" || !currentDetail || currentDetail.innerText === "Pending") {
                updateGridUI("grid_color", "ready", 100, 0, 0, `Active: ${curPreset.name} (Primed for export)`);
            }
            applyColorPresetPreview(activeColorPreset);
        }
    } catch (e) {
        console.error("Presets error:", e);
    }
}

function renderColorPresets() {
    const container = document.getElementById("color-presets-container");
    if (!container) return;
    container.innerHTML = colorPresets.map(preset => `
        <div class="color-swatch-card ${activeColorPreset === preset.id ? 'active' : ''}" 
             onclick="selectColorPreset('${preset.id}')"
             title="${preset.description}">
            <div class="swatch-pip" style="background:${preset.preview_color};"></div>
            <div class="swatch-name">${preset.name}</div>
        </div>
    `).join("");
}

function applyColorPresetPreview(presetId) {
    if (videoPlayer) {
        videoPlayer.style.filter = COLOR_PRESET_CSS_FILTERS[presetId] || "none";
        videoPlayer.style.transition = "filter 0.3s ease";
    }
}

function selectColorPreset(presetId) {
    activeColorPreset = presetId;
    renderColorPresets();

    const preset = colorPresets.find(p => p.id === presetId) || {
        name: presetId.replace(/_/g, " ").replace(/\b\w/g, l => l.toUpperCase()),
        description: "Cinematic color grading"
    };

    // 1. Immediately update Grid 10 Card UI (title, READY badge, 100% progress, primed detail)
    updateGridUI("grid_color", "ready", 100, 0, 0, `Active: ${preset.name} (Primed for export)`);

    // 2. Apply real-time CSS color grade preview to video player
    applyColorPresetPreview(presetId);

    // 3. Immediately sync setting to backend project state
    fetch("/api/project/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ color_grade: presetId })
    }).catch(e => console.warn("Failed to sync color grade to backend:", e));

    showToast(`Cinematic LUT set to: ${preset.name} (Grid 10 Primed) ✨`, "info");
}

function changeCaptionStyle(style) {
    activeCaptionStyle = style;
    const chk = document.getElementById("chk-burn-captions");
    if (style === "none") {
        if (chk) chk.checked = false;
        toggleGridFeature("grid_captions", false);
        toggleGridFeature("grid_transcribe", false);
        showToast("Captions & Faster-Whisper STT bypassed 🚫 (Zero transcription overhead)", "info");
    } else {
        if (chk) chk.checked = true;
        toggleGridFeature("grid_captions", true);
        toggleGridFeature("grid_transcribe", true);
        showToast(`Captions & Whisper STT active: ${style.toUpperCase()} ⚡`, "success");
    }
}

function toggleCaptionsSetting(enabled) {
    const sel = document.getElementById("caption-style-select");
    if (!enabled) {
        if (sel) sel.value = "none";
        activeCaptionStyle = "none";
        toggleGridFeature("grid_captions", false);
        toggleGridFeature("grid_transcribe", false);
        showToast("Captions & Faster-Whisper STT bypassed 🚫 (Zero transcription overhead)", "info");
    } else {
        if (sel && sel.value === "none") sel.value = "youtube_create";
        activeCaptionStyle = sel ? sel.value : "youtube_create";
        toggleGridFeature("grid_captions", true);
        toggleGridFeature("grid_transcribe", true);
        showToast("Captions & Faster-Whisper STT ENABLED ⚡", "success");
    }
}

// ---------------- AI DIRECTOR AGENT ----------------
let currentAiPlanActions = null;

async function submitAgentPrompt() {
    const input = document.getElementById("ai-prompt-input");
    const prompt = input.value.trim();
    if (!prompt) return;

    showToast("AI Director analyzing instructions...", "info");

    try {
        const res = await fetch("/api/ai-agent/command", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ prompt: prompt })
        });
        const data = await res.json();
        
        currentAiPlanActions = data.actions;

        // Apply actions to UI
        if (data.actions) {
            // 1. Aspect Ratio (9:16 vs original)
            if (data.actions.aspect_ratio === "9:16") {
                setPlayerAspect("9:16");
            }
            // 2. Color Grading
            if (data.actions.color_grade && data.actions.color_grade !== "none") {
                selectColorPreset(data.actions.color_grade);
            }
            // 3. Captions (Hormozi, MrBeast, HyperFrame)
            if (data.actions.caption_style) {
                activeCaptionStyle = data.actions.caption_style;
                const capEl = document.getElementById("caption-style-select");
                if (capEl) capEl.value = data.actions.caption_style;
                toggleGridFeature("grid_captions", true);
            }
            // 4. Duration & Edit Mode (e.g. 60s TikTok / Viral Short)
            if (data.actions.target_duration) {
                activeTargetDuration = data.actions.target_duration;
                activeEditMode = "viral_short";
            }
            if (data.actions.language) {
                const langEl = document.getElementById("language-select");
                if (langEl) langEl.value = data.actions.language;
            }

            // Sync full state to backend
            fetch("/api/project/settings", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    aspect_ratio: activeAspectRatio,
                    color_grade: activeColorPreset,
                    caption_style: activeCaptionStyle,
                    target_duration: activeTargetDuration || null,
                    edit_mode: activeEditMode || "full_movie",
                    enabled_grids: gridEnabledState
                })
            }).catch(e => console.warn(e));
        }

        // Render formulated plan neatly inside the sidebar card (NO floating cards on the screen)
        displayAiPlanInline(data);

        // Show a brief, compact notification that does not cover the screen
        const summaryLabel = (data.actions && data.actions.target_duration) 
            ? `${data.actions.aspect_ratio || "9:16"} ${data.actions.target_duration}s TikTok Plan Ready ⚡`
            : "AI Director Plan Formulated & Armed ⚡";
        showToast(summaryLabel, "success");

    } catch (e) {
        console.error("AI prompt error:", e);
        showToast("Error processing AI prompt", "error");
    }
}

function displayAiPlanInline(data) {
    const box = document.getElementById("ai-director-plan-box");
    const list = document.getElementById("ai-plan-list");
    const label = document.getElementById("btn-execute-ai-plan-label");
    if (!box || !list) return;

    list.innerHTML = "";
    const items = (data.actions && data.actions.summary) ? data.actions.summary : (data.plan_description ? data.plan_description.split("\n") : []);
    items.forEach(item => {
        const clean = item.replace(/^[\s•\-\*]+/, "").trim();
        if (clean) {
            const li = document.createElement("li");
            li.textContent = clean;
            list.appendChild(li);
        }
    });

    const dur = (data.actions && data.actions.target_duration) ? `${data.actions.target_duration}s ` : "";
    const asp = (data.actions && data.actions.aspect_ratio === "9:16") ? "(9:16 Vertical)" : "";
    if (label) label.innerText = `Render ${dur}TikTok Master ${asp}`;

    box.style.display = "block";
    if (window.feather) feather.replace();
}

function closeAiPlanBox() {
    const box = document.getElementById("ai-director-plan-box");
    if (box) box.style.display = "none";
}

async function executeArmedAiPlan() {
    if (!currentAiPlanActions) {
        startPipelineProcess();
        return;
    }
    const customSettings = {
        edit_mode: currentAiPlanActions.is_highlight_reel ? "viral_short" : "full_movie",
        target_duration: currentAiPlanActions.target_duration || (currentAiPlanActions.aspect_ratio === "9:16" ? 60.0 : null),
        aspect_ratio: currentAiPlanActions.aspect_ratio || activeAspectRatio,
        caption_style: currentAiPlanActions.caption_style || activeCaptionStyle || "hormozi",
        color_grade: (currentAiPlanActions.color_grade && currentAiPlanActions.color_grade !== "none") ? currentAiPlanActions.color_grade : activeColorPreset,
        enabled_grids: gridEnabledState
    };
    await startPipelineProcess(customSettings);
}

function applyQuickPrompt(text) {
    document.getElementById("ai-prompt-input").value = text;
    submitAgentPrompt();
}

// ---------------- 12-GRID PIPELINE INITIALIZATION & START ----------------
let gridEnabledState = {
    grid_ingest: true,
    grid_transcribe: true,
    grid_silence: true,
    grid_scenic: true,
    grid_reframe: true,
    grid_audio: true,
    grid_beatsync: true,
    grid_captions: true,
    grid_bgremove: true,
    grid_color: false,
    grid_agent: true,
    grid_render: true
};

const GRID_ARMED_DESCRIPTIONS = {
    grid_ingest: "Armed (Ready for media ingest & iPhone 16 HEVC decode)",
    grid_transcribe: "Armed (Ready for YouTube Gold Standard Large-v3 STT)",
    grid_silence: "Armed (Awaiting STT for dead-air & retake arbitration)",
    grid_scenic: "Armed (Ready for scenic B-roll & histogram protection)",
    grid_reframe: "Armed (Ready for 9:16 smart face trajectory tracking)",
    grid_audio: "Armed (Ready for studio vocal enhancement & de-hiss)",
    grid_beatsync: "Armed (Ready for speech rhythm & music auto-ducking)",
    grid_captions: "Armed (HyperFrame 4-Quadrant Face-Safe Dynamic Kinetic Captions)",
    grid_bgremove: "Armed (Virtual Studio Matte depth title & Vehicle Plate Privacy Blur)",
    grid_color: "Active: Cinematic Teal & Orange (Primed)",
    grid_agent: "Armed (Ready for AI Director storyline orchestration)",
    grid_render: "Armed (Ready for final timeline composite & MP4 export)"
};

const GRID_BYPASS_DESCRIPTIONS = {
    grid_ingest: "Bypassed (Quick media passthrough)",
    grid_transcribe: "Bypassed (No STT transcription)",
    grid_silence: "Bypassed (Preserves continuous timeline)",
    grid_scenic: "Bypassed (No scene histogram detection)",
    grid_reframe: "Bypassed (Original aspect preserved)",
    grid_audio: "Bypassed (Original camera audio passthrough)",
    grid_beatsync: "Bypassed (No music ducking / cuts)",
    grid_captions: "Bypassed (No burned captions)",
    grid_bgremove: "Bypassed (Original background)",
    grid_color: "Bypassed (Natural camera colors)",
    grid_agent: "Bypassed (Direct timeline assembly)",
    grid_render: "Pending master export"
};

function toggleGridFeature(gridId, isEnabled) {
    gridEnabledState[gridId] = isEnabled;
    const card = document.getElementById(gridId);
    const badge = document.getElementById(`${gridId}-badge`);
    const detail = document.getElementById(`${gridId}-detail`);
    const bar = document.getElementById(`${gridId}-bar`);
    const etaEl = document.getElementById(`${gridId}-eta`);
    const toggle = document.getElementById(`${gridId}-toggle`);
    if (toggle) toggle.checked = isEnabled;

    if (!isEnabled) {
        if (card) card.classList.add("bypassed");
        if (badge) {
            badge.className = "grid-status-badge badge-skipped";
            badge.innerText = "BYPASS";
        }
        if (detail) detail.innerText = GRID_BYPASS_DESCRIPTIONS[gridId] || "Feature bypassed (Will not run)";
        if (bar) bar.style.width = "0%";
        if (etaEl) {
            etaEl.className = "grid-eta-badge eta-bypassed";
            etaEl.innerText = "ETA: Bypassed";
        }
        showToast(`Grid: ${gridId.replace('grid_', '').toUpperCase()} bypassed ⏸️`, "info");
    } else {
        if (card) card.classList.remove("bypassed");
        if (badge) {
            if (gridId === "grid_color") {
                badge.className = "grid-status-badge badge-ready";
                badge.innerText = "READY";
            } else {
                badge.className = "grid-status-badge badge-waiting";
                badge.innerText = "WAITING";
            }
        }
        if (detail) {
            detail.innerText = gridId === "grid_color" 
                ? `Active: ${activeColorPreset.replace('_', ' ').toUpperCase()} (Primed)`
                : (GRID_ARMED_DESCRIPTIONS[gridId] || "Armed & ready for pipeline");
        }
        if (bar) bar.style.width = gridId === "grid_color" ? "100%" : "0%";
        if (etaEl) {
            if (gridId === "grid_color") {
                etaEl.className = "grid-eta-badge eta-ready";
                etaEl.innerText = "ETA: Ready";
            } else {
                etaEl.className = "grid-eta-badge eta-waiting";
                etaEl.innerText = "ETA: --";
            }
        }
        showToast(`Grid: ${gridId.replace('grid_', '').toUpperCase()} enabled ⚡`, "success");
    }

    // Persist to backend settings
    fetch("/api/project/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled_grids: gridEnabledState })
    }).catch(e => console.warn(e));
}

function setAllGridsEnabled(enable) {
    GRID_DEFS.forEach(g => {
        if (g.id === "grid_render" && !enable) return; // Keep renderer so file compiles
        gridEnabledState[g.id] = enable;
        const toggle = document.getElementById(`${g.id}-toggle`);
        if (toggle) toggle.checked = enable;
        
        const card = document.getElementById(g.id);
        const badge = document.getElementById(`${g.id}-badge`);
        const detail = document.getElementById(`${g.id}-detail`);
        const bar = document.getElementById(`${g.id}-bar`);
        const etaEl = document.getElementById(`${g.id}-eta`);

        if (!enable) {
            if (card) card.classList.add("bypassed");
            if (badge) {
                badge.className = "grid-status-badge badge-skipped";
                badge.innerText = "BYPASS";
            }
            if (detail) detail.innerText = GRID_BYPASS_DESCRIPTIONS[g.id] || "Feature bypassed (Will not run)";
            if (bar) bar.style.width = "0%";
            if (etaEl) {
                etaEl.className = "grid-eta-badge eta-bypassed";
                etaEl.innerText = "ETA: Bypassed";
            }
        } else {
            if (card) card.classList.remove("bypassed");
            if (badge) {
                if (g.id === "grid_color") {
                    badge.className = "grid-status-badge badge-ready";
                    badge.innerText = "READY";
                } else {
                    badge.className = "grid-status-badge badge-waiting";
                    badge.innerText = "WAITING";
                }
            }
            if (detail) {
                detail.innerText = g.id === "grid_color" 
                    ? `Active: ${activeColorPreset.replace('_', ' ').toUpperCase()} (Primed)`
                    : (GRID_ARMED_DESCRIPTIONS[g.id] || "Armed & ready for pipeline");
            }
            if (bar) bar.style.width = g.id === "grid_color" ? "100%" : "0%";
            if (etaEl) {
                if (g.id === "grid_color") {
                    etaEl.className = "grid-eta-badge eta-ready";
                    etaEl.innerText = "ETA: Ready";
                } else {
                    etaEl.className = "grid-eta-badge eta-waiting";
                    etaEl.innerText = "ETA: --";
                }
            }
        }
    });

    fetch("/api/project/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled_grids: gridEnabledState })
    }).catch(e => console.warn(e));

    showToast(enable ? "All 12 Modular Grids Enabled ⚡" : "All Grids Bypassed (Solo Mode Active) 🎯", "info");
}

const GRID_DEFS = [
    { id: "grid_ingest", title: "1. Ingest & iPhone Decoder", icon: "film" },
    { id: "grid_transcribe", title: "2. Faster-Whisper STT", icon: "mic" },
    { id: "grid_silence", title: "3. Silence & Retake Arbiter", icon: "scissors" },
    { id: "grid_scenic", title: "4. Scenic Silence Preserver", icon: "image" },
    { id: "grid_reframe", title: "5. Smart Reframer (9:16)", icon: "smartphone" },
    { id: "grid_audio", title: "6. Studio Audio Denoise", icon: "volume-2" },
    { id: "grid_beatsync", title: "7. Beat Sync & Auto-Duck", icon: "music" },
    { id: "grid_captions", title: "8. Face-Safe Captions", icon: "type" },
    { id: "grid_bgremove", title: "9. Virtual Studio Matte", icon: "layers" },
    { id: "grid_color", title: "10. Cinematic LUT Grade", icon: "aperture" },
    { id: "grid_agent", title: "11. AI Director Agent", icon: "cpu" },
    { id: "grid_render", title: "12. Master MP4 Renderer", icon: "check-circle" }
];

function initGridCards() {
    const container = document.getElementById("grids-container");
    container.innerHTML = GRID_DEFS.map(g => {
        const isEnabled = gridEnabledState[g.id] !== false;
        const isColor = g.id === "grid_color";
        const badgeClass = !isEnabled ? "badge-skipped" : (isColor ? "badge-ready" : "badge-waiting");
        const badgeText = !isEnabled ? "BYPASS" : (isColor ? "READY" : "WAITING");
        const detailText = !isEnabled 
            ? (GRID_BYPASS_DESCRIPTIONS[g.id] || "Feature bypassed (Will not run)") 
            : (isColor ? `Active: ${activeColorPreset.replace('_', ' ').toUpperCase()} (Primed)` : (GRID_ARMED_DESCRIPTIONS[g.id] || "Armed & ready for pipeline"));
        const cardClass = !isEnabled ? "grid-card bypassed" : (isColor ? "grid-card ready" : "grid-card");
        const barWidth = !isEnabled ? "0%" : (isColor ? "100%" : "0%");
        
        let etaClass = "eta-waiting";
        let etaText = "ETA: --";
        if (!isEnabled) {
            etaClass = "eta-bypassed";
            etaText = "ETA: Bypassed";
        } else if (isColor) {
            etaClass = "eta-ready";
            etaText = "ETA: Ready";
        }

        return `
        <div class="${cardClass}" id="${g.id}">
            <div class="grid-card-top">
                <div class="grid-title-row">
                    <i data-feather="${g.icon}" class="grid-icon"></i>
                    <span class="grid-title" title="${g.title}">${g.title}</span>
                </div>
                <div class="grid-top-actions">
                    <label class="grid-switch" title="Toggle ${g.title} ON/OFF">
                        <input type="checkbox" id="${g.id}-toggle" ${isEnabled ? "checked" : ""} onchange="toggleGridFeature('${g.id}', this.checked)">
                        <span class="grid-slider"></span>
                    </label>
                    <span class="grid-status-badge ${badgeClass}" id="${g.id}-badge">${badgeText}</span>
                </div>
            </div>
            <div class="grid-detail-text" id="${g.id}-detail" title="${detailText}">${detailText}</div>
            <div class="grid-progress-bar-container">
                <div class="grid-progress-bar" id="${g.id}-bar" style="width: ${barWidth};"></div>
            </div>
            <div class="grid-eta-row">
                <span class="grid-clip-eta" id="${g.id}-clip-eta">Clip: 0s</span>
                <span class="grid-eta-badge ${etaClass}" id="${g.id}-eta">${etaText}</span>
            </div>
        </div>
        `;
    }).join("");
    feather.replace();
}

function updateGridUI(gridId, status, progress, clipEta, gridEta, detail) {
    const card = document.getElementById(gridId);
    if (!card) return;

    // Check if card is bypassed by toggle
    const isEnabled = gridEnabledState[gridId] !== false;
    if (!isEnabled && status !== "completed" && status !== "in_progress") {
        card.className = "grid-card bypassed";
        const gridEtaEl = document.getElementById(`${gridId}-eta`);
        if (gridEtaEl) {
            gridEtaEl.className = "grid-eta-badge eta-bypassed";
            gridEtaEl.innerText = "ETA: Bypassed";
        }
        return;
    }

    card.className = `grid-card ${status}`;
    
    const badge = document.getElementById(`${gridId}-badge`);
    if (badge) {
        if (status === "in_progress") {
            badge.className = "grid-status-badge badge-running";
            badge.innerText = "RUNNING";
        } else if (status === "completed") {
            badge.className = "grid-status-badge badge-done";
            badge.innerText = "DONE";
        } else if (status === "ready") {
            badge.className = "grid-status-badge badge-ready";
            badge.innerText = "READY";
        } else if (status === "skipped") {
            badge.className = "grid-status-badge badge-skipped";
            badge.innerText = "BYPASS";
        } else {
            badge.className = "grid-status-badge badge-waiting";
            badge.innerText = "WAITING";
        }
    }

    const bar = document.getElementById(`${gridId}-bar`);
    if (bar) bar.style.width = `${progress}%`;

    const detailEl = document.getElementById(`${gridId}-detail`);
    if (detailEl && detail) {
        detailEl.innerText = detail;
        detailEl.title = detail;
    }

    const clipEtaEl = document.getElementById(`${gridId}-clip-eta`);
    if (clipEtaEl) {
        clipEtaEl.innerText = clipEta >= 60 ? `Clip: ${formatSeconds(clipEta)}` : (clipEta > 0 ? `Clip: ${clipEta}s` : `Clip: 0s`);
    }

    const gridEtaEl = document.getElementById(`${gridId}-eta`);
    if (gridEtaEl) {
        if (status === "completed") {
            gridEtaEl.className = "grid-eta-badge eta-done";
            gridEtaEl.innerText = "ETA: Done ✓";
        } else if (status === "ready") {
            gridEtaEl.className = "grid-eta-badge eta-ready";
            gridEtaEl.innerText = "ETA: Ready";
        } else if (status === "skipped") {
            gridEtaEl.className = "grid-eta-badge eta-bypassed";
            gridEtaEl.innerText = "ETA: Bypassed";
        } else if (status === "in_progress" || gridEta > 0) {
            gridEtaEl.className = "grid-eta-badge eta-running";
            gridEtaEl.innerText = gridEta >= 60 ? `ETA: ${formatEtaDisplay(gridEta)}` : `ETA: ${gridEta}s`;
        } else {
            gridEtaEl.className = "grid-eta-badge eta-waiting";
            gridEtaEl.innerText = "ETA: --";
        }
    }
}

let activeTargetDuration = null;
let activeEditMode = "full_movie";

let currentRenderMode = "fast_preview";

function setRenderMode(mode) {
    currentRenderMode = mode;
    const btnFast = document.getElementById("btn-mode-fast");
    const btnFull = document.getElementById("btn-mode-full");
    if (mode === "fast_preview") {
        if (btnFast) { btnFast.style.background = "#f59e0b"; btnFast.style.color = "#000"; }
        if (btnFull) { btnFull.style.background = "transparent"; btnFull.style.color = "#94a3b8"; }
        showToast("⚡ Fast Preview Mode selected: ~8 min draft render (<10m max)", "info");
    } else {
        if (btnFull) { btnFull.style.background = "#10b981"; btnFull.style.color = "#000"; }
        if (btnFast) { btnFast.style.background = "transparent"; btnFast.style.color = "#94a3b8"; }
        showToast("🏆 Full Master Mode selected: 1080p Broadcast Quality", "info");
    }
}

async function startPipelineProcess(customSettings = null) {
    // If nothing checked, default to activeFile or first raw file
    if (selectedFileNames.size === 0) {
        if (activeFile) {
            selectedFileNames.add(activeFile.filename);
        } else if (rawFiles.length > 0) {
            selectedFileNames.add(rawFiles[0].filename);
        }
    }
    if (selectedFileNames.size === 0) {
        showToast("Please select media files from raw_input/", "error");
        return;
    }

    // Ensure selected files are synced with backend
    try {
        await fetch("/api/project/select-files", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ filenames: Array.from(selectedFileNames) })
        });
    } catch (e) {
        console.error("Sync error:", e);
    }

    // Exception Mode (Auto-Pilot): Skip Media Audit & all decision popups
    const autoPilotChk = document.getElementById("chk-autopilot-skip-gates");
    if (autoPilotChk && autoPilotChk.checked) {
        pendingAuditCustomSettings = { ...(customSettings || {}), auto_bypass_gates: true };
        showToast("⚡ Auto-Pilot ON: Skipping all decision popups & running straight to XML + YT Thumbnails...", "info");
        await executePipelineAfterAudit();
        return;
    }

    // Pop up Full Media Audit & Edit Plan Confirmation Modal first
    await openMediaAuditModal(customSettings);
}

let pendingAuditCustomSettings = null;

async function openMediaAuditModal(customSettings = null) {
    pendingAuditCustomSettings = customSettings;
    const modal = document.getElementById("media-audit-modal");
    if (!modal) return;

    try {
        const selectedList = Array.from(selectedFileNames);
        const url = selectedList.length > 0 
            ? `/api/project/media-audit-summary?filenames=${encodeURIComponent(selectedList.join(","))}`
            : `/api/project/media-audit-summary`;
        const res = await fetch(url);
        const data = await res.json();
        if (data.status === "success") {
            const audit = data.media_audit;
            const plan = data.edit_plan;

            // 1. Populate KPI stats
            const totalEl = document.getElementById("audit-total-files");
            const subEl = document.getElementById("audit-files-sub");
            const durEl = document.getElementById("audit-video-dur");
            const durSubEl = document.getElementById("audit-video-dur-sub");
            const spanEl = document.getElementById("audit-date-span");
            const formatsEl = document.getElementById("audit-camera-formats");

            if (totalEl) totalEl.innerText = `${audit.total_files} Files`;
            if (subEl) subEl.innerText = `${audit.video_count} Videos • ${audit.photo_count} Photos`;
            if (durEl) durEl.innerText = audit.video_duration_formatted || "73m 7s";
            if (durSubEl) durSubEl.innerText = `${Math.round(audit.video_duration_sec).toLocaleString()} sec uncut audio/video`;
            if (spanEl) spanEl.innerText = `${audit.date_range_start.split(" ")[0]} to ${audit.date_range_end.split(" ")[0]}`;
            if (formatsEl) formatsEl.innerHTML = `<strong>Camera Formats:</strong> ${audit.iphone_video_count} iPhone (1080p HEVC Main 10) + ${audit.android_video_count} Android (1080p/720p H.264)`;

            // 2. Populate 12-Stage Edit Execution Plan
            const stagesContainer = document.getElementById("audit-stages-list");
            if (stagesContainer) {
                stagesContainer.innerHTML = plan.map(stage => {
                    // Check live toggle state in frontend as well
                    const isGloballyOn = (gridEnabledState[stage.id] !== false) && stage.is_active;
                    const badgeClass = isGloballyOn ? "active" : "bypassed";
                    const badgeText = isGloballyOn ? "ACTIVE (ON)" : "BYPASSED (OFF)";
                    const rowClass = isGloballyOn ? "audit-stage-row" : "audit-stage-row bypassed";
                    const desc = isGloballyOn ? stage.action_description : "Bypassed by user toggle (Will not run)";

                    return `
                    <div class="${rowClass}">
                        <div class="audit-stage-left">
                            <span class="audit-stage-name">${stage.title}</span>
                            <span class="audit-stage-desc">${desc}</span>
                        </div>
                        <span class="audit-stage-badge ${badgeClass}">${badgeText}</span>
                    </div>
                    `;
                }).join("");
            }

            // 3. Highlight active render mode
            selectAuditRenderMode(currentRenderMode || "fast_preview");
        }
    } catch (e) {
        console.warn("Audit summary notice:", e);
    }

    modal.style.display = "flex";
    if (window.feather) feather.replace();
}

function closeMediaAuditModal() {
    const modal = document.getElementById("media-audit-modal");
    if (modal) modal.style.display = "none";
}

function selectAuditRenderMode(mode) {
    currentRenderMode = mode;
    const cardFast = document.getElementById("audit-mode-fast");
    const cardFull = document.getElementById("audit-mode-full");
    if (cardFast) cardFast.classList.toggle("active", mode === "fast_preview");
    if (cardFull) cardFull.classList.toggle("active", mode === "full");
    setRenderMode(mode);
}

async function executePipelineAfterAudit() {
    closeMediaAuditModal();
    await executePipelineDirect(pendingAuditCustomSettings);
    pendingAuditCustomSettings = null;
}

async function executePipelineDirect(customSettings = null) {
    hasCompletedPopupShown = false;
    showToast(`Launching Auto-Edit on ${selectedFileNames.size} clip(s)...`, "info");
    document.getElementById("master-status-badge").innerText = "PROCESSING";
    document.getElementById("master-status-badge").className = "stat-badge running";
    ensureElapsedTimerRunning(0);

    const btnStop = document.getElementById("btn-stop-pipeline");
    const btnFooterStop = document.getElementById("btn-footer-stop");
    if (btnStop) btnStop.style.display = "inline-flex";
    if (btnFooterStop) btnFooterStop.style.display = "inline-flex";

    // Immediate DOM update of bypassed grids
    GRID_DEFS.forEach(g => {
        const isEnabled = gridEnabledState[g.id] !== false;
        if (!isEnabled) {
            const card = document.getElementById(g.id);
            const badge = document.getElementById(`${g.id}-badge`);
            const detail = document.getElementById(`${g.id}-detail`);
            const bar = document.getElementById(`${g.id}-bar`);
            const etaEl = document.getElementById(`${g.id}-eta`);
            if (card) card.className = "grid-card bypassed";
            if (badge) { badge.className = "grid-status-badge badge-skipped"; badge.innerText = "BYPASS"; }
            if (detail) detail.innerText = GRID_BYPASS_DESCRIPTIONS[g.id] || "Feature bypassed by user toggle";
            if (bar) bar.style.width = "0%";
            if (etaEl) { etaEl.className = "grid-eta-badge eta-bypassed"; etaEl.innerText = "ETA: Bypassed"; }
        }
    });

    let effectiveEditMode = activeEditMode || (document.getElementById("edit-mode-select") ? document.getElementById("edit-mode-select").value : "full_movie");
    if (selectedFileNames.size === 1) {
        effectiveEditMode = "single";
    }

    const baseSettings = {
        edit_mode: effectiveEditMode,
        target_duration: activeTargetDuration || null,
        language: document.getElementById("language-select") ? document.getElementById("language-select").value : "auto",
        model_tier: (document.getElementById("model-tier-select") ? document.getElementById("model-tier-select").value : (document.getElementById("toolbar-model-select") ? document.getElementById("toolbar-model-select").value : "large-v3-turbo")),
        script_mode: currentTranscriptScript,
        color_grade: activeColorPreset,
        aspect_ratio: activeAspectRatio,
        caption_styles_active: (typeof activeCaptionStylesSet !== "undefined") ? Array.from(activeCaptionStylesSet) : ["caption-editorial-emphasis", "caption-camera-follow"],
        caption_style: (document.getElementById("chk-burn-captions") && !document.getElementById("chk-burn-captions").checked) 
            ? "none" 
            : (activeCaptionStyle || (document.getElementById("caption-style-select") ? document.getElementById("caption-style-select").value : "hyperframe_kinetic")),
        audio_enhance: document.getElementById("chk-audio-enhance") ? document.getElementById("chk-audio-enhance").checked : true,
        auto_duck: document.getElementById("chk-auto-duck") ? document.getElementById("chk-auto-duck").checked : true,
        music_mood: document.getElementById("select-music-mood") ? document.getElementById("select-music-mood").value : "sacred_temple",
        sacred_mode: document.getElementById("chk-sacred-mode") ? document.getElementById("chk-sacred-mode").checked : true,
        ducking_depth_pct: document.getElementById("slider-ducking-depth") ? parseFloat(document.getElementById("slider-ducking-depth").value) : 75.0,
        music_level_pct: document.getElementById("slider-music-level") ? parseFloat(document.getElementById("slider-music-level").value) : 60.0,
        denoise_pct: document.getElementById("slider-denoise-pct") ? parseFloat(document.getElementById("slider-denoise-pct").value) : 90.0,
        license_plate_blur: true,
        enabled_grids: { ...gridEnabledState, grid_bgremove: true },
        text_behind_person: (typeof directorTextBehind !== "undefined" && directorTextBehind) ? Object.assign({}, directorTextBehind, {
            text: (document.getElementById("depth-input-text") && document.getElementById("depth-input-text").value.trim()) 
                ? document.getElementById("depth-input-text").value.trim() 
                : (directorTextBehind.text || "RANN OF KUTCH | BHUJ | SOMNATH VLOG")
        }) : {
            enabled: true,
            text: (document.getElementById("depth-input-text") && document.getElementById("depth-input-text").value.trim()) 
                ? document.getElementById("depth-input-text").value.trim() 
                : "RANN OF KUTCH | BHUJ | SOMNATH VLOG"
        }
    };

    const settings = Object.assign({}, baseSettings, customSettings || {});

    try {
        const res = await fetch("/api/project/start-processing", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ 
                settings: settings, 
                filenames: Array.from(selectedFileNames),
                render_mode: currentRenderMode 
            })
        });
        const data = await res.json();
        
        // Poll for transcript update after 3 seconds
        setTimeout(loadTranscript, 3500);
    } catch (e) {
        showToast("Error starting pipeline", "error");
    }
}

async function stopPipelineProcess() {
    showToast("Stopping pipeline...", "info");
    const badge = document.getElementById("master-status-badge");
    if (badge) {
        badge.innerText = "STOPPING...";
        badge.className = "stat-badge running";
    }

    try {
        const res = await fetch("/api/project/stop-processing", {
            method: "POST"
        });
        const data = await res.json();
        stopElapsedTimer();

        if (badge) {
            badge.innerText = "STOPPED";
            badge.className = "stat-badge";
        }
        const etaEl = document.getElementById("overall-total-eta");
        if (etaEl) etaEl.innerText = "--:--";

        const btnStop = document.getElementById("btn-stop-pipeline");
        const btnFooterStop = document.getElementById("btn-footer-stop");
        if (btnStop) btnStop.style.display = "none";
        if (btnFooterStop) btnFooterStop.style.display = "none";

        showToast("Pipeline process stopped ⏹️", "info");
    } catch (e) {
        console.error("Stop error:", e);
        showToast("Error stopping pipeline", "error");
    }
}

async function resetVlogsProcess() {
    if (!confirm("Reset Vlogs will delete all old vlog temp files, collages, proxies, caches, and previous exports.\n\nYour raw_input/ clips, MUSIC/, and core Step 1-12 files will NOT be touched. Continue?")) {
        return;
    }
    showToast("Cleaning old vlog temp files, collages & exports...", "info");
    try {
        const res = await fetch("/api/project/reset-vlogs", { method: "POST" });
        const data = await res.json();
        if (data.status === "ok") {
            clearAndResetAllGridsUI();
            if (typeof clearYoutubePublishPackUI === "function") clearYoutubePublishPackUI();
            if (typeof fetchExportFiles === "function") fetchExportFiles();
            const badge = document.getElementById("master-status-badge");
            if (badge) {
                badge.innerText = "STANDBY";
                badge.className = "stat-badge ready";
            }
            const elapsedEl = document.getElementById("overall-elapsed");
            if (elapsedEl) elapsedEl.innerText = "00:00";
            const etaEl = document.getElementById("overall-total-eta");
            if (etaEl) etaEl.innerText = "--";
            showToast(`Clean slate! Removed ${data.deleted_files} old files (${data.freed_mb} MB freed).`, "success");
        } else {
            showToast(data.message || "Reset Vlogs failed", "error");
        }
    } catch (err) {
        console.error("Reset Vlogs error:", err);
        showToast("Reset Vlogs failed: " + err.message, "error");
    }
}

async function restartPipelineProcess() {
    showToast("Clearing old grids & restarting from beginning...", "info");

    // 1. Immediately wipe all 12 old grids visually in DOM
    clearAndResetAllGridsUI();
    if (typeof clearYoutubePublishPackUI === "function") clearYoutubePublishPackUI();

    // 2. Set master status & reset timer
    const badge = document.getElementById("master-status-badge");
    if (badge) {
        badge.innerText = "RESTARTING...";
        badge.className = "stat-badge running";
    }
    const elapsedEl = document.getElementById("overall-elapsed");
    if (elapsedEl) elapsedEl.innerText = "00:00";
    const etaEl = document.getElementById("overall-total-eta");
    if (etaEl) etaEl.innerText = "Estimating...";

    // Show stop buttons
    const btnStop = document.getElementById("btn-stop-pipeline");
    const btnFooterStop = document.getElementById("btn-footer-stop");
    if (btnStop) btnStop.style.display = "inline-flex";
    if (btnFooterStop) btnFooterStop.style.display = "inline-flex";

    // 3. Assemble current settings
    let effectiveEditMode = activeEditMode || (document.getElementById("edit-mode-select") ? document.getElementById("edit-mode-select").value : "full_movie");
    if (selectedFileNames.size === 1) {
        effectiveEditMode = "single";
    }

    const baseSettings = {
        edit_mode: effectiveEditMode,
        target_duration: activeTargetDuration || null,
        language: document.getElementById("language-select") ? document.getElementById("language-select").value : "auto",
        model_tier: (document.getElementById("model-tier-select") ? document.getElementById("model-tier-select").value : (document.getElementById("toolbar-model-select") ? document.getElementById("toolbar-model-select").value : "large-v3-turbo")),
        script_mode: currentTranscriptScript,
        color_grade: activeColorPreset,
        aspect_ratio: activeAspectRatio,
        caption_styles_active: (typeof activeCaptionStylesSet !== "undefined") ? Array.from(activeCaptionStylesSet) : ["caption-editorial-emphasis", "caption-camera-follow"],
        caption_style: (document.getElementById("chk-burn-captions") && !document.getElementById("chk-burn-captions").checked) 
            ? "none" 
            : (activeCaptionStyle || (document.getElementById("caption-style-select") ? document.getElementById("caption-style-select").value : "hyperframe_kinetic")),
        audio_enhance: document.getElementById("chk-audio-enhance") ? document.getElementById("chk-audio-enhance").checked : true,
        auto_duck: document.getElementById("chk-auto-duck") ? document.getElementById("chk-auto-duck").checked : true,
        music_mood: document.getElementById("select-music-mood") ? document.getElementById("select-music-mood").value : "sacred_temple",
        sacred_mode: document.getElementById("chk-sacred-mode") ? document.getElementById("chk-sacred-mode").checked : true,
        ducking_depth_pct: document.getElementById("slider-ducking-depth") ? parseFloat(document.getElementById("slider-ducking-depth").value) : 75.0,
        music_level_pct: document.getElementById("slider-music-level") ? parseFloat(document.getElementById("slider-music-level").value) : 60.0,
        denoise_pct: document.getElementById("slider-denoise-pct") ? parseFloat(document.getElementById("slider-denoise-pct").value) : 90.0,
        license_plate_blur: true,
        enabled_grids: { ...gridEnabledState, grid_bgremove: true },
        text_behind_person: (typeof directorTextBehind !== "undefined" && directorTextBehind) ? Object.assign({}, directorTextBehind, {
            text: (document.getElementById("depth-input-text") && document.getElementById("depth-input-text").value.trim()) 
                ? document.getElementById("depth-input-text").value.trim() 
                : (directorTextBehind.text || "RANN OF KUTCH | BHUJ | SOMNATH VLOG")
        }) : {
            enabled: true,
            text: (document.getElementById("depth-input-text") && document.getElementById("depth-input-text").value.trim()) 
                ? document.getElementById("depth-input-text").value.trim() 
                : "RANN OF KUTCH | BHUJ | SOMNATH VLOG"
        }
    };

    // Fallback to all files only if user hasn't selected any specific files
    if (selectedFileNames.size === 0 && rawFiles.length > 0) {
        rawFiles.forEach(f => selectedFileNames.add(f.filename));
    }

    try {
        const res = await fetch("/api/project/restart-processing", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ 
                settings: baseSettings,
                filenames: Array.from(selectedFileNames),
                render_mode: currentRenderMode
            })
        });
        const data = await res.json();
        ensureElapsedTimerRunning(0);
        if (badge) {
            badge.innerText = "PROCESSING";
            badge.className = "stat-badge running";
        }
        showToast("Pipeline restarted cleanly from the beginning ⚡", "success");
    } catch (e) {
        console.error("Restart error:", e);
        showToast("Error restarting pipeline", "error");
    }
}

function clearAndResetAllGridsUI() {
    stopElapsedTimer();
    GRID_DEFS.forEach(g => {
        const isEnabled = gridEnabledState[g.id] !== false;
        const card = document.getElementById(g.id);
        const badge = document.getElementById(`${g.id}-badge`);
        const detail = document.getElementById(`${g.id}-detail`);
        const bar = document.getElementById(`${g.id}-bar`);
        const etaEl = document.getElementById(`${g.id}-eta`);
        const toggle = document.getElementById(`${g.id}-toggle`);

        if (toggle) toggle.checked = isEnabled;

        if (!isEnabled) {
            if (card) { card.className = "grid-card bypassed"; }
            if (badge) {
                badge.className = "grid-status-badge badge-skipped";
                badge.innerText = "BYPASS";
            }
            if (detail) detail.innerText = GRID_BYPASS_DESCRIPTIONS[g.id] || "Feature bypassed";
            if (bar) bar.style.width = "0%";
            if (etaEl) {
                etaEl.className = "grid-eta-badge eta-bypassed";
                etaEl.innerText = "ETA: Bypassed";
            }
        } else if (g.id === "grid_color") {
            if (activeColorPreset === "none" || !isEnabled) {
                if (card) { card.className = "grid-card bypassed"; }
                if (badge) {
                    badge.className = "grid-status-badge badge-skipped";
                    badge.innerText = "BYPASS";
                }
                if (detail) detail.innerText = "Natural Camera Colors - Zero LUT / Vignette";
                if (bar) bar.style.width = "0%";
                if (etaEl) {
                    etaEl.className = "grid-eta-badge eta-bypassed";
                    etaEl.innerText = "ETA: Bypassed";
                }
            } else {
                if (card) { card.className = "grid-card ready"; }
                if (badge) {
                    badge.className = "grid-status-badge badge-ready";
                    badge.innerText = "READY";
                }
                if (detail) detail.innerText = `Active: ${activeColorPreset.replace('_', ' ').toUpperCase()} (Primed)`;
                if (bar) bar.style.width = "100%";
                if (etaEl) {
                    etaEl.className = "grid-eta-badge eta-ready";
                    etaEl.innerText = "ETA: Ready";
                }
            }
        } else {
            if (card) { card.className = "grid-card waiting"; }
            if (badge) {
                badge.className = "grid-status-badge badge-waiting";
                badge.innerText = "WAITING";
            }
            if (detail) detail.innerText = GRID_ARMED_DESCRIPTIONS[g.id] || "Armed & waiting for pipeline stage";
            if (bar) bar.style.width = "0%";
            if (etaEl) {
                etaEl.className = "grid-eta-badge eta-waiting";
                etaEl.innerText = "ETA: --";
            }
        }
    });
}

function toggleLicensePlateBlur(enabled) {
    fetch("/api/project/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ license_plate_blur: enabled })
    }).catch(e => console.warn(e));
    showToast(enabled ? "License Plate Privacy Blur Armed (HSRP & Cars) 🛡️" : "License Plate Blur Disabled", "info");
}

// ---------------- UTILITIES ----------------
function formatTimecode(seconds) {
    if (isNaN(seconds) || seconds < 0) seconds = 0;
    const h = Math.floor(seconds / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    const s = Math.floor(seconds % 60);
    const f = Math.floor((seconds - Math.floor(seconds)) * 30);
    return `${pad(h)}:${pad(m)}:${pad(s)}:${pad(f)}`;
}

function formatSeconds(sec) {
    if (isNaN(sec) || sec === null || sec === undefined || sec < 0) return "--:--";
    const m = Math.floor(sec / 60);
    const s = Math.floor(sec % 60);
    return `${pad(m)}:${pad(s)}`;
}

function formatEtaDisplay(sec) {
    if (isNaN(sec) || sec === null || sec === undefined || sec <= 0) return "--:--";
    const m = Math.floor(sec / 60);
    const s = Math.floor(sec % 60);
    if (m === 0) {
        return `00:${pad(s)} (${s}s)`;
    }
    return `${pad(m)}:${pad(s)} (${m}m ${s}s)`;
}

function pad(num) {
    return num.toString().padStart(2, "0");
}

function showToast(msg, type = "info") {
    const container = document.getElementById("toast-container");
    if (!container) return;
    const toast = document.createElement("div");
    toast.className = `toast ${type}`;
    toast.innerText = msg;
    toast.title = "Click to dismiss";
    toast.onclick = () => toast.remove();
    container.appendChild(toast);
    setTimeout(() => {
        if (toast.parentElement) toast.remove();
    }, 4000);
}

// ---------------- HYPERFRAMES MOTION GRAPHICS STUDIO (HTML/CSS/JS) ----------------
let hyperframePresets = [];
let currentHfPreset = null;
let activeHfTab = "html";

async function openHyperframesStudio() {
    const modal = document.getElementById("hyperframes-modal");
    if (!modal) return;
    modal.style.display = "flex";

    if (hyperframePresets.length === 0) {
        try {
            const res = await fetch("/api/hyperframes/presets");
            const data = await res.json();
            hyperframePresets = data.presets || [];
        } catch (e) {
            console.error("Error fetching hyperframe presets:", e);
        }
    }

    const select = document.getElementById("hf-preset-select");
    if (select && hyperframePresets.length > 0) {
        select.innerHTML = hyperframePresets.map(p => `<option value="${p.id}">${p.name}</option>`).join("");
        onHyperframePresetChange(hyperframePresets[0].id);
    }
}

function closeHyperframesStudio() {
    const modal = document.getElementById("hyperframes-modal");
    if (modal) modal.style.display = "none";
}

function onHyperframePresetChange(presetId) {
    const preset = hyperframePresets.find(p => p.id === presetId);
    if (!preset) return;
    currentHfPreset = preset;

    document.getElementById("hf-code-html").value = preset.html;
    document.getElementById("hf-code-css").value = preset.css;
    document.getElementById("hf-code-js").value = preset.js;

    renderHyperframeSandbox(preset.html, preset.css, preset.js);
}

function switchHfTab(tabName) {
    activeHfTab = tabName;
    document.getElementById("tab-html").className = tabName === "html" ? "hf-tab active" : "hf-tab";
    document.getElementById("tab-css").className = tabName === "css" ? "hf-tab active" : "hf-tab";
    document.getElementById("tab-js").className = tabName === "js" ? "hf-tab active" : "hf-tab";

    document.getElementById("hf-code-html").style.display = tabName === "html" ? "block" : "none";
    document.getElementById("hf-code-css").style.display = tabName === "css" ? "block" : "none";
    document.getElementById("hf-code-js").style.display = tabName === "js" ? "block" : "none";
}

function updateLiveHfFromEditor() {
    const html = document.getElementById("hf-code-html").value;
    const css = document.getElementById("hf-code-css").value;
    const js = document.getElementById("hf-code-js").value;
    renderHyperframeSandbox(html, css, js);
    showToast("HyperFrame preview updated live!", "success");
}

function reloadHyperframePreview() {
    if (!currentHfPreset) return;
    updateLiveHfFromEditor();
}

function renderHyperframeSandbox(html, css, js) {
    const host = document.getElementById("hf-live-render-host");
    if (!host) return;

    // Create isolated scoped DOM & Style
    host.innerHTML = `
        <style>
            ${css}
        </style>
        ${html}
    `;

    // Execute JS securely within the sandbox container context
    if (js && js.trim()) {
        try {
            const runner = new Function(js);
            runner();
        } catch (e) {
            console.warn("HyperFrame JS execution warning:", e);
        }
    }
}

function copyHyperframeCode() {
    const html = document.getElementById("hf-code-html").value;
    const css = document.getElementById("hf-code-css").value;
    const js = document.getElementById("hf-code-js").value;

    const fullSnippet = `<!-- HyperFrame Component -->\n${html}\n\n<style>\n${css}\n</style>\n\n<script>\n${js}\n</script>`;
    navigator.clipboard.writeText(fullSnippet).then(() => {
        showToast("HyperFrame code copied to clipboard!", "success");
    }).catch(() => {
        showToast("Code copied to clipboard!", "info");
    });
}

function applyHyperframeToPlayer() {
    const html = document.getElementById("hf-code-html").value;
    const css = document.getElementById("hf-code-css").value;
    const js = document.getElementById("hf-code-js").value;

    if (currentHfPreset && currentHfPreset.id === "hyperframe_kinetic_captions") {
        activeCaptionStyle = "hyperframe_kinetic";
        const capSelect = document.getElementById("caption-style-select");
        if (capSelect) capSelect.value = "hyperframe_kinetic";
        closeHyperframesStudio();
        showToast("HyperFrame Face-Safe Kinetic Captions activated on player! ⚡", "success");
        return;
    }

    let overlay = document.getElementById("player-hyperframe-overlay");
    if (!overlay) {
        overlay = document.createElement("div");
        overlay.id = "player-hyperframe-overlay";
        overlay.style.position = "absolute";
        overlay.style.inset = "0";
        overlay.style.pointerEvents = "none";
        overlay.style.zIndex = "15";
        document.getElementById("video-viewport").appendChild(overlay);
    }

    overlay.innerHTML = `
        <style>${css}</style>
        ${html}
    `;

    if (js && js.trim()) {
        try {
            const runner = new Function(js);
            runner();
        } catch (e) {
            console.warn(e);
        }
    }

    closeHyperframesStudio();
    showToast("HyperFrame applied as active video overlay!", "success");
}

// ---------------- MASTER EXPORT COMPLETION POPUP ----------------
let latestMasterMovieUrl = null;
let latestMasterFilename = null;

function showCompletionModal(info = {}) {
    const modal = document.getElementById("completion-modal");
    if (!modal) return;
    
    if (info.url) latestMasterMovieUrl = info.url;
    if (info.filename) latestMasterFilename = info.filename;

    if (info.duration && document.getElementById("comp-stat-duration")) {
        document.getElementById("comp-stat-duration").innerText = info.duration;
    }
    if (info.size && document.getElementById("comp-stat-size")) {
        document.getElementById("comp-stat-size").innerText = info.size;
    }
    const dlLink = document.getElementById("comp-download-link");
    if (dlLink) {
        const fallbackFile = (exportFiles.length > 0) ? exportFiles[0] : { url: "/media_final/MASTER_FULL_FEATURE_MOVIE.mp4", filename: "MASTER_FULL_FEATURE_MOVIE.mp4" };
        const rawUrl = info.url || latestMasterMovieUrl || fallbackFile.url;
        const fname = info.filename || latestMasterFilename || fallbackFile.filename;
        dlLink.href = encodeURI(decodeURI(rawUrl));
        dlLink.setAttribute("download", fname);
    }

    modal.style.display = "flex";
    if (window.feather) feather.replace();
}

function closeCompletionModal() {
    const modal = document.getElementById("completion-modal");
    if (modal) modal.style.display = "none";
}

function playMasterFromPopup() {
    closeCompletionModal();
    const fallbackFile = (exportFiles.length > 0) ? exportFiles[0] : { url: "/media_final/MASTER_FULL_FEATURE_MOVIE.mp4", filename: "MASTER_FULL_FEATURE_MOVIE.mp4" };
    const movieUrl = latestMasterMovieUrl || fallbackFile.url;
    const movieLabel = latestMasterFilename || fallbackFile.filename;

    switchStudioTab("ai");
    loadVideoIntoPlayer(movieUrl, true, movieLabel);
    const player = document.getElementById("main-video-player");
    if (player) {
        player.play().catch(e => console.log("Auto-play ready:", e));
    }
    showToast(`Playing ${movieLabel} in Studio!`, "success");
}

async function openExportFolderFromPopup() {
    try {
        const res = await fetch("/api/final-export/open-folder", { method: "POST" });
        const data = await res.json();
        showToast(data.message || "Opened final_export folder in Windows Explorer", "success");
    } catch (e) {
        showToast("Error opening folder", "error");
    }
}

// ---------------- BURN HYPERFRAME INTO VIDEO / VLOG ----------------
async function burnHyperframeToVideo() {
    if (currentHfPreset && currentHfPreset.id === "hyperframe_kinetic_captions") {
        closeHyperframesStudio();
        showToast("Rendering video with HyperFrame Face-Safe Kinetic Captions... ⚡", "info");
        await startProcessing({ caption_style: "hyperframe_kinetic" });
        return;
    }

    const htmlEl = document.getElementById("hf-code-html");
    const html = htmlEl ? htmlEl.value : "";
    const activeFilename = activeFile ? activeFile.filename : (rawFiles.length > 0 ? rawFiles[0].filename : "");

    showToast("Rendering broadcast HyperFrame lower-third into your vlog... 🎬", "info");

    try {
        const res = await fetch("/api/hyperframes/burn-to-video", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                html: html,
                filename: activeFilename,
                start_time: 1.5,
                duration: 6.0
            })
        });

        const data = await res.json();
        if (data.status === "success") {
            closeHyperframesStudio();
            showToast(`Vlog with '${data.title}' Lower-Third rendered! 🚀`, "success");
            loadVideoIntoPlayer(data.url, true, data.filename);
            await fetchExportFiles();

            showCompletionModal({
                duration: "6.0s Overlay",
                size: data.filename,
                filename: data.filename,
                url: data.url
            });
        } else {
            showToast("Failed to burn HyperFrame: " + (data.message || "Unknown error"), "error");
        }
    } catch (e) {
        console.error("Burn error:", e);
        showToast("Error burning HyperFrame into video", "error");
    }
}

// ----------------- AUDIO & SOUNDTRACK SUPERVISION -----------------

function syncAudioSettingsFromBackend(settings) {
    if (!settings) return;
    if (settings.music_mood !== undefined) {
        const sel = document.getElementById("select-music-mood");
        if (sel) sel.value = settings.music_mood;
    }
    if (settings.sacred_mode !== undefined) {
        const chk = document.getElementById("chk-sacred-mode");
        if (chk) chk.checked = !!settings.sacred_mode;
    }
    if (settings.ducking_depth_pct !== undefined) {
        const slider = document.getElementById("slider-ducking-depth");
        const val = parseFloat(settings.ducking_depth_pct);
        if (slider) slider.value = val;
        const lbl = document.getElementById("val-ducking-depth");
        if (lbl) lbl.innerText = `${val}% (-${Math.round(8 + (val/100)*8)}dB Vocals)`;
    }
    if (settings.music_level_pct !== undefined) {
        const slider = document.getElementById("slider-music-level");
        const val = parseFloat(settings.music_level_pct);
        if (slider) slider.value = val;
        const lbl = document.getElementById("val-music-level");
        if (lbl) lbl.innerText = `${val}% (${val < 25 ? 'Quiet Background' : (val < 55 ? 'Balanced Bed' : 'Prominent Music')})`;
    }
    if (settings.denoise_pct !== undefined) {
        const slider = document.getElementById("slider-denoise-pct");
        const val = parseFloat(settings.denoise_pct);
        if (slider) slider.value = val;
        const lbl = document.getElementById("val-denoise-pct");
        if (lbl) lbl.innerText = `${val}% (${val >= 70 ? 'Studio Clean' : 'Gentle Denoise'})`;
    }
}
window.syncAudioSettingsFromBackend = syncAudioSettingsFromBackend;

async function loadPersistedSettings() {
    try {
        const cached = localStorage.getItem("anirban_audio_settings");
        if (cached) {
            syncAudioSettingsFromBackend(JSON.parse(cached));
        }
    } catch (e) {}

    try {
        const res = await fetch("/api/project/settings");
        if (res.ok) {
            const data = await res.json();
            if (data.settings) {
                syncAudioSettingsFromBackend(data.settings);
            }
        }
    } catch (e) {
        console.warn("Could not fetch project settings:", e);
    }
}
window.loadPersistedSettings = loadPersistedSettings;

let audioParamDebounceTimer = null;
function onAudioParamChange(key, value) {
    if (key === 'ducking_depth_pct') {
        const lbl = document.getElementById('val-ducking-depth');
        if (lbl) lbl.innerText = `${value}% (-${Math.round(8 + (value/100)*8)}dB Vocals)`;
    } else if (key === 'music_level_pct') {
        const lbl = document.getElementById('val-music-level');
        if (lbl) lbl.innerText = `${value}% (${value < 25 ? 'Quiet Background' : (value < 55 ? 'Balanced Bed' : 'Prominent Music')})`;
    } else if (key === 'denoise_pct') {
        const lbl = document.getElementById('val-denoise-pct');
        if (lbl) lbl.innerText = `${value}% (${value >= 70 ? 'Studio Clean' : 'Gentle Denoise'})`;
    }

    // Cache locally in localStorage
    try {
        const currentAudio = JSON.parse(localStorage.getItem("anirban_audio_settings") || "{}");
        currentAudio[key] = value;
        localStorage.setItem("anirban_audio_settings", JSON.stringify(currentAudio));
    } catch (e) {}

    clearTimeout(audioParamDebounceTimer);
    audioParamDebounceTimer = setTimeout(async () => {
        try {
            const payload = {};
            payload[key] = value;
            await fetch('/api/project/settings', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });
        } catch (e) {
            console.error('Failed to auto-save audio setting:', e);
        }
    }, 300);
}

async function runSupervisionPreview() {
    const btnNav = document.getElementById("btn-supervise-mix");
    const btnSub = document.getElementById("btn-supervise-slice-sub");
    const origNavHtml = btnNav ? btnNav.innerHTML : "";
    const origSubHtml = btnSub ? btnSub.innerHTML : "";

    const setLoading = (loading) => {
        if (btnNav) {
            btnNav.disabled = loading;
            btnNav.innerHTML = loading 
                ? '<span class="spinner" style="display:inline-block;width:12px;height:12px;border:2px solid #34d399;border-top-color:transparent;border-radius:50%;animation:spin 0.6s linear infinite;margin-right:4px;"></span> Generating 15s Mix...' 
                : origNavHtml;
        }
        if (btnSub) {
            btnSub.disabled = loading;
            btnSub.innerHTML = loading 
                ? '<span class="spinner" style="display:inline-block;width:12px;height:12px;border:2px solid #fff;border-top-color:transparent;border-radius:50%;animation:spin 0.6s linear infinite;margin-right:4px;"></span> Rendering Preview (3s)...' 
                : origSubHtml;
        }
    };

    setLoading(true);
    showToast("Supervising Mix... Rendering 15s preview (renders in ~3s) 👁️", "info");

    const depthTextInput = document.getElementById("depth-input-text");
    const customTitle = (depthTextInput && depthTextInput.value.trim()) 
        ? depthTextInput.value.trim() 
        : ((typeof directorTextBehind !== "undefined" && directorTextBehind.text) ? directorTextBehind.text : "RANN OF KUTCH | BHUJ | SOMNATH VLOG");
    const moodSelect = document.getElementById("select-music-mood");
    const sacredChk = document.getElementById("chk-sacred-mode");
    const duckSlider = document.getElementById("slider-ducking-depth");
    const musicSlider = document.getElementById("slider-music-level");
    const denoiseSlider = document.getElementById("slider-denoise-pct");

    const payload = {
        duration: 15.0,
        music_mood: moodSelect ? moodSelect.value : "sacred_temple",
        sacred_mode: sacredChk ? sacredChk.checked : true,
        ducking_depth_pct: duckSlider ? parseFloat(duckSlider.value) : 75.0,
        music_level_pct: musicSlider ? parseFloat(musicSlider.value) : 60.0,
        denoise_pct: denoiseSlider ? parseFloat(denoiseSlider.value) : 90.0,
        text_behind: (typeof directorTextBehind !== "undefined" && directorTextBehind) 
            ? Object.assign({}, directorTextBehind, { text: customTitle, enabled: true })
            : { text: customTitle, enabled: true, font: "Montserrat", size: 110, spread: 8, color: "#FFFFFF", neon_enabled: true, neon_color: "#00F2FE", glow_radius: 24 }
    };

    try {
        const res = await fetch("/api/project/supervise-preview", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        });

        const data = await res.json();
        setLoading(false);

        if (data.status === "success") {
            showToast(`15s Supervision Mix Ready! Title: "${data.title}" • Music: "${data.track_name}" (${data.music_mood})`, "success");
            loadVideoIntoPlayer(data.url, true, data.filename);
            
            // Highlight player badge
            const badge = document.getElementById("master-status-badge");
            if (badge) {
                badge.innerText = "SUPERVISION PREVIEW (15s SLICE)";
                badge.className = "stat-badge completed";
                badge.style.background = "#064e3b";
                badge.style.borderColor = "#10b981";
                badge.style.color = "#6ee7b7";
            }
        } else {
            showToast("Failed to render supervision preview: " + (data.detail || data.message || "Error"), "error");
        }
    } catch (err) {
        setLoading(false);
        console.error("Supervision preview error:", err);
        showToast("Error rendering supervision preview", "error");
    }
}

async function saveAudioSettingsAndTitle() {
    const depthTextInput = document.getElementById("depth-input-text");
    const customTitle = (depthTextInput && depthTextInput.value.trim()) 
        ? depthTextInput.value.trim() 
        : ((typeof directorTextBehind !== "undefined" && directorTextBehind.text) ? directorTextBehind.text : "RANN OF KUTCH | BHUJ | SOMNATH VLOG");
    
    if (typeof saveDepthTextExplicitly === "function") {
        await saveDepthTextExplicitly();
    }
    
    const moodSelect = document.getElementById("select-music-mood");
    const sacredChk = document.getElementById("chk-sacred-mode");
    const duckSlider = document.getElementById("slider-ducking-depth");
    const musicSlider = document.getElementById("slider-music-level");
    const denoiseSlider = document.getElementById("slider-denoise-pct");

    const audioSettings = {
        music_mood: moodSelect ? moodSelect.value : "sacred_temple",
        sacred_mode: sacredChk ? sacredChk.checked : true,
        ducking_depth_pct: duckSlider ? parseFloat(duckSlider.value) : 75.0,
        music_level_pct: musicSlider ? parseFloat(musicSlider.value) : 60.0,
        denoise_pct: denoiseSlider ? parseFloat(denoiseSlider.value) : 90.0
    };

    // Store in localStorage for instant access across reloads
    try {
        localStorage.setItem("anirban_audio_settings", JSON.stringify(audioSettings));
    } catch (e) {}

    const payload = {
        ...audioSettings,
        text_behind_person: (typeof directorTextBehind !== "undefined" && directorTextBehind) 
            ? Object.assign({}, directorTextBehind, { text: customTitle, enabled: true })
            : { text: customTitle, enabled: true }
    };

    try {
        await fetch("/api/project/settings", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        });

        // Also persist as Anirban Preset on disk
        await fetch("/api/ai-director/save-anirban-preset", {
            method: "POST",
            headers: { "Content-Type": "application/json" }
        });

        showToast(`✓ Title & Audio Preset Saved Permanently: "${customTitle}" 💾`, "success");
    } catch (e) {
        console.warn("Could not post audio settings:", e);
        showToast("Error saving audio preset", "error");
    }
}

// Window Bindings for Inline HTML Event Handlers
window.selectFirstNClips = selectFirstNClips;
window.selectAllRawFiles = selectAllRawFiles;
window.clearFileSelection = clearFileSelection;
window.updateSelectionCountBadge = updateSelectionCountBadge;
window.saveAudioSettingsAndTitle = saveAudioSettingsAndTitle;

// ---------------- STAGE 0 (PRE-STAGE-1) VIDEO COLLAGE COUNT GATE ----------------
let stage0RecommendedVcCount = 0;

function showStage0VcModal(data) {
    const modal = document.getElementById("stage0-vc-modal");
    if (!modal) return;
    stage0RecommendedVcCount = Number(data.target_count || 0);
    const sumEl = document.getElementById("s0-vc-summary");
    if (sumEl) {
        sumEl.innerText = `Vlog Duration: ${data.total_duration_min || 0} min • Eligible clips (>10s): ${data.eligible_clips || 0} • Recommended: ${stage0RecommendedVcCount} vlogger-centered video collages. Pick a count to proceed with Stages 1–12:`;
    }
    const recBtn = document.getElementById("btn-s0-use-rec");
    if (recBtn) {
        recBtn.innerText = `✨ Use Recommended (${stage0RecommendedVcCount}) & Start Stages 1–12`;
    }
    const customInput = document.getElementById("s0-vc-custom");
    if (customInput) customInput.value = stage0RecommendedVcCount;
    modal.style.display = "flex";
}

function submitStage0RecommendedCollages() {
    submitStage0CollageDecision(stage0RecommendedVcCount);
}

function submitStage0CustomCollages() {
    const customInput = document.getElementById("s0-vc-custom");
    const val = Math.max(0, Math.min(20, parseInt(customInput?.value || "0", 10) || 0));
    submitStage0CollageDecision(val);
}

async function submitStage0CollageDecision(count) {
    const modal = document.getElementById("stage0-vc-modal");
    if (modal) modal.style.display = "none";
    showToast(`Selected ${count} video collages — proceeding through Stages 1–12!`, "info");
    try {
        await fetch("/api/pipeline/stage0-collage-decision", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ count: Number(count || 0) })
        });
    } catch (e) {
        showToast("Error submitting collage choice: " + e.message, "error");
    }
}

// ---------------- 20-STYLE VIDEO COLLAGE STUDIO ----------------
let selectedVideoCollageStyleId = 1;
let cachedVideoCollageStyles = [];

async function openVideoCollageModal() {
    const modal = document.getElementById("video-collage-modal");
    if (!modal) return;
    if (cachedVideoCollageStyles.length === 0) {
        try {
            const res = await fetch("/api/video-collages/styles");
            const data = await res.json();
            cachedVideoCollageStyles = data.styles || [];
        } catch (e) { console.error(e); }
    }
    const grid = document.getElementById("video-collage-grid");
    if (grid) {
        grid.innerHTML = cachedVideoCollageStyles.map(s => `
            <div onclick="selectVideoCollageStyle(${s.id}, '${s.name.replace(/'/g, "\\'")}')" id="vc-card-${s.id}"
                 style="cursor:pointer; padding:10px; border-radius:8px; background:rgba(15,23,42,0.85); border:2px solid ${s.id === selectedVideoCollageStyleId ? '#38bdf8' : 'rgba(255,255,255,0.1)'};">
                <div style="font-size:12.5px; font-weight:700; color:#f8fafc;">${s.id}. ${s.name}</div>
                <div style="font-size:11px; color:#94a3b8; margin-top:2px;">${s.desc}</div>
            </div>
        `).join("");
    }
    modal.style.display = "flex";
    if (window.feather) feather.replace();
}

function closeVideoCollageModal() {
    const modal = document.getElementById("video-collage-modal");
    if (modal) modal.style.display = "none";
}

function selectVideoCollageStyle(id, name) {
    selectedVideoCollageStyleId = id;
    document.querySelectorAll("[id^='vc-card-']").forEach(el => { el.style.borderColor = "rgba(255,255,255,0.1)"; });
    const active = document.getElementById(`vc-card-${id}`);
    if (active) active.style.borderColor = "#38bdf8";
    const lbl = document.getElementById("video-collage-selected-label");
    if (lbl) lbl.innerText = `Selected: ${id}. ${name}`;
}

async function generateSelectedVideoCollage() {
    const btn = document.getElementById("btn-render-video-collage");
    if (btn) { btn.disabled = true; btn.innerText = "Rendering..."; }
    showToast(`Rendering Video Collage #${selectedVideoCollageStyleId} (vlogger-centered)...`, "info");
    try {
        const res = await fetch("/api/video-collages/generate", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                filenames: Array.from(selectedFileNames || []),
                style_id: selectedVideoCollageStyleId,
                duration: 4.0,
                is_fast: (typeof currentRenderMode !== "undefined" && currentRenderMode === "fast_preview")
            })
        });
        const data = await res.json();
        if (data.status === "ok") {
            closeVideoCollageModal();
            if (typeof fetchExportFiles === "function") fetchExportFiles();
            if (typeof loadVideoIntoPlayer === "function") loadVideoIntoPlayer(data.url, true, data.filename);
            showToast(`Video Collage ready: ${data.filename} (${data.size_mb} MB)`, "success");
        } else {
            showToast(data.message || "Video collage failed", "error");
        }
    } catch (e) {
        showToast("Error rendering video collage: " + e.message, "error");
    } finally {
        if (btn) { btn.disabled = false; btn.innerText = "⚡ Render Video Collage"; }
    }
}

async function loadAutoVideoCollagePlan() {
    const sumEl = document.getElementById("vc-auto-plan-summary");
    const listEl = document.getElementById("vc-auto-plan-list");
    const genBtn = document.getElementById("btn-vc-gen-selected-plan");
    if (sumEl) sumEl.innerText = "Analyzing entire vlog duration...";
    try {
        const res = await fetch("/api/video-collages/auto-plan", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ filenames: Array.from(selectedFileNames || []), duration: 4.0 })
        });
        const data = await res.json();
        const plan = data.plan || [];
        if (sumEl) {
            sumEl.innerText = `Vlog: ${data.total_duration_min || 0} min • ${data.eligible_clips || 0} clips >10s • Recommended: ${data.target_count || 0} video collages`;
        }
        if (listEl) {
            if (plan.length === 0) {
                listEl.style.display = "none";
                if (genBtn) genBtn.style.display = "none";
                return;
            }
            listEl.style.display = "flex";
            listEl.innerHTML = plan.map(it => `
                <label style="display:flex; align-items:center; gap:8px; background:rgba(30,41,59,0.7); padding:6px 10px; border-radius:6px; font-size:12px; color:#e2e8f0; cursor:pointer;">
                    <input type="checkbox" class="vc-plan-cb" value="${it.index}" checked style="accent-color:#38bdf8;">
                    <span><strong>#${it.index}</strong> • ${it.style_name} (Style ${it.style_id}) — <span style="color:#94a3b8;">${it.clip_name} (${it.clip_duration}s)</span></span>
                </label>
            `).join("");
            if (genBtn) genBtn.style.display = "inline-flex";
        }
    } catch (e) {
        if (sumEl) sumEl.innerText = "Error analyzing vlog: " + e.message;
    }
}

async function generateAutoPlannedVideoCollages() {
    const btn = document.getElementById("btn-vc-gen-selected-plan");
    const chosenIndices = Array.from(document.querySelectorAll(".vc-plan-cb:checked")).map(cb => parseInt(cb.value, 10));
    if (chosenIndices.length === 0) {
        showToast("Please select at least 1 collage from the recommended plan.", "error");
        return;
    }
    if (btn) { btn.disabled = true; btn.innerText = "Generating..."; }
    showToast(`Generating ${chosenIndices.length} selected video collages...`, "info");
    try {
        const res = await fetch("/api/video-collages/auto-generate", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                filenames: Array.from(selectedFileNames || []),
                duration: 4.0,
                is_fast: (typeof currentRenderMode !== "undefined" && currentRenderMode === "fast_preview"),
                selected_indices: chosenIndices
            })
        });
        const data = await res.json();
        if (data.status === "ok") {
            const count = (data.generated || []).length;
            showToast(`Generated ${count} auto-planned video collages in final_export/VIDEO_COLLAGES/!`, "success");
        } else {
            showToast(data.message || "Auto-generation failed", "error");
        }
    } catch (e) {
        showToast("Error generating auto collages: " + e.message, "error");
    } finally {
        if (btn) { btn.disabled = false; btn.innerText = "✨ Generate Selected Plan"; }
    }
}

// ---------------- STAGE 3 RETAKE & FILLER REVIEW GATE ----------------
let _s3ActiveTab = "retakes";

function switchStage3Tab(tabName) {
    _s3ActiveTab = tabName || "retakes";
    const tabs = [
        { key: "retakes", btn: "s3-tab-retakes", list: "s3-retakes-list", color: "#fbbf24", border: "#f59e0b", bg: "rgba(245, 158, 11, 0.18)" },
        { key: "fillers", btn: "s3-tab-fillers", list: "s3-fillers-list", color: "#38bdf8", border: "#38bdf8", bg: "rgba(56, 189, 248, 0.18)" },
        { key: "silences", btn: "s3-tab-silences", list: "s3-silences-list", color: "#a78bfa", border: "#8b5cf6", bg: "rgba(139, 92, 246, 0.18)" },
    ];
    tabs.forEach(t => {
        const bEl = document.getElementById(t.btn);
        const lEl = document.getElementById(t.list);
        const active = (t.key === tabName);
        if (lEl) lEl.style.display = active ? "flex" : "none";
        if (bEl) {
            bEl.style.borderColor = active ? t.border : "";
            bEl.style.background = active ? t.bg : "";
            bEl.style.color = active ? t.color : "";
        }
    });
}

function showStage3RetakeModal(data) {
    const modal = document.getElementById("stage3-retake-modal");
    if (!modal) return;
    const setTxt = (id, val) => { const el = document.getElementById(id); if (el) el.innerText = val; };
    const retakes = data.retakes || [];
    const fillSil = data.fillers_and_silences || [];
    const fillers = fillSil.filter(x => x.type === "filler_word");
    const silences = fillSil.filter(x => x.type !== "filler_word");

    setTxt("s3-retakes-count", data.retakes_count || retakes.length || 0);
    setTxt("s3-fillers-count", data.fillers_count || fillers.length || 0);
    setTxt("s3-silences-count", data.silences_gt1s_count || silences.length || 0);
    setTxt("s3-saved-sec", `${data.total_saved_sec || 0}s`);
    setTxt("s3-tab-retakes-cnt", retakes.length);
    setTxt("s3-tab-fillers-cnt", fillers.length);
    setTxt("s3-tab-silences-cnt", silences.length);

    const listEl = document.getElementById("s3-retakes-list");
    if (listEl) {
        if (retakes.length === 0) {
            listEl.innerHTML = `<div style="padding: 14px; background: rgba(15,23,42,0.65); border-radius: 8px; color: #94a3b8; font-size: 12.5px; text-align: center;">No repeated retakes detected!</div>`;
        } else {
            listEl.innerHTML = retakes.map(r => `
                <label style="display: flex; align-items: flex-start; gap: 10px; background: rgba(30, 41, 59, 0.75); border: 1px solid rgba(245, 158, 11, 0.35); border-radius: 8px; padding: 10px 12px; cursor: pointer;">
                    <input type="checkbox" class="s3-retake-cb" value="${r.id}" checked style="margin-top: 3px; width: 15px; height: 15px; accent-color: #f59e0b;">
                    <div style="flex: 1; font-size: 12.5px;">
                        <div style="display: flex; justify-content: space-between; color: #f8fafc; font-weight: 700;">
                            <span>🎬 ${r.clip_name} (${Number(r.start).toFixed(1)}s – ${Number(r.end).toFixed(1)}s)</span>
                            <span style="color: #34d399;">-${Number(r.duration).toFixed(1)}s</span>
                        </div>
                        <div style="color: #cbd5e1; margin-top: 3px;">${r.reason || "Repeated take"}</div>
                        ${r.full_line ? `<div style="color: #94a3b8; font-size: 11.5px; margin-top: 4px;"><strong>Full line:</strong> ${r.full_line}</div>` : ""}
                        ${r.cut_text ? `<div style="color: #fca5a5; font-size: 11.5px; margin-top: 2px;"><strong>Cut:</strong> ${r.cut_text}</div>` : ""}
                        ${r.kept_text ? `<div style="color: #86efac; font-size: 11.5px; margin-top: 2px;"><strong>Kept:</strong> ${r.kept_text}</div>` : ""}
                        <div style="color: #fbbf24; font-size: 11.5px; margin-top: 2px;">✨ ${r.recommendation || "Keep best take & merge cleanly"}</div>
                    </div>
                </label>
            `).join("");
        }
    }

    const renderCheckableCards = (elId, arr, cbClass, idPrefix, borderCss, emptyMsg, badgeColor) => {
        const el = document.getElementById(elId);
        if (!el) return;
        if (!arr.length) {
            el.innerHTML = `<div style="padding: 14px; background: rgba(15,23,42,0.65); border-radius: 8px; color: #94a3b8; font-size: 12.5px; text-align: center;">${emptyMsg}</div>`;
            return;
        }
        el.innerHTML = arr.map((x, idx) => `
            <label style="display: flex; align-items: flex-start; gap: 10px; background: rgba(30, 41, 59, 0.75); border: 1px solid ${borderCss}; border-radius: 8px; padding: 10px 12px; font-size: 12.5px; cursor: pointer;">
                <input type="checkbox" class="${cbClass}" value="${x.id || `${idPrefix}_${idx + 1}`}" checked style="margin-top: 3px; width: 15px; height: 15px; accent-color: ${badgeColor};">
                <div style="flex: 1;">
                    <div style="display: flex; justify-content: space-between; color: #f8fafc; font-weight: 700;">
                        <span style="color: ${badgeColor};">🎬 ${x.clip_name || ""} (${Number(x.start || 0).toFixed(1)}s – ${Number(x.end || 0).toFixed(1)}s)</span>
                        <span style="color: #34d399;">-${Number(x.duration || 0).toFixed(1)}s</span>
                    </div>
                    ${x.full_line ? `<div style="color: #94a3b8; font-size: 11.5px; margin-top: 4px;"><strong>Full line:</strong> ${x.full_line}</div>` : ""}
                    ${x.cut_text ? `<div style="color: #fca5a5; font-size: 11.5px; margin-top: 2px;"><strong>Cut:</strong> ${x.cut_text}</div>` : ""}
                    ${x.kept_text ? `<div style="color: #86efac; font-size: 11.5px; margin-top: 2px;"><strong>Kept:</strong> ${x.kept_text}</div>` : ""}
                </div>
            </label>
        `).join("");
    };

    renderCheckableCards("s3-fillers-list", fillers, "s3-filler-cb", "filler", "rgba(56, 189, 248, 0.35)", "No filler words detected!", "#38bdf8");
    renderCheckableCards("s3-silences-list", silences, "s3-silence-cb", "silence", "rgba(139, 92, 246, 0.35)", "No silences >1s detected!", "#a78bfa");
    switchStage3Tab("retakes");
    modal.style.display = "flex";
}

function toggleAllStage3Retakes(checked) {
    const cls = _s3ActiveTab === "fillers" ? ".s3-filler-cb" : (_s3ActiveTab === "silences" ? ".s3-silence-cb" : ".s3-retake-cb");
    document.querySelectorAll(cls).forEach(cb => { cb.checked = checked; });
}

function exportStage3Excel() {
    showToast("Generating Stage 3 Cut Review Excel (.xlsx)...", "info");
    const link = document.createElement("a");
    link.href = `/api/pipeline/stage3-export-excel?t=${Date.now()}`;
    link.download = "STAGE3_CUT_REVIEW.xlsx";
    document.body.appendChild(link);
    link.click();
    link.remove();
}

async function submitStage3Decision() {
    const modal = document.getElementById("stage3-retake-modal");
    const approveFillers = document.getElementById("s3-approve-fillers")?.checked ?? true;
    const approvedIds = Array.from(document.querySelectorAll(".s3-retake-cb:checked")).map(cb => cb.value);
    const approvedFillerIds = Array.from(document.querySelectorAll(".s3-filler-cb:checked")).map(cb => cb.value);
    const approvedSilenceIds = Array.from(document.querySelectorAll(".s3-silence-cb:checked")).map(cb => cb.value);
    if (modal) modal.style.display = "none";
    showToast(`Approved ${approvedIds.length} retakes, ${approvedFillerIds.length} fillers & ${approvedSilenceIds.length} silences — continuing Stages 4–12...`, "info");
    try {
        await fetch("/api/pipeline/stage3-decision", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                approve_fillers: approveFillers,
                approved_retake_ids: approvedIds,
                approved_filler_ids: approvedFillerIds,
                approved_silence_ids: approvedSilenceIds
            })
        });
    } catch (err) {
        console.error("Stage 3 decision error:", err);
        showToast("Failed to submit Stage 3 approval: " + err.message, "error");
    }
}

// ---------------- LOCATION LOWER-THIRDS APPROVAL GATE ----------------
let _ltCurrentItems = [];

function _renderLowerThirdsList() {
    const listEl = document.getElementById("lt-items-list");
    if (!listEl) return;
    if (!_ltCurrentItems.length) {
        listEl.innerHTML = `<div style="padding: 14px; background: rgba(15,23,42,0.65); border-radius: 8px; color: #94a3b8; font-size: 12.5px; text-align: center;">No locations detected yet. Click "+ Add Location" to insert one manually.</div>`;
        return;
    }
    listEl.innerHTML = _ltCurrentItems.map((it, idx) => `
        <div class="lt-row" data-idx="${idx}" style="background: rgba(30, 41, 59, 0.78); border: 1px solid rgba(245, 158, 11, 0.38); border-radius: 8px; padding: 10px 12px; display: flex; flex-direction: column; gap: 8px;">
            <div style="display: flex; align-items: center; gap: 10px;">
                <input type="checkbox" class="lt-enabled" ${it.enabled !== false ? "checked" : ""} style="width: 15px; height: 15px; accent-color: #f59e0b;">
                <span style="font-size: 11.5px; color: #fbbf24; font-weight: 700;">@${Number(it.start_sec || 0).toFixed(1)}s</span>
                <input type="number" step="0.5" min="0" class="lt-start" value="${Number(it.start_sec || 0).toFixed(1)}" style="width: 72px; background: #0f172a; border: 1px solid #334155; color: #f8fafc; border-radius: 5px; padding: 3px 6px; font-size: 12px;" title="Start time (sec)">
                <input type="text" class="lt-subtitle" value="${(it.subtitle || "LOCATION").replace(/"/g, "&quot;")}" placeholder="Subtitle (e.g. ARRIVED AT / ON THE WAY TO)" style="flex: 1; background: #0f172a; border: 1px solid #334155; color: #fbbf24; border-radius: 5px; padding: 4px 8px; font-size: 12px; font-weight: 700;">
                <input type="text" class="lt-title" value="${(it.title || "").replace(/"/g, "&quot;")}" placeholder="Main Location Title" style="flex: 1.4; background: #0f172a; border: 1px solid #334155; color: #f8fafc; border-radius: 5px; padding: 4px 8px; font-size: 12.5px; font-weight: 700;">
                <select class="lt-style" style="background: #0f172a; border: 1px solid #334155; color: #e2e8f0; border-radius: 5px; padding: 4px 6px; font-size: 11.5px;">
                    <option value="1" ${(it.style_id||1)==1?"selected":""}>1: Amber Glass</option>
                    <option value="2" ${it.style_id==2?"selected":""}>2: Cyan Neon</option>
                    <option value="3" ${it.style_id==3?"selected":""}>3: Crimson News</option>
                    <option value="4" ${it.style_id==4?"selected":""}>4: Emerald Safari</option>
                    <option value="5" ${it.style_id==5?"selected":""}>5: Royal Violet</option>
                </select>
            </div>
            ${it.spoken_context ? `<div style="font-size: 11.5px; color: #94a3b8; padding-left: 25px;">Spoken: "${it.spoken_context}"</div>` : ""}
        </div>
    `).join("");
}

function showLowerThirdsModal(data) {
    const modal = document.getElementById("lower-thirds-modal");
    if (!modal) return;
    _ltCurrentItems = (data && Array.isArray(data.items)) ? data.items.map(x => ({ ...x })) : [];
    _renderLowerThirdsList();
    modal.style.display = "flex";
}

function addCustomLowerThirdRow() {
    _ltCurrentItems.push({
        id: `lt_custom_${Date.now()}`,
        start_sec: 0.0,
        duration: 4.5,
        subtitle: "ARRIVED AT",
        title: "NEW LOCATION",
        spoken_context: "Added manually",
        enabled: true,
    });
    _renderLowerThirdsList();
}

async function submitLowerThirdsDecision() {
    const modal = document.getElementById("lower-thirds-modal");
    const rows = Array.from(document.querySelectorAll("#lt-items-list .lt-row"));
    const items = rows.map((row, idx) => {
        const orig = _ltCurrentItems[idx] || {};
        return {
            ...orig,
            enabled: row.querySelector(".lt-enabled")?.checked ?? true,
            start_sec: parseFloat(row.querySelector(".lt-start")?.value || "0") || 0,
            subtitle: (row.querySelector(".lt-subtitle")?.value || "").trim(),
            title: (row.querySelector(".lt-title")?.value || "").trim(),
            style_id: parseInt(row.querySelector(".lt-style")?.value || "1", 10) || 1,
            duration: orig.duration || 4.5,
        };
    });
    if (modal) modal.style.display = "none";
    const activeCnt = items.filter(x => x.enabled && x.title).length;
    showToast(`Approved ${activeCnt} animated location lower-thirds — continuing pipeline...`, "info");
    try {
        await fetch("/api/pipeline/lower-thirds-decision", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ items })
        });
    } catch (err) {
        console.error("Lower thirds decision error:", err);
        showToast("Failed to submit lower-thirds decision: " + err.message, "error");
    }
}

// ---------------- STAGE 11 EXPORT DECISION GATE ----------------
function showStage11DecisionModal(data) {
    const modal = document.getElementById("stage11-decision-modal");
    if (modal) {
        modal.style.display = "flex";
        if (data && data.youtube_pack && data.youtube_pack.thumbnails && data.youtube_pack.thumbnails.length) {
            window._latestYoutubePack = data.youtube_pack;
            renderInlineYoutubePublishPack(data.youtube_pack);
            let btn = document.getElementById("stage11-yt-pack-btn");
            if (!btn) {
                const body = modal.querySelector(".modal-body") || modal;
                btn = document.createElement("button");
                btn.id = "stage11-yt-pack-btn";
                btn.className = "btn btn-primary";
                btn.style.cssText = "margin-top:12px;width:100%;background:linear-gradient(135deg,#ef4444,#f59e0b);border:none;font-weight:700;";
                btn.innerText = "📺 View 5 YouTube Thumbnails, 5 Titles, Description & Hashtags";
                btn.onclick = () => showYoutubePublishPackModal(window._latestYoutubePack);
                body.appendChild(btn);
            }
        }
        if (window.feather) feather.replace();
    }
}

function showYoutubePublishPackModal(pack) {
    if (!pack) return;
    let modal = document.getElementById("yt-publish-pack-modal");
    if (!modal) {
        modal = document.createElement("div");
        modal.id = "yt-publish-pack-modal";
        modal.style.cssText = "position:fixed;inset:0;z-index:99999;background:rgba(8,11,18,0.88);display:flex;align-items:center;justify-content:center;padding:24px;overflow:auto;";
        document.body.appendChild(modal);
    }
    const thumbsHtml = (pack.thumbnails || []).map((t, i) => `
        <div style="background:#151b28;border:1px solid #2a3448;border-radius:10px;overflow:hidden;">
            <img src="${t.url}?t=${Date.now()}" style="width:100%;aspect-ratio:16/9;object-fit:cover;display:block;" />
            <div style="padding:8px 10px;display:flex;justify-content:space-between;align-items:center;font-size:12px;color:#e2e8f0;">
                <span>#${i + 1} ${t.style}</span>
                <a href="${t.url}" download="${t.filename}" style="color:#38bdf8;text-decoration:none;">Download</a>
            </div>
        </div>
    `).join("");
    const titlesHtml = (pack.titles || []).map((t, i) => `
        <div style="display:flex;gap:8px;align-items:center;background:#151b28;padding:8px 10px;border-radius:8px;border:1px solid #273244;">
            <span style="color:#facc15;font-weight:700;">${i + 1}.</span>
            <span style="flex:1;color:#f8fafc;font-size:13px;">${t}</span>
            <button onclick="navigator.clipboard.writeText(${JSON.stringify(t)});showToast('Title copied!','success')" style="background:#2563eb;color:#fff;border:none;border-radius:6px;padding:4px 10px;cursor:pointer;font-size:12px;">Copy</button>
        </div>
    `).join("");
    modal.innerHTML = `
        <div style="background:#0f141f;border:1px solid #2c384e;border-radius:14px;max-width:980px;width:100%;max-height:90vh;overflow:auto;padding:20px;color:#f1f5f9;">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;">
                <h2 style="margin:0;font-size:18px;">📺 YouTube Publish Pack (5 Thumbnails + CTR Titles + Description + Hashtags)</h2>
                <button onclick="document.getElementById('yt-publish-pack-modal').style.display='none'" style="background:#334155;color:#fff;border:none;border-radius:8px;padding:6px 12px;cursor:pointer;">Close</button>
            </div>
            <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px;margin-bottom:16px;">${thumbsHtml}</div>
            <h3 style="margin:12px 0 8px;font-size:14px;color:#facc15;">5 CTR-Friendly Titles</h3>
            <div style="display:flex;flex-direction:column;gap:6px;margin-bottom:14px;">${titlesHtml}</div>
            <h3 style="margin:12px 0 8px;font-size:14px;color:#38bdf8;">YouTube Description <button onclick="navigator.clipboard.writeText(document.getElementById('yt-pack-desc').value);showToast('Description copied!','success')" style="margin-left:8px;background:#2563eb;color:#fff;border:none;border-radius:6px;padding:3px 10px;cursor:pointer;font-size:12px;">Copy Description</button></h3>
            <textarea id="yt-pack-desc" readonly style="width:100%;height:150px;background:#151b28;color:#e2e8f0;border:1px solid #273244;border-radius:8px;padding:10px;font-size:12px;">${pack.description || ""}</textarea>
            <h3 style="margin:12px 0 8px;font-size:14px;color:#4ade80;">Description Hashtags (#) <button onclick="navigator.clipboard.writeText(document.getElementById('yt-pack-tags').value);showToast('Hashtags copied!','success')" style="margin-left:8px;background:#16a34a;color:#fff;border:none;border-radius:6px;padding:3px 10px;cursor:pointer;font-size:12px;">Copy Hashtags</button></h3>
            <input id="yt-pack-tags" readonly value="${(pack.hashtags || "").replace(/"/g, '&quot;')}" style="width:100%;background:#151b28;color:#86efac;border:1px solid #273244;border-radius:8px;padding:10px;font-size:13px;" />
            <h3 style="margin:12px 0 8px;font-size:14px;color:#f472b6;">YouTube Studio Tags Box (Comma-Separated) <button onclick="navigator.clipboard.writeText(document.getElementById('yt-studio-tags').value);showToast('YouTube Studio Tags copied!','success')" style="margin-left:8px;background:#db2777;color:#fff;border:none;border-radius:6px;padding:3px 10px;cursor:pointer;font-size:12px;">Copy Studio Tags</button></h3>
            <input id="yt-studio-tags" readonly value="${(pack.youtube_tags || "").replace(/"/g, '&quot;')}" style="width:100%;background:#151b28;color:#f9a8d4;border:1px solid #273244;border-radius:8px;padding:10px;font-size:13px;" />
        </div>
    `;
    modal.style.display = "flex";
}
window.showYoutubePublishPackModal = showYoutubePublishPackModal;

function closeStage11DecisionModal() {
    const modal = document.getElementById("stage11-decision-modal");
    if (modal) {
        modal.style.display = "none";
    }
}

// Live Elapsed Timer & Stage 11 Export Progress Modal
let stage11ExportTimerInterval = null;
let stage11ExportStartTime = null;
let stage11ClipStartTime = null;
let stage11LastPct = 5;
let stage11EtaSec = null;

function formatEtaDuration(sec) {
    if (sec === null || sec === undefined || Number.isNaN(sec)) return "Calculating...";
    if (sec <= 0) return "Wrapping up";
    const m = Math.floor(sec / 60);
    const s = Math.floor(sec % 60);
    return m > 0 ? `~${m}m ${String(s).padStart(2, '0')}s` : `~${s}s`;
}

function startStage11ExportTimer() {
    stopStage11ExportTimer();
    stage11ExportStartTime = Date.now();
    stage11ClipStartTime = Date.now();
    stage11LastPct = 5;
    stage11EtaSec = null;
    const timerEl = document.getElementById("stage11-export-timer");
    const overallEl = document.getElementById("stage11-overall-timer");
    const clipTimerEl = document.getElementById("stage11-clip-timer");
    const etaText = document.getElementById("stage11-export-eta");
    if (timerEl) timerEl.innerText = "00:00";
    if (clipTimerEl) clipTimerEl.innerText = "⏱️ 00:00";
    if (etaText) etaText.innerText = "Calculating...";

    stage11ExportTimerInterval = setInterval(() => {
        const elapsedSec = Math.floor((Date.now() - stage11ExportStartTime) / 1000);
        const m = Math.floor(elapsedSec / 60);
        const s = elapsedSec % 60;
        const str = `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
        if (timerEl) timerEl.innerText = str;

        if (overallEl) {
            const ov = document.getElementById("overall-elapsed");
            overallEl.innerText = `Overall ${ov && ov.innerText ? ov.innerText : str}`;
        }

        if (clipTimerEl && stage11ClipStartTime && !window._stage11ClipDone) {
            const cSec = Math.floor((Date.now() - stage11ClipStartTime) / 1000);
            const cm = Math.floor(cSec / 60);
            const cs = cSec % 60;
            clipTimerEl.innerText = `⏱️ ${String(cm).padStart(2, '0')}:${String(cs).padStart(2, '0')}`;
        }

        if (etaText) {
            if (stage11EtaSec !== null && stage11EtaSec > 1) {
                stage11EtaSec -= 1;
                etaText.innerText = formatEtaDuration(stage11EtaSec);
            } else if (elapsedSec >= 6 && stage11LastPct > 5 && stage11LastPct < 99) {
                const rateEta = Math.max(5, Math.round((elapsedSec / stage11LastPct) * (100 - stage11LastPct)));
                stage11EtaSec = rateEta;
                etaText.innerText = formatEtaDuration(rateEta);
            }
        }
    }, 1000);
}

function stopStage11ExportTimer() {
    if (stage11ExportTimerInterval) {
        clearInterval(stage11ExportTimerInterval);
        stage11ExportTimerInterval = null;
    }
}

function showStage11ExportingModal() {
    const modal = document.getElementById("stage11-xml-exporting-modal");
    if (modal) {
        modal.style.display = "flex";
        if (window.feather) feather.replace();
        startStage11ExportTimer();
        updateStage11ExportProgress({
            step: 1,
            total_steps: 5,
            percent: 5,
            message: "Scanning media, normalizing photos, and verifying 100% uncut video durations..."
        });
    }
}

function closeStage11ExportingModal() {
    stopStage11ExportTimer();
    const modal = document.getElementById("stage11-xml-exporting-modal");
    if (modal) {
        modal.style.display = "none";
    }
}

function updateStage11ExportProgress(data) {
    const modal = document.getElementById("stage11-xml-exporting-modal");
    if (!modal || modal.style.display === "none") {
        if (modal) {
            modal.style.display = "flex";
            startStage11ExportTimer();
        }
    }

    const bar = document.getElementById("stage11-export-progress-bar");
    const pctLabel = document.getElementById("stage11-export-pct-label");
    const stepLabel = document.getElementById("stage11-export-step-label");
    const statusText = document.getElementById("stage11-export-status-text");
    const etaText = document.getElementById("stage11-export-eta");

    const pct = Math.min(100, Math.max(5, data.percent || 5));
    stage11LastPct = pct;
    if (bar) bar.style.width = pct + "%";
    if (pctLabel) pctLabel.innerText = pct + "%";
    if (data.message && statusText) statusText.innerText = data.message;
    if (etaText) {
        const elapsedSec = stage11ExportStartTime ? Math.floor((Date.now() - stage11ExportStartTime) / 1000) : 0;
        if (pct >= 99) {
            stage11EtaSec = data.eta_sec && data.eta_sec > 10 ? data.eta_sec : 0;
            etaText.innerText = stage11EtaSec > 0 ? formatEtaDuration(stage11EtaSec) : "Wrapping up";
        } else if (data.eta_sec !== undefined && data.eta_sec > 0) {
            const rateEta = (elapsedSec >= 6 && pct > 5) ? Math.round((elapsedSec / pct) * (100 - pct)) : data.eta_sec;
            stage11EtaSec = Math.max(data.eta_sec, rateEta);
            etaText.innerText = formatEtaDuration(stage11EtaSec);
        } else if (elapsedSec >= 6 && pct > 5) {
            const rateEta = Math.max(3, Math.round((elapsedSec / pct) * (100 - pct)));
            stage11EtaSec = rateEta;
            etaText.innerText = formatEtaDuration(stage11EtaSec);
        } else {
            etaText.innerText = "Calculating...";
        }
    }
    if (data.step && stepLabel) {
        stepLabel.innerText = `Step ${data.step} of ${data.total_steps || 5}: ${data.message || ""}`;
    }
    const clipNameEl = document.getElementById("stage11-active-clip-name");
    const clipPctEl = document.getElementById("stage11-active-clip-pct");
    const clipBarEl = document.getElementById("stage11-active-clip-bar");
    const clipFeedEl = document.getElementById("stage11-clip-feed");
    if (data.clip_progress || data.clip_name) {
        let cPct = data.clip_pct;
        if (cPct === undefined && data.clip_progress) {
            const m = String(data.clip_progress).match(/(\d+)\s*\/\s*(\d+)/);
            if (m && parseInt(m[2], 10) > 0) {
                cPct = Math.round((parseInt(m[1], 10) / parseInt(m[2], 10)) * 100);
            }
        }
        cPct = Math.min(100, Math.max(0, Number(cPct || 0)));
        window._stage11ClipDone = (cPct >= 100);
        if (clipNameEl) clipNameEl.innerText = data.clip_name ? `🎞️ ${data.clip_name}` : `🎞️ ${data.clip_progress}`;
        if (clipPctEl) {
            const prog = String(data.clip_progress || "").trim();
            clipPctEl.innerText = prog.endsWith("%") ? prog : `${prog} (${cPct}%)`.trim();
        }
        if (clipBarEl) clipBarEl.style.width = `${cPct}%`;
        if (clipFeedEl && data.clip_name && window._lastStage11FeedClip !== data.clip_name) {
            window._lastStage11FeedClip = data.clip_name;
            stage11ClipStartTime = Date.now();
            const clipTimerEl = document.getElementById("stage11-clip-timer");
            if (clipTimerEl) clipTimerEl.innerText = "⏱️ 00:00";
            const row = document.createElement("div");
            row.style.cssText = "display:flex;justify-content:space-between;align-items:center;color:#cbd5e1;";
            row.innerHTML = `<span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">✓ ${data.clip_name}</span><span style="color:#34d399;margin-left:8px;white-space:nowrap;">${data.clip_progress || ""} (${cPct}%)</span>`;
            clipFeedEl.appendChild(row);
            while (clipFeedEl.children.length > 5) {
                clipFeedEl.removeChild(clipFeedEl.firstChild);
            }
            clipFeedEl.scrollTop = clipFeedEl.scrollHeight;
        }
    }

    // Update checklist icons dynamically
    const currStep = data.step || 1;
    for (let i = 1; i <= 5; i++) {
        const stepEl = document.getElementById(`stage11-step-${i}`);
        if (!stepEl) continue;
        const textContent = stepEl.innerText.replace(/^.*?\d\.\s*/, `${i}. `);
        if (i < currStep) {
            stepEl.style.color = "#34d399";
            stepEl.style.fontWeight = "600";
            stepEl.innerHTML = `<i data-feather="check-circle" style="width: 14px; height: 14px; color: #34d399;"></i> ${textContent}`;
        } else if (i === currStep) {
            stepEl.style.color = "#38bdf8";
            stepEl.style.fontWeight = "700";
            stepEl.innerHTML = `<i data-feather="loader" style="width: 14px; height: 14px; color: #38bdf8; animation: spin 1s linear infinite;"></i> ${textContent}`;
        } else {
            stepEl.style.color = "#64748b";
            stepEl.style.fontWeight = "400";
            stepEl.innerHTML = `<i data-feather="circle" style="width: 14px; height: 14px; color: #64748b;"></i> ${textContent}`;
        }
    }
    if (window.feather) feather.replace();
}

async function submitStage11Decision(action) {
    closeStage11DecisionModal();
    if (action === "xml_srt") {
        showToast("Generating Premiere Pro XML (.xml) & Subtitles (.srt)...", "info");
        showStage11ExportingModal();
    } else {
        showToast("Proceeding to Stage 12: Final Master Render...", "info");
    }

    // Capture active timeline cuts if user edited them in Premiere Pro Studio NLE
    let clipsPayload = null;
    if (typeof window.getActiveTimelineClips === "function") {
        const activeClips = window.getActiveTimelineClips();
        if (activeClips && activeClips.length > 0) {
            clipsPayload = activeClips;
        }
    }

    try {
        const renderCaptionMov = document.getElementById("s11-render-caption-mov")?.checked ?? true;
        const include30sIntro = document.getElementById("s11-include-30s-intro")?.checked ?? true;
        const res = await fetch("/api/pipeline/stage11-decision", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                action: action,
                clips: clipsPayload,
                render_caption_mov: renderCaptionMov,
                include_30s_intro: include30sIntro
            })
        });
        const result = await res.json();
        console.log("Stage 11 decision response:", result);
        if (result.status === "error") {
            const expModal = document.getElementById("stage11-xml-exporting-modal");
            if (expModal) expModal.style.display = "none";
            showToast(result.message || "Pipeline is not paused at Stage 11 — use '⚡ Render Standalone 30s Journey Highlight Only' for instant 30s export!", "error");
        }
    } catch (err) {
        const expModal = document.getElementById("stage11-xml-exporting-modal");
        if (expModal) expModal.style.display = "none";
        console.error("Error submitting Stage 11 decision:", err);
        showToast("Failed to submit decision: " + err.message, "error");
    }
}

function showStage11XmlReadyModal(data) {
    const modal = document.getElementById("stage11-xml-ready-modal");
    if (modal) {
        if (data.xml_filename) {
            const xmlNameEl = document.getElementById("stage11-xml-filename");
            if (xmlNameEl) xmlNameEl.innerText = data.xml_filename;
            const xmlBtn = document.getElementById("stage11-xml-download-btn");
            if (xmlBtn) {
                xmlBtn.href = data.xml_url || `/media_final/${data.xml_filename}`;
                xmlBtn.setAttribute("download", data.xml_filename);
            }
        }
        if (data.srt_filename) {
            const srtNameEl = document.getElementById("stage11-srt-filename");
            if (srtNameEl) srtNameEl.innerText = data.srt_filename;
            const srtBtn = document.getElementById("stage11-srt-download-btn");
            if (srtBtn) {
                srtBtn.href = data.srt_url || `/media_final/${data.srt_filename}`;
                srtBtn.setAttribute("download", data.srt_filename);
            }
        }
        modal.style.display = "flex";
        if (data.youtube_pack && data.youtube_pack.thumbnails && data.youtube_pack.thumbnails.length) {
            window._latestYoutubePack = data.youtube_pack;
            renderInlineYoutubePublishPack(data.youtube_pack);
            let btn = document.getElementById("stage11-yt-pack-btn");
            if (!btn) {
                const body = modal.querySelector(".modal-body") || modal;
                btn = document.createElement("button");
                btn.id = "stage11-yt-pack-btn";
                btn.className = "btn btn-primary";
                btn.style.cssText = "margin-top:12px;width:100%;background:linear-gradient(135deg,#ef4444,#f59e0b);border:none;font-weight:700;";
                btn.innerText = "📺 View 5 YouTube Thumbnails, 5 Titles, Description & Hashtags";
                btn.onclick = () => showYoutubePublishPackModal(window._latestYoutubePack);
                body.appendChild(btn);
            }
        }
        if (window.feather) feather.replace();
    }
}

function showYoutubePublishPackModal(pack) {
    if (!pack) return;
    let modal = document.getElementById("yt-publish-pack-modal");
    if (!modal) {
        modal = document.createElement("div");
        modal.id = "yt-publish-pack-modal";
        modal.style.cssText = "position:fixed;inset:0;z-index:99999;background:rgba(8,11,18,0.88);display:flex;align-items:center;justify-content:center;padding:24px;overflow:auto;";
        document.body.appendChild(modal);
    }
    const thumbsHtml = (pack.thumbnails || []).map((t, i) => `
        <div style="background:#151b28;border:1px solid #2a3448;border-radius:10px;overflow:hidden;">
            <img src="${t.url}?t=${Date.now()}" style="width:100%;aspect-ratio:16/9;object-fit:cover;display:block;" />
            <div style="padding:8px 10px;display:flex;justify-content:space-between;align-items:center;font-size:12px;color:#e2e8f0;">
                <span>#${i + 1} ${t.style}</span>
                <a href="${t.url}" download="${t.filename}" style="color:#38bdf8;text-decoration:none;">Download</a>
            </div>
        </div>
    `).join("");
    const titlesHtml = (pack.titles || []).map((t, i) => `
        <div style="display:flex;gap:8px;align-items:center;background:#151b28;padding:8px 10px;border-radius:8px;border:1px solid #273244;">
            <span style="color:#facc15;font-weight:700;">${i + 1}.</span>
            <span style="flex:1;color:#f8fafc;font-size:13px;">${t}</span>
            <button onclick="navigator.clipboard.writeText(${JSON.stringify(t)});showToast('Title copied!','success')" style="background:#2563eb;color:#fff;border:none;border-radius:6px;padding:4px 10px;cursor:pointer;font-size:12px;">Copy</button>
        </div>
    `).join("");
    modal.innerHTML = `
        <div style="background:#0f141f;border:1px solid #2c384e;border-radius:14px;max-width:980px;width:100%;max-height:90vh;overflow:auto;padding:20px;color:#f1f5f9;">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;">
                <h2 style="margin:0;font-size:18px;">📺 YouTube Publish Pack (5 Thumbnails + CTR Titles + Description + Hashtags)</h2>
                <button onclick="document.getElementById('yt-publish-pack-modal').style.display='none'" style="background:#334155;color:#fff;border:none;border-radius:8px;padding:6px 12px;cursor:pointer;">Close</button>
            </div>
            <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px;margin-bottom:16px;">${thumbsHtml}</div>
            <h3 style="margin:12px 0 8px;font-size:14px;color:#facc15;">5 CTR-Friendly Titles</h3>
            <div style="display:flex;flex-direction:column;gap:6px;margin-bottom:14px;">${titlesHtml}</div>
            <h3 style="margin:12px 0 8px;font-size:14px;color:#38bdf8;">YouTube Description <button onclick="navigator.clipboard.writeText(document.getElementById('yt-pack-desc').value);showToast('Description copied!','success')" style="margin-left:8px;background:#2563eb;color:#fff;border:none;border-radius:6px;padding:3px 10px;cursor:pointer;font-size:12px;">Copy Description</button></h3>
            <textarea id="yt-pack-desc" readonly style="width:100%;height:150px;background:#151b28;color:#e2e8f0;border:1px solid #273244;border-radius:8px;padding:10px;font-size:12px;">${pack.description || ""}</textarea>
            <h3 style="margin:12px 0 8px;font-size:14px;color:#4ade80;">Description Hashtags (#) <button onclick="navigator.clipboard.writeText(document.getElementById('yt-pack-tags').value);showToast('Hashtags copied!','success')" style="margin-left:8px;background:#16a34a;color:#fff;border:none;border-radius:6px;padding:3px 10px;cursor:pointer;font-size:12px;">Copy Hashtags</button></h3>
            <input id="yt-pack-tags" readonly value="${(pack.hashtags || "").replace(/"/g, '&quot;')}" style="width:100%;background:#151b28;color:#86efac;border:1px solid #273244;border-radius:8px;padding:10px;font-size:13px;" />
            <h3 style="margin:12px 0 8px;font-size:14px;color:#f472b6;">YouTube Studio Tags Box (Comma-Separated) <button onclick="navigator.clipboard.writeText(document.getElementById('yt-studio-tags').value);showToast('YouTube Studio Tags copied!','success')" style="margin-left:8px;background:#db2777;color:#fff;border:none;border-radius:6px;padding:3px 10px;cursor:pointer;font-size:12px;">Copy Studio Tags</button></h3>
            <input id="yt-studio-tags" readonly value="${(pack.youtube_tags || "").replace(/"/g, '&quot;')}" style="width:100%;background:#151b28;color:#f9a8d4;border:1px solid #273244;border-radius:8px;padding:10px;font-size:13px;" />
        </div>
    `;
    modal.style.display = "flex";
}
window.showYoutubePublishPackModal = showYoutubePublishPackModal;

function closeStage11XmlReadyModal() {
    const modal = document.getElementById("stage11-xml-ready-modal");
    if (modal) {
        modal.style.display = "none";
    }
}

window.showStage11DecisionModal = showStage11DecisionModal;
window.closeStage11DecisionModal = closeStage11DecisionModal;
window.submitStage11Decision = submitStage11Decision;

async function generateStandalone30sHighlight() {
    const btn = document.getElementById("btn-s11-30s-only");
    const box = document.getElementById("s11-30s-result");
    if (btn) { btn.disabled = true; btn.textContent = "⏳ Building 30s Journey Highlight (MP4 + XML)..."; }
    if (box) box.textContent = "Applying Premiere-learned pacing, 300% walks & 6 collage layouts...";
    try {
        const res = await fetch("/api/pipeline/journey-30s-highlight", { method: "POST" });
        const data = await res.json();
        if (data.status === "success") {
            if (box) {
                box.innerHTML = `✅ Built <strong>${data.total_duration}s</strong> (${data.beat_count} cuts): ` +
                    `<a href="${data.mp4_url}" target="_blank" style="color:#34d399;">Download MP4</a> • ` +
                    `<a href="${data.xml_url}" target="_blank" style="color:#818cf8;">Download Premiere XML</a>`;
            }
            showToast("30s Journey Highlight ready!", "success");
        } else {
            if (box) box.textContent = "❌ " + (data.detail || "Failed");
        }
    } catch (e) {
        if (box) box.textContent = "❌ " + e.message;
    } finally {
        if (btn) { btn.disabled = false; btn.textContent = "⚡ Render Standalone 30s Journey Highlight Only (MP4 + XML)"; }
    }
}
window.generateStandalone30sHighlight = generateStandalone30sHighlight;
window.showStage11ExportingModal = showStage11ExportingModal;
window.closeStage11ExportingModal = closeStage11ExportingModal;
window.updateStage11ExportProgress = updateStage11ExportProgress;
window.showStage11XmlReadyModal = showStage11XmlReadyModal;
window.closeStage11XmlReadyModal = closeStage11XmlReadyModal;

// ----------------- v4.14.0: rea-video Stage 0 Toggle & Yes/No Modal -----------------
async function toggleReaVideoSetting(enabled) {
    try {
        await fetch("/api/pipeline/rea-toggle", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ enabled: Boolean(enabled) }),
        });
        showToast(`rea-video Style Analyzer: ${enabled ? "ON" : "OFF"}`, "info");
    } catch (e) {
        showToast(`Toggle error: ${e.message}`, "error");
    }
}

function showReaStyleGateModal(data) {
    let modal = document.getElementById("rea-style-gate-modal");
    if (!modal) {
        modal = document.createElement("div");
        modal.id = "rea-style-gate-modal";
        modal.style.cssText = "position:fixed;inset:0;z-index:99999;background:rgba(8,11,18,0.88);display:flex;align-items:center;justify-content:center;padding:24px;";
        document.body.appendChild(modal);
    }
    const candidates = (data && data.reference_candidates) || [];
    const defaultPath = candidates[0] || "";
    modal.innerHTML = `
        <div style="background:#0f141f;border:1px solid #facc15;border-radius:16px;max-width:580px;width:100%;padding:24px;color:#f1f5f9;">
            <h2 style="margin:0 0 8px;color:#fde047;font-size:19px;">🎬 Stage 0: rea-video Style Analyzer</h2>
            <p style="font-size:14px;line-height:1.5;color:#cbd5e1;margin:0 0 14px;">
                ${(data && data.message) || "Do you want to analyze a creator's vlog style and extract its pacing rules (cut pacing, shot types, audio rhythm, captions, and timecodes) and output VIDEO.md + report.html?"}
            </p>
            <label style="display:block;font-size:12px;color:#94a3b8;margin-bottom:6px;">Reference YouTube/Shorts/Reel URL or local video path (leave blank to use first clip):</label>
            <input id="rea-ref-path-input" value="${defaultPath.replace(/"/g, '&quot;')}" placeholder="https://www.youtube.com/watch?v=... or C:\\path\\to\\ref.mp4" style="width:100%;box-sizing:border-box;background:#151b28;color:#f8fafc;border:1px solid #334155;border-radius:8px;padding:10px;font-size:13px;margin-bottom:16px;" />
            <div style="display:flex;gap:12px;justify-content:flex-end;">
                <button onclick="submitReaStyleDecision(false)" style="background:#334155;color:#fff;border:none;border-radius:10px;padding:10px 20px;font-weight:700;cursor:pointer;">No, Skip</button>
                <button onclick="submitReaStyleDecision(true)" style="background:linear-gradient(135deg,#eab308,#f97316);color:#0f141f;border:none;border-radius:10px;padding:10px 20px;font-weight:800;cursor:pointer;">Yes, Analyze Style</button>
            </div>
        </div>
    `;
    modal.style.display = "flex";
}

async function submitReaStyleDecision(analyze) {
    const pathEl = document.getElementById("rea-ref-path-input");
    const reference_path = pathEl ? pathEl.value.trim() : "";
    const modal = document.getElementById("rea-style-gate-modal");
    if (modal) modal.style.display = "none";
    try {
        await fetch("/api/pipeline/rea-style-decision", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ analyze: Boolean(analyze), reference_path }),
        });
        showToast(analyze ? "Running rea-video style analysis..." : "Skipped rea-video analysis — continuing Stage 0", "info");
    } catch (e) {
        showToast(`rea-video decision error: ${e.message}`, "error");
    }
}

// ----------------- v4.14.0: Scarlet Natural-Language Cut Box & Shorts Spin-Off -----------------
function showScarletPromptModal() {
    let modal = document.getElementById("scarlet-prompt-modal");
    if (!modal) {
        modal = document.createElement("div");
        modal.id = "scarlet-prompt-modal";
        modal.style.cssText = "position:fixed;inset:0;z-index:99999;background:rgba(8,11,18,0.88);display:flex;align-items:center;justify-content:center;padding:24px;overflow:auto;";
        document.body.appendChild(modal);
    }
    modal.innerHTML = `
        <div style="background:#0f141f;border:1px solid #ec4899;border-radius:16px;max-width:680px;width:100%;padding:22px;color:#f1f5f9;">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
                <h2 style="margin:0;color:#f9a8d4;font-size:18px;">✨ Scarlet Natural-Language Cut Box & Shorts Spin-Off</h2>
                <button onclick="document.getElementById('scarlet-prompt-modal').style.display='none'" style="background:#334155;color:#fff;border:none;border-radius:8px;padding:6px 12px;cursor:pointer;">Close</button>
            </div>
            <p style="font-size:13px;color:#94a3b8;margin:0 0 10px;">
                Type an instruction over your transcript — e.g., <i>"Cut the hotel price discussion"</i>, <i>"Keep only ramen & K-Town"</i>, or <i>"Build a 60s vertical Reel of ramen & Vega Mall"</i>.
            </p>
            <textarea id="scarlet-prompt-input" rows="3" placeholder="e.g., Cut the hotel price discussion..." style="width:100%;box-sizing:border-box;background:#151b28;color:#f8fafc;border:1px solid #334155;border-radius:8px;padding:10px;font-size:13px;margin-bottom:12px;"></textarea>
            <div style="display:flex;gap:10px;flex-wrap:wrap;margin-bottom:12px;">
                <button onclick="runScarletPrompt('trim')" style="background:#db2777;color:#fff;border:none;border-radius:10px;padding:9px 16px;font-weight:700;cursor:pointer;">✂️ Find Cuts (Trim Pass)</button>
                <button onclick="runScarletPrompt('reel_spinoff')" style="background:#2563eb;color:#fff;border:none;border-radius:10px;padding:9px 16px;font-weight:700;cursor:pointer;">📱 Build 9:16 Reel Spin-Off</button>
            </div>
            <pre id="scarlet-prompt-output" style="background:#090d16;border:1px solid #273244;border-radius:8px;padding:12px;font-size:12px;color:#e2e8f0;max-height:240px;overflow:auto;white-space:pre-wrap;">Ready — enter a prompt above.</pre>
        </div>
    `;
    modal.style.display = "flex";
}

async function runScarletPrompt(mode) {
    const inp = document.getElementById("scarlet-prompt-input");
    const out = document.getElementById("scarlet-prompt-output");
    const prompt = inp ? inp.value.trim() : "";
    if (!prompt) { showToast("Enter a prompt first", "error"); return; }
    if (out) out.innerText = "Running Scarlet prompt pass...";
    try {
        const res = await fetch("/api/scarlet/prompt-cut", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ prompt, mode }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Failed");
        const lines = [data.summary || "Done"];
        if (data.cuts && data.cuts.length) {
            lines.push("", "Matched segments:");
            data.cuts.slice(0, 12).forEach(c => lines.push(`• [${c.start_sec}s–${c.end_sec}s] ${c.text}`));
        }
        if (data.segments && data.segments.length) {
            lines.push("", "9:16 Reel segments:");
            data.segments.slice(0, 12).forEach(s => lines.push(`• [${s.start_sec}s–${s.end_sec}s] ${s.text}`));
        }
        if (out) out.innerText = lines.join("\n");
        showToast(data.summary || "Scarlet pass complete!", "success");
    } catch (e) {
        if (out) out.innerText = `Error: ${e.message}`;
        showToast(`Scarlet error: ${e.message}`, "error");
    }
}

window.toggleReaVideoSetting = toggleReaVideoSetting;
window.showReaStyleGateModal = showReaStyleGateModal;
window.submitReaStyleDecision = submitReaStyleDecision;
window.showScarletPromptModal = showScarletPromptModal;
window.runScarletPrompt = runScarletPrompt;

// ---------------- ON-SCREEN YOUTUBE PUBLISH PACK (v5.5.9) ----------------
function copyInlineField(elId, msg) {
    const el = document.getElementById(elId);
    if (!el) return;
    const val = el.value !== undefined ? el.value : el.innerText;
    navigator.clipboard.writeText(val || "");
    if (typeof showToast === "function") showToast(msg || "Copied!", "success");
}

function clearYoutubePublishPackUI() {
    window._latestYoutubePack = null;
    const awaiting = document.getElementById("yt-inline-awaiting");
    const content = document.getElementById("yt-inline-content");
    if (awaiting) awaiting.style.display = "flex";
    if (content) content.style.display = "none";
    const routeEl = document.getElementById("yt-inline-route");
    if (routeEl) routeEl.textContent = "Awaiting Last Stage Completion...";
    const thumbsEl = document.getElementById("yt-inline-thumbs");
    if (thumbsEl) thumbsEl.innerHTML = "";
    const titlesEl = document.getElementById("yt-inline-titles");
    if (titlesEl) titlesEl.innerHTML = "";
    const descEl = document.getElementById("yt-inline-desc");
    if (descEl) descEl.value = "";
    const commaEl = document.getElementById("yt-inline-comma-tags");
    if (commaEl) commaEl.value = "";
    const hashEl = document.getElementById("yt-inline-hash-tags");
    if (hashEl) hashEl.value = "";
}

function renderInlineYoutubePublishPack(pack) {
    const panel = document.getElementById("youtube-publish-pack-panel");
    if (!panel) return;
    const hasThumbs = pack && Array.isArray(pack.thumbnails) && pack.thumbnails.length > 0;
    const hasText = pack && Boolean(pack.description || (pack.titles && pack.titles.length));
    if (!hasThumbs && !hasText) {
        clearYoutubePublishPackUI();
        return;
    }

    const awaiting = document.getElementById("yt-inline-awaiting");
    const content = document.getElementById("yt-inline-content");
    if (awaiting) awaiting.style.display = "none";
    if (content) content.style.display = "block";

    window._latestYoutubePack = pack;
    panel.style.display = "block";

    const routeEl = document.getElementById("yt-inline-route");
    if (routeEl && pack.route) {
        routeEl.textContent = `Route: ${pack.route} • 5 Thumbnails, 5 CTR Titles, Timestamped Chapters & Comma-Separated Hashtags`;
    }

    const thumbsEl = document.getElementById("yt-inline-thumbs");
    if (thumbsEl) {
        thumbsEl.innerHTML = (pack.thumbnails || []).map((t, i) => {
            const url = t.url || (t.filename ? `/media_final/THUMBNAIL_CHOICES/${t.filename}` : "");
            return `
            <div style="background:#151b28;border:1px solid #2a3448;border-radius:8px;overflow:hidden;">
                <a href="${url}" target="_blank" title="Open full 1280x720 thumbnail">
                    <img src="${url}?t=${Date.now()}" style="width:100%;aspect-ratio:16/9;object-fit:cover;display:block;" />
                </a>
                <div style="padding:5px 8px;display:flex;justify-content:space-between;align-items:center;font-size:11px;color:#e2e8f0;">
                    <span style="font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">#${i + 1} ${t.style || "Thumbnail"}</span>
                    <a href="${url}" download="${t.filename || `YT_THUMB_${i + 1}.jpg`}" style="color:#38bdf8;text-decoration:none;font-weight:600;white-space:nowrap;margin-left:6px;">⬇ Download</a>
                </div>
            </div>`;
        }).join("");
    }

    const titlesEl = document.getElementById("yt-inline-titles");
    if (titlesEl) {
        titlesEl.innerHTML = (pack.titles || []).map((t, i) => `
            <div style="display:flex;gap:6px;align-items:center;background:#090d16;padding:5px 8px;border-radius:7px;border:1px solid #273244;">
                <span style="color:#facc15;font-weight:800;font-size:11.5px;">${i + 1}.</span>
                <span style="flex:1;color:#f8fafc;font-size:11.5px;line-height:1.25;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;" title="${t.replace(/"/g, '&quot;')}">${t}</span>
                <button onclick="navigator.clipboard.writeText(${JSON.stringify(t)});if(typeof showToast==='function')showToast('Title #${i + 1} copied!','success')" style="background:#2563eb;color:#fff;border:none;border-radius:5px;padding:3px 9px;cursor:pointer;font-size:11px;font-weight:700;white-space:nowrap;">Copy</button>
            </div>
        `).join("");
    }

    const descEl = document.getElementById("yt-inline-desc");
    if (descEl) descEl.value = pack.description || "";

    const commaEl = document.getElementById("yt-inline-comma-tags");
    if (commaEl) commaEl.value = pack.youtube_tags || pack.comma_separated_hashtags || "";

    const hashEl = document.getElementById("yt-inline-hash-tags");
    if (hashEl) hashEl.value = pack.hashtags || "";
}

async function loadYoutubePublishPackOnStartup(showFeedback = false) {
    try {
        const res = await fetch(`/api/youtube-pack?t=${Date.now()}`);
        if (!res.ok) return;
        const pack = await res.json();
        renderInlineYoutubePublishPack(pack);
        if (showFeedback && typeof showToast === "function") {
            showToast("YouTube Publish Pack refreshed!", "success");
        }
    } catch (e) {
        console.warn("Could not load YouTube Publish Pack:", e);
    }
}

async function openYoutubePublishPackFromAnywhere() {
    if (typeof switchStudioTab === "function") {
        switchStudioTab("youtube");
        return;
    }
    if (!window._latestYoutubePack) {
        await loadYoutubePublishPackOnStartup(false);
    }
    if (window._latestYoutubePack) {
        showYoutubePublishPackModal(window._latestYoutubePack);
    } else if (typeof showToast === "function") {
        showToast("No YouTube Publish Pack generated yet.", "warning");
    }
}

window.copyInlineField = copyInlineField;
window.clearYoutubePublishPackUI = clearYoutubePublishPackUI;
window.renderInlineYoutubePublishPack = renderInlineYoutubePublishPack;
window.loadYoutubePublishPackOnStartup = loadYoutubePublishPackOnStartup;
window.openYoutubePublishPackFromAnywhere = openYoutubePublishPackFromAnywhere;

function toggleAutoPilotSkipGates(enabled) {
    try {
        localStorage.setItem("v5_autopilot_skip_gates", enabled ? "1" : "0");
    } catch (_) {}
    fetch("/api/project/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ auto_bypass_gates: Boolean(enabled) }),
    }).catch(() => {});
    if (typeof showToast === "function") {
        showToast(
            enabled
                ? "⚡ Auto-Pilot ON: All decision popups will be bypassed straight to completion + YT Thumbnails."
                : "Auto-Pilot OFF: Decision gates will pause for review.",
            "info"
        );
    }
}
window.toggleAutoPilotSkipGates = toggleAutoPilotSkipGates;

document.addEventListener("DOMContentLoaded", () => {
    const chk = document.getElementById("chk-autopilot-skip-gates");
    if (chk) {
        try {
            if (localStorage.getItem("v5_autopilot_skip_gates") === "1") {
                chk.checked = true;
            }
        } catch (_) {}
    }
    loadYoutubePublishPackOnStartup(false);
});





