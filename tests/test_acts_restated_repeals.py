"""A unit that restates an earlier session-law section ("Laws 2022, chapter 330, section 3 is amended to read:") states
the A.R.S. repeals of the section as it now reads: the parser reads them with the law's citation, and the index keeps
only those the law did not already hold. The units are the acts' own words, cut to what the tests use."""

import datetime as dt
import sqlite3

from azlex_tools import index
from azlex_tools.session_laws import acts

DPS = (
    "Section 1. Sec. 10, chapter 209, Laws of 1968, is amended to read: Sec. 10. EFFECTIVE DATES; REPEAL A. The provisions"
    " of title 41, chapter 11, articles 1 to 7, inclusive, and sections 2, 3, and 4 of this act shall become effective at"
    " such time as the governor by executive order declares that the department of public safety shall become opertive,"
    " but in no event prior to July 1, 1969. B. The provisions of title 41, chapter 11, article 8, and sections 7 and 8 of"
    " this act shall become effective on July 1, 1968. C. Sections 28-231 to 28-234, inclusive, 28-251 to 28-256,"
    " inclusive, and 41-196, Arizona Revised Statutes, are repealed effective at such time as the governor by executive"
    " order declares that the department of public safety shall become operative, but in no event prior to July 1, 1969."
    " Approved by the Governor—May 27, 1968"
)
CH16 = (
    "Sec. 8. Laws 2022, chapter 330, section 3 is amended to read: Sec. 3. Delayed repeal A. ~~Title 36, chapter 16~~"
    " SECTIONS 36-1803, 36-1804, 36-1805, 36-1806 AND 36-1807, Arizona Revised Statutes, ~~as added by this act, is~~ ARE"
    " repealed from and after December 31, 2026. B. TITLE 36, CHAPTER 16, ARIZONA REVISED STATUTES, IS REPEALED FROM AND"
    " AFTER JUNE 30, 2027."
)


def _changes(text: str, general: dt.date) -> list[acts.Change]:
    unit = acts.Unit(number=text.split()[1].rstrip(".,"), kind="", text=text)
    return acts.parse_act("", [unit], general).changes


def test_a_restated_section_repealing_sections_on_an_event_is_conditional_and_undated():
    # Laws 1968, 4th S.S., ch. 3, sec. 1, restating Laws 1968, ch. 209, sec. 10
    got = [c for c in _changes(DPS, dt.date(1968, 9, 6)) if c.target_kind == "ars"]
    assert [c.section for c in got] == [f"28-23{i}" for i in range(1, 5)] + [f"28-25{i}" for i in range(1, 7)] + ["41-196"]
    assert {(c.action, c.eff_kind, c.eff_date, c.eff_uncertain) for c in got} == {("repeal", "conditional", None, True)}
    clause = got[0].eff_clause or ""
    assert "not before" not in clause and "July 1, 1969" in clause
    assert {(c.target_year, c.target_chapter, c.target_section) for c in got} == {(1968, "209", "10")}


def test_a_restated_delayed_repeal_reads_each_date_at_its_level():
    # Laws 2025, ch. 239, sec. 8, restating Laws 2022, ch. 330, sec. 3
    got = [c for c in _changes(CH16, dt.date(2025, 9, 26)) if c.target_kind == "ars"]
    named = {c.section: c.eff_date for c in got if c.section}
    assert named == {f"36-180{i}": dt.date(2027, 1, 1) for i in range(3, 8)}
    (chapter,) = [c for c in got if not c.section]
    assert (chapter.scope_title, chapter.scope_chapter, chapter.eff_date) == ("36", "16", dt.date(2027, 7, 1))


def test_the_index_keeps_only_the_repeals_the_restated_law_did_not_hold(monkeypatch):
    monkeypatch.setattr(index, "_RESTATED_CHECKED", index._RESTATED_CHECKED + ((2025, "regular", "239"),))
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_date) VALUES"
        " (1, '55th-legislature-2nd-regular-session', 2022, 'act', '330', 'a', '2022-09-24'),"
        " (2, '57th-legislature-1st-regular-session', 2025, 'act', '239', 'b', '2025-09-26'),"
        " (3, '28th-legislature-2nd-regular-session', 1968, 'act', '209', 'c', '1968-06-20'),"
        " (4, '28th-legislature-4th-special-session', 1968, 'act', '3', 'd', '1968-09-06')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, scope_title, scope_chapter, target_kind,"
        " confidence, eff_date) VALUES (1, '3', 'repeal', NULL, '36', '16', 'ars', 'high', '2027-01-01'),"
        " (1, '1', 'add_chapter', NULL, '36', '16', 'ars', 'high', NULL), (1, '1', 'add', '36-1803', NULL, NULL, 'ars', 'high', NULL),"
        " (3, '5', 'repeal', '41-196', NULL, NULL, 'ars', 'high', NULL)"
    )
    restated = [(2, "8", "36-1803", None, None, 2022, "regular", "330", "3"),
                (2, "8", None, "36", "16", 2022, "regular", "330", "3"),
                (4, "1", "41-196", None, None, 1968, "regular", "209", "10")]  # fmt: skip
    con.executemany(
        "INSERT INTO act_sections (act_id, act_section, action, section, scope_title, scope_chapter, target_kind,"
        " confidence, target_year, target_session, target_chapter, target_section) VALUES (?,?,'repeal',?,?,?,'ars',"
        " 'high',?,?,?,?)",
        restated,
    )
    con.execute("INSERT INTO sections (section, title) VALUES ('36-1803', 36)")
    stats = index.restated_repeals(con, lambda *_: None)
    # 2022 ch. 330 sec. 3 repealed chapter 16 already: the later act moved its dates (the section history reads them);
    # 1968 ch. 209 repealed 41-196 in sec. 5, not in the sec. 10 that 4th S.S. ch. 3 restates: a repeal of its own
    assert stats == {
        "read": 3,
        "held_back": 0,
        "already_held": 2,
        "restated_again": 0,
        "cancelled": 0,
        "already_gone": 0,
        "law_repealed": 0,
        "kept": 1,
    }
    got = con.execute("SELECT act_id, section, target_year FROM act_sections WHERE act_id IN (2, 4)").fetchall()
    assert got == [(4, "41-196", None)]


def _restating(con, rows):
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_date) VALUES"
        " (1, '38th-legislature-2nd-regular-session', 1988, 'act', '294', 'a', '1988-09-30'),"
        " (2, '41st-legislature-2nd-regular-session', 1994, 'act', '189', 'b', '1994-07-17'),"
        " (3, '43rd-legislature-2nd-regular-session', 1998, 'act', '259', 'c', '1998-05-29')"
    )
    con.executemany(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence, eff_date, target_year,"
        " target_session, target_chapter, target_section) VALUES (?,?,?,?,?,'high',?,?,?,?,?)",
        rows,
    )


def test_a_restated_repeal_whose_law_a_later_act_repealed_first_never_took_effect(monkeypatch):
    # 1994 ch. 189 sec. 21 restates 1988 ch. 294 sec. 8 to repeal 4-244.04 from and after December 31, 1999; 1998
    # ch. 259 sec. 22 (emergency, May 29, 1998) repealed 1988 ch. 294 sec. 8 as so amended: 4-244.04 stayed
    monkeypatch.setattr(index, "_RESTATED_CHECKED", ((1994, "regular", "189"),))
    con = sqlite3.connect(":memory:")
    later = (3, "22", "repeal", None, "session_law", None, 1988, "regular", "294", "8")
    restated = (2, "21", "repeal", "4-244.04", "ars", "2000-01-01", 1988, "regular", "294", "8")
    _restating(con, [later, restated])
    stats = index.restated_repeals(con, lambda *_: None)
    assert (stats["law_repealed"], stats["kept"]) == (1, 0)
    assert not con.execute("SELECT 1 FROM act_sections WHERE section = '4-244.04'").fetchone()
    # repealed after the date instead: the repeal had taken effect, and stands
    con = sqlite3.connect(":memory:")
    _restating(con, [later, restated])
    con.execute("UPDATE acts SET effective_date = '2001-05-29' WHERE id = 3")
    stats = index.restated_repeals(con, lambda *_: None)
    assert (stats["law_repealed"], stats["kept"]) == (0, 1)


def test_only_the_checked_restating_acts_are_read():
    con = sqlite3.connect(":memory:")
    _restating(con, [(2, "21", "repeal", "4-244.04", "ars", "2000-01-01", 1988, "regular", "294", "8")])
    stats = index.restated_repeals(con, lambda *_: None)
    assert (stats["held_back"], stats["kept"]) == (1, 0)
    assert not con.execute("SELECT 1 FROM act_sections WHERE section = '4-244.04'").fetchone()


def test_a_restated_repeal_reads_the_new_year_and_leaves_misread_titles_and_struck_chapters():
    # Laws 2012, ch. 343, sec. 18: the OCR kept the struck year beside the new one
    text = (
        "Sec. 18. Laws 2009, chapter 96, section 17 is amended to read: Sec. 17. Delayed repeal Sections 41-1511, 41-1512"
        " AND 43-1164.04, Arizona Revised Statutes, are repealed from and after December 31, 2045 2020."
    )
    got = {c.section: c.eff_date for c in _changes(text, dt.date(2012, 8, 2)) if c.target_kind == "ars"}
    assert got == {s: dt.date(2021, 1, 1) for s in ("41-1511", "41-1512", "43-1164.04")}
    # Laws 1990, ch. 166, sec. 2: "19-373" among title 49's numbers is a misreading, left for a review row
    text = (
        "Sec. 2. Laws 1989, chapter 280, section 6 is amended to read: Sec. 6. Delayed repeal; conditions If the authority"
        " has made other provisions to pay or retire such debts or obligations, sections 49-371, 49-372, 19-373 and"
        " 49-375, Arizona Revised Statutes, are repealed on January 1, 2000."
    )
    got = [c for c in _changes(text, dt.date(1990, 9, 27)) if c.target_kind == "ars"]
    assert [c.section for c in got] == ["49-371", "49-372", "49-375"]
    assert {c.eff_kind for c in got} == {"conditional"}
    # Laws 2007, ch. 216, sec. 17: "Title 48, ~~chapter~~ 36": the chapter's word struck, not the whole title repealed
    text = (
        "Sec. 17. Laws 2005, chapter 248, section 2 is amended to read: Sec. 2. Conditional delayed repeal Title 48,"
        " ~~chapter~~ 36, Arizona Revised Statutes, is repealed from and after December 31, 2013 if the board fails."
    )
    assert [c for c in _changes(text, dt.date(2007, 9, 19)) if c.target_kind == "ars"] == []
