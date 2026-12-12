import sqlite3
import time
import ipaddress
import threading

from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


class URLFrontier:

    MAX_ATTEMPTS = 5
    INITIAL_BACKOFF = 5.0
    MAX_BACKOFF = 3600.0
    DEFAULT_LEASE = 120.0

    def __init__(
        self,
        db_path="data/frontier.db",
        lease_seconds=DEFAULT_LEASE
    ):
        self.db_path = str(db_path)
        self.lease_seconds = float(lease_seconds)

        if self.lease_seconds <= 0:
            raise ValueError("lease_seconds must be positive")

        Path(self.db_path).parent.mkdir(
            parents=True,
            exist_ok=True
        )

        self.lock = threading.RLock()

        self.db = sqlite3.connect(
            self.db_path,
            timeout=30,
            check_same_thread=False
        )

        self.db.row_factory = sqlite3.Row

        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.execute("PRAGMA busy_timeout=30000")

        self._create_schema()
        self.recover_expired_leases()

    @staticmethod
    def normalize_url(url):

        if not isinstance(url, str):
            raise ValueError("URL must be a string")

        url = url.strip()

        if not url:
            raise ValueError("URL cannot be empty")

        if any(
            character.isspace() or ord(character) < 32
            for character in url
        ):
            raise ValueError("URL contains whitespace or control characters")

        try:
            parts = urlsplit(url)

            scheme = parts.scheme.lower()

            if scheme not in ("http", "https"):
                raise ValueError("Unsupported URL scheme")

            if not parts.hostname:
                raise ValueError("URL has no hostname")

            if parts.username or parts.password:
                raise ValueError("URL credentials are not allowed")

            hostname = parts.hostname.rstrip(".").lower()

            try:
                ip = ipaddress.ip_address(hostname)
                hostname = str(ip)

                if ip.version == 6:
                    hostname = "[" + hostname + "]"

            except ValueError:
                hostname = hostname.encode(
                    "idna"
                ).decode("ascii")

            port = parts.port

            if port is not None and not (1 <= port <= 65535):
                raise ValueError("Invalid port")

            netloc = hostname

            if port is not None:
                default_port = (
                    80 if scheme == "http" else 443
                )

                if port != default_port:
                    netloc += ":" + str(port)

            path = parts.path or "/"

            return urlunsplit((
                scheme,
                netloc,
                path,
                parts.query,
                ""
            ))

        except (TypeError, AttributeError, UnicodeError) as exc:
            raise ValueError("Invalid URL") from exc

    def _create_schema(self):

        with self.lock:
            self.db.execute("""
                CREATE TABLE IF NOT EXISTS frontier (
                    url TEXT PRIMARY KEY,
                    status TEXT NOT NULL DEFAULT 'pending',
                    depth INTEGER NOT NULL DEFAULT 0,
                    added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    next_fetch_at REAL NOT NULL DEFAULT 0,
                    lease_expires_at REAL,
                    last_error TEXT
                )
            """)

            columns = {
                row["name"]
                for row in self.db.execute(
                    "PRAGMA table_info(frontier)"
                )
            }

            migrations = {
                "attempts": (
                    "ALTER TABLE frontier "
                    "ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0"
                ),
                "next_fetch_at": (
                    "ALTER TABLE frontier "
                    "ADD COLUMN next_fetch_at REAL NOT NULL DEFAULT 0"
                ),
                "lease_expires_at": (
                    "ALTER TABLE frontier "
                    "ADD COLUMN lease_expires_at REAL"
                ),
                "last_error": (
                    "ALTER TABLE frontier "
                    "ADD COLUMN last_error TEXT"
                )
            }

            for column, statement in migrations.items():
                if column not in columns:
                    self.db.execute(statement)

            self.db.execute("""
                CREATE INDEX IF NOT EXISTS idx_frontier_pending
                ON frontier(status, next_fetch_at, depth)
            """)

            self.db.execute("""
                CREATE INDEX IF NOT EXISTS idx_frontier_lease
                ON frontier(status, lease_expires_at)
            """)

            self.db.commit()

    def add(self, url, depth=0):

        normalized = self.normalize_url(url)

        try:
            depth = int(depth)
        except (TypeError, ValueError):
            raise ValueError("Depth must be an integer")

        if depth < 0:
            raise ValueError("Depth cannot be negative")

        with self.lock:
            cursor = self.db.execute("""
                INSERT OR IGNORE INTO frontier (
                    url,
                    status,
                    depth,
                    attempts,
                    next_fetch_at
                )
                VALUES (?, 'pending', ?, 0, 0)
            """, (normalized, depth))

            self.db.commit()

            return cursor.rowcount > 0

    def recover_expired_leases(self):

        now = time.time()

        with self.lock:
            cursor = self.db.execute("""
                UPDATE frontier
                SET
                    status = 'pending',
                    lease_expires_at = NULL,
                    next_fetch_at = ?
                WHERE
                    status = 'processing'
                    AND lease_expires_at IS NOT NULL
                    AND lease_expires_at <= ?
            """, (now, now))

            self.db.commit()

            return cursor.rowcount

    def claim(
        self,
        limit=1,
        exclude_domains=None,
        exclude_urls=None
    ):

        try:
            limit = int(limit)
        except (TypeError, ValueError):
            raise ValueError("Limit must be a positive integer")

        if limit <= 0:
            raise ValueError("Limit must be a positive integer")

        excluded_domains = set(exclude_domains or [])

        excluded_urls = {
            self.normalize_url(url)
            for url in (exclude_urls or [])
        }

        now = time.time()

        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")

            try:
                self.db.execute("""
                    UPDATE frontier
                    SET
                        status = 'pending',
                        lease_expires_at = NULL,
                        next_fetch_at = ?
                    WHERE
                        status = 'processing'
                        AND lease_expires_at <= ?
                """, (now, now))

                rows = self.db.execute("""
                    SELECT url, depth
                    FROM frontier
                    WHERE
                        status = 'pending'
                        AND next_fetch_at <= ?
                    ORDER BY depth ASC, added_at ASC, url ASC
                """, (now,)).fetchall()

                selected = []

                for row in rows:

                    url = row["url"]

                    if url in excluded_urls:
                        continue

                    if excluded_domains:
                        try:
                            from crawler.domains import domain_key
                            domain = domain_key(url)
                        except (ValueError, TypeError):
                            continue

                        if domain in excluded_domains:
                            continue

                    selected.append(row)

                    if len(selected) >= limit:
                        break

                claimed = []

                for row in selected:

                    url = row["url"]

                    self.db.execute("""
                        UPDATE frontier
                        SET
                            status = 'processing',
                            attempts = attempts + 1,
                            lease_expires_at = ?,
                            last_error = NULL
                        WHERE url = ?
                    """, (
                        now + self.lease_seconds,
                        url
                    ))

                    claimed.append((url, row["depth"]))

                self.db.commit()

                return claimed

            except Exception:
                self.db.rollback()
                raise

    def mark(self, url, status="done"):

        normalized = self.normalize_url(url)

        if not isinstance(status, str) or not status.strip():
            raise ValueError("Invalid status")

        with self.lock:
            cursor = self.db.execute("""
                UPDATE frontier
                SET
                    status = ?,
                    lease_expires_at = NULL,
                    next_fetch_at = 0
                WHERE url = ?
            """, (status, normalized))

            self.db.commit()

            return cursor.rowcount > 0

    def defer(self, url, reason="Deferred"):

        normalized = self.normalize_url(url)

        with self.lock:
            cursor = self.db.execute("""
                UPDATE frontier
                SET
                    status = 'pending',
                    lease_expires_at = NULL,
                    next_fetch_at = 0,
                    last_error = ?
                WHERE url = ?
            """, (str(reason)[:2000], normalized))

            self.db.commit()

            return cursor.rowcount > 0

    def fail(
        self,
        url,
        error="Unknown error",
        retryable=True
    ):

        normalized = self.normalize_url(url)

        now = time.time()

        with self.lock:
            row = self.db.execute("""
                SELECT attempts
                FROM frontier
                WHERE url = ?
            """, (normalized,)).fetchone()

            if row is None:
                return False

            attempts = row["attempts"]

            if retryable and attempts < self.MAX_ATTEMPTS:

                delay = min(
                    self.INITIAL_BACKOFF * (2 ** max(0, attempts - 1)),
                    self.MAX_BACKOFF
                )

                status = "pending"
                next_fetch = now + delay

            else:
                status = "failed"
                next_fetch = 0

            self.db.execute("""
                UPDATE frontier
                SET
                    status = ?,
                    next_fetch_at = ?,
                    lease_expires_at = NULL,
                    last_error = ?
                WHERE url = ?
            """, (
                status,
                next_fetch,
                str(error)[:2000],
                normalized
            ))

            self.db.commit()

            return True

    def get_status(self, url):

        normalized = self.normalize_url(url)

        with self.lock:
            row = self.db.execute("""
                SELECT *
                FROM frontier
                WHERE url = ?
            """, (normalized,)).fetchone()

            return dict(row) if row else None

    def counts(self):

        with self.lock:
            rows = self.db.execute("""
                SELECT status, COUNT(*) AS total
                FROM frontier
                GROUP BY status
            """).fetchall()

            return {
                row["status"]: row["total"]
                for row in rows
            }

    def close(self):

        with self.lock:
            if self.db is not None:
                self.db.close()
                self.db = None
