
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urldefrag, urlsplit


class HTMLParser:

    DEFAULT_MAX_LINKS = 100

    def __init__(self, max_links=DEFAULT_MAX_LINKS):
        try:
            max_links = int(max_links)
        except (TypeError, ValueError):
            raise ValueError("max_links must be an integer")

        if max_links < 0:
            raise ValueError("max_links cannot be negative")

        self.max_links = max_links

    @staticmethod
    def _valid_http_url(url):
        try:
            parts = urlsplit(url)

            return (
                parts.scheme.lower() in ("http", "https")
                and bool(parts.hostname)
                and not parts.username
                and not parts.password
            )
        except (TypeError, ValueError):
            return False

    @staticmethod
    def _extract_description(soup):
        for meta in soup.find_all("meta"):
            name = (
                meta.get("name")
                or meta.get("property")
                or ""
            ).strip().lower()

            if name in ("description", "og:description"):
                content = meta.get("content", "").strip()

                if content:
                    return content

        return ""

    @staticmethod
    def _extract_headings(soup):
        headings = []

        for element in soup.find_all(
            ["h1", "h2", "h3", "h4", "h5", "h6"]
        ):
            text = element.get_text(" ", strip=True)

            if text:
                headings.append(text)

        return headings

    @staticmethod
    def _extract_paragraphs(element):
        paragraphs = []

        for paragraph in element.find_all("p"):
            text = paragraph.get_text(" ", strip=True)

            if text:
                paragraphs.append(text)

        return paragraphs

    @staticmethod
    def _looks_like_javascript_shell(soup):
        has_application_root = bool(
            soup.find(id="root")
            or soup.find(id="app")
            or soup.find(id="__next")
            or soup.find(attrs={"ng-version": True})
        )

        has_script = bool(soup.find("script"))

        return has_application_root and has_script

    def parse(self, html, base_url):

        if isinstance(html, bytes):
            html = html.decode("utf-8", errors="replace")

        if not isinstance(html, str):
            raise ValueError("HTML must be a string or bytes")

        if not self._valid_http_url(base_url):
            raise ValueError("Invalid base URL")

        soup = BeautifulSoup(html, "html.parser")

        title = ""

        if soup.title:
            title = soup.title.get_text(" ", strip=True)

        description = self._extract_description(soup)
        headings = self._extract_headings(soup)

        # Detect application shells BEFORE removing scripts.
        javascript_shell_candidate = (
            self._looks_like_javascript_shell(soup)
        )

        noscript_text = []

        for element in soup.find_all("noscript"):
            text = element.get_text(" ", strip=True)

            if text:
                noscript_text.append(text)

        for element in soup([
            "script",
            "style",
            "svg",
            "iframe",
            "canvas",
            "form",
            "nav",
            "footer",
            "header",
            "noscript"
        ]):
            element.decompose()

        content_element = (
            soup.find("main")
            or soup.find("article")
            or soup.find(attrs={"role": "main"})
            or (soup.body if soup.body else soup)
        )

        paragraphs = self._extract_paragraphs(content_element)

        body = content_element.get_text(
            separator=" ",
            strip=True
        )

        content_source = "html"

        if not body.strip() and noscript_text:
            body = " ".join(noscript_text)
            paragraphs = []
            content_source = "noscript"

        is_javascript_shell = (
            javascript_shell_candidate
            and not body.strip()
        )

        links = []
        seen = set()

        for element in soup.find_all("a", href=True):

            if len(links) >= self.max_links:
                break

            href = element.get("href", "").strip()

            if not href:
                continue

            absolute_url = urljoin(base_url, href)
            absolute_url, _ = urldefrag(absolute_url)

            if not self._valid_http_url(absolute_url):
                continue

            if absolute_url not in seen:
                seen.add(absolute_url)
                links.append(absolute_url)

        return {
            "title": title,
            "description": description,
            "headings": headings,
            "paragraphs": paragraphs,
            "body": body,
            "links": links,
            "content_source": content_source,
            "is_javascript_shell": is_javascript_shell,
            "has_meaningful_content": bool(body.strip()),
        }
