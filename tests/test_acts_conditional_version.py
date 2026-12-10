"""A conditional enactment naming one version of a section the act amends twice: Laws 2008, ch. 77 amends 41-2124.01 as
Laws 2007, ch. 292 sec. 12 amended it (sec. 1) and as sec. 13 amended it (sec. 2); its sec. 3 makes only the second
conditional, as Legislative Council's table has it (sec. 12's version general, sec. 13's conditional). The units are
the act's own words."""

import datetime as dt

from azlex_tools.session_laws import acts

GENERAL = dt.date(2008, 9, 26)
VERSION = "Section 41-2124.01, Arizona Revised Statutes, as amended by Laws 2007, chapter 292, section {}, is amended to read:"
CONDITION = (
    "Sec. 3. Conditional enactment\n\nSection 41-2124.01, Arizona Revised Statutes, as amended by Laws 2007, chapter "
    "292, section 13 and this act, does not become effective unless the condition prescribed in Laws 2007, chapter 292, "
    "section 27, subsection B occurs."
)


def _parse(first: str, second: str) -> list[acts.Change]:
    units = [
        acts.Unit(number="1", kind="", text=f"Section 1. {first}\n\n41-2124.01. Area C; fuel reformulation; rules"),
        acts.Unit(number="2", kind="", text=f"Sec. 2. {second}\n\n41-2124.01. Area C; fuel reformulation; rules"),
        acts.Unit(number="3", kind="", text=CONDITION),
    ]
    changes = [acts.Change("1", "amend", section="41-2124.01"), acts.Change("2", "amend", section="41-2124.01")]
    eff = acts.parse_effective([acts.classify_unit(u) for u in units], GENERAL, None, changes)
    assert (eff.kind, eff.date) == ("general", GENERAL)
    return changes


def test_only_the_act_section_amending_the_named_version_is_conditional():
    one, two = _parse(VERSION.format(12), VERSION.format(13))
    assert (one.eff_kind, one.eff_uncertain) == (None, False)  # the act's general date
    assert (two.eff_kind, two.eff_date, two.eff_uncertain) == ("conditional", None, True)


def test_with_no_act_section_citing_the_version_every_change_to_the_section_waits():
    # the amending sentences lost to the OCR, or the version cited nowhere: as before, every change to the section waits
    plain = "Section 41-2124.01, Arizona Revised Statutes, is amended to read:"
    one, two = _parse(plain, plain)
    assert one.eff_kind == two.eff_kind == "conditional"


def test_each_lettered_part_names_its_own_version():
    """Laws 2011, ch. 163 sec. 5: A. makes the version Laws 2008 ch. 64 sec. 1 made conditional, B. the one Laws 2010
    ch. 253 sec. 1 made; sec. 1 amends a third version (Laws 2007 ch. 292 sec. 19), which keeps the general date."""
    head = "Section 49-542, Arizona Revised Statutes, as amended by Laws {}, is amended to read:"
    cites = ["2007, chapter 292, section 19", "2008, chapter 64, section 1", "2010, chapter 253, section 1"]
    clause = (
        "Sec. 4. Conditional enactment\n\nA. Section 49-542, Arizona Revised Statutes, as amended by Laws 2008, chapter 64,"
        " section 1 and this act, does not become effective unless the condition prescribed in Laws 2008, chapter 64,"
        " section 2 is met. B. Section 49-542, Arizona Revised Statutes, as amended by Laws 2010, chapter 253, section 1"
        " and this act, does not become effective unless the condition prescribed in Laws 2010, chapter 253, section 3"
        " is met."
    )
    units = [
        acts.Unit(number=str(i + 1), kind="", text=f"Sec. {i + 1}. {head.format(c)}\n\n49-542. Emissions")
        for i, c in enumerate(cites)
    ]
    units.append(acts.Unit(number="4", kind="", text=clause))
    changes = [acts.Change(str(i + 1), "amend", section="49-542") for i in range(3)]
    acts.parse_effective([acts.classify_unit(u) for u in units], GENERAL, None, changes)
    assert [c.eff_kind for c in changes] == [None, "conditional", "conditional"]


def test_two_statutes_each_with_its_own_version():
    """Laws 2021, ch. 417 sec. 14 makes conditional 42-5061 as Laws 2019 ch. 273 sec. 8 amended it (the act's sec. 5)
    and 42-6004 as Laws 2019 ch. 163 sec. 24 amended it (sec. 11); secs. 4 and 10 amend the other versions."""
    heads = [
        ("4", "42-5061", "Laws 2019, chapter 273, section 7 and chapter 288, section 1"),
        ("5", "42-5061", "Laws 2019, chapter 273, section 8 and chapter 288, section 2"),
        ("10", "42-6004", "Laws 2019, chapter 163, section 23 and chapter 189, section 3"),
        ("11", "42-6004", "Laws 2019, chapter 163, section 24 and chapter 189, section 4"),
    ]
    clause = (
        "Sec. 14. Conditional enactment\n\nSection 42-5061, Arizona Revised Statutes, as amended by Laws 2019, chapter"
        " 273, section 8 and chapter 288, section 2 and this act, and section 42-6004, Arizona Revised Statutes, as amended"
        " by Laws 2019, chapter 163, section 24 and chapter 189, section 4 and this act, become effective on the date"
        " prescribed by Laws 2018, chapter 263, section 5 but only on the occurrence of the conditions prescribed by Laws"
        " 2018, chapter 263, section 5."
    )
    units = [
        acts.Unit(
            number=n, kind="", text=f"Sec. {n}. Section {s}, Arizona Revised Statutes, as amended by {v}, is amended to read:"
        )
        for n, s, v in heads
    ]
    units.append(acts.Unit(number="14", kind="", text=clause))
    changes = [acts.Change(n, "amend", section=s) for n, s, _ in heads]
    acts.parse_effective([acts.classify_unit(u) for u in units], GENERAL, None, changes)
    assert [c.eff_kind for c in changes] == [None, "conditional", None, "conditional"]


def test_a_version_in_a_list_of_a_years_chapters():
    # "as amended by Laws 2018, chapter 9, section 1, chapter 163, section 1, ...": every chapter of the year's list
    # is a version the amending sentence names, not the first only
    from azlex_tools.session_laws.acts import _versions_cited

    assert _versions_cited(
        "Section 28-101, Arizona Revised Statutes, as amended by Laws 2018, chapter 9, section 1, chapter 163, section 1 "
        "and chapter 89, section |, is amended to read:"
    ) == {("2018", "9", "1"), ("2018", "163", "1"), ("2018", "89", "1")}
    # a title's chapter and an A.R.S. section number are not a session law's
    assert _versions_cited("Laws 2019, chapter 273, section 8, title 42, chapter 5, section 42-5061") == {("2019", "273", "8")}

    listed = (
        "Section 41-2124.01, Arizona Revised Statutes, as amended by Laws 2007, chapter 9, section 1, chapter 292, "
        "section 13, is amended to read:"
    )
    one, two = _parse(VERSION.format(12), listed)
    assert (one.eff_kind, one.eff_uncertain) == (None, False)
    assert (two.eff_kind, two.eff_uncertain) == ("conditional", True)


def test_a_delayed_date_naming_a_version_dates_only_the_act_section_amending_it():
    # 2019 ch. 89: sec. 1 amends 28-101 as Laws 2018 ch. 306 sec. 1 left it, sec. 2 as ch. 306 sec. 2 did; sec. 7
    # delays the second only (Council: sec. 1 G, sec. 2 9/1/20)
    head = "Section 28-101, Arizona Revised Statutes, as amended by Laws 2018, chapter 306, section {}, is amended to read:"
    units = [
        acts.Unit(number="1", kind="", text=f"Section 1. {head.format(1)}\n\n28-101. Definitions"),
        acts.Unit(number="2", kind="", text=f"Sec. 2. {head.format(2)}\n\n28-101. Definitions"),
        acts.Unit(
            number="7",
            kind="",
            text="Sec. 7. Effective date\n\nSection 28-101, Arizona Revised Statutes, as amended by Laws 2018, chapter "
            "306, section 2 and this act, is effective from and after August 31, 2020.",
        ),
    ]
    changes = [acts.Change("1", "amend", section="28-101"), acts.Change("2", "amend", section="28-101")]
    acts.parse_effective([acts.classify_unit(u) for u in units], dt.date(2019, 8, 27), None, changes)
    one, two = changes
    assert (one.eff_kind, one.eff_date) == (None, None)
    assert (two.eff_kind, two.eff_date) == ("stated", dt.date(2020, 9, 1))


def _dated(units, approved, changes):
    acts.parse_effective([acts.classify_unit(u) for u in units], approved, None, changes)
    return {(c.act_section, c.section): (c.eff_kind, c.eff_date) for c in changes}


def test_a_part_naming_the_statute_as_renumbered_and_amended_dates_the_acts_amendments():
    # 2016 ch. 232 sec. 59: D dates the renumbered and amended sections; F dates the repeal of 3-3491's 2015 version
    ars = "Arizona Revised Statutes"
    units = [
        acts.Unit(
            number="23",
            kind="",
            text=f"Sec. 23. Repeal\n\nSection 3-3491, {ars}, as amended by Laws 2015, chapter 244, section 2, is repealed.",
        ),
        acts.Unit(
            number="25",
            kind="",
            text=f"Sec. 25. Section 3-3491, {ars}, as renumbered, is amended to read:\n\n3-3491. Definitions",
        ),
        acts.Unit(
            number="26", kind="", text=f"Sec. 26. Section 3-3492, {ars}, as renumbered, is amended to read:\n\n3-3492. Licenses"
        ),
        acts.Unit(
            number="59",
            kind="",
            text="Sec. 59. Effective dates\n\n"
            f"D. Sections 3-3491 and 3-3492, {ars}, as renumbered and amended by this act, are effective from and "
            "after June 30, 2016.\n\n"
            f"F. Section 3-3491, {ars}, as amended by Laws 2015, chapter 244, section 2 and as repealed by this act, "
            "is effective from and after June 30, 2016.",
        ),
    ]
    changes = [
        acts.Change("23", "repeal", section="3-3491"),
        acts.Change("25", "amend", section="3-3491"),
        acts.Change("26", "amend", section="3-3492"),
    ]
    july = ("stated", dt.date(2016, 7, 1))
    assert _dated(units, dt.date(2016, 5, 18), changes) == {
        ("23", "3-3491"): july,
        ("25", "3-3491"): july,
        ("26", "3-3492"): july,
    }


def test_a_retroactive_part_on_a_version_does_not_reach_the_repeal_of_another_version():
    # 1995 ch. 200 sec. 21: A names 42-1310.01's 1994 ch. 240 version (sec. 2 amends it), B the act's own amendment;
    # sec. 3 repeals another version and keeps the act's date
    ars = "Arizona Revised Statutes"
    units = [
        acts.Unit(
            number="2",
            kind="",
            text=f"Sec. 2. Section 42-1310.01, {ars}, as amended by Laws 1994, chapter 240, "
            "section 1, is amended to read:\n\n42-1310.01. Exemptions",
        ),
        acts.Unit(
            number="3",
            kind="",
            text=f"Sec. 3. Repeal\n\nSection 42-1310.01, {ars}, as amended by Laws 1994, chapter 305, section 1, is repealed.",
        ),
        acts.Unit(
            number="21",
            kind="",
            text="Sec. 21. Retroactivity\n\n"
            f"A. Section 42-1310.01, subsection A, paragraph 41, {ars}, as added by Laws 1994, chapter 240, section "
            "1, applies retroactively to taxable periods beginning from and after June 30, 1990.\n\n"
            f"B. Section 42-1310.01, subsection A, paragraph 42, {ars}, as amended by this act, applies "
            "retroactively to July 17, 1994.",
        ),
    ]
    changes = [acts.Change("2", "amend", section="42-1310.01"), acts.Change("3", "repeal", section="42-1310.01")]
    got = _dated(units, dt.date(1995, 4, 19), changes)
    assert got[("2", "42-1310.01")][0] == "retroactive"
    assert got[("3", "42-1310.01")] == (None, None)


def test_parts_naming_a_version_and_an_act_section_date_their_own_rows():
    # 1998 ch. 214 sec. 29: B the row amending Laws 1998 ch. 1 sec. 118's version, C the row "as amended by section 19"
    ars = "Arizona Revised Statutes"
    units = [
        acts.Unit(
            number="18",
            kind="",
            text=f"Sec. 18. Section 41-1092.02, {ars}, as amended by Laws 1998, chapter 1, "
            "section 118, is amended to read:\n\n41-1092.02. Appealable agency actions",
        ),
        acts.Unit(
            number="19",
            kind="",
            text=f"Sec. 19. Section 41-1092.02, {ars}, as amended by section 18 of this act, "
            "is amended to read:\n\n41-1092.02. Appealable agency actions",
        ),
        acts.Unit(
            number="29",
            kind="",
            text="Sec. 29. Effective dates\n\n"
            f"B. Section 41-1092.02, {ars}, as amended by Laws 1998, chapter 1, section 118 and section 18 of this "
            "act, is effective from and after December 31, 1998.\n\n"
            f"C. Section 41-1092.02, {ars}, as amended by section 19 of this act, is effective from and after June "
            "30, 1999.",
        ),
    ]
    changes = [acts.Change("18", "amend", section="41-1092.02"), acts.Change("19", "amend", section="41-1092.02")]
    assert _dated(units, dt.date(1998, 5, 29), changes) == {
        ("18", "41-1092.02"): ("stated", dt.date(1999, 1, 1)),
        ("19", "41-1092.02"): ("stated", dt.date(1999, 7, 1)),
    }
