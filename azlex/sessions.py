"""Arizona legislature/session arithmetic and slug helpers.

Arizona's 1st Legislature met in 1912; each legislature spans two years
with a 1st Regular Session in the odd year and a 2nd Regular Session in
the even year (57th Legislature = 2025-2026). The formula below matches the
session list published on azleg.gov back to 1989.
"""

from __future__ import annotations

import re

_ORDINAL_WORDS = {
    "first": 1,
    "second": 2,
    "third": 3,
    "fourth": 4,
    "fifth": 5,
    "sixth": 6,
    "seventh": 7,
    "eighth": 8,
    "ninth": 9,
    "tenth": 10,
    "eleventh": 11,
    "twelfth": 12,
    "thirteenth": 13,
    "fourteenth": 14,
    "fifteenth": 15,
    "sixteenth": 16,
    "seventeenth": 17,
    "eighteenth": 18,
    "nineteenth": 19,
    "twentieth": 20,
    "thirtieth": 30,
    "fortieth": 40,
    "fiftieth": 50,
    "sixtieth": 60,
    "seventieth": 70,
}
_TENS_WORDS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70}


def ordinal(n: int) -> str:
    if 10 <= n % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def ordinal_word_to_int(word: str) -> int | None:
    """'Fifty-seventh' -> 57, 'First' -> 1, '57th' -> 57; also 'Forty eighth', 'twentyfirst' and a word with stray hyphens
    ('-first-'), as a printed date gives them (the one reader of ordinal words: committees and session_dates use it)."""
    w = re.sub(r"-+", "-", word.strip().lower().replace(" ", "-")).strip("-")
    m = re.fullmatch(r"(\d+)(st|nd|rd|th)?", w)
    if m:
        return int(m.group(1))
    if w in _ORDINAL_WORDS:
        return _ORDINAL_WORDS[w]
    m = re.fullmatch(r"(" + "|".join(_TENS_WORDS) + r")-?(\w+)", w)
    if m and m.group(2) in _ORDINAL_WORDS:
        return _TENS_WORDS[m.group(1)] + _ORDINAL_WORDS[m.group(2)]
    return None


# each chamber's seats from 1967: thirty districts, a senator and two representatives each
SEATS = {"senate": 30, "house": 60}


def legislature_for_year(year: int) -> int:
    return (year - 1913) // 2 + 1


def regular_session_for_year(year: int) -> int:
    return 1 if year % 2 else 2


def year_for(legislature: int, regular_session: int) -> int:
    return 1913 + (legislature - 1) * 2 + (0 if regular_session == 1 else 1)


def session_label(year: int) -> str:
    leg = legislature_for_year(year)
    sess = regular_session_for_year(year)
    return f"{ordinal(leg)} Legislature, {ordinal(sess)} Regular Session"


def session_name(slug: str) -> str:
    """A session's slug as words, for text a reader sees: "47th-legislature-1st-regular-session" -> "the 47th
    Legislature, 1st Regular Session"; "4th-legislature-special-session" -> "the 4th Legislature, Special Session".
    A slug of another shape is returned as it is."""
    m = re.fullmatch(r"(\d+(?:st|nd|rd|th))-legislature-(?:(\d+(?:st|nd|rd|th))-)?(regular|special)-session", slug)
    if not m:
        return slug
    leg, n, kind = m.groups()
    return f"the {leg} Legislature, " + (f"{n} " if n else "") + f"{kind.title()} Session"


def session_slug(label: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")
    return s


_BANNER_RE = re.compile(
    r"(\d+)(?:st|nd|rd|th)\s+Legislature,?\s+(\d+)(?:st|nd|rd|th)\s+(Regular|Special)\s+Session",
    re.I,
)


def parse_banner(text: str | None) -> tuple[int, str] | None:
    """Parse 'updated to include the revised sections from the 57th
    Legislature, 2nd Regular Session' -> (2026, '57th Legislature, 2nd Regular Session')."""
    if not text:
        return None
    m = _BANNER_RE.search(text)
    if not m:
        return None
    leg, sess, kind = int(m.group(1)), int(m.group(2)), m.group(3).title()
    if kind == "Regular":
        year = year_for(leg, sess)
    else:
        # Special sessions are folded into the legislature's regular-year
        # numbering; a 1st special session happens in the 1st regular year.
        year = year_for(leg, 1 if sess <= 1 else 2)
    return year, f"{ordinal(leg)} Legislature, {ordinal(sess)} {kind} Session"


def compilation_year_from_capture(ts: str) -> int:
    """Wayback timestamp -> compilation year. azleg.gov republishes the ARS each
    September after the session; a capture before October reflects the
    previous year's compilation."""
    year, month = int(ts[:4]), int(ts[4:6])
    return year if month >= 10 else year - 1


def compilation_year_from_creation(iso_date: str) -> int:
    """'<!Creation Date: 09/09/24>' -> 2024. A date in the first half of the
    year is a correction to the previous session's compilation."""
    year, month = int(iso_date[:4]), int(iso_date[5:7])
    return year if month >= 7 else year - 1
