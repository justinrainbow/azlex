"""An added range the OCR misread, or wrote with a decimal end, read from the unit's own section headings inside it;
lead-ins the OCR broke (a running page head inside the sentence, "adding." before "article 3", a number split at its
hyphen or point) read as the sentence they are. The lead-ins and headings are the OCR's, cut to their lines."""

from dataclasses import replace
from pathlib import Path

import pytest

from azlex_tools.session_laws import acts


def _unit(text: str, number: str = "1") -> acts.Unit:
    return acts.classify_unit(acts.Unit(number=number, text=text))


def _adds(text: str, number: str = "1") -> list[str]:
    return [c.section for c in acts.parse_unit_changes(_unit(text, number)) if c.action == "add" and c.section]


def _body(*heads: str) -> str:
    return "".join(f"{h}\nText of the section.\n" for h in heads)


# Laws 1959, ch. 113, sec. 1: "45-2871" printed (or read) for 45-2371, the twenty headings between read
CH113 = (
    "Section 1. Title 45, chapter 10, Arizona Revised Statutes, is amended by adding article 5, sections 45-2351 to "
    "45-2871, inclusive, to read:\n\nARTICLE 5. SPECIAL FLOOD-CONTROL DISTRICTS 45-2351. DEFINITIONS\nText.\n"
    + _body(*(f"45-{n}. HEADING OF THE SECTION" for n in range(2352, 2372)))
)


def test_a_misread_range_end_is_read_from_the_headings_inside_it():
    assert _adds(CH113) == [f"45-{n}" for n in range(2351, 2372)]


def test_the_range_adds_carry_the_basis_the_rereads_stand_in_for():
    got = [c for c in acts.parse_unit_changes(_unit(CH113)) if c.action == "add"]
    assert got and all(acts._RANGE_HEADINGS in (c.basis or "") for c in got)


# Laws 1956, ch. 93, sec. 2: "24-901 through 94-917"; five headings unreadable (905-907, 915, 916) stay out
CH93 = (
    "Sec. 2. Chapter 7, title 24, Arizona Revised Statutes, is amended by adding a new article 1, sections 24-901 "
    "through 94-917, to read:\n\nARTICLE 1. COMMERCIAL AND CUSTOMER-FORMULA FEEDS\n"
    + _body(
        "94-901. DEFINITIONS.",
        "24-902. STATE CHEMIST AS ADMINISTRATOR",
        "24-903. ENFORCEMENT AND ADMINISTRATIVE POWERS",
        "24-904. ADVISORY COMMITTEE; MEMBERSHIP",
        "24-908. COMMERCIAL FEED FUND.",
        "24-911. REGISTRATION.",
        "94-912. LABELING.",
        "24-913. ADULTERATION.",
        "94-915. DETAINED COMMERCIAL FEEDS",
        "24-917. VIOLATIONS; PENALTIES.",
    )
)


def test_a_number_with_no_readable_heading_stays_out_and_the_misread_end_goes():
    got = _adds(CH93, "2")
    assert got == ["24-901", "24-902", "24-903", "24-904", "24-908", "24-911", "24-913", "24-917"]
    assert "94-917" not in got and "24-905" not in got


def test_one_heading_inside_a_range_is_not_enough():
    text = (
        "Section 1. Title 45, chapter 10, Arizona Revised Statutes, is amended by adding sections 45-2351 to 45-2871, "
        "inclusive, to read:\n\n" + _body("45-2352. ONE HEADING")
    )
    assert _adds(text) == ["45-2871"]


def test_headings_of_another_title_are_not_taken():
    text = (
        "Section 1. Title 45, chapter 10, Arizona Revised Statutes, is amended by adding sections 45-2351 to 45-2871, "
        "inclusive, to read:\n\n" + _body("46-2352. ONE", "46-2353. TWO", "46-2354. THREE")
    )
    assert _adds(text) == ["45-2871"]


# Laws 1992, ch. 142, sec. 4: "28-1323.02 through 28-1823.05"
def test_a_decimal_range_with_a_misread_end():
    text = (
        "Sec. 4. Title 28, chapter 8, article 1, Arizona Revised Statutes, is amended by adding sections 28-1323.02 "
        "through 28-1823.05, to read:\n\n"
        + _body(
            "§ 28-1323.02. Enforcement powers",
            "§ 28-1323.03. Unlicensed dealer",
            "§ 28-1323.04. Licensed or",
            "§ 28-1323.05. Licensed dealer",
        )
    )
    assert _adds(text, "4") == ["28-1323.02", "28-1323.03", "28-1323.04", "28-1323.05"]


# Laws 1970, ch. 164, sec. 15: a decimal end, split at its point, and the page head after the colon
def test_a_decimal_range_end_split_at_its_point():
    text = (
        "Sec. 15. Title 36, chapter 6, article 8 is amended by adding new sections 36-784 to 36-784. 04, inclusive, to "
        "read: CH - 164 LAWS OF ARIZONA 743\n\n"
        + _body(
            "36-784. CONDITIONAL PERMIT; STANDARDS",
            "36-784.01. PETITION FOR CONDITIONAL PERMIT",
            "36-784.02. DECISIONS ON PETITIONS",
            "36-784.03. TERM OF CONDITIONAL PERMIT",
            "36-784.04. SUSPENSION AND REVOCATION",
        )
    )
    assert _adds(text, "15") == ["36-784", "36-784.01", "36-784.02", "36-784.03", "36-784.04"]


# Laws 1962, ch. 102, sec. 10: "27- 531 to 27- 540" and "article 1. 1"
def test_a_range_split_at_its_hyphens_expands():
    text = (
        "Sec.10. Title 27, chapter 4, Arizona Revised Statutes is amended by adding article 1. 1, sections 27- 531 to "
        "27- 540, inclusive, to read:\n\nARTICLE 1.1. FIELDWIDE UNITIZATION CH - 102 LAWS OF ARIZONA 235\n"
        + _body("27-5381. INTEGRATION OF INTERESTS", "27-540. SEVERABILITY")
    )
    assert _adds(text, "10") == [f"27-{n}" for n in range(531, 541)]


# Laws 1974, ch. 158, sec. 1: the page's running head inside the lead-in
def test_a_running_head_inside_the_lead_in():
    text = (
        "Section 1. Title 36, chapter 14, Arizona Revised Statutes, is amended 746 CH-158 LAWS OF ARIZONA by adding "
        "article 3, sections 36-1771 through 36-1780, to read:\n\nARTICLE 3. ANNUAL EMISSIONS INSPECTION\n"
        + _body("36-1771. Definitions IN THIS ARTICLE", "36-1780. Penalties")
    )
    assert _adds(text) == [f"36-{n}" for n in range(1771, 1781)]


# Laws 1976, ch. 104, sec. 6: "adding. article 3"
def test_adding_with_a_stray_period():
    text = (
        "Sec. 6. Title 41, chapter 8, Arizona Revised Statutes, is amended by adding. article 3, to read: .\n\n"
        "ARTICLE 3. DEPARTMENT OF LIBRARY, ARCHIVES AND-PUBLIC RECORDS 41-1331. Divisions of department\nText.\n"
        + _body("41-1332. Board of library, archives and public records;", "41-1343, Access to public records")
    )
    assert {"41-1331", "41-1332", "41-1343"} <= set(_adds(text, "6"))


# Laws 1981, ch. 320, sec. 3: headings with a long dash
def test_headings_with_a_long_dash():
    text = (
        "Sec. 3. Title 36, chapter 4, Arizona Revised Statutes, is amended by adding article 1, to read:\n\n"
        "++ARTICLE 7. NURSING CARE INSTITUTIONS; REQUIREMENTS FOR SERVICES DELIVERY++\n"
        + _body(
            "§ 36—447. Definitions ++In this article",
            "§ 36—447.01. Nursing care institutions; general",
            "§ 36-447.09. Required records",
            "§ 36—447.18. Nursing home technical assistance",
        )
    )
    assert _adds(text, "3") == ["36-447", "36-447.01", "36-447.09", "36-447.18"]


# Laws 1944, ch. 30, sec. 2: a 1939 Code lead-in keeps the reading it had
def test_the_1939_code_lead_in_is_not_cleaned():
    text = (
        "Sec. 2. Article 7, chapter 12, Arizona Code of 1939, is amended by adding. section 12-70la, to read:\n\n"
        "12-70la. SALARIES OF ADMINISTRATIVE OFFICERS. Administrative officers of the state shall receive"
    )
    assert _adds(text, "2") == []


def test_the_two_readers_stand_in_for_a_range_read_by_headings(tmp_path: Path, monkeypatch):
    unit = acts.Unit(number="2", text=CH93, pages=[215, 216])
    acts.classify_unit(unit)
    parsed = replace(acts.parse_act("", [unit], None), changes=acts.parse_unit_changes(unit))
    read = [acts.Change("2", "add", section=f"24-{n}", basis="read by two") for n in range(901, 918)]
    monkeypatch.setattr(acts, "reread_changes", lambda u, node, root=None: read)
    got = acts.with_rereads(parsed, "252942", root=tmp_path)
    assert sorted(c.section for c in got.changes if c.section) == [f"24-{n}" for n in range(901, 918)]


# Laws 1964, ch. 111, sec. 1: a heading with a point number wider than the range's end is a misread
def test_a_point_number_wider_than_the_end_is_not_taken():
    text = (
        "Section 1. Title 3, chapter 2, Arizona Revised Statutes, is amended by adding article 6.1, sections 3-391 to "
        "3-391.12, inclusive, to read:\n\nARTICLE 6.1. REGULATING USE OF INSECTICIDES BY GROWERS\n"
        + _body("3-391. DEFINITIONS", "3-391.01. ONE", "3-391.083. MISREAD", "3-391.12. TWELVE")
    )
    assert _adds(text) == ["3-391", "3-391.01", "3-391.12"]


# a trailing letter in an A.R.S. number is a misread; the letter inside the number (UCC article 4A) is not
def test_a_trailing_letter_is_read_at_low_confidence():
    text = (
        "Sec. 6. Title 41, chapter 8, Arizona Revised Statutes, is amended by adding article 3, to read:\n\n"
        "ARTICLE 3. DEPARTMENT OF LIBRARY 41-1331. Divisions\nText.\n" + _body("41-1332. Board", "41-133B. Arizona history")
    )
    got = {c.section: c.confidence for c in acts.parse_unit_changes(_unit(text, "6")) if c.action == "add"}
    assert got["41-133B"] == "low" and got["41-1332"] == "high"


def test_the_letter_inside_a_number_is_untouched():
    text = "Section 1. Title 47, Arizona Revised Statutes, is amended by adding section 47-4A101, to read:\n\n47-4A101. Short title\nText."
    assert [(c.section, c.confidence) for c in acts.parse_unit_changes(_unit(text)) if c.action == "add"] == [
        ("47-4A101", "high")
    ]


# the article or chapter scope: "adding article 4, section 15-851" (Laws 1967, ch. 117, sec. 2)
def test_an_article_added_with_its_sections_is_their_scope():
    text = (
        "Sec. 2. Title 15, chapter 8, Arizona Revised Statutes, is amended by adding article 4, section 15-851, to "
        "read:\n\nARTICLE 4. TEACHERS' INSURANCE\n15-851. Group insurance\nText."
    )
    got = [
        (c.action, c.section, c.scope_title, c.scope_chapter, c.scope_article) for c in acts.parse_unit_changes(_unit(text, "2"))
    ]
    assert ("add_article", None, "15", "8", "4") in got
    assert ("add", "15-851", "15", "8", "4") in got


def test_a_chapter_added_with_its_articles_and_sections_is_their_scope():
    text = (
        "Sec. 2. Title 32, Arizona Revised Statutes, is amended by adding a new chapter 5, articles 1, 2, and 3, "
        "sections 32-501 to 32-506, inclusive, to read:\n\nCHAPTER 5. BARBERS\n32-501. Definitions\nText."
    )
    got = [(c.action, c.section, c.scope_title, c.scope_chapter) for c in acts.parse_unit_changes(_unit(text, "2"))]
    assert ("add_chapter", None, "32", "5") in got
    assert ("add", "32-503", "32", "5") in got


# Laws 1958, ch. 101, sec. 2: "Title 82" over adds of title 32 (review row 1469) gives no chapter row of title 82
def test_no_scope_row_where_the_sections_are_of_another_title():
    text = (
        "Sec. 2. Title 82, Arizona Revised Statutes, is amended by adding a new chapter 5, articles 1, 2, and 3, "
        "sections 32-501 to 32-506, inclusive, to read:\n\nCHAPTER 5. BARBERS\n32-501. Definitions\nText."
    )
    got = acts.parse_unit_changes(_unit(text, "2"))
    assert not [c for c in got if c.action == "add_chapter"]
    assert {c.scope_chapter for c in got if c.action == "add"} == {None}


# A2: the chapter or article a lead-in with no section list adds is where its headings' sections go
def test_a_chapter_and_its_article_added_place_the_headings():
    # Laws 1971, ch. 50, sec. 2: "adding chapter 13, article 1" (not an article 13)
    text = (
        "Sec. 2. Title 45, Arizona Revised Statutes, is amended by add-ing chapter 13, article 1, to read:\n\n"
        "CHAPTER 13 MULTI-COUNTY WATER CONSERVATION DISTRICTS ARTICLE 1. GENERAL PROVISIONS\n"
        + _body("45-2601. Definitions", "45-2602. Formation")
    )
    got = [(c.action, c.section, c.scope_chapter, c.scope_article) for c in acts.parse_unit_changes(_unit(text, "2"))]
    assert ("add_chapter", None, "13", None) in got and ("add_article", None, "13", "1") in got
    assert ("add", "45-2601", "13", "1") in got and ("add", "45-2602", "13", "1") in got
    assert not [g for g in got if g[0] == "add_article" and g[3] == "13"]


def test_an_article_added_to_the_scopes_chapter_places_the_headings():
    text = (
        "Sec. 6. Title 41, chapter 8, Arizona Revised Statutes, is amended by adding article 3, to read:\n\n"
        "ARTICLE 3. DEPARTMENT OF LIBRARY 41-1331. Divisions\nText.\n" + _body("41-1332. Board")
    )
    got = {(c.section, c.scope_chapter, c.scope_article) for c in acts.parse_unit_changes(_unit(text, "6")) if c.action == "add"}
    assert got == {("41-1331", "8", "3"), ("41-1332", "8", "3")}


def test_a_list_of_chapters_places_no_heading():
    text = (
        "Sec. 1. Title 42, Arizona Revised Statutes, is amended by adding chapters 11 and 12, to read:\n\n"
        "CHAPTER 11 ONE\n" + _body("42-1101. One", "42-1201. Two")
    )
    got = {c.scope_chapter for c in acts.parse_unit_changes(_unit(text)) if c.action == "add"}
    assert got == {None}


def test_a_caption_against_the_lead_in_places_nothing():
    # Laws 1981, ch. 320, sec. 3: "adding article 1" over "ARTICLE 7. NURSING CARE INSTITUTIONS" (review row 1470)
    text = (
        "Sec. 3. Title 36, chapter 4, Arizona Revised Statutes, is amended by adding article 1, to read:\n\n"
        "++ARTICLE 7. NURSING CARE INSTITUTIONS; REQUIREMENTS FOR SERVICES DELIVERY++\n"
        + _body("§ 36-447. Definitions", "§ 36-447.01. Nursing care institutions")
    )
    got = {(c.section, c.scope_chapter, c.scope_article) for c in acts.parse_unit_changes(_unit(text, "3")) if c.action == "add"}
    assert got == {("36-447", "4", None), ("36-447.01", "4", None)}


def test_a_numbered_list_of_chapters_and_articles_repealed():
    # Laws 1998, ch. 178, sec. 18
    text = (
        "Sec. 18. Delayed repeal\n\nThe following are repealed from and after October 31, 1998:\n\n"
        "1. Title 36, chapter 4, article 8, Arizona Revised Statutes.\n\n2. Title 36, chapter 10, Arizona Revised Statutes.\n"
    )
    got = {
        (c.action, c.section, c.scope_title, c.scope_chapter, c.scope_article) for c in acts.parse_unit_changes(_unit(text, "18"))
    }
    assert got == {("repeal", None, "36", "4", "8"), ("repeal", None, "36", "10", None)}


def test_a_capitals_heading_on_the_article_captions_line():
    # Laws 1971, ch. 76, sec. 1: "ARTICLE 1. GENERAL PROVISIONS 36-899, DEFINITIONS"
    text = (
        "Sec. 1. Title 36, Arizona Revised Statutes, is amended by adding chapter 7.2, articles 1 and 2, to read:\n\n"
        "CHAPTER 7.2 CHILD HEARING EVALUATION SERVICES\n\nARTICLE 1. GENERAL PROVISIONS 36-899, DEFINITIONS\n\n"
        "IN THIS CHAPTER, UNLESS THE CONTEXT OTHERWISE REQUIRES:\n\n36-899.01. POWERS AND DUTIES\n\nTEXT.\n"
        "ARTICLE 10. EXCEPT AS PROVIDED IN SECTION 41-1092.08, SUBSECTION H, A DECISION\n"
    )
    got = {c.section for c in acts.parse_unit_changes(_unit(text)) if c.action == "add"}
    assert "36-899" in got and "41-1092.08" not in got


def _heads_of(text):
    return {c.section for c in acts.parse_unit_changes(_unit(text)) if c.action == "add"}


def test_a_heading_with_a_doubled_period():
    # Laws 1976, ch. 17, sec. 1
    text = (
        "Sec. 1. Title 8, chapter 2, Arizona Revised Statutes, is amended by adding article 13, to read:\n\n"
        "ARTICLE 13. INTERSTATE COMPACT\n\n8-548. Compact\nText.\n\n8-548.01. . Financial responsibility\nText.\n\n"
        "8-548.03.. Supplementary agreements\nText.\n"
    )
    assert {"8-548", "8-548.01", "8-548.03"} <= _heads_of(text)


def test_a_heading_after_a_stray_dash():
    # Laws 1962, ch. 138, sec. 2
    text = (
        "Sec. 2. Title 38, chapter 3, Arizona Revised Statutes, is amended by adding article 3.1, to read:\n\n"
        "ARTICLE 3.1. PUBLIC MEETINGS\n\n38-431.01. Meetings shall be public\nText.\n\n"
        "-38-431.02. NONAPPLICABILITY TO EXECUTIVE SESSIONS\n\nA. Text.\n"
    )
    assert {"38-431.01", "38-431.02"} <= _heads_of(text)


def test_a_bracket_for_the_titles_leading_one():
    # Laws 1979, ch. 209, sec. 3: "§ (6-1017." is 16-1017
    text = (
        "Sec. 3. Title 16, Arizona Revised Statutes, is amended by adding chapter 7, to read:\n\n"
        "§ 16-1016. Unlawful acts\nText.\n\n§ (6-1017. Unlawful acts by voters\nText.\n\n§ 16-1018. Other acts\nText.\n"
    )
    got = _heads_of(text)
    assert "16-1017" in got and "6-1017" not in got


def test_a_dash_doubled_in_a_heading():
    # Laws 1981, ch. 320, sec. 3: "§ 36—-447.06."
    text = (
        "Sec. 3. Title 36, chapter 4, Arizona Revised Statutes, is amended by adding article 7, to read:\n\n"
        "ARTICLE 7. NURSING CARE\n\n§ 36-447.05. Rules\nText.\n\n§ 36—-447.06. Delivery of basic nursing services\nText.\n"
    )
    assert "36-447.06" in _heads_of(text)


def test_a_heading_with_a_comma_in_capitals():
    # Laws 1959, ch. 113, sec. 1: "45-2354, PRELIMINARY RESOLUTION AND NOTICE" between headings read with periods
    text = (
        "Sec. 1. Title 45, Arizona Revised Statutes, is amended by adding chapter 10, to read:\n\n"
        "45-2353. Formation\nText.\n\n45-2354, PRELIMINARY RESOLUTION AND NOTICE\n\nA. The board.\n\n45-2355. Hearing\nText.\n"
    )
    assert "45-2354" in _heads_of(text)


def test_numbered_repeals_each_in_its_own_sentence():
    # Laws 1984, ch. 251, sec. 28
    text = (
        "Sec. 28. Repea\n\n1. Sections 41-729 through 41-731, Arizona Revised Statutes, are repealed.\n\n"
        "2. Title 41, chapter 4, article 8, Arizona Revised Statutes, is repealed.\n\n"
        "3. Title 41, chapter 6.1, Arizona Revised Statutes, is repealed.\n"
    )
    got = {
        (c.scope_title, c.scope_chapter, c.scope_article)
        for c in acts.parse_unit_changes(_unit(text, "28"))
        if c.action == "repeal" and not c.section
    }
    assert got == {("41", "4", "8"), ("41", "6.1", None)}
    # the act's reading (the unit's and its numbered clauses' together) holds each once
    held = [
        (c.scope_title, c.scope_chapter, c.scope_article)
        for c in acts.parse_act("", [_unit(text, "28")], None).changes
        if c.action == "repeal" and not c.section
    ]
    assert len(held) == len(set(held)) and set(held) == got


def test_a_bracket_is_no_leading_one_under_another_title():
    text = (
        "Sec. 3. Title 26, Arizona Revised Statutes, is amended by adding chapter 7, to read:\n\n"
        "§ 26-1016. Unlawful acts\nText.\n\n§ (6-1017. Unlawful acts by voters\nText.\n\n§ 26-1018. Other acts\nText.\n"
    )
    assert "16-1017" not in _heads_of(text)


def test_a_heading_without_its_period():
    # Laws 1973, ch. 116, sec. 2 (on its own line) and Laws 1973, ch. 157, sec. 61 (run on into the capitals body)
    text = (
        "Sec. 2. Title 6, chapter 3, Arizona Revised Statutes, is amended by adding article 5, to read:\n\n"
        "ARTICLE 5. RECEIVERS\n\n6-395.01. Definitions\nTEXT.\n\n6-395.02 Federal deposit insurance corporation as receiver\n\n"
        "TEXT.\n\n6-395.03 State neckwear THE BOLA TIE SHALL BE WORN.\n\n6-395.04. Powers\nTEXT.\n"
    )
    got = {c.section: c for c in acts.parse_unit_changes(_unit(text, "2")) if c.action == "add"}
    assert {"6-395.02", "6-395.03"} <= set(got)
    assert acts.BARE_HEADING in (got["6-395.02"].basis or "")


def test_a_heading_without_its_period_must_fit_the_headings_around_it():
    # a citation alone on a line between headings out of order is no heading
    text = (
        "Sec. 2. Title 6, chapter 3, Arizona Revised Statutes, is amended by adding article 5, to read:\n\n"
        "ARTICLE 5. RECEIVERS\n\n6-395.01. Definitions\nTEXT.\n\n6-101 Banking definitions apply\n\nTEXT.\n\n6-395.04. Powers\nTEXT.\n"
    )
    assert "6-101" not in _heads_of(text)


@pytest.mark.parametrize(
    "lead, head",
    [
        # Laws 1997, ch. 210, sec. 18: the number split at a space, read as no section and once as chapter 4, article 2
        (
            "Sec. 18. Title 36, chapter 4, article 2, Arizona Revised Statutes, is amended by adding section 36-43 1.02, to read:",
            "36-431.02. Licensure",
        ),
        # Laws 1981, ch. 191, sec. 5: "138-1604" for 13-1604 in a chapter's lead-in
        (
            "Sec. 5. Title 13, chapter 16, Arizona Revised Statutes, is amended by adding section 138-1604, to read:",
            "§ 13-1604. Aggravated criminal damage",
        ),
        # Laws 1997, ch. 138, sec. 13: the word itself misread
        (
            'Sec. 13. Title 28, chapter 10, article 5, Arizona Revised Statutes, is amended by adding\n\n".. -gection 28-4459, to read:',
            "28-4459. Fees",
        ),
    ],
)
def test_a_lead_in_adding_one_misread_section_adds_no_chapter_or_article(lead: str, head: str):
    changes = acts.parse_unit_changes(_unit(f"{lead}\n{head}\nText of the section.\n", lead.split(".")[1].strip()))
    assert [c.action for c in changes if c.action in ("add_chapter", "add_article")] == []


def test_a_lead_in_adding_one_misread_section_with_no_heading_read_keeps_its_scope_row():
    # Laws 1977, ch. 166, sec. 18: the heading runs on from the lead-in's line, so no heading is read; the scope row is
    # what review row 211 corrects to "add 23-791"
    lead = "Sec. 18. Title 23, chapter 4, article 6, Arizona Revised Statutes, is amended by adding section 23<791, to read: 23-791. Mages paid to an individual receiving retirement"
    changes = acts.parse_unit_changes(_unit(f"{lead}\n\nWAGES PAID BY A BASE-PERIOD EMPLOYER.\n", "18"))
    assert [c.action for c in changes] == ["add_chapter"]
