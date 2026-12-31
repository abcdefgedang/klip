"""FastAPI server for klip all-in-one iOS 27 Liquid Glass media downloader."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import yt_dlp
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .extractor import (
    DOWNLOAD_ROOT,
    IS_SERVERLESS,
    AUDIO_PRESETS,
    create_download_job,
    friendly_error_message,
    get_job,
    has_ffmpeg,
    inspect_url,
)
from .platforms import detect_platform, public_platform_catalog
from .security import UnsafeURLError, ensure_within_dir, sanitize_filename, validate_public_url

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

app = FastAPI(title="klip", version="1.2.0", docs_url="/api/docs")


class InspectRequest(BaseModel):
    url: str = Field(..., min_length=1, max_length=2048)


class BatchInspectRequest(BaseModel):
    urls: list[str] = Field(..., min_length=1, max_length=15)


class DownloadRequest(BaseModel):
    url: str = Field(..., min_length=1, max_length=2048)
    mode: str = Field(default="video")
    format_id: str | None = Field(default=None, max_length=80)
    audio_preset: str | None = Field(default="audio_mp3_320", max_length=40)
    include_subs: bool = Field(default=False)
    sub_lang: str | None = Field(default=None, max_length=16)


@app.get("/favicon.ico", include_in_schema=False)
async def favicon() -> Response:
    svg = (
        "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'>"
        "<defs><linearGradient id='g' x1='0' y1='0' x2='1' y2='1'>"
        "<stop offset='0%' stop-color='#2b7fff'/><stop offset='100%' stop-color='#0e9aa7'/>"
        "</linearGradient></defs>"
        "<rect width='32' height='32' rx='10' fill='url(#g)'/>"
        "<path d='M16 9v11m0 0-4.5-4.5M16 20l4.5-4.5' stroke='#fff' stroke-width='2.4' stroke-linecap='round' stroke-linejoin='round' fill='none'/>"
        "</svg>"
    )
    return Response(content=svg, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/api/health")
async def health() -> dict[str, Any]:
    return {
        "ok": True,
        "app": "klip",
        "yt_dlp_version": yt_dlp.version.__version__,
        "extractor_count": len(yt_dlp.extractor.list_extractors()),
        "ffmpeg_available": has_ffmpeg(),
        "serverless": IS_SERVERLESS,
        "audio_presets": AUDIO_PRESETS,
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
    except Exception as exc:
        raise HTTPException(status_code=422, detail=friendly_error_message(exc)) from exc


@app.post("/api/batch")
async def api_batch(payload: BatchInspectRequest) -> dict[str, Any]:
    sem = asyncio.Semaphore(3)

    async def process_one(raw: str) -> dict[str, Any]:
        cleaned = raw.strip()
        if not cleaned:
            return {"url": raw, "ok": False, "error": "Tautan kosong."}
        async with sem:
            try:
                data = await inspect_url(cleaned)
                return {"url": cleaned, "ok": True, "data": data}
            except UnsafeURLError as exc:
                return {"url": cleaned, "ok": False, "error": str(exc), "platform": detect_platform(cleaned)}
            except Exception as exc:
                return {
                    "url": cleaned,
                    "ok": False,
                    "error": friendly_error_message(exc),
                    "platform": detect_platform(cleaned),
                }

    results = await asyncio.gather(*(process_one(u) for u in payload.urls))
    return {"results": results}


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
        for _ in range(900):  # max ~4.5 minutes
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
async def api_proxy_image(url: str = Query(..., min_length=1, max_length=2048)) -> Response:
    try:
        safe_url = validate_public_url(url, resolve_dns=True)
    except UnsafeURLError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    }
    try:
        async with httpx.AsyncClient(timeout=12, follow_redirects=True) as client:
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
    url: str = Query(..., min_length=1, max_length=2048),
    title: str = Query(default="klip_cover", max_length=120),
) -> Response:
    try:
        safe_url = validate_public_url(url, resolve_dns=True)
    except UnsafeURLError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
            resp = await client.get(safe_url, headers={"User-Agent": "Mozilla/5.0"})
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


if STATIC_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
