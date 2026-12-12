import unittest
from unittest.mock import Mock, patch

from urllib.robotparser import RobotFileParser

from crawler.robots import RobotsManager
from crawler.fetcher import FetchError, HTTPStatusError


class TestRobotsURL(unittest.TestCase):

    def test_robots_url_https(self):
        result = RobotsManager.robots_url(
            "https://example.com/page"
        )
        self.assertEqual(
            result,
            "https://example.com/robots.txt"
        )

    def test_robots_url_with_port(self):
        result = RobotsManager.robots_url(
            "http://example.com:8080/page"
        )
        self.assertEqual(
            result,
            "http://example.com:8080/robots.txt"
        )


class TestRobotsDownload(unittest.TestCase):

    def setUp(self):
        self.manager = RobotsManager()
        self.manager.fetcher = Mock()

    def test_download_success(self):
        self.manager.fetcher.fetch.return_value = {
            "body": b"User-agent: *\nDisallow: /private"
        }

        result = self.manager._download(
            "https://example.com/page"
        )

        self.assertIn("Disallow: /private", result)

    def test_download_decodes_invalid_utf8(self):
        self.manager.fetcher.fetch.return_value = {
            "body": b"User-agent: *\nDisallow: /\xff"
        }

        result = self.manager._download(
            "https://example.com"
        )

        self.assertIsInstance(result, str)

    def test_download_404_returns_empty_rules(self):
        self.manager.fetcher.fetch.side_effect = (
            HTTPStatusError(404, "https://example.com/robots.txt")
        )

        result = self.manager._download(
            "https://example.com"
        )

        self.assertEqual(result, "")

    def test_download_other_http_error_fails_closed(self):
        self.manager.fetcher.fetch.side_effect = (
            HTTPStatusError(500, "https://example.com/robots.txt")
        )

        result = self.manager._download(
            "https://example.com"
        )

        self.assertIsNone(result)

    def test_download_network_error_fails_closed(self):
        self.manager.fetcher.fetch.side_effect = FetchError(
            "Network unavailable"
        )

        result = self.manager._download(
            "https://example.com"
        )

        self.assertIsNone(result)


class TestRobotsRules(unittest.TestCase):

    def setUp(self):
        self.manager = RobotsManager()

    def make_parser(self, content):
        parser = RobotFileParser()
        parser.parse(content.splitlines())
        return parser

    def test_allowed_when_no_rules_match(self):
        parser = self.make_parser(
            "User-agent: *\nDisallow: /private"
        )

        self.assertTrue(
            self.manager._longest_match(
                parser,
                "VindhyaSearchBot",
                "https://example.com/public"
            )
        )

    def test_disallowed_path(self):
        parser = self.make_parser(
            "User-agent: *\nDisallow: /private"
        )

        self.assertFalse(
            self.manager._longest_match(
                parser,
                "VindhyaSearchBot",
                "https://example.com/private/page"
            )
        )

    def test_allow_rule(self):
        parser = self.make_parser(
            "User-agent: *\nAllow: /public"
        )

        self.assertTrue(
            self.manager._longest_match(
                parser,
                "VindhyaSearchBot",
                "https://example.com/public/page"
            )
        )

    def test_longest_rule_wins(self):
        parser = self.make_parser(
            "User-agent: *\n"
            "Disallow: /private\n"
            "Allow: /private/public"
        )

        self.assertTrue(
            self.manager._longest_match(
                parser,
                "VindhyaSearchBot",
                "https://example.com/private/public/page"
            )
        )

    def test_wildcard_rule(self):
        parser = self.make_parser(
            "User-agent: *\nDisallow: /private/*/secret"
        )

        self.assertFalse(
            self.manager._longest_match(
                parser,
                "VindhyaSearchBot",
                "https://example.com/private/user/secret"
            )
        )

    def test_end_anchor_rule(self):
        parser = self.make_parser(
            "User-agent: *\nDisallow: /private$"
        )

        self.assertFalse(
            self.manager._longest_match(
                parser,
                "VindhyaSearchBot",
                "https://example.com/private"
            )
        )

        self.assertTrue(
            self.manager._longest_match(
                parser,
                "VindhyaSearchBot",
                "https://example.com/private/page"
            )
        )

    def test_query_string_matching(self):
        parser = self.make_parser(
            "User-agent: *\nDisallow: /search?secret=1"
        )

        self.assertFalse(
            self.manager._longest_match(
                parser,
                "VindhyaSearchBot",
                "https://example.com/search?secret=1"
            )
        )

    def test_no_robots_entries_allows_access(self):
        parser = self.make_parser("")

        self.assertTrue(
            self.manager._longest_match(
                parser,
                "VindhyaSearchBot",
                "https://example.com/page"
            )
        )


class TestRobotsManager(unittest.TestCase):

    def setUp(self):
        self.manager = RobotsManager()
        self.manager._download = Mock(
            return_value="User-agent: *\nDisallow: /private"
        )

    def test_allowed_downloads_and_checks_rules(self):
        result = self.manager.allowed(
            "https://example.com/public"
        )

        self.assertTrue(result)
        self.manager._download.assert_called_once()

    def test_disallowed_downloads_and_checks_rules(self):
        result = self.manager.allowed(
            "https://example.com/private/page"
        )

        self.assertFalse(result)

    def test_cache_avoids_second_download(self):
        self.manager.allowed(
            "https://example.com/public"
        )

        self.manager.allowed(
            "https://example.com/another"
        )

        self.manager._download.assert_called_once()

    def test_fetch_failure_blocks_access(self):
        self.manager._download.return_value = None

        result = self.manager.allowed(
            "https://example.com/public"
        )

        self.assertFalse(result)

    def test_404_empty_rules_allow_access(self):
        self.manager._download.return_value = ""

        result = self.manager.allowed(
            "https://example.com/public"
        )

        self.assertTrue(result)

    def test_expired_cache_downloads_again(self):
        self.manager.cache_seconds = 0

        self.manager.allowed(
            "https://example.com/public"
        )

        self.manager.allowed(
            "https://example.com/public"
        )

        self.assertEqual(
            self.manager._download.call_count,
            2
        )


class TestCrawlDelay(unittest.TestCase):

    def setUp(self):
        self.manager = RobotsManager()

    def add_rules(self, content):
        parser = RobotFileParser()
        parser.parse(content.splitlines())

        self.manager.cache[
            ("https", "example.com")
        ] = {
            "time": 1000,
            "parser": parser
        }

    def test_crawl_delay_from_user_agent(self):
        self.add_rules(
            "User-agent: VindhyaSearchBot\n"
            "Crawl-delay: 5"
        )

        self.assertEqual(
            self.manager.crawl_delay(
                "https://example.com"
            ),
            5.0
        )

    def test_crawl_delay_wildcard_fallback(self):
        self.add_rules(
            "User-agent: *\n"
            "Crawl-delay: 3"
        )

        self.assertEqual(
            self.manager.crawl_delay(
                "https://example.com"
            ),
            3.0
        )

    def test_minimum_crawl_delay(self):
        self.add_rules(
            "User-agent: *\n"
            "Crawl-delay: 0.2"
        )

        self.assertEqual(
            self.manager.crawl_delay(
                "https://example.com"
            ),
            1.0
        )

    def test_default_crawl_delay_without_cache(self):
        self.assertEqual(
            self.manager.crawl_delay(
                "https://example.com"
            ),
            10.0
        )


if __name__ == "__main__":
    unittest.main()
