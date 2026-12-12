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
            QueryProcessor.process("Mars मंगल"),
            "mars"
        )

    def test_mixed_letters_and_numbers(self):
        self.assertEqual(
            QueryProcessor.process("Apollo11 Mission2026"),
            "apollo11 mission2026"
        )


if __name__ == "__main__":
    unittest.main()
