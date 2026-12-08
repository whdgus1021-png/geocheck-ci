"""Core data model for geocheck-ci.

Every check produces a Finding. Findings carry their own points and the maximum
they could have earned, so the score denominator is always the work that was
actually observable instead of a hard-coded 100 (a blocked robots.txt must not
silently count as full marks).
"""

from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional

TOOL_NAME = "geocheck-ci"
TOOL_VERSION = "1.0.0"

PASS = "pass"
WARN = "warn"
FAIL = "fail"
SKIP = "skip"

CRITICAL = "critical"
MAJOR = "major"
MINOR = "minor"
INFO = "info"

CATEGORIES: List[str] = [
    "crawler_access",
    "discovery",
    "structured_data",
    "metadata",
    "content",
]

CATEGORY_LABELS: Dict[str, str] = {
    "crawler_access": "AI crawler access",
    "discovery": "Discovery files",
    "structured_data": "Structured data",
    "metadata": "Page metadata",
    "content": "Content extractability",
}

CATEGORY_BUDGET: Dict[str, int] = {
    "crawler_access": 25,
    "discovery": 20,
    "structured_data": 25,
    "metadata": 18,
    "content": 12,
}


@dataclass
class Finding:
    id: str
    category: str
    status: str
    points: float
    max_points: float
    severity: str
    title: str
    detail: str = ""
    fix: str = ""
    evidence: Dict[str, Any] = field(default_factory=dict)

    @property
    def ratio(self) -> float:
        if self.max_points <= 0:
            return 0.0
        return self.points / self.max_points

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["ratio"] = round(self.ratio, 3)
        return data


@dataclass
class PageFacts:
    """Raw observations about the audited page that more than one check needs."""

    requested_url: str
    final_url: str = ""
    status: int = 0
    content_type: str = ""
    bytes: int = 0
    title: str = ""
    description: str = ""
    canonical: str = ""
    lang: str = ""
    robots_meta: str = ""
    h1: List[str] = field(default_factory=list)
    headings: List[tuple] = field(default_factory=list)  # (level, text)
    text: str = ""
    word_count: int = 0
    links: int = 0
    internal_links: int = 0
    lists: int = 0
    tables: int = 0
    jsonld_blocks: List[str] = field(default_factory=list)
    has_microdata: bool = False
    og: Dict[str, str] = field(default_factory=dict)
    twitter: Dict[str, str] = field(default_factory=dict)
    script_bytes: int = 0
    html_bytes: int = 0
    dates: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data.pop("jsonld_blocks", None)
        data.pop("text", None)
        return data


@dataclass
class AuditReport:
    url: str
    final_url: str = ""
    status: int = 0
    fetched_at: str = ""
    tool: str = TOOL_NAME
    version: str = TOOL_VERSION
    findings: List[Finding] = field(default_factory=list)
    facts: Optional[PageFacts] = None

    # ---- scoring -------------------------------------------------------
    def _totals(self) -> tuple:
        awarded = 0.0
        possible = 0.0
        excluded = 0.0
        for f in self.findings:
            if f.status == SKIP:
                excluded += f.max_points
                continue
            awarded += f.points
            possible += f.max_points
        return awarded, possible, excluded

    @property
    def awarded(self) -> float:
        return round(self._totals()[0], 1)

    @property
    def possible(self) -> float:
        return round(self._totals()[1], 1)

    @property
    def excluded(self) -> float:
        return round(self._totals()[2], 1)

    @property
    def score(self) -> int:
        awarded, possible, _ = self._totals()
        if possible <= 0:
            return 0
        return int(round(100 * awarded / possible))

    @property
    def grade(self) -> str:
        score = self.score
        if score >= 90:
            return "A"
        if score >= 80:
            return "B"
        if score >= 65:
            return "C"
        if score >= 45:
            return "D"
        return "F"

    def category_score(self, category: str) -> Optional[int]:
        awarded = 0.0
        possible = 0.0
        for f in self.findings:
            if f.category != category or f.status == SKIP:
                continue
            awarded += f.points
            possible += f.max_points
        if possible <= 0:
            return None
        return int(round(100 * awarded / possible))

    def counts(self) -> Dict[str, int]:
        counts = {PASS: 0, WARN: 0, FAIL: 0, SKIP: 0}
        for f in self.findings:
            counts[f.status] = counts.get(f.status, 0) + 1
        return counts

    def has_critical_failure(self) -> bool:
        return any(f.status == FAIL and f.severity == CRITICAL for f in self.findings)

    def worst_severity(self) -> str:
        order = {INFO: 0, MINOR: 1, MAJOR: 2, CRITICAL: 3}
        worst = INFO
        for f in self.findings:
            if f.status in (FAIL, WARN) and order.get(f.severity, 0) > order.get(worst, 0):
                worst = f.severity
        return worst

    def top_findings(self, limit: int = 5) -> List[Finding]:
        order = {CRITICAL: 0, MAJOR: 1, MINOR: 2, INFO: 3}
        bad = [f for f in self.findings if f.status in (FAIL, WARN)]
        bad.sort(key=lambda f: (order.get(f.severity, 9), -f.max_points, f.id))
        return bad[:limit]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tool": self.tool,
            "version": self.version,
            "url": self.url,
            "final_url": self.final_url,
            "status": self.status,
            "fetched_at": self.fetched_at,
            "score": self.score,
            "grade": self.grade,
            "awarded": self.awarded,
            "possible": self.possible,
            "excluded_points": self.excluded,
            "categories": {
                c: {
                    "label": CATEGORY_LABELS[c],
                    "score": self.category_score(c),
                    "budget": CATEGORY_BUDGET[c],
                }
                for c in CATEGORIES
            },
            "counts": self.counts(),
            "findings": [f.to_dict() for f in self.findings],
            "facts": self.facts.to_dict() if self.facts else None,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AuditReport":
        report = cls(
            url=data.get("url", ""),
            final_url=data.get("final_url", ""),
            status=data.get("status", 0),
            fetched_at=data.get("fetched_at", ""),
            tool=data.get("tool", TOOL_NAME),
            version=data.get("version", TOOL_VERSION),
        )
        for item in data.get("findings", []):
            report.findings.append(
                Finding(
                    id=item.get("id", ""),
                    category=item.get("category", ""),
                    status=item.get("status", SKIP),
                    points=float(item.get("points", 0)),
                    max_points=float(item.get("max_points", 0)),
                    severity=item.get("severity", INFO),
                    title=item.get("title", ""),
                    detail=item.get("detail", ""),
                    fix=item.get("fix", ""),
                    evidence=item.get("evidence", {}) or {},
                )
            )
        return report


def utc_now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()
