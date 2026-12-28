"""Statutes a dating clause names "as" more than one verb "by this act": "as transferred, renumbered and amended by
this act" (Laws 2002, ch. 331, sec. 23 B), "as added or amended by this act" (Laws 2012, ch. 343, sec. 22 A). And a
renumber row named by its new number ("Sections 3-3491, ... as renumbered and amended by this act", Laws 2016,
ch. 232, sec. 59 D): the renumbering takes the date with the amendment. The clauses are the acts' own words."""

import datetime as dt

from azlex_tools.session_laws import acts


def _unit(number: str, text: str) -> acts.Unit:
    return acts.Unit(number=number, kind="effective_date", heading="Effective date", text=text)


def test_transferred_renumbered_and_amended_by_this_act():
    # Laws 2002, ch. 331, sec. 23 (A and C cut); sec. 12 renumbers 46-340 as 46-300.06 and amends it
    text = (
        "Sec. 23. Delayed effective dates\n\nB. Section 46-300.06, Arizona Revised Statutes, as transferred, renumbered "
        "and amended by this act, is effective from and after September 30, 2002."
    )
    renumber = acts.Change("12", "renumber", section="46-340", new_number="46-300.06")
    amend = acts.Change("12", "amend", section="46-300.06")
    other = acts.Change("9", "amend", section="46-292")
    acts.parse_effective([_unit("23", text)], dt.date(2002, 8, 22), dt.date(2002, 6, 4), [renumber, amend, other])
    assert (amend.eff_kind, amend.eff_date) == ("stated", dt.date(2002, 10, 1))
    assert (renumber.eff_kind, renumber.eff_date) == ("stated", dt.date(2002, 10, 1))
    assert other.eff_kind is None


def test_added_or_amended_by_this_act_retroactive():
    # Laws 2012, ch. 343, sec. 22 A (B, the taxable years, cut)
    text = (
        "Sec. 22. Effective date; retroactivity; applicability\n\nA. Sections 41-1511, 41-1512, 43-1083.01, 43-1083.03, "
        "43-1164.01 and 43-1164.04, Arizona Revised Statutes, as added or amended by this act, are effective "
        "retroactively to from and after June 30, 2012."
    )
    rows = [
        acts.Change("2", "amend", section="41-1511"),
        acts.Change("11", "amend", section="43-1083.01"),
        acts.Change("16", "amend", section="43-1164.01"),
    ]
    acts.parse_effective([_unit("22", text)], dt.date(2012, 8, 2), dt.date(2012, 5, 11), rows)
    assert {(c.eff_kind, c.eff_date) for c in rows} == {("retroactive", dt.date(2012, 7, 1))}


def test_renumber_row_dated_by_its_new_number():
    # Laws 2016, ch. 232, sec. 59 D; sec. 24 renumbers, secs. 25-29 amend under the new numbers
    text = (
        "Sec. 59. Effective date\n\nD. Sections 3-3491, 3-3492, 3-3493, 3-3494 and 3-3498, Arizona Revised Statutes, as "
        "renumbered and amended by this act, are effective from and after June 30, 2016."
    )
    pairs = [("3-3492", "3-3491"), ("3-3493", "3-3492"), ("3-3494", "3-3493"), ("3-3495", "3-3494"), ("3-3499", "3-3498")]
    renumbers = [acts.Change("24", "renumber", section=old, new_number=new) for old, new in pairs]
    amends = [acts.Change(str(25 + i), "amend", section=new) for i, (_, new) in enumerate(pairs)]
    acts.parse_effective([_unit("59", text)], dt.date(2016, 8, 6), dt.date(2016, 5, 18), renumbers + amends)
    assert {(c.eff_kind, c.eff_date) for c in renumbers + amends} == {("stated", dt.date(2016, 7, 1))}


def test_a_renumber_row_whose_old_number_alone_is_named_keeps_that_reading():
    text = (
        "Sec. 9. Effective date\n\nSection 46-340, Arizona Revised Statutes, as amended by this act, is effective from "
        "and after September 30, 2002."
    )
    renumber = acts.Change("12", "renumber", section="46-340", new_number="46-300.06")
    acts.parse_effective([_unit("9", text)], dt.date(2002, 8, 22), None, [renumber])
    assert (renumber.eff_kind, renumber.eff_date) == ("stated", dt.date(2002, 10, 1))


def test_a_renumber_row_whose_old_number_is_another_rows_new_number_is_not_dated():
    # 2016 ch. 232: 3-3499 is renumbered as 3-3498 and 3-3498 as 3-3497; "3-3498, ..., as renumbered" is the new number
    text = (
        "Sec. 59. Effective date\n\nD. Sections 3-3491 and 3-3498, Arizona Revised Statutes, as renumbered and amended by"
        " this act, are effective from and after June 30, 2016."
    )
    moved = acts.Change("24", "renumber", section="3-3499", new_number="3-3498")
    other = acts.Change("24", "renumber", section="3-3498", new_number="3-3497")
    acts.parse_effective([_unit("59", text)], dt.date(2016, 8, 6), dt.date(2016, 5, 18), [moved, other])
    assert (moved.eff_kind, moved.eff_date) == ("stated", dt.date(2016, 7, 1))
    assert other.eff_kind is None
