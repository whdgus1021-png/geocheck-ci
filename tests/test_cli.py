"""End-to-end: a real local HTTP server, the real fetch path, the real CLI."""

import functools
import http.server
import json
import os
import tempfile
import threading
import unittest

import support

from geocheck_ci.cli import EXIT_ERROR, EXIT_GATE_FAILED, EXIT_OK, main


def _make_handler(directory: str):
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=directory, **kwargs)

        def log_message(self, *args):  # keep test output clean
            pass

    return Handler


class CliEndToEndTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.mkdtemp()
        files = {
            "index.html": support.page_html(canonical="http://127.0.0.1:PORT/"),
            "robots.txt": support.ROBOTS_OK.replace("https://example.com/sitemap.xml", "http://127.0.0.1:PORT/sitemap.xml"),
            "llms.txt": support.LLMS_OK.replace("https://example.com", "http://127.0.0.1:PORT"),
            "llms-full.txt": "# Full\n\n" + "Body text. " * 500,
            "sitemap.xml": support.SITEMAP_OK.replace("https://example.com", "http://127.0.0.1:PORT"),
        }
        for name, content in files.items():
            with open(os.path.join(cls.folder, name), "w", encoding="utf-8") as handle:
                handle.write(content)
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(cls.folder))
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        # rewrite the placeholder port in the fixtures
        for name in files:
            path = os.path.join(cls.folder, name)
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(text.replace("PORT", str(cls.port)))

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.base = f"http://127.0.0.1:{self.port}/"
        self.out = tempfile.mkdtemp()

    def test_audit_passes_and_writes_every_report(self):
        code = main(["audit", self.base, "--out-dir", self.out, "--no-color", "--quiet"])
        self.assertEqual(code, EXIT_OK)
        for name in ("geocheck.json", "geocheck.md", "geocheck-junit.xml", "geocheck.sarif"):
            path = os.path.join(self.out, name)
            self.assertTrue(os.path.exists(path), name)
            self.assertGreater(os.path.getsize(path), 50, name)
        data = json.load(open(os.path.join(self.out, "geocheck.json")))
        self.assertGreaterEqual(data["score"], 90)
        self.assertEqual(data["facts"]["lang"], "en")

    def test_fail_under_gate(self):
        code = main(["audit", self.base, "--quiet", "--fail-under", "101"])
        self.assertEqual(code, EXIT_GATE_FAILED)

    def test_fail_on_severity_gate_with_no_failures(self):
        code = main(["audit", self.base, "--quiet", "--fail-on-severity", "critical"])
        self.assertEqual(code, EXIT_OK)

    def test_unreachable_host_exits_2(self):
        code = main(["audit", "http://127.0.0.1:9/", "--quiet", "--timeout", "2"])
        self.assertEqual(code, EXIT_ERROR)

    def test_missing_path_is_404_and_scores_zero(self):
        code = main(["audit", self.base + "nope", "--quiet", "--json", os.path.join(self.out, "x.json")])
        data = json.load(open(os.path.join(self.out, "x.json")))
        self.assertEqual(data["score"], 0)
        self.assertEqual(data["findings"][0]["id"], "fetch.status")
        self.assertEqual(code, EXIT_OK)

    def test_rules_and_version_commands(self):
        self.assertEqual(main(["version"]), EXIT_OK)
        self.assertEqual(main(["rules"]), EXIT_OK)

    def test_pro_command_without_pro_installed(self):
        self.assertEqual(main(["compare", "a.json", "b.json"]), EXIT_ERROR)


if __name__ == "__main__":
    unittest.main()
