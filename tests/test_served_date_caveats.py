"""How a history serves what the date settlements file and the later acts say about a change's date: a settlement
row's own words as a caveat, no date-moved caveat on a change that never took effect, one sentence for changes that
waited on one failed condition, and Council's citations written out."""

import sqlite3

from azlex_mcp import store

CON = sqlite3.connect(":memory:")
WORDS = 'Laws 1999, ch. 208, sec. 2 (in force 1999-05-12): "Section 41-821 ... is repealed", before this change\'s day.'
NOTE = f"effective date settled by reading the act's words, read by machine, not checked by a person: {WORDS}"


def _event(**kw) -> dict:
    return {"year": 1998, "chapter": "241", "act_section": "16", "action": "amend", "uncertain": 0, **kw}


def test_a_row_that_leaves_the_date_uncertain_is_served_in_its_own_words():
    (c,) = store._settled_dates(CON, [_event(uncertain=1, basis=NOTE)])
    assert c["code"] == "effective_uncertain"
    assert c["text"] == (
        "Laws 1998, ch. 241, sec. 16: the date was read from the act's words, read by machine, not checked by a person: " + WORDS
    )
    assert c["act"] == {"year": 1998, "chapter": "241", "act_section": "16"}


def test_a_row_that_gives_or_notes_the_day_is_a_date_settled_caveat():
    (c,) = store._settled_dates(CON, [_event(basis=f"as amended by section 1 of this act; {NOTE}")])
    assert c["code"] == "date_settled" and c["text"].endswith(WORDS)


def test_the_words_end_where_the_builds_next_note_begins():
    (c,) = store._settled_dates(CON, [_event(basis=f"{NOTE}; effective date from sec. 12 of this act")])
    assert c["text"].endswith(WORDS)


def test_a_change_that_never_took_effect_has_only_its_own_caveat():
    assert store._settled_dates(CON, [_event(basis=NOTE, never_took_effect={"by": "x", "effective": "1999-05-12"})]) == []
    assert store._settled_dates(CON, [_event(basis="effective date from sec. 12 of this act")]) == []


def test_changes_waiting_on_one_failed_condition_are_named_in_one_sentence():
    why = "waited on the voters' approval of Laws 2017, ch. 139, which they rejected (2018 General Proposition 305)"
    failed = [
        {"act_id": i, "year": 2018, "chapter": ch, "act_section": s, "condition_failed": why, "condition_failed_part": True}
        for i, (ch, s) in enumerate([("104", "9"), ("218", "5"), ("338", "26")])
    ]
    assert store._failed_text(CON, failed) == (
        f"Laws 2018, ch. 104, sec. 9; Laws 2018, ch. 218, sec. 5; and Laws 2018, ch. 338, sec. 26 each {why}: those"
        " changes never took effect."
    )
    assert store._failed_text(CON, failed[:1]) == f"Laws 2018, ch. 104, sec. 9, {why}: that change never took effect."


def test_councils_citations_are_written_out():
    assert store._laws_citation("L19, Ch. 1, sec. 8") == "Laws 2019, ch. 1, sec. 8"
    assert store._laws_citation("L18, 1SS, Ch. 1, sec. 7, as amended by L21, Ch. 405, sec. 3") == (
        "Laws 2018, 1st S.S., ch. 1, sec. 7, as amended by Laws 2021, ch. 405, sec. 3"
    )
    assert store._laws_citation("L98, Ch. 2, sec. 4") == "Laws 1998, ch. 2, sec. 4"
    assert store._laws_citation("2024 Prop. 311, sec. 2") == "2024 Prop. 311, sec. 2"


def test_an_act_dating_the_change_by_name_is_not_a_reason_to_doubt_its_day():
    basis = "effective date from sec. 11 of Laws 1995, ch. 1, which dates these sections of this act"
    by = [("Laws 1995, ch. 1", 1995)]
    assert store._dated_by_name(basis, by) == []
    assert store._dated_by_name(basis, [("Laws 1995, ch. 10 (HB2010)", 1995)]) == [("Laws 1995, ch. 10 (HB2010)", 1995)]
    special = "effective date from sec. 14 of Laws 1990, 5th S.S., ch. 1, which dates these sections of this act"
    assert store._dated_by_name(special, [("Laws 1990, 5th S.S., ch. 1 (SB1001)", 1990), ("Laws 1991, ch. 2", 1991)]) == [
        ("Laws 1991, ch. 2", 1991)
    ]
    # the day read from the act's own clause as amended keeps the caveat in this release
    amended = "effective date from sec. 4 of this act (as amended by Laws 1979, ch. 19, sec. 1)"
    assert store._dated_by_name(amended, [("Laws 1979, ch. 19", 1979)]) == [("Laws 1979, ch. 19", 1979)]


def test_the_lead_in_says_who_read_the_date_and_whose_words_follow_once():
    by = "read by machine, not checked by a person (the act's words, as the index holds them)"
    (c,) = store._settled_dates(CON, [_event(basis=f"effective date settled by reading the act's words, {by}: {WORDS}")])
    assert c["text"] == (
        "Laws 1998, ch. 241, sec. 16: the date was read by machine from the act's words and not checked by a person; the"
        " words, as the index holds them: " + WORDS
    )
    repealing = "read by machine, not checked by a person (the repealing act's words, as the index holds them)"
    assert store._settled_lead(repealing).startswith("the date was read by machine from the repealing act's words and")


def test_no_rows_words_end_a_quoted_sentence_with_a_second_period():
    from azlex_tools.session_laws import date_settlements

    assert [r["n"] for r in date_settlements.load() if '.".' in r["words"]] == []
