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


def _conditional_article_act(con, year, session, chapter, repeal_n, add_n, sec):
    """An act on one condition, no day: sec. ``repeal_n`` repeals title 42, chapter 3, article 3, and sec. ``add_n``
    enacts a new article 3 holding ``sec``."""
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date, effective_clause)"
        " VALUES (1, ?, ?, 'act', ?, 'p', 'conditional', NULL, 'not until such time as the constitution is amended')",
        (session, year, chapter),
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, scope_title, scope_chapter, scope_article,"
        " target_kind, confidence) VALUES"
        " (1, ?, 'repeal', NULL, '42', '3', '3', 'ars', 'high'),"
        " (1, ?, 'add_article', NULL, '42', '3', '3', 'ars', 'high'),"
        " (1, ?, 'add', ?, '42', '3', '3', 'ars', 'high')",
        (repeal_n, add_n, add_n, sec),
    )


def test_a_conditional_repeal_and_reenactment_of_an_article_is_not_the_sections_end():
    """Laws 1968, ch. 124: sec. 1 repeals title 42, chapter 3, article 3; sec. 2 enacts a new article 3 (42-641 to
    42-646); both wait on a constitutional amendment. The repeal is of the old article, not of the sections sec. 2 adds."""
    con = _db()
    _conditional_article_act(con, 1968, "28th-legislature-2nd-regular-session", "124", "1", "2", "42-641")
    events = store.get_section_history(con, "42-641")["result"]["events"]
    assert [e["action"] for e in events] == ["add"]


def test_a_conditional_repeal_after_the_acts_add_is_the_sections_end():
    """The same act with the repeal after the adding section: a repeal of what the act itself added, on its condition."""
    con = _db()
    _conditional_article_act(con, 1968, "28th-legislature-2nd-regular-session", "124", "3", "2", "42-641")
    events = store.get_section_history(con, "42-641")["result"]["events"]
    assert [e["action"] for e in events] == ["add", "repeal"]
    assert "where the act itself places 42-641" in events[1]["basis"]


def test_the_held_scope_repeal_is_laws_1972_ch_87_sec_72_alone():
    """Laws 1972, ch. 87, sec. 72's repeal of title 40, chapter 1 is held as released (shown on the twelve sections
    sec. 73 adds) pending a decision; nothing else is held."""
    assert store._SCOPE_REPEAL_HELD == frozenset({(1972, "30th-legislature-2nd-regular-session", "87", "72")})
    con = _db()
    _conditional_article_act(con, 1972, "30th-legislature-2nd-regular-session", "87", "72", "73", "42-641")
    events = store.get_section_history(con, "42-641")["result"]["events"]
    assert [e["action"] for e in events] == ["add", "repeal"]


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
    assert text.startswith(
        "Laws 2011, ch. 281, sec. 64 (amend, to take effect December 31, 2012) was repealed by Laws 2012, ch. 248"
    )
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


def _delayed_repeal_db(later: list[tuple]) -> sqlite3.Connection:
    """Laws 2012, ch. 287 adds 38-961 (sec. 1) and repeals it from and after September 30, 2014 (sec. 2); ``later``:
    (act id, year, chapter, effective date, action, act section, the act section's text)."""
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date)"
        " VALUES (1, '50th-legislature-2nd-regular-session', 2012, 'act', '287', 'p1', 'general', '2012-08-02')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence, eff_kind, eff_date)"
        " VALUES (1, '1', 'add', '38-961', 'ars', 'high', NULL, NULL),"
        " (1, '2', 'repeal', '38-961', 'ars', 'high', 'stated', '2014-10-01')"
    )
    for aid, year, chapter, eff, action, sec, text in later:
        con.execute(
            "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date)"
            " VALUES (?, 's', ?, 'act', ?, ?, 'general', ?)",
            (aid, year, chapter, f"p{aid}", eff),
        )
        con.execute(
            "INSERT INTO act_sections (act_id, act_section, action, target_kind, confidence, target_year, target_session,"
            " target_chapter, target_section, target_act_id) VALUES (?, ?, ?, 'session_law', 'high', 2012, 'regular',"
            " '287', '2', 1)",
            (aid, sec, action),
        )
        con.execute(
            "INSERT INTO act_units (act_id, number, kind, body_z) VALUES (?, ?, 'amendment', ?)",
            (aid, sec, zlib.compress(text.encode())),
        )
    return con


def _repeal(con: sqlite3.Connection) -> tuple[dict, list[dict]]:
    out = store.get_section_history(con, "38-961")
    return next(e for e in out["result"]["events"] if e["action"] == "repeal"), out["caveats"]


def test_a_delayed_repeal_a_later_act_moved_takes_the_new_date_even_over_an_ocr_struck_year():
    """Laws 2014, ch. 190, sec. 12 amended Laws 2012, ch. 287, sec. 2 to read "from and after September 30, 2017": the
    print strikes 2014 and the OCR keeps it beside the new year ("September 30, 2044 2017"). The history gave
    2014-10-01, and 38-961 still in the compilations read as repealed."""
    con = _delayed_repeal_db([(2, 2014, "190", "2014-07-24", "amend", "12", "Sec. 12. Laws 2012, chapter 287, section 2"
                               " is amended to read:\n\nSec. 2. Delayed repeal\n\nTitle 38, chapter 6, Arizona Revised"
                               " Statutes, as added by this act, is repealed from and after September 30, 2044 2017.")])  # fmt: skip
    con.execute("INSERT INTO section_versions (section, compilation_year, version, title, chapter, article, path)"
                " VALUES ('38-961', 2016, 1, 38, 6, 1, 'x')")  # fmt: skip
    e, caveats = _repeal(con)
    assert (e["effective"], e["effective_as_enacted"]) == ("2017-10-01", "2014-10-01")
    assert e["amended_by"]["chapter"] == "190" and e["effective_as_amended"] == {"date": "2017-10-01", "kind": "stated"}
    assert any(c["code"] == "scheduled_repeal" and "set it for 2017-10-01" in c["text"] for c in caveats)


def test_a_delayed_repeal_moved_then_repealed_before_its_new_date_never_took_effect():
    """38-961: moved to October 1, 2017 by Laws 2014, ch. 190, then repealed by Laws 2017, ch. 113 (in effect August 9,
    2017), before the new date though years after the one first enacted."""
    con = _delayed_repeal_db([
        (2, 2014, "190", "2014-07-24", "amend", "12", "Section 38-961, Arizona Revised Statutes, is repealed from and"
         " after September 30, 2017."),
        (3, 2017, "113", "2017-08-09", "repeal", "1", "Laws 2012, chapter 287, section 2 is repealed."),
    ])  # fmt: skip
    e, caveats = _repeal(con)
    assert e["effective"] == "2017-10-01"
    assert e["never_took_effect"] == {"by": "Laws 2017, ch. 113", "effective": "2017-08-09", "struck": False}
    assert any(c["code"] == "never_took_effect" for c in caveats)


def test_a_delayed_repeal_struck_by_a_later_amendment_never_took_effect_and_a_late_one_moves_nothing():
    """Laws 2003, ch. 55, sec. 2 struck subsection A of Laws 1997, ch. 251, sec. 36 ("~~A. Sections 20 1381 and 20 1382
    ... are repealed from and after December 31, 2003.~~"), as the OCR reads it. An amendment in effect after the date
    had passed did not move it."""
    con = _delayed_repeal_db([(2, 2013, "1", "2013-09-13", "amend", "4", "Sec. 2. Delayed repeal ~~A. Sections 38 961"
                               " and 38 962, Arizona Revised Statutes, are repealed from and after September 30, 2014.~~"
                               "\n\nB. Section 3 of this act is repealed from and after September 30, 2014.")])  # fmt: skip
    e, _ = _repeal(con)
    assert e["never_took_effect"]["struck"] is True and e["effective"] == "2014-10-01"
    # 2000 ch. 280 sec. 13 struck A (38 651) and left "B. The following are repealed ...:" over session-law sections
    listed = _delayed_repeal_db([(2, 2013, "1", "2013-09-13", "amend", "4", "Sec. 2. Delayed repeal ~~A. Section 38 961,"
                                  " Arizona Revised Statutes, is repealed from and after September 30, 2014.~~\n\nB. The"
                                  " following are repealed from and after June 30, 2014:\n\n1. Laws 2010, chapter 1,"
                                  " section 2.")])  # fmt: skip
    e, _ = _repeal(listed)
    assert e["never_took_effect"]["struck"] is True and "amended_by" not in e
    late = _delayed_repeal_db([(2, 2015, "1", "2015-08-06", "amend", "4", "Section 38-961, Arizona Revised Statutes, is"
                                " repealed from and after September 30, 2020.")])  # fmt: skip
    e, _ = _repeal(late)
    assert e["effective"] == "2014-10-01" and "amended_by" not in e and "never_took_effect" not in e


def test_a_delayed_repeal_whose_amendment_is_not_read_has_no_date_and_a_version_repeal_cancels_nothing():
    """Laws 2008, ch. 243, sec. 6 (41-608.04): Laws 2013, ch. 168 repealed sec. 6 as amended by one 2012 act, and Laws
    2018, ch. 199 amended it again (another version went on); Laws 2026, ch. 134, sec. 9's text is held without the
    section as amended."""
    con = _delayed_repeal_db([
        (2, 2012, "281", "2012-08-02", "amend", "2", "Section 38-961, Arizona Revised Statutes, is repealed from and"
         " after December 31, 2043 2018."),
        (3, 2013, "168", "2013-09-13", "repeal", "6", "Laws 2012, chapter 287, section 2, as amended by Laws 2012,"
         " chapter 241, section 8, is repealed."),
        (4, 2018, "199", "2018-08-03", "amend", "3", "Section 38-961, Arizona Revised Statutes, is repealed from and"
         " after December 31, 2648 2026."),
        (5, 2026, "134", "2026-09-12", "amend", "9", "Sec. 9. Laws 2012, chapter 287, section 2 is amended to read:"),
    ])  # fmt: skip
    e, caveats = _repeal(con)
    assert "never_took_effect" not in e
    assert e["effective"] is None and e["uncertain"] and e["effective_as_amended"]["date"] is None
    assert e["effective_last_read"] == "2027-01-01"  # 2018 ch. 199's, not shown as the date in force
    text = next(c["text"] for c in caveats if c["code"] == "effective_uncertain" and "not read" in c["text"])
    assert "(moved by a later act to 2027-01-01); Laws 2026, ch. 134, sec. 9 amended that section" in text
    assert "gives this repeal no date" in text


def test_councils_unit_citation_is_spelled_out_in_a_caveat():
    assert store._spelled_unit("Title 38, Ch. 6, Art. 1") == "title 38, chapter 6, article 1"
    assert store._spelled_unit("26-107") == "26-107"


def test_a_repeal_date_comes_from_the_sentence_naming_the_section_and_a_garbled_struck_number_is_struck():
    """Laws 2001, ch. 114, sec. 6 struck "~~A. Section 28 $528 ... is repealed from and after December 31, 2005.~~" and
    kept B, 30-723's repeal from and after December 31, 2003: 28-8528's repeal was struck, not moved to 30-723's date."""
    con = _delayed_repeal_db([(2, 2013, "1", "2013-09-13", "amend", "4", "Sec. 2. _Delayed repeal ~~AA. Section 38 $961,"
                               " Arizona Revised Statutes, is repealed from and after December 31, 2015.~~\n\nB. Section"
                               " 30- 723, Arizona Revised Statutes, is repealed from and after December 31, 2013.")])  # fmt: skip
    e, _ = _repeal(con)
    assert e["never_took_effect"]["struck"] is True and "amended_by" not in e and e["effective"] == "2014-10-01"


def test_the_repeal_reader_takes_the_forms_the_print_uses():
    con = _delayed_repeal_db([])

    def dates(text: str, sec: str = "38-961") -> list[str]:
        con.execute("DELETE FROM act_units WHERE act_id = 9")
        con.execute(
            "INSERT INTO act_units (act_id, number, kind, body_z) VALUES (9, '1', 'x', ?)", (zlib.compress(text.encode()),)
        )
        return store._repeal_dates(con, {"act_id": 9, "act_section": "1", "year": 2009}, sec, "")

    # 2009 ch. 33 sec. 26: a taxable-year repeal, and a period inside the sentence
    assert dates(
        "Section 38-961, Arizona Revised Statutes, as amended by ~~this act~~ LAWS 2008. CHAPTER 290, SECTION 2,"
        " is repealed FOR TAXABLE YEARS BEGINNING from and after December 31, 2017."
    ) == ["2018-01-01"]
    # 1990 ch. 379: the struck date unmarked, the new one marked as added
    assert dates(
        "Sections 38-961 and 3-910, Arizona Revised Statutes, are repealed from and after June30 ++December 31,++ 2012."
    ) == ["2013-01-01"]
    # 2022 ch. 314 sec. 8: a struck month standing alone, its day and year left
    assert dates("Section 38-961. Arizona Revised Statutes, is repealed from and after ~~June~~ 30-2023 DECEMBER 31, 2022.") == [
        "2023-01-01"
    ]
    # 2003 ch. 223 sec. 9: the struck year printed before the new month
    assert dates("Section 38-961, Arizona Revised Statutes, is repealed from and after ~~December34,~~ 2063 JULY 1, 2010.") == [
        "2010-07-02"
    ]
    # 2012 ch. 343 sec. 18: a number's title marked struck with the word before it
    assert dates(
        "Sections 41-1511, ~~and 38-~~ 1083.03, ~~38-~~ 961 AND 43-1164.04, Arizona Revised Statutes, are"
        " repealed from and after December 31, 2045 2020."
    ) == ["2021-01-01"]
    # 2004 ch. 185 sec. 5: a date on each of two conditions
    assert dates("1. IF X, section 38-961, Arizona Revised Statutes, is repealed from and after June 30, 2015.\n\n2. IF"
                 " NOT, SECTION 38-961, ARIZONA REVISED STATUTES, IS REPEALED FROM AND AFTER JUNE 30, 2016.") == [
        "2015-07-01", "2016-07-01"]  # fmt: skip
    assert store._moved_repeal_date(con, [{"act_id": 9, "act_section": "1", "year": 2009, "label": "x"}], "38-961", "") is None


def test_an_amendment_after_the_date_setting_dates_on_conditions_leaves_the_repeal_unsettled():
    """46-341's article: Laws 2003, ch. 223 moved the repeal to July 1, 2004; Laws 2004, ch. 185, in force August 25,
    2004, set June 30, 2005 or 2006 on whether Congress reauthorized welfare reform by July 1, 2004."""
    con = _delayed_repeal_db([
        (2, 2014, "1", "2014-03-01", "amend", "3", "Section 38-961, Arizona Revised Statutes, is repealed from and"
         " after September 30, 2015."),
        (3, 2015, "2", "2015-11-01", "amend", "4", "1. IF X, section 38-961, Arizona Revised Statutes, is repealed from"
         " and after June 30, 2016.\n\n2. IF NOT, SECTION 38-961, ARIZONA REVISED STATUTES, IS REPEALED FROM AND AFTER"
         " JUNE 30, 2017."),
    ])  # fmt: skip
    e, caveats = _repeal(con)
    assert e["effective"] is None and e["effective_last_read"] == "2015-10-01"
    assert e["amended_after_date"]["effective"] == "2015-11-01"
    assert any("set later dates on a condition: whether the repeal took effect is not settled" in c["text"] for c in caveats)
    # one later date set after the date passed changed nothing (15-2021: 2005 ch. 287 after July 1, 2005)
    one = _delayed_repeal_db([(3, 2015, "2", "2015-08-01", "amend", "4", "Section 38-961, Arizona Revised Statutes, is"
                               " repealed from and after June 30, 2016.")])  # fmt: skip
    e, _ = _repeal(one)
    assert e["effective"] == "2014-10-01" and "amended_after_date" not in e


def test_a_repeal_that_followed_a_renumbered_section_leaves_the_old_numbers_history():
    """38-962: Laws 2017, ch. 76 renumbered it 38-672; Laws 2022, ch. 377, sec. 2 amended its delayed repeal to read
    "Section ~~38-962~~ 38-672": the repeal went with the section."""
    con = _delayed_repeal_db([(3, 2013, "377", "2013-09-13", "amend", "2", "Section ~~38-961~~ 38-672, Arizona Revised"
                               " Statutes, is repealed from and after December 31, 2026.")])  # fmt: skip
    con.execute("INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date)"
                " VALUES (2, 's', 2013, 'act', '76', 'p2', 'general', '2013-08-01')")  # fmt: skip
    con.execute("INSERT INTO act_sections (act_id, act_section, action, section, new_number, target_kind, confidence)"
                " VALUES (2, '5', 'renumber', '38-961', '38-672', 'ars', 'high')")  # fmt: skip
    out = store.get_section_history(con, "38-961")
    assert [e["action"] for e in out["result"]["events"] if e["action"] != "mention"] == ["add", "renumber"]
    text = next(c["text"] for c in out["caveats"] if c.get("renumbered_to") == "38-672" and c["code"] == "scheduled_repeal")
    assert "names 38-672 in that repeal: it went with the section" in text and "Ask for 38-672." in text


def test_a_cancellation_repeated_after_the_date_is_not_settled():
    """36-448.07: Laws 1993, ch. 208, sec. 3 repealed Laws 1990, ch. 292, sec. 16 before its July 1, 1993 date, and Laws
    1994, ch. 189, sec. 23 repealed it again after: neither "never took effect" nor a plain repeal."""
    con = _delayed_repeal_db([
        (2, 2014, "1", "2014-04-01", "repeal", "3", "Laws 2012, chapter 287, section 2 is repealed."),
        (3, 2015, "2", "2015-07-01", "repeal", "23", "Laws 2012, chapter 287, section 2 is repealed."),
    ])  # fmt: skip
    e, caveats = _repeal(con)
    assert "never_took_effect" not in e and e["uncertain"] == 1 and e["effective"] == "2014-10-01"
    text = next(c["text"] for c in caveats if "repealed it again after the date" in c["text"])
    assert "Laws 2014, ch. 1, sec. 3" in text and "Laws 2015, ch. 2, sec. 23" in text and "not settled" in text


def test_a_repeal_as_added_by_this_act_attaches_only_to_a_section_the_act_adds():
    """Laws 2011, ch. 285, sec. 3 repeals "Section 14-1101 ... as added by this act"; the act adds 14-1104."""
    con = _db()
    con.execute("INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date)"
                " VALUES (1, 's', 2011, 'act', '285', 'p1', 'general', '2011-07-20')")  # fmt: skip
    con.execute("INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence, basis, eff_kind,"
                " eff_date) VALUES (1, '1', 'add', '14-1104', 'ars', 'high', NULL, NULL, NULL), (1, '3', 'repeal',"
                " '14-1101', 'ars', 'high', 'as added by this act', 'stated', '2016-07-01')")  # fmt: skip
    out = store.get_section_history(con, "14-1101")
    assert not [e for e in out["result"]["events"] if e["action"] == "repeal"]
    assert any("the act adds 14-1104, not 14-1101" in c["text"] for c in out["caveats"] if c["code"] == "ambiguous")


def test_get_section_gives_a_moved_repeal_the_date_the_history_gives():
    """15-2021: Laws 2002, ch. 330, sec. 43's July 1, 2004, moved to July 1, 2005 by Laws 2003, 1st S.S., ch. 2."""
    con = _delayed_repeal_db([(2, 2014, "190", "2014-07-24", "amend", "12", "Section 38-961, Arizona Revised Statutes,"
                               " is repealed from and after September 30, 2017.")])  # fmt: skip
    con.executemany("INSERT INTO compilations (year) VALUES (?)", [(2012,), (2020,)])
    con.executemany("INSERT INTO coverage VALUES (?, 38, 'x', 100, 100)", [(2012,), (2020,)])
    con.execute("INSERT INTO sections VALUES ('38-961', 38, '[2012]', NULL, NULL)")
    con.execute("INSERT INTO section_versions (section, title, chapter, article, compilation_year, path, source, body_z)"
                " VALUES ('38-961', 38, 6, 1, 2012, 'x', 'wayback', ?)", (index.z("# 38-961"),))  # fmt: skip
    rep = next(c for c in store.get_section(con, "38-961")["caveats"] if c["code"] == "repealed")
    assert "repealed 38-961 effective 2017-10-01" in rep["text"]


def test_an_amendment_whose_restated_section_is_a_unit_of_its_own_is_read_from_it():
    """Laws 2026, ch. 134, sec. 9 ("Laws 2008, chapter 243, section 6 ... is amended to read:") holds the lead-in only;
    the splitter filed the restated "Sec. 6. Delayed repeal ... December 31, ~~2026~~ 2031" as unit 6. Laws 2026, ch.
    137's amending section number was not read at all (Council lists the amendment)."""
    con = _delayed_repeal_db([(2, 2013, "134", "2013-09-13", "amend", "9", "Sec. 9. Laws 2012, chapter 287, section 2,"
                               " as amended by Laws 2012, chapter 1, section 2, is amended to read:")])  # fmt: skip
    con.execute("INSERT INTO act_units (act_id, number, kind, body_z) VALUES (2, '2', 'x', ?)", (zlib.compress(
        b"Sec. 2. Delayed repeal\n\nSection 38-961, Arizona Revised Statutes, is repealed from and after September 30,"
        b" ~~2014~~ 2031."),))  # fmt: skip
    e, _ = _repeal(con)
    assert e["effective"] == "2031-10-01" and e["effective_as_enacted"] == "2014-10-01"
    # the act's own unit of that number, not headed as a repeal or without struck words, is not taken
    con.execute("UPDATE act_units SET body_z = ? WHERE act_id = 2 AND number = '2'", (zlib.compress(
        b"Sec. 2. Appropriation; Section 38-961, Arizona Revised Statutes, is repealed from and after June 30, 2031."),))  # fmt: skip
    e, _ = _repeal(con)
    assert e["effective"] is None and e["effective_last_read"] == "2014-10-01"


def test_a_repeal_moved_to_a_sessions_sine_die_adjournment_takes_the_day_after_it():
    """Laws 2007, ch. 234, sec. 2 moved 15-103's repeal to "THE DATE OF THE SINE DIE ADJOURNMENT OF THE FORTY-EIGHTH
    LEGISLATURE, SECOND REGULAR SESSION": June 27, 2008 in the sessions table, so from and after it is 2008-06-28."""
    import sqlite3

    from azlex_mcp import store

    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE sessions (legislature, session, sine_die)")
    con.execute("INSERT INTO sessions VALUES (48, '2nd Regular Session', '2008-06-27')")
    text = (
        "A. Section 15-103, Arizona Revised Statutes, is repealed from and after THE DATE OF THE SINE DIE ADJOURNMENT OF "
        "THE FORTY-EIGHTH LEGISLATURE, SECOND REGULAR SESSION."
    )
    assert "June 27, 2008." in store._sine_die_dated(con, text)
    assert store._sine_die_dated(con, text.replace("FORTY-EIGHTH", "FORTY-NINTH")) == text.replace("FORTY-EIGHTH", "FORTY-NINTH")
    assert [store._ordinal_number(w) for w in ("forty-eighth", "fiftieth", "nineteenth", "fifty-seventh", "forty")] == [
        48,
        50,
        19,
        57,
        None,
    ]


def test_a_repeal_of_a_section_the_sentence_names_as_amended_by_this_act_is_no_misread_own_repeal():
    import zlib

    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE act_units (act_id, number, body_z)")
    body = (
        "Sec. 8. Conditional repeal If voluntary contributions are not paid ..., sections 42-14151 and 42-14153, Arizona"
        " Revised Statutes, as amended by this act and section 42-14155, Arizona Revised Statutes, as added by this act"
        " are repealed."
    )  # Laws 2000, ch. 384, sec. 8
    con.execute("INSERT INTO act_units VALUES (1, '8', ?)", (zlib.compress(body.encode()),))
    e = {"act_id": 1, "act_section": "8"}
    assert [store._named_as(con, e, s) for s in ("42-14151", "42-14153", "42-14155", "42-14156")] == [
        "amended by this act",
        "amended by this act",
        "added by this act",
        None,
    ]


def test_two_vision_readers_words_for_a_restated_section_the_ocr_misread_are_read_first(tmp_path):
    """Laws 2023, ch. 26 restates Laws 2018, 1st S.S., ch. 1, sec. 7 as "Section | 3-3423 ... is repealed from and after
    ~~done 342433~~ JUNE 30, 2028": the OCR's number names no section. The readers' words (restated_readings) are read
    in place of the OCR; the index loads them from the TSV under the act that restates the section."""
    con = _delayed_repeal_db([(2, 2013, "26", "2013-09-13", "amend", "1", "Sec. 1. Laws 2012, chapter 287, section 2"
                               " is amended to read:\n\nSec. 2. Repeal\n\nSection | 8-961, Arizona Revised Statutes, is"
                               " repealed from and after ~~done 342433~~ JUNE 30, 2028.")])  # fmt: skip
    e, _ = _repeal(con)
    assert e["effective"] is None and e["effective_last_read"] == "2014-10-01"  # the OCR's number names no section
    tsv = tmp_path / "restated_readings.tsv"
    tsv.write_text(
        "# a comment\nyear\tsession_slug\tchapter\ttarget_year\ttarget_chapter\ttarget_section\ttext\tpages\n"
        "2013\ts\t26\t2012\t287\t2\tSection 38-961, Arizona Revised Statutes, is repealed from and after ~~September"
        " 30, 2014~~ JUNE 30, 2028.\t1:2\n"
        "2013\ts\t99\t2012\t287\t2\tnot an act the index holds\t1:3\n",
        encoding="utf-8",
    )
    assert index.load_restated_readings(con, tsv, log=lambda *_: None) == {"rows": 2, "loaded": 1, "no_act": 1}
    e, _ = _repeal(con)
    assert e["effective"] == "2028-07-01" and e["effective_as_enacted"] == "2014-10-01"
    # the restated section striking its repeal of the chapter whole: the repeal of the chapter never took effect
    con.execute(
        "UPDATE restated_readings SET text = '~~A. Title 38, chapter 6, Arizona Revised Statutes, as added by this act,"
        " is repealed from and after July 1, 2028.~~ ~~B.~~ Section 2 of this act is repealed on December 31, 2013.'"
    )
    a = {"act_id": 2, "act_section": "1", "target": (2012, "287", "2")}
    assert store._repeal_struck(con, a, "38-961", "Title 38, chapter 6")
    assert not store._repeal_struck(con, a, "38-961")  # not a repeal of its chapter
    assert not store._repeal_struck(con, a, "38-961", "Title 39, chapter 6")


def test_a_repeal_whose_act_adds_the_sections_anew_keeps_its_date_as_enacted():
    # 1989 ch. 294 sec. 4 repeals 3-901 to 3-910 and sec. 6 adds them anew; 1990 ch. 379 postponed both, but only the
    # repeal's postponement is read, so its date stays as enacted and the repeal goes before the add
    assert (1989, "39th-legislature-1st-regular-session", "294", "4") in store._REPEAL_DATE_KEPT


def test_a_cancelled_scheduled_repeal_did_not_take_effect_under_its_own_provision_only():
    # 37-101: Laws 1988, ch. 239, sec. 4 repealed Title 37 chapters 1 and 2 from 1999; Laws 1991, ch. 8 repealed that
    # section and restated the repeal in a termination section (41-2998.14): the caveat must not say there was no repeal
    repeal = {"action": "repeal"}
    one = store._unmade_tail([repeal])
    assert one.startswith(": that change did not take effect under that provision.")
    assert "enacted again elsewhere" in one
    assert store._unmade_tail([repeal, {"action": "expire"}]).startswith(": those changes did not take effect under those")
    assert store._unmade_tail([{"action": "amend"}]) == ": that change never took effect."
    mixed = store._unmade_tail([repeal, {"action": "amend"}])
    assert "never took effect" in mixed and "enacted again elsewhere" in mixed


def _sorted_history(events: list[dict]) -> list[dict]:
    """Sort as the section history does: the full history sort where the store has one, else the order key."""
    store._cancelled_at(events)
    full = getattr(store, "_history_sort", None)
    if full:
        full(events)
    else:
        events.sort(key=store._history_order)
    return events


def _ev(year, chapter, act_id, action, effective, sec="1", **kw):
    slug = f"{year}-regular"
    return {"year": year, "session_slug": slug, "chapter": chapter, "act_id": act_id, "action": action,
            "effective": effective, "act_section": sec, "act_kind": "act", "basis": None, **kw}  # fmt: skip


def test_a_cancelled_repeal_sorts_at_its_cancellation_not_after_the_real_repeal():
    # 49-373: 1989 ch. 280 sec. 6's repeal from 2000 was cancelled by 1991 ch. 8 (1991-09-21); 1998 ch. 72 sec. 13
    # repealed the section on 1998-08-21. The cancelled repeal must not end the history
    add = _ev(1989, "280", 1, "add", "1989-09-15", "5")
    nte = _ev(
        1989, "280", 1, "repeal", "2000-01-01", "6", never_took_effect={"by": "Laws 1991, ch. 8", "effective": "1991-09-21"}
    )
    real = _ev(1998, "72", 2, "repeal", "1998-08-21", "13")
    assert [e["action"] for e in _sorted_history([add, real, nte])] == ["add", "repeal", "repeal"]
    assert _sorted_history([add, real, nte])[-1] is real
    # never before its own act's other events: an act whose add is later than the cancellation keeps the add's place
    late_add = {**add, "effective": "1992-01-01"}
    nte2 = {**nte, "never_took_effect": {"by": "x", "effective": "1990-01-01"}}
    assert [e is nte2 for e in _sorted_history([nte2, late_add])] == [False, True]
    # no cancellation date (a failed condition, a struck text with no day): stays where it is
    still = {**nte, "never_took_effect": {"by": "x", "effective": None}}
    assert not store._cancelled_at([still])
    # a cancellation before the act's own year moves nothing
    early = {**nte, "never_took_effect": {"by": "x", "effective": "1988-12-31"}}
    assert not store._cancelled_at([add, early])


def test_a_cancelled_change_never_sorts_before_the_add_that_made_the_section():
    # 42-5029: 1997 ch. 150 renumbers the section in from January 1, 1999; 1998 3rd S.S. ch. 1 sec. 52 amends it from
    # that day and was cancelled on July 9, 1998: it may not open the history before the renumbering in
    renumber_in = _ev(1997, "150", 1, "renumber_in", "1999-01-01", "3")
    nte = _ev(
        1998,
        "1",
        2,
        "amend",
        "1999-01-01",
        "52",
        never_took_effect={"by": "Laws 1998, 5th S.S., ch. 1", "effective": "1998-07-09"},
    )
    assert _sorted_history([nte, renumber_in]) == [renumber_in, nte]
    # an add dated after the cancelled change's own date is no floor: the change goes to its cancellation
    later_add = _ev(2001, "9", 3, "add", "2001-07-01")
    nte3 = _ev(1998, "1", 2, "repeal", "2000-01-01", "52", never_took_effect={"by": "x", "effective": "1998-07-09"})
    out = _sorted_history([renumber_in, later_add, nte3])
    assert out.index(nte3) < out.index(later_add)


def test_a_change_cancelled_after_the_section_began_stays_at_its_cancellation_whatever_is_added_later():
    # 49-442: renumbered in 1987; 1990 ch. 42 sec. 14 repeals it from 2001, cancelled on 1991-09-21; 1992 ch. 299
    # amends it; 2000 ch. 353 repeals it and adds it anew. The section stood at the cancellation, so the later add is no
    # floor: the cancelled repeal stays in 1991, and the history does not end on it
    renumber_in = _ev(1986, "368", 1, "renumber_in", "1987-07-01", "37")
    nte = _ev(
        1990, "42", 2, "repeal", "2001-01-01", "14", never_took_effect={"by": "Laws 1991, ch. 298", "effective": "1991-09-21"}
    )
    amend = _ev(1992, "299", 3, "amend", "1993-09-01", "29")
    repeal = _ev(2000, "353", 4, "repeal", "2000-07-18", "9")
    add = _ev(2000, "353", 4, "add", "2000-07-18", "10")
    out = _sorted_history([add, repeal, amend, nte, renumber_in])
    assert out.index(renumber_in) < out.index(nte) < out.index(amend)
    assert out[-1] is not nte


def test_an_add_on_the_cancellation_day_still_begins_the_section():
    # 4-203.03: 1988 ch. 130 adds it and repeals it later, both cancelled on July 8, 1988, the day 1988 ch. 294's add
    # takes effect: that add begins the section, and the cancelled changes follow it (in their act's own order)
    add = _ev(1988, "294", 2, "add", "1988-07-08", "3")
    nte_add = _ev(
        1988, "130", 1, "add", "1988-09-15", "2", never_took_effect={"by": "Laws 1988, ch. 294", "effective": "1988-07-08"}
    )
    nte_rep = _ev(
        1988, "130", 1, "repeal", "1992-07-01", "5", never_took_effect={"by": "Laws 1988, ch. 294", "effective": "1988-07-08"}
    )
    out = _sorted_history([nte_rep, nte_add, add])
    assert out[0] is add


def test_a_version_repeals_continuation_passes_over_a_cancelled_change_and_no_working_key_is_shown():
    """2000 ch. 1 repeals 3-448 "as amended by Laws 1999, chapter 5, section 1"; 2001 ch. 2 amends it from 2003, but
    2002 ch. 3 repeals that session-law section first; 2004 ch. 4 amends it. The section continued by 2004 ch. 4's
    amendment, not by the cancelled one, which sorts at its cancellation in 2002."""
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date) VALUES"
        " (1, '44th-legislature-2nd-regular-session', 2000, 'act', '1', 'a', 'general', '2000-07-18'),"
        " (2, '45th-legislature-1st-regular-session', 2001, 'act', '2', 'b', 'general', '2001-08-09'),"
        " (3, '45th-legislature-2nd-regular-session', 2002, 'act', '3', 'c', 'general', '2002-08-22'),"
        " (4, '46th-legislature-2nd-regular-session', 2004, 'act', '4', 'd', 'general', '2004-08-25')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, basis, target_kind, confidence, eff_kind, eff_date)"
        " VALUES (1, '1', 'repeal', '3-448', 'as amended by Laws 1999, chapter 5, section 1', 'ars', 'high', NULL, NULL),"
        " (2, '1', 'amend', '3-448', NULL, 'ars', 'high', 'stated', '2003-01-01'),"
        " (4, '1', 'amend', '3-448', NULL, 'ars', 'high', NULL, NULL)"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, target_kind, confidence, target_year, target_session,"
        " target_chapter, target_section, target_act_id) VALUES (3, '1', 'repeal', 'session_law', 'high', 2001, 'regular',"
        " '2', '1', 2)"
    )
    out = store.get_section_history(con, "3-448")
    events = [e for e in out["result"]["events"] if e["action"] != "mention"]
    assert [(e["year"], e["action"]) for e in events] == [(2000, "repeal"), (2001, "amend"), (2004, "amend")]
    assert events[1]["never_took_effect"]["effective"] == "2002-08-22"
    assert events[0]["version_only"]["section_continued"]["act"].startswith("Laws 2004, ch. 4")
    assert not [k for e in out["result"]["events"] for k in e if k.startswith("_")]


def test_a_change_cancelled_before_the_number_was_added_again_is_of_the_earlier_section():
    """3-108: 1989 ch. 162 adds it from 1991; 1990 ch. 374 sec. 448 repeals it from 2002, but 1991 ch. 298 repeals that
    session-law section first; 1997 ch. 221 repeals it and 1998 ch. 241 adds the number again. The cancelled repeal,
    dated after the re-add, is of the section that held the number in 1991, not of the one added in 1998; a change of
    an act after the add (1999 ch. 6, cancelled by 1999 ch. 7) stays with the section it was made to."""
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date) VALUES"
        " (1, '39th-legislature-1st-regular-session', 1989, 'act', '162', 'a', 'general', '1991-01-01'),"
        " (2, '39th-legislature-2nd-regular-session', 1990, 'act', '374', 'b', 'general', '1990-09-27'),"
        " (3, '40th-legislature-1st-regular-session', 1991, 'act', '298', 'c', 'general', '1991-09-21'),"
        " (4, '43rd-legislature-1st-regular-session', 1997, 'act', '221', 'd', 'general', '1997-07-21'),"
        " (5, '43rd-legislature-2nd-regular-session', 1998, 'act', '241', 'e', 'general', '1998-08-21'),"
        " (6, '44th-legislature-1st-regular-session', 1999, 'act', '6', 'f', 'general', '1999-08-06'),"
        " (7, '44th-legislature-1st-regular-session', 1999, 'act', '7', 'g', 'general', '1999-08-06')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence, eff_kind, eff_date)"
        " VALUES (1, '3', 'add', '3-108', 'ars', 'high', NULL, NULL),"
        " (2, '448', 'repeal', '3-108', 'ars', 'high', 'stated', '2002-01-01'),"
        " (4, '3', 'repeal', '3-108', 'ars', 'high', NULL, NULL),"
        " (5, '1', 'add', '3-108', 'ars', 'high', NULL, NULL),"
        " (6, '1', 'amend', '3-108', 'ars', 'high', 'stated', '2001-01-01')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, target_kind, confidence, target_year, target_session,"
        " target_chapter, target_section, target_act_id) VALUES (3, '46', 'repeal', 'session_law', 'high', 1990,"
        " 'regular', '374', '448', 2), (7, '1', 'repeal', 'session_law', 'high', 1999, 'regular', '6', '1', 6)"
    )
    res = store.get_section_history(con, "3-108")["result"]
    [era] = res["reused_number_eras"]
    # which section each belongs to; where in the earlier one it goes is the history order's (at its cancellation)
    assert sorted((e["year"], e["action"]) for e in era["events"] if e["action"] != "mention") == [
        (1989, "add"), (1990, "repeal"), (1997, "repeal")
    ]  # fmt: skip
    assert next(e for e in era["events"] if e["year"] == 1990)["never_took_effect"]["effective"] == "1991-09-21"
    assert [(e["year"], e["action"]) for e in res["events"] if e["action"] != "mention"] == [(1998, "add"), (1999, "amend")]


def test_a_conditional_change_council_dates_is_met_by_the_voters_approval_of_the_measure_it_waits_on():
    """38-856.04: Laws 2016, ch. 2 (SB 1428, 52nd Legislature, 2nd regular session), sec. 13 repeals it; sec. 22 makes
    the repeal wait on the voters' approval of S.C.R. 1019 of that session at the special election of May 17, 2016,
    Proposition 124, approved. Council's table lists the repeal "G". get_section said the condition was met; the
    history gave Council's date but neither the vote nor a firm date, and a caveat that the date was not firm. (The
    vote figures here are the fixture's.)"""
    con = _db()
    slug = "52nd-legislature-2nd-regular-session"
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date, measure_year,"
        " measure_number) VALUES (1, ?, 2016, 'act', '2', 'a', 'general', '2016-08-06', NULL, NULL),"
        " (2, ?, 2016, 'resolution', 'SCR-1019', 'b', 'general', '2016-08-06', 2016, 124)",
        (slug, slug),
    )
    con.execute(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, passed) VALUES"
        " (?, 2016, 124, '2016 Special', 1000, 900, 1)",
        (slug,),
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence, eff_kind, eff_date,"
        " eff_uncertain) VALUES (1, '13', 'repeal', '38-856.04', 'ars', 'high', 'conditional', NULL, 1)"
    )
    body = "Sec. 22. Conditional enactment\nA. Sections 38-856, 38-856.01, 38-856.02, 38-856.03 and 38-856.04, Arizona"
    body += " Revised Statutes, as repealed by this act, ... do not become effective unless the Constitution of Arizona is"
    body += " amended as prescribed in Senate concurrent resolution 1019, fifty-second legislature, second regular"
    body += " session, by vote of the people at the special election conducted on May 17, 2016."
    con.execute(
        "INSERT INTO act_units (act_id, number, kind, body_z) VALUES (1, '22', 'conditional', ?)", (zlib.compress(body.encode()),)
    )
    con.execute(
        "INSERT INTO council_sections (session_slug, year, section, action, chapter, act_section, effective, act_id, matched)"
        " VALUES (?, 2016, '38-856.04', 'repeal', '2', '13', 'G', 1, 'section')",
        (slug,),
    )
    out = store.get_section_history(con, "38-856.04")
    (e,) = out["result"]["events"]
    assert e["effective_source"] == "Legislative Council's Table of Sections Affected: G"
    assert e["condition_met"] == "the voters approved Proposition 124 (2016 Special)"
    assert not e["uncertain"]
    assert "effective_uncertain" not in {c["code"] for c in out["caveats"]}


_UNSETTLED = "This act is effective only if the United States approves the waiver."


def _acts(con: sqlite3.Connection, acts: list[tuple], rows: list[tuple]) -> None:
    """acts: (id, year, chapter, effective date); rows: (act id, act section, action, section, new number, conditional)."""
    con.executemany(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, effective_date, effective_kind, path)"
        " VALUES (?, 's', ?, 'act', ?, ?, 'general', 'p' || ?1)",
        acts,
    )
    con.executemany(
        "INSERT INTO act_sections (act_id, act_section, action, section, new_number, target_kind, confidence, eff_kind,"
        " eff_uncertain, eff_clause) VALUES (?, ?, ?, ?, ?, 'ars', 'high', ?, ?, ?)",
        [
            (a, n, act, sec, new, "conditional" if c else None, int(c), _UNSETTLED if c else None)
            for a, n, act, sec, new, c in rows
        ],
    )


def test_an_unsure_change_to_the_earlier_section_under_the_number_keeps_the_caveat():
    """A change on an unsettled condition to the section a number held before another was renumbered into it is shown
    under earlier_section_with_this_number: the caveat that some events have no firm date stays."""
    con = _db()
    _acts(con, [(1, 1990, "10", "1990-09-27"), (2, 1995, "20", "1995-07-13")],
          [(1, "3", "amend", "41-9001", None, True), (2, "4", "renumber", "41-9050", "41-9001", False)])  # fmt: skip
    out = store.get_section_history(con, "41-9001")
    (e,) = out["result"]["earlier_section_with_this_number"]["events"]
    assert e["uncertain"]
    assert "effective_uncertain" in {c["code"] for c in out["caveats"]}


def test_an_unsure_change_in_an_earlier_era_keeps_the_caveat():
    """A change on an unsettled condition to a section repealed before the number was added again is shown in a
    reused-number era: the caveat that some events have no firm date stays."""
    con = _db()
    _acts(con, [(1, 1969, "5", "1969-06-20"), (2, 1970, "6", "1970-06-20"), (3, 1981, "1", "1981-04-29")],
          [(1, "2", "amend", "15-9211", None, True), (2, "39", "repeal", "15-9211", None, False),
           (3, "4", "add", "15-9211", None, False)])  # fmt: skip
    con.execute("INSERT INTO compilations (year, section_files, titles) VALUES (2024, 1, 1)")
    out = store.get_section_history(con, "15-9211")
    (era,) = out["result"]["reused_number_eras"]
    assert era["events"][0]["uncertain"]
    assert "effective_uncertain" in {c["code"] for c in out["caveats"]}


def test_a_condition_already_met_under_councils_date_is_firm_and_keeps_its_text():
    """A change whose condition_met an earlier step set (a reviewed condition), listed G by Council: the date is firm,
    and the voters' result does not replace the text already given."""
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date)"
        " VALUES (1, 's', 2016, 'act', '2', 'a', 'general', '2016-08-06')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence, eff_kind, eff_date,"
        " eff_uncertain) VALUES (1, '13', 'repeal', '38-9856', 'ars', 'high', 'conditional', NULL, 1)"
    )
    con.execute(
        "INSERT INTO council_sections (session_slug, year, section, action, chapter, act_section, effective, act_id, matched)"
        " VALUES ('s', 2016, '38-9856', 'repeal', '2', '13', 'G', 1, 'section')"
    )
    e = {"act_id": 1, "act_section": "13", "action": "repeal", "effective_kind": "conditional", "effective": "2016-08-06",
         "uncertain": 1, "condition_met": "a review row's reading", "clause": None, "year": 2016}  # fmt: skip
    store._undate_conditional(con, "38-9856", {"events": [e]})
    assert e["condition_met"] == "a review row's reading"
    assert e["uncertain"] == 0 and e["effective"] == "2016-08-06"


def _rejected_initiative_db() -> sqlite3.Connection:
    """2001's volume prints Proposition 202, the 2000 initiative the voters rejected, adding 11-1601; Laws 2011, ch. 312
    adds 11-1601 and amends 5-101, which 2003's Proposition 201 (rejected at the 2002 election) also amended."""
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_uncertain,"
        " effective_note) VALUES (1, '45th-legislature-1st-regular-session', 2001, 'measure', 'PROP-202', 'a', 'rejected',"
        " 0, 'Rejected by the voters at the 2000 General election (436,345 yes, 1,027,674 no): it never took effect.'),"
        " (2, '46th-legislature-1st-regular-session', 2003, 'measure', 'PROP-201', 'b', 'rejected', 0,"
        " 'Rejected by the voters at the 2002 General election (234,935 yes, 947,341 no): it never took effect.')"
    )
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date) VALUES"
        " (3, '50th-legislature-1st-regular-session', 2011, 'act', '312', 'c', 'general', '2011-07-20'),"
        " (4, '44th-legislature-2nd-regular-session', 2000, 'act', '9', 'd', 'general', '2000-07-18')"
    )
    con.execute(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, passed, kind) VALUES"
        " ('45th-legislature-1st-regular-session', 2001, 202, '2000 General', 436345, 1027674, 0, 'initiative'),"
        " ('46th-legislature-1st-regular-session', 2003, 201, '2002 General', 234935, 947341, 0, 'initiative')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence) VALUES"
        " (1, '1', 'add', '11-1601', 'ars', 'high'), (3, '1', 'add', '11-1601', 'ars', 'high'),"
        " (4, '1', 'amend', '5-101', 'ars', 'high'), (2, '1', 'amend', '5-101', 'ars', 'high'),"
        " (3, '2', 'amend', '5-101', 'ars', 'high')"
    )
    return con


def test_a_history_says_the_voters_rejected_an_initiative_it_shows():
    """A ballot measure's changes (kind "measure") the voters rejected were never law: the history says so, at its
    start (11-1601) and in its middle (5-101), with its election (the vote is get_act's); the events are left as they were."""
    con = _rejected_initiative_db()
    for sec, prop in (("11-1601", "Proposition 202 was rejected by the voters at the 2000 General election:"
                      " its changes never took effect."), ("5-101", "Proposition 201 was rejected by the voters at"
                      " the 2002 General election: its changes never took effect.")):  # fmt: skip
        out = store.get_section_history(con, sec)
        assert [c["text"] for c in out["caveats"] if c["code"] == "referendum_rejected"] == [prop]
        (e,) = [e for e in out["result"]["events"] if e["chapter"].startswith("PROP-")]
        assert (e["effective_kind"], e["effective"], "referred_as" in e) == ("rejected", None, False)
    narrowed = store.get_section_history(con, "5-101", year_from=2011)
    assert "referendum_rejected" in {c["code"] for c in narrowed["caveats"]}  # the caveats are the whole history's


def test_get_act_on_a_rejected_initiative_says_it_never_took_effect():
    con = _rejected_initiative_db()
    got = [c["text"] for c in store.get_act(con, act_id=1)["caveats"] if c["code"] == "referendum_rejected"]
    assert got == ["This measure was rejected by the voters at the 2000 General election (436,345 yes, 1,027,674 no): it"
                   " never took effect."]  # fmt: skip
    assert not [c for c in store.get_act(con, act_id=3)["caveats"] if c["code"] == "referendum_rejected"]


def test_a_rejected_measure_a_referred_act_already_names_is_not_named_twice():
    """2010's H.C.R. 2001 was Proposition 302 of 2010, rejected; a volume printing the same proposition as a measure
    would name it twice."""
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, measure_year, measure_number,"
        " effective_note) VALUES (1, '49th-legislature-2nd-regular-session', 2010, 'resolution', 'HCR-2001', 'a',"
        " 'rejected', 2011, 302, NULL), (2, '50th-legislature-1st-regular-session', 2011, 'measure', 'PROP-302', 'b',"
        " 'rejected', NULL, NULL, 'Rejected by the voters at the 2010 General election: it never took effect.')"
    )
    con.execute(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, passed) VALUES"
        " ('50th-legislature-1st-regular-session', 2011, 302, '2010 General', 492060, 1142744, 0)"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence) VALUES"
        " (1, '1', 'amend', '42-3372', 'ars', 'high'), (2, '1', 'amend', '42-3372', 'ars', 'high')"
    )
    out = store.get_section_history(con, "42-3372")
    (only,) = [c["text"] for c in out["caveats"] if c["code"] == "referendum_rejected"]
    assert "was referred to the voters and rejected at the 2010 General election" in only
    assert "Proposition 302 was rejected" not in only


def test_a_measure_printing_a_referred_act_with_its_vote_is_not_named_twice():
    """1999's MEASURE-1 is the volume's printing of 1997 ch. 104, referred as Proposition 301 and rejected in 1998: the
    same election and vote, so the history names the referred act alone."""
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, measure_year, measure_number,"
        " effective_note) VALUES (1, '43rd-legislature-1st-regular-session', 1997, 'act', '104', 'a', 'general', 1999,"
        " 301, NULL), (2, '44th-legislature-1st-regular-session', 1999, 'measure', 'MEASURE-1', 'b', 'rejected', NULL,"
        " NULL, 'Rejected by the voters at the 1998 General election (464,776 yes, 494,520 no): it never took effect.')"
    )
    con.execute(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, passed) VALUES"
        " ('44th-legislature-1st-regular-session', 1999, 301, '1998 General', 464776, 494520, 0)"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence) VALUES"
        " (1, '1', 'amend', '13-3420', 'ars', 'high'), (2, '1', 'amend', '13-3420', 'ars', 'high')"
    )
    out = store.get_section_history(con, "13-3420")
    (only,) = [c["text"] for c in out["caveats"] if c["code"] == "referendum_rejected"]
    assert only.startswith("Laws 1997, ch. 104 was referred to the voters and rejected at the 1998 General election")
    assert "measure 1" not in only


def test_articles_repealed_as_composed_of_listed_sections_take_only_those():
    """Laws 1973, ch. 157, sec. 60 repeals title 41, chapter 4, article 3 "as composed of the following listed
    sections" and lists 41-733; 41-739, which Laws 1972, ch. 141 added to the article, is not listed and stayed."""
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date) VALUES"
        " (1, '31st-legislature-1st-regular-session', 1973, 'act', '157', 'a', 'general', '1973-05-08'),"
        " (2, '30th-legislature-2nd-regular-session', 1972, 'act', '141', 'b', 'general', '1972-08-13')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, scope_title, scope_chapter, scope_article,"
        " target_kind, confidence) VALUES (2, '4', 'add', '41-733', NULL, NULL, NULL, 'ars', 'high'),"
        " (2, '4', 'add', '41-739', NULL, NULL, NULL, 'ars', 'high'), (1, '60', 'repeal', NULL, '41', '4', '3', 'ars', 'high')"
    )
    con.execute(
        "INSERT INTO act_units (act_id, number, body_z) VALUES (1, '60', ?)",
        (
            zlib.compress(b"Sec. 60. Repeal Title 41, chapter 4, article 3, Arizona Revised Statutes, as composed of the"
                          b" following listed sections, is repealed. The article repealed by this section consists of the"
                          b" following sections: 1. Section 41-733 as amended by section 2, chapter 46, Laws 1971."),
        ),
    )  # fmt: skip
    con.execute(
        "INSERT INTO section_versions (section, title, chapter, article, compilation_year, version, path) VALUES"
        " ('41-733', '41', '4', '3', 1999, 1, 'p'), ('41-739', '41', '4', '3', 1999, 1, 'q')"
    )

    def repeals(sec: str) -> list:
        return [e["chapter"] for e in store.get_section_history(con, sec)["result"]["events"] if e["action"] == "repeal"]

    assert repeals("41-733") == ["157"]
    assert repeals("41-739") == []
    # a list that gives a range does not print the sections between its ends: the whole article's repeal stands
    con.execute(
        "UPDATE act_units SET body_z = ? WHERE act_id = 1",
        (zlib.compress(b"Sec. 60. Repeal Title 41, chapter 4, article 3, Arizona Revised Statutes, as composed of the"
                       b" following listed sections, is repealed: sections 41-731 through 41-737."),),
    )  # fmt: skip
    assert repeals("41-733") == ["157"]
    assert repeals("41-739") == ["157"]


def test_a_chapters_delayed_repeal_is_read_where_its_act_names_it_in_a_list():
    """Laws 1990, ch. 13, sec. 5: "Title 45, chapter 1, article 1 and chapter 2 ... are repealed on January 1, 2001";
    "Title 37, chapters 1 and 2 ... are repealed on January 1, 1999" (Laws 1988, ch. 239, sec. 4, its month OCR'd "Janvary")."""
    con = _db()
    con.execute(
        "INSERT INTO act_units (act_id, number, body_z) VALUES (1, '5', ?), (2, '4', ?)",
        (
            zlib.compress(b"Sec. 5. Repeal A. Title 45, chapter 1, article 1 and chapter 2, Arizona Revised Statutes, are"
                          b" repealed on January 1, 2001."),
            zlib.compress(b"Sec. 4. Delayed repeal Title 37, chapters 1 and 2, Arizona Revised Statutes, are repealed on"
                          b" Janvary 1, 1999."),
        ),
    )  # fmt: skip
    read = [
        store._scope_unit_reading(con, {"act_id": a, "act_section": u, "scope_chapter": c}, t)[1]
        for a, u, t, c in ((1, "5", "45", "1"), (1, "5", "45", "2"), (2, "4", "37", "1"), (2, "4", "37", "2"))
    ]
    assert read == ["2001-01-01", "2001-01-01", "1999-01-01", "1999-01-01"]
    assert store._scope_unit_reading(con, {"act_id": 2, "act_section": "4", "scope_chapter": "3"}, "37")[1] is None


def _order(events: list[dict]) -> list[tuple]:
    return [(e["act_section"], e["action"]) for e in _sorted_history(events)]


def test_an_amendment_of_the_section_an_act_renumbers_in_follows_the_renumbering():
    # 32-701: Laws 2003, ch. 82, sec. 1 repeals 32-701; sec. 2 renumbers 32-701.01 as 32-701 "and, as so renumbered,
    # is amended to read"
    day = "2003-09-18"
    rep = _ev(2003, "82", 1, "repeal", day, "1")
    amend = _ev(2003, "82", 1, "amend", day, "2", basis="as so renumbered, is amended")
    into = _ev(2003, "82", 1, "renumber_in", day, "2", new_number="32-701.01")
    assert _order([amend, into, rep]) == [("1", "repeal"), ("2", "renumber_in"), ("2", "amend")]


def test_an_amendment_as_transferred_and_renumbered_by_another_section_follows_it_with_no_basis_read():
    # 13-701: Laws 1978, ch. 201, sec. 98 renumbers 13-701 to 13-601, sec. 104 renumbers 13-901 to 13-701, and sec. 105
    # amends "13-701, as transferred and renumbered by section 104 of this act" (no basis stored)
    day = "1978-10-01"
    away = _ev(1978, "201", 1, "renumber", day, "98", new_number="13-601")
    into = _ev(1978, "201", 1, "renumber_in", day, "104", new_number="13-901")
    amend = _ev(1978, "201", 1, "amend", day, "105")
    assert _order([into, amend, away]) == [("98", "renumber"), ("104", "renumber_in"), ("105", "amend")]


def test_an_amendment_as_added_by_another_section_of_its_act_follows_the_add():
    # 8-208: Laws 1997, ch. 220, sec. 10 repeals it, sec. 11 adds it anew, sec. 12 amends it "as added by section 11 of
    # this act"
    day = "1997-07-21"
    rep = _ev(1997, "220", 1, "repeal", day, "10")
    add = _ev(1997, "220", 1, "add", day, "11")
    amend = _ev(1997, "220", 1, "amend", day, "12", basis="as added by section 11 of this act")
    assert _order([amend, add, rep]) == [("10", "repeal"), ("11", "add"), ("12", "amend")]


def test_an_amendment_in_an_earlier_act_section_than_the_renumbering_in_stays_before_it():
    # the act amends the section going out (sec. 3), moves it away (sec. 5) and moves another in (sec. 6): the
    # amendment is of the old section and keeps its place
    day = "1994-07-17"
    amend = _ev(1994, "380", 1, "amend", day, "3")
    away = _ev(1994, "380", 1, "renumber", day, "5", new_number="41-1232.06")
    into = _ev(1994, "380", 1, "renumber_in", day, "6", new_number="41-1232.02")
    assert _order([into, away, amend]) == [("3", "amend"), ("5", "renumber"), ("6", "renumber_in")]


def _sunset_db(cancel: str) -> sqlite3.Connection:
    """Laws 1990, ch. 13, sec. 5 A: "Title 45, chapter 1, article 1 ... are repealed on January 1, 2001"; 45-101 is in
    that article (the 1999 compilation) and was added by Laws 1980, ch. 1. ``cancel``: the text of Laws 1991, ch. 8,
    sec. 12, which amends sec. 5."""
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date) VALUES"
        " (1, '39th-legislature-2nd-regular-session', 1990, 'act', '13', 'a', 'general', '1990-09-27'),"
        " (2, '40th-legislature-1st-regular-session', 1991, 'act', '8', 'b', 'general', '1991-09-21'),"
        " (3, '34th-legislature-4th-special-session', 1980, 'act', '1', 'c', 'general', '1980-06-12')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, scope_title, scope_chapter, scope_article,"
        " target_kind, confidence, target_year, target_session, target_chapter, target_section) VALUES"
        " (3, '38', 'add', '45-101', NULL, NULL, NULL, 'ars', 'high', NULL, NULL, NULL, NULL),"
        " (1, '5', 'repeal', NULL, '45', '1', '1', 'ars', 'high', NULL, NULL, NULL, NULL),"
        " (2, '12', 'amend', NULL, NULL, NULL, NULL, 'session_law', 'high', 1990, 'regular', '13', '5')"
    )
    con.execute(
        "INSERT INTO act_units (act_id, number, body_z) VALUES (1, '5', ?), (2, '12', ?)",
        (
            zlib.compress(b"Sec. 5. Repeal\n\nA. Title 45, chapter 1, article 1 and chapter 2, Arizona Revised Statutes, "
                          b"are repealed on January 1, 2001.\n\nB. Section 41-2368.06 is repealed."),
            zlib.compress(cancel.encode()),
        ),
    )  # fmt: skip
    con.execute(
        "INSERT INTO section_versions (section, title, chapter, article, compilation_year, version, path) VALUES"
        " ('45-101', '45', '1', '1', 1999, 1, 'p')"
    )
    return con


def _sunset(con: sqlite3.Connection) -> dict:
    (e,) = [e for e in store.get_section_history(con, "45-101")["result"]["events"] if e["action"] == "repeal"]
    return e


def test_a_chapters_sunset_a_later_act_struck_never_took_effect():
    """Laws 1991, ch. 8, sec. 12 restates Laws 1990, ch. 13, sec. 5 with subsection A struck whole, its title garbled
    by the OCR: the article's repeal on January 1, 2001 never took effect. The date shown stays the act's."""
    con = _sunset_db(
        "Sec. 12. Laws 1990, chapter 13, section 5 is amended to read:\n\nSec. 5. Repeal A [Y 45 ++h++ ~~1, article 1 "
        "and chapter 2, Arizona Revised Statutes, are repealed on January 1, 2001,~~\n\nB. Section 41-2368.06, Arizona "
        "Revised Statutes, as amended by Laws 1989, chapter 266, section 18, is repealed."
    )
    e = _sunset(con)
    assert e["never_took_effect"]["struck"] is True and e["effective"] == "1990-09-27"
    assert "never_took_effect" in {c["code"] for c in store.get_section_history(con, "45-101")["caveats"]}


def test_a_chapters_sunset_kept_by_the_later_act_stands():
    con = _sunset_db(
        "Sec. 12. Laws 1990, chapter 13, section 5 is amended to read:\n\nSec. 5. Repeal A. Title 45, chapter 1, article"
        " 1 and chapter 2, Arizona Revised Statutes, are repealed on January 1, ~~2001~~ ++2011++.\n\nB. Section"
        " 41-2368.06 is repealed."
    )
    assert "never_took_effect" not in _sunset(con)


def test_a_chapters_sunset_whose_section_a_later_act_repealed_never_took_effect():
    """The continuation acts repealed the session-law section setting the sunset (Laws 1991, ch. 8 repealing Laws 1990,
    ch. 218, sec. 19): the article's repeal never took effect."""
    con = _sunset_db("Sec. 12. Repeal\n\nLaws 1990, chapter 13, section 5 is repealed.")
    con.execute("UPDATE act_sections SET action = 'repeal' WHERE act_id = 2")
    assert _sunset(con)["never_took_effect"]["struck"] is False


def _titles_db() -> sqlite3.Connection:
    """28-2522: added by Laws 1985, ch. 308, repealed by Laws 1990, ch. 380; Laws 1995, ch. 132 sec. 1, "Titles 2, 18
    and 28, Arizona Revised Statutes, are repealed". 28-2504, also added in 1985, was only amended."""
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date) VALUES"
        " (1, 's85', 1985, 'act', '308', 'a', 'general', '1985-08-07'),"
        " (2, 's90', 1990, 'act', '380', 'b', 'general', '1990-07-02'),"
        " (3, 's95', 1995, 'act', '132', 'c', 'general', '1995-07-13')"
    )
    con.executemany(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence) VALUES (?, ?, ?, ?, 'ars', 'high')",
        [(1, "22", "add", "28-2522"), (2, "2", "repeal", "28-2522"), (1, "22", "add", "28-2504"), (2, "3", "amend", "28-2504")],
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, scope_title, target_kind, confidence, basis) VALUES"
        " (3, '1', 'repeal', '28', 'ars', 'high', 'Titles 2, 18 and 28, Arizona Revised Statutes, are repealed.')"
    )
    return con


def test_a_whole_titles_repeal_does_not_reach_a_section_already_repealed():
    con = _titles_db()

    def repeals(sec: str) -> list:
        return [e["chapter"] for e in store.get_section_history(con, sec)["result"]["events"] if e["action"] == "repeal"]

    assert repeals("28-2522") == ["380"]
    # a section still in force when the title was repealed is reached as before
    assert repeals("28-2504") == ["132"]


def test_a_whole_titles_repeal_ends_an_old_section_nothing_later_changes():
    """Laws 1981, ch. 1 sec. 1 repeals title 15 "except chapter 9, article 4" (the act's title says so) and enacts a new
    title 15. 15-778, added in 1966, is in no later compilation and changed by no later act: it ended with its title.
    15-101 is printed as a heading of the new title, so the act enacted it again; 15-341 a later compilation holds."""
    import zlib

    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date, title_text) VALUES"
        " (1, 's66', 1966, 'act', '110', 'a', 'general', '1966-06-01', NULL),"
        " (2, 's81', 1981, 'act', '1', 'b', 'general', '1981-07-01',"
        " 'relating to education; repealing title 15, Arizona Revised Statutes, except chapter 9, article 4')"
    )
    con.executemany(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence) VALUES (1, '1', ?, ?, 'ars', 'high')",
        [("add", "15-778"), ("amend", "15-101"), ("amend", "15-341")],
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, scope_title, target_kind, confidence) VALUES"
        " (2, '1', 'repeal', '15', 'ars', 'high')"
    )
    con.execute(
        "INSERT INTO act_units (act_id, number, body_z) VALUES (2, '2', ?)",
        (zlib.compress("Sec. 2. The Arizona Revised Statutes are amended by adding a new title 15, to read:\n\n++TITLE 15++\n§ 15-101. Definitions\n++In this title++".encode()),),
    )  # fmt: skip
    con.execute(
        "INSERT INTO section_versions (section, title, chapter, article, compilation_year, version, path)"
        " VALUES ('15-341', 15, '3', '3', 1999, 1, 'p')"
    )

    def repeals(sec: str) -> list:
        return [e["chapter"] for e in store.get_section_history(con, sec)["result"]["events"] if e["action"] == "repeal"]

    assert repeals("15-778") == ["1"]
    assert repeals("15-101") == []
    assert repeals("15-341") == []


def _same_day_db(action: str) -> sqlite3.Connection:
    """Laws 1985, ch. 361, sec. 8 adds article 2 (36-1341.12) to title 36, chapter 11; ch. 190 sec. 15, in force the same
    day, transfers chapter 11 to title 48 (``action`` "renumber"), or, for the test, repeals it ("repeal")."""
    import zlib

    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date) VALUES"
        " (1, 's85', 1985, 'act', '361', 'a', 'general', '1985-08-07'),"
        " (2, 's85', 1985, 'act', '190', 'b', 'general', '1985-08-07')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence)"
        " VALUES (1, '8', 'add', '36-1341.12', 'ars', 'high')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, scope_title, scope_chapter, target_kind, confidence, basis)"
        " VALUES (2, '15', ?, '36', '11', 'ars', 'high', 'Title 36, chapter 11, Arizona Revised Statutes, is moved.')",
        (action,),
    )
    con.execute(
        "INSERT INTO act_units (act_id, number, body_z) VALUES (1, '8', ?)",
        (zlib.compress(b"Sec. 8. Title 36, chapter 11, Arizona Revised Statutes, is amended by adding article 2, to read:"
                       b" ARTICLE 2. COLLECTOR SEWER CONSTRUCTION 36-1341.12. Assessment X."),),
    )  # fmt: skip
    return con


def test_a_chapters_transfer_carries_the_section_another_act_added_to_it_that_day():
    events = store.get_section_history(_same_day_db("renumber"), "36-1341.12")["result"]["events"]
    assert [(e["chapter"], e["action"]) for e in events] == [("361", "add"), ("190", "renumber")]
    assert "where Laws 1985, ch. 361, § 8 places 36-1341.12" in events[1]["basis"]
    # a repeal of the chapter that day, against the add, is left as it was
    events = store.get_section_history(_same_day_db("repeal"), "36-1341.12")["result"]["events"]
    assert [(e["chapter"], e["action"]) for e in events] == [("361", "add")]


def _transfer_db(adds: dict[str, str], compiled: list[tuple], printed: dict[str, str] | None = None) -> sqlite3.Connection:
    """Laws 1985, ch. 361, sec. 8 adds ``adds`` (number: the heading it prints) to title 36, chapter 11; ch. 190 sec.
    15, in force the same day, transfers the chapter to title 48 as chapter 14, renumbering ``printed`` itself; the
    1999 compilation holds ``compiled`` (number, chapter, heading)."""
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date) VALUES"
        " (1, 's85', 1985, 'act', '361', 'a', 'general', '1985-08-07'),"
        " (2, 's85', 1985, 'act', '190', 'b', 'general', '1985-08-07')"
    )
    for sec in adds:
        con.execute(
            "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence)"
            " VALUES (1, '8', 'add', ?, 'ars', 'high')",
            (sec,),
        )
    for sec, new in (printed or {}).items():
        con.execute(
            "INSERT INTO act_sections (act_id, act_section, action, section, new_number, target_kind, confidence)"
            " VALUES (2, '15', 'renumber', ?, ?, 'ars', 'high')",
            (sec, new),
        )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, scope_title, scope_chapter, target_kind, confidence, basis)"
        " VALUES (2, '15', 'renumber', '36', '11', 'ars', 'high', 'Title 36, chapter 11, Arizona Revised Statutes, is"
        " transferred and renumbered for placement in title 48, Arizona Revised Statutes, as chapter 14, which is"
        ' entitled "SANITARY DISTRICTS".\')'
    )
    text = "Sec. 8. Title 36, chapter 11, Arizona Revised Statutes, is amended by adding article 2, to read:\nARTICLE 2. X\n"
    text += "".join(f"{sec}. {heading}\nText.\n" for sec, heading in adds.items())
    con.execute("INSERT INTO act_units (act_id, number, body_z) VALUES (1, '8', ?)", (zlib.compress(text.encode()),))
    for i, (sec, chapter, heading) in enumerate(compiled):
        con.execute(
            "INSERT INTO section_versions (section, title, chapter, heading, compilation_year, path)"
            " VALUES (?, ?, ?, ?, 1999, ?)",
            (sec, int(sec.split("-")[0]), chapter, heading, f"v{i}"),
        )
    return con


_SANITARY = {
    "36-1341": "Definitions",
    "36-1341.12": "Option of sanitary district to reject bids;",
    "36-1341.15": "Cost of publican",
    "36-1341.16": "Diaarams of proverty affected; estimate",
}
_CHAPTER_14 = [
    ("48-2041", "14", "Definitions"),
    ("48-2053", "14", "Option of sanitary district to reject bids; sanitary district as contractor"),
    ("48-2056", "14", "Costs"),
    ("48-2057", "14", "Diagrams of property affected; estimate of benefits; assessment; warrant"),
    ("48-901", "4", "Definitions"),  # another chapter's heading is no match
]


def _moved(con: sqlite3.Connection, sec: str) -> list[tuple]:
    return [
        (e["new_number"], (e["basis"] or "").split(":")[0])
        for e in store.get_section_history(con, sec)["result"]["events"]
        if e["action"] == "renumber"
    ]


def test_a_chapters_transfer_takes_the_new_number_from_the_compilations_headings():
    """1985 ch. 190 sec. 15 moves title 36, chapter 11 to title 48 as chapter 14, printing no number for the article
    ch. 361 added that day; the 1999 compilation holds its sections at 48-2041 on, one offset from 36-1341."""
    con = _transfer_db(_SANITARY, _CHAPTER_14)
    [(new, basis)] = _moved(con, "36-1341.12")
    assert new == "48-2053"
    assert "its new number, 48-2053, is taken from the compilation's headings, not read from the act" in basis
    assert _moved(con, "36-1341")[0][0] == "48-2041"
    # a heading the OCR misread, at the run's offset
    assert _moved(con, "36-1341.16")[0][0] == "48-2057"
    # a heading matching none ("Cost of publican" for "Costs"), between two that land at the run's offset: its place
    [(new, basis)] = _moved(con, "36-1341.15")
    assert new == "48-2056"
    assert basis.endswith(
        "its new number, 48-2056, is taken from its place in the run, the compilation's headings of the sections on both"
        " sides agreeing, not read from the act"
    )


def test_a_transfers_number_by_place_needs_a_heading_and_matches_on_both_sides():
    """No heading read for the section, no matched section above it, or the number its place gives not compiled in the
    destination chapter: the new number is not given."""
    con = _transfer_db(_SANITARY, _CHAPTER_14)
    text = "Sec. 8. Title 36, chapter 11, Arizona Revised Statutes, is amended by adding article 2, to read:\n" + "".join(
        f"{k}. {v}\nText.\n" for k, v in _SANITARY.items() if k != "36-1341.15"
    )
    con.execute("UPDATE act_units SET body_z = ? WHERE act_id = 1", (zlib.compress(text.encode()),))
    assert _moved(con, "36-1341.15")[0][0] is None
    con = _transfer_db({k: v for k, v in _SANITARY.items() if k != "36-1341.16"}, _CHAPTER_14)
    assert _moved(con, "36-1341.15")[0][0] is None  # nothing matched above it
    con = _transfer_db(_SANITARY, [x for x in _CHAPTER_14 if x[0] != "48-2056"])
    assert _moved(con, "36-1341.15")[0][0] is None  # 48-2056 not compiled


def test_a_transfers_new_number_needs_the_run_at_one_offset():
    """A run whose matched headings land at two offsets settles none of its numbers."""
    con = _transfer_db(_SANITARY, [*_CHAPTER_14[:2], ("48-2070", "14", "Diagrams of property affected; estimate")])
    assert [m[0] for m in _moved(con, "36-1341.12")] == [None]
    # a transfer within the title to a chapter that holds the section at its own number afterwards gives it none
    # (2014 ch. 1 sec. 28 moves title 8, chapter 5, article 1 to chapter 4; the compilations keep 8-503)
    con = _transfer_db(_SANITARY, [("36-1341.12", "14", "Option of sanitary district to reject bids")])
    move = {"year": 1985, "act_id": 2, "basis": "Title 36, chapter 11 is transferred for placement in title 36, chapter 14."}
    assert store._transfer_destination(con, "36-1341.12", move) is None


def test_a_transfer_with_a_lettered_number_in_its_run_or_destination_places_no_lettered_number():
    """A lettered number (47-4A101) is no number the run's offset can check: in the destination chapter it is given
    to none, the rest of the run is still placed, and a lettered section transferred is given none."""
    chapter = [x if x[0] != "48-2053" else ("48-20A53", *x[1:]) for x in _CHAPTER_14]
    con = _transfer_db(_SANITARY, chapter)
    assert _moved(con, "36-1341.12")[0][0] is None
    assert _moved(con, "36-1341.16")[0][0] == "48-2057"
    move = {"year": 1985, "act_id": 2, "act_section": "15", "basis": "Title 36, chapter 11 is transferred for placement in"
            " title 48, chapter 14."}  # fmt: skip
    assert store._transfer_destination(con, "36-13A41", move) is None


def test_a_transfers_one_matched_section_places_only_on_the_same_heading():
    """One section of the run matched gives no offset to check: an 85 per cent match places nothing, the same heading
    does."""
    con = _transfer_db({"36-1341.12": "Option of sanitary district to reiect bidz;"}, _CHAPTER_14)
    assert _moved(con, "36-1341.12")[0][0] is None
    con = _transfer_db({"36-1341.12": "Option of sanitary district to reject bids;"}, _CHAPTER_14)
    assert _moved(con, "36-1341.12")[0][0] == "48-2053"


def test_a_section_added_beside_the_acts_own_renumbering_takes_the_compilations_number():
    """1996 ch. 192 sec. 2 renumbers 25-337 as 25-408 and 25-337.01 as 25-409 itself; 25-337.02, added that session,
    is not in its list, and the compilation holds it at 25-414 (the run here: 36-1341 printed as 48-2001)."""
    con = _transfer_db(
        {"36-1341": "Definitions", "36-1341.02": "Violation of visitation rights; penalties"},
        [("48-2001", "14", "Definitions"), ("48-2014", "14", "Violation of visitation rights; penalties")],
        printed={"36-1341": "48-2001"},
    )
    assert _moved(con, "36-1341.02")[0][0] == "48-2014"


def test_the_acts_own_new_number_comes_before_one_from_the_compilations_headings():
    """1985 ch. 308 sec. 23 moves title 40, chapter 6, article 1 and prints "sections 40-1101 through 40-1103 ... are
    renumbered as sections 28-2601 through 28-2603, respectively": the act's number stands, not a heading's match."""
    con = _transfer_db(_SANITARY, _CHAPTER_14, printed={"36-1341.12": "48-2099"})
    moved = _moved(con, "36-1341.12")
    assert [m[0] for m in moved] == ["48-2099"]
    assert "compilation's headings" not in moved[0][1]


def _cancelled_repeal_db() -> sqlite3.Connection:
    """Laws 1993, ch. 1, sec. 19 repeals 28-1251 from July 1, 1995; Laws 1995, 2nd S.S., ch. 1 repeals that section on
    June 27, 1995, before the day; 28-1251 was amended in 1991. Laws 1995, ch. 132 repeals title 28 from 1997."""
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date) VALUES"
        " (1, 's91', 1991, 'act', '286', 'a', 'general', '1991-06-27'),"
        " (2, 's93', 1993, 'act', '1', 'b', 'general', '1993-12-28'),"
        " (3, 's95b', 1995, 'act', '1', 'c', 'general', '1995-06-27'),"
        " (4, 's95', 1995, 'act', '132', 'd', 'general', '1997-01-01')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence, eff_kind, eff_date)"
        " VALUES (1, '2', 'amend', '28-1251', 'ars', 'high', NULL, NULL),"
        " (2, '19', 'repeal', '28-1251', 'ars', 'high', 'stated', '1995-07-01')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, target_kind, confidence, target_year, target_session,"
        " target_chapter, target_section) VALUES (3, '5', 'repeal', 'session_law', 'high', 1993, 'regular', '1', '19')"
    )
    return con


def test_a_title_repeal_is_not_kept_from_a_section_by_a_repeal_that_never_took_effect():
    """28-1251 (and 28-1875): the repeal cancelled before its day did not end the section, so 1995 ch. 132's repeal of
    title 28 does; a scoped repeal of the article (1993 ch. 1 sec. 19 repeals article 8) is read the same way."""
    con = _cancelled_repeal_db()
    r = {"act_id": 4, "year": 1995, "effective": "1997-01-01"}
    rows = store._title_repeal_rows(con, "28-1251", r, [])
    assert [x[4] for x in rows] == ["amend"]
    assert not store._gone_before(rows, r)
    repeal = dict(con.execute("SELECT * FROM events WHERE section = '28-1251' AND action = 'repeal'").fetchone())
    con.execute("DELETE FROM act_sections WHERE act_id = 2")
    assert not store._gone_before(store._title_repeal_rows(con, "28-1251", r, [repeal]), r)


def test_a_section_gone_before_a_title_repeal_is_read_by_date_and_skips_version_repeals():
    r = {"act_id": 9, "year": 1995, "effective": "1997-01-01"}
    # 28-692.03: renumbered away in 1992, renumbered into on 1995-07-13, before the repeal's day: it stood
    assert not store._gone_before(
        [(1992, "1992-09-30", 1, "24", "renumber", ""), (1995, "1995-07-13", 2, "7", "renumber_in", "")], r
    )
    # 28-1875: 1994 ch. 33 sec. 1 repeals one version ("as amended by ..."); the section stood in the other
    assert not store._gone_before(
        [
            (1990, "1990-09-27", 1, "2", "amend", ""),
            (1994, "1994-07-17", 2, "1", "repeal", "as amended by Laws 1990, chapter 284, section 2"),
        ],
        r,
    )
    # 28-231: repealed by 1968 ch. 3 sec. 1, it stays ended there
    assert store._gone_before([(1960, "1960-01-01", 1, "2", "amend", ""), (1968, "1968-09-06", 2, "1", "repeal", "")], r)


def _this_act_version_db(same_day: bool) -> sqlite3.Connection:
    """Laws 1993, ch. 112 amends 18-217 by sec. 4 (in force 1993) and, from July 2, 1994, by sec. 5; sec. 20 repeals
    "Section 18-217 ... as amended by section 4 of this act" from that day (``same_day``: else sec. 5 is not there)."""
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date) VALUES"
        " (1, 's93', 1993, 'act', '112', 'a', 'general', '1993-07-17')"
    )
    rows = [("4", "amend", None, None, None), ("20", "repeal", "stated", "1994-07-02", "as amended by section 4 of this act")]
    if same_day:
        rows.append(("5", "amend", "stated", "1994-07-02", None))
    for sec, action, kind, date, basis in rows:
        con.execute(
            "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence, eff_kind, eff_date,"
            " basis) VALUES (1, ?, ?, '18-217', 'ars', 'high', ?, ?, ?)",
            (sec, action, kind, date, basis),
        )
    return con


def test_a_repeal_of_this_acts_version_the_day_another_version_begins_is_a_version_repeal():
    """18-217: the versions change places on July 2, 1994; the section goes on. With no amendment that day the repeal
    ends the section (28-1009.01: 1983 ch. 265 sec. 8, "as added by section 5 of this act")."""
    con = _this_act_version_db(same_day=True)
    repeal = dict(con.execute("SELECT * FROM events WHERE section = '18-217' AND action = 'repeal'").fetchone())
    assert store._this_act_version(con, "18-217", repeal) == "the version as amended by Laws 1993, chapter 112, section 4"
    events = store.get_section_history(con, "18-217")["result"]["events"]
    [r] = [e for e in events if e["action"] == "repeal"]
    assert r["basis"].startswith("the version as amended by Laws 1993, chapter 112, section 4")
    assert store._own_lives(con, "18-217")[-1][2] is True  # no end
    con = _this_act_version_db(same_day=False)
    repeal = dict(con.execute("SELECT * FROM events WHERE section = '18-217' AND action = 'repeal'").fetchone())
    assert store._this_act_version(con, "18-217", repeal) is None
    assert store._own_lives(con, "18-217")[-1][2] is False


def test_a_heading_run_on_from_the_sentence_before_is_read():
    """1985 ch. 361's OCR runs 36-1341.02's heading on from the end of 36-1341.01 ("... A PART OF THE SEWERAGE SYSTEM.
    36-1341.02. Purposes for which ..."); the transfer then takes its number from it. A citation of the number is no
    heading."""
    con = _transfer_db(_SANITARY, _CHAPTER_14)
    text = (
        "Sec. 8. Title 36, chapter 11, Arizona Revised Statutes, is amended by adding article 2, to read:\n"
        "36-1341. Definitions\nText.\nTHE SEWERAGE SYSTEM. 36-1341.12. Option of sanitary district to reject bids;\n"
        "As provided in section 36-1341.16. The district shall act.\n"
    )
    con.execute("UPDATE act_units SET body_z = ? WHERE act_id = 1", (zlib.compress(text.encode()),))
    add = {"act_id": 1, "act_section": "8"}
    assert store._printed_heading(con, "36-1341.12", add, run_on=True) == "Option of sanitary district to reject bids;"
    assert store._printed_heading(con, "36-1341.16", add, run_on=True) is None
    # the reused-number eras read only a heading that starts its line
    assert store._printed_heading(con, "36-1341.12", add) is None
    assert _moved(con, "36-1341.12")[0][0] == "48-2053"


def test_a_cancelled_repeal_of_an_article_leaves_the_placement_for_the_articles_later_repeal():
    """41-995, in no compilation, placed in title 41, chapter 5, article 8 by 1990 ch. 265, which adds it: 1995 ch. 147,
    a conditional act with no date, repeals the article; 1996 ch. 161 sec. 21 repeals that section and the article."""
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date) VALUES"
        " (1, 's90', 1990, 'act', '265', 'a', 'general', '1990-09-27'),"
        " (2, '42nd-legislature-1st-regular-session', 1995, 'act', '147', 'b', 'conditional', NULL),"
        " (3, 's96', 1996, 'act', '161', 'c', 'general', '1996-07-20')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, scope_title, scope_chapter, scope_article,"
        " target_kind, confidence, eff_kind, eff_date) VALUES"
        " (1, '2', 'add', '41-995', NULL, NULL, NULL, 'ars', 'high', NULL, NULL),"
        " (2, '22', 'repeal', NULL, '41', '5', '8', 'ars', 'high', NULL, NULL),"
        " (3, '21', 'repeal', NULL, '41', '5', '8', 'ars', 'high', NULL, NULL)"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, target_kind, confidence, target_year, target_session,"
        " target_chapter, target_section, target_act_id) VALUES (3, '21', 'repeal', 'session_law', 'high', 1995,"
        " 'regular', '147', '22', 2)"
    )
    text = "Sec. 2. Title 41, chapter 5, Arizona Revised Statutes, is amended by adding article 8, to read:\nARTICLE 8. X\n"
    con.execute(
        "INSERT INTO act_units (act_id, number, body_z) VALUES (1, '2', ?)",
        (zlib.compress((text + "41-995. Fund\nText.\n").encode()),),
    )
    events = store.get_section_history(con, "41-995")["result"]["events"]
    repeals = [(e["year"], bool(e.get("never_took_effect"))) for e in events if e["action"] == "repeal"]
    assert repeals == [(1995, True), (1996, False)]
