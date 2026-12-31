/* ==========================================================================
   klip v2 — Frontend Application Logic
   - Multi-provider FastAPI backend integration + /api/proxy streaming progress
   - Official monochrome SVG logos, 8 default -> 20 expandable grid
   - Skeleton loading with dynamic status text + specific error retry UI
   - PWA Service Worker, beforeinstallprompt, iOS Safari guide, APK config,
     Web Share Target (?url=&text=&title=) auto-extraction
   ========================================================================== */

(function () {
  "use strict";

  const FALLBACK_PLATFORMS = [
    { id: "tiktok", name: "TikTok", category: "Sosial", badge: "Tanpa WM", hint: "https://www.tiktok.com/@user/video/..." },
    { id: "instagram", name: "Instagram", category: "Sosial", badge: "Reels · Slide", hint: "https://www.instagram.com/reel/..." },
    { id: "youtube", name: "YouTube", category: "Video", badge: "4K · Audio", hint: "https://www.youtube.com/watch?v=..." },
    { id: "x", name: "X / Twitter", category: "Sosial", badge: "Video · GIF", hint: "https://x.com/user/status/..." },
    { id: "facebook", name: "Facebook", category: "Sosial", badge: "Reels · Watch", hint: "https://www.facebook.com/reel/..." },
    { id: "threads", name: "Threads", category: "Sosial", badge: "Video · Foto", hint: "https://www.threads.net/@user/post/..." },
    { id: "pinterest", name: "Pinterest", category: "Visual", badge: "Pin HD", hint: "https://www.pinterest.com/pin/..." },
    { id: "soundcloud", name: "SoundCloud", category: "Audio", badge: "MP3 · Cover", hint: "https://soundcloud.com/artist/track" },
  ];

  const PRIMARY_PLATFORM_IDS = [
    "tiktok", "instagram", "youtube", "x", "facebook", "threads", "pinterest", "soundcloud",
  ];

  const DETECT_RULES = [
    { id: "tiktok", name: "TikTok", re: /(?:^|\/|\.)(?:vt\.|vm\.|t\.)?tiktok\.com\//i },
    { id: "instagram", name: "Instagram", re: /(?:^|\/|\.)instagram\.com\/|instagr\.am\//i },
    { id: "youtube", name: "YouTube", re: /(?:^|\/|\.)(?:music\.)?youtube\.com\/|youtu\.be\//i },
    { id: "x", name: "X", re: /(?:^|\/|\.)(?:x|twitter|fxtwitter|vxtwitter|fixupx)\.com\/|(?:^|\/|\.)t\.co\//i },
    { id: "facebook", name: "Facebook", re: /(?:^|\/|\.)(?:facebook|fb)\.com\/|fb\.watch\//i },
    { id: "threads", name: "Threads", re: /(?:^|\/|\.)threads\.(?:net|com)\//i },
    { id: "pinterest", name: "Pinterest", re: /(?:^|\/|\.)pinterest\.[a-z.]+\/|pin\.it\//i },
    { id: "reddit", name: "Reddit", re: /(?:^|\/|\.)(?:reddit\.com|v\.redd\.it|redd\.it)\//i },
    { id: "soundcloud", name: "SoundCloud", re: /(?:^|\/|\.)soundcloud\.com\//i },
    { id: "vimeo", name: "Vimeo", re: /(?:^|\/|\.)vimeo\.com\//i },
    { id: "bilibili", name: "Bilibili", re: /(?:^|\/|\.)(?:bilibili\.(?:com|tv)|b23\.tv)\//i },
    { id: "twitch", name: "Twitch", re: /(?:^|\/|\.)twitch\.tv\//i },
    { id: "dailymotion", name: "Dailymotion", re: /(?:^|\/|\.)(?:dailymotion\.com|dai\.ly)\//i },
    { id: "bluesky", name: "Bluesky", re: /(?:^|\/|\.)bsky\.app\//i },
    { id: "linkedin", name: "LinkedIn", re: /(?:^|\/|\.)linkedin\.com\//i },
    { id: "douyin", name: "Douyin", re: /(?:^|\/|\.)douyin\.com\//i },
    { id: "capcut", name: "CapCut", re: /(?:^|\/|\.)capcut\.com\//i },
    { id: "kick", name: "Kick", re: /(?:^|\/|\.)kick\.com\//i },
    { id: "tumblr", name: "Tumblr", re: /(?:^|\/|\.)tumblr\.com\//i },
    { id: "streamable", name: "Streamable", re: /(?:^|\/|\.)streamable\.com\//i },
  ];

  // Configurable fallback APK URL (overridden dynamically by /api/config env NEXT_PUBLIC_APK_URL)
  const APK_FALLBACK_URL = "/downloads/klip-latest.apk";

  const state = {
    mode: "video",
    noWm: true,
    platforms: FALLBACK_PLATFORMS,
    showAllPlatforms: false,
    currentMedia: null,
    lastAttemptUrl: "",
    activeEventSource: null,
    loadingTimer: null,
    toastTimer: null,
    history: [],
    lensCtrl: null,
    deferredInstallPrompt: null,
    apkConfig: {
      apk_url: APK_FALLBACK_URL,
      apk_version: "v2.0.0",
      apk_size: "~4.2 MB",
      apk_available: false,
    },
  };

  const $ = (id) => document.getElementById(id);

  function logoInfo(platformId) {
    const map = window.KLIP_LOGOS || {};
    return map[platformId] || map.generic || { glow: "145, 200, 240", svg: "" };
  }

  function formatBytes(bytes) {
    if (!bytes || bytes <= 0) return "0 B";
    const units = ["B", "KB", "MB", "GB"];
    const i = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
    const val = bytes / Math.pow(1024, i);
    return `${i >= 2 ? val.toFixed(1) : Math.round(val)} ${units[i]}`;
  }

  function proxyImg(url) {
    if (!url) return "";
    if (url.startsWith("/") || url.startsWith("data:")) return url;
    return `/api/proxy-image?url=${encodeURIComponent(url)}`;
  }

  function showToast(msg) {
    clearTimeout(state.toastTimer);
    $("toast-text").textContent = msg;
    $("toast-bar").hidden = false;
    state.toastTimer = setTimeout(() => { $("toast-bar").hidden = true; }, 4200);
  }
  function hideToast() {
    clearTimeout(state.toastTimer);
    $("toast-bar").hidden = true;
  }

  /* ---- Standalone PWA detection ---- */
  function isStandaloneMode() {
    return (
      (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches) ||
      window.navigator.standalone === true
    );
  }

  function isIosDevice() {
    return /iphone|ipad|ipod/i.test(navigator.userAgent || "") && !window.MSStream;
  }

  /* ---- History ---- */
  function loadHistory() {
    try {
      const parsed = JSON.parse(localStorage.getItem("klip_history") || "[]");
      state.history = Array.isArray(parsed) ? parsed.slice(0, 30) : [];
    } catch (_) {
      state.history = [];
    }
    renderHistory();
  }

  function saveHistory(media) {
    if (!media?.url) return;
    state.history = [
      {
        url: media.url,
        title: media.title || media.url,
        platform: media.platform?.name || "Media",
        thumbnail: media.thumbnail || "",
        at: new Date().toLocaleTimeString("id-ID", { hour: "2-digit", minute: "2-digit" }),
      },
      ...state.history.filter((x) => x.url !== media.url),
    ].slice(0, 24);
    try { localStorage.setItem("klip_history", JSON.stringify(state.history)); } catch (_) {}
    renderHistory();
  }

  function renderHistory() {
    const list = $("history-list");
    const badge = $("history-count");
    if (state.history.length > 0) {
      badge.hidden = false;
      badge.textContent = String(state.history.length);
    } else {
      badge.hidden = true;
    }

    list.innerHTML = "";
    if (!state.history.length) {
      const p = document.createElement("p");
      p.className = "history-empty";
      p.textContent = "Belum ada riwayat pada sesi ini.";
      list.appendChild(p);
      return;
    }

    state.history.forEach((item) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "history-item";
      const img = document.createElement("img");
      img.alt = "";
      img.src = item.thumbnail ? proxyImg(item.thumbnail) : "/assets/thumb_bali.jpg";
      img.onerror = () => { img.src = "/assets/thumb_bali.jpg"; };
      const wrap = document.createElement("div");
      wrap.style.minWidth = "0";
      const t = document.createElement("div");
      t.className = "history-item-title";
      t.textContent = item.title;
      const m = document.createElement("div");
      m.className = "history-item-meta mono";
      m.textContent = `${item.platform} · ${item.at}`;
      wrap.append(t, m);
      btn.append(img, wrap);
      btn.addEventListener("click", () => {
        closeHistory();
        switchMode("video", true);
        $("url-input").value = item.url;
        updateDetector(item.url);
        inspectSingle(item.url);
      });
      list.appendChild(btn);
    });
  }

  /* ---- Live Platform Detector (Official Monochrome SVG Logos) ---- */
  function detectLocal(raw) {
    const s = (raw || "").trim();
    if (!s) return null;
    for (const rule of DETECT_RULES) {
      if (rule.re.test(s)) return rule;
    }
    if (/\.(mp4|webm|mov|mp3|m4a|wav|flac|jpg|jpeg|png|webp|gif)(\?|$)/i.test(s)) {
      return { id: "direct", name: "Langsung" };
    }
    if (/^https?:\/\//i.test(s) || /\.[a-z]{2,}\//i.test(s)) {
      return { id: "generic", name: "Web" };
    }
    return null;
  }

  function updateDetector(raw, forcedPlatform = null) {
    const detector = $("detector");
    const name = $("detector-name");
    const glyph = $("detector-glyph");
    $("btn-clear").hidden = !(raw || "").trim();

    const found = forcedPlatform || detectLocal(raw);
    if (found) {
      detector.classList.add("is-detected");
      name.textContent = found.name;
      glyph.innerHTML = logoInfo(found.id).svg;
    } else {
      detector.classList.remove("is-detected");
      name.textContent = "Auto";
      glyph.innerHTML = logoInfo("generic").svg;
    }
  }

  /* ---- Mode Switch ---- */
  function switchMode(mode, syncLens = false) {
    state.mode = mode;
    if (syncLens && state.lensCtrl) state.lensCtrl.setMode(mode, false);

    const isBatch = mode === "batch";
    $("downloader-form").classList.toggle("is-batch", isBatch);
    $("dock-single").hidden = isBatch;
    $("dock-batch").hidden = !isBatch;
    $("quality-wrap").hidden = mode === "audio" || mode === "photo";
    $("chip-nowm").hidden = mode === "audio";

    if (state.currentMedia && !isBatch) {
      renderResultSections(state.currentMedia);
    }
  }

  /* ---- Skeleton Loading & Specific Error UI ---- */
  const LOADING_MESSAGES = [
    "Mendeteksi tautan...",
    "Mengambil media...",
    "Menyiapkan kualitas terbaik...",
  ];

  function showLoading() {
    $("result-card").hidden = true;
    $("batch-card").hidden = true;
    $("error-card").hidden = true;
    $("loading-card").hidden = false;
    let idx = 0;
    $("loading-text").textContent = LOADING_MESSAGES[0];
    clearInterval(state.loadingTimer);
    state.loadingTimer = setInterval(() => {
      idx = (idx + 1) % LOADING_MESSAGES.length;
      $("loading-text").textContent = LOADING_MESSAGES[idx];
    }, 1150);
  }

  function hideLoading() {
    clearInterval(state.loadingTimer);
    $("loading-card").hidden = true;
  }

  function showError(message, statusCode = 0) {
    hideLoading();
    $("result-card").hidden = true;
    $("batch-card").hidden = true;

    let title = "Gagal mengambil media";
    const low = (message || "").toLowerCase();
    if (statusCode === 403 || low.includes("privat") || low.includes("login")) {
      title = "Akun bersifat privat";
    } else if (statusCode === 400 || low.includes("tidak valid") || low.includes("kosong")) {
      title = "Tautan tidak valid";
    } else if (statusCode === 503 || statusCode === 504 || low.includes("sibuk") || low.includes("timeout")) {
      title = "Server sumber sedang sibuk";
    }

    $("error-title").textContent = title;
    $("error-desc").textContent = message || "Pastikan tautan mengarah ke konten publik lalu coba lagi.";
    $("error-card").hidden = false;
  }

  function setBusy(busy, batch = false) {
    const btn = batch ? $("btn-batch-fetch") : $("btn-fetch");
    btn.disabled = busy;
    btn.querySelector(".submit-spinner").hidden = !busy;
    btn.querySelector(".submit-text").textContent = busy
      ? (batch ? "Memeriksa…" : "Mencari…")
      : (batch ? "Cek Semua" : "Ambil");
  }

  /* ---- Inspect Single URL ---- */
  async function inspectSingle(rawUrl) {
    const url = (rawUrl || "").trim();
    if (!url) {
      showError("Tempel tautan TikTok, Instagram, YouTube, X, atau situs lain terlebih dahulu.", 400);
      $("url-input").focus();
      return;
    }
    state.lastAttemptUrl = url;
    hideToast();
    closeSSE();
    setBusy(true, false);
    showLoading();

    try {
      const resp = await fetch("/api/inspect", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        showError(data.detail || "Gagal memeriksa tautan.", resp.status);
        return;
      }
      hideLoading();
      state.currentMedia = data;
      renderResultCard(data);
      saveHistory(data);
    } catch (_) {
      showError("Tidak dapat terhubung ke server API. Periksa koneksi internetmu.", 503);
    } finally {
      setBusy(false, false);
    }
  }

  function renderResultCard(media) {
    $("batch-card").hidden = true;
    $("error-card").hidden = true;
    const card = $("result-card");
    card.hidden = false;

    const img = $("res-thumb");
    img.src = media.thumbnail ? proxyImg(media.thumbnail) : "/assets/thumb_vinyl.jpg";
    img.onerror = () => { img.src = "/assets/thumb_bali.jpg"; };

    $("res-duration").textContent = media.duration_label || "—";
    $("res-platform").textContent = media.platform?.name || "Media";
    $("res-provider").textContent = media.provider ? `via ${media.provider.split(":")[0]}` : (media.upload_date || "");
    $("res-title").textContent = media.title || "Media tanpa judul";
    $("res-author").textContent = media.author || "";

    $("sub-toggle-wrap").hidden = !(media.subtitles || []).length;
    $("chk-subs").checked = false;
    $("progress-slab").hidden = true;
    $("prog-save-link").hidden = true;

    renderResultSections(media);
    card.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  function renderResultSections(media) {
    const hasVideos = Boolean(media.video_formats?.length);
    const hasAudios = Boolean(media.audio_formats?.length);
    const hasImages = Boolean(media.direct_images?.length);

    let showAudio = state.mode === "audio" || (media.media_kind === "audio" && !hasVideos);
    let showPhoto = state.mode === "photo" || (hasImages && !hasVideos && !showAudio);

    if (showPhoto && !hasImages && !media.thumbnail) showPhoto = false;
    if (showAudio && !hasAudios && hasVideos) showAudio = false;

    $("res-video-section").hidden = showAudio || showPhoto || !hasVideos;
    $("res-audio-section").hidden = !showAudio || !hasAudios;
    $("res-photo-section").hidden = !showPhoto;

    // Video formats
    const vList = $("video-format-list");
    vList.innerHTML = "";
    const prefQ = $("quick-quality").value;
    (media.video_formats || []).forEach((fmt) => {
      const row = document.createElement("div");
      row.className = "format-row";

      const main = document.createElement("div");
      const title = document.createElement("div");
      title.className = "fmt-title";
      title.textContent = fmt.resolution;
      if (prefQ !== "best" && String(fmt.height) === prefQ) {
        const b = document.createElement("span");
        b.className = "fmt-badge";
        b.textContent = "Pilihan";
        title.appendChild(b);
      }
      (fmt.tags || []).forEach((tg) => {
        const b = document.createElement("span");
        b.className = "fmt-badge";
        b.textContent = tg;
        title.appendChild(b);
      });
      const meta = document.createElement("div");
      meta.className = "fmt-meta mono";
      meta.textContent = `${(fmt.ext || "mp4").toUpperCase()} · ${fmt.codec || "H.264"}${fmt.fps ? ` · ${fmt.fps}fps` : ""}`;
      main.append(title, meta);

      const sz = document.createElement("div");
      sz.className = "fmt-size mono";
      sz.textContent = fmt.size_label || "Auto";

      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "fmt-dl-btn";
      btn.textContent = "Unduh";
      btn.addEventListener("click", () => {
        const fname = `${(media.title || "klip").slice(0, 60)}.${fmt.ext || "mp4"}`;
        if (fmt.proxy_url && !$("chk-subs").checked) {
          streamDownload(fmt.proxy_url, fname, fmt.direct_url);
        } else if (fmt.direct_url && (media.serverless || !media.ffmpeg_available)) {
          streamDownload(fmt.direct_url, fname, fmt.direct_url, true);
        } else {
          startJobDownload({
            url: media.url,
            mode: "video",
            format_id: fmt.id,
            include_subs: $("chk-subs").checked,
            sub_lang: media.subtitles?.[0]?.lang || null,
          });
        }
      });
      row.append(main, sz, btn);
      vList.appendChild(row);
    });

    // Audio formats
    const aList = $("audio-format-list");
    aList.innerHTML = "";
    (media.audio_formats || []).forEach((preset) => {
      const row = document.createElement("div");
      row.className = "format-row";
      const main = document.createElement("div");
      const title = document.createElement("div");
      title.className = "fmt-title";
      title.textContent = preset.label;
      const meta = document.createElement("div");
      meta.className = "fmt-meta";
      meta.textContent = preset.note;
      main.append(title, meta);

      const sz = document.createElement("div");
      sz.className = "fmt-size mono";
      sz.textContent = preset.size_label || preset.ext.toUpperCase();

      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "fmt-dl-btn";
      btn.textContent = "Unduh";
      btn.addEventListener("click", () => {
        const fname = `${(media.title || "klip").slice(0, 60)}.${preset.ext || "mp3"}`;
        if (preset.proxy_url) {
          streamDownload(preset.proxy_url, fname, preset.direct_url);
        } else if (preset.direct_url && (media.serverless || !media.ffmpeg_available)) {
          streamDownload(preset.direct_url, fname, preset.direct_url, true);
        } else {
          startJobDownload({ url: media.url, mode: "audio", audio_preset: preset.id });
        }
      });
      row.append(main, sz, btn);
      aList.appendChild(row);
    });

    // Photo / Carousel Grid
    const grid = $("carousel-grid");
    grid.innerHTML = "";
    const imgs = hasImages ? media.direct_images : (media.thumbnail ? [media.thumbnail] : []);
    $("photo-count-label").textContent = imgs.length > 1 ? `${imgs.length} Foto / Slide` : "Gambar HD";
    const allBtn = $("btn-dl-all-photos");
    allBtn.hidden = imgs.length <= 1;
    allBtn.onclick = () => {
      imgs.forEach((src, i) => {
        setTimeout(() => {
          const a = document.createElement("a");
          a.href = `/api/thumbnail?url=${encodeURIComponent(src)}&title=${encodeURIComponent(`${media.title || "klip_foto"}_${i + 1}`)}`;
          a.download = "";
          document.body.appendChild(a);
          a.click();
          a.remove();
        }, i * 380);
      });
      showToast(`Menyimpan ${imgs.length} foto slide...`);
    };

    imgs.forEach((src, i) => {
      const cell = document.createElement("div");
      cell.className = "carousel-item";
      const im = document.createElement("img");
      im.src = proxyImg(src);
      im.alt = `Slide ${i + 1}`;
      im.onerror = () => { im.src = "/assets/thumb_coffee.jpg"; };
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = `Simpan ${imgs.length > 1 ? i + 1 : ""}`.trim();
      b.addEventListener("click", () => {
        window.location.href = `/api/thumbnail?url=${encodeURIComponent(src)}&title=${encodeURIComponent(`${media.title || "klip_foto"}_${i + 1}`)}`;
      });
      cell.append(im, b);
      grid.appendChild(cell);
    });
  }

  /* ---- Streaming Proxy Download with Live Progress ---- */
  async function streamDownload(url, filename, fallbackDirectUrl = null, forceDirect = false) {
    hideToast();
    closeSSE();

    if (forceDirect) {
      openDirectTab(url, filename);
      return;
    }

    $("progress-slab").hidden = false;
    $("prog-save-link").hidden = true;
    $("prog-stage").textContent = "Menghubungkan ke server media...";
    $("prog-pct").textContent = "0%";
    $("prog-fill").style.width = "3%";
    $("prog-bytes").textContent = "0 B";
    $("prog-speed").textContent = "—";

    const t0 = performance.now();
    try {
      const resp = await fetch(url);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      if (!resp.body) throw new Error("Streaming tidak didukung browser ini");

      const total = parseInt(resp.headers.get("content-length") || "0", 10);
      const reader = resp.body.getReader();
      const chunks = [];
      let received = 0;

      $("prog-stage").textContent = "Mengunduh media...";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        chunks.push(value);
        received += value.byteLength;
        const elapsed = Math.max(0.05, (performance.now() - t0) / 1000);
        const speed = received / elapsed;
        $("prog-bytes").textContent = total ? `${formatBytes(received)} / ${formatBytes(total)}` : formatBytes(received);
        $("prog-speed").textContent = `${formatBytes(speed)}/d`;
        if (total > 0) {
          const pct = Math.min(99, Math.round((received / total) * 100));
          $("prog-pct").textContent = `${pct}%`;
          $("prog-fill").style.width = `${pct}%`;
        } else {
          const pseudo = Math.min(92, Math.round((received / (1024 * 1024)) * 12));
          $("prog-pct").textContent = "...";
          $("prog-fill").style.width = `${Math.max(8, pseudo)}%`;
        }
      }

      const blob = new Blob(chunks, { type: resp.headers.get("content-type") || "application/octet-stream" });
      const blobUrl = URL.createObjectURL(blob);
      $("prog-stage").textContent = "Selesai disimpan!";
      $("prog-pct").textContent = "100%";
      $("prog-fill").style.width = "100%";

      const link = $("prog-save-link");
      link.href = blobUrl;
      link.download = filename;
      link.hidden = false;

      const a = document.createElement("a");
      a.href = blobUrl;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
    } catch (_) {
      // Seamless fallback to direct CDN link if proxy rejected or exceeded serverless body limit
      if (fallbackDirectUrl) {
        $("prog-stage").textContent = "Dialihkan ke stream langsung...";
        $("prog-fill").style.width = "100%";
        openDirectTab(fallbackDirectUrl, filename);
      } else {
        $("prog-stage").textContent = "Gagal mengunduh media.";
        showToast("Unduhan terhenti. Coba lagi atau gunakan tombol Coba Lagi.");
      }
    }
  }

  function openDirectTab(url, filename) {
    const a = document.createElement("a");
    a.href = url;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    if (filename) a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    showToast("Membuka tautan unduhan langsung. Jika terbuka di tab baru, pilih Simpan/Download.");
  }

  /* ---- Local SSE Job Download (when ffmpeg merge/subtitles enabled) ---- */
  function closeSSE() {
    if (state.activeEventSource) {
      state.activeEventSource.close();
      state.activeEventSource = null;
    }
  }

  async function startJobDownload(payload) {
    hideToast();
    closeSSE();
    $("progress-slab").hidden = false;
    $("prog-save-link").hidden = true;
    $("prog-stage").textContent = "Menyiapkan...";
    $("prog-pct").textContent = "0%";
    $("prog-fill").style.width = "2%";
    $("prog-bytes").textContent = "0 B";
    $("prog-speed").textContent = "—";

    try {
      const resp = await fetch("/api/download", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const job = await resp.json();
      if (!resp.ok) throw new Error(job.detail || "Gagal memulai unduhan.");

      const es = new EventSource(`/api/jobs/${job.id}/events`);
      state.activeEventSource = es;
      es.onmessage = (ev) => {
        const d = JSON.parse(ev.data);
        $("prog-stage").textContent = d.stage_label || d.status;
        $("prog-pct").textContent = `${d.percent}%`;
        $("prog-fill").style.width = `${Math.max(2, d.percent)}%`;
        $("prog-bytes").textContent = d.total_label && d.total_label !== "—" ? `${d.downloaded_label} / ${d.total_label}` : d.downloaded_label;
        $("prog-speed").textContent = d.speed_label || "—";

        if (d.status === "done" && d.download_url) {
          closeSSE();
          $("prog-fill").style.width = "100%";
          const link = $("prog-save-link");
          link.href = d.download_url;
          link.download = d.filename || "klip_media";
          link.hidden = false;
          const a = document.createElement("a");
          a.href = d.download_url;
          a.download = d.filename || "klip_media";
          document.body.appendChild(a);
          a.click();
          a.remove();
        } else if (d.status === "error") {
          closeSSE();
          showToast(d.error || "Unduhan gagal.");
        }
      };
      es.onerror = closeSSE;
    } catch (err) {
      showToast(err.message || "Gagal memproses unduhan.");
    }
  }

  /* ---- Batch Mode (max 5 URLs) ---- */
  function parseLines(text) {
    return (text || "").split(/\r?\n/).map((s) => s.trim()).filter(Boolean).slice(0, 5);
  }

  async function inspectBatch() {
    const rawCount = (String($("batch-input").value || "")).split(/\r?\n/).map((s) => s.trim()).filter(Boolean).length;
    const urls = parseLines($("batch-input").value);
    if (!urls.length) {
      showToast("Tempel minimal satu tautan di antrean.");
      return;
    }
    if (rawCount > 5) {
      showToast("Maksimal 5 tautan per batch agar stabil — memproses 5 tautan pertama.");
    }
    hideToast();
    setBusy(true, true);
    showLoading();
    try {
      const resp = await fetch("/api/batch", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ urls }),
      });
      const json = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        showError(json.detail || "Gagal memeriksa antrean.", resp.status);
        return;
      }
      hideLoading();
      $("result-card").hidden = true;
      $("batch-card").hidden = false;
      const list = $("batch-res-list");
      list.innerHTML = "";
      (json.results || []).forEach((item) => {
        const row = document.createElement("div");
        row.className = "batch-row";
        const img = document.createElement("img");
        img.className = "batch-thumb";
        img.alt = "";
        img.src = item.ok && item.data.thumbnail ? proxyImg(item.data.thumbnail) : "/assets/thumb_bali.jpg";
        img.onerror = () => { img.src = "/assets/thumb_bali.jpg"; };
        const info = document.createElement("div");
        info.style.minWidth = "0";
        const t = document.createElement("div");
        t.className = "batch-row-title";
        t.textContent = item.ok ? item.data.title : item.url;
        const s = document.createElement("div");
        s.className = "batch-row-sub mono";
        s.textContent = item.ok ? `${item.data.platform?.name || "Media"} · ${item.data.duration_label}` : item.error;
        info.append(t, s);
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = item.ok ? "fmt-dl-btn" : "soft-btn";
        btn.textContent = item.ok ? "Buka" : "Ulang";
        btn.addEventListener("click", () => {
          if (item.ok) {
            state.currentMedia = item.data;
            renderResultCard(item.data);
          } else {
            switchMode("video", true);
            $("url-input").value = item.url;
            updateDetector(item.url);
            inspectSingle(item.url);
          }
        });
        row.append(img, info, btn);
        list.appendChild(row);
      });
    } catch (_) {
      showError("Gagal menghubungi server saat memeriksa batch.", 503);
    } finally {
      setBusy(false, true);
    }
  }

  /* ---- Platform Grid (8 default, expandable to 20 with official SVG logos) ---- */
  function renderPlatforms() {
    const grid = $("platform-grid");
    grid.innerHTML = "";

    const ordered = [
      ...PRIMARY_PLATFORM_IDS.map((id) => state.platforms.find((p) => p.id === id)).filter(Boolean),
      ...state.platforms.filter((p) => !PRIMARY_PLATFORM_IDS.includes(p.id)),
    ];
    const visible = state.showAllPlatforms ? ordered : ordered.slice(0, 8);

    visible.forEach((p) => {
      const info = logoInfo(p.id);
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "plat-item";
      btn.style.setProperty("--glow-rgb", info.glow);

      const box = document.createElement("span");
      box.className = "plat-icon-box";
      box.innerHTML = info.svg;

      const copy = document.createElement("div");
      copy.className = "plat-copy";
      const nm = document.createElement("div");
      nm.className = "plat-name";
      nm.textContent = p.name;
      const bd = document.createElement("div");
      bd.className = "plat-badge";
      bd.textContent = p.badge;
      copy.append(nm, bd);

      btn.append(box, copy);
      btn.addEventListener("click", () => {
        switchMode(p.category === "Audio" ? "audio" : "video", true);
        const input = $("url-input");
        input.placeholder = p.hint || `Tempel tautan ${p.name}…`;
        updateDetector(input.value, { id: p.id, name: p.name });
        window.scrollTo({ top: 0, behavior: "smooth" });
        setTimeout(() => input.focus(), 260);
      });
      grid.appendChild(btn);
    });

    const toggleBtn = $("btn-toggle-platforms");
    toggleBtn.hidden = ordered.length <= 8;
    toggleBtn.setAttribute("aria-expanded", String(state.showAllPlatforms));
    $("expand-label").textContent = state.showAllPlatforms
      ? "Tampilkan lebih ringkas"
      : `Tampilkan semua (${ordered.length})`;
  }

  /* ---- History & Installer Modal ---- */
  function openHistory() {
    $("history-backdrop").hidden = false;
    $("history-drawer").hidden = false;
    $("btn-history").setAttribute("aria-expanded", "true");
  }
  function closeHistory() {
    $("history-backdrop").hidden = true;
    $("history-drawer").hidden = true;
    $("btn-history").setAttribute("aria-expanded", "false");
  }

  function openInstallModal() {
    $("install-backdrop").hidden = false;
    $("install-modal").hidden = false;
    // Update iOS guide & PWA button state
    const ios = isIosDevice();
    $("ios-guide").hidden = !ios;
    const pwaBtn = $("btn-pwa-install");
    if (state.deferredInstallPrompt) {
      pwaBtn.textContent = "Install Sekarang";
      pwaBtn.disabled = false;
    } else if (ios) {
      pwaBtn.textContent = "Ikuti Panduan di Atas";
      pwaBtn.disabled = true;
    } else {
      pwaBtn.textContent = "Buka Menu Browser → Install App";
      pwaBtn.disabled = false;
    }
  }
  function closeInstallModal() {
    $("install-backdrop").hidden = true;
    $("install-modal").hidden = true;
  }

  /* ---- Boot Config, PWA, and Web Share Target ---- */
  async function loadConfigAndPlatforms() {
    try {
      const [cRes, pRes] = await Promise.all([fetch("/api/config"), fetch("/api/platforms")]);
      if (cRes.ok) {
        const cfg = await cRes.json();
        state.apkConfig = {
          apk_url: cfg.apk_url || APK_FALLBACK_URL,
          apk_version: cfg.apk_version || "v2.0.0",
          apk_size: cfg.apk_size || "~4.2 MB",
          apk_available: Boolean(cfg.apk_available),
        };
        $("apk-version").textContent = state.apkConfig.apk_version;
        $("apk-size").textContent = state.apkConfig.apk_size;
        const apkBtn = $("btn-apk-download");
        apkBtn.href = state.apkConfig.apk_url;
        const note = $("apk-status-note");
        if (!state.apkConfig.apk_available) {
          note.hidden = false;
          note.textContent = "File APK belum diunggah di server ini — gunakan Install Instan (WebAPK) di atas atau atur env NEXT_PUBLIC_APK_URL.";
        } else {
          note.hidden = true;
        }
      }
      if (pRes.ok) {
        const pd = await pRes.json();
        if (Array.isArray(pd.platforms) && pd.platforms.length) {
          state.platforms = pd.platforms;
          renderPlatforms();
        }
      }
    } catch (_) {}
  }

  function initPWA() {
    if (isStandaloneMode()) {
      document.documentElement.classList.add("is-standalone");
    }

    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    }

    window.addEventListener("beforeinstallprompt", (ev) => {
      ev.preventDefault();
      state.deferredInstallPrompt = ev;
    });

    window.addEventListener("appinstalled", () => {
      state.deferredInstallPrompt = null;
      document.documentElement.classList.add("is-standalone");
      closeInstallModal();
      showToast("klip berhasil dipasang di layar utama!");
    });
  }

  function handleShareTarget() {
    const params = new URLSearchParams(window.location.search);
    const combined = `${params.get("url") || ""} ${params.get("text") || ""} ${params.get("title") || ""}`.trim();
    if (!combined) return;
    const match = combined.match(/https?:\/\/[^\s<>"']+/i);
    if (!match) return;
    const sharedUrl = match[0].replace(/[.,);]+$/, "");
    // Clean URL bar without reloading
    try { window.history.replaceState({}, document.title, window.location.pathname); } catch (_) {}
    $("url-input").value = sharedUrl;
    updateDetector(sharedUrl);
    inspectSingle(sharedUrl);
  }

  function bind() {
    const input = $("url-input");
    input.addEventListener("input", () => updateDetector(input.value));
    input.addEventListener("paste", () => setTimeout(() => updateDetector(input.value), 10));

    $("btn-clear").addEventListener("click", () => {
      input.value = "";
      updateDetector("");
      $("error-card").hidden = true;
      hideToast();
      input.focus();
    });

    $("btn-paste").addEventListener("click", async () => {
      try {
        const txt = await navigator.clipboard.readText();
        if (txt) {
          input.value = txt.trim();
          updateDetector(input.value);
          input.focus();
        }
      } catch (_) {
        showToast("Gunakan Ctrl+V / ⌘+V langsung di kolom tautan.");
      }
    });

    const form = $("downloader-form");
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      if (state.mode === "batch") inspectBatch();
      else inspectSingle(input.value);
    });
    form.addEventListener("dragover", (e) => { e.preventDefault(); form.classList.add("is-dragover"); });
    form.addEventListener("dragleave", () => form.classList.remove("is-dragover"));
    form.addEventListener("drop", (e) => {
      e.preventDefault();
      form.classList.remove("is-dragover");
      const text = e.dataTransfer?.getData("text/uri-list") || e.dataTransfer?.getData("text/plain") || "";
      if (text.trim()) {
        switchMode("video", true);
        input.value = text.trim().split("\n")[0];
        updateDetector(input.value);
        inspectSingle(input.value);
      }
    });

    $("btn-retry").addEventListener("click", () => {
      if (state.lastAttemptUrl) inspectSingle(state.lastAttemptUrl);
    });

    $("batch-input").addEventListener("input", (e) => {
      const count = (e.target.value || "").split(/\r?\n/).map((s) => s.trim()).filter(Boolean).length;
      $("batch-count").textContent = `${Math.min(count, 5)} / 5 tautan`;
    });
    $("btn-batch-clear").addEventListener("click", () => {
      $("batch-input").value = "";
      $("batch-count").textContent = "0 / 5 tautan";
    });
    $("btn-batch-close").addEventListener("click", () => { $("batch-card").hidden = true; });

    $("chip-nowm").addEventListener("click", () => {
      state.noWm = !state.noWm;
      $("chip-nowm").classList.toggle("is-on", state.noWm);
      $("chip-nowm").setAttribute("aria-pressed", String(state.noWm));
    });
    $("quick-quality").addEventListener("change", () => {
      if (state.currentMedia) renderResultSections(state.currentMedia);
    });

    $("btn-dl-thumb").addEventListener("click", () => {
      const m = state.currentMedia;
      if (!m?.thumbnail) return showToast("Cover tidak tersedia.");
      window.location.href = `/api/thumbnail?url=${encodeURIComponent(m.thumbnail)}&title=${encodeURIComponent(m.title || "cover")}`;
    });
    $("btn-copy-url").addEventListener("click", async () => {
      if (!state.currentMedia?.url) return;
      try {
        await navigator.clipboard.writeText(state.currentMedia.url);
        showToast("Tautan disalin ke clipboard.");
      } catch (_) {
        showToast("Gagal menyalin tautan.");
      }
    });
    $("toast-close").addEventListener("click", hideToast);

    $("btn-toggle-platforms").addEventListener("click", () => {
      state.showAllPlatforms = !state.showAllPlatforms;
      renderPlatforms();
    });

    // History drawer
    $("btn-history").addEventListener("click", openHistory);
    $("btn-history-close").addEventListener("click", closeHistory);
    $("history-backdrop").addEventListener("click", closeHistory);
    $("btn-history-clear").addEventListener("click", () => {
      state.history = [];
      try { localStorage.removeItem("klip_history"); } catch (_) {}
      renderHistory();
    });

    // Installer modal
    document.querySelectorAll(".install-trigger").forEach((el) => {
      el.addEventListener("click", openInstallModal);
    });
    $("btn-install-close").addEventListener("click", closeInstallModal);
    $("install-backdrop").addEventListener("click", closeInstallModal);

    $("btn-pwa-install").addEventListener("click", async () => {
      if (state.deferredInstallPrompt) {
        state.deferredInstallPrompt.prompt();
        const choice = await state.deferredInstallPrompt.userChoice;
        if (choice.outcome === "accepted") {
          state.deferredInstallPrompt = null;
          closeInstallModal();
        }
      } else {
        showToast("Buka menu browser (⋮) lalu pilih 'Install app' / 'Add to Home screen'.");
      }
    });

    $("btn-apk-download").addEventListener("click", (ev) => {
      if (!state.apkConfig.apk_available) {
        ev.preventDefault();
        showToast("File APK belum tersedia di server. Gunakan Install Instan (WebAPK) atau atur env NEXT_PUBLIC_APK_URL.");
      }
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        closeHistory();
        closeInstallModal();
        if (document.activeElement === input) {
          input.value = "";
          updateDetector("");
        }
      }
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    window.KlipOptics?.init();
    initPWA();
    updateDetector("");
    renderPlatforms();
    loadHistory();
    bind();

    // Initialize draggable convex lens segmented control
    const track = $("mode-track");
    const lens = $("active-glass-lens");
    const tabs = Array.from(document.querySelectorAll(".mode-tab"));
    state.lensCtrl = window.KlipOptics?.createDraggableLens({
      track,
      lens,
      tabs,
      onChange: (mode) => switchMode(mode, false),
    });

    loadConfigAndPlatforms();
    handleShareTarget();
  });
})();
