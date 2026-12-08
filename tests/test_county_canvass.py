from azlex_tools.elections import canvass_results as C
from azlex_tools.elections import county_canvass as K

PRIMARY = ["Summary Results Report - Canvass", "2024 Primary Election", "Electionwide", "County of Pima",
           "REP State Senator District 19", "Vote For 1", "Provisionals", "Early", "Polls", "TOTAL",
           "GOWAN, DAVID", "10,094", "1,913", "8,168", "13", "Write-In Totals", "103", "15", "88", "0",
           "Mayor City of Tucson", "Vote For 1", "ROMERO, REGINA", "50,000", "1", "2", "3"]  # fmt: skip
GENERAL = ["FINAL", "OFFICIAL RESULTS", "Summary Results Report", "General Election", "County of Pima",
           "TOTAL", "Polls", "EarlyProvisional", "s", "Vote For 1", "State Senator District 19",
           "KARP, BOB", "19,362", "1,221", "18,101", "40", "GOWAN, DAVID", "23,658", "3,676", "19,892", "90"]  # fmt: skip
PRECINCT = ["Precinct 275", "Summary of Votes Cast", "Summary Results Report", "Vote For 1",
            "State Senator District 19", "GOWAN, DAVID", "1,601", "202", "1,393", "6"]  # fmt: skip


def test_a_summary_report_gives_the_countys_totals_not_a_precincts():
    got = [(c["party"], c["race"], c["name"], c["votes"]) for c in K.summary_candidates([PRIMARY, GENERAL, PRECINCT])]
    assert got == [
        ("REP", ("State Senator", 19), "GOWAN, DAVID", 10094),
        (None, ("State Senator", 19), "KARP, BOB", 19362),
        (None, ("State Senator", 19), "GOWAN, DAVID", 23658),
    ]


def test_a_countys_figure_read_under_a_county_the_race_is_not_in_is_moved_to_its_column():
    file = "data/research/sos/canvass/2024/2024_Primary_Election_Official_Canvass_0815b.pdf"
    base = {"file": file, "party": "REP", "write_in": False, "read": "ocr"}
    race = "State Representative - District No. 21"
    rows = [
        {**base, "race": race, "name": "Jo Doe", "counties": {"Cochise": 1, "Pima": 2, "Santa Cruz": 3}, "votes": 6,
         "checks": None},
        {**base, "race": race, "name": "Christopher Kibbey", "counties": {"Cochise": 834, "Navajo": 6630, "Santa Cruz": 1282},
         "votes": 8746, "checks": "glm-ocr puts 6,630 under Pima, the OCR under Navajo"},
        {**base, "race": race, "name": "Christopher Kibbey", "counties": {"Cochise": 834, "Navajo": 6630, "Santa Cruz": 1282},
         "votes": 8747, "checks": "counties sum to 8,746, TOTAL 8,747"},
    ]  # fmt: skip
    totals = {("REP", "State Representative", 21): {"KIBBEY": 6630}}
    out, n = C.with_county_canvass(rows, "Pima", {"2024 Primary"}, lambda e: totals, "county-canvass")
    assert n == 1 and out[1]["counties"] == {"Cochise": 834, "Pima": 6630, "Santa Cruz": 1282}
    assert out[2] == rows[2]  # the counties so read do not make the TOTAL


def test_a_district_the_map_gives_other_counties_is_not_wholly_in_one(monkeypatch):
    file = "data/research/sos/canvass/2024/2024_Primary_Election_Official_Canvass_0815b.pdf"
    base = {"file": file, "party": "DEM", "write_in": False, "read": "ocr"}
    race = "State Representative District No. 23"
    rows = [
        {**base, "race": race, "name": "Jo Doe", "counties": {"Maricopa": 10}, "votes": 10, "checks": None},
        {**base, "race": race, "name": "Matias Rosales", "counties": {"Maricopa": 2236}, "votes": 6811,
         "checks": "counties sum to 2,236, TOTAL 6,811"},
    ]  # fmt: skip
    totals = {("DEM", "State Representative", 23): {"ROSALES": 2236}}
    wholly = lambda: lambda year, r: {"Maricopa": 1000}
    monkeypatch.setattr(C, "_map_shares", wholly)
    out, _ = C.with_county_canvass(rows, "Maricopa", {"2024 Primary"}, lambda e: totals, "maricopa")
    assert out[1]["votes"] == 2236  # wholly in Maricopa: the county's figure is the result
    across = lambda: lambda year, r: {"Yuma": 515, "Maricopa": 300, "Pima": 176, "Pinal": 9}
    monkeypatch.setattr(C, "_map_shares", across)
    out, _ = C.with_county_canvass(rows, "Maricopa", {"2024 Primary"}, lambda e: totals, "maricopa")
    assert out[1]["votes"] == 6811 and out[1]["checks"]  # not taken as the whole result
