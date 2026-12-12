"""Seed URL loading for data/student_seeds.txt.

File format: one URL per line.  Blank lines and lines starting with '#'
are ignored; '  # comment' after a URL is stripped.  A bare domain such as
``example.edu`` is treated as ``https://example.edu``.
"""

import re
from dataclasses import dataclass, field

from crawler.url_normalizer import is_crawlable_url, normalize_url

DEFAULT_SEED_PATH = "data/student_seeds.txt"

_INLINE_COMMENT = re.compile(r"\s+#.*$")


@dataclass
class SeedLoadResult:
    seeds: list = field(default_factory=list)
    rejected: list = field(default_factory=list)  # (line_no, text, reason)
    duplicates: int = 0


def parse_seed_lines(lines, allowlist=None):
    result = SeedLoadResult()
    seen = set()

    for line_no, raw in enumerate(lines, start=1):
        text = _INLINE_COMMENT.sub("", raw.strip()).strip()

        if not text or text.startswith("#"):
            continue

        if re.search(r"\s", text):
            result.rejected.append((line_no, text, "contains whitespace"))
            continue

        candidate = text if "://" in text else "https://" + text
        normalized = normalize_url(candidate)

        if normalized is None:
            result.rejected.append((line_no, text, "invalid or unsafe URL"))
            continue

        if not is_crawlable_url(normalized):
            result.rejected.append((line_no, text, "not a crawlable page"))
            continue

        if allowlist is not None and not allowlist.allows(normalized):
            result.rejected.append((line_no, text, "not an approved website"))
            continue

        if normalized in seen:
            result.duplicates += 1
            continue

        seen.add(normalized)
        result.seeds.append(normalized)

    return result


def load_seeds(path=DEFAULT_SEED_PATH, allowlist=None):
    with open(path, "r", encoding="utf-8-sig") as handle:
        return parse_seed_lines(handle.read().splitlines(), allowlist)
