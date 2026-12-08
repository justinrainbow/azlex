import pytest

from azlex import sessions


@pytest.mark.parametrize(
    "year,label",
    [
        (2026, "57th Legislature, 2nd Regular Session"),
        (2025, "57th Legislature, 1st Regular Session"),
        (2010, "49th Legislature, 2nd Regular Session"),
        (2003, "46th Legislature, 1st Regular Session"),
        (1989, "39th Legislature, 1st Regular Session"),
    ],
)
def test_session_label(year, label):
    assert sessions.session_label(year) == label


def test_session_slug():
    assert sessions.session_slug("57th Legislature, 2nd Regular Session") == "57th-legislature-2nd-regular-session"


def test_parse_banner():
    text = "The Arizona Revised Statutes have been updated to include the revised sections from the 54th Legislature, 2nd  Regular Session."
    assert sessions.parse_banner(text) == (2020, "54th Legislature, 2nd Regular Session")
    assert sessions.parse_banner("nothing here") is None
    assert sessions.parse_banner(None) is None


def test_capture_bucketing():
    assert sessions.compilation_year_from_capture("20250126213501") == 2024
    assert sessions.compilation_year_from_capture("20251015000000") == 2025
    assert sessions.compilation_year_from_capture("20030223013626") == 2002


def test_ordinal_words():
    assert sessions.ordinal_word_to_int("First") == 1
    assert sessions.ordinal_word_to_int("Fifty-seventh") == 57
    assert sessions.ordinal_word_to_int("Twenty-Second") == 22
    assert sessions.ordinal_word_to_int("57th") == 57
    assert sessions.ordinal_word_to_int("banana") is None
