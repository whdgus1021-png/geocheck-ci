from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Optional

from .fetch import Response
from .model import PageFacts


@dataclass
class AuditContext:
    """Everything the checks may look at, already fetched once."""

    url: str
    final_url: str
    origin: str
    page: Response
    facts: PageFacts
    robots: Optional[Response] = None
    sitemap: Optional[Response] = None
    llms: Optional[Response] = None
    llms_full: Optional[Response] = None
    llms_scope: str = "root"           # where the chosen llms.txt lives: "page" or "root"
    llms_root: Optional[Response] = None  # the origin-level file, when the page-level one won
    fetcher: Optional[Callable[..., Response]] = None
    timeout: float = 20.0

    def get(self, url: str) -> Response:
        assert self.fetcher is not None
        return self.fetcher(url, timeout=self.timeout)
