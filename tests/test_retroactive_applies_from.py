"""A retroactive date is not the date a change took effect: Laws 2001 ch. 314 (effective 2001-08-09) applies
"retroactive to December 31, 1982". Its events keep the act's own date as ``effective`` and the retroactive one as
``applies_from``, so an as-of reading never has the act in force before it was enacted."""

import json
import sqlite3

import pytest

from azlex_mcp import store
from azlex_tools import index


class _Con(sqlite3.Connection):
    n = 0  # rows the pass changed


@pytest.fixture()
def con():
    con = sqlite3.connect(":memory:", factory=_Con)
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute("INSERT INTO compilations (year, path) VALUES (1997, '1997/s')")
    con.executemany(
        "INSERT INTO sessions (slug, year, session, general_effective_date, acts_indexed) VALUES (?, ?, 'Regular Session', ?, 1)",
        [(f"s{y}", y, d) for y, d in ((1984, "1984-08-03"), (1997, "1997-07-21"), (1998, "1998-06-20"),
                                     (1999, "1999-08-06"), (2000, "2000-07-18"), (2001, "2001-08-09"))],
    )  # fmt: skip
    acts = [
        (1, "s1997", 1997, "150", "1997-07-21", "general", None),
        (2, "s2001", 2001, "314", "2001-08-09", "general", None),
        (3, "s1984", 1984, "371", "1984-05-05", "emergency", None),  # "retroactively from and after June 30, 1984"
        (4, "s1999", 1999, "7", "1999-08-06", "general", "1999-01-01"),  # the whole act applies from a date
    ]
    con.executemany(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_date, effective_kind, applies_from)"
        " VALUES (?, ?, ?, 'act', ?, ?, ?, ?, ?)",
        [(i, s, y, ch, f"a{i}", eff, kind, af) for i, s, y, ch, eff, kind, af in acts],
    )
    con.executemany(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence, eff_kind, eff_date, eff_clause)"
        " VALUES (?, ?, ?, ?, 'ars', 'high', ?, ?, ?)",
        [
            (1, "1", "add", "43-1001", None, None, None),
            (2, "3", "amend", "43-1001", "retroactive", "1982-12-31",
             "Section 43-1001, as amended by this act, is effective retroactively to December 31, 1982."),
            (3, "7", "amend", "42-1390", "retroactive", "1984-06-30",
             "Sections 7 and 8 of this act are effective retroactively from and after June 30, 1984."),
            (4, "1", "amend", "43-1001", None, None, None),
        ],
    )  # fmt: skip
    con.execute(
        "INSERT INTO section_versions (section, title, compilation_year, path, source, body_z) VALUES ('43-1001', 43, 1997,"
        " '1997/s/43-1001.md', 'wayback', ?)",
        (index.z("# 43-1001. Definitions"),),
    )
    con.execute("INSERT INTO sections VALUES ('43-1001', 43, ?, 1, 2)", (json.dumps([1997]),))
    con.n = index.separate_retroactive(con, lambda *_: None)
    return con


def test_the_retroactive_date_is_kept_apart(con):
    assert con.n == 1
    rows = {r[0]: tuple(r)[1:] for r in con.execute("SELECT act_id, eff_kind, eff_date, applies_from FROM act_sections")}
    assert rows[2] == ("retroactive", None, "1982-12-31")
    assert rows[3] == ("retroactive", "1984-06-30", None)  # after the act's own date: a delayed date, kept
    assert rows[1] == (None, None, None)


def test_as_of_a_date_before_the_act_it_is_not_in_force(con):
    r = store.get_section(con, "43-1001", as_of="1999-06-30")
    [gap] = [c for c in r["caveats"] if c["code"] == "snapshot_gap"]
    assert [a["chapter"] for a in gap["acts"]] == []  # ch. 314 came in 2001; ch. 7 took effect 1999-08-06
    r = store.get_section(con, "43-1001", as_of="2001-12-31")
    [gap] = [c for c in r["caveats"] if c["code"] == "snapshot_gap"]
    acts = {a["chapter"]: a for a in gap["acts"]}
    assert acts["314"]["effective"] == "2001-08-09" and acts["314"]["applies_from"] == "1982-12-31"
    assert acts["7"]["applies_from"] == "1999-01-01"


def test_the_history_shows_both_dates_in_the_acts_order(con):
    events = store.get_section_history(con, "43-1001")["result"]["events"]
    assert [e["chapter"] for e in events] == ["150", "7", "314"]
    e = {x["chapter"]: x for x in events}
    assert (e["314"]["effective"], e["314"]["applies_from"], e["314"]["effective_kind"]) == (
        "2001-08-09",
        "1982-12-31",
        "retroactive",
    )
    assert "applies_from" not in e["150"]


def test_get_act_gives_the_changes_retroactive_date(con):
    [c] = store.get_act(con, 2001, chapter="314")["result"]["changes"]
    assert c["applies_from"] == "1982-12-31" and c["eff_date"] is None
    [c] = store.get_act(con, 1997, chapter="150")["result"]["changes"]
    assert "applies_from" not in c
