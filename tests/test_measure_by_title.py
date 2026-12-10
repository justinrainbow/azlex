"""A measure the volume prints without its number is found by its title (1972 Proposition 200, the 1973 volume)."""

import sqlite3

from azlex_mcp import store

TITLE = (
    "RELATING TO TAXATION; PROVIDING FOR PREEMPTION BY THE STATE OF INCOME AND LUXURY TAXATION; ESTABLISHING AN URBAN"
    " REVENUE SHARING FUND"
)


def _con():
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE act_sections (act_id INTEGER, action TEXT)")
    # the proclamation quotes the title (its sections read as mentions); the text adds and amends sections
    con.executemany("INSERT INTO act_sections VALUES (?, ?)", [(1, "mention"), (1, "mention"), (2, "add"), (2, "amend")])
    return con


def _unnumbered(*acts):
    return {"31r1": [(a, store._title_words(a["title_text"])) for a in acts]}


def test_the_text_not_the_proclamation_that_quotes_its_title():
    proclamation = {"id": 1, "chapter": "MEASURE-1", "title_text": TITLE}
    text = {"id": 2, "chapter": "MEASURE-2", "title_text": TITLE}
    got = store._measure_by_title(
        _con(), _unnumbered(proclamation, text), "31r1", "Preemption by the state of income and luxury taxation"
    )
    assert got is text


def test_no_link_on_a_short_description_or_a_word_the_title_lacks():
    text = {"id": 2, "chapter": "MEASURE-2", "title_text": TITLE}
    assert store._measure_by_title(_con(), _unnumbered(text), "31r1", "Taxation") is None
    assert store._measure_by_title(_con(), _unnumbered(text), "31r1", "Preemption of property taxation by counties") is None


def test_an_act_two_measures_would_take_is_neithers():
    text = {"id": 2, "chapter": "MEASURE-2", "title_text": TITLE}
    rows = [
        {"session_slug": "31r1", "number": 200, "description": "Preemption by the state of income and luxury taxation"},
        {"session_slug": "31r1", "number": 201, "description": "Preemption of income and luxury taxation by the state"},
    ]
    assert store._texts_by_title(_con(), rows, {}, _unnumbered(text)) == {}
    assert store._texts_by_title(_con(), rows[:1], {}, _unnumbered(text)) == {id(rows[0]): text}
    # a measure the volume prints as PROP-N keeps it, and takes no unnumbered act
    assert store._texts_by_title(_con(), rows[:1], {("31r1", "PROP-200"): {"id": 9}}, _unnumbered(text)) == {}
