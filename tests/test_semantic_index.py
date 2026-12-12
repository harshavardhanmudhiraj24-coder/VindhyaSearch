
import json
import sqlite3
import unittest
import math

from engine.semantic_index import SemanticIndex


class FakeEmbeddingModel:

    def embed(self, texts):

        for text in texts:

            text = text.lower()

            if "space" in text or "planet" in text:
                yield [1.0, 0.0, 0.0]

            elif "plant" in text or "biology" in text:
                yield [0.0, 1.0, 0.0]

            else:
                yield [0.0, 0.0, 1.0]


class TestSemanticIndex(unittest.TestCase):

    def setUp(self):

        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row

        self.db.execute("""
            CREATE TABLE documents (
                id INTEGER PRIMARY KEY,
                url TEXT UNIQUE NOT NULL,
                title TEXT,
                body TEXT
            )
        """)

        self.db.execute(
            """
            INSERT INTO documents(id, url, title, body)
            VALUES (1, 'https://example.com/space', 'Space', 'Planets')
            """
        )

        self.db.execute(
            """
            INSERT INTO documents(id, url, title, body)
            VALUES (2, 'https://example.com/plants', 'Plants', 'Biology')
            """
        )

        self.db.commit()

        self.model = FakeEmbeddingModel()

        self.semantic = SemanticIndex(
            self.db,
            model=self.model
        )

    def tearDown(self):
        self.db.close()

    def test_embedding_returns_vector(self):

        vector = self.semantic.embed("space")

        self.assertEqual(
            vector,
            [1.0, 0.0, 0.0]
        )

    def test_empty_text_returns_none(self):

        self.assertIsNone(
            self.semantic.embed("")
        )

    def test_index_document_saves_vector(self):

        self.semantic.index_document(
            1,
            "Space",
            "Planets"
        )

        row = self.db.execute(
            """
            SELECT embedding
            FROM semantic_vectors
            WHERE doc_id = 1
            """
        ).fetchone()

        self.assertIsNotNone(row)

        self.assertEqual(
            json.loads(row["embedding"]),
            [1.0, 0.0, 0.0]
        )

    def test_updated_document_replaces_vector(self):

        self.semantic.index_document(
            1,
            "Space",
            "Planets"
        )

        self.semantic.index_document(
            1,
            "Plants",
            "Biology"
        )

        row = self.db.execute(
            """
            SELECT embedding
            FROM semantic_vectors
            WHERE doc_id = 1
            """
        ).fetchone()

        self.assertEqual(
            json.loads(row["embedding"]),
            [0.0, 1.0, 0.0]
        )

    def test_empty_document_removes_old_vector(self):

        self.semantic.index_document(
            1,
            "Space",
            "Planets"
        )

        self.semantic.index_document(
            1,
            "",
            ""
        )

        row = self.db.execute(
            """
            SELECT doc_id
            FROM semantic_vectors
            WHERE doc_id = 1
            """
        ).fetchone()

        self.assertIsNone(row)

    def test_search_returns_relevant_document(self):

        self.semantic.index_document(
            1,
            "Space",
            "Planets"
        )

        self.semantic.index_document(
            2,
            "Plants",
            "Biology"
        )

        results = self.semantic.search(
            "space",
            limit=2
        )

        self.assertEqual(
            results[0][0],
            1
        )

    def test_search_respects_limit(self):

        self.semantic.index_document(
            1,
            "Space",
            "Planets"
        )

        self.semantic.index_document(
            2,
            "Plants",
            "Biology"
        )

        results = self.semantic.search(
            "space",
            limit=1
        )

        self.assertEqual(len(results), 1)

    def test_empty_query_returns_no_results(self):

        self.assertEqual(
            self.semantic.search(""),
            []
        )

    def test_non_positive_limit_returns_no_results(self):

        self.assertEqual(
            self.semantic.search("space", limit=0),
            []
        )

    def test_cosine_similarity_handles_non_normalized_vectors(self):

        similarity = self.semantic.cosine_similarity(
            [3.0, 0.0],
            [5.0, 0.0]
        )

        self.assertAlmostEqual(similarity, 1.0)

    def test_cosine_similarity_handles_orthogonal_vectors(self):

        similarity = self.semantic.cosine_similarity(
            [1.0, 0.0],
            [0.0, 1.0]
        )

        self.assertAlmostEqual(similarity, 0.0)

    def test_cosine_similarity_handles_zero_vector(self):

        similarity = self.semantic.cosine_similarity(
            [0.0, 0.0],
            [1.0, 0.0]
        )

        self.assertEqual(similarity, 0.0)

    def test_cosine_similarity_handles_different_dimensions(self):

        similarity = self.semantic.cosine_similarity(
            [1.0, 0.0],
            [1.0]
        )

        self.assertEqual(similarity, 0.0)

    def test_search_filters_below_similarity_threshold(self):

        self.semantic.index_document(1, "Space", "Planets")
        self.semantic.index_document(2, "Plants", "Biology")

        results = self.semantic.search(
            "space",
            limit=10,
            min_similarity=0.5
        )

        result_ids = [item[0] for item in results]

        self.assertEqual(result_ids, [1])

    def test_search_allows_lower_threshold_when_requested(self):

        self.semantic.index_document(1, "Space", "Planets")
        self.semantic.index_document(2, "Plants", "Biology")

        results = self.semantic.search(
            "space",
            limit=10,
            min_similarity=-0.1
        )

        self.assertEqual(len(results), 2)

    def test_search_rejects_nan_threshold(self):

        with self.assertRaises(ValueError):
            self.semantic.search(
                "space",
                min_similarity=math.nan
            )

    def test_search_rejects_infinite_threshold(self):

        for threshold in (math.inf, -math.inf):
            with self.subTest(threshold=threshold):
                with self.assertRaises(ValueError):
                    self.semantic.search(
                        "space",
                        min_similarity=threshold
                    )

    def test_search_rejects_threshold_outside_range(self):

        for threshold in (1.1, -1.1):
            with self.subTest(threshold=threshold):
                with self.assertRaises(ValueError):
                    self.semantic.search(
                        "space",
                        min_similarity=threshold
                    )

    def test_search_rejects_non_numeric_threshold(self):

        with self.assertRaises(ValueError):
            self.semantic.search(
                "space",
                min_similarity="invalid"
            )


if __name__ == "__main__":
    unittest.main()
