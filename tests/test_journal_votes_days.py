"""The journals' page heads, the day past midnight and a roll call's own outcome, from the real page lines behind the
verification rules (ADR 0016) floor_vote_outside_session, calendar_dates and floor_vote_passed_with_fewer_yes."""

import pytest

from azlex_tools.journals import journal_votes as J


class _Page:
    def __init__(self, text: str):
        self.text = text

    def get_text(self, *args, **kwargs):
        return self.text


def _scan(pages: list[list[str]], year: int, session=("first", "regular")):
    doc = [_Page("\n".join(p) + "\n") for p in pages]
    return J.lines(doc, year, lambda p: p.get_text(), session)


def test_a_day_that_is_no_calendar_day_is_the_sitting_s_day():
    # 1963 House p. 293, 1965 House p. 500, 1979 Senate p. 415: a page of the day's sitting, among its other heads
    assert J.settle_head("1963-03-35", "TUESDAY, MARCH 35, 1963", "1963-03-05", 1963) == "1963-03-05"
    assert J.settle_head("1965-04-35", "MONDAY, APRIL 35, 1965", "1965-04-05", 1965) == "1965-04-05"
    assert J.settle_head("1979-03-36", "Friday, March 36, 1979", "1979-03-30", 1979) == "1979-03-30"
    assert not J.calendar_day("1963-03-35") and not J.calendar_day("0000-01-10") and J.calendar_day("1963-03-05")


def test_a_day_whose_weekday_is_not_the_one_printed_is_a_misread():
    # the day's own heads around it: 1962 House p. 580, 1970 House p. 894, 1971 Senate p. 917, 1987 Senate 3rd s.s.
    # p. 13 (the month), 1991 House 4th s.s. p. 26
    assert J.settle_head("1962-03-26", "TUESDAY, MARCH 26, 1962", "1962-03-20", 1962) == "1962-03-20"
    assert J.settle_head("1970-05-19", "SATURDAY, MAY 19, 1970", "1970-05-09", 1970) == "1970-05-09"
    assert J.settle_head("1371-05-16", "Monday, May 16, 1371", "1971-05-10", 1971) == "1971-05-10"
    assert J.settle_head("1987-06-21", "Tuesday, June 21, 1987 11", "1987-07-21", 1987) == "1987-07-21"
    assert J.settle_head("1991-12-18", "24 Monday, December 18, 1991", "1991-12-16", 1991) == "1991-12-16"
    # the next day with the weekday: "THURSDAY, MARCH 29" after Wednesday, March 19 (1947 House p. 629; the session
    # adjourned sine die on the 20th, p. 652)
    assert J.settle_head("1947-03-29", "THURSDAY, MARCH 29", "1947-03-19", 1947) == "1947-03-20"
    # the weekday misread, the day the same as the heads around it: the day stands (1992 Senate p. 472)
    assert J.settle_head("1992-05-28", "472 Wednesday, May 28, 1992", "1992-05-28", 1992) == "1992-05-28"


def test_a_calendar_day_whose_weekday_is_misprinted_stands():
    # 2021 House p. 482 (the text layer, no OCR): "Wednesday, June 10, 2021" after Monday, June 7's heads; the next
    # day's journal approves "the Journal of Thursday, June 10, 2021" (p. 483), so the day is as printed, not June 9
    assert J.settle_head("2021-06-10", "Wednesday, June 10, 2021", "2021-06-07", 2021) == "2021-06-10"
    # 1998 House (Arizona Memory item 38799, p. 329): "Tuesday, April 9, 1998" under which the journal of "Wednesday,
    # April 8" is approved, before the heads of Monday, April 13: not Tuesday the 14th
    assert J.settle_head("1998-04-09", "Tuesday, April 9, 1998", "1998-04-08", 1998) == "1998-04-09"
    # a digit off the weekday's day, or past the week, is still the OCR's misread: 1947's "29" for the 20th (above),
    # "THURSDAY, MARCH 17, 1957" after March 6 (the 7th, 1957 House), "MONDAY, FEBRUARY 14, 1963" after February 1
    # (the 4th, 1963 House), "Thursday, Jeomary 19, 1984" read as May (1984 Senate)
    assert J.settle_head("1947-03-29", "THURSDAY, MARCH 29", "1947-03-19", 1947) == "1947-03-20"
    assert J.settle_head("1957-03-17", "THURSDAY, MARCH 17, 1957", "1957-03-06", 1957) == "1957-03-07"
    assert J.settle_head("1963-02-14", "MONDAY, FEBRUARY 14, 1963", "1963-02-01", 1963) == "1963-02-04"
    assert J.settle_head("1984-05-19", "Thursday, Jeomary 19, 1984", "1984-01-18", 1984) == "1984-01-19"


def test_a_session_over_the_new_year_dates_its_later_heads_in_the_next_year():
    # the 1979-1980 House journal of the 2nd special session, after December 28, 1979 (p. 84)
    assert J.settle_head("1980-01-02", "84 Wednesday, January 2, 1980", "1979-12-28", 1979) == "1980-01-02"
    assert J.settle_head("1980-03-25", "Tuesday, March 25, 1980", "1980-03-24", 1979) == "1980-03-25"
    # the 1955-1956 3rd special session: heads with no year, or the wrong one ("SATURDAY, JANUARY 7, 1955")
    assert J.settle_head("1955-01-03", "TUESDAY, JANUARY 3", "1955-12-29", 1955) == "1956-01-03"
    assert J.settle_head("1955-01-07", "SATURDAY, JANUARY 7, 1955", "1956-01-05", 1955) == "1956-01-07"
    # a regular session's misprinted year is still the journal's; a December of the year before is kept
    assert J.settle_head("2016-03-02", "Thursday, March 2, 2016", "2017-02-28", 2017) == "2017-03-02"
    assert J.settle_head("2016-12-04", "Monday, December 4, 2016", None, 2017) == "2016-12-04"
    # a year not read (0000), and an impossible day with no head before it: no day
    assert J.settle_head("0000-01-10", "Friday, January 10, l9?7", None, 1997) == "1997-01-10"
    assert J.settle_head("1963-02-30", "SATURDAY, FEBRUARY 30, 1963", None, 1963) is None


def test_a_head_that_already_gives_the_day_past_midnight_is_not_moved_again():
    """1993 House pp. 393-395: the sitting of Friday, April 16 ran past midnight; the heads turn to Saturday, April 17
    and a line dates the small hours by them. Its votes are of the 17th, not the 18th (sine die April 17, p. 411)."""
    got = _scan(
        [
            ["Friday, April 16, 1993 393", "", "At 11:28 p.m. Speaker Killian called the House to order.", "AYES 30: Allen"],
            [
                "394 Saturday, April 17, 1993",
                "",
                "subject to the sound of the gavel. Carried at 11:35 p.m.",
                "At 12:51 a.m., Saturday, April 17, 1993, Speaker Killian called the House to order.",
                "subject to the sound of the gavel. Carried at 12:52 a.m.",
                "At 1:17 a.m. Speaker Killian called the House to order.",
                "AYES 31: Allen",
            ],
        ],
        1993,
    )
    assert {s: d for _, d, _, s in got if s.startswith("AYES")} == {
        "AYES 30: Allen": "1993-04-16",
        "AYES 31: Allen": "1993-04-17",
    }


def test_the_outcome_is_the_clause_that_leads_into_the_tally():
    # 2011 Senate SB1401 (and 2009's HB2302, 2015's HB2190)
    assert (
        J._outcome(
            "Senator Gray moved the report of the Committee of the Whole be adopted and the bills be properly assigned.  The "
            "motion carried and the bills reported do pass and do pass amended were placed under Third Reading of Bills. "
            "*Senate Bill 1401 failed to pass Committee of the Whole by the following vote:"
        )
        == "failed"
    )
    # 1986 Senate HB2125 (and 1988's HB2202): "by the following:", no "vote"
    assert (
        J._outcome(
            "Senator Kay made a substitute motion that the report of the Committee of the Whole be adopted except that House "
            "Bill 2125 as engrossed by the House and the Senate Rules Committee amendment added be adopted and requested a "
            "roll call vote, which failed by the following:"
        )
        == "failed"
    )
    # 1988 House SCR1006
    assert (
        J._outcome("SCR 1006, failed to. pass Failed by standing vote, 22 ayes, 25 nays; failed by the following roll call vote:")
        == "failed"
    )
    # 1948 Senate SB3
    assert (
        J._outcome(
            "The President put the question “Shall the recommendation of the Committee of the Whole, that Senate Bill No. 3 "
            "do not pass, be accept- ed?”, which was decided in the negative ‘on roll call, which resulted: Ayes 8, Noes 11,"
        )
        == "failed"
    )
    # 1985 House p. 322: the motion's question, its outcome printed elsewhere on the page: the count decides
    assert (
        J._outcome(
            "Motion by Mr. Lane, seconded by Mrs. Hull, that the report of the Committee of the Whole, as amended, be adopted "
            "and the bills be properly"
        )
        is None
    )


def test_the_verb_nearest_the_tally_decides():
    # 1963 House HB33 and 1965 House HB125: reconsiderations naming the earlier result
    assert (
        J._outcome(
            "The motion by Mr. Humphrey, that the House reconsider its action whereby on Third Reading of Bills, it passed "
            "House Bill 33 was then put and lost by the following vote:"
        )
        == "failed"
    )
    assert (
        J._outcome(
            "The motion by Mr. Young, that the House reconsider its action where- by on Third Reading of Bills it failed to "
            "pass House Bill 125, was re- newed and carried by the following vote:"
        )
        == "passed"
    )
    # a standing vote's failing, then the roll call's passing (1991 Senate SB1005)
    assert (
        J._outcome(
            "*Senate Bill 1005 failed to pass by a standing vote of 13 ayes and 13 noes, but passed on roll call by the "
            "following vote:"
        )
        == "passed"
    )


def test_an_impossible_date_is_not_written():
    v = {"chamber": "house", "date": "1963-03-35", "measure": "HB142", "motion": "third reading", "outcome": "passed",
         "page": 293, "title": None, "context": None, "order": None, "emergency": False, "notes": [], "tallies": [],
         "checks": []}  # fmt: skip
    with pytest.raises(ValueError, match="1963-03-35"):
        J.render("26th-legislature-1st-regular-session", 1963, [v], [])
