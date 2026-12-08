"""get_section_history says so when its last change is a repeal but compilations after the repeal took effect hold the
section (15-751: 2000 Proposition 203 repealed and enacted anew title 15, chapter 7, article 3.1; the index holds the
repeal, not the enactment), and not when a later compilation complete for the title bears the repeal out."""

import json
import sqlite3

import pytest

from azlex_mcp import store
from azlex_tools import index


@pytest.fixture()
def con():
    """36-9001 is repealed by Laws 2018 ch. 3 and in no compilation after; 36-9002 by the same act, yet in 2020 and 2022;
    36-9004 by a repeal that waits on a condition; 36-9005 is amended last."""
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(index.SCHEMA)
    years = (2016, 2020, 2022, 2024)
    c.executemany("INSERT INTO compilations (year) VALUES (?)", [(y,) for y in years])
    c.executemany("INSERT INTO coverage VALUES (?, 36, 'x', ?, 100)", [(2016, 100), (2020, 95), (2022, 40), (2024, 60)])
    snaps = {"36-9001": [2016], "36-9002": [2016, 2020, 2022], "36-9004": [2016, 2020], "36-9005": [2016, 2020]}
    for sec, held in snaps.items():
        c.execute("INSERT INTO sections VALUES (?, 36, ?, NULL, NULL)", (sec, json.dumps(held)))
        for y in held:
            c.execute(
                "INSERT INTO section_versions (section, title, compilation_year, path, source, body_z)"
                " VALUES (?, 36, ?, ?, 'wayback', ?)",
                (sec, y, f"{sec}/{y}", index.z(f"# {sec}")),
            )
    c.execute(
        "INSERT INTO sessions (slug, year, session, general_effective_date, acts_indexed)"
        " VALUES ('s18', 2018, 'Regular', '2018-08-03', 1)"
    )
    c.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, path, effective_date)"
        " VALUES (1, 's18', 2018, 'act', '3', 'HB2001', 'a1', '2018-08-03')"
    )
    c.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, path, effective_date, effective_kind)"
        " VALUES (2, 's18', 2018, 'act', '9', 'HB2009', 'a2', '2018-08-03', 'conditional')"
    )
    c.executemany(
        "INSERT INTO act_sections (act_id, action, section) VALUES (?, ?, ?)",
        [(1, "repeal", "36-9001"), (1, "repeal", "36-9002"), (2, "repeal", "36-9004"), (1, "amend", "36-9005")],
    )
    return c


def _said(con, sec):
    return [c for c in store.get_section_history(con, sec)["caveats"] if c["code"] == "repealed_but_compiled"]


def test_a_repeal_the_later_compilations_contradict_is_said(con):
    (c,) = _said(con, "36-9002")
    assert c["text"] == (
        "The history's last change is a repeal (Laws 2018, ch. 3 (HB2001)), but the compilations of 2020-2022 hold the"
        " section, so it was enacted again (an act that repeals and re-enacts a section on one date lists the repeal"
        " last), a later act put the repeal off or cancelled it, or an enactment is missing from the history; the text"
        " served is the compilations'."
    )


def test_not_said_without_a_later_compilation_or_a_last_repeal(con):
    assert not _said(con, "36-9001")  # no compilation after the repeal holds it
    assert not _said(con, "36-9005")  # its last change is an amendment
    assert not _said(con, "36-9004")  # a repeal that waits on its condition is no evidence


def test_not_said_when_a_complete_later_compilation_lacks_it(con):
    con.execute("UPDATE coverage SET archived = 95 WHERE compilation_year = 2024")  # 2024: 95% of title 36, no 36-9002
    assert not _said(con, "36-9002")
    con.execute("UPDATE coverage SET archived = 89 WHERE compilation_year = 2024")  # under 90%: proves nothing
    assert len(_said(con, "36-9002")) == 1


def test_a_repeal_by_a_measure_the_voters_rejected_is_no_repeal(con):
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_date)"
        " VALUES (3, 's18', 2018, 'measure', 'PROP-302', 'a3', '2018-08-03')"
    )
    con.execute(
        "INSERT INTO ballot_measures (session_slug, year, number, election, passed) VALUES ('s18', 2018, 302, '2016 General', 0)"
    )
    con.execute("INSERT INTO act_sections (act_id, action, section) VALUES (3, 'repeal', '36-9005')")
    assert not _said(con, "36-9005")  # its last real change is still the amendment
    con.execute("UPDATE ballot_measures SET passed = 1")
    assert len(_said(con, "36-9005")) == 1


def test_a_repeal_of_one_version_is_left_to_its_note():
    out = {
        "events": [
            {"action": "amend", "year": 2023, "chapter": "14", "effective": "2023-10-30"},
            {"action": "repeal", "year": 2024, "chapter": "105", "effective": "2024-09-14", "version_only": {"version": "v"}},
        ],
        "snapshots": [{"compilation_year": 2026}],
    }
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    assert store._repeal_outlived(con, out, [], {}) is None


def test_a_delayed_repeal_a_later_act_put_off_is_named_among_the_cases(con):
    """41-1512: 2016 ch. 372 repealed it from and after December 31, 2023; a later act put the repeal off, and the
    compilations after 2024 still hold it (as "(Rpld. 1/1/32)")."""
    con.execute(
        "INSERT INTO sessions (slug, year, session, general_effective_date, acts_indexed)"
        " VALUES ('s16', 2016, 'Regular', '2016-08-06', 1)"
    )
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, path, effective_date)"
        " VALUES (4, 's16', 2016, 'act', '372', 'HB2666', 'a4', '2016-08-06')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, action, section, eff_kind, eff_date) VALUES (4, 'repeal', '36-9005', 'stated', '2019-01-01')"
    )
    (c,) = _said(con, "36-9005")
    assert c["text"].startswith(
        "The history's last change is a repeal (Laws 2016, ch. 372 (HB2666)), but the compilations of 2020 "
    )
    assert "a later act put the repeal off or cancelled it" in c["text"]
