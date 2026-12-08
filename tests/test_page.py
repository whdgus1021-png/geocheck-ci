import unittest

from support import BASE, good_site, page_html

from geocheck_ci.audit import audit
from geocheck_ci.model import FAIL, PASS, WARN


class MetadataTest(unittest.TestCase):
    def setUp(self):
        self.report = audit(BASE + "/", fetcher=good_site())
        self.by_id = {f.id: f for f in self.report.findings}

    def test_clean_page_metadata(self):
        for check in ("meta.title", "meta.description", "meta.canonical", "meta.opengraph",
                      "meta.lang", "meta.h1", "meta.indexable"):
            self.assertEqual(self.by_id[check].status, PASS, check)

    def test_long_description_warns(self):
        html = page_html(description="x" * 200)
        report = audit(BASE + "/", fetcher=good_site(**{BASE + "/": dict(body=html)}))
        finding = next(f for f in report.findings if f.id == "meta.description")
        self.assertEqual(finding.status, WARN)
        self.assertEqual(finding.points, 0)

    def test_missing_description_fails(self):
        html = page_html(description="")
        report = audit(BASE + "/", fetcher=good_site(**{BASE + "/": dict(body=html)}))
        finding = next(f for f in report.findings if f.id == "meta.description")
        self.assertEqual(finding.status, FAIL)

    def test_relative_canonical_fails(self):
        html = page_html(canonical="/page")
        report = audit(BASE + "/", fetcher=good_site(**{BASE + "/": dict(body=html)}))
        finding = next(f for f in report.findings if f.id == "meta.canonical")
        self.assertEqual(finding.status, FAIL)

    def test_noindex_is_critical_and_blocks_metadata_points(self):
        html = page_html(robots="noindex,follow")
        report = audit(BASE + "/", fetcher=good_site(**{BASE + "/": dict(body=html)}))
        finding = next(f for f in report.findings if f.id == "meta.indexable")
        self.assertEqual(finding.status, FAIL)
        self.assertTrue(report.has_critical_failure())
        self.assertEqual(report.worst_severity(), "critical")

    def test_multiple_h1(self):
        html = page_html(h1="First").replace("<main>", "<main><h1>Second</h1>")
        report = audit(BASE + "/", fetcher=good_site(**{BASE + "/": dict(body=html)}))
        finding = next(f for f in report.findings if f.id == "meta.h1")
        self.assertEqual(finding.status, FAIL)

    def test_missing_lang(self):
        html = page_html(lang="")
        report = audit(BASE + "/", fetcher=good_site(**{BASE + "/": dict(body=html)}))
        finding = next(f for f in report.findings if f.id == "meta.lang")
        self.assertEqual(finding.status, FAIL)


class ContentTest(unittest.TestCase):
    def test_rich_page_content(self):
        report = audit(BASE + "/", fetcher=good_site())
        self.assertEqual(report.category_score("content"), 100)

    def test_client_rendered_shell_is_critical(self):
        shell = ('<!doctype html><html lang="en"><head><title>App</title>'
                 '<meta name="description" content="x' + "y" * 60 + '">'
                 '<link rel="canonical" href="https://example.com/"></head>'
                 '<body><div id="root"></div><script src="/app.js"></script></body></html>')
        report = audit(BASE + "/", fetcher=good_site(**{BASE + "/": dict(body=shell)}))
        finding = next(f for f in report.findings if f.id == "content.server_rendered")
        self.assertEqual(finding.status, FAIL)
        self.assertIn("Client-rendered shell", finding.title)

    def test_thin_but_static_page_is_not_critical(self):
        html = page_html(body_words=60)
        report = audit(BASE + "/", fetcher=good_site(**{BASE + "/": dict(body=html)}))
        finding = next(f for f in report.findings if f.id == "content.server_rendered")
        self.assertIn(finding.status, (WARN, FAIL))
        self.assertNotEqual(finding.severity, "critical")


if __name__ == "__main__":
    unittest.main()
