// HyperFrames Free Caption Styles Studio (17 Styles)
const HYPERFRAMES_CAPTION_STYLES = [
  {
    id: "caption-highlight",
    num: "01",
    title: "Highlight",
    font: "Outfit (900)",
    fontCss: "'Outfit', sans-serif",
    weight: 900,
    desc: "TikTok-style red background sweep behind active word",
    sampleHtml: `<span>BARISTA PE</span> <span class="hf-hl-active">HUM LOG</span> <span>LEH!</span>`
  },
  {
    id: "caption-pill-karaoke",
    num: "02",
    title: "Pill Karaoke",
    font: "Poppins (700)",
    fontCss: "'Poppins', sans-serif",
    weight: 700,
    desc: "Pill container with per-word karaoke color highlight",
    sampleHtml: `<span class="hf-pill-box"><span>Leh</span> <span class="hf-pill-on">Ladakh</span> <span>Roadtrip</span></span>`
  },
  {
    id: "caption-editorial-emphasis",
    num: "03",
    title: "Editorial Emphasis",
    font: "Playfair Display + Inter",
    fontCss: "'Playfair Display', serif",
    weight: 800,
    desc: "Dual-font system with dramatic size contrast",
    sampleHtml: `<span style="font-family:'Inter',sans-serif;font-weight:400;font-size:15px;opacity:0.85;">I've learned</span> <em style="font-size:25px;color:#fde68a;">that people</em>`
  },
  {
    id: "caption-parallax-layers",
    num: "04",
    title: "Parallax Layers",
    font: "Instrument Serif (Italic)",
    fontCss: "'Instrument Serif', serif",
    weight: 400,
    desc: "Behind-subject 3D text layering with vertical stretch",
    sampleHtml: `<span class="hf-parallax-word">forget</span>`
  },
  {
    id: "caption-kinetic-slam",
    num: "05",
    title: "Kinetic Slam",
    font: "Montserrat (900)",
    fontCss: "'Montserrat', sans-serif",
    weight: 900,
    desc: "Full-screen single-word alternating slam",
    sampleHtml: `<span class="hf-slam-word">LADAKH!</span>`
  },
  {
    id: "caption-clip-wipe",
    num: "06",
    title: "Clip Wipe",
    font: "Poppins (800)",
    fontCss: "'Poppins', sans-serif",
    weight: 800,
    desc: "Left-to-right clip-path wipe reveal per word",
    sampleHtml: `<span class="hf-wipe-word">VEG THUKPA READY</span>`
  },
  {
    id: "caption-weight-shift",
    num: "07",
    title: "Weight Shift",
    font: "Montserrat (300 → 700)",
    fontCss: "'Montserrat', sans-serif",
    weight: 700,
    desc: "Smooth font-weight transition between caption lines",
    sampleHtml: `<span style="font-weight:300;opacity:0.75;">With a</span> <span class="hf-weight-bold">single frame.</span>`
  },
  {
    id: "caption-gradient-fill",
    num: "08",
    title: "Gradient Fill",
    font: "Outfit (900)",
    fontCss: "'Outfit', sans-serif",
    weight: 900,
    desc: "Gradient-clipped text with elastic bounce entrance",
    sampleHtml: `<span class="hf-grad-word">MATAR MUSHROOM</span>`
  },
  {
    id: "caption-neon-glow",
    num: "09",
    title: "Neon Glow",
    font: "Outfit (900)",
    fontCss: "'Outfit', sans-serif",
    weight: 900,
    desc: "Cyan & magenta neon glow with keyword accents",
    sampleHtml: `<span class="hf-neon-cyan">JAMIA</span> <span class="hf-neon-pink">MASJID</span>`
  },
  {
    id: "caption-neon-accent",
    num: "10",
    title: "Neon Accent",
    font: "Poppins (800)",
    fontCss: "'Poppins', sans-serif",
    weight: 800,
    desc: "Multi-color neon glow accents with wiggle drift",
    sampleHtml: `<span class="hf-neon-yellow">FULL ON</span> <span style="color:#fff;">THROTTLE</span>`
  },
  {
    id: "caption-glitch-rgb",
    num: "11",
    title: "Glitch RGB",
    font: "JetBrains Mono (700)",
    fontCss: "'JetBrains Mono', monospace",
    weight: 700,
    desc: "RGB chromatic aberration with CRT scanlines",
    sampleHtml: `<span class="hf-glitch-word">SYSTEM_READY</span>`
  },
  {
    id: "caption-matrix-decode",
    num: "12",
    title: "Matrix Decode",
    font: "JetBrains Mono (700)",
    fontCss: "'JetBrains Mono', monospace",
    weight: 700,
    desc: "Character scramble decode animation before reveal",
    sampleHtml: `<span class="hf-matrix-word">&gt; HYPERFRAMES_OS</span>`
  },
  {
    id: "caption-emoji-pop",
    num: "13",
    title: "Emoji Pop",
    font: "Outfit (900)",
    fontCss: "'Outfit', sans-serif",
    weight: 900,
    desc: "Emoji pop with stroked text & squeeze entrance",
    sampleHtml: `<span class="hf-emoji-word">🏔️ LEH VIBES!</span>`
  },
  {
    id: "caption-particle-burst",
    num: "14",
    title: "Particle Burst",
    font: "Outfit (900)",
    fontCss: "'Outfit', sans-serif",
    weight: 900,
    desc: "Keyword words trigger colored particle bursts",
    sampleHtml: `<span class="hf-burst-word">✦ EPIC VIEW ✦</span>`
  },
  {
    id: "caption-texture",
    num: "15",
    title: "Texture (6 Variants)",
    font: "Anton (400)",
    fontCss: "'Anton', sans-serif",
    weight: 400,
    desc: "Flowing mask texture (lava, marble, metal, wood, concrete, rock)",
    sampleHtml: `<span class="hf-texture-word">BUTTER ROTI</span>`
  },
  {
    id: "caption-blend-difference",
    num: "16",
    title: "Blend Difference",
    font: "Montserrat (900)",
    fontCss: "'Montserrat', sans-serif",
    weight: 900,
    desc: "Auto-inverting text via mix-blend-mode: difference",
    sampleHtml: `<span class="hf-blend-stage"><span class="hf-blend-text">PER-PIXEL</span></span>`
  },
  {
    id: "caption-camera-follow",
    num: "17",
    title: "Camera Follow",
    font: "Outfit (900)",
    fontCss: "'Outfit', sans-serif",
    weight: 900,
    desc: "Self-similar growing words with camera pullback",
    sampleHtml: `<span class="hf-cam-word">WRITE <span style="color:#facc15;">HTML</span></span>`
  }
];

let activeCaptionStylesSet = new Set(["caption-editorial-emphasis", "caption-camera-follow"]);

function initCaptionStylesStudio() {
  const grid = document.getElementById("caption-styles-grid");
  if (!grid) return;
  renderCaptionStylesGrid();
}

function renderCaptionStylesGrid() {
  const grid = document.getElementById("caption-styles-grid");
  const countEl = document.getElementById("caption-styles-active-count");
  if (!grid) return;

  if (countEl) {
    countEl.textContent = `${activeCaptionStylesSet.size} / ${HYPERFRAMES_CAPTION_STYLES.length} Active`;
  }

  grid.innerHTML = HYPERFRAMES_CAPTION_STYLES.map(s => {
    const isOn = activeCaptionStylesSet.has(s.id);
    return `
      <div class="cap-style-card ${isOn ? "active" : ""}" id="cap-card-${s.id}" style="background:#0f172a; border:1px solid ${isOn ? "#38bdf8" : "#1e293b"}; border-radius:12px; padding:14px; display:flex; flex-direction:column; gap:10px; transition:all 0.2s;">
        <div style="display:flex; align-items:center; justify-content:space-between; gap:8px;">
          <div>
            <div style="font-size:11px; color:#38bdf8; font-weight:700; letter-spacing:0.04em;">#${s.num} · ${s.id}</div>
            <div style="font-size:15px; font-weight:700; color:#f8fafc;">${s.title}</div>
          </div>
          <label style="display:flex; align-items:center; gap:6px; cursor:pointer; font-size:12px; font-weight:700; color:${isOn ? "#34d399" : "#94a3b8"};">
            <input type="checkbox" ${isOn ? "checked" : ""} onchange="toggleHyperframeCaptionStyle('${s.id}', this.checked)" style="width:16px; height:16px; accent-color:#10b981; cursor:pointer;" />
            <span>${isOn ? "ON" : "OFF"}</span>
          </label>
        </div>

        <div style="font-size:11.5px; color:#94a3b8; line-height:1.35;">${s.desc}</div>

        <div style="font-size:11px; color:#cbd5e1; background:#1e293b; padding:4px 8px; border-radius:6px; display:inline-block; align-self:flex-start;">
          Font: <strong>${s.font}</strong>
        </div>

        <div class="cap-preview-stage ${isOn ? "is-on" : "is-off"}" id="cap-preview-${s.id}" style="min-height:66px; border-radius:8px; background:#050811; border:1px dashed ${isOn ? "rgba(56,189,248,0.45)" : "#1e293b"}; display:flex; align-items:center; justify-content:center; padding:10px; overflow:hidden; position:relative;">
          ${isOn
            ? `<div class="cap-live-sample" style="font-family:${s.fontCss}; font-weight:${s.weight}; font-size:21px; color:#ffffff; text-align:center;">${s.sampleHtml}</div>`
            : `<span style="font-size:11.5px; color:#64748b;">Off — toggle ON to preview live font &amp; style</span>`
          }
        </div>
      </div>
    `;
  }).join("");
}

function toggleHyperframeCaptionStyle(styleId, isChecked) {
  if (isChecked) {
    activeCaptionStylesSet.add(styleId);
    const meta = HYPERFRAMES_CAPTION_STYLES.find(x => x.id === styleId);
    if (typeof showToast === "function" && meta) {
      showToast(`Caption Style ON: ${meta.id} (${meta.font})`, "success");
    }
  } else {
    activeCaptionStylesSet.delete(styleId);
    if (typeof showToast === "function") {
      showToast(`Caption Style OFF: ${styleId}`, "info");
    }
  }
  renderCaptionStylesGrid();
  syncCaptionStylesToBackend();
}

function setAllHyperframeCaptionStyles(enableAll) {
  if (enableAll) {
    HYPERFRAMES_CAPTION_STYLES.forEach(s => activeCaptionStylesSet.add(s.id));
    if (typeof showToast === "function") showToast("All 17 HyperFrames Caption Styles enabled!", "success");
  } else {
    activeCaptionStylesSet.clear();
    if (typeof showToast === "function") showToast("All 17 Caption Styles turned OFF", "info");
  }
  renderCaptionStylesGrid();
  syncCaptionStylesToBackend();
}

function syncCaptionStylesToBackend() {
  const activeList = Array.from(activeCaptionStylesSet);
  fetch("/api/project/settings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      caption_styles_active: activeList,
      caption_style: activeList[0] || "none"
    })
  }).catch(e => console.warn("Could not sync caption styles:", e));
}
