"""A change whose condition failed, through get_section_history: a bill the condition says must not become law did
(Laws 2018, ch. 9 waits on House Bill 2002 not becoming law), or the voters rejected the measure the act waited on. The
event says so in ``condition_failed`` and has no date; it is not the repeal that ended the section, so compilations that
hold the section after it raise no ``repealed_but_compiled``; and no caveat calls its date unsure."""

import json
import sqlite3
import zlib

import pytest

from azlex_mcp import store
from azlex_tools import index

S = "53rd-legislature-2nd-regular-session"


@pytest.fixture()
def con():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(index.SCHEMA)
    for y in (2016, 2020, 2022):
        c.execute("INSERT INTO compilations (year) VALUES (?)", (y,))
        c.execute("INSERT INTO coverage VALUES (?, 36, 'x', 100, 100)", (y,))
    for sec in ("36-9006", "36-9007"):
        c.execute("INSERT INTO sections VALUES (?, 36, ?, NULL, NULL)", (sec, json.dumps([2016, 2020, 2022])))
        for y in (2016, 2020, 2022):
            c.execute(
                "INSERT INTO section_versions (section, title, compilation_year, path, source, body_z)"
                " VALUES (?, 36, ?, ?, 'wayback', ?)",
                (sec, y, f"{sec}/{y}", index.z(f"# {sec}")),
            )
    c.execute(
        "INSERT INTO sessions (slug, year, session, general_effective_date, acts_indexed)"
        " VALUES (?, 2018, 'Regular', '2018-08-03', 1)",
        (S,),
    )
    c.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, path, effective_date, effective_kind) VALUES"
        " (1, ?, 2018, 'act', '9', 'HB2009', 'a1', '2018-08-03', 'general'),"
        " (2, ?, 2018, 'act', '40', 'HB2002', 'a2', '2018-08-03', 'general'),"
        " (3, ?, 2018, 'act', '11', 'SB1011', 'a3', NULL, 'conditional'),"
        " (4, ?, 2018, 'resolution', 'SCR-1001', NULL, 'a4', '2018-08-03', 'general')",
        (S, S, S, S),
    )
    c.execute("UPDATE acts SET measure_year = 2019, measure_number = 125 WHERE id = 4")
    c.execute(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, passed)"
        " VALUES ('54th-legislature-1st-regular-session', 2019, 125, '2018 General', 100, 200, 0)"
    )
    c.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence, eff_kind, eff_date,"
        " eff_clause, eff_uncertain) VALUES (1, '1', 'repeal', '36-9006', 'ars', 'high', 'conditional', NULL, ?, 1),"
        " (3, '1', 'repeal', '36-9007', 'ars', 'high', 'conditional', NULL, NULL, 1)",
        (
            "Section 1 of this act becomes effective only if House Bill 2002, fifty-third legislature, second regular"
            " session, does not become law.",
        ),
    )
    body = (
        "Sec. 4. Conditional enactment\nThis act does not become effective unless Senate concurrent resolution 1001,"
        " fifty-third legislature, second regular session, is approved by the voters."
    )
    c.execute(
        "INSERT INTO act_units (act_id, number, kind, body_z) VALUES (3, '4', 'conditional', ?)",
        (zlib.compress(body.encode()),),
    )
    return c


def _history(con, sec):
    h = store.get_section_history(con, sec)
    (e,) = h["result"]["events"]
    return e, {c["code"]: c["text"] for c in h["caveats"]}


def test_a_change_whose_bill_condition_failed_never_took_effect(con):
    e, caveats = _history(con, "36-9006")
    assert e["effective"] is None
    assert e["condition_failed"] == "This change never took effect: House Bill 2002 became law as Laws 2018, ch. 40."
    assert "condition_met" not in e
    assert caveats["never_took_effect"] == (
        "Laws 2018, ch. 9 (HB2009), sec. 1 (repeal) was to take effect only if a bill did not become law, and House Bill"
        " 2002 became law as Laws 2018, ch. 40: that change never took effect."
    )
    assert "repealed_but_compiled" not in caveats  # 2020 and 2022 hold the section: the repeal never ended it
    assert "effective_uncertain" not in caveats  # a void change has no date to be unsure of


def test_a_change_whose_measure_the_voters_rejected_never_took_effect(con):
    e, caveats = _history(con, "36-9007")
    assert e["effective"] is None
    assert e["condition_failed"] == "the voters rejected Proposition 125 (2018 General)"
    assert "condition_met" not in e
    assert "repealed_but_compiled" not in caveats
    assert "effective_uncertain" not in caveats
