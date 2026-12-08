"""A statewide holder the officials lists print one letter from the canvass's winner takes the canvass's spelling."""

from azlex_mcp import store


def test_one_letter_apart_ignores_case_and_accents():
    assert store._one_letter_apart("Jeff DeWitt", "Jeff DeWit")
    assert store._one_letter_apart("JEFF DeWITT", "Jeff Dewitt") is False  # the same, case aside
    assert store._one_letter_apart("Lea Márquez Peterson", "Lea Marquez Peterson") is False
    assert store._one_letter_apart("Mark Brnovich", "Mark Brnovic")
    assert store._one_letter_apart("Doug Ducey", "Doug Dacey")
    assert store._one_letter_apart("Kris Mayes", "Katie Hobbs") is False


def test_the_winner_of_an_election_that_seated_the_holder_spells_the_name():
    h = {"name": "Jeff DeWitt", "first_year": 2015, "last_year": 2018, "variants": ["JEFF DeWIT"]}
    store._canvass_spelling(h, [(2010, "Doug Ducey"), (2014, "Jeff DeWit"), (2018, "Kimberly Yee")])
    assert h["name"] == "Jeff DeWit" and h["variants"] == ["JEFF DeWIT", "Jeff DeWitt"]
    assert h["name_from"] == "the canvass of the 2014 general election; the officials lists print Jeff DeWitt"


def test_an_election_outside_the_holders_years_seats_no_one():
    h = {"name": "Jeff DeWitt", "first_year": 2015, "last_year": 2018, "variants": []}
    store._canvass_spelling(h, [(2018, "Jeff DeWit"), (2010, "Jeff DeWit")])  # after the last list, and too early
    assert h["name"] == "Jeff DeWitt" and "name_from" not in h
