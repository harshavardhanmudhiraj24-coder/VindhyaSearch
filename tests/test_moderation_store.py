
import json
import tempfile
import unittest

from pathlib import Path

from content_filter.moderation_store import ModerationStore


class TestModerationStore(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()

        self.db_path = (
            Path(self.temp_dir.name) / "moderation.db"
        )

        self.store = ModerationStore(
            str(self.db_path)
        )

    def tearDown(self):
        self.store.close()
        self.temp_dir.cleanup()

    def test_record_is_saved(self):
        self.store.record(
            url="https://example.com/science",
            title="Science",
            decision="REVIEW",
            reason="Educational relevance is uncertain.",
            matched_terms=["science"]
        )

        record = self.store.get_record(
            "https://example.com/science"
        )

        self.assertIsNotNone(record)
        self.assertEqual(record["decision"], "REVIEW")
        self.assertEqual(record["title"], "Science")

    def test_matched_terms_are_stored_as_list(self):
        terms = ["science", "education"]

        self.store.record(
            url="https://example.com/",
            title="Science Education",
            decision="ACCEPT",
            reason="Educational content detected.",
            matched_terms=terms
        )

        record = self.store.get_record(
            "https://example.com/"
        )

        self.assertEqual(
            record["matched_terms"],
            terms
        )

    def test_missing_record_returns_none(self):
        self.assertIsNone(
            self.store.get_record(
                "https://example.com/missing"
            )
        )

    def test_duplicate_url_updates_existing_record(self):
        url = "https://example.com/"

        self.store.record(
            url=url,
            title="Old title",
            decision="REVIEW",
            reason="Needs review"
        )

        self.store.record(
            url=url,
            title="New title",
            decision="REJECT",
            reason="Unsuitable purpose"
        )

        counts = self.store.get_counts()

        self.assertEqual(counts, {"REJECT": 1})

        record = self.store.get_record(url)

        self.assertEqual(record["title"], "New title")
        self.assertEqual(record["decision"], "REJECT")

    def test_counts_group_decisions(self):
        self.store.record(
            "https://example.com/1",
            "Science",
            "ACCEPT",
            "Educational"
        )

        self.store.record(
            "https://example.com/2",
            "Updates",
            "REVIEW",
            "Uncertain"
        )

        self.store.record(
            "https://example.com/3",
            "Casino",
            "REJECT",
            "Unsuitable"
        )

        self.assertEqual(
            self.store.get_counts(),
            {
                "ACCEPT": 1,
                "REVIEW": 1,
                "REJECT": 1
            }
        )


if __name__ == "__main__":
    unittest.main()
