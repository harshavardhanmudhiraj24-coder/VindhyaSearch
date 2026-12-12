from parser.metadata import (
    choose_description,
    content_hash,
    extract_metadata,
    truncate_words,
)

HTML = """
<html lang="EN-in"><head>
<title>  Intro to
 Physics </title>
<title>Second title ignored</title>
<link rel="Canonical alternate" href="/physics/intro?utm_source=x#top">
<meta name="description" content="  A first course in   mechanics. ">
<meta property="og:description" content="OG text that is long enough">
<meta property="og:title" content="OG Title">
<meta name="robots" content="NoIndex, follow">
<style>h1 { color: red }</style>
<script>var x = "<h1>not a heading</h1>";</script>
</head><body>
<h1>Mechanics</h1><h2>Newton <em>laws</em></h2><h3>Energy</h3><h4>Skip</h4>
</body></html>
"""


def test_extracts_core_fields():
    meta = extract_metadata(HTML, "https://a.edu/start")

    assert meta.title == "Intro to Physics"
    assert meta.canonical_url == "https://a.edu/physics/intro"
    assert meta.meta_description == "A first course in mechanics."
    assert meta.og_description == "OG text that is long enough"
    assert meta.og_title == "OG Title"
    assert meta.lang == "en-in"
    assert meta.headings == ["Mechanics", "Newton laws", "Energy"]


def test_robots_meta_flags():
    assert extract_metadata(HTML).noindex is True
    assert extract_metadata(HTML).nofollow is False

    meta = extract_metadata('<meta name="robots" content="none">')
    assert meta.noindex and meta.nofollow

    meta = extract_metadata('<meta name="robots" content="nofollow">')
    assert meta.nofollow and not meta.noindex

    meta = extract_metadata('<meta name="VindhyaSearchBot" content="noindex">')
    assert meta.noindex


def test_unusable_canonical_is_dropped():
    meta = extract_metadata(
        '<link rel="canonical" href="javascript:alert(1)">', "https://a.edu/"
    )
    assert meta.canonical_url is None


def test_bytes_and_garbage_input_never_raise():
    assert extract_metadata(b"<title>Bytes</title>").title == "Bytes"
    assert extract_metadata(b"\xff\xfe<<<<").title == ""
    assert extract_metadata("").title == ""
    assert extract_metadata(None).headings == []


def test_heading_limits():
    html = "".join("<h2>h%d</h2>" % i for i in range(40))
    assert len(extract_metadata(html).headings) == 20

    long = "<h1>" + "word " * 200 + "</h1>"
    assert len(extract_metadata(long).headings[0]) <= 203


def test_unicode_titles_and_headings():
    meta = extract_metadata("<title>भौतिकी परिचय</title><h1>గణితం</h1>")
    assert meta.title == "भौतिकी परिचय"
    assert meta.headings == ["గణితం"]


# ---------------- descriptions ----------------

BODY = (
    "Home | Courses | About. Mechanics is the study of motion and forces acting "
    "on bodies in everyday situations. More text follows here."
)


def test_meta_description_wins():
    assert choose_description("Short but real description", "og text here long enough", BODY) == (
        "Short but real description",
        "meta",
    )


def test_og_used_only_when_meaningful_and_not_title():
    assert choose_description("", "A decent OG description here", BODY, "Title")[1] == "og"
    assert choose_description("", "Same As Title Here Today", BODY, "same as title here today")[1] == "extracted"
    assert choose_description("", "too short", BODY)[1] == "extracted"


def test_extractive_description_is_a_substring_and_bounded():
    text, source = choose_description("", "", BODY)

    assert source == "extracted"
    assert text.startswith("Mechanics is the study of motion")
    assert len(text) <= 163
    assert text.rstrip(".") in BODY  # nothing invented


def test_no_source_means_empty_not_invented():
    assert choose_description("", "", "") == ("", "none")
    assert choose_description("", "", "tiny") == ("", "none")


def test_truncate_words_respects_boundaries():
    out = truncate_words("alpha beta gamma delta", 12)
    assert out == "alpha beta..."
    assert truncate_words("short", 50) == "short"


# ---------------- hash ----------------

def test_content_hash_is_stable_and_sensitive():
    base = content_hash("T", "D", ["H"], "body  text")

    assert base == content_hash(" T ", "D", ["H"], "body text")
    assert base != content_hash("T2", "D", ["H"], "body text")
    assert base != content_hash("T", "D2", ["H"], "body text")
    assert base != content_hash("T", "D", ["H", "H2"], "body text")
    assert base != content_hash("T", "D", ["H"], "body text!")
