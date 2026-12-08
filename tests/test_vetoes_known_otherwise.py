"""A veto the index knows with no veto row: an act passed over it, or a journal's vote to override it."""

import re
import sqlite3

from azlex_mcp import store
from azlex_tools import index


def _con():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    for stmt in index.SCHEMA.split(";"):
        if re.search(r"CREATE TABLE (?:acts|vetoes|floor_votes)\b", stmt):
            con.execute(stmt)
    con.execute("INSERT INTO acts (id, year, session_slug, chapter, bill, path, kind, over_veto, vetoed_date,"
                " overridden_date) VALUES (1, 1976, '32nd-legislature-2nd-regular-session', '104', 'HB2356', 'p1',"
                " 'act', 1, '1976-06-18', '1976-06-21')")  # fmt: skip
    for ch, outcome, yes, no in (("senate", "failed", 10, 8), ("house", "passed", 44, 8)):
        con.execute("INSERT INTO floor_votes (session_slug, year, chamber, date, measure, motion, outcome, yes, no)"
                    " VALUES ('19th-legislature-1st-regular-session', 1949, ?, '1949-03-20', 'HB71', 'veto override',"
                    " ?, ?, ?)", (ch, outcome, yes, no))  # fmt: skip
    return con


def test_an_act_passed_over_the_veto_is_said_where_no_veto_row_is_held():
    r = store.get_vetoes(_con(), "1976", bill="HB2356")
    assert r["result"] is None
    (c,) = [c for c in r["caveats"] if c.get("overridden")]
    assert c["overridden"] == ["HB2356"]
    assert c["text"] == (
        "Passed over the governor's veto, so the volume prints the act and no veto letter: Laws 1976, ch. 104 "
        "(HB2356), vetoed June 18, 1976, passed over the veto June 21, 1976."
    )


def test_a_journal_vote_to_override_a_veto_whose_letter_is_not_held_is_said():
    r = store.get_vetoes(_con(), "1949", bill="HB71")
    (c,) = [c for c in r["caveats"] if c.get("override_votes")]
    assert c["override_votes"] == ["1949 HB71"] and "(Senate failed 10-8, House passed 44-8)" in c["text"]
    assert not [c for c in store.get_vetoes(_con(), "1949", bill="HB72")["caveats"] if c.get("override_votes")]


def test_a_year_before_the_first_indexed_veto_letter_is_not_said_to_print_none():
    """Laws 1935 p. 557 prints Governor Moeur's veto of House Bill No. 194, but veto letters are indexed from 1939:
    the index holds none for 1935, which is not the same as the volume printing none."""
    con = _con()
    for stmt in index.SCHEMA.split(";"):
        if re.search(r"CREATE TABLE sessions\b", stmt):
            con.execute(stmt)
    con.execute("INSERT INTO sessions (slug, year) VALUES ('12th-legislature-1st-regular-session', 1935)")
    con.execute("INSERT INTO vetoes (session_slug, year, kind, bill, date) VALUES"
                " ('14th-legislature-1st-regular-session', 1939, 'letter', 'HB1', 'March 1 1939')")  # fmt: skip
    for arg in ("1935", "12th-legislature-1st-regular-session"):
        (c,) = [c for c in store.get_vetoes(con, arg)["caveats"] if c["code"] == "not_found"]
        assert c["text"] == (
            f"The index holds no veto letter for {arg}: veto letters are indexed from 1939 on, and an earlier volume"
            " may print one."
        )
    (c,) = [c for c in store.get_vetoes(con, "1940")["caveats"] if c["code"] == "not_found"]
    assert c["text"] == "No veto is printed for 1940."
