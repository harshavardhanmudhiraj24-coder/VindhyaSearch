
import argparse
import json
import logging
import os
import sys
from pathlib import Path

from crawler.worker import VindhyaCrawler
from crawler.allowlist import DomainAllowlist


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def project_path(value):
    """Resolve relative paths from the project root."""
    path = Path(value).expanduser()

    if not path.is_absolute():
        path = PROJECT_ROOT / path

    return str(path.resolve())


def load_seed_urls(seed_file):
    """Load unique HTTP/HTTPS seed URLs from a text file."""
    path = Path(seed_file)

    if not path.exists():
        return []

    if not path.is_file():
        raise ValueError("Seed path is not a file: " + str(path))

    urls = []
    seen = set()

    try:
        with path.open("r", encoding="utf-8-sig") as file:
            for line_number, line in enumerate(file, start=1):
                url = line.strip()

                if not url or url.startswith("#"):
                    continue

                if url not in seen:
                    urls.append(url)
                    seen.add(url)

    except OSError as exc:
        raise ValueError(
            "Could not read seed file: " + str(exc)
        ) from exc

    return urls


def build_parser():
    parser = argparse.ArgumentParser(
        prog="vindhya-crawl",
        description="Vindhya Search student web crawler",
    )

    parser.add_argument(
        "urls",
        nargs="*",
        help="Optional URLs from already approved websites",
    )

    parser.add_argument(
        "--seeds",
        default="data/student_seeds.txt",
        help="Approved student seed URL file",
    )

    parser.add_argument(
        "--no-seeds",
        action="store_true",
        help="Do not enqueue seed URLs (allowlist is still loaded)",
    )

    parser.add_argument(
        "--max-pages",
        type=int,
        default=20,
        help="Maximum pages to process (hard limit: 100)",
    )

    parser.add_argument(
        "--max-depth",
        type=int,
        default=3,
        help="Maximum link depth (hard limit: 3)",
    )

    parser.add_argument(
        "--minimum-delay",
        type=float,
        default=1.0,
        help="Minimum delay between requests in seconds",
    )

    parser.add_argument(
        "--db",
        default="data/vindhya.db",
        help="Shared Vindhya Search index database path",
    )

    parser.add_argument(
        "--frontier",
        default="data/student_frontier.db",
        help="Student URL frontier database path",
    )

    parser.add_argument(
        "--sitemaps",
        action="store_true",
        help="Discover permitted pages from approved-site sitemaps",
    )

    parser.add_argument(
        "--json",
        action="store_true",
        help="Print the crawl report as JSON",
    )

    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.max_pages <= 0:
        parser.error("--max-pages must be greater than zero")

    if args.max_depth < 0:
        parser.error("--max-depth cannot be negative")

    if args.minimum_delay < 0:
        parser.error("--minimum-delay cannot be negative")

    semantic_enabled = os.getenv(
        "VINDHYA_SEMANTIC_ENABLED",
        "0"
    ).strip().lower() in ("1", "true", "yes", "on")

    seed_path = project_path(args.seeds)

    try:
        approved_urls = load_seed_urls(seed_path)

        if not approved_urls:
            parser.error(
                "The student allowlist is empty. "
                "Add approved URLs to: " + seed_path
            )

        allowlist = DomainAllowlist(approved_urls)

    except ValueError as exc:
        parser.error(str(exc))

    seed_urls = [] if args.no_seeds else approved_urls

    for url in args.urls:
        if not allowlist.allows(url):
            parser.error(
                "Manual URL is not approved: " + url
            )

    all_urls = seed_urls + args.urls

    if not all_urls:
        parser.error(
            "No URLs to crawl. Remove --no-seeds or provide "
            "a URL from an approved website."
        )

    index_path = project_path(args.db)
    frontier_path = project_path(args.frontier)

    crawler = None

    try:
        crawler = VindhyaCrawler(
            db_path=index_path,
            frontier_path=frontier_path,
            max_depth=args.max_depth,
            minimum_delay=args.minimum_delay,
            allowlist=allowlist,
            semantic_enabled=semantic_enabled,
            sitemap_discovery=args.sitemaps,
        )

        added = 0

        for url in all_urls:
            try:
                if crawler.add_seed(url):
                    added += 1

            except ValueError as exc:
                print(
                    f"Invalid seed URL {url!r}: {exc}",
                    file=sys.stderr,
                )
                return 2

        if added == 0:
            print(
                "No new seed URLs were added. "
                "The URLs may already exist in the frontier.",
                file=sys.stderr,
            )

        report = crawler.run(max_pages=args.max_pages)

        if args.json:
            print(json.dumps(report, indent=2))

        else:
            print("\n=== VINDHYA STUDENT SEARCH CRAWL REPORT ===")
            print(f"Approved hosts : {len(allowlist)}")
            print(f"Seed file URLs : {len(seed_urls)}")
            print(f"Manual URLs    : {len(args.urls)}")
            print(f"New seeds added: {added}")
            print(f"Pages processed: {report['processed']}")
            print(f"Pages indexed  : {report['indexed']}")
            print(f"Pages failed   : {report['failed']}")
            print(f"Robots skipped : {report['robots_skipped']}")
            print(f"Allowlist skips: {report['allowlist_skipped']}")
            print(
                "External links skipped: "
                f"{report['disallowed_links_skipped']}"
            )
            print(f"Pages deferred : {report['deferred']}")
            print(f"Semantic search: {'enabled' if crawler.semantic_enabled else 'disabled'}")
            print(f"Index database : {index_path}")
            print(f"Frontier DB    : {frontier_path}")

            if report["capped_domains"]:
                print(
                    "Capped domains : "
                    + ", ".join(report["capped_domains"])
                )

            print("\nDomain counts:")
            print(json.dumps(report["domain_counts"], indent=2))

        return 0

    except KeyboardInterrupt:
        print("\nCrawl interrupted by user.", file=sys.stderr)
        return 130

    except Exception:
        logging.exception("Crawler execution failed")
        return 1

    finally:
        if crawler is not None:
            crawler.close()


if __name__ == "__main__":
    raise SystemExit(main())
