/* ==========================================================================
   klip — Frontend Application Logic
   Clean, fast, mobile & desktop comfortable media downloader client.
   ========================================================================== */

(function () {
  "use strict";

  const FALLBACK_PLATFORMS = [
    { id: "tiktok", name: "TikTok", category: "Sosial", short: "TT", badge: "Tanpa WM", hint: "https://www.tiktok.com/@user/video/..." },
    { id: "instagram", name: "Instagram", category: "Sosial", short: "IG", badge: "Reels · Slide", hint: "https://www.instagram.com/reel/..." },
    { id: "youtube", name: "YouTube", category: "Video", short: "YT", badge: "4K · Audio", hint: "https://www.youtube.com/watch?v=..." },
    { id: "x", name: "X / Twitter", category: "Sosial", short: "X", badge: "Video · GIF", hint: "https://x.com/user/status/..." },
    { id: "facebook", name: "Facebook", category: "Sosial", short: "FB", badge: "Reels · Watch", hint: "https://www.facebook.com/reel/..." },
    { id: "threads", name: "Threads", category: "Sosial", short: "TH", badge: "Video · Foto", hint: "https://www.threads.net/@user/post/..." },
    { id: "pinterest", name: "Pinterest", category: "Visual", short: "PN", badge: "Pin HD", hint: "https://www.pinterest.com/pin/..." },
    { id: "reddit", name: "Reddit", category: "Sosial", short: "RD", badge: "Video + Audio", hint: "https://www.reddit.com/r/..." },
    { id: "soundcloud", name: "SoundCloud", category: "Audio", short: "SC", badge: "MP3 · Cover", hint: "https://soundcloud.com/artist/track" },
    { id: "vimeo", name: "Vimeo", category: "Video", short: "VM", badge: "4K HD", hint: "https://vimeo.com/..." },
    { id: "bilibili", name: "Bilibili", category: "Video", short: "BL", badge: "HD Video", hint: "https://www.bilibili.com/video/..." },
    { id: "twitch", name: "Twitch", category: "Video", short: "TW", badge: "Clip · VOD", hint: "https://clips.twitch.tv/..." },
  ];

  const DETECT_RULES = [
    { id: "tiktok", name: "TikTok", short: "TT", re: /(?:^|\/|\.)(?:vt\.|vm\.)?tiktok\.com\//i },
    { id: "instagram", name: "Instagram", short: "IG", re: /(?:^|\/|\.)instagram\.com\/|instagr\.am\//i },
    { id: "youtube", name: "YouTube", short: "YT", re: /(?:^|\/|\.)(?:music\.)?youtube\.com\/|youtu\.be\//i },
    { id: "x", name: "X", short: "X", re: /(?:^|\/|\.)(?:x|twitter|fxtwitter|vxtwitter)\.com\//i },
    { id: "facebook", name: "Facebook", short: "FB", re: /(?:^|\/|\.)(?:facebook|fb)\.com\/|fb\.watch\//i },
    { id: "threads", name: "Threads", short: "TH", re: /(?:^|\/|\.)threads\.(?:net|com)\//i },
    { id: "pinterest", name: "Pinterest", short: "PN", re: /(?:^|\/|\.)pinterest\.[a-z.]+\/|pin\.it\//i },
    { id: "reddit", name: "Reddit", short: "RD", re: /(?:^|\/|\.)(?:reddit\.com|v\.redd\.it|redd\.it)\//i },
    { id: "soundcloud", name: "SoundCloud", short: "SC", re: /(?:^|\/|\.)soundcloud\.com\//i },
    { id: "vimeo", name: "Vimeo", short: "VM", re: /(?:^|\/|\.)vimeo\.com\//i },
    { id: "bilibili", name: "Bilibili", short: "BL", re: /(?:^|\/|\.)(?:bilibili\.(?:com|tv)|b23\.tv)\//i },
    { id: "twitch", name: "Twitch", short: "TW", re: /(?:^|\/|\.)twitch\.tv\//i },
    { id: "dailymotion", name: "Dailymotion", short: "DM", re: /(?:^|\/|\.)(?:dailymotion\.com|dai\.ly)\//i },
    { id: "bluesky", name: "Bluesky", short: "BS", re: /(?:^|\/|\.)bsky\.app\//i },
    { id: "linkedin", name: "LinkedIn", short: "IN", re: /(?:^|\/|\.)linkedin\.com\//i },
    { id: "douyin", name: "Douyin", short: "DY", re: /(?:^|\/|\.)douyin\.com\//i },
    { id: "capcut", name: "CapCut", short: "CC", re: /(?:^|\/|\.)capcut\.com\//i },
    { id: "kick", name: "Kick", short: "KK", re: /(?:^|\/|\.)kick\.com\//i },
    { id: "tumblr", name: "Tumblr", short: "TB", re: /(?:^|\/|\.)tumblr\.com\//i },
    { id: "streamable", name: "Streamable", short: "ST", re: /(?:^|\/|\.)streamable\.com\//i },
  ];

  const state = {
    mode: "video",
    noWm: true,
    platforms: FALLBACK_PLATFORMS,
    activeCategory: "Semua",
    currentMedia: null,
    activeEventSource: null,
    history: [],
  };

  const $ = (id) => document.getElementById(id);

  function proxyImg(url) {
    if (!url) return "";
    if (url.startsWith("/") || url.startsWith("data:")) return url;
    return `/api/proxy-image?url=${encodeURIComponent(url)}`;
  }

  function showNotice(msg) {
    $("notice-text").textContent = msg;
    $("notice-bar").hidden = false;
  }
  function hideNotice() {
    $("notice-bar").hidden = true;
  }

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
      p.textContent = "Belum ada riwayat di sesi ini.";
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
        switchMode("video");
        $("url-input").value = item.url;
        updateDetector(item.url);
        inspectSingle(item.url);
      });
      list.appendChild(btn);
    });
  }

  function detectLocal(raw) {
    const s = (raw || "").trim();
    if (!s) return null;
    for (const rule of DETECT_RULES) {
      if (rule.re.test(s)) return rule;
    }
    if (/\.(mp4|webm|mov|mp3|m4a|wav|flac|jpg|jpeg|png|webp|gif)(\?|$)/i.test(s)) {
      return { id: "direct", name: "Langsung", short: "DL" };
    }
    if (/^https?:\/\//i.test(s) || /\.[a-z]{2,}\//i.test(s)) {
      return { id: "generic", name: "Web", short: "WB" };
    }
    return null;
  }

  function updateDetector(raw) {
    const detector = $("detector");
    const name = $("detector-name");
    const glyph = $("detector-glyph");
    $("btn-clear").hidden = !raw.trim();

    const found = detectLocal(raw);
    if (found) {
      detector.classList.add("is-detected");
      name.textContent = found.name;
      glyph.className = "det-glyph mono";
      glyph.style.fontSize = "0.72rem";
      glyph.style.fontWeight = "700";
      glyph.textContent = found.short;
    } else {
      detector.classList.remove("is-detected");
      name.textContent = "Auto";
      glyph.className = "det-glyph";
      glyph.innerHTML = `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10 13a5 5 0 0 0 7.07 0l2.83-2.83a5 5 0 0 0-7.07-7.07L11.2 4.7"/><path d="M14 11a5 5 0 0 0-7.07 0L4.1 13.83a5 5 0 0 0 7.07 7.07l1.62-1.6"/></svg>`;
    }
  }

  function positionThumb() {
    const act = document.querySelector('.mode-tab[aria-selected="true"]');
    const th = $("mode-thumb");
    if (!act || !th) return;
    th.style.width = `${act.offsetWidth}px`;
    th.style.transform = `translateX(${act.offsetLeft - 4}px)`;
  }

  function switchMode(mode) {
    state.mode = mode;
    document.querySelectorAll(".mode-tab").forEach((t) => {
      t.setAttribute("aria-selected", String(t.dataset.mode === mode));
    });
    positionThumb();
    const isBatch = mode === "batch";
    $("downloader-form").classList.toggle("is-batch", isBatch);
    $("dock-single").hidden = isBatch;
    $("dock-batch").hidden = !isBatch;
    $("audio-preset-quick").hidden = mode !== "audio";
    $("quality-wrap").hidden = mode === "audio" || mode === "photo";
    $("chip-nowm").hidden = mode === "audio";

    if (state.currentMedia && !isBatch) {
      renderResultSections(state.currentMedia);
    }
  }

  function setBusy(busy, batch = false) {
    const btn = batch ? $("btn-batch-fetch") : $("btn-fetch");
    btn.disabled = busy;
    btn.querySelector(".submit-spinner").hidden = !busy;
    btn.querySelector(".submit-text").textContent = busy
      ? (batch ? "Memeriksa…" : "Mencari…")
      : (batch ? "Cek Semua" : "Ambil");
  }

  async function inspectSingle(rawUrl) {
    const url = (rawUrl || "").trim();
    if (!url) {
      showNotice("Tempel tautan TikTok, Instagram, YouTube, atau situs lain dulu.");
      $("url-input").focus();
      return;
    }
    hideNotice();
    setBusy(true, false);
    closeSSE();

    try {
      const resp = await fetch("/api/inspect", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || "Gagal memeriksa tautan.");
      state.currentMedia = data;
      renderResultCard(data);
      saveHistory(data);
    } catch (err) {
      showNotice(err.message || "Server belum bisa menjangkau tautan itu.");
    } finally {
      setBusy(false, false);
    }
  }

  function renderResultCard(media) {
    $("batch-card").hidden = true;
    const card = $("result-card");
    card.hidden = false;

    const img = $("res-thumb");
    img.src = media.thumbnail ? proxyImg(media.thumbnail) : "/assets/thumb_vinyl.jpg";
    img.onerror = () => { img.src = "/assets/thumb_bali.jpg"; };

    $("res-duration").textContent = media.duration_label || "—";
    $("res-platform").textContent = media.platform?.name || "Media";
    $("res-date").textContent = media.upload_date || "";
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
    const showAudio = state.mode === "audio" || media.media_kind === "audio";
    const showPhoto = state.mode === "photo" || media.media_kind === "image";
    $("res-video-section").hidden = showAudio || showPhoto || !(media.video_formats?.length);
    $("res-audio-section").hidden = !showAudio || !(media.audio_formats?.length);
    $("res-photo-section").hidden = !showPhoto;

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
      meta.textContent = `${fmt.ext.toUpperCase()} · ${fmt.codec}${fmt.fps ? ` · ${fmt.fps}fps` : ""}`;
      main.append(title, meta);

      const sz = document.createElement("div");
      sz.className = "fmt-size mono";
      sz.textContent = fmt.size_label || "Auto";

      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "fmt-dl-btn";
      const useDirect = Boolean(fmt.direct_url && (media.serverless || !media.ffmpeg_available));
      btn.textContent = useDirect ? "Unduh Langsung" : "Unduh";
      btn.addEventListener("click", () => {
        if (useDirect && !$("chk-subs").checked) {
          triggerDirectDownload(fmt.direct_url, `${media.title || "klip"}.${fmt.ext || "mp4"}`);
          return;
        }
        startDownload({
          url: media.url,
          mode: "video",
          format_id: fmt.id,
          include_subs: $("chk-subs").checked,
          sub_lang: media.subtitles?.[0]?.lang || null,
        });
      });
      row.append(main, sz, btn);
      vList.appendChild(row);
    });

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
      const useDirectAudio = Boolean(preset.direct_url && (media.serverless || !media.ffmpeg_available));
      btn.textContent = useDirectAudio ? "Unduh Langsung" : "Unduh";
      btn.addEventListener("click", () => {
        if (useDirectAudio) {
          triggerDirectDownload(preset.direct_url, `${media.title || "klip"}.${preset.ext || "m4a"}`);
          return;
        }
        startDownload({
          url: media.url,
          mode: "audio",
          audio_preset: preset.id,
        });
      });
      row.append(main, sz, btn);
      aList.appendChild(row);
    });

    const grid = $("carousel-grid");
    grid.innerHTML = "";
    const imgs = media.direct_images?.length ? media.direct_images : (media.thumbnail ? [media.thumbnail] : []);
    $("photo-count-label").textContent = imgs.length > 1 ? `${imgs.length} Foto / Slide` : "Gambar HD";
    imgs.forEach((src, i) => {
      const cell = document.createElement("div");
      cell.className = "carousel-item";
      const im = document.createElement("img");
      im.src = proxyImg(src);
      im.alt = `Slide ${i + 1}`;
      im.onerror = () => { im.src = "/assets/thumb_coffee.jpg"; };
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = "Simpan";
      b.addEventListener("click", () => {
        window.location.href = `/api/thumbnail?url=${encodeURIComponent(src)}&title=${encodeURIComponent(`${media.title || "klip_foto"}_${i + 1}`)}`;
      });
      cell.append(im, b);
      grid.appendChild(cell);
    });
  }

  function closeSSE() {
    if (state.activeEventSource) {
      state.activeEventSource.close();
      state.activeEventSource = null;
    }
  }

  function triggerDirectDownload(url, filename) {
    const a = document.createElement("a");
    a.href = url;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    if (filename) a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    showNotice("Membuka stream langsung dari server sumber. Jika terbuka di tab baru, klik Simpan/Download.");
  }

  async function startDownload(payload) {
    hideNotice();
    closeSSE();
    $("progress-slab").hidden = false;
    $("prog-save-link").hidden = true;
    $("prog-stage").textContent = "Menyiapkan…";
    $("prog-pct").textContent = "0%";
    $("prog-fill").style.width = "2%";
    $("prog-bytes").textContent = "0 B";
    $("prog-speed").textContent = "—";
    $("prog-eta").textContent = "";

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
        $("prog-eta").textContent = d.eta_seconds != null ? `ETA ${d.eta_seconds}d` : "";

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
          showNotice(d.error || "Unduhan gagal.");
        }
      };
      es.onerror = closeSSE;
    } catch (err) {
      showNotice(err.message || "Gagal memproses unduhan.");
    }
  }

  function parseLines(text) {
    return (text || "").split(/\r?\n/).map((s) => s.trim()).filter(Boolean).slice(0, 15);
  }

  async function inspectBatch() {
    const urls = parseLines($("batch-input").value);
    if (!urls.length) {
      showNotice("Tempel minimal satu tautan.");
      return;
    }
    hideNotice();
    setBusy(true, true);
    try {
      const resp = await fetch("/api/batch", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ urls }),
      });
      const json = await resp.json();
      if (!resp.ok) throw new Error(json.detail || "Gagal memeriksa antrean.");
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
            switchMode("video");
            $("url-input").value = item.url;
            updateDetector(item.url);
            inspectSingle(item.url);
          }
        });
        row.append(img, info, btn);
        list.appendChild(row);
      });
    } catch (err) {
      showNotice(err.message || "Gagal memproses batch.");
    } finally {
      setBusy(false, true);
    }
  }

  function renderPlatforms() {
    const grid = $("platform-grid");
    grid.innerHTML = "";
    const filtered = state.activeCategory === "Semua"
      ? state.platforms
      : state.platforms.filter((p) => p.category === state.activeCategory);

    filtered.forEach((p) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "plat-item lg-tile";

      const mark = document.createElement("span");
      mark.className = "plat-mark";
      mark.textContent = p.short;

      const copy = document.createElement("div");
      copy.className = "plat-copy";
      const nm = document.createElement("div");
      nm.className = "plat-name";
      nm.textContent = p.name;
      const bd = document.createElement("div");
      bd.className = "plat-badge";
      bd.textContent = p.badge;
      copy.append(nm, bd);

      btn.append(mark, copy);
      btn.addEventListener("click", () => {
        switchMode(p.category === "Audio" ? "audio" : "video");
        const input = $("url-input");
        input.placeholder = p.hint || `Tempel tautan ${p.name}…`;
        input.focus();
        window.scrollTo({ top: 0, behavior: "smooth" });
      });
      grid.appendChild(btn);
    });
  }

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

  async function loadMeta() {
    try {
      const [hRes, pRes] = await Promise.all([fetch("/api/health"), fetch("/api/platforms")]);
      if (hRes.ok) {
        const h = await hRes.json();
        $("engine-status").textContent = `${h.extractor_count.toLocaleString("id-ID")} situs didukung`;
      }
      if (pRes.ok) {
        const pd = await pRes.json();
        if (Array.isArray(pd.platforms) && pd.platforms.length) {
          state.platforms = pd.platforms;
          renderPlatforms();
          $("platform-sub").textContent = `${pd.platforms.length} platform populer + ${pd.total_extractors.toLocaleString("id-ID")} ekstraktor siap pakai.`;
        }
      }
    } catch (_) {
      $("engine-status").textContent = "Server lokal terputus";
    }
  }

  function bind() {
    document.querySelectorAll(".mode-tab").forEach((t) => t.addEventListener("click", () => switchMode(t.dataset.mode)));
    window.addEventListener("resize", positionThumb);

    const input = $("url-input");
    input.addEventListener("input", () => updateDetector(input.value));
    input.addEventListener("paste", () => setTimeout(() => updateDetector(input.value), 10));

    $("btn-clear").addEventListener("click", () => {
      input.value = "";
      updateDetector("");
      hideNotice();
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
        showNotice("Gunakan Ctrl+V / ⌘+V langsung di kolom tautan.");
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
        switchMode("video");
        input.value = text.trim().split("\n")[0];
        updateDetector(input.value);
        inspectSingle(input.value);
      }
    });

    $("batch-input").addEventListener("input", (e) => {
      $("batch-count").textContent = `${parseLines(e.target.value).length} tautan`;
    });
    $("btn-batch-clear").addEventListener("click", () => {
      $("batch-input").value = "";
      $("batch-count").textContent = "0 tautan";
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
      if (!m?.thumbnail) return showNotice("Cover tidak tersedia.");
      window.location.href = `/api/thumbnail?url=${encodeURIComponent(m.thumbnail)}&title=${encodeURIComponent(m.title || "cover")}`;
    });
    $("btn-copy-url").addEventListener("click", async () => {
      if (!state.currentMedia?.url) return;
      try {
        await navigator.clipboard.writeText(state.currentMedia.url);
        showNotice("Tautan disalin.");
      } catch (_) {
        showNotice("Gagal menyalin tautan.");
      }
    });
    $("notice-close").addEventListener("click", hideNotice);

    document.querySelectorAll(".cat-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.activeCategory = btn.dataset.cat;
        document.querySelectorAll(".cat-btn").forEach((b) => b.classList.toggle("is-active", b === btn));
        renderPlatforms();
      });
    });

    $("btn-history").addEventListener("click", openHistory);
    $("btn-history-close").addEventListener("click", closeHistory);
    $("history-backdrop").addEventListener("click", closeHistory);
    $("btn-history-clear").addEventListener("click", () => {
      state.history = [];
      try { localStorage.removeItem("klip_history"); } catch (_) {}
      renderHistory();
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        closeHistory();
        if (document.activeElement === input) {
          input.value = "";
          updateDetector("");
        }
      }
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    window.KlipOptics?.init();
    renderPlatforms();
    loadHistory();
    bind();
    requestAnimationFrame(positionThumb);
    setTimeout(positionThumb, 120);
    loadMeta();
  });
})();
