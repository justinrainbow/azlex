"""Members put right after the legislator sample audit of 2026-12-02, from the real rows."""

import sqlite3

from azlex_tools import index
from azlex_tools.people import party_flips


def _db(rows):
    con = sqlite3.connect(":memory:")
    con.executescript(
        "CREATE TABLE members (id INTEGER PRIMARY KEY, name TEXT, chamber TEXT, session_slug TEXT, year INTEGER,"
        " party TEXT, note TEXT);"
        "CREATE TABLE persons (id INTEGER PRIMARY KEY, key TEXT, library_id INTEGER);"
        "CREATE TABLE person_members (member_id INTEGER, person_id INTEGER, library_id INTEGER);"
        "CREATE TABLE member_changes (left_member_id INTEGER, successor_member_id INTEGER);"
    )
    for i, (person, lid, slug, year, party) in enumerate(rows, 1):
        con.execute("INSERT OR IGNORE INTO persons (id, key, library_id) VALUES (?,?,?)", (person, f"p{person}", lid))
        con.execute(
            "INSERT INTO members (id, name, chamber, session_slug, year, party) VALUES (?,?,?,?,?,?)",
            (i, f"name{person}", "house", slug, year, party),
        )
        con.execute("INSERT INTO person_members VALUES (?,?,?)", (i, person, lid))
    return con


def test_a_one_session_party_change_takes_the_library_pages_party(monkeypatch):
    # Hatch-Miller (House LD26): R 1999, D 2000 (21026 p. 8 prints "(D)"), R 2001, D 2002 (21007 p. 8); the State
    # Library's page: R throughout. Cheryl Chase: D 2001-04, R 2005-06, a real switch the page puts later (D in 2005).
    rows = [
        (1, 10, "44th-1r", 1999, "R"),
        (1, 10, "44th-2r", 2000, "D"),
        (1, 10, "45th-1r", 2001, "R"),
        (1, 10, "45th-2r", 2002, "D"),
        (2, 20, "46th-2r", 2004, "D"),
        (2, 20, "47th-1r", 2005, "R"),
        (2, 20, "47th-2r", 2006, "R"),
    ]
    library = {10: {(s, "house"): {"R"} for s in ("44th-1r", "44th-2r", "45th-1r", "45th-2r")},
               20: {("46th-2r", "house"): {"D"}, ("47th-1r", "house"): {"D"}, ("47th-2r", "house"): {"R"}}}  # fmt: skip
    monkeypatch.setattr(party_flips, "_library_parties", lambda _pages, lid, _cache: library.get(lid, {}))
    con = _db(rows)
    counts, left = party_flips.settle(con, None, log=lambda *_: None)
    assert [r[0] for r in con.execute("SELECT party FROM members ORDER BY id")] == ["R", "R", "R", "R", "D", "R", "R"]
    assert counts["rows_corrected"] == 2
    assert [(a["session"], b["session"]) for a, b in left] == [("46th-2r", "47th-1r")]  # Chase: for a reviewer
    (note,) = con.execute("SELECT note FROM members WHERE id = 2").fetchone()
    assert "the roster prints D" in note


def test_the_one_leaver_of_the_appointees_district():
    # 1991: John C. Keegan appointed to the House for District 19 on March 11; Don Kenney sat in the 40th
    # Legislature's 1st special session (January 31 - February 2) only
    roster = [
        {"id": 1, "slug": "40th-1r", "chamber": "house", "name": "Keegan, John C", "district": 19},
        {"id": 2, "slug": "40th-1r", "chamber": "house", "name": "Wessel, Nancy", "district": 19},
        {"id": 3, "slug": "40th-1s", "chamber": "house", "name": "Kenney, Don", "district": 19},
        {"id": 4, "slug": "40th-1s", "chamber": "house", "name": "Wessel, Nancy", "district": 19},
        {"id": 5, "slug": "40th-2r", "chamber": "house", "name": "Keegan, John C", "district": 19},
    ]
    sessions = {"40th-1r": ("1991-01-14", None), "40th-1s": ("1991-01-31", None), "40th-2r": ("1992-01-13", None)}
    change = {"appointed_date": "1991-03-11"}
    got = index._only_leaver(roster, [1, 5], "District 19", change, sessions)
    assert [r["name"] for r in got] == ["Kenney, Don"]
    assert index._only_leaver(roster, [1, 5], "", change, sessions) == []


def test_journal_footnotes_house_form():
    from azlex_tools.journals import journal_footnotes as jf

    # the House's journal of 2022, p. 10 (data/research/journals/house-2022.pdf)
    text = (
        "****Stephanie Stahl-Hamilton resigned Oct. 28, 2021 to fill the vacancy in the Senate. Morgan Abraham was "
        "appointed by the Pima County Board of Supervisors December 7, 2021 and was sworn in as Representative on "
        "December 9, 2021 to fill vacancy in Legislative District 10."
    )
    (r,) = jf.page_changes(text, 2022, "house", 10, "house-2022")
    assert (r["chamber"], r["where"], r["left"], r["how"], r["left_date"]) == (
        "house", "District 10", "Stephanie Stahl-Hamilton", "resigned", "2021-10-28")  # fmt: skip
    assert (r["successor"], r["appointed_date"], r["seated_date"]) == ("Morgan Abraham", "2021-12-07", "2021-12-09")
    assert r["session_slug"] == "55th-legislature-2nd-regular-session"


def test_journal_footnotes_senate_form():
    from azlex_tools.journals import journal_footnotes as jf

    # the Senate's journal of 2021, p. 5: the House's roster, the successor the row with as many stars
    text = (
        "MEMBERS OF THE HOUSE OF REPRESENTATIVES\nMATHIS, Christopher**** \nABRAHAM, Morgan***** \n"
        "****Sworn in December 9, 2021 to replace Randall Friese who resigned November 15, 2021.\n"
        "*****Sworn in December 9, 2021 to replace Stephanie Stahl Hamilton who was appointed October 19, 2021 to\n"
        "replace Senator Kirsten Engel who resigned September 8, 2021.\n"
    )
    assert jf.page_chamber(text) == "house"
    got = jf.page_changes(text, 2021, "house", 5, "senate-2021")
    assert [(r["chamber"], r["left"], r["left_date"], r["successor"], r["seated_date"]) for r in got] == [
        ("house", "Randall Friese", "2021-11-15", "Christopher Mathis", "2021-12-09")
    ]  # the chained footnote (Abraham's) is the House journal's to give
