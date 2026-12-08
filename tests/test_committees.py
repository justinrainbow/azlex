from azlex_tools.people import committees


def test_an_openstates_export_round_trips(tmp_path):
    src = tmp_path / "c.csv"
    src.write_text(
        'chamber,committee,name,role\nupper,"Appropriations, Transportation and Technology",Dave Farnsworth,chair\n'
        "joint,Legislative Audit,Warren Petersen,ex-officio\nlower,Rules,Laurin Hendrix,chair\n"
    )
    session = tmp_path / "2026" / "57th-legislature-2nd-regular-session"
    session.mkdir(parents=True)
    path = session / committees.OUT_NAME
    path.write_text(committees.render(session, committees.from_openstates(src), "Open States bulk data", "2026-04"))
    fm, rows = committees.load_session(path)
    assert fm["as_of"] == "2026-04" and fm["committees"] == 3
    assert [(r["chamber"], r["committee"], r["role"], r["name"]) for r in rows] == [
        ("senate", "Appropriations, Transportation and Technology", "chair", "Dave Farnsworth"),
        ("house", "Rules", "chair", "Laurin Hendrix"),
        ("joint", "Legislative Audit", "ex-officio", "Warren Petersen"),
    ]


def test_a_wayback_committee_page_is_read_and_filed_under_its_session():
    """azleg.gov's CommitteeInfo.asp for Senate Appropriations, captured 2009-03-26, showing the 48th Legislature's
    2nd Regular Session."""
    from pathlib import Path

    from scrapy.http import HtmlResponse

    from azlex.spiders.committees_wayback import parse_committee_page

    page = Path(__file__).parent / "fixtures" / "committees" / "committee_info_2008.html"
    got = parse_committee_page(HtmlResponse(url="http://x", body=page.read_bytes(), encoding="latin-1"))
    assert got is not None
    assert (got["committee"], got["kind"], got["session"]) == (
        "Appropriations",
        "Senate Standing Committee",
        "Forty-eighth Legislature - Second Regular Session",
    )
    assert len(got["members"]) == 11 and got["members"][3] == {
        "name": 'Robert "Bob" Burns',
        "position": "Chairman",
        "member_id": "67",
        "legislature": 48,
    }
    item = {
        "committee_id": "1",
        "timestamp": "20090326011327",
        "wayback_url": "https://web.archive.org/web/20090326011327/x",
        **got,
    }
    older = {**item, "timestamp": "20080101000000", "members": []}
    [(slug, (rows, urls))] = committees.from_wayback([older, item]).items()
    assert slug == "48th-legislature-2nd-regular-session" and len(rows) == 11
    assert ("Appropriations", "senate", "chair", 'Robert "Bob" Burns', "2009-03-26") in [
        (r["committee"], r["chamber"], r["role"], r["name"], r["captured"]) for r in rows
    ]


def test_session_names():
    assert (
        committees.slug_from_heading("Forty-eighth Legislature - Second Regular Session")
        == "48th-legislature-2nd-regular-session"
    )
    assert committees.slug_from_heading("Fiftieth Legislature - Fourth Special Session") == "50th-legislature-4th-special-session"


def test_a_page_of_an_earlier_session_is_filed_under_its_own():
    """azleg.gov in July 2009 headed every page with the current session, even a page asking for the 46th
    Legislature's committee (Legislature=46&Session_ID=79): its roster is the 46th's."""
    old = {
        "committee_id": "1",
        "timestamp": "20090715000000",
        "wayback_url": "w",
        "committee": "Appropriations",
        "kind": "Senate Standing Committee",
        "session": "Forty-ninth Legislature - First Regular Session",
        "original": "http://www.azleg.gov/CommitteeInfo.asp?Committee_ID=1&Legislature=46&Session_ID=79",
        "members": [{"name": "Robert Burns", "position": "Chairman", "legislature": 46}],
    }
    known = {**old, "timestamp": "20030501000000", "session": "Forty-sixth Legislature - First Regular Session"}
    got = committees.from_wayback([known, old])
    assert list(got) == ["46th-legislature-1st-regular-session"]


def test_member_pages_give_each_session_s_seats_and_leave_out_a_page_with_no_member():
    """2017 on: a member's page lists their committees for the session its URL asks for; 2019's captures of 2018
    pages list every senator's committees under no member's name."""
    items = [
        {
            "chamber": "senate",
            "legislature": 55,
            "session_id": "123",
            "legislator_id": "1955",
            "timestamp": "20211109182147",
            "name": "Karen Fann",
            "session": "Fifty-fifth Legislature - First Regular Session",
            "assignments": [
                {"committee": "Rules", "position": "Chairman"},
                {"committee": "Joint Legislative Budget", "position": "Member"},
            ],
        },
        {
            "chamber": "senate",
            "legislature": 53,
            "session_id": "119",
            "legislator_id": "1",
            "timestamp": "20191013053531",
            "name": "Sponsored Bills",
            "session": "Fifty-third Legislature - Second Regular Session",
            "assignments": [{"committee": "Appropriations", "position": "Member"}] * 245,
        },
    ]
    got = committees.from_member_pages(items)
    assert list(got) == ["55th-legislature-1st-regular-session"]
    rows, read = got["55th-legislature-1st-regular-session"]
    assert [(r["chamber"], r["committee"], r["role"]) for r in rows] == [
        ("senate", "Rules", "chair"),
        ("joint", "Joint Legislative Budget", "member"),
    ]
    assert read == {"senate": 1}


def test_a_seat_left_during_the_session_keeps_its_committee_and_dates_the_role():
    """Common Crawl's 2024 capture of Wendy Rogers's page: "Appropriations ( until 03-20-2024 )"."""
    items = [
        {
            "chamber": "senate",
            "legislature": 56,
            "session_id": "128",
            "legislator_id": "2140",
            "archive": "commoncrawl",
            "timestamp": "20241114000000",
            "name": "Wendy Rogers",
            "session": "Fifty-sixth Legislature - Second Regular Session",
            "assignments": [
                {"committee": "Elections", "position": "Chairman"},
                {"committee": "Appropriations ( until 03-20-2024 )", "position": "Member"},
            ],
        }
    ]
    rows, read = committees.from_member_pages(items)["56th-legislature-2nd-regular-session"]
    assert [(r["committee"], r["role"]) for r in rows] == [("Elections", "chair"), ("Appropriations", "member until 2024-03-20")]
    assert read == {"senate": 1, "commoncrawl": 1}


def test_a_page_dated_by_its_capture_moves_to_the_session_its_committee_ids_belong_to():
    """A page asked for no session shows the session current when captured; its committee IDs say which."""
    asked = {
        "chamber": "senate",
        "legislature": 54,
        "session_id": "121",
        "legislator_id": "1",
        "timestamp": "20190301000000",
        "name": "A Senator",
        "session": "Fifty-fourth Legislature - First Regular Session",
        "assignments": [{"committee": "Finance", "position": "Member", "committee_id": "1900"}],
    }
    dated = {
        "chamber": "senate",
        "legislature": 54,
        "session_id": "122",
        "legislator_id": "2",
        "timestamp": "20200105000000",
        "name": "B Senator",
        "session": "Fifty-fourth Legislature - Second Regular Session",
        "session_from": "capture date",
        "assignments": [{"committee": "Finance", "position": "Chairman", "committee_id": "1900"}],
    }
    got = committees.from_member_pages([asked, dated])
    assert list(got) == ["54th-legislature-1st-regular-session"]
    rows, read = got["54th-legislature-1st-regular-session"]
    assert sorted(r["name"] for r in rows) == ["A Senator", "B Senator"] and read == {"senate": 2, "dated": 1}


def test_a_journals_roster_adds_to_the_member_pages_and_drops_none_of_their_seats():
    """2024: the Senate journal's first-day roster, and Wendy Rogers's page (Appropriations "until 03-20-2024"),
    with a senator the journal never lists (appointed later)."""
    journal = [
        {"chamber": "senate", "committee": "Appropriations", "role": "member", "name": "Wendy Rogers", "captured": None},
        {"chamber": "senate", "committee": "Elections", "role": "chair", "name": "Wendy Rogers", "captured": None},
    ]
    pages = [
        {
            "chamber": "senate",
            "committee": "Appropriations",
            "role": "member until 2024-03-20",
            "name": "Wendy Rogers",
            "captured": "2024-11-14",
        },
        {"chamber": "senate", "committee": "Elections", "role": "chair", "name": "Wendy Rogers", "captured": "2024-11-14"},
        {"chamber": "senate", "committee": "Government", "role": "member", "name": "Analise Ortiz", "captured": "2024-11-09"},
        {
            "chamber": "joint",
            "committee": "Joint Legislative Budget Committee",
            "role": "member",
            "name": "Wendy Rogers",
            "captured": "2024-11-14",
        },
    ]
    got = committees.merge_journal(journal, pages)
    assert sorted((r["committee"], r["role"], r["name"]) for r in got) == [
        ("Appropriations", "member until 2024-03-20", "Wendy Rogers"),
        ("Elections", "chair", "Wendy Rogers"),
        ("Government", "member", "Analise Ortiz"),
        ("Joint Legislative Budget Committee", "member", "Wendy Rogers"),
    ]


def test_a_year_end_roster_in_two_columns_and_the_other_chambers_page(tmp_path):
    import pymupdf

    from azlex_tools.journals import journal_committees

    def lines(rows):
        return [(x, 60 + 12 * i, t) for i, row in enumerate(rows) for x, t in row]

    # the House journal's year-end roster (2025): two committees side by side, then the Senate's page
    house = lines(
        [
            [(108, "HOUSE STANDING"), (330, "COMMITTEES")],
            [(108, "APPROPRIATIONS"), (330, "LAND, AGRICULTURE & RURAL AFFAIRS")],
            [(112, "Livingston, Chair; Gress, Vice Chair;"), (330, "Diaz, Chair; Peña, Vice Chair;")],
            [(112, "Austin, Blackman"), (330, "Biasiucci, Griffin")],
            [(108, "MILITARY AFFAIRS AND PUBLIC SAFETY"), (330, "SCIENCE & TECHNOLOGY")],
            [(112, "Kolodin, Chair; Keshel, Vice Chair;"), (330, "Pingerelli, Chair; Wilmeth, Vice Chair;")],
            [(112, "Garcia"), (330, "Aguilar")],
            [(108, "COMMERCE"), (330, "RULES")],
            [(112, "Weninger, Chair; Way, Vice Chair;"), (330, "Hendrix, Chair; Carter, Vice Chair;")],
            [(112, "Cavero"), (330, "Carbone")],
        ]
    )
    senate = lines(
        [[(160, "SENATE STANDING COMMITTEES")], [(108, "APPROPRIATIONS")], [(112, "Kavanagh, Chair; Farnsworth, Vice Chair;")]]
        + [[(108, "GOVERNMENT")], [(112, "Hoffman, Chair; Rogers, Vice Chair;")]] * 3
    )
    doc = pymupdf.open()
    for page_lines in (house, senate):
        page = doc.new_page(width=612, height=792)
        for x, y, t in page_lines:
            page.insert_text((x, y), t, fontsize=9)
    pdf = tmp_path / "house-2025.pdf"
    doc.save(pdf)
    rows, pages = journal_committees.rosters(pdf)
    chairs = {r["committee"]: r["name"] for r in rows if r["role"] == "chair"}
    assert pages == [1] and chairs == {
        "Appropriations": "Livingston",
        "Land, Agriculture & Rural Affairs": "Diaz",
        "Military Affairs and Public Safety": "Kolodin",
        "Science & Technology": "Pingerelli",
        "Commerce": "Weninger",
        "Rules": "Hendrix",
    }
    assert {r["name"] for r in rows if r["committee"] == "Appropriations"} == {"Livingston", "Gress", "Austin", "Blackman"}


def test_a_second_session_keeps_the_first_sessions_seats_of_a_member_no_page_was_captured_for():
    first = [
        {"chamber": "senate", "committee": "Natural Resources", "role": "chair", "name": 'Thomas "T.J." Shope', "captured": None},
        {
            "chamber": "joint",
            "committee": "Joint Legislative Budget Committee",
            "role": "member",
            "name": 'Thomas "T.J." Shope',
            "captured": None,
        },
        {
            "chamber": "senate",
            "committee": "Rules",
            "role": "member until 2025-05-01",
            "name": 'Thomas "T.J." Shope',
            "captured": None,
        },
        {"chamber": "house", "committee": "Education", "role": "chair", "name": "Matt Gress", "captured": None},
        {"chamber": "house", "committee": "Commerce", "role": "member", "name": "Joseph Chaplik", "captured": None},
    ]
    second = [{"chamber": "senate", "committee": "Rules", "role": "chair", "name": "Warren Petersen", "captured": "2026-07-18"}]
    members = [
        {"chamber": "senate", "name": 'Thomas "T.J." Shope', "note": None},
        {"chamber": "senate", "name": "Warren Petersen", "note": None},
        {"chamber": "house", "name": "Matt Gress", "note": None},
        {"chamber": "house", "name": "Joseph Chaplik", "note": "Resigned on 3/2 to run for Congress (2026-03-02)"},
    ]
    got = committees.carry_over(second, first, members, "57th-legislature-1st-regular-session", printed={"house"})
    carried = {(r["committee"], r["name"]) for r in got if r.get("carried_from")}
    # a seat that ended, a member who left, and a chamber whose journal prints the roster are not carried
    assert carried == {
        ("Natural Resources", 'Thomas "T.J." Shope'),
        ("Joint Legislative Budget Committee", 'Thomas "T.J." Shope'),
    }


def test_a_member_page_at_the_other_chambers_address_is_moved_to_the_members_chamber():
    rows = [
        {"chamber": "house", "committee": "Military Affairs and Border Security", "role": "vice chair", "name": "Janae Shamp"},
        {"chamber": "senate", "committee": "Military Affairs and Border Security", "role": "chair", "name": "David Gowan"},
        # a member who changed chambers: the next session's page, a committee of the chamber it is filed under
        {"chamber": "senate", "committee": "Finance", "role": "member", "name": "Stephanie Stahl Hamilton"},
        {"chamber": "senate", "committee": "Finance", "role": "chair", "name": "J.D. Mesnard"},
    ]
    members = [
        {"chamber": "senate", "name": "Janae Shamp"},
        {"chamber": "senate", "name": "David Gowan"},
        {"chamber": "house", "name": "Stephanie Stahl Hamilton"},
        {"chamber": "senate", "name": "J.D. Mesnard"},
    ]
    assert committees.fix_chambers(rows, members) == 1
    assert [r["chamber"] for r in rows] == ["senate", "senate", "senate", "senate"]


def test_a_carried_seat_is_read_back(tmp_path):
    sdir = tmp_path / "2026" / "57th-legislature-2nd-regular-session"
    sdir.mkdir(parents=True)
    rows = [
        {"chamber": "senate", "committee": "Rules", "role": "chair", "name": "Warren Petersen", "captured": "2026-07-18"},
        {
            "chamber": "senate",
            "committee": "Natural Resources",
            "role": "chair",
            "name": "Thomas Shope",
            "captured": None,
            "carried_from": "57th-legislature-1st-regular-session",
        },
    ]
    (sdir / committees.OUT_NAME).write_text(committees.render(sdir, rows, "test", "2026"))
    _, back = committees.load_session(sdir / committees.OUT_NAME)
    assert [r.get("carried_from") for r in back] == ["57th-legislature-1st-regular-session", None]


def test_the_index_of_senators_fills_in_the_seats_of_a_senator_appointed_during_the_session(tmp_path):
    import pymupdf

    from azlex_tools.journals import journal_committees

    text = [
        "INDEX OF SENATORS",
        "423",
        "KERR, SINE (R) District 13",
        "Bills, Memorials and Resolutions introduced:",
        "water; interstate sales  (SB 1509)",
        "Committee Appointments:",
        "Conference Committees:",
        "House Bill 2604",
        "Standing Committees:",
        "Natural Resources, Energy and Water, Chairman (appointed Chairman",
        "February 27, 2018); Transportation and Technology; Education",
        "(temporarily appointed January, 22, 2018)",
        "Statutory Committees:",
        "Legislative Council",
        "LESKO, DEBBIE (R) District 21",
        "Resigned January 8, 2018 - Rick Gray sworn in January 19, 2018",
        'SHOPE, THOMAS "T.J."(R) District 16',
        "Standing Committees:",
        "Public Safety, Vice-chairman (temporarily appointed as Chairman March 26, 2018); Rules",
        "Explanation of vote: SB 1035 .......... 106",
        "BURGES, JUDY (R) District 4",
        "Standing Committees:",
        "Natural Resources, Energy and Water; Transportation and Technology; Public Safety; Rules",
        "SHERWOOD, ANDREW (D) District 26",
        "Sworn in November 5, 2015 to fill vacancy created by the resignation of Ed Ableser",
        "Standing Committees:",
        "Natural Resources, Energy and Water, Transportation and Technology, Public Safety, Rules Excused from voting ..... 292",
    ]
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    for i, t in enumerate(text):
        page.insert_text((72, 60 + 14 * i), t, fontsize=9)
    pdf = tmp_path / "senate-2018.pdf"
    doc.save(pdf)
    rows, pages = journal_committees.senate_index(pdf)
    assert pages == [1]
    assert [(r["name"], r["committee"], r["role"]) for r in rows] == [
        ("Sine Kerr", "Natural Resources, Energy and Water", "chair from 2018-02-27"),
        ("Sine Kerr", "Transportation and Technology", "member"),
        ('Thomas "T.J." Shope', "Public Safety", "vice chair"),
        ('Thomas "T.J." Shope', "Rules", "member"),
        ("Judy Burges", "Natural Resources, Energy and Water", "member"),
        ("Judy Burges", "Transportation and Technology", "member"),
        ("Judy Burges", "Public Safety", "member"),
        ("Judy Burges", "Rules", "member"),
        ("Andrew Sherwood", "Natural Resources, Energy and Water", "member"),
        ("Andrew Sherwood", "Transportation and Technology", "member"),
        ("Andrew Sherwood", "Public Safety", "member"),
        ("Andrew Sherwood", "Rules", "member"),
    ]  # Education was a stand-in's seat for a day; Sherwood's list is printed with commas
    assert committees.roster_name("Sine Kerr", ["KERR, Sine", "KAVANAGH, John"]) == "KERR, Sine"

    roster = [{"chamber": "senate", "committee": "Rules", "role": "member", "name": "SHOPE, Thomas", "captured": None}]
    index = [
        {**r, "chamber": "senate", "captured": None, "index": True, "name": committees.roster_name(r["name"], ["KERR, Sine"])}
        for r in rows
        if r["name"] in ("Sine Kerr", 'Thomas "T.J." Shope')
    ]
    pages_ = [
        {
            "chamber": "senate",
            "committee": "Transportation & Technology",
            "role": "member",
            "name": "Sine Kerr",
            "captured": "2018-03-01",
        }
    ]
    merged = committees.merge_journal(roster + index, pages_)
    got = sorted((r["committee"], r["name"], r["role"]) for r in merged)
    assert got == [
        ("Natural Resources, Energy and Water", "KERR, Sine", "chair from 2018-02-27"),
        ("Public Safety", 'Thomas "T.J." Shope', "vice chair"),
        ("Rules", "SHOPE, Thomas", "member"),
        ("Transportation & Technology", "Sine Kerr", "member"),
    ]  # the seats the roster and the member page hold are not repeated


def test_the_house_speakers_lasting_committee_changes_date_the_seats():
    from azlex_tools.journals import journal_committees

    known = [
        "Appropriations",
        "Appropriations Subcommittee on Education",
        "Judiciary",
        "Natural Resources, Energy & Water",
        "Rules",
        "Government",
    ]
    text = (
        "Speaker Toma announced the removal of Member Kolodin from the Committee on Natural Resources, Energy & Water "
        "and the appointment of Member Biasiucci to the Committee on Judiciary, and the formation of the Appropriations "
        "Subcommittee on Education with the appointment of Member Willoughby as Chair."
    )
    got = journal_committees.speaker_changes(text, "2024-01-23", known)
    assert [(c["name"], c["committee"], c["change"]) for c in got] == [
        ("Biasiucci", "Judiciary", "from"),
        ("Kolodin", "Natural Resources, Energy & Water", "until"),
    ]
    # a stand-in for a day, and a lead-in that makes every change temporary, are left out
    assert (
        journal_committees.speaker_changes(
            "Speaker Bowers announced that Member Quiñonez would replace Member Shah on the Committee on Rules for "
            "Wednesday, March 23, 2022.",
            "2022-03-23",
            known,
        )
        == []
    )
    assert (
        journal_committees.speaker_changes(
            "Speaker Gowan announced the following temporary standing committee changes: Member Clark would be appointed "
            "to the Committee on Appropriations.",
            "2015-01-15",
            known,
        )
        == []
    )
    # removed from one and appointed to another; an appointment through a date ends then
    got = journal_committees.speaker_changes(
        "Speaker Gowan announced that Member Pratt was removed from the Committee on Rules and was appointed to the "
        "Committee on Government; Member Rivero was appointed to the Committee on Judiciary through February 22, 2019.",
        "2019-02-04",
        known,
    )
    assert [(c["name"], c["committee"], c["change"], c["date"]) for c in got] == [
        ("Pratt", "Rules", "until", "2019-02-04"),
        ("Pratt", "Government", "from", "2019-02-04"),
        ("Rivero", "Judiciary", "from", "2019-02-04"),
        ("Rivero", "Judiciary", "until", "2019-02-22"),
    ]
    rows = [
        {"chamber": "house", "committee": "Judiciary", "role": "member", "name": "KOLODIN, Alexander", "captured": None},
        {
            "chamber": "house",
            "committee": "Natural Resources, Energy & Water",
            "role": "member",
            "name": "KOLODIN, Alexander",
            "captured": None,
        },
        {"chamber": "house", "committee": "Judiciary", "role": "member", "name": "HERNANDEZ, Alma", "captured": None},
    ]
    members = ["KOLODIN, Alexander", "BIASIUCCI, Leo", "HERNANDEZ, Alma", "HERNANDEZ, Lydia"]
    changes = [
        {"name": "Kolodin", "committee": "Natural Resources, Energy & Water", "change": "until", "date": "2024-01-23"},
        {"name": "Biasiucci", "committee": "Judiciary", "change": "from", "date": "2024-01-23"},
        {"name": "Hernandez", "committee": "Judiciary", "change": "until", "date": "2024-01-23"},  # which one: left
    ]
    assert committees.apply_speaker_changes(rows, changes, members) == 2
    assert [(r["name"], r["committee"], r["role"]) for r in rows] == [
        ("KOLODIN, Alexander", "Judiciary", "member"),
        ("KOLODIN, Alexander", "Natural Resources, Energy & Water", "member until 2024-01-23"),
        ("HERNANDEZ, Alma", "Judiciary", "member"),
        ("BIASIUCCI, Leo", "Judiciary", "member from 2024-01-23"),
    ]


def test_a_page_captured_after_its_legislatures_term_keeps_only_the_committees_its_time_knows():
    from azlex_tools.people.committees import from_member_pages

    def page(who, ts, committees):
        return {
            "session": "Fifty-sixth Legislature - First Regular Session",
            "session_id": "127",
            "legislature": 56,
            "chamber": "house",
            "legislator_id": who,
            "name": who,
            "timestamp": ts,
            # a standing committee's seat carries its ID (one with none is dropped from a late page whatever it is)
            "assignments": [{"committee": c, "position": "Member", "committee_id": str(len(c))} for c in committees],
        }

    items = [
        page("Ann Able", "20230315000000", ["Appropriations"]),  # in the 56th's term (2023-2024)
        page("Myron Tsosie", "20261015000000", ["Appropriations", "Public Safety & Law Enforcement"]),  # the 57th's
    ]
    rows, read = from_member_pages(items, {"56th": {"education"}})["56th-legislature-1st-regular-session"]
    assert sorted((r["name"], r["committee"]) for r in rows) == [
        ("Ann Able", "Appropriations"),
        ("Myron Tsosie", "Appropriations"),
    ]
    assert read["late_dropped"] == 1


def test_one_seat_per_person_per_committee_and_namesakes_kept_apart():
    from azlex_tools.people.committees import merge_names

    seat = lambda name, role="member", committee="Appropriations": {
        "chamber": "house",
        "committee": committee,
        "name": name,
        "role": role,
    }
    rows = [
        seat("Cobb"),
        seat("Regina E. Cobb", "chair"),
        seat("Jack Harper"),
        seat("Jack W. Harper"),
        seat("Linda Gray"),
        seat("Chuck Gray"),
        seat("Gray"),  # which Gray: not guessed
        seat("Campbell CH"),
        seat("Cloves C. Campbell, Jr."),
        seat("HERNANDEZ, Daniel", committee="Federalism & Public Policy"),
        seat("Daniel Hernandez", committee="Federalism and Public Policy"),
        seat("Lupe Contreras", "member until 2024-03-20"),
        seat("Contreras L"),
    ]
    got = sorted((r["name"], r["role"]) for r in merge_names(rows))
    assert got == [
        ("Campbell CH", "member"),
        ("Chuck Gray", "member"),
        ("Cloves C. Campbell, Jr.", "member"),
        ("Contreras L", "member"),
        ("Gray", "member"),
        ("HERNANDEZ, Daniel", "member"),
        ("Jack W. Harper", "member"),
        ("Linda Gray", "member"),
        ("Lupe Contreras", "member until 2024-03-20"),  # a dated seat keeps its own row
        ("Regina E. Cobb", "chair"),
    ]


def test_a_joint_committee_the_senate_journal_lists_is_not_seated_twice():
    from azlex_tools.people.committees import merge_journal

    journal = [
        {
            "chamber": "senate",
            "committee": "Joint Legislative Audit Committee",
            "role": "chair",
            "name": "Rick Murphy",
            "captured": None,
        }
    ]
    earlier = [
        {
            "chamber": "joint",
            "committee": "Joint Legislative Audit Committee",
            "role": "chair",
            "name": "Rick Murphy",
            "captured": None,
        }
    ]
    assert len(merge_journal(journal, earlier)) == 1


def test_the_index_dates_a_held_seat_and_names_a_surname_alone():
    from azlex_tools.people.committees import merge_journal

    journal = [
        {"chamber": "house", "committee": "Education", "role": "member", "name": "Shooter", "captured": None},
        {
            "chamber": "house",
            "committee": "Education",
            "role": "member until 2018-02-01",
            "name": "Don Shooter",
            "captured": None,
            "index": True,
        },
    ]
    (seat,) = merge_journal(journal, [])
    assert (seat["name"], seat["role"]) == ("Don Shooter", "member until 2018-02-01")


def test_the_index_dates_only_its_own_members_seat_where_two_share_a_surname():
    from azlex_tools.people.committees import merge_journal

    seat = lambda name, role="member", **kw: {
        "chamber": "senate",
        "committee": "Government",
        "role": role,
        "name": name,
        "captured": None,
        **kw,
    }
    journal = [
        seat("Linda Gray", "chair"),
        seat("Hernandez"),  # a surname alone: which Hernandez is not known with two in the index
        seat("Tony Navarrete"),
        seat("Ugenti- Rita"),
        seat("GRAY, Chuck", "member until 2008-03-01", index=True),
        seat("HERNANDEZ, Lydia", "member until 2008-04-01", index=True),
        seat("HERNANDEZ, Consuelo", index=True),
        seat('NAVARRETE, Otoniel "Tony"', "member until 2021-08-10", index=True),
        seat("UGENTI-RITA, Michelle", "member until 2021-09-30", index=True),
    ]
    got = sorted((r["name"], r["role"]) for r in merge_journal(journal, []))
    assert got == [
        ("GRAY, Chuck", "member until 2008-03-01"),  # his own seat, not Linda Gray's
        ("HERNANDEZ, Consuelo", "member"),
        ("HERNANDEZ, Lydia", "member until 2008-04-01"),
        ("Hernandez", "member"),
        ("Linda Gray", "chair"),
        ("Tony Navarrete", "member until 2021-08-10"),  # one member printed two ways: one seat
        ("UGENTI-RITA, Michelle", "member until 2021-09-30"),
    ]


def test_one_dated_seat_printed_two_ways_is_one_seat():
    from azlex_tools.people.committees import merge_names

    seat = lambda name, role, committee="Commerce": {"chamber": "house", "committee": committee, "role": role, "name": name}
    rows = merge_names(
        [
            seat("Becky Nutt", "member until 2021-11-01"),
            seat("Becky A. Nutt", "member until 2021-11-01"),
            seat("Timothy M. Dunn", "member from 2018-02-19", "Energy, Environment and Natural Resources"),
            seat("DUNN, Tim", "member from 2018-02-19", "Energy, Environment & Natural Resources"),
            seat("Becky Nutt", "member from 2021-01-11 until 2021-02-01"),
        ]
    )
    assert sorted((r["name"], r["role"]) for r in rows) == [
        ("Becky A. Nutt", "member until 2021-11-01"),
        ("Becky Nutt", "member from 2021-01-11 until 2021-02-01"),
        ("Timothy M. Dunn", "member from 2018-02-19"),
    ]


def test_a_committee_filed_joint_for_want_of_a_kind_takes_its_members_chamber():
    # 2003 (46th Legislature, 1st Regular Session): azleg.gov's Commerce page as captured named no kind, so the seats
    # were filed under "## Joint committees"; its members are senators (Barbara Leff its chair)
    from azlex_tools.people import committees as cm

    def seat(committee, name, role="member"):
        return {"chamber": "joint", "committee": committee, "role": role, "name": name}

    rows = [seat("Commerce", "Barbara Leff", "chair"), seat("Commerce", "Robert Blendu", "vice chair"),
            seat("Commerce", "Dean Martin"), seat("Commerce", "Ken Cheuvront"),
            seat("Financial Institutions and Insurance", "Ted Carpenter", "chair"),
            seat("Financial Institutions and Insurance", "Michele Reagan"),
            seat("Joint Legislative Budget Committee", "Dean Martin"),
            seat("Joint Legislative Budget Committee", "Ted Carpenter")]  # fmt: skip
    members = [{"chamber": "senate", "name": n} for n in ("Leff, Barbara", "Blendu, Robert", "Martin, Dean", "Cheuvront, Ken")]
    members += [{"chamber": "house", "name": n} for n in ("Carpenter, Ted", "Reagan, Michele")]
    assert cm.chambers_from_members(rows, members) == 6
    assert {(r["committee"], r["chamber"]) for r in rows} == {
        ("Commerce", "senate"), ("Financial Institutions and Insurance", "house"),
        ("Joint Legislative Budget Committee", "joint")}  # fmt: skip
