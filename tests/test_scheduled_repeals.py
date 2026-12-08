"""get_scheduled_repeals: Legislative Council's delayed repeals by date, the sections of a chapter or article it lists,
and the repeals a section's text prints under its heading with no Council row (36-1803)."""

import sqlite3
import zlib

from azlex_mcp import store
from azlex_tools import index


def _db() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    council = [
        # number, kind, citation, et_seq, date, condition, act_citation, edition
        ("36-1801", "repeal", "Title 36, Ch. 16", 1, "2027-01-01", "", "L22, Ch. 330, sec. 3", 2025),
        ("43-1086", "repeal", "43-1086", 0, "2027-01-01", "", "L08, Ch. 243, sec. 6", 2025),
        (
            "5-1101",
            "repeal",
            "Title 5, Ch. 9",
            1,
            None,
            "Conditionally Repealed (no date specified)",
            "L10, Ch. 117, sec. 18",
            2025,
        ),
        ("42-6105.01", "conditional", "42-6105.01", 0, None, "2025 Election", "L23, Ch. 203, sec. 33", 2025),
    ]
    for number, kind, cite, et_seq, date, cond, act, edition in council:
        con.execute(
            "INSERT INTO delayed_repeals (number, kind, citation, et_seq, date, condition, act_citation, subject, edition,"
            " source) VALUES (?,?,?,?,?,?,?,'',?, 'Legislative Council, Statutory Delayed Repeals, 2026')",
            (number, kind, cite, et_seq, date, cond, act, edition),
        )
    sections = [
        # section, title, chapter, article, year, heading, body
        ("36-1801", 36, "16", "1", 2026, "Definitions", "# 36-1801. Definitions\n\n(Rpld. 7/1/27)\n\nIn this chapter"),
        ("36-1802", 36, "16", "1", 2026, "Nurse education program", "# 36-1802. Nurse education program\n\n(Rpld. 7/1/27)\n\nA."),
        ("36-1803", 36, "16", "1", 2024, "Student nurse clinical rotation", "# 36-1803. Student nurse\n\n(Rpld. 1/1/27)\n\nA."),
        ("36-2979", 36, "29", "3.1", 2026, "Definitions", "# 36-2979. Definitions\n\n(Conditionally Rpld.)\n\nIn this"),
        ("13-604.01", 13, "6", "1", 2026, "Class 4 felony", "# 13-604.01. Class 4 felony\n\n(Rpld. 10/1/28)\n\nA."),
        ("3-451", 3, "4", "2", 1997, "Maturity of oranges", "# 3-451. Maturity of oranges\n\n(Rpld. 1/1/94.)\n\nA."),
        ("3-460", 3, "4", "2", 1998, "Citrus standards", "# 3-460. Citrus standards\n\n(Rpld. 7/1/2000.)\n\nA."),
        ("5-1101", 5, "9", "1", 2026, "Definitions", "# 5-1101. Definitions\n\n(Conditionally Rpld.)\n\nIn this"),
    ]
    for sec, title, ch, art, year, heading, body in sections:
        con.execute(
            "INSERT INTO section_versions (section, title, chapter, article, heading, compilation_year, path, chars)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (sec, title, ch, art, heading, year, f"{year}/{sec}", len(body)),
        )
        con.execute(
            "INSERT INTO fts_sections (section, compilation_year, heading, body) VALUES (?,?,?,?)", (sec, year, heading, body)
        )
    con.execute("INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (1, 's', 2026, 'act', '134', 'p')")
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, target_kind, target_year, target_session, target_chapter,"
        " target_section) VALUES (1, '9', 'amend', 'session_law', 2008, 'regular', '243', '6')"
    )
    # title 36's 2026 compilation is whole and does not list 36-1803
    con.execute("INSERT INTO coverage VALUES (2026, 36, 'Public health', 6, 6)")
    return con


def _printed(body: str, year: int) -> dict:
    got = store.printed_repeal(body, year)
    assert got is not None
    return got


def test_printed_repeal_dates():
    assert _printed("# 3-451. X\n\n(Rpld. 1/1/94.)\n\nA.", 1997)["date"] == "1994-01-01"
    assert _printed("# 31-282. X\n\n(Rpld. 7/1/35)\n", 2026)["date"] == "2035-07-01"
    assert _printed("# x\n\n(Rpld. 7/1/2030.)\n", 2026)["date"] == "2030-07-01"
    c = _printed("# x\n\n(Conditionally Rpld. Delayed Rpld.)\n", 2026)
    assert c["conditional"] and c["date"] is None
    assert store.printed_repeal("# x\n\nA. The section was (Rpld. 1/1/27) ...", 2026) is None  # not under the heading


def test_council_rows_cover_their_chapter_and_printed_only_rows_are_flagged():
    r = store.get_scheduled_repeals(_db())
    by = {x["section"]: x for x in r["result"]}
    # Council's "Title 36, Ch. 16" covers 36-1802 and 36-1803 too, so neither is printed-only; the text's other
    # date is shown where the text is as new as the list
    assert by["36-1802"]["source"].startswith("Legislative Council") and by["36-1802"]["printed_date"] == "2027-07-01"
    # the 2024 compilation's chapter 16 holds 36-1803, the whole 2026 one no longer does
    assert by["36-1803"]["citation"] == "Title 36, Ch. 16" and by["36-1803"]["not_listed_in"] == 2026
    assert by["43-1086"]["changed_since"] == ["Laws 2026, ch. 134"]
    assert by["5-1101"]["kind"] == "conditional_repeal" and by["5-1101"]["date"] is None
    # printed only: no Council row
    assert by["13-604.01"]["source"] == store.PRINTED_SOURCE and by["13-604.01"]["date"] == "2028-10-01"
    assert by["36-2979"]["kind"] == "conditional_repeal" and by["36-2979"]["source"] == store.PRINTED_SOURCE
    # history, not a schedule: a 1997 text's 1994 repeal and a 1998 text's 2000 repeal
    assert "3-451" not in by and "3-460" not in by and r["coverage"]["printed_only_left_out"] == 2
    assert "42-6105.01" not in by and r["coverage"]["conditional_enactments_not_listed"] == 1
    assert [x["date"] for x in r["result"]][:3] == ["2027-01-01"] * 3  # by date, undated last
    assert r["result"][-1]["date"] is None
    codes = [c["code"] for c in r["caveats"]]
    assert codes[0] == "scheduled_repeal" and "conditional_enactment" in codes
    assert "a later act may have moved a date" in r["caveats"][0]["text"]


def test_a_section_printed_only_that_a_whole_later_title_lacks():
    con = _db()
    con.execute("DELETE FROM delayed_repeals WHERE number = '36-1801'")
    r = store.get_scheduled_repeals(con, date_from="2027", date_to="2027-12-31", title=36)
    by = {x["section"]: x for x in r["result"]}
    assert set(by) == {"36-1801", "36-1802", "36-1803"}
    assert by["36-1803"]["source"] == store.PRINTED_SOURCE and by["36-1803"]["compilation_year"] == 2024
    assert by["36-1803"]["not_listed_in"] == 2026 and by["36-1803"]["date"] == "2027-01-01"
    assert r["coverage"]["undated_left_out"] == 1  # 36-2979
    assert store.get_scheduled_repeals(con, date_from="soon")["caveats"][0]["code"] == "not_found"


def test_an_index_without_the_table():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    assert store.get_scheduled_repeals(con)["caveats"][0]["code"] == "not_found"


_LAWS_2025_229_3 = (
    "Sec. 3. Laws 2021, chapter 403, section 15 is amended to read:\n\nSec. 15. Delayed repeal\n\nTitle 31, chapter 2,"
    " article 7, Arizona Revised Statutes, as added by ~~this act~~ LAWS 2021, CHAPTER 403, SECTION 14, is repealed from"
    " and after June 30, ~~2026~~ 2029.\n\nApproved by the Governor, June 27, 2025."
)
_LAWS_2025_239_8 = (
    "Sec. 8. Laws 2022, chapter 330, section 3 is amended to read:\n\nSec. 3. Delayed repeal\n\nA. ~~Title 36, chapter"
    " 16~~ SECTIONS 36-1803, 36-1804, 36-1805, 36-1806 AND 36-1807, Arizona Revised Statutes, ~~as added by this act, is~~"
    " ARE repealed from and after December 31, 2026.\n\nB. TITLE 36, CHAPTER 16, ARIZONA REVISED STATUTES, IS REPEALED"
    " FROM AND AFTER JUNE 30, 2027."
)


def test_an_act_of_the_lists_own_year_it_does_not_cite():
    """Council's 2026 list (reading 2025) gives 31-291's article July 1, 2026 from Laws 2021 ch. 403 sec. 15, missing
    Laws 2025 ch. 229 sec. 3, which moved it to after June 30, 2029: the act's date is given, Council's named as
    superseded, and it has not "passed". Laws 2025 ch. 239 sec. 8 split 36-1801's chapter: 36-1803 keeps January 1,
    2027, the rest moves to July 1, 2027. Where the act's text is not at hand (36-595.03) Council's date stays, marked
    as perhaps stale. Rows whose citation already names their 2025 act (44-1302, 21-222) do not change."""
    con = _db()
    for number, cite, date, act in [
        ("31-291", "Title 31, Ch. 2, Art. 7", "2026-07-01", "L21, Ch. 403, sec. 15"),
        ("36-595.03", "36-595.03", "2027-01-01", "L22, Ch. 316, sec. 4"),
        ("44-1302", "44-1302", "2029-01-01", "L97, Ch. 99, sec. 7, as amended by L17, Ch. 192, sec. 1 & L25, Ch. 122, sec. 5"),
        ("21-222", "21-222", "2031-07-01", "L03, Ch. 200, sec. 13, as amended by L14, Ch. 77, sec. 3 & L25, Ch. 55, sec. 3"),
    ]:
        con.execute(
            "INSERT INTO delayed_repeals (number, kind, citation, et_seq, date, condition, act_citation, subject, edition,"
            " source) VALUES (?, 'repeal', ?, 0, ?, '', ?, '', 2025, 'Legislative Council, Statutory Delayed Repeals, 2026')",
            (number, cite, date, act),
        )
    con.execute(
        "INSERT INTO section_versions (section, title, chapter, article, heading, compilation_year, path, chars)"
        " VALUES ('31-291', 31, '2', '7', 'Pilot program', 2026, '2026/31-291', 900)"
    )
    acts = [
        # chapter, its section, the section it amends, its text
        ("229", "3", (2021, "403", "15"), _LAWS_2025_229_3),
        ("239", "8", (2022, "330", "3"), _LAWS_2025_239_8),
        ("241", "13", (2022, "316", "4"), None),
        ("122", "5", (1997, "99", "7"), None),
        ("55", "3", (2003, "200", "13"), None),
    ]
    for i, (chapter, act_sec, target, body) in enumerate(acts, start=10):
        con.execute(
            "INSERT INTO acts (id, session_slug, year, kind, chapter, path) VALUES (?, ?, 2025, 'act', ?, ?)",
            (i, "57th-legislature-1st-regular-session", chapter, f"p{i}"),
        )
        con.execute(
            "INSERT INTO act_sections (act_id, act_section, action, target_kind, target_year, target_session,"
            " target_chapter, target_section) VALUES (?, ?, 'amend', 'session_law', ?, 'regular', ?, ?)",
            (i, act_sec, *target),
        )
        if body:
            con.execute(
                "INSERT INTO act_units (act_id, number, kind, body_z) VALUES (?, ?, 'section', ?)",
                (i, act_sec, zlib.compress(body.encode())),
            )
    r = store.get_scheduled_repeals(con)
    by = {x["section"]: x for x in r["result"]}
    assert (by["31-291"]["date"], by["31-291"]["council_date"]) == ("2029-07-01", "2026-07-01")
    assert by["31-291"]["date_source"] == "Laws 2025, ch. 229, sec. 3" and not by["31-291"]["passed"]
    assert by["31-291"]["changed_since"] == ["Laws 2025, ch. 229"] and by["31-291"]["date_changed_by"] == []
    assert [by[s]["date"] for s in ("36-1801", "36-1802", "36-1803")] == ["2027-07-01", "2027-07-01", "2027-01-01"]
    assert by["36-1803"]["council_date"] is None and by["36-1801"]["council_date"] == "2027-01-01"
    assert by["36-595.03"]["date"] == "2027-01-01" and by["36-595.03"]["date_changed_by"] == ["Laws 2025, ch. 241"]
    for sec in ("44-1302", "21-222"):
        assert by[sec]["changed_since"] == by[sec]["date_changed_by"] == [] and by[sec]["council_date"] is None
    # a 2026 act after the list stays as it was: named, without the stale mark
    assert by["43-1086"]["changed_since"] == ["Laws 2026, ch. 134"] and by["43-1086"]["date_changed_by"] == []
    texts = [c["text"] for c in r["caveats"]]
    assert any(t.startswith("3 of these dates are the one a later act set") for t in texts)
    assert any(t.startswith("One of these repeals was changed by a later act") for t in texts)
    assert not any("dates have passed" in t or "date has passed" in t for t in texts)

    caveats: list = []
    store._scheduled_repeal(con, "31-291", "2026-12-06", {}, caveats)
    assert "31-291, is set to be repealed effective 2029-07-01" in caveats[0]["text"]
    assert "Laws 2025, ch. 229, sec. 3 moved it there from 2026-07-01" in caveats[0]["text"]
    assert "may no longer be law" not in caveats[0]["text"]
    caveats = []
    store._scheduled_repeal(con, "36-595.03", "2027-06-30", {}, caveats)
    assert "but Laws 2025, ch. 241 later amended that provision" in caveats[0]["text"]
    assert "may no longer be law" not in caveats[0]["text"]
    caveats = []
    store._scheduled_repeal(con, "44-1302", "2026-12-06", {}, caveats)
    assert caveats[0]["text"].startswith("44-1302 is set to be repealed effective 2029-01-01") and not caveats[0]["changed_since"]
