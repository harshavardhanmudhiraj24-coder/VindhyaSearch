
import re
from enum import Enum


class FilterDecision(str, Enum):
    ACCEPT = "ACCEPT"
    REJECT = "REJECT"
    REVIEW = "REVIEW"


class StudentContentFilter:

    MIN_TEXT_LENGTH = 80

    EDUCATIONAL_TERMS = {
        "education", "educational", "learning", "learn",
        "study", "studies", "research", "science",
        "scientific", "mathematics", "maths", "physics",
        "chemistry", "biology", "technology", "engineering",
        "computer science", "programming", "history",
        "geography", "economics", "constitution", "government",
        "law", "environment", "climate", "agriculture",
        "astronomy", "space exploration", "literature",
        "language", "culture", "heritage", "current affairs",
        "public policy", "public services", "encyclopedia",
        "reference", "university", "college", "school",
        "academic", "knowledge", "discovery", "innovation",
        "planet", "planets", "solar system",
    }

    UNSUITABLE_PATTERNS = [
        r"\bonline casino\b",
        r"\bcasino games\b",
        r"\bsports betting\b",
        r"\bonline betting\b",
        r"\bbetting odds\b",
        r"\bslot machine games\b",
        r"\bcelebrity gossip\b",
        r"\bcelebrity rumours\b",
        r"\bwatch movies online\b",
        r"\bfree movie streaming\b",
        r"\bstream full movies\b",
        r"\bdownload movies for free\b",
        r"\bdating profiles\b",
        r"\bfind a date tonight\b",
        r"\bshopping cart\b",
        r"\bcheckout now\b",
        r"\bflash sale\b",
        r"\bbuy now\b",
        r"\bsign in to instagram\b",
        r"\binstagram login\b",
        r"\bsnapchat login\b",
        r"\btiktok login\b",
        r"\bfacebook login\b",
    ]

    EDUCATIONAL_PATTERNS = [
        r"\bhow it works\b",
        r"\bscientific research\b",
        r"\bhistorical background\b",
        r"\bgeographical features\b",
        r"\bcauses and effects\b",
        r"\bdefinition of\b",
        r"\bintroduction to\b",
        r"\bexplained\b",
        r"\bprinciples of\b",
        r"\baccording to research\b",
        r"\beducational resources\b",
        r"\breference material\b",
        r"\bknowledge base\b",
    ]

    def __init__(self):
        self._unsuitable_patterns = [
            re.compile(pattern, re.IGNORECASE)
            for pattern in self.UNSUITABLE_PATTERNS
        ]

        self._educational_patterns = [
            re.compile(pattern, re.IGNORECASE)
            for pattern in self.EDUCATIONAL_PATTERNS
        ]

        self._educational_term_patterns = [
            (
                term,
                re.compile(
                    r"(?<!\w)" + re.escape(term) + r"(?!\w)",
                    re.IGNORECASE
                )
            )
            for term in sorted(
                self.EDUCATIONAL_TERMS,
                key=len,
                reverse=True
            )
        ]

    @staticmethod
    def _clean(value):
        if value is None:
            return ""

        if isinstance(value, (list, tuple, set)):
            value = " ".join(str(item) for item in value)

        return re.sub(r"\s+", " ", str(value)).strip()

    def classify(
        self,
        title="",
        description="",
        headings=None,
        body=""
    ):
        title_text = self._clean(title)
        description_text = self._clean(description)
        headings_text = self._clean(headings)
        body_text = self._clean(body)

        metadata_text = " ".join([
            title_text,
            description_text,
            headings_text
        ])

        full_text = " ".join([
            metadata_text,
            body_text
        ])

        normalized_text = full_text.casefold()

        educational_matches = [
            term
            for term, pattern in self._educational_term_patterns
            if pattern.search(normalized_text)
        ]

        educational_pattern_matches = [
            pattern.pattern
            for pattern in self._educational_patterns
            if pattern.search(normalized_text)
        ]

        metadata_educational_matches = [
            term
            for term, pattern in self._educational_term_patterns
            if pattern.search(metadata_text)
        ]

        metadata_educational_patterns = [
            pattern.pattern
            for pattern in self._educational_patterns
            if pattern.search(metadata_text)
        ]

        has_strong_metadata_context = (
            len(metadata_educational_matches) >= 2
            or bool(metadata_educational_patterns)
        )

        has_educational_context = (
            len(educational_matches) >= 2
            or bool(educational_pattern_matches)
            or has_strong_metadata_context
        )

        unsuitable_matches = [
            pattern.pattern
            for pattern in self._unsuitable_patterns
            if pattern.search(metadata_text)
        ]

        if unsuitable_matches and not has_educational_context:
            return {
                "decision": FilterDecision.REJECT.value,
                "reason": "Page metadata indicates a clearly unsuitable purpose.",
                "matched_terms": unsuitable_matches
            }

        if has_educational_context:
            return {
                "decision": FilterDecision.ACCEPT.value,
                "reason": "Educational or knowledge-focused content detected.",
                "matched_terms": (
                    educational_matches
                    + educational_pattern_matches
                )
            }

        if len(body_text) < self.MIN_TEXT_LENGTH:
            return {
                "decision": FilterDecision.REVIEW.value,
                "reason": "Insufficient page text for reliable classification.",
                "matched_terms": []
            }

        body_unsuitable_matches = [
            pattern.pattern
            for pattern in self._unsuitable_patterns
            if pattern.search(body_text)
        ]

        if body_unsuitable_matches:
            return {
                "decision": FilterDecision.REVIEW.value,
                "reason": "Potentially unsuitable content requires further review.",
                "matched_terms": body_unsuitable_matches
            }

        return {
            "decision": FilterDecision.REVIEW.value,
            "reason": "The page's educational relevance is uncertain.",
            "matched_terms": []
        }
