"""Every tool called as a client first calls it, with no arguments, on the synthetic index: it answers or says what it
needs, never with an exception. get_ballot_measures() raised AttributeError on an index that holds a page entry as a
bare number (a row of data/review/ballot_measures_added.tsv once held 1970's Proposition 102's pages so); the smoke
test's one call per tool (get_ballot_measures(year_or_slug=2024)) never reached that row."""

from __future__ import annotations

import asyncio
import json
import sqlite3

import pytest
from mcp.client.client import Client

from azlex_mcp import server, store
from azlex_tools import index


@pytest.fixture(scope="module")
def configured(synthetic_index):
    dbp, _ = synthetic_index
    server.configure(dbp)
    yield dbp
    server.configure(None)


def _call(name: str, args: dict):
    async def go():
        async with Client(server.mcp) as c:
            return await c.call_tool(name, args)

    res = asyncio.run(go())
    return res.is_error, getattr(res.content[0], "text", "") if res.content else ""


def test_every_tool_answers_its_defaults_without_an_exception(configured):
    tools = asyncio.run(server.mcp.list_tools())
    assert len(tools) > 30
    for t in tools:
        required = (t.input_schema or {}).get("required") or []
        is_error, text = _call(t.name, {})
        if required:  # says what it needs: a validation error, not a failure inside the tool
            assert not is_error or "validation" in text.lower() or "required" in text.lower(), (t.name, text[:300])
            continue
        assert not is_error, (t.name, text[:300])
        env = json.loads(text)
        assert sorted(env) == ["caveats", "coverage", "result"], t.name


def test_the_synthetic_index_cites_every_measures_pages_as_strings(configured):
    con = sqlite3.connect(f"file:{configured}?mode=ro", uri=True)
    bad = con.execute(
        "SELECT b.session_slug, b.number, j.value FROM ballot_measures b, json_each(b.pages) j WHERE j.type != 'text'"
    ).fetchall()
    assert not bad
    row = con.execute(
        "SELECT pages FROM ballot_measures WHERE session_slug = '30th-legislature-1st-regular-session' AND number = 102"
    ).fetchone()
    assert row and json.loads(row[0]) == ["session-laws/p1040", "session-laws/p1049", "session-laws/p1067"]


def test_a_page_that_is_not_a_page_reference_fails_the_build(tmp_path):
    head = "# note\nsession\tyear\tnumber\telection\tyes\tno\tkind\tsubject\tpages\tsource\n"
    row = "30th-legislature-1st-regular-session\t1971\t102\t1970\t211592\t120016\tk\ts\t{}\tsrc\n"
    con = sqlite3.connect(":memory:")
    con.execute(
        "CREATE TABLE ballot_measures (session_slug, year, number, election, yes, no, passed, description, pages,"
        " votes_source, subject, kind, kind_source)"
    )
    for pages in ("[1040, 1049, 1067]", '["p1040"]', '"session-laws/p1040"', "1040"):
        p = tmp_path / "m.tsv"
        p.write_text(head + row.format(pages), encoding="utf-8")
        with pytest.raises(ValueError, match="Proposition 102"):
            index._index_reviewed_measures(con, p)
    p.write_text(head + row.format('["session-laws/p1040", "session-laws/p1067"]'), encoding="utf-8")
    assert index._index_reviewed_measures(con, p) == 1


def test_a_page_citation_leaves_out_an_entry_that_is_not_a_string():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE volumes (session_slug, dir, node_id)")
    assert store._page_citations(con, "s", [1040, None, 1067]) == []
    assert store._page_citations(con, "s", None) == []


def test_a_page_folder_that_is_not_a_volume_of_the_rows_session_fails_the_build(tmp_path):
    head = "# note\nsession\tyear\tnumber\telection\tyes\tno\tkind\tsubject\tpages\tsource\n"
    row = "30th-legislature-1st-regular-session\t1971\t102\t1970\t211592\t120016\tk\ts\t{}\tsrc\n"
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO volumes (session_slug, dir, year) VALUES ('30th-legislature-1st-regular-session', 'session-laws', 1971)"
    )
    con.execute(
        "INSERT INTO volumes (session_slug, dir, year) VALUES ('29th-legislature-2nd-regular-session', 'session-laws-2', 1970)"
    )
    p = tmp_path / "m.tsv"
    p.write_text(head + row.format('["session-laws-2/p1040"]'), encoding="utf-8")  # another session's volume
    with pytest.raises(ValueError, match="not a volume of 30th-legislature-1st-regular-session"):
        index._index_reviewed_measures(con, p)
    p.write_text(head + row.format('["session-laws/p1040", "session-laws/p1067"]'), encoding="utf-8")
    assert index._index_reviewed_measures(con, p) == 1
    assert index._index_reviewed_measures(con, p) == 0  # the row is held now
