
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
                "how the world works. Scientific experiments help "
                "researchers understand natural processes."
            ),
        )
        self.assertEqual(result["decision"], FilterDecision.ACCEPT.value)

    def test_mars_planet_page_is_accepted(self):
        result = self.content_filter.classify(
            title="Mars Exploration",
            headings=["The Planet Mars"],
            body=(
                "Mars is a planet in our solar system. "
                "It is an important subject in astronomy and "
                "space exploration. Scientists study Mars "
                "to understand other planets and their atmosphere. "
                "Research helps explain the formation of planets."
            ),
        )
        self.assertEqual(result["decision"], FilterDecision.ACCEPT.value)

    def test_history_page_is_accepted(self):
        result = self.content_filter.classify(
            title="Indian History",
            description="Historical background and research.",
            body=(
                "The history of India includes ancient civilizations, "
                "historical events, literature, culture and heritage. "
                "Researchers study historical sources to understand "
                "the development of society and its institutions. "
                "These sources help explain the past."
            ),
        )
        self.assertEqual(result["decision"], FilterDecision.ACCEPT.value)

    def test_geography_page_is_accepted(self):
        result = self.content_filter.classify(
            title="Geography of India",
            body=(
                "Geography studies the physical features, climate, "
                "rivers, mountains and environment of India. "
                "Students learn about geographical features "
                "and natural resources. This subject explains "
                "how landscapes and climate affect human life."
            ),
        )
        self.assertEqual(result["decision"], FilterDecision.ACCEPT.value)

    def test_current_affairs_page_is_accepted(self):
        result = self.content_filter.classify(
            title="Current Affairs and Public Policy",
            body=(
                "This research explains government decisions, "
                "public policy, economics and international affairs. "
                "It provides background information for students "
                "and general knowledge readers. Understanding "
                "public institutions helps explain current events."
            ),
        )
        self.assertEqual(result["decision"], FilterDecision.ACCEPT.value)

    def test_law_and_constitution_page_is_accepted(self):
        result = self.content_filter.classify(
            title="Indian Constitution and Law",
            body=(
                "The constitution establishes the structure of "
                "government and the legal system. This educational "
                "reference explains constitutional principles, "
                "fundamental rights and public institutions. "
                "It describes how laws are made and applied."
            ),
        )
        self.assertEqual(result["decision"], FilterDecision.ACCEPT.value)

    def test_technology_page_is_accepted(self):
        result = self.content_filter.classify(
            title="Introduction to Computer Technology",
            body=(
                "Computer technology includes hardware, software, "
                "programming and computer science. This article "
                "explains how computers process information and "
                "how engineering principles support modern systems. "
                "Technology research continues to develop new tools."
            ),
        )
        self.assertEqual(result["decision"], FilterDecision.ACCEPT.value)

    def test_technical_documentation_page_is_accepted(self):
        result = self.content_filter.classify(
            title="Python Programming Tutorial and API Reference",
            headings=["Getting Started", "Code Examples"],
            body=(
                "This technical documentation explains how Python "
                "programming works and how developers use APIs. "
                "The guide describes database connections and "
                "algorithm design with practical code examples. "
                "Developers can follow the installation guide "
                "to configure the software and test their programs."
            ),
        )
        self.assertEqual(result["decision"], FilterDecision.ACCEPT.value)

    def test_software_development_tutorial_is_accepted(self):
        result = self.content_filter.classify(
            title="Software Development Guide",
            headings=["Programming Concepts", "Software Testing"],
            body=(
                "Software development involves planning and writing "
                "programs to solve practical problems. Software "
                "engineering uses data structures and algorithms "
                "to organize information efficiently. Developers "
                "use version control to manage changes and debugging "
                "to identify problems. Software testing helps verify "
                "that an application works as expected."
            ),
        )
        self.assertEqual(result["decision"], FilterDecision.ACCEPT.value)

    def test_culture_and_heritage_page_is_accepted(self):
        result = self.content_filter.classify(
            title="Indian Culture and Heritage",
            body=(
                "Indian culture includes languages, literature, "
                "architecture, traditions and heritage. Historical "
                "research helps explain how different communities "
                "and civilizations influenced the development "
                "of Indian society over time."
            ),
        )
        self.assertEqual(result["decision"], FilterDecision.ACCEPT.value)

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
        self.assertEqual(result["decision"], FilterDecision.REJECT.value)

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
        self.assertEqual(result["decision"], FilterDecision.REJECT.value)

    def test_unrelated_page_with_two_educational_keywords_is_not_accepted(self):
        result = self.content_filter.classify(
            title="Celebrity Gossip and Latest Rumours",
            body=(
                "Read celebrity gossip and rumours about famous "
                "people. This entertainment page contains science "
                "and history words but does not teach either subject. "
                "Visitors can explore celebrity news and updates."
            ),
        )
        self.assertNotEqual(result["decision"], FilterDecision.ACCEPT.value)

    def test_unsuitable_metadata_overrides_incidental_science_terms(self):
        result = self.content_filter.classify(
            title="Online Casino Games",
            description="Science and technology of betting odds.",
            body=(
                "Learn about science and technology while playing "
                "casino games. This page provides online betting "
                "and gambling services for visitors."
            ),
        )
        self.assertEqual(result["decision"], FilterDecision.REJECT.value)

    def test_unsuitable_phrase_in_educational_body_goes_to_review(self):
        result = self.content_filter.classify(
            title="Research about Digital Society",
            headings=["Technology and education"],
            body=(
                "This research examines technology, education, "
                "science and society. It studies how social media "
                "affects learning and communication. The report "
                "also discusses online entertainment and its "
                "effects on students and their academic development."
            ),
        )
        self.assertEqual(result["decision"], FilterDecision.REVIEW.value)

    def test_ambiguous_page_is_sent_for_review(self):
        result = self.content_filter.classify(
            title="Latest Updates",
            body=(
                "Here are some updates and information for visitors. "
                "Read the latest posts and explore the website. "
                "Find more information about recent developments."
            ),
        )
        self.assertEqual(result["decision"], FilterDecision.REVIEW.value)

    def test_short_page_is_sent_for_review(self):
        result = self.content_filter.classify(
            title="Science",
            body="A short page.",
        )
        self.assertEqual(result["decision"], FilterDecision.REVIEW.value)

    def test_educational_words_only_in_footer_metadata_are_not_enough(self):
        result = self.content_filter.classify(
            title="Latest Updates",
            description="Science, history, education and technology.",
            body=(
                "Here are general updates for visitors. "
                "Explore the latest posts and announcements. "
                "Read more information about the website and "
                "its services. Contact the website team for help."
            ),
        )
        self.assertEqual(result["decision"], FilterDecision.REVIEW.value)

    def test_result_contains_reason_and_matched_terms(self):
        result = self.content_filter.classify(
            title="Introduction to Science",
            body=(
                "Science education supports learning and research. "
                "Students explore scientific knowledge and "
                "discoveries through study and experiments. "
                "These experiments help explain natural processes."
            ),
        )
        self.assertIn("decision", result)
        self.assertIn("reason", result)
        self.assertIn("matched_terms", result)

    def test_missing_content_returns_review(self):
        result = self.content_filter.classify()
        self.assertEqual(result["decision"], FilterDecision.REVIEW.value)

    def test_repeated_sentences_are_sent_for_review(self):
        sentence = (
            "Science research explains technology and history "
            "through educational knowledge and detailed analysis."
        )
        result = self.content_filter.classify(
            title="Science Research",
            body=" ".join([sentence] * 4),
        )
        self.assertEqual(result["decision"], FilterDecision.REVIEW.value)

    def test_keyword_stuffing_without_explanation_is_not_accepted(self):
        result = self.content_filter.classify(
            title="Latest Updates",
            body=(
                "Science history technology research education geography "
                "biology chemistry physics mathematics astronomy economics "
                "and engineering are listed here for website visitors. "
                "Science history technology research education geography "
                "biology chemistry physics mathematics astronomy economics "
                "and engineering appear as repeated keywords."
            ),
        )
        self.assertNotEqual(
            result["decision"],
            FilterDecision.ACCEPT.value
        )

    def test_technical_keyword_stuffing_is_not_accepted(self):
        result = self.content_filter.classify(
            title="Latest Updates",
            body=(
                "Python JavaScript database API algorithm Linux "
                "cybersecurity networking software development "
                "machine learning artificial intelligence. "
                "Python JavaScript database API algorithm Linux "
                "cybersecurity networking software development "
                "machine learning artificial intelligence."
            ),
        )
        self.assertNotEqual(
            result["decision"],
            FilterDecision.ACCEPT.value
        )

    def test_low_quality_content_is_sent_for_review(self):
        result = self.content_filter.classify(
            title="Introduction to Science",
            body=(
                "Science is important. "
                "Science is useful. "
                "Science is interesting."
            ),
        )
        self.assertEqual(result["decision"], FilterDecision.REVIEW.value)


if __name__ == "__main__":
    unittest.main()
