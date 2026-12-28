"""On the built index: no change is served with a day while a later act's repeal that names it is in force before that
day, unless the history marks it never taken effect. "Names it": the repeal of a section "as amended by" (or "as added
by") the change's act and section, or the repeal of the act section making the change, or of the whole act.

A repeal in force on the change's own day is not counted: the legislature repeals one version and another takes its
place that day (blending), and which stands is read case by case.

Known failures: every change data/review/date_settlements_held.tsv names (released errors this release does not move,
read by machine and held for the next release's rules), and the changes listed by name in KNOWN."""

import os
import re
import sqlite3
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DB = Path(os.environ.get("AZLEX_DB") or ROOT / "dist" / "azlex.sqlite")

# (year, chapter, act section, section): a change this test finds that no rule or settlement yet marks, each with why
KNOWN: dict[tuple[int, str, str, str], str] = {
    (1973, "131", "1", "15-442"): (
        "the repealing section, Laws 1974, 1st S.S., ch. 3, sec. 7, is effective from and after June 30, 1974 (its sec. 71 B),"
        " the change's own day"
    ),
    (1992, "299", "37", "49-480"): (
        "sec. 37's amendment takes the general date (September 30, 1992), not sec. 68's September 1, 1993; the repeal by"
        " Laws 1993, ch. 77, sec. 26 comes after it"
    ),
    (1998, "241", "16", "41-821"): (
        "the repeal's words (Laws 1999, ch. 208, sec. 2) and the 1999 and 2000 compilations, which print this text, disagree;"
        " served with its day, marked uncertain, until that is settled"
    ),
    (1997, "219", "55", "46-441"): (
        "Laws 1998, ch. 241, sec. 25 repealed this version on August 21, 1998, before its October 1, 1998; served with its"
        " day, marked uncertain by a settlement row, until whether it took effect is settled"
    ),
    (1992, "299", "32", "49-455"): (
        "Laws 1993, ch. 77, sec. 25 repealed this version on July 17, 1993, before its September 1, 1993, folding its"
        " text into the ch. 291 version; served with its day, marked uncertain by a settlement row, until that is settled"
    ),
    (1997, "1", "218", "28-3396"): (
        "the repealing section, Laws 1997, ch. 79, sec. 31, was itself repealed by Laws 1997, ch. 290, sec. 8 A"
        ' "effective retroactively to April 10, 1997", its own day'
    ),
    (2005, "78", "2", "5-323"): (
        'the repealing section, Laws 2005, ch. 318, sec. 6, is effective "only if, and on the date that, Laws 2005, chapter'
        " 78 becomes effective\" (its sec. 13): the change's own day"
    ),
    (2008, "243", "6", "41-608.04"): (
        "Laws 2013, ch. 168, sec. 6 repealed only the version of this delayed repeal amended by Laws 2012, ch. 241,"
        " sec. 8; the version amended by Laws 2012, ch. 281, sec. 2 stands and later acts move its day"
    ),
}

HELD = ROOT / "data" / "review" / "date_settlements_held.tsv"


def _held() -> set[tuple[int, str, str, str]]:
    """The changes the held file names; a row naming every change of an act section (``*``) gives that act section."""
    if not HELD.exists():
        return set()
    lines = [x for x in HELD.read_text().splitlines() if x and not x.startswith("#")][1:]
    return {(int(c[0]), c[2], c[3], c[4]) for c in (x.split("\t") for x in lines)}


_CITE = re.compile(
    r"as\s+(?:amended|added)\s+by\s+Laws\s+(\d{4}),\s*(?:[a-z\- ]+?session,\s*)?chapter\s+(\w+),\s*sections?\s+([\d ,and]+)", re.I
)


def _candidates(con: sqlite3.Connection) -> dict[tuple[int, str, str, str], tuple[str, str]]:
    """(year, chapter, act section, section) -> (the repeal's day, the change's day), for each change with a day a
    later repeal names in force before it."""
    out: dict[tuple[int, str, str, str], tuple[str, str]] = {}
    changes: dict[tuple[int, str, str, str], str] = {}
    for y, ch, asec, sec, day in con.execute(
        "SELECT a.year, a.chapter, s.act_section, s.section, COALESCE(s.eff_date, a.effective_date) FROM act_sections s"
        " JOIN acts a ON a.id = s.act_id WHERE s.section IS NOT NULL AND s.action NOT IN ('mention', 'repeal')"
        " AND a.session_slug LIKE '%-regular-session'"  # a regular session's act is cited by year and chapter alone
    ):
        if day:
            changes[(y, str(ch), str(asec), sec)] = max(day, changes.get((y, str(ch), str(asec), sec), ""))
    for sec, basis, rday, ry, rch in con.execute(
        "SELECT s.section, s.basis, COALESCE(s.eff_date, a.effective_date), a.year, a.chapter FROM act_sections s"
        " JOIN acts a ON a.id = s.act_id WHERE s.action = 'repeal' AND s.basis LIKE '%as %ed by Laws%'"
    ):
        for y, ch, secs in _CITE.findall(basis or ""):
            if (int(y), ch) == (ry, str(rch)):
                continue
            for n in re.findall(r"\d+", secs):
                day = changes.get((int(y), ch, n, sec))
                if day and rday and rday < day:
                    out[(int(y), ch, n, sec)] = (rday, day)
    for y, ch, asec, sec, day, rday in con.execute(
        "SELECT a.year, a.chapter, s.act_section, s.section, COALESCE(s.eff_date, a.effective_date),"
        " COALESCE(r.eff_date, ra.effective_date) FROM act_sections r JOIN acts ra ON ra.id = r.act_id"
        " JOIN act_sections s ON s.act_id = r.target_act_id AND (r.target_section IS NULL OR s.act_section = r.target_section)"
        " JOIN acts a ON a.id = s.act_id WHERE r.action = 'repeal' AND r.target_kind = 'session_law'"
        " AND COALESCE(ra.effective_kind, '') NOT IN ('rejected', 'not_on_ballot') AND s.section IS NOT NULL"
        " AND s.action != 'mention' AND ra.id != a.id"
    ):
        if day and rday and rday < day:
            out[(y, str(ch), str(asec), sec)] = (rday, day)
    return out


@pytest.mark.dist
def test_no_change_is_served_with_a_day_after_a_repeal_naming_it():
    if not DB.exists():
        pytest.skip("no built index")
    from azlex_mcp import server

    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    cands = _candidates(con)
    held = _held()
    server.configure(str(DB))
    bad = []
    for (y, ch, asec, sec), (rday, day) in sorted(cands.items()):
        result = server.get_section_history(sec)["result"] or {}
        events = list(result.get("events") or [])
        for era in result.get("reused_number_eras") or []:
            events += era.get("events") or []
        mine = [
            e
            for e in events
            if e.get("year") == y
            and str(e.get("chapter")) == ch
            and str(e.get("act_section")) == asec
            and e.get("action") != "mention"
        ]
        settled = ("never_took_effect", "condition_failed", "cancellation_unsettled")  # the last: marked uncertain, with why
        if not mine or any(any(e.get(k) for k in settled) or not e.get("effective") for e in mine):
            continue
        if (y, ch, asec, sec) not in KNOWN and not {(y, ch, asec, sec), (y, ch, asec, "*")} & held:
            bad.append(
                f"Laws {y}, ch. {ch}, sec. {asec} ({sec}): served {mine[0]['effective']}, a repeal naming it in force {rday}"
            )
    assert not bad, f"{len(bad)} changes served with a day a repeal took away:\n" + "\n".join(bad)


@pytest.mark.dist
def test_every_settlement_row_names_a_change_of_the_built_index_and_none_a_reviewed_one():
    """A row that names no change, or one a person reviewed against the page, is applied to nothing: the build only
    logs it. Here it fails."""
    if not DB.exists():
        pytest.skip("no built index")
    from azlex_tools.session_laws import date_settlements
    from azlex_tools.session_laws.reviewed import BASIS

    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    unmatched, reviewed = [], []
    for row in date_settlements.load():
        found = date_settlements.match(con, row)
        if not found:
            unmatched.append(row["n"])
        for rid, _ in found:
            if (con.execute("SELECT basis FROM act_sections WHERE id = ?", (rid,)).fetchone()[0] or "").startswith(BASIS):
                reviewed.append(row["n"])
    assert (unmatched, reviewed) == ([], []), f"lines unmatched {unmatched}, on a reviewed change {reviewed}"


@pytest.mark.dist
def test_every_settlement_row_reaches_a_user_of_the_history_in_its_own_words():
    """A settlement row that gives a day, notes it or leaves it unsure is read in a caveat of the section's history,
    word for word after the served lead-in, not only in an event's basis; a never-in-force row in the never_took_effect
    caveat."""
    if not DB.exists():
        pytest.skip("no built index")
    from azlex_mcp import store
    from azlex_tools.session_laws import date_settlements

    con = store.open_db(DB)
    missing = []
    for row in date_settlements.load():
        sections = [s for _, s in date_settlements.match(con, row)] if row["section"] == "*" else [row["section"]]
        if None in sections:  # the repeal of a title, chapter or article: the sections whose history shows the repeal
            title = con.execute(
                "SELECT s.scope_title FROM act_sections s WHERE s.id IN (%s) AND s.section IS NULL"
                % ",".join(str(i) for i, _ in date_settlements.match(con, row))
            ).fetchone()[0]
            key = (int(row["year"]), row["chapter"], row["act_section"], row["action"])
            reached = [
                sec
                for (sec,) in con.execute("SELECT section FROM sections WHERE section LIKE ?", (f"{title}-%",))
                if any(
                    (e.get("year"), str(e.get("chapter")), str(e.get("act_section")), e.get("action")) == key
                    for e in store.get_section_history(con, sec)["result"]["events"]
                )
            ]
            if not reached:
                missing.append(f"line {row['n']}: no section's history shows the repeal")
            sections = [s for s in sections if s is not None] + reached
        for sec in dict.fromkeys(sections):
            caveats = store.get_section_history(con, sec)["caveats"]
            if row["settlement"] == "never in force":
                ok = any(c["code"] == "never_took_effect" for c in caveats)
            else:
                words = " ".join(row["words"].split())
                lead = store._settled_lead(row["settled_by"])
                ok = any(f"{lead}: {words}" in c["text"] for c in caveats if c["code"] in ("date_settled", "effective_uncertain"))
            if not ok:
                missing.append(f"line {row['n']} {sec}")
    assert not missing, f"{len(missing)} rows not in a caveat: {missing[:20]}"


@pytest.mark.dist
def test_a_change_left_unsure_in_words_of_its_own_is_served_unsure_and_a_settled_one_sure():
    """A row carrying the build's unread-amendment note, or a settlement row's words with the uncertain mark, is unsure
    in the index and served unsure, whatever condition the server settles; a row with no mark whose day comes from the
    amending act itself has no caveat that that act may have moved its day: a settlement row's day, read from the act's
    words as amended, and a day a later act gives these sections by name ("effective date from sec. 11 of Laws 1995,
    ch. 1, which dates these sections of this act")."""
    if not DB.exists():
        pytest.skip("no built index")
    from azlex_mcp import store

    con = store.open_db(DB)
    rows = con.execute(
        "SELECT s.section, a.year, a.chapter, s.act_section, s.action, s.eff_uncertain, s.basis FROM act_sections s"
        " JOIN acts a ON a.id = s.act_id WHERE s.section IS NOT NULL AND (s.basis LIKE '%could not be read in full%'"
        " OR s.basis LIKE '%effective date settled by reading%' OR s.basis LIKE '%which dates these sections of this act%')"
    ).fetchall()
    bad = []
    for sec, year, chapter, asec, action, unsure, basis in rows:
        unread = bool(store._UNREAD_NOTE.search(basis or ""))
        if unread and not unsure:
            bad.append(f"{sec} Laws {year} ch. {chapter} sec. {asec}: the note, and no mark in the index")
        h = store.get_section_history(con, sec)
        mine = [
            e
            for e in h["result"]["events"]
            if (e.get("year"), str(e.get("chapter")), str(e.get("act_section")), e.get("action")) == (year, chapter, asec, action)
        ]
        for e in mine:
            if e.get("never_took_effect") or e.get("condition_failed"):
                continue
            if unsure and (unread or store._SETTLED_NOTE.search(basis or "")) and not e.get("uncertain"):
                bad.append(f"{sec} Laws {year} ch. {chapter} sec. {asec}: unsure in the index, served sure")
            if not unsure and not unread:
                label = store._act_label(con, {"id": e.get("act_id"), **e})
                moved = [
                    c["text"].split(f" amended the effective-date section of {label}")[0]
                    for c in h["caveats"]
                    if c["code"] == "effective_uncertain" and f"amended the effective-date section of {label}" in c["text"]
                ]
                named = [m.group("act") for m in store._NAMED_DATING.finditer(basis or "")]
                if store._SETTLED_NOTE.search(basis or "") and moved:
                    bad.append(f"{sec} Laws {year} ch. {chapter} sec. {asec}: a settled day, and the date-moved caveat")
                for act in named:
                    if any(re.search(rf"(?:^|; |, ){re.escape(act)}(?!\d)", m) for m in moved):
                        bad.append(
                            f"{sec} Laws {year} ch. {chapter} sec. {asec}: dated by {act} by name, and the caveat that it moved"
                        )
    assert not bad, f"{len(bad)}:\n" + "\n".join(bad[:30])


@pytest.mark.dist
def test_an_amendment_whose_section_was_repealed_first_says_so():
    """An amendment a settlement row serves as never in force because a later act repealed the section itself before
    the amendment's day is not said to have been repealed: the section was, first (25-320.01). An add, or a repeal
    naming the version the change made, keeps the sentence that the change was repealed."""
    if not DB.exists():
        pytest.skip("no built index")
    from azlex_mcp import store

    con = store.open_db(DB)

    def texts(sec: str) -> list[str]:
        return [c["text"] for c in store.get_section_history(con, sec)["caveats"] if c["code"] == "never_took_effect"]

    assert (
        "Laws 1997, ch. 1 (SB1009), sec. 47 would have amended 25-320.01 from October 1, 1997, but Laws 1997, ch. 219"
        " (SB1410), sec. 9 repealed the section first, effective July 21, 1997; the amendment never took effect."
    ) in texts("25-320.01")
    assert any(t.startswith("Laws 2003, ch. 212 (SB1351), sec. 5 (add, ") and " was repealed by " in t for t in texts("14-1404"))
    assert any(" (amend, to take effect August 17, 1999) was repealed by " in t for t in texts("38-431.08"))
