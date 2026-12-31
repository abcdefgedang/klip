/* ==========================================================================
   klip — Calibrated iOS 27 Liquid Glass Optics Engine
   Tight high-index outer bevel Snell's Law refraction + whisper-subtle RGB
   prism caustics along curved capsule lips. Zero sliders needed.
   ========================================================================== */

(function () {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";

  function el(tag, attrs) {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      node.setAttribute(k, String(v));
    }
    return node;
  }

  function supportsSvgBackdrop() {
    const ua = navigator.userAgent || "";
    const isChromium = /Chrome|Chromium|Edg\//.test(ua) && !/OPR\/.*Safari/.test(ua);
    return Boolean(
      isChromium &&
      typeof CSS !== "undefined" &&
      CSS.supports &&
      CSS.supports("backdrop-filter", "url(#ios-glass-dock)")
    );
  }

  /**
   * Builds a smooth capsule/squircle meniscus displacement map.
   * Leaves the center flat for crisp typography and bends rays tightly along
   * the curved glass lip like iOS 26/27 Liquid Glass.
   */
  function buildCapsuleMap(w, h, radius, bevelRatio) {
    const c = document.createElement("canvas");
    c.width = w;
    c.height = h;
    const ctx = c.getContext("2d");
    const img = ctx.createImageData(w, h);
    const data = img.data;

    const hw = w * 0.5;
    const hh = h * 0.5;
    const r = Math.min(radius, Math.min(hw, hh));
    const bx = Math.max(0, hw - r);
    const by = Math.max(0, hh - r);
    const bevel = Math.max(7, Math.min(Math.min(w, h) * bevelRatio, 26));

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
          // Smooth high-index drop curvature
          const profile = Math.pow(1 - t, 2.15);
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
          dx = -nx * profile;
          dy = -ny * profile;
        }

        const idx = (y * w + x) * 4;
        data[idx] = Math.round(128 + dx * 127);
        data[idx + 1] = Math.round(128 + dy * 127);
        data[idx + 2] = 128;
        data[idx + 3] = 255;
      }
    }

    ctx.putImageData(img, 0, 0);
    return c.toDataURL("image/png");
  }

  function populateFilter(id, mapUrl, strength, disp) {
    const f = document.getElementById(id);
    if (!f) return;
    f.innerHTML = "";
    f.appendChild(el("feImage", {
      href: mapUrl,
      x: "0%",
      y: "0%",
      width: "100%",
      height: "100%",
      preserveAspectRatio: "none",
      result: "map",
    }));

    const channels = [
      { k: "r", s: strength * (1 + disp), m: "1 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 1 0" },
      { k: "g", s: strength, m: "0 0 0 0 0  0 1 0 0 0  0 0 0 0 0  0 0 0 1 0" },
      { k: "b", s: strength * (1 - disp), m: "0 0 0 0 0  0 0 0 0 0  0 0 1 0 0  0 0 0 1 0" },
    ];
    for (const ch of channels) {
      f.appendChild(el("feDisplacementMap", {
        in: "SourceGraphic",
        in2: "map",
        scale: ch.s.toFixed(1),
        xChannelSelector: "R",
        yChannelSelector: "G",
        result: `d_${ch.k}`,
      }));
      f.appendChild(el("feColorMatrix", {
        in: `d_${ch.k}`,
        type: "matrix",
        values: ch.m,
        result: `c_${ch.k}`,
      }));
    }
    f.appendChild(el("feBlend", { in: "c_r", in2: "c_g", mode: "screen", result: "rg" }));
    f.appendChild(el("feBlend", { in: "rg", in2: "c_b", mode: "screen" }));
  }

  function applyTheme(theme) {
    const clean = theme === "dark" ? "dark" : "light";
    document.documentElement.dataset.theme = clean;
    try { localStorage.setItem("klip_theme", clean); } catch (_) {}
  }

  function init() {
    // Restore saved theme or honor system preference
    let initial = "light";
    try {
      const saved = localStorage.getItem("klip_theme");
      if (saved === "dark" || saved === "light") {
        initial = saved;
      } else if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {
        initial = "dark";
      }
    } catch (_) {}
    applyTheme(initial);

    if (supportsSvgBackdrop()) {
      document.documentElement.classList.add("has-ios-refract");
      populateFilter("ios-glass-dock", buildCapsuleMap(360, 56, 28, 0.34), 22, 0.16);
      populateFilter("ios-glass-card", buildCapsuleMap(360, 180, 18, 0.18), 18, 0.14);
      populateFilter("ios-glass-pill", buildCapsuleMap(220, 44, 22, 0.42), 15, 0.15);
    }

    // Subtle pointer specular highlight tracking
    document.querySelectorAll(".lg-sheen").forEach((node) => {
      node.addEventListener("pointermove", (ev) => {
        const r = node.getBoundingClientRect();
        if (!r.width || !r.height) return;
        node.style.setProperty("--mx", `${(((ev.clientX - r.left) / r.width) * 100).toFixed(1)}%`);
        node.style.setProperty("--my", `${(((ev.clientY - r.top) / r.height) * 100).toFixed(1)}%`);
        node.style.setProperty("--sheen-op", "0.95");
      });
      node.addEventListener("pointerleave", () => {
        node.style.setProperty("--sheen-op", "0.45");
      });
    });

    const themeBtn = document.getElementById("btn-theme");
    themeBtn?.addEventListener("click", () => {
      const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      applyTheme(next);
    });
  }

  window.KlipOptics = { init, applyTheme };
})();
