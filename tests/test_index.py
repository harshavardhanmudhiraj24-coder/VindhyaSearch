
import os
import tempfile
import unittest

from engine.index import VindhyaIndex


class FailingSemanticIndex:

    def index_document(self, doc_id, title, body):
        raise RuntimeError("Simulated semantic indexing failure")

    def search(self, query, limit=50):
        raise RuntimeError("Simulated semantic search failure")


class FakeSemanticIndex:

    def __init__(self, doc_ids):
        self.doc_ids = doc_ids

    def index_document(self, doc_id, title, body):
        pass

    def search(self, query, limit=50):
        return [
            (doc_id, 0.9)
            for doc_id in self.doc_ids[:limit]
        ]


class WeakSemanticIndex:

    def __init__(self, doc_id, similarity):
        self.doc_id = doc_id
        self.similarity = similarity

    def index_document(self, doc_id, title, body):
        pass

    def search(self, query, limit=50):
        return [(self.doc_id, self.similarity)][:limit]


class TestTokenize(unittest.TestCase):

    def test_lowercase_conversion(self):
        self.assertEqual(
            VindhyaIndex.tokenize("HELLO World"),
            ["hello", "world"]
        )

    def test_removes_punctuation(self):
        self.assertEqual(
            VindhyaIndex.tokenize("space-science, is amazing!"),
            ["space", "science", "is", "amazing"]
        )

    def test_empty_input(self):
        self.assertEqual(VindhyaIndex.tokenize(""), [])

    def test_none_input(self):
        self.assertEqual(VindhyaIndex.tokenize(None), [])

    def test_numbers(self):
        self.assertEqual(
            VindhyaIndex.tokenize("Apollo 11 launched in 1969"),
            ["apollo", "11", "launched", "in", "1969"]
        )


class TestMakeSnippet(unittest.TestCase):

    def test_empty_body(self):
        self.assertEqual(
            VindhyaIndex.make_snippet("", ["mars"]),
            ""
        )

    def test_matching_word(self):
        snippet = VindhyaIndex.make_snippet(
            "Mars is a planet in our solar system.",
            ["mars"]
        )
        self.assertIn("Mars", snippet)

    def test_no_matching_word(self):
        body = "The Earth revolves around the Sun."
        self.assertEqual(
            VindhyaIndex.make_snippet(body, ["mars"]),
            body
        )

    def test_maximum_length_without_match(self):
        body = "A" * 500
        snippet = VindhyaIndex.make_snippet(
            body, ["mars"], max_length=100
        )
        self.assertEqual(len(snippet), 100)

    def test_long_body_adds_ellipsis(self):
        body = "A" * 150 + "Mars" + "B" * 150
        snippet = VindhyaIndex.make_snippet(
            body, ["mars"], max_length=100
        )
        self.assertIn("Mars", snippet)
        self.assertTrue(snippet.startswith("..."))
        self.assertTrue(snippet.endswith("..."))
        self.assertLessEqual(len(snippet), 106)


class TestVindhyaIndex(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(
            self.temp_dir.name,
            "test_index.db"
        )
        self.index = VindhyaIndex(self.db_path)

    def tearDown(self):
        self.index.close()
        self.temp_dir.cleanup()

    def test_database_tables_created(self):
        rows = self.index.db.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
            """
        ).fetchall()

        tables = {row["name"] for row in rows}
        self.assertTrue(
            {"documents", "terms", "postings"}.issubset(tables)
        )

    def test_index_document(self):
        doc_id = self.index.index_document(
            "https://example.com/mars",
            "Mars Exploration",
            "Mars is a planet."
        )
        self.assertGreater(doc_id, 0)

    def test_search_finds_document(self):
        self.index.index_document(
            "https://example.com/mars",
            "Mars Exploration",
            "Mars is a planet."
        )
        results = self.index.search("mars")
        self.assertEqual(len(results), 1)
        self.assertEqual(
            results[0]["url"],
            "https://example.com/mars"
        )

    def test_search_result_structure(self):
        self.index.index_document(
            "https://example.com/space",
            "Space Science",
            "Study planets and stars."
        )
        result = self.index.search("space")[0]
        self.assertEqual(
            set(result.keys()),
            {"title", "url", "snippet", "score"}
        )
        self.assertIsInstance(result["score"], float)

    def test_search_unknown_word(self):
        self.index.index_document(
            "https://example.com",
            "Space Science",
            "Study planets and stars."
        )
        self.assertEqual(self.index.search("dinosaurs"), [])

    def test_empty_query(self):
        self.index.index_document(
            "https://example.com",
            "Space Science",
            "Study planets and stars."
        )
        self.assertEqual(self.index.search(""), [])
        self.assertEqual(self.index.search("!!!"), [])

    def test_non_positive_limit(self):
        self.index.index_document(
            "https://example.com",
            "Space Science",
            "Study planets and stars."
        )
        self.assertEqual(self.index.search("space", limit=0), [])
        self.assertEqual(self.index.search("space", limit=-1), [])

    def test_search_limit(self):
        for number in range(5):
            self.index.index_document(
                "https://example.com/page" + str(number),
                "Space Science",
                "Space and planets."
            )
        results = self.index.search("space", limit=2)
        self.assertEqual(len(results), 2)

    def test_duplicate_url_updates_document(self):
        first_id = self.index.index_document(
            "https://example.com/page",
            "Old Title",
            "Old information about Jupiter."
        )
        second_id = self.index.index_document(
            "https://example.com/page",
            "New Title",
            "New information about Saturn."
        )

        self.assertEqual(first_id, second_id)

        count = self.index.db.execute(
            "SELECT COUNT(*) FROM documents"
        ).fetchone()[0]
        self.assertEqual(count, 1)

        self.assertEqual(self.index.search("jupiter"), [])

        results = self.index.search("saturn")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["title"], "New Title")

    def test_old_unused_terms_are_removed_after_update(self):
        self.index.index_document(
            "https://example.com/page",
            "Old Jupiter",
            "Jupiter information."
        )
        self.index.index_document(
            "https://example.com/page",
            "New Saturn",
            "Saturn information."
        )

        terms = {
            row["term"]
            for row in self.index.db.execute(
                "SELECT term FROM terms"
            ).fetchall()
        }

        self.assertNotIn("jupiter", terms)
        self.assertNotIn("old", terms)
        self.assertIn("saturn", terms)
        self.assertIn("new", terms)

    def test_document_frequency(self):
        self.index.index_document(
            "https://example.com/one",
            "Mars",
            "Mars is red."
        )
        self.index.index_document(
            "https://example.com/two",
            "Mars",
            "Mars is a planet."
        )

        row = self.index.db.execute(
            "SELECT df FROM terms WHERE term = ?",
            ("mars",)
        ).fetchone()
        self.assertEqual(row["df"], 2)

    def test_title_match_ranks_higher(self):
        self.index.index_document(
            "https://example.com/title",
            "Mars",
            "Common words"
        )
        self.index.index_document(
            "https://example.com/body",
            "Other Topic",
            "Mars common words"
        )

        results = self.index.search("mars")
        self.assertEqual(len(results), 2)
        self.assertEqual(
            results[0]["url"],
            "https://example.com/title"
        )

    def test_repeated_query_word_does_not_change_ranking(self):
        self.index.index_document(
            "https://example.com/mars",
            "Mars Exploration",
            "Mars is a planet."
        )
        self.index.index_document(
            "https://example.com/space",
            "Space Exploration",
            "Mars and space science."
        )

        normal_results = self.index.search("mars space")
        repeated_results = self.index.search("mars mars space")

        self.assertEqual(
            [item["url"] for item in normal_results],
            [item["url"] for item in repeated_results]
        )

        for normal, repeated in zip(
            normal_results,
            repeated_results
        ):
            self.assertAlmostEqual(
                normal["score"],
                repeated["score"],
                places=4
            )

    def test_equal_scores_have_deterministic_order(self):
        self.index.index_document(
            "https://example.com/b",
            "Mars",
            "Mars planet."
        )
        self.index.index_document(
            "https://example.com/a",
            "Mars",
            "Mars planet."
        )

        first = self.index.search("mars")
        second = self.index.search("mars")

        self.assertEqual(
            [item["url"] for item in first],
            [item["url"] for item in second]
        )

    def test_weighted_rrf_constants(self):
        self.assertEqual(VindhyaIndex.RRF_K, 60)
        self.assertEqual(VindhyaIndex.BM25_WEIGHT, 0.65)
        self.assertEqual(VindhyaIndex.SEMANTIC_WEIGHT, 0.35)
        self.assertEqual(
            VindhyaIndex.SEMANTIC_ONLY_MIN_SIMILARITY,
            0.65
        )

    def test_weighted_rrf_combines_bm25_and_semantic_scores(self):
        first_id = self.index.index_document(
            "https://example.com/first",
            "Mars",
            "Mars planet."
        )
        second_id = self.index.index_document(
            "https://example.com/second",
            "Mars",
            "Mars planet."
        )

        self.index.semantic_index = FakeSemanticIndex(
            [second_id, first_id]
        )

        results = self.index.search("mars", limit=2)

        self.assertEqual(len(results), 2)

        # Both documents occur in both rankings.
        # BM25 ranks first_id first; semantic ranks second_id first.
        # Semantic contributions are multiplied by similarity (0.9).
        expected_first = (
            0.65 / 61 +
            (0.35 * 0.9) / 62
        )

        expected_second = (
            0.65 / 62 +
            (0.35 * 0.9) / 61
        )

        result_scores = {
            item["url"]: item["score"]
            for item in results
        }

        self.assertAlmostEqual(
            result_scores["https://example.com/first"],
            round(expected_first, 6),
            places=6
        )

        self.assertAlmostEqual(
            result_scores["https://example.com/second"],
            round(expected_second, 6),
            places=6
        )

    def test_weighted_rrf_supports_semantic_only_documents(self):
        self.index.index_document(
            "https://example.com/lexical",
            "Mars",
            "Mars exploration."
        )

        semantic_id = self.index.index_document(
            "https://example.com/semantic",
            "Planet discovery",
            "Scientific exploration of distant worlds."
        )

        self.index.semantic_index = FakeSemanticIndex(
            [semantic_id]
        )

        results = self.index.search("mars", limit=5)

        urls = [item["url"] for item in results]

        self.assertIn(
            "https://example.com/lexical",
            urls
        )
        self.assertIn(
            "https://example.com/semantic",
            urls
        )

        semantic_result = next(
            item for item in results
            if item["url"] == "https://example.com/semantic"
        )

        self.assertEqual(
            semantic_result["score"],
            round((0.35 * 0.9) / 61, 6)
        )

    def test_semantic_only_document_below_threshold_is_excluded(self):
        self.index.index_document(
            "https://example.com/lexical",
            "Mars",
            "Mars exploration."
        )

        semantic_id = self.index.index_document(
            "https://example.com/semantic",
            "Planet discovery",
            "Scientific exploration of distant worlds."
        )

        self.index.semantic_index = WeakSemanticIndex(
            semantic_id,
            0.50
        )

        results = self.index.search("mars", limit=5)
        urls = [item["url"] for item in results]

        self.assertIn(
            "https://example.com/lexical",
            urls
        )
        self.assertNotIn(
            "https://example.com/semantic",
            urls
        )

    def test_get_document_urls(self):
        self.index.index_document(
            "https://example.com/one",
            "First",
            "First document."
        )
        self.index.index_document(
            "https://example.com/two",
            "Second",
            "Second document."
        )

        urls = self.index.get_document_urls()
        self.assertEqual(len(urls), 2)
        self.assertIn("https://example.com/one", urls)
        self.assertIn("https://example.com/two", urls)

    def test_empty_document_does_not_break_search(self):
        self.index.index_document(
            "https://example.com/empty",
            "",
            ""
        )
        self.index.index_document(
            "https://example.com/mars",
            "Mars",
            "Mars is a planet."
        )

        results = self.index.search("mars")
        self.assertEqual(len(results), 1)
        self.assertEqual(
            results[0]["url"],
            "https://example.com/mars"
        )

    def test_semantic_indexing_failure_keeps_bm25_working(self):
        self.index.semantic_index = FailingSemanticIndex()

        doc_id = self.index.index_document(
            "https://example.com/mars",
            "Mars Exploration",
            "Mars is a planet."
        )

        self.assertGreater(doc_id, 0)
        self.assertIsNone(self.index.semantic_index)

        results = self.index.search("mars")
        self.assertEqual(len(results), 1)
        self.assertEqual(
            results[0]["url"],
            "https://example.com/mars"
        )

    def test_semantic_search_failure_falls_back_to_bm25(self):
        self.index.index_document(
            "https://example.com/mars",
            "Mars Exploration",
            "Mars is a planet."
        )

        self.index.semantic_index = FailingSemanticIndex()

        results = self.index.search("mars")

        self.assertIsNone(self.index.semantic_index)
        self.assertEqual(len(results), 1)
        self.assertEqual(
            results[0]["url"],
            "https://example.com/mars"
        )


if __name__ == "__main__":
    unittest.main()
