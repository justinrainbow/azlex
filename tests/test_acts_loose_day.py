"""An approval day with a glyph run into it, or cut short, is not read as its first digit (acts.parse_signed), and an
unread approval takes the bill file's day where it fits the filing (signed_dates.settle)."""

import datetime as dt
import sqlite3

import pytest

from azlex_tools import index
from azlex_tools.session_laws import acts, signed_dates


@pytest.mark.parametrize(
    "close,year",
    [
        # Laws 1976, ch. 154 (filed June 28); ch. 47 (the Senate's final vote May 25)
        ("Aprroved by the Governor -— June 2&7, 1976\n\nFiled Nn the office of the Secretary of State ~ June 28, 1976", 1976),
        ("Approved by Governor -— May 8&6, 1976\n\nHited in the office o, > Seeretary of Stale - May 8&7, 1976", 1976),
        # Laws 1975, ch. 35 (filed May 12)
        ("Approved by the Governor -— May 2 Ye AN\n\nFiled in the Office of the Secretary of State - May 12, 1975", 1975),
        # Laws 1988, ch. 335 (filed July 14; the bill file reads 07/13)
        ("Approved by the Governor, July 1&, 1988.\n\nFiled in the Office of the Secretary of State, July 14, 1988.", 1988),
    ],
)
def test_a_damaged_day_is_not_read_as_its_first_digit(close, year):
    assert acts.parse_signed([acts.Unit(number="9", text="Sec. 9. ...\n\n" + close)], year) is None


@pytest.mark.parametrize(
    "close,year,day",
    [
        ("Approved by the or - May 14, 1975\n\nFiled in the Office of the Secretary of State - May 14, 1975", 1975, (5, 14)),
        # a one-digit day with a misread year is whole: Laws 1943, ch. 17; 1999, ch. 7; 1975, ch. 14
        (
            "Approved by the Governor March 2, 19438.\n\nFiled in the Office of the Secretary of State March 2, 1943.",
            1943,
            (3, 2),
        ),
        ("Approved by the Governor April 1, 199.\n\nFiled in the Office of the Secretary of State April 2, 1999.", 1999, (4, 1)),
        ("Approved by the Governor - May 1, 197\n\nFiled in the Office of the Secretary of Stgte — May 1, 1975", 1975, (5, 1)),
        # no year read, the filing on the same day
        ("Approved by the Governor - May 2\n\nFiled in the Office of the Secretary of State - May 2, 1975", 1975, (5, 2)),
    ],
)
def test_a_whole_day_is_still_read(close, year, day):
    assert acts.parse_signed([acts.Unit(number="9", text=close)], year) == dt.date(year, *day)


def test_an_unread_approval_takes_the_bill_files_day(monkeypatch, tmp_path):
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, path, effective_kind, effective_date)"
        " VALUES (12283, 's88', 1988, 'act', '335', 'SB1236', 'p', 'general', '1988-09-30')"
    )
    close = "Approved by the Governor, July 1&, 1988.\n\nFiled in the Office of the Secretary of State, July 14, 1988."
    con.execute("INSERT INTO act_units (act_id, number, body_z) VALUES (12283, '9', ?)", (index.z(close),))
    found = {("s88", "SB1236"): {"1988-07-13": "the bill file's record of the signing (senate file 270801 pp. 1-2)"}}
    monkeypatch.setattr(signed_dates, "_bill_file_dates", lambda root: found)
    signed_dates.settle(con, tmp_path, log=lambda *a: None)
    signed, source = con.execute("SELECT signed_date, signed_source FROM acts").fetchone()
    assert signed == "1988-07-13" and "senate file 270801" in source and "filed on July 14, 1988" in source
