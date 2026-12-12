"""Page metadata extraction (stdlib only).

Complements the existing HTMLParser: that parser keeps producing the
title, clean body text and links; this module adds the canonical URL,
Open Graph data, robots meta directives, language and headings, and
builds a one-line description that is strictly extractive (never invented).
"""

import hashlib
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser as _StdHTMLParser

from crawler.url_normalizer import normalize_url

MAX_HTML_CHARS = 2 * 1024 * 1024
MAX_HEADINGS = 20
MAX_HEADING_CHARS = 200
MAX_DESCRIPTION_CHARS = 160
BOT_NAMES = {"robots", "vindhyasearchbot"}

_WS = re.compile(r"\s+")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?।])\s+")


def clean_text(text):
    return _WS.sub(" ", text or "").strip()


def truncate_words(text, limit):
    text = clean_text(text)

    if len(text) <= limit:
        return text

    cut = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return (cut or text[:limit]) + "..."


@dataclass
class PageMetadata:
    title: str = ""
    canonical_url: str = None
    meta_description: str = ""
    og_description: str = ""
    og_title: str = ""
    headings: list = field(default_factory=list)
    lang: str = ""
    noindex: bool = False
    nofollow: bool = False


class _Collector(_StdHTMLParser):

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title_parts = []
        self.in_title = False
        self.title_done = False
        self.meta = {}
        self.canonical = None
        self.headings = []
        self._heading_tag = None
        self._heading_parts = []
        self.lang = ""
        self.robots = set()
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        attrs = {k.lower(): (v or "") for k, v in attrs}

        if tag in ("script", "style", "noscript"):
            self._skip_depth += 1
        elif tag == "html" and not self.lang:
            self.lang = attrs.get("lang", "").strip()
        elif tag == "title" and not self.title_done:
            self.in_title = True
        elif tag == "meta":
            name = (attrs.get("name") or attrs.get("property") or "").lower()
            content = attrs.get("content", "")

            if name in BOT_NAMES:
                self.robots.update(
                    t.strip().lower() for t in content.split(",")
                )
            elif name and name not in self.meta:
                self.meta[name] = content
        elif tag == "link":
            rel = attrs.get("rel", "").lower().split()

            if "canonical" in rel and self.canonical is None:
                self.canonical = attrs.get("href", "").strip() or None
        elif tag in ("h1", "h2", "h3") and self._heading_tag is None:
            self._heading_tag = tag
            self._heading_parts = []

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self._skip_depth = max(0, self._skip_depth - 1)
        elif tag == "title" and self.in_title:
            self.in_title = False
            self.title_done = True
        elif tag == self._heading_tag:
            text = truncate_words(
                "".join(self._heading_parts), MAX_HEADING_CHARS
            )

            if text and len(self.headings) < MAX_HEADINGS:
                self.headings.append(text)

            self._heading_tag = None

    def handle_data(self, data):
        if self.in_title:
            self.title_parts.append(data)
        elif self._heading_tag and not self._skip_depth:
            self._heading_parts.append(data)


def extract_metadata(html, base_url=None):
    """Extract metadata from raw HTML (str or bytes). Never raises."""
    if isinstance(html, (bytes, bytearray)):
        html = bytes(html).decode("utf-8", errors="replace")

    collector = _Collector()

    try:
        collector.feed((html or "")[:MAX_HTML_CHARS])
        collector.close()
    except Exception:
        pass

    canonical = None

    if collector.canonical:
        canonical = normalize_url(collector.canonical, base=base_url)

    return PageMetadata(
        title=clean_text("".join(collector.title_parts)),
        canonical_url=canonical,
        meta_description=clean_text(collector.meta.get("description", "")),
        og_description=clean_text(collector.meta.get("og:description", "")),
        og_title=clean_text(collector.meta.get("og:title", "")),
        headings=collector.headings,
        lang=collector.lang.lower(),
        noindex=bool(collector.robots & {"noindex", "none"}),
        nofollow=bool(collector.robots & {"nofollow", "none"}),
    )


def _extractive_description(body):
    body = clean_text(body)

    if not body:
        return ""

    for sentence in _SENTENCE_SPLIT.split(body[:2000]):
        sentence = sentence.strip()

        if (
            len(sentence) >= 40
            and len(sentence.split()) >= 6
            and sentence.count("|") < 2
        ):
            return truncate_words(sentence, MAX_DESCRIPTION_CHARS)

    if len(body) >= 40:
        return truncate_words(body, MAX_DESCRIPTION_CHARS)

    return ""


def choose_description(meta_description, og_description, body, title=""):
    """Return ``(description, source)``.

    Source is one of 'meta', 'og', 'extracted' or 'none'.  Open Graph text
    is used only when it is meaningful and not just a copy of the title.
    """
    meta_description = clean_text(meta_description)
    og_description = clean_text(og_description)

    if len(meta_description) >= 10:
        return truncate_words(meta_description, 300), "meta"

    if (
        len(og_description) >= 20
        and og_description.lower() != clean_text(title).lower()
    ):
        return truncate_words(og_description, 300), "og"

    extracted = _extractive_description(body)

    if extracted:
        return extracted, "extracted"

    return "", "none"


def content_hash(title, description, headings, body):
    """Stable hash of everything that affects indexing."""
    payload = "\x1f".join(
        [
            clean_text(title),
            clean_text(description),
            "\x1e".join(clean_text(h) for h in (headings or [])),
            clean_text(body),
        ]
    )

    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
