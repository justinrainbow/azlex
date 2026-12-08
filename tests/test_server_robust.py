"""The server with a bad index or bad arguments: a clear message, never a traceback or a silent empty answer."""

import sqlite3

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from azlex_mcp import server, store


@pytest.fixture(autouse=True)
def _reset():
    yield
    server.configure(None)


def test_a_file_that_is_not_an_index_is_a_tool_error(tmp_path):
    bad = tmp_path / "azlex.sqlite"
    bad.write_bytes(b"not a database at all" * 100)
    server.configure(bad)
    with pytest.raises(ToolError, match="can't read the index"):
        server._con()


def test_a_sqlite_file_without_the_index_tables_is_a_tool_error(tmp_path):
    other = tmp_path / "other.sqlite"
    sqlite3.connect(other).execute("CREATE TABLE notes (x)").connection.commit()
    server.configure(other)
    with pytest.raises(ToolError, match="not an azlex index"):
        server._con()


def test_main_reports_an_unreadable_index_without_a_traceback(tmp_path, capsys):
    bad = tmp_path / "azlex.sqlite"
    bad.write_bytes(b"x" * 4096)
    assert server.main(["--db", str(bad)]) == 1
    assert "can't read the index" in capsys.readouterr().err


def test_an_unknown_search_kind_is_said(synthetic_index):
    con = store.open_db(synthetic_index[0])
    r = store.search(con, "tax", kind="bogus")
    assert r["result"] is None
    assert r["caveats"][0]["code"] == "not_found" and "sections" in r["caveats"][0]["text"]


def test_an_unknown_floor_vote_order_is_said(synthetic_index):
    con = store.open_db(synthetic_index[0])
    r = store.get_floor_votes(con, 2019, order="sideways")
    assert r["result"] is None and r["caveats"][0]["code"] == "not_found"


def test_the_server_names_its_version():
    from importlib.metadata import version

    assert server.mcp.version == version("azlex-mcp")
