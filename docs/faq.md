# FAQ

**Is this just Lighthouse with a different colour?**
No. Lighthouse measures performance and accessibility of the rendered page. `geocheck-ci` measures
what a crawler receives over plain HTTP: `robots.txt` precedence, `llms.txt` shape, JSON-LD parse
results, canonical and noindex, and the word count in the server response. A site can score 100 on
Lighthouse and be invisible to PerplexityBot.

**Why `llms.txt`? It is not a standard.**
It is a published proposal (llmstxt.org), adopted unevenly. The check is worth running because the
file is cheap to maintain, and because a soft 404 at `/llms.txt` is an actual bug: an SPA host that
answers 200 with `index.html` for every path will serve that shell to any agent that asks.

**My site is client-rendered on purpose.**
Then `content.server_rendered` will fail and that is the correct answer for this tool. If you do not
want to render on the server, keep the gate off that check (`--fail-on-severity critical` only fails
on critical findings, and a short static page is a warning) or exclude the category in the JSON
post-processing.

**Does it execute JavaScript?**
No. There is no headless browser, no Chromium download, no 400 MB dependency. That is the point: the
audit is what a non-rendering crawler sees.

**Will it get my IP rate-limited?**
An audit makes six requests: the page, `robots.txt`, `sitemap.xml`, `llms.txt`, `llms-full.txt` and
possibly the page-directory variants. Pro's `competitors` adds one set per URL and `fixpack` fetches
titles for the links it writes. Nothing is crawled recursively.

**Does it send my URL anywhere?**
No. The only network traffic is from your machine to the URL you named. No telemetry, no API key, no
account.

**Can I run it against localhost or a staging URL?**
Yes. `geocheck-ci audit http://localhost:3000` works, which is how the test suite runs it. Audit
staging with the gate on, production off, if staging intentionally carries `noindex`.

**How is the score computed?**
Points awarded divided by points observable, times 100. A check that could not be observed is
excluded rather than counted as a pass, and the report states the excluded amount. Category weights
are 25 / 20 / 25 / 18 / 12.

**What counts as a regression?**
Pro's `compare` fails when the score drops more than `--max-drop` or when a new failure at
`--fail-on-new` severity appears. Both are recorded with the check id in the PR Markdown.

**Do the checks update?**
The crawler list and the JSON-LD rules live in the package, so a version bump is a deliberate change
with a changelog entry. The audit never reaches the network to fetch updated rules.
