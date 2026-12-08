"""An effective date written in words ("the first day of July, 1937", "the third Monday in January, 1980") is read as
the day it names, as a 'Month D, YYYY' date is; "from and after" one is in force the next day. The five clauses are the
acts' own words; until 2026-12 each was stored "stated" with no date."""

import datetime as dt

import pytest

from azlex_tools.session_laws import acts


@pytest.mark.parametrize(
    "text,day",
    [
        # Laws 1937, ch. 27, sec. 39
        ("This act shall be in full force and effect on and after the first day of July, 1937.", dt.date(1937, 7, 1)),
        # Laws 1944, 2nd S.S., ch. 30 (OCR's trailing "_") and ch. 31: January 1, 1945 was a Monday
        ("This act shall take effect on the first Monday in January, 1945. _", dt.date(1945, 1, 1)),
        ("This Act shall take effect on the first Monday in January, 1945.", dt.date(1945, 1, 1)),
        # Laws 1955, ch. 107, sec. 27: from and after the day, so the day after
        (
            "This Act shall take effect and be in force from and after the first day of January, 1956.",
            dt.date(1956, 1, 2),
        ),
        # Laws 1979, ch. 159, sec. 4
        ("This act shall become effective on the third Monday in January, 1980.", dt.date(1980, 1, 21)),
    ],
)
def test_a_date_in_words_is_read(text, day):
    assert acts.effective_day(text) == day


@pytest.mark.parametrize(
    "text",
    [
        "the first Monday in January",  # no year: a statute's own schedule, not a date
        "the fifth Monday in February, 1945",  # no such day
        "the first day of Smarch, 1945",
        "the first Sunday following ninety days after the close of the thirtieth legislature",  # by reference
    ],
)
def test_words_that_name_no_day(text):
    assert acts.effective_day(text) is None


def test_the_first_date_in_the_text_is_read_whichever_its_form():
    assert acts.effective_day("on the first day of July, 1937, or if later January 1, 1938") == dt.date(1937, 7, 1)
    assert acts.effective_day("on January 1, 1938, and not the first day of July, 1937") == dt.date(1938, 1, 1)


def test_an_act_dated_in_words_is_stated_with_its_day():
    clause = "This act shall become effective on the third Monday in January, 1980."
    units = [acts.classify_unit(acts.Unit(number="4", kind="", text=f"Sec. 4. Effective date\n\n{clause}"))]
    eff = acts.parse_effective(units, dt.date(1979, 9, 1), dt.date(1979, 5, 1), [])
    assert (eff.kind, eff.date, eff.uncertain) == ("stated", dt.date(1980, 1, 21), False)
