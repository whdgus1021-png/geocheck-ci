"""HTML observation pass.

One tolerant parse collects everything the checks need: metadata, headings,
server-rendered text, JSON-LD blocks and script weight. The parser is stdlib
html.parser so a malformed page cannot crash the build.
"""

from __future__ import annotations

import re
import urllib.parse
from html.parser import HTMLParser
from typing import Dict, List, Optional

from .model import PageFacts

SKIP_TEXT = {"script", "style", "noscript", "template", "svg", "iframe", "canvas"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
        "param", "source", "track", "wbr"}


def _clean(text: str) -> str:
    text = text.replace("\u00a0", " ")
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip()


class _Extractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self._in_title = False
        self.metas: List[Dict[str, str]] = []
        self.links: List[Dict[str, str]] = []
        self.anchors: List[str] = []
        self.headings: List[tuple] = []
        self._heading_level: Optional[int] = None
        self._heading_parts: List[str] = []
        self.text_parts: List[str] = []
        self._skip_depth = 0
        self.lists = 0
        self.tables = 0
        self.jsonld: List[str] = []
        self._in_jsonld = False
        self._jsonld_parts: List[str] = []
        self.html_attrs: Dict[str, str] = {}
        self.script_bytes = 0
        self.has_microdata = False
        self.html_bytes = 0
        self._depth = 0

    # -- tags ------------------------------------------------------------
    def handle_starttag(self, tag: str, attrs) -> None:
        attrs_map = {k.lower(): (v or "") for k, v in attrs}
        self._depth += 1
        if tag == "html":
            self.html_attrs = attrs_map
        if tag == "meta":
            self.metas.append(attrs_map)
        elif tag == "link":
            self.links.append(attrs_map)
        elif tag == "script":
            self.script_bytes += len(attrs_map.get("src", ""))
            if attrs_map.get("type", "").lower() == "application/ld+json":
                self._in_jsonld = True
                self._jsonld_parts = []
            self._skip_depth += 1
        elif tag in SKIP_TEXT and tag != "script":
            self._skip_depth += 1
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._heading_level = int(tag[1])
            self._heading_parts = []
        elif tag == "a":
            self.anchors.append(attrs_map.get("href", ""))
        elif tag in ("ul", "ol"):
            self.lists += 1
        elif tag == "table":
            self.tables += 1
        elif tag == "title":
            self._in_title = True
        if any(k.startswith("item") and k in ("itemscope", "itemtype", "itemprop") for k in attrs_map):
            self.has_microdata = True

    def handle_endtag(self, tag: str) -> None:
        self._depth = max(0, self._depth - 1)
        if tag == "script":
            if self._in_jsonld:
                raw = "".join(self._jsonld_parts).strip()
                if raw:
                    self.jsonld.append(raw)
                self._in_jsonld = False
                self._jsonld_parts = []
            if self._skip_depth:
                self._skip_depth -= 1
        elif tag in SKIP_TEXT and tag != "script":
            if self._skip_depth:
                self._skip_depth -= 1
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6") and self._heading_level is not None:
            text = _clean(" ".join(self._heading_parts))
            if text:
                self.headings.append((self._heading_level, text))
            self._heading_level = None
            self._heading_parts = []
        elif tag == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_jsonld:
            self._jsonld_parts.append(data)
            return
        if self._in_title:
            self.title += data
            return
        if self._heading_level is not None:
            self._heading_parts.append(data)
        if self._skip_depth == 0:
            self.text_parts.append(data)

    # -- derived ---------------------------------------------------------
    def meta_content(self, name: str) -> str:
        name = name.lower()
        for meta in self.metas:
            key = (meta.get("name") or meta.get("property") or "").lower()
            if key == name:
                return _clean(meta.get("content", ""))
        return ""

    def link_rel(self, rel: str) -> List[Dict[str, str]]:
        rel = rel.lower()
        return [l for l in self.links if rel in (l.get("rel", "").lower().split())]


def parse_html(html: str, base_url: str, facts: PageFacts) -> PageFacts:
    parser = _Extractor()
    try:
        parser.feed(html)
        parser.close()
    except Exception:  # pragma: no cover - html.parser is tolerant, this is a belt
        pass

    facts.html_bytes = len(html.encode("utf-8", errors="replace"))
    facts.title = _clean(parser.title)
    facts.description = parser.meta_content("description")
    facts.robots_meta = parser.meta_content("robots")
    facts.lang = (parser.html_attrs.get("lang") or "").strip()
    facts.h1 = [t for (lvl, t) in parser.headings if lvl == 1]
    facts.headings = parser.headings
    facts.lists = parser.lists
    facts.tables = parser.tables
    facts.jsonld_blocks = parser.jsonld
    facts.has_microdata = parser.has_microdata
    facts.script_bytes = parser.script_bytes
    facts.og = {
        k: parser.meta_content(k)
        for k in ("og:title", "og:description", "og:image", "og:type", "og:url")
    }
    facts.twitter = {
        k: parser.meta_content(k)
        for k in ("twitter:card", "twitter:title", "twitter:description", "twitter:image")
    }
    canonical = [l.get("href", "") for l in parser.link_rel("canonical") if l.get("href")]
    facts.canonical = canonical[0].strip() if canonical else ""

    text = _clean(" ".join(parser.text_parts))
    facts.text = text
    facts.word_count = len(re.findall(r"[A-Za-z0-9\u3131-\uD7A3][^\s]*", text))

    parsed_base = urllib.parse.urlsplit(base_url)
    base_host = parsed_base.netloc.lower()
    internal = 0
    total = 0
    for href in parser.anchors:
        href = (href or "").strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        total += 1
        joined = urllib.parse.urlsplit(urllib.parse.urljoin(base_url, href))
        if joined.netloc.lower().replace("www.", "") == base_host.replace("www.", ""):
            internal += 1
    facts.links = total
    facts.internal_links = internal

    dates: List[str] = []
    for meta in parser.metas:
        key = (meta.get("property") or meta.get("name") or meta.get("itemprop") or "").lower()
        if "date" in key or "modified" in key or "published" in key:
            value = meta.get("content", "").strip()
            if value:
                dates.append(value)
    for key in ("dateModified", "datePublished", "dateCreated"):
        match = re.search(r'"%s"\s*:\s*"([^"]+)"' % key, html)
        if match:
            dates.append(match.group(1))
    facts.dates = sorted(set(dates))
    if parser.script_bytes:
        facts.script_bytes = parser.script_bytes
    return facts
