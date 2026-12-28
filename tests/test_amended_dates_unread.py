"""Two cases of a session law's dating provision amended by a later act (amended_dates):

- the amendment cannot be read in full: the rows it would change keep their date, marked uncertain with one note
  naming the amending act (Laws 1995, ch. 197, sec. 8, amended by Laws 1995, 4th S.S., ch. 4, sec. 2);
- an act dated by the day its clause prints, its condition on another bill met, whose clause a later act amended
  before that day: the act takes the day the clause prints as amended (Laws 1998, ch. 270, sec. 31, amended by Laws
  1999, ch. 316, sec. 10). The acts' own words, cut."""

import sqlite3
import zlib

from azlex_mcp import store
from azlex_tools import index
from azlex_tools.session_laws import amended_dates
from tests.test_amended_dates import _db, _row

# the amendment drops 8-134 from the provision and names a section the act does not add: the row is left undated
LOSES = (
    "Sec. 12. Laws 1991, chapter 271, section 6, is amended to read:\n\nSec. 6. Delayed effective date\n\nSection"
    " ~~8-134~~ ++8-139++, as added by this act, is effective from and after ~~December~~ ++March++ 31, 1992 ++1993.++"
)
NOTE = (
    "Laws 1992, ch. 317, sec. 12 amended the section that dates this change (Laws 1991, ch. 271, sec. 6), but the"
    " amendment could not be read in full: it leaves another change of the act with no date that can be read. The date"
    " shown is the one that section gave before the amendment, and may not be the date this change took effect."
)


def test_an_amendment_that_cannot_be_read_in_full_marks_the_row_uncertain_with_one_note():
    con = _db(LOSES)
    stats = amended_dates.apply(con, lambda *_: None)
    kind, date, basis = _row(con)
    assert (kind, date) == ("stated", "1993-01-01")  # the date as enacted is kept
    assert basis == NOTE
    assert con.execute("SELECT eff_uncertain FROM act_sections WHERE id = 10").fetchone()[0] == 1
    assert stats["unread"] == 1 and stats["unread_provisions"] == 1
    amended_dates.apply(con, lambda *_: None)  # a second pass adds no second note
    assert _row(con)[2] == NOTE


def test_the_unread_note_is_served_as_an_effective_uncertain_caveat():
    events = [{"year": 1991, "chapter": "271", "act_section": "3", "basis": f"as added by this act; {NOTE}"}]
    (c,) = store._unread_amendments(events)
    assert c["code"] == "effective_uncertain" and c["text"] == NOTE
    assert c["act"] == {"year": 1991, "chapter": "271", "act_section": "3"}


def test_a_garbled_amendment_quotes_the_remnant():
    garbled = (
        "Sec. 12. Laws 1991, chapter 271, section 6, is amended to read:\n\nSec. 6. Delayed effective date\n\nSection"
        " 8-134, as added by this act, is effective from and after March 31, 1993. 1994 and after."
    )
    con = _db(garbled)
    amended_dates.apply(con, lambda *_: None)
    basis = _row(con)[2]
    assert 'could not be read in full: the scanned text of it is garbled ("March 31, 1993. 1994")' in basis


S98, S99 = "43rd-legislature-2nd-regular-session", "44th-legislature-1st-regular-session"
SEC31 = "Sec. 31. Effective date\n\nThis act is effective from and after June 30, 1999."
SEC32 = (
    "Sec. 32. Conditional enactment\n\nThis act does not become effective unless House Bill 2145, forty-third"
    " legislature, second regular session, relating to a state fingerprint fee, is enacted into law."
)
SEC10 = (
    "Sec. 10. Laws 1998, chapter 270, section 31 is amended to read:\n\nSec. 31. Effective date\n\nThis act is effective"
    " from and after ~~June~~ 39 AUGUST 16, 1999."
)
NOTE270 = (
    "In force July 1, 1999, the date the act prints: the bill this act waited on, H.B. 2145, became law as Laws 1998,"
    " ch. 75 (approved May 7, 1998)."
)


def _conditional_db() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute("INSERT INTO sessions (slug, year, general_effective_date) VALUES (?, 1998, '1998-08-21')", (S98,))
    con.execute("INSERT INTO sessions (slug, year, general_effective_date) VALUES (?, 1999, '1999-08-06')", (S99,))
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, path, chapter, signed_date, effective_kind, effective_date,"
        " effective_clause, effective_note) VALUES (1, ?, 1998, 'chapter', 'a1', '270', '1998-05-29', 'conditional',"
        " '1999-07-01', ?, ?)",
        (S98, SEC32.split("\n\n")[1], NOTE270),
    )
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, path, chapter, signed_date, effective_kind, effective_date)"
        " VALUES (2, ?, 1999, 'chapter', 'a2', '316', '1999-05-19', 'emergency', '1999-05-19')",
        (S99,),
    )
    units = [
        (1, "2", "amendment", None, "Sec. 2. Section 15-512, Arizona Revised Statutes, is amended to read:\n\n15-512. Text"),
        (1, "31", "effective_date", "Effective date", SEC31),
        (1, "32", "conditional", "Conditional enactment", SEC32),
        (2, "10", "amendment", None, SEC10),
    ]
    for aid, n, k, h, t in units:
        con.execute(
            "INSERT INTO act_units (act_id, number, kind, heading, body_z) VALUES (?, ?, ?, ?, ?)",
            (aid, n, k, h, zlib.compress(t.encode())),
        )
    con.execute(
        "INSERT INTO act_sections (id, act_id, act_section, action, section, target_kind) VALUES (10, 1, '2', 'amend',"
        " '15-512', 'ars')"
    )
    con.execute(
        "INSERT INTO act_sections (id, act_id, act_section, action, target_kind, target_year, target_chapter,"
        " target_section, target_act_id) VALUES (20, 2, '10', 'amend', 'session_law', 1998, '270', '31', 1)"
    )
    return con


def test_a_conditional_acts_printed_day_moves_with_an_amendment_in_time():
    con = _conditional_db()
    stats = amended_dates.apply(con, lambda *_: None)
    date, note = con.execute("SELECT effective_date, effective_note FROM acts WHERE id = 1").fetchone()
    assert date == "1999-08-17"
    assert note.startswith("In force August 17, 1999, the date the act prints as amended by Laws 1999, ch. 316, sec. 10:")
    assert "late" not in note  # in time: no note that it came late
    assert stats["printed_day_moved"] == ["Laws 1998, ch. 270, sec. 31: 1999-08-17 (a condition met, the printed day moved)"]


def test_a_conditional_act_held_at_another_day_is_not_moved():
    con = _conditional_db()
    con.execute("UPDATE acts SET effective_date = '1999-09-01' WHERE id = 1")  # not the day the clause prints
    amended_dates.apply(con, lambda *_: None)
    assert con.execute("SELECT effective_date FROM acts WHERE id = 1").fetchone()[0] == "1999-09-01"
