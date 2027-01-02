"""Multi-provider serverless-safe downloader router with automatic fallback.

Provider priority per platform (every external request bounded by strict timeout):
- TikTok / Douyin: TikWM API -> Cobalt API rotation -> yt-dlp fallback
- X / Twitter:     FxTwitter API -> VxTwitter API -> Cobalt API -> yt-dlp
- Reddit:          Reddit public .json -> Cobalt API -> yt-dlp
- YouTube:         Cobalt API rotation -> Piped API rotation -> Invidious -> yt-dlp
- Others (IG/FB/Threads/Pinterest/SoundCloud/Vimeo/...): Cobalt API rotation -> yt-dlp
"""

from __future__ import annotations

import asyncio
import math
import os
import re
from typing import Any
from urllib.parse import quote, urlparse

import httpx

from .platforms import detect_platform

PROVIDER_TIMEOUT = httpx.Timeout(12.0, connect=4.5)
DESKTOP_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# Verified live Cobalt API instances (override/prepend via COBALT_API_URL env var)
DEFAULT_COBALT_INSTANCES = [
    "https://api.cobalt.liubquanti.click",
    "https://api.cobalt.tools",
]

# Verified live Piped API instances (TeamPiped public directory)
DEFAULT_PIPED_INSTANCES = [
    "https://api.piped.private.coffee",
    "https://pipedapi.ducks.party",
]

DEFAULT_INVIDIOUS_INSTANCES = [
    "https://invidious.nerdvpn.de",
    "https://inv.nadeko.net",
]

# Domain allowlist for the safe streaming proxy (/api/proxy)
ALLOWED_PROXY_SUFFIXES = (
    "tikwm.com",
    "tiktokcdn.com",
    "tiktokcdn-us.com",
    "tiktokcdn-eu.com",
    "tiktokcdn-in.com",
    "tiktokcdn-asia.com",
    "byteoversea.com",
    "tiktokv.com",
    "ibytedtos.com",
    "muscdn.com",
    "douyinvod.com",
    "byteicdn.com",
    "cdninstagram.com",
    "fbcdn.net",
    "fbsbx.com",
    "twimg.com",
    "video.twimg.com",
    "pbs.twimg.com",
    "fxtwitter.com",
    "vxtwitter.com",
    "googlevideo.com",
    "ytimg.com",
    "ggpht.com",
    "pipedproxy",
    "private.coffee",
    "ducks.party",
    "kavin.rocks",
    "adminforge.de",
    "nadeko.net",
    "redd.it",
    "v.redd.it",
    "i.redd.it",
    "redditmedia.com",
    "pinimg.com",
    "sndcdn.com",
    "soundcloud.com",
    "vimeocdn.com",
    "cobalt.tools",
    "liubquanti.click",
    "bilivideo.com",
    "hdslb.com",
    "twitch.tv",
    "jtvnw.net",
    "dailymotion.com",
    "dmcdn.net",
    "bsky.app",
    "cdn.bsky.app",
    "licdn.com",
    "streamable.com",
    "media.tumblr.com",
    "64.media.tumblr.com",
)


def is_allowed_proxy_host(hostname: str) -> bool:
    h = (hostname or "").lower().strip(".")
    if not h:
        return False
    for suffix in ALLOWED_PROXY_SUFFIXES:
        if h == suffix or h.endswith("." + suffix) or (suffix == "pipedproxy" and "pipedproxy" in h):
            return True
    # Also allow custom COBALT_API_URL host
    custom = os.environ.get("COBALT_API_URL", "").strip()
    if custom:
        ch = (urlparse(custom).hostname or "").lower()
        if ch and (h == ch or h.endswith("." + ch)):
            return True
    return False


def format_duration(seconds: int | float | None) -> str:
    if seconds is None or seconds < 0:
        return "—"
    total = int(round(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def format_bytes(size: int | float | None) -> str | None:
    if not size or size <= 0:
        return None
    units = ["B", "KB", "MB", "GB"]
    idx = min(int(math.log(size, 1024)), len(units) - 1)
    val = size / (1024**idx)
    return f"{val:.1f} {units[idx]}" if idx >= 2 else f"{val:.0f} {units[idx]}"


def _cobalt_instances() -> list[str]:
    env_url = os.environ.get("COBALT_API_URL", "").strip().rstrip("/")
    instances = []
    if env_url:
        for part in env_url.split(","):
            u = part.strip().rstrip("/")
            if u.startswith(("http://", "https://")):
                instances.append(u)
    for u in DEFAULT_COBALT_INSTANCES:
        if u not in instances:
            instances.append(u)
    return instances


def _make_proxy_url(raw_url: str, filename: str, referer: str = "") -> str:
    q = f"url={quote(raw_url, safe='')}&filename={quote(filename, safe='')}"
    if referer:
        q += f"&ref={quote(referer, safe='')}"
    return f"/api/proxy?{q}"


def _clean_title(text: str | None, fallback: str = "klip_media") -> str:
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    return cleaned[:160] or fallback


# ---------------------------------------------------------------------------
# Provider 1: TikWM (TikTok & Douyin — no-WM video, HD, photo slideshow, MP3)
# ---------------------------------------------------------------------------
async def fetch_tikwm(url: str) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=PROVIDER_TIMEOUT, follow_redirects=True) as client:
        resp = await client.get(
            "https://www.tikwm.com/api/",
            params={"url": url, "hd": "1"},
            headers={"User-Agent": DESKTOP_UA, "Accept": "application/json"},
        )
        resp.raise_for_status()
        payload = resp.json()

    if payload.get("code") != 0 or not payload.get("data"):
        msg = str(payload.get("msg") or "TikWM tidak dapat memproses tautan ini.")
        if "private" in msg.lower():
            raise PermissionError("Akun bersifat privat")
        raise ValueError(msg)

    d = payload["data"]
    platform = detect_platform(url)
    title = _clean_title(d.get("title"), "Video TikTok")
    author_obj = d.get("author") or {}
    author = author_obj.get("nickname") or author_obj.get("unique_id") or "Kreator TikTok"
    if author_obj.get("unique_id"):
        author = f"@{author_obj['unique_id']}"

    def abs_url(u: str | None) -> str | None:
        if not u:
            return None
        return f"https://www.tikwm.com{u}" if u.startswith("/") else u

    thumb = abs_url(d.get("cover") or d.get("origin_cover"))
    duration = d.get("duration")
    images = [abs_url(img) for img in (d.get("images") or []) if abs_url(img)]
    music_url = abs_url(d.get("music"))
    hd_url = abs_url(d.get("hdplay"))
    sd_url = abs_url(d.get("play"))

    video_formats: list[dict[str, Any]] = []
    if not images:
        if hd_url:
            video_formats.append({
                "id": "tikwm_hd",
                "raw_id": "hd",
                "height": 1080,
                "width": 0,
                "resolution": "MP4 HD · 1080p",
                "ext": "mp4",
                "codec": "H.264",
                "fps": None,
                "has_audio": True,
                "watermarked": False,
                "size_bytes": d.get("hd_size"),
                "size_label": format_bytes(d.get("hd_size")) or "HD",
                "tags": ["Tanpa WM"],
                "direct_url": hd_url,
                "proxy_url": _make_proxy_url(hd_url, f"{title}_HD.mp4", "https://www.tiktok.com/"),
            })
        if sd_url:
            video_formats.append({
                "id": "tikwm_sd",
                "raw_id": "sd",
                "height": 720,
                "width": 0,
                "resolution": "MP4 SD · 720p",
                "ext": "mp4",
                "codec": "H.264",
                "fps": None,
                "has_audio": True,
                "watermarked": False,
                "size_bytes": d.get("size"),
                "size_label": format_bytes(d.get("size")) or "SD",
                "tags": ["Tanpa WM"],
                "direct_url": sd_url,
                "proxy_url": _make_proxy_url(sd_url, f"{title}.mp4", "https://www.tiktok.com/"),
            })

    audio_formats: list[dict[str, Any]] = []
    if music_url:
        audio_formats.append({
            "id": "tikwm_mp3",
            "ext": "mp3",
            "label": "MP3 · Audio Asli",
            "codec": "MP3",
            "bitrate": 192,
            "note": (d.get("music_info") or {}).get("title") or "Sound TikTok asli",
            "direct_url": music_url,
            "proxy_url": _make_proxy_url(music_url, f"{title}.mp3", "https://www.tiktok.com/"),
            "size_label": "MP3",
            "requires_ffmpeg": False,
        })

    return {
        "url": url,
        "platform": platform,
        "provider": "tikwm",
        "title": title,
        "author": author,
        "duration": duration,
        "duration_label": f"{len(images)} slide" if images else format_duration(duration),
        "upload_date": None,
        "thumbnail": thumb,
        "media_kind": "carousel" if images else "video",
        "is_collection": bool(images),
        "items": [],
        "video_formats": video_formats,
        "audio_formats": audio_formats,
        "direct_images": images,
        "subtitles": [],
        "ffmpeg_available": False,
        "serverless": True,
    }


# ---------------------------------------------------------------------------
# Provider 2: FxTwitter / VxTwitter (X / Twitter — HD video, GIF, multi-photo)
# ---------------------------------------------------------------------------
def _extract_x_path(url: str) -> tuple[str, str] | None:
    m = re.search(r"/(?:([A-Za-z0-9_]+)/)?status/(\d+)", urlparse(url).path)
    if not m:
        return None
    return (m.group(1) or "i", m.group(2))


async def fetch_fxtwitter(url: str) -> dict[str, Any]:
    parsed = _extract_x_path(url)
    if not parsed:
        raise ValueError("Tautan X/Twitter tidak valid.")
    user, status_id = parsed
    api_url = f"https://api.fxtwitter.com/{user}/status/{status_id}"

    async with httpx.AsyncClient(timeout=PROVIDER_TIMEOUT, follow_redirects=True) as client:
        resp = await client.get(api_url, headers={"User-Agent": DESKTOP_UA, "Accept": "application/json"})
        if resp.status_code == 404:
            raise ValueError("Postingan X tidak ditemukan atau dihapus.")
        if resp.status_code in (401, 403):
            raise PermissionError("Akun bersifat privat")
        resp.raise_for_status()
        data = resp.json()

    tweet = data.get("tweet")
    if not tweet:
        raise ValueError("Media X tidak tersedia.")

    media = tweet.get("media") or {}
    videos = media.get("videos") or []
    photos = media.get("photos") or []
    if not videos and not photos:
        raise ValueError("Postingan X ini tidak memiliki video atau foto.")

    author_obj = tweet.get("author") or {}
    author = f"@{author_obj['screen_name']}" if author_obj.get("screen_name") else (author_obj.get("name") or "X User")
    title = _clean_title(tweet.get("text"), f"Post X oleh {author}")
    thumb = (videos[0].get("thumbnail_url") if videos else None) or (photos[0].get("url") if photos else None)

    video_formats: list[dict[str, Any]] = []
    for i, v in enumerate(videos):
        formats = sorted(
            [f for f in (v.get("formats") or []) if f.get("url") and "mp4" in str(f.get("container") or f.get("content_type") or "")],
            key=lambda x: x.get("bitrate") or 0,
            reverse=True,
        )
        if formats:
            best = formats[0]
            vurl = best["url"]
            video_formats.append({
                "id": f"fx_hd_{i}",
                "raw_id": "hd",
                "height": v.get("height") or 720,
                "width": v.get("width") or 0,
                "resolution": f"MP4 HD{f' #{i+1}' if len(videos) > 1 else ''}",
                "ext": "mp4",
                "codec": "H.264",
                "fps": None,
                "has_audio": True,
                "watermarked": False,
                "size_bytes": None,
                "size_label": "HD",
                "tags": ["GIF" if v.get("type") == "gif" else "HD"],
                "direct_url": vurl,
                "proxy_url": _make_proxy_url(vurl, f"{title}.mp4", "https://x.com/"),
            })
            if len(formats) > 1:
                low = formats[-1]
                lurl = low["url"]
                video_formats.append({
                    "id": f"fx_sd_{i}",
                    "raw_id": "sd",
                    "height": 480,
                    "width": 0,
                    "resolution": f"MP4 SD{f' #{i+1}' if len(videos) > 1 else ''}",
                    "ext": "mp4",
                    "codec": "H.264",
                    "fps": None,
                    "has_audio": True,
                    "watermarked": False,
                    "size_bytes": None,
                    "size_label": "Hemat",
                    "tags": ["Ringan"],
                    "direct_url": lurl,
                    "proxy_url": _make_proxy_url(lurl, f"{title}_SD.mp4", "https://x.com/"),
                })
        elif v.get("url"):
            vurl = v["url"]
            video_formats.append({
                "id": f"fx_main_{i}",
                "raw_id": "hd",
                "height": v.get("height") or 720,
                "width": v.get("width") or 0,
                "resolution": f"MP4 HD{f' #{i+1}' if len(videos) > 1 else ''}",
                "ext": "mp4",
                "codec": "H.264",
                "fps": None,
                "has_audio": True,
                "watermarked": False,
                "size_bytes": None,
                "size_label": "HD",
                "tags": ["Asli"],
                "direct_url": vurl,
                "proxy_url": _make_proxy_url(vurl, f"{title}.mp4", "https://x.com/"),
            })

    images = [p["url"] for p in photos if p.get("url")]
    duration = videos[0].get("duration") if videos else None

    return {
        "url": url,
        "platform": detect_platform(url),
        "provider": "fxtwitter",
        "title": title,
        "author": author,
        "duration": duration,
        "duration_label": f"{len(images)} foto" if (images and not video_formats) else format_duration(duration),
        "upload_date": None,
        "thumbnail": thumb,
        "media_kind": "carousel" if (images and not video_formats) else "video",
        "is_collection": len(images) > 1,
        "items": [],
        "video_formats": video_formats,
        "audio_formats": [],
        "direct_images": images,
        "subtitles": [],
        "ffmpeg_available": False,
        "serverless": True,
    }


async def fetch_vxtwitter(url: str) -> dict[str, Any]:
    parsed = _extract_x_path(url)
    if not parsed:
        raise ValueError("Tautan X/Twitter tidak valid.")
    user, status_id = parsed
    api_url = f"https://api.vxtwitter.com/{user}/status/{status_id}"

    async with httpx.AsyncClient(timeout=PROVIDER_TIMEOUT, follow_redirects=True) as client:
        resp = await client.get(api_url, headers={"User-Agent": DESKTOP_UA, "Accept": "application/json"})
        resp.raise_for_status()
        d = resp.json()

    extended = d.get("media_extended") or []
    if not extended:
        raise ValueError("Tidak ada media pada postingan X ini.")

    title = _clean_title(d.get("text"), "Post X")
    author = f"@{d['user_screen_name']}" if d.get("user_screen_name") else (d.get("user_name") or "X User")
    videos: list[dict[str, Any]] = []
    images: list[str] = []
    thumb = None

    for idx, m in enumerate(extended):
        if m.get("type") in ("video", "gif") and m.get("url"):
            thumb = thumb or m.get("thumbnail_url")
            videos.append({
                "id": f"vx_{idx}",
                "raw_id": f"vx_{idx}",
                "height": (m.get("size") or {}).get("height") or 720,
                "width": (m.get("size") or {}).get("width") or 0,
                "resolution": "MP4 HD" if m.get("type") == "video" else "GIF (MP4)",
                "ext": "mp4",
                "codec": "H.264",
                "fps": None,
                "has_audio": m.get("type") == "video",
                "watermarked": False,
                "size_bytes": None,
                "size_label": "HD",
                "tags": ["GIF" if m.get("type") == "gif" else "HD"],
                "direct_url": m["url"],
                "proxy_url": _make_proxy_url(m["url"], f"{title}.mp4", "https://x.com/"),
            })
        elif m.get("url"):
            thumb = thumb or m["url"]
            images.append(m["url"])

    return {
        "url": url,
        "platform": detect_platform(url),
        "provider": "vxtwitter",
        "title": title,
        "author": author,
        "duration": None,
        "duration_label": f"{len(images)} foto" if (images and not videos) else "—",
        "upload_date": None,
        "thumbnail": thumb,
        "media_kind": "carousel" if (images and not videos) else "video",
        "is_collection": len(images) > 1,
        "items": [],
        "video_formats": videos,
        "audio_formats": [],
        "direct_images": images,
        "subtitles": [],
        "ffmpeg_available": False,
        "serverless": True,
    }


# ---------------------------------------------------------------------------
# Provider 3: Reddit JSON (public posts — video, galleries, images)
# ---------------------------------------------------------------------------
async def fetch_reddit_json(url: str) -> dict[str, Any]:
    parsed = urlparse(url)
    clean_path = parsed.path.rstrip("/")
    json_url = f"https://www.reddit.com{clean_path}.json?raw_json=1"

    async with httpx.AsyncClient(timeout=PROVIDER_TIMEOUT, follow_redirects=True) as client:
        resp = await client.get(
            json_url,
            headers={"User-Agent": "klip-media-downloader/1.2 (public preview fetcher)"},
        )
        if resp.status_code == 403:
            raise RuntimeError("Reddit membatasi akses langsung (403), mencoba fallback...")
        if resp.status_code == 404:
            raise ValueError("Postingan Reddit tidak ditemukan.")
        resp.raise_for_status()
        payload = resp.json()

    post = payload[0]["data"]["children"][0]["data"]
    title = _clean_title(post.get("title"), "Post Reddit")
    author = f"u/{post.get('author', 'reddit')}"
    thumb = post.get("thumbnail") if str(post.get("thumbnail", "")).startswith("http") else None
    videos: list[dict[str, Any]] = []
    images: list[str] = []
    duration = None

    rv = ((post.get("secure_media") or post.get("media") or {}).get("reddit_video")) or {}
    if rv.get("fallback_url"):
        duration = rv.get("duration")
        vurl = rv["fallback_url"]
        videos.append({
            "id": "reddit_video",
            "raw_id": "reddit_video",
            "height": rv.get("height") or 720,
            "width": rv.get("width") or 0,
            "resolution": f"MP4 {rv.get('height') or 720}p",
            "ext": "mp4",
            "codec": "H.264",
            "fps": None,
            "has_audio": False,
            "watermarked": False,
            "size_bytes": None,
            "size_label": "Video",
            "tags": ["Tanpa Audio" if not rv.get("has_audio") else "MP4"],
            "direct_url": vurl,
            "proxy_url": _make_proxy_url(vurl, f"{title}.mp4", "https://www.reddit.com/"),
        })

    if post.get("is_gallery") and post.get("media_metadata"):
        for item in (post.get("gallery_data") or {}).get("items") or []:
            meta = post["media_metadata"].get(item.get("media_id")) or {}
            src = (meta.get("s") or {}).get("u") or (meta.get("s") or {}).get("gif")
            if src:
                images.append(src)
                thumb = thumb or src
    elif str(post.get("url_overridden_by_dest") or "").lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".gif")):
        images.append(post["url_overridden_by_dest"])
        thumb = thumb or post["url_overridden_by_dest"]

    if not videos and not images:
        raise ValueError("Postingan Reddit ini tidak memiliki media langsung.")

    return {
        "url": url,
        "platform": detect_platform(url),
        "provider": "reddit_json",
        "title": title,
        "author": author,
        "duration": duration,
        "duration_label": f"{len(images)} foto" if (images and not videos) else format_duration(duration),
        "upload_date": None,
        "thumbnail": thumb,
        "media_kind": "carousel" if (images and not videos) else "video",
        "is_collection": len(images) > 1,
        "items": [],
        "video_formats": videos,
        "audio_formats": [],
        "direct_images": images,
        "subtitles": [],
        "ffmpeg_available": False,
        "serverless": True,
    }


# ---------------------------------------------------------------------------
# Provider 4: Cobalt API rotation (IG, FB, Threads, YT, Pinterest, SC, etc.)
# ---------------------------------------------------------------------------
async def fetch_cobalt(url: str, mode: str = "auto") -> dict[str, Any]:
    platform = detect_platform(url)
    last_err: Exception | None = None
    body: dict[str, Any] = {
        "url": url,
        "videoQuality": "1080",
        "filenameStyle": "pretty",
    }
    if mode == "audio":
        body["downloadMode"] = "audio"
        body["audioFormat"] = "mp3"

    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": DESKTOP_UA,
    }
    api_key = os.environ.get("COBALT_API_KEY", "").strip()
    if api_key:
        headers["Authorization"] = f"Api-Key {api_key}"

    for base in _cobalt_instances():
        try:
            async with httpx.AsyncClient(timeout=PROVIDER_TIMEOUT, follow_redirects=True) as client:
                resp = await client.post(f"{base}/", json=body, headers=headers)
                if resp.status_code in (401, 403, 429, 502, 503):
                    last_err = RuntimeError(f"Instance Cobalt sibuk ({resp.status_code})")
                    continue
                data = resp.json()

            status = data.get("status")
            if status == "error":
                err_code = str((data.get("error") or {}).get("code") or "")
                low_code = err_code.lower()
                if "private" in low_code:
                    raise PermissionError("Akun bersifat privat")
                if "jwt" in low_code or "auth" in low_code:
                    last_err = RuntimeError("Instance memerlukan autentikasi")
                    continue
                if "too_many" in low_code or "rate" in low_code:
                    last_err = RuntimeError("Instance rate-limited (429)")
                    continue
                last_err = ValueError(err_code or "Cobalt menolak tautan ini.")
                continue

            fname = _clean_title(data.get("filename"), f"{platform['name']} Media")
            videos: list[dict[str, Any]] = []
            audios: list[dict[str, Any]] = []
            images: list[str] = []
            thumb = None

            if status in ("tunnel", "redirect") and data.get("url"):
                murl = data["url"]
                is_audio = mode == "audio" or fname.lower().endswith((".mp3", ".m4a", ".opus", ".ogg", ".wav"))
                if is_audio:
                    audios.append({
                        "id": "cobalt_audio",
                        "ext": "mp3",
                        "label": "MP3 · Audio Asli",
                        "codec": "MP3",
                        "bitrate": 192,
                        "note": f"Via {urlparse(base).hostname}",
                        "direct_url": murl,
                        "proxy_url": _make_proxy_url(murl, fname if "." in fname else f"{fname}.mp3"),
                        "size_label": "MP3",
                        "requires_ffmpeg": False,
                    })
                else:
                    videos.append({
                        "id": "cobalt_video",
                        "raw_id": "cobalt",
                        "height": 1080,
                        "width": 0,
                        "resolution": "MP4 HD",
                        "ext": "mp4",
                        "codec": "H.264",
                        "fps": None,
                        "has_audio": True,
                        "watermarked": False,
                        "size_bytes": None,
                        "size_label": "HD",
                        "tags": ["Tanpa WM" if platform["id"] in ("tiktok", "douyin") else "HD"],
                        "direct_url": murl,
                        "proxy_url": _make_proxy_url(murl, fname if "." in fname else f"{fname}.mp4"),
                    })
            elif status == "picker":
                for idx, item in enumerate(data.get("picker") or []):
                    iurl = item.get("url")
                    if not iurl:
                        continue
                    itype = item.get("type")
                    if itype == "photo":
                        images.append(iurl)
                        thumb = thumb or item.get("thumb") or iurl
                    else:
                        thumb = thumb or item.get("thumb")
                        videos.append({
                            "id": f"cobalt_pick_{idx}",
                            "raw_id": f"pick_{idx}",
                            "height": 1080,
                            "width": 0,
                            "resolution": f"MP4 #{idx + 1}",
                            "ext": "mp4",
                            "codec": "H.264",
                            "fps": None,
                            "has_audio": True,
                            "watermarked": False,
                            "size_bytes": None,
                            "size_label": "HD",
                            "tags": ["HD"],
                            "direct_url": iurl,
                            "proxy_url": _make_proxy_url(iurl, f"{fname}_{idx + 1}.mp4"),
                        })
                if data.get("audio"):
                    aurl = data["audio"]
                    audios.append({
                        "id": "cobalt_pick_audio",
                        "ext": "mp3",
                        "label": "MP3 · Audio Asli",
                        "codec": "MP3",
                        "bitrate": 192,
                        "note": "Audio dari slide/post",
                        "direct_url": aurl,
                        "proxy_url": _make_proxy_url(aurl, f"{fname}.mp3"),
                        "size_label": "MP3",
                        "requires_ffmpeg": False,
                    })

            if not videos and not audios and not images:
                last_err = ValueError("Respons Cobalt tidak berisi tautan media.")
                continue

            return {
                "url": url,
                "platform": platform,
                "provider": f"cobalt:{urlparse(base).hostname}",
                "title": fname.rsplit(".", 1)[0] if "." in fname else fname,
                "author": platform["name"],
                "duration": None,
                "duration_label": f"{len(images)} slide" if (images and not videos) else "—",
                "upload_date": None,
                "thumbnail": thumb,
                "media_kind": "carousel" if (images and not videos) else ("audio" if (audios and not videos) else "video"),
                "is_collection": len(images) > 1 or len(videos) > 1,
                "items": [],
                "video_formats": videos,
                "audio_formats": audios,
                "direct_images": images,
                "subtitles": [],
                "ffmpeg_available": False,
                "serverless": True,
            }
        except PermissionError:
            raise
        except Exception as exc:
            last_err = exc
            continue

    raise last_err or RuntimeError("Server Cobalt sedang sibuk.")


# ---------------------------------------------------------------------------
# Provider 5: Piped & Invidious (YouTube serverless fallback)
# ---------------------------------------------------------------------------
def _extract_yt_id(url: str) -> str | None:
    p = urlparse(url)
    if p.hostname and "youtu.be" in p.hostname:
        return p.path.strip("/").split("/")[0] or None
    m = re.search(r"(?:[?&]v=|/shorts/|/embed/|/live/)([A-Za-z0-9_-]{11})", url)
    return m.group(1) if m else None


async def fetch_piped_youtube(url: str) -> dict[str, Any]:
    vid = _extract_yt_id(url)
    if not vid:
        raise ValueError("ID video YouTube tidak valid.")

    last_err: Exception | None = None
    for base in DEFAULT_PIPED_INSTANCES:
        try:
            async with httpx.AsyncClient(timeout=PROVIDER_TIMEOUT, follow_redirects=True) as client:
                resp = await client.get(f"{base}/streams/{vid}", headers={"User-Agent": DESKTOP_UA})
                resp.raise_for_status()
                d = resp.json()

            title = _clean_title(d.get("title"), "Video YouTube")
            videos: list[dict[str, Any]] = []
            seen_q: set[str] = set()
            for s in d.get("videoStreams") or []:
                if s.get("videoOnly") or not s.get("url"):
                    continue
                q = str(s.get("quality") or "HD")
                if q in seen_q:
                    continue
                seen_q.add(q)
                vurl = s["url"]
                ext = "mp4" if "mp4" in str(s.get("mimeType") or "").lower() else "webm"
                videos.append({
                    "id": f"piped_{q}",
                    "raw_id": q,
                    "height": int(re.sub(r"\D", "", q) or 720),
                    "width": 0,
                    "resolution": f"{q} · {ext.upper()}",
                    "ext": ext,
                    "codec": "H.264" if ext == "mp4" else "VP9",
                    "fps": s.get("fps"),
                    "has_audio": True,
                    "watermarked": False,
                    "size_bytes": None,
                    "size_label": q,
                    "tags": ["MP4" if ext == "mp4" else "WebM"],
                    "direct_url": vurl,
                    "proxy_url": _make_proxy_url(vurl, f"{title}.{ext}", "https://www.youtube.com/"),
                })

            audios: list[dict[str, Any]] = []
            for a in sorted(d.get("audioStreams") or [], key=lambda x: x.get("bitrate") or 0, reverse=True)[:2]:
                if not a.get("url"):
                    continue
                ext = "m4a" if "mp4" in str(a.get("mimeType") or "").lower() else "webm"
                br = round((a.get("bitrate") or 0) / 1000)
                audios.append({
                    "id": f"piped_a_{ext}_{br}",
                    "ext": ext,
                    "label": f"{ext.upper()} · {br} kbps",
                    "codec": str(a.get("codec") or ext).upper(),
                    "bitrate": br,
                    "note": "Audio stream asli",
                    "direct_url": a["url"],
                    "proxy_url": _make_proxy_url(a["url"], f"{title}.{ext}", "https://www.youtube.com/"),
                    "size_label": f"{br}k" if br else ext.upper(),
                    "requires_ffmpeg": False,
                })

            if not videos and not audios:
                continue

            return {
                "url": url,
                "platform": detect_platform(url),
                "provider": f"piped:{urlparse(base).hostname}",
                "title": title,
                "author": d.get("uploader") or "YouTube",
                "duration": d.get("duration"),
                "duration_label": format_duration(d.get("duration")),
                "upload_date": d.get("uploadDate"),
                "thumbnail": d.get("thumbnailUrl") or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                "media_kind": "video",
                "is_collection": False,
                "items": [],
                "video_formats": videos[:6],
                "audio_formats": audios,
                "direct_images": [],
                "subtitles": [],
                "ffmpeg_available": False,
                "serverless": True,
            }
        except Exception as exc:
            last_err = exc
            continue

    raise last_err or RuntimeError("Piped YouTube sedang sibuk.")


async def fetch_invidious_youtube(url: str) -> dict[str, Any]:
    vid = _extract_yt_id(url)
    if not vid:
        raise ValueError("ID video YouTube tidak valid.")

    last_err: Exception | None = None
    for base in DEFAULT_INVIDIOUS_INSTANCES:
        try:
            async with httpx.AsyncClient(timeout=PROVIDER_TIMEOUT, follow_redirects=True) as client:
                resp = await client.get(f"{base}/api/v1/videos/{vid}", headers={"User-Agent": DESKTOP_UA})
                resp.raise_for_status()
                d = resp.json()

            title = _clean_title(d.get("title"), "Video YouTube")
            videos: list[dict[str, Any]] = []
            for s in d.get("formatStreams") or []:
                if not s.get("url"):
                    continue
                q = str(s.get("qualityLabel") or s.get("resolution") or "HD")
                videos.append({
                    "id": f"inv_{q}",
                    "raw_id": q,
                    "height": int(re.sub(r"\D", "", q) or 720),
                    "width": 0,
                    "resolution": f"{q} · MP4",
                    "ext": "mp4",
                    "codec": "H.264",
                    "fps": s.get("fps"),
                    "has_audio": True,
                    "watermarked": False,
                    "size_bytes": None,
                    "size_label": q,
                    "tags": ["MP4"],
                    "direct_url": s["url"],
                    "proxy_url": _make_proxy_url(s["url"], f"{title}.mp4", "https://www.youtube.com/"),
                })

            if not videos:
                continue

            return {
                "url": url,
                "platform": detect_platform(url),
                "provider": f"invidious:{urlparse(base).hostname}",
                "title": title,
                "author": d.get("author") or "YouTube",
                "duration": d.get("lengthSeconds"),
                "duration_label": format_duration(d.get("lengthSeconds")),
                "upload_date": None,
                "thumbnail": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                "media_kind": "video",
                "is_collection": False,
                "items": [],
                "video_formats": videos[:6],
                "audio_formats": [],
                "direct_images": [],
                "subtitles": [],
                "ffmpeg_available": False,
                "serverless": True,
            }
        except Exception as exc:
            last_err = exc
            continue

    raise last_err or RuntimeError("Invidious YouTube sedang sibuk.")


async def fetch_pinterest_page(url: str) -> dict[str, Any]:
    """Direct public Pinterest photo/video extractor when Cobalt or yt-dlp rate-limits."""
    async with httpx.AsyncClient(timeout=PROVIDER_TIMEOUT, follow_redirects=True) as client:
        resp = await client.get(url, headers={"User-Agent": DESKTOP_UA, "Accept-Language": "en-US,en;q=0.9"})
        resp.raise_for_status()
        html = resp.text

    # Look for video MP4 first
    mp4s = re.findall(r'https://v\d*\.pinimg\.com/videos/[^"\'\s\\]+\.mp4', html)
    imgs = re.findall(r'https://i\.pinimg\.com/(?:originals|736x)/[^"\'\s\\]+\.(?:jpg|jpeg|png|webp)', html)
    # Deduplicate preserving order
    unique_imgs = list(dict.fromkeys(imgs))[:6]
    unique_mp4s = list(dict.fromkeys(mp4s))[:2]

    title_m = re.search(r"<title[^>]*>([^<]+)</title>", html, re.IGNORECASE)
    title = _clean_title(title_m.group(1).replace(" | Pinterest", "").replace(" - Pinterest", "") if title_m else "Pin Pinterest")

    if not unique_mp4s and not unique_imgs:
        raise ValueError("Media Pinterest tidak ditemukan pada tautan ini.")

    videos = []
    for idx, vurl in enumerate(unique_mp4s):
        videos.append({
            "id": f"pin_v_{idx}",
            "raw_id": f"pin_{idx}",
            "height": 720,
            "width": 0,
            "resolution": f"MP4 Video Pin{f' #{idx+1}' if len(unique_mp4s) > 1 else ''}",
            "ext": "mp4",
            "codec": "H.264",
            "fps": None,
            "has_audio": True,
            "watermarked": False,
            "size_bytes": None,
            "size_label": "HD",
            "tags": ["Pin"],
            "direct_url": vurl,
            "proxy_url": _make_proxy_url(vurl, f"{title}.mp4", "https://www.pinterest.com/"),
        })

    return {
        "url": url,
        "platform": detect_platform(url),
        "provider": "pinterest:direct",
        "title": title,
        "author": "Pinterest",
        "duration": None,
        "duration_label": f"{len(unique_imgs)} gambar" if (unique_imgs and not videos) else "Pin",
        "upload_date": None,
        "thumbnail": unique_imgs[0] if unique_imgs else None,
        "media_kind": "carousel" if (unique_imgs and not videos) else "video",
        "is_collection": len(unique_imgs) > 1,
        "items": [],
        "video_formats": videos,
        "audio_formats": [],
        "direct_images": unique_imgs if not videos else [],
        "subtitles": [],
        "ffmpeg_available": False,
        "serverless": True,
    }


async def run_provider_chain(url: str, platform_id: str, ytdlp_fallback) -> dict[str, Any]:
    """Execute platform-specific multi-provider fallback chain cleanly."""
    chain: list[tuple[str, Any, float]] = []
    if platform_id in ("tiktok", "douyin"):
        chain = [
            ("TikWM", lambda: fetch_tikwm(url), 12.0),
            ("Cobalt", lambda: fetch_cobalt(url), 13.0),
            ("yt-dlp", lambda: ytdlp_fallback(url), 18.0),
        ]
    elif platform_id == "x":
        chain = [
            ("FxTwitter", lambda: fetch_fxtwitter(url), 10.0),
            ("Cobalt", lambda: fetch_cobalt(url), 13.0),
            ("VxTwitter", lambda: fetch_vxtwitter(url), 8.0),
            ("yt-dlp", lambda: ytdlp_fallback(url), 18.0),
        ]
    elif platform_id == "reddit":
        chain = [
            ("RedditJSON", lambda: fetch_reddit_json(url), 10.0),
            ("Cobalt", lambda: fetch_cobalt(url), 13.0),
            ("yt-dlp", lambda: ytdlp_fallback(url), 18.0),
        ]
    elif platform_id == "pinterest":
        chain = [
            ("PinterestDirect", lambda: fetch_pinterest_page(url), 10.0),
            ("Cobalt", lambda: fetch_cobalt(url), 13.0),
            ("yt-dlp", lambda: ytdlp_fallback(url), 18.0),
        ]
    elif platform_id == "youtube":
        chain = [
            ("Cobalt", lambda: fetch_cobalt(url), 13.0),
            ("Piped", lambda: fetch_piped_youtube(url), 12.0),
            ("Invidious", lambda: fetch_invidious_youtube(url), 10.0),
            ("yt-dlp", lambda: ytdlp_fallback(url), 18.0),
        ]
    else:
        chain = [
            ("Cobalt", lambda: fetch_cobalt(url), 14.0),
            ("yt-dlp", lambda: ytdlp_fallback(url), 18.0),
        ]

    errors: list[str] = []
    for name, fn, limit in chain:
        try:
            result = await asyncio.wait_for(fn(), timeout=limit)
            if result and (result.get("video_formats") or result.get("audio_formats") or result.get("direct_images")):
                return result
            errors.append(f"{name}: media kosong")
        except PermissionError as exc:
            raise PermissionError(str(exc)) from exc
        except asyncio.TimeoutError:
            errors.append(f"{name}: timeout")
        except Exception as exc:
            errors.append(f"{name}: {str(exc)[:100]}")

    joined = " | ".join(errors).lower()
    if "private" in joined or "privat" in joined or "login" in joined:
        raise PermissionError("Akun bersifat privat atau konten memerlukan login.")
    if "tidak valid" in joined or "invalid" in joined:
        raise ValueError("Tautan tidak valid atau tidak mengarah langsung ke postingan media.")
    if "not found" in joined or "dihapus" in joined or "404" in joined:
        raise ValueError("Konten sudah dihapus atau tidak ditemukan.")
    if "429" in joined or "too many" in joined or "rate limit" in joined:
        raise RuntimeError("Platform sumber sedang membatasi permintaan sementara (429). Coba lagi dalam beberapa detik.")
    raise RuntimeError(
        f"Server sumber sedang sibuk atau membatasi akses otomatis ({', '.join(e.split(':')[0] for e in errors[:3])}). Silakan coba lagi sebentar lagi."
    )
