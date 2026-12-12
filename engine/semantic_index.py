
import sqlite3
import json
import logging

from fastembed import TextEmbedding


logger = logging.getLogger(__name__)


class SemanticIndex:

    MODEL_NAME = (
        "sentence-transformers/"
        "paraphrase-multilingual-MiniLM-L12-v2"
    )

    def __init__(self, db, model=None):

        self.db = db
        self.model = model or TextEmbedding(
            self.MODEL_NAME
        )

        self.db.execute("""
            CREATE TABLE IF NOT EXISTS semantic_vectors (
                doc_id INTEGER PRIMARY KEY,
                embedding TEXT NOT NULL,
                FOREIGN KEY(doc_id)
                    REFERENCES documents(id)
                    ON DELETE CASCADE
            )
        """)

        self.db.commit()

    @staticmethod
    def prepare_text(title, body, max_characters=6000):

        title = (title or "").strip()
        body = (body or "").strip()

        return (
            title + "\n" + body
        )[:max_characters].strip()

    def embed(self, text):

        if not text:
            return None

        vectors = self.model.embed([text])
        vector = next(vectors, None)

        if vector is None:
            return None

        return [float(value) for value in vector]

    def index_document(self, doc_id, title, body):

        text = self.prepare_text(title, body)

        if not text:
            self.db.execute(
                "DELETE FROM semantic_vectors WHERE doc_id = ?",
                (doc_id,)
            )
            self.db.commit()
            return

        vector = self.embed(text)

        if vector is None:
            return

        with self.db:
            self.db.execute(
                """
                INSERT INTO semantic_vectors(doc_id, embedding)
                VALUES (?, ?)
                ON CONFLICT(doc_id)
                DO UPDATE SET embedding = excluded.embedding
                """,
                (doc_id, json.dumps(vector))
            )

    def search(self, query, limit=50):

        if not query or limit <= 0:
            return []

        query_vector = self.embed(query)

        if query_vector is None:
            return []

        rows = self.db.execute(
            """
            SELECT doc_id, embedding
            FROM semantic_vectors
            """
        ).fetchall()

        matches = []

        for row in rows:

            try:
                vector = json.loads(row["embedding"])

                if len(vector) != len(query_vector):
                    continue

                similarity = sum(
                    a * b
                    for a, b in zip(query_vector, vector)
                )

                matches.append((
                    row["doc_id"],
                    similarity
                ))

            except (ValueError, TypeError, KeyError):
                logger.warning(
                    "Skipping invalid semantic vector for document %s",
                    row["doc_id"]
                )

        matches.sort(
            key=lambda item: item[1],
            reverse=True
        )

        return matches[:limit]
