"""In-memory fakes for the crawler's collaborators."""

from html.parser import HTMLParser as _Std
from urllib.parse import urljoin

from crawler.domains import domain_key
from crawler.fetcher import FetchError, RequestPolicyError
from crawler.url_normalizer import site_of
from content_filter.student_filter import FilterDecision
from engine.page_store import PageStore


def page(
    title="Page",
    text="This is a long enough sentence about student learning resources.",
    links=(),
    head="",
    body_attrs=""
):
    anchors = "".join('<a href="%s">link</a>' % href for href in links)

    return (
        "<html lang=\"en\"><head><title>%s</title>%s</head>"
        "<body %s><h1>%s</h1><p>%s</p>%s</body></html>"
        % (title, head, body_attrs, title, text, anchors)
    )


class FakeAllowlist:

    def __init__(self, sites):
        self.sites = set(sites)

    def allows(self, url):
        return site_of(url) in self.sites


class FakeRobots:

    def __init__(self, disallowed=()):
        self.disallowed = list(disallowed)
        self.checked = []

    def allowed(self, url):
        self.checked.append(url)
        return not any(url.startswith(prefix) for prefix in self.disallowed)

    def crawl_delay(self, url):
        return 0


class FakePoliteness:

    def __init__(self):
        self.waits = []

    def wait(self, url, crawl_delay=None):
        self.waits.append(url)


class FakeFetcher:
    """pages: url -> str/bytes body, or dict(body=..., redirect_to=...)."""

    def __init__(self, pages=None):
        self.pages = dict(pages or {})
        self.fetched = []
        self.raise_on = {}

    def fetch(self, url, before_request=None):
        self.fetched.append(url)

        if url in self.raise_on:
            raise self.raise_on[url]

        hops = [url]
        entry = self.pages.get(url)

        while isinstance(entry, dict) and "redirect_to" in entry:
            hops.append(entry["redirect_to"])
            entry = self.pages.get(entry["redirect_to"])

        for hop in hops:
            if before_request is not None:
                before_request(hop)

        if entry is None:
            raise FetchError("HTTP 404: " + url)

        body = entry["body"] if isinstance(entry, dict) else entry

        return {"url": hops[-1], "body": body}


class _Links(_Std):

    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.links = []
        self.text = []
        self.title = ""
        self.description = ""
        self.headings = []
        self._tag = None
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)

        if tag in ("script", "style"):
            self._skip += 1
        elif tag == "a" and attrs.get("href"):
            self.links.append(urljoin(self.base, attrs["href"]))
        elif tag == "meta" and attrs.get("name") == "description":
            self.description = attrs.get("content", "")

        self._tag = tag

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip = max(0, self._skip - 1)

        self._tag = None

    def handle_data(self, data):
        if self._skip:
            return

        if self._tag == "title":
            self.title += data
        elif self._tag in ("h1", "h2", "h3"):
            self.headings.append(data.strip())
            self.text.append(data)
        elif self._tag in ("p", "li", "div", "span"):
            self.text.append(data)


class FakeParser:

    def parse(self, body, url):
        html = body.decode("utf-8") if isinstance(body, bytes) else body
        collector = _Links(url)
        collector.feed(html)

        return {
            "title": collector.title.strip(),
            "body": " ".join(collector.text).strip(),
            "links": collector.links,
            "description": collector.description,
            "headings": collector.headings,
            "is_javascript_shell": "data-js-shell" in html,
        }


class FakeIndex:

    def __init__(self, preloaded=()):
        self.docs = {url: ("", "") for url in preloaded}
        self.calls = []
        self.fail_for = set()
        self.closed = False
        self.db = None

    def index_document(self, url, title, body):
        self.calls.append(url)

        if url in self.fail_for:
            raise RuntimeError("index write failed")

        self.docs[url] = (title, body)

    def get_document_urls(self):
        return list(self.docs)

    def close(self):
        self.closed = True


class FakeFilter:

    def classify(self, title="", description="", headings=(), body=""):
        if "FORBIDDEN" in body:
            decision = FilterDecision.REJECT.value
        elif "UNSURE" in body:
            decision = FilterDecision.REVIEW.value
        else:
            decision = FilterDecision.ACCEPT.value

        return {"decision": decision, "reason": "fake", "matched_terms": []}


class FakeModeration:

    def __init__(self):
        self.records = []
        self.closed = False

    def record(self, **kwargs):
        self.records.append(kwargs)

    def get_counts(self):
        counts = {}

        for item in self.records:
            counts[item["decision"]] = counts.get(item["decision"], 0) + 1

        return counts

    def close(self):
        self.closed = True


class FakeFrontier:

    def __init__(self):
        self.items = {}
        self.failures = []
        self.closed = False

    def add(self, url, depth=0):
        if url in self.items:
            return False

        self.items[url] = {"depth": depth, "status": "pending"}
        return True

    def claim(self, limit=1, exclude_domains=(), exclude_urls=()):
        for url, item in self.items.items():
            if (
                item["status"] == "pending"
                and url not in exclude_urls
                and domain_key(url) not in exclude_domains
            ):
                item["status"] = "claimed"
                return [(url, item["depth"])]

        return []

    def mark(self, url, status):
        self.items[url]["status"] = status

    def defer(self, url, reason=""):
        self.items[url]["status"] = "deferred"

    def fail(self, url, error="", retryable=True):
        self.items[url]["status"] = "retry" if retryable else "failed"
        self.failures.append((url, error, retryable))

    def close(self):
        self.closed = True

    def status(self, url):
        return self.items[url]["status"]


def build_crawler(pages, sites=("a.edu", "b.edu"), **overrides):
    from crawler.vindhya_crawler import VindhyaCrawler

    parts = {
        "frontier": FakeFrontier(),
        "fetcher": FakeFetcher(pages),
        "robots": FakeRobots(),
        "politeness": FakePoliteness(),
        "parser": FakeParser(),
        "index": FakeIndex(),
        "content_filter": FakeFilter(),
        "moderation": FakeModeration(),
        "page_store": PageStore(":memory:"),
    }
    options = {
        "allowlist": FakeAllowlist(sites),
        "max_depth": 2,
    }

    for key, value in overrides.items():
        if key in parts:
            parts[key] = value
        else:
            options[key] = value

    crawler = VindhyaCrawler(**parts, **options)
    crawler.parts = parts
    return crawler
