from pathlib import Path

from azlex_tools.bill_status import bill_texts as T


def test_a_1997_html_version_is_read_with_its_marks(tmp_path: Path):
    f = tmp_path / "hb2070s.htm"
    f.write_text(
        "<html><head><title>x</title></head><body><p>HB2070 - 431R - S Ver - Title: corrections; release of INS detainees</p>"
        "<p>Reference Title: corrections; release of INS detainees</p><p>AN ACT</p>"
        "<p>AMENDING TITLE 13, CHAPTER 35, ARIZONA REVISED STATUTES, BY ADDING SECTION 13-3513; RELATING TO OBSCENITY.</p>"
        "<p>Be it enacted by the Legislature of the State of Arizona:</p>"
        "<p>A. The <strike>old</strike> <u>new</u> words.</p></body></html>"
    )
    got = T.parse_file(f)
    assert got is not None
    assert got["bill"] == "HB2070" and got["version"] == "s" and got["version_name"] == "Senate engrossed"
    assert got["title"] == "corrections; release of INS detainees"
    assert got["sections_cited"] == ["13-3513"]
    assert "~~old~~ ++new++" in got["text"]


def test_a_committee_report_file_is_not_a_version(tmp_path: Path):
    f = tmp_path / "hb2353.sges.1.htm"
    f.write_text("<p>report</p>")
    assert T.parse_file(f) is None


def test_the_sections_an_act_head_names_are_listed_in_order(tmp_path: Path):
    f = tmp_path / "SB1001P.htm"
    f.write_text(
        "<p>REFERENCE TITLE: schools; tests</p><p>AN ACT AMENDING SECTIONS 15-741, 15-102 AND 15-741.01, ARIZONA REVISED"
        " STATUTES; RELATING TO SCHOOLS.</p><p>Be it enacted</p><p>Sec. 1. Section 41-1001 is amended</p>"
    )
    got = T.parse_file(f)
    assert got is not None
    assert got["bill"] == "SB1001" and got["version_name"] == "introduced"
    assert got["sections_cited"] == ["15-102", "15-741", "15-741.01"]  # the head's, not the body's 41-1001


def test_session_folders():
    assert T.session_of("56leg_1R") == (56, "1", "R")
    assert T.session_of("44leg_5S") == (44, "5", "S")


def test_versions_are_written_beside_their_session_and_read_back(tmp_path):
    import json

    from azlex_tools.bill_status import bill_texts as B

    (tmp_path / "ars" / "1998" / "43rd-legislature-4th-special-session").mkdir(parents=True)
    (tmp_path / "ars" / "2007" / "48th-legislature-1st-regular-session").mkdir(parents=True)
    row = {"session_folder": "48leg_1R", "bill": "HB2001", "version": "h", "version_name": "House engrossed", "label": None,
           "title": "a | b", "act_head": "AMENDING SECTION 1-215", "sections_cited": ["1-215"], "chars": 10,
           "url": "u", "wayback_url": "w", "timestamp": "2008", "sha256": "x"}  # fmt: skip
    lines = [row, {**row, "timestamp": "2009", "sha256": "y"}, {**row, "version": "p"}, {**row, "session_folder": "43leg_4S"},
             {**row, "session_folder": "60leg_1R"}]  # fmt: skip
    src = tmp_path / "v.jsonl"
    src.write_text("\n".join(json.dumps(r) for r in lines))
    counts = B.write_sessions(src, tmp_path / "ars")
    assert counts == {"43rd-legislature-4th-special-session": 1, "48th-legislature-1st-regular-session": 2,
                      "skipped 60th-legislature-1st-regular-session": 1}  # fmt: skip
    fm, rows = B.load_session(tmp_path / "ars" / "2007" / "48th-legislature-1st-regular-session" / B.OUT_NAME)
    assert fm["versions"] == 2 and [r["version"] for r in rows] == ["p", "h"]
    assert rows[1]["sha256"] == "y" and rows[1]["sections_cited"] == ["1-215"] and rows[1]["title"] == "a / b"


def test_a_version_saved_as_html_and_as_pdf_is_read_once_from_the_html(tmp_path: Path, capsys):
    import json

    bills = tmp_path / "files" / "46leg_1R" / "bills"
    bills.mkdir(parents=True)
    html = (
        "<html><body><p>Reference Title: water; augmentation</p><p>AN ACT</p>"
        "<p>AMENDING SECTION 45-101, ARIZONA REVISED STATUTES; RELATING TO WATER.</p>"
        "<p>Be it enacted by the Legislature of the State of Arizona:</p></body></html>"
    )
    (bills / "hb2088s.htm").write_text(html)
    (bills / "hb2088s.pdf").write_bytes(b"not read")
    assert T.main([str(tmp_path), "--no-text"]) == 0
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert len(rows) == 1 and rows[0]["bill"] == "HB2088" and rows[0]["sections_cited"] == ["45-101"]


def test_two_digit_dates_are_checked_and_pivot_at_50():
    from azlex_tools.bill_status.bill_texts import mdy

    assert mdy("03", "11", "97") == "1997-03-11" and mdy("04", "09", "05") == "2005-04-09"
    assert mdy("01", "01", "50") == "1950-01-01" and mdy("01", "01", "49") == "2049-01-01"
    assert mdy("13", "01", "99") is None and mdy("02", "29", "15") is None  # h.hb2047_02-29-15_caucuscow.pdf


def test_wayback_urls_gives_each_file_its_capture_or_its_live_address(tmp_path):
    import json

    from azlex_tools.bill_status import bill_texts

    log = tmp_path / "legtext.jsonl"
    rows = [
        {"file": "a/adopted/x.htm", "url": "http://azleg.gov/x.htm", "wayback_url": "https://web.archive.org/web/2001id_/http://azleg.gov/x.htm"},
        {"file": "a/ccamendments/y.htm", "url": "https://www.azleg.gov/ccamendments/y.htm", "wayback_url": None},
        {"file": "a/bills/z.htm", "url": "http://azleg.gov/z.htm", "wayback_url": "https://web.archive.org/web/2001id_/z"},
    ]  # fmt: skip
    log.write_text("".join(json.dumps(r) + "\n" for r in rows))
    keep = lambda line: "/bills/" not in line
    # the page form of a capture (not the raw id_ one); a live fetch only where asked for
    assert bill_texts.wayback_urls(keep, log) == {"a/adopted/x.htm": "https://web.archive.org/web/2001/http://azleg.gov/x.htm"}
    assert bill_texts.wayback_urls(keep, log, live=True) == {
        "a/adopted/x.htm": "https://web.archive.org/web/2001/http://azleg.gov/x.htm",
        "a/ccamendments/y.htm": "https://www.azleg.gov/ccamendments/y.htm",
    }
    assert bill_texts.wayback_urls(keep, tmp_path / "none.jsonl") == {}


def test_a_word_files_reference_title_wrapped_across_source_lines(tmp_path):
    # 55leg_2R SB1014P.htm: the RTITLE span wraps in the file's source; the title is the span's words whole
    from azlex_tools.bill_status import bill_texts as B

    p = tmp_path / "SB1014P.htm"
    p.write_text(
        "<html><body><p class=BLK00-00 align=right><span\n  class=AGENCY>REFERENCE TITLE: </span><span class=RTITLE>ambulance services;\n"
        "  rural areas</span></p><p>AN ACT AMENDING SECTION 36-2201, ARIZONA REVISED STATUTES; RELATING TO AMBULANCES.</p>"
        "<p>Be it enacted by the Legislature of the State of Arizona:</p></body></html>"
    )
    assert (r := B.parse_file(p)) is not None and r["title"] == "ambulance services; rural areas"


def test_older_layouts_reference_titles_do_not_run_on(tmp_path):
    from azlex_tools.bill_status import bill_texts as B

    # 1997-2000: an <RTITLE> tag in an <h3>, the act's head after it with no paragraph end (43leg_1R sb1320p)
    old = tmp_path / "SB1320P.htm"
    old.write_bytes(
        b"<h3>\nReference Title:\n<RTITLE>\nschool safety zones\n</RTITLE>\n</h3>\n<p align-center>\n<b>\n<FTITLE>\nAN ACT\n"
        b"<p align=justify>\nAMENDING TITLE 13, CHAPTER 6, ARIZONA REVISED STATUTES; RELATING TO SCHOOL\nSAFETY.\n</FTITLE>"
        b"<p>Be it enacted by the Legislature of the State of Arizona:"
    )
    assert (r := B.parse_file(old)) is not None and r["title"] == "school safety zones"
    # 2001-2006: a <pre> box ruled with broken bars
    box = tmp_path / "HB2001P.htm"
    box.write_bytes(
        b"<PRE>\r\n ------\r\n &brvbar; REFERENCE TITLE: newborn infants; safe haven; immunity &brvbar;\r\n ------\r\n"
        b" &brvbar; State of Arizona &brvbar;\r\n House of Representatives\r\n</PRE>"
    )
    assert (r := B.parse_file(box)) is not None and r["title"] == "newborn infants; safe haven; immunity"


def test_a_boxed_reference_title_wrapped_onto_the_boxs_next_lines_is_read_whole(tmp_path):
    from azlex_tools.bill_status import bill_texts as B

    # 45leg_2S hb2001p.htm: the title runs onto a second box line, then the rule and the empty box lines
    pad = b" " * 40
    p = tmp_path / "HB2001P.htm"
    p.write_bytes(
        b"<PRE>\r\n" + b"-" * 81 + b"\r\n&brvbar;         REFERENCE TITLE: fiscal years 2001-2002 and 2002-2003 appropriations;"
        b"  &brvbar;\r\n&brvbar;" + pad + b"adjustments  &brvbar;\r\n" + b"-" * 81 + b"\r\n&brvbar;" + pad + b"&brvbar;\r\n"
        b"&brvbar; State of Arizona" + pad + b"&brvbar;\r\n</PRE>"
    )
    assert (r := B.parse_file(p)) is not None
    assert r["title"] == "fiscal years 2001-2002 and 2002-2003 appropriations; adjustments"


def test_a_status_overview_or_amendment_link_page_is_not_a_version(tmp_path):
    # 43leg_1R hb2001o.htm is the bill's BILL STATUS OVERVIEW and hb2001a.htm the links to its amendments: neither is
    # one of the bill's versions
    o = tmp_path / "hb2001o.htm"
    o.write_text(
        "<html><head><title>HB2001 - 431R - Status - Title: domestic violence victims; addresses; publication</title></head>"
        "<body><h2 align=center>BILL STATUS OVERVIEW</h2><h3>HB2001</h3><table><tr><td><b>TITLE:</b>"
        "<td>domestic violence victims; addresses; publication</table></body></html>"
    )
    a = tmp_path / "hb2001a.htm"
    a.write_text(
        "<html><head><title>Amendments For HB2001 Link Page</title></head><body><startlinks>"
        "<h3><b><New Body>House Amendments</b></h3><br><b><New Document Type>Adopted Amendments</b>"
        '<br><a href="http://www.azleg.state.az.us/legtext/43leg/1r/adopted/h.2001.hs.htm">Human Services</a></body></html>'
    )
    assert T.parse_file(o) is None and T.parse_file(a) is None
    c = tmp_path / "hb2001c.htm"
    c.write_text("<p>AN ACT AMENDING SECTION 16-153, ARIZONA REVISED STATUTES.</p><p>Be it enacted</p>")
    got = T.parse_file(c)
    assert got is not None and got["version"] == "c" and got["version_name"] == "conference engrossed"


def test_a_section_printed_with_a_non_breaking_hyphen_or_an_en_dash_is_cited(tmp_path, monkeypatch):
    # 47leg_2R hb2347h.htm prints "33&#8209;1247" (U+2011); only 33-1814, printed with a hyphen, had been read
    h = tmp_path / "hb2347h.htm"
    h.write_text(
        "<p class=MsoNormal align=center style='text-align:center'><span class=TITLE><span\nstyle='color:blue'>AN ACT</span>"
        "</span></p>\n\n<p class=MsoNormal><span class=TITLE><span style='color:blue'>amending title 9,\nArizona revised "
        "statutes, by adding chapter 12; amending section 33&#8209;1247,\nArizona Revised Statutes; amending title 33, "
        "chapter 16, article 1, Arizona\nRevised Statutes, by adding section 33-1814; amending section 33&#8209;1902,\n"
        "Arizona Revised Statutes.</span></span></p><p>Be it enacted by the Legislature of the State of Arizona:</p>"
    )
    got = T.parse_file(h)
    assert got is not None and got["sections_cited"] == ["33-1247", "33-1814", "33-1902"]
    assert "section 33-1247," in got["act_head"]
    # 56leg_1R SB1013P.htm, a Windows-1252 file: "15\x961864", an en dash
    w = tmp_path / "SB1013P.htm"
    w.write_bytes(
        b"<p class=BLK00-00 align=center style='margin-right:.9pt;text-align:center'><span\r\nclass=BTITLE>An Act</span></p>"
        b"\r\n\r\n<p class=JUSTIFYCENTER style='text-align:justify'><span class=BTITLE>amending sections\r\n15\x961864 and "
        b"15\x961865, Arizona Revised Statutes; relating to students' rights.</span></p><p>Be it enacted by the Legislature"
        b" of the State of Arizona:</p>"
    )
    got = T.parse_file(w)
    assert got is not None and got["sections_cited"] == ["15-1864", "15-1865"]
    # 52leg_1R hb2379p.pdf: "9–499.07" in the PDF's text
    p = tmp_path / "hb2379p.pdf"
    p.write_bytes(b"")
    monkeypatch.setattr(
        T,
        "pdf_text",
        lambda _: (
            "AN ACT\nAMENDING SECTIONS 9–499.07, 11-251.15 AND 11-459, ARIZONA REVISED STATUTES;\n"
            "RELATING TO HOME DETENTION AND CONTINUOUS ALCOHOL MONITORING PROGRAMS.\n(TEXT OF BILL BEGINS ON NEXT PAGE)"
        ),
    )
    got = T.parse_file(p)
    assert got is not None and got["sections_cited"] == ["9-499.07", "11-251.15", "11-459"]


def test_an_act_head_longer_than_3000_characters_is_read_whole(tmp_path):
    # 43leg_1R hb2255c.htm: a 4,208-character head naming 109 sections had been passed over (no head, no cites); here
    # its opening and close 400 sections of title 8 in its own form
    sections = ", ".join(f"8-{n}" for n in range(201, 601))
    head = (
        "AMENDING SECTIONS 8-113, 8-201.01 AND 8-202, ARIZONA REVISED STATUTES; REPEALING SECTIONS 8-221 AND 8-223,\n"
        f"ARIZONA REVISED STATUTES; AMENDING SECTIONS {sections}, ARIZONA REVISED STATUTES; AMENDING SECTION 36-2005,\n"
        "ARIZONA REVISED STATUTES, AS AMENDED BY LAWS 1996, CHAPTER 335, SECTION 16; PROVIDING FOR CONDITIONAL ENACTMENT;\n"
        "RELATING TO CHILDREN."
    )
    assert len(head) > 3000
    f = tmp_path / "hb2255c.htm"
    f.write_text(f"<p align-center>\n<b>\n<FTITLE>\nAN ACT\n<br>\n{head}\n</FTITLE><p>Be it enacted by the Legislature</p>")
    got = T.parse_file(f)
    assert got is not None and got["act_head"] is not None
    assert got["act_head"].endswith("RELATING TO CHILDREN.") and len(got["act_head"]) == len(" ".join(head.split()))
    assert len(got["sections_cited"]) == 403 and got["sections_cited"][-1] == "36-2005"


def test_a_head_without_an_enacting_clause_still_ends_the_text(tmp_path):
    f = tmp_path / "hb2001p.htm"
    f.write_text("<p>AN ACT</p><p>AMENDING SECTION 16-153, ARIZONA REVISED STATUTES; RELATING TO VOTER REGISTRATION.</p>")
    got = T.parse_file(f)
    assert got is not None and got["sections_cited"] == ["16-153"]


def test_a_section_number_split_at_a_wrap_or_spaced_is_read_whole(tmp_path, monkeypatch):
    # 44leg_1R hb2375p.htm wraps "6-" / "942"; a range's "6-941 - 6-942" form is left as two sections
    f = tmp_path / "hb2375p.htm"
    f.write_text(
        "<p align-center><b><FTITLE>AN ACT<br>\nAMENDING SECTIONS 6-901 AND 6-911; AMENDING SECTIONS 6-941, 6-<br>\n942,\n"
        "6-943 AND 6-946, ARIZONA REVISED STATUTES; REPEALING SECTIONS 6-950 - 6-952; RELATING TO MORTGAGES.</FTITLE>"
        "<p>Be it enacted by the Legislature of the State of Arizona:"
    )
    got = T.parse_file(f)
    assert got is not None
    assert got["sections_cited"] == ["6-901", "6-911", "6-941", "6-942", "6-943", "6-946", "6-950", "6-952"]
    assert "6-941, 6-942, 6-943" in got["act_head"]
    # 44leg_2R sb1529p.htm: "25" and "327" in two fonts around the hyphen
    s = tmp_path / "sb1529p.htm"
    s.write_text(
        " <P><font color=BLUE>AN ACT</P>\n <P></font><font color=BLUE></P>\n <P></font><font color=BLUE>AMENDING SECTION 25"
        "</font>-<font color=BLUE>327, ARIZONA REVISED STATUTES; RELATING TO CHILD SUPPORT.</P>\n <P>Be it enacted by the"
        " Legislature of the State of Arizona:</P>"
    )
    got = T.parse_file(s)
    assert got is not None and got["sections_cited"] == ["25-327"]
    # 46leg_2R sb1166c.pdf: "36-" at a line's end, "2912.01" on the next
    p = tmp_path / "sb1166c.pdf"
    p.write_bytes(b"")
    monkeypatch.setattr(
        T,
        "pdf_text",
        lambda _: (
            "AN ACT\nAMENDING SECTION 36-2912, ARIZONA REVISED STATUTES; AMENDING TITLE 36,\nCHAPTER 29, ARTICLE 1, ARIZONA"
            " REVISED STATUTES, BY ADDING SECTIONS 36-\n2912.01 AND 36-2912.02; AMENDING SECTION 36-2913, ARIZONA REVISED"
            " STATUTES;\nMAKING AN APPROPRIATION; RELATING TO THE ARIZONA HEALTH CARE COST CONTAINMENT\nSYSTEM.\n"
            "(TEXT OF BILL BEGINS ON NEXT PAGE)"
        ),
    )
    got = T.parse_file(p)
    assert got is not None and got["sections_cited"] == ["36-2912", "36-2912.01", "36-2912.02", "36-2913"]


def test_a_1997_files_version_line_gives_its_label_and_a_chapter_heading_below_the_head_does_not(tmp_path):
    lines = (
        '<img src="http://www.azleg.state.az.us/images/pgicon.gif">\n<hr>\n<br><b>NEW LANGUAGE APPEARS LIKE THIS</b>\n'
        "<br><b><i>Stricken language appears like this</i></b>\n<br>Remaining language appears like this<hr>\n"
        "<br clear=all>\n<center>\n<h2>\n"
    )
    h = tmp_path / "hb2001h.htm"
    h.write_text(
        "<html><head><title>HB2001 - 431R - H Ver - Title: domestic violence victims; addresses; publication</title></head>"
        f"<body>{lines}HB2001 - 431R - H Ver\n</h2>\n</center>\n<h3>Reference Title:<RTITLE>domestic violence victims; addresses; "
        "publication</RTITLE></h3><p align-center><b><FTITLE>AN ACT<br>AMENDING SECTION 16-153, ARIZONA REVISED STATUTES; "
        "RELATING TO VOTER<br>REGISTRATION.</FTITLE></b><p>Be it enacted by the Legislature of the State of Arizona:</body>"
    )
    got = T.parse_file(h)
    assert got is not None and got["label"] == "House Engrossed"
    # 43leg_1R hb2043p.htm, introduced: no label, and the text's "chapter 10" heading is none either
    p = tmp_path / "hb2043p.htm"
    p.write_text(
        f"<body>{lines}HB2043 - 431R - I Ver\n</h2>\n</center>\n<h3>Reference Title:<RTITLE>nannies; regulation</RTITLE></h3><p><b>"
        "<FTITLE>AN ACT<br>AMENDING TITLE 36, ARIZONA REVISED STATUTES, BY ADDING CHAPTER 10; RELATING<br>TO NANNIES."
        "</FTITLE></b><p>Be it enacted by the Legislature of the State of Arizona:<p>Section 1. Title 36, Arizona Revised "
        "Statutes, is amended by adding chapter 10, to read:<p>chapter 10<p>nannies</body>"
    )
    got = T.parse_file(p)
    assert got is not None and got["label"] is None


def test_a_resolutions_words_an_act_begin_no_head_but_a_referred_acts_head_is_read(tmp_path):
    # 56leg_1R scr1021p.htm: no enacting clause, and "an act" in its prose had been read as the head
    r = tmp_path / "scr1021p.htm"
    r.write_text(
        "<p>A CONCURRENT RESOLUTION</p><p>supporting Taiwan.</p><p>Whereas, the President of the United States signed into"
        " law H.R. 1151, an act supporting Taiwan's participation as an observer in the World Health Assembly.</p>"
    )
    got = T.parse_file(r)
    assert got is not None and got["act_head"] is None
    # 45leg_2R hcr2012p.htm: a measure referred to the voters, whose act's head stands under "AN ACT" on its own line
    m = tmp_path / "hcr2012p.htm"
    m.write_text(
        "<p>A CONCURRENT RESOLUTION</p><p>ENACTING AND ORDERING THE SUBMISSION TO THE PEOPLE OF A MEASURE.</p><p>AN ACT</p>"
        "<p>REPEALING SECTION 41-3003.11, ARIZONA REVISED STATUTES; RELATING TO THE STATE BOARD.</p>"
    )
    got = T.parse_file(m)
    assert got is not None and got["sections_cited"] == ["41-3003.11"]


def test_a_section_struck_from_the_head_is_not_cited(tmp_path):
    # 56leg_2R SB1262S.htm strikes its head's whole "amending" clause
    f = tmp_path / "SB1262S.htm"
    f.write_text(
        "<p class=JUSTIFYCENTER><span class=BTITLE>An Act</span></p>\n\n<p class=JUSTIFYCENTER style='text-align:justify'>"
        "<span class=UP><s><span\nstyle='color:fuchsia'>amending title 36, chapter 28.2, Arizona Revised\nStatutes, by "
        "adding section 36-2866;</span></s> relating to marijuana.</span></p>\n\n<p class=JUSTIFYCENTER>(TEXT OF BILL "
        "BEGINS ON NEXT PAGE)</p>"
    )
    got = T.parse_file(f)
    assert got is not None and got["sections_cited"] == [] and got["act_head"].startswith("~~ amending title 36")


def test_a_pdfs_reference_title_wrapped_onto_a_second_line_is_read_whole(tmp_path, monkeypatch):
    head = "\nState of Arizona\nHouse of Representatives\nForty-seventh Legislature\nSecond Regular Session\n2006\nAN ACT\n"
    texts = {
        # 47leg_2R hb2068p.pdf
        "hb2068p.pdf": "REFERENCE TITLE: undocumented persons; postsecondary assistance;\nprohibition" + head,
        # 47leg_2R hcr2052p.pdf: the "th" of "50th" a superscript, on a line of its own
        "hcr2052p.pdf": "REFERENCE TITLE: 50\nth anniversary; ordination; Msgr. Carrillo" + head,
        "hb2001p.pdf": "REFERENCE TITLE: newborn infants; safe haven; immunity" + head,
    }
    monkeypatch.setattr(T, "pdf_text", lambda p: texts[p.name])
    got = {}
    for name in texts:
        (tmp_path / name).write_bytes(b"")
        r = T.parse_file(tmp_path / name)
        assert r is not None
        got[name] = r["title"]
    assert got == {
        "hb2068p.pdf": "undocumented persons; postsecondary assistance; prohibition",
        "hcr2052p.pdf": "50th anniversary; ordination; Msgr. Carrillo",
        "hb2001p.pdf": "newborn infants; safe haven; immunity",
    }


def test_a_word_exported_engrossed_files_title_under_its_label_is_read(tmp_path):
    from azlex_tools.bill_status import bill_texts as B

    # 55leg_2R SB1298S.htm: no "REFERENCE TITLE:", the title wraps in the source between the label and the heading
    body = (
        "<html><body><p class=VER>Senate Engrossed</p>\n<p class=RTITLE>&nbsp;</p>\n"
        "<p class=RTITLE>{title}</p>\n<p class=HEAD>State of\n  Arizona</p><p>Senate</p>"
        "<p>SENATE BILL 1298</p><p>An Act</p><p>repealing title 36, chapter 6, article 4.2, Arizona Revised Statutes;"
        " relating to public health control.</p><p>Be it enacted by the Legislature of the State of Arizona:</p>"
        "</body></html>"
    )
    p = tmp_path / "SB1298S.htm"
    p.write_text(body.format(title="government\n  mask mandate; prohibition"))
    assert (r := B.parse_file(p)) is not None
    assert (r["label"], r["title"]) == ("Senate Engrossed", "government mask mandate; prohibition")
    # a strike-everything's "(now: ...)" line is not the reference title
    p.write_text(body.format(title="(now: schools; masks)"))
    assert (r := B.parse_file(p)) is not None and r["title"] is None
