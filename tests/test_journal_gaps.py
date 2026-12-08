"""Gaps a test review found in the pre-1997 journal vote parser (2026-11-22). Each test is marked xfail until its
fix lands; take the mark off when it passes. Tests 2, 3, 6 and 7 each assume a design choice (see the docstrings)."""

import re

from azlex_tools.journals import journal_votes as J

_SENATE_1951 = ["Arnold Goff Simms", "Bourdon Greer Spikes", "Brown Haldiman Stanton", "Collins Lockhart Sullivan",
                "Cook Morrow Thompson", "Corbett Orme Udine", "Simer"]  # fmt: skip


def _names(n, p):
    return ", ".join(f"{p}{chr(97 + i // 26)}{chr(97 + i % 26)}son".title() for i in range(n))


# 1
def test_a_motion_to_suspend_the_rules_after_1956_is_no_reading_of_the_bill():
    """1957 Senate p. 72 (Arizona Memory 45374): the roll call on Mr. Giss's motion to suspend the rules and advance
    SB 21 is the motion's, not SB 21's third reading (the bill's own reading follows with its own roll call)."""
    rows: list = [(72, "1957-01-24", ("first", "regular"), s) for s in [
        "Mr. Giss moved that an emergency be declared, the rules be suspended and that Senate Bill No. 21, standards",
        "for packing head lettuce, which is under the order of business, second reading of bills for today, be advanced",
        "to the order of business, third reading of bills for today. The motion was agreed to on roll call which",
        "resulted: Ayes 26, not voting 2, as follows:", "",
        "Ayes: " + _names(25, "a") + ", The President.", "",
        "Not voting: Arnold, Corbett.", "",
    ]]  # fmt: skip
    (v,) = J.parse(rows, "senate", 1957)
    assert v["measure"] == "SB21"
    assert v["motion"] == "miscellaneous motion"


# 2
def test_a_closing_word_in_the_next_bill_s_title_is_not_this_vote_s_closing_line():
    """1968 Senate: SB 34's vote is followed by SB 35's sentence, whose title names "the governor"; the lines after a
    vote stop at the next measure's own sentence, so SB 35 is not read as SB 34's closing line (1957 Senate p. 511:
    SB 105's final reading went to SB 106 this way)."""
    rows: list = [(113, "1968-02-02", ("second", "regular"), s) for s in [
        "Senate Bill No. 34, by a Majority of the Committee on Judiciary,",
        "entitled: “An Act relating to limitations of actions,” was read in full on",
        "third reading and failed to pass on roll call which resulted: Ayes 12, Noes 16,",
        "Not voting 2, as follows:", "",
        "Ayes: " + _names(12, "a") + ".", "",
        "Noes: " + _names(16, "b") + ".",
        "Not voting: Kret, Huso.", "",
        "Senate Bill No. 35, by Senator Giss, entitled: “An Act relating to the",
        "office of the governor,” was read in full on third reading and passed on roll",
        "call which resulted: Ayes 30, as follows:", "",
        "Ayes: " + _names(30, "c") + ".", "",
    ]]  # fmt: skip
    votes = J.parse(rows, "senate", 1968)
    assert votes[0].get("_named_after") is None
    J.heading_check(votes, {"SB35"})  # SB 34's history head lost to the OCR
    assert [v["measure"] for v in votes] == ["SB34", "SB35"] and votes[0]["notes"] == []


# 3
def test_the_outcome_is_the_roll_call_s_own_motion_s_not_an_earlier_sentence_s():
    """A 1951 Senate paragraph: the amendment adopted by voice, then a motion to suspend the rules lost 8-11 on roll
    call; the roll call's outcome is "lost", not the amendment's "adopted"."""
    rows: list = [(58, "1951-01-20", ("first", "regular"), s) for s in [
        "The amendment was adopted.",
        "Mr. Giss moved that the rules be suspended and House Bill No. 12 be advanced to the order of business, third reading of bills.",
        "The motion was lost on roll call which resulted: Ayes 8, Noes 11, as follows:", "",
        "AYES", "Arnold Goff Simms", "Bourdon Greer Spikes", "Brown Haldiman", "",
        "NOES", "Collins Lockhart Sullivan", "Cook Morrow Thompson", "Corbett Orme Udine", "Simer Stanton", "",
        "By unanimous consent the Senate adjourned.",
    ]]  # fmt: skip
    (v,) = J.parse(J.tidy_1947(rows), "senate", 1951)
    assert (v["motion"], v["outcome"], v["outcome_basis"]) == ("miscellaneous motion", "failed", "journal")


# 4
def test_a_bill_passed_after_a_suspension_in_one_paragraph_is_the_bill_s_reading():
    """1951 Senate: "moved that the rules be suspended and House Bill No. 5 be read the third time. The motion carried.
    House Bill No. 5 was read the third time ... and passed on roll call": the roll call is the bill's third reading."""
    rows: list = [(57, "1951-01-19", ("first", "regular"), s) for s in [
        "Mr. Giss moved that the rules be suspended and House Bill No. 5 be read the third time by number and title.",
        "The motion carried.", "House Bill No. 5 was read the third time by number and title and passed on roll call which",
        "resulted: Ayes 19, as follows:", "", "AYES", *_SENATE_1951[:-1], "Simer The President", "",
        "By unanimous consent the Senate adjourned.",
    ]]  # fmt: skip
    (v,) = J.parse(J.tidy_1947(rows), "senate", 1951)
    assert (v["measure"], v["motion"]) == ("HB5", "third reading")


# 5
def test_a_vacancy_is_not_inferred_from_one_day_s_roll_calls():
    """A day's roll calls one short are a member absent and in no tally (``infer_vacancy_window`` asks two days): the
    1952 House's last day, ten votes of 71, is no seat vacant to the journal's end, and their add-up checks stay."""

    def vote(day, yes):
        v = {"chamber": "house", "year": 1952, "date": day, "notes": [],
             "tallies": [{"kind": "yes", "count": yes, "names": ["m"] * yes}, {"kind": "no", "count": 2, "names": ["n"] * 2}]}  # fmt: skip
        v["checks"] = J.check(v)
        return v

    votes = [vote(f"1952-03-{10 + d}", 70) for d in range(10)] + [vote("1952-03-27", 69) for _ in range(10)]
    assert J.infer_vacancy(votes) is None
    assert votes[-1]["checks"] == ["counts add up to 71, not 72"] and votes[-1]["notes"] == []


# 6
def test_a_motion_s_bill_is_the_one_its_report_was_on_not_a_bill_read_between():
    """1952 Senate p. 570: the conference report on HB 309, then a first reading of SB 40, then "Mr. Kimball moved the
    adoption of the report": the report's bill, not the last one named."""
    v = {"measure": None, "motion": "committee of the whole", "outcome": None, "outcome_basis": None}
    J.procedural_1947(
        v,
        ["The joint conference committee on House Bill No. 309, general appropriations, reported as follows:",
         "Senate Bill No. 40, by Mr. Giss, entitled: An Act relating to roads, was introduced and read the first time."],
        "Mr. Kimball moved the adoption of the report. The motion was lost on roll call, which resulted: Ayes 9, "
        "Noes 9, not voting 1, as follows:",
    )  # fmt: skip
    assert (v["measure"], v["motion"]) == ("HB309", "conference report")


# 7
def test_a_unanimous_tally_alone_moves_no_heading_whose_own_sentence_names_it():
    """1957 Senate p. 511: SB 105's final reading, "Senate Bill No. 105, ... was read in full on final reading and
    passed ... Ayes 28", is not SB 106's because SB 106's history prints 28-0-0 (as most bills' do) and SB 105's tally
    was not read from its history."""
    v = {"measure": "SB105", "notes": [], "_named_after": "SB106",
         "context": "Senate Bill No. 105, by Mr. Corbett and Mr. Ackerman, appropriation to the board of regents ..., was "
                    "read in full on final reading and passed on roll call which resulted: Ayes 28, as follows:",
         "tallies": [{"kind": "yes", "count": 28, "names": []}]}  # fmt: skip
    assert J.heading_check([v], {"SB105", "SB106"}, {"SB106": {(28, 0, 0)}}) == 0
    assert v["measure"] == "SB105"


# 8
def test_the_floor_votes_caveat_states_the_seats_of_every_era_it_covers():
    """The caveat says the votes reach back to 1947 and that a `count` outcome is a majority of the members; 16 of 30
    and 31 of 60 hold from 1967 only (1947-1954: 19 senators and 58-80 representatives; 1955-1966: 28 and 80)."""
    from azlex_mcp import store

    g = store.FLOOR_VOTE_GAPS
    assert "16 of 30 or 31 of 60" not in g or re.search(r"16 of 30 or 31 of\s+60[^)]{0,40}\b1967\b", g)


def test_a_suspension_s_roll_call_read_through_its_sentences():
    """A bare result after the motion ("Motion by Mr. Schaffer, seconded by Mr. Petrie, that the rules be suspended
    ... Lost by the following vote:", 1956 House), and words broken at the line ("The mo- tion was agreed to")."""
    assert J.suspension(
        "Motion by Mr. Schaffer, seconded by Mr. Petrie, that the rules be suspended, an emergency declared, and that "
        "House Bills Nos. 151 through 154, on first reading, be read by number and title. Lost by the following vote:"
    )
    assert J.suspension(
        "Mr. Giss moved that the rules be suspended and the Bill be ad- vanced to the order of business, third reading "
        "of bills for today. The mo- tion was agreed to on roll call which resulted: Ayes 27, as follows:"
    )
