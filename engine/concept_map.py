
import re


class ConceptMapper:

    MAX_EXPANSIONS = 10

    CONCEPTS = {
        "photosynthesis": {
            "phrases": [
                "photosynthesis",
                "how plants make food",
                "how do plants make food",
                "how does a plant make food",
                "process of making food in plants",
                "food making in plants",
                "plant food production",
            ],
            "expansions": [
                "photosynthesis",
                "plant food production",
                "light energy conversion",
            ],
        },

        "astronomy": {
            "phrases": [
                "astronomy",
                "study of stars and planets",
                "study of stars",
                "science of stars",
                "study of space",
                "celestial objects",
            ],
            "expansions": [
                "astronomy",
                "space science",
                "celestial objects",
            ],
        },

        "space science": {
            "phrases": [
                "space science",
                "science of space",
            ],
            "expansions": [
                "space science",
                "astronomy",
                "science of space",
            ],
        },

        "mars": {
            "phrases": [
                "mars",
                "red planet",
            ],
            "expansions": [
                "mars",
                "red planet",
            ],
        },

        "indian freedom movement": {
            "phrases": [
                "indian freedom movement",
                "indian independence",
                "independence movement in india",
                "indian independence struggle",
            ],
            "expansions": [
                "indian freedom movement",
                "independence of india",
                "indian independence struggle",
            ],
        },
    }

    @staticmethod
    def normalize(text):

        if not isinstance(text, str):
            return ""

        return " ".join(
            re.findall(r"[a-z0-9]+", text.lower())
        )

    @classmethod
    def recognize(cls, query):

        normalized = cls.normalize(query)

        if not normalized:
            return []

        recognized = []

        for concept, data in cls.CONCEPTS.items():

            for phrase in data["phrases"]:

                normalized_phrase = cls.normalize(phrase)

                if not normalized_phrase:
                    continue

                pattern = (
                    r"(?<![a-z0-9])"
                    + re.escape(normalized_phrase)
                    + r"(?![a-z0-9])"
                )

                if re.search(pattern, normalized):

                    recognized.append(concept)
                    break

        return recognized

    @classmethod
    def expand(cls, query):

        recognized = cls.recognize(query)

        expansions = []

        for concept in recognized:

            concept_data = cls.CONCEPTS[concept]

            for phrase in concept_data["expansions"]:

                normalized_phrase = cls.normalize(phrase)

                if (
                    normalized_phrase
                    and normalized_phrase not in expansions
                ):
                    expansions.append(normalized_phrase)

                if len(expansions) >= cls.MAX_EXPANSIONS:
                    return expansions

        return expansions
