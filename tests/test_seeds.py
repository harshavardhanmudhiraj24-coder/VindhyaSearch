import pytest

from crawler.seeds import load_seeds, parse_seed_lines
from tests.fakes import FakeAllowlist


def test_parses_comments_blank_lines_and_inline_comments():
    result = parse_seed_lines(
        [
            "# approved student sites",
            "",
            "https://a.edu/   # main site",
            "   ",
        ]
    )

    assert result.seeds == ["https://a.edu/"]
    assert result.rejected == []


def test_bare_domain_gets_https():
    assert parse_seed_lines(["a.edu"]).seeds == ["https://a.edu/"]


def test_duplicates_after_normalization_are_dropped_and_counted():
    result = parse_seed_lines(
        ["https://A.edu", "https://a.edu/", "https://a.edu/#top", "a.edu"]
    )

    assert result.seeds == ["https://a.edu/"]
    assert result.duplicates == 3


def test_invalid_and_unsafe_lines_are_reported_with_line_numbers():
    result = parse_seed_lines(
        ["ftp://a.edu/x", "https://localhost/", "two words", "https://a.edu/logo.png"]
    )

    assert result.seeds == []
    assert [item[0] for item in result.rejected] == [1, 2, 3, 4]


def test_allowlist_is_enforced():
    allowlist = FakeAllowlist({"a.edu"})
    result = parse_seed_lines(
        ["https://a.edu/", "https://evil.example/"], allowlist
    )

    assert result.seeds == ["https://a.edu/"]
    assert result.rejected[0][2] == "not an approved website"


def test_load_from_file_handles_bom(tmp_path):
    path = tmp_path / "student_seeds.txt"
    path.write_text("﻿https://a.edu/\nhttps://b.edu/\n", encoding="utf-8")

    assert load_seeds(str(path)).seeds == ["https://a.edu/", "https://b.edu/"]


def test_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_seeds(str(tmp_path / "nope.txt"))
