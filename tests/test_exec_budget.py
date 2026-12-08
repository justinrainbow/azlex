from pathlib import Path

from azlex_tools.finance import exec_budget as eb

PAGE = """FY 2026 Executive Budget                                    21                                 Department of Administration
All dollar amounts are expressed in thousands.
State Appropriations
                                                                                                               FY 2026
                                                         FY 2024            FY 2025          FY 2026          Executive
 BY PROGRAM                                               Actual          Appropriation     Net Change         Budget
 Administration                                              5,368.1             5,666.5          4,711.9          10,378.4
 General Services Division                                  20,551.4            26,760.4         (1,000.0)         25,760.4
 Agency Total - Appropriated Funds                          25,919.5            32,426.9          3,711.9          36,138.8

                                                                                                               FY 2026
                                                         FY 2024            FY 2025          FY 2026          Executive
 BY APPROPRIATED FUND                                     Actual          Appropriation     Net Change         Budget
 General Fund                                               25,919.5            32,426.9          3,711.9          36,138.8
 Agency Total - Appropriated Funds                          25,919.5            32,426.9          3,711.9          36,138.8
"""


def test_an_agency_s_tables_read_with_their_printed_columns(monkeypatch):
    monkeypatch.setattr(eb.afr, "pages", lambda pdf: [PAGE])
    rows = eb.read(Path("x.pdf"))
    assert [(r["agency"], r["table"], r["name"]) for r in rows][:2] == [
        ("Department of Administration", "BY PROGRAM", "Administration"),
        ("Department of Administration", "BY PROGRAM", "General Services Division"),
    ]
    assert rows[1]["values"] == {"FY 2024 Actual": 20551.4, "FY 2025 Appropriation": 26760.4,
                                 "FY 2026 Net Change": -1000.0, "FY 2026 Executive Budget": 25760.4}  # fmt: skip
    assert eb.checks(rows) == []
    fund = [r for r in rows if r["table"] == "BY APPROPRIATED FUND"]
    assert fund[0]["name"] == "General Fund" and fund[0]["values"]["FY 2024 Actual"] == 25919.5


def test_a_column_label_gives_its_year_and_kind():
    assert eb.kind_of("FY 2024 Actual") == (2024, "actual")
    assert eb.kind_of("FY 2025 Appropriation") == (2025, "appropriation")
    assert eb.kind_of("FY 2023 Exp. Plan") == (2023, "expenditure_plan")
    assert eb.kind_of("FY 2026 Executive Budget") == (2026, "recommendation")
    assert eb.kind_of("FY 2017 Exec. Rec.") == (2017, "recommendation")
    assert eb.kind_of("FY 2026 Net Change") == (2026, "change")
    assert eb.kind_of("Actual") == (None, None)


def test_get_executive_budget_takes_each_kind_from_the_book_that_printed_it():
    import sqlite3

    from azlex_mcp import store
    from azlex_tools import index

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute(next(x for x in index.SCHEMA.split(";") if "CREATE TABLE executive_budget" in x))
    for book, kind, label, v in ((2024, "recommendation", "FY 2024 Exec. Bud.", 10.0),
                                 (2025, "appropriation", "FY 2024 Appropriation", 9.0),
                                 (2026, "actual", "FY 2024 Actual", 8.5)):  # fmt: skip
        con.execute("INSERT INTO executive_budget (book_year, agency, table_name, name, fiscal_year, kind, label,"
                    " thousands, page) VALUES (?, 'Department of X', 'BY PROGRAM', 'Admin', 2024, ?, ?, ?, 1)",
                    (book, kind, label, v))  # fmt: skip
    r = store.get_executive_budget(con, agency="X", fiscal_year=2024)
    (e,) = r["result"]
    assert e["thousands"] == {"recommendation": 10.0, "appropriation": 9.0, "actual": 8.5}
    assert e["from"]["actual"]["book"] == 2026
    assert "budgetary_basis" in [c["code"] for c in r["caveats"]]  # every AFR year is held now: no missing_years


def test_get_executive_budget_names_the_lines_read_run_together_and_left_out():
    import json
    import sqlite3

    from azlex_mcp import store
    from azlex_tools import index

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute(next(x for x in index.SCHEMA.split(";") if "CREATE TABLE executive_budget" in x))
    con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    con.execute("INSERT INTO executive_budget (book_year, agency, agency_key, table_name, name, fiscal_year, kind, label,"
                " thousands, page) VALUES (2012, 'Department of X', 'DXA', 'BY PROGRAM', 'Admin', 2012, 'recommendation',"
                " 'FY 2012 Exec. Rec.', 10.0, 77)")  # fmt: skip
    gone = {"book": 2012, "agency_key": "DXA", "page": 77, "name": "SLI Clawback 1,604.0 1,766.3 Child Support 37,520.6"}
    other = {**gone, "agency_key": "DYA"}  # another agency's: not this one's caveat
    built = {"figures": 1, "two lines read as one, left out": 2, "left_out": [gone, other]}
    con.execute("INSERT INTO meta VALUES ('executive_budget', ?)", (json.dumps(built),))
    (c,) = [c for c in store.get_executive_budget(con, agency_key="DXA")["caveats"] if c.get("left_out")]
    assert c["left_out"] == [gone] and c["text"].startswith("1 line of these books' tables was read run together")
    assert 'FY2012 book p. 77: "SLI Clawback 1,604.0' in c["text"]
    # a refresh since the build: its stats are the ones that hold
    con.execute("INSERT INTO meta VALUES ('refreshed', ?)",
                (json.dumps([{"parts": ["executive_budget"], "stats": {"executive_budget": {"left_out": []}}}]),))  # fmt: skip
    assert not [c for c in store.get_executive_budget(con, agency_key="DXA")["caveats"] if c.get("left_out")]


def test_figures_printed_one_space_apart_are_cells_each():
    cells = [c[2] for c in eb._cells("        Agency Total - Appropriated Funds 1,061,386.1 1,121,678.0      29,546.6")]
    assert cells == ["Agency Total - Appropriated Funds", "1,061,386.1", "1,121,678.0", "29,546.6"]
    assert [c[2] for c in eb._cells("                FY 2017       FY 2018")] == ["FY 2017", "FY 2018"]


def test_a_table_runs_on_over_a_page_break_for_its_agency_total(monkeypatch):
    first = (
        PAGE.rsplit("\n Agency Total", 1)[0]
        + "\nAgency Operating Detail                              Department of Administration   89\n"
    )
    second = " Agency Total - Appropriated Funds                          25,919.5            32,426.9          3,711.9          36,138.8\n\nFOR MORE DETAIL SEE THE STATE FUNDS BOOK\n 1,000.0   2,000.0\n"
    monkeypatch.setattr(eb.afr, "pages", lambda pdf: [first, second])
    rows = eb.read(Path("x.pdf"))
    fund = [r for r in rows if r["table"] == "BY APPROPRIATED FUND"]
    assert [r["name"] for r in fund] == ["General Fund", "Agency Total - Appropriated Funds"]
    assert fund[-1]["page"] == 2


def test_an_apostrophe_in_any_form_gives_one_key():
    from azlex_tools.finance import appropriations as ap

    keys = {ap.agency_key(n, None, {}) for n in ("Governor’s Office X", "Governorʹs Office X", "Governor's Office X")}
    assert keys == {"name:GOVERNORS OFFICE X"}


def test_a_word_matching_several_agencies_says_so_and_agency_key_picks_one():
    import sqlite3

    from azlex_mcp import store
    from azlex_tools import index

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute(next(x for x in index.SCHEMA.split(";") if "CREATE TABLE executive_budget" in x))
    for agency, key in (("Department of Education", "EDA"), ("Board of Education", "EBA")):
        con.execute("INSERT INTO executive_budget (book_year, agency, agency_key, table_name, name, fiscal_year, kind,"
                    " label, thousands, page) VALUES (2026, ?, ?, 'BY PROGRAM', 'Admin', 2024, 'actual', 'FY 2024 Actual', 1, 1)",
                    (agency, key))  # fmt: skip
    r = store.get_executive_budget(con, agency="Education", fiscal_year=2024)
    (amb,) = [c for c in r["caveats"] if c["code"] == "ambiguous"]
    assert amb["agency_keys"] == ["EBA", "EDA"]
    r = store.get_executive_budget(con, agency_key="EDA", fiscal_year=2024)
    assert [e["agency"] for e in r["result"]] == ["Department of Education"]


def _read_page(monkeypatch, lines):
    from azlex_tools.finance import afr, exec_budget

    monkeypatch.setattr(afr, "pages", lambda pdf: ["\n".join(lines)])
    return exec_budget.read(Path("book.pdf"))


def test_two_tables_on_one_line_read_as_two_rows(monkeypatch):
    # FY2009 p. 33: the program table and the special line items printed side by side
    rows = _read_page(monkeypatch, [
        "                             FY 2007      FY 2008       FY 2008      FY 2009",
        "Program/Cost Center            Actual       Approp.     Exec. Rec.    Exec. Rec.",
        "Administration                 60,529.0     62,270.2      59,444.7     61,756.4    SLI Acute Care Part D          1,538.3      1,029.7      1,029.7      2,802.6",
    ])  # fmt: skip
    got = {r["name"]: list(r["values"].values()) for r in rows}
    assert got["Administration"] == [60529.0, 62270.2, 59444.7, 61756.4]
    assert got["SLI Acute Care Part D"] == [1538.3, 1029.7, 1029.7, 2802.6]


def test_a_measure_printed_beside_a_money_row_is_not_money(monkeypatch):
    # FY2008 p. 23 and FY2010 p. 13: clean rows stay as they are; counts printed beside them never become money
    rows = _read_page(monkeypatch, [
        "                               FY 2006     FY 2007      FY 2008       FY 2009",
        "Program/Cost Center             Actual      Approp.     Exec Rec      Exec Rec    Number of complaints and violations           377        400           400        400",
        "Personal Services                  501.5       583.0         618.0        618.0",
        "Travel - In State                  112.4       131.0         128.0        128.0    Number of abandoned mine openings     2     1     1     1",
    ])  # fmt: skip
    got = {r["name"]: list(r["values"].values()) for r in rows}
    assert got == {"Personal Services": [501.5, 583.0, 618.0, 618.0], "Travel - In State": [112.4, 131.0, 128.0, 128.0]}
