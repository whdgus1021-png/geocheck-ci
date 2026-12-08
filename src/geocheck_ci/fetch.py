"""HTTP fetching with no third-party dependencies.

CI runners are often behind proxies and corporate TLS appliances. urllib honours
HTTPS_PROXY/NO_PROXY and the system trust store, which is what a build machine
expects, and keeps the package dependency-free so the GitHub Action install step
stays under a second.
"""

from __future__ import annotations

import gzip
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Dict, Optional

from .model import TOOL_NAME, TOOL_VERSION

DEFAULT_USER_AGENT = (
    f"{TOOL_NAME}/{TOOL_VERSION} (+https://github.com/whdgus1021-png/geocheck-ci)"
)
MAX_BYTES = 4_000_000


@dataclass
class Response:
    url: str
    status: Optional[int] = None
    headers: Dict[str, str] = field(default_factory=dict)
    body: bytes = b""
    error: str = ""
    elapsed_ms: int = 0

    @property
    def ok(self) -> bool:
        return self.status is not None and 200 <= self.status < 300

    @property
    def text(self) -> str:
        charset = "utf-8"
        ctype = self.headers.get("content-type", "")
        for part in ctype.split(";")[1:]:
            key, _, value = part.strip().partition("=")
            if key.lower() == "charset" and value:
                charset = value.strip("\"'")
                break
        try:
            return self.body.decode(charset, errors="replace")
        except LookupError:
            return self.body.decode("utf-8", errors="replace")

    def header(self, name: str, default: str = "") -> str:
        return self.headers.get(name.lower(), default)


def normalize_url(url: str) -> str:
    """Add a scheme to a bare host and refuse anything that is not http(s)."""
    url = (url or "").strip()
    if not url:
        raise ValueError("empty URL")
    if "://" not in url:
        url = "https://" + url
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"unsupported scheme: {parsed.scheme}")
    if not parsed.netloc:
        raise ValueError(f"missing host: {url}")
    return urllib.parse.urlunsplit(parsed._replace(fragment=""))


def origin(url: str) -> str:
    parsed = urllib.parse.urlsplit(url)
    return f"{parsed.scheme}://{parsed.netloc}"


def fetch(url: str, timeout: float = 20.0, user_agent: str = DEFAULT_USER_AGENT,
          method: str = "GET", extra_headers: Optional[Dict[str, str]] = None) -> Response:
    headers = {
        "User-Agent": user_agent,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en;q=0.9,*;q=0.5",
        "Accept-Encoding": "identity",
        "Connection": "close",
    }
    if extra_headers:
        headers.update(extra_headers)
    request = urllib.request.Request(url, headers=headers, method=method)
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            body = resp.read(MAX_BYTES)
            elapsed = int((time.monotonic() - started) * 1000)
            return Response(
                url=resp.geturl(),
                status=getattr(resp, "status", resp.getcode()),
                headers={k.lower(): v for k, v in resp.headers.items()},
                body=body,
                elapsed_ms=elapsed,
            )
    except urllib.error.HTTPError as exc:  # 4xx/5xx still carry a status
        body = b""
        try:
            body = exc.read(MAX_BYTES)
        except Exception:  # pragma: no cover - body already consumed
            pass
        elapsed = int((time.monotonic() - started) * 1000)
        return Response(
            url=getattr(exc, "url", url),
            status=exc.code,
            headers={k.lower(): v for k, v in (exc.headers or {}).items()},
            body=body,
            elapsed_ms=elapsed,
        )
    except urllib.error.URLError as exc:
        return Response(url=url, error=str(exc.reason), elapsed_ms=int((time.monotonic() - started) * 1000))
    except (TimeoutError, OSError) as exc:
        return Response(url=url, error=str(exc) or exc.__class__.__name__,
                        elapsed_ms=int((time.monotonic() - started) * 1000))
    except ValueError as exc:  # malformed URL
        return Response(url=url, error=str(exc), elapsed_ms=int((time.monotonic() - started) * 1000))


def parse_content_type(response: Response) -> str:
    return response.header("content-type", "").split(";")[0].strip().lower()


def looks_like_html(response: Response) -> bool:
    ctype = parse_content_type(response)
    if ctype:
        return "html" in ctype
    head = response.body[:512].lstrip().lower()
    return head.startswith(b"<!doctype html") or head.startswith(b"<html")


def ungzip(response: Response) -> Response:
    if response.header("content-encoding", "").lower() == "gzip" and response.body[:2] == b"\x1f\x8b":
        try:
            response.body = gzip.decompress(response.body)
        except OSError:
            pass
    return response
