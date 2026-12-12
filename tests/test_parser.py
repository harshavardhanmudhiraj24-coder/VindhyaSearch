
import unittest

from parser.html_parser import HTMLParser


class TestHTMLParser(unittest.TestCase):

    def setUp(self):
        self.parser = HTMLParser()

    def test_extract_title(self):
        html = """
        <html>
            <head>
                <title>Vindhya Search</title>
            </head>
            <body>
                <p>Search engine project</p>
            </body>
        </html>
        """

        result = self.parser.parse(html, "https://example.com")
        self.assertEqual(result["title"], "Vindhya Search")

    def test_extract_description(self):
        html = """
        <html>
            <head>
                <meta name="description"
                      content="Educational resources for students.">
            </head>
            <body>
                <p>Learn science and technology.</p>
            </body>
        </html>
        """

        result = self.parser.parse(html, "https://example.com")

        self.assertEqual(
            result["description"],
            "Educational resources for students."
        )

    def test_extract_open_graph_description(self):
        html = """
        <html>
            <head>
                <meta property="og:description"
                      content="Research and learning resources.">
            </head>
            <body>
                <p>Explore knowledge.</p>
            </body>
        </html>
        """

        result = self.parser.parse(html, "https://example.com")

        self.assertEqual(
            result["description"],
            "Research and learning resources."
        )

    def test_extract_headings(self):
        html = """
        <html>
            <body>
                <h1>Science</h1>
                <h2>Physics</h2>
                <h3>Motion and Force</h3>
            </body>
        </html>
        """

        result = self.parser.parse(html, "https://example.com")

        self.assertIn("Science", result["headings"])
        self.assertIn("Physics", result["headings"])
        self.assertIn("Motion and Force", result["headings"])

    def test_extract_body_text(self):
        html = """
        <html>
            <body>
                <h1>Welcome</h1>
                <p>Building an independent search engine.</p>
            </body>
        </html>
        """

        result = self.parser.parse(html, "https://example.com")

        self.assertIn("Welcome", result["body"])
        self.assertIn(
            "Building an independent search engine.",
            result["body"]
        )

    def test_remove_unwanted_elements(self):
        html = """
        <html>
            <head>
                <title>Test Page</title>
                <style>hidden style</style>
            </head>
            <body>
                <header>Header text</header>
                <nav>Navigation text</nav>
                <main>Visible content</main>
                <footer>Footer text</footer>
                <script>hidden script</script>
            </body>
        </html>
        """

        result = self.parser.parse(html, "https://example.com")

        self.assertIn("Visible content", result["body"])
        self.assertNotIn("Header text", result["body"])
        self.assertNotIn("Navigation text", result["body"])
        self.assertNotIn("Footer text", result["body"])
        self.assertNotIn("hidden script", result["body"])
        self.assertNotIn("hidden style", result["body"])

    def test_extract_absolute_links(self):
        html = """
        <html>
            <body>
                <a href="https://example.org/page">External</a>
            </body>
        </html>
        """

        result = self.parser.parse(html, "https://example.com")

        self.assertIn(
            "https://example.org/page",
            result["links"]
        )

    def test_resolve_relative_links(self):
        html = """
        <html>
            <body>
                <a href="/about">About</a>
                <a href="contact">Contact</a>
            </body>
        </html>
        """

        result = self.parser.parse(html, "https://example.com/")

        self.assertEqual(
            result["links"],
            [
                "https://example.com/about",
                "https://example.com/contact"
            ]
        )

    def test_remove_fragment_from_links(self):
        html = """
        <html>
            <body>
                <a href="/about#team">About</a>
            </body>
        </html>
        """

        result = self.parser.parse(html, "https://example.com")

        self.assertEqual(
            result["links"],
            ["https://example.com/about"]
        )

    def test_remove_duplicate_links(self):
        html = """
        <html>
            <body>
                <a href="/about">First</a>
                <a href="/about">Second</a>
                <a href="https://example.com/about">Third</a>
            </body>
        </html>
        """

        result = self.parser.parse(html, "https://example.com")

        self.assertEqual(
            result["links"],
            ["https://example.com/about"]
        )

    def test_ignore_invalid_links(self):
        html = """
        <html>
            <body>
                <a href="javascript:void(0)">JavaScript</a>
                <a href="mailto:test@example.com">Email</a>
                <a href="ftp://example.com/file">FTP</a>
                <a href="">Empty</a>
            </body>
        </html>
        """

        result = self.parser.parse(html, "https://example.com")

        self.assertEqual(result["links"], [])

    def test_link_limit(self):
        parser = HTMLParser(max_links=2)

        html = """
        <html>
            <body>
                <a href="/one">One</a>
                <a href="/two">Two</a>
                <a href="/three">Three</a>
            </body>
        </html>
        """

        result = parser.parse(html, "https://example.com")

        self.assertEqual(len(result["links"]), 2)

    def test_zero_link_limit(self):
        parser = HTMLParser(max_links=0)

        html = """
        <html>
            <body>
                <a href="/one">One</a>
            </body>
        </html>
        """

        result = parser.parse(html, "https://example.com")

        self.assertEqual(result["links"], [])

    def test_parse_bytes(self):
        html = b"""
        <html>
            <head><title>Bytes Test</title></head>
            <body><p>Byte content</p></body>
        </html>
        """

        result = self.parser.parse(html, "https://example.com")

        self.assertEqual(result["title"], "Bytes Test")
        self.assertIn("Byte content", result["body"])

    def test_invalid_html_input(self):
        invalid_inputs = [None, 123, [], {}]

        for html in invalid_inputs:
            with self.subTest(html=html):
                with self.assertRaises(ValueError):
                    self.parser.parse(html, "https://example.com")

    def test_invalid_base_url(self):
        invalid_urls = [
            "",
            "example.com",
            "ftp://example.com",
            "https://",
            "https://user:pass@example.com"
        ]

        for url in invalid_urls:
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    self.parser.parse(
                        "<html><body>Test</body></html>",
                        url
                    )

    def test_invalid_max_links(self):
        invalid_values = [-1, "invalid", None]

        for value in invalid_values:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    HTMLParser(max_links=value)

    def test_empty_html(self):
        result = self.parser.parse("", "https://example.com")

        self.assertEqual(result["title"], "")
        self.assertEqual(result["body"], "")
        self.assertEqual(result["links"], [])
        self.assertEqual(result["description"], "")
        self.assertEqual(result["headings"], [])


if __name__ == "__main__":
    unittest.main()
