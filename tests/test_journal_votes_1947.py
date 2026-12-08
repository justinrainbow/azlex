"""The 1947-1956 journals' roll calls, from lines as Tesseract reads them."""

from azlex_tools.journals import journal_votes as jv


def test_names_set_in_columns():
    """The 1955 Senate journal p. 57: three columns, no commas, a county after a name and "The President"; the
    county's ")" lost or misread ("Smith (Graham! Brown", p. 156)."""
    got = jv.column_names("Arnold Goff Simms Bourdon Greer . Smith (Santa Cruz) Brown Haldiman Spikes Simer The President")
    assert got == [
        "Arnold",
        "Goff",
        "Simms",
        "Bourdon",
        "Greer",
        "Smith (Santa Cruz)",
        "Brown",
        "Haldiman",
        "Spikes",
        "Simer",
        "The President",
    ]
    assert jv.column_names("Haldiman Smith (Graham! Brown Hart Smith (Santa Cruz Collins") == [
        "Haldiman", "Smith (Graham)", "Brown", "Hart", "Smith (Santa Cruz)", "Collins",
    ]  # fmt: skip
    # a speck and the running head the list ran over are no names
    assert jv.column_names("Simer Vyne i The President 292 JOURNAL OF THE SENATE") == ["Simer", "Vyne", "The President"]


def test_a_day_s_heading_with_no_year():
    assert jv._bare_day("WEDNESDAY, JANUARY 12", 1955) == "1955-01-12"
    assert jv._bare_day("WEDNESDAY, JANUARY 12", 1962) is None  # 1957 on: the heads print the year
    assert jv._bare_day("Wednesday, January 12, the Senate", 1955) is None


def test_a_tally_s_edges_as_tesseract_reads_them():
    rows: list = [(1, None, None, "~ Nays: Allen, Anderson,"), (1, None, None, "Not Voting: Benson, Farr,"),
            (1, None, None, "Sutherland, Tshudy—a8."), (1, None, None, "Martin (Yavapai), Riley, Wilkinson—a3"),
            (1, None, None, "Wood, Mr. Speaker-=686"), (1, None, None, "Wilson, Willis-?5")]  # fmt: skip
    assert [r[3] for r in jv.tidy_1947(rows)] == [
        "Nays: Allen, Anderson,",
        "Not voting: Benson, Farr,",
        "Sutherland, Tshudy—8.",
        "Martin (Yavapai), Riley, Wilkinson—3.",
        "Wood, Mr. Speaker—686.",
        "Wilson, Willis—5.",
    ]


def test_seats_from_the_roll_calls():
    assert (jv.seats("senate", 1947), jv.seats("house", 1947)) == (19, 58)
    assert (jv.seats("senate", 1951), jv.seats("house", 1952)) == (19, 72)
    assert (jv.seats("senate", 1954), jv.seats("house", 1953)) == (19, 80)
    assert (jv.seats("senate", 1955), jv.seats("house", 1956)) == (28, 80)
    assert jv.seats("house", 1946) is None


def test_a_senate_roll_call_in_columns():
    """1955 Senate p. 57: the counts in the sentence, the names in columns over a blank line."""
    lines = [
        "WEDNESDAY, JANUARY 19",
        "",
        "Mr. Giss moved that the rules be suspended and House Concurrent Resolution No. 2 be advanced to the order",
        "of business, second reading of bills for today. The motion was agreed to on roll call which resulted: Ayes",
        "26, not voting 2, as follows:",
        "",
        "AYES",
        "Arnold Goff Simms",
        "Bourdon Greer Smith (Santa Cruz)",
        "Brown Haldiman Spikes",
        "Collins Lockhart Stanton",
        "Cook Morrow Sullivan",
        "Corbett Orme Thompson",
        "Dove Prochnow Udine",
        "Giss Richardson Vyne",
        "Simer",
        "",
        "The President",
        "NOT VOTING",
        "Hart Smith (Graham)",
        "",
        "By unanimous consent House Concurrent Resolution No. 2 was read the second time by number and title.",
    ]
    rows: list = [(57, "1955-01-19", ("first", "regular"), s) for s in lines[2:]]  # (the day the heading gives, lines())
    votes = jv.parse(jv.tidy_1947(rows), "senate", 1955)
    assert len(votes) == 1
    v = votes[0]
    assert v["measure"] == "HCR2"
    got = {b["kind"]: (b["count"], len(b["names"])) for b in v["tallies"]}
    assert got == {"yes": (26, 26), "not voting": (2, 2)}
    assert not v["checks"]


def test_a_motion_s_roll_call_reads_its_bill_and_outcome_from_its_sentences():
    """1952 Senate p. 570: the conference report on House Bill No. 309 named a paragraph before "Mr. Kimball moved
    the adoption of the report. The motion was lost ..."; 1955 Senate: a motion to suspend the rules and advance a bill
    is no reading of it."""
    v = {"measure": None, "motion": "committee of the whole", "outcome": None, "outcome_basis": None}
    jv.procedural_1947(
        v,
        ["The joint conference committee on House Bill No. 309, general appropriations, reported as follows:"],
        "Mr. Kimball moved the adoption of the report. The motion was lost on roll call, which resulted: Ayes 9, "
        "Noes 9, not voting 1, as follows:",
    )
    assert (v["measure"], v["motion"], v["outcome"], v["outcome_basis"]) == ("HB309", "conference report", "failed", "journal")
    v = {"measure": "HB283", "motion": "third reading", "outcome": "passed", "outcome_basis": "count"}
    jv.procedural_1947(
        v,
        [],
        "Mr. Giss moved that the rules be suspended and House Bill No. 283 be advanced to the order of business, third "
        "reading of bills for today. The motion was agreed to on roll call which resulted: Ayes 28, as follows:",
    )
    assert (v["measure"], v["motion"], v["outcome"]) == ("HB283", "miscellaneous motion", "passed")


def test_a_page_read_by_its_rows_from_the_word_boxes():
    """1954 Senate p. 344: Tesseract's text gives a table a column at a time; its word boxes, read by rows, give
    "AYES" / "Cook Prochnow Spikes" / ... as printed, with a blank line where the space above a line is wide."""
    head = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
    boxes = [
        (300, 100, "AYES"),
        (100, 200, "Cook"), (400, 200, "Prochnow"), (700, 200, "Spikes"),
        (100, 245, "Giss"), (400, 245, "Simer"), (700, 245, "Sullivan"),
        (300, 400, "NOES"),
        (100, 500, "Carpenter"), (400, 500, "Miller"),
    ]  # fmt: skip
    tsv = "\n".join([head] + [f"5\t1\t{i}\t1\t1\t1\t{x}\t{y}\t80\t30\t95\t{t}" for i, (x, y, t) in enumerate(boxes)])
    assert jv.reflow_tsv(tsv).splitlines() == [
        "AYES", "", "Cook Prochnow Spikes", "Giss Simer Sullivan", "", "NOES", "", "Carpenter Miller",
    ]  # fmt: skip


def test_more_tally_edges_of_the_1947_1956_journals():
    rows: list = [(1, None, None, s) for s in [
        "Nay: Gilbert—1.", "berly, Mr. Speaker pro tempore—48.", "JOURNAL OF THE HOUSE [7%] 73",
        "- Bollinger ~*~ Herron Merryweather", ". .", "Nays: Ong—I1.",
    ]]  # fmt: skip
    assert [r[3] for r in jv.tidy_1947(rows)] == [
        "Nays: Gilbert—1.",
        "berly, Mr. Speaker Pro Tempore—48.",
        "Bollinger Herron Merryweather",
        "Nays: Ong—1.",
    ]
    assert jv.column_names("Christensen Kimball Platt, Cowan") == ["Christensen", "Kimball", "Platt", "Cowan"]
