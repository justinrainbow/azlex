import datetime as dt
from pathlib import Path

import pytest

from azlex_tools.session_laws import acts

FIX = Path(__file__).parent / "fixtures" / "acts"
GED_2023 = dt.date(2023, 10, 30)
GED_1989 = dt.date(1989, 7, 25)


def changes(act, action=None):
    rows = [c for c in act.changes if (action is None or c.action == action) and c.target_kind != "session_law"]
    return [(c.act_section, c.section, c.new_number) for c in rows]


def test_repair_citation_and_dates():
    assert (
        acts.repair_citation("Anzona Revised Statutes, 1s amended by adding section | 1-269.27")
        == "Arizona Revised Statutes, is amended by adding section 11-269.27"
    )
    assert acts.repair_citation("Section | 6-550, Arizona") == "Section 16-550, Arizona"
    assert acts.repair_citation("Section 32-1923.0|, Anzona") == "Section 32-1923.01, Arizona"
    assert acts.repair_citation("Sections 15-1 23. 45 and 42-1 1057") == "Sections 15-123.45 and 42-11057"
    assert acts.repair_citation("Section 5~107.03, Arizona") == "Section 5-107.03, Arizona"
    assert acts.parse_date("Approved by the Governor March 30), 2023.") == dt.date(2023, 3, 30)
    assert acts.parse_date("May I, 2023") == dt.date(2023, 5, 1)
    assert acts.parse_date("from and after December 31, 2027.") == dt.date(2027, 12, 31)
    assert acts.sections_in("sections 41-511.25 and 41-511.26, and 47-2A101") == ["41-511.25", "41-511.26", "47-2A101"]


def test_2023_chapter_1_adds_sections_with_ocr_repair():
    act = acts.parse_act_dir(FIX / "2023" / "chapter-1", GED_2023)
    assert (act.heading.bill, act.heading.bill_raw) == ("SB1103", "S. B. 1103")
    assert act.heading.title_text.startswith("AMENDING TITLE 9, CHAPTER 4, ARTICLE 8")
    assert act.heading.enacting_clause
    adds = [c for c in act.changes if c.action == "add"]
    assert [(c.act_section, c.section, c.scope_title, c.scope_chapter, c.scope_article) for c in adds] == [
        ("1", "9-500.49", "9", "4", "8"),
        ("2", "11-269.27", "11", "2", "4"),
    ]
    assert all(c.confidence == "high" for c in adds)
    assert [c for c in act.changes if c.action == "mention"] == []  # title citations all matched
    assert (act.effective.kind, act.effective.date, act.effective.uncertain) == ("general", GED_2023, False)
    assert act.signed == dt.date(2023, 3, 3)
    assert act.units_classified == act.units_total == 2


def test_2023_chapter_102_emergency_and_retroactivity():
    act = acts.parse_act_dir(FIX / "2023" / "chapter-102", GED_2023)
    assert changes(act, "amend") == [("1", "38-843", None)]
    assert [u.kind for u in act.units] == ["amendment", "retroactivity", "emergency"]
    assert act.signed == dt.date(2023, 5, 1)
    assert (act.effective.kind, act.effective.date, act.effective.uncertain) == ("emergency", dt.date(2023, 5, 1), False)
    assert act.effective.applies_from == dt.date(2023, 7, 1)  # "retroactively to from and after June 30, 2023"


def test_2023_chapter_123_delayed_repeal_is_a_per_change_date():
    act = acts.parse_act_dir(FIX / "2023" / "chapter-123", GED_2023)
    assert [u.kind for u in act.units] == ["amendment", "other", "delayed_repeal"]
    assert act.units[1].heading == "Initial terms of members"
    assert changes(act, "add") == [("1", "14-1110", None)]
    rep = [c for c in act.changes if c.action == "repeal"]
    assert [(c.section, c.eff_kind, c.eff_date, c.basis) for c in rep] == [
        ("14-1110", "stated", dt.date(2028, 1, 1), "as added by this act")  # "repealed from and after December 31, 2027"
    ]
    assert act.effective.kind == "general" and act.signed == dt.date(2023, 5, 8)


def test_2023_chapter_130_blended_versions_and_effective_date_overrides():
    act = acts.parse_act_dir(FIX / "2023" / "chapter-130", GED_2023)
    assert act.units_classified == act.units_total == 24
    assert act.units[0].kind == "purpose"
    amend = {c.act_section: c for c in act.changes if c.action == "amend"}
    assert amend["2"].section == "6-977" and amend["2"].basis == "as added by Laws 1994, chapter 302, section 2"
    assert amend["15"].section == "28-7006"  # "Sec. 15," with an OCR comma
    assert amend["4"].section == "13-4517" and amend["4"].basis == "as amended by Laws 2022, chapter 158, section 1"
    repeal = {c.act_section: c for c in act.changes if c.action == "repeal"}
    assert repeal["5"].section == "13-4517" and repeal["14"].section == "16-550" and repeal["18"].section == "32-1923.01"
    assert repeal["22"].section == "36-2604"
    # "Sections 4, 5, 13, 14. 19 and 20 of this act are effective from and after December 31, 2023."
    for n in ("4", "5", "13", "14", "19", "20"):
        c = amend.get(n) or repeal[n]
        assert (c.eff_kind, c.eff_date, c.eff_uncertain) == ("stated", dt.date(2024, 1, 1), False), n
    # "A. Sections 11 and 12 of this act apply retroactively to from and after June 30, 2022.
    #  B. Sections 2, 3, 6, 15 and 16 of this act apply retroactively to from and after September 23, 2022."
    assert (amend["11"].eff_kind, amend["11"].eff_date) == ("retroactive", dt.date(2022, 7, 1))
    assert (amend["2"].eff_kind, amend["2"].eff_date) == ("retroactive", dt.date(2022, 9, 24))
    assert amend["6"].eff_kind == "retroactive"
    assert act.effective.kind == "general" and act.effective.date == GED_2023
    assert act.signed == dt.date(2023, 5, 11)


def test_2023_chapter_14_applicability_does_not_set_dates():
    act = acts.parse_act_dir(FIX / "2023" / "chapter-14", GED_2023)
    assert act.units[-1].kind == "applicability"
    secs = [c.section for c in act.changes if c.action == "amend"]
    assert secs[:3] == ["42-5009", "42-11104", "42-11109"] and len(secs) == 11
    assert all(c.eff_kind is None for c in act.changes)
    assert act.effective == acts.ActEffective("general", GED_2023, None, False, None)
    assert act.signed == dt.date(2023, 3, 30)


def test_2023_chapter_191_conditional_enactment_scoped_to_one_section():
    act = acts.parse_act_dir(FIX / "2023" / "chapter-191", GED_2023)
    assert changes(act, "add") == [("1", "23-934", None)]
    bill_target = [c for c in act.changes if c.act_section == "2"]
    assert bill_target[0].action == "mention" and bill_target[0].target_kind == "bill"
    assert (bill_target[0].eff_kind, bill_target[0].eff_uncertain) == ("conditional", True)
    assert act.effective.kind == "general"  # the condition applies to section 2 only


def test_2023_chapter_199_renumber_pairs():
    act = acts.parse_act_dir(FIX / "2023" / "chapter-199", GED_2023)
    assert changes(act, "renumber") == [("2", "41-511.25", "41-518"), ("2", "41-511.26", "41-518.01")]
    assert changes(act, "add") == [("3", "41-511.25", None), ("4", "41-610.02", None)]
    rep = [c for c in act.changes if c.action == "repeal"]
    assert (rep[0].section, rep[0].eff_date) == ("41-610.02", dt.date(2028, 1, 1))
    heading = act.units[-1].heading
    assert act.units[-1].kind == "other" and heading is not None and heading.startswith("Appropriation")


def test_1989_chapter_2_scope_repeal_session_law_target_and_emergency():
    act = acts.parse_act_dir(FIX / "1989" / "chapter-2", GED_1989)
    assert act.heading.bill == "HB2167"
    assert changes(act, "amend") == [("1", "16-411", None), ("2", "16-413", None), ("3", "16-1121", None), ("6", "16-1123", None)]
    assert [
        (c.act_section, c.action, c.target_year, c.target_chapter, c.target_section)
        for c in act.changes
        if c.target_kind == "session_law"
    ] == [("7", "amend", 1986, "326", "2")]
    rep = [c for c in act.changes if c.action == "repeal"]
    scope = [c for c in rep if c.section is None]
    assert [(c.scope_title, c.scope_chapter, c.scope_article, c.eff_date) for c in scope] == [
        ("16", "8", "2", dt.date(1991, 7, 1))  # "repealed from and after June 30, 1991"
    ]
    assert [c.section for c in rep if c.section] == ["16-1122"]
    assert changes(act, "add") == [("5", "16-1122", None)]
    sl = [c for c in act.changes if c.target_kind == "session_law"]
    assert sl and sl[0].act_section == "7" and sl[0].action == "amend"
    assert act.signed == dt.date(1989, 3, 20)
    assert (act.effective.kind, act.effective.date) == ("emergency", dt.date(1989, 3, 20))


def test_1989_chapter_1_conditional_act_is_uncertain():
    act = acts.parse_act_dir(FIX / "1989" / "chapter-1", GED_1989)
    assert (act.heading.bill, act.heading.bill_raw) == ("SB1097", "SENATE BILL 1097")
    assert [u.kind for u in act.units] == ["purpose", "other", "conditional"]  # "Legislative intent"
    assert (act.effective.kind, act.effective.date, act.effective.uncertain) == ("conditional", None, True)
    assert act.signed == dt.date(1989, 2, 13)
    assert act.changes == []


def test_1954_chapter_1_amends_a_session_law():
    act = acts.parse_act_dir(FIX / "1954" / "chapter-1", None)
    assert (act.heading.bill, act.heading.bill_raw) == ("SB11", "(Senate Bill No. 11)")
    assert [u.kind for u in act.units] == ["amendment", "emergency"]
    assert [(c.action, c.target_kind, c.target_year, c.target_chapter, c.target_section) for c in act.changes] == [
        ("amend", "session_law", 1953, "101", "1")
    ]
    assert act.signed == dt.date(1954, 2, 4)
    assert (act.effective.kind, act.effective.date) == ("emergency", dt.date(1954, 2, 4))


@pytest.mark.parametrize("year", ["2023", "1989", "1954"])
def test_fixture_recall_is_complete(year):
    for d in sorted((FIX / year).iterdir()):
        act = acts.parse_act_dir(d)
        assert act.units_classified == act.units_total, (d, [u.text[:60] for u in act.units if u.kind == "unclassified"])


def test_operative_sentence_ocr_variants():
    for line in [
        "Section 41-541, Arizona Revised Statutes, jis amended to read:",
        "Section 41-2702, Arizona Revised Statutes, is amended tc read:",
        "Section 45-156, Arizona Revised Statutes, {s amended to read:",
        "Section 3-1013, Arizona Ravised Statutes, fis anended to read:",
    ]:
        pass
    u = acts.Unit(
        number="2",
        text="Sec. 2. Title 41, chapter 4.1, article 4, Arizona Revised Statutes, is amended hy adding section 41-847, to read:\n\n41-847. Commission",
    )
    acts.classify_unit(u)
    assert [(c.action, c.section) for c in acts.parse_unit_changes(u)] == [("add", "41-847")]
    for line in [
        "Section 41-541, Arizona Revised Statutes, jis amended to read:",
        "Section 41-2702, Arizona Revised Statutes, is amended tc read:",
        "Section 45-156, Arizona Revised Statutes, {s amended to read:",
        "Section 3-1013, Arizona Ravised Statutes, fis anended to read:",
        "Section 28-108, Arizona Revised Statutes, is emended to read:",
        "Section 46-300.05, Arizona Revised Statutes, iS 's amended to read:",
        "Title 4, chapter 2, article 1, Arizona Revised Statutes, is _ amended by adding a new section 4-209.02, to read:",
    ]:
        u = acts.Unit(number="1", text="Sec. 1. " + line + "\n\n41-541. Heading\n\nA. Text.")
        acts.classify_unit(u)
        assert u.kind == "amendment", line
        ch = acts.parse_unit_changes(u)
        assert [c.action for c in ch] in (["amend"], ["add"]), (line, ch)
    assert acts.strip_unit_prefix("4 Sec. 2. Section 28-108, Arizona") == ("Section 28-108, Arizona", "2")
    assert acts.strip_unit_prefix("Section .1. Title 15") == ("Title 15", "1")


def test_units_starting_with_a_parenthesis_are_classified():
    u = acts.Unit(number="5", text='Section 5. (a) The term "trustee" as used in this Section means any person.')
    assert acts.classify_unit(u).kind == "other" and u.heading is None


def test_more_operative_variants_and_earlier_codes():
    cases = {
        "Title 36, Chapter 4, article 2, Arizona Revised Statutes, is amended by addi ng section 36-421.02, to read:": (
            "add",
            "36-421.02",
        ),
        "Title 41, chapter 21, article 1, Arizona Revised Statutes, is amended bv addina sections 41-2401.01 and 41-2401.02, to read:": (
            "add",
            "41-2401.01",
        ),
        "Sec. 18-139, Arizona Revised Statutes, is amended - to read:": ("amend", "18-139"),
        "Section 15-1466, Arizona. Revised Statutes, is amended to read:": ("amend", "15-1466"),
        "Section | ]-806.03, Arizona Revised Statutes, is amended to read:": ("amend", "11-806.03"),
        "Section 28+ 7105, Arizona Revised Statutes, as s added by Laws 11995, chapter 132, section 3, is amended to read:": (
            "amend",
            "28-7105",
        ),
        "Section 43-1011, Arizona Revised Statutes, is amended as provided by section 1, subsection A, paragraph 2 of this act to read:": (
            "amend",
            "43-1011",
        ),
    }
    for line, (action, section) in cases.items():
        u = acts.Unit(number="1", text="Sec. 1. " + line + "\n\n99-999. Heading\n\nA. Text.")
        acts.classify_unit(u)
        ch = acts.parse_unit_changes(u)
        assert ch and ch[0].action == action and ch[0].section == section, (line, ch)
    u = acts.Unit(number="1", text="Section 1. Section 40-115, Arizona Code of 1939, is amended to read:\n\n40-115. Text")
    acts.classify_unit(u)
    ch = acts.parse_unit_changes(u)
    assert [(c.action, c.section, c.target_kind) for c in ch] == [("amend", "40-115", "code1939")]
    u = acts.Unit(number="2", text="Sec. 2. Sections 50-902a and 50-902b, supplement to Arizona Code of 1939, are repealed.")
    acts.classify_unit(u)
    assert [(c.action, c.section) for c in acts.parse_unit_changes(u)] == [("repeal", "50-902a"), ("repeal", "50-902b")]
    u = acts.Unit(number="3", text="Sec. 3. Sec. 436, Revised Code of 1928, is amended to read:\n\n436. Text")
    acts.classify_unit(u)
    assert [(c.action, c.section, c.target_kind) for c in acts.parse_unit_changes(u)] == [("amend", "RC1928 436", "rc1928")]


def test_delayed_effective_date_naming_ars_sections():
    units = [
        acts.Unit(number="1", text="Section 1. Section 28-2003, Arizona Revised Statutes, is amended to read:\n\n28-2003. x"),
        acts.Unit(number="2", text="Sec. 2. Section 28-5801, Arizona Revised Statutes, is amended to read:\n\n28-5801. y"),
        acts.Unit(
            number="3",
            text="Sec. 3. Delayed effective date\n\nSections 28-2003 and 28-5801, Arizona Revised Statutes, as amended by this act, are effective from and after August 31, 2002.",
        ),
    ]
    act = acts.parse_act("CHAPTER 1\nH.B. 2001\nAN ACT\nBe it enacted:", units, dt.date(2001, 8, 9))
    assert act.units[2].kind == "effective_date"
    assert {(c.section, c.eff_kind, c.eff_date) for c in act.changes if c.action == "amend"} == {
        ("28-2003", "stated", dt.date(2002, 9, 1)),
        ("28-5801", "stated", dt.date(2002, 9, 1)),
    }
    assert act.effective.kind == "general"


def test_1977_recodification_forms():
    cases = {
        "Section 28-1586, Arizona Revised Statutes, is amended 2a to read:": ("amend", "28-1586", None),
        "Section 35-193.01, Arizona Revised Statutes, 15 amended to read:": ("amend", "35-193.01", None),
        "Section 35-186, Arizona Revised Statutes, is amended te read:": ("amend", "35-186", None),
        "Section 42-303.03, Arizona Revised Statutes, is amended ta read:": ("amend", "42-303.03", None),
        "Section 24-621.13, Arizona Revised Statutes, is amended fo read:": ("amend", "24-621.13", None),
        "Title 35, chapter 1, article 3, Arizona Revised Statutes. ts amended by adding section 35-143.01, to read:": (
            "add",
            "35-143.01",
            None,
        ),
        "Title 20, chapter 6, article 1, Arizona Revised Statutes, 2 Ys amended by adding section 20-1232, to read:": (
            "add",
            "20-1232",
            None,
        ),
        "Section 4-244.01, Arizona Revised. Statutes, is repealed.": ("repeal", "4-244.01", None),
        "Section 13-1461, Arizona Revised Statutes, is transferred and renumbered for placement in title 13, chapter 38, article 9, Arizona Revised Statutes, as section 13-3801.": (
            "renumber",
            "13-1461",
            "13-3801",
        ),
        "Section 13-1745, Arizona Revised Statutes, is transferred 29 and renumbered for placement in the new title 13, chapter 8, Arizona Revised Statutes, as section 13-801.": (
            "renumber",
            "13-1745",
            "13-801",
        ),
    }
    for line, (action, section, new) in cases.items():
        u = acts.Unit(number="1", text="Sec. 1. " + line + "\n\n99-999. Heading\n\nA. Text.")
        acts.classify_unit(u)
        ch = acts.parse_unit_changes(u)
        assert ch and (ch[0].action, ch[0].section, ch[0].new_number) == (action, section, new), (line, ch)


def test_section_ranges_are_expanded():
    assert (
        acts.expand_range("45-317.01", "45-317.15")[:3] == ["45-317.01", "45-317.02", "45-317.03"]
        and len(acts.expand_range("45-317.01", "45-317.15")) == 15
    )
    assert acts.expand_range("13-581", "13-584") == ["13-581", "13-582", "13-583", "13-584"]
    assert acts.expand_range("13-581", "15-584") == [] and acts.expand_range("13-1", "13-999") == []
    u = acts.Unit(
        number="1",
        text="Sec. 1. Title 45, chapter 1, article 7, Arizona Revised Statutes, is amended by adding sections 45-317.01 through 45-317.15, to read:\n\n45-317.01. x",
    )
    acts.classify_unit(u)
    ch = acts.parse_unit_changes(u)
    assert len([c for c in ch if c.action == "add"]) == 15 and ch[6].section == "45-317.07"
    u = acts.Unit(
        number="2", text="Sec. 2. Sections 13-581 through 13-584, 13-586 and 13-592, Arizona Revised Statutes, are repealed."
    )
    acts.classify_unit(u)
    assert [c.section for c in acts.parse_unit_changes(u)] == ["13-581", "13-582", "13-583", "13-584", "13-586", "13-592"]
    u = acts.Unit(number="3", text="Sec. 3. Section 41-1624.01, Arizona Revised Statutes, 4s amended to read:\n\n41-1624.01. x")
    acts.classify_unit(u)
    assert [c.action for c in acts.parse_unit_changes(u)] == ["amend"]


def test_title_reconciles_ocr_damaged_body_numbers():
    assert acts._ocr_near("38-748", "38-743") and acts._ocr_near("138-3109", "13-3109") and acts._ocr_near("438-1076", "43-1076")
    assert not acts._ocr_near("32-1425.01", "32-1425") and not acts._ocr_near("38-748", "38-712")
    chapter = "CHAPTER 109\nH.B. 2001\nAN ACT\nAMENDING SECTIONS 13-3102 AND 13-3109, ARIZONA REVISED STATUTES; RELATING TO WEAPONS.\nBe it enacted:"
    units = [
        acts.Unit(number="1", text="Section 1. Section 18-3102, Arizona Revised Statutes, is amended to read:\n\n13-3102. x"),
        acts.Unit(number="2", text="Sec. 2. Section 138-3109, Arizona Revised Statutes, is amended to read:\n\n13-3109. y"),
    ]
    act = acts.parse_act(chapter, units)
    assert [(c.section, c.confidence) for c in act.changes if c.action == "amend"] == [("13-3102", "low"), ("13-3109", "low")]
    assert "read as 18-3102 in the body" in (act.changes[0].basis or "")
    assert not [c for c in act.changes if c.action == "mention"]
    # an uncorrectable three-digit title is demoted to a mention, never kept as a section
    act = acts.parse_act(
        "CHAPTER 1\nAN ACT\nBe it enacted:",
        [acts.Unit(number="1", text="Section 1. Section 438-9999, Arizona Revised Statutes, is amended to read:\n\nx")],
    )
    assert [(c.action, c.section) for c in act.changes] == [("mention", None)]
    assert acts.repair_citation("Section 42- 242, Arizona") == "Section 42-242, Arizona"
    assert acts.repair_citation("adding section 15-95), to read") == "adding section 15-951, to read"
    u = acts.Unit(
        number="1",
        text="Sec. 1. Title 5, chapter 2, article 2, Arizona Revised Statutes, is aia by adding section 5-240, to read:\n\n5-240. x",
    )
    acts.classify_unit(u)
    assert [(c.action, c.section) for c in acts.parse_unit_changes(u)] == [("add", "5-240")]


def test_late_night_variants():
    cases = {
        "Section 27-207, Arizona Code of 19389, is amended to read:": ("amend", "27-207", "code1939"),
        "Title 36, chapter 3, article 2, is amended by adding section 36-326.01, to read:": ("add", "36-326.01", "ars"),
        "Section 25-312, Arizona Revised Statutes, i$ amended to read:": ("amend", "25-312", "ars"),
        "Section 36-789.01, Arizona Revised Statutes, is amenaed to read:": ("amend", "36-789.01", "ars"),
    }
    for line, (action, section, kind) in cases.items():
        u = acts.Unit(number="1", text="Sec. 1. " + line + "\n\n99-999. Heading\n\nA. Text.")
        acts.classify_unit(u)
        ch = acts.parse_unit_changes(u)
        assert ch and (ch[0].action, ch[0].section, ch[0].target_kind) == (action, section, kind), (line, ch)
    u = acts.Unit(
        number="2",
        text="Sec. 2. EXEMPTION. The sum appropriated under section 1 is exempt from section 35-173, Arizona Revised Statutes, relating to lapsing.",
    )
    assert acts.classify_unit(u).kind == "other" and u.heading == "EXEMPTION"
    u = acts.Unit(number="4", text="Sec. 4. AMENDMENT. Section 1, chapter 101, Laws of 1955, is amended to read:\n\nSection 1. x")
    assert acts.classify_unit(u).kind == "amendment"
    assert [(c.action, c.target_kind, c.target_year) for c in acts.parse_unit_changes(u)] == [("amend", "session_law", 1955)]
    long_list = (
        "Sections " + ", ".join(f"16-{n}" for n in range(901, 1100)) + " and 16-1100, Arizona Revised Statutes, are repealed."
    )
    u = acts.Unit(number="3", text="Sec. 3. Repeal\n\n" + long_list)
    acts.classify_unit(u)
    assert len(acts.parse_unit_changes(u)) == 200


def test_added_article_sections_in_scope_are_high_confidence():
    u = acts.Unit(
        number="1",
        text="Sec. 1. Title 30, chapter 5, Arizona Revised Statutes, is amended by adding article 3, to read:\n\nARTICLE 3. FOO\n\n30-813. Definitions\n\nIn this article:\n\n30-814. Powers\n\nThe board may.\n\n41-1025. Stray citation heading",
    )
    acts.classify_unit(u)
    ch = {c.section: c.confidence for c in acts.parse_unit_changes(u) if c.action == "add"}
    assert ch == {"30-813": "high", "30-814": "high", "41-1025": "low"}


def test_an_added_title_scopes_its_sections():
    """1984 ch. 77 adds title 47 (the Uniform Commercial Code) with no title in the subject."""
    u = acts.Unit(
        number="3",
        text="Sec. 3. Arizona Revised Statutes, is amended by adding title 47, to read:\n\nTITLE 47. "
        "UNIFORM COMMERCIAL CODE\n\nCHAPTER 1 GENERAL PROVISIONS\n\n47-1101. Short title\n\nTHIS TITLE.\n\n"
        "47-1102. Purposes\n\nA. THIS TITLE.\n\n44-3101. Stray citation heading",
    )
    acts.classify_unit(u)
    ch = {c.section: c.confidence for c in acts.parse_unit_changes(u) if c.action == "add"}
    assert ch == {"47-1101": "high", "47-1102": "high", "44-3101": "low"}


def test_added_article_headings_run_into_the_line():
    """Prop 203 (2006): the OCR runs the article's headings into its text; a cited section is not a heading."""
    u = acts.Unit(
        number="3",
        text="Section 3. Title 42, chapter 3, Arizona Revised Statutes, is amended by adding article 9, "
        "to read: ARTICLE 9. TOBACCO TAX 42-3371. LEVY AND COLLECTION OF TAX. IN ADDITION TO ALL OTHER TAXES, "
        "AS PROVIDED BY SECTION 42-3102. THE DEPARTMENT SHALL__42-3372. DISPOSITION OF MONIES NOTWITHSTANDING "
        "SECTIONS 35-146 AND 35-147. MONIES LEVIED",
    )
    acts.classify_unit(u)
    assert [(c.action, c.section) for c in acts.parse_unit_changes(u)] == [
        ("add", "42-3371"),
        ("add", "42-3372"),
        ("add_article", None),
    ]


def test_more_adding_variants_and_captions():
    cases = {
        "Title 23, chapter 2, Arizona Revised Statutes, is amended by add-ing article 12, to read:": "add_article",
        "Title 28, chapter 3, articte 1, Arizona Revised Statutes, ts. amended by adding section 28-304.02, to read:": "add",
        "Title 28, chapter 4, article 2, Arizona Revised Statutes, is amended - by adding section 28-414.02, to read:": "add",
        "Title 13, Arizona Revised Statutes, is amended by 9 adding chapter 21, to read:": "add_chapter",
    }
    for line, action in cases.items():
        u = acts.Unit(number="1", text="Sec. 1. " + line + "\n\nSome text.")
        acts.classify_unit(u)
        assert action in {c.action for c in acts.parse_unit_changes(u)}, (line, acts.parse_unit_changes(u))
    for first in [
        "Heading change",
        "Exemption from rule making",
        "Appropriation; department of health services",
        "Legislative findings",
    ]:
        u = acts.Unit(
            number="2", text=f"Sec. 2. {first}\n\nThe department is exempt from section 41-1001, Arizona Revised Statutes."
        )
        assert acts.classify_unit(u).kind in ("other", "heading_change", "purpose"), first


def test_renumbering_tables_and_range_renumbers():
    u = acts.Unit(
        number="7",
        text="Sec. 7. Transfer and renumber\n\nSections 33-1602 through 33-1604, Arizona Revised Statutes, are transferred and renumbered for placement in title 32, chapter 20, article 9, respectively, the first number being replaced by the second number as follows: 33-1602 as 32-2198, 33-1603 as 32-2198.01, 33-1604 as 32-2198.02.",
    )
    act = acts.parse_act("CHAPTER 1\nAN ACT\nBe it enacted:", [u])
    ren = {c.section: c.new_number for c in act.changes if c.action == "renumber" and c.new_number}
    assert ren == {"33-1602": "32-2198", "33-1603": "32-2198.01", "33-1604": "32-2198.02"}
    u = acts.Unit(
        number="2",
        text="Sec. 2. Renumber\n\nSections 28-1501 through 28-1503, Arizona Revised Statutes, are renumbered as sections 28-3171 through 28-3173, respectively.",
    )
    acts.classify_unit(u)
    assert [(c.section, c.new_number) for c in acts.parse_unit_changes(u)] == [
        ("28-1501", "28-3171"),
        ("28-1502", "28-3172"),
        ("28-1503", "28-3173"),
    ]


def test_cites_in_recognises_every_citation_form():
    text = (
        "Notwithstanding A.R.S. § 13-1401 and A.R.S. §§ 13-1402, 13-1403, the court shall apply section 13-1404, Arizona Revised "
        "Statutes, and sections 13-1405 and 13-1406, Arizona Revised Statutes. See also sec. 13-1407 and 13-1408 as amended; "
        "pages 1-2 of the report and fiscal year 2023-24 are not sections. ARS 13-1409 applies. The fee is 13-1410 dollars per unit."
    )
    cites = {c.section: c.form for c in acts.cites_in(text)}
    assert cites == {
        "13-1401": "ars_symbol",
        "13-1402": "ars_symbol",
        "13-1403": "section_word",
        "13-1404": "ars_words",
        "13-1405": "ars_words",
        "13-1406": "ars_words",
        "13-1407": "section_word",
        "13-1408": "section_word",
        "13-1409": "ars_symbol",
        "13-1410": "bare",
    }
    assert all(c.section in c.context for c in acts.cites_in(text))
    # the text's own number is excluded, OCR repairs apply, UCC-style numbers are kept
    assert [
        c.section
        for c in acts.cites_in(
            "13-105. Definitions\nAs used in section 13-105 and section 47-2A101, Anzona Revised Statutes", exclude={"13-105"}
        )
    ] == ["47-2A101"]
    assert [c.section for c in acts.cites_in("Section | 3-4517, Arizona Revised Statutes")] == ["13-4517"]
    # federal citations are not ARS sections
    assert (
        acts.cites_in(
            "the disaster relief act, P.L. 93-288, as amended, and Pub. L. 95-118 (91 Stat. 958) and 42 U.S.C. 1395 and Public Law 92-500"
        )
        == []
    )
    assert [c.section for c in acts.cites_in("P.L. 93-288 and section 36-113, Arizona Revised Statutes")] == ["36-113"]


def _changes(line: str) -> list[tuple[str, str | None]]:
    u = acts.Unit(number="1", text="Sec. 1. " + line + "\n\nA. Text.")
    acts.classify_unit(u)
    return [(c.action, c.section) for c in acts.parse_unit_changes(u) if c.action != "mention"]


@pytest.mark.parametrize(
    "line, expected",
    [
        # an effective date between "amended" and "to read"
        (
            "Section 8-135, Arizona Revised Statutes, as amended by Laws 1996, chapter 335, section 7, is amended effective on July 1, 1997 to read:",
            [("amend", "8-135")],
        ),
        ("Section 8-135, Arizona Revised Statutes, is amended from and after June 30, 1998, to read:", [("amend", "8-135")]),
        # the citation's own words and dashes mangled by OCR
        ("Section 28-1861, Azizona Revised Statutes, is amended to read:", [("amend", "28-1861")]),
        ("Section 41—-1279.01, Arizona Revised Statutes, is amended to read:", [("amend", "41-1279.01")]),
        ("Section 15-265, Arizona Revised Statutes, is repeaied.", [("repeal", "15-265")]),
        ("Repeai Section 23-774, Arizona Revised Statutes, is repealed.", [("repeal", "23-774")]),
        # the 1939 code amended by adding a section
        ("Article 5, chapter 66, Arizona Code of 1939, is amended by adding section 66-513b, to read:", [("add", "66-513b")]),
        # a decimal part split off by a space, and a letter read for its last digit
        (
            "Title 36, chapter 1, article 2, Arizona Revised Statutes, is amended by adding section 36-125 .03, to read:",
            [("add", "36-125.03")],
        ),
        ("Section 32-1178.0I, Arizona Revised Statutes, is amended to read:", [("amend", "32-1178.01")]),
        # a comma read for the decimal point, and verbs and names misread by OCR
        ("Section 11-251,05, Arizona Revised Statutes, is amended to read:", [("amend", "11-251.05")]),
        ("Section 33-1813, Arizona Revised Statutes, is amerded to read:", [("amend", "33-1813")]),
        ("Section 41-1009, Arizcna Revised Statutes, is amended to read:", [("amend", "41-1009")]),
    ],
)
def test_operative_sentence_variants(line, expected):
    assert _changes(line) == expected


def test_later_clauses_of_a_unit_are_parsed():
    u = acts.Unit(
        number="22",
        text="Sec. 22. Repeal\n\nA. Section 14-1110, Arizona Revised Statutes, is repealed. "
        "B. Section 14-1111, Arizona Revised Statutes, is repealed.",
    )
    acts.classify_unit(u)
    got = [(c.action, c.section) for c in acts.parse_unit_changes(u)] + [
        (c.action, c.section) for sub in acts._clauses(u) for c in acts.parse_unit_changes(sub) if c.action != "mention"
    ]
    assert ("repeal", "14-1110") in got and ("repeal", "14-1111") in got


def _act(title: str, *units: str) -> list[tuple[str, str | None, str]]:
    act = acts.parse_act(
        f"CHAPTER 1\nAN ACT\n{title}\nBe it enacted:", [acts.Unit(number=str(i), text=t) for i, t in enumerate(units, 1)]
    )
    return [(c.action, c.section, c.confidence) for c in act.changes if c.action in ("amend", "add")]


def test_quoted_heading_corrects_a_body_number_one_edit_from_the_title():
    """The title and the quoted heading, two witnesses, outweigh the body's number; two agreeing vision readings of
    the page still replace it (acts.with_rereads)."""
    unit = "Sec. 1. Section 38-481.07, Arizona Revised Statutes, is amended to read:\n\n38-431.07. Notice of meetings\nA. Text."
    assert _act("AMENDING SECTION 38-431.07, ARIZONA REVISED STATUTES; RELATING TO PUBLIC MEETINGS.", unit) == [
        ("amend", "38-431.07", "high")
    ]


def test_quoted_heading_witness_when_the_title_number_is_also_a_renumber_target():
    units = (
        "Sec. 1. Section 41-111, Arizona Revised Statutes, is transferred and renumbered as section 43-1128.\n\nx",
        "Sec. 2. Section 48-1128, Arizona Revised Statutes, as transferred and renumbered, is amended to read:\n\n43-1128. Rates\nA. Text.",
    )
    assert _act("AMENDING SECTION 43-1128, ARIZONA REVISED STATUTES; RELATING TO TAXATION.", *units) == [
        ("amend", "43-1128", "high")
    ]


@pytest.mark.parametrize(
    "head, bill",
    [
        # the title names another bill; the heading's own number comes first (Laws 2017, ch. 178)
        (
            "CHAPTER 178\n\nS. B. 1291\n\nAN ACT AMENDING SECTION 42-5159, ARIZONA REVISED STATUTES, AS AMENDED BY SENATE BILL 1010, SECTION 13",
            "SB1291",
        ),
        ("CHAPTER 17 H, B. 2624\nAN ACT AMENDING TITLE 36", "HB2624"),
        ("CHAPTER 232 H, B, 2570\nAN ACT ESTABLISHING A STUDY COMMITTEE", "HB2570"),
        ("CHAPTER 246 S$. B. 1154\nAN ACT AMENDING SECTIONS 16-168", "SB1154"),
        # mixed case without "No." (Laws 1972, ch. 117), and the heading wins over a bill the title names (Laws 1915, 2nd s.s., ch. 9)
        ("CHAPTER 117 House Bill 2201\n\nAN ACT\n\nRELATING TO AERONAUTICS", "HB2201"),
        ("CHAPTER 115\n8.B. 1115\nAN ACT REPEALING SECTION 23-987", "SB1115"),
        ("CHAPTER 276\n5.B. 1436\nAN ACT AMENDING TITLE 1", "SB1436"),
        ("CHAPTER 155 HH. B. 2567\nAN ACT AMENDING TITLE 13", "HB2567"),
        ("CHAPTER 9. (Senate Bill 4.)\n\nAN ACT\n\nAmending Sections 1, 2 ... Known as House Bill No. 12, Chapter 22", "SB4"),
        ("CHAPTER 1. (S. B. No. 1.)\n\nAN ACT", "SB1"),  # 1913
        ("CHAPTER 2\nS.B. No. 1226\nAN ACT RELATING TO", "SB1226"),  # 1990
        # the 1915-35 prints, misread (Laws 1915 ch. 19, 1919 ch. 130, 1923 ch. 37 and 78, 1925 ch. 57, 1933 ch. 80;
        # 1933's "H. B." as "H. Be.", "Ho B.", "He Bs", "EH. B.")
        ("CHAPTER 19 (Senate. Bill 58.)\n\nAN ACT\n\nTo Provide", "SB58"),
        ("CHAPTER 130. (Senate Bili No. 60.)\n\nAN ACT\n\nProviding", "SB60"),
        ("CHAPTER 37. \u00a9 (Senate Bul No. 77.)\n\nAN ACT\n\nPROVIDING", "SB77"),
        ("CHAPTER 78. (Substitute House Bill: \u2018No. 57. 7\n\nAN ACT\n\nREGULATING", "HB57"),
        ("CHAPTER 57. (House Bill No. .35)\n\nAN ACT\n\nGRANTING", "HB35"),
        ("CHAPTER 80 (SENATH BILL NO, 100)\n\nAN ACT\n\nRelating", "SB100"),
        ("CHAPTER 13 (H. Be. 32)\n\nAN ACT\n\nTo promote", "HB32"),
        ("CHAPTER 7 ( Ho B. 25 )\n\nAN ACT\n\nRelating", "HB25"),
        ("CHAPTER 96 ( He Bs 274 )\n\nAN ACT Relating", "HB274"),
        ("CHAPTER NO. 4 (EH. B. 87)\n\nAN ACT To amend", "HB87"),
        # too garbled to say which chamber or number: "BE. B." and "4. B." (Laws 1933 ch. 83 and 69)
        ("CHAPTER 83 (BE. B. 25)\n\nAn Act\n\nRequiring", None),
        ("CHAPTER 69 (4. B., 161)\n\nAN ACT\n\nTo amend", None),
    ],
)
def test_heading_bill_number(head, bill):
    assert acts.parse_heading(head).bill == bill


def test_a_bill_read_only_by_the_looser_patterns_is_marked():
    assert acts.parse_heading("CHAPTER 39 (SENATE BILL NO, 18)\n\nAN ACT\n\nRelating").bill_loose
    assert not acts.parse_heading("CHAPTER 13 (SENATE BILL NO. 18)\n\nAN ACT\n\nTO AUTHORIZE").bill_loose


def test_the_bare_approval_line_of_the_early_volumes():
    """Laws 1933: "APPROVED MARCH 15, 1933." closes an act; "approved March 3, 1927" inside a sentence is a citation."""
    from azlex_tools.session_laws.acts import _APPROVED_BARE

    m = _APPROVED_BARE.search("Sec. 4. Emergency. To preserve the public peace.\nAPPROVED MARCH 15, 1933.\n")
    assert m is not None and m.groups() == ("MARCH", "15", "1933")
    m = _APPROVED_BARE.search("Approved May 13, 1912.")
    assert m is not None and m.groups() == ("May", "13", "1912")
    assert not _APPROVED_BARE.search("chapter 5, Laws 1927, approved March 3, 1927, is amended")


def test_a_measure_scoped_by_title_and_article_adds_its_section():
    # Prop 201 (2006), printed in the 2007 volume: no code name, the article before the chapter, no word "section"
    u = acts.Unit(
        number="4",
        kind="amendment",
        text="Section 4. Title 36, Article 6, Chapter 6 Article 1 is amended by adding a new 36-601.01 to read:_36-601.01 SMOKE-FREE ARIZONA ACT",
    )
    assert [(c.action, c.section, c.scope_chapter, c.scope_article) for c in acts.parse_unit_changes(u)] == [
        ("add", "36-601.01", "6", "1")
    ]
    u = acts.Unit(
        number="2",
        kind="amendment",
        text="Sec. 2. Title 13, Chapter 29 is amended by adding a new section 13-2910.07 as follows:",
    )
    assert [(c.action, c.section) for c in acts.parse_unit_changes(u)] == [("add", "13-2910.07")]


def test_the_approval_line_with_governor_misread():
    """Laws 2017, ch. 20: "Approved by the Govermor March 21, 2017." (also Govemor, Goveror, Govemmor)."""
    from azlex_tools.session_laws.acts import _APPROVED

    for spelling in ("Govermor", "Govemor", "Goveror", "Govemmor", "Govenror", "Governor"):
        m = _APPROVED.search(f"Approved by the {spelling} March 21, 2017.")
        assert m is not None and m.groups() == ("March", "21", "2017")
    assert not _APPROVED.search("Approved by the House March 21, 2017.")
    assert not _APPROVED.search("approved by the governing board March 21, 2017.")


def test_the_dash_form_closing_line_with_approved_garbled_or_lost():
    """Laws 1975-77: "Approved by the Governor - May 26, 1977", the first words often mangled by OCR."""
    from azlex_tools.session_laws.acts import _BY_GOVERNOR

    for line in (
        "Appr d by the Governor - May 26, 1977",
        "by the Governor - May 26, 1977",
        "Approve: the Governor — May 26, 1977",
        "Approved e Governor — May 26, 1977",
        "oved by the Governor ~ May 26, 1977",  # Laws 1977, ch. 117
    ):
        m = _BY_GOVERNOR.search(line)
        assert m is not None and m.groups() == ("May", "26", "1977")
    assert not _BY_GOVERNOR.search("the Governor shall appoint May 26, 1977")


def test_the_closing_note_of_a_bill_that_became_law_without_signature():
    from azlex_tools.session_laws.acts import _UNSIGNED

    for note in (
        "This bill having remained with the Governor ten days, Sundays excluded, after final adjournment of the "
        "Legislature, and not having been filed with his objections, has become a law this 4 day of June, 2002.",
        "This bill having remained with the Governor five days, Sundays excepted, and the Legislature being in "
        "session, has become a law this 13th day of March, 1915.",
        "THIS BILL HAVING NOT BEEN RETURNED TO THE LEGISLATURE WITHIN 5 DAYS AFTER IT WAS PRESENTED TO THE "
        "GOVERNOR, HAS BECOME LAW THIS 29 TH DAY OF MARCH, 2006.",
        # Laws 1989, ch. 212; Laws 1991, ch. 22
        "Filed in the Office of the Secretary of State, May 22, 1989 without the Governor’s signature.",
        "This bill having remained with the Governor five days, Sunday excluded, and the legislature being in session, "
        "was filed in the Office of the Secretary of State, April 17, 1991, without the Governor's signature.",
        # Laws 1919, ch. 43
        "This bill having remained with the Governor five days, Sundays excluded, and the Legislature being in session, "
        "it hecame a law this 7th day of March, A. D., 1919.",
        # Laws 1969, ch. 146; Laws 1991, ch. 322
        "This bill having remained with the Governor ten days, Sundays excepted, after the final adjournment of the "
        "legislature, and not having been filed with his objections, will become a law the 1st day of January, 1971.",
        "Filed in the Office of the Secretary of State July 5, 1991, withoutthe Governor's signature per the constitution.",
        # Laws 2001, 2nd S.S., ch. 8; Laws 2008, ch. 34; Laws 2001, ch. 123 (the note's end lost)
        "This bill has become law without the signature of the Governor this 21st day of December, 2001.",
        "any bill not returned within five days after presented to the Gow €TNOT (Sunday excepted) such bill shall become "
        "a law in like manner as if he [sic] had signe it.",
        "This bill having remained with the Governor five days, Sunday excluded. and the Legislature being in session, it has",
    ):
        assert _UNSIGNED.search(note)
    assert not _UNSIGNED.search("the board, having remained in session. The rule has become effective.")


def test_the_approval_line_of_an_act_whose_sections_were_lost():
    """Laws 2020, ch. 11: "Section J." for Section 1, so the act is all heading text; Laws 2023, ch. 3: "2()23"."""
    lost = acts.parse_act(
        "CHAPTER 11\nAN ACT AMENDING SECTION 42-18054.\nSection J. Section 42-18054 is amended.\n"
        "Approved by the Governor March 20, 2020.\n",
        [],
    )
    assert lost.signed == dt.date(2020, 3, 20)
    zero = acts.Unit(number="2", text="Sec. 2. Emergency.\nApproved by the Governor March 28, 2()23,\n")
    assert acts.parse_signed([zero]) == dt.date(2023, 3, 28)


def test_a_damaged_approval_line_takes_the_sessions_year():
    """Laws 1975 (corrected edition): "Approved by f& ernor —- June 6, 19°75", "Approved by the or - May 14, 1975"."""
    damaged = acts.Unit(number="3", text="Sec. 3. Emergency.\nApproved by f& ernor —- June 6, 19°75\n")
    assert acts.parse_signed([damaged], 1975) == dt.date(1975, 6, 6)
    assert acts.parse_signed([acts.Unit(number="2", text="Approved by the or - May 14, 1975")], 1975) == dt.date(1975, 5, 14)
    assert acts.parse_signed([damaged]) is None  # no session year to fall back on


def test_approval_lines_with_ordinals_capitals_and_a_misread_month():
    """Laws 1921 "Approved March 17th, 1921."; 1933 "APPROVED FEBRUARY 9TH, 1933. State of Arizona ..."; 1976 "Appr¥ed
    by the Governor — Juna 27, 1976"."""
    one = lambda t, y=None: acts.parse_signed([acts.Unit(number="2", text=t)], y)
    assert one("Section 2. Repeal.\n\nApproved March 17th, 1921.") == dt.date(1921, 3, 17)
    assert one("Sec. 3. Emergency.\n\nAPPROVED FEBRUARY 9TH, 1933. State of Arizona Eleventh Legislature") == dt.date(1933, 2, 9)
    # a comma after the year (Laws 1933, 1st S.S., ch. 6; Laws 1934, 3rd S.S., ch. 7)
    assert one("by law,\n\nAPPROVED JUNE 23, 1933, State of Arizona Eleventh Legislature") == dt.date(1933, 6, 23)
    assert one("by law,\n\nAPPROVED DECEMBER 12th, 1934, COMPILED AND ISSUED BY") == dt.date(1934, 12, 12)
    assert one("Appr¥ed by the Governor — Juna 27, 1976\nFiled", 1976) == dt.date(1976, 6, 27)
    # Laws 2010, ch. 45 and 2013, ch. 111: an "l" read as "!" (LegiScan gives both dates)
    assert one("Approved by the Governor Apri! 14, 2010.\n\nFiled") == dt.date(2010, 4, 14)
    assert one("Approved by the Governor April! 16, 2013.\n\nFiled") == dt.date(2013, 4, 16)
    assert one("Approved by the Governor May I], 2023\n\nFiled") == dt.date(2023, 5, 11)  # Laws 2023, ch. 144
    filed = "\n\nFiled in the Office of the Secretary of State March 18, 1947."
    for line, want in [
        ("_2yspproved by the Governor April 17, 2001.", dt.date(2001, 4, 17)),  # Laws 2001, ch. 141
        ("Approved by the Governor, Feb. 19, 1943.", dt.date(1943, 2, 19)),
        ("Appro by the Governor — April 20, 1976", dt.date(1976, 4, 20)),
        ("Approved. by the Governor, May 1, 1984.", dt.date(1984, 5, 1)),
        ("Approved by the. Governor—Mareh 18, 1948..", dt.date(1948, 3, 18)),
        ("Approved by the Governor—J uly 2, 1947.", dt.date(1947, 7, 2)),
        ("Approved by the Governor—_March 18, 1947.", dt.date(1947, 3, 18)),
        ("Approved by the Governor June'19, 2013.", dt.date(2013, 6, 19)),
        ("Approved by the Governor Mas 12. 2017", dt.date(2017, 5, 12)),
        ("Approved by the Governor—March 138, 1947." + filed, dt.date(1947, 3, 18)),  # a digit too many
        ("Approved by the Governor—March 138, 1947.", None),  # no filing date to read it against
        ("Approved by the Governor May §, 2023,", dt.date(2023, 5, 8)),
        ("Approved by the Governor = May 15, 15875", None),
    ]:  # not 1587: the year is the session's (below)
        assert one(line) == want, line
    assert one("Approved by the Governor = May 15, 15875", 1975) == dt.date(1975, 5, 15)  # Laws 1975, ch. 51


def _unit_changes(text: str, number: str = "1") -> list:
    u = acts.Unit(number=number, text=text)
    acts.classify_unit(u)
    return acts.parse_unit_changes(u)


def test_a_repeal_of_several_chapters_or_articles_is_one_scope_repeal_each():
    """1997 ch. 150 §9 (the Title 42 recodification)."""
    got = _unit_changes("Sec. 9. Repeal\n\nTitle 42, chapters 2 through 7 and 10, Arizona Revised Statutes, are repealed.", "9")
    assert [(c.scope_title, c.scope_chapter) for c in got] == [("42", n) for n in ("2", "3", "4", "5", "6", "7", "10")]
    got = _unit_changes(
        "Sec. 9. Repeal\n\nTitle 42, chapter 1, articles 3, 4, 5 and 5.1, Arizona Revised Statutes, are repealed.", "9"
    )
    assert [(c.scope_chapter, c.scope_article) for c in got] == [("1", "3"), ("1", "4"), ("1", "5"), ("1", "5.1")]


def test_renumbering_sentences_and_a_target_whose_last_digit_was_read_as_a_bracket():
    u = acts.Unit(
        number="56",
        text="Sec. 56. Transfer and renumber\n\nTitle 42, chapter 1, article 9 is transferred. Section "
        "42-139.21, Arizona Revised Statutes, is transferred and renumbered for placement in title 42, chapter 2, "
        "article 1, Arizona Revised Statutes, as section 42-2101.",
    )
    assert [(c.section, c.new_number) for c in acts.renumber_sentences(u)] == [("42-139.21", "42-2101")]
    u = acts.Unit(
        number="1",
        text="Sec. 1. Transfer\n\nThe transferred sections 10-201 through 10-203, Arizona Revised "
        "Statutes, are renumbered as sections 10-1801 through 10-1803, respectively.",
    )
    assert [(c.section, c.new_number) for c in acts.renumber_sentences(u)] == [
        ("10-201", "10-1801"),
        ("10-202", "10-1802"),
        ("10-203", "10-1803"),
    ]
    assert "as section 49-411 and" in acts.repair_citation("Statutes, as section 49-41] and, as so renumbered")
    assert "as section 56-1002," in acts.repair_citation("as section 56-1002, Arizona")


def test_renumbering_sentences_in_the_other_word_orders_and_past_the_units_6000th_character():
    """1973 ch. 75: "as respectively sections"; 1982 ch. 168: the article's own move first in the sentence; 1996 ch. 76
    sec. 7: a renumbering after the unit's 6,000th character."""
    u = acts.Unit(
        number="18",
        text="Sec. 18. Transfer and renumbering\n\nSections 14-597 and 14-598, Arizona Revised Statutes, are transferred "
        "for placement in the new Title 14, chapter 3, article 5, Arizona Revised Statutes, as respectively sections "
        "14-3506 and 14-3507.",
    )
    assert [(c.section, c.new_number) for c in acts.renumber_sentences(u)] == [("14-597", "14-3506"), ("14-598", "14-3507")]
    u = acts.Unit(
        number="5",
        text="Sec. 5. Transfer and renumber\n\nTitle 11, chapter 3, article 8, Arizona Revised Statutes, is transferred "
        "for placement in title 12, chapter 2, Arizona Revised Statutes, as article 8, and existing §§ 11-551 through "
        "11-553 are renumbered, respectively, as §§ 12-281 through 12-283, Arizona Revised Statutes.",
    )
    assert [(c.section, c.new_number) for c in acts.renumber_sentences(u)] == [
        ("11-551", "12-281"),
        ("11-552", "12-282"),
        ("11-553", "12-283"),
    ]
    filler = "The transferred sections 28-701 and 28-702, Arizona Revised Statutes, are renumbered as sections 28-2001 and 28-2002, respectively. "
    u = acts.Unit(
        number="7",
        text="Sec. 7. Transfer and renumber\n\n" + filler * 50 + "The transferred sections 28-1211, 28-1212 and "
        "28-1213, Arizona Revised Statutes, as added by Laws 1995, chapter 132, section 3, previously included in title "
        "28, chapter 3, article 15, Arizona Revised Statutes, as added by Laws 1995, chapter 132, section 3, are renumbered "
        "for placement in title 28, chapter 7, article 15, Arizona Revised Statutes, as sections 28-2511, 28-2512 and "
        "28-2513, respectively.",
    )
    assert len(u.text) > 6000
    assert [(c.section, c.new_number) for c in acts.renumber_sentences(u)][-3:] == [
        ("28-1211", "28-2511"),
        ("28-1212", "28-2512"),
        ("28-1213", "28-2513"),
    ]


def test_a_section_number_alone_on_its_line_is_a_citation_not_an_added_heading():
    """1997 ch. 257: "...ESTABLISHED PURSUANT TO SECTION\n\n42-1241.\n\nB. BEGINNING ..." adds 36-797 only."""
    text = (
        "Sec. 1. Title 36, chapter 6, Arizona Revised Statutes, is amended by adding article 12, to read:\n\n"
        "36-797. Health crisis fund; definition\n\nA. THE FUND CONSISTS OF MONIES ESTABLISHED PURSUANT TO SECTION\n\n"
        "42-1241.\n\nB. BEGINNING IN FISCAL YEAR 1997"
    )
    assert {c.section for c in _unit_changes(text) if c.action == "add"} == {"36-797"}


def test_a_heading_the_reflow_ran_onto_the_paragraph_above_is_an_added_section():
    """Prop 203 of 2010 adds chapter 28.1: "... UNDER THIS CHAPTER. 36-2803. Rulemaking"; a citation in the capitals
    text ("SECTION 36-2804. THE") is not a heading."""
    text = (
        "Sec. 3. Title 36, Arizona Revised Statutes, is amended by adding chapter 28.1, to read:\n\n"
        "36-2801. Definitions\n\nIN THIS CHAPTER: 1. USING MARIJUANA EXCEPT AS AUTHORIZED UNDER THIS CHAPTER. "
        "36-2803. Rulemaking\n\nA. AS PROVIDED IN SECTION 36-2804. THE DEPARTMENT SHALL ADOPT RULES."
    )
    assert {c.section for c in _unit_changes(text, "3") if c.action == "add"} == {"36-2801", "36-2803"}


def test_load_act_attaches_an_added_chapter_split_into_its_own_directory(tmp_path):
    # 1997 ch. 150 Sec. 59: the new chapter's text sits in subchapter-3/chapter.md, after the unit that adds it
    (tmp_path / "subchapter-3").mkdir()
    (tmp_path / "section-59.md").write_text(
        '---\nsection: "59"\npages: [54]\n---\n\n'
        "Sec. 59. Title 42, Arizona Revised Statutes, is amended by adding a new chapter 3, to read:\n"
    )
    (tmp_path / "subchapter-3" / "chapter.md").write_text(
        '---\nsubchapter: "3"\npages: [54, 55]\n---\n\nCHAPTER 3 LUXURY PRIVILEGE TAX\n\nARTICLE 1. GENERAL ADMINISTRATION\n\n'
        "42-3001. Definitions\n\nIN THIS CHAPTER, UNLESS THE CONTEXT OTHERWISE REQUIRES:\n\n"
        "42-3002. Preemption by state of luxury taxation\n\nTHE STATE PREEMPTS THE FIELD.\n"
    )
    (tmp_path / "subchapter-3" / "section-60.md").write_text(
        '---\nsection: "60"\npages: [55]\n---\n\nSec. 60. Section 42-5076, Arizona Revised Statutes, is amended to read:\n\n'
        "42-5076. Owner builder sales classification\n\nA. The owner builder sales classification.\n"
    )
    _, units = acts.load_act(tmp_path)
    assert "42-3002. Preemption" in units[0].text and "CHAPTER 3" not in units[1].text
    parsed = acts.parse_act("", units)
    assert {(c.action, c.section) for c in parsed.changes} >= {("add", "42-3001"), ("add", "42-3002"), ("amend", "42-5076")}


@pytest.mark.parametrize(
    "line, filed, expected",
    [
        ("May &, 2019", "May 8, 2019", dt.date(2019, 5, 8)),  # Laws 2019, ch. 198
        ("May I 1, 2023", "May 12, 2023", dt.date(2023, 5, 11)),  # Laws 2023, ch. 131
        ("May | 1, 2023", "May 12, 2023", dt.date(2023, 5, 11)),  # Laws 2023, ch. 146
    ],
)
def test_parse_signed_repairs_ampersand_and_split_days(line, filed, expected):
    text = f"Approved by the Governor {line}.\n\nFiled in the Office of the Secretary of State {filed}."
    assert acts.parse_signed([acts.Unit(number="2", text=text)], expected.year) == expected


def test_parse_signed_rejects_a_repaired_day_after_filing():
    # Laws 1988, ch. 335: "July 1&" read as 18 would fall after the July 14 filing
    text = "Approved by the Governor, July 1&, 1988.\n\nFiled in the Office of the Secretary of State, July 14, 1988."
    assert acts.parse_signed([acts.Unit(number="2", text=text)], 1988) != dt.date(1988, 7, 18)


def test_an_act_that_became_law_without_signature_is_marked():
    closing = (
        "Sec. 13. Purpose\n\nThe legislature enacts sections 43-1082 and 43-1165.\n\nPresented to the Governor on June 24, "
        "2022. In accordance with Arizona Constitution, article 5, section 7, any bill not returned within five days "
        "after presented to the Governor (Sunday excepted) such bill shall become a law in like manner as if he [sic] "
        "had signed it.\n\nFiled in the Office of the Secretary of State July 6, 2022."
    )  # Laws 2022, ch. 387
    parsed = acts.parse_act("", [acts.Unit(number="13", text=closing)])
    assert parsed.unsigned and parsed.signed is None
    no_as = closing.replace("in like manner as if", "in like manner if")  # Laws 2021, ch. 447
    assert acts.parse_act("", [acts.Unit(number="13", text=no_as)]).unsigned
    signed = acts.parse_act("", [acts.Unit(number="2", text="Sec. 2. Effective date\n\nApproved by the Governor May 8, 2023.")])
    assert not signed.unsigned


@pytest.mark.parametrize(
    "text, expected",
    [
        # 1962 ch. 103, 1975 ch. 104, 1983 ch. 266: the decimal point read as a hyphen
        ("Section 1. Sec. 42-227-01, Arizona Revised Statutes, is amended to read:", ("amend", "42-227.01")),
        (
            "Sec. 43. Repeal\n\nSection 43-193-03, Arizona Revised Statutes, as amended by Laws 1974, chapter 187, section 19, "
            "is repealed.",
            ("repeal", "43-193.03"),
        ),
        # 2000 ch. 249: an effective date between "amended" and "by adding"
        (
            "Sec. 3. Title 9, chapter 2, article 3, Arizona Revised Statutes, is amended effective from and after August 31, 2000, "
            "by adding section 9-232.04, to read:",
            ("add", "9-232.04"),
        ),
        # the code name damaged inside the citation sentence (1997 ch. 300)
        ("Sec. 22. Section 36-2931, Arizona a Revised Statutes, is amended to read:", ("amend", "36-2931")),
    ],
)
def test_triaged_citation_shapes(text, expected):
    unit = acts.Unit(number="1", text=text)
    acts.classify_unit(unit)
    assert expected in {(c.action, c.section) for c in acts.parse_unit_changes(unit) if c.confidence == "high"}


def test_renumber_into_a_decimal_article():
    # 2011 ch. 18, sec. 30
    text = (
        "Sec. 30. Renumbering\n\nSections 41-121.01 and 41-121.02, Arizona Revised Statutes, are transferred and "
        "renumbered for placement in title 41, chapter 1, article 2.1, Arizona Revised Statutes, as sections 41-151 and "
        "41-151.01, respectively."
    )
    pairs = {
        (c.section, c.new_number)
        for c in acts.parse_act("", [acts.Unit(number="30", text=text)]).changes
        if c.action == "renumber"
    }
    assert pairs == {("41-121.01", "41-151"), ("41-121.02", "41-151.01")}


def _reading(tmp_path, node, page, reader, text):
    d = tmp_path / node
    d.mkdir(exist_ok=True)
    (d / f"p{page:04d}.{reader}.md").write_text(f'---\nreader: "{reader}"\n---\n\n{text}\n')


def test_a_unit_unread_by_ocr_takes_the_changes_two_readings_agree_on(tmp_path):
    # Laws 1997 ch. 69, sec. 2 as OCR'd: "Section 41- i 177, Arizona a Statutes"
    unit = acts.Unit(number="2", text='"See. 2. 2 Section 41- i 177, Arizona a Statutes, is s amended to read:', pages=[88])
    page = (
        "Approved by the Governor March 1, 1997.\n\nCHAPTER 70\n\nSection 1. Section 1-101, Arizona Revised Statutes, "
        "is amended to read:\n\n...\n\nSec. 2. Section 41-1177, Arizona Revised Statutes, is amended to read:\n\n"
        "41-1177. Fees\n\nA. The office shall charge fees."
    )
    _reading(tmp_path, "20950", 88, "glm-ocr", page)
    assert acts.reread_changes(unit, "20950", root=tmp_path) is None  # one reader is not enough
    _reading(tmp_path, "20950", 88, "deepseek-ocr-2", page)
    got = acts.reread_changes(unit, "20950", root=tmp_path)
    assert got is not None
    [c] = got
    assert (c.action, c.section, c.basis) == ("amend", "41-1177", "read by deepseek-ocr-2+glm-ocr")


def test_a_reading_of_the_next_acts_section_is_not_taken(tmp_path):
    # Laws 2018 ch. 35 ends on p. 154 and ch. 36 begins there: both have a "Section 1."
    unit = acts.Unit(
        number="1", text="Section 1. Repeal\n\nSection 41-3618.22, Arizona Revised Statutes, is repealed.", pages=[154]
    )
    page = (
        "Section 1. Section 41-329, Arizona Revised Statutes, is amended to read:\n\n41-329. Notary public title\n\n"
        "A. Every notary public who is not an attorney."
    )
    for reader in ("glm-ocr", "deepseek-ocr-2"):
        _reading(tmp_path, "21033", 154, reader, page)
    assert acts.reread_changes(unit, "21033", root=tmp_path) is None


def test_a_proclaimed_measures_summary_stands_for_its_title():
    """2019's volume prints only the proclamation of Prop 306, and its summary names the sections."""
    text = (
        "PROPOSITION 306\n\nWHEREAS, Proposition 306 is an amendment to the Arizona Revised Statutes referred by the "
        "Legislature;\n\nPROPOSITION 306: Amends Sections 16-948 and 16-956, Arizona Revised Statutes; relating to "
        "the Citizens Clean Elections Act.\n\nYES 1,248,675 NO 973,385\n\nNOW, THEREFORE, I, Douglas A. Ducey"
    )
    h = acts.parse_heading(text)
    assert h.title_text.startswith("Amends Sections 16-948")
    assert acts.title_citations(h) == ["16-948", "16-956"]


def test_a_1912_heading_reads_its_title_and_no_bill_it_amends():
    """1912: "AN. ACT", an OCR'd enacting clause, a preamble, and a title naming the bill it amends."""
    h = acts.parse_heading(
        "CHAPTER 52. AN. ACT\n\nTo Provide for the Assessment of Taxes on Railroads.\n\n"
        "Be tt Enacted by the Legislature of the State of Arizona:"
    )
    assert h.title_text == "To Provide for the Assessment of Taxes on Railroads" and h.enacting_clause
    h = acts.parse_heading(
        "CHAPTER 5.\n\nAN ACT\n\nAuthorizing the City of Phoenix to Purchase a Sewer System.\n\n"
        "WHEREAS, the City of Phoenix has heretofore issued its bonds; now therefore,\n\nBe it Enacted by"
    )
    assert h.title_text == "Authorizing the City of Phoenix to Purchase a Sewer System"
    h = acts.parse_heading("CHAPTER 56.\n\nAN ACT\n\nTo Amend Sec. 4. of House Bill No. 120, passed at the regular session.")
    assert h.bill is None
    h = acts.parse_heading("CHAPTER 67\n\n(House Bill No. 120)\n\nAN ACT\n\nMAKING AN APPROPRIATION.")
    assert h.bill == "HB120"


def test_a_heading_with_no_an_act_line_still_has_its_title():
    """1985 ch. 25 prints the title straight after the bill."""
    h = acts.parse_heading(
        "CHAPTER 25\n\nHOUSE BILL 2122\n\nRELATING TO TAXATION OF INCOME; PROVIDING FOR RECIPROCAL "
        "AGREEMENTS.\n\nBe it enacted by the Legislature of the State of Arizona:"
    )
    assert h.title_text == "RELATING TO TAXATION OF INCOME; PROVIDING FOR RECIPROCAL AGREEMENTS" and h.bill == "HB2122"


def test_a_lost_title_comes_from_two_agreeing_vision_readings(tmp_path):
    from azlex_tools import frontmatter

    page = "CHAPTER 41.\n\nAN ACT\n\nTo Amend Paragraph 2354 of the Revised Statutes.\n\nBe it Enacted by the Legislature"
    for reader, text in (
        ("glm-ocr", "CHAPTER 40.\n\nAN ACT\n\nOther.\n\n" + page),
        ("deepseek-ocr-2", page.replace("Paragraph", "Paragraph ")),
    ):
        (tmp_path / "252871").mkdir(exist_ok=True)
        (tmp_path / "252871" / f"p0143.{reader}.md").write_text(frontmatter.dump({"reader": reader}) + text)
    assert acts.reading_title("252871", 143, "41", root=tmp_path) == "To Amend Paragraph 2354 of the Revised Statutes"
    (tmp_path / "252871" / "p0143.deepseek-ocr-2.md").write_text(
        frontmatter.dump({}) + "CHAPTER 41. AN ACT To Fix Salaries. Be it Enacted"
    )
    assert acts.reading_title("252871", 143, "41", root=tmp_path) is None  # the readers disagree


def test_a_lost_approval_date_comes_from_two_agreeing_readings_of_the_closing_page(tmp_path):
    from azlex_tools import frontmatter

    (tmp_path / "20911").mkdir()
    page = (
        "Sec. 4. Effective date\n\nThis act is effective from and after June 30, 1977.\n\n"
        "Approved by the Governor - May 26, 1977\n\nFiled in the Office of the Secretary of State - May 27, 1977\n\n"
        "CHAPTER 124\n\nHOUSE BILL 2001\n\nAN ACT ... Approved by the Governor - June 2, 1977"
    )
    for reader in ("glm-ocr", "deepseek-ocr-2"):
        (tmp_path / "20911" / f"p0585.{reader}.md").write_text(frontmatter.dump({"reader": reader}) + page)
    # the next act's heading ends this one: its own closing line, not the next act's
    assert acts.reading_signed("20911", 585, "123", 1977, root=tmp_path) == dt.date(1977, 5, 26)
    (tmp_path / "20911" / "p0585.deepseek-ocr-2.md").write_text(frontmatter.dump({}) + page.replace("May 26", "May 28"))
    assert acts.reading_signed("20911", 585, "123", 1977, root=tmp_path) is None  # the readers disagree
    # a short act's page also closes the act before it: read from the act's own heading
    page = "Approved March 2, 1937.\n\nCHAPTER 63\n\n(Senate Bill No. 40)\n\nAN ACT ...\n\nApproved March 17, 1937.\n"
    for reader in ("glm-ocr", "deepseek-ocr-2"):
        (tmp_path / "20911" / f"p0586.{reader}.md").write_text(frontmatter.dump({"reader": reader}) + page)
    assert acts.reading_signed("20911", 586, "63", 1937, root=tmp_path) == dt.date(1937, 3, 17)
    # read as the act's first page, which may close the act before it: without its own heading, no date
    assert acts.reading_signed("20911", 586, "63", 1937, root=tmp_path, own_heading=True) == dt.date(1937, 3, 17)
    assert acts.reading_signed("20911", 586, "64", 1937, root=tmp_path, own_heading=True) is None


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Laws 2000, chapter 404, section 12 is amended to read:", [("amend", 2000, "regular", "404", "12")]),
        (
            "Laws 1997, first special session, chapter 7, section 18, as amended by Laws 1997, second special session, chapter 2, "
            "section 10, Laws 1998, chapter 21, section 3, is amended to read:",
            [("amend", 1997, "special-1", "7", "18")],
        ),
        (
            "A. Laws 1997, chapter 79, sections 30, 31, 32 and 36 through 39 are repealed effective retroactively to April 10, 1997.",
            [("repeal", 1997, "regular", "79", s) for s in ("30", "31", "32", "36", "37", "38", "39")],
        ),
        (
            "That Sec. 8, Chap. 48, Session Laws of 1929, be and the same is hereby amended to read as follows:",
            [("amend", 1929, "regular", "48", "8")],
        ),
        (
            "Sec. 2, chapter 17, Session Laws of 1937, second special session, is amended to read:",
            [("amend", 1937, "special-2", "17", "2")],
        ),
        ("Chapter 29, Session Laws of 1933, is amended by adding section 2a:", [("add", 1933, "regular", "29", "2a")]),
        ("Chapter 13, Session Laws of 1951, First Regular Session, is repealed.", [("repeal", 1951, "regular", "13", None)]),
    ],
)
def test_a_change_to_an_earlier_session_law(text, expected):
    got = acts.session_law_changes("3", text)
    assert [(c.action, c.target_year, c.target_session, c.target_chapter, c.target_section) for c in got] == expected
    assert all(c.target_kind == "session_law" and c.section is None and c.confidence == "low" for c in got)


@pytest.mark.parametrize(
    "text",
    [
        "In addition to the appropriation made by Laws 2007, chapter 255, section 12, the sum of $100 is appropriated",
        "Laws 2001, chapter 324, section 30 and Laws 2001, chapter 349, section 4 are repealed.",  # two laws: left a mention
    ],
)
def test_a_session_law_named_in_passing_is_not_a_change_to_it(text):
    assert acts.session_law_changes("3", text) == []


def test_session_laws_in_a_delayed_repeals_lettered_subsections():
    u = acts.Unit(
        number="1",
        text="Section 1. Delayed repeals\n\nA. Title 41, chapter 14, article 6, Arizona Revised Statutes, is "
        "repealed from and after August 31, 2009.\n\nC. Laws 1997, chapter 300, section 66, as amended by Laws 1999, "
        "chapter 223, section 6, is repealed from and after December 31, 2008.\n\nD. Laws 1999, chapter 177, sections "
        "9 and 10 are repealed from and after September 30, 2004.",
    )
    acts.classify_unit(u)
    got = [
        (c.action, c.target_year, c.target_chapter, c.target_section)
        for c in acts.parse_unit_changes(u)
        if c.target_kind == "session_law"
    ]
    assert got == [("repeal", 1997, "300", "66"), ("repeal", 1999, "177", "9"), ("repeal", 1999, "177", "10")]


def test_a_renumbering_within_an_article_leaves_no_mention_of_its_sections():
    """1988 ch. 193: "Sections 3-801, ... and 3-806 ... are renumbered within title 3, chapter 6, article 1 ... as
    sections 3-802, ... and 3-807, respectively" read as six renumberings and six stray low-confidence mentions."""
    u = acts.Unit(
        number="1",
        text="Section 1. Renumber\n\nSections 3-801, 3-802 and 3-803, Arizona Revised Statutes, are "
        "renumbered within title 3, chapter 6, article 1, Arizona Revised Statutes, as sections 3-802, 3-803 and "
        "3-804, respectively.",
    )
    got = acts.parse_act("CHAPTER 193\n\nAN ACT RELATING TO AGRICULTURE.", [u]).changes
    assert sorted((c.action, c.section, c.new_number) for c in got) == [
        ("renumber", "3-801", "3-802"),
        ("renumber", "3-802", "3-803"),
        ("renumber", "3-803", "3-804"),
    ]


def test_an_added_articles_headings_printed_with_a_section_mark():
    """1978 ch. 159: "ARTICLE 12. ESCAPE\n§ 31-341. Definitions" was read as an article with no sections."""
    text = (
        "Sec. 2. Title 31, chapter 2, Arizona Revised Statutes, is amended by adding article 12, to read:\n\n"
        "ARTICLE 12. ESCAPE\n\n§ 31-341. Definitions\n\nIn this article, unless the context otherwise requires:\n\n"
        "§ 31-342. Escape; classification\n\nA person who escapes is guilty of a class 5 felony."
    )
    assert {c.section for c in _unit_changes(text) if c.action == "add"} == {"31-341", "31-342"}


def test_a_unit_that_pairs_its_renumbers_drops_a_misread_range_end():
    u = acts.Unit(
        number="2",
        text="Sec. 2. Renumber\n\nSections 13-1442 through 13-1444, Arizona Revised Statutes, are "
        "renumbered as follows: 13-1442 as 13-3921, 13-1443 as 13-3922, 13-1444 as 13-3923, 13-1484.",
    )
    got = acts.parse_act("CHAPTER 142\n\nAN ACT RELATING TO CRIMES.", [u]).changes
    assert not [c for c in got if c.action == "renumber" and not c.new_number]


def test_an_added_chapters_headings_witness_a_title_the_ocr_misread():
    """1980 ch. 249: "Titile 32, Arizona Revised Statutes, is amended by adding chapter 29" left every heading low."""
    text = (
        "Sec. 21. Titile 32, Arizona Revised Statutes, is amended by adding chapter 29, to read:\n\n"
        "CHAPTER 29. HOMEOPATHIC PHYSICIANS\n\n§ 32-2901. Definitions\n\nIn this chapter:\n\n"
        "§ 32-2904. Powers and duties\n\nA. The board shall:"
    )
    assert {(c.section, c.confidence) for c in _unit_changes(text) if c.action == "add"} == {
        ("32-2901", "high"),
        ("32-2904", "high"),
    }


def test_an_added_chapters_heading_the_ocr_read_with_a_comma():
    """Prop 211 of 2022: "16-972, Campaign media spending; ..." beside headings read the usual way is an add; a line
    opening on a citation with a comma ("16-973, Arizona Revised Statutes"), or a comma heading of another title, is
    not."""
    text = (
        "Sec. 3. Title 16, Arizona Revised Statutes, is amended by adding chapter 6.1, to read:\n\n"
        "CHAPTER 6.1. VOTERS' RIGHT TO KNOW ACT\n\n16-971. Definitions\n\nIn this chapter:\n\n"
        "16-972, Campaign media spending; transfer records\n\nA. A covered person shall:\n\n"
        "16-973, Arizona Revised Statutes, as added by this act\n\n"
        "41-1001, Definitions of another title\n\n16-974. Citizens clean elections commission"
    )
    assert sorted(c.section for c in _unit_changes(text) if c.action == "add") == ["16-971", "16-972", "16-974"]


def test_a_comma_heading_must_fit_the_numbering_around_it():
    """1977 ch. 104 sec. 12: "11-768, Weter dnprovement district defined" heads a run 11-769.01 to 11-769.03, so it is
    11-769 misread (11-768 is another section, 1976 ch. 161's); 8 is no OCR slip for 9, so it is no add at all. A
    citation run onto a line ("36-102, Laws 1990") is none either, and one read as a caption's (12-2451 under "ARTICLE
    1. GENERAL PROVISIONS") keeps the caption's basis."""
    text = (
        "Sec. 12. Title 11, chapter 5, Arizona Revised Statutes, is amended by adding article 1.3, to read:\n\n"
        "ARTICLE 1.3. ALTERNATIVE FORM OF GOVERNMENT FOR Sie \u201cRt IMPROVEMENT DISTRICTS\n\n11-768, Weter dnprovement district defined\n\nIN THIS ARTICLE\n\n"
        "11-769.01. Elected board of directors\n\nA. AT\n\n11-769.02. Compensation; expenses\n\n"
        "11-769.03. Powers and duties of an elected board"
    )
    assert sorted(c.section for c in _unit_changes(text) if c.action == "add") == ["11-769.01", "11-769.02", "11-769.03"]
    text = (
        "Sec. 3. Title 36, Arizona Revised Statutes, is amended by adding chapter 1.1, to read:\n\n"
        "36-101. Definitions\n\nAS DEFINED IN SECTION\n36-102, Laws 1990, chapter 3\n\n36-103. Powers"
    )
    assert sorted(c.section for c in _unit_changes(text) if c.action == "add") == ["36-101", "36-103"]
    text = (
        "Sec. 2. Title 12, Arizona Revised Statutes, is amended by adding chapter 15, to read:\n\n"
        "CHAPTER 15 FAMILY RESPONSIBILITY\n\nARTICLE 1. GENERAL PROVISIONS\n\n12-2451, Duties of support\n\n"
        "A. Every\n\n12-2452. Enforcement"
    )
    got = {c.section: c.basis or "" for c in _unit_changes(text) if c.action == "add"}
    assert sorted(got) == ["12-2451", "12-2452"] and acts.COMMA_HEADING not in got["12-2451"]


def test_a_comma_headings_add_keeps_its_number_against_the_acts_title():
    """1977 ch. 142's title repeals "13-282 through 13-291" and its body adds "13-2911, Interference with ...": the add
    is 13-2911, not an OCR slip for the title's 13-291."""
    chapter = "CHAPTER 142\nAN ACT\nREPEALING SECTION 13-291, ARIZONA REVISED STATUTES; ADDING CHAPTER 29.\nBe it enacted:"
    units = [
        acts.Unit(
            number="1",
            text="Section 1. Title 13, Arizona Revised Statutes, is amended by adding chapter 29, to read:\n\n"
            "CHAPTER 29. OFFENSES AGAINST PUBLIC ORDER\n\n13-2904. Disorderly conduct\n\nA. A person commits:\n\n"
            "13-2911, Interference with the peaceful conduct of educational institutions\n\nA. A person commits",
        )
    ]
    act = acts.parse_act(chapter, units)
    assert sorted(c.section or "" for c in act.changes if c.action == "add") == ["13-2904", "13-2911"]


def test_a_bare_section_number_amended_without_the_codes_name():
    """1967 ch. 58 prints "Section 3-709 is amended to read:" with no "Sec. N." label and no "Arizona Revised
    Statutes": the number is no unit label, and the line is an amendment."""
    assert acts.strip_unit_prefix("Section 3-709 is amended to read:")[1] == ""
    text = "Section 3-709 is amended to read:\n\n3-709. STATE EGG INSPECTION BOARD\n\nA. The board consists of five members."
    assert [(c.action, c.section, c.confidence) for c in _unit_changes(text)] == [("amend", "3-709", "high")]


def test_a_listed_repeal_keeps_the_version_it_names():
    """2004 ch. 148 repeals "Section 46-456, Arizona Revised Statutes, as amended by Laws 2003, chapter 212, section
    14": the 2003 act's version, while the section continues."""
    text = (
        "Section 1. Repeal\n\nThe following are repealed:\n\n1. Section 6-246, Arizona Revised Statutes, as amended by "
        "Laws 2003, chapter 212, section 1.\n\n2. Sections 14-1404 through 14-1405, Arizona Revised Statutes."
    )
    got = {c.section: c.basis for c in _unit_changes(text) if c.action == "repeal"}
    assert got["6-246"].endswith("; the version as amended by Laws 2003, chapter 212, section 1")
    assert got["14-1404"] == 'listed under "the following are repealed"'


def test_whole_titles_and_chapter_first_scopes_are_repealed():
    """1995 ch. 132 repealed titles 2, 18 and 28 (the transportation recodification); the 1950s-60s acts put the
    chapter first ("Aritcle 2, chapter 2, title 3"); repealing designations repeals no sections (1977 ch. 142)."""

    def scopes(text):
        u = acts.Unit(number="1", text=text, path=None, pages=[1])
        acts.classify_unit(u)
        return [
            (c.scope_title, c.scope_chapter, c.scope_article)
            for c in acts.parse_unit_changes(u)
            if c.action == "repeal" and not c.section
        ]

    assert scopes("Section 1. Repeal\nTitles 2, 18 and 28, Arizona Revised Statutes, are repealed.") == [
        ("2", None, None),
        ("18", None, None),
        ("28", None, None),
    ]
    assert scopes("Section 1. REPEAL. Aritcle 2, chapter 2, title 3, Arizona Revised Statutes, is repealed.") == [("3", "2", "2")]
    assert scopes("Section 1. REPEAL Chapter 13 of Title 32, Arizona Revised Statutes, is repealed.") == [("32", "13", None)]
    assert (
        scopes(
            "Sec. 186. Repeal of chapter and article designations\nThe designations of chapter 1; chapter 2, "
            "articles 1 through 3, title 13, Arizona Revised Statutes, are repealed."
        )
        == []
    )


def _scoped_changes(text):
    u = acts.Unit(number="1", text=text)
    acts.classify_unit(u)
    return [(c.action, c.section, c.scope_title, c.confidence) for c in acts.parse_unit_changes(u)]


def test_low_confidence_triage_shapes():
    # a "Repealed" caption (1973 1st S.S. ch. 3)
    assert _scoped_changes("Sec. 1. Repealed\n\nSection 15-1234, Arizona Revised Statutes, is repealed.") == [
        ("repeal", "15-1234", None, "high")
    ]
    # a compound repeal subject (1972 ch. 13)
    assert [
        c[1]
        for c in _scoped_changes(
            "Sec. 1. Repeal\n\nSections 46-273 to 46-275, inclusive, Arizona Revised Statutes, and sections 46-279 "
            "and 46-281, Arizona Revised Statutes, are repealed."
        )
    ] == ["46-273", "46-274", "46-275", "46-279", "46-281"]
    got = _scoped_changes(
        "Sec. 1. Repeal\n\nTitle 23, chapter 9, Arizona Revised Statutes, is repealed, and sections 36-661 and 36-662, "
        "Arizona Revised Statutes, are repealed."
    )
    assert ("repeal", None, "23", "high") in got and ("repeal", "36-662", None, "high") in got
    # a scope title one misread digit from the added headings (1978 ch. 103: "Title 86")
    got = _scoped_changes(
        "Sec. 1. Title 86, Arizona Revised Statutes, is amended by adding chapter 26, to read:\n\nCHAPTER 26\n\n"
        "36-2451. Definitions\n\nx\n\n36-2452. Duties\n\ny"
    )
    assert [c for c in got if c[0] == "add"] == [("add", "36-2451", "36", "high"), ("add", "36-2452", "36", "high")]


def test_embedded_sentences_and_letter_titles():
    chapter = "CHAPTER 71\nAN ACT\nAMENDING SECTION 28-425, ARIZONA REVISED STATUTES; REPEALING SECTION 28-426, ARIZONA REVISED STATUTES.\nBe it enacted:"
    # the splitter missed "Sec. 2." inside unit 1: the change is filed under unit 1, the printed label in the note
    units = [
        acts.Unit(
            number="1",
            text="Section 1. Section 28-425, Arizona Revised Statutes, is amended to read:\n\n28-425. Fees\n\n"
            "The fee is ten dollars.\n\nSec. 2. Repeal\n\nSection 28-426, Arizona Revised Statutes, is repealed.",
        )
    ]
    act = acts.parse_act(chapter, units)
    rep = [c for c in act.changes if c.section == "28-426"]
    assert [(c.act_section, c.action, c.confidence) for c in rep] == [("1", "repeal", "high")]
    basis = rep[0].basis or ""
    assert "printed as sec. 2" in basis and acts._EMBEDDED in basis
    # "36-15f" in the title is the 36-151 the act amends: no phantom title-only mention
    chapter = "CHAPTER 131\nAN ACT\nAMENDING SECTION 36-15f, ARIZONA REVISED STATUTES.\nBe it enacted:"
    act = acts.parse_act(
        chapter,
        [acts.Unit(number="1", text="Section 1. Section 36-151, Arizona Revised Statutes, is amended to read:\n\n36-151. x")],
    )
    assert [(c.action, c.section) for c in act.changes] == [("amend", "36-151")]


def test_conditional_enactment_naming_an_ars_section():
    chapter = "CHAPTER 404\nAN ACT\nAMENDING SECTION 41-1276; AMENDING TITLE 15, BY ADDING SECTION 15-711.01, ARIZONA REVISED STATUTES.\nBe it enacted:"
    units = [
        acts.Unit(number="1", text="Section 1. Section 41-1276, Arizona Revised Statutes, is amended to read:\n\n41-1276. x"),
        acts.Unit(
            number="2",
            text="Sec. 2. Title 15, chapter 7, article 1, Arizona Revised Statutes, is amended by adding section "
            "15-711.01, to read:\n\n15-711.01. y",
        ),
        acts.Unit(
            number="3",
            text="Sec. 3. Conditional enactment\n\nSection 15-711.01, Arizona Revised Statutes, as added by this "
            "act, does not become effective unless House Bill 2035 becomes law.",
        ),
    ]
    act = acts.parse_act(chapter, units, dt.date(2021, 9, 29))
    assert act.effective.kind == "general"
    assert {c.section: c.eff_kind for c in act.changes} == {"41-1276": None, "15-711.01": "conditional"}


def test_retroactivity_naming_ars_sections():
    chapter = "CHAPTER 272\nAN ACT\nAMENDING SECTION 38-881; ADDING SECTION 38-905, ARIZONA REVISED STATUTES.\nBe it enacted:"
    units = [
        acts.Unit(number="1", text="Section 1. Section 38-881, Arizona Revised Statutes, is amended to read:\n\n38-881. x"),
        acts.Unit(
            number="2",
            text="Sec. 2. Title 38, chapter 5, article 3, Arizona Revised Statutes, is amended by adding section "
            "38-905, to read:\n\n38-905. y",
        ),
        acts.Unit(
            number="3",
            text="Sec. 3. Retroactivity\n\nSection 38-905, Arizona Revised Statutes, as added by this act, is "
            "effective retroactively to July 1, 1990.",
        ),
    ]
    act = acts.parse_act(chapter, units, dt.date(1990, 9, 27))
    assert {c.section: (c.eff_kind, c.eff_date) for c in act.changes} == {
        "38-881": (None, None),
        "38-905": ("retroactive", dt.date(1990, 7, 1)),
    }
    assert acts._retroactive_sections(
        "The provisions of section 42-1472, subsection A, paragraph 1 and section 42-1473, subsection A, "
        "Arizona Revised Statutes, as amended by this act apply retroactively to taxable years"
    ) == ["42-1472", "42-1473"]
    assert not acts._retroactive_sections(
        "Sections 1 and 2 of this act and section 42-1473, Arizona Revised Statutes, apply retroactively"
    )


def test_effective_clauses_citing_earlier_laws():
    # "as amended by Laws 2007, chapter 244, section 1 and this act": the cited law is no chapter scope (2009 ch. 36)
    assert acts._retroactive_sections(
        "Section 38-745, Arizona Revised Statutes, as amended by Laws 2007, chapter 244, section 1 and this "
        "act, applies retroactively to from and after June 30, 2009."
    ) == ["38-745"]
    chapter = "CHAPTER 193\nAN ACT\nAMENDING SECTIONS 49-361 AND 12-116, ARIZONA REVISED STATUTES.\nBe it enacted:"
    units = [
        acts.Unit(number="1", text="Section 1. Section 49-361, Arizona Revised Statutes, is amended to read:\n\n49-361. x"),
        acts.Unit(number="2", text="Sec. 2. Section 12-116, Arizona Revised Statutes, is amended to read:\n\n12-116. y"),
        acts.Unit(
            number="3",
            text="Sec. 3. Effective date\n\nSection 49-361, Arizona Revised Statutes, as amended by Laws 1999, "
            "chapter 26, section 17 and this act is effective from and after December 31, 2000.",
        ),
    ]
    act = acts.parse_act(chapter, units, dt.date(2000, 7, 18))
    assert {c.section: c.eff_date for c in act.changes} == {"49-361": dt.date(2001, 1, 1), "12-116": None}
    # a "This act ..." sentence that names sections in passing dates the whole act (1983 ch. 328)
    units[2] = acts.Unit(
        number="3",
        text="Sec. 3. Effective date\n\nThis act shall take effect from and after December 31, 1983 and, "
        "notwithstanding section 49-361, Arizona Revised Statutes, as amended by this act, shall require x.",
    )
    act = acts.parse_act(chapter, units, dt.date(1983, 7, 27))
    assert (act.effective.kind, act.effective.date) == ("stated", dt.date(1984, 1, 1))


def test_act_section_ranges_in_date_clauses():
    assert acts._act_section_numbers("Sections 1, 3 and 5 through 7 of this act are effective") == ["1", "3", "5", "6", "7"]
    chapter = "CHAPTER 281\nAN ACT\nAMENDING SECTIONS 3-521 AND 3-492, ARIZONA REVISED STATUTES.\nBe it enacted:"
    units = [
        acts.Unit(number="1", text="Section 1. Section 3-492, Arizona Revised Statutes, is amended to read:\n\n3-492. x"),
        acts.Unit(number="2", text="Sec. 2. Section 3-521, Arizona Revised Statutes, is amended to read:\n\n3-521. y"),
        acts.Unit(
            number="3",
            text="Sec. 3. Delayed effective date\n\nSections 1 through 2 of this act are effective from and after "
            "December 31, 2012.",
        ),
    ]
    act = acts.parse_act(chapter, units, dt.date(2011, 7, 20))
    assert {c.section: c.eff_date for c in act.changes} == {"3-492": dt.date(2013, 1, 1), "3-521": dt.date(2013, 1, 1)}


def test_listed_and_excepting_effective_dates():
    chapter = "CHAPTER 222\nAN ACT\nAMENDING SECTIONS 32-109, 32-505 AND 32-705, ARIZONA REVISED STATUTES.\nBe it enacted:"
    units = [
        acts.Unit(number=str(i + 1), text=f"Sec. {i + 1}. Section {s}, Arizona Revised Statutes, is amended to read:\n\n{s}. x")
        for i, s in enumerate(("32-109", "32-505", "32-705"))
    ]
    units.append(
        acts.Unit(
            number="4",
            text="Sec. 4. Effective date\n\nThe following sections are effective from and after June 30, 2028:\n\n"
            "1. Section 32-109, Arizona Revised Statutes, as amended by section 1 of this act.\n\n"
            "2. Section 32-505, Arizona Revised Statutes, as amended by section 2 of this act.",
        )
    )
    act = acts.parse_act(chapter, units, dt.date(2024, 9, 14))
    assert {c.section: c.eff_date for c in act.changes} == {
        "32-109": dt.date(2028, 7, 1),
        "32-505": dt.date(2028, 7, 1),
        "32-705": None,
    }
    units[3] = acts.Unit(
        number="4",
        text="Sec. 4. Effective date\n\nExcept as provided by Laws 2003, chapter 255, section 8, as amended "
        "by this act, this act is effective from and after December 31, 2008.",
    )
    act = acts.parse_act(chapter, units, dt.date(2008, 9, 26))
    assert (act.effective.kind, act.effective.date) == ("stated", dt.date(2009, 1, 1))


def test_a_listed_effective_date_dates_only_the_act_section_each_item_names():
    # Laws 2024 ch. 222: sec. 27 amends 32-1907 from the general date; sec. 28 amends it "as amended by section 27 of
    # this act", and sec. 56 lists only "Section 32-1907 ... as amended by section 28 of this act" for June 30, 2028.
    # Applied by statute number, both versions had been dated 2028-07-01 (the 2026 compilation prints sec. 27's version
    # "Eff. until 7/1/28")
    chapter = "CHAPTER 222\nAN ACT\nAMENDING SECTIONS 32-1907 AND 32-1904, ARIZONA REVISED STATUTES.\nBe it enacted:"
    units = [
        acts.Unit(number="27", text="Sec. 27. Section 32-1907, Arizona Revised Statutes, is amended to read:\n\n32-1907. Fund"),
        acts.Unit(
            number="28",
            text="Sec. 28. Section 32-1907, Arizona Revised Statutes, as amended by section 27 of this act, is amended to "
            "read:\n\n32-1907. Fund",
        ),
        acts.Unit(number="29", text="Sec. 29. Section 32-1904, Arizona Revised Statutes, is amended to read:\n\n32-1904. Powers"),
        acts.Unit(
            number="56",
            text="Sec. 56. Effective date\n\nThe following sections are effective from and after June 30, 2028:\n\n"
            "1. Section 32-1907, Arizona Revised Statutes, as amended by section 28 of this act.\n\n"
            "2. Section 32-1904, Arizona Revised Statutes.",
        ),
    ]
    act = acts.parse_act(chapter, units, dt.date(2024, 9, 14))
    assert {(c.act_section, c.section): c.eff_date for c in act.changes} == {
        ("27", "32-1907"): None,
        ("28", "32-1907"): dt.date(2028, 7, 1),
        ("29", "32-1904"): dt.date(2028, 7, 1),  # an item naming no act section: the statute's changes
    }


def test_a_listed_effective_date_read_through_ocr_damage():
    # Laws 2021 ch. 390 sec. 43 as the volume's OCR gives it: items run together and "of this act" lost ("as amended
    # by section 5 of this “ 3. Section 13-3991 ... by section 10 of oe i) Section 13-3992")
    chapter = "CHAPTER 390\nAN ACT\nAMENDING SECTIONS 13-502 AND 13-3991, ARIZONA REVISED STATUTES.\nBe it enacted:"
    units = [
        acts.Unit(number="4", text="Sec. 4. Section 13-502, Arizona Revised Statutes, is amended to read:\n\n13-502. x"),
        acts.Unit(
            number="5",
            text="Sec. 5. Section 13-502, Arizona Revised Statutes, as amended by section 4 of this act, is amended to "
            "read:\n\n13-502. x",
        ),
        acts.Unit(number="9", text="Sec. 9. Section 13-3991, Arizona Revised Statutes, is amended to read:\n\n13-3991. y"),
        acts.Unit(
            number="10",
            text="Sec. 10. Section 13-3991, Arizona Revised Statutes, as amended by section 9 of this act, is amended to "
            "read:\n\n13-3991. y",
        ),
        acts.Unit(
            number="43",
            text="Sec. 43. Effective date\n\nThe following sections are effective from and after June 30, 2023:\n\n"
            "2. Section 13-502, Arizona Revised Statutes, as amended by section 5 of this “ 3. Section 13-3991, "
            "Arizona Revised Statutes, as amended by section 10 of oe i)\n\nis act.",
        ),
    ]
    act = acts.parse_act(chapter, units, dt.date(2021, 9, 29))
    assert {(c.act_section, c.section): c.eff_date for c in act.changes} == {
        ("4", "13-502"): None,
        ("5", "13-502"): dt.date(2023, 7, 1),
        ("9", "13-3991"): None,
        ("10", "13-3991"): dt.date(2023, 7, 1),
    }
    # Laws 2024 ch. 222 sec. 56: the statute numbers in one column, "as amended by section 28 of" in another; of a
    # statute the act amends twice, the later act section (the delayed version) takes the date
    units[4] = acts.Unit(
        number="43",
        text="Sec. 43. Effective date\n\nThe following sections are effective from and after June 30, 2023:\n\n"
        "13.\n\nthis act.\n\n14.\n\nthis act.\n\nSection 13-502,\n\nSection 13-3991,\n\nArizona Revised Statutes, "
        "Arizona Revised Statutes,\n\nas amended by section 5 of as amended by section 10 of",
    )
    act = acts.parse_act(chapter, units, dt.date(2021, 9, 29))
    assert {(c.act_section, c.section): c.eff_date for c in act.changes} == {
        ("4", "13-502"): None,
        ("5", "13-502"): dt.date(2023, 7, 1),
        ("9", "13-3991"): None,
        ("10", "13-3991"): dt.date(2023, 7, 1),
    }


def test_the_section_an_effective_date_excepts_keeps_the_general_date():
    # Laws 2022 ch. 285 sec. 13: "Except for section 15-951, Arizona Revised Statutes, as amended by this act, this act
    # is effective from and after June 30, 2023". Sec. 6's amendment of 15-951 had been dated 2023-07-01 (and the act
    # left general); sec. 7 repeals 15-951 from the same day on its own
    chapter = "CHAPTER 285\nAN ACT\nAMENDING SECTIONS 15-448 AND 15-951, ARIZONA REVISED STATUTES.\nBe it enacted:"
    units = [
        acts.Unit(number="1", text="Section 1. Section 15-448, Arizona Revised Statutes, is amended to read:\n\n15-448. x"),
        acts.Unit(number="6", text="Sec. 6. Section 15-951, Arizona Revised Statutes, is amended to read:\n\n15-951. y"),
        acts.Unit(
            number="7",
            text="Sec. 7. Delayed repeal\n\nSection 15-951, Arizona Revised Statutes, as amended by this act, is repealed "
            "from and after June 30, 2023.",
        ),
        acts.Unit(
            number="13",
            text="Sec. 13. Effective date\n\nExcept for section 15-951, Arizona Revised Statutes, as amended by this act, "
            "this act is effective from and after June 30, 2023.",
        ),
    ]
    act = acts.parse_act(chapter, units, dt.date(2022, 9, 24))
    assert (act.effective.kind, act.effective.date) == ("stated", dt.date(2023, 7, 1))
    assert {(c.act_section, c.action): (c.eff_kind, c.eff_date) for c in act.changes} == {
        ("1", "amend"): (None, None),  # the act's date
        ("6", "amend"): ("general", dt.date(2022, 9, 24)),
        ("7", "repeal"): ("stated", dt.date(2023, 7, 1)),
    }
    # Laws 2021 ch. 60 sec. 11 excepts statutes and an act section together
    units[3] = acts.Unit(
        number="13",
        text="Sec. 13. Effective date\n\nExcept for section 15-951, Arizona Revised Statutes, as amended by this act, "
        "and section 1 of this act, this act is effective from and after June 30, 2023.",
    )
    act = acts.parse_act(chapter, units, dt.date(2022, 9, 24))
    assert {(c.act_section, c.action): (c.eff_kind, c.eff_date) for c in act.changes} == {
        ("1", "amend"): ("general", dt.date(2022, 9, 24)),
        ("6", "amend"): ("general", dt.date(2022, 9, 24)),
        ("7", "repeal"): ("stated", dt.date(2023, 7, 1)),
    }


def test_delayed_amendment_in_the_operative_sentence():
    u = acts.Unit(
        number="20",
        text="Sec. 20. Section 35-902, Arizona Revised Statutes, as amended by section 19 of this act, is amended "
        "effective from and after December 31, 2016, to read:\n\n35-902. Allocation",
    )
    acts.classify_unit(u)
    assert [(c.action, c.section, c.eff_kind, c.eff_date) for c in acts.parse_unit_changes(u)] == [
        ("amend", "35-902", "stated", dt.date(2017, 1, 1))
    ]
    assert acts._act_section_numbers(
        "Section 15-213.01, Arizona Revised Statutes, as amended by section 4 of this act and section "
        "34-201, Arizona Revised Statutes, as amended by section 7 of this act are effective"
    ) == ["4", "7"]


def test_conditional_clauses_on_a_prescribed_date():
    # "becomes effective on the date prescribed by ... but only on the occurrence of the condition" (2019 ch. 163)
    assert acts._conditional_sections(
        "Section 42-6004, Arizona Revised Statutes, as amended by Laws 2018, chapter 17, section 1, chapter "
        "249, section 6, chapter 263, section 3 and chapter 341, section 2 and this act, becomes effective on "
        "the date prescribed by Laws 2018, chapter 263, section 5 but only on the occurrence of the condition."
    ) == ["42-6004"]
    assert acts._conditional_sections(
        "Section 15-901, Arizona Revised Statutes, as amended by Laws 2015, first special session, chapter 1, "
        "section 1 and by this act, does not become effective unless Proposition 123 passes."
    ) == ["15-901"]
    assert acts._conditional_sections(
        "Section 42-6105.01, Arizona Revised Statutes, as added by this act, is effective only if the "
        "qualified electors approve the extension."
    ) == ["42-6105.01"]
    assert acts._conditional_sections("This act does not become effective unless Senate Bill 1299 becomes law.") == []


def test_proposition_108_acts_take_effect_on_signature():
    chapter = "CHAPTER 80\nAN ACT\nAMENDING SECTION 42-5061, ARIZONA REVISED STATUTES.\nBe it enacted:"
    units = [
        acts.Unit(number="1", text="Section 1. Section 42-5061, Arizona Revised Statutes, is amended to read:\n\n42-5061. x"),
        acts.Unit(
            number="2",
            text="Sec. 2. Requirements for enactment; two-thirds vote\n\nPursuant to article IX, section 22, Constitution "
            "of Arizona, this act is effective only on the affirmative vote of at least two-thirds of the members of "
            "each house of the legislature and is effective immediately on the signature of the governor or, if the "
            "governor vetoes this act, on the subsequent affirmative vote of at least three-fourths of the members.\n\n"
            "Approved by the Governor April 28, 2008.",
        ),
    ]
    act = acts.parse_act(chapter, units, dt.date(2008, 9, 26))
    assert (act.effective.kind, act.effective.date) == ("emergency", dt.date(2008, 4, 28))


def test_emergency_not_enacted_and_emergency_topics():
    chapter = "CHAPTER 9\nAN ACT\nAMENDING SECTION 41-1026, ARIZONA REVISED STATUTES.\nBe it enacted:"
    amend = acts.Unit(number="1", text="Section 1. Section 41-1026, Arizona Revised Statutes, is amended to read:\n\n41-1026. x")
    for heading in ("Emergency [Emergency Not Enacted]", "Emergency [Not enacted}", "Emergency LEmergency Not Enacted]"):
        units = [
            amend,
            acts.Unit(
                number="2",
                text=f"Sec. 2. {heading}\n\nThis act is an emergency measure that is necessary to preserve "
                "the public peace, health or safety.\n\nApproved by the Governor April 2, 1999.",
            ),
        ]
        assert acts.parse_act(chapter, units, dt.date(1999, 8, 6)).effective.kind == "general", heading
    u = acts.Unit(
        number="3", text="Sec. 3. Emergency rules\n\nThe department may adopt emergency rules pursuant to section 41-1026."
    )
    acts.classify_unit(u)
    assert u.kind != "emergency"
    u = acts.Unit(number="3", text="Sec. 3. Emergency\n\nThis act is an emergency measure.")
    acts.classify_unit(u)
    assert u.kind == "emergency"
    u = acts.Unit(
        number="3",
        text="Sec. 3. Emergency clause, To preserve the public peace, health and safety, it is necessary that this "
        "act shall become immediately operative.",
    )
    acts.classify_unit(u)
    assert u.kind == "emergency"


def test_emergency_clause_outside_its_own_unit():
    chapter = (
        "CHAPTER 203\nAN ACT\nCONSENTING TO THE SALE OF LAND.\nBe it enacted:\n\n1. That the state consents to the sale.\n\n"
        "3. That this act is an emergency measure that is necessary to preserve the public peace, health or safety and is "
        "operative immediately as provided by law.\n\nApproved by the Governor April 9, 2021."
    )
    act = acts.parse_act(chapter, [], dt.date(2021, 9, 29))
    assert (act.effective.kind, act.effective.date) == ("emergency", dt.date(2021, 4, 9))


def test_promoted_shapes():
    # the verb lost to OCR, the quoted heading restating the number (1972 ch. 110)
    assert _scoped_changes(
        "Sec. 24. Section 32-2153, Arizona Revised Statutes, is amet. lei. *9 read:\n\n32-2153. Fees\n\nx"
    ) == [("amend", "32-2153", None, "high")]
    # an added article whose quoted text opens with its caption (1997 ch. 150)
    got = _scoped_changes(
        "Sec. 86. Title 42, chapter 5, Arizona Revised Statutes, is amended by adding article 2, to read:\n\n"
        "ARTICLE 2. TRANSACTION PRIVILEGE CLASSIFICATIONS\n\nx"
    )
    assert ("add_article", None, "42", "high") in got
    # three headings of one title outvote the unit's title (1980 ch. 248)
    got = _scoped_changes(
        "Sec. 4. Title 43, chapter 16, Arizona Revised Statutes, is amended by adding a new chapter 16, to read:\n\n"
        "CHAPTER 16\n\n32-1701. Definitions\n\nx\n\n32-1702. Board\n\ny\n\n32-1703. Fees\n\nz"
    )
    assert [c for c in got if c[0] == "add"] == [("add", s, "32", "high") for s in ("32-1701", "32-1702", "32-1703")]
    # a whole chapter transferred is a scoped renumber; so is each of several articles
    got = _scoped_changes(
        "Sec. 5. Title 9, chapter 6, Arizona Revised Statutes, is transferred and renumbered for placement in "
        "title 48, Arizona Revised Statutes, as chapter 4."
    )
    assert got == [("renumber", None, "9", "high")]
    got = _scoped_changes(
        "Sec. 2. Title 41, chapter 4, articles 2, 2.1 and 3, Arizona Revised Statutes, are transferred for "
        "placement in title 38, chapter 4, Arizona Revised Statutes."
    )
    assert got == [("renumber", None, "41", "high")] * 3
    # a quoted heading ending in a comma ("33-1413, Terms") is a heading, a citation is not
    assert acts._quoted_heading("33-1413", "33-1413, Terms of the lease") and not acts._quoted_heading(
        "33-1413", "Section 33-1413, Arizona Revised Statutes, is amended"
    )


@pytest.mark.parametrize(
    "unit,expected",
    [
        # Laws 1960, ch. 120, sec. 8
        ("Sec. 8. Effective date\n\nThe provisions of this act shall become effective on July 1, 1961.", dt.date(1961, 7, 1)),
        # Laws 1984, ch. 104, sec. 5: the heading "Delayed effective date"
        ("Sec. 5. Delayed effective date\n\nThis act is effective from and after December 31, 1984.", dt.date(1985, 1, 1)),
    ],
)
def test_an_act_level_effective_date_in_older_wording(unit, expected):
    units = [acts.classify_unit(acts.Unit(number="8", kind="", text=unit))]
    eff = acts.parse_effective(units, dt.date(1984, 8, 3), None, [])
    assert (eff.kind, eff.date) == ("stated", expected)


def test_an_older_emergency_clause_under_a_misread_heading():
    # Laws 1976, ch. 11, sec. 3: the heading read as "Emergenc", so the unit is not cut as an emergency clause
    text = (
        "Sec. 3. Emergenc\n\nTo preserve the public peace, health and safety it is necessary that this act become immediately"
        " operative. It is therefore declared to be an emergency measure, to take effect as provided by law."
    )
    units = [acts.Unit(number="3", kind="other", text=text)]
    eff = acts.parse_effective(units, dt.date(1976, 9, 23), dt.date(1976, 4, 20), [])
    assert (eff.kind, eff.date) == ("emergency", dt.date(1976, 4, 20))
    # Laws 1976, ch. 13: the margin's line numbers run into the clause
    numbered = text.replace("to be an emergency", "to be an 13 emergency")
    eff = acts.parse_effective(
        [acts.Unit(number="2", kind="other", text=numbered)], dt.date(1976, 9, 23), dt.date(1976, 4, 23), []
    )
    assert eff.kind == "emergency"


@pytest.mark.parametrize(
    "clause",
    [
        # Laws 1933, 1st S.S., ch. 1, sec. 6
        "Sec. 6. Whereas, an urgent necessity exists for the appropriation of funds ... to keep it intact and preserve the"
        " public peace, health and safety, an emergency is hereby declared to exist, and this act shall be in full force and"
        " effect from and after its passage and approval by the governor, and is hereby exempt from the provisions of"
        " referendum provided for in the Constitution of the State of Arizona.",
        # Laws 1912: "this law shall take effect"; and "should immediately go into effect"
        "Sec. 4. Whereas, this Act requires an early operation in order to preserve the public peace, health and safety,"
        " an emergency is hereby declared to exist, and this law shall take effect and be in force from and after its"
        " passage and approval by the Governor.",
        "Sec. 5. That an emergency exists which requires that this Act should immediately go into effect, in that terms of"
        " court have been abolished by the State Constitution.",
        # the act's taking effect broken by the OCR ("shail"), the referendum exemption still read
        "Sec. 7. Whereas, the immediate operation of the provisions of this Act shall become immediately operative, an"
        " emergency is hereby declared to exist, and this Act is hereby exempted fvom the operation of the referendum"
        " provisions of the State Constitution, and shail take effect.",
    ],
)
def test_the_older_emergency_wording_1912_1935(clause):
    eff = acts.parse_effective([acts.Unit(number="6", kind="other", text=clause)], None, dt.date(1933, 6, 10), [])
    assert (eff.kind, eff.date) == ("emergency", dt.date(1933, 6, 10))


def test_an_act_titled_as_declaring_an_emergency_whose_clause_was_not_read():
    # Laws 1933, 1st S.S., ch. 15: the title says so, the clause is lost to the scan
    head = (
        "CHAPTER 15 (Senate Bill No. 5) AN ACT To provide an appropriation for the use of the live stock sanitary board,"
        " for the eradication of tuberculosis in cattle; and declaring an emergency. Be it enacted by the Legislature of"
        " the State of Arizona:"
    )
    units = [acts.Unit(number="1", kind="other", text="Sec. 1. There is hereby appropriated the sum of ...")]
    eff = acts.parse_effective(units, None, dt.date(1933, 6, 26), [], chapter_text=head)
    assert (eff.kind, eff.date, eff.uncertain) == ("emergency", dt.date(1933, 6, 26), True)
    assert eff.clause and eff.clause.startswith("title: ")
    # a clause marked as failing its vote keeps the act general (Laws 1950, 1st S.S., ch. 51)
    failed = [
        acts.Unit(number="9", kind="other", text="Sec. 9. Emergency. ... (Failed to pass the House with sufficient votes.)")
    ]
    assert acts.parse_effective(failed, dt.date(1950, 6, 1), dt.date(1950, 3, 1), [], chapter_text=head).kind == "general"


def test_a_statute_about_a_declared_emergency_is_no_emergency_clause():
    # Laws 1921: a board of supervisors' emergency levy, not the act's own clause
    text = (
        "Sec. 3. If in any county such board of supervisors shall at once declare that an emergency exists, certify the"
        " same to the State Tax Commission as provided for in this Act, and petition said Commission for approval."
    )
    eff = acts.parse_effective([acts.Unit(number="3", kind="other", text=text)], dt.date(1921, 6, 9), dt.date(1921, 3, 9), [])
    assert eff.kind == "general"


@pytest.mark.parametrize(
    "after",
    [
        " (Failed to pass the House with sufficient votes to carry emergency clause.)",  # Laws 1950, ch. 51
        "",
    ],
)
def test_an_emergency_clause_that_failed_its_vote_is_not_one(after):
    heading = "Sec. 3. Emergenc Not Enacted" if not after else "Sec. 3. Emergenc"  # Laws 1984, ch. 248
    text = (
        f"{heading}\n\nTo preserve the public peace, health and safety it is necessary that this act become immediately"
        f" operative. It is therefore declared to be an emergency measure, to take effect as provided by law.{after}"
    )
    eff = acts.parse_effective([acts.Unit(number="3", kind="other", text=text)], dt.date(1984, 8, 3), dt.date(1984, 4, 20), [])
    assert eff.kind == "general"


def test_the_early_closing_lines_approved_with_a_comma_a_d_ordinal_or_this_day_of():
    one = lambda t: acts.parse_signed([acts.Unit(number="2", text=t)])
    assert one("Sec. 2. Whereas ... Constitution.\nApproved, March 14, 1913.") == dt.date(1913, 3, 14)
    assert one("Section 3. All acts ... are hereby repealed.\nApproved March 3d, 1921.") == dt.date(1921, 3, 3)
    assert one("... State Constitution.\nApproved Feb’y 3rd, 1921.") == dt.date(1921, 2, 3)
    assert one("... State Constitution.\nApproved this 24th day of March, 1925.") == dt.date(1925, 3, 24)
    assert one("... by the governor.\nApproved, February 4th, 1929.") == dt.date(1929, 2, 4)


def test_a_bill_both_readers_give_from_the_heading_page(tmp_path):
    d = tmp_path / "20952"
    d.mkdir()
    for reader, text in [
        ("glm-ocr", "CHAPTER 43\n\n(HOUSE BILL NO.32)\n\nAN ACT\n\nProposing to amend"),
        ("deepseek-ocr-2", "CHAPTER 43\n\nsub_title (HOUSE BILL NO. 32)\n\nAN ACT\n\nProposing"),
    ]:
        (d / f"p0091.{reader}.md").write_text(f"---\nreader: {reader}\n---\n{text}\n")
    assert acts.reading_bill("20952", 91, "43", root=tmp_path) == "HB32"
    (d / "p0091.deepseek-ocr-2.md").write_text("---\nreader: x\n---\nCHAPTER 43\n\n(HOUSE BILL NO. 33)\n\nAN ACT\n")
    assert acts.reading_bill("20952", 91, "43", root=tmp_path) is None
    assert acts.reading_bill("20952", 92, "43", root=tmp_path) is None  # not read


@pytest.mark.parametrize(
    "text,want",
    [
        (  # 1917 ch. 88
            "Section 1. That Paragraph 2498, of Chapter IV, Title 10, Revised Statutes of Arizona, 1913, Civil Code, be and"
            " the same is hereby amended to read as follows: 2498. Boards of Supervisors",
            [("amend", "RS1913 Civil 2498", "rs1913")],
        ),
        (  # 1919 ch. 41
            "Section 3. That Paragraphs 5547, 5548 and 5549, Title LVII, Revised Statutes of Arizona, 1913, Civil Code,"
            " entitled “Wild Animals” are hereby repealed.",
            [("repeal", f"RS1913 Civil {n}", "rs1913") for n in (5547, 5548, 5549)],
        ),
        (  # 1912 ch. 35
            "Sec. 61. That Paragraph 944, Chapter II, Title IX, Part 2, of the Penal Code, Revised Statutes of Arizona, 1901,"
            " be and the same is hereby amended to read as follows: 944. If the jury",
            [("amend", "RS1901 Penal 944", "rs1901")],
        ),
        (  # 1931 ch. 43
            "Section 35. Sec. 2158, Revised Code, 1928, is hereby amended to read as follows: Sec. 2158. SLAUGHTER HOUSE",
            [("amend", "RC1928 2158", "rc1928")],
        ),
        (  # the OCR's "1918" for 1913 (1922 ch. 35)
            "Section 71. That Paragraph 4586 of the Revised Statutes of Arizona, 1918, Civil Code, be and the same is hereby"
            " repealed.",
            [("repeal", "RS1913 Civil 4586", "rs1913")],
        ),
        (  # 1931 ch. 52
            "Section 1. Sec. 1352, Revised Code, 1928, is hereby amended by adding a paragraph to be designated Sec. 1352b,"
            " and to read as follows: Sec. 1352b. Fees",
            [("add", "RC1928 1352b", "rc1928")],
        ),
        (  # a section of an earlier act, not of the code (1915 2nd s.s. ch. 9)
            "Sec. 6. That section 6, of an act amending paragraphs 4892, 4895 and 4917, title 49, revised statutes of"
            " Arizona, 1913, civil code, so as to provide for the semi-annual payment of taxes, is hereby amended to read",
            [],
        ),
        (  # no Civil or Penal Code: the number is ambiguous
            "Section 2. That Paragraph 2394 of the Revised Statutes of Arizona, 1913, be and the same is hereby amended to read",
            [],
        ),
    ],
)
def test_amendments_of_the_codes_before_1939(text, want):
    kind = "repeal" if "repealed" in text and "amended" not in text else "amendment"
    got = acts.parse_unit_changes(acts.Unit(number="1", kind=kind, text=text))
    assert [(c.action, c.section, c.target_kind) for c in got if c.target_kind != "code"] == want


def test_a_number_out_of_a_listed_runs_order_is_marked_low():
    text = (
        "Section 13. Paragraphs 3008, 3004, 3005, 8006, 3007, 3008, 3009 of the Revised Statutes of Arizona, 1918, Civil"
        " Code, are hereby repealed."
    )
    got = {c.section: c.confidence for c in acts.parse_unit_changes(acts.Unit(number="13", kind="repeal", text=text))}
    assert got["RS1913 Civil 3005"] == got["RS1913 Civil 3009"] == "high" and got["RS1913 Civil 8006"] == "low"


@pytest.mark.parametrize(
    "text,want",
    [
        (  # 1937 ch. 36: an article amended by adding a section
            "Sec. 11. Article 3, chapter 14, Revised Code of 1928, is amended by adding section 609b: Sec. 609b. CERTIFICATE",
            [("add", "RC1928 609b", "high")],
        ),
        (  # 1937 ch. 25: a paragraph added to a section amends the section
            "Section 1. Sec. 4412 revised code of 1928 is amended by adding new paragraph 7 to read: 7. No person engaged",
            [("amend", "RC1928 4412", "high")],
        ),
        (  # 1939 ch. 28: the added section's heading reads another number, so one of the two is misread
            "Sec. 7. Chapter 24, article 5, Revised Code of 1928, is amended by adding section 1438a: Sec. 1488a. DEATH",
            [("add", "RC1928 1438a", "low")],
        ),
        (  # 1935 ch. 108: "Sec," for "Sec."
            "Sec. 13. Sec, 1434, Revised Code of 1928, is hereby amended to read as follows: Sec. 1434. LIEN FOR PAYMENTS",
            [("amend", "RC1928 1434", "high")],
        ),
    ],
)
def test_additions_to_the_1928_code_and_its_misreadings(text, want):
    got = acts.parse_unit_changes(acts.Unit(number="1", kind="amendment", text=text))
    assert [(c.action, c.section, c.confidence) for c in got if c.target_kind != "code"] == want


def test_heading_only_chapter_is_high():
    # 1987 ch. 2 sec. 3: the chapter's sections are moved in by renumbering sentences, none follows the heading
    u = acts.Unit(
        number="3",
        text='Sec. 3. Title 45, Arizona Revised Statutes, is amended by adding\nchapter 6, which is entitled "DAMS AND RESERVOIRS".',
    )
    acts.classify_unit(u)
    got = [(c.action, c.scope_title, c.confidence) for c in acts.parse_unit_changes(u)]
    assert got == [("add_chapter", "45", "high")], got


def test_further_amended():
    u = acts.Unit(
        number="1",
        text="Section 1. AMENDING CLAUSE. Sec. 2038, Revised Code of 1928, as amended, is hereby further amended to read as follows:\n\nSec. 2038. LIEN.",
    )
    acts.classify_unit(u)
    assert [(c.action, c.section, c.confidence) for c in acts.parse_unit_changes(u)] == [("amend", "RC1928 2038", "high")]


def test_session_law_with_legislature_named():
    for text, want in (
        ("Sec. 1. Laws of 1973, chapter 40, section 3, is amended to read:\n\nSec. 3. Text.", (1973, "regular", "40", "3")),
        ("Section 1. Sec. 3, chapter 118, Laws of 1961, twenty-fifth legislature, first regular session, is amended to read:\n\nSec. 3. Text.",
         (1961, "regular", "118", "3")),
    ):  # fmt: skip
        u = acts.Unit(number="1", text=text)
        acts.classify_unit(u)
        got = [(c.target_year, c.target_session, c.target_chapter, c.target_section) for c in acts.parse_unit_changes(u)]
        assert got == [want], got


def test_amended_so_as_to_read():
    u = acts.Unit(
        number="1",
        text="Section 1. That Paragraph 4892, Title 49, Chapter V, of the Revised Statutes of Arizona, 1913, Civil Code be amended so as to read as follows: “4892. As soon as the board of supervisors",
    )
    acts.classify_unit(u)
    assert [(c.action, c.section) for c in acts.parse_unit_changes(u)] == [("amend", "RS1913 Civil 4892")]


def test_title_change_caption_is_a_heading_change():
    # 1972 ch. 104 sec. 4 and ch. 192 sec. 20: an article's heading changed, no section amended
    for text in (
        "Sec. 4. Title change\nThe heading of title 15, chapter 10, article 5, Arizona Revised Statutes, is changed from "
        '"CITIZENSHIP AND LANGUAGE TRAINING" to "ADULT EDUCATION, CITIZENSHIP AND LANGUAGE TRAINING."',
        "Sec. 20. Title of article\nThe designation of title 41, chapter 3, article 1, Arizona Revised Statutes, is "
        'changed from "ARTICLE 1. DEPARTMENT" to "ARTICLE 1. OFFICE".',
    ):
        u = acts.classify_unit(acts.Unit(number="4", text=text))
        assert u.kind == "heading_change"
        assert acts.parse_unit_changes(u) == []


def test_session_law_misprinted_as_a_statute():
    # 1977 ch. 6 sec. 2: "Laws 1976, chapter 32, section 2, Arizona Revised Statutes, is amended to read:"
    u = acts.classify_unit(
        acts.Unit(
            number="2",
            text="Sec. 2. Laws 1976, chapter 32, section 2, Arizona Revised Statutes, is amended to read:\n\n"
            "Sec. 2. Lapsing of appropriation\nThe appropriation made in section 1 is exempt.",
        )
    )
    got = [(c.action, c.target_kind, c.target_year, c.target_chapter, c.target_section) for c in acts.parse_unit_changes(u)]
    assert got == [("amend", "session_law", 1976, "32", "2")]


def test_heading_for_title_is_a_heading_change():
    # 1977 ch. 26 secs. 2-3: "The title heading for title 26 ...", "The chapter heading for title 26, chapter 2 ..."
    for text in (
        'Sec. 2. The title heading for title 26, Arizona Revised Statutes, is changed from "MILITARY AFFAIRS AND CIVIL '
        'DEFENSE" to "MILITARY AFFAIRS AND EMERGENCY SERVICES".',
        'Sec. 3. The chapter heading for title 26, chapter 2, Arizona Revised Statutes, is changed from "DISASTER '
        'PREPAREDNESS, SEARCH OR RESCUE" to "EMERGENCY SERVICES".',
    ):
        u = acts.classify_unit(acts.Unit(number="2", text=text))
        assert u.kind == "heading_change"
        assert acts.parse_unit_changes(u) == []


def test_chapter_number_misread_with_a_letter():
    # 1977 ch. 142 sec. 79: "title 13, chapter 2i" is chapter 21
    u = acts.classify_unit(
        acts.Unit(
            number="79",
            text="Sec. 79. Section 13-1072, Arizona Revised Statutes, is transferred and renumbered for placement in "
            "title 13, chapter 2i, Arizona Revised Statutes, as section 13-2107, and as so renumbered, amended to read as "
            "follows:\n\n13-2107. False statement as to financial condition",
        )
    )
    assert [(c.section, c.new_number, c.scope_chapter) for c in acts.parse_unit_changes(u)] == [("13-1072", "13-2107", "21")]


def test_added_chapter_and_articles_carry_their_numbers():
    u = acts.classify_unit(
        acts.Unit(
            number="4",
            text="Sec. 4. Title 6, Arizona Revised Statutes, is amended by adding a new chapter 5, to read:\n\n"
            "CHAPTER 5\nTHRIFT\n6-501. Definitions\nA. X.\n6-502. Y",
        )
    )
    assert [(c.scope_title, c.scope_chapter) for c in acts.parse_unit_changes(u) if c.action == "add_chapter"] == [("6", "5")]
    u = acts.classify_unit(
        acts.Unit(
            number="2",
            text="Sec. 2. Title 24, chapter 4, Arizona Revised Statutes, is amended by adding articles 1 and 1.1, to read:"
            "\n\nARTICLE 1\n24-301. Definitions\n24-302. X",
        )
    )
    got = [(c.action, c.scope_chapter, c.scope_article) for c in acts.parse_unit_changes(u) if c.section is None]
    assert got == [("add_article", "4", "1"), ("add_article", "4", "1.1")]


def test_a_heading_after_a_line_number_an_article_caption_or_a_page_header_is_an_added_section():
    """Headings the reader missed because the line holds something before them: the OCR's line number (1977 ch. 142
    sec. 39, "27 13-107. Time limitations"), the article's caption in capitals (1965 ch. 27 sec. 3, "ARTICLE 2. VOTING
    RIGHTS 41-1421. VOTING RIGHTS") and the running page header (1974 ch. 200 sec. 4, "1126 CH—200 LAWS OF ARIZONA
    41-2062. Standard weights and measures"). Each only adds a section: the headings read before stay."""

    def added(text: str) -> list[str]:
        u = acts.classify_unit(acts.Unit(number="1", text=text))
        return [c.section for c in acts.parse_unit_changes(u) if c.action == "add" and c.section]

    assert added(
        "Sec. 39. Title 13, Arizona Revised Statutes, is amended by adding a new chapter 1, to read:\n\nCHAPTER 1\nGENERAL"
        " PROVISIONS\n13-106. Classes A. X.\n\n26 TO BE PAID BY THE STATE.\n\n27 13-107. Time limitations 28 A. Y.\n"
        "13-109. Venue Z."
    ) == ["13-106", "13-109", "13-107"]
    assert "41-1421" in added(
        "Sec. 3. Title 41, chapter 9, Arizona Revised Statutes, is amended by adding articles 1 and 2, to read:\n\nARTICLE 1."
        " GENERAL\n41-1401. Definitions X.\n\nARTICLE 2. VOTING RIGHTS 41-1421. VOTING RIGHTS\n\nA citizen Y."
    )
    assert "41-2062" in added(
        "Sec. 4. Title 41, Arizona Revised Statutes, is amended by adding chapter 15, to read:\n\nCHAPTER 15\nWEIGHTS\n"
        "41-2061. Definitions X.\n\nCHAPTER. 1126 CH—200 LAWS OF ARIZONA 41-2062. Standard weights and measures Y."
    )
    # a citation that ends a sentence is no heading ("... PURSUANT TO SECTION 41-1279. THE REPORT")
    assert "41-1279" not in added(
        "Sec. 1. Title 41, chapter 7, Arizona Revised Statutes, is amended by adding article 10, to read:\n\nARTICLE 10."
        " AUDITS\n41-1351. Audit X ESTABLISHED PURSUANT TO SECTION 41-1279. THE REPORT SHALL Y."
    )


def test_a_heading_read_after_a_line_number_stays_out_of_the_titles_pairing():
    """1977 ch. 142: the title cites 13-1003, 13-1863 and 13-293. Sec. 59's 13-1003, read after the OCR's line number,
    is the act's; it does not take 13-1003 from sec. 72's body number 13-1803 (which then paired with 13-1863), and sec.
    91's 13-2903 is no second candidate beside sec. 118's 13-1293 for 13-293: the review rows of those pairings apply."""
    chapter = (
        "CHAPTER 142\nAN ACT\nRELATING TO CRIMES; AMENDING SECTIONS 13-1003, 13-1863 AND 13-293, ARIZONA REVISED STATUTES."
        "\nBe it enacted:"
    )
    units = [
        acts.Unit(
            number="59",
            text="Sec. 59. Title 13, Arizona Revised Statutes, is amended by adding chapter 10, to read:\n\nCHAPTER 10\n"
            "PREPARATORY OFFENSES\n13-1001. Attempt X.\n\n27 13-1003. Conspiracy Y.",
        ),
        acts.Unit(
            number="72",
            text="Sec. 72. Title 13, Arizona Revised Statutes, is amended by adding chapter 18, to read:\n\nCHAPTER 18\n"
            "GAMBLING\n13-1803. Unlawful use of means Z.",
        ),
        acts.Unit(
            number="91",
            text="Sec. 91. Title 13, Arizona Revised Statutes, is amended by adding chapter 29, to read:\n\nCHAPTER 29\n"
            "OFFENSES AGAINST PUBLIC ORDER\n13-2901. Definitions X.\n\n12 13-2903. Riot Y.",
        ),
        acts.Unit(
            number="118",
            text="Sec. 118. Section 13-1293, Arizona Revised Statutes, is amended to read:\n\n13-1293. Search W.",
        ),
    ]
    got = {(c.act_section, c.action, c.section, c.confidence) for c in acts.parse_act(chapter, units).changes}
    assert {("59", "add", "13-1003", "high"), ("72", "add", "13-1003", "low"), ("118", "amend", "13-293", "low")} <= got
    assert ("", "mention", "13-1863", "low") in got and ("91", "add", "13-2903", "high") in got


def test_paired_renumbers_keep_their_placement():
    # 1977 ch. 142 sec. 158: the pairs "13-1671 as 13-4011, ..." placed in title 13, chapter 38, article 16
    text = (
        "Sec. 158. Sections 13-1671 through 13-1673, Arizona Revised Statutes, are transferred for placement in title 13, "
        "chapter 38, article 16, Arizona Revised Statutes, and each section renumbered, the former number being succeeded "
        "by the latter, section 13-1671 as 13-4011, 13-1672 as 13-4012 and 13-1673 as 13-4013."
    )
    act = acts.parse_act("CHAPTER 142\nH.B. 2054\nAN ACT\nBe it enacted:", [acts.Unit(number="158", text=text)])
    got = {(c.section, c.new_number, c.scope_chapter, c.scope_article) for c in act.changes if c.action == "renumber"}
    assert got == {("13-1671", "13-4011", "38", "16"), ("13-1672", "13-4012", "38", "16"), ("13-1673", "13-4013", "38", "16")}


def test_a_section_renumbered_and_as_so_renumbered_amended_is_both():
    # 1977 ch. 142, sec. 118: the act moves the section and changes its wording, under its new number
    from azlex_tools.session_laws import acts

    def changes(text):
        u = acts.Unit(number="118", text=text)
        acts.classify_unit(u)
        return [(c.action, c.section, c.new_number) for c in acts.parse_unit_changes(u)]

    both = (
        "Sec. 118. Section 13-1293, Arizona Revised Statutes, is transferred and renumbered for placement in title 13,"
        " chapter 38, article 4, Arizona Revised Statutes, as section 13-3833, and as so renumbered, is amended to read:"
        "\n\n13-3833. Arrest and hearing; duty of officer\n\nText of it."
    )
    assert changes(both) == [("renumber", "13-1293", "13-3833"), ("amend", "13-3833", None)]
    moved = "Sec. 118. Section 41-2372, Arizona Revised Statutes, is renumbered as section 41-2377."
    assert changes(moved) == [("renumber", "41-2372", "41-2377")]


def test_a_closing_parenthesis_after_a_section_number_is_not_a_misread_one():
    # "(as defined in section 13-1105) and" made 13-11051; "15-95), to read" stays 15-951
    assert "13-1105)" in acts.repair_citation("a dangerous offense (as defined in section 13-1105) and")
    assert "47-6103)" in acts.repair_citation("(see section 47-6103).")
    assert "15-951," in acts.repair_citation("Section 15-95), to read")
    assert acts.repair_citation("1,000 | 2,000") == "1,000 | 2,000"
    assert "32-1923.01" in acts.repair_citation("Section 32-1923.0| is amended")
    # the compiled statutes are digital text: only a number broken at a line's end is joined
    got = {c.section for c in acts.cites_in("as defined in section 13-1105) and under section 45- 615.", ocr=False)}
    assert got == {"13-1105", "45-615"}


def test_a_long_list_of_sections_before_a_number_is_read_quickly():
    # 2013 ch. 129 sec. 16's window backtracked for seconds, a four-number list for minutes
    import time

    for w in ("ng sections 28-5101.01, 28-5101.02 and 28-5101.03, to read: ",
              "sections 28-5101.01, 28-5101.02, 28-5101.03 and 28-5101.04, to read: "):  # fmt: skip
        t = time.perf_counter()
        acts._CITE_WORDS_BEFORE.search(w)
        assert time.perf_counter() - t < 1.0  # seconds or minutes when it backtracked; a loaded CI machine can take tens of ms


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("the hearing (A.R.S. § 41-1092). The board", ["41-1092"]),  # an abbreviation's stop inside the parenthesis
        ("as provided (sec. 13-1105) and", ["13-1105"]),
        ("(e.g. section 13-1105) and", ["13-1105"]),
        ("an offense (as defined in\nsection 13-1105) and", ["13-1105"]),  # a line break inside it
        ("Section 15-95), Arizona Revised Statutes, is amended to read:", ["15-951"]),  # the 1 OCR misread
        (
            "Sec. 165. Sections 13-180), 13-1802 and 13-1804, Arizona Revised Statutes, are repealed.",
            ["13-1801", "13-1802", "13-1804"],
        ),
        ("as provided by section 38-49) shall, in the", ["38-491"]),  # "section" before it
        ("§ 43-50). When taxes are payable", ["43-501"]),
        ("(amendment to project No. 10-74) 33,475.00", []),  # a project's number, no section
        ("Section 32-1923.0 | is amended", ["32-1923.01"]),
    ],
)
def test_a_closing_parenthesis_is_a_misread_one_only_in_a_citation(text, want):
    assert sorted(c.section for c in acts.cites_in(text)) == want


def test_a_parenthesis_outside_a_citation_is_left_as_printed():
    for text in ("under paragraph 1) and", "Item 3) shall", "(Laws 1995, ch. 5, sec. 3) is repealed"):
        assert acts.repair_citation(text) == text


@pytest.mark.parametrize(
    "line, section, basis",
    [
        # 2019 ch. 233 sec. 2: the 1 of "section 1" read as I
        (
            "Section 33-1228, Arizona Revised Statutes, as amended by Laws 2018, chapter 235, section I, is repealed.",
            "33-1228",
            "as amended by Laws 2018, chapter 235, section 1",
        ),
        # 1997 ch. 15 sec. 14: a stray letter after "as"
        (
            "Section 45-852.01, Arizona Revised Statutes, as s amended by Laws 1996, chapter 308, section 13, is repealed.",
            "45-852.01",
            "as amended by Laws 1996, chapter 308, section 13",
        ),
    ],
)
def test_a_version_named_through_ocr_noise_is_the_basis(line, section, basis):
    u = acts.Unit(number="2", text="Sec. 2. Repeal\n\n" + line)
    acts.classify_unit(u)
    assert [(c.action, c.section, c.basis) for c in acts.parse_unit_changes(u)] == [("repeal", section, basis)]


def test_a_version_this_act_made_named_by_its_section_is_the_basis():
    """Laws 1983, ch. 176, sec. 4: "Section 8-533, Arizona Revised Statutes, as amended by section 1 of this act, is
    repealed from and after August 31, 1985." The act's own version: the store reads it as "by this act"."""
    from azlex_mcp import store

    u = acts.Unit(
        number="4",
        text="Sec. 4. Delayed repeal\n\nSection 8-533, Arizona Revised Statutes, as amended by section 1 of this act, is "
        "repealed from and after August 31, 1985.",
    )
    acts.classify_unit(u)
    [c] = acts.parse_unit_changes(u)
    assert (c.action, c.section, c.basis) == ("repeal", "8-533", "as amended by section 1 of this act")
    rep = {"year": 1983, "session_slug": "s", "chapter": "176", "action": "repeal", "basis": c.basis, "effective": "1985-09-01"}
    amend = {**rep, "action": "amend", "basis": None, "effective": "1983-07-27"}
    assert store._own_temporary_section(rep, [amend, rep]) and store._REPEAL_NOT_EVIDENCE.search(c.basis or "")


def test_a_section_label_whose_word_the_ocr_lost_is_printed_in_the_note():
    """Laws 1988, ch. 5 prints sec. 2 as ".. 2. Section 41-2373, ..." inside unit 1's text, and the splitter cut units 1
    and 3: the note names the printed sec. 2. A bare "38." inside unit 2 (units 2 and 3 cut) is no section label."""
    units = [
        acts.Unit(
            number="1",
            text="Section 1. Section 41-2365, Arizona Revised Statutes, is amended to\n\n41-2365. Schedule for termination "
            "July 1, 1988\n\n17. The law anforcement merit system council.\n\n.. 2. Section 41-2373, Arizona Revised "
            "Statutes, is amended to\n\noc PEFFFEF\n\nread: 41-2373. Schedule for termination of statutes January 1, 1989",
        ),
        acts.Unit(number="3", text="Sec. 3. Emergency\n\nTo preserve the public peace, health and safety ..."),
    ]
    [c] = acts._embedded_changes(units)
    assert (c.act_section, c.section) == ("1", "41-2373") and "printed as sec. 2," in (c.basis or "")
    units[0].number, units[1].number = "2", "3"
    units[0].text = units[0].text.replace(".. 2. Section 41-2373", "38. Section 41-2373")
    assert all("printed as sec." not in (c.basis or "") for c in acts._embedded_changes(units))


@pytest.mark.parametrize("word", ["articie", "articla", "articTe"])
def test_an_article_word_the_ocr_garbled_still_scopes_a_repeal(word):
    """Laws 1988, ch. 290, sec. 6: "Title 30, chapter 4, articie 5, Arizona Revised Statutes, is repealed." The article,
    not the whole chapter."""
    unit = acts.Unit(
        number="6", text=f"Sec. 6. Repeal\n\nA. Title 30, chapter 4, {word} 5, Arizona Revised Statutes, is repealed."
    )
    (c,) = [c for c in acts.parse_act("", [unit], None).changes if c.action == "repeal"]
    assert (c.scope_title, c.scope_chapter, c.scope_article) == ("30", "4", "5")


def test_a_list_of_articles_the_ocr_garbled_is_left_as_it_was_read():
    """Laws 1985, ch. 190, sec. 7: "Title 11, chapter 5, articTés 1, 1.1, 1.2 and 1.3 ... are transferred": a list the
    parser does not read as one, left alone."""
    text = (
        "Sec. 7. Transfer and renumber\n\nTitle 11, chapter 5, articTés 1, 1.1, 1.2 and 1.3, Arizona Revised Statutes, are"
        " transferred and renumbered for placement in title 48, Arizona Revised Statutes, as chapter 6."
    )
    assert "articTes 1, 1.1" in acts.repair_citation(text)  # accents stripped; the list left
    assert "chapter 4, article 5," in acts.repair_citation("Title 30, chapter 4, articie 5, Arizona Revised Statutes")


def _scope_rows(text: str) -> list[tuple]:
    act = acts.parse_act("", [acts.Unit(number=text.split(".")[1].strip(), text=text)], None)
    return sorted(
        (c.action, c.scope_title, c.scope_chapter, c.scope_article)
        for c in act.changes
        if not c.section and c.action in ("repeal", "renumber", "add_chapter", "add_article", "mention")
    )


def test_a_list_of_articles_transferred_is_one_scope_row_each():
    """Laws 1985, ch. 190, sec. 7 ("articTés" as the OCR read it): the four articles, not the whole of chapter 5
    (article 2 went to chapter 7 by sec. 8)."""
    rows = _scope_rows(
        "Sec. 7. Transfer and renumber\n\nTitle 11, chapter 5, articTés 1, 1.1, 1.2 and 1.3, Arizona Revised Statutes, are"
        " transferred and renumbered for placement in title 48, Arizona Revised Statutes, as chapter 6. The transferred"
        " sections, previously included in title 11, chapter 5, articles 1, 1.1, 1.2 and 1.3, are renumbered for placement"
        " in title 48, chapter 6, articles 1, 2, 3 and 4."
    )
    assert rows == [("renumber", "11", "5", a) for a in ("1", "1.1", "1.2", "1.3")]


def test_a_list_restating_a_whole_chapter_another_clause_moves_keeps_the_chapter_row():
    """Laws 2016, ch. 80, sec. 3: A moves title 41, chapter 32 whole; the articles listed after restate it."""
    rows = _scope_rows(
        "Sec. 3. Transfer and renumber\n\nA. Title 41, chapter 32, Arizona Revised Statutes, is transferred and renumbered"
        " for placement in title 18, Arizona Revised Statutes, as chapter 1. Title 41, chapter 32, articles 1, 2 and 3,"
        " Arizona Revised Statutes, are transferred and renumbered for placement in title 18, chapter 1, as articles 1, 2"
        " and 3.\n\nB. Section 41-3501 is transferred and renumbered as section 18-101."
    )
    assert [r for r in rows if r[0] == "renumber"] == [("renumber", "41", "32", None)]


def test_articles_renumbered_within_their_chapter_give_no_rows():
    """Laws 2010, ch. 244, sec. 6: the sections keep their numbers."""
    rows = _scope_rows(
        "Sec. 6. Renumber\n\nTitle 11, chapter 6, articles 3 and 4, Arizona Revised Statutes, are renumbered as title 11,"
        " chapter 6, articles 5 and 6, respectively."
    )
    assert [r for r in rows if r[0] == "renumber"] == []


def test_lists_joined_in_one_repeal_are_each_read():
    """Laws 1973, ch. 146, sec. 85."""
    rows = _scope_rows(
        "Sec. 85. Repeal\n\nTitle 2, chapters 1, 2 and 4 and title 18, chapters 1, 5, 6 and 7, Arizona Revised Statutes,"
        " are repealed."
    )
    assert rows == [
        ("repeal", t, c, None)
        for t, c in (("18", "1"), ("18", "5"), ("18", "6"), ("18", "7"), ("2", "1"), ("2", "2"), ("2", "4"))
    ]


def test_chapters_added_by_a_range_are_each_read():
    """Laws 1997, ch. 150, sec. 172: "adding new chapters 11 through 19"."""
    rows = _scope_rows(
        "Sec. 172. Title 42, Arizona Revised Statutes, is amended by adding new chapters 11 through 13, to read:\n\nCHAPTER 11"
        "\n\nGENERAL\n\n42-11001. Definitions\n\nx"
    )
    assert [r for r in rows if r[0] == "add_chapter"] == [("add_chapter", "42", c, None) for c in ("11", "12", "13")]


def test_a_list_row_takes_its_own_sentences_date():
    """1984 Proposition 302, sec. 20, its subsections run together as printed: B's articles go after December 31, 1987,
    not with A's chapter after December 31, 1990."""
    unit = acts.Unit(
        number="20",
        text="Sec. 20. Delayed repeal\n\nA. Title 36, chapter 32, Arizona Revised Statutes, is repealed from and after"
        " December 31, 1990. ELECTION RESULTS B. Title 36, chapter 33, articles 2 and 3. Arizona Revised Statutes, are"
        " repealed from and after December 31, 1987.",
    )
    got = {
        (c.scope_chapter, c.scope_article): c.eff_date for c in acts.parse_act("", [unit], None).changes if c.action == "repeal"
    }
    assert got == {("32", None): dt.date(1991, 1, 1), ("33", "2"): dt.date(1988, 1, 1), ("33", "3"): dt.date(1988, 1, 1)}


def test_a_list_row_keeps_the_basis_of_the_row_it_replaces():
    """A transfer of a chapter's articles keeps the sentence the chapter row quoted (where the sections went); a list
    repeal that replaces no row has no basis; a list transfer that replaces none quotes its sentence to its end."""

    def rows(text):
        return [c for c in acts.parse_act("", [acts.Unit(number="7", text=text)], None).changes if c.listed]

    moved = rows(
        "Sec. 7. Title 11, chapter 5, articles 1, 1.1 and 1.2, Arizona Revised Statutes, are transferred and renumbered"
        " for placement in title 48, Arizona Revised Statutes, as chapter 6. The transferred sections are renumbered."
    )
    assert len(moved) == 3 and len({c.basis for c in moved}) == 1
    assert moved[0].basis and moved[0].basis.startswith("Title 11, chapter 5, articles") and "as chapter 6" in moved[0].basis
    gone = rows("Sec. 7. Title 10, chapter 1, articles 1 through 3, Arizona Revised Statutes, are repealed.")
    assert [c.scope_article for c in gone] == ["1", "2", "3"] and {c.basis for c in gone} == {None}


def test_a_chapter_number_the_ocr_misread_is_read_where_the_act_section_prints_it_in_digits():
    """1986 ch. 281, sec. 1 ("chapter ll") and 1985 ch. 190, sec. 24 ("chapter I3"): the chapter, not the whole title;
    a garbled number the act section never prints in digits stays the title."""

    def scopes(text):
        return [
            (c.scope_title, c.scope_chapter)
            for c in acts.parse_act("", [acts.Unit(number="1", text=text)], None).changes
            if not c.section
        ]

    moved = (
        "Section 1. Transfer and renumber Title 9, chapter ll, Arizona Revised Statutes, is transferred and renumbered for"
        " placement in title 35, Arizona Revised Statutes, as chapter 5. The transferred articles are renumbered with title"
        " 9, chapter 11, articles 1 and 2 becoming, respectively, title 35, chapter 5, articles 1 and 2."
    )
    assert scopes(moved) == [("9", "11")]
    assert scopes(moved.replace("title 9, chapter 11", "title 9, chapter 12")) == [("9", None)]
    # a lower-case i is not taken for a 1 ("Title 45, chapter i, article 1", 2008 ch. 216, sec. 2, printed once)
    assert scopes(moved.replace("chapter ll", "chapter i").replace("title 9, chapter 11", "title 9, chapter 1")) == [("9", None)]


@pytest.mark.parametrize(
    "line, expected",
    [
        # each section its own version (1993 ch. 112 sec. 20; ch. 131 sec. 5, the phrases set off by commas)
        (
            "Section 18-217, Arizona Revised Statutes, as amended by section 4 of this act and section 34-201, Arizona Revised"
            " Statutes, as amended by section 10 of this act are repealed from and after July 1, 1994.",
            [("18-217", "as amended by section 4 of this act"), ("34-201", "as amended by section 10 of this act")],
        ),
        (
            "Section 18-217, Arizona Revised Statutes, as amended by section 1 of this act, and section 34-201, Arizona"
            " Revised Statutes, as amended by section 3 of this act, are repealed from and after July 1, 1994.",
            [("18-217", "as amended by section 1 of this act"), ("34-201", "as amended by section 3 of this act")],
        ),
        # one phrase a list shares (1982 ch. 2 sec. 7)
        (
            "Sections 48-1031, 43-1074, Arizona Revised Statutes, and section 43-1078, Arizona Revised Statutes, as added by"
            " section 4 of this act, are repealed from and after December 31, 1987.",
            [(s, "as added by section 4 of this act") for s in ("48-1031", "43-1074", "43-1078")],
        ),
    ],
)
def test_a_repeal_gives_each_section_the_version_phrase_after_it(line, expected):
    u = acts.Unit(number="20", text="Sec. 20. Delayed repeal\n" + line)
    acts.classify_unit(u)
    got = [(c.section, c.basis) for c in acts.parse_unit_changes(u) if c.action == "repeal"]
    assert sorted(got) == sorted(expected)


def test_a_numbered_repeal_list_reads_its_chapters_articles_and_session_laws():
    # 1998 ch. 178 sec. 18: the list's lead-in dates it
    u = acts.Unit(
        number="18",
        text="Sec. 18. Delayed repeal\n\nThe following are repealed from and after October 31, 1998:\n\n1. Title 36, chapter 4,"
        " article 8, Arizona Revised Statutes.\n\n2. Title 36, chapter 10, Arizona Revised Statutes.",
    )
    acts.classify_unit(u)
    got = [(c.scope_title, c.scope_chapter, c.scope_article, c.eff_date) for c in acts.parse_unit_changes(u)]
    assert got == [("36", "4", "8", dt.date(1998, 11, 1)), ("36", "10", None, dt.date(1998, 11, 1))]
    # 2000 ch. 99 sec. 8: an article and a session law
    u = acts.Unit(
        number="8",
        text="Sec. 8. Repeal The following are repealed:\n\n1. Title 28, chapter 25, article 9, Arizona Revised Statutes.\n\n"
        "2. Laws 1999, chapter 213, section 10.",
    )
    acts.classify_unit(u)
    got = [
        (c.target_kind, c.scope_article, c.target_year, c.target_chapter, c.target_section) for c in acts.parse_unit_changes(u)
    ]
    assert got == [("ars", "9", None, None, None), ("session_law", None, 1999, "213", "10")]
