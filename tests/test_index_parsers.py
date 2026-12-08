from azlex.parsers.common import derive_version, normalize_source_path, split_label
from azlex.parsers.index_accordion import parse_accordion
from azlex.parsers.index_asp import parse_asp


def counts(idx):
    chapters = len(idx["chapters"])
    articles = sum(len(c["articles"]) for c in idx["chapters"])
    sections = sum(len(a["sections"]) for c in idx["chapters"] for a in c["articles"])
    return chapters, articles, sections


def all_sections(idx):
    return [s for c in idx["chapters"] for a in c["articles"] for s in a["sections"]]


def test_normalize_source_path():
    assert normalize_source_path("/viewdocument/?docName=https://www.azleg.gov/ars/1/00101.htm") == "/ars/1/00101.htm"
    assert normalize_source_path("/FormatDocument.asp?inDoc=/ars/1/00101.htm&Title=1&DocType=ARS") == "/ars/1/00101.htm"
    assert normalize_source_path("/ars/1/00101.doc") == "/ars/1/00101.htm"
    assert normalize_source_path("/ars/13/00101-01.htm") == "/ars/13/00101-01.htm"
    assert normalize_source_path("/ars/13/01204.01.htm") == "/ars/13/01204.01.htm"
    assert (
        normalize_source_path("http://web.archive.org/web/20100924063433id_/http://www.azleg.gov/ars/1/00101.doc")
        == "/ars/1/00101.htm"
    )
    assert normalize_source_path("http://www.azleg.state.az.us:80/ars/1/00101.htm") == "/ars/1/00101.htm"
    assert normalize_source_path("/bills/foo.htm") is None
    assert normalize_source_path(None) is None


def test_accordion_title_1(fixture_text):
    idx = parse_accordion(fixture_text("live/arsDetail_title1.html"))
    assert idx["title"] == 1
    assert idx["title_name"] == "General Provision"
    assert "57th Legislature, 2nd Regular Session" in idx["banner"]
    assert counts(idx) == (8, 12, 66)  # 67 links on the page, one section is linked twice
    ch1 = idx["chapters"][0]
    assert ch1["number"] == "1" and ch1["name"] == "ARIZONA REVISED STATUTES"
    art1 = ch1["articles"][0]
    assert art1["number"] == "1" and art1["name"] == "In General"
    assert art1["sections"][0] == {
        "number": "1-101",
        "version": None,
        "heading": "Designation and citation",
        "source_path": "/ars/1/00101.htm",
    }


def test_accordion_title_13_decimal_sections(fixture_text):
    idx = parse_accordion(fixture_text("live/arsDetail_title13.html"))
    assert idx["title"] == 13
    assert counts(idx) == (48, 83, 985)  # includes chapters 7.1, 34.1, 35.1
    assert {c["number"] for c in idx["chapters"]} >= {"7.1", "34.1", "35.1"}
    ch1 = idx["chapters"][0]
    assert ch1["name"] == "GENERAL PROVISIONS" and [a["number"] for a in ch1["articles"]] == [
        ""
    ]  # sections sit directly under the chapter
    by_key = {(s["number"], s["version"]): s["source_path"] for s in all_sections(idx)}
    assert by_key[("13-101.01", None)] == "/ars/13/00101-01.htm"
    assert by_key[("13-1204", None)] == "/ars/13/01204.htm"
    assert by_key[("13-1204", 2)] == "/ars/13/01204.01.htm"  # listed as "13-1204; Version 2"
    assert len(by_key) == 985  # (number, version) is unique


def test_accordion_wayback_2017(fixture_text):
    idx = parse_accordion(fixture_text("wayback/arsDetail_2017_title1.html"))
    assert idx["title"] == 1
    assert counts(idx) == (6, 9, 53)
    assert idx["chapters"][0]["name"] == "ARIZONA REVISED STATUTES"
    assert idx["chapters"][0]["articles"][0]["name"] == "In General"
    assert idx["banner"] is None  # the 2017 page had no session banner


def test_asp_2010_word_links(fixture_text):
    idx = parse_asp(fixture_text("wayback/asp_2010_title1.html"))
    assert idx["title"] == 1
    assert idx["title_name"] == "General Provisions"
    chapters, articles, sections = counts(idx)
    assert (chapters, articles, sections) == (6, 8, 44)  # Title 1 was smaller in 2010
    ch1 = idx["chapters"][0]
    assert ch1["number"] == "1" and ch1["name"] == "ARIZONA REVISED STATUTES"
    assert ch1["articles"][0]["name"] == "In General"
    assert ch1["articles"][0]["sections"][0] == {
        "number": "1-101",
        "version": None,
        "heading": "Designation and citation",
        "source_path": "/ars/1/00101.htm",
    }
    assert idx["chapters"][1]["name"] == "LAW AND STATUTES"


def test_asp_2003_formatdocument_links(fixture_text):
    idx = parse_asp(fixture_text("wayback/asp_2003_title1.html"))
    assert idx["title"] == 1
    chapters, articles, sections = counts(idx)
    assert (chapters, articles, sections) == (4, 7, 41)  # matches the 41 sections the Wayback CDX index holds for 2003
    first = idx["chapters"][0]["articles"][0]["sections"][0]
    assert first["number"] == "1-101" and first["source_path"] == "/ars/1/00101.htm"
    assert all(s["source_path"].startswith("/ars/1/") for s in all_sections(idx))


def test_split_label_and_derive_version():
    assert split_label("13-105") == ("13-105", None)
    assert split_label("13-101.01") == ("13-101.01", None)
    assert split_label("13-1204; Version 2") == ("13-1204", 2)
    assert split_label("9-500.11; Version 2") == ("9-500.11", 2)
    assert split_label("47-2A101") == ("47-2A101", None)
    assert split_label("TEST AND STATUTE") == (None, None)
    assert split_label("") == (None, None)

    assert derive_version("13-101.01", "/ars/13/00101-01.htm") is None
    assert derive_version("13-1204", "/ars/13/01204.htm") is None
    assert derive_version("13-1204", "/ars/13/01204.01.htm") == 2
    assert derive_version("9-500.11", "/ars/9/00500-11.01.htm") == 2
    assert derive_version("47-2A101", "/ars/47/2A101.htm") is None
    assert derive_version(None, "/ars/13/01204.01.htm") is None


def test_an_unreadable_number_is_repaired_only_to_a_unique_known_section():
    import sqlite3

    from azlex_tools import index as ix

    assert ix.invalid_variants("138-1103")[0] == ["38-1103", "18-1103", "13-1103"]
    assert ix.invalid_variants("3464")[0] == ["3-464", "34-64"]
    con = sqlite3.connect(":memory:")
    con.executescript(
        "CREATE TABLE section_versions (section TEXT); CREATE TABLE act_sections (id INTEGER PRIMARY KEY,"
        " action TEXT, section TEXT, target_kind TEXT, confidence TEXT, basis TEXT);"
    )
    con.executemany("INSERT INTO section_versions VALUES (?)", [("38-1103",), ("13-606",), ("38-606",), ("34-64",)])
    note = "number {} is not a valid section number (read as amend)"
    con.executemany(
        "INSERT INTO act_sections (action, section, basis) VALUES ('mention', NULL, ?)",
        [(note.format(n),) for n in ("138-1103", "138-606", "3464", "99999")],
    )
    assert ix.repair_invalid_numbers(con, lambda *_: None) == {"invalid": 4, "repaired": 2}
    got = con.execute("SELECT action, section, confidence FROM act_sections ORDER BY id").fetchall()
    assert got == [("amend", "38-1103", "low"), ("mention", None, None), ("amend", "34-64", "low"), ("mention", None, None)]


def test_a_signed_year_misread_by_one_digit():
    import datetime as dt

    from azlex_tools import index as ix

    assert ix._with_year(dt.date(1938, 1, 26), 1933) == dt.date(1933, 1, 26)
    assert ix._with_year(dt.date(1936, 2, 29), 1933) is None


def test_the_1939_codes_numbers_do_not_share_the_ars_keys():
    import sqlite3

    from azlex_tools import index

    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, path) VALUES (1, 's', 1951, 'act', 'p1'), (2, 't', 1999, 'act', 'p2')"
    )
    con.executemany(
        "INSERT INTO act_sections (act_id, action, section, new_number, target_kind, confidence) VALUES (?,?,?,?,?,'high')",
        [
            (1, "amend", "38-502", None, "code1939"),
            (1, "renumber", "38-503", "38-504", "code1939"),
            (2, "amend", "38-502", None, "ars"),
        ],
    )
    assert index.label_code1939(con) == 2 and index.label_code1939(con) == 0
    got = {r[0] for r in con.execute("SELECT section FROM events WHERE section LIKE '%38-50%'")}
    assert got == {"38-502", "AC1939 38-502", "AC1939 38-503", "AC1939 38-504"}
    assert [r[0] for r in con.execute("SELECT act_id FROM events WHERE section = '38-502'")] == [2]
