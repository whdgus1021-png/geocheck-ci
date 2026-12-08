import json
import re
import unittest
import xml.etree.ElementTree as ET

from support import BASE, good_site

from geocheck_ci import report as reporters
from geocheck_ci.audit import audit
from geocheck_ci.model import AuditReport


class ReportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = audit(BASE + "/", fetcher=good_site())
        cls.bad = audit(BASE + "/", fetcher=good_site(**{
            BASE + "/": dict(body="<html><head><title>x</title></head><body><h1>a</h1></body></html>"),
            BASE + "/llms.txt": dict(status=404, body="", content_type="text/plain"),
        }))

    def test_json_is_round_trippable(self):
        data = json.loads(reporters.to_json(self.report))
        self.assertEqual(data["score"], self.report.score)
        restored = AuditReport.from_dict(data)
        self.assertEqual(restored.score, self.report.score)
        self.assertEqual(len(restored.findings), len(self.report.findings))
        self.assertIn("facts", data)

    def test_markdown_has_the_sections(self):
        text = reporters.markdown(self.report)
        self.assertIn("# AI-search readiness:", text)
        self.assertIn("| Area | Score | Weight |", text)
        self.assertIn("## All checks", text)
        self.assertIn("`robots.citation_agents`", text)

    def test_markdown_escapes_pipes(self):
        self.bad.findings[0].title = "a | b"
        text = reporters.markdown(self.bad)
        self.assertIn("a \\| b", text)

    def test_junit_is_valid_xml_with_matching_counts(self):
        xml = reporters.junit(self.bad)
        root = ET.fromstring(xml)
        self.assertEqual(root.tag, "testsuite")
        counts = self.bad.counts()
        self.assertEqual(int(root.get("failures")), counts["fail"])
        cases = root.findall("testcase")
        self.assertEqual(len(cases), len(self.bad.findings))
        self.assertEqual(int(root.get("skipped")), counts["skip"])
        self.assertTrue(any(case.find("failure") is not None for case in cases))

    def test_sarif_structure(self):
        data = json.loads(reporters.sarif(self.bad))
        self.assertEqual(data["version"], "2.1.0")
        run = data["runs"][0]
        self.assertEqual(run["tool"]["driver"]["name"], "geocheck-ci")
        self.assertTrue(run["results"])
        levels = {result["level"] for result in run["results"]}
        self.assertTrue(levels <= {"error", "warning"})
        for result in run["results"]:
            self.assertIn("ruleId", result)
            self.assertIn("message", result)

    def test_console_output_mentions_score(self):
        import io

        buffer = io.StringIO()
        reporters.console(self.report, out=buffer)
        text = buffer.getvalue()
        self.assertIn(f"{self.report.score} / 100", text)
        self.assertIn("AI crawler access", text)

    def test_write_creates_file(self):
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "r.md")
            reporters.write(path, reporters.markdown(self.report))
            self.assertTrue(os.path.getsize(path) > 100)


if __name__ == "__main__":
    unittest.main()
