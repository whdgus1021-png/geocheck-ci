import unittest

from support import BASE, LLMS_OK, ROBOTS_OK, SITEMAP_OK, good_site, page_html

from geocheck_ci.audit import audit
from geocheck_ci.checks.llms import parse_llms
from geocheck_ci.model import FAIL, PASS, SKIP, WARN


class LlmsParseTest(unittest.TestCase):
    def test_valid_file(self):
        parsed = parse_llms(LLMS_OK)
        self.assertTrue(parsed.ok_format)
        self.assertEqual(parsed.title, "Example Co")
        self.assertTrue(parsed.summary.startswith("Audits and fixes"))
        self.assertEqual(parsed.sections, 2)
        self.assertEqual(parsed.links, 3)
        self.assertEqual(parsed.absolute_links, 3)

    def test_missing_h1(self):
        parsed = parse_llms("Example Co\n\n> summary\n- [a](https://example.com/a)\n")
        self.assertFalse(parsed.ok_format)
        self.assertIn("first line is not an H1", " ".join(parsed.notes))

    def test_relative_links_flagged(self):
        parsed = parse_llms("# Site\n\n> s\n- [a](/a)\n- [b](/b)\n- [c](/c)\n")
        self.assertEqual(parsed.links, 3)
        self.assertEqual(parsed.absolute_links, 0)
        self.assertIn("relative", " ".join(parsed.notes))


class DiscoveryCheckTest(unittest.TestCase):
    def test_clean_site_gets_full_discovery(self):
        report = audit(BASE + "/", fetcher=good_site())
        self.assertEqual(report.category_score("discovery"), 100)

    def test_html_at_llms_txt_is_a_soft_404(self):
        site = good_site(**{BASE + "/llms.txt": dict(body=page_html())})
        report = audit(BASE + "/", fetcher=site)
        finding = next(f for f in report.findings if f.id == "llms.soft_404")
        self.assertEqual(finding.status, FAIL)
        self.assertNotIn("llms.format", [f.id for f in report.findings])

    def test_missing_llms_txt(self):
        site = good_site(**{BASE + "/llms.txt": dict(status=404, body="", content_type="text/plain")})
        report = audit(BASE + "/", fetcher=site)
        finding = next(f for f in report.findings if f.id == "llms.missing")
        self.assertEqual(finding.status, FAIL)

    def test_thin_llms_txt_only_earns_partial_points(self):
        site = good_site(**{BASE + "/llms.txt": dict(body="# Site\n\n> one line\n\n- [a](https://example.com/a)\n",
                                                     content_type="text/plain")})
        report = audit(BASE + "/", fetcher=site)
        finding = next(f for f in report.findings if f.id == "llms.format")
        self.assertEqual(finding.status, WARN)
        self.assertLess(finding.points, finding.max_points)

    def test_sitemap_missing_lists_nothing(self):
        site = good_site(**{BASE + "/sitemap.xml": dict(status=404, body="", content_type="text/plain")})
        report = audit(BASE + "/", fetcher=site)
        finding = next(f for f in report.findings if f.id == "sitemap.missing")
        self.assertEqual(finding.status, FAIL)

    def test_sitemap_page_not_listed(self):
        sitemap = SITEMAP_OK.replace(BASE + "/</loc>", BASE + "/other</loc>")
        site = good_site(**{BASE + "/sitemap.xml": dict(body=sitemap, content_type="application/xml")})
        report = audit(BASE + "/", fetcher=site)
        finding = next(f for f in report.findings if f.id == "sitemap.covers_page")
        self.assertEqual(finding.status, WARN)
        self.assertLess(finding.points, finding.max_points)

    def test_sitemap_index(self):
        index = ('<?xml version="1.0"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                 '<sitemap><loc>https://example.com/sitemap-pages.xml</loc></sitemap></sitemapindex>')
        site = good_site(**{BASE + "/sitemap.xml": dict(body=index, content_type="application/xml")})
        report = audit(BASE + "/", fetcher=site)
        finding = next(f for f in report.findings if f.id == "sitemap.index")
        self.assertEqual(finding.status, PASS)

    def test_invalid_sitemap_xml(self):
        site = good_site(**{BASE + "/sitemap.xml": dict(body="<urlset><url>", content_type="application/xml")})
        report = audit(BASE + "/", fetcher=site)
        finding = next(f for f in report.findings if f.id == "sitemap.invalid")
        self.assertEqual(finding.status, FAIL)

    def test_subpath_site_uses_its_own_llms_txt(self):
        html = page_html(canonical=BASE + "/blog/")
        site = good_site(**{
            BASE + "/blog/": dict(body=html),
            BASE + "/blog/llms.txt": dict(body=LLMS_OK, content_type="text/plain"),
            BASE + "/blog/sitemap.xml": dict(body=SITEMAP_OK.replace(BASE + "/<", BASE + "/blog/<"),
                                             content_type="application/xml"),
        })
        report = audit(BASE + "/blog/", fetcher=site)
        self.assertIn(BASE + "/blog/llms.txt", site.requests)
        self.assertEqual(report.category_score("discovery"), 100)

    def test_subpath_page_follows_sitemap_declared_in_robots(self):
        """A page two levels down finds the sitemap its sub-site declares in robots.txt."""
        html = page_html(canonical=BASE + "/blog/post/")
        sitemap = SITEMAP_OK.replace(BASE + "/</loc>", BASE + "/blog/post/</loc>")
        robots = ROBOTS_OK + "\nSitemap: " + BASE + "/blog/sitemap.xml\n"
        site = good_site(**{
            BASE + "/blog/post/": dict(body=html),
            BASE + "/robots.txt": dict(body=robots, content_type="text/plain"),
            BASE + "/blog/sitemap.xml": dict(body=sitemap, content_type="application/xml"),
        })
        report = audit(BASE + "/blog/post/", fetcher=site)
        self.assertIn(BASE + "/blog/sitemap.xml", site.requests)
        finding = next(f for f in report.findings if f.id == "sitemap.covers_page")
        self.assertEqual(finding.status, PASS)
        self.assertEqual(finding.points, finding.max_points)

    def test_subpath_page_reads_the_subsite_own_robots(self):
        """The sub-site's robots.txt counts too, even when the origin declares nothing for it."""
        html = page_html(canonical=BASE + "/blog/post/")
        sitemap = SITEMAP_OK.replace(BASE + "/</loc>", BASE + "/blog/post/</loc>")
        site = good_site(**{
            BASE + "/blog/post/": dict(body=html),
            BASE + "/blog/robots.txt": dict(body="User-agent: *\nAllow: /\n\nSitemap: "
                                              + BASE + "/blog/sitemap.xml\n",
                                            content_type="text/plain"),
            BASE + "/blog/sitemap.xml": dict(body=sitemap, content_type="application/xml"),
        })
        report = audit(BASE + "/blog/post/", fetcher=site)
        self.assertIn(BASE + "/blog/sitemap.xml", site.requests)
        finding = next(f for f in report.findings if f.id == "sitemap.covers_page")
        self.assertEqual(finding.status, PASS)

    def test_sitemap_for_another_subtree_is_not_used(self):
        """A Sitemap: line that covers a different sub-site is ignored."""
        html = page_html(canonical=BASE + "/blog/post/")
        robots = ROBOTS_OK + "\nSitemap: " + BASE + "/shop/sitemap.xml\n"
        site = good_site(**{
            BASE + "/blog/post/": dict(body=html),
            BASE + "/robots.txt": dict(body=robots, content_type="text/plain"),
            BASE + "/shop/sitemap.xml": dict(body=SITEMAP_OK, content_type="application/xml"),
        })
        report = audit(BASE + "/blog/post/", fetcher=site)
        self.assertNotIn(BASE + "/shop/sitemap.xml", site.requests)
        self.assertIn(BASE + "/sitemap.xml", site.requests)
        finding = next(f for f in report.findings if f.id == "sitemap.covers_page")
        self.assertEqual(finding.status, WARN)


if __name__ == "__main__":
    unittest.main()
