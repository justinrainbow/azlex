def test_forwarding_with_my_veto_and_a_section_sign_for_s():
    from azlex_tools.governor import vetoes as V

    letter = [
        ("p0800", "EXECUTIVE OFFICE"),
        ("p0800", "May 2, 1997"),
        ("p0800", "Dear Secretary Hull:"),
        ("p0800", "I am forwarding with my veto, $.B. 1280, omnibus election law amendments. While most of the"),
        ("p0800", "bill was technical, I have signed other election bills this session."),
        ("p0800", "Sincerely,"),
    ]
    assert V.describe(letter)["bills"] == ["SB1280"]
    assert [V._bill(m) for m in V.BILL.finditer("I have today vetoed §.B. 1122 insurance")] == ["SB1122"]


def _letter(*lines, date="May 6, 1942"):
    return [("p1", l) for l in ("EXECUTIVE OFFICE", date, "Dear Mr. Secretary:", *lines, "Sincerely,", "/s/ X")]


def test_a_bill_approved_or_vetoed_before_is_not_this_letters():
    """Laws 1942 1st SS (HB 27 "which act I have already approved"), 1950 2nd SS (HB 56 vetoed in the 1st SS), 1979
    ("a measure I vetoed last year (H.B. 2112)"), 1984 2nd SS ("Yesterday I vetoed House Bill 2006"), 2008 ("for the
    same reasons | vetoed the identical House Bill 2235")."""
    from azlex_tools.governor import vetoes as V

    d1942 = _letter(
        "I hand you herewith House Bill No. 14, First Special Session, Fif-",
        "teenth Legislature, being “An Act relating to the purchasing agent.”",
        "In this connection, may I not point out that House Bill No. 27 of",
        "the First Special Session of the Fifteenth Legislature being “An",
        "Act relating to the state hospital for the insane, amending sections",
        "6 and 9, chapter 44, session laws of 1941, regular session”, which",
        "act I have already approved, makes it the duty of the business",
        "manager to purchase all supplies for the institution.",
        "As House Bill No. 27 accomplishes the purpose",
        "which House Bill No. 14 proposes to accomplish, I have this day",
        "disapproved House Bill No. 14, as being superfluous.",
    )
    d1950 = _letter(
        "I hand you herewith House Bill No. 16 “An Act relating to the special",
        "legislative committee on state operation”.",
        "I have disapproved House Bill No. 16 for the reason that it is prac-",
        "tically the same as House Bill No. 56 which I disapproved in the",
        "First Special Session of the Nineteenth Legislature. I am disapproving House Bill 16 for the same",
        "reasons.",
    )
    d1979 = _letter(
        "I have today, April 21, 1979, vetoed H.B. 2172 and am returning it herewith",
        "to the House.",
        "House Bill 2172 is identical to a measure I vetoed last year (H.B. 2112) and",
        "my reasons for disapproving this bill remain the same.",
        date="April 21, 1979",
    )
    d1984 = _letter(
        "I have today vetoed House Bill 2005, and, the Second",
        "Special Session of the 36th Legislature having adjourned,",
        "am filing the bill in the Office of the Secretary of State herewith.",
        "Yesterday I vetoed House Bill 2006 for reasons",
        "previously stated.",
        date="July 6, 1984",
    )
    d2008 = _letter(
        "It will come to no surprise to you that I vetoed Senate Bill 1255 for the same reasons |",
        "vetoed the identical House Bill 2235.",
        date="May 6, 2008",
    )
    assert [V.describe(x)["bills"] for x in (d1942, d1950, d1979, d1984, d2008)] == [
        ["HB14"],
        ["HB16"],
        ["HB2172"],
        ["HB2005"],
        ["SB1255"],
    ]


def test_a_line_item_letter_is_of_the_bill_it_signs_and_a_signing_letter_vetoes_nothing():
    """Laws 1992 7th SS (signs H.B. 2002, recalls H.B. 2001), 2001 (signs SB 1577, "consistent with my actions on
    House Bill 2631"), 2009 3rd SS (signs HB 2011, recalls HB 2006); 2007 (signs HB 2779: "Unlike House Bill 2577
    from last session, which I vetoed", and "On page 6, line 14, the bill cites"), 1989 (bills allowed "to pass into
    law without my signature": "I cannot line item veto this bill")."""
    from azlex_tools.governor import vetoes as V

    d1992 = _letter(
        "Today I signed into Law H.B. 2002 (40th Legislature, 7th Special Session), FY",
        "1992 General Appropriation; Reductions and Changes, with the exception of",
        "selected lines which I line-item vetoed.",
        "I lined-out the General Fund authority due to my",
        "line-item veto of Section 7 of H.B. 2001 (40th Legislature, 7th Special Session).",
        date="March 28, 1992",
    )
    d2001 = _letter(
        "Today, I had the privilege to sign into law Senate Bill 1577, the Senator Andrew Nichols",
        "Comprehensive Health Insurance Coverage Act.",
        "However, I did use my constitutional authority to veto the appropriation found on page 240, lines",
        "5 through 13. This veto is consistent with my actions on House Bill 2631, General",
        "Appropriations Act.",
        date="May 7, 2001",
    )
    d2009 = _letter(
        "Today I signed House Bill 2011, the Third Special Sessions K-12 education budget",
        "reconciliation bill. Consistent with my actions on House Bill 2006, I have exercised my",
        "line item veto authority to preserve maintenance-of-effort levels.",
        date="September 4, 2009",
    )
    d2007 = _letter(
        "Today I signed House Bill 2779, the Legal Arizona Workers Act.",
        "Unlike House",
        "Bill 2577 from last session, which I vetoed because it offered employer amnesty and",
        "indemnification, this bill imposes tough consequences.",
        "Finally, ] note that House Bill 2779 contains an important typographical error. On page 6, line 14,",
        "the bill cites 8 U.S.C. § 1324b.",
        date="July 2, 2007",
    )
    d1989 = _letter(
        "I am transmitting three bills which I am allowing to",
        "pass into law without my signature:",
        "SB 1129 Health insurance; retiree; surviving spouse,",
        "SB 1140 Appropriations; department of state,",
        "When I vetoed a budget similar to SB 1140 two weeks",
        "ago, I stated that it did not meet the state's obligations.",
        "Unfortunately, I cannot line item veto",
        "this bill.",
        date="June 28, 1989",
    )
    got = [V.describe(x) for x in (d1992, d2001, d2009, d2007, d1989)]
    assert [(g["bills"], g["line_item"]) for g in got[:3]] == [(["HB2002"], True), (["SB1577"], True), (["HB2011"], True)]
    assert [(g["bills"], g["no_veto"]) for g in got[3:]] == [([], True), ([], True)]


def _session(tmp_path, year, name, files):
    s = tmp_path / str(year) / name
    s.mkdir(parents=True)
    for f, text in files.items():
        (s / f).write_text(text)
    return s


def test_a_letters_bill_number_is_checked_against_the_sessions_records(tmp_path):
    """Laws 1981: "Senate Bill 1831" (the Senate's bills end at SB 1410) beside "Senate Bill 1331", which the staff
    summaries record vetoed; "House Bill 2288" (chapter 124) beside "House Bill 2238 prohibits municipal governments";
    a number of no bill with no such twin is dropped, one the session enacted is noted."""
    from azlex_tools.governor import vetoes as V

    others = "".join(
        f"### 1981-03-18 · SB{n} · third reading · passed\n### 1981-03-18 · HB{n + 1000} · x\n" for n in range(1001, 1041)
    )
    s = _session(
        tmp_path,
        1981,
        "35th-legislature-1st-regular-session",
        {
            "floor-votes.md": others + "### 1981-03-18 · SB1331 · third reading\n### 1981-04-21 · HB2238 · final reading\n",
            "session-summaries.md": "## senate · vetoed · SB1331 · page 82\n",
            "chapter-bill-table.md": "| chapter | bill |\n|---:|---|\n| 124 | HB2288 | heading | HB2288 |\n",
        },
    )
    facts = V.session_facts(s)
    assert facts["covered"] == {"HB", "SB"} and "HB2288" in facts["acts"] and facts["vetoed"] == {"SB1331"}
    sb = {"bills": ["SB1831"], "line_item": False, "text": "I am today vetoing Senate Bill 1831. Senate Bill 1331 is bad."}
    hb = {
        "bills": ["HB2288"],
        "line_item": False,
        "text": "I have today vetoed House Bill 2288. House Bill 2238 prohibits municipal governments ...",
    }
    lone = {"bills": ["SB1888", "SB1005"], "line_item": False, "text": "I vetoed Senate Bill 1888 and Senate Bill 1005."}
    enacted = {"bills": ["HB2288"], "line_item": False, "text": "I vetoed House Bill 2288."}
    for d in (sb, hb, lone, enacted):
        V.check_bills(d, facts)
    assert [d["bills"] for d in (sb, hb, lone, enacted)] == [["SB1331"], ["HB2238"], ["SB1005"], ["HB2288"]]
    assert lone["notes"] == ["SB1888 dropped: the letter's number is of no bill the session's records name"]
    assert enacted["notes"][0].startswith("HB2288: the session has an act of this bill")


def test_a_letter_of_the_year_before_and_a_vetoed_bill_cut_from_a_letter_are_dropped(tmp_path, monkeypatch):
    """Laws 2006 reprints the April 22, 2005 veto of House Bill 2143 (2005's volume prints it); Laws 1942 1st SS files
    the letter's lines on House Bill No. 27 as a vetoed bill, but HB 27 is chapter 23."""
    from azlex_tools.governor import vetoes as V

    s = _session(tmp_path, 2006, "47th-legislature-2nd-regular-session", {})
    (s / "session-laws").mkdir()
    monkeypatch.setattr(V, "block_pages", lambda vol: [])
    monkeypatch.setattr(V, "letters", lambda lines: [[("p1", "x")], [("p1", "y")]])
    monkeypatch.setattr(
        V,
        "describe",
        lambda letter: {"date": "April 22 2005" if letter[0][1] == "x" else "April 11 2006", "bills": ["HB2143"]},
    )
    assert [f["date"] for f in V.session_vetoes(s)[0]] == ["April 11 2006"]
    monkeypatch.undo()

    s = _session(tmp_path, 1942, "15th-legislature-1st-special-session", {})
    for d, text in (
        ("chapter-23", "---\npages: [60]\n---\n\nCHAPTER 23 (House Bill No. 27)\nAN ACT\nRELATING TO THE STATE HOSPITAL.\n"),
        (
            "hb-27",
            "---\nvetoed: true\npages: [79]\n---\n\nHouse Bill No. 27.\nI can see no good reason to clutter up the statute books.\n",
        ),
        ("hb-14", "---\nvetoed: true\npages: [80]\n---\n\nHOUSE BILL NO. 14\nAN ACT\nRELATING TO THE PURCHASING AGENT.\n"),
    ):
        (s / "session-laws" / "sections" / d).mkdir(parents=True)
        (s / "session-laws" / "sections" / d / "chapter.md").write_text(text)
    assert [b["bill"] for b in V.session_vetoes(s)[1]] == ["HB14"]


def test_a_whole_bill_veto_of_a_bill_never_enacted_is_no_line_item(tmp_path, monkeypatch):
    """Laws 1979 HB 2055 ("all existing employees ..., with the exception of the director"), 1948 5th SS SB 56 (its
    title's "Subdivision 34 ... is hereby disapproved"), 2006 HB 2875 ("my May 28, 2004 line item veto message"):
    whole-bill vetoes of bills the session did not enact. A line-item letter of a bill it signs keeps its flag."""
    from azlex_tools.governor import vetoes as V

    whole = [
        _letter(
            "I have today, April 11, 1979, vetoed House Bill 2055 and am returning it",
            "to the House disapproved.",
            "Under the bill, all existing employees in that department, with the",
            "exception of the director, would continue to be covered by the state merit system.",
            date="April 11, 1979",
        ),
        _letter(
            "Senate Bill No. 56 of the Fifth Special Session, being “An Act Making a supplemental appropria-",
            "tion to the Veterans’ Service Officer”, an emergency measure making an addition to the appropriation",
            "contained in Subdivision 34, Section 1, Chapter 142, Laws of 1947, Regular Session, is hereby disapproved.",
            date="March 23, 1948",
        ),
        _letter(
            "Today I signed a comprehensive package of bills comprising the state's FY 2006-07 budget.",
            "As we discussed and agreed, however, ] am returning with my veto House Bill 2875, a bill that again",
            "tries to alter the building renewal formula. My reasons are the same as those set forth in",
            "my May 28, 2004 line item veto message regarding Senate Bill 1406.",
            date="June 21, 2006",
        ),
    ]
    signed = _letter(
        "Today I signed into Law H.B. 2002, FY 1992 General Appropriation, with the exception of",
        "selected lines which I line-item vetoed.",
        date="March 28, 1992",
    )
    got = [V.describe(x) for x in [*whole, signed]]
    assert [(g["bills"], g["line_item"]) for g in got] == [
        (["HB2055"], True),
        (["SB56"], True),
        (["HB2875"], True),
        (["HB2002"], True),
    ]  # as the letters read; the session's acts decide
    s = _session(tmp_path, 1979, "34th-legislature-1st-regular-session", {})
    (s / "session-laws").mkdir()
    monkeypatch.setattr(V, "block_pages", lambda vol: [])
    monkeypatch.setattr(V, "letters", lambda lines: [[("p1", str(i))] for i in range(len(got))])
    monkeypatch.setattr(V, "describe", lambda letter: dict(got[int(letter[0][1])]))
    monkeypatch.setattr(
        V, "session_facts", lambda d: {"known": set(), "acts": {"HB2002", "HB2001"}, "vetoed": set(), "covered": set()}
    )
    assert [(f["bills"], f["line_item"]) for f in V.session_vetoes(s)[0]] == [
        (["HB2055"], False),
        (["SB56"], False),
        (["HB2875"], False),
        (["HB2002"], True),
    ]


def test_a_letters_date_is_its_letterheads_with_an_ordinal():
    """Laws 1941: "March 27th, 1941" over the letter, and the vetoed bill printed after it dated "January 1, 1936"."""
    from azlex_tools.governor import vetoes as V

    letter = [
        ("p0448", l)
        for l in [
            "EXECUTIVE OFFICE",
            "STATE HOUSE",
            "PHOENIX, ARIZONA",
            "March 27th, 1941",
            "Honorable Harry M. Moore",
            "Secretary of State",
            "My dear Mr. Moore:",
            "I am handing you herewith Substitute House Bill No. 54, which measure I have this day disapproved.",
            "Sincerely,",
            "SIDNEY P. OSBORN,",
            "SUBSTITUTE HOUSE BILL NO. 54",
            "Sec. 1. The rates shall not be increased for the period from January 1, 1936 to December 31, 1941.",
        ]
    ]
    assert V.describe(letter)["date"] == "March 27 1941"
    assert V.sort_date("March 27 1941") == (1941, 2, 27)


def test_the_governor_who_signed_a_letter():
    """Laws 1984 2nd SS (a signature read "~~AMET~~" over the typed "Bruce Babbitt"), 2009 ("/s/Janice K. Brewer",
    the session Napolitano opened), 1948 (the Speaker's letter: "E. L. JAMESON, Speaker of the"), 1984 (a signature
    with no name read: none, not a guess from the date), 2004 ("Yours very wuly, / is’ Janet Napolitano")."""
    from azlex_tools.governor import vetoes as V

    def signs(year, *tail):
        return V.signed_by([("p1", l) for l in ("Dear Secretary Mofford:", "I have today vetoed House Bill 2005.", *tail)], year)

    assert signs(1984, "Sincerely,", "~~AMET~~", "Bruce Babbitt", "1818") == "Bruce Babbitt"
    assert signs(2009, "Sincerely,", "/s/Janice K. Brewer") == "Janice K. Brewer"
    assert signs(1948, "Sincerely,", "/s/ E. L. JAMESON,", "E. L. Jameson,", "Speaker of the") is None
    assert signs(1984, "Sincerely,", "Viele", "1675") is None
    assert signs(2004, "Yours very wuly,", "is’ Janet Napolitano", "1504") == "Janet Napolitano"
    assert signs(1979, "Sincerely,", "/s/ Janet Napolitano") is None  # not in office in 1979


def test_a_letters_signer_and_notes_are_written_and_read_back(tmp_path):
    from azlex_tools.governor import vetoes as V

    s = tmp_path / "2009" / "49th-legislature-1st-regular-session"
    s.mkdir(parents=True)
    letter = {
        "date": "July 1 2009",
        "to": "Dear President Burns",
        "bills": ["SB1001"],
        "line_item": False,
        "signer": "Janice K. Brewer",
        "notes": ["SB1001: the session has an act of this bill (a veto overridden, or a misread number)"],
        "pages": ["session-laws/p0001"],
        "text": "Today I vetoed SB 1001.",
    }
    (s / V.OUT_NAME).write_text(V.render(s, [letter], []))
    [got] = V.load_session(s / V.OUT_NAME)
    assert (got["signer"], got["notes"], got["bills"]) == (letter["signer"], letter["notes"], ["SB1001"])
    # a file written before the signer and notes columns still reads
    old = "## Letters\n\n| date | bills | line item | to | pages | unnamed |\n|---|---|---|---|---|---:|\n"
    old += "| July 1 2009 | SB1001 |  | Dear President Burns | session-laws/p0001 |  |\n"
    (s / V.OUT_NAME).write_text(old)
    [got] = V.load_session(s / V.OUT_NAME)
    assert (got["signer"], got["notes"], got["bills"], got["unnamed"]) == (None, [], ["SB1001"], 0)


def test_misread_bill_words_and_a_speakers_letter():
    """Laws 1995 ("Today I have vetoed 8.B. 1138; elections; recall; signatures"), 1987 ("1 have today vetoed Senate
    Bil] 1310"), 1948 5th SS (the Speaker asks the Secretary of State to convey "bills vetoed by the governor")."""
    from azlex_tools.governor import vetoes as V

    s1995 = V.describe(_letter("Today I have vetoed 8.B. 1138; elections; recall; signatures.", date="April 19, 1995"))
    s1987 = V.describe(_letter("1 have today vetoed Senate Bil] 1310 and, the First Regular Session", date="May 22, 1987"))
    speaker = [
        ("p0078", l)
        for l in [
            "March 25, 1948",
            "Honorable Dan E. Garvey,",
            "- Dear Mr. Garvey.",
            "As requested by the membership of the House, I hereby ask you",
            "to convey to the House, bills vetoed by the governor, Sidney P.",
            "Osborn: House Bills Nos. 11 and 47, of the Fifth Special Session of",
            "the Eighteenth Legislaturé.",
            "Sincerely,",
            "/s/ E. L. JAMESON,",
            "E. L. Jameson,",
            "Speaker of the",
        ]
    ]
    assert (s1995["bills"], s1995["read_s_as_8"], s1987["bills"]) == (["SB1138"], ["SB1138"], ["SB1310"])
    assert V.describe(speaker)["no_veto"]
    # an 8.B. reading stands only where the session's records have the bill vetoed
    facts = {"known": {"SB1138"}, "acts": set(), "vetoed": {"SB1138"}, "covered": set()}
    kept, dropped = dict(s1995), dict(s1995, bills=["SB1139"], read_s_as_8=["SB1139"])
    for d in (kept, dropped):
        V.check_bills(d, facts)
    assert (kept["bills"], dropped["bills"]) == (["SB1138"], [])


def test_a_letters_date_is_its_letterheads_in_words_and_never_a_date_in_its_body():
    """Laws 1948 7th SS (SB 8, pp. 88-90): "October / Twenty-sixth / 1948" over a letter that cites an Act of Congress
    of December 22, 1944 (read as December 22 1948 "printed 1944"); Laws 1949 (HB 59, p. 389): "March / Thirty First _
    ee / 1949" over a bill whose text runs to December 31, 1949; Laws 1957 (SB 209, p. 275): "March twenty-fifth,
    1957"; Laws 2010 (SB 1154, p. 1005): "Mav 11, 2010"; Laws 2007 (SB 1019, vol. 2 p. 719): a letterhead printing
    "DATE"."""
    from azlex_tools.governor import vetoes as V

    def head(*top, body=()):
        return [("p1", l) for l in ("EXECUTIVE OFFICE", "STATE HOUSE", "PHOENIX, ARIZONA", *top, *body, "Sincerely,")]

    sb8 = head(
        "October",
        "Twenty-sixth",
        "1948",
        "Mr. Curtis M. Williams",
        "Acting Secretary of State",
        "My dear Mr. Secretary:",
        body=(
            "Herewith I am sending you Senate Bill No. 8, which I have this day disapproved.",
            "The Flood Control Act of Congress approved December 22, 1944, provides otherwise.",
        ),
    )
    assert V.dated(sb8) == ("October 26 1948", "letterhead")
    hb59 = head(
        "March",
        "Thirty First _ ee",
        "1949 : ”",
        "Honorable Wesley Bolin",
        "My Dear Mr. Bolin:",
        body=("Substitute House Bill No. 59 is hereby disapproved.", "until December 31, 1949"),
    )
    assert V.dated(hb59) == ("March 31 1949", "letterhead")
    assert V.dated(head("March twenty-fifth, 1957", "Dear Mr. Secretary:"))[0] == "March 25 1957"
    assert V.dated(head("Mav 11, 2010", "Dear Secretary Bennett:", body=("June 30, 2010",)))[0] == "May 11 2010"
    sb1019 = head("DATE", "Dear President Bee:", body=("Today I vetoed Senate Bill 1019. On November 1, 2007 ...",))
    d = V.describe(sb1019)
    assert (d["date"], d["notes"]) == (None, ['date: none read, the letterhead prints "DATE" where its date would be'])
    # the old volumes' vetoed bill, printed after its letter, closes on the day it was disapproved
    assert V.dated(head("Dear Mr. Secretary:", body=("Disapproved by the Governor—March 28, 1950.",))) == (
        "March 28 1950",
        "disapproved",
    )


def test_no_day_of_the_calendar_and_a_bill_printed_without_a_letter():
    """Laws 1982 (SB 1369, p. 1308) prints "May 38, 1982": no day, so none is served, and the bill files' copies of the
    letter (dated May 3, 1982) give the day. Laws 1969 (p. 561) prints Senate Bill 39 in full with no letter before
    it: no letter (the bill is a row of its own as printed)."""
    from azlex_tools.governor import vetoes as V

    sb1369 = [
        ("p1308", l)
        for l in (
            "SENATE BILL NO. 1369",
            "OFFICE OF THE GOVERNOR",
            "State House",
            "Phoenix, Arizona 85007",
            "May 38, 1982",
            "Dear Secretary Mofford:",
            "I have today vetoed Senate Bill 1369, and the Second Regular Session of the 35th",
            "Sincerely,",
        )
    ]
    d = V.describe(sb1369)
    assert (d["date"], d["notes"]) == (None, ["date: printed May 38 1982, no day of the calendar"])
    sb39 = [
        ("p0561", l)
        for l in (
            "Senate Bill 39",
            "AN ACT",
            "RELATING TO TAXATION; PROVIDING FOR REFUND OF",
            "Be it enacted by the Legislature of the State of Arizona:",
            "Section 1. DECLARATION OF PURPOSE",
            "Disapproved by the Governor—April 22, 1969.",
        )
    ]
    assert V.describe(sb39)["no_veto"]


def test_a_reviewed_date_replaces_a_printed_day_that_is_none(tmp_path, monkeypatch):
    from azlex_tools.governor import vetoes as V

    s = _session(tmp_path, 1982, "35th-legislature-2nd-regular-session", {})
    (s / "session-laws").mkdir()
    monkeypatch.setattr(V, "block_pages", lambda vol: [])
    monkeypatch.setattr(V, "letters", lambda lines: [[("p1308", "x")]])
    monkeypatch.setattr(
        V,
        "describe",
        lambda letter: {
            "date": None,
            "bills": ["SB1369"],
            "notes": ["date: printed May 38 1982, no day of the calendar"],
            "text": "x" * 300,
        },
    )
    (f,) = V.session_vetoes(s)[0]
    assert f["date"] == "May 3 1982" and f["notes"][0].startswith("date: printed May 38, 1982, no day of the calendar: May 3")


def test_letters_are_cut_at_an_ocr_damaged_letterhead_and_yours_very_truly():
    """Laws 2004 vol. 2 p. 749: the March 4 letter on SB 1077 signed "Yours very truly," and the April 16 letter on SB
    1012 under "Office of the Govemor"; Laws 1987 pp. 1517-18: the May 22 letter on HB 2234 and the May 5 letter on HB
    2357 under "QFFICE OF THE GOVERNOR"."""
    from azlex_tools.governor import vetoes as V

    p2004 = [
        ("p0749", l)
        for l in (
            "Office of the Govemor",
            "March 4, 2004",
            "Dear President Bennett:",
            "Today I vetoed Senate Bill 1077, a bill that mandates the information a physician must give a woman",
            "Yours very truly,",
            "/s/ Janet Napolitano",
            "Office of the Govemor",
            "April 16, 2004",
            "Dear President Bennett:",
            "Today | vetoed Senate Bill 1012, regarding the continuation of the Board of Examiners of Nursing",
            "Yours very truly,",
            "/s/ Janet Napolitano",
        )
    ]
    got = [V.describe(x) for x in V.letters(p2004)]
    assert [(d["date"], d["bills"]) for d in got] == [("March 4 2004", ["SB1077"]), ("April 16 2004", ["SB1012"])]
    p1987 = [
        ("p1517", "OFFICE OF THE GOVERNOR"),
        ("p1517", "May 22, 1987"),
        ("p1517", "Dear Secretary Mofford:"),
        ("p1517", "I have today vetoed House Bill 2234, and the First Regular"),
        ("p1517", "Glaceramy"),
        ("p1517", "Governor \\"),
        ("p1518", "QFFICE OF THE GOVERNOR"),
        ("p1518", "PHOINIX, ARIZONA 85007 -"),
        ("p1518", "May 5, 1987"),
        ("p1518", "Dear Speaker Lane:"),
        ("p1518", "H.B.2357 4s intended to be a major rewrite of the"),
        ("p1518", "Therefore, I am vetoing this bill in the belief that it"),
        ("p1518", "Sincerely,”"),
        ("p1518", "Evan Mecham"),
    ]
    got = [V.describe(x) for x in V.letters(p1987)]
    assert [(d["date"], d["bills"], d["signer"]) for d in got] == [
        ("May 22 1987", ["HB2234"], None),
        ("May 5 1987", ["HB2357"], "Evan Mecham"),
    ]


def test_a_chapter_its_tables_and_its_heading_disagree_on_says_nothing_of_either_bill(tmp_path):
    """Laws 1971: the House journal's index sets "Chapter 130." under HB 335's entry (p. 1257), a bill vetoed May 25,
    1971; the act prints "CHAPTER 130 House Bill 337". Laws 1983: the heading "CHAPTER 153 HOUSE BILL 2298" misreads
    HB 2293 (the table and the journal), and HB 2298 was vetoed. Neither veto is an act's bill."""
    from azlex_tools.governor import vetoes as V

    s = _session(
        tmp_path,
        1971,
        "30th-legislature-1st-regular-session",
        {"journal-bill-chapters.md": "| chapter | bill | readings |\n|---:|---|---|\n| 130 | HB335 | HB335 (house 38768 p1257) |\n"
         "| 131 | HB336 | HB336 (house 38768 p1257) |\n"},
    )  # fmt: skip
    for ch, head in (
        ("130", "CHAPTER 130 House Bill 337"),
        ("131", "CHAPTER 131 House Bill 336"),
        ("132", "CHAPTER 132 House Bill 9"),
    ):
        d = s / "session-laws" / "sections" / f"chapter-{ch}"
        d.mkdir(parents=True)
        (d / "chapter.md").write_text(f"---\npages: [1]\n---\n\n{head}\nAN ACT\nRELATING TO RACING.\n")
    assert V.session_facts(s)["acts"] == {"HB336", "HB9"}


def test_a_volume_with_a_vetoed_bill_and_no_veto_block_reads_the_page_in_front_of_it(tmp_path):
    """1935: no "BILLS VETOED" block, but House Bill 194 is printed as vetoed from p. 558, its letter on p. 557."""
    from azlex_tools.governor import vetoes as v

    (tmp_path / "README.md").write_text('---\nback_matter: ["index 689-734"]\n---\n', encoding="utf-8")
    (tmp_path / "sections" / "hb-194").mkdir(parents=True)
    (tmp_path / "sections" / "hb-194" / "chapter.md").write_text(
        '---\nchapter: "HB-194"\npages: [558]\nvetoed: true\n---\n\n(House Bill No. 194)\n', encoding="utf-8"
    )
    (tmp_path / "pages").mkdir()
    for n in (556, 557, 558):
        (tmp_path / "pages" / f"p{n:04d}.md").write_text("---\n---\n", encoding="utf-8")
    assert [p.name for p in v.block_pages(tmp_path)] == ["p0557.md"]
