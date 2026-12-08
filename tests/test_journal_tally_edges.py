"""Five smaller edge cases of the pre-1997 journal readers a review found (2026-11-23), each from a journal-shaped
line."""

from azlex_tools.journals import journal_tallies as jt
from azlex_tools.journals import journal_votes as J


def test_a_house_tally_that_lost_counts_is_not_put_on_the_senate():
    """A House history line, "Third Reading--passed, 22- -" (1962: the not-voting and noes lost), totals 22: within the
    Senate's 28 seats and nearer them, but no word puts it on the Senate. Unplaced, not the Senate's; a full Senate
    tally a House history prints as its own (1963 HB 73, 27-0-1) is still the Senate's."""
    assert jt.placed("house", 22, 1962) is None
    assert jt.placed("house", 28, 1963) == "senate"
    assert jt.placed("house", 55, 1985) == "house"
    pages = [(725, "INDEX TO HOUSE JOURNAL\nHOUSE BILL 1, by Mr. Barr\nThird Reading--passed, 22- 0- 0 ...... 117")]
    got = jt.history_tallies(pages, 1962, "house")
    assert [(g["bill"], g["chamber"]) for g in got] == [("HB1", None)]


def test_a_date_with_its_year_is_no_tally():
    """ "Passed by House 2-3-63" (the 1963 Senate's history) is the day, not 2 ayes, 3 noes and 63 not voting."""
    assert jt.tallies("Passed by House 2-3-63", 1963) == []
    assert [t[:3] for t in jt.tallies("Third Reading--passed, 44-9-7", 1963)] == [(44, 9, 7)]
    assert [t[:3] for t in jt.tallies("Passed by House, 2-3-63, 60-12-8", 1963)] == [(60, 12, 8)]


def test_excused_from_voting_with_no_count():
    """ "EXCUSED FROM VOTING: Baird" (1991 House, no count printed) is EXCUSED: Baird, not a name "FROM VOTING: Baird"."""
    m = J._TALLY.match(J._tally_words(J._scan_tally("EXCUSED FROM VOTING: Baird")))
    assert m is not None and (m.group(1), m.group(2), m.group(3)) == ("EXCUSED", None, "Baird")


def test_a_two_word_surname_in_columns_is_one_name():
    """The 1947-1956 Senate's columns: "Van Arsdale", "De Concini", "Mac Donald" are one member each."""
    assert J.column_names("Arnold Van Arsdale Simms") == ["Arnold", "Van Arsdale", "Simms"]
    assert J.column_names("De Concini Goff Mac Donald") == ["De Concini", "Goff", "Mac Donald"]


def test_the_closing_line_of_the_vote_s_own_kind_of_measure():
    """After a vote on SB 46, "House Concurrent Resolution No. 3 was returned to the House" comes before "the signing
    in open session of Senate Bill No. 46": the Senate bill's line, not the first closing line."""
    lines = [
        "House Concurrent Resolution No. 3 was returned to the House.",
        "The President announced the signing in open session of Senate Bill No. 46.",
    ]
    assert J.named_after(lines, "SB") == "SB46"
    assert J.named_after(lines) == "HCR3"
