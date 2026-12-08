"""get_floor_votes(by_party=True, compact=True) on real roll calls: four of the 2024 Senate's that T.J. Shope voted on
(with his caucus, against it, an 8-8 caucus split, one he missed) and a 1999 bill-status roll call that names no one
(tests/fixtures/floor_votes_by_party.json, taken from the built index)."""

import json
import sqlite3
from pathlib import Path

import pytest

from azlex_mcp import store
from azlex_tools.index import SCHEMA

FIXTURE = Path(__file__).parent / "fixtures" / "floor_votes_by_party.json"
SLUG = "56th-legislature-2nd-regular-session"


@pytest.fixture
def con():
    data = json.loads(FIXTURE.read_text())
    c = sqlite3.connect(":memory:")
    c.executescript(SCHEMA)
    for table in ("sessions", "members", "floor_votes", "floor_vote_members"):
        for r in data[table]:
            c.execute(f"INSERT INTO {table} ({', '.join(r)}) VALUES ({', '.join('?' * len(r))})", list(r.values()))
    c.row_factory = sqlite3.Row
    return c


def test_the_defaults_carry_no_party_fields(con):
    got = store.get_floor_votes(con, SLUG, name="Shope")
    assert "with_party" not in got["result"]["counts"]
    assert all("by_party" not in v and "with_party" not in v for v in got["result"]["floor_votes"])
    assert any("title" in v for v in got["result"]["floor_votes"])  # compact is off: titles kept


def test_each_named_vote_has_its_tallies_by_party(con):
    got = store.get_floor_votes(con, SLUG, by_party=True)["result"]["floor_votes"]
    for v in got:
        blocks = v["by_party"]
        assert set(blocks) <= {"DEM", "REP", "unknown"}
        assert sum(b["yes"] for b in blocks.values()) == v["yes"]
        assert sum(b["no"] for b in blocks.values()) == v["no"]
    tie = next(v for v in got if v["by_party"]["REP"]["yes"] == v["by_party"]["REP"]["no"])
    assert tie["by_party"]["REP"]["yes"] == 8


def test_a_members_votes_with_and_against_the_caucus(con):
    got = store.get_floor_votes(con, SLUG, name="Shope", by_party=True, compact=True)
    res = got["result"]
    assert res["total"] == 4
    assert res["counts"]["with_party"] == {"with": 1, "against": 1, "ties": 1, "party_unknown": 0}
    assert sorted(str(v["with_party"]) for v in res["floor_votes"]) == ["False", "None", "None", "True"]
    assert all("title" not in v and "context" not in v for v in res["floor_votes"])
    assert any(c["code"] == "inferred_link" and "even split is a tie" in c["text"] for c in got["caveats"])


def test_a_vote_naming_no_one_gets_no_party_block_and_a_caveat(con):
    got = store.get_floor_votes(con, 1999, by_party=True)
    (v,) = got["result"]["floor_votes"]
    assert "by_party" not in v
    assert any(c["code"] == "parser_recall" and "name no members" in c["text"] for c in got["caveats"])


def test_an_unlinked_name_counts_as_unknown(con):
    vote_id = json.loads(FIXTURE.read_text())["picked"]["with"]
    con.execute("UPDATE floor_vote_members SET member_id = NULL WHERE rowid = (SELECT MIN(rowid) FROM floor_vote_members"
                " WHERE vote_id = ? AND vote = 'yes')", (vote_id,))  # fmt: skip
    blocks, _ = store._party_blocks(con, [vote_id], [])
    assert blocks[vote_id]["unknown"] == {"yes": 1, "no": 0, "not_voting": 0}
    assert list(blocks[vote_id])[-1] == "unknown"
