"""A list whose lead-in gives the date ("The following are effective from and after December 31, 2001: 1. Sections
... as amended by this act. 2. ..."), in a lettered subsection or with no "sections" in it, dates its items; a lead-in
naming an event ("as prescribed in Laws 2005, chapter 143, section 15", "the earlier of: 1. July 26, 1993. 2. The date
when ...") makes them conditional. The clauses are the acts' own words, cut to the items the tests use."""

import datetime as dt

from azlex_tools.session_laws import acts

GENERAL = dt.date(1999, 8, 1)  # any general effective date


def _changes(clause_sec: str, clause: str, amended: list[tuple[str, str]]) -> dict[str | None, tuple]:
    units = [
        acts.Unit(number=n, kind="", text=f"Sec. {n}. Section {s}, Arizona Revised Statutes, is amended to read:\n\n{s}. Text")
        for n, s in amended
    ]
    units.append(acts.Unit(number=clause_sec, kind="", text=f"Sec. {clause_sec}. Effective date\n\n{clause}"))
    changes = [acts.Change(n, "amend", section=s) for n, s in amended]
    acts.parse_effective([acts.classify_unit(u) for u in units], GENERAL, None, changes)
    return {c.section: (c.eff_kind, c.eff_date, c.eff_uncertain) for c in changes}


def test_a_lead_in_in_the_fourth_subsection_dates_its_items():
    # Laws 1988, ch. 302, sec. 70
    got = _changes(
        "70",
        "A. Section 36-562, Arizona Revised Statutes, as amended by section 17 of this act, is effective from and after "
        "October 1, 1988.\nB. Section 36-2906, Arizona Revised Statutes, as amended by section 27 of this act, is effective "
        "on the full implementation date as defined in section 36-2931.01, Arizona Revised Statutes.\nD. The following are "
        "effective on October 1, 1989:\n1. Sections 11-291 and 11-293, Arizona Revised Statutes, as amended by this act.\n"
        "2. Section 11-293.01, Arizona Revised Statutes, as amended by section 5 of this act.\n3. Section 11-297, Arizona "
        "Revised Statutes, as amended by section 8 of this act.",
        [("17", "36-562"), ("27", "36-2906"), ("3", "11-291"), ("5", "11-293.01"), ("8", "11-297")],
    )
    oct89 = ("stated", dt.date(1989, 10, 1), False)
    assert got["11-291"] == got["11-293.01"] == got["11-297"] == oct89
    assert got["36-562"] == ("stated", dt.date(1988, 10, 2), False)  # its own sentence, as before
    assert got["36-2906"] == ("stated", None, True)  # an implementation date: left for later


def test_two_lettered_lists_each_date_their_own_items():
    # Laws 2001, ch. 22, sec. 22
    got = _changes(
        "22",
        "A. The following are effective from and after December 31, 2001:\n1. Sections 35-726, 35-728, 35-729, 35-913, "
        "41-885, 41-1505, 41-1505.11, 41-1512 and 41-1518, Arizona Revised Statutes, as amended by this act.\n2. Title 41, "
        "chapter 37, Arizona Revised Statutes, as added by this act.\nB. The following are effective from and after "
        "September 30, 2002:\n1. Sections 41-3907, 44-313 and 44-314, Arizona Revised Statutes, as amended by this act.\n"
        "2. Title 41, chapter 37, article 2, Arizona Revised Statutes, as added by this act.",
        [("1", "35-726"), ("7", "41-1518"), ("12", "44-313")],
    )
    assert got["35-726"] == got["41-1518"] == ("stated", dt.date(2002, 1, 1), False)
    assert got["44-313"] == ("stated", dt.date(2002, 10, 1), False)


def test_a_lead_in_after_a_dated_sentence():
    # Laws 2001, ch. 325, sec. 16
    got = _changes(
        "16",
        "A. Section 28-2051, Arizona Revised Statutes, as amended by section 3 of this act and section 28-2356, Arizona "
        "Revised Statutes, as amended by section 15 of this act, are effective from and after December 31, 2001.\nB. The "
        "following are effective from and after December 31, 2002:\n1. Sections 28-2054, 28-2055, 28-2059 and 28-2132, "
        "Arizona Revised Statutes, as amended by this act.\n2. Section 28-2058, Arizona Revised Statutes, as amended by "
        "Laws 2000, chapter 198, section 2 and this act.\n3. Sections 28-2064 and 28-2134, Arizona Revised Statutes, as "
        "added by this act.",
        [("3", "28-2051"), ("5", "28-2054"), ("8", "28-2058")],
    )
    assert got["28-2051"] == ("stated", dt.date(2002, 1, 1), False)
    assert got["28-2054"] == got["28-2058"] == ("stated", dt.date(2003, 1, 1), False)


def test_a_lead_in_naming_no_sections():
    # Laws 2022, ch. 352, sec. 11 (the items' numbers lost to ". ")
    got = _changes(
        "11",
        "The following are effective from and after December 31, 2023:\n. Section 13-712, Arizona Revised Statutes, as "
        "amended by this act.\n. Section 13-4501, Arizona Revised Statutes, as amended by this act.\n. Section 36-425.06, "
        "Arizona Revised Statutes, as amended by this act. . Title 36, chapter 40, Arizona Revised Statutes, as added by "
        "this act.",
        [("1", "13-712"), ("2", "13-4501"), ("8", "36-425.06")],
    )
    assert set(got.values()) == {("stated", dt.date(2024, 1, 1), False)}


def test_a_lead_in_naming_another_acts_condition_is_conditional():
    # Laws 2006, ch. 114, sec. 14
    got = _changes(
        "14",
        "The following are effective as prescribed in Laws 2005, chapter 143, section 15:\n1. Section 45-611, Arizona "
        "Revised Statutes, as amended by Laws 2005, chapter 143, section 1 and this act.\n2. Section 45-2423, Arizona "
        "Revised Statutes, as amended by Laws 2005, chapter 143, section 4 and this act.",
        [("1", "45-611"), ("2", "45-2423")],
    )
    assert set(got.values()) == {("conditional", None, True)}


def test_the_earlier_of_a_date_and_an_event_is_conditional():
    # Laws 1991, ch. 75, sec. 5 (the event cut short)
    got = _changes(
        "5",
        "Sections 2 and 8 of this act become effective on the earlier of:\n1. July 26, 1993.\n2. The date when a "
        "telecommunications company establishes a dual party relay system in this state for persons who are deaf or "
        "hearing or speech impaired pursuant to section 401 of the Americans with disabilities act.",
        [("2", "36-1941"), ("8", "36-1946"), ("3", "36-1947")],
    )
    assert got["36-1941"] == got["36-1946"] == ("conditional", None, True)
    assert got["36-1947"] == (None, None, False)  # not named: the act's date
