"""Effective-date clause forms read in an act's effective-date unit: sections named with "§", sections named by number
alone, "the remainder of this act", "the effective date of this act, except sections ...", a running head run into the
clause, A.R.S. sections listed alone, and a dated condition on one section. The clauses are the acts' own words; the
amending units are cut to what the tests use."""

import datetime as dt

from azlex_tools.session_laws import acts


def _amend(number: str, section: str) -> str:
    return f"Sec. {number}. Section {section}, Arizona Revised Statutes, is amended to read:\n\n{section}. Text"


def _parse(units: list[str], general: dt.date) -> tuple[acts.ActEffective, dict[str, list[acts.Change]]]:
    parsed = [acts.classify_unit(acts.Unit(number=t.split()[1].rstrip(".,"), kind="", text=t)) for t in units]
    changes = [c for u in parsed for c in acts.parse_unit_changes(u)]
    eff = acts.parse_effective(parsed, general, None, changes)
    by_section: dict[str, list[acts.Change]] = {}
    for c in changes:
        by_section.setdefault(c.act_section, []).append(c)
    return eff, by_section


def _dates(rows: dict[str, list[acts.Change]]) -> dict[str, tuple[str | None, dt.date | None]]:
    return {n: (cs[0].eff_kind, cs[0].eff_date) for n, cs in rows.items()}


def test_sections_named_with_the_section_sign():
    # Laws 1978, ch. 198, sec. 42
    _, rows = _parse(
        [_amend("2", "36-551"), _amend("5", "36-554"), _amend("37", "36-591")]
        + [
            "Sec. 42. Effective dates\n\nA. The provisions of §§ 2, 3, 4, 7, 9, 10, 12, 15, 16, 17, 18, 20, 22, 23, 25, 26, 27, "
            "29, 30, 34 and 35 of this act shall become effective on January 1, 1979.\n\nB. The provisions of § 37 of this act "
            "shall become effective on December 1, 1978."
        ],
        dt.date(1978, 9, 3),
    )
    got = _dates(rows)
    assert got["2"] == ("stated", dt.date(1979, 1, 1))
    assert got["37"] == ("stated", dt.date(1978, 12, 1))
    assert got["5"] == (None, None)
    assert "effective date from sec. 42 A of this act" in (rows["2"][0].basis or "")


def test_sections_named_by_number_alone_a_one_read_as_a_bar():
    # Laws 1996, ch. 195, sec. 8
    _, rows = _parse(
        [_amend("1", "32-1159"), _amend("3", "41-2501"), _amend("6", "34-226")]
        + ["Sec. 8. Delayed effective date\n\nSections |, 2, 3, 4, 5 and 7 are effective from and after June 30, 1998."],
        dt.date(1996, 7, 20),
    )
    got = _dates(rows)
    assert got["1"] == got["3"] == ("stated", dt.date(1998, 7, 1))
    assert got["6"] == (None, None)


def test_a_list_of_ranges_and_single_sections_beside_a_second_subsection():
    # Laws 1993, ch. 255, sec. 98
    _, rows = _parse(
        [_amend("39", "13-701"), _amend("40", "13-702"), _amend("41", "13-703"), _amend("96", "13-704")]
        + [
            "Sec. 98. Delayed effective date\n\nA. Sections 1 through 39, section 41, section 43 and sections 45 through 95 are "
            "effective from and after December 31, 1993.\n\nB. Sections 40, 42 and 44 of this act are effective from and "
            "after July 1, 1994."
        ],
        dt.date(1993, 7, 17),
    )
    got = _dates(rows)
    assert got["39"] == got["41"] == ("stated", dt.date(1994, 1, 1))
    assert got["40"] == ("stated", dt.date(1994, 7, 2))
    assert got["96"] == (None, None)


def test_the_remainder_of_the_act():
    # Laws 1990, ch. 374, sec. 449
    eff, rows = _parse(
        [_amend("1", "3-223"), _amend("420", "23-1101"), _amend("446", "23-1102")]
        + [
            "Sec. 449. Effective dates; retroactivity\n\nA. Sections 420 and 446 of this act are effective as provided by law "
            "and, in addition, section 420 of this act is effective retroactive to July 1, 1990.\n\nB. The remainder of this "
            "act is effective from and after December 31, 1990."
        ],
        dt.date(1990, 9, 27),
    )
    got = _dates(rows)
    assert got["1"] == ("stated", dt.date(1991, 1, 1))
    assert got["446"] == ("general", dt.date(1990, 9, 27))
    assert got["420"][0] != "stated"
    assert (eff.kind, eff.date) == ("general", dt.date(1990, 9, 27))
    assert "effective date from sec. 449 B of this act (the remainder of the act)" in (rows["1"][0].basis or "")


def test_a_remainder_effective_as_provided_by_law_dates_nothing():
    _, rows = _parse(
        [_amend("1", "3-223"), _amend("2", "3-224")]
        + [
            "Sec. 5. Effective dates\n\nA. Section 2 of this act is effective from and after June 30, 1978.\n\nB. The "
            "remainder of this act is effective as provided by law."
        ],
        dt.date(1977, 8, 27),
    )
    got = _dates(rows)
    assert got["1"] == (None, None)
    assert got["2"] == ("stated", dt.date(1978, 7, 1))


def test_the_effective_date_of_this_act_except_sections():
    # Laws 1960, ch. 119, sec. 4
    eff, rows = _parse(
        [_amend("1", "15-651"), _amend("2", "15-652")]
        + [
            "Sec. 4. EFFECTIVE DATE; EXCEPTIONS\n\nThe effective date of this act, except sections 2 and 8 thereof, is July 1, 1961."
        ],
        dt.date(1960, 6, 25),
    )
    assert (eff.kind, eff.date) == ("stated", dt.date(1961, 7, 1))
    got = _dates(rows)
    assert got["1"] == (None, None)  # the act's date
    assert got["2"] == ("general", dt.date(1960, 6, 25))


def test_a_running_head_run_into_the_clause():
    # Laws 1974, ch. 120, sec. 12
    eff, _ = _parse(
        [_amend("1", "38-741")]
        + [
            "Sec. 12. Effective date\n\nCH—120, 121 409 LAWS OF ARIZONA The provisions of this act shall become effective "
            "July 1, 1975."
        ],
        dt.date(1974, 8, 9),
    )
    assert (eff.kind, eff.date) == ("stated", dt.date(1975, 7, 1))


def test_a_date_before_the_general_one_read_past_a_running_head_is_left_for_review():
    # Laws 1970, ch. 168, sec. 5: July 1, 1970, before the general date and with no emergency clause
    eff, _ = _parse(
        [_amend("3", "36-551")]
        + [
            "Sec. 5. EFFECTIVE DATE\n\nCH - 169 800 LAWS OF ARIZONA The provisions of this act shall become effective July "
            "1, 1970."
        ],
        dt.date(1970, 8, 11),
    )
    assert (eff.kind, eff.date) == ("general", dt.date(1970, 8, 11))


def test_statutes_listed_alone_whole_sections_only():
    # Laws 1968, ch. 200, sec. 10
    _, rows = _parse(
        [
            "Sec. 1. Title 38, chapter 4, Arizona Revised Statutes, is amended by adding article 5, sections 38-901 through "
            "38-909, to read:\n\n38-901. Text\n\n38-904. Text\n\n38-908. Text",
            "Sec. 10. EFFECTIVE DATES\n\nA. Sections 38-901, 38-902, 38-903, paragraphs 1, 2, 18 and 19 of 38-904, 38-905, "
            "38-906, 38-907 and 38-909, shall become effective on July 1, 1968.",
        ],
        dt.date(1968, 6, 20),
    )
    got = {c.section: (c.eff_kind, c.eff_date) for c in rows["1"]}
    assert got["38-901"] == ("stated", dt.date(1968, 7, 1))
    assert got["38-904"] == (None, None)  # dated paragraph by paragraph
    assert got["38-908"] == (None, None)


def test_a_dated_condition_on_one_section_holds_that_section_only():
    # Laws 2018, ch. 338, secs. 60 and 61
    eff, rows = _parse(
        [_amend("1", "5-111"), _amend("26", "42-2003")]
        + [
            "Sec. 60. Conditional enactment\n\nSection 42-2003, Arizona Revised Statutes, as amended by Laws 2017, chapter 96, "
            "section 1, chapter 139, section 4, chapter 258, section 43 and chapter 340, section 2 and this act, is effective "
            "from and after December 31, 2018 only if Laws 2017, chapter 139, the subject of referendum petition R-02-2018, is "
            "approved by a vote of the people at the next general election or fails to be referred to the voters at the next "
            "general election.",
            "Sec. 61. Effective date\n\nB. The remainder of this act is effective from and after December 31, 2018.",
        ],
        dt.date(2018, 8, 3),
    )
    assert eff.kind == "general"
    got = _dates(rows)
    assert got["26"] == ("conditional", None)
    assert got["1"] == ("stated", dt.date(2019, 1, 1))


def test_sections_to_a_number_inclusive():
    # Laws 1970, ch. 125, sec. 12
    _, rows = _parse(
        [_amend("7", "5-309"), _amend("10", "5-312")]
        + [
            "Sec. 12. EFFECTIVE DATE\n\nSections 1 to 9, inclusive, of this act shall become effective on January 1, 1971. "
            "Section 10 shall become effective on July 1, 1971."
        ],
        dt.date(1970, 8, 11),
    )
    got = _dates(rows)
    assert got["7"] == ("stated", dt.date(1971, 1, 1))


def test_statutes_as_added_by_an_act_section_date_only_those_statutes():
    # Laws 1991, ch. 229, sec. 17
    _, rows = _parse(
        [
            "Sec. 7. Title 13, Arizona Revised Statutes, is amended by adding chapter 40, sections 13-4401 through 13-4437, "
            "to read:\n\n13-4401. Text\n\n13-4421. Text\n\n13-4436. Text",
            "Sec. 17. Delayed effective date\n\nC. Sections 13-4401 through 13-4435 and section 13-4437, Arizona Revised "
            "Statutes, as added by section 7 of this act, are effective from and after December 31, 1991.\n\nD. Section "
            "13-4436, Arizona Revised Statutes, as added by section 7 of this act, is effective from and after June 30, 1992.",
        ],
        dt.date(1991, 9, 21),
    )
    got = {c.section: (c.eff_kind, c.eff_date) for c in rows["7"]}
    assert got["13-4421"] == ("stated", dt.date(1992, 1, 1))
    assert got["13-4436"] == ("stated", dt.date(1992, 7, 1))
