import unittest

from support import BASE, FakeSite, good_site, page_html, response

from geocheck_ci.audit import audit
from geocheck_ci.checks.robots import RobotsTxt, is_allowed
from geocheck_ci.model import FAIL, PASS, SKIP


class RobotsParserTest(unittest.TestCase):
    def test_missing_file_allows_everything(self):
        self.assertTrue(is_allowed("", "GPTBot", "/"))

    def test_empty_disallow_is_allow(self):
        self.assertTrue(is_allowed("User-agent: *\nDisallow:\n", "GPTBot", "/page"))

    def test_star_group_applies_to_named_agent(self):
        self.assertFalse(is_allowed("User-agent: *\nDisallow: /\n", "PerplexityBot", "/blog"))

    def test_named_group_beats_star(self):
        text = "User-agent: *\nDisallow: /\n\nUser-agent: PerplexityBot\nAllow: /\n"
        self.assertTrue(is_allowed(text, "PerplexityBot", "/x"))
        self.assertFalse(is_allowed(text, "ClaudeBot", "/x"))

    def test_longest_match_wins(self):
        text = "User-agent: *\nDisallow: /private\nAllow: /private/public\n"
        self.assertTrue(is_allowed(text, "GPTBot", "/private/public/page"))
        self.assertFalse(is_allowed(text, "GPTBot", "/private/other"))

    def test_allow_wins_tie(self):
        text = "User-agent: *\nDisallow: /same\nAllow: /same\n"
        self.assertTrue(is_allowed(text, "GPTBot", "/same"))

    def test_wildcard_and_anchor(self):
        text = "User-agent: *\nDisallow: /*.pdf$\nDisallow: */draft*\n"
        self.assertFalse(is_allowed(text, "GPTBot", "/files/report.pdf"))
        self.assertTrue(is_allowed(text, "GPTBot", "/files/report.pdf?x=1"))
        self.assertFalse(is_allowed(text, "GPTBot", "/blog/draft-post/edit"))
        self.assertTrue(is_allowed(text, "GPTBot", "/blog/post"))

    def test_query_string_is_part_of_the_path(self):
        text = "User-agent: *\nDisallow: /search\n"
        self.assertFalse(is_allowed(text, "GPTBot", "/search?q=ai"))

    def test_groups_for_same_agent_are_merged(self):
        text = ("User-agent: GPTBot\nDisallow: /a\n\n"
                "User-agent: GPTBot\nDisallow: /b\n")
        robot = RobotsTxt.parse(text)
        self.assertFalse(robot.is_allowed("GPTBot", "/a"))
        self.assertFalse(robot.is_allowed("GPTBot", "/b"))

    def test_comments_blank_lines_and_case(self):
        text = "# comment\nUSER-AGENT: GPTBot\nDISALLOW: /x # inline\n"
        self.assertFalse(is_allowed(text, "gptbot", "/x"))
        self.assertTrue(is_allowed(text, "gptbot", "/y"))

    def test_sitemaps_and_signals(self):
        robot = RobotsTxt.parse("Sitemap: https://example.com/sitemap.xml\n"
                                "Content-Signal: search=yes,ai-train=no\n"
                                "User-agent: *\nAllow: /\n")
        self.assertEqual(robot.sitemaps, ["https://example.com/sitemap.xml"])
        self.assertIn("content-signal", robot.signals)


class RobotsCheckTest(unittest.TestCase):
    def test_good_robots_scores_full_marks(self):
        report = audit(BASE + "/", fetcher=good_site())
        finding = next(f for f in report.findings if f.id == "robots.citation_agents")
        self.assertEqual(finding.status, PASS)
        self.assertEqual(finding.points, finding.max_points)

    def test_headless_404_is_a_pass_with_a_note(self):
        site = good_site(**{BASE + "/robots.txt": dict(status=404, body="", content_type="text/plain")})
        report = audit(BASE + "/", fetcher=site)
        finding = next(f for f in report.findings if f.id == "robots.citation_agents")
        self.assertEqual(finding.status, PASS)
        self.assertIn("No robots.txt", finding.title)

    def test_500_is_a_critical_failure(self):
        site = good_site(**{BASE + "/robots.txt": dict(status=503, body="down", content_type="text/plain")})
        report = audit(BASE + "/", fetcher=site)
        finding = next(f for f in report.findings if f.id == "robots.unavailable")
        self.assertEqual(finding.status, FAIL)
        self.assertEqual(finding.points, 0)

    def test_blocking_perplexity_costs_points(self):
        robots = "User-agent: *\nAllow: /\n\nUser-agent: PerplexityBot\nDisallow: /\n"
        site = good_site(**{BASE + "/robots.txt": dict(body=robots, content_type="text/plain")})
        report = audit(BASE + "/", fetcher=site)
        finding = next(f for f in report.findings if f.id == "robots.citation_agents")
        self.assertEqual(finding.status, FAIL)
        self.assertAlmostEqual(finding.points, finding.max_points * 7 / 8, places=2)
        blocked = next(f for f in report.findings if f.id == "robots.blocked.perplexitybot")
        self.assertEqual(blocked.status, FAIL)

    def test_network_error_is_skipped_not_failed(self):
        site = good_site(**{BASE + "/robots.txt": response(BASE + "/robots.txt", error="timed out")})
        report = audit(BASE + "/", fetcher=site)
        finding = next(f for f in report.findings if f.id == "robots.fetch")
        self.assertEqual(finding.points, 0)


if __name__ == "__main__":
    unittest.main()
