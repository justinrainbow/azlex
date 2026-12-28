"""On the built index: what the last release told a user about a change's date is not dropped unnoticed.

- Every change data/review/date_settlements_held.tsv names is a released date believed wrong and NOT applied: this
  release must serve it exactly as the last release did (day, kind, uncertain mark, never-took-effect mark), or, where
  the fixture's may_differ says why, with an uncertain mark this release adds and nothing else changed. The fixture
  holds the last release's served values (tests/fixtures/served_release/held_changes.tsv). A held row that this
  release's rules would serve otherwise fails here: it moves to the settlement file or the rule is fixed.
- Every change the last release served uncertain keeps the mark, on as many of its events as the release marked,
  unless the fixture (tests/fixtures/served_release/released_uncertain.tsv) names why it may lose it; a change this
  index no longer serves under the release's key fails too, unless the fixture says where it went or why it is gone.
  The causes are derived from the two indexes. Those marked "same day" were each read against the acts' words, by
  machine, for this release; those marked "day moved" are the moves the release notes count, not read for this list.

The fixtures come from the last release's own served histories (v2026.12.10 with azlex-mcp 0.2.0). Each test checks
the fixture's size and how many of its changes it compared, so an empty fixture or an index serving nothing fails.
With AZLEX_DB naming an index that does not exist they fail; they skip only where no index was named and none is
built."""

import csv
import os
from collections import defaultdict
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DB = Path(os.environ.get("AZLEX_DB") or ROOT / "dist" / "azlex.sqlite")
FIX = ROOT / "tests" / "fixtures" / "served_release"
KEY = ("year", "session_slug", "chapter", "act_section", "action", "section", "new_number")
HELD_CHANGES, RELEASED_DOUBTS = 118, 3997  # the fixtures' sizes: changing them means making the fixtures again
GONE = ("no longer served", "under a new key")  # may_drop causes for a change not served under the release's key


def _need_index() -> None:
    if not DB.exists():
        if os.environ.get("AZLEX_DB"):
            pytest.fail(f"AZLEX_DB names {DB}, which does not exist: these checks did not run")
        pytest.skip("no built index")


def _fixture(name: str) -> dict[tuple[str, ...], list[dict[str, str]]]:
    lines = [x for x in (FIX / name).read_text().splitlines() if x and not x.startswith("#")]
    out: dict[tuple[str, ...], list[dict[str, str]]] = defaultdict(list)
    for r in csv.DictReader(lines, delimiter="\t"):
        out[tuple(r[k] for k in KEY)].append(r)
    return out


def _served(sections: set[str]) -> dict[tuple[str, ...], set[tuple[str, str, str, str]]]:
    """(key) -> {(effective, kind, uncertain, never)} as this index serves each change of these sections."""
    from azlex_mcp import store

    con = store.open_db(DB)
    out: dict[tuple[str, ...], set[tuple[str, str, str, str]]] = defaultdict(set)
    for sec in sorted(sections):
        res = store.get_section_history(con, sec)["result"] or {}
        events = list(res.get("events") or [])
        for era in res.get("reused_number_eras") or []:
            events += era.get("events") or []
        earlier = res.get("earlier_section_with_this_number")
        if isinstance(earlier, dict):
            events += earlier.get("events") or []
        for e in events:
            if e.get("action") == "mention":
                continue
            key = (str(e.get("year")), str(e.get("session_slug")), str(e.get("chapter")), str(e.get("act_section") or "-"),
                   str(e.get("action")), sec, str(e.get("new_number") or ""))  # fmt: skip
            never = e.get("never_took_effect") or e.get("condition_failed")
            out[key].add((e.get("effective") or "", e.get("effective_kind") or "", str(int(e.get("uncertain") or 0)),
                          str(int(bool(never)))))  # fmt: skip
    return out


def _label(k: tuple[str, ...]) -> str:
    return f"Laws {k[0]}, ch. {k[2]}, sec. {k[3]} ({k[4]} {k[5]}, {k[1]})"


@pytest.mark.dist
def test_every_held_change_is_served_as_the_last_release_served_it():
    _need_index()
    held = _fixture("held_changes.tsv")
    assert len(held) == HELD_CHANGES
    served = _served({k[5] for k in held})
    bad, compared = [], 0
    for k, rows in sorted(held.items()):
        want = {(r["effective"], r["kind"], r["uncertain"], r["never"]) for r in rows}
        got = served.get(k)
        compared += got is not None
        if got != want and rows[0]["may_differ"] and got:  # only a doubt this release adds, the day and kind kept
            if {(x[0], x[1], x[3]) for x in got} == {(x[0], x[1], x[3]) for x in want} and all(x[2] == "1" for x in got):
                continue
        if got != want:
            bad.append(f"{_label(k)}: the release served {sorted(want)}, this index {sorted(got or [])}")
    assert not bad, f"{len(bad)} held changes served otherwise than released:\n" + "\n".join(bad[:30])
    assert compared == HELD_CHANGES


@pytest.mark.dist
def test_a_released_doubt_is_dropped_only_where_the_list_says_why():
    _need_index()
    unc = _fixture("released_uncertain.tsv")
    assert len(unc) == RELEASED_DOUBTS
    served = _served({k[5] for k in unc})
    bad, compared = [], 0
    for k, rows in sorted(unc.items()):
        got = served.get(k)
        why = rows[0]["may_drop"]
        if got is None:
            if not why.startswith(GONE):
                bad.append(f"{_label(k)}: the release served it uncertain; this index does not serve it under that key")
            continue
        compared += 1
        if sum(x[2] == "1" for x in got) >= sum(r["uncertain"] == "1" for r in rows):
            continue  # every event the release marked is still marked
        if not why:
            bad.append(
                f"{_label(k)}: the release served {sorted({r['effective'] for r in rows})} uncertain, this index {sorted(got)}"
            )
    assert not bad, f"{len(bad)} released doubts dropped with no reason listed:\n" + "\n".join(bad[:30])
    assert compared == RELEASED_DOUBTS - sum(1 for rows in unc.values() if rows[0]["may_drop"].startswith(GONE))
