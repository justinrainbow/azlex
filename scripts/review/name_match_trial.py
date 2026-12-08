"""Trial of the session-scoped name matcher (``azlex_tools.people.name_match``) against the list matcher the build
uses (``azlex_tools.people.azlibrary.match``, reported in data/review/azlibrary_names_2026-11-25.md): a review report
only, no data changed.

Measured on persons (the index's persons table), each taking the library id its roster entries agree on:

- the persons the list matcher ties one to one: how many the session matcher ties to the same id (the regression);
- the persons matching no list name (92): how many it ties, and how many to an id the names report proposes;
- the possible splits (one list name, several persons): how many it would join (every person to that id);
- every disagreement, and the near and elimination matches it accepted, for a human to judge.

    uv run python scripts/review/name_match_trial.py "$AZLEX_DOWNLOADS/people" --db dist/azlex.sqlite
"""

from __future__ import annotations

import argparse
import collections
import sqlite3
import sys
from pathlib import Path

from azlex_tools.people import azlibrary as A
from azlex_tools.people import name_match as N

sys.path.insert(0, str(Path(__file__).resolve().parent))
import azlibrary_names as NS  # noqa: E402

OUT = Path("data/review/name_match_trial_2026-11-27.md")


def baseline(con: sqlite3.Connection, res: dict) -> dict:
    """The names report's classes, as azlibrary_names.report computes them: one to one, unmatched (with the ids the
    report proposes for each: a near list name, an evident reparse, a wife's surname), and the possible splits."""
    ents, by_pid, persons, lib, cands, got = (res[k] for k in ("ents", "by_pid", "persons", "lib", "cands", "got"))
    best = {pid: min(cands[pid].values(), default=9) for pid in persons}
    matched = {pid for pid in persons if pid in got or best[pid] <= 1}
    unmatched = sorted(set(persons) - matched)
    proposals: dict[int, tuple[str, set[int]]] = {}
    for pid in unmatched:
        names_ = sorted({n for i in by_pid[pid] for n in ents[i]["names"]})
        near = {lid for lid, lv in cands[pid].items() if lv == 2}
        evident = {lid for n in names_ for lid in NS.reparsed(n, res["by_key"])}
        same_sur = {lid for i in by_pid[pid] for k in A.surname_keys(ents[i]) for lid, _ in res["by_key"].get(k, [])}
        if near:
            proposals[pid] = ("near list name", near)
        elif evident:
            proposals[pid] = ("parser misread", evident)
        elif any(NS.junk(n) for n in names_):
            proposals[pid] = ("not a name", set())
        elif any(ents[i].get("mrs") for i in by_pid[pid]) and same_sur:
            proposals[pid] = ("wife", same_sur)
        else:
            proposals[pid] = ("no candidate", set())
    claimants = collections.defaultdict(set)
    for pid, cs in cands.items():
        for lid, lv in cs.items():
            if lv <= 1:
                claimants[lid].add(pid)
    for pid, lid in got.items():
        claimants[lid].add(pid)
    splits = {}
    for lid, ps in claimants.items():
        if len(ps) < 2:
            continue
        if not all({x for x, lv in cands[p].items() if lv <= 1} <= {lid} for p in ps):
            continue
        ps_ = sorted(ps, key=lambda p: persons[p]["first"])
        gaps = [persons[b]["first"] - persons[a]["last"] for a, b in zip(ps_, ps_[1:])]
        if any(cands[q].get(lid, 0) == 1 for q in ps_) and max(gaps) > 10:
            continue  # a weak split
        splits[lid] = ps_
    return {"got": got, "unmatched": unmatched, "proposals": proposals, "splits": splits}


def person_ids(res: dict, matches: list[N.Match]) -> dict[int, tuple[int | None, set[int], list[int]]]:
    """pid -> (the id its matched entries agree on, or None; every id they give; the entry indexes)."""
    out = {}
    for pid, idx in res["by_pid"].items():
        ids = {matches[i].library_id for i in idx if matches[i].library_id is not None}
        out[pid] = (next(iter(ids)) if len(ids) == 1 else None, ids, idx)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("folder", type=Path, help="the saved pages, <library_id>.html")
    ap.add_argument("--db", type=Path, default=Path("dist/azlex.sqlite"))
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args()
    con = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
    rows = A.read_export()
    res = A.match(con, rows, A.load())
    base = baseline(con, res)
    gaz = N.load_gazetteer(a.folder, rows)
    ents = res["ents"]
    matches = N.match_all(ents, gaz)
    per = person_ids(res, matches)
    a.out.write_text(report(res, base, gaz, ents, matches, per, a.db), encoding="utf-8")
    print(f"{a.out}")


def report(res, base, gaz, ents, matches, per, db) -> str:
    persons, lib = res["persons"], res["lib"]
    w: list[str] = []
    p = w.append

    def pname(pid: int) -> str:
        q = persons[pid]
        return f"{q['key']} ({q['first']}-{q['last']})"

    def lname(lid: int | None) -> str:
        return f"{lib[lid]['raw']} ({lid})" if lid in lib else str(lid)

    def spell(pid: int) -> str:
        return "; ".join(sorted({n for i in res["by_pid"][pid] for n in ents[i]["names"]}))[:120]

    levels = collections.Counter(m.level or "unmatched" for m in matches)
    no_cand = sum(1 for m in matches if m.note == "no candidates")
    # 1. the one-to-one persons
    agree, differ, none_, conflict = [], [], [], []
    for pid, lid in base["got"].items():
        mine, ids, _ = per.get(pid, (None, set(), []))
        if mine == lid:
            agree.append(pid)
        elif len(ids) > 1:
            conflict.append((pid, lid, ids))
        elif mine is None:
            none_.append(pid)
        else:
            differ.append((pid, lid, mine))
    # 2. the unmatched persons
    um_hit, um_agree, um_other = [], [], []
    for pid in base["unmatched"]:
        mine, ids, _ = per.get(pid, (None, set(), []))
        if mine is None:
            continue
        um_hit.append(pid)
        kind, prop = base["proposals"][pid]
        (um_agree if mine in prop else um_other).append((pid, mine, kind, prop))
    um_noprop = [x for x in um_other if not x[3]]
    um_differ = [x for x in um_other if x[3]]
    # 3. splits
    joined, not_joined = [], []
    for lid, ps in base["splits"].items():
        got_ = [per.get(q, (None,))[0] for q in ps]
        (joined if all(g == lid for g in got_) else not_joined).append((lid, ps, got_))
    p("# The session-scoped name matcher: a trial, 2026-11-27")
    p("")
    p(
        "Written by `scripts/review/name_match_trial.py`: `azlex_tools.people.name_match` (each roster entry against the "
        "legislators whose State Library page lists that legislature and chamber) set beside the list matcher the build "
        f"uses (`azlex_tools.people.azlibrary.match`, the names report of 2026-11-25), on `{Path(db).name}` (read only). No data "
        "changed. The pages are the 1,717 saved 2026-11-25; the list is data/azlibrary/legislators_list_2026-11-25.tsv."
    )
    p("")
    p(f"Thresholds: near {N.NEAR}, margin {N.MARGIN}, elimination {N.ELIMINATION}; OCR confusions cost {N.CHEAP}.")
    p("")
    p("## Counts")
    p("")
    p(f"- roster entries (legislature, chamber, printed name): {len(ents)}; with no candidate (no page lists that "
      f"legislature and chamber): {no_cand}")  # fmt: skip
    p("- matched by level: " + ", ".join(f"{k} {levels[k]}" for k in (*N.LEVELS, "unmatched")))
    p(f"- persons the list matcher ties one to one: {len(base['got'])}")
    p(f"  - the session matcher agrees: {len(agree)} ({len(agree) / max(1, len(base['got'])):.1%})")
    p(f"  - ties none of the person's entries: {len(none_)}")
    p(f"  - ties another id: {len(differ)}")
    p(f"  - ties the person's entries to two or more ids: {len(conflict)}")
    p(f"- persons matching no list name: {len(base['unmatched'])}")
    p(f"  - the session matcher ties: {len(um_hit)}; to an id the names report proposes: {len(um_agree)}; where the "
      f"report proposes none: {len(um_noprop)}; to another than the report proposes: {len(um_differ)}")  # fmt: skip
    p(f"  - left unmatched: {len(base['unmatched']) - len(um_hit)}")
    p(f"- possible splits: {len(base['splits'])}; it would join (every person to the list name's id): {len(joined)}")
    p("")
    p("## Disagreements with the one-to-one persons")
    p("")
    p("| person | spellings | list matcher | session matcher | levels |")
    p("|---|---|---|---|---|")
    for pid, lid, mine in sorted(differ, key=lambda x: persons[x[0]]["first"]):
        lv = sorted({matches[i].level or "-" for i in per[pid][2]})
        p(f"| {pname(pid)} | {spell(pid)} | {lname(lid)} | {lname(mine)} | {', '.join(lv)} |")
    for pid, lid, ids in sorted(conflict, key=lambda x: persons[x[0]]["first"]):
        p(f"| {pname(pid)} | {spell(pid)} | {lname(lid)} | two ids: {', '.join(lname(x) for x in sorted(ids))} | |")
    p("")
    p("## One-to-one persons it leaves unmatched")
    p("")
    for pid in sorted(none_, key=lambda x: persons[x]["first"]):
        notes = sorted({matches[i].note for i in per[pid][2]})
        p(f"- {pname(pid)}: {spell(pid)}; list matcher {lname(base['got'][pid])}; {', '.join(notes)}")
    p("")
    p("## The unmatched persons it ties")
    p("")
    p("| person | spellings | session matcher | level | the names report's proposal |")
    p("|---|---|---|---|---|")
    for pid, mine, kind, prop in sorted(um_agree + um_other, key=lambda x: persons[x[0]]["first"]):
        lv = sorted({matches[i].level or "-" for i in per[pid][2]} - {"-"})
        verdict = "agrees" if mine in prop else "differs" if prop else "no proposal"
        p(f"| {pname(pid)} | {spell(pid)} | {lname(mine)} | {', '.join(lv)} | {kind}: "
          f"{', '.join(lname(x) for x in sorted(prop)) or '-'} ({verdict}) |")  # fmt: skip
    p("")
    p("## The unmatched persons it leaves unmatched")
    p("")
    for pid in base["unmatched"]:
        if pid not in um_hit:
            notes = sorted({matches[i].note for i in per[pid][2]})
            kind, prop = base["proposals"][pid]
            p(f"- {pname(pid)}: {spell(pid)}; {', '.join(notes)}; the report: {kind}")
    p("")
    p("## Possible splits")
    p("")
    for lid, ps, got_ in sorted(joined + not_joined, key=lambda x: lib[x[0]]["raw"]):
        mark = "joined" if all(g == lid for g in got_) else "not joined"
        p(f"- {lname(lid)}: {mark}: " + "; ".join(f"{pname(q)} -> {lname(g) if g else 'none'}" for q, g in zip(ps, got_)))
    p("")
    p("## Near and elimination matches accepted (the confusion list)")
    p("")
    p(
        "Every match at the near, elimination, married, mrs and outside-service levels, and every match made on a cleaned "
        "reading of the printed name (the note), for a human to judge."
    )
    p("")
    p("| legislature, chamber | printed | library | level | score | runner-up | note |")
    p("|---|---|---|---|---:|---|---|")
    for e, m in sorted(zip(ents, matches), key=lambda x: (x[0]["leg"], x[0]["chamber"], x[0]["sur"])):
        if m.level in ("near", "elimination", "married", "mrs") or "outside" in (m.level or "") or m.note.startswith("read as"):
            p(f"| {e['leg']} {e['chamber']} | {'; '.join(sorted(e['names']))} | {lname(m.library_id)} | {m.level} | "
              f"{m.score:.2f} | {m.runner_up:.2f} {lname(m.runner_up_id) if m.runner_up_id else ''} | {m.note} |")  # fmt: skip
    p("")
    return "\n".join(w)


if __name__ == "__main__":
    main()
