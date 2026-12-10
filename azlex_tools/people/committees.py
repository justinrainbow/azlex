"""Committee assignments: who sat on which standing and joint committee, with chairs and vice chairs.

The Session Laws do not print the committees, so they come from outside the volumes: a source's snapshot of a
session's committees (the Open States data for the 57th Legislature, as of April 2026) or the legislature's own
committee pages as the Wayback Machine captured them. Each source gives the rosters as they stood on one date; the
file says which source and date, since members are added and dropped during a session; from the Wayback Machine,
each committee's roster is its last capture showing the session, and its date is in the ``captured`` column. Written per session as
``committees.md``.

    uv run python -m azlex_tools.people.committees --openstates data/research/openstates/az_committees_57th.csv \\
        --session ars/2026/57th-legislature-2nd-regular-session --as-of 2026-04 --source "Open States bulk data, 2026-10"
"""

from __future__ import annotations

import argparse
import collections
import csv
import json
import re
import sys
import unicodedata
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any, cast

from azlex.sessions import ordinal as _suffixed
from azlex.sessions import ordinal_word_to_int as _ordinal
from azlex_tools import frontmatter, sessions_data

VERSION = 1
OUT_NAME = "committees.md"
CHAMBERS = {"upper": "senate", "lower": "house", "joint": "joint", "senate": "senate", "house": "house"}
ROLE_ORDER = {"chair": 0, "co-chair": 0, "vice chair": 1, "vice-chair": 1, "ranking member": 2, "member": 3, "ex-officio": 4}


def from_openstates(path: Path) -> list[dict]:
    """Rows of an Open States committee export: chamber, committee, name, role."""
    with path.open(newline="", encoding="utf-8") as f:
        return [
            {
                "chamber": CHAMBERS[r["chamber"].strip().lower()],
                "committee": r["committee"].strip(),
                "name": r["name"].strip(),
                "role": (r.get("role") or "member").strip().lower(),
            }
            for r in csv.DictReader(f)
        ]


_SESSION = re.compile(r"^([A-Za-z]+(?:-[a-z]+)?)\s+Legislature\s*-\s*([A-Za-z]+)\s+(Regular|Special)\s+Session$", re.I)
POSITIONS = {
    "chairman": "chair",
    "chair": "chair",
    "chairwoman": "chair",
    "co-chair": "co-chair",
    "co-chairman": "co-chair",
    "vice-chairman": "vice chair",
    "vice chairman": "vice chair",
    "vice-chair": "vice chair",
    "vice chair": "vice chair",
    "member": "member",
    "ex-officio": "ex-officio",
    "ex officio": "ex-officio",
}


def slug_from_heading(text: str) -> str | None:
    """ "Forty-eighth Legislature - Second Regular Session" -> "48th-legislature-2nd-regular-session"."""
    m = _SESSION.match((text or "").strip())
    if not m:
        return None
    leg, n = _ordinal(m.group(1)), _ordinal(m.group(2))
    return f"{_suffixed(leg)}-legislature-{_suffixed(n)}-{m.group(3).lower()}-session" if leg and n else None


def _param(url: str | None, name: str) -> str | None:
    m = re.search(rf"[?&]{name}=(\d+)", url or "", re.I)
    return m.group(1) if m else None


def page_legislature(item: dict) -> int | None:
    """The legislature a committee page shows: the one its URL asks for, else the one all its member links name."""
    url = _param(item.get("original"), "Legislature")
    if url:
        return int(url)
    legs = {m.get("legislature") for m in item.get("members") or [] if m.get("legislature")}
    return legs.pop() if len(legs) == 1 else None


def inferred_slug(item: dict) -> str | None:
    """A page without the session header (the 2012-2016 layout): the legislature its member links name
    ("MembersPage.asp?Member_ID=62&Legislature=50") and the year of the capture give the regular session, 1st in the
    legislature's first year, 2nd in its second. A special session's page is not told apart."""
    leg = page_legislature(item)
    if not leg:
        return None
    first = 1913 + 2 * (leg - 1)  # the 1st Legislature sat in 1912-13; the 50th in 2011-12
    year = int(item["timestamp"][:4])
    n = 1 if year == first else 2 if year == first + 1 else None
    return f"{_suffixed(leg)}-legislature-{_suffixed(n)}-regular-session" if n else None


def chamber_of_kind(kind: str | None) -> str:
    k = (kind or "").lower()
    return "senate" if k.startswith("senate") else "house" if k.startswith("house") else "joint"


def from_wayback(items: list[dict]) -> dict[str, tuple[list[dict], list[str]]]:
    """slug -> (rows, capture URLs): for each committee the latest capture that shows the session."""
    # The header names the session the site was showing, which for a page of an earlier session
    # ("CommitteeInfo.asp?Committee_ID=1&Legislature=46&Session_ID=79", captured in 2009) is not the page's: its
    # legislature is the one in the URL and the member links. A header is trusted only when the legislatures agree;
    # such pages also teach which session each Session_ID is, for the pages whose header does not fit.
    by_session_id: dict[str, str] = {}
    for it in items:
        slug, leg, sid = (
            slug_from_heading(it.get("session") or ""),
            page_legislature(it),
            _param(it.get("original"), "Session_ID"),
        )
        if slug and leg and slug.startswith(f"{_suffixed(leg)}-") and sid:
            by_session_id.setdefault(sid, slug)
    best: dict[tuple[str, str], dict] = {}
    for it in items:
        slug, leg = slug_from_heading(it.get("session") or ""), page_legislature(it)
        if slug and leg and not slug.startswith(f"{_suffixed(leg)}-"):
            slug = None  # the header is the site's current session, not this page's
        slug = slug or by_session_id.get(_param(it.get("original"), "Session_ID") or "") or inferred_slug(it)
        if not slug:
            continue
        key = (slug, it["committee_id"])
        if key not in best or it["timestamp"] > best[key]["timestamp"]:
            best[key] = it
    out: dict[str, tuple[list[dict], list[str]]] = {}
    for (slug, _), it in sorted(best.items()):
        rows, urls = out.setdefault(slug, ([], []))
        captured = f"{it['timestamp'][:4]}-{it['timestamp'][4:6]}-{it['timestamp'][6:8]}"
        urls.append(it["wayback_url"])
        for m in it["members"]:
            rows.append(
                {
                    "chamber": chamber_of_kind(it.get("kind")),
                    "committee": it["committee"],
                    "role": POSITIONS.get(m["position"].strip().lower(), m["position"].strip().lower() or "member"),
                    "name": m["name"],
                    "captured": captured,
                }
            )
    return out


_UNTIL = re.compile(r"\(\s*until\s+(\d{2})-(\d{2})-(\d{4})\s*\)\s*$", re.I)


def _term_end(slug: str) -> str | None:
    """The day after a legislature's term, as a capture timestamp's prefix: the next one convenes in the January two
    years after its first (the 53rd's term, 2017-2018, ends before 20190101)."""
    m = re.match(r"(\d+)\w\w-legislature", slug or "")
    return f"{1913 + 2 * (int(m[1]) - 1) + 2}0101" if m else None


def _current_until(slug: str) -> str | None:
    """The day a session stops being the one a member page shows, as a capture timestamp's prefix: the next regular
    session's January for a 1st regular session (the 56th's 1st, 2023: before 20240101), else the term's end."""
    m = re.match(r"(\d+)\w\w-legislature-1st-regular-session$", slug or "")
    return f"{1913 + 2 * (int(m[1]) - 1) + 1}0101" if m else _term_end(slug)


def from_member_pages(
    items: list[dict], known: dict[str, set[str]] | None = None
) -> dict[str, tuple[list[dict], dict[str, int]]]:
    """slug -> (rows, members read per chamber) from the member pages of 2017 on (``member_committees_wayback``): each
    member's latest capture for the session, a seat for each committee it lists. A roster is only as whole as the
    captures: a member whose page the Wayback Machine never captured is missing from every committee."""
    # a committee ID belongs to one session: the pages asked for a session teach which, and a page dated by its
    # capture (``session_from``) is moved to the session its IDs belong to, or kept by its date when none is known
    id_session: dict[str, set[str]] = {}
    names: dict[str, str] = {}
    for it in items:
        if not it.get("session_from"):
            names.setdefault(it["session_id"], it.get("session") or "")
            for a in it["assignments"]:
                if a.get("committee_id"):
                    id_session.setdefault(a["committee_id"], set()).add(it["session_id"])
    checked = []
    for it in items:
        if it.get("session_from"):
            # an ID can last a legislature's two sessions; a page is moved only when none of its IDs is its date's
            seen = {sid for a in it["assignments"] for sid in id_session.get(a.get("committee_id") or "", ())}
            if seen and it["session_id"] not in seen:
                if len(seen) > 1 or not names.get(next(iter(seen))):
                    continue  # IDs of other sessions, more than one: not to be placed
                sid = next(iter(seen))
                it = {**it, "session_id": sid, "session": names[sid], "session_from": "committee IDs"}
        checked.append(it)
    best: dict[tuple[str, str, str], dict] = {}
    for it in checked:
        slug = slug_from_heading(it.get("session") or "")
        if not slug or not slug.startswith(f"{_suffixed(it['legislature'])}-"):
            continue
        # a page shows the session its URL asks for, whenever captured (two sessions' pages captured the same week
        # list different committees); one with no member's name lists every member's (2019's captures of 2018
        # pages, 245 rows): left out
        if (
            not re.search(r"[a-z]", it.get("name") or "")
            or it["name"].endswith("Sponsored Bills")
            or len(it["assignments"]) > 100
        ):
            continue
        key = (slug, it["chamber"], it["legislator_id"])
        if key not in best or it["timestamp"] > best[key]["timestamp"]:
            best[key] = it
    # a page captured after its legislature's term can list the member's later committees under the session it asks
    # for (2025-26 captures of the 56th's pages: 241 of 618 seats on committees first seen in the 57th); such a
    # page's seat is kept only on a committee the legislature's own time knows: its journals' rosters (``known``,
    # legislature -> folded names) or a page captured during its term
    seen = {leg: set(names) for leg, names in (known or {}).items()}
    for (slug, _, _), it in best.items():
        if (end := _term_end(slug)) and it["timestamp"] < end:
            seen.setdefault(slug.split("-")[0], set()).update(_fold_committee(a["committee"]) for a in it["assignments"])
    out: dict[str, tuple[list[dict], dict[str, int]]] = {}
    for (slug, chamber, _), it in sorted(best.items()):
        rows, read = out.setdefault(slug, ([], {}))
        read[chamber] = read.get(chamber, 0) + 1
        if it.get("archive") == "commoncrawl":  # the one-time Common Crawl fetch (ADR 0004, 2026-10-26)
            read["commoncrawl"] = read.get("commoncrawl", 0) + 1
        if it.get("session_from"):  # a page asked for no session: placed by its capture date or committee IDs
            read["dated"] = read.get("dated", 0) + 1
        captured = f"{it['timestamp'][:4]}-{it['timestamp'][4:6]}-{it['timestamp'][6:8]}"
        late = (end := _term_end(slug)) and it["timestamp"] >= end and seen.get(slug.split("-")[0])
        for a in it["assignments"]:
            if (until := _current_until(slug)) and it["timestamp"] >= until and not a.get("committee_id"):
                # a seat with no committee ID (a committee of reference, a joint or ad hoc committee) is listed alike on
                # every session's page of the legislature and names no session: it is the member's seat when the page
                # was captured, evidence only for the session then current (2025's captures of the 56th's pages: a
                # senator of 2024 on House committees of reference; late 2024's captures of 2023's pages: 2024's)
                read["late_no_id_dropped"] = read.get("late_no_id_dropped", 0) + 1
                continue
            if late and _fold_committee(_UNTIL.split(a["committee"])[0]) not in seen[slug.split("-")[0]]:
                read["late_dropped"] = read.get("late_dropped", 0) + 1
                continue
            role = POSITIONS.get(a["position"].strip().lower(), a["position"].strip().lower() or "member")
            # "Appropriations ( until 03-20-2024 )": a seat the member left during the session
            committee, left = a["committee"], _UNTIL.search(a["committee"])
            if left:
                committee = committee[: left.start()].strip()
                role = f"{role} until {left.group(3)}-{left.group(1)}-{left.group(2)}"
            rows.append(
                {
                    "chamber": "joint" if re.match(r"joint\b", committee, re.I) else chamber,
                    "committee": committee,
                    "name": it["name"],
                    "captured": captured,
                    "role": role,
                }
            )
    return out


def _last(name: str) -> str:
    """A senator's surname folded, its last word: "J.D. Mesnard", "Mesnard." and "MESNARD" are "mesnard"."""
    from azlex_tools.journals.journal_committees import _fold_name

    words = _fold_name(_person(name)[0] if " " in name.strip() else name).split()
    return words[-1] if words else ""


def _shared_surnames(names: Iterable[str]) -> set[str]:
    """The surnames two senators of a session share (David and Eddie Farnsworth, 2019-2020; Linda and Chuck Gray,
    2007-2010): the journal's "Senator Farnsworth" could be either, so the rules that match a senator by surname alone
    leave those senators' seats as they are. Told apart by the given name's first letter; a name with none counts for
    no one."""
    initials: dict[str, set[str]] = {}
    for n in names:
        surname, given = _person(n)
        if surname and given:
            initials.setdefault(_last(n), set()).add(given[0])
    return {s for s, i in initials.items() if len(i) > 1}


def _named(text_key: str, key: str) -> bool:
    """A journal sentence's committee words (folded from the name on, the end not marked) begin with that committee's
    name."""
    return bool(key) and (text_key + " ").startswith(key + " ")


def _unseated(r: dict, stand_ins: list[dict], record: dict) -> bool:
    """A member page's Senate seat ("member", "member until 2022-01-09") of a senator whom the journal seats on that
    committee only as a stand-in: on no roster printed at the session's start, not in the "Index of Senators" at its
    close, appointed to it by no lasting appointment, and stood in on it. Senators Rios and Leach on Ethics in 2021,
    each "appointed to the Committee on Ethics to temporarily replace" a member, which the index prints as
    "(temporarily appointed May 11, 2021)". Read only where the journal prints the committee's roster or index."""
    from azlex_tools.journals.journal_committees import committee_key

    if r["chamber"] != "senate" or not re.fullmatch(r"member(?: until \d{4}-\d{2}-\d{2})?", r.get("role") or ""):
        return False
    who, key = _last(r["name"]), committee_key(r["committee"])
    known = [(_last(n), committee_key(c)) for n, c in record["opening"] + record["closing"]]
    if key not in {c for _, c in known} or (key == "ethics" and not record["ethics_read"]):
        return False
    if (who, key) in known:
        return False
    if any(_last(a["name"]) == who and _named(committee_key(a["committee"]), key) for a in record["appointed"]):
        return False
    return any(_last(s["name"]) == who and _named(committee_key(s["committee"]), key) for s in stand_ins)


def drop_stand_ins(rows: list[dict], stand_ins: list[dict], record: dict | None = None, senators: Sequence[str] = ()) -> int:
    """A member page's seat dated "( until 03-13-2024 )" that the Senate journal announces as a stand-in for that
    senator on that committee (``journal_committees.senate_stand_ins``), on the seat's last day or the day before: a
    day's appointment in an absent member's place (Anna Hernandez on Health and Human Services for March 12, 2024, in
    Senator Gonzales's), not a seat, as the journal's own rosters leave such appointments out. With the journal's
    ``record`` (``journal_committees.senate_record``), a stand-in's seat on any dates (``_unseated``) goes too, except
    a senator's whose surname another of the session's ``senators`` (or a seat's name) shares; nor, on the seat's
    dates, by a stand-in named by that shared surname alone. Dropped in place; returns how many."""
    import datetime as dt

    from azlex_tools.journals.journal_committees import _fold_name, committee_key

    shared = _shared_surnames([*senators, *(r["name"] for r in rows if r["chamber"] == "senate")])

    def held(r: dict) -> bool:
        if record and _last(r["name"]) not in shared and _unseated(r, stand_ins, record):
            return True
        m = re.fullmatch(r".+ until (\d{4}-\d{2}-\d{2})", r.get("role") or "")
        if not (m and r.get("captured") and r["chamber"] == "senate"):
            return False
        until = dt.date.fromisoformat(m[1])
        surname, given = _person(r["name"])
        committee = committee_key(r["committee"])
        for s in stand_ins:
            name = _fold_name(s["name"]).split()
            if not name or name[-1] != _fold_name(surname).split()[-1]:
                continue
            if len(name) == 1 and _last(r["name"]) in shared:  # "Senator Farnsworth" with two in the session: either
                continue
            if len(name) > 1 and given and _fold_name(given).split()[0] != name[0]:
                continue
            if not _named(committee_key(s["committee"]), committee):
                continue
            if dt.date.fromisoformat(s["first"]) <= until <= dt.date.fromisoformat(s["last"]) + dt.timedelta(days=1):
                return True
        return False

    before = len(rows)
    rows[:] = [r for r in rows if not held(r)]
    return before - len(rows)


def undate_restored(rows: list[dict], stand_ins: list[dict], record: dict | None = None, senators: Sequence[str] = ()) -> int:
    """A Senate seat "member from 2022-01-31" read from a note of the Senate's index ("appointed January 31, 2022")
    where the journal had a stand-in replace that senator on that committee before that day (Senator Gray for Senator
    Mesnard on Finance, January 25, 2022): the appointment that day restored the senator's own seat after the stand-in
    ("Senator Mesnard was appointed to the Committee on Finance to replace Senator Gray"), so the seat is held from the
    session's start. With the journal's ``record`` (``journal_committees.senate_record``), only where the senator is on
    the committee's roster at the session's start or that day's appointment replaces the stand-in: Senator Mesnard's
    appointment to Government on March 1, 2022 replaced Senator Petersen, not his stand-in, and he is held from the
    start because the roster lists him. A chair's or vice chair's date stays, as does the seat of a senator whose
    surname another of the session's ``senators`` (or a seat's name) shares. Changed in place; returns how many."""
    from azlex_tools.journals.journal_committees import committee_key

    shared = _shared_surnames([*senators, *(r["name"] for r in rows if r["chamber"] == "senate")])
    changed = 0
    for r in rows:
        m = re.fullmatch(r"member from (\d{4}-\d{2}-\d{2})", r.get("role") or "")
        if not m or r["chamber"] != "senate":
            continue
        who, key = _last(r["name"]), committee_key(r["committee"])
        if not who or who in shared:
            continue
        before = [
            s
            for s in stand_ins
            if _last(s.get("replaced") or "") == who and _named(committee_key(s["committee"]), key) and s["first"] < m[1]
        ]
        if not before:
            continue
        if record is not None:
            opening = {(_last(n), committee_key(c)) for n, c in record["opening"]}
            stood = {_last(s["name"]) for s in before}
            restoring = any(
                _last(a["name"]) == who
                and _named(committee_key(a["committee"]), key)
                and a["day"] == m[1]
                and _last(a.get("replaced") or "") in stood
                for a in record["appointed"]
            )
            if (who, key) not in opening and not restoring:
                continue
        r["role"] = "member"
        changed += 1
    return changed


def drop_ended_before(rows: list[dict], convened: str, earlier: list[dict] | None = None) -> int:
    """A dated seat whose last day is before its session convened: a 1st regular session's seat carried into the
    2nd by a member page that still prints it ("member until 2021-08-10" in 2022, the day a senator resigned). A seat
    ending on the first day stays (the Speaker's change that day). Dropped in place; returns how many. ``earlier``: the
    1st regular session's seats, where the same seat, held with no end date, takes the dropped one's ("member until
    2021-12-22", Senator Peshlakai's; "member from 2021-05-24 until 2022-01-05", Senator Gray's)."""
    gone = [(r, m[1]) for r in rows if (m := re.search(r"\buntil (\d{4}-\d{2}-\d{2})$", r.get("role") or "")) and m[1] < convened]
    for r, until in gone:
        role = re.sub(r"\s+until \d{4}-\d{2}-\d{2}$", "", r["role"])
        for e in earlier or []:
            if (
                e["chamber"] == r["chamber"]
                and e["committee"] == r["committee"]
                and re.fullmatch(re.escape(role) + r"(?: from \d{4}-\d{2}-\d{2})?", e.get("role") or "")
                and _person(e["name"]) == _person(r["name"])
            ):
                e["role"] = f"{e['role']} until {until}"
    ids = {id(r) for r, _ in gone}
    rows[:] = [r for r in rows if id(r) not in ids]
    return len(gone)


def unify_committee_names(rows: list[dict]) -> int:
    """One spelling for a chamber's committee the sources spell two ways ("Ways & Means" in the journal, "Ways and
    Means" on the member pages; a page heading glued on, "Standing Committees Agriculture, Water and Lands"): the
    spelling most seats use, so the journal's officers and the pages' members are one roster. Returns the seats
    renamed."""
    changed = 0
    for r in rows:
        if (plain := re.sub(r"^Standing Committees\s+(?=[A-Z])", "", r["committee"])) != r["committee"]:
            r["committee"], changed = plain, changed + 1
    spellings: dict[tuple, collections.Counter] = {}
    for r in rows:
        spellings.setdefault((r["chamber"], _fold_committee(r["committee"])), collections.Counter())[r["committee"]] += 1
    for r in rows:
        best = spellings[(r["chamber"], _fold_committee(r["committee"]))].most_common(1)[0][0]
        if r["committee"] != best:
            r["committee"], changed = best, changed + 1
    return changed


def drop_late_officers(rows: list[dict], slug: str, later: list[dict]) -> int:
    """A chair or vice chair a page captured after the legislature's term gives, where the session's own record (its
    journal, or a page captured during the term) names another member in that office and the next legislature's
    rosters (``later``) have this member in it: the late page lists the member's seat in the next legislature
    (Selina Bliss, chair of the House's Health & Human Services on a 2026 capture and in the 57th, beside the 2023
    journal's Montenegro). A successor during the term is not in the next legislature's office by that alone, and
    stays. Dropped in place; returns how many."""
    end = _term_end(slug)
    if not end:
        return 0

    def late(r: dict) -> bool:
        return bool(r.get("captured")) and r["captured"].replace("-", "") >= end

    def office(r: dict) -> str | None:
        m = re.fullmatch(r"(vice chair|chair)", r.get("role") or "")  # a dated role ("chair from ...") is the term's own
        return m.group(1) if m else None

    def seat(r: dict) -> tuple:
        return (r["chamber"], _fold_committee(r["committee"]), office(r))

    held: dict[tuple, set[str]] = {}
    for r in rows:
        if office(r) and not late(r):
            held.setdefault(seat(r), set()).add(_person(r["name"])[0])
    next_term = {(*seat(r), _person(r["name"])[0]) for r in later if office(r)}
    before = len(rows)
    rows[:] = [
        r
        for r in rows
        if not (
            office(r)
            and late(r)
            and (who := _person(r["name"])[0]) not in held.get(seat(r), {who})
            and (*seat(r), who) in next_term
        )
    ]
    return before - len(rows)


def _fold_committee(name: str) -> str:
    return re.sub(r"[^a-z]+", " ", name.lower().replace("&", " and ")).strip()


def _person(name: str) -> tuple[str, str]:
    """(surname, given names) of a seat's name as printed, folded: "Jack W. Harper", "HARPER, Jack W", "Harper",
    "Campbell CH" (the House's label for Chad Campbell), 'Timothy "Tim" Dunn'."""
    n = re.sub(r"[\"“”][^\"“”]*[\"“”]|\([^)]*\)", " ", name)
    n = re.sub(r",?\s*\b(?:Jr|Sr|II|III|IV)\b\.?", " ", n)
    if "," in n:
        surname, given = n.split(",", 1)
    else:
        words = n.split()
        if len(words) >= 2 and re.fullmatch(r"[A-Z]{1,2}\.?", words[-1]):  # "Contreras L", "Campbell CH"
            surname, given = " ".join(words[:-1]), words[-1]
        else:
            surname, given = (words[-1] if words else ""), " ".join(words[:-1])
    fold = lambda t: re.sub(r"[^a-z ]", "", unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower())
    return " ".join(fold(surname).split()), " ".join(fold(given).split())


def _same_person(a: str, b: str) -> bool:
    """Two given names one person can print as: one empty, or one the other's start ("jack" and "jack w"), or the
    same initial where one is an initial ("c" and "carolyn"); a two-letter label must agree with the name's first two
    letters ("ch" is Chad, not Cloves)."""
    if not a or not b:
        return True
    x, y = a.split()[0], b.split()[0]
    if x.startswith(y) or y.startswith(x):
        return True
    short, full = sorted((x, y), key=len)
    return len(short) <= 2 and full.startswith(short)


def merge_names(rows: list[dict]) -> list[dict]:
    """A session's seats with one row per person per committee: the journal's "Cobb" and the member page's "Regina E.
    Cobb", "Jack Harper" and "Jack W. Harper" are one seat, with the fullest name and the highest role. Two members of
    one surname stay apart (Linda and Chuck Gray, "Campbell CH" and "Campbell CL"), as do a surname printed alone
    where the committee has two members of it; a dated seat ("member until 2024-03-20") keeps its own row."""
    groups: dict[tuple, list[int]] = {}
    for i, r in enumerate(rows):
        sur, _ = _person(r["name"])
        groups.setdefault((r["chamber"], _fold_committee(r["committee"]), sur), []).append(i)
    drop: set[int] = set()
    for idx in groups.values():
        if len(idx) < 2:
            continue
        undated = [i for i in idx if not re.search(r"\b(?:until|from)\b", rows[i]["role"])]
        given = {i: _person(rows[i]["name"])[1] for i in idx}
        # the undated seats together; a dated one only with seats of its very role ("member until 2021-11-01" as
        # "Becky Nutt" and "Becky A. Nutt"), its dates kept
        buckets: dict[str, list[int]] = {"": undated}
        for i in idx:
            if i not in undated:
                buckets.setdefault(rows[i]["role"], []).append(i)
        clusters: list[list[int]] = []
        for bucket in buckets.values():
            mine: list[list[int]] = []
            for i in sorted(bucket, key=lambda i: -len(given[i])):  # full names first, so a bare surname joins them
                home = [c for c in mine if all(_same_person(given[i], given[j]) for j in c)]
                if not given[i] and len({given[j].split()[0] for j in idx if given[j]}) > 1:
                    home = []  # "Gray" where Linda and Chuck both sit: not to be guessed
                if home:
                    home[0].append(i)
                else:
                    mine.append([i])
            clusters += mine
        for c in clusters:
            if len(c) < 2:
                continue
            keep = max(c, key=lambda i: (len(given[i]), len(rows[i]["name"])))
            role = min((rows[i]["role"] for i in c), key=lambda role: ROLE_ORDER.get(role, 9))
            rows[keep] = {**rows[keep], "role": role}
            drop |= set(c) - {keep}
    return [r for i, r in enumerate(rows) if i not in drop]


_JOINT = re.compile(r"joint\s+(?:legislative|committee)\b", re.I)


def _chamber(r: dict) -> str:
    """A seat's chamber, a standing joint committee's being "joint" whichever chamber's journal lists it (``main``
    relabels them so before writing; a file written earlier holds them so)."""
    return "joint" if _JOINT.match(r["committee"]) else r["chamber"]


def merge_journal(journal: list[dict], others: list[dict]) -> list[dict]:
    """The journal's roster (as the session opened, or for a House second year, as it closed) and the other
    sources' seats together. A seat only the other sources show (a member who came later, one who left, "member
    until 2024-03-20") is kept; a seat both show is the journal's, with the other source's dated role, the later
    word on it. Nothing the other sources hold is dropped."""

    def key(r):
        return (_chamber(r), _fold_committee(r["committee"]), _fold_committee(unicodedata.normalize("NFKD", r["name"])))

    index = [r for r in journal if r.get("index")]
    journal = [r for r in journal if not r.get("index")]
    rest: dict[tuple, list[dict]] = {}
    for r in others:
        rest.setdefault(key(r), []).append(r)
    merged = []
    for r in journal:
        same = rest.pop(key(r), [])
        dated = next((o for o in same if " until " in o["role"]), None)
        merged.append({**r, "role": dated["role"], "captured": dated.get("captured")} if dated else r)
        merged += [
            o for o in same if o is not dated and o["role"] != r["role"] and " until " not in o["role"] and o["role"] != "member"
        ]  # another role the same member held: kept
    merged += [r for rs in rest.values() for r in rs]
    # the Senate journal's index of senators: a seat none of the others holds for the senator (by surname), counted
    held: dict[tuple, list[dict]] = {}
    for r in merged:
        held.setdefault((_chamber(r), _fold_committee(r["committee"]), index_key(r["name"])), []).append(r)
    index_by: dict[tuple, set[str]] = {}  # the index's members of a surname on a committee
    for r in index:
        k = (_chamber(r), _fold_committee(r["committee"]), index_key(r["name"]))
        index_by.setdefault(k, set()).add(r["name"])
    for r in index:
        k = (_chamber(r), _fold_committee(r["committee"]), index_key(r["name"]))
        # the held seats that are this member's: of the same first initial (Linda and Chuck Gray, Alma and Melody
        # Hernandez sit on one committee), or printed by the surname alone where the index has one member of it
        mine = [o for o in held.get(k, []) if _same_member(o["name"], r["name"]) or (_bare(o["name"]) and len(index_by[k]) == 1)]
        if not mine:
            held.setdefault(k, []).append(r)
            merged.append(r)
            continue
        # a seat held as the index's, but undated or under a surname alone ("Shooter", a year-end roster): the
        # index's dates ("member until 2018-02-01") and full name on it
        base = re.split(r" (?:from|until) ", r["role"])[0]
        for o in mine:
            if o["role"] == base and r["role"] != base:
                o["role"] = r["role"]
            if _bare(o["name"]):
                o["name"] = r["name"]
    return merged


_TITLES = {"senator", "speaker", "representative", "president", "rep", "sen", "jr", "sr", "ii", "iii"}


def _words(name: str) -> frozenset[str]:
    """A member's name as folded words, titles and suffixes left out, a surname broken at its hyphen joined
    ("Ugenti- Rita"), a nickname kept ('NAVARRETE, Otoniel "Tony"': otoniel, tony, navarrete)."""
    from azlex_tools.index import fold

    name = re.sub(r"(\w)-\s+(\w)", r"\1-\2", name)
    return frozenset(w for w in re.split(r"[^a-z]+", fold(name).lower()) if w and w not in _TITLES)


def _bare(name: str) -> bool:
    """A surname printed alone ("Shooter", "Ugenti- Rita", "Bolding Jr")."""
    return len(re.split(r"\s+", re.sub(r"(\w)-\s+(\w)", r"\1-\2", re.sub(r"(?i),?\s*\b(?:jr|sr)\b\.?", "", name)).strip())) == 1


def _same_member(a: str, b: str) -> bool:
    """Two printings of one member's name, of the surname both hold: sharing a word besides one surname word (a given
    name, both halves of "Ugenti-Rita"), or, the shared words set aside, a given name's first letter ("Hernandez M",
    "Melody Hernandez"; not Linda and Chuck Gray)."""
    wa, wb = _words(a), _words(b)
    common = wa & wb
    if len(common) >= 2:
        return True
    return bool({w[0] for w in wa - common} & {w[0] for w in wb - common})


def from_journals(folder: Path, root: Path) -> dict[str, tuple[list[dict], str]]:
    """slug -> (rows, label) from the journals' printed rosters (``azlex_tools.journals.journal_committees``), the House's
    surnames resolved to the session's members."""
    from azlex_tools.journals import journal_committees
    from azlex_tools.people import rosters as members_data
    from azlex_tools.session_laws import tosa

    out: dict[str, tuple[list[dict], str]] = {}
    for pdf in sorted(folder.glob("*-[12][0-9][0-9][0-9].pdf")):
        chamber, year = pdf.stem.split("-")
        rows, pages = journal_committees.rosters(pdf)
        index, ipages = journal_committees.senate_index(pdf) if chamber == "senate" else ([], [])
        if chamber == "house" and rows:
            # the House index's seats on the committees the House roster prints: its other lists (task forces, ad hoc
            # and joint committees) run on into the standing ones on some pages
            roster = {_fold_committee(r["committee"]): r["committee"] for r in rows}
            index, ipages = journal_committees.house_index(pdf, int(year))
            roster.setdefault(_fold_committee(journal_committees.ETHICS), journal_committees.ETHICS)  # in no roster
            index = [{**r, "committee": roster[k]} for r in index if (k := _fold_committee(r["committee"])) in roster]
        if not rows and not index:
            continue
        slug = tosa.regular_slug(int(year))
        mfile = next(iter(sorted(root.glob(f"*/{slug}/members.md"))), None)
        names = [m["name"] for m in members_data.load_session(mfile) if m.get("chamber") == chamber] if mfile else []
        if names:
            rows = journal_committees.full_names(rows, names)
        got, label = out.get(slug, ([], ""))
        got += [
            {"chamber": chamber, "committee": r["committee"], "role": r["role"], "name": r["name"], "captured": None}
            for r in rows
        ]
        title = "Senate" if chamber == "senate" else "House"
        parts = [f"the {title} journal's roster ({year}, pages {pages[0]}-{pages[-1]})"] if rows else []
        # the index of senators, the session's record at its close: its seats fill in what the other sources lack
        # (merge_journal), each under the roster's name for the senator where one fits
        added = [{**r, "chamber": chamber, "name": roster_name(r["name"], names), "captured": None, "index": True} for r in index]
        got += [{k: v for k, v in r.items() if k != "printed"} for r in added]
        if added:
            what = "index of senators" if chamber == "senate" else "index of members"
            parts.append(f"the {title} journal's {what} ({year}, pages {ipages[0]}-{ipages[-1]})")
        if parts:
            out[slug] = (got, "; ".join(([label] if label else []) + parts))
    return out


def apply_speaker_changes(rows: list[dict], changes: list[dict], members: list[str]) -> int:
    """The House Speaker's lasting changes (``journal_committees.speaker_changes``) on the session's seats: a seat
    the member holds is dated ("member from 2024-01-23", "chair until 2017-04-10"), else one is added with its
    date. A seat already dated is left as it is, but for an end date on a seat held from a day. Returns the seats
    changed or added."""
    done = 0
    for ch in changes:
        name = roster_name(ch["name"], members)
        shared = sum(index_key(m) == index_key(name) for m in members) > 1
        if shared and name not in members:
            continue  # "Member Hernandez" with three Hernandezes in the House: whose seat is not known
        same = (
            (lambda r: _fold_committee(r["name"]) == _fold_committee(name))
            if shared
            else (lambda r: index_key(r["name"]) == index_key(name))
        )
        held = [
            r
            for r in rows
            if r["chamber"] == "house" and _fold_committee(r["committee"]) == _fold_committee(ch["committee"]) and same(r)
        ]
        if not held:
            rows.append(
                {
                    "chamber": "house",
                    "committee": ch["committee"],
                    "role": f"{ch.get('role', 'member')} {ch['change']} {ch['date']}",
                    "name": name,
                    "captured": None,
                }
            )
            done += 1
            continue
        for r in held:
            if " until " in r["role"] or (" from " in r["role"] and ch["change"] == "from"):
                continue
            r["role"] = f"{r['role']} {ch['change']} {ch['date']}"
            done += 1
    return done


def index_key(name: str) -> str:
    """A senator's name as both the roster and the index of senators can print it ("KERR, Sine", "Sine Kerr"):
    the surname key."""
    from azlex_tools.index import name_keys

    return name_keys(name)[0]


def roster_name(name: str, members: list[str]) -> str:
    """The session roster's name for the senator the index of senators names ("Sine Kerr" -> "KERR, Sine"): the one
    member with the surname and the first given name; else the index's."""
    from azlex_tools.index import name_keys

    sk, nk = name_keys(name)
    first = nk.split()[:1]
    found = [m for m in members if name_keys(m)[0] == sk and name_keys(m)[1].split()[:1] == first]
    if len(found) != 1:
        found = [m for m in members if name_keys(m)[0] == sk]
    return found[0] if len(found) == 1 else name


def render(session_dir: Path, rows: list[dict], source: str, as_of: str, source_url: str | None = None) -> str:
    rows = sorted(
        rows,
        key=lambda r: (
            ["senate", "house", "joint"].index(r["chamber"]),
            r["committee"],
            ROLE_ORDER.get(re.split(" until | from ", r["role"])[0], 5),
            r["name"],
        ),
    )
    fm = {
        "kind": "committees",
        "session": session_dir.name,
        "year": int(session_dir.parent.name),
        "version": VERSION,
        "source": source,
        "source_url": source_url,
        "as_of": as_of,
        "committees": len({(r["chamber"], r["committee"]) for r in rows}),
        "seats": len(rows),
    }
    out = [
        frontmatter.dump(fm),
        f"The committees and their members as {source} gives them on {as_of} (`azlex_tools.people.committees`). Committee "
        "rosters change during a session: a member added or dropped after that date is not shown.",
        "",
    ]
    for chamber, title in (("senate", "Senate"), ("house", "House of Representatives"), ("joint", "Joint committees")):
        mine = [r for r in rows if r["chamber"] == chamber]
        if not mine:
            continue
        carried = any(r.get("carried_from") for r in rows)
        dated = carried or any(r.get("captured") for r in rows)
        out += [
            f"## {title}",
            "",
            "| committee | role | name |" + (" captured |" if dated else "") + (" carried from |" if carried else ""),
            "|---|---|---|" + ("---|" if dated else "") + ("---|" if carried else ""),
        ]
        out += [
            f"| {r['committee'].replace('|', ' ')} | {r['role']} | {r['name']} |"
            + (f" {r.get('captured') or ''} |" if dated else "")
            + (f" {r.get('carried_from') or ''} |" if carried else "")
            for r in mine
        ]
        out.append("")
    return "\n".join(out)


_ROW = re.compile(r"^\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|(?:\s*([^|]*?)\s*\|)?(?:\s*([^|]*?)\s*\|)?$")


def load_session(path: Path) -> tuple[dict, list[dict]]:
    """(front matter, rows) of a ``committees.md``."""
    fm, body = frontmatter.read(path)
    rows, chamber = [], None
    for line in body.splitlines():
        if line.startswith("## "):
            chamber = "senate" if "Senate" in line else "house" if "House" in line else "joint"
            continue
        m = _ROW.match(line)
        if m and chamber and m.group(1) != "committee" and not m.group(1).startswith("-"):
            rows.append(
                {
                    "chamber": chamber,
                    "committee": m.group(1),
                    "role": m.group(2),
                    "name": m.group(3),
                    "captured": m.group(4) or None,
                    **({"carried_from": m.group(5)} if m.group(5) else {}),
                }
            )
    return fm, rows


def fix_chambers(rows: list[dict], members: list[dict]) -> int:
    """A member page captured at the other chamber's address (``house-member/?legislature=57&...&legislator=2395``
    for Senator Shamp: the site serves either) files the member's seats under that chamber: a seat whose name fits
    one member of the session, of the other chamber, is moved to that member's chamber, where the committee is
    one of that chamber's (other members sit on it there) and not of this one's. A member who changed chambers
    (a capture of the next session's page) keeps the seats as filed. Returns how many."""
    from azlex_tools.people import persons

    def seated(chamber, committee, name):
        return any(o["chamber"] == chamber and _fold_committee(o["committee"]) == committee and o["name"] != name for o in rows)

    n = 0
    for r in rows:
        if r["chamber"] == "joint" or not (a := persons.parse_name(r["name"])):
            continue
        fits = [m for m in members if (b := persons.parse_name(m["name"])) and a[0] == b[0] and persons.given_ok(a[1], b[1])]
        c = _fold_committee(r["committee"])
        if (
            len(fits) == 1
            and fits[0]["chamber"] != r["chamber"]
            and seated(fits[0]["chamber"], c, r["name"])
            and not seated(r["chamber"], c, r["name"])
        ):
            r["chamber"] = fits[0]["chamber"]
            n += 1
    return n


def chambers_from_members(rows: list[dict], members: list[dict]) -> int:
    """A committee filed as joint only because its page named no kind (azleg.gov's committee pages of 2003-2006 as
    the Wayback Machine captured some of them: "Commerce", "Finance", "Judiciary", the House's Appropriations (B)
    subcommittees, under "## Joint committees"): the chamber its members sit in, by the session's roster, where every
    seat the roster places is of one chamber and they are half the seats or more. A committee whose name says joint,
    or whose members sit in both chambers, stays joint. Returns the seats moved."""
    from azlex_tools.people import persons

    by: dict[str, list[dict]] = {}
    for r in rows:
        if r["chamber"] == "joint" and not re.search(r"(?i)\bjoint\b", r["committee"]):
            by.setdefault(r["committee"], []).append(r)
    roster = [
        (b, m["chamber"]) for m in members if (b := persons.parse_name(m["name"])) and m.get("chamber") in ("senate", "house")
    ]
    n = 0
    for seats in by.values():
        placed = []
        for r in seats:
            a = persons.parse_name(r["name"])
            chambers = {ch for b, ch in roster if a and a[0] == b[0] and persons.given_ok(a[1], b[1])}
            if len(chambers) == 1:
                placed.append(chambers.pop())
        if placed and len(set(placed)) == 1 and 2 * len(placed) >= len(seats):
            for r in seats:
                r["chamber"] = placed[0]
            n += len(seats)
    return n


def carry_over(
    rows: list[dict],
    earlier: list[dict],
    members: list[dict],
    earlier_slug: str,
    printed: set[str] | frozenset[str] = frozenset(),
) -> list[dict]:
    """A legislature's second regular session keeps the committees of its first (the Senate announces none for it
    in 2018 or 2020): a member of the session's roster no row names, and who did not leave during the session, is
    given their seats of the first session, each marked ``carried_from`` it. A seat changed in between is not
    known; the first session's own rows are the member's as last captured or printed there. A chamber whose
    journal prints the session's roster (``printed``) is left as it is: a member it leaves out is not a gap."""
    from azlex_tools.people import persons

    def who(name):
        return persons.parse_name(name) or (_fold_committee(name), ())

    held = {(r["chamber"], who(r["name"])[0]) for r in rows}
    out = list(rows)
    for m in members:
        if m["chamber"] in printed or re.search(r"\b(?:resigned|expelled|died|removed)\b", m.get("note") or "", re.I):
            continue
        sur, given = who(m["name"])
        if (m["chamber"], sur) in held or any(c == "joint" and s == sur for c, s in held):
            continue
        mine = [
            r
            for r in earlier
            if r["chamber"] in (m["chamber"], "joint")
            and who(r["name"])[0] == sur
            and persons.given_ok(who(r["name"])[1], given)
            and " until " not in r["role"]  # a seat the first session's pages say ended
        ]
        if len({r["name"] for r in mine}) > 1 and len({who(r["name"])[1] for r in mine}) > 1:
            continue  # two members of the first session the name fits
        out += [{**r, "name": m["name"], "carried_from": earlier_slug} for r in mine]
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--openstates", type=Path, help="an Open States committee export (CSV)")
    ap.add_argument("--wayback", type=Path, help="the committees_wayback spider's items (JSON lines)")
    ap.add_argument(
        "--member-pages",
        type=Path,
        nargs="+",
        help="member-page items (JSON lines): the member_committees_wayback spider's, and the Common Crawl fetch's",
    )
    ap.add_argument(
        "--journals",
        type=Path,
        help="with --member-pages: the folder of Senate and House journals "
        "(senate-2023.pdf), whose printed rosters stand for their chambers",
    )
    ap.add_argument(
        "--joint",
        type=Path,
        help="with --member-pages: the JLBC's and JCCR's captured pages (data/research/joint_committees, "
        "azlex_tools.people.joint_committees), whose members join each session's roster as joint seats",
    )
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--session", type=Path, help="with --openstates: the session directory the snapshot belongs to")
    ap.add_argument("--as-of", help="with --openstates: the date the snapshot stands for (YYYY-MM or YYYY-MM-DD)")
    ap.add_argument("--source", default="Open States bulk data")
    args = ap.parse_args(argv)
    if args.member_pages:
        items = [json.loads(l) for p in args.member_pages for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
        journals = from_journals(args.journals, args.root) if args.journals else {}
        known: dict[str, set[str]] = {}  # each legislature's committees as its journals print them
        for slug, (chamber_rows, _) in journals.items():
            known.setdefault(slug.split("-")[0], set()).update(_fold_committee(r["committee"]) for r in chamber_rows)
        found = cast(dict[str, tuple[list[dict], dict[str, Any]]], from_member_pages(items, known))
        # the chambers whose journal prints the session's roster (not only the index of senators' later seats)
        printed = {slug: {r["chamber"] for r in rows if not r.get("index")} for slug, (rows, _) in journals.items()}
        for slug, (chamber_rows, label) in journals.items():
            if slug not in found:  # a session with no member pages: the journal overlays the roster it has
                old = next(iter(sorted(args.root.glob(f"*/{slug}/{OUT_NAME}"))), None)
                fm, old_rows = load_session(old) if old else ({}, [])
                # the earlier file's own source, without the journals' labels a previous run put before it
                earlier = (fm.get("source") or "").split("; for the rest, ")[-1]
                found[slug] = (old_rows, {"earlier": earlier} if earlier else {})
            rows, read = found.setdefault(slug, ([], {}))
            rows[:] = merge_journal(chamber_rows, rows)
            read.setdefault("journals", []).append(label)
        if args.joint:  # the JLBC's and JCCR's own lists of their members, a capture for each year
            from azlex_tools.people import joint_committees

            for slug, jrows in joint_committees.rows(args.joint).items():
                if slug not in found:  # a session no other source here holds: its file's rows are kept
                    old = next(iter(sorted(args.root.glob(f"*/{slug}/{OUT_NAME}"))), None)
                    fm, old_rows = load_session(old) if old else ({}, [])
                    earlier = (fm.get("source") or "").split("; for the rest, ")[-1]
                    found[slug] = (old_rows, {"earlier": earlier} if earlier else {})
                rows, read = found[slug]
                # a seat the JLBC's page also lists (a run before this one's, or a member page's) is the page's
                listed = {(r["committee"], _person(r["name"])[0]) for r in jrows}
                rows[:] = [
                    r
                    for r in rows
                    if not (
                        r["chamber"] == "joint"
                        and (r["committee"], _person(r["name"])[0]) in listed
                        and r["role"] in ("member", "chair", "vice chair")
                    )
                ]
                rows.extend(jrows)
                read["joint"] = len(jrows)
        pending: list[tuple[Path, list[dict], str, str, dict]] = []
        for slug, (rows, read) in sorted(found.items()):
            # a title read as a member's name ("Chairman 2011", the Senate journal's joint committees before ab5fd26),
            # carried in a session's earlier file: no seat
            rows[:] = [
                r
                for r in rows
                if not re.fullmatch(
                    r"(?:Vice[- ]?)?Chair(?:man|woman|person)?(?:\s+\d{4})?|Ex[- ]?officio", r["name"].strip(), re.I
                )
            ]
            # a standing joint committee is the legislature's, not a chamber's: the Senate journal lists its senators
            # under the Senate ("Joint Legislative Budget Committee", 2009-2013); a chamber's subcommittee meeting
            # with the other's ("Joint Meeting of the Senate and House Appropriations Subcommittee", 2003) keeps it
            for r in rows:
                if _JOINT.match(r["committee"]):
                    r["chamber"] = "joint"
            dirs = sorted(args.root.glob(f"*/{slug}"))
            if dirs and rows and (dirs[0] / "members.md").exists():
                from azlex_tools.people import rosters as members_data

                read["moved"] = fix_chambers(rows, members_data.load_session(dirs[0] / "members.md"))
            first = slug.replace("-2nd-regular-session", "-1st-regular-session")
            if dirs and rows and first != slug and first in found and (dirs[0] / "members.md").exists():
                from azlex_tools.people import rosters as members_data

                before = len(rows)
                members = members_data.load_session(dirs[0] / "members.md")
                rows[:] = carry_over(rows, found[first][0], members, first, printed.get(slug, set()))
                read["carried"] = len(rows) - before
            if not dirs or not rows:
                print(f"no session directory or no seats for {slug}", file=sys.stderr)
                continue
            house = args.journals / f"house-{dirs[0].parent.name}.pdf" if args.journals else None
            if house and house.exists() and (dirs[0] / "members.md").exists():
                from azlex_tools.journals import journal_committees
                from azlex_tools.people import rosters as members_data

                names = [m["name"] for m in members_data.load_session(dirs[0] / "members.md") if m.get("chamber") == "house"]
                house_committees = sorted({r["committee"] for r in rows if r["chamber"] == "house"})
                changes = [
                    c
                    for page, day, text in journal_committees.speaker_announcements(house)
                    for c in journal_committees.speaker_changes(text, cast(str, day), house_committees)
                ]
                if changed := apply_speaker_changes(rows, changes, names):
                    read.setdefault("journals", []).append(
                        f"the House journal's announcements by the Speaker ({dirs[0].parent.name}, {changed} seats dated)"
                    )
            senate = args.journals / f"senate-{dirs[0].parent.name}.pdf" if args.journals else None
            if senate and senate.exists():
                from azlex_tools.journals import journal_committees
                from azlex_tools.people import rosters as members_data

                ins = journal_committees.senate_stand_ins(senate)
                record = journal_committees.senate_record(senate)
                roster = dirs[0] / "members.md"
                senators = (
                    [m["name"] for m in members_data.load_session(roster) if m.get("chamber") == "senate"]
                    if roster.exists()
                    else []
                )
                if dropped := drop_stand_ins(rows, ins, record, senators):
                    read["stand_ins_dropped"] = dropped
                if restored := undate_restored(rows, ins, record, senators):
                    read["restored_undated"] = restored
            first_rows = found[first][0] if first != slug and first in found else None
            if (session := sessions_data.load().get(slug)) and (
                ended := drop_ended_before(rows, session.convened.isoformat(), first_rows)
            ):
                read["ended_before_dropped"] = ended
            # one seat once (a capture of each date): a dated seat a run before this one wrote comes back from the earlier
            # file each run
            seen_seats: set[tuple] = set()
            rows[:] = [
                r
                for r in rows
                if (k := (r["chamber"], r["committee"], r["name"], r["role"], r.get("captured"))) not in seen_seats
                and not seen_seats.add(k)
            ]
            if unified := unify_committee_names(rows):
                read["names_unified"] = unified
            seen_seats = set()  # the same seat under the two spellings: once
            rows[:] = [
                r
                for r in rows
                if (k := (r["chamber"], r["committee"], r["name"], r["role"], r.get("captured"))) not in seen_seats
                and not seen_seats.add(k)
            ]
            nxt = re.match(r"(\d+)", slug)
            later = [
                r for other, (rs, _) in found.items() if nxt and other.startswith(f"{_suffixed(int(nxt[1]) + 1)}-") for r in rs
            ]
            if dropped := drop_late_officers(rows, slug, later):
                read["late_officers_dropped"] = dropped
            dates = sorted(r["captured"] for r in rows if r.get("captured")) or ["(none)"]
            journal = "; ".join(read.get("journals", []))
            pages = read.get("senate") or read.get("house")
            rest = (
                f"azleg.gov member pages via the Wayback Machine ({read.get('senate', 0)} senators' and "
                f"{read.get('house', 0)} representatives' pages captured"
                + (f"; {read['commoncrawl']} of them via Common Crawl" if read.get("commoncrawl") else "")
                + (f"; {read['dated']} placed in the session by capture date" if read.get("dated") else "")
                + ")"
                + (f"; {read['carried']} seats carried from the 1st Regular Session" if read.get("carried") else "")
                if pages
                else read.get("earlier")
            )
            source = "; for the rest, ".join(x for x in (journal, rest) if x)
            # a page gives the session's record, whenever captured: the dates are the captures', not the roster's
            as_of = (
                f"the session's record, pages captured {dates[0]} to {dates[-1]}"
                if pages
                else "the session's start, as its journal prints the roster"
                + (f"; the rest {dates[0]} to {dates[-1]}" if dates != ["(none)"] else "")
                if journal
                else f"{dates[0]} to {dates[-1]}"
            )
            # written once every session is read: a 2nd regular session's seats can date its 1st's (drop_ended_before)
            pending.append((dirs[0], rows, source, as_of, read))
        for d, rows, source, as_of, read in pending:
            (d / OUT_NAME).write_text(render(d, rows, source, as_of), encoding="utf-8")
            print(f"{d}: {len({r['committee'] for r in rows})} committees, {len(rows)} seats, {read}", file=sys.stderr)
        return 0
    if args.wayback:
        items = [json.loads(l) for l in args.wayback.read_text(encoding="utf-8").splitlines() if l.strip()]
        for slug, (rows, urls) in sorted(from_wayback(items).items()):
            dirs = sorted(args.root.glob(f"*/{slug}"))
            if not dirs:
                print(f"no session directory for {slug}", file=sys.stderr)
                continue
            dates = sorted(r["captured"] for r in rows)
            (dirs[0] / OUT_NAME).write_text(
                render(
                    dirs[0],
                    rows,
                    "azleg.gov committee pages via the Wayback Machine",
                    f"{dates[0]} to {dates[-1]}",
                    urls[0] if len(urls) == 1 else None,
                ),
                encoding="utf-8",
            )
            print(f"{dirs[0]}: {len({r['committee'] for r in rows})} committees, {len(rows)} seats", file=sys.stderr)
        return 0
    rows = from_openstates(args.openstates)
    (args.session / OUT_NAME).write_text(render(args.session, rows, args.source, args.as_of), encoding="utf-8")
    print(f"{args.session}: {len({(r['chamber'], r['committee']) for r in rows})} committees, {len(rows)} seats", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
