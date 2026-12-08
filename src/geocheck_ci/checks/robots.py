"""robots.txt parsing and AI crawler access scoring.

The parser follows the 2022 draft grammar used by Google and Bing: the most
specific (longest) matching rule wins, Allow wins a tie, `*` matches any run of
characters and a trailing `$` anchors the end of the path. An empty Disallow is
"allow everything", not "block everything" - the classic false failure.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from ..context import AuditContext
from ..model import CRITICAL, INFO, MAJOR, MINOR, FAIL, PASS, WARN, Finding

# Agents that can put a URL in front of a person through an answer engine.
CITATION_AGENTS: Dict[str, str] = {
    "OAI-SearchBot": "ChatGPT Search index",
    "ChatGPT-User": "ChatGPT live browsing",
    "PerplexityBot": "Perplexity index",
    "ClaudeBot": "Claude web results",
    "Claude-User": "Claude live browsing",
    "Google-Extended": "Gemini grounding",
    "Bingbot": "Bing + Copilot",
    "Applebot-Extended": "Apple Intelligence",
}

# Agents that only collect training data. Reported, never scored.
TRAINING_AGENTS: Tuple[str, ...] = (
    "GPTBot",
    "CCBot",
    "anthropic-ai",
    "Bytespider",
    "Amazonbot",
    "meta-externalagent",
    "GoogleOther",
)


@dataclass
class Rule:
    allow: bool
    pattern: str
    regex: re.Pattern

    @property
    def weight(self) -> int:
        return len(self.pattern.rstrip("$"))


def _compile(pattern: str) -> re.Pattern:
    anchored = pattern.endswith("$")
    body = pattern[:-1] if anchored else pattern
    parts = body.split("*")
    expression = ".*".join(re.escape(part) for part in parts)
    return re.compile("^" + expression + ("$" if anchored else ""))


@dataclass
class RobotsTxt:
    groups: Dict[str, List[Rule]] = field(default_factory=dict)
    sitemaps: List[str] = field(default_factory=list)
    signals: Dict[str, str] = field(default_factory=dict)
    raw: str = ""
    parse_notes: List[str] = field(default_factory=list)

    @classmethod
    def parse(cls, text: str) -> "RobotsTxt":
        robots = cls(raw=text)
        agents: List[str] = []
        group_rules: List[Tuple[List[str], List[Rule]]] = []
        current_rules: List[Rule] = []
        saw_rule = False

        for raw_line in text.splitlines():
            line = raw_line.split("#", 1)[0].strip()
            if not line or ":" not in line:
                continue
            key, _, value = line.partition(":")
            key = key.strip().lower()
            value = value.strip()

            if key == "user-agent":
                if saw_rule and current_rules:
                    group_rules.append((agents, current_rules))
                    agents, current_rules, saw_rule = [], [], False
                elif saw_rule and not current_rules:
                    agents = []
                    saw_rule = False
                agents.append(value.lower())
            elif key in ("allow", "disallow"):
                saw_rule = True
                if value == "":
                    continue  # empty Disallow / Allow = no restriction
                current_rules.append(Rule(key == "allow", value, _compile(value)))
            elif key == "sitemap":
                if value:
                    robots.sitemaps.append(value)
            elif key in ("content-signal", "ai-train", "crawl-delay"):
                robots.signals[key] = value
        if current_rules:
            group_rules.append((agents, current_rules))

        for group_agents, rules in group_rules:
            for agent in group_agents:
                robots.groups.setdefault(agent, []).extend(rules)
        return robots

    # -- matching --------------------------------------------------------
    def rules_for(self, agent: str) -> Optional[List[Rule]]:
        agent = agent.lower()
        exact = self.groups.get(agent)
        if exact is not None:
            return exact
        candidates = [name for name in self.groups if name != "*" and name and agent.startswith(name)]
        if candidates:
            best = max(candidates, key=lambda name: len(name))
            return self.groups[best]
        return self.groups.get("*")

    def is_allowed(self, agent: str, path: str = "/") -> bool:
        rules = self.rules_for(agent)
        if rules is None:
            return True
        if not path.startswith("/"):
            path = "/" + path
        best: Optional[Rule] = None
        for rule in rules:
            if rule.regex.match(path):
                if best is None:
                    best = rule
                elif rule.weight > best.weight:
                    best = rule
                elif rule.weight == best.weight and rule.allow and not best.allow:
                    best = rule
        return True if best is None else best.allow


# Kept as a tiny helper so tests can parse inline text without imports.
def is_allowed(text: str, agent: str, path: str = "/") -> bool:
    return RobotsTxt.parse(text).is_allowed(agent, path)


def _check_path(final_url: str) -> str:
    from urllib.parse import urlsplit

    parts = urlsplit(final_url)
    path = parts.path or "/"
    return path + (("?" + parts.query) if parts.query else "")


def run(ctx: AuditContext) -> List[Finding]:
    findings: List[Finding] = []
    budget = 25.0

    if ctx.robots is None or ctx.robots.error:
        findings.append(Finding(
            id="robots.fetch",
            category="crawler_access",
            status=WARN,
            points=0,
            max_points=budget,
            severity=MINOR,
            title="robots.txt could not be fetched",
            detail=(ctx.robots.error if ctx.robots else "no response"),
            fix="Serve /robots.txt over HTTPS with a 200 or an explicit 404.",
        ))
        return findings

    status = ctx.robots.status or 0
    body = ctx.robots.text

    # 4xx other than 404 and 5xx are not "all allowed"; do not reward them.
    if status >= 500:
        findings.append(Finding(
            id="robots.unavailable",
            category="crawler_access",
            status=FAIL,
            points=0,
            max_points=budget,
            severity=CRITICAL,
            title=f"robots.txt answered HTTP {status}",
            detail="Crawlers treat a 5xx robots.txt as a temporary full block, so AI crawlers back off entirely while the error lasts.",
            fix="Make /robots.txt a static file. A 403/5xx response is not the same as no file.",
        ))
        return findings

    if 400 <= status < 500 and status != 404:
        findings.append(Finding(
            id="robots.unavailable",
            category="crawler_access",
            status=WARN,
            points=budget * 0.5,
            max_points=budget,
            severity=MAJOR,
            title=f"robots.txt answered HTTP {status}",
            detail="Most crawlers read a 4xx as 'no restrictions', but a 401/403 means the rules you wrote are never applied.",
            fix="Serve robots.txt with 200 instead of blocking it at the edge (WAF, auth, basic-auth staging rules).",
        ))

    if status == 404 or (status == 200 and not body.strip()):
        findings.append(Finding(
            id="robots.citation_agents",
            category="crawler_access",
            status=PASS,
            points=budget,
            max_points=budget,
            severity=INFO,
            title="No robots.txt - every AI crawler is allowed",
            detail="A missing robots.txt allows all user agents. Nothing is blocked, but you also publish no sitemap pointer.",
            fix="Add /robots.txt with a Sitemap: line so crawlers find new pages without guessing.",
            evidence={"status": status},
        ))
        return findings

    robots = RobotsTxt.parse(body)
    path = _check_path(ctx.final_url or ctx.url)
    allowed = {agent: robots.is_allowed(agent, path) for agent in CITATION_AGENTS}
    blocked = [agent for agent, ok in allowed.items() if not ok]
    allowed_count = len(allowed) - len(blocked)
    points = budget * allowed_count / len(allowed)

    if not blocked:
        status_value, severity = PASS, INFO
        title = f"All {len(allowed)} answer-engine crawlers may read {path}"
    elif allowed_count == 0:
        status_value, severity = FAIL, CRITICAL
        title = "Every answer-engine crawler is blocked on this path"
    else:
        status_value, severity = FAIL, MAJOR
        title = f"{len(blocked)} of {len(allowed)} answer-engine crawlers are blocked"

    findings.append(Finding(
        id="robots.citation_agents",
        category="crawler_access",
        status=status_value,
        points=points,
        max_points=budget,
        severity=severity,
        title=title,
        detail="; ".join(f"{a}: {'allow' if ok else 'BLOCKED'}" for a, ok in allowed.items()),
        fix=(
            "Allow the crawlers that cite pages (OAI-SearchBot, PerplexityBot, ClaudeBot,"
            " Google-Extended, Bingbot, Applebot-Extended) and block only training agents you"
            " actually want to exclude."
        ),
        evidence={"blocked": blocked, "path": path, "agents": allowed},
    ))

    for agent in blocked:
        findings.append(Finding(
            id=f"robots.blocked.{agent.lower()}",
            category="crawler_access",
            status=FAIL,
            points=0,
            max_points=0,
            severity=MAJOR,
            title=f"{agent} is blocked on {path}",
            detail=f"{CITATION_AGENTS[agent]} cannot fetch this URL, so it cannot cite it.",
            fix=f"Remove the Disallow rule that matches {path} for {agent}.",
            evidence={"agent": agent, "path": path},
        ))

    training = {agent: robots.is_allowed(agent, path) for agent in TRAINING_AGENTS}
    findings.append(Finding(
        id="robots.training_agents",
        category="crawler_access",
        status=PASS,
        points=0,
        max_points=0,
        severity=INFO,
        title="Training-only agents (not scored)",
        detail="; ".join(f"{a}: {'allow' if ok else 'blocked'}" for a, ok in training.items()),
        fix="Blocking training crawlers is a business choice; it does not affect citation visibility.",
        evidence={"agents": training},
    ))

    if robots.signals:
        findings.append(Finding(
            id="robots.content_signals",
            category="crawler_access",
            status=PASS,
            points=0,
            max_points=0,
            severity=INFO,
            title="Content-Signal / ai-train directives found",
            detail="; ".join(f"{k}: {v}" for k, v in robots.signals.items()),
            fix="",
            evidence=robots.signals,
        ))

    if not robots.sitemaps:
        findings.append(Finding(
            id="robots.no_sitemap",
            category="crawler_access",
            status=WARN,
            points=0,
            max_points=0,
            severity=MINOR,
            title="robots.txt lists no Sitemap",
            detail="Crawlers that respect robots.txt use the Sitemap: line to discover new URLs.",
            fix="Append `Sitemap: https://your-domain/sitemap.xml` to robots.txt.",
        ))
    return findings
