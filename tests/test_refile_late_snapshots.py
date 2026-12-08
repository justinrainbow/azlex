"""A Wayback capture filed under year Y by its date, taken after an act of Y+1 amended the section and took effect,
is refiled only where its text carries that act's new wording: 13-3112's 2010 snapshot, captured 2011-07-29, holds
Laws 2011 ch. 85 ("required by section 4-229 or 4-244" for "required by any other law")."""

import json
import sqlite3

import pytest

from azlex_mcp import store
from azlex_tools import index

HEAD = "# 13-3112. Concealed weapons; qualification\n\n"
PERMIT = (
    "A. The department of public safety shall issue a permit to carry a concealed weapon to a person who is qualified "
    "under this section. The person shall carry the permit at all times when the person is in actual possession of the "
    "concealed weapon and is required by {law} to carry the permit."
)
OFFICER = (
    "\n\nD. A law enforcement officer shall not confiscate or forfeit a weapon that is otherwise lawfully possessed by "
    "a permittee whose permit is suspended."
)
TEXT_2009 = HEAD + PERMIT.format(law="any other law")
TEXT_2010 = TEXT_2009 + OFFICER  # Laws 2010 ch. 59 added subsection D
TEXT_2011 = HEAD + PERMIT.format(law="section 4-229 or 4-244") + OFFICER  # Laws 2011 ch. 85
CH59 = (
    "Sec. 4. Section 13-3112, Arizona Revised Statutes, is amended to read:\n\n13-3112. Concealed weapons; qualification\n\n"
    + PERMIT.format(law="any other law")
    + OFFICER.upper()
    + "\n\nApproved by the Governor April 12, 2010."
)
CH85 = (
    "Sec. 2. Section 13-3112, Arizona Revised Statutes, is amended to read:\n\n13-3112. Concealed weapons; qualification\n\n"
    + PERMIT.format(law="~~any other law~~ SECTION 4-229 OR 4-244")
    + OFFICER
    + "\n\nApproved by the Governor April 18, 2011.\n\nFiled in the Office of the Secretary of State April 18, 2011."
)


class _Con(sqlite3.Connection):
    stats: dict = {}  # what the pass counted


def _db() -> _Con:
    con = sqlite3.connect(":memory:", factory=_Con)
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    for y, slug in ((2009, "49th-legislature-1st-regular-session"), (2010, "49th-legislature-2nd-regular-session"),
                    (2011, "50th-legislature-1st-regular-session")):  # fmt: skip
        con.execute("INSERT INTO compilations (year, slug, path, section_files) VALUES (?, ?, ?, 10)", (y, slug, f"{y}/{slug}"))
        con.execute("INSERT INTO coverage VALUES (?, 13, NULL, 5, 10)", (y,))
    con.executemany(
        "INSERT INTO sessions (slug, year, session, general_effective_date, acts_indexed) VALUES (?, ?, 'Regular Session', ?, 1)",
        [
            ("49th-legislature-2nd-regular-session", 2010, "2010-07-29"),
            ("50th-legislature-1st-regular-session", 2011, "2011-07-20"),
        ],
    )
    for aid, year, ch, slug, eff, num, text in (
        (59, 2010, "59", "49th-legislature-2nd-regular-session", "2010-07-29", "4", CH59),
        (85, 2011, "85", "50th-legislature-1st-regular-session", "2011-07-20", "2", CH85),
    ):
        con.execute(
            "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_date, effective_kind)"
            " VALUES (?, ?, ?, 'act', ?, ?, ?, 'general')",
            (aid, slug, year, ch, f"acts/{aid}", eff),
        )
        con.execute("INSERT INTO act_units (act_id, number, kind, body_z) VALUES (?, ?, 'section', ?)", (aid, num, index.z(text)))
        for sec in ("13-3112", "13-3113", "13-3114"):
            con.execute(
                "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence)"
                " VALUES (?, ?, 'amend', ?, 'ars', 'high')",
                (aid, num, sec),
            )
    return con


def _snap(con, sec, year, ts, text):
    slug = con.execute("SELECT path FROM compilations WHERE year = ?", (year,)).fetchone()[0]
    cur = con.execute(
        "INSERT INTO section_versions (section, title, compilation_year, version, path, source, source_url, wayback_timestamp,"
        " sha256, chars, body_z) VALUES (?, 13, ?, 1, ?, 'wayback', 'http://web.archive.org/x', ?, ?, ?, ?)",
        (sec, year, f"{slug}/title-13/{sec}.md", ts, str(hash(text)), len(text), index.z(text)),
    )
    con.execute(
        "INSERT INTO cites (kind, source_id, year, section, form) VALUES ('section_version', ?, ?, '13-3101', '13-3101')",
        (cur.lastrowid, year),
    )


@pytest.fixture()
def con():
    con = _db()
    _snap(con, "13-3112", 2009, "20100527145213", TEXT_2009)
    _snap(con, "13-3112", 2010, "20110729110749", TEXT_2011)  # filed by date under 2010, holds 2011's text
    # the same late capture where 2011 has its own snapshot: dropped
    for y, ts, text in (
        (2009, "20100527145213", TEXT_2009),
        (2010, "20110729110749", TEXT_2011),
        (2011, "20111201000000", TEXT_2011),
    ):
        _snap(con, "13-3113", y, ts, text.replace("13-3112", "13-3113"))
    # a late capture that holds its own year's text: kept, with the caution
    for y, ts, text in ((2009, "20100527145213", TEXT_2009), (2010, "20110729110749", TEXT_2010)):
        _snap(con, "13-3114", y, ts, text.replace("13-3112", "13-3114"))
    for sec in ("13-3113", "13-3114"):  # each act amends the other two the same way, in units of their own
        for aid, num, text in ((59, "4", CH59), (85, "2", CH85)):
            n = f"{num}{sec[-1]}"
            con.execute(
                "INSERT INTO act_units (act_id, number, kind, body_z) VALUES (?, ?, 'section', ?)",
                (aid, n, index.z(text.replace("13-3112", sec))),
            )
            con.execute("UPDATE act_sections SET act_section = ? WHERE act_id = ? AND section = ?", (n, aid, sec))
    snapshot: dict = {}
    for sec, year in con.execute("SELECT section, compilation_year FROM section_versions"):
        snapshot.setdefault(sec, {"title": 13, "years": set()})["years"].add(year)
    con.execute("INSERT INTO fts_sections (section, compilation_year, heading, body) VALUES ('13-3112', 2010, '', 'x')")
    con.stats = index.refile_late_snapshots(con, snapshot, lambda *_: None)
    index.index_sections_table(con, snapshot)
    return con


def late(caveats):
    return [c for c in caveats if c["code"] == "snapshot_gap" and "was captured on" in c["text"]]


def refiled(caveats):
    return [c for c in caveats if c["code"] == "refiled_snapshot"]


def test_the_counts(con):
    assert {k: con.stats.get(k) for k in ("suspects", "moved", "dropped", "own_year_text")} == {
        "suspects": 3, "moved": 1, "dropped": 1, "own_year_text": 1}  # fmt: skip


def test_as_of_2010_the_2009_text_with_the_gap_naming_chapter_59(con):
    r = store.get_section(con, "13-3112", as_of="2010")
    assert r["result"]["compilation_year"] == 2009
    assert "4-229" not in r["result"]["versions"][0]["body"]
    [gap] = [c for c in r["caveats"] if c["code"] == "snapshot_gap"]
    assert [a["chapter"] for a in gap["acts"]] == ["59"]
    assert not refiled(r["caveats"])


def test_as_of_2011_the_refiled_text(con):
    r = store.get_section(con, "13-3112", as_of="2011")
    v = r["result"]["versions"][0]
    assert r["result"]["compilation_year"] == 2011 and "section 4-229 or 4-244" in v["body"]
    assert v["path"] == "2011/50th-legislature-1st-regular-session/title-13/13-3112.md"
    assert v["capture"]["refiled"]["from_year"] == 2010
    assert v["capture"]["refiled"]["file"] == "2010/49th-legislature-2nd-regular-session/title-13/13-3112.md"
    assert "(2011 compilation)" in v["capture"]["citation"]
    assert not late(r["caveats"])
    [c] = refiled(r["caveats"])
    assert c["act"] == "Laws 2011, ch. 85" and c["action"] == "moved" and "`" not in c["text"]
    assert "2011-07-29" in c["text"]
    assert not [c for c in r["caveats"] if c["code"] == "snapshot_gap"]


def test_the_years_that_follow_from_the_filing(con):
    assert json.loads(con.execute("SELECT snapshot_years FROM sections WHERE section = '13-3112'").fetchone()[0]) == [2009, 2011]
    assert json.loads(con.execute("SELECT snapshot_years FROM sections WHERE section = '13-3113'").fetchone()[0]) == [2009, 2011]
    cites = con.execute("SELECT year FROM cites c JOIN section_versions v ON v.id = c.source_id WHERE v.section = '13-3112'")
    assert sorted(r[0] for r in cites) == [2009, 2011]
    assert con.execute("SELECT COUNT(*) FROM cites").fetchone()[0] == 6  # the dropped capture's cite went with it
    cov = dict(con.execute("SELECT compilation_year, archived FROM coverage").fetchall())
    assert cov == {2009: 5, 2010: 3, 2011: 6}
    files = dict(con.execute("SELECT year, section_files FROM compilations").fetchall())
    assert files == {2009: 10, 2010: 8, 2011: 11}
    assert [tuple(r) for r in con.execute("SELECT compilation_year FROM fts_sections WHERE section = '13-3112'")] == [(2011,)]
    rows = [
        dict(r)
        for r in con.execute(
            "SELECT section, from_year, to_year, action, act, identical_to_next FROM refiled_snapshots ORDER BY section"
        )
    ]
    assert rows == [
        {"section": "13-3112", "from_year": 2010, "to_year": 2011, "action": "moved", "act": "Laws 2011, ch. 85", "identical_to_next": None},
        {"section": "13-3113", "from_year": 2010, "to_year": 2011, "action": "dropped", "act": "Laws 2011, ch. 85", "identical_to_next": 1},
    ]  # fmt: skip


def test_a_dropped_capture_leaves_the_year_to_the_gap(con):
    r = store.get_section(con, "13-3113", as_of="2010")
    assert r["result"]["compilation_year"] == 2009
    [c] = refiled(r["caveats"])
    assert c["action"] == "dropped" and "2010 has no snapshot" in c["text"]
    h = store.get_section_history(con, "13-3113")
    assert [s["compilation_year"] for s in h["result"]["snapshots"]] == [2009, 2011]
    assert len(refiled(h["caveats"])) == 1


def test_a_late_capture_with_its_own_years_text_keeps_the_caution(con):
    r = store.get_section(con, "13-3114", compilation_year=2010)
    assert r["result"]["compilation_year"] == 2010 and not refiled(r["caveats"])
    [c] = late(r["caveats"])
    assert "Laws 2011, ch. 85" in c["text"]


def test_the_history_marks_the_refiled_snapshot(con):
    h = store.get_section_history(con, "13-3112")
    snaps = {s["compilation_year"]: s for s in h["result"]["snapshots"]}
    assert set(snaps) == {2009, 2011} and snaps[2011]["refiled_from"] == 2010 and "refiled_from" not in snaps[2009]
    assert not late(h["caveats"]) and len(refiled(h["caveats"])) == 1
    d = store.diff_section(con, "13-3112", 2009, 2011)
    assert "4-229" in d["result"]["diff"] and len(refiled(d["caveats"])) == 1


def test_the_old_wording_leaves_out_what_the_act_adds():
    t = "required by ~~any other law~~ SECTION 4-229 OR 4-244 to carry. A. The ARIZONA permit ++and the card++."
    assert (
        index._new_wording(t).split()
        == "required by SECTION 4-229 OR 4-244 to carry. A. The ARIZONA permit and the card.".split()
    )
    assert index._old_wording(t).split() == "required by any other law to carry. A. The permit .".split()
