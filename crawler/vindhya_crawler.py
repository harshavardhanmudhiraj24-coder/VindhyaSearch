"""VindhyaCrawler 2.0.

Drop-in replacement for the existing crawler module.  Public API is kept:
constructor arguments (new ones are appended and optional), add_seed,
process_url, run, stop, close, the three policy exceptions, the class
limits and every key of the run() report.

New behaviour (all opt-out / opt-in as noted):
  * URLs are normalized before reaching the frontier
  * load_seed_file() reads data/student_seeds.txt
  * optional sitemap discovery (sitemap_discovery=True)
  * metadata extraction, canonical URL handling, duplicate and change
    detection through PageStore; unchanged pages are not re-indexed
  * domain budget counts only NEW pages (updates no longer burn it)
  * non-retryable failures are not retried; interrupts defer the URL
  * links are followed only from accepted pages (see
    follow_links_from_non_accepted)
"""

import logging

from config.database import INDEX_DATABASE_PATH
from frontier.url_frontier import URLFrontier
from crawler.fetcher import (
    SafeFetcher,
    FetchError,
    HTTPStatusError,
    RequestPolicyError
)
from crawler.robots import RobotsManager
from crawler.politeness import PolitenessManager
from crawler.domains import domain_key
from crawler.url_normalizer import (
    is_crawlable_url,
    normalize_url,
    origin_of,
    same_site,
)
from crawler.seeds import DEFAULT_SEED_PATH, load_seeds
from crawler.sitemaps import SitemapDiscoverer
from parser.html_parser import HTMLParser
from parser.metadata import (
    PageMetadata,
    choose_description,
    content_hash,
    extract_metadata,
)
from engine.index import VindhyaIndex
from engine.page_store import PageRecord, PageStore
from content_filter.student_filter import (
    StudentContentFilter,
    FilterDecision
)
from content_filter.moderation_store import ModerationStore


logger = logging.getLogger("vindhya.crawler")

# Preserve the previous behaviour (logging configured on import) without
# overriding an application's own logging setup.
if not logging.getLogger().handlers:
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


class NoIndexableText(FetchError):
    """Page fetched fine but has no text; retrying will not help."""


class VindhyaCrawler:

    HARD_MAX_DEPTH = 3
    HARD_MAX_PAGES = 100
    MAX_PAGES_PER_DOMAIN = 20
    SITEMAP_URLS_PER_DOMAIN = 40

    def __init__(
        self,
        db_path=INDEX_DATABASE_PATH,
        frontier_path="data/frontier.db",
        max_depth=3,
        minimum_delay=1.0,
        allowlist=None,
        moderation_path="data/student_moderation.db",
        semantic_enabled=False,
        # ---- new, all optional ----
        sitemap_discovery=False,
        follow_links_from_non_accepted=False,
        frontier=None,
        fetcher=None,
        robots=None,
        politeness=None,
        parser=None,
        index=None,
        content_filter=None,
        moderation=None,
        page_store=None,
        sitemap_fetcher=None
    ):
        self.frontier = frontier or URLFrontier(frontier_path)

        self.fetcher = fetcher or SafeFetcher(
            timeout=10,
            max_bytes=5 * 1024 * 1024,
            max_redirects=5
        )

        # Sitemaps and robots.txt are not HTML. Keep their MIME policy
        # separate from the HTML page fetcher, while retaining the same
        # SafeFetcher DNS pinning, redirect validation and byte limits.
        if sitemap_fetcher is not None:
            self.sitemap_fetcher = sitemap_fetcher
        elif fetcher is not None:
            # Dependency-injected fetchers are normally test fakes.
            self.sitemap_fetcher = self.fetcher
        else:
            self.sitemap_fetcher = SafeFetcher(
                timeout=10,
                max_bytes=5 * 1024 * 1024,
                max_redirects=5,
                accepted_types=(
                    "text/plain",
                    "application/xml",
                    "text/xml",
                    "application/gzip",
                    "application/x-gzip",
                    "application/octet-stream"
                )
            )

        self.robots = robots or RobotsManager(
            user_agent="VindhyaSearchBot"
        )

        self.politeness = politeness or PolitenessManager(
            minimum_delay=minimum_delay
        )

        self.parser = parser or HTMLParser(
            max_links=100
        )

        self.index = index or VindhyaIndex(db_path)

        self.semantic_enabled = False

        if semantic_enabled and index is None:
            try:
                from engine.semantic_index import SemanticIndex

                self.index.semantic_index = SemanticIndex(
                    self.index.db
                )

                self.semantic_enabled = True

                logger.info(
                    "Crawler multilingual semantic indexing enabled."
                )

            except Exception:
                self.index.semantic_index = None

                logger.exception(
                    "Semantic indexing could not start. "
                    "Continuing with BM25 indexing."
                )

        self.content_filter = content_filter or StudentContentFilter()

        self.moderation = moderation or ModerationStore(
            moderation_path
        )

        # Same SQLite file as the index unless injected.
        self.page_store = page_store or PageStore(db_path)

        self.max_depth = max(
            0,
            min(int(max_depth), self.HARD_MAX_DEPTH)
        )

        self.allowlist = allowlist
        self.sitemap_discovery = sitemap_discovery
        self.follow_links_from_non_accepted = follow_links_from_non_accepted
        self.disallowed_links_skipped = 0
        self.invalid_links_skipped = 0
        self.known_links_skipped = 0
        self.canonical_rejected = 0
        self.sitemap_urls_added = 0
        self.running = False
        self._seed_origins = set()
        self._sitemaps = None

    @staticmethod
    def domain_key(url):
        return domain_key(url)

    # ------------------------------------------------------------ seeds

    def add_seed(self, url, depth=0):
        normalized = normalize_url(url)

        if normalized is None:
            raise ValueError("Invalid seed URL: " + str(url))

        if self.allowlist is not None:
            if not self.allowlist.allows(normalized):
                raise ValueError(
                    "Seed website is not approved: " + str(url)
                )

        self._seed_origins.add(origin_of(normalized))

        return self.frontier.add(normalized, depth)

    def load_seed_file(self, path=DEFAULT_SEED_PATH):
        """Load, validate, normalize and de-duplicate approved seeds."""
        result = load_seeds(path, self.allowlist)
        added = 0

        for seed in result.seeds:
            if self.add_seed(seed):
                added += 1

        for line_no, text, reason in result.rejected:
            logger.warning(
                "Seed line %s rejected (%s): %s", line_no, reason, text
            )

        return {
            "valid": len(result.seeds),
            "added": added,
            "duplicates": result.duplicates,
            "rejected": len(result.rejected)
        }

    # --------------------------------------------------------- requests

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

        # Refreshing an already indexed page never consumes new budget.
        if (
            current_count >= self.MAX_PAGES_PER_DOMAIN
            and not self.page_store.is_known(url)
        ):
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

    def _before_sitemap_request(self, url):
        """Policy for robots.txt / sitemap fetches (no page budget)."""
        if (
            self.allowlist is not None
            and not self.allowlist.allows(url)
        ):
            raise AllowlistDenied("Website is not approved: " + url)

        # robots.txt itself is always fetchable (RFC 9309).
        if not url.rstrip("/").endswith("/robots.txt"):
            if not self.robots.allowed(url):
                raise RobotsDenied("Blocked by robots.txt: " + url)

        self.politeness.wait(
            url,
            crawl_delay=self.robots.crawl_delay(url)
        )

    # ---------------------------------------------------------- sitemaps

    def discover_sitemaps(self):
        """Queue eligible sitemap URLs for every known seed origin."""
        if self._sitemaps is None:
            self._sitemaps = SitemapDiscoverer(
                fetcher=self.sitemap_fetcher,
                allowlist=self.allowlist,
                before_request=self._before_sitemap_request,
                max_urls_per_origin=self.SITEMAP_URLS_PER_DOMAIN
            )

        depth = min(1, self.max_depth)
        added = 0

        for origin in sorted(self._seed_origins):
            try:
                entries = self._sitemaps.discover(origin)
            except Exception as exc:
                logger.warning(
                    "Sitemap discovery failed for %s: %s", origin, exc
                )
                continue

            for entry in entries:
                try:
                    robots_ok = self.robots.allowed(entry.url)
                except Exception:
                    robots_ok = False

                if not robots_ok or self.page_store.is_known(entry.url):
                    continue

                if self.frontier.add(entry.url, depth):
                    added += 1

        self.sitemap_urls_added += added
        logger.info("Sitemap discovery queued %s URLs", added)

        return added

    # ------------------------------------------------------------- links

    def _discover_links(self, links, depth):
        for link in links:
            normalized = normalize_url(link)

            if normalized is None or not is_crawlable_url(normalized):
                self.invalid_links_skipped += 1
                continue

            if (
                self.allowlist is not None
                and not self.allowlist.allows(normalized)
            ):
                self.disallowed_links_skipped += 1

                logger.info(
                    "Blocked unapproved discovered link: %s",
                    normalized
                )

                continue

            if self.page_store.is_known(normalized):
                self.known_links_skipped += 1
                continue

            added = self.frontier.add(
                normalized,
                depth + 1
            )

            if added:
                logger.info(
                    "Discovered approved link: %s",
                    normalized
                )

    # ----------------------------------------------------------- canonical

    def _resolve_canonical(self, meta, final_url):
        """Trust a declared canonical only when it is safe to index under."""
        normalized_final = normalize_url(final_url) or final_url
        candidate = meta.canonical_url

        if not candidate or candidate == normalized_final:
            return normalized_final

        try:
            trusted = (
                same_site(candidate, normalized_final)
                and is_crawlable_url(candidate)
                and (
                    self.allowlist is None
                    or self.allowlist.allows(candidate)
                )
                and self.robots.allowed(candidate)
            )
        except Exception:
            trusted = False

        if not trusted:
            self.canonical_rejected += 1
            return normalized_final

        return candidate

    # ------------------------------------------------------------ process

    @staticmethod
    def _as_text(body):
        if isinstance(body, (bytes, bytearray)):
            return bytes(body).decode("utf-8", errors="replace")

        return body or ""

    def process_url(
        self,
        url,
        depth,
        domain_counts
    ):
        logger.info("Processing: %s", url)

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

        try:
            meta = extract_metadata(self._as_text(result["body"]), final_url)
        except Exception:
            meta = PageMetadata()

        title = parsed.get("title", "") or meta.title
        body = parsed.get("body", "")
        links = parsed.get("links", [])

        description = (
            parsed.get("description", "")
            or meta.meta_description
        )
        headings = parsed.get("headings", []) or meta.headings

        status = None

        if meta.noindex:
            decision = "noindex"

            logger.info("Skipped (robots meta noindex): %s", final_url)

        elif parsed.get("is_javascript_shell", False):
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

            logger.info(
                "JavaScript shell sent for review: %s",
                final_url
            )

        else:
            if not body.strip():
                raise NoIndexableText(
                    "Page contains no indexable text"
                )

            classification = self.content_filter.classify(
                title=title,
                description=description,
                headings=headings,
                body=body
            )

            decision = classification["decision"]

        canonical = normalize_url(final_url) or final_url

        if decision == FilterDecision.ACCEPT.value:
            canonical = self._resolve_canonical(meta, final_url)
            status = self._index_accepted(
                requested_url=url,
                final_url=final_url,
                canonical=canonical,
                meta=meta,
                title=title,
                description=description,
                headings=headings,
                body=body
            )

        elif decision != "noindex":
            self.moderation.record(
                url=final_url,
                title=title,
                decision=decision,
                reason=classification["reason"],
                matched_terms=classification["matched_terms"]
            )

            logger.info(
                "%s: %s",
                decision,
                final_url
            )

        # Accepted and review pages may lead to useful student resources.
        # Rejected pages are followed only when explicitly opted in.
        # noindex pages are never followed, even when opt-in is enabled.
        may_follow = (
            decision in (
                FilterDecision.ACCEPT.value,
                FilterDecision.REVIEW.value,
            )
            or (
                decision == FilterDecision.REJECT.value
                and self.follow_links_from_non_accepted
            )
        )

        if depth < self.max_depth and may_follow and not meta.nofollow:
            self._discover_links(
                links,
                depth
            )

        self.frontier.mark(url, "done")

        return {
            "domain": self.domain_key(canonical),
            "decision": decision,
            "status": status
        }

    def _index_accepted(
        self,
        requested_url,
        final_url,
        canonical,
        meta,
        title,
        description,
        headings,
        body
    ):
        description, source = choose_description(
            description,
            meta.og_description,
            body,
            title
        )

        digest = content_hash(title, description, headings, body)

        record = PageRecord(
            canonical_url=canonical,
            final_url=final_url,
            content_hash=digest,
            title=title,
            description=description,
            description_source=source,
            headings=list(headings),
            lang=meta.lang,
            body_length=len(body),
            aliases=[requested_url, final_url]
        )

        status = self.page_store.classify(canonical, digest)

        if status == "new":
            twins = [
                other
                for other in self.page_store.find_by_hash(digest, canonical)
                if self.domain_key(other) == self.domain_key(canonical)
            ]

            if twins:
                for alias in {canonical, requested_url, final_url}:
                    self.page_store.add_alias(alias, twins[0])

                logger.info(
                    "Duplicate content, aliased %s -> %s",
                    canonical,
                    twins[0]
                )

                return "duplicate"

        if status != "unchanged":
            # Index first; metadata is written only after indexing succeeds,
            # so a failure leaves the old hash in place and the page is
            # simply retried (index_document must be replace-by-URL).
            parts = [p for p in [description, ", ".join(headings[:6]), body] if p]
            compact_text = " ".join(parts)
            self.index.index_document(
                canonical,
                title,
                compact_text
            )

        status = self.page_store.upsert(record)

        logger.info(
            "ACCEPTED (%s): %s",
            status,
            canonical
        )

        return status

    # ---------------------------------------------------------------- run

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
        attempts = 0
        indexed = 0
        accepted = 0
        rejected = 0
        review = 0
        failed = 0
        non_retryable = 0
        robots_skipped = 0
        allowlist_skipped = 0
        deferred = 0
        noindex_skipped = 0
        counts = {"new": 0, "updated": 0, "unchanged": 0, "duplicate": 0}

        domain_counts = self._load_domain_counts()

        capped_domains = {
            domain
            for domain, count in domain_counts.items()
            if count >= self.MAX_PAGES_PER_DOMAIN
        }

        deferred_urls = set()

        logger.info(
            "Vindhya student crawler started. Maximum pages: %s",
            max_pages
        )

        try:
            if self.sitemap_discovery:
                try:
                    self.discover_sitemaps()
                except Exception:
                    logger.exception(
                        "Sitemap discovery failed; continuing with the "
                        "existing frontier."
                    )

            while (
                self.running
                and attempts < max_pages
            ):
                claimed = self.frontier.claim(
                    limit=1,
                    exclude_domains=capped_domains,
                    exclude_urls=deferred_urls
                )

                if not claimed:
                    logger.info(
                        "No eligible URLs remaining."
                    )
                    break

                url, depth = claimed[0]

                if depth > self.max_depth:
                    self.frontier.mark(url, "done")
                    continue

                processed += 1
                attempts += 1

                try:
                    result = self.process_url(
                        url,
                        depth,
                        domain_counts
                    )

                    decision = result["decision"]
                    final_domain = result["domain"]
                    status = result.get("status")

                    if decision == FilterDecision.ACCEPT.value:
                        accepted += 1

                        if status in counts:
                            counts[status] += 1

                        if status in ("new", "updated"):
                            indexed += 1

                        if status == "new":
                            domain_counts[final_domain] = (
                                domain_counts.get(final_domain, 0) + 1
                            )

                            if (
                                domain_counts[final_domain]
                                >= self.MAX_PAGES_PER_DOMAIN
                            ):
                                capped_domains.add(final_domain)

                                logger.warning(
                                    "Domain page limit reached: %s",
                                    final_domain
                                )

                    elif decision == FilterDecision.REJECT.value:
                        rejected += 1

                    elif decision == "noindex":
                        noindex_skipped += 1

                    else:
                        review += 1

                except AllowlistDenied as exc:
                    allowlist_skipped += 1

                    self.frontier.mark(url, "done")

                    logger.warning(
                        "Student allowlist skipped URL: %s",
                        exc
                    )

                except RobotsDenied as exc:
                    robots_skipped += 1

                    self.frontier.mark(url, "done")

                    logger.info(
                        "Robots policy skipped URL: %s",
                        exc
                    )

                except DomainBudgetExceeded as exc:
                    deferred += 1
                    attempts -= 1  # deferrals do not use the page budget
                    deferred_urls.add(url)

                    self.frontier.defer(
                        url,
                        reason=str(exc)
                    )

                    logger.info(
                        "Deferred URL due to domain limit: %s",
                        exc
                    )

                except KeyboardInterrupt:
                    self.frontier.defer(
                        url,
                        reason="interrupted"
                    )
                    raise

                except (RequestPolicyError, NoIndexableText) as exc:
                    # Policy refusals and empty pages will not improve on
                    # retry, so they are not retried.
                    failed += 1
                    non_retryable += 1

                    logger.error(
                        "Failed (not retryable): %s | %s",
                        url,
                        exc
                    )

                    self.frontier.fail(
                        url,
                        error=str(exc),
                        retryable=False
                    )

                except HTTPStatusError as exc:
                    failed += 1
                    is_perm = exc.status in (401, 403, 404, 410, 451)
                    if is_perm:
                        non_retryable += 1
                    logger.error("Failed%s: %s - %s", " (not retryable)" if is_perm else "", url, exc)
                    self.frontier.fail(url, error=str(exc), retryable=not is_perm)

                except Exception as exc:
                    failed += 1

                    logger.error(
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
            "moderation_counts": self.moderation.get_counts(),
            # new keys
            "new": counts["new"],
            "updated": counts["updated"],
            "unchanged": counts["unchanged"],
            "duplicates": counts["duplicate"],
            "noindex_skipped": noindex_skipped,
            "non_retryable_failures": non_retryable,
            "sitemap_urls_added": self.sitemap_urls_added,
            "canonical_rejected": self.canonical_rejected,
            "invalid_links_skipped": self.invalid_links_skipped,
            "known_links_skipped": self.known_links_skipped
        }

        logger.info(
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
        self.page_store.close()
