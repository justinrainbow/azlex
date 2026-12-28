"""What Win's sweep of served contradictions (2026-12-13) found new in the candidate, pinned: a repeal a review row
repairs keeps the version its sentence names; a chapter repeal by an act that re-adds that chapter does not end a
section amended next; a caveat is given once."""

import os
from pathlib import Path

import pytest

from azlex_mcp import store
from azlex_tools.session_laws import reviewed

ROOT = Path(__file__).resolve().parents[1]
DB = Path(os.environ.get("AZLEX_DB") or ROOT / "dist" / "azlex.sqlite")


def test_the_version_a_review_rows_sentence_names_is_read():
    text = (
        "text layer, glm-ocr, deepseek-ocr-2: Repeal Section 13-105, Arizona Revised Statutes, as amended by Laws 1981,"
        " chapter 264, section 1, is repealed."
    )
    assert reviewed._version_named(text, "13-105") == "as amended by Laws 1981, chapter 264, section 1"
    assert reviewed._version_named(text, "13-1051") is None
    own = "GLM: Delayed repeal A. Section 13–3405, Arizona Revised Statutes, as amended by section 7 of this act, is repealed"
    assert reviewed._version_named(own, "13-3405") == "as amended by section 7 of this act"
    assert reviewed._version_named("Section 41-1279.22, Arizona Revised Statutes, is repealed.", "41-1279.22") is None
    # a row's note naming the version where the quoted sentence is cut short (row 1482)
    note = (
        "both readers: Sec. 22. Repeal Section 28-1031, Arizona Revised Statutes, as amended by Laws 1983 read by machines"
        " (the act's sec. 21 amends 28-1031 as amended by Laws 1983, ch. 245, and sec. 22 repeals the version as amended"
        " by Laws 1983, ch. 271)"
    )
    assert reviewed._version_named(note, "28-1031") == "as amended by Laws 1983, chapter 271"
    # one row standing for two items of a list, each a version: no one version is named (row 1453)
    two = (
        "both readers: 10. Section 43-128.02, Arizona Revised Statutes, as amended by Laws 1978, chapter 158, section 1."
        " 11. Section 43-128.02, Arizona Revised Statutes,"
    )
    assert reviewed._version_named(two, "43-128.02") is None


def test_a_version_the_index_cannot_place_is_not_stamped():
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.executescript(
        "CREATE TABLE acts (id INTEGER PRIMARY KEY, year INTEGER, chapter TEXT);"
        "CREATE TABLE act_sections (act_id INTEGER, action TEXT, section TEXT);"
        "INSERT INTO acts VALUES (1, 1978, '158'), (2, 1978, '198');"
        "INSERT INTO act_sections VALUES (1, 'amend', '43-128.02'), (2, 'add', '43-123.48');"
    )
    assert reviewed._version_held(con, "as amended by Laws 1978, chapter 158, section 1", "43-128.02")
    # row 1471: Laws 1978, ch. 198's add of 43-123.47 is not in the index (it holds the act's add of another number)
    assert not reviewed._version_held(con, "as added by Laws 1978, chapter 198, section 39", "43-123.47")
    assert reviewed._version_held(con, "as amended by section 7 of this act", "13-3405")


def test_a_replaced_readings_version_is_found_in_its_basis():
    basis = "as amended by Laws 1978, chapter 56, section 2"
    m = reviewed._KEPT_VERSION.search(basis)
    assert m and m.group(1) == basis
    m = reviewed._KEPT_VERSION.search("reviewed against the page; as amended by section 11 of this act")
    assert m and m.group(1) == "as amended by section 11 of this act"
    assert reviewed._KEPT_VERSION.search("listed under the following are repealed") is None


def test_a_shared_unread_note_is_given_once():
    note = (
        "Laws 1980, ch. 218, sec. 12 amended the section that dates this change (Laws 1980, 2nd S.S., ch. 8, sec. 83),"
        " but the amendment could not be read in full: x. The date shown is the one that section gave before the"
        " amendment, and may not be the date this change took effect."
    )
    events = [{"year": 1980, "chapter": "8", "act_section": s, "basis": note} for s in ("79", "99")]
    got = store._unread_amendments(events)
    assert len(got) <= 1


def _con():
    if not DB.exists():
        pytest.skip("no built index")
    return store.open_db(DB)


@pytest.mark.dist
def test_a_repeal_a_review_row_repairs_keeps_the_version_its_sentence_names():
    con = _con()
    bad = []
    for row in reviewed.load():
        for c in row.get("changes") or []:
            if c["action"] != "repeal" or not c.get("section") or int(row["n"]) in reviewed._VERSION_AS_RELEASED:
                continue  # a row whose version the last release lost too is written as it was then (the ledger)
            version = reviewed._version_named(row["text"], c["section"])
            if not version or not reviewed._version_held(con, version, c["section"]):
                continue
            got = con.execute(
                "SELECT s.basis FROM act_sections s JOIN acts a ON a.id = s.act_id WHERE a.year = ? AND a.chapter = ?"
                " AND s.act_section IS ? AND s.action = 'repeal' AND s.section = ? AND s.basis LIKE ?",
                (row["year"], row["chapter"], row["act_section"], c["section"], f"%review row {row['n']}%"),
            ).fetchall()
            if got and not any(version in (b or "") for (b,) in got):
                bad.append(f"row {row['n']} {c['section']}: {version}")
    assert not bad, f"{len(bad)}: {bad[:20]}"


@pytest.mark.dist
def test_a_repeal_standing_for_two_versions_or_an_unplaced_one_ends_the_section():
    """Laws 1979, ch. 145, sec. 38 repeals 43-128.02 in two items, one for each 1978 version (row 1453), and 43-123.47
    as added by a 1978 act whose add the index does not hold (row 1471): each history ends with the repeal, as the
    earlier candidate served it, not with one version left standing or with no end."""
    con = _con()
    for sec in ("43-128.02", "43-123.47"):
        events = store.get_section_history(con, sec)["result"]["events"]
        last = events[-1]
        assert (last["year"], last["chapter"], last["action"]) == (1979, "145", "repeal"), (sec, last)
        assert "as amended by" not in (last.get("basis") or "") and "as added by" not in (last.get("basis") or ""), sec


@pytest.mark.dist
def test_a_chapter_repeal_by_an_act_re_adding_the_chapter_does_not_end_a_section_amended_next():
    con = _con()
    if not con.execute("SELECT 1 FROM events WHERE section = '36-509' AND year = 1988").fetchone():
        pytest.skip("not the index this was read on")
    # Laws 1974, ch. 185 repeals title 36, chapter 5 and adds a new one; its sec. 2, read whole by two vision readers,
    # adds 36-511 to 36-524 in article 2, not these numbers: the sections now under them are the act's 36-511 to
    # 36-517 renumbered down by seven before 1979 (ch. 64 amends them under these numbers, with those headings) by no
    # act in our text, and 36-525 is not in the act. The 1958 sections of these numbers did end in 1974, but serving
    # that repeal alone would show the sections in force as repealed: served as the release served them
    for sec in ("36-506", "36-507", "36-509", "36-510", "36-525"):
        h = store.get_section_history(con, sec)["result"]
        events = h["events"] + [e for era in h.get("reused_number_eras") or [] for e in era["events"]]
        assert not [e for e in events if e.get("year") == 1974 and str(e.get("chapter")) == "185"], sec
    for sec in ("36-504", "36-505", "36-508", "36-526", "36-527", "36-528"):  # served with the repeal by the last release, as now
        h = store.get_section_history(con, sec)["result"]
        events = h["events"] + [e for era in h.get("reused_number_eras") or [] for e in era["events"]]
        assert [e for e in events if e.get("year") == 1974 and str(e.get("chapter")) == "185"], sec
    h = store.get_section_history(con, "10-002")["result"]  # its chapter's new sections have new numbers
    assert [e for e in h["events"] if e.get("year") == 1994 and e.get("action") == "repeal"]
    # 1970 ch. 169 repeals chapter 10's article 8 and adds its article 2: another article, not a re-enactment
    h = store.get_section_history(con, "15-1081")["result"]
    events = h["events"] + [e for era in h.get("reused_number_eras") or [] for e in era["events"]]
    assert [e for e in events if e.get("year") == 1970 and str(e.get("chapter")) == "169" and e.get("action") == "repeal"]


@pytest.mark.dist
def test_no_caveat_is_given_twice():
    con = _con()
    for sec in ("42-1384", "42-1301", "11-584", "3-1005", "42-13055"):
        texts = [(c["code"], c["text"]) for c in store.get_section_history(con, sec)["caveats"]]
        assert len(texts) == len(set(texts)), sec


def _all_events(h: dict) -> list[dict]:
    return h["events"] + [e for era in h.get("reused_number_eras") or [] for e in era["events"]]


@pytest.mark.dist
def test_an_early_emergency_act_and_a_tables_move_out_keep_their_place():
    con = _con()
    if not con.execute("SELECT 1 FROM events WHERE section = '44-293.01' AND action = 'add'").fetchone():
        pytest.skip("not the index this was read on")
    # 1980 2nd S.S. ch. 2 (in force December 14, 1979) adds it; 1980 ch. 200 (April 23, 1980) repeals it
    h = store.get_section_history(con, "44-293.01")["result"]
    assert [e["action"] for e in h["events"] if e["action"] != "mention"][-1] == "repeal"
    # Laws 2016, ch. 232: sec. 59 dates the move into 3-3498, not the move out; the section goes on, amended
    h = store.get_section_history(con, "3-3498")["result"]
    last = [e for e in h["events"] if e["year"] == 2016 and e["action"] != "mention"]
    assert last and last[-1]["action"] != "renumber"
    # Laws 1978, ch. 198 repeals 36-564 in sec. 27 from January 1, 1979 and adds it anew in sec. 28 from the general date
    h = store.get_section_history(con, "36-564")["result"]
    acts = [(e["year"], str(e["act_section"]), e["action"]) for e in h["events"] if e["year"] == 1978]
    assert acts.index((1978, "27", "repeal")) < acts.index((1978, "28", "add"))


@pytest.mark.dist
def test_a_rejected_measures_chapter_repeal_is_placed_only_by_a_compilation_before_it():
    con = _con()
    for sec in ("36-3311", "36-3312"):  # 1985's Proposition 302 text, rejected; the 2026 section is a 2025 add
        events = _all_events(store.get_section_history(con, sec)["result"])
        assert not [e for e in events if e.get("chapter") == "PROP-302" and e.get("action") == "repeal"], sec
