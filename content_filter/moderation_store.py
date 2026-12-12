
import json
import sqlite3

from pathlib import Path
from datetime import datetime, timezone


class ModerationStore:

    def __init__(self, db_path="data/student_moderation.db"):

        self.db_path = str(db_path)

        Path(self.db_path).parent.mkdir(
            parents=True,
            exist_ok=True
        )

        self.db = sqlite3.connect(
            self.db_path,
            timeout=30
        )

        self.db.row_factory = sqlite3.Row

        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA busy_timeout=30000")

        self.db.execute("""
            CREATE TABLE IF NOT EXISTS moderation_records (
                id INTEGER PRIMARY KEY,
                url TEXT NOT NULL UNIQUE,
                title TEXT,
                decision TEXT NOT NULL,
                reason TEXT,
                matched_terms TEXT,
                created_at TEXT NOT NULL
            )
        """)

        self.db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_moderation_decision
            ON moderation_records(decision)
        """)

        self.db.commit()

    def record(
        self,
        url,
        title,
        decision,
        reason,
        matched_terms=None
    ):

        timestamp = datetime.now(
            timezone.utc
        ).isoformat()

        terms_json = json.dumps(
            matched_terms or [],
            ensure_ascii=False
        )

        with self.db:

            self.db.execute("""
                INSERT INTO moderation_records (
                    url,
                    title,
                    decision,
                    reason,
                    matched_terms,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?)

                ON CONFLICT(url) DO UPDATE SET
                    title = excluded.title,
                    decision = excluded.decision,
                    reason = excluded.reason,
                    matched_terms = excluded.matched_terms,
                    created_at = excluded.created_at
            """, (
                url,
                title or "",
                decision,
                reason or "",
                terms_json,
                timestamp
            ))

    def get_record(self, url):

        row = self.db.execute("""
            SELECT *
            FROM moderation_records
            WHERE url = ?
        """, (url,)).fetchone()

        if row is None:
            return None

        result = dict(row)

        result["matched_terms"] = json.loads(
            result["matched_terms"]
        )

        return result

    def get_counts(self):

        rows = self.db.execute("""
            SELECT decision, COUNT(*) AS total
            FROM moderation_records
            GROUP BY decision
        """).fetchall()

        return {
            row["decision"]: row["total"]
            for row in rows
        }

    def close(self):
        self.db.close()
