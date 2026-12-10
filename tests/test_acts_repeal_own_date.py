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


def test_a_repeal_on_a_day_or_effective_a_day_is_in_force_that_day():
    # Laws 1991, ch. 175, sec. 6: "are repealed on December 31, 1992" ends the sections that day, not the day after
    _, changes = _parse(
        [
            "Sec. 6. Delayed repeal\n\nSections 38-781.48, 38-810.01 and 38-891.01, Arizona Revised Statutes, as added by "
            "this act, are repealed on December 31, 1992."
        ],
        dt.date(1991, 9, 21),
    )
    assert {(c.section, c.eff_kind, c.eff_date) for c in changes if c.action == "repeal"} == {
        (s, "stated", dt.date(1992, 12, 31)) for s in ("38-781.48", "38-810.01", "38-891.01")
    }
    # Laws 1993, ch. 176, sec. 1
    _, changes = _parse(
        [
            "Sec. 1. Delayed repeal\n\nSection 38-651, Arizona Revised Statutes, as amended by Laws 1992, chapter 326, "
            "section 1, is repealed effective August 1, 1993."
        ],
        dt.date(1993, 9, 18),
    )
    (c,) = [c for c in changes if c.section == "38-651"]
    assert (c.eff_kind, c.eff_date) == ("stated", dt.date(1993, 8, 1))


def _repeals(units: list[str], general: dt.date) -> list[tuple]:
    _, changes = _parse(units, general)
    return [
        (c.section or (c.scope_title, c.scope_chapter, c.scope_article), c.eff_kind, c.eff_date)
        for c in changes
        if c.action == "repeal"
    ]


def test_a_dated_repeal_on_a_condition_is_conditional_and_keeps_its_date():
    # Laws 1989, ch. 280, sec. 6: the condition leads
    assert _repeals(
        [
            "Sec. 6. Delayed repeal; conditions\n\nIf the wastewater management authority of Arizona has no outstanding"
            " debts or obligations, title 49, chapter 2, article 11, Arizona Revised Statutes, is repealed on January 1,"
            " 2000."
        ],
        dt.date(1989, 9, 15),
    ) == [(("49", "2", "11"), "conditional", dt.date(2000, 1, 1))]
    # Laws 2018, ch. 225, sec. 11 B: the condition follows (subsection B, read as the act is read)
    unit = acts.Unit(
        number="11",
        kind="",
        text=(
            "Sec. 11. Conditional repeal; notice\n\nA. Sections 17-265 and 35-142, Arizona Revised Statutes, as amended by"
            " this act, are repealed on August 1, 2023 unless the agency approves the program. B. Title 49, chapter 2, article 3.2, Arizona Revised Statutes, as added by"
            " this act, is repealed on August 1, 2023 unless the United States environmental protection agency approves"
            " the program."
        ),
    )
    got = [
        ((c.scope_title, c.scope_chapter, c.scope_article), c.eff_kind, c.eff_date)
        for c in acts.parse_act("", [unit], dt.date(2018, 8, 3)).changes
        if c.action == "repeal"
    ]
    assert got == [(("49", "2", "3.2"), "conditional", dt.date(2023, 8, 1))]


def test_an_acts_own_repeal_keeps_its_day_when_another_section_dates_the_unit():
    # Laws 1989, ch. 266: sec. 27 A dates sec. 26 among others; sec. 26 is the repeal, on its own day
    assert _repeals(
        [
            "Sec. 26. Delayed repeal\n\nTitle 41, chapter 26, Arizona Revised Statutes, as added by this act, is repealed"
            " on January 1, 2001.",
            "Sec. 27. Effective date\n\nA. Sections 1 through 7, 10 through 17, 19 and 26 of this act are effective from"
            " and after June 30, 1990.",
        ],
        dt.date(1989, 9, 15),
    ) == [(("41", "26", None), "stated", dt.date(2001, 1, 1))]


def test_a_repeal_effective_from_and_after_a_day_takes_the_next_day():
    # Laws 1996, ch. 340, sec. 25
    assert _repeals(
        [
            "Sec. 25. Delayed repeal\n\nSection 25-303, Arizona Revised Statutes, is repealed effective from and after"
            " December 31, 1997."
        ],
        dt.date(1996, 7, 20),
    ) == [("25-303", "stated", dt.date(1998, 1, 1))]


def test_two_dated_repeals_in_one_sentence_each_take_their_own_day():
    assert _repeals(
        [
            "Sec. 2. Repeal\n\nSection 12-115, Arizona Revised Statutes, is repealed effective July 1, 1997, and section"
            " 12-116, Arizona Revised Statutes, is repealed from and after December 31, 1998."
        ],
        dt.date(1997, 7, 21),
    ) == [("12-115", "stated", dt.date(1997, 7, 1)), ("12-116", "stated", dt.date(1999, 1, 1))]


def test_repeals_that_name_no_day_of_their_own_take_none():
    for words in (
        "is repealed on the effective date of this act.",
        "is repealed. On July 1, 1996, the board shall report.",
        "is repealed on either July 1, 1984 or the date the fund is spent.",
        "is repealed on or before July 1, 1984.",
    ):
        ((sec, kind, day),) = _repeals(
            [f"Sec. 2. Repeal\n\nSection 12-115, Arizona Revised Statutes, {words}"], dt.date(1983, 7, 27)
        )
        assert (sec, day) == ("12-115", None), words
        assert kind in (None, "conditional"), words


def test_the_second_of_two_dated_repeals_keeps_its_day_when_another_section_dates_the_unit():
    # neo's case: the second section's clause is stored as "repealed from and after ...", with no "is" before it
    assert _repeals(
        [
            "Sec. 4. Delayed repeal\n\nSection 12-115, Arizona Revised Statutes, is repealed effective July 1, 1997, and"
            " section 12-116, Arizona Revised Statutes, is repealed from and after December 31, 1998.",
            "Sec. 5. Effective date\n\nSections 1 through 4 of this act are effective from and after June 30, 1996.",
        ],
        dt.date(1996, 7, 20),
    ) == [("12-115", "stated", dt.date(1997, 7, 1)), ("12-116", "stated", dt.date(1999, 1, 1))]
