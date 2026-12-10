"""A repeal the section's own heading prints that no row of Council's list holds (13-604.01's "(Rpld. 10/1/28)",
36-2979's "(Conditionally Rpld.)"): get_section gives it as get_scheduled_repeals lists it, naming the act that sets
it only where exactly one indexed repeal of the section gives the printed date."""

from azlex_mcp import store
from tests.test_scheduled_repeals import _db

LIST = "Legislative Council's list (2026)"


def _texts(con, sec: str) -> list[str]:
    caveats: list = []
    store._scheduled_repeal(con, sec, "2026-12-08", {}, caveats)
    return [c["text"] for c in caveats]


def _repeal(con, act_id: int, chapter: str, act_sec: str, sec: str, kind: str, date: str | None) -> None:
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (?, 's26', 2026, 'act', ?, ?)",
        (act_id, chapter, f"p{act_id}"),
    )
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, section, eff_kind, eff_date) VALUES (?, ?, 'repeal', ?, ?, ?)",
        (act_id, act_sec, sec, kind, date),
    )


def test_a_dated_repeal_only_the_heading_prints():
    con = _db()
    assert _texts(con, "13-604.01") == [
        'The 2026 compilation prints "(Rpld. 10/1/28)" under 13-604.01\'s heading: a repeal set for 2028-10-01 that '
        + LIST
        + " does not hold. Find the act that sets it before relying on the date."
    ]
    _repeal(con, 40, "109", "2", "13-604.01", "stated", "2028-10-01")
    assert _texts(con, "13-604.01") == [
        'The 2026 compilation prints "(Rpld. 10/1/28)" under 13-604.01\'s heading: a repeal set for 2028-10-01 by Laws'
        " 2026, ch. 109, sec. 2, which " + LIST + " does not hold."
    ]
    _repeal(con, 41, "110", "7", "13-604.01", "stated", "2028-10-01")  # two acts give the date: neither is named
    assert "Find the act that sets it" in _texts(con, "13-604.01")[0]


def test_a_conditional_repeal_only_the_heading_prints():
    con = _db()
    assert _texts(con, "36-2979") == [
        'The 2026 compilation prints "(Conditionally Rpld.)" under 36-2979\'s heading: a repeal on a condition that '
        + LIST
        + " does not hold; the text gives no date. Find the act that sets it."
    ]
    _repeal(con, 50, "237", "5", "36-2979", "conditional", None)
    assert _texts(con, "36-2979") == [
        'The 2026 compilation prints "(Conditionally Rpld.)" under 36-2979\'s heading: a repeal on a condition, by Laws'
        " 2026, ch. 237, sec. 5, that " + LIST + " does not hold; the text gives no date."
    ]


def test_the_section_tools_and_the_list_agree_and_history_and_listed_rows_are_left_alone():
    con = _db()
    listed = {r["section"]: r for r in store.get_scheduled_repeals(con)["result"]}
    for sec in ("13-604.01", "36-2979"):
        result: dict = {}
        store._scheduled_repeal(con, sec, "2026-12-08", result, [])
        (row,) = result["scheduled_repeal"]
        assert (row["date"], row["printed"]) == (listed[sec]["date"], listed[sec]["printed"]), sec
    # a date before the years the list reads is history (3-451's 1994, 3-460's 2000), not a schedule
    assert _texts(con, "3-451") == _texts(con, "3-460") == []
    # a section Council's list holds keeps the list's row, not the heading's
    assert _texts(con, "36-1802")[0].startswith("Title 36, Ch. 16, which holds 36-1802,")
