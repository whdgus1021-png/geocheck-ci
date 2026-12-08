"""JSON-LD inspection.

Every block is parsed on its own so one broken snippet cannot hide the rest, and
the report names the block index that failed instead of a generic "invalid
schema" message.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List

from ..context import AuditContext
from ..model import CRITICAL, INFO, MAJOR, MINOR, FAIL, PASS, WARN, Finding

PRIMARY_TYPES = {
    "Article", "NewsArticle", "BlogPosting", "TechArticle", "Report", "HowTo",
    "Product", "SoftwareApplication", "SoftwareSourceCode", "WebPage", "FAQPage",
    "Course", "Book", "Review", "CollectionPage", "ItemList", "Dataset",
}
ORG_TYPES = {"Organization", "WebSite", "LocalBusiness", "Corporation", "Person"}


def _walk(node: Any, out: List[Dict[str, Any]]) -> None:
    if isinstance(node, dict):
        out.append(node)
        if "@graph" in node and isinstance(node["@graph"], list):
            for item in node["@graph"]:
                _walk(item, out)
        for key, value in node.items():
            if key == "@graph":
                continue
            if isinstance(value, (dict, list)):
                _walk(value, out)
    elif isinstance(node, list):
        for item in node:
            _walk(item, out)


def _types(node: Dict[str, Any]) -> List[str]:
    raw = node.get("@type") or node.get("type") or []
    if isinstance(raw, str):
        return [raw]
    if isinstance(raw, list):
        return [str(item) for item in raw]
    return []


def analyse(blocks: List[str]) -> Dict[str, Any]:
    parsed: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    types: List[str] = []
    contexts: List[bool] = []

    for index, raw in enumerate(blocks):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            errors.append({"block": index + 1, "error": f"{exc.msg} (line {exc.lineno})", "preview": raw[:120]})
            continue
        nodes: List[Dict[str, Any]] = []
        _walk(data, nodes)
        contexts.append(any("@context" in node for node in nodes))
        for node in nodes:
            for name in _types(node):
                if name not in types:
                    types.append(name)
        parsed.extend(nodes)

    faq_questions = 0
    for node in parsed:
        if "FAQPage" not in _types(node):
            continue
        entities = node.get("mainEntity") or []
        if isinstance(entities, dict):
            entities = [entities]
        for entity in entities if isinstance(entities, list) else []:
            if not isinstance(entity, dict):
                continue
            answer = entity.get("acceptedAnswer") or {}
            text = answer.get("text", "") if isinstance(answer, dict) else ""
            if entity.get("name") and str(text).strip():
                faq_questions += 1

    articles_with_provenance = 0
    for node in parsed:
        if set(_types(node)) & {"Article", "NewsArticle", "BlogPosting", "TechArticle"}:
            if node.get("author") and (node.get("datePublished") or node.get("dateModified")):
                articles_with_provenance += 1

    products_with_offers = sum(
        1 for node in parsed
        if "Product" in _types(node) and node.get("offers")
    )

    return {
        "blocks": len(blocks),
        "parsed_nodes": len(parsed),
        "errors": errors,
        "types": types,
        "context_ok": all(contexts) if contexts else False,
        "faq_questions": faq_questions,
        "articles_with_provenance": articles_with_provenance,
        "products_with_offers": products_with_offers,
    }


def run(ctx: AuditContext) -> List[Finding]:
    findings: List[Finding] = []
    blocks = ctx.facts.jsonld_blocks
    info = analyse(blocks)

    if not blocks:
        if ctx.facts.has_microdata:
            findings.append(Finding(
                id="schema.jsonld",
                category="structured_data",
                status=WARN,
                points=4,
                max_points=8,
                severity=MINOR,
                title="Microdata only, no JSON-LD",
                detail="Answer engines read JSON-LD most reliably; microdata is parsed inconsistently.",
                fix="Emit JSON-LD (application/ld+json) for the primary entity.",
            ))
        else:
            findings.append(Finding(
                id="schema.jsonld",
                category="structured_data",
                status=FAIL,
                points=0,
                max_points=8,
                severity=MAJOR,
                title="No structured data",
                detail="No JSON-LD block and no microdata. The page gives answer engines nothing machine-readable.",
                fix="Add one JSON-LD graph with Organization/WebSite plus the page's primary type.",
            ))
        findings.append(Finding(
            id="schema.primary_type",
            category="structured_data", status=SKIP_STATUS, points=0, max_points=5,
            severity=INFO, title="Primary entity not evaluated", detail="No structured data to read.",
            fix="",
        ))
        findings.append(Finding(
            id="schema.rich_entity",
            category="structured_data", status=SKIP_STATUS, points=0, max_points=4,
            severity=INFO, title="Rich entity not evaluated", detail="No structured data to read.",
            fix="",
        ))
        findings.append(Finding(
            id="schema.hygiene",
            category="structured_data", status=SKIP_STATUS, points=0, max_points=3,
            severity=INFO, title="JSON-LD hygiene not evaluated", detail="No structured data to read.",
            fix="",
        ))
        findings.append(Finding(
            id="schema.organization",
            category="structured_data", status=FAIL, points=0, max_points=5,
            severity=MAJOR, title="No Organization or WebSite entity",
            detail="Without an entity block, answer engines cannot tie the page to a named source.",
            fix="Add Organization (name, url, logo) and WebSite (name, url) in one @graph.",
        ))
        return findings

    errors = info["errors"]
    if errors:
        block_points = 8.0 * max(0, info["blocks"] - len(errors)) / max(1, info["blocks"])
        findings.append(Finding(
            id="schema.jsonld",
            category="structured_data",
            status=FAIL,
            points=block_points,
            max_points=8,
            severity=CRITICAL,
            title=f"{len(errors)} of {info['blocks']} JSON-LD block(s) do not parse",
            detail="; ".join(f"block {e['block']}: {e['error']}" for e in errors),
            fix="A single trailing comma makes the whole block invisible to crawlers. Validate with a JSON parser in CI.",
            evidence={"errors": errors},
        ))
    else:
        findings.append(Finding(
            id="schema.jsonld",
            category="structured_data",
            status=PASS,
            points=8,
            max_points=8,
            severity=INFO,
            title=f"{info['blocks']} JSON-LD block(s) parse cleanly",
            detail=f"{info['parsed_nodes']} node(s) across the graph.",
            fix="",
            evidence={"types": info["types"]},
        ))

    types = set(info["types"])
    has_org = bool(types & ORG_TYPES)
    findings.append(Finding(
        id="schema.organization",
        category="structured_data",
        status=PASS if has_org else FAIL,
        points=5 if has_org else 0,
        max_points=5,
        severity=INFO if has_org else MAJOR,
        title=("Publisher entity present" if has_org else "No Organization or WebSite entity"),
        detail="Types found: " + (", ".join(sorted(types)) or "none"),
        fix="" if has_org else "Add Organization (name, url, logo) and WebSite (name, url, potentialAction).",
    ))

    primary = types & PRIMARY_TYPES
    findings.append(Finding(
        id="schema.primary_type",
        category="structured_data",
        status=PASS if primary else WARN,
        points=5 if primary else 0,
        max_points=5,
        severity=INFO if primary else MINOR,
        title=("Primary entity: " + ", ".join(sorted(primary))) if primary else "No page-level entity type",
        detail="Article, Product, SoftwareApplication, FAQPage, HowTo or WebPage tell the engine what this page is.",
        fix="" if primary else "Add @type WebPage at minimum, and the specific type when it fits.",
    ))

    rich = info["faq_questions"] or info["articles_with_provenance"] or info["products_with_offers"]
    if rich:
        detail_parts = []
        if info["faq_questions"]:
            detail_parts.append(f"{info['faq_questions']} FAQ question(s) with answers")
        if info["articles_with_provenance"]:
            detail_parts.append(f"{info['articles_with_provenance']} article(s) with author and date")
        if info["products_with_offers"]:
            detail_parts.append(f"{info['products_with_offers']} product(s) with offers")
        findings.append(Finding(
            id="schema.rich_entity",
            category="structured_data",
            status=PASS,
            points=4,
            max_points=4,
            severity=INFO,
            title="Rich entity data present",
            detail="; ".join(detail_parts),
            fix="",
        ))
    else:
        findings.append(Finding(
            id="schema.rich_entity",
            category="structured_data",
            status=WARN,
            points=0,
            max_points=4,
            severity=MINOR,
            title="No FAQ, article provenance or offer data",
            detail="These are the fields answer engines quote: question/answer pairs, author + datePublished, price + availability.",
            fix="Add FAQPage for the questions this page already answers, or author/datePublished on articles.",
        ))

    context_ok = info["context_ok"]
    duplicates = len(info["types"]) != len(set(info["types"]))
    findings.append(Finding(
        id="schema.hygiene",
        category="structured_data",
        status=PASS if context_ok else FAIL,
        points=3 if context_ok else 0,
        max_points=3,
        severity=INFO if context_ok else MAJOR,
        title=("@context present in every block" if context_ok else "A JSON-LD block has no @context"),
        detail="Duplicate types across blocks: " + ("yes" if duplicates else "no"),
        fix="" if context_ok else 'Add "@context": "https://schema.org" to the top of the block.',
    ))
    return findings


SKIP_STATUS = "skip"
