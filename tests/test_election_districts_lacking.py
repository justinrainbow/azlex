"""A district race of a general or a primary the index holds no candidates for is named as lacking, where a query asks
for it and in the coverage, which says what its ``complete`` covers (1994 General: House districts 2, 3, 5 and 6, which
the canvass prints and the readings of its scan did not settle)."""

import json
import sqlite3

from azlex_mcp import store
from azlex_tools import index


def _db():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    rows = [("1994 General", "U.S. Representative in Congress", d, f"Candidate {d}") for d in (1, 4)]
    rows += [("1994 General", o, d, f"{o[6:9]} {d}") for o in ("State Senator", "State Representative") for d in range(1, 31)]
    rows += [("1994 Primary", "U.S. Representative in Congress", d, f"Primary {d}") for d in range(1, 7)]
    rows += [
        ("1994 Primary", o, d, f"P{o[6:9]} {d}")
        for o in ("State Senator", "State Representative")
        for d in range(1, 31)
        if (o, d) != ("State Senator", 9)
    ]
    rows += [("1994 General", "Governor", None, "Fife Symington"), ("1993 Special General", "U.S. Representative in Congress", 2, "X")]  # fmt: skip
    con.executemany(
        "INSERT INTO election_results (session_slug, year, election, election_year, office, district, candidate,"
        " votes, counties, read, checked) VALUES ('s', 0, ?, ?, ?, ?, ?, 1, ?, 'ocr', 1)",
        [(e, int(e[:4]), o, d, c, json.dumps({"Maricopa": 1})) for e, o, d, c in rows],
    )
    store._PARTS_CACHE.clear()
    store._LACKING_CACHE.clear()
    return con


def _lacking(got):
    return [c for c in got["caveats"] if "holds no candidates for these district races" in c["text"]]


def test_a_query_for_a_lacking_house_district_names_it_rather_than_only_not_found():
    got = store.get_election_results(
        _db(), 1994, office="U.S. Representative", district=5, election="1994 General", election_exact=True
    )
    assert got["result"] is None
    [c] = _lacking(got)
    assert c["code"] == "parser_recall"
    assert (
        "1994 General, U.S. Representative in Congress, district 5." in c["text"] and "not a race that was not run" in c["text"]
    )


def test_rows_found_still_name_the_districts_of_the_query_the_index_lacks():
    got = store.get_election_results(_db(), 1994, office="Representative in Congress", election="general")
    assert {r["candidate"] for r in got["result"]["candidates"]} == {"Candidate 1", "Candidate 4"}
    [c] = _lacking(got)
    for d in (2, 3, 5, 6):
        assert f"1994 General, U.S. Representative in Congress, district {d}" in c["text"]
    assert "district 1" not in c["text"] and "district 4" not in c["text"] and "Primary" not in c["text"]


def test_a_lacking_legislative_district_is_named_and_a_held_race_or_a_candidate_query_is_not_flagged():
    con = _db()
    [c] = _lacking(store.get_election_results(con, 1994, office="State Senator", district=9))
    assert "1994 Primary, State Senator, district 9" in c["text"]
    assert _lacking(store.get_election_results(con, 1994, office="Governor")) == []
    assert _lacking(store.get_election_results(con, 1994, office="U.S. Representative", election="primary")) == []
    assert _lacking(store.get_election_results(con, candidate="Candidate")) == []  # a candidate's races only
    assert _lacking(store.get_election_results(con, 1993)) == []  # a special fills one seat


def test_coverage_says_what_complete_covers_and_lists_the_district_races_lacking():
    parts = store.get_election_results(_db(), 1994, office="Governor")["coverage"]["election_parts"]
    general, primary = parts["1994 General"], parts["1994 Primary"]
    assert general["complete"] is True and "not the U.S. House races" in general["complete_covers"]
    assert general["districts_lacking"] == [f"U.S. Representative in Congress, district {d}" for d in (2, 3, 5, 6)]
    assert primary["complete"] is False and primary["districts_lacking"] == ["State Senator, district 9"]
    assert "complete_covers" not in parts["1993 Special General"] and "districts_lacking" not in parts["1993 Special General"]
