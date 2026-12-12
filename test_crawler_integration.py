import pytest

from crawler.fetcher import FetchError, RequestPolicyError
from crawler.vindhya_crawler import (
    AllowlistDenied,
    DomainBudgetExceeded,
    RobotsDenied,
    VindhyaCrawler,
)
from engine.page_store import PageRecord
from tests.fakes import FakeIndex, FakeRobots, build_crawler, page

LEGACY_REPORT_KEYS = {
    "processed", "indexed", "accepted", "rejected", "review", "failed",
    "robots_skipped", "allowlist_skipped", "disallowed_links_skipped",
    "deferred", "domain_counts", "capped_domains", "moderation_counts",
}

TEXT = "This is a long enough sentence about student learning resources."


def text(n):
    return "Unique content number %d about a different subject entirely, with enough words." % n


# ------------------------------------------------------------- seeds

def test_add_seed_normalizes_validates_and_enforces_allowlist():
    crawler = build_crawler({})

    assert crawler.add_seed("HTTPS://A.edu") is True
    assert "https://a.edu/" in crawler.frontier.items
    assert crawler.add_seed("https://a.edu/#frag") is False  # duplicate

    with pytest.raises(ValueError):
        crawler.add_seed("javascript:alert(1)")

    with pytest.raises(ValueError):
        crawler.add_seed("https://evil.example/")


def test_load_seed_file(tmp_path):
    path = tmp_path / "student_seeds.txt"
    path.write_text(
        "# seeds\nhttps://a.edu\na.edu/\nhttps://evil.example\nhttps://b.edu/x\n"
    )
    crawler = build_crawler({})

    summary = crawler.load_seed_file(str(path))

    assert summary == {"valid": 2, "added": 2, "duplicates": 1, "rejected": 1}
    assert set(crawler.frontier.items) == {"https://a.edu/", "https://b.edu/x"}


# --------------------------------------------------- link discovery

def test_recursive_internal_link_discovery_with_dedup_and_filters():
    pages = {
        "https://a.edu/": page(
            "Home", TEXT,
            links=[
                "/about", "/about#frag", "/about?utm_source=x",
                "https://evil.example/x", "mailto:a@b.edu", "/logo.png",
                "/a/b/a/b/a/b/",
            ],
        ),
        "https://a.edu/about": page("About", text(1), links=["/"]),
    }
    crawler = build_crawler(pages)
    crawler.add_seed("https://a.edu/")

    report = crawler.run(max_pages=10)

    assert LEGACY_REPORT_KEYS <= set(report)
    assert report["processed"] == 2 and report["new"] == 2
    assert report["disallowed_links_skipped"] == 1
    assert report["invalid_links_skipped"] == 3  # mailto, png, trap
    assert set(crawler.frontier.items) == {"https://a.edu/", "https://a.edu/about"}
    assert report["domain_counts"] == {"a.edu": 2}
    assert crawler.parts["fetcher"].fetched.count("https://a.edu/") == 1  # no loop


def test_max_depth_is_respected():
    pages = {
        "https://a.edu/": page("Home", TEXT, links=["/d1"]),
        "https://a.edu/d1": page("D1", text(1), links=["/d2"]),
        "https://a.edu/d2": page("D2", text(2)),
    }
    crawler = build_crawler(pages, max_depth=1)
    crawler.add_seed("https://a.edu/")

    crawler.run(max_pages=10)

    assert "https://a.edu/d2" not in crawler.frontier.items


def test_links_to_already_indexed_pages_are_not_requeued():
    pages = {"https://a.edu/": page("Home", TEXT, links=["/known"])}
    crawler = build_crawler(pages)
    crawler.page_store.upsert(
        PageRecord("https://a.edu/known", "https://a.edu/known", "h")
    )
    crawler.add_seed("https://a.edu/")

    report = crawler.run(max_pages=5)

    assert "https://a.edu/known" not in crawler.frontier.items
    assert report["known_links_skipped"] == 1


# ------------------------------------------------------------ sitemaps

def sitemap_site():
    sitemap = (
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        "<url><loc>https://a.edu/s1</loc></url>"
        "<url><loc>https://a.edu/s2</loc></url>"
        "<url><loc>https://a.edu/private/s3</loc></url>"
        "<url><loc>https://b.edu/other-site</loc></url></urlset>"
    )
    return {
        "https://a.edu/robots.txt": "Sitemap: https://a.edu/sm.xml\n",
        "https://a.edu/sm.xml": sitemap,
        "https://a.edu/": page("Home", TEXT),
        "https://a.edu/s1": page("S1", text(1)),
        "https://a.edu/s2": page("S2", text(2)),
        "https://a.edu/private/s3": page("S3", text(3)),
        "https://b.edu/other-site": page("Other", text(4)),
    }


def test_sitemap_discovery_feeds_frontier_respecting_robots_and_site():
    crawler = build_crawler(
        sitemap_site(),
        sitemap_discovery=True,
        robots=FakeRobots(disallowed=["https://a.edu/private"]),
    )
    crawler.add_seed("https://a.edu/")

    report = crawler.run(max_pages=10)

    indexed = set(crawler.parts["index"].docs)
    assert indexed == {"https://a.edu/", "https://a.edu/s1", "https://a.edu/s2"}
    assert report["sitemap_urls_added"] == 2
    assert "https://a.edu/private/s3" not in crawler.parts["fetcher"].fetched
    assert "https://b.edu/other-site" not in crawler.parts["fetcher"].fetched
    waits = crawler.parts["politeness"].waits
    assert "https://a.edu/robots.txt" in waits and "https://a.edu/sm.xml" in waits


def test_sitemap_discovery_is_off_by_default():
    crawler = build_crawler(sitemap_site())
    crawler.add_seed("https://a.edu/")

    crawler.run(max_pages=10)

    assert set(crawler.parts["index"].docs) == {"https://a.edu/"}
    assert "https://a.edu/sm.xml" not in crawler.parts["fetcher"].fetched


def test_sitemap_failure_does_not_stop_crawl():
    pages = {"https://a.edu/": page("Home", TEXT)}
    crawler = build_crawler(pages, sitemap_discovery=True)
    crawler.add_seed("https://a.edu/")

    report = crawler.run(max_pages=5)

    assert report["accepted"] == 1 and report["sitemap_urls_added"] == 0


# ------------------------------------------------- safety restrictions

def test_robots_denied_pages_are_never_indexed():
    pages = {"https://a.edu/secret/x": page("Secret", TEXT)}
    crawler = build_crawler(pages, robots=FakeRobots(["https://a.edu/secret"]))
    crawler.add_seed("https://a.edu/secret/x")

    report = crawler.run(max_pages=5)

    assert report["robots_skipped"] == 1
    assert crawler.parts["index"].docs == {}
    assert crawler.frontier.status("https://a.edu/secret/x") == "done"


def test_redirect_to_unapproved_site_is_blocked():
    pages = {
        "https://a.edu/x": {"redirect_to": "https://evil.example/y"},
        "https://evil.example/y": page("Evil", TEXT),
    }
    crawler = build_crawler(pages)
    crawler.add_seed("https://a.edu/x")

    report = crawler.run(max_pages=5)

    assert report["allowlist_skipped"] == 1
    assert crawler.parts["index"].docs == {}


def test_policy_exception_types_are_preserved():
    assert issubclass(RobotsDenied, RequestPolicyError)
    assert issubclass(DomainBudgetExceeded, RequestPolicyError)
    assert issubclass(AllowlistDenied, RequestPolicyError)


def test_rejected_content_is_moderated_not_indexed_and_links_not_followed():
    pages = {"https://a.edu/": page("Bad", "FORBIDDEN " + TEXT, links=["/next"])}
    # This test checks the default rejected-page policy, independently of
    # the fake allowlist used by build_crawler() for seed-validation tests.
    crawler = build_crawler(pages, allowlist=None)
    crawler.add_seed("https://a.edu/")

    report = crawler.run(max_pages=5)

    assert report["rejected"] == 1
    assert crawler.parts["index"].docs == {}
    assert len(crawler.parts["moderation"].records) == 1
    assert "https://a.edu/next" not in crawler.frontier.items


def test_links_from_rejected_pages_only_followed_when_opted_in():
    pages = {"https://a.edu/": page("Bad", "FORBIDDEN " + TEXT, links=["/next"])}
    crawler = build_crawler(pages, follow_links_from_non_accepted=True)
    crawler.add_seed("https://a.edu/")

    crawler.run(max_pages=1)

    assert "https://a.edu/next" in crawler.frontier.items


def test_javascript_shell_goes_to_review():
    pages = {"https://a.edu/": page("App", TEXT, body_attrs="data-js-shell")}
    crawler = build_crawler(pages)
    crawler.add_seed("https://a.edu/")

    report = crawler.run(max_pages=1)

    assert report["review"] == 1
    assert crawler.parts["index"].docs == {}


def test_noindex_and_nofollow_meta_are_honoured():
    pages = {
        "https://a.edu/n": page(
            "N", TEXT, links=["/after-noindex"],
            head='<meta name="robots" content="noindex">',
        ),
        "https://a.edu/f": page(
            "F", text(1), links=["/after-nofollow"],
            head='<meta name="robots" content="nofollow">',
        ),
    }
    crawler = build_crawler(pages)
    crawler.add_seed("https://a.edu/n")
    crawler.add_seed("https://a.edu/f")

    report = crawler.run(max_pages=5)

    assert report["noindex_skipped"] == 1
    assert set(crawler.parts["index"].docs) == {"https://a.edu/f"}
    assert not any("after" in url for url in crawler.frontier.items)


def test_domain_budget_counts_only_new_pages_and_caps_claims():
    pages = {"https://a.edu/p%d" % i: page("P%d" % i, text(i)) for i in range(1, 4)}
    crawler = build_crawler(pages)
    crawler.MAX_PAGES_PER_DOMAIN = 2

    for i in range(1, 4):
        crawler.add_seed("https://a.edu/p%d" % i)

    report = crawler.run(max_pages=10)

    assert report["new"] == 2
    assert report["capped_domains"] == ["a.edu"]
    assert crawler.frontier.status("https://a.edu/p3") == "pending"

    # An already indexed page can be refreshed at the cap; a new one cannot.
    assert crawler.process_url("https://a.edu/p1", 0, {"a.edu": 2})["status"] == "unchanged"

    with pytest.raises(DomainBudgetExceeded):
        crawler.process_url("https://a.edu/p3", 0, {"a.edu": 2})


def test_deferral_does_not_consume_the_page_budget():
    pages = {
        "https://b.edu/r": {"redirect_to": "https://a.edu/new"},
        "https://a.edu/new": page("New", text(1)),
        "https://b.edu/ok": page("OK", text(2)),
    }
    crawler = build_crawler(
        pages,
        index=FakeIndex(preloaded=["https://a.edu/1", "https://a.edu/2"]),
    )
    crawler.MAX_PAGES_PER_DOMAIN = 2
    crawler.add_seed("https://b.edu/r")
    crawler.add_seed("https://b.edu/ok")

    report = crawler.run(max_pages=1)

    assert report["deferred"] == 1
    assert report["new"] == 1
    assert crawler.frontier.status("https://b.edu/r") == "deferred"


# ------------------------------------------- metadata, canonical, dedup

def test_metadata_is_stored_with_generated_description():
    pages = {"https://a.edu/": page("Home", TEXT, head='<meta name="foo" content="x">')}
    crawler = build_crawler(pages)
    crawler.add_seed("https://a.edu/")

    crawler.run(max_pages=1)

    row = crawler.page_store.get("https://a.edu/")
    assert row["title"] == "Home"
    assert row["description_source"] == "extracted"
    assert row["description"] in "Home " + TEXT or TEXT.rstrip(".") in row["description"]
    assert row["headings"] == ["Home"]
    assert row["lang"] == "en"


def test_meta_description_is_preferred():
    pages = {
        "https://a.edu/": page(
            "Home", TEXT,
            head='<meta name="description" content="Official summary of the site">',
        )
    }
    crawler = build_crawler(pages)
    crawler.add_seed("https://a.edu/")

    crawler.run(max_pages=1)

    row = crawler.page_store.get("https://a.edu/")
    assert (row["description"], row["description_source"]) == (
        "Official summary of the site", "meta"
    )


def test_trusted_canonical_is_used_and_aliased():
    pages = {
        "https://a.edu/home?ref=1": page(
            "Home", TEXT,
            head='<link rel="canonical" href="https://a.edu/home">',
        )
    }
    crawler = build_crawler(pages)
    crawler.add_seed("https://a.edu/home?ref=1")

    crawler.run(max_pages=1)

    assert set(crawler.parts["index"].docs) == {"https://a.edu/home"}
    assert crawler.page_store.resolve("https://a.edu/home?ref=1") == "https://a.edu/home"


@pytest.mark.parametrize(
    "canonical",
    [
        "https://b.edu/stolen",          # different site
        "https://evil.example/x",        # unapproved
        "https://a.edu/private/x",       # robots-disallowed
        "https://a.edu/photo.png",       # not a page
    ],
)
def test_untrusted_canonicals_are_ignored(canonical):
    pages = {
        "https://a.edu/page": page(
            "Home", TEXT, head='<link rel="canonical" href="%s">' % canonical
        )
    }
    crawler = build_crawler(pages, robots=FakeRobots(["https://a.edu/private"]))
    crawler.add_seed("https://a.edu/page")

    report = crawler.run(max_pages=1)

    assert set(crawler.parts["index"].docs) == {"https://a.edu/page"}
    assert report["canonical_rejected"] == 1


def test_redirect_final_url_is_indexed_and_requested_url_aliased():
    pages = {
        "https://a.edu/old": {"redirect_to": "https://a.edu/new"},
        "https://a.edu/new": page("New", TEXT),
    }
    crawler = build_crawler(pages)
    crawler.add_seed("https://a.edu/old")

    crawler.run(max_pages=1)

    assert set(crawler.parts["index"].docs) == {"https://a.edu/new"}
    assert crawler.page_store.resolve("https://a.edu/old") == "https://a.edu/new"


def test_duplicate_content_on_same_domain_is_indexed_once():
    pages = {
        "https://a.edu/one": page("Same", TEXT),
        "https://a.edu/two": page("Same", TEXT),
    }
    crawler = build_crawler(pages)
    crawler.add_seed("https://a.edu/one")
    crawler.add_seed("https://a.edu/two")

    report = crawler.run(max_pages=5)

    assert set(crawler.parts["index"].docs) == {"https://a.edu/one"}
    assert report["duplicates"] == 1 and report["new"] == 1
    assert report["domain_counts"] == {"a.edu": 1}
    assert crawler.page_store.resolve("https://a.edu/two") == "https://a.edu/one"


# ------------------------------------------------ database / updating

def test_changed_content_updates_and_unchanged_content_skips_indexing():
    pages = {"https://a.edu/p": page("P", text(1))}
    crawler = build_crawler(pages)
    crawler.add_seed("https://a.edu/p")
    index = crawler.parts["index"]

    assert crawler.process_url("https://a.edu/p", 0, {})["status"] == "new"
    assert crawler.process_url("https://a.edu/p", 0, {})["status"] == "unchanged"
    assert len(index.calls) == 1

    crawler.parts["fetcher"].pages["https://a.edu/p"] = page("P", text(2))

    assert crawler.process_url("https://a.edu/p", 0, {})["status"] == "updated"
    assert len(index.calls) == 2
    assert index.docs["https://a.edu/p"][1].endswith("entirely, with enough words.")
    assert "number 2" in index.docs["https://a.edu/p"][1]
    assert crawler.page_store.count() == 1


def test_indexing_failure_keeps_old_metadata_and_recovers():
    pages = {"https://a.edu/p": page("P", text(1))}
    crawler = build_crawler(pages)
    crawler.add_seed("https://a.edu/p")
    crawler.process_url("https://a.edu/p", 0, {})
    old_hash = crawler.page_store.get("https://a.edu/p")["content_hash"]

    crawler.parts["fetcher"].pages["https://a.edu/p"] = page("P", text(2))
    crawler.parts["index"].fail_for.add("https://a.edu/p")

    with pytest.raises(RuntimeError):
        crawler.process_url("https://a.edu/p", 0, {})

    assert crawler.page_store.get("https://a.edu/p")["content_hash"] == old_hash

    crawler.parts["index"].fail_for.clear()
    assert crawler.process_url("https://a.edu/p", 0, {})["status"] == "updated"


def test_indexing_failure_in_run_is_retryable_and_leaves_no_record():
    pages = {"https://a.edu/p": page("P", text(1))}
    index = FakeIndex()
    index.fail_for.add("https://a.edu/p")
    crawler = build_crawler(pages, index=index)
    crawler.add_seed("https://a.edu/p")

    report = crawler.run(max_pages=1)

    assert report["failed"] == 1
    assert crawler.frontier.failures[0][2] is True
    assert crawler.page_store.count() == 0
    assert crawler.frontier.status("https://a.edu/p") == "retry"


# --------------------------------------------------- failure handling

def test_failure_classification():
    pages = {
        "https://a.edu/empty": "<html><body></body></html>",
        "https://a.edu/policy": page("P", TEXT),
        "https://a.edu/timeout": page("T", TEXT),
    }
    crawler = build_crawler(pages)
    crawler.parts["fetcher"].raise_on["https://a.edu/policy"] = RequestPolicyError("blocked")
    crawler.parts["fetcher"].raise_on["https://a.edu/timeout"] = FetchError("timeout")

    for name in ("empty", "policy", "timeout", "missing"):
        crawler.add_seed("https://a.edu/" + name)

    report = crawler.run(max_pages=10)

    retryable = {url: flag for url, _, flag in crawler.frontier.failures}
    assert retryable == {
        "https://a.edu/empty": False,
        "https://a.edu/policy": False,
        "https://a.edu/timeout": True,
        "https://a.edu/missing": True,
    }
    assert report["failed"] == 4 and report["non_retryable_failures"] == 2


def test_keyboard_interrupt_defers_url_and_stops_cleanly():
    crawler = build_crawler({})
    crawler.parts["fetcher"].raise_on["https://a.edu/p"] = KeyboardInterrupt()
    crawler.add_seed("https://a.edu/p")

    with pytest.raises(KeyboardInterrupt):
        crawler.run(max_pages=1)

    assert crawler.frontier.status("https://a.edu/p") == "deferred"
    assert crawler.running is False


@pytest.mark.parametrize("bad", [0, -1, "x", None])
def test_run_validates_max_pages(bad):
    with pytest.raises(ValueError):
        build_crawler({}).run(max_pages=bad)


def test_hard_page_limit_still_applies():
    crawler = build_crawler({})
    assert VindhyaCrawler.HARD_MAX_PAGES == 100
    assert VindhyaCrawler.HARD_MAX_DEPTH == 3
    assert VindhyaCrawler.MAX_PAGES_PER_DOMAIN == 20
    assert crawler.run(max_pages=10**6)["processed"] == 0


def test_close_closes_everything():
    crawler = build_crawler({})
    crawler.close()

    assert crawler.parts["frontier"].closed
    assert crawler.parts["index"].closed
    assert crawler.parts["moderation"].closed
