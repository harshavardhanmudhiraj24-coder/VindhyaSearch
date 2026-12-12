import tempfile
import time
import unittest
from pathlib import Path

from frontier.url_frontier import URLFrontier


class TestURLFrontier(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = str(
            Path(self.temp_dir.name) / "test_frontier.db"
        )
        self.frontier = URLFrontier(
            self.db_path,
            lease_seconds=0.2
        )

    def tearDown(self):
        self.frontier.close()
        self.temp_dir.cleanup()

    def test_add_url(self):
        result = self.frontier.add(
            "https://example.com",
            depth=0
        )
        self.assertTrue(result)

    def test_duplicate_url(self):
        self.frontier.add("https://example.com")
        result = self.frontier.add("https://EXAMPLE.COM/")
        self.assertFalse(result)

    def test_url_normalization(self):
        normalized = URLFrontier.normalize_url(
            "HTTPS://Example.COM:443/path#section"
        )
        self.assertEqual(
            normalized,
            "https://example.com/path"
        )

    def test_invalid_url(self):
        invalid_urls = [
            "",
            "ftp://example.com",
            "https://",
            "https://user:pass@example.com",
            "https://example.com/path with spaces"
        ]

        for url in invalid_urls:
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    URLFrontier.normalize_url(url)

    def test_negative_depth(self):
        with self.assertRaises(ValueError):
            self.frontier.add(
                "https://example.com",
                depth=-1
            )

    def test_claim_url(self):
        self.frontier.add("https://example.com")

        claimed = self.frontier.claim(limit=1)

        self.assertEqual(len(claimed), 1)
        self.assertEqual(
            claimed[0][0],
            "https://example.com/"
        )

        status = self.frontier.get_status(
            "https://example.com"
        )

        self.assertEqual(status["status"], "processing")
        self.assertEqual(status["attempts"], 1)

    def test_mark_done(self):
        self.frontier.add("https://example.com")
        self.frontier.claim()

        result = self.frontier.mark(
            "https://example.com",
            "done"
        )

        self.assertTrue(result)

        status = self.frontier.get_status(
            "https://example.com"
        )

        self.assertEqual(status["status"], "done")

    def test_duplicate_claim_prevention(self):
        self.frontier.add("https://example.com")

        first = self.frontier.claim()
        second = self.frontier.claim()

        self.assertEqual(len(first), 1)
        self.assertEqual(len(second), 0)

    def test_domain_exclusion(self):
        self.frontier.add("https://example.com")
        self.frontier.add("https://example.org")

        claimed = self.frontier.claim(
            limit=2,
            exclude_domains={"example.com"}
        )

        self.assertEqual(len(claimed), 1)
        self.assertIn("example.org", claimed[0][0])

    def test_url_exclusion(self):
        self.frontier.add("https://example.com")
        self.frontier.add("https://example.org")

        claimed = self.frontier.claim(
            limit=2,
            exclude_urls={"https://example.com"}
        )

        self.assertEqual(len(claimed), 1)
        self.assertIn("example.org", claimed[0][0])

    def test_retry_after_failure(self):
        self.frontier.add("https://example.com")
        self.frontier.claim()

        self.frontier.fail(
            "https://example.com",
            error="Temporary error",
            retryable=True
        )

        status = self.frontier.get_status(
            "https://example.com"
        )

        self.assertEqual(status["status"], "pending")
        self.assertEqual(status["attempts"], 1)
        self.assertGreater(status["next_fetch_at"], time.time())

    def test_non_retryable_failure(self):
        self.frontier.add("https://example.com")
        self.frontier.claim()

        self.frontier.fail(
            "https://example.com",
            error="Permanent error",
            retryable=False
        )

        status = self.frontier.get_status(
            "https://example.com"
        )

        self.assertEqual(status["status"], "failed")

    def test_retry_limit(self):
        self.frontier.add("https://example.com")

        for attempt in range(URLFrontier.MAX_ATTEMPTS):
            claimed = self.frontier.claim()

            self.assertEqual(len(claimed), 1)

            self.frontier.fail(
                "https://example.com",
                error="Retry test",
                retryable=True
            )

            status = self.frontier.get_status(
                "https://example.com"
            )

            if attempt < URLFrontier.MAX_ATTEMPTS - 1:
                self.assertEqual(status["status"], "pending")
                self.frontier.db.execute(
                    "UPDATE frontier SET next_fetch_at = 0"
                )
                self.frontier.db.commit()
            else:
                self.assertEqual(status["status"], "failed")

    def test_expired_lease_recovery(self):
        self.frontier.add("https://example.com")
        self.frontier.claim()

        time.sleep(0.3)

        recovered = self.frontier.recover_expired_leases()

        self.assertEqual(recovered, 1)

        status = self.frontier.get_status(
            "https://example.com"
        )

        self.assertEqual(status["status"], "pending")
        self.assertIsNone(status["lease_expires_at"])

    def test_counts(self):
        self.frontier.add("https://example.com")
        self.frontier.add("https://example.org")

        self.frontier.claim()

        counts = self.frontier.counts()

        self.assertEqual(counts["processing"], 1)
        self.assertEqual(counts["pending"], 1)


if __name__ == "__main__":
    unittest.main()
