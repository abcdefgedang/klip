"""Security helpers: SSRF guards, URL validation, and safe filename formatting."""

from __future__ import annotations

import ipaddress
import re
import socket
from pathlib import Path
from urllib.parse import urlparse


class UnsafeURLError(ValueError):
    """Raised when a URL fails safety checks (scheme, hostname, or private IP)."""


ALLOWED_SCHEMES = {"http", "https"}
BLOCKED_HOSTNAMES = {"localhost", "metadata.google.internal", "metadata"}


def _is_disallowed_ip(ip_str: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    return (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def validate_public_url(raw_url: str, resolve_dns: bool = True) -> str:
    """Validate that raw_url is a well-formed public http(s) URL."""
    url = (raw_url or "").strip()
    if not url:
        raise UnsafeURLError("Tautan tidak boleh kosong.")
    if len(url) > 2048:
        raise UnsafeURLError("Tautan terlalu panjang (maksimal 2.048 karakter).")

    # Convenience: prepend https:// if the user pasted e.g. tiktok.com/...
    if "://" not in url and "." in url.split("/")[0]:
        url = f"https://{url}"

    parsed = urlparse(url)
    if parsed.scheme.lower() not in ALLOWED_SCHEMES:
        raise UnsafeURLError("Hanya tautan http:// atau https:// yang diizinkan.")

    hostname = (parsed.hostname or "").strip().lower()
    if not hostname:
        raise UnsafeURLError("Format tautan tidak valid.")

    if hostname in BLOCKED_HOSTNAMES or hostname.endswith(".local"):
        raise UnsafeURLError("Akses ke alamat internal tidak diizinkan.")

    # Direct IP literal check
    try:
        ipaddress.ip_address(hostname)
        if _is_disallowed_ip(hostname):
            raise UnsafeURLError("Akses ke IP privat atau lokal tidak diizinkan.")
        return url
    except ValueError:
        pass

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(hostname, parsed.port or 443, proto=socket.IPPROTO_TCP)
        except socket.gaierror:
            # Let upstream extractor report DNS errors cleanly if outside sandbox
            return url
        for info in infos:
            ip_str = info[4][0]
            if _is_disallowed_ip(ip_str):
                raise UnsafeURLError("Alamat tujuan mengarah ke jaringan internal.")

    return url


def sanitize_filename(name: str, fallback: str = "tarik_media") -> str:
    """Strip unsafe path characters while keeping readable Unicode titles."""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    if not cleaned:
        cleaned = fallback
    return cleaned[:120]


def ensure_within_dir(path: Path, parent: Path) -> Path:
    """Ensure resolved path stays strictly inside parent directory."""
    resolved_parent = parent.resolve()
    resolved_path = path.resolve()
    if resolved_parent not in resolved_path.parents and resolved_path != resolved_parent:
        raise ValueError("Path di luar direktori yang diizinkan.")
    return resolved_path
