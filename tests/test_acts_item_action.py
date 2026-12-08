"""Words dating sections by number ("Sections ... 41-1518, Arizona Revised Statutes, as amended by this act") date the
act's amendments of them, not its repeal of the same numbers in another act section, which keeps its own delayed
repeal's date; words naming the repeal ("... and repealed by this act") still date it. The units are the acts' own
words, cut to what the tests use."""

import datetime as dt

from azlex_tools.session_laws import acts


def _parse(texts: list[str], general: dt.date) -> list[acts.Change]:
    units = [acts.classify_unit(acts.Unit(number=t.split()[1].rstrip(".,"), kind="", text=t)) for t in texts]
    changes = [c for u in units for c in acts.parse_unit_changes(u)]
    acts.parse_effective(units, general, None, changes)
    return changes


AMEND = "Sec. {n}. Section {s}, Arizona Revised Statutes, is amended to read:\n\n{s}. Text"


def test_a_delayed_repeal_keeps_its_date_beside_a_list_of_the_amended_sections():
    # Laws 2001, ch. 22: secs. 6-9 amend the four, sec. 10 repeals them later, sec. 22 dates the amendments
    got = _parse(
        [
            AMEND.format(n=6, s="41-1505"),
            AMEND.format(n=9, s="41-1518"),
            "Sec. 10. Delayed repeal\n\nSections 41-1505, 41-1505.11, 41-1512 and 41-1518, Arizona Revised Statutes, are "
            "repealed from and after September 30, 2002.",
            "Sec. 22. Effective date\n\nA. The following are effective from and after December 31, 2001:\n1. Sections "
            "35-726, 35-728, 35-729, 35-913, 41-885, 41-1505, 41-1505.11, 41-1512 and 41-1518, Arizona Revised Statutes, "
            "as amended by this act.\n2. Title 41, chapter 37, Arizona Revised Statutes, as added by this act.\nB. The "
            "following are effective from and after September 30, 2002:\n1. Sections 41-3907, 44-313 and 44-314, Arizona "
            "Revised Statutes, as amended by this act.",
        ],
        dt.date(2001, 8, 9),
    )
    by = {(c.action, c.section): (c.eff_kind, c.eff_date) for c in got}
    assert by[("amend", "41-1505")] == by[("amend", "41-1518")] == ("stated", dt.date(2002, 1, 1))
    repeals = {s: v for (a, s), v in by.items() if a == "repeal"}
    assert set(repeals) == {"41-1505", "41-1505.11", "41-1512", "41-1518"}
    assert set(repeals.values()) == {("stated", dt.date(2002, 10, 1))}


def test_a_sentence_saying_as_amended_reaches_no_repeal():
    # the sentence path: the same words as a sentence, not a list (a made-up clause on 2001 ch. 22's units)
    got = _parse(
        [
            AMEND.format(n=6, s="41-1505"),
            "Sec. 10. Delayed repeal\n\nSection 41-1505, Arizona Revised Statutes, is repealed from and after September "
            "30, 2002.",
            "Sec. 22. Effective date\n\nSection 41-1505, Arizona Revised Statutes, as amended by this act, is effective "
            "from and after December 31, 2001.",
        ],
        dt.date(2001, 8, 9),
    )
    by = {c.action: (c.eff_kind, c.eff_date) for c in got if c.section == "41-1505"}
    assert by == {"amend": ("stated", dt.date(2002, 1, 1)), "repeal": ("stated", dt.date(2002, 10, 1))}


def test_an_item_naming_the_repeal_dates_it():
    # Laws 2020, ch. 78: secs. 1 and 2 amend two versions of 28-101, sec. 3 repeals a third; sec. 5's item 2 dates
    # the repeal ("... and repealed by this act"), from and after August 31, 2020
    got = _parse(
        [
            "Section 1. Section 28-101, Arizona Revised Statutes, as amended by Laws 2019, chapter 89, section 1 and "
            "chapter 120, section 1, is amended to read:\n\n28-101. Definitions",
            "Sec. 3. Repeal\n\nSection 28-101, Arizona Revised Statutes, as amended by Laws 2019, chapter 89, section 2 "
            "and chapter 120, section 2, is repealed.",
            "Sec. 5. Effective date\n\nThe following sections are effective from and after August 31, 2020:\n1. Section "
            "28-101, Arizona Revised Statutes, as amended by Laws 2019, chapter 89, section 1, chapter 120, section 1 and "
            "this act.\n2. Section 28-101, Arizona Revised Statutes, as amended by Laws 2019, chapter 89, section 2 and "
            "chapter 120, section 2 and repealed by this act.",
        ],
        dt.date(2020, 9, 19),
    )
    by = {c.action: (c.eff_kind, c.eff_date) for c in got if c.section == "28-101"}
    assert by == {"amend": ("stated", dt.date(2020, 9, 1)), "repeal": ("stated", dt.date(2020, 9, 1))}


def test_a_repeal_with_no_date_of_its_own_takes_the_date_beside_the_amendment():
    # Laws 2014, ch. 245: sec. 9 repeals one version of 42-5075 with no date, sec. 8 amends another, and sec. 34 dates
    # "section 42-5075 ... as amended by ... and this act" from and after December 31, 2014: the repeal goes with it
    got = _parse(
        [
            AMEND.format(n=8, s="42-5075"),
            "Sec. 9. Repeal\n\nSection 42-5075, Arizona Revised Statutes, as amended by Laws 2013, chapter 255, section 15, "
            "is repealed.",
            "Sec. 34. Effective date\n\nSection 42-5075, Arizona Revised Statutes, as amended by Laws 2013, first regular "
            "session, chapter 153, section 1 and Laws 2013, first special session, chapter 9, section 6 and this act, is "
            "effective from and after December 31, 2014.",
        ],
        dt.date(2014, 7, 24),
    )
    by = {c.action: (c.eff_kind, c.eff_date) for c in got if c.section == "42-5075"}
    assert by == {"amend": ("stated", dt.date(2015, 1, 1)), "repeal": ("stated", dt.date(2015, 1, 1))}
