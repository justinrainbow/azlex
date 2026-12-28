"""bill_files_coverage counts the files with a sponsor or an event in one grouped pass: the same counts as the
correlated EXISTS it replaces, which scanned all of bill_file_sponsors for every file in an index without an index on
bill_file_id."""

import sqlite3

import pytest

from azlex_mcp import store
from azlex_tools.index import SCHEMA

# the query as it was (0.1.0 to 0.2.0): the reference for the counts
REFERENCE = (
    "SELECT b.year, COUNT(*), SUM(b.title IS NOT NULL), SUM(b.outcome IS NOT NULL AND b.outcome <> 'unknown'),"
    " SUM(b.chapter IS NOT NULL), SUM(b.signed_date IS NOT NULL),"
    " SUM(EXISTS (SELECT 1 FROM bill_file_sponsors s WHERE s.bill_file_id = b.id)),"
    " SUM(EXISTS (SELECT 1 FROM bill_file_events e WHERE e.bill_file_id = b.id))"
    " FROM bill_files b{w} GROUP BY b.year ORDER BY b.year"
)
KEYS = ("measures", "title", "outcome", "chapter", "signed_date", "sponsors", "events")
S71, S94 = "30th-legislature-1st-regular-session", "41st-legislature-2nd-regular-session"


@pytest.fixture
def con():
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA)
    files = [  # id, slug, year, bill, title, outcome, chapter, signed_date
        (1, S71, 1971, "HB1", "A title", "passed", 12, "1971-04-01"),
        (2, S71, 1971, "HB2", None, "unknown", None, None),
        (3, S71, 1971, "SB1", "Another", "failed", None, None),
        (4, S94, 1994, "HB2001", "T", "passed", 7, "1994-03-30"),
        (5, S94, 1994, "SB1001", None, None, None, None),
        (6, S94, 1994, "SCR1004", "R", "passed", None, None),
    ]
    con.executemany(
        "INSERT INTO bill_files (id, session_slug, year, bill, title, outcome, chapter, signed_date)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        files,
    )
    # file 1: two sponsors and three events; 3: a sponsor only; 4: events only; 6: one of each; 2 and 5: neither
    for i, (fid, name) in enumerate([(1, "Smith"), (1, "Jones"), (3, "Brown"), (6, "Gray")], start=1):
        slug, year = next((f[1], f[2]) for f in files if f[0] == fid)
        con.execute(
            "INSERT INTO bill_file_sponsors (id, bill_file_id, session_slug, year, bill, name) VALUES (?, ?, ?, ?, ?, ?)",
            (i, fid, slug, year, "x", name),
        )
    for i, fid in enumerate([1, 1, 1, 4, 4, 6], start=1):
        slug, year = next((f[1], f[2]) for f in files if f[0] == fid)
        con.execute(
            "INSERT INTO bill_file_events (id, bill_file_id, session_slug, year, bill, event) VALUES (?, ?, ?, ?, ?, ?)",
            (i, fid, slug, year, "x", "referred"),
        )
    return con


def _reference(con, year_or_slug):
    where, params = store._years_where("b", year_or_slug)
    w = (" WHERE " + " AND ".join(where)) if where else ""
    return {r[0]: dict(zip(KEYS, r[1:])) for r in con.execute(REFERENCE.format(w=w), params)}


@pytest.mark.parametrize("year_or_slug", [None, 1971, 1994, "1970-1995", "1971 - 1971", S71, S94, 2024, "nonesuch"])
def test_the_counts_are_the_correlated_querys(con, year_or_slug):
    got = store.bill_files_coverage(con, year_or_slug)["bill_files_by_year"]
    assert got == _reference(con, year_or_slug)


def test_a_file_with_several_sponsors_or_events_counts_once(con):
    got = store.bill_files_coverage(con)["bill_files_by_year"]
    assert got[1971] == {"measures": 3, "title": 2, "outcome": 2, "chapter": 1, "signed_date": 1, "sponsors": 2, "events": 1}
    assert got[1994] == {"measures": 3, "title": 2, "outcome": 2, "chapter": 1, "signed_date": 1, "sponsors": 1, "events": 2}


def test_the_index_has_the_sponsors_file_index_and_the_answer_needs_none(con):
    assert con.execute("SELECT 1 FROM sqlite_master WHERE name = 'ix_bill_file_sponsors_file'").fetchone()
    con.execute("DROP INDEX ix_bill_file_sponsors_file")  # an index built before it: the same counts
    assert store.bill_files_coverage(con, 1971)["bill_files_by_year"] == _reference(con, 1971)
