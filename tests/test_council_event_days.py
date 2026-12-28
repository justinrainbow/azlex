"""A change whose own clause dates it by an event with no calendar day takes the day Legislative Council's table gives
(index.council_event_days). Modelled on Laws 2016, ch. 347, sec. 16."""

import sqlite3

from azlex_tools import index

S = "52nd-legislature-2nd-regular-session"
CLAUSE = (
    "Sections 1 through 3 and sections 5 through 15 of this act are effective from and after the last day for filing a"
    " preelection campaign finance report for the November 2016 general election"
)


def _db(effective: str, kind: str = "stated") -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute("INSERT INTO acts (id, session_slug, year, kind, path, chapter) VALUES (1, ?, 2016, 'act', 'a1', '347')", (S,))
    con.execute(
        "INSERT INTO act_sections (id, act_id, act_section, action, section, target_kind, eff_kind, eff_clause, basis)"
        " VALUES (1, 1, '1', 'amend', '16-311', 'ars', ?, ?, 'as amended by Laws 2016, chapter 79, section 5')",
        (kind, CLAUSE),
    )
    con.execute(
        "INSERT INTO council_sections (session_slug, year, section, action, chapter, act_section, effective, act_id)"
        " VALUES (?, 2016, '16-311', 'amd', '347', '1', ?, 1)",
        (S, effective),
    )
    return con


def test_an_event_clause_takes_councils_day_with_a_note_that_ends_the_basis():
    con = _db("11/5/16")
    done = index.council_event_days(con, lambda *_: None)
    assert done == ["Laws 2016, ch. 347 sec. 1 16-311: 2016-11-05 from Council's 11/5/16"]
    kind, date, basis = con.execute("SELECT eff_kind, eff_date, basis FROM act_sections").fetchone()
    assert (kind, date) == ("stated", "2016-11-05")
    con.execute("UPDATE act_sections SET basis = basis || '; section read as 16-311'")
    index.date_note_last(con, lambda *_: None)
    assert con.execute("SELECT basis FROM act_sections").fetchone()[0] == (
        "as amended by Laws 2016, chapter 79, section 5; section read as 16-311; effective date from Legislative"
        " Council's table: the act's clause names an event with no calendar day, and Council gives November 5, 2016"
    )


def test_council_entries_that_are_not_a_plain_day_or_a_condition_leave_the_change_alone():
    for effective, kind in (("G", "stated"), ("E (4/1/19)", "stated"), ("11/5/16", "conditional")):
        con = _db(effective, kind)
        assert index.council_event_days(con, lambda *_: None) == []
        assert con.execute("SELECT eff_date FROM act_sections").fetchone() == (None,)
