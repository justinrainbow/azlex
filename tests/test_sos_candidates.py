from azlex_tools.elections import sos_candidates as sc

CSV = (
    '"SOS_OFFICEID","OFFICENAME","PARTYID","PARTYNAME","CANDIDATETYPE","CANDIDATESTATUS","CANDIDATEID","LASTNAME",'
    '"FIRSTNAME","SUFFIX","NICKNAME","MAILING_ADDRESS1","PHONE","DATEFILED"\n'
    '"1000","U.S. Senator","2","Democratic","Nomination","Active","123","GLASSMAN","RODNEY","","","4656 East Avenida",'
    '"8889974429","05/20/2010"\n'
)
PAGE = """<table><tr><td>State Senator - District No. 10</td></tr><tr><td>Green</td></tr><tr><td></td></tr>
<tr><td>CAMPBELL, CHRISTOPHER<br>3305 West Sandra Terrace<br>Phoenix, AZ 85053</td></tr>
<tr><td>Telephone: (623)332-0525<br>Filerid:<br>201000690<br>Withdrawn<br>(Date:9/10/2010)</td></tr></table>"""


def test_the_csv_keeps_who_ran_for_what_and_never_the_address_or_phone(tmp_path):
    (tmp_path / "candidates.csv").write_text(CSV)
    (row,) = sc.from_csv(tmp_path / "candidates.csv")
    assert (row["office"], row["party"], row["name"], row["kind"], row["status"], row["filed"]) == (
        "U.S. Senator", "Democratic", "Rodney Glassman", "nomination", "active", "05/20/2010")  # fmt: skip
    assert "Avenida" not in str(row) and "8889974429" not in str(row)


def test_a_withdrawn_page_gives_the_office_party_name_and_date(tmp_path):
    (tmp_path / "w.htm").write_text(PAGE)
    (row,) = sc.from_page(tmp_path / "w.htm", "withdrawn")
    assert (row["office"], row["party"], row["name"], row["status"], row["status_date"]) == (
        "State Senator - District No. 10", "Green", "Christopher Campbell", "withdrawn", "9/10/2010")  # fmt: skip
    assert "Sandra" not in str(row)


def _cell(text):
    return f"<table><tr><td><b><i>{text}</i></b></td></tr></table>\n"


def test_a_second_party_cell_under_one_office_switches_the_party(tmp_path):
    # 1998 primary write-ins: the LD3 House cell opens with Democratic, then Republican above four more names
    page = (_cell("State Representative - District No. 3") + _cell("Democratic") + "<b>BEGAY, GILENE</b><br>\n"
            + "<b>TAYLOR, CYNDY WHITE</b><br>\n" + _cell("Republican") + "<b>ETCITTY, RON</b><br>\n"
            + "<b>SLAVENS, DEAN</b><br>\n" + _cell("State Senator - District No. 6") + "<b>LAW, JIM</b><br>\n")  # fmt: skip
    (tmp_path / "w.htm").write_text(page)
    rows = sc.from_page(tmp_path / "w.htm", "write-in")
    assert [(r["office"][-2:], r["party"], r["name"]) for r in rows] == [
        (" 3", "Democratic", "Gilene Begay"), (" 3", "Democratic", "Cyndy White Taylor"),
        (" 3", "Republican", "Ron Etcitty"), (" 3", "Republican", "Dean Slavens"),
        (" 6", None, "Jim Law"),
    ]  # fmt: skip


def test_a_bare_justice_cell_is_the_party_not_an_office(tmp_path):
    # 2012 general write-ins: the Justice Party's ticket under the presidential electors' cell
    page = (_cell("Presidential Elector") + _cell("Constitution") + "<b>GOODE, VIRGIL</b><br>\n" + _cell("Justice")
            + "<b>ANDERSON, ROSS C. \"ROCKY\"</b><br>\n" + _cell("None") + "<b>REED, JILL</b><br>\n")  # fmt: skip
    (tmp_path / "w.htm").write_text(page)
    rows = sc.from_page(tmp_path / "w.htm", "write-in")
    assert [(r["office"], r["party"]) for r in rows] == [
        ("Presidential Elector", "Constitution"),
        ("Presidential Elector", "Justice"),
        ("Presidential Elector", None),
    ]


def test_an_azsos_list_s_rows_and_sections(tmp_path, monkeypatch):
    import subprocess

    text = """            2024 Write-In and Withdrawn Candidates
                     WRITE-IN CANDIDATES
Candidate Name                  Contest                                            Party
Ayyadurai                       Presidential Electors                              IND
Shauna Wood Dempsey             State Senator - District No. 28                    DEM
                     WITHDRAWN CANDIDATES
Candidate Name                  Contest                                            Party
Ajluni, Christopher             U.S. Representative - District No. 1               Arizona Independent Party
"""
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=text))
    rows = sc.from_azsos(tmp_path / "x.pdf", "nomination")
    assert [(r["name"], r["kind"], r["party"]) for r in rows] == [
        ("Shauna Wood Dempsey", "write-in", "Democratic"),
        ("Christopher Ajluni", "withdrawn", "Arizona Independent Party"),
    ]


def test_the_arizona_vote_table(tmp_path):
    p = tmp_path / "t.tsv"
    p.write_text("election_id\ttitle\tdate\ttab\toffice\tname\tparty\twrite_in\twithdrawn\n"
                 "3\t2018 Primary Election\tTuesday, August 28, 2018\t1\tU.S. Senator (REP)\tMCSALLY, MARTHA\tREP\t0\t0\n"
                 "33\t2022 General Election\tTuesday, November 08, 2022\t1\tU.S. Senator\tMCLEAN, TY, JR.\tDEM\t1\t0\n")  # fmt: skip
    a, b = sc.from_arizona_vote(p)
    assert (a["year"], a["election"], a["office"], a["name"], a["party"], a["kind"]) == (
        2018, "primary", "U.S. Senator", "Martha McSally", "Republican", "nomination")  # fmt: skip
    assert (b["name"], b["kind"], b["source_url"]) == (
        "Ty McLean Jr.",
        "write-in",
        "https://apps.arizona.vote/electioninfo/election/33",
    )


def test_get_candidate_filings_by_race():
    import sqlite3

    from azlex_mcp import store
    from azlex_tools import index

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    for stmt in index.SCHEMA.split(";"):
        if "CREATE TABLE candidate_filings" in stmt or "CREATE TABLE persons" in stmt:
            con.execute(stmt)
    for d, name in ((5, "Christine Marsh"), (6, "Someone Else")):
        con.execute("INSERT INTO candidate_filings (year, election, office, district, party, candidate, kind)"
                    " VALUES (2026, 'primary', 'State Senator', ?, 'Democratic', ?, 'nomination')", (d, name))  # fmt: skip
    r = store.get_candidate_filings(con, year=2026, office="Senator", district=5)
    assert [x["candidate"] for x in r["result"]] == ["Christine Marsh"] and r["coverage"]["matched"] == 1


def test_doubled_quotes_around_a_nickname_are_not_part_of_the_name():
    # 2002 general candidates.csv: "TALBOW","L.D.","",""DENNY"" reads as nickname 'DENNY""'
    assert sc.display("TALBOW", "L.D.", "", 'DENNY""') == 'L.D. "Denny" Talbow'
    # 2012 general write-in page: "ANDERSON, ROSS C. ROCKY\"\""
    assert sc.display("ANDERSON", 'ROSS C. ROCKY""') == "Ross C. Rocky Anderson"
    assert sc.display("GLASSMAN", "RODNEY") == "Rodney Glassman"
    # a nickname the page quotes itself keeps its quotes (1998 general write-ins: 'HALL, WM. "BROOM"')
    assert sc.display("HALL", 'WM. "BROOM"') == 'Wm. "Broom" Hall'
    assert sc.display('VAN""', "CLAIR") == "Clair Van"


def test_a_bracketed_nickname_is_quoted_once():
    # 2002 primary candidates.csv: PAWLENKO, THOMAS with nickname "(TOM)"
    assert sc.display("PAWLENKO", "THOMAS", "", "(TOM)") == 'Thomas "Tom" Pawlenko'


def test_one_filing_on_the_csv_and_a_page_that_adds_its_nickname_is_one_row(tmp_path, monkeypatch):
    """2002 general: the CSV prints "TALBOW, L.D." with nickname DENNY, the write-in page 'TALBOW, L.D. "DENNY"'.
    Keyed by the name as displayed, they are one row: the CSV's, with its filing date."""
    d = tmp_path / "info" / "2002" / "general"
    d.mkdir(parents=True)
    (d / "candidates.csv").write_text(
        '"OFFICENAME","PARTYNAME","CANDIDATETYPE","CANDIDATESTATUS","LASTNAME","FIRSTNAME","SUFFIX","NICKNAME","DATEFILED"\n'
        '"Governor","None","Write-In","Active","TALBOW","L.D.","","DENNY","08/09/2002"\n'
    )
    (d / "WriteinCandidates.htm").write_text(
        '<table><tr><td>Governor</td></tr><tr><td></td></tr><tr><td>TALBOW, L.D. "DENNY"</td></tr></table>'
    )
    monkeypatch.setattr(sc, "AZSOS", tmp_path / "none")
    monkeypatch.setattr(sc, "ARIZONA_VOTE", tmp_path / "none" / "x.tsv")
    rows = sc.collect(tmp_path / "info", log=tmp_path / "no-log")
    assert [(r["name"], r["kind"], r.get("filed")) for r in rows] == [('L.D. "Denny" Talbow', "write-in", "08/09/2002")]


def test_a_withdrawn_lists_row_is_the_status_of_the_filing_another_file_lists():
    """2024 primary: Joshua Abbott on the filed list (LD27 Senate) and on the write-in and withdrawn list as withdrawn:
    one row, the filing's, withdrawn. A withdrawal with no filing to fold into, or two, stays a row of its own."""
    base = {"year": 2024, "election": "primary", "office": "State Senator - District No. 27", "party": "Democratic"}
    filed = {**base, "name": "Joshua Abbott", "kind": "nomination", "status": "active", "source_url": "filed.pdf"}
    gone = {**base, "name": "Joshua Abbott", "kind": "withdrawn", "status": "withdrawn", "status_date": "6/1/2024"}
    alone = {**base, "name": "Ann Other", "kind": "withdrawn", "status": "withdrawn"}
    rows = sc.fold_withdrawals([filed, gone, alone])
    assert [(r["name"], r["kind"], r["status"], r.get("status_date"), r.get("source_url")) for r in rows] == [
        ("Joshua Abbott", "nomination", "withdrawn", "6/1/2024", "filed.pdf"),
        ("Ann Other", "withdrawn", "withdrawn", None, None),
    ]
    other_race = {**gone, "office": "State Representative - District No. 27"}
    assert len(sc.fold_withdrawals([dict(filed), other_race])) == 2
