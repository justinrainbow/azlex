from azlex_tools.session_laws import acts, legtext


def _convert(page: str, chapter_hint: int | str | None = None) -> tuple[dict, list[tuple[str, str]]]:
    got = legtext.convert(page, chapter_hint)
    assert got is not None
    return got


# trimmed from www.azleg.gov/legtext/57leg/1R/laws/0012.htm (Laws 2025, ch. 12)
PAGE = """<html><body><div class=WordSection1>
<table><tr><td><p class=MsoNormal><span>CHAPTER 12</span></p></td></tr>
<tr><td><p class=MsoNormal><span class=BNUM><span>SENATE BILL 1618</span></span></p></td></tr></table>
<p class=JUSTIFYCENTER><span class=BTITLE>An Act</span></p>
<p class=JUSTIFYCENTER><span class=BTITLE>amending section 32-2407, Arizona Revised Statutes; relating to private
investigators.</span></p>
<p class=JUSTIFYCENTER>(TEXT OF BILL BEGINS ON NEXT PAGE)</p></div>
<div class=WordSection2>
<p class=MsoNormal>Be it enacted by the Legislature of the State of Arizona:</p>
<p class=P06-00>Section&nbsp;1. Section 32-2407, Arizona Revised Statutes, is amended to read:</p>
<p class=SEC06-18><span style='display:none'>START_STATUTE</span><span class=SNUM>32-2407.</span> <span
class=SECHEAD>Fees; renewal</span></p>
<p class=P06-00>A. The department may not accept an application for <span class=O>a</span> <span class=UP>an
agency</span> license.</p>
<p class=MsoNormal>APPROVED BY THE GOVERNOR MARCH 25, 2025.</p>
<p class=MsoNormal>FILED IN THE OFFICE OF THE SECRETARY OF STATE MARCH 25, 2025.</p>
</div></body></html>"""


def test_convert_marks_added_and_struck_wording_as_the_volumes_print_it():
    heading, units = _convert(PAGE)
    assert heading["chapter"] == "12" and heading["bill"] == "S. B. 1618"
    assert heading["title"].startswith("AN ACT AMENDING SECTION 32-2407")
    assert [n for n, _ in units] == ["1"]
    text = units[0][1]
    assert "START_STATUTE" not in text
    assert "application for ~~a~~ AN AGENCY license" in text
    assert text.endswith(
        "Approved by the Governor, March 25, 2025.\n\nFiled in the office of the Secretary of State, March 25, 2025."
    )


def test_written_act_parses_like_a_volume_act(tmp_path):
    item = {
        "html": PAGE,
        "source": "wayback",
        "url": "https://www.azleg.gov/legtext/57leg/1R/laws/0012.htm",
        "timestamp": "20260115231043",
        "wayback_url": None,
        "sha256": "0",
    }
    assert legtext.write_act(tmp_path, item, 2025) == 1
    parsed = acts.parse_act_dir(tmp_path / "sections" / "chapter-12", None)
    assert parsed.heading.bill == "SB1618"
    assert str(parsed.signed) == "2025-03-25"
    assert [(c.action, c.section) for c in parsed.changes] == [("amend", "32-2407")]


def test_a_section_quoted_from_a_session_law_does_not_open_a_unit():
    page = PAGE.replace(
        "<p class=MsoNormal>APPROVED BY",
        "<p class=P06-00>Sec.&nbsp;2. Laws 2024, chapter 209, section 5 is amended to read:</p>"
        "<p class=P06-00><span style='display:none'>START_STATUTE</span>Sec. 5. Appropriation</p>"
        "<p class=P06-00>The sum of $1 is appropriated.<span style='display:none'>END_STATUTE</span></p>"
        "<p class=MsoNormal>APPROVED BY",
    )
    _, units = _convert(page)
    assert [n for n, _ in units] == ["1", "2"]
    assert "Sec. 5. Appropriation" in units[1][1]


def _pdf(pages: list[list[tuple[float, str, list[str]]]]) -> bytes:
    """A chaptered-law PDF as azleg.gov sets one: numbered lines, a first-line indent, struck words ruled through."""
    import pymupdf

    doc = pymupdf.open()
    for lines in pages:
        page = doc.new_page(width=612, height=792)
        for i, (x, text, struck) in enumerate(lines, 1):
            y = 110 + 13.2 * i
            page.insert_text((80.4, y), str(i), fontsize=10)
            page.insert_text((x, y), text, fontsize=10)
            for word in struck:
                for r in page.search_for(word):
                    if abs(r.y1 - y) < 4:
                        page.draw_rect(pymupdf.Rect(r.x0, y - 3.5, r.x1, y - 3.0), color=(0, 0, 0), fill=(0, 0, 0))
    return doc.tobytes()


def test_a_pdf_reads_as_its_page_would():
    cover = [
        (93.6, "CHAPTER 2", []),
        (93.6, "SENATE BILL 1225", []),
        (93.6, "AN ACT", []),
        (93.6, "AMENDING SECTION 15-710.02, ARIZONA REVISED STATUTES; RELATING TO SCHOOL CURRICULA.", []),
    ]
    body = [
        (93.6, "Be it enacted by the Legislature of the State of Arizona:", []),
        (129.6, "Section 1. Section 15-710.02, Arizona Revised Statutes, is amended", []),
        (93.6, "to read:", []),
        (129.6, "On 9/11 education day, each public school in this state THAT", ["in this state"]),
        (93.6, "PROVIDES INSTRUCTION shall dedicate a portion of the day.", []),
        (129.6, "Sec. 2. Emergency", []),
        (129.6, "This act is an emergency measure.", []),
    ]
    # spaced apart so each cover line is a paragraph of its own
    pdf = _pdf([[cover[0]], [cover[1]], [cover[2], cover[3]], body])
    heading, units = _convert(legtext.pdf_to_html(pdf))
    assert (heading["chapter"], heading["bill"]) == ("2", "S. B. 1225")
    assert [n for n, _ in units] == ["1", "2"]
    assert "each public school ~~in this state~~ THAT PROVIDES INSTRUCTION shall" in units[0][1]


def test_a_pdf_s_flush_left_section_headings_open_the_act_s_sections():
    # Laws 2025, ch. 233 (0233.pdf): the budget's sections are set flush left ("Sec. 5. ARIZONA STATE BOARD OF
    # ACCOUNTANCY 2025-26") with no first-line indent or gap, as is a session law's section quoted after "is amended
    # to read:", which is not the act's
    cover = [(93.6, "CHAPTER 233", []), (93.6, "SENATE BILL 1735", []), (93.6, "AN ACT", []), (93.6, "APPROPRIATING MONIES.", [])]
    body = [
        (93.6, "Be it enacted by the Legislature of the State of Arizona:", []),
        (129.6, "Section 1. Laws 2024, chapter 209, section 2 is amended to read:", []),
        (93.6, "Sec. 2. DEPARTMENT OF CHILD SAFETY 2024-25", []),
        (93.6, "Lump sum appropriation $ 9,000,000", []),
        (129.6, "Sec. 2. Subject to applicable laws, the sums are appropriated.", []),
        (93.6, "Sec. 3. ARIZONA STATE BOARD OF ACCOUNTANCY 2025-26", []),
        (93.6, "Lump sum appropriation $ 2,258,100", []),
        (93.6, "Sec. 4. ACUPUNCTURE BOARD OF EXAMINERS 2025-26", []),
        (93.6, "Lump sum appropriation $ 199,700", []),
    ]
    pdf = _pdf([[cover[0]], [cover[1]], [cover[2], cover[3]], body])
    _, units = _convert(legtext.pdf_to_html(pdf))
    assert [n for n, _ in units] == ["1", "2", "3", "4"]
    assert "Sec. 2. DEPARTMENT OF CHILD SAFETY 2024-25" in units[0][1]
    assert units[2][1].startswith("Sec. 3. ARIZONA STATE BOARD OF ACCOUNTANCY 2025-26")


def test_a_section_renumbered_by_a_floor_amendment_keeps_its_new_number():
    # 2026 ch. 229: "Section <strike>1.</strike>1. Title 41, ..."; elsewhere <strike> is struck wording like span.O
    page = PAGE.replace(
        "<p class=MsoNormal>APPROVED BY",
        "<p class=P06-00>Sec.&nbsp;<strike><font color=red>3.</font></strike>2. Section 1-101, Arizona Revised Statutes, "
        "is amended to read:</p><p class=P06-00>A. The <strike>old</strike> rule.</p>"
        "<p class=MsoNormal>APPROVED BY",
    )
    _, units = _convert(page)
    assert [n for n, _ in units] == ["1", "2"]
    assert units[1][1].startswith("Sec. 2. Section 1-101") and "~~old~~" in units[1][1]


def test_word_comments_in_a_page_are_skipped():
    """Some years' pages, saved from Word, carry <!--[if gte mso 9]> comments inside paragraphs."""
    page = "<html><body><p>Sec. 1. <!--[if gte mso 9]>x<![endif]-->Section 1-101 is <span class=O>old</span> amended.</p></body></html>"
    assert legtext.paragraphs(page)[0][0] == "Sec. 1. Section 1-101 is ~~old~~ amended."


# trimmed from www.azleg.state.az.us/legtext/44leg/1r/laws/0050.htm (Laws 1999, ch. 50), as the Wayback Machine holds it
PAGE_1999 = """<html><body>
<br><b>NEW LANGUAGE APPEARS LIKE THIS</b>
<br><b><i>Stricken language appears like this</i></b>
<center><h2>
Chapter 50 - 441R - S Ver of SB1051
</h2></center>
<p align-center>
<b><FTITLE>
AN ACT
<br>
AMENDING SECTION 38-807, ARIZONA REVISED STATUTES; RELATING TO PUBLIC RETIREMENT SYSTEMS.
</FTITLE></b>
<p align=justify>
Be it enacted by the Legislature of the State of Arizona:
<p align=justify>
Section 1.  Section 38-807, Arizona Revised Statutes, is amended to
read:
<p align=justify>
<a href="http://www.azleg.state.az.us/ars/38/807.htm"><SNUM>
38-807
</SNUM></a>
.  <u><SECHEAD>
Survivor pensions
</SECHEAD></u>
<p align=justify>
A. The surviving spouse's pension under this subsection is
<b><i><STRICKEN>
two-thirds
</STRICKEN></i></b>
<b><ADDED>
THREE-FOURTHS
</ADDED></b>
of the amount.
<p align=justify>
APPROVED BY THE GOVERNOR APRIL 26, 1999.
<p align=justify>
FILED IN THE OFFICE OF THE SECRETARY OF STATE APRIL 26, 1999.<hr><center><b><a href="x">Bills </a></b></center>
</body></html>"""

# trimmed from www.azleg.state.az.us/legtext/45leg/1r/laws/0100.htm (Laws 2001, ch. 100)
PAGE_2001 = """<HTML><BODY>
<PRE>
 -----------------------------
  House Engrossed Senate Bill
 -----------------------------
        CHAPTER 100
 -----------------------------
      SENATE BILL 1272
 -----------------------------
</PRE>
<P><font color=BLUE>AN ACT</P>
<P></font><font color=BLUE>AMENDING SECTION 28-7096, ARIZONA REVISED STATUTES; RELATING TO DEPARTMENT OF
TRANSPORTATION PROPERTY.</P>
<P></font>(TEXT OF BILL BEGINS ON NEXT PAGE)</P>
<P>Be it enacted by the Legislature of the State of Arizona:</P>
<P>Section 1.  Section 28-7096, Arizona Revised Statutes, is amended to read:</P>
<P>28-7096.  <u>Conveyance of property</u></P>
<P>A.  The agency shall pay within <font color=RED><s>six</s></font> <font color=BLUE>TWELVE </font>months.</P>
<P>APPROVED BY THE GOVERNOR APRIL 11, 2001.</P>
<P>FILED IN THE OFFICE OF THE SECRETARY OF STATE APRIL 12, 2001.</P>
</BODY></HTML>"""


def test_the_older_domains_pages_read_like_the_current_ones(tmp_path):
    for page, chapter, bill, section, marked in (
        (PAGE_1999, "50", "S. B. 1051", "38-807. Survivor pensions", "is ~~two-thirds~~ THREE-FOURTHS of"),
        (PAGE_2001, "100", "S. B. 1272", "28-7096. Conveyance of property", "within ~~six~~ TWELVE months"),
    ):
        heading, units = _convert(page)
        assert (heading["chapter"], heading["bill"]) == (chapter, bill)
        assert heading["title"].startswith("AN ACT AMENDING SECTION ") and "TEXT OF BILL" not in heading["title"]
        assert [n for n, _ in units] == ["1"]
        text = units[0][1]
        assert section in text and marked in text, text
        assert text.endswith(
            "Filed in the office of the Secretary of State, " + ("April 26, 1999." if chapter == "50" else "April 12, 2001.")
        )
        item = {"html": page, "source": "wayback", "url": "x", "timestamp": None, "wayback_url": None, "sha256": "0"}
        assert legtext.write_act(tmp_path, item, 2001) == 1
        parsed = acts.parse_act_dir(tmp_path / "sections" / f"chapter-{chapter}", None)
        assert parsed.heading.bill == bill.replace(". ", "").replace(" ", "")
        assert [(c.action, c.section) for c in parsed.changes] == [("amend", section.split(".")[0])]


def test_a_conference_versions_older_heading_is_read():
    heading, _ = _convert(PAGE_1999.replace("S Ver of SB1051", "C Ver of HB2634"))
    assert (heading["chapter"], heading["bill"]) == ("50", "H. B. 2634")


def test_an_older_act_adding_a_chapter_keeps_its_own_chapter_number():
    page = PAGE_2001.replace(
        "<P>A.  The agency",
        "<P>CHAPTER 26</P>\n<P>DATING REFERRAL SERVICES</P>\n<P>A.  The agency",
    ).replace("        CHAPTER 100", "        CHAPTER 112")
    heading, _ = _convert(page)
    assert heading["chapter"] == "112"


def test_an_azleg_gov_page_without_quote_markers_keeps_every_section():
    # a PDF-read page has no START_STATUTE markers; its act may skip a number (a section struck in conference)
    page = PAGE.replace("<span style='display:none'>START_STATUTE</span>", "").replace(
        "<p class=MsoNormal>APPROVED BY",
        "<p class=P06-00>Sec. 3. Effective date</p><p class=P06-00>This act is effective from and after December 31, 2025.</p>"
        "<p class=MsoNormal>APPROVED BY",
    )
    _, units = _convert(page)
    assert [n for n, _ in units] == ["1", "3"]


def test_an_older_page_with_a_blank_heading_takes_its_addresss_chapter():
    page = PAGE_1999.replace("Chapter 50 - 441R - S Ver of SB1051", "")  # Laws 1997, ch. 299 prints no heading
    assert legtext.convert(page) is None
    heading, units = _convert(page, 299)
    assert heading["chapter"] == "299" and heading["bill"] is None and [n for n, _ in units] == ["1"]
