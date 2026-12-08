import re
import sqlite3
from pathlib import Path

import pytest

from azlex_tools.bill_status import bill_status_amendments as M


def test_file_names():
    cases = {
        "h.1012-govref.doc.htm": ("h", "SB1012", "govref"),
        "H.2568-SE-HHS.pdf": ("H", "HB2568", "SE-HHS"),
        "h.h.c.r. 2008 wm.doc.htm": ("h", "HCR2008", "wm"),
        "1001nelson955.pdf": (None, "SB1001", "nelson955"),
    }
    for name, (ch, bill, rest) in cases.items():
        m = M._FILE.match(name)
        assert m is not None, name
        assert (m.group("ch"), M.bill_of(m.group("bill"), ""), m.group("rest")) == (ch, bill, rest), name


def test_heading_names_the_bill():
    assert M.bill_of("2614", "COMMITTEE ON GOVERNMENT REFORM\nAMENDMENTS TO S.B. 1012\n") == "SB1012"
    assert M.bill_of("2001", "AMENDMENTS TO H.C.R. 2001") == "HCR2001"


def test_fiscal_note_header(tmp_path):
    from azlex_tools.bill_status import bill_status_fiscal_notes as F

    p = tmp_path / "HB2008.htm"
    p.write_text("<p>BILL # HB 2008</p><p>TITLE: PSPRS; membership; park rangers</p><p>SPONSOR: Gray</p>"
                 "<p>STATUS: As Introduced</p><p>REQUESTED BY: House</p><p>PREPARED BY: Gretchen Logan</p>"
                 "<p>FISCAL YEAR 2001 2002 2003 EXPENDITURES General Fund</p><p>Description The bill would ...</p>")  # fmt: skip
    r = F.read_file(p)
    assert r is not None
    assert (r["bill"], r["title"], r["sponsor"], r["status"], r["requested_by"], r["prepared_by"]) == (
        "HB2008", "PSPRS; membership; park rangers", "Gray", "As Introduced", "House", "Gretchen Logan")  # fmt: skip


def test_a_fiscal_notes_bill_is_its_file_names(tmp_path):
    from azlex_tools.bill_status import bill_status_fiscal_notes as F

    # 2025: the header misprints "SB 2217" (Senate bills are 1xxx; the sponsor, Blackman, a House member)
    p = tmp_path / "HB2217.DOCX.htm"
    p.write_text("<p>BILL # SB 2217</p><p>TITLE: national guard; life insurance</p><p>SPONSOR: Blackman</p>"
                 "<p>STATUS: As Introduced</p><p>PREPARED BY: Ethan Scheider</p><p>Description The bill would "
                 "require the state to provide a group life insurance program for all officers</p>")  # fmt: skip
    assert (r := F.read_file(p)) is not None and r["bill"] == "HB2217"
    # 1998: a joint note names the companion bill first; hcr2011.htm is the resolution's
    p = tmp_path / "hcr2011.htm"
    p.write_text("<p>BILL # HB 2454 &amp; HCR 2011</p><p>TITLE: vice-governor; statutory provisions</p>"
                 "<p>SPONSOR: Anderson</p><p>STATUS: As Introduced</p><p>Description The bill would create the office "
                 "of vice-governor and refer an enabling constitutional amendment to a vote of the people.</p>")  # fmt: skip
    assert (r := F.read_file(p)) is not None and r["bill"] == "HCR2011"


def test_a_2016_note_s_clipped_line_is_read_whole():
    """2016 HB2596's PDF: each line printed clipped and whole; the clipped copy "B" inside "BY:" is dropped and the
    pieces that abut are joined. Elsewhere abutting words are a table's cells (2012 2nd SS HB2001), kept apart."""
    from azlex_tools.bill_status import bill_status_fiscal_notes as F

    words = [(57.7, 110.6, "PREPARED"), (113.2, 129.4, "BY:"), (113.3, 120.0, "B"), (138.6, 156.7, "Tom"),
             (159.0, 172.4, "Ritl"), (172.3, 187.6, "and")]  # fmt: skip
    assert F._read_line(words) == ("PREPARED BY:B Tom Ritl and", 1)
    assert F._read_line(words, clipped=True) == ("PREPARED BY: Tom Ritland", 1)
    title = [(354.7, 379.3, "public"), (381.5, 400.4, "assis"), (400.6, 425.9, "tance;"), (428.2, 462.1, "limitatio"),
             (456.9, 474.0, "ons;")]  # fmt: skip
    assert F._read_line(title, clipped=True)[0] == "public assistance; limitations;"
    assert F._read_line([(10.0, 30.0, "Class"), (30.1, 40.0, "FY")]) == ("Class FY", 0)


def test_a_fiscal_notes_header_however_its_layout_orders_it(tmp_path):
    from azlex_tools.bill_status import bill_status_fiscal_notes as F

    def read(name: str, text: str) -> dict:
        p = tmp_path / name
        p.write_text(f"<p>{text}</p><p>{'The bill would do what its title says. ' * 3}</p>")
        r = F.read_file(p)
        assert r is not None
        return r

    # 2004: the title before its label, the author's name before "FISCAL ANALYSIS"
    r = read("hb2271.doc.htm", "# HB 2271 tax deduction; 529 education plans BILL TITLE: SPONSOR: Huffman STATUS: As "
             "Introduced REQUESTED BY: House PREPARED BY: Bethany Nicholas FISCAL ANALYSIS Description Beginning")  # fmt: skip
    assert (r["title"], r["sponsor"], r["status"], r["requested_by"], r["prepared_by"]) == (
        "tax deduction; 529 education plans", "Huffman", "As Introduced", "House", "Bethany Nicholas")  # fmt: skip
    # 2006: the title's first line before the label and the rest after it
    r = read("hb2101.doc.htm", "# HB 2101 ASRS; terminated employees; contributiosn BILL TITLE: refunds SPONSOR: "
             "McClure STATUS: As Introduced PREPARED BY: Eric Jorgensen FISCAL ANALYSIS Description HB 2101")  # fmt: skip
    assert r["title"] == "ASRS; terminated employees; contributiosn refunds" and r["prepared_by"] == "Eric Jorgensen"
    # 1999: spaced colons
    r = read("hb2014.htm", "BILL # HB 2014 TITLE : ASRS; retirement window SPONSOR : Brimhall STATUS : As Introduced "
             "REQUESTED BY: House PREPARED BY: Gretchen Logan FISCAL YEAR 1999 2000 2001 EXPENDITURES")  # fmt: skip
    assert (r["title"], r["sponsor"], r["status"]) == ("ASRS; retirement window", "Brimhall", "As Introduced")
    # 2001: labels with nothing after them are no values (the name went up into the status line)
    r = read("sb1469.htm", "BILL # SB 1469 TITLE: TANF; eligibility requirements SPONSOR: Hartley, et al. STATUS: As "
             "Introduced Senate Stefan Shepherd REQUESTED BY: PREPARED BY: FISCAL YEAR 2001 2002 2003 EXPENDITURES")  # fmt: skip
    assert (r["requested_by"], r["prepared_by"]) == (None, None)
    # a "Fiscal Analyst" after a name is not the figures' table
    r = read("hb2008.htm", "BILL # HB 2008 TITLE: revised statutes; cleanup SPONSOR: Gray PREPARED BY: Brad Mortensen, "
             "Fiscal Analyst Description The bill")  # fmt: skip
    assert r["title"] == "revised statutes; cleanup" and r["prepared_by"] == "Brad Mortensen, Fiscal Analyst"


def test_a_conference_committee_amendment_is_adopted(tmp_path):
    from azlex_tools.bill_status import bill_status_amendments as am

    d = tmp_path / "51leg_2R" / "ccamendments"
    d.mkdir(parents=True)
    (d / "h.2703JK10.DOC.htm").write_text(
        "<html><body><p>Fifty-first Legislature Second Regular Session</p><p>CONFERENCE COMMITTEE AMENDMENTS TO H.B. 2703"
        '</p><p>(Reference to Senate engrossed bill)</p><p>Page 3, line 12, strike "2015" insert "2016"</p></body></html>'
    )
    [r] = am.read_session(tmp_path / "51leg_2R", {})
    assert (r["bill"], r["status"], r["committee"], r["chamber"]) == ("HB2703", "adopted", "CONFERENCE COMMITTEE", "house")


def test_the_live_fetch_saves_conference_documents_beside_the_bills():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "spiders"))
    import committee_minutes_live as live

    assert live.doc_target("https://www.azleg.gov//ccamendments/48leg/1R/H.2779-CCA5.DOC.htm") == (
        "48leg_1R", "ccamendments", "H.2779-CCA5.DOC.htm")  # fmt: skip
    minority = live.doc_target("https://www.azleg.gov/ccminrpt/48LEG/1R/h.MINORTIY%20REPORT%20HB2799.DOC.htm")
    assert minority is not None and minority[1] == "ccminrpt"
    assert live.doc_target("https://www.azleg.gov/legtext/51leg/2r/bills/hb2703c.htm") == ("51leg_2R", "bills", "hb2703c.htm")


def test_a_live_fetched_conference_amendment_takes_its_own_address(tmp_path):
    import json

    from azlex_tools.bill_status import bill_status_amendments as am

    log = tmp_path / "legtext.jsonl"
    f = "data/research/legtext/files/56leg_2R/ccamendments/h.2325CONFERENCE.DOCX.htm"
    log.write_text(json.dumps({"file": f, "url": "https://www.azleg.gov/ccamendments/56LEG/2R/h.2325CONFERENCE.DOCX.htm",
                               "wayback_url": None}) + "\n")  # fmt: skip
    assert am._urls(log) == {f: "https://www.azleg.gov/ccamendments/56LEG/2R/h.2325CONFERENCE.DOCX.htm"}


def test_a_file_name_s_debris_and_a_floor_amendment_s_sponsor(tmp_path):
    from azlex_tools.bill_status import bill_status_amendments as b

    def read(name):
        p = tmp_path / name
        p.write_text("<p>AMENDMENTS TO S.B. 1001 " + "and some amendment text that is long enough to read " * 3 + "</p>")
        got = b.read_file(p)
        assert got is not None
        return got

    assert read("s.1001220canr.htm")["committee"] == "CANR"  # a file number glued on
    assert read("s.1001gov.ref.htm")["committee"] == "GOVREF"  # a dot inside the code
    assert read("s.1001843.htm")["committee"] is None  # a bare number names nothing
    got = read("s.1001bowersfl.htm")
    assert got["committee"] is None and got["floor_sponsor"] == "Bowers"
    got = read("s.1001se2-knaperek.htm")
    assert got["floor_sponsor"] == "Knaperek" and got["strike_everything"]


def test_se_dot_is_a_committee_s_strike_everything(tmp_path):
    from azlex_tools.bill_status import bill_status_amendments as b

    p = tmp_path / "s.1001se.wm.htm"
    p.write_text("<p>AMENDMENTS TO S.B. 1001 " + "and some amendment text that is long enough to read " * 3 + "</p>")
    got = b.read_file(p)
    assert got is not None and got["committee"] == "WM" and got["strike_everything"]


def test_numbered_floor_codes_and_am_name_no_committee(tmp_path):
    from azlex_tools.bill_status import bill_status_amendments as b

    body = "<p>HOUSE OF REPRESENTATIVES AMENDMENTS TO H.B. 2606 " + "and some amendment text that is long enough " * 3 + "</p>"
    got = {}
    for name in ("H.2606-F2-MESNARD.DOC.htm", "S.2606AM.DOC.htm", "h.2742-fl-biggs.doc.htm"):
        p = tmp_path / name
        p.write_text(body)
        r = b.read_file(p)
        assert r is not None
        got[name] = (r["committee"], r["floor_sponsor"])
    assert got == {
        "H.2606-F2-MESNARD.DOC.htm": (None, "Mesnard"),
        "S.2606AM.DOC.htm": (None, None),
        "h.2742-fl-biggs.doc.htm": (None, "Biggs"),
    }


# the first lines of the real files (1999's A.L.I.S. pages, 2010's PDFs), cut short
_GU_1286 = (
    "SB1286 - 441R - S-Guenther Floor - reference to printed bill-Adopted\nForty-fourth Legislature\n"
    "First Regular Session\nGUENTHER FLOOR AMENDMENT\nSENATE AMENDMENTS TO S.B. 1286\n(Reference to printed bill)\n"
    "Page 2, line 38, after the period strike remainder of line\nStrike lines 39 and 40\n"
)
_BN_1365 = (
    "Forty-fourth Legislature\nFirst Regular Session\nBURNS FLOOR AMENDMENT\nSENATE AMENDMENTS TO S.B. 1365\n"
    '(Reference to printed bill)\nPage 3, line 4, strike "ten" insert "twenty"\n'
)
_GR_2481 = (
    "HB2481 - 441R - S-Grace Floor #1 - reference to Health Committee Amendment-Adopted\nForty-fourth Legislature\n"
    "First Regular Session\nGRACE FLOOR AMENDMENT #1\nSENATE AMENDMENTS TO H.B. 2481\n(Reference to HEALTH amendment)\n"
    "Page 5, line 41, after the period strike remainder of line\n"
)
_LO_1001 = (
    "Forty-fourth\nLegislature\nFirst Regular Session ***\nCORRECTED***\n LOPEZ\nFLOOR AMENDMENT\n SENATE\n"
    "AMENDMENTS TO S.B. 1001\n (Reference\nto printed bill)\nPage 2, line 37, after the period\n"
)
_GES_1286 = (
    "Forty-fourth Legislature\nFirst Regular Session\nCOMMITTEE ON GOVERNMENT AND ENVIRONMENTAL STEWARDSHIP\n"
    'SENATE AMENDMENTS TO S.B. 1286\n(Reference to printed bill)\nPage 1, line 9, strike "may" insert "shall"\n'
)
_RP_1106 = (
    "Forty-ninth Legislature\nAppropriations\nSecond Regular Session\nS.B. 1106\n\nPROPOSED AMENDMENT\n"
    "SENATE AMENDMENTS TO S.B. 1106\n(Reference to printed bill)\n\nStrike everything after the enacting clause and insert:\n"
    '1\n"Section 1. Section 28-872, Arizona Revised Statutes, is amended to\n'
)
_JB_1100 = (
    "Forty-ninth Legislature\nGOV\nSecond Regular Session\nS.B. 1100\n\nPROPOSED\nHOUSE OF REPRESENTATIVES AMENDMENTS "
    "TO S.B. 1100\n(Reference to Senate engrossed bill)\n\nStrike everything after the enacting clause and insert:\n"
)
_KC_1102 = (
    "Forty-ninth Legislature\nJudiciary\nSecond Regular Session\nS.B. 1102\n\nPROPOSED AMENDMENT\n\nSENATE AMENDMENTS TO "
    "S.B. 1102\n\n(Reference to printed bill)\n\nPage 5, between lines 29 and 30, insert:\n"
)


def test_a_floor_amendment_s_heading_and_a_proposed_amendment_s_committee():
    assert M.floor_heading(_GU_1286) == ["GUENTHER"]
    assert M.floor_heading(_GR_2481) == ["GRACE"]
    assert M.floor_heading(_LO_1001) == ["LOPEZ"]  # not "CORRECTED", on the line above
    assert M.floor_heading(_GES_1286) == []
    assert M.floor_heading("Forty-seventh Legislature Pearce\nPEARCE SUBSTITUTE\nFLOOR AMENDMENT\n") == ["PEARCE"]
    assert M.header_committee(_RP_1106) == "Appropriations"
    assert M.header_committee(_JB_1100) == "GOV"
    assert M.header_committee("Forty-fifth Legislature ED\nFirst Regular Session H.B.\n2183\n") == "ED"
    assert M.header_committee(_GU_1286) is None


def test_a_code_fits_a_member_and_a_committee_s_code_shortens_its_name():
    assert [M.code_letters(c) for c in ("BE#1", "FLRWN2", "JKFL2", "DOWNING FL", "KA (2)")] == [
        "BE", "WN", "JK", "DOWNING", "KA"]  # fmt: skip
    assert M.code_fits("GU", "Herb", "Guenther") and M.code_fits("GN", "Randall", "Gnant")
    assert M.code_fits("SP", "Marc", "Spitzer") and M.code_fits("JK", "John", "Kavanagh")
    assert M.code_fits("BN", "Ken", "Bennett") and M.code_fits("BN", "Brenda", "Burns")  # the heading decides
    assert not M.code_fits("GU", "Marc", "Spitzer") and not M.code_fits("RP", "Ken", "Bennett")
    assert M.abbreviates("APPROPS", "Appropriations") and M.abbreviates("PSHS", "Public Safety and Human Services")
    assert M.abbreviates("GOV", "GOV") and M.abbreviates("CED", "Commerce and Economic Developemnt")
    assert not M.abbreviates("RP", "Appropriations") and not M.abbreviates("KC", "Judiciary")
    assert not M.abbreviates("RP", "Retirement and Rural Development")  # a chair's initials, not RRD
    assert not M.abbreviates("HC", "House Ethics Committee")


def _write_session(root, year, slug, files):
    d = root / str(year) / slug
    d.mkdir(parents=True)
    rows = []
    for name, status, text in files:
        # the test's file: HTML for a PDF's text layer, without the hash the real name has
        p = root / "_files" / re.sub(r"\.pdf$", ".htm", name.replace("#", "_"))
        p.parent.mkdir(exist_ok=True)
        p.write_text("<pre>" + text + "</pre>")
        r = M.read_file(p)
        assert r is not None, name
        r.pop("_file_code", None)
        r["file"], r["status"] = name, status
        if r["committee"]:
            r["committee"] = r["committee"].replace("_", "#")
        rows.append(r)
    (d / M.OUT_NAME).write_text(M.render(slug, year, rows, "test"))


def _index_db(members):

    from azlex_tools import index

    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    for slug, year, chamber, name in members:
        sk, nk = index.name_keys(name)
        con.execute(
            "INSERT INTO members (session_slug, year, chamber, name, surname_key, name_key) VALUES (?,?,?,?,?,?)",
            (slug, year, chamber, name, sk, nk),
        )
    return con


def test_a_senator_s_code_is_a_floor_amendment_not_a_committee(tmp_path):
    from azlex_tools import index

    slug = "44th-legislature-1st-regular-session"
    _write_session(tmp_path, 1999, slug, [
        ("s.1286gu.htm", "adopted", _GU_1286),
        ("s.1365bn.wpd.htm", "adopted", _BN_1365),
        ("s.2481gr#1.wpd.htm", "adopted", _GR_2481),
        ("s.1286ges.wpd.htm", "adopted", _GES_1286),
    ])  # fmt: skip
    con = _index_db([(slug, 1999, "senate", n) for n in
                     ("Guenther, Herb", "Bennett, Ken", "Burns, Brenda", "Grace, Sue", "Gnant, Randall")])  # fmt: skip
    index.index_bill_amendments(con, tmp_path, lambda *_: None)
    got = {f: (c, s, m is not None) for f, c, s, m in
           con.execute("SELECT file, committee, floor_sponsor, member_id FROM bill_amendments")}  # fmt: skip
    assert got == {
        "s.1286gu.htm": (None, "Guenther", True),  # "Guenther Floor", as the site lists it
        "s.1365bn.wpd.htm": (None, "Burns", True),  # BN fits Bennett too: the heading names Burns
        "s.2481gr#1.wpd.htm": (None, "Grace", True),
        "s.1286ges.wpd.htm": ("GES", None, False),
    }


def test_a_proposed_amendment_s_initials_take_its_committee(tmp_path):
    from azlex_tools import index

    slug = "49th-legislature-2nd-regular-session"
    _write_session(tmp_path, 2010, slug, [
        ("S.1106RP.pdf", "proposed", _RP_1106),
        ("S.1106APPROPS.pdf", "adopted", _RP_1106.replace("PROPOSED AMENDMENT\n", "")),
        ("H.1100JB.pdf", "proposed", _JB_1100),
        ("H.1100-SE-GOV.pdf", "adopted", _JB_1100.replace("PROPOSED\n", "")),
        ("s.sb1102235kc.pdf", "proposed", _KC_1102),
        ("s.1102jud.pdf", "adopted", _KC_1102.replace("PROPOSED AMENDMENT\n", "")),
    ])  # fmt: skip
    con = _index_db([(slug, 2010, "senate", "Pearce, Russell K"), (slug, 2010, "house", "Brown, Jack")])
    index.index_bill_amendments(con, tmp_path, lambda *_: None)
    got = dict(con.execute("SELECT file, committee FROM bill_amendments WHERE status = 'proposed'"))
    # RP is the Appropriations chair's initials: the proposed copy of the adopted S.1106APPROPS
    assert got == {"S.1106RP.pdf": "APPROPS", "H.1100JB.pdf": "GOV", "s.sb1102235kc.pdf": "JUD"}
    assert con.execute("SELECT floor_sponsor FROM bill_amendments WHERE floor_sponsor IS NOT NULL").fetchall() == []


def _floor(leg, bill, name):
    return (
        f"{leg} Legislature \n{name.title()} \nSecond Regular Session \nH.B. {bill} \n \n{name} FLOOR AMENDMENT \n"
        f"HOUSE OF REPRESENTATIVES AMENDMENTS TO H.B. {bill}\n(Reference to printed bill)\nPage 1, line 2, strike\n"
    )


def test_two_members_of_a_surname_and_a_two_word_surname(tmp_path):
    from azlex_tools import index

    s08, s14 = "48th-legislature-2nd-regular-session", "51st-legislature-2nd-regular-session"
    _write_session(tmp_path, 2008, s08, [
        ("h.2841clc.pdf", "adopted", _floor("Forty-eighth", 2841, "CLOVES CAMPBELL SUBSTITUTE")),
        ("h.2068jpw.pdf", "adopted", _floor("Forty-eighth", 2068, "WEIERS JP")),
    ])  # fmt: skip
    _write_session(tmp_path, 2014, s14, [("h.2239kbm.pdf", "adopted", _floor("Fifty-first", 2239, "BROPHY MCGEE"))])
    con = _index_db([
        (s08, 2008, "house", "Campbell, Chad"), (s08, 2008, "house", "Campbell, Cloves Jr"),
        (s08, 2008, "house", "Weiers, James P"), (s08, 2008, "house", "Weiers, Jerry P"),
        (s14, 2014, "house", "Kate Brophy McGee"),
    ])  # fmt: skip
    index.index_bill_amendments(con, tmp_path, lambda *_: None)
    got = {f: (c, s) for f, c, s in con.execute("SELECT file, committee, floor_sponsor FROM bill_amendments")}
    assert got == {
        "h.2841clc.pdf": (None, "Campbell"),  # the heading's given name picks Cloves, not Chad
        # James P and Jerry P Weiers both fit: the heading's floor amendment, its member not linked (not a committee "JPW")
        "h.2068jpw.pdf": (None, "Weiers, JP"),
        "h.2239kbm.pdf": (None, "Brophy McGee"),  # not "McGee", the roster's last word
    }
    assert con.execute("SELECT member_id FROM bill_amendments WHERE file = 'h.2068jpw.pdf'").fetchone() == (None,)


def test_a_proposed_strike_everything_named_for_a_member_is_the_committee_s(tmp_path):
    from azlex_tools import index

    slug = "49th-legislature-1st-regular-session"
    se = (
        "Forty-ninth Legislature \nTI \nFirst Regular Session \nS.B. 1320 \n \nPROPOSED \n \nHOUSE OF REPRESENTATIVES "
        "AMENDMENTS TO S.B. 1320 \n \n(Reference to Senate engrossed bill)\nStrike everything after the enacting clause\n"
    )
    _write_session(tmp_path, 2009, slug, [
        ("H.1320-SE-BIGGS.pdf", "proposed", se),
        ("H.1320-SE-TI.pdf", "adopted", se.replace("TI \n", "\n").replace("PROPOSED", "COMMITTEE ON TRANSPORTATION")),
        ("h.1320-f1-biggs.pdf", "adopted", _floor("Forty-ninth", 1320, "BIGGS")),
    ])  # fmt: skip
    con = _index_db([(slug, 2009, "house", "Biggs, Andy")])
    index.index_bill_amendments(con, tmp_path, lambda *_: None)
    got = {f: (c, s) for f, c, s in con.execute("SELECT file, committee, floor_sponsor FROM bill_amendments")}
    # the site: "HOUSE - Transportation and Infrastructure - Strike Everything"; Biggs's floor amendment is F1-BIGGS
    assert got == {
        "H.1320-SE-BIGGS.pdf": ("TI", None),
        "H.1320-SE-TI.pdf": ("TI", None),
        "h.1320-f1-biggs.pdf": (None, "Biggs"),
    }


def _sb1445(committee, chamber_words, footer):
    return (
        f"Fifty-third Legislature {committee}\nSecond Regular Session S.B.\n1445\nPROPOSED\n{chamber_words}\n(Reference "
        'to Senate\nengrossed bill)\n\nPage 2, line\n24, after " 15. " insert " Subject\nto approval by the centers '
        f'for medicare and medicaid services, "\nAmend\ntitle to conform\n{footer}\n03/20/2018\n3:31 PM\nC: mh'
    )


def test_a_proposed_amendment_named_for_a_member_or_a_date_is_the_heading_s_committee(tmp_path):
    from azlex_tools import index

    slug = "53rd-legislature-2nd-regular-session"
    house, senate = "HOUSE OF\nREPRESENTATIVES AMENDMENTS TO S.B. 1445", "SENATE AMENDMENTS TO\nS.B. 1445"
    _write_session(tmp_path, 2018, slug, [
        ("H.1445LIVINGSTON.DOCX.htm", "proposed", _sb1445("Appropriations", house, "DAVID\nLIVINGSTON")),
        ("H.1445CARTER.DOCX.htm", "proposed", _sb1445("Health", house, "HEATHER\nCARTER")),
        ("H.1445APPROPRIATIONS.DOCX.htm", "adopted", _sb1445("Appropriations", house, "").replace("PROPOSED", "")),
        ("H.1445HEALTH.DOCX.htm", "adopted", _sb1445("Health", house, "").replace("PROPOSED", "")),
        ("S.14450310.DOCX.htm", "proposed", _sb1445("Appropriations", senate, "JOHN\nKAVANAGH\n14450310")),
        ("S.14450327.DOCX.htm", "proposed", _sb1445("Health and Human\nServices", senate, "KIMBERLY\nYEE\n14450327")),
        ("S.1445APPROPS.DOCX.htm", "adopted", _sb1445("Appropriations", senate, "").replace("PROPOSED", "")),
        ("S.1445HHS.DOCX.htm", "adopted", _sb1445("Health and Human\nServices", senate, "").replace("PROPOSED", "")),
    ])  # fmt: skip
    con = _index_db([
        (slug, 2018, "house", "David Livingston"), (slug, 2018, "house", "Heather Carter"),
        (slug, 2018, "senate", "John Kavanagh"), (slug, 2018, "senate", "Kimberly Yee"),
    ])  # fmt: skip
    index.index_bill_amendments(con, tmp_path, lambda *_: None)
    got = {f: (c, s, m) for f, c, s, m in con.execute(
        "SELECT file, committee, floor_sponsor, member_id FROM bill_amendments WHERE status = 'proposed'")}  # fmt: skip
    # the site: "HOUSE - Appropriations", "HOUSE - Health", Senate Appropriations, Senate Health and Human Services
    assert got == {
        "H.1445LIVINGSTON.DOCX.htm": ("APPROPRIATIONS", None, None),
        "H.1445CARTER.DOCX.htm": ("HEALTH", None, None),
        "S.14450310.DOCX.htm": ("APPROPS", None, None),
        "S.14450327.DOCX.htm": ("HHS", None, None),
    }


def _prop(leg, committee, bill, chamber_words, rest=""):
    return (
        f"{leg} Legislature {committee}\nFirst Regular Session H.B.\n{bill}\nPROPOSED\n{chamber_words}\n"
        f'(Reference to printed\nbill)\n\n{rest}Page 2, line 28, strike " Enhanced "\nLine\n33, strike " enhanced "\n'
    )


def test_a_member_named_proposal_takes_the_session_s_code_or_the_heading_s_name(tmp_path):
    from azlex_tools import index

    slug = "56th-legislature-1st-regular-session"
    house = "HOUSE OF\nREPRESENTATIVES AMENDMENTS TO H.B. {}"
    _write_session(tmp_path, 2023, slug, [
        # the committee's name over two lines, the second starting "&"; the bill has no House committee file
        ("H.2218GRIFFIN.DOCX.htm", "proposed", _prop("Fifty-sixth", "Natural Resources, Energy\n& Water", 2218,
                                                     house.format(2218))),
        ("H.2218GRIFFIN SE.pdf", "proposed", _prop("Fifty-sixth", "\nNatural Resources, Energy & Water", 2218,
                                                   house.format(2218), "Strike everything after the enacting clause\n")),
        # another bill's adopted file gives the session's code
        ("H.2100NATURAL RESOURCES ENERGY & WATER.DOCX.htm", "adopted",
         _prop("Fifty-sixth", "Natural Resources, Energy\n& Water", 2100, house.format(2100))),
        # no file of the session codes the committee: its name as the heading prints it
        ("H.2311WILMETH.DOCX.htm", "proposed", _prop("Fifty-sixth", "Artificial Intelligence & Innovation", 2311,
                                                     house.format(2311))),
        # "Floor" in the file's name: the member's floor amendment, whatever committee the heading names
        ("H.1048FLOORUDALL.DOCX.htm", "proposed", _prop("Fifty-sixth", "Education", 1048, house.format(1048))),
    ])  # fmt: skip
    con = _index_db([(slug, 2023, "house", n) for n in ("Gail Griffin", "Julie Willoughby", "Mae Udall", "Wilmeth")])
    index.index_bill_amendments(con, tmp_path, lambda *_: None)
    got = {f: (c, s, bool(se)) for f, c, s, se in con.execute(
        "SELECT file, committee, floor_sponsor, strike_everything FROM bill_amendments WHERE status = 'proposed'")}  # fmt: skip
    # the site: "HOUSE - Natural Resources, Energy & Water" (and "- Strike Everything")
    assert got == {
        "H.2218GRIFFIN.DOCX.htm": ("NATURAL RESOURCES ENERGY & WATER", None, False),
        "H.2218GRIFFIN SE.pdf": ("NATURAL RESOURCES ENERGY & WATER", None, True),
        "H.2311WILMETH.DOCX.htm": ("Artificial Intelligence & Innovation", None, False),
        "H.1048FLOORUDALL.DOCX.htm": (None, "Udall", False),
    }


def test_a_committee_s_name_as_a_heading_prints_it(tmp_path):
    from azlex_mcp import store
    from azlex_tools import index

    slug = "56th-legislature-1st-regular-session"
    house = "HOUSE OF\nREPRESENTATIVES AMENDMENTS TO H.B. {}"
    adopted = (
        "Fifty-sixth Legislature\nFirst Regular Session\nCOMMITTEE ON NATURAL RESOURCES, ENERGY & WATER\n"
        "HOUSE OF REPRESENTATIVES AMENDMENTS TO H.B. 2100\n(Reference to printed bill)\nPage 1, line 3, strike\n"
    )
    _write_session(tmp_path, 2023, slug, [
        ("H.2218GRIFFIN.DOCX.htm", "proposed", _prop("Fifty-sixth", "Natural Resources, Energy\n& Water", 2218,
                                                     house.format(2218))),
        # its own heading in capitals: the session's lower-case print of the same name
        ("H.2100NATURAL RESOURCES ENERGY & WATER.DOCX.htm", "adopted", adopted),
        # a code no heading of the session names: no name
        ("h.2101rules.docx.htm", "adopted", adopted.replace("COMMITTEE ON NATURAL RESOURCES, ENERGY & WATER\n", "")),
    ])  # fmt: skip
    con = _index_db([(slug, 2023, "house", "Gail Griffin")])
    index.index_bill_amendments(con, tmp_path, lambda *_: None)
    got = dict(con.execute("SELECT file, committee_name FROM bill_amendments"))
    assert got == {
        "H.2218GRIFFIN.DOCX.htm": "Natural Resources, Energy & Water",
        "H.2100NATURAL RESOURCES ENERGY & WATER.DOCX.htm": "Natural Resources, Energy & Water",
        "h.2101rules.docx.htm": None,
    }
    assert con.execute("SELECT committee FROM bill_amendments WHERE file LIKE 'H.2218%'").fetchone() == (
        "NATURAL RESOURCES ENERGY & WATER",)  # fmt: skip
    con.row_factory = sqlite3.Row
    rows = {r["file"]: r for r in store.get_amendments(con, year_or_slug=2023, text=False)["result"]}
    assert rows["H.2218GRIFFIN.DOCX.htm"]["committee_name"] == "Natural Resources, Energy & Water"
    assert "committee_name" not in rows["h.2101rules.docx.htm"]  # only where one is known


def test_a_resolution_s_strike_everything():
    text = 'Strike\neverything after the resolving clause and insert:\n" 1. Under the power of the referendum, as\n'
    assert M._SE.search(text)


def test_a_memorial_s_strike_everything_and_line_numbers_between_the_words():
    assert M._SE.search('America" 3 Strike everything after the representing clause and insert:')
    assert M._SE.search("Strike everything after\n12\nthe enacting clause and insert:")
    assert not M._SE.search("Page 1, strike lines 1 through 8")


def test_twin_files_are_one_amendment_with_both_flags(tmp_path):
    d = tmp_path / "55leg_2R" / "adopted"
    d.mkdir(parents=True)
    body = "COMMITTEE ON LAND, AGRICULTURE & RURAL AFFAIRS\nHOUSE OF REPRESENTATIVES AMENDMENTS TO S.C.R. 1049\n"
    (d / "H.SCR1049LAND AGRICULTURE  RURAL AFFAIRS.DOCX.htm").write_text(
        f"<html><body><p>{body}</p><p>Strike everything after the resolving clause and insert:</p>"
        '<p>"1. Under the power of the referendum, 42-5010.02</p></body></html>'
    )
    (d / "H.SCR1049LAND AGRICULTURE  RURAL AFFAIRS.pdf").write_text("not read here")
    (d / "H.1170LAND AGRICULTURE  RURAL AFFAIRS.DOCX.htm").write_text(
        "<html><body><p>HOUSE OF REPRESENTATIVES AMENDMENTS TO S.B. 1170</p><p>Page 1, line 43, insert x x x x</p></body></html>"
    )
    real = M.read_file

    def fake(p, url=None, ocr="read"):
        if (
            p.name.startswith("H.SCR") and p.suffix == ".pdf"
        ):  # the PDF's reading: line numbers, no "strike everything", a cite the HTML lacks
            r = real(d / "H.SCR1049LAND AGRICULTURE  RURAL AFFAIRS.DOCX.htm", url)
            assert r is not None
            text = f"{body}\n1\nPage 1, strike lines 1 through 8\n2\n48-825 " + "x " * 40
            return {**r, "file": p.name, "text": text, "strike_everything": False, "cites": ["48-825"]}
        return real(p, url)

    M.read_file = fake
    try:
        rows = M.read_session(tmp_path / "55leg_2R", {})
    finally:
        M.read_file = real
    scr = [r for r in rows if r["bill"] == "SCR1049"]
    assert len(scr) == 1
    [r] = scr
    assert r["file"].endswith(".DOCX.htm") and r["twin_file"].endswith(".pdf")
    assert r["strike_everything"] is True and set(r["cites"]) == {"42-5010.02", "48-825"}
    assert len(rows) == 2  # another bill's single file stays


def test_get_amendments_gives_the_floor_sponsor_s_person(tmp_path):
    import zlib

    from azlex_mcp import store

    con = _index_db([("44th-legislature-1st-regular-session", 1999, "senate", "Guenther, Herb")])
    con.row_factory = sqlite3.Row
    con.execute("INSERT INTO persons (id, key, name) VALUES (7, 'guenther-herb', 'Herb Guenther')")
    con.execute("INSERT INTO person_members (member_id, person_id) VALUES (1, 7)")
    con.execute(
        "INSERT INTO bill_amendments (session_slug, year, bill, chamber, floor_sponsor, strike_everything, cites, body_z,"
        " file, member_id) VALUES ('44th-legislature-1st-regular-session', 1999, 'SB1286', 'senate', 'Guenther', 0, '',"
        " ?, 's.1286gu.htm', 1)",
        (zlib.compress(_GU_1286.encode()),),
    )
    [r] = store.get_amendments(con, "SB1286", 1999, text=False)["result"]
    assert (r["committee"], r["floor_sponsor"], r["floor_sponsor_person_id"]) == (None, "Guenther", "guenther-herb")


def _amendment_page(d, name: str, title: str, body: str):
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text(f"<html><head><title>{title}</title></head><body><p>{body}</p></body></html>")
    return d / name


def test_the_page_title_s_strike_everything_and_its_cross_check(tmp_path):
    d = tmp_path / "55leg_2R" / "adopted"
    body = "COMMITTEE ON LAND, AGRICULTURE &amp; RURAL AFFAIRS</p><p>HOUSE OF REPRESENTATIVES AMENDMENTS TO S.C.R. 1049</p><p>Page 1, strike lines 1 through 8"
    p = _amendment_page(
        d,
        "H.SCR1049LAND AGRICULTURE  RURAL AFFAIRS.DOCX.htm",
        "SCR1049 - 552R - H-Land, Agriculture &amp; Rural Affairs - Strike Everything-Adopted",
        body,
    )
    t = M.page_title(p)
    assert t and (t["bill"], t["chamber"], t["body"], t["strike_everything"], t["status"]) == (
        "SCR1049", "house", "Land, Agriculture & Rural Affairs", True, "adopted")  # fmt: skip
    r = M.read_file(p)
    assert r is not None
    assert r["strike_everything"] is True and r["strike_everything_source"] == "title"
    assert r["title"].startswith("SCR1049 - 552R") and "title_mismatch" not in r
    # the title disagrees: reported, the heading's bill and the file's committee kept
    q = _amendment_page(d, "H.2410NATURAL RESOURCES ENERGY & WATER.DOCX.htm",
                        "HB2411 - 552R - H-Commerce-Proposed", "AMENDMENTS TO H.B. 2410</p><p>Page 1, line 3, strike x x x x x x x x")  # fmt: skip
    r = M.read_file(q)
    assert r is not None
    assert (r["bill"], r["committee"], r["strike_everything"]) == ("HB2410", "NATURAL RESOURCES ENERGY & WATER", False)
    assert r["title_mismatch"] == ["bill HB2411", "status proposed", "committee Commerce"]
    # a floor amendment's title names its sponsor; a member's draft code is not compared with a committee
    f = _amendment_page(tmp_path / "53leg_2R" / "adopted", "S.2062SMITH0442.docx.htm",
                        "HB2062 - 532R - S-Smith flr amend (ref COMPS) adopted-Adopted", "AMENDMENTS TO H.B. 2062</p><p>Page 1, line 3, strike x x x x x x x x")  # fmt: skip
    rf = M.read_file(f)
    assert rf is not None and "title_mismatch" not in rf


def test_a_pdf_keeps_its_own_reading():
    assert M.page_title(Path("H.SCR1049LAND AGRICULTURE  RURAL AFFAIRS.pdf")) is None


_OCR_FIXTURE = Path(__file__).parent / "fixtures" / "amendments_ocr" / "S.1237RAGE.PDF"  # a 2025 scan, no text layer


def _ocr_row_checks(r):
    assert r["text_from"] == "ocr"
    assert (r["bill"], r["chamber"], r["committee"]) == ("SB1237", "senate", "RAGE")
    assert r["strike_everything"] and r["strike_everything_source"] == "text"
    assert r["cites"] == ["41-710.03"]


def test_a_scan_with_no_text_layer_reads_its_cached_ocr(tmp_path, monkeypatch):
    import shutil

    shutil.copy(_OCR_FIXTURE, tmp_path)
    shutil.copy(_OCR_FIXTURE.with_name(_OCR_FIXTURE.name + M.OCR_SUFFIX), tmp_path)
    monkeypatch.setattr(M, "ocr_pdf", lambda p: (_ for _ in ()).throw(AssertionError("re-read a cached scan")))
    _ocr_row_checks(M.read_file(tmp_path / _OCR_FIXTURE.name))


def test_a_text_layer_row_says_nothing_of_ocr(tmp_path):
    p = tmp_path / "s.1001jud.htm"
    p.write_text("<p>COMMITTEE ON JUDICIARY</p><p>SENATE AMENDMENTS TO S.B. 1001</p><p>" + "Page 1, line 2, strike. " * 5)
    r = M.read_file(p)
    assert r is not None and "text_from" not in r


@pytest.mark.slow
def test_a_scan_with_no_text_layer_is_read_by_tesseract_and_cached(tmp_path):
    import shutil

    if not shutil.which("tesseract"):
        pytest.skip("tesseract not installed")
    shutil.copy(_OCR_FIXTURE, tmp_path)
    p = tmp_path / _OCR_FIXTURE.name
    _ocr_row_checks(M.read_file(p))
    assert "STRIKE EVERYTHING" in p.with_name(p.name + M.OCR_SUFFIX).read_text().upper()


def test_a_proposed_scan_is_not_read(tmp_path, monkeypatch):
    import shutil

    for sub in ("adopted", "proposed"):
        (tmp_path / sub).mkdir()
    shutil.copy(_OCR_FIXTURE, tmp_path / "adopted")
    shutil.copy(_OCR_FIXTURE.with_name(_OCR_FIXTURE.name + M.OCR_SUFFIX), tmp_path / "adopted")
    shutil.copy(_OCR_FIXTURE, tmp_path / "proposed" / "S.1237SMITH.PDF")
    shutil.copy(_OCR_FIXTURE.with_name(_OCR_FIXTURE.name + M.OCR_SUFFIX), tmp_path / "proposed" / "S.1237SMITH.PDF.ocr.txt")
    monkeypatch.setattr(M, "ocr_pdf", lambda p: (_ for _ in ()).throw(AssertionError("read a scan")))
    assert [r["file"] for r in M.read_session(tmp_path, {})] == ["S.1237RAGE.PDF"]


# 2005's House proposed strike-everything drafts named for Pearce (h.2035-se-pearce.doc.htm) and the Senate's floor
# amendments named for the senator (s.1228waring.doc.htm): the headings as azleg.gov's files print them
_APPROP_P_2035 = (
    "Forty-seventh Legislature Approp(P)\nFirst Regular Session H.B. 2035\nPROPOSED\nHOUSE OF REPRESENTATIVES\n"
    "AMENDMENTS TO H.B. 2035\n(Reference to printed bill)\nStrike everything after the enacting\nclause and insert:\n"
)
_APPROP_P_2113 = (
    "Forty-seventh Legislature Approp\n(P)\nFirst Regular Session H.B. 2113\nPROPOSED\nHOUSE OF REPRESENTATIVES\n"
    "AMENDMENTS TO H.B. 2113\n(Reference to printed bill)\nStrike everything after the enacting\nclause and insert:\n"
)
_APP_2035 = (
    "Forty-seventh Legislature \nFirst Regular Session \nCOMMITTEE ON APPROPRIATIONS (P)\nHOUSE OF REPRESENTATIVES\n"
    "AMENDMENTS TO H.B. 2035\n(Reference to printed bill)\nStrike everything after the enacting\nclause and insert:\n"
)
_WARING_1228 = (
    "Forty-seventh Legislature Waring\nFirst Regular Session S.B. 1228\nSENATE AMENDMENTS TO S.B. 1228\n"
    '(Reference to printed bill)\nPage 1, line 12, strike "the" insert "a"\n'
)


def test_heading_committee_forms_of_other_sessions():
    assert M.header_committee(_APPROP_P_2035) == "Approp (P)"
    assert M.header_committee(_APPROP_P_2113) == "Approp (P)"
    assert M.abbreviates("APP", "Approp (P)")
    # 2002: the session broken over two lines; 2005: "K-12 / Education"; 2008: an apostrophe
    assert M.header_committee("Forty-fifth Legislature Health\nSecond Regular\nSession S.B. 1037\n") == "Health"
    assert M.header_committee("Forty-seventh Legislature K-12\nEducation\nFirst Regular Session S.B. 1007\n") == "K-12 Education"
    assert M.header_committee("Forty-eighth Legislature \nO'Halleran \nSecond Regular Session \n") == "O'Halleran"
    assert M.header_committee("Forty-seventh Legislature \nFirst Regular Session \nCOMMITTEE ON APPROPRIATIONS (P)\n") is None


def test_member_codes_and_surname_keys():
    assert M.member_code("PEARCE") == ("PEARCE", "")
    assert M.member_code("PEARCE441") == ("PEARCE", "")
    assert M.member_code("BENNETT_2") == ("BENNETT", "")
    assert M.member_code("ALLEN S0306") == ("ALLEN", "S")
    assert M.member_code("DOWNING FL") == ("DOWNING", "")
    assert M.member_code("NATURAL RESOURCES ENERGY & WATER") is None
    assert M.surname_keys('Burns, Robert "Bob"') == {"burns"}
    assert M.surname_keys("O'Halleran, Tom") == {"ohalleran", "halleran"}
    assert M.surname_keys("Kate Brophy McGee") == {"mcgee"}
    roster = {"senate": {"waring", "allen"}, "house": {"pearce"}}
    assert M.member_named("PEARCE", roster, []) == "Pearce"
    assert M.member_named("ALLEN S0306", roster, []) == "Allen, S"
    assert M.member_named("APP", roster, ["Appropriations (B)"]) is None


def _page(d: Path, name: str, text: str) -> None:
    d.mkdir(parents=True, exist_ok=True)
    body = "".join(f"<p>{line}</p>" for line in text.splitlines())
    (d / name).write_text(f"<html><body>{body}{'<p>x x x x x x x x</p>' * 5}</body></html>")


def test_a_member_s_name_is_never_the_committee(tmp_path):
    """h.2035-se-pearce.doc.htm (2005) was written with committee "PEARCE": the Senate's floor amendments by Pearce
    (s.1070pearce.doc.htm) put PEARCE among the session's committee codes. A member's draft takes the committee its
    heading names (Approp(P): the bill's adopted APP); an adopted surname code is the member's floor amendment."""
    files = tmp_path / "47leg_1R"
    pearce_1070 = _WARING_1228.replace("Waring", "Pearce").replace("1228", "1070")
    _page(files / "adopted", "h.2035-se-app.doc.htm", _APP_2035)
    _page(files / "adopted", "s.1228waring.doc.htm", _WARING_1228)
    _page(files / "adopted", "s.1070pearce.doc.htm", pearce_1070)
    # an adopted file named for Pearce that is Appropriations' own amendment (2005's H.2382-SE-PEARCE.DOC.htm)
    _page(files / "adopted", "H.2382-SE-PEARCE.DOC.htm", _APP_2035.replace("2035", "2382"))
    _page(files / "proposed", "h.2035-se-pearce.doc.htm", _APPROP_P_2035)
    _page(files / "proposed", "h.2113-se-pearce.doc.htm", _APPROP_P_2113)
    _page(files / "proposed", "h.2200-se-pearce.doc.htm", _APPROP_P_2035.replace("Approp(P)", "Pearce").replace("2035", "2200"))
    sdir = tmp_path / "ars" / "2005" / "47th-legislature-1st-regular-session"
    sdir.mkdir(parents=True)
    (sdir / "members.md").write_text(
        "## Senate\n\n| name | party |\n|---|---|\n| Waring, Jim | R |\n| Pearce, Russell | R |\n\n"
        "## House\n\n| name | party |\n|---|---|\n| Pearce, Russell | R |\n"
    )
    (sdir / "committees.md").write_text(
        "## House\n\n| committee | role | name |\n|---|---|---|\n| Appropriations (B) | chair | x |\n"
    )
    rows = {r["file"]: r for r in M.read_session(files, {}, sdir)}
    pick = {f: (r["committee"], r["floor_sponsor"]) for f, r in rows.items()}
    assert pick == {
        "h.2035-se-app.doc.htm": ("APP", None),
        "s.1228waring.doc.htm": (None, "Waring"),
        "s.1070pearce.doc.htm": (None, "Pearce"),
        "H.2382-SE-PEARCE.DOC.htm": ("APP", None),
        "h.2035-se-pearce.doc.htm": ("APP", None),  # the bill's adopted code for Approp (P)
        "h.2113-se-pearce.doc.htm": ("APP", None),  # the session's
        "h.2200-se-pearce.doc.htm": (None, "Pearce"),  # its heading names the member: no committee is read
    }


def test_member_code_forms_of_other_sessions():
    assert M.member_code("F1-CAMPBELL CH") == ("CAMPBELL", "CH")  # 2009
    assert M.member_code("F1-THORPE NUMBER 1") == ("THORPE", "")  # 2015
    assert M.member_code("SINEMA FLOOR AMENDMENT") == ("SINEMA", "")  # 2008
    assert M.member_code("SCHAPIRA SUBSTITUTE TO ANDERSON") == ("SCHAPIRA", "")
    assert M.member_code("FARNSWORTH E. (12)") == ("FARNSWORTH", "E")  # 2019
    assert M.member_code("GOWAN SE.1") == ("GOWAN", "")  # 2026
    assert M.member_code("BOLICK.1") == ("BOLICK", "")  # 2025
    assert M.member_code("WAYS AND MEANS") is None
    assert M.member_code("BENNETTFLOOR") == ("BENNETT", "")  # 2000
    assert M.member_code("HATATHLIEFloor") == ("HATATHLIE", "")  # 2025
    split = "Forty-fifth Legislature NICHOLS\nFirst Regular Session S.B.\n1225\nNICHOLS FLOOR\nAMENDMENT\nSENATE\n"
    assert M.member_named("NICHOLS", {"senate": {"bee"}}, [], split) == "Nichols"
    # 2001's roster as read lacks Nichols: the amendment's own "NICHOLS FLOOR AMENDMENT" heading names him
    text = "Forty-fifth Legislature Nichols\nFirst Regular Session S.B. 1225\nNICHOLS\nFLOOR AMENDMENT\nSENATE\n"
    assert M.member_named("NICHOLS", {"senate": {"bee"}}, [], text) == "Nichols"
    assert M.member_named("NICHOLS", {"senate": {"bee"}}, []) is None


def _html(p, text):
    p.write_text("<html><body>" + "".join(f"<p>{line}</p>" for line in text.splitlines()) + "</body></html>")
    return p


def test_a_memorials_amendment_is_the_memorials(tmp_path):
    # 1997 "s.1001rul.scm.htm" (43leg/1r/adopted) and 2000 "s.1005scm1056fs.doc.htm" (44leg/2r/proposed): S.C.M., not S.B.
    r = M.read_file(_html(tmp_path / "s.1001rul.scm.htm", (
        "Senate Amendments to S.C.M. 1001\nForty-third Legislature\nFirst Regular Session\nRULES\n"
        "SENATE AMENDMENTS TO S.C.M. 1001\n(Reference to printed memorial)\n"
        'Page 1, line 3, strike "section" insert "sections"; after "431" insert ", 432 and 433"\n')))  # fmt: skip
    assert r and (r["bill"], r["committee"]) == ("SCM1001", "RUL")
    r = M.read_file(_html(tmp_path / "s.1005scm1056fs.doc.htm", (
        "Forty-fourth Legislature\nSecond Regular Session\nFS\nSENATE AMENDMENTS TO S.C.M. 1005\n"
        "(Reference to printed memorial)\nPage 1, line 3, strike \"section\" insert \"sections\"\n")))  # fmt: skip
    assert r and (r["bill"], r["committee"]) == ("SCM1005", "FS")
    r = M.read_file(_html(tmp_path / "s.2003ges.hcm.htm", (
        "Forty-fourth Legislature\nFirst Regular Session\nGES\nSENATE AMENDMENTS TO H.C.M. 2003\n"
        "(Reference to House engrossed memorial)\nPage 1, line 3, strike \"section\" insert \"sections\"\n")))  # fmt: skip
    assert r and (r["bill"], r["committee"]) == ("HCM2003", "GES")


def test_strike_everything_after_enacting_clause_without_the():
    # 2009 SB1256 "S.1256NRIPD.pdf" (49leg/1r/adopted): the drafters left out "the"
    text = (
        "SENATE AMENDMENTS TO S.B. 1256 \n(Reference to printed bill) \n \nStrike everything after enacting clause and "
        'insert: \n1 \n"Section 1.'
    )
    assert M._SE.search(text)
    assert M._SE.search('Strike everything after enacting\nclause and insert:\n"Section 1.')  # 2000 HB2710's
    assert not M._SE.search("strike everything after line 4")


def test_a_fiscal_notes_spaced_revised_is_revised(tmp_path):
    from azlex_tools.bill_status import bill_status_fiscal_notes as F

    # 2001 hb2475r: the header prints "R E V I S E D" above the bill number
    p = tmp_path / "hb2475r.doc.htm"
    p.write_text("<p>R E V I S E D</p><p>BILL # HB 2475</p><p>TITLE: taxes; corporate reduction</p><p>SPONSOR: May</p>"
                 "<p>STATUS: House Engrossed</p><p>FISCAL YEAR 2001 2002 2003 EXPENDITURES General Fund</p>")  # fmt: skip
    assert F.read_file(p)["revised"] is True  # pyright: ignore[reportOptionalSubscript]
    p.write_text(p.read_text().replace("R E V I S E D", ""))
    assert F.read_file(p)["revised"] is False  # pyright: ignore[reportOptionalSubscript]


def test_a_fiscal_notes_sponsor_and_status_printed_before_their_empty_labels():
    from azlex_tools.bill_status import bill_status_fiscal_notes as F

    # 2004 sb1176.doc.pdf: the layout prints the sponsor and status after the title, the labels empty after them
    got = F.header_fields("BILL # SB 1176 TITLE: ASRS; retiree health insurance Arzberger As Introduced SPONSOR: STATUS: "
                          "REQUESTED BY: Senate PREPARED BY: Timothy Sweeney FISCAL ANALYSIS Description")  # fmt: skip
    assert (got["title"], got["sponsor"], got["status"], got["requested_by"]) == (
        "ASRS; retiree health insurance", "Arzberger", "As Introduced", "Senate")  # fmt: skip
    # a title that only ends like a status, its own labels filled, is left alone
    got = F.header_fields("BILL # HB 2001 TITLE: schools; As Introduced SPONSOR: Gray STATUS: House Engrossed FISCAL")
    assert (got["title"], got["sponsor"], got["status"]) == ("schools; As Introduced", "Gray", "House Engrossed")
