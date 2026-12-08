"""Shared fixtures: a fake site that answers like an HTTP server."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from geocheck_ci.fetch import Response  # noqa: E402

BASE = "https://example.com"


def response(url: str, status: int = 200, body: str = "", content_type: str = "text/html; charset=utf-8",
             headers: dict = None, error: str = "") -> Response:
    headers = dict(headers or {})
    headers.setdefault("content-type", content_type)
    return Response(url=url, status=status if not error else None,
                    headers={k.lower(): v for k, v in headers.items()},
                    body=body.encode("utf-8"), error=error)


class FakeSite:
    """URL -> Response lookup with a 404 default, shaped like fetch.fetch()."""

    def __init__(self, routes: dict):
        self.routes = dict(routes)
        self.requests = []

    def __call__(self, url: str, timeout: float = 20.0, user_agent: str = "", **kwargs) -> Response:
        self.requests.append(url)
        if url in self.routes:
            value = self.routes[url]
            if isinstance(value, Response):
                return value
            return response(url, **value)
        return response(url, status=404, body="not found", content_type="text/plain")


def page_html(title="Reliable AI search visibility audits", description=None,
              canonical=BASE + "/", body_words=350, jsonld=True, h1="AI search visibility audits",
              lang="en", extra_head="", robots="index,follow", headings=None) -> str:
    description = (description if description is not None else (
        "Check what answer engines receive from a URL: crawler rules, llms.txt structure, "
        "JSON-LD parse results and quotable page structure."
    ))
    headings = headings if headings is not None else [
        (2, "What does an answer engine see?"),
        (2, "How the score is calculated"),
        (3, "Robots rules"),
        (3, "Structured data"),
    ]
    paragraphs = " ".join(
        f"Sentence number {i} explains how a crawler resolves the file and what it does with it."
        for i in range(max(1, body_words // 14))
    )
    heading_html = "".join(f"<h{level}>{text}</h{level}><p>{paragraphs[:180]}</p>"
                           for level, text in headings)
    ld = ""
    if jsonld:
        ld = """
<script type="application/ld+json">
{"@context":"https://schema.org","@graph":[
 {"@type":"Organization","name":"Example Co","url":"https://example.com","logo":"https://example.com/logo.png"},
 {"@type":"WebSite","name":"Example Co","url":"https://example.com"},
 {"@type":"FAQPage","mainEntity":[
   {"@type":"Question","name":"What is llms.txt?","acceptedAnswer":{"@type":"Answer","text":"A curated entry point for language models."}}
 ]}
]}
</script>"""
    return f"""<!doctype html>
<html lang="{lang or ''}">
<head>
<meta charset="utf-8">
<title>{title}</title>
<meta name="description" content="{description}">
<meta name="robots" content="{robots}">
<link rel="canonical" href="{canonical}">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{description}">
<meta property="og:image" content="https://example.com/og.png">
<meta property="og:type" content="website">
<meta name="twitter:card" content="summary_large_image">
<meta property="article:modified_time" content="2026-12-08T09:00:00Z">
{extra_head}
{ld}
</head>
<body>
<nav><a href="/docs">Docs</a> <a href="/pricing">Pricing</a> <a href="/blog">Blog</a></nav>
<main>
<h1>{h1}</h1>
<p>{paragraphs}</p>
{heading_html}
<ul><li>One</li><li>Two</li></ul>
<table><tr><th>Check</th><th>Weight</th></tr><tr><td>Robots</td><td>25</td></tr></table>
<p><a href="/docs/robots">robots rules</a> <a href="/docs/llms">llms.txt</a></p>
</main>
</body>
</html>"""


LLMS_OK = """# Example Co

> Audits and fixes for AI search readiness, with the exact files to copy.

## Docs
- [Robots rules](https://example.com/docs/robots): what each answer-engine crawler reads
- [llms.txt guide](https://example.com/docs/llms): structure and examples

## Tools
- [Audit CLI](https://example.com/cli): run the checks in CI
"""

ROBOTS_OK = """User-agent: *
Allow: /

User-agent: GPTBot
Disallow: /

Sitemap: https://example.com/sitemap.xml
"""

SITEMAP_OK = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://example.com/</loc><lastmod>2026-12-08</lastmod></url>
  <url><loc>https://example.com/docs</loc></url>
</urlset>
"""


def good_site(**overrides) -> FakeSite:
    routes = {
        BASE + "/": dict(body=page_html()),
        BASE + "/robots.txt": dict(body=ROBOTS_OK, content_type="text/plain"),
        BASE + "/llms.txt": dict(body=LLMS_OK, content_type="text/plain; charset=utf-8"),
        BASE + "/llms-full.txt": dict(body="# Example Co\n\n" + ("Full text. " * 400),
                                      content_type="text/plain"),
        BASE + "/sitemap.xml": dict(body=SITEMAP_OK, content_type="application/xml"),
    }
    routes.update(overrides)
    return FakeSite(routes)
