import time
import threading
import math
from urllib.parse import urlsplit


class PolitenessManager:

    def __init__(self, minimum_delay=1.0):
        self.minimum_delay = max(1.0, float(minimum_delay))

        self.next_allowed = {}
        self.lock = threading.Lock()

    @staticmethod
    def get_origin(url):
        parts = urlsplit(url)

        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError("Invalid URL")

        return (
            parts.scheme.lower(),
            parts.netloc.lower()
        )

    def wait(self, url, crawl_delay=1.0):
        origin = self.get_origin(url)

        try:
            delay = float(crawl_delay)
        except (TypeError, ValueError):
            delay = self.minimum_delay

        if not math.isfinite(delay):
            delay = self.minimum_delay

        delay = max(self.minimum_delay, delay)

        with self.lock:
            now = time.monotonic()

            scheduled_time = max(
                now,
                self.next_allowed.get(origin, now)
            )

            self.next_allowed[origin] = scheduled_time + delay

        wait_time = scheduled_time - time.monotonic()

        if wait_time > 0:
            time.sleep(wait_time)

    def reset(self, url):
        origin = self.get_origin(url)

        with self.lock:
            self.next_allowed.pop(origin, None)

    def clear(self):
        with self.lock:
            self.next_allowed.clear()
