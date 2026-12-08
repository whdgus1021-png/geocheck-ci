"""Title, description, canonical, social cards, language, noindex."""

from __future__ import annotations

import urllib.parse
from typing import List

from ..context import AuditContext
from ..model import CRITICAL, INFO, MAJOR, MINOR, FAIL, PASS, WARN, Finding


def _points(ok: bool, budget: float) -> float:
    return budget if ok else 0.0


def run(ctx: AuditContext) -> List[Finding]:
    facts = ctx.facts
    findings: List[Finding] = []

    # ---- title ---------------------------------------------------------
    title = facts.title
    length = len(title)
    if not title:
        findings.append(Finding(
            id="meta.title", category="metadata", status=FAIL, points=0, max_points=3,
            severity=MAJOR, title="No <title>",
            detail="Answer engines use the title as the citation label.",
            fix="Add a unique title: primary phrase first, brand last.",
        ))
    else:
        ok = 10 <= length <= 65
        findings.append(Finding(
            id="meta.title", category="metadata",
            status=PASS if ok else WARN, points=_points(ok, 3), max_points=3,
            severity=INFO if ok else MINOR,
            title=f"Title is {length} characters",
            detail=title,
            fix="" if ok else "Keep the title between 10 and 65 characters; the tail is cut in result lists.",
            evidence={"title": title, "length": length},
        ))

    # ---- description ---------------------------------------------------
    description = facts.description
    dlen = len(description)
    if not description:
        findings.append(Finding(
            id="meta.description", category="metadata", status=FAIL, points=0, max_points=3,
            severity=MAJOR, title="No meta description",
            detail="This is the sentence most often reused as the answer snippet.",
            fix="Add a 50-160 character description that states what the page answers.",
        ))
    else:
        ok = 50 <= dlen <= 160
        findings.append(Finding(
            id="meta.description", category="metadata",
            status=PASS if ok else WARN, points=_points(ok, 3), max_points=3,
            severity=INFO if ok else MINOR,
            title=f"Meta description is {dlen} characters",
            detail=description,
            fix="" if ok else "Aim for 50-160 characters. Longer text is truncated mid-sentence.",
            evidence={"length": dlen},
        ))

    # ---- canonical -----------------------------------------------------
    canonical = facts.canonical
    if not absolute_ok(canonical):
        findings.append(Finding(
            id="meta.canonical", category="metadata", status=FAIL, points=0, max_points=3,
            severity=MAJOR,
            title=("No canonical URL" if not canonical else "Canonical is not an absolute URL"),
            detail=canonical or "Duplicate URLs split citations between variants.",
            fix="Emit <link rel=\"canonical\" href=\"https://...\"> with the https URL you want cited.",
        ))
    else:
        matches = same_page(canonical, ctx.final_url or ctx.url)
        findings.append(Finding(
            id="meta.canonical", category="metadata",
            status=PASS if matches else WARN, points=3 if matches else 1.5, max_points=3,
            severity=INFO if matches else MINOR,
            title=("Canonical points at this page" if matches else "Canonical points elsewhere"),
            detail=canonical,
            fix="" if matches else "Point the canonical at the URL actually served, or at the preferred variant deliberately.",
            evidence={"canonical": canonical},
        ))

    # ---- social cards --------------------------------------------------
    required = {"og:title": facts.og.get("og:title"), "og:description": facts.og.get("og:description"),
                "og:image": facts.og.get("og:image")}
    present = [key for key, value in required.items() if value]
    ok = len(present) == len(required)
    findings.append(Finding(
        id="meta.opengraph", category="metadata",
        status=PASS if ok else WARN, points=3.0 * len(present) / 3, max_points=3,
        severity=INFO if ok else MINOR,
        title=f"Open Graph: {len(present)}/3 required tags",
        detail=("missing: " + ", ".join(k for k in required if k not in present)) if not ok else "",
        fix="" if ok else "Add og:title, og:description and an absolute og:image (1200x630).",
        evidence={"present": present, "twitter_card": facts.twitter.get("twitter:card", "")},
    ))

    # ---- language ------------------------------------------------------
    lang = facts.lang
    findings.append(Finding(
        id="meta.lang", category="metadata",
        status=PASS if lang else FAIL, points=_points(bool(lang), 2), max_points=2,
        severity=INFO if lang else MINOR,
        title=(f"html lang=\"{lang}\"" if lang else "No html lang attribute"),
        detail="Language is a ranking and routing signal for multilingual answer engines.",
        fix="" if lang else 'Set <html lang="en"> (or the page language) on every template.',
    ))

    # ---- headings ------------------------------------------------------
    h1s = facts.h1
    ok = len(h1s) == 1
    findings.append(Finding(
        id="meta.h1", category="metadata",
        status=PASS if ok else FAIL, points=_points(ok, 2), max_points=2,
        severity=INFO if ok else MINOR,
        title=(f"One H1: {h1s[0][:90]}" if ok else f"{len(h1s)} H1 elements"),
        detail="" if ok else "Exactly one H1 gives the page a single subject line.",
        fix="" if ok else "Use one H1 per page and demote the rest to H2.",
        evidence={"h1": h1s},
    ))

    # ---- indexability --------------------------------------------------
    robots_meta = facts.robots_meta.lower()
    x_robots = ctx.page.header("x-robots-tag", "").lower()
    blocked = "noindex" in robots_meta or "noindex" in x_robots
    findings.append(Finding(
        id="meta.indexable", category="metadata",
        status=FAIL if blocked else PASS, points=0 if blocked else 2, max_points=2,
        severity=CRITICAL if blocked else INFO,
        title=("Page is noindex" if blocked else "Page is indexable"),
        detail=(f"robots meta: {facts.robots_meta}" if facts.robots_meta else "")
        + (f" X-Robots-Tag: {x_robots}" if x_robots else ""),
        fix="Remove noindex before this URL is meant to be cited." if blocked else "",
    ))
    return findings


def absolute_ok(url: str) -> bool:
    if not url:
        return False
    parsed = urllib.parse.urlsplit(url)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def same_page(a: str, b: str) -> bool:
    pa, pb = urllib.parse.urlsplit(a), urllib.parse.urlsplit(b)
    return (pa.netloc.lower().replace("www.", "") == pb.netloc.lower().replace("www.", "")
            and (pa.path or "/").rstrip("/") == (pb.path or "/").rstrip("/"))
