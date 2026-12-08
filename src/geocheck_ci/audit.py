"""Audit orchestration: fetch once, run every check, return one report."""

from __future__ import annotations

import sys
import time
import urllib.parse
from typing import Callable, List, Optional

from .checks import content as content_checks
from .checks import llms as discovery_checks
from .checks import meta as meta_checks
from .checks import robots as robots_checks
from .checks import schema as schema_checks
from .context import AuditContext
from .fetch import DEFAULT_USER_AGENT, Response, fetch, looks_like_html, normalize_url, origin
from .htmlparse import parse_html
from .model import (CATEGORIES, CRITICAL, FAIL, TOOL_NAME, TOOL_VERSION, AuditReport,
                    Finding, PageFacts, utc_now)

CHECK_MODULES = [
    robots_checks,
    discovery_checks,
    schema_checks,
    meta_checks,
    content_checks,
]


def _directory(url: str) -> str:
    """Directory of the audited page, as a path ending in '/'.

    A site can live under a subpath (/blog/, /geo-check/). Its own llms.txt and
    sitemap sit there, and that is the file a reader actually resolves first.
    """
    path = urllib.parse.urlsplit(url).path or "/"
    if not path.endswith("/"):
        path = path.rsplit("/", 1)[0] + "/"
    if path in ("", "/"):
        return "/"
    return path


def _discover(fetcher, site: str, directory: str, name: str, timeout: float,
              user_agent: str):
    """Try the page directory first, then the origin root. Returns (response, scope)."""
    if directory != "/":
        candidate = fetcher(site + directory + name, timeout=timeout, user_agent=user_agent)
        if candidate.status in (200, 401, 403):
            return candidate, "page"
    root = fetcher(site + "/" + name, timeout=timeout, user_agent=user_agent)
    if directory == "/":
        return root, "root"
    return root, "root"


def _robots_sitemaps(response: Optional[Response], site: str) -> List[str]:
    """Absolute sitemap URLs declared with `Sitemap:` in a robots.txt response."""
    if response is None or response.status != 200 or not response.text:
        return []
    found: List[str] = []
    for line in response.text.splitlines():
        line = line.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        if key.strip().lower() != "sitemap":
            continue
        url = value.strip()
        if not url:
            continue
        if url.startswith("//"):
            url = "https:" + url
        elif url.startswith("/"):
            url = site + url
        elif not url.lower().startswith(("http://", "https://")):
            continue
        if url not in found:
            found.append(url)
    return found


def _sitemap_folder(url: str) -> str:
    """Directory a sitemap URL lives in, as a path ending in '/'."""
    path = urllib.parse.urlsplit(url).path or "/"
    if not path.endswith("/"):
        path = path.rsplit("/", 1)[0] + "/"
    return path or "/"


def _discover_sitemap(fetcher, site: str, directory: str, robots: Optional[Response],
                      timeout: float, user_agent: str):
    """Find the sitemap that governs this page. Returns (response, scope).

    A site under a subpath (/hub/, /hub/p/, a GitHub Pages project site) keeps its
    sitemap next to its own pages, not at the origin root. Order: the page directory,
    then every `Sitemap:` URL that robots.txt declares for that subtree, then the
    origin root. Without the middle step a /hub/p/page/ audit reads the root site's
    sitemap and reports the page as missing from a file that was never about it.
    """
    if directory != "/":
        candidate = fetcher(site + directory + "sitemap.xml", timeout=timeout, user_agent=user_agent)
        if candidate.status in (200, 401, 403):
            return candidate, "page"

        hints = _robots_sitemaps(robots, site)
        section = "/" + directory.strip("/").split("/")[0] + "/"
        nested = fetcher(site + section + "robots.txt", timeout=timeout, user_agent=user_agent)
        for url in _robots_sitemaps(nested, site):
            if url not in hints:
                hints.append(url)

        covering = [url for url in hints if _sitemap_folder(url) != "/"
                    and directory.startswith(_sitemap_folder(url))]
        covering.sort(key=lambda url: -len(_sitemap_folder(url)))
        for url in covering:
            candidate = fetcher(url, timeout=timeout, user_agent=user_agent)
            if candidate.status in (200, 401, 403):
                return candidate, "robots"

    return fetcher(site + "/sitemap.xml", timeout=timeout, user_agent=user_agent), "root"


class AuditError(RuntimeError):
    """The page itself could not be audited (DNS, TLS, 4xx/5xx)."""


def _fetch_with_retry(fetcher: Callable[..., Response], url: str, timeout: float,
                      user_agent: str, retries: int, delay: float) -> Response:
    response = fetcher(url, timeout=timeout, user_agent=user_agent)
    attempts = 0
    while attempts < retries and (response.error or (response.status or 0) >= 500):
        attempts += 1
        time.sleep(delay)
        response = fetcher(url, timeout=timeout, user_agent=user_agent)
    return response


def audit(url: str, *, timeout: float = 20.0, user_agent: str = DEFAULT_USER_AGENT,
          fetcher: Callable[..., Response] = fetch, retries: int = 0,
          retry_delay: float = 3.0) -> AuditReport:
    target = normalize_url(url)
    page = _fetch_with_retry(fetcher, target, timeout, user_agent, retries, retry_delay)

    if page.error and not page.status:
        raise AuditError(f"{urllib.parse.urlsplit(target).netloc}: {page.error}")

    status = page.status or 0
    report = AuditReport(url=target, final_url=page.url or target, status=status,
                         fetched_at=utc_now(), tool=TOOL_NAME, version=TOOL_VERSION)

    if status >= 400:
        report.findings.append(Finding(
            id="fetch.status", category="crawler_access", status=FAIL, points=0, max_points=25,
            severity=CRITICAL, title=f"Page answered HTTP {status}",
            detail="Nothing else can be measured until the URL returns 200.",
            fix="Check the deploy: wrong branch, missing trailing slash, or a redirect loop.",
            evidence={"status": status, "final_url": page.url},
        ))
        return report

    if not looks_like_html(page):
        report.findings.append(Finding(
            id="fetch.content_type", category="content", status=FAIL, points=0, max_points=12,
            severity=CRITICAL, title="URL is not an HTML page",
            detail=f"content-type: {page.header('content-type') or 'unknown'}",
            fix="Audit the article URL, not an asset or an API endpoint.",
        ))
        return report

    facts = PageFacts(requested_url=target, final_url=page.url or target, status=status,
                      content_type=page.header("content-type", ""), bytes=len(page.body))
    facts = parse_html(page.text, page.url or target, facts)
    report.facts = facts

    site = origin(page.url or target)
    directory = _directory(page.url or target)
    robots = fetcher(site + "/robots.txt", timeout=timeout, user_agent=user_agent)
    sitemap, _ = _discover_sitemap(fetcher, site, directory, robots, timeout, user_agent)
    llms, llms_scope = _discover(fetcher, site, directory, "llms.txt", timeout, user_agent)
    llms_full, _ = _discover(fetcher, site, directory, "llms-full.txt", timeout, user_agent)
    llms_root = None
    if llms_scope == "page":
        llms_root = fetcher(site + "/llms.txt", timeout=timeout, user_agent=user_agent)

    ctx = AuditContext(
        url=target, final_url=page.url or target, origin=site, page=page, facts=facts,
        robots=robots, sitemap=sitemap, llms=llms, llms_full=llms_full,
        llms_scope=llms_scope, llms_root=llms_root,
        fetcher=fetcher, timeout=timeout,
    )

    for module in CHECK_MODULES:
        for finding in module.run(ctx):
            report.findings.append(finding)

    order = {name: index for index, name in enumerate(CATEGORIES)}
    report.findings.sort(key=lambda f: (order.get(f.category, 99), -f.max_points, f.id))
    return report


def print_summary(report: AuditReport, out=sys.stdout) -> None:
    """Plain text summary used when no reporter file is requested."""
    counts = report.counts()
    print(f"\n  {report.final_url or report.url}", file=out)
    print(f"  score {report.score}/100 ({report.grade})   "
          f"pass {counts['pass']}  warn {counts['warn']}  fail {counts['fail']}  skip {counts['skip']}",
          file=out)
    if report.excluded:
        print(f"  {report.excluded:.0f} point(s) excluded from the denominator (unobservable)", file=out)
    print("", file=out)
