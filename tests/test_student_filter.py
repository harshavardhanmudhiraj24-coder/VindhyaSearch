
import unittest

from content_filter.student_filter import (
    FilterDecision,
    StudentContentFilter,
)


class TestStudentContentFilter(unittest.TestCase):

    def setUp(self):
        self.content_filter = StudentContentFilter()

    def test_science_page_is_accepted(self):
        result = self.content_filter.classify(
            title="Introduction to Science",
            description="Educational science research and learning.",
            headings=["Scientific discoveries"],
            body=(
                "Science helps students understand the natural world. "
                "Research in physics, chemistry and biology explains "
                "how the world works."
            ),
        )

        self.assertEqual(
            result["decision"],
            FilterDecision.ACCEPT.value,
        )

    def test_mars_planet_page_is_accepted(self):
        result = self.content_filter.classify(
            title="Mars Exploration",
            body=(
                "Mars is a planet in our solar system. "
                "It is an important subject in astronomy and "
                "space exploration. Scientists study Mars "
                "to understand other planets."
            ),
        )

        self.assertEqual(
            result["decision"],
            FilterDecision.ACCEPT.value,
        )

    def test_history_page_is_accepted(self):
        result = self.content_filter.classify(
            title="Indian History",
            description="Historical background and research.",
            body=(
                "The history of India includes ancient civilizations, "
                "historical events, literature, culture and heritage. "
                "Researchers study historical sources to understand "
                "the development of society."
            ),
        )

        self.assertEqual(
            result["decision"],
            FilterDecision.ACCEPT.value,
        )

    def test_geography_page_is_accepted(self):
        result = self.content_filter.classify(
            title="Geography of India",
            body=(
                "Geography studies the physical features, climate, "
                "rivers, mountains and environment of India. "
                "Students learn about geographical features "
                "and natural resources."
            ),
        )

        self.assertEqual(
            result["decision"],
            FilterDecision.ACCEPT.value,
        )

    def test_current_affairs_page_is_accepted(self):
        result = self.content_filter.classify(
            title="Current Affairs and Public Policy",
            body=(
                "This research explains government decisions, "
                "public policy, economics and international affairs. "
                "It provides background information for students "
                "and general knowledge readers."
            ),
        )

        self.assertEqual(
            result["decision"],
            FilterDecision.ACCEPT.value,
        )

    def test_law_and_constitution_page_is_accepted(self):
        result = self.content_filter.classify(
            title="Indian Constitution and Law",
            body=(
                "The constitution establishes the structure of "
                "government and the legal system. This educational "
                "reference explains constitutional principles, "
                "fundamental rights and public institutions."
            ),
        )

        self.assertEqual(
            result["decision"],
            FilterDecision.ACCEPT.value,
        )

    def test_clear_casino_page_is_rejected(self):
        result = self.content_filter.classify(
            title="Online Casino Games",
            description="Play casino games and online betting.",
            body=(
                "This page provides information about games, "
                "account registration, payment options and "
                "casino services for visitors."
            ),
        )

        self.assertEqual(
            result["decision"],
            FilterDecision.REJECT.value,
        )

    def test_clear_movie_streaming_page_is_rejected(self):
        result = self.content_filter.classify(
            title="Free Movie Streaming",
            description="Watch movies online.",
            body=(
                "This entertainment website provides streaming "
                "services, movie collections and account access "
                "for visitors."
            ),
        )

        self.assertEqual(
            result["decision"],
            FilterDecision.REJECT.value,
        )

    def test_ambiguous_page_is_sent_for_review(self):
        result = self.content_filter.classify(
            title="Latest Updates",
            body=(
                "Here are some updates and information for visitors. "
                "Read the latest posts and explore the website."
            ),
        )

        self.assertEqual(
            result["decision"],
            FilterDecision.REVIEW.value,
        )

    def test_short_page_is_sent_for_review(self):
        result = self.content_filter.classify(
            title="Science",
            body="A short page.",
        )

        self.assertEqual(
            result["decision"],
            FilterDecision.REVIEW.value,
        )

    def test_unsuitable_phrase_in_body_is_not_automatically_rejected(self):
        result = self.content_filter.classify(
            title="Research about Digital Society",
            body=(
                "This research examines technology, education, "
                "science and society. It studies how social media "
                "affects learning and communication. The report "
                "also discusses online entertainment and its "
                "effects on students."
            ),
        )

        self.assertEqual(
            result["decision"],
            FilterDecision.ACCEPT.value,
        )

    def test_result_contains_reason_and_matched_terms(self):
        result = self.content_filter.classify(
            title="Introduction to Science",
            body=(
                "Science education supports learning and research. "
                "Students explore scientific knowledge and "
                "discoveries through study and experiments."
            ),
        )

        self.assertIn("decision", result)
        self.assertIn("reason", result)
        self.assertIn("matched_terms", result)


if __name__ == "__main__":
    unittest.main()
