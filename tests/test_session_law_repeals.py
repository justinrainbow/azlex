"""A session law's repeal of the act section that made a change to a section: the change never took effect when the
repeal came first (or the same day, or retroactively to its date, or before its condition could be met); an add
repealed after it took effect ends the section."""

import sqlite3

from azlex_mcp import store
from azlex_tools import index


def _db() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    return con


def _acts(con: sqlite3.Connection, *rows: tuple) -> None:
    """(id, slug, year, kind, chapter, effective_kind, effective_date)"""
    con.executemany(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date)"
        " VALUES (?, ?, ?, ?, ?, 'p' || ?, ?, ?)",
        [(r[0], *r[1:5], r[0], *r[5:]) for r in rows],
    )


def _change(con: sqlite3.Connection, act: int, sec: str, action: str, section: str, **kw: object) -> None:
    cols = {"act_id": act, "act_section": sec, "action": action, "section": section, "target_kind": "ars",
            "confidence": "high", **kw}  # fmt: skip
    con.execute(f"INSERT INTO act_sections ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", list(cols.values()))


def _repeal(con: sqlite3.Connection, act: int, sec: str, target: int, year: int, chapter: str, section: str | None) -> None:
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, target_kind, confidence, target_year, target_session,"
        " target_chapter, target_section, target_act_id) VALUES (?, ?, 'repeal', 'session_law', 'high', ?, 'regular', ?,"
        " ?, ?)",
        (act, sec, year, chapter, section, target),
    )


S92 = "40th-legislature-2nd-regular-session"


def test_a_repeal_in_force_the_day_the_change_was_to_take_effect_comes_first():
    """Laws 1992, ch. 116, sec. 1 amends 28-413; ch. 330 of the same session repeals ch. 116, sec. 1. Both are in force
    on the general effective date, September 30, 1992: the amendment never took effect."""
    con = _db()
    _acts(con, (1, S92, 1992, "act", "116", "general", "1992-09-30"), (2, S92, 1992, "act", "330", "general", "1992-09-30"))
    _change(con, 1, "1", "amend", "28-413")
    _change(con, 1, "2", "amend", "28-429")
    _repeal(con, 2, "3", 1, 1992, "116", "1")
    (e,) = store.get_section_history(con, "28-413")["result"]["events"]
    assert e["never_took_effect"] == {"by": "Laws 1992, ch. 330", "effective": "1992-09-30"}
    (e,) = store.get_section_history(con, "28-429")["result"]["events"]
    assert "never_took_effect" not in e


def test_a_measure_the_voters_rejected_repeals_no_session_law():
    """1983's Proposition 203 would have repealed Laws 1980, ch. 38, sec. 2, which added 37-901; the voters rejected it."""
    con = _db()
    _acts(
        con,
        (1, "34th-legislature-2nd-regular-session", 1980, "act", "38", "general", "1980-07-31"),
        (2, "36th-legislature-1st-regular-session", 1983, "measure", "PROP-203", "rejected", "1980-07-31"),
    )
    _change(con, 1, "2", "add", "37-901")
    _repeal(con, 2, "1", 1, 1980, "38", "2")
    (e,) = store.get_section_history(con, "37-901")["result"]["events"]
    assert "never_took_effect" not in e


def test_a_repeal_retroactive_to_the_changes_own_date_comes_before_it():
    """Laws 1997, ch. 79, sec. 32 adds 28-3396 as an emergency measure in force April 10, 1997; ch. 290, sec. 8 A (in force
    April 30) repeals sec. 32 "effective retroactively to April 10, 1997". Its sec. 8 B repeals a 1996 law's section with
    no such words: that change stands."""
    import zlib

    con = _db()
    _acts(
        con,
        (1, "43rd-legislature-1st-regular-session", 1997, "act", "79", "emergency", "1997-04-10"),
        (2, "43rd-legislature-1st-regular-session", 1997, "act", "290", "emergency", "1997-04-30"),
        (3, "42nd-legislature-2nd-regular-session", 1996, "act", "12", "emergency", "1996-04-20"),
    )
    _change(con, 1, "32", "add", "28-3396")
    _change(con, 3, "2", "amend", "28-3401")
    _repeal(con, 2, "8", 1, 1997, "79", "32")
    _repeal(con, 2, "8", 3, 1996, "12", "2")
    text = (
        "Sec. 8. Repeal A. Laws 1997, chapter 79, sections 30, 31, 32 and 36 through 39 are repealed effective"
        " retroactively to April 10, 1997. B. Laws 1996, chapter 12, section 2 is repealed."
    )
    con.execute(
        "INSERT INTO act_units (act_id, number, kind, path, body_z) VALUES (2, '8', 'section', 'u', ?)",
        (zlib.compress(text.encode()),),
    )
    (e,) = store.get_section_history(con, "28-3396")["result"]["events"]
    assert e["never_took_effect"] == {"by": "Laws 1997, ch. 290", "effective": "1997-04-10"}
    (e,) = store.get_section_history(con, "28-3401")["result"]["events"]
    assert "never_took_effect" not in e


def test_a_conditional_change_with_no_date_repealed_by_a_law_in_force_never_took_effect():
    """Laws 1979, ch. 203 was to take effect on July 1, 1982 "if and only if" the voters amended the constitution at the
    next general election; Laws 1980, ch. 169 (in force July 31, 1980, before that election) repealed its sec. 2, which
    amends 28-101. A dated change the same law repeals after its date stands."""
    con = _db()
    _acts(
        con,
        (1, "34th-legislature-1st-regular-session", 1979, "act", "203", "conditional", None),
        (2, "34th-legislature-2nd-regular-session", 1980, "act", "169", "general", "1980-07-31"),
        (3, "34th-legislature-1st-regular-session", 1979, "act", "17", "general", "1979-06-02"),
    )
    _change(con, 1, "2", "amend", "28-101")
    _change(con, 3, "1", "amend", "28-102")
    _repeal(con, 2, "3", 1, 1979, "203", "2")
    _repeal(con, 2, "4", 3, 1979, "17", "1")
    (e,) = store.get_section_history(con, "28-101")["result"]["events"]
    assert e["never_took_effect"] == {"by": "Laws 1980, ch. 169", "effective": "1980-07-31"}
    (e,) = store.get_section_history(con, "28-102")["result"]["events"]
    assert "never_took_effect" not in e
    # a conditional section in an act otherwise in force (Laws 2015, ch. 13, sec. 2 adding 37-527; ch. 120 of 2016)
    _acts(con, (4, "52nd-legislature-1st-regular-session", 2015, "act", "13", "general", "2015-07-03"),
          (5, "52nd-legislature-2nd-regular-session", 2016, "act", "120", "general", "2016-08-06"))  # fmt: skip
    _change(con, 4, "2", "add", "37-527", eff_kind="conditional")
    _repeal(con, 5, "3", 4, 2015, "13", "2")
    (e,) = store.get_section_history(con, "37-527")["result"]["events"]
    assert e["never_took_effect"] == {"by": "Laws 2016, ch. 120", "effective": "2016-08-06"}
    # the act's other sections took effect on its date: a repeal after that date ends them, it does not cancel them
    _change(con, 4, "11", "amend", "37-528")
    _repeal(con, 5, "4", 4, 2015, "13", "11")
    (e,) = store.get_section_history(con, "37-528")["result"]["events"]
    assert "never_took_effect" not in e


def test_an_add_whose_act_section_a_later_law_repealed_ends_with_that_repeal():
    """Laws 1979, ch. 149, sec. 10 adds 20-1725 (in force May 1, 1979); Laws 1990, ch. 57, sec. 6: "Laws 1979, chapter
    149, section 10 is repealed." The history ended at the add. A repealing law that enacts the section again (Laws 1982,
    third special session, ch. 1 against ch. 210) holds its own row of the section and adds no repeal, nor does a
    repeal of a section changed again after its add."""
    con = _db()
    _acts(
        con,
        (1, "34th-legislature-1st-regular-session", 1979, "act", "149", "emergency", "1979-05-01"),
        (2, "39th-legislature-2nd-regular-session", 1990, "act", "57", "general", "1990-09-27"),
        (3, "35th-legislature-2nd-regular-session", 1982, "act", "210", "general", "1982-07-24"),
        (4, "35th-legislature-3rd-special-session", 1982, "act", "1", "general", "1982-08-18"),
        (5, "35th-legislature-1st-regular-session", 1981, "act", "20", "general", "1981-07-25"),
        (6, "36th-legislature-1st-regular-session", 1983, "act", "5", "general", "1983-07-27"),
    )
    _change(con, 1, "10", "add", "20-1725")
    _repeal(con, 2, "6", 1, 1979, "149", "10")
    sentence = "Laws 1979, chapter 149, section 10 is repealed."  # the act's words, as the parser files them
    con.execute("UPDATE act_sections SET basis = ? WHERE act_id = 2 AND act_section = '6'", (sentence,))
    _change(con, 3, "3", "add", "32-1501")
    _change(con, 4, "2", "add", "32-1501")
    _repeal(con, 4, "1", 3, 1982, "210", "3")
    _change(con, 5, "1", "add", "20-1726")
    _change(con, 6, "2", "amend", "20-1726")
    _repeal(con, 2, "7", 5, 1981, "20", "1")
    events = store.get_section_history(con, "20-1725")["result"]["events"]
    assert [(e["year"], e["chapter"], e["action"]) for e in events] == [(1979, "149", "add"), (1990, "57", "repeal")]
    assert events[1]["basis"] == f"repealed with Laws 1979, ch. 149, sec. 10, which added it: {sentence}"
    # the act names the session-law section, not 20-1725: the repeal is served on its act's day, marked uncertain, its
    # clause the act's words and its note why
    assert (events[1]["effective"], events[1]["uncertain"], events[1]["clause"]) == ("1990-09-27", 1, sentence)
    assert events[1]["note"] == (
        "Laws 1990, ch. 57, sec. 6 repeals Laws 1979, ch. 149, sec. 10, the session-law section that added this section,"
        " and names no section of the statutes; whether this section was repealed with it, and from what day, the words"
        " do not say."
    )
    assert [e["action"] for e in store.get_section_history(con, "32-1501")["result"]["events"]] == ["add", "add"]
    assert [e["action"] for e in store.get_section_history(con, "20-1726")["result"]["events"]] == ["add", "amend"]


def test_a_law_held_for_an_open_question_is_not_repealed_against_its_sections():
    """Laws 2013, ch. 209 sec. 6 adds 19-103; Laws 2014, ch. 5 repeals ch. 209. Whether ch. 209 ever took effect (it was
    referred by petition) is open, so 19-103's history is left as it was."""
    con = _db()
    _acts(
        con,
        (1, "51st-legislature-1st-regular-session", 2013, "act", "209", "general", "2013-09-13"),
        (2, "51st-legislature-2nd-regular-session", 2014, "act", "5", "general", "2014-07-24"),
    )
    _change(con, 1, "6", "add", "19-103")
    _repeal(con, 2, "1", 1, 2013, "209", None)
    assert [e["action"] for e in store.get_section_history(con, "19-103")["result"]["events"]] == ["add"]
