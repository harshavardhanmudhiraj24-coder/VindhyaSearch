
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from crawler.worker import VindhyaCrawler


class TestJavaScriptShellHandling(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base_path = Path(self.temp_dir.name)

        self.crawler = VindhyaCrawler(
            db_path=str(self.base_path / "index.db"),
            frontier_path=str(self.base_path / "frontier.db"),
            moderation_path=str(self.base_path / "moderation.db"),
            max_depth=2,
            minimum_delay=1.0
        )

        self.url = "https://example.com/"
        self.crawler.add_seed(self.url)

        self.robots_allowed = patch.object(
            self.crawler.robots,
            "allowed",
            return_value=True
        )

        self.crawl_delay = patch.object(
            self.crawler.robots,
            "crawl_delay",
            return_value=1.0
        )

        self.politeness_wait = patch.object(
            self.crawler.politeness,
            "wait"
        )

        self.robots_allowed.start()
        self.crawl_delay.start()
        self.politeness_wait.start()

    def tearDown(self):
        self.robots_allowed.stop()
        self.crawl_delay.stop()
        self.politeness_wait.stop()

        self.crawler.close()
        self.temp_dir.cleanup()

    @staticmethod
    def javascript_shell_html():
        return """
        <!DOCTYPE html>
        <html>
            <head>
                <title>Student Portal</title>
                <script src="/static/app.js"></script>
            </head>
            <body>
                <div id="root"></div>
            </body>
        </html>
        """

    def fake_fetch(self, html):
        def fetch(url, before_request=None):
            if before_request:
                before_request(url)

            return {
                "url": url,
                "body": html
            }

        return fetch

    def test_javascript_shell_is_sent_for_review(self):
        html = self.javascript_shell_html()

        with patch.object(
            self.crawler.fetcher,
            "fetch",
            side_effect=self.fake_fetch(html)
        ):
            report = self.crawler.run(max_pages=1)

        self.assertEqual(report["processed"], 1)
        self.assertEqual(report["review"], 1)
        self.assertEqual(report["indexed"], 0)
        self.assertEqual(report["failed"], 0)

        record = self.crawler.moderation.get_record(
            self.url
        )

        self.assertIsNotNone(record)
        self.assertEqual(record["decision"], "REVIEW")
        self.assertIn(
            "JavaScript-rendered page",
            record["reason"]
        )

        self.assertEqual(
            self.crawler.index.search("Student Portal"),
            []
        )

        status = self.crawler.frontier.get_status(
            self.url
        )

        self.assertEqual(status["status"], "done")

    def test_javascript_shell_still_discovers_approved_links(self):
        html = """
        <!DOCTYPE html>
        <html>
            <head>
                <title>Student Portal</title>
                <script src="/static/app.js"></script>
            </head>
            <body>
                <div id="root"></div>
                <a href="/science">Science</a>
            </body>
        </html>
        """

        with patch.object(
            self.crawler.fetcher,
            "fetch",
            side_effect=self.fake_fetch(html)
        ):
            report = self.crawler.run(max_pages=1)

        self.assertEqual(report["review"], 1)
        self.assertEqual(report["indexed"], 0)
        self.assertEqual(report["failed"], 0)

        discovered = self.crawler.frontier.get_status(
            "https://example.com/science"
        )

        self.assertIsNotNone(discovered)
        self.assertEqual(discovered["status"], "pending")
        self.assertEqual(discovered["depth"], 1)


if __name__ == "__main__":
    unittest.main()
