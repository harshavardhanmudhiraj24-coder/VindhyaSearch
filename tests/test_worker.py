import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from crawler.worker import VindhyaCrawler
from crawler.fetcher import FetchError


class TestVindhyaCrawler(unittest.TestCase):

    def setUp(self):

        self.temp_dir = tempfile.TemporaryDirectory()

        self.base_path = Path(self.temp_dir.name)

        self.crawler = VindhyaCrawler(
            db_path=str(self.base_path / "index.db"),
            frontier_path=str(self.base_path / "frontier.db"),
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
    def html_page():

        return """
        <html>
            <head>
                <title>Mars Exploration</title>
            </head>
            <body>
                <h1>Mars</h1>
                <p>Mars is a planet in our solar system.</p>
                <a href="/space">Space</a>
            </body>
        </html>
        """

    def fake_fetch(self, url, before_request=None):

        if before_request:
            before_request(url)

        return {
            "url": url,
            "body": self.html_page()
        }

    def test_successful_crawl(self):

        with patch.object(
            self.crawler.fetcher,
            "fetch",
            side_effect=self.fake_fetch
        ):

            report = self.crawler.run(max_pages=1)

        self.assertEqual(report["processed"], 1)
        self.assertEqual(report["indexed"], 1)
        self.assertEqual(report["failed"], 0)

        results = self.crawler.index.search("Mars")

        self.assertEqual(len(results), 1)

        self.assertEqual(
            results[0]["title"],
            "Mars Exploration"
        )

    def test_successful_crawl_marks_url_done(self):

        with patch.object(
            self.crawler.fetcher,
            "fetch",
            side_effect=self.fake_fetch
        ):

            self.crawler.run(max_pages=1)

        status = self.crawler.frontier.get_status(
            self.url
        )

        self.assertEqual(status["status"], "done")

    def test_discovered_links_are_added(self):

        with patch.object(
            self.crawler.fetcher,
            "fetch",
            side_effect=self.fake_fetch
        ):

            self.crawler.run(max_pages=1)

        discovered = self.crawler.frontier.get_status(
            "https://example.com/space"
        )

        self.assertIsNotNone(discovered)

        self.assertEqual(
            discovered["status"],
            "pending"
        )

        self.assertEqual(
            discovered["depth"],
            1
        )

    def test_robots_blocked_url(self):

        with patch.object(
            self.crawler.robots,
            "allowed",
            return_value=False
        ):

            with patch.object(
                self.crawler.fetcher,
                "fetch",
                side_effect=self.fake_fetch
            ):

                report = self.crawler.run(max_pages=1)

        self.assertEqual(report["robots_skipped"], 1)
        self.assertEqual(report["indexed"], 0)
        self.assertEqual(report["failed"], 0)

        status = self.crawler.frontier.get_status(
            self.url
        )

        self.assertEqual(status["status"], "done")

    def test_fetch_failure(self):

        def failing_fetch(url, before_request=None):

            if before_request:
                before_request(url)

            raise FetchError("Test network failure")

        with patch.object(
            self.crawler.fetcher,
            "fetch",
            side_effect=failing_fetch
        ):

            report = self.crawler.run(max_pages=1)

        self.assertEqual(report["processed"], 1)
        self.assertEqual(report["failed"], 1)
        self.assertEqual(report["indexed"], 0)

        status = self.crawler.frontier.get_status(
            self.url
        )

        self.assertEqual(status["status"], "pending")
        self.assertEqual(status["attempts"], 1)

    def test_empty_page_is_not_indexed(self):

        def empty_fetch(url, before_request=None):

            if before_request:
                before_request(url)

            return {
                "url": url,
                "body": "<html><body></body></html>"
            }

        with patch.object(
            self.crawler.fetcher,
            "fetch",
            side_effect=empty_fetch
        ):

            report = self.crawler.run(max_pages=1)

        self.assertEqual(report["failed"], 1)
        self.assertEqual(report["indexed"], 0)

        self.assertEqual(
            self.crawler.index.search("Mars"),
            []
        )

    def test_maximum_pages_limit(self):

        self.crawler.add_seed(
            "https://example.org/",
            depth=0
        )

        with patch.object(
            self.crawler.fetcher,
            "fetch",
            side_effect=self.fake_fetch
        ):

            report = self.crawler.run(max_pages=1)

        self.assertEqual(report["processed"], 1)

    def test_invalid_maximum_pages(self):

        with self.assertRaises(ValueError):
            self.crawler.run(max_pages=0)

        with self.assertRaises(ValueError):
            self.crawler.run(max_pages="invalid")

    def test_domain_page_limit(self):

        for number in range(20):

            self.crawler.index.index_document(
                "https://example.com/page" + str(number),
                "Test Page",
                "Test content"
            )

        with patch.object(
            self.crawler.fetcher,
            "fetch",
            side_effect=self.fake_fetch
        ) as mocked_fetch:

            report = self.crawler.run(max_pages=5)

        self.assertEqual(report["processed"], 0)
        self.assertEqual(mocked_fetch.call_count, 0)

        self.assertIn(
            "example.com",
            report["capped_domains"]
        )


if __name__ == "__main__":
    unittest.main()
