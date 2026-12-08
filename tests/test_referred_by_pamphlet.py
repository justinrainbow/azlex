"""Referred resolutions linked to their proposition by the publicity pamphlet's official title
(index.link_referred_by_pamphlet), and the referred resolutions no link ties to a result (index.unlinked_referred_resolutions).
Titles as the index holds them (the 2026-12-05 review of the release candidate)."""

import sqlite3

from azlex_tools import index

LOG = lambda *a: None  # noqa: E731
S98, S97 = "43rd-legislature-2nd-regular-session", "43rd-legislature-1st-regular-session"
S22, S21 = "55th-legislature-2nd-regular-session", "55th-legislature-1st-regular-session"
S24, S23 = "56th-legislature-2nd-regular-session", "56th-legislature-1st-regular-session"


def _con() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    for slug, year in ((S97, 1997), (S98, 1998), (S21, 2021), (S22, 2022), (S23, 2023), (S24, 2024)):
        con.execute("INSERT INTO sessions (slug, year) VALUES (?, ?)", (slug, year))
    return con


def _act(con, aid, slug, year, kind, chapter, bill, title):
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, title_text, path, effective_kind, effective_date,"
        " effective_uncertain) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'general', ?, 0)",
        (aid, slug, year, kind, chapter, bill, title, f"p/{aid}", f"{year}-09-01"),
    )


def _pamphlet(con, mid, year, number, official, passed, text=None):
    con.execute(
        "INSERT INTO pamphlet_measures (id, pamphlet_id, year, kind, language, number, is_primary, official_title,"
        " ballot_measure_year) VALUES (?, 1, ?, 'general', 'en', ?, 1, ?, ?)",
        (mid, year, number, official, year + 1),
    )
    if text:
        con.execute("INSERT INTO pamphlet_parts (pamphlet_measure_id, part, body_z) VALUES (?, 'text', ?)", (mid, index.z(text)))
    con.execute(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, passed) VALUES (?, ?, ?, ?, 1, 1, ?)",
        ("x", year + 1, number, f"{year} General", passed),
    )


def test_a_referred_resolution_is_linked_by_the_pamphlets_official_title():
    con = _con()
    # 2024's Prop 315 and S.C.R. 1012 (2024): the same title word for word; rejected, it had kept 2024's general date
    t315 = (
        "AMENDING TITLE 41, CHAPTER 6, ARTICLE 4.1, ARIZONA REVISED STATUTES, BY ADDING SECTION 41-1049; RELATING TO RULEMAKING"
    )
    _act(con, 25366, S24, 2024, "resolution", "SCR-1012", "SCR1012", t315)
    _pamphlet(con, 534, 2024, 315, t315 + ".", 0)
    # 2022's Prop 310: S.C.R. 1049's title as OCR'd, "MENDING TITLE 42" and "TIPLE 48"
    t310 = (
        "AMENDING TITLE 42, CHAPTER 5, ARTICLE 1, ARIZONA REVISED STATUTES, BY ADDING SECTION 42-5010.02; AMENDING SECTION"
        " 42-5155, ARIZONA REVISED STATUTES; AMENDING TITLE 48, CHAPTER 5, ARTICLE 1, ARIZONA REVISED STATUTES, BY ADDING"
        " SECTION 48-825; RELATING TO TAXATION BENEFITTING FIRE DISTRICTS"
    )
    _act(con, 24828, S22, 2022, "resolution", "SCR-1049", "SCR1049", t310.replace("AMENDING TITLE 42", "MENDING TITLE 42", 1).replace("TITLE 48", "TIPLE 48"))  # fmt: skip
    _pamphlet(con, 521, 2022, 310, t310 + ".", 0)
    # 2024's Prop 136: the pamphlet's OCR put "BALLOT MEASURES." first
    _act(con, 25369, S24, 2024, "resolution", "SCR-1041", "SCR1041",
         "A CONCURRENT RESOLUTION PROPOSING AN AMENDMENT TO THE CONSTITUTION OF ARIZONA; AMENDING ARTICLE IV, PART 1,"
         " SECTION 1, CONSTITUTION OF ARIZONA; RELATING TO BALLOT MEASURES")  # fmt: skip
    _pamphlet(con, 525, 2024, 136, "BALLOT MEASURES. AMENDING ARTICLE IV, PART 1, SECTION 1, CONSTITUTION OF ARIZONA; RELATING TO", 0)  # fmt: skip
    # 2024's Prop 311: alike (not the same) and the only one so, and the pamphlet's text names S.C.R. 1006
    _act(con, 25069, S23, 2023, "resolution", "SCR-1006", "SCR1006",
         "AMENDING TITLE 12, CHAPTER 1, ARTICLE 1, ARIZONA REVISED STATUTES. BY ADDING SECTION 12-116.12: REPEALING SECTION"
         " — 12-116.12, ARIZONA REVISED STATUTES: AMENDING SECTION 13-1204, ARIZONA REVISED STATUTES; AMENDING SECTION"
         " 13-1204, ARIZONA REVISED STATUTES, AS AMENDED BY SECTION 3 OF THIS RESOLUTION; AMENDING TITLE 38, CHAPTER 8")  # fmt: skip
    t311 = (
        "AMENDING TITLE 12, CHAPTER 1, ARTICLE 1, ARIZONA REVISED STATUTES, BY ADDING SECTION 12-116.12; REPEALING SECTION"
        " 12-116.12,ARIZONAREVISED STATUTES; AMENDING SECTION 13-1204, ARIZONA REVISED STATUTES; AMENDING SECTION 13-1204,"
        " AS AMENDED BY SECTION 3 OF THIS RESOLUTION; AMENDING TITLE 38, CHAPTER 8, ARIZONA REVISED STATUTES"
    )
    _pamphlet(con, 530, 2024, 311, t311, 1, "SENATE CONCURRENT RESOLUTION 1006\nBe it resolved ...")
    # 1998's Prop 102: S.C.R. 1007 returns 1997's S.C.R. 1018, whose amendment the voters saw
    _act(con, 15733, S97, 1997, "resolution", "SCR-1018", "SCR1018",
         "A CONCURRENT RESOLUTION PROPOSING AN AMENDMENT TO THE CONSTITUTION OF ARIZONA; AMENDING ARTICLE X, SECTION 7")  # fmt: skip
    _pamphlet(con, 384, 1998, 102,
              "SENATE CONCURRENT RESOLUTION 1007 REQUESTING THE SECRETARY OF STATE TO RETURN SENATE CONCURRENT RESOLUTION"
              " 1018, FORTY-THIRD LEGISLATURE, FIRST REGULAR SESSION, TO THE SENATE", 1)  # fmt: skip
    stats = index.link_referred_by_pamphlet(con, LOG)
    got = {
        r[0]: r[1:]
        for r in con.execute("SELECT id, measure_year, measure_number, measure_special, measure_link, effective_kind, effective_date FROM acts")
    }  # fmt: skip
    assert got[25366] == (2025, 315, 0, "pamphlet title", "rejected", None)
    assert got[24828] == (2023, 310, 0, "pamphlet title (OCR)", "rejected", None)
    assert got[25369][3:5] == ("pamphlet title", "rejected")
    assert got[25069] == (2025, 311, 0, "pamphlet title and number", "proclamation", "2024-11-05")
    assert got[15733] == (1999, 102, 0, "returned", "proclamation", "1998-11-03")
    assert stats["returned"] == 1
    # the pamphlet's measure takes the resolution as the act that referred it
    assert con.execute("SELECT act_id, act_link FROM pamphlet_measures WHERE id = 534").fetchone() == (25366, "referred by")


def test_alike_but_unnamed_or_one_of_two_alike_is_not_linked():
    con = _con()
    t = "AMENDING TITLE 16, CHAPTER 4, ARTICLE 8, ARIZONA REVISED STATUTES, BY ADDING SECTIONS 16-541.01 AND 16-541.02"
    _act(con, 1, S22, 2022, "resolution", "SCR-1012", "SCR1012", t + "; AMENDING SECTIONS 16-547 AND 16-548")
    _pamphlet(con, 1, 2022, 309, t + "; AMENDING SECTIONS 16-547, 16-548, 16-550 AND 16-552; RELATING TO ELECTIONS", 0)
    index.link_referred_by_pamphlet(con, LOG)
    assert con.execute("SELECT measure_number FROM acts WHERE id = 1").fetchone() == (None,)


def test_a_referred_resolution_with_no_result_linked_keeps_no_general_date():
    con = _con()
    _act(con, 1, S24, 2024, "resolution", "SCR-1040", "SCR1040",
         "A CONCURRENT RESOLUTION PROPOSING AN AMENDMENT TO THE CONSTITUTION OF ARIZONA; AMENDING ARTICLE XVIII")  # fmt: skip
    # a statutory referral, known by its text
    _act(con, 2, S24, 2024, "resolution", "HCR-2060", "HCR2060", "AMENDING TITLE 1, CHAPTER 5, ARTICLE 1")
    con.execute(
        "INSERT INTO act_units (act_id, number, body_z) VALUES (2, '9', ?)",
        (index.z("The Secretary of State shall submit this proposition to the voters at the next general election."),),
    )
    # a memorial on the federal constitution, and a resolution on an appointment: not referrals
    _act(
        con, 3, S24, 2024, "resolution", "SCR-1001", "SCR1001", "PROPOSING AN AMENDMENT TO THE CONSTITUTION OF THE UNITED STATES"
    )
    _act(con, 4, S24, 2024, "resolution", "SCR-1002", "SCR1002", "APPROVING THE REAPPOINTMENT OF THE AUDITOR GENERAL")
    assert index.unlinked_referred_resolutions(con, LOG) == 2
    got = {r[0]: r[1:] for r in con.execute("SELECT id, effective_kind, effective_date, effective_uncertain FROM acts")}
    assert got[1] == (None, None, 1) and got[2] == (None, None, 1)
    assert got[3] == ("general", "2024-09-01", 0) and got[4] == ("general", "2024-09-01", 0)


def test_a_referred_bill_named_at_the_head_of_a_cut_short_pamphlet_title_is_linked_and_takes_councils_day():
    # 2000's Prop 301 is Laws 2000, 5th special session, ch. 1 (S.B. 1007); the pamphlet's official title, as the index
    # holds it, is cut short with "..." so no title comparison can find it; Council's General Effective Dates page:
    # "(HB#2003-- 06/30/2000 SB#1007---Ballot Proposition 11/27/2000)"
    s5, s99 = "44th-legislature-5th-special-session", "44th-legislature-1st-regular-session"
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO sessions (slug, year, council_note) VALUES (?, 2000, ?)",
        (s5, "(HB#2003-- 06/30/2000 SB#1007---Ballot Proposition 11/27/2000)"),
    )
    con.execute("INSERT INTO sessions (slug, year) VALUES (?, 1999)", (s99,))
    t = "AMENDING TITLE 15, CHAPTER 1, ARTICLE 5, ARIZONA REVISED STATUTES, BY ADDING SECTION 15-154.01; AMENDING SECTION 15-185"
    _act(con, 16920, s5, 2000, "act", "1", "SB1007", t)
    con.execute("UPDATE acts SET effective_date = NULL, effective_uncertain = 1 WHERE id = 16920")
    _act(con, 16325, s99, 1999, "act", "233", "SB1007", "AMENDING SECTION 41-1092.08; RELATING TO HEARINGS")
    _act(con, 16921, s5, 2000, "act", "2", "HB2003", "MAKING APPROPRIATIONS")
    for sec in ("15-154.01", "15-185", "15-901.01", "15-910", "41-1276"):
        con.execute("INSERT INTO act_sections (act_id, action, section) VALUES (16920, 'amend', ?)", (sec,))
    con.execute("INSERT INTO act_sections (act_id, action, section) VALUES (16325, 'amend', '15-910')")
    _pamphlet(con, 411, 2000, 301,
              "SENATE BILL 1007 AN ACT... AMENDING TITLE 15, CHAPTER 9, ARTICLE 1, ARIZONA REVISED STATUTES, BY ADDING SECTION"
              " 15-901.01; AMENDING SECTION ...15-910, ARIZONA REVISED STATUTES; ... AMENDING SECTION 41- 1276, ARIZONA"
              " REVISED STATUTES, AS AMENDED BY LAWS 2000, CHAPTER 187, SECTION 8; AMENDING SECTION..", 1)  # fmt: skip
    stats = index.link_referred_by_pamphlet(con, LOG)
    assert stats["bill_and_sections"] == 1
    index.apply_council_notes(con, LOG)
    got = {
        r[0]: r[1:]
        for r in con.execute("SELECT id, measure_number, effective_kind, effective_date, effective_uncertain FROM acts")
    }
    assert got[16920] == (301, "proclamation", "2000-11-27", 0)
    assert got[16325] == (None, "general", "1999-09-01", 0)  # the 1999 S.B. 1007 changes other sections
    assert got[16921][0] is None
    note = con.execute("SELECT effective_note FROM acts WHERE id = 16920").fetchone()[0]
    assert "approved at the 2000 General election (Proposition 301" in note and "November 27, 2000" in note


def test_an_unsigned_emergency_act_takes_councils_date_where_it_is_the_governors_last_day():
    # Laws 1998, 6th special session, ch. 1 (H.B. 2001): no approval line; "Passed the House December 16, 1998. Passed
    # the Senate December 16, 1998. Filed in the Office of the Secretary of State December 22, 1998." Council gives
    # 12-28-1998 for the session: the tenth day after December 16, Sundays excepted
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    for slug, council in (
        ("43rd-legislature-6th-special-session", "1998-12-28"),
        ("43rd-legislature-5th-special-session", "1998-12-27"),
    ):
        con.execute(
            "INSERT INTO sessions (slug, year, session, sine_die, council_effective_date) VALUES (?, 1998, ?, '1998-12-16', ?)",
            (slug, slug.split("-", 2)[2].replace("-", " ").title(), council),
        )
    tail = (
        "Sec. 10. Emergency\nThis act is an emergency measure that is necessary to preserve the public peace, health or"
        " safety and is operative immediately as provided by law.\nPassed the House December 16, 1998.\nPassed the Senate"
        " December 16, 1998.\nFiled in the Office of the Secretary of State December 22, 1998."
    )
    for aid, slug in ((16092, "43rd-legislature-6th-special-session"), (2, "43rd-legislature-5th-special-session")):
        con.execute(
            "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_uncertain)"
            " VALUES (?, ?, 1998, 'act', '1', ?, 'emergency', 1)",
            (aid, slug, f"p/{aid}"),
        )
        con.execute("INSERT INTO act_units (act_id, number, body_z) VALUES (?, '10', ?)", (aid, index.z(tail)))
    assert index.date_unsigned_emergencies_by_council(con, LOG) == 1
    got = {r[0]: r[1:] for r in con.execute("SELECT id, effective_date, effective_uncertain, effective_note FROM acts")}
    assert got[16092][:2] == ("1998-12-28", 0) and "filed with the Secretary of State on December 22, 1998" in got[16092][2]
    assert got[2][:2] == (None, 1)  # Council's date is not the Governor's last day: left as it was


def test_general_appropriation_bills_council_names_take_effect_on_signing():
    # Council's General Effective Dates page, 2013's 1st special session (09-12-2013): "HB2001 and HB2008 were effective
    # immediately according to Article 4, Part 1, Subsection 3 of the Arizona Constitution concerning General
    # Appropriations."
    slug = "51st-legislature-1st-special-session"
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO sessions (slug, year, general_effective_date, council_note) VALUES (?, 2013, '2013-09-12', ?)",
        (
            slug,
            "HB2001 and HB2008 were effective immediately according to Article 4, Part 1, Subsection 3 of the Arizona"
            " Constitution concerning General Appropriations.",
        ),
    )
    for aid, chapter, bill in ((1, "1", "HB2001"), (2, "2", "HB2002"), (8, "8", "HB2008")):
        con.execute(
            "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, path, signed_date, effective_kind,"
            " effective_date, effective_uncertain) VALUES (?, ?, 2013, 'act', ?, ?, ?, '2013-06-17', 'general', '2013-09-12', 0)",
            (aid, slug, chapter, bill, f"p/{aid}"),
        )
    con.execute(
        "INSERT INTO act_sections (act_id, action, section, eff_kind, eff_date) VALUES (1, 'amend', '1-1', 'general', '2013-09-12')"
    )
    assert index.apply_council_notes(con, LOG)["general_appropriation_on_signing"] == 2
    got = {r[0]: r[1:] for r in con.execute("SELECT id, effective_kind, effective_date, effective_note FROM acts")}
    assert got[1][:2] == ("general", "2013-06-17") and got[8][:2] == ("general", "2013-06-17")
    assert '"HB2001 and HB2008 were effective immediately' in got[1][2]
    assert got[2] == ("general", "2013-09-12", None)  # not named by Council
    assert con.execute("SELECT eff_date FROM act_sections").fetchone() == ("2013-06-17",)


def test_a_general_appropriation_act_by_its_title_keeps_its_date_with_a_note():
    from azlex_mcp import store

    assert index.GENERAL_APPROPRIATION_NOTE == store.GENERAL_APPROPRIATION_NOTE
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute("INSERT INTO sessions (slug, year, general_effective_date) VALUES ('s', 1923, '1923-06-08')")
    titles = {
        # Laws 1923, ch. 77; Laws 2016, ch. 126; Laws 1995, ch. 1 (titles as printed)
        1: "MAKING APPROPRIATIONS FOR THE DIFFERENT DEPARTMENTS OF STATE, ... ENDING JUNE 30, 1925; ALL OF WHICH CONSTITUTE A"
        " GENERAL APPROPRIATION BILL FOR SAID FISCAL YEARS.",
        2: "MAKING CAPITAL OUTLAY APPROPRIATIONS FOR THE DIFFERENT DEPARTMENTS OF THE STATE AND FOR STATE INSTITUTIONS",
        3: "MAKING APPROPRIATIONS FOR THE DIFFERENT DEPARTMENTS OF THE STATE, FOR STATE INSTITUTIONS AND FOR PUBLIC SCHOOLS",
        4: "RELATING TO THE STATE TAX COMMISSION, AND EXEMPTING FROM QUARTERLY ALLOTMENT THE APPROPRIATION FOR POSTAGE",
        5: "MAKING CAPITAL OUTLAY APPROPRIATIONS FOR THE DIFFERENT DEPARTMENTS OF THE STATE",  # emergency: dated on signing
        6: "MAKING CAPITAL OUTLAY APPROPRIATIONS FOR THE DIFFERENT DEPARTMENTS OF THE STATE",  # Council's day: not the general
    }
    for aid, title in titles.items():
        kind, date = {5: ("emergency", "1923-03-01"), 6: ("general", "1923-03-02")}.get(aid, ("general", "1923-06-08"))
        con.execute(
            "INSERT INTO acts (id, session_slug, year, kind, chapter, path, title_text, effective_kind, effective_date,"
            " effective_uncertain, effective_note) VALUES (?, 's', 1923, 'act', ?, ?, ?, ?, ?, 0, ?)",
            (aid, str(aid), f"p/{aid}", title, kind, date, "Earlier note." if aid == 3 else None),
        )
    assert index.note_general_appropriations(con, LOG) == 3
    got = {r[0]: r[1] for r in con.execute("SELECT id, effective_note FROM acts")}
    assert got[1] == got[2] == index.GENERAL_APPROPRIATION_NOTE
    assert got[3] == "Earlier note. " + index.GENERAL_APPROPRIATION_NOTE
    assert got[4] is None and got[5] is None and got[6] is None
    assert con.execute("SELECT COUNT(*) FROM acts WHERE effective_date = '1923-06-08'").fetchone()[0] == 4  # no date moves
    codes = [c["code"] for c in store.get_act(con, act_id=1)["caveats"]]
    assert "general_appropriation" in codes
    assert "general_appropriation" not in [c["code"] for c in store.get_act(con, act_id=4)["caveats"]]
