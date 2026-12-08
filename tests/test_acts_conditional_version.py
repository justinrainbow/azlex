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
