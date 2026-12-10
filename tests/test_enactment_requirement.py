"""An act whose effective clause is Ariz. Const. art. IX, sec. 22's two-thirds requirement (Proposition 108) prints, as
enacted, no emergency clause (an earlier version of the bill may have carried one: 2000 HB2013's first House vote): ``acts.enactment_requirement`` names the requirement, its roll calls take no emergency mark from it,
and the section tools say so on its events. The clause lines are the volumes' own (2003 ch. 202, SB1103; 1993 ch. 168
and 1994 ch. 151 as OCR read them)."""

import json
import re
import sqlite3
from pathlib import Path

import pytest

from azlex_mcp import store
from azlex_tools import index

ROOT = Path(__file__).resolve().parents[1]

ART_IX = (
    "this act is effective only on the affirmative vote of at least two-thirds of the members of each house of the "
    "legislature and is effective immediately on the signature of the governor or, if the governor vetoes this act, on "
    "the subsequent affirmative vote of at least three-fourths of the members of each house of the legislature."
)
EMERGENCY = (
    "This act is an emergency measure that is necessary to preserve the public peace, health or safety and is operative "
    "immediately as provided by law."
)


@pytest.mark.parametrize(
    "clause",
    [
        ART_IX,
        "this act is effective only on the affirmative vote of at least two-thirds ofthe members of each house of the",
        "this act is effective only on the affirmative vote of at least two-thirds of the members cf each house of the",
    ],
)
def test_the_art_ix_clause_is_a_requirement_for_enactment(clause):
    assert index.enactment_requirement(clause) == "two-thirds of the members of each house (Ariz. Const. art. IX, sec. 22)"


@pytest.mark.parametrize(
    "clause", [EMERGENCY, None, "", "Sec. 4. Effective date. This act is effective from and after June 30, 2004."]
)
def test_other_clauses_carry_none(clause):
    assert index.enactment_requirement(clause) is None


def _votes_db() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE acts (id INTEGER PRIMARY KEY, effective_kind TEXT, effective_clause TEXT)")
    con.execute(
        "CREATE TABLE floor_votes (id INTEGER PRIMARY KEY, act_id INT, year INT, chamber TEXT, measure TEXT, motion TEXT,"
        " emergency INT, source TEXT, notes TEXT, yes INT)"
    )
    return con


def test_a_requirement_acts_roll_calls_take_no_emergency_mark():
    # 2003 SB1103 (ch. 202): the House's 41-16 reconsideration and the Senate's 20-8 final reading carried no emergency
    # clause; an emergency act's final passage beside it keeps the mark
    con = _votes_db()
    con.executemany("INSERT INTO acts VALUES (?,?,?)", [(1, "emergency", ART_IX), (2, "emergency", EMERGENCY)])
    src = "the House journal (2003), Arizona Memory Project item 38792"
    con.executemany(
        "INSERT INTO floor_votes VALUES (?,?,?,?,?,?,0,?,'[]',?)",
        [
            (1, 1, 2003, "house", "SB1103", "third reading", src, 41),
            (2, 1, 2003, "senate", "SB1103", "final reading", src, 20),
            (3, 2, 2003, "house", "SB1100", "third reading", src, 50),
        ],
    )
    assert index.fill_unmarked_emergencies(con, lambda *_: None) == 1
    marked = {r[0]: (r[1], json.loads(r[2])) for r in con.execute("SELECT id, emergency, notes FROM floor_votes")}
    assert marked[1] == (0, []) and marked[2] == (0, []) and marked[3][0] == 1


def test_note_enactment_requirements_sets_only_those_acts():
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE acts (id INTEGER PRIMARY KEY, effective_clause TEXT, enactment_requirement TEXT)")
    con.executemany("INSERT INTO acts (id, effective_clause) VALUES (?,?)", [(1, ART_IX), (2, EMERGENCY), (3, None)])
    assert index.note_enactment_requirements(con, lambda *_: None) == 1
    assert [r[0] for r in con.execute("SELECT id FROM acts WHERE enactment_requirement IS NOT NULL")] == [1]


def _store_db() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE acts (id INTEGER PRIMARY KEY, enactment_requirement TEXT)")
    con.executemany(
        "INSERT INTO acts VALUES (?,?)",
        [(202, "two-thirds of the members of each house (Ariz. Const. art. IX, sec. 22)"), (7, None)],
    )
    return con


def test_events_of_such_acts_gain_the_key_and_the_result_one_caveat():
    con = _store_db()
    out = {
        "result": {
            "section": "32-4201",
            "events": [
                {"act_id": 202, "action": "add", "effective_kind": "emergency", "effective": "2003-05-12"},
                {"act_id": 202, "action": "amend", "effective_kind": "stated", "effective": "2003-09-18"},
                {"act_id": 7, "action": "amend", "effective_kind": "emergency", "effective": "2004-04-01"},
            ],
            "versions": [{"acts": [{"act_id": 202, "effective_kind": "emergency"}]}],
        },
        "coverage": {},
        "caveats": [{"code": "ocr_text", "text": "x"}],
    }
    before = json.loads(json.dumps(out))
    store._mark_enactment_requirements(con, out)
    ev = out["result"]["events"]
    assert ev[0]["enactment_requirement"].startswith("two-thirds") and list(ev[0])[:-1] == list(before["result"]["events"][0])
    assert "enactment_requirement" not in ev[1] and "enactment_requirement" not in ev[2]
    assert out["result"]["versions"][0]["acts"][0]["enactment_requirement"].startswith("two-thirds")
    # nothing else moves: drop the added keys and the result is what it was, the caveat added once at the end
    strip = json.loads(
        json.dumps(out).replace(
            ', "enactment_requirement": "two-thirds of the members of each house (Ariz. Const. art. IX, sec. 22)"', ""
        )
    )
    assert strip["result"] == before["result"]
    assert [c["code"] for c in out["caveats"]] == ["ocr_text", "enactment_requirement"]
    store._mark_enactment_requirements(con, out)  # once per result, however often applied
    assert [c["code"] for c in out["caveats"]] == ["ocr_text", "enactment_requirement"]


def test_get_acts_act_keeps_the_column_only_where_set():
    con = _store_db()
    plain = {"result": {"id": 7, "act_id": None, "effective_kind": "general", "enactment_requirement": None}, "caveats": []}
    store._mark_enactment_requirements(con, plain)
    assert "enactment_requirement" not in plain["result"] and plain["caveats"] == []
    rfe = {
        "result": {
            "id": 202,
            "effective_kind": "emergency",
            "enactment_requirement": "two-thirds of the members of each house (Ariz. Const. art. IX, sec. 22)",
        },
        "caveats": [],
    }
    store._mark_enactment_requirements(con, rfe)
    assert [c["code"] for c in rfe["caveats"]] == ["enactment_requirement"]


def test_an_index_before_the_column_changes_nothing():
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE acts (id INTEGER PRIMARY KEY)")
    out = {"result": {"events": [{"act_id": 1, "effective_kind": "emergency"}]}, "caveats": []}
    store._mark_enactment_requirements(con, out)
    assert out == {"result": {"events": [{"act_id": 1, "effective_kind": "emergency"}]}, "caveats": []}


@pytest.mark.dist
def test_no_such_act_prints_an_emergency_clause_too():
    """The fill's skip is safe only while no act whose effective clause is the requirement also prints an emergency
    clause (measured 2026-12-07: none of 132): checked against each act's section files where ars/ is here."""
    db = index_db()
    if db is None or not (ROOT / "ars").is_dir():
        pytest.skip("no built index with enactment_requirement, or no ars/ tree")
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    rows = con.execute("SELECT year, chapter, path FROM acts WHERE enactment_requirement IS NOT NULL").fetchall()
    assert rows
    clause = re.compile(r"emergency measure|preserve the public peace|preservation of the public peace", re.I)
    both = []
    for year, chapter, path in rows:
        d = ROOT / "ars" / path
        text = " ".join(f.read_text(errors="replace") for f in sorted(d.glob("*.md"))) if d.is_dir() else ""
        if clause.search(re.sub(r"\s+", " ", text)):
            both.append((year, chapter))
    assert both == []


def index_db() -> Path | None:
    import os

    db = Path(os.environ.get("AZLEX_DB") or ROOT / "dist" / "azlex.sqlite")
    if not db.exists():
        return None
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    cols = {r[1] for r in con.execute("PRAGMA table_info(acts)")}
    return db if "enactment_requirement" in cols else None


def test_get_act_itself_gives_the_caveat():
    # 48435d33 put a helper between the decorator and get_act, and get_act lost the caveat: the tool, called
    from azlex_tools import index

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, enactment_requirement)"
        " VALUES (202, '46th-legislature-1st-regular-session', 2003, 'act', '202', 'a', 'emergency', ?)",
        ("two-thirds of the members of each house (Ariz. Const. art. IX, sec. 22)",),
    )
    out = store.get_act(con, 2003, "202")
    assert "enactment_requirement" in [c["code"] for c in out["caveats"]]


def test_each_tool_the_decorator_names_is_the_one_wrapped():
    # the decorator wraps what follows it: a function put between it and a tool takes the wrapping silently
    for name in ("get_act", "get_section", "get_section_history", "diff_section"):
        fn = getattr(store, name)
        assert getattr(fn, "__wrapped__", None) is not None and fn.__wrapped__.__name__ == name, name
    assert not hasattr(store._act_id_ignores, "__wrapped__")
