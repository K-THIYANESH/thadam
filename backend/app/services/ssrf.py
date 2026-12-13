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
