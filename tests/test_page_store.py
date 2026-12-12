import sqlite3

import pytest

from engine.page_store import PageRecord, PageStore


def record(url="https://a.edu/p", digest="h1", **kwargs):
    defaults = dict(
        canonical_url=url,
        final_url=url,
        content_hash=digest,
        title="Title",
        description="Desc",
        description_source="meta",
        headings=["H1", "తెలుగు"],
        lang="en",
        body_length=500,
    )
    defaults.update(kwargs)
    return PageRecord(**defaults)


def test_migration_is_idempotent_and_leaves_other_tables_alone(tmp_path):
    path = str(tmp_path / "index.db")

    other = sqlite3.connect(path)
    other.execute("CREATE TABLE documents (url TEXT, body TEXT)")
    other.execute("INSERT INTO documents VALUES ('u', 'b')")
    other.commit()
    other.close()

    PageStore(path).close()
    store = PageStore(path)
    store.upsert(record())
    store.close()

    check = sqlite3.connect(path)
    assert check.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 1
    assert check.execute("SELECT version FROM vindhya_schema").fetchone()[0] == 1
    assert check.execute("SELECT COUNT(*) FROM page_metadata").fetchone()[0] == 1


def test_new_unchanged_updated_cycle():
    store = PageStore(":memory:")

    assert store.classify("https://a.edu/p", "h1") == "new"
    assert store.upsert(record()) == "new"
    assert store.classify("https://a.edu/p", "h1") == "unchanged"
    assert store.upsert(record()) == "unchanged"
    assert store.classify("https://a.edu/p", "h2") == "updated"
    assert store.upsert(record(digest="h2", title="New title")) == "updated"

    row = store.get("https://a.edu/p")
    assert row["title"] == "New title"
    assert row["content_hash"] == "h2"
    assert row["headings"] == ["H1", "తెలుగు"]
    assert store.count() == 1  # never duplicated


def test_unchanged_touches_last_crawled_only():
    store = PageStore(":memory:")
    store.upsert(record())
    first = store.get("https://a.edu/p")

    store.conn.execute("UPDATE page_metadata SET last_crawled = 1.0")
    store.upsert(record())
    second = store.get("https://a.edu/p")

    assert second["last_crawled"] > 1.0
    assert second["last_changed"] == first["last_changed"]
    assert second["first_seen"] == first["first_seen"]


def test_aliases_resolve_to_canonical():
    store = PageStore(":memory:")
    store.upsert(
        record(
            url="https://a.edu/canon",
            final_url="https://a.edu/final",
            aliases=["https://a.edu/requested"],
        )
    )

    assert store.resolve("https://a.edu/canon") == "https://a.edu/canon"
    assert store.resolve("https://a.edu/final") == "https://a.edu/canon"
    assert store.resolve("https://a.edu/requested") == "https://a.edu/canon"
    assert store.is_known("https://a.edu/requested")
    assert not store.is_known("https://a.edu/other")
    assert store.get("https://a.edu/requested")["canonical_url"] == "https://a.edu/canon"
    assert store.get("https://a.edu/other") is None


def test_find_by_hash_excludes_self():
    store = PageStore(":memory:")
    store.upsert(record("https://a.edu/1", "same"))
    store.upsert(record("https://a.edu/2", "same"))
    store.upsert(record("https://a.edu/3", "diff"))

    assert store.find_by_hash("same", "https://a.edu/1") == ["https://a.edu/2"]
    assert store.find_by_hash("none") == []


def test_failed_update_rolls_back_and_keeps_old_data():
    store = PageStore(":memory:")
    store.upsert(record())

    bad = record(digest=None, title="Corrupting title")

    with pytest.raises(sqlite3.IntegrityError):
        store.upsert(bad)

    row = store.get("https://a.edu/p")
    assert row["title"] == "Title"
    assert row["content_hash"] == "h1"


def test_failed_insert_leaves_no_partial_alias():
    store = PageStore(":memory:")

    with pytest.raises(sqlite3.IntegrityError):
        store.upsert(record(digest=None, aliases=["https://a.edu/alias"]))

    assert store.count() == 0
    assert store.resolve("https://a.edu/alias") is None


def test_add_alias_ignores_self_alias():
    store = PageStore(":memory:")
    store.add_alias("https://a.edu/x", "https://a.edu/x")

    assert store.resolve("https://a.edu/x") is None
