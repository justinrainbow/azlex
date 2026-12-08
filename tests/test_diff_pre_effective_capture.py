"""diff_section says when the newer side was captured before an act that changes the section took effect: 28-3154's
1999 snapshot, captured 1999-11-11, before Laws 1999, ch. 14 took effect on 2000-01-01, is the 1998 text word for word,
so a diff of the two shows nothing of that act."""

import json
import re
import sqlite3

import pytest

from azlex_mcp import store
from azlex_tools import index

# web/tests/caveats.test.ts's AGENT_WORDS, as written there: no tool names, parameters or code words in a caveat's text
AGENT_WORDS = re.compile(
    r"\b\w+=|\bpass\b|(?<!roll )\bcall\b|\bget_\w+|\braise\b|`|\bslugs?\b|\boffset\b|\bmax_chars\b|\b[a-z]+_[a-z_]+\b"
    r"|\d+(?:st|nd|rd|th)-legislature-|\bsnapshots?\b|\(s\)|<!--",
    re.I,
)


@pytest.fixture()
def con():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.executemany("INSERT INTO compilations (year) VALUES (?)", [(1998,), (1999,)])
    rows = [
        ("28-3154", 1998, 1, "19990301000000", "A. The text before."),
        ("28-3154", 1999, 1, "19991111000000", "A. The text before."),  # before ch. 14 took effect
        ("28-3160", 1998, 1, "19990301000000", "A. The text before."),
        ("28-3160", 1999, 1, "20000201000000", "A. The text after."),  # captured after it took effect
        ("30-723", 1998, 1, "19990301000000", "A. The text."),
        ("30-723", 1999, 1, "19991111000000", "A. The text."),  # repealed from 2004: not a late capture
        ("31-235", 1998, 1, "19990301000000", "A. The text before."),
        ("31-235", 1999, 1, "19991111000000", "A. The text before."),
        ("31-235", 1999, 2, "19991111000000", "A. The text after."),  # the delayed change printed as a version
    ]
    for sec, year, version, ts, body in rows:
        con.execute(
            "INSERT INTO section_versions (section, title, compilation_year, version, path, source, wayback_timestamp, body_z)"
            " VALUES (?, ?, ?, ?, ?, 'wayback', ?, ?)",
            (sec, int(sec.split("-")[0]), year, version, f"{sec}/{year}/{version}", ts, index.z(body)),
        )
    for sec in ("28-3154", "28-3160", "30-723", "31-235"):
        con.execute("INSERT INTO sections VALUES (?, ?, ?, NULL, NULL)", (sec, int(sec.split("-")[0]), json.dumps([1998, 1999])))
    con.executemany(
        "INSERT INTO sessions (slug, year, session, general_effective_date, acts_indexed) VALUES (?, ?, 'Regular', ?, 1)",
        [("s99", 1999, "1999-08-06"), ("s00", 2000, "2000-07-18")],
    )
    con.executemany(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, path, effective_date) VALUES (?, 's99', 1999, 'act', ?, ?, ?, ?)",
        [(1, "14", "SB1001", "a1", "2000-01-01"), (2, "262", "HB2001", "a2", "2004-01-01")],
    )
    con.executemany(
        "INSERT INTO act_sections (act_id, act_section, section, action, confidence) VALUES (?, '1', ?, ?, 'high')",
        [(1, "28-3154", "amend"), (1, "28-3160", "amend"), (2, "30-723", "repeal"), (1, "31-235", "amend")],
    )
    return con


def early(caveats):
    return [c for c in caveats if c["code"] == "snapshot_gap" and "before Laws" in c["text"]]


def test_a_newer_side_captured_before_the_act_took_effect_is_said(con):
    d = store.diff_section(con, "28-3154", 1998, 1999)
    assert d["result"]["identical"]
    [c] = early(d["caveats"])
    assert c["text"] == (
        "The 1999 text of 28-3154 was captured on 1999-11-11, before Laws 1999, ch. 14 took effect (2000-01-01), so it"
        " does not show what that act changed, and this diff leaves it out."
    )
    assert c["captured"] == "1999-11-11" and [a["chapter"] for a in c["acts"]] == ["14"]
    assert not AGENT_WORDS.search(c["text"])
    # the sides asked the other way round: the newer side is still 1999's
    assert early(store.diff_section(con, "28-3154", 1999, 1998)["caveats"]) == [c]


def test_no_caveat_where_the_capture_holds_the_change_or_none_was_due(con):
    assert not early(store.diff_section(con, "28-3160", 1998, 1999)["caveats"])  # captured after
    assert not early(store.diff_section(con, "30-723", 1998, 1999)["caveats"])  # a repeal set for 2004
    assert not early(store.diff_section(con, "31-235", 1998, 1999)["caveats"])  # the change is the year's version 2
