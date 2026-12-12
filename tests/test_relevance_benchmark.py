
import os
import tempfile
import unittest

from engine.index import VindhyaIndex
from engine.semantic_index import SemanticIndex


class FakeEmbeddingModel:
    """Deterministic embeddings for ranking-pipeline tests."""

    def embed(self, texts):

        categories = {
            "space": [1.0, 0.0, 0.0, 0.0, 0.0],
            "plants": [0.0, 1.0, 0.0, 0.0, 0.0],
            "physics": [0.0, 0.0, 1.0, 0.0, 0.0],
            "chemistry": [0.0, 0.0, 0.0, 1.0, 0.0],
            "mathematics": [0.0, 0.0, 0.0, 0.0, 1.0],
        }

        keywords = {
            "space": (
                "space", "planet", "mars", "solar",
                "astronomy", "galaxies", "stars"
            ),
            "plants": (
                "plant", "biology", "photosynthesis",
                "organism", "ecology"
            ),
            "physics": (
                "gravity", "physics", "force",
                "matter", "energy", "motion"
            ),
            "chemistry": (
                "chemistry", "chemical", "reaction",
                "atom", "molecule", "substance"
            ),
            "mathematics": (
                "mathematics", "mathematical",
                "equation", "number", "pattern"
            ),
        }

        for text in texts:
            normalized = text.lower()

            vector = [0.0, 0.0, 0.0, 0.0, 0.0]

            for category, terms in keywords.items():
                if any(term in normalized for term in terms):
                    vector = categories[category]
                    break

            yield vector


class TestRelevanceBenchmark(unittest.TestCase):

    def setUp(self):

        self.temp_dir = tempfile.TemporaryDirectory()

        db_path = os.path.join(
            self.temp_dir.name,
            "relevance_benchmark.db"
        )

        self.index = VindhyaIndex(db_path)

        self.semantic = SemanticIndex(
            self.index.db,
            model=FakeEmbeddingModel()
        )

        self.index.semantic_index = self.semantic

        self.documents = [
            (
                "https://edu.local/mars",
                "Mars Planet",
                "Mars is a planet in our solar system. "
                "It is often called the red planet."
            ),
            (
                "https://edu.local/solar-system",
                "Solar System Guide",
                "The solar system contains the Sun, planets, "
                "moons, asteroids and comets."
            ),
            (
                "https://edu.local/biology",
                "Introduction to Biology",
                "Biology is the scientific study of living "
                "organisms, plants and animals."
            ),
            (
                "https://edu.local/photosynthesis",
                "Photosynthesis",
                "Plants use sunlight, water and carbon dioxide "
                "to produce food through photosynthesis."
            ),
            (
                "https://edu.local/physics",
                "Basic Physics",
                "Physics studies matter, energy, motion and forces."
            ),
            (
                "https://edu.local/gravity",
                "Gravity Explained",
                "Gravity is a force of attraction between objects "
                "with mass."
            ),
            (
                "https://edu.local/astronomy",
                "Astronomy",
                "Astronomy studies stars, galaxies, planets "
                "and objects beyond Earth."
            ),
            (
                "https://edu.local/ecology",
                "Ecology",
                "Ecology studies relationships between living "
                "organisms and their environment."
            ),
            (
                "https://edu.local/chemistry",
                "Introduction to Chemistry",
                "Chemistry studies substances, atoms, molecules "
                "and chemical reactions."
            ),
            (
                "https://edu.local/mathematics",
                "Mathematics",
                "Mathematics studies numbers, equations, "
                "patterns and structures."
            ),
        ]

        for url, title, body in self.documents:
            self.index.index_document(url, title, body)

        self.benchmarks = {
            "mars planet": {
                "https://edu.local/mars",
                "https://edu.local/solar-system",
                "https://edu.local/astronomy",
            },
            "plant biology": {
                "https://edu.local/biology",
                "https://edu.local/photosynthesis",
                "https://edu.local/ecology",
            },
            "gravity physics": {
                "https://edu.local/gravity",
                "https://edu.local/physics",
            },
            "chemical reactions": {
                "https://edu.local/chemistry",
            },
            "mathematics equations": {
                "https://edu.local/mathematics",
            },
        }

    def tearDown(self):
        self.index.close()
        self.temp_dir.cleanup()

    @staticmethod
    def precision_at_k(results, relevant, k):

        if k <= 0:
            return 0.0

        relevant_count = sum(
            1
            for item in results[:k]
            if item["url"] in relevant
        )

        # Fixed denominator: missing result slots count as non-relevant.
        return relevant_count / k

    @staticmethod
    def recall_at_k(results, relevant, k):

        if not relevant:
            return 0.0

        relevant_count = sum(
            1
            for item in results[:k]
            if item["url"] in relevant
        )

        return relevant_count / len(relevant)

    @staticmethod
    def reciprocal_rank_at_k(results, relevant, k=10):

        for rank, item in enumerate(results[:k], start=1):
            if item["url"] in relevant:
                return 1.0 / rank

        return 0.0

    def evaluate(self, search_method):

        totals = {
            "precision": 0.0,
            "recall": 0.0,
            "mrr": 0.0,
        }

        query_count = len(self.benchmarks)

        for query, relevant in self.benchmarks.items():

            results = search_method(
                query,
                limit=10
            )

            totals["precision"] += self.precision_at_k(
                results,
                relevant,
                5
            )

            totals["recall"] += self.recall_at_k(
                results,
                relevant,
                5
            )

            totals["mrr"] += self.reciprocal_rank_at_k(
                results,
                relevant,
                10
            )

        return {
            metric: value / query_count
            for metric, value in totals.items()
        }

    def test_bm25_and_hybrid_relevance_benchmark(self):

        # Evaluate BM25 without semantic ranking.
        self.index.semantic_index = None

        bm25 = self.evaluate(self.index.search)

        # Evaluate hybrid ranking using the same documents and queries.
        self.index.semantic_index = self.semantic

        hybrid = self.evaluate(self.index.search)

        print("\nRELEVANCE BENCHMARK")
        print("===================")
        print("Queries:", len(self.benchmarks))
        print("Documents:", len(self.documents))
        print("\nMetric        BM25       Hybrid")
        print("--------------------------------")

        for metric, label in (
            ("precision", "Precision@5"),
            ("recall", "Recall@5"),
            ("mrr", "MRR@10"),
        ):
            print(
                f"{label:<13} "
                f"{bm25[metric]:.4f}     "
                f"{hybrid[metric]:.4f}"
            )

        for results in (bm25, hybrid):
            for value in results.values():
                self.assertGreaterEqual(value, 0.0)
                self.assertLessEqual(value, 1.0)


if __name__ == "__main__":
    unittest.main()
