"""A section of a chapter or article whose repeal Council's list numbers under another of its sections: get_section
and get_section_history give the unit's repeal for it, as get_scheduled_repeals does (Title 36, Ch. 16, listed under
36-1801, holds 36-1802 to 36-1807; Title 5, Ch. 9, listed under 5-1101, holds 5-1102)."""

import zlib

from azlex_mcp import store
from tests.test_scheduled_repeals import _LAWS_2025_239_8, _db

SOURCE = "As Legislative Council, Statutory Delayed Repeals, 2026 lists it; check the act."


def _texts(con, sec: str) -> list[str]:
    caveats: list = []
    store._scheduled_repeal(con, sec, "2026-12-08", {}, caveats)
    return [c["text"] for c in caveats]


def _with_laws_2025_239(con):
    """Laws 2025 ch. 239 sec. 8 amends Laws 2022 ch. 330 sec. 3: 36-1803 to 36-1807 keep after December 31, 2026, the
    rest of chapter 16 goes after June 30, 2027."""
    con.execute("INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (30, 's25', 2025, 'act', '239', 'p30')")
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, target_kind, target_year, target_session, target_chapter,"
        " target_section) VALUES (30, '8', 'amend', 'session_law', 2022, 'regular', '330', '3')"
    )
    con.execute(
        "INSERT INTO act_units (act_id, number, kind, body_z) VALUES (30, '8', 'section', ?)",
        (zlib.compress(_LAWS_2025_239_8.encode()),),
    )
    return con


def test_a_member_of_a_listed_chapter_gets_the_chapters_repeal():
    con = _with_laws_2025_239(_db())
    assert _texts(con, "36-1802") == [
        "Title 36, Ch. 16, which holds 36-1802, is set to be repealed effective 2027-07-01 by Laws 2022, ch. 330, sec. 3. Laws"
        " 2025, ch. 239, sec. 8 moved it there from 2027-01-01, the date Council's list still gives; check the act."
    ]
    # a later act that states Council's own date confirms it, not "may no longer hold"
    assert _texts(con, "36-1803") == [
        "Title 36, Ch. 16, which holds 36-1803, is set to be repealed effective 2027-01-01 by Laws 2022, ch. 330, sec. 3. Laws"
        " 2025, ch. 239, sec. 8, a later act that changed the session-law section that sets it, states the same date. " + SOURCE
    ]
    # the numbered section is given its row once, not again as a member
    assert len(_texts(con, "36-1801")) == 1


def test_a_conditional_repeal_of_a_chapter_reaches_its_other_sections():
    con = _db()
    con.execute(
        "INSERT INTO section_versions (section, title, chapter, article, heading, compilation_year, path, chars)"
        " VALUES ('5-1102', 5, '9', '1', 'Formation of district', 2026, '2026/5-1102', 10)"
    )
    assert _texts(con, "5-1102") == [
        "Title 5, Ch. 9, which holds 5-1102, is to be repealed on a condition (Conditionally Repealed (no date specified))"
        " by Laws 2010, ch. 117, sec. 18. " + SOURCE
    ]


def test_sections_outside_the_unit_or_placed_in_it_too_long_before_the_list_get_none():
    con = _db()
    # 13-604.01 and 36-2979 are in no listed unit; 36-1899 was in chapter 16 only in 2019, before the list's window
    con.execute(
        "INSERT INTO section_versions (section, title, chapter, article, heading, compilation_year, path, chars)"
        " VALUES ('36-1899', 36, '16', '1', 'Old section', 2019, '2019/36-1899', 10)"
    )
    for sec in ("36-1899", "99-1"):
        assert _texts(con, sec) == [], sec
    for sec in ("13-604.01", "36-2979"):  # their own headings' repeals only (test_printed_only_repeals), no unit's
        assert not any("which holds" in t for t in _texts(con, sec)), sec
