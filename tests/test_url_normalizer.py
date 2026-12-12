import pytest

from crawler.url_normalizer import (
    has_skippable_extension,
    is_crawlable_url,
    looks_like_crawler_trap,
    normalize_url,
    origin_of,
    same_site,
    site_of,
)


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("HTTP://Example.EDU", "http://example.edu/"),
        ("https://example.edu/a#section", "https://example.edu/a"),
        ("https://example.edu:443/a", "https://example.edu/a"),
        ("http://example.edu:80/", "http://example.edu/"),
        ("https://example.edu:8443/a", "https://example.edu:8443/a"),
        ("https://example.edu/a/../b", "https://example.edu/b"),
        ("https://example.edu//a///b", "https://example.edu/a/b"),
        ("https://example.edu/a/", "https://example.edu/a/"),
        ("https://example.edu/a?b=2&a=1", "https://example.edu/a?a=1&b=2"),
        (
            "https://example.edu/a?utm_source=x&id=7&fbclid=z",
            "https://example.edu/a?id=7",
        ),
        ("https://example.edu/%e0%a4%85", "https://example.edu/%E0%A4%85"),
        ("  https://example.edu/a  ", "https://example.edu/a"),
        ("https://example.edu./a", "https://example.edu/a"),
    ],
)
def test_normalizes(raw, expected):
    assert normalize_url(raw) == expected


def test_resolves_relative_against_base():
    assert (
        normalize_url("../x?utm_medium=a#f", base="https://e.edu/a/b/c")
        == "https://e.edu/a/x"
    )
    assert normalize_url("/root", base="https://e.edu/a/b") == "https://e.edu/root"


def test_idempotent():
    once = normalize_url("HTTPS://E.edu//a/./b/../c?z=1&a=2#frag")
    assert normalize_url(once) == once


def test_idna_host():
    assert normalize_url("https://bücher.example/") == "https://xn--bcher-kva.example/"


@pytest.mark.parametrize(
    "bad",
    [
        None,
        "",
        "   ",
        123,
        "mailto:a@b.edu",
        "javascript:alert(1)",
        "ftp://example.edu/file",
        "file:///etc/passwd",
        "data:text/html,hi",
        "https://user:pw@example.edu/",
        "https://localhost/",
        "http://127.0.0.1/",
        "http://10.0.0.5/admin",
        "http://169.254.169.254/latest",
        "http://[::1]/",
        "https://printer.local/",
        "https://exa mple.edu/",
        "https://example.edu/\x00",
        "https://" + "a" * 3000 + ".edu/",
        "https://",
        "https://example.edu:notaport/",
    ],
)
def test_rejects_unsafe_or_invalid(bad):
    assert normalize_url(bad) is None


def test_skippable_extensions():
    assert has_skippable_extension("https://e.edu/a/photo.JPG")
    assert has_skippable_extension("https://e.edu/a.pdf")
    assert not has_skippable_extension("https://e.edu/a.html")
    assert not has_skippable_extension("https://e.edu/a.b/page")
    assert not is_crawlable_url("https://e.edu/logo.png")


def test_trap_detection():
    assert looks_like_crawler_trap("https://e.edu/a/b/a/b/a/b/")
    assert looks_like_crawler_trap("https://e.edu/" + "/".join("s%d" % i for i in range(13)))
    assert looks_like_crawler_trap(
        "https://e.edu/?" + "&".join("p%d=1" % i for i in range(9))
    )
    assert not looks_like_crawler_trap("https://e.edu/courses/cs/intro")


def test_site_helpers():
    assert site_of("https://www.Example.edu/x") == "example.edu"
    assert same_site("https://www.example.edu/", "http://example.edu/a")
    assert not same_site("https://example.edu/", "https://other.edu/")
    assert not same_site("", "")
    assert origin_of("https://e.edu:8443/a/b?x=1") == "https://e.edu:8443"
