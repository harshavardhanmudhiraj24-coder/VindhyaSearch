
import unittest

from engine.concept_map import ConceptMapper
from engine.query_processor import QueryProcessor


class TestConceptMapper(unittest.TestCase):

    def test_recognizes_plant_food_question(self):
        concepts = ConceptMapper.recognize(
            "How do plants make food?"
        )

        self.assertIn("photosynthesis", concepts)

    def test_recognizes_star_and_planet_study(self):
        concepts = ConceptMapper.recognize(
            "Study of stars and planets"
        )

        self.assertIn("astronomy", concepts)

    def test_recognizes_red_planet(self):
        concepts = ConceptMapper.recognize(
            "red planet"
        )

        self.assertIn("mars", concepts)

    def test_recognizes_space_science(self):
        concepts = ConceptMapper.recognize(
            "science of space"
        )

        self.assertIn("space science", concepts)

    def test_unknown_query_has_no_concepts(self):
        self.assertEqual(
            ConceptMapper.recognize(
                "unknown subject"
            ),
            []
        )

    def test_empty_query(self):
        self.assertEqual(
            ConceptMapper.recognize(""),
            []
        )

    def test_non_string_query(self):
        self.assertEqual(
            ConceptMapper.recognize(None),
            []
        )

    def test_photosynthesis_expansion(self):
        expansions = ConceptMapper.expand(
            "how do plants make food"
        )

        self.assertIn("photosynthesis", expansions)

    def test_query_processor_recognizes_concepts(self):
        concepts = QueryProcessor.recognize_concepts(
            "How do plants make food?"
        )

        self.assertIn("photosynthesis", concepts)

    def test_query_processor_expands_question(self):
        expansions = QueryProcessor.expand(
            "How do plants make food?"
        )

        self.assertIn("photosynthesis", expansions)


if __name__ == "__main__":
    unittest.main()
