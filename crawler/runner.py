
import argparse
import json
import logging
import sys
from pathlib import Path

from crawler.worker import VindhyaCrawler


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def project_path(value):
    """Resolve relative paths from the project root."""
    path = Path(value).expanduser()

    if not path.is_absolute():
        path = PROJECT_ROOT / path

    return str(path.resolve())


def build_parser():
    parser = argparse.ArgumentParser(
        prog="vindhya-crawl",
        description="Vindhya Search web crawler",
    )

    parser.add_argument(
        "urls",
        nargs="+",
        help="One or more HTTP/HTTPS seed URLs",
    )

    parser.add_argument(
        "--max-pages",
        type=int,
        default=20,
        help="Maximum pages to process (default: 20, hard limit: 100)",
    )

    parser.add_argument(
        "--max-depth",
        type=int,
        default=3,
        help="Maximum link depth (default: 3, hard limit: 3)",
    )

    parser.add_argument(
        "--minimum-delay",
        type=float,
        default=1.0,
        help="Minimum delay between requests in seconds (default: 1.0)",
    )

    parser.add_argument(
        "--db",
        default="data/vindhya.db",
        help="Index database path",
    )

    parser.add_argument(
        "--frontier",
        default="data/frontier.db",
        help="URL frontier database path",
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

    index_path = project_path(args.db)
    frontier_path = project_path(args.frontier)

    crawler = None

    try:
        crawler = VindhyaCrawler(
            db_path=index_path,
            frontier_path=frontier_path,
            max_depth=args.max_depth,
            minimum_delay=args.minimum_delay,
        )

        added = 0

        for url in args.urls:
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
                "The supplied URLs may already exist in the frontier.",
                file=sys.stderr,
            )

        report = crawler.run(max_pages=args.max_pages)

        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print("\n=== VINDHYA SEARCH CRAWL REPORT ===")
            print(f"New seeds added : {added}")
            print(f"Pages processed : {report['processed']}")
            print(f"Pages indexed   : {report['indexed']}")
            print(f"Pages failed    : {report['failed']}")
            print(f"Robots skipped  : {report['robots_skipped']}")
            print(f"Pages deferred  : {report['deferred']}")
            print(f"Index database  : {index_path}")
            print(f"Frontier DB     : {frontier_path}")

            if report["capped_domains"]:
                print(
                    "Capped domains  : "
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
