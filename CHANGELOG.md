# Changelog

All notable changes to this project. Format follows Keep a Changelog; versions follow SemVer.

## 1.0.0 — 2026-12-08

First public release.

### Added
- `geocheck-ci audit URL` with 20 checks in five areas: AI crawler access (25), discovery files (20),
  structured data (25), page metadata (18), content extractability (12).
- robots.txt parser with longest-match precedence, Allow tie-break, `*`/`$` wildcards, per-agent
  group merging and correct handling of 4xx versus 5xx responses.
- `llms.txt` validation (H1, blockquote summary, sections, absolute links) and soft-404 detection.
- JSON-LD inspection per block with `@graph` flattening, block-indexed parse errors, FAQ/Article/Offer
  provenance checks.
- Server-rendered content check with explicit client-rendered shell detection.
- Report writers: console, Markdown, JUnit XML, SARIF 2.1.0, JSON.
- Exit codes 0/1/2 separating a gate failure from a fetch failure.
- GitHub Action (composite): job summary, annotations, SARIF and JUnit outputs.
- Subpath discovery: `/blog/llms.txt` and `/blog/sitemap.xml` before the origin root.
- Offline test suite (70 tests) covering parsing, scoring, reports and the CLI end to end.
