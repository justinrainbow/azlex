"""roster_spelling leaves a side's name a human reviewer set (a "before review" entry in ``disagree``)."""

from azlex_tools.journals import member_changes


def _change(left: str, disagree: list) -> dict:
    return {"left": left, "disagree": disagree, "sources": ["azleg_journals"], "_from": {}, "_said": {}}


def test_a_source_s_other_spelling_still_takes_the_roster_s_surname():
    c = _change("Aaron Liberman", [("left", "Aaron Lieberman", "azleg_journals senate-2021")])
    assert member_changes.roster_spelling(c, "left", "Lieberman, Aaron")["left"] == "Aaron Lieberman"


def test_a_reviewed_name_is_not_replaced_by_a_source_s_roster_spelling():
    # a reviewed "McConnell" where the linked roster row and another source print "MacConnell"
    c = _change(
        "John McConnell",
        [("left", "John McConnel", "before review"), ("left", "John MacConnell", "azleg_journals house-1951")],
    )
    assert member_changes.roster_spelling(c, "left", "MacConnell, John")["left"] == "John McConnell"
    del c["disagree"][0]  # the same change unreviewed takes the roster's spelling
    assert member_changes.roster_spelling(c, "left", "MacConnell, John")["left"] == "John MacConnell"
