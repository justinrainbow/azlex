"""What the MCP tools say about their own coverage, after a human reviewer's December 2026 review: each answer is
built from a small synthetic index (index.SCHEMA in memory) or, where marked, from a built index (AZLEX_DB, else
dist/; read-only; skipped without one)."""

import os
import sqlite3
import zlib
from pathlib import Path

import pytest

from azlex_mcp import store
from azlex_tools import index

ROOT = Path(__file__).resolve().parent.parent
DIST = Path(os.environ.get("AZLEX_DB") or ROOT / "dist" / "azlex.sqlite")
needs_dist = pytest.mark.skipif(not DIST.exists(), reason="no built index")


def _mem() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    return con


@pytest.fixture(scope="module")
def dist():
    return store.open_db(DIST)


def _texts(r: dict, code: str | None = None) -> str:
    return " | ".join(c["text"] for c in r["caveats"] if code is None or c["code"] == code)


# get_amendments


def _amendments(n_naming: int, changing: set[int]) -> sqlite3.Connection:
    """n_naming amendments that name 13-3601 among their cites; those numbered in `changing` amend it."""
    con = _mem()
    for i in range(n_naming):
        body = "Section 13-3601, Arizona Revised Statutes, is amended to read:" if i in changing else "see 13-3601."
        con.execute(
            "INSERT INTO bill_amendments (session_slug, year, bill, chamber, cites, body_z, status)"
            " VALUES ('s', 2001, ?, 'house', '13-3601', ?, ?)",
            (f"HB{2000 + i}", zlib.compress(body.encode()), "proposed" if i % 2 else "adopted"),
        )
    return con


def test_changes_only_with_a_section_filters_before_the_page_is_cut():
    # 13-3601, limit 10: the first ten that name it changed none, and the answer had been "No adopted amendment matches"
    con = _amendments(30, {25, 27, 29})
    r = store.get_amendments(con, section="13-3601", changes_only=True, limit=2, text=False)
    assert [x["bill"] for x in r["result"]] == ["HB2025", "HB2027"]
    assert r["coverage"]["matched"] == 3 and r["coverage"]["named"] == 30
    assert "3 amendments match; 2 returned" in _texts(r, "truncated")
    r = store.get_amendments(con, section="13-3601", changes_only=True, limit=2, offset=2, text=False)
    assert [x["bill"] for x in r["result"]] == ["HB2029"]
    assert "truncated" not in [c["code"] for c in r["caveats"]]  # the last page: nothing past it was cut
    r = store.get_amendments(con, section="13-3601", changes_only=True, limit=10, text=False)
    assert len(r["result"]) == 3 and "truncated" not in [c["code"] for c in r["caveats"]]


def test_amendment_status_is_adopted_or_proposed_and_offered_means_proposed():
    con = _amendments(4, set())
    r = store.get_amendments(con, year_or_slug=2001, status="offered", text=False)
    assert {x["status"] for x in r["result"]} == {"proposed"} and len(r["result"]) == 2
    assert "status 'proposed'" in _texts(r, "parser_recall") and "'offered'" not in _texts(r)
    assert "'adopted' or 'proposed'" in _texts(store.get_amendments(con, year_or_slug=2001, status="pending"))
    # no status asked: the empty answer is no amendment, not no adopted amendment
    assert "No amendment matches." in _texts(store.get_amendments(con, bill="HB9999"), "not_found")
    assert "No proposed amendment matches." in _texts(store.get_amendments(con, bill="HB9999", status="proposed"))


@needs_dist
def test_changes_only_13_3601_on_a_built_index(dist):
    r = store.get_amendments(dist, section="13-3601", changes_only=True, limit=10, text=False)
    assert r["result"] and r["coverage"]["matched"] >= len(r["result"])
    assert all("13-3601" in x["cites"] for x in r["result"])


# get_citations


def _citing_acts(n: int) -> sqlite3.Connection:
    con = _mem()
    for i in range(1, n + 1):
        con.execute(
            "INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (?, 's', ?, 'act', ?, ?)",
            (i, 1990 + i, str(i), f"p{i}"),
        )
        con.execute("INSERT INTO act_units (id, act_id, number, kind) VALUES (?, ?, '1', 'section')", (i, i))
        con.execute(
            "INSERT INTO cites (kind, source_id, act_id, section, form, context) VALUES ('act_unit', ?, ?, '24-101', 'x', 'y')",
            (i, i),
        )
    return con


def test_citation_counts_are_whole_and_truncated_only_when_rows_were_cut():
    # 13-3601: counts.act_units had been the 200 rows returned (336 cite it); 24-101 limit 17 flagged with all 17 back
    con = _citing_acts(17)
    r = store.get_citations(con, "24-101", limit=10)
    assert len(r["result"]["acts"]) == 10 and r["result"]["counts"]["act_units"] == 17
    assert "counts give the whole" in _texts(r, "truncated")
    r = store.get_citations(con, "24-101", limit=17)
    assert len(r["result"]["acts"]) == 17 and r["result"]["counts"]["act_units"] == 17
    assert "truncated" not in [c["code"] for c in r["caveats"]]


@needs_dist
def test_citation_counts_13_3601_on_a_built_index(dist):
    r = store.get_citations(dist, "13-3601", limit=200)
    whole = store.get_citations(dist, "13-3601", counts_only=True)["result"]["counts"]["act_units"]
    assert r["result"]["counts"]["act_units"] == whole


# sessions without acts


def test_sessions_without_acts_leave_out_those_that_enacted_nothing_or_had_not_convened():
    con = _mem()
    con.execute("INSERT INTO meta (key, value) VALUES ('built_at', '\"2026-12-05T19:13:54+00:00\"')")
    for slug, year, convened, n, note in [
        ("44th-legislature-3rd-special-session", 1999, "1999-12-13", 0, "no legislation enacted, as the volume's cover says"),
        ("57th-legislature-2nd-regular-session", 2026, "2026-01-12", 300, None),
        ("57th-legislature-1st-special-session", 2026, "2026-11-30", 0, None),  # convened, nothing indexed yet: a gap
        ("58th-legislature-1st-regular-session", 2027, "2027-01-11", 0, "session not yet held"),
    ]:  # fmt: skip
        con.execute(
            "INSERT INTO sessions (slug, year, convened, acts_indexed, source_note) VALUES (?, ?, ?, ?, ?)",
            (slug, year, convened, n, note),
        )
    assert store._sessions_without_acts(con) == ["57th-legislature-1st-special-session"]
    assert store._sessions_without_acts(con, 1997, 2025) == []


@needs_dist
def test_section_history_names_no_session_that_enacted_nothing(dist):
    r = store.get_section_history(dist, "13-3601")
    gaps = [c for c in r["caveats"] if "session(s) since 1997" in c["text"]]
    assert all("44th-legislature-3rd-special-session" not in c["sessions"] for c in gaps)
    assert "44th-legislature-3rd-special-session" not in store.get_section(dist, "13-3601")["coverage"]["sessions_without_acts"]


# rosters


def test_roster_gaps_say_a_journal_roster_is_held_not_that_none_is():
    con = _mem()
    for year, slug, district, note in [
        (1973, "31st-legislature-1st-regular-session", str(30), None),
        (1974, "31st-legislature-2nd-regular-session", str(23), None),
        (1975, "32nd-legislature-1st-regular-session", str(10), "from the journal's roster: the volume prints none"),
        (1976, "32nd-legislature-2nd-regular-session", str(30), None),
    ]:  # fmt: skip
        con.execute(
            "INSERT INTO members (session_slug, year, chamber, name, district, note) VALUES (?, ?, 'house', 'X', ?, ?)",
            (slug, year, district, note),
        )
    said = store._roster_gaps(con)
    assert "No roster is printed for 1975" not in said and "none for" not in said
    assert "1975: the Session Laws print no roster; the members are the journals' roster" in said
    assert "1974's roster lists only districts 1-23" in said and "1973's" not in said and "1976's" not in said
    assert "Rosters are held for 1973-1976" in said
    con.execute("DELETE FROM members WHERE year = 1975")
    store._ROSTER_GAPS_CACHE.clear()
    assert "none for 1975" in store._roster_gaps(con)


@needs_dist
def test_get_person_docstring_s_example_id_resolves(dist):
    import re

    from azlex_mcp import server

    doc = server.get_person.__doc__ or ""
    [example] = re.findall(r'\("([a-z-]+-\d+-(?:house|senate))"', doc)
    assert store.get_person(dist, example, include_committees=False, include_citations=False)["result"]
    assert "lasts across data releases" not in doc


# get_committee_votes


def _committee_votes() -> sqlite3.Connection:
    con = _mem()
    con.execute("INSERT INTO sessions (slug, year) VALUES ('53rd-legislature-2nd-regular-session', 2018)")
    rows = [(1999, "house", "https://web.archive.org/web/2001/x"), (1999, "senate", "x"), (2018, "senate", None)]
    rows += [(2018, "senate", f"https://www.azleg.gov/legtext/53leg/2R/comm_min/Senate/{i}.pdf") for i in range(3)]
    rows += [(2019, "house", "https://www.azleg.gov/legtext/54leg/1R/comm_min/House/a.pdf")]
    for i, (year, chamber, url) in enumerate(rows, 1):
        con.execute(
            "INSERT INTO committee_votes (id, session_slug, year, chamber, committee, bill, source_url)"
            " VALUES (?, ?, ?, ?, 'Judiciary', 'SB1001', ?)",
            (i, "53rd-legislature-2nd-regular-session" if year == 2018 else f"s{year}", year, chamber, url),
        )
    con.execute("INSERT INTO committee_vote_members (vote_id, vote, printed) VALUES (1, 'aye', 'SMITH')")
    return con


def test_committee_vote_coverage_is_read_per_chamber_and_year_from_the_table():
    con = _committee_votes()
    r = store.get_committee_votes(con, 2018, bill="HB2001")
    said = _texts(r, "not_found")
    assert "no House committee votes for 2018: not covered" in said and "the Senate holds 4" in said
    assert store.get_committee_votes(con, "53rd-legislature-2nd-regular-session", bill="HB2001")["caveats"][0]["text"] == said
    cov = r["coverage"]
    assert cov["years_by_chamber"] == {"house": [[1999, 1999], [2019, 2019]], "senate": [[1999, 1999], [2018, 2018]]}
    assert cov["member_votes_years"] == [[1999, 1999]] and cov["minutes_files"] == 4
    recall = _texts(r, "parser_recall")
    assert "Held by chamber: House 1999, 2019" in recall and "Senate 1999, 2018" in recall
    for stale in ("2017-2024", "3,000", "1997-2016", "give no member's vote", "as the Wayback Machine captured them"):
        assert stale not in recall
    # a year both chambers hold: only "No committee roll call matches."
    assert _texts(store.get_committee_votes(con, 1999, bill="HB2001"), "not_found") == "No committee roll call matches."


@needs_dist
def test_committee_votes_2018_house_gap_on_a_built_index(dist):
    if not dist.execute("SELECT 1 FROM committee_votes WHERE year = 2018 AND chamber = 'senate' LIMIT 1").fetchone():
        pytest.skip("this index holds no 2018 Senate committee votes (built before they were read)")
    r = store.get_committee_votes(dist, 2018, bill="HB2001")
    assert not any(a <= 2018 <= b for a, b in r["coverage"]["years_by_chamber"]["house"])
    assert "no House committee votes for 2018: not covered" in _texts(r, "not_found")


# election results


def test_a_result_read_twice_is_returned_once_and_counted_once():
    # 2026's canvass had been indexed from two files: every row twice, and find_person's wins doubled
    con = _mem()
    for i, (election, votes, winner) in enumerate(
        [("2026 Primary", 41659, 1), ("2026 Primary", 41659, 1), ("2026 General", 73920, 1), ("2026 General", 73920, 1),
         ("2026 General", 1000, 0)], 1):  # fmt: skip
        con.execute(
            "INSERT INTO election_results (id, session_slug, year, election, election_year, office, district, party,"
            " candidate, write_in, winner, votes, checked) VALUES (?, 's', 2027, ?, 2026, 'State Senator', 7, 'REP', ?,"
            " 0, ?, ?, 1)",
            (i, election, "Mark Finchem" if winner else "Mark Other", winner, votes),
        )
    r = store.get_election_results(con, 2026)
    assert [(x["election"], x["votes"]) for x in r["result"]["candidates"]] == [
        ("2026 General", 73920), ("2026 General", 1000), ("2026 Primary", 41659)]  # fmt: skip
    s = store.find_person(con, "Finchem")["result"]["summary"]
    assert (s["candidacies"], s["primaries_won"], s["generals_won"]) == (2, 1, 1)


# an empty answer outside the years held


def test_not_covered_compares_the_years_asked_with_the_years_held():
    assert store.not_covered([1997, 1998, 2006], "fact sheets", [2007]) == (
        "Not covered: the index holds fact sheets for 1997-1998, 2006, and 2007 is outside them, so this empty answer "
        "is no evidence that there are none."
    )
    assert store.not_covered([1997, 2006], "fact sheets", [2006]) is None  # held: "No fact sheet matches." stands
    assert store.not_covered([1997, 2006], "fact sheets") is None  # no year asked
    assert "FY2026 is outside them" in (store.not_covered([2024, 2025], "lines", [2026], unit="FY") or "")
    assert "2030 on is outside" in (store.not_covered([2024], "x", None, year_from=2030) or "")
    assert store.not_covered([2024], "x", None, year_from=2020, year_to=2030) is None


def _summaries_db() -> sqlite3.Connection:
    con = _mem()
    con.execute("INSERT INTO sessions (slug, year, acts_indexed) VALUES ('47th-legislature-2nd-regular-session', 2006, 1)")
    con.execute(
        "INSERT INTO bill_summaries (session_slug, year, bill, chamber, body_z) VALUES"
        " ('47th-legislature-2nd-regular-session', 2006, 'HB2001', 'house', ?)",
        (zlib.compress(b"fact sheet"),),
    )
    return con


def test_tools_say_not_covered_outside_their_years_and_no_match_inside():
    con = _summaries_db()
    assert _texts(store.get_bill_summaries(con, year_or_slug=2007), "not_found").startswith("Not covered:")
    assert _texts(store.get_bill_summaries(con, "HB9999", 2006), "not_found") == "No fact sheet matches."
    con.execute("INSERT INTO appropriations (fiscal_year, statement, name) VALUES (2025, 's', 'line')")
    assert "FY2026 is outside" in _texts(store.get_appropriations(con, fiscal_year=2026), "not_found")
    con.execute(
        "INSERT INTO election_results (session_slug, year, election, election_year, office, candidate, votes) VALUES"
        " ('s', 1993, '1992 Primary', 1992, 'Governor', 'A', 1), ('s', 1991, '1990 General', 1990, 'Governor', 'B', 2)"
    )
    said = _texts(store.get_election_results(con, 1990, election="primary"), "not_found")
    assert said.startswith("Not covered: the index holds primary results for 1992, and 1990 is outside them")
    assert "Not covered" not in _texts(store.get_election_results(con, 1990, election="general", office="Mayor"))


def test_a_district_asked_of_a_county_roster_and_a_year_with_a_session_s_acts_not_held():
    con = _mem()
    for slug, year, n, note in [
        ("24th-legislature-2nd-regular-session", 1960, 1, None),
        ("23rd-legislature-2nd-regular-session", 1958, 1, None),
        ("23rd-legislature-1st-special-session", 1958, 0, "the scan holds only the front matter, not its acts"),
    ]:  # fmt: skip
        con.execute("INSERT INTO sessions (slug, year, acts_indexed, source_note) VALUES (?, ?, ?, ?)", (slug, year, n, note))
    con.execute(
        "INSERT INTO members (session_slug, year, chamber, name, counties) VALUES"
        " ('24th-legislature-2nd-regular-session', 1960, 'house', 'A', 'Pima')"
    )
    con.execute("INSERT INTO members (session_slug, year, chamber, name, district) VALUES ('x', 1967, 'house', 'B', '5')")
    said = _texts(store.get_legislature(con, 1960, district=5), "not_found")
    assert "holds members' districts for 1967, and 1960 is outside them (members were elected by county)" in said
    for ch in (1, 2):
        con.execute(
            "INSERT INTO acts (session_slug, year, kind, chapter, path) VALUES ('23rd-legislature-2nd-regular-session',"
            " 1958, 'act', ?, ?)",
            (str(ch), f"p{ch}"),
        )
    r = store.get_act(con, 1958)
    assert r["result"]["count"] == 2
    assert "23rd-legislature-1st-special-session: no acts are held for it (the session's note: the scan holds" in _texts(r)


@needs_dist
@pytest.mark.parametrize(
    "call",
    [
        lambda c: store.get_candidate_filings(c, 2016),
        lambda c: store.get_bill_summaries(c, year_or_slug=2007),
        lambda c: store.get_appropriations(c, fiscal_year=2026),
        lambda c: store.get_executive_budget(c, fiscal_year=2005),
        lambda c: store.get_fiscal_notes(c, year_or_slug=1995),
        lambda c: store.get_amendments(c, year_or_slug=1995, text=False),
        lambda c: store.get_election_results(c, 1990, election="primary"),
        lambda c: store.get_legislature(c, 1960, district=5),
    ],
)
def test_the_reviewer_s_out_of_coverage_queries_say_not_covered(dist, call):
    assert "Not covered:" in _texts(call(dist), "not_found")


@needs_dist
def test_get_act_1958_names_the_special_session_with_no_acts(dist):
    assert "23rd-legislature-1st-special-session: no acts are held" in _texts(store.get_act(dist, 1958))


# before 1997: the bill files are opt-in


def _files_db() -> sqlite3.Connection:
    con = _mem()
    con.execute("INSERT INTO sessions (slug, year, acts_indexed) VALUES ('39th-legislature-2nd-regular-session', 1990, 1)")
    con.execute(
        "INSERT INTO sponsors (session_slug, year, measure, name, role) VALUES ('43rd', 1997, 'HB2001', 'SMITH', 'prime')"
    )
    con.execute(
        "INSERT INTO bill_files (id, session_slug, year, bill) VALUES (1, '39th-legislature-2nd-regular-session', 1990, 'HB2001')"
    )
    con.execute(
        "INSERT INTO bill_file_sponsors (bill_file_id, session_slug, year, bill, name, role)"
        " VALUES (1, '39th-legislature-2nd-regular-session', 1990, 'HB2001', 'JONES', 'sponsor')"
    )
    return con


def test_sponsors_before_1997_say_the_default_sources_start_later_and_point_to_the_bill_files():
    con = _files_db()
    said = _texts(store.get_sponsors(con, 1990, bill="HB2001"), "not_found")
    assert "No sponsorship is listed" not in said and said.startswith("Not covered:")
    assert "for 1997, and 1990 is outside them" in said and "bill files hold HB2001 of 1990" in said
    assert "bill_files=True" in said
    assert store.get_sponsors(con, 1990, bill="HB2001", bill_files=True)["result"]["bill_file_sponsors"]
    # a year the default sources hold: no hint
    assert _texts(store.get_sponsors(con, 1997, bill="HB2002"), "not_found") == "No sponsorship is listed for 1997 HB2002."


def test_get_bills_of_a_bill_files_year_without_them_says_they_are_opt_in():
    con = _files_db()
    con.execute("INSERT INTO acts (session_slug, year, kind, chapter, bill, path) VALUES"
                " ('39th-legislature-2nd-regular-session', 1990, 'act', '1', 'HB2005', 'p')")  # fmt: skip
    r = store.get_bills(con, 1990)
    assert "bill files hold 1 measure of 1990, with the sponsors" in _texts(r, "captured_only")
    assert "bill_files=True" not in _texts(store.get_bills(con, 1990, bill_files=True))


# get_governor_message


def test_no_message_says_whether_the_volume_is_held():
    con = _mem()
    for slug, year, node in [("20th-legislature-1st-regular-session", 1951, "252932"),
                             ("20th-legislature-2nd-regular-session", 1952, "20924"),
                             ("57th-legislature-2nd-regular-session", 2026, None)]:  # fmt: skip
        con.execute("INSERT INTO sessions (slug, year) VALUES (?, ?)", (slug, year))
        con.execute("INSERT INTO volumes (session_slug, dir, year, node_id) VALUES (?, ?, ?, ?)", (slug, slug, year, node))
    con.execute(
        "INSERT INTO governor_messages (session_slug, year, body_z) VALUES ('20th-legislature-2nd-regular-session', 1952, ?)",
        (zlib.compress(b"message"),),
    )
    said = _texts(store.get_governor_message(con, 2026), "not_found")
    assert said.startswith("Not covered: no Session Laws volume of 2026 is held (the volumes held end with 1952's")
    assert "printed for" not in said
    said = _texts(store.get_governor_message(con, 1951), "not_found")
    assert "none was read from the volume held (Arizona Memory 252932). It may print none" in said


# minor


def test_ballot_measures_from_the_canvass_file_are_not_said_to_be_ocr():
    con = _mem()
    for n, src in [(311, "Secretary of State canvass (county sum) https://apps.azsos.gov/x.pdf"), (312, "page OCR")]:
        con.execute(
            "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, passed, votes_source)"
            " VALUES ('57th-legislature-2nd-regular-session', 2026, ?, '2026 General', 10, 5, 1, ?)",
            (n, src),
        )
    said = _texts(store.get_ballot_measures(con, 2026), "ocr_text")
    assert "Votes are read by OCR from the printed canvass for 1 of 2 measures" in said
    con.execute("DELETE FROM ballot_measures WHERE number = 312")
    assert "read by OCR from the printed canvass" not in _texts(store.get_ballot_measures(con, 2026))


def test_a_holder_seen_in_the_record_s_last_year_is_said_to_be_where_it_stops():
    con = _mem()
    for year, name in [(2022, "DOUGLAS A. DUCEY"), (2023, "KATIE HOBBS"), (2024, "KATIE HOBBS")]:
        con.execute(
            "INSERT INTO officials (session_slug, year, body, office, name) VALUES (?, ?, 'State', 'Governor', ?)",
            (f"s{year}", year, name),
        )
    r = store.get_officeholders(con, "governor")
    assert r["coverage"]["record_ends"] == 2024
    assert "a term shown ending in 2024 (Katie Hobbs) is where the record stops" in _texts(r, "snapshot_gap")
    assert "record stops" not in _texts(store.get_officeholders(con, "governor", year_to=2023))


def test_the_opinions_docstrings_say_the_years_the_data_holds():
    from azlex_mcp import server

    assert "1866 on" not in (server.get_opinions.__doc__ or "") and "1866 on" not in (store.get_opinions.__doc__ or "")


def test_coverage_summary_cuts_a_long_session_note_and_detail_keeps_it():
    con = _mem()
    note = "sine die read from the journals: " + "a quoted line, " * 30
    con.execute("INSERT INTO sessions (slug, year, source_note) VALUES ('x-session', 1959, ?)", (note,))
    s = store.coverage(con)["result"]["sessions"]
    [e] = [e for e in s["exceptions"] if e["slug"] == "x-session"]
    assert len(e["source_note"]) <= 202 and e["source_note"].endswith(" …")
    [row] = [r for r in store.coverage(con, detail=True)["result"]["sessions"]["rows"] if r["slug"] == "x-session"]
    assert row["source_note"] == note
