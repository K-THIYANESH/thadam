import ipaddress
import socket
from urllib.parse import urljoin, urlparse

import httpx

from ..core.config import get_settings

settings = get_settings()


class SSRFBlockedError(ValueError):
    """Raised when a URL targets an unsafe or disallowed network location."""


def _is_unsafe_ip(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or str(ip).startswith("169.254.")
    )


def validate_public_url(url: str) -> str:
    """Validate that URL uses http(s) and resolves only to public IP addresses."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"}:
        raise SSRFBlockedError("Only http and https URLs are permitted.")
    if not parsed.hostname:
        raise SSRFBlockedError("URL must contain a valid hostname.")
    if parsed.username or parsed.password:
        raise SSRFBlockedError("Embedded URL credentials are not allowed.")

    host = parsed.hostname.lower()
    if host in {"localhost", "localhost.localdomain", "metadata.google.internal"}:
        raise SSRFBlockedError(f"Host '{host}' is blocked by SSRF policy.")

    try:
        ipaddress.ip_address(host)
        if _is_unsafe_ip(host):
            raise SSRFBlockedError(f"IP address '{host}' is in a restricted range.")
    except ValueError:
        try:
            infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            raise SSRFBlockedError(f"Could not resolve hostname '{host}': {exc}") from exc
        if not infos:
            raise SSRFBlockedError(f"No DNS records returned for '{host}'.")
        for info in infos:
            resolved_ip = info[4][0]
            if _is_unsafe_ip(resolved_ip):
                raise SSRFBlockedError(f"Resolved IP '{resolved_ip}' for '{host}' is in a restricted range.")
    return parsed.geturl()


def safe_fetch_url(
    url: str,
    max_bytes: int | None = None,
    timeout_seconds: float = 12.0,
    max_redirects: int = 3,
) -> tuple[bytes, str, str]:
    """Fetch an external URL safely with SSRF checks on every redirect hop."""
    cap = max_bytes or settings.max_url_fetch_bytes
    current_url = validate_public_url(url)
    headers = {"User-Agent": "THADAM-Forensic-Fetcher/2.0 (+https://thadam.local)"}

    with httpx.Client(timeout=timeout_seconds, follow_redirects=False) as client:
        for _ in range(max_redirects + 1):
            validate_public_url(current_url)
            with client.stream("GET", current_url, headers=headers) as resp:
                if resp.status_code in {301, 302, 303, 307, 308}:
                    location = resp.headers.get("location")
                    if not location:
                        raise SSRFBlockedError("Redirect response missing Location header.")
                    current_url = urljoin(current_url, location)
                    continue
                resp.raise_for_status()
                content_type = (resp.headers.get("content-type") or "application/octet-stream").split(";")[0].strip().lower()
                chunks: list[bytes] = []
                total = 0
                for chunk in resp.iter_bytes(chunk_size=65536):
                    total += len(chunk)
                    if total > cap:
                        raise ValueError(f"Remote content exceeds maximum allowed fetch size ({cap} bytes).")
                    chunks.append(chunk)
                return b"".join(chunks), content_type, current_url

    raise SSRFBlockedError("Maximum redirect hops exceeded.")


def extract_webpage_metadata(html_bytes: bytes, base_url: str) -> dict[str, object]:
    """Extract title, author, publish date, main text snippet, and embedded image URLs from HTML."""
    import re
    from html import unescape

    text = html_bytes[:500_000].decode("utf-8", errors="replace")
    parsed = urlparse(base_url)

    title_m = re.search(r"<title[^>]*>(.*?)</title>", text, flags=re.I | re.S)
    title = unescape(re.sub(r"\s+", " ", title_m.group(1))).strip() if title_m else ""

    def _meta(name: str) -> str:
        m = re.search(
            rf'<meta[^>]+(?:name|property)=["\']{re.escape(name)}["\'][^>]+content=["\'](.*?)["\']',
            text,
            flags=re.I | re.S,
        )
        if not m:
            m = re.search(
                rf'<meta[^>]+content=["\'](.*?)["\'][^>]+(?:name|property)=["\']{re.escape(name)}["\']',
                text,
                flags=re.I | re.S,
            )
        return unescape(m.group(1)).strip() if m else ""

    author = _meta("author") or _meta("article:author")
    published = _meta("article:published_time") or _meta("publish_date") or _meta("date")
    description = _meta("og:description") or _meta("description")
    og_image = _meta("og:image")

    # Strip scripts/styles and extract clean text snippet
    clean = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", text, flags=re.I | re.S)
    clean = re.sub(r"<[^>]+>", " ", clean)
    clean = unescape(re.sub(r"\s+", " ", clean)).strip()

    img_urls: list[str] = []
    if og_image:
        img_urls.append(urljoin(base_url, og_image))
    for m in re.finditer(r'<img[^>]+src=["\']([^"\']+)["\']', text, flags=re.I):
        u = urljoin(base_url, m.group(1).strip())
        if u.startswith(("http://", "https://")) and u not in img_urls:
            img_urls.append(u)
        if len(img_urls) >= 5:
            break

    return {
        "url": base_url,
        "domain": parsed.hostname or "",
        "is_https": parsed.scheme == "https",
        "title": title,
        "author": author,
        "published_date": published,
        "description": description,
        "text_excerpt": clean[:1500],
        "image_urls": img_urls,
    }
