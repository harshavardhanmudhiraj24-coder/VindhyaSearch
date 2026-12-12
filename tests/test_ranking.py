
import os
import tempfile
import unittest

from engine.index import VindhyaIndex
from engine.query_processor import QueryProcessor


class TestRanking(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()

        db_path = os.path.join(
            self.temp_dir.name,
            "ranking_test.db"
        )

        self.index = VindhyaIndex(db_path)

    def tearDown(self):
        self.index.close()
        self.temp_dir.cleanup()

    def test_title_match_ranks_above_body_match(self):
        self.index.index_document(
            "https://test.local/title",
            "Mars Research",
            "A guide to planets and astronomy."
        )

        self.index.index_document(
            "https://test.local/body",
            "Astronomy Guide",
            "Mars is a planet."
        )

        results = self.index.search("mars")

        self.assertEqual(len(results), 2)
        self.assertEqual(
            results[0]["title"],
            "Mars Research"
        )

    def test_short_document_ranks_above_long_document(self):
        self.index.index_document(
            "https://test.local/short",
            "Short Article",
            "Mars is a planet."
        )

        self.index.index_document(
            "https://test.local/long",
            "Long Article",
            "Mars " + (
                "astronomy research planetary science " * 300
            )
        )

        results = self.index.search("mars")

        self.assertEqual(len(results), 2)
        self.assertEqual(
            results[0]["title"],
            "Short Article"
        )

    def test_document_matching_more_query_terms_ranks_higher(self):
        self.index.index_document(
            "https://test.local/both",
            "Alpha Guide",
            "Mars and exploration are topics in astronomy."
        )

        self.index.index_document(
            "https://test.local/one",
            "Beta Guide",
            "Mars is a planet."
        )

        results = self.index.search("mars exploration")

        self.assertEqual(len(results), 2)
        self.assertEqual(
            results[0]["title"],
            "Alpha Guide"
        )

    def test_exact_title_phrase_receives_boost(self):
        self.index.index_document(
            "https://test.local/exact",
            "Mars Exploration",
            "Astronomy science and planetary facts."
        )

        self.index.index_document(
            "https://test.local/reversed",
            "Exploration Mars",
            "Astronomy science and planetary facts."
        )

        results = self.index.search("mars exploration")

        self.assertEqual(len(results), 2)
        self.assertEqual(
            results[0]["title"],
            "Mars Exploration"
        )

    def test_expansion_retrieves_related_document(self):

        self.index.index_document(
            "https://test.local/astronomy",
            "Astronomy Guide",
            "Astronomy studies stars, planets and galaxies."
        )

        expansions = QueryProcessor.expand(
            "space science"
        )

        results = self.index.search(
            "space science",
            query_expansions=expansions
        )

        self.assertTrue(
            any(
                result["title"] == "Astronomy Guide"
                for result in results
            )
        )

    def test_original_match_ranks_above_expansion_only_match(self):

        self.index.index_document(
            "https://test.local/original",
            "Space Science",
            "Space science explores the universe."
        )

        self.index.index_document(
            "https://test.local/expanded",
            "Astronomy Guide",
            "Astronomy studies stars and planets."
        )

        expansions = QueryProcessor.expand(
            "space science"
        )

        results = self.index.search(
            "space science",
            query_expansions=expansions
        )

        self.assertEqual(len(results), 2)

        self.assertEqual(
            results[0]["title"],
            "Space Science"
        )

    def test_search_without_expansion_keeps_exact_behavior(self):

        self.index.index_document(
            "https://test.local/astronomy",
            "Astronomy Guide",
            "Astronomy studies stars and galaxies."
        )

        results = self.index.search("space science")

        self.assertEqual(results, [])


if __name__ == "__main__":
    unittest.main()
