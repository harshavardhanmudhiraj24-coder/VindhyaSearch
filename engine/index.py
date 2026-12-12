
import sqlite3
import re
import math

from collections import Counter
from pathlib import Path

from engine.query_processor import QueryProcessor


class VindhyaIndex:

    EXPANSION_WEIGHT = 0.35

    def __init__(self, db_path="data/vindhya.db"):

        Path(db_path).parent.mkdir(
            parents=True,
            exist_ok=True
        )

        self.db = sqlite3.connect(
            db_path,
            timeout=30
        )

        self.db.row_factory = sqlite3.Row

        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.execute("PRAGMA busy_timeout=30000")

        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY,
            url TEXT UNIQUE NOT NULL,
            title TEXT,
            body TEXT,
            doc_length INTEGER DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS terms (
            term TEXT PRIMARY KEY,
            df INTEGER DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS postings (
            term TEXT NOT NULL,
            doc_id INTEGER NOT NULL,
            title_tf INTEGER DEFAULT 0,
            body_tf INTEGER DEFAULT 0,
            PRIMARY KEY (term, doc_id)
        );

        CREATE INDEX IF NOT EXISTS idx_postings_doc
        ON postings(doc_id);

        CREATE INDEX IF NOT EXISTS idx_postings_term
        ON postings(term);
        """)

        self.db.commit()

    @staticmethod
    def tokenize(text):

        return re.findall(
            r"[a-z0-9]+",
            (text or "").lower()
        )

    @staticmethod
    def make_snippet(body, query_words, max_length=240):

        body = body or ""

        if not body or max_length <= 0:
            return ""

        valid_words = [
            word for word in query_words
            if word
        ]

        if not valid_words:
            return body[:max_length]

        pattern = re.compile(
            "|".join(
                re.escape(word)
                for word in valid_words
            ),
            re.IGNORECASE
        )

        match = pattern.search(body)

        if not match:
            return body[:max_length]

        context_before = min(
            100,
            max_length // 2
        )

        start = max(
            0,
            match.start() - context_before
        )

        end = min(
            len(body),
            start + max_length
        )

        snippet = body[start:end]

        if start > 0:
            snippet = "..." + snippet

        if end < len(body):
            snippet += "..."

        return snippet

    @staticmethod
    def bm25_component(
        term_frequency,
        document_length,
        average_length,
        k1=1.5,
        b=0.75
    ):

        if term_frequency <= 0:
            return 0.0

        average_length = max(
            1.0,
            average_length
        )

        length_normalization = (
            k1 * (
                1 - b +
                b * document_length / average_length
            )
        )

        denominator = (
            term_frequency +
            length_normalization
        )

        if denominator <= 0:
            return 0.0

        return (
            term_frequency * (k1 + 1)
        ) / denominator

    def index_document(self, url, title, body):

        title = title or ""
        body = body or ""

        title_words = Counter(
            self.tokenize(title)
        )

        body_words = Counter(
            self.tokenize(body)
        )

        all_terms = set(title_words) | set(body_words)

        doc_length = sum(
            body_words.values()
        )

        with self.db:

            old = self.db.execute(
                "SELECT id FROM documents WHERE url = ?",
                (url,)
            ).fetchone()

            if old:

                doc_id = old["id"]

                self.db.execute(
                    "DELETE FROM postings WHERE doc_id = ?",
                    (doc_id,)
                )

                self.db.execute(
                    """
                    UPDATE documents
                    SET title = ?, body = ?, doc_length = ?
                    WHERE id = ?
                    """,
                    (title, body, doc_length, doc_id)
                )

            else:

                cursor = self.db.execute(
                    """
                    INSERT INTO documents(
                        url, title, body, doc_length
                    )
                    VALUES (?, ?, ?, ?)
                    """,
                    (url, title, body, doc_length)
                )

                doc_id = cursor.lastrowid

            for term in all_terms:

                self.db.execute(
                    "INSERT OR IGNORE INTO terms(term) VALUES (?)",
                    (term,)
                )

                self.db.execute(
                    """
                    INSERT INTO postings(
                        term, doc_id, title_tf, body_tf
                    )
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        term,
                        doc_id,
                        title_words.get(term, 0),
                        body_words.get(term, 0)
                    )
                )

            self.db.execute(
                """
                UPDATE terms
                SET df = (
                    SELECT COUNT(*)
                    FROM postings
                    WHERE postings.term = terms.term
                )
                """
            )

            self.db.execute(
                """
                DELETE FROM terms
                WHERE NOT EXISTS (
                    SELECT 1
                    FROM postings
                    WHERE postings.term = terms.term
                )
                """
            )

        return doc_id

    def search(self, query, limit=10, query_expansions=None):

        if limit <= 0:
            return []

        query_words = self.tokenize(query)

        if not query_words:
            return []

        query_words = query_words[:20]

        original_frequency = Counter(query_words)

        # Original query terms always retain full weight.
        weighted_terms = {
            term: float(frequency)
            for term, frequency in original_frequency.items()
        }

        # Add recognized alternative phrases at reduced weight.
        if query_expansions is not None:

            for expansion in query_expansions:

                expansion_words = self.tokenize(expansion)

                for term in expansion_words:

                    if term in original_frequency:
                        continue

                    weighted_terms[term] = max(
                        weighted_terms.get(term, 0.0),
                        self.EXPANSION_WEIGHT
                    )

        unique_terms = list(weighted_terms)

        placeholders = ",".join(
            "?" for _ in unique_terms
        )

        documents_count = self.db.execute(
            "SELECT COUNT(*) FROM documents"
        ).fetchone()[0]

        if documents_count == 0:
            return []

        average_body_length = (
            self.db.execute(
                "SELECT AVG(doc_length) FROM documents"
            ).fetchone()[0] or 1.0
        )

        title_rows = self.db.execute(
            "SELECT id, title FROM documents"
        ).fetchall()

        title_lengths = {}

        total_title_length = 0

        for row in title_rows:

            title_length = len(
                self.tokenize(row["title"])
            )

            title_lengths[row["id"]] = title_length
            total_title_length += title_length

        average_title_length = max(
            1.0,
            total_title_length / documents_count
        )

        rows = self.db.execute(
            f"""
            SELECT
                d.id,
                d.url,
                d.title,
                d.body,
                d.doc_length,
                p.term,
                p.title_tf,
                p.body_tf,
                t.df

            FROM postings p

            JOIN documents d
                ON d.id = p.doc_id

            JOIN terms t
                ON t.term = p.term

            WHERE p.term IN ({placeholders})
            """,
            unique_terms
        ).fetchall()

        scores = {}

        k1 = 1.5
        body_b = 0.75
        title_b = 0.30
        title_weight = 2.5

        for row in rows:

            term = row["term"]
            df = row["df"]

            idf = math.log(
                1 + (
                    documents_count - df + 0.5
                ) / (
                    df + 0.5
                )
            )

            body_score = self.bm25_component(
                row["body_tf"],
                row["doc_length"],
                average_body_length,
                k1,
                body_b
            )

            title_score = self.bm25_component(
                row["title_tf"],
                title_lengths[row["id"]],
                average_title_length,
                k1,
                title_b
            )

            score = idf * (
                body_score +
                title_weight * title_score
            )

            doc_id = row["id"]

            if doc_id not in scores:

                scores[doc_id] = {
                    "url": row["url"],
                    "title": row["title"] or "",
                    "body": row["body"] or "",
                    "score": 0.0,
                    "matched_terms": set(),
                    "original_matches": set()
                }

            weight = weighted_terms[term]

            scores[doc_id]["score"] += score * weight

            if term in original_frequency:

                scores[doc_id]["original_matches"].add(term)

            scores[doc_id]["matched_terms"].add(term)

        results = []

        normalized_query = " ".join(query_words)

        total_terms = len(set(query_words))

        for item in scores.values():

            matched_count = len(
                item["original_matches"]
            )

            coverage = matched_count / total_terms

            coverage_boost = 1.0 + 1.5 * coverage

            normalized_title = " ".join(
                self.tokenize(item["title"])
            )

            normalized_body = " ".join(
                self.tokenize(item["body"])
            )

            phrase_boost = 0.0

            if normalized_query in normalized_title:
                phrase_boost = 0.50

            elif normalized_query in normalized_body:
                phrase_boost = 0.20

            item["score"] *= coverage_boost

            item["score"] += (
                item["score"] * phrase_boost
            )

            results.append(item)

        results.sort(
            key=lambda item: item["score"],
            reverse=True
        )

        output = []

        for item in results[:limit]:

            snippet = self.make_snippet(
                item["body"],
                unique_terms
            )

            output.append({
                "title": item["title"],
                "url": item["url"],
                "snippet": snippet,
                "score": round(item["score"], 4)
            })

        return output

    def get_document_urls(self):

        rows = self.db.execute(
            "SELECT url FROM documents"
        ).fetchall()

        return [
            row["url"]
            for row in rows
        ]

    def close(self):

        self.db.close()
