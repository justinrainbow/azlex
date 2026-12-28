"""Index build and store queries over a small synthetic tree (built in conftest.py)."""

import json
import sqlite3
from pathlib import Path
from typing import Any, cast

import pytest

from azlex_mcp import citations, store
from azlex_tools import index
from azlex_tools.journals import emergency


@pytest.fixture(scope="module")
def db(synthetic_index):
    dbp, stats = synthetic_index
    assert stats["section_versions"] == 3 and stats["acts"] == 5 and stats["compilations"] == 2
    assert stats["duplicate_scans_skipped"] == 1
    assert stats["validation"]["eligible_titles"] == [13] and stats["validation"]["corrected"] == 1
    return store.open_db(dbp)


def test_coverage_and_sections_tables(db):
    rows = {(r["compilation_year"], r["title"]): (r["archived"], r["listed"]) for r in db.execute("SELECT * FROM coverage")}
    assert rows == {(2003, 13): (601, 848), (2025, 13): (329, 981)}
    sec = db.execute("SELECT * FROM sections WHERE section = '13-4517'").fetchone()
    assert json.loads(sec["snapshot_years"]) == [2003, 2025] and sec["first_act_id"] is not None
    # a section known only from an act is in the union table
    assert db.execute("SELECT snapshot_years FROM sections WHERE section = '15-910'").fetchone()[0] == "[]"
    assert db.execute("SELECT COUNT(*) FROM fts_sections").fetchone()[0] == 1  # newest version only
    assert db.execute("SELECT compilation_year FROM fts_sections").fetchone()[0] == 2025


def test_events_view_has_renumber_in_and_out(db):
    ev = store._rows(
        db, "SELECT section, action, new_number FROM events WHERE section IN ('41-511.25', '41-518') ORDER BY section, action"
    )
    assert {(e["section"], e["action"]) for e in ev} >= {
        ("41-511.25", "renumber"),
        ("41-518", "renumber_in"),
        ("41-511.25", "add"),
    }


def test_get_section_as_of_resolution_and_caveats(db):
    r = store.get_section(db, "A.R.S. § 13-4517", as_of="2024-01-01")
    assert (
        r["result"]["compilation_year"] == 2003
    )  # 2023's general effective date is before 2024-01-01 but no 2023 snapshot exists
    codes = {c["code"] for c in r["caveats"]}
    assert {"snapshot_gap", "partial_title"} <= codes
    gap = next(c for c in r["caveats"] if c["code"] == "snapshot_gap")
    assert any(a["year"] == 2023 and a["bill"] == "HB2689" for a in gap["acts"])
    gap = next(c for c in store.get_section(db, "13-4517", as_of="2022")["caveats"] if c["code"] == "snapshot_gap")
    assert not any(a["year"] > 2022 for a in gap["acts"])  # as of a year: none of the acts after it
    assert r["coverage"]["title_completeness"]["2003"] == {"archived": 601, "listed": 848}

    r = store.get_section(db, "13-4517")  # newest
    assert r["result"]["compilation_year"] == 2025 and len(r["result"]["versions"]) == 2
    assert "multiple_versions" in {c["code"] for c in r["caveats"]}
    r = store.get_section(db, "13-4517", version=2)
    assert [v["version"] for v in r["result"]["versions"]] == [2] and r["result"]["versions"][0]["body"].startswith("# 13-4517")

    r = store.get_section(db, "13-4517", as_of="1999")
    assert r["result"] is None and r["caveats"][0]["code"] == "no_snapshot"
    r = store.get_section(db, "not a section")
    assert r["caveats"][0]["code"] == "not_found"
    r = store.get_section(db, "13-4517", max_chars=10)
    assert "truncated" in {c["code"] for c in r["caveats"]} and len(r["result"]["versions"][0]["body"]) == 10


def test_history_act_search_diff(db):
    h = store.get_section_history(db, "13-4517")
    assert [s["compilation_year"] for s in h["result"]["snapshots"]] == [2003, 2025, 2025]
    ev = h["result"]["events"]
    # chapter 130's amend and repeal, plus the synthetic chapter 200 whose citation was corrected to 13-4517
    assert {(e["action"], e["effective"]) for e in ev} == {
        ("amend", "2024-01-01"),  # "from and after December 31, 2023": in force January 1
        ("repeal", "2024-01-01"),
        ("amend", "2023-10-30"),
    }
    assert "ocr_text" in {c["code"] for c in h["caveats"]}

    a = store.get_act(db, "2023", chapter="130")["result"]
    assert (a["bill"], a["signed_date"], a["effective_kind"], a["effective_date"]) == (
        "HB2689",
        "2023-05-11",
        "general",
        "2023-10-30",
    )
    assert a["text"] is None and a["text_total_chars"] > 50000 and len(a["units"]) == 24
    paged = store.get_act(db, "2023", bill="H.B. 2689", include_text=True, max_chars=100, offset=0)
    assert len(paged["result"]["text"]) == 100 and any(c["code"] == "truncated" for c in paged["caveats"])
    one = store.get_act(db, "56th-legislature-1st-regular-session", chapter="130", act_section="24")["result"]
    assert one["text"].startswith("Sec. 24. Effective date")
    listing = store.get_act(db, "2023")["result"]
    assert listing["count"] == 4
    later = store.get_act(db, "2023", offset=3)["result"]  # the listing pages by offset
    assert later["count"] == 4 and later["offset"] == 3 and [a["id"] for a in later["acts"]] == [listing["acts"][3]["id"]]
    assert store.get_act(db, "2023", chapter="999")["caveats"][0]["code"] == "not_found"
    assert "between chapters" not in store.get_act(db, "2023", chapter="999")["caveats"][0]["text"]
    # a chapter numbered between chapters the index holds was enacted; its pages were lost or not read
    assert "so it was enacted" in store.get_act(db, "2023", chapter="150")["caveats"][0]["text"]

    s = store.search(db, "incompetent defendants", kind="acts")["result"]
    assert s["acts"] and s["acts"][0]["chapter"] == "130"
    s = store.search(db, "same paragraph", kind="sections")["result"]
    assert [h["section"] for h in s["sections"]] == ["13-4517"]
    assert store.search(db, '"unbalanced', kind="all")["caveats"][0]["code"] == "not_found"

    d = store.diff_section(db, "13-4517", 2003, 2025)["result"]
    assert (
        not d["identical"]
        and "-A. Old text." in d["diff"]
        and "+A. New text." in d["diff"]
        and "Same paragraph" not in d["diff"].split("@@")[1]
    )
    assert store.diff_section(db, "13-4517", 1999, 2025)["caveats"][0]["code"] == "no_snapshot"
    cov = store.coverage(db, session="56th-legislature-1st-regular-session")["result"]
    assert [c["year"] for c in cov["compilations"]] == [2003, 2025]
    assert (
        next(s for s in cov["sessions"]["rows"] if s["slug"] == "56th-legislature-1st-regular-session")["acts_indexed"] == 5
    )  # 4 + the other-year volume


def test_validation_corrects_one_digit_citations_in_covered_titles(db):
    rows = store._rows(
        db,
        "SELECT section, confidence, basis FROM act_sections s JOIN acts a ON a.id = s.act_id WHERE a.chapter = '200' AND s.action = 'amend' ORDER BY s.id",
    )
    assert rows[0]["section"] == "13-4517" and rows[0]["confidence"] == "low" and "read as 13-4511" in rows[0]["basis"]
    assert rows[1]["section"] == "36-2202" and rows[1]["confidence"] == "high"  # title 36 has no snapshot coverage: untouched
    assert rows[2]["section"] == "13-4512" and rows[2]["confidence"] == "high"  # the act's own heading confirms it
    assert index.number_variants("138-3109") and "13-3109" in index.number_variants("138-3109")
    assert "13-4517" in index.number_variants("13-4511") and "13-4517" in index.number_variants("18-4517")


def test_cites_table_and_get_citations(db):
    # chapter 130's units cite the sections they amend, with "ars_words"; the synthetic 13-4517 bodies cite nothing
    rows = store._rows(db, "SELECT kind, form, COUNT(*) AS n FROM cites GROUP BY 1, 2 ORDER BY 1, 2")
    assert any(r["kind"] == "act_unit" and r["form"] == "ars_words" for r in rows)
    r = store.get_citations(db, "A.R.S. § 13-4517")
    acts_citing = r["result"]["acts"]
    assert {a["chapter"] for a in acts_citing} >= {"130", "200"}
    assert all(a["changes_it"] in (0, 1) for a in acts_citing) and any(a["changes_it"] == 1 for a in acts_citing)
    # a unit changes the section only where the act's changes name that unit, not wherever another unit does
    changed = {
        (r["act_id"], r["act_section"])
        for r in store._rows(db, "SELECT act_id, act_section FROM act_sections WHERE section = '13-4517' AND action <> 'mention'")
    }
    assert all(bool(a["changes_it"]) == ((a["act_id"], a["act_section"]) in changed) for a in acts_citing if a["act_section"])
    assert {c["code"] for c in r["caveats"]} >= {"ocr_text", "snapshot_gap"}
    assert store.get_citations(db, "nonsense")["caveats"][0]["code"] == "not_found"
    assert store.get_citations(db, "13-4517", kind="sections")["result"]["acts"] == []


@pytest.mark.parametrize(
    "title, subject",
    [
        ("AMENDING SECTION 13-3601, ARIZONA REVISED STATUTES; RELATING TO DOMESTIC VIOLENCE.", "DOMESTIC VIOLENCE"),
        # the last "relating to" wins; a clause ends at the next semicolon
        (
            "An Act Relating to Holidays, as Amended by Chapter 15; and Relating to Public Offices; and Providing Penalties.",
            "Public Offices",
        ),
        # no "relating to": the last clause, with a leaked running header removed
        (
            "MAKING APPROPRIATIONS TO THE STATE LAND DEPARTMENT FOR COUNTY PROGRAMS. FIRST REGULAR SESSION--2001 Ch. 33",
            "MAKING APPROPRIATIONS TO THE STATE LAND DEPARTMENT FOR COUNTY PROGRAMS",
        ),
        (
            "AMENDING LAWS 2006, CHAPTER 335, SECTION 1; MAKING CAPITAL OUTLAY APPROPRIATIONS",
            "MAKING CAPITAL OUTLAY APPROPRIATIONS",
        ),
        # the page foot's legend for marked text, and its page number, leaked onto the title
        (
            "AMENDING SECTION 36-2803; RELATING TO MEDICAL MARIJUANA. 2154 Additions are indicated hy UPPER CASE",
            "MEDICAL MARIJUANA",
        ),
        ("RELATING TO DEEDS OF TRUST. Additions are indicated by UPPER CASE", "DEEDS OF TRUST"),
        ("RELATING TOWNSHIPS AND RANGES", "RELATING TOWNSHIPS AND RANGES"),  # not a "relating to" clause
        # 1912: a "relating to" inside a repeal is the repealed law's; a last clause that is only a tail gives way
        (
            "Relating to Corporations and Providing a Method for the Organization of the Same; to Repeal Paragraph 1324 of "
            "Chapter VI, Relating to Process and Returns",
            "Corporations and Providing a Method for the Organization of the Same",
        ),
        ("To Provide for the Care of the Insane; and Making Appropriation Therefor", "To Provide for the Care of the Insane"),
        ("Creating the Office of State Examiner; with an Emergency Clause", "Creating the Office of State Examiner"),
        ("", None),
        (None, None),
        ("RELATING TO", None),
    ],
)
def test_act_subject(title, subject):
    assert store.act_subject(title) == subject


def test_a_search_no_text_holds_all_terms_of_falls_back_to_any_term(db):
    got = store.search(db, "incompetent xyzzyqq", kind="acts")
    assert got["result"]["acts"] and got["caveats"][0]["matched"] == "any term"
    assert store.search(db, '"incompetent" "xyzzyqq"', kind="acts")["result"]["acts"] == []  # the caller's own syntax is kept


def test_struck_wording_is_shown_but_never_searched_parsed_or_cited(db):
    # conftest's chapter 200, section 2 carries "~~and section 36-9999 relating to zoos,~~"
    a = store.get_act(db, "2023", chapter="200", act_section="2")
    assert "~~and section 36-9999 relating to zoos,~~" in a["result"]["text"]
    assert "struck_text" in {c["code"] for c in a["caveats"]}
    assert "struck_text" not in {c["code"] for c in store.get_act(db, "2023", chapter="200", act_section="1")["caveats"]}
    unit = db.execute(
        "SELECT u.chars, u.body_z FROM act_units u JOIN acts a ON a.id = u.act_id WHERE a.chapter = '200' AND u.number = '2'"
    ).fetchone()
    assert unit["chars"] == len(index.unz(unit["body_z"]))
    assert store.search(db, "zoos", kind="acts")["result"]["acts"] == []
    assert store.search(db, "36-2202", kind="acts")["result"]["acts"]  # the kept text is searchable
    assert db.execute("SELECT COUNT(*) FROM cites WHERE section = '36-9999'").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM act_sections WHERE section = '36-9999'").fetchone()[0] == 0


def test_printed_tables_overrule_a_misread_heading_bill(db):
    rows = {
        r["chapter"]: dict(r)
        for r in db.execute(
            "SELECT chapter, bill, bill_raw, bill_source FROM acts WHERE year = 2023 AND chapter IN ('199', '200', '130')"
        )
    }
    assert (rows["200"]["bill"], rows["200"]["bill_raw"], rows["200"]["bill_source"]) == ("HB2899", "H.B. 2999", "tables")
    assert (rows["199"]["bill"], rows["199"]["bill_source"]) == ("SB1454", "heading")
    assert rows["130"]["bill_source"] == "heading"  # not in the table file: the heading stands
    headless = db.execute("SELECT bill, bill_raw, bill_source FROM acts WHERE year = 2023 AND chapter = '201'").fetchone()
    assert tuple(headless) == ("HB2541", None, "table")  # no heading read: the printed table's bill


def test_the_legislature_of_a_session(db):
    got = store.get_legislature(db, "2023")
    [s] = got["result"]["sessions"]
    assert s["session_slug"] == "56th-legislature-1st-regular-session" and s["governor"] == "KATIE HOBBS"
    assert [(m["name"], m["district"], m["note"]) for m in s["members"] if m["district"] == 13] == [
        ("Liz Harris", 13, "Expelled 4/12/23"),
        ("Julie Willoughby", 13, "Appointed 5/5/23"),
    ]
    assert s["governor_message"]["title"] == "STATE OF THE STATE ADDRESS"
    assert {
        "title": "Session laws, State of Arizona, 2023, Fifty-Sixth Legislature, 1st Regular Session",
        "source_url": "https://azmemory.azlibrary.gov/nodes/view/293252",
        "page_count": None,
    } in s["volumes"]
    assert {c["code"] for c in got["caveats"]} >= {"ocr_text", "parser_recall"}  # 1 senator of 30 read
    only = store.get_legislature(db, "56th-legislature-1st-regular-session", chamber="senate")["result"]["sessions"][0]
    assert [(m["name"], m["role"]) for m in only["members"]] == [("Ken Bennett", "Majority Whip")]
    assert ("House of Representatives", "Chief Clerk", "Krystle Isvoranu") in [
        (o["body"], o["office"], o["name"]) for o in s["officials"]
    ]
    assert store.get_legislature(db, "1890")["caveats"][0]["code"] == "not_found"


@pytest.mark.parametrize(
    "query, want",
    [
        ("bliss", ["Selina Bliss"]),
        ("Selina BLISS", ["Selina Bliss"]),
        ("gabaldon", ["Rosanna Gabaldón"]),
        ("harris liz", ["Liz Harris"]),
    ],
)
def test_a_person_is_found_whatever_the_case_order_or_accents(db, query, want):
    assert [m["name"] for m in store.find_person(db, query)["result"]["members"]] == want


def test_near_names_are_opt_in_and_only_where_nothing_matches(db):
    """'XBLISS' (a letter run onto the surname, as 1986's "AKUNASEK") finds no one; near=True lists Selina Bliss,
    with the reason. The default output is the same with near omitted or False, and has no near list."""
    import json

    plain = store.find_person(db, "XBLISS")
    assert json.dumps(plain, default=str) == json.dumps(store.find_person(db, "XBLISS", near=False), default=str)
    assert "near" not in plain["result"] and not plain["result"]["members"]
    got = store.find_person(db, "XBLISS", near=True)
    assert [(n["name"], n["reason"]) for n in got["result"]["near"]] == [
        ("Selina Bliss", "'xbliss' is the surname 'bliss' with a stray letter before the surname")
    ]
    assert any(c["code"] == "ambiguous" for c in got["caveats"])
    assert [n["name"] for n in store.find_person(db, "Bluss", near=True)["result"]["near"]] == ["Selina Bliss"]
    assert store.find_person(db, "bliss", near=True)["result"]["near"] == []  # a match: no near list needed
    assert store._one_edit("fannn", "fann") == "a stray letter after the surname"


def test_a_governor_is_found_as_official_and_speaker(db):
    got = store.find_person(db, "Hobbs")["result"]
    assert [(o["office"], o["year"]) for o in got["officials"]] == [("Governor", 2023)]
    assert [m["title"] for m in got["governor_messages"]] == ["STATE OF THE STATE ADDRESS"]


def test_the_governors_message_is_paged_and_searchable(db):
    got = store.get_governor_message(db, "2023", max_chars=30)
    assert got["result"]["governor"] == "KATIE HOBBS" and got["result"]["text"].startswith("<!-- session-laws")
    assert "truncated" in {c["code"] for c in got["caveats"]}
    hits = store.search(db, "precious resource", kind="messages")["result"]["messages"]
    assert [h["session_slug"] for h in hits] == ["56th-legislature-1st-regular-session"] and "[precious]" in hits[0]["snippet"]
    assert store.get_governor_message(db, "1890")["caveats"][0]["code"] == "not_found"


def test_a_vetoed_bill_is_answered_by_get_act_and_get_vetoes(db):
    got = store.get_act(db, "2023", bill="HB2162")
    assert got["result"]["vetoed"][0]["date"] == "March 24 2023" and got["caveats"][0]["code"] == "not_found"
    v = store.get_vetoes(db, "2023", include_text=True)["result"]
    assert v["bills"] == ["HB2162"] and "Today, I vetoed House Bill 2162." in v["vetoes"][0]["text"]
    assert store.get_vetoes(db, "2023", bill="SB1")["caveats"][0]["code"] == "not_found"


def test_ballot_measures_by_year_and_number(db):
    [m] = store.get_ballot_measures(db, "2023")["result"]["measures"]
    assert (m["number"], m["election"], m["yes"], m["no"], m["passed"]) == (308, "2022 General", 1250320, 1176304, True)
    assert store.get_ballot_measures(db, number=308)["result"]["measures"][0]["year"] == 2023


def test_committee_assignments(db):
    [c] = store.get_committees(db, "2023", committee="health")["result"]["committees"]
    assert (c["committee"], c["as_of"], c["members"]) == (
        "Health and Human Services",
        "2023-04",
        [{"name": "Selina Bliss", "role": "chair"}],
    )
    assert [s["committee"] for s in store.find_person(db, "bliss")["result"]["committees"]] == ["Health and Human Services"]
    assert store.get_committees(db, "1990")["caveats"][0]["code"] == "not_found"


def test_coverage_is_a_summary_unless_asked_for_detail(db):
    """The default stays small (a client's tool-result limit): totals per compilation year, the sessions summarised
    with their exceptions, no per-title detail, no duplicate recall map."""
    import json

    cov = store.coverage(db)
    assert len(json.dumps(cov, default=str)) < 17_000  # the real index's is tested below
    r = cov["result"]
    assert r["compilations"][0] == {**r["compilations"][0], "year": 2003, "archived": 601, "listed": 848}
    assert all("titles_detail" not in c for c in r["compilations"]) and "rows" not in r["sessions"]
    assert "recall_by_session" not in r["build"] and r["sessions"]["count"] >= r["sessions"]["with_acts"] >= 1
    assert all(e["acts_indexed"] == 0 or (e["parser_recall"] or 0) < 1 or e["source_note"] for e in r["sessions"]["exceptions"])
    assert r["people"]["member_rows"] == 5 and r["people"]["sessions_with_committees"] == 1
    one = store.coverage(db, year=2003)["result"]["compilations"]
    assert one[0]["titles_detail"] == [{"title": 13, "title_name": "Criminal Code", "archived": 601, "listed": 848}]
    assert "titles_detail" not in one[1]
    assert len(store.coverage(db, detail=True)["result"]["sessions"]["rows"]) == r["sessions"]["count"]
    # titles the acts touch but no compilation holds (the synthetic tree compiles title 13 only)
    absent = {t["title"]: t for t in r["titles_not_compiled"]}
    assert 13 not in absent and absent[15]["sections_in_acts"] == 4 and absent[15]["sections_repealed"] == 3
    gap = next(c for c in cov["caveats"] if c["code"] == "snapshot_gap")
    assert gap["titles"] == sorted(absent)


def test_a_session_whose_recall_is_unknown_is_an_exception():
    """22nd-legislature-1st-special-session in the release index: 2 acts indexed, no units classified or not."""
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO sessions (slug, year, acts_indexed, source_note) VALUES ('22nd-legislature-1st-special-session', 1955, 2, NULL)"
    )
    con.execute(
        "INSERT INTO sessions (slug, year, acts_indexed, source_note) VALUES ('56th-legislature-1st-regular-session', 2023, 1, NULL)"
    )
    con.execute(
        "INSERT INTO acts (session_slug, year, kind, path, units_total, units_classified) VALUES ('22nd-legislature-1st-special-session', 1955, 'act', 'a', 0, 0)"
    )
    con.execute(
        "INSERT INTO acts (session_slug, year, kind, path, units_total, units_classified) VALUES ('56th-legislature-1st-regular-session', 2023, 'act', 'b', 4, 4)"
    )
    ex = store.coverage(con)["result"]["sessions"]["exceptions"]
    assert [(e["slug"], e["parser_recall"]) for e in ex] == [("22nd-legislature-1st-special-session", None)]


def test_governors_in_order_with_partial_terms():
    """1975-1978 (Castro resigned, Bolin died, Babbitt followed, the 1978 list naming all three) and 2007-2009 (the
    2009 list still naming Napolitano, Brewer giving the message): the order, the OCR variants grouped, and the
    partial terms flagged."""
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)

    def off(year, slug, name, note=None):
        con.execute(
            "INSERT INTO officials (session_slug, year, body, office, name, note, source_pages) VALUES (?,?,?,?,?,?,?)",
            (slug, year, "State", "Governor", name, note, '["1 p5"]'),
        )

    def msg(year, slug, name, date):
        con.execute(
            "INSERT INTO governor_messages (session_slug, year, governor, governor_from, date, source_pages) VALUES (?,?,?,?,?,?)",
            (slug, year, name, "heading", date, "[]"),
        )

    off(1975, "32nd-1", "RAUL H. CASTRO")
    off(1977, "33rd-1", "RAUL H. CASTRO")
    off(1978, "33rd-2", "RAUL H. CASTRO", "resigned 10/77")
    off(1978, "33rd-2", "WESLEY BOLIN", "deceased 8/78")
    off(1978, "33rd-2", "BRUCE BABBITT")
    msg(1979, "34th-1", "BRUCE BABBITT", "January 8 1979")
    off(2007, "48th-1", "JANET NAPOLITANO")
    off(2009, "49th-1", "JANET NAPOLITANO")
    msg(2009, "49th-1", "JANICE K. BREWER", "March 4 2009")
    off(2010, "49th-2", "J AINICE KC BREWER")
    got = store.get_officeholders(con, "governor")["result"]["holders"]
    assert [(h["name"], h["first_year"], h["last_year"], bool(h.get("partial_term"))) for h in got] == [
        ("Raul H. Castro", 1975, 1978, True),
        ("Wesley Bolin", 1978, 1978, True),
        ("Bruce Babbitt", 1978, 1979, True),
        ("Janet Napolitano", 2007, 2009, True),
        ("Janice K. Brewer", 2009, 2010, True),
    ]
    castro, bolin, babbitt = got[:3]
    assert castro["partial_term"]["end"] == "left office mid-term: resigned 10/77" and "start" not in castro["partial_term"]
    assert bolin["partial_term"]["start"].startswith("took office mid-term") and bolin["partial_term"]["end"].endswith(
        "deceased 8/78"
    )
    assert "end" not in babbitt["partial_term"]  # served to the end of the term
    assert got[3]["partial_term"]["end"].startswith("left office mid-term: succeeded by JANICE K. BREWER")
    assert got[-1]["variants"] == ["J AINICE KC BREWER"]
    assert store.term_start(1975) and store.term_start(1965) and not store.term_start(1978) and not store.term_start(1964)


def test_the_sessions_governor_and_who_signed_its_vetoes(db):
    """2009 (49th, 1st Regular): Napolitano gave the opening message and left in January; Brewer signed the veto
    letters. The session's `governor` is the message's, said so, with the signers beside it."""
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    slug = "49th-legislature-1st-regular-session"
    con.execute(
        "INSERT INTO governor_messages (session_slug, year, governor, governor_from, date, source_pages) VALUES (?,?,?,?,?,?)",
        (slug, 2009, "JANET NAPOLITANO", "heading", "January 12 2009", "[]"),
    )
    for name, note in (("JANET NAPOLITANO", "Confirmed as U.S. Secretary of Homeland Security January 20, 2009"),
                       ("Jan Brewer", "Sworn in January 21, 2009")):  # fmt: skip
        con.execute(
            "INSERT INTO officials (session_slug, year, body, office, name, note, source_pages) VALUES (?,?,?,?,?,?,?)",
            (slug, 2009, "State", "Governor", name, note, "[]"),
        )
    for bill, date in (("SB1001", "July 1 2009"), ("HB2003", "July 13 2009")):
        con.execute(
            "INSERT INTO vetoes (session_slug, year, kind, bill, date, pages, signer) VALUES (?,?,?,?,?,?,?)",
            (slug, 2009, "letter", bill, date, f'["p{bill}"]', "Janice K. Brewer"),
        )
    [s] = store.get_legislature(con, slug)["result"]["sessions"]
    assert (s["governor"], s["governor_from"]) == ("JANET NAPOLITANO", "opening message")
    assert s["veto_signers"] == [{"name": "Janice K. Brewer", "letters": 2, "first": "2009-07-01", "last": "2009-07-13"}]
    assert "the veto letters are signed by Janice K. Brewer (2 letters, 2009-07-01 to 2009-07-13)" in s["governor_note"]
    assert store.get_vetoes(con, slug)["result"]["vetoes"][0]["signer"] == "Janice K. Brewer"
    # one governor all session: no note
    [s] = store.get_legislature(db, "2023")["result"]["sessions"]
    assert s["veto_signers"][0]["name"] == "Katie Hobbs" and s["governor_note"] is None


def test_a_secretary_of_state_who_became_governor_and_the_appointee():
    """1977-1978: Bolin, Secretary of State, became governor; Mofford was appointed in his place. The cleanest reading
    of a name is shown ("ADRIAN FONTES", not "ASS AE ARTIAN FONTES")."""
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)

    def off(year, slug, office, name, note=None):
        con.execute(
            "INSERT INTO officials (session_slug, year, body, office, name, note, source_pages) VALUES (?,?,?,?,?,?,?)",
            (slug, year, "State", office, name, note, '["1 p5"]'),
        )

    off(1975, "32nd-1", "Governor", "RAUL H. CASTRO")
    off(1977, "33rd-1", "Governor", "RAUL H. CASTRO")
    off(1978, "33rd-2", "Governor", "RAUL H. CASTRO", "resigned 10/77")
    off(1978, "33rd-2", "Governor", "WESLEY BOLIN")
    off(1975, "32nd-1", "Secretary of State", "WESLEY BOLIN")
    off(1977, "33rd-1", "Secretary of State", "WESLEY BOLIN")
    off(1978, "33rd-2", "Secretary of State", "WESLEY BOLIN")
    off(1978, "33rd-2", "Secretary of State", "ROSE MOFFORD")
    off(2023, "56th-1", "Secretary of State", "ASS AE ARTIAN FONTES")
    off(2024, "56th-2", "Secretary of State", "ADRIAN FONTES")
    got = store.get_officeholders(con, "secretary of state")["result"]["holders"]
    assert [(h["name"], bool(h.get("partial_term"))) for h in got] == [
        ("Wesley Bolin", True),
        ("Rose Mofford", True),
        ("Adrian Fontes", False),
    ]
    assert got[0]["partial_term"]["end"] == "left office mid-term: became governor"
    assert got[1]["partial_term"]["start"].startswith("took office mid-term")


def test_a_member_appointed_or_expelled_mid_term_is_marked(db):
    """Laws 2023: Liz Harris expelled, Julie Willoughby appointed in her place."""
    by = {m["name"]: m for m in store.get_legislature(db, "2023", district=13)["result"]["sessions"][0]["members"]}
    assert by["Liz Harris"]["partial_term"]["left_mid_term"] and not by["Liz Harris"]["partial_term"]["joined_mid_term"]
    assert by["Julie Willoughby"]["partial_term"]["joined_mid_term"]
    assert "partial_term" not in store.get_legislature(db, "2023", chamber="senate")["result"]["sessions"][0]["members"][0]


def test_congress_partial_terms():
    """A representative first seen in an even year in another's district (1977-1978), and a senator first seen in a
    year neither seat began a term (2018, after one left)."""
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)

    def off(year, office, name, district=None, note=None):
        con.execute(
            "INSERT INTO officials (session_slug, year, body, office, name, district, note, source_pages) VALUES (?,?,?,?,?,?,?,?)",
            (f"s{year}", year, "Congress", office, name, district, note, "[]"),
        )

    off(1977, "Representative", "MORRIS K. UDALL", 2)
    off(1977, "Representative", "JOHN J. RHODES", 1)
    off(1978, "Representative", "BOB STUMP", 2)
    off(1978, "Representative", "JOHN J. RHODES", 1)
    off(2017, "Senator", "JOHN McCAIN")
    off(2017, "Senator", "JEFF FLAKE")
    off(2018, "Senator", "JEFF FLAKE")
    off(2018, "Senator", "JON KYL", note="appointed 9/5/18")
    off(2019, "Senator", "KYRSTEN SINEMA")
    off(2019, "Senator", "MARTHA McSALLY")
    reps = {h["name"]: h for h in store.get_officeholders(con, "representative")["result"]["holders"]}
    assert "start" in reps["Bob Stump"]["partial_term"] and "end" in reps["Morris K. Udall"]["partial_term"]
    assert "partial_term" not in reps["John J. Rhodes"]
    sens = {h["name"]: h for h in store.get_officeholders(con, "senator")["result"]["holders"]}
    assert "start" in sens["Jon Kyl"]["partial_term"] and "end" in sens["John McCain"]["partial_term"]
    assert "partial_term" not in sens["Kyrsten Sinema"]
    assert store.senate_term_start(2017) and store.senate_term_start(2019) and not store.senate_term_start(2021)


def test_the_commissions_chairman_and_the_courts_chief_justice_hold_the_office_too():
    """2023-24: the officials lists print Jim O'Connor as the Corporation Commission's Chairman, not a Commissioner;
    the chief and vice chief justices are justices too. Each holder keeps the titles held, by year."""
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)

    def off(year, body, office, name):
        con.execute(
            "INSERT INTO officials (session_slug, year, body, office, name, source_pages) VALUES (?,?,?,?,?,?)",
            (f"s{year}", year, body, office, name, "[]"),
        )

    for year in (2022, 2023):
        off(year, "Corporation Commission", "Chairman" if year == 2023 else "Commissioner", "JIM O'CONNOR")
        off(year, "Corporation Commission", "Commissioner" if year == 2023 else "Chairman", "LEA MÁRQUEZ PETERSON")
        for name in ("NICK MYERS", "KEVIN THOMPSON", "ANNA TOVAR"):
            off(year, "Corporation Commission", "Commissioner", name)
        off(year, "Supreme Court", "Chief Justice", "ROBERT M. BRUTINEL")
        off(year, "Supreme Court", "Vice Chief Justice", "ANN A. SCOTT TIMMER")
        off(year, "Supreme Court", "Justice", "CLINT BOLICK")
        off(year, "Tax Commission", "Chairman", "SOMEONE ELSE")  # another body's chairman is no commissioner
    got = {h["name"]: h for h in store.get_officeholders(con, "Corporation Commissioner", year_from=2023)["result"]["holders"]}
    assert len(got) == 5 and got["Jim O'Connor"]["roles"] == {"Chairman": [2023]}
    both = {h["name"]: h for h in store.get_officeholders(con, "corporation commission")["result"]["holders"]}
    assert both["Jim O'Connor"]["roles"] == {"Commissioner": [2022], "Chairman": [2023]}
    assert both["Lea Márquez Peterson"]["roles"] == {"Chairman": [2022], "Commissioner": [2023]}
    court = {h["name"]: h for h in store.get_officeholders(con, "Supreme Court Justice")["result"]["holders"]}
    assert set(court) == {"Robert M. Brutinel", "Ann A. Scott Timmer", "Clint Bolick"}
    assert court["Robert M. Brutinel"]["roles"] == {"Chief Justice": [2022, 2023]}
    chiefs = store.get_officeholders(con, "chief justice")["result"]["holders"]
    assert [h["name"] for h in chiefs] == ["Robert M. Brutinel"] and "roles" not in chiefs[0]


def test_a_holders_name_of_short_words_keeps_its_key():
    """2001 "J ON KYL": every word is short enough to look like a leader's letters, which left an empty key that
    matched the first holder of the office (Carl Hayden, 1950-2001). 2010 "JOIN ICYL" is Kyl with K read as IC."""
    from azlex_mcp import store as st

    assert st._clean_holder("J ON KYL").split()[-1] == "kyl"
    assert st._glyphs("icyl") == st._glyphs("kyl")


def test_a_repeal_after_the_snapshot_is_its_own_caveat():
    acts = [
        {"year": 2006, "chapter": "331", "bill": "HB2371", "action": "add", "effective": "2006-09-21"},
        {"year": 2018, "chapter": "284", "bill": "HB2659", "action": "repeal", "effective": "2018-08-03"},
        {"year": 2019, "chapter": "1", "bill": None, "action": "mention", "effective": None},
    ]
    got = store._repealed_after(acts)
    assert got is not None and got["bill"] == "HB2659"
    assert store._repealed_after(acts[:1]) is None
    assert store._repealed_after([dict(acts[1], basis="as amended by this act")]) is None
    assert store._repealed_after([acts[1], dict(acts[1], action="add")]) is None  # repealed and re-added by one act
    cov = {
        "2016": {"archived": 760, "listed": 795},
        "2020": {"archived": 810, "listed": 816},
        "2022": {"archived": 101, "listed": 826},
    }
    assert store._repeal_confirmed(cov, 2018, [2016]) == [2020]
    assert store._repeal_confirmed(cov, 2021, [2016]) == []
    assert store._repeal_confirmed(cov, 2018, [2016, 2020]) == []  # a compilation that holds the section confirms nothing
    assert (
        store._repealed_after([dict(acts[1], basis="section read as 15-982; 15-902 is the number the compilations know")]) is None
    )
    assert store._repealed_after([dict(acts[1]), dict(acts[0], year=2020)]) is None  # re-added after the repeal
    # "section 5 of this act" in a basis is not a version made by the act
    got = store._repealed_after([dict(acts[1], basis="as provided in section 5 of this act")])
    assert got is not None and got["bill"] == "HB2659"
    # ch. 3 repealed it, ch. 170 of the same year amended it afterwards: the chapters order as numbers, not text
    assert (
        store._repealed_after(
            [
                dict(acts[1], year=2012, chapter="3", effective="2012-08-02"),
                dict(acts[0], year=2012, chapter="170", effective="2012-08-02"),
            ]
        )
        is None
    )


@pytest.fixture()
def repeal_db():
    """36-9001 is repealed by Laws 2018 ch. 3 (snapshots 2016, none after); 36-9002 by the same act but still in 2020;
    36-9003 only by Proposition 206, which the voters rejected. Title 36 is complete in 2016 and 2020."""
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.executemany("INSERT INTO compilations (year) VALUES (?)", [(2016,), (2020,)])
    con.executemany("INSERT INTO coverage VALUES (?, 36, 'x', ?, 100)", [(2016, 100), (2020, 95)])
    snaps = {"36-9001": [2016], "36-9002": [2016, 2020], "36-9003": [2016]}
    for sec, years in snaps.items():
        con.execute("INSERT INTO sections VALUES (?, 36, ?, NULL, NULL)", (sec, json.dumps(years)))
        for y in years:
            con.execute(
                "INSERT INTO section_versions (section, title, compilation_year, path, source, body_z)"
                " VALUES (?, 36, ?, ?, 'wayback', ?)",
                (sec, y, f"{sec}/{y}", index.z(f"# {sec}")),
            )
    con.execute(
        "INSERT INTO sessions (slug, year, session, general_effective_date, acts_indexed) VALUES ('s18', 2018, 'Regular', '2018-08-03', 1)"
    )
    con.execute(
        "INSERT INTO sessions (slug, year, session, general_effective_date, acts_indexed) VALUES ('s07', 2007, 'Regular', '2007-09-19', 1)"
    )
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, path, effective_date) VALUES (1, 's18', 2018, 'act', '3', 'HB2001', 'a1', '2018-08-03')"
    )
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, path, effective_date) VALUES (2, 's18', 2018, 'act', '170', 'HB2002', 'a2', '2018-08-03')"
    )
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_date) VALUES (3, 's18', 2018, 'measure', 'PROP-206', 'a3', '2018-08-03')"
    )
    con.execute(
        "INSERT INTO ballot_measures (session_slug, year, number, election, passed) VALUES ('s18', 2018, 206, '2016 General', 0)"
    )
    con.executemany(
        "INSERT INTO act_sections (act_id, action, section) VALUES (?, 'repeal', ?)",
        [(1, "36-9001"), (1, "36-9002"), (3, "36-9003")],
    )
    return con


def _repealed(con, sec, as_of=None):
    return next((c for c in store.get_section(con, sec, as_of)["caveats"] if c["code"] == "repealed"), None)


def test_the_repealed_caveat_against_the_compilations(repeal_db):
    rep = _repealed(repeal_db, "36-9001")
    assert rep is not None
    assert rep["confirmed_by"] == [2020] and rep["text"].startswith("Laws 2018, ch. 3 (HB2001) repealed 36-9001")
    assert _repealed(repeal_db, "36-9002", "2019") is None  # the 2020 compilation still holds it
    assert _repealed(repeal_db, "36-9003") is None  # a rejected measure repeals nothing
    gap = next(c for c in store.get_section(repeal_db, "36-9003")["caveats"] if c["code"] == "snapshot_gap")
    assert gap["acts"] == []
    assert _repealed(repeal_db, "36-9001", "2017") is None  # as of 2017 the 2018 repeal was not yet enacted
    assert store._act_label(repeal_db, {"year": 2018, "chapter": "PROP-206"}) == "Proposition 206 (2016 General)"
    # a delayed repeal that has not yet taken effect, or had not as of the year asked
    repeal_db.execute("UPDATE acts SET effective_date = '2099-06-30' WHERE id = 1")
    assert _repealed(repeal_db, "36-9001") is None and _repealed(repeal_db, "36-9001", "2019") is None
    repeal_db.execute("UPDATE acts SET effective_date = '2018-08-03' WHERE id = 1")
    # an act with no date of its own takes its session's general effective date before the chapters are compared
    repeal = {"year": 2018, "session_slug": "s", "chapter": "284", "bill": None, "action": "repeal", "effective": "2018-08-03"}
    undated = dict(repeal, action="amend", effective=None)
    assert store._repealed_after([repeal, dict(undated, chapter="9")], {"s": "2018-08-03"}) == repeal
    assert store._repealed_after([repeal, dict(undated, chapter="999")], {"s": "2018-08-03"}) is None
    # an amendment later in the same session, by a higher chapter number, outlives the repeal
    repeal_db.execute("INSERT INTO act_sections (act_id, action, section) VALUES (2, 'amend', '36-9001')")
    assert _repealed(repeal_db, "36-9001") is None


def test_results_carry_citations(db):
    vol = "Arizona Legislature, Session laws, State of Arizona, 2023, Fifty-Sixth Legislature, 1st Regular Session"
    act = store.get_act(db, "2023", chapter="130")["result"]
    assert act["citation"].startswith(f"Laws 2023, ch. 130 ({act['bill']}). {vol}, PDF p")
    assert act["citation"].endswith(". Arizona Memory Project, https://azmemory.azlibrary.gov/nodes/view/293252")
    cap = store.get_section(db, "13-4517", as_of="2003")["result"]["versions"][0]["capture"]
    assert cap["citation"] == (
        "A.R.S. § 13-4517 (2003 compilation), Arizona State Legislature web page captured 2003-10-13 "
        "by the Internet Archive Wayback Machine, http://x/13-4517"
    )
    # one citation per volume, the members' and officials' pages merged into one range
    leg = store.get_legislature(db, "2023")["result"]["sessions"][0]
    assert leg["citations"] == [f"{vol}, PDF pp. 5-8. Arizona Memory Project, https://azmemory.azlibrary.gov/nodes/view/293252"]
    assert {s["name"] for s in store.coverage(db)["result"]["sources"]} >= {"Internet Archive Wayback Machine", "Open States"}


def test_scattered_pages_are_cited_as_runs():
    vol = {"source_url": "https://azmemory.azlibrary.gov/nodes/view/1", "title": "Session laws"}
    assert citations.volume(vol, pages=[40, 5, 7, 8, 9, 10, 7]) == (
        "Arizona Legislature, Session laws, PDF pp. 5, 7-10, 40. Arizona Memory Project, https://azmemory.azlibrary.gov/nodes/view/1"
    )
    one = citations.volume(vol, pages=[12])
    assert one is not None and one.endswith(
        "Session laws, PDF p. 12. Arizona Memory Project, https://azmemory.azlibrary.gov/nodes/view/1"
    )


def test_snapshot_citations_name_the_page_a_reader_opens():
    from azlex_mcp import citations

    raw = "http://web.archive.org/web/19990218203547id_/http://www.azleg.state.az.us:80/ars/13/3601.htm"
    c = citations.snapshot("13-3601", 1998, {"source": "wayback", "wayback_timestamp": "19990218203547", "source_url": raw})
    assert c is not None and c.endswith(
        "captured 1999-02-18 by the Internet Archive Wayback Machine, "
        "https://web.archive.org/web/19990218203547/http://www.azleg.state.az.us:80/ars/13/3601.htm"
    )
    live = citations.snapshot(
        "1-101",
        2026,
        {"source": "live", "fetched_at": "2026-10-18T01:02:03Z", "source_url": "https://www.azleg.gov/ars/1/00101.htm"},
    )
    assert (
        live
        == "A.R.S. § 1-101 (2026 compilation), Arizona State Legislature, azleg.gov, retrieved 2026-10-18, https://www.azleg.gov/ars/1/00101.htm"
    )
    assert citations.volume(None) is None and citations.act("Laws 1990, ch. 3", None) is None


def test_names_are_shown_given_name_first_in_normal_case():
    """1976-95 rosters print "Gallardo, Steve", 2024 "SCHWIEBERT, Judy", the officials "JANICE K. BREWER"."""
    assert [
        store.display_name(n)
        for n in (
            "Gallardo, Steve",
            "SCHWIEBERT, Judy",
            "MARSHALL, David Sr",
            "JANICE K. BREWER",
            "MCGARR, Cory",
            "DE LOS SANTOS, Oscar",
            "J.D. Mesnard",
            "Selina Bliss",
            "Fred C. Struckmeyer, Jr",
            "Henderson, James, Jr",
            "Hubbard, Arthur J., Sr",
            "Wagner, Bill, IIT",
            "JOHN McCAIN",
            "DENNIS DeCONCINI",
            'SHOPE, Thomas "TJ',
        )
    ] == [
        "Steve Gallardo",
        "Judy Schwiebert",
        "David Marshall Sr",
        "Janice K. Brewer",
        "Cory McGarr",
        "Oscar De Los Santos",
        "J.D. Mesnard",
        "Selina Bliss",
        "Fred C. Struckmeyer Jr",
        "James Henderson Jr",
        "Arthur J. Hubbard Sr",
        "Bill Wagner III",
        "John McCain",
        "Dennis DeConcini",
        'Thomas "TJ Shope',
    ]


def test_homes_read_as_the_arizona_place_they_name():
    from azlex_tools.people import places

    assert [places.match(h) for h in ("TUESON", "PROBNIX", "BOX GLOBE", "BULHEAA CIY", "ST JORNS", "Tolleson", "ALLEN", "")] == [
        "Tucson",
        "Phoenix",
        "Globe",
        "Bullhead City",
        "St. Johns",
        "Tolleson",
        None,
        None,
    ]
    # a community whose last word is a city is the community, not that city (2022: "Red-Mesa")
    assert [places.match(h) for h in ("Red-Mesa", "Second Mesa", "Box Mesa")] == ["Red Mesa", "Second Mesa", "Mesa"]


def test_malformed_inputs_answer_with_a_caveat(db):
    """From a sweep of every tool: a partial date, a non-numeric year, negative paging, an unknown compilation."""
    assert store.get_section(db, "13-3601", "2015-06")["caveats"][0]["code"] == "not_found"
    assert store.diff_section(db, "13-3601", cast(Any, "x"), 2003)["result"] is None
    assert store.normalize_section(133601) is None and store.normalize_section(None) is None
    assert store._truncate("abcdef", -1, -1) == ("abcdef", False) and store._truncate("abcdef", 2, 0) == ("ab", True)
    assert any(c["code"] == "not_found" for c in store.coverage(db, year=1800)["caveats"])


@pytest.mark.parametrize(
    "text, want, chapter",
    [
        ("H.B. 2001", "HB2001", None),
        ("House Bill No. 5", "HB5", None),
        ("hb 2201", "HB2201", None),
        # a resolution or memorial keeps its kind ("HJR 2001" is not HB 2001) and is found by its chapter key
        ("HJR 2001", "HJR2001", "HJR-2001"),
        ("H.C.R. 2004", "HCR2004", "HCR-2004"),
        ("S.C.M. 1003", "SCM1003", "SCM-1003"),
        ("SR 1", "SR1", "SR-1"),
        ("House Joint Resolution 2001", "HJR2001", "HJR-2001"),
        ("Senate Concurrent Memorial 1001", "SCM1001", "SCM-1001"),
        ("no bill", None, None),
    ],
)
def test_bill_numbers_are_normalised_with_their_kind(text, want, chapter):
    assert store.normalize_bill(text) == want
    assert store._resolution_chapter(want) == chapter


@pytest.mark.parametrize(
    "text, want",
    [
        (
            "SENATE CONCURRENT RESOLUTION 1001\n\nA CONCURRENT RESOLUTION APPROVING THE APPOINTMENT OF DEBRA K. DAVENPORT AS AUDITOR"
            " GENERAL OF THE STATE OF ARIZONA.\n\nWhereas, the joint legislative audit committee",
            "A CONCURRENT RESOLUTION APPROVING THE APPOINTMENT OF DEBRA K. DAVENPORT AS AUDITOR GENERAL OF THE STATE OF ARIZONA",
        ),
        (
            "HOUSE CONCURRENT RESOLUTION NO. 10 A CONCURRENT RESOLUTION\n PROPOSING AN AMENDMENT OF THE CONSTITUTION OF ARIZONA RELATING"
            " TO SESSIONS OF THE LEGISLATURE.\n\nBe it resolved by the House",
            "A CONCURRENT RESOLUTION PROPOSING AN AMENDMENT OF THE CONSTITUTION OF ARIZONA RELATING TO SESSIONS OF THE LEGISLATURE",
        ),
        (
            "HOUSE CONCURRENT RESOLUTION NO. 2\n\nCONVEYING REGRETS AT THE PASSING, AND RESPECT TO THE MEMORY OF RALPH E. ELLINWOOD.\n\n"
            "WHEREAS, in the interim",
            "CONVEYING REGRETS AT THE PASSING, AND RESPECT TO THE MEMORY OF RALPH E. ELLINWOOD",
        ),
        (
            'HOUSE RESOLUTION 2007\n\nA RESOLUTION ON THE DEATH OF THE HONORABLE ANDREW "ANDY" MATSON. 1 ~The Honorable Andrew',
            'A RESOLUTION ON THE DEATH OF THE HONORABLE ANDREW "ANDY" MATSON',
        ),
        (
            "A MEMORIAL RELATING TO THE ACQUISITION, BY THE UNITED STATES, OF A LEASE ON CERTAIN TERRITORY OF THE REPUBLIC OF MEXICO."
            " TO THE HON. CORDELL HULL, SECRETARY",
            "A MEMORIAL RELATING TO THE ACQUISITION, BY THE UNITED STATES, OF A LEASE ON CERTAIN"
            " TERRITORY OF THE REPUBLIC OF MEXICO",
        ),
        (
            "A CONCURRENT RESOLUTION PROPOSING AN AMENDMENT TO THE CONSTITUTION OF ARIZONA; AMENDING ARTICLE X; RELATING TO STATE"
            " LANDS. MEMORIALS AND RESOLUTIONS S.C.R. 1004\n\nBe it resolved",
            "A CONCURRENT RESOLUTION PROPOSING AN AMENDMENT TO THE"
            " CONSTITUTION OF ARIZONA; AMENDING ARTICLE X; RELATING TO STATE LANDS",
        ),  # 2001: the running head cut
        ("SENATE RESOLUTION No. 3.\n\nWHEREAS, our country is now engaged", None),  # no title: it opens on its preamble
        ("SENATE JOINT MEMORIAL NO. 4.\n\nTO THE SENATE AND HOUSE OF REPRESENTATIVES OF THE UNITED STATES", None),
    ],
)
def test_a_resolution_s_title_is_read_from_its_heading(text, want):
    """Laws 2000 SCR 1001 (whose missing title let it be linked to an unrelated proposition), 1955 HCR 10, 1933 HCR 2,
    1976 HR 2007, 1937, 1918 and 1922."""
    assert index.resolution_title(text) == want


def test_few_distinctive_words_match_when_all_of_them_are_in_the_other():
    """2023's Prop 129: its printed title runs on into "TEXT OF PROPOS..."; three words all in HCR 2001's title match.
    Two words must be the same two (2008's Prop 102 and SCR 1042: marriage, XXX); one shared word is no match."""
    title = (
        "A CONCURRENT RESOLUTION PROPOSING AN AMENDMENT TO THE CONSTITUTION OF ARIZONA; AMENDING ARTICLE IV, PART 1,"
        " SECTION 1, CONSTITUTION OF ARIZONA; RELATING TO INITIATIVE MEASURES"
    )
    assert index._similar(title, title + " TEXT OF PROPOS") == 1.0
    assert index._similar("ADDING ARTICLE XXX; RELATING TO MARRIAGE", "BY ADDING ARTICLE XXX; MARRIAGE") == 1.0
    assert index._similar("RELATING TO PROBATION", "RELATING TO PROBATION AND PAROLE") == 0.0


def _ev(year, chapter, action):
    return {"year": year, "chapter": chapter, "action": action}


def test_a_number_repealed_or_renumbered_and_added_again_starts_a_new_section():
    """41-1517: renumbered to 49-413 (2002), added for film production (2005, two acts), repealed (2012), added for
    motion pictures (2022, with its own delayed repeal)."""
    events = [
        _ev(2002, "260", "renumber"),
        _ev(2005, "316", "add"),
        _ev(2005, "317", "add"),
        _ev(2008, "291", "amend"),
        _ev(2012, "170", "repeal"),
        _ev(2022, "387", "add"),
        _ev(2022, "387", "repeal"),
    ]
    eras, cur = store._reuse_eras(events)
    assert [(e[1]["year"], e[2], len(e[0])) for e in eras] == [(2005, "renumber", 1), (2022, "repeal", 4)]
    assert cur == events[-2:]
    # a repeal later amended had not taken effect (41-1512: repealed 2001, amended 2002, added 2004), and a repeal
    # and add in one act is a rewrite
    assert store._reuse_eras([_ev(2001, "22", "repeal"), _ev(2002, "283", "amend"), _ev(2004, "235", "add")])[0] == []
    assert store._reuse_eras([_ev(1994, "117", "add"), _ev(2014, "245", "repeal"), _ev(2014, "245", "add")])[0] == []
    # nor one the snapshots show under the same heading either side (2008's trust code)
    assert (
        store._reuse_eras([_ev(2004, "1", "amend"), _ev(2008, "5", "repeal"), _ev(2008, "6", "add")], lambda add: False)[0] == []
    )


def test_validation_takes_the_bodys_number_when_only_it_is_a_known_section():
    # Laws 1998, ch. 1, sec. 265: the title reads 42-7106, the body 42-17106
    import sqlite3

    from azlex_tools import index

    con = sqlite3.connect(":memory:")
    con.executescript("""
        CREATE TABLE coverage (title INTEGER, archived INTEGER, listed INTEGER);
        CREATE TABLE section_versions (section TEXT);
        CREATE TABLE acts (id INTEGER PRIMARY KEY, year INTEGER, title_text TEXT);
        CREATE TABLE act_units (act_id INTEGER, number TEXT, body_z BLOB);
        CREATE TABLE act_sections (id INTEGER PRIMARY KEY, act_id INTEGER, act_section TEXT, action TEXT, section TEXT,
                                   new_number TEXT, basis TEXT, target_kind TEXT, confidence TEXT);
        INSERT INTO coverage VALUES (42, 100, 100);
        INSERT INTO section_versions VALUES ('42-17106');
        INSERT INTO acts VALUES (1, 1998, 'AMENDING SECTION 42-7106, ARIZONA REVISED STATUTES');
        INSERT INTO act_sections VALUES (1, 1, '265', 'amend', '42-7106', NULL,
            'number read as 42-17106 in the body, 42-7106 in the title', 'ars', 'low');
    """)
    stats = index.validate_against_compilations(con, 0.9, 1997, lambda _: None)
    section, basis = con.execute("SELECT section, basis FROM act_sections").fetchone()
    assert section == "42-17106" and "as the body reads it" in basis and stats["corrected"] == 1


def test_councils_table_of_sections_affected_promotes_corrects_and_adds(tmp_path):
    """Laws 2018, ch. 168: the parser read 29-3940 for 29-3910, could not enumerate a repealed chapter's sections,
    and found 29-833 only in the title; Council's table lists all three."""
    import sqlite3

    from azlex_tools import index
    from azlex_tools.session_laws import tosa

    session = tmp_path / "2018" / "53rd-legislature-2nd-regular-session"
    session.mkdir(parents=True)
    rows = [
        {"section": "29-833", "action": "amend", "chapter": "168", "act_section": "1", "effective": "G", "note": None, "page": 1},
        {
            "section": "29-3910",
            "action": "amend",
            "chapter": "168",
            "act_section": "4",
            "effective": "G",
            "note": None,
            "page": 1,
        },
        {
            "section": "29-605.01",
            "action": "repeal",
            "chapter": "168",
            "act_section": "3",
            "effective": "8/31/20",
            "note": None,
            "page": 1,
        },
        {
            "section": "29-3416",
            "action": "transfer",
            "chapter": "168",
            "act_section": "5",
            "effective": "G",
            "note": "(from 41-2067)",
            "page": 1,
        },
    ]
    (session / tosa.OUT_NAME).write_text(tosa.render(session.name, 2018, rows, {"name": "t.pdf", "url": "u"}))
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (1, ?, 2018, 'act', '168', 'p')", (session.name,)
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, basis, target_kind, confidence)"
        " VALUES (1, '1', 'mention', '29-833', 'cited in the act''s title only', 'ars', 'low')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence)"
        " VALUES (1, '4', 'amend', '29-3940', 'ars', 'high')"
    )
    con.execute(
        "INSERT INTO act_units (act_id, number, body_z) VALUES (1, '6', ?)",
        (
            index.z(
                "Sec. 6. Delayed repeal Title 29, chapter 4, Arizona Revised Statutes, is repealed from and after August 31, 2020."
            ),
        ),
    )
    rows.append(
        {
            "section": "29-3920",
            "action": "add",
            "chapter": "168",
            "act_section": "7",
            "effective": "G",
            "note": "Renumbered as 29-3921",
            "page": 2,
        }
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence)"
        " VALUES (1, '7', 'add', '29-3920', 'ars', 'high')"
    )
    rows.append(
        {
            "section": "29-655",
            "action": "repeal",
            "chapter": "168",
            "act_section": "6",
            "effective": None,
            "note": None,
            "page": 2,
        }
    )
    (session / tosa.OUT_NAME).write_text(tosa.render(session.name, 2018, rows, {"name": "t.pdf", "url": "u"}))
    stats = index.reconcile_with_council(con, tmp_path, lambda _: None)
    assert con.execute("SELECT eff_kind, eff_date FROM act_sections WHERE section = '29-655'").fetchone() == (
        "stated",
        "2020-09-01",  # "from and after August 31, 2020": in force the next day
    )
    got = {r[0]: r[1:] for r in con.execute("SELECT section, action, new_number, confidence FROM act_sections")}
    assert got["29-833"] == ("amend", None, "high")  # the title-only mention takes Council's action
    assert got["29-3910"] == ("amend", None, "high")  # read as 29-3940
    assert got["29-605.01"] == ("repeal", None, "high")  # added: the act repeals the whole chapter
    assert got["41-2067"] == ("renumber", "29-3416", "high")  # Council lists the new number, the note the old
    assert (stats["promoted"], stats["corrected"], stats["added"]) == (1, 1, 3)
    # two acts added 29-3920 and Council renumbered this one's: its history is 29-3921's
    assert "29-3920" not in got and got["29-3921"] == ("add", None, "high") and stats["renumbered_by_council"] == 1
    # "repealed from and after August 31, 2020": the repeal keeps Council's date, not the act's year
    assert con.execute("SELECT eff_kind, eff_date FROM act_sections WHERE section = '29-605.01'").fetchone() == (
        "stated",
        "2020-08-31",  # Council's own "8/31/20", as listed
    )
    assert index.council_effective("E (5/29/14)") == ("stated", "2014-05-29") and index.council_effective("G") == (None, None)


def test_a_transfer_council_lists_under_both_numbers_is_applied_once(tmp_path):
    """Council lists 32-2301's transfer as "32-2301 (to 3-3601)" and "3-3601 (from 32-2301)"; 41-151.24's only
    under its old number (Laws 2022, ch. 211)."""
    import sqlite3

    from azlex_tools import index
    from azlex_tools.session_laws import tosa

    session = tmp_path / "2022" / "55th-legislature-2nd-regular-session"
    session.mkdir(parents=True)
    row = {"chapter": "211", "effective": "G", "page": 1, "action": "transfer"}
    rows = [
        {**row, "section": "32-2301", "act_section": "1", "note": "(to 3-3601)"},
        {**row, "section": "3-3601", "act_section": "1", "note": "(from 32-2301)"},
        {**row, "section": "8-369", "act_section": "2", "note": "from 8-368"},
        {**row, "section": "41-151.24", "act_section": "3", "note": "(to 41-1307)"},
    ]
    (session / tosa.OUT_NAME).write_text(tosa.render(session.name, 2022, rows, {"name": "t.pdf", "url": "u"}))
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (1, ?, 2022, 'act', '211', 'p')", (session.name,)
    )
    stats = index.reconcile_with_council(con, tmp_path, lambda _: None)
    got = sorted(con.execute("SELECT section, action, new_number FROM act_sections"))
    assert got == [("32-2301", "renumber", "3-3601"), ("41-151.24", "renumber", "41-1307"), ("8-368", "renumber", "8-369")]
    assert stats["transfer_other_half"] == 1 and stats.get("transfer_unpaired", 0) == 0


def test_councils_conditional_row_goes_on_the_act_section_amending_its_version(tmp_path):
    """Laws 2008, ch. 77 amends 41-2124.01 twice, sec. 1 the version Laws 2007 ch. 292 sec. 12 made and sec. 2 the one
    sec. 13 made; Council lists them by version, no act section: "G (L07, ch 292, sec 12)", "C (L07, ch 292, sec 13)".
    The "C" goes on sec. 2, not on the first row without a date."""
    import sqlite3
    import zlib

    from azlex_tools import index
    from azlex_tools.session_laws import tosa

    session = tmp_path / "2008" / "48th-legislature-2nd-regular-session"
    session.mkdir(parents=True)
    row = {"section": "41-2124.01", "action": "amend", "chapter": "77", "act_section": None, "page": 1}
    rows = [
        {**row, "effective": "G", "note": "(L07, ch 292, sec 12)"},
        {**row, "effective": "C", "note": "(L07, ch 292, sec 13)"},
    ]
    (session / tosa.OUT_NAME).write_text(tosa.render(session.name, 2008, rows, {"name": "t.pdf", "url": "u"}))
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (1, ?, 2008, 'act', '77', 'p')", (session.name,)
    )
    for n in ("12", "13"):
        sec = str(int(n) - 11)
        words = f"Sec. {sec}. Section 41-2124.01, Arizona Revised Statutes, as amended by Laws 2007, chapter 292, section {n}"
        con.execute(
            "INSERT INTO act_units (act_id, number, kind, body_z) VALUES (1, ?, 'amendment', ?)",
            (sec, zlib.compress(f"{words}, is amended to read:".encode())),
        )
        con.execute(
            "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence)"
            " VALUES (1, ?, 'amend', '41-2124.01', 'ars', 'high')",
            (sec,),
        )
    index.reconcile_with_council(con, tmp_path, lambda _: None)
    got = dict(con.execute("SELECT act_section, eff_kind FROM act_sections ORDER BY act_section"))
    assert got == {"1": None, "2": "conditional"}


def test_a_repeal_of_the_title_or_chapter_holding_a_section_is_in_its_history():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (1, 's95', 1995, 'act', '132', 'a'),"
        " (2, 's64', 1964, 'act', '27', 'b'), (3, 's60', 1960, 'act', '9', 'c'), (4, 's78', 1978, 'act', '213', 'd'),"
        " (5, 's84', 1984, 'act', '40', 'e')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, target_kind, scope_title, scope_chapter, basis) VALUES"
        " (1, '1', 'repeal', 'ars', '2', NULL, 'Titles 2, 18 and 28, Arizona Revised Statutes, are repealed'),"
        " (1, '1', 'repeal', 'ars', '28', NULL, 'Titles 2, 18 and 28, Arizona Revised Statutes, are repealed'),"
        " (2, '1', 'repeal', 'ars', '32', '13', NULL), (4, '1', 'repeal', 'ars', '43', NULL, NULL)"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind) VALUES"
        " (3, '1', 'amend', '2-310', 'ars'), (1, '3', 'add', '28-101', 'ars'), (3, '2', 'amend', '32-1301', 'ars'),"
        " (5, '1', 'add', '32-1302', 'ars')"
    )
    con.execute(
        "INSERT INTO section_versions (section, title, chapter, compilation_year, path) VALUES"
        " ('32-1301', 32, '13', 1999, 'x'), ('32-1401', 32, '14', 1999, 'y'), ('32-1302', 32, '13', 1999, 'z')"
    )

    def repeals(sec):
        r = store.get_section_history(con, sec)["result"]
        return [(e["year"], e.get("scope")) for e in r["events"] if e["action"] == "repeal"]

    assert repeals("2-310") == [(1995, "Title 2")]
    assert repeals("28-101") == []  # the act that repealed title 28 added this section anew
    assert repeals("32-1301") == [(1964, "Title 32, chapter 13")] and repeals("32-1401") == []
    # placed in chapter 13 only by the 1999 compilation and first seen in 1984: a later section under the reused number
    assert repeals("32-1302") == []
    assert store._scope_repeals(con, "43-101", set()) == []  # a title-only repeal not stated as "Titles ..." is not trusted


def test_emergency_disputed_needs_council_and_the_summaries():
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind) VALUES"
        " (1, 's11', 2011, 'act', '357', 'a', 'emergency'), (2, 's11', 2011, 'act', '278', 'b', 'emergency')"
    )
    con.executemany(
        "INSERT INTO council_sections (session_slug, section, effective, act_id) VALUES ('s11', ?, ?, ?)",
        [("38-711", "G", 1), ("38-712", "G (RET)", 1), ("31-201", "G", 2)],
    )
    con.executemany(
        "INSERT INTO act_summaries (act_id, chamber, text) VALUES (?, ?, ?)",
        [(1, "senate", "An omnibus pension reform bill."), (2, "senate", "An emergency measure, effective April 27, 2011, ...")],
    )
    assert "two-thirds" in (store._emergency_disputed(con, 1) or "")
    assert store._emergency_disputed(con, 2) is None  # the summary calls it an emergency measure
    con.execute("INSERT INTO council_sections (session_slug, section, effective, act_id) VALUES ('s11', '38-713', 'E', 1)")
    assert store._emergency_disputed(con, 1) is None  # Council lists a section as emergency


def test_scoped_transfer_reaches_the_chapters_sections():
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (1, 's85', 1985, 'act', '190', 'a'),"
        " (2, 's70', 1970, 'act', '12', 'b')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, target_kind, scope_title, scope_chapter, basis, confidence)"
        " VALUES (1, '5', 'renumber', 'ars', '9', '6', 'Title 9, chapter 6 ... is transferred and renumbered for placement"
        " in title 48 ... as chapter 4', 'high')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind) VALUES (2, '1', 'amend', '9-601', 'ars')"
    )
    con.execute(
        "INSERT INTO section_versions (section, title, chapter, compilation_year, path) VALUES ('9-601', 9, '6', 1999, 'x')"
    )
    ev = [e for e in store.get_section_history(con, "9-601")["result"]["events"] if e["action"] == "renumber"]
    assert [(e["year"], e["basis"][:26]) for e in ev] == [(1985, "transferred with Title 9, ")]


def test_a_scoped_transfer_does_not_reach_a_number_whose_section_had_been_repealed():
    """36-1703: added 1967, repealed 1970, added again 2010 in title 36, chapter 14, article 1. Laws 1986, ch. 368 moved
    chapter 14's article 1; the number then held no section, so the transfer is not an event of either section."""
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_date) VALUES"
        " (1, 's67', 1967, 'act', '2', 'a', '1967-02-09'), (2, 's70', 1970, 'act', '164', 'b', '1970-05-18'),"
        " (3, 's86', 1986, 'act', '368', 'c', '1986-08-13'), (4, 's10', 2010, 'act', '280', 'd', '2010-07-29')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, scope_title, scope_chapter,"
        " scope_article, confidence) VALUES (1, '1', 'add', '36-1703', 'ars', NULL, NULL, NULL, 'high'),"
        " (2, '1', 'repeal', '36-1703', 'ars', NULL, NULL, NULL, 'high'),"
        " (3, '37', 'renumber', NULL, 'ars', '36', '14', '1', 'high'),"
        " (4, '1', 'add', '36-1703', 'ars', NULL, NULL, NULL, 'high')"
    )
    con.execute(
        "INSERT INTO section_versions (section, title, chapter, article, compilation_year, path)"
        " VALUES ('36-1703', 36, '14', '1', 2024, 'x')"
    )
    h = store.get_section_history(con, "36-1703")["result"]
    every = h["events"] + [e for era in h.get("reused_number_eras") or [] for e in era["events"]]
    assert [(e["year"], e["action"]) for e in every if e["year"] == 1986] == []
    # a compilation after the repeal and before the act holds the section: the repeal is not taken as its end
    con.execute(
        "INSERT INTO section_versions (section, title, chapter, article, compilation_year, path)"
        " VALUES ('36-1703', 36, '14', '1', 1980, 'y')"
    )
    h = store.get_section_history(con, "36-1703")["result"]
    every = h["events"] + [e for era in h.get("reused_number_eras") or [] for e in era["events"]]
    assert [(e["year"], e["action"]) for e in every if e["year"] == 1986] == [(1986, "renumber")]
    con.execute("DELETE FROM section_versions WHERE compilation_year = 1980")
    # a repeal a later act cancelled, or repealed before its day, never took effect: no end either
    real = store._repeal_date_moved
    for gone in ({"by": None, "date": None, "cancelled": {"by": "Laws 1969, ch. 9", "effective": "1969-05-01"}}, None):
        store._repeal_date_moved = lambda con, e, gone=gone: gone if e.get("year") == 1970 else real(con, e)
        try:
            h = store.get_section_history(con, "36-1703")["result"]
        finally:
            store._repeal_date_moved = real
        every = h["events"] + [e for era in h.get("reused_number_eras") or [] for e in era["events"]]
        assert [(e["year"], e["action"]) for e in every if e["year"] == 1986] == ([(1986, "renumber")] if gone else [])
    # the act section names the section in its own text (a list or table): the transfer stands, end or not
    import zlib

    con.execute(
        "INSERT INTO act_units (act_id, number, body_z) VALUES (3, '37', ?)",
        (zlib.compress(b"Sec. 37. Title 36, chapter 14, article 1 ... is transferred: 36-1701 as 49-401, 36-1703 as 49-403."),),
    )
    h = store.get_section_history(con, "36-1703")["result"]
    every = h["events"] + [e for era in h.get("reused_number_eras") or [] for e in era["events"]]
    assert [(e["year"], e["action"]) for e in every if e["year"] == 1986] == [(1986, "renumber")]
    con.execute("UPDATE act_units SET body_z = ? WHERE act_id = 3", (zlib.compress(b"Sec. 37. ... 36-1703.01 as 49-404."),))
    h = store.get_section_history(con, "36-1703")["result"]
    every = h["events"] + [e for era in h.get("reused_number_eras") or [] for e in era["events"]]
    assert [(e["year"], e["action"]) for e in every if e["year"] == 1986] == []  # another number, not this one
    con.execute("DELETE FROM act_units")
    con.execute("DELETE FROM act_sections WHERE act_id = 2")  # never repealed: the transfer reaches it
    h = store.get_section_history(con, "36-1703")["result"]
    every = h["events"] + [e for era in h.get("reused_number_eras") or [] for e in era["events"]]
    assert [(e["year"], e["action"]) for e in every if e["year"] == 1986] == [(1986, "renumber")]


def test_a_rejected_measures_repeal_after_only_its_own_add_ends_no_era():
    """36-3203: 1984 Proposition 302 (S.C.R. 1001, rejected) added it and its text, printed in the 1985 volume, repeals
    it; Laws 1992, ch. 193 added it. Nothing before 1992 took effect: one section, no earlier era. A repeal by such a
    measure after a section that did take effect still parts the number (36-3206: Laws 1985, ch. 199's add)."""
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_kind, effective_date) VALUES"
        " (1, 's84', 1984, 'measure', 'PROP-302', 'a', 'rejected', NULL),"
        " (2, 's85', 1985, 'measure', 'PROP-302', 'b', 'rejected', NULL),"
        " (3, 's92', 1992, 'act', '193', 'c', 'general', '1992-09-30'),"
        " (4, 's85', 1985, 'act', '199', 'd', 'general', '1985-08-07')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence) VALUES"
        " (1, '15', 'add', '36-3203', 'ars', 'high'), (2, '20', 'repeal', '36-3203', 'ars', 'high'),"
        " (3, '1', 'add', '36-3203', 'ars', 'high')"
    )
    h = store.get_section_history(con, "36-3203")["result"]
    assert not h.get("reused_number_eras")
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence) VALUES (4, '1', 'add', '36-3203', 'ars', 'high')"
    )
    h = store.get_section_history(con, "36-3203")["result"]
    assert [[(e["year"], e["action"]) for e in era["events"]] for era in h.get("reused_number_eras") or []] == [
        [(1984, "add"), (1985, "add"), (1985, "repeal")]
    ]


def test_a_session_with_no_roster_is_kept_for_its_volume():
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    slug = "2nd-legislature-1st-regular-session"
    con.execute("INSERT INTO sessions (slug, year, legislature, session) VALUES (?, 1915, 2, '1st-regular')", (slug,))
    con.execute(
        "INSERT INTO volumes (session_slug, dir, year, node_id, title, source_url, page_count) VALUES (?, ?, 1915, ?, ?, ?, ?)",
        (slug, "session-laws", "20988", "Session laws, 1915", "https://azmemory.azlibrary.gov/nodes/view/20988", 400),
    )
    got = store.get_legislature(con, slug)
    [s] = got["result"]["sessions"]
    assert s["members"] == [] and s["volumes"][0]["source_url"].endswith("/20988")
    assert "not_found" in {c["code"] for c in got["caveats"]}
    # a filter asks for members, and there are none
    assert store.get_legislature(con, slug, chamber="senate")["caveats"][0]["code"] == "not_found"


def test_a_special_session_takes_the_roster_of_its_legislature():
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.executemany(
        "INSERT INTO sessions (slug, year, legislature, session, convened) VALUES (?, ?, 31, ?, ?)",
        [
            ("31st-legislature-1st-regular-session", 1973, "1st Regular Session", "1973-01-08"),
            ("31st-legislature-2nd-regular-session", 1974, "2nd Regular Session", "1974-01-14"),
            ("31st-legislature-2nd-special-session", 1974, "2nd Special Session", "1974-06-26"),
        ],
    )
    con.executemany(
        "INSERT INTO members (session_slug, year, chamber, name, district) VALUES (?, ?, 'senate', ?, 5)",
        [
            ("31st-legislature-1st-regular-session", 1973, "First Roster"),
            ("31st-legislature-2nd-regular-session", 1974, "Second Roster"),
        ],
    )
    got = store.get_legislature(con, "31st-legislature-2nd-special-session")
    [s] = got["result"]["sessions"]
    assert s["roster_from"] == "31st-legislature-2nd-regular-session" and [m["name"] for m in s["members"]] == ["Second Roster"]
    assert "roster_from_other_session" in {c["code"] for c in got["caveats"]}
    assert store.get_legislature(con, "31st-legislature-2nd-special-session", district=5)["result"]["sessions"][0]["members"]
    # a session with its own roster keeps it
    assert store.get_legislature(con, "31st-legislature-1st-regular-session")["result"]["sessions"][0]["roster_from"] is None


def test_a_build_with_worker_processes_is_the_same_index(tmp_path, synthetic_index):
    import sqlite3

    from tests.conftest import build_synthetic_index

    dbp = tmp_path / "par.sqlite"
    stats = build_synthetic_index(tmp_path / "ars", dbp, workers=2)
    assert set(stats["phase_seconds"]) >= {"compilations", "acts", "validation", "people", "sections"}
    one, two = sqlite3.connect(synthetic_index[0]), sqlite3.connect(dbp)
    tables = [r[0] for r in one.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'fts_%'")]
    for t in tables:
        if t == "meta":
            continue
        assert (
            one.execute(f"SELECT * FROM {t} ORDER BY rowid").fetchall()
            == two.execute(f"SELECT * FROM {t} ORDER BY rowid").fetchall()
        ), t


@pytest.mark.parametrize(
    "asked,label",
    [
        ("RC1928 2158", "RC1928 2158"),
        ("rs 1913 civil 2498", "RS1913 Civil 2498"),
        ("RS1901 Penal Code ¶ 944", "RS1901 Penal 944"),
        ("AC1939 § 38-502", "AC1939 38-502"),
        ("38-502", None),
        ("RS1913 2498", None),  # the Revised Statutes number the Civil and Penal Codes each on its own
    ],
)
def test_a_section_of_a_code_before_the_ars_is_asked_for_by_its_label(asked, label):
    assert store.normalize_old_code(asked) == label


def test_the_history_of_a_section_of_a_code_before_the_ars_is_its_acts():
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute("INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (1, 's', 1931, 'act', '43', 'a')")
    con.execute("INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (2, 't', 1968, 'act', '88', 'b')")
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence)"
        " VALUES (1, '35', 'amend', 'RC1928 2158', 'rc1928', 'high'), (2, '1', 'add', '38-502', 'ars', 'high')"
    )
    got = store.get_section_history(con, "RC1928 § 2158")
    assert [(e["year"], e["chapter"], e["action"]) for e in got["result"]["events"]] == [(1931, "43", "amend")]
    assert got["result"]["snapshots"] == [] and got["caveats"][0]["code"] == "older_code"
    assert store.get_section_history(con, "RC1928 9999")["caveats"][1]["code"] == "not_found"


def test_committee_seats_and_offices_go_to_the_one_person_their_name_fits():
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    slug = "50th-legislature-1st-regular-session"
    for mid, pid, key, name, nk in [
        (1, 1, "smith-steve-50-senate", "Smith, Steve", "steve smith"),
        (2, 2, "smith-david-50-senate", "Smith, David Burnell", "david burnell smith"),
    ]:
        con.execute(
            "INSERT INTO members (id, session_slug, year, chamber, name, surname_key, name_key) VALUES (?,?,2011,'senate',?,'smith',?)",
            (mid, slug, name, nk),
        )
        con.execute(
            "INSERT INTO persons (id, key, name, first_year, last_year, legislatures) VALUES (?,?,?,2011,2014,1)",
            (pid, key, name),
        )
        con.execute(
            "INSERT INTO person_members (member_id, person_id, legislature, linked_by) VALUES (?,?,50,'first')", (mid, pid)
        )
    seat = "INSERT INTO committees (session_slug, year, chamber, committee, role, name, surname_key, name_key) VALUES (?,2011,'senate',?,?,?,'smith',?)"
    con.execute(seat, (slug, "Rules", "chair", "Steve Smith", "steve smith"))
    con.execute(seat, ("50th-legislature-2nd-special-session", "Judiciary", "member", "Dave Smith", "dave smith"))  # nickname
    con.execute(seat, (slug, "Ethics", "member", "Smith", "smith"))  # either Smith
    con.execute(
        "INSERT INTO committees (session_slug, year, chamber, committee, role, name, surname_key, name_key)"
        " VALUES (?,2011,'joint','Legislative Budget','member','Steve Smith','smith','steve smith')",
        (slug,),
    )  # a joint committee: either chamber's member
    con.execute(
        "INSERT INTO officials (session_slug, year, body, office, name, surname_key, name_key)"
        " VALUES (?, 2013, 'Senate', 'President', 'Steve Smith', 'smith', 'steve smith')",
        ("51st-legislature-1st-regular-session",),
    )
    seats = {(c["committee"], c["person_id"]) for c in store.find_person(con, "Smith")["result"]["committees"]}
    assert seats == {
        ("Rules", "smith-steve-50-senate"),
        ("Judiciary", "smith-david-50-senate"),
        ("Ethics", None),
        ("Legislative Budget", "smith-steve-50-senate"),
    }
    con.execute("DELETE FROM person_members WHERE member_id = 2")  # one Smith left: "Smith" is his
    assert {(c["committee"], c["person_id"]) for c in store.find_person(con, "Smith")["result"]["committees"]} >= {
        ("Ethics", "smith-steve-50-senate")
    }
    got = store.get_person(con, "smith-steve-50-senate")["result"]
    # with the other Smith unlinked, "Smith" on Ethics is his too
    assert [(c["committee"], c["role"]) for c in got["committees"]] == [
        ("Ethics", "member"),
        ("Legislative Budget", "member"),
        ("Rules", "chair"),
    ]
    assert got["offices"] == [
        {"session_slug": "51st-legislature-1st-regular-session", "year": 2013, "body": "Senate", "office": "President"}
    ]


def test_get_title_lists_chapters_and_sections(db):
    r = store.get_title(db, 13)
    res = r["result"]
    assert res["title"] == 13 and res["compilation_year"] in res["years"]
    secs = [s["section"] for ch in res["chapters"] for s in ch["sections"] + [x for a in ch["articles"] for x in a["sections"]]]
    assert "13-4517" in secs and len(secs) == res["sections"]
    assert [ch["name"] for ch in res["chapters"] if ch["chapter"] == "36"] == ["FAMILY OFFENSES"]
    early = store.get_title(db, 13, year=1900)
    assert early["result"]["compilation_year"] == res["years"][0] and early["caveats"][0]["code"] == "no_snapshot"
    assert store.get_title(db, 999)["caveats"][0]["code"] == "not_found"


def test_an_older_codes_label_is_never_read_as_the_ars_section_of_its_number(db):
    # "AC1939 38-502" is the 1939 Code's section: get_section, diff_section and get_citations must not answer with
    # A.R.S. 13-4517's text for "AC1939 13-4517"
    assert store.normalize_section("AC1939 13-4517") is None and store.normalize_section("A.R.S. § 13-4517") == "13-4517"
    for got in (
        store.get_section(db, "AC1939 13-4517"),
        store.diff_section(db, "AC1939 13-4517", 2003, 2004),
        store.get_citations(db, "AC1939 13-4517"),
    ):
        assert got["result"] is None and got["caveats"][0]["code"] == "not_found"


def test_floor_votes_and_sponsors_by_bill_person_and_page(db):
    con = db
    votes = store.get_floor_votes(con, 2023, bill="SB 1454")["result"]
    assert [(v["chamber"], v["outcome"]) for v in votes["floor_votes"]] == [("senate", "passed"), ("house", "passed")]
    assert votes["total"] == 2 and votes["floor_votes"][0]["act_id"]
    senate = votes["floor_votes"][0]["votes"]["yes"]
    assert senate[0]["member"] == "Ken Bennett" and senate[0]["person_id"]
    assert senate[1] == {"printed": "Doe"}  # a name no roster member fits
    assert {v["question"] for v in votes["floor_votes"]} == {"measure"}
    assert store.get_floor_votes(con, 2023, question="amendment")["result"] is None
    bliss = store.get_floor_votes(con, 2023, name="Bliss")["result"]["member"]["person_id"]
    mine = store.get_floor_votes(con, person_id=bliss)["result"]
    assert mine["member"]["person_id"] == bliss and mine["total"] == 2
    # newest first, with counts over every vote matched
    assert [(v["measure"], v["member_vote"], v["with_majority"]) for v in mine["floor_votes"]] == [
        ("HB2162", "no", True),
        ("SB1454", "yes", True),
    ]
    assert mine["counts"] == {
        "yes": 1,
        "no": 1,
        "not_voting": 0,
        "with_majority": 2,
        "against_majority": 0,
        "years": [2023, 2023],
    }
    oldest = store.get_floor_votes(con, person_id=bliss, order="asc")["result"]["floor_votes"]
    assert [v["measure"] for v in oldest] == ["SB1454", "HB2162"]
    against = store.get_floor_votes(con, person_id=bliss, with_majority=False)["result"]
    assert against["total"] == 0 and against["counts"]["with_majority"] == 2
    assert store.get_floor_votes(con, person_id=bliss, with_majority=True)["result"]["total"] == 2
    # the session's list, paged and narrowed by outcome
    page = store.get_floor_votes(con, "56th-legislature-1st-regular-session", limit=2)
    assert page["result"]["total"] == 3 and len(page["result"]["floor_votes"]) == 2
    assert any(c["code"] == "truncated" for c in page["caveats"])
    rest = store.get_floor_votes(con, "2023", limit=2, offset=2)["result"]["floor_votes"]
    assert [v["measure"] for v in rest] == ["HB2162"]
    assert [v["measure"] for v in store.get_floor_votes(con, 2023, outcome="failed")["result"]["floor_votes"]] == ["HB2162"]
    assert store.get_floor_votes(con)["result"] is None  # neither a year nor a person
    # sponsors: by bill, and by person across terms
    (prime,) = store.get_sponsors(con, 2023, bill="SB1454")["result"]["sponsors"]
    assert (prime["member"], prime["role"], prime["act_id"] is not None) == ("Ken Bennett", "prime", True)
    bennett = store.get_sponsors(con, person_id=prime["person_id"])["result"]
    assert [(s["measure"], s["role"]) for s in bennett["sponsors"]] == [("SB1454", "prime"), ("HB2162", "cosponsor")]
    assert bennett["person"]["person_id"] == prime["person_id"]


def test_the_journal_records_a_bill_passed_without_its_emergency():
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(
        "CREATE TABLE acts (id INTEGER PRIMARY KEY, effective_kind TEXT);"
        "CREATE TABLE floor_votes (id INTEGER PRIMARY KEY, act_id INTEGER, chamber TEXT, date TEXT, page INTEGER,"
        " yes INTEGER, no INTEGER, notes TEXT, outcome_basis TEXT, motion TEXT);"
        "INSERT INTO acts VALUES (1, 'emergency'), (2, 'emergency');"
        "INSERT INTO floor_votes VALUES (1, 1, 'senate', '2008-06-16', 420, 16, 8,"
        " '[\"Senate Bill 1238 passed without the emergency.\"]', 'stated', 'third reading');"
        # a later vote with the two-thirds: the emergency stands
        "INSERT INTO floor_votes VALUES (2, 2, 'house', '2015-03-01', 100, 34, 23, '[\"Without Emergency\"]',"
        " 'count: a majority, short of the two-thirds for the emergency: passed without it', 'third reading');"
        "INSERT INTO floor_votes VALUES (3, 2, 'house', '2015-03-20', 300, 45, 12, NULL, 'count', 'final reading');"
    )
    assert "2008-06-16 (16-8, page 420)" in (store._emergency_disputed(con, 1) or "")
    # the build gives the general effective date, keeps the printed clause, and says why
    con.executescript(
        "ALTER TABLE acts ADD COLUMN session_slug TEXT; ALTER TABLE acts ADD COLUMN effective_date TEXT;"
        " ALTER TABLE acts ADD COLUMN effective_note TEXT;"
        " UPDATE acts SET session_slug = '48th-legislature-2nd-regular-session', effective_date = '2008-06-19';"
        " CREATE TABLE sessions (slug TEXT, general_effective_date TEXT);"
        " INSERT INTO sessions VALUES ('48th-legislature-2nd-regular-session', '2008-09-26');"
    )
    from azlex_tools import index

    assert index.fix_failed_emergencies(con, lambda *a: None) == 1
    assert tuple(con.execute("SELECT effective_kind, effective_date FROM acts WHERE id = 1").fetchone()) == (
        "general",
        "2008-09-26",
    )
    assert "general effective date is given" in (store._emergency_disputed(con, 1) or "")
    assert tuple(con.execute("SELECT effective_kind FROM acts WHERE id = 2").fetchone()) == ("emergency",)
    assert emergency.passed_without_emergency(con, 2) is None


def test_an_emergency_measure_passed_over_a_veto_short_of_three_fourths_takes_the_general_date():
    # the 1947 rows: SB54 (ch. 79) passed over the veto 14-4 of 19 senators and, on the second try, 39-16 of 58
    # representatives, short of three-fourths (15, 44); HB309 (ch. 80) 15-4 and 52-2 reached it; SB7 of the 1st special
    # session (ch. 5) 13-4 and 39-17
    import sqlite3

    from azlex_tools import index

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(
        "CREATE TABLE acts (id INTEGER PRIMARY KEY, session_slug TEXT, chapter TEXT, bill TEXT, effective_kind TEXT,"
        " effective_date TEXT, effective_note TEXT);"
        "CREATE TABLE sessions (slug TEXT, general_effective_date TEXT);"
        "CREATE TABLE floor_votes (id INTEGER PRIMARY KEY, act_id INTEGER, year INTEGER, chamber TEXT, date TEXT,"
        " page INTEGER, yes INTEGER, no INTEGER, notes TEXT, outcome TEXT, outcome_basis TEXT, motion TEXT);"
        "INSERT INTO sessions VALUES ('18th-legislature-1st-regular-session', '1947-06-19'),"
        " ('18th-legislature-1st-special-session', '1947-09-22');"
        "INSERT INTO acts VALUES (3019, '18th-legislature-1st-regular-session', '79', 'SB54', 'emergency', '1947-03-15', NULL),"
        " (3021, '18th-legislature-1st-regular-session', '80', 'HB309', 'emergency', '1947-03-19', NULL),"
        " (3065, '18th-legislature-1st-special-session', '5', 'SB7', 'emergency', '1947-06-19', NULL);"
        "INSERT INTO floor_votes VALUES"
        " (199, 3019, 1947, 'senate', '1947-03-17', 481, 14, 4, NULL, 'passed', 'journal', 'veto override'),"
        " (503, 3019, 1947, 'house', '1947-03-18', 611, 32, 19, NULL, 'failed', 'journal', 'veto override'),"
        " (506, 3019, 1947, 'house', '1947-03-19', 615, 39, 16, NULL, 'passed', 'journal', 'veto override'),"
        " (275, 3021, 1947, 'senate', '1947-03-19', 500, 15, 4, NULL, 'passed', 'journal', 'veto override'),"
        " (514, 3021, 1947, 'house', '1947-03-19', 616, 52, 2, NULL, 'passed', 'journal', 'veto override'),"
        " (566, 3065, 1947, 'senate', '1947-06-23', 50, 13, 4, NULL, 'passed', 'journal', 'veto override'),"
        " (579, 3065, 1947, 'house', '1947-06-23', 76, 39, 17, NULL, 'passed', 'journal', 'veto override');"
    )
    why = emergency.passed_without_emergency(con, 3019)
    assert why and "House passed it over the Governor's veto on 1947-03-19 by 39-16 (page 615)" in why
    assert "short of the 44 of its 58 seats, three-fourths" in why
    assert emergency.passed_without_emergency(con, 3021) is None
    assert index.fix_failed_emergencies(con, lambda *a: None) == 2
    got = {r[0]: tuple(r[1:]) for r in con.execute("SELECT id, effective_kind, effective_date FROM acts")}
    assert got == {3019: ("general", "1947-06-19"), 3021: ("emergency", "1947-03-19"), 3065: ("general", "1947-09-22")}
    text = store._emergency_disputed(con, 3065) or ""
    assert "short of the three-fourths an emergency measure needs" in text and "general effective date is given" in text


def test_the_journals_sentence_passed_without_the_emergency_is_read_on_the_last_passage_vote():
    # the Senate journals of 1947-1953 say it only in the vote's sentence: 1952 HB71 (ch. 46) is filled; 1948 5th s.s.
    # HB32 (ch. 19) was reconsidered and "passed with the emergency" on its final reading, which governs; 1952 HB137
    # (ch. 83) passed its final reading 14-4 with no word of the clause, so the earlier sentence does not decide it
    import sqlite3

    from azlex_tools import index

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(
        "CREATE TABLE acts (id INTEGER PRIMARY KEY, session_slug TEXT, effective_kind TEXT, effective_date TEXT,"
        " effective_note TEXT);"
        "CREATE TABLE sessions (slug TEXT, general_effective_date TEXT);"
        "CREATE TABLE floor_votes (id INTEGER PRIMARY KEY, act_id INTEGER, year INTEGER, chamber TEXT, date TEXT,"
        " page INTEGER, yes INTEGER, no INTEGER, notes TEXT, outcome TEXT, outcome_basis TEXT, motion TEXT, title TEXT,"
        " context TEXT);"
        "INSERT INTO sessions VALUES ('20th-legislature-2nd-regular-session', '1952-06-26'),"
        " ('18th-legislature-5th-special-session', '1948-06-11');"
        "INSERT INTO acts VALUES (3701, '20th-legislature-2nd-regular-session', 'emergency', '1952-03-14', NULL),"
        " (3128, '18th-legislature-5th-special-session', 'emergency', '1948-03-11', NULL),"
        " (3742, '20th-legislature-2nd-regular-session', 'emergency', '1952-03-21', NULL);"
    )
    rows = [
        (2564, 3701, 1952, "house", "1952-02-08", 240, 66, 2, "third reading", "An Act, relating to federal-state agreement", None),
        (2398, 3701, 1952, "senate", "1952-03-10", 311, 10, 8, "third reading", None,
         "House Bill No. 71, relating to federal-state agreement on social security benefits, was read the third time in"
         " full, and passed without the emergency on roll call, which resulted: Ayes 10, Noes 8, not voting 1, as follows:"),
        (839, 3128, 1948, "senate", "1948-03-11", 140, 12, 7, "third reading", None,
         "House Bill No. 32, relating to budget and tax levy limitation, was read the third time in full, and passed"
         " without the emergency on roll call, which resulted: Ayes 12, Noes 7, as follows:"),
        (845, 3128, 1948, "senate", "1948-03-11", 143, 12, 7, "reconsider", None,
         "Mr. Kimball moved that the Senate reconsider its action whereby it passed House Bill No. 32, relating to budget"
         " and tax levy limitation, without the emergency. The motion was agreed to on roll call, which resulted: Ayes"
         " 12, Noes 7, as follows:"),
        (846, 3128, 1948, "senate", "1948-03-11", 143, 13, 6, "final reading", None,
         "House Bill No. 32, relating to budget and tax levy limitation, was read the final time in full, and passed with"
         " the emergency on roll call, which resulted: Ayes 13, Noes 6, as follows:"),
        (2438, 3742, 1952, "senate", "1952-03-15", 391, 11, 8, "third reading", None,
         "House Bill No. 137, relating to state participation in federal welfare plan, was read the third time in full,"
         " and passed without the emergency on roll call, which resulted: Ayes 11, Noes 8, as follows:"),
        (2458, 3742, 1952, "senate", "1952-03-17", 408, 14, 4, "final reading", None,
         "House Bill No. 137, relating to-state participation in federal welfare plan, which was retained under the order"
         " of business, third reading of bills, on March 15, 1952, was read in full the final time, and passed on roll"
         " call, which resulted: Ayes 14, Noes 4, not voting 1, as follows:"),
    ]  # fmt: skip
    con.executemany("INSERT INTO floor_votes VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, 'passed', 'count', ?, ?, ?)", rows)
    assert emergency.passed_without_emergency(con, 3701) == (
        "the Senate journal records its vote of 1952-03-10 (10-8, page 311) as passing without the emergency"
    )
    assert emergency.passed_without_emergency(con, 3128) is None
    assert emergency.passed_without_emergency(con, 3742) is None
    assert index.fix_failed_emergencies(con, lambda *a: None) == 1
    got = {r[0]: tuple(r[1:]) for r in con.execute("SELECT id, effective_kind, effective_date FROM acts")}
    assert got == {3701: ("general", "1952-06-26"), 3128: ("emergency", "1948-03-11"), 3742: ("emergency", "1952-03-21")}


def test_a_partial_term_is_the_members_own_not_the_predecessors_or_successors():
    from azlex_mcp.store import _member_partial

    burch = "Kiana Sears was appointed by the Maricopa County Board of Supervisors on March 26, 2025, to fill the vacancy left by the resignation of Senator Eva Burch on March 14, 2025."
    rows = _member_partial(
        [
            {
                "name": "KERR, Sine",
                "note": "Sworn in January 8, 2018 to replace Steve Montenegro who resigned December 15, 2017.",
            },
            {"name": "Eva Burch", "note": burch},
            {"name": "Kiana Sears", "note": burch},
            {"name": "SMITH, Joe", "note": "Resigned July 28, 2017"},
        ]
    )
    got = [(r["partial_term"]["joined_mid_term"], r["partial_term"]["left_mid_term"]) for r in rows]
    assert got == [(True, False), (False, True), (True, False), (False, True)]


def test_a_section_number_in_a_query_with_fts_syntax_is_one_term():
    from azlex_mcp.store import _fts_query

    assert _fts_query('"health fund" tobacco 42-3371') == '"health fund" tobacco "42-3371"'
    assert _fts_query("water OR 45-401*") == 'water OR "45-401"*'


def test_a_ballot_measure_takes_effect_on_proclamation_not_the_sessions_general_date():
    import sqlite3

    from azlex_tools.index import fix_measure_effective

    con = sqlite3.connect(":memory:")
    con.execute(
        "CREATE TABLE acts (id INTEGER, session_slug TEXT, year INTEGER, chapter TEXT, kind TEXT, effective_kind TEXT, effective_date TEXT,"
        " effective_uncertain INTEGER, effective_note TEXT)"
    )
    con.execute(
        "CREATE TABLE ballot_measures (session_slug TEXT, number INTEGER, election TEXT, passed INTEGER, yes INTEGER, no INTEGER)"
    )
    s = "50th-legislature-1st-regular-session"
    con.executemany(
        "INSERT INTO acts VALUES (?,?,2011,?,?,?,?,0,NULL)",
        [(1, s, "PROP-203", "measure", "general", "2011-07-20"), (2, s, "12", "act", "general", "2011-07-20")],
    )
    con.execute("INSERT INTO ballot_measures VALUES (?, 203, '2010 General', 1, NULL, NULL)", (s,))
    assert fix_measure_effective(con, lambda *a: None) == 1
    got = con.execute(
        "SELECT id, effective_kind, effective_date, effective_uncertain, effective_note FROM acts ORDER BY id"
    ).fetchall()
    # the election's day, the earliest it can be: a section as of June 2010 does not take it
    assert got[0][:4] == (1, "proclamation", "2010-11-02", 1) and "2010 General election" in got[0][4]
    assert got[1][1:3] == ("general", "2011-07-20")  # an act keeps the general date


def test_the_next_chapters_title_after_an_acts_filing_line_is_not_its_text():
    from azlex_tools.index import _trim_trailer

    filed = "Filed in the Office of the Secretary of State July 6, 2022."
    assert _trim_trailer(
        f"Sec. 4. Retroactivity\n\n{filed}\n\nARIZONA MOTION PICTURE PRODUCTION PROGRAM— INCOME TAX CREDITS"
    ) == (f"Sec. 4. Retroactivity\n\n{filed}")
    assert _trim_trailer(f"{filed}\n\nSec. 5. Effective date") == f"{filed}\n\nSec. 5. Effective date"


def test_a_measures_printed_vote_after_its_filing_line_is_kept():
    from azlex_tools.index import _trim_trailer

    filed = "Filed in the Office of the Secretary of State December 1, 1986."
    assert _trim_trailer(f"{filed}\n\n301 YES — 223,335 301 NO — 138,267\n\n170 LAWS OF ARIZONA") == (
        f"{filed}\n\n301 YES — 223,335 301 NO — 138,267"
    )


def test_a_measures_proclamation_note_is_no_failed_emergency():
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE acts (id INTEGER, effective_kind TEXT, effective_note TEXT)")
    con.execute("INSERT INTO acts VALUES (1, 'proclamation', 'Takes effect on the governor''s proclamation of the canvass.')")
    con.execute("INSERT INTO acts VALUES (2, 'general', 'The act prints an emergency clause, but the journal ...')")
    con.execute("INSERT INTO acts VALUES (3, 'rejected', 'Rejected by the voters, 207,369 to 487,795: it never took effect.')")
    assert store._emergency_disputed(con, 1) is None
    assert "failed its two-thirds vote" in (store._emergency_disputed(con, 2) or "")  # a failed emergency still says so
    assert store._emergency_disputed(con, 3) is None  # a rejected measure is no failed clause


def test_a_snapshot_gap_with_no_act_says_whether_the_sessions_in_between_could_hide_one(db, synthetic_index, tmp_path):
    import shutil
    import sqlite3

    # the synthetic index has acts for few sessions: no act after the 2003 snapshot, but sessions without acts
    gap = next(c for c in store.get_section(db, "13-4517", as_of="2022")["caveats"] if c["code"] == "snapshot_gap")
    assert gap["acts"] == [] and "51st-legislature-1st-regular-session" in gap["sessions"]
    assert "no acts indexed" in gap["text"] and "is not known" in gap["text"]
    # every session in between indexed and no act: probably unchanged, unconfirmed
    copy = tmp_path / "all_indexed.sqlite"
    shutil.copy(synthetic_index[0], copy)
    with sqlite3.connect(copy) as con:
        con.execute("UPDATE sessions SET acts_indexed = 1")
    full = store.open_db(copy)
    gap = next(c for c in store.get_section(full, "13-4517", as_of="2022")["caveats"] if c["code"] == "snapshot_gap")
    assert "sessions" not in gap and "probably unchanged" in gap["text"] and "is not known" not in gap["text"]


def test_a_snapshot_gap_with_no_act_stays_not_known_where_the_parser_read_too_little(synthetic_index, tmp_path):
    import shutil
    import sqlite3

    copy = tmp_path / "weak.sqlite"
    shutil.copy(synthetic_index[0], copy)
    with sqlite3.connect(copy) as con:
        con.execute("UPDATE sessions SET acts_indexed = 1")
        # an act with no changes, put in a session inside the 2003-2022 gap, its units mostly unread
        aid = con.execute("SELECT id FROM acts WHERE units_total = 0 LIMIT 1").fetchone()[0]
        con.execute(
            "UPDATE acts SET session_slug = '51st-legislature-1st-regular-session', units_classified = 1, units_total = 10"
            " WHERE id = ?",
            (aid,),
        )
    gap = next(
        c for c in store.get_section(store.open_db(copy), "13-4517", as_of="2022")["caveats"] if c["code"] == "snapshot_gap"
    )
    assert gap["acts"] == [] and gap["parser_recall"] == {"51st-legislature-1st-regular-session": 0.1}
    assert "under 95%" in gap["text"] and "is not known" in gap["text"]


def test_a_call_inside_the_journals_years_gets_a_short_note_the_full_one_in_coverage(db):
    r = store.get_floor_votes(db, 2023, bill="SB 1454")
    note = next(c["text"] for c in r["caveats"] if c["code"] == "parser_recall")
    assert note != store.FLOOR_VOTE_GAPS and "floor vote gaps note" in note and "`" not in note
    assert r["coverage"]["floor_vote_gaps"] == store.FLOOR_VOTE_GAPS
    s = store.get_sponsors(db, 2023, bill="SB 1454")
    if s["result"]:
        note = next(c["text"] for c in s["caveats"] if c["code"] == "parser_recall")
        assert note != store.SPONSOR_GAPS and s["coverage"]["sponsor_gaps"] == store.SPONSOR_GAPS


def test_an_act_referred_to_the_voters_is_linked_to_its_proposition_and_one_rejected_never_took_effect():
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute("INSERT INTO sessions (slug, year) VALUES ('39th-legislature-4th-special-session', 1990)")
    con.execute("INSERT INTO sessions (slug, year) VALUES ('39th-legislature-1st-special-session', 1989)")
    title = "RELATING TO GENERAL PROVISIONS; PROVIDING THAT THE THIRD MONDAY IN JANUARY IS A LEGAL HOLIDAY"
    for slug, ch, bill, t in [
        ("39th-legislature-4th-special-session", "1", "SB1001", title + "; AMENDING SECTION 1-301"),
        ("39th-legislature-1st-special-session", "4", "SB1008", "AMENDING SECTION 1-301; RELATING TO STATE HOLIDAYS"),
    ]:
        con.execute(
            "INSERT INTO acts (session_slug, year, chapter, bill, kind, title_text, path) VALUES (?, 1990, ?, ?, 'act', ?, ?)",
            (slug, ch, bill, t, f"{slug}/{ch}"),
        )
    con.execute(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, passed, description) VALUES"
        " ('40th-legislature-1st-regular-session', 1991, 302, '1990 General', 517882, 535151, 0, ?)",
        ("Ordering the submission to the people of an act " + title.lower(),),
    )
    stats = index.link_referred_acts(con, lambda *a: None)
    assert stats["referred_acts"] == 1 and stats["referred_acts_rejected"] == 1
    assert store._rejected_acts(con) == {("39th-legislature-4th-special-session", "1")}


def test_a_referred_act_whose_description_is_its_text_is_linked_by_the_printed_measures_changes():
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute("INSERT INTO sessions (slug, year) VALUES ('53rd-legislature-1st-regular-session', 2017)")
    secs = ["15-2401", "15-2402", "15-2403", "42-2003"]
    rows = [(1, "53rd-legislature-1st-regular-session", 2017, "139", "act", secs), (2, "54th", 2019, "PROP-305", "measure", secs),
            (3, "53rd-legislature-1st-regular-session", 2017, "140", "act", ["15-2401"])]  # fmt: skip
    for aid, slug, year, ch, kind, ss in rows:
        con.execute(
            "INSERT INTO acts (id, session_slug, year, chapter, kind, path) VALUES (?,?,?,?,?,?)",
            (aid, slug, year, ch, kind, f"p{aid}"),
        )
        for sec in ss:
            con.execute("INSERT INTO act_sections (act_id, section, action) VALUES (?, ?, 'amend')", (aid, sec))
    con.execute(
        "INSERT INTO ballot_measures (session_slug, year, number, election, passed, description) VALUES"
        " ('54th', 2019, 305, '2018 General', 0, 'Be it enacted by the People of the State of Arizona: Section 1. Section 15-2401')"
    )
    stats = index.link_referred_acts(con, lambda *a: None)
    assert stats["referred_by_changes"] == 1
    assert con.execute("SELECT id FROM acts WHERE measure_link = 'referendum'").fetchall() == [(1,)]


def test_a_sponsored_measure_gives_the_chapter_it_became_and_whether_it_was_vetoed(db):
    rows = store.get_sponsors(db, 2023, bill="SB 1454")["result"]["sponsors"]
    acts = [r for r in rows if r.get("act_id")]
    assert acts and all(r.get("chapter") for r in acts)  # from the act, where the sponsor row carries none
    assert all(r["vetoed"] is False for r in acts)


def test_a_persons_homes_fold_the_ocrs_misreadings_into_the_home_they_nearly_spell(db, synthetic_index, tmp_path):
    import shutil
    import sqlite3

    copy = tmp_path / "homes.sqlite"
    shutil.copy(synthetic_index[0], copy)
    with sqlite3.connect(copy) as con:
        pid, mid = con.execute("SELECT person_id, member_id FROM person_members LIMIT 1").fetchone()
        slug = con.execute("SELECT session_slug FROM members WHERE id = ?", (mid,)).fetchone()[0]
        for i, home in enumerate(["Superior", "Superior", "SUpPETIOT", "SUPETT", "Coolid", "Coolidge"]):
            con.execute(
                "INSERT INTO members (id, session_slug, year, chamber, name, surname_key, name_key, home)"
                " VALUES (?, ?, 1960, 'house', 'X', 'x', 'x', ?)",
                (900000 + i, slug, home),
            )
            con.execute("INSERT INTO person_members (member_id, person_id) VALUES (?, ?)", (900000 + i, pid))
    homes = store._person_homes(store.open_db(copy), [pid])[pid]
    assert "Superior" in homes and "SUpPETIOT" not in homes and "SUPETT" not in homes
    assert "Coolidge" in homes and "Coolid" not in homes


def test_search_bills_by_title():
    import sqlite3

    from azlex_mcp import store
    from azlex_tools.index import SCHEMA

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, path) VALUES (7, 's22', 2022, 'act', '343', 'SB1168', 'p')"
    )
    for slug, year, bill, title in (("s22", 2022, "SB1168", "vacation rentals; regulation"),
                                    ("s24", 2024, "HB2488", "vacation rentals; short-term rentals; restrictions"),
                                    ("s24", 2024, "HB2001", "schools; budget")):  # fmt: skip
        con.execute(
            "INSERT INTO bill_versions (session_slug, year, bill, version, title) VALUES (?,?,?,1,?)", (slug, year, bill, title)
        )
    from azlex_tools.index import index_bill_titles

    index_bill_titles(con, lambda *a: None)  # as the build does once the title tables are filled
    got = store._search_bills(con, '"vacation" "rentals"', None, None, 10)
    assert [(b["bill"], b["chapter"]) for b in got] == [("HB2488", None), ("SB1168", "343")]  # newest first, the act linked
    assert [b["bill"] for b in store._search_bills(con, '"vacation" "rentals"', None, None, 10, offset=1)] == ["SB1168"]


def test_get_section_compilation_year_is_exact(db):
    r = store.get_section(db, "13-4517", compilation_year=2003)
    assert r["result"]["compilation_year"] == 2003 and r["coverage"]["target_derived_from"] == "compilation_year"
    r = store.get_section(db, "13-4517", compilation_year=2010)  # not held: no nearest year in its place
    assert r["result"] is None and [c["code"] for c in r["caveats"]] == ["not_found"]


def test_an_item_vetoed_section_is_listed_only_where_there_is_one(synthetic_index, tmp_path):
    import shutil

    dbp = tmp_path / "copy.sqlite"
    shutil.copy(synthetic_index[0], dbp)
    con = sqlite3.connect(dbp)
    (aid,) = con.execute("SELECT id FROM acts WHERE year = 2023 AND chapter = '130'").fetchone()
    con.execute(
        "INSERT INTO item_vetoes (act_id, act_section, action, section, basis) VALUES (?, '24', 'amend', '13-1105',"
        " 'item vetoed by the Governor (letter); review row 1')",
        (aid,),
    )
    con.commit()
    con.close()
    ro = store.open_db(dbp)
    got = store.get_act(ro, "2023", chapter="130")
    assert got["result"]["item_vetoed"] == [
        {
            "act_section": "24",
            "action": "amend",
            "section": "13-1105",
            "basis": "item vetoed by the Governor (letter); review row 1",
        }
    ]
    assert "item_veto" in {c["code"] for c in got["caveats"]}
    other = store.get_act(ro, "2023", chapter="130", act_section="23")
    assert "item_vetoed" not in other["result"] and "item_veto" not in {c["code"] for c in other["caveats"]}


def test_the_side_a_vote_went_to_is_its_outcome_not_the_larger_count():
    # 30 ayes to 25 in the House fall short of the 31 a majority of members needs: the ayes lost
    import sqlite3

    cases = [
        ("failed", 30, 25, "no"),
        ("passed", 31, 29, "yes"),
        (None, 20, 10, "yes"),
        (None, 15, 15, None),
        ("passed", 5, 21, "no"),
    ]  # fmt: skip  (a passed 5-21 is a misread: 2007 HB2241)
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE floor_votes (outcome TEXT, yes INTEGER, no INTEGER)")
    for outcome, yes, no, want in cases:
        assert store.winning_side(outcome, yes, no) == want
        con.execute("DELETE FROM floor_votes")
        con.execute("INSERT INTO floor_votes VALUES (?,?,?)", (outcome, yes, no))
        assert con.execute(f"SELECT {store._WINNING_SIDE_SQL} FROM floor_votes v").fetchone()[0] == want


def test_executive_budget_rows_from_the_two_column_books_carry_a_caveat():
    # the FY2008-2013 books set performance measures beside the money tables
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    # fmt: off
    con.executemany(
        "INSERT INTO executive_budget (book_year, agency, agency_key, table_name, name, fiscal_year, kind, label, thousands,"
        " page, source_url) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        [(2008, "Board of X", "XXX", "Program", "Customer satisfaction rating (1-8)", 2006, "actual", "FY 2006 Actual",
          6.67, 152, "u"),
         (2020, "Board of Y", "YYY", "Program", "Total", 2018, "actual", "FY 2018 Actual", 100.0, 9, "u")],
    )
    # fmt: on
    got = store.get_executive_budget(con, agency="Board of X")
    assert any(c["code"] == "parser_recall" and "FY2008-FY2008" in c["text"] for c in got["caveats"])
    assert not any(c["code"] == "parser_recall" for c in store.get_executive_budget(con, agency="Board of Y")["caveats"])


def test_a_tools_limit_is_bounded_and_a_negative_one_is_the_default():
    # limit=10**6 returned 17 MB; limit=-1 was an unbounded LIMIT -1
    assert store._limit(10**6, 200, 1000) == 1000
    assert store._limit(-1, 200, 1000) == 200 and store._limit(0, 200, 1000) == 200 and store._limit(None, 200, 1000) == 200
    assert store._limit(25, 200, 1000) == 25


def test_a_plain_query_with_a_colon_or_parenthesis_is_text_and_a_path_with_a_hash_opens(tmp_path):
    #
    assert store._fts_query("Laws 2023 (chapter 130)") == '"Laws" "2023" "chapter" "130"'
    assert "AND" in store._fts_query('water AND "ground water"')
    d = tmp_path / "a #b%20c"
    d.mkdir()
    p = d / "x.sqlite"
    sqlite3.connect(p).execute("CREATE TABLE t (x)").connection.commit()
    assert store.open_db(p).execute("SELECT name FROM sqlite_master").fetchall()[0][0] == "t"
    with pytest.raises(FileNotFoundError):
        store.open_db(tmp_path / "missing.sqlite")


def test_a_measure_the_voters_rejected_has_no_effective_date():
    # 1978 Prop 200, rejected 207,369 to 487,795, had been given the proclamation's date
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, chapter, kind, path) VALUES (1, 's', 1979, 'PROP-200', 'measure', 'p1')"
    )
    con.execute(
        "INSERT INTO acts (id, session_slug, year, chapter, kind, path) VALUES (2, 's', 1979, 'PROP-201', 'measure', 'p2')"
    )
    con.execute("INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, passed) VALUES"
                " ('s', 1979, 200, '1978 General', 207369, 487795, 0), ('s', 1979, 201, '1978 General', 500000, 100000, 1)")  # fmt: skip
    index.fix_measure_effective(con, lambda *a: None)
    got = dict(((i, (k, d)) for i, k, d in con.execute("SELECT id, effective_kind, effective_date FROM acts")))
    assert got[1] == ("rejected", None) and got[2][0] == "proclamation" and got[2][1]
    # get_act says it never took effect, and not that an emergency clause failed
    con.row_factory = sqlite3.Row
    got = store.get_act(con, "1979", chapter="PROP-200")
    assert not [c for c in got["caveats"] if c["code"] == "emergency_disputed"]
    assert "two-thirds" not in str(got)


def test_only_a_missing_table_or_column_is_answered_as_not_held():
    import sqlite3 as sq

    store._schema_gap(sq.OperationalError("no such table: districts"))
    store._schema_gap(sq.OperationalError("no such column: fund"))
    for msg in ("database is locked", "disk I/O error", "database disk image is malformed", 'near "SELEC": syntax error'):
        with pytest.raises(sq.OperationalError):
            store._schema_gap(sq.OperationalError(msg))


def test_an_unreadable_index_is_an_error_not_an_empty_answer(db):
    class Broken:
        """A connection whose every query fails as a locked or failing disk would."""

        row_factory = None

        def execute(self, *a, **k):
            raise sqlite3.OperationalError("disk I/O error")

    with pytest.raises(sqlite3.OperationalError, match="disk I/O"):
        store.get_district(Broken(), 13)  # pyright: ignore[reportArgumentType]


@pytest.mark.parametrize(
    ("given", "stored"),
    [("HB 2001", "HB2001"), ("hb2001", "HB2001"), ("H.B. 2001", "HB2001"), ("House Bill No. 2001", "HB2001"),
     ("HCR 2004", "HCR2004"), ("s.r. 1001", "SR1001"), ("House Resolution 2001", "HR2001")],
)  # fmt: skip
def test_every_tool_reads_a_bill_number_one_way(given, stored):
    assert store._bill_param(given) == stored


def test_the_bill_status_readers_take_simple_resolutions():
    from azlex_tools.bill_status import bill_status_committee_votes, bill_status_sponsors, bill_status_votes

    assert bill_status_votes._ROLL.match("hr2001.hthird.1.htm") and bill_status_votes._OVERVIEW.match("sr1003o.htm")
    assert bill_status_sponsors._INTRODUCED.match("hr2002p.htm")
    assert bill_status_committee_votes._ROLL.match("sr1001.srules.1.htm")


def test_bill_search_reads_the_title_index_and_the_old_tables_alike(db):
    with_index = store._search_bills(db, "school", None, None, 50)
    raw = sqlite3.connect(":memory:")
    db.backup(raw)
    raw.row_factory = sqlite3.Row
    raw.execute("DROP TABLE fts_bill_titles")  # an index built before the table
    assert store._search_bills(raw, "school", None, None, 50) == with_index


def test_an_in_memory_index_is_never_answered_from_another_s_cache():
    # two in-memory indexes opened in turn (CPython reuses a freed connection's address: id(con) was the key)
    for votes in (100, 200, 300):
        con = sqlite3.connect(":memory:")
        con.row_factory = sqlite3.Row
        con.execute("CREATE TABLE election_results (election TEXT, office TEXT, district INTEGER, votes INTEGER)")
        con.execute("INSERT INTO election_results VALUES ('2024 General', 'State Senator', ?, ?)", (votes // 100, votes))
        con.execute("CREATE TABLE members (name_key TEXT)")
        assert store._election_parts(con)["2024 General"]["legislative_districts"]["State Senator"] == 1
        assert store._file_key(con) is None
        con.close()


def test_a_replaced_index_file_is_read_again(tmp_path):
    db = tmp_path / "a.sqlite"
    for n in (1, 2):
        db.unlink(missing_ok=True)
        con = sqlite3.connect(db)
        con.execute("CREATE TABLE election_results (election TEXT, office TEXT, district INTEGER, votes INTEGER)")
        con.executemany("INSERT INTO election_results VALUES ('2024 General', 'State Senator', ?, 1)", [(d,) for d in range(n)])
        con.commit()
        assert store._election_parts(con)["2024 General"]["legislative_districts"]["State Senator"] == n
        con.close()


def test_a_persons_most_printed_home_is_never_dropped_as_a_misreading():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE members (id INTEGER, home TEXT)")
    con.execute("CREATE TABLE person_members (member_id INTEGER, person_id INTEGER)")
    rows = []
    for place in ("Chandler", "Glendale", "Yuma", "Phoenix"):  # places four people give: known homes
        rows += [(place, 100 + k) for k in range(4)]
    rows += [("Avondale", 1)] * 12 + [("Chandler", 1)]  # Lupe Contreras
    rows += [("Glendale", 2)] * 5 + [("Phoenix", 2)] * 5 + [("Avondale", 2)]  # Martín Quezada
    rows += [("LUNA", 3), ("XY UMA", 3), ("YUMA", 3), ("Yuma", 3)]  # N. S. McCallum: LUNA is Yuma misread
    for i, (home, pid) in enumerate(rows):
        con.execute("INSERT INTO members VALUES (?, ?)", (i, home))
        con.execute("INSERT INTO person_members VALUES (?, ?)", (i, pid))
    homes = store._person_homes(con, [1, 2, 3])
    assert homes[1][0] == "Avondale" and "Chandler" in homes[1]
    assert "Avondale" in homes[2]  # another place of the same ending, not a misread of Glendale
    assert "LUNA" not in homes[3] and any(h.lower() == "yuma" for h in homes[3])


def test_a_race_goes_to_the_namesake_in_public_life_by_then():
    span = {1: (1959, 1976), 2: (2003, 2008), 3: (1960, 1970), 4: (1990, 2000)}
    sfx = {1: frozenset(), 2: frozenset(), 3: frozenset(), 4: frozenset({"jr"})}
    # Bob Stump: the congressman's 1982-2000 races, found under the younger's name
    assert index._namesake(2, {1, 2}, span, sfx, frozenset(), 1990) == 1
    # the younger's 2008 Corporation Commission race: both in public life, the one the name was found for
    assert index._namesake(2, {1, 2}, span, sfx, frozenset(), 2008) == 2
    # a printed suffix decides ("Jack C. Jackson, Jr." is the son), the year still checked
    assert index._namesake(3, {3, 4}, span, sfx, frozenset({"jr"}), 1994) == 4
    assert index._namesake(3, {3, 4}, span, sfx, frozenset({"jr"}), 1980) is None
    assert index._namesake(5, {5}, span, sfx, frozenset(), 1950) == 5  # no namesake: as found


def test_a_house_final_reading_of_a_senate_bill_with_no_conference_is_its_third_reading():
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    j = "the House journal (2018)"
    rows = [
        (1, "s18", "SB1064", "house", "2018-04-18", "final reading", 53, 6, j),  # after the final-passage section: relabelled
        (2, "s21", "SB1520", "house", "2021-06-30", "third reading", 31, 27, j),
        (3, "s21", "SB1520", "house", "2021-06-30", "final reading", 31, 27, j),  # the same vote twice: dropped
        (4, "s14", "SB1100", "house", "2014-04-07", "final reading", 36, 19, j),  # went to conference: kept
        (5, "s14", "SB1100", "house", "2014-04-07", "conference report", 36, 19, j),
        (6, "s10", "HB2037", "senate", "2010-04-28", "final reading", 16, 14, "the Senate journal (2010)"),  # Senate: kept
    ]
    for r in rows:
        con.execute(
            "INSERT INTO floor_votes (id, session_slug, measure, chamber, date, motion, yes, no, source, year)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (*r, int(r[4][:4])),
        )
    assert index.fix_house_final_readings(con, lambda *a: None) == {"dropped": 1, "relabelled": 1}
    got = dict(con.execute("SELECT id, motion FROM floor_votes"))
    assert got == {1: "third reading", 2: "third reading", 4: "final reading", 5: "conference report", 6: "final reading"}


def test_an_overview_sponsor_takes_the_chamber_whose_roster_has_the_surname():
    rosters = {"house": [{"id": 1, "surname_key": "anderson", "name": "Anderson, Mark", "given_key": "mark", "district": 1}],
               "senate": [{"id": 2, "surname_key": "henderson", "name": "Henderson, James, Jr", "given_key": "james", "district": 2}]}  # fmt: skip
    mid, chamber = index._status_sponsor(
        {"name": "Henderson", "chamber": "house", "source": "status overview"}, rosters, {}, 1997
    )
    assert (mid, chamber) == (2, "senate")  # not Representative Anderson
    mid, chamber = index._status_sponsor({"name": "Anderson", "chamber": "house", "source": "status overview"}, rosters, {}, 1997)
    assert (mid, chamber) == (1, "house")


def test_a_pasted_citation_finds_its_section_first(db):
    got = store.search(db, "A.R.S. § 13-4517(A)")
    assert [x["section"] for x in got["result"]["sections"]] == ["13-4517"] and "citation" in got["coverage"]["read_as"]
    assert store.search(db, "ARS 13-4517")["result"]["sections"][0]["section"] == "13-4517"
    mixed = store.search(db, "competency 13-4517")
    assert mixed["result"]["sections"][0]["section"] == "13-4517"


def test_sponsors_page_with_limit_and_offset(synthetic_index, tmp_path):
    import shutil

    dbp, _ = synthetic_index
    copy = tmp_path / "s.sqlite"
    shutil.copyfile(dbp, copy)
    con = sqlite3.connect(copy)
    slug = con.execute("SELECT slug FROM sessions LIMIT 1").fetchone()[0]
    for i, name in enumerate(("Alpha", "Beta", "Gamma")):  # one bill, three sponsors: pages of one
        con.execute(
            "INSERT INTO sponsors (session_slug, year, measure, name, role) VALUES (?, 2023, 'HB2001', ?, ?)",
            (slug, name, "prime" if i == 0 else "cosponsor"),
        )
    con.commit()
    db = store.open_db(copy)
    whole = store.get_sponsors(db, slug, bill="HB2001")["result"]["sponsors"]
    assert len(whole) == 3
    first = store.get_sponsors(db, slug, bill="HB2001", limit=1)
    assert first["result"]["sponsors"] == whole[:1]
    assert any(c["code"] == "truncated" and c["next_offset"] == 1 for c in first["caveats"])
    assert store.get_sponsors(db, slug, bill="HB2001", limit=1, offset=1)["result"]["sponsors"] == whole[1:2]


def test_index_main_reads_inputs_beside_root_and_restores_the_directory(tmp_path, monkeypatch):
    from azlex_tools import index

    seen = []
    monkeypatch.setattr(index, "refresh", lambda db, parts, root, log: seen.append(Path.cwd()) or {})
    (tmp_path / "repo" / "ars").mkdir(parents=True)
    start = Path.cwd()
    assert (
        index.main(
            ["--root", str(tmp_path / "repo" / "ars"), "--db", str(tmp_path / "x.sqlite"), "--refresh", "elections", "--quiet"]
        )
        == 0
    )
    assert seen == [(tmp_path / "repo").resolve()]
    assert Path.cwd() == start


def test_a_bill_search_s_short_terms_narrow_and_alone_are_said(db):
    assert store._bill_terms("tax EV") == (["tax"], ["ev"])
    alone = store.search(db, "EV", kind="bills")
    assert any(c["code"] == "not_found" and "one or two letters" in c["text"] for c in alone["caveats"])


def test_every_list_tool_bounds_its_limit_with_one_helper():
    import inspect

    for name, f in vars(store).items():
        if inspect.isfunction(f) and f.__module__ == store.__name__ and not name.startswith("_"):
            if "limit" in inspect.signature(f).parameters:
                assert "_limit(" in inspect.getsource(f), f"{name} bounds its limit by hand"


def test_the_refusals_say_why(db):
    # a whole book is not listed without a filter (W-series review notes); an unknown chapter is not_found, not an error
    budget = store.get_executive_budget(db)
    assert budget["result"] is None and any(c["code"] == "not_found" and "agency" in c["text"] for c in budget["caveats"])
    act = store.get_act(db, "2023", chapter="9999")
    assert act["result"] is None and any(c["code"] == "not_found" for c in act["caveats"])


def test_a_page_past_the_end_is_empty_not_an_error(db):
    far = store.get_bills(db, "2023", limit=5, offset=100000)
    assert not (far.get("result") or {}).get("bills")


def test_party_code_is_returned_beside_the_printed_party(synthetic_index, tmp_path):
    import shutil

    dbp, _ = synthetic_index
    copy = tmp_path / "p.sqlite"
    shutil.copyfile(dbp, copy)
    con = sqlite3.connect(copy)
    con.execute(
        "INSERT INTO candidate_filings (year, election, office, party, candidate, party_code)"
        " VALUES (2024, '2024 Primary', 'State Senator', 'Democratic', 'Pat Doe', 'DEM')"
    )
    con.commit()
    result = store.get_candidate_filings(store.open_db(copy), year=2024)["result"] or []
    rows = result if isinstance(result, list) else result.get("filings") or []
    assert [(r["party"], r["party_code"]) for r in rows if r["candidate"] == "Pat Doe"] == [("Democratic", "DEM")]
    # the build's own fill (parties.fill) gives the codes: rows added with none get theirs
    from azlex_tools.people import parties

    con = sqlite3.connect(copy)
    con.execute(
        "INSERT INTO candidate_filings (year, election, office, party, candidate) VALUES (2024, '2024 Primary', "
        "'State Senator', 'Libertarian', 'Lee Roe'), (2024, '2024 Primary', 'State Senator', 'Write-In', 'Kim Ash')"
    )
    parties.fill(con)
    con.commit()
    got = dict(con.execute("SELECT candidate, party_code FROM candidate_filings WHERE candidate IN ('Lee Roe', 'Kim Ash')"))
    assert got == {"Lee Roe": "LBT", "Kim Ash": None}


def test_an_elections_refresh_works_on_an_index_built_before_party_code(synthetic_index, tmp_path):
    import shutil

    from azlex_tools import index

    dbp, _ = synthetic_index
    db = tmp_path / "old.sqlite"
    shutil.copyfile(dbp, db)
    con = sqlite3.connect(db)
    for t in ("members", "officials", "election_results", "candidate_filings"):
        con.execute(f"ALTER TABLE {t} DROP COLUMN party_code")
    con.commit()
    con.close()
    root = Path(dbp).parent.parent / "ars" if (Path(dbp).parent.parent / "ars").is_dir() else tmp_path
    index.refresh(db, ["elections"], root, log=lambda *a, **k: None)
    con = sqlite3.connect(db)
    assert "party_code" in {c[1] for c in con.execute("PRAGMA table_info(election_results)")}
    assert "party_code" not in {c[1] for c in con.execute("PRAGMA table_info(members)")}  # left as built
    assert not (tmp_path / "old.sqlite.refresh.tmp").exists()


def test_a_bill_search_term_s_wildcard_characters_are_literal():
    assert store._like_text("a_b%") == "a\\_b\\%"
    assert store._like("title", "tax") == "title LIKE ?" and "ESCAPE" in store._like("title", "_")


def test_a_cited_section_the_index_lacks_is_said_at_once(db):
    r = store.search(db, "A.R.S. § 99-9999")
    assert r["result"] is None and any(c["code"] == "not_found" and "99-9999" in c["text"] for c in r["caveats"])
    # a section only an act holds (added, not yet compiled): the acts citing it, not not_found
    sec = db.execute(
        "SELECT section FROM act_sections WHERE section NOT IN (SELECT section FROM section_versions) LIMIT 1"
    ).fetchone()
    if sec:
        r = store.search(db, f"A.R.S. § {sec[0]}")
        assert any(c["code"] == "snapshot_gap" and "added by an act" in c["text"] for c in r["caveats"])


def test_election_results_narrow_by_exact_election_years_and_office_group(synthetic_index, tmp_path):
    import shutil

    dbp, _ = synthetic_index
    copy = tmp_path / "e.sqlite"
    shutil.copyfile(dbp, copy)
    con = sqlite3.connect(copy)
    slug = con.execute("SELECT slug FROM sessions LIMIT 1").fetchone()[0]
    for election, year, office, district in (("2025 Special", 2025, "U.S. Representative in Congress", 7),
                                             ("2025 Special Primary", 2025, "U.S. Representative in Congress", 7),
                                             ("2018 General", 2018, "State Senator", 7),
                                             ("2024 General", 2024, "State Senator", 7)):  # fmt: skip
        con.execute(
            "INSERT INTO election_results (session_slug, year, election, election_year, office, district, candidate, votes,"
            " checked) VALUES (?, ?, ?, ?, ?, ?, 'A Candidate', 100, 1)",
            (slug, year, election, year, office, district),
        )
    con.commit()
    db = store.open_db(copy)
    elections = lambda **kw: sorted(r["election"] for r in store.get_election_results(db, **kw)["result"]["candidates"])
    assert elections(election="2025 Special") == ["2025 Special", "2025 Special Primary"]  # the default: a word of it
    assert elections(election="2025 Special", election_exact=True) == ["2025 Special"]
    assert elections(district=7, office_group="legislature", year_from=2020) == ["2024 General"]
    assert elections(district=7, office_group="congress", year_to=2025) == ["2025 Special", "2025 Special Primary"]
    bad = store.get_election_results(db, office_group="county")
    assert bad["result"] is None and bad["caveats"][0]["code"] == "not_found"


def test_coverage_gives_the_floor_vote_years_by_chamber(db):
    fv = store.coverage(db)["result"]["floor_votes"]["years"]
    held = {(c, y) for c, y in db.execute("SELECT DISTINCT chamber, year FROM floor_votes")}
    # every year a chamber holds a roll call for, and no other, read back from the runs
    assert {(c, y) for c, runs in fv.items() for a, b in runs for y in range(a, b + 1)} == held
    assert store._runs({1997, 1998, 2009}) == [[1997, 1998], [2009, 2009]]


_COVERAGE_KEYS = {
    "compilations",
    "titles_not_compiled",
    "sessions",
    "people",
    "appropriations",
    "floor_votes",
    "build",
    "sources",
}


def test_coverage_spans_each_part_of_the_record_and_leaves_the_other_keys_alone(db):
    r = store.coverage(db)["result"]
    assert set(r) == _COVERAGE_KEYS | {"spans"}  # additive: every old key, and spans
    assert r["floor_votes"] == {"years": store._floor_vote_years(db)}
    spans = r["spans"]
    assert spans and all(s["from"] <= s["to"] for s in spans.values())
    for s in spans.values():
        assert all(s["from"] < g < s["to"] for g in s.get("gaps", []))
        assert s["unit"] in ("year", "fiscal_year")
    # the synthetic tree's rows: a 2022 general election, the 2023 session's roster, the districts' two maps
    assert spans["election_results_general"] == {"from": 2022, "to": 2022, "unit": "year"}
    assert spans["rosters"] == {"from": 2023, "to": 2023, "unit": "year"}
    assert spans["districts"] == {"from": 2012, "to": 2022, "unit": "year", "years": [2012, 2022]}
    assert "election_results_primary" not in spans  # no rows, no span


def test_coverage_spans_name_a_few_real_gaps_and_skip_a_missing_table(synthetic_index, tmp_path):
    import shutil

    dbp, _ = synthetic_index
    p = tmp_path / "gaps.sqlite"
    shutil.copyfile(dbp, p)
    con = sqlite3.connect(p)
    slug = con.execute("SELECT slug FROM sessions WHERE year = 2023").fetchone()[0]
    for y in (2019, 2023):  # 2020-2022 are session years with none
        con.execute("INSERT INTO committee_votes (session_slug, year) VALUES (?, ?)", (slug, y))
    for y in (1998, 2010, 2012):  # the odd years and 2016 hold no election to file for; 2000-2008 none held
        con.execute("INSERT INTO candidate_filings (year, election, candidate) VALUES (?, 'general', 'X')", (y,))
    con.execute("DROP TABLE executive_budget")
    con.commit()
    con.close()
    spans = store._spans(store.open_db(p))
    assert spans["committee_votes"] == {"from": 2019, "to": 2023, "unit": "year", "gaps": [2020, 2021, 2022]}
    assert spans["candidate_filings"]["gaps"] == [2000, 2002, 2004, 2006, 2008, 2014, 2016, 2018, 2020]
    assert "executive_budget" not in spans
    con = sqlite3.connect(p)
    con.execute("INSERT INTO committee_votes (session_slug, year) VALUES (?, 1990)", (slug,))
    con.commit()
    con.close()
    assert "gaps" not in store._spans(store.open_db(p))["committee_votes"]  # 1991-2018 and more: too many to name


def test_a_refresh_whose_meta_write_fails_leaves_no_copy(synthetic_index, tmp_path, monkeypatch):
    import shutil

    from azlex_tools import index

    dbp, _ = synthetic_index
    db = tmp_path / "x.sqlite"
    shutil.copyfile(dbp, db)
    before = db.read_bytes()

    def boom(con, parts, root, log, out):
        con.execute("DROP TABLE meta")  # the meta write after the parts then fails

    monkeypatch.setattr(index, "_refresh_parts", boom)
    with pytest.raises(sqlite3.OperationalError):
        index.refresh(db, ["elections"], tmp_path, log=lambda *a, **k: None)
    assert not (tmp_path / "x.sqlite.refresh.tmp").exists() and db.read_bytes() == before


def test_several_cited_sections_answer_at_once(db):
    sec = db.execute("SELECT section FROM section_versions LIMIT 1").fetchone()[0]
    r = store.search(db, f"A.R.S. §§ {sec} and 99-9999")
    assert [x["section"] for x in r["result"]["sections"]] == [sec]
    assert any(c["code"] == "not_found" and "99-9999" in c["text"] for c in r["caveats"])
    out = store.search(db, f"A.R.S. § {sec}", year_from=1800, year_to=1801)  # held, but not in those years
    assert out["result"] is None and any(c["code"] == "snapshot_gap" for c in out["caveats"])


def test_a_full_district_is_not_filled_from_a_later_roster(synthetic_index, tmp_path):
    """2023's House roster took 2024's appointees (and Oscar De Los Santos twice) because 2024 lists the departed beside
    their successors: a district is short only by seats, and a surname is looked for inside the whole names."""
    import shutil

    shutil.copyfile(synthetic_index[0], tmp_path / "t.sqlite")
    w = sqlite3.connect(tmp_path / "t.sqlite")
    own, later = "56th-legislature-1st-regular-session", "56th-legislature-2nd-regular-session"
    w.execute(
        "INSERT OR IGNORE INTO sessions (slug, year, legislature, session, convened)"
        " VALUES (?, 2024, 56, '2nd Regular Session', '2024-01-08')",
        (later,),
    )
    add = "INSERT INTO members (session_slug, year, chamber, name, party, district, note) VALUES (?, ?, 'house', ?, ?, ?, ?)"
    w.executemany(add, [
        # district 2: two seats, both held in 2023; in 2024 one holder resigned and a successor took the seat
        (own, 2023, "Ray Doe", "D", 2, None),
        (later, 2024, "GABALDÓN, Rosanna", "D", 2, None),
        (later, 2024, "Ray Doe", "D", 2, "Resigned 6/30/24"),
        (later, 2024, "LEE, Kim", "D", 2, "Sworn in August 16, 2024 to replace Representative Ray Doe"),
        # district 30: one name lost from 2023's roster; the other's surname is of several words
        (own, 2023, "Oscar De Los Santos", "D", 30, None),
        (later, 2024, "DE LOS SANTOS, Oscar", "D", 30, None),
        (later, 2024, "ROE, Pat", "R", 30, None),
    ])  # fmt: skip
    w.commit()
    w.close()
    con = store.open_db(tmp_path / "t.sqlite")
    got = store.get_legislature(con, year_or_slug=own)["result"]["sessions"][0]["members"]
    assert sorted(m["name"] for m in got if m.get("roster_from")) == ["Pat Roe"]


def test_coverage_timeline_counts_a_sessions_days(db):
    slug = "56th-legislature-1st-regular-session"
    plain = store.coverage(db, session=slug)
    assert "timeline" not in plain["result"]  # opt-in: the default answer is unchanged
    full = store.coverage(db, session=slug, timeline=True)
    assert set(full) == set(plain) == {"result", "coverage", "caveats"}  # the envelope every tool answers in
    tl = full["result"]["timeline"]
    assert [t["session"] for t in tl] == [slug]
    t = tl[0]
    assert set(t["held"]) == {"roll_calls", "vetoes", "acts_signed"} and t["held"]["acts_signed"]
    signed = db.execute(
        "SELECT COUNT(*) FROM acts WHERE session_slug = ? AND kind = 'act' AND signed_date IS NOT NULL", (slug,)
    ).fetchone()[0]
    assert sum(d["acts_signed"] for d in t["dates"]) == signed
    assert [d["date"] for d in t["dates"]] == sorted(d["date"] for d in t["dates"])
    assert store._veto_iso("March 24 2023") == "2023-03-24" and store._veto_iso("June 1, 2023") == "2023-06-01"


def test_an_emergency_acts_final_passage_votes_take_the_mark_the_2003_2008_journals_lack():
    import json
    import sqlite3

    from azlex_tools import index

    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE acts (id INTEGER PRIMARY KEY, effective_kind TEXT, effective_clause TEXT)")
    con.execute(
        "CREATE TABLE floor_votes (id INTEGER PRIMARY KEY, act_id INT, year INT, chamber TEXT, measure TEXT, motion TEXT,"
        " emergency INT, source TEXT, notes TEXT, yes INT)"
    )
    con.execute("INSERT INTO acts VALUES (1, 'emergency', NULL)")
    src = "the House journal (2007), Arizona Memory Project item 38802"
    rows = [
        (1, 1, 2007, "senate", "SB1164", "third reading", 25),  # the first chamber's reading: left as printed
        (2, 1, 2007, "house", "SB1164", "third reading", 50),  # the second chamber's: final passage
        (3, 1, 2007, "senate", "SB1164", "final reading", 24),
        # short of two-thirds of the members (2007 SB1265's House third reading, 34-22): no emergency vote
        (4, 1, 2007, "house", "SB1164", "final reading", 34),
    ]
    con.executemany(
        "INSERT INTO floor_votes VALUES (?,?,?,?,?,?,0,?,'[]',?)",
        [(*r[:6], src, r[6]) for r in rows],
    )
    assert index.fill_unmarked_emergencies(con, lambda *_: None) == 2
    marked = {r[0]: (r[1], json.loads(r[2])) for r in con.execute("SELECT id, emergency, notes FROM floor_votes")}
    assert marked[1][0] == 0 and marked[2][0] == 1 and marked[3][0] == 1 and "emergency measure" in marked[2][1][0]
    assert marked[4][0] == 0


# opt-in narrowing for results that overflow a client's limit: the defaults stay as they were, byte for byte
def _dump(r) -> str:
    return json.dumps(r, ensure_ascii=False, default=str)


def test_get_bills_filters_and_counts_are_opt_in(db):
    plain = store.get_bills(db, "2023")
    assert _dump(plain) == _dump(store.get_bills(db, "2023", 500, 0, None, None, False))
    assert "filtered" not in plain["coverage"]
    enacted = store.get_bills(db, "2023", outcome="enacted")
    assert {r["outcome"] for r in enacted["result"]["bills"]} == {"enacted"} and enacted["result"]["total"] == 4
    assert enacted["coverage"]["filtered"] == {"outcome": "enacted", "measures_before_filter": 6}
    assert [r["bill"] for r in store.get_bills(db, "2023", outcome="none")["result"]["bills"]] == ["SB1999"]
    assert store.get_bills(db, "2023", outcome="passed")["caveats"][0]["code"] == "not_found"
    for who in ("bennett-ken-56-senate", "ken bennett", "Bennett"):
        assert [r["bill"] for r in store.get_bills(db, "2023", sponsor=who)["result"]["bills"]] == ["SB1454"], who
    none = store.get_bills(db, "2023", sponsor="Nobody Atall")
    assert none["result"]["bills"] == [] and any(c["code"] == "not_found" for c in none["caveats"])
    assert any(c["code"] == "captured_only" for c in none["caveats"])
    counts = store.get_bills(db, "2023", counts_only=True)
    assert "bills" not in counts["result"] and counts["result"]["by_outcome"] == plain["result"]["by_outcome"]
    assert counts["result"]["by_prime_sponsor"] == [
        {"name": "BENNETT, KEN", "person_id": "bennett-ken-56-senate", "member_id": 1, "introduced": 1, "enacted": 1, "vetoed": 0}
    ]
    assert counts["result"]["no_prime_sponsor_known"] == 5


def test_get_vetoes_summaries_and_counts_are_opt_in(db):
    plain = store.get_vetoes(db, "2023")
    assert _dump(plain) == _dump(store.get_vetoes(db, "2023", None, None, include_summaries=True, counts_only=False))
    assert "summaries" in plain["result"]["vetoes"][0] and plain["coverage"] == {}
    bare = store.get_vetoes(db, "2023", include_summaries=False)
    assert "summaries" not in bare["result"]["vetoes"][0] and bare["coverage"]["filtered"]
    counts = store.get_vetoes(db, "2023", counts_only=True)
    assert "vetoes" not in counts["result"] and counts["result"]["by_month"] == {"2023-03": 1}
    assert counts["result"]["bills_total"] == plain["result"]["bills_total"]
    assert [c["code"] for c in counts["caveats"]] == [c["code"] for c in plain["caveats"]]
    assert store._veto_month("May 19, 2023") == "2023-05" and store._veto_month(None) == "date not read"
    assert store._veto_month("December 22 1948 (printed 1944)") == "1948-12"


def test_get_act_lists_are_opt_in(db):
    plain = store.get_act(db, "2023", chapter="130")
    assert _dump(plain) == _dump(store.get_act(db, "2023", "130", None, False, None, store.DEFAULT_MAX_CHARS, 0, True))
    head = store.get_act(db, "2023", chapter="130", lists=False)["result"]
    assert not {"units", "changes", "summaries", "amended_by"} & set(head)
    assert head["units_count"] == plain["result"]["units_count"] and head["changes_count"] == plain["result"]["changes_count"]
    assert head["summaries_count"] == len(plain["result"]["summaries"])
    assert head["amended_by_count"] == len(plain["result"]["amended_by"])
    assert sum(head["changes_by_action"].values()) == head["changes_count"]
    assert head["title_text"] == plain["result"]["title_text"]


def test_get_section_history_years_and_counts_are_opt_in(db):
    plain = store.get_section_history(db, "13-4517")
    assert _dump(plain) == _dump(store.get_section_history(db, "13-4517", None, None, False))
    assert "filtered" not in plain["coverage"]
    late = store.get_section_history(db, "13-4517", year_from=2024)
    assert {e["year"] for e in late["result"]["events"]} == {2024} and len(late["result"]["events"]) == 2
    assert [s["compilation_year"] for s in late["result"]["snapshots"]] == [2025, 2025]
    assert late["caveats"] == plain["caveats"]
    assert late["coverage"]["filtered"]["events_kept"] == "2 of 5"
    early = store.get_section_history(db, "13-4517", year_to=2023)
    assert {e["year"] for e in early["result"]["events"]} == {2023}
    assert [s["compilation_year"] for s in early["result"]["snapshots"]] == [2003]
    counts = store.get_section_history(db, "13-4517", counts_only=True)["result"]
    assert "events" not in counts and counts["events_total"] == 5
    assert counts["events_by_year"] == {2023: 3, 2024: 2} and counts["events_by_action"] == {"amend": 3, "repeal": 2}
    assert counts["snapshot_years"] == [2003, 2025]


def test_get_citations_years_changes_and_counts_are_opt_in(db):
    plain = store.get_citations(db, "13-4517")
    assert _dump(plain) == _dump(store.get_citations(db, "13-4517", "all", 200, None, None, False, False))
    assert "filtered" not in plain["coverage"]
    changing = store.get_citations(db, "13-4517", changes_only=True)["result"]
    assert len(changing["acts"]) == 5 and all(r["changes_it"] for r in changing["acts"])
    later = store.get_citations(db, "13-4517", year_from=2024)["result"]
    assert {r["year"] for r in later["acts"]} == {2024} and len(later["acts"]) == 3
    # the limit applies after the filters: the first changing unit is found even past the first unfiltered row
    one = store.get_citations(db, "13-4517", limit=1, changes_only=True)
    assert one["result"]["acts"][0]["changes_it"] and one["result"]["counts"]["act_units"] == 5
    assert any(c["code"] == "truncated" for c in one["caveats"])
    counts = store.get_citations(db, "13-4517", counts_only=True)
    assert "acts" not in counts["result"] and counts["result"]["counts"]["act_units"] == 7
    assert counts["result"]["act_units_by_year"] == {
        2023: {"act_units": 4, "changing_it": 3},
        2024: {"act_units": 3, "changing_it": 2},
    }
    assert [c["code"] for c in counts["caveats"]] == ["ocr_text", "snapshot_gap"]


def test_get_legislature_officials_are_opt_in(db):
    plain = store.get_legislature(db, "2023")
    assert _dump(plain) == _dump(store.get_legislature(db, "2023", None, None, None, True))
    if plain["result"] is None:
        pytest.skip("no 2023 roster in the synthetic index")
    bare = store.get_legislature(db, "2023", include_officials=False)
    for s, b in zip(plain["result"]["sessions"], bare["result"]["sessions"], strict=True):
        assert not {"officials", "volumes", "citations", "governor_message"} & set(b)
        assert b["members"] == s["members"]
    assert bare["caveats"] == plain["caveats"] and bare["coverage"]["filtered"]


@pytest.mark.skipif(not (Path(__file__).resolve().parent.parent / "dist" / "azlex.sqlite").exists(), reason="no dist/")
def test_coverage_default_stays_small_on_the_real_index():
    """The real index, not only the fixture: the build's stats once made the default 57K characters (a client's
    tool-result limit); they stay whole with detail=True."""
    import json

    dbp = Path(__file__).resolve().parent.parent / "dist" / "azlex.sqlite"
    con = sqlite3.connect(dbp.resolve().as_uri() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    cov = store.coverage(con)
    assert len(json.dumps(cov, default=str)) < 30_000
    b, full = cov["result"]["build"], store.coverage(con, detail=True)["result"]["build"]
    assert "bill_files" not in b and "act_bills" not in b and "bill_files" in full and "act_bills" in full
    assert b["sections"] == full["sections"] and b["floor_votes"] == {"votes": full["floor_votes"]["votes"]}
    assert b["validation"]["checked"] == full["validation"]["checked"]
    assert b["validation"]["reviewed"]["not_found_unsettled"] == full["validation"]["reviewed"]["not_found_unsettled"]


@pytest.mark.skipif(not (Path(__file__).resolve().parent.parent / "dist" / "azlex.sqlite").exists(), reason="no dist/")
def test_get_district_members_carry_the_roster_note_and_partial_term():
    dbp = Path(__file__).resolve().parent.parent / "dist" / "azlex.sqlite"
    con = sqlite3.connect(dbp.resolve().as_uri() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    r = store.get_district(con, 7, year=2026)
    if r["result"] is None or r["coverage"].get("members_session") != "57th-legislature-2nd-regular-session":
        pytest.skip("the index has no 57th 2nd regular roster for district 7")
    by = {m["name"]: m for m in r["result"]["members"]}
    marshall = next(m for n, m in by.items() if n.startswith("David Marshall"))
    assert marshall["partial_term"]["left_mid_term"] and "Resigned" in marshall["note"]
    assert by["Sylvia Allen"]["partial_term"]["joined_mid_term"]
    assert all("note" in m for m in by.values())


def test_diff_across_a_renumbering_says_the_number_may_hold_two_sections():
    # Laws 2003, ch. 133 moved 20-1691.01 to 20-1691.02 and 20-1691.02 on to 20-1691.03: a 2002-2003 diff of 20-1691.02
    # compares two sections
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(
        "CREATE TABLE acts (id INTEGER PRIMARY KEY, year INTEGER, chapter TEXT);"
        "CREATE TABLE act_sections (act_id INTEGER, action TEXT, section TEXT, new_number TEXT, confidence TEXT);"
        "INSERT INTO acts VALUES (1, 2003, '133');"
        "INSERT INTO act_sections VALUES (1, 'renumber', '20-1691.02', '20-1691.03', 'high'),"
        " (1, 'renumber', '20-1691.01', '20-1691.02', 'high');"
    )
    (c,) = store._renumbered_between(con, "20-1691.02", 2002, 2003)
    assert c["code"] == "number_reused" and "may compare two sections" in c["text"]  # the web's warning keys on it
    assert "Laws 2003, ch. 133 renumbered 20-1691.02 to 20-1691.03; Laws 2003, ch. 133 renumbered 20-1691.01" in c["text"]
    assert store._renumbered_between(con, "20-1691.02", 2004, 2010) == []
    assert store._renumbered_between(con, "20-1691.05", 2002, 2003) == []


def test_a_status_roll_call_joins_the_minutes_vote_of_its_own_committee(tmp_path):
    # 2001 SB1041: Health's and Judiciary's minutes both hold a 7-0-1 vote on 2001-01-16; the status page sb1041.sjud.1
    # is Judiciary's (code JUD, named by the minutes filed under it), not a roll call of its own
    from azlex_tools.bill_status import bill_status_committee_votes as bscv

    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    slug = "45th-legislature-1st-regular-session"
    for vid, name, code in ((198, "Health", "HEA"), (214, "Judiciary", "JUD")):
        con.execute(
            "INSERT INTO committee_votes (id, session_slug, year, date, chamber, committee, bill, ayes, nays, source_url)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (vid, slug, 2001, "2001-01-16", "senate", name, "SB1041", 7, 0, f"http://x/comm_min/Senate/0116{code}.PDF"),
        )
    d = tmp_path / "2001" / slug
    d.mkdir(parents=True)
    vote = {"chamber": "senate", "committee": "JUD", "bill": "SB1041", "date": "2001-01-16", "action": "DP",
            "counts": "7-0-1-0", "ayes": 7, "nays": 0, "url": "u", "file": "sb1041.sjud.1.htm",
            "members": [["Tom Smith", "yes"]]}  # fmt: skip
    (d / bscv.OUT_NAME).write_text(bscv.render(slug, 2001, [vote], "45leg_1R"))
    got = index._status_committee_votes(con, tmp_path)
    assert (got["status_votes"], got["status_on_minutes"]) == (0, 1)
    assert con.execute("SELECT vote_id FROM committee_vote_members").fetchall() == [(214,)]


def test_a_status_roll_call_never_joins_another_committees_vote(tmp_path):
    # 1999 HB2477: the status overview's Health 8-0-0-1-0 of 1999-02-03 (hb2477o.htm, counts only) and House Rules'
    # roll call of the same day and counts (hb2477.hrules.1.htm): Rules' is a vote of its own, not Health's row
    from azlex_tools.bill_status import bill_status_committee_votes as bscv

    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    slug = "44th-legislature-1st-regular-session"
    d = tmp_path / "1999" / slug
    d.mkdir(parents=True)
    base = {"chamber": "house", "bill": "HB2477", "date": "1999-02-03", "counts": "8-0-0-1-0", "ayes": 8, "nays": 0}
    votes = [
        {**base, "committee": "HEALTH", "action": "DPA", "url": "o", "file": "hb2477o.htm", "members": []},
        {**base, "committee": "RULES", "action": "C&P", "url": "r", "file": "hb2477.hrules.1.htm",
         "members": [["Lowell S. Gleason", "yes"]]},
    ]  # fmt: skip
    (d / bscv.OUT_NAME).write_text(bscv.render(slug, 1999, votes, "44leg_1R"))
    got = index._status_committee_votes(con, tmp_path)
    assert (got["status_votes"], got["status_on_minutes"]) == (2, 0)
    rows = con.execute(
        "SELECT v.committee, COUNT(m.vote_id) FROM committee_votes v LEFT JOIN committee_vote_members m ON m.vote_id = v.id"
        " GROUP BY v.id ORDER BY v.id"
    ).fetchall()
    assert rows == [("HEALTH", 0), ("RULES", 1)]


def test_a_roster_is_filled_only_with_members_seated_in_the_session(synthetic_index, tmp_path):
    """2021's 1st Regular Session (sine die 2021-06-30) took 2022's appointees: Bret Roberts, resigned 2021-09-30, was
    not counted as holding his seat, so Teresa Martinez (seated 2021-11-01) filled it, and only without a chamber
    filter. Sam Lena (declined the oath 1975-01-20) was carried into 1976, and Russell Pearce (recalled in 2011,
    printed beside his successor Jerry Lewis) into 2012. A lost page's district (1974) is still filled."""
    import shutil

    shutil.copyfile(synthetic_index[0], tmp_path / "t.sqlite")
    w = sqlite3.connect(tmp_path / "t.sqlite")
    ses = "INSERT OR REPLACE INTO sessions (slug, year, legislature, session, convened, sine_die) VALUES (?, ?, ?, ?, ?, ?)"
    w.executemany(ses, [
        ("55th-legislature-1st-regular-session", 2021, 55, "1st Regular Session", "2021-01-11", "2021-06-30"),
        ("55th-legislature-2nd-regular-session", 2022, 55, "2nd Regular Session", "2022-01-10", "2022-06-25"),
        ("32nd-legislature-1st-regular-session", 1975, 32, "1st Regular Session", "1975-01-13", "1975-06-14"),
        ("32nd-legislature-2nd-regular-session", 1976, 32, "2nd Regular Session", "1976-01-12", "1976-06-24"),
        ("50th-legislature-1st-regular-session", 2011, 50, "1st Regular Session", "2011-01-10", "2011-04-20"),
        ("50th-legislature-2nd-regular-session", 2012, 50, "2nd Regular Session", "2012-01-09", "2012-05-03"),
    ])  # fmt: skip
    add = "INSERT INTO members (session_slug, year, chamber, name, party, district, note) VALUES (?, ?, ?, ?, ?, ?, ?)"
    a, b = "55th-legislature-1st-regular-session", "55th-legislature-2nd-regular-session"
    c, d = "32nd-legislature-1st-regular-session", "32nd-legislature-2nd-regular-session"
    e, f = "50th-legislature-1st-regular-session", "50th-legislature-2nd-regular-session"
    w.executemany(add, [
        (a, 2021, "house", "Mark Finchem", "R", 11, None),
        (a, 2021, "house", "Bret Roberts", "R", 11, "resigned 2021-09-30; succeeded by Teresa Martinez, seated 2021-11-01"),
        (b, 2022, "house", "FINCHEM, Mark", "R", 11, None),
        (b, 2022, "house", "MARTINEZ, Teresa", "R", 11, "appointed to succeed Bret Roberts (resigned); seated 2021-11-01"),
        # district 12: a name 2021's roster lost, a member from the start of the legislature: filled
        (a, 2021, "house", "Travis Grantham", "R", 12, None),
        (b, 2022, "house", "GRANTHAM, Travis", "R", 12, None),
        (b, 2022, "house", "TOWNSEND, Pat", "R", 12, None),
        (c, 1975, "senate", "Sam Lena", "D", 10, None),
        (c, 1975, "senate", "Thomas Moore", "D", 10, None),
        (e, 2011, "senate", "Pearce, Russell", "R", 18, None),
        (e, 2011, "senate", "Lewis, Jerry", "R", 18, "Sworn in on 11/22/2011"),
        (f, 2012, "senate", "Lewis, Jerry", "R", 18, None),
    ])  # fmt: skip
    # 1976's roster prints Moore alone; the 1975 roster prints both
    w.execute(
        "INSERT INTO members (session_slug, year, chamber, name, party, district) VALUES (?, 1976, 'senate', 'Moore, Thomas', 'D', 10)",
        (d,),
    )
    ids = {n: i for i, n in w.execute("SELECT id, name FROM members")}
    chg = (
        "INSERT INTO member_changes (session_slug, legislature, chamber, district, left_member_id, left_name, how,"
        " left_date, successor_member_id, successor_name, appointed_date, seated_date) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
    )
    w.executemany(chg, [
        (b, 55, "house", "11", ids["Bret Roberts"], "Bret Roberts", "resigned", "2021-09-30",
         ids["MARTINEZ, Teresa"], "Teresa Martinez", "2021-10-27", "2021-11-01"),
        (c, 32, "senate", "10", ids["Sam Lena"], "Sam Lena", "declined to take the oath", "1975-01-20",
         ids["Thomas Moore"], "Thomas Moore", None, None),
    ])  # fmt: skip
    w.commit()
    w.close()
    con = store.open_db(tmp_path / "t.sqlite")
    sess = lambda slug, **kw: store.get_legislature(con, year_or_slug=slug, **kw)["result"]["sessions"][0]  # noqa: E731
    got = sess(a)
    assert sorted(m["name"] for m in got["members"] if m.get("roster_from")) == ["Pat Townsend"]
    house = sess(a, chamber="house")["members"]
    assert sorted(m["name"] for m in house) == sorted(m["name"] for m in got["members"] if m["chamber"] == "house")
    assert not [m for m in sess(d)["members"] if m.get("roster_from")]  # Sam Lena: gone before 1976 convened
    assert not [m for m in sess(f)["members"] if m.get("roster_from")]  # Pearce: replaced by the mid-term joiner


def test_a_holder_under_her_married_name_is_one_holder_and_full_office_names_in_lower_case():
    """Laws 1995 lists the Superintendent of Public Instruction as "LISA GRAHAM", Laws 1996-2001 as "LISA GRAHAM
    KEEGAN" (her married name): one holder, not a successor. "superintendent of public instruction" and "state mine
    inspector", the full names in lower case, are known offices."""
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)

    def off(year, slug, office, name, note=None):
        con.execute(
            "INSERT INTO officials (session_slug, year, body, office, name, note, source_pages) VALUES (?,?,?,?,?,?,?)",
            (slug, year, "State", office, name, note, '["1 p5"]'),
        )

    sup = "Superintendent of Public Instruction"
    off(1995, "42nd-1", "Governor", "FIFE SYMINGTON")
    off(1994, "41st-2", sup, "C. DIANE BISHOP")
    off(1995, "42nd-1", sup, "LISA GRAHAM")
    off(1996, "42nd-2", sup, "LISA GRAHAM KEEGAN")
    off(2000, "44th-2", sup, "LISA GRAHAM KEEGAN")
    off(2001, "45th-1", sup, "LISA GRAHAM KEEGAN", "Resigned 5/10/2001")
    off(2001, "45th-1", sup, "JAIME MOLERA")
    off(1995, "42nd-1", "State Mine Inspector", "DOUGLAS K. MARTIN")
    got = store.get_officeholders(con, "superintendent of public instruction")["result"]["holders"]
    assert [h["name"] for h in got] == ["C. Diane Bishop", "Lisa Graham Keegan", "Jaime Molera"]
    keegan = got[1]
    assert (keegan["first_year"], keegan["last_year"]) == (1995, 2001)
    assert "succeeded by" not in json.dumps(keegan) and "Resigned 5/10/2001" in keegan["partial_term"]["end"]
    assert store.get_officeholders(con, "superintendent")["result"]["holders"] == got
    assert store.get_officeholders(con, "state mine inspector")["result"]["holders"][0]["name"] == "Douglas K. Martin"


def test_two_officials_with_like_surnames_and_other_given_names_are_two_people():
    """Kristin Mayes (2004-2010) and Nick Myers (2023 on) both sat on the Corporation Commission, as did Jim Weeks and
    then Marcia Weeks: a surname alike or the same does not make one person of two given names the lists print in
    two years each. A short form ("Bob" for Robert) and a misread ("LOM" for Tom) stay with their person."""
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)

    def off(year, name):
        con.execute(
            "INSERT INTO officials (session_slug, year, body, office, name, source_pages) VALUES (?,?,?,?,?,?)",
            (f"s{year}", year, "Corporation Commission", "Commissioner", name, "[]"),
        )

    for year, name in [
        (2004, "KRISTIN K. MAYES"), (2005, "KRISTIN MAYES"), (2023, "NICK MYERS"), (2024, "NICK MYERS"),
        (1977, "JIM WEEKS"), (1980, "JIM WEEKS"), (1985, "MARCIA WEEKS"), (1986, "MARCIA WEEKS"),
        (1990, "ROBERT STUMP"), (1991, "BOB STUMP"), (1992, "BOB STUMP"),
        (2011, "TOM HORNE"), (2012, "LOM HORNE"), (2013, "TOM HORNE"),
    ]:  # fmt: skip
        off(year, name)
    for i in range(3):  # "jim" is a given name by the legislators' rosters; the longer ones by the lists themselves
        con.execute(
            "INSERT INTO members (session_slug, year, chamber, name, name_key) VALUES ('s', 1990, 'house', ?, ?)",
            (f"Jim Member{i}", f"jim member{i}"),
        )
    got = {
        h["name"]: (h["first_year"], h["last_year"])
        for h in store.get_officeholders(con, "corporation commission")["result"]["holders"]
    }
    assert got["Nick Myers"] == (2023, 2024) and got["Kristin K. Mayes"] == (2004, 2005)
    assert got["Jim Weeks"] == (1977, 1980) and got["Marcia Weeks"] == (1985, 1986)
    assert len(got) == 6 and (1990, 1992) in got.values() and (2011, 2013) in got.values()


def _roster_con(*names):
    """An empty index with one 2001 House roster of ``names`` (printed, surname key)."""
    import sqlite3

    from azlex_tools import index
    from azlex_tools.textkeys import fold

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    for i, (name, surname) in enumerate(names, 1):
        con.execute(
            "INSERT INTO members (id, session_slug, year, chamber, name, name_key, surname_key) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (i, "45th-legislature-1st-regular-session", 2001, "house", name, fold(name), surname),
        )
        con.execute("INSERT INTO persons (id, key, name) VALUES (?, ?, ?)", (i, f"{surname}-{i}", name))
        con.execute("INSERT INTO person_members (member_id, person_id) VALUES (?, ?)", (i, i))
    return con


def test_a_surname_written_without_its_particles_apostrophe_is_found():
    """The key turns O'Connor's apostrophe into a space ("sandra o connor"); "Oconnor" and "Sandra Oconnor" find her,
    "Mcdonald" finds "Mc Donald" printed apart, and a particle-like start of an ordinary name finds no one else."""
    con = _roster_con(("Sandra O'Connor", "connor"), ("Jim Mc Donald", "donald"), ("Kyle Onstott", "onstott"))
    for q in ("Oconnor", "OConnor", "Sandra Oconnor", "o'connor"):
        assert [m["name"] for m in store.find_person(con, q)["result"]["members"]] == ["Sandra O'Connor"], q
    assert [m["name"] for m in store.find_person(con, "Mcdonald")["result"]["members"]] == ["Jim Mc Donald"]
    assert store.find_person(con, "Leonstott")["result"]["members"] == []
    assert store._particle_splits("oconnor") == ["o connor"]
    assert store._particle_splits("leon") == []  # four letters must follow the particle


def test_a_namesake_one_letter_off_is_listed_apart_when_the_name_matches():
    """near=True and "Burgess" matched: Judy Burges is in also_near; `near` stays empty, the matched are not repeated,
    and near omitted gives no also_near."""
    con = _roster_con(("Isabel Burgess", "burgess"), ("Judy Burges", "burges"))
    got = store.find_person(con, "Burgess", near=True)["result"]
    assert [m["name"] for m in got["members"]] == ["Isabel Burgess"] and got["near"] == []
    assert [(p["name"], p["reason"]) for p in got["also_near"]] == [
        ("Judy Burges", "'burgess' is the surname 'burges' with a stray letter after the surname")
    ]
    assert "also_near" not in store.find_person(con, "Burgess")["result"]
    assert store.find_person(con, "Burges", near=True)["result"]["also_near"] == []  # both match "burges"


def test_a_title_mention_between_a_removal_and_an_add_hides_neither():
    # 42-1491: repealed with its article by 1990 ch. 408, cited in 1991 Proposition 303's title only, added again for
    # jail facilities by 1998 ch. 225
    title = {**_ev(1991, "PROP-303", "mention"), "basis": "cited in the act's title only"}
    events = [_ev(1985, "308", "add"), _ev(1990, "408", "repeal"), title, _ev(1998, "225", "add")]
    eras, cur = store._reuse_eras(events)
    assert [(e[1]["year"], e[2], len(e[0])) for e in eras] == [(1998, "repeal", 3)]
    assert cur == events[-1:]
    # a mention in an act's body may be a change the parser could not read ("read as repeal"): it stays in the way
    body = {**title, "basis": "as added by this act; read as repeal"}
    assert store._reuse_eras([*events[:2], body, events[3]])[0] == []


def test_what_did_not_happen_is_not_the_last_thing_done_to_a_number():
    # 36-437: 1984 H.C.R. 2001 added and repealed it, and the voters rejected the measure; 1994 ch. 115 adds it: one section
    rejected = {"referred_as": {"passed": False}}
    events = [
        {**_ev(1984, "HCR-2001", "add"), **rejected},
        {**_ev(1984, "HCR-2001", "repeal"), **rejected},
        _ev(1994, "115", "add"),
    ]
    assert store._reuse_eras(events)[0] == []
    # 41-1516: renumbered by 2002 ch. 260; 2001 ch. 371's repeal, dated 2003, never took effect; 2004 ch. 326 adds it
    events = [
        _ev(1994, "353", "add"),
        _ev(2002, "260", "renumber"),
        {**_ev(2001, "371", "repeal"), "never_took_effect": "repealed before its day"},
        _ev(2004, "326", "add"),
    ]
    assert [(e[1]["year"], e[2]) for e in store._reuse_eras(events)[0]] == [(2004, "renumber")]


def test_a_section_no_compilation_holds_is_placed_by_the_act_that_added_it():
    import sqlite3
    import zlib

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_date) VALUES"
        " (1, 's85', 1985, 'act', '264', 'a', '1986-01-01'), (2, 's95', 1995, 'act', '294', 'b', '1995-07-13'),"
        " (3, 's97', 1997, 'act', '150', 'c', '1999-01-01')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind) VALUES (1, '2', 'add', '42-683', 'ars')"
    )
    con.executemany(
        "INSERT INTO act_sections (act_id, act_section, action, target_kind, scope_title, scope_chapter, scope_article,"
        " confidence) VALUES (?, ?, 'repeal', 'ars', '42', ?, ?, 'high')",
        [(2, "8", "3", "5"), (3, "9", "3", None), (3, "9", "2", None)],
    )
    lead = (
        "Sec. 2. Title 42, chapter 3, article 5, Arizona Revised Statutes, is amended by adding sections 42-681, 42-682,"
        " 42-683, 42-685 and 42-686, to read: 42-683. Payment"
    )
    con.execute("INSERT INTO act_units (act_id, number, body_z) VALUES (1, '2', ?)", (zlib.compress(lead.encode()),))
    ev = [e for e in store.get_section_history(con, "42-683")["result"]["events"] if e["action"] == "repeal"]
    # article 5's repeal ends it; chapter 3's later repeal does not reach it again, and chapter 2's never
    assert [(e["year"], e["scope"]) for e in ev] == [(1995, "Title 42, chapter 3, article 5")]
    assert "where Laws 1985, ch. 264, § 2 places 42-683" in ev[0]["basis"]


def test_an_adding_acts_placement_lapses_where_the_chapter_was_enacted_anew_or_the_section_went_on():
    import sqlite3
    import zlib

    def history(removal: str, extra_acts=(), extra_rows=()):
        con = sqlite3.connect(":memory:")
        con.row_factory = sqlite3.Row
        con.executescript(index.SCHEMA)
        con.execute(
            "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_date) VALUES"
            " (1, 's68', 1968, 'act', '12', 'a', '1968-06-01'), (2, 's88', 1988, 'act', '237', 'b', '1988-09-30')"
        )
        for a in extra_acts:
            con.execute(
                "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_date) VALUES (?, ?, ?, 'act', ?, ?, ?)",
                a,
            )
        con.execute(
            "INSERT INTO act_sections (act_id, act_section, action, section, target_kind) VALUES (1, '1', 'add', '15-1134', 'ars')"
        )
        con.execute(
            "INSERT INTO act_sections (act_id, act_section, action, target_kind, scope_title, scope_chapter, confidence)"
            " VALUES (2, '21', 'repeal', 'ars', '15', '11', 'high')"
        )
        for r in extra_rows:
            con.execute(
                "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, scope_title, scope_chapter)"
                " VALUES (?, ?, ?, ?, 'ars', ?, ?)",
                r,
            )
        lead = "Sec. 1. Title 15, chapter 11, Arizona Revised Statutes, is amended by adding section 15-1134, to read:"
        con.execute("INSERT INTO act_units (act_id, number, body_z) VALUES (1, '1', ?)", (zlib.compress(lead.encode()),))
        con.execute("INSERT INTO act_units (act_id, number, body_z) VALUES (2, '21', ?)", (zlib.compress(removal.encode()),))
        events = store.get_section_history(con, "15-1134")["result"]["events"]
        return [(e["year"], e["action"], e["effective"]) for e in events if e["action"] != "add"]

    plain = "Sec. 21. Repeal Title 15, chapter 11, Arizona Revised Statutes, is repealed."
    assert history(plain) == [(1988, "repeal", "1988-09-30")]
    # a delayed repeal is shown at its own date
    delayed = "Sec. 21. Delayed repeal Title 15, chapter 11, Arizona Revised Statutes, is repealed on January 1, 1994."
    assert history(delayed) == [(1988, "repeal", "1994-01-01")]
    # the heading only: the sections stay
    assert history("Sec. 21. The chapter heading of title 15, chapter 11, Arizona Revised Statutes, is repealed.") == []
    # the chapter the removal names was added after the placement
    assert (
        history("Sec. 21. Title 15, chapter 11, Arizona Revised Statutes, as added by Laws 1981, chapter 1, is repealed.") == []
    )
    # the chapter enacted anew in between
    renewed = [(3, "s81", 1981, "1", "c", "1981-07-01")]
    assert history(plain, renewed, [(3, "1", "add_chapter", None, "15", "11")]) == []
    # the section went on: amended after the removal with no add between
    amended = [(3, "s90", 1990, "5", "c", "1990-09-27")]
    assert history(plain, amended, [(3, "1", "amend", "15-1134", None, None)]) == [(1990, "amend", "1990-09-27")]


def test_an_adding_acts_lead_in_may_name_the_act_that_added_its_chapter():
    """1996 ch. 76 sec. 214: "Title 28, chapter 13, Arizona Revised Statutes, as added by Laws 1995, chapter 132,
    section 3, is amended by adding article 2, to read:" places 28-5131 to 28-5140 in article 2, which 1998 ch. 200
    sec. 12 repealed."""
    lead = (
        "Sec. 214. Title 28, chapter 13, Arizona Revised Statutes, as added by Laws 1995, chapter 132, section 3, is "
        "amended by adding article 2, to read:"
    )
    m = store._ADDING_LEAD.search(lead)
    assert m is not None and (m[1], m[2], m[5]) == ("28", "13", "2")
    two = "Title 41, chapter 11, Arizona Revised Statutes, as amended by Laws 1990, chapter 5, sections 2 and 3, is amended by adding article 3"
    assert store._ADDING_LEAD.search(two) is not None


def test_a_section_an_act_adds_with_its_chapter_is_placed_by_the_headings_printed_over_it():
    """1967 ch. 3 sec. 5 adds title 44, chapter 14, articles 1 to 10, printing "ARTICLE 1. GENERAL PROVISIONS" over
    44-2201 and "ARTICLE 2. ..." over 44-2301: each section is in the article printed before its heading."""
    body = (
        "Sec. 5. Title 44, Arizona Revised Statutes, is amended by adding chapter 14, to read: CHAPTER 14 UNIFORM"
        " COMMERCIAL CODE ARTICLE 1. GENERAL PROVISIONS 44-2201. Short title This chapter shall be known as the code;"
        " see section 44-2301. ARTICLE 2. SALES 44-2301. Short title This article shall be known as sales."
    )
    m = store._ADDING_LEAD.search(body)
    assert m is not None and (m[7], m[8]) == ("44", "14")
    assert store._printed_place(body, "44-2201", m.end()) == ("14", "1")
    # "see section 44-2301" in article 1 is a citation, not the heading
    assert store._printed_place(body, "44-2301", m.end()) == ("14", "2")
    assert store._printed_place(body, "44-2401", m.end()) is None
    runs = "Title 44, chapter 14, Arizona Revised Statutes, is amended by adding articles 3 through 5, to read:"
    m = store._ADDING_LEAD.search(runs)
    assert m is not None and m[6] == "articles" and m[5] is None
    one = "Title 44, chapter 14, Arizona Revised Statutes, is amended by adding article 3 to 5, to read:"
    assert (store._ADDING_LEAD.search(one) or [None] * 9)[5] is None


def test_an_adding_acts_lead_in_is_read_in_the_forms_the_volumes_print():
    """Lead-ins the placement missed: "is amended, by adding" (1960 ch. 126), "is amended. by adding" (1961 ch. 62), the
    chapter before the title (1956 ch. 6), "adding a new chapter" (1956 ch. 123) and a whole new title (1978 ch. 213)."""

    def lead(text: str) -> tuple:
        m = store._adding_lead(text)
        assert m is not None
        return m.groups()

    g = lead("Section 1. Title 44, chapter 12, Arizona Revised Statutes, is amended, by adding article 17, sections 44-2041 to"
             " 44-2065, inclusive, to read:")  # fmt: skip
    assert (g[0], g[1], g[4]) == ("44", "12", "17")
    g = lead("Section 1. Title 14, chapter 1, Arizona Revised Statutes, is amended. by adding article 4, sections 14-141 to"
             " 14-148, inclusive, to read:")  # fmt: skip
    assert (g[0], g[1], g[4]) == ("14", "1", "4")
    g = lead("Section 1. Chapter 3, title 41, Arizona Revised Statutes, is amended by adding article 5.2 to read: ARTICLE 5.2.")
    assert (g[0], g[1], g[4]) == ("41", "3", "5.2")
    g = lead("Sec. 2. Title 6, Arizona Revised Statutes, is amended by adding a new chapter 5, to read: CHAPTER 5 SMALL LOANS")
    assert (g[6], g[7]) == ("6", "5")
    g = lead("Sec. 2. Arizona Revised Statutes is amended by adding a new title 43, to read: ++TITLE 43++")
    assert g[8] == "43"


def test_an_article_numbered_with_a_decimal_is_not_read_back_into_its_whole_number():
    """ "adding article 8.1 to read" is article 8.1 (1974 ch. 198 sec. 1, title 41, chapter 7; 1974 ch. 199 sec. 4, title
    38, chapter 3), not article 8 read as the start of a range "article 8 to ..."; a range stays unread."""
    for text, want in (
        ("Section 1. Title 41, chapter 7, Arizona Revised Statutes, is amended by adding article 8.1 to read: CH—198 1101"
         " LAWS OF ARIZONA ARTICLE 8.1 REGISTRATION AND REGULATION OF LOBBYISTS 41-1231. Definitions", ("41", "7", "8.1")),
        ("Sec. 4. Title 38, chapter 3, Arizona Revised Statutes, is amended by adding article 8.1 to read: ARTICLE 8.1"
         " STANDARDS OF CONDUCT 38-520. Standards of conduct", ("38", "3", "8.1")),
    ):  # fmt: skip
        m = store._adding_lead(text)
        assert m is not None and (m[1], m[2], m[5]) == want
    rng = "Title 44, chapter 14, Arizona Revised Statutes, is amended by adding article 3 to 5, to read:"
    assert (store._adding_lead(rng) or [None] * 10)[5] is None


def test_the_acts_own_chapter_in_a_running_page_header_is_not_a_chapter_of_the_title():
    """1975 ch. 69 sec. 2 adds title 10, chapter 1, articles 1 to 12; each page's header prints "CHAPTER 69", which placed
    10-082 in chapter 69, so 1994 ch. 223's repeal of chapter 1, articles 1 to 12 never reached it."""
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    body = (
        "Sec. 2. Title 10, chapter 1, Arizona Revised Statutes, is amended by adding new articles 1 through 12, to read:"
        " ARTICLE 1. SUBSTANTIVE PROVISIONS 10-001. Short title ... ARTICLE 7. VOLUNTARY DISSOLUTION AND LIQUIDATION"
        " 10-080. Dissolution ... THE CORPORATION SHALL CHAPTER 69 INTENT TO DISSOLVE ... 10-082. Revocation ..."
    )
    place = store._adding_place(con, body, "10-082", "10", "69")
    assert place is not None and place[:2] == ("1", "7")
    # an act whose own chapter is the one its lead-in adds keeps that chapter's heading
    own = "Sec. 2. Title 6, Arizona Revised Statutes, is amended by adding chapter 5, to read: CHAPTER 5 SMALL LOANS ARTICLE 2. FEES 6-621. Fee"
    place = store._adding_place(con, own, "6-621", "6", "5")
    assert place is not None and place[:2] == ("5", "2")


def test_a_heading_read_over_an_added_section_is_a_heading_not_a_cross_reference_or_a_misread():
    lead = "Sec. 2. Title 6, Arizona Revised Statutes, is amended by adding chapter 2, to read: CHAPTER 2 BANKS "
    # a cross-reference in all-caps added text is not a heading (1973 ch. 116 sec. 2, 2025 ch. 207 sec. 2)
    text = (
        lead + "ARTICLE 9. CEASE AND DESIST 6-361. Hearing A HEARING HELD PURSUANT TO TITLE 41, CHAPTER 6, ARTICLE 1. THE"
        " HEARING SHALL BE PUBLIC. 6-362. Order ..."
    )
    assert store._printed_place(text, "6-362", len(lead) - 30) == ("2", "9")
    # nor is a chapter named "under chapter 3 of this title" (1996 ch. 226 sec. 45)
    text = lead + "ARTICLE 1. GENERAL 6-101. Terms A UNDER CHAPTER 3 OF THIS TITLE. 6-102. Notice ..."
    assert store._printed_place(text, "6-102", len(lead) - 30) == ("2", "1")
    # a section number in a list "sections" begins is not that section's heading (1967 ch. 3 sec. 5)
    text = (
        lead + "ARTICLE 1. GENERAL 6-201. Terms AS PROVIDED IN SECTIONS 6-212 AND 6-315. Whether ... ARTICLE 2. SALES"
        " 6-315. Sale ..."
    )
    assert store._printed_place(text, "6-315", len(lead) - 30) == ("2", "2")
    # a heading above both its neighbours, they in order, is misread: "ARTICLE 8" for 3 (1992 ch. 113 sec. 2)
    text = lead + "ARTICLE 2. A 6-651. X. ARTICLE 8. B 6-657. Y. ARTICLE 4. C 6-681. Z."
    assert store._printed_place(text, "6-657", len(lead) - 30) == ("2", None)
    assert store._printed_place(text, "6-681", len(lead) - 30) == ("2", "4")


def test_an_article_heading_of_twenty_or_more_beyond_the_chapters_articles_places_nothing():
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE section_versions (section, chapter, article)")
    con.executemany("INSERT INTO section_versions VALUES (?, '6', ?)", [("49-1001", "1"), ("49-1051", "3")])
    body = (
        "Sec. 6. Title 49, chapter 6, Arizona Revised Statutes, is amended by adding articles 3 and 4, to read: "
        "ARTICLE 38. RECYCLING 49-1051. Definitions ..."
    )
    # 1990 ch. 328 sec. 6: "ARTICLE 38" for 3; the lead-in's chapter stands, with no article
    assert (got := store._adding_place(con, body, "49-1051", "49")) and got[:2] == ("6", "")
    assert (got := store._adding_place(con, body.replace("ARTICLE 38", "ARTICLE 3"), "49-1051", "49")) and got[:2] == ("6", "3")
