# geocheck-ci

**AI-search readiness as a test you can run in CI.**

Every deploy can quietly break the things answer engines need: a `robots.txt` rule that blocks
PerplexityBot, a template change that stopped emitting JSON-LD, a framework upgrade that moved the
article behind JavaScript. `geocheck-ci` audits a live URL against those failure modes, scores it out
of 100, and fails the build when the score regresses.

```bash
pipx run --spec git+https://github.com/whdgus1021-png/geocheck-ci geocheck-ci audit https://example.com/pricing
```

```
 https://whdgus1021-png.github.io/geo-check/
 --------------------------------------------------------------------------
 score   94 / 100   grade A   (94 of 100 points)
 --------------------------------------------------------------------------
 AI crawler access        ######################## 100
 Discovery files          ######################## 100
 Structured data          ######################## 100
 Page metadata            ####################....  83
 Content extractability   ##################......  75
 --------------------------------------------------------------------------
 19 pass   3 warn   0 fail   0 skip

 what to fix, in order
  [WARN] Meta description is 281 characters
         Aim for 50-160 characters. Longer text is truncated mid-sentence.
  [WARN] No date signal in the page
         Show an updated date and mark it up with dateModified.
  [WARN] 3 internal link(s)
         Link related pages by name (not 'click here'); crawlers use the anchor text.
```

## What it checks

Twenty checks in five weighted areas. Each returns `pass`, `warn`, `fail` or `skip`, with a
specific fix line, not a generic "improve your SEO".

| Area | Weight | What it inspects |
| --- | ---: | --- |
| AI crawler access | 25 | `robots.txt` for 8 answer-engine crawlers (OAI-SearchBot, ChatGPT-User, PerplexityBot, ClaudeBot, Claude-User, Google-Extended, Bingbot, Applebot-Extended), using longest-match precedence, Allow tie-breaks and `*`/`$` wildcards. Training-only agents are reported but never scored. |
| Discovery files | 20 | `llms.txt` (H1, summary blockquote, sections, absolute links), `llms-full.txt`, and `sitemap.xml` coverage of the audited URL. Soft 404s are detected by body, not status code. |
| Structured data | 25 | Every JSON-LD block parsed separately, `@context` hygiene, publisher entity, page-level type, and the fields answer engines quote (FAQ question/answer text, author + datePublished, price + availability). |
| Page metadata | 18 | Title and description length, absolute canonical matching the served URL, Open Graph, `lang`, exactly one H1, and `noindex` (meta or `X-Robots-Tag`). |
| Content extractability | 12 | Words in the server HTML versus external script weight (the client-rendered shell case), heading structure, question-form headings, lists/tables, date signals, internal links. |

## Scoring that does not lie

Most checkers print `x/100` even when a third of the signals could not be read. Here, a check that
could not be observed is marked `skip` and removed from the denominator:

```
 score   69 / 100   grade C   (61 of 88 points)
 ...
 Structured data          ........................   0
 ...
 14 pass   3 warn   4 fail   3 skip   12 points excluded
```

A `403` on `robots.txt` is not the same as a missing file, a blocked `llms.txt` is not a missing one,
and neither counts as a pass. The report always states what was excluded and why.

## Install

```bash
pipx install git+https://github.com/whdgus1021-png/geocheck-ci          # CLI on PATH
pip install git+https://github.com/whdgus1021-png/geocheck-ci           # into the current environment
git clone https://github.com/whdgus1021-png/geocheck-ci && pip install ./geocheck-ci   # from a checkout
python3 geocheck-ci.pyz audit https://example.com                       # single file, no packaging step
```

Python 3.9+. No third-party dependencies, no telemetry, no API key. `geocheck-ci.pyz` in `dist/`
is the whole tool in one file for machines without pip. The audit is plain HTTP requests to the URL
you name.

## Use in CI

```yaml
- name: GEOCheck CI
  uses: whdgus1021-png/geocheck-ci@v1
  with:
    url: https://example.com/pricing
    fail-under: "75"
    fail-on-severity: critical
```

The action writes a job summary, emits GitHub annotations for each failing check, and fails the job on
the gate. It also produces `geocheck.sarif`, which `github/codeql-action/upload-sarif@v3` turns into
code-scanning alerts:

```yaml
- uses: github/codeql-action/upload-sarif@v3
  if: always()
  with:
    sarif_file: ${{ runner.temp }}/geocheck-ci/geocheck.sarif
```

Without the action:

```bash
geocheck-ci audit https://example.com \
  --fail-under 75 \
  --json out/geocheck.json \
  --markdown out/geocheck.md \
  --junit out/geocheck.xml \
  --sarif out/geocheck.sarif
```

Exit codes: `0` gate passed, `1` gate failed, `2` the page could not be fetched (DNS, TLS, 4xx/5xx).
A `2` is deliberately separate so a flaky network does not read as an SEO regression.

### Comparing against a baseline

Commit a JSON report from `main`, and gate pull requests on the difference:

```bash
git show origin/main:out/geocheck.json > baseline.json
geocheck-ci audit https://staging.example.com --json current.json
geocheck-ci compare baseline.json current.json --max-drop 0 --fail-on-new major
```

`compare` is part of Pro; see below.

## Reports

| Format | Flag | Use |
| --- | --- | --- |
| JSON | `--json` | Machine-readable; feeds `compare` and the HTML report. |
| Markdown | `--markdown` | PR comment or `$GITHUB_STEP_SUMMARY`. |
| JUnit XML | `--junit` | Test panels in any CI (GitHub, GitLab, Jenkins, Buildkite). |
| SARIF 2.1.0 | `--sarif` | GitHub code scanning, Azure DevOps. |

`--out-dir DIR` writes all four at once.

## Sites under a subpath

`/blog/`, `/docs/` and GitHub Pages project sites keep their own `llms.txt` and `sitemap.xml`. The
audit looks in the page directory first and falls back to the origin root, and says which one it
scored.

## Options

```
--fail-under N            exit 1 when the score is below N
--fail-on-severity LEVEL  exit 1 when a failure at LEVEL (critical|major|minor) exists
--timeout SECONDS         per-request timeout (default 20)
--retries N               retry the page fetch on 5xx, for right after a deploy
--user-agent STRING       override the crawler user agent
--quiet                   print only "score grade url"
--no-color                disable ANSI colours
```

## Pro

The free CLI audits one URL and writes reports. Pro adds the parts a team needs to run this across a
site and keep it running:

- **`compare`** — baseline diff with a regression gate and a Markdown table for the PR
- **`competitors`** — audit your page plus competitors, print the per-area gap table and the checks
  they pass that you do not
- **`fixpack`** — write `llms.txt`, `robots.txt` additions and a JSON-LD graph built from the page
  itself, next to a checklist in apply order
- **`sites`** — one config file, every URL, one exit code
- **`html`** — single-file HTML report for clients and stakeholders
- **`badge`** — SVG score badge for the README

<https://whdgus7.gumroad.com/l/geocheck-ci-pro>

## Development

```bash
git clone https://github.com/whdgus1021-png/geocheck-ci
cd geocheck-ci
python -m unittest discover -s tests -p "test_*.py" -v
```

The suite runs offline: a fake fetcher and a local `http.server` cover parsing, scoring, reports and
the CLI end to end. CI matrix: Python 3.10 through 3.13 (3.9 is supported but no longer on
`ubuntu-latest`).

```
src/geocheck_ci/
  fetch.py       HTTP, redirects, timeouts, proxy-safe via urllib
  htmlparse.py   one tolerant pass: metadata, headings, text, JSON-LD, script weight
  checks/        robots, llms+sitemap, schema, meta, content
  model.py       Finding/Report, scoring, grades
  audit.py       orchestration (one fetch per resource, page-dir then root)
  report.py      console, Markdown, JUnit, SARIF, JSON
  cli.py         argparse surface, exit codes, Pro hook
```

## License

MIT. See [LICENSE](LICENSE).

---

Built and maintained by OpsStack Lab. The same checks run on this project's own site every Monday —
a tool that scores other pages and not its own is a demo, not a tool.
