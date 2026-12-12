import unittest
from unittest.mock import patch

from crawler.politeness import PolitenessManager


class TestGetOrigin(unittest.TestCase):

    def setUp(self):
        self.manager = PolitenessManager()

    def test_http_origin(self):
        self.assertEqual(
            self.manager.get_origin("http://example.com/page"),
            ("http", "example.com")
        )

    def test_https_origin(self):
        self.assertEqual(
            self.manager.get_origin("https://example.com/page"),
            ("https", "example.com")
        )

    def test_origin_with_port(self):
        self.assertEqual(
            self.manager.get_origin("https://example.com:8080/page"),
            ("https", "example.com:8080")
        )

    def test_invalid_scheme(self):
        with self.assertRaises(ValueError):
            self.manager.get_origin("ftp://example.com")

    def test_missing_hostname(self):
        with self.assertRaises(ValueError):
            self.manager.get_origin("https:///page")


class TestPolitenessManager(unittest.TestCase):

    def setUp(self):
        self.manager = PolitenessManager(minimum_delay=1.0)

    @patch("crawler.politeness.time.sleep")
    @patch("crawler.politeness.time.monotonic", return_value=100.0)
    def test_first_request_does_not_wait(self, mock_time, mock_sleep):
        self.manager.wait(
            "https://example.com/page",
            crawl_delay=3.0
        )

        mock_sleep.assert_not_called()

        origin = ("https", "example.com")

        self.assertEqual(
            self.manager.next_allowed[origin],
            103.0
        )

    @patch("crawler.politeness.time.sleep")
    @patch("crawler.politeness.time.monotonic", return_value=100.0)
    def test_second_request_waits_for_scheduled_time(
        self,
        mock_time,
        mock_sleep
    ):
        url = "https://example.com/page"

        self.manager.wait(url, crawl_delay=3.0)
        self.manager.wait(url, crawl_delay=3.0)

        mock_sleep.assert_called_once_with(3.0)

    @patch("crawler.politeness.time.sleep")
    @patch("crawler.politeness.time.monotonic", return_value=100.0)
    def test_different_origins_are_independent(
        self,
        mock_time,
        mock_sleep
    ):
        self.manager.wait(
            "https://example.com/page",
            crawl_delay=5.0
        )

        self.manager.wait(
            "https://another.com/page",
            crawl_delay=5.0
        )

        mock_sleep.assert_not_called()

        self.assertEqual(len(self.manager.next_allowed), 2)

    @patch("crawler.politeness.time.sleep")
    @patch("crawler.politeness.time.monotonic", return_value=100.0)
    def test_minimum_delay_is_enforced(
        self,
        mock_time,
        mock_sleep
    ):
        self.manager.wait(
            "https://example.com",
            crawl_delay=0.2
        )

        origin = ("https", "example.com")

        self.assertEqual(
            self.manager.next_allowed[origin],
            101.0
        )

    @patch("crawler.politeness.time.sleep")
    @patch("crawler.politeness.time.monotonic", return_value=100.0)
    def test_custom_minimum_delay(
        self,
        mock_time,
        mock_sleep
    ):
        manager = PolitenessManager(minimum_delay=4.0)

        manager.wait(
            "https://example.com",
            crawl_delay=1.0
        )

        origin = ("https", "example.com")

        self.assertEqual(
            manager.next_allowed[origin],
            104.0
        )

    @patch("crawler.politeness.time.sleep")
    @patch("crawler.politeness.time.monotonic", return_value=100.0)
    def test_invalid_delay_uses_minimum(
        self,
        mock_time,
        mock_sleep
    ):
        for value in (None, "invalid"):
            manager = PolitenessManager(minimum_delay=2.0)

            manager.wait(
                "https://example.com",
                crawl_delay=value
            )

            origin = ("https", "example.com")

            self.assertEqual(
                manager.next_allowed[origin],
                102.0
            )

    @patch("crawler.politeness.time.sleep")
    @patch("crawler.politeness.time.monotonic", return_value=100.0)
    def test_non_finite_delay_uses_minimum(
        self,
        mock_time,
        mock_sleep
    ):
        for value in (float("inf"), float("-inf"), float("nan")):
            manager = PolitenessManager(minimum_delay=2.0)

            manager.wait(
                "https://example.com",
                crawl_delay=value
            )

            origin = ("https", "example.com")

            self.assertEqual(
                manager.next_allowed[origin],
                102.0
            )

    @patch("crawler.politeness.time.sleep")
    @patch("crawler.politeness.time.monotonic", return_value=100.0)
    def test_reset_removes_one_origin(
        self,
        mock_time,
        mock_sleep
    ):
        self.manager.wait("https://example.com", 3.0)
        self.manager.wait("https://another.com", 3.0)

        self.manager.reset("https://example.com/page")

        self.assertNotIn(
            ("https", "example.com"),
            self.manager.next_allowed
        )

        self.assertIn(
            ("https", "another.com"),
            self.manager.next_allowed
        )

    @patch("crawler.politeness.time.sleep")
    @patch("crawler.politeness.time.monotonic", return_value=100.0)
    def test_clear_removes_all_origins(
        self,
        mock_time,
        mock_sleep
    ):
        self.manager.wait("https://example.com", 3.0)
        self.manager.wait("https://another.com", 3.0)

        self.manager.clear()

        self.assertEqual(
            self.manager.next_allowed,
            {}
        )


if __name__ == "__main__":
    unittest.main()
