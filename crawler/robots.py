import time
import threading
import re

from urllib.parse import (
    urlsplit,
    urlunsplit,
    quote,
    unquote
)
from urllib.robotparser import RobotFileParser

from crawler.fetcher import (
    SafeFetcher,
    FetchError,
    HTTPStatusError
)


class RobotsManager:

    def __init__(
        self,
        user_agent="VindhyaSearchBot",
        cache_seconds=3600,
        timeout=10
    ):
        self.user_agent = user_agent
        self.cache_seconds = cache_seconds

        self.fetcher = SafeFetcher(
            timeout=timeout,
            max_bytes=512 * 1024,
            max_redirects=3,
            accepted_types=("text/plain",)
        )

        self.cache = {}
        self.lock = threading.Lock()

    @staticmethod
    def robots_url(url):
        parts = urlsplit(url)

        return urlunsplit((
            parts.scheme,
            parts.netloc,
            "/robots.txt",
            "",
            ""
        ))

    def _download(self, url):
        try:
            result = self.fetcher.fetch(
                self.robots_url(url)
            )

            return result["body"].decode(
                "utf-8",
                errors="replace"
            )

        except HTTPStatusError as exc:
            if exc.status == 404:
                return ""

            return None

        except FetchError:
            return None

    @staticmethod
    def _longest_match(parser, user_agent, url):
        parts = urlsplit(url)

        path = parts.path or "/"

        if parts.query:
            path += "?" + parts.query

        path = quote(
            path,
            safe="/%?=&;:+,@!$'()*-._~"
        )

        selected_entry = None

        for entry in parser.entries:
            if entry.applies(user_agent):
                selected_entry = entry
                break

        if selected_entry is None:
            selected_entry = parser.default_entry

        if selected_entry is None:
            return True

        matches = []

        for rule in selected_entry.rulelines:

            # RobotFileParser percent-encodes special
            # characters such as *, $, ?, and =.
            # Decode them before interpreting the rule.
            pattern = unquote(rule.path)

            anchored = pattern.endswith("$")

            if anchored:
                pattern = pattern[:-1]

            expression = "^" + re.escape(pattern)

            # Robots wildcard: * matches any sequence.
            expression = expression.replace(
                r"\*",
                ".*"
            )

            if anchored:
                expression += "$"
            else:
                expression += ".*"

            if re.match(expression, path):
                specificity = len(
                    pattern.replace("*", "")
                )

                matches.append((
                    specificity,
                    rule.allowance
                ))

        if not matches:
            return True

        longest = max(
            item[0] for item in matches
        )

        best_rules = [
            item for item in matches
            if item[0] == longest
        ]

        # Allow wins when equally specific rules match.
        return any(
            item[1] for item in best_rules
        )

    def allowed(self, url):
        parts = urlsplit(url)

        origin = (
            parts.scheme,
            parts.netloc.lower()
        )

        now = time.time()

        with self.lock:
            cached = self.cache.get(origin)

            if (
                cached
                and now - cached["time"] < self.cache_seconds
            ):
                parser = cached["parser"]

                if parser is None:
                    return False

                return self._longest_match(
                    parser,
                    self.user_agent,
                    url
                )

        content = self._download(url)

        if content is None:
            parser = None
        else:
            parser = RobotFileParser()
            parser.set_url(self.robots_url(url))
            parser.parse(content.splitlines())

        with self.lock:
            self.cache[origin] = {
                "time": time.time(),
                "parser": parser
            }

        if parser is None:
            return False

        return self._longest_match(
            parser,
            self.user_agent,
            url
        )

    def crawl_delay(self, url):
        parts = urlsplit(url)

        origin = (
            parts.scheme,
            parts.netloc.lower()
        )

        with self.lock:
            cached = self.cache.get(origin)

        if not cached or cached["parser"] is None:
            return 10.0

        parser = cached["parser"]

        delay = parser.crawl_delay(self.user_agent)

        if delay is None:
            delay = parser.crawl_delay("*")

        return max(1.0, float(delay or 1.0))
