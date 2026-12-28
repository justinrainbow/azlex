"""A session that has not adjourned (2027 until it does): no sine die anywhere, and no window shut on its dates."""

import sqlite3

from azlex_mcp import store
from azlex_tools import index, sessions_data
from azlex_tools.bill_files import facts
from azlex_tools.governor import message_pdf

OPEN = "58th-legislature-1st-regular-session"


def _open() -> sessions_data.Session:
    return sessions_data.load()[OPEN]


def test_a_date_after_the_old_placeholder_is_inside_an_open_session():
    s = _open()
    # 2027-07-15, after the placeholder sine die 2027-06-30 the YAML carried: not outside the session
    assert facts._in_window("2027-07-15", s)
    assert facts._in_window("2027-01-08", s) and not facts._in_window("2026-12-01", s)
    assert 2027 in facts._years(s) and 2028 in facts._years(s)
    msg = message_pdf.Message(node="0", row={}, slug=OPEN, pages=[], text_from="", date="July 15, 2027")
    assert message_pdf.check_date(msg, {OPEN: s}) is None
    msg.date = "December 1, 2026"
    assert message_pdf.check_date(msg, {OPEN: s}) == "dated 2026-12-01, the session met from 2027-01-11, not adjourned"


def test_an_open_session_builds_and_is_served_with_no_sine_die(tmp_path):
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    index.index_acts(con, tmp_path, {OPEN: _open()}, 9999, lambda *a, **k: None)
    row = con.execute("SELECT convened, sine_die, general_effective_date FROM sessions WHERE slug = ?", (OPEN,)).fetchone()
    assert tuple(row) == ("2027-01-11", None, None)
    # a roster of one, for get_legislature to serve the session
    con.execute(
        "INSERT INTO members (session_slug, year, chamber, name, surname_key) VALUES (?, 2027, 'senate', 'Pat Doe', 'doe')",
        (OPEN,),
    )
    got = store.get_legislature(con, OPEN)["result"]["sessions"][0]["session"]
    assert got["sine_die"] is None and got["general_effective_date"] is None and got["sine_die_source"] is None
    assert got["sine_die_note"] == "The session has not adjourned; no sine die or general effective date yet."
    (row,) = store.coverage(con, session=OPEN)["result"]["sessions"]["rows"]
    assert row["sine_die"] is None and row["sine_die_note"] == store.OPEN_SESSION_NOTE
    # an adjourned session carries no note
    con.execute("UPDATE sessions SET sine_die = '2027-06-30' WHERE slug = ?", (OPEN,))
    assert "sine_die_note" not in store.get_legislature(con, OPEN)["result"]["sessions"][0]["session"]
