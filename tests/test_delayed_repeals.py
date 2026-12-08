import sqlite3

import pymupdf

from azlex_mcp import store
from azlex_tools import index
from azlex_tools.session_laws import delayed_repeals


def _pdf(tmp_path, lines):
    """lines: (top, citation column, date column, repeal-citation column)."""
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    for y, *cols in lines:
        for x, text in zip((59, 239, 383), cols):
            if text:
                page.insert_text((x, y), text, fontsize=9)
    path = tmp_path / "sdr.pdf"
    doc.save(path)
    return path


def test_part_one_by_citation(tmp_path):
    pdf = _pdf(
        tmp_path,
        [
            (40, "I. STATUTORY DELAYED", "AND CONDITIONAL", "REPEALS"),
            (60, "A.R.S. CITATION", "REPEAL DATE", "REPEAL CITATION"),
            (80, "43-1086", "January 1, 2027", "L08, Ch. 243, sec. 6, as amended"),
            (92, "(Credit for donation to the", "", "by L12, Ch. 281, sec. 2"),
            (104, "military family relief fund)", "", ""),
            (120, "Title 31, Ch. 2, Art. 6", "July 1, 2030", "L22, Ch. 44, sec. 14"),
            (132, "(31-281 et seq.)", "", ""),
            (150, "37-1401, 37-1402,", "Conditionally Repealed", "L08, Ch. 159, sec. 3"),
            (162, "37-1403 and 37-1404", "(no date specified)", ""),
            (180, "II. STATUTORY DELAYED", "AND CONDITIONAL", "REPEALS BY YEAR"),
            (200, "99-1", "July 1, 2099", "L23, Ch. 1, sec. 1"),
            (220, "III. CONDITIONALLY", "EFFECTIVE", "STATUTES"),
            (240, "42-6105.01", "2025 Election", "L23, Ch. 203, sec. 33"),
            (252, "(County transportation excise tax)", "", ""),
        ],
    )
    got = delayed_repeals.rows(pdf)
    assert [(r["sections"], r["et_seq"], r["date"], r["condition"]) for r in got[:3]] == [
        ("43-1086", "", "2027-01-01", ""),
        ("31-281", "yes", "2030-07-01", ""),
        ("37-1401 37-1402 37-1403 37-1404", "", None, "Conditionally Repealed (no date specified)"),
    ]
    assert got[0]["act_citation"] == "L08, Ch. 243, sec. 6, as amended by L12, Ch. 281, sec. 2"
    assert [r["kind"] for r in got] == ["repeal"] * 3 + ["conditional"]
    assert got[3]["condition"] == "2025 Election" and got[3]["subject"] == "(County transportation excise tax)"
    assert delayed_repeals.through(got, 2024) == 2023


def test_scanned_book_numerals_and_misreadings(tmp_path):
    """The 2025 book is a scan: its OCR reads "II." as "Il." and "III." as "II.", "Ch," for "Ch." and so on."""
    pdf = _pdf(
        tmp_path,
        [
            (40, "I. STATUTORY DELAYED", "AND CONDITIONAL", "REPEALS"),
            (80, "44-1302", "July 1, 2030", "L97, Ch, 99, sec, 7, as amended by LO7, Ch. 31, sec. |"),
            (92, "{Consumer fund}", "", ""),
            (110, "36-2901.08", "Conditionally Repealed", "L13, ISS, Ch. 10, sec. 52"),
            (180, "Il. STATUTORY DELAYED", "AND CONDITIONAL", "REPEALS BY YEAR"),
            (200, "99-1", "July 1, 2099", "L23, Ch. 1, sec. 1"),
            (220, "II. CONDITIONALLY", "EFFECTIVE", "STATUTES"),
            (240, "3-3493", "July 1, 2027", "L17, Ch. 295, sec. 3"),
        ],
    )
    got = delayed_repeals.rows(pdf)
    assert [(r["kind"], r["citation"]) for r in got] == [
        ("repeal", "44-1302"),
        ("repeal", "36-2901.08"),
        ("conditional", "3-3493"),
    ]
    assert got[0]["act_citation"] == "L97, Ch. 99, sec. 7, as amended by L07, Ch. 31, sec. 1"
    assert got[0]["subject"] == "(Consumer fund)" and got[1]["act_citation"] == "L13, 1SS, Ch. 10, sec. 52"


def test_long_subject_running_into_the_date_column(tmp_path):
    pdf = _pdf(
        tmp_path,
        [
            (40, "III. CONDITIONALLY", "EFFECTIVE", "STATUTES"),
            (80, "36-2517.02", "January 1, 2031", "L25, Ch. 231, sec. 5"),
            (92, "(United States food and drug", "", ""),
            (104, "administration; medication;", "rescheduling)", ""),
        ],
    )
    got = delayed_repeals.rows(pdf)
    assert got[0]["condition"] == "" and got[0]["subject"].endswith("medication; rescheduling)")


def test_carry_keeps_repeals_whose_date_came(tmp_path):
    old = [
        {
            "kind": "repeal",
            "citation": c,
            "sections": c,
            "et_seq": "",
            "date": d,
            "condition": "",
            "act_citation": "L21",
            "subject": "s",
            "page": 1,
        }
        for c, d in [("28-7678", "2025-01-01"), ("15-1", "2027-01-01"), ("15-2", "2030-01-01")]
    ]
    new = [dict(old[2])]
    fm = {"source": "Council, 2024", "source_url": "u", "through": 2023}
    got = delayed_repeals.carry(old, fm, new, 2025)
    assert [(r["citation"], r["source"], r["through"]) for r in got] == [("28-7678", "Council, 2024", 2023)]
    path = tmp_path / delayed_repeals.OUT_NAME
    path.write_text(delayed_repeals.render(new + got, "Council, 2025", "v", 2024))
    back = delayed_repeals.load(path)
    assert [(r["citation"], r["source"]) for r in back] == [("15-2", None), ("28-7678", "Council, 2024")]


def test_get_section_warns_of_a_repeal_still_to_come(tmp_path):
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO delayed_repeals (number, kind, citation, et_seq, date, condition, act_citation, subject,"
        " edition, source) VALUES ('43-1086', 'repeal', '43-1086', 0, '2027-01-01', '', 'L08, Ch. 243, sec. 6, as amended by"
        " L12, Ch. 281, sec. 2', 'Military family relief fund', 2023, 'Legislative Council, Statutory Delayed Repeals, 2024')"
    )
    con.execute("INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (1, 's', 2026, 'act', '134', 'p')")
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, target_kind, target_year, target_session, target_chapter,"
        " target_section) VALUES (1, '9', 'amend', 'session_law', 2008, 'regular', '243', '6')"
    )
    result, caveats = {}, []
    store._scheduled_repeal(con, "43-1086", "2026-10-27", result, caveats)
    assert [c["code"] for c in caveats] == ["scheduled_repeal"]
    # Laws 2026 ch. 134 changed the provision after the list: the date is the list's, not stated as fact
    assert "list gives 43-1086 as repealed effective 2027-01-01" in caveats[0]["text"]
    assert caveats[0]["changed_since"] == ["Laws 2026, ch. 134"]
    caveats = []
    store._scheduled_repeal(con, "43-1086", "2027-06-30", {}, caveats)
    assert "may no longer be law" in caveats[0]["text"]
    con.execute(
        "INSERT INTO delayed_repeals (number, kind, citation, et_seq, date, condition, act_citation, subject, source)"
        " VALUES ('42-6105.01', 'conditional', '42-6105.01', 0, NULL, '2025 Election', 'L23, Ch. 203, sec. 33',"
        " 'County transportation excise tax', 'Council')"
    )
    caveats = []
    store._scheduled_repeal(con, "42-6105.01", "2026-10-27", {}, caveats)
    assert caveats[0]["code"] == "conditional_enactment" and "(2025 election)" in caveats[0]["text"]


def test_a_passed_repeal_date_checked_against_later_acts_and_whole_titles():
    """Laws 2025, ch. 208 repealed the provision repealing 38-961's article; Laws 2025, ch. 242 added 15-217 again after
    its repeal; the 2026 compilation holds all of title 4 and not 4-203.06; title 35's is incomplete, so 35-462 is open."""
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    for number, cite, date, act in [
        ("15-217", "15-217", "2025-07-01", "L24, Ch. 218, sec. 2"),
        ("38-961", "Title 38, Ch. 6, Art. 1", "2025-10-01", "L12, Ch. 287, sec. 2"),
        ("4-203.06", "4-203.06", "2026-01-01", "L21, Ch. 375, sec. 4"),
        ("35-462", "35-462", "2025-01-01", "L21, Ch. 328, sec. 2"),
    ]:
        con.execute(
            "INSERT INTO delayed_repeals (number, kind, citation, et_seq, date, condition, act_citation, subject,"
            " edition, source) VALUES (?, 'repeal', ?, 0, ?, '', ?, '', 2024, 'Council, 2025')",
            (number, cite, date, act),
        )
    con.execute("INSERT INTO coverage VALUES (2026, 4, 'Alcoholic beverages', 89, 89), (2026, 35, 'Public finances', 10, 300)")
    con.execute(
        "INSERT INTO section_versions (section, title, compilation_year, path, creation_date, chars) VALUES"
        " ('4-203.07', 4, 2026, 'a', '2026-09-08', 1500), ('35-461', 35, 2026, 'b', '2026-09-08', 1500)"
    )
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (1, 's', 2025, 'act', '208', 'p'),"
        " (2, 's', 2025, 'act', '242', 'q')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, target_kind, target_year, target_session, target_chapter,"
        " target_section) VALUES (1, '30', 'repeal', 'session_law', 2012, 'regular', '287', '2')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, eff_date)"
        " VALUES (2, '1', 'add', '15-217', 'ars', '2025-09-26')"
    )

    def text(sec):
        caveats = []
        store._scheduled_repeal(con, sec, "2026-10-27", {}, caveats)
        return caveats[0]["text"]

    assert "Laws 2025, ch. 208 repealed that provision" in text("38-961")
    assert "and Laws 2025, ch. 242 added it again" in text("15-217")
    assert "2026 compilation (made 2026-09-08, the whole title) no longer holds it: it was repealed" in text("4-203.06")
    assert "may no longer be law" in text("35-462")
