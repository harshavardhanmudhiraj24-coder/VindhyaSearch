
import re
from enum import Enum


class FilterDecision(str, Enum):
    ACCEPT = "ACCEPT"
    REJECT = "REJECT"
    REVIEW = "REVIEW"


class StudentContentFilter:

    MIN_TEXT_LENGTH = 60
    MIN_UNIQUE_WORDS = 12
    MIN_SENTENCES = 2
    MIN_UNIQUE_SENTENCE_RATIO = 0.50

    STOP_WORDS = {
        "the", "and", "for", "are", "was", "were", "with",
        "that", "this", "from", "have", "has", "had", "its",
        "their", "they", "them", "you", "your", "our", "out",
        "into", "about", "also", "than", "then", "when",
        "where", "which", "while", "who", "what", "how",
        "why", "can", "could", "would", "should", "will",
        "shall", "may", "might", "not", "but", "all",
        "any", "some", "more", "most", "such", "these",
        "those", "there", "here", "been", "being", "does",
        "did", "doing", "each", "other", "through", "over",
        "under", "between", "within", "without",
        "students", "student",
    }

    EDUCATIONAL_TERMS = {
        "science", "scientific", "physics", "chemistry", "biology",
        "mathematics", "maths", "engineering", "technology",
        "programming", "computer science", "astronomy",
        "space exploration", "exploration", "explore",
        "planet", "planets", "solar system",
        "history", "historical", "geography", "geographical",
        "economics", "constitution", "government", "law",
        "environment", "climate", "agriculture", "literature",
        "language", "culture", "heritage", "current affairs",
        "public policy", "public services", "education",
        "educational", "learning", "learn", "study", "studies",
        "research", "academic", "knowledge", "university",
        "college", "school", "discovery", "innovation",
        "india", "indian", "civilization", "civilisation",
        "geology", "medicine", "health", "statistics",
        "international relations", "political science",
        "natural resources", "social science",

        # Software and computer science
        "software engineering", "software development",
        "web development", "application development",
        "database", "databases", "api", "apis",
        "algorithm", "algorithms", "data structures",
        "cybersecurity", "computer networks", "networking",
        "operating systems", "linux", "python", "javascript",
        "typescript", "java", "c programming", "c++",
        "html", "css", "machine learning", "artificial intelligence",
        "cloud computing", "data science", "web technology",
        "version control", "software testing", "debugging",
        "programming language", "computer architecture",
        "technical documentation", "developer documentation",
    }

    UNSUITABLE_PATTERNS = [
        r"\bonline casino\b",
        r"\bcasino games\b",
        r"\bsports betting\b",
        r"\bonline betting\b",
        r"\bbetting odds\b",
        r"\bslot machine games\b",
        r"\bcelebrity gossip\b",
        r"\bcelebrity rumours?\b",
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
        r"\bonline entertainment\b",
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
        r"\bhistory of\b",
        r"\bgeography of\b",
        r"\bhow does\b",
        r"\bwhat is\b",
        r"\bwhat are\b",
        r"\bgovernment of\b",
        r"\bconstitution of\b",
        r"\btechnical documentation\b",
        r"\bdeveloper documentation\b",
        r"\bprogramming tutorial\b",
        r"\bsoftware development\b",
        r"\bapi reference\b",
        r"\btechnical reference\b",
        r"\bgetting started\b",
        r"\binstallation guide\b",
        r"\buser guide\b",
        r"\bdeveloper guide\b",
        r"\bcode examples\b",
        r"\bprogramming concepts\b",
        r"\bsoftware architecture\b",
        r"\bdata structures and algorithms\b",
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

    def _educational_matches(self, text):
        return [
            term
            for term, pattern in self._educational_term_patterns
            if pattern.search(text)
        ]

    @staticmethod
    def _pattern_matches(text, patterns):
        return [
            pattern.pattern
            for pattern in patterns
            if pattern.search(text)
        ]

    @classmethod
    def _quality_metrics(cls, body):
        words = re.findall(r"\b[a-z0-9]+\b", body.casefold())

        content_words = [
            word for word in words
            if len(word) > 2 and word not in cls.STOP_WORDS
        ]

        unique_words = set(content_words)

        sentences = [
            sentence.strip()
            for sentence in re.split(r"(?<=[.!?])\s+", body)
            if len(re.findall(r"\b[a-z0-9]+\b", sentence)) >= 3
        ]

        normalized_sentences = {
            re.sub(r"\W+", " ", sentence.casefold()).strip()
            for sentence in sentences
        }

        sentence_ratio = (
            len(normalized_sentences) / len(sentences)
            if sentences else 0.0
        )

        return {
            "word_count": len(words),
            "unique_word_count": len(unique_words),
            "sentence_count": len(sentences),
            "unique_sentence_ratio": sentence_ratio,
        }

    @classmethod
    def _quality_is_sufficient(cls, metrics):
        return (
            metrics["unique_word_count"] >= cls.MIN_UNIQUE_WORDS
            and metrics["sentence_count"] >= cls.MIN_SENTENCES
            and metrics["unique_sentence_ratio"]
            >= cls.MIN_UNIQUE_SENTENCE_RATIO
        )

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
            headings_text,
        ])

        metadata_lower = metadata_text.casefold()
        body_lower = body_text.casefold()
        full_lower = (metadata_text + " " + body_text).casefold()

        unsuitable_metadata = self._pattern_matches(
            metadata_lower,
            self._unsuitable_patterns,
        )

        unsuitable_body = self._pattern_matches(
            body_lower,
            self._unsuitable_patterns,
        )

        metadata_terms = self._educational_matches(metadata_lower)
        body_terms = self._educational_matches(body_lower)

        educational_phrases = self._pattern_matches(
            full_lower,
            self._educational_patterns,
        )

        metadata_phrases = self._pattern_matches(
            metadata_lower,
            self._educational_patterns,
        )

        if unsuitable_metadata:
            return {
                "decision": FilterDecision.REJECT.value,
                "reason": (
                    "Page title, description or headings indicate "
                    "an unsuitable purpose."
                ),
                "matched_terms": unsuitable_metadata,
            }

        if unsuitable_body:
            return {
                "decision": FilterDecision.REVIEW.value,
                "reason": (
                    "Potentially unsuitable material appears in the "
                    "main content and requires further review."
                ),
                "matched_terms": unsuitable_body,
            }

        metrics = self._quality_metrics(body_text)

        if len(body_text) < self.MIN_TEXT_LENGTH:
            return {
                "decision": FilterDecision.REVIEW.value,
                "reason": (
                    "Insufficient main content for reliable "
                    "classification."
                ),
                "matched_terms": [],
                "quality_metrics": metrics,
            }

        if not self._quality_is_sufficient(metrics):
            return {
                "decision": FilterDecision.REVIEW.value,
                "reason": (
                    "Main content does not meet minimum quality "
                    "and repetition checks."
                ),
                "matched_terms": sorted(set(body_terms)),
                "quality_metrics": metrics,
            }

        strong_title_signal = bool(
            self._educational_matches(title_text.casefold())
            or self._pattern_matches(
                title_text.casefold(),
                self._educational_patterns,
            )
        )

        strong_heading_signal = bool(
            self._educational_matches(headings_text.casefold())
            or self._pattern_matches(
                headings_text.casefold(),
                self._educational_patterns,
            )
        )

        meaningful_body_signal = (
            len(body_text) >= self.MIN_TEXT_LENGTH
            and (
                len(body_terms) >= 2
                or bool(
                    self._pattern_matches(
                        body_lower,
                        self._educational_patterns,
                    )
                )
            )
        )

        educational_context = (
            meaningful_body_signal
            and (
                strong_title_signal
                or strong_heading_signal
                or bool(metadata_phrases)
                or len(metadata_terms) >= 2
            )
        )

        if educational_context:
            return {
                "decision": FilterDecision.ACCEPT.value,
                "reason": (
                    "Educational or technical relevance is supported "
                    "by page metadata, meaningful content and "
                    "quality checks."
                ),
                "matched_terms": sorted(
                    set(
                        metadata_terms
                        + body_terms
                        + educational_phrases
                    )
                ),
                "quality_metrics": metrics,
            }

        return {
            "decision": FilterDecision.REVIEW.value,
            "reason": (
                "Clear educational or technical relevance could "
                "not be established."
            ),
            "matched_terms": sorted(
                set(metadata_terms + body_terms + educational_phrases)
            ),
            "quality_metrics": metrics,
        }
