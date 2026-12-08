from pathlib import Path

from azlex_tools.ocr import azmemory_ingest as ing


def test_classify_session_laws():
    v = ing.classify("20949", "Session laws, State of Arizona, 1912, First Legislature, Regular Session")
    assert (v.year, v.kind) == (1912, "session-laws")
    assert v.rel_dir == Path("1912/1st-legislature-regular-session/session-laws")

    v = ing.classify("x", "Session laws, State of Arizona, 1927, Eighth Legislature, 3rd Special Session")
    assert v.rel_dir == Path("1927/8th-legislature-3rd-special-session/session-laws")

    v = ing.classify("x", "Session laws, State of Arizona, 1998, Forty-third Legislature, 2nd Regular Session")
    assert v.rel_dir == Path("1998/43rd-legislature-2nd-regular-session/session-laws")


def test_classify_session_laws_variants():
    v = ing.classify(
        "x", "Session laws, State of Arizona, 1973, Volume 2, Thirty-First Legislature, 1st Regular Session, Chapters 136 to End"
    )
    assert v.rel_dir == Path("1973/31st-legislature-1st-regular-session/session-laws-volume-2-chapters-136-to-end")
    v = ing.classify("x", "Session laws, State of Arizona, 1980 Thirty-Fourth Legislature, 2nd Regular Session")
    assert v.rel_dir == Path("1980/34th-legislature-2nd-regular-session/session-laws")
    v = ing.classify("x", "Session laws, State of Arizona, 1931-32, Tenth Legislature, 1st Special Session")
    assert v.rel_dir == Path("1931/10th-legislature-1st-special-session/session-laws")
    v = ing.classify("x", "Session laws, State of Arizona, 1977, 33rd Legislature, 1st Regular Session")
    assert v.rel_dir == Path("1977/33rd-legislature-1st-regular-session/session-laws")
    v = ing.classify("x", "Session laws, State of Arizona, 1982, Thirty-Fifth Legislature, 2nd Regular")
    assert v.rel_dir == Path("1982/35th-legislature-2nd-regular-session/session-laws")
    v = ing.classify("x", "Session laws, State of Arizona, 1944, Acts of the Sixteenth Legislature, 1st and 2nd Special Sessions")
    assert v.rel_dir == Path("1944/16th-legislature-1st-and-2nd-special-sessions/session-laws")
    v = ing.classify(
        "x", "Session laws, State of Arizona, 2024, Fifty-Sixth Legislature, 2nd Regular Session, Chapter 159 to Chapter End"
    )
    assert v.rel_dir == Path("2024/56th-legislature-2nd-regular-session/session-laws-chapters-159-to-end")
    v = ing.classify(
        "x", "Session laws, State of Arizona, 1975, Thirty-Second Legislature, 1st Regular Session, Corrected Edition"
    )
    assert v.volume_slug == "session-laws-corrected-edition"


def test_classify_all_disambiguates_collisions():
    titles = {
        "1": "Session laws, State of Arizona, 1933, Eleventh Legislature, 1st Regular Session",
        "2": "Session laws, State of Arizona, 1933, Eleventh Legislature, 1st Regular Session",
        "3": "Session laws, State of Arizona, 1935, Twelfth Legislature, 1st Regular Session",
    }
    vols = ing.classify_all(titles)
    assert vols["1"].rel_dir != vols["2"].rel_dir
    assert vols["1"].volume_slug.endswith("-node-1") and vols["2"].volume_slug.endswith("-node-2")
    assert vols["3"].volume_slug == "session-laws"


def test_classify_codes_and_titles():
    v = ing.classify("38235", "The Revised Code of Arizona, 1928")
    assert (v.year, v.kind) == (1928, "code")
    assert v.rel_dir == Path("1928/the-revised-code-of-arizona-1928")

    v = ing.classify("x", "Arizona code, 1939 : containing the General laws of Arizona, Cumulative Supplement 1952, Volume 3")
    assert (v.year, v.kind) == (1952, "code")

    v = ing.classify("339511", "Arizona Revised Statutes Title 13, Criminal Code, 1982")
    assert (v.year, v.kind) == (1982, "ars-title")

    v = ing.classify("x", "1986 Arizona revised statutes, Title 42, Taxation")
    assert (v.year, v.kind) == (1986, "ars-title")


def test_split_session_laws():
    pages = [
        "LAWS OF ARIZONA\nCHAPTER 1\nAN ACT relating to things.\nSection 1. Short title.\nThis act is short.\n",
        "Sec. 2. Effective date.\nThis act takes effect now.\nCHAPTER 2\nSection 1. Another.\nMore text.\n",
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"], u["pages"]) for u in units] == [
        ("1", None, [1]),
        ("1", "1", [1]),
        ("1", "2", [2]),
        ("2", None, [2]),
        ("2", "1", [2]),
    ]
    assert units[0]["lines"] == ["CHAPTER 1", "AN ACT relating to things."]  # running head stripped
    assert units[1]["lines"][1] == "This act is short."
    assert ing.unit_path(units[0]) == Path("chapter-1/chapter.md")
    assert ing.unit_path(units[2]) == Path("chapter-1/section-2.md")


def test_split_chapter_without_sections_and_subchapters():
    pages = [
        "CHAPTER 4.\nAN ACT\nBeing an Act to Repeal Section 66.\nApproved April 9, 1912.\n"
        "CHAPTER 5.\nAN ACT\nSec. 1. First.\nCHAPTER XIX.\nEducation.\nSec. 115. Trustees.\ntext\n",
        "CHAPTER 6.\nSec. 1. Again.\n",
    ]
    units = ing.split_sections(pages, "session-laws")
    got = [(u["chapter"], u.get("subchapter"), u["section"]) for u in units]
    assert got == [
        ("4", None, None),
        ("5", None, None),
        ("5", None, "1"),
        ("5", "XIX", None),
        ("5", "XIX", "115"),
        ("6", None, None),
        ("6", None, "1"),
    ]
    assert units[0]["lines"][-1] == "Approved April 9, 1912."
    assert ing.unit_path(units[4]) == Path("chapter-5/subchapter-xix/section-115.md")
    # a roman chapter with no chapter open is a top-level chapter
    units = ing.split_sections(["CHAPTER I\nSec. 1. Only.\n"], "session-laws")
    assert [(u["chapter"], u["section"]) for u in units] == [("1", None), ("1", "1")]


def test_split_code_and_ars_title():
    pages = ["CHAPTER 12\nARTICLE 3\n1817. Insurance agents. Every agent shall...\ncontinued line\n1818. Next one. Text.\n"]
    secs = [u for u in ing.split_sections(pages, "code") if u["section"]]
    assert [(s["chapter"], s["article"], s["section"]) for s in secs] == [("12", "3", "1817"), ("12", "3", "1818")]

    pages = ["CHAPTER 11\nARTICLE 1\n13-1101. Definitions\nIn this chapter...\n13-1102. Negligent homicide\nA. A person...\n"]
    secs = ing.split_sections(pages, "ars-title")
    assert [s["section"] for s in secs] == [None, "13-1101", "13-1102"]


def test_ingest_end_to_end_with_synthetic_pdf(tmp_path):
    import json

    import pymupdf

    pdf_dir = tmp_path / "pdf"
    pdf_dir.mkdir()
    doc = pymupdf.open()
    for text in [
        "LAWS OF ARIZONA\nCHAPTER 1\nAN ACT relating to things.\nSection 1. Short title.\nThis act is short.",
        "Sec. 2. Effective date.\nThis act takes effect now.",
        "CHAPTER 2\nSection 1. Another act.\nMore text here.",
    ]:
        page = doc.new_page()
        page.insert_text((72, 72), text, fontsize=11)
    doc.save(pdf_dir / "999.pdf")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {"items": [{"node_id": "999", "title": "Session laws, State of Arizona, 1912, First Legislature, Regular Session"}]}
        )
    )
    out = tmp_path / "ars"
    assert ing.main([str(pdf_dir), "--manifest", str(manifest), "--out", str(out)]) == 0

    vol = out / "1912" / "1st-legislature-regular-session" / "session-laws"
    pages = sorted(p.name for p in (vol / "pages").glob("*.md"))
    assert pages == ["p0001.md", "p0002.md", "p0003.md"]
    p1 = (vol / "pages" / "p0001.md").read_text(encoding="utf-8")
    assert 'node_id: "999"' in p1 and "page: 1" in p1 and "needs_ocr: false" in p1 and "Section 1. Short title." in p1
    secs = sorted(str(p.relative_to(vol / "sections")) for p in (vol / "sections").rglob("*.md"))
    assert secs == [
        "chapter-1/chapter.md",
        "chapter-1/section-1.md",
        "chapter-1/section-2.md",
        "chapter-2/chapter.md",
        "chapter-2/section-1.md",
    ]
    s2 = (vol / "sections" / "chapter-1" / "section-2.md").read_text(encoding="utf-8")
    assert "heuristic: true" in s2 and "pages: [2]" in s2 and "Sec. 2. Effective date. This act takes effect now." in s2
    assert (vol / "README.md").exists()
    # idempotent
    assert ing.main([str(pdf_dir), "--manifest", str(manifest), "--out", str(out)]) == 0


def test_mean_confidence_from_tsv():
    from azlex_tools.ocr import ocr

    tsv = (
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
        "1\t1\t0\t0\t0\t0\t0\t0\t10\t10\t-1\t\n"
        "5\t1\t1\t1\t1\t1\t0\t0\t5\t5\t90\tLaws\n"
        "5\t1\t1\t1\t1\t2\t0\t0\t5\t5\t70\tof\n"
        "5\t1\t1\t1\t1\t3\t0\t0\t5\t5\t95\t \n"
    )
    assert ocr.mean_confidence(tsv) == 80.0
    assert ocr.mean_confidence("level\tconf\ttext\n") is None


def test_chapter_number_repair():
    assert ing.repair_chapter_number("17.", 16) == ("17", False)
    assert ing.repair_chapter_number("£0.", 49) == ("50", True)
    assert ing.repair_chapter_number("8&4.", 83) == ("84", True)
    assert ing.repair_chapter_number("7.", 16) == ("17", True)
    assert ing.repair_chapter_number("82", 51) == ("52", True)
    assert ing.repair_chapter_number("§2", 51) == ("52", True)
    assert ing.repair_chapter_number("36", 55) == ("56", True)
    assert ing.repair_chapter_number("19.", 16) == ("19", False)  # small genuine gaps stay
    assert ing.repair_chapter_number("18.", 61) == (None, False)  # wrapped cross-reference
    assert ing.repair_chapter_number("61", 61) == (None, False)  # repeated heading
    assert ing.repair_chapter_number("233", None) == ("233", False)  # volume 2 starts mid-sequence
    # "CHAPTER 7." for 17 is only repaired when a bill line or "AN ACT" follows (otherwise it is a sub-chapter)
    pages = [
        "CHAPTER 16.\nSec. 1. a\nCHAPTER 7.\nAN ACT\nSec. 1. b\nCHAPTER 18.\nSec. 1. c\nCHAPTER II.\nSec. 1. d\n"
        "TITLE 32,\nCHAPTER 25.\nstill chapter 18\nSec. 2. e\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u.get("subchapter"), u.get("chapter_raw")) for u in units if u["section"] is None] == [
        ("16", None, None),
        ("17", None, "7"),
        ("18", None, None),
        ("18", "II", None),
    ]
    last = units[-1]
    assert (last["chapter"], last["section"]) == ("18", "2")
    assert "CHAPTER 25." in units[-2]["lines"] and "still chapter 18" in units[-2]["lines"]


def test_section_rule_ignores_wrapped_cross_references():
    pat = ing.PATTERNS["session-laws"]["section"]
    for line in [
        "Sec. 2. Effective date.",
        "Section 1. Section 43-1506, Arizona Revised Statutes",
        "See. 2. Title 20",
        "Sec. 15. When any bonds",
        "SECTION 3. Appropriation",
        "Sec. 4",
        "§ 7. Repeal",
        "Sec. 2, All Acts and parts of Acts",
        "Section 2 .. TAX EXEMPTIONS.",
    ]:
        assert pat.match(line), line
    for line in ["section 15-766.", "section 15-2403, subsection I", "Section 43-1506 is amended", "sections 1 and 2"]:
        assert not pat.match(line), line


def test_unnumbered_first_act_becomes_chapter_1():
    pages = ["ACTS\nAN ACT\nMaking Appropriations.\nSection 1. Money.\nSec. 2. More.\nCHAPTER 2.\nSec. 1. Next act.\n"]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"], u.get("chapter_inferred")) for u in units] == [
        ("1", None, True),
        ("1", "1", True),
        ("1", "2", True),
        ("2", None, None),
        ("2", "1", None),
    ]
    assert units[0]["lines"] == ["AN ACT", "Making Appropriations."]
    assert ing.unit_path(units[0]) == Path("chapter-1/chapter.md")
    # 1912 p. 25, as the OCR printed it: the heading, title and enacting clause become chapter 1's unit
    pages = [
        "ACTS\nAN ACT\nMaking Appropriations for the Current and Contingent Ex-\npense of Carrying on the State Legislature of the State of Arizona for the Session 1912.\n"
        "Be tt Enacted by the Legislature of the State of Arizona:\nSection 1. That the sum of Fifty Thousand Dollars.\nCHAPTER 2.\nSec. 1. Next act.\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"]) for u in units] == [("1", None), ("1", "1"), ("2", None), ("2", "1")]
    assert units[0]["lines"][0] == "AN ACT" and units[0]["lines"][-1].startswith("Be tt Enacted")
    # not applied when the first heading is 1 or the volume starts mid-sequence
    units = ing.split_sections(["Sec. 1. stray\nCHAPTER 233\nSec. 1. x\n"], "session-laws")
    assert units[0]["chapter"] is None


def test_front_table_of_contents_is_dropped_on_restart():
    pages = [
        "CHAPTER 1\nAppropriations 5\nCHAPTER 2\nRoads 9\nCHAPTER 3\nSchools 12\n",
        "CHAPTER 1\nAN ACT\nSec. 1. x\nCHAPTER 2\nSec. 1. y\nCHAPTER 3\nSec. 1. z\n",
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"], u["pages"][0]) for u in units] == [
        ("1", None, 2),
        ("1", "1", 2),
        ("2", None, 2),
        ("2", "1", 2),
        ("3", None, 2),
        ("3", "1", 2),
    ]
    # volume 2 starts mid-sequence: the restart number is the run's first number
    pages = ["CHAPTER 233\nA 5\nCHAPTER 234\nB 9\n", "CHAPTER 233\nSec. 1. x\nCHAPTER 234\nSec. 1. y\n"]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"]) for u in units] == [("233", None), ("233", "1"), ("234", None), ("234", "1")]
    # no-space heading (2005 embedded layer)
    units = ing.split_sections(["CHAPTER177\nS.B.1444\nSection 1. x\n"], "session-laws")
    assert [(u["chapter"], u["section"]) for u in units] == [("177", None), ("177", "1")]


def _group1(pat, line: str) -> str:
    """The first group of ``pat`` matched at the start of ``line``, which it must match."""
    m = pat.match(line)
    assert m is not None, line
    return m.group(1)


def test_mangled_chapter_heading_forms():
    pat = ing.PATTERNS["session-laws"]["chapter"]
    assert ing.repair_chapter_number(_group1(pat, "CHAPTER!"), None) == ("1", True)
    assert ing.repair_chapter_number(_group1(pat, "CHAPTER. l."), None) == ("1", True)
    assert ing.repair_chapter_number(_group1(pat, "CH.APTER 12"), 11) == ("12", False)
    assert ing.repair_chapter_number(_group1(pat, "CHAPTER.98"), 97) == ("98", False)
    assert ing.repair_chapter_number(_group1(pat, "CHAPTER HO"), 109) == ("110", True)
    assert _group1(pat, "CHAP TER 17") == "17" and _group1(pat, "CHAFTER 40") == "40"
    assert _group1(pat, "CHAPTER 23 7") == "23" and _group1(pat, "CHAPTER 153 7") == "153"
    assert not pat.match("CHAPTER 1 2") and not pat.match("CHAPTER 23 7 of this act")
    for line, num in [("CHARTER 85", "85"), ("GHAPTER 43", "43"), ("CHAPTL R79", "79"), ("‘ CHAPTER 147", "147")]:
        assert _group1(pat, line) == num, line
    assert ing.repair_chapter_number(_group1(pat, "CHAPTER i116"), 115) == ("116", True)
    for line, num in [
        ("CHAPTER NO. 2", "2"),
        ("CHAPTER HO. 3", "3"),
        ("CHAPTSR 4,", "4"),
        ("| _ CHAPTER 8", "8"),
        ("CHAPTER 9 ‘or use until Session Laws are printed", "9"),
        ("CHAPTER .94", "94"),
        ("CHAPTER 146 a", "146"),
        ("CHAPTER 111 _ for use until Session Laws", "111"),
    ]:
        assert _group1(pat, line) == num, line
    assert ing.repair_chapter_number("&1", 80) == ("81", True) and ing.repair_chapter_number("8&4.", 83) == ("84", True)
    for line, num in [("CHAPTER 1]", "1]"), ("CHAPTER 9. | Rep,", "9"), ("ch. , CHAPTER 11.", "11")]:
        assert _group1(pat, line) == num, line
    assert ing.repair_chapter_number("1]", 10) == ("11", True)
    assert not pat.match("CHARTER SCHOOLS") and not pat.match("CHAPTER 9, ARTICLE 1. UNLESS")
    # best-model readings (tessdata_best) of headings the fast model read cleanly
    for line, num in [("Oh. 11 | CHAPTER 11.", "11"), ("CHAPTRR 36", "36"), ("CHAT R 85", "85")]:
        assert _group1(pat, line) == num, line
    assert ing.repair_chapter_number(_group1(pat, "CHAPTER 1G5"), 164) == ("165", True)
    assert ing.repair_chapter_number(_group1(pat, "CHAPTER €7"), 66) == ("67", True)
    assert not pat.match("CHAT ROOM 5") and not pat.match("See CHAPTER 5 of this act for the")
    assert not pat.match("CHAPTER 2.1")  # an ARS chapter an act adds


def test_section_sign_needs_a_digit():
    pat = ing.PATTERNS["session-laws"]["section"]
    assert not pat.match("§. 7. The Arizona state library. archives and public records.")
    assert _group1(pat, "§ 7. Short title.") == "7"


def test_sections_are_sequence_checked():
    pages = [
        "CHAPTER 5\nAN ACT\nBe it enacted:\nSection 1. Sec. 1, chapter 101, Laws of 1953, is amended to read:\n"
        "Sec. 1. APPROPRIATION. The sum of ten dollars.\nSec. 2. EMERGENCY. Now.\n"
        "Sec. 3, Chapter 49, S. L. 1921, relating to dams\nSec. 836, Penal Code, id 35 118\n"
        "Section 33, Township 12 North, Range 18 West\nSec. 3. Repeal.\nSEC. 4, AND AMENDING SECTION 41-2373.01, ARIZONA\n"
        "SECTION 8 PROGRAM, THE OFFICE SHALL NOTIFY\nSec. 4. Done.\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"]) for u in units] == [("5", None), ("5", "1"), ("5", "2"), ("5", "3"), ("5", "4")]
    sec1 = units[1]["lines"]
    assert sec1[1].startswith("Sec. 1. APPROPRIATION")  # the quoted statute's heading stays in the amending section
    assert any(l.startswith("Sec. 836,") for l in units[2]["lines"])  # citations are text
    assert any(l.startswith("SECTION 8 PROGRAM") for l in units[3]["lines"])


def test_quote_cue_yields_to_the_acts_own_voice():
    # the 1980s text layer prints a wrapped "read:" above the heading it belongs to
    pages = [
        "CHAPTER 1\nBe it enacted:\nread:\nSection 1. Section 13-3552, Arizona Revised Statutes, is amended to\n"
        "13-3552. Definitions\nread:\nSec. 2. Section 46-451, Arizona Revised Statutes, is amended to\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [u["section"] for u in units] == [None, "1", "2"]
    # OCR comma for the period, with the act's own language, still a heading
    units = ing.split_sections(
        [
            "CHAPTER 1\nSection 1, Title 36, chapter 29, Arizona Revised Statutes, is amended\n"
            "Sec. 2, Section 8-243, Arizona Revised Statutes, is amended to read:\n"
        ],
        "session-laws",
    )
    assert [u["section"] for u in units] == [None, "1", "2"]


def test_lost_chapter_heading_is_inferred_from_enacting_clause():
    pages = [
        "CHAPTER 7\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. First.\nSec. 2. Second.\n"
        "Approved March 1.\nCHAPTI:R 8\n(House Bill 12)\nAN ACT\nRelating to roads.\n"
        "Be it enacted by the Legislature of the State of Arizona:\nSection 1. Roads.\nSec. 2. Money.\nCHAPTER 9\nSection 1. x\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"], u.get("chapter_inferred")) for u in units] == [
        ("7", None, None),
        ("7", "1", None),
        ("7", "2", None),
        ("8", None, True),
        ("8", "1", True),
        ("8", "2", True),
        ("9", None, None),
        ("9", "1", None),
    ]
    assert units[3]["lines"][0] == "CHAPTI:R 8" and units[3]["chapter_raw"] == "CHAPTI:R 8"
    assert units[2]["lines"][-1] == "Approved March 1."


def test_rejected_restart_is_recovered_when_the_sequence_continues():
    # "16" misread as "76" (one confusable digit) is repaired; "96" is not and is parked, then 17 fits
    units = ing.split_sections(["CHAPTER 1\nSec. 15. a\nSec. 76. b\nSec. 17. c\n"], "session-laws")
    assert [u["section"] for u in units] == [None, "15", "16", "17"]
    units = ing.split_sections(["CHAPTER 1\nSec. 15. a\nSec. 96. b\nSec. 17. c\n"], "session-laws")
    assert [u["section"] for u in units] == [None, "15", "17"]
    assert "Sec. 96. b" in units[1]["lines"]
    # a genuine restart confirmed by the next heading is split out retroactively
    units = ing.split_sections(["CHAPTER 1\nSec. 1. a\nSec. 2. b\nSec. 1. c\nSec. 2. d\n"], "session-laws")
    assert [(u["section"], u["lines"]) for u in units[1:]] == [
        ("1", ["Sec. 1. a"]),
        ("2", ["Sec. 2. b"]),
        ("1", ["Sec. 1. c"]),
        ("2", ["Sec. 2. d"]),
    ]


def test_articles_restart_section_numbering():
    pages = [
        "CHAPTER 64\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\nARTICLE I. SCOPE OF CODE.\nSection 1. SHORT TITLE.\nSec. 2. DEFINED.\n"
        "ARTICLE 2.\nSection 1. PURPOSE.\nSec. 2. KINDS.\nArticle 3.\nSection 1. AGENTS.\n"
        "Sec. 2. BROKERS.\nSection 1. LOST HEADING.\nSec. 2. MORE.\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["article"], u["section"], u.get("article_inferred")) for u in units] == [
        (None, None, None),
        ("1", "1", None),
        ("1", "2", None),
        ("2", "1", None),
        ("2", "2", None),
        ("3", "1", None),
        ("3", "2", None),
        ("4", "1", True),
        ("4", "2", True),
    ]
    assert "ARTICLE 2." in units[2]["lines"]  # the heading line stays with the preceding text
    # an ARTICLE line inside quoted statute text does not move sections that continue the sequence
    units = ing.split_sections(
        ["CHAPTER 2\nSec. 1. Title 15 is amended by adding article 3, to read:\nARTICLE 3. FOO\n15-131. Bar\nSec. 2. Next.\n"],
        "session-laws",
    )
    assert [(u["article"], u["section"]) for u in units] == [(None, None), (None, "1"), (None, "2")]
    assert ing.unit_path(
        ing.split_sections(["CHAPTER 64\nARTICLE 2.\nSection 1. x\nSec. 2. y\nARTICLE 3.\nSection 1. z\n"], "session-laws")[-1]
    ) == Path("chapter-64/article-3/section-1.md")


def test_abbreviated_resolution_headings_start_units():
    # 1996-97 volumes head each resolution by its abbreviation alone, the 1955 special session by "H.R. 1" with an
    # "INTRODUCED BY" line before the title; a running head "S.C.R. 1044" above body text is not a heading
    pages = [
        "CHAPTER 300\nSection 1. x\nH.C.R. 2013 MEMORIALS AND RESOLUTIONS\nCOUNTY EXPENDITURE LIMITATIONS\n"
        "H.C.R. 2013\nA CONCURRENT RESOLUTION AMENDING TITLE 41.\nSection 1. Title 41 is amended.\n",
        "Sec. 2. More text.\nS.C.R. 1044\n3. Article VI is proposed.\nH. C. R. 2002\nA CONCURRENT RESOLUTION COMMEMORATING X.\nWhereas y.\n"
        "H.R. 1\nINTRODUCED BY HOUSE RULES COMMITTEE\nA HOUSE RESOLUTION\nRELATING TO THE LEGISLATURE.\n",
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"]) for u in units] == [
        ("300", None),
        ("300", "1"),
        ("HCR-2013", None),
        ("HCR-2013", "1"),
        ("HCR-2013", "2"),
        ("HCR-2002", None),
        ("HR-1", None),
    ]
    assert "S.C.R. 1044" in units[4]["lines"] and "H.C.R. 2013 MEMORIALS AND RESOLUTIONS" in units[1]["lines"]
    assert ing.unit_path(units[6]) == Path("hr-1/chapter.md")


def test_resolution_heading_ocr_variants():
    # a title with its spaces dropped still marks the heading; "NO. t" is 1 when the title follows, text otherwise
    pages = [
        "CHAPTER 1\nSection 1. x\nS.C.M. 1001\nACONCURRENT MEMORIALURGING THE CONGRESS TO ACT.\nWhereas.\n"
        "SENATE CONCURRENT RESOLUTION NO. t\nA CONCURRENT RESOLUTION\nON THE DEATH OF A MEMBER.\n"
        "SENATE CONCURRENT RESOLUTION NO. t\nwas read a second time.\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"]) for u in units] == [("1", None), ("1", "1"), ("SCM-1001", None), ("SCR-1", None)]
    assert units[3]["lines"][-2:] == ["SENATE CONCURRENT RESOLUTION NO. t", "was read a second time."]
    assert ing._ACT_TITLE.match("MEMORIALS AND RESOLUTIONS") is None and ing._ACT_TITLE.match("A JOINT RESOLUTION")


def test_resolutions_memorials_and_ballot_measures_are_units():
    pages = [
        "CHAPTER 160\nSection 1. x\nHOUSE CONCURRENT RESOLUTION 2001\nSection 1. Whereas.\n",
        "S.C.R. 2001\nSec. 2. Resolved.\n"  # abbreviated running head at the page top
        "SENATE MEMORIAL NO. 3\nSENATE MEMORIAL NO. 3\nSection 1. Memorial.\n"
        "(On Official Ballot Nos. 300-301)\nINITIATIVE MEASURE\nSection 1. Measure.\n",
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"]) for u in units] == [
        ("160", None),
        ("160", "1"),
        ("HCR-2001", None),
        ("HCR-2001", "1"),
        ("HCR-2001", "2"),
        ("SM-3", None),
        ("SM-3", "1"),
        ("BALLOT-300-301", None),
        ("BALLOT-300-301", "1"),
    ]
    assert "S.C.R. 2001" not in units[4]["lines"] and units[5]["lines"] == ["SENATE MEMORIAL NO. 3"]
    assert ing.unit_path(units[4]) == Path("hcr-2001/section-2.md")
    assert ing.unit_path(units[7]) == Path("ballot-300-301/chapter.md")


def test_section_number_glyph_repairs():
    units = ing.split_sections(["CHAPTER 1\nSec. 10. a\nSec. 1 L\nSec. 12. c\n§ 8,100,000\nSec. 13. d\n"], "session-laws")
    assert [u["section"] for u in units] == [None, "10", "11", "12", "13"]
    assert "§ 8,100,000" in units[3]["lines"]


def test_chapter_sequence_survives_resolutions_and_measures():
    # a chapter number quoted inside a resolution or measure is not a new run
    pages = [
        "CHAPTER 1\nSection 1. x\nSENATE CONCURRENT RESOLUTION 1009\nWhereas chapter 167:\nCHAPTER 167\nSection 1. y\n"
        "(On Official Ballot Nos. 102 and 103)\nCHAPTER 41.\nAN ACT\nBe it enacted by the People:\nSection 1. z\nCHAPTER 2\nSection 1. w\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [u["chapter"] for u in units] == ["1", "1", "SCR-1009", "SCR-1009", "BALLOT-102-103", "BALLOT-102-103", "2", "2"]
    # but a long act printed after the resolutions keeps its own number
    pages = [
        "CHAPTER 160\nSection 1. x\nHOUSE CONCURRENT RESOLUTION 10\nSection 1. y\n"
        "CHAPTI:R 64\nS.B. 1\nAN ACT\nRelating to insurance.\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. z\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u.get("chapter_inferred")) for u in units[-2:]] == [("64", True), ("64", True)]
    assert units[-2]["chapter_raw"] == "CHAPTI:R 64"


def test_a_referred_measure_s_own_chapter_under_its_ballot_line_is_no_act():
    # the 1925 volume (node 20931) p. 553: Laws 1923 ch. 75 referred to the 1924 election, printed after the 1925
    # session's chapter 84; its "CHAPTER 75" was taken for chapter 85 (one digit off), a second act of HB 28
    pages = [
        "CHAPTER 84\n(House Bill No. 1)\nAN ACT\nRELATING TO SCHOOLS.\n"
        "Be it Enacted by the Legislature of the State of Arizona:\nSection 1. x\nApproved March 25, 1925.\n",
        "LAWS OF ARIZONA 553\n\n(On Official Ballot No. 100-101)\n| CHAPTER 75\n(HOUSE BILL No. 28)\nREFERENDUM MEASURE\n"
        "AN ACT\n\nTO AMEND SECTION 1 OF SUBDIVISION 2,\n(“THE LEGISLATURE”), OF ARTICLE 4 OF THE\n\n"
        "BE IT ENACTED BY THE LEGISLATURE OF THE\nSTATE OF ARIZONA:\n\n"
        "Section 1. That Section 1 of Subdivision 2 (‘The\nLegislature’), of Article 4 of the Constitution of the\n",
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"]) for u in units] == [
        ("84", None),
        ("84", "1"),
        ("BALLOT-100-101", None),
        ("BALLOT-100-101", "1"),
    ]
    assert units[2]["lines"][1:4] == ["| CHAPTER 75", "(HOUSE BILL No. 28)", "REFERENDUM MEASURE"]
    # the next act's own number after a ballot measure still opens it
    units = ing.split_sections(
        ["CHAPTER 1\nSection 1. x\n(On Official Ballot No. 100-101)\nCHAPTER 2\n(H. B. No. 3)\nAN ACT\nSection 1. y\n"],
        "session-laws",
    )
    assert [u["chapter"] for u in units] == ["1", "1", "BALLOT-100-101", "2", "2"]


def test_chapter_repair_never_adds_a_digit():
    assert ing.repair_chapter_number("41", 3) == (None, False)  # 41 is not 4
    assert ing.repair_chapter_number("7", 16) == ("17", True)  # a dropped digit is
    assert ing.repair_chapter_number("82", 51) == ("52", True)


def test_first_chapter_hint_rejects_stray_headings_before_the_run():
    pages = ["Index of Laws 2019\nCHAPTER 139\nsee volume 1\nCHAPTER 192\nSection 1. x\nCHAPTER 193\nSection 1. y\n"]
    assert [u["chapter"] for u in ing.split_sections(pages, "session-laws", first_chapter=192)] == ["192", "192", "193", "193"]
    assert [u["chapter"] for u in ing.split_sections(pages, "session-laws")][0] == "139"
    vol = ing.classify(
        "x", "Session laws, State of Arizona, 1973, Volume 2, Thirty-First Legislature, 1st Regular Session, Chapters 136 to End"
    )
    assert ing.first_chapter_hint(vol) == 136
    assert (
        ing.first_chapter_hint(ing.classify("x", "Session laws, State of Arizona, 1912, First Legislature, Regular Session"))
        is None
    )


def test_referred_act_reprinted_with_election_results_is_not_a_chapter():
    pages = [
        "CHAPTER 321\nSection 1. x\nHOUSE CONCURRENT RESOLUTION 2032\nSection 1. y\n2018 GENERAL ELECTION RESULTS\nPROPOSITION 305\n"
        "CHAPTER 139\nSENATE BILL 1431\nAN ACT\nAMENDING SECTIONS 15-2401.\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. z\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert {u["chapter"] for u in units} == {
        "321",
        "HCR-2032",
        "PROP-305",
    }  # the reprint is the proposition's unit, not chapter 139
    assert [u["section"] for u in units if u["chapter"] == "PROP-305"] == [None, "1"]


def test_enacting_clause_joined_to_section_1_is_split():
    pages = [
        "CHAPTER 1\nAN ACT\nBe it enacted by the Legislature of the State of Arizona: 4 Section 1. Section 39-103, Arizona Revised Statutes, is amended to read:\n"
        "39-103. Size of public records\nSec. 2. Repeal\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["section"], u["lines"][0][:40]) for u in units] == [
        (None, "CHAPTER 1"),
        ("1", "Section 1. Section 39-103, Arizona Revis"),
        ("2", "Sec. 2. Repeal"),
    ]
    assert units[0]["lines"][-1].endswith("State of Arizona:")


def test_single_digit_chapter_is_not_repaired_by_substitution():
    assert ing.repair_chapter_number("2", 4) == (None, False)  # 2 is not 5
    assert ing.repair_chapter_number("S", 4) == ("5", True)  # but a confusable glyph is
    assert ing.repair_chapter_number("82", 51) == ("52", True)


def test_section_heading_glyphs_and_stray_prefixes():
    pages = [
        "CHAPTER 1\nBe it enacted:\n4 Section 1. Section 39-103, Arizona Revised Statutes, is amended to read:\n"
        "39-103. Size\n; Sec. 2. Repeal\nSec. 3. Next\nSec. 4.\nSec. S. Fifth\nSec. 6.\nSec. 7.\nSec. 8.\nSec. 9.\nSec. 1O. Tenth\nSec. ll. Eleventh\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [u["section"] for u in units] == [None, "1", "2", "3", "4", "6", "7", "8", "9", "10", "11"]  # "Sec. S." stays text
    units = ing.split_sections(["CHAPTER 2\nSection i. Findings\nSec. 2. x\n"], "session-laws")
    assert [u["section"] for u in units] == [None, "1", "2"]
    for prefix in ("_ ", "Q ", "d ", "; "):
        units = ing.split_sections(
            [
                f"CHAPTER 3\nBe it enacted:\n{prefix}Section 1. Section 36-2821, Arizona Revised Statutes, is amended to read:\n36-2821. Text\nSec. 2. y\n"
            ],
            "session-laws",
        )
        assert [u["section"] for u in units] == [None, "1", "2"], prefix
    units = ing.split_sections(
        [
            "CHAPTER 4\nSection .1. Title 15, chapter 3, Arizona Revised Statutes, is amended by adding section 15-301, to read:\n15-301. Text\nSec. 2. y\n"
        ],
        "session-laws",
    )
    assert [u["section"] for u in units] == [None, "1", "2"]


def test_quoted_article_heading_does_not_move_the_acts_sections():
    pages = [
        "CHAPTER 1\nBe it enacted:\nSection 1. Title 8, chapter 4, Arizona Revised Statutes, is amended by adding article 7, to read:\n"
        "ARTICLE 7. FOO\n8-471. Definitions\nIn this article:\nSec. 2. Section 8-651, Arizona Revised Statutes, is amended to read:\n8-651. Bar\nSec. 3. Repeal\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["article"], u["section"]) for u in units] == [(None, None), (None, "1"), (None, "2"), (None, "3")]
    # a wrapped title line, and an article line before the enacting clause, are not structural either
    pages = [
        "CHAPTER 1\nAN ACT\nTRANSFERRING TITLE 8, CHAPTER 10,\nARTICLE 7, ARIZONA REVISED STATUTES, FOR PLACEMENT\nARTICLE 3\n"
        "Be it enacted:\nSection 1. x\nSec. 2. y\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["article"], u["section"]) for u in units] == [(None, None), (None, "1"), (None, "2")]


def test_chapter_heading_with_bill_on_the_same_line():
    pat = ing.PATTERNS["session-laws"]["chapter"]
    for line in [
        "CHAPTER 98 Senate Bill 1206",
        "CHAPTER 140 HOUSE BILL 2199",
        "CHAPTER 1 (Senate Bill No. 11)",
        "CHAPTER 7 S.B. 1444",
        "CHAPTER 12 SB 1001",
    ]:
        assert pat.match(line), line
    for line in ["CHAPTER 4, ARTICLE 6, THE COUNTY SHALL", "CHAPTER 2.1", "CHAPTER 50, SECTION 1, AS AMENDED"]:
        assert not pat.match(line), line
    pages = ["CHAPTER 97\nSection 1. a\nCHAPTER 98 Senate Bill 1206\nAN ACT\nBe it enacted:\nSection 1. b\n"]
    assert [u["chapter"] for u in ing.split_sections(pages, "session-laws")] == ["97", "97", "98", "98"]


def test_inferred_chapter_prefers_the_printed_number_when_it_fits():
    # the heading was mangled past recognition but its number is legible and in sequence: use it
    pages = ["CHAPTER 97\nSection 1. a\nCHAPTI:R 99\nAN ACT\nBe it enacted:\nSection 1. b\nCHAPTER 100\nSection 1. c\n"]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u.get("chapter_inferred")) for u in units if u["section"] is None] == [
        ("97", None),
        ("99", True),
        ("100", None),
    ]


def test_wrapped_title_citation_with_stray_prefix_is_not_a_section():
    pages = [
        "CHAPTER 27\nAN ACT\nRELATING TO HOLIDAYS; AMENDING SECTION 1-301, AS AMENDED BY LAWS 1973, CHAPTER\n1, SECTION 2.\n"
        "Be it enacted by the Legislature of the State of Arizona:\nSection 1. Section 1-301, Arizona Revised Statutes, is amended to read:\n"
        "1-301. Holidays\nSec. 2. Emergency\nCHAPTER 28\nHouse Bill 2293\nSection 1. x\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"], u.get("chapter_inferred")) for u in units] == [
        ("27", None, None),
        ("27", "1", None),
        ("27", "2", None),
        ("28", None, None),
        ("28", "1", None),
    ]


def test_printed_heading_confirms_an_inferred_chapter_instead_of_being_a_repeat():
    # a bogus inference must not shift every later chapter by one
    pages = [
        "CHAPTER 5\nSection 1. a\nSec. 2. b\nAN ACT\nBe it enacted:\nSection 1. stray restart\n"
        "CHAPTER 6\nAN ACT\nBe it enacted:\nSection 1. c\nCHAPTER 7\nSection 1. d\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    chapters = [(u["chapter"], u.get("chapter_inferred")) for u in units if u["section"] is None]
    assert chapters == [("5", None), ("6", True), ("6", None), ("7", None)]


def test_arabic_subchapters_inside_a_code_act():
    pages = [
        "CHAPTER 75\nSenate Bill 1200\nAN ACT\nBe it enacted:\nSection 1. Title 14 is added:\nCHAPTER 6.\nNONPROBATE TRANSFERS\n"
        "Section 1. a\nSec. 2. b\nCHAPTER 7\nTRUST ADMINISTRATION\nSection 1. c\nCHAPTER 76\nSenate Bill 1203\nAN ACT\nSection 1. d\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u.get("subchapter"), u["section"]) for u in units] == [
        ("75", None, None),
        ("75", None, "1"),
        ("75", "6", None),
        ("75", "6", "1"),
        ("75", "6", "2"),
        ("75", "7", None),
        ("75", "7", "1"),
        ("76", None, None),
        ("76", None, "1"),
    ]
    # a genuinely dropped digit, followed by a bill line, is still repaired
    units = ing.split_sections(["CHAPTER 16\nSection 1. a\nCHAPTER 7\nHouse Bill 2001\nAN ACT\nSection 1. b\n"], "session-laws")
    assert [u["chapter"] for u in units if u["section"] is None] == ["16", "17"]


def test_several_measures_under_one_ballot_line_are_numbered():
    pages = [
        "(On Official Ballot Nos. 302-308)\nINITIATIVE MEASURE\nAN ACT\nBe it enacted by the People:\nSection 1. a\nSec. 2. b\n"
        "INITIATIVE MEASURE\nAN ACT\nBe it enacted by the People:\nSection 1. c\nSec. 2. d\nAN ACT\nBe it enacted by the People:\nSection 1. e\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [u["chapter"] for u in units if u["section"] is None] == ["BALLOT-302-308", "BALLOT-302-308-m2", "BALLOT-302-308-m3"]
    assert ing.unit_path(units[-1]) == Path("ballot-302-308-m3/section-1.md")


def test_index_pages_and_unnumbered_acts():
    pages = [
        "CHAPTER 1\nSection 1. a\nApproved by the Governor.\n",
        "HOUSE BILL NO. 162\nAN ACT\nRELATING TO DISTRICTS.\nBe it enacted:\nSection 1. b\nSec. 2. c\n",
        "640 LAWS OF ARIZONA\nChapter Page\nSec. 1. Short title 24 42\nSec. 2. Definitions 24 43\n",
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"]) for u in units] == [
        ("1", None),
        ("1", "1"),
        ("HB-162", None),
        ("HB-162", "1"),
        ("HB-162", "2"),
    ]
    assert ing.unit_path(units[2]) == Path("hb-162/chapter.md")
    # the bill line under a chapter heading is not a new unit
    units = ing.split_sections(["CHAPTER 2\nHOUSE BILL NO. 7\nAN ACT\nSection 1. x\n"], "session-laws")
    assert [(u["chapter"], u["section"]) for u in units] == [("2", None), ("2", "1")]


def test_chapters_printed_out_of_order_are_accepted_once():
    pages = [
        "CHAPTER 40\nAN ACT\nSection 1. a\nCHAPTER 44\nAN ACT\nSection 1. b\nCHAPTER 42\nAN ACT\nSection 1. c\n"
        "CHAPTER 43\nAN ACT\nSection 1. d\nCHAPTER 45\nAN ACT\nSection 1. e\nCHAPTER 42\nSection 1. repeat\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [u["chapter"] for u in units if u["section"] is None] == ["40", "44", "42", "43", "45"]


def test_heading_merged_into_previous_line_is_split_off():
    pages = [
        "CHAPTER 71\nBe it enacted:\nSection 1. Section 28-425, Arizona Revised Statutes, is amended to read:\n28-425. Licenses\n"
        "A license has been issued or for good cause has been refused. Sec. 2. Repeal\nSection 28-426, Arizona Revised Statutes, is repealed. 1 4 Sec. 3. Title 28 is amended by adding section 28-427:\n28-427. x\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [u["section"] for u in units] == [None, "1", "2", "3"]
    assert units[1]["lines"][-1].endswith("has been refused.")
    pages = [
        "CHAPTER 2\nSection 1. x\nFOR THE PURPOSES OF THIS SECTION. , Sec. 2. Section 32-2186, Arizona Revised Statutes, is amended to read:\n"
        "32-2186. y\nhealth care services. See. 3. Section 32-1801, Arizona Revised Statutes, is amended to read:\n32-1801. z\n"
    ]
    assert [u["section"] for u in ing.split_sections(pages, "session-laws")] == [None, "1", "2", "3"]
    # a cross-reference mid-sentence is left alone
    units = ing.split_sections(["CHAPTER 1\nSection 1. x\nAs used in Sec. 5 of this act, the term applies.\n"], "session-laws")
    assert len(units) == 2
    # 2007 vol. 2, Prop 201: after a closing quote, and joined by an underscore
    pages = [
        "PROPOSITION 201\nBe it enacted by the People of the State of Arizona:_Section 1. Title This measure shall be known\n"
        'as the "Smoke-Free Arizona Act." Section 2. Findings WHEREAS, x\nSection 3. Sections 36-601.01 AND 36-601.02 '
        "Arizona Revised Statutes are repealed._Section 4. Title 36 is amended by adding a new 36-601.01 to read:_36-601.01 y\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [u["section"] for u in units if u["section"]] == ["1", "2", "3", "4"]
    pages = [
        "PROPOSITION 203\nBe it enacted by the People of the State of Arizona:_Section 1. a\nSection 6. b as\n"
        "prescribed by statute_Section 7. Severability c\nElection Results\n_ PROPOSITION 204\nOFFICIAL TITLE\n"
        "AN INITIATIVE MEASURE\nBe it enacted by the People of the State of Arizona:_Sec. 1. Title d\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"]) for u in units if u["section"]] == [
        ("PROP-203", "1"),
        ("PROP-203", "6"),
        ("PROP-203", "7"),
        ("PROP-204", "1"),
    ]


def test_section_number_with_one_confusable_digit_is_repaired():
    pages = [
        "CHAPTER 130\nSection 1. a\nSec. 2. b\nSec. 8. Section 41-794, Arizona Revised Statutes, is amended to read:\n41-794. x\nSee. 4. c\nSec. 5. d\n"
    ]
    assert [u["section"] for u in ing.split_sections(pages, "session-laws")] == [None, "1", "2", "3", "4", "5"]
    # a genuine jump that is not a confusable substitution still parks the heading
    pages = ["CHAPTER 1\nSection 1. a\nSec. 2. b\nSec. 9. c\nSec. 4. d\n"]
    assert [u["section"] for u in ing.split_sections(pages, "session-laws")] == [None, "1", "2", "4"]


def test_misread_digit_of_a_seen_chapter_is_still_repaired_when_an_act_follows():
    pages = [
        "CHAPTER 36\nAN ACT\nSection 1. a\n"
        + "".join(f"CHAPTER {n}\nAN ACT\nSection 1. x\n" for n in range(37, 56))
        + "CHAPTER 36\nAN ACT\nSection 1. b\nCHAPTER 57\nAN ACT\nSection 1. c\n"
    ]
    chapters = [u["chapter"] for u in ing.split_sections(pages, "session-laws") if u["section"] is None]
    assert chapters[-2:] == ["56", "57"]  # "36" where 56 is due is an OCR 5->3, not a repeat
    # the same number without an act following is a running head and is dropped
    units = ing.split_sections(
        ["CHAPTER 5\nAN ACT\nSection 1. a\nCHAPTER 5\nSec. 2. b\nCHAPTER 6\nAN ACT\nSection 1. c\n"], "session-laws"
    )
    assert [u["chapter"] for u in units if u["section"] is None] == ["5", "6"]


def test_caps_section_in_a_wrapped_title_is_not_the_acts_section():
    pages = [
        "CHAPTER 20\nAN ACT\nAMENDING SECTION 15-1015, ARIZONA REVISED STATUTES, AS AMENDED BY LAWS 1976, CHAPTER 158,\nSECTION 2. CORRECTING DEFECTS.\n"
        "Be it enacted by the Legislature of the State of Arizona:\nSection 1. Purpose\nThis act corrects.\nSec. 2. Section 15-1015, Arizona Revised Statutes, is amended to read:\n15-1015. x\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"]) for u in units] == [("20", None), ("20", "1"), ("20", "2")]
    # a comma before a mixed-case heading still splits, a comma before a caps SECTION does not
    pages = [
        "CHAPTER 1\nBe it enacted:\nSection 1. x\nFOR THE PURPOSES OF THIS SECTION, Sec. 2. y\nLAWS 1976, CHAPTER 158, SECTION 3. z\n"
    ]
    assert [u["section"] for u in ing.split_sections(pages, "session-laws")] == [None, "1", "2"]


def test_propositions_reprinted_with_election_results_are_units():
    pages = [
        "HOUSE CONCURRENT RESOLUTION 2002\nSection 1. a\n2002 GENERAL ELECTION RESULTS\nPROPOSITION 201\nOFFICIAL TITLE\nAN INITIATIVE MEASURE\n"
        "AMENDING SECTIONS 5-101 AND 5-110, ARIZONA REVISED STATUTES.\nBe it enacted by the People of the State of Arizona:\nSection 1. b\nSec. 2. c\n"
        "PROPOSITION 202\nOFFICIAL TITLE\nSection 1. d\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"]) for u in units] == [
        ("HCR-2002", None),
        ("HCR-2002", "1"),
        ("PROP-201", None),
        ("PROP-201", "1"),
        ("PROP-201", "2"),
        ("PROP-202", None),
        ("PROP-202", "1"),
    ]
    assert ing.unit_path(units[3]) == Path("prop-201/section-1.md")


def test_early_ballot_measures_headed_initiative_or_referendum():
    pages = [
        "SENATE CONCURRENT RESOLUTION NO. 3\nSection 1. a\n8 REFERENDUM\nREFERENDUM\nHOUSE BILL NO. 44\n(Chapter 16, Laws of 1912.)\nAN ACT\n"
        "Regulating trains.\nBe it enacted:\nSection 1. b\nSec. 2. c\nINITIATIVE MEASURE\nAN ACT\nDefining blacklisting.\nSection 1. d\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"]) for u in units] == [
        ("SCR-3", None),
        ("SCR-3", "1"),
        ("MEASURE-1", None),
        ("MEASURE-1", "1"),
        ("MEASURE-1", "2"),
        ("MEASURE-2", None),
        ("MEASURE-2", "1"),
    ]
    assert ing.unit_path(units[3]) == Path("measure-1/section-1.md")
    units = ing.split_sections(
        [
            "HOUSE CONCURRENT RESOLUTION NO. 5\nSection 1. a\nINITIATIVE PETITION\nPROPOSED BY INITIATIVE PETITION\nAN ACT\nSection 1. b\n"
        ],
        "session-laws",
    )
    assert [u["chapter"] for u in units] == ["HCR-5", "HCR-5", "MEASURE-1", "MEASURE-1"]
    # a running head "REFERENDUM" with no act following is text
    units = ing.split_sections(["CHAPTER 1\nSection 1. a\nREFERENDUM\nmore text of section 1\nSec. 2. b\n"], "session-laws")
    assert [u["chapter"] for u in units] == ["1", "1", "1"]


def test_roman_looking_ones_are_the_expected_arabic_number():
    pages = ["CHAPTER 110.\nSection 1. a\nCHAPTER III.\nAN ACT\nSection 1. b\nCHAPTER 112.\nSection 1. c\n"]
    assert [u["chapter"] for u in ing.split_sections(pages, "session-laws") if u["section"] is None] == ["110", "111", "112"]
    # a genuine roman sub-chapter inside an act is untouched
    pages = ["CHAPTER 36\nSection 1. a\nCHAPTER III.\nSection 1. b\n"]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u.get("subchapter")) for u in units if u["section"] is None] == [("36", None), ("36", "III")]


def test_a_codes_roman_chapters_stay_inside_the_act_even_where_one_continues_the_numbering():
    # 1927 4th special session, p. 36: chapter 2 re-enacts a code whose CHAPTER I. to VII. include III., which 3 would
    # be due after chapter 2; the session's chapter 3 follows on p. 169
    pages = [
        "CHAPTER 2.\nAN ACT\nSection 1. a\nCHAPTER I.\nSec. 1. b\nCHAPTER II.\nSec. 1. c\nCHAPTER III.\nSec. 1. d\n"
        "CHAPTER IV.\nSec. 1. e\n",
        "CHAPTER 3.\n(House Bill No. 3)\nAN ACT\nSection 1. f\n",
    ]
    units = ing.split_sections(pages, "session-laws", first_chapter=2)
    assert [(u["chapter"], u.get("subchapter")) for u in units if u["section"] is None] == [
        ("2", None),
        ("2", "I"),
        ("2", "II"),
        ("2", "III"),
        ("2", "IV"),
        ("3", None),
    ]


def test_stray_digit_section_heading_is_confirmed_by_the_next_heading():
    # 1925 p. 607: "Section 38." where 3 is due, then "Section 4."; the parked heading is taken as 3
    units = ing.split_sections(["CHAPTER 1\nSection 1. a\nSec. 2. b\nSection 38. c\nSec. 4. d\n"], "session-laws")
    assert [(u["section"], u["lines"][0]) for u in units[1:]] == [
        ("1", "Section 1. a"),
        ("2", "Sec. 2. b"),
        ("3", "Section 3. c"),
        ("4", "Sec. 4. d"),
    ]
    assert units[3]["section_raw"] == "38" and "section_raw" not in units[2]
    # the one-confusable-digit repair writes the number into the heading the same way
    units = ing.split_sections(["CHAPTER 1\nSection 1. a\nSec. 2. b\nSec. 8. c\nSec. 4. d\n"], "session-laws")
    assert [(u["section"], u["lines"][0], u.get("section_raw")) for u in units[3:]] == [
        ("3", "Sec. 3. c", "8"),
        ("4", "Sec. 4. d", None),
    ]
    # without the confirming heading it stays in the section, as before
    units = ing.split_sections(["CHAPTER 1\nSection 1. a\nSec. 2. b\nSection 38. c\nSec. 9. d\n"], "session-laws")
    assert [u["section"] for u in units] == [None, "1", "2"]
    assert (
        ing._extra_digit("38", "3")
        and ing._extra_digit("12", "2")
        and not ing._extra_digit("4", "3")
        and not ing._extra_digit("48", "3")
    )


def test_catalogue_fix_moves_the_1953_book_to_the_twenty_first_legislature():
    titles = {
        "252936": "Session laws, State of Arizona, 1953, Twentieth Legislature, 1st Regular Session",
        "252932": "Session laws, State of Arizona, 1950-1951, Nineteenth Legislature, 1st and 2nd Special Sessions and Twentieth Legislature, 1st Regular Session",
    }
    vols = ing.classify_all(titles)
    assert vols["252936"].session_slug == "21st-legislature-1st-regular-session" and vols["252936"].legislature == 21
    assert vols["252932"].session_slug == "19th-legislature-1st-and-2nd-special-sessions"  # untouched


def test_chapter_heading_with_no_and_comma():
    units = ing.split_sections(
        ["CHAPTER NO. 9\n(SENATE BILL NO. 3)\nSection 1. a\nCHAPTER NO, 10\n(SENATE BILL NO. 25)\nSection 1. b\n"], "session-laws"
    )
    assert [u["chapter"] for u in units] == ["9", "9", "10", "10"]  # 1933 p. 19


def test_quoted_chapter_line_inside_a_section_is_not_a_heading():
    # a citation wrapped onto a "CHAPTER n." line (2001 vol. 1 p. 74: 17 one digit off from 11), a quoted
    # statute line (2016 vol. 1 p. 84: 3 is exactly the next chapter) and the heading of a code chapter the
    # act adds (2008 vol. 1 p. 152: 41 for 31) all stay in the section; the real heading follows a bill line
    pages = [
        "CHAPTER 10\nS.B. 1001\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\n"
        "Section 1. Section 32-3201, Arizona Revised Statutes, is amended to read:\n32-3201. Definitions\n"
        "REGULATED PURSUANT TO TITLE 32, CHAPTER 7 OR 41, TITLE 36, CHAPTER 6, ARTICLE 7 OR TITLE 36,\nCHAPTER 17.\n"
        "Sec. 2. Section 32-3202, Arizona Revised Statutes, is amended to read:\n32-3202. Fees\n"
        "B. MONIES IN THE FUND ARE EXEMPT FROM TITLE 35,\nCHAPTER 11. C. ABANDONED MONIES SHALL REVERT TO THE FUND.\n"
        "Sec. 3. Title 10, Arizona Revised Statutes, is amended by adding chapter 41, to read:\n"
        "CHAPTER 41\nMANAGEMENT OF CHARITABLE FUNDS\nARTICLE 1. GENERAL PROVISIONS\n10-11801. Definitions\n"
        "CHAPTER 11\nH.B. 2001\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. x\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"]) for u in units] == [
        ("10", None),
        ("10", "1"),
        ("10", "2"),
        ("10", "3"),
        ("11", None),
        ("11", "1"),
    ]
    assert all("chapter_inferred" not in u for u in units)
    # but a heading whose number needed repair and whose "AN ACT" the OCR mangled is still an act when
    # a bill line or the enacting clause follows (1933 p. 104: "CHAPTER 22" for 52, "(H. B. 150)", "iN ACT")
    pages = [
        "CHAPTER 51\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. a\nSec. 2. b\n"
        "CHAPTER 22\n(H. B. 150)\niN ACT\nRelating to juvenile and child welfare.\n"
        "Be it enacted by the Legislature of the State of Arizona:\nsection 1. Sec. 1941, Revised Code of 1928, is hereby amended\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u.get("chapter_raw")) for u in units if u["section"] is None] == [("51", None), ("52", "22")]
    pages[0] = pages[0].replace("(H. B. 150)\n", "")  # no bill line either: the enacting clause alone carries it
    units = ing.split_sections(pages, "session-laws")
    assert [u["chapter"] for u in units if u["section"] is None] == ["51", "52"]


def test_rescanned_page_is_dropped_not_made_a_new_chapter():
    page = (
        "CHAPTER 170\nS.B. 1031\nAN ACT AMENDING SECTIONS 20-167 AND 20-401, ARIZONA REVISED STATUTES.\n"
        "Be it enacted by the Legislature of the State of Arizona:\n"
        "Section 1. Section 20-167, Arizona Revised Statutes, is amended to read:\n20-167. Fees\n"
        "A. The director shall collect in advance the following fees, which, subsequent to issuance of a receipt "
        "evidencing any payment, shall not be refunded by the director: original charter documents, articles of "
        "incorporation, bylaws, or record of organization of insurers, or certified copies thereof, required to be "
        "filed with the director and not also subject to filing in the office of the corporation commission.\n"
    )
    rescan = page.replace("shall collect", "shali collect").replace("corporation commission", "corporatlon commlssion")
    tail = "Sec. 2. Section 20-401, Arizona Revised Statutes, is amended to read:\n20-401. Scope\nCHAPTER 171\nS.B. 1032\nAN ACT\nSection 1. y\n"
    dropped: list[int] = []
    units = ing.split_sections([page, rescan, tail], "session-laws", dropped=dropped)
    assert dropped == [2]
    assert [(u["chapter"], u["section"], u.get("chapter_inferred")) for u in units] == [
        ("170", None, None),
        ("170", "1", None),
        ("170", "2", None),
        ("171", None, None),
        ("171", "1", None),
    ]
    # a rescan too garbled to match still does not start a chapter: the heading is the current chapter's own
    garbled = (
        "CHAPTER 170\nS. B. 1031\nAN ACT AMENDlNG SECTlONS 20-167.\n"
        "Be it enacted by the Legislature of the State of Arizona:\nSection 1. Sectlon 20-167 ls amended.\n"
    )
    units = ing.split_sections([page, garbled, tail], "session-laws")
    assert [u["chapter"] for u in units] == ["170", "170", "170", "171", "171"]
    assert not ing.duplicate_page("short", "short")  # short pages are never compared


def test_section_sign_with_comma_is_a_citation_fragment():
    pages = [
        "CHAPTER 1\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\n"
        "Section 1. Section 43-1001, Arizona Revised Statutes, is amended to read:\n43-1001. Trusts\n"
        "as provided in Laws 1978, chapter 213,\n§ 4, Every trust the Arizona taxable income of which exceeds\n"
        "Sec. 2. Repeal\n§ 3. Effective date\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [u["section"] for u in units] == [None, "1", "2", "3"]


def test_second_session_in_one_volume_keeps_its_printed_numbers():
    # 1944: the 1st special session's chapters 1-6, then "CHAPTER 1" of the 2nd special session with an
    # act behind it. The run restarts and keeps the printed numbers instead of inventing 7, 8, ...
    pages = [
        "CHAPTER 1\n(House Bill 1)\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. a\nSec. 2. b\n"
        "CHAPTER 2\n(House Bill 2)\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. c\n",
        "ACTS\nSecond Special Session of the Sixteenth Legislature of the State of Arizona\n",
        "CHAPTER 1\n(House Bill 9)\nAN ACT\nMaking an appropriation.\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. d\n"
        "CHAPTER 2\n(House Bill 10)\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. e\nSec. 2. f\n",
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"], u.get("run")) for u in units] == [
        ("1", None, None),
        ("1", "1", None),
        ("1", "2", None),
        ("2", None, None),
        ("2", "1", None),
        ("1", None, 2),
        ("1", "1", 2),
        ("2", None, 2),
        ("2", "1", 2),
        ("2", "2", 2),
    ]
    assert not any(u.get("chapter_inferred") for u in units)
    # a bare running head "CHAPTER 1" with no act behind it is still a cross-reference, not a new session
    units = ing.split_sections([pages[0] + "CHAPTER 1\nSec. 2. g\n"], "session-laws")
    assert [u["chapter"] for u in units] == ["1", "1", "1", "2", "2", "2"]
    vol = ing.classify(
        "1", "Session laws, State of Arizona, 1944, Acts of the Sixteenth Legislature, 1st and 2nd Special Sessions"
    )
    assert (vol.session_slug, vol.legislature) == ("16th-legislature-1st-and-2nd-special-sessions", 16)
    front = [
        "First and Second Special Sessions\nFirst Special Session Convened February 15, 1944\n"
        "Second Special Session Convened February 25, 1944\n"
    ]
    units = ing.split_sections(front + pages, "session-laws")
    dirs = ing.session_dirs_for_runs(vol, front + pages, units, Path("out"))
    assert dirs == {
        1: (Path("out/1944/16th-legislature-1st-special-session/session-laws"), "16th-legislature-1st-special-session"),
        2: (Path("out/1944/16th-legislature-2nd-special-session/session-laws"), "16th-legislature-2nd-special-session"),
    }
    # a single-session title keeps run 1 at home; a second run whose pages name no session is marked by run
    vol = ing.classify("2", "Session laws, State of Arizona, 1933, Eleventh Legislature, 1st Regular Session")
    quiet = [pages[0], "ORDER OF ACTS\n", pages[2]]
    units = ing.split_sections(quiet, "session-laws")
    dirs = ing.session_dirs_for_runs(vol, quiet, units, Path("out"))
    assert dirs[1] == (Path("out/1933/11th-legislature-1st-regular-session/session-laws"), None)
    # a volume in which nothing was recognised (1958 1st special session) still has a home for run 1
    assert ing.session_dirs_for_runs(vol, ["blank\n"], [], Path("out")) == {
        1: (Path("out/1933/11th-legislature-1st-regular-session/session-laws"), None)
    }
    assert dirs[2][1] == "11th-legislature-1st-regular-session-run-2"
    assert (
        ing.run_session_slug(vol, ["ORDER OF ACTS\nFIRST SPECIAL SESSION OF THE\nELEVENTH LEGISLATURE\n"], 1, 1)
        == "11th-legislature-1st-special-session"
    )
    assert ing.run_session_slug(vol, ["an act passed at the First Special Session of the legislature\n"], 1, 1) is None
    assert ing.run_session_slug(vol, ["penses of the first special session of the legislature\n"], 1, 1) is None  # running text
    # 1933: "First Special Session" is the running head of every page of the first special session; the
    # 2nd special session's single act starts under its own head on the page where its "CHAPTER 1" sits
    act = "CHAPTER 1\n(House Bill 1)\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. a\n"
    heads = [
        "First Special Session\n" + act,
        "First Special Session\nSec. 2. b\n",
        "First Special Session\n" + act.replace("CHAPTER 1", "CHAPTER 2"),
        "Second Special Session\n" + act,
    ]
    units = ing.split_sections(heads, "session-laws")
    assert [(u["chapter"], u.get("run")) for u in units if u["section"] is None] == [("1", None), ("2", None), ("1", 2)]
    assert "First Special Session" in ing.running_heads(heads) and "Second Special Session" not in ing.running_heads(heads)
    dirs = ing.session_dirs_for_runs(vol, heads, units, Path("out"))
    assert dirs[2][1] == "11th-legislature-2nd-special-session"
    # 1944 vol. 2 p. 57: the second session's first act is titled "...EXPENSES OF THE SECOND SPECIAL SESSION ...
    # FIRST SPECIAL SESSION OF THE SIXTEENTH..." below its "CHAPTER 1"; only the title page before it votes
    vol = ing.classify(
        "4", "Session laws, State of Arizona, 1944, Acts of the Sixteenth Legislature, 1st and 2nd Special Sessions"
    )
    first = [
        "CHAPTER 1\n(House Bill 1)\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. a\n"
        "CHAPTER 2\n(House Bill 2)\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. b\n",
        "SECOND SPECIAL SESSION OF THE SIXTEENTH\nLEGISLATURE\n",
        "CHAPTER 1\n(House Bill 9)\nAN ACT\nMAKING AN APPROPRIATION FOR THE EXPENSES OF\nTHE SECOND SPECIAL SESSION OF THE SIX-\n"
        "TEENTH LEGISLATURE AND REAPPROPRIATING THE BALANCE OF THE\nFIRST SPECIAL SESSION OF THE SIXTEENTH\nLEGISLATURE.\n"
        "Be it enacted by the Legislature of the State of Arizona:\nSection 1. c\n",
    ]
    units = ing.split_sections(first, "session-laws")
    assert ing.session_dirs_for_runs(vol, first, units, Path("out"))[2][1] == "16th-legislature-2nd-special-session"
    # 1950-1951: one book for the 19th legislature's special sessions and the 20th's regular session; its
    # pages name the 20th legislature's first regular session, which takes the title's later year
    vol = ing.classify(
        "3",
        "Session laws, State of Arizona, 1950-1951, Nineteenth Legislature, 1st and 2nd Special Sessions"
        " and Twentieth Legislature, 1st Regular Session",
    )
    assert (vol.year, vol.year_end, vol.legislature, vol.legislatures) == (1950, 1951, 19, [19, 20])
    front = [
        "1951 SESSION LAWS\nTwentieth Legislature\nFIRST REGULAR SESSION\nSPECIAL SESSIONS\nNINETEENTH LEGISLATURE\n",
        "FIRST REGULAR SESSION\nTwentieth Legislature\nRegular Session Convened January 8, 1951\n",
    ]
    units = ing.split_sections(front + [pages[0]], "session-laws")
    dirs = ing.session_dirs_for_runs(vol, front + [pages[0]], units, Path("out"))
    assert dirs == {
        1: (Path("out/1951/20th-legislature-1st-regular-session/session-laws"), "20th-legislature-1st-regular-session")
    }


def test_roman_chapters_inside_a_code_act_are_demoted_when_the_arabic_heading_repeats():
    # 1927: chapter 2 is a code with its own "CHAPTER III", "CHAPTER IV"; they fit the sequence and were
    # taken for chapters 3 and 4 until the printed "CHAPTER 3." with a bill behind it arrives
    pages = [
        "CHAPTER 1.\n(House Bill No. 1)\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. a\n"
        "CHAPTER 2.\n(House Bill No. 2)\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. The code.\n"
        "CHAPTER III\nSec. 2. x\nSec. 3. y\nCHAPTER IV\nSec. 4. z\n"
        "CHAPTER 3.\n(House Bill No. 3)\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. w\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u.get("subchapter"), u["section"]) for u in units] == [
        ("1", None, None),
        ("1", None, "1"),
        ("2", None, None),
        ("2", None, "1"),
        ("2", "III", None),
        ("2", "III", "2"),
        ("2", "III", "3"),
        ("2", "IV", None),
        ("2", "IV", "4"),
        ("3", None, None),
        ("3", None, "1"),
    ]
    assert not any("chapter_raw" in u for u in units)


def test_ocr_cache_model_handling(tmp_path):
    from azlex_tools.ocr import ocr

    cache = tmp_path / "20999"
    for n, conf in ((1, 97.0), (2, 88.5), (3, None)):
        ocr.write_cache(
            cache, n, f"fast text {n}", {"engine": "tesseract 5.3.4", "lang": "eng", "dpi": 300, "psm": 3, "confidence": conf}
        )
    assert ocr.model_label(None) == "fast" and ocr.model_label(tmp_path / "custom") == "custom"
    (tmp_path / "custom").mkdir()
    (tmp_path / "custom" / "MODEL").write_text("best\n")
    assert ocr.model_label(tmp_path / "custom") == "best"
    assert ocr.low_confidence_pages(cache, 3, 93.0, "best") == [2, 3]
    # a better reading replaces the page, keeps the previous one, and stores the word TSV
    ocr.write_cache(
        cache,
        2,
        "best text 2",
        {"engine": "tesseract 5.3.4", "lang": "eng", "dpi": 300, "psm": 3, "confidence": 95.0, "model": "best"},
        tsv="level\tconf\ttext\n5\t95\tbest\n",
    )
    got = ocr.read_cached(cache, 2)
    assert got is not None
    text, meta = got
    assert text == "best text 2" and meta["model"] == "best"
    assert (cache / "p0002.prev.txt").read_text() == "fast text 2" and (cache / "p0002.tsv.gz").exists()
    assert ocr.low_confidence_pages(cache, 3, 93.0, "best") == [3]
    assert ocr.describe(meta) == "tesseract 5.3.4 (eng best, 300 dpi, psm 3)"
    assert (
        ocr.describe({"engine": "tesseract 5.3.4", "lang": "eng", "dpi": 300, "psm": 3})
        == "tesseract 5.3.4 (eng fast, 300 dpi, psm 3)"
    )


def test_garbled_section_keyword_and_punctuation_still_recover_the_heading():
    # real OCR lines: keyword misreads (Soe, Sce), a leading quote mark, a page number before the
    # keyword, a hyphen or colon for the period; each fits the sequence, so each starts a section
    lead = "CHAPTER 1\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. Section 38-746, Arizona Revised Statutes, is amended to read:\n38-746. Text\n"
    for line in (
        "Soe 2. Section 13-2314.03, Arizona Revised Statutes, is amended to read:",
        "Sce. 2. Section 18-305, Arizona Revised Statutes, is amended to read:",
        "Sec- 2. Section 44-1991, Arizona Revised Statutes, is amended to read:",
        "Sec. 2- Section 28-4834, Arizona Revised Statutes, is amended to read:",
        "Sec.-2. Section 32-1160, Arizona Revised Statutes, is amended to read:",
        "Sec: 2. Section 48-805, Arizona Revised Statutes, is amended to",
        "Sec. 2: Section 3-302, Arizona Revised Statutes, is amended to read:",
        "Sec. 2.: Section 28-1872, Arizona Revised Statutes, as added by Laws 1995, chapter 132,",
        "‘Sec. 2. Section 38-747, Arizona Revised Statutes, is amended to read:",
        "“Sec. 2. Section 49-486, Arizona Revised Statutes, is amended to read:",
        "217 Sec. 2. Section 28-6353, Arizona Revised Statutes, as amended by Laws 2003, chapter",
        "-Sec. 2. Section 36-1881, Arizona Revised Statutes, is amended to read:",
        "‘Sec. 2. Sec. 32-1103, Arizona Revised Statutes, is amended to read:",
    ):
        units = ing.split_sections([lead + line + "\n2-100. Text of the statute.\nSec. 3. Next\n"], "session-laws")
        assert [u["section"] for u in units] == [None, "1", "2", "3"], line
    # a wrapped citation or an out-of-sequence number stays text
    units = ing.split_sections(
        [lead + "as provided in Laws 1978,\nSee 9 Section 43-1001 of this act\nSoe 40. Section 3\nSec. 2. Next\n"], "session-laws"
    )
    assert [u["section"] for u in units] == [None, "1", "2"]


def test_glued_quote_heading_must_be_the_next_number_due():
    # 1997 vol. 3, proposition 200, p. 841: the quoted statute's own "Sec. 2." (quote glued to the keyword)
    # inside an act that is already past section 2 stays text; the same mark on section 3 is a heading
    lead = (
        "CHAPTER 1\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. Findings\n"
        "Section 2. Title 5, chapter 6, Arizona Revised Statutes, is amended by adding section 5-601.01 as follows:\n5-601.01. Text\n"
    )
    units = ing.split_sections(
        [lead + "‘Sec. 2. Section 5-522, Arizona Revised Statutes, is amended to read:\n5-522. Text\n"], "session-laws"
    )
    assert [u["section"] for u in units] == [None, "1", "2"]
    units = ing.split_sections(
        [lead + "‘Sec. 3. Section 5-522, Arizona Revised Statutes, is amended to read:\n5-522. Text\n"], "session-laws"
    )
    assert [u["section"] for u in units] == [None, "1", "2", "3"]


def test_quoted_statute_text_and_land_descriptions_are_not_headings():
    def sections(*pages):
        return [(u["chapter"], u["section"]) for u in ing.split_sections(list(pages), "session-laws")]

    # 1915 1st special, ch. 3 p. 71: quoted statute text "Section 7: “The appropriations ..." is not a heading
    act = (
        "CHAPTER 3\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. Text.\nSection 2. Text.\n"
        "Section 3. Chapter VII is amended to read:\n"
    )
    assert sections(act + "Section 7: “The appropriations for the Pioneers’\nHome are made.”\nSection 4. Next.\n") == [
        ("3", None),
        ("3", "1"),
        ("3", "2"),
        ("3", "3"),
        ("3", "4"),
    ]
    # 1925 HJR-1: the Congress's proposed amendment, quoted, before any enacting clause
    assert sections(
        "HOUSE JOINT RESOLUTION 1\nA JOINT RESOLUTION proposing an amendment\n“SECTION 1. The Congress shall have\n"
        "“SECTION 2. The power of the several\n"
    ) == [("HJR-1", None)]
    # 1918 3rd 1st special, ch. 13 p. 73: a quoted "ARTICLE" and its “Section 1. under a finished act
    quoted = (
        "CHAPTER 13\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. Text.\nSection 2. Text.\n"
        "ARTICLE .............\n\n“Section 1. After one year from the ratification\nof this Article.\nSection 2. The Congress.\n"
    )
    assert [s for _, s in sections(quoted) if s] == ["1", "2"]
    # 1953 21st, ch. 42 p. 136-137: township and range land descriptions begin lines with "Sec. N, T 14 S"
    act = "CHAPTER 42\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. Text.\nSection 2. Boundaries.\n"
    assert sections(
        act + "of Sec. 3, T 14 S, R 11 E and sections 34, 27, 22, 15, 10\nSec. 4, T 14 S, R 13 E; thence southwardly\n"
        "Sec. 3. REPLACEMENT WELLS. A permit shall be granted.\n"
    ) == [("42", None), ("42", "1"), ("42", "2"), ("42", "3")]


def test_amending_heading_with_comma_and_lowercase_or_garbled_keyword():
    def sections(*pages):
        return [s for _, s in [(u["chapter"], u["section"]) for u in ing.split_sections(list(pages), "session-laws")] if s]

    head = "CHAPTER 9\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\n"
    body = "Section 1. Text.\nSec. 2. Text.\nSec. 3. Repeal\nSection 28-1514, Arizona Revised Statutes, is repealed.\n"
    # 1985 ch. 94 p. 211, 1986 ch. 10 p. 89, 1988 ch. 255 p. 944: comma for the period, a citation word after it
    assert sections(
        head
        + body
        + "Sec. 4, Title 28, chapter 9, article 1, Arizona Revised Statutes,\nis amended by adding a new section 28-1514, to read:\n"
    ) == ["1", "2", "3", "4"]
    assert sections(
        head
        + body
        + "ec. 4, Title 28, chapter 9, article 1, Arizona Revised Statutes,\nis amended by adding a new section 28-1514, to read:\n"
    ) == ["1", "2", "3", "4"]
    # 1970 ch. 151 p. 648: a quote mark glued on, but it is the number due
    assert sections(
        head
        + body
        + "‘Sec. 4, Title 16, chapter 3, article 1, sections 16-301 to 16-305,\ninclusive, Arizona Revised Statutes, are amended to read:\n"
    ) == ["1", "2", "3", "4"]
    # 1976 ch. 162 p. 758: sections 4-5 are missing, within the gap limit
    assert sections(head + body + "Sec. 6, Section 20-864, Arizona Revised Statutes, is amended to\nread:\n") == [
        "1",
        "2",
        "3",
        "6",
    ]
    # negatives: a wrapped citation, a number not due, a quoted statute
    assert sections(head + body + "Sec. 3, Title 28, chapter 9, article 1, Arizona Revised Statutes,\nis amended\n") == [
        "1",
        "2",
        "3",
    ]
    assert sections(head + body + "Sec. 9, Title 28, chapter 9, article 1, Arizona Revised Statutes,\nis amended\n") == [
        "1",
        "2",
        "3",
    ]
    assert sections(head + body + "Sec. 4, Chapter 49, S. L. 1921, applies\n") == ["1", "2", "3"]
    assert sections(head + body + "Sec. 4, Laws 1921, applies\n") == ["1", "2", "3"]
    # 1987 ch. 324 p. 1140, 1988 ch. 202 p. 728, 1985 ch. 277 p. 881 and ch. 284 p. 898: first section, garbled keyword
    for first in (
        "section 1. Section 8-230.02, Arizona Revised Statutes, is amended",
        ". section 1. Section 11-952.01, Arizona Revised Statutes, is amended",
        "t Sect ion 1. Section 23-619.01, Arizona Revised Statutes, is amended",
        "Section-t. Section 32-1171, Arizona Revised Statutes, is amended",
    ):
        assert sections(head + first + " to\nread:\n") == ["1"], first
    # running text and later numbers stay text
    assert sections(head + "Section 1. Text.\npursuant to section 1. Section 8-230 of this act\n") == ["1"]
    assert sections(head + "Section 1. Text.\nsection 1. Section 8-230.02, Arizona Revised Statutes, is amended\n") == ["1"]
    assert sections(head + "Section 1. Text.\nSection 2. Text.\nsection 5, Title 12, chapter 3, Arizona Revised Statutes,\n") == [
        "1",
        "2",
    ]
    assert sections(head + "Section 1. Text.\nsubsection A, section 2, Title 12, chapter 3\n") == ["1"]


def test_back_matter_joins_no_unit_and_vetoed_bills_are_marked():
    """Laws 1939 and 2017, abridged: the vetoed bills follow the governor's letter, then a resolution; the index
    and the veto letters at the back of a modern volume join no unit."""
    from azlex_tools.ocr.azmemory_ingest import split_sections

    pages = [
        "CHAPTER 1\n(House Bill No. 2)\nAN ACT\nRELATING TO ROADS.\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. Roads.\nSec. 2. Effective.\n",
        "BILLS VETOED\nBY THE\nGOVERNOR\n",
        "EXECUTIVE OFFICE\nDear Mr. Moore:\nI hand you herewith my veto of House Bill No. 1, a referendum on health.\n",
        "HOUSE BILL NO. 1\nAN ACT\nRELATING TO PUBLIC HEALTH.\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. Board.\nSec. 2. Duties.\n",
        "Senate Bill 39\nAN ACT\nRELATING TO TAXATION.\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. Refunds.\n",
        "MEMORIALS AND RESOLUTIONS\n",
        "SENATE CONCURRENT RESOLUTION NO. 3\nA CONCURRENT RESOLUTION\nAsking for water.\n",
        "GOVERNOR'S MESSAGES\nToday I vetoed Senate Bill 1036.\nSincerely,\nDouglas A. Ducey\n",
        "INDEX TO ACTS\nroads; maintenance ... 2 1 1\nSec. 4. not a heading\n",
    ]
    blocks = []
    units = split_sections(pages, "session-laws", None, [], blocks)
    got = [(u["chapter"], u["section"], u.get("vetoed", False), u["pages"]) for u in units]
    assert got == [
        ("1", None, False, [1]),
        ("1", "1", False, [1]),
        ("1", "2", False, [1]),
        ("HB-1", None, True, [4]),
        ("HB-1", "1", True, [4]),
        ("HB-1", "2", True, [4]),
        ("SB-39", None, True, [5]),
        ("SB-39", "1", True, [5]),
        ("SCR-3", None, False, [7]),
    ]
    assert [(b["kind"], b["pages"]) for b in blocks] == [("vetoed_bills", [2, 3]), ("veto_messages", [8]), ("index", [9])]
    assert not any("vetoed Senate Bill 1036" in l or "not a heading" in l for u in units for l in u["lines"])


def test_a_general_appropriations_index_stays_with_its_act():
    from azlex_tools.ocr.azmemory_ingest import back_matter_kind

    assert back_matter_kind("Ch. 316\n35th LEGISLATURE\nINDEX\nGENERAL APPROPRIATIONS BILL ~ HOUSE BILL 2496\n") is None
    assert back_matter_kind("INDEX TO ACTS\nStatute Titles Bill No. Ch. Page\n") == "index"
    assert back_matter_kind("2016 GENERAL ELECTION RESULTS\nPROPOSITION 206\n") == "election_results"


def test_measures_printed_among_the_election_results_keep_their_text():
    """Laws 2017: "2016 GENERAL ELECTION RESULTS" heads every page, the measures' own pages included."""
    from azlex_tools.ocr.azmemory_ingest import split_sections

    pages = [
        "CHAPTER 1\n(House Bill No. 2)\nAN ACT\nRELATING TO ROADS.\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. Roads.\n",
        "2016 GENERAL ELECTION RESULTS\nPROPOSITION 205\nYes 1,200,000\nNo 1,300,000\n",
        "2016 GENERAL ELECTION RESULTS\nPROPOSITION 206\nOFFICIAL TITLE\nAN INITIATIVE MEASURE\nAMENDING TITLE 23.\nBe it enacted by the People of the State of Arizona:\nSection 1. Minimum wage.\n",
        "2016 GENERAL ELECTION RESULTS\nSec. 2. Paid sick time.\n",
    ]
    units = split_sections(pages, "session-laws", None, [], [])
    assert [(u["chapter"], u["section"]) for u in units] == [
        ("1", None),
        ("1", "1"),
        ("PROP-206", None),
        ("PROP-206", "1"),
        ("PROP-206", "2"),
    ]


def test_index_topics_named_like_part_headings_stay_in_the_index():
    """Laws 1935, abridged: the subject index lists "HOUSE CONCURRENT MEMORIALS:" and "Sec. 1. Short Title ... 26"
    topics; none ends the index, so none becomes a section of the initiative measure printed before it."""
    from azlex_tools.ocr.azmemory_ingest import split_sections

    pages = [
        "CHAPTER 1\n(House Bill No. 2)\nAN ACT\nRELATING TO ROADS.\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. Roads.\nSec. 2. Effective.\n",
        "(On Official Ballot Nos. 302-303)\nINITIATIVE MEASURE\nAN ACT\nRELATING TO LICENSING.\nBe it enacted by the People of the State of Arizona:\nSECTION 1. SHORT TITLE.\nSECTION 2. BOARD.\n",
        "INDEX\n",
        "GOVERNOR'S REPRESENTATIVE AT\nHOUSE CONCURRENT MEMORIALS:\nHOUSE JOINT RESOLUTIONS:\nINITIATIVE AND REFERENDUM MEASURES 1933:\nLaws 14 20\n",
        "LAWS OF ARIZONA\nSec. 1. Short Title .. . 26\nSec. 2. Definitions 26\n",
    ]
    blocks = []
    units = split_sections(pages, "session-laws", None, [], blocks)
    assert [(b["kind"], b["pages"]) for b in blocks] == [("index", [3, 4, 5])]
    assert max(p for u in units for p in u["pages"]) == 2


def _act(head: str, bill: str = "HOUSE BILL 2000") -> str:
    return (
        f"{head}\n{bill}\nAN ACT\nRELATING TO ROADS.\nBe it enacted by the Legislature of the State of Arizona:\n"
        "Section 1. Roads.\nSec. 2. Effective.\n"
    )


def _chapters(*heads) -> list:
    from azlex_tools.ocr.azmemory_ingest import split_sections

    units = split_sections([_act(h) for h in heads], "session-laws", None, [], [])
    return [(u["chapter"], u["section"]) for u in units if u["section"] is None]


def test_mangled_chapter_headings_of_1975_and_1976_volumes():
    """Laws 1975 p. 391 "CHAPTER -82", 1976 p. 132 "CHAPPRR 45", 1976 p. 94 "CHAPTER 229" (the 2 of the
    neighbouring bill line), and the lowercase / mixed-case headings of 1975 p. 599 and 1976 p. 48."""
    assert _chapters("CHAPTER 81", "CHAPTER -82", "CHAPTER 83") == [("81", None), ("82", None), ("83", None)]
    assert _chapters("CHAPTER 44", "CHAPPRR 45", "CHAPTER 46") == [("44", None), ("45", None), ("46", None)]
    assert _chapters("CHAPTER 28", "CHAPTER 229", "CHAPTER 30") == [("28", None), ("29", None), ("30", None)]
    assert _chapters("CHAPTER 126", "Chapter 127", "Chapter 128") == [("126", None), ("127", None), ("128", None)]
    assert _chapters("CHAPTER 125", "Chapter i126", "Chapter 127") == [("125", None), ("126", None), ("127", None)]
    assert _chapters("CHAPTER 12", "chapter 13 SECRETARY OF STATE\nfor use until Session Laws are printed", "CHAPTER 14") == [
        ("12", None),
        ("13", None),
        ("14", None),
    ]


def test_lowercase_chapter_lines_in_text_are_not_headings():
    from azlex_tools.ocr.azmemory_ingest import split_sections

    pages = [_act("CHAPTER 12") + "amending title 38,\nchapter 13\nof the statutes, and\nchapter 14\nSec. 3. More.\n"]
    units = split_sections(pages, "session-laws", None, [], [])
    assert {u["chapter"] for u in units} == {"12"}
    assert all(not u.get("subchapter") for u in units)


def test_chapter_heading_quoted_after_amended_by_adding_chapter_is_text():
    """2014 2nd special session p. 28 (Sec. 20 adds Title 8, chapter 4: the Department of Child Safety) and
    2010 7th special session vol. 2 p. 229 (Sec. 6 adds Title 6, chapter 16): the code chapter's own heading
    is quoted statute text, not session-law chapter 4 or 16."""
    from azlex_tools.ocr.azmemory_ingest import split_sections

    pages = [
        _act("CHAPTER 1"),
        "Ch. 1, § 20 51st LEGISLATURE\n\nSec. 20. Title 8, Arizona Revised Statutes, is amended by adding chapter 4,\n"
        "to read:\n\nCHAPTER 4\nDEPARTMENT OF CHILD SAFETY\nARTICLE 1. GENERAL PROVISIONS\n\n"
        "8-451. Department; purpose\n\nA. THE DEPARTMENT OF CHILD SAFETY IS ESTABLISHED.\n\n"
        "Sec. 21. Section 41-1969.01, Arizona Revised Statutes, is amended to read:\n",
        _act("CHAPTER 2"),
    ]
    units = split_sections(pages, "session-laws", None, [], [])
    assert [(u["chapter"], u["section"]) for u in units if u["chapter"] != "2"][-1] == ("1", "21")
    assert {u["chapter"] for u in units} == {"1", "2"}
    pages = [
        _act("CHAPTER 11"),
        "Sec. 6. Title 6, Arizona Revised Statutes, is amended by adding chapter 16,\n\nto read:\nCHAPTER 16\n"
        "BANKING\nARTICLE 1. GENERAL PROVISIONS\n6-1601. Definitions\n\nSec. 7. Section 9-626 is amended to read:\n",
        _act("CHAPTER 12"),
    ]
    units = split_sections(pages, "session-laws", None, [], [])
    assert {u["chapter"] for u in units} == {"11", "12"}


def test_a_mixed_case_heading_opens_a_volumes_first_chapter():
    """1976 1st special session: the volume's one act is headed "Chapter 1", with no chapter before it."""
    assert _chapters("Chapter 1") == [("1", None)]
    assert _chapters("Chapter 1", "CHAPTER 2") == [("1", None), ("2", None)]


def test_a_misread_twin_out_of_order_takes_the_missing_number():
    """1976 p. 353 "CHAPTER 105" for 103 (the bill table: HB 2352, chapter 103), 1956 p. 121 "CHAPTER 44" for 41,
    1988 p. 1369 "CHAPTER 323" for 321: the number is read again later and the first sits where the missing one is due."""
    assert _chapters("CHAPTER 102", "CHAPTER 105", "CHAPTER 104", "CHAPTER 105", "CHAPTER 106") == [
        ("102", None),
        ("103", None),
        ("104", None),
        ("105", None),
        ("106", None),
    ]
    assert _chapters("CHAPTER 40", "CHAPTER 44", "CHAPTER 42", "CHAPTER 43", "CHAPTER 44") == [
        ("40", None),
        ("41", None),
        ("42", None),
        ("43", None),
        ("44", None),
    ]
    # printed out of order with nothing missing: left alone
    assert _chapters("CHAPTER 40", "CHAPTER 41", "CHAPTER 44", "CHAPTER 42", "CHAPTER 43") == [
        ("40", None),
        ("41", None),
        ("44", None),
        ("42", None),
        ("43", None),
    ]


def test_a_margin_word_before_the_heading_and_a_doubled_p():
    """Laws 1933 p. 102 "Regular Session CHAPTER 50", p. 310 "Senate CHAPTER 16"; Laws 1984 p. 914 "CHAPPTER 235"."""
    assert _chapters("CHAPTER 49", "Regular Session CHAPTER 50", "CHAPTER 51") == [("49", None), ("50", None), ("51", None)]
    assert _chapters("CHAPTER 15", "Senate CHAPTER 16") == [("15", None), ("16", None)]
    assert _chapters("CHAPTER 234", "CHAPPTER 235", "CHAPTER 236") == [("234", None), ("235", None), ("236", None)]


def test_sibling_acts_with_their_own_headings_are_not_a_rescan():
    """Laws 1959 pp. 187-188: chs 71 and 72 appropriate land money in near-identical words; only the heading differs."""
    body = (
        "An Act making an appropriation for the purchase of land for the Arizona State University; and declaring "
        "an emergency. Be it enacted by the Legislature of the State of Arizona: Section 1. Appropriation. The sum "
        "of four hundred eighty-five thousand one hundred dollars is appropriated to the board of regents. "
    ) * 3
    a = ing._page_key("CHAPTER 71\nSenate Bill No. 147\n" + body)
    b = ing._page_key("CHAPTER 72\nSenate Bill No. 153\n" + body)
    assert not ing.duplicate_page(a, b)
    assert ing.duplicate_page(a, ing._page_key("CHAPTER 71\nSenate Bill No. 147\n" + body))


def test_a_title_wrapped_onto_a_chapter_line_is_title_text():
    """Laws 1987 3rd special session p. 1690: HB 2002's title ends "... BY ADDING / CHAPTER 6." under its CHAPTER 3."""
    from azlex_tools.ocr.azmemory_ingest import split_sections

    page = (
        "CHAPTER 3\nHOUSE BILL 2002\nAN ACT\nRELATING TO CORPORATIONS; AMENDING TITLE 10, ARIZONA REVISED STATUTES, BY ADDING\n"
        "CHAPTER 6.\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. Title 10 is amended.\nSec. 2. Effective.\n"
    )
    units = split_sections([_act("CHAPTER 2"), page], "session-laws", None, [], [])
    assert {u["chapter"] for u in units} == {"2", "3"}


def test_a_suffixed_first_section_under_a_new_acts_title_starts_a_chapter():
    """Laws 1934 3rd special session p. 8: ch 5's heading is lost and its first section reads "Seetion 1s"."""
    from azlex_tools.ocr.azmemory_ingest import split_sections

    page = (
        "CHAPTER 4.\n(HOUSE BILL NO. 10)\nAN ACT\nRELATING TO ROADS.\nBe it Enacted by the Legislature of the State of Arizona:\n"
        "Section 1. Roads.\nApproved March 1, 1934.\n(HOUSE PILL, TY\nAN ACT\nRELATING TO THE DUTIES OF THE SECRETARY OF STATE.\n"
        "Be it Enacted by the Legislature of the State of Arizona:\nSeetion 1s The Secretary of State shall file.\nSec. 2. Effective.\n"
    )
    units = split_sections([_act("CHAPTER 3"), page], "session-laws", None, [], [])
    assert [(u["chapter"], u["section"]) for u in units if u["chapter"] in ("4", "5")] == [
        ("4", None),
        ("4", "1"),
        ("5", None),
        ("5", "1"),
        ("5", "2"),
    ]


def test_a_bill_unit_takes_the_chapter_its_running_heads_print():
    """Laws 1986 p. 1670: ch 390's CHAPTER line is lost ("HOUSE BILL 2367 / AES ACT"); p. 1671 heads "... 1986 Ch. 390"."""
    from azlex_tools.ocr.azmemory_ingest import split_sections

    lost = (
        "HOUSE BILL 2367\nAN ACT\nRELATING TO CITIES.\nBe it enacted by the Legislature of the State of Arizona:\n"
        "Section 1. Cities.\n"
    )
    units = split_sections(
        [_act("CHAPTER 389"), lost, "SECOND REGULAR SESSION—1986 Ch. 390\nSec. 2. Effective.\n", _act("CHAPTER 391")],
        "session-laws",
        None,
        [],
        [],
    )
    assert sorted({u["chapter"] for u in units}) == ["389", "390", "391"]


def test_a_running_head_starts_an_act_whose_heading_page_is_missing():
    """Laws 2004 vol. 1: printed pp. 38-39 are not in the scan; p. 40 heads "Ch. 14, §1 46th LEGISLATURE" mid-act."""
    from azlex_tools.ocr.azmemory_ingest import split_sections

    gone = "Ch. 14, §1 46th LEGISLATURE\nG. An applicant may challenge the grade.\nSec. 2. Section 32-1528 is amended.\n"
    units = split_sections([_act("CHAPTER 12"), gone, _act("CHAPTER 15")], "session-laws", None, [], [])
    assert [(u["chapter"], u["section"]) for u in units if u["chapter"] == "14"] == [("14", None), ("14", "2")]
    assert not any(u["chapter"] == "12" and 2 in u["pages"] for u in units)


def test_a_running_head_the_next_page_contradicts_is_misread():
    """Laws 2017 vol. 2 p. 1066 heads "Ch. 335, § 1" between pages headed "Ch. 333, § 1": 3 read as 5."""
    from azlex_tools.ocr.azmemory_ingest import split_sections

    units = split_sections(
        [
            _act("CHAPTER 333"),
            "Ch. 335, § 1 53rd LEGISLATURE\nthe apportionment is based on time.\n",
            "Ch. 333, § 1 53rd LEGISLATURE\n(b) For common schools.\n",
            _act("CHAPTER 334"),
        ],
        "session-laws",
        None,
        [],
        [],
    )
    assert "335" not in {u["chapter"] for u in units}


def test_a_running_head_naming_the_next_act_whose_heading_is_on_the_next_page_is_the_old_acts():
    """Laws 2017 vol. 2 p. 537 ends chapter 278 but is headed "Ch. 279, § 6" (the head of the next act's section carried
    over); the real "CHAPTER 279" heading is on p. 538, so p. 537 stays chapter 278's."""
    from azlex_tools.ocr.azmemory_ingest import split_sections

    tail = (
        "FIRST REGULAR SESSION -- 2017 Ch. 279, § 6\n\n25. THE AMOUNT OF ELIGIBLE ACCESS EXPENDITURES PAID OR\n"
        "Sec. 6. Title 43, chapter 11, article 3, Arizona Revised Statutes, is amended by\nadding section 43-1124, to read:\n"
        "43-1124. Americans with disabilities act access expenditures\n"
    )
    head = "Ch. 279, § 1 53rd LEGISLATURE\n\nJTEDS-COURSES AND PROGRAMS-APPROVAL\n"
    units = split_sections(
        [_act("CHAPTER 278"), tail, head + _act("CHAPTER 279", "H. B. 2229"), _act("CHAPTER 280")], "session-laws", None, [], []
    )
    assert not any(u["chapter"] == "279" and 2 in u["pages"] for u in units)
    assert not any(u.get("chapter_inferred") for u in units)


def test_resolution_heading_accepts_mixed_case_no():
    # 1919 p0417/p0418: "No, 3." and "No. 7." (only "NO." was accepted before)
    pages = [
        "CHAPTER 1\nSection 1. x\nSENATE JOINT RESOLUTION No, 3.\nWHEREAS, the people of the United States have emerged\n",
        "SENATE JOINT RESOLUTION No. 7.\n\nRESOLVED, That the Fourth Legislature of the State\n",
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"]) for u in units] == [("1", None), ("1", "1"), ("SJR-3", None), ("SJR-7", None)]


def test_quoted_model_statute_captions_are_text():
    # 2014 ch 160 p1218-1231: the tobacco model statute quoted in "Sec. 25. Section 44-7101 ... is amended to read:"
    # has its own "Section 2. Definitions." headings, and the act's real Sec. 26 follows it
    early = "".join(f"Sec. {n}. Section 42-{n}, Arizona Revised Statutes, is amended to read:\ntext\n" for n in range(2, 25))
    pages = [
        "CHAPTER 160\nSection 1. Section 13-3711, Arizona Revised Statutes, is amended to read:\nx\n"
        + early
        + "Sec. 25. Section 44-7101, Arizona Revised Statutes, is amended to read:\n\n"
        "44-7101. Tobacco product manufacturers escrow accounts;\n\nmodel statute\n\n"
        "This state enacts the model statute as follows:\n\nSection 1. Findings and Purpose.\n\n(a) Cigarette smoking.\n",
        "Section 2. Definitions.\n\n(a) text\n\nSection 3. Certifications; Directory; Tax Stamps.\n\n(a) text\n\n"
        "Section 4. Effect of judicial action.\n\nSection 7, Miscellaneous Provisions.\n\n"
        "Sec. 26. Section 44-7111, Arizona Revised Statutes, is amended to read:\n\n"
        "Section 1. Findings and Purpose.\n\nThe legislature finds.\n\nSec. 27. Rulemaking\n\nThe department.\n",
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [u["section"] for u in units] == [None] + [str(n) for n in range(1, 28)]
    assert "Section 3. Certifications; Directory; Tax Stamps." in units[25]["lines"]


def test_model_statute_rule_keeps_first_section_of_a_new_act():
    # 2001 ch 250: "CHAPTER 2560" is not read as a chapter heading when the split runs, so the new act's
    # "Section 1. Heading change" must not be mistaken for a quoted caption inside the previous act's amended text
    pages = [
        "CHAPTER 249\nSection 1. Section 9-1, Arizona Revised Statutes, is amended to read:\nx\n"
        "Sec. 2. Section 42-1, Arizona Revised Statutes, is amended to read:\n\n42-1. Text\n\n"
        "CHAPTER 2560\nH. B. 2408\n\nAN ACT AMENDING SECTION 9-571.\n\nBe it enacted by the Legislature of the State of Arizona:\n\n"
        "Section 1. Heading change\nThe article heading is changed.\n"
    ]
    units = ing.split_sections(pages, "session-laws")
    assert any("Section 1. Heading change" in u["lines"][:1] for u in units)


def test_subdivision_headings_restart_section_numbers_in_a_measure():
    # 1927 2nd special session, ballot 304-305 (p0043:61, p0045:23): "Subdivision One/Two" under one measure
    pages = [
        "CHAPTER 1\nSection 1. x\n(On Official Ballot No. 304 and 305).\nBE IT ENACTED BY THE PEOPLE OF THE STATE\nOF ARIZONA:\n"
        "Subdivision One\nSection 1. There shall be annually levied and\ncollected a tax.\nSection 2. (a) There shall be levied.\n",
        "Subdivision Two\n\nSection 1. Words and phrases defined. The follow-\ning words.\nSection 2. Every distributor shall within ten days\n",
    ]
    units = ing.split_sections(pages, "session-laws")
    secs = [(u["chapter"], u["article"], u["section"]) for u in units]
    assert secs[-4:] == [
        ("BALLOT-304-305", "1", "1"),
        ("BALLOT-304-305", "1", "2"),
        ("BALLOT-304-305", "2", "1"),
        ("BALLOT-304-305", "2", "2"),
    ]
    assert len({ing.unit_path(u) for u in units}) == len(units)


def test_proposed_act_inside_a_chapter_does_not_open_a_phantom_chapter():
    # 1919 ch 78 (p0151): "an act, in title and form as follows" then "Be it Enacted by the People" restates the
    # proposed act inside the legislature's own act; it is not chapter 79 (the printed CHAPTER 79 is on p0155)
    pages = [
        "CHAPTER 77,\nAN ACT\nTo regulate pardons.\nBe it Enacted by the Legislature of the State of Arizona:\n"
        "Section 1. That it is hereby proposed.\n",
        "CHAPTER 78.\n(Senate Bill No. 77.)\nAN ACT\n\nTo Regulate the Making of Applications.\n\n"
        "Be it Enacted by the Legislature of the State of Arizona:\n\nSection 1. That it is hereby proposed that there shall be\n"
        "submitted to the people of the State of Arizona, under the\nprovisions of Section i, Article IV, of the Constitution of\n"
        "Arizona, an act, in title and form as follows, to-wit:\n\nTo regulate the making of application for and the grant-\ning of pardons.\n\n"
        "Be it Enacted by the People of the State of Arizona:\n\nSection 1. The Governor has power to grant commuta-\ntions.\n",
        "Passed the Senate.\n\nCHAPTER 79.\n(Senate Bill No. 194.)\nAN ACT\n\nAppropriating $25,000.00.\n\n"
        "Be it Enacted by the Legislature of the State of Arizona:\n\nSection 1. There is hereby appropriated.\n",
    ]
    units = ing.split_sections(pages, "session-laws")
    assert sorted({u["chapter"] for u in units}) == ["77", "78", "79"]
    assert [u["chapter"] for u in units if u["chapter"] == "79" and u["section"] is None] == ["79"]
    assert not any(u.get("chapter_inferred") for u in units)


def test_ballot_line_with_a_period_before_the_closing_parenthesis_opens_a_measure():
    # 1923 p0483:28 "(On Official Ballot Nos. 100 and 101.) =" (and p0469, p0474 ...): the period before ")" kept the
    # measures of the 1922 ballot inside house joint memorial 1 (11 duplicate sections)
    pages = [
        "CHAPTER 1\nSection 1. x\nHOUSE JOINT MEMORIAL NO. 1\nSection 1. Memorial.\nSec. 2. More.\n",
        "PROPOSED AMENDMENT TO THE CONSTITUTION OF\nTHE STATE OF ARIZONA.\n\nREGULAR GENERAL ELECTION\nto be held\n"
        "ON THE SEVENTH DAY OF NOVEMBER, 1922\n(On Official Ballot Nos. 100 and 101.) =\n\nAN ACT ee\n\n"
        "BE IT ENACTED BY THE PEOPLE OF THE STATE OF\nARIZONA:\n\nSection 1. That the Constitution be amended.\nSection 2. More.\n",
        "(On Official Ballot Nos. 102 and 103.)\nAN ACT\nSection 1. That Article XI shall be amended.\n",
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"]) for u in units] == [
        ("1", None),
        ("1", "1"),
        ("HJM-1", None),
        ("HJM-1", "1"),
        ("HJM-1", "2"),
        ("BALLOT-100-101", None),
        ("BALLOT-100-101", "1"),
        ("BALLOT-100-101", "2"),
        ("BALLOT-102-103", None),
        ("BALLOT-102-103", "1"),
    ]


def test_chapter_shell_before_a_resolution_heading_holds_the_resolution():
    # 2021 ch. 203 p. 1093: the chapter heading stands alone, the joint resolution's heading follows; one unit, numbered by the chapter
    pages = [
        "CHAPTER 202\n\nHouse Bill 2100\n\nAN ACT\n\nAMENDING SECTION 1-1.\n\nBe it enacted by the Legislature of the State of Arizona:\n\nSection 1. Text.\n",
        "CHAPTER 203\n\nHOUSE JOINT RESOLUTION 2001\n\nA JOINT RESOLUTION\n\nAPPROVING THE SALE OF PRIVATE REAL PROPERTY TO THE UNITED\nSTATES OF AMERICA.\n\n"
        "Whereas, article I, section 8, clause 17 of the Constitution\n\nHOUSE JOINT RESOLUTION 2001\n\nResolved, that the sale is approved.\n",
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"]) for u in units] == [("202", None), ("202", "1"), ("203", None)]
    assert any("A JOINT RESOLUTION" in l for l in units[-1]["lines"])


def test_chapter_shell_before_an_abbreviated_resolution_heading():
    # 2001 1st special session ch. 2 p. 11: "CHAPTER 2 / H.C. R. 2001"
    pages = [
        "CHAPTER 1\nHouse Bill 2001\nAN ACT\nAMENDING SECTION 1-1.\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. Text.\n",
        "SEPTEMBER 11, 2001\nCHAPTER 2\nH.C. R. 2001\n\nA CONCURRENT RESOLUTION CONDEMNING THE ATTACKS\nBE IT RESOLVED:\n",
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"]) for u in units] == [("1", None), ("1", "1"), ("2", None)]


def test_resolution_heading_under_a_proposition_title_is_the_measures_title():
    # 2003 vol. 2 p. 578: "PROPOSITION 300 / OFFICIAL TITLE / SENATE CONCURRENT RESOLUTION 1005" is the measure's own title
    pages = [
        "CHAPTER 1\nHouse Bill 2001\nAN ACT\nAMENDING SECTION 1-1.\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. Text.\n",
        "2002 ELECTION RESULTS\n\nPROPOSITION 300\nOFFICIAL TITLE\n\nSENATE CONCURRENT RESOLUTION 1005\n\nAN ACT AMENDING SECTION 37-521, ARIZONA REVISED STATUTES; RELATING TO\n"
        "STATE SCHOOL TRUST LAND REVENUES.\n\nBe it enacted by the Legislature of the State of Arizona:\n\nSection 1. Section 37-521, Arizona Revised Statutes, is amended to read:\n",
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"]) for u in units] == [("1", None), ("1", "1"), ("PROP-300", None), ("PROP-300", "1")]
    assert any("SENATE CONCURRENT RESOLUTION 1005" in l for l in units[2]["lines"])


def test_back_matter_kinds_governor_message_referendum_index_and_referred_measures():
    # 1923 p. 441, 1919 pp. 527-528, 1925 p. 594
    assert (
        ing.back_matter_kind("\nSPECIAL MESSAGE OF THE GOVERNOR\nSUBMITTING\n\nTHE COLORADO RIVER PACT\n") == "governor_message"
    )
    assert ing.back_matter_kind("\nIndex to Referendum\n\nAMENDMENTS TO THE CONSTITUTION\n\nPage\n") == "index"
    assert ing.back_matter_kind("\nINDEX TO REFERENDUM\n\nPage\n\nREFERENDUM MEASURES\n") == "index"
    assert (
        ing.back_matter_kind(
            "\nPROPOSED\nAMENDMENTS\n\nTO THE\n\nCONSTITUTION\n\nReferred to the People by the Legislature\nProposed by Initiative Petition\n"
        )
        == "referred_measures"
    )
    # an act's own heading "PROPOSED AMENDMENT OF THE CONSTITUTION" (1923 p. 469) is not one
    assert (
        ing.back_matter_kind("\nLAWS OF ARIZONA 425\n\nPROPOSED AMENDMENT OF THE CONSTITUTION OF\nTHE STATE OF ARIZONA\n") is None
    )


def test_governor_message_after_a_memorial_is_not_its_text():
    pages = [
        "HOUSE JOINT MEMORIAL NO. 1\n\nA JOINT MEMORIAL\n\nWhereas, the river\n",
        "SPECIAL MESSAGE OF THE GOVERNOR\nSUBMITTING\nTHE COLORADO RIVER PACT\n\nSection 1. The Governor of Arizona shall\nSec. 2. The Governor of Arizona shall not\n",
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"]) for u in units] == [("HJM-1", None)]


def test_index_pages_headed_chap_alone_are_not_section_headings():
    # 1946 3rd special session pp. 78-82: the index column is headed "Chap.", its entries end in page numbers
    pages = [
        "CHAPTER 1\nHouse Bill 2001\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. Text.\n",
        "LAWS OF ARIZONA\nChap.\nRelating to highway travel\nHIGHWAY DEPARTMENT:\nSection 2. Supplemental appropriation\nSec. 2. Emergency\n",
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"]) for u in units] == [("1", None), ("1", "1")]


def test_canvass_tables_after_the_last_measure_are_not_its_text():
    """Laws 2017 pp. 1339-1340: the last measure's pages carry the running head, the canvass tables do not."""
    from azlex_tools.ocr.azmemory_ingest import split_sections

    pages = [
        "CHAPTER 1\n(House Bill No. 2)\nAN ACT\nRELATING TO ROADS.\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. Roads.\n",
        "2016 GENERAL ELECTION RESULTS\nPROPOSITION 206\nOFFICIAL TITLE\nAN INITIATIVE MEASURE\nAMENDING TITLE 23.\nBe it enacted by the People of the State of Arizona:\nSection 1. Minimum wage.\n",
        "2016 GENERAL ELECTION RESULTS\nSec. 2. Paid sick time.\n",
        "6SST\n\nTotal Eligible Registration\nTotal Ballots Cast\nVoter Turnout Percent\nPrecincts\nSec. 3. 1,234 5,678\n",
        "STATE OF ARIZONA OFFICIAL CANVASS Report Date/Time: 11/29/2016 3:03:33 PM\nPresident\nSec. 4. 12 34\n",
    ]
    units = split_sections(pages, "session-laws", None, [], [])
    assert [(u["chapter"], u["section"]) for u in units] == [
        ("1", None),
        ("1", "1"),
        ("PROP-206", None),
        ("PROP-206", "1"),
        ("PROP-206", "2"),
    ]


def test_resolution_quoted_in_a_proclamation_is_not_a_unit():
    """Laws 1954 p. 481: the Governor's proclamation quotes the resolution it declares rejected."""
    pages = [
        "CHAPTER 1\nHouse Bill 2001\nAN ACT\nAMENDING SECTION 1-1.\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. Text.\n",
        "LAWS OF ARIZONA 417\n\nPROCLAMATION\n\nWHEREAS, the special election was held.\n",
        "418 LAWS OF ARIZONA\n\nNOW, THEREFORE, I, Howard Pyle, Governor of the\nState of Arizona, do hereby declare that\nsaid proposed amendment was rejected.\n\n"
        "HOUSE CONCURRENT RESOLUTION NO. 10\n\nTWENTY-FIRST LEGISLATURE,\nFIRST REGULAR SESSION\n\nA CONCURRENT RESOLUTION\nPROPOSING AN AMENDMENT OF THE\nCONSTITUTION OF ARIZONA\nRELATING TO EDUCATION\n",
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"]) for u in units] == [("1", None), ("1", "1")]
    # a resolution with its own operative clause after a proclamation still opens
    pages[2] += "\nBe it resolved by the House of Representatives, the Senate concurring:\n"
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"]) for u in units] == [("1", None), ("1", "1"), ("HCR-10", None)]


def test_resolutions_quoted_after_a_proclamations_measure_are_not_units():
    """Laws 1973 pp. 1007-1016: the proclamation's first measure opens a unit, and the resolutions it quotes follow."""
    pages = [
        "CHAPTER 1\nHouse Bill 2001\nAN ACT\nAMENDING SECTION 1-1.\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. Text.\n",
        "GOVERNOR'S\nPROCLAMATION\nOF\nELECTION\n\nWHEREAS, the legislature referred measures.\nIN WITNESS WHEREOF, I have hereunto set my hand.\nATTEST:\n",
        "INITIATIVE MEASURE\n\nAN ACT\nAMENDING SECTION 2-2;\nBe it enacted by the People of the State of Arizona:\n\n13 of Section 1, Part 1 of Article IV of the Constitution\n"
        "SENATE CONCURRENT RESOLUTION 3\n\nA CONCURRENT RESOLUTION\nPROPOSING AN AMENDMENT\nRELATING TO BILLS\n\nwas submitted to the electors.\n",
    ]
    units = ing.split_sections(pages, "session-laws")
    assert {u["chapter"] for u in units} == {"1", "MEASURE-1"}  # no SCR-3 unit
    assert any("SENATE CONCURRENT RESOLUTION 3" in l for u in units for l in u["lines"])


def test_summary_and_tally_pages_open_no_proposition_units():
    """Laws 2003 vol. 2 pp. 437-438 (a list of propositions over the measures' descriptions) and pp. 590-591
    ("Report Date/Time" over "PROPOSITION 201 / YES / NO"): election results, not measures."""
    pages = [
        "CHAPTER 1\nHouse Bill 2001\nAN ACT\nAMENDING SECTION 1-1.\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. Text.\n",
        "2000 ELECTION RESULTS\n\nPROPOSITION 201\n\nPROPOSITION 202\n\nPROPOSITION 203\n\n2000 ELECTION RESULTS\n\n"
        "An initiative measure amending sections 5-101, 5-110, 5-111, 5-\n112, 5-113 and 5-601, Arizona Revised Statutes; repealing\nsection 5-601.01.\n\nYES 234,935\nNO 947,341\n",
        "0991\n\nReport Date/Time: 11/25/2002 11:20 AM\n\nPROPOSITION 201\n\nYES\nNO\nPROPOSITION 202\n\nYES *\nNO\n",
        "2002 ELECTION RESULTS\n\nPROPOSITION 300\nOFFICIAL TITLE\n\nSENATE CONCURRENT RESOLUTION 1005\n\nAN ACT AMENDING SECTION 37-521, ARIZONA REVISED STATUTES; RELATING TO\n"
        "STATE SCHOOL TRUST LAND REVENUES.\n\nBe it enacted by the Legislature of the State of Arizona:\n\nSection 1. Section 37-521, Arizona Revised Statutes, is amended to read:\n",
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"]) for u in units] == [("1", None), ("1", "1"), ("PROP-300", None), ("PROP-300", "1")]


def test_measure_quoted_in_a_proclamation_before_its_signature_is_not_a_unit():
    """Laws 1957 p. 326: the proclamation quotes the initiative measure it declares law; only after the signature does a measure open."""
    pages = [
        "CHAPTER 1\nHouse Bill 2001\nAN ACT\nAMENDING SECTION 1-1.\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. Text.\n",
        "PROCLAMATION\n\nWHEREAS, the election was held.\n\nINITIATIVE MEASURE\n\nAN ACT\nAMENDING SECTION 2-2;\nBe it enacted by the People of the State of Arizona:\n\nwas submitted to the electors.\n"
        "IN WITNESS WHEREOF, I have hereunto set my hand.\nATTEST:\n\nINITIATIVE MEASURE\n\nAN ACT\nAMENDING SECTION 3-3;\nBe it enacted by the People of the State of Arizona:\n",
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [u["chapter"] for u in units] == ["1", "1", "MEASURE-1"]
    assert any("SECTION 3-3" in l for l in units[-1]["lines"]) and not any("SECTION 2-2" in l for u in units for l in u["lines"])


def test_appendix_after_a_proclamation_is_its_own_unit():
    """Laws 1954 p. 484: "APPENDIX / A / Being Complete Text of CHAPTER 64" runs to the end of the volume; it is not
    the text of the resolution before it."""
    pages = [
        "CHAPTER 1\nHouse Bill 2001\nAN ACT\nAMENDING SECTION 1-1.\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. Text.\n",
        "PROCLAMATION\n\nWHEREAS, the election was held.\nIN WITNESS WHEREOF, I have hereunto set my hand.\n",
        "APPENDIX\nA\nBeing Complete Text of\nCHAPTER 64\n(Senate Bill No. 1)\n",
        "TABLE OF CONTENTS\nARTICLE 1\nSection 1. Short title\nSec. 2. Definitions\n",
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [u["chapter"] for u in units][:2] == ["1", "1"] and units[2]["chapter"] == "APPENDIX-A"
    assert {u["chapter"] for u in units[2:]} == {"APPENDIX-A"}


def test_proposition_headings_with_stray_marks_open_units_and_list_items_do_not():
    """Laws 1997 vol. 3 pp. 818-841: the proclamation lists "PROPOSITION 100 ... 200" with a description under 200 (a list,
    not a measure); the headings in the results carry OCR marks ("PROPOSITION 100 ’", "- PROPOSITION 101", "PROPOSITION 201°",
    "PROPOSITION 203 -"); "(PROPOSITION 100)" is an in-text reference."""
    pages = [
        "CHAPTER 1\nHouse Bill 2001\nAN ACT\nAMENDING SECTION 1-1.\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. Text.\n",
        "WHEREAS, the whole number of votes cast for and against each proposed measure was as\n\nfollows:\n\nPROPOSITION 100\n\nPROPOSITION 101\n\nPROPOSITION 102\n\nPROPOSITION 200\n\n"
        "A concurrent resolution proposing an amendment to the\nConstitution of Arizona; relating to effective dates.\n\nYES 520,450\nNO 752,145\n",
        "1996 ELECTION RESULTS\n\nPROPOSITION 100 ’\n\nOFFICIAL TITLE\nHOUSE CONCURRENT RESOLUTION 2003\n\nA CONCURRENT RESOLUTION PROPOSING AN AMENDMENT TO THE\nCONSTITUTION OF ARIZONA;\n\n"
        "Be it resolved by the House of Representatives of the State of Arizona, the Senate concurring:\n1. Article IX is proposed to be amended.\n",
        "see the result of the vote on\n(PROPOSITION 100)\nfor the figures.\n",
        "1996 ELECTION RESULTS\n- PROPOSITION 101\n\nOFFICIAL TITLE\nHOUSE CONCURRENT RESOLUTION 2003\nA CONCURRENT RESOLUTION PROPOSING AN AMENDMENT TO THE\nCONSTITUTION OF ARIZONA;\n"
        "Be it resolved by the House of Representatives of the State of Arizona, the Senate concurring:\n1. Article IX is proposed to be amended.\n",
        '1996 ELECTION RESULTS\n\nPROPOSITION 200\nOFFICIAL TITLE.\n\n"AN INITIATIVE MEASURE\n\nAMENDING TITLE 13, TITLE 41.\n\nBe it enacted by the People of the State of Arizona:\nSection 1. Title.\nSection 2. Findings.\n',
        "1996 ELECTION RESULTS\n\nPROPOSITION 201°\nah\n* AN INITIATIVE MEASURE\nAN ACT AMENDING TITLE 5.\n\nBe it enacted by the People of the State of Arizona:\nSection 1. Declaration of Purpose.\n",
        '1996 ELECTION RESULTS\n\nPROPOSITION 203 -\n\n"AN INITIATIVE MEASURE\n\nAN ACT AMENDING SECTIONS 5-522.\n\nBe it enacted by the People of the State of Arizona:\nSection 1. a\n',
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"]) for u in units] == [
        ("1", None),
        ("1", "1"),
        ("PROP-100", None),
        ("PROP-101", None),
        ("PROP-200", None),
        ("PROP-200", "1"),
        ("PROP-200", "2"),
        ("PROP-201", None),
        ("PROP-201", "1"),
        ("PROP-203", None),
        ("PROP-203", "1"),
    ]


def test_referendum_amendment_without_an_act_line_opens_its_own_measure():
    """Laws 1917 p. 269: "REFERENDUM / AMENDMENT TO THE CONSTITUTION OF THE STATE OF ARIZONA. / BE IT ENACTED BY THE PEOPLE"
    (the prohibition amendment, Article XXIV) is a measure of its own, not sections of the memorial before it."""
    pages = [
        "HOUSE CONCURRENT MEMORIAL No. 4.\n\nWhereas, the state asks Congress to act;\nBe it resolved by the House, the Senate concurring:\n\nSection 1. Congress is asked.\n",
        "REFERENDUM\n",
        "REFERENDUM\n\nAMENDMENT TO THE CONSTITUTION OF THE\nSTATE OF ARIZONA.\n\na\n\nBE IT ENACTED BY THE PEOPLE OF THE STATE\nOF ARIZONA:\n\n"
        "That the constitution of the State of Arizona be and is\nhereby amended by adding thereto another article, the same\nto be numbered XXIV, and to read as follows, to-wit:\n\n"
        "Section 1. It shall be unlawful for any person in the State\nof Arizona to receive liquors.\nSec. 2. Every person who shall violate any provision of\nthis article is guilty.\n",
    ]
    units = ing.split_sections(pages, "session-laws", 1917)
    assert [(u["chapter"], u["section"]) for u in units][-3:] == [("MEASURE-1", None), ("MEASURE-1", "1"), ("MEASURE-1", "2")]
    assert all(u["chapter"] != "HCM-4" or u["section"] in (None, "1") for u in units)


_ACT_HEAD = "CHAPTER 45\nHouse Bill 2001\nAN ACT\nAMENDING SECTION 6-900, ARIZONA REVISED STATUTES.\nBe it enacted by the Legislature of the State of Arizona:\n"


def _sections(body: str) -> list[tuple[str, str | None]]:
    units = ing.split_sections([_ACT_HEAD + body], "session-laws")
    return [(u["chapter"], u["section"]) for u in units]


def test_digit_confusable_section_prefix_is_cut_when_it_is_the_number_due():
    """2022 vol. 1 ch 45 p. 302: the 5 of "Sec. 5." is OCR'd as a section sign; the unit used to swallow the next."""
    body = (
        "Section 1. Section 6-900, Arizona Revised Statutes, is amended to read:\n6-900. Text\n"
        "Sec. 2. Section 6-901, Arizona Revised Statutes, is amended to read:\n6-901. Text\n"
        "Sec. 3. Section 6-902, Arizona Revised Statutes, is amended to read:\n6-902. Text\n"
        "Sec. 4. Section 6-903, Arizona Revised Statutes, is amended to read:\n6-903. Text\n"
        "Sec. §. Section 6-943, Arizona Revised Statutes, is amended to read:\n6-943. Text\n"
        "Sec. 6. Section 6-944, Arizona Revised Statutes, is amended to read:\n6-944. Text\n"
    )
    assert _sections(body)[-3:] == [("45", "4"), ("45", "5"), ("45", "6")]
    units = ing.split_sections([_ACT_HEAD + body], "session-laws")
    assert next(u for u in units if u["section"] == "5").get("section_raw") == "§"
    # a letter that is not the number due stays text
    assert _sections(body.replace("Sec. 6.", "Sec. S."))[-1] == ("45", "5")
    other = body.replace("Sec. 2.", "Sec. S.")
    assert ("45", "2") not in _sections(other)
    for glyph, n in (("S", 5), ("G", 6), ("B", 8)):
        text = "".join(
            f"Sec. {i}. Section 6-{i}, Arizona Revised Statutes, is amended to read:\n6-{i}. Text\n" for i in range(2, n)
        )
        pages = [
            "Section 1. Section 6-1, Arizona Revised Statutes, is amended to read:\n"
            + text
            + f"Sec. {glyph}. Section 6-{n}, Arizona Revised Statutes, is amended to read:\n6-{n}. Text\n"
        ]
        units = ing.split_sections([_ACT_HEAD + pages[0]], "session-laws")
        assert units[-1]["section"] == str(n), glyph


def test_stray_bracket_and_keyword_garbles_of_a_section_prefix():
    """ "Sec. 2]." is 21, "Sec. 4]." is 41; "Sex, 3." and "Scc. 8." are the number due with a mangled keyword."""
    secs = "".join(f"Sec. {i}. Section 6-{i}, Arizona Revised Statutes, is amended to read:\n6-{i}. Text\n" for i in range(2, 21))
    body = (
        "Section 1. Section 6-1, Arizona Revised Statutes, is amended to read:\n"
        + secs
        + "Sec. 2]. Section 20-1694.02, Arizona Revised Statutes, is amended to read:\n20-1694.02. Text\n"
        "Sec. 22. Section 6-22, Arizona Revised Statutes, is amended to read:\n"
    )
    assert _sections(body)[-2:] == [("45", "21"), ("45", "22")]
    body = (
        "Section 1. Section 6-1, Arizona Revised Statutes, is amended to read:\n6-1. Text\n"
        "Sec. 2. Section 6-2, Arizona Revised Statutes, is amended to read:\n6-2. Text\n"
        "Sex, 3. Section 4-212, Arizona Revised Statutes, is amended to read:\n4-212. Text\n"
        "Sec. 4. Section 6-4, Arizona Revised Statutes, is amended to read:\n"
    )
    assert _sections(body)[-2:] == [("45", "3"), ("45", "4")]
    body = body.replace("Sex, 3.", "Sec. 3.").replace("Sec. 4.", "Scc. 4.")
    assert _sections(body)[-1] == ("45", "4")


def _stat(n: int, lead: str | None = None) -> str:
    return f"{lead or f'Sec. {n}.'} Section 6-{n}, Arizona Revised Statutes, is amended to read:\n6-{n}. Text\n"


def test_first_marker_after_the_enacting_clause_is_section_one_whatever_glyph_the_ocr_gave():
    """1980 ch 6, 2004 ch 23, 1977 ch 47, 1987 ch 168: "Section {.", "Section J.", "atin 1.", "Sextion 1." opened no unit."""
    for first in (
        "Section {. Appropriation; purpose",
        "Section J. Section 36-884, Arizona Revised Statutes, is amended to read:",
        "atin 1. Section 15-542, Arizona Revised Statutes, is amended to read:",
        "Sextion 1. Section 13-710, Arizona Revised Statutes, is amended to read:",
        "Section }. Title 4, chapter 2, article 1, Arizona Revised Statutes, is added:",
    ):
        got = _sections(first + "\nText.\nSec. 2. Section 6-2, Arizona Revised Statutes, is amended to read:\n")
        assert got[-2:] == [("45", "1"), ("45", "2")], first
    # text that follows something other than the enacting clause is not a first marker
    units = ing.split_sections(
        [
            "CHAPTER 45\nHouse Bill 1\nAN ACT\nAMENDING SECTION 6-1.\nBe it enacted by the Legislature of the State of Arizona:\n"
            "Section 1. Section 6-1, Arizona Revised Statutes, is amended to read:\nSection {. Purpose\n"
        ],
        "session-laws",
    )
    assert [u["section"] for u in units] == [None, "1"]


def test_lowercase_or_accented_keyword_before_an_amended_code_section():
    """1941 ch 79, 1947 ch 125: "sec. 6. Sec. 54-605, Arizona Code of 1939, is amended" / "Séc. 6."."""
    for kw in ("sec.", "Séc."):
        body = (
            "Section 1. Sec. 54-601, Arizona Code of 1939, is amended to read:\n"
            "Sec. 2. Sec. 54-602, Arizona Code of 1939, is amended to read:\n"
            f"{kw} 3. Sec. 54-605, Arizona Code of 1939, is amended to read:\n"
            "Sec. 4. Sec. 54-606, Arizona Code of 1939, is amended to read:\n"
        )
        assert _sections(body)[-2:] == [("45", "3"), ("45", "4")], kw


def test_misread_digit_of_a_heading_that_names_its_statute():
    """1979 ch 104 "Sec. 2." printed for 3; 1985 ch 292 "Sec. 6." for 16; 1977 ch 120, 134 first section "7" for 1."""
    body = _stat(1, "Section 1.") + _stat(2) + _stat(2) + _stat(4)
    assert [s for _, s in _sections(body)] == [None, "1", "2", "3", "4"]
    # a repeated number with no statute behind it stays text
    body = _stat(1, "Section 1.") + _stat(2) + "Sec. 2. Appropriation\n" + _stat(3)
    assert [s for _, s in _sections(body)] == [None, "1", "2", "3"]
    body = "".join(_stat(i) for i in range(1, 16)) + _stat(6) + _stat(17)
    assert [s for _, s in _sections(body)][-3:] == ["15", "16", "17"]
    body = _stat(7, "Section 7.") + _stat(2) + _stat(3)
    units = ing.split_sections([_ACT_HEAD + body], "session-laws")
    assert [u["section"] for u in units] == [None, "1", "2", "3"]
    assert units[1]["section_raw"] == "7" and units[1]["lines"][0].startswith("Section 1.")
    # a first section 7 followed by 8 is just section 7
    assert [u["section"] for u in ing.split_sections([_ACT_HEAD + _stat(7, "Section 7.") + _stat(8)], "session-laws")] == [
        None,
        "7",
        "8",
    ]


def test_strikeout_word_glued_to_a_heading_does_not_hide_it():
    """1987 ch 317 p. 1094: "reads Sec. 6. Section 32-144, Arizona Revised Statutes, is amended to" swallowed section 6."""
    body = (
        "".join(_stat(i) for i in range(1, 6))
        + "reads Sec. 6. Section 32-144, Arizona Revised Statutes, is amended to read:\n"
        + _stat(7)
    )
    got = ing.split_sections([_ACT_HEAD + body], "session-laws")
    assert [u["section"] for u in got][-3:] == ["5", "6", "7"]
    assert got[-3]["lines"][-1] == "reads"
    # a stray word before a number that is not due stays text
    body = (
        "".join(_stat(i) for i in range(1, 6)) + "reads Sec. 9. Section 32-144, Arizona Revised Statutes, is amended to read:\n"
    )
    assert [u["section"] for u in ing.split_sections([_ACT_HEAD + body], "session-laws")][-1] == "5"


def test_lowercase_first_section_and_clipped_keyword_in_code_of_1939_acts():
    """1941 ch 41: "section 1. Sec. 16-1201, Arizona Code of 1939" right after the enacting clause; 1950: "pec. 3. Sec. 23-730"."""
    body = (
        "section 1. Sec. 16-1201, Arizona Code of 1939, is amended to read:\nText\n"
        "Sec. 2. Sec. 16-1202, Arizona Code of 1939, is amended to read:\nText\n"
        "pec. 3. Sec. 23-730, Arizona Revised Statutes, is amended to read:\nText\n"
        "Sec. 4. Sec. 23-731, Arizona Revised Statutes, is amended to read:\n"
    )
    assert [s for _, s in _sections(body)] == [None, "1", "2", "3", "4"]


def _seq_with(due: int, lead: str, rest: str = "Section 23-121, Arizona Revised Statutes, is amended to read:") -> str:
    body = _stat(1, "Section 1.") + "".join(_stat(i) for i in range(2, due))
    return body + f"{lead} {rest}\n23-121. Text\n" + _stat(due + 1)


def test_number_with_one_mangled_glyph_is_read_as_the_number_due():
    """1977-1980 session laws: 20923 ch 81 "Sec. Ui." (11), ch 158 "Sec. €." (6), ch 162 "Sec. 3G." (36), ch 170 "Sec. Z." (2);
    20908 ch 256 "Sec. @." (8), ch 390 "Sec. &." (6); 20910 ch 148 "Sec. a4," (44); 20936 ch 166 "Sec. fo." (10), ch 142 "Sec. 18%." (181);
    20933 ch 201 "Sec. (44." (644), "Sec. T17." (717). Each swallowed its section into the one above."""
    for lead, due in (
        ("Sec. Ui.", 11),
        ("Sec. €.", 6),
        ("Sec. 3G.", 36),
        ("Sec. Z.", 2),
        ("Sec. @.", 8),
        ("Sec. &.", 6),
        ("Sec. a4,", 44),
        ("Sec. fo.", 10),
        ("Sec. 18%.", 181),
        ("Sec. (44.", 644),
        ("Sec. T17.", 717),
    ):
        got = [s for _, s in _sections(_seq_with(due, lead))]
        assert got[-2:] == [str(due), str(due + 1)], lead
        assert got.count(str(due)) == 1, lead
        # the same glyphs where another number is due stay text
        wrong = [s for _, s in _sections(_seq_with(due + 3, lead))]
        assert wrong.count(str(due)) == 1 and len(wrong) == due + 4, lead
        # and with no statute behind them they stay text
        bare = [s for _, s in _sections(_seq_with(due, lead, "the sum of money is paid"))]
        assert bare.count(str(due)) == 0, lead


def test_clipped_keyword_in_the_middle_of_an_act_and_other_mangled_keywords():
    """20920 ch 70 "ec. 11. Section 41-2371", 20907 ch 357, 20908 ch 232; 20933 ch 201 "see. 771."; 20936 ch 152 "Sac. 13. Title 42, cha"."""
    for lead in ("ec. 11.", "see. 11.", "Sac. 11."):
        got = [s for _, s in _sections(_seq_with(11, lead))]
        assert got[-2:] == ["11", "12"], lead
    got = [s for _, s in _sections(_seq_with(13, "Sac. 13.", "Title 42, cha\niz amended by adding se cotion"))]
    assert got[-2:] == ["13", "14"]
    # a clipped keyword with a number that is not due, or with no statute behind it, is text
    assert [s for _, s in _sections(_seq_with(12, "ec. 11."))].count("11") == 1
    assert "11" not in [s for _, s in _sections(_seq_with(11, "ec. 11.", "the sum of money is paid"))]


def test_digit_misread_with_the_statute_named_is_the_number_due():
    """20936 ch 152 "Sec. 3." printed for 9, ch 92 "See 3." for 5; 20936 ch 48 likewise."""
    for printed, due in (("3", 9), ("3", 5)):
        got = [s for _, s in _sections(_seq_with(due, f"Sec. {printed}."))]
        assert got[-2:] == [str(due), str(due + 1)], (printed, due)
    got = [s for _, s in _sections(_seq_with(5, "See 3."))]
    assert got[-2:] == ["5", "6"]
    # no statute behind it, or a pair that is not confusable: text
    assert "9" not in [s for _, s in _sections(_seq_with(9, "Sec. 3.", "the sum of money is paid"))]
    assert "9" not in [s for _, s in _sections(_seq_with(9, "Sec. 4."))]


def test_quoted_section_after_the_following_does_not_hide_the_real_next_section():
    """21001 ch 170 (a tribal compact): '"Section 3. Nature, size ...' quoted after "replaced with the following:" took the number
    that "Sec. 3. Section 9-461.06" then could not have (a duplicate), and the real section swallowed the next."""
    body = (
        _stat(1, "Section 1.")
        + "Sec. 2. Subject to the requirements, section 5-601.02, Arizona Revised Statutes, is amended to\nread:\n"
        "(111) Section 3 of the pre-existing compact shall be replaced with the\nfollowing:\n"
        '"Section 3. Nature, size, and conduct of class III gaming.\n(a) Text.\nsimilar agreement."\n\n' + _stat(3) + _stat(4)
    )
    for text in (body, body.replace("the\nfollowing:", "the following:")):
        units = ing.split_sections([_ACT_HEAD + text], "session-laws")
        assert [u["section"] for u in units] == [None, "1", "2", "3", "4"]
        assert units[3]["lines"][0].startswith("Sec. 3. Section 6-3") and any(
            l.startswith('"Section 3.') for l in units[2]["lines"]
        )
    # the same quoted heading under no such cue is still a heading
    plain = body.replace("shall be replaced with the\nfollowing:", "shall be replaced.")
    units = ing.split_sections([_ACT_HEAD + plain], "session-laws")
    assert units[3]["lines"][0].startswith('"Section 3.')


def test_chapter_line_ending_a_sentence_is_text():
    # 2011 vol. 2 p. 1259 (Proposition 203): "... PURSUANT TO TITLE 41, / CHAPTER 6." is a citation, not a sub-chapter
    pages = [
        "CHAPTER 357\nAN ACT relating to things.\nBe it enacted by the Legislature of the State of Arizona:\n"
        "Section 1. Short title.\nText.\n",
        "SUBSECTION A AND SHALL ADOPT THOSE RULES PURSUANT TO TITLE 41,\nCHAPTER 6.\n"
        "36-2804. Registration and certification of nonprofit medical marijuana dispensaries\nmore text\n"
        "Sec. 2. Next.\nText.\n",
    ]
    units = ing.split_sections(pages, "session-laws")
    assert all(u["subchapter"] is None for u in units)
    assert [(u["chapter"], u["section"]) for u in units] == [("357", None), ("357", "1"), ("357", "2")]
    assert "CHAPTER 6." in units[1]["lines"]


def test_federal_code_chapter_cited_across_a_line_break_is_not_a_subchapter():
    # 2021 ch. 348 p. 918: the definition cites "18 UNITED STATES CODE / CHAPTER 44,"; it took the rest of the act
    pages = [
        "CHAPTER 347\nAN ACT\nrelating to wills.\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. Section 1-101 is amended to read:\n1-101. Definitions\nA. Text.\nApproved by the Governor May 7, 2021.\n",
        'CHAPTER 348\nHOUSE BILL 2111\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. Section 13-3101 is amended to read:\n13-3101. Definitions\n6. "DEALER" MEANS A PERSON WHO IS NOT REQUIRED TO\nENGAGE IN BUSINESS AS A DEALER UNDER 18 UNITED STATES CODE\nCHAPTER 44,\n(c) A PERSON THAT IS ENGAGED IN THE BUSINESS OF SELLING AMMUNITION.\nSec. 2. Section 26-303 is amended to read:\n26-303. Emergency powers\nA. Text.\nApproved by the Governor May 7, 2021.\n',
        "CHAPTER 349\nSENATE BILL 1001\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. Section 2-101 is amended to read:\n2-101. Text\nA. Text.\n",
    ]
    units = ing.split_sections(pages, "session-laws")
    assert all(u["subchapter"] is None for u in units)
    assert sorted({u["chapter"] for u in units}) == ["347", "348", "349"]
    assert any("CHAPTER 44," in l for u in units if u["chapter"] == "348" for l in u["lines"])


def test_garbled_chapter_line_without_a_digit_is_not_a_subchapter():
    # 1975 corrected edition ch. 69 p. 312: "CHAPTER oy" on a page of corporation-code text read as digit 0
    # and filed 48 pages of the act under subchapter-0
    pages = [
        "CHAPTER 69\nSenate Bill 1100\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. Title 10 is added:\n10-001. Definitions\nA. Text.\nSec. 2. b\n",
        "CHAPTER oy\nAFFIRMATIVE VOTE OF THE HOLDERS OF A MAJORITY OF THE SHARES.\n10-060. Class voting on amendments THE HOLDERS OF THE OUTSTANDING SHARES OF A CLASS\nSec. 3. c\n",
        "CHAPTER 70\nSenate Bill 1101\nAN ACT\nSection 1. d\n",
    ]
    units = ing.split_sections(pages, "session-laws")
    assert all(u["subchapter"] is None for u in units)
    assert sorted({u["chapter"] for u in units}) == ["69", "70"]


def test_charters_is_not_a_chapter_heading():
    # 1993 vol. 2 p. 667 (Proposition 105): the last words of the resolution's title, "CHARTERS.", read as the
    # fuzzy CHAPTER spelling "CHARTER" plus "S" (a 5), and opened sub-chapter 5 under HCR 2007
    pages = [
        "CHAPTER 258\nHouse Bill 2001\nAN ACT\nSection 1. a\n",
        "ELECTION RESULTS\n\nProposition 105\n\n. PROPOSITION 105\n\nOFFICIAL TITLE\nHOUSE CONCURRENT RESOLUTION 2007\n\n"
        "A CONCURRENT RESOLUTION PROPOSING AN AMENDMENT TO THE\nCONSTITUTION OF ARIZONA; AMENDING ARTICLE XII, CONSTITUTION OF\n"
        "ARIZONA, BY ADDING SECTIONS 5 THROUGH 9; RELATING TO COUNTY\nCHARTERS.\n\nTEXT OF PROPOSED AMENDMENT\n\nBe it resolved by the House.\n",
    ]
    units = ing.split_sections(pages, "session-laws")
    assert not any(u.get("subchapter") for u in units)
    assert [u["chapter"] for u in units if u["section"] is None][-1] == "HCR-2007"
    chapter = ing.PATTERNS["session-laws"]["chapter"]
    assert not chapter.match("CHARTERS.") and not chapter.match("CHARTERS:")
    assert chapter.match("CHARTER 5.") and chapter.match("CHAPTER S.")  # damaged real headings still match


def test_act_heading_behind_debris_is_split_when_it_names_the_statute_and_is_due():
    real = [  # (heading as OCR'd, number due)
        ("_.See. 159. Section 28-2269, Arizona Revised Statutes, as added by Laws 1996,", 159),
        ("_ ., -Sec. 465. Section 42-1408.02, Arizona Revised Statutes, is amended to read:", 465),
        ('- 77 "Sec.”7. Section 32-3424, Arizona Revised Statutes, is amended to read:', 7),
        ("Sec. $4. Section 20-1097.13, Arizona Revised Statutes, is amended to read:", 84),
        ("the cov* «= ec. 146. Section 32-3620, Arizona Revised Statutes, is amended to read:", 146),
        ("610. sec. 147. Section 32-3626, Arizona Revised Statutes, is amended to read:", 147),
        ("awisiore ec. 3- Section 3-1336, Arizona Revised Statutes, is amended to read:", 3),
        ("Sec. ‘298. Section 32-1021, Arizona Revised Statutes, is amended to read:", 298),
    ]
    for line, n in real:
        body = "".join(f"Sec. {i}. Section 1-{i}, Arizona Revised Statutes, is amended to read:\n" for i in range(1, n))
        pages = [
            "CHAPTER 9\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\n"
            + body
            + "text of the last one.\n"
            + line
            + "\nmore text\n"
        ]
        units = ing.split_sections(pages, "session-laws")
        assert units[-1]["section"] == str(n), line
        assert units[-1]["lines"][0].startswith(f"Sec. {n}. Section ") and "Arizona Revised Statutes" in units[-1]["lines"][0]
    # a heading that is not the one due, or has no statute behind it, stays text
    base = "CHAPTER 9\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\nSec. 1. Section 1-1, Arizona Revised Statutes, is amended to read:\n"
    for line in (
        "_.See. 9. Section 28-2269, Arizona Revised Statutes, is amended",
        "_.See. 2. The department shall adopt rules",
        "pursuant to ec. 2. Section 28-2269 of this act",
    ):
        units = ing.split_sections([base + line + "\n"], "session-laws")
        assert [u["section"] for u in units] == [None, "1"], line


def test_act_printed_without_section_labels_splits_at_each_amended_section():
    # 1967 ch. 58 (node 20963, pp. 467-478): the act prints no "Sec. N." at all, only "Section 3-709 is amended to read:"
    pages = [
        "CHAPTER 58\nSENATE BILL NO. 197\nAN ACT\nRELATING TO AGRICULTURE AND DAIRYING, AMENDING SECTIONS 3-701, 3-709,\n"
        "Be it enacted by the Legislature of the State of Arizona:\n"
        "Title 3, chapter 5, article 1, Arizona Revised Statutes, is amended to read: CH - 58 396 LAWS OF ARIZONA\n"
        "1. “Agent” includes bailee, broker.\n",
        "Section 3-709 is amended to read: 3-709. STATE EGG INSPECTION BOARD; APPOINT-\nMENT; QUALIFICATIONS\nA. There is established a board.\n",
        "Section 3-710 is amended to read:\n\n3-710. STATE EGG INSPECTION BOARD; POWERS AND DUTIES\nA. The board may acquire.\n"
        "Section 3-712 is amended to read: 3-712. SAMPLING; METHODS; SAMPLE AS EVIDENCE CH - 58 LAWS OF ARIZONA 401\nThe board shall prescribe.\n",
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u["section"]) for u in units] == [("58", None), ("58", "1"), ("58", "2"), ("58", "3"), ("58", "4")]
    assert units[1]["lines"][0].startswith("Title 3, chapter 5") and units[2]["lines"][0].startswith("Section 3-709")
    assert all(u.get("section_inferred") for u in units[1:])


def test_amended_section_lines_stay_text_when_the_act_has_labels_or_one_amendment():
    labelled = [
        "CHAPTER 9\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\n"
        "Section 1. Title 3, chapter 5, is amended.\nSection 3-709 is amended to read:\ntext\nSec. 2. Section 3-710 is amended.\n"
    ]
    assert [u["section"] for u in ing.split_sections(labelled, "session-laws")] == [None, "1", "2"]
    # a comma after the number is the one amendment of a one-section act (1943 ch. 36, 1954 ch. 9); a title line before the clause is no split
    one = [
        "CHAPTER 36\nAN ACT\nBe it enacted by the Legislature of the State of Arizona:\n"
        "Section 61-903, Arizona Code of 1939 is amended to read as follows:\ntext\n"
    ]
    assert [u["section"] for u in ing.split_sections(one, "session-laws")] == [None]
    early = ["CHAPTER 9\nSection 3-709 is amended to read:\nAN ACT\n"]
    assert [u["section"] for u in ing.split_sections(early, "session-laws")] == [None]
    # a resolution holds no inferred sections
    res = [
        "HOUSE CONCURRENT RESOLUTION 2013\nBe it resolved by the Legislature of the State of Arizona:\nSection 3-709 is amended to read:\n"
    ]
    assert all(u["section"] is None for u in ing.split_sections(res, "session-laws"))


def test_lowercase_sec_label_opens_a_section_only_as_the_number_due():
    """2000 ch 135 p. 872: "sec. 10. Title 34, Arizona Revised Statutes, is amended ..." was swallowed by section 9."""
    real = (
        "sec. 10. Title 34, Arizona Revised Statutes, is amended effective on August 15, 2000 by -» chapter 6, to read: "
        "adding chap CHAPTER 6 ARCHITECT SERVICES, CONSTRUCTION SERVICES, ENGINEER SERVICES AND LANDSCAPE ARCHITECT SERVICES\n"
    )
    body = (
        "".join(_stat(i) for i in range(1, 10))
        + "the competition may be conducted of the American institute of architects.\n\n"
        + real
    )
    got = ing.split_sections([_ACT_HEAD + body], "session-laws")
    assert [u["section"] for u in got][-2:] == ["9", "10"]
    assert got[-1]["lines"][0].startswith("Sec. 10. Title 34")
    # a lowercase label out of sequence (quoted or wrapped text) stays inside the section
    body = "".join(_stat(i) for i in range(1, 10)) + "sec. 3. Title 34, Arizona Revised Statutes, is amended to read:\n"
    assert [u["section"] for u in ing.split_sections([_ACT_HEAD + body], "session-laws")][-1] == "9"
    # a lowercase wrapped citation (comma, lowercase text) is no heading
    body = "".join(_stat(i) for i in range(1, 10)) + "sec. 10, subsection B, is repealed.\n"
    assert [u["section"] for u in ing.split_sections([_ACT_HEAD + body], "session-laws")][-1] == "9"


def _act1913(head: str, bill: str, approved: str = "Approved March 28, 1913.") -> str:
    return (
        f"{head}\n{bill}\nAN ACT\n\nTo Provide for the Object of {head.title()} {bill}.\n\nBe it Enacted by the Legislature of the State of Arizona:\n\n"
        f"Sec. 1. That the sum be appropriated.\n\nSec. 2. This act shall take effect.\n\n{approved}\n\n"
    )


def test_printed_chapter_numbers_that_jump_are_kept():
    # 1913 2nd special session pp. 34-44 (volume 20954): the book prints 23, then "CHAPTER £1." (51), 52, 53, 54, 59, 70, 71
    pages = [
        _act1913("CHAPTER 22.", "(H. B. No. 40.)") + _act1913("CHAPTER 23.", "(S. B. No. 81.)"),
        _act1913("CHAPTER £1.", "(S. B. No. 59.)", "Approved April 3, 1913.")
        + _act1913("CHAPTER 52.", "(H. B. No. 72.)")
        + _act1913("CHAPTER 53.", "(H. B. No. 80.)")
        + _act1913("CHAPTER 54.", "(H. B. No. 81.)")
        + _act1913("CHAPTER 59", "(H. B. No. 90.)")
        + _act1913("CHAPTER 70.", "(S. B. No. 3.)")
        + _act1913("CHAPTER 71.", "(H. B. No. 104.)"),
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u.get("chapter_raw"), u.get("chapter_inferred")) for u in units if u["section"] is None] == [
        ("22", None, None),
        ("23", None, None),
        ("51", "£1", None),
        ("52", None, None),
        ("53", None, None),
        ("54", None, None),
        ("59", None, None),  # not "repaired" to 55, one edit away: 70 follows
        ("70", None, None),
        ("71", None, None),
    ]


def test_printed_chapter_numbers_that_jump_after_a_short_run_are_kept():
    # 1913 3rd special session pp. 13-27 (volume 252872): 1, 2, 3, then 39, 40, 50, 59
    heads = [("CHAPTER 1.", "(S. B. No. 2.)"), ("CHAPTER 2.", "(H. B. No. 26.)"), ("CHAPTER 3.", "(H. B. No. 32.)")]
    heads += [("CHAPTER 39.", "(S. B. No. 72.)"), ("CHAPTER 40.", "(H. B. No. 3.)"), ("CHAPTER 50.", "(H. B. No. 9.)")]
    heads += [("CHAPTER 59.", "(S. B. No. 11.)"), ("CHAPTER 62.", "(S. B. No. 14.)")]
    units = ing.split_sections(["".join(_act1913(h, b) for h, b in heads)], "session-laws")
    assert [u["chapter"] for u in units if u["section"] is None] == ["1", "2", "3", "39", "40", "50", "59", "62"]
    assert not any(u.get("chapter_inferred") for u in units)


def test_ocr_noise_that_adds_a_digit_is_not_a_printed_jump():
    # 1929 (9th legislature) "CHAPTER 381." and "CHAPTER 382." for 31 and 32; chapter 33 follows. 1923 (6th) prints
    # 32 and 33 as "CHAPTER 382." and "CHAPTER 388.". The numbers after the noise fall back, so it is not the book's.
    for noise in (["CHAPTER 381.", "CHAPTER 382."], ["CHAPTER 382.", "CHAPTER 388."]):
        first = int(noise[0][8:10]) - 1
        heads = [f"CHAPTER {first}."] + noise + [f"CHAPTER {first + 3}."]
        units = ing.split_sections(["".join(_act1913(h, "(H. B. No. 1.)") for h in heads)], "session-laws")
        got = [u["chapter"] for u in units if u["section"] is None]
        assert got == [str(first + i) for i in range(4)], (noise, got)


def test_a_last_chapter_that_jumps_is_not_trusted():
    # nothing after it confirms the number: "CHAPTER 1385" for 135 at the end of a volume stays inferred
    heads = ["CHAPTER 133.", "CHAPTER 134.", "CHAPTER 1385"]
    units = ing.split_sections(["".join(_act1913(h, "(H. B. No. 1.)") for h in heads)], "session-laws")
    assert [u["chapter"] for u in units if u["section"] is None] == ["133", "134", "135"]


def test_a_chapter_quoted_by_a_referred_measure_is_not_a_printed_jump():
    # 1928 6th special session p. 15 (volume 252881): a measure on the ballot reprints "CHAPTER 41." of an earlier
    # session; later measures reprint chapters 45 and 85, so the numbering after it rises, but no act of the session is open
    pages = [
        _act1913("CHAPTER 3.", "(S. B. No. 3.)")
        + "(On Official Ballot Nos. 314-315)\nREFERRED BY THE LEGISLATURE\n"
        + _act1913("CHAPTER 41.", "(H. B. No. 41.)")
        + _act1913("CHAPTER 45.", "(H. B. No. 7.)")
    ]
    units = ing.split_sections(pages, "session-laws")
    assert "41" not in [u["chapter"] for u in units if u["section"] is None]


def test_a_mangled_heading_that_jumps_is_kept_when_the_numbering_after_it_rises():
    # the heading of 51 read past recognition ("CHAPTFR 51."), so the act is found by its enacting clause; its
    # printed number holds because 52 follows, as in the 1913 2nd special session
    pages = [
        _act1913("CHAPTER 23.", "(S. B. No. 81.)")
        + _act1913("CHAPTFR 51.", "(S. B. No. 59.)", "Approved April 3, 1913.")
        + _act1913("CHAPTER 52.", "(H. B. No. 72.)")
    ]
    units = ing.split_sections(pages, "session-laws")
    assert [(u["chapter"], u.get("chapter_inferred")) for u in units if u["section"] is None] == [
        ("23", None),
        ("51", True),
        ("52", None),
    ]
    # with nothing after it the number is not trusted and the act takes the next number due
    units = ing.split_sections([pages[0].split("CHAPTER 52.")[0]], "session-laws")
    assert [u["chapter"] for u in units if u["section"] is None] == ["23", "24"]


def _veto_1935_pages(bill_line: str = "(House Bill No. 194)", letter_bill: str = "House Bill No. 194") -> list[str]:
    """Laws 1935, pp. 556-558, abridged: chapter 107 ends, the Governor's letter returns House Bill No. 194 "bearing
    my veto", and the bill follows with no chapter number (its section 1430 was referred to the people)."""
    return [
        "CHAPTER 107 (House Bill No. 217)\nAN ACT\nMAKING APPROPRIATIONS FOR THE VARIOUS DEPARTMENTS OF STATE.\n"
        "Be It Enacted by the Legislature of the State of Arizona:\nSection 1. Appropriations.\n"
        "Section 5. If any section, subsection, sentence,\nclause or phrase of this act is for any reason held\n"
        "to be unconstitutional.\nApproved March 29, 1985.\n",
        "LAWS OF ARIZONA 497\nBENJAMIN B. MOEUR H. H. HOTCHKISS\nGovernor Secretary\nEXECUTIVE OFFICE\nState House\n"
        f"Phoenix, Arizona\nMarch 30, 1935\nDear Mr. Kerby:\nI am herewith handing you {letter_bill}\nbearing my veto.\n"
        "This bill relates to workmen’s compensation in-\nsurance.\nSincerely yours,\nB. B. MOEUR,\nGovernor.\n",
        f"498 LAWS OF ARIZONA\n{bill_line}\nAN ACT\nRELATING TO WORKMEN’S COMPENSATION\nINSURANCE, AND AMENDING SECTIONS\n"
        "1412, 1413, REVISED CODE OF 1928.\nBe It Enacted by the Legislature of the State of Arizona:\n"
        "Section 1. Sec. 1412, Revised Code of 1928, is hereby amended to read as follows:\n"
        "Sec. 2. Sec. 1413, Revised Code of 1928, is hereby amended to read as follows:\n",
    ]


def test_a_bill_printed_after_the_governors_letter_returning_it_with_a_veto_is_vetoed_not_a_chapter():
    """Laws 1935 p. 557-558: no CHAPTER line, so the enacting clause used to make House Bill No. 194 "chapter 108",
    an enacted act with 20 amendments. The letter just above returns that same bill "bearing my veto"."""
    from azlex_tools.ocr.azmemory_ingest import split_sections

    units = split_sections(_veto_1935_pages(), "session-laws", None, [], [])
    got = [(u["chapter"], u["section"], u.get("vetoed", False), u.get("chapter_inferred", False)) for u in units]
    assert got == [
        ("107", None, False, False),
        ("107", "1", False, False),
        ("107", "5", False, False),
        ("HB-194", None, True, False),
        ("HB-194", "1", True, False),
        ("HB-194", "2", True, False),
    ]
    assert units[3]["lines"][0] == "(House Bill No. 194)"  # the bill line heads the vetoed bill, not chapter 107
    assert not any("House Bill No. 194)" in l for u in units[:3] for l in u["lines"])


def test_a_bill_after_a_veto_letter_for_another_bill_or_after_no_letter_is_still_the_next_chapter():
    """The letter must return the bill that follows: another bill's veto, or none (a referred bill printed without a
    chapter number), leaves the sequence's inferred chapter as it was."""
    from azlex_tools.ocr.azmemory_ingest import split_sections

    for pages in (
        _veto_1935_pages(letter_bill="House Bill No. 195"),
        _veto_1935_pages(letter_bill="Senate Bill No. 194"),
        [_veto_1935_pages()[0], _veto_1935_pages()[2]],
    ):
        units = split_sections(pages, "session-laws", None, [], [])
        assert [
            (u["chapter"], u.get("vetoed", False), u.get("chapter_inferred", False)) for u in units if u["section"] is None
        ] == [
            ("107", False, False),
            ("108", False, True),
        ]


def test_an_item_veto_letter_before_a_numbered_chapter_changes_nothing():
    """Laws 1931 ch. 113: the Governor's letter vetoes items of Senate Bill 152, a signed act with its own CHAPTER line."""
    from azlex_tools.ocr.azmemory_ingest import split_sections

    pages = [
        "Dear Mr. Secretary:\nI disapprove and veto the following item in\nSubdivision 69 of Section 1 of said Senate Bill\n152.\n",
        "CHAPTER 113\n(Senate Bill No. 152)\nAN ACT\nMAKING APPROPRIATIONS.\n"
        "Be It Enacted by the Legislature of the State of Arizona:\nSection 1. Appropriations.\n",
    ]
    units = split_sections(pages, "session-laws", None, [], [])
    assert [(u["chapter"], u.get("vetoed", False)) for u in units] == [("113", False), ("113", False)]


def test_an_act_with_its_chapter_line_lost_after_a_vetoed_bill_is_the_next_chapter():
    """After 1935's vetoed House Bill No. 194 the running chapter is "HB-194": a signed act whose CHAPTER line is lost
    entirely must still open the sequence's next chapter (108, from 107), not fold into the vetoed bill."""
    from azlex_tools.ocr.azmemory_ingest import split_sections

    headless = (
        "(House Bill No. 220)\nAN ACT\nRELATING TO HIGHWAYS.\nBe It Enacted by the Legislature of the State of Arizona:\n"
        "Section 1. Roads.\nSec. 2. Effective.\nApproved March 30, 1935.\n"
    )
    units = split_sections([*_veto_1935_pages(), headless], "session-laws", None, [], [])
    got = [(u["chapter"], u["section"], u.get("vetoed", False), u.get("chapter_inferred", False)) for u in units]
    assert got == [
        ("107", None, False, False),
        ("107", "1", False, False),
        ("107", "5", False, False),
        ("HB-194", None, True, False),
        ("HB-194", "1", True, False),
        ("HB-194", "2", True, False),
        ("108", None, False, True),
        ("108", "1", False, True),
        ("108", "2", False, True),
    ]
    assert units[6]["lines"][0] == "AN ACT"  # its bill line stays above the cut, as for any inferred chapter
    assert not any("Roads." in l for u in units[3:6] for l in u["lines"])


def test_under_bills_vetoed_a_vetoed_bill_whose_bill_line_is_lost_stays_with_the_vetoed_bills():
    """Laws 1939-1971 print the vetoed bills one after another under BILLS VETOED: an act there whose bill line the OCR
    lost is not numbered as the next chapter (the BILLS VETOED path is unchanged)."""
    from azlex_tools.ocr.azmemory_ingest import split_sections

    pages = [
        "CHAPTER 1\n(House Bill No. 2)\nAN ACT\nRELATING TO ROADS.\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. Roads.\n",
        "BILLS VETOED\nBY THE\nGOVERNOR\n",
        "HOUSE BILL NO. 1\nAN ACT\nRELATING TO PUBLIC HEALTH.\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. Board.\n",
        "AN ACT\nRELATING TO TAXATION.\nBe it enacted by the Legislature of the State of Arizona:\nSection 1. Refunds.\n",
    ]
    units = split_sections(pages, "session-laws", None, [], [])
    assert not any(u["chapter"] == "2" for u in units)
    assert all(u.get("vetoed") for u in units if u["chapter"] != "1")


_BUDGET_LETTER_TAIL = (  # Laws 2005 vol. 2 pp. 1600-1616: the end of each FY 2006 budget veto letter opens the next page
    "In fact, if the legislature had adopted my budget with the revised revenue forecasts we all agree\n"
    "are appropriate, the state would be anticipating a more than $300 million surplus at the end of\nFY 06.\n"
    "Unfortunately, the budget you have sent me does not do these things. Instead, it offers a host of\n"
    "false choices: between paying teachers better and expanding all-day kindergarten; between tax\n"
    "cuts for businesses and a new medical school to generate the doctors we will need to\n"
    "accommodate the state's growth; and between protecting Arizona's children and paying\n"
    "immediate cash for long term capital expenses, like school construction. In truth, we can pay our\n"
    "teachers better and offer more children all-day kindergarten. We can build a new medical school\n"
    "and provide economically beneficial tax relief to our businesses. And we can invest in both the\n"
    "safety of our children and the fiscally prudent construction of new schools.\n"
    "As has become all too familiar, the legislature's budget is balanced on the backs of Arizona\n"
    "children through per capita reductions in childcare, child protective services, children's services,\n"
    "and juvenile corrections. It hurts public safety by failing to fund needed corrections officer\n"
    "salary increases or the recommendations of the Blue Ribbon Panel; and rather than ending with a\n"
    "surplus, it raids the rainy day fund. We did not have to make cuts or false choices of this nature\n"
    "two years ago when we had a billion dollar deficit, and we certainly should not make them today.\n"
    "Yours very truly,\n/s/Janet Napolitano\nGOVERNOR\nState of Arizona\nEXECUTIVE OFFICE\nMarch 21, 2005\n"
    "Dear President Bennett:\n"
)


def _marks(text: str) -> tuple[frozenset[str], frozenset[int]]:
    return ing.page_measures(text), ing.page_folios(text)


def _budget_page(bill: str, folio: str) -> str:
    return (
        _BUDGET_LETTER_TAIL
        + f"I am returning with my veto Senate Bill {bill}, along with each of the other 15 bills that are part\n"
        "of the FY 2006 budget submitted to me today by the legislature.\n" + folio
    )


def test_pages_that_open_alike_but_name_other_bills_are_not_a_rescan():
    """Laws 2005 vol. 2 pp. 778-779 (printed 1600-1601): the same budget veto letter for SB 1202 and SB 1394, each page
    opening with the end of the letter before. Their keys (the first 1500 characters) are one text; the bills differ."""
    p778, p779 = _budget_page("1202", "1600"), _budget_page("1394", "1601")
    k778, k779 = ing._page_key(p778), ing._page_key(p779)
    assert ing.duplicate_page(k778, k779)  # the keys alone match: what dropped pp. 779-794 as second scans
    assert ing.page_measures(p778) == {"SB1202"} and ing.page_measures(p779) == {"SB1394"}
    assert ing.page_folios(p778) == {1600} and ing.page_folios(p779) == {1601}
    assert not ing.duplicate_page(k778, k779, _marks(p778), _marks(p779))
    dropped: list[int] = []
    ing.split_sections([p778, p779, _budget_page("1395", "1602")], "session-laws", dropped=dropped)
    assert dropped == []


def test_teacher_pay_veto_letters_are_not_a_rescan():
    """Laws 2018 vol. 2 pp. 1273-1274 (printed 2583-2584): two letters a page in the same words, "Today I vetoed HB
    2207." / "HB 2260." then "HB 2263." / "HB 2266."."""

    def page(a: str, b: str, folio: str) -> str:
        letter = (
            "State of Arizona\nEXECUTIVE OFFICE\nApril 20, 2018\nDear Speaker Mesnard.\nToday I vetoed HB {}.\n"
            "Please, send me a budget that gives teachers a 20 percent raise by 2020 and restores\n"
            "additional assistance.\nOur teachers have earned this raise. It's time to get it done.\n"
            "Sincerely,\n/s/Douglas A. Ducey\nGovernor\nState of Arizona\ncc: The Honorable Steve Yarbrough\n"
            "The Honorable Ben Toma\nThe Honorable Michele Reagan\n"
        )
        return letter.format(a) + letter.format(b) + folio

    p1273, p1274 = page("2207", "2260", "2583"), page("2263", "2266", "2584")
    assert ing.page_measures(p1273) == {"HB2207", "HB2260"}
    assert ing.page_measures(p1274) == {"HB2263", "HB2266"}
    assert not ing.duplicate_page(ing._page_key(p1273), ing._page_key(p1274), _marks(p1273), _marks(p1274))


def test_a_rescan_naming_the_same_measure_is_still_a_rescan():
    """Laws 1991 vol. 2 pp. 753-754: one printed page scanned twice; both copies name House Concurrent Memorial 2002."""
    page = (
        "MEMORIALS AND RESOLUTIONS\n"
        "Whereas, the current twenty-five per cent federal income tax deduction for\n"
        "medical insurance costs of self-employed individuals (section 162(1) of the Inter-\n"
        "nal Revenue Code) will terminate December 31, 1991.\n"
        "Wherefore your memorialist, the House of Representatives of the State of\n"
        "Arizona, the Senate concurring, prays:\n"
        "1. That the Congress of the United States enact legislation extending a full\n"
        "deduction of medical insurance costs of self-employed individuals in computing\n"
        "federal income tax.\n"
        "Passed the House, March 31, 1991 by the following vote: 55 Ayes, 1 Nay, 2 Not Voting\n"
        "and 2 Vacancies.\n"
        "Passed the Senate, May 1, 1991 by the following vote: 28 Ayes, {} Nays, and 2 Not\nVoting.\n"
        "Filed in the Office of the Secretary of State, May 2, 1991.\n"
        "GRAND CANYON PROTECTION ACT OF 1991\nHOUSE CONCURRENT MEMORIAL 2002\n"
        "A CONCURRENT MEMORIAL URGING THE UNITED STATES CONGRESS TO PASS\n"
    )
    a, b = page.format("0"), page.format("O")  # the OCR of the two scans differs
    assert ing.page_measures(a) == ing.page_measures(b) == {"HCM2002"}
    assert ing.duplicate_page(ing._page_key(a), ing._page_key(b), _marks(a), _marks(b))
    # resolutions by name: 1951 1st special pp. 59-60, Senate Resolution No. 3 then House Resolution No. 3
    assert ing.page_measures("SENATE RESOLUTION No. 3\nA RESOLUTION") == {"SR3"}
    assert ing.page_measures("HOUSE RESOLUTION No. 3\nA RESOLUTION") == {"HR3"}
    assert ing.page_measures("HOUSE JOINT RESOLUTION NO. 2001") == {"HJR2001"}
    assert ing.page_measures("I have today vetoed Senate. Bill 1014 and am") == {"SB1014"}


def test_a_rescan_whose_ocr_misreads_the_bill_number_is_still_a_rescan():
    """Laws 2017 vol. 2 pp. 804-805: one printed page (2032) scanned twice; the second scan's OCR reads "CHAPTER 208 /
    S. B. 1520" for "CHAPTER 308 / S. B. 1526". The names differ but the page number does not."""
    page = (
        "Ch. 307, \u00a7 10 53rd LEGISLATURE\nSec. 10. Retroactivity\n"
        "Title 41, chapter 10, article 4, Arizona Revised Statutes, as added by this act\n"
        "applies retroactively to from and after December 31, 2016.\nApproved by the Governor May 12, 2017.\n"
        "Filed in the Office of the Secretary of State May 12, 2017.\nCHAPTER {}\nS. B. {}\n"
        "AN ACT AMENDING SECTIONS 42-5304 AND 49-360, ARIZONA REVISED\nSTATUTES; APPROPRIATING MONIES; RELATING TO\n"
        "Be it enacted by the Legislature of the State of Arizona:\n"
        "Section 1. Section 42-5304, Arizona Revised Statutes, is amended to read:\n"
        "The department shall separately account for monies paid under this article and\n"
        "shall deposit, pursuant to sections 35-146 and 35-147, the FIRST $1,800,000 OF net\n"
        "revenues collected under this article IN THE SAFE DRINKING WATER PROGRAM\n"
        "2032 Additions are indicated by UPPER CASE{} deletions by strikeout\n"
    )
    # the page number is printed at the start of the footer; the second scan's OCR reads its ";" as ":"
    a, b = page.format("308", "1526", ";"), page.format("208", "1520", ":")
    assert ing.page_measures(a) == {"SB1526"} and ing.page_measures(b) == {"SB1520"}
    assert ing.page_folios(a) == ing.page_folios(b) == {2032}
    assert ing.duplicate_page(ing._page_key(a), ing._page_key(b), _marks(a), _marks(b))
    # and with no page number read on one of them, the keys decide as before
    assert ing.duplicate_page(ing._page_key(a), ing._page_key(b), _marks(a), _marks(b.replace("2032", "")))


def test_page_folios_reads_the_footer_and_the_running_head_but_not_list_numbers():
    # 2003 vol. 1 pp. 542-543 (printed 506 and 507): the number at either end of the footer
    assert ing.page_folios("x\ny\n506 Additions are indicated by UPPER CASE; deletions by strikeout") == {506}
    assert ing.page_folios("x\ny\nAdditions are indicated by UPPER CASE; deletions by strikeout 507") == {507}
    # the footer can sit above a few lines of a scan's edge
    assert ing.page_folios("x\n2969 Additions are indicated by UPPER CASE; deletions by strikeout\na\nb\nc") == {2969}
    assert ing.page_folios("556 LAWS OF ARIZONA\nshortest feasible route") == {556}
    assert ing.page_folios("LAWS OF ARIZONA 439\ntext") == {439}
    # a number alone counts on the first or last line only, and not as a list number or a date's year
    assert ing.page_folios("1795\ntext\nmore") == {1795}
    assert ing.page_folios("text\n3.\nmore\n1919,") == frozenset()
    assert ing.page_folios("text\nmore\n148\nthe end") == frozenset()  # an index page's entry


def _distinct_next_page(folio: int, rest: str) -> str:
    """A page that opens as the page before it does (the section amended a second time, quoted again), then goes on."""
    words = "A. THE SAME AMENDED WORDS OF SECTION 38-738, LINE {}, AS SECTION 1 PRINTS THEM.\n"
    opening = "".join(words.format(i) for i in range(24))
    tail = "".join(f"{rest} line {i} of what follows on this printed page alone.\n" for i in range(50))
    return f"{opening}{tail}{folio} Additions are indicated by UPPER CASE; deletions by strikeout\n"


def test_the_next_printed_page_that_opens_like_the_one_before_is_kept():
    """2003 vol. 1 p. 507 (ch. 132 sec. 2 amends 38-738 a second time): its first 1,500 characters match p. 506's, so
    the key took it for a rescan; it prints the next page number and matches p. 506 line by line at 0.36."""
    a, b = _distinct_next_page(506, "Before"), _distinct_next_page(507, "After")
    ka, kb = ing._page_key(a), ing._page_key(b)
    assert ing.duplicate_page(ka, kb, _marks(a), _marks(b))  # the key and the page numbers alone: a rescan
    assert not ing.duplicate_page(ka, kb, _marks(a), _marks(b), a, b)


def test_a_rescan_whose_ocr_misreads_its_page_number_is_still_a_rescan():
    """1925 pp. 599-600: one printed page (556) scanned twice; the second scan's OCR reads "552 LAWS OF ARIZONA", but
    the two match line by line at 0.84."""
    body = "".join(f"shortest feasible route to a point on the Colorado River, line {i}\n" for i in range(40))
    a, b = f"556 LAWS OF ARIZONA\n{body}102-YES=13656\n", f"552 LAWS OF ARIZONA\n{body}102--YES=13656\n"
    assert ing.page_folios(a) == {556} and ing.page_folios(b) == {552}
    assert ing.duplicate_page(ing._page_key(a), ing._page_key(b), _marks(a), _marks(b), a, b)


def test_a_page_that_prints_another_number_but_not_the_next_is_still_a_rescan():
    """A rescan whose OCR is degraded (2017 vol. 2 p. 805 matches p. 804 line by line at only 0.30) and misreads its page
    number: the numbers are disjoint but not consecutive, so it stays a rescan however little the lines match."""
    a, b = _distinct_next_page(506, "Before"), _distinct_next_page(509, "After")
    assert ing.page_folios(b) == {509}
    assert ing.duplicate_page(ing._page_key(a), ing._page_key(b), _marks(a), _marks(b), a, b)
    # and one a page number back is no next page either
    c = _distinct_next_page(505, "After")
    assert ing.duplicate_page(ing._page_key(a), ing._page_key(c), _marks(a), _marks(c), a, c)
