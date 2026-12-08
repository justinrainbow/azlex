from azlex_tools.elections import canvass_results as C
from azlex_tools.elections import maricopa_canvass as M

MRC: str = """FINAL OFFICIAL RESULTS
MRC_20180828_E
(29)
29/29 100.00%
REP - State Rep Dst 13 (vote for 2)
36
9451
Under Votes:
Over Votes:
DUNN, TIMOTHY ''TIM''
9,027
31.12%
Page 2 of 36
(29)
29/29 100.00%
REP - State Rep Dst 13 (vote for 2)   (cont
MITCHELL, DARIN
6,281
21.65%
Write-In Candidate
52
0.18%
Total ...
29,011 100.00%"""

BY_2020: str = """Candidate
Total
MCCARTHY, DANIEL
"DEMAND DANIEL"
100,469
30.12%
Write-in
1,487
1.39%
Total Votes
107,245
Precincts Reported: 143 of 143 (100.00%)
REP U.S. Senator (Vote for  1)
REP
Candidate
Total
FANN, KAREN ELIZABETH
11,713
99.35%
Precincts Reported: 16 of 16 (100.00%)
REP State Senator Dist-1 (Vote for  1)"""


def test_both_layouts_read_a_candidates_race_and_votes():
    got = [(c["party"], c["race"], c["name"], c["votes"]) for c in M.candidates(MRC.splitlines())]
    assert got == [
        ("REP", ("State Representative", 13), "DUNN, TIMOTHY ''TIM''", 9027),
        ("REP", ("State Representative", 13), "MITCHELL, DARIN", 6281),
    ]
    got = [(c["party"], c["race"], c["name"], c["votes"]) for c in M.candidates(BY_2020.splitlines())]
    assert got == [
        ("REP", ("U.S. Senator", None), 'MCCARTHY, DANIEL "DEMAND DANIEL"', 100469),
        ("REP", ("State Senator", 1), "FANN, KAREN ELIZABETH", 11713),
    ]


def test_maricopas_canvass_settles_a_district_inside_it_and_its_column_of_one_across_counties(monkeypatch):
    totals = {
        ("REP", "State Representative", 13): {"MITCHELL": 6281},
        ("REP", "State Senator", 4): {"ANGRY": 9000},
    }
    monkeypatch.setattr(M, "totals", lambda election, root=None: totals)
    monkeypatch.setattr(C, "_map_shares", lambda: lambda year, race: None)  # no map held: what the rows print decides
    file = "data/research/sos/canvass/2018/2018__2018_0910_signed_statewide_canvass.pdf"
    base = {"file": file, "party": "REP", "write_in": False, "read": "ocr"}
    rows = [
        {**base, "race": "State Representative - District No. 13", "name": "Trey Terry", "counties": {"Maricopa": 6139},
         "votes": 6139, "checks": None},
        {**base, "race": "State Representative - District No. 13", "name": "Darin Mitchell", "counties": {"Mohave": 6281},
         "votes": 6231, "checks": "glm-ocr puts 6,281 under Mohave"},
        {**base, "race": "State Senator - District No. 4", "name": "Jo Doe", "counties": {"Maricopa": 10, "Pinal": 5},
         "votes": 15, "checks": None},
        {**base, "race": "State Senator - District No. 4", "name": "Travis Angry", "counties": {"Maricopa": 9, "Pinal": 500},
         "votes": 9500, "checks": "counties sum to 509, TOTAL 9,500"},
        {**base, "race": "State Senator - District No. 4", "name": "Travis Angry", "counties": {"Maricopa": 9, "Pinal": 501},
         "votes": 9500, "checks": "counties sum to 510, TOTAL 9,500"},
    ]  # fmt: skip
    out, n = C.with_maricopa(rows, root=None)
    assert n == 2
    assert out[1]["counties"] == {"Maricopa": 6281} and out[1]["votes"] == 6281 and out[1]["checks"] is None
    assert out[3]["counties"] == {"Pinal": 500, "Maricopa": 9000} and out[3]["checks"] is None
    assert out[4] == rows[4]  # the other counties as read and Maricopa's do not make the TOTAL


def test_a_statement_of_votes_gives_each_candidates_county_total():
    first = ["Page: 1 of 3", "REP State Senator Dist-4 (Vote for  1)", "Precinct", "BOWERS JR.,", "KENNETH R", "(REP)",
             "WERNER, CARINE", "(REP)", "0001 ACACIA", "EARLY VOTE", "75", "41.90%", "103", "57.54%"]  # fmt: skip
    last = ["Page: 2 of 3", "Precinct", "Times Cast", "Registered", "Voters", "Cumulative - Total", "0", "0",
            "County - Total", "35,214", "64,997", "Precinct", "BOWERS JR.,", "KENNETH R", "(REP)", "WERNER, CARINE",
            "(REP)", "Cumulative - Total", "0", "0", "County - Total", "11,874", "38.69%", "18,651", "60.77%"]  # fmt: skip
    nxt = ["Page: 3 of 3", "Mayor City of Mesa (Vote for  1)", "Precinct", "GILES, JOHN", "(NON)", "County - Total",
           "9", "100.00%"]  # fmt: skip
    got = [(c["party"], c["race"], c["name"], c["votes"]) for c in M.sov_candidates([first, last, nxt])]
    assert got == [
        ("REP", ("State Senator", 4), "BOWERS JR., KENNETH R", 11874),
        ("REP", ("State Senator", 4), "WERNER, CARINE", 18651),
        (None, None, "GILES, JOHN", 9),  # a city's race: no state race
    ]


def test_a_suffix_keeps_two_of_one_surname_apart():
    from azlex_tools.elections.county_detail import surname_keys

    assert surname_keys("Daniel Hernandez Jr.") == ["HERNANDEZJR", "HERNANDEZ"]
    assert surname_keys("Daniel Francis Butierez Sr.")[0] == "BUTIEREZSR"
    assert surname_keys("John Fillmore 2") == ["FILLMORE"]


def test_a_row_under_a_lost_heading_moves_to_the_district_maricopa_names_it_in(monkeypatch):
    totals = {
        (None, "State Senator", 19): {"TOVAR": 40000},
        (None, "State Senator", 22): {"BURGES": 72211},
        (None, "State Senator", 23): {"REAGAN": 82278},
    }
    monkeypatch.setattr(M, "totals", lambda election, root=None: totals)
    file = "data/research/sos/canvass/2012/2012__General__Canvass2012GE.pdf"
    base = {"file": file, "party": "REP", "write_in": False, "read": "ocr", "checks": None}
    rows = [
        {**base, "race": "State Senator - District No. 19", "name": "Anna Tovar", "party": "DEM", "counties": {"Maricopa": 40000}},
        {**base, "race": "State Senator - District No. 19", "name": "Judy M. Burges", "counties": {"Maricopa": 72211, "Yavapai": 9}},
        {**base, "race": "State Senator - District No. 19", "name": "Michele Reagan", "counties": {"Maricopa": 82000}},
    ]  # fmt: skip
    out, n = C.maricopa_districts(rows)
    assert n == 1
    assert out[1]["race"] == "State Senator - District No. 22" and out[1]["counties"] == rows[1]["counties"]
    assert out[0] == rows[0] and out[2] == rows[2]  # Reagan's Maricopa figure is not the county's: left
