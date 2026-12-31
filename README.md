# klip

Downloader media all-in-one dengan antarmuka **iOS 27 Liquid Glass** yang simpel, nyaman, dan responsif di mobile maupun desktop — ditenagai **FastAPI**, **yt-dlp** (1.700+ ekstraktor), dan **ffmpeg** (opsional untuk mode lokal).

## Fitur
- **Satu tempat untuk semua**: TikTok (prioritas tanpa watermark), Instagram (Reels, Post, Carousel publik), YouTube (hingga 4K, Shorts, audio, subtitle), X / Twitter, Facebook, Threads, Pinterest, Reddit, SoundCloud, Vimeo, Bilibili, Twitch, Dailymotion, Bluesky, LinkedIn, Douyin, CapCut, Kick, Tumblr, Streamable, tautan langsung, dan 1.000+ situs lain lewat `yt-dlp`.
- **Mode lengkap**: Video HD/4K, Ekstrak Audio (`MP3 320`, `M4A`, `FLAC`, `OPUS`, `WAV` di lokal; stream native `M4A`/`OPUS` langsung di Vercel), Foto / Slide / Carousel, Cover/Thumbnail, Subtitle, serta mode **Batch** (hingga 15 tautan).
- **iOS 27 Liquid Glass**: Kaca bening berindeks refraksi tinggi dengan kurva lensa **Snell's Law** SVG, dispersi kromatik tipis di tepi lengkung, kapsul mode mengambang, serta dua wallpaper studio minimalis (`Terang` / `Gelap`).
- **Keamanan**: Guard SSRF (memblokir IP privat/localhost/skema non-HTTP), sanitasi nama file, proxy thumbnail aman, dan pembersihan otomatis file unduhan.

## Deploy ke Vercel
Repo sudah siap **zero-config** untuk Vercel Python FastAPI:
- Entrypoint root: `main.py` (mengekspor `app` dari `backend.main`)
- Konfigurasi: `vercel.json` (`maxDuration: 60`) dan `.python-version` (`3.12`)
- Filesystem otomatis memakai `/tmp/klip_downloads` saat berjalan di environment serverless Vercel (tidak crash karena read-only disk)
- Unduhan di Vercel otomatis memakai **direct CDN stream URL** (`direct_url`) agar cepat dan tidak terkena batas ukuran payload serverless.

> **Catatan serverless:** Vercel tidak menyertakan binary `ffmpeg`. Stream progresif (TikTok tanpa WM, IG Reels, X, Facebook, Pinterest, audio native, gambar/thumbnail) jalan langsung di Vercel. Untuk penggabungan 4K DASH terpisah atau konversi `MP3`/`FLAC`/`WAV`, jalankan secara lokal atau di VPS/Docker dengan `ffmpeg`.

## Menjalankan Secara Lokal
```bash
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```
Buka `http://localhost:8000`. Jika perlu mengunduh konten yang memerlukan sesi akun Anda sendiri, letakkan file `cookies.txt` (format Netscape) di folder proyek atau atur `KLIP_COOKIES_FILE=/path/to/cookies.txt`.
