"""URL sanitizer, tracking-parameter stripper, and SSRF-safe shortlink resolver."""

from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import httpx

from .security import UnsafeURLError, validate_public_url

SHORTLINK_HOSTS = {
    "vt.tiktok.com",
    "vm.tiktok.com",
    "t.tiktok.com",
    "youtu.be",
    "t.co",
    "pin.it",
    "fb.watch",
    "l.facebook.com",
    "instagr.am",
    "on.soundcloud.com",
    "b23.tv",
    "dai.ly",
    "redd.it",
    "v.douyin.com",
}

# Tracking query params safe to drop universally
TRACKING_PARAMS_PREFIX = ("utm_", "mtm_", "pk_")
TRACKING_PARAMS_EXACT = {
    "fbclid",
    "gclid",
    "igshid",
    "igsh",
    "tt_from",
    "tt_medium",
    "is_from_webapp",
    "sender_device",
    "sender_web_id",
    "share_id",
    "share_app_id",
    "share_link_id",
    "u_code",
    "timestamp",
    "checksum",
    "sec_uid",
    "sec_user_id",
    "_r",
    "_t",
    "_d",
    "ref",
    "ref_src",
    "ref_url",
    "s",
    "si",
    "feature",
    "source",
    "mbid",
    "spm_id_from",
    "vd_source",
}

BROWSER_UA = (
    "Mozilla/5.0 (Linux; Android 14; Pixel 8) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
)


def strip_tracking_params(url: str) -> str:
    """Remove noisy tracking params while preserving essential media IDs."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if not parsed.query:
        return url

    kept: list[tuple[str, str]] = []
    for k, v in parse_qsl(parsed.query, keep_blank_values=False):
        kl = k.lower()
        if kl.startswith(TRACKING_PARAMS_PREFIX):
            continue
        if kl in TRACKING_PARAMS_EXACT:
            # Keep YouTube timestamp `t` only when user didn't want generic X/Twitter `t`
            if kl == "t" and "youtube" in host:
                kept.append((k, v))
            continue
        # Remove X/Twitter `t` share token
        if kl == "t" and ("x.com" in host or "twitter.com" in host):
            continue
        kept.append((k, v))

    new_query = urlencode(kept, doseq=True)
    return urlunparse(parsed._replace(query=new_query, fragment=""))


def extract_first_url(text: str) -> str:
    """Extract first http(s) URL from shared text payloads (Web Share Target)."""
    if not text:
        return ""
    m = re.search(r"https?://[^\s<>\"']+", text.strip(), re.IGNORECASE)
    return m.group(0).rstrip(".,);") if m else text.strip()


def _is_shortlink(url: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().removeprefix("www.")
    if host in SHORTLINK_HOSTS:
        return True
    if host.endswith(".tiktok.com") and host.split(".")[0] in ("vt", "vm", "t"):
        return True
    return False


async def resolve_canonical_url(raw_url: str, timeout_s: float = 6.0) -> str:
    """Validate URL, resolve shortlink redirects safely, and strip tracking params."""
    extracted = extract_first_url(raw_url)
    url = validate_public_url(extracted, resolve_dns=True)

    # Resolve up to 5 hops manually so every hop is SSRF-checked
    if _is_shortlink(url):
        current = url
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(timeout_s, connect=4.0),
            follow_redirects=False,
            headers={"User-Agent": BROWSER_UA},
        ) as client:
            for _ in range(5):
                resp = None
                try:
                    resp = await client.head(current)
                    if resp.status_code in (405, 403, 400):
                        async with client.stream("GET", current) as g_resp:
                            resp = g_resp
                except httpx.HTTPError:
                    break

                if resp is not None and resp.status_code in (301, 302, 303, 307, 308):
                    loc = resp.headers.get("location")
                    if not loc:
                        break
                    # Handle relative redirect
                    if loc.startswith("/"):
                        p = urlparse(current)
                        loc = f"{p.scheme}://{p.netloc}{loc}"
                    try:
                        current = validate_public_url(loc, resolve_dns=True)
                    except UnsafeURLError:
                        break
                else:
                    break
        url = current

    # Normalize common X/Twitter mirror domains to canonical x.com
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host in ("twitter.com", "www.twitter.com", "mobile.twitter.com", "vxtwitter.com", "fxtwitter.com", "fixupx.com"):
        url = urlunparse(parsed._replace(netloc="x.com"))
    elif host in ("m.youtube.com",):
        url = urlunparse(parsed._replace(netloc="www.youtube.com"))
    elif host == "youtu.be" and parsed.path.strip("/"):
        vid = parsed.path.strip("/").split("/")[0]
        url = f"https://www.youtube.com/watch?v={vid}"

    return strip_tracking_params(url)
