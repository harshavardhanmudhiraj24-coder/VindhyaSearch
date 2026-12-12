"""URL normalization and safety helpers for Vindhya Search.

Single canonicalization point used by seeds, discovered links, sitemap
entries and canonical-URL handling.  Pure functions, no network access.
"""

import ipaddress
import posixpath
import re
from collections import Counter
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

MAX_URL_LENGTH = 2048
ALLOWED_SCHEMES = {"http", "https"}
DEFAULT_PORTS = {"http": 80, "https": 443}

TRACKING_PARAMS = {
    "fbclid", "gclid", "msclkid", "mc_cid", "mc_eid",
    "igshid", "yclid", "_ga", "ref_src",
}
TRACKING_PREFIXES = ("utm_",)

SKIPPABLE_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".ico", ".bmp",
    ".mp3", ".mp4", ".avi", ".mov", ".wav", ".webm",
    ".zip", ".gz", ".tar", ".rar", ".7z", ".exe", ".dmg", ".apk",
    ".css", ".js", ".json", ".xml", ".woff", ".woff2", ".ttf",
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
}

_CONTROL_CHARS = re.compile(r"[\x00-\x20\x7f]")
_PCT = re.compile(r"%[0-9a-fA-F]{2}")
_UNSAFE_SUFFIXES = (".local", ".localhost", ".internal", ".lan", ".home")

MAX_PATH_SEGMENTS = 12
MAX_SEGMENT_REPEATS = 3
MAX_QUERY_PARAMS = 8


def _host_is_unsafe(host):
    if host == "localhost" or host.endswith(_UNSAFE_SUFFIXES):
        return True
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return False
    return not ip.is_global


def normalize_url(url, base=None):
    """Return the canonical form of ``url`` or ``None`` if it is unusable.

    - resolves relative URLs against ``base``
    - lowercases scheme and host, IDNA-encodes the host
    - drops fragments, userinfo and default ports
    - collapses duplicate slashes and dot segments
    - removes tracking parameters and sorts the query string
    - rejects non-http(s) schemes, localhost / private IP literals
    """
    if not isinstance(url, str):
        return None

    url = url.strip()

    if not url or _CONTROL_CHARS.search(url):
        return None

    try:
        if base:
            url = urljoin(base, url)

        if len(url) > MAX_URL_LENGTH:
            return None

        parts = urlsplit(url)
        scheme = parts.scheme.lower()

        if scheme not in ALLOWED_SCHEMES:
            return None

        if parts.username is not None or parts.password is not None:
            return None

        host = parts.hostname
        port = parts.port
    except ValueError:
        return None

    if not host:
        return None

    host = host.lower().rstrip(".")

    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        return None

    if not host or _host_is_unsafe(host):
        return None

    netloc = "[" + host + "]" if ":" in host else host

    if port is not None and port != DEFAULT_PORTS[scheme]:
        netloc += ":" + str(port)

    path = parts.path or "/"
    path = re.sub(r"/{2,}", "/", path)
    path = _PCT.sub(lambda m: m.group(0).upper(), path)

    had_trailing_slash = path.endswith("/")
    path = posixpath.normpath(path)

    if path == ".":
        path = "/"

    if not path.startswith("/"):
        path = "/" + path

    if had_trailing_slash and path != "/":
        path += "/"

    pairs = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if key.lower() not in TRACKING_PARAMS
        and not key.lower().startswith(TRACKING_PREFIXES)
    ]
    pairs.sort()
    query = urlencode(pairs)

    return urlunsplit((scheme, netloc, path, query, ""))


def has_skippable_extension(url):
    path = urlsplit(url).path.lower()
    dot = path.rfind(".")

    if dot == -1 or "/" in path[dot:]:
        return False

    return path[dot:] in SKIPPABLE_EXTENSIONS


def looks_like_crawler_trap(url):
    """Heuristic for infinite URL spaces (calendars, repeated segments)."""
    parts = urlsplit(url)
    segments = [s for s in parts.path.split("/") if s]

    if len(segments) > MAX_PATH_SEGMENTS:
        return True

    if segments and max(Counter(segments).values()) >= MAX_SEGMENT_REPEATS:
        return True

    if len(parse_qsl(parts.query, keep_blank_values=True)) > MAX_QUERY_PARAMS:
        return True

    return False


def is_crawlable_url(url):
    """True when a normalized URL is worth fetching as an HTML page."""
    return not has_skippable_extension(url) and not looks_like_crawler_trap(url)


def site_of(url):
    """Hostname without a leading 'www.' (for same-site comparison)."""
    host = (urlsplit(url).hostname or "").lower()

    if host.startswith("www."):
        host = host[4:]

    return host


def same_site(first, second):
    return bool(site_of(first)) and site_of(first) == site_of(second)


def origin_of(url):
    parts = urlsplit(url)
    return parts.scheme + "://" + parts.netloc
