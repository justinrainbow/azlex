"""Served histories, read for shapes that cannot both hold (the sweep of 2026-12-13), on the built index.

A section served as repealed and then amended, with no add (or renumbering into it) between, did not exist, as served,
when it was amended. The last release served 359 such pairs (section, repealing act, amending act) in 330 sections; this
one serves 249 in 232, each listed with its class in tests/fixtures/served_shapes/repeal_then_amend_known.tsv: a pair not
listed fails, and so does a listed pair the index no longer serves, so that the list follows the fixes.

The other shapes the sweep found are pinned elsewhere: a sure day beside a caveat doubting it, and an unsure note with
no mark (test_never_in_force_dist: a change left unsure in words of its own); a settlement row's words in no caveat
(test_never_in_force_dist: every settlement row reaches a user); a day after a repeal naming the change
(test_never_in_force_dist: no change is served with a day after a repeal naming it)."""

import csv
import os
import re
import sqlite3
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DB = Path(os.environ.get("AZLEX_DB") or ROOT / "dist" / "azlex.sqlite")
KNOWN = ROOT / "tests" / "fixtures" / "served_shapes" / "repeal_then_amend_known.tsv"
VERSION = re.compile(r"(?:^|; )(?:the version )?as (?:amended|added) by (?:Laws \d{4}|section \d+ of this act)")

pytestmark = pytest.mark.dist


def _at_risk(con: sqlite3.Connection) -> list[str]:
    """Every section an amendment is served on: a pair needs one. A narrower filter (amended sections a section, chapter
    or title repeal could reach) left out an article's repeal on sections with no compilation row (12-292 to 12-295)."""
    return [s for (s,) in con.execute("SELECT DISTINCT section FROM events WHERE action = 'amend' ORDER BY section")]


def repeal_then_amend(history: dict, sec: str) -> list[tuple]:
    """(section, repealing act year, chapter, act section, amending act year, chapter, act section) for each whole-section
    repeal the history serves, in the order it serves them, with an amendment of a later day after it and no add or
    renumbering into the section between."""
    res = history.get("result")
    if not isinstance(res, dict):
        return []
    out = []
    for group in [res.get("events", [])] + [era.get("events", []) for era in res.get("reused_number_eras") or []]:
        evs = [e for e in group if e.get("action") in ("add", "amend", "repeal", "renumber", "renumber_in")]
        for i, e in enumerate(evs):
            day = e.get("effective") or ""
            if e["action"] != "repeal" or not day or e.get("never_took_effect") or VERSION.search(e.get("basis") or ""):
                continue
            for x in evs[i + 1 :]:
                if x.get("never_took_effect"):
                    continue
                if x["action"] in ("add", "renumber_in"):
                    break
                if x["action"] == "amend" and (x.get("effective") or "") > day:
                    out.append(
                        (
                            sec,
                            e["year"],
                            str(e["chapter"]),
                            str(e["act_section"]),
                            x["year"],
                            str(x["chapter"]),
                            str(x["act_section"]),
                        )
                    )
                    break
    return out


@pytest.fixture(scope="module")
def found() -> list[tuple]:
    if not DB.exists():
        pytest.skip("no built index")
    from azlex_mcp import store

    con = store.open_db(DB)
    out = []
    for sec in _at_risk(con):
        out += repeal_then_amend(store.get_section_history(con, sec), sec)
    return out


def _known() -> set[tuple]:
    with open(KNOWN) as f:
        return {tuple(r[:7]) for r in csv.reader((ln for ln in f if not ln.startswith("#")), delimiter="\t")}


def test_every_repeal_served_before_an_amendment_with_no_add_is_a_known_one(found):
    new = sorted({tuple(map(str, x)) for x in found} - _known())
    assert not new, f"{len(new)} not in the known list: {new[:20]}"


def test_every_known_repeal_before_an_amendment_is_still_served(found):
    gone = sorted(_known() - {tuple(map(str, x)) for x in found})
    assert not gone, f"{len(gone)} no longer served: remove them from the known list: {gone[:20]}"
