"""Command line entry point."""

from __future__ import annotations

import argparse
import sys
from typing import List, Optional

from . import report as reporters
from .audit import AuditError, audit
from .model import TOOL_NAME, TOOL_VERSION
from .fetch import DEFAULT_USER_AGENT

EXIT_OK = 0
EXIT_GATE_FAILED = 1
EXIT_ERROR = 2

PRO_ONLY = {
    "compare": "compare two saved reports and fail the build on a score regression",
    "competitors": "audit several URLs at once and print the gap table",
    "fixpack": "write ready-to-copy robots.txt, llms.txt and JSON-LD files for the site",
    "html": "render a self-contained HTML report with the full finding table",
    "badge": "write an SVG score badge for a README",
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="geocheck-ci",
        description="AI-search readiness checks for CI: robots.txt, llms.txt, JSON-LD, "
                    "metadata and server-rendered content.",
        epilog="Docs: https://github.com/whdgus1021-png/geocheck-ci",
    )
    parser.add_argument("--version", action="version", version=f"{TOOL_NAME} {TOOL_VERSION}")
    sub = parser.add_subparsers(dest="command")

    run = sub.add_parser("audit", help="audit one URL and score it out of 100")
    run.add_argument("url", help="page URL (scheme optional)")
    run.add_argument("--json", metavar="PATH", help="write the JSON report ('-' for stdout)")
    run.add_argument("--markdown", metavar="PATH", help="write a Markdown report")
    run.add_argument("--junit", metavar="PATH", help="write a JUnit XML report")
    run.add_argument("--sarif", metavar="PATH", help="write SARIF 2.1.0 for code scanning")
    run.add_argument("--out-dir", metavar="DIR", help="write json/markdown/junit/sarif reports here")
    run.add_argument("--fail-under", type=int, default=None, metavar="N",
                     help="exit 1 when the score is below N")
    run.add_argument("--fail-on-severity", choices=["critical", "major", "minor"], default=None,
                     help="exit 1 when a failure at this severity or worse exists")
    run.add_argument("--timeout", type=float, default=20.0, help="per-request timeout in seconds")
    run.add_argument("--user-agent", default=DEFAULT_USER_AGENT)
    run.add_argument("--retries", type=int, default=0,
                     help="retry the page fetch on 5xx (useful right after a deploy)")
    run.add_argument("--retry-delay", type=float, default=3.0)
    run.add_argument("--quiet", action="store_true", help="only print the score line")
    run.add_argument("--no-color", action="store_true")

    sub.add_parser("rules", help="list every check, its weight and what it fixes")
    sub.add_parser("version", help="print the version")

    _register_pro(sub)
    return parser


def _register_pro(sub) -> None:
    try:
        from geocheck_pro import register  # type: ignore
    except Exception:
        register = None
    if register is not None:
        register(sub)
        return

    for name, description in PRO_ONLY.items():
        stub = sub.add_parser(name, help=f"[Pro] {description}")
        stub.add_argument("args", nargs=argparse.REMAINDER)
        stub.set_defaults(pro_stub=name)


def _print_pro_stub(name: str) -> int:
    print(f"`{name}` is part of geocheck-ci Pro.", file=sys.stderr)
    print("Pro adds multi-site configs, baseline diffing, competitor gap tables, fix packs,", file=sys.stderr)
    print("HTML reports and README badges on top of the free CLI.", file=sys.stderr)
    print("  https://whdgus7.gumroad.com/l/geocheck-ci-pro", file=sys.stderr)
    return EXIT_ERROR


def cmd_rules() -> int:
    from .audit import CHECK_MODULES
    from .context import AuditContext  # noqa: F401  (documentation aid)
    from .model import CATEGORY_LABELS

    rows = []
    for module in CHECK_MODULES:
        doc = (module.__doc__ or "").strip().splitlines()[0]
        rows.append((module.__name__.rsplit(".", 1)[-1], doc))
    print("\nChecks run on every audit\n")
    for name, doc in rows:
        print(f"  {name:<10} {doc}")
    print("\nWeights (100 points total):")
    for category, label in CATEGORY_LABELS.items():
        from .model import CATEGORY_BUDGET
        print(f"  {CATEGORY_BUDGET[category]:>3}  {label}")
    print("\nEvery check reports pass / warn / fail / skip. A skipped check is removed from the"
          "\ndenominator instead of being counted as a pass.\n")
    return EXIT_OK


def cmd_audit(args) -> int:
    try:
        result = audit(
            args.url,
            timeout=args.timeout,
            user_agent=args.user_agent,
            retries=args.retries,
            retry_delay=args.retry_delay,
        )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    except AuditError as exc:
        print(f"error: could not fetch {args.url}: {exc}", file=sys.stderr)
        return EXIT_ERROR

    color = sys.stdout.isatty() and not args.no_color
    if args.quiet:
        print(f"{result.score} {result.grade} {result.final_url or result.url}")
    else:
        reporters.console(result, color=color)

    if args.out_dir:
        import os

        os.makedirs(args.out_dir, exist_ok=True)
        reporters.write(os.path.join(args.out_dir, "geocheck.json"), reporters.to_json(result))
        reporters.write(os.path.join(args.out_dir, "geocheck.md"), reporters.markdown(result))
        reporters.write(os.path.join(args.out_dir, "geocheck-junit.xml"), reporters.junit(result))
        reporters.write(os.path.join(args.out_dir, "geocheck.sarif"), reporters.sarif(result))

    if args.json:
        reporters.write(args.json, reporters.to_json(result))
    if args.markdown:
        reporters.write(args.markdown, reporters.markdown(result))
    if args.junit:
        reporters.write(args.junit, reporters.junit(result))
    if args.sarif:
        reporters.write(args.sarif, reporters.sarif(result))

    if args.fail_under is not None and result.score < args.fail_under:
        _echo_gate(f"score {result.score} < --fail-under {args.fail_under}")
        return EXIT_GATE_FAILED
    if args.fail_on_severity:
        order = {"critical": 3, "major": 2, "minor": 1}
        rank = {"critical": 3, "major": 2, "minor": 1}
        worst = result.worst_severity()
        if rank.get(worst, 0) >= order[args.fail_on_severity]:
            _echo_gate(f"a {worst} failure is present (--fail-on-severity {args.fail_on_severity})")
            return EXIT_GATE_FAILED
    return EXIT_OK


def _echo_gate(reason: str) -> None:
    if sys.stderr.isatty():
        print(f"\n\033[31mgeocheck-ci: {reason}\033[0m", file=sys.stderr)
    else:
        print(f"\ngeocheck-ci: {reason}", file=sys.stderr)


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "pro_stub", None):
        return _print_pro_stub(args.pro_stub)
    if args.command == "audit":
        return cmd_audit(args)
    if args.command == "rules":
        return cmd_rules()
    if args.command == "version":
        print(f"{TOOL_NAME} {TOOL_VERSION}")
        return EXIT_OK
    if args.command is None:
        parser.print_help()
        return EXIT_OK
    handler = getattr(args, "handler", None)
    if handler is not None:
        return handler(args)
    parser.print_help()
    return EXIT_OK


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
