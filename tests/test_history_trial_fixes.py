"""Served-history rules on constructed indexes: a whole-title repeal of a section its chapter's earlier repeal had
ended, the section placed there by its adding act's own row."""

import sqlite3
import zlib

from azlex_mcp import store
from azlex_tools import index


def _con() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    return con


def _blocks(con, sec):
    r = store.get_section_history(con, sec)["result"]
    out = [[(e["year"], e["action"], e.get("scope")) for e in r["events"]]]
    out += [[(e["year"], e["action"], e.get("scope")) for e in era["events"]] for era in r.get("reused_number_eras") or []]
    return out


def _title_15(con, chapter_of_add: str) -> None:
    """15-1621 as the index holds it: added to title 15, chapter 16 (1974); chapter 16 repealed (1980); title 15
    repealed and enacted anew, 15-1621 among the new sections (1981); the compilations hold only the new one."""
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_date, effective_kind, title_text) VALUES"
        " (1, 's74', 1974, 'act', '3', 'a', '1974-05-21', 'general', 'AN ACT relating to education'),"
        " (2, 's80', 1980, 'act', '9', 'b', '1980-07-03', 'general', 'AN ACT relating to education'),"
        " (3, 's81', 1981, 'act', '1', 'c', '1981-01-23', 'emergency',"
        " 'AN ACT relating to education; repealing title 15, Arizona Revised Statutes; adding a new title 15')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, scope_title, scope_chapter) VALUES"
        " (1, '38', 'add', '15-1621', 'ars', '15', ?), (2, '84', 'repeal', NULL, 'ars', '15', '16'),"
        " (3, '1', 'repeal', NULL, 'ars', '15', NULL), (3, '2', 'add', '15-1621', 'ars', '15', NULL)",
        (chapter_of_add,),
    )
    con.execute(
        "INSERT INTO section_versions (section, title, chapter, compilation_year, path) VALUES ('15-1621', 15, '13', 1999, 'x')"
    )


def test_a_chapter_repeal_placed_by_the_adding_row_ends_the_section_before_its_title_is_repealed():
    con = _con()
    _title_15(con, "16")
    blocks = _blocks(con, "15-1621")
    earlier = [e for b in blocks[1:] for e in b]
    assert (1980, "repeal", "Title 15, chapter 16") in earlier
    assert not [e for b in blocks for e in b if e[2] == "Title 15"]  # the title's repeal found it gone


def test_a_section_added_to_another_chapter_is_still_ended_by_the_title():
    con = _con()
    _title_15(con, "12")
    blocks = _blocks(con, "15-1621")
    assert (1981, "repeal", "Title 15") in [e for b in blocks[1:] for e in b]
    assert not [e for b in blocks for e in b if e[2] == "Title 15, chapter 16"]


def _unit(con, act_id: int, number: str, text: str) -> None:
    con.execute(
        "INSERT INTO act_units (act_id, number, kind, body_z) VALUES (?, ?, 'section', ?)",
        (act_id, number, zlib.compress(text.encode())),
    )


def _two_articles_2(con) -> None:
    """Title 36, chapter 34 as the index holds it: two 1988 acts each add an article 2, one the council (36-3421), one a
    service system (36-3421 and 36-3423); a 1999 act repeals article 2 "relating to the council"; no compilation holds
    the numbers."""
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_date, effective_kind, title_text) VALUES"
        " (1, 's88', 1988, 'act', '136', 'a', '1988-09-30', 'general', 'AN ACT relating to behavioral health'),"
        " (2, 's88', 1988, 'act', '315', 'b', '1988-07-07', 'emergency', 'AN ACT relating to behavioral health'),"
        " (3, 's99', 1999, 'act', '262', 'c', '1999-08-06', 'general', 'AN ACT relating to the council')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, scope_title, scope_chapter, scope_article,"
        " eff_date) VALUES (1, '2', 'add', '36-3421', 'ars', '36', '34', '2', NULL),"
        " (1, '2', 'add_article', NULL, 'ars', '36', '34', '2', NULL),"
        " (2, '2', 'add', '36-3421', 'ars', '36', '34', '2', NULL), (2, '2', 'add', '36-3423', 'ars', '36', '34', '2', NULL),"
        " (2, '2', 'add_article', NULL, 'ars', '36', '34', '2', NULL),"
        " (3, '18', 'repeal', NULL, 'ars', '36', '34', '2', '2000-01-01')"
    )
    lead = "Title 36, chapter 34, Arizona Revised Statutes, is amended by adding article 2, to read: ARTICLE 2. "
    _unit(con, 1, "2", lead + "COUNCIL ON CHILDREN'S BEHAVIORAL HEALTH 36-3421. Council on children's behavioral health")
    _unit(
        con,
        2,
        "2",
        lead + "COMPREHENSIVE BEHAVIORAL HEALTH SERVICE SYSTEM FOR CHILDREN 36-3421. Comprehensive system"
        " 36-3423. Annual budget; request and allocation",
    )
    _unit(
        con,
        3,
        "18",
        "Sec. 18. Delayed repeal Title 36, chapter 34, article 2, Arizona Revised Statutes, relating to the council on"
        " children's behavioral health, is repealed from and after December 31, 1999.",
    )


def test_a_repeal_naming_its_article_by_subject_does_not_reach_another_acts_article_of_that_number():
    con = _con()
    _two_articles_2(con)
    assert not [e for b in _blocks(con, "36-3423") for e in b if e[1] == "repeal"]  # the service system's section stays
    assert [e for b in _blocks(con, "36-3421") for e in b if e[0] == 1999 and e[1] == "repeal"]  # the council's ends


def _reenacted_chapter(con, heading_after: str) -> None:
    """32-2201 as the index holds it: amended in 1962; in 1967 one act repeals title 32, chapter 21 (sec. 1) and adds
    a new chapter 21 holding 32-2201 (sec. 2); the compilations hold the new section."""
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_date, effective_kind, title_text) VALUES"
        " (1, 's62', 1962, 'act', '98', 'a', '1962-06-21', 'general', 'AN ACT relating to professions'),"
        " (2, 's67', 1967, 'act', '76', 'b', '1967-06-12', 'general', 'AN ACT relating to professions')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, scope_title, scope_chapter, basis) VALUES"
        " (1, '70', 'amend', '32-2201', 'ars', NULL, NULL, '32-2201. Veterinary definitions'),"
        " (2, '1', 'repeal', NULL, 'ars', '32', '21', NULL), (2, '2', 'add', '32-2201', 'ars', '32', '21', ?)",
        (heading_after,),
    )
    con.execute(
        "INSERT INTO section_versions (section, title, chapter, heading, compilation_year, path) VALUES"
        " ('32-2201', 32, '21', 'Definitions', 1999, 'x')"
    )


def test_a_chapter_repealed_and_enacted_again_by_one_act_shows_its_repeal_before_the_add():
    con = _con()
    _reenacted_chapter(con, "32-2201. Definitions")
    events = [e for b in _blocks(con, "32-2201") for e in b]
    assert (1967, "repeal", "Title 32, chapter 21") in events
    flat = [(e[0], e[1]) for e in events]
    assert flat.index((1967, "repeal")) != -1 and (1962, "amend") in flat


def _chapter_25(con) -> None:
    """32-2507 as the index holds it: added to title 32, chapter 25 (1977); chapter 25 repealed and a new chapter 25
    added without it (1984); the new chapter repealed (1988); 32-2507 added again (2002), the compilations holding it."""
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_date, effective_kind) VALUES"
        " (1, 's77', 1977, 'act', '159', 'a', '1977-08-27', 'general'), (2, 's84', 1984, 'act', '102', 'b', '1984-08-03',"
        " 'general'), (3, 's88', 1988, 'act', '113', 'c', '1988-09-30', 'general'),"
        " (4, 's02', 2002, 'act', '277', 'd', '2002-08-22', 'general')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, scope_title, scope_chapter) VALUES"
        " (1, '6', 'add', '32-2507', 'ars', '32', '25'), (2, '4', 'repeal', NULL, 'ars', '32', '25'),"
        " (2, '5', 'add_chapter', NULL, 'ars', '32', '25'),"
        " (3, '15', 'repeal', NULL, 'ars', '32', '25'), (4, '11', 'add', '32-2507', 'ars', '32', '25')"
    )
    con.execute(
        "INSERT INTO section_versions (section, title, chapter, compilation_year, path) VALUES"
        " ('32-2507', 32, '25', 2002, 'x'), ('32-2507', 32, '25', 2003, 'y')"
    )


def test_a_chapter_repeal_does_not_reach_a_section_an_earlier_repeal_of_its_chapter_ended():
    con = _con()
    _chapter_25(con)
    repeals = [e for b in _blocks(con, "32-2507") for e in b if e[1] == "repeal"]
    assert repeals == [(1984, "repeal", "Title 32, chapter 25")]


def test_an_addition_after_the_earlier_end_lets_the_later_chapter_repeal_reach():
    con = _con()
    _chapter_25(con)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_date) VALUES (5, 's85', 1985, 'act', '7', 'e', '1985-05-01')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, scope_title, scope_chapter)"
        " VALUES (5, '1', 'add', '32-2507', 'ars', '32', '25')"
    )
    repeals = [e for b in _blocks(con, "32-2507") for e in b if e[1] == "repeal"]
    assert (1988, "repeal", "Title 32, chapter 25") in repeals


def _versions(con, repealed_version: str) -> None:
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_date, effective_kind) VALUES"
        " (1, 's61', 1961, 'act', '87', 'a', '1961-06-23', 'general'), (2, 's73', 1973, 'act', '90', 'b', '1973-08-08',"
        " 'general'), (3, 's74', 1974, 'act', '118', 'c', '1974-05-09', 'emergency')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, basis) VALUES"
        " (1, '1', 'add', '14-1042', 'ars', NULL), (2, '2', 'amend', '14-1042', 'ars', NULL),"
        " (3, '22', 'repeal', '14-1042', 'ars', ?)",
        (f"as amended by Laws {repealed_version}, section 2",),
    )


def test_a_repeal_of_the_last_version_ends_the_section():
    con = _con()
    _versions(con, "1973, chapter 90")
    assert store._last_version_ends(con, "14-1042") == [("1974-05-09", 1974, False)]
    con = _con()
    _versions(con, "1961, chapter 87")  # an earlier version: the 1973 one may stand
    assert store._last_version_ends(con, "14-1042") == []


def _e(year, chapter, action, effective):
    return {"year": year, "chapter": chapter, "action": action, "effective": effective, "basis": None}


def test_a_repeal_that_cancels_an_addition_before_its_day_is_no_earlier_section():
    """14-1406: 2003 ch. 212 adds it from January 1, 2006; 2004 ch. 148 repeals it on August 25, 2004; 2008 ch. 247
    adds it again. In date order the repeal comes first; it is no end of an earlier section."""
    cancelled = {
        **_e(2003, "212", "add", "2006-01-01"),
        "never_took_effect": {"by": "Laws 2004, ch. 148", "effective": "2004-08-25"},
    }
    events = [_e(2004, "148", "repeal", "2004-08-25"), cancelled, _e(2008, "247", "add", "2009-01-01")]
    eras, cur = store._reuse_eras(events)
    assert eras == [] and cur == events
    # the repeal names the add it cancels (40-602: 1982 ch. 286's repeal of the chapter "as added by Laws 1981, chapter 207")
    named = {**_e(1982, "286", "repeal", "1982-05-01"), "basis": "as added by Laws 1981, chapter 207, § 1"}
    events = [named, _e(1981, "207", "add", "1982-07-01")]
    assert store._reuse_eras(events) == ([], events)


def test_a_repeal_before_an_additions_day_that_is_not_of_it_ends_an_earlier_section():
    # 28-1609: 1995 ch. 132 adds it from October 1, 1997; 1996 ch. 333 repeals the section then in force
    events = [_e(1996, "333", "repeal", "1996-05-01"), _e(1995, "132", "add", "1997-10-01")]
    assert [(x[1]["year"], x[2]) for x in store._reuse_eras(events)[0]] == [(1995, "repeal")]


def test_a_repeal_after_an_earlier_section_still_parts_it():
    # the number held a section before: the repeal ends it, and the later act's add is a new section
    events = [
        _e(1990, "5", "add", "1990-09-01"),
        _e(2004, "148", "repeal", "2004-08-25"),
        _e(2003, "212", "add", "2006-01-01"),
    ]
    eras, _ = store._reuse_eras(events)
    assert [(x[1]["year"], x[2]) for x in eras] == [(2003, "repeal")]
    # a repeal enacted before the add's act ends what stood, as before
    events = [_e(2002, "9", "repeal", "2002-08-22"), _e(2003, "212", "add", "2006-01-01")]
    assert [(x[1]["year"], x[2]) for x in store._reuse_eras(events)[0]] == [(2003, "repeal")]


def test_a_units_repeal_is_the_end_where_only_one_version_was_repealed_before():
    # 13-3307: 1979 ch. 195 repeals the version "as amended by Laws 1978, chapter 201"; 1987 ch. 71 sec. 3 repeals the
    # chapter and sec. 4 adds the section again: the chapter's repeal ends the earlier section
    version = {**_e(1979, "195", "repeal", "1979-07-21"), "basis": "as amended by Laws 1978, chapter 201, section 214"}
    unit = {**_e(1987, "71", "repeal", "1987-08-18"), "scope": "Title 13, chapter 33", "_reenacts": True}
    events = [_e(1978, "201", "amend", "1978-10-01"), version, unit, _e(1987, "71", "add", "1987-08-18")]
    eras, cur = store._reuse_eras(events)
    assert [(x["year"], x["action"]) for x in eras[0][0]] == [(1978, "amend"), (1979, "repeal"), (1987, "repeal")]
    assert [(x["year"], x["action"]) for x in cur] == [(1987, "add")]
