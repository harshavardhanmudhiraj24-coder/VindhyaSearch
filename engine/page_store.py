"""Page metadata store: dedup, change detection, canonical/alias mapping.

NEW component.  It does not touch the existing VindhyaIndex tables.  It
creates two tables in the same SQLite file (or any path you pass):

  page_metadata(canonical_url PK, final_url, title, description,
                description_source, headings, lang, body_length,
                content_hash, first_seen, last_crawled, last_changed)
  url_aliases(alias_url PK, canonical_url)

plus a tiny ``vindhya_schema`` table that records the migration version
(deliberately NOT PRAGMA user_version, which the index may already use).
The migration is idempotent and runs automatically on construction.
"""

import json
import sqlite3
import time
from dataclasses import dataclass, field

SCHEMA_VERSION = 1
COMPONENT = "page_store"

_SCHEMA_V1 = [
    """
    CREATE TABLE IF NOT EXISTS page_metadata (
        canonical_url TEXT PRIMARY KEY,
        final_url TEXT NOT NULL,
        title TEXT NOT NULL DEFAULT '',
        description TEXT NOT NULL DEFAULT '',
        description_source TEXT NOT NULL DEFAULT 'none',
        headings TEXT NOT NULL DEFAULT '[]',
        lang TEXT NOT NULL DEFAULT '',
        body_length INTEGER NOT NULL DEFAULT 0,
        content_hash TEXT NOT NULL,
        first_seen REAL NOT NULL,
        last_crawled REAL NOT NULL,
        last_changed REAL NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_page_metadata_hash "
    "ON page_metadata(content_hash)",
    """
    CREATE TABLE IF NOT EXISTS url_aliases (
        alias_url TEXT PRIMARY KEY,
        canonical_url TEXT NOT NULL
    )
    """,
]


@dataclass
class PageRecord:
    canonical_url: str
    final_url: str
    content_hash: str
    title: str = ""
    description: str = ""
    description_source: str = "none"
    headings: list = field(default_factory=list)
    lang: str = ""
    body_length: int = 0
    aliases: list = field(default_factory=list)


class PageStore:

    def __init__(self, db_path, timeout=5.0):
        self.conn = sqlite3.connect(db_path, timeout=timeout)
        self.conn.row_factory = sqlite3.Row
        self._migrate()

    def _migrate(self):
        with self.conn:
            self.conn.execute(
                "CREATE TABLE IF NOT EXISTS vindhya_schema ("
                "component TEXT PRIMARY KEY, version INTEGER NOT NULL)"
            )

            row = self.conn.execute(
                "SELECT version FROM vindhya_schema WHERE component=?",
                (COMPONENT,)
            ).fetchone()

            if row is None or row["version"] < SCHEMA_VERSION:
                for statement in _SCHEMA_V1:
                    self.conn.execute(statement)

                self.conn.execute(
                    "INSERT OR REPLACE INTO vindhya_schema VALUES (?, ?)",
                    (COMPONENT, SCHEMA_VERSION)
                )

    # ---------- lookups ----------

    def resolve(self, url):
        """Canonical URL for ``url`` (itself or via alias), else None."""
        row = self.conn.execute(
            "SELECT canonical_url FROM page_metadata WHERE canonical_url=?",
            (url,)
        ).fetchone()

        if row:
            return row["canonical_url"]

        row = self.conn.execute(
            "SELECT canonical_url FROM url_aliases WHERE alias_url=?",
            (url,)
        ).fetchone()

        return row["canonical_url"] if row else None

    def is_known(self, url):
        return self.resolve(url) is not None

    def get(self, url):
        canonical = self.resolve(url)

        if canonical is None:
            return None

        row = self.conn.execute(
            "SELECT * FROM page_metadata WHERE canonical_url=?",
            (canonical,)
        ).fetchone()

        if row is None:
            return None

        data = dict(row)
        data["headings"] = json.loads(data["headings"] or "[]")
        return data

    def classify(self, canonical_url, content_hash):
        """'new', 'updated' or 'unchanged' for a would-be upsert."""
        row = self.conn.execute(
            "SELECT content_hash FROM page_metadata WHERE canonical_url=?",
            (canonical_url,)
        ).fetchone()

        if row is None:
            return "new"

        return "unchanged" if row["content_hash"] == content_hash else "updated"

    def find_by_hash(self, content_hash, exclude_url=None):
        rows = self.conn.execute(
            "SELECT canonical_url FROM page_metadata "
            "WHERE content_hash=? AND canonical_url<>?",
            (content_hash, exclude_url or "")
        ).fetchall()

        return [row["canonical_url"] for row in rows]

    def count(self):
        return self.conn.execute(
            "SELECT COUNT(*) FROM page_metadata"
        ).fetchone()[0]

    # ---------- writes ----------

    def add_alias(self, alias_url, canonical_url):
        if alias_url == canonical_url:
            return

        with self.conn:
            self.conn.execute(
                "INSERT OR REPLACE INTO url_aliases VALUES (?, ?)",
                (alias_url, canonical_url)
            )

    def upsert(self, record):
        """Insert or update atomically; returns new/updated/unchanged."""
        now = time.time()
        headings = json.dumps(list(record.headings), ensure_ascii=False)

        with self.conn:
            row = self.conn.execute(
                "SELECT content_hash FROM page_metadata "
                "WHERE canonical_url=?",
                (record.canonical_url,)
            ).fetchone()

            if row is None:
                status = "new"
                self.conn.execute(
                    "INSERT INTO page_metadata (canonical_url, final_url, "
                    "title, description, description_source, headings, "
                    "lang, body_length, content_hash, first_seen, "
                    "last_crawled, last_changed) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        record.canonical_url, record.final_url, record.title,
                        record.description, record.description_source,
                        headings, record.lang, record.body_length,
                        record.content_hash, now, now, now
                    )
                )
            elif row["content_hash"] == record.content_hash:
                status = "unchanged"
                self.conn.execute(
                    "UPDATE page_metadata SET last_crawled=?, final_url=? "
                    "WHERE canonical_url=?",
                    (now, record.final_url, record.canonical_url)
                )
            else:
                status = "updated"
                self.conn.execute(
                    "UPDATE page_metadata SET final_url=?, title=?, "
                    "description=?, description_source=?, headings=?, "
                    "lang=?, body_length=?, content_hash=?, "
                    "last_crawled=?, last_changed=? WHERE canonical_url=?",
                    (
                        record.final_url, record.title, record.description,
                        record.description_source, headings, record.lang,
                        record.body_length, record.content_hash, now, now,
                        record.canonical_url
                    )
                )

            for alias in set(record.aliases) | {record.final_url}:
                if alias != record.canonical_url:
                    self.conn.execute(
                        "INSERT OR REPLACE INTO url_aliases VALUES (?, ?)",
                        (alias, record.canonical_url)
                    )

        return status

    def close(self):
        self.conn.close()
