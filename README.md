# klip

Downloader media all-in-one dengan antarmuka **iOS 27 Liquid Glass** yang simpel, nyaman, dan responsif di mobile maupun desktop — ditenagai **FastAPI**, **yt-dlp** (1.700+ ekstraktor), dan **ffmpeg**.

## Fitur
- **Satu tempat untuk semua**: TikTok (prioritas tanpa watermark), Instagram (Reels, Post, Carousel publik), YouTube (hingga 4K, Shorts, audio, subtitle), X / Twitter, Facebook, Threads, Pinterest, Reddit, SoundCloud, Vimeo, Bilibili, Twitch, Dailymotion, Bluesky, LinkedIn, Douyin, CapCut, Kick, Tumblr, Streamable, tautan langsung, dan 1.000+ situs lain lewat `yt-dlp`.
- **Mode lengkap**: Video HD/4K, Ekstrak Audio (`MP3 320`, `M4A`, `FLAC`, `OPUS`, `WAV`), Foto / Slide / Carousel, Cover/Thumbnail, Subtitle, serta mode **Batch** (hingga 15 tautan).
- **iOS 27 Liquid Glass**: Lapisan kaca bening berindeks refraksi tinggi dengan kurva lensa **Snell's Law** SVG, dispersi kromatik tipis di tepi lengkung, kapsul mode mengambang, serta dua wallpaper studio minimalis (`Terang` / `Gelap`).
- **Keamanan**: Guard SSRF (memblokir IP privat/localhost/skema non-HTTP), sanitasi nama file, proxy thumbnail aman, dan pembersihan otomatis file unduhan.

## Menjalankan Secara Lokal
```bash
pip install -r requirements.txt
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
```
Buka `http://localhost:8000`. Jika perlu mengunduh konten yang memerlukan sesi akun Anda sendiri, letakkan file `cookies.txt` (format Netscape) di folder proyek atau atur `TARIK_COOKIES_FILE=/path/to/cookies.txt`.
