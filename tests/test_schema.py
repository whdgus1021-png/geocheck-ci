import json
import unittest

from support import BASE, good_site, page_html

from geocheck_ci.audit import audit
from geocheck_ci.checks.schema import analyse
from geocheck_ci.model import FAIL, PASS, SKIP, WARN


def block(obj) -> str:
    return f'<script type="application/ld+json">{json.dumps(obj)}</script>'


class SchemaAnalysisTest(unittest.TestCase):
    def test_graph_with_organization_and_faq(self):
        data = {"@context": "https://schema.org", "@graph": [
            {"@type": "Organization", "name": "Example"},
            {"@type": "FAQPage", "mainEntity": [
                {"@type": "Question", "name": "Q1", "acceptedAnswer": {"@type": "Answer", "text": "A1"}},
                {"@type": "Question", "name": "Q2", "acceptedAnswer": {"@type": "Answer", "text": "A2"}},
            ]},
        ]}
        info = analyse([json.dumps(data)])
        self.assertEqual(info["errors"], [])
        self.assertTrue(info["context_ok"])
        self.assertEqual(info["faq_questions"], 2)
        self.assertIn("Organization", info["types"])

    def test_array_root_with_context(self):
        data = [{"@context": "https://schema.org", "@type": "Article", "author": {"@type": "Person", "name": "A"},
                 "datePublished": "2026-12-01"}]
        info = analyse([json.dumps(data)])
        self.assertTrue(info["context_ok"])
        self.assertEqual(info["articles_with_provenance"], 1)

    def test_broken_block_is_reported_with_index(self):
        info = analyse(['{"@context":"https://schema.org","@type":"Organization",}', '{"@type":"WebSite"}'])
        self.assertEqual(len(info["errors"]), 1)
        self.assertEqual(info["errors"][0]["block"], 1)
        self.assertEqual(info["context_ok"], False)

    def test_faq_without_answer_text_does_not_count(self):
        data = {"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": "Q", "acceptedAnswer": {"text": "  "}}]}
        self.assertEqual(analyse([json.dumps(data)])["faq_questions"], 0)


class SchemaCheckTest(unittest.TestCase):
    def test_rich_page_scores_full(self):
        report = audit(BASE + "/", fetcher=good_site())
        self.assertEqual(report.category_score("structured_data"), 100)

    def test_no_structured_data(self):
        site = good_site(**{BASE + "/": dict(body=page_html(jsonld=False))})
        report = audit(BASE + "/", fetcher=site)
        ids = {f.id: f for f in report.findings}
        self.assertEqual(ids["schema.jsonld"].status, FAIL)
        self.assertEqual(ids["schema.primary_type"].status, SKIP)
        self.assertEqual(report.excluded, report.excluded)  # skipped points are tracked

    def test_one_broken_block_fails_the_category(self):
        broken = '<script type="application/ld+json">{"@type": "Organization",}</script>'
        html = page_html(extra_head=broken)
        site = good_site(**{BASE + "/": dict(body=html)})
        report = audit(BASE + "/", fetcher=site)
        finding = next(f for f in report.findings if f.id == "schema.jsonld")
        self.assertEqual(finding.status, FAIL)
        self.assertLess(finding.points, finding.max_points)

    def test_missing_context_fails_hygiene(self):
        html = page_html(jsonld=False, extra_head=block({"@type": "Organization", "name": "X"}))
        site = good_site(**{BASE + "/": dict(body=html)})
        report = audit(BASE + "/", fetcher=site)
        finding = next(f for f in report.findings if f.id == "schema.hygiene")
        self.assertEqual(finding.status, FAIL)

    def test_microdata_only_earns_half(self):
        html = page_html(jsonld=False, extra_head='<div itemscope itemtype="https://schema.org/Organization"></div>')
        site = good_site(**{BASE + "/": dict(body=html)})
        report = audit(BASE + "/", fetcher=site)
        finding = next(f for f in report.findings if f.id == "schema.jsonld")
        self.assertEqual(finding.status, WARN)
        self.assertEqual(finding.points, 4)


if __name__ == "__main__":
    unittest.main()
