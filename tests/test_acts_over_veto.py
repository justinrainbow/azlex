"""Acts passed over the Governor's veto: no signing, the veto's and the override's days (acts.parse_over_veto)."""

import datetime as dt
import sqlite3

import pytest

from azlex_mcp import store
from azlex_tools import index
from azlex_tools.session_laws import acts

EMERGENCY = (
    "Sec. 3. EMERGENCY. To preserve the public peace, health, and safety it is necessary that this Act become "
    "immediately operative. It is therefore declared to be an emergency measure, to take effect as provided by law.\n\n"
)
# Laws 1949, ch. 59 (HB 18), as the OCR reads its closing lines
CLOSE_1949_59 = (
    "Disapproved by the Governor—March 17, 1949,\n\nPassed the House and Senate, the governor’s veto, "
    "notwithstanding—March 18, 1949.\n\nFiled in the Office of the Secretary of State—March 19, 1949."
)


@pytest.mark.parametrize(
    "close,year,vetoed,overridden",
    [
        (CLOSE_1949_59, 1949, dt.date(1949, 3, 17), dt.date(1949, 3, 18)),
        # Laws 1947, ch. 79: the passes before the veto are the bill's passage, not the override
        (
            "Passed the Senate with insufficient votes to carry emergency clause—February 24, 1947.\n\nPassed the "
            "House—March 10, 1947. Disapproved by the Governor—March 15, 1947.\n\nPassed the Senate, the Governor’s veto "
            "the contrary, notwithstanding—March 17, 1947.\n\nPassed the House, the Governor’s veto to the contrary, "
            "notwithstanding—March 19, 1947.\n\nFiled in the Office of the Secretary of State—March 19, 1947.",
            1947,
            dt.date(1947, 3, 15),
            dt.date(1947, 3, 19),
        ),
        # Laws 1954, ch. 69: the override votes printed before the veto line
        (
            "The Governor’s Veto to the contrary notwithstanding. Passed the House March 25, 1954 by the following vote: "
            "62 Ayes, 17 Nays, 1 Not Voting.\n\nThe Governor’s Veto to the contrary notwithstanding. Passed the Senate "
            "March 26, 1954 by the following vote: 16 Ayes, 3 Nays, 0 Not Voting.\n\nDisapproved by the Governor—March "
            "24, 1954.\n\nFiled in the Office of the Secretary of State—March 26, 1954.",
            1954,
            dt.date(1954, 3, 24),
            dt.date(1954, 3, 26),
        ),
        # Laws 1943, ch. 16: the filing's year misread "1948"
        (
            "DISAPPROVED by the Governor, February 25, 1943.\n\nPassed by the Legislature notwithstanding the Governor’s "
            "veto and filed in the Office of the Secretary of State, March 1, 1948.",
            1943,
            dt.date(1943, 2, 25),
            dt.date(1943, 3, 1),
        ),
        # Laws 1976, ch. 104: "Vetoed" read "Vetded", no "notwithstanding"
        (
            "Vetded by the Governor — June 18, 1976\n\nPassed the Sende - June 21, 1976: 28 Ayes 0 Nay, 2 Not Voting\n\n"
            "Passed the House —N\\une 21, 1976: 47 Ayes, 10 Nays, 3 Not Voting",
            1976,
            dt.date(1976, 6, 18),
            dt.date(1976, 6, 21),
        ),
        # Laws 1981, 7th special session, ch. 3: the session of December 1981, its general effective date in 1982
        (
            "Vetoed by the Governor, December 5, 1981.\n\nPassed by the House and Senate overriding the Governor’s veto, "
            "December 7, 1981 by the following vote:\n\nPassed the Senate, December 7, 1981: 20 Ayes, 9 Nays, 1 Not "
            "Voting.\n\nFiled in the Office of the Secretary of State, December 7, 1981.",
            1982,
            dt.date(1981, 12, 5),
            dt.date(1981, 12, 7),
        ),
        # Laws 1912, ch. 2
        (
            "This Bill having been returned by the Governor with his objections thereto, and, after reconsideration, "
            "having passed both Houses by two-thirds vote of each House, has become a law this the 2nd day of April, A. D. "
            "1912, the Governor’s veto to the contrary notwithstanding.",
            1912,
            None,
            dt.date(1912, 4, 2),
        ),
    ],
)
def test_the_veto_and_its_override(close, year, vetoed, overridden):
    assert acts.parse_over_veto("Sec. 9. ...\n\n" + close, year) == acts.OverVeto(vetoed=vetoed, overridden=overridden)


def test_a_signed_act_is_no_override():
    assert acts.parse_over_veto("Approved by the Governor, April 13, 1983.\n\nFiled in the Office ...", 1983) is None


def test_an_emergency_act_passed_over_the_veto_is_not_signed_and_dates_from_the_override():
    units = [acts.Unit(number="1", text="Section 1. Section 1-101 ..."), acts.Unit(number="3", text=EMERGENCY + CLOSE_1949_59)]
    act = acts.parse_act("CHAPTER 59\nAN ACT\nRELATING TO ...\nBe it enacted:", units, dt.date(1949, 6, 18))
    assert act.signed is None and act.signed_source is None
    assert act.over_veto == acts.OverVeto(vetoed=dt.date(1949, 3, 17), overridden=dt.date(1949, 3, 18))
    assert (act.effective.kind, act.effective.date) == ("emergency", dt.date(1949, 3, 18))


def test_get_act_says_it_in_words():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, over_veto, vetoed_date, overridden_date)"
        " VALUES (3284, '19th-legislature-1st-regular-session', 1949, 'act', '59', 'p', 1, '1949-03-17', '1949-03-18')"
    )
    cav = [c for c in store.get_act(con, act_id=3284)["caveats"] if c["code"] == "over_veto"]
    assert cav[0]["text"] == (
        "The act was passed over the Governor's veto on March 18, 1949; the Governor did not sign it (he disapproved it "
        "on March 17, 1949)."
    )
