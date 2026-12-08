# Checks

Every check has an id you can grep in the JSON report. Points add to 100 when nothing is skipped.

A normal audit prints **23 checks**: 22 that carry points and one informational row
(`robots.training_agents`, 0 points) so training-only crawlers are named without being scored.
Detail rows — `robots.blocked.<agent>`, `robots.content_signals`, `robots.no_sitemap` — appear only
when they have something to report, and a fetch at the gate (`robots.fetch`, `robots.unavailable`,
`fetch.status`) replaces the area it stands for.

## crawler_access — 25 points

`robots.txt` is fetched once, parsed per the 2022 draft grammar and evaluated against the path you
audited (query string included).

| id | points | passes when |
| --- | ---: | --- |
| `robots.citation_agents` | 25 | Every citation crawler may fetch the path. Points are proportional: 8 agents × 3.125. |
| `robots.blocked.<agent>` | 0 | Detail row per blocked agent, so the report names it. |
| `robots.training_agents` | 0 | Information only. GPTBot, CCBot, anthropic-ai, Bytespider, Amazonbot, meta-externalagent, GoogleOther. |
| `robots.content_signals` | 0 | Shows `Content-Signal` / `ai-train` / `Crawl-delay` when present. |
| `robots.no_sitemap` | 0 | Warns when no `Sitemap:` line exists. |

Citation agents: `OAI-SearchBot`, `ChatGPT-User`, `PerplexityBot`, `ClaudeBot`, `Claude-User`,
`Google-Extended`, `Bingbot`, `Applebot-Extended`.

Status handling, which is where most checkers get it wrong:

| robots.txt response | Result |
| --- | --- |
| 200 with rules | Parsed and scored |
| 200 empty / 404 | Full marks, with a note that nothing is blocked and no sitemap is advertised |
| 401 / 403 | Half marks and a warning: the rules you wrote are never applied |
| 5xx | Zero, critical: crawlers treat a 5xx robots.txt as a temporary full block |
| network error | Check skipped and excluded from the denominator |

## discovery — 20 points

| id | points | passes when |
| --- | ---: | --- |
| `llms.format` | 8 | `llms.txt` has an H1, a `>` summary and at least 3 links |
| `llms.link_quality` | 4 | At least 3 links are absolute `https://` URLs |
| `llms.full` | 3 | `llms-full.txt` exists and is larger than 1 KB |
| `sitemap.covers_page` | 5 | `sitemap.xml` parses and lists the audited URL (3 points if it parses but omits it) |

Failures: `llms.missing` (404), `llms.soft_404` (200 but `text/html` — the host returns the SPA
shell for unknown paths), `sitemap.invalid` (not parsable XML).

The audit tries the page's own directory first (`/blog/llms.txt`) and falls back to the origin root.

## structured_data — 25 points

| id | points | passes when |
| --- | ---: | --- |
| `schema.jsonld` | 8 | Every `application/ld+json` block parses (proportional to blocks that do) |
| `schema.organization` | 5 | An Organization / WebSite / LocalBusiness / Person entity exists |
| `schema.primary_type` | 5 | A page-level type: Article, Product, SoftwareApplication, FAQPage, HowTo, WebPage, … |
| `schema.rich_entity` | 4 | FAQ questions with answer text, or article author + datePublished, or Product offers |
| `schema.hygiene` | 3 | Every block carries `@context` |

Each block is parsed separately and the failing block index is reported, because one trailing comma
removes an entire block from the index. `@graph` is flattened, so types nested in a graph are found.

## metadata — 18 points

| id | points | passes when |
| --- | ---: | --- |
| `meta.title` | 3 | 10–65 characters |
| `meta.description` | 3 | 50–160 characters |
| `meta.canonical` | 3 | Absolute URL pointing at this page (1.5 if it points elsewhere) |
| `meta.opengraph` | 3 | `og:title`, `og:description`, `og:image` (1 point each) |
| `meta.lang` | 2 | `<html lang>` present |
| `meta.h1` | 2 | Exactly one H1 |
| `meta.indexable` | 2 | No `noindex` in meta robots or `X-Robots-Tag` |

`meta.indexable` failing is critical and makes `has_critical_failure()` true, so a staging URL that
ships `noindex` to production fails the gate.

## content — 12 points

| id | points | passes when |
| --- | ---: | --- |
| `content.server_rendered` | 4 | ≥ 300 words in the HTML the server returns (2 points at 120–299) |
| `content.headings` | 3 | H2s exist and at least one heading is phrased as a question |
| `content.structure` | 2 | At least one list or table |
| `content.freshness` | 2 | A date signal in metadata or JSON-LD |
| `content.internal_links` | 1 | ≥ 5 internal links |

The client-rendered shell case is detected explicitly: fewer than 120 words plus a `#root` / `#app` /
`#__next` container marks the failure critical. A short static page is a warning, not a critical
failure, because there is nothing a crawler is missing.

## Known limits

- The audit reads the HTML the server returns for the plain HTTP request. It does not execute
  JavaScript, which is exactly the point of `content.server_rendered`, but it also means a page that
  renders fine for users and crawlers with JS gets marked down.
- Only the response for the given `User-Agent` is tested. Cloaking served specifically to crawler
  user agents is not detected.
- `llms.txt` links are counted, not fetched (Pro's `fixpack` fetches titles).
- Login-protected pages score low by definition; audit public URLs.
