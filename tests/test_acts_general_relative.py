"""An effective date given by the act's own session's general effective date ("from and after the last day of the
month of the general effective date of the fifty-second legislature, first regular session"; "one year from and after
the general effective date ...") is computed from that date and the row's basis says so; a sentence naming another
session is left as read. The clauses are the acts' own words."""

import datetime as dt

import pytest

from azlex_tools.session_laws import acts

AMEND = "Sec. {n}. Section {s}, Arizona Revised Statutes, is amended to read:\n\n{s}. Text"


def _rows(path: str, clause: str, amended: list[tuple[str, str]], general: dt.date) -> dict[str | None, tuple]:
    units = [acts.Unit(number=n, kind="", text=AMEND.format(n=n, s=s), path=path) for n, s in amended]
    units.append(acts.Unit(number="99", kind="", text=f"Sec. 99. Effective date\n\n{clause}", path=path))
    changes = [acts.Change(n, "amend", section=s) for n, s in amended]
    acts.parse_effective([acts.classify_unit(u) for u in units], general, None, changes)
    return {c.section: (c.eff_kind, c.eff_date, acts._COMPUTED_NOTE in (c.basis or "")) for c in changes}


P2015 = "ars/2015/52nd-legislature-1st-regular-session/session-laws/sections/chapter-6/section-5.md"
P2018 = "ars/2018/53rd-legislature-2nd-regular-session/session-laws/sections/chapter-287/section-7.md"
P2016 = "ars/2016/52nd-legislature-2nd-regular-session/session-laws/sections/chapter-232/section-60.md"


def test_the_day_after_the_last_day_of_the_month_of_the_general_date():
    # Laws 2015, ch. 6, sec. 5 A: general effective date July 3, 2015
    got = _rows(
        P2015,
        "A. Sections 42-5063, 42-5159 and 42-6012, Arizona Revised Statutes, as amended by this act, are effective from and "
        "after the last day of the month of the general effective date of the fifty-second legislature, first regular "
        "session.",
        [("2", "42-5063"), ("3", "42-5159"), ("4", "42-6012")],
        dt.date(2015, 7, 3),
    )
    assert set(got.values()) == {("stated", dt.date(2015, 8, 1), True)}


def test_one_year_from_and_after_the_general_date():
    # Laws 2018, ch. 287: general effective date August 3, 2018; Council's table lists 8/4/19
    got = _rows(
        P2018,
        "Title 3, chapter 2, article 4.1, Arizona Revised Statutes, as added by this act, and sections 13-3405, 41-619.51, "
        "41-1758, 41-1758.01 and 41-1758.07, Arizona Revised Statutes, as amended by this act, are effective one year from "
        "and after the general effective date of the fifty-third legislature, second regular session.",
        [("2", "13-3405"), ("4", "41-1758")],
        dt.date(2018, 8, 3),
    )
    assert set(got.values()) == {("stated", dt.date(2019, 8, 4), True)}


def test_taxable_periods_beginning_after_the_month_of_the_general_date():
    # Laws 2016, ch. 232, H: general effective date August 6, 2016; Council's table lists 9/1/16
    got = _rows(
        P2016,
        "H. Sections 42-5062 and 42-6004, Arizona Revised Statutes, as amended by this act, are effective for taxable "
        "periods beginning from and after the last day of the month of the general effective date of the fifty-second "
        "legislature, second regular session.",
        [("55", "42-5062"), ("56", "42-6004")],
        dt.date(2016, 8, 6),
    )
    assert set(got.values()) == {("stated", dt.date(2016, 9, 1), True)}


def test_another_sessions_general_date_is_not_computed():
    got = _rows(
        P2015,
        "Section 42-5063, Arizona Revised Statutes, as amended by this act, is effective from and after the last day of the "
        "month of the general effective date of the fifty-first legislature, second regular session.",
        [("2", "42-5063")],
        dt.date(2015, 7, 3),
    )
    assert got["42-5063"] == ("stated", None, False)


@pytest.mark.parametrize("word,n", [("fifty-second", 52), ("fiftieth", 50), ("forty-ninth", 49), ("thirty-first", 31)])
def test_legislature_numbers(word, n):
    assert acts._legislature_number(word) == n


def test_a_notwithstanding_sentence_with_no_date_leaves_the_sections_date():
    # Laws 2004, ch. 274, sec. 8
    got = _rows(
        "ars/2004/46th-legislature-2nd-regular-session/session-laws/sections/chapter-274/section-8.md",
        "A. Section 15-2031, Arizona Revised Statutes, as amended by this act, is effective from and after June 30, 2005.\n\n"
        "B. Notwithstanding subsection A of this section, the school facilities board shall use the provisions of section "
        "15-2031, Arizona Revised Statutes, as amended by this act, in fiscal year 2004-2005 to make calculations under the "
        "building renewal formula for fiscal year 2005-2006.",
        [("1", "15-2031")],
        dt.date(2004, 8, 25),
    )
    assert got["15-2031"] == ("stated", dt.date(2005, 7, 1), False)
