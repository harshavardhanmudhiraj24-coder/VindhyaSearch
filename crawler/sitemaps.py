"""Safe sitemap discovery and parsing.

Discovery order for an origin:
  1. ``Sitemap:`` lines in robots.txt
  2. ``/sitemap.xml`` as a fallback when robots.txt declares none

All network access goes through the injected fetcher (SafeFetcher) with a
``before_request`` callback, so timeouts, size limits, redirect validation,
allowlist, robots.txt and politeness are enforced by the caller's policy.

Parsing is hardened: DOCTYPE/ENTITY declarations are rejected (XML entity
expansion attacks), gzip output is size-capped, and entry counts are capped.
"""

import logging
import re
import xml.etree.ElementTree as ET
import zlib
from dataclasses import dataclass, field

from crawler.url_normalizer import (
    is_crawlable_url,
    normalize_url,
    origin_of,
    same_site,
)

logger = logging.getLogger("vindhya.sitemaps")

MAX_DECOMPRESSED_BYTES = 10 * 1024 * 1024
_UNSAFE_XML = re.compile(rb"<!\s*(DOCTYPE|ENTITY)", re.IGNORECASE)
_SITEMAP_LINE = re.compile(r"^\s*sitemap\s*:\s*(\S+)\s*$", re.IGNORECASE)


class SitemapError(Exception):
    pass


class SitemapParseError(SitemapError):
    pass


@dataclass(frozen=True)
class SitemapEntry:
    url: str
    lastmod: str = None
    priority: float = None


@dataclass
class ParsedSitemap:
    kind: str  # "urlset" or "index"
    entries: list = field(default_factory=list)


def _local(tag):
    return tag.rsplit("}", 1)[-1].lower() if isinstance(tag, str) else ""


def to_bytes(body):
    if isinstance(body, str):
        return body.encode("utf-8")

    return bytes(body or b"")


def decompress_if_gzip(data, max_bytes=MAX_DECOMPRESSED_BYTES):
    if data[:2] != b"\x1f\x8b":
        if len(data) > max_bytes:
            raise SitemapError("Sitemap too large")

        return data

    decompressor = zlib.decompressobj(16 + zlib.MAX_WBITS)

    try:
        output = decompressor.decompress(data, max_bytes + 1)
    except zlib.error as exc:
        raise SitemapParseError("Invalid gzip data: " + str(exc))

    if len(output) > max_bytes or decompressor.unconsumed_tail:
        raise SitemapError("Decompressed sitemap too large")

    return output


def parse_sitemap(data, max_entries=50000):
    """Parse sitemap XML bytes into a ParsedSitemap."""
    data = to_bytes(data)

    if not data.strip():
        raise SitemapParseError("Empty sitemap")

    if _UNSAFE_XML.search(data):
        raise SitemapParseError("DOCTYPE/ENTITY declarations are not allowed")

    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise SitemapParseError("Malformed XML: " + str(exc))

    root_name = _local(root.tag)

    if root_name == "urlset":
        kind, item_name = "urlset", "url"
    elif root_name == "sitemapindex":
        kind, item_name = "index", "sitemap"
    else:
        raise SitemapParseError("Unexpected root element: " + root_name)

    parsed = ParsedSitemap(kind=kind)

    for item in root:
        if _local(item.tag) != item_name:
            continue

        values = {
            _local(child.tag): (child.text or "").strip()
            for child in item
        }

        loc = values.get("loc", "")

        if not loc:
            continue

        priority = None

        if values.get("priority"):
            try:
                priority = max(0.0, min(1.0, float(values["priority"])))
            except ValueError:
                priority = None

        parsed.entries.append(
            SitemapEntry(
                url=loc,
                lastmod=values.get("lastmod") or None,
                priority=priority
            )
        )

        if len(parsed.entries) >= max_entries:
            break

    return parsed


def extract_robots_sitemaps(robots_text, base_url=None):
    """Return normalized Sitemap: URLs declared in robots.txt text."""
    found = []

    for line in (robots_text or "").splitlines():
        match = _SITEMAP_LINE.match(line.split("#", 1)[0])

        if not match:
            continue

        normalized = normalize_url(match.group(1), base=base_url)

        if normalized and normalized not in found:
            found.append(normalized)

    return found


class SitemapDiscoverer:

    def __init__(
        self,
        fetcher,
        allowlist=None,
        before_request=None,
        max_sitemaps_per_origin=10,
        max_index_depth=2,
        max_urls_per_origin=200,
        max_entries_per_sitemap=50000,
        max_decompressed_bytes=MAX_DECOMPRESSED_BYTES
    ):
        self.fetcher = fetcher
        self.allowlist = allowlist
        self.before_request = before_request
        self.max_sitemaps_per_origin = max_sitemaps_per_origin
        self.max_index_depth = max_index_depth
        self.max_urls_per_origin = max_urls_per_origin
        self.max_entries_per_sitemap = max_entries_per_sitemap
        self.max_decompressed_bytes = max_decompressed_bytes
        self.last_stats = {}

    def _allowed(self, url):
        return self.allowlist is None or self.allowlist.allows(url)

    def _fetch(self, url):
        kwargs = {}

        if self.before_request is not None:
            kwargs["before_request"] = self.before_request

        result = self.fetcher.fetch(url, **kwargs)
        return to_bytes(result.get("body"))

    def _declared_sitemaps(self, origin):
        robots_url = origin + "/robots.txt"

        try:
            data = self._fetch(robots_url)
        except Exception as exc:
            logger.info("robots.txt not readable for %s: %s", origin, exc)
            return []

        text = data.decode("utf-8", errors="replace")
        return extract_robots_sitemaps(text, base_url=robots_url)

    def discover(self, origin_url):
        """Return eligible SitemapEntry objects for one site."""
        origin = origin_of(normalize_url(origin_url) or origin_url)

        stats = {
            "sitemaps_fetched": 0,
            "entries_seen": 0,
            "entries_accepted": 0,
            "errors": 0,
        }
        self.last_stats = stats

        queue = []

        for declared in self._declared_sitemaps(origin):
            if self._allowed(declared):
                queue.append((declared, 0))

        if not queue:
            queue.append((origin + "/sitemap.xml", 0))

        visited = set()
        collected = []
        seen_urls = set()
        collect_limit = self.max_urls_per_origin * 10

        while queue and stats["sitemaps_fetched"] < self.max_sitemaps_per_origin:
            sitemap_url, depth = queue.pop(0)

            if sitemap_url in visited:
                continue

            visited.add(sitemap_url)
            stats["sitemaps_fetched"] += 1

            try:
                data = decompress_if_gzip(
                    self._fetch(sitemap_url),
                    self.max_decompressed_bytes
                )
                parsed = parse_sitemap(data, self.max_entries_per_sitemap)
            except Exception as exc:
                stats["errors"] += 1
                logger.info("Sitemap skipped %s: %s", sitemap_url, exc)
                continue

            for entry in parsed.entries:
                stats["entries_seen"] += 1

                url = normalize_url(entry.url, base=sitemap_url)

                if url is None or not self._allowed(url):
                    continue

                if parsed.kind == "index":
                    if depth + 1 <= self.max_index_depth:
                        queue.append((url, depth + 1))

                    continue

                if (
                    not same_site(url, origin)
                    or not is_crawlable_url(url)
                    or url in seen_urls
                ):
                    continue

                seen_urls.add(url)
                collected.append(
                    SitemapEntry(url, entry.lastmod, entry.priority)
                )

                if len(collected) >= collect_limit:
                    break

            if len(collected) >= collect_limit:
                break

        # Higher priority first; stable for equal / missing priority.
        collected.sort(
            key=lambda e: -(e.priority if e.priority is not None else 0.5)
        )

        accepted = collected[:self.max_urls_per_origin]
        stats["entries_accepted"] = len(accepted)

        return accepted
