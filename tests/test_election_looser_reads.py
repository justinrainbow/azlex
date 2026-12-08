"""Election rows the canvass mend settled by a looser check than two readings laid out alike say so."""

import json
import sqlite3

from azlex_mcp import store
from azlex_tools import index

# 1986 General, Governor: Carolyn Warner's row as the index holds it (its read a "-loose" witness)
WARNER = {"Apache": 6936, "Cochise": 8368, "Coconino": 11492, "Gila": 5775, "Graham": 2381, "Greenlee": 1218,
          "La Paz": 1201, "Maricopa": 142540, "Mohave": 7969, "Navajo": 7527, "Pima": 72366, "Pinal": 11127,
          "Santa Cruz": 2349, "Yavapai": 10288, "Yuma": 7449}  # fmt: skip
# 1974 General, Governor: Raul H. Castro's row (a "-slip")
CASTRO = {"Apache": 4482, "Cochise": 8779, "Coconino": 9601, "Gila": 5056, "Graham": 2379, "Greenlee": 2262,
          "Maricopa": 139222, "Mohave": 4623, "Navajo": 6440, "Pima": 70919, "Pinal": 9405, "Santa Cruz": 2238,
          "Yavapai": 7148, "Yuma": 5821}  # fmt: skip


def _db():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    rows = [
        ("1986 General", 1986, "Governor", None, "Carolyn Warner", 298986, WARNER, "vision-model-1+deepseek-ocr-2-loose"),
        ("1986 General", 1986, "Governor", None, "Evan Mecham", 343913, {"Maricopa": 343913}, "vision-model-1+glm-ocr"),
        ("1974 General", 1974, "Governor", None, "Raul H. Castro", 278375, CASTRO, "vision-model-1+glm-ocr-slip"),
        ("1988 General", 1988, "State Senator", 4, "Bill Hardt", 10006, {"Apache": 2290, "Gila": 328},
         "vision-model-1+vision-model-2-slip-witnessed"),
        ("1994 Primary", 1994, "State Senator", 9, "Lola Alston", 10045, {"Pima": 10045},
         "vision-model-1+deepseek-ocr-2-free-halves-loose"),
        ("1994 Primary", 1994, "State Senator", 9, "Loren Tapahe", 900, {"Apache": 900}, "vision-model-1+glm-ocr-near"),
        ("1980 General", 1980, "State Senator", 6, "Getzwiller", 500, {"Cochise": 500}, "ocr"),
    ]  # fmt: skip
    con.executemany(
        "INSERT INTO election_results (session_slug, year, election, election_year, office, district, candidate,"
        " votes, counties, read, checked) VALUES ('s', 0, ?, ?, ?, ?, ?, ?, ?, ?, 1)",
        [(*r[:6], json.dumps(r[6]), r[7]) for r in rows],
    )
    store._PARTS_CACHE.clear()
    return con


def _looser(got):
    return [c for c in got["caveats"] if "looser check" in c["text"]]


def test_each_row_settled_by_a_looser_check_says_how_and_the_caveat_counts_them_by_kind():
    got = store.get_election_results(_db())
    rows = {r["candidate"]: r for r in got["result"]["candidates"]}
    assert "a digit" in rows["Raul H. Castro"]["read_note"] and "third reading" in rows["Bill Hardt"]["read_note"]
    assert "under the wrong county" in rows["Carolyn Warner"]["read_note"]
    # a one-county race: its one county's figure is the total, which two readings bear out, so no doubt to note
    for other in ("Lola Alston", "Evan Mecham", "Loren Tapahe", "Getzwiller"):  # one county, readings alike, near, OCR
        assert "read_note" not in rows[other]
    [c] = _looser(got)
    assert c["code"] == "ocr_text" and "`" not in c["text"]
    assert c["text"].startswith("3 of these candidates' rows were settled from a scanned canvass by a looser check")
    assert "2 are readings whose counties sum to their totals" in c["text"] and "(1 of them where both readings sum" in c["text"]
    assert "1 is one reading's table borne out by another reading's text" in c["text"]
    assert "Check the canvass scan before quoting a county's figure." in c["text"]
    parts = got["coverage"]["election_parts"]
    assert parts["1986 General"]["read_loosely"] == 1 and "read_loosely" not in parts["1994 Primary"]
    assert "read_loosely" not in parts["1980 General"]


def test_one_such_row_reads_in_the_singular_and_rows_without_any_gain_nothing():
    con = _db()
    [c] = _looser(store.get_election_results(con, year=1974))
    assert c["text"].startswith("1 of these candidates' rows was settled")
    assert "1 is a reading whose counties sum" in c["text"] and "another reading's text" not in c["text"]
    got = store.get_election_results(con, year=1980)
    assert not _looser(got) and "read_note" not in got["result"]["candidates"][0]
