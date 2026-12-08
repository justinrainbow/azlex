"""A seat with no committee ID on a page captured after the next legislature convened names no session: left out."""

import sqlite3

from azlex_mcp import store
from azlex_tools.people import committees


def _page(timestamp: str, chamber: str, assignments: list[dict]) -> dict:
    return {
        "chamber": chamber,
        "legislature": 56,
        "session_id": "128",
        "legislator_id": "2300",
        "timestamp": timestamp,
        "name": "Flavio Bravo",
        "session": "Fifty-sixth Legislature - Second Regular Session",
        "assignments": assignments,
    }


def test_a_late_page_s_committees_of_reference_are_left_out():
    """The 2025-04-21 capture of a 2024 senator's House page lists House and Senate committees of reference alike."""
    late = _page("20250421000000", "house", [
        {"committee": "House Regulatory Affairs Committee of Reference", "position": "Member", "committee_id": None},
        {"committee": "Senate Judiciary Committee of Reference", "position": "Member", "committee_id": None},
        {"committee": "Judiciary", "position": "Member", "committee_id": "2611"},
    ])  # fmt: skip
    rows, read = committees.from_member_pages([late], {"56th": {"judiciary"}})["56th-legislature-2nd-regular-session"]
    assert [r["committee"] for r in rows] == ["Judiciary"]
    assert read["late_no_id_dropped"] == 2


def test_a_page_captured_during_the_term_keeps_them():
    during = _page("20241109000000", "senate", [
        {"committee": "Senate Judiciary Committee of Reference", "position": "Member", "committee_id": None},
    ])  # fmt: skip
    rows, read = committees.from_member_pages([during])["56th-legislature-2nd-regular-session"]
    assert [r["committee"] for r in rows] == ["Senate Judiciary Committee of Reference"]
    assert "late_no_id_dropped" not in read


def test_a_first_session_page_captured_in_the_second_session_s_year_drops_them():
    page = {**_page("20241114000000", "senate", [
        {"committee": "Senate Judiciary Committee of Reference", "position": "Member", "committee_id": None},
    ]), "session_id": "127", "session": "Fifty-sixth Legislature - First Regular Session"}  # fmt: skip
    rows, read = committees.from_member_pages([page])["56th-legislature-1st-regular-session"]
    assert rows == [] and read["late_no_id_dropped"] == 1


def test_no_seat_for_a_committee_of_reference_says_why():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute(
        "CREATE TABLE committees (id INTEGER PRIMARY KEY, session_slug TEXT, year INTEGER, chamber TEXT, committee TEXT,"
        " role TEXT, name TEXT, as_of TEXT, source TEXT, source_url TEXT, carried_from TEXT, surname_key TEXT,"
        " member_id INTEGER)"
    )
    con.execute(
        "INSERT INTO committees (session_slug, year, chamber, committee, role, name) VALUES"
        " ('56th-legislature-2nd-regular-session', 2024, 'house', 'Regulatory Affairs', 'chair', 'Laurin Hendrix')"
    )
    got = store.get_committees(con, "56th-legislature-2nd-regular-session", committee="Regulatory Affairs Committee of Reference")
    assert got["result"] is None
    texts = [c["text"] for c in got["caveats"]]
    assert any("without the session they belong to" in t for t in texts)
