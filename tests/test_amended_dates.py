"""Effective dates a later act moves (amended_dates): a session law's dating provision amended by a later act is read
again as amended. Modelled on Laws 1991, ch. 271, sec. 6 ("Section 8-134, as added by this act, is effective from and
after December 31, 1992"), amended by Laws 1992, ch. 317, sec. 12 to "March 31, 1993"; the acts' own words, cut."""

import datetime as dt
import re
import sqlite3
import zlib

import pytest

from azlex_tools import index
from azlex_tools.session_laws import amended_dates

ENACTED = (
    "Sec. 6. Delayed effective date\n\nSection 8-134, as added by this act, is effective from and after December 31, 1992."
    "\n\nApproved by the Governor, June 21, 1991."
)
AMENDING = (
    "Sec. 12. Laws 1991, chapter 271, section 6, is amended to read:\n\nSec. 6. Delayed effective date\n\nSection 8-134, as"
    " added by this act, is effective from and after ~~December~~ ++March++ 31, 1992 ++1993.++"
)


def _db(amending: str = AMENDING, amending_date: str = "1992-09-30", basis: str | None = None) -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute("INSERT INTO sessions (slug, year, general_effective_date) VALUES ('1991-regular', 1991, '1991-09-21')")
    con.execute("INSERT INTO sessions (slug, year, general_effective_date) VALUES ('1992-regular', 1992, ?)", (amending_date,))
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, path, chapter, signed_date, effective_kind, effective_date)"
        " VALUES (1, '1991-regular', 1991, 'chapter', 'a1', '271', '1991-06-21', 'general', '1991-09-21')"
    )
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, path, chapter, signed_date, effective_kind, effective_date)"
        " VALUES (2, '1992-regular', 1992, 'chapter', 'a2', '317', '1992-07-13', 'general', ?)",
        (amending_date,),
    )
    units = [
        (1, "3", "amendment", None, "Sec. 3. Title 8, chapter 1, is amended by adding section 8-134, to read:\n\n8-134. Text"),
        (1, "6", "effective_date", "Delayed effective date", ENACTED),
        (2, "12", "amendment", None, amending),
    ]
    for aid, n, k, h, t in units:
        con.execute(
            "INSERT INTO act_units (act_id, number, kind, heading, body_z) VALUES (?, ?, ?, ?, ?)",
            (aid, n, k, h, zlib.compress(t.encode())),
        )
    con.execute(
        "INSERT INTO act_sections (id, act_id, act_section, action, section, target_kind, eff_kind, eff_date, basis)"
        " VALUES (10, 1, '3', 'add', '8-134', 'ars', 'stated', '1993-01-01', ?)",
        (basis,),
    )
    con.execute(
        "INSERT INTO act_sections (id, act_id, act_section, action, target_kind, target_year, target_chapter,"
        " target_section, target_act_id) VALUES (20, 2, '12', 'amend', 'session_law', 1991, '271', '6', 1)"
    )
    return con


def _row(con: sqlite3.Connection) -> tuple:
    return con.execute("SELECT eff_kind, eff_date, basis FROM act_sections WHERE id = 10").fetchone()


def test_an_amended_delay_moves_the_row_with_a_note():
    con = _db()
    stats = amended_dates.apply(con, lambda *_: None)
    kind, date, basis = _row(con)
    assert (kind, date) == ("stated", "1993-04-01")
    assert basis == "effective date from sec. 6 of this act (as amended by Laws 1992, ch. 317, sec. 12)"
    assert stats["rows"] == 1 and not stats["held"] and not stats["not_applied"]


def test_the_note_is_one_date_note_that_stays_last():
    # the build's date_note_last keeps a note it fullmatches at the end of the basis
    con = _db(basis="as added by this act; effective date from sec. 6 of this act")
    amended_dates.apply(con, lambda *_: None)
    notes = _row(con)[2].split("; ")
    assert notes == ["as added by this act", "effective date from sec. 6 of this act (as amended by Laws 1992, ch. 317, sec. 12)"]
    assert index._DATE_NOTE.fullmatch(notes[-1])


def test_a_chain_names_its_last_amendment():
    p = amended_dates.Provision(1, "20", "Laws 1995, ch. 250, sec. 20")
    for label in ("Laws 1996, ch. 359, sec. 3", "Laws 1999, ch. 211, sec. 4", "Laws 2001, ch. 185, sec. 2"):
        p.links.append(amended_dates.Link(0, "1", label, None, "", None, "applied"))
    p.links.append(amended_dates.Link(0, "1", "Laws 1998, ch. 113, sec. 61", None, "", None, "wording only"))
    # the count is the served history's: every act listed beside the row, a wording-only one too
    p.served = ["Laws 1996, ch. 359", "Laws 1998, ch. 113", "Laws 1999, ch. 211", "Laws 2001, ch. 185"]
    text = amended_dates.note(p)
    assert text == (
        "effective date from sec. 20 of this act (as amended by Laws 2001, ch. 185, sec. 2, the last of 4 amendments)"
    )
    assert index._DATE_NOTE.fullmatch(text)
    assert index._DATE_NOTE.fullmatch(amended_dates.with_note(None, text))


def test_a_computed_date_note_is_replaced():
    basis = "as amended by section 1 of this act; effective date computed from the session's general effective date"
    assert amended_dates.with_note(basis, "N") == "as amended by section 1 of this act; N"


def test_a_reviewed_row_is_not_moved():
    con = _db(basis="reviewed against the page by a human reviewer; review row 1")
    stats = amended_dates.apply(con, lambda *_: None)
    assert _row(con)[:2] == ("stated", "1993-01-01")
    assert stats["rows"] == 0 and stats["held"]


def test_a_row_another_source_dated_is_held():
    con = _db()
    con.execute("UPDATE act_sections SET eff_date = '1993-02-01' WHERE id = 10")
    stats = amended_dates.apply(con, lambda *_: None)
    assert _row(con)[:2] == ("stated", "1993-02-01")
    assert stats["rows"] == 0 and stats["held"]
    assert stats["held_rows"] == [
        "Laws 1991, ch. 271, sec. 6: row 10 (sec. 3 add 8-134): held at stated 1993-02-01 [no basis];"
        " the amendment would give stated 1993-04-01"
    ]


def test_a_postponement_in_force_after_the_date_it_moves_is_held():
    # the amending act in force after January 1, 1993, the date it would postpone: a question for a reviewer
    con = _db(amending_date="1993-03-01")
    stats = amended_dates.apply(con, lambda *_: None)
    assert _row(con)[:2] == ("stated", "1993-01-01")
    assert stats["rows"] == 0
    assert any("after the date it moves" in h for h in stats["held"])


def test_an_amendment_naming_one_not_applied_moves_nothing():
    cites = AMENDING.replace("section 6, is", "section 6, as amended by Laws 1992, chapter 2, section 1, is")
    con = _db(amending=cites)
    stats = amended_dates.apply(con, lambda *_: None)
    assert _row(con)[:2] == ("stated", "1993-01-01")
    assert any("names an amendment not applied" in x for x in stats["not_applied"])


def test_an_amendment_with_no_text_moves_nothing():
    con = _db(amending="Sec. 12. Repeal\n\nSections 1 and 2 are repealed.")
    stats = amended_dates.apply(con, lambda *_: None)
    assert _row(con)[:2] == ("stated", "1993-01-01")
    assert any("no text" in x for x in stats["not_applied"])


@pytest.mark.parametrize(
    "printed, kept",
    [
        ("from and after September 30, 4996 1997.", "from and after September 30, 1997."),  # struck, unmarked
        ("from and after June 30, 1996 1997.", "from and after June 30, 1997."),  # a year followed by a year
        ("from and after 1996 December 31, 1997.", "from and after December 31, 1997."),  # a bare year
        ("from and after Jane-30 December 31, 1997.", "from and after December 31, 1997."),  # a garbled day
        ("from and after ~~June 30~~ ++December 31++, 1997.", "from and after December 31, 1997."),
        ("S.B. 1996 and $2000, effective July 1, 1997.", "S.B. 1996 and $2000, effective July 1, 1997."),
    ],
)
def test_struck_words_the_ocr_left_unmarked_are_dropped(printed, kept):
    text, _ = amended_dates.unstrike(printed, 1990, 2020)
    assert re.sub(r"\s+", " ", text) == kept


def test_the_earlier_act_named_by_citation_is_this_act():
    text = "as added by Laws 2002, chapter 161, section 3 and Laws 2002, chapter 161"
    assert amended_dates.as_this_act(text, 2002, "161") == "as added by section 3 of this act and this act"


def test_the_own_date_of_an_amending_section_is_its_acts():
    con = _db()
    assert amended_dates._own_date(con, 2, "12") == (dt.date(1992, 9, 30), "act", dt.date(1992, 9, 30))


def _add_unit(con: sqlite3.Connection, aid: int, number: str, kind: str, text: str) -> None:
    con.execute(
        "INSERT INTO act_units (act_id, number, kind, heading, body_z) VALUES (?, ?, ?, NULL, ?)",
        (aid, number, kind, zlib.compress(text.encode())),
    )


def test_an_amendment_late_in_force_but_made_retroactive_to_the_date_it_moves_counts():
    # Laws 2004, ch. 323, sec. 17: "Laws 2003, chapter 168, section 19, as amended by this act, applies retroactively
    # to from and after July 1, 2004": in force 2004-08-25, after the date it moves, but retroactive to it
    con = _db(amending_date="1993-03-01")
    _add_unit(con, 2, "13", "retroactivity", "Sec. 13. Retroactivity\n\nLaws 1991, chapter 271, section 6, as amended"
              " by this act, applies retroactively to from and after December 31, 1992.")  # fmt: skip
    stats = amended_dates.apply(con, lambda *_: None)
    kind, date, basis = _row(con)
    assert (kind, date) == ("stated", "1993-04-01")
    assert basis == (
        "effective date from sec. 6 of this act (as amended by Laws 1992, ch. 317, sec. 12, made retroactive to 1993-01-01)"
    )
    assert index._DATE_NOTE.fullmatch(basis)
    assert stats["rows"] == 1 and not stats["held"]


def test_an_amendment_made_retroactive_only_to_a_later_date_is_held():
    con = _db(amending_date="1993-03-01")
    _add_unit(con, 2, "13", "retroactivity", "Sec. 13. Retroactivity\n\nLaws 1991, chapter 271, section 6, as amended"
              " by this act, applies retroactively to from and after January 31, 1993.")  # fmt: skip
    stats = amended_dates.apply(con, lambda *_: None)
    assert _row(con)[:2] == ("stated", "1993-01-01")
    assert any("after the date it moves" in h for h in stats["held"])


def test_an_act_made_retroactive_to_the_earlier_acts_date_counts():
    # Laws 1998, ch. 164, sec. 47: "This act is effective retroactively to the effective date of Laws 1998, third
    # special session, chapter 1"
    con = _db(amending_date="1993-03-01")
    _add_unit(con, 2, "13", "retroactivity", "Sec. 13. Retroactivity\n\nThis act is effective retroactively to the"
              " effective date of Laws 1991, chapter 271.")  # fmt: skip
    assert amended_dates._own_date(con, 2, "12") == (dt.date(1991, 9, 21), "retroactive", dt.date(1993, 3, 1))
    amended_dates.apply(con, lambda *_: None)
    assert _row(con)[:2] == ("stated", "1993-04-01")
    assert _row(con)[2].endswith("made retroactive to 1991-09-21)")


def test_an_amendment_in_force_after_the_general_date_it_displaces_is_held():
    # Laws 1998, 3rd S.S., ch. 1, sec. 85: a later act adds 15-904 to the delayed list; the statute had taken the
    # session's general date, which no words print
    listed = ENACTED.replace("Section 8-134, as added", "Section 8-135, as added")
    adds = (
        AMENDING.replace("Section 8-134, as added", "Sections 8-134 and 8-135, as added")
        .replace("~~December~~ ++March++ 31, 1992 ++1993.++", "December 31, 1992.")
        .replace("is effective", "are effective")
    )
    con = _db(amending=adds)
    con.execute("UPDATE act_units SET body_z = ? WHERE act_id = 1 AND number = '6'", (zlib.compress(listed.encode()),))
    con.execute("UPDATE act_sections SET eff_kind = NULL, eff_date = NULL WHERE id = 10")
    stats = amended_dates.apply(con, lambda *_: None)
    assert _row(con)[:2] == (None, None)
    assert any("after the date it moves (1991-09-21)" in h for h in stats["held"])


def test_a_special_session_act_is_cited_as_the_history_cites_it():
    p = amended_dates.Provision(1, "16", "Laws 2003, ch. 212, sec. 16")
    p.links.append(amended_dates.Link(0, "6", "Laws 2003, 2nd S.S., ch. 7, sec. 6", None, "", None, "applied"))
    p.served = ["Laws 2003, 2nd S.S., ch. 7"]
    text = amended_dates.note(p)
    assert text == "effective date from sec. 16 of this act (as amended by Laws 2003, 2nd S.S., ch. 7, sec. 6)"
    assert index._DATE_NOTE.fullmatch(text)


def test_the_served_list_counts_every_amending_act():
    con = _db()
    assert amended_dates.served_list(con, 1, "6") == ["Laws 1992, ch. 317"]


def test_where_the_last_listed_act_is_not_the_last_applied_the_target_is_held():
    # a later act the history lists amends the provision with no text read: listed, not applied
    con = _db()
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, path, chapter, signed_date, effective_kind, effective_date)"
        " VALUES (3, '1992-regular', 1992, 'act', 'a3', '400', '1992-07-14', 'general', '1992-09-30')"
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, target_kind, target_year, target_session, target_chapter,"
        " target_section) VALUES (3, NULL, 'amend', 'session_law', 1991, 'regular', '271', '6')"
    )
    stats = amended_dates.apply(con, lambda *_: None)
    assert _row(con)[:2] == ("stated", "1993-01-01")
    assert any("not the last the history lists" in h for h in stats["held"])


def test_a_row_holding_a_machine_reading_of_the_date_taken_out_moves_with_a_note():
    # Laws 1985, ch. 313, sec. 18: the scan of the enacted clause is jumbled; two vision models read "June 30, 1987",
    # the date the amendment takes out
    struck = AMENDING.replace("~~December~~ ++March++ 31, 1992 ++1993.++", "December 31, 1992 1993.")  # struck, unmarked
    con = _db(amending=struck, basis="as added by this act; effective date read by deepseek-ocr-2+glm-ocr")
    con.execute(
        "UPDATE act_units SET body_z = ? WHERE act_id = 1 AND number = '6'",
        (zlib.compress(b"Sec. 6. Delayed effective date\n\nSectlon 8-l34 ls eff from and Dec. 1992."),),
    )
    con.execute(
        "UPDATE act_sections SET eff_clause = 'Section 8-134, as added by this act, is effective from and after December 31, 1992.' WHERE id = 10"
    )
    stats = amended_dates.apply(con, lambda *_: None)
    kind, date, basis = _row(con)
    assert (kind, date) == ("stated", "1994-01-01")
    assert basis.endswith(
        "effective date from sec. 6 of this act (as amended by Laws 1992, ch. 317, sec. 12, which takes out the date read"
        " by machines, 1993-01-01)"
    )
    assert not stats["held_rows"]


def test_a_reviewed_reading_of_the_date_taken_out_stays_held():
    con = _db(basis="reviewed against the page by a human reviewer; review row 1")
    con.execute(
        "UPDATE act_units SET body_z = ? WHERE act_id = 1 AND number = '6'",
        (zlib.compress(b"Sec. 6. Delayed effective date\n\nSectlon 8-l34 ls eff from and Dec. 1992."),),
    )
    stats = amended_dates.apply(con, lambda *_: None)
    assert _row(con)[:2] == ("stated", "1993-01-01")
    assert stats["rows"] == 0


def _cross(text: str, start: str = "1991-05-31", own: str = "1990-11-19", reviewed: bool = False) -> sqlite3.Connection:
    # 1990 5th S.S. ch. 1 sec. 7 A dates 1990 ch. 321's sections by its own words
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, path, chapter, effective_kind, effective_date) VALUES"
        " (1, '39th-legislature-2nd-regular-session', 1990, 'act', 'a1', '321', 'stated', ?),"
        " (2, '39th-legislature-5th-special-session', 1990, 'act', 'a2', '1', 'emergency', ?)",
        (start, own),
    )
    con.execute(
        "INSERT INTO act_units (act_id, number, kind, heading, body_z) VALUES (2, '7', 'effective_date', 'Effective date', ?)",
        (zlib.compress(f"Sec. 7. Effective date\n\nA. {text}".encode()),),
    )
    for sid, unit in ((10, "1"), (11, "13")):
        con.execute(
            "INSERT INTO act_sections (id, act_id, act_section, action, section, target_kind, basis)"
            " VALUES (?, 1, ?, 'amend', ?, 'ars', ?)",
            (sid, unit, f"16-1{unit}", f"read; {amended_dates.REVIEWED}" if reviewed else None),
        )
    return con


def test_a_later_act_dating_an_earlier_acts_sections_by_its_own_words_moves_them():
    con = _cross("Laws 1990, chapter 321, sections 1 through 12, 14 and 15 are effective on the effective date of this act.")
    listed = amended_dates.cross_act(con)
    assert con.execute("SELECT id, eff_kind, eff_date, basis FROM act_sections ORDER BY id").fetchall() == [
        (10, "stated", "1990-11-19",
         "effective date from sec. 7 A of Laws 1990, 5th S.S., ch. 1, which dates these sections of this act"),
        (11, None, None, None),
    ]  # fmt: skip
    assert listed[0].startswith("sec. 7 A of Laws 1990, 5th S.S., ch. 1 dates Laws 1990, ch. 321 sec. 1: in force 1990-11-19")


def test_a_later_act_dating_sections_by_name_replaces_the_unread_amendment_note():
    # Laws 1995, ch. 1, sec. 11 dates 1994, 9th S.S., ch. 2, secs. 11 and 12, whose dating section its sec. 10 amends
    # in words not read in full: the named day settles them, and the note and the uncertain mark go
    note = (
        "Laws 1995, ch. 1, sec. 10 amended the section that dates this change (Laws 1994, 9th S.S., ch. 2, sec. 35), but"
        " the amendment could not be read in full: it leaves another change of the act with no date that can be read."
        " The date shown is the one that section gave before the amendment, and may not be the date this change took"
        " effect."
    )
    con = _cross("Laws 1990, chapter 321, sections 1 through 12, 14 and 15 are effective on the effective date of this act.")
    con.execute("UPDATE act_sections SET basis = ?, eff_uncertain = 1 WHERE id = 10", (note,))
    amended_dates.cross_act(con)
    assert con.execute("SELECT eff_date, eff_uncertain, basis FROM act_sections WHERE id = 10").fetchone() == (
        "1990-11-19", 0, "effective date from sec. 7 A of Laws 1990, 5th S.S., ch. 1, which dates these sections of this act",
    )  # fmt: skip


def test_a_later_act_making_an_earlier_acts_section_retroactive_gives_it_applies_from():
    con = _cross("Laws 1990, chapter 321, section 1, is effective retroactively to May 1, 1990.")
    amended_dates.cross_act(con)
    assert con.execute("SELECT eff_kind, eff_date, applies_from FROM act_sections WHERE id = 10").fetchone() == (
        None, None, "1990-05-01",
    )  # fmt: skip


def test_a_condition_a_late_postponement_a_tax_year_or_a_reviewed_row_is_not_moved():
    for text, kw in (
        ("Laws 1990, chapter 321, section 1, is effective from and after June 30, 1991 only if the legislature appropriates monies.", {}),
        ("Laws 1990, chapter 321, section 1, is effective from and after June 30, 1992.", {"start": "1990-09-27", "own": "1990-11-19"}),
        ("Laws 1990, chapter 321, section 1, is effective from and after June 30, 1991 and applies to taxable years beginning from and after December 31, 1990.", {}),
        ("Laws 1990, chapter 321, sections 1 through 12, 14 and 15 are effective on the effective date of this act.", {"reviewed": True}),
    ):  # fmt: skip
        con = _cross(text, str(kw.get("start", "1991-05-31")), str(kw.get("own", "1990-11-19")), bool(kw.get("reviewed")))
        amended_dates.cross_act(con)
        assert con.execute("SELECT eff_date, applies_from FROM act_sections WHERE id = 10").fetchone() == (None, None), text
