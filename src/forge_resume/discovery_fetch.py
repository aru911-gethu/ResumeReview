"""UC-07: the one way discovery reaches the network. HTTPS GET to allowlisted hosts only.

Rules (PRD JD-02, OD-10; TECHNICAL-DESIGN §9.3): https only, exact host allowlist, every resolved address must
be global, at most 3 redirects each re-checked, size and time limits, an honest User-Agent, no cookies and no
proxies (http.client never consults proxy environment variables). Residual risk: the address is checked, then
http.client resolves again when it connects; hosts are fixed official API hosts, which limits rebinding risk.
"""

from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
from urllib.parse import urlencode, urljoin, urlsplit

USER_AGENT = "forge-resume/0.1 (personal job search; local)"
MAX_REDIRECTS = 3


class FetchError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def uses_proxies() -> bool:
    """Always False: requests go through http.client directly, which ignores HTTP(S)_PROXY settings."""
    return False


def _resolve(host: str) -> list[str]:
    try:
        return sorted({info[4][0] for info in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)})
    except socket.gaierror:
        raise FetchError("network_error") from None


def _open(url: str, headers: dict, timeout: float):
    parts = urlsplit(url)
    conn = http.client.HTTPSConnection(parts.hostname, parts.port or 443, timeout=timeout,
                                       context=ssl.create_default_context())
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query
    conn.request("GET", path, headers=headers)
    return conn.getresponse()


def _check(url: str, allowed_hosts) -> None:
    parts = urlsplit(url)
    if parts.scheme != "https":
        raise FetchError("scheme_not_allowed")
    if not parts.hostname or parts.hostname.lower() not in {h.lower() for h in allowed_hosts}:
        raise FetchError("host_not_allowed")
    for address in _resolve(parts.hostname):
        if not ipaddress.ip_address(address.split("%")[0]).is_global:
            raise FetchError("private_address")


def safe_get(url: str, *, allowed_hosts, params: dict | None = None, timeout: float = 15,
             max_bytes: int = 2_000_000) -> bytes:
    if params:
        url = f"{url}?{urlencode(params)}"
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    for _ in range(MAX_REDIRECTS + 1):
        _check(url, allowed_hosts)
        try:
            response = _open(url, headers, timeout)
        except (socket.timeout, TimeoutError):
            raise FetchError("timeout") from None
        except OSError:
            raise FetchError("network_error") from None
        try:
            status = response.status
            if status in (301, 302, 303, 307, 308):
                location = response.headers.get("Location")
                if not location:
                    raise FetchError(f"http_{status}")
                url = urljoin(url, location)
                continue
            if status >= 400:
                raise FetchError(f"http_{status}")
            body = response.read(max_bytes + 1)
        except (socket.timeout, TimeoutError):
            raise FetchError("timeout") from None
        finally:
            response.close()
        if len(body) > max_bytes:
            raise FetchError("too_large")
        return body
    raise FetchError("too_many_redirects")
