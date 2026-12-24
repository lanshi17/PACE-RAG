"""Safe proxy-environment resolution for httpx-based clients.

httpx 0.28 parses ``NO_PROXY`` entries into URL patterns.  A bracketed IPv6
entry such as ``[::1]`` is valid for curl and common shell environments but
crashes httpx with ``InvalidURL: Invalid port: ':1]'`` before any request is
sent.  Resolve the effective proxy explicitly here, normalize ``NO_PROXY``
matching, and pass an explicit proxy to httpx instead of letting it parse the
environment itself.  Loopback and ``NO_PROXY`` hosts stay direct.
"""

from __future__ import annotations

import ipaddress
import urllib.request
from typing import Any
from urllib.parse import urlparse

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})

__all__ = [
    "LOOPBACK_HOSTS",
    "environment_proxy_url",
    "host_bypasses_proxy",
    "httpx_proxy_options",
    "is_loopback_url",
]


def is_loopback_url(base_url: str | None) -> bool:
    """Return whether the URL host is loopback, without DNS resolution."""
    if not base_url:
        return False
    try:
        return (urlparse(base_url).hostname or "").lower() in LOOPBACK_HOSTS
    except ValueError:
        return False


def _no_proxy_entries() -> list[str]:
    proxies = urllib.request.getproxies()
    return [
        entry.strip().lower()
        for entry in str(proxies.get("no") or "").split(",")
        if entry.strip()
    ]


def _entry_matches(host: str, entry: str) -> bool:
    host = host.lower()
    entry = entry.strip().lower()
    if entry == "*":
        return True
    if "://" in entry:
        entry = entry.split("://", 1)[1]
    if "/" in entry:
        try:
            return ipaddress.ip_address(host) in ipaddress.ip_network(
                entry, strict=False
            )
        except ValueError:
            pass
    if entry.startswith("[") and "]" in entry:
        entry = entry[1 : entry.index("]")]
        # Bracketed IPv6 optionally has a trailing :port after the bracket.
    elif entry.count(":") == 1:
        name, port = entry.rsplit(":", 1)
        if port.isdigit():
            entry = name
    if not entry:
        return False
    if entry == host:
        return True
    if entry.startswith("*.") and (
        host == entry[2:] or host.endswith("." + entry[2:])
    ):
        return True
    if entry.startswith(".") and (
        host == entry[1:] or host.endswith(entry)
    ):
        return True
    return host.endswith("." + entry)


def host_bypasses_proxy(base_url: str | None) -> bool:
    """Check the effective host against NO_PROXY, accepting bracketed IPv6."""
    if not base_url:
        return True
    try:
        host = (urlparse(base_url).hostname or "").lower()
    except ValueError:
        return True
    if not host:
        return True
    if host in LOOPBACK_HOSTS:
        return True
    return any(_entry_matches(host, entry) for entry in _no_proxy_entries())


def environment_proxy_url(base_url: str | None) -> str | None:
    """Resolve the proxy URL for ``base_url`` from standard proxy variables."""
    proxies = urllib.request.getproxies()
    scheme = urlparse(base_url).scheme.lower() if base_url else ""
    ordered = [scheme, "all"] if scheme else ["all"]
    for key in ordered:
        if key not in {"http", "https", "all"}:
            continue
        value = proxies.get(key)
        if value:
            return value if "://" in value else f"http://{value}"
    return None


def httpx_proxy_options(
    base_url: str | None, *, trust_env: bool
) -> dict[str, Any]:
    """Build httpx client proxy kwargs without exposing malformed NO_PROXY parsing."""
    if not trust_env or host_bypasses_proxy(base_url):
        return {"trust_env": False}
    proxy_url = environment_proxy_url(base_url)
    if not proxy_url:
        return {"trust_env": False}
    return {"trust_env": True, "proxy": proxy_url}
