"""The sections table is filled in sorted order, so a section's rowid is the same in every build of the same inputs.
It was filled from a set, whose order changes with each process's string hashing: two builds of identical rows gave
different rowids."""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

from azlex_tools import index

ROOT = Path(__file__).resolve().parent.parent

SNAPSHOT = {
    "13-1105": {"title": 13, "years": {2003, 2026}},
    "1-101": {"title": 1, "years": {2026}},
    "36-2850": {"title": 36, "years": {1999}},
    "13-1102": {"title": 13, "years": {2026}},
}


def _fill(snapshot: dict) -> list[tuple]:
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute("INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (1, 's', 2001, 'act', '1', 'a')")
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, new_number, target_kind, confidence)"
        " VALUES (1, '2', 'renumber', '41-1001', '41-999', 'ars', 'high')"
    )
    index.index_sections_table(con, snapshot)
    return con.execute("SELECT rowid, section FROM sections ORDER BY rowid").fetchall()


def test_sections_get_rowids_in_sorted_order_whatever_order_they_arrive_in():
    rows = _fill(SNAPSHOT)
    assert [s for _, s in rows] == sorted(["13-1105", "1-101", "36-2850", "13-1102", "41-1001", "41-999"])
    assert _fill(dict(reversed(list(SNAPSHOT.items())))) == rows


def test_two_processes_with_different_string_hashing_give_the_same_rowids():
    code = "import sys; sys.path.insert(0, sys.argv[1]); import tests.test_sections_table_order as t; print(t._fill(t.SNAPSHOT))"
    outs = {
        subprocess.run(
            [sys.executable, "-c", code, str(ROOT)],
            env={**os.environ, "PYTHONHASHSEED": seed},
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        for seed in ("1", "2", "3")
    }
    assert len(outs) == 1, outs
