"""A race read from a scanned canvass by OCR alone says candidates may be missing from it, not only that a figure may
be misread (2018 Primary, page 6: State Senator district 14 prints five candidates, the OCR kept two)."""

import json
import sqlite3

from azlex_mcp import store
from azlex_tools import index


def _db():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    rows = [
        ("2018 Primary", "State Senator", 14, "DEM", "Jaime Alvarez", 10491, "ocr"),
        ("2018 Primary", "State Senator", 14, "DEM", "Mendy Gomez", 4789, "ocr"),
        ("2018 Primary", "State Senator", 15, "REP", "Heather Carter", 24273, "vision-model-1+glm-ocr"),
    ]
    con.executemany(
        "INSERT INTO election_results (session_slug, year, election, election_year, office, district, party, candidate,"
        " votes, counties, read, checked) VALUES ('s', 0, ?, 2018, ?, ?, ?, ?, ?, ?, ?, 1)",
        [(e, o, d, p, c, v, json.dumps({"Pima": v}), r) for e, o, d, p, c, v, r in rows],
    )
    store._PARTS_CACHE.clear()
    return con


def _missing(got):
    return [c for c in got["caveats"] if c["text"].startswith("Candidates may be missing")]


def test_a_race_read_by_ocr_alone_says_candidates_may_be_missing_and_keeps_the_county_sentence():
    got = store.get_election_results(_db(), 2018, office="State Senator", district=14)
    [c] = _missing(got)
    assert c["code"] == "ocr_text" and "2018 Primary, State Senator, district 14." in c["text"]
    assert "who ran or who won" in c["text"]
    assert any("not which county each figure is under" in x["text"] for x in got["caveats"])


def test_a_race_two_readers_settled_carries_no_such_caveat():
    assert _missing(store.get_election_results(_db(), 2018, office="State Senator", district=15)) == []
    [c] = _missing(store.get_election_results(_db(), 2018, office="State Senator"))
    assert "district 14" in c["text"] and "district 15" not in c["text"]
