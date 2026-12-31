/* ==========================================================================
   klip v2 — iOS 26 Liquid Glass Convex Lens Optics & Spring Drag Engine
   1. Procedural convex rounded-pill normal map (<canvas> -> PNG Data URI)
   2. SVG <feDisplacementMap> + RGB <feColorMatrix> chromatic dispersion
   3. Full pointer/touch drag (setPointerCapture, touch-action: pan-y),
      velocity-based squash & stretch, dynamic specular/prism shift,
      harmonic spring snap, and release glass shimmer sweep (~450ms).
   ========================================================================== */

(function () {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";

  function svgNode(tag, attrs) {
    const n = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      n.setAttribute(k, String(v));
    }
    return n;
  }

  function supportsSvgBackdrop() {
    const ua = navigator.userAgent || "";
    const isChromium = /Chrome|Chromium|Edg\//.test(ua) && !/OPR\/.*Safari/.test(ua);
    return Boolean(
      isChromium &&
      typeof CSS !== "undefined" &&
      CSS.supports &&
      CSS.supports("backdrop-filter", "url(#liquid-glass-refraction)")
    );
  }

  /**
   * Convex pill normal map:
   * Center stays optically flat for razor-sharp label legibility.
   * Top/bottom/side curved rims produce strong smooth meniscus refraction.
   */
  function buildConvexPillMap(w, h, radius, bevelRatio) {
    const c = document.createElement("canvas");
    c.width = w;
    c.height = h;
    const ctx = c.getContext("2d");
    const img = ctx.createImageData(w, h);
    const d = img.data;

    const hw = w * 0.5;
    const hh = h * 0.5;
    const r = Math.min(radius, Math.min(hw, hh));
    const bx = Math.max(0, hw - r);
    const by = Math.max(0, hh - r);
    const bevel = Math.max(8, Math.min(Math.min(w, h) * bevelRatio, 24));

    for (let y = 0; y < h; y++) {
      const py = y + 0.5 - hh;
      for (let x = 0; x < w; x++) {
        const px = x + 0.5 - hw;
        const ax = Math.abs(px) - bx;
        const ay = Math.abs(py) - by;
        const ox = Math.max(ax, 0);
        const oy = Math.max(ay, 0);
        const out = Math.hypot(ox, oy);
        const sd = out + Math.min(Math.max(ax, ay), 0) - r;

        let dx = 0;
        let dy = 0;
        if (sd <= 0 && -sd < bevel) {
          const t = -sd / bevel;
          // Convex dome slope bending background pixels inward along top/bottom lips
          const curve = Math.pow(1 - t, 1.9);
          let nx = 0;
          let ny = 0;
          if (out > 0.0001) {
            nx = (ox / out) * (px >= 0 ? 1 : -1);
            ny = (oy / out) * (py >= 0 ? 1 : -1);
          } else if (ax > ay) {
            nx = px >= 0 ? 1 : -1;
          } else {
            ny = py >= 0 ? 1 : -1;
          }
          // Stronger vertical distortion on top/bottom lens edges for genuine convex optics
          dx = -nx * curve * 0.72;
          dy = -ny * curve * 1.0;
        } else if (sd < 0) {
          // Subtle magnification pillow across middle of convex lens
          dy = (-py / hh) * 0.06;
        }

        const i = (y * w + x) * 4;
        d[i] = Math.max(0, Math.min(255, Math.round(128 + dx * 127)));
        d[i + 1] = Math.max(0, Math.min(255, Math.round(128 + dy * 127)));
        d[i + 2] = 128;
        d[i + 3] = 255;
      }
    }

    ctx.putImageData(img, 0, 0);
    return c.toDataURL("image/png");
  }

  function populateRgbDispersionFilter(filterId, mapUrl, baseScale, dispersion) {
    const f = document.getElementById(filterId);
    if (!f) return;
    f.innerHTML = "";

    f.appendChild(
      svgNode("feImage", {
        href: mapUrl,
        x: "0%",
        y: "0%",
        width: "100%",
        height: "100%",
        preserveAspectRatio: "none",
        result: "lensMap",
      })
    );

    const channels = [
      { key: "r", scale: baseScale * (1 + dispersion), matrix: "1 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 1 0" },
      { key: "g", scale: baseScale, matrix: "0 0 0 0 0  0 1 0 0 0  0 0 0 0 0  0 0 0 1 0" },
      { key: "b", scale: baseScale * (1 - dispersion), matrix: "0 0 0 0 0  0 0 0 0 0  0 0 1 0 0  0 0 0 1 0" },
    ];

    for (const ch of channels) {
      f.appendChild(
        svgNode("feDisplacementMap", {
          in: "SourceGraphic",
          in2: "lensMap",
          scale: ch.scale.toFixed(1),
          xChannelSelector: "R",
          yChannelSelector: "G",
          result: `d_${ch.key}`,
        })
      );
      f.appendChild(
        svgNode("feColorMatrix", {
          in: `d_${ch.key}`,
          type: "matrix",
          values: ch.matrix,
          result: `c_${ch.key}`,
        })
      );
    }

    f.appendChild(svgNode("feBlend", { in: "c_r", in2: "c_g", mode: "screen", result: "rg" }));
    f.appendChild(svgNode("feBlend", { in: "rg", in2: "c_b", mode: "screen" }));
  }

  /* ---- Draggable Convex Lens Controller (Spring Physics) ---- */
  function createDraggableLens({ track, lens, tabs, onChange }) {
    if (!track || !lens || !tabs.length) return null;

    let metrics = [];
    let activeIdx = 0;
    let curX = 4;
    let curW = 84;
    let velX = 0;
    let targetX = 4;
    let targetW = 84;
    let scaleX = 1;
    let scaleY = 1;
    let springRaf = null;
    let dragging = false;
    let pointerId = null;
    let dragStartX = 0;
    let dragStartLensX = 0;
    let lastClientX = 0;
    let lastTime = 0;
    let movedDist = 0;
    let liveVel = 0;

    function measure() {
      const tr = track.getBoundingClientRect();
      metrics = tabs.map((t) => {
        const r = t.getBoundingClientRect();
        return {
          left: r.left - tr.left,
          width: r.width,
          center: r.left - tr.left + r.width * 0.5,
          mode: t.dataset.mode,
        };
      });
      if (metrics[activeIdx]) {
        curX = metrics[activeIdx].left;
        curW = metrics[activeIdx].width;
        targetX = curX;
        targetW = curW;
        applyTransform();
      }
    }

    function applyTransform() {
      lens.style.width = `${curW.toFixed(1)}px`;
      lens.style.transform = `translate3d(${curX.toFixed(2)}px, -50%, 0) scale(${scaleX.toFixed(3)}, ${scaleY.toFixed(3)})`;
    }

    function triggerSweep() {
      lens.classList.remove("is-sweeping");
      // Force reflow so rapid switches replay sweep cleanly
      void lens.offsetWidth;
      lens.classList.add("is-sweeping");
    }

    function setActiveVisual(idx) {
      tabs.forEach((tab, i) => {
        const on = i === idx;
        tab.classList.toggle("is-active", on);
        tab.setAttribute("aria-selected", String(on));
      });
    }

    function startSpring() {
      if (springRaf) cancelAnimationFrame(springRaf);
      const stiffness = 0.22;
      const damping = 0.72;

      function tick() {
        const fx = (targetX - curX) * stiffness;
        velX = (velX + fx) * damping;
        curX += velX;
        curW += (targetW - curW) * 0.26;

        // Velocity-driven elastic squash & stretch
        const stretch = Math.min(0.14, Math.abs(velX) * 0.0085);
        scaleX += ((1 + stretch) - scaleX) * 0.28;
        scaleY += ((1 - stretch * 0.45) - scaleY) * 0.28;

        // Specular streak & prism boost respond to motion
        const specShift = Math.max(10, Math.min(90, 50 + velX * 1.4));
        lens.style.setProperty("--spec-x", `${specShift.toFixed(1)}%`);
        lens.style.setProperty("--prism-op", `${Math.min(1, 0.62 + Math.abs(velX) * 0.028).toFixed(2)}`);

        applyTransform();

        if (Math.abs(targetX - curX) > 0.25 || Math.abs(velX) > 0.15 || Math.abs(targetW - curW) > 0.25 || Math.abs(scaleX - 1) > 0.003) {
          springRaf = requestAnimationFrame(tick);
        } else {
          curX = targetX;
          curW = targetW;
          velX = 0;
          scaleX = 1;
          scaleY = 1;
          lens.style.setProperty("--prism-op", "0.62");
          applyTransform();
          springRaf = null;
        }
      }
      springRaf = requestAnimationFrame(tick);
    }

    function snapTo(idx, emit = true, sweep = true) {
      if (!metrics.length) measure();
      const clamped = Math.max(0, Math.min(metrics.length - 1, idx));
      activeIdx = clamped;
      targetX = metrics[clamped].left;
      targetW = metrics[clamped].width;
      setActiveVisual(clamped);
      startSpring();
      if (sweep) triggerSweep();
      if (emit && typeof onChange === "function") {
        onChange(metrics[clamped].mode, clamped);
      }
    }

    function setMode(mode, emit = false) {
      if (!metrics.length) measure();
      const idx = metrics.findIndex((m) => m.mode === mode);
      if (idx >= 0) snapTo(idx, emit, false);
    }

    function nearestIndex(centerX) {
      let best = 0;
      let bestDist = Infinity;
      metrics.forEach((m, i) => {
        const d = Math.abs(m.center - centerX);
        if (d < bestDist) {
          bestDist = d;
          best = i;
        }
      });
      return best;
    }

    track.addEventListener("pointerdown", (ev) => {
      if (ev.button !== 0 && ev.pointerType === "mouse") return;
      if (!metrics.length) measure();
      if (springRaf) {
        cancelAnimationFrame(springRaf);
        springRaf = null;
      }

      dragging = true;
      pointerId = ev.pointerId;
      movedDist = 0;
      dragStartX = ev.clientX;
      lastClientX = ev.clientX;
      lastTime = performance.now();
      liveVel = 0;

      const tr = track.getBoundingClientRect();
      const localX = ev.clientX - tr.left;

      // If pointer lands outside the current lens, jump lens center softly to grab point
      const insideCurrent = localX >= curX && localX <= curX + curW;
      dragStartLensX = insideCurrent ? curX : Math.max(4, Math.min(tr.width - curW - 4, localX - curW * 0.5));
      curX = dragStartLensX;

      scaleX = 1.04;
      scaleY = 1.04;
      lens.style.setProperty("--prism-op", "0.92");
      track.classList.add("is-dragging");
      try { track.setPointerCapture(pointerId); } catch (_) {}
      applyTransform();
    });

    track.addEventListener("pointermove", (ev) => {
      if (!dragging || ev.pointerId !== pointerId) return;
      const dx = ev.clientX - dragStartX;
      movedDist = Math.max(movedDist, Math.abs(dx));

      const now = performance.now();
      const dt = Math.max(8, now - lastTime);
      liveVel = (ev.clientX - lastClientX) / dt; // px/ms
      lastClientX = ev.clientX;
      lastTime = now;

      const minX = metrics[0].left;
      const maxX = metrics[metrics.length - 1].left;
      let nextX = dragStartLensX + dx;
      // Soft rubber-band resistance past track ends
      if (nextX < minX) nextX = minX + (nextX - minX) * 0.25;
      if (nextX > maxX) nextX = maxX + (nextX - maxX) * 0.25;

      curX = nextX;
      const near = nearestIndex(curX + curW * 0.5);
      curW += (metrics[near].width - curW) * 0.25;
      setActiveVisual(near);

      // Velocity-based elastic squash & stretch + lift
      const elastic = Math.min(0.18, Math.abs(liveVel) * 0.20);
      scaleX = 1.04 + elastic;
      scaleY = Math.max(0.92, 1.04 - elastic * 0.52);

      // Specular streak & prism intensity respond live to drag coordinate & speed
      const trackSpan = Math.max(1, maxX - minX);
      const pct = Math.max(8, Math.min(92, ((curX - minX) / trackSpan) * 100));
      lens.style.setProperty("--spec-x", `${pct.toFixed(1)}%`);
      lens.style.setProperty("--prism-op", `${Math.min(1, 0.78 + Math.abs(liveVel) * 0.4).toFixed(2)}`);

      applyTransform();
    });

    function release(ev) {
      if (!dragging || (ev.pointerId != null && ev.pointerId !== pointerId)) return;
      dragging = false;
      track.classList.remove("is-dragging");
      try { track.releasePointerCapture(pointerId); } catch (_) {}

      const tr = track.getBoundingClientRect();
      if (movedDist < 6) {
        // Direct tap/click on tab label
        const localX = ev.clientX - tr.left;
        const tapped = nearestIndex(localX);
        snapTo(tapped, true, true);
      } else {
        // Snap with subtle momentum throw
        const projected = curX + curW * 0.5 + liveVel * 58;
        velX = liveVel * 12;
        snapTo(nearestIndex(projected), true, true);
      }
      pointerId = null;
    }

    track.addEventListener("pointerup", release);
    track.addEventListener("pointercancel", release);

    window.addEventListener("resize", () => {
      measure();
    });

    measure();
    setTimeout(measure, 120);
    return { setMode, measure, snapTo };
  }

  function applyTheme(theme) {
    const clean = theme === "light" ? "light" : "dark";
    document.documentElement.dataset.theme = clean;
    try { localStorage.setItem("klip_theme", clean); } catch (_) {}
    const metaTheme = document.querySelector('meta[name="theme-color"]');
    if (metaTheme) metaTheme.setAttribute("content", clean === "dark" ? "#0d161d" : "#e7eef3");
  }

  function init() {
    // Default dark mode so Optical Thick Glass & RGB prism caustics gleam clearly
    let initial = "dark";
    try {
      const saved = localStorage.getItem("klip_theme");
      if (saved === "light" || saved === "dark") initial = saved;
    } catch (_) {}
    applyTheme(initial);

    // Populate real SVG displacement + RGB dispersion filter on Chromium
    if (supportsSvgBackdrop()) {
      document.documentElement.classList.add("has-lens-refract");
      const convexMap = buildConvexPillMap(260, 72, 36, 0.42);
      populateRgbDispersionFilter("liquid-glass-refraction", convexMap, 22, 0.24);
      const dockMap = buildConvexPillMap(360, 64, 32, 0.34);
      populateRgbDispersionFilter("optical-dock-refract", dockMap, 14, 0.14);
    }

    document.getElementById("btn-theme")?.addEventListener("click", () => {
      applyTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
    });
  }

  window.KlipOptics = { init, applyTheme, createDraggableLens };
})();
