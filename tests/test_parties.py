import sqlite3

from azlex_tools.people import parties


def test_printed_codes_and_names_take_one_code():
    assert [parties.code(x) for x in ("D", "R", "L", "I", "IND", "G", "GRN", "N", "NON", "NONE", "RPA", "JOS", None)] == [
        "DEM", "REP", "LBT", "IND", "IND", "GRN", "GRN", "NONE", "NONE", "NONE", "RPA", None, None]  # fmt: skip
    assert [parties.code_of_name(x) for x in ("Republican", "Arizona Independent Party", "No Labels", "ACN", "Write-In",
                                              "Constitution")] == ["REP", "NOL", "NOL", "ACN", None, None]  # fmt: skip


def test_a_misread_canvass_code_takes_the_candidate_s_filing():
    con = sqlite3.connect(":memory:")
    con.executescript(
        "CREATE TABLE members (party TEXT, year INTEGER, party_code TEXT); CREATE TABLE officials (party TEXT, party_code TEXT);"
        "CREATE TABLE election_results (party TEXT, candidate TEXT, election_year INTEGER, party_code TEXT);"
        "CREATE TABLE candidate_filings (party TEXT, candidate TEXT, year INTEGER, party_code TEXT);"
        "INSERT INTO election_results VALUES ('BEN', 'Paul Newman', 2012, NULL), ('JOS', 'José Peñalosa', 2012, NULL);"
        "INSERT INTO candidate_filings VALUES ('Democratic', 'Paul Newman', 2012, NULL);"
    )
    parties.fill(con)
    assert con.execute("SELECT party, party_code FROM election_results").fetchall() == [("BEN", "DEM"), ("JOS", None)]


def test_the_reform_party_printed_in_full_takes_the_code_the_canvasses_give_it():
    # the 2006 general prints "(REFORM PARTY)" for Lenihan and Martin (district 24) and no code, their filings
    # "Reform Party"; the 2000 primary's key prints "Reform (RPA)", the code of the 1996-2000 canvasses
    con = sqlite3.connect(":memory:")
    con.executescript(
        "CREATE TABLE election_results (party TEXT, candidate TEXT, election_year INTEGER, party_code TEXT);"
        "CREATE TABLE candidate_filings (party TEXT, candidate TEXT, year INTEGER, party_code TEXT);"
        "INSERT INTO election_results VALUES ('REFORM PARTY', 'Stanley Lenihan', 2006, NULL), ('RPA', 'A Doe', 1998, NULL);"
        "INSERT INTO candidate_filings VALUES ('Reform Party', 'Rodney Martin', 2006, NULL);"
    )
    parties.fill(con)
    assert con.execute("SELECT party, party_code FROM election_results").fetchall() == [
        ("REFORM PARTY", "RPA"), ("RPA", "RPA")]  # fmt: skip
    assert con.execute("SELECT party, party_code FROM candidate_filings").fetchall() == [("Reform Party", "RPA")]
