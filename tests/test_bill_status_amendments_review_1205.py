"""The review of 2026-12-05: a committee's code in a file's name is not a floor sponsor where the heading names the
committee; a floor sponsor's name whole from the file's name; a proposed copy of an adopted file left out whatever its
extensions. The file names and first lines are the real files' (``data/research/legtext/files``), cut short."""

from pathlib import Path

from azlex_tools.bill_status import bill_status_amendments as M

_BODY = 'Page 1, line 14, strike "a site for a new cemetery" insert "several sites for a new cemetery"\n'


def _write(p: Path, text: str) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.suffix.lower() == ".pdf":
        import pymupdf

        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_text((50, 50), text, fontsize=9)
        doc.save(p)
    else:
        p.write_text("<html><body>" + "".join(f"<p>{line}</p>" for line in text.splitlines()) + "</body></html>")
    return p


def test_a_committee_heading_overrules_a_code_read_as_a_sponsor(tmp_path):
    d = tmp_path / "45leg_1R"
    _write(d / "adopted" / "s.2313fin#2.doc.htm",
           "Forty-fifth Legislature ON\nREREFERRAL\nFirst Regular Session H.B. 2313\nCOMMITTEE\nON FINANCE\nSENATE\n"
           "AMENDMENTS TO H.B. 2313\n(Reference\nto House engrossed bill)\n" + _BODY)  # fmt: skip
    _write(d / "adopted" / "h.2404-se2-eut.doc.htm",
           "CORRECTED\n2/18/02\nForty-fifth Legislature\nSecond Regular\nSession\n"
           "COMMITTEE ON ENERGY, UTILITIES AND TECHNOLOGY\nHOUSE OF REPRESENTATIVES\nAMENDMENTS TO H.B. 2404\n"
           "(Reference to printed bill)\nStrike everything after the\nenacting clause and insert:\n" + _BODY)  # fmt: skip
    _write(d / "adopted" / "H.SCR1042-SE2-JUD.pdf",
           "Forty-eighth Legislature\nON REREFERRAL\nSecond Regular Session\nCOMMITTEE ON JUDICIARY\n"
           "HOUSE OF REPRESENTATIVES AMENDMENTS TO S.C.R 1042\n(Reference to Senate engrossed concurrent resolution)\n"
           + _BODY)  # fmt: skip
    _write(d / "adopted" / "h.hcm2005-cma.doc.htm",
           "Forty-sixth Legislature\nFirst Regular\nSession\nCOMMITTEE ON COMMERCE AND MILITARY AFFAIRS\n"
           "HOUSE OF REPRESENTATIVES\nAMENDMENTS TO H.C.M. 2005\n(Reference to printed\nconcurrent memorial)\n" + _BODY)  # fmt: skip
    # a proposed draft: its committee in its first lines ("Forty-sixth Legislature Government")
    _write(d / "proposed" / "s.1151232gov#5.doc.htm",
           "Forty-sixth Legislature Government\nFirst Regular Session S.B.\n1151\nPROPOSED AMENDMENT #5\nSENATE AMENDMENTS TO\n"
           "S.B. 1151\n(Reference to printed\nbill)\n" + _BODY)  # fmt: skip
    got = {r["file"]: (r["committee"], r["floor_sponsor"]) for r in M.read_session(d, {})}
    assert got == {
        "s.2313fin#2.doc.htm": ("FIN", None),
        "h.2404-se2-eut.doc.htm": ("EUT", None),
        "H.SCR1042-SE2-JUD.pdf": ("JUD", None),
        "h.hcm2005-cma.doc.htm": ("CMA", None),  # not "A": the memorial's "cm" is the bill's only before its number
        "s.1151232gov#5.doc.htm": ("GOV", None),
    }


def test_a_floor_sponsor_s_name_whole(tmp_path):
    cases = {
        # the resolution's kind is stripped only as its own token: "crandell" keeps its "cr"
        "scr1003crandell300.pdf": (
            "Bill Number: S.C.R. 1003\nCrandell Floor Amendment\nReference to: printed resolution\n"
            "FLOOR AMENDMENT EXPLANATION\nLimits the application of reauthorization measure requirements\n",
            "Crandell",
        ),
        "H.2016 Floor Amendment P. Contreras.pdf": (
            "HOUSE FLOOR AMENDMENT EXPLANATION\nBill Number: HB 2016\nContreras P\nThe 10-line amendment to H.B. 2016 in "
            "P. Contreras' name dated 2/16/2023\nFifty-sixth Legislature\nContreras P\nFirst Regular Session\n",
            "Contreras",
        ),
        # no name in the file's: the heading's "SINEMA FLOOR AMENDMENT"
        "h.hb2539 floor amendment2.pdf": (
            "Forty-eighth Legislature\nSinema\nSecond Regular Session\nH.B. 2539\nSINEMA FLOOR AMENDMENT\n"
            "HOUSE OF REPRESENTATIVES AMENDMENTS TO H.B. 2539\n(Reference to Printed Bill)\n",
            "Sinema",
        ),
        "2264floorbrophy mcgee.pdf": (
            "Fifty-second Legislature\nBrophy Mcgee\nSecond Regular Session\nH.B. 2264\n"
            "BROPHY MCGEE SUBSTITUTE FLOOR AMENDMENT\nHOUSE OF REPRESENTATIVES AMENDMENTS TO H.B. 2264\n",
            "Brophy Mcgee",
        ),
        "H.2223FloorMARSHALLcorrected.pdf": (
            "HOUSE FLOOR AMENDMENT EXPLANATION\nBill Number: HB 2223\nMarshall\n- Removes the US Bureau of Land "
            "Management and replaces it with the State Land Department\n",
            "Marshall",
        ),
    }
    for name, (text, sponsor) in cases.items():
        r = M.read_file(_write(tmp_path / name, text))
        assert r is not None, name
        assert (r["floor_sponsor"], r["committee"]) == (sponsor, None), name


def test_sponsor_of():
    assert M.sponsor_of("BROPHY MCGEE 2") == "Brophy Mcgee"
    assert M.sponsor_of(" Amendment P. Contreras") == "Contreras"
    assert M.sponsor_of("MARSHALLcorrected") == "Marshall"
    assert M.sponsor_of(" amendment2") is None
    assert M.sponsor_of("BARTO_Merged") == "Barto"
    assert M.sponsor_of("POWERS HANNLEY") == "Powers Hannley"
    assert M.sponsor_of("ugenti-rita") == "Ugenti-Rita"


def test_a_proposed_copy_of_an_adopted_file_by_its_stem(tmp_path):
    d = tmp_path / "56leg_2R"
    text = ("Fifty-sixth Legislature\nBennett\nSecond Regular Session\nS.B. 1429\nBENNETT FLOOR AMENDMENT\n"
            "SENATE AMENDMENTS TO S.B. 1429\n(Reference to printed bill)\n" + _BODY)  # fmt: skip
    _write(d / "adopted" / "S.1429FLOORBENNETT1.PDF", text)
    _write(d / "proposed" / "S.1429FLOORBENNETT1.DOCX.htm", text)
    rows = M.read_session(d, {})
    assert [(r["file"], r["status"], r["floor_sponsor"]) for r in rows] == [("S.1429FLOORBENNETT1.PDF", "adopted", "Bennett")]


def test_committee_name_with_lost_ampersand(tmp_path):
    # azleg.gov's file names drop the "&" of a committee's name and keep both spaces around it
    folder = tmp_path / "56leg_1R" / "adopted"
    folder.mkdir(parents=True)
    p = folder / "h.2706health  human services.docx.htm"
    p.write_text("<html><body><p>HOUSE OF REPRESENTATIVES AMENDMENTS TO H.B. 2706</p><p>Page 1, line 3, strike</p></body></html>")
    r = M.read_file(p)
    assert r is not None and r["committee"] == "HEALTH & HUMAN SERVICES"


def test_cites_sort_the_same_way_every_run():
    from azlex_tools.bill_status.bill_status_amendments import cite_key

    cites = ["36-2201.1", "36-2201.01", "9-1011", "13A-101", "13-101", "9-101"]
    want = ["9-101", "9-1011", "13-101", "13A-101", "36-2201.01", "36-2201.1"]
    for order in (cites, list(reversed(cites)), sorted(cites)):
        assert sorted(order, key=cite_key) == want


def test_of_two_members_of_one_surname_the_one_serving_while_the_session_sat():
    import sqlite3

    from azlex_tools import index

    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    slug = "51st-legislature-2nd-regular-session"
    con.execute(
        "INSERT INTO sessions (slug, year, legislature, session, convened, sine_die) VALUES (?, 2014, 51, '2nd Regular Session',"
        " '2014-01-13', '2014-04-24')",
        (slug,),
    )
    for mid, name in ((9686, "Chester Crandell"), (9687, "Alice Crandell")):
        con.execute(
            "INSERT INTO members (id, session_slug, year, chamber, name, surname_key, name_key) VALUES (?, ?, 2014, 'senate', ?, ?, ?)",
            (mid, slug, name, *index.name_keys(name)),
        )
    # Chester Crandell died 2014-08-04; Alice Crandell seated 2014-09-24, after the session's sine die
    con.execute(
        "INSERT INTO member_changes (session_slug, legislature, chamber, left_member_id, left_name, left_date,"
        " successor_member_id, successor_name, seated_date) VALUES (?, 51, 'senate', 9593, 'Chester Crandell', '2014-08-04',"
        " 9687, 'Alice Crandell', '2014-09-24')",
        (slug,),
    )
    assert index._serving_in_session(con, slug, {9686, 9687}) == {9686}
    # no change dates them: both stay, and the sponsor stays unlinked
    assert index._serving_in_session(con, slug, {9686, 1}) == {9686, 1}
