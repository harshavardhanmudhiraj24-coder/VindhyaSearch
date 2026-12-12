
import logging

from config.database import INDEX_DATABASE_PATH
from frontier.url_frontier import URLFrontier
from crawler.fetcher import (
    SafeFetcher,
    FetchError,
    RequestPolicyError
)
from crawler.robots import RobotsManager
from crawler.politeness import PolitenessManager
from crawler.domains import domain_key
from parser.html_parser import HTMLParser
from engine.index import VindhyaIndex
from content_filter.student_filter import (
    StudentContentFilter,
    FilterDecision
)
from content_filter.moderation_store import ModerationStore


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)


class RobotsDenied(RequestPolicyError):
    pass


class DomainBudgetExceeded(RequestPolicyError):
    pass


class AllowlistDenied(RequestPolicyError):
    pass


class VindhyaCrawler:

    HARD_MAX_DEPTH = 3
    HARD_MAX_PAGES = 100
    MAX_PAGES_PER_DOMAIN = 20

    def __init__(
        self,
        db_path=INDEX_DATABASE_PATH,
        frontier_path="data/frontier.db",
        max_depth=3,
        minimum_delay=1.0,
        allowlist=None,
        moderation_path="data/student_moderation.db",
        semantic_enabled=False
    ):
        self.frontier = URLFrontier(frontier_path)

        self.fetcher = SafeFetcher(
            timeout=10,
            max_bytes=5 * 1024 * 1024,
            max_redirects=5
        )

        self.robots = RobotsManager(
            user_agent="VindhyaSearchBot"
        )

        self.politeness = PolitenessManager(
            minimum_delay=minimum_delay
        )

        self.parser = HTMLParser(
            max_links=100
        )

        self.index = VindhyaIndex(db_path)

        self.semantic_enabled = False

        if semantic_enabled:
            try:
                from engine.semantic_index import SemanticIndex

                self.index.semantic_index = SemanticIndex(
                    self.index.db
                )

                self.semantic_enabled = True

                logging.info(
                    "Crawler multilingual semantic indexing enabled."
                )

            except Exception:
                self.index.semantic_index = None

                logging.exception(
                    "Semantic indexing could not start. "
                    "Continuing with BM25 indexing."
                )

        self.content_filter = StudentContentFilter()

        self.moderation = ModerationStore(
            moderation_path
        )

        self.max_depth = max(
            0,
            min(int(max_depth), self.HARD_MAX_DEPTH)
        )

        self.allowlist = allowlist
        self.disallowed_links_skipped = 0
        self.running = False

    @staticmethod
    def domain_key(url):
        return domain_key(url)

    def add_seed(self, url, depth=0):
        if self.allowlist is not None:
            if not self.allowlist.allows(url):
                raise ValueError(
                    "Seed website is not approved: " + str(url)
                )

        return self.frontier.add(url, depth)

    def _before_request(
        self,
        url,
        domain_counts,
        request_domains
    ):
        if (
            self.allowlist is not None
            and not self.allowlist.allows(url)
        ):
            raise AllowlistDenied(
                "Website is not approved for student search: "
                + url
            )

        domain = self.domain_key(url)

        current_count = domain_counts.get(domain, 0)

        if current_count >= self.MAX_PAGES_PER_DOMAIN:
            raise DomainBudgetExceeded(
                "Domain page limit reached: " + domain
            )

        if not self.robots.allowed(url):
            raise RobotsDenied(
                "Blocked by robots.txt: " + url
            )

        delay = self.robots.crawl_delay(url)

        self.politeness.wait(
            url,
            crawl_delay=delay
        )

        request_domains.add(domain)

    def _discover_links(self, links, depth):
        for link in links:

            if (
                self.allowlist is not None
                and not self.allowlist.allows(link)
            ):
                self.disallowed_links_skipped += 1

                logging.info(
                    "Blocked unapproved discovered link: %s",
                    link
                )

                continue

            added = self.frontier.add(
                link,
                depth + 1
            )

            if added:
                logging.info(
                    "Discovered approved link: %s",
                    link
                )

    def process_url(
        self,
        url,
        depth,
        domain_counts
    ):
        logging.info("Processing: %s", url)

        request_domains = set()

        result = self.fetcher.fetch(
            url,
            before_request=lambda target: self._before_request(
                target,
                domain_counts,
                request_domains
            )
        )

        final_url = result["url"]

        if (
            self.allowlist is not None
            and not self.allowlist.allows(final_url)
        ):
            raise AllowlistDenied(
                "Final website is not approved: " + final_url
            )

        parsed = self.parser.parse(
            result["body"],
            final_url
        )

        title = parsed.get("title", "")
        body = parsed.get("body", "")
        links = parsed.get("links", [])

        description = parsed.get("description", "")
        headings = parsed.get("headings", [])

        if parsed.get("is_javascript_shell", False):
            decision = FilterDecision.REVIEW.value

            classification = {
                "decision": decision,
                "reason": (
                    "JavaScript-rendered page detected. "
                    "Main content could not be extracted "
                    "from the returned HTML."
                ),
                "matched_terms": []
            }

            logging.info(
                "JavaScript shell sent for review: %s",
                final_url
            )

        else:
            if not body.strip():
                raise FetchError(
                    "Page contains no indexable text"
                )

            classification = self.content_filter.classify(
                title=title,
                description=description,
                headings=headings,
                body=body
            )

            decision = classification["decision"]

        if decision == FilterDecision.ACCEPT.value:

            self.index.index_document(
                final_url,
                title,
                body
            )

            logging.info(
                "ACCEPTED and indexed: %s",
                final_url
            )

        else:

            self.moderation.record(
                url=final_url,
                title=title,
                decision=decision,
                reason=classification["reason"],
                matched_terms=classification["matched_terms"]
            )

            logging.info(
                "%s: %s",
                decision,
                final_url
            )

        if depth < self.max_depth:
            self._discover_links(
                links,
                depth
            )

        self.frontier.mark(url, "done")

        return {
            "domain": self.domain_key(final_url),
            "decision": decision
        }

    def _load_domain_counts(self):
        domain_counts = {}

        if not hasattr(self, "index"):
            return domain_counts

        for indexed_url in self.index.get_document_urls():
            domain = self.domain_key(indexed_url)

            domain_counts[domain] = (
                domain_counts.get(domain, 0) + 1
            )

        return domain_counts

    def run(self, max_pages=20):
        try:
            max_pages = int(max_pages)
        except (TypeError, ValueError):
            raise ValueError(
                "max_pages must be a positive integer"
            )

        if max_pages <= 0:
            raise ValueError(
                "max_pages must be a positive integer"
            )

        max_pages = min(
            max_pages,
            self.HARD_MAX_PAGES
        )

        self.running = True

        processed = 0
        indexed = 0
        accepted = 0
        rejected = 0
        review = 0
        failed = 0
        robots_skipped = 0
        allowlist_skipped = 0
        deferred = 0

        domain_counts = self._load_domain_counts()

        capped_domains = {
            domain
            for domain, count in domain_counts.items()
            if count >= self.MAX_PAGES_PER_DOMAIN
        }

        deferred_urls = set()

        logging.info(
            "Vindhya student crawler started. Maximum pages: %s",
            max_pages
        )

        try:
            while (
                self.running
                and processed < max_pages
            ):
                claimed = self.frontier.claim(
                    limit=1,
                    exclude_domains=capped_domains,
                    exclude_urls=deferred_urls
                )

                if not claimed:
                    logging.info(
                        "No eligible URLs remaining."
                    )
                    break

                url, depth = claimed[0]

                if depth > self.max_depth:
                    self.frontier.mark(url, "done")
                    continue

                processed += 1

                try:
                    result = self.process_url(
                        url,
                        depth,
                        domain_counts
                    )

                    decision = result["decision"]
                    final_domain = result["domain"]

                    if decision == FilterDecision.ACCEPT.value:
                        accepted += 1
                        indexed += 1

                        domain_counts[final_domain] = (
                            domain_counts.get(final_domain, 0) + 1
                        )

                        if (
                            domain_counts[final_domain]
                            >= self.MAX_PAGES_PER_DOMAIN
                        ):
                            capped_domains.add(final_domain)

                            logging.warning(
                                "Domain page limit reached: %s",
                                final_domain
                            )

                    elif decision == FilterDecision.REJECT.value:
                        rejected += 1

                    else:
                        review += 1

                except AllowlistDenied as exc:
                    allowlist_skipped += 1

                    self.frontier.mark(url, "done")

                    logging.warning(
                        "Student allowlist skipped URL: %s",
                        exc
                    )

                except RobotsDenied as exc:
                    robots_skipped += 1

                    self.frontier.mark(url, "done")

                    logging.info(
                        "Robots policy skipped URL: %s",
                        exc
                    )

                except DomainBudgetExceeded as exc:
                    deferred += 1
                    deferred_urls.add(url)

                    self.frontier.defer(
                        url,
                        reason=str(exc)
                    )

                    logging.info(
                        "Deferred URL due to domain limit: %s",
                        exc
                    )

                except Exception as exc:
                    failed += 1

                    logging.error(
                        "Failed: %s | %s",
                        url,
                        exc
                    )

                    self.frontier.fail(
                        url,
                        error=str(exc),
                        retryable=True
                    )

        finally:
            self.running = False

        report = {
            "processed": processed,
            "indexed": indexed,
            "accepted": accepted,
            "rejected": rejected,
            "review": review,
            "failed": failed,
            "robots_skipped": robots_skipped,
            "allowlist_skipped": allowlist_skipped,
            "disallowed_links_skipped": (
                self.disallowed_links_skipped
            ),
            "deferred": deferred,
            "domain_counts": domain_counts,
            "capped_domains": sorted(capped_domains),
            "moderation_counts": self.moderation.get_counts()
        }

        logging.info(
            "Crawler finished: %s",
            report
        )

        return report

    def stop(self):
        self.running = False

    def close(self):
        self.frontier.close()
        self.index.close()
        self.moderation.close()
