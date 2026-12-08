"""Executive Budget: a book printing an agency's pages twice is held once; a table whose lines miss its total says so."""

import sqlite3

from azlex_mcp import store
from azlex_tools.index import drop_reprinted_pages


def _con():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute(
        "CREATE TABLE executive_budget (id INTEGER PRIMARY KEY, book_year INTEGER NOT NULL, agency TEXT, agency_key TEXT,"
        " table_name TEXT, name TEXT NOT NULL, fiscal_year INTEGER, kind TEXT, label TEXT NOT NULL, thousands REAL,"
        " page INTEGER, source_url TEXT, wayback_url TEXT)"
    )
    con.execute("CREATE TABLE meta (key TEXT, value TEXT)")
    return con


def _add(con, page, name, value, table="BY PROGRAM", book=2020, label="FY 2018 Actual"):
    con.execute(
        "INSERT INTO executive_budget (book_year, agency, agency_key, table_name, name, fiscal_year, kind, label,"
        " thousands, page) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (book, "Department of Water Resources", "WCA", table, name, 2018, "actual", label, value, page),
    )


def test_a_reprinted_page_is_dropped_and_counted():
    con = _con()
    for page in (379, 383):  # the FY2021 book prints pp 379-382 again as 383-385
        _add(con, page, "Administration", 1.0)
        _add(con, page, "Dam Safety", 2.0)
        _add(con, page, "Agency Total - Appropriated Funds", 3.0)
    _add(con, 384, "Administration", 1.0)  # a page sharing one row with an earlier one is kept
    _add(con, 384, "Water Planning", 9.0)
    _add(con, 384, "Adjudication Support", 4.0)
    got = drop_reprinted_pages(con)
    assert got == [{"book": 2020, "agency": "Department of Water Resources", "pages": [383], "rows": 3}]
    assert con.execute("SELECT COUNT(*) FROM executive_budget").fetchone()[0] == 6


def test_lines_short_of_the_agency_total_are_said_with_both_figures():
    con = _con()
    _add(con, 373, "Administration", 10169.5)  # "Agency Support" and "Dam Safety" wrapped and lost
    _add(con, 373, "Agency Total - Appropriated Funds", 15794.7)
    _add(con, 374, "General Fund", 15794.7, table="BY APPROPRIATED FUND")
    _add(con, 374, "Agency Total - Appropriated Funds", 15794.7, table="BY APPROPRIATED FUND")
    got = store.get_executive_budget(con, agency_key="WCA", fiscal_year=2018)
    said = [c for c in got["caveats"] if "do not add up" in c["text"]]
    assert len(said) == 1
    assert "the lines read add to 10,169.5; the book's total for the agency is 15,794.7" in said[0]["text"]
    assert [t["table"] for t in said[0]["not_adding_up"]] == ["BY PROGRAM"]
    assert {e["name"] for e in got["result"]} >= {"Agency Total - Appropriated Funds"}  # the total row stays as printed


def test_rounding_of_each_line_is_not_a_miss():
    con = _con()
    for v in (0.1, 0.1, 0.1, 0.1):
        _add(con, 1, "Line", v)
    _add(con, 1, "Agency Total - Appropriated Funds", 0.5)
    got = store.get_executive_budget(con, agency_key="WCA", fiscal_year=2018)
    assert not [c for c in got["caveats"] if "do not add up" in c["text"]]
