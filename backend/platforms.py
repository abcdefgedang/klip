"""Platform catalog and URL detection rules for Tarik downloader."""

from __future__ import annotations

import re
from typing import Any

PLATFORMS: list[dict[str, Any]] = [
    {
        "id": "tiktok",
        "name": "TikTok",
        "category": "Sosial",
        "short": "TT",
        "badge": "Tanpa WM",
        "supports": ["Video HD", "Tanpa WM", "Slide Foto", "Audio MP3", "Cover"],
        "hint": "https://www.tiktok.com/@user/video/...",
        "patterns": [
            r"(?:^|\.)tiktok\.com/",
            r"(?:^|\.)vt\.tiktok\.com/",
            r"(?:^|\.)vm\.tiktok\.com/",
        ],
    },
    {
        "id": "instagram",
        "name": "Instagram",
        "category": "Sosial",
        "short": "IG",
        "badge": "Reels · Slide",
        "supports": ["Reels", "Post Video", "Carousel Foto", "Stories Publik", "Audio"],
        "hint": "https://www.instagram.com/reel/...",
        "patterns": [
            r"(?:^|\.)instagram\.com/",
            r"(?:^|\.)instagr\.am/",
        ],
    },
    {
        "id": "youtube",
        "name": "YouTube",
        "category": "Video",
        "short": "YT",
        "badge": "4K · Audio",
        "supports": ["Video 4K/1080p", "Shorts", "MP3/FLAC/M4A", "Subtitle", "Thumbnail"],
        "hint": "https://www.youtube.com/watch?v=...",
        "patterns": [
            r"(?:^|\.)youtube\.com/",
            r"(?:^|\.)youtu\.be/",
            r"(?:^|\.)music\.youtube\.com/",
        ],
    },
    {
        "id": "x",
        "name": "X / Twitter",
        "category": "Sosial",
        "short": "X",
        "badge": "Video · GIF",
        "supports": ["Video HD", "GIF", "Multi-Foto", "Audio"],
        "hint": "https://x.com/user/status/...",
        "patterns": [
            r"(?:^|\.)x\.com/",
            r"(?:^|\.)twitter\.com/",
            r"(?:^|\.)vxtwitter\.com/",
            r"(?:^|\.)fxtwitter\.com/",
        ],
    },
    {
        "id": "facebook",
        "name": "Facebook",
        "category": "Sosial",
        "short": "FB",
        "badge": "Reels · Watch",
        "supports": ["Reels", "Watch HD/SD", "Video Publik", "Audio"],
        "hint": "https://www.facebook.com/reel/...",
        "patterns": [
            r"(?:^|\.)facebook\.com/",
            r"(?:^|\.)fb\.watch/",
            r"(?:^|\.)fb\.com/",
        ],
    },
    {
        "id": "threads",
        "name": "Threads",
        "category": "Sosial",
        "short": "TH",
        "badge": "Video · Foto",
        "supports": ["Video", "Foto", "Carousel"],
        "hint": "https://www.threads.net/@user/post/...",
        "patterns": [
            r"(?:^|\.)threads\.net/",
            r"(?:^|\.)threads\.com/",
        ],
    },
    {
        "id": "pinterest",
        "name": "Pinterest",
        "category": "Visual",
        "short": "PN",
        "badge": "Pin HD",
        "supports": ["Video Pin", "Gambar Asli", "GIF"],
        "hint": "https://www.pinterest.com/pin/...",
        "patterns": [
            r"(?:^|\.)pinterest\.[a-z.]+/",
            r"(?:^|\.)pin\.it/",
        ],
    },
    {
        "id": "reddit",
        "name": "Reddit",
        "category": "Sosial",
        "short": "RD",
        "badge": "Video + Audio",
        "supports": ["Video + Audio Gabung", "GIF", "Galeri"],
        "hint": "https://www.reddit.com/r/...",
        "patterns": [
            r"(?:^|\.)reddit\.com/",
            r"(?:^|\.)v\.redd\.it/",
            r"(?:^|\.)redd\.it/",
        ],
    },
    {
        "id": "soundcloud",
        "name": "SoundCloud",
        "category": "Audio",
        "short": "SC",
        "badge": "MP3 · Cover",
        "supports": ["Track MP3", "Playlist", "Cover Art"],
        "hint": "https://soundcloud.com/artist/track",
        "patterns": [
            r"(?:^|\.)soundcloud\.com/",
            r"(?:^|\.)on\.soundcloud\.com/",
        ],
    },
    {
        "id": "vimeo",
        "name": "Vimeo",
        "category": "Video",
        "short": "VM",
        "badge": "4K · Arsip",
        "supports": ["Video 4K", "Audio", "Subtitle"],
        "hint": "https://vimeo.com/...",
        "patterns": [r"(?:^|\.)vimeo\.com/"],
    },
    {
        "id": "bilibili",
        "name": "Bilibili",
        "category": "Video",
        "short": "BL",
        "badge": "HD Video",
        "supports": ["Video 1080p+", "Audio", "Cover"],
        "hint": "https://www.bilibili.com/video/...",
        "patterns": [
            r"(?:^|\.)bilibili\.com/",
            r"(?:^|\.)bilibili\.tv/",
            r"(?:^|\.)b23\.tv/",
        ],
    },
    {
        "id": "twitch",
        "name": "Twitch",
        "category": "Video",
        "short": "TW",
        "badge": "Clip · VOD",
        "supports": ["Clip HD", "VOD", "Audio"],
        "hint": "https://clips.twitch.tv/...",
        "patterns": [
            r"(?:^|\.)twitch\.tv/",
            r"(?:^|\.)clips\.twitch\.tv/",
        ],
    },
    {
        "id": "dailymotion",
        "name": "Dailymotion",
        "category": "Video",
        "short": "DM",
        "badge": "Video HD",
        "supports": ["Video HD", "Audio", "Thumbnail"],
        "hint": "https://www.dailymotion.com/video/...",
        "patterns": [
            r"(?:^|\.)dailymotion\.com/",
            r"(?:^|\.)dai\.ly/",
        ],
    },
    {
        "id": "bluesky",
        "name": "Bluesky",
        "category": "Sosial",
        "short": "BS",
        "badge": "Video · Foto",
        "supports": ["Video", "Gambar", "GIF"],
        "hint": "https://bsky.app/profile/...",
        "patterns": [r"(?:^|\.)bsky\.app/"],
    },
    {
        "id": "linkedin",
        "name": "LinkedIn",
        "category": "Sosial",
        "short": "IN",
        "badge": "Video Publik",
        "supports": ["Video HD", "Thumbnail"],
        "hint": "https://www.linkedin.com/posts/...",
        "patterns": [r"(?:^|\.)linkedin\.com/"],
    },
    {
        "id": "douyin",
        "name": "Douyin",
        "category": "Sosial",
        "short": "DY",
        "badge": "Tanpa WM",
        "supports": ["Video HD", "Audio", "Cover"],
        "hint": "https://www.douyin.com/video/...",
        "patterns": [
            r"(?:^|\.)douyin\.com/",
            r"(?:^|\.)v\.douyin\.com/",
        ],
    },
    {
        "id": "capcut",
        "name": "CapCut",
        "category": "Visual",
        "short": "CC",
        "badge": "Template",
        "supports": ["Video Preview", "Tanpa WM", "Audio"],
        "hint": "https://www.capcut.com/template-detail/...",
        "patterns": [r"(?:^|\.)capcut\.com/"],
    },
    {
        "id": "kick",
        "name": "Kick",
        "category": "Video",
        "short": "KK",
        "badge": "Clip · Stream",
        "supports": ["Clip HD", "VOD"],
        "hint": "https://kick.com/...",
        "patterns": [r"(?:^|\.)kick\.com/"],
    },
    {
        "id": "tumblr",
        "name": "Tumblr",
        "category": "Visual",
        "short": "TB",
        "badge": "Video · GIF",
        "supports": ["Video", "GIF", "Foto"],
        "hint": "https://www.tumblr.com/...",
        "patterns": [r"(?:^|\.)tumblr\.com/"],
    },
    {
        "id": "streamable",
        "name": "Streamable",
        "category": "Video",
        "short": "ST",
        "badge": "MP4 Cepat",
        "supports": ["Video MP4", "Audio"],
        "hint": "https://streamable.com/...",
        "patterns": [r"(?:^|\.)streamable\.com/"],
    },
]

DIRECT_MEDIA_RE = re.compile(
    r"\.(mp4|webm|mov|mkv|m4v|mp3|m4a|wav|flac|ogg|opus|jpg|jpeg|png|webp|gif)(\?|$)",
    re.IGNORECASE,
)


def detect_platform(url: str) -> dict[str, Any]:
    """Identify the matching platform entry from a raw URL string."""
    cleaned = url.strip()
    if not cleaned:
        return {
            "id": "unknown",
            "name": "Deteksi Otomatis",
            "category": "Semua",
            "short": "?",
            "badge": "1.000+ situs",
            "supports": ["Video", "Audio", "Foto"],
        }

    # Strip scheme for hostname matching
    without_scheme = re.sub(r"^https?://", "", cleaned, flags=re.IGNORECASE)
    for platform in PLATFORMS:
        for pat in platform["patterns"]:
            if re.search(pat, without_scheme, flags=re.IGNORECASE):
                return {k: v for k, v in platform.items() if k != "patterns"}

    if DIRECT_MEDIA_RE.search(cleaned):
        return {
            "id": "direct",
            "name": "Tautan Langsung",
            "category": "Direct",
            "short": "DL",
            "badge": "File Langsung",
            "supports": ["Unduh Asli", "Metadata"],
        }

    return {
        "id": "generic",
        "name": "Situs Didukung yt-dlp",
        "category": "Lainnya",
        "short": "WB",
        "badge": "Ekstraktor Umum",
        "supports": ["Video", "Audio", "Thumbnail"],
    }


def public_platform_catalog() -> list[dict[str, Any]]:
    """Return platform list safe for client serialization."""
    return [{k: v for k, v in p.items() if k != "patterns"} for p in PLATFORMS]
