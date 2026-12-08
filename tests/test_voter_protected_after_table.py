"""A measure the voters approved after Council's Proposition 105 table is said to be protected all the same."""

import re
import sqlite3

from azlex_mcp import store
from azlex_tools import index


def _con():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    for stmt in index.SCHEMA.split(";"):
        if re.search(r"CREATE TABLE (?:voter_protected|ballot_measures|meta)\b", stmt):
            con.execute(stmt)
    con.execute("INSERT INTO voter_protected (number, section, action, election, type, prop, source) VALUES"
                " ('36-2850', '36-2850', 'Added', '2020', 'I', '207',"
                " 'Legislative Council, Proposition 105 Requirements, December 2024')")  # fmt: skip
    for n, passed, kind, desc in ((316, 1, "referendum, referred by the Legislature", "Relating To Tax"),
                                  (317, 0, "referendum, referred by the Legislature", "Relating To Roads"),
                                  (320, 1, "referendum, referred by the Legislature", "Amendment To The Arizona Constitution")):  # fmt: skip
        con.execute("INSERT INTO ballot_measures (session_slug, year, number, election, passed, description, kind)"
                    " VALUES ('58th-legislature-1st-regular-session', 2027, ?, '2026 General', ?, ?, ?)",
                    (n, passed, desc, kind))  # fmt: skip
    return con


def test_a_statute_measure_approved_after_the_table_is_said_protected():
    r = store.get_voter_protected(_con(), measure_year=2026)
    (c,) = [c for c in r["caveats"] if c.get("measures")]
    assert c["measures"] == [316]  # 317 failed; 320 amends the constitution
    assert c["text"].startswith("The voters approved Proposition 316 (2026 General) after the table's date")


def test_a_year_the_table_covers_adds_nothing():
    assert not [c for c in store.get_voter_protected(_con(), measure_year=2012)["caveats"] if c.get("measures")]
