# klip v2

Downloader media all-in-one dengan antarmuka **Optical Thick Glass** & **iOS 26 Liquid Glass Convex Lens** — ditenagai **FastAPI Serverless**, router **multi-provider fallback**, dan dukungan **PWA / APK Installer** siap deploy ke Vercel.

## Fitur Utama
- **Optical Thick Glass & Draggable Convex Lens**:
  - Kaca kristal jernih (`blur(8px) saturate(190%) contrast(108%) brightness(1.06)`) dengan *thick bevel rim* berlapis dan kilau diagonal (`::before`).
  - Segmented control **Video | Audio | Foto | Batch** berupa lensa cembung melayang yang bisa **digeser bebas** dengan jari/mouse, *velocity-based squash & stretch*, animasi pegas, refraksi SVG `<feDisplacementMap>` + bias warna prisma RGB, dan fallback prism edge caustics untuk semua browser.
- **20+ Platform dengan Logo SVG Resmi**:
  - 8 platform utama tampil default + tombol **Tampilkan semua (20)** yang mulus.
  - 60fps mobile scrolling (grid platform menggunakan bevel kaca ringan tanpa `backdrop-filter` berlapis).
- **Backend Multi-Provider Fallback (Vercel-Ready)**:
  - **URL Sanitizer & Shortlink Resolver**: membersihkan tracking params & memecahkan `vt.tiktok.com`, `vm.tiktok.com`, `youtu.be`, `t.co`, `pin.it`, `fb.watch`, `instagr.am`, dll.
  - **TikTok & Douyin**: TikWM API (video no-WM + photo slideshow + MP3) → Cobalt → `yt-dlp`.
  - **X / Twitter**: `api.fxtwitter.com` → `api.vxtwitter.com` → Cobalt → `yt-dlp`.
  - **Reddit**: Reddit JSON → Cobalt → `yt-dlp`.
  - **YouTube**: Cobalt rotation → Piped → Invidious → `yt-dlp`.
  - **Instagram, Facebook, Threads, Pinterest, SoundCloud, Vimeo, dll**: Cobalt rotation → `yt-dlp`.
  - **Streaming Proxy Aman (`/api/proxy`)**: bypass CORS & 403 hotlink dengan domain allowlist CDN + header `Content-Disposition: attachment`.
  - **Batch Mode**: hingga 5 tautan paralel (`asyncio.gather` / `Promise.allSettled`).
- **PWA + Web Share Target + Installer APK**:
  - Tombol **Install APK** di navbar + modal kaca berisi opsi **Install Instan (WebAPK/PWA)** (lengkap dengan panduan iOS Safari) dan **Download File `.apk` Android**.
  - `manifest.json` + `sw.js` + ikon `192×192` & `512×512` maskable + `share_target` agar muncul di menu **Share** TikTok/Instagram/YouTube/X dan langsung mengekstrak tautan.

## Deploy ke Vercel
- Entrypoint: `main.py` (otomatis terdeteksi sebagai FastAPI)
- Konfigurasi: `vercel.json` (`maxDuration: 60`, header PWA `sw.js` & `manifest.json`) dan `.python-version` (`3.12`)
- Environment Variable opsional di Vercel:
  - `NEXT_PUBLIC_APK_URL` atau `APK_URL` — tautan file `.apk` Android (default `/downloads/klip-latest.apk`)
  - `KLIP_APK_VERSION` — label versi APK (default `v2.0.0`)
  - `KLIP_APK_SIZE` — label ukuran APK (default `~4.2 MB`)
  - `COBALT_API_URL` — URL instance Cobalt self-hosted (bisa dipisah koma)
  - `COBALT_API_KEY` — API key jika instance Cobalt Anda memerlukannya

## Menjalankan Lokal
```bash
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```
