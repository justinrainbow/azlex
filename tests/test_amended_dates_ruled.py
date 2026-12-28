"""Decision (c), ruled 2026-12-12: Laws 1996, ch. 76, secs. 306 and 307 move Laws 1995, ch. 132 and ch. 147 from
January 1, 1997 to October 1, 1997, though ch. 76 itself takes effect only that day. The acts' own sentences, cut."""

import sqlite3
import zlib

from azlex_mcp import store
from azlex_tools import index
from azlex_tools.session_laws import amended_dates, conditions

S95, S96 = "42nd-legislature-1st-regular-session", "42nd-legislature-2nd-regular-session"
SEC12 = "Sec. 12. Delayed effective date\n\nThis act is effective from and after December 31, 1996.\n\nApproved by the Governor April 17, 1995."
SEC23 = (
    "Sec. 23. Conditional enactment\n\nThis act is effective from and after December 31, 1996 but only if Senate Bill"
    " 1364, forty-second legislature, first regular session, relating to transportation, is enacted into law."
)
SEC306 = (
    "Sec. 306. Laws 1995, chapter 132, section 12 is amended to read:\n\nSec. 12. Delayed effective date\n\nThis act is"
    " effective from and after ~~December 34,4996~~ SEPTEMBER 30, 1997."
)
SEC307 = (
    "Sec. 307. Laws 1995, chapter 147, section 23 is amended to read:\n\nSec. 23. Conditional enactment\n\nThis act is"
    " effective from and after Beeember3+,1996 SEPTEMBER 30, 1997 but only if Senate Bill 1364, forty-second"
    " legislature, first regular session, relating to transportation, is enacted into law."
)
SEC312 = "Sec. 312. Delayed effective date\n\nThis act is effective from and after September 30, 1997.\n\nApproved by The Governor April 2, 1996."
NOTE147 = (
    "In force January 1, 1997, the date the act prints: the bill this act waited on, S.B. 1364, became law as Laws 1995,"
    " ch. 132 (approved April 17, 1995)."
)


def _db(slug95: str = S95) -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    con.execute("INSERT INTO sessions (slug, year, general_effective_date) VALUES (?, 1995, '1995-07-13')", (slug95,))
    con.execute("INSERT INTO sessions (slug, year, general_effective_date) VALUES (?, 1996, '1996-07-20')", (S96,))
    acts = [
        (1, slug95, 1995, "132", "SB1364", "1995-04-17", "stated", "1997-01-01", "This act is effective from and after December 31, 1996.", None),
        (2, slug95, 1995, "147", "HB2001", "1995-04-18", "conditional", "1997-01-01", SEC23.split("\n\n")[1], NOTE147),
        (3, S96, 1996, "76", "SB1002", "1996-04-02", "stated", "1997-10-01", "This act is effective from and after September 30, 1997.", None),
    ]  # fmt: skip
    for row in acts:
        con.execute(
            "INSERT INTO acts (id, session_slug, year, kind, path, chapter, bill, signed_date, effective_kind,"
            " effective_date, effective_clause, effective_note) VALUES (?, ?, ?, 'act', ?, ?, ?, ?, ?, ?, ?, ?)",
            (row[0], row[1], row[2], f"a{row[0]}", *row[3:]),
        )
    units = [
        (1, "2", "amendment", None, "Sec. 2. Section 28-101, Arizona Revised Statutes, is added to read:\n\n28-101. Definitions"),
        (1, "12", "effective_date", "Delayed effective date", SEC12),
        (2, "1", "amendment", None, "Sec. 1. Section 28-2001, Arizona Revised Statutes, is added to read:\n\n28-2001. Text"),
        (2, "23", "conditional", "Conditional enactment", SEC23),
        (3, "306", "amendment", None, SEC306),
        (3, "307", "amendment", None, SEC307),
        (3, "312", "effective_date", "Delayed effective date", SEC312),
    ]  # fmt: skip
    for aid, n, k, h, t in units:
        con.execute(
            "INSERT INTO act_units (act_id, number, kind, heading, body_z) VALUES (?, ?, ?, ?, ?)",
            (aid, n, k, h, zlib.compress(t.encode())),
        )
    con.execute(
        "INSERT INTO act_sections (id, act_id, act_section, action, section, target_kind, confidence) VALUES"
        " (10, 1, '2', 'add', '28-101', 'ars', 'high'), (11, 2, '1', 'add', '28-2001', 'ars', 'high')"
    )
    con.execute(
        "INSERT INTO act_sections (id, act_id, act_section, action, target_kind, target_year, target_chapter,"
        " target_section, target_act_id) VALUES (20, 3, '306', 'amend', 'session_law', 1995, '132', '12', 1),"
        " (21, 3, '307', 'amend', 'session_law', 1995, '147', '23', 2)"
    )
    return con


LATE_132 = (
    "Laws 1996, ch. 76, sec. 306 moved this act's day from January 1, 1997 to October 1, 1997. Laws 1996, ch. 76 itself"
    " took effect October 1, 1997, so read literally the move came after the first day had passed. The index serves the"
    " moved day."
)


def test_the_ruled_late_amendments_move_both_acts_to_october_1_1997():
    con = _db()
    stats = amended_dates.apply(con, lambda *_: None)
    d132, n132 = con.execute("SELECT effective_date, effective_note FROM acts WHERE id = 1").fetchone()
    d147, n147 = con.execute("SELECT effective_date, effective_note FROM acts WHERE id = 2").fetchone()
    assert (d132, d147) == ("1997-10-01", "1997-10-01")
    assert n132.split("; ") == ["effective date from sec. 12 of this act (as amended by Laws 1996, ch. 76, sec. 306)", LATE_132]
    assert n147.split("; ") == [
        "In force October 1, 1997, the date the act prints as amended by Laws 1996, ch. 76, sec. 307: the bill this act"
        " waited on, S.B. 1364, became law as Laws 1995, ch. 132 (approved April 17, 1995).",
        LATE_132.replace("sec. 306", "sec. 307"),
    ]
    assert len(stats["late_ruled"]) == 2 and not stats["held"]
    # the rows take the act's day: none has a day of its own
    assert con.execute("SELECT eff_date FROM act_sections WHERE id IN (10, 11)").fetchall() == [(None,), (None,)]


def test_the_same_late_amendment_elsewhere_stays_held():
    con = _db(slug95="41st-legislature-2nd-regular-session")
    stats = amended_dates.apply(con, lambda *_: None)
    assert con.execute("SELECT effective_date FROM acts WHERE id = 1").fetchone() == ("1997-01-01",)
    assert any("after the date it moves" in h for h in stats["held"])


def test_the_note_is_served_as_a_caveat_on_the_act_and_the_history(tmp_path):
    con = _db()
    amended_dates.apply(con, lambda *_: None)
    path = tmp_path / "i.sqlite"
    con.commit()
    con.execute("VACUUM INTO ?", (str(path),))
    db = store.open_db(path)
    h = store.get_section_history(db, "28-101")
    late = [c for c in h["caveats"] if c["code"] == "amended_late"]
    assert [c["text"] for c in late] == [LATE_132]
    assert late[0]["act"] == {"year": 1995, "chapter": "132", "session_slug": S95}  # a special session's act is named by it
    assert [e["effective"] for e in h["result"]["events"]] == ["1997-10-01"]
    assert [
        c["text"] for c in store._amended_late(con.execute("SELECT effective_note FROM acts WHERE id = 2").fetchone()[0])
    ] == [LATE_132.replace("sec. 306", "sec. 307")]


def test_the_conditional_act_serves_its_clause_as_amended_and_its_rows_name_the_amending_section(tmp_path):
    # ch. 147's clause and its met condition are served as sec. 307 amends them, as ch. 132's clause is (a blind read
    # found ch. 147's rows quoting sec. 23 as enacted beside the moved day)
    con = _db()
    con.executescript(conditions.SCHEMA)
    con.execute(
        "INSERT INTO act_conditions (act_id, sections, except_sections, measure_id, passed, clause, basis, in_force,"
        " in_force_note, condition_act_id) VALUES (2, NULL, '[]', NULL, 1, ?, 'S.B. 1364 is Laws 1995, ch. 132 in the"
        " index, by its printed bill number', '1997-01-01', 'the date the act prints', 1)",
        (SEC23.split("\n\n")[1],),
    )
    amended_dates.apply(con, lambda *_: None)
    clause147, clause132 = (r[0] for r in con.execute("SELECT effective_clause FROM acts WHERE id IN (2, 1) ORDER BY id DESC"))
    assert clause147 == (
        "This act is effective from and after SEPTEMBER 30, 1997 but only if Senate Bill 1364, forty-second legislature,"
        " first regular session, relating to transportation, is enacted into law."
    )  # the struck day the print leaves unmarked and garbled ("Beeember3+,1996") is dropped
    assert "SEPTEMBER 30, 1997" in clause132
    assert con.execute("SELECT in_force, in_force_note FROM act_conditions WHERE act_id = 2").fetchone() == (
        "1997-10-01",
        "the date the act prints as amended by Laws 1996, ch. 76, sec. 307",
    )
    path = tmp_path / "i.sqlite"
    con.commit()
    con.execute("VACUUM INTO ?", (str(path),))
    (e,) = store.get_section_history(store.open_db(path), "28-2001")["result"]["events"]
    assert e["effective"] == "1997-10-01"
    assert e["effective_source"] == (
        "the act's own effective-date clause as amended by Laws 1996, ch. 76, sec. 307, whose condition was met"
    )
    assert "SEPTEMBER 30, 1997" in e["clause"]
