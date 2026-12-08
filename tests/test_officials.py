import pytest

from azlex_tools.people import officials as of


@pytest.mark.parametrize(
    "line, office",
    [
        ("GOVEITIOT .evierieieeiecienieninieneeenaereeeeseceesnesssesasseesse JANET NAPOLITANO", "Governor"),
        ("TTEASULET ...veeeeeeeerereeereiieseecneeseneennneeenenseneenes DAVID AL PETERSEN", "State Treasurer"),
        ("Vice Chief JUStiCe ...cvvvirienereceeeeeicerececneececrie.. REBECCA WHITE BERCH", "Vice Chief Justice"),
        ("SEC’Y OF STATE—Wesley Bolin (D).......203 Capitol Bldg., Phoenix", "Secretary of State"),
        ("Supt. Public Instruction", "Superintendent of Public Instruction"),
        ("STATE OF ARIZONA", None),
    ],
)
def test_an_office_is_known_through_its_misreadings(line, office):
    got = of.match_office(line)
    assert (got[0] if got else None) == office


def test_the_officials_lists_of_three_eras():
    lines = [
        # Laws 1937: office, name, address; an office alone on its line takes the next line's name
        "LIST OF ELECTIVE ARIZONA STATE",
        "OFFICIALS",
        "OFFICE NAME ADDRESS",
        "Supreme Court",
        "Chief Justice. A. G. McAlister ..........State House",
        "Governor..............R. C. Stanford......_......_State House",
        "Secretary of State... .....",
        "James H. Kerby .........State House",
        "Corporation Commission",
        "Chairman Wilson T. Wright........(State",
        # Laws 1953: the office, a dash, the name and party
        "STATE ELECTIVE OFFICIALS",
        "ATTY GENERAL—Ross F. Jones (R).....108 Capitol Bldg., Phoenix",
        # Laws 1990: capitals after a leader, the members of Congress in district order
        "ARIZONA ELECTED U.S. OFFICIALS",
        "Senator. iiceeeeeceeeeeee.. DENNIS DeCONCINI",
        "Representative (District 1)_____._________..____.________ JOHN J. RHODES III",
        # Laws 2005: "(District 2)" misread; the list runs in district order
        "Representative (ISICt 2) ...ccovvrieieerciniiniiiicinniccescsenssecessesssensenssesnenennenss MORRIS K. UDALL",
        "I Chief Justice Charles E. Jones retired upon his 70* birthday",
    ]
    got = [(o["body"], o["office"], o["name"], o["party"], o["district"]) for o in of.parse_lines(lines)]
    assert got == [
        ("Supreme Court", "Chief Justice", "A. G. McAlister", None, None),
        ("State", "Governor", "R. C. Stanford", None, None),
        ("State", "Secretary of State", "James H. Kerby", None, None),
        ("Corporation Commission", "Chairman", "Wilson T. Wright", None, None),
        ("State", "Attorney General", "Ross F. Jones", "R", None),
        ("Congress", "Senator", "DENNIS DeCONCINI", None, None),
        ("Congress", "Representative", "JOHN J. RHODES III", None, 1),
        ("Congress", "Representative", "MORRIS K. UDALL", None, 2),
    ]


def test_the_officials_file_round_trips(tmp_path):
    session = tmp_path / "1990" / "39th-legislature-2nd-regular-session"
    session.mkdir(parents=True)
    rows = [
        {"body": "State", "office": "Governor", "name": "ROSE MOFFORD", "party": None, "district": None, "note": None},
        {
            "body": "Congress",
            "office": "Representative",
            "name": "JON KYL",
            "party": "R",
            "district": 4,
            "note": "appointed 3/1/90",
        },
    ]
    path = session / of.OUT_NAME
    path.write_text(of.render_session(session, rows, ["20932 p5"]))
    assert of.load_session(path) == rows
    assert 'governor: "ROSE MOFFORD"' in path.read_text()


def test_a_change_of_governor_and_an_unreadable_office_word():
    """Laws 1978: the governor who resigned, the one who died and the one who followed, the notes in parentheses;
    Laws 2023: the list's first line, its office word misread past matching. Laws 1955: a judge's name is no office."""
    got = of.parse_lines(
        [
            "ARIZONA ELECTED STATE OFFICIALS",
            "Governor... __.__(resigned 10/77) -_-.________RAUL H. CASTRO",
            "ceeoeo---_(deceased 8/78) ---.......___.__._WESLEY BOLIN",
            "Ce eieieeiiiiiiiiieieeeeeeeoo--.-_._BRUCE BABBITT",
            "Secretary of State -______________.____.____._____._WESLEY BOLIN",
            "Attorney General ______.._.._________._____._____. BRUCE BABBITT",
            "eee... JACK LaSOTO",
        ]
    )
    assert [(o["office"], o["name"], o["note"]) for o in got][-2:] == [
        ("Attorney General", "BRUCE BABBITT", None),
        ("Attorney General", "JACK LaSOTO", None),
    ]
    got = got[:-2]
    assert [(o["office"], o["name"], o["note"]) for o in got] == [
        ("Governor", "RAUL H. CASTRO", "resigned 10/77"),
        ("Governor", "WESLEY BOLIN", "deceased 8/78"),
        ("Governor", "BRUCE BABBITT", None),
        ("Secretary of State", "WESLEY BOLIN", None),
    ]
    first = of.parse_lines(
        [
            "ARIZONA ELECTED STATE OFFICIALS",
            "KOVEIIOL oi osminnsini shes susie TT m—— KATIE HOBBS",
            "Secretary of State ASS AE a as ssas ARTIAN FONTES",
            "AHOIIRY GRIEF ccc coinnsisimamivninanimimasmmisiarmss nnn ane KRIS MAYES",
            "RL I A RR SE IGIMBERLY-YEE",
        ]
    )
    assert [o["office"] for o in first] == ["Governor", "Secretary of State"]  # a garbled office is no successor
    first = first[:1]
    assert [(o["office"], o["name"].split()[-1]) for o in first] == [("Governor", "HOBBS")]
    assert of.match_office("Gordon Farley—Santa Cruz...........cccoooeeeeiiiiiieeeieeeennn.......Nogales") is None


def test_notes_on_their_own_lines_and_garbled_offices_below_a_single_office():
    """Laws 2009 (the notes under the governor and Secretary of State) and Laws 2020 (a justice and a senator, their
    office words misread, under the Treasurer)."""
    got = of.parse_lines(
        [
            "ARIZONA ELECTED STATE OFFICIALS",
            "Governor .......... JANET NAPOLITANO",
            "(Confirmed as U.S. Secretary of Homeland Security January 20, 2009)",
            "Secretary Of State .....cccoceeieveriieieerciereeieseere renee eee seeeseeeeneee. JAN BREWER",
            "(Secretary of State until January 21, 2009)",
            "Treasurer ..........cccccoovvvvieiiiiieee KIMBERLY YEE",
            "TUBER cic cssin sissies isin sspie sista pismnsismsmasssna WILLIAM GC. MONTGOMERY",
            "SeNBLOL,....o. pss rpm nes ns srmpaneen nw KYRSTEN SINEMA",
        ]
    )
    assert [(o["office"], o["name"]) for o in got] == [
        ("Governor", "JANET NAPOLITANO"),
        ("Secretary of State", "JAN BREWER"),
        ("State Treasurer", "KIMBERLY YEE"),
    ]
    assert got[0]["note"].startswith("Confirmed as U.S. Secretary")


def test_successors_with_their_notes():
    """Laws 2006 and 2018: a treasurer resigned and the one appointed or sworn in after, each with a note."""
    got = of.parse_lines(
        [
            "ARIZONA ELECTED STATE OFFICIALS",
            "Treasurer .........cocceceeeenvecennneennn..... (resigned effective 11/30/06)...DAVID A. PETERSEN",
            "rrr reese eens ssneenesn (@Ppointed on 12/01/06) ....... J. ELLIOTT HIBBS",
            "Treasurer... (resigned effective April 3, 2018)................JEFF DeWITT",
            "(sworn in April 17, BOVE) EILEEN KLEIN",
        ]
    )
    assert [(o["name"], o["note"]) for o in got] == [
        ("DAVID A. PETERSEN", "resigned effective 11/30/06"),
        ("J. ELLIOTT HIBBS", "@Ppointed on 12/01/06"),
        ("JEFF DeWITT", "resigned effective April 3, 2018"),
        ("EILEEN KLEIN", "sworn in April 17, BOVE"),
    ]


def test_a_misread_party_mark_still_ends_the_name():
    """Laws 1950-71 as the single-block re-reads give them: "Carl Hayden (OD) Phoenix", "Paul Fannin (RY PROCDIX"."""
    for line, name, party in [
        ("SENATORS—Carl Hayden (OD) Phoenix", "Carl Hayden", "D"),
        ("SENATORS—Carl Hayden (ID) PhOERDIEX", "Carl Hayden", "D"),
        ("SENATORS: Carl Hayden (DD) PROCHEX", "Carl Hayden", "D"),
        ("SENATORS: Paul Fannin (RB) ROSNIX", "Paul Fannin", "R"),
        ("SENATORS: Paul Fannin (RY PROCDIX", "Paul Fannin", "R"),
        ("Mine Inspector—Edward (Ed) Massey (D)", "Edward (Ed) Massey", "D"),
    ]:
        assert of._name(line.split("—" if "—" in line else ":", 1)[1])[:2] == (name, party)


def test_the_pages_own_reading_where_only_it_is_well_formed():
    """Laws 1968: the block re-read garbles Rhodes and Udall; the page OCR has them. A clean block reading is kept."""
    head = ["ARIZONA ELECTED U.S. OFFICIALS", "SENATORS—Carl Hayden (D) Phoenix", "Paul Fannin (R) Phoenix", "REPRESENTATIVES:"]
    block = of.parse_lines(
        head
        + [
            "Dist: i T=—JONN J. RNOACS (IR) cee reerercercieres MESS",
            "Dist 2=—=MOrriSi EK. AAI I(ID)-...cemercccess LUCSON",
            'Dist." 3—Sam Steiger (RB)... rrrerermer wPrescott',
        ]
    )
    plain = of.parse_lines(
        head
        + [
            "Dist. 1—John J. Rhodes (R)...cccccccceueunnen",
            "Dist. 2—Morris K. Udall (D).",
            "Dist. 3—SAMISIEIZET (RR) recsser Prescott",
        ]
    )
    got = [(o["name"], o["district"]) for o in of.prefer_well_formed(block, plain) if o["office"] == "Representative"]
    assert got == [("John J. Rhodes", 1), ("Morris K. Udall", 2), ("Sam Steiger", 3)]
    assert of._well_formed("JOHN J. RHODES III") and of._well_formed("Edward (Ed) Massey")
    assert not of._well_formed("MOrris I. WARIL") and not of._well_formed("Sam SIeIger")


def test_a_better_reading_paired_by_order_alone_must_be_the_same_person():
    """Laws 2016: the page OCR lost a senator, so its second senator is McCain; Flake's misreading stays."""
    found = [
        {"body": "Congress", "office": "Senator", "name": n, "party": None, "district": None}
        for n in ("JOHN McCAIN", "JEFF. FLAICE")
    ]
    plain = [
        {"body": "Congress", "office": "Senator", "name": n, "party": None, "district": None}
        for n in ("JOHN McGAIN", "JOHN McCAIN")
    ]
    assert [o["name"] for o in of.prefer_well_formed(found, plain)] == ["JOHN McCAIN", "JEFF. FLAICE"]
    found = [{"body": "State", "office": "Attorney General", "name": "L OM HORNE", "party": None, "district": None}]
    plain = [{"body": "State", "office": "Attorney General", "name": "TOM HORNE", "party": None, "district": None}]
    assert of.prefer_well_formed(found, plain)[0]["name"] == "TOM HORNE"


def test_an_office_heading_is_never_a_holders_name():
    """Laws 1953: "AUDITOR—Mrs. Jewel W. Jordan" and then "SUPT. OF PUBLIC INSTRUCTION" on its own line, the
    superintendent's name on the next; Laws 1972: "REPRESENTATIVES:" then "UNITED STATES REPRESENTATIVES:"."""
    got = [
        (o["office"], o["name"])
        for o in of.parse_lines(
            [
                "STATE ELECTIVE OFFICIALS",
                "AUDITOR—Mrs. Jewel W. Jordan (D).....104 Capitol Bldg., Phoenix",
                "SUPT. OF PUBLIC INSTRUCTION",
                "M. L. Brooks (D).....106 Capitol Bldg., Phoenix",
                "ARIZONA ELECTED U.S. OFFICIALS",
                "REPRESENTATIVES:",
                "UNITED STATES REPRESENTATIVES:",
                "Dist. 1—John J. Rhodes (R).....Mesa",
            ]
        )
    ]
    assert not any(of._office_name(n) for _, n in got)
    assert ("Representative", "John J. Rhodes") in got


def test_an_unclosed_parenthesis_after_the_name_is_dropped():
    """Laws 1960: "W. W. (Skipper) Dick (Dormers" under "SUPT. OF PUBLIC INSTRUCTION": the address read as a word."""
    got = of.parse_lines(["STATE ELECTIVE OFFICIALS", "SUPT. OF PUBLIC INSTRUCTION", "W. W. (Skipper) Dick (Dormers"])
    assert [o["name"] for o in got] == ["W. W. (Skipper) Dick"]


def test_a_reading_s_officials_take_the_page_ocr_s_spacing_bodies_and_missed_members():
    """2017's reading: "TOMO'HALLERAN", "J OE HART", "McGREGOR1", justices under "State"; 1951's missed Patten."""
    seen = [
        {"body": "Congress", "office": "Representative", "name": "TOMO'HALLERAN", "party": None, "district": 1},
        {"body": "State", "office": "State Mine Inspector", "name": "J OE HART", "party": None, "district": None},
        {"body": "State", "office": "Chief Justice", "name": "RUTH V. McGREGOR1", "party": None, "district": None},
    ]
    found = [
        {"body": "Congress", "office": "Representative", "name": "TOM O'HALLERAN", "party": None, "district": 1},
        {"body": "Congress", "office": "Representative", "name": "Harold A. “Porque” Patten", "party": "D", "district": 2},
    ]
    got = of.with_page_ocr(seen, found)
    assert [(o["body"], o["name"]) for o in got] == [
        ("Congress", "TOM O'HALLERAN"),
        ("State", "JOE HART"),
        ("Supreme Court", "RUTH V. McGREGOR"),
        ("Congress", "Harold A. “Porque” Patten"),
    ]
    office = of.match_office("UNITED STATES REPRESENTATIVES:")
    assert office is not None and office[0] == "Representative"
    assert [o["name"] for o in of.parse_lines(["Commissioner...LEA MÁRQUEZ PETERSON"])] == ["LEA MÁRQUEZ PETERSON"]


def test_each_court_and_commission_under_its_own_heading_and_the_courts_page_left_out():
    rows = of.parse_lines(
        [
            "GOVERNOR—Ernest W. McFarland (D)....State House",
            "SUPREME COURT Name Address",  # 1957, 1973: the heading carries its columns
            "Chief Justice—Levi S. Udall (D) 209 Capitol Bldg.",
            "TAX COMMISSION Chairman—Thad M. Moore (D)...101 Capitol Bldg.",  # a reading runs the heading on (1958)
            "Member—Warren Peterson (D)...101 Capitol Bldg.",
            "U. 8. DISTRICT COURT IN ARIZONA",  # the courts' own page (1949-1962): federal and county judges
            "Judge Dave W. Ling ... Phoenix and Prescott",
            "Judge County County Seat",
        ]
    )
    assert [(o["body"], o["office"], o["name"]) for o in rows] == [
        ("State", "Governor", "Ernest W. McFarland"),
        ("Supreme Court", "Chief Justice", "Levi S. Udall"),
        ("Tax Commission", "Chairman", "Thad M. Moore"),
        ("Tax Commission", "Member", "Warren Peterson"),
    ]


def test_a_name_in_capitals_on_its_own_line_is_not_a_heading():
    rows = of.parse_lines(["Supreme Court", "Vice Chief Justice", "REBECCA WHITE BERCH", "Justice W. SCOTT BALES"])
    assert [(o["body"], o["office"], o["name"]) for o in rows] == [
        ("Supreme Court", "Vice Chief Justice", "REBECCA WHITE BERCH"),
        ("Supreme Court", "Justice", "W. SCOTT BALES"),
    ]


@pytest.mark.parametrize(
    "rest, want",
    [
        ("Dist. I-John J. Rhodes (R) .............oiuiiiiion.. Mesa", ("John J. Rhodes", "R", 1)),  # 1973: the 1 a letter
        ("Dist. 4—John B.Conlan (R) ................... Phoenix", ("John B. Conlan", "R", 4)),
        ("FEino M. Jacobson (R) .................... Capitol Building", ("Eino M. Jacobson", "R", None)),  # the dash
    ],
)
def test_a_misread_dash_or_district_number_stays_out_of_the_name(rest, want):
    assert of._name(rest) == want


def test_court_of_appeals_offices_and_the_division_chiefs_named_by_the_courts_list():
    """Laws 1973, p. 6: presiding judges are offices of their own, "Chief Judge" is not "Chief Justice", and the
    courts' list after the officials gives Division 1's chief and vice chief, printed above only as "Judge"."""
    lines = [
        "COURT OF APPEALS",
        "DIVISION 1. Dept. A",
        "Presiding Judge—Francis J. Donofrio(D) ........... Capitol Building",
        "Judge—Henry S. Stevens (R) .................... Capitol Building",
        "DIVISION 1. Dept. B",
        "Judge—FEino M. Jacobson (R) .................... Capitol Building",
        "DIVISION 2",
        "Chief Judge—James D. Hathaway (D) . ..... State Office Bldg., Tucson",
        "ARIZONA COURTS",
        "COURT OF APPEALS",
        "Eino M. Jacobson, Chief Judge",
        "Henry S. Stevens, Vice Chief Judge",
    ]
    got = [(o["office"], o["name"]) for o in of.parse_lines(lines)]
    assert got == [
        ("Presiding Judge", "Francis J. Donofrio"),
        ("Vice Chief Judge", "Henry S. Stevens"),
        ("Chief Judge", "Eino M. Jacobson"),
        ("Chief Judge", "James D. Hathaway"),
    ]


def test_a_court_of_appeals_judge_s_division_and_department_go_in_the_note():
    """Laws 1973, p. 6: each judge under "DIVISION 1. Dept. A", "DIVISION 2", so the two chief judges are told apart."""
    lines = [
        "COURT OF APPEALS",
        "DIVISION 1. Dept. B",
        "Judge—FEino M. Jacobson (R) .................... Capitol Building",
        "DIVISION 2",
        "Chief Judge—James D. Hathaway (D) . ..... State Office Bldg., Tucson",
        "DEPARTMENT B",
        "Judge—Lawrence Howard (R) ........... State Office Bldg., Tucson",
    ]
    got = [(o["name"], o["note"]) for o in of.parse_lines(lines)]
    assert got == [
        ("Eino M. Jacobson", "Division 1, Department B"),
        ("James D. Hathaway", "Division 2"),
        ("Lawrence Howard", "Division 2, Department B"),
    ]


def test_the_years_a_list_is_printed_for(tmp_path):
    # Laws 1936, 1st special session (Arizona Memory 20982), p. xix, as the page OCR reads it: the 1937-38 officials,
    # printed after Governor Moeur left office, so not the special session's
    page = (
        "LAWS OF ARIZONA xix\n\nLIST OF ELECTIVE ARIZONA STATE\nOFFICIALS\n\n1937—1938\n\nOffice: Name: Address:\n\n"
        "SUPREME COURT\nChief Justice—A. G. McAlister ........ State House\n"
    )
    assert of.printed_years(page) == (1937, 1938)
    assert of.printed_years("ELECTIVE STATE OFFICIALS 1953-1954\nGOVERNOR") == (1953, 1954)
    assert of.printed_years("Governor ........ JANICE K. BREWER") is None  # no heading
    pages = tmp_path / "session-laws" / "pages"
    pages.mkdir(parents=True)
    (pages / "p0019.md").write_text('---\nnode_id: "20982"\npage: 19\n---\n\n' + page, encoding="utf-8")
    assert of.list_page_years(tmp_path, ["20982 p19"]) == (1937, 1938)
    assert of.list_page_years(tmp_path, ["99999 p19"]) is None  # another volume's page


def test_the_index_leaves_out_a_list_printed_for_other_years_and_the_governor_taken_from_it(tmp_path):
    """Laws 1936, 1st special session: the volume's officials' page is the 1937-38 list (R. C. Stanford governor);
    the session's governor's message file took its governor from that list."""
    import sqlite3

    from azlex_tools import frontmatter, index

    for year, slug, heading in (
        (1936, "12th-legislature-1st-special-session", "1937—1938"),
        (1937, "13th-legislature-1st-regular-session", "1937 — 1938"),
    ):
        sdir = tmp_path / str(year) / slug
        pages = sdir / "session-laws" / "pages"
        pages.mkdir(parents=True)
        (pages / "p0019.md").write_text(
            f'---\nnode_id: "{year}"\n---\n\nLIST OF ELECTIVE ARIZONA STATE\nOFFICIALS\n\n{heading}\n\nGOVERNOR\n',
            encoding="utf-8",
        )
        row = {"body": "State", "office": "Governor", "name": "R. C. Stanford", "party": None, "district": None}
        (sdir / of.OUT_NAME).write_text(of.render_session(sdir, [row], [f"{year} p19"]), encoding="utf-8")
        (sdir / "governor-message.md").write_text(
            frontmatter.dump({"kind": "governor-message", "title": "Governor's Message", "governor": "R. C. Stanford",
                              "governor_from": "officials", "messages": 1, "source_pages": []})
            + "\nnote\n\n<!-- p -->\nGentlemen of the Legislature\n",
            encoding="utf-8",
        )  # fmt: skip
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    counts = index.index_people(con, tmp_path, lambda *_: None)
    assert counts["officials_other_years"] == 1
    assert con.execute("SELECT session_slug FROM officials").fetchall() == [("13th-legislature-1st-regular-session",)]
    got = dict(con.execute("SELECT session_slug, governor FROM governor_messages"))
    assert got == {"12th-legislature-1st-special-session": None, "13th-legislature-1st-regular-session": "R. C. Stanford"}
