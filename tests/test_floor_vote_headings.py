"""A floor vote's outcome as the heading over it prints it: the failing a single measure's heading prints decides its
vote over the count, the House's requirement-for-enactment mark is a three-fourths requirement, and a requirement is
never carried to a vote the journal prints as passed (lines from the journals)."""

from azlex_tools.journals import journal_votes as J


def _names(n: int, tag: str) -> str:
    return ", ".join(f"{tag}{chr(65 + i // 26)}{chr(97 + i % 26)}" for i in range(n))


def _rows(day: str, lines: list[str]) -> list[tuple]:
    return [(1, day, None, s) for s in lines]


def test_a_single_bills_heading_that_prints_it_failed_decides_over_the_count():
    # 2022 House HB2050, final reading at 36-22 (p. 461)
    rows = _rows(
        "2022-06-23",
        [
            "FINAL PASSAGE",
            "",
            "The following bill, as amended by the Senate, was read the final time by number and title, failed to",
            "obtain the three-fourths vote on roll call vote and the Clerk was instructed to record the action of",
            "the House.",
            "",
            "House Bill 2050: An Act amending sections 36-2801, 36-2801.01, ARS; relating to marijuana.",
            "",
            "AYES 36: " + _names(36, "A"),
            "",
            "NAYS 22: " + _names(22, "N"),
            "",
            "NOT VOTING 2: Xa, Xb",
        ],
    )
    (v,) = J.parse(rows, "house", 2022)
    assert (v["motion"], v["outcome"], v["outcome_basis"]) == ("final reading", "failed", "journal")


def test_a_senate_heading_failed_to_pass_and_one_with_no_roll_call_in_it():
    # 2010 Senate SB1179 at 22-8 (p. 378); 2007 Senate SB1188 at 17-13, its heading naming no roll call (p. 154)
    rows = _rows(
        "2010-04-28",
        [
            "FINAL READING OF BILLS",
            "",
            "The following bill was read on Final Reading by number and title and failed to pass:",
            "",
            "Senate Bill 1179: An Act amending section 8-245, ARS; relating to county revenues and expenditures.",
            "",
            "AYES 22: " + _names(22, "A"),
            "NOES 8: " + _names(8, "N"),
        ],
    )
    (v,) = J.parse(rows, "senate", 2010)
    assert (v["outcome"], v["outcome_basis"]) == ("failed", "journal")
    rows = _rows(
        "2007-02-21",
        [
            "THIRD READING OF BILLS",
            "The following bill failed to obtain the three-fourths vote required pursuant to article IV, part l,",
            "section l, Constitution of Arizona:",
            "Senate Bill 1188: An Act amending sections 16-940, 16-941, ARS; relating to campaign contributions.",
            "AYES 17: " + _names(17, "A"),
            "NOES 13: " + _names(13, "N"),
        ],
    )
    (v,) = J.parse(rows, "senate", 2007)
    assert (v["outcome"], v["outcome_basis"]) == ("failed", "journal")


def test_a_run_s_heading_decides_a_later_bill_only_where_its_requirement_mark_is_short():
    # 2018 House, pp. 204-205: HB2064 at 41-15 and HB2068 at 34-22, each marked as needing three-fourths; and a run
    # whose second bill has no mark keeps its count
    rows = _rows(
        "2018-02-22",
        [
            "THIRD READING OF BILLS",
            "",
            "The following bills were read the third time by number and title, failed on roll call vote and the",
            "Clerk was instructed to record the action of the House:",
            "",
            "House Bill 2064: An Act amending sections 36-2801 and 36-2806, ARS; relating to medical marijuana.",
            "",
            "AYES 41: " + _names(41, "A"),
            "",
            "NAYS 15: " + _names(15, "N"),
            "",
            "NOT VOTING 4: Xa, Xb, Xc, Xd",
            "(Requirement For Enactment Initiative Referendum of Section )",
            "",
            "House Bill 2068: An Act amending section 36-2811, ARS; relating to medical marijuana.",
            "",
            "AYES 34: " + _names(34, "A"),
            "",
            "NAYS 22: " + _names(22, "N"),
            "",
            "NOT VOTING 4: Xa, Xb, Xc, Xd",
            "(Requirement For Enactment Initiative Referendum of Section )",
            "",
            "House Bill 2070: An Act relating to water.",
            "",
            "AYES 34: " + _names(34, "A"),
            "",
            "NAYS 26: " + _names(26, "N"),
        ],
    )
    first, second, third = J.parse(rows, "house", 2018)
    assert (first["outcome"], second["outcome"]) == ("failed", "failed")
    assert (third["outcome"], third["outcome_basis"]) == ("passed", "count")


def test_only_the_emergencys_failing_is_no_failed_heading():
    # 2015 House SB1271 at 32-24 (p. 383): passed without the emergency
    assert J.heading_result("The following bill failed to receive a two-thirds vote to enact the emergency:") is None
    assert (
        J.heading_result(
            "The following bill was read on Third Reading by number and title and failed to obtain the emergency clause "
            "and failed to obtain the three-fourths vote pursuant to article IV, part 1 section 1"
        )
        == "failed"
    )
    assert (
        J.heading_result(
            "The following measure was read the third time by number and title, PASSED on roll call vote, FAILED to "
            "obtain the required three-fourths vote, pursuant to Article IV, Part 1, Section 1, Constitution of "
            "Arizona, to enact sections 36-2856, 36-2856.01 and 36-2863 of the measure"
        )
        == "passed"
    )
    assert J.heading_result("The following bill failed to receive the number of votes required for enactment") == "failed"
    # 2012 House HB2775 at 39-19 (p. 253) and SB1122 at 41-15 (p. 264): the emergency's and a section's failing
    assert J.heading_result("The following bill failed to receive the two-thirds vote necessary to enact the emergency:") is None
    assert (
        J.heading_result("The following bill failed to receive the three-fourths vote required to enact section I of the bill:")
        is None
    )


def test_a_requirement_is_not_carried_to_a_vote_the_journal_prints_as_passed():
    # 2019 SB1024: the Senate's "(Senate Bill 1024 passed without the emergency and Section 36-2806 failed to obtain
    # the three-fourths vote.)"; the House's heading "passed on roll call vote and signed in open session" at 41-19
    t = lambda k, c: {"kind": k, "count": c, "names": []}
    senate = {
        "measure": "SB1024",
        "chamber": "senate",
        "year": 2019,
        "motion": "third reading",
        "outcome": "passed",
        "outcome_basis": "stated",
        "notes": ["Senate Bill 1024 passed without the emergency and Section 36-2806 failed to obtain the three-fourths vote"],
        "tallies": [t("yes", 17), t("no", 13)],
    }
    house = {
        "measure": "SB1024",
        "chamber": "house",
        "year": 2019,
        "motion": "third reading",
        "outcome": "passed",
        "outcome_basis": "count",
        "notes": [],
        "tallies": [t("yes", 41), t("no", 19)],
        "_printed": "passed",
    }
    J.apply_thresholds([senate, house])
    assert (house["outcome"], house["outcome_basis"], house["notes"]) == ("passed", "count", [])


def test_a_printed_pass_under_its_own_three_fourths_mark_keeps_its_outcome_with_a_caveat():
    # 2025 House SB1299 at 32-24 (p. 629), "(Requirement For Enactment Initiative Referendum)"
    rows = _rows(
        "2025-06-24",
        [
            "THIRD READING OF BILLS",
            "",
            "The following measure was read the third time by number and title, PASSED on roll call vote,",
            "FAILED to obtain the required three-fourths vote, pursuant to Article IV, Part 1, Section 1,",
            "Constitution of Arizona, to enact sections 36-2856, 36-2856.01 and 36-2863 of the measure, and",
            "signed in open session by Speaker Steve B. Montenegro:",
            "",
            "Senate Bill 1299: An Act amending section 36-2856, ARS; relating to the use of smart and safe fund monies.",
            "",
            "AYES 32: " + _names(32, "A"),
            "",
            "NAYS 24: " + _names(24, "N"),
            "",
            "NOT VOTING 4: Xa, Xb, Xc, Xd",
            "",
            "(Requirement For Enactment Initiative Referendum)",
        ],
    )
    votes = J.parse(rows, "house", 2025)
    J.apply_thresholds(votes)
    (v,) = votes
    assert v["outcome"] == "passed"
    assert "the printed count is under the three-fourths a voter-protected measure needs" in v["notes"]


def test_the_requirement_marks():
    def own(note: str) -> float | None:
        got = J.own_requirement({"notes": [note]})
        return got[0] if got else None

    assert own("RFEIR") == 0.75
    assert own("Requirement For Enactment Initiative Referendum") == 0.75
    assert own("Requirement For Enactment Initiative Referendum of Section )") == 0.75
    assert own("Requirement For Enactment Initiative Referendum of Section 1, 2") is None
    assert own("Requirement For Enactment Initiative Referendum of Section 11,12 Failed") is None
    assert own("Without Requirement For Enactment Initiative Referendum of the whole bill") is None
    assert own("Requirement for Enactment") == 2 / 3


def test_a_printed_aye_count_the_names_contradict_where_the_names_fill_the_seats():
    # 2006 Senate HB2863 final reading (p. 517; chapter 344): "AYES 2:l:" over 22 names, the noes and not voting as named
    rows = _rows(
        "2006-06-17",
        [
            "FINAL READING OF BILLS",
            "",
            "The following bills were read on Final Reading by number and title, passed on roll call and",
            "signed in open session:",
            "",
            "House Bill 2863: An Act amending Laws 2005, chapter 286, sections 13, 20; 38, 64, 71, 75,",
            "82 and 102; making appropriations for the different departments of the state.",
            "",
            "AYES 2:l: Ableser, Aboud, Aguirre, Allen, Arzberger, Bee, Blendu, Burns, Cannell,",
            "Flake, Garcia, Gray C, Gray L, Hale, Hellon, rfoppenthal, Leff, Martin, Rios,",
            "Verschoor; Waring, President Bennett",
            "",
            "NOES 2: Gould, Harper",
            "",
            "NOT VOTING 6: Brotherton, Cheuvront, Johnson, Miranda, Soltero, Tibshraeny",
        ],
    )
    (v,) = J.parse(rows, "senate", 2006)
    assert v["outcome"] == "passed" and v["checks"]  # the check on the printed count stays
    assert "22 ayes named; the journal prints 2" in v["notes"]
    assert J.named_ayes(v["notes"]) == 22  # the ayes the index shows beside "passed"
    # the names do not fill the seats: the printed count stands
    rows = [r for r in rows if not r[3].startswith("NOT VOTING")]
    (v,) = J.parse(rows, "senate", 2006)
    assert v["outcome"] == "failed"


def test_named_ayes_reads_both_wordings():
    """2006 Senate HB2863 (floor vote 55677): the index shows the 22 ayes named, not the "2" printed, in either the
    note the floor-votes files hold now or the one the writer gives."""
    assert J.named_ayes(["outcome counted from the names: 22 ayes named, 2 printed"]) == 22
    assert J.named_ayes(["22 ayes named; the journal prints 2"]) == 22
    assert J.named_ayes(["counts add up to 10, not 30"]) is None
    assert J.named_ayes([]) is None
