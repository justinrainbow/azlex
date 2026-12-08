"""The members of the Joint Legislative Budget Committee and the Joint Committee on Capital Review, from the JLBC's
pages as the Wayback Machine captured them (``scripts/spiders/joint_committees_wayback.py``).

Each page lists the committee's members, a chamber's title before each name, and the two chairmen, who alternate
by year between the chambers::

    Representative John Kavanagh Chairman 2011
    Senator Don Shooter Chairman 2012
    Representative Lela Alston
    Senator Andy Biggs                                                     (jlbc/jlbcback.htm, December 2012)

A page captured in a year stands for that year's session of its legislature (the odd year the first regular
session, the even the second): ``rows`` gives (session slug, committee, role, name, captured) for each, and a
session with no capture of its own takes the other session's of the same legislature.
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

from azlex.sessions import legislature_for_year

NAMES = {"JLBC": "Joint Legislative Budget Committee", "JCCR": "Joint Committee on Capital Review"}
_ROLE = re.compile(r"\b((?:Vice[- ])?Chair(?:man|woman|person)?)\b(?:\s+\d{4})?", re.I)


def text(raw: bytes) -> str:
    """A page's text, one space between words (the azleg.gov pages are Latin-1, azjlbc.gov's UTF-8)."""
    try:
        t = raw.decode("utf-8")
    except UnicodeDecodeError:
        t = raw.decode("latin-1")
    t = re.sub(r"(?s)<(script|style).*?</\1>", " ", t)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t))).strip()


def members(page: str) -> list[tuple[str, str]]:
    """(role, name) for each member a page lists, in its order, once each."""
    out, seen = [], set()
    # the roster runs from "members:" to the duties that follow it
    start = re.search(r"(?:following|consists of)[^:]{0,80}members?\s*:", page, re.I)
    body = page[start.end() :] if start else page
    end = re.search(r"\b(?:The primary powers|primary responsibilit|JLBC appoints|The JCCR|duties of)", body)
    body = body[: end.start()] if end else body[:3000]
    # each member is what follows a chamber's title, up to the next: "Senator Don Shooter Chairman 2012"
    parts = re.split(r"\b(Senator|Representative)\b", body)
    for chunk in parts[2::2]:
        role = _ROLE.search(chunk)
        name = (chunk[: role.start()] if role else chunk).strip(" ,;")
        name = re.split(r"\s{2,}|\s+(?=\d)|\s+-\s+", name)[0]
        words = [w for w in name.split()[:5] if w != "Vacant"]  # an empty seat printed after a name ("Sine Kerr Vacant")
        name = " ".join(words)
        if not re.match(r"[A-Z]", name) or name in seen:
            continue
        seen.add(name)
        title = (role[1] if role else "").lower()
        out.append(("vice chair" if title.startswith("vice") else "chair" if title else "member", name))
    return out


def session_of(timestamp: str) -> str:
    """The regular session of a capture's year: "2012..." -> "50th-legislature-2nd-regular-session"."""
    from azlex_tools.people.committees import _suffixed

    year = int(timestamp[:4])
    leg = legislature_for_year(year)
    return f"{_suffixed(leg)}-legislature-{'1st' if year % 2 else '2nd'}-regular-session"


def rows(folder: Path) -> dict[str, list[dict]]:
    """session slug -> the joint committees' seats from the captures, as committees.md rows (chamber "joint")."""
    by: dict[tuple[str, str], tuple[str, list]] = {}
    for line in (folder / "pages.jsonl").read_text().splitlines():
        rec = json.loads(line)
        got = members(text(Path(rec["path"]).read_bytes()))
        if not got:
            continue
        key = (session_of(rec["timestamp"]), rec["committee"])
        if key not in by or rec["timestamp"] > by[key][0]:
            by[key] = (rec["timestamp"], got)
    out: dict[str, list[dict]] = {}
    for (slug, committee), (ts, got) in by.items():
        captured = f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}"
        out.setdefault(slug, []).extend(
            {"chamber": "joint", "committee": NAMES[committee], "role": role, "name": name, "captured": captured}
            for role, name in got
        )
    # a session with no capture of its own: the other session's of its legislature
    for slug in list(out):
        other = (
            slug.replace("1st-regular", "2nd-regular") if "1st-regular" in slug else slug.replace("2nd-regular", "1st-regular")
        )
        for committee in NAMES.values():
            if other not in out:
                out[other] = []
            if not any(r["committee"] == committee for r in out[other]):
                out[other] += [
                    {**r, "carried_from": slug} for r in out[slug] if r["committee"] == committee and not r.get("carried_from")
                ]
    return out
