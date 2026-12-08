"""Election rows put right after the known-facts audit of 2026-12-02, from the real canvass lines."""

import sqlite3

from azlex_mcp import store
from azlex_tools import index
from azlex_tools.elections import canvass_results as cr

# the 1986 general canvass, page 2 (data/azmemory/vlm/files__hist__canvass1986ge/p0002.claude-fresh.md), its first rows
_HEAD_1986 = (
    "|  | APACHE | COCHISE | COCONINO | GILA | GRAHAM | GREENLEE | LA PAZ | MARICOPA | MOHAVE | NAVAJO | PIMA | PINAL "
    "| SANTA CRUZ | YAVAPAI | YUMA | TOTAL |"
)
_ROWS_1986 = [
    "| GOVERNOR |",
    "| (D) Carolyn Warner | 6,936 | 8,368 | 11,492 | 5,775 | 2,381 | 1,218 | 1,201 | 142,540 | 7,969 | 7,527 | 72,366 "
    "| 11,127 | 2,349 | 10,288 | 7,449 | 298,986 |",
    "| (R) Evan Mecham | 2,965 | 8,484 | 6,647 | 4,779 | 3,257 | 991 | 1,352 | 213,049 | 9,333 | 6,250 | 56,598 | 8,244 "
    "| 1,490 | 15,000 | 5,474 | 343,913 |",
    "| SECRETARY OF STATE |",
    "| (D) Rose Mofford | 7,546 | 17,695 | 19,021 | 11,715 | 5,687 | 2,590 | 2,850 | 380,696 | 16,041 | 13,171 "
    "| 133,960 | 19,465 | 4,113 | 23,314 | 13,188 | 671,052 |",
]


def test_an_unopposed_statewide_race_is_kept():
    text = "\n".join([_HEAD_1986, *_ROWS_1986])
    readings = {"claude-fresh": cr.reading_rows(text), "glm-ocr-loose": cr.loose_rows(text)}
    out, _ = cr.mend([], readings, 2)
    assert {r["name"] for r in out} == {"Carolyn Warner", "Evan Mecham", "Rose Mofford"}  # Mofford ran unopposed


def test_mine_inspector_without_state():
    assert cr.office_of("MINE INSPECTOR") == ("State Mine Inspector", None)  # 1982's heading
    assert cr.office_of("STATE MINE INSPECTOR") == ("State Mine Inspector", None)


def test_a_race_the_index_lacks_is_named_where_a_query_finds_none():
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    index.index_race_gaps(con)
    con.execute(
        "INSERT INTO election_results (session_slug, year, election, election_year, office, candidate, votes)"
        " VALUES ('s', 1991, '1990 General', 1990, 'Governor', 'Fife Symington', 1)"
    )
    got = store.get_election_results(con, year=1990, office="Treasurer")
    assert got["result"] is None
    assert "Tony West" in got["caveats"][0]["text"]
    got = store.get_election_results(con, year=1990, office="Senator")
    assert "Tony West" not in got["caveats"][0]["text"]


def test_1974_treasurer_names_the_candidate_left_out_beside_the_one_entered():
    # two readings agree on Bart Fleming's row since 2026-12-07, not on Herbert J. Vogt's: the race has a row, so a
    # note for races with none would never show, and "Fleming" alone would read as an unopposed race
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    index.index_race_gaps(con)
    con.execute(
        "INSERT INTO election_results (session_slug, year, election, election_year, office, party, candidate, votes,"
        " winner, status) VALUES ('s', 1975, '1974 General', 1974, 'State Treasurer', 'REP', 'Bart Fleming', 262126,"
        " 1, 'official')"
    )
    got = store.get_election_results(con, year=1974, office="Treasurer")
    assert [r["candidate"] for r in got["result"]["candidates"]] == ["Bart Fleming"]
    [note] = [c["text"] for c in got["caveats"] if "Vogt" in c["text"]]
    assert note.startswith("1974 General, State Treasurer: the canvass also prints the Democratic candidate")
    assert not con.execute("SELECT 1 FROM election_race_gaps WHERE election = '1974 General'").fetchone()
