"""Compare the index's acts and vetoes with LegiScan's bulk JSON exports
(https://legiscan.com/datasets, CC BY 4.0), 2010 on: each chapter's bill and
signed date (LegiScan numbers chapters from 2014; before, enacted bills are
matched on the bill), and the bills vetoed.

    uv run python scripts/compare/compare_legiscan.py [-v] [--db dist/azlex.sqlite] [--dir data/legiscan]

The exports are not committed. LegiScan's dates are not always the signing:
check a difference against the printed "Approved by the Governor" line.
"""

from __future__ import annotations

import argparse
import collections
import json
import re
import sqlite3
import zipfile
from pathlib import Path
from typing import cast

ORD = {
    "First": "1st",
    "Second": "2nd",
    "Third": "3rd",
    "Fourth": "4th",
    "Fifth": "5th",
    "Sixth": "6th",
    "Seventh": "7th",
    "Eighth": "8th",
    "Ninth": "9th",
    "Tenth": "10th",
}


def norm(bill: str | None) -> str:
    return re.sub(r"[^A-Z0-9]", "", (bill or "").upper())


def legiscan_bills(folder: Path) -> list[dict]:
    """One row per bill: its session, the chapter and the governor's action as LegiScan's history gives them."""
    rows = []
    for z in sorted(folder.glob("*.zip")):
        with zipfile.ZipFile(z) as zf:
            for name in zf.namelist():
                if "/bill/" not in name or not name.endswith(".json"):
                    continue
                b = json.loads(zf.read(name))["bill"]
                m = cast(re.Match[str], re.search(r"- (\w+) (Regular|Special) Session", b["session"]["session_name"]))
                r = {
                    "year": b["session"]["year_start"],
                    "session": f"{ORD[m.group(1)]} {m.group(2)} Session",
                    "bill": b["bill_number"],
                    "chapter": None,
                    "note": "",
                    "signed": None,
                    "vetoed": None,
                }
                for h in b["history"]:
                    a = h["action"].strip()
                    if mm := re.fullmatch(r"Chapter (\d+)\s*(.*)", a):  # "Chapter 88", "Chapter 12 E", "Chapter 3 W/O"
                        r["chapter"], r["note"] = int(mm.group(1)), mm.group(2)
                        r["signed"] = r["signed"] or h["date"]
                    elif a == "Governor Signed" or a.startswith("Governor Line Item Veto"):
                        r["signed"] = h["date"]
                    elif a == "Governor Vetoed":
                        r["vetoed"] = h["date"]
                rows.append(r)
    return rows


def compare(con: sqlite3.Connection, rows: list[dict]) -> tuple[list[tuple], dict[str, list[tuple]]]:
    slug = {(y, s): sl for sl, y, s in con.execute("SELECT slug, year, session FROM sessions")}
    by_session = collections.defaultdict(list)
    for r in rows:
        by_session[slug.get((r["year"], r["session"]), f"{r['year']} {r['session']} (not indexed)")].append(r)
    summary, out = [], collections.defaultdict(list)
    for sl, rs in sorted(by_session.items(), key=lambda kv: (kv[1][0]["year"], kv[0])):
        acts = [
            dict(zip(("chapter", "bill", "signed"), a))
            for a in con.execute("SELECT chapter, bill, signed_date FROM acts WHERE session_slug = ? AND kind = 'act'", (sl,))
        ]
        by_ch = {a["chapter"]: a for a in acts}
        by_bill = collections.defaultdict(list)
        for a in acts:
            by_bill[norm(a["bill"])].append(a)
        st = collections.Counter(acts=len(acts))
        enacted = [r for r in rs if r["chapter"] or r["signed"]]
        for r in enacted:
            if r["chapter"]:
                a = by_ch.get(str(r["chapter"]))
                if a is None:
                    st["chapter_missing"] += 1
                    out["chapter missing"].append((sl, r["chapter"], r["bill"]))
                    continue
                if norm(a["bill"]) != norm(r["bill"]):
                    st["bill_differs"] += 1
                    out["bill differs"].append((sl, r["chapter"], r["bill"], a["bill"]))
                    continue
                ours = [a]
            else:
                ours = by_bill.get(norm(r["bill"]))
                if not ours:
                    st["bill_missing"] += 1
                    out["bill missing"].append((sl, r["bill"], r["signed"]))
                    continue
            st["matched"] += 1
            if r["signed"] not in {a["signed"] for a in ours}:
                st["date_differs"] += 1
                out["date differs"].append(
                    (sl, [a["chapter"] for a in ours], r["bill"], r["signed"], [a["signed"] for a in ours])
                )
        theirs = {norm(r["bill"]) for r in enacted}
        for a in acts:
            if norm(a["bill"]) not in theirs:
                st["only_ours"] += 1
                out["only ours"].append((sl, a["chapter"], a["bill"]))
        vetoed = {norm(r["bill"]) for r in rs if r["vetoed"]}
        our_v = {
            norm(b)
            for (b,) in con.execute(
                "SELECT bill FROM vetoes WHERE session_slug = ? AND line_item = 0 AND bill IS NOT NULL", (sl,)
            )
        }
        st["vetoes"], st["vetoes_matched"] = len(vetoed), len(vetoed & our_v)
        out["veto only LegiScan"] += [(sl, b) for b in sorted(vetoed - our_v)]
        out["veto only ours"] += [(sl, b) for b in sorted(our_v - vetoed)]
        summary.append((sl, dict(st)))
    return summary, out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--db", type=Path, default=Path("dist/azlex.sqlite"))
    ap.add_argument("--dir", type=Path, default=Path("data/legiscan"))
    ap.add_argument("-v", "--verbose", action="store_true", help="list every difference")
    args = ap.parse_args(argv)
    con = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    summary, out = compare(con, legiscan_bills(args.dir))
    for sl, st in summary:
        print(sl, st)
    for k, v in out.items():
        print(f"--- {k}: {len(v)}")
        for r in v if args.verbose else v[:10]:
            print("   ", r)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
