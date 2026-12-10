"""The Attorney General's opinions: numbers, titles and cites read as the index stores them, the two sources joined,
and get_opinions and get_section_history's opinions over the synthetic index (tests/fixtures/ag_opinions)."""

import json
import sqlite3

import pytest

from azlex_mcp import store
from azlex_tools import ag_opinions as ao
from azlex_tools import index


def test_amp_titles_give_numbers_in_the_print_s_own_form():
    p = ao.parse_amp_title("Arizona Attorney General Opinion 24-013", 2023, 2026)
    assert (p["number"], p["year"], p["withdrawn"]) == ("I24-013", 2024, False)
    # before 1980 the opinions print no "I" and no padding; the century comes from the collection's years
    assert ao.parse_amp_title("Arizona Attorney General Opinion 76-017", 1975, 1978)["number"] == "76-17"
    assert ao.parse_amp_title("Arizona Attorney General Opinion 36-10", 1935, 1937)["year"] == 1936
    assert ao.parse_amp_title("Arizona Attorney General Opinion 62-1-L", 1961, 1965)["number"] == "62-1-L"
    assert ao.parse_amp_title("Arizona Attorney General Opinion 82-120A", 1979, 1991)["number"] == "I82-120A"
    assert ao.parse_amp_title("Arizona Attorney General Opinion 76-120-A", 1975, 1978)["number"] == "76-120A"
    corrected = ao.parse_amp_title("Arizona Attorney General Opinion 75-083 Corrected", 1975, 1978)
    assert (corrected["number"], corrected["variant"]) == ("75-83", "corrected")
    unnumbered = ao.parse_amp_title("Arizona Attorney General Opinion 63-XX, 1963-02-13", 1961, 1965)
    assert (unnumbered["number"], unnumbered["date"], unnumbered["variant"]) == (None, "1963-02-13", "unnumbered")
    several = ao.parse_amp_title("Arizona Attorney General Opinion 54-125 through 137-L", 1953, 1955)
    assert several["number"] is None and several["variant"] == "several opinions"
    assert ao.parse_amp_title("Regarding the term of office of the State Veterinarian", 1923, 1928)["number"] is None


def test_withdrawn_only_where_the_title_says_the_opinion_is():
    assert ao.withdrawn("Arizona Attorney General Opinion 22-004 (withdrawn and superseded)")
    assert not ao.withdrawn("Effect of Shelby County on Withdrawn Preclearance Submissions")  # I13-008's subject


def test_a_caller_s_number_in_any_form():
    assert "I24-013" in ao.numbers_for("24-013")
    assert ao.numbers_for("I24-013")[0] == "I24-013"
    assert "I24-013" in ao.numbers_for("Ariz. Att'y Gen. Op. I24-013")
    assert ao.numbers_for("62-1-L") == ["62-1-L"]
    assert ao.numbers_for("hello") == []


def test_collection_years_and_attorney_general():
    assert ao.collection("Arizona Attorney General Opinions > Attorney General Opinions, 1937-1944, Joe Conway") == (
        1937, 1944, "Joe Conway")  # fmt: skip
    lo, hi, ag = ao.collection("Arizona Attorney General Opinions > Attorney General Opinions, 2023- Present, Kris Mayes")
    assert lo == 2023 and hi is not None and hi >= 2026 and ag == "Kris Mayes"


def test_cites_before_1956_are_the_1939_code_s():
    old = ao.cites({"year": 1945, "text": "the fee fixed by § 43-5101 of the Code"})
    assert old == [("43-5101", "code1939", "text")]
    new = ao.cites({"year": 1976, "text": "A.R.S. §§ 13-431 and -432", "listed_cites": ["13-431", "13-999"]})
    assert new == [("13-431", "ars", "text, azag.gov"), ("13-432", "ars", "text"), ("13-999", "ars", "azag.gov")]


@pytest.fixture(scope="module")
def db(synthetic_index):
    return store.open_db(synthetic_index[0])


def test_the_index_holds_one_row_per_opinion(db, synthetic_index):
    stats = synthetic_index[1]["opinions"]
    # azag.gov: I25-001 and I13-008 with pages, I95-003 from its index only, the unanswered request R25-010 (R24-020
    # was answered by I25-001); Arizona Memory's 25-001 and 95-003 join azag.gov's, five items stay their own
    assert stats["opinions"] == 9 and stats["joined_azag_and_azmemory"] == 2
    rows = {r["number"] or r["request_number"] or r["number_printed"]: dict(r) for r in db.execute("SELECT * FROM opinions")}
    assert rows["I25-001"]["source"] == "azag.gov" and rows["I25-001"]["node_id"] == "269400"
    assert rows["I25-001"]["text_from"] == "page" and rows["I25-001"]["rights"] == ao.AZAG_RIGHTS
    # azag.gov lists I95-003 with no file: Arizona Memory's OCR gives its text, azag.gov its title
    assert (
        rows["I95-003"]["source"] == "Arizona Memory" and rows["I95-003"]["title"] == "School district governing board authority"
    )
    assert rows["I95-003"]["attorney_general"] == "Grant Woods" and rows["I95-003"]["confidence"] == 91.0
    assert rows["I13-008"]["status"] == "issued" and rows["I22-004"]["status"] == "withdrawn"
    assert rows["R25-010"]["status"] == "pending" and "R24-020" not in rows
    # R18-010: listed as not yet answered in a 2018 capture, not on the live crawl's list: not said to be pending
    assert "R18-010" not in rows
    assert rows["76-17"]["pages"] == 2 and rows["76-17"]["date"] == "1976-01-19"
    assert rows["76-17"]["rights"].startswith("Arizona Memory: IN COPYRIGHT")
    # labelled in copyright, but the text ships: an official's legal opinion is public domain under the government
    # edicts doctrine (ADR 0004, 2026-11-30); the label stays as a fact beside the basis
    assert rows["76-17"]["text_from"] == "ocr" and index.unz(rows["76-17"]["body_z"]).startswith("BRUCE E. BABBITT")
    assert rows["I95-003"]["body_z"] is not None and rows["I25-001"]["body_z"] is not None
    assert {r["rights_basis"] for r in rows.values()} == {ao.RIGHTS_BASIS}
    assert "government edicts doctrine" in ao.RIGHTS_BASIS
    assert stats["with text"] == 8  # all but the pending request R25-010
    # 45-2's one page was read at 64.8: a low-confidence page
    assert json.loads(rows["45-2"]["low_pages"]) == [1] and rows["76-17"]["low_pages"] is None
    assert stats["low-confidence OCR (a page under 70)"] == 1
    cites = {
        tuple(r)
        for r in db.execute("SELECT o.number, c.section, c.code FROM opinion_cites c JOIN opinions o ON o.id = c.opinion_id")
    }
    assert {("76-17", "13-431", "ars"), ("76-17", "13-432", "ars"), ("45-2", "43-5101", "code1939")} <= cites
    assert ("I25-001", "48-805", "ars") in cites  # "§§ 48-804 and -805" on azag.gov's page


def test_get_opinions_by_number_section_years_and_words(db):
    r = store.get_opinions(db, number="25-001")
    assert [o["number"] for o in r["result"]] == ["I25-001"] and "text" not in r["result"][0]
    assert r["result"][0]["cites"][:1] == ["48-803"]
    assert "Arizona Memory Project, https://azmemory.azlibrary.gov/nodes/view/269400" in r["result"][0]["citation"]
    assert {c["code"] for c in r["caveats"]} == {"opinion_advisory"}
    r = store.get_opinions(db, section="A.R.S. § 13-431")
    assert [o["number"] for o in r["result"]] == ["76-17"] and r["result"][0]["cite_found_in"] == "text"
    assert "ocr_text" in {c["code"] for c in r["caveats"]}
    # the 1939 Code's section is asked for by its label, and an A.R.S. number does not find it
    assert store.get_opinions(db, section="43-5101")["result"] is None
    old = store.get_opinions(db, section="AC1939 43-5101")
    assert [o["number"] for o in old["result"]] == ["45-2"] and old["result"][0]["code1939_cites"] == ["43-5101"]
    codes = [c["code"] for c in old["caveats"]]
    assert "older_code" in codes and any("under 80" in c["text"] for c in old["caveats"])
    years = store.get_opinions(db, year_from=2020, year_to=2025)
    assert {o["number"] or o["request_number"] for o in years["result"]} == {"I22-004", "I25-001", "R25-010"}
    assert any("Withdrawn: I22-004" in c["text"] for c in years["caveats"])
    assert any("pending" in c["text"] for c in years["caveats"])
    words = store.get_opinions(db, query="preclearance")
    assert [o["number"] for o in words["result"]] == ["I13-008"]
    # Arizona Memory's text is searched too, now that it ships
    monte = store.get_opinions(db, query="Monte Carlo")
    assert [o["number"] for o in monte["result"]] == ["76-17"]
    assert "text_not_released" not in {c["code"] for c in monte["caveats"]}
    assert monte["result"][0]["rights_basis"] == ao.RIGHTS_BASIS and "low_pages" not in monte["result"][0]
    vet = store.get_opinions(db, query="State Veterinarian")
    assert [o["node_id"] for o in vet["result"]] == ["56090"] and vet["result"][0]["year"] == 1925
    assert store.get_opinions(db, number="R25-010")["result"][0]["status"] == "pending"
    assert store.get_opinions(db)["caveats"][0]["code"] == "not_found"


def test_get_opinions_text_only_on_request_and_bounded(db):
    r = store.get_opinions(db, number="I13-008", include_text=True, max_chars=40)
    assert len(r["result"][0]["text"]) == 40 and "truncated" in {c["code"] for c in r["caveats"]}
    assert r["coverage"]["opinions"] == 9 and r["coverage"]["matched"] == 1
    # an Arizona Memory scan's text is given, bounded the same way, with the machine reading said
    amp = store.get_opinions(db, number="76-017", include_text=True)
    assert amp["result"][0]["text"].startswith("BRUCE E. BABBITT") and amp["result"][0]["rights"].startswith("Arizona Memory: IN")
    assert "text_not_released" not in {c["code"] for c in amp["caveats"]}
    ocr = [c["text"] for c in amp["caveats"] if c["code"] == "ocr_text"]
    assert ocr == [ocr[0]] and "One opinion's text was read by machine (Tesseract OCR)" in ocr[0]
    assert "mean word confidence of 85.7" in ocr[0] and "check the scan" in ocr[0]
    cut = store.get_opinions(db, number="76-017", include_text=True, max_chars=10)
    assert len(cut["result"][0]["text"]) == 10 and "truncated" in {c["code"] for c in cut["caveats"]}
    # a page read under 70 is named
    low = store.get_opinions(db, number="45-2", include_text=True)
    said = next(c for c in low["caveats"] if c["code"] == "ocr_text" and "under 70" in c["text"])
    assert said["low_pages"] == {"45-2": [1]} and "read by machine; check the scan before quoting" in said["text"]


def test_a_human_reviewer_s_page_replaces_the_ocr_and_its_cites(monkeypatch, tmp_path):
    from pathlib import Path

    fx = Path(__file__).parent / "fixtures" / "ag_opinions"
    monkeypatch.setattr(ao, "REVIEWED", tmp_path)
    page = ao.reviewed_page("59001", 1)
    page.parent.mkdir(parents=True)
    page.write_text(
        '---\nnode_id: "59001"\npage: 1\nread_by: a human reviewer\n---\n\nMarch 2, 1945\n\nYou ask whether the fee '
        "fixed by § 43-5102 of the Code applies to foreign corporations.\n"
    )
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    got = index.index_opinions(con, lambda *a: None, fx / "azag", fx / "downloads" / "manifest_node41.tsv", fx / "ocr")
    assert got["pages read by a human reviewer"] == 1 and not got["low-confidence OCR (a page under 70)"]
    con.row_factory = sqlite3.Row
    row = con.execute("SELECT * FROM opinions WHERE node_id = '59001'").fetchone()
    # its one page was the reviewer's: the text is theirs, no machine confidence, no low page
    assert row["text_from"] == ao.READ_BY_HUMAN and row["confidence"] is None and row["low_pages"] is None
    assert json.loads(row["reviewed_pages"]) == [1] and "Garvey" not in index.unz(row["body_z"])
    cites = [tuple(r) for r in con.execute("SELECT section, code FROM opinion_cites WHERE opinion_id = ?", (row["id"],))]
    assert cites == [("43-5102", "code1939")]  # read again from the corrected text
    r = store.get_opinions(con, number="45-2")
    said = next(c for c in r["caveats"] if "human reviewer" in c["text"])
    assert said["reviewed_pages"] == {"45-2": [1]} and "reviewed_pages" not in r["result"][0]
    assert not any("under 70" in c["text"] for c in r["caveats"])


def test_a_refresh_leaves_one_search_row_per_opinion(monkeypatch, tmp_path):
    from pathlib import Path

    monkeypatch.setattr(ao, "REVIEWED", tmp_path)
    fx = Path(__file__).parent / "fixtures" / "ag_opinions"
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    index.index_opinions(con, lambda *a: None, fx / "azag", fx / "downloads" / "manifest_node41.tsv", fx / "ocr")
    assert con.execute("SELECT COUNT(*) FROM fts_opinions WHERE fts_opinions MATCH 'Monte'").fetchone()[0] == 1
    # a second run (a refresh) leaves one search row per opinion, not two
    con.execute("DELETE FROM opinions")
    con.execute("DELETE FROM opinion_cites")
    index.index_opinions(con, lambda *a: None, fx / "azag", fx / "downloads" / "manifest_node41.tsv", fx / "ocr")
    assert con.execute("SELECT COUNT(*) FROM fts_opinions WHERE fts_opinions MATCH 'Monte'").fetchone()[0] == 1


def test_section_history_lists_opinions_only_when_asked(db):
    plain = store.get_section_history(db, "13-4517")
    assert "opinions" not in plain["result"]
    # a section with no opinions: an empty list, said as such
    asked = store.get_section_history(db, "13-4517", include_opinions=True)
    assert asked["result"]["opinions"] == []
    counts = store.get_section_history(db, "13-4517", counts_only=True, include_opinions=True)
    assert counts["result"]["opinions"] == []


def test_section_history_opinions_from_a_built_table():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute("INSERT INTO opinions (id, number, date, year, title, status, source) VALUES"
                " (1, 'I25-001', '2025-01-24', 2025, 'Seating fire district board members', 'issued', 'azag.gov')")  # fmt: skip
    con.execute("INSERT INTO opinion_cites (opinion_id, section, code, found_in) VALUES (1, '48-803', 'ars', 'text')")
    out = {"result": {"section": "48-803"}, "caveats": []}
    store._opinions_citing(con, "48-803", out)
    assert [o["number"] for o in out["result"]["opinions"]] == ["I25-001"]
    assert out["caveats"][0]["code"] == "opinion_advisory"


def _earlier_db() -> sqlite3.Connection:
    """13-1403 as the index holds it: amended in 1967-1972 ("Arrest by officer without warrant"), added anew by the 1977
    criminal code (Laws 1977, ch. 142, signed May 31, 1977: "Public sexual indecency"); title 15 replaced whole by Laws
    1981, ch. 1; and 20-229, only ever amended."""
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    acts = [
        (1, "28th-legislature-1st-regular-session", 1967, "act", "75", "HB69", "1967-03-01", "relating to arrest"),
        (2, "33rd-legislature-1st-regular-session", 1977, "act", "142", "HB2054", "1977-05-31", "relating to the criminal code"),
        (3, "35th-legislature-1st-regular-session", 1981, "act", "1", "HB2005", "1981-01-23",
         "relating to education; providing a new education code; making conforming changes; repealing title 15, Arizona"
         " Revised Statutes, except chapter 9, article 4; amending the Arizona Revised Statutes by adding a new title 15"),
        (4, "36th-legislature-1st-regular-session", 1983, "act", "202", "HB2147", "1983-04-20", "relating to the criminal code"),
        (5, "24th-legislature-2nd-regular-session", 1960, "act", "35", "SB1", "1960-03-01", "relating to insurance"),
    ]  # fmt: skip
    for a in acts:
        con.execute("INSERT INTO acts (id, session_slug, year, kind, chapter, bill, signed_date, title_text, path)"
                    " VALUES (?,?,?,?,?,?,?,?,?)", (*a, f"p{a[0]}"))  # fmt: skip
    for act, action, sec in [(1, "amend", "13-1403"), (2, "add", "13-1403"), (4, "amend", "13-1403"), (5, "amend", "20-229")]:
        con.execute("INSERT INTO act_sections (act_id, action, section) VALUES (?,?,?)", (act, action, sec))
    ops = [
        (1, "58-24", "1958-03-04", 1958, "13-1403"),  # quotes "§13-1403. Arrest by officer without warrant"
        (2, "77-120", "1977-07-01", 1977, "13-1403"),  # after the signing, before the code took effect: may be either
        (3, "I85-010", "1985-02-01", 1985, "13-1403"),
        (4, "62-46-L", "1962-08-01", 1962, "15-442"),  # "may provide transportation ... (A.R.S. §15-442)"
        (5, "I82-001", "1982-01-05", 1982, "15-442"),
        (6, "62-60-L", "1962-05-22", 1962, "20-229"),  # amended since, never added anew
        (7, "None-date", None, 1976, "13-1403"),
    ]
    for oid, num, date, year, sec in ops:
        con.execute("INSERT INTO opinions (id, number, date, year, title, status) VALUES (?,?,?,?,?,?)",
                    (oid, num, date, year, f"Opinion {num}", "issued"))  # fmt: skip
        con.execute("INSERT INTO opinion_cites (opinion_id, section, code, found_in) VALUES (?,?,'ars','text')", (oid, sec))
    return con


def test_a_cite_dated_before_the_act_that_put_today_s_section_under_its_number_is_tagged_not_dropped():
    con = _earlier_db()
    counts = index.tag_earlier_sections(con)
    tags = {
        r[0]: (r[1], r[2])
        for r in con.execute(
            "SELECT o.number, c.earlier_act_id, c.earlier_reason FROM opinion_cites c JOIN opinions o ON o.id = c.opinion_id"
        )
    }
    assert tags == {
        "58-24": (2, "added"), "77-120": (None, None), "I85-010": (None, None), "62-46-L": (3, "title replaced"),
        "I82-001": (None, None), "62-60-L": (None, None), "None-date": (2, "added"),
    }  # fmt: skip
    assert sum(counts.values()) == 3
    out = {"result": {"section": "13-1403"}, "caveats": []}
    store._opinions_citing(con, "13-1403", out)
    by = {o["number"]: o for o in out["result"]["opinions"]}
    assert set(by) == {"58-24", "77-120", "I85-010", "None-date"}  # kept, and said apart
    assert by["58-24"]["cites_earlier_section"] == (
        "cites an earlier section that had this number: Laws 1977, ch. 142 (HB2054) added the 13-1403 held now on "
        "1977-05-31, after this opinion's date (or the number is misread)"
    )
    assert "cites_earlier_section" not in by["I85-010"] and "earlier_reason" not in by["I85-010"]
    assert any(c["code"] == "number_reused" and "2 of these opinions" in c["text"] for c in out["caveats"])
    r = store.get_opinions(con, section="15-442")
    first = {o["number"]: o for o in r["result"]}
    assert "replaced all of title 15 on 1981-01-23" in first["62-46-L"]["cites_earlier_section"]
    assert first["62-46-L"]["cites_of_earlier_sections"] == ["15-442"] and first["62-46-L"]["cites"] == ["15-442"]
    assert "cites_earlier_section" not in first["I82-001"]
    assert "cites_of_earlier_sections" not in store.get_opinions(con, number="62-60-L")["result"][0]


def test_the_server_tools(synthetic_index):
    from azlex_mcp import server

    server.configure(synthetic_index[0])
    try:
        r = server.get_opinions(section="13-431", include_text=True, max_chars=100)
        assert r["result"][0]["number"] == "76-17" and len(r["result"][0]["text"]) == 100
        h = server.get_section_history("13-431", include_opinions=True)
        assert [o["number"] for o in h["result"]["opinions"]] == ["76-17"]
        assert "opinions" not in server.get_section_history("13-431")["result"]
        assert set(server.get_scheduled_repeals()) == {"result", "coverage", "caveats"}
    finally:
        server.configure(None)


def test_each_schema_statement_stands_alone():
    # a refresh recreates a missing table from SCHEMA split on ";": a semicolon in a comment cut opinions' statement
    pieces = [p for p in index.SCHEMA.split(";") if "CREATE " in p]
    assert all(sqlite3.complete_statement(p + ";") for p in pieces)
    con = sqlite3.connect(":memory:")
    for p in pieces:
        if "CREATE TABLE opinion" in p:
            con.execute(p)


def test_a_reviewers_blank_page_note_is_no_text(tmp_path):
    from azlex_tools.ag_opinions import reviewed_text

    f = tmp_path / "p0004.md"
    f.write_text('---\nnode_id: "65396"\npage: 4\nread_by: a human reviewer\n---\n\n(page is empty)\n')
    assert reviewed_text(f) == ""
    f.write_text("---\nread_by: a human reviewer\n---\n\nMr. Clyde Killingsworth\n")
    assert reviewed_text(f) == "Mr. Clyde Killingsworth"


def test_an_arizona_memory_letter_s_date_is_its_own_not_the_one_it_answers():
    # I80-102: the letterhead's date unread; "your letter of November 14, 1979" is the request's: no date, not that one
    i80_102 = (
        "ino Attorney General STATE CAPITOL - Phoenix, Arizona 83007 4 Rabert B. Corbin Log INTERAGENCY Ms. Mimi Morron "
        "Arizona State Personnel Board Room 805 West Wing, State Capitol Phoenix, AZ 85007 Re: 180-102 (R79-303) Dear Ms. "
        "Morron: We are writing in response to your letter of November 14, 1979, in which you asked for our opinion"
    )
    assert ao.letter_date(i80_102, 1980) is None
    # I89-017: "February 14, -1989" unread, "your December 7, 1988 letter" referred to
    i89_017 = (
        "Attorney General 1275 WEST WASHINGTON Phoenix, Arizona 85007 Robert BR. Corbin February 14, -1989 A. Dean "
        "Pickett Mangum, Wall, Stoops & Warden 222 East Birch Street P.O. Box 10 Flagstaff, Arizona 86002 Re: 189-017 "
        "(R88-138) Dear Mr. Pickett: Pursuant to A.R.S. § 15-253(B), we have reviewed the opinion expressed in your "
        "December 7, 1988 letter to John L. Vest"
    )
    assert ao.letter_date(i89_017, 1989) is None
    # 50-120: the letterhead's "Mey 5, 1950" unread; the second page's running header gives it
    filler = "x " * 500
    i50_120 = (
        "~~ —~ ly penn Mey 5, 1950 LAW IBRARY | M. L. Brooks, Superintendent Pr ~ Department of Public Instruction "
        "Capitol Building Phoenix, Arizona WA Dear Mr. Brooks: Wie acknowl edge receipt of your letter of April 25, 1950, "
        f"requesting an opinion {filler} (Emphasis supplied.) 50-120 M. L. Brooks, Superintendent | ‘Page two Department "
        'of Public Instruction May 5, 1950 "From the above provision of the Constitution'
    )
    assert ao.letter_date(i50_120, 1950) == "1950-05-05"
    # 78-214: "August 109, 1978" unread; "In your letter of March 31, 1978" the request's; "Page Two ... August 10, 1978"
    i78_214 = (
        "DEPARTMENT OF LAW OFFICE OF THE Attorney General STATE CAPITOL Phoenix, Arizona 85007 August 109, 1978 Merlin K. "
        "Duval, M.D., Chairman State Health Planning Advisory Council Re: 78-214 (R78-96) BRUCE E. BABBITT ATTORNEY "
        f"GENERAL Dear Dr. Duval: In your letter of March 31, 1978 you requested our advice {filler} judicially "
        "determined. Office of the Mr. Merlin K. Duval Attorney General Page Two Phoenix, Arizona August 10, 1978 Your"
    )
    assert ao.letter_date(i78_214, 1978) == "1978-08-10"
    # I83-115: the enclosed county attorney's opinion's own pages ("Page 2 September 23, 1983") are not the letter's
    i83_115 = (
        "Attorney General 1275 WEST WASHINGTON Phoenix, Arizona 85007 Robert KR. Qorhin Ms. Candyce C. Beumler Deputy "
        "County Attorney Re: 1I83-115 (R83-135) Dear Ms. Beumler: Pursuant to A.R.S. § 15-253.B, we decline to review your "
        f"opinion dated September 23, 1983, to Dr. Nutting {filler} 0. K. Nutting, Ed.D. R83- 13 Page 2 September 23, "
        "1983 pay the teacher"
    )
    assert ao.letter_date(i83_115, 1983) is None
    # from 1980 the numbers run by the calendar year: not a December before it
    assert ao.letter_date("Attorney General December 20, 1979 Re: I80-036 Dear Mr. Hatch:", 1980) is None
    assert ao.letter_date("December 20, 1968 Opinion No. 69-4", 1969) == "1968-12-20"  # before 1980 it may be
    # a letterhead's own date stands, "Letter Opinion" after it or the salutation OCR read before it
    i54_38 = "® re nd 7 - / oA ALL February 23, 1954 Letter Opinion No. 54-33-~L Mr, T. 0. Mullen Warden of Arizona"
    assert ao.letter_date(i54_38, 1954) == "1954-02-23"
    assert ao.letter_date("Dear Sir: April 4, 1940 L AW | BRAR v Mr, J.0. Sparks : Exooutive Secretary", 1940) == "1940-04-04"
    # 43-150: a date after the salutation is the body's ("New York, July 1, 1943")
    i43_150 = (
        "Arizona Qorporation Cormisgion | LAW Steteo Capitol :nnex Fnoenix, Arlzona Attention [ire Amos A, Chairman "
        "Gentlemen: We have jour request of August 13, 1943, for an opinion on £ Hew York, July 1, 1943, cdopntin"
    )
    assert ao.letter_date(i43_150, 1943) is None


def test_a_withdrawn_opinion_keeps_its_own_text_and_the_superseding_one_joins_azag_gov_s():
    # Arizona Memory's "22-004 (withdrawn and superseded)" (node 269296) holds Mayes's superseding opinion of May 18,
    # 2023; its "22-004" (node 249215) Brnovich's of October 28, 2022, the one withdrawn
    def item(node, title, text, ag):
        p = ao.parse_amp_title(title, 2015, 2026)
        return {
            "number": p["number"], "number_printed": p["number_printed"], "year": p["year"], "variant": p["variant"],
            "status": "withdrawn" if p["withdrawn"] else "issued", "node_id": node, "url": ao.AMP_URL.format(node),
            "years_from": 2015, "years_to": 2022, "attorney_general": ag, "text": text, "date": ao.letter_date(text, p["year"]),
        }  # fmt: skip

    original = item(
        "249215", "Arizona Attorney General Opinion 22-004",
        "MARK BRNOVICH OFFICE OF THE ARIZONA ATTORNEY GENERAL October 28, 2022 Hon. David Gowan Arizona State Senate "
        "Dear Senator Gowan, You requested a formal opinion from this Office", "Mark Brnovich",
    )  # fmt: skip
    superseding = item(
        "269296", "Arizona Attorney General Opinion 22-004 (withdrawn and superseded)",
        "STATE OF ARIZONA OFFICE OF THE ATTORNEY GENERAL ATTORNEY GENERAL OPINION No. 122-004 (R22-010) This is to "
        "inform you that Ariz. Att’y Gen. Op. 122-004, dated October 28, 2022, is withdrawn and superseded by the "
        "following formal Opinion of the same number dated May 18, 2023.", "Kris Mayes",
    )  # fmt: skip
    assert superseding["date"] is None  # the date it refers to is not its own, and May 18, 2023 is past 2022's numbers
    azag = {"number": "I22-004", "date": "2023-05-18", "year": 2023, "status": "issued", "text": "...", "source": "azag.gov",
            "attorney_general": "Kris Mayes"}  # fmt: skip
    rows, joined = ao.merge([azag], [original, superseding], [(2015, 2022, "Mark Brnovich"), (2023, 2026, "Kris Mayes")])
    assert joined == 1 and len(rows) == 2
    issued, withdrawn = rows
    assert issued["status"] == "issued" and issued["node_id"] == "269296" and issued["azmemory_url"].endswith("/269296")
    assert withdrawn["status"] == "withdrawn" and withdrawn["node_id"] == "249215" and withdrawn["date"] == "2022-10-28"
    assert withdrawn["text"].startswith("MARK BRNOVICH") and withdrawn["attorney_general"] == "Mark Brnovich"


_45_7_A = (
    "January 13, 1945 LAW LIBRARY Eid AMIONN ATORNEY GENERAL Attn: John A. McGuire, Deputy Desr Sir: Replying to your "
    "letter of January 3, 1945, bearing its inquiry as to an acceptance of Judge Seoville's decision, recently given, "
    "bearing on County Officers! Salary Bill Chapter 31, Second Special Session (Anguls sult) and as to an oplulon from "
    "this cffice a3 to the control of said law accepting thet 1t will, in all probebility, be taken to the Supreme Court "
    "for a final adjudica- tion, wo would glve as an oginion from this office that we must accept the law ss controlling"
)
_45_7_B = (
    "January 13, 1945 N LIBRARY . Mr. H, H. Baker } ) . } - County Attorney ARIZONA ATTOR Yuma Arizona Attn: John A. "
    "McGuire, Daputy Dear Sir: Replylng to your letter of January 3, 1945, bearing 1ts inaulry as to an acceptance of "
    "Judge Scoville's decision, recently given, bearing on \"County Officers! Salary Blll Chapter 31, Second Special "
    "Session (Anguls suit) end ss to an opinion - from this c¢fflce a3 to the control of said law sccepting that 1t "
    "will, in 11 probability, be taken to the Supreme Court for a final adjudica- tion, we would give as an oglnion"
)
_33_262_A = (
    "Wp eT —— Pg . - ———— 262 June 28, 1933 Mr. BE. M. Whitworth, Supt., Motor Vehicle Division, Arizona Highway "
    "Department, Phoenlx, Arizona. My dear Sir: In response to your oral request to be advised as to whether or not "
    "vehicles upon which have been constructed a derrick or crane for hand- ling heavy objects, but which is not used to "
    "transgene property, must be registered and unladen weight fees thereon pald, I advise you as follows:"
)
_33_262_B = (
    "June 28, 1933 Hon. B. B. Moeur, Governor, State of Arizona, Capitol Building, Phoenix, Arizona, My dear Governor: "
    "the Second Spe ature, in view of the fact that the legislaturXe ¢ nof\\ pass an appropri ation to care for the a "
    "mileage and expenses a be/advised as follows: gtitution provides & adoption of Bpbers of the legislature dd 20 "
    "days in any one special key shall also receive mileage y by the shortest practical route at of 20¢ per mile."
)


def test_two_scans_of_one_letter_are_one_row_and_two_letters_of_one_number_stay_two():
    def item(node, number, date, text, conf):
        return {"number": number, "date": date, "year": int(date[:4]), "variant": None, "source": "Arizona Memory",
                "node_id": node, "url": ao.AMP_URL.format(node), "text": text, "confidence": conf}  # fmt: skip

    assert ao.same_letter(_45_7_A, _45_7_B) and not ao.same_letter(_33_262_A, _33_262_B)
    rows, folded = ao.fold_copies([
        item("58505", "45-7", "1945-01-13", _45_7_A, 81.5), item("68582", "45-7", "1945-01-13", _45_7_B, 78.4),
        item("59303", "33-262", "1933-06-28", _33_262_A, 87.0), item("59306", "33-262", "1933-06-28", _33_262_B, 89.4),
    ])  # fmt: skip
    assert folded == 1 and [r["node_id"] for r in rows] == ["58505", "59303", "59306"]
    assert rows[0]["also_at"] == ["https://azmemory.azlibrary.gov/nodes/view/68582"]
    # dated apart (47-32: letterheads read February 13 and 12, 1947): one letter all the same, the better read's date
    rows, folded = ao.fold_copies(
        [item("58700", "47-32", "1947-02-13", _45_7_A, 70), item("68988", "47-32", "1947-02-12", _45_7_B, 71)]
    )
    assert folded == 1 and [(r["node_id"], r["date"]) for r in rows] == [("68988", "1947-02-12")]
    # one undated: folded, the better read kept, the date taken from the other
    rows, folded = ao.fold_copies(
        [item("58520", "45-7", "1945-01-13", _45_7_A, 60), {**item("68621", "45-7", "1945-01-13", _45_7_B, 70), "date": None}]
    )
    assert folded == 1 and rows[0]["node_id"] == "68621" and rows[0]["date"] == "1945-01-13"


def test_get_opinions_lists_the_other_copies_links():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute("INSERT INTO opinions (number, date, year, status, source, also_at) VALUES"
                " ('45-7', '1945-01-13', 1945, 'issued', 'Arizona Memory', '[\"https://azmemory.azlibrary.gov/nodes/view/68582\"]')")  # fmt: skip
    con.execute(
        "INSERT INTO opinions (number, date, year, status, source) VALUES ('45-8', '1945-01-14', 1945, 'issued', 'Arizona Memory')"
    )
    r = {o["number"]: o for o in store.get_opinions(con, year_from=1945, year_to=1945)["result"]}
    assert r["45-7"]["also_at"] == ["https://azmemory.azlibrary.gov/nodes/view/68582"] and "also_at" not in r["45-8"]


def test_a_paragraph_read_as_a_decimal_section_before_1990_is_the_base_section_s():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute("INSERT INTO acts (id, session_slug, year, kind, chapter, signed_date, path) VALUES"
                " (1, '51st-legislature-1st-regular-session', 2013, 'act', '49', '2013-04-01', 'a1'),"
                " (2, '32nd-legislature-1st-regular-session', 1975, 'act', '48', '1975-05-01', 'a2')")  # fmt: skip
    for act, action, sec in [(1, "add", "11-251.16"), (2, "amend", "38-431.01"), (2, "amend", "11-251"), (2, "amend", "38-842")]:
        con.execute("INSERT INTO act_sections (act_id, action, section) VALUES (?,?,?)", (act, action, sec))
    cites = {
        # "fill by appointment all vacancies occurring in county . . . offices." A.R.S. § 11-251.16 (11-251's paragraph
        # 16; 11-251.16 was added in 2013)
        1: ("I85-007", "1985-01-21", ["11-251.16"]),
        # "See A.R.S. § 38-842.12." beside "§ 38-842": the paragraph's cite is dropped, 38-842 kept
        2: ("I82-006", "1982-01-14", ["38-842", "38-842.12"]),
        3: ("75-9", "1975-01-15", ["38-431.01", "41-191.04"]),  # a section then, and a ".04": both stay
        4: ("I95-001", "1995-01-15", ["38-842.12"]),  # from 1990 the decimal stands
    }
    for oid, (num, date, secs) in cites.items():
        con.execute(
            "INSERT INTO opinions (id, number, date, year, status) VALUES (?,?,?,?,'issued')", (oid, num, date, int(date[:4]))
        )
        for s in secs:
            con.execute("INSERT INTO opinion_cites (opinion_id, section, code) VALUES (?, ?, 'ars')", (oid, s))
    counts = index.base_for_paragraph_decimals(con)
    got = {
        oid: [r[0] for r in con.execute("SELECT section FROM opinion_cites WHERE opinion_id = ? ORDER BY rowid", (oid,))]
        for oid in cites
    }
    assert got == {1: ["11-251"], 2: ["38-842"], 3: ["38-431.01", "41-191.04"], 4: ["38-842.12"]}
    assert sum(counts.values()) == 2


def test_a_1939_code_cite_that_is_the_opinion_s_own_number_or_a_misread_5_is_not_a_cite():
    def cited(number, year, text):
        return {(s, code) for s, code, _ in ao.cites({"number": number, "year": year, "text": text})}

    # the footer's "53-103-L", its "5" read "§"
    assert cited("53-103-L", 1953, "for purpose of an autopsy. The board, by so §3-103~L RVP: RH A, H, Wolff") == set()
    assert cited("54-185-L", 1954, "Special Assistant to KABsvlh : The Attorney General §54-165-L") == set()
    assert cited("50-104", 1950, "from seeking election to the §0-104 8 ~ a. Se” ‘Mr. Warren L. McC") == set()
    assert cited("52-107", 1952, "CHARLES C. STIDHAM Assistent Attorney General §2-107") == set()
    # "Sections 57-401 and §7-402": 57-402, its "5" read "§" (a plain "57-401" is no cite in any case)
    assert cited("49-239", 1949, "placed in the 1939 Code as Sections 57-401 and §7-402. Then in 1945") == set()
    assert cited("49-239", 1949, "placed in the 1939 Code as § 57-401 and § 57-402") == {
        ("57-401", "code1939"),
        ("57-402", "code1939"),
    }
    assert cited("47-42B", 1947, "Yo note that under Chapter §6-404, the Industrial Corie mission") == set()
    # a 1939 Code section cited plainly stands, and from 1956 the A.R.S. reading is untouched
    assert cited("77-9", 1977, "as otherwise provided by law. [§ 4-318, A.C.A. 1939.]") == {("4-318", "code1939")}
    assert cited("I83-103", 1983, "under Section §3-103 the director") == {("3-103", "ars")}


def test_an_azag_gov_opinion_s_date_is_its_letterhead_s_and_its_text_the_attorney_general_s():
    # I20-012: azag.gov's page says October 14, 2020; the opinion's head December 17, 2020
    i20_012 = (
        "STATE OF ARIZONA OFFICE OF THE ATTORNEY GENERAL ATTORNEY GENERAL OPINION By MARK BRNOVICH ATTORNEY GENERAL "
        "December 17, 2020 No. I20-012 (R20-014) Re:"
    )
    assert ao.azag_letterhead(i20_012, 2020) == "2020-12-17"
    i15_003 = (
        "MARK BRNOVICH ATTORNEY GENERAL OFFICE OF THE ATTORNEY GENERAL STATE OF ARIZONA 1275 WEST WASHINGTON STREET, "
        "PHOENIX, ARIZONA 85007-2926 • PHONE 602.542.4266 • FAX 602.542.4085 • WWW.AZAG.GOV June 16, 2015 Senator Bob "
        "Worsley"
    )
    assert ao.azag_letterhead(i15_003, 2015) == "2015-06-16"
    i00_017 = (
        "7/5/12 AG Opinions - June 26, 2000 1/3 www.azag.gov/opinions/2000/I00-017.html To: Dr. Philip E. Geiger June "
        "27, 2000 Executive Director"
    )
    assert ao.azag_letterhead(i00_017, 2000) == "2000-06-27"  # the letter's, not the printed page's title
    i24_004 = (
        "STATE OF ARIZONA OFFICE OF THE ATTORNEY GENERAL ATTORNEY GENERAL OPINION By KRIS MAYES ATTORNEY GENERAL "
        "Originally issued February 23, 2024 Amended June 23, 2025 No. I24-004"
    )
    assert ao.azag_letterhead(i24_004, 2024) is None  # amended: azag.gov's own date stands
    # I20-001: azag.gov's PDF text is the outside counsel's memorandum; Arizona Memory's node 59647 holds the letter
    memo = (
        "A PROFESSIONAL ASSOCIATION ATTORNEYS AT LAW MEMORANDUM TO: Maria Harper-Marinick, Chancellor Leslie Kyman "
        "Cooper, General Counsel FROM: DATE: Lynne C. Adams December 2, 2019 RE: Analysis of HB2750/A.R.S. $ 15-1444(A)7)"
    )
    letter = (
        "OFFICE OF THE ATTORNEY GENERAL STATE OF ARIZONA MARK BRNOVICH ATTORNEY GENERAL January 30, 2020 Maria "
        "Harper-Marinick, Chancellor Leslie Kyman Cooper, General Counsel c/o Lynne C. Adams Osborn Maledon, P.A. 2929 N. "
        "Central Ave. Phoenix, AZ 85012 Re: Opinion Request No. R19-021; Opinion No. 120-001 Pursuant to A.R.S."
    )
    azag = {"number": "I20-001", "date": "2020-03-31", "year": 2020, "status": "issued", "text": memo,
            "text_from": "pdf text layer", "source": "azag.gov", "attorney_general": "Mark Brnovich"}  # fmt: skip
    item = {"number": "I20-001", "year": 2020, "variant": None, "status": "issued", "node_id": "59647",
            "url": ao.AMP_URL.format("59647"), "years_from": 2015, "years_to": 2022, "attorney_general": "Mark Brnovich",
            "text": letter, "text_from": "ocr", "confidence": 95.0, "low_pages": None, "reviewed_pages": None, "pages": 24,
            "rights": "Arizona Memory: IN COPYRIGHT", "date": ao.letter_date(letter, 2020)}  # fmt: skip
    (row,), _ = ao.merge([dict(azag)], [dict(item)], [(2015, 2022, "Mark Brnovich")])
    assert row["source"] == "Arizona Memory" and row["text"] == letter and row["date"] == "2020-01-30"
    # an azag.gov text that is the opinion stays, number or no number at its head (I07-001's)
    i07 = "STATE OF AFUZONA OFFICE OF THE ATTORNEY GENERAL ATTORNEY GENERAL OPINION by TERRY GODDARD"
    (row,), _ = ao.merge([{**azag, "text": i07}], [dict(item)], [(2015, 2022, "Mark Brnovich")])
    assert row["source"] == "azag.gov" and row["text"] == i07


def test_an_item_filed_in_another_attorney_general_s_collection_takes_its_year_s():
    terms = [(1933, 1935, "Arthur T. LaPrade"), (1935, 1937, "John L. Sullivan"), (1937, 1944, "Joe Conway"),
             (1953, 1955, "Ross F. Jones")]  # fmt: skip

    def item(node, title, collection):
        lo, hi, ag = ao.collection(f"Arizona Attorney General Opinions > Attorney General Opinions, {collection}")
        p = ao.parse_amp_title(title, lo, hi)
        return {"number": p["number"], "year": p["year"], "date": None, "variant": None, "status": "issued",
                "source": None, "node_id": node, "url": ao.AMP_URL.format(node), "years_from": lo, "years_to": hi,
                "attorney_general": ag, "text": None}  # fmt: skip

    rows, _ = ao.merge(
        [],
        [
            item("58786", "Arizona Attorney General Opinion 53-65", "1933-1935, Arthur T. LaPrade"),
            item("57000", "Arizona Attorney General Opinion 39-162", "1935-1937, John L. Sullivan"),
            item("56900", "Arizona Attorney General Opinion 35-10", "1935-1937, John L. Sullivan"),
        ],
        terms,
    )
    assert [(r["number"], r["attorney_general"]) for r in rows] == [
        ("53-65", "Ross F. Jones"), ("39-162", "Joe Conway"), ("35-10", "John L. Sullivan")
    ]  # fmt: skip


def test_a_ballot_measures_day_is_its_election_and_the_tags_follow_it_once_it_is_known():
    # Proposition 201 of November 2006 is printed in 2007's volume: an opinion of December 2006 cites its section
    con = _earlier_db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (9, '48th-legislature-1st-regular-session',"
        " 2007, 'measure', 'PROP-201', 'p9')"
    )
    con.execute("INSERT INTO act_sections (act_id, action, section) VALUES (9, 'add', '36-601.01')")
    con.execute(
        "INSERT INTO opinions (id, number, date, year, title, status) VALUES (9, 'I06-007', '2006-12-22', 2006, 'x', 'issued')"
    )
    con.execute("INSERT INTO opinion_cites (opinion_id, section, code, found_in) VALUES (9, '36-601.01', 'ars', 'text')")
    tag = "SELECT earlier_act_id FROM opinion_cites WHERE opinion_id = 9"
    index.tag_earlier_sections(con)  # before the measure's day is known: the volume's year stands in
    assert tuple(con.execute(tag).fetchone()) == (9,)
    con.execute("UPDATE acts SET effective_date = '2006-11-07' WHERE id = 9")
    counts = index.tag_earlier_sections(con)  # the build runs it again after the measures' days are set
    assert tuple(con.execute(tag).fetchone()) == (None,)
    assert sum(counts.values()) == 3  # the others as before


def test_one_attorney_general_is_written_one_way():
    """azag.gov's I13-012 (2013-09-18) signs "Tom Horne" inside Thomas C. Horne's 2011-2015 span: one spelling, the
    rows' most common. Two of a surname whose years do not meet, or another first initial, stay apart."""
    rows = [{"attorney_general": "Thomas C. Horne", "date": d} for d in ("2011-05-04", "2013-01-10", "2015-01-02")]
    rows += [
        {"attorney_general": "Tom Horne", "date": "2013-09-18"},
        {"attorney_general": "Ross F. Jones", "date": "1950-03-01"},
        {"attorney_general": "Ross F. Jones", "date": "1951-03-01"},
        {"attorney_general": "Wiley E. Jones", "date": "1925-01-01"},
        {"attorney_general": "Ann Horne", "date": "2012-02-02"},
    ]
    assert ao.one_spelling(rows) == 1
    assert [r["attorney_general"] for r in rows] == [
        "Thomas C. Horne", "Thomas C. Horne", "Thomas C. Horne", "Thomas C. Horne",
        "Ross F. Jones", "Ross F. Jones", "Wiley E. Jones", "Ann Horne",
    ]  # fmt: skip


def test_a_section_cited_by_the_word_from_1956_on_is_the_ars_s_unless_its_citation_names_another_code():
    text = (
        "Section 30-505 A.R.S. applies, as do Sections 42-1309 and 42-1310, Arizona Revised Statutes, and A,R.S. Section"
        " 15-442. The judges acted under Section 19-404 of the 1939 Arizona Code; see also Sec. 10-401, A,C.,A. 1939,"
        " Section 10-921, supra, (now A,R,S. § 35-152), and Section 76-227, Nebraska Revised Statutes."
    )
    o = {"number": "63-41-L", "year": 1963, "text": text}
    assert sorted(ao.cites(o)) == [
        ("10-401", "code1939", "text"),
        ("10-921", "code1939", "text"),
        ("15-442", "ars", "text"),
        ("19-404", "code1939", "text"),
        ("30-505", "ars", "text"),
        ("35-152", "ars", "text"),
        ("42-1309", "ars", "text"),
        ("42-1310", "ars", "text"),
    ]
    # only a section the index holds, where the caller names them: 56-20's "Section 16-2010 provides" is the 1939 Code's
    assert [s for s, _, _ in ao.cites(o, known={"30-505", "15-442"})] == [
        "30-505",
        "15-442",
        "19-404",
        "10-401",
        "10-921",
        "35-152",
    ]
    # before 1956 a section is read by the "§" alone
    assert ao.cites({"number": "50-111", "year": 1950, "text": "Section 12-401 provides"}) == []
    # a "§" citation of the same number says which code, wherever it stands
    later = "Section 12-401 of the Code of 1939 is now A.R.S. § 38-503; Opinion 50-111 construed A.R.S. § 12-401."
    assert ("12-401", "ars", "text") in ao.cites({"number": "75-14", "year": 1975, "text": later})


def _word_cites(number, year, text, known):
    return sorted(ao.cites({"number": number, "year": year, "text": text}, known))


def test_a_bare_word_cite_takes_the_code_the_opinion_names_for_that_number():
    # 56-39: "Section 9-101, et seq." first, then "Section 9-101, ACA, 1939"; "Sec- tion" split at a line's end
    text = "under Section 9-101, et seq. The same Section 9-101, ACA, 1939 reads; see Sec- tion 9-103, ACA, 1939."
    assert _word_cites("56-39", 1956, text, {"9-101", "9-103"}) == [("9-101", "code1939", "text"), ("9-103", "code1939", "text")]
    # 58-18: "of the Arizona Code" without 1939 is the A.R.S. of the opinion's day
    assert _word_cites("58-18", 1958, "Section 15-445 (B) of the Arizona Code provides", {"15-445"}) == [
        ("15-445", "ars", "text")
    ]


def test_a_word_cite_s_code_named_after_a_brace_a_subdivision_or_the_next_cite_of_its_list():
    assert _word_cites("57-25", 1957, "section 16-801 {now A.R.S. § 9-402) provides", {"16-801", "9-402"}) == [
        ("16-801", "code1939", "text"),
        ("9-402", "ars", "text"),
    ]
    text = "section 17-307 and section 17-309, subdiv. 22, Arizona Code 1939, provide"
    assert _word_cites("75-131", 1975, text, {"17-307", "17-309"}) == [
        ("17-307", "code1939", "text"),
        ("17-309", "code1939", "text"),
    ]


def test_in_an_opinion_naming_the_uniform_commercial_code_its_own_section_numbers_are_not_the_ars():
    assert _word_cites("68-2", 1968, "A.R.S. § 44-3141 (U.C.C. § 9-402) and Section 9-402(3)", {"44-3141", "9-402"}) == [
        ("44-3141", "ars", "text")
    ]
    assert _word_cites("75-54", 1975, "(Uniform Commercial Code, hereinafter U.C.C.) Section 3-104 defines", {"3-104"}) == []


def test_a_decimal_section_split_by_ocr_is_read_whole_where_the_index_holds_it():
    assert _word_cites("65-43-L", 1965, "Section 41-511. 26, A.R.S. provides", {"41-511", "41-511.26"}) == [
        ("41-511.26", "ars", "text")
    ]
    assert _word_cites("60-34-L", 1960, "under Sec. 41-571. 15 the board", {"41-571"}) == []


def test_a_section_a_bill_proposes_is_not_a_cite():
    assert _word_cites("72-15", 1972, "Section 23-421 of House Bill 2154 would", {"23-421"}) == []
    text = "Section 36-2172.B of Senate Bill 1268 and proposed Section 36-2172.A"
    assert _word_cites("74-10-L", 1974, text, {"36-2172"}) == []
    text = "The proposed Section 15-1213 has adopted the terms. We regard Section 15-1213, as it 1s proposed, as valid."
    assert _word_cites("58-39", 1958, text, {"15-1213"}) == []
    text = "which would be amended by Senate Bill 1202, by adding sections 41-826 and 41-826.01 through 41-826.07"
    assert _word_cites("75-123", 1975, text, {"41-826", "41-826.01"}) == []
    # an act's amendment stays a cite
    assert _word_cites("60-1", 1960, "Section 15-442, as amended by House Bill 161, provides", {"15-442"}) == [
        ("15-442", "ars", "text")
    ]


def test_a_bare_number_beside_numbers_the_opinion_gives_one_code_takes_it():
    # 56-39: 9-101 and 9-103 are the 1939 Code's; "Section 9-102" between them is too
    text = "Section 9-101, ACA, 1939 reads; Section 9-103, ACA, 1939 too; and in Section 9-102 the architect is employed."
    got = _word_cites("56-39", 1956, text, {"9-101", "9-102", "9-103"})
    assert ("9-102", "code1939", "text") in got
    # 74-10-L: 36-2172 is Senate Bill 1268's; 36-2171 and 36-2173 beside it are the bill's too, and "the proposed act"
    text = (
        "Section 36-2172.B of Senate Bill 1268 differs. Section 36-2171 refers to the Social Security Act; Section"
        " 36-2173 directs the department. Section 36-2174 of the proposed act provides."
    )
    assert _word_cites("74-10-L", 1974, text, {"36-2171", "36-2172", "36-2173", "36-2174"}) == []


def test_the_former_section_and_a_1952_supplement_are_the_1939_codes():
    text = "A.R.S. §11-424, being the rewritten version of the former Section 12-711, 1952 Code Supplement, provides"
    assert _word_cites("56-92", 1956, text, {"11-424", "12-711"}) == [("11-424", "ars", "text"), ("12-711", "code1939", "text")]
    got = _word_cites("56-92", 1956, "under Section 12-711, 1954 Supplement, the salary", {"12-711"})
    assert got == [("12-711", "code1939", "text")]
    # 61-59: "(formerly Section 11-251 (4))" is the A.R.S.'s, the 1928 code's section's later number
    text = "held that Section 774(4) R. C. 1928, (formerly Section 11-251 (4),) giving power"
    assert _word_cites("61-59", 1961, text, {"11-251"}) == [("11-251", "ars", "text")]
