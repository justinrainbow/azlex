"""Compare every session's members.md with an earlier copy: seat counts, and the members whose name, party or
district changed, were added or were dropped. For reviewing a regeneration (a new reading merged in, a parser change).

    uv run python scripts/compare/compare_rosters.py <before_root> [--root ars] [--from 1967] [-v]
"""

from __future__ import annotations

import argparse
import collections
import sys
from pathlib import Path

from azlex_tools.people import rosters


def _seat_problems(members: list[dict]) -> list[str]:
    seats = {c: collections.Counter(m["district"] for m in members if m["chamber"] == c) for c in ("senate", "house")}
    return [f"S{d}:{n}" for d, n in seats["senate"].items() if n != 1] + [
        f"H{d}:{n}" for d, n in seats["house"].items() if n != 2
    ]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("before", type=Path)
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--from", dest="since", type=int, default=1967)
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)
    total = collections.Counter()
    for f in sorted(args.root.glob("*/*-session*/members.md")):
        year = int(f.parent.parent.name)
        old_f = args.before / f
        if year < args.since or not old_f.exists():
            continue
        new, old = rosters.load_session(f), rosters.load_session(old_f)
        key = lambda m: (m["chamber"], rosters._surname(m["name"]))
        on, nn = {key(m): m for m in old}, {key(m): m for m in new}
        changed = [
            (k, on[k], nn[k])
            for k in on.keys() & nn.keys()
            if (on[k]["district"], on[k]["party"]) != (nn[k]["district"], nn[k]["party"])
        ]
        added, dropped = sorted(nn.keys() - on.keys()), sorted(on.keys() - nn.keys())
        if not (changed or added or dropped):
            continue
        sp_old, sp_new = _seat_problems(old), _seat_problems(new)
        total.update(
            sessions=1,
            changed=len(changed),
            added=len(added),
            dropped=len(dropped),
            seat_problems_before=len(sp_old),
            seat_problems_after=len(sp_new),
        )
        print(
            f"## {year} {f.parent.name}: {len(old)} -> {len(new)} members; seat problems {len(sp_old)} -> {len(sp_new)}"
            f" {sp_new if sp_new else ''}; changed {len(changed)}, added {len(added)}, dropped {len(dropped)}"
        )
        if args.verbose:
            for k, a, b in changed:
                print(f"   ~ {b['name']}: {a['party']}-{a['district']} -> {b['party']}-{b['district']}")
            for k in added:
                print(f"   + {nn[k]['name']} ({nn[k]['party']}-{nn[k]['district']})")
            for k in dropped:
                print(f"   - {on[k]['name']} ({on[k]['party']}-{on[k]['district']})")
    print(dict(total), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
