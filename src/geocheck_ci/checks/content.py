"""Is the substance of the page in the HTML a crawler receives?

Client-rendered sites look complete in a browser and empty to GPTBot. This check
compares server-rendered word count with script weight and reports the SPA shell
case explicitly instead of a vague "thin content" warning.
"""

from __future__ import annotations

from typing import List

from ..context import AuditContext
from ..model import CRITICAL, INFO, MAJOR, MINOR, FAIL, PASS, WARN, Finding

QUESTION_STARTS = ("who", "what", "when", "where", "why", "how", "is", "are", "can",
                   "do", "does", "should", "which", "will", "much", "many")
KO_QUESTION_FRAGMENTS = ("인가요", "일까요", "까요", "나요", "무엇", "어떻게", "왜", "얼마")


def _is_question(text: str) -> bool:
    lowered = text.strip().lower()
    if lowered.endswith("?"):
        return True
    first = lowered.split(" ")[0] if lowered else ""
    if first in QUESTION_STARTS:
        return True
    return any(fragment in text for fragment in KO_QUESTION_FRAGMENTS)


def run(ctx: AuditContext) -> List[Finding]:
    facts = ctx.facts
    findings: List[Finding] = []
    words = facts.word_count

    # ---- server-rendered text ------------------------------------------
    html_kb = facts.html_bytes / 1024 if facts.html_bytes else 0
    script_ratio = (facts.script_bytes / facts.html_bytes) if facts.html_bytes else 0
    shell = words < 120 and ("id=\"root\"" in ctx.page.text or "id=\"app\"" in ctx.page.text
                             or "id=\"__next\"" in ctx.page.text)
    if words >= 300:
        status, points, severity = PASS, 4, INFO
        title = f"{words} words in server HTML"
    elif words >= 120:
        status, points, severity = WARN, 2, MINOR
        title = f"{words} words in server HTML"
    else:
        status, points, severity = FAIL, 0, CRITICAL if shell else MAJOR
        title = ("Client-rendered shell: " + f"{words} words in server HTML" if shell
                 else f"Only {words} words in server HTML")

    detail = f"HTML {html_kb:.0f} KB"
    if script_ratio:
        detail += f", external script references {script_ratio * 100:.0f}% of that"
    if shell:
        detail += ". The browser renders content that the fetched HTML does not contain."

    findings.append(Finding(
        id="content.server_rendered", category="content",
        status=status, points=points, max_points=4, severity=severity,
        title=title, detail=detail,
        fix=(
            "Serve the text in HTML (SSR, SSG or prerender) so every crawler that does not run"
            " JavaScript still receives the article body."
        ) if status != PASS else "",
        evidence={"words": words, "html_kb": round(html_kb, 1), "shell": shell},
    ))

    # ---- headings ------------------------------------------------------
    headings = facts.headings
    h2 = [t for lvl, t in headings if lvl == 2]
    questions = [t for lvl, t in headings if lvl in (2, 3) and _is_question(t)]
    levels = [lvl for lvl, _ in headings]
    skips = sum(1 for a, b in zip(levels, levels[1:]) if b - a > 1)
    points = 0.0
    if h2:
        points += 1.5
    if questions:
        points += 1.5
    elif h2:
        points += 0.5
    ok = bool(h2 and questions)
    findings.append(Finding(
        id="content.headings", category="content",
        status=PASS if ok else WARN, points=points, max_points=3,
        severity=INFO if ok else MINOR,
        title=f"{len(h2)} H2, {len(questions)} question-form heading(s)",
        detail=(f"{skips} heading level skip(s)" if skips else "no heading level skips"),
        fix="" if ok else "Phrase at least one H2 as the question the page answers; that is the unit answer engines extract.",
        evidence={"h2": len(h2), "questions": questions[:8], "skips": skips},
    ))

    # ---- structure -----------------------------------------------------
    structured = facts.lists + facts.tables
    ok = structured > 0
    findings.append(Finding(
        id="content.structure", category="content",
        status=PASS if ok else WARN, points=2 if ok else 0, max_points=2,
        severity=INFO if ok else MINOR,
        title=f"{facts.lists} list(s), {facts.tables} table(s)",
        detail="Lists and tables survive extraction intact; long paragraphs get summarized away.",
        fix="" if ok else "Break key facts into a list or a comparison table.",
    ))

    # ---- freshness -----------------------------------------------------
    dates = facts.dates
    ok = bool(dates)
    findings.append(Finding(
        id="content.freshness", category="content",
        status=PASS if ok else WARN, points=2 if ok else 0, max_points=2,
        severity=INFO if ok else MINOR,
        title=(f"Date signal: {dates[0]}" if dates else "No date signal in the page"),
        detail="Answer engines prefer dated sources for anything time-sensitive.",
        fix="" if ok else "Show an updated date and mark it up with dateModified.",
        evidence={"dates": dates[:5]},
    ))

    # ---- internal links -------------------------------------------------
    ok = facts.internal_links >= 5
    findings.append(Finding(
        id="content.internal_links", category="content",
        status=PASS if ok else WARN, points=1 if ok else 0, max_points=1,
        severity=INFO if ok else MINOR,
        title=f"{facts.internal_links} internal link(s)",
        detail=f"{facts.links} outbound link(s) in total",
        fix="" if ok else "Link related pages by name (not 'click here'); crawlers use the anchor text.",
    ))
    return findings
