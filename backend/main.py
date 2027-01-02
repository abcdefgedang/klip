"""FastAPI server for klip all-in-one Optical Thick Glass media downloader."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

import httpx
import yt_dlp
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .extractor import (
    AUDIO_PRESETS,
    DOWNLOAD_ROOT,
    IS_SERVERLESS,
    create_download_job,
    friendly_error_message,
    get_job,
    has_ffmpeg,
    inspect_url,
)
from .platforms import detect_platform, public_platform_catalog
from .providers import DESKTOP_UA, is_allowed_proxy_host
from .security import UnsafeURLError, ensure_within_dir, sanitize_filename, validate_public_url

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

# Configurable Android APK URL (env NEXT_PUBLIC_APK_URL or APK_URL)
DEFAULT_APK_URL = "/downloads/klip-latest.apk"
APK_VERSION = os.environ.get("KLIP_APK_VERSION", "v2.0.0")
APK_SIZE = os.environ.get("KLIP_APK_SIZE", "")

app = FastAPI(title="klip", version="2.0.0", docs_url="/api/docs")


class InspectRequest(BaseModel):
    url: str = Field(..., min_length=1, max_length=2048)


class BatchInspectRequest(BaseModel):
    urls: list[str] = Field(..., min_length=1, max_length=5)


class DownloadRequest(BaseModel):
    url: str = Field(..., min_length=1, max_length=2048)
    mode: str = Field(default="video")
    format_id: str | None = Field(default=None, max_length=80)
    audio_preset: str | None = Field(default="audio_mp3_320", max_length=40)
    include_subs: bool = Field(default=False)
    sub_lang: str | None = Field(default=None, max_length=16)


def _resolved_apk_config() -> dict[str, Any]:
    apk_url = (os.environ.get("NEXT_PUBLIC_APK_URL") or os.environ.get("APK_URL") or DEFAULT_APK_URL).strip()
    available = apk_url.startswith(("http://", "https://"))
    size_label = APK_SIZE or "~77 KB"
    if apk_url.startswith("/downloads/"):
        rel = apk_url.removeprefix("/")
        local_candidate = STATIC_DIR / rel
        available = local_candidate.is_file()
        if available and not APK_SIZE:
            sz = local_candidate.stat().st_size
            size_label = f"{sz / (1024 * 1024):.1f} MB" if sz >= 1024 * 1024 else f"{max(1, round(sz / 1024))} KB"
    return {
        "apk_url": apk_url,
        "apk_version": APK_VERSION,
        "apk_size": size_label,
        "apk_available": available,
    }


@app.get("/favicon.ico", include_in_schema=False)
async def favicon() -> Response:
    svg = (
        "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'>"
        "<defs><linearGradient id='g' x1='0' y1='0' x2='1' y2='1'>"
        "<stop offset='0%' stop-color='#1e73ff'/><stop offset='100%' stop-color='#0e9aa7'/>"
        "</linearGradient></defs>"
        "<rect width='32' height='32' rx='10' fill='url(#g)'/>"
        "<path d='M16 9v11m0 0-4.5-4.5M16 20l4.5-4.5' stroke='#fff' stroke-width='2.4' stroke-linecap='round' stroke-linejoin='round' fill='none'/>"
        "</svg>"
    )
    return Response(content=svg, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/api/config")
async def config() -> dict[str, Any]:
    apk = _resolved_apk_config()
    return {
        "app": "klip",
        "version": "2.0.0",
        "serverless": IS_SERVERLESS,
        "ffmpeg_available": has_ffmpeg(),
        "extractor_count": len(yt_dlp.extractor.list_extractors()),
        **apk,
    }


@app.get("/api/health")
async def health() -> dict[str, Any]:
    return {
        "ok": True,
        "app": "klip",
        "version": "2.0.0",
        "yt_dlp_version": yt_dlp.version.__version__,
        "extractor_count": len(yt_dlp.extractor.list_extractors()),
        "ffmpeg_available": has_ffmpeg(),
        "serverless": IS_SERVERLESS,
        "audio_presets": AUDIO_PRESETS,
        **_resolved_apk_config(),
    }


@app.get("/api/platforms")
async def list_platforms() -> dict[str, Any]:
    return {
        "platforms": public_platform_catalog(),
        "total_extractors": len(yt_dlp.extractor.list_extractors()),
    }


@app.get("/api/detect")
async def detect(url: str = Query(..., min_length=1, max_length=2048)) -> dict[str, Any]:
    return {"platform": detect_platform(url)}


@app.post("/api/inspect")
async def api_inspect(payload: InspectRequest) -> dict[str, Any]:
    try:
        return await inspect_url(payload.url)
    except UnsafeURLError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc) or "Akun bersifat privat atau konten memerlukan login.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc) or "Tautan tidak valid.") from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc) or "Server sumber sedang sibuk.") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=friendly_error_message(exc)) from exc


@app.post("/api/batch")
async def api_batch(payload: BatchInspectRequest) -> dict[str, Any]:
    """Process up to 5 links concurrently with Promise.allSettled semantics."""
    urls = [u.strip() for u in payload.urls if u.strip()][:5]
    if not urls:
        raise HTTPException(status_code=400, detail="Daftar tautan tidak boleh kosong.")

    async def process_one(cleaned: str) -> dict[str, Any]:
        try:
            data = await asyncio.wait_for(inspect_url(cleaned), timeout=14.0)
            return {"url": cleaned, "ok": True, "data": data}
        except asyncio.TimeoutError:
            return {"url": cleaned, "ok": False, "error": "Waktu habis (timeout) saat menghubungi platform.", "platform": detect_platform(cleaned)}
        except (UnsafeURLError, PermissionError, ValueError, RuntimeError) as exc:
            return {"url": cleaned, "ok": False, "error": str(exc), "platform": detect_platform(cleaned)}
        except Exception as exc:
            return {"url": cleaned, "ok": False, "error": friendly_error_message(exc), "platform": detect_platform(cleaned)}

    settled = await asyncio.gather(*(process_one(u) for u in urls), return_exceptions=True)
    results = []
    for raw, outcome in zip(urls, settled):
        if isinstance(outcome, Exception):
            results.append({"url": raw, "ok": False, "error": friendly_error_message(outcome), "platform": detect_platform(raw)})
        else:
            results.append(outcome)
    return {"results": results, "limit": 5}


@app.get("/api/proxy")
async def api_stream_proxy(
    url: str = Query(..., min_length=1, max_length=3072),
    filename: str = Query(default="klip_media.mp4", max_length=140),
    ref: str = Query(default="", max_length=256),
) -> StreamingResponse:
    """Domain-whitelisted streaming proxy preventing CORS & 403 hotlink errors."""
    try:
        safe_url = validate_public_url(url, resolve_dns=True)
    except UnsafeURLError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    parsed = urlparse(safe_url)
    if not is_allowed_proxy_host(parsed.hostname or ""):
        raise HTTPException(status_code=403, detail="Domain CDN tidak masuk dalam daftar izin proxy.")

    headers: dict[str, str] = {
        "User-Agent": DESKTOP_UA,
        "Accept": "*/*",
    }
    if ref and ref.startswith(("http://", "https://")):
        headers["Referer"] = ref
    else:
        headers["Referer"] = f"{parsed.scheme}://{parsed.netloc}/"

    client = httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=6.0), follow_redirects=True)
    try:
        req = client.build_request("GET", safe_url, headers=headers)
        upstream = await client.send(req, stream=True)
        if upstream.status_code >= 400:
            await upstream.aclose()
            await client.aclose()
            raise HTTPException(status_code=upstream.status_code if upstream.status_code < 500 else 502, detail=f"Server media menolak akses ({upstream.status_code}).")

        # Check final redirected host against whitelist too
        final_host = (upstream.url.host or "").lower()
        if final_host and not is_allowed_proxy_host(final_host):
            await upstream.aclose()
            await client.aclose()
            raise HTTPException(status_code=403, detail="Redirect CDN mengarah ke domain yang tidak diizinkan.")

        ctype = upstream.headers.get("content-type", "application/octet-stream").split(";")[0].lower()
        if ctype.startswith("text/html"):
            await upstream.aclose()
            await client.aclose()
            raise HTTPException(status_code=502, detail="Tautan media mengembalikan halaman HTML, bukan file media.")

        safe_name = sanitize_filename(filename, "klip_media")
        if "." not in safe_name:
            ext_map = {
                "video/mp4": "mp4",
                "video/webm": "webm",
                "audio/mpeg": "mp3",
                "audio/mp4": "m4a",
                "audio/ogg": "ogg",
                "image/jpeg": "jpg",
                "image/png": "png",
                "image/webp": "webp",
            }
            safe_name = f"{safe_name}.{ext_map.get(ctype, 'bin')}"
        ascii_name = safe_name.encode("ascii", "ignore").decode("ascii") or "klip_media"

        out_headers = {
            "Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(safe_name)}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, max-age=300",
        }
        clen = upstream.headers.get("content-length")
        if clen and clen.isdigit():
            out_headers["Content-Length"] = clen

        async def body_stream():
            try:
                async for chunk in upstream.aiter_bytes(chunk_size=128 * 1024):
                    yield chunk
            finally:
                await upstream.aclose()
                await client.aclose()

        return StreamingResponse(body_stream(), media_type=ctype, headers=out_headers)
    except HTTPException:
        raise
    except httpx.TimeoutException as exc:
        await client.aclose()
        raise HTTPException(status_code=504, detail="Waktu koneksi habis saat mengalirkan media.") from exc
    except Exception as exc:
        await client.aclose()
        raise HTTPException(status_code=502, detail="Gagal mengalirkan media dari server sumber.") from exc


@app.post("/api/download")
async def api_download(payload: DownloadRequest) -> dict[str, Any]:
    try:
        job = create_download_job(
            raw_url=payload.url,
            mode=payload.mode,
            format_id=payload.format_id,
            audio_preset=payload.audio_preset,
            include_subs=payload.include_subs,
            sub_lang=payload.sub_lang,
        )
        return job.to_dict()
    except UnsafeURLError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=422, detail=friendly_error_message(exc)) from exc


@app.get("/api/jobs/{job_id}")
async def api_job_status(job_id: str) -> dict[str, Any]:
    job = get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Sesi unduhan tidak ditemukan atau sudah kedaluwarsa.")
    return job.to_dict()


@app.get("/api/jobs/{job_id}/events")
async def api_job_events(job_id: str) -> StreamingResponse:
    job = get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Sesi unduhan tidak ditemukan.")

    async def event_stream():
        last_payload = ""
        for _ in range(900):
            current = get_job(job_id)
            if not current:
                break
            data = current.to_dict()
            encoded = json.dumps(data, ensure_ascii=False)
            if encoded != last_payload:
                last_payload = encoded
                yield f"data: {encoded}\n\n"
            if current.status in ("done", "error"):
                break
            await asyncio.sleep(0.3)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/jobs/{job_id}/file")
async def api_job_file(job_id: str) -> FileResponse:
    job = get_job(job_id)
    if not job or job.status != "done" or not job.file_path:
        raise HTTPException(status_code=404, detail="File belum siap atau sudah kedaluwarsa.")
    safe_path = ensure_within_dir(job.file_path, DOWNLOAD_ROOT)
    if not safe_path.is_file():
        raise HTTPException(status_code=404, detail="File hasil unduhan tidak ditemukan di disk.")
    download_name = job.filename or safe_path.name
    ascii_fallback = download_name.encode("ascii", "ignore").decode("ascii") or "klip_media"
    return FileResponse(
        path=safe_path,
        media_type=job.mime_type,
        headers={
            "Content-Disposition": f"attachment; filename=\"{ascii_fallback}\"; filename*=UTF-8''{quote(download_name)}",
            "X-Content-Type-Options": "nosniff",
        },
    )


@app.get("/api/proxy-image")
async def api_proxy_image(url: str = Query(..., min_length=1, max_length=3072)) -> Response:
    try:
        safe_url = validate_public_url(url, resolve_dns=True)
    except UnsafeURLError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    headers = {
        "User-Agent": DESKTOP_UA,
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=4.0), follow_redirects=True) as client:
            resp = await client.get(safe_url, headers=headers)
            resp.raise_for_status()
            ctype = resp.headers.get("content-type", "").split(";")[0].lower()
            if not ctype.startswith("image/"):
                raise HTTPException(status_code=415, detail="Sumber bukan gambar yang valid.")
            content = resp.content
            if len(content) > 10 * 1024 * 1024:
                raise HTTPException(status_code=413, detail="Ukuran gambar terlalu besar.")
            return Response(
                content=content,
                media_type=ctype,
                headers={"Cache-Control": "public, max-age=1800"},
            )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Gagal memuat gambar preview.") from exc


@app.get("/api/thumbnail")
async def api_download_thumbnail(
    url: str = Query(..., min_length=1, max_length=3072),
    title: str = Query(default="klip_cover", max_length=120),
) -> Response:
    try:
        safe_url = validate_public_url(url, resolve_dns=True)
    except UnsafeURLError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(12.0, connect=4.0), follow_redirects=True) as client:
            resp = await client.get(safe_url, headers={"User-Agent": DESKTOP_UA})
            resp.raise_for_status()
            ctype = resp.headers.get("content-type", "image/jpeg").split(";")[0].lower()
            if not ctype.startswith("image/"):
                raise HTTPException(status_code=415, detail="Sumber bukan gambar yang valid.")
            ext = {"image/png": "png", "image/webp": "webp", "image/gif": "gif"}.get(ctype, "jpg")
            fname = f"{sanitize_filename(title, 'klip_cover')}.{ext}"
            ascii_name = fname.encode("ascii", "ignore").decode("ascii") or f"klip_cover.{ext}"
            return Response(
                content=resp.content[: 15 * 1024 * 1024],
                media_type=ctype,
                headers={
                    "Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(fname)}",
                    "X-Content-Type-Options": "nosniff",
                },
            )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Gagal mengunduh gambar.") from exc


@app.get("/manifest.json", include_in_schema=False)
async def manifest() -> FileResponse:
    return FileResponse(STATIC_DIR / "manifest.json", media_type="application/manifest+json")


@app.get("/sw.js", include_in_schema=False)
async def service_worker() -> FileResponse:
    return FileResponse(
        STATIC_DIR / "sw.js",
        media_type="application/javascript",
        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"},
    )


if STATIC_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
