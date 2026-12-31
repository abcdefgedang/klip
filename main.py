"""Root FastAPI entrypoint for Vercel zero-configuration deployment and local uvicorn."""

from backend.main import app

__all__ = ["app"]
