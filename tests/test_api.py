
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import api.main as api_module
from engine.index import VindhyaIndex


class TestVindhyaAPI(unittest.TestCase):

    def setUp(self):

        self.temp_dir = tempfile.TemporaryDirectory()

        self.db_path = str(
            Path(self.temp_dir.name) / "api-test.db"
        )

        self.db_patcher = patch.object(
            api_module,
            "INDEX_DATABASE_PATH",
            self.db_path
        )

        self.db_patcher.start()

        self.client = TestClient(api_module.app)
        self.client.__enter__()

    def tearDown(self):

        self.client.__exit__(None, None, None)

        self.db_patcher.stop()

        self.temp_dir.cleanup()

    def add_test_document(self):

        test_index = VindhyaIndex(
            db_path=self.db_path
        )

        try:
            test_index.index_document(
                url="https://example.com/mars",
                title="Mars Exploration",
                body="Mars is a planet"
            )

        finally:
            test_index.close()

    def test_root_endpoint(self):

        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)

        data = response.json()

        self.assertEqual(
            data["name"],
            "Vindhya Search API"
        )

        self.assertEqual(
            data["status"],
            "running"
        )

        self.assertIn("/search", data["endpoints"])

    def test_health_endpoint(self):

        response = self.client.get("/health")

        self.assertEqual(response.status_code, 200)

        data = response.json()

        self.assertEqual(data["status"], "healthy")
        self.assertEqual(data["database"], "connected")

    def test_search_endpoint(self):

        self.add_test_document()

        response = self.client.get(
            "/search",
            params={"q": "Mars"}
        )

        self.assertEqual(response.status_code, 200)

        data = response.json()

        self.assertEqual(data["query"], "Mars")
        self.assertEqual(data["corrected_query"], "mars")
        self.assertEqual(data["recognized_concepts"], ["mars"])
        self.assertIsInstance(data["expansions"], list)
        self.assertEqual(data["count"], 1)

        self.assertEqual(
            data["results"][0]["title"],
            "Mars Exploration"
        )

        self.assertEqual(
            data["results"][0]["url"],
            "https://example.com/mars"
        )

    def test_search_returns_query_diagnostics(self):

        response = self.client.get(
            "/search",
            params={"q": "how do plants make food"}
        )

        self.assertEqual(response.status_code, 200)

        data = response.json()

        self.assertEqual(
            data["corrected_query"],
            "how do plants make food"
        )

        self.assertIn(
            "photosynthesis",
            data["recognized_concepts"]
        )

        self.assertIn(
            "photosynthesis",
            data["expansions"]
        )

    def test_search_returns_spelling_correction(self):

        response = self.client.get(
            "/search",
            params={"q": "scince"}
        )

        self.assertEqual(response.status_code, 200)

        data = response.json()

        self.assertEqual(data["query"], "scince")
        self.assertEqual(
            data["corrected_query"],
            "science"
        )

    def test_search_trims_query(self):

        self.add_test_document()

        response = self.client.get(
            "/search",
            params={"q": "  Mars  "}
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.json()["query"],
            "Mars"
        )

    def test_search_empty_query(self):

        response = self.client.get(
            "/search",
            params={"q": ""}
        )

        self.assertEqual(response.status_code, 422)

    def test_search_whitespace_query(self):

        response = self.client.get(
            "/search",
            params={"q": "   "}
        )

        self.assertEqual(response.status_code, 400)

    def test_search_query_too_long(self):

        response = self.client.get(
            "/search",
            params={"q": "a" * 201}
        )

        self.assertEqual(response.status_code, 422)

    def test_search_invalid_limit(self):

        response_zero = self.client.get(
            "/search",
            params={
                "q": "Mars",
                "limit": 0
            }
        )

        response_high = self.client.get(
            "/search",
            params={
                "q": "Mars",
                "limit": 51
            }
        )

        self.assertEqual(response_zero.status_code, 422)
        self.assertEqual(response_high.status_code, 422)

    def test_search_custom_limit(self):

        self.add_test_document()

        response = self.client.get(
            "/search",
            params={
                "q": "Mars",
                "limit": 5
            }
        )

        self.assertEqual(response.status_code, 200)

    def test_search_finds_chatgpt(self):

        response = self.client.get(
            "/search",
            params={"q": "ChatGPT"}
        )

        self.assertEqual(response.status_code, 200)

        data = response.json()

        self.assertGreaterEqual(data["count"], 1)

        result = data["results"][0]

        self.assertEqual(result["title"], "ChatGPT")
        self.assertEqual(
            result["url"],
            "https://chatgpt.com/"
        )
        self.assertEqual(result["type"], "ai_service")
        self.assertEqual(result["category"], "AI Assistant")

    def test_search_finds_ai_service_alias(self):

        response = self.client.get(
            "/search",
            params={"q": "gpt"}
        )

        self.assertEqual(response.status_code, 200)

        results = response.json()["results"]

        self.assertGreaterEqual(len(results), 1)

        self.assertEqual(
            results[0]["title"],
            "ChatGPT"
        )

    def test_search_finds_gemini(self):

        response = self.client.get(
            "/search",
            params={"q": "Gemini"}
        )

        self.assertEqual(response.status_code, 200)

        results = response.json()["results"]

        self.assertGreaterEqual(len(results), 1)

        self.assertEqual(
            results[0]["url"],
            "https://gemini.google.com/"
        )

    def test_search_finds_claude(self):

        response = self.client.get(
            "/search",
            params={"q": "Claude"}
        )

        self.assertEqual(response.status_code, 200)

        results = response.json()["results"]

        self.assertGreaterEqual(len(results), 1)

        self.assertEqual(
            results[0]["url"],
            "https://claude.ai/"
        )

    def test_ai_tools_search_returns_catalog(self):

        response = self.client.get(
            "/search",
            params={
                "q": "AI tools",
                "limit": 50
            }
        )

        self.assertEqual(response.status_code, 200)

        data = response.json()

        self.assertEqual(data["count"], 12)

        titles = [
            result["title"]
            for result in data["results"]
        ]

        self.assertIn("ChatGPT", titles)
        self.assertIn("Google Gemini", titles)
        self.assertIn("Claude", titles)
        self.assertIn("Microsoft Copilot", titles)
        self.assertIn("Perplexity", titles)

        for result in data["results"]:
            self.assertEqual(
                result["type"],
                "ai_service"
            )
            self.assertTrue(
                result["url"].startswith("https://")
            )

    def test_ai_service_results_respect_limit(self):

        response = self.client.get(
            "/search",
            params={
                "q": "AI tools",
                "limit": 5
            }
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 5)

    def test_normal_search_still_works_with_ai_directory(self):

        self.add_test_document()

        response = self.client.get(
            "/search",
            params={"q": "Mars"}
        )

        self.assertEqual(response.status_code, 200)

        results = response.json()["results"]

        self.assertEqual(
            results[0]["title"],
            "Mars Exploration"
        )

        self.assertNotIn(
            "type",
            results[0]
        )

    def test_stats_endpoint(self):

        self.add_test_document()

        response = self.client.get("/stats")

        self.assertEqual(response.status_code, 200)

        data = response.json()

        self.assertEqual(
            data["statistics"]["documents"],
            1
        )

        self.assertEqual(
            data["statistics"]["terms"],
            5
        )

        self.assertEqual(
            data["statistics"]["postings"],
            5
        )

    def test_empty_database_stats(self):

        response = self.client.get("/stats")

        self.assertEqual(response.status_code, 200)

        statistics = response.json()["statistics"]

        self.assertEqual(statistics["documents"], 0)
        self.assertEqual(statistics["terms"], 0)
        self.assertEqual(statistics["postings"], 0)


if __name__ == "__main__":
    unittest.main()
