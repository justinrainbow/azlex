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
