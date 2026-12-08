"""An election not yet canvassed: the Secretary of State's count so far, held as unofficial until the canvass."""

import json
import sqlite3

from azlex_mcp import store
from azlex_tools import index
from azlex_tools.elections import canvass_results
from azlex_tools.elections import unofficial_results as U

SESSION = "57th-legislature-2nd-regular-session"


def _option(name, party, votes, write_in=0):
    return {"name": name, "party": party, "votes": votes, "write_in": write_in, "qualified_write_in": 0, "winner": None}


READING = {
    "source_url": "https://app.enhancedvoting.com/results/public/Arizona/elections/110326GeneralElection",
    "official": False,
    "as_of": "2026-11-13T03:06:28.7120443Z",  # the evening of the 12th in Arizona
    "ballot_progress": [
        {"name": "Ballots Already Tabulated", "children": [["Yuma County", 50000, "2026-11-12T01:03"]]},
        {"name": "Estimated Early Ballots Left to Count", "children": [["Yuma County", 1500, None], ["Pima County", 0, None]]},
        {"name": "Estimated Provisional Ballots Left to Count", "children": [["Yuma County", 380, None]]},
        {"name": "Estimated Total Ballots Left to Count", "children": []},
    ],
    "contests": [
        {
            "group": "State",
            "name": "Governor and Lieutenant Governor",
            "type": "Candidate",
            "text": None,
            "options": [
                _option("Katie Hobbs (DEM) / John Giles (PND)", "DEM", 1433772),
                _option("Andy Biggs (REP) / Sine Kerr (REP)", "REP", 1093643),
                _option("Unofficial Write-in", None, 1725, 1),
                _option("Alice Novoa", "REP", 17, 1),
            ],
        },
        {
            "group": "Legislative",
            "name": "State Senator - District No. 4",
            "type": "Candidate",
            "text": None,
            "options": [
                _option("Aaron Lieberman", "DEM", 61825),
                _option("Carine Werner", "REP", 56137),
                _option("Pat  Third", "LIB", 900),
                _option("Unassigned Write-in", None, 12, 1),
            ],
        },
        {
            "group": "Judicial",
            "name": "Justice of the Supreme Court - Doe, Jane",
            "type": "Retention",
            "text": None,
            "options": [_option("YES", None, 10), _option("NO", None, 5)],
        },
        {
            "group": "Ballot Measures",
            "name": "PROPOSITION 141",
            "type": "BallotMeasure",
            "text": "PROPOSED AMENDMENT TO THE CONSTITUTION BY THE LEGISLATURE RELATING TO TAXATION",
            "options": [_option("YES", None, 1244587), _option("NO", None, 1196233)],
        },
        {
            "group": "Ballot Measures",
            "name": "PROPOSITION 316",
            "type": "BallotMeasure",
            "text": "REFERRED TO THE PEOPLE BY THE LEGISLATURE RELATING TO MUNICIPAL TRANSACTION PRIVILEGE TAX",
            "options": [_option("YES", None, 1532241), _option("NO", None, 935997)],
        },
    ],
}


def _root(tmp_path):
    root = tmp_path / "ars"
    (root / "2026" / SESSION).mkdir(parents=True)
    return root


def _index(root):
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    counts = index.index_election_results(con, root, lambda *_: None)
    counts["measures"] = index.index_unofficial_measures(con, root, lambda *_: None)
    return con, counts


def test_the_count_is_dated_in_arizonas_time_and_says_what_was_left_to_count():
    assert U.as_of(READING) == ("2026-11-12T20:06:28-07:00", "2026-11-12 20:06 MST")
    assert U.ballots_left(READING) == (1880, ["Yuma"])
    assert U.note(READING) == (
        "unofficial count as of 2026-11-12 20:06 MST, not canvassed; the counties estimated 1,880 ballots left to count (Yuma)"
    )
    assert U.election_of(READING) == "2026 General"


def test_candidates_are_rows_with_no_winner_and_a_ticket_is_its_first_name():
    rows = U.rows_of(READING)
    assert [(r["office"], r["district"], r["party"], r["candidate"], r["votes"], r["write_in"]) for r in rows] == [
        ("Governor and Lieutenant Governor", None, "DEM", "Katie Hobbs", 1433772, False),
        ("Governor and Lieutenant Governor", None, "REP", "Andy Biggs", 1093643, False),
        ("Governor and Lieutenant Governor", None, "REP", "Alice Novoa", 17, True),  # a write-in candidate is kept
        ("State Senator", 4, "DEM", "Aaron Lieberman", 61825, False),
        ("State Senator", 4, "REP", "Carine Werner", 56137, False),
        ("State Senator", 4, "LBT", "Pat Third", 900, False),  # the canvasses' code for the Libertarian party
    ]  # the write-in tallies no candidate owns and the judicial retention question are left out
    assert rows[0]["candidate_printed"] == "Katie Hobbs (DEM) / John Giles (PND)" and rows[3]["candidate_printed"] is None
    assert not any(r["winner"] or r["checked"] or r["counties"] for r in rows)
    assert {r["election"] for r in rows} == {"2026 General"} and rows[0]["read"] == "results site"


def test_measures_have_the_votes_so_far_no_result_and_the_ballots_own_kind():
    measures, kinds = U.measures_of(READING)
    assert [(m["number"], m["yes"], m["no"], m["passed"]) for m in measures] == [
        (141, 1244587, 1196233, None),
        (316, 1532241, 935997, None),
    ]
    assert measures[0]["description"] == "Proposed Amendment To The Constitution By The Legislature Relating To Taxation"
    assert measures[0]["votes_from"].startswith(
        "unofficial results: Secretary of State's results site as of 2026-11-12 20:06 MST"
    )
    assert kinds == {
        "141": "constitutional amendment, referred by the Legislature",
        "316": "referendum, referred by the Legislature",
    }
    assert U.kind_of("PROPOSED BY INITIATIVE PETITION RELATING TO X", 150) == "constitutional amendment, initiated by petition"
    assert U.kind_of("PROPOSED BY INITIATIVE PETITION RELATING TO X", 211) == "initiative"


def test_a_reading_not_marked_unofficial_is_refused(tmp_path):
    import pytest

    with pytest.raises(SystemExit):
        U.write({**READING, "official": True}, _root(tmp_path))


def test_the_files_are_written_beside_the_election_years_session_until_the_new_one_has_a_folder(tmp_path):
    root = _root(tmp_path)
    assert U.write(READING, root) == {"session": SESSION, "candidates": 6, "measures": 2}
    fm, rows = U.load_session(root / "2026" / SESSION / U.OUT_NAME)
    assert fm["official"] is False and fm["as_of"] == "2026-11-12T20:06:28-07:00" and fm["ballots_left"] == 1880
    assert rows == U.rows_of(READING)
    # a file edited by hand marks no one either
    path = root / "2026" / SESSION / U.OUT_NAME
    path.write_text(path.read_text().replace("| Katie Hobbs |  |  |", "| Katie Hobbs |  | yes |"))
    assert not any(r["winner"] for r in U.load_session(path)[1])
    (root / "2027" / "58th-legislature-1st-regular-session").mkdir(parents=True)
    got = U.session_dir(root, 2026)
    assert got is not None and got.name == "58th-legislature-1st-regular-session"


def test_the_index_holds_the_count_as_unofficial_with_no_winner(tmp_path):
    root = _root(tmp_path)
    U.write(READING, root)
    con, counts = _index(root)
    assert counts["unofficial"] == 6 and counts["measures"] == {"measures": 2, "replaced_by_official": 0}
    assert {tuple(r) for r in con.execute("SELECT status, as_of, winner, winner_by, checked FROM election_results")} == {
        ("unofficial", "2026-11-12T20:06:28-07:00", 0, None, 0)
    }  # not even the leader of a one-seat race is marked from the votes
    assert [tuple(r) for r in con.execute("SELECT number, yes, no, passed, kind FROM ballot_measures ORDER BY number")] == [
        (141, 1244587, 1196233, None, "constitutional amendment, referred by the Legislature"),
        (316, 1532241, 935997, None, "referendum, referred by the Legislature"),
    ]

    got = store.get_election_results(con, year=2026, office="Governor")
    hobbs = got["result"]["candidates"][0]
    assert (hobbs["candidate"], hobbs["status"], hobbs["as_of"], hobbs["winner"], hobbs["race_winner_marked"]) == (
        "Katie Hobbs", "unofficial", "2026-11-12T20:06:28-07:00", False, False,
    )  # fmt: skip
    assert hobbs["candidate_printed"] == "Katie Hobbs (DEM) / John Giles (PND)" and hobbs["seats"] == 1
    # no "not checked: the counties do not sum" caveat, which is about a canvass (this fixture has one district)
    c = got["caveats"][0]
    assert [x["code"] for x in got["caveats"]] == ["unofficial_results", "parser_recall"]
    assert c["code"] == "unofficial_results" and c["text"].startswith(
        "3 of 3 candidates are an unofficial count (2026 General) from the Secretary of State's results site as of "
        "2026-11-12 20:06, Arizona time: not the official canvass."
    )
    part = got["coverage"]["election_parts"]["2026 General"]
    assert (part["status"], part["as_of"]) == ("unofficial", "2026-11-12T20:06:28-07:00")

    got = store.find_person(con, "Hobbs")
    [run] = got["result"]["candidacies"]
    assert (run["status"], run["winner"], run["as_of"]) == ("unofficial", False, "2026-11-12T20:06:28-07:00")
    assert got["result"]["summary"]["generals_won"] == 0 and "unofficial_results" in [c["code"] for c in got["caveats"]]

    got = store.get_ballot_measures(con, "2026")
    m = got["result"]["measures"][0]
    assert (m["number"], m["yes"], m["passed"], m["status"], m["as_of"]) == (
        141, 1244587, None, "unofficial", "2026-11-12T20:06:28-07:00",
    )  # fmt: skip
    assert (m["kind_source"], m["matched_on"], m["voter_protected"]) == ("ballot wording", "election year", None)
    assert "act" not in m and "referred_by" not in m
    assert [c["code"] for c in got["caveats"]] == ["unofficial_results", "parser_recall"]
    assert got["caveats"][0]["text"].startswith("2 of 2 measures are an unofficial count (2026 General)")


def test_the_canvass_replaces_the_count_the_day_it_is_read(tmp_path):
    root = _root(tmp_path)
    U.write(READING, root)
    row = {"race": "STATE SENATOR - DISTRICT NO. 4", "party": "DEM", "name": "Aaron Lieberman", "write_in": False,
           "winner": True, "votes": 61900, "counties": {"Maricopa": 61900}, "page": 1, "checks": None, "read": "text",
           "url": "u"}  # fmt: skip
    feed = tmp_path / "canvass.jsonl"
    feed.write_text(json.dumps({"file": "20261103_General_Canvass.pdf", **row}))
    assert canvass_results.write_sessions(feed, root) == {SESSION: 1}
    con, counts = _index(root)
    assert counts["unofficial"] == 0
    assert [tuple(r) for r in con.execute("SELECT candidate, votes, status, winner, winner_by FROM election_results")] == [
        ("Aaron Lieberman", 61900, None, 1, "canvass")
    ]
    got = store.get_election_results(con, year=2026)
    assert got["result"]["candidates"][0]["status"] == "official" and "as_of" not in got["result"]["candidates"][0]
    assert "unofficial_results" not in [c["code"] for c in got["caveats"]]
    assert "status" not in got["coverage"]["election_parts"]["2026 General"]

    # a measure the canvass or Council's memo gives votes for is no longer taken from the count; the other still is
    con.execute(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, passed, votes_source)"
        " VALUES ('58th-legislature-1st-regular-session', 2027, 141, '2026 General', 1250000, 1200000, 1, 'page OCR')"
    )
    assert index.index_unofficial_measures(con, root, lambda *_: None) == {"measures": 1, "replaced_by_official": 1}
    assert [tuple(r) for r in con.execute("SELECT number, yes, passed FROM ballot_measures ORDER BY number")] == [
        (141, 1250000, 1),
        (316, 1532241, None),
    ]
    got = store.get_ballot_measures(con, "2026")
    assert {m["number"]: m.get("status") for m in got["result"]["measures"]} == {141: None, 316: "unofficial"}
    assert [c["code"] for c in got["caveats"]] == ["unofficial_results", "ocr_text", "parser_recall", "parser_recall"]
    # votes from Council's memo or the canvass are not "read from the page images by vision models"; a reader's are
    con.execute("UPDATE ballot_measures SET votes_source = 'Legislative Council''s election results memo u' WHERE number = 141")
    assert not any("vision" in c["text"] for c in store.get_ballot_measures(con, "2026")["caveats"])
    con.execute("UPDATE ballot_measures SET votes_source = 'claude-fable+glm-ocr' WHERE number = 141")
    assert any("2026 General Prop 141 were read" in c["text"] for c in store.get_ballot_measures(con, "2026")["caveats"])


def test_the_canvasss_joint_ticket_is_the_counts_office_and_first_name(tmp_path):
    # the 2026 canvass prints one row a ticket under "Governor and Lieutenant Governor"; the scan's reading can lose
    # the slash between the two names
    root = _root(tmp_path)
    row = {"race": "Governor and Lieutenant Governor", "write_in": False, "votes": 1094393,
           "counties": {"Maricopa": 1094393}, "page": 3, "checks": None, "read": "ocr", "url": "u"}  # fmt: skip
    feed = tmp_path / "canvass.jsonl"
    feed.write_text(
        "\n".join(
            json.dumps({"file": "2026-GE-Canvass-Signed.pdf", **row, **r})
            for r in (
                {"party": "REP", "name": "Andy Biggs (REP) Sine Kerr (REP)", "winner": False},
                {"party": "DEM", "name": "Katie Hobbs (DEM) / John Giles (PND)", "winner": True},
            )
        )
    )
    assert canvass_results.write_sessions(feed, root) == {SESSION: 2}
    _, rows = canvass_results.load_session(root / "2026" / SESSION / canvass_results.OUT_NAME)
    assert [(r["office"], r["candidate"]) for r in rows] == [
        ("Governor and Lieutenant Governor", "Andy Biggs (REP) / Sine Kerr (REP)"),
        ("Governor and Lieutenant Governor", "Katie Hobbs (DEM) / John Giles (PND)"),
    ]
    con, _ = _index(root)
    assert [tuple(r) for r in con.execute("SELECT office, candidate, candidate_printed, winner FROM election_results")] == [
        ("Governor and Lieutenant Governor", "Andy Biggs", "Andy Biggs (REP) / Sine Kerr (REP)", 0),
        ("Governor and Lieutenant Governor", "Katie Hobbs", "Katie Hobbs (DEM) / John Giles (PND)", 1),
    ]
