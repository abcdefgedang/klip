"""Real multi-platform extraction & download engine powered by yt-dlp + ffmpeg."""

from __future__ import annotations

import asyncio
import math
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import yt_dlp

from .platforms import DIRECT_MEDIA_RE, detect_platform
from .security import sanitize_filename, validate_public_url

IS_SERVERLESS = bool(
    os.environ.get("VERCEL")
    or os.environ.get("VERCEL_ENV")
    or os.environ.get("AWS_LAMBDA_FUNCTION_NAME")
)


def _resolve_download_root() -> Path:
    if IS_SERVERLESS:
        target = Path(tempfile.gettempdir()) / "klip_downloads"
    else:
        target = Path(__file__).resolve().parent.parent / "downloads"
    try:
        target.mkdir(parents=True, exist_ok=True)
        return target
    except OSError:
        fallback = Path(tempfile.gettempdir()) / "klip_downloads"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


DOWNLOAD_ROOT = _resolve_download_root()

JOB_TTL_SECONDS = 1800  # 30 minutes
MAX_PLAYLIST_ITEMS = 20
MAX_FILE_BYTES = 1024 * 1024 * 1024  # 1 GB safety cap

AUDIO_PRESETS = [
    {"id": "audio_mp3_320", "ext": "mp3", "label": "MP3 · 320 kbps", "codec": "MP3", "bitrate": 320, "note": "Kompatibilitas universal", "requires_ffmpeg": True},
    {"id": "audio_m4a_best", "ext": "m4a", "label": "M4A · Asli", "codec": "AAC", "bitrate": 256, "note": "Kualitas native ringan", "requires_ffmpeg": False},
    {"id": "audio_flac", "ext": "flac", "label": "FLAC · Lossless", "codec": "FLAC", "bitrate": 0, "note": "Tanpa kompresi hilang", "requires_ffmpeg": True},
    {"id": "audio_opus", "ext": "opus", "label": "OPUS · Efisien", "codec": "OPUS", "bitrate": 160, "note": "Kualitas tinggi ukuran kecil", "requires_ffmpeg": False},
    {"id": "audio_wav", "ext": "wav", "label": "WAV · PCM", "codec": "WAV", "bitrate": 0, "note": "Siap olah di editor", "requires_ffmpeg": True},
]

FORMAT_ID_RE = re.compile(r"^[A-Za-z0-9._+\-/:]{1,80}$")


def has_ffmpeg() -> bool:
    return shutil.which("ffmpeg") is not None


def format_duration(seconds: int | float | None) -> str:
    if seconds is None or seconds < 0:
        return "—"
    total = int(round(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def format_bytes(size: int | float | None) -> str | None:
    if not size or size <= 0:
        return None
    units = ["B", "KB", "MB", "GB"]
    idx = min(int(math.log(size, 1024)), len(units) - 1)
    val = size / (1024**idx)
    if idx >= 2:
        return f"{val:.1f} {units[idx]}"
    return f"{val:.0f} {units[idx]}"


def friendly_error_message(exc: Exception) -> str:
    msg = str(exc)
    low = msg.lower()
    if "private" in low or "login required" in low or "cookies" in low or "sign in" in low:
        return "Konten ini privat, dibatasi usia, atau memerlukan login di platform sumber."
    if "not available" in low or "removed" in low or "deleted" in low or "404" in low:
        return "Konten sudah dihapus atau tidak tersedia di wilayah server ini."
    if "geo" in low or "country" in low:
        return "Konten dibatasi wilayah geografis oleh platform sumber."
    if "unsupported url" in low:
        return "Tautan ini belum dikenali ekstraktor. Pastikan mengarah langsung ke postingan atau video publik."
    if "timed out" in low or "timeout" in low:
        return "Waktu koneksi habis saat menghubungi platform sumber. Coba lagi sebentar lagi."
    if "403" in low or "forbidden" in low:
        return "Platform sumber menolak permintaan sementara (HTTP 403). Coba perbarui yt-dlp atau gunakan cookies lokal."
    if "name or service not known" in low or "temporary failure" in low or "network" in low or "connection" in low:
        return "Server tidak dapat menjangkau platform sumber saat ini. Periksa koneksi jaringan server."
    if "drm" in low:
        return "Konten dilindungi DRM dan tidak dapat diunduh."
    # Strip ANSI colors from yt-dlp messages
    clean = re.sub(r"\x1b\[[0-9;]*m", "", msg).strip()
    return clean[:240] or "Gagal memproses tautan."


def _cookie_file_path() -> str | None:
    env_path = (os.environ.get("KLIP_COOKIES_FILE") or os.environ.get("TARIK_COOKIES_FILE") or "").strip()
    if env_path and Path(env_path).is_file():
        return env_path
    default_path = Path(__file__).resolve().parent.parent / "cookies.txt"
    if default_path.is_file():
        return str(default_path)
    return None


def _base_ydl_opts() -> dict[str, Any]:
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "socket_timeout": 20,
        "retries": 2,
        "fragment_retries": 2,
        "ignoreerrors": False,
        "geo_bypass": True,
        "extract_flat": False,
        "http_headers": {
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            )
        },
    }
    cookie_path = _cookie_file_path()
    if cookie_path:
        opts["cookiefile"] = cookie_path
    return opts


def _estimate_size(fmt: dict[str, Any], duration: float | None) -> int | None:
    fs = fmt.get("filesize") or fmt.get("filesize_approx")
    if fs:
        return int(fs)
    tbr = fmt.get("tbr") or ((fmt.get("vbr") or 0) + (fmt.get("abr") or 0))
    if tbr and duration and duration > 0:
        return int(tbr * 1000 / 8 * duration)
    return None


def _resolution_label(height: int | None) -> str:
    if not height:
        return "Asli"
    if height >= 2160:
        return "2160p · 4K"
    if height >= 1440:
        return "1440p · 2K"
    if height >= 1080:
        return "1080p · HD"
    if height >= 720:
        return "720p · HD"
    if height >= 480:
        return "480p · SD"
    return f"{height}p"


def _normalize_video_formats(
    raw_formats: list[dict[str, Any]],
    duration: float | None,
    platform_id: str,
    ffmpeg_ok: bool,
) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []

    best_audio_bytes = 0
    for f in raw_formats:
        if f.get("vcodec") in (None, "none") and f.get("acodec") not in (None, "none"):
            sz = _estimate_size(f, duration) or 0
            if sz > best_audio_bytes:
                best_audio_bytes = sz

    seen_buckets: dict[tuple[int, bool, bool], dict[str, Any]] = {}

    for f in raw_formats:
        fid = str(f.get("format_id") or "")
        vcodec = f.get("vcodec") or "none"
        acodec = f.get("acodec") or "none"
        ext = (f.get("ext") or "mp4").lower()
        if vcodec == "none":
            continue
        if ext in ("mhtml", "jpg", "jpeg", "png", "webp"):
            continue

        note = str(f.get("format_note") or "")
        is_watermarked = "watermark" in note.lower() or "wm" in fid.lower() and "nowm" not in fid.lower()
        if platform_id == "tiktok" and "watermark" in fid.lower():
            is_watermarked = True

        height = f.get("height") or 0
        width = f.get("width") or 0
        fps = round(f.get("fps") or 0)
        has_audio = acodec != "none"

        # If ffmpeg is unavailable, we still prefer muxed formats
        if not has_audio and not ffmpeg_ok:
            continue

        est = _estimate_size(f, duration)
        if est and not has_audio and best_audio_bytes:
            est += best_audio_bytes

        # Score candidate within bucket (resolution, watermarked, mp4/other)
        is_h264 = "avc" in vcodec.lower() or "h264" in vcodec.lower()
        score = (
            (100 if not is_watermarked else 0)
            + (40 if has_audio else 0)
            + (25 if ext == "mp4" else 0)
            + (18 if is_h264 else 0)
            + (min(fps, 60) * 0.2)
            + ((f.get("tbr") or 0) * 0.01)
        )

        # Normalize resolution bucket so list stays clean & decisive
        bucket_h = int(height) if height else 0
        if platform_id == "tiktok":
            bucket = (bucket_h, is_watermarked, False)
        else:
            bucket = (bucket_h, is_watermarked, ext == "webm")

        prev = seen_buckets.get(bucket)
        if prev is None or score > prev["_score"]:
            # Build clean format selector for yt-dlp
            if has_audio:
                selector = fid
            else:
                selector = f"{fid}+bestaudio[ext=m4a]/bestaudio"

            codec_short = "H.264" if is_h264 else ("AV1" if "av01" in vcodec.lower() else ("VP9" if "vp9" in vcodec.lower() else ("HEVC" if "hev" in vcodec.lower() or "h265" in vcodec.lower() else vcodec.split(".")[0].upper())))
            tags = []
            if not is_watermarked and platform_id in ("tiktok", "douyin", "capcut"):
                tags.append("Tanpa WM")
            elif is_watermarked:
                tags.append("Watermark")
            if fps >= 50:
                tags.append(f"{fps}fps")
            if not has_audio:
                tags.append("Auto-gabung audio")

            raw_direct = f.get("url")
            proto = str(f.get("protocol") or "").lower()
            is_direct_http = (
                bool(has_audio and raw_direct)
                and raw_direct.startswith(("http://", "https://"))
                and "m3u8" not in proto
                and "dash" not in proto
                and ".m3u8" not in raw_direct.lower()
            )

            seen_buckets[bucket] = {
                "_score": score,
                "id": selector,
                "raw_id": fid,
                "height": bucket_h,
                "width": width,
                "resolution": _resolution_label(bucket_h),
                "ext": "mp4" if (not has_audio and ffmpeg_ok) else ext,
                "codec": codec_short,
                "fps": fps or None,
                "has_audio": has_audio,
                "watermarked": is_watermarked,
                "size_bytes": est,
                "size_label": format_bytes(est) or "Otomatis",
                "tags": tags,
                "note": note or None,
                "direct_url": raw_direct if is_direct_http else None,
            }

    sorted_items = sorted(
        seen_buckets.values(),
        key=lambda x: (x["watermarked"], -(x["height"] or 0), x["ext"] != "mp4", -x["_score"]),
    )

    # Prefer no-watermark options first; drop duplicate watermarked ones if clean options exist for same height
    clean_heights = {x["height"] for x in sorted_items if not x["watermarked"]}
    for item in sorted_items:
        if item["watermarked"] and item["height"] in clean_heights:
            continue
        item.pop("_score", None)
        candidates.append(item)

    if not candidates:
        candidates.append(
            {
                "id": "bestvideo+bestaudio/best" if ffmpeg_ok else "best",
                "raw_id": "best",
                "height": 0,
                "width": 0,
                "resolution": "Terbaik",
                "ext": "mp4",
                "codec": "Otomatis",
                "fps": None,
                "has_audio": True,
                "watermarked": False,
                "size_bytes": None,
                "size_label": "Otomatis",
                "tags": ["Kualitas maks"],
                "note": None,
                "direct_url": None,
            }
        )

    return candidates[:8]


def _normalize_audio_formats(
    raw_formats: list[dict[str, Any]],
    duration: float | None,
    ffmpeg_ok: bool,
) -> list[dict[str, Any]]:
    if ffmpeg_ok and not IS_SERVERLESS:
        return AUDIO_PRESETS

    direct_audio: list[dict[str, Any]] = []
    seen_ext: set[str] = set()
    audio_candidates = [
        f for f in raw_formats
        if f.get("vcodec") in (None, "none")
        and f.get("acodec") not in (None, "none")
        and str(f.get("url") or "").startswith(("http://", "https://"))
        and "m3u8" not in str(f.get("protocol") or "").lower()
    ]
    audio_candidates.sort(key=lambda f: (f.get("abr") or f.get("tbr") or 0), reverse=True)

    for f in audio_candidates:
        ext = (f.get("ext") or "m4a").lower()
        if ext in seen_ext:
            continue
        seen_ext.add(ext)
        abr = round(f.get("abr") or f.get("tbr") or 0)
        est = _estimate_size(f, duration)
        direct_audio.append({
            "id": str(f.get("format_id") or f"audio_{ext}"),
            "ext": ext,
            "label": f"{ext.upper()} · {f'{abr} kbps' if abr else 'Asli'}",
            "codec": str(f.get("acodec") or ext).split(".")[0].upper(),
            "bitrate": abr,
            "note": "Stream audio langsung (tanpa konversi)",
            "direct_url": f.get("url"),
            "size_label": format_bytes(est) or ext.upper(),
            "requires_ffmpeg": False,
        })
        if len(direct_audio) >= 4:
            break

    if direct_audio:
        return direct_audio

    # Fallback: expose first muxed stream URL if no separate audio-only exists
    return [
        p for p in AUDIO_PRESETS if not p.get("requires_ffmpeg")
    ] or AUDIO_PRESETS[:1]


def _extract_subtitles(info: dict[str, Any]) -> list[dict[str, str]]:
    subs: list[dict[str, str]] = []
    manual = info.get("subtitles") or {}
    auto = info.get("automatic_captions") or {}
    for lang, items in list(manual.items())[:12]:
        subs.append({"lang": lang, "label": lang.upper(), "kind": "manual", "ext": items[0].get("ext", "vtt") if items else "vtt"})
    if not subs:
        for lang in ("id", "en", "en-orig", "ja", "ko"):
            if lang in auto:
                subs.append({"lang": lang, "label": f"{lang.upper()} (otomatis)", "kind": "auto", "ext": "vtt"})
    return subs[:8]


async def _inspect_direct_url(url: str, platform: dict[str, Any]) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=12, follow_redirects=True) as client:
        resp = await client.head(url)
        ctype = resp.headers.get("content-type", "").lower()
        clen = resp.headers.get("content-length")
        size_bytes = int(clen) if clen and clen.isdigit() else None
        filename = sanitize_filename(url.split("?")[0].rstrip("/").split("/")[-1], "media_langsung")
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "mp4"

        is_image = ctype.startswith("image/") or ext in ("jpg", "jpeg", "png", "webp", "gif")
        is_audio = ctype.startswith("audio/") or ext in ("mp3", "m4a", "wav", "flac", "ogg", "opus")
        media_kind = "image" if is_image else ("audio" if is_audio else "video")

        return {
            "url": url,
            "platform": platform,
            "title": filename,
            "author": "Tautan Langsung",
            "duration": None,
            "duration_label": "—",
            "upload_date": None,
            "thumbnail": url if is_image else None,
            "media_kind": media_kind,
            "is_collection": False,
            "items": [],
            "video_formats": []
            if media_kind != "video"
            else [
                {
                    "id": "direct",
                    "raw_id": "direct",
                    "height": 0,
                    "width": 0,
                    "resolution": "File Asli",
                    "ext": ext,
                    "codec": ext.upper(),
                    "fps": None,
                    "has_audio": True,
                    "watermarked": False,
                    "size_bytes": size_bytes,
                    "size_label": format_bytes(size_bytes) or "Langsung",
                    "tags": ["Tanpa re-encode"],
                    "note": ctype or None,
                    "direct_url": url,
                }
            ],
            "audio_formats": [
                {
                    "id": "direct",
                    "ext": ext,
                    "label": f"{ext.upper()} · Asli",
                    "codec": ext.upper(),
                    "bitrate": 0,
                    "note": "Tautan audio langsung",
                    "direct_url": url,
                    "size_label": format_bytes(size_bytes) or ext.upper(),
                    "requires_ffmpeg": False,
                }
            ] if media_kind == "audio" else [],
            "direct_images": [url] if is_image else [],
            "subtitles": [],
            "ffmpeg_available": has_ffmpeg(),
            "serverless": IS_SERVERLESS,
        }


def _inspect_sync(url: str) -> dict[str, Any]:
    platform = detect_platform(url)
    opts = _base_ydl_opts()
    opts["skip_download"] = True
    opts["playlistend"] = MAX_PLAYLIST_ITEMS

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)

    if not info:
        raise ValueError("Tidak ada metadata media yang dapat diekstrak dari tautan ini.")

    ffmpeg_ok = has_ffmpeg()
    raw_entries = info.get("entries")
    if raw_entries:
        entries = [e for e in list(raw_entries)[:MAX_PLAYLIST_ITEMS] if e]
        first = entries[0]
        thumb = info.get("thumbnail") or first.get("thumbnail")
        items = []
        direct_images = []
        for idx, entry in enumerate(entries, start=1):
            ethumb = entry.get("thumbnail")
            eext = (entry.get("ext") or "").lower()
            is_img = eext in ("jpg", "jpeg", "png", "webp") or (entry.get("vcodec") == "none" and entry.get("acodec") == "none" and bool(entry.get("url")))
            if is_img and entry.get("url"):
                direct_images.append(entry["url"])
            items.append(
                {
                    "index": idx,
                    "title": entry.get("title") or f"Item {idx}",
                    "url": entry.get("webpage_url") or entry.get("url") or url,
                    "thumbnail": ethumb or (entry.get("url") if is_img else None),
                    "duration_label": format_duration(entry.get("duration")),
                    "kind": "image" if is_img else "video",
                }
            )
        formats = _normalize_video_formats(first.get("formats") or [], first.get("duration"), platform["id"], ffmpeg_ok)
        upload_date = first.get("upload_date") or info.get("upload_date")
        if upload_date and len(upload_date) == 8:
            upload_date = f"{upload_date[:4]}-{upload_date[4:6]}-{upload_date[6:]}"
        return {
            "url": info.get("webpage_url") or url,
            "platform": platform,
            "title": info.get("title") or first.get("title") or "Koleksi Media",
            "author": info.get("uploader") or info.get("channel") or first.get("uploader") or "Kreator",
            "duration": first.get("duration"),
            "duration_label": f"{len(items)} item",
            "upload_date": upload_date,
            "thumbnail": thumb,
            "media_kind": "carousel" if direct_images else "playlist",
            "is_collection": True,
            "items": items,
            "video_formats": formats,
            "audio_formats": _normalize_audio_formats(first.get("formats") or [], first.get("duration"), ffmpeg_ok),
            "direct_images": direct_images,
            "subtitles": _extract_subtitles(first),
            "ffmpeg_available": ffmpeg_ok,
            "serverless": IS_SERVERLESS,
        }

    # Single media item
    raw_formats = info.get("formats") or []
    duration = info.get("duration")
    ext = (info.get("ext") or "").lower()
    is_audio_only = info.get("vcodec") == "none" and info.get("acodec") not in (None, "none")
    is_image_only = ext in ("jpg", "jpeg", "png", "webp") or (not raw_formats and not duration and info.get("url", "").lower().endswith((".jpg", ".jpeg", ".png", ".webp")))

    upload_date = info.get("upload_date")
    if upload_date and len(upload_date) == 8:
        upload_date = f"{upload_date[:4]}-{upload_date[4:6]}-{upload_date[6:]}"

    return {
        "url": info.get("webpage_url") or url,
        "platform": platform,
        "title": info.get("title") or "Media tanpa judul",
        "author": info.get("uploader") or info.get("channel") or info.get("creator") or "Kreator",
        "author_handle": info.get("uploader_id"),
        "view_count": info.get("view_count"),
        "duration": duration,
        "duration_label": format_duration(duration),
        "upload_date": upload_date,
        "thumbnail": info.get("thumbnail"),
        "media_kind": "image" if is_image_only else ("audio" if is_audio_only else "video"),
        "is_collection": False,
        "items": [],
        "video_formats": [] if (is_audio_only or is_image_only) else _normalize_video_formats(raw_formats, duration, platform["id"], ffmpeg_ok),
        "audio_formats": _normalize_audio_formats(raw_formats, duration, ffmpeg_ok) if not is_image_only else [],
        "direct_images": [info["url"]] if (is_image_only and info.get("url")) else [],
        "subtitles": _extract_subtitles(info),
        "ffmpeg_available": ffmpeg_ok,
        "serverless": IS_SERVERLESS,
    }


async def inspect_url(raw_url: str) -> dict[str, Any]:
    from .providers import run_provider_chain
    from .url_resolver import resolve_canonical_url

    url = await resolve_canonical_url(raw_url)
    platform = detect_platform(url)
    if DIRECT_MEDIA_RE.search(url) and platform["id"] == "direct":
        return await _inspect_direct_url(url, platform)

    async def ytdlp_fallback(target_url: str) -> dict[str, Any]:
        return await asyncio.to_thread(_inspect_sync, target_url)

    return await run_provider_chain(url, platform["id"], ytdlp_fallback)


@dataclass
class DownloadJob:
    id: str
    url: str
    mode: str  # "video" | "audio" | "thumbnail"
    format_id: str | None = None
    audio_preset: str | None = None
    include_subs: bool = False
    sub_lang: str | None = None
    status: str = "queued"  # queued | preparing | downloading | processing | done | error
    stage_label: str = "Menyiapkan…"
    percent: float = 0.0
    downloaded_bytes: int = 0
    total_bytes: int = 0
    speed_bps: float = 0.0
    eta_seconds: int | None = None
    filename: str | None = None
    file_path: Path | None = None
    mime_type: str = "application/octet-stream"
    error: str | None = None
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "status": self.status,
            "stage_label": self.stage_label,
            "percent": round(self.percent, 1),
            "downloaded_bytes": self.downloaded_bytes,
            "total_bytes": self.total_bytes,
            "downloaded_label": format_bytes(self.downloaded_bytes) or "0 B",
            "total_label": format_bytes(self.total_bytes) or "—",
            "speed_label": f"{format_bytes(self.speed_bps)}/d" if self.speed_bps > 0 else "—",
            "eta_seconds": self.eta_seconds,
            "filename": self.filename,
            "error": self.error,
            "download_url": f"/api/jobs/{self.id}/file" if self.status == "done" and self.file_path else None,
        }


JOBS: dict[str, DownloadJob] = {}
JOBS_LOCK = threading.Lock()


def cleanup_old_jobs() -> None:
    now = time.time()
    stale_ids = []
    with JOBS_LOCK:
        for jid, job in JOBS.items():
            if now - job.created_at > JOB_TTL_SECONDS:
                stale_ids.append(jid)
        for jid in stale_ids:
            JOBS.pop(jid, None)
            job_dir = DOWNLOAD_ROOT / jid
            if job_dir.exists():
                shutil.rmtree(job_dir, ignore_errors=True)


def get_job(job_id: str) -> DownloadJob | None:
    with JOBS_LOCK:
        return JOBS.get(job_id)


def _update_job(job: DownloadJob, **kwargs: Any) -> None:
    with JOBS_LOCK:
        for k, v in kwargs.items():
            setattr(job, k, v)
        job.updated_at = time.time()


def _run_download_job(job: DownloadJob) -> None:
    job_dir = DOWNLOAD_ROOT / job.id
    job_dir.mkdir(parents=True, exist_ok=True)
    _update_job(job, status="preparing", stage_label="Menghubungi platform sumber…", percent=2.0)

    try:
        # Handle direct media URL cleanly with httpx streaming
        if job.format_id == "direct":
            with httpx.stream("GET", job.url, timeout=60, follow_redirects=True) as r:
                r.raise_for_status()
                total = int(r.headers.get("content-length", "0") or 0)
                if total > MAX_FILE_BYTES:
                    raise ValueError("Ukuran file melampaui batas aman server (1 GB).")
                raw_name = job.url.split("?")[0].rstrip("/").split("/")[-1]
                fname = sanitize_filename(raw_name, "klip_media")
                out_path = job_dir / fname
                got = 0
                t0 = time.time()
                _update_job(job, status="downloading", stage_label="Mengunduh file asli…", total_bytes=total)
                with open(out_path, "wb") as f:
                    for chunk in r.iter_bytes(chunk_size=128 * 1024):
                        got += len(chunk)
                        if got > MAX_FILE_BYTES:
                            raise ValueError("Ukuran file melampaui batas aman server (1 GB).")
                        f.write(chunk)
                        elapsed = max(time.time() - t0, 0.05)
                        pct = (got / total * 100.0) if total else min(95.0, got / (1024 * 1024) * 5)
                        _update_job(
                            job,
                            downloaded_bytes=got,
                            percent=pct,
                            speed_bps=got / elapsed,
                        )
                _update_job(
                    job,
                    status="done",
                    stage_label="Siap disimpan",
                    percent=100.0,
                    filename=fname,
                    file_path=out_path,
                    mime_type=r.headers.get("content-type", "application/octet-stream").split(";")[0],
                )
                return

        def progress_hook(d: dict[str, Any]) -> None:
            st = d.get("status")
            if st == "downloading":
                total = int(d.get("total_bytes") or d.get("total_bytes_estimate") or 0)
                got = int(d.get("downloaded_bytes") or 0)
                pct = (got / total * 100.0) if total > 0 else 0.0
                _update_job(
                    job,
                    status="downloading",
                    stage_label="Mengunduh stream…",
                    percent=min(pct, 99.0),
                    downloaded_bytes=got,
                    total_bytes=total,
                    speed_bps=float(d.get("speed") or 0.0),
                    eta_seconds=int(d["eta"]) if d.get("eta") is not None else None,
                )
            elif st == "finished":
                _update_job(
                    job,
                    status="processing",
                    stage_label="Merapikan & menggabung media…",
                    percent=99.0,
                )

        opts = _base_ydl_opts()
        opts["outtmpl"] = str(job_dir / "%(title).90B.%(ext)s")
        opts["progress_hooks"] = [progress_hook]
        opts["noplaylist"] = True
        opts["max_filesize"] = MAX_FILE_BYTES
        opts["restrictfilenames"] = False

        ffmpeg_ok = has_ffmpeg()

        if job.mode == "audio":
            preset = next((p for p in AUDIO_PRESETS if p["id"] == job.audio_preset), AUDIO_PRESETS[0])
            opts["format"] = "bestaudio/best"
            if ffmpeg_ok:
                post_entry: dict[str, Any] = {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": preset["ext"],
                }
                if preset["bitrate"]:
                    post_entry["preferredquality"] = str(preset["bitrate"])
                opts["postprocessors"] = [post_entry]
        else:
            safe_fmt = job.format_id if (job.format_id and FORMAT_ID_RE.match(job.format_id)) else None
            if safe_fmt:
                opts["format"] = safe_fmt
            else:
                opts["format"] = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best" if ffmpeg_ok else "best"
            if ffmpeg_ok:
                opts["merge_output_format"] = "mp4"

        if job.include_subs and job.mode == "video":
            opts["writesubtitles"] = True
            opts["writeautomaticsub"] = True
            opts["subtitleslangs"] = [job.sub_lang] if job.sub_lang else ["id", "en"]
            if ffmpeg_ok:
                opts.setdefault("postprocessors", []).append({"key": "FFmpegEmbedSubtitle"})

        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(job.url, download=True)
            title = info.get("title") if info else "klip_media"

        # Find final produced media file (exclude .part/.ytdl/.vtt if main file exists)
        candidates = [
            p for p in job_dir.iterdir()
            if p.is_file() and p.suffix.lower() not in (".part", ".ytdl", ".temp")
        ]
        media_files = [p for p in candidates if p.suffix.lower() not in (".vtt", ".srt", ".ass", ".json")]
        target = max(media_files or candidates, key=lambda p: p.stat().st_size, default=None)
        if not target:
            raise ValueError("File hasil unduhan tidak ditemukan.")

        ext = target.suffix.lstrip(".").lower() or "bin"
        clean_name = f"{sanitize_filename(title, 'klip_media')}.{ext}"
        mime_map = {
            "mp4": "video/mp4",
            "webm": "video/webm",
            "mkv": "video/x-matroska",
            "mp3": "audio/mpeg",
            "m4a": "audio/mp4",
            "flac": "audio/flac",
            "opus": "audio/opus",
            "wav": "audio/wav",
            "jpg": "image/jpeg",
            "png": "image/png",
            "webp": "image/webp",
        }
        _update_job(
            job,
            status="done",
            stage_label="Siap disimpan",
            percent=100.0,
            downloaded_bytes=target.stat().st_size,
            total_bytes=target.stat().st_size,
            filename=clean_name,
            file_path=target,
            mime_type=mime_map.get(ext, "application/octet-stream"),
        )
    except Exception as exc:
        _update_job(job, status="error", stage_label="Gagal", error=friendly_error_message(exc))


def create_download_job(
    raw_url: str,
    mode: str = "video",
    format_id: str | None = None,
    audio_preset: str | None = None,
    include_subs: bool = False,
    sub_lang: str | None = None,
) -> DownloadJob:
    cleanup_old_jobs()
    url = validate_public_url(raw_url, resolve_dns=True)
    if mode not in ("video", "audio"):
        mode = "video"
    job = DownloadJob(
        id=uuid.uuid4().hex[:14],
        url=url,
        mode=mode,
        format_id=format_id,
        audio_preset=audio_preset,
        include_subs=include_subs,
        sub_lang=sub_lang,
    )
    with JOBS_LOCK:
        JOBS[job.id] = job
    thread = threading.Thread(target=_run_download_job, args=(job,), daemon=True)
    thread.start()
    return job
