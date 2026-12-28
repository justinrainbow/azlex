"""A retroactivity clause whose list mixes A.R.S. sections ("as added by this act", "as amended by this act") with one of
the act's own sections dates all of them, not the act section alone (Laws 1990, ch. 292, sec. 17). The clause is the
act's own words; the adding and amending units are cut to what the test uses."""

import datetime as dt

from azlex_tools.session_laws import acts


def _parse(units: list[str], general: dt.date) -> dict[tuple[str, str | None], acts.Change]:
    parsed = [acts.classify_unit(acts.Unit(number=t.split()[1].rstrip(".,"), kind="", text=t)) for t in units]
    changes = [c for u in parsed for c in acts.parse_unit_changes(u)]
    acts.parse_effective(parsed, general, None, changes)
    return {(c.act_section, c.section): c for c in changes}


UNITS = [
    "Sec. 8. Section 36-446.04, Arizona Revised Statutes, is amended to read:\n\n36-446.04. Text",
    "Sec. 14. Title 36, chapter 4, Arizona Revised Statutes, is amended by adding article 8, to read:\n\n"
    "ARTICLE 8. Text\n\n36-448. Definitions\n\nText\n\n36-448.01. Licensing\n\nText\n\n36-448.02. Fees\n\nText",
    "Sec. 17. Retroactivity\n\nSection 36-448.02, Arizona Revised Statutes, as added by this act, section 36-446.04, "
    "Arizona Revised Statutes, as amended by this act, and section 19 of this act, are effective retroactively to July 1, "
    "1990.",
    "Sec. 18. Delayed effective date\n\nSection 36-402, Arizona Revised Statutes, as amended by this act, and section "
    "36-448.01, Arizona Revised Statutes, as added by this act, is effective from and after September 30, 1991.",
    "Sec. 19. Appropriation\n\nThe sum of $10,000 is appropriated to the department.",
]


def test_the_ars_sections_of_a_mixed_retroactive_list_take_its_date_and_others_keep_theirs():
    rows = _parse(UNITS, dt.date(1990, 9, 27))
    for key in (("14", "36-448.02"), ("8", "36-446.04")):
        assert (rows[key].eff_kind, rows[key].eff_date) == ("retroactive", dt.date(1990, 7, 1)), key
    # sec. 18 dates 36-448.01 ahead; sec. 17 does not name it, nor 36-448
    assert (rows[("14", "36-448.01")].eff_kind, rows[("14", "36-448.01")].eff_date) == ("stated", dt.date(1991, 10, 1))
    assert rows[("14", "36-448")].eff_kind is None


def test_an_item_named_by_its_amending_sections_is_theirs_and_a_re_added_section_is_dated():
    # Laws 2010, ch. 98, sec. 18 (cut to three items): sec. 3 repeals 15-504 and sec. 4 adds it again; 15-536 is
    # amended three times, and the clause names the versions of secs. 5 and 6 only
    rows = _parse(
        [
            "Sec. 3. Repeal\n\nSection 15-504, Arizona Revised Statutes, is repealed.",
            "Sec. 4. Title 15, chapter 4, article 1, Arizona Revised Statutes, is amended by adding a new section 15-504, "
            "to read:\n\n15-504. Text",
            "Sec. 5. Section 15-536, Arizona Revised Statutes, is amended to read:\n\n15-536. Text",
            "Sec. 6. Section 15-536, Arizona Revised Statutes, as amended by section 5 of this act, is amended to read:"
            "\n\n15-536. Text",
            "Sec. 7. Section 15-536, Arizona Revised Statutes, as amended by section 6 of this act, is amended to read:"
            "\n\n15-536. Text",
            "Sec. 18. Retroactivity\n\nSection 3 of this act, section 15-504, Arizona Revised Statutes, as added by this "
            "act, and section 15-536, Arizona Revised Statutes, as amended by sections 5 and 6 of this act, are effective "
            "retroactively to November 24, 2009.",
        ],
        dt.date(2010, 7, 29),
    )
    retro = ("retroactive", dt.date(2009, 11, 24))
    for key in (("3", "15-504"), ("4", "15-504"), ("5", "15-536"), ("6", "15-536")):
        assert (rows[key].eff_kind, rows[key].eff_date) == retro, key
    assert rows[("7", "15-536")].eff_kind is None


def test_a_list_of_statutes_before_the_verb_and_act_sections_after_it_dates_both():
    # Laws 2003, ch. 263, sec. 102 A (cut to two statutes and one act section)
    rows = _parse(
        [
            "Sec. 1. Section 5-504, Arizona Revised Statutes, is amended to read:\n\n5-504. Text",
            "Sec. 2. Section 5-505, Arizona Revised Statutes, is amended to read:\n\n5-505. Text",
            "Sec. 4. Section 5-522, Arizona Revised Statutes, is amended to read:\n\n5-522. Text",
            "Sec. 102. Retroactivity\n\nA. Sections 5-504 and 5-505, Arizona Revised Statutes, as amended by this act, apply "
            "retroactively to from and after June 30, 2003 and section 4 of this act is effective retroactively to from "
            "and after June 30, 2003.",
        ],
        dt.date(2003, 9, 18),
    )
    for key in (("1", "5-504"), ("2", "5-505"), ("4", "5-522")):
        assert (rows[key].eff_kind, rows[key].eff_date) == ("retroactive", dt.date(2003, 7, 1)), key


def test_a_retroactive_day_for_the_section_as_added_reaches_neither_the_repeal_before_it_nor_a_misnumbered_version():
    # Laws 2010, ch. 243, secs. 2, 3 and 20 (cut); Laws 1994, ch. 324, secs. 13 to 15 (cut)
    rows = _parse(
        [
            "Sec. 2. Repeal\n\nSections 37-107 and 37-108, Arizona Revised Statutes, are repealed.",
            "Sec. 3. Title 37, chapter 1, article 1, Arizona Revised Statutes, is amended by adding a new section 37-107, "
            "to read:\n\n37-107. Text",
            "Sec. 20. Retroactivity\n\nSection 37-107, Arizona Revised Statutes, as added by this act, and section 18 of "
            "this act apply retroactively to from and after June 30, 2010.",
        ],
        dt.date(2010, 7, 29),
    )
    assert (rows[("3", "37-107")].eff_kind, rows[("3", "37-107")].eff_date) == ("retroactive", dt.date(2010, 7, 1))
    assert rows[("2", "37-107")].eff_kind is None
    rows = _parse(
        [
            "Sec. 13. Section 41-2417, Arizona Revised Statutes, is amended to read:\n\n41-2417. Text",
            "Sec. 14. Section 41-2417, Arizona Revised Statutes, as amended by section 13 of this act, is amended to read:"
            "\n\n41-2417. Text",
            "Sec. 15. Retroactive application\n\nSection 41-2417, Arizona Revised Statutes, as amended by section 18 of "
            "this act, applies retroactively to January 1, 1994.",
        ],
        dt.date(1994, 7, 17),
    )
    assert rows[("13", "41-2417")].eff_kind is None and rows[("14", "41-2417")].eff_kind is None


def test_a_repeal_once_held_with_the_retroactive_day_no_longer_takes_it():
    # Laws 2017, ch. 76, sec. 10: released with the day; ruled 2026-12-12 that "as amended by this act" does not reach it
    c = acts.Change(act_section="10", action="repeal", section="42-5061")
    item = "Section 42-5061, Arizona Revised Statutes, as amended by this act, applies retroactively to June 1, 1998."
    assert not acts.reaches(item, c, retroactive=True)
    assert not hasattr(acts, "_RETRO_REPEALS_HELD")


def test_a_day_another_clause_gives_one_row_does_not_block_another_row_of_the_section():
    # Laws 2000, 7th S.S., ch. 1, secs. 16, 25 and 26 (cut to one statute): the delayed repeal keeps its own date
    rows = _parse(
        [
            "Sec. 16. Section 43-1086, Arizona Revised Statutes, is amended to read:\n\n43-1086. Text",
            "Sec. 25. Delayed repeal\n\nSection 43-1086, Arizona Revised Statutes, is repealed from and after December 31, 2003.",
            "Sec. 26. Retroactivity\n\nSection 43-1086, Arizona Revised Statutes, as amended by this act, applies "
            "retroactively to taxable years beginning from and after December 31, 1999.",
        ],
        dt.date(2000, 12, 14),
    )
    assert (rows[("16", "43-1086")].eff_kind, rows[("16", "43-1086")].eff_date) == ("retroactive", dt.date(2000, 1, 1))
    assert (rows[("25", "43-1086")].eff_kind, rows[("25", "43-1086")].eff_date) == ("stated", dt.date(2004, 1, 1))


def test_the_sentence_dating_this_acts_change_gives_its_row_the_day_over_one_dating_another_laws_paragraph():
    # Laws 1995, ch. 200, sec. 21 A and B (cut)
    rows = _parse(
        [
            "Sec. 2. Section 42-1310.01, Arizona Revised Statutes, is amended to read:\n\n42-1310.01. Text",
            "Sec. 21. Retroactivity\n\nA. Section 42-1310.01, subsection A, paragraph 41, Arizona Revised Statutes, as "
            "added by Laws 1994, chapter 240, section 1, applies retroactively to taxable periods beginning from and after "
            "June 30, 1990. B. Section 42-1310.01, subsection A, paragraph 42, Arizona Revised Statutes, as amended by this "
            "act, applies retroactively to July 17, 1994.",
        ],
        dt.date(1995, 7, 13),
    )
    assert (rows[("2", "42-1310.01")].eff_kind, rows[("2", "42-1310.01")].eff_date) == ("retroactive", dt.date(1994, 7, 17))


def test_a_transfer_dated_from_and_after_in_its_own_sentence_takes_that_day():
    # Laws 1998, 3rd S.S., ch. 1, sec. 53: the act's general day is 1998-07-08; the move waits for the year's end
    text = (
        "Sec. 53. Transfer and renumber\n\nSection 42-1342, Arizona Revised Statutes, as added by this act, is transferred and"
        " renumbered from and after December 31, 1998, for placement in title 42, chapter 5, article 1, Arizona Revised"
        " Statutes, as section 42-5030.01.\n"
    )
    (c,) = [
        c
        for c in acts.parse_unit_changes(acts.classify_unit(acts.Unit(number="53", kind="", text=text)))
        if c.action == "renumber"
    ]
    assert (c.section, c.new_number, c.eff_kind, c.eff_date) == ("42-1342", "42-5030.01", "stated", dt.date(1999, 1, 1))


def test_a_renumber_dated_from_and_after_takes_that_day():
    # Laws 1998, 3rd S.S., ch. 1, sec. 66
    text = "Sec. 66. Renumber\n\nSection 42-15012, Arizona Revised Statutes, is renumbered from and after December 31, 1998 as section 42-15013.\n"
    (c,) = [
        c
        for c in acts.parse_unit_changes(acts.classify_unit(acts.Unit(number="66", kind="", text=text)))
        if c.action == "renumber"
    ]
    assert (c.section, c.new_number, c.eff_date) == ("42-15012", "42-15013", dt.date(1999, 1, 1))
