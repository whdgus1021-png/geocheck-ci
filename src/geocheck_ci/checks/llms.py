"""llms.txt validation (llmstxt.org) plus sitemap coverage.

Two failure modes matter more than absence: a soft 404 (host returns the site's
HTML for /llms.txt with status 200) and a file that exists but has no H1 or no
links, which is what most generated files look like.
"""

from __future__ import annotations

import re
import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import List, Optional

from ..context import AuditContext
from ..fetch import Response
from ..model import CRITICAL, INFO, MAJOR, MINOR, FAIL, PASS, WARN, Finding


@dataclass
class LlmsTxt:
    present: bool = False
    ok_format: bool = False
    title: str = ""
    summary: str = ""
    sections: int = 0
    links: int = 0
    absolute_links: int = 0
    notes: List[str] = field(default_factory=list)


def _looks_like_html(response: Response) -> bool:
    ctype = response.header("content-type", "").lower()
    head = response.body[:200].lstrip().lower()
    if "html" in ctype:
        return True
    return head.startswith(b"<!doctype html") or head.startswith(b"<html") or head.startswith(b"<head")


def parse_llms(text: str) -> LlmsTxt:
    parsed = LlmsTxt()
    lines = [line.rstrip() for line in text.splitlines()]
    meaningful = [line for line in lines if line.strip()]
    if not meaningful:
        parsed.notes.append("file is empty")
        return parsed

    first = meaningful[0]
    match = re.match(r"^#\s+(.+)$", first)
    if match:
        parsed.title = match.group(1).strip()
    else:
        parsed.notes.append("first line is not an H1 (`# Project name`)")

    for line in meaningful[1:6]:
        if line.startswith(">"):
            parsed.summary = line.lstrip("> ").strip()
            break

    for line in meaningful:
        if re.match(r"^##\s+\S", line):
            parsed.sections += 1

    for line in meaningful:
        for target in re.findall(r"\[[^\]]*\]\(([^)]+)\)", line):
            parsed.links += 1
            if target.startswith("http://") or target.startswith("https://"):
                parsed.absolute_links += 1

    parsed.present = True
    parsed.ok_format = bool(parsed.title) and parsed.links > 0
    if not parsed.summary:
        parsed.notes.append("no `> summary` blockquote under the H1")
    if parsed.links == 0:
        parsed.notes.append("no markdown links")
    if parsed.links and parsed.absolute_links == 0:
        parsed.notes.append("links are relative; llms.txt readers resolve them inconsistently")
    return parsed


def _status_of(response: Optional[Response]) -> int:
    if response is None:
        return 0
    return response.status or 0


def run(ctx: AuditContext) -> List[Finding]:
    findings: List[Finding] = []
    url = ctx.origin + "/llms.txt"

    # ---- llms.txt ------------------------------------------------------
    llms = ctx.llms
    status = _status_of(llms)
    parsed = LlmsTxt()

    if llms is not None and not llms.error and status == 200 and not _looks_like_html(llms):
        parsed = parse_llms(llms.text)

    if llms is not None and not llms.error and status == 200 and _looks_like_html(llms):
        findings.append(Finding(
            id="llms.soft_404",
            category="discovery",
            status=FAIL,
            points=0,
            max_points=8,
            severity=MAJOR,
            title="llms.txt returns the site's HTML (soft 404)",
            detail=f"{url} answers 200 with a text/html body, so crawlers read a page instead of a file list.",
            fix="Return a 404 for /llms.txt until the real file exists, or add the file to the static root.",
            evidence={"status": 200, "content_type": llms.header("content-type")},
        ))
    elif status == 404 or status == 410:
        findings.append(Finding(
            id="llms.missing",
            category="discovery",
            status=FAIL,
            points=0,
            max_points=8,
            severity=MAJOR,
            title="No llms.txt",
            detail=f"{url} is a 404. Answer engines have no curated entry point for your content.",
            fix="Publish /llms.txt: H1, one-line blockquote summary, then ## sections of `- [Title](url): note` links.",
            evidence={"status": status},
        ))
    elif llms is not None and not llms.error and status and status not in (200, 404, 410):
        findings.append(Finding(
            id="llms.missing",
            category="discovery",
            status=WARN,
            points=0,
            max_points=8,
            severity=MINOR,
            title=f"llms.txt is not readable (HTTP {status})",
            detail="A blocked llms.txt is not the same as a missing one, and neither earns points.",
            fix="Serve /llms.txt as a static file without auth or bot rules in front of it.",
        ))
    elif llms is not None and llms.error:
        findings.append(Finding(
            id="llms.missing",
            category="discovery",
            status=WARN,
            points=0,
            max_points=8,
            severity=MINOR,
            title="llms.txt could not be fetched",
            detail=llms.error,
            fix="",
        ))
    elif status == 200:
        # File exists, judge its shape.
        points = 0.0
        if parsed.title:
            points += 3
        if parsed.summary:
            points += 1
        if parsed.links >= 3:
            points += 3
        elif parsed.links:
            points += 1
        if parsed.sections >= 2:
            points += 1
        ok = parsed.ok_format and parsed.links >= 3
        findings.append(Finding(
            id="llms.format",
            category="discovery",
            status=PASS if ok else WARN,
            points=points,
            max_points=8,
            severity=INFO if ok else MINOR,
            title=("llms.txt is well formed" if ok else "llms.txt is present but thin"),
            detail=(
                f"title={parsed.title!r}, sections={parsed.sections}, links={parsed.links}"
                + (f"; issues: {', '.join(parsed.notes)}" if parsed.notes else "")
            ),
            fix=(
                "Keep the H1 and blockquote, then add a ## section per audience with 3-10 absolute"
                " links to the pages you want cited, each with a one-line description."
            ),
            evidence={
                "title": parsed.title,
                "summary": parsed.summary,
                "sections": parsed.sections,
                "links": parsed.links,
                "absolute_links": parsed.absolute_links,
            },
        ))
        findings.append(Finding(
            id="llms.link_quality",
            category="discovery",
            status=PASS if parsed.absolute_links >= 3 else WARN,
            points=4.0 if parsed.absolute_links >= 3 else (2.0 if parsed.absolute_links else 0.0),
            max_points=4,
            severity=INFO if parsed.absolute_links >= 3 else MINOR,
            title=f"{parsed.absolute_links} absolute link(s) in llms.txt",
            detail="Relative links break when a reader joins the list against a different base URL.",
            fix="Use absolute https:// URLs for every entry.",
        ))
    else:
        findings.append(Finding(
            id="llms.missing",
            category="discovery",
            status=SKIPPED,
            points=0,
            max_points=8,
            severity=MINOR,
            title="llms.txt not evaluated",
            detail="No response was available.",
            fix="",
        ))

    # ---- llms-full.txt -------------------------------------------------
    full = ctx.llms_full
    full_status = _status_of(full)
    if full is not None and not full.error and full_status == 200 and not _looks_like_html(full):
        size = len(full.body)
        ok = size > 1024
        findings.append(Finding(
            id="llms.full",
            category="discovery",
            status=PASS if ok else WARN,
            points=3.0 if ok else 1.0,
            max_points=3,
            severity=INFO if ok else MINOR,
            title=f"llms-full.txt present ({size:,} bytes)",
            detail="Full-text variant available for agents that need the whole corpus.",
            fix="Keep it in sync with the pages listed in llms.txt.",
        ))
    else:
        findings.append(Finding(
            id="llms.full",
            category="discovery",
            status=WARN,
            points=0,
            max_points=3,
            severity=MINOR,
            title="No llms-full.txt",
            detail="Optional, but the compressed full text is what long-context agents read when they need substance.",
            fix="Generate /llms-full.txt from the pages in llms.txt (title, URL, body) and regenerate on deploy.",
        ))

    # ---- sitemap -------------------------------------------------------
    findings.extend(_sitemap_findings(ctx))
    return findings


SKIPPED = "skip"


def _parse_sitemap(text: str):
    try:
        root = ET.fromstring(text.encode("utf-8", errors="replace"))
    except ET.ParseError as exc:
        return None, f"XML parse error: {exc}"
    namespace = ""
    if root.tag.startswith("{"):
        namespace = root.tag.split("}")[0] + "}"
    kind = root.tag.replace(namespace, "")
    urls = []
    for node in root.iter():
        if node.tag.replace(namespace, "") == "loc" and node.text:
            urls.append(node.text.strip())
    return (kind, urls), ""


def _sitemap_findings(ctx: AuditContext) -> List[Finding]:
    budget = 5.0
    response = ctx.sitemap
    status = _status_of(response)
    if response is None or (response.error and not status):
        return [Finding(
            id="sitemap.missing",
            category="discovery",
            status=WARN,
            points=0,
            max_points=budget,
            severity=MINOR,
            title="sitemap.xml could not be fetched",
            detail=response.error if response else "",
            fix="",
        )]

    if status != 200:
        return [Finding(
            id="sitemap.missing",
            category="discovery",
            status=FAIL,
            points=0,
            max_points=budget,
            severity=MAJOR,
            title=f"No sitemap.xml (HTTP {status})",
            detail="Discovery depends on your internal links alone.",
            fix="Publish /sitemap.xml and reference it from robots.txt.",
            evidence={"status": status},
        )]

    parsed, error = _parse_sitemap(response.text)
    if parsed is None:
        return [Finding(
            id="sitemap.invalid",
            category="discovery",
            status=FAIL,
            points=0,
            max_points=budget,
            severity=MAJOR,
            title="sitemap.xml is not valid XML",
            detail=error,
            fix="Validate the sitemap; a trailing comma or unescaped & is the usual cause.",
        )]

    kind, urls = parsed
    if kind not in ("urlset", "sitemapindex"):
        return [Finding(
            id="sitemap.invalid",
            category="discovery",
            status=WARN,
            points=0,
            max_points=budget,
            severity=MINOR,
            title=f"sitemap.xml root is <{kind}>",
            detail="Expected <urlset> or <sitemapindex>.",
            fix="Use the sitemaps.org schema.",
        )]

    if kind == "sitemapindex":
        return [Finding(
            id="sitemap.index",
            category="discovery",
            status=PASS,
            points=budget,
            max_points=budget,
            severity=INFO,
            title=f"Sitemap index with {len(urls)} child sitemap(s)",
            detail="Child sitemaps are not expanded by this run.",
            fix="",
            evidence={"children": urls[:20]},
        )]

    target = (ctx.final_url or ctx.url).rstrip("/")
    listed = any(u.rstrip("/") == target for u in urls)
    if not urls:
        return [Finding(
            id="sitemap.empty",
            category="discovery",
            status=FAIL,
            points=0,
            max_points=budget,
            severity=MAJOR,
            title="sitemap.xml lists no URLs",
            detail="",
            fix="Populate the sitemap at build time.",
        )]

    points = budget * (0.6 + 0.4 * (1 if listed else 0))
    return [Finding(
        id="sitemap.covers_page",
        category="discovery",
        status=PASS if listed else WARN,
        points=points,
        max_points=budget,
        severity=INFO if listed else MINOR,
        title=(f"{len(urls)} URLs in sitemap.xml, this page included"
               if listed else f"{len(urls)} URLs in sitemap.xml, this page missing"),
        detail="Sitemap coverage is the cheapest way to get a new page crawled the same day.",
        fix="" if listed else "Add this URL to the sitemap generator's route list.",
        evidence={"urls": len(urls), "listed": listed},
    )]
