
import re


class QueryProcessor:

    MAX_QUERY_LENGTH = 200
    MAX_QUERY_TERMS = 20
    MAX_EXPANSIONS = 10

    # Carefully selected educational subject phrases.
    # Related concepts are not necessarily exact synonyms.
    SUBJECT_CONCEPTS = {
        "space science": [
            "astronomy",
            "space studies",
            "science of space",
        ],
        "science of space": [
            "space science",
            "astronomy",
        ],
        "astronomy": [
            "space science",
            "celestial objects",
        ],
        "photosynthesis": [
            "plant food production",
            "light energy conversion",
        ],
        "indian freedom movement": [
            "independence movement in india",
            "indian independence struggle",
        ],
        "indian independence": [
            "indian freedom movement",
            "independence of india",
        ],
    }

    @staticmethod
    def tokenize(query):

        if not isinstance(query, str):
            return []

        return re.findall(
            r"[a-z0-9]+",
            query.lower()
        )

    @classmethod
    def process(cls, query):

        if not isinstance(query, str):
            return ""

        query = query[:cls.MAX_QUERY_LENGTH]

        tokens = cls.tokenize(query)

        tokens = tokens[:cls.MAX_QUERY_TERMS]

        return " ".join(tokens)

    @classmethod
    def expand(cls, query):

        processed = cls.process(query)

        if not processed:
            return []

        expansions = []

        # Match complete known phrases first.
        for phrase, related_phrases in cls.SUBJECT_CONCEPTS.items():

            normalized_phrase = cls.process(phrase)

            if normalized_phrase not in processed:
                continue

            for related in related_phrases:

                normalized_related = cls.process(related)

                if (
                    normalized_related
                    and normalized_related != processed
                    and normalized_related not in expansions
                ):
                    expansions.append(normalized_related)

                if len(expansions) >= cls.MAX_EXPANSIONS:
                    return expansions

        return expansions

    @classmethod
    def process_with_expansions(cls, query):

        processed = cls.process(query)

        return {
            "original": processed,
            "expansions": cls.expand(processed),
        }
