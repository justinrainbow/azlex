"""A section "not effective until" an event with no date (the verb left out: "is not effective until thirty days after
the date that final regulations ... are published"), or "effective as prescribed in" another act's condition, is
conditional, as "does not become effective until" already was (2007 ch. 91). The clauses are the acts' own words."""

import datetime as dt

import pytest

from azlex_tools.session_laws import acts

GENERAL = dt.date(1999, 8, 1)  # any general effective date
REGS = (
    "is not effective until thirty days after the date that final regulations for administering entitlements to Colorado "
    "river water in the lower Colorado river basin are published in the federal register.\n\nB. On publication, the "
    "director of water resources shall notify the secretary of state of the date of publication."
)


def _change(amend_sec: str, clause_sec: str, clause: str) -> tuple[acts.ActEffective, acts.Change]:
    units = [
        acts.Unit(
            number=amend_sec,
            kind="",
            text=f"Sec. {amend_sec}. Section 45-596, Arizona Revised Statutes, is amended to read:\n\n45-596. Notice of intention to drill",
        ),
        acts.Unit(number=clause_sec, kind="", text=f"Sec. {clause_sec}. Effective date; condition; notice\n\n{clause}"),
    ]
    change = acts.Change(amend_sec, "amend", section="45-596")
    eff = acts.parse_effective([acts.classify_unit(u) for u in units], GENERAL, None, [change])
    return eff, change


@pytest.mark.parametrize(
    "amend_sec,clause_sec,clause",
    [
        # Laws 1992, ch. 280, secs. 2-3; 1993 ch. 107, secs. 7, 17; 1994 ch. 291, secs. 26, 67; 1994 ch. 300, secs. 2-3
        ("2", "3", f"A. Section 45-596, Arizona Revised Statutes, as amended by section 2 of this act, {REGS}"),
        ("7", "17", f"A. Section 45-596, Arizona Revised Statutes, as amended by section 7 of this act, {REGS}"),
        ("26", "67", f"A. Section 45-596, Arizona Revised Statutes, as amended by section 26 of this act, {REGS}"),
        # Laws 2002, ch. 133, secs. 5, 15
        (
            "5",
            "15",
            "Section 45-596, Arizona Revised Statutes, as amended by Laws 1994, chapter 291, section 27 and chapter 300, "
            "section 2 and section 5 of this act, is not effective until section 45-596, Arizona Revised Statutes, as "
            "amended by Laws 1994, chapter 291, section 27 and chapter 300, section 2, is enacted into law pursuant to "
            "Laws 1994, chapter 291, section 67 and chapter 300, section 3.",
        ),
        # Laws 2006, ch. 56, secs. 2-3
        (
            "2",
            "3",
            "Section 45-596, Arizona Revised Statutes, as amended by Laws 2002, chapter 133, section 5 and section 2 of "
            "this act, is effective as prescribed in Laws 2002, chapter 133, section 15.",
        ),
    ],
)
def test_a_section_waiting_on_an_event_is_conditional(amend_sec, clause_sec, clause):
    eff, change = _change(amend_sec, clause_sec, clause)
    assert (change.eff_kind, change.eff_date, change.eff_uncertain) == ("conditional", None, True)
    assert (eff.kind, eff.date) == ("general", GENERAL)  # the rest of the act keeps the general date


def test_a_date_after_not_effective_until_is_read():
    eff, change = _change("2", "3", "Section 2 of this act is not effective until January 1, 1995.")  # a made-up clause
    assert (change.eff_kind, change.eff_date) == ("stated", dt.date(1995, 1, 1))
