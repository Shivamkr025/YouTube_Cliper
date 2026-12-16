// CraftFlow AI - Master Frontend Controller & API Bridge
const RENDER_BACKEND_URL = "https://youtube-cliper.onrender.com";

function formatFetchError(e) {
  const msg = String(e && e.message ? e.message : e);
  if (msg.includes("Failed to fetch") || msg.includes("NetworkError")) {
    return `Backend server (${API_BASE || "http://127.0.0.1:8000"}) chal nahi raha hai!\n\nTerminal mein run karein:\n.\\venv\\Scripts\\python.exe main.py server\n(ya start_server.bat double-click karein)`;
  }
  return msg;
}

async function checkBackendServerHealth() {
  const dot = document.getElementById("dot-server");
  const txt = document.getElementById("text-server");
  try {
    const res = await fetch(API_BASE + "/api/health");
    if (res.ok) {
      if (dot) dot.className = "w-2 h-2 rounded-full bg-emerald-500";
      if (txt) txt.innerText = "API Online";
      return true;
    }
  } catch (e) {}
  if (dot) dot.className = "w-2 h-2 rounded-full bg-rose-500 animate-pulse";
  if (txt) txt.innerText = "Server Offline (Start :8000)";
  return false;
}

// Smart Auto-Detect:
// 1. If user set a custom URL in Settings, use it.
// 2. If opened from localhost/127.0.0.1, connect to local backend (http://127.0.0.1:8000).
// 3. If deployed on Vercel or any cloud domain, connect to Render cloud backend.
let API_BASE = localStorage.getItem("VIRALCLIP_API_URL");
if (!API_BASE) {
  if (window.location.port === "8000") {
    API_BASE = "";
  } else if (window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1" || window.location.protocol === "file:") {
    API_BASE = "http://127.0.0.1:8000";
  } else {
    API_BASE = RENDER_BACKEND_URL;
  }
}
let currentPollingInterval = null;

document.addEventListener("DOMContentLoaded", () => {
  lucide.createIcons();
  checkBackendServerHealth();
  loadRenderedClips();
  checkYouTubeStatus();
  checkFacebookStatus();
  loadSettings();
});

// =========================================================
// 1. Pipeline Trigger & Real-Time Progress Polling
// =========================================================
async function startGeneration() {
  let url = document.getElementById("youtube-url").value.trim();
  if (!url) {
    alert("Please enter a valid YouTube video URL!");
    return;
  }

  // Auto clean URL: strip playlist/mix parameters (&list=RD..., &index=...)
  const vidMatch = url.match(/(?:v=|\/|vi=)([0-9A-Za-z_-]{11})/);
  if (vidMatch && vidMatch[1]) {
    url = `https://www.youtube.com/watch?v=${vidMatch[1]}`;
    document.getElementById("youtube-url").value = url;
  }

  const clipsCount = parseInt(document.getElementById("clips-count").value, 10);
  const audioLanguage = document.getElementById("clip-audio-lang")?.value || "hi";
  const speedFactor = parseFloat((document.getElementById("speed-factor") || document.getElementById("speed-select")).value);
  const subtitleTheme = (document.getElementById("subtitle-color") || document.getElementById("subtitle-theme")).value;
  const enableVo = document.getElementById("enable-vo").checked;
  const bgmVol = parseInt(document.getElementById("bgm-vol").value, 10) / 100.0;

  const btn = document.getElementById("btn-generate");
  btn.disabled = true;
  btn.classList.add("opacity-50", "cursor-not-allowed");

  const progressBox = document.getElementById("progress-container");
  progressBox.classList.remove("hidden");
  updateProgress(5, "Sending job to AI Video Engine...");

  try {
    const res = await fetch(API_BASE + "/api/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url: url,
        max_clips: clipsCount,
        audio_language: audioLanguage,
        enable_voiceover: enableVo,
        speed_factor: speedFactor,
        subtitle_color: subtitleTheme,
        bgm_volume: bgmVol
      })
    });

    const data = await res.json();
    if (!res.ok) {
      alert("Error: " + (data.detail || "Failed to start pipeline"));
      resetGenerateButton();
      return;
    }

    // Start live polling
    pollStatus();
  } catch (err) {
    alert("Network error: " + err);
    resetGenerateButton();
  }
}

let lastPollStateKey = "";
function pollStatus() {
  if (currentPollingInterval) clearInterval(currentPollingInterval);
  lastPollStateKey = "";

  currentPollingInterval = setInterval(async () => {
    try {
      const res = await fetch(API_BASE + "/api/status");
      const data = await res.json();
      const stateKey = `${data.status}|${data.progress}|${data.message}`;
      if (stateKey === lastPollStateKey) return;
      lastPollStateKey = stateKey;

      if (data.status === "processing") {
        updateProgress(data.progress || 20, data.message || "Processing video...");
      } else if (data.status === "completed") {
        clearInterval(currentPollingInterval);
        updateProgress(100, "🎉 All Shorts & Reels Rendered!");
        setTimeout(() => {
          resetGenerateButton();
          loadRenderedClips();
        }, 1200);
      } else if (data.status === "error") {
        clearInterval(currentPollingInterval);
        let rawMsg = data.message || "Unknown error";
        let userMsg = rawMsg;

        if (rawMsg.includes("Failed to extract any player response") || rawMsg.includes("Sign in") || rawMsg.includes("Please sign in")) {
          userMsg = "⚠️ YouTube Bot Detection Block:\n\nYouTube ne is video ko server par block kiya hai.\n\n👉 Solutions:\n1. Kripya doosri video ka link try karein.\n2. Ya agar Render/VPS pe run kar rahe hain toh Settings (⚙️) se cookies.txt file upload karein.";
        } else if (rawMsg.includes("exist nahi karti") || rawMsg.includes("typo")) {
          userMsg = "❌ Invalid YouTube URL:\n\nYeh video exist nahi karti ya link mein typo hai. Kripya YouTube tab se exact link copy karein.";
        } else if (rawMsg.includes("GEMINI_API_KEY") || rawMsg.includes("No GEMINI_API_KEY found")) {
          userMsg = "🔑 Gemini API Key Missing:\n\nSettings (⚙️) mein jaakar apni active Google Gemini API Key save karein.";
        }

        alert("ViralClip AI Alert:\n\n" + userMsg);
        resetGenerateButton();
      }
    } catch (e) {
      console.error("Polling error:", e);
    }
  }, 2000);
}

function updateProgress(percent, message) {
  document.getElementById("progress-bar").style.width = percent + "%";
  document.getElementById("progress-percentage").innerText = percent + "%";
  document.getElementById("step-desc").innerText = message;
}

function resetGenerateButton() {
  const btn = document.getElementById("btn-generate");
  btn.disabled = false;
  btn.classList.remove("opacity-50", "cursor-not-allowed");
}

// =========================================================
// 2. Rendered Shorts Gallery & Selection Controller
// =========================================================
let cachedRenderedClips = [];
let selectedClipFilenames = new Set();

const CLIP_CATEGORIES = [
  "MrBeast / Entertainment",
  "Motivation",
  "Podcast",
  "Tech & AI",
  "Gaming",
  "Comedy",
  "Pro Edits",
  "Uncategorized"
];

async function loadRenderedClips() {
  try {
    const res = await fetch(API_BASE + "/api/clips");
    const clips = await res.json();
    cachedRenderedClips = clips || [];
    renderFilteredClips();
  } catch (e) {
    console.error("Failed to load clips:", e);
  }
}

function renderFilteredClips() {
  const container = document.getElementById("clips-grid");
  const filterCat = document.getElementById("gallery-category-filter")?.value || "ALL";
  const clips = filterCat === "ALL"
    ? cachedRenderedClips
    : cachedRenderedClips.filter(c => (c.category || "Uncategorized") === filterCat);

  if (!clips || clips.length === 0) {
    updateSelectedClipsUI();
    container.innerHTML = `
      <div class="col-span-full py-16 text-center text-zinc-400 glass-card rounded-3xl border border-dashed border-zinc-800">
        <i data-lucide="film" class="w-10 h-10 mx-auto text-zinc-600 mb-2"></i>
        <p class="text-sm font-medium">${filterCat === "ALL" ? "No shorts rendered yet. Paste a link above and click Generate!" : "No clips found in category '" + filterCat + "'."}</p>
      </div>
    `;
    lucide.createIcons();
    return;
  }

  container.innerHTML = clips.map((clip, idx) => {
    const fullVideoUrl = clip.video_url.startsWith('http') ? clip.video_url : API_BASE + clip.video_url;
    const fullThumbUrl = clip.thumbnail_url ? (clip.thumbnail_url.startsWith('http') ? clip.thumbnail_url : API_BASE + clip.thumbnail_url) : null;
    const isChecked = selectedClipFilenames.has(clip.filename) ? "checked" : "";
    const isSelected = selectedClipFilenames.has(clip.filename);
    const currentCat = clip.category || "Uncategorized";
    const catOptions = CLIP_CATEGORIES.map(cat =>
      `<option value="${cat}" ${cat === currentCat ? 'selected' : ''}>${cat}</option>`
    ).join("");

    return `
    <div class="glass-card rounded-3xl overflow-hidden border ${isSelected ? 'border-rose-500 shadow-rose-950/40 ring-1 ring-rose-500/50' : 'border-zinc-800/80'} transition flex flex-col justify-between group shadow-xl relative" id="card-${clip.filename.replace(/[^a-zA-Z0-9]/g, '_')}">
      
      <!-- Selection Checkbox (Tick for batch schedule or delete) -->
      <label class="absolute top-3 left-3 z-20 flex items-center space-x-1.5 px-2.5 py-1 rounded-xl bg-black/85 backdrop-blur-md border border-slate-700 shadow-lg cursor-pointer hover:border-rose-500 transition" onclick="event.stopPropagation()">
        <input type="checkbox" class="clip-selector-cb w-4 h-4 accent-rose-500 rounded cursor-pointer" data-filename="${clip.filename}" ${isChecked} onchange="onClipCheckboxChange('${clip.filename}', this.checked)">
        <span class="text-[11px] font-bold text-white select-none">Clip #${clip.clip_id || idx + 1}</span>
      </label>

      <!-- 9:16 Video / High-CTR Thumbnail Poster Preview -->
      <div class="relative aspect-[9/16] bg-black/60 overflow-hidden cursor-pointer" onclick="openVideoModal('${fullVideoUrl}')">
        ${fullThumbUrl ? 
          `<img src="${fullThumbUrl}" alt="High-CTR Poster" class="w-full h-full object-cover group-hover:scale-105 transition duration-300">` : 
          `<video src="${fullVideoUrl}#t=0.5" preload="metadata" class="w-full h-full object-cover group-hover:scale-105 transition duration-300"></video>`
        }
        <div class="absolute inset-0 bg-black/30 flex items-center justify-center opacity-0 group-hover:opacity-100 transition">
          <div class="w-12 h-12 rounded-full bg-rose-600/90 flex items-center justify-center shadow-lg">
            <i data-lucide="play" class="w-5 h-5 text-white ml-0.5"></i>
          </div>
        </div>
        <div class="absolute top-3 right-3 flex items-center space-x-1">
          ${fullThumbUrl ? `<span class="px-2 py-0.5 rounded-lg bg-black/80 backdrop-blur-md text-[10px] font-bold text-amber-400 border border-amber-500/30">Auto-Thumb</span>` : ''}
          <span class="px-2 py-0.5 rounded-lg bg-black/80 backdrop-blur-md text-[10px] font-bold text-emerald-400 border border-white/10">
            ${clip.duration ? clip.duration + 's' : '9:16'}
          </span>
        </div>
      </div>

      <!-- Info, Category Dropdown & Multi-Channel Actions -->
      <div class="p-4 space-y-3 flex-1 flex flex-col justify-between">
        <div>
          <div class="mb-2">
            <select onchange="setClipCategory('${clip.filename}', this.value)" onclick="event.stopPropagation()"
              class="w-full px-2.5 py-1.5 rounded-xl bg-slate-50 dark:bg-zinc-900 border border-slate-200 dark:border-zinc-800 text-[11px] font-semibold text-slate-700 dark:text-zinc-200 focus:outline-none focus:border-indigo-500">
              ${catOptions}
            </select>
          </div>
          <h4 class="text-xs sm:text-sm font-bold text-slate-900 dark:text-white line-clamp-2 leading-snug">${clip.title || clip.filename}</h4>
          <p class="text-[11px] text-slate-500 dark:text-zinc-400 line-clamp-2 mt-1">${clip.hook_reason || clip.description || 'Auto-generated Short'}</p>
        </div>

        <div class="pt-2.5 border-t border-slate-200 dark:border-zinc-800 space-y-1.5">
          <div class="grid grid-cols-2 gap-1.5">
            <a href="${fullVideoUrl}" download class="py-2 px-2.5 rounded-xl bg-slate-100 dark:bg-zinc-800 hover:bg-slate-200 dark:hover:bg-zinc-700 text-[11px] font-bold text-slate-700 dark:text-zinc-200 flex items-center justify-center space-x-1 transition">
              <i data-lucide="download" class="w-3.5 h-3.5"></i>
              <span>Download</span>
            </a>
            <button onclick="openYouTubeScheduleModal('${clip.filename}', '${escapeHtml(clip.title || '')}', '${escapeHtml(clip.description || '')}')" class="py-2 px-2.5 rounded-xl bg-rose-50 dark:bg-rose-500/15 hover:bg-rose-100 dark:hover:bg-rose-500/25 text-rose-700 dark:text-rose-300 border border-rose-200 dark:border-rose-500/30 text-[11px] font-bold flex items-center justify-center space-x-1 transition">
              <i data-lucide="youtube" class="w-3.5 h-3.5"></i>
              <span>Schedule YT</span>
            </button>
          </div>
          <div class="flex space-x-1.5">
            <button onclick="uploadToFacebook('${clip.filename}', '${escapeHtml(clip.title || '')}', '${escapeHtml(clip.description || '')}')" class="flex-1 py-2 px-2.5 rounded-xl bg-blue-50 dark:bg-blue-500/15 hover:bg-blue-100 dark:hover:bg-blue-500/25 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-500/30 text-[11px] font-bold flex items-center justify-center space-x-1 transition">
              <i data-lucide="facebook" class="w-3.5 h-3.5"></i>
              <span>FB Reel</span>
            </button>
            <button onclick="deleteClip('${clip.filename}')" title="Delete Clip" class="py-2 px-2.5 rounded-xl bg-slate-100 dark:bg-zinc-800 hover:bg-rose-50 dark:hover:bg-rose-600/20 text-slate-500 hover:text-rose-600 dark:text-zinc-400 dark:hover:text-rose-400 border border-slate-200 dark:border-zinc-700 text-[11px] font-bold flex items-center justify-center transition">
              <i data-lucide="trash-2" class="w-3.5 h-3.5"></i>
            </button>
          </div>
        </div>
      </div>
    </div>
  `;
  }).join("");

    updateSelectedClipsUI();
    lucide.createIcons();
}

async function deleteClip(filename) {
  if (!confirm(`Kya aap '${filename}' ko delete karna chahte hain?`)) return;
  try {
    const res = await fetch(API_BASE + "/api/clips/" + encodeURIComponent(filename), { method: "DELETE" });
    if (res.ok) {
      selectedClipFilenames.delete(filename);
      await loadRenderedClips();
    } else {
      const data = await res.json();
      alert("Delete failed: " + (data.detail || "Error"));
    }
  } catch (e) {
    alert("Delete error: " + e);
  }
}

function onClipCheckboxChange(filename, isChecked) {
  if (isChecked) {
    selectedClipFilenames.add(filename);
  } else {
    selectedClipFilenames.delete(filename);
  }
  const safeId = "card-" + filename.replace(/[^a-zA-Z0-9]/g, '_');
  const card = document.getElementById(safeId);
  if (card) {
    if (isChecked) {
      card.classList.add("border-rose-500", "shadow-rose-950/40", "ring-1", "ring-rose-500/50");
      card.classList.remove("border-slate-800/80");
    } else {
      card.classList.remove("border-rose-500", "shadow-rose-950/40", "ring-1", "ring-rose-500/50");
      card.classList.add("border-slate-800/80");
    }
  }
  updateSelectedClipsUI();
}

async function setClipCategory(filename, category) {
  const item = cachedRenderedClips.find(c => c.filename === filename);
  if (item) item.category = category;
  try {
    await fetch(API_BASE + "/api/clips/category", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ filename, category })
    });
  } catch (e) {
    console.error("Category save error:", e);
  }
}

async function deleteSelectedClips() {
  if (selectedClipFilenames.size === 0) return;
  const count = selectedClipFilenames.size;
  if (!confirm(`Kya aap selected ${count} clip(s) ko permanently delete karna chahte hain?`)) return;
  try {
    const res = await fetch(API_BASE + "/api/clips/delete-batch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ filenames: Array.from(selectedClipFilenames) })
    });
    if (res.ok) {
      selectedClipFilenames.clear();
      await loadRenderedClips();
    } else {
      const data = await res.json();
      alert("Batch delete failed: " + (data.detail || "Error"));
    }
  } catch (e) {
    alert("Batch delete error: " + e);
  }
}

function toggleSelectAllClips(selectAll) {
  const visibleCheckboxes = document.querySelectorAll(".clip-selector-cb");
  visibleCheckboxes.forEach(cb => {
    const fn = cb.getAttribute("data-filename");
    cb.checked = selectAll;
    if (selectAll) selectedClipFilenames.add(fn);
    else selectedClipFilenames.delete(fn);
    const card = document.getElementById("card-" + fn.replace(/[^a-zA-Z0-9]/g, '_'));
    if (card) {
      if (selectAll) card.classList.add("border-rose-500", "ring-1", "ring-rose-500/50");
      else card.classList.remove("border-rose-500", "ring-1", "ring-rose-500/50");
    }
  });
  updateSelectedClipsUI();
}

function updateSelectedClipsUI() {
  const count = selectedClipFilenames.size;
  const badge = document.getElementById("selected-clips-badge");
  const btn = document.getElementById("btn-schedule-selected");
  const btnText = document.getElementById("btn-schedule-selected-text");
  const delBtn = document.getElementById("btn-delete-selected");
  const delBtnText = document.getElementById("btn-delete-selected-text");
  const selectAllCb = document.getElementById("select-all-clips-cb");

  if (badge) {
    badge.innerText = `${count} selected`;
    if (count > 0) {
      badge.className = "px-3 py-1.5 rounded-xl text-xs font-bold bg-rose-500/20 text-rose-300 border border-rose-500/30";
    } else {
      badge.className = "px-3 py-1.5 rounded-xl text-xs font-bold bg-zinc-900 text-zinc-400 border border-zinc-800";
    }
  }

  if (btn && btnText) {
    if (count > 0) {
      btn.disabled = false;
      btn.classList.remove("opacity-50", "cursor-not-allowed");
      btnText.innerText = `Schedule Selected (${count})`;
    } else {
      btn.disabled = true;
      btn.classList.add("opacity-50", "cursor-not-allowed");
      btnText.innerText = `Schedule Selected (0)`;
    }
  }

  if (delBtn && delBtnText) {
    if (count > 0) {
      delBtn.disabled = false;
      delBtn.classList.remove("opacity-50", "cursor-not-allowed");
      delBtnText.innerText = `Delete Selected (${count})`;
    } else {
      delBtn.disabled = true;
      delBtn.classList.add("opacity-50", "cursor-not-allowed");
      delBtnText.innerText = `Delete Selected (0)`;
    }
  }

  const visibleCbs = document.querySelectorAll(".clip-selector-cb");
  if (selectAllCb && visibleCbs.length > 0) {
    selectAllCb.checked = Array.from(visibleCbs).every(cb => cb.checked);
  }
}

function openAutoPilotWithSelected() {
  if (selectedClipFilenames.size === 0) {
    alert("Kripya pehle un clips ko tick (checkbox select) karein jinhe aap schedule karna chahte hain!");
    return;
  }
  toggleYouTubeControllerModal();
}

function escapeHtml(text) {
  return text.replace(/'/g, "\\'").replace(/"/g, '&quot;');
}

// =========================================================
// 3. YouTube Multi-Channel & Facebook Integration
// =========================================================
let ytHasSecret = false;
let connectedYouTubeChannels = [];

async function checkYouTubeStatus() {
  try {
    const res = await fetch(API_BASE + "/api/youtube/status");
    const data = await res.json();
    ytHasSecret = data.has_client_secret;
    connectedYouTubeChannels = data.channels || [];

    const tag = document.getElementById("yt-status-tag");
    const listContainer = document.getElementById("yt-channels-list");
    const dot = document.getElementById("dot-yt");
    const text = document.getElementById("text-yt");

    if (data.connected && connectedYouTubeChannels.length > 0) {
      if (tag) {
        tag.innerText = `${connectedYouTubeChannels.length} Linked ✅`;
        tag.className = "px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20";
      }
      if (dot) dot.className = "w-2 h-2 rounded-full bg-emerald-400";
      if (text) text.innerText = `YouTube (${connectedYouTubeChannels.length} Ch)`;

      if (listContainer) {
        listContainer.innerHTML = connectedYouTubeChannels.map(ch => `
          <div class="p-2.5 rounded-2xl bg-slate-900/80 border ${ch.is_default ? 'border-emerald-500/40' : 'border-slate-800'} flex items-center justify-between gap-2">
            <div class="flex items-center space-x-2.5 min-w-0">
              ${ch.thumbnail
                ? `<img src="${ch.thumbnail}" class="w-7 h-7 rounded-full object-cover border border-slate-700 shrink-0">`
                : `<div class="w-7 h-7 rounded-full bg-rose-500/20 text-rose-400 flex items-center justify-center text-xs font-bold shrink-0">${ch.slot || 'YT'}</div>`
              }
              <div class="min-w-0">
                <p class="text-xs font-bold text-white truncate">${ch.name}</p>
                <p class="text-[10px] text-slate-400">${ch.subscriber_count !== '-' ? ch.subscriber_count + ' subs • ' : ''}${ch.is_default ? '<span class="text-emerald-400 font-semibold">Default</span>' : 'Slot ' + ch.slot}</p>
              </div>
            </div>
            <div class="flex items-center space-x-1 shrink-0">
              ${!ch.is_default ? `<button onclick="setDefaultYouTubeChannel('${ch.id}')" title="Set Default" class="px-2 py-1 rounded-lg bg-slate-800 hover:bg-emerald-600/30 text-[10px] text-slate-300 hover:text-emerald-300 transition">Default</button>` : ''}
              <button onclick="removeYouTubeChannel('${ch.id}')" title="Disconnect" class="p-1 rounded-lg bg-slate-800 hover:bg-rose-600/30 text-slate-400 hover:text-rose-400 transition">
                <i data-lucide="trash-2" class="w-3 h-3"></i>
              </button>
            </div>
          </div>
        `).join("");
      }
    } else {
      if (tag) {
        tag.innerText = "Not Linked";
        tag.className = "px-2 py-0.5 rounded-full text-[10px] font-bold bg-amber-500/10 text-amber-400 border border-amber-500/20";
      }
      if (listContainer) {
        listContainer.innerHTML = `<p class="text-xs text-slate-400 p-2 rounded-xl bg-slate-900/60 border border-slate-800 text-center">No YouTube channel connected yet. Click <b>Add Channel</b> below.</p>`;
      }
      if (dot) dot.className = "w-2 h-2 rounded-full bg-slate-500";
      if (text) text.innerText = "YouTube";
    }

    populateChannelDropdowns();
    lucide.createIcons();
  } catch (e) {
    console.error("YT check error:", e);
  }
}

function populateChannelDropdowns() {
  const selectors = ["yt-target-channel-select", "single-clip-channel-select"];
  selectors.forEach(selId => {
    const sel = document.getElementById(selId);
    if (!sel) return;
    if (connectedYouTubeChannels.length === 0) {
      sel.innerHTML = `<option value="">No Channel Connected</option>`;
      return;
    }
    sel.innerHTML = connectedYouTubeChannels.map(ch =>
      `<option value="${ch.id}" ${ch.is_default ? 'selected' : ''}>${ch.name} (${ch.is_default ? 'Default' : 'Slot ' + ch.slot})</option>`
    ).join("");
  });
}

async function setDefaultYouTubeChannel(channelId) {
  try {
    const res = await fetch(API_BASE + "/api/youtube/channels/default", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ channel_id: channelId })
    });
    if (res.ok) await checkYouTubeStatus();
  } catch (e) {
    console.error(e);
  }
}

async function removeYouTubeChannel(channelId) {
  if (!confirm("Kya aap is YouTube channel ko disconnect karna chahte hain?")) return;
  try {
    const res = await fetch(API_BASE + "/api/youtube/channels/remove", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ channel_id: channelId })
    });
    if (res.ok) await checkYouTubeStatus();
  } catch (e) {
    console.error(e);
  }
}

function toggleYouTubeModal() {
  const modal = document.getElementById("yt-modal");
  modal.classList.toggle("hidden");
  modal.classList.toggle("flex");
}

function connectYouTube() {
  if (!ytHasSecret) {
    toggleYouTubeModal();
  } else {
    launchGoogleAuth();
  }
}

function launchGoogleAuth(slot = "") {
  if (API_BASE.includes("onrender.com") || (!window.location.hostname.includes("localhost") && !window.location.hostname.includes("127.0.0.1") && API_BASE !== "")) {
    toggleYouTubeModal();
    return;
  }
  const query = slot ? `?slot=${encodeURIComponent(slot)}` : "";
  window.open(API_BASE + "/api/youtube/auth" + query, "_blank", "width=600,height=700");
}

async function uploadCookiesFile() {
  const fileInput = document.getElementById("settings-cookies-file");
  if (!fileInput?.files?.length) {
    alert("Pehle cookies.txt file select karein!");
    return;
  }
  const formData = new FormData();
  formData.append("file", fileInput.files[0]);
  try {
    const res = await fetch(API_BASE + "/api/settings/cookies", { method: "POST", body: formData });
    const data = await res.json();
    if (res.ok) alert("✅ " + (data.message || "cookies.txt uploaded!"));
    else alert("Upload failed: " + (data.detail || "Error"));
  } catch (e) {
    alert("Error uploading cookies.txt: " + e);
  }
}

async function uploadTokenFile() {
  const fileInput = document.getElementById("yt-token-file");
  if (!fileInput?.files?.length) {
    alert("Pehle apne local folder se token.json select karein!");
    return;
  }
  const formData = new FormData();
  formData.append("file", fileInput.files[0]);
  try {
    const res = await fetch(API_BASE + "/api/youtube/upload-token", { method: "POST", body: formData });
    const data = await res.json();
    if (res.ok) {
      alert("✅ " + (data.message || "Channel synced to Cloud!"));
      await checkYouTubeStatus();
      toggleYouTubeModal();
    } else {
      alert("Token sync failed: " + (data.detail || "Error"));
    }
  } catch (e) {
    alert("Error syncing token: " + e);
  }
}

async function uploadClientSecretFile() {
  const fileInput = document.getElementById("yt-secret-file");
  if (!fileInput.files || fileInput.files.length === 0) {
    alert("Pehle Google Cloud se downloaded client_secret.json file select karein!");
    return;
  }
  const file = fileInput.files[0];
  const formData = new FormData();
  formData.append("file", file);

  try {
    const res = await fetch(API_BASE + "/api/youtube/upload-secret", {
      method: "POST",
      body: formData
    });
    const data = await res.json();
    if (res.ok) {
      alert("✅ client_secret.json successfully upload ho gaya!\nAb Step 3 mein 'Authorize with Google' par click karein.");
      ytHasSecret = true;
    } else {
      alert("Upload failed: " + (data.detail || "Error"));
    }
  } catch (e) {
    alert("Error uploading file: " + e);
  }
}

let currentDailyTarget = 2;

function setDailyTarget(num) {
  currentDailyTarget = num;
  document.querySelectorAll(".yt-target-btn").forEach(btn => {
    if (parseInt(btn.getAttribute("data-target"), 10) === num) {
      btn.className = "yt-target-btn py-2 rounded-xl bg-rose-600/30 border border-rose-500 text-rose-300 font-bold text-center";
    } else {
      btn.className = "yt-target-btn py-2 rounded-xl bg-slate-800 border border-slate-700 font-bold text-center hover:border-rose-500 transition text-slate-300";
    }
  });
}

function toggleYouTubeControllerModal() {
  const modal = document.getElementById("yt-controller-modal");
  const isOpening = modal.classList.contains("hidden");
  modal.classList.toggle("hidden");
  modal.classList.toggle("flex");

  if (isOpening) {
    // Default start datetime to tomorrow 10:00 AM
    const startInput = document.getElementById("yt-start-datetime");
    if (!startInput.value) {
      const tomorrow = new Date();
      tomorrow.setDate(tomorrow.getDate() + 1);
      tomorrow.setHours(10, 0, 0, 0);
      const localIso = new Date(tomorrow.getTime() - (tomorrow.getTimezoneOffset() * 60000)).toISOString().slice(0, 16);
      startInput.value = localIso;
    }

    // Update target scope info
    const scopeInfo = document.getElementById("autopilot-target-info");
    const btnText = document.getElementById("btn-auto-schedule-text");
    const btnHint = document.getElementById("btn-auto-schedule-hint");
    const count = selectedClipFilenames.size;

    if (count > 0) {
      if (scopeInfo) scopeInfo.innerText = `${count} Selected Clips (Category Sequence)`;
      if (btnText) btnText.innerText = `⚡ Auto-Schedule ${count} Selected Clips`;
      if (btnHint) btnHint.innerText = `Sirf aapki ticked/selected (${count}) clips ko time slots ke hisaab se YouTube calendar mein sequence me schedule karega.`;
    } else {
      const total = cachedRenderedClips.length;
      if (scopeInfo) scopeInfo.innerText = `All ${total} Clips (Full Gallery)`;
      if (btnText) btnText.innerText = `⚡ Auto-Schedule All ${total} Clips`;
      if (btnHint) btnHint.innerText = `Gallery ke saare clips ko automatically sequence me calendar par schedule karega.`;
    }
  }
}

// 2X Views Channel & Niche Preset Optimizer
async function applyNichePreset(nicheKey) {
  try {
    const res = await fetch(API_BASE + "/api/youtube/optimize-niche", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ niche: nicheKey })
    });
    const data = await res.json();
    if (res.ok && data.success) {
      if (data.category_id) {
        document.getElementById("yt-default-category").value = data.category_id;
      }
      if (data.hashtags) {
        document.getElementById("yt-default-tags").value = data.hashtags;
      }
      if (data.timing_strategy) {
        document.getElementById("yt-timing-strategy").value = data.timing_strategy;
      }
      if (data.daily_target) {
        setDailyTarget(data.daily_target);
      }
      const tipBox = document.getElementById("niche-strategy-tip");
      const titleEl = document.getElementById("niche-applied-title");
      const textEl = document.getElementById("niche-strategy-text");
      if (tipBox && textEl) {
        tipBox.classList.remove("hidden");
        titleEl.innerText = `2X Views Preset Applied: ${data.niche_name || nicheKey}`;
        textEl.innerText = data.strategy_tip || "Settings optimized for maximum algorithmic views!";
      }
    }
  } catch (e) {
    console.error("Niche preset error:", e);
  }
}

async function analyzeCustomNiche() {
  const customTopic = document.getElementById("custom-niche-input").value.trim();
  if (!customTopic) {
    alert("Pehle apna custom channel topic likhein (e.g. Cricket, Horror Stories, Crypto, Finance)!");
    return;
  }
  const btn = document.getElementById("btn-custom-niche");
  btn.disabled = true;
  btn.innerHTML = `<i data-lucide="loader" class="w-3.5 h-3.5 animate-spin"></i><span>Analyzing...</span>`;
  lucide.createIcons();

  try {
    const res = await fetch(API_BASE + "/api/youtube/optimize-niche", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ custom_topic: customTopic })
    });
    const data = await res.json();
    if (res.ok && data.success) {
      if (data.category_id) {
        document.getElementById("yt-default-category").value = data.category_id;
      }
      if (data.hashtags) {
        document.getElementById("yt-default-tags").value = data.hashtags;
      }
      if (data.timing_strategy) {
        document.getElementById("yt-timing-strategy").value = data.timing_strategy;
      }
      if (data.daily_target) {
        setDailyTarget(data.daily_target);
      }
      const tipBox = document.getElementById("niche-strategy-tip");
      const titleEl = document.getElementById("niche-applied-title");
      const textEl = document.getElementById("niche-strategy-text");
      if (tipBox && textEl) {
        tipBox.classList.remove("hidden");
        titleEl.innerText = `AI 2X Optimized: ${data.niche_name || customTopic}`;
        textEl.innerText = data.strategy_tip || "Custom algorithmic strategy successfully generated and applied!";
      }
    } else {
      alert("Analysis failed: " + (data.detail || "Error"));
    }
  } catch (e) {
    alert("Network error: " + e);
  } finally {
    btn.disabled = false;
    btn.innerHTML = `<i data-lucide="sparkles" class="w-3.5 h-3.5"></i><span>AI 2X Analyze</span>`;
    lucide.createIcons();
  }
}

// Single Clip Schedule Modal
function openYouTubeScheduleModal(filename, title, description) {
  document.getElementById("single-clip-filename").value = filename;
  document.getElementById("single-clip-title").value = title || filename.replace(".mp4", "");
  document.getElementById("single-clip-desc").value = description || "#Shorts #Viral";
  
  // Default to tomorrow 6 PM
  const dtInput = document.getElementById("single-clip-datetime");
  const tomorrow = new Date();
  tomorrow.setDate(tomorrow.getDate() + 1);
  tomorrow.setHours(18, 0, 0, 0);
  const localIso = new Date(tomorrow.getTime() - (tomorrow.getTimezoneOffset() * 60000)).toISOString().slice(0, 16);
  dtInput.value = localIso;

  const modal = document.getElementById("clip-schedule-modal");
  modal.classList.remove("hidden");
  modal.classList.add("flex");
}

function closeClipScheduleModal() {
  const modal = document.getElementById("clip-schedule-modal");
  modal.classList.add("hidden");
  modal.classList.remove("flex");
}

function toggleSingleScheduleTime(mode) {
  const container = document.getElementById("single-clip-time-container");
  if (mode === "schedule") {
    container.classList.remove("hidden");
  } else {
    container.classList.add("hidden");
  }
}

async function submitSingleClipSchedule() {
  const filename = document.getElementById("single-clip-filename").value;
  const title = document.getElementById("single-clip-title").value.trim();
  const desc = document.getElementById("single-clip-desc").value.trim();
  const mode = document.getElementById("single-clip-mode").value;
  const category = document.getElementById("single-clip-category").value;
  const tags = document.getElementById("single-clip-tags").value.split(",").map(t => t.trim()).filter(Boolean);
  const dtVal = document.getElementById("single-clip-datetime").value;

  let publishAt = null;
  let privacy = mode;
  if (mode === "schedule") {
    if (!dtVal) {
      alert("Kripya schedule publish date aur time select karein!");
      return;
    }
    publishAt = new Date(dtVal).toISOString();
    privacy = "private"; // YouTube API requirement for scheduled videos
  }

  const btn = document.getElementById("btn-submit-single-schedule");
  btn.disabled = true;
  btn.innerText = "Scheduling on YouTube...";

  const channelId = document.getElementById("single-clip-channel-select")?.value || null;
  try {
    const res = await fetch(API_BASE + "/api/youtube/upload", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        filename: filename,
        title: title,
        description: desc,
        category_id: category,
        tags: tags,
        privacy: privacy,
        publish_at: publishAt,
        channel_id: channelId
      })
    });
    const data = await res.json();
    if (res.ok) {
      if (publishAt) {
        alert(`🎉 Short Successfully Scheduled on YouTube!\n\n📅 Publish Time: ${new Date(publishAt).toLocaleString()}\n🔗 Link: ${data.url}`);
      } else {
        alert(`🎉 Short Successfully Published on YouTube!\n\n🔗 Link: ${data.url}`);
      }
      closeClipScheduleModal();
    } else if (res.status === 401) {
      await checkYouTubeStatus();
      if (confirm("⚠️ YouTube OAuth token expire ya revoke ho gaya hai.\n\nKya aap abhi dubara Google se connect karna chahte hain?")) {
        launchGoogleAuth(channelId || "");
      }
    } else {
      alert("Upload/Schedule Error: " + (data.detail || "Failed"));
    }
  } catch (e) {
    alert("Network error: " + e);
  } finally {
    btn.disabled = false;
    btn.innerHTML = `<i data-lucide="send" class="w-3.5 h-3.5"></i><span>Schedule & Upload</span>`;
    lucide.createIcons();
  }
}

// Auto-Pilot: Schedule ALL rendered clips across chosen daily slots
async function autoScheduleAllRenderedClips() {
  if (!cachedRenderedClips || cachedRenderedClips.length === 0) {
    alert("Gallery mein koi clips nahi hain! Pehle clips generate karein.");
    return;
  }

  // Check if specific clips were ticked/selected
  let targetClips = cachedRenderedClips;
  let isFiltered = false;
  if (selectedClipFilenames.size > 0) {
    targetClips = cachedRenderedClips.filter(c => selectedClipFilenames.has(c.filename));
    isFiltered = true;
  }

  if (targetClips.length === 0) {
    alert("Schedule karne ke liye koi clip nahi mili! Kripya clips select karein.");
    return;
  }

  const startVal = document.getElementById("yt-start-datetime").value;
  if (!startVal) {
    alert("Kripya starting date aur time select karein!");
    return;
  }

  const strategy = document.getElementById("yt-timing-strategy").value;
  const privacy = document.getElementById("yt-default-privacy").value;
  const category = document.getElementById("yt-default-category").value;
  const tagsStr = document.getElementById("yt-default-tags").value.trim();
  const tags = tagsStr.replace(/#/g, "").split(/\s+/).filter(Boolean);

  const confirmMsg = isFiltered 
    ? `Auto-Pilot will schedule ${targetClips.length} SELECTED Shorts in sequence at ${currentDailyTarget} clips per day.\nDo you want to proceed?`
    : `Auto-Pilot will schedule ALL ${targetClips.length} Shorts at ${currentDailyTarget} clips per day.\nDo you want to proceed?`;
  if (!confirm(confirmMsg)) return;

  const btn = document.getElementById("btn-auto-schedule-all");
  btn.disabled = true;
  btn.innerText = `⏳ Scheduling ${targetClips.length} clips on YouTube calendar...`;

  // Calculate schedule timestamps for each clip sequentially
  let currentDt = new Date(startVal);
  const peakHours = [10, 14, 18, 21];
  const eveningHours = [17, 19, 21];

  const batchItems = targetClips.map((clip, idx) => {
    let slotDt = new Date(currentDt);
    if (strategy === "peak") {
      const dayOffset = Math.floor(idx / currentDailyTarget);
      const slotHour = peakHours[idx % Math.min(peakHours.length, currentDailyTarget)];
      slotDt.setDate(currentDt.getDate() + dayOffset);
      slotDt.setHours(slotHour, 0, 0, 0);
    } else if (strategy === "evening") {
      const dayOffset = Math.floor(idx / currentDailyTarget);
      const slotHour = eveningHours[idx % Math.min(eveningHours.length, currentDailyTarget)];
      slotDt.setDate(currentDt.getDate() + dayOffset);
      slotDt.setHours(slotHour, 0, 0, 0);
    } else if (strategy === "spaced4") {
      slotDt.setHours(currentDt.getHours() + (idx * 4));
    } else if (strategy === "spaced6") {
      slotDt.setHours(currentDt.getHours() + (idx * 6));
    }

    // Clip-specific title and targeted hashtags
    let cleanTitle = (clip.title || clip.filename.replace(".mp4", "")).trim();
    if (!cleanTitle.toLowerCase().includes("#shorts")) {
      cleanTitle = `${cleanTitle.slice(0, 85)} #Shorts`;
    }

    let clipDesc = clip.description || clip.hook_reason || "Auto-generated Viral Short";
    let fullDescription = `${clipDesc}\n\n${tagsStr}\n\n#YouTubeShorts #Viral`;

    return {
      filename: clip.filename,
      title: cleanTitle,
      description: fullDescription,
      category_id: category,
      tags: tags,
      privacy: privacy === "scheduled" ? "private" : privacy,
      publish_at: privacy === "scheduled" ? slotDt.toISOString() : null
    };
  });

  const channelId = document.getElementById("yt-target-channel-select")?.value || null;
  let scheduledCount = 0;
  const allErrors = [];
  let authFailed = false;

  try {
    for (let i = 0; i < batchItems.length; i++) {
      const item = batchItems[i];
      btn.innerText = `⏳ Scheduling ${i + 1}/${batchItems.length}: ${item.title.slice(0, 28)}...`;

      const controller = new AbortController();
      const timeoutId = setTimeout(() => controller.abort(), 120000);
      try {
        const res = await fetch(API_BASE + "/api/youtube/schedule-batch", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ items: [item], channel_id: channelId }),
          signal: controller.signal
        });
        clearTimeout(timeoutId);
        const data = await res.json();

        if (res.status === 401) {
          authFailed = true;
          await checkYouTubeStatus();
          if (confirm("⚠️ YouTube OAuth token expire ya revoke ho gaya hai (Google Cloud 'Testing' apps ka token har 7 din me expire hota hai).\n\nKya aap abhi dubara Google se connect karna chahte hain?")) {
            launchGoogleAuth(channelId || "");
          }
          break;
        }

        if (res.ok && data.success) {
          scheduledCount += (data.scheduled_count || 0);
          if (data.errors && data.errors.length) {
            allErrors.push(...data.errors);
          }
        } else {
          allErrors.push(`${item.filename}: ${data.detail || "Upload failed"}`);
        }
      } catch (clipErr) {
        clearTimeout(timeoutId);
        if (clipErr.name === "AbortError") {
          allErrors.push(`${item.filename}: Upload timed out after 120s`);
        } else {
          allErrors.push(`${item.filename}: ${clipErr.message || clipErr}`);
        }
      }
    }

    if (!authFailed) {
      if (scheduledCount > 0) {
        alert(`🎉 Auto-Pilot Complete!\n\n✅ ${scheduledCount}/${batchItems.length} Shorts scheduled on your YouTube channel calendar!\nStarting: ${new Date(startVal).toLocaleString()}\n${allErrors.length ? '\nErrors:\n' + allErrors.join('\n') : ''}`);
        toggleYouTubeControllerModal();
      } else {
        alert("Auto-Schedule notice: " + (allErrors.length ? allErrors.join("\n") : "Koi bhi clip schedule nahi ho saki."));
      }
    }
  } catch (err) {
    alert("Network error: " + err);
  } finally {
    btn.disabled = false;
    btn.innerHTML = `<i data-lucide="zap" class="w-4 h-4"></i><span id="btn-auto-schedule-text">⚡ Auto-Schedule Sequence Now</span>`;
    lucide.createIcons();
  }
}

async function uploadToYouTube(filename) {
  if (!confirm(`Upload ${filename} to YouTube Shorts as Private?`)) return;
  try {
    const res = await fetch(API_BASE + "/api/youtube/upload", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ filename: filename, privacy: "private" })
    });
    const data = await res.json();
    if (res.ok) {
      alert("🎉 Short uploaded to YouTube!\nLink: " + data.url);
    } else {
      alert("YouTube upload error: " + (data.detail || "Failed"));
    }
  } catch (err) {
    alert("Upload failed: " + err);
  }
}

// Facebook Page Status & Upload
async function checkFacebookStatus() {
  try {
    const res = await fetch(API_BASE + "/api/facebook/status");
    const data = await res.json();
    const tag = document.getElementById("fb-status-tag");
    const name = document.getElementById("fb-page-name");
    const dot = document.getElementById("dot-fb");
    const text = document.getElementById("text-fb");

    if (data.connected) {
      tag.innerText = "Linked ✅";
      tag.className = "px-2 py-0.5 rounded-full text-[10px] font-bold bg-blue-500/10 text-blue-400 border border-blue-500/20";
      name.innerText = data.page_name || "Facebook Page Active";
      dot.className = "w-2 h-2 rounded-full bg-blue-400";
      text.innerText = "FB: " + (data.page_name || "Connected");
    } else {
      tag.innerText = "Not Linked";
      name.innerText = "No Page Connected";
    }
  } catch (e) {
    console.error("FB status check error:", e);
  }
}

function toggleFacebookModal() {
  const modal = document.getElementById("fb-modal");
  modal.classList.toggle("hidden");
  modal.classList.toggle("flex");
}

async function testFacebookConnection() {
  const pageId = document.getElementById("fb-page-id").value.trim();
  const token = document.getElementById("fb-access-token").value.trim();
  const resultP = document.getElementById("fb-test-result");

  if (!pageId || !token) {
    alert("Please enter both Page ID and Page Access Token!");
    return;
  }

  resultP.classList.remove("hidden");
  resultP.className = "text-xs text-center text-amber-400";
  resultP.innerText = "Validating with Meta Graph API...";

  try {
    // Temporarily save to test
    await fetch(API_BASE + "/api/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ fb_page_id: pageId, fb_access_token: token })
    });
    const res = await fetch(API_BASE + "/api/facebook/status");
    const data = await res.json();
    if (data.connected) {
      resultP.className = "text-xs text-center text-emerald-400 font-bold";
      resultP.innerText = `✅ Connected to Page: "${data.page_name}"`;
    } else {
      resultP.className = "text-xs text-center text-rose-400";
      resultP.innerText = `❌ Error: ${data.error || "Invalid Credentials"}`;
    }
  } catch (err) {
    resultP.className = "text-xs text-center text-rose-400";
    resultP.innerText = "Network Error: " + err;
  }
}

async function saveFacebookSettings() {
  const pageId = document.getElementById("fb-page-id").value.trim();
  const token = document.getElementById("fb-access-token").value.trim();

  await fetch(API_BASE + "/api/settings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ fb_page_id: pageId, fb_access_token: token })
  });

  alert("Facebook connection saved!");
  toggleFacebookModal();
  checkFacebookStatus();
}

async function uploadToFacebook(filename, title, description) {
  if (!confirm(`Post ${filename} as a Facebook Page Reel?`)) return;
  try {
    const res = await fetch(API_BASE + "/api/facebook/upload", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ filename: filename, title: title, description: description })
    });
    const data = await res.json();
    if (res.ok && data.success) {
      alert("🎉 Facebook Reel Published Successfully!\nWatch: " + data.url);
    } else {
      alert("Facebook upload error: " + (data.detail || data.error || "Failed to publish Reel"));
    }
  } catch (err) {
    alert("Facebook publish failed: " + err);
  }
}

// =========================================================
// 4. Gemini API Key Tester & Settings Manager
// =========================================================
function toggleSettingsModal() {
  const modal = document.getElementById("settings-modal");
  modal.classList.toggle("hidden");
  modal.classList.toggle("flex");
}

async function testKey(type) {
  const inputId = type === 'primary' ? 'settings-gemini-key' : 'settings-gemini-key-backup';
  const key = document.getElementById(inputId).value.trim();
  if (!key) {
    alert("Please enter an API key to test!");
    return;
  }

  try {
    const res = await fetch(API_BASE + "/api/gemini/test", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ api_key: key })
    });
    const data = await res.json();
    if (data.valid) {
      alert("✅ SUCCESS! Gemini Key is active & working!");
    } else {
      alert("❌ FAILED: " + data.message);
    }
  } catch (e) {
    alert("Test failed: " + e);
  }
}

async function loadSettings() {
  const urlInput = document.getElementById("settings-backend-url");
  if (urlInput) {
    urlInput.value = localStorage.getItem("VIRALCLIP_API_URL") || RENDER_BACKEND_URL;
  }
  try {
    const res = await fetch(API_BASE + "/api/settings");
    const data = await res.json();
    if (data.gemini_key) document.getElementById("settings-gemini-key").value = data.gemini_key;
    if (data.gemini_key_backup) document.getElementById("settings-gemini-key-backup").value = data.gemini_key_backup;
    if (data.pexels_key && document.getElementById("settings-pexels-key")) {
      document.getElementById("settings-pexels-key").value = data.pexels_key;
    }
    if (data.serper_key && document.getElementById("settings-serper-key")) {
      document.getElementById("settings-serper-key").value = data.serper_key;
    }
    if (data.tripo_key && document.getElementById("settings-tripo-key")) {
      document.getElementById("settings-tripo-key").value = data.tripo_key;
    }
    if (data.meshy_key && document.getElementById("settings-meshy-key")) {
      document.getElementById("settings-meshy-key").value = data.meshy_key;
    }
    if (data.fb_page_id) document.getElementById("fb-page-id").value = data.fb_page_id;
    if (data.fb_access_token) document.getElementById("fb-access-token").value = data.fb_access_token;
  } catch (e) {
    console.error("Settings load error:", e);
  }
}

async function saveAllSettings() {
  const customUrl = document.getElementById("settings-backend-url")?.value.trim();
  if (customUrl) {
    // Strip trailing slash if present
    const cleanUrl = customUrl.replace(/\/+$/, "");
    localStorage.setItem("VIRALCLIP_API_URL", cleanUrl);
    API_BASE = cleanUrl;
  }

  const primaryKey = document.getElementById("settings-gemini-key").value.trim();
  const backupKey = document.getElementById("settings-gemini-key-backup").value.trim();
  const pexelsKey = (document.getElementById("settings-pexels-key")?.value || "").trim();
  const serperKey = (document.getElementById("settings-serper-key")?.value || "").trim();
  const tripoKey = (document.getElementById("settings-tripo-key")?.value || "").trim();
  const meshyKey = (document.getElementById("settings-meshy-key")?.value || "").trim();
  const voice = document.getElementById("settings-tts-voice").value;

  try {
    const res = await fetch(API_BASE + "/api/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        gemini_key: primaryKey,
        gemini_key_backup: backupKey,
        pexels_key: pexelsKey,
        serper_key: serperKey,
        tripo_key: tripoKey,
        meshy_key: meshyKey,
        tts_voice: voice
      })
    });
    if (res.ok) {
      alert("All API keys & settings saved successfully!");
      toggleSettingsModal();
    }
  } catch (e) {
    alert("Error saving: " + e);
  }
}

// =========================================================
// 5. Video Player Modal
// =========================================================
function openVideoModal(videoSrc) {
  const modal = document.getElementById("video-modal");
  const player = document.getElementById("modal-video-player");
  player.src = videoSrc;
  modal.classList.remove("hidden");
  modal.classList.add("flex");
  player.play();
}

function closeVideoModal() {
  const modal = document.getElementById("video-modal");
  const player = document.getElementById("modal-video-player");
  player.pause();
  player.src = "";
  modal.classList.remove("flex");
  modal.classList.add("hidden");
}

// =========================================================
// 6. AI CapCut Local Video Editor Controller
// =========================================================
function toggleMobileSidebar() {
  const sidebar = document.getElementById("app-sidebar");
  const backdrop = document.getElementById("mobile-sidebar-backdrop");
  if (!sidebar) return;
  const isClosed = sidebar.classList.contains("-translate-x-full");
  if (isClosed) {
    sidebar.classList.remove("-translate-x-full");
    backdrop?.classList.remove("hidden");
  } else {
    sidebar.classList.add("-translate-x-full");
    backdrop?.classList.add("hidden");
  }
}

function closeMobileSidebar() {
  const sidebar = document.getElementById("app-sidebar");
  const backdrop = document.getElementById("mobile-sidebar-backdrop");
  if (sidebar && !sidebar.classList.contains("-translate-x-full")) {
    sidebar.classList.add("-translate-x-full");
  }
  backdrop?.classList.add("hidden");
}

function switchStudioTab(tab) {
  const clipperTab = document.getElementById("studio-tab-clipper");
  const editorTab = document.getElementById("studio-tab-editor");
  const aigenTab = document.getElementById("studio-tab-aigen");
  const workspaceGrid = document.getElementById("studio-workspace-grid");
  const gallerySection = document.getElementById("gallery-section");
  const healthSection = document.getElementById("health-checker-section");
  const seoSection = document.getElementById("seo-growth-section");
  const s3dSection = document.getElementById("studio-3d-section");
  const titleEl = document.getElementById("studio-section-title");
  const subtitleEl = document.getElementById("studio-section-subtitle");

  const navClipper = document.getElementById("nav-btn-clipper");
  const navEditor = document.getElementById("nav-btn-editor");
  const navHealth = document.getElementById("nav-btn-health");
  const navAigen = document.getElementById("nav-btn-aigen");
  const navSeo = document.getElementById("nav-btn-seo");
  const nav3d = document.getElementById("nav-btn-3d");

  const inactiveNav = "w-full px-3.5 py-2.5 rounded-xl text-xs font-semibold text-slate-700 dark:text-zinc-300 hover:bg-slate-100 dark:hover:bg-zinc-800/70 transition flex items-center space-x-2.5";
  const inactiveNavEditor = "w-full px-3.5 py-2.5 rounded-xl text-xs font-semibold text-slate-700 dark:text-zinc-300 hover:bg-slate-100 dark:hover:bg-zinc-800/70 transition flex items-center justify-between";

  if (navClipper) navClipper.className = inactiveNav;
  if (navEditor) navEditor.className = inactiveNavEditor;
  if (navHealth) navHealth.className = inactiveNav;
  if (navAigen) navAigen.className = inactiveNavEditor;
  if (navSeo) navSeo.className = inactiveNavEditor;
  if (nav3d) nav3d.className = inactiveNavEditor;

  if (tab === "health") {
    workspaceGrid?.classList.add("hidden");
    gallerySection?.classList.add("hidden");
    seoSection?.classList.add("hidden");
    s3dSection?.classList.add("hidden");
    healthSection?.classList.remove("hidden");
    if (navHealth) navHealth.className = "w-full px-3.5 py-2.5 rounded-xl text-xs font-bold bg-emerald-600 text-white shadow-sm transition flex items-center space-x-2.5";
    return;
  }

  if (tab === "seo") {
    workspaceGrid?.classList.add("hidden");
    gallerySection?.classList.add("hidden");
    healthSection?.classList.add("hidden");
    s3dSection?.classList.add("hidden");
    seoSection?.classList.remove("hidden");
    if (navSeo) navSeo.className = "w-full px-3.5 py-2.5 rounded-xl text-xs font-bold bg-cyan-600 text-white shadow-sm transition flex items-center justify-between";
    if (typeof loadSeoSites === "function") loadSeoSites();
    return;
  }

  if (tab === "3d") {
    workspaceGrid?.classList.add("hidden");
    gallerySection?.classList.add("hidden");
    healthSection?.classList.add("hidden");
    seoSection?.classList.add("hidden");
    s3dSection?.classList.remove("hidden");
    if (nav3d) nav3d.className = "w-full px-3.5 py-2.5 rounded-xl text-xs font-bold bg-violet-600 text-white shadow-sm transition flex items-center justify-between";
    if (typeof load3DModelsGallery === "function") load3DModelsGallery();
    return;
  }

  s3dSection?.classList.add("hidden");
  seoSection?.classList.add("hidden");
  healthSection?.classList.add("hidden");
  workspaceGrid?.classList.remove("hidden");
  gallerySection?.classList.remove("hidden");
  clipperTab?.classList.add("hidden");
  editorTab?.classList.add("hidden");
  aigenTab?.classList.add("hidden");

  if (tab === "editor") {
    editorTab?.classList.remove("hidden");
    if (titleEl) titleEl.innerText = "AI CapCut Local Video Editor";
    if (subtitleEl) subtitleEl.innerText = "Upload raw local videos for word-by-word captions, script elements & smooth zoom";
    if (navEditor) navEditor.className = "w-full px-3.5 py-2.5 rounded-xl text-xs font-bold bg-indigo-600 text-white shadow-sm transition flex items-center justify-between";
  } else if (tab === "aigen") {
    aigenTab?.classList.remove("hidden");
    if (titleEl) titleEl.innerText = "AI Video Studio (100% Original Shorts)";
    if (subtitleEl) subtitleEl.innerText = "Generate Quiz or Story/Facts 9:16 Shorts from any topic and auto-upload to YouTube";
    if (navAigen) navAigen.className = "w-full px-3.5 py-2.5 rounded-xl text-xs font-bold bg-rose-600 text-white shadow-sm transition flex items-center justify-between";
  } else {
    clipperTab?.classList.remove("hidden");
    if (titleEl) titleEl.innerText = "YouTube Shorts Clipper";
    if (subtitleEl) subtitleEl.innerText = "Extract high-retention 9:16 viral clips from any YouTube video";
    if (navClipper) navClipper.className = "w-full px-3.5 py-2.5 rounded-xl text-xs font-bold bg-indigo-600 text-white shadow-sm transition flex items-center space-x-2.5";
  }
}

function copyHealthHashtags(tagsText) {
  navigator.clipboard.writeText(tagsText).then(() => {
    alert("✅ Hashtags copied to clipboard!");
  }).catch(() => {
    alert("Hashtags: " + tagsText);
  });
}

async function analyzeChannelHealth() {
  const url = (document.getElementById("channel-health-url")?.value || "").trim();
  if (!url) {
    alert("Kripya kisi YouTube channel ka link paste karein!");
    return;
  }
  const btn = document.getElementById("btn-analyze-channel");
  const box = document.getElementById("channel-health-result");
  btn.disabled = true;
  btn.innerHTML = `<i data-lucide="loader" class="w-4 h-4 animate-spin"></i><span>Analyzing 30 Real Videos...</span>`;
  lucide.createIcons();

  try {
    const res = await fetch(API_BASE + "/api/channel/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ channel_url: url })
    });
    const data = await res.json();
    if (!res.ok) {
      alert("Channel Analysis Error: " + (data.detail || "Failed to fetch channel"));
      return;
    }

    const m = data.metrics;
    const c = data.coaching;
    const subs = c.sub_scores || { title_ctr: 70, consistency: 70, format_mix: 70, viral_hit_rate: 70 };
    const score = Number(c.health_score || 70);
    const strokeDash = Math.round((score / 100) * 264);
    const scoreHex = score >= 75 ? "#10b981" : (score >= 55 ? "#f59e0b" : "#f43f5e");
    const tagsString = (c.hashtags || []).join(" ");

    const subBar = (label, val, barColor) => `
      <div class="space-y-1.5">
        <div class="flex justify-between text-[11px] font-semibold">
          <span class="text-slate-600 dark:text-zinc-300">${label}</span>
          <span class="text-slate-900 dark:text-white font-bold">${val}/100</span>
        </div>
        <div class="w-full h-2 bg-slate-200 dark:bg-[#09090B] rounded-full overflow-hidden">
          <div class="h-full ${barColor} rounded-full" style="width:${Math.min(100, Math.max(5, val))}%"></div>
        </div>
      </div>
    `;

    box.classList.remove("hidden");
    box.innerHTML = `
      <!-- Channel Overview + Circular Health Gauge -->
      <div class="studio-panel rounded-3xl p-6 sm:p-7 grid grid-cols-1 md:grid-cols-12 gap-6 items-center">
        <div class="md:col-span-8 space-y-3">
          <div class="flex flex-wrap items-center gap-2">
            <span class="px-2.5 py-1 rounded-lg text-[10px] font-bold bg-emerald-50 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-400 border border-emerald-200 dark:border-emerald-500/25 uppercase">Verified Real Data</span>
            <span class="px-2.5 py-1 rounded-lg text-[10px] font-bold bg-indigo-50 dark:bg-indigo-500/15 text-indigo-700 dark:text-indigo-300 border border-indigo-200 dark:border-indigo-500/25">Best Format: ${m.best_format}</span>
          </div>
          <h3 class="text-xl sm:text-2xl font-extrabold text-slate-900 dark:text-white">${m.channel_name}</h3>
          <p class="text-xs text-slate-600 dark:text-zinc-300 leading-relaxed">${c.summary}</p>
          <p class="text-xs text-emerald-700 dark:text-emerald-400 font-bold">📅 Recommended Schedule: ${c.recommended_schedule}</p>
        </div>

        <div class="md:col-span-4 flex flex-col items-center justify-center p-4 rounded-2xl studio-subcard">
          <div class="relative w-28 h-28 flex items-center justify-center">
            <svg class="w-28 h-28 -rotate-90" viewBox="0 0 100 100">
              <circle cx="50" cy="50" r="42" stroke="currentColor" class="text-slate-200 dark:text-zinc-800" stroke-width="10" fill="none"/>
              <circle cx="50" cy="50" r="42" stroke="${scoreHex}" stroke-width="10" fill="none" stroke-linecap="round" stroke-dasharray="${strokeDash} 264"/>
            </svg>
            <div class="absolute text-center">
              <p class="text-2xl font-black text-slate-900 dark:text-white">${score}</p>
              <p class="text-[10px] text-slate-500 dark:text-zinc-400 font-bold">/ 100</p>
            </div>
          </div>
          <p class="text-xs font-extrabold mt-2" style="color:${scoreHex}">${c.health_grade}</p>
          <p class="text-[10px] text-slate-500 dark:text-zinc-400">${m.videos_analyzed} real videos analyzed</p>
        </div>
      </div>

      <!-- 4 KPI Strip -->
      <div class="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div class="glass-card rounded-2xl p-4">
          <p class="text-[11px] text-slate-500 dark:text-zinc-400 font-semibold">Average Views</p>
          <p class="text-lg font-extrabold text-slate-900 dark:text-white mt-1">${Number(m.avg_views).toLocaleString()}</p>
        </div>
        <div class="glass-card rounded-2xl p-4">
          <p class="text-[11px] text-slate-500 dark:text-zinc-400 font-semibold">Median Views</p>
          <p class="text-lg font-extrabold text-indigo-600 dark:text-indigo-400 mt-1">${Number(m.median_views || 0).toLocaleString()}</p>
        </div>
        <div class="glass-card rounded-2xl p-4">
          <p class="text-[11px] text-slate-500 dark:text-zinc-400 font-semibold">Highest Video Views</p>
          <p class="text-lg font-extrabold text-emerald-600 dark:text-emerald-400 mt-1">${Number(m.max_views).toLocaleString()}</p>
        </div>
        <div class="glass-card rounded-2xl p-4">
          <p class="text-[11px] text-slate-500 dark:text-zinc-400 font-semibold">${m.videos_analyzed}-Video Total Views</p>
          <p class="text-lg font-extrabold text-amber-600 dark:text-amber-400 mt-1">${Number(m.total_views_sample || 0).toLocaleString()}</p>
        </div>
      </div>

      <!-- Sub-Scores & Shorts vs Longs Comparison -->
      <div class="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div class="studio-panel rounded-3xl p-6 space-y-3.5">
          <h4 class="text-sm font-extrabold text-slate-900 dark:text-white">Channel Score Breakdown</h4>
          ${subBar("Title & Hook CTR", subs.title_ctr || 70, "bg-rose-500")}
          ${subBar("Upload & View Consistency", subs.consistency || 70, "bg-indigo-600")}
          ${subBar("Shorts vs Long Format Mix", subs.format_mix || 70, "bg-emerald-500")}
          ${subBar("Viral Hit Rate", subs.viral_hit_rate || 70, "bg-amber-500")}
        </div>

        <div class="studio-panel rounded-3xl p-6 space-y-4">
          <h4 class="text-sm font-extrabold text-slate-900 dark:text-white">Shorts vs Long-Form Performance (Real)</h4>
          <div class="grid grid-cols-2 gap-3">
            <div class="p-4 rounded-2xl studio-subcard space-y-1">
              <span class="text-[11px] font-bold text-rose-600 dark:text-rose-400">Shorts (${m.shorts_count} videos)</span>
              <p class="text-base font-extrabold text-slate-900 dark:text-white">${Number(m.shorts_avg_views || 0).toLocaleString()}</p>
              <p class="text-[10px] text-slate-500 dark:text-zinc-400">Avg views per Short</p>
            </div>
            <div class="p-4 rounded-2xl studio-subcard space-y-1">
              <span class="text-[11px] font-bold text-indigo-600 dark:text-indigo-400">Long-Form (${m.long_count} videos)</span>
              <p class="text-base font-extrabold text-slate-900 dark:text-white">${Number(m.long_avg_views || 0).toLocaleString()}</p>
              <p class="text-[10px] text-slate-500 dark:text-zinc-400">Avg views per Long</p>
            </div>
          </div>
          <div class="p-3.5 rounded-2xl studio-subcard space-y-1.5">
            <p class="text-xs font-bold text-rose-600 dark:text-rose-400">Mistakes Holding Channel Back</p>
            <ul class="text-[11px] text-slate-600 dark:text-zinc-300 list-disc pl-4 space-y-1">
              ${(c.mistakes_to_fix || c.improvements || []).map(x => `<li>${x}</li>`).join("")}
            </ul>
          </div>
        </div>
      </div>

      <!-- Which Kind of Videos to Make -->
      <div class="studio-panel rounded-3xl p-6 space-y-4">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h4 class="text-sm font-extrabold text-slate-900 dark:text-white">🎬 Which Kind of Videos to Make Next (High-CTR Blueprint)</h4>
          <span class="text-[11px] text-emerald-600 dark:text-emerald-400 font-bold">Tailored to ${m.channel_name}</span>
        </div>
        <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
          ${(c.video_ideas || []).map((idea, i) => `
            <div class="p-4 rounded-2xl studio-subcard space-y-2">
              <div class="flex items-center justify-between gap-2">
                <span class="text-[10px] font-bold px-2 py-0.5 rounded bg-indigo-50 dark:bg-indigo-500/20 text-indigo-700 dark:text-indigo-300 border border-indigo-200 dark:border-indigo-500/30">Idea #${i + 1}</span>
                <span class="text-[10px] font-bold px-2 py-0.5 rounded bg-emerald-50 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-400">${idea.format || "Short"}</span>
              </div>
              <p class="text-xs sm:text-sm font-extrabold text-slate-900 dark:text-white">${idea.topic}</p>
              <p class="text-[11px] text-amber-700 dark:text-amber-300 font-semibold">3s Hook: "${idea.hook_line || ""}"</p>
              <p class="text-[11px] text-slate-600 dark:text-zinc-400 leading-snug">${idea.why_it_works || ""}</p>
            </div>
          `).join("")}
        </div>
      </div>

      <!-- 4-Week Step-by-Step Growth Plan -->
      <div class="studio-panel rounded-3xl p-6 space-y-4">
        <h4 class="text-sm font-extrabold text-slate-900 dark:text-white">🗺️ 4-Week Step-by-Step Growth Plan</h4>
        <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
          ${(c.step_plan || []).map(st => `
            <div class="p-4 rounded-2xl studio-subcard space-y-1.5">
              <p class="text-xs font-extrabold text-emerald-600 dark:text-emerald-400">${st.week}</p>
              <p class="text-xs font-bold text-slate-900 dark:text-white">${st.goal}</p>
              <p class="text-[11px] text-slate-600 dark:text-zinc-300 leading-relaxed">${st.actions}</p>
            </div>
          `).join("")}
        </div>
      </div>

      <!-- Title Formulas & Viral Hashtags -->
      <div class="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div class="studio-panel rounded-3xl p-6 space-y-3">
          <h4 class="text-sm font-extrabold text-slate-900 dark:text-white">🔥 Winning Title Formulas</h4>
          <ul class="space-y-2 text-xs text-slate-700 dark:text-zinc-200">
            ${(c.title_formulas || []).map(t => `<li class="p-2.5 rounded-xl studio-subcard font-semibold">${t}</li>`).join("")}
          </ul>
        </div>
        <div class="studio-panel rounded-3xl p-6 space-y-3">
          <div class="flex items-center justify-between">
            <h4 class="text-sm font-extrabold text-slate-900 dark:text-white">#️⃣ Recommended Viral Hashtags</h4>
            <button type="button" onclick="copyHealthHashtags('${escapeHtml(tagsString)}')" class="px-3 py-1.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-[11px] font-bold">Copy All</button>
          </div>
          <div class="flex flex-wrap gap-2">
            ${(c.hashtags || []).map(tag => `<span class="px-2.5 py-1 rounded-lg studio-subcard text-xs font-semibold text-indigo-700 dark:text-indigo-300">${tag}</span>`).join("")}
          </div>
        </div>
      </div>

      <!-- Real Top 5 & Lowest 3 Videos -->
      <div class="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div class="studio-panel rounded-3xl p-6 space-y-3 text-xs">
          <h4 class="text-sm font-extrabold text-emerald-600 dark:text-emerald-400">🏆 Top 5 Best Performing Videos (Real Counts)</h4>
          <div class="space-y-2">
            ${(m.top_videos || []).map(v => `
              <div class="flex items-center justify-between gap-2 p-2.5 rounded-xl studio-subcard">
                <span class="text-slate-800 dark:text-zinc-200 truncate font-semibold">${v.title}</span>
                <span class="text-emerald-600 dark:text-emerald-400 font-bold shrink-0">${Number(v.view_count).toLocaleString()} views</span>
              </div>
            `).join("")}
          </div>
        </div>
        <div class="studio-panel rounded-3xl p-6 space-y-3 text-xs">
          <h4 class="text-sm font-extrabold text-rose-600 dark:text-rose-400">📉 Lowest Performing Videos (Needs Fix)</h4>
          <div class="space-y-2">
            ${(m.lowest_videos || []).map(v => `
              <div class="flex items-center justify-between gap-2 p-2.5 rounded-xl studio-subcard">
                <span class="text-slate-800 dark:text-zinc-200 truncate font-semibold">${v.title}</span>
                <span class="text-rose-600 dark:text-rose-400 font-bold shrink-0">${Number(v.view_count).toLocaleString()} views</span>
              </div>
            `).join("")}
          </div>
        </div>
      </div>
    `;
  } catch (e) {
    alert("Channel Health Error: " + e);
  } finally {
    btn.disabled = false;
    btn.innerHTML = `<i data-lucide="sparkles" class="w-4 h-4"></i><span>Analyze 30 Videos</span>`;
    lucide.createIcons();
  }
}

function onRawEditorFileSelected(input) {
  const label = document.getElementById("raw-editor-filename");
  if (input.files && input.files.length > 0) {
    const file = input.files[0];
    const sizeMb = (file.size / (1024 * 1024)).toFixed(1);
    label.innerText = `Selected: ${file.name} (${sizeMb} MB)`;
  }
}

let editorPollInterval = null;

async function startLocalVideoEdit() {
  const fileInput = document.getElementById("raw-editor-file");
  if (!fileInput || !fileInput.files || fileInput.files.length === 0) {
    alert("Kripya pehle apne PC se koi raw video (.mp4 / .mov) select karein!");
    return;
  }

  const options = {
    enable_captions: document.getElementById("ed-captions")?.checked ?? true,
    enable_noise_reduce: document.getElementById("ed-noise")?.checked ?? true,
    enable_zoom: document.getElementById("ed-zoom")?.checked ?? true,
    enable_reframe: document.getElementById("ed-reframe")?.checked ?? true,
    enable_beat_sync: document.getElementById("ed-beats")?.checked ?? true,
    enable_elements: document.getElementById("ed-elements")?.checked ?? true,
    enable_progress_bar: document.getElementById("ed-progress-bar")?.checked ?? true,
    skip_existing_captions: document.getElementById("ed-skip-existing")?.checked ?? true,
    caption_language: document.getElementById("ed-caption-language")?.value || "auto",
    enable_voiceover: document.getElementById("ed-vo")?.checked ?? false,
    color_grade: document.getElementById("ed-color-grade")?.value || "viral",
    caption_color: document.getElementById("ed-caption-color")?.value || "yellow",
    custom_hook: document.getElementById("ed-custom-hook")?.value || "",
    tts_voice: document.getElementById("settings-tts-voice")?.value || "en-US-ChristopherNeural"
  };

  const formData = new FormData();
  formData.append("file", fileInput.files[0]);
  formData.append("options", JSON.stringify(options));

  const btn = document.getElementById("btn-render-local-edit");
  const progBox = document.getElementById("editor-progress-container");
  btn.disabled = true;
  btn.classList.add("opacity-50", "cursor-not-allowed");
  progBox.classList.remove("hidden");
  document.getElementById("editor-step-desc").innerText = "Uploading raw video to AI CapCut engine...";
  document.getElementById("editor-progress-pct").innerText = "5%";
  document.getElementById("editor-progress-bar").style.width = "5%";

  try {
    const res = await fetch(API_BASE + "/api/editor/render", {
      method: "POST",
      body: formData
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Upload failed");
    }

    if (editorPollInterval) clearInterval(editorPollInterval);
    editorPollInterval = setInterval(pollEditorStatus, 1800);
  } catch (e) {
    alert("Local Editor Error: " + e.message);
    btn.disabled = false;
    btn.classList.remove("opacity-50", "cursor-not-allowed");
  }
}

async function pollEditorStatus() {
  try {
    const res = await fetch(API_BASE + "/api/editor/status");
    const state = await res.json();
    document.getElementById("editor-step-desc").innerText = state.message || "Editing...";
    document.getElementById("editor-progress-pct").innerText = `${state.progress || 0}%`;
    document.getElementById("editor-progress-bar").style.width = `${state.progress || 0}%`;

    if (state.status === "completed") {
      clearInterval(editorPollInterval);
      const btn = document.getElementById("btn-render-local-edit");
      btn.disabled = false;
      btn.classList.remove("opacity-50", "cursor-not-allowed");
      await loadRenderedClips();
      const elCount = (state.result?.elements_added || []).length;
      const skippedMsg = state.result?.skipped_duplicate_captions ? "\nExisting Captions: Auto-detected & skipped duplicate captions!" : "";
      alert(`🎉 Pro CapCut-Style Video Ready!\n\nTitle: ${state.result?.title || 'Edited Short'}\nScript Elements Added: ${elCount}${skippedMsg}\nNeeche Gallery mein check karein!`);
    } else if (state.status === "error") {
      clearInterval(editorPollInterval);
      const btn = document.getElementById("btn-render-local-edit");
      btn.disabled = false;
      btn.classList.remove("opacity-50", "cursor-not-allowed");
      alert("Edit Error: " + (state.error || state.message));
    }
  } catch (e) {
    console.error("Editor poll error:", e);
  }
}

// =========================================================
// 7. Day / Night Theme Toggle (Default: Premium White Day Mode)
// =========================================================
function applyTheme(mode) {
  const htmlEl = document.documentElement;
  const icon = document.getElementById("theme-icon");
  const label = document.getElementById("theme-label");
  if (mode === "dark") {
    htmlEl.classList.add("dark");
    if (icon) icon.setAttribute("data-lucide", "sun");
    if (label) label.innerText = "Day";
  } else {
    htmlEl.classList.remove("dark");
    if (icon) icon.setAttribute("data-lucide", "moon");
    if (label) label.innerText = "Night";
  }
  lucide.createIcons();
}

function toggleThemeMode() {
  const isDark = document.documentElement.classList.contains("dark");
  const next = isDark ? "light" : "dark";
  localStorage.setItem("viralclip_theme", next);
  applyTheme(next);
}

// Initialize theme on load (default: 'light' = Premium White)
(function initTheme() {
  const saved = localStorage.getItem("viralclip_theme") || "light";
  applyTheme(saved);
})();

// ==========================================
// AI VIDEO STUDIO (Quiz & Story/Facts Mode)
// ==========================================
let currentAiGenMode = "quiz";
let aiGenPollTimer = null;

function setAiGenMode(mode) {
  currentAiGenMode = mode;
  const qBtn = document.getElementById("aigen-mode-quiz");
  const sBtn = document.getElementById("aigen-mode-story");
  const countWrap = document.getElementById("aigen-quiz-count-wrap");

  if (mode === "quiz") {
    if (qBtn) qBtn.className = "p-3.5 rounded-2xl border-2 border-indigo-600 bg-indigo-50 dark:bg-indigo-500/15 text-left transition";
    if (sBtn) sBtn.className = "p-3.5 rounded-2xl border border-slate-200 dark:border-zinc-800 studio-subcard text-left transition hover:border-rose-400";
    if (countWrap) countWrap.classList.remove("hidden");
  } else {
    if (sBtn) sBtn.className = "p-3.5 rounded-2xl border-2 border-rose-600 bg-rose-50 dark:bg-rose-500/15 text-left transition";
    if (qBtn) qBtn.className = "p-3.5 rounded-2xl border border-slate-200 dark:border-zinc-800 studio-subcard text-left transition hover:border-indigo-400";
    if (countWrap) countWrap.classList.add("hidden");
  }
}

async function findAiGenIdeas() {
  const btn = document.getElementById("btn-aigen-ideas");
  const niche = (document.getElementById("aigen-topic-input")?.value || "").trim();
  const language = document.getElementById("aigen-language")?.value || "hinglish";
  const box = document.getElementById("aigen-ideas-box");

  if (btn) {
    btn.disabled = true;
    btn.innerText = "Finding Ideas...";
  }
  try {
    const res = await fetch(API_BASE + "/api/ai-gen/ideas", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ niche, mode: currentAiGenMode, language })
    });
    const data = await res.json();
    if (!res.ok || !data.success) {
      alert("Idea Finder error: " + (data.detail || "Failed"));
      return;
    }
    if (box) {
      box.innerHTML = (data.ideas || []).map((idea, idx) => `
        <button type="button" onclick="pickAiGenIdea(${idx})" data-topic="${(idea.topic || '').replace(/"/g, '&quot;')}"
          class="aigen-idea-chip text-left p-3 rounded-xl studio-subcard hover:border-indigo-500 transition">
          <div class="text-xs font-bold text-slate-900 dark:text-white">${idea.title || idea.topic}</div>
          <div class="text-[11px] text-slate-500 dark:text-zinc-400 mt-0.5">${idea.hook || ""} · ${idea.why_viral || ""}</div>
        </button>
      `).join("");
      box.classList.remove("hidden");
    }
  } catch (e) {
    alert("Idea Finder network error: " + e);
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = `<i data-lucide="lightbulb" class="w-3.5 h-3.5"></i><span>Find Viral Ideas</span>`;
      lucide.createIcons();
    }
  }
}

function pickAiGenIdea(idx) {
  const chips = document.querySelectorAll(".aigen-idea-chip");
  const chosen = chips[idx];
  if (chosen) {
    const topicInput = document.getElementById("aigen-topic-input");
    if (topicInput) topicInput.value = chosen.getAttribute("data-topic") || "";
  }
}

async function previewAiGenScript() {
  const topic = (document.getElementById("aigen-topic-input")?.value || "").trim();
  if (!topic) {
    alert("Pehle koi topic likhein ya 'Find Viral Ideas' se ek idea select karein!");
    return;
  }
  const btn = document.getElementById("btn-aigen-script");
  const area = document.getElementById("aigen-script-json");
  const language = document.getElementById("aigen-language")?.value || "hinglish";
  const numItems = parseInt(document.getElementById("aigen-num-items")?.value || "4", 10);

  if (btn) {
    btn.disabled = true;
    btn.innerText = "Writing Script...";
  }
  try {
    const res = await fetch(API_BASE + "/api/ai-gen/script", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ topic, mode: currentAiGenMode, language, num_items: numItems })
    });
    const data = await res.json();
    if (!res.ok || !data.success) {
      alert("Script generation error: " + (data.detail || "Failed"));
      return;
    }
    if (area) {
      area.value = JSON.stringify(data.script, null, 2);
      area.classList.remove("hidden");
    }
  } catch (e) {
    alert("Script error: " + e);
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerText = "✍️ Write & Preview Script";
    }
  }
}

async function startAiGenRender(autoUpload = false) {
  const topic = (document.getElementById("aigen-topic-input")?.value || "").trim();
  const area = document.getElementById("aigen-script-json");
  let scriptObj = null;
  if (area && !area.classList.contains("hidden") && area.value.trim()) {
    try {
      scriptObj = JSON.parse(area.value);
    } catch (e) {
      alert("Script JSON valid nahi hai: " + e.message);
      return;
    }
  }
  if (!scriptObj && !topic) {
    alert("Kripya koi topic likhein ya pehle script preview generate karein!");
    return;
  }

  const language = document.getElementById("aigen-language")?.value || "hinglish";
  const voice = document.getElementById("aigen-voice")?.value || "hi-IN-MadhurNeural";
  const numItems = parseInt(document.getElementById("aigen-num-items")?.value || "4", 10);
  const kidsMode = document.getElementById("aigen-kids-mode")?.checked ?? true;

  const btnRender = document.getElementById("btn-aigen-render");
  const btnUpload = document.getElementById("btn-aigen-render-upload");
  const progBox = document.getElementById("aigen-progress-container");
  const resBox = document.getElementById("aigen-result-box");

  if (btnRender) btnRender.disabled = true;
  if (btnUpload) btnUpload.disabled = true;
  if (progBox) progBox.classList.remove("hidden");
  if (resBox) resBox.classList.add("hidden");

  try {
    const res = await fetch(API_BASE + "/api/ai-gen/render", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        topic,
        script: scriptObj,
        mode: currentAiGenMode,
        language,
        voice,
        num_items: numItems,
        kids_mode: kidsMode,
        auto_upload: autoUpload,
        privacy: "private"
      })
    });
    const data = await res.json();
    if (!res.ok) {
      alert("Render start failed: " + (data.detail || "Unknown error"));
      if (btnRender) btnRender.disabled = false;
      if (btnUpload) btnUpload.disabled = false;
      return;
    }
    if (aiGenPollTimer) clearInterval(aiGenPollTimer);
    aiGenPollTimer = setInterval(pollAiGenStatus, 1800);
  } catch (e) {
    alert("Network error: " + e);
    if (btnRender) btnRender.disabled = false;
    if (btnUpload) btnUpload.disabled = false;
  }
}

async function pollAiGenStatus() {
  try {
    const res = await fetch(API_BASE + "/api/ai-gen/status");
    const st = await res.json();
    const desc = document.getElementById("aigen-step-desc");
    const pct = document.getElementById("aigen-progress-pct");
    const bar = document.getElementById("aigen-progress-bar");
    const resBox = document.getElementById("aigen-result-box");
    const btnRender = document.getElementById("btn-aigen-render");
    const btnUpload = document.getElementById("btn-aigen-render-upload");

    if (desc) desc.innerText = st.message || "Rendering...";
    if (pct) pct.innerText = (st.progress || 0) + "%";
    if (bar) bar.style.width = (st.progress || 0) + "%";

    if (st.status === "completed") {
      clearInterval(aiGenPollTimer);
      if (btnRender) btnRender.disabled = false;
      if (btnUpload) btnUpload.disabled = false;
      const r = st.result || {};
      if (resBox) {
        resBox.innerHTML = `
          <div class="font-bold text-emerald-700 dark:text-emerald-300">✅ 100% Original 9:16 Short Ready: ${r.title || r.filename}</div>
          <div class="text-slate-600 dark:text-zinc-300">Duration: ${r.duration || 0}s · Saved to Gallery (AI Studio category)</div>
          ${r.youtube_url ? `<div>📺 Uploaded to YouTube: <a href="${r.youtube_url}" target="_blank" class="underline font-bold text-indigo-600 dark:text-indigo-400">${r.youtube_url}</a></div>` : ""}
        `;
        resBox.classList.remove("hidden");
      }
      if (typeof loadGallery === "function") loadGallery();
    } else if (st.status === "error") {
      clearInterval(aiGenPollTimer);
      if (btnRender) btnRender.disabled = false;
      if (btnUpload) btnUpload.disabled = false;
      alert("AI Video Studio Error: " + (st.error || st.message));
    }
  } catch (e) {
    console.warn("AI Gen status poll error:", e);
  }
}

// ==========================================
// AI GROWTH & SEO SYSTEMS
// ==========================================
let cachedSeoSites = [];
let lastSeoAuditData = null;
let lastGeneratedSeoBlog = null;
let lastSeoShortScript = null;

async function loadSeoSites() {
  try {
    const res = await fetch(API_BASE + "/api/seo/sites");
    const data = await res.json();
    cachedSeoSites = data.sites || [];
    const sel = document.getElementById("seo-site-select");
    if (sel) {
      sel.innerHTML = cachedSeoSites.map(s => `<option value="${s.id}">${s.name || s.url}</option>`).join("")
        + `<option value="__new__">+ New Custom Website</option>`;
      if (cachedSeoSites.length > 0) {
        sel.value = cachedSeoSites[0].id;
        onSeoSiteSelected();
      }
    }
  } catch (e) {
    console.warn("SEO sites load notice:", e);
  }
}

function onSeoSiteSelected() {
  const id = document.getElementById("seo-site-select")?.value;
  const site = cachedSeoSites.find(s => s.id === id);
  if (site) {
    document.getElementById("seo-site-url").value = site.url || "";
    document.getElementById("seo-site-niche").value = site.niche || "";
  } else if (id === "__new__") {
    document.getElementById("seo-site-url").value = "";
    document.getElementById("seo-site-niche").value = "";
  }
}

async function saveCurrentSeoSite() {
  const url = (document.getElementById("seo-site-url")?.value || "").trim();
  const niche = (document.getElementById("seo-site-niche")?.value || "").trim();
  if (!url) {
    alert("Kripya Website URL daalein!");
    return;
  }
  let hostname = url;
  try { hostname = new URL(url.startsWith("http") ? url : "https://" + url).hostname; } catch (e) {}
  const res = await fetch(API_BASE + "/api/seo/sites", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name: hostname, url, niche })
  });
  const data = await res.json();
  if (res.ok && data.success) {
    alert("✅ Website saved to sites_config.json!");
    await loadSeoSites();
  }
}

function pickSeoKeyword(kw) {
  const inp = document.getElementById("seo-target-keyword");
  if (inp) inp.value = kw;
}

async function rewriteWeakSeoPage(idx) {
  const wp = lastSeoAuditData?.crawl?.weak_pages?.[idx];
  if (!wp) return;
  const url = (document.getElementById("seo-site-url")?.value || "").trim();
  const niche = (document.getElementById("seo-site-niche")?.value || "").trim();
  const box = document.getElementById("seo-blog-result");
  const btn = document.getElementById("btn-seo-blog");
  if (btn) { btn.disabled = true; btn.innerText = "Upgrading Weak Page..."; }
  try {
    const res = await fetch(API_BASE + "/api/seo/rewrite-weak", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        weak_page: wp,
        url,
        niche,
        internal_links: lastSeoAuditData?.crawl?.internal_links || [url]
      })
    });
    const data = await res.json();
    if (!res.ok || !data.success) {
      alert("Upgrade error: " + (data.detail || "Failed"));
      return;
    }
    const art = data.article || {};
    lastGeneratedSeoBlog = art;
    if (box) {
      box.innerHTML = `
        <div class="studio-panel rounded-3xl p-6 space-y-4">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div>
              <span class="px-2 py-0.5 rounded bg-amber-500/20 text-amber-600 text-[10px] font-bold">UPGRADED WEAK PAGE</span>
              <h3 class="text-lg font-bold text-slate-900 dark:text-white mt-1">${art.title}</h3>
              <p class="text-xs text-slate-500 dark:text-zinc-400">Words: <b>${art.word_count || 0}</b> · Saved to workspace/seo_output/</p>
            </div>
            <button type="button" onclick="navigator.clipboard.writeText(lastGeneratedSeoBlog.faq_script_tag); alert('FAQ Schema copied!')"
              class="px-3 py-2 rounded-xl bg-indigo-600 text-white text-xs font-semibold">🧩 Copy FAQ Schema</button>
          </div>
          <div id="seo-blog-formatted" class="p-5 rounded-2xl bg-slate-50/70 dark:bg-[#09090B]/70 border border-slate-200 dark:border-zinc-800 max-h-[540px] overflow-y-auto space-y-3">
            ${renderMarkdownToHtml(art.article_markdown || "")}
          </div>
        </div>
      `;
      switchSeoOutputTab("blog");
    }
  } catch (e) {
    alert("Upgrade error:\n" + formatFetchError(e));
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = `<i data-lucide="file-text" class="w-4 h-4"></i><span>2. Generate 1500+ Word Blog &amp; FAQ</span>`;
      lucide.createIcons();
    }
  }
}

function switchSeoOutputTab(tab) {
  const empty = document.getElementById("seo-empty-state");
  const auditBox = document.getElementById("seo-audit-result");
  const blogBox = document.getElementById("seo-blog-result");
  const socialBox = document.getElementById("seo-social-result");
  if (empty) empty.classList.add("hidden");

  auditBox?.classList.add("hidden");
  blogBox?.classList.add("hidden");
  socialBox?.classList.add("hidden");

  const bAudit = document.getElementById("seo-tab-btn-audit");
  const bBlog = document.getElementById("seo-tab-btn-blog");
  const bSocial = document.getElementById("seo-tab-btn-social");
  const inactiveCls = "px-4 py-2 rounded-xl text-xs font-semibold text-slate-600 dark:text-zinc-300 hover:bg-slate-100 dark:hover:bg-zinc-800 transition";
  if (bAudit) bAudit.className = inactiveCls;
  if (bBlog) bBlog.className = inactiveCls;
  if (bSocial) bSocial.className = inactiveCls;

  if (tab === "blog") {
    blogBox?.classList.remove("hidden");
    if (bBlog) bBlog.className = "px-4 py-2 rounded-xl text-xs font-semibold bg-indigo-600 text-white transition";
  } else if (tab === "social") {
    socialBox?.classList.remove("hidden");
    if (bSocial) bSocial.className = "px-4 py-2 rounded-xl text-xs font-semibold bg-rose-600 text-white transition";
  } else {
    auditBox?.classList.remove("hidden");
    if (bAudit) bAudit.className = "px-4 py-2 rounded-xl text-xs font-semibold bg-cyan-600 text-white transition";
  }
}

function renderMarkdownToHtml(md) {
  if (!md) return "";
  const esc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  const inlineFmt = (s) => esc(s)
    .replace(/\*\*(.+?)\*\*/g, "<strong class='font-semibold text-slate-900 dark:text-white'>$1</strong>")
    .replace(/\*(.+?)\*/g, "<em>$1</em>")
    .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, "<a href='$2' target='_blank' class='text-indigo-600 dark:text-indigo-400 underline'>$1</a>");

  const lines = md.split(/\r?\n/);
  let html = "";
  let inList = false;
  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (!line) {
      if (inList) { html += "</ul>"; inList = false; }
      continue;
    }
    if (line.startsWith("### ")) {
      if (inList) { html += "</ul>"; inList = false; }
      html += `<h3 class="text-base font-bold text-indigo-600 dark:text-indigo-400 pt-3">${inlineFmt(line.slice(4))}</h3>`;
    } else if (line.startsWith("## ")) {
      if (inList) { html += "</ul>"; inList = false; }
      html += `<h2 class="text-lg font-bold text-slate-900 dark:text-white pt-4 border-b border-slate-200 dark:border-zinc-800 pb-1">${inlineFmt(line.slice(3))}</h2>`;
    } else if (line.startsWith("# ")) {
      if (inList) { html += "</ul>"; inList = false; }
      html += `<h1 class="text-xl font-extrabold text-slate-900 dark:text-white pb-2">${inlineFmt(line.slice(2))}</h1>`;
    } else if (/^[-*•]\s+/.test(line) || /^\d+\.\s+/.test(line)) {
      if (!inList) { html += `<ul class="list-disc pl-5 space-y-1.5 text-sm text-slate-700 dark:text-zinc-300">`; inList = true; }
      const itemTxt = line.replace(/^([-*•]|\d+\.)\s+/, "");
      html += `<li>${inlineFmt(itemTxt)}</li>`;
    } else {
      if (inList) { html += "</ul>"; inList = false; }
      html += `<p class="text-sm text-slate-700 dark:text-zinc-300 leading-relaxed">${inlineFmt(line)}</p>`;
    }
  }
  if (inList) html += "</ul>";
  return html;
}

function toggleBlogRawView() {
  const fmt = document.getElementById("seo-blog-formatted");
  const raw = document.getElementById("seo-blog-raw");
  const btn = document.getElementById("btn-toggle-blog-raw");
  if (!fmt || !raw) return;
  const showingRaw = !raw.classList.contains("hidden");
  if (showingRaw) {
    raw.classList.add("hidden");
    fmt.classList.remove("hidden");
    if (btn) btn.innerText = "📝 Raw Markdown";
  } else {
    fmt.classList.add("hidden");
    raw.classList.remove("hidden");
    if (btn) btn.innerText = "👁️ Formatted View";
  }
}

async function runSeoSiteAudit() {
  const url = (document.getElementById("seo-site-url")?.value || "").trim();
  const niche = (document.getElementById("seo-site-niche")?.value || "").trim();
  if (!url) { alert("Website URL daalein!"); return; }

  const btn = document.getElementById("btn-seo-audit");
  const box = document.getElementById("seo-audit-result");
  if (btn) { btn.disabled = true; btn.innerText = "Crawling & Auditing..."; }

  try {
    const res = await fetch(API_BASE + "/api/seo/audit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url, niche })
    });
    const data = await res.json();
    if (!res.ok || !data.success) {
      alert("SEO Audit error: " + (data.detail || "Failed"));
      return;
    }
    lastSeoAuditData = data;
    const a = data.analysis || {};
    const c = data.crawl || {};
    const kws = a.long_tail_keywords || [];
    if (kws.length > 0 && !document.getElementById("seo-target-keyword").value.trim()) {
      document.getElementById("seo-target-keyword").value = kws[0].keyword || "";
    }

    if (box) {
      const score = Math.max(0, Math.min(100, Number(a.seo_score || 70)));
      const scoreColor = score >= 80 ? "#10b981" : (score >= 60 ? "#f59e0b" : "#f43f5e");
      const scoreMood = score >= 80 ? "😊 Strong SEO Health!" : (score >= 60 ? "🙂 Good Base — Fix Red Alerts" : "😟 Needs Urgent SEO Boost");
      const radius = 40;
      const circumference = 2 * Math.PI * radius;
      const dashOffset = circumference - (score / 100) * circumference;

      const mainPage = (c.pages && c.pages[0]) || {};
      const wordCount = mainPage.word_count || 0;
      const wordPct = Math.min(100, Math.round((wordCount / 500) * 100));
      const techChecks = [c.has_robots_txt, c.has_sitemap_xml, mainPage.has_canonical, Boolean(mainPage.title)].filter(Boolean).length;
      const techPct = Math.round((techChecks / 4) * 100);
      const kwPct = Math.min(100, kws.length * 20);

      // Build Happy / Passed Checks list
      const goodItems = [];
      if (c.has_robots_txt) goodItems.push("robots.txt active — Search engines can crawl your site cleanly");
      if (c.has_sitemap_xml) goodItems.push("sitemap.xml detected — Ready for fast Google/Bing indexing");
      if (mainPage.title) goodItems.push(`Page Title found (${mainPage.title.slice(0, 45)}${mainPage.title.length > 45 ? "..." : ""})`);
      if (mainPage.meta_description) goodItems.push("Meta Description is present on homepage");
      if (mainPage.has_canonical) goodItems.push("Canonical tag configured cleanly");
      if ((c.pages_crawled || 0) >= 1) goodItems.push(`Site is live & reachable (${c.pages_crawled} page(s) crawled)`);

      box.innerHTML = `
        <div class="studio-panel rounded-3xl p-6 space-y-6">
          <!-- Top Hero Score Gauge + Summary -->
          <div class="flex flex-col md:flex-row md:items-center justify-between gap-5 pb-5 border-b border-slate-200 dark:border-zinc-800">
            <div class="space-y-2 flex-1">
              <div class="inline-flex items-center space-x-2 px-3 py-1 rounded-full bg-cyan-50 dark:bg-cyan-500/15 border border-cyan-200 dark:border-cyan-500/30 text-[11px] font-semibold text-cyan-700 dark:text-cyan-300">
                <span>🌐 ${a.detected_niche || niche}</span>
              </div>
              <h2 class="text-xl sm:text-2xl font-bold text-slate-900 dark:text-white">${c.domain || url} — Visual SEO Health</h2>
              <p class="text-sm text-slate-600 dark:text-zinc-300 leading-relaxed">${a.site_summary || ""}</p>
            </div>

            <!-- SVG Circular Score Gauge -->
            <div class="flex items-center space-x-4 p-4 rounded-2xl studio-subcard shrink-0">
              <div class="relative w-24 h-24 flex items-center justify-center">
                <svg class="w-24 h-24 -rotate-90" viewBox="0 0 100 100">
                  <circle cx="50" cy="50" r="${radius}" stroke="currentColor" stroke-width="9" fill="transparent" class="text-slate-200 dark:text-zinc-800" />
                  <circle cx="50" cy="50" r="${radius}" stroke="${scoreColor}" stroke-width="9" fill="transparent"
                    stroke-dasharray="${circumference}" stroke-dashoffset="${dashOffset}" stroke-linecap="round" />
                </svg>
                <div class="absolute inset-0 flex flex-col items-center justify-center">
                  <span class="text-xl font-black text-slate-900 dark:text-white">${score}</span>
                  <span class="text-[9px] font-bold text-slate-400 uppercase">/ 100</span>
                </div>
              </div>
              <div class="text-xs space-y-1">
                <div class="font-extrabold text-slate-900 dark:text-white">${scoreMood}</div>
                <div class="text-[11px] text-slate-500 dark:text-zinc-400">Pages Crawled: <b>${c.pages_crawled || 0}</b></div>
                <div class="text-[11px] text-slate-500 dark:text-zinc-400">Tech Score: <b>${techPct}%</b></div>
              </div>
            </div>
          </div>

          <!-- 4 Visual Graph Progress Bars -->
          <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
            <div class="p-3.5 rounded-2xl studio-subcard space-y-2">
              <div class="flex justify-between font-bold"><span class="text-slate-700 dark:text-zinc-200">Overall SEO</span><span style="color:${scoreColor}">${score}%</span></div>
              <div class="w-full h-2 rounded-full bg-slate-200 dark:bg-zinc-800 overflow-hidden"><div class="h-full rounded-full" style="width:${score}%;background:${scoreColor}"></div></div>
            </div>
            <div class="p-3.5 rounded-2xl studio-subcard space-y-2">
              <div class="flex justify-between font-bold"><span class="text-slate-700 dark:text-zinc-200">Tech Foundation</span><span class="text-emerald-500">${techPct}%</span></div>
              <div class="w-full h-2 rounded-full bg-slate-200 dark:bg-zinc-800 overflow-hidden"><div class="h-full rounded-full bg-emerald-500" style="width:${techPct}%"></div></div>
            </div>
            <div class="p-3.5 rounded-2xl studio-subcard space-y-2">
              <div class="flex justify-between font-bold"><span class="text-slate-700 dark:text-zinc-200">Page Copy (${wordCount}w)</span><span class="${wordPct >= 60 ? "text-emerald-500" : "text-rose-500"}">${wordPct}%</span></div>
              <div class="w-full h-2 rounded-full bg-slate-200 dark:bg-zinc-800 overflow-hidden"><div class="h-full rounded-full ${wordPct >= 60 ? "bg-emerald-500" : "bg-rose-500"}" style="width:${Math.max(8, wordPct)}%"></div></div>
            </div>
            <div class="p-3.5 rounded-2xl studio-subcard space-y-2">
              <div class="flex justify-between font-bold"><span class="text-slate-700 dark:text-zinc-200">Keyword Wins</span><span class="text-cyan-500">${kws.length} Found</span></div>
              <div class="w-full h-2 rounded-full bg-slate-200 dark:bg-zinc-800 overflow-hidden"><div class="h-full rounded-full bg-cyan-500" style="width:${kwPct}%"></div></div>
            </div>
          </div>

          <!-- Website Traffic & Top-Ranking Pages Overview -->
          ${data.traffic_report ? (() => {
            const tr = data.traffic_report;
            return `
            <div class="p-5 rounded-2xl studio-subcard space-y-3">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <h3 class="font-bold text-indigo-600 dark:text-indigo-400 text-base">📈 Website Traffic &amp; Top-Ranking Blueprint</h3>
                <span class="text-[11px] px-2.5 py-0.5 rounded-full bg-indigo-500/15 text-indigo-600 dark:text-indigo-300 font-semibold">${tr.data_source || "SEO Estimator"}</span>
              </div>
              <div class="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
                <div class="p-3 rounded-xl bg-white dark:bg-[#09090B] border border-slate-200 dark:border-zinc-800"><span class="text-slate-500">Total Clicks</span><div class="text-base font-bold text-slate-900 dark:text-white mt-0.5">${tr.total_clicks || "-"}</div></div>
                <div class="p-3 rounded-xl bg-white dark:bg-[#09090B] border border-slate-200 dark:border-zinc-800"><span class="text-slate-500">Impressions</span><div class="text-base font-bold text-slate-900 dark:text-white mt-0.5">${tr.impressions || "-"}</div></div>
                <div class="p-3 rounded-xl bg-white dark:bg-[#09090B] border border-slate-200 dark:border-zinc-800"><span class="text-slate-500">Average CTR</span><div class="text-base font-bold text-emerald-500 mt-0.5">${tr.avg_ctr || "-"}</div></div>
              </div>
              <p class="text-[12.5px] text-slate-700 dark:text-zinc-300"><b>Winning Blueprint:</b> ${tr.top_ranking_blueprint || ""}</p>
            </div>`;
          })() : ""}

          <!-- Green Happy Card (Good Things) + Red Alert Cards (Improvements) -->
          <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <!-- Green Happy Wins -->
            <div class="p-5 rounded-2xl bg-emerald-500/10 border border-emerald-500/30 space-y-3">
              <div class="flex items-center justify-between">
                <h3 class="font-bold text-emerald-700 dark:text-emerald-300 text-base flex items-center space-x-2">
                  <span>😊 What's Working Great!</span>
                </h3>
                <span class="px-2.5 py-0.5 rounded-full bg-emerald-500 text-white text-[11px] font-semibold">${goodItems.length} Passed</span>
              </div>
              <div class="space-y-2.5">
                ${goodItems.map(g => `
                  <div class="p-3 rounded-xl bg-white/80 dark:bg-[#09090B]/80 border border-emerald-500/20 flex items-start space-x-2.5">
                    <span class="text-emerald-500 font-bold">✅</span>
                    <p class="text-[13px] text-slate-800 dark:text-zinc-200 font-medium">${g}</p>
                  </div>
                `).join("")}
              </div>
            </div>

            <!-- Red Alert Fixes -->
            <div class="p-5 rounded-2xl bg-rose-500/10 border border-rose-500/30 space-y-3">
              <div class="flex items-center justify-between">
                <h3 class="font-bold text-rose-700 dark:text-rose-300 text-base flex items-center space-x-2">
                  <span>🚨 Red Alerts — Needs Improvement</span>
                </h3>
                <span class="px-2.5 py-0.5 rounded-full bg-rose-600 text-white text-[11px] font-semibold">${(a.critical_issues || []).length} Alerts</span>
              </div>
              <div class="space-y-3">
                ${(a.critical_issues || []).map(it => `
                  <div class="p-3.5 rounded-xl bg-white/85 dark:bg-[#09090B]/85 border-l-4 border-rose-500 space-y-1.5">
                    <div class="flex items-start justify-between gap-2">
                      <h4 class="text-[13px] font-semibold text-slate-900 dark:text-white">${it.issue}</h4>
                      <span class="px-2 py-0.5 rounded bg-rose-500/20 text-rose-600 dark:text-rose-400 text-[10px] font-bold shrink-0">${it.impact || "High"}</span>
                    </div>
                    <p class="text-[12.5px] text-emerald-700 dark:text-emerald-300"><b>💡 Fix:</b> ${it.fix}</p>
                  </div>
                `).join("")}
              </div>
            </div>
          </div>

          <!-- Keywords (Top 20) + People Also Ask -->
          <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div class="p-5 rounded-2xl studio-subcard space-y-3">
              <div class="flex items-center justify-between">
                <h3 class="font-bold text-cyan-600 dark:text-cyan-400 text-base">🎯 Top ${kws.length} High-Potential Keywords</h3>
                <span class="text-[11px] text-slate-500">Click any to Write Blog</span>
              </div>
              <div class="max-h-72 overflow-y-auto space-y-2 pr-1">
                ${kws.map((k, ki) => {
                  const isLow = (k.difficulty || "").toLowerCase().includes("low");
                  return `
                  <button type="button" onclick="pickSeoKeyword('${(k.keyword || "").replace(/'/g, "\\'")}'); generateSeoBlogAndFaq();"
                    class="w-full px-3.5 py-2.5 rounded-xl bg-white dark:bg-[#09090B] border border-slate-300 dark:border-zinc-700 hover:border-cyan-500 text-left transition flex items-center justify-between gap-2">
                    <div>
                      <div class="text-[13px] font-semibold text-slate-900 dark:text-white"><span class="text-cyan-500 mr-1">#${k.rank || ki + 1}</span>${k.keyword}</div>
                      <div class="text-[11px] mt-0.5 flex flex-wrap items-center gap-2">
                        <span class="${isLow ? "text-emerald-500" : "text-amber-500"} font-semibold">${isLow ? "🟢" : "🟡"} ${k.difficulty || "Low"}${k.kd_score ? ` (KD ${k.kd_score})` : ""}</span>
                        ${k.relevance_match ? `<span class="text-cyan-600 dark:text-cyan-400 font-semibold">· ${k.relevance_match}% Match</span>` : ""}
                        ${k.search_volume ? `<span class="text-slate-500">· ${k.search_volume}</span>` : ""}
                        ${k.trend_growth ? `<span class="text-indigo-500 font-semibold">· ${k.trend_growth}</span>` : ""}
                      </div>
                    </div>
                    <span class="px-2.5 py-1 rounded-lg bg-indigo-600 text-white text-[10px] font-semibold shrink-0">Write →</span>
                  </button>`;
                }).join("")}
              </div>
            </div>

            <div class="p-5 rounded-2xl studio-subcard space-y-3">
              <h3 class="font-bold text-indigo-600 dark:text-indigo-400 text-base">🛠️ Weak / Thin Existing Pages (${(c.weak_pages || []).length})</h3>
              <div class="max-h-72 overflow-y-auto space-y-2 pr-1">
                ${(c.weak_pages || []).length === 0 ? `<p class="text-sm text-emerald-600">✅ No weak pages detected!</p>` : (c.weak_pages || []).slice(0, 6).map((wp, wi) => `
                  <div class="p-3 rounded-xl bg-white/85 dark:bg-[#09090B]/85 border border-amber-500/30 space-y-1.5">
                    <div class="flex items-center justify-between gap-2">
                      <span class="text-xs font-bold text-slate-900 dark:text-white truncate">${wp.title || wp.url}</span>
                      <button type="button" onclick="rewriteWeakSeoPage(${wi})"
                        class="px-2.5 py-1 rounded-lg bg-amber-500 hover:bg-amber-400 text-white text-[10px] font-bold shrink-0">Upgrade 1500w →</button>
                    </div>
                    <p class="text-[11px] text-rose-500">${(wp.weakness_reasons || []).join(" · ")}</p>
                  </div>
                `).join("")}
              </div>
            </div>
          </div>

          <!-- Backlink & Off-Page Growth Targets -->
          ${(data.backlink_opportunities || a.backlink_opportunities || []).length > 0 ? `
          <div class="p-5 rounded-2xl studio-subcard space-y-3">
            <h3 class="font-bold text-emerald-600 dark:text-emerald-400 text-base">🔗 High-DA Backlink &amp; Outreach Opportunities</h3>
            <div class="grid grid-cols-1 md:grid-cols-2 gap-3">
              ${(data.backlink_opportunities || a.backlink_opportunities || []).map(bl => `
                <div class="p-3.5 rounded-xl bg-white dark:bg-[#09090B] border border-emerald-500/25 space-y-1">
                  <div class="flex items-center justify-between gap-2">
                    <h4 class="text-[13px] font-bold text-slate-900 dark:text-white">${bl.platform_or_site || ""}</h4>
                    <span class="px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 text-[10px] font-semibold">${bl.type || "Backlink"}</span>
                  </div>
                  <p class="text-[12px] text-slate-600 dark:text-zinc-400">${bl.why_valuable || ""}</p>
                  <p class="text-[12px] text-indigo-600 dark:text-indigo-300"><b>Pitch:</b> ${bl.outreach_pitch || ""}</p>
                </div>
              `).join("")}
            </div>
          </div>` : ""}

          <!-- Visual 7-Day Growth Timeline -->
          <div class="p-5 rounded-2xl studio-subcard space-y-3">
            <h3 class="font-bold text-indigo-600 dark:text-indigo-400 text-base">🚀 7-Day Step-by-Step Growth Roadmap</h3>
            <div class="grid grid-cols-1 md:grid-cols-3 gap-3">
              ${(a.growth_roadmap_7_days || []).map((d, di) => `
                <div class="p-4 rounded-xl bg-white dark:bg-[#09090B] border border-indigo-500/25 space-y-2">
                  <div class="inline-flex items-center px-2.5 py-0.5 rounded-full bg-indigo-600 text-white text-[11px] font-semibold">Phase ${di + 1}</div>
                  <p class="text-[13px] text-slate-800 dark:text-zinc-200 leading-relaxed">${d}</p>
                </div>
              `).join("")}
            </div>
          </div>
        </div>
      `;
      box.classList.remove("hidden");
      switchSeoOutputTab("audit");
    }
  } catch (e) {
    alert("SEO Audit error:\n" + formatFetchError(e));
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = `<i data-lucide="search-check" class="w-4 h-4"></i><span>1. Run Live SEO Audit</span>`;
      lucide.createIcons();
    }
  }
}

async function generateSeoBlogAndFaq() {
  const url = (document.getElementById("seo-site-url")?.value || "").trim();
  const niche = (document.getElementById("seo-site-niche")?.value || "").trim();
  const keyword = (document.getElementById("seo-target-keyword")?.value || "").trim() || niche;
  if (!url || !keyword) { alert("Website URL aur Keyword chahiye!"); return; }

  const btn = document.getElementById("btn-seo-blog");
  const box = document.getElementById("seo-blog-result");
  if (btn) { btn.disabled = true; btn.innerText = "Writing 1500+ Words..."; }

  try {
    const internalLinks = lastSeoAuditData?.crawl?.internal_links || [url];
    const res = await fetch(API_BASE + "/api/seo/generate-blog", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url, niche, keyword, internal_links: internalLinks })
    });
    const data = await res.json();
    if (!res.ok || !data.success) {
      alert("Blog generation error: " + (data.detail || "Failed"));
      return;
    }
    const art = data.article || {};
    lastGeneratedSeoBlog = art;
    if (box) {
      box.innerHTML = `
        <div class="studio-panel rounded-3xl p-6 space-y-4">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 class="text-lg font-bold text-slate-900 dark:text-white">${art.title || keyword}</h3>
              <p class="text-xs text-slate-500 dark:text-zinc-400">Slug: /blog/${art.slug} · Words: <b>${art.word_count || 0}</b> · Saved to workspace/seo_output/</p>
            </div>
            <div class="flex flex-wrap gap-2 text-xs">
              <button type="button" id="btn-toggle-blog-raw" onclick="toggleBlogRawView()"
                class="px-3 py-2 rounded-xl bg-slate-100 dark:bg-zinc-800 font-semibold text-slate-800 dark:text-zinc-100">📝 Raw Markdown</button>
              <button type="button" onclick="navigator.clipboard.writeText(lastGeneratedSeoBlog.article_markdown); alert('Markdown copied!')"
                class="px-3 py-2 rounded-xl bg-slate-100 dark:bg-zinc-800 font-semibold text-slate-800 dark:text-zinc-100">📋 Copy</button>
              <button type="button" onclick="navigator.clipboard.writeText(lastGeneratedSeoBlog.faq_script_tag); alert('FAQ JSON-LD copied!')"
                class="px-3 py-2 rounded-xl bg-indigo-600 text-white font-semibold">🧩 FAQ Schema</button>
              <button type="button" onclick="publishCurrentSeoBlog()"
                class="px-3 py-2 rounded-xl bg-emerald-600 text-white font-semibold">🚀 Publish &amp; IndexNow</button>
            </div>
          </div>
          <div class="p-3.5 rounded-2xl studio-subcard text-xs space-y-1">
            <p><b>Meta Title:</b> ${art.meta_title || ""}</p>
            <p><b>Meta Desc:</b> ${art.meta_description || ""}</p>
          </div>
          <div id="seo-blog-formatted" class="p-5 rounded-2xl bg-slate-50/70 dark:bg-[#09090B]/70 border border-slate-200 dark:border-zinc-800 max-h-[540px] overflow-y-auto space-y-3">
            ${renderMarkdownToHtml(art.article_markdown || "")}
          </div>
          <textarea id="seo-blog-raw" readonly rows="14" class="hidden w-full p-3.5 rounded-2xl bg-slate-50 dark:bg-[#09090B] border border-slate-300 dark:border-zinc-800 font-mono text-xs text-slate-800 dark:text-zinc-200">${(art.article_markdown || "").replace(/</g, "&lt;")}</textarea>
        </div>
      `;
      switchSeoOutputTab("blog");
    }
  } catch (e) {
    alert("Blog error:\n" + formatFetchError(e));
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = `<i data-lucide="file-text" class="w-4 h-4"></i><span>2. Generate 1500+ Word Blog &amp; FAQ</span>`;
      lucide.createIcons();
    }
  }
}

async function publishCurrentSeoBlog() {
  if (!lastGeneratedSeoBlog) return;
  const url = (document.getElementById("seo-site-url")?.value || "").trim();
  const choice = prompt(
    "Publish Method choose karein:\n1 = Local Export (workspace/seo_output/)\n2 = Custom Website Webhook URL (Next.js / API)\n3 = WordPress REST API (.env credentials)\n\nNumber likhein (1, 2, ya 3):",
    "1"
  );
  if (!choice) return;
  let method = "local";
  let webhookUrl = "";
  if (choice.trim() === "2") {
    method = "webhook";
    webhookUrl = prompt("Apni website ka Blog Publish Webhook / API URL daalein (e.g. https://spendjoy.fun/api/publish-blog):", "");
    if (!webhookUrl) return;
  } else if (choice.trim() === "3") {
    method = "wordpress";
  }

  const res = await fetch(API_BASE + "/api/seo/publish", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ article: lastGeneratedSeoBlog, url, method, webhook_url: webhookUrl })
  });
  const data = await res.json();
  if (res.ok && data.success) {
    alert(`✅ Published (${data.method})!\nURL: ${data.published_url}\n${data.indexnow_notice || "IndexNow pinged!"}`);
  } else {
    alert("Publish error: " + (data.detail || "Failed"));
  }
}

async function runSeoSocialAndCommunity() {
  const url = (document.getElementById("seo-site-url")?.value || "").trim();
  const niche = (document.getElementById("seo-site-niche")?.value || "").trim();
  const keyword = (document.getElementById("seo-target-keyword")?.value || "").trim() || niche;
  if (!url) { alert("Website URL daalein!"); return; }

  const btn = document.getElementById("btn-seo-social");
  const box = document.getElementById("seo-social-result");
  if (btn) { btn.disabled = true; btn.innerText = "Scouting & Drafting..."; }

  try {
    const res = await fetch(API_BASE + "/api/seo/social-kit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url,
        niche,
        title: lastGeneratedSeoBlog?.title || keyword,
        summary: lastGeneratedSeoBlog?.meta_description || lastSeoAuditData?.analysis?.site_summary || "",
        query: keyword
      })
    });
    const data = await res.json();
    if (!res.ok || !data.success) {
      alert("Social Kit error: " + (data.detail || "Failed"));
      return;
    }
    const sk = data.social_kit || {};
    const threads = data.reddit_threads || [];
    lastSeoShortScript = sk.short_video_script || null;

    if (box) {
      box.innerHTML = `
        <div class="studio-panel rounded-3xl p-6 space-y-5 text-xs">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <h3 class="text-base font-extrabold text-slate-900 dark:text-white">📣 Omnichannel Social Kit &amp; Live Reddit Community Scout</h3>
            ${lastSeoShortScript ? `
              <button type="button" onclick="sendSeoScriptToAiVideoStudio()"
                class="px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-500 text-white font-bold shadow-sm">
                🎬 Send Script to AI Video Studio →
              </button>
            ` : ""}
          </div>

          <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div class="p-4 rounded-2xl studio-subcard space-y-2">
              <div class="font-extrabold text-slate-900 dark:text-white">𝕏 Twitter Thread</div>
              ${(sk.x_thread || []).map(t => `<div class="p-2 rounded-xl bg-white dark:bg-[#09090B] border border-slate-200 dark:border-zinc-800">${t}</div>`).join("")}
            </div>
            <div class="p-4 rounded-2xl studio-subcard space-y-2">
              <div class="font-extrabold text-indigo-600 dark:text-indigo-400">💼 LinkedIn Post</div>
              <textarea readonly rows="8" class="w-full p-2.5 rounded-xl bg-white dark:bg-[#09090B] border border-slate-200 dark:border-zinc-800 text-slate-800 dark:text-zinc-200">${sk.linkedin_post || ""}</textarea>
            </div>
          </div>

          <div class="p-4 rounded-2xl studio-subcard space-y-3">
            <div class="font-extrabold text-orange-600 dark:text-orange-400">💬 Live Reddit Community Threads &amp; Helpful Reply Drafts (${threads.length} found)</div>
            ${threads.length === 0 ? `<div class="text-slate-500">No recent Reddit threads found for this exact keyword. Try a broader niche term!</div>` : threads.map((th, i) => `
              <div class="p-3 rounded-xl bg-white dark:bg-[#09090B] border border-slate-200 dark:border-zinc-800 space-y-1.5">
                <div class="flex items-center justify-between gap-2">
                  <a href="${th.url}" target="_blank" class="font-bold text-indigo-600 dark:text-indigo-400 hover:underline">${th.subreddit}: ${th.title}</a>
                  <span class="text-[10px] text-slate-500">⬆ ${th.score} · 💬 ${th.num_comments}</span>
                </div>
                <div class="text-slate-700 dark:text-zinc-300">${th.draft_reply || ""}</div>
              </div>
            `).join("")}
          </div>
        </div>
      `;
      box.classList.remove("hidden");
      switchSeoOutputTab("social");
    }
  } catch (e) {
    alert("Social/Community error:\n" + formatFetchError(e));
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = `<i data-lucide="share-2" class="w-4 h-4"></i><span>3. Social Kit &amp; Reddit Scout</span>`;
      lucide.createIcons();
    }
  }
}

function sendSeoScriptToAiVideoStudio() {
  if (!lastSeoShortScript) return;
  switchStudioTab("aigen");
  setAiGenMode("story");
  const area = document.getElementById("aigen-script-json");
  const topicInput = document.getElementById("aigen-topic-input");
  if (topicInput) topicInput.value = lastSeoShortScript.title || "";
  if (area) {
    area.value = JSON.stringify(lastSeoShortScript, null, 2);
    area.classList.remove("hidden");
  }
}

// ==========================================
// AI 3D CHARACTER & ELEMENT STUDIO (.GLB)
// ==========================================
let current3DModel = null;

async function generate3DModel() {
  const prompt = (document.getElementById("s3d-prompt")?.value || "").trim();
  const style = document.getElementById("s3d-style")?.value || "Stylized Character";
  const engine = document.getElementById("s3d-engine")?.value || "huggingface";
  const fileInput = document.getElementById("s3d-ref-image");
  const refFile = fileInput && fileInput.files && fileInput.files[0] ? fileInput.files[0] : null;

  if (!prompt && !refFile) {
    alert("Kripya 3D character ka prompt likhein ya reference image upload karein!");
    return;
  }
  const btn = document.getElementById("btn-s3d-generate");
  if (btn) { btn.disabled = true; btn.innerText = "⏳ Generating 2D Concept + 3D .GLB Mesh (may take 30-90s)..."; }
  try {
    const fd = new FormData();
    fd.append("prompt", prompt);
    fd.append("style", style);
    fd.append("engine", engine);
    if (refFile) fd.append("image", refFile);

    const res = await fetch(API_BASE + "/api/3d/generate", {
      method: "POST",
      body: fd
    });
    const data = await res.json();
    if (!res.ok || !data.success) {
      alert("3D Generation error: " + (data.detail || "Failed"));
      return;
    }
    if (data.model?.notice) {
      alert("ℹ️ Notice: " + data.model.notice);
    }
    show3DModelPreview(data.model);
    await load3DModelsGallery();
  } catch (e) {
    alert("3D Studio error:\n" + formatFetchError(e));
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = `<i data-lucide="sparkles" class="w-5 h-5"></i><span>Generate Interactive 3D .GLB Model</span>`;
      lucide.createIcons();
    }
  }
}

function show3DModelPreview(model) {
  if (!model) return;
  current3DModel = model;
  const fullUrl = API_BASE + model.model_url;
  const card = document.getElementById("s3d-viewer-card");
  const mv = document.getElementById("s3d-model-viewer");
  const titleEl = document.getElementById("s3d-model-title");
  const metaEl = document.getElementById("s3d-model-meta");
  const dlBtn = document.getElementById("s3d-download-btn");
  const conceptWrap = document.getElementById("s3d-concept-wrap");
  const conceptImg = document.getElementById("s3d-concept-img");
  const viewerWrap = document.getElementById("s3d-viewer-wrap");

  if (titleEl) titleEl.innerText = model.name || model.filename;
  if (metaEl) metaEl.innerText = `${model.style} · Engine: ${model.engine} · Size: ${model.size_kb} KB`;
  if (mv) mv.setAttribute("src", fullUrl);
  if (dlBtn) {
    dlBtn.setAttribute("href", fullUrl);
    dlBtn.setAttribute("download", model.filename);
  }
  if (model.concept_image_url && conceptWrap && conceptImg && viewerWrap) {
    conceptImg.setAttribute("src", API_BASE + model.concept_image_url);
    conceptWrap.classList.remove("hidden");
    viewerWrap.className = "lg:col-span-8 rounded-2xl overflow-hidden bg-gradient-to-b from-slate-900 to-zinc-950 border border-zinc-800 h-[420px]";
  } else if (conceptWrap && viewerWrap) {
    conceptWrap.classList.add("hidden");
    viewerWrap.className = "lg:col-span-12 rounded-2xl overflow-hidden bg-gradient-to-b from-slate-900 to-zinc-950 border border-zinc-800 h-[420px]";
  }
  if (card) card.classList.remove("hidden");
}

async function load3DModelsGallery() {
  const grid = document.getElementById("s3d-gallery-grid");
  if (!grid) return;
  try {
    const res = await fetch(API_BASE + "/api/3d/models");
    const data = await res.json();
    const models = data.models || [];
    if (models.length === 0) {
      grid.innerHTML = `<div class="col-span-full text-center text-slate-500 py-6">No 3D .GLB models generated yet. Try generating a Cartoon Chef or Cyber Robot above!</div>`;
      return;
    }
    grid.innerHTML = models.map((m, idx) => `
      <div class="p-4 rounded-2xl studio-subcard space-y-2.5">
        <div class="flex items-start justify-between gap-2">
          <div>
            <h4 class="font-bold text-slate-900 dark:text-white text-sm">${m.name || m.filename}</h4>
            <p class="text-[11px] text-slate-500 dark:text-zinc-400">${m.style} · ${m.size_kb} KB</p>
          </div>
          <button type="button" onclick="delete3DModel('${m.filename}')" class="text-rose-500 hover:underline text-[11px] font-semibold">Delete</button>
        </div>
        <div class="flex gap-2">
          <button type="button" onclick='show3DModelPreview(${JSON.stringify(m).replace(/'/g, "&#39;")})'
            class="flex-1 py-2 rounded-xl bg-violet-600 hover:bg-violet-500 text-white font-semibold">👁️ 360° View</button>
          <a href="${API_BASE + m.model_url}" download="${m.filename}"
            class="py-2 px-3 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white font-semibold">⬇️ .GLB</a>
        </div>
      </div>
    `).join("");
  } catch (e) {
    grid.innerHTML = `<div class="col-span-full text-rose-500 text-xs">Could not load 3D gallery (ensure backend :8000 is running).</div>`;
  }
}

async function delete3DModel(filename) {
  if (!confirm(`Delete ${filename}?`)) return;
  await fetch(API_BASE + `/api/3d/models/${encodeURIComponent(filename)}`, { method: "DELETE" });
  load3DModelsGallery();
}

function copy3DEmbedCode() {
  if (!current3DModel) return;
  const code = `<script type="module" src="https://ajax.googleapis.com/ajax/libs/model-viewer/3.5.0/model-viewer.min.js"><\/script>\n<model-viewer src="${current3DModel.filename}" alt="${current3DModel.name}" auto-rotate camera-controls style="width:100%;height:400px;"></model-viewer>`;
  navigator.clipboard.writeText(code).then(() => alert("✅ 3D Web Embed Code copied! Download the .GLB file and place it next to your HTML."));
}
