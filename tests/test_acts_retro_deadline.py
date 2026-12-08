"""A retroactivity sentence whose only date is a deadline it names ("... has not adopted a boundary map by January 1,
2016") gives no date the act applies from; one that dates the act back ("applies retroactively to from and after June
30, 2023") still does."""

import datetime as dt

from azlex_tools.session_laws import acts


def _eff(text: str) -> acts.ActEffective:
    units = [acts.classify_unit(acts.Unit(number="3", kind="", text=text))]
    return acts.parse_effective(units, dt.date(2016, 8, 6), None, [])


def test_a_deadline_is_not_the_day_the_act_applies_from():
    # Laws 2016, ch. 9, sec. 3
    eff = _eff(
        "Sec. 3. Retroactivity\n\nThis act applies retroactively to any districts for which the city or town council has "
        "not adopted a boundary map by January 1, 2016."
    )
    assert (eff.kind, eff.applies_from) == ("general", None)


def test_a_date_the_act_is_dated_back_to_is_kept():
    eff = _eff("Sec. 3. Retroactivity\n\nThis act applies retroactively to from and after December 31, 2015.")
    assert (eff.kind, eff.applies_from) == ("general", dt.date(2016, 1, 1))
