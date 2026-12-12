
import re

from spellchecker import SpellChecker
from engine.concept_map import ConceptMapper


class QueryProcessor:

    MAX_QUERY_LENGTH = 200
    MAX_QUERY_TERMS = 20
    MAX_EXPANSIONS = 10

    SPELL_CHECKER = SpellChecker(language="en")

    KNOWN_TERMS = {
        "mars", "apollo", "astronomy", "photosynthesis",
        "science", "scientific", "space", "physics",
        "chemistry", "biology", "mathematics", "universe",
        "planet", "planets", "satellite", "satellites",
        "nasa", "isro", "nirvos", "vindhya",
        "nptel", "aiims", "ncert", "cbse", "upsc", "jee",
        "neet", "cuet", "josaa", "csab", "diksha", "swayam",
        "swayamprabha", "rgukt", "rguktn", "rguktrkv",
        "rguktong", "rguktsklm", "iit", "nit", "iiit",
        "bits", "jipmer", "barc", "csir", "ceeri", "icar",
        "igod", "digilocker", "ibps", "ssc", "nta", "aicte",
        "ndl", "nios", "sathee", "unacademy", "byjus",
    }

    SPELLING_OVERRIDES = {
        "scince": "science",
        "sience": "science",
        "sciance": "science",
        "astronmy": "astronomy",
        "astronamy": "astronomy",
        "photosyntesis": "photosynthesis",
    }

    SPELL_CHECKER.word_frequency.load_words(KNOWN_TERMS)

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
    def correct_spelling(cls, query):

        processed = cls.process(query)

        if not processed:
            return ""

        corrected_tokens = []

        for word in processed.split():

            if not word.isalpha():
                corrected_tokens.append(word)
                continue

            if word in cls.KNOWN_TERMS:
                corrected_tokens.append(word)
                continue

            if word in cls.SPELLING_OVERRIDES:
                corrected_tokens.append(
                    cls.SPELLING_OVERRIDES[word]
                )
                continue

            correction = cls.SPELL_CHECKER.correction(word)

            corrected_tokens.append(
                correction if correction else word
            )

        return " ".join(corrected_tokens)

    @classmethod
    def recognize_concepts(cls, query):

        corrected = cls.correct_spelling(query)

        return ConceptMapper.recognize(corrected)

    @classmethod
    def expand(cls, query):

        processed = cls.process(query)

        if not processed:
            return []

        corrected = cls.correct_spelling(processed)

        expansions = []

        # Existing curated subject mappings.
        for phrase, related_phrases in {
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
        }.items():

            if phrase not in corrected:
                continue

            for related in related_phrases:

                normalized = cls.process(related)

                if (
                    normalized
                    and normalized != corrected
                    and normalized not in expansions
                ):
                    expansions.append(normalized)

        # New concept recognition.
        for expansion in ConceptMapper.expand(corrected):

            normalized = cls.process(expansion)

            if (
                normalized
                and normalized != corrected
                and normalized not in expansions
            ):
                expansions.append(normalized)

        return expansions[:cls.MAX_EXPANSIONS]

    @classmethod
    def process_with_expansions(cls, query):

        raw = cls.process(query)

        corrected = cls.correct_spelling(raw)

        return {
            "raw": raw,
            "original": corrected,
            "corrected": corrected,
            "recognized_concepts": cls.recognize_concepts(corrected),
            "expansions": cls.expand(corrected),
        }
