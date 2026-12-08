"""get_appropriations: by_year keeps to fiscal_year; an agency printed under its folded name in some years is one agency."""

import sqlite3

from azlex_mcp import store

COLS = ("carry_in", "general", "capital", "supplemental", "net", "expended", "lapsed", "carry_out")


def _con():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute(
        "CREATE TABLE appropriations (id INTEGER PRIMARY KEY, fiscal_year INTEGER, agency TEXT, division TEXT,"
        " agency_code TEXT, agency_key TEXT, name TEXT, code TEXT, " + ", ".join(f"{c} INTEGER" for c in COLS) + ")"
    )
    con.execute(
        "CREATE TABLE executive_budget (fiscal_year INTEGER, book_year INTEGER, thousands REAL, page INTEGER,"
        " source_url TEXT, kind TEXT, name TEXT, table_name TEXT, agency_key TEXT)"
    )
    rows = [
        (2003, "WATER RESOURCES", None, "name:WATER RESOURCES", 9000000),
        (2021, "DEPARTMENT OF WATER RESOURCES", "WCA", "WCA", 16000000),
        (2022, "DEPARTMENT OF WATER RESOURCES", "WCA", "WCA", 19000000),
    ]
    for fy, agency, code, key, spent in rows:
        con.execute(
            "INSERT INTO appropriations (fiscal_year, agency, agency_code, agency_key, name, net, expended)"
            " VALUES (?,?,?,?,?,?,?)",
            (fy, agency, code, key, "OPERATING", spent, spent),
        )
    for fy in (2021, 2022):
        con.execute(
            "INSERT INTO executive_budget VALUES (?,?,?,?,?,?,?,?,?)",
            (fy, fy + 2, 100.0 * fy, 1, None, "actual", "Agency Total - Appropriated Funds", "BY PROGRAM", "WCA"),
        )
    return con


def test_by_year_honours_fiscal_year():
    got = store.get_appropriations(_con(), agency_key="WCA", by_year=True, fiscal_year=2021)
    assert [y["fiscal_year"] for y in got["result"]] == [2021]
    assert got["result"][0]["executive_budget_actual"]["thousands"] == 202100.0


def test_an_agency_key_takes_the_years_printed_under_its_name():
    got = store.get_appropriations(_con(), agency_key="WCA", by_year=True)
    assert [y["fiscal_year"] for y in got["result"]] == [2003, 2021, 2022]
    assert got["coverage"]["printed_under_another_key"] == {"WCA": ["name:WATER RESOURCES"]}
    assert not [c for c in got["caveats"] if c["code"] == "ambiguous"]
