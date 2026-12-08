"""An effective-date clause that makes the act or its sections wait on an event with no date ("until the constitution
... shall have been so amended", "as soon as the compact ... is adopted", "on the effective date of the agreement") is
conditional, with no date and marked uncertain, not "stated" with no date. The clauses are the acts' own words."""

import datetime as dt

import pytest

from azlex_tools.session_laws import acts

GENERAL = dt.date(1999, 8, 1)  # any general effective date
AMEND = "Sec. 1. Section 12-101, Arizona Revised Statutes, is amended to read:\n\n12-101. Text"


def _eff(unit: str) -> tuple[acts.ActEffective, acts.Change]:
    units = [acts.classify_unit(acts.Unit(number=t.split()[1].rstrip("."), kind="", text=t)) for t in (AMEND, unit)]
    change = acts.Change("1", "amend", section="12-101")
    return acts.parse_effective(units, GENERAL, None, [change]), change


@pytest.mark.parametrize(
    "unit",
    [
        # Laws 1946, 3rd s.s., ch. 7, sec. 3
        "Sec. 3. EFFECTIVE DATE. This Act shall take effect, with respect to each of the officers severally specified "
        "therein, as of the date on which the term of such officer commences in the year 1947, and as to the members of any "
        "board or commission the terms of office of which do not begin simultaneously, shall take effect with respect to all "
        "thereof as of the date on which the term of the last elected member commences.",
        # Laws 1953, ch. 61, sec. 4
        "Sec. 4. EFFECTIVE DATE. This Act shall not become effective until the constitution of Arizona shall have been so "
        "amended as to abolish the state board of education and the office of superintendent of public instruction or to "
        "make valid their abolition by legislative enactment.",
        # Laws 1970, ch. 17, sec. 4
        "Sec. 4. EFFECTIVE DATE\n\nThe provisions of this act shall become effective as soon as the compact, as provided "
        "for in section 2, is adopted by at least four of the other states eligible to become parties to the compact.",
    ],
)
def test_an_act_waiting_on_an_event_is_conditional(unit):
    eff, _ = _eff(unit)
    assert (eff.kind, eff.date, eff.uncertain) == ("conditional", None, True)


def test_sections_waiting_on_an_agreement_are_conditional_and_the_rest_take_the_acts_date():
    # Laws 1964, ch. 30, sec. 2: the nuclear materials part waits on the federal agreement (section 1's changes); the
    # rest takes effect "on the effective date of this act", the general date
    eff, change = _eff(
        "Sec. 2. EFFECTIVE DATE\n\nThe provisions of this act relating to the development and control of by-product, "
        "source and special nuclear materials shall become effective on the effective date of the agreement between the "
        "federal government and this state as provided in section 1 of this act. The provisions of this act relating to "
        "the development and control of other sources of ionizing radiation shall take effect on the effective date of "
        "this act."
    )
    assert (change.eff_kind, change.eff_date, change.eff_uncertain) == ("conditional", None, True)
    assert (eff.kind, eff.date, eff.uncertain) == ("general", GENERAL, False)


@pytest.mark.parametrize(
    "unit,kind,day",
    [
        # a date given beside the words is read as before (a made-up clause)
        ("Sec. 4. EFFECTIVE DATE. This act shall not become effective until January 1, 1970.", "stated", dt.date(1970, 1, 1)),
        # a date by reference is no event (group C, left as it was)
        (
            "Sec. 4. EFFECTIVE DATE. The provisions of this act shall become effective on the first Sunday following ninety days after "
            "the close of the thirtieth legislature, first regular session.",
            "stated",
            None,
        ),
    ],
)
def test_a_date_or_a_reference_is_not_an_event(unit, kind, day):
    eff, _ = _eff(unit)
    assert (eff.kind, eff.date) == (kind, day)
