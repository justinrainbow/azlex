"""A scheduled repeal whose setting session-law section a later act changed after Legislative Council's list: the
caveat gives Council's date as the list's, not as fact, and quotes the newest compilation's dated heading note
(41-608.04: 2027-01-01 in the list, moved by Laws 2026 ch. 134; the 2026 compilation prints "(Rpld. 1/1/32)")."""

import zlib

from azlex_mcp import store
from tests.test_scheduled_repeals import _LAWS_2025_239_8, _db

SOURCE = "As Legislative Council, Statutory Delayed Repeals, 2026 lists it; check the act."


def _row(con, number: str, date: str, act: str) -> None:
    con.execute(
        "INSERT INTO delayed_repeals (number, kind, citation, et_seq, date, condition, act_citation, subject, edition,"
        " source) VALUES (?, 'repeal', ?, 0, ?, '', ?, '', 2025, 'Legislative Council, Statutory Delayed Repeals, 2026')",
        (number, number, date, act),
    )


def _text(con, sec: str, year: int = 2026, body: str | None = None) -> str:
    title = int(sec.split("-")[0])
    if body is not None:
        con.execute(
            "INSERT INTO section_versions (section, title, compilation_year, path, chars, body_z) VALUES (?, ?, ?, ?, ?, ?)",
            (sec, title, year, f"{year}/{sec}", len(body), zlib.compress(body.encode())),
        )
    caveats: list = []
    store._scheduled_repeal(con, sec, "2026-12-08", {}, caveats)
    (c,) = caveats
    return c["text"]


def _act(con, act_id: int, year: int, chapter: str, act_sec: str, target: tuple, action: str = "amend", body=None):
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (?, ?, ?, 'act', ?, ?)",
        (act_id, f"s{year}", year, chapter, f"p{act_id}"),
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, target_kind, target_year, target_session, target_chapter,"
        " target_section) VALUES (?, ?, ?, 'session_law', ?, 'regular', ?, ?)",
        (act_id, act_sec, action, *target),
    )
    if body:
        con.execute(
            "INSERT INTO act_units (act_id, number, kind, body_z) VALUES (?, ?, 'section', ?)",
            (act_id, act_sec, zlib.compress(body.encode())),
        )


def test_a_date_a_later_act_may_have_moved_is_the_lists_with_the_headings_note():
    """41-608.04: the fixture's Laws 2026 ch. 134 sec. 9 amends Laws 2008 ch. 243 sec. 6."""
    con = _db()
    _row(con, "41-608.04", "2027-01-01", "L08, Ch. 243, sec. 6, as amended by L12, Ch. 281, sec. 2 & L18, Ch. 199, sec. 3")
    body = "# 41-608.04. Military family relief fund\n\n(Rpld. 1/1/32)\n\nA. The military family relief fund"
    assert _text(con, "41-608.04", body=body) == (
        "Legislative Council's list gives 41-608.04 as repealed effective 2027-01-01 by Laws 2008, ch. 243, sec. 6, as amended"
        " by Laws 2012, ch. 281, sec. 2 & Laws 2018, ch. 199, sec. 3, but since that list Laws 2026, ch. 134 changed the session-law"
        " section that sets it, so that date may no longer hold; the 2026 compilation's heading prints (Rpld. 1/1/32). " + SOURCE
    )


def test_without_a_dated_heading_note_the_sentence_ends_at_the_doubt():
    """45-615.01: 2025 prints "(Rpld. 4/1/28)", 2026 none, after Laws 2026 ch. 131 sec. 4 amended Laws 2019 ch. 1 sec. 8."""
    con = _db()
    _row(con, "45-615.01", "2028-04-01", "L19, Ch. 1, sec. 8")
    _act(con, 20, 2026, "131", "4", (2019, "1", "8"))
    con.execute(
        "INSERT INTO section_versions (section, title, compilation_year, path, chars, body_z) VALUES"
        " ('45-615.01', 45, 2025, '2025/45-615.01', 9, ?)",
        (zlib.compress(b"# 45-615.01. Fund\n\n(Rpld. 4/1/28)\n\nA."),),
    )
    assert _text(con, "45-615.01", body="# 45-615.01. Fund\n\nA. The fund is established") == (
        "Legislative Council's list gives 45-615.01 as repealed effective 2028-04-01 by Laws 2019, ch. 1, sec. 8, but since"
        " that list Laws 2026, ch. 131 changed the session-law section that sets it, so that date may no longer hold. " + SOURCE
    )


def test_a_superseded_date_an_undone_repeal_and_an_unchanged_one_keep_their_words():
    con = _db()
    # 36-1801: Laws 2025 ch. 239 sec. 8 states the date, which supersedes Council's
    _act(con, 30, 2025, "239", "8", (2022, "330", "3"), body=_LAWS_2025_239_8)
    assert _text(con, "36-1801") == (
        "Title 36, Ch. 16, which holds 36-1801, is set to be repealed effective 2027-07-01 by Laws 2022, ch. 330, sec. 3. Laws"
        " 2025, ch. 239, sec. 8 moved it there from 2027-01-01, the date Council's list still gives; check the act."
    )
    # 38-672: Laws 2026 ch. 18 repealed the provision that set the repeal
    _row(con, "38-672", "2027-01-01", "L16, Ch. 240, sec. 2, as amended by L22, Ch. 377, sec. 2")
    _act(con, 31, 2026, "18", "1", (2016, "240", "2"), action="repeal")
    assert _text(con, "38-672") == (
        "38-672 was set to be repealed effective 2027-01-01 by Laws 2016, ch. 240, sec. 2, as amended by Laws 2022, ch. 377, sec. 2,"
        " but Laws 2026, ch. 18 repealed that provision, so the repeal is undone if it took effect first. " + SOURCE
    )
    # no act since the list
    _row(con, "44-1302", "2029-01-01", "L97, Ch. 99, sec. 7, as amended by L17, Ch. 192, sec. 1")
    assert _text(con, "44-1302") == (
        "44-1302 is set to be repealed effective 2029-01-01 by Laws 1997, ch. 99, sec. 7, as amended by Laws 2017, ch. 192, sec. 1. "
        + SOURCE
    )


def test_the_lists_rows_keep_councils_citation_form():
    """Only the caveat writes Council's citation out: get_scheduled_repeals' act_citation keeps the list's own form,
    which a client may parse ("L08, Ch. 243, sec. 6, as amended by ...")."""
    con = _db()
    cited = "L08, Ch. 243, sec. 6, as amended by L12, Ch. 281, sec. 2 & L18, Ch. 199, sec. 3"
    _row(con, "41-608.04", "2027-01-01", cited)
    rows = [r for r in store.get_scheduled_repeals(con)["result"] if r.get("act_citation")]
    got = [r["act_citation"] for r in rows]
    assert cited in got and not any("Laws " in c for c in got)
