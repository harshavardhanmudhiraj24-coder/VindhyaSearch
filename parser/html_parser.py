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

        for element in soup([
            "script",
            "style",
            "noscript",
            "svg",
            "iframe",
            "canvas",
            "form",
            "nav",
            "footer",
            "header"
        ]):
            element.decompose()

        body_element = soup.body if soup.body else soup

        body = body_element.get_text(
            separator=" ",
            strip=True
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
            "body": body,
            "links": links
        }
