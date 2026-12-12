
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from crawler.worker import (
    VindhyaCrawler,
    AllowlistDenied
)
from crawler.allowlist import DomainAllowlist
from crawler.fetcher import FetchError


class TestVindhyaCrawler(unittest.TestCase):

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
    def html_page():

        return """
        <html>
            <head>
                <title>Mars Exploration</title>
            </head>
            <body>
                <h1>Mars</h1>
                <p>
                    Mars is a planet in our solar system.
                    It is an important subject in astronomy
                    and space exploration. Scientists study
                    Mars to understand other planets.
                </p>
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
        self.assertEqual(report["accepted"], 1)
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

    # STUDENT ALLOWLIST TESTS

    def enable_student_allowlist(self):

        self.crawler.allowlist = DomainAllowlist([
            "https://example.com/"
        ])

    def test_approved_seed_is_allowed(self):

        self.enable_student_allowlist()

        added = self.crawler.add_seed(
            "https://example.com/science"
        )

        self.assertTrue(added)

    def test_unapproved_seed_is_rejected(self):

        self.enable_student_allowlist()

        with self.assertRaises(ValueError):
            self.crawler.add_seed(
                "https://youtube.com/"
            )

    def test_external_discovered_link_is_blocked(self):

        self.enable_student_allowlist()

        html = """
        <html>
            <head><title>Science</title></head>
            <body>
                <p>
                    Science education and research help students
                    understand the natural world. Scientific
                    discoveries are made through observation,
                    experiments, evidence and careful analysis.
                    Students learn how matter, energy and living
                    organisms interact. Physics, chemistry and
                    biology are important branches of science.
                    Research helps people explain natural events
                    and develop new knowledge and technology.
                </p>
                <a href="https://youtube.com/">External video</a>
                <a href="/science">Approved science page</a>
            </body>
        </html>
        """

        def fetch_with_external_link(url, before_request=None):

            if before_request:
                before_request(url)

            return {
                "url": url,
                "body": html
            }

        with patch.object(
            self.crawler.fetcher,
            "fetch",
            side_effect=fetch_with_external_link
        ):

            report = self.crawler.run(max_pages=1)

        self.assertEqual(report["indexed"], 1)
        self.assertEqual(
            report["disallowed_links_skipped"],
            1
        )

        self.assertIsNone(
            self.crawler.frontier.get_status(
                "https://youtube.com/"
            )
        )

        self.assertIsNotNone(
            self.crawler.frontier.get_status(
                "https://example.com/science"
            )
        )

    def test_redirect_to_unapproved_domain_is_blocked(self):

        self.enable_student_allowlist()

        def redirect_fetch(url, before_request=None):

            if before_request:
                before_request(url)
                before_request("https://youtube.com/")

            return {
                "url": url,
                "body": self.html_page()
            }

        with patch.object(
            self.crawler.fetcher,
            "fetch",
            side_effect=redirect_fetch
        ):

            report = self.crawler.run(max_pages=1)

        self.assertEqual(report["allowlist_skipped"], 1)
        self.assertEqual(report["indexed"], 0)
        self.assertEqual(report["failed"], 0)

        self.assertEqual(
            self.crawler.frontier.get_status(
                self.url
            )["status"],
            "done"
        )

    def test_unapproved_final_url_is_blocked(self):

        self.enable_student_allowlist()

        def external_final_fetch(url, before_request=None):

            if before_request:
                before_request(url)

            return {
                "url": "https://youtube.com/",
                "body": self.html_page()
            }

        with patch.object(
            self.crawler.fetcher,
            "fetch",
            side_effect=external_final_fetch
        ):

            report = self.crawler.run(max_pages=1)

        self.assertEqual(report["allowlist_skipped"], 1)
        self.assertEqual(report["indexed"], 0)

        self.assertEqual(
            self.crawler.index.search("Mars"),
            []
        )

    # STUDENT CONTENT FILTER INTEGRATION TESTS

    def test_rejected_page_is_not_indexed(self):

        html = """
        <html>
            <head>
                <title>Online Casino Games</title>
                <meta name="description"
                      content="Play casino games and online betting.">
            </head>
            <body>
                <p>
                    This page provides information about games,
                    account registration, payment options and
                    casino services for visitors.
                </p>
            </body>
        </html>
        """

        def rejected_fetch(url, before_request=None):

            if before_request:
                before_request(url)

            return {
                "url": url,
                "body": html
            }

        with patch.object(
            self.crawler.fetcher,
            "fetch",
            side_effect=rejected_fetch
        ):

            report = self.crawler.run(max_pages=1)

        self.assertEqual(report["rejected"], 1)
        self.assertEqual(report["indexed"], 0)

        self.assertEqual(
            self.crawler.index.search("casino"),
            []
        )

        record = self.crawler.moderation.get_record(
            self.url
        )

        self.assertIsNotNone(record)
        self.assertEqual(record["decision"], "REJECT")

        self.assertEqual(
            self.crawler.frontier.get_status(
                self.url
            )["status"],
            "done"
        )

    def test_review_page_is_not_indexed(self):

        html = """
        <html>
            <head>
                <title>Latest Updates</title>
            </head>
            <body>
                <p>
                    Here are some updates and information for visitors.
                    Read the latest posts and explore the website.
                </p>
            </body>
        </html>
        """

        def review_fetch(url, before_request=None):

            if before_request:
                before_request(url)

            return {
                "url": url,
                "body": html
            }

        with patch.object(
            self.crawler.fetcher,
            "fetch",
            side_effect=review_fetch
        ):

            report = self.crawler.run(max_pages=1)

        self.assertEqual(report["review"], 1)
        self.assertEqual(report["indexed"], 0)

        record = self.crawler.moderation.get_record(
            self.url
        )

        self.assertIsNotNone(record)
        self.assertEqual(record["decision"], "REVIEW")

        self.assertEqual(
            self.crawler.frontier.get_status(
                self.url
            )["status"],
            "done"
        )

    def test_rejected_page_still_discovers_approved_links(self):

        self.enable_student_allowlist()
        self.crawler.follow_links_from_non_accepted = True

        html = """
        <html>
            <head>
                <title>Online Casino Games</title>
                <meta name="description"
                      content="Play casino games and online betting.">
            </head>
            <body>
                <p>
                    This page provides information about games,
                    account registration, payment options and
                    casino services for visitors.
                </p>
                <a href="/science">Science page</a>
            </body>
        </html>
        """

        def rejected_fetch(url, before_request=None):

            if before_request:
                before_request(url)

            return {
                "url": url,
                "body": html
            }

        with patch.object(
            self.crawler.fetcher,
            "fetch",
            side_effect=rejected_fetch
        ):

            report = self.crawler.run(max_pages=1)

        self.assertEqual(report["rejected"], 1)

        self.assertIsNotNone(
            self.crawler.frontier.get_status(
                "https://example.com/science"
            )
        )

    def test_review_page_still_discovers_approved_links(self):

        self.enable_student_allowlist()

        html = """
        <html>
            <head>
                <title>Latest Updates</title>
            </head>
            <body>
                <p>
                    Here are some updates and information for visitors.
                    Read the latest posts and explore the website.
                </p>
                <a href="/science">Science page</a>
            </body>
        </html>
        """

        def review_fetch(url, before_request=None):

            if before_request:
                before_request(url)

            return {
                "url": url,
                "body": html
            }

        with patch.object(
            self.crawler.fetcher,
            "fetch",
            side_effect=review_fetch
        ):

            report = self.crawler.run(max_pages=1)

        self.assertEqual(report["review"], 1)

        self.assertIsNotNone(
            self.crawler.frontier.get_status(
                "https://example.com/science"
            )
        )


if __name__ == "__main__":
    unittest.main()
