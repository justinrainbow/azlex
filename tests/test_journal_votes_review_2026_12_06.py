"""Floor votes a human reviewer found wrong against the page (2026-12-06), each from the page's lines as read."""

from azlex_tools.journals import journal_votes as jv

SESSION = ("first", "regular")


def _votes(lines: list[str], chamber: str, year: int, page: int = 1, day: str | None = "1955-02-07") -> list[dict]:
    rows: list = [(page, day, SESSION, s) for s in lines]
    if year < 1957:
        rows = jv.tidy_1947(rows)
    return jv.parse(rows, chamber, year)


def _counts(v: dict) -> dict:
    return {b["kind"]: (b["count"], len(b["names"])) for b in v["tallies"]}


SENATE_1955 = [
    "Arnold Greer Simms",
    "Bourdon Haldiman Smith (Graham)",
    "Brown Hart Smith (Santa Cruz)",
    "Collins Lockhart Spikes",
    "Cook Morrow Stanton",
    "Corbett Orme Sullivan",
    "Dove Prochnow Thompson",
    "Giss Richardson Udine",
    "Goff Simer Vyne",
    "The President",
]


def test_a_summary_ayes_line_is_the_sentence_s_count_not_a_tally():
    """1955 Senate p. 156, HJR 1: "Ayes: 28, as follows:" over the table had been read as a tally named "28, as
    follows", the table as the noes: failed 2-28 for adopted 28-0."""
    lines = [
        "House Joint Resolution No. 1, on the death of Frank T. Pomeroy,",
        "was read the third time in full and adopted on roll call which resulted:",
        "Ayes: 28, as follows:",
        "",
        "AYES",
        *SENATE_1955,
        "",
        "The President announced the signing in open session of House Joint Resolution No. 1.",
    ]
    (v,) = _votes(lines, "senate", 1955, 156)
    assert v["measure"] == "HJR1"
    assert _counts(v) == {"yes": (28, 28)}
    assert v["outcome"] == "passed" and not v["checks"]


def test_a_summary_set_apart_by_the_page_s_end():
    """1959 Senate pp. 450-451, SB 152's motion: "... on roll call which resulted:" / (page) / "Ayes: 26, Not voting
    2, as follows:" had been 3 ayes, 26 noes."""
    rows: list = [
        (450, "1959-03-11", SESSION, "Senator Giss moved that an emergency be declared, the rules be"),
        (
            450,
            "1959-03-11",
            SESSION,
            "suspended and that Senate Bill No. 152 be advanced. The motion was agreed to on roll call which",
        ),
        (450, "1959-03-11", SESSION, "resulted:"),
        (451, "1959-03-11", SESSION, ""),
        (451, "1959-03-11", SESSION, "Ayes: 26, Not voting 2, as follows:"),
        (451, "1959-03-11", SESSION, ""),
        (451, "1959-03-11", SESSION, "Ayes: Arnold, Blansett, Bollinger, Brooke, Brown, Corbett, Gale,"),
        (451, "1959-03-11", SESSION, "Giss, Goff, Greer, Kitchel, Lockhart, Mickelson, Morrow, Murphy,"),
        (451, "1959-03-11", SESSION, "Palmer, Prochnow, Simms, Smith (Graham), Smith (Santa Cruz), Spikes,"),
        (451, "1959-03-11", SESSION, "Sullivan, Thompson, Udine, Wine, President Carpenter."),
        (451, "1959-03-11", SESSION, ""),
        (451, "1959-03-11", SESSION, "Not voting: Orme, Richards."),
        (451, "1959-03-11", SESSION, ""),
    ]
    (v,) = jv.parse(rows, "senate", 1959)
    assert v["measure"] == "SB152"
    assert _counts(v) == {"yes": (26, 26), "not voting": (2, 2)}


def test_a_summary_inside_the_sentence_is_not_split_off_as_a_tally():
    """1968 Senate p. 451, SB 126: "resulted: Ayes 28, Not voting: 2, as follows:" had given a not-voting tally named
    "2" and "as follows"."""
    assert jv.summary_counts("resulted: Ayes 28, Not voting: 2, as follows:") == "resulted: Ayes 28, Not voting 2, as follows:"
    assert jv.summary_counts("Ayes: 24, Noes 2, Not voting 2, as follows:") == "Ayes 24, Noes 2, Not voting 2, as follows:"
    # a tally with its names on the line is no summary
    assert jv.summary_counts("Ayes: Arnold, Blansett, Bollinger") == "Ayes: Arnold, Blansett, Bollinger"


def test_a_running_head_inside_a_list_and_the_count_after_the_names():
    """1955 House p. 405, HB 215: "Wil-" / "son—12," then the next page's head "408 JOURNAL OF THE:-HOUSE" had been
    read as names, 13 not voting."""
    lines = [
        "HOUSE BILL NO. 215, entitled, An Act, relating to schools.",
        "",
        "On roll call House Bill No. 215 passed the House by the following vote:",
        "",
        "Ayes: Abels, Ackerman, Alfaro, Austin, Bagnall, Bailey, Berry, Biles, Bloomquist, Brayton, Brown, Campbell,",
        "Carreon, Carroll, Cook, Dalton, Dover, Ellis, Farr, Franklin, Fridena, Grimes, Harkness, Haugh, Holsclaw,",
        "Hostetter, Hunt, Hutcheson, Kartus, Kennedy, Klauer, Larson, Lindner, Lines, McRae, Marion, Martin, Matson,",
        "Minor, Mitchell, Myers, O'Reilly, Petrie, Phillips, Porter, Pugh, Raftery, Rhodes, Rogers, Rosenbaum,",
        "Rutherford, Schaffer, Schellenberg, Scudder, Sims, Smith, Steward, Thode, Tidwell, Wessler, White, Willis,",
        "Wine, Wood, Ackley, Ames, Bell, Mr. Speaker—68.",
        "",
        "Not voting: Andersen (Maricopa), Babbitt, Burton, Carr, Ells-",
        "worth (Maricopa), Lee, Lentz, Lowry, Retzloff, Stump, Warner, Wil-",
        "son—12,",
        "408 JOURNAL OF THE:-HOUSE",
        "",
        "Signed in open session by the Speaker, the clerk was instructed to record the action of the House.",
    ]
    (v,) = _votes(lines, "house", 1955, 405, "1955-03-07")
    nv = next(b for b in v["tallies"] if b["kind"] == "not voting")
    assert nv["count"] == 12 and nv["names"][-1] == "Wilson" and len(nv["names"]) == 12


def test_heads_and_misread_counts_are_no_names():
    for head in ("408 JOURNAL OF THE:-HOUSE", "Lhd JOURNAL OF THE HOUSE", "184 HOUSE JOURNAL—SPECIAL SESSION",
                 "THURSDAY", "154 Thursday", "MAY 9", "April 16", "THURSDAY, MAY §, 1977"):  # fmt: skip
        assert jv.head_in_list(head), head
    for line in ("Moore, Myers, Phillips", "May", "Smith (Graham)", "Thode, Tidwell, Wessler, White,"):
        assert not jv.head_in_list(line), line
    # the count after the names as the OCR misreads it (1947-1964 House): the names keep no count
    assert jv.names("Warner, Wilson—12, Timmerman—1I1") == ["Warner", "Wilson", "Timmerman"]
    assert jv.loose_total("Pugh—b5") == 5 and jv.loose_total("Wood—1T7") == 17 and jv.loose_total("Speaker Cook—5b4") == 54
    assert jv.loose_total("Dunn, P.- (18),") is None  # a district after an initial


def test_a_tally_word_with_a_letter_lost():
    """1951 House p. 233, HB 63: "ays: Burch—1." (the N lost) is the nays, and the absent and excused after it stay the
    vote's; 1955 House p. 105: "Nayes:"."""
    lines = [
        "On roll call House Bill No. 63 passed the House by the following",
        "vote:",
        "",
        "Ayes: Ackerman, Adams, Allen, Mr. Speaker—4.",
        "ays: Burch—1.",
        "Absent: Byrnes, Frick, Paul—3.",
        "",
        "Excused: Bisjak, Hodge—2.",
        "",
        "Signed in open session by the Speaker, the clerk was instructed",
    ]
    (v,) = _votes(lines, "house", 1951, 233, "1951-02-09")
    assert _counts(v) == {"yes": (4, 4), "no": (1, 1), "absent": (3, 3), "excused": (2, 2)}
    assert jv._scan_tally("Nayes: Andersen, Anderson") == "NAYS: Andersen, Anderson"


def test_a_misread_count_the_seats_settle():
    """1951 House HB 272 (72 seats): "Excused: Cole, Estes, Franklin, Kutch Schaffer—35" with 39 ayes, 27 nays, 1
    absent: 5 excused. 1947 Senate SB 11 (19 seats): "Ayes 10, Noes 17, not voting 2" with seven noes named: 7. 1990
    House: "NOT VOTING 8" with three named and 57 ayes: 3."""
    block = [
        {"kind": "yes", "count": 39, "names": ["x"] * 39},
        {"kind": "no", "count": 27, "names": ["x"] * 27},
        {"kind": "absent", "count": 1, "names": ["x"]},
        {"kind": "excused", "count": 35, "names": ["Cole", "Estes", "Franklin", "Kutch Schaffer"]},
    ]
    notes = jv.seat_filled_counts(block, 72)
    assert block[3]["count"] == 5
    assert notes == ["the excused printed 35 misread: 5 fill the 72 seats with the other counts (4 named)"]
    block = [
        {"kind": "yes", "count": 10, "names": ["x"] * 10},
        {"kind": "no", "count": 17, "names": ["x"] * 7},
        {"kind": "not voting", "count": 2, "names": ["Head", "Henning"]},
    ]
    jv.seat_filled_counts(block, 19)
    assert block[1]["count"] == 7
    block = [{"kind": "yes", "count": 57, "names": ["x"] * 57}, {"kind": "not voting", "count": 8, "names": ["a", "b", "c"]}]
    jv.seat_filled_counts(block, 60)
    assert block[1]["count"] == 3
    # two tallies off: nothing changes
    block = [{"kind": "yes", "count": 50, "names": ["x"] * 52}, {"kind": "not voting", "count": 8, "names": ["a", "b", "c"]}]
    assert jv.seat_filled_counts(block, 60) == [] and block[1]["count"] == 8
    # 1947 Senate p. 470: two names on a row of their own are two
    assert jv.column_names("Head Henning") == ["Head", "Henning"]


def test_the_journal_index_is_no_roll_call():
    """1973 House p. 2030: an index entry "4-28 Third Reading, passed amended, ..." / "AYES, 2 NAYS ... 1444" had been
    a final reading with one aye."""
    rows: list = [
        (2030, "1973-05-09", SESSION, "2030 INDEX TO HOUSE JOURNAL"),
        (2030, "1973-05-09", SESSION, ""),
        (2030, "1973-05-09", SESSION, "4-28 Third Reading, passed amended, 55 ayes, 4 not voting, 1"),
        (2030, "1973-05-09", SESSION, "VACANCY «vee eee vvveeennenennnnnnaeeaeans 1366, 1367"),
        (2030, "1973-05-09", SESSION, "5-2 Senate concurred in House amendments--Final Passage, 28"),
        (2030, "1973-05-09", SESSION, "AYES, 2 NAYS vee v vee eennonnonananeenooeaanonan 1444"),
        (2030, "1973-05-09", SESSION, "5-4 Governor approved ...........ciieiieanneonaronan 1546"),
    ]
    assert jv.parse(rows, "house", 1973) == []


def test_the_list_of_bills_failed_in_committee_of_the_whole():
    """1975 Senate pp. 830-831 (in the index) and 1985 Senate p. 687 (the supplement): each bill's tally with no day;
    the 1975 list sets "AYES 5:" over "NOES 25:" and then both lists of names."""
    rows: list = [
        (831, "1975-06-13", SESSION, "INDEX TO SENATE JOURNAL 835"),
        (831, "1975-06-13", SESSION, "BILLS FAILED IN COMMITTEE OF THE WHOLE"),
        (831, "1975-06-13", SESSION, "The following bills FAILED TO PASS on roll call in Committee of the"),
        (831, "1975-06-13", SESSION, "Whole:"),
        (831, "1975-06-13", SESSION, ""),
        (831, "1975-06-13", SESSION, "Senate Bill 1094, increasing pharmacy, other permit fees"),
        (831, "1975-06-13", SESSION, "AYES 5:"),
        (831, "1975-06-13", SESSION, "NOES 25:"),
        (831, "1975-06-13", SESSION, "Dye, Morrison, Pena, Walsh, Weeks"),
        (831, "1975-06-13", SESSION, "Corbet, Davidson, Davis, Farr, Felix, Gabaldon,"),
        (831, "1975-06-13", SESSION, "Gutierrez, Hardt, Hubbard, Hungerford, Koory, Mack,"),
        (831, "1975-06-13", SESSION, "McCune, Moore, Osborn, Pritzlaff, Roeder, Runyan,"),
        (831, "1975-06-13", SESSION, "Sawyer, Stump, Swink, Taylor, Tenney, Turley, Van"),
        (831, "1975-06-13", SESSION, "Arsdell"),
        (831, "1975-06-13", SESSION, "Senate Bill 1206, exempt employment; judgment certificate"),
        (831, "1975-06-13", SESSION, "AYES 4:"),
        (831, "1975-06-13", SESSION, "NOES 25:"),
        (831, "1975-06-13", SESSION, "NGT VOTING 2: Gabaldon, Mack, Pritzlaff, Turley"),
        (831, "1975-06-13", SESSION, "Corbet, Davis, Dye, Farr, Felix, Gutierrez, Hardt,"),
    ]
    v1, v2 = jv.parse(rows, "senate", 1975)
    assert (v1["measure"], v1["date"], v1["motion"], v1["outcome"]) == ("SB1094", None, "committee of the whole", "failed")
    assert _counts(v1) == {"yes": (5, 5), "no": (25, 25)}
    assert v1["tallies"][0]["names"] == ["Dye", "Morrison", "Pena", "Walsh", "Weeks"]
    # names that cannot be assigned are not kept
    assert v2["measure"] == "SB1206" and all(not b["names"] for b in v2["tallies"])
    rows = [
        (687, "1985-05-08", SESSION, "BILLS FAILED IN COMMITTEE OF THE WHOLE 679"),
        (687, "1985-05-08", SESSION, ""),
        (687, "1985-05-08", SESSION, "The following bills FAILED TO PASS on roll call in Committee of the"),
        (687, "1985-05-08", SESSION, "Whole:"),
        (687, "1985-05-08", SESSION, ""),
        (687, "1985-05-08", SESSION, "Senate Concurrent Resolution 1010, judicial districts; large counties;"),
        (687, "1985-05-08", SESSION, "elections"),
        (687, "1985-05-08", SESSION, ""),
        (687, "1985-05-08", SESSION, "AYES 11: Corpstein, Davis, De Long, Gonzales, Hill, Kay,"),
        (687, "1985-05-08", SESSION, "Kunasek, Lunn, Mawhinney, Rios, Stump"),
        (687, "1985-05-08", SESSION, ""),
        (687, "1985-05-08", SESSION, "NOES 19: Alston, Gabaldon, A. Gutierrez (23), J. Gutierrez (11),"),
        (687, "1985-05-08", SESSION, "Hardt, Harelson, Hays, Henderson, Lindeman, Osborn, Pena,"),
        (687, "1985-05-08", SESSION, "Runyan, Sawyer, Steiner, Stephens, Taylor, Usdane, West, President"),
        (687, "1985-05-08", SESSION, "Turley"),
        (687, "1985-05-08", SESSION, ""),
        (687, "1985-05-08", SESSION, "House Bill 2429, moral nuisances"),
        (687, "1985-05-08", SESSION, ""),
        (687, "1985-05-08", SESSION, "AYES 14: Alston, Corpstein, Davis, Harelson, Hays, Kay, Kunasek,"),
        (687, "1985-05-08", SESSION, "Lindeman, Steiner, Stump, Taylor, Usdane, West, President Turley"),
        (687, "1985-05-08", SESSION, ""),
        (687, "1985-05-08", SESSION, "NOES 16: De Long, Gabaldon, Gonzales, A. Gutierrez (23),"),
        (687, "1985-05-08", SESSION, "J. Gutierrez (11), Hardt, Henderson, Hill, Lunn, Mawhinney,"),
        (687, "1985-05-08", SESSION, "Osborn, Pena, Rios, Runyan, Sawyer, Stephens"),
        (687, "1985-05-08", SESSION, ""),
    ]
    a, b = jv.parse(rows, "senate", 1985)
    assert (a["measure"], b["measure"]) == ("SCR1010", "HB2429")
    assert {x["date"] for x in (a, b)} == {None} and {x["outcome"] for x in (a, b)} == {"failed"}
    assert _counts(b) == {"yes": (14, 14), "no": (16, 16)}


def test_without_emergency_is_no_emergency_vote():
    assert jv.without_emergency("Without Emergency") and jv.without_emergency("Senate Bill 1734 passed without the emergency.")
    assert not jv.without_emergency("Emergency") and not jv.without_emergency("Senate Bill 1227 passed with the emergency.")
    lines = [
        "House Bill 2821: An Act relating to schools.",
        "",
        "AYES 31: " + ", ".join(f"M{i}" for i in range(31)),
        "",
        "NAYS 29: " + ", ".join(f"N{i}" for i in range(29)),
        "(Without Emergency)",
        "",
    ]
    rows: list = [(100, "2024-03-01", ("second", "regular"), s) for s in lines]
    (v,) = jv.parse(rows, "house", 2024)
    assert v["emergency"] is False and v["notes"] == ["Without Emergency"]
    rows[-2] = (100, "2024-03-01", ("second", "regular"), "(Emergency)")
    (v,) = jv.parse(rows, "house", 2024)
    assert v["emergency"] is True


def test_a_counted_tally_word_inside_a_list_is_split_off():
    """1973 Senate p. 443, HB 2289: "Camping, Pena, Runyan, Stinson, NOT VOTING 1: Lena" had been five noes; and a
    head's day count inside a list (1979 House p. 341) is no name."""
    row = (443, "1973-04-13", SESSION, "Camping, Pena, Runyan, Stinson, NOT VOTING 1: Lena")
    assert [r[3] for r in jv.split_tally_words([row], counted=True)] == ["Camping, Pena, Runyan, Stinson,", "NOT VOTING 1: Lena"]
    assert len(jv.split_tally_words([row])) == 1  # the journals from 1997 as before
    assert jv.head_in_list("Sixty-sixth-Day") and not jv.head_in_list("Sixty")
