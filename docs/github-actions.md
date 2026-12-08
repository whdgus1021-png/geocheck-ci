# GitHub Actions

## Minimal: gate on the score

```yaml
name: geo
on: [pull_request, push]

jobs:
  geocheck:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: whdgus1021-png/geocheck-ci@v1
        with:
          url: https://example.com/pricing
          fail-under: "75"
          fail-on-severity: critical
```

The job summary gets the Markdown report, and each failing check becomes an annotation on the file
view (`::error title=GEOCheck robots.blocked.perplexitybot::...`).

## Regression gate on pull requests

Commit a baseline report from `main` and compare on every PR. The score alone is noisy; the delta is
what catches a bad deploy.

```yaml
      - name: Baseline from main
        run: |
          git show origin/main:.geo/baseline.json > /tmp/baseline.json || echo '{}' > /tmp/baseline.json

      - name: Audit the preview URL
        id: geo
        uses: whdgus1021-png/geocheck-ci@v1
        with:
          url: ${{ env.PREVIEW_URL }}
          fail-under: ""

      - name: Compare
        run: |
          pip install ./pro            # geocheck-ci Pro, unpacked next to the workflow
          geocheck-ci compare /tmp/baseline.json "${{ steps.geo.outputs.report }}" \
            --max-drop 3 --fail-on-new major --markdown /tmp/diff.md
```

## Token, so the audit can see private previews

`geocheck-ci` sends no extra headers by default. There is no built-in auth flag on purpose: a preview
environment behind HTTP basic auth should be audited with the gate disabled, or with the
`robots.txt`/`llms.txt` served publicly. If you do need a header, run the CLI directly:

```yaml
      - run: |
          pip install ./geocheck-ci
          geocheck-ci audit "$PREVIEW_URL" \
            --user-agent "geocheck-ci/1.0 (preview)" \
            --json out/geocheck.json --fail-under 70
```

## Matrix over several pages

```yaml
    strategy:
      matrix:
        url:
          - https://example.com/
          - https://example.com/pricing
          - https://example.com/docs
    steps:
      - uses: whdgus1021-png/geocheck-ci@v1
        with:
          url: ${{ matrix.url }}
          fail-under: "70"
```

Pro's `sites` command does the same in one job with a single exit code:

```bash
geocheck-ci sites geocheck.config.json --fail-under 70 --out-dir out/
```

## Right after a deploy

A static host can take a few seconds to serve the new build. Retry the page fetch rather than scoring
a 404:

```yaml
        with:
          url: https://example.com/
          retries: "5"
```

`--retries` retries only on network errors and 5xx. A 404 is a real failure and is reported as one.

## Scheduling a weekly check

Frameworks and CDNs change under you. A weekly run with no gate keeps a record:

```yaml
on:
  schedule:
    - cron: "0 6 * * 1"
```

Do not add `--fail-under` to the scheduled job; you want the trend, not a red build at 6 a.m.
