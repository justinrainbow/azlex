"""The committee roll calls of 1997-2002 from azleg.gov's bill status pages of the time (saved by the bill-text crawl,
``data/research/legtext/files/<NN>leg_<n><R|S>/bills/``): each member's vote in a committee, written beside each
session as ``committee-roll-calls.md``.

A roll call page is named for its bill, the chamber (h, s), the committee's code as azleg.gov printed it ("rules",
"approp", "gov ref") and its order: ``hb2409.hgov ref.1.htm``. The bill's status overview lists that chamber's
committees with the same code, the day of the action, the counts ("(5-1-0-0-0)") and the action ("DPA"); the nth
roll call of a code takes the nth such row, where the row's ayes and nays are the roll call's names. The committee
is kept as its code: the pages do not spell the names out.

    uv run python -m azlex_tools.bill_status.bill_status_committee_votes data/research/legtext/files --root ars --write
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from azlex_tools import frontmatter
from azlex_tools.bill_status import bill_status_votes, bill_texts

OUT_NAME = "committee-roll-calls.md"
_ROLL = re.compile(rf"^(?P<bill>{bill_texts.MEASURE}\d{{4}})\.(?P<ch>[hs])(?P<code>[a-z&][a-z& ]*?)\.(?P<n>\d+)\.html?$", re.I)
_FLOOR = {"third", "final", "motion", "cow", "concur", "misc"}  # floor votes, not a committee's (1998 HB2003's "hconcur",
# 2001 SB1390's "hmisc": 21-30 in the House)
_COUNTS = re.compile(r"^\((\d+)-(\d+)(?:-(\d+))*\)$")


def overview_committees(text: str, bill: str) -> dict[tuple[str, str], list[dict]]:
    """(chamber, CODE) -> that chamber's rows for the committee in order: {date, ayes, nays, counts, action}."""
    toks = [t.strip() for t in text.splitlines() if t.strip()]
    origin = "house" if bill.lower().startswith("h") else "senate"
    chamber = origin
    out: dict[tuple[str, str], list[dict]] = {}
    i = 0
    while i < len(toks):
        t = toks[i].upper()
        if t in ("SENATE FIRST READ:", "HOUSE FIRST READ:"):
            chamber = t.split()[0].lower()
        # the rows under "COMMITTEES:", or (the 2002 House's overview) straight after the first reading's date
        first = t in ("SENATE FIRST READ:", "HOUSE FIRST READ:") and i + 1 < len(toks) and bill_status_votes._date(toks[i + 1])
        if t == "COMMITTEES:" or first:
            j = i + (2 if first else 1)
            while j < len(toks) and not (toks[j].endswith(":") and toks[j].upper() != "COMMITTEES:"):
                # assigned date, CODE, action date, (counts), ACTION, each row; "Vote Detail" between rows
                d0 = bill_status_votes._date(toks[j])
                if d0 and j + 2 < len(toks) and not bill_status_votes._date(toks[j + 1]):
                    code = toks[j + 1].upper()
                    row: dict[str, Any] = {"date": None, "ayes": None, "nays": None, "counts": None, "action": None}
                    k = j + 2
                    if k < len(toks) and (d1 := bill_status_votes._date(toks[k])):
                        row["date"] = d1
                        k += 1
                    if k < len(toks) and (m := _COUNTS.match(toks[k])):
                        row["ayes"], row["nays"] = int(m.group(1)), int(m.group(2))
                        row["counts"] = toks[k].strip("()")
                        k += 1
                    if k < len(toks) and re.fullmatch(r"[A-Z&/ ]{1,12}", toks[k]) and toks[k].upper() != "VOTE DETAIL":
                        row["action"] = toks[k]
                        k += 1
                    out.setdefault((chamber, code), []).append(row)
                    j = k
                    continue
                j += 1
            i = j
            continue
        i += 1
    return out


def read_session(folder: Path, urls: dict[str, str]) -> list[dict]:
    bills = folder / "bills"
    if not bills.is_dir():
        return []
    overviews: dict[str, dict] = {}
    overview_url: dict[str, str | None] = {}  # a row only the overview gives cites the overview's page
    for p in bills.iterdir():
        if m := bill_status_votes._OVERVIEW.match(p.name):
            text = bill_status_votes.overview_text(p)
            overviews[m.group(1).upper()] = overview_committees(text, m.group(1))
            overview_url[m.group(1).upper()] = urls.get(str(p))
    out = []
    for p in sorted(bills.iterdir()):
        m = _ROLL.match(p.name)
        if not m or m.group("code").lower() in _FLOOR:
            continue
        text = bill_texts.html_text(p.read_text(errors="replace"))
        if "BILL STATUS VOTES" not in text:
            continue
        members = bill_status_votes.roll_call(text)
        if not members:
            continue
        bill = m.group("bill").upper()
        chamber = "house" if m.group("ch").lower() == "h" else "senate"
        code = m.group("code").upper()
        n = int(m.group("n"))
        ayes = sum(1 for _, k in members if k == "yes")
        nays = sum(1 for _, k in members if k == "no")
        rows = overviews.get(bill, {}).get((chamber, code), [])
        row = rows[n - 1] if n <= len(rows) else None
        agreed = bool(row and (row["ayes"], row["nays"]) == (ayes, nays))
        out.append({
            "chamber": chamber, "committee": code, "bill": bill, "date": row["date"] if agreed and row else None,
            "action": row["action"] if agreed and row else None, "counts": row["counts"] if agreed and row else None,
            "ayes": ayes, "nays": nays, "members": members, "file": p.name, "url": urls.get(str(p)),
        })  # fmt: skip
    out = [v for v in out if not mixed(v, out)]
    # an overview row with counts that no saved roll call page took: its counts alone (1998 SB1162's FS 5-2-0-0)
    taken: dict[tuple, int] = {}
    # a code with a roll call page that no row dated (the counts differ): its rows may be that page's, so none is added
    doubt = {(v["bill"], v["chamber"], v["committee"]) for v in out if not v["date"]}
    for v in out:
        if v["date"]:
            k = (v["bill"], v["chamber"], v["committee"], v["date"], v["ayes"], v["nays"])
            taken[k] = taken.get(k, 0) + 1
    for bill, rows in sorted(overviews.items()):
        for (chamber, code), rs in sorted(rows.items()):
            for r in rs:
                if r["ayes"] is None or not r["date"] or r["ayes"] + r["nays"] == 0 or (bill, chamber, code) in doubt:
                    continue
                k = (bill, chamber, code, r["date"], r["ayes"], r["nays"])
                if taken.get(k):
                    taken[k] -= 1
                    continue
                out.append({
                    "chamber": chamber, "committee": code, "bill": bill, "date": r["date"], "action": r["action"],
                    "counts": r["counts"], "ayes": r["ayes"], "nays": r["nays"], "members": [],
                    "file": f"{bill.lower()}o.htm", "url": overview_url.get(bill),
                })  # fmt: skip
    return out


def mixed(v: dict, votes: list[dict]) -> bool:
    """A roll call page that is not its committee's: one roster served under several bills (2001: the same 22 names
    as HB2399's House "HS" and SB1325's Senate Appropriations roll calls, the same 18 as HB2270's House Judiciary and
    SB1067's Senate Health). Where two of its names or more sit only in the other chamber's committees, as the
    session's roll calls the bill's overview confirms (date and counts agreed) show, or where it holds more names
    than any confirmed roll call of the same chamber and committee code."""
    if v["date"]:
        return False
    seen: dict[str, set[str]] = {}
    seats = 0
    for w in votes:
        if w["date"] and w["members"]:
            for name, _ in w["members"]:
                seen.setdefault(name, set()).add(w["chamber"])
            if (w["chamber"], w["committee"]) == (v["chamber"], v["committee"]):
                seats = max(seats, len(w["members"]))
    other = {"house": "senate", "senate": "house"}[v["chamber"]]
    if sum(1 for name, _ in v["members"] if seen.get(name) == {other}) >= 2:
        return True
    return bool(seats) and len(v["members"]) > seats


def _urls(log: Path = bill_texts.LEGTEXT_LOG) -> dict[str, str]:
    return bill_texts.wayback_urls(
        lambda line: '"wayback_url"' in line and re.search(r"\.[hs][a-z& ]+\.\d+\.htm|o\.html?\b", line, re.I), log
    )


def render(slug: str, year: int, votes: list[dict], folder: str) -> str:
    fm = {"kind": "committee-roll-calls", "session": slug, "year": year, "version": 1,
          "source": f"azleg.gov's bill status roll calls ({folder}, as the bill-text crawl saved them)",
          "votes": len(votes), "dated": sum(1 for v in votes if v["date"])}  # fmt: skip
    out = [frontmatter.dump(fm), "",
           "Each committee roll call azleg.gov's bill status pages printed for the session "
           "(`azlex_tools.bill_status.bill_status_committee_votes`): the committee by its code as printed, each member's vote as "
           "printed; the date, counts and action are the bill's status overview's where its counts are the roll "
           "call's. One JSON object a line.", ""]  # fmt: skip
    for v in sorted(votes, key=lambda v: (v["chamber"], v["date"] or "9", v["bill"], v["committee"])):
        out.append(json.dumps({k: v[k] for k in ("chamber", "committee", "bill", "date", "action", "counts", "ayes", "nays",
                                                "url", "file", "members")}, ensure_ascii=False))  # fmt: skip
    return "\n".join(out) + "\n"


def load_session(path: Path) -> tuple[dict, list[dict]]:
    fm, body = frontmatter.read(path)
    return fm, [json.loads(line) for line in body.splitlines() if line.startswith("{")]


def main(argv: list[str] | None = None) -> int:
    return bill_texts.session_main(
        argv,
        __doc__,
        read_session=read_session,
        render=render,
        out_name=OUT_NAME,
        max_legislature=47,
        urls=_urls,
        describe=lambda votes: f"{len(votes)} committee roll calls, {sum(1 for v in votes if v['date'])} dated",
    )


if __name__ == "__main__":
    raise SystemExit(main())
