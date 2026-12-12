
import sqlite3
import json
import logging
import math

from fastembed import TextEmbedding


logger = logging.getLogger(__name__)


class SemanticIndex:

    MODEL_NAME = (
        "sentence-transformers/"
        "paraphrase-multilingual-MiniLM-L12-v2"
    )

    # Conservative starting threshold; tune with relevance tests.
    DEFAULT_MIN_SIMILARITY = 0.35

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

    @staticmethod
    def cosine_similarity(vector_a, vector_b):

        if not vector_a or not vector_b:
            return 0.0

        if len(vector_a) != len(vector_b):
            return 0.0

        if not all(
            math.isfinite(value)
            for value in vector_a + vector_b
        ):
            return 0.0

        dot_product = sum(
            a * b
            for a, b in zip(vector_a, vector_b)
        )

        norm_a = math.sqrt(
            sum(value * value for value in vector_a)
        )

        norm_b = math.sqrt(
            sum(value * value for value in vector_b)
        )

        if norm_a == 0.0 or norm_b == 0.0:
            return 0.0

        similarity = dot_product / (norm_a * norm_b)

        if not math.isfinite(similarity):
            return 0.0

        return max(-1.0, min(1.0, similarity))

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

    def search(
        self,
        query,
        limit=50,
        min_similarity=DEFAULT_MIN_SIMILARITY
    ):

        try:
            min_similarity = float(min_similarity)
        except (TypeError, ValueError, OverflowError):
            raise ValueError(
                "min_similarity must be a finite number "
                "between -1.0 and 1.0"
            )

        if (
            not math.isfinite(min_similarity)
            or not -1.0 <= min_similarity <= 1.0
        ):
            raise ValueError(
                "min_similarity must be a finite number "
                "between -1.0 and 1.0"
            )

        if not query or limit <= 0:
            return []

        query_vector = self.embed(query)

        if query_vector is None:
            return []

        if not all(
            math.isfinite(value)
            for value in query_vector
        ):
            logger.warning("Ignoring invalid semantic query vector")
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

                if not isinstance(vector, list):
                    continue

                if len(vector) != len(query_vector):
                    continue

                vector = [
                    float(value)
                    for value in vector
                ]

                if not all(
                    math.isfinite(value)
                    for value in vector
                ):
                    continue

                similarity = self.cosine_similarity(
                    query_vector,
                    vector
                )

                if similarity < min_similarity:
                    continue

                matches.append((
                    row["doc_id"],
                    similarity
                ))

            except (
                ValueError,
                TypeError,
                KeyError,
                OverflowError
            ):
                logger.warning(
                    "Skipping invalid semantic vector for document %s",
                    row["doc_id"]
                )

        matches.sort(
            key=lambda item: (
                -item[1],
                item[0]
            )
        )

        return matches[:limit]
