from azlex_tools.elections import elections
from azlex_tools.governor import vetoes


def test_veto_letters_are_cut_apart_and_read():
    """Laws 2017's GOVERNOR'S MESSAGES and Laws 1939's letter to the Secretary of State, abridged."""
    lines = [
        ("p1275", l)
        for l in [
            "State of Arizona",
            "EXECUTIVE OFFICE",
            "March 24, 2017",
            "Dear Speaker Mesnard:",
            "Today, I vetoed H.B. 2162. This bill is substantially the same as another residency bill",
            "that I vetoed in 2015.",
            "Sincerely,",
            "/s/Douglas A. Ducey",
            "Governor",
        ]
    ] + [
        ("p1282", l)
        for l in [
            "EXECUTIVE OFFICE",
            "May 22, 2017",
            "Dear Secretary Reagan:",
            "Today I vetoed Senate Bill 1036. While I support",
            "providing the State Board for Charter Schools exemption, I vetoed page 31, line 8.",
            "Sincerely,",
            "Douglas A. Ducey",
        ]
    ]
    got = [vetoes.describe(x) for x in vetoes.letters(lines)]
    assert [(g["date"], g["to"], g["bills"], g["line_item"], g["signer"]) for g in got] == [
        ("March 24 2017", "Dear Speaker Mesnard", ["HB2162"], False, "Douglas A. Ducey"),
        ("May 22 2017", "Dear Secretary Reagan", ["SB1036"], False, "Douglas A. Ducey"),
    ]  # vetoes it all: "page 31" is a quote


def test_a_reluctant_veto_and_what_makes_a_line_item_letter():
    """Laws 2011: "Today I reluctantly vetoed Senate Bill 1041" (in a letter recalling a bill "I signed into law"), and SB
    1201's full veto quoting "page 8, lines 1 through 6"; Laws 2001: "to veto two appropriations contained in House Bill
    2208", and a letter that signs the rest and strikes "page 8, line 11"."""
    reluctant = [
        "EXECUTIVE OFFICE",
        "April 29, 2011",
        "Dear Secretary Bennett:",
        "Today I reluctantly vetoed Senate Bill 1041.",
        "As you know, House Bill 2001, which I signed into law in February, contained incentives.",
        "Sincerely,",
    ]
    quoting = [
        "EXECUTIVE OFFICE",
        "April 29, 2011",
        "Dear Secretary Bennett:",
        "Today I vetoed Senate Bill 1201.",
        "It preempts bodies licensing firearms (page 8, lines 1 through 6).",
        "Sincerely,",
    ]
    items = [
        "EXECUTIVE OFFICE",
        "May 7, 2001",
        "Dear Speaker Weiers:",
        "Today I exercised my authority to veto two",
        "appropriations contained in House Bill 2208.",
        "Sincerely,",
    ]
    signs = [
        "EXECUTIVE OFFICE",
        "May 8, 2001",
        "Dear Speaker Weiers:",
        "Today I signed House Bill 2209, but I vetoed the",
        "amount on page 8, line 11.",
        "Sincerely,",
    ]
    contracted = [
        "EXECUTIVE OFFICE",
        "May 10, 2016",
        "Dear Speaker Gowan:",
        "Today, I was glad to sign Senate Bill 1266.",
        "That is why I’m vetoing House Bill 2524.",
        "Sincerely,",
    ]  # Laws 2016
    got = [vetoes.describe([("p1", l) for l in x]) for x in (reluctant, quoting, items, signs, contracted)]
    assert [(g["bills"], g["line_item"], g["no_veto"]) for g in got] == [
        (["SB1041"], False, False),
        (["SB1201"], False, False),
        (["HB2208"], True, False),
        (["HB2209"], True, False),
        (["HB2524"], False, False),
    ]


def test_a_letter_handing_over_a_veto_names_the_bill():
    lines = [
        ("p417", l)
        for l in [
            "EXECUTIVE OFFICE",
            "March 21, 1939.",
            "Dear Mr. Moore:",
            "I hand you herewith my veto of House Bill No. 1, which would create a State Board",
            "of Health.",
            "Respectfully,",
            "R. T. JONES",
        ]
    ]
    [g] = [vetoes.describe(x) for x in vetoes.letters(lines)]
    assert g["bills"] == ["HB1"] and g["date"] == "March 21 1939" and g["signer"] == "Robert T. Jones"


def test_measure_votes_from_the_canvass_proclamation():
    """Laws 1990: the Secretary of State's proclamation of the 1988 general election's measures."""
    lines = [
        (979, l)
        for l in [
            "WHEREAS; the returns of the General Election held on the first Tuesday after the first Monday in November, 1988",
            "PROPOSITION 100: A concurrent resolution proposing an Amend-",
            "ment to the Constitution of Arizona relating to",
            "the Executive Department.",
            "Yes 440,859",
            "No 649,041",
            "PROPOSITION 101: A concurrent resolution relating to the Corporation Commission.",
            "Yes 612,045",
            "No 401,233",
        ]
    ]
    got = elections.parse(lines)
    assert [(c["number"], c["election"], c["yes"], c["no"], c["passed"]) for c in got] == [
        (100, "1988 General", 440859, 649041, False),
        (101, "1988 General", 612045, 401233, True),
    ]
    assert got[0]["description"].startswith("A concurrent resolution proposing")


def test_a_results_table_takes_the_state_totals():
    lines = [
        (1140, l)
        for l in [
            "2020 GENERAL ELECTION RESULTS",
            "PROPOSITION 207",
            "Apache YES 12,001 NO 9,113",
            "Maricopa YES 1,124,880 NO 755,620",
            "TOTAL YES 1,956,440 NO 1,036,446",
        ]
    ]
    [c] = elections.parse(lines)
    assert (c["number"], c["election"], c["yes"], c["no"], c["passed"]) == (207, "2020 General", 1956440, 1036446, True)


def test_a_letter_vetoes_only_the_bills_of_its_veto_sentence():
    """Laws 2023: a letter that recalls an earlier veto, one that vetoes the budget's thirteen bills naming one, and
    an OCR-misread month (Laws 2024, "Apnil")."""
    later = [
        ("p1450", l)
        for l in [
            "State of Arizona",
            "EXECUTIVE OFFICE",
            "June 8, 2023",
            "President Petersen,",
            "Today, I vetoed SB 1040. Like SB 1001, which I vetoed in May, this bill falls short.",
            "Sincerely,",
            "/s/ Katie Hobbs",
        ]
    ]
    budget = [
        ("p1387", l)
        for l in [
            "EXECUTIVE OFFICE",
            "February 16, 2023",
            "President Petersen,",
            "Today I vetoed SB 1523, along with the twelve other FY2024 budget bills that were",
            "transmitted to my office.",
            "Sincerely,",
            "/s/ Katie Hobbs",
        ]
    ]
    misread = [
        ("p0817", l)
        for l in [
            "EXECUTIVE OFFICE",
            "Apnil 16, 2024",
            "President Petersen,",
            "Today, I vetoed Senate Bill 1097.",
            "Sincerely,",
            "s/ Katie Hobbs",
        ]
    ]
    got = [vetoes.describe(x) for x in vetoes.letters(later + budget + misread)]
    assert [(g["bills"], g["unnamed"], g["date"], g["to"]) for g in got] == [
        (["SB1040"], 0, "June 8 2023", "President Petersen"),
        (["SB1523"], 12, "February 16 2023", "President Petersen"),
        (["SB1097"], 0, "April 16 2024", "President Petersen"),
    ]


def test_every_veto_statement_counts_and_nothing_else():
    """Laws 2023, a letter vetoing two bills in two sentences; Laws 2024, one that signs one bill and vetoes another,
    its S read as $."""
    two = [
        ("p1652", l)
        for l in [
            "EXECUTIVE OFFICE",
            "April 18, 2023",
            "Today, I vetoed SB 1255.",
            "The process is rigorous, transparent, and effective. | have vetoed HB 2254.",
            "Sincerely,",
            "Katie Hobbs",
        ]
    ]
    sign = [
        ("p0812", l)
        for l in [
            "EXECUTIVE OFFICE",
            "April 2, 2024",
            "Upon the Senate's return, I anticipate the transmission",
            "of SB1078. | intend to sign SB 1078. Because SB 1336 significantly overlaps with SB1078,",
            "I am vetoing $B1336 as duplicative.",
            "Sincerely,",
            "Katie Hobbs",
        ]
    ]
    got = [vetoes.describe(x)["bills"] for x in vetoes.letters(two + sign)]
    assert got == [["SB1255", "HB2254"], ["SB1336"]]


def test_misread_bill_numbers_and_months():
    """Laws 2023 letters 69 and 89 and Laws 2024's "Apnl": a 1 read as "]", a comma for a period, a month misread."""
    a = [
        ("p1428", l)
        for l in [
            "EXECUTIVE OFFICE",
            "May 19, 2023",
            "Today I vetoed HB 244]",
            "Instead, | call upon you to take action and send HB 2561 to my desk.",
            "Sincerely,",
            "Katie Hobbs",
        ]
    ]
    b = [
        ("p1440", l)
        for l in ["EXECUTIVE OFFICE", "June 5, 2023", "Therefore, | am vetoing S.B, 1201.", "Sincerely,", "Katie Hobbs"]
    ]
    c = [
        ("p0824", l)
        for l in ["EXECUTIVE OFFICE", "Apnl 23, 2024", "Today, I vetoed House Bill 2581.", "Sincerely,", "Katie Hobbs"]
    ]
    got = [(g["bills"], g["date"]) for g in (vetoes.describe(x) for x in vetoes.letters(a + b + c))]
    assert got == [(["HB2441"], "May 19 2023"), (["SB1201"], "June 5 2023"), (["HB2581"], "April 23 2024")]


def test_headings_listed_before_their_texts_take_them_in_turn():
    """Laws 2003, the 2002 canvass read as one column: Prop 203's text runs over from the page before, then four
    headings, then each measure's text and votes in turn."""
    lines = [(437, l) for l in ["PROPOSITION 203", "An initiative measure amending Title 13 ... amending"]] + [
        (438, l)
        for l in [
            "PROPOSITION 300",
            "PROPOSITION 301",
            "PROPOSITION 302",
            "PROPOSITION 303",
            "Title 41, Chapter 11, Article 1 by adding section 41-1604.18, Arizona Revised Statutes; relating to drugs.",
            "YES 504,607",
            "NO 678,446",
            "A concurrent resolution amending section 37-521; relating to state school trust land revenues.",
            "YES 855,687",
            "NO 274,316",
            "A concurrent resolution relating to the state lottery commission.",
            "YES 845,072",
            "NO 317,246",
            "A concurrent resolution amending section 13-901.01; relating to probation.",
            "YES 803,354",
            "NO 348,369",
            "A concurrent resolution amending Title 42 ... relating to tobacco taxes.",
            "YES 791,295",
            "NO 389,619",
        ]
    ]
    got = {c["number"]: c for c in elections.parse(lines)}
    assert (got[203]["yes"], got[203]["no"]) == (504607, 678446) and "drugs" in got[203]["description"]
    assert (got[300]["yes"], got[300]["no"]) == (855687, 274316) and "trust land" in got[300]["description"]
    assert (got[303]["yes"], got[303]["no"]) == (791295, 389619) and "tobacco" in got[303]["description"]


def test_vote_lines_with_specks():
    """Laws 1980: "No ’ 56,566" and "Yes 186,258 -" are Prop 101's votes; Prop 102's follow."""
    lines = [
        (11, l)
        for l in [
            "Proposition 101: Amending Arizona Constitution, Article IX, by adding Section 2.1.",
            "Yes 186,258 -",
            "No ’ 56,566",
            "Proposition 102: Amending Arizona Constitution, Article IX.",
            "Yes 198,809",
            "No 47,403",
        ]
    ]
    got = {c["number"]: (c["yes"], c["no"]) for c in elections.parse(lines)}
    assert got == {101: (186258, 56566), 102: (198809, 47403)}


def test_a_heading_printed_twice_is_one_measure():
    """Laws 2023: each measure's page opens with "PROPOSITION 129" and then "PROPOSITION 129: Proposing ..."."""
    lines = [
        (1475, l)
        for l in [
            "PROPOSITION 129",
            "PROPOSITION 129: Proposing an amendment to the Constitution of Arizona",
            "YES 1,311,046",
            "NO 1,062,533",
        ]
    ] + [
        (1479, l)
        for l in [
            "PROPOSITION 129",
            "SECTION 3. ...",
            "PROPOSITION 130",
            "PROPOSITION 130: Proposing an amendment; Repealing Article",
            "YES 1,476,583",
            "NO 840,299",
        ]
    ]
    got = {c["number"]: (c["yes"], c["no"]) for c in elections.parse(lines)}
    assert got == {129: (1311046, 1062533), 130: (1476583, 840299)}


def test_boxed_votes_and_a_heading_with_its_own_text():
    """Laws 2019: a failed measure's votes only in a boxed table, No first; the next measure's heading has its text."""
    lines = (
        [(1158, l) for l in ["PROPOSITION 127", "ELECTION RESULTS ON PROPOSITION 127", "[No [| 1580101 ‘|", "| Yes L_ 723,138 |"]]
        + [
            (1159, l)
            for l in ["PROPOSITION 305", "ELECTION RESULTS ON PROPOSITION 305", "| | Yes | 790608 | | No il 1,457,070 |"]
        ]
        + [(1172, l) for l in ["PROPOSITION 306: Amends Sections 16-948 and 16-956", "YES 1,248,675", "NO 973,385"]]
    )
    got = {c["number"]: (c["yes"], c["no"]) for c in elections.parse(lines)}
    assert got == {127: (723138, 1580101), 305: (790608, 1457070), 306: (1248675, 973385)}


def test_a_description_citing_a_measure_is_not_a_heading():
    """2000: Prop 202's description repeals "Proposition 303 of the 1998 general election"; that line is its text."""
    lines = [
        (1, l)
        for l in [
            "PROPOSITION 200",
            "PROPOSITION 202",
            "An act relating to tobacco.",
            "YES 837,557",
            "NO 605,094",
            "Amending Title 11; repealing",
            "Proposition 303 of the 1998 general election, Section 1;",
            "relating to urban growth.",
            "YES 436,345",
            "NO 1,027,674",
        ]
    ]
    got = [(m["number"], m["yes"], m["no"]) for m in elections.parse(lines)]
    assert got == [(200, 837557, 605094), (202, 436345, 1027674)]


def test_a_heading_missing_its_p_and_votes_on_the_heading_line():
    """Laws 1981: ">roposition 101:" in the canvass, and each measure's page closes "Proposition 104 Yes 385,035 No 406,944"."""
    lines = (
        [
            (1313, l)
            for l in [">roposition 101: A concurrent resolution proposing amendments", "of Arizona.", "Yes 537,240", "No 252,688"]
        ]
        + [(1321, l) for l in ["PROPOSITION 104", "HOUSE CONCURRENT RESOLUTION 2006", "Proposition 104 Yes 385,035 No 406,944"]]
        + [(1340, l) for l in ["Proposition 105 Yes 436,290 No 342,603"]]
    )
    got = {c["number"]: (c["yes"], c["no"]) for c in elections.parse(lines)}
    assert got == {101: (537240, 252688), 104: (385035, 406944), 105: (436290, 342603)}


def test_a_veto_year_misread_by_one_digit_takes_the_sessions(tmp_path, monkeypatch):
    """Laws 1993: "April 22, 1998" (3 read as 8); a letter of the year before is a reprint and dropped (test_vetoes)."""
    from azlex_tools.governor import vetoes

    s = tmp_path / "1993" / "41st-legislature-1st-regular-session"
    (s / "session-laws").mkdir(parents=True)
    monkeypatch.setattr(vetoes, "block_pages", lambda vol: [])
    monkeypatch.setattr(vetoes, "letters", lambda lines: [[("p1", "x")], [("p1", "y")]])
    monkeypatch.setattr(vetoes, "describe", lambda letter: {"date": "April 22 1998" if letter[0][1] == "x" else "April 23 1993"})
    assert [f["date"] for f in vetoes.session_vetoes(s)[0]] == ["April 22 1993 (printed 1998)", "April 23 1993"]


def test_two_measures_never_poll_the_same_votes():
    """Laws 1981: the canvass gives Proposition 800 434,162 to 354,421; the measure's own page is headed "PROPOSITION
    300" (8 read as 3), whose real votes were on a page blank in the scan. Laws 1995: the canvass's "163" is 103."""
    lines = [
        (1315, l) for l in ["PROPOSITION 800: Recommendations of the Commission on Salaries", "Yes 434,162", "No 354,421"]
    ] + [
        (1332, l)
        for l in ["PROPOSITION 300", "RECOMMENDATIONS OF THE COMMISSION ON SALARIES", "Proposition 300 Yes 434,162 No 354,421"]
    ]
    got = {c["number"]: (c["yes"], c["no"]) for c in elections.parse(lines)}
    assert got == {300: (None, None), 800: (434162, 354421)}
    lines = [
        (1075, l)
        for l in [
            "PROPOSITION 102 A concurrent resolution",
            "YES 552,028",
            "NO 515,611",
            "PROPOSITION 163 Proposing an amendment",
            "YES 431,846",
            "NO 663,313",
        ]
    ] + [(1083, l) for l in ["PROPOSITION 103", "Yes 431,846 No 663,313"]]
    got = {c["number"]: (c["yes"], c["no"]) for c in elections.parse(lines)}
    assert got == {102: (552028, 515611), 103: (431846, 663313)}


def test_a_list_of_vetoed_bills_and_a_letter_that_only_signs():
    """Laws 2021: "Today I vetoed the following bills:" with one line of the list set further down by the OCR; a
    letter that only signs (HB 2241) is no veto; a line-item letter signs too and is kept (Laws 1992, 9th S.S.)."""
    listed = [
        ("p1117", l)
        for l in [
            "EXECUTIVE OFFICE",
            "May 28, 2021",
            "Dear President Fann and Speaker Bowers,",
            "Today I vetoed the following bills:",
            "S.B. 1215; S.B. 1408; S.B.1514; H.B. 2001;",
            "Some of these contain good policy.",
            "S.B. 1022; S.B. 1030;",
            "delivering historic tax relief.",
            "Sincerely,",
            "/s/Douglas A. Ducey",
        ]
    ]
    signs = [
        ("p1118", l)
        for l in [
            "EXECUTIVE OFFICE",
            "July 9, 2021",
            "Dear Secretary Hobbs:",
            "Today, I signed H.B. 2241. This legislation ensures that students are taught.",
            "Sincerely,",
            "/s/Douglas A. Ducey",
        ]
    ]
    item = [
        ("p0053", l)
        for l in [
            "EXECUTIVE OFFICE",
            "July 13, 1992",
            "Dear Secretary Mahoney:",
            "Today, I signed into Law H.B. 2002, with the exception section 5, page 4, lines 9-36.",
            "I, therefore, respectfully item veto the amount referenced above.",
            "Sincerely,",
            "/s/Fife Symington",
        ]
    ]
    unsigned = [
        ("p1296", l)
        for l in [
            "EXECUTIVE OFFICE",
            "July 6, 2022",
            "Dear Secretary Hobbs,",
            "H.B. 2156 is being provided without signature, pursuant to Article V, Section 7.",
            "Sincerely,",
            "/s/Douglas A. Ducey",
        ]
    ]
    old = [
        ("p0101", l)
        for l in [
            "EXECUTIVE OFFICE",
            "March 3, 1941",
            "Honorable Speaker:",
            "I return herewith, without my approval, House Bill No. 52.",
            "Respectfully,",
            "Sidney P. Osborn",
        ]
    ]
    bullets = [
        ("p0834", l)
        for l in [
            "EXECUTIVE OFFICE",
            "June 19, 2024",
            "Speaker Toma & President Petersen,",
            "Today | vetoed the following bills:",
            "e HB 2017 assured water supply; commingling",
            "e HB 2062 assured water supply; certificate; model",
            "e SB 1172 land division; water",
            "I have also vetoed SB 1172.",
            "I have signed several key pieces of legislation,",
            "including SB 1081, SB 1181, and SB 1242.",
            "Sincerely,",
            "/s/ Katie Hobbs",
        ]
    ]
    got = [vetoes.describe(x) for x in vetoes.letters(listed + signs + item + unsigned + old + bullets)]
    assert [(g["bills"], g["no_veto"]) for g in got] == [
        (["SB1215", "SB1408", "SB1514", "HB2001", "SB1022", "SB1030"], False),
        ([], True),
        (["HB2002"], False),
        ([], True),
        (["HB52"], False),
        (["SB1172", "HB2017", "HB2062"], False),
    ]


def test_a_percent_sign_in_a_bill_number():
    """Laws 2023: "I have vetoed HB 25%6." is HB 2586."""
    letter = [
        ("p1399", l) for l in ["EXECUTIVE OFFICE", "April 5, 2023", "Speaker Toma,", "I have vetoed HB 25%6.", "Sincerely,"]
    ]
    assert vetoes.describe(letter)["bills"] == ["HB2586"]


def test_veto_wording_that_recalls_and_the_old_disapproval():
    """2016: "veto" recalls an earlier one in a letter that signs SB 1248; 1957: "transmitting herewith Senate Bill No. 79
    ... with my disapproval"; 1981: "I have today vetoed"; 1999: "with the exception of language that I vetoed"."""

    def one(*lines):
        return vetoes.describe(
            [("p1", l) for l in ("EXECUTIVE OFFICE", "March 1, 2016", "Dear Secretary Reagan:") + lines + ("Sincerely,",)]
        )

    recall = one("Last year, I issued my first veto in office on a similar bill.", "Today I signed SB 1248.")
    assert (recall["bills"], recall["no_veto"]) == ([], True)
    old = one(
        "I am transmitting herewith Senate Bill No. 79, an act relating to the State Fair, with my disapproval for the "
        "following reasons:",
        "The fair has been run at a loss.",
    )
    assert old["bills"] == ["SB79"]
    assert one("I have today vetoed Senate Bill 1002.")["bills"] == ["SB1002"]
    assert one("Today I vetoed $.B. 1308 because it failed.", "The budget I signed last week is enough.")["bills"] == ["SB1308"]
    item = one("Today I signed into law Senate Bill 1013 with the exception of language that I vetoed.")
    assert (item["bills"], item["line_item"], item["no_veto"]) == (["SB1013"], True, False)


def test_companion_bills_recalled_vetoes_and_letters_that_let_a_bill_become_law():
    """1958 SB 85 (its companion SB 86 named later), 1941 SB 194 (approved), 2008 (a 2007 veto recalled), 1985 SB 1041
    and 1987 SB 1209 (no vetoes)."""

    def one(*lines):
        return vetoes.describe(
            [("p1", l) for l in ("EXECUTIVE OFFICE", "March 18, 1958", "Dear Mr. Secretary:") + lines + ("Sincerely,",)]
        )

    assert one(
        "I am transmitting herewith Senate Bill No. 85, being An Act Relating to schools, for filing with my "
        "disapproval for the following reasons:",
        "It is a companion bill to SB 86, which I have also filed in your office with my disapproval.",
    )["bills"] == ["SB85"]
    assert one(
        "I return herewith House Bill No. 54 with my disapproval.",
        "Its provisions are incorporated in Senate Bill No. 194, which I have this day approved.",
    )["bills"] == ["HB54"]
    assert one("Last July 2, 2007, I vetoed House Bill 2020.", "Today I signed House Bill 2030.")["no_veto"]
    assert one(
        "I am enclosing Senate Bill 1041 without my signature.",
        "Pursuant to Article 5, Section 7 of the Constitution, the bill will become law.",
    )["no_veto"]
    assert one(
        "EXPRESSION OF EXECUTIVE INTENT RE: SENATE BILL 1209",
        "The appropriation for the department is intended for the program, not to veto the plan.",
    )["no_veto"]


def test_a_two_digit_measure_with_no_votes_is_dropped_from_1977(tmp_path, monkeypatch):
    """Laws 2023: "PROPOSITION 12%" is 129, listed again in full; numbers start at 100 since the 1976 election."""
    s = tmp_path / "2023" / "56th-legislature-1st-regular-session"
    (s / "session-laws").mkdir(parents=True)
    monkeypatch.setattr(elections, "results_pages", lambda vol: [1])
    monkeypatch.setattr(elections, "page_lines", lambda vol, p: [])
    monkeypatch.setattr(
        elections, "parse", lambda lines: [{"number": 12, "pages": [1]}, {"number": 129, "yes": 5, "no": 3, "pages": [1]}]
    )
    assert [c["number"] for c in elections.session_measures(s)] == [129]


def test_a_vetoed_resolution_is_named_as_one():
    """Laws 2012: "Today, I vetoed House Joint Resolution 2001." is HJR 2001, not HB 2001."""
    letter = [
        ("p1305", l)
        for l in [
            "EXECUTIVE OFFICE",
            "April 12, 2012",
            "Dear Speaker Tobin,",
            "Today, I vetoed House Joint Resolution 2001. The resolution provides that",
            "Sincerely,",
        ]
    ]
    assert vetoes.describe(letter)["bills"] == ["HJR2001"]


def test_a_special_election_s_measures_keep_their_own_votes_and_the_general_s_theirs():
    """Laws 2017: the May 2016 special's Props 123 and 124, headed above their election's line, with the state totals
    in a column after the county rows; then the general election's Prop 205, whose votes went to 123."""
    page = [
        (1310, l)
        for l in [
            "PROPOSITION 123",
            "YES",
            "NO",
            "PROPOSITION 124",
            "YES",
            "NO",
            "STATE OF ARIZONA OFFICIAL CANVASS",
            "2616 May Special Election - May 17, 2016",
            "PROPOSING AN AMENDMENT TO THE CONSTITUTION OF ARIZONA;",
            "5003 11316 9,362",
            "TOTAL",
            "536.365",
            "518.349",
            "719,554",
            "302.195",
            "9102 TVIDIdS",
        ]
    ]
    general = [
        (1312, l)
        for l in [
            "2016 GENERAL ELECTION RESULTS",
            "PROPOSITION 205",
            "WHEREAS, the returns for the General Election held on the 8th day of November 2016",
            "YES 1,233,323",
            "NO 1,300,344",
        ]
    ]
    got = [(c["number"], c["election"], c["yes"], c["no"]) for c in elections.parse(page + general)]
    assert got == [
        (123, "2016 Special", 536365, 518349),
        (124, "2016 Special", 719554, 302195),
        (205, "2016 General", 1233323, 1300344),
    ]


def test_a_number_read_only_from_a_county_tally_is_no_measure():
    """Laws 2015: "PROPOSITION 104" over a county table, its "description" the table's heading, no votes."""
    lines = [
        (970, l)
        for l in [
            "2014 General Election - November 4, 2014",
            "PROPOSITION 104",
            "2014 General Election - Novamber 4, 2014 Compiled and tssued by lhe Arlzona Secrelary of Stata",
        ]
    ]
    [c] = elections.parse(lines)
    assert c["yes"] is None and elections.TALLY_TEXT.match(c["description"])


def test_a_veto_recalled_from_another_year_is_not_this_letters():
    from azlex_tools.governor.vetoes import describe

    lines = [
        "EXECUTIVE OFFICE",
        "May 8, 2007",
        "Dear President Bee:",
        "Today I vetoed Senate Bill 1236, which would have precluded the state from accepting a consular card.",
        "I did so for many of the same reasons I vetoed Senate Bill 1511 on May 6, 2005. Without the",
        "ability to accept a consular ID card, officers may be unable to confirm identities.",
        "Sincerely,",
        "Janet Napolitano",
    ]
    assert describe([("p1", l) for l in lines])["bills"] == ["SB1236"]


def test_vetoed_bills_printed_in_full_are_read_from_every_volume_once_each_with_no_letter_read(tmp_path):
    # the loop read only the last volume, once per letter, and nothing where no letter was read
    from azlex_tools.governor import vetoes

    session = tmp_path / "1951" / "20th-legislature-1st-regular-session"
    for vol, bill in (("session-laws-a", "hb-12"), ("session-laws-b", "sb-34")):
        ch = session / vol / "sections" / bill / "chapter.md"
        ch.parent.mkdir(parents=True)
        ch.write_text("---\nvetoed: true\npages: [5]\n---\n\nAN ACT\nRELATING TO WATER; AMENDING SECTION 75-101.\n")
    found, bills = vetoes.session_vetoes(session)
    assert found == [] and [b["bill"] for b in bills] == ["HB12", "SB34"]
    assert bills[0]["subject"] == "WATER"


def test_a_stop_misread_after_senate_does_not_lose_the_vetoed_bill():
    """Laws 1983 1st special p. 62 (printed 1758): "I have today vetoed Senate. Bill 1014" cut the sentence at
    "Senate.", and the letter was read as vetoing SB 1022, the bill it says it has "also vetoed"."""
    letter = [
        "December 28, 1983",
        "Dear Mr. President:",
        "I have today vetoed Senate. Bill 1014 and am",
        "herewith returning it to the Senate. Enactment of this",
        "bill was conditioned upon my signature of Senate Bill",
        "1022, which I have also vetoed.",
        "Although I could support Senate Bill 1014 as",
        "part of a comprehensive corrections program, for the",
        "reasons outlined in my letter relating to Senate Bill 1022,",
        "I cannot support this measure without corresponding consider-",
        "ation of the means of financing an overall corrections package.",
        "Sincerely,",
    ]
    assert vetoes.describe([("p62", l) for l in letter])["bills"] == ["SB1014"]
