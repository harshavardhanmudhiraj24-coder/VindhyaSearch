
import unittest

from engine.query_processor import QueryProcessor


class TestQueryProcessor(unittest.TestCase):

    def test_lowercase_conversion(self):
        self.assertEqual(
            QueryProcessor.process("MARS EXPLORATION"),
            "mars exploration"
        )

    def test_extra_spaces(self):
        self.assertEqual(
            QueryProcessor.process("  mars   exploration  "),
            "mars exploration"
        )

    def test_punctuation_removal(self):
        self.assertEqual(
            QueryProcessor.process("Mars, exploration!"),
            "mars exploration"
        )

    def test_repeated_terms_preserved(self):
        self.assertEqual(
            QueryProcessor.process("mars mars exploration"),
            "mars mars exploration"
        )

    def test_empty_query(self):
        self.assertEqual(
            QueryProcessor.process("   "),
            ""
        )

    def test_non_string_query(self):
        self.assertEqual(
            QueryProcessor.process(None),
            ""
        )

    def test_maximum_twenty_terms(self):
        query = " ".join(["mars"] * 25)
        result = QueryProcessor.process(query)

        self.assertEqual(len(result.split()), 20)

    def test_maximum_query_length(self):
        query = "a" * 250
        result = QueryProcessor.process(query)

        self.assertLessEqual(len(result), 200)

    def test_symbols_only_query(self):
        self.assertEqual(
            QueryProcessor.process("!@#$%^&*()"),
            ""
        )

    def test_unicode_query(self):
        self.assertEqual(
            QueryProcessor.process("Mars αñ«αñéαñùαñ▓"),
            "mars"
        )

    def test_mixed_letters_and_numbers(self):
        self.assertEqual(
            QueryProcessor.process("Apollo11 Mission2026"),
            "apollo11 mission2026"
        )

    def test_space_science_expansion(self):
        expansions = QueryProcessor.expand("space science")

        self.assertIn("astronomy", expansions)
        self.assertIn("science of space", expansions)

    def test_science_of_space_expansion(self):
        expansions = QueryProcessor.expand("science of space")

        self.assertIn("space science", expansions)
        self.assertIn("astronomy", expansions)

    def test_astronomy_expansion(self):
        expansions = QueryProcessor.expand("astronomy")

        self.assertIn("space science", expansions)

    def test_unknown_phrase_has_no_expansion(self):
        self.assertEqual(
            QueryProcessor.expand("unknown subject phrase"),
            []
        )

    def test_expansion_limit(self):
        expansions = QueryProcessor.expand("space science")

        self.assertLessEqual(
            len(expansions),
            QueryProcessor.MAX_EXPANSIONS
        )

    def test_process_with_expansions(self):
        result = QueryProcessor.process_with_expansions(
            "Space Science"
        )

        self.assertEqual(
            result["original"],
            "space science"
        )

        self.assertIn(
            "astronomy",
            result["expansions"]
        )

    def test_empty_expansion_query(self):
        self.assertEqual(
            QueryProcessor.expand(""),
            []
        )


if __name__ == "__main__":
    unittest.main()
