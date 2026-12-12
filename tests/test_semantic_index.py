
import json
import sqlite3
import unittest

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


if __name__ == "__main__":
    unittest.main()
