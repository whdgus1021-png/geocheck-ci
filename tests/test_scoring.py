import unittest

from support import BASE, good_site, page_html

from geocheck_ci.audit import audit
from geocheck_ci.model import (CATEGORY_BUDGET, CRITICAL, FAIL, INFO, MAJOR, MINOR, PASS, SKIP,
                               Finding, AuditReport)


class ScoringTest(unittest.TestCase):
    def test_empty_report_is_zero(self):
        self.assertEqual(AuditReport(url=BASE).score, 0)

    def test_perfect_report_is_100(self):
        report = AuditReport(url=BASE)
        for category, budget in CATEGORY_BUDGET.items():
            report.findings.append(Finding(f"{category}.all", category, PASS, budget, budget, INFO, "ok"))
        self.assertEqual(report.score, 100)
        self.assertEqual(report.grade, "A")

    def test_skipped_checks_are_removed_from_the_denominator(self):
        report = AuditReport(url=BASE)
        report.findings.append(Finding("robots.a", "crawler_access", SKIP, 0, 25, INFO, "x"))
        report.findings.append(Finding("meta.a", "metadata", PASS, 18, 18, INFO, "ok"))
        self.assertEqual(report.score, 100)
        self.assertEqual(report.possible, 18)
        self.assertEqual(report.excluded, 25)

    def test_zero_weight_findings_do_not_move_the_score(self):
        report = AuditReport(url=BASE)
        report.findings.append(Finding("meta.a", "metadata", PASS, 18, 18, INFO, "ok"))
        report.findings.append(Finding("meta.detail", "metadata", FAIL, 0, 0, MINOR, "detail only"))
        self.assertEqual(report.score, 100)

    def test_grades(self):
        for awarded, expected in ((100, "A"), (85, "B"), (70, "C"), (50, "D"), (20, "F")):
            report = AuditReport(url=BASE)
            report.findings.append(Finding("meta.a", "metadata", PASS, awarded * 18 / 100, 18, INFO, "x"))
            self.assertEqual(report.grade, expected, awarded)

    def test_category_score_none_when_skipped(self):
        report = AuditReport(url=BASE)
        report.findings.append(Finding("robots.a", "crawler_access", SKIP, 0, 25, INFO, "x"))
        self.assertIsNone(report.category_score("crawler_access"))

    def test_critical_detection(self):
        report = AuditReport(url=BASE)
        report.findings.append(Finding("x", "metadata", FAIL, 0, 2, MAJOR, "major"))
        self.assertFalse(report.has_critical_failure())
        self.assertEqual(report.worst_severity(), "major")
        report.findings.append(Finding("y", "metadata", FAIL, 0, 2, CRITICAL, "critical"))
        self.assertTrue(report.has_critical_failure())
        self.assertEqual(report.worst_severity(), "critical")

    def test_real_page_score_is_bounded(self):
        report = audit(BASE + "/", fetcher=good_site())
        self.assertGreaterEqual(report.score, 90)
        self.assertLessEqual(report.score, 100)
        self.assertEqual(report.possible, 100)

    def test_bad_page_scores_low(self):
        from geocheck_ci.fetch import Response

        empty = "<html><head></head><body></body></html>"
        site = good_site(**{
            BASE + "/": dict(body=empty),
            BASE + "/llms.txt": dict(status=404, body="", content_type="text/plain"),
            BASE + "/sitemap.xml": dict(status=404, body="", content_type="text/plain"),
            BASE + "/robots.txt": dict(body="User-agent: *\nDisallow: /\n", content_type="text/plain"),
        })
        report = audit(BASE + "/", fetcher=site)
        self.assertLess(report.score, 30)
        self.assertIn(report.grade, ("F", "D"))


if __name__ == "__main__":
    unittest.main()
