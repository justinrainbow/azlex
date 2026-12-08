"""get_section and the law in force: text a compilation prints ahead of its effective date, acts that take effect after
the snapshot returned, and what a snapshot gap may claim. Each case is a real section of the 2026 index, rebuilt in a
small synthetic index (index.SCHEMA in memory)."""

import json
import sqlite3

import pytest

from azlex_mcp import store
from azlex_tools import index


def _mem() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.executemany("INSERT INTO compilations (year) VALUES (?)", [(y,) for y in (1997, 2021, 2024, 2025, 2026)])
    for y in range(1990, 2027):
        con.execute(
            "INSERT INTO sessions (slug, year, session, general_effective_date, acts_indexed) VALUES (?, ?, 'Regular', ?, 1)",
            (f"s{y}", y, f"{y}-09-15"),
        )
    return con


def _snap(con, sec: str, year: int, body: str, version: int = 1, source: str = "wayback", ts: str | None = None) -> None:
    con.execute(
        "INSERT INTO section_versions (section, title, compilation_year, version, path, source, wayback_timestamp, body_z)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (sec, int(sec.split("-")[0]), year, version, f"{sec}/{year}/{version}", source, ts, index.z(body)),
    )
    years = sorted({r[0] for r in con.execute("SELECT compilation_year FROM section_versions WHERE section = ?", (sec,))})
    con.execute(
        "INSERT OR REPLACE INTO sections (section, title, snapshot_years) VALUES (?, ?, ?)",
        (sec, int(sec.split("-")[0]), json.dumps(years)),
    )


_ACT_ID = iter(range(1, 10_000))


def _act(con, year: int, chapter: str, effective: str | None = None, kind: str = "general") -> int:
    i = next(_ACT_ID)
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_date, effective_kind)"
        " VALUES (?, ?, ?, 'act', ?, ?, ?, ?)",
        (i, f"s{year}", year, chapter, f"a{i}", effective or f"{year}-09-15", kind),
    )
    return i


def _change(con, act_id: int, act_section: str, sec: str, action: str, **kw) -> None:
    cols = {"act_id": act_id, "act_section": act_section, "section": sec, "action": action, "confidence": "high", **kw}
    con.execute(
        f"INSERT INTO act_sections ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
        tuple(cols.values()),
    )


def _codes(r: dict) -> list[str]:
    return [c["code"] for c in r["caveats"]]


def _one(r: dict, code: str) -> dict:
    [c] = [c for c in r["caveats"] if c["code"] == code]
    return c


# 1. text not yet in force


def test_a_version_effective_later_names_the_earlier_snapshot_in_force():
    # 28-3318: the 2026 compilation prints only Laws 2026 ch. 200 sec. 2's text, effective 7/1/27; the 2024 snapshot
    # is the text in force. get_section had returned the 2026 text with no caveat
    con = _mem()
    _snap(con, "28-3318", 2024, "# 28-3318. Service of notice; definitions\n\nA. The department shall provide notice.")
    _snap(
        con,
        "28-3318",
        2026,
        "# 28-3318. Service of notice; definitions\n\n(L26, Ch. 200, sec. 2. Eff. 7/1/27)\n\nA. The department shall ...",
        source="live",
    )
    _change(con, _act(con, 2026, "200", "2027-07-01", "stated"), "2", "28-3318", "amend")
    r = store.get_section(con, "28-3318", as_of="2026-12-05")
    c = _one(r, "not_yet_effective")
    assert r["result"]["compilation_year"] == 2026
    assert c["takes_effect"] == ["2027-07-01"] and c["in_force_snapshot"] == 2024
    assert "not yet in force" in c["text"] and "compilation_year=2024" in c["text"]
    # once in force, no caveat
    assert "not_yet_effective" not in _codes(store.get_section(con, "28-3318", as_of="2027-07-01"))
    # the earlier snapshot asked for itself: in force
    assert "not_yet_effective" not in _codes(store.get_section(con, "28-3318", compilation_year=2024))


def test_a_new_section_effective_later_is_not_yet_law():
    # 4-401: added by Laws 2026 ch. 124 sec. 8 "from and after December 31, 2027"; only the 2026 compilation holds it
    con = _mem()
    _snap(
        con,
        "4-401",
        2026,
        "# 4-401. Distributor license\n\n(Eff. 1/1/28)\n\nA. From and after December 31, 2027 ...",
        source="live",
    )
    _change(con, _act(con, 2026, "124", "2028-01-01", "stated"), "8", "4-401", "add")
    c = _one(store.get_section(con, "4-401", as_of="2026-12-05"), "not_yet_effective")
    assert "not yet law" in c["text"] and "Laws 2026, ch. 124, sec. 8" in c["text"] and "2028-01-01" in c["text"]
    assert c["in_force_snapshot"] is None
    # 28-2014: no note printed; the act adding it (Laws 2026 ch. 246, from 2027-01-01) says so
    _snap(con, "28-2014", 2026, "# 28-2014. Motorcycle registration; requirements\n\nThe department may renew ...", source="live")
    _change(con, _act(con, 2026, "246", "2027-01-01", "stated"), "2", "28-2014", "add")
    c = _one(store.get_section(con, "28-2014", as_of="2026-12-05"), "not_yet_effective")
    assert "Laws 2026, ch. 246, sec. 2 added it effective 2027-01-01" in c["text"]
    assert "not_yet_effective" not in _codes(store.get_section(con, "28-2014", as_of="2027-01-02"))


def test_a_conditional_version_beside_an_earlier_text_in_force():
    # 49-542: 2026 holds only "(L25, Ch. 122, sec. 2; Conditionally Eff.)"; version 1 (sec. 1, in force) is in 2025
    con = _mem()
    _snap(con, "49-542", 2025, "# 49-542. Emissions inspection program\n\n(L25, Ch. 122, sec. 1)\n\nA. The director ...")
    _snap(con, "49-542", 2026, "# 49-542. Emissions inspection program\n\n(L25, Ch. 122, sec. 2; Conditionally Eff.)\n\nA. ...")
    c = _one(store.get_section(con, "49-542", as_of="2026-12-05"), "not_yet_effective")
    assert c["in_force_snapshot"] == 2025 and "only on a condition" in c["text"]
    # 45-596.01: conditional in every compilation, no text in force ever printed: conditional_enactment's to say
    _snap(con, "45-596.01", 2024, "# 45-596.01. Additional information\n\n(Conditionally Eff.)\n\nIn addition ...")
    _snap(con, "45-596.01", 2026, "# 45-596.01. Additional information\n\n(Conditionally Eff.)\n\nIn addition ...")
    assert "not_yet_effective" not in _codes(store.get_section(con, "45-596.01", as_of="2026-12-05"))


def test_one_version_in_force_among_several_is_no_caveat():
    # 41-1712 in 2024: "(L03, Ch. 263, sec. 46. Eff. until 7/1/27)" is the text in force
    con = _mem()
    _snap(con, "41-1712", 2024, "# 41-1712. Organization\n\n(L03, Ch. 263, sec. 46. Eff. until 7/1/27)\n\nA. ...")
    _snap(con, "41-1712", 2024, "# 41-1712. Organization (Version 2)\n\n(L22, Ch. 311, sec. 3. Eff. 7/1/27)\n\nA. ...", 2)
    r = store.get_section(con, "41-1712", as_of="2026-12-05")
    assert "not_yet_effective" not in _codes(r)
    # but version 2 asked for alone is not yet in force
    c = _one(store.get_section(con, "41-1712", as_of="2026-12-05", version=2), "not_yet_effective")
    assert c["takes_effect"] == ["2027-07-01"]


@pytest.mark.parametrize(
    ("note", "expect"),
    [
        ("(L26, Ch. 200, sec. 2. Eff. 7/1/27)", ("2027-07-01", False)),
        ("(Eff. 1/1/28)", ("2028-01-01", False)),
        ("(L03, Ch. 263, sec. 46. Eff. until 7/1/27)", (None, False)),
        ("(L25, Ch. 122, sec. 2; Conditionally Eff.)", (None, True)),
        ("(L21, Ch. 27, sec. 2 & Ch. 116, sec. 1)", (None, False)),
        (None, (None, False)),
    ],
)
def test_the_version_note_is_read(note, expect):
    assert store._note_takes_effect(note) == expect


# 2. acts enacted by the snapshot's year that took effect after its capture


def test_a_delayed_repeal_enacted_before_the_snapshot_counts_after_its_capture():
    # 36-3608: Laws 2021 ch. 320 sec. 18 added it, sec. 19 repealed it from 2026-01-01; the 2024 snapshot (captured
    # 2025-02) still holds it and the 2026 compilation, every listed section of title 36, lacks it. get_section had
    # said "probably unchanged" with no repealed caveat
    con = _mem()
    _snap(con, "36-3608", 2024, "# 36-3608. Reports\n\n(Rpld. 1/1/26)\n\nBeginning October 1, 2021 ...", ts="20250209211431")
    con.executemany(
        "INSERT INTO coverage (compilation_year, title, archived, listed) VALUES (?, 36, ?, ?)",
        [(2024, 1323, 1383), (2026, 1400, 1400)],
    )
    act = _act(con, 2021, "320", "2021-05-05", "stated")
    _change(con, act, "18", "36-3608", "add")
    _change(con, act, "19", "36-3608", "repeal", eff_date="2026-01-01", eff_kind="stated")
    r = store.get_section(con, "36-3608", as_of="2026-12-05")
    c = _one(r, "repealed")
    assert "Laws 2021, ch. 320 repealed 36-3608 effective 2026-01-01" in c["text"] and c["confirmed_by"] == [2026]
    assert "probably unchanged" not in " ".join(x["text"] for x in r["caveats"])
    # as of a day before the repeal, the text stands; the add, before the capture, is no gap act
    r = store.get_section(con, "36-3608", as_of="2025-12-31")
    assert "repealed" not in _codes(r)


def test_an_acts_own_sunset_of_a_section_it_added_is_a_repeal():
    # 41-703.01: Laws 2022 ch. 314 sec. 5 adds it, sec. 6 repeals it "as added by this act" from 2026-07-01
    con = _mem()
    _snap(con, "41-703.01", 2025, "# 41-703.01. Competitive grant program\n\nA. ...", ts="20251011183822")
    act = _act(con, 2022, "314")
    _change(con, act, "5", "41-703.01", "add")
    _change(con, act, "6", "41-703.01", "repeal", basis="as added by this act", eff_date="2026-07-01", eff_kind="stated")
    c = _one(store.get_section(con, "41-703.01", as_of="2026-12-05"), "repealed")
    assert "Laws 2022, ch. 314" in c["text"] and "2026-07-01" in c["text"]
    assert "repealed" not in _codes(store.get_section(con, "41-703.01", as_of="2026-06-30"))


# 3. "probably unchanged" only where nothing says otherwise


def _gap_text(r: dict) -> str:
    return " | ".join(c["text"] for c in r["caveats"] if c["code"] == "snapshot_gap")


def test_no_probably_unchanged_where_the_history_ends_in_a_repeal():
    # 3-504: repealed by Laws 1992 ch. 354 from 1994-01-01, yet the 1997 snapshot holds it
    con = _mem()
    _snap(con, "3-504", 1997, "# 3-504. Definitions\n\nIn this article ...", ts="19980101000000")
    _change(con, _act(con, 1992, "354", "1994-01-01", "stated"), "1", "3-504", "repeal")
    r = store.get_section(con, "3-504", as_of="2026-12-05")
    assert "probably unchanged" not in _gap_text(r)
    assert "its history ends in a repeal (Laws 1992, ch. 354, effective 1994-01-01)" in _gap_text(r)
    assert "is not known" in _gap_text(r)


def test_no_probably_unchanged_beside_the_not_in_listing_caveat_and_a_title_99_percent_held_speaks():
    # 41-1311: last held in 2003; the 2026 compilation holds 1,480 of the 1,481 sections listed for title 41, so the
    # listing check had not fired and get_section said "probably unchanged"
    con = _mem()
    con.execute("INSERT INTO compilations (year) VALUES (2003)")
    _snap(con, "41-1311", 2003, "# 41-1311. Definitions\n\nIn this article ...", ts="20040101000000")
    con.executemany(
        "INSERT INTO coverage (compilation_year, title, archived, listed) VALUES (?, 41, ?, ?)",
        [(2003, 900, 1300), (2026, 1480, 1481)],
    )
    r = store.get_section(con, "41-1311", as_of="2026-12-05")
    text = _gap_text(r)
    assert "probably unchanged" not in text
    assert "holds 1480 of the 1481 sections azleg.gov listed for title 41" in text and "unless it is one of the 1" in text
    assert "the 2026 compilation, nearly complete for the title, lacks it" in text
    # a title held whole is said so, and preferred to an earlier year short of a few
    con.execute("UPDATE coverage SET archived = 1300 WHERE compilation_year = 2003")
    con.execute("INSERT INTO coverage (compilation_year, title, archived, listed) VALUES (2024, 41, 1400, 1400)")
    text = _gap_text(store.get_section(con, "41-1311", as_of="2026-12-05"))
    assert "The 2024 compilation holds every section azleg.gov listed for title 41" in text
    # under 99% the listing speaks for nothing, and with no act after the snapshot the text is probably unchanged
    con.execute("DELETE FROM coverage WHERE compilation_year IN (2024, 2026)")
    con.execute("UPDATE coverage SET archived = 1000 WHERE compilation_year = 2003")
    con.execute("INSERT INTO coverage (compilation_year, title, archived, listed) VALUES (2026, 41, 1460, 1481)")
    assert "probably unchanged" in _gap_text(store.get_section(con, "41-1311", as_of="2026-12-05"))


def test_the_live_compilations_shortfall_is_said_as_a_fact():
    # 28-3318 in 2026: 1,702 of 1,703 sections of title 28 archived; had said "still being crawled"
    con = _mem()
    _snap(con, "28-3318", 2026, "# 28-3318. Service of notice; definitions\n\nA. ...", source="live")
    con.execute("INSERT INTO coverage (compilation_year, title, archived, listed) VALUES (2026, 28, 1702, 1703)")
    c = _one(store.get_section(con, "28-3318"), "live_crawl_in_progress")
    assert c["text"] == "1 of the 1703 sections azleg.gov lists for title 28 were not archived in the 2026 compilation."


# 6. a scheduled repeal whose session-law section a later act repealed


def _council_repeal(con, sec: str, date: str, citation: str, edition: int) -> None:
    con.execute(
        "INSERT INTO delayed_repeals (number, kind, citation, et_seq, date, act_citation, subject, edition, source)"
        " VALUES (?, 'repeal', ?, 0, ?, ?, 'Fund', ?, 'Legislative Council, Statutory Delayed Repeals')",
        (sec, sec, date, citation, edition),
    )


def _session_law_change(con, act_id: int, act_section: str, action: str, year: int, chapter: str, section: str) -> None:
    con.execute(
        "INSERT INTO act_sections (act_id, act_section, action, confidence, target_year, target_session, target_chapter,"
        " target_section) VALUES (?, ?, ?, 'high', ?, 'regular', ?, ?)",
        (act_id, act_section, action, year, chapter, section),
    )


def test_a_repeal_of_the_repealing_provision_in_the_lists_own_year_undoes_it():
    # 26-107: Laws 2023 ch. 138 sec. 2 repeals it from 2028-07-01; Laws 2025 ch. 238 sec. 9 repealed that sec. 2. Council's
    # 2026 list reads the 2025 session (edition 2025) and still gives the repeal, which get_section had said stands
    con = _mem()
    _snap(con, "26-107", 2026, "# 26-107. Hazard mitigation revolving fund\n\nA. ...", source="live")
    _council_repeal(con, "26-107", "2028-07-01", "L23, Ch. 138, sec. 2", 2025)
    _session_law_change(con, _act(con, 2025, "238"), "9", "repeal", 2023, "138", "2")
    c = _one(store.get_section(con, "26-107", as_of="2026-12-05"), "scheduled_repeal")
    assert "but Laws 2025, ch. 238 repealed that provision" in c["text"]
    # a repeal a later amendment outlives was of one version (Laws 2008 ch. 243 sec. 6: repealed in 2013 and 2019 in
    # versions, amended by Laws 2026 ch. 134): the repeal stands, and the amendment may have moved its date
    _snap(con, "41-608.04", 2026, "# 41-608.04. Military family relief fund\n\nA. ...", source="live")
    _council_repeal(con, "41-608.04", "2027-01-01", "L08, Ch. 243, sec. 6, as amended by L12, Ch. 281, sec. 2", 2025)
    _session_law_change(con, _act(con, 2013, "168"), "6", "repeal", 2008, "243", "6")
    _session_law_change(con, _act(con, 2019, "279"), "1", "repeal", 2008, "243", "6")
    _session_law_change(con, _act(con, 2026, "134"), "9", "amend", 2008, "243", "6")
    c = _one(store.get_section(con, "41-608.04", as_of="2026-12-05"), "scheduled_repeal")
    assert "list gives 41-608.04 as repealed effective 2027-01-01" in c["text"] and "repealed that provision" not in c["text"]
    assert c["changed_since"] == ["Laws 2026, ch. 134"]


# (c) a renumber after the snapshot


def test_a_renumber_after_the_snapshot_names_the_new_number():
    # 26-113: renumbered 26-104 by Laws 2015 ch. 208; get_section returned the 2003 text with only "the text as of 2026
    # is not known"
    con = _mem()
    _snap(con, "26-113", 1997, "# 26-113. Duties\n\nA. ...", ts="19980101000000")
    _snap(con, "26-104", 2024, "# 26-104. Duties\n\nA. ...", ts="20250101000000")
    act = _act(con, 2015, "208", "2015-07-03")
    _change(con, act, "1", "26-113", "renumber", new_number="26-104")
    c = [c for c in store.get_section(con, "26-113", as_of="2026-12-05")["caveats"] if c.get("renumbered_to")]
    assert len(c) == 1 and c[0]["renumbered_to"] == "26-104"
    assert "Laws 2015, ch. 208 renumbered 26-113 as 26-104 effective 2015-07-03" in c[0]["text"]
    assert "the 2024 compilation holds: ask for 26-104" in c[0]["text"]
    # an act that renumbers the section and adds another under the old number: the number is reused, no caveat
    _change(con, act, "2", "26-113", "add")
    assert not [c for c in store.get_section(con, "26-113", as_of="2026-12-05")["caveats"] if c.get("renumbered_to")]


# (b) a repeal on a condition


def test_a_repeal_on_the_voters_approval_of_a_measure_they_approved_is_a_repeal():
    # 38-905.01: Laws 2017 ch. 163 sec. 20 repeals it, sec. 24 "do not become effective unless the Constitution of
    # Arizona is amended as prescribed in Senate concurrent resolution 1023, fifty-third legislature, first regular
    # session, by vote of the people"; SCR 1023 was Proposition 125, approved in 2018. get_section showed no repeal
    con = _mem()
    _snap(con, "38-905.01", 2003, "# 38-905.01. Definitions\n\nA. ...", ts="20040101000000")
    con.execute("INSERT INTO coverage (compilation_year, title, archived, listed) VALUES (2026, 38, 360, 360)")
    act = _act(con, 2017, "163", "2017-08-09")
    _change(con, act, "20", "38-905.01", "repeal", eff_kind="conditional", eff_clause="Section 38-885.01 ... do not become")
    con.execute(
        "INSERT INTO act_units (act_id, number, kind, heading, body_z) VALUES (?, '24', 'conditional', 'Conditional enactment', ?)",
        (
            act,
            index.z(
                "Sec. 24. Conditional enactment\n\nSection 38-885.01, Arizona Revised Statutes, as amended by this act, "
                "sections 38-905, 38-905.01, ... do not become effective unless the Constitution of Arizona is amended as "
                "prescribed in Senate concurrent resolution 1023, fifty-third legislature, first regular session, by vote "
                "of the people at the next general election."
            ),
        ),
    )
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, measure_year, measure_number)"
        " VALUES (9001, 's2017', 2017, 'resolution', 'SCR-1023', 'r1', 2019, 125)"
    )
    con.execute(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, passed)"
        " VALUES ('s2019', 2019, 125, '2018 General', 1130219, 1055201, 1)"
    )
    r = store.get_section(con, "38-905.01", as_of="2026-12-05")
    c = _one(r, "repealed")
    assert "repealed 38-905.01 on a condition met when the voters approved Proposition 125 (2018 General)" in c["text"]
    assert c["confirmed_by"] == [2026]
    # rejected: no repeal, and no doubt about it
    con.execute("UPDATE ballot_measures SET passed = 0")
    r = store.get_section(con, "38-905.01", as_of="2026-12-05")
    assert "repealed" not in _codes(r) and "effective_uncertain" not in _codes(r)
    # a condition the index cannot decide: said so
    con.execute("DELETE FROM act_units")
    c = _one(store.get_section(con, "38-905.01", as_of="2026-12-05"), "effective_uncertain")
    assert "only on a condition" in c["text"] and "may have been repealed" in c["text"]


# (a) a session law whose effective date a later act amended


def test_a_later_act_amending_the_effective_date_section_is_said():
    # 41-1712: Laws 2022 ch. 311 sec. 3, dated 2025-07-01 by sec. 10; Laws 2024 ch. 213 sec. 7 and Laws 2026 ch. 130
    # sec. 15 amended sec. 10 (the 2026 compilation prints "Eff. 7/1/27"). The new date is not read; it is said
    con = _mem()
    _snap(con, "41-1712", 2026, "# 41-1712. Organization\n\n(L03, Ch. 263, sec. 46. Eff. until 7/1/27)\n\nA. ...", source="live")
    act = _act(con, 2022, "311")
    _change(con, act, "3", "41-1712", "amend", eff_date="2025-07-01", eff_kind="stated")
    con.execute(
        "INSERT INTO act_units (act_id, number, kind, heading) VALUES (?, '10', 'effective_date', 'Effective date')", (act,)
    )
    for year, chapter, sec in ((2024, "213", "7"), (2026, "130", "15")):
        con.execute(
            "INSERT INTO act_sections (act_id, act_section, action, confidence, target_year, target_session, target_chapter,"
            " target_section, target_act_id) VALUES (?, ?, 'amend', 'high', 2022, 'regular', '311', '10', ?)",
            (_act(con, year, chapter), sec, act),
        )
    c = _one(store.get_section(con, "41-1712", as_of="2026-12-05"), "effective_uncertain")
    assert "Laws 2024, ch. 213, Laws 2026, ch. 130 amended the effective-date section of Laws 2022, ch. 311" in c["text"]
    assert "may not be the one in force" in c["text"]
    h = store.get_section_history(con, "41-1712")
    [e] = [e for e in h["result"]["events"] if e["chapter"] == "311"]
    assert e["effective_date_amended_by"] == ["Laws 2024, ch. 213", "Laws 2026, ch. 130"]
    assert "may not be the one in force" in " ".join(x["text"] for x in h["caveats"] if x["code"] == "effective_uncertain")
    # an amendment of another section of the act is not one of its date
    con.execute("UPDATE act_sections SET target_section = '9' WHERE target_section = '10'")
    assert "effective_uncertain" not in _codes(store.get_section(con, "41-1712", as_of="2026-12-05"))


# 5. a repeal "as amended by this act" of the act's only change of the section


def test_an_acts_own_sunset_of_a_section_it_amended_is_a_repeal():
    # 15-951: Laws 2022 ch. 285 sec. 6 amends it from the general date (sec. 13 excepts it from the act's 2023 date),
    # sec. 7 repeals it "as amended by this act" from 2023-07-01; the 2024 and 2026 compilations lack it
    con = _mem()
    _snap(con, "15-951", 2020, "# 15-951. District additional assistance\n\nA. ...", ts="20210101000000")
    con.executemany(
        "INSERT INTO coverage (compilation_year, title, archived, listed) VALUES (?, 15, ?, ?)",
        [(2024, 840, 841), (2026, 845, 845)],
    )
    act = _act(con, 2022, "285", "2023-07-01", "stated")
    _change(con, act, "6", "15-951", "amend", eff_date="2022-09-24", eff_kind="general")
    _change(con, act, "7", "15-951", "repeal", basis="as amended by this act", eff_date="2023-07-01", eff_kind="stated")
    c = _one(store.get_section(con, "15-951", as_of="2026-12-05"), "repealed")
    assert "Laws 2022, ch. 285 repealed 15-951 effective 2023-07-01" in c["text"] and c["confirmed_by"] == [2024, 2026]
    # a repeal of the version as amended by this act, where the act also made another version, is one version's end
    _change(con, act, "8", "15-951", "amend", eff_date="2023-07-01", eff_kind="stated")
    assert "repealed" not in _codes(store.get_section(con, "15-951", as_of="2026-12-05"))
