"""The members of a session from azleg.gov's member roster as the Wayback Machine captured it.

A session whose Session Laws volume is not printed and whose journals are not posted yet has no roster of its own.
azleg.gov's roster page (``MemberRoster/?body=H``) lists each chamber as it stands, with a leader's office after the
name and, for a member who left, the date in place of the contact cells::

    Julie Willoughby -- Majority Whip   13  R  Email: JWILLOUGHBY  Room 207  (602) 926-4153
    Joseph Chaplik                      3   R  Resigned on 3/2 to run for Congress

``scripts/spiders/member_roster_wayback.py`` reads every capture since the session convened. The latest capture that
shows the session gives each chamber's members; a member the session's first capture lacks took the seat between the
last capture without them and the first with them, which the note says. A member who left before the session
convened (one the page keeps listing, "Resigned 03/14/2025") is left out. A date without its year is the latest such
date not after the capture.

The result is the session's ``members.md`` (``source: member roster``), which the index reads like a volume's roster,
with no printed pages: the capture is cited instead. The journals' roster replaces it when they are posted
(``azlex_tools.journals.journal_members``): it adds homes and counties, and both chambers' agreement.

    uv run python -m azlex_tools.people.member_roster --year 2026 --session 57th-legislature-2nd-regular-session --session-id 130
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

from azlex_tools import frontmatter
from azlex_tools.people import rosters

FEED = Path("data/research/wayback/member_roster.jsonl")
SOURCE = "member roster"
VERSION = 1
_LEFT_ON = re.compile(r"\b(?:resigned|expelled|died|removed|recalled)\b(?:\s+on)?\s+(\d{1,2})/(\d{1,2})(?:/(\d{4}))?", re.I)


def captured(ts: str) -> dt.date:
    return dt.date(int(ts[:4]), int(ts[4:6]), int(ts[6:8]))


def left_on(note: str | None, when: dt.date) -> dt.date | None:
    """The day a member left from the page's note: "Resigned on 3/2" is the latest 2 March not after the capture."""
    m = _LEFT_ON.search(note or "")
    if not m:
        return None
    month, day = int(m.group(1)), int(m.group(2))
    if m.group(3):
        return dt.date(int(m.group(3)), month, day)
    d = dt.date(when.year, month, day)
    return d if d <= when else dt.date(when.year - 1, month, day)


def session_members(captures: list[dict], session_id: str, convened: dt.date) -> tuple[list[dict], list[dict]]:
    """Each chamber's members as the latest capture showing the session lists them, and the captures used."""
    shown = sorted(
        (
            (c["timestamp"], c, [m for m in c["members"] if m.get("session_id") == session_id])
            for c in captures
            if any(m.get("session_id") == session_id for m in c["members"])
        ),
        key=lambda x: x[0],
    )
    out, used = [], []
    for chamber in ("senate", "house"):
        seen = [(ts, c, [m for m in ms if m["chamber"] == chamber]) for ts, c, ms in shown]
        seen = [s for s in seen if s[2]]
        if not seen:
            continue
        ts, cap, latest = seen[-1]
        used.append({"chamber": chamber, "timestamp": ts, "original": cap["original"], "wayback_url": cap["wayback_url"]})
        for m in latest:
            note = m.get("note")
            gone = left_on(note, captured(ts))
            if gone and gone < convened:
                continue  # left before the session: the page still lists the legislature's members
            if gone and not re.search(r"/\d{4}\b", note):
                note = f"{note} ({gone:%Y-%m-%d})"  # the page's date has no year
            first = next(i for i, s in enumerate(seen) if any(x["legislator_id"] == m["legislator_id"] for x in s[2]))
            if first:  # not on the session's first captures: took the seat between two captures
                was, now = captured(seen[first - 1][0]), captured(seen[first][0])
                joined = f"took the seat between {was:%Y-%m-%d} and {now:%Y-%m-%d} (first listed on the roster captured {now:%Y-%m-%d})"
                note = "; ".join(x for x in (note, joined) if x)
            out.append(
                {
                    "chamber": chamber,
                    "name": m["name"],
                    "party": m.get("party") or "",
                    "district": int(m["district"]) if (m.get("district") or "").isdigit() else None,
                    "role": m.get("role"),
                    "note": note,
                }
            )
    return out, used


def render(sdir: Path, year: int, members: list[dict], used: list[dict], session_id: str) -> str:
    fm = {
        "kind": "members",
        "session": sdir.name,
        "year": year,
        "version": VERSION,
        "source": SOURCE,
        "session_id": session_id,
        "captures": [f"{u['chamber']} {u['timestamp']} {u['wayback_url']}" for u in used],
        "senate": sum(1 for m in members if m["chamber"] == "senate"),
        "house": sum(1 for m in members if m["chamber"] == "house"),
    }
    intro = (
        "The members of the Senate and the House of Representatives as azleg.gov's member roster lists them, in the "
        "Wayback Machine's latest capture that shows the session (`azlex_tools.people.member_roster`): the Session Laws "
        "volume of the session is not printed and its journals are not posted yet. The page gives no home or county."
    )
    lines = [frontmatter.dump(fm), intro, ""]
    for c in ("senate", "house"):
        rows = [m for m in members if m["chamber"] == c]
        if not rows:
            continue
        lines += [
            f"## {'Senate' if c == 'senate' else 'House of Representatives'}",
            "",
            "| name | party | district | counties | home | page | note | role |",
            "|---|---|---:|---|---|---:|---|---|",
        ]
        for m in sorted(rows, key=lambda m: (m["district"] or 0, m["name"])):
            lines.append(
                f"| {m['name']} | {m['party']} | {m['district'] or ''} |  |  |  | {m.get('note') or ''} | {m.get('role') or ''} |"
            )
        lines.append("")
    return "\n".join(lines)


def load_captures(fm: dict) -> list[dict]:
    """The captures a ``members.md`` written here was read from: chamber, timestamp, wayback_url."""
    out = []
    for c in fm.get("captures") or []:
        chamber, ts, url = c.split(" ", 2)
        out.append({"chamber": chamber, "timestamp": ts, "wayback_url": url})
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--session", required=True)
    ap.add_argument("--session-id", required=True, help="azleg.gov's id of the session (130: 2026)")
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--feed", type=Path, default=FEED)
    args = ap.parse_args(argv)
    from azlex_tools import sessions_data

    sdir = args.root / str(args.year) / args.session
    out = sdir / rosters.OUT_NAME
    if out.exists() and frontmatter.read(out)[0].get("source") != SOURCE:
        print(f"{out} exists: the volume's or the journals' roster is the session's", file=sys.stderr)
        return 1
    captures = [json.loads(line) for line in args.feed.read_text(encoding="utf-8").splitlines() if line.strip()]
    members, used = session_members(captures, args.session_id, sessions_data.load()[args.session].convened)
    if not members:
        print(f"no capture shows session {args.session_id}", file=sys.stderr)
        return 1
    out.write_text(render(sdir, args.year, members, used, args.session_id), encoding="utf-8")
    print(
        f"{out}: {sum(m['chamber'] == 'senate' for m in members)} senate, {sum(m['chamber'] == 'house' for m in members)} house",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
