import gzip

import pytest

from crawler.fetcher import FetchError
from crawler.sitemaps import (
    SitemapDiscoverer,
    SitemapError,
    SitemapParseError,
    decompress_if_gzip,
    extract_robots_sitemaps,
    parse_sitemap,
)
from tests.fakes import FakeAllowlist, FakeFetcher

NS = "http://www.sitemaps.org/schemas/sitemap/0.9"


def urlset(*urls, extra=""):
    items = "".join("<url><loc>%s</loc>%s</url>" % (u, extra) for u in urls)
    return '<?xml version="1.0"?><urlset xmlns="%s">%s</urlset>' % (NS, items)


def index(*urls):
    items = "".join("<sitemap><loc>%s</loc></sitemap>" % u for u in urls)
    return '<sitemapindex xmlns="%s">%s</sitemapindex>' % (NS, items)


# ---------------- parsing ----------------

def test_parse_urlset_with_namespace_lastmod_priority():
    xml = (
        '<urlset xmlns="%s"><url><loc> https://a.edu/x </loc>'
        "<lastmod>2026-01-02</lastmod><priority>0.8</priority></url>"
        "<url><loc></loc></url></urlset>" % NS
    )
    parsed = parse_sitemap(xml)

    assert parsed.kind == "urlset"
    assert len(parsed.entries) == 1
    assert parsed.entries[0].url == "https://a.edu/x"
    assert parsed.entries[0].lastmod == "2026-01-02"
    assert parsed.entries[0].priority == 0.8


def test_parse_index():
    parsed = parse_sitemap(index("https://a.edu/s1.xml", "https://a.edu/s2.xml"))

    assert parsed.kind == "index"
    assert [e.url for e in parsed.entries] == [
        "https://a.edu/s1.xml",
        "https://a.edu/s2.xml",
    ]


def test_bad_priority_is_ignored_and_clamped():
    xml = urlset("https://a.edu/1", extra="<priority>abc</priority>")
    assert parse_sitemap(xml).entries[0].priority is None

    xml = urlset("https://a.edu/1", extra="<priority>7</priority>")
    assert parse_sitemap(xml).entries[0].priority == 1.0


@pytest.mark.parametrize(
    "bad",
    ["", "   ", "not xml", "<urlset><url></urlset>", "<html></html>"],
)
def test_malformed_sitemaps_raise(bad):
    with pytest.raises(SitemapParseError):
        parse_sitemap(bad)


def test_entity_expansion_is_rejected():
    bomb = (
        '<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY a "aaaa">]>'
        "<urlset><url><loc>&a;</loc></url></urlset>"
    )

    with pytest.raises(SitemapParseError):
        parse_sitemap(bomb)


def test_entry_cap():
    xml = urlset(*["https://a.edu/%d" % i for i in range(50)])
    assert len(parse_sitemap(xml, max_entries=10).entries) == 10


def test_gzip_roundtrip_and_size_cap():
    data = gzip.compress(urlset("https://a.edu/1").encode())
    assert b"https://a.edu/1" in decompress_if_gzip(data)

    bomb = gzip.compress(b"0" * 100000)

    with pytest.raises(SitemapError):
        decompress_if_gzip(bomb, max_bytes=1000)

    with pytest.raises(SitemapError):
        decompress_if_gzip(b"x" * 2000, max_bytes=1000)

    with pytest.raises(SitemapParseError):
        decompress_if_gzip(b"\x1f\x8bgarbage")


def test_extract_robots_sitemaps():
    robots = (
        "User-agent: *\nDisallow: /private\n"
        "Sitemap: https://a.edu/sitemap.xml\n"
        "sitemap:/relative.xml  # comment\n"
        "Sitemap: https://a.edu/sitemap.xml\n"
        "Sitemap: javascript:alert(1)\n"
    )

    assert extract_robots_sitemaps(robots, "https://a.edu/robots.txt") == [
        "https://a.edu/sitemap.xml",
        "https://a.edu/relative.xml",
    ]


# ---------------- discovery ----------------

def discoverer(pages, sites=("a.edu",), **kwargs):
    fetcher = FakeFetcher(pages)
    seen = []
    return (
        SitemapDiscoverer(
            fetcher,
            FakeAllowlist(sites),
            before_request=seen.append,
            **kwargs
        ),
        fetcher,
        seen,
    )


def test_discovers_via_robots_declaration():
    pages = {
        "https://a.edu/robots.txt": "Sitemap: https://a.edu/custom-map.xml\n",
        "https://a.edu/custom-map.xml": urlset("https://a.edu/p1", "https://a.edu/p2"),
    }
    found, fetcher, seen = discoverer(pages)

    entries = found.discover("https://a.edu/")

    assert [e.url for e in entries] == ["https://a.edu/p1", "https://a.edu/p2"]
    assert "https://a.edu/sitemap.xml" not in fetcher.fetched
    assert "https://a.edu/robots.txt" in seen
    assert "https://a.edu/custom-map.xml" in seen  # policy hook saw every fetch


def test_falls_back_to_sitemap_xml():
    pages = {"https://a.edu/sitemap.xml": urlset("https://a.edu/p1")}
    found, fetcher, _ = discoverer(pages)

    assert [e.url for e in found.discover("https://a.edu")] == ["https://a.edu/p1"]


def test_sitemap_index_is_followed_and_nested_depth_limited():
    pages = {
        "https://a.edu/sitemap.xml": index("https://a.edu/s1.xml"),
        "https://a.edu/s1.xml": index("https://a.edu/s2.xml"),
        "https://a.edu/s2.xml": index("https://a.edu/s3.xml"),
        "https://a.edu/s3.xml": urlset("https://a.edu/too-deep"),
    }
    found, fetcher, _ = discoverer(pages, max_index_depth=2)

    assert found.discover("https://a.edu/") == []
    assert "https://a.edu/s3.xml" not in fetcher.fetched

    pages["https://a.edu/s2.xml"] = urlset("https://a.edu/ok")
    found, _, _ = discoverer(pages, max_index_depth=2)

    assert [e.url for e in found.discover("https://a.edu/")] == ["https://a.edu/ok"]


def test_index_cycle_does_not_loop():
    pages = {
        "https://a.edu/sitemap.xml": index("https://a.edu/sitemap.xml", "https://a.edu/b.xml"),
        "https://a.edu/b.xml": index("https://a.edu/sitemap.xml"),
    }
    found, fetcher, _ = discoverer(pages)

    assert found.discover("https://a.edu/") == []
    assert fetcher.fetched.count("https://a.edu/sitemap.xml") <= 2  # robots miss + 1


def test_sitemap_count_cap():
    children = ["https://a.edu/s%d.xml" % i for i in range(30)]
    pages = {"https://a.edu/sitemap.xml": index(*children)}
    pages.update({c: urlset(c.replace("s", "p")) for c in children})
    found, _, _ = discoverer(pages, max_sitemaps_per_origin=5)

    found.discover("https://a.edu/")

    assert found.last_stats["sitemaps_fetched"] == 5


def test_filters_cross_site_unapproved_unsafe_and_duplicate_entries():
    pages = {
        "https://a.edu/sitemap.xml": urlset(
            "https://a.edu/ok",
            "https://a.edu/ok#dup",
            "https://other.edu/x",
            "https://a.edu/photo.jpg",
            "javascript:alert(1)",
            "http://127.0.0.1/admin",
            "https://www.a.edu/www-variant",
        )
    }
    found, _, _ = discoverer(pages)

    urls = [e.url for e in found.discover("https://a.edu/")]

    assert urls == ["https://a.edu/ok", "https://www.a.edu/www-variant"]


def test_allowlist_blocks_unapproved_declared_sitemap():
    pages = {
        "https://a.edu/robots.txt": "Sitemap: https://evil.example/map.xml\n",
        "https://evil.example/map.xml": urlset("https://a.edu/x"),
    }
    found, fetcher, _ = discoverer(pages)

    found.discover("https://a.edu/")

    assert "https://evil.example/map.xml" not in fetcher.fetched


def test_url_cap_and_priority_order():
    xml = (
        '<urlset xmlns="%s">'
        "<url><loc>https://a.edu/low</loc><priority>0.1</priority></url>"
        "<url><loc>https://a.edu/high</loc><priority>0.9</priority></url>"
        "<url><loc>https://a.edu/mid</loc></url></urlset>" % NS
    )
    found, _, _ = discoverer(
        {"https://a.edu/sitemap.xml": xml}, max_urls_per_origin=2
    )

    assert [e.url for e in found.discover("https://a.edu/")] == [
        "https://a.edu/high",
        "https://a.edu/mid",
    ]


def test_fetch_and_parse_errors_are_contained():
    pages = {
        "https://a.edu/robots.txt": (
            "Sitemap: https://a.edu/missing.xml\n"
            "Sitemap: https://a.edu/broken.xml\n"
            "Sitemap: https://a.edu/good.xml\n"
        ),
        "https://a.edu/broken.xml": "<<<not xml",
        "https://a.edu/good.xml": urlset("https://a.edu/p"),
    }
    found, _, _ = discoverer(pages)

    assert [e.url for e in found.discover("https://a.edu/")] == ["https://a.edu/p"]
    assert found.last_stats["errors"] == 2


def test_policy_denial_on_sitemap_is_contained():
    def deny(url):
        if url.endswith("sitemap.xml"):
            raise FetchError("robots says no")

    fetcher = FakeFetcher({"https://a.edu/sitemap.xml": urlset("https://a.edu/p")})
    found = SitemapDiscoverer(fetcher, FakeAllowlist({"a.edu"}), before_request=deny)

    assert found.discover("https://a.edu/") == []


def test_gzipped_sitemap_from_fetcher_bytes():
    body = gzip.compress(urlset("https://a.edu/gz").encode())
    found, _, _ = discoverer({"https://a.edu/sitemap.xml": body})

    assert [e.url for e in found.discover("https://a.edu/")] == ["https://a.edu/gz"]
