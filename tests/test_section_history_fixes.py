"""Wrong facts in section histories, each from the real rows and text that showed it (review of 2026-12-05)."""

import sqlite3
import zlib

from azlex_mcp import store
from azlex_tools import index
from azlex_tools.session_laws import acts, tosa


def _council(tmp_path, year: int, slug: str, rows: list[dict]) -> None:
    session = tmp_path / str(year) / slug
    session.mkdir(parents=True, exist_ok=True)
    full = [{"note": None, "page": 1, "act_section": None, "effective": "G", **r} for r in rows]
    (session / tosa.OUT_NAME).write_text(tosa.render(slug, year, full, {"name": "t.pdf", "url": "u"}))


def _db() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    return con


S08 = "48th-legislature-2nd-regular-session"
S22 = "55th-legislature-2nd-regular-session"


def test_councils_repeal_date_goes_to_the_repeal_not_the_add(tmp_path):
    """Laws 2008, ch. 128: sec. 1 adds 15-1650.01, sec. 2 repeals it "from and after September 30, 2018"; Council lists
    "15-1650.01 add G" and "15-1650.01 repeal 10/1/18". The add had been dated 2018-10-01."""
    _council(tmp_path, 2008, S08, [{"section": "15-1650.01", "action": "add", "chapter": "128"},
                                   {"section": "15-1650.01", "action": "repeal", "chapter": "128", "effective": "10/1/18"}])  # fmt: skip
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date)"
        " VALUES (1, ?, 2008, 'act', '128', 'p', 'general', '2008-09-26')",
        (S08,),
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence, eff_kind, eff_date)"
        " VALUES (1, '1', 'add', '15-1650.01', 'ars', 'high', NULL, NULL),"
        " (1, '2', 'repeal', '15-1650.01', 'ars', 'high', 'stated', '2018-10-01')"
    )
    index.reconcile_with_council(con, tmp_path, lambda _: None)
    got = {r[0]: r[1:] for r in con.execute("SELECT action, eff_kind, eff_date FROM act_sections")}
    assert got == {"add": (None, None), "repeal": ("stated", "2018-10-01")}  # the act's day after September 30, as Council's
    events = [dict(e) for e in con.execute("SELECT * FROM events WHERE section = '15-1650.01'")]
    assert len(events) == 2
    rep = store._repealed_after(events)  # the act's own delayed repeal ends the section
    assert rep is not None and rep["action"] == "repeal"


def _act_2022_330(con):
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date, title_text)"
        " VALUES (1, ?, 2022, 'act', '330', 'p', 'general', '2022-09-24', 'AMENDING TITLE 36, ARIZONA REVISED STATUTES,"
        " BY ADDING CHAPTER 16; REPEALING TITLE 36, CHAPTER 16, ARIZONA REVISED STATUTES')",
        (S22,),
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, scope_title, scope_chapter, target_kind,"
        " confidence, eff_kind, eff_date, basis) VALUES"
        " (1, '2', 'add', '36-1802', '36', NULL, 'ars', 'high', NULL, NULL, NULL),"
        " (1, '2', 'add_chapter', NULL, '36', '16', 'ars', 'high', NULL, NULL, 'chapter 16'),"
        " (1, '3', 'repeal', NULL, '36', '16', 'ars', 'high', 'stated', '2026-12-31', 'as added by this act')"
    )


def test_an_acts_own_delayed_chapter_repeal_is_the_sections_end(tmp_path):
    """Laws 2022, ch. 330: sec. 2 adds title 36, chapter 16 (36-1802); sec. 3 repeals the chapter "as added by this act
    ... from and after December 31, 2026". The add had taken Council's 1/1/27 and the repeal had not shown."""
    _council(tmp_path, 2022, S22, [{"section": "36-1802", "action": "add", "chapter": "330", "act_section": "2"},
                                   {"section": "36-1802", "action": "repeal", "chapter": "330", "act_section": "3",
                                    "effective": "1/1/27"}])  # fmt: skip
    con = _db()
    _act_2022_330(con)
    stats = index.reconcile_with_council(con, tmp_path, lambda _: None)
    assert [tuple(r) for r in con.execute("SELECT eff_date FROM act_sections WHERE section = '36-1802'")] == [(None,)]
    assert stats["scope_repeal"] == 1 and stats["added"] == 0
    assert con.execute("SELECT matched FROM council_sections WHERE action = 'repeal'").fetchone()[0] == "scope repeal"
    events = store.get_section_history(con, "36-1802")["result"]["events"]
    assert [(e["action"], e["effective"]) for e in events] == [("add", "2022-09-24"), ("repeal", "2026-12-31")]
    assert "where the act itself places 36-1802" in events[1]["basis"]


def test_a_repeal_and_reenactment_on_one_day_is_not_the_sections_end():
    con = _db()
    _act_2022_330(con)
    con.execute("UPDATE act_sections SET eff_date = NULL, eff_kind = NULL WHERE action = 'repeal'")
    events = store.get_section_history(con, "36-1802")["result"]["events"]
    assert [e["action"] for e in events] == ["add"]


def test_an_acts_delayed_repeal_of_the_chapter_holding_a_section_it_amends_is_the_sections_end():
    """Laws 2021, ch. 390: sec. 31 amends 31-501; sec. 33 repeals title 31, chapter 4 "from and after June 30, 2023". The
    compilations place 31-501 in chapter 4."""
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date)"
        " VALUES (1, '55th-legislature-1st-regular-session', 2021, 'act', '390', 'p', 'general', '2021-09-29')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, scope_title, scope_chapter, target_kind,"
        " confidence, eff_kind, eff_date) VALUES (1, '31', 'amend', '31-501', NULL, NULL, 'ars', 'high', NULL, NULL),"
        " (1, '33', 'repeal', NULL, '31', '4', 'ars', 'high', 'stated', '2023-06-30')"
    )
    con.execute(
        "INSERT INTO section_versions (section, title, chapter, article, compilation_year, path)"
        " VALUES ('31-501', 31, '4', '1', 2004, 'x')"
    )
    events = store.get_section_history(con, "31-501")["result"]["events"]
    assert [(e["action"], e["effective"]) for e in events] == [("amend", "2021-09-29"), ("repeal", "2023-06-30")]


def test_a_conditional_repeal_council_lists_is_added_but_is_no_repeal_yet(tmp_path):
    """Laws 2005, ch. 248: title 48, chapter 36 "is repealed from and after December 31, 2008 if the board of
    directors fails to issue bonds"; Council lists 48-6284 "repeal C". The add had been taken as the repeal."""
    slug = "47th-legislature-1st-regular-session"
    _council(tmp_path, 2005, slug, [{"section": "48-6284", "action": "add", "chapter": "248"},
                                    {"section": "48-6284", "action": "repeal", "chapter": "248", "effective": "C"}])  # fmt: skip
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date)"
        " VALUES (1, ?, 2005, 'act', '248', 'p', 'general', '2005-08-12')",
        (slug,),
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence)"
        " VALUES (1, '1', 'add', '48-6284', 'ars', 'high')"
    )
    index.reconcile_with_council(con, tmp_path, lambda _: None)
    got = {r[0]: r[1:] for r in con.execute("SELECT action, eff_kind, eff_uncertain FROM act_sections")}
    assert got == {"add": (None, 0), "repeal": ("conditional", 1)}
    events = [dict(e) for e in con.execute("SELECT * FROM events WHERE section = '48-6284'")]
    assert store._repealed_after(events) is None


def test_a_repealed_session_law_is_not_a_repeal_of_the_section_it_amended(tmp_path):
    """Laws 2012, ch. 248: "Laws 2011, chapter 281, sections 50 through 99 are repealed." Council lists "3-448 repeal
    (L11, ch 281, sec 64)"; 3-448 had been given a repeal no act makes. Laws 2021, ch. 401 sec. 4 does repeal 22-248
    "(L21, ch. 172, sec. 1)", the version that law made, and prints its number."""
    slug = "50th-legislature-2nd-regular-session"
    _council(tmp_path, 2012, slug, [{"section": "3-448", "action": "repeal", "chapter": "248", "note": "(L11, ch 281, sec 64)"},
                                    {"section": "3-108", "action": "repeal", "chapter": "248",
                                     "note": "(L11, ch 44, sec 1 & ch 281, sec 50)"}])  # fmt: skip
    s21 = "55th-legislature-1st-regular-session"
    _council(tmp_path, 2021, s21, [{"section": "22-248", "action": "repeal", "chapter": "401", "act_section": "4",
                                    "note": "(L21, ch. 172, sec. 1)"}])  # fmt: skip
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (1, ?, 2012, 'act', '248', 'p'),"
        " (2, ?, 2021, 'act', '401', 'q')",
        (slug, s21),
    )
    con.execute(
        "INSERT INTO act_units (act_id, number, body_z) VALUES (1, '1', ?), (2, '4', ?)",
        (
            index.z("Section 1. Repeal\nLaws 2011, chapter 281, sections 50 through 99 are repealed."),
            index.z(
                "Sec. 4. Repeal\nSection 22-248, Arizona Revised Statutes, as amended by Laws 2021, chapter 172, section 1, is repealed."
            ),
        ),
    )
    con.executemany(
        "INSERT INTO act_sections (act_id, act_section, action, target_kind, confidence, target_year, target_session,"
        " target_chapter, target_section) VALUES (1, '1', 'repeal', 'session_law', 'high', 2011, 'regular', '281', ?)",
        [(str(n),) for n in range(50, 100)],
    )
    stats = index.reconcile_with_council(con, tmp_path, lambda _: None)
    assert stats["session_law_repeal"] == 2 and stats["added"] == 1
    assert [tuple(r) for r in con.execute("SELECT section FROM act_sections WHERE target_kind = 'ars'")] == [("22-248",)]


ROW_1251 = (
    "| 1251 | 2006 | 67 | 1 | repeal | 41-3006.16 | high-confidence reading the other readers print otherwise, read as"
    " 41-3006.16; text layer, glm-ocr and deepseek-ocr-2 print 41-3006.26 | text layer, glm-ocr, deepseek-ocr-2: Repeal"
    " Section 41-3006.26, Arizona Revised Statutes, is repealed. | [p. 287](https://azmemory.azlibrary.gov/nodes/view/21008)"
    " | | read by machines (text layer, glm-ocr and deepseek-ocr-2 agree; no reader prints the number we read)"
    " | repeal 41-3006.26 |\n"
)
S06 = "47th-legislature-2nd-regular-session"


def test_a_machine_reading_does_not_replace_the_number_the_title_and_council_give(tmp_path):
    """Review row 1251: the readers read 2006 ch. 66's repeal (41-3006.26, on the same page 287) for ch. 67's, whose
    title is "REPEALING SECTION 41-3006.16" and whose Council row is 41-3006.16."""
    from azlex_tools.session_laws import reviewed

    p = tmp_path / "reviewed.md"
    p.write_text(
        "| # | year | chapter | act sec. | action | section as read | why | hint | page | says | settled by | corrected |\n"
        + ROW_1251
    )
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, title_text, page_first, page_last) VALUES"
        " (66, ?, 2006, 'act', '66', 'a', 'REPEALING SECTION 41-3006.26, ARIZONA REVISED STATUTES', 287, 287),"
        " (67, ?, 2006, 'act', '67', 'b', 'REPEALING SECTION 41-3006.16, ARIZONA REVISED STATUTES', 287, 288)",
        (S06, S06),
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence) VALUES"
        " (66, '1', 'repeal', '41-3006.26', 'ars', 'high'), (67, '1', 'repeal', '41-3006.16', 'ars', 'high')"
    )
    con.execute(
        "INSERT INTO council_sections (session_slug, year, section, action, chapter, effective, act_id, matched)"
        " VALUES (?, 2006, '41-3006.16', 'repeal', '67', 'G (RET)', 67, 'section')",
        (S06,),
    )
    stats = reviewed.apply(con, log=lambda *_: None, path=p)
    assert stats["machine_overruled"] == [1251] and stats["deleted"] == 0
    got = sorted(tuple(r) for r in con.execute("SELECT act_id, section FROM act_sections"))
    assert got == [(66, "41-3006.26"), (67, "41-3006.16")]
    # had the row replaced it, Council's row would no longer be matched: the build says so after the review
    con.execute("DELETE FROM act_sections WHERE act_id = 67")
    assert index.recheck_council_matches(con, lambda _: None) == 1
    assert con.execute("SELECT matched FROM council_sections").fetchone()[0] == "dropped after matching"


def test_a_council_correction_the_acts_title_contradicts_is_not_taken(tmp_path):
    """Laws 2014, ch. 123 sec. 7 amends 32-2523, as its title and text say; Council lists 35-2523, which no compilation
    holds. The index had taken Council's number."""
    slug = "51st-legislature-2nd-regular-session"
    _council(tmp_path, 2014, slug, [{"section": "35-2523", "action": "amend", "chapter": "123", "act_section": "7"}])
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, title_text) VALUES (1, ?, 2014, 'act', '123', 'p',"
        " 'AMENDING SECTIONS 32-1403, 32-1405, 32-2502, 32-2503, 32-2504, 32-2521, 32-2523 AND 32-2531, ARIZONA REVISED"
        " STATUTES; RELATING TO THE ARIZONA REGULATORY BOARD OF PHYSICIAN ASSISTANTS')",
        (slug,),
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence)"
        " VALUES (1, '7', 'amend', '32-2523', 'ars', 'high')"
    )
    stats = index.reconcile_with_council(con, tmp_path, lambda _: None)
    assert stats["kept_by_title"] == 1 and stats["corrected"] == 0 and stats["added"] == 0
    assert [tuple(r) for r in con.execute("SELECT section FROM act_sections")] == [("32-2523",)]


def test_a_change_whose_act_section_was_repealed_before_it_took_effect_never_took_effect():
    """Laws 2011, ch. 281, sec. 64 amends 3-448 from and after December 31, 2012; Laws 2012, ch. 248 (in effect August
    2, 2012): "Laws 2011, chapter 281, sections 50 through 99 are repealed." The amendment had been shown as made."""
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date) VALUES"
        " (1, '50th-legislature-1st-regular-session', 2011, 'act', '281', 'a', 'general', '2011-07-20'),"
        " (2, '50th-legislature-2nd-regular-session', 2012, 'act', '248', 'b', 'general', '2012-08-02')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence, eff_kind, eff_date)"
        " VALUES (1, '64', 'amend', '3-448', 'ars', 'high', 'stated', '2012-12-31'),"
        " (1, '12', 'amend', '3-449', 'ars', 'high', 'stated', '2012-12-31')"
    )
    con.executemany(
        "INSERT INTO act_sections (act_id, act_section, action, target_kind, confidence, target_year, target_session,"
        " target_chapter, target_section, target_act_id) VALUES (2, '1', 'repeal', 'session_law', 'high', 2011, 'regular',"
        " '281', ?, 1)",
        [(str(n),) for n in range(50, 100)],
    )
    out = store.get_section_history(con, "3-448")
    (e,) = out["result"]["events"]
    assert e["never_took_effect"] == {"by": "Laws 2012, ch. 248", "effective": "2012-08-02"}
    text = next(c["text"] for c in out["caveats"] if c["code"] == "never_took_effect")
    assert text.startswith("Laws 2011, ch. 281, sec. 64 (amend, to take effect 2012-12-31) was repealed by Laws 2012, ch. 248")
    # sec. 12 is outside the repealed sections 50 through 99
    out = store.get_section_history(con, "3-449")
    assert "never_took_effect" not in out["result"]["events"][0]
    assert "never_took_effect" not in {c["code"] for c in out["caveats"]}


def test_a_resolution_referred_to_the_voters_takes_effect_on_their_vote():
    """S.C.R. 1044 (2021) repeals 15-1825 and "The Secretary of State shall submit this proposition to the voters": it
    was Proposition 308 of the 2022 general election, approved, not law at 2021's general effective date. H.C.R. 2001
    (2010), amending 42-3372, was Proposition 302 of 2010, rejected."""
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date, measure_year,"
        " measure_number) VALUES (1, '55th-legislature-1st-regular-session', 2021, 'resolution', 'SCR-1044', 'a',"
        " 'general', '2021-09-29', 2023, 308), (2, '49th-legislature-2nd-regular-session', 2010, 'resolution', 'HCR-2001',"
        " 'b', 'general', '2010-06-15', 2011, 302)"
    )
    con.execute(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, passed) VALUES"
        " ('56th-legislature-1st-regular-session', 2023, 308, '2022 General', 1250320, 1189877, 1),"
        " ('50th-legislature-1st-regular-session', 2011, 302, '2010 General', 492060, 1142744, 0)"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence) VALUES"
        " (1, '1', 'repeal', '15-1825', 'ars', 'high'), (2, '1', 'amend', '42-3372', 'ars', 'high')"
    )
    assert index.fix_referred_resolution_effective(con, lambda _: None) == {"proclamation": 1, "proclamation_undated": 0,
                                                                            "rejected": 1}  # fmt: skip
    got = {r[0]: tuple(r)[1:] for r in con.execute("SELECT id, effective_kind, effective_date, effective_uncertain FROM acts")}
    assert got == {1: ("proclamation", "2022-11-08", 1), 2: ("rejected", None, 0)}
    (e,) = store.get_section_history(con, "42-3372")["result"]["events"]
    assert e["referred_as"]["passed"] is False
    assert "referendum_rejected" in {c["code"] for c in store.get_section_history(con, "42-3372")["caveats"]}
    assert ("49th-legislature-2nd-regular-session", "HCR-2001") in store._rejected_acts(con)


def test_the_renumbering_memo_pairs_each_number_with_its_own_act():
    """The 2011 memo's cells, as the PDF gives them: a codified session-law section ("L11, Ch. 357, sec. 62," wrapped
    onto "subsection A") has no enacted number. Carrying 2011 ch. 357 sec. 63 onto the rows after it had made 49
    additions no act makes (41-151 to 41-159, 38-1105 three times)."""
    cells = ["36-2930", "L11, Ch. 234, sec. 1", "36-2930.01", "L11, Ch. 357, sec. 62,", "subsection A", "38-818.03",
             "L11, Ch. 357, sec. 63", "38-848.02", "L11, Ch. 357, sec. 62,", "subsection B", "38-856.04", "38-1105",
             "L11, Ch. 301, sec. 1", "38-1106", "38-1105", "L11, Ch. 352, sec. 1", "38-1107", "41-151",
             "L11, Ch. 173, sec. 6", "41-161", "T. 43, Ch. 15", "L10, Ch. 293 sec. 2", "T. 43, Ch. 16", "43-1501", "43-1601"]  # fmt: skip
    got = [(r["enacted"], r["chapter"], r["act_section"], r["final"]) for r in tosa._memo_cells(cells)]
    assert got == [
        ("36-2930", "234", "1", "36-2930.01"),
        ("38-1105", "301", "1", "38-1106"),
        ("38-1105", "352", "1", "38-1107"),
        ("41-151", "173", "6", "41-161"),
        ("43-1501", "293", "2", "43-1601"),  # moved with its chapter, which carries its act
    ]


def test_a_memo_row_the_act_does_not_print_is_not_added(tmp_path):
    """sections-affected.md as written before the memo fix: "41-151 add (Renumbered as 41-161)" under 2011 ch. 357 sec.
    63, a row the table lacks (no page). The act prints neither number."""
    slug = "50th-legislature-1st-regular-session"
    _council(tmp_path, 2011, slug, [{"section": "41-151", "action": "add", "chapter": "357", "act_section": "63",
                                     "effective": None, "note": "Renumbered as 41-161", "page": None},
                                    {"section": "38-1105", "action": "add", "chapter": "301", "act_section": "1",
                                     "effective": None, "note": "Renumbered as 38-1106", "page": None}])  # fmt: skip
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, title_text) VALUES"
        " (1, ?, 2011, 'act', '357', 'a', 'RELATING TO STATE BUDGET PROCEDURES'),"
        " (2, ?, 2011, 'act', '301', 'b', 'AMENDING TITLE 38, CHAPTER 8, ARIZONA REVISED STATUTES, BY ADDING ARTICLE 3')",
        (slug, slug),
    )
    con.execute(
        "INSERT INTO act_units (act_id, number, body_z) VALUES (1, '63', ?), (2, '1', ?)",
        (index.z("Sec. 63. Report\nThe department shall report on or before December 31, 2011."),
         index.z("Section 1. Title 38, chapter 8, Arizona Revised Statutes, is amended by adding article 3, to read:\n38-1105. Definitions")),
    )  # fmt: skip
    stats = index.reconcile_with_council(con, tmp_path, lambda _: None)
    assert stats["memo_unprinted"] == 1 and stats["added"] == 1
    assert [tuple(r) for r in con.execute("SELECT act_id, section FROM act_sections")] == [(2, "38-1106")]


def test_a_scheduled_repeal_whose_section_was_added_again_says_so():
    """15-217: repealed from July 1, 2025 by Laws 2024, ch. 218, sec. 2; Laws 2025, ch. 242 added it again. The list had
    given it as passed with no word of the new section."""
    con = _db()
    con.execute(
        "INSERT INTO delayed_repeals (number, kind, citation, et_seq, date, act_citation, edition, source)"
        " VALUES ('15-217', 'repeal', '15-217', 0, '2025-07-01', 'L24, Ch. 218, sec. 2', 2024, 'Council')"
    )
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date) VALUES"
        " (1, '57th-legislature-1st-regular-session', 2025, 'act', '242', 'a', 'general', '2025-09-26')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind) VALUES (1, '1', 'add', '15-217', 'ars')"
    )
    out = store.get_scheduled_repeals(con)
    (r,) = out["result"]
    assert r["passed"] is True and r["added_again"] == ["Laws 2025, ch. 242"]
    assert any("added again" in c["text"] for c in out["caveats"])


def test_a_renumbering_council_lists_under_both_numbers_is_one_change(tmp_path):
    """Laws 2018, ch. 104 sec. 28: Council lists "43-934 # (to 43-932)" and "43-932 # (from 43-934)". The second had been
    added as a renumbering of 43-932 to no number."""
    slug = "53rd-legislature-2nd-regular-session"
    _council(tmp_path, 2018, slug, [{"section": "43-934", "action": "renumber", "chapter": "104", "act_section": "28",
                                     "note": "(to 43-932)"},
                                    {"section": "43-932", "action": "renumber", "chapter": "104", "act_section": "28",
                                     "note": "(from 43-934)"}])  # fmt: skip
    con = _db()
    con.execute("INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (1, ?, 2018, 'act', '104', 'p')", (slug,))
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, new_number, target_kind, confidence)"
        " VALUES (1, '28', 'renumber', '43-934', '43-932', 'ars', 'high')"
    )
    stats = index.reconcile_with_council(con, tmp_path, lambda _: None)
    assert stats["renumber_other_half"] == 1 and stats["added"] == 0
    assert [tuple(r) for r in con.execute("SELECT section, new_number FROM act_sections")] == [("43-934", "43-932")]


def test_a_title_sharing_the_ocrs_misread_digit_does_not_stop_the_readers(tmp_path):
    """Review row 1088: 1979 ch. 139 sec. 8 amends 45-103 as the text layer and both vision readers print; our OCR read
    45-108 there and in the title. No other act on page 458 names 45-103, so the readers' number replaces it."""
    from azlex_tools.session_laws import reviewed

    row = (
        "| 1088 | 1979 | 139 | 8 | amend | 45-108 | high-confidence reading the other readers print otherwise, read as 45-108;"
        " text layer, glm-ocr and deepseek-ocr-2 print 45-103 | x | [p. 458](https://azmemory.azlibrary.gov/nodes/view/20937)"
        " | | read by machines (text layer, glm-ocr and deepseek-ocr-2 agree; no reader prints the number we read)"
        " | amend 45-103 |\n"
    )
    p = tmp_path / "reviewed.md"
    p.write_text(
        "| # | year | chapter | act sec. | action | section as read | why | hint | page | says | settled by | corrected |\n" + row
    )
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, title_text, page_first, page_last) VALUES"
        " (1, '34th-legislature-1st-regular-session', 1979, 'act', '139', 'a', 'AMENDING SECTIONS 45-101, 45-108', 455, 496)"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence)"
        " VALUES (1, '8', 'amend', '45-108', 'ars', 'high')"
    )
    stats = reviewed.apply(con, log=lambda *_: None, path=p)
    assert stats["machine_overruled"] == []
    assert [tuple(r) for r in con.execute("SELECT section FROM act_sections")] == [("45-103",)]


def _scope_repeal_db(sec: str, place: tuple[int, str, str], act: tuple, scope: tuple, basis: str | None = None):
    """One compilation snapshot of `sec` (year, chapter, article) and one act (year, chapter, slug, effective date) that
    repeals the chapter or article (title, chapter, article, its own date or None) and files no row for the section."""
    con = _db()
    year, chapter, slug, effective = act
    con.execute("INSERT INTO sessions (slug, year, general_effective_date) VALUES (?, ?, ?)", (slug, year, effective))
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date)"
        " VALUES (1, ?, ?, 'act', ?, 'p', 'general', ?)",
        (slug, year, chapter, effective),
    )
    title, s_chapter, s_article, eff = scope
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, scope_title, scope_chapter, scope_article,"
        " target_kind, confidence, eff_kind, eff_date, basis) VALUES (1, '3', 'repeal', NULL, ?, ?, ?, 'ars', 'high', ?, ?, ?)",
        (title, s_chapter, s_article, "stated" if eff else None, eff, basis),
    )
    con.execute(
        "INSERT INTO section_versions (section, title, chapter, article, compilation_year, version, path)"
        " VALUES (?, ?, ?, ?, ?, 1, 'x')",
        (sec, int(title), place[1], place[2], place[0]),
    )
    con.execute("INSERT INTO sections (section, title, snapshot_years) VALUES (?, ?, ?)", (sec, int(title), f"[{place[0]}]"))
    con.executemany("INSERT INTO compilations (year) VALUES (?)", [(place[0],), (2026,)])
    return con


def test_a_section_repealed_with_its_article_is_repealed_in_get_section():
    """10-222: Laws 2014, ch. 193, sec. 3, "Title 10, chapter 2, article 2, Arizona Revised Statutes, is repealed" (from
    and after December 31, 2014). Council's per-section row is taken as the article's repeal; get_section had said no
    act touched the section after its 2011 snapshot."""
    con = _scope_repeal_db(
        "10-222", (2011, "2", "2"), (2014, "193", "51st-legislature-2nd-regular-session", "2014-07-24"),
        ("10", "2", "2", "2014-12-31"),
    )  # fmt: skip
    out = store.get_section(con, "10-222", as_of=2016)
    cav = {c["code"]: c for c in out["caveats"]}
    assert [(a["year"], a["chapter"], a["action"]) for a in cav["snapshot_gap"]["acts"]] == [(2014, "193", "repeal")]
    assert cav["repealed"]["act"]["effective"] == "2014-12-31"
    assert "a repeal of 10-222 by Laws 2014, ch. 193 effective 2014-12-31" in cav["repealed"]["text"]


def test_a_section_repealed_with_its_chapter_from_a_later_date_is_repealed_once_in_force():
    """29-601: Laws 2018, ch. 168, sec. 3 repeals title 29, chapter 4 from and after August 31, 2020."""
    con = _scope_repeal_db(
        "29-601", (2013, "4", "1"), (2018, "168", "53rd-legislature-2nd-regular-session", "2019-08-31"),
        ("29", "4", None, "2020-08-31"),
    )  # fmt: skip
    codes = [c["code"] for c in store.get_section(con, "29-601", as_of="2020-06-30")["caveats"]]
    assert "snapshot_gap" in codes and "repealed" not in codes  # not yet in force
    later = {c["code"]: c for c in store.get_section(con, "29-601", as_of=2021)["caveats"]}
    assert later["repealed"]["act"]["chapter"] == "168"


def test_a_repeal_of_the_article_an_act_adds_does_not_reach_the_old_article_of_that_number():
    """Laws 2019, ch. 270: sec. 12 adds title 46, chapter 2, article 9 (family caregiver grants, 46-341 to 46-343); sec. 13
    repeals "article 9 ..., as added by this act" from and after June 30, 2023. 46-342.01 sat in an earlier article 9
    (2004 compilation) and is not one of the act's sections."""
    con = _scope_repeal_db(
        "46-342.01", (2004, "2", "9"), (2019, "270", "54th-legislature-1st-regular-session", "2019-08-27"),
        ("46", "2", "9", "2023-06-30"), "as added by this act",
    )  # fmt: skip
    assert store._scope_repeals(con, "46-342.01", set()) == []
    codes = [c["code"] for c in store.get_section(con, "46-342.01", as_of=2025)["caveats"]]
    assert "repealed" not in codes


S15 = "52nd-legislature-1st-regular-session"


def test_a_renumbering_whose_old_number_the_act_fills_again_keeps_its_row(tmp_path):
    """Laws 2015, ch. 253: sec. 47 renumbers 25-1341 and 25-1342 to 25-1361 and 25-1362; sec. 48 adds a new article
    with new sections 25-1341 and 25-1342. Council lists "25-1341 (to 25-1361)" and "25-1361 (from 25-1341)". The add
    had stood for the renumbering and 25-1361 and 25-1362 had no events."""
    rows = []
    for old, new in (("25-1341", "25-1361"), ("25-1342", "25-1362")):
        rows += [{"section": old, "action": "renumber", "chapter": "253", "act_section": "47", "note": f"(to {new})"},
                 {"section": new, "action": "renumber", "chapter": "253", "act_section": "47", "note": f"(from {old})"},
                 {"section": old, "action": "add", "chapter": "253", "act_section": "48"}]  # fmt: skip
    _council(tmp_path, 2015, S15, rows)
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date)"
        " VALUES (1, ?, 2015, 'act', '253', 'p', 'general', '2015-07-03')",
        (S15,),
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence)"
        " VALUES (1, '48', 'add', '25-1341', 'ars', 'high'), (1, '48', 'add', '25-1342', 'ars', 'high')"
    )
    index.reconcile_with_council(con, tmp_path, lambda _: None)
    got = sorted(tuple(r) for r in con.execute("SELECT act_section, action, section, new_number FROM act_sections"))
    assert got == [("47", "renumber", "25-1341", "25-1361"), ("47", "renumber", "25-1342", "25-1362"),
                   ("48", "add", "25-1341", None), ("48", "add", "25-1342", None)]  # fmt: skip
    for sec in ("25-1361", "25-1362"):
        events = store.get_section_history(con, sec)["result"]["events"]
        assert [(e["year"], e["chapter"], e["action"]) for e in events] == [(2015, "253", "renumber_in")]


def test_a_renumbering_into_a_number_the_act_also_renumbers_away_keeps_both(tmp_path):
    """Laws 2022, ch. 236 sec. 5: 6-1241 to 6-1242 (read from the text) and 6-1242 to 6-1243 (Council's rows); sec. 7
    amends the new 6-1242. 6-1243 had no events."""
    slug = "55th-legislature-2nd-regular-session"
    _council(tmp_path, 2022, slug, [
        {"section": "6-1241", "action": "renumber", "chapter": "236", "act_section": "5", "note": "(to 6-1242)"},
        {"section": "6-1242", "action": "renumber", "chapter": "236", "act_section": "5", "note": "(to 6-1243)"},
        {"section": "6-1242", "action": "renumber", "chapter": "236", "act_section": "5", "note": "(from 6-1241)"},
        {"section": "6-1243", "action": "renumber", "chapter": "236", "act_section": "5", "note": "(from 6-1242)"},
        {"section": "6-1242", "action": "amend", "chapter": "236", "act_section": "7"}])  # fmt: skip
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date)"
        " VALUES (1, ?, 2022, 'act', '236', 'p', 'general', '2022-09-24')",
        (slug,),
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, new_number, target_kind, confidence) VALUES"
        " (1, '5', 'renumber', '6-1241', '6-1242', 'ars', 'high'), (1, '7', 'amend', '6-1242', NULL, 'ars', 'high')"
    )
    index.reconcile_with_council(con, tmp_path, lambda _: None)
    got = sorted(tuple(r) for r in con.execute("SELECT action, section, new_number FROM act_sections WHERE action = 'renumber'"))
    assert got == [("renumber", "6-1241", "6-1242"), ("renumber", "6-1242", "6-1243")]
    events = store.get_section_history(con, "6-1243")["result"]["events"]
    assert [(e["year"], e["action"]) for e in events] == [(2022, "renumber_in")]


def test_a_resolution_approved_at_a_special_election_the_index_holds_no_day_for_has_no_date():
    """H.C.R. 2001 (2015), Proposition 123 of the 2016 special election, had been dated January 1, 2016; H.C.R. 2009
    (1980), Proposition 102 of the 1980 special election, January 1, 1980, before it passed. S.C.R. 1022 (1973) is
    linked to a result whose election the index does not name. H.C.R. 1 (1948), on the 1948 special ballot, is dated
    the day the Secretary of State's note on the measure gives (a made-up day here, as the index holds none for it)."""
    con = _db()
    con.execute("INSERT INTO sessions (slug, year, convened) VALUES ('34th-legislature-2nd-regular-session', 1980, '1980-01-14')")
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date, measure_year,"
        " measure_number) VALUES"
        " (1, '52nd-legislature-1st-special-session', 2015, 'resolution', 'HCR-2001', 'a', 'general', '2016-01-01', 2016, 123),"
        " (2, '34th-legislature-2nd-regular-session', 1980, 'resolution', 'HCR-2009', 'b', 'general', '1980-07-01', 1980, 102),"
        " (3, '31st-legislature-1st-regular-session', 1973, 'resolution', 'SCR-1022', 'c', 'general', '1973-08-08', 1974, 101),"
        " (4, '18th-legislature-2nd-regular-session', 1948, 'resolution', 'HCR-1', 'd', 'general', '1948-06-01', 1949, 106)"
    )  # fmt: skip
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, note_election, note_election_date) VALUES"
        " (5, '19th-legislature-1st-regular-session', 1949, 'measure', 'PROP-106', 'e', '1948 Special', '1948-09-14')"
    )
    con.execute(
        "INSERT INTO ballot_measures (session_slug, year, number, election, passed) VALUES"
        " ('52nd-legislature-2nd-regular-session', 2016, 123, '2016 Special', 1),"
        " ('34th-legislature-2nd-regular-session', 1980, 102, '1980 Special', 1),"
        " ('31st-legislature-2nd-regular-session', 1974, 101, NULL, 1),"
        " ('19th-legislature-1st-regular-session', 1949, 106, '1948 Special', 1)"
    )
    stats = index.fix_referred_resolution_effective(con, lambda _: None)
    assert stats == {"proclamation": 1, "proclamation_undated": 3, "rejected": 0}
    got = {r[0]: tuple(r)[1:] for r in con.execute("SELECT id, effective_kind, effective_date, effective_uncertain FROM acts")}
    assert got[1] == got[2] == got[3] == ("proclamation", None, 1)
    assert got[4] == ("proclamation", "1948-09-14", 1)
    notes = {r[0]: r[1] for r in con.execute("SELECT id, effective_note FROM acts WHERE id < 5")}
    assert "approved at its election (Proposition 101)" in notes[3] and "the its" not in notes[3]
    assert "no date is given" in notes[1]


def test_a_resolution_whose_result_names_only_the_year_takes_the_general_election_its_pamphlet_presents_it_in():
    """1948 H.C.R. 6, Proposition 102 of "1948": the 1948 general election's publicity pamphlet presents it, so it is
    dated that election's day, November 2, 1948. 1952 H.C.R. 2 (no pamphlet held) stays undated."""
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date, measure_year,"
        " measure_number) VALUES"
        " (1, '18th-legislature-2nd-regular-session', 1948, 'resolution', 'HCR-6', 'a', 'general', '1948-06-01', 1949, 102),"
        " (2, '20th-legislature-2nd-regular-session', 1952, 'resolution', 'HCR-2', 'b', 'general', '1952-06-01', 1953, 100)"
    )  # fmt: skip
    con.execute(
        "INSERT INTO ballot_measures (session_slug, year, number, election, passed) VALUES"
        " ('19th-legislature-1st-regular-session', 1949, 102, '1948', 1), ('21st-legislature-1st-regular-session', 1953, 100, '1952', 1)"
    )  # fmt: skip
    con.execute(
        "INSERT INTO pamphlet_measures (pamphlet_id, year, kind, election, number, act_id, act_link)"
        " VALUES (27, 1948, 'general', '1948 General', 102, 1, 'referred by')"
    )
    assert index.fix_referred_resolution_effective(con, lambda _: None)["proclamation_undated"] == 2
    assert index.date_referred_resolutions_by_pamphlet(con, lambda _: None) == 1
    got = {r[0]: tuple(r)[1:] for r in con.execute("SELECT id, effective_date, effective_note FROM acts")}
    assert got[1][0] == "1948-11-02" and "1948 general election, whose publicity pamphlet" in got[1][1]
    assert got[1][1].startswith("Referred to the voters and approved at the 1948 election (Proposition 102)")
    assert got[2][0] is None


S97, S98, S99 = (f"{n}-legislature-{s}-regular-session" for n, s in (("43rd", "1st"), ("43rd", "2nd"), ("44th", "1st")))


def _acts_15_1401(con, later: bool = True) -> None:
    """15-1401's rows: Laws 1997, ch. 300, sec. 10 amends it; Laws 1998, ch. 113, sec. 5 amends the version as amended by
    Laws 1993 and sec. 6 reads "Section 15-1401, Arizona Revised Statutes, as amended by Laws 1997, chapter 300, section
    10, is repealed."; Laws 1999, ch. 340, sec. 1 amends it again."""
    acts_ = [(1, S97, 1997, "300", "1997-07-21"), (2, S98, 1998, "113", "1998-08-21")] + (
        [(3, S99, 1999, "340", "1999-08-06")] if later else []
    )
    for i, slug, year, ch, eff in acts_:
        con.execute(
            "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date)"
            " VALUES (?, ?, ?, 'act', ?, ?, 'general', ?)",
            (i, slug, year, ch, f"p{i}", eff),
        )
    rows = [(1, "10", "amend", None), (2, "5", "amend", "as amended by Laws 1993, chapter 167, section 1"),
            (2, "6", "repeal", "as amended by Laws 1997, chapter 300, section 10")] + ([(3, "1", "amend", None)] if later else [])  # fmt: skip
    for aid, n, action, basis in rows:
        con.execute(
            "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence, basis)"
            " VALUES (?, ?, ?, '15-1401', 'ars', 'high', ?)",
            (aid, n, action, basis),
        )


def test_a_repeal_of_one_version_says_so_and_that_the_section_went_on():
    """Laws 1998, ch. 113, sec. 6 repealed the version of 15-1401 as amended by Laws 1997, ch. 300, sec. 10; Laws 1999,
    ch. 340 amended the section again. The history had shown a plain repeal."""
    con = _db()
    _acts_15_1401(con)
    out = store._section_history(con, "15-1401")
    rep = next(e for e in out["result"]["events"] if e["action"] == "repeal")
    assert rep["version_only"] == {
        "version": "as amended by Laws 1997, chapter 300, section 10",
        "section_continued": {"act": "Laws 1999, ch. 340", "action": "amend"},
    }
    assert rep["note"] == (
        "repealed the version of 15-1401 as amended by Laws 1997, chapter 300, section 10; the section continued "
        "(Laws 1999, ch. 340 amended it later)"
    )
    cav = [c["text"] for c in out["caveats"] if c["code"] == "multiple_versions"]
    assert cav and cav[0].startswith("Laws 1998, ch. 113, sec. 6 repealed the version of 15-1401")


def test_a_version_repeal_with_nothing_after_stays_a_repeal():
    """The same repeal with no later act and no later compilation: the act's own amendment of the other version (sec. 5)
    shows the section went on; without it, nothing does, so no mark."""
    con = _db()
    _acts_15_1401(con, later=False)
    rep = next(e for e in store._section_history(con, "15-1401")["result"]["events"] if e["action"] == "repeal")
    assert rep["note"].endswith("the section continued (the same act amended another version of it)")
    con.execute("DELETE FROM act_sections WHERE act_id = 2 AND act_section = '5'")
    out = store._section_history(con, "15-1401")
    rep = next(e for e in out["result"]["events"] if e["action"] == "repeal")
    assert "version_only" not in rep and "note" not in rep
    assert not [c for c in out["caveats"] if c["code"] == "multiple_versions"]


def test_a_later_compilation_shows_the_section_went_on():
    """No later act indexed, but the 2000 compilation holds 15-1401: the repeal ended one version."""
    con = _db()
    _acts_15_1401(con, later=False)
    con.execute(
        "INSERT INTO section_versions (section, compilation_year, version, heading, path) VALUES ('15-1401', 2000, 1, 'Definitions', 'p')"
    )
    rep = next(e for e in store._section_history(con, "15-1401")["result"]["events"] if e["action"] == "repeal")
    assert rep["version_only"]["section_continued"] == {"compilation": 2000}
    assert rep["note"].endswith("the section continued (the 2000 compilation holds it)")


S20 = "54th-legislature-2nd-regular-session"
S23 = "56th-legislature-1st-regular-session"


def _act(con, aid: int, slug: str, year: int, chapter: str, rows: list[tuple]) -> None:
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind) VALUES (?, ?, ?, 'act', ?, ?, 'general')",
        (aid, slug, year, chapter, f"p{aid}"),
    )
    for act_section, action, section, basis in rows:
        con.execute(
            "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence, basis)"
            " VALUES (?, ?, ?, ?, 'ars', 'high', ?)",
            (aid, act_section, action, section, basis),
        )


def test_a_misread_number_beside_councils_row_is_dropped(tmp_path):
    """Laws 2020, ch. 84, sec. 5 prints "Section 10-2]21, Arizona Revised Statutes, is amended to read:"; the parser read
    10-2 there, and the title's 10-2121 is the row Council's "10-2121 amend sec. 5" matched. 10-2 stayed beside it."""
    _council(tmp_path, 2020, S20, [{"section": "10-2121", "action": "amend", "chapter": "84", "act_section": "5"}])
    con = _db()
    _act(con, 1, S20, 2020, "84", [("5", "amend", "10-2", None), ("", "amend", "10-2121", "cited in the act's title only")])
    stats = index.reconcile_with_council(con, tmp_path, lambda _: None)
    assert stats["unlisted_deleted"] == 1
    assert [tuple(r) for r in con.execute("SELECT act_section, action, section FROM act_sections")] == [("", "amend", "10-2121")]


def test_a_number_council_does_not_list_is_kept_where_council_lists_nothing_or_the_act_prints_it(tmp_path):
    """Council omits real rows: an act section it lists nothing for keeps what the parser read (2006 ch. 53's UCC
    sections), and so does a row whose number the act section prints as a heading."""
    _council(tmp_path, 2020, S20, [{"section": "10-2121", "action": "amend", "chapter": "84", "act_section": "5"}])
    con = _db()
    _act(
        con,
        1,
        S20,
        2020,
        "84",
        [("5", "amend", "10-2121", None), ("5", "amend", "10-2122", None), ("6", "amend", "47-2A103", None)],
    )
    con.execute(
        "INSERT INTO act_units (act_id, number, body_z) VALUES (1, '5', ?)",
        (zlib.compress(b"Sec. 5. ...\n10-2122. Definitions\nText"),),
    )
    stats = index.reconcile_with_council(con, tmp_path, lambda _: None)
    assert stats["unlisted_deleted"] == 0 and stats["unlisted_demoted"] == 0
    assert len(con.execute("SELECT * FROM act_sections").fetchall()) == 3


def test_a_section_number_cut_short_is_not_corrected_by_dropping_a_digit():
    """Laws 2023, ch. 172 prints "Section 41-3023.| 5": 41-3023 (for 41-3023.15) had been "corrected" to 41-323, a digit
    dropped from the number after the hyphen. A confusable digit still corrects (13-4511 -> 13-4517)."""
    con = _db()
    _act(con, 1, S23, 2023, "172", [("1", "repeal", "41-3023", None)])
    _act(con, 2, S23, 2023, "999", [("1", "amend", "13-4511", None)])
    con.execute("INSERT INTO coverage (compilation_year, title, listed, archived) VALUES (2023, 41, 10, 10), (2023, 13, 10, 10)")
    for s in ("41-323", "13-4517"):
        con.execute(
            "INSERT INTO section_versions (section, compilation_year, version, heading, path) VALUES (?, 2023, 1, 'h', ?)", (s, s)
        )
    index.validate_against_compilations(con, 0.85, 1997, lambda _: None)
    assert dict(con.execute("SELECT act_id, section FROM act_sections")) == {1: "41-3023", 2: "13-4517"}


def test_an_added_heading_read_with_a_comma_confirms_its_number():
    """Laws 2021, ch. 187, sec. 5 adds 41-151.24 ("41-151.24, Museum gift shop revolving fund", the OCR's comma for the
    heading's period), a section no compilation holds; 41-151.21, its variant, is one they do. The heading confirms
    the number. A number a comma follows is no heading where the parser did not read one ("41-151.24, Arizona Revised
    Statutes" in an amendment)."""
    con = _db()
    _act(con, 1, S20, 2021, "187", [("5", "add", "41-151.24", acts.COMMA_HEADING)])
    _act(con, 2, S20, 2021, "999", [("1", "amend", "41-151.24", None)])
    con.execute("INSERT INTO coverage (compilation_year, title, listed, archived) VALUES (2024, 41, 10, 10)")
    con.execute(
        "INSERT INTO section_versions (section, compilation_year, version, heading, path) VALUES ('41-151.21', 2024, 1, 'h', 'p')"
    )
    con.execute(
        "INSERT INTO act_units (act_id, number, body_z) VALUES (1, '5', ?), (2, '1', ?)",
        (
            zlib.compress(b"Sec. 5. ...\n41-151.24, Museum gift shop revolving fund; exemption\nA. The"),
            zlib.compress(b"Section 1. Section 41-151.24, Arizona Revised Statutes, is amended to read:"),
        ),
    )
    index.validate_against_compilations(con, 0.85, 1997, lambda _: None)
    assert dict(con.execute("SELECT act_id, section FROM act_sections")) == {1: "41-151.24", 2: "41-151.21"}


def test_a_cited_number_in_added_text_is_no_add(tmp_path):
    """Laws 2021, ch. 117, sec. 17 adds 28-9601 to 28-9608 (Council's rows) and its text cites "COMMERCIAL MOTOR
    VEHICLES AS DEFINED IN 28-5201." The parser read an add of 28-5201, a section compilations held long before."""
    _council(tmp_path, 2021, "55th-legislature-1st-regular-session",
             [{"section": "28-9601", "action": "add", "chapter": "117", "act_section": "17"}])  # fmt: skip
    con = _db()
    _act(
        con,
        1,
        "55th-legislature-1st-regular-session",
        2021,
        "117",
        [("17", "add", "28-9601", None), ("17", "add", "28-5201", None)],
    )
    con.execute(
        "INSERT INTO section_versions (section, compilation_year, version, heading, path) VALUES ('28-5201', 2000, 1, 'Definitions', 'p')"
    )
    body = b"Sec. 17. Title 28 ... is amended by adding chapter 31, to read:\n28-9601. Definitions\nA. ... AS DEFINED IN 28-5201. G. THIS"
    con.execute("INSERT INTO act_units (act_id, number, body_z) VALUES (1, '17', ?)", (zlib.compress(body),))
    stats = index.reconcile_with_council(con, tmp_path, lambda _: None)
    assert stats["unlisted_demoted"] == 1
    row = con.execute("SELECT action, confidence FROM act_sections WHERE section = '28-5201'").fetchone()
    assert tuple(row) == ("mention", "low")


def test_a_title_above_49_takes_the_quoted_heading_or_is_no_change():
    """No A.R.S. title is above 49. Laws 1990, ch. 374, sec. 242: "Section 83-1205, Arizona Revised Statutes, as
    transferred and renumbered, is amended to read: § 3-1205. Control of animal diseases": the heading's 3-1205, which the
    compilations hold. Laws 1990, ch. 363, sec. 10: "Section 86-540, ... is repealed." with nothing to tell the number:
    a mention. Sec. 219's renumbering table moves 24-223 to "83-1298": the move stays, the impossible number goes."""
    con = _db()
    _act(con, 1, "39th-legislature-2nd-regular-session", 1990, "374",
         [("242", "amend", "83-1205", None), ("219", "renumber", "24-223", "renumbering table")])  # fmt: skip
    con.execute("UPDATE act_sections SET new_number = '83-1298' WHERE section = '24-223'")
    _act(
        con,
        2,
        "39th-legislature-2nd-regular-session-b",
        1990,
        "363",
        [("10", "repeal", "86-540", "as amended by Laws 1989, chapter 38, section 5")],
    )
    body = (
        "Sec. 242. Section 83-1205, Arizona Revised Statutes, as transferred and renumbered, is amended to read:\n"
        "§ 3-1205. Control of animal diseases; violation; classification\nA. When advised"
    )
    con.execute("INSERT INTO act_units (act_id, number, body_z) VALUES (1, '242', ?)", (zlib.compress(body.encode()),))
    con.execute(
        "INSERT INTO section_versions (section, compilation_year, version, heading, path) VALUES ('3-1205', 1999, 1, 'h', 'p')"
    )
    stats = index.repair_impossible_numbers(con, lambda _: None)
    assert stats == {"repaired": 1, "demoted": 1, "new_number_dropped": 1, "section_dropped": 0}
    got = {
        r[0]: tuple(r[1:]) for r in con.execute("SELECT act_section, action, section, new_number, confidence FROM act_sections")
    }
    assert got["242"] == ("amend", "3-1205", None, "high")
    assert got["10"] == ("mention", "86-540", None, "low")
    assert got["219"] == ("renumber", "24-223", None, "low")


def test_an_emergency_clause_its_print_says_failed_leaves_the_act_general():
    """Laws 1952, ch. 139 prints its emergency clause, then "(Failed to pass the House with sufficient votes to carry the
    emergency clause.)": the act takes the session's general effective date, the note quoting the print."""
    con = _db()
    slug = "20th-legislature-2nd-regular-session"
    con.execute("INSERT INTO sessions (slug, year, general_effective_date) VALUES (?, 1952, '1952-06-12')", (slug,))
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date)"
        " VALUES (1, ?, 1952, 'act', '139', 'p', 'emergency', '1952-03-26')",
        (slug,),
    )
    body = (
        "Sec. 3. Emergency. To preserve the public peace, health and safety it is necessary that this act shall become "
        "immediately operative. It is therefore declared to be an emergency measure, to take effect as provided by law. "
        "(Failed to pass the House with sufficient votes to carry the emergency clause.)\nApproved by the Governor—March 26, 1952."
    )
    con.execute(
        "INSERT INTO act_units (act_id, number, kind, body_z) VALUES (1, '3', 'emergency', ?)", (zlib.compress(body.encode()),)
    )
    assert index.fix_failed_emergencies(con, lambda _: None) == 1
    kind, date, note = con.execute("SELECT effective_kind, effective_date, effective_note FROM acts").fetchone()
    assert (kind, date) == ("general", "1952-06-12")
    assert note == (
        'The act prints an emergency clause, but its print notes "(Failed to pass the House with sufficient votes to carry '
        'the emergency clause.)".'
    )


def test_a_repeal_in_amended_session_law_text_is_not_the_acts():
    """Laws 2026, ch. 131's chaptered text: "Sec. 3. Laws 2019, chapter 1, section 2 is amended to read:" and the section
    it amends, "Sec. 2. Delayed repeal / Section 45-118, Arizona Revised Statutes, as added by ~~this act~~ LAWS 2019,
    CHAPTER 1, SECTION 1, is repealed from and after March 31, ~~2027~~ 2031.", split as the act's own sec. 2. Struck
    words never stand in an act's own repeal; an unmarked repeal stays."""
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind) VALUES (1, '57th-legislature-2nd-regular-session',"
        " 2026, 'act', '131', '2026/57th/session-laws-chaptered-azleg/sections/chapter-131', 'general')"
    )
    for n, sec, text in (
        ("2", "45-118", "Sec. 2. Delayed repeal\nSection 45-118, Arizona Revised Statutes, as added by ~~this act~~ LAWS 2019, "
         "CHAPTER 1, SECTION 1, is repealed from and after March 31, ~~2027~~ 2031."),
        ("4", "45-119", "Sec. 4. Repeal\nSection 45-119, Arizona Revised Statutes, is repealed."),
    ):  # fmt: skip
        con.execute(
            "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence) VALUES (1, ?, 'repeal', ?, 'ars', 'high')",
            (n, sec),
        )
        con.execute("INSERT INTO act_units (act_id, number, body_z) VALUES (1, ?, ?)", (n, zlib.compress(text.encode())))
    assert index.demote_amended_session_law_repeals(con, lambda _: None) == 1
    got = dict(con.execute("SELECT section, action FROM act_sections"))
    assert got == {"45-118": "mention", "45-119": "repeal"}


def _units(con, aid: int, units: dict[str, str]) -> None:
    for n, text in units.items():
        con.execute("INSERT INTO act_units (act_id, number, body_z) VALUES (?, ?, ?)", (aid, n, zlib.compress(text.encode())))


def test_an_amendment_read_under_the_number_before_its_renumbering_is_of_the_new_number():
    """Laws 2016, ch. 312, sec. 16 amends 26-343 "as renumbered by Laws 2015, chapter 208, section 12, as section
    49-123": Council's 49-123 row is the amendment, the 26-343 row beside it goes. Laws 1977, ch. 142, sec. 135
    renumbers 13-1412 "as section 13-3892, and as so renumbered, is amended": the amendment is of 13-3892."""
    con = _db()
    _act(
        con,
        1,
        S15,
        2016,
        "312",
        [
            ("16", "amend", "26-343", "as amended by Laws 2013, chapter 205, section 1"),
            ("16", "amend", "49-123", "listed by Legislative Council's Table of Sections Affected; not read from the act's text"),
        ],
    )
    _units(
        con,
        1,
        {
            "16": "Sec. 16. Section 26-343, Arizona Revised Statutes, as amended by Laws 2013, chapter 205, section 1, and as renumbered by Laws 2015, chapter 208, section 12, as section 49-123, is amended to read:\n\n49-123. Hazardous materials emergency management program"
        },
    )
    _act(
        con,
        2,
        "33rd-legislature-1st-regular-session",
        1977,
        "142",
        [
            ("135", "amend", "13-1412", None),
            ("135", "renumber", "13-1412", None),
            ("68", "amend", "13-1412", "read by machines, not checked by a person; review row 747"),
        ],
    )
    con.execute("UPDATE act_sections SET new_number = '13-3892' WHERE action = 'renumber'")
    _units(
        con,
        2,
        {
            "135": "Sec. 135. Section 13-1412, Arizona Revised Statutes, is transferred and renumbered foi placement in title 13, chapter 38, article 7, Arizona Revised Statutes, as section 13-3892, and as so renumbered, is amended to read:\n\n13-3892. Right of private person to break into building",
            "68": "Sec. 68. Section 13-652, Arizona Revised Statutes, is transferred and renumbered for placement in title 13, chapter 14, Arizona Revised Statutes, as section 13-1412, and as so renumbered, is amended to read:",
        },
    )
    assert index.amend_under_new_number(con, lambda _: None) == {"deleted": 1, "renumbered": 1}
    rows = {tuple(r) for r in con.execute("SELECT act_section, action, section, new_number FROM act_sections")}
    assert rows == {
        ("16", "amend", "49-123", None),
        ("135", "amend", "13-3892", None),
        ("135", "renumber", "13-1412", "13-3892"),
        ("68", "amend", "13-1412", None),
    }


def test_a_change_inside_another_units_text_goes_under_the_missing_section_printed_before_it():
    """Laws 1976, ch. 122 prints "Sec.-2. Repeal" inside unit 1's text and the splitter cut units 1, 3, 4 and 5: the
    repeal is sec. 2's. "Printed as sec. 38" inside unit 2 of an act whose units 2 and 3 were cut stays under unit 2."""
    con = _db()
    note = "printed as sec. {}, found inside unit {}'s text, not at a unit boundary (splitter)"
    _act(con, 1, "32nd-legislature-2nd-regular-session", 1976, "122", [("1", "repeal", "32-1160", note.format(2, 1))])
    _units(con, 1, dict.fromkeys(("1", "3", "4", "5"), "x"))
    _act(con, 2, "39th-legislature-2nd-regular-session", 1990, "213", [("2", "amend", "28-1004", note.format(38, 2))])
    _units(con, 2, dict.fromkeys(("1", "2", "3"), "x"))
    assert index.file_under_printed_section(con, lambda _: None) == 1
    assert dict(con.execute("SELECT section, act_section FROM act_sections")) == {"32-1160": "2", "28-1004": "2"}


def test_an_older_code_section_marks_the_change_the_voters_rejected():
    """1944 (2nd S.S.) S.C.R. 7 amended section 70-205 of the 1939 Code; it was Proposition 300 of 1944, rejected."""
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, measure_year, measure_number) VALUES"
        " (1, '16th-legislature-2nd-special-session', 1944, 'resolution', 'SCR-7', 'a', 1945, 300),"
        " (2, '17th-legislature-regular-session', 1946, 'act', '12', 'b', NULL, NULL)"
    )
    con.execute(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, passed) VALUES"
        " ('17th-legislature-regular-session', 1945, 300, '1944', 37287, 48228, 0)"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence) VALUES"
        " (1, '1', 'amend', 'AC1939 70-205', 'ac1939', 'high'), (2, '1', 'amend', 'AC1939 70-205', 'ac1939', 'high')"
    )
    out = store.get_section_history(con, "AC1939 70-205")
    assert [e.get("referred_as", {}).get("passed") for e in out["result"]["events"]] == [False, None]
    text = next(c["text"] for c in out["caveats"] if c["code"] == "referendum_rejected")
    assert "rejected in 1944 (Proposition 300)" in text  # the table gives the year alone, not which election
    assert store._at_election("2010 General") == "at the 2010 General election"
