"""A delayed repeal keeps its own date when a retroactivity clause names its act section; a sentence naming sections
and a date that dates nothing ("shall not be cited ... before October 1, 2005") leaves the sections' date alone. The
units are the acts' own words, cut to what the tests use."""

import datetime as dt

from azlex_tools.session_laws import acts


def _parse(texts: list[str], general: dt.date) -> tuple[acts.ActEffective, list[acts.Change]]:
    units = [acts.classify_unit(acts.Unit(number=t.split()[1].rstrip(".,"), kind="", text=t)) for t in texts]
    changes = [c for u in units for c in acts.parse_unit_changes(u)]
    return acts.parse_effective(units, general, None, changes), changes


def test_a_delayed_repeal_keeps_its_date_beside_a_retroactivity_clause():
    # Laws 2007, ch. 222, secs. 7 and 17
    _, changes = _parse(
        [
            "Sec. 7. Delayed repeal\n\nSection 36-2007, Arizona Revised Statutes, is repealed from and after June 30, 2008.",
            "Sec. 17. Retroactive application\n\nA. Sections 15 and 16 of this act apply retroactively to June 15, 2006.\n\n"
            "B. Section 7 of this act applies retroactively to June 21, 2006.",
        ],
        dt.date(2007, 9, 19),
    )
    (c,) = [c for c in changes if c.section == "36-2007"]
    assert (c.eff_kind, c.eff_date) == ("stated", dt.date(2008, 7, 1))


def test_a_sentence_that_dates_nothing_leaves_the_sections_date():
    # Laws 2005, ch. 116, sec. 2
    eff, changes = _parse(
        [
            "Sec. 1. Title 42, chapter 6, article 1, Arizona Revised Statutes, is amended by adding sections 42-6008 and "
            "42-6009, to read:\n\n42-6008. Text",
            "Sec. 2. Effective date; application\n\nA. This act is effective September 30, 2005.\n\nB. Sections 42-6008 and "
            "42-6009, Arizona Revised Statutes, as added by this act, shall not be cited or considered in the construction or "
            "the interpretation of the municipal tax refund or credit provisions in the model city tax code in effect before "
            "October 1, 2005.",
        ],
        dt.date(2005, 8, 12),
    )
    assert (eff.kind, eff.date) == ("stated", dt.date(2005, 9, 30))
    assert {(c.eff_kind, c.eff_date) for c in changes if c.section} == {(None, None)}  # the act's date


def test_a_sentence_that_dates_sections_still_does():
    _, changes = _parse(
        [
            "Sec. 1. Section 43-401, Arizona Revised Statutes, is amended to read:\n\n43-401. Text",
            "Sec. 5. Effective date\n\nSection 43-401, Arizona Revised Statutes, as amended by this act, is effective from "
            "and after December 31, 2005.",
        ],
        dt.date(2005, 8, 12),
    )
    (c,) = [c for c in changes if c.section == "43-401"]
    assert (c.eff_kind, c.eff_date) == ("stated", dt.date(2006, 1, 1))
