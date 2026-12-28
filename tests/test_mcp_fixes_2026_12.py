"""Small fixes and opt-in options to the MCP tools for the December 2026 release: each from a small synthetic index
(index.SCHEMA in memory) or, where marked, the built index in dist/ (read-only; skipped without one)."""

import os
import sqlite3
from pathlib import Path

import pytest

from azlex_mcp import store
from azlex_tools import index

ROOT = Path(__file__).resolve().parent.parent
DIST = Path(os.environ.get("AZLEX_DB") or ROOT / "dist" / "azlex.sqlite")  # a worktree has no dist/ of its own
needs_dist = pytest.mark.skipif(not DIST.exists(), reason="no built index in dist/")


def _mem() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    return con


@pytest.fixture(scope="module")
def dist():
    return store.open_db(DIST)


def test_an_act_the_voters_rejected_at_referendum_has_no_effective_date():
    # Laws 2017 ch. 139 (SB1431), Proposition 305 of 2018: it kept 2017's general effective date
    con = _mem()
    con.execute("INSERT INTO sessions (slug, year) VALUES ('53rd-legislature-1st-regular-session', 2017)")
    secs = ["15-2401", "15-2402"]
    for aid, slug, year, ch, kind in [(1, "53rd-legislature-1st-regular-session", 2017, "139", "act"),
                                      (2, "54th", 2019, "PROP-305", "measure")]:  # fmt: skip
        con.execute(
            "INSERT INTO acts (id, session_slug, year, chapter, kind, path, effective_kind, effective_date)"
            " VALUES (?, ?, ?, ?, ?, ?, 'general', '2017-08-09')",
            (aid, slug, year, ch, kind, f"p{aid}"),
        )
        for sec in secs:
            con.execute("INSERT INTO act_sections (act_id, section, action) VALUES (?, ?, 'amend')", (aid, sec))
    con.execute(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, passed, description) VALUES"
        " ('54th', 2019, 305, '2018 General', 732697, 1416472, 0, 'Be it enacted: Section 1. Section 15-2401')"
    )
    stats = index.link_referred_acts(con, lambda *a: None)
    assert stats["referred_acts_dates_cleared"] == 1
    a = con.execute(
        "SELECT effective_kind, effective_date, effective_uncertain, effective_note FROM acts WHERE id = 1"
    ).fetchone()
    assert (a[0], a[1], a[2]) == ("rejected", None, 0)
    assert "rejected at the 2018 General election (Proposition 305, 732,697 yes, 1,416,472 no)" in a[3]


_APPROP = (
    "Sec. 2. Section 42-1122, Arizona Revised Statutes, is amended to 12 read: 13 42-1122. Withholding ... as defined "
    "in Public Law 99-514 and section 43-1201. Sec. 3. Title 43, chapter 10, article 5, Arizona Revised Statutes, 15 "
    "is amended by adding section 43-1082, to read: 16 43-1082. Credit ... see section 43-222. Sec. 4. Sections "
    "15-101 and 15-102, Arizona Revised Statutes, are repealed."
)


def _amendments_db() -> sqlite3.Connection:
    import zlib

    con = _mem()
    for t in (15, 42, 43):
        con.execute("INSERT INTO coverage (compilation_year, title, archived, listed) VALUES (2025, ?, 1, 1)", (t,))
    con.execute(
        "INSERT INTO bill_amendments (session_slug, year, bill, chamber, committee, strike_everything, cites, body_z)"
        " VALUES ('55th-legislature-2nd-regular-session', 2022, 'HB2156', 'senate', 'APPROP', 0, ?, ?)",
        ("15-101 15-102 42-1122 43-222 43-1082 43-1201 99-514", zlib.compress(_APPROP.encode())),
    )
    return con


def test_an_amendment_s_cites_leave_out_a_number_of_no_ars_title():
    # HB2156 2022's Senate APPROP amendment names Public Law 99-514
    r = store.get_amendments(_amendments_db(), "HB2156", 2022, text=False)
    assert r["result"][0]["cites"] == ["15-101", "15-102", "42-1122", "43-222", "43-1082", "43-1201"]
    assert "filtered" not in r["coverage"]


def test_changes_only_keeps_the_cites_the_amendment_says_it_amends_adds_or_repeals():
    con = _amendments_db()
    r = store.get_amendments(con, "HB2156", 2022, text=False, changes_only=True)
    assert r["result"][0]["cites"] == ["15-101", "15-102", "42-1122", "43-1082"]
    assert "changes_only" in r["coverage"]["filtered"]
    assert store.get_amendments(con, section="43-222", changes_only=True)["result"] is None
    assert store.get_amendments(con, section="43-1082", changes_only=True)["result"][0]["bill"] == "HB2156"


def _act_db() -> sqlite3.Connection:
    """Laws 2023 ch. 204 (SB1131) as the index holds it: the general date, its sections from and after December 31
    (in force January 1)."""
    con = _mem()
    slug = "56th-legislature-1st-regular-session"
    con.execute("INSERT INTO sessions (slug, year, general_effective_date) VALUES (?, 2023, '2023-10-30')", (slug,))
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, path, effective_kind, effective_date, units_total,"
        " units_classified) VALUES (24951, ?, 2023, 'act', '204', 'SB1131', 'p', 'general', '2023-10-30', 0, 0)",
        (slug,),
    )
    for n, sec, d in [("1", "9-1304", "2025-01-01"), ("5", "33-1332", "2027-01-01")]:
        con.execute(
            "INSERT INTO act_sections (act_id, act_section, action, section, eff_kind, eff_date)"
            " VALUES (24951, ?, 'amend', ?, 'stated', ?)",
            (n, sec, d),
        )
    return con


def test_a_staff_summary_whose_effective_date_is_none_of_the_act_s_is_flagged():
    con = _act_db()
    con.execute("INSERT INTO act_summaries (act_id, chamber, effective) VALUES (24951, 'senate', 'January 1, 2025.')")
    r = store.get_act(con, 2023, chapter="204")
    assert not [c for c in r["caveats"] if c["code"] == "effective_uncertain"]  # the first day in force agrees
    con.execute("INSERT INTO act_summaries (act_id, chamber, effective) VALUES (24951, 'house', 'July 1, 2024')")
    r = store.get_act(con, 2023, chapter="204")
    [said] = [c["text"] for c in r["caveats"] if c["code"] == "effective_uncertain"]
    assert "the House's summary gives July 1, 2024" in said and "January 1, 2025" in said and "`" not in said
    assert "December 31" not in said  # one day for each date, not both
    assert r["result"]["effective_date"] == "2023-10-30" and r["result"]["summaries"][0]["effective"] == "July 1, 2024"


def test_a_staff_summary_quoting_the_from_and_after_day_agrees():
    """Laws 1986 ch. 410: "This act is effective from and after December 31, 1986." (in force January 1, 1987); the
    Senate's summary gives December 31, 1986, the act's own words. Another day still disagrees."""
    con = _mem()
    slug = "37th-legislature-2nd-regular-session"
    con.execute("INSERT INTO sessions (slug, year, general_effective_date) VALUES (?, 1986, '1986-08-13')", (slug,))
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date, effective_clause,"
        " units_total, units_classified) VALUES (11523, ?, 1986, 'act', '410', 'p', 'stated', '1987-01-01',"
        " 'This act is effective from and after December 31, 1986.', 0, 0)",
        (slug,),
    )
    con.execute("INSERT INTO act_summaries (act_id, chamber, effective) VALUES (11523, 'senate', 'December 31, 1986.')")
    assert not [c for c in store.get_act(con, 1986, chapter="410")["caveats"] if c["code"] == "effective_uncertain"]
    con.execute("INSERT INTO act_summaries (act_id, chamber, effective) VALUES (11523, 'house', 'December 30, 1986')")
    [said] = [c["text"] for c in store.get_act(con, 1986, chapter="410")["caveats"] if c["code"] == "effective_uncertain"]
    assert "December 30, 1986" in said and "January 1, 1987" in said and "December 31" not in said


def _special_2003() -> sqlite3.Connection:
    con = _mem()
    slug = "46th-legislature-2nd-special-session"
    con.execute("INSERT INTO sessions (slug, year) VALUES (?, 2003)", (slug,))
    rows = [
        (18052, "resolution", "SCR-1001", "SCR1001", 'A CONCURRENT RESOLUTION ON THE DEATH OF C.E. "PEP" COONEY.', 0, "general"),
        (18053, "resolution", "HCR-2001", "HCR2001", "A CONCURRENT RESOLUTION ...", 0, "emergency"),
        (18054, "act", "1", "HB2019", "AN ACT AMENDING SECTION 41-1604; RELATING TO CORRECTIONAL FACILITIES.", 3, "general"),
    ]
    for aid, kind, ch, bill, title, units, ek in rows:
        con.execute(
            "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, title_text, path, units_total, effective_kind,"
            " effective_date) VALUES (?, ?, 2003, ?, ?, ?, ?, ?, ?, ?, '2004-03-13')",
            (aid, slug, kind, ch, bill, title, f"p{aid}", units, ek),
        )
    con.execute(
        "INSERT INTO bill_versions (session_slug, year, bill, version, title) VALUES (?, 2003, 'SCM1001', 'p',"
        " 'federal legislation ¦')",
        (slug,),
    )
    return con


def test_a_resolution_with_no_units_has_no_effective_date():
    con = _special_2003()
    assert index.fix_resolution_effective(con, lambda *a: None) == 1
    got = dict(con.execute("SELECT id, COALESCE(effective_kind, '') || ' ' || COALESCE(effective_date, '') FROM acts"))
    assert got == {18052: " ", 18053: "emergency 2004-03-13", 18054: "general 2004-03-13"}


def test_get_bills_titles_an_enacted_bill_from_its_act_and_drops_a_trailing_bar():
    rows = {b["bill"]: b for b in store.get_bills(_special_2003(), "46th-legislature-2nd-special-session")["result"]["bills"]}
    assert (rows["HB2019"]["title"], rows["HB2019"]["title_source"]) == ("correctional facilities", "act_title")
    assert rows["SCR1001"]["title_source"] == "act_title" and rows["SCR1001"]["outcome"] == "filed"
    assert rows["SCM1001"]["title"] == "federal legislation"


def test_search_pages_sections_acts_and_messages_with_offset():
    con = _mem()
    for i in range(5):
        con.execute(
            "INSERT INTO fts_sections (section, compilation_year, heading, body) VALUES (?, 2025, 'h', ?)",
            (f"13-{3601 + i}", "domestic violence " * (i + 1)),
        )
        con.execute("INSERT INTO fts_acts (act_id, unit_id, year, text) VALUES (?, NULL, 2023, 'domestic violence')", (i,))
        con.execute("INSERT INTO acts (id, session_slug, year, kind, path) VALUES (?, 's', 2023, 'act', ?)", (i, f"p{i}"))
    one = store.search(con, "domestic violence", "sections", limit=2)["result"]["sections"]
    two = store.search(con, "domestic violence", "sections", limit=2, offset=2)["result"]["sections"]
    assert len(one) == len(two) == 2 and not {r["section"] for r in one} & {r["section"] for r in two}
    acts = [store.search(con, "domestic violence", "acts", limit=2, offset=o)["result"]["acts"] for o in (0, 2, 4)]
    assert [len(a) for a in acts] == [2, 2, 1] and len({r["act_id"] for a in acts for r in a}) == 5
    # past the last row holding both words: an empty page, not a search for either word
    end = store.search(con, "domestic violence", "sections", limit=2, offset=10)
    assert end["result"]["sections"] == [] and not any(c.get("matched") == "any term" for c in end["caveats"])
    # a search no row holds every word of pages through the rows holding any of them
    con.execute("INSERT INTO fts_sections (section, compilation_year, heading, body) VALUES ('13-1', 2025, 'h', 'violence')")
    anyp = [store.search(con, "violence zebra", "sections", limit=3, offset=o) for o in (0, 3)]
    assert [len(p["result"]["sections"]) for p in anyp] == [3, 3]
    assert all(any(c.get("matched") == "any term" for c in p["caveats"]) for p in anyp)


def test_candidate_filings_by_district_say_which_map_and_office_group_keeps_one():
    con = _mem()
    for office, who in [("State Senator", "A"), ("State Representative", "B"), ("U.S. Representative in Congress", "C"),
                        ("U.S. Representative", "D")]:  # fmt: skip
        con.execute(
            "INSERT INTO candidate_filings (year, election, office, district, candidate, kind) VALUES (2024, 'primary', ?, 4, ?,"
            " 'nomination')",
            (office, who),
        )
    r = store.get_candidate_filings(con, district=4)
    [amb] = [c["text"] for c in r["caveats"] if c["code"] == "ambiguous"]
    assert "legislative district 4" in amb and "congressional district 4" in amb and "`" not in amb
    leg = store.get_candidate_filings(con, district=4, office_group="legislature")
    assert [x["candidate"] for x in leg["result"]] == ["B", "A"] and not any(c["code"] == "ambiguous" for c in leg["caveats"])
    us = store.get_candidate_filings(con, district=4, office_group="congress")
    assert sorted(x["candidate"] for x in us["result"]) == ["C", "D"]
    assert store.get_candidate_filings(con, district=4, office_group="county")["caveats"][0]["code"] == "not_found"
    # one office given: no caveat, the rows as before
    assert not any(c["code"] == "ambiguous" for c in store.get_candidate_filings(con, district=4, office="Senator")["caveats"])


def test_a_citing_section_matched_only_in_an_old_snapshot_says_its_year():
    con = _mem()
    # 43-1082 held another section in 2004, which cited 42-5061; the 2026 section of that number does not
    for vid, sec, year in [(1, "43-1082", 2004), (2, "43-1082", 2026), (3, "43-1021", 2026)]:
        con.execute(
            "INSERT INTO section_versions (id, section, compilation_year, version, heading, path) VALUES (?, ?, ?, 1, 'h', ?)",
            (vid, sec, year, f"p{vid}"),
        )
    for vid in (1, 3):
        con.execute(
            "INSERT INTO cites (kind, source_id, section, form, context) VALUES ('section_version', ?, '42-5061', 'x', 'y')",
            (vid,),
        )
    r = store.get_citations(con, "42-5061", kind="sections")
    rows = {x["citing_section"]: x for x in r["result"]["sections"]}
    assert (rows["43-1082"]["snapshot_year"], rows["43-1082"]["newest_snapshot_year"]) == (2004, 2026)
    assert "snapshot_year" not in rows["43-1021"]
    [said] = [c["text"] for c in r["caveats"] if c["code"] == "snapshot_gap" and "older snapshot" in c["text"]]
    assert said.startswith("1 citing section (43-1082) cites it only in an older snapshot") and "`" not in said
    # bounded to 2010, 2004 is that section's newest: nothing to say
    r = store.get_citations(con, "42-5061", kind="sections", year_to=2010)
    assert all("snapshot_year" not in x for x in r["result"]["sections"])


def test_a_fiscal_note_s_text_has_no_underline_marks():
    import zlib

    con = _mem()
    body = "Local government ++4 or fewer units++ $0 ++(5,827,900)++"
    con.execute(
        "INSERT INTO fiscal_notes (session_slug, year, bill, title, revised, body_z) VALUES ('s', 1997, 'HB2049', 't', 0, ?)",
        (zlib.compress(body.encode()),),
    )
    [r] = store.get_fiscal_notes(con, "HB2049", 1997)["result"]
    assert r["text"] == "Local government 4 or fewer units $0 (5,827,900)"


def test_get_act_by_the_act_id_a_vote_row_carries():
    con = _act_db()
    by_id = store.get_act(con, act_id=24951)
    assert by_id == store.get_act(con, 2023, chapter="204")
    assert store.get_act(con, act_id=1)["caveats"][0]["code"] == "not_found"
    assert store.get_act(con)["caveats"][0]["code"] == "not_found"


def test_get_person_leaves_out_committees_and_citations_on_request(synthetic_index):
    con = store.open_db(synthetic_index[0])
    key = con.execute("SELECT key FROM persons LIMIT 1").fetchone()[0]
    full = store.get_person(con, key)
    trim = store.get_person(con, key, include_committees=False, include_citations=False)
    assert "committees" in full["result"] and "citations" in full["result"]
    assert set(full["result"]) - set(trim["result"]) == {"committees", "citations"}
    assert trim["result"]["terms"] == full["result"]["terms"] and trim["result"]["offices"] == full["result"]["offices"]


@needs_dist
def test_get_person_without_committees_on_a_real_person(dist):
    full = store.get_person(dist, "lesko-debbie-49-house")
    assert full["result"]["committees"]
    trim = store.get_person(dist, "lesko-debbie-49-house", include_committees=False, include_citations=False)
    assert "committees" not in trim["result"] and "citations" not in trim["result"]
    assert trim["result"]["terms"] == full["result"]["terms"]


def test_find_person_with_a_low_limit_counts_every_match_and_says_persons_are_cut():
    con = _mem()
    rows = [(1, 1923, "John Smith", 1), (2, 1925, "John Smith", 1), (3, 1961, "Ann Smith", 2), (4, 2001, "Bo Smith", 3)]
    for mid, year, name, pid in rows:
        con.execute(
            "INSERT INTO members (id, session_slug, year, chamber, name, surname_key, name_key) VALUES (?, ?, ?, 'house', ?,"
            " 'smith', ?)",
            (mid, f"s{year}", year, name, name.lower()),
        )
        con.execute("INSERT OR IGNORE INTO persons (id, key, name) VALUES (?, ?, ?)", (pid, f"p{pid}", name))
        con.execute("INSERT INTO person_members (member_id, person_id) VALUES (?, ?)", (mid, pid))
    whole = store.find_person(con, "smith")
    assert not [c for c in whole["caveats"] if c["code"] == "truncated"]
    cut = store.find_person(con, "smith", limit=2)
    assert len(cut["result"]["members"]) == 2 and len(cut["result"]["persons"]) == 1
    assert cut["result"]["summary"] == whole["result"]["summary"]
    assert whole["result"]["summary"]["sessions_as_member"] == 4 and whole["result"]["summary"]["last_year"] == 2001
    said = [c["text"] for c in cut["caveats"] if c["code"] == "truncated"]
    assert any(t.startswith("3 persons match the name; the 1 listed") for t in said)


def _committees_db() -> sqlite3.Connection:
    con = _mem()
    seats = [
        ("51st-legislature-1st-regular-session", 2013, "house", "Ways and Means", "chair", "Debbie Lesko", "lesko"),
        ("51st-legislature-1st-regular-session", 2013, "house", "Ways and Means", "vice chair", "Tom Forese", "forese"),
        ("52nd-legislature-1st-regular-session", 2015, "senate", "Finance", "chair", "Debbie Lesko", "lesko"),
        ("52nd-legislature-1st-regular-session", 2015, "senate", "Finance", "member until 2015-03-01", "Ann Lesko", "lesko"),
    ]
    for slug, year, chamber, committee, role, name, sur in seats:
        con.execute(
            "INSERT INTO committees (session_slug, year, chamber, committee, role, name, surname_key, name_key, source, as_of)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'src', '2013-02-01')",
            (slug, year, chamber, committee, role, name, sur, name.lower()),
        )
    con.execute("INSERT INTO persons (id, key, name) VALUES (1, 'lesko-debbie-49-house', 'Debbie Lesko')")
    for mid, slug, year, chamber, leg in [(1, "51st-legislature-1st-regular-session", 2013, "house", 51),
                                          (2, "52nd-legislature-1st-regular-session", 2015, "senate", 52)]:  # fmt: skip
        con.execute(
            "INSERT INTO members (id, session_slug, year, chamber, name, surname_key, name_key) VALUES (?, ?, ?, ?,"
            " 'Debbie Lesko', 'lesko', 'debbie lesko')",
            (mid, slug, year, chamber),
        )
        con.execute("INSERT INTO person_members (member_id, person_id, legislature) VALUES (?, 1, ?)", (mid, leg))
    return con


def test_get_committees_by_years_person_and_role_and_the_gaps_note_once():
    con = _committees_db()
    r = store.get_committees(con, 2013)
    assert r["coverage"]["committee_gaps"] == store.COMMITTEE_GAPS
    assert not any(c["text"] == store.COMMITTEE_GAPS for c in r["caveats"])  # once, in coverage
    assert "filtered" not in r["coverage"]
    both = store.get_committees(con, year_from=2013, year_to=2016)
    assert [c["session_slug"][:4] for c in both["result"]["committees"]] == ["51st", "52nd"]
    mine = store.get_committees(con, person_id="lesko-debbie-49-house")
    assert [m["name"] for c in mine["result"]["committees"] for m in c["members"]] == ["Debbie Lesko", "Debbie Lesko"]
    assert mine["coverage"]["filtered"] == {"person_id": "lesko-debbie-49-house"}
    chairs = store.get_committees(con, year_from=2013, role="chair")
    assert {m["role"] for c in chairs["result"]["committees"] for m in c["members"]} == {"chair"}  # not "vice chair"
    members = store.get_committees(con, 2015, role="member")
    assert [m["role"] for c in members["result"]["committees"] for m in c["members"]] == ["member until 2015-03-01"]
    assert store.get_committees(con)["caveats"][0]["code"] == "not_found"
    assert store.get_committees(con, person_id="nobody")["result"] is None


def test_get_bills_flag_keeps_the_acts_flagged_with_their_signature_facts():
    con = _mem()
    slug = "45th-legislature-1st-regular-session"
    con.execute("INSERT INTO sessions (slug, year) VALUES (?, 2001)", (slug,))
    acts = [(1, "123", "HB2111", 1, None, "general", None),
            (2, "124", "HB2112", 0, "2001-04-01", "general", "The act prints an emergency clause, but the journal ..."),
            (3, "125", "HB2113", 0, "2001-04-02", "general", None)]  # fmt: skip
    for aid, ch, bill, wos, signed, ek, note in acts:
        con.execute(
            "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, path, without_signature, signed_date, effective_kind,"
            " effective_note) VALUES (?, ?, 2001, 'act', ?, ?, ?, ?, ?, ?, ?)",
            (aid, slug, ch, bill, f"p{aid}", wos, signed, ek, note),
        )
    plain = store.get_bills(con, 2001)
    assert len(plain["result"]["bills"]) == 3 and "without_signature" not in plain["result"]["bills"][0]
    r = store.get_bills(con, 2001, flag="without_signature")
    assert [(b["bill"], b["without_signature"], b["signed_date"]) for b in r["result"]["bills"]] == [("HB2111", True, None)]
    assert r["coverage"]["filtered"]["flag"] == "without_signature"
    r = store.get_bills(con, 2001, flag="emergency_disputed")
    assert [(b["bill"], b["signed_date"]) for b in r["result"]["bills"]] == [("HB2112", "2001-04-01")]
    assert store.get_bills(con, 2001, flag="vetoed")["caveats"][0]["code"] == "not_found"


def test_coverage_session_rows_alone_and_recesses_none_recorded_said(synthetic_index, tmp_path):
    import shutil

    db = tmp_path / "copy.sqlite"
    shutil.copy(synthetic_index[0], db)
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    con.execute("INSERT OR IGNORE INTO sessions (slug, year) VALUES ('56th-legislature-9th-special-session', 2023)")
    slugs = [r[0] for r in con.execute("SELECT slug FROM sessions WHERE year = 2023 ORDER BY slug")]
    assert len(slugs) > 1
    con.execute("INSERT INTO session_recesses VALUES (?, '2023-03-01', '2023-03-08', 'a test')", (slugs[0],))
    con.commit()
    full = store.coverage(con, session="2023", recesses=True)
    rows = {r["slug"]: r for r in full["result"]["sessions"]["rows"]}
    assert rows[slugs[0]]["recesses"] == [{"began": "2023-03-01", "ended": "2023-03-08", "note": "a test"}]
    held_none = [s for s in rows if s != slugs[0]]
    assert all(rows[s]["recesses"] == [] for s in held_none)
    said = [c for c in full["caveats"] if c["code"] == "parser_recall" and c.get("sessions")]
    assert held_none and said and said[0]["sessions"] == held_none
    assert "not recorded" in said[0]["text"] and "`" not in said[0]["text"]
    alone = store.coverage(con, session="2023", recesses=True, summary=False)
    assert set(alone["result"]) == {"sessions"} and alone["result"]["sessions"]["rows"] == full["result"]["sessions"]["rows"]
    assert alone["caveats"] == said
    t = store.coverage(con, session="2023", timeline=True, summary=False)
    assert set(t["result"]) == {"sessions", "timeline"}
    assert store.coverage(con, summary=False)["caveats"][0]["code"] == "not_found"


def test_election_results_trim_coverage_and_district_figures_on_request():
    import json

    con = _mem()
    for year, election, cand in [(2018, "2018 General", "A"), (2020, "2020 General", "B")]:
        con.execute(
            "INSERT INTO election_results (session_slug, year, election, election_year, office, district, candidate, votes)"
            " VALUES ('s', ?, ?, ?, 'State Senator', 4, ?, 10)",
            (year + 1, election, year, cand),
        )
    full = store.get_election_results(con, year=2018)
    assert set(full["coverage"]["elections"]) == {"2018", "2020"}
    trim = store.get_election_results(con, year=2018, include_coverage=False)
    assert trim["coverage"]["elections"] == {"2018": ["2018 General"]} and trim["result"] == full["result"]
    assert set(trim["coverage"]["election_parts"]) <= {"2018 General"}
    nulls = {"deviation": None, "competitiveness_dem_pct": None, "pres_2016_dem_pct": None}
    real = {"deviation": 5915, "competitiveness_dem_pct": 40.1, "pres_2016_dem_pct": 38.0}
    for m, first, last, figures in [("tiger-2012", 2012, 2020, nulls), ("irc-2022", 2022, 2030, real)]:
        con.execute(
            "INSERT INTO districts (map, kind, district, first_year, last_year, figures, counties, source)"
            " VALUES (?, 'legislative', 4, ?, ?, ?, '{}', 'src')",
            (m, first, last, json.dumps(figures)),
        )
    old = store.get_district(con, 4, year=2015)
    assert old["result"]["figures"]["recounted_on_2012_lines"] == {"competitiveness_dem_pct": None, "pres_2016_dem_pct": None}
    assert "figures" not in store.get_district(con, 4, year=2015, include_figures=False)["result"]
    new = store.get_district(con, 4, include_figures=False)
    assert new["result"]["figures"] == store.get_district(con, 4)["result"]["figures"]


@needs_dist
def test_get_citations_marks_43_1082_at_its_old_year(dist):
    r = store.get_citations(dist, "42-5061", kind="sections")
    row = next(x for x in r["result"]["sections"] if x["citing_section"] == "43-1082")
    assert row["snapshot_year"] == row["compilation_year"] < row["newest_snapshot_year"]


@needs_dist
def test_changes_only_on_the_real_hb2156_approp_amendment(dist):
    rows = store.get_amendments(dist, "HB2156", 2022, text=False)["result"]
    assert all("99-514" not in x["cites"] for x in rows)
    changed = store.get_amendments(dist, "HB2156", 2022, text=False, changes_only=True)["result"]
    approp = next(x for x in changed if x["committee"] == "APPROP")
    assert {"41-1517", "42-1122", "43-1082", "43-1165"} <= set(approp["cites"]) and len(approp["cites"]) < 20


def test_find_person_finds_the_nickname_a_roster_prints_beside_the_name():
    # the rosters print 'Russell "Rusty" Bowers' and 'Burns, Robert “Bob”'; their keys drop the nickname
    con = _mem()
    rows = [(1, 2019, 'Russell "Rusty" Bowers', "russell bowers", "bowers", 1),
            (2, 2015, "Burns, Robert “Bob”", "robert burns", "burns", 2),
            (3, 2015, "Robert Meza", "robert meza", "meza", 3)]  # fmt: skip
    for mid, year, name, key, sur, pid in rows:
        con.execute(
            "INSERT INTO members (id, session_slug, year, chamber, name, surname_key, name_key) VALUES (?, ?, ?, 'house', ?,"
            " ?, ?)",
            (mid, f"s{year}", year, name, sur, key),
        )
        con.execute("INSERT INTO persons (id, key, name) VALUES (?, ?, ?)", (pid, f"p{pid}", name))
        con.execute("INSERT INTO person_members (member_id, person_id) VALUES (?, ?)", (mid, pid))
    for query, want in [("Rusty Bowers", ['Russell "Rusty" Bowers']), ("Bob Burns", ["Robert “Bob” Burns"]),
                        ("Russell Bowers", ['Russell "Rusty" Bowers']), ("Bob Meza", [])]:  # fmt: skip
        got = store.find_person(con, query)["result"]
        assert [m["name"] for m in got["members"]] == want, query
        assert len(got["persons"]) == len(want)


def test_a_measure_asked_under_its_election_year_is_found_in_the_next_years_volume():
    # Proposition 207 of the 2020 election is printed with the 2021 Session Laws
    con = _mem()
    con.execute("INSERT INTO sessions (slug, year, session) VALUES ('55r1', 2021, 'Regular')")
    con.executemany(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, title_text) VALUES (?, '55r1', 2021, 'measure', ?, ?, ?)",
        [(1, "PROP-207", "a/207.md", "THE SMART AND SAFE ARIZONA ACT"), (2, "PROP-101", "a/101.md", "A MEASURE")],
    )
    con.executemany(
        "INSERT INTO ballot_measures (session_slug, year, number, election) VALUES ('55r1', 2021, ?, ?)",
        [(207, "2020 General"), (101, "2018 General")],
    )
    got = store.get_act(con, 2020, "PROP-207", lists=False)
    assert got["result"]["id"] == 1
    assert got["caveats"][0]["code"] == "redirected" and "filed under the 2021 volume" in got["caveats"][0]["text"]
    # the next year's measure of the number is another election's: not it
    assert store.get_act(con, 2020, "PROP-101", lists=False)["result"] is None
    # asked under the volume's own year, no caveat
    assert not [c for c in store.get_act(con, 2021, "PROP-207", lists=False)["caveats"] if c["code"] == "redirected"]


def test_a_section_with_no_snapshot_says_from_which_year_compilations_are_held():
    # 1997's compilation holds 413 sections, 1998's 9,800: "captured from 1999 on" was wrong
    con = _mem()
    con.executemany("INSERT INTO compilations (year, section_files, titles) VALUES (?, ?, ?)", [(1997, 413, 3), (1998, 9800, 30)])
    con.execute("INSERT INTO sessions (slug, year, session) VALUES ('44r1', 1999, 'Regular')")
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, title_text) VALUES (1, '44r1', 1999, 'act', '5', 'a/5.md', 'AN ACT')"
    )
    con.execute("INSERT INTO act_sections (act_id, action, section, act_section) VALUES (1, 'repeal', '9-1411', '1')")
    [c] = [c for c in store.get_section_history(con, "9-1411")["caveats"] if c["code"] == "no_snapshot"]
    assert "compilations are captured from 1997 on" in c["text"] and "1999" not in c["text"]


@pytest.mark.parametrize("typed", ["130", "ch. 130", "Chapter 130", "CHAPTER-130", "Ch 130", "ch.130"])
def test_a_chapter_is_read_whatever_word_is_typed_before_it(typed):
    assert store._chapter_param(typed) == "130"


def test_a_chapter_named_by_its_measure_or_resolution_keeps_its_name():
    assert store._chapter_param("prop-207") == "PROP-207" and store._chapter_param("HCR-2004") == "HCR-2004"


@pytest.mark.parametrize("typed", ["13–3601", "13—3601", "13−3601", "A.R.S. § 13‑3601", "13-3601"])
def test_a_section_number_typed_with_a_dash_for_its_hyphen_is_read(typed):
    # an en dash, an em dash, a minus sign and a non-breaking hyphen, as pasted from a document
    assert store.normalize_section(typed) == "13-3601"


def test_a_section_asked_before_its_first_snapshot_says_where_its_number_began():
    # 32-1831 was added by Laws 2000, ch. 176, sec. 8; 3-2084 was 24-633.01 until Laws 1990, ch. 374 renumbered it
    con = _mem()
    con.executemany("INSERT INTO sessions (slug, year, session) VALUES (?, ?, 'Regular')", [("44r2", 2000), ("39r2", 1990)])
    con.executemany(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, title_text, effective_date) VALUES (?, ?, ?, 'act', ?, ?, 'AN ACT', ?)",
        [(1, "44r2", 2000, "176", "a/176.md", "2000-07-18"), (2, "39r2", 1990, "374", "a/374.md", "1990-09-27")],
    )
    con.executemany(
        "INSERT INTO act_sections (act_id, action, section, act_section, new_number) VALUES (?, ?, ?, ?, ?)",
        [(1, "add", "32-1831", "8", None), (2, "renumber", "24-633.01", "230", "3-2084")],
    )
    con.executemany(
        "INSERT INTO compilations (year, section_files, titles) VALUES (?, 1, 1)", [(y,) for y in (1997, 1998, 1999, 2000)]
    )
    con.executemany(
        "INSERT INTO sections (section, title, snapshot_years) VALUES (?, ?, ?)",
        [("32-1831", 32, "[2000, 2001]"), ("3-2084", 3, "[1999]")],
    )
    [c] = store.get_section(con, "32-1831", compilation_year=1998)["caveats"]
    assert c["text"].endswith("Per get_section_history, 32-1831 was added by Laws 2000, ch. 176, § 8, effective 2000-07-18.")
    [c] = store.get_section(con, "3-2084", compilation_year=1997)["caveats"]
    assert "3-2084 was 24-633.01 until Laws 1990, ch. 374, § 230 renumbered it" in c["text"]
    # asked between snapshots, no pointer
    con.execute("UPDATE sections SET snapshot_years = '[2000, 2004]' WHERE section = '32-1831'")
    [c] = store.get_section(con, "32-1831", compilation_year=2002)["caveats"]
    assert "Per get_section_history" not in c["text"]


def test_a_number_repealed_after_it_began_gets_no_pointer():
    # Laws 1977, ch. 142, sec. 99 renumbered 13-201 as 13-3601; Laws 1978, ch. 201 repealed "sections 13-3601 and
    # 13-3602 ... as transferred and renumbered by Laws 1977, chapter 142": the 13-3601 compiled later began again by
    # an act the history does not hold, so "was 13-201" would describe another section
    con = _mem()
    con.executemany("INSERT INTO sessions (slug, year, session) VALUES (?, ?, 'Regular')", [("33r1", 1977), ("33r2", 1978)])
    con.executemany(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, title_text, effective_date) VALUES (?, ?, ?, 'act', ?, ?, 'AN ACT', ?)",
        [(1, "33r1", 1977, "142", "a/142.md", "1977-10-01"), (2, "33r2", 1978, "201", "a/201.md", "1978-10-01")],
    )
    con.executemany(
        "INSERT INTO act_sections (act_id, action, section, act_section, new_number) VALUES (?, ?, ?, ?, ?)",
        [(1, "renumber", "13-201", "99", "13-3601"), (2, "repeal", "13-3601", "224", None)],
    )
    con.executemany("INSERT INTO compilations (year, section_files, titles) VALUES (?, 1, 1)", [(y,) for y in (1997, 1998)])
    con.execute("INSERT INTO sections (section, title, snapshot_years) VALUES ('13-3601', 13, '[1998]')")
    [c] = store.get_section(con, "13-3601", compilation_year=1997)["caveats"]
    assert "Per get_section_history" not in c["text"]


def test_seats_of_1969_count_each_maricopa_subdistrict_not_the_district_as_one_seat():
    """1969: District 8 (Maricopa) elects 15 senators, one per lettered subdistrict (Laws 1969 pp. 26-27: "8-H Senator
    Orme Lewis, Jr.", "8-I Senator Somers White"). Orme Lewis resigned (succeeded by Howard S. Baldwin) and Isabel
    Burgess, appointed in 8-E, resigned too; neither is a district's surplus member, so each holds a seat: 30
    senators (R17 D13) as get_legislature gives, not 28."""
    con = _mem()
    slug = "29th-legislature-1st-regular-session"
    con.execute("INSERT INTO sessions (slug, year) VALUES (?, 1969)", (slug,))
    senators = [(d, None, f"Senator {d}", "D" if d % 2 else "R") for d in range(1, 8)] + [
        (7, "7-A", "Pima A", "D"),
        (8, "8-E", "Isabel Burgess", "R", "replacing John C. Pritzlaif; resigned; succeeded by Sandra O'Connor"),
        (8, "8-H", "Orme Lewis Jr", "R", "resigned; succeeded by Howard S. Baldwin"),
        (8, "8-I", "Somers White", "R"),
        (8, "8-J", "Senator J", "D"),
    ]
    for i, (district, sub, name, party, *note) in enumerate(senators, 1):
        notes = "; ".join(filter(None, [f"subdistrict {sub}" if sub else None, *note])) or None
        con.execute(
            "INSERT INTO members (id, session_slug, year, chamber, name, party, district, note, surname_key, name_key)"
            " VALUES (?, ?, 1969, 'senate', ?, ?, ?, ?, ?, ?)",
            (i, slug, name, party, district, notes, name.split()[-1].lower(), name.lower()),
        )
    seats = store._seats(con, slug)["senate"]
    assert sum(seats.values()) == len(senators) and seats["R"] == 6


def test_the_2012_cd8_special_was_held_on_the_2002_lines_and_held_maps_name_their_kind():
    """The 2012 Special Primary (April) and Special (June) for Congressional District 8 filled Gabrielle Giffords's seat
    in the Congress elected in 2010 on the 2002 lines; the 2012 primary and general used the 2012 map. A held map
    used for both kinds (tiger-2002) is listed once per kind, labelled."""
    con = _mem()
    for m, kind, first, last in [("tiger-2002", "congressional", 2002, 2010), ("tiger-2002", "legislative", 2004, 2010),
                                 ("tiger-2012", "congressional", 2012, 2020)]:  # fmt: skip
        for d in (7, 8):
            con.execute(
                "INSERT INTO districts (map, kind, district, first_year, last_year, figures, counties, source)"
                " VALUES (?, ?, ?, ?, ?, '{}', '{}', 'src')",
                (m, kind, d, first, last),
            )
    for election in ("2012 Special Primary", "2012 Special", "2012 General"):
        con.execute(
            "INSERT INTO election_results (session_slug, year, election, election_year, office, district, candidate)"
            " VALUES ('s', 2013, ?, 2012, 'U.S. Representative in Congress', 8, 'Ron Barber')",
            (election,),
        )
    r = store.get_district(con, 8, kind="congressional", election_year=2012)
    assert r["coverage"]["map"] == "tiger-2012"
    said = [c["text"] for c in r["caveats"] if "Special" in c["text"]]
    assert said == [
        "The 2012 Special Primary and 2012 Special elections for District 8 filled the seat of the Congress elected in "
        "2010, on the earlier lines (the tiger-2002 map: election_year=2010), not on this map, which the 2012 primary "
        "and general used."
    ]
    assert not [
        c for c in store.get_district(con, 7, kind="congressional", election_year=2012)["caveats"] if "Special" in c["text"]
    ]
    assert not [
        c for c in store.get_district(con, 8, kind="congressional", election_year=2010)["caveats"] if "Special" in c["text"]
    ]
    held = store.get_district(con, 8, election_year=1990)["coverage"]["maps"]
    assert [(x["map"], x["kind"]) for x in held][:2] == [("tiger-2002", "congressional"), ("tiger-2002", "legislative")]


def test_a_bill_s_later_fiscal_notes_say_their_version_and_whether_they_cost_an_amended_bill():
    """1998 HB2547: hb2547.htm (As Introduced), hb2547a.htm (As Amended by GOVOP), hb2547c.htm (a JLBC memo, "FISCAL
    IMPACT OF HB 2547 FLOOR AMENDMENT", no status): versions None, "a", "c", in that order; the last two amended. A
    description's "the bill as amended" is not a status."""
    import zlib

    con = _mem()
    notes = [
        # an engrossed note's description citing the earlier note (2026 SB1116R) is not its status
        ("hb2547.htm", "As Introduced", "Description We published a Fiscal Note for the bill As Amended by GOVOP"),
        ("hb2547a.htm", "As Amended by GOVOP", "Description"),
        ("hb2547c.htm", None, "FISCAL IMPACT OF HB 2547 FLOOR AMENDMENT"),
    ]
    for file, status, body in notes:
        con.execute(
            "INSERT INTO fiscal_notes (session_slug, year, bill, title, status, revised, body_z, file)"
            " VALUES ('s', 1998, 'HB2547', 't', ?, 0, ?, ?)",
            (status, zlib.compress(body.encode()), file),
        )
    got = store.get_fiscal_notes(con, "HB2547", 1998, text=False)["result"]
    assert [(r["file"], r["version"], r["amended"], r["revised"]) for r in got] == [
        ("hb2547.htm", None, False, False), ("hb2547a.htm", "a", True, False), ("hb2547c.htm", "c", True, False),
    ]  # fmt: skip
    assert [store._note_version(f) for f in ("SB1214R.DOCX.pdf", "sb1531 revised.doc.htm", "hb2819(2).doc.pdf",
                                             "sb1011..doc.htm", "hb 2268.doc.pdf")] == ["r", "revised", "2", None, None]  # fmt: skip


def test_a_later_act_that_restates_an_earlier_acts_change_with_another_date_is_shown_beside_it():
    """Laws 1997 ch. 220 sec. 59 renumbered 8-271 as 8-351 (in force 1997-07-21, the general date); 1997 2nd special
    session ch. 4 sec. 44 amended that section and renumbered it again from 1998-07-01. The earlier event keeps its date
    as enacted and gains the later act and its date as amended; the later event says what it restates; one caveat."""
    con = _mem()
    con.executemany(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, effective_date, effective_kind, path)"
        " VALUES (?, ?, 1997, 'act', ?, ?, ?, 'p' || ?1)",
        [(1, "43rd-legislature-1st-regular-session", "220", "1997-07-21", "general"),
         (2, "43rd-legislature-2nd-special-session", "4", "1997-12-19", "general")],
    )  # fmt: skip
    con.executemany(
        "INSERT INTO act_sections (act_id, act_section, action, section, new_number, target_kind, eff_kind, eff_date,"
        " target_year, target_chapter, target_section, target_act_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(1, "59", "renumber", "8-271", "8-351", "ars", None, None, None, None, None, None),
         (2, "44", "amend", None, None, "session_law", "retroactive", None, 1997, "220", "59", 1),
         (2, "44", "renumber", "8-271", "8-351", "ars", "stated", "1998-07-01", None, None, None, None)],
    )  # fmt: skip
    got = store.get_section_history(con, "8-351")
    first, later = [e for e in got["result"]["events"] if e["action"] == "renumber_in"]
    assert (first["chapter"], first["effective"]) == ("220", "1997-07-21")
    assert first["amended_by"]["chapter"] == "4" and first["amended_by"]["act_section"] == "44"
    assert first["effective_as_amended"] == {"date": "1998-07-01", "kind": "stated"}
    assert later["restates"]["chapter"] == "220" and later["restates"]["act_section"] == "59"
    assert "amended_by" not in later and "restates" not in first
    (said,) = [c["text"] for c in got["caveats"] if "made its change again" in c["text"]]
    assert "the date as enacted" in said and "the date as amended" in said and "_" not in said


def test_a_section_its_adding_act_also_repeals_later_says_so_after_added():
    # Laws 2006, ch. 358 added 15-817 to 15-817.07 and repealed them from 2011-07-01: "was added by" alone reads as
    # a section still in force; no snapshot holds them
    con = _mem()
    con.executemany("INSERT INTO sessions (slug, year, session) VALUES (?, ?, 'Regular')", [("47r2", 2006), ("57r1", 2025)])
    con.executemany(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, title_text, effective_date) VALUES (?, ?, ?, 'act', ?, ?, 'AN ACT', ?)",
        [(1, "47r2", 2006, "358", "a/358.md", "2006-09-21"), (2, "57r1", 2025, "9", "a/9.md", "2025-09-26")],
    )
    con.executemany(
        "INSERT INTO act_sections (act_id, action, section, act_section, eff_kind, eff_date) VALUES (?, ?, ?, ?, ?, ?)",
        [
            (1, "add", "15-817", "1", "general", "2006-09-21"),
            (1, "repeal", "15-817", None, "stated", "2011-07-01"),
            (1, "add", "15-818", "2", "general", "2006-09-21"),
            (1, "repeal", "15-818", "3", "stated", "2999-01-01"),
            (1, "add", "15-819", "4", "general", "2006-09-21"),
            (1, "repeal", "15-819", "5", "stated", "2011-07-01"),
            (2, "amend", "15-819", "1", "general", "2025-09-26"),
            (1, "add", "15-820", "6", "general", "2006-09-21"),
            (1, "repeal", "15-820", "6", "general", "2006-09-21"),
        ],
    )
    con.execute("INSERT INTO compilations (year, section_files, titles) VALUES (2024, 1, 1)")
    con.executemany(
        "INSERT INTO sections (section, title, snapshot_years) VALUES (?, 15, '[]')",
        [("15-817",), ("15-818",), ("15-819",), ("15-820",)],
    )

    def text(sec):
        [c] = store.get_section(con, sec)["caveats"]
        return c["text"]

    added = " Per get_section_history, {} was added by Laws 2006, ch. 358, § {}, effective 2006-09-21"
    assert text("15-817").endswith(added.format("15-817", 1) + "; the same act repealed it from 2011-07-01.")
    # a date still to come reads as one
    assert text("15-818").endswith(added.format("15-818", 2) + "; the same act repeals it from 2999-01-01.")
    # amended by another act after the sunset's date: the sunset was put off, so no clause
    assert text("15-819").endswith(added.format("15-819", 4) + ".")
    # repealed on the day it was added (a repeal and re-add): no clause
    assert text("15-820").endswith(added.format("15-820", 6) + ".")
    # a snapshot holds the section: asked before it, no clause
    con.execute("UPDATE sections SET snapshot_years = '[2024]' WHERE section = '15-817'")
    [c] = store.get_section(con, "15-817", compilation_year=2003)["caveats"]
    assert c["text"].endswith(added.format("15-817", 1) + ".")


def _recodified_title_15() -> sqlite3.Connection:
    # Laws 1981, ch. 1 repealed title 15 except chapter 9, article 4 and added a new title 15; the index holds the repeal
    # as a title-only row with no basis, which alone could be a chapter the OCR lost: the act's own title says it all
    con = _mem()
    con.executemany(
        "INSERT INTO sessions (slug, year, session) VALUES (?, ?, 'Regular')", [("29r2", 1970), ("35r1", 1981), ("47r2", 2006)]
    )
    con.executemany(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, title_text, effective_date) VALUES (?, ?, ?, 'act', ?, ?, ?, ?)",
        [
            (1, "29r2", 1970, "204", "a/204.md", "AN ACT relating to schools", "1970-05-01"),
            (2, "35r1", 1981, "1", "a/1.md", "AN ACT relating to education; providing a new education code; repealing "
             "title 15, Arizona Revised Statutes, except chapter 9, article 4; amending the Arizona Revised Statutes by "
             "adding a new title 15", "1981-07-25"),
            (3, "47r2", 2006, "358", "a/358.md", "AN ACT relating to schools", "2006-09-21"),
            (4, "35r1", 1981, "2", "a/2.md", "AN ACT relating to water", "1981-07-25"),
            (5, "35r1", 1981, "142", "a/142.md", "AN ACT relating to schools", "1981-07-25"),
        ],
    )  # fmt: skip
    con.executemany(
        "INSERT INTO act_sections (act_id, action, section, act_section, scope_title, target_kind) VALUES (?, ?, ?, ?, ?, 'ars')",
        [
            (1, "amend", "15-817", "34", None), (2, "repeal", None, "1", "15"), (3, "add", "15-817", "1", None),
            (1, "amend", "15-931", "35", None), (3, "add", "15-931", "2", None),
            (1, "amend", "45-817", "36", None), (4, "repeal", None, "9", "45"), (3, "add", "45-817", "3", None),
            (1, "amend", "15-1001", "37", None), (5, "amend", "15-1001", "1", None),
            (1, "amend", "15-201", "38", None), (2, "add", "15-201", "2", None),
            (1, "repeal", "15-211", "39", None), (3, "add", "15-211", "4", None),
        ],
    )  # fmt: skip
    con.execute("UPDATE acts SET effective_kind = 'conditional' WHERE id = 2")  # as the index holds 1979 ch. 209
    con.execute("INSERT INTO compilations (year, section_files, titles) VALUES (2024, 1, 1)")
    return con


def test_a_whole_title_repeal_the_act_s_own_title_states_parts_the_number_s_earlier_section():
    con = _recodified_title_15()
    got = store.get_section_history(con, "15-817")
    res = got["result"]
    assert [(e["year"], e["action"]) for e in res["events"]] == [(2006, "add")]
    [era] = res["reused_number_eras"]
    assert [(e["year"], e["action"]) for e in era["events"]] == [(1970, "amend"), (1981, "repeal")]
    assert "number_reused" in [c["code"] for c in got["caveats"]]
    # the part the repeal excepts (chapter 9, the hundreds of 15-931) has no repeal event and stays one era
    res = store.get_section_history(con, "15-931")["result"]
    assert [(e["year"], e["action"]) for e in res["events"]] == [(1970, "amend"), (2006, "add")]
    assert not res.get("reused_number_eras")
    # a title-only row whose act's title repeals no title (a chapter the OCR lost) is not a repeal of the section
    res = store.get_section_history(con, "45-817")["result"]
    assert [(e["year"], e["action"]) for e in res["events"]] == [(1970, "amend"), (2006, "add")]
    # repealed already in 1970: the title's repeal in 1981 is no second end
    [era] = store.get_section_history(con, "15-211")["result"]["reused_number_eras"]
    assert [(e["year"], e["action"]) for e in era["events"]] == [(1970, "repeal")]
    # amended after the repeal by another act ("as added by Laws 1981, chapter 1"): the recodifying act enacted it again
    res = store.get_section_history(con, "15-1001")["result"]
    assert [(e["year"], e["action"]) for e in res["events"]] == [(1970, "amend"), (1981, "amend")]
    # added by the recodifying act itself: a recodification renumbers, so the new section is not the one amended in 1970
    got = store.get_section_history(con, "15-201")
    res = got["result"]
    assert [(e["year"], e["action"]) for e in res["events"]] == [(1981, "add")]
    [era] = res["reused_number_eras"]
    assert [(e["year"], e["action"]) for e in era["events"]] == [(1970, "amend"), (1981, "repeal")]
    assert "number_reused" in [c["code"] for c in got["caveats"]]


@needs_dist
def test_the_recodified_titles_part_their_earlier_sections_where_the_heading_changed(dist):
    def eras(sec):
        return {e["until"]: e for e in store.get_section_history(dist, sec)["result"].get("reused_number_eras") or []}

    assert 1981 in [e["year"] for e in eras("15-817")[2006]["events"]]  # title 15 repealed 1981, 15-817 added 2006
    assert not eras("15-931")  # in the chapter 1981 ch. 1 excepted
    assert (
        eras("28-444")[1995]["reuse_shown_by"] == "printed and snapshot headings"
    )  # court forwarding a license, then computer storage
    assert 1979 not in eras("16-101")  # "Qualifications of registrant" before 1979 ch. 209 and after: the number carried over


@needs_dist
def test_an_amendment_as_added_by_the_add_of_its_own_year_goes_with_the_new_section(dist):
    # 15-1071: firearms training (1975), title 15 repealed 1981 (ch. 1), added again 1997 (ch. 4) and amended that year
    # by ch. 266 "as added by Laws 1997, chapter 4", which took effect first: the 1997 amendment is the new section's
    h = store.get_section_history(dist, "15-1071")["result"]
    assert [(e["year"], e["chapter"], e["action"]) for e in h["events"]] == [(1997, "266", "amend"), (1997, "4", "add")]
    (era,) = h["reused_number_eras"]
    assert (era["events"][-1]["year"], era["events"][-1]["action"]) == (1981, "repeal")
    assert all(e["year"] < 1997 for e in era["events"])


@needs_dist
def test_an_amendment_as_added_by_beside_a_repeal_and_add_in_one_act_parts_nothing(dist):
    # 16-911: 2016 ch. 79 repealed and added it (a rewrite, one section), and ch. 346 amended it "as added by" ch. 79
    h = store.get_section_history(dist, "16-911")["result"]
    assert not h.get("reused_number_eras")
    assert [(e["year"], e["chapter"], e["action"]) for e in h["events"]] == [
        (2014, "225", "add"),
        (2016, "346", "amend"),
        (2016, "79", "repeal"),
        (2016, "79", "add"),
        (2019, "163", "amend"),
    ]


@needs_dist
def test_a_version_only_repeal_parts_a_section_only_where_the_headings_show_it(dist):
    # 28-5709: 1997 ch. 1 repealed the version "as added by Laws 1995, chapter 132, section 3", and 1997 ch. 183 amended
    # the section after it: nothing shows a new section, so it keeps one history with that repeal among its events
    h = store.get_section_history(dist, "28-5709")["result"]
    assert not h.get("reused_number_eras")
    assert (1997, "1", "repeal") in [(e["year"], e["chapter"], e["action"]) for e in h["events"]]
    # 13-604: the 2008 ch. 301 add is a new section ("Dangerous and repetitive offenders", then "Class 6 felony")
    h = store.get_section_history(dist, "13-604")["result"]
    (era,) = h["reused_number_eras"]
    assert era["until"] == 2008 and era["reuse_shown_by"] == "snapshot headings"


@needs_dist
def test_a_recodified_section_s_old_heading_may_come_from_an_act_of_the_recodification_s_years(dist):
    # 28-965: 1996 ch. 134 amended the old section ("Fuel tank caps", in force 1996-07-20), before 1995 ch. 132's new
    # title 28 took effect (1997-01-01); the snapshots from 1999 print "Fuel tank caps": the number carried over
    h = store.get_section_history(dist, "28-965")["result"]
    assert not h.get("reused_number_eras")
    assert {(1996, "134", "amend"), (1995, "132", "add")} <= {(e["year"], e["chapter"], e["action"]) for e in h["events"]}
    # 28-451: 1996 ch. 102's "Right of appeal to court" before, "Maintaining records" after: two sections, told apart
    # by the headings now, not by the order of events
    (era,) = store.get_section_history(dist, "28-451")["result"]["reused_number_eras"]
    assert era["until"] == 1995 and era["reuse_shown_by"] == "printed and snapshot headings"


@needs_dist
def test_a_later_years_amendment_as_added_by_the_add_still_shows_the_section_carried_over(dist):
    # 28-955: 1996 ch. 76 restates it "as added by Laws 1995, chapter 132" and 1997 ch. 1 amends it "as added by Laws
    # 1996, chapter 76"; only another act of the add's own year goes with the new section (15-1071's 1997 ch. 266),
    # so 1997 ch. 1's heading ("Mufflers; ...") still shows the number carried over: one history
    h = store.get_section_history(dist, "28-955")["result"]
    assert not h.get("reused_number_eras")
    assert {(1996, "134", "amend"), (1996, "76", "add"), (1997, "1", "amend")} <= {
        (e["year"], e["chapter"], e["action"]) for e in h["events"]
    }
    (era,) = store.get_section_history(dist, "15-1071")["result"]["reused_number_eras"]  # unchanged: still split
    assert era["events"][-1]["action"] == "repeal"


def test_a_section_renumbered_in_before_its_title_s_recodification_is_parted_by_the_recodification():
    # 28-2201: 1977 ch. 26 moved the federal highway aid section 26-401 there; 1995 ch. 132 repealed title 28 and enacted
    # a new one, adding 28-2201 (from 1997), and 1996 ch. 76's table renumbered its 28-901 (fleet registration) to it.
    # The 1977 renumbering does not part the number (nothing is before it); the recodification does
    con = _mem()
    con.executemany(
        "INSERT INTO sessions (slug, year, session) VALUES (?, ?, 'Regular')", [("33r1", 1977), ("42r1", 1995), ("42r2", 1996)]
    )
    con.executemany(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, title_text, effective_date) VALUES (?, ?, ?, 'act', ?, ?, ?, ?)",
        [
            (1, "33r1", 1977, "26", "a/26.md", "AN ACT relating to transportation", "1977-04-29"),
            (2, "42r1", 1995, "132", "a/132.md", "AN ACT REPEALING TITLES 2, 18 AND 28, ARIZONA REVISED STATUTES; AMENDING "
             "ARIZONA REVISED STATUTES BY ADDING A NEW TITLE 28", "1995-07-13"),
            (3, "42r2", 1996, "76", "a/76.md", "AN ACT relating to transportation", "1996-07-20"),
        ],
    )  # fmt: skip
    con.executemany(
        "INSERT INTO act_sections (act_id, action, section, new_number, act_section, scope_title, target_kind, eff_date)"
        " VALUES (?, ?, ?, ?, ?, ?, 'ars', ?)",
        [
            (1, "renumber", "26-401", "28-2201", "13", None, None), (1, "amend", "28-2201", None, "14", None, None),
            (2, "repeal", None, None, "1", "28", "1997-01-01"), (2, "add", "28-2201", None, "3", None, "1997-01-01"),
            (2, "add", "28-901", None, "3", None, "1997-01-01"),
            (3, "renumber", "28-901", "28-2201", "7", None, "1997-10-01"), (3, "amend", "28-2201", None, "80", None, "1997-10-01"),
        ],
    )  # fmt: skip
    con.execute(
        "UPDATE act_sections SET basis = 'Titles 2, 18 and 28, Arizona Revised Statutes, are repealed.' WHERE act_id = 2"
        " AND action = 'repeal'"
    )
    con.execute("INSERT INTO compilations (year, section_files, titles) VALUES (2024, 1, 1)")
    got = store.get_section_history(con, "28-2201")
    res = got["result"]
    [era] = res["reused_number_eras"]
    assert era["until"] == 1995
    assert [(e["year"], e["action"]) for e in era["events"]][-1] == (1995, "repeal")
    assert {(e["year"], e["action"]) for e in era["events"]} >= {(1977, "amend"), (1977, "renumber_in")}
    assert all(e["year"] >= 1995 for e in res["events"])
    assert (1996, "renumber_in") in [(e["year"], e["action"]) for e in res["events"]]
    assert "number_reused" in [c["code"] for c in got["caveats"]]


def test_a_section_renumbered_in_after_its_title_s_recodification_keeps_the_section_the_recodification_ended():
    # 28-2511: 1985 ch. 308 added it; 1995 ch. 132 repealed title 28 from 1997-01-01 and enacted a new one with its own
    # 28-2511 (bicycles); 1996 ch. 76 sec. 7 renumbered the new title's 28-1211 to 28-2511 from 1997-10-01. Three
    # sections: the 1985 one, ended by the repeal; the recodification's; the one renumbered in
    con = _mem()
    con.executemany(
        "INSERT INTO sessions (slug, year, session) VALUES (?, ?, 'Regular')", [("37r1", 1985), ("42r1", 1995), ("42r2", 1996)]
    )
    con.executemany(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, title_text, effective_date) VALUES (?, ?, ?, 'act', ?, ?, ?, ?)",
        [
            (1, "37r1", 1985, "308", "a/308.md", "AN ACT relating to transportation", "1985-08-07"),
            (2, "42r1", 1995, "132", "a/132.md", "AN ACT REPEALING TITLES 2, 18 AND 28, ARIZONA REVISED STATUTES; AMENDING "
             "ARIZONA REVISED STATUTES BY ADDING A NEW TITLE 28", "1995-07-13"),
            (3, "42r2", 1996, "76", "a/76.md", "AN ACT relating to transportation", "1996-07-20"),
        ],
    )  # fmt: skip
    con.executemany(
        "INSERT INTO act_sections (act_id, action, section, new_number, act_section, scope_title, target_kind, eff_date)"
        " VALUES (?, ?, ?, ?, ?, ?, 'ars', ?)",
        [
            (1, "add", "28-2511", None, "22", None, None),
            (2, "repeal", None, None, "1", "28", "1997-01-01"), (2, "add", "28-2511", None, "3", None, "1997-01-01"),
            (2, "add", "28-1211", None, "3", None, "1997-01-01"),
            (3, "renumber", "28-1211", "28-2511", "7", None, "1997-10-01"), (3, "amend", "28-2511", None, "122", None, "1997-10-01"),
        ],
    )  # fmt: skip
    con.execute(
        "UPDATE act_sections SET basis = 'Titles 2, 18 and 28, Arizona Revised Statutes, are repealed.' WHERE act_id = 2"
        " AND action = 'repeal'"
    )
    con.execute("INSERT INTO compilations (year, section_files, titles) VALUES (2024, 1, 1)")
    res = store.get_section_history(con, "28-2511")["result"]
    [era] = res["reused_number_eras"]
    assert [(e["year"], e["action"]) for e in era["events"]] == [(1985, "add"), (1995, "repeal")]
    assert [(e["year"], e["action"]) for e in res["earlier_section_with_this_number"]["events"]] == [(1995, "add")]
    assert [(e["year"], e["action"]) for e in res["events"]] == [(1996, "renumber_in"), (1996, "amend")]
