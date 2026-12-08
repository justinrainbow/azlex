import json
import re
import sqlite3
from pathlib import Path

import pymupdf
import pytest

from azlex_tools import frontmatter, index
from azlex_tools.journals import journal_chapters
from azlex_tools.session_laws import bill_tables, summaries


def _pdf(tmp_path, lines, name="book.pdf"):
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=1000)  # an embedded font keeps the en dashes ("HB 2076 – Chapter 12 –")
    page.insert_htmlbox(
        page.rect + (40, 40, -40, -40), "".join(f"<p style='font-size:9px;margin:0'>{line}</p>" for line in lines)
    )
    path = tmp_path / name
    doc.save(path)
    return path


def test_the_three_header_forms(tmp_path):
    pdf = _pdf(
        tmp_path,
        [
            "HB 2076 – Chapter 12 –  department of agriculture; continuation",
            "Continues ADAG until 2021.",
            "HB 2332 (Chapter 201): NOW: postpartum health; education; advisory",
            "committee",
            "Directs the Arizona Department of Health Services (DHS) to identify",
            "materials for maternal mental health conditions.",
            "Effective: September 26, 2025",
            "Click here for bill history.",
            "HB 2945/SB 1734 (Chapter 93 E): developmental disabilities; appropriations",
            "An emergency measure that appropriates monies.",
            "amusement ride safety; administration (NOW: contractors; requirements)",
            "(H.B. 2200) – Chapter 224",
            "Classifies as a class 1 misdemeanor contracting without a license.",
            "HB 2971 (Vetoed): state buildings; management",
        ],
    )
    got = summaries.rows(pdf)
    assert [(r["bills"], r["chapter"], r["emergency"], r["title"]) for r in got] == [
        (["HB2076"], "12", False, "department of agriculture; continuation"),
        (["HB2332"], "201", False, "NOW: postpartum health; education; advisory committee"),
        (["HB2945", "SB1734"], "93", True, "developmental disabilities; appropriations"),
        (["HB2200"], "224", False, "amusement ride safety; administration (NOW: contractors; requirements)"),
    ]
    assert got[1]["text"].endswith("mental health conditions.") and got[1]["effective"] == "September 26, 2025"
    assert got[2]["text"] == "An emergency measure that appropriates monies."


def test_a_senate_entry_marked_for_a_special_session(tmp_path):
    pdf = _pdf(
        tmp_path,
        [
            "SECOND SPECIAL SESSION",
            "child safety; appropriations. (S.B. 1003) – Chapter 4",
            "Appropriates monies to the department.",
            "department of child safety. (S.B. 1001) – Chapter 1 E (Second Special Session)",
            "Establishes the Department of Child Safety.",
        ],
    )
    got = summaries.rows(pdf)
    assert [(r["chapter"], r["special"], r["title"]) for r in got] == [
        ("4", 0, "child safety; appropriations"),
        ("1", 2, "department of child safety"),
    ]


def test_entries_attach_to_the_act_of_their_chapter_and_bill(tmp_path):
    session = tmp_path / "2025" / "57th-legislature-1st-regular-session"
    session.mkdir(parents=True)
    pdf = _pdf(
        tmp_path,
        [
            "SB 1047 (Chapter 59): appropriations; named claimants",
            "Appropriates monies for claims.",
            "HB 2001 (Chapter 60): other",
            "Does something.",
        ],
    )
    book = {"chamber": "house", "url": "u", "wayback_url": None}
    (session / summaries.OUT_NAME).write_text(summaries.render([(book, summaries.rows(pdf))]))
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, path) VALUES (1, ?, 2025, 'act', '59', 'SB 1047', 'a')",
        (session.name,),
    )
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, path) VALUES (2, ?, 2025, 'act', '60', 'SB 1999', 'b')",
        (session.name,),
    )
    stats = index.index_summaries(con, tmp_path, lambda _: None)
    assert stats == {
        "entries": 2,
        "attached": 1,
        "no_act": 0,
        "bill_differs": 1,
        "vetoed": 0,
        "by_bill": 0,
        "by_bill_confirmed": 0,
    }
    assert con.execute("SELECT act_id, chamber, title, text, source_url FROM act_summaries").fetchall() == [
        (1, "house", "appropriations; named claimants", "Appropriates monies for claims.", "u")
    ]
    assert summaries.session_dir(tmp_path, "57leg", "1R") == session


def test_vetoed_bills_are_kept_for_the_governors_vetoes(tmp_path):
    pdf = _pdf(
        tmp_path,
        [
            "HB 2121 (Vetoed): SNAP; mandatory employment and training",
            "Requires the Department of Economic Security to operate a program.",
            "HB 2067 – VETOED – board of supervisors; powers",
            "Expands the powers of the board.",
            "budget unit; vacant positions; reporting (S.B. 1510) – VETOED",
            "Requires each budget unit to report its vacant positions.",
        ],
    )
    got = summaries.rows(pdf)
    assert [(r["bills"], r["chapter"], r["vetoed"], r["title"]) for r in got] == [
        (["HB2121"], None, True, "SNAP; mandatory employment and training"),
        (["HB2067"], None, True, "board of supervisors; powers"),
        (["SB1510"], None, True, "budget unit; vacant positions; reporting"),
    ]
    session = tmp_path / "2025" / "57th-legislature-1st-regular-session"
    session.mkdir(parents=True)
    (session / summaries.OUT_NAME).write_text(summaries.render([({"chamber": "senate", "url": "u"}, got)]))
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    assert index.index_summaries(con, tmp_path, lambda _: None)["vetoed"] == 3
    assert con.execute("SELECT bill, text FROM veto_summaries WHERE bill = 'SB1510'").fetchone() == (
        "SB1510",
        "Requires each budget unit to report its vacant positions.",
    )


def test_an_entry_ends_at_a_resolution_without_a_chapter_or_a_part_heading(tmp_path):
    """Laws 2023, ch. 130 ran on into S.C.R. 1015 (sent to the voters, no chapter) and the "LEGISLATION VETOED" heading."""
    pdf = _pdf(
        tmp_path,
        [
            "reviser's technical corrections; 2023 (H.B. 2689) – Chapter 130",
            "Makes annual non-substantive technical reviser's corrections.",
            "initiative; referendum; signatures; legislative districts (S.C.R. 1015)",
            "Subject to voter approval, constitutionally modifies the signature requirements.",
            "zoning ordinances; property rights; costs (H.B. 2547) – Chapter 85",
            "Requires a housing impact statement.",
            "LEGISLATION VETOED",
            "HB 2971 (Vetoed): state buildings; management",
        ],
    )
    got = summaries.rows(pdf, "senate")
    assert [(r["chapter"], r["text"]) for r in got[:2]] == [
        ("130", "Makes annual non-substantive technical reviser's corrections."),
        ("85", "Requires a housing impact statement."),
    ]
    assert got[1]["title"] == "zoning ordinances; property rights; costs"


def _amp(lines):
    """(page, line) as a book's reading gives them: a blank line between paragraphs."""
    return [(1, line) for line in lines]


def test_arizona_memory_headers_of_each_era():
    """Header lines as printed (and read by Tesseract) in the Arizona Memory Project's copies, 1973-2002."""
    cases = {
        # Senate 1973 p. 4, 1974 p. 51: no chapter; OCR's "§" for S
        "Revenue Department - (§.B. 1019)": (["SB1019"], None, False, "Revenue Department"),
        "Reversion of certain funds (H.B. 2345)": (["HB2345"], None, False, "Reversion of certain funds"),
        # Senate 1973 p. 18: the chapter inside the title
        "October Third-Grade Reading Tests - Chapter 98 (S.B. 1206)": (
            ["SB1206"],
            "98",
            False,
            "October Third-Grade Reading Tests",
        ),
        # Senate 1977
        "H.B. 2366 - Appropriations for Certain Named Claimants": (
            ["HB2366"],
            None,
            False,
            "Appropriations for Certain Named Claimants",
        ),
        # Senate 1983, 1984, 1985, 1997
        "Reversion of Appropriated Monies (H.B. 2020) CHAPTER 5": (["HB2020"], "5", False, "Reversion of Appropriated Monies"),
        "Department of Commerce (H.B. 2041) - CHAPTER 318": (["HB2041"], "318", False, "Department of Commerce"),
        "credit card interest rate (H.B. 2241) - Chapter 211": (["HB2241"], "211", False, "credit card interest rate"),
        # Senate 1998 pp. 119, 69: OCR's comma for a period
        "title 42 recodification; statutory conformity (S.B, 1018) - Chapter 1": (
            ["SB1018"],
            "1",
            False,
            "title 42 recodification; statutory conformity",
        ),
        "board of respiratory care examiners (HB, 2403) - Chapter 103": (
            ["HB2403"],
            "103",
            False,
            "board of respiratory care examiners",
        ),
        "budget stabilization fund; limit (S.B. 1153)- Chapter 199": (
            ["SB1153"],
            "199",
            False,
            "budget stabilization fund; limit",
        ),
        # House 1976, 1980, 1989, 2002
        "(HB2198 - Chapter 139)": (["HB2198"], "139", False, ""),
        "H.B. 2121 - Chapter 15 (Livestock Sanitary Board; Membership)": (
            ["HB2121"],
            "15",
            False,
            "Livestock Sanitary Board; Membership",
        ),
        "SB 1143 - Chapter 279 (E) (legal counsel; Apache and Navajo": (
            ["SB1143"],
            "279",
            True,
            "legal counsel; Apache and Navajo",
        ),
        "HB 2001 - Chapter 1 [E] - AHCCCS; state emergency medical eligibility": (
            ["HB2001"],
            "1",
            True,
            "AHCCCS; state emergency medical eligibility",
        ),
    }
    for line, want in cases.items():
        h = summaries.amp_header(line, fresh=True)
        assert h is not None, line
        assert (h["bills"], h["chapter"], h["emergency"], h["title"]) == want, line


def test_arizona_memory_sentences_are_not_headers():
    for line in [
        "HB 2144 appropriates $145,000 from the general fund in FY 1990-91",  # House 1990: the summary's first line
        "on days when school is dismissed early (S.B. 1042).",  # House 1978: a sentence naming a bill
        "HB 2017 - Chapter 87 ......... 45",  # an index page's line
    ]:
        assert summaries.amp_header(line, fresh=True) is None, line
    # mid-paragraph, a short line naming a bill is not a header (a title in sentence case starts a paragraph)
    assert summaries.amp_header("the department of revenue (S.B. 1019)", fresh=False) is None


def test_arizona_memory_entries():
    """Senate 1974 pp. 23 and 51, House 1984 p. 60: a header split over lines, running heads left out."""
    got = summaries.amp_rows(
        _amp(
            [
                "HEALTH § HUMAN RESOURCES (cont'd) page 12",
                "",
                "Reversion of certain funds (H.B. 2345)",
                "",
                "Emergency measure which provides that any unexpended and un-",
                "encumbered funds remaining from appropriations made to the Governor",
                "-56-",
                "C&M",
                "public finances; technical correction (NOW: liver disease research; U of A) (H.B. 2008) -",
                "Chapter 262",
                "Requires the Department of Health Services to withdraw $500,000.",
                "H.B. 2139 - Chapter 105 - City notices and",
                "ordinances; publication",
                "(NOW: Notices; publications)",
                "This bill provides that when notice is required by law to be given.",
            ]
        )
    )
    assert [(r["bills"], r["chapter"], r["title"]) for r in got] == [
        (["HB2345"], None, "Reversion of certain funds"),
        (["HB2008"], "262", "public finances; technical correction (NOW: liver disease research; U of A)"),
        (["HB2139"], "105", "City notices and ordinances; publication (NOW: Notices; publications)"),
    ]
    assert got[0]["text"] == (
        "Emergency measure which provides that any unexpended and unencumbered funds remaining from appropriations"
        " made to the Governor"
    )


def test_arizona_memory_entries_go_to_the_session_of_their_act(tmp_path):
    """2002's House book carries the 45th Legislature's second special session (late 2001); bills and chapters repeat
    across special sessions (S.B. 1001, chapter 1, in both the fifth and the sixth of 2002), where the book's heading
    decides."""
    reg, sp2, sp5, sp6 = (
        tmp_path / f"45th-legislature-{n}-session" for n in ("2nd-regular", "2nd-special", "5th-special", "6th-special")
    )
    sessions = [(reg, {"HB2036": "306"}), (sp2, {"HB2001": "1"}), (sp5, {"SB1001": "1"}), (sp6, {"SB1001": "1"})]

    def entry(bills, chapter, special=0):
        return {"bills": bills, "chapter": chapter, "special": special}

    assert summaries.place(entry(["HB2036"], "306"), sessions) == reg
    assert summaries.place(entry(["HB2001"], "1"), sessions) == sp2
    assert summaries.place(entry(["SB1001"], "1", special=6), sessions) == sp6
    assert summaries.place(entry(["HB2999"], "12"), sessions) == reg  # no act: the book's own session
    assert summaries.place(entry(["HB2001"], None), sessions) == reg  # a bill alone: the book's own session only


def test_an_entry_without_a_chapter_attaches_by_its_bill(tmp_path):
    session = tmp_path / "1973" / "31st-legislature-1st-regular-session"
    session.mkdir(parents=True)
    got = summaries.amp_rows(_amp(["", "Revenue Department - (S.B. 1019)", "", "Establishes a Department of Revenue."]))
    book = {"chamber": "senate", "url": "https://azmemory.azlibrary.gov/nodes/view/193264", "node": "193264"}
    (session / summaries.OUT_NAME).write_text(summaries.render([(book, got)]))
    assert "## senate · no chapter · SB1019 · page 1" in (session / summaries.OUT_NAME).read_text()
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, path) VALUES (7, ?, 1973, 'act', '138', 'SB 1019', 'a')",
        (session.name,),
    )
    assert index.index_summaries(con, tmp_path, lambda _: None)["attached"] == 1
    assert con.execute("SELECT act_id, title, source_url, matched_by FROM act_summaries").fetchone() == (
        7,
        "Revenue Department",
        "https://azmemory.azlibrary.gov/nodes/view/193264",
        "bill",
    )
    # the volume's table of acts gives chapter 138 the same bill as its heading: two readings, the link confirmed
    con.execute("DELETE FROM act_summaries")
    (session / bill_tables.OUT_NAME).write_text(
        "| chapter | bill | basis | printed | both | heading | reread |\n|---:|---|---|---|---|---|---|\n"
        "| 138 | SB1019 | heading | SB1019 |  | SB1019 |  |\n"
    )
    assert index.index_summaries(con, tmp_path, lambda _: None)["by_bill_confirmed"] == 1
    assert con.execute("SELECT matched_by FROM act_summaries").fetchone() == ("bill, confirmed",)


def test_arizona_memory_books_from_the_manifest(tmp_path):
    manifest = tmp_path / "m.tsv"
    rows = [
        ("1973", "legislative summary", "1973, AZ Senate Legislative Summary, Thirty-First Leg, First RS", "193264"),
        ("1987", "legislative summary", "1987, Key Bill Summary", "329491"),
        ("2002", "legislative summary", "2002, AZ House Summary of Legislation, Forty-Fifth Leg Fifth and Sixth SS", "321804"),
        ("2004", "legislative summary", "2004, AZ House Summary of Legislation, Forty-Sixth Leg, Second RS", "193623"),
        ("1990", "journal", "1990, House Journal", "1"),
    ]
    manifest.write_text(
        "priority\tyear\tkind\ttitle\tnode_id\turl\tnote\n"
        + "".join(f"\t{y}\t{k}\t{t}\t{n}\thttps://azmemory.azlibrary.gov/nodes/view/{n}\t\n" for y, k, t, n in rows)
    )
    got = summaries.amp_books(manifest)
    assert [(b["node"], b["chamber"], b["year"], b["specials"]) for b in got] == [
        ("193264", "senate", 1973, []),
        ("321804", "house", 2002, [5, 6]),
    ]


def test_arizona_memory_vetoed_bills():
    """House 1992 p. 350 ("VETOED BILLS"), Senate 1977 and 1985: kept for the governor's vetoes."""
    for line, want in {
        "HB 2075 - VETOED (*home schoolers; required testing)": (["HB2075"], "home schoolers; required testing"),
        "Limitation on Distribution of Annual Reports (S.B. 1073) VETOED": (
            ["SB1073"],
            "Limitation on Distribution of Annual Reports",
        ),
        "standard form contracts; presumptions (H.B. 2169) - VETOED": (["HB2169"], "standard form contracts; presumptions"),
    }.items():
        h = summaries.amp_header(line)
        assert h is not None and h["vetoed"] and h["chapter"] is None, line
        assert (h["bills"], h["title"]) == want, line
    got = summaries.amp_rows(
        _amp(
            [
                "VETOED BILLS",
                "",
                "Insurance; Selection of Officers (H.B. 2317)",
                "",
                "Would have required the director to select the officers.",
                "LEGISLATION ENACTED",
                "",
                "Barbers; Registered Apprentices; Fees (H.B. 2134)",
                "",
                "Raises the fees.",
            ]
        )
    )
    assert [(r["bills"], r["vetoed"]) for r in got] == [(["HB2317"], True), (["HB2134"], False)]


def test_arizona_memory_header_with_its_chapter_unread():
    """House 1989: OCR lost the word "Chapter" (and with it the number's reliability); the bill is kept."""
    h = summaries.amp_header("HB 2112 - C ter 26 (E schools; excess liability costs")
    assert h is not None and h["chapter"] is None and h.get("chapter_unread")
    assert (h["bills"], h["title"]) == (["HB2112"], "schools; excess liability costs")
    # an appropriations table's line: no chapter, read or unread, so a book of chapters leaves it out (amp_main)
    h = summaries.amp_header("HB 2103 - Supplementals ($64,626,286)")
    assert h is None or (h["chapter"] is None and not h.get("chapter_unread") and not h.get("vetoed"))


def test_arizona_memory_ocr_damage_around_the_bill():
    """Headers as Tesseract read them: House 1990-99 and Senate 1992-99 (each line as printed on its page)."""
    cases = {
        '"HB 2446 - Chapter 29 (helper dogs)': (["HB2446"], "29", "helper dogs"),  # House 1994 p. 242
        "~ HB 2036 - Chapter 320 (ASRS; omnibus revisions)": (["HB2036"], "320", "ASRS; omnibus revisions"),
        "HB 2024 = Chapter 243 (month for tax sales)": (["HB2024"], "243", "month for tax sales"),  # House 1990 p. 303
        "HB 2327 Chapter 198 (recovery care centers)": (["HB2327"], "198", "recovery care centers"),
        "HB 2168 . Chap ter 89 ( school fees; postsecondary education)": (
            ["HB2168"],
            "89",
            "school fees; postsecondary education",
        ),
        "B 2051 - Chapter 254 - board of dental examiners": (["HB2051"], "254", "board of dental examiners"),
        "2439 - Chapter 341 - postsecondary education voucher ram": (
            ["HB2439"],
            "341",
            "postsecondary education voucher ram",
        ),
        "property tax; listing by assessor {4.B. 2106) - Chapter 187": (
            ["HB2106"],
            "187",
            "property tax; listing by assessor",
        ),
        "state employees; ethics training (H.B. 2114} - Chapter 235": (["HB2114"], "235", "state employees; ethics training"),
        "(HLB_ 2041) - Chapter 112": (["HB2041"], "112", ""),
        "1047) - Chapter 213": (["SB1047"], "213", ""),
        "HUREF:; highway fund; DPS distribution (H.B. 2032) - Chapter 244 - LINE ITEM VETO": (
            ["HB2032"],
            "244",
            "HUREF:; highway fund; DPS distribution (line-item veto)",
        ),
    }
    for line, want in cases.items():
        h = summaries.amp_header(line)
        assert h is not None, line
        assert (h["bills"], h["chapter"], h["title"]) == want, line
    h = summaries.amp_header("tax relief and fiscal control (H.B. 2007) - First Special Session - Chapter 5")
    assert h is not None and (h["bills"], h["chapter"], h["special"]) == (["HB2007"], "5", 1)


def test_arizona_memory_senate_title_on_the_lines_before():
    """Senate 1992 p. 232 and 1999 p. 77: the header's title begins on the line before; the chapter on the line after."""
    got = summaries.amp_rows(
        _amp(
            [
                "Raises the fees.",
                "(NOW: Use fuels: regulation; taxes) (H.B. 2170) -",
                "Chapter 332",
                "Changes the use fuel tax.",
                "transportation; tax collection (NOW: tax increment financing; repeal) (H.B. 2026) - Chapter",
                "165",
                "Repeals tax increment financing.",
            ]
        )
    )
    assert [(r["bills"], r["chapter"], r["title"]) for r in got] == [
        (["HB2170"], "332", "NOW: Use fuels: regulation; taxes"),
        (["HB2026"], "165", "transportation; tax collection (NOW: tax increment financing; repeal)"),
    ]


def test_arizona_memory_an_unclosed_parenthesis_does_not_swallow_the_page():
    got = summaries.amp_rows(
        _amp(
            [
                "",
                "Probate Code (S.B. 1001",
                "",
                "Adopts the uniform probate code (with revisions.",
                "",
                "Commercial Vehicle Weight (S.B. 1183)",
                "",
                "Replaces the unladen weight fee.",
            ]
        )
    )
    assert [r["bills"] for r in got][-1] == ["SB1183"]


def test_arizona_memory_title_on_the_line_after_the_header():
    """House 1997 p. 47: the title under the header; Senate 1989 p. 127: a bracket's leftovers."""
    got = summaries.amp_rows(
        _amp(
            [
                "SB 1210 - Chapter 93",
                "charitable gift annuities; insurance",
                "",
                "SB 1210 adds a new section to the statutes relating to insurance.",
                "Sexual assault; life imprisonment (}4.B. 2002) - Chapter 199",
                "",
                "An emergency measure prescribing life imprisonment.",
            ]
        )
    )
    assert [(r["bills"], r["chapter"], r["title"]) for r in got] == [
        (["SB1210"], "93", "charitable gift annuities; insurance"),
        (["HB2002"], "199", "Sexual assault; life imprisonment"),
    ]
    assert got[0]["text"] == "SB 1210 adds a new section to the statutes relating to insurance."


def test_a_senate_header_whose_bill_breaks_over_two_lines(tmp_path):
    """2010 Senate p. 40: the header's bill breaks after "(S.B."; without the join, chapter 144's summary ran into the
    entry before."""
    pdf = _pdf(
        tmp_path,
        [
            "ASRS; amendments (NOW: improvement districts; financing) (S.B. 1083) – Chapter 298",
            "Allows the governing board of a community facilities district to establish a reserve fund.",
            "technical correction; guardians (NOW: subdividers; public reports; internet advertisement) (S.B.",
            "1136) – Chapter 144",
            "Requires a subdivider to include a disclosure on an advertisement.",
            "technical correction; liquor suppliers (NOW: park models; rights when selling) (S.B. 1146) – Chapter",
            "107",
            "Allows a tenant to display a for sale or open house sign.",
        ],
    )
    got = summaries.rows(pdf, "senate")
    assert [(r["bills"], r["chapter"]) for r in got] == [(["SB1083"], "298"), (["SB1136"], "144"), (["SB1146"], "107")]
    assert got[0]["text"] == "Allows the governing board of a community facilities district to establish a reserve fund."
    assert got[1]["title"] == "technical correction; guardians (NOW: subdividers; public reports; internet advertisement)"


def test_a_vetoed_bills_heading_in_mixed_case_ends_the_entry(tmp_path):
    """2024 House p. 105: "Vetoed Bills" ran into chapter 165's summary."""
    pdf = _pdf(
        tmp_path,
        [
            "SB 1345 (Chapter 165): Arizona power authority; continuation",
            "Continues, retroactive to July 1, 2024, the Arizona Power Authority for eight years",
            "until July 1, 2032.",
            "Effective: September 14, 2024",
            "Click here for bill history.",
            "Vetoed Bills",
            "HB 2002 (Vetoed): power plants; transmission lines; definition",
            "Would have defined power plants.",
        ],
    )
    got = summaries.rows(pdf, "house")
    assert (
        got[0]["text"]
        == "Continues, retroactive to July 1, 2024, the Arizona Power Authority for eight years until July 1, 2032."
    )
    assert got[1]["vetoed"] and got[1]["bills"] == ["HB2002"]


def test_a_senate_title_begun_after_a_committee_s_chair(tmp_path):
    """2010 Senate p. 41: a committee's chair line ends the entry before; the next title's first line, above its bill,
    is still that title's."""
    pdf = _pdf(
        tmp_path,
        [
            "consultants; foreclosure (S.B. 1040) – Chapter 97",
            "Regulates foreclosure consultants.",
            "Senator Jack Harper, Chairman",
            "vehicle equipment; inspections; farm implements (NOW: farm implements; vehicle equipment;",
            "inspections) (H.B. 2477) – Chapter 100",
            "Exempts farm implements from vehicle equipment inspections.",
        ],
    )
    got = summaries.rows(pdf, "senate")
    assert [(r["chapter"], r["title"], r["text"]) for r in got] == [
        ("97", "consultants; foreclosure", "Regulates foreclosure consultants."),
        (
            "100",
            "vehicle equipment; inspections; farm implements (NOW: farm implements; vehicle equipment; inspections)",
            "Exempts farm implements from vehicle equipment inspections.",
        ),
    ]


def test_a_senate_title_begun_after_a_see_committee_stub(tmp_path):
    """2010 Senate p. 10: an entry under another committee's heading is a stub ("SEE ... COMMITTEE."); the line after
    it begins the next header's title."""
    pdf = _pdf(
        tmp_path,
        [
            "research tax credit; transferable; refundable (NOW: tourism; TPT distribution; reinstatement) (H.B. 2243) – Chapter 128",
            "SEE COMMERCE & ECONOMIC DEVELOPMENT COMMITTEE.",
            "government transparency; political subdivisions (NOW: political subdivisions; government",
            "transparency (H.B. 2282) – Chapter 288",
            "Makes changes to the statutes governing the reporting of revenues.",
        ],
    )
    got = summaries.rows(pdf, "senate")
    assert [(r["chapter"], r["title"]) for r in got] == [
        ("288", "government transparency; political subdivisions (NOW: political subdivisions; government transparency")
    ]


def test_arizona_memory_a_part_of_vetoes_ends_at_the_next_heading_and_is_the_regular_session_s():
    """1991 Senate pp. 35-69: a committee's special-session part, its "VETOES", then "COMMITTEES AND BOARDS" (study
    committees, not vetoes)."""
    got = summaries.amp_rows(
        _amp(
            [
                "FIRST SPECIAL SESSION",
                "",
                "Lottery; amendments (S.B. 1001) - Chapter 1",
                "",
                "Amends the lottery.",
                "VETOES",
                "",
                "Cigarettes; delivery sales (S.B. 1305) - VETOED",
                "",
                "Would have regulated delivery sales.",
                "COMMITTEES AND BOARDS",
                "",
                "Study committee; school districts consolidation (H.B. 2041)",
                "",
                "NAME: Joint legislative study committee on school district consolidation.",
            ]
        )
    )
    assert [(r["bills"], r["vetoed"], r["special"]) for r in got] == [
        (["SB1001"], False, 1),
        (["SB1305"], True, 0),
        (["HB2041"], False, 0),
    ]


def test_arizona_memory_a_resolution_in_a_part_of_vetoes_is_no_veto():
    """2000 House: resolutions after the vetoed bills; a joint resolution, which the governor can veto, still is one."""
    got = summaries.amp_rows(
        _amp(
            [
                "VETOED BILLS",
                "",
                "Diamondbacks accomplishments (H.R. 2001)",
                "",
                "Commends the Arizona Diamondbacks.",
                "",
                "Tax limits; constitutional amendment (H.J.R. 2004)",
                "",
                "Would have referred a tax limit to the voters.",
            ]
        )
    )
    assert [(r["bills"], r["vetoed"]) for r in got] == [(["HR2001"], False), (["HJR2004"], True)]


def test_arizona_memory_a_special_session_heading_is_the_book_s_own_legislature_s(tmp_path):
    """1999 House (193618): the 43rd Legislature's fifth special session, then the 44th's first, whose heading OCR
    reads after a speck ("~ FIRST SPECIAL SESSION", p. 62); the 44th's S.B. 1001, chapter 1, and its vetoed H.B. 2005
    are the first special session's, though the 43rd's fifth has an S.B. 1001, chapter 1, too."""
    got = summaries.amp_rows(
        _amp(
            [
                "FIFTH SPECIAL SESSION",
                "",
                "SB 1001 - Chapter 1 (Students FIRST)",
                "",
                "Revises school capital funding.",
                "FORTY-FOURTH LEGISLATURE",
                "~ FIRST SPECIAL SESSION",
                "",
                "HB 2005 - VETOED (omnibus budget reconciliation; health)",
                "",
                "Would have made the health changes of the budget.",
                "",
                "SB 1001 - Chapter 1 (general appropriations act)",
                "",
                "Appropriates the state's monies for FY 1999-00.",
            ]
        )
    )
    assert [(r["bills"], r["special"], r["vetoed"]) for r in got] == [
        (["SB1001"], 5, False),
        (["HB2005"], 1, True),
        (["SB1001"], 1, False),
    ]
    reg, sp1, sp2, old1, old5 = (
        tmp_path / f"{leg}-legislature-{n}-session"
        for leg, n in (
            ("44th", "1st-regular"),
            ("44th", "1st-special"),
            ("44th", "2nd-special"),
            ("43rd", "1st-special"),
            ("43rd", "5th-special"),
        )
    )
    sessions = [(reg, {}), (sp1, {"SB1001": "1"}), (sp2, {"SB1001": "1"}), (old1, {"HB2005": "1"}), (old5, {"SB1001": "1"})]
    assert [summaries.place(r, sessions) for r in got] == [old5, sp1, sp1]


def test_an_entry_matched_by_its_bill_is_confirmed_by_the_journals(tmp_path):
    """No table of acts row for the chapter, but the journals' histories of bills give chapter 138 SB 1019."""
    session = tmp_path / "1973" / "31st-legislature-1st-regular-session"
    session.mkdir(parents=True)
    got = summaries.amp_rows(_amp(["", "Revenue Department - (S.B. 1019)", "", "Establishes a Department of Revenue."]))
    book = {"chamber": "senate", "url": "https://azmemory.azlibrary.gov/nodes/view/193264", "node": "193264"}
    (session / summaries.OUT_NAME).write_text(summaries.render([(book, got)]))
    (session / journal_chapters.OUT_NAME).write_text(
        journal_chapters.render(session.name, 1973, {138: [{"bill": "SB1019", "journal": "senate", "node": "1", "page": 9}]}, [])
    )
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, bill, path) VALUES (7, ?, 1973, 'act', '138', 'SB1019', 'a')",
        (session.name,),
    )
    assert index.index_summaries(con, tmp_path, lambda _: None)["by_bill_confirmed"] == 1
    assert con.execute("SELECT matched_by FROM act_summaries").fetchone() == ("bill, confirmed",)


def test_a_special_session_heading_in_figures_holds_to_the_end_of_its_page(tmp_path):
    """2021 House (Arizona Memory node 257326): a committee's index page and its last entry carry "1st Special Session";
    the heading is not a part of the book, so the next page's entries are the regular session's again."""
    doc = pymupdf.open()
    for lines in (
        ["1st Special Session", "HB 2001", "1", "appropriations; fire suppression"],  # the committee's index page
        ["HB 2033/SB 1367 (Chapter 20): wildfire; mitigation", "Requires a plan."],
        ["1st Special Session", "HB 2001/SB 1001 (Chapter 1): appropriations; fire suppression", "Appropriates monies."],
        ["HB 2129 (Chapter 255): rodeo special plates", "Establishes the Rodeo Special Plate."],
    ):
        page = doc.new_page(width=612, height=1000)
        page.insert_htmlbox(page.rect + (40, 40, -40, -40), "".join(f"<p style='font-size:9px'>{x}</p>" for x in lines))
    doc.save(tmp_path / "book.pdf")
    got = summaries.rows(tmp_path / "book.pdf", "house")
    assert [(r["chapter"], r["special"]) for r in got] == [("20", 0), ("1", 1), ("255", 0)]


BOOK_2021_HOUSE = Path(__file__).resolve().parent.parent / "data/research/azmemory_downloads/summaries/257326.pdf"
FEED = Path(__file__).resolve().parent.parent / "data/summaries/summaries.azmemory.jsonl"


def test_the_arizona_memory_feed_names_the_2021_house_book():
    """The tracked feed read after azleg.gov's: its record replaces azleg.gov's 2021 House book (a broken text layer)
    and cites the Arizona Memory node, which render() puts in the file's front matter."""
    (rec,) = [json.loads(line) for line in FEED.read_text().splitlines() if line.strip()]
    assert (rec["legislature"], rec["session"], rec["chamber"], rec["node"]) == ("55leg", "1R", "house", "257326")
    assert rec["url"] == "https://azmemory.azlibrary.gov/nodes/view/257326" and rec["wayback_url"] is None
    assert Path(rec["pdf"]).name == BOOK_2021_HOUSE.name
    fm, _ = frontmatter.load(summaries.render([(rec, [])]))
    assert fm["house_url"] == rec["url"] and fm["house_node"] == "257326"


@pytest.mark.skipif(not BOOK_2021_HOUSE.exists(), reason="no Arizona Memory download of node 257326 (data/research)")
def test_the_2021_house_book_from_arizona_memory_reads_clean():
    """azleg.gov's copy of this book has a text layer spaced letter by letter ("S TATE OF A RIZONA"); the State Library's
    reads clean: 475 entries, chapter 373 is HB 2123, and the fire suppression act is the 1st special session's."""
    got = summaries.rows(BOOK_2021_HOUSE, "house")
    assert len(got) == 475 and sum(r["vetoed"] for r in got) == 28
    (hb2123,) = [r for r in got if r["chapter"] == "373" and not r["special"]]
    assert hb2123["bills"] == ["HB2123"] and hb2123["title"] == "NOW: school discipline; pupils; suspensions; expulsions"
    assert hb2123["text"].startswith("Allows a school district or charter schools to suspend or expel a student")
    assert not re.search(r"\b[A-Z] [A-Z]{3,}", hb2123["text"])  # no "S TATE"
    assert [(r["chapter"], r["bills"]) for r in got if r["special"]] == [("1", ["HB2001", "SB1001"])]


def test_a_committee_s_name_before_its_chair_is_not_the_entry_s_text(tmp_path):
    """2021 House p. 129: "Transportation" heads the next committee's part, on the line before its chair; it ran onto
    the end of the entry before. A "SEE ... COMMITTEE." stub left with only that name is no entry (2008 Senate p. 52)."""
    pdf = _pdf(
        tmp_path,
        [
            "SB 1442/HB 2440 (Chapter 44): hazardous vegetation removal; state forester",
            "Authorizes the State Forester to remove hazardous vegetation.",
            "Transportation",
            "Representative Frank Carroll, Chairman",
            "HB 2129 (Chapter 255): rodeo special plates",
            "Establishes the Rodeo Special Plate and Fund.",
        ],
    )
    got = summaries.rows(pdf, "house")
    assert [r["text"] for r in got] == [
        "Authorizes the State Forester to remove hazardous vegetation.",
        "Establishes the Rodeo Special Plate and Fund.",
    ]


def test_a_senate_book_s_special_sessions_with_their_marks_broken(tmp_path):
    """2009 Senate: the mark breaks over two lines ("(First Special" / "Session)"), the header's chapter is damaged
    ("Chapter12", "– 3 E", a space before the parenthesis), the bill and a veto break too. Unread, the special
    sessions' budget entries fell to the regular session and its bills agreed 0.947, under the bar."""
    pdf = _pdf(
        tmp_path,
        [
            "FIRST SPECIAL SESSION",
            "budget reductions and transfers; 2008-2009 – (S.B. 1001/H.B. 2001) – Chapter 1 (First Special",
            "Session)",
            "Reduces state General Fund operating expenses.",
            "THIRD SPECIAL SESSION",
            "K-12 education; budget reconciliation (H.B. 2002/S.B. 1016 ) – Chapter 2 E (Third Special Session)",
            "An emergency measure that makes changes.",
            "health and welfare; budget reconciliation (H.B. 2003/S.B. 1014) – 3 E (Third Special Session)",
            "An emergency measure for health.",
            "K-12; budget reconciliation (H.B. 2011/S.B.1027) – Chapter12 LIVS (Third Special Session)",
            "Makes changes relating to K-12 education.",
            "mail ballot elections; technical corrections (NOW: higher education; budget reconciliation) (H.B.",
            "2012/ S.B. 1022) – Chapter 9 (Third Special Session)",
            "Makes changes relating to higher education.",
            "technical correction; state highways (NOW: state properties; trailer) (H.B. 2646 / S.B. 1474) –",
            "VETOED",
            "Conditioned on the enactment of S.B. 1031.",
            "biomedical research commission; continuation (S.B. 1100) – Chapter 55",
            "Continues the commission.",
        ],
    )
    got = summaries.rows(pdf, "senate")
    assert [(r["chapter"], r["special"], r["bills"][0], r["vetoed"]) for r in got] == [
        ("1", 1, "SB1001", False),
        ("2", 3, "HB2002", False),
        ("3", 3, "HB2003", False),
        ("12", 3, "HB2011", False),
        ("9", 3, "HB2012", False),
        (None, 0, "HB2646", True),
        ("55", 0, "SB1100", False),
    ]
    assert got[0]["text"] == "Reduces state General Fund operating expenses."  # no heading
    assert got[2]["emergency"] and got[5]["text"] == "Conditioned on the enactment of S.B. 1031."


def test_vetoes_after_entries_moved_back_to_the_regular_session_follow_them():
    """2004's House book (46leg/2R): "SECOND SPECIAL SESSION" on its index page and no regular-session heading after
    it. The regular session's entries are moved back by their chapters ("SB 1386 - Chapter 85"); "SB 1398 - Chapter
    196" (the act is SB 1389) is confirmed by neither session; then "VETOED BILLS" (p. 123: "HB 2085 – VETOED –
    property tax valuation; telecommunications companies") are the regular session's vetoes. Entries the special
    session's acts confirm keep their vetoes there."""
    from azlex_tools.session_laws import summaries as S

    def e(bill, chapter, vetoed=False):
        return {"bills": [bill], "chapter": chapter, "special": 2, "vetoed": vetoed}

    sb1386, sb1398, hb2085, sb1278 = e("SB1386", "85"), e("SB1398", "196"), e("HB2085", None, True), e("SB1278", None, True)
    found = [sb1386, sb1398, hb2085, sb1278]
    sb1386["special"] = 0  # moved back by its chapter
    S.regular_vetoes(found, {id(sb1386)}, set())
    assert [r["special"] for r in found] == [0, 2, 0, 0]
    hb2001, veto = e("HB2001", "1"), e("HB2099", None, True)
    S.regular_vetoes([hb2001, veto], set(), {id(hb2001)})
    assert veto["special"] == 2
