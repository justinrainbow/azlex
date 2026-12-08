from azlex_tools.journals import bill_histories as B


def test_sponsors_from_a_history_of_bills():
    rows = [
        (964, None, None, s)
        for s in [
            "HISTORY OF SENATE BILLS",
            "SENATE BILL 1025, Senator Kavanagh:  Representative Terech - DUI; transportation",
            "network drivers (now: DUI threshold; drivers)",
            "12/21",
            "Prefiled",
            "SENATE BILL 1088, by Senators Burns, Bee, Huppenthal: Verschoor; Representatives Allen J, Ugenti-Rita -",
            "elderly; respite care",
            "1/10",
            "HOUSE BILL 2049, by Representative Weninger -- eminent domain; existing contracts",
            "Prefiled: 1/7",
        ]
    ]
    a, b, c = B.parse(rows, 2024)
    assert (a["measure"], a["title"]) == ("SB1025", "DUI; transportation network drivers (now: DUI threshold; drivers)")
    # the other chamber's title after the colon opens its group: Terech a House co-sponsor
    assert [(s["name"], s["chamber"], s["role"]) for s in a["sponsors"]] == [
        ("Kavanagh", "senate", "prime"),
        ("Terech", "house", "cosponsor"),
    ]
    assert [(s["name"], s["role"]) for s in b["sponsors"] if s["chamber"] == "senate"] == [
        ("Burns", "prime"),
        ("Bee", "prime"),
        ("Huppenthal", "prime"),
        ("Verschoor", "cosponsor"),
    ]
    assert [(s["name"], s["chamber"], s["role"]) for s in b["sponsors"] if s["chamber"] == "house"] == [
        ("Allen J", "house", "cosponsor"),
        ("Ugenti-Rita", "house", "cosponsor"),
    ]
    assert (c["measure"], c["sponsors"], c["title"]) == (
        "HB2049",
        [{"name": "Weninger", "chamber": "house", "role": "prime"}],
        "eminent domain; existing contracts",
    )
    assert a["session"] == "56th-legislature-2nd-regular-session"


def test_the_originating_chambers_history_is_chosen():
    own = {"session": "s", "measure": "SB1001", "journal": "senate", "sponsors": [{"name": "Bee"}]}
    other = {"session": "s", "measure": "SB1001", "journal": "house", "sponsors": [{"name": "Bee"}]}
    assert B.choose([other, own]) == [own]


def test_a_justified_head_set_a_word_a_line_and_one_run_onto_the_next_page():
    rows = [
        (672, None, None, s)
        for s in [
            "SENATE BILL 1068, by Senators Quezada, Farley, Hobbs; Representatives",
            "Andrade,",
            "Cardenas,",
            "Clark,",
            "Velasquez:",
            "Senator",
            "Contreras;",
            "Representative Espinoza - foreign nonprofit corporations; foreign",
            "LLCs.",
            "1/12",
            "HOUSE CONCURRENT RESOLUTION 2033, by Representatives Carroll: Allen J, Weninger,",
            "Senators Allen S, Farnsworth D (16), Kirkpatric!(, Ugenti-",
            "HISTORY OF HOUSE BILLS",
            "Rita (introduced with permission of Committee on Rules) - memorial",
            "2/3",
            "HOUSE RESOLUTION 2005, Representative HOUSE OF REPRESENTATIVES -- Leezah Sun; expulsion",
            "Introduced: 1-31",
            "6-14",
        ]
    ]
    a, b, c = B.parse(rows, 2016)
    assert [(s["name"], s["chamber"]) for s in a["sponsors"] if s["role"] == "cosponsor"][-2:] == [
        ("Contreras", "senate"),
        ("Espinoza", "house"),
    ]
    assert a["title"] == "foreign nonprofit corporations; foreign LLCs."
    assert [s["name"] for s in b["sponsors"] if s["chamber"] == "senate"] == [
        "Allen S",
        "Farnsworth D (16)",
        "Kirkpatric!(",
        "Ugenti-Rita",
    ]
    assert c["sponsors"] == []
    assert c["title"] == "Leezah Sun; expulsion"


def test_the_senates_history_records_the_approval(tmp_path):
    rows = [
        (693, None, None, s)
        for s in [
            "SENATE BILL 1095, by Senators Flake, Aguirre, Blendu - air quality; clean burning",
            "gas",
            "1/15",
            "Introduction and First Reading ........ 16",
            "4/21",
            "Passed by House, ayes 57, not voting 3 ........ 290",
            "4/28",
            "Approved by Governor..................",
            "HOUSE BILL 2049, by Representative Weninger -- eminent domain",
            "Prefiled: 1/7",
        ]
    ]
    a, b = B.parse(rows, 2008)
    assert (a["approved"], a["approved_page"]) == ("2008-04-28", 693) and "approved" not in b
    a["journal"] = b["journal"] = "senate"
    path = tmp_path / B.OUT_NAME
    path.write_text(B.render("48th-legislature-2nd-regular-session", 2008, B.choose([a, b]), []), encoding="utf-8")
    assert B.load_approvals(path) == {"SB1095": ("2008-04-28", "senate", 693)}
    assert len(B.load_session(path)[1]) == 4  # the approvals' table is no sponsor's row


def test_an_approval_after_a_head_not_read_is_no_ones():
    rows = [
        (700, None, None, s)
        for s in [
            "SENATE BILL 1095, by Senator Flake - air quality",
            "1/15",
            "Introduction and First Reading ........ 16",
            "SENATE BILL 1O96, by Senator Burns - bake sales",
            "4/28",
            "Approved by Governor..................",
        ]
    ]
    (a,) = B.parse(rows, 2008)
    assert not a.get("approved")


def test_a_letters_unnamed_bills_are_named_by_the_history_where_the_count_agrees(tmp_path):
    import sqlite3

    from azlex_tools.index import _name_unnamed_vetoes

    con = sqlite3.connect(":memory:")
    con.execute(
        "CREATE TABLE vetoes (id INTEGER PRIMARY KEY, session_slug TEXT, year INTEGER, kind TEXT, bill TEXT, date TEXT,"
        " addressee TEXT, line_item INTEGER DEFAULT 0, unnamed INTEGER DEFAULT 0, subject TEXT, pages TEXT, body_z BLOB,"
        " signer TEXT)"
    )
    slug = "56th-legislature-1st-regular-session"
    con.execute(
        "INSERT INTO vetoes (session_slug, year, kind, bill, date, addressee, unnamed) VALUES (?, 2023, 'letter', 'SB1523',"
        " 'February 16 2023', 'President Petersen', 2)",
        (slug,),
    )
    entries = [
        {"measure": m, "journal": "senate", "page": 1078, "sponsors": [], "title": None, "vetoed": d, "vetoed_page": 1078}
        for m, d in (("SB1523", "2023-02-16"), ("SB1524", "2023-02-16"), ("SB1525", "2023-02-16"), ("SB1600", "2023-03-30"))
    ]
    path = tmp_path / B.OUT_NAME
    path.write_text(B.render(slug, 2023, entries, []), encoding="utf-8")
    # SB1600, which the history records vetoed and no letter names, is the journal's alone
    assert _name_unnamed_vetoes(con, slug, 2023, path) == 3
    rows = con.execute("SELECT kind, bill, date, unnamed FROM vetoes ORDER BY bill").fetchall()
    assert rows == [
        ("letter", "SB1523", "February 16 2023", 0),
        ("letter", "SB1524", "February 16 2023", 0),
        ("letter", "SB1525", "February 16 2023", 0),
        ("journal", "SB1600", "March 30 2023", 0),
    ]
    # a count that does not agree names none, and the day's bills stay the letter's (no journal rows for them)
    con.execute("UPDATE vetoes SET unnamed = 5 WHERE bill = 'SB1523'")
    con.execute("DELETE FROM vetoes WHERE bill NOT IN ('SB1523', 'SB1600')")
    assert _name_unnamed_vetoes(con, slug, 2023, path) == 0


def test_a_head_set_a_word_a_line_is_read():
    rows = [
        (696, None, None, s)
        for s in [
            "SENATE BILL 1197, by Senator Griffin - libraries",
            "3/30",
            "Governor vetoed ........ 298",
            "SENATE",
            "BILL",
            "1198,",
            "by",
            "Senators",
            "Griffin,",
            "Dalessandro:",
            "Representatives Borrelli - public library",
            "operation; third-party contracts",
            "1/20",
            "4/1",
            "Approved by Governor ........ 300",
        ]
    ]
    a, b = B.parse(rows, 2016)
    assert (a["measure"], a["vetoed"], a.get("approved")) == ("SB1197", "2016-03-30", None)
    assert b["measure"] == "SB1198" and b["approved"] == "2016-04-01"
    assert [s["name"] for s in b["sponsors"]] == ["Griffin", "Dalessandro", "Borrelli"]
    assert b["title"] == "public library operation; third-party contracts"


def test_a_letter_naming_no_bill_takes_the_one_the_history_records_vetoed_that_day(tmp_path):
    import sqlite3

    from azlex_tools.index import _name_unnamed_vetoes

    con = sqlite3.connect(":memory:")
    con.execute(
        "CREATE TABLE vetoes (id INTEGER PRIMARY KEY, session_slug TEXT, year INTEGER, kind TEXT, bill TEXT, date TEXT,"
        " addressee TEXT, line_item INTEGER DEFAULT 0, unnamed INTEGER DEFAULT 0, subject TEXT, pages TEXT, body_z BLOB,"
        " signer TEXT)"
    )
    slug = "52nd-legislature-2nd-regular-session"
    for bill in (None, "SB1510"):
        con.execute(
            "INSERT INTO vetoes (session_slug, year, kind, bill, date) VALUES (?, 2016, 'letter', ?, 'May 18 2016')", (slug, bill)
        )
    entries = [
        {
            "measure": m,
            "journal": "senate",
            "page": 741,
            "sponsors": [],
            "title": None,
            "vetoed": "2016-05-18",
            "vetoed_page": 741,
        }
        for m in ("SB1443", "SB1510")
    ]
    path = tmp_path / B.OUT_NAME
    path.write_text(B.render(slug, 2016, entries, []), encoding="utf-8")
    assert _name_unnamed_vetoes(con, slug, 2016, path) == 1
    assert sorted(r[0] for r in con.execute("SELECT bill FROM vetoes")) == ["SB1443", "SB1510"]


def test_every_name_before_the_colon_is_a_prime_sponsor_of_either_chamber():
    from azlex_tools.journals import bill_histories as B

    got = B.sponsors(
        "Senators Barto, Driggs, Lopez, Pancrazi, Yee; Representative Steele: Senators Biggs, Bradley; "
        "Representatives Brophy McGee, Carter"
    )  # 2013 SB1374
    roles = {(s["name"], s["chamber"]): s["role"] for s in got}
    assert roles[("Steele", "house")] == "prime" and roles[("Yee", "senate")] == "prime"
    assert roles[("Biggs", "senate")] == "cosponsor" and roles[("Carter", "house")] == "cosponsor"
    got = B.sponsors("Senators Finchem: Farnsworth, Rogers; Representative Martinez")
    assert [(s["name"], s["role"]) for s in got] == [
        ("Finchem", "prime"), ("Farnsworth", "cosponsor"), ("Rogers", "cosponsor"), ("Martinez", "cosponsor")
    ]  # fmt: skip


def test_the_senate_journal_names_every_sponsor_prime_without_a_colon():
    from azlex_tools.journals.bill_histories import sponsors

    roles = lambda t, j: [(s["name"], s["role"]) for s in sponsors(t, j)]  # noqa: E731
    # validation rounds 33-35: all primes on apps.azleg.gov (2008 HB2132, 2013 HB2096, 2015 SB1274, 2016 SB1019, SB1024)
    assert roles("Representatives McLain, Burges, Groe; Senator Aguirre", "senate") == [
        ("McLain", "prime"), ("Burges", "prime"), ("Groe", "prime"), ("Aguirre", "prime")]  # fmt: skip
    # the House's journal prints co-sponsors after a semicolon (2023 HB2063); a colon still ends the primes (2019 HB2011)
    assert roles("Representative Martinez; Senators Carroll, Shope", "house") == [
        ("Martinez", "prime"), ("Carroll", "cosponsor"), ("Shope", "cosponsor")]  # fmt: skip
    assert roles("Representative Griffin: Senator Borrelli", "senate") == [("Griffin", "prime"), ("Borrelli", "cosponsor")]


def test_the_senate_journal_s_all_primes_rule_ends_in_2016():
    from azlex_tools.journals.bill_histories import sponsors

    # 2019 SB1472: Grantham and Petersen are co-sponsors on apps.azleg.gov (validation round 40)
    got = [
        (s["name"], s["role"]) for s in sponsors("Senator Farnsworth E (12); Representatives Grantham, Petersen", "senate", 2019)
    ]
    assert got == [("Farnsworth E (12)", "prime"), ("Grantham", "cosponsor"), ("Petersen", "cosponsor")]
    assert sponsors("Senator Quezada; Representative Andrade", "senate", 2016)[1]["role"] == "prime"  # 2016 SB1024


def test_a_short_title_run_onto_the_sponsors_name():
    # 2007 Senate heads (pp. 1-3), the OCR dropping or mangling the " - " before the title
    rows = [
        (1, None, None, s)
        for s in [
            "SENATE BILL 1007, by Senator Waring-vehicle license tax; military exemption",
            "1/8",
            "SENATE BILL 1012, by Senator Waringnational guard",
            "1/8",
            "SENATE BILL 1020, by Senator Waring. serious offenses; consecutive sentencing",
            "1/8",
            "SENATE BILL 1047, by Senator Gray L · private investigator licensing",
            "1/8",
            "SENATE BILL 1365, by Senator Gray Ltechnical correction",
            "1/8",
            "SENATE BILL 1637, by Senator Brown Navajo multipurpose building",
            "1/8",
            "SENATE BILL 1638, by Senator Brown - capitol",
            "1/8",
            "SENATE BILL 1639, by Senators Ugenti-Rita, Waring - taxes",
            "1/8",
        ]
    ]
    got = B.parse(rows, 2007, "senate")
    assert [(e["sponsors"][-1]["name"], e["title"]) for e in got] == [
        ("Waring", "vehicle license tax; military exemption"),
        ("Waring", "national guard"),
        ("Waring", "serious offenses; consecutive sentencing"),
        ("Gray L", "private investigator licensing"),
        ("Gray L", "technical correction"),
        ("Brown", "Navajo multipurpose building"),
        ("Brown", "capitol"),
        ("Waring", "taxes"),
    ]
    assert got[-1]["sponsors"][0]["name"] == "Ugenti-Rita"


def test_a_cross_reference_printed_closed_up_or_without_a_dash_is_not_the_title():
    from azlex_tools.journals.bill_histories import short_title

    assert short_title("indigent defense fund; distribution; purpose-Identical to SB 1350") == (
        "indigent defense fund; distribution; purpose"
    )
    assert short_title("gifted pupils; funding Identical to SB 1105") == "gifted pupils; funding"
    assert short_title("nursing shortage; workforce preparation; planIdentical to HB 2633") == (
        "nursing shortage; workforce preparation; plan"
    )
    assert short_title("spay and neuter; tax checkoff. Identical to SB 1101") == "spay and neuter; tax checkoff"
    assert short_title("impersonation; veteran; armed forces – See SB 1424, Ch 69") == ("impersonation; veteran; armed forces")
    assert short_title("See HB 2972") is None and short_title("Identical to HB 2963") is None
    # a strike-everything's own title and a title's own words stay
    assert short_title("schools; oversight - now: legal presence") == "schools; oversight - now: legal presence"
    assert short_title("sex offenders; see-through fencing") == "sex offenders; see-through fencing"
