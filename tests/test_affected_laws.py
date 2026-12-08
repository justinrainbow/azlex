import pymupdf

from azlex_tools import frontmatter
from azlex_tools.session_laws import affected_laws


def _pdf(tmp_path, lines):
    doc = pymupdf.open()
    page = doc.new_page(width=900, height=1200)
    for i, line in enumerate(lines):
        page.insert_text((40, 40 + 16 * i), line, fontsize=9)
    path = tmp_path / "asl.pdf"
    doc.save(path)
    return path


def test_part_one_rows_by_the_amending_act(tmp_path):
    pdf = _pdf(
        tmp_path,
        [
            "Part I",
            "1981",
            "L74, ch 11, sec 5 .............. Amended .............. Ch 141",
            "(as am by L75, ch 45, sec 1)",
            "L77, ch 139, secs 3-5 ........ Repealed .............. Ch 91",
            "First Special Session",
            "L80, ch 253, 2SS, sec 10 ..... Amended .............. Ch 2",
            "L12, ch 4 ...................... Repealed ............ Ch 3",
            "Part II",
        ],
    )
    got = [
        (
            r["year"],
            r["session"],
            r["chapter"],
            r["action"],
            r["target_year"],
            r["target_session"],
            r["target_chapter"],
            r["target_section"],
        )
        for r in affected_laws.rows(pdf)
    ]
    assert got == [
        (1981, "regular", "141", "amended", 1974, "regular", "11", "5"),
        (1981, "regular", "91", "repealed", 1977, "regular", "139", "3"),
        (1981, "regular", "91", "repealed", 1977, "regular", "139", "4"),
        (1981, "regular", "91", "repealed", 1977, "regular", "139", "5"),
        (1981, "special-1", "2", "amended", 1980, "special-2", "253", "10"),
        (1981, "special-1", "3", "repealed", 1912, "regular", "4", None),
    ]
    assert affected_laws.rows(pdf)[0]["note"] == "(as am by L75, ch 45, sec 1)"


def test_a_scan_s_missing_year_headings_are_read_from_the_image(tmp_path, monkeypatch):
    """The 2026 edition is a scan: its text layer has the rows but not the year headings above them."""
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    pix = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 60, 80), False)
    pix.clear_with(255)
    page.insert_image(page.rect, pixmap=pix)
    for y, line in [
        (40, "Part I"),
        (100, "L74, lSS, ch 3, sec 72 ........ Amended ........ Ch 212"),
        (200, "L77, ch 139, sec 3 ........ Repealed ........ Ch 91"),
        (216, "(as am by L 76,"),
        (232, "ch 166, sec 7)"),
        (300, "Part II"),
    ]:
        page.insert_text((40, y), line, fontsize=9)
    path = tmp_path / "scan.pdf"
    doc.save(path)
    monkeypatch.setattr(affected_laws, "_heading_years", lambda page: [(70.0, "1978"), (170.0, "1979")])
    got = affected_laws.rows(path)
    assert [(r["year"], r["chapter"], r["target_session"], r["target_chapter"]) for r in got] == [
        (1978, "212", "special-1", "3"),
        (1979, "91", "regular", "139"),
    ]
    assert got[1]["note"] == "(as am by L76, ch 166, sec 7)"


def test_the_scans_misreadings_are_mended():
    assert (
        affected_laws._unscan("Ll 7, ch 295, sec 3 ..... Am.ended ..... Ch 12 8, sec 2")
        == "L17, ch 295, sec 3 ..... Amended ..... Ch 128, sec 2"
    )
    assert affected_laws._unscan("L2 l, ch 3 09, sec 8") == "L21, ch 309, sec 8"
    assert affected_laws._unscan("L74, lSS, ch 3") == "L74, 1SS, ch 3"


def test_a_later_edition_adds_only_its_later_years(tmp_path):
    first = _pdf(tmp_path, ["Part I", "2024", "L22, ch 148, sec 1 ...... Amended ...... Ch 76", "Part II"])
    affected_laws.main([str(first), "--root", str(tmp_path), "--url", "u1"])
    later = tmp_path / "later"
    later.mkdir()
    pdf = _pdf(
        later,
        [
            "Part I",
            "2024",
            "L22, ch 14, sec 1 ...... Amended ...... Ch 76",
            "2025",
            "L24, ch 211, sec 10 ...... Amended ...... Ch 235",
            "Part II",
        ],
    )
    affected_laws.main([str(pdf), "--root", str(tmp_path), "--url", "u2", "--merge"])
    got = affected_laws.load(tmp_path / affected_laws.OUT_NAME)
    assert [(r["year"], r["target_chapter"]) for r in got] == [(2024, "148"), (2025, "211")]
    fm, _ = frontmatter.read(tmp_path / affected_laws.OUT_NAME)
    assert fm["source_url"] == "u1 u2" and "2025 on from" in fm["source"]


# Lines as tesseract reads them from the 2000 and 2004 editions' page images (psm 4): the dotted leaders and the
# scan's noise stay in; a line whose action or citation is unreadable is left out.
OLD_PART_ONE = [
    "AFFECTED SESSION LAWS 1978 - 2000",
    "Part I",
    "1978",
    "L77, ch 139, S€C 3 vooceeeeeeeeesesseseeeeeseesscceceeceeseeseee Repealed............0ccccccccececeeseeeeeeeeeeeees Ch 91",
    "L77, ch 142, sec 21 ooo eeececeeeecccccceecceeeeeeesecese Amende3d.................cccceseseeeeeeeeeesseeees Ch 201",
    "L77, ch 142, sec 186.00... ceeececceceeseeeeseseesseceees jo Ch 201",  # the action is lost: no row
    "L78, Ch 8 woiceccccecceeccceceseeesesssceeceececcceeccccccccecceeeees Repealed................................ Chi87",
    "First Special Session",
    "L74, 1SS, ch 3, sec 72 ....... Amended ........ Ch 1",
    "(as am by L76,",
    "ch 166, sec 7)",
    "I980",
    "L84, ch 372, sec 25 (8 wo.eeceeecceeseeeeesccsseeeseeesees Repealed ............ Ch 215",
    "am by L85, ch 316,",
    "L80, ch 253, 2SS, sec 10.....cceceecceccecceeescceesseeee Amended ........ Ch 266 |",
    "Part II",
    "Laws 1912",
    "L12, ch 81 Repealed by L81, ch 173",
]
OLD_PART_TWO = [
    "Part II",
    "Laws 1990",
    "L95, 1SS, ch 1, sec 90 Amended by L96, 5SS, ch 7",
    "L90, ch 330, SCC 6 .o...ccecccccceccceesscceceesssccceeeeceseeececessececesecsesesscececeessessceceee Repealed by L90, ch 402",
    "{L90, ch 345, sec 1 (as am by L91, ch 251, sec 5 &",
    "",
    "L92,'6.309, SOC 22) sssccwcessississisasicienewennrasnnnnenneaenroreanaenemeraneconne Repealed by L94, 9SS, ch 2",
    "{L79, ch 103, SCC 17 ...c.eececcscssesssccssceseesseeessecescsescessssssesscecsscssssessseseeees Added by L81, ch 112",
    "L79, ch 203, sec 14 (as am by L81, ch 207, sec 12) .......... Amended by L82, ch 286",
    "L96, 5SS, ch 7, sec 3 Amended by L96, OSS, ch 9",  # "OSS" is a misread: no row
]


def test_an_older_editions_part_one_is_read_through_the_scan_s_noise():
    lines = OLD_PART_ONE
    label, parts = affected_laws.older_rows_from_lines(lines)
    assert label == "2000"
    got = [
        (
            r["year"],
            r["session"],
            r["chapter"],
            r["action"],
            r["target_year"],
            r["target_session"],
            r["target_chapter"],
            r["target_section"],
        )
        for r in parts["part I"]
    ]
    assert got == [
        (1978, "regular", "91", "repealed", 1977, "regular", "139", "3"),
        (1978, "regular", "201", "amended", 1977, "regular", "142", "21"),
        (1978, "regular", "87", "repealed", 1978, "regular", "8", None),
        (1978, "special-1", "1", "amended", 1974, "special-1", "3", "72"),
        (1980, "regular", "215", "repealed", 1984, "regular", "372", "25"),
        (1980, "regular", "266", "amended", 1980, "special-2", "253", "10"),
    ]
    assert [(r["year"], r["chapter"], r["target_year"]) for r in parts["part II"]] == [(1981, "173", 1912)]


def test_an_older_editions_part_two_is_by_the_target_law():
    parts = affected_laws.older_rows_from_lines(["Part I", "1978", *OLD_PART_TWO])[1]["part II"]
    got = [
        (
            r["year"],
            r["session"],
            r["chapter"],
            r["action"],
            r["target_year"],
            r["target_session"],
            r["target_chapter"],
            r["target_section"],
        )
        for r in parts
    ]
    assert got == [
        (1996, "special-5", "7", "amended", 1995, "special-1", "1", "90"),
        (1990, "regular", "402", "repealed", 1990, "regular", "330", "6"),
        (1994, "special-9", "2", "repealed", 1990, "regular", "345", "1"),  # the citation ran over two lines
        (1981, "regular", "112", "added", 1979, "regular", "103", "17"),
        (1982, "regular", "286", "amended", 1979, "regular", "203", "14"),
    ]


def test_an_old_entry_is_added_only_where_two_readings_agree_and_the_current_edition_lacks_it():
    def row(chapter, section, action="amended", year=1990):
        return {
            "year": year, "session": "regular", "chapter": chapter, "action": action, "target_year": 1989,
            "target_session": "regular", "target_chapter": "5", "target_section": section, "note": None,
        }  # fmt: skip

    current = [row("10", "1"), row("12", "7")]
    editions = {
        "2000": {"part I": [row("10", "1"), row("11", "2"), row("13", "3"), row("12", None)], "part II": [row("11", "2"), row("14", "4")]},
        "2004": {"part I": [row("11", "2"), row("13", "3")], "part II": [row("12", None)]},
    }  # fmt: skip
    got, seen = affected_laws.fill(current, editions)
    added = [r for r in got if r["note"]]
    # 11/2 and 13/3 are read twice and absent; 14/4 once; 12 without its section is dropped, 12/7 being the section's
    assert [(r["chapter"], r["target_section"], r["note"]) for r in added] == [
        ("11", "2", "from the 2000 and 2004 editions"),
        ("13", "3", "from the 2000 and 2004 editions"),
    ]
    assert [r["chapter"] for r in got if not r["note"]] == ["10", "12"]  # the current rows, unchanged
    assert len(seen[affected_laws.key(row("14", "4"))]) == 1


def test_older_editions_fill_the_file_and_its_source_says_so(tmp_path, monkeypatch):
    first = _pdf(tmp_path, ["Part I", "1991", "L90, ch 7, sec 1 ...... Amended ...... Ch 20", "Part II"])
    older = tmp_path / "2004.pdf"
    older.write_bytes(first.read_bytes())
    monkeypatch.setattr(
        affected_laws,
        "_ocr_lines",
        lambda pdf, cache=None: [
            "AFFECTED SESSION LAWS 1978 - 2004",
            "Part I",
            "1991",
            "L90, ch 7, sec 1 ...... Amended ...... Ch 20",
            "L90, ch 7, sec 2 ...... Amended ...... Ch 20",
            "Part II",
            "L90, ch 7, sec 2 .......... Amended by L91, ch 20",
        ],
    )
    affected_laws.main([str(first), "--root", str(tmp_path), "--url", "u1", "--older", str(older)])
    got = affected_laws.load(tmp_path / affected_laws.OUT_NAME)
    assert [(r["target_section"], r["note"]) for r in got] == [("1", None), ("2", "from the 2004 edition")]
    fm, _ = frontmatter.read(tmp_path / affected_laws.OUT_NAME)
    assert fm["rows"] == 2 and "1 entries the above lack" in fm["source"] and "2004" in fm["source"]
