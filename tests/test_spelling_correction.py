
import unittest

from engine.query_processor import QueryProcessor


class TestSpellingCorrection(unittest.TestCase):

    def test_scince_corrected_to_science(self):
        self.assertEqual(
            QueryProcessor.correct_spelling("scince"),
            "science"
        )

    def test_astronmy_corrected_to_astronomy(self):
        self.assertEqual(
            QueryProcessor.correct_spelling("astronmy"),
            "astronomy"
        )

    def test_correct_words_preserved(self):
        self.assertEqual(
            QueryProcessor.correct_spelling("space science"),
            "space science"
        )

    def test_known_technical_terms_preserved(self):
        self.assertEqual(
            QueryProcessor.correct_spelling("mars apollo nirvos"),
            "mars apollo nirvos"
        )

    def test_numbers_preserved(self):
        self.assertEqual(
            QueryProcessor.correct_spelling("apollo11 mission2026"),
            "apollo11 mission2026"
        )

    def test_empty_query(self):
        self.assertEqual(
            QueryProcessor.correct_spelling(""),
            ""
        )

    def test_non_string_query(self):
        self.assertEqual(
            QueryProcessor.correct_spelling(None),
            ""
        )

    def test_process_with_expansions_corrects_spelling(self):

        result = QueryProcessor.process_with_expansions("scince")

        self.assertEqual(result["raw"], "scince")
        self.assertEqual(result["original"], "science")
        self.assertEqual(result["corrected"], "science")

    def test_corrected_query_expansion(self):

        result = QueryProcessor.process_with_expansions(
            "astronmy"
        )

        self.assertEqual(
            result["original"],
            "astronomy"
        )

        self.assertIn(
            "space science",
            result["expansions"]
        )


if __name__ == "__main__":
    unittest.main()
