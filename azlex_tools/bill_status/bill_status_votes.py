"""The floor roll calls of 1997-2002 from azleg.gov's bill status pages of the time (the A.L.I.S. pages the bill-text
crawl saved beside the bills: ``data/research/legtext/files/<NN>leg_<n><R|S>/bills/``), written beside each session
as ``floor-votes.md`` in the journals' format (``azlex_tools.journals.journal_votes``), for the sessions the journals do not
cover (they begin in 2007).

Two kinds of page:
- a roll call, ``hb2409.hthird.1.htm``: "BILL STATUS VOTES FOR HB2409 - Third Reading", then each member's name and
  vote (Y, N, NV not voting, EXC excused, AB absent, P present). The file's name gives the chamber (h, s), the vote
  (third, final; the others are committees') and its order (1, 2 for a bill read a third time twice);
- the bill's status overview, ``hb2409o.htm``: its THIRD READ and FINAL READ rows in each chamber, each with the
  date and the counts (ayes, nays, not voting, excused).

The nth roll call of a chamber's third (or final) reading takes the date of that chamber's nth row, where the
row's ayes and nays are the roll call's counted names; otherwise it stays undated and says so. A roll call's
outcome is the overview's RESULT where that row prints one (PASSED, FAILED), else the counts against the chamber's
majority (31 of 60, 16 of 30); the roll call page prints none. An overview row
(third or final reading, concurrence, COW action, motion to amend) with no saved roll call page gives a vote of its
counts alone, no names (1998 SB1162's Senate final and passed motion to amend, as the validator found missing).

    uv run python -m azlex_tools.bill_status.bill_status_votes data/research/legtext/files --root ars
"""

from __future__ import annotations

import re
from pathlib import Path

from azlex.sessions import SEATS
from azlex_tools import frontmatter
from azlex_tools.bill_status import bill_texts
from azlex_tools.journals import journal_votes

_ROLL = re.compile(
    rf"^(?P<bill>{bill_texts.MEASURE}\d{{4}})\.(?P<ch>[hs])(?P<kind>third|final|motion|cow|concur|misc)\.(?P<n>\d+)\.html?$",
    re.I,
)
_OVERVIEW = re.compile(rf"^({bill_texts.MEASURE}\d{{4}})o\.html?$", re.I)
_VOTE = {"Y": "yes", "N": "no", "NV": "not voting", "EXC": "excused", "AB": "absent", "P": "present"}
_LINE = re.compile(r"^(.+?)\s+(Y|N|NV|EXC|AB|P)$")
_DATE = re.compile(r"^(\d{2})/(\d{2})/(\d{2})$")
_MAJORITY = {"house": 31, "senate": 16}


def override(about: str | None) -> bool:
    """Whether a miscellaneous motion's words, as the overview prints them, move to pass a measure over the Governor's
    veto ("Senator Hartley's motion to override veto of Senate Bill 1390.", "Foster to override gov. veto on SB1390",
    "Brotherton motion to override Governor's line item veto on HB2632 failed.", 2001): the journals' own test
    (``journal_votes._OVERRIDE_MOTION``)."""
    return bool(
        about
        and re.search(journal_votes._OVERRIDE_MOTION, about, re.I)
        and not re.search(journal_votes._NOT_AN_OVERRIDE, about, re.I)
    )


def misc_motions(text: str) -> list[dict]:
    """Every miscellaneous motion's row an overview prints, wherever it stands (after a "TRANSMIT TO SENATE:" line too,
    where ``overview_votes`` stops: 2001 SB1390's and SB1577's Senate overrides): {chamber (by the seats its counts
    fill), date, ayes, nays, about (what was moved)}."""
    toks = [t.strip() for t in text.splitlines() if t.strip()]
    out = []
    for i, t in enumerate(toks):
        if not _date(t) or i + 5 >= len(toks) or toks[i + 5].upper() != "MISCELLANEOUS MOTION":
            continue
        if not all(re.fullmatch(r"\d+", x) for x in toks[i + 1 : i + 5]):
            continue
        nums = [int(x) for x in toks[i + 1 : i + 5]]
        about = toks[i + 6] if i + 6 < len(toks) and not toks[i + 6].endswith(":") and not _date(toks[i + 6]) else None
        seats = sum(nums)
        chamber = "senate" if seats == 30 else "house" if seats == 60 else None
        out.append({"chamber": chamber, "date": _date(t), "ayes": nums[0], "nays": nums[1], "about": about})
    return out


def _override_outcome(chamber: str, ayes: int) -> tuple[str, str, str]:
    """A veto override's motion, outcome and basis: two-thirds of the chamber's seats (Ariz. Const. art. V, sec. 7), not
    more ayes than nays (2001's Senate overrides of SB1390 and SB1577, 15-13, had been filed as passed)."""
    need = journal_votes.override_need(SEATS[chamber])
    return (
        "veto override",
        "passed" if ayes >= need else "failed",
        f"counted: {ayes} ayes against the {need} two-thirds an override needs",
    )


def roll_call(text: str) -> list[tuple[str, str]]:
    """(name as printed, vote kind) of each member a roll call page lists."""
    out = []
    for line in text.splitlines():
        if m := _LINE.match(line.strip()):
            if not m.group(1).startswith(("Member Name", "Y =", "N =")):
                out.append((m.group(1).strip(), _VOTE[m.group(2)]))
    return out


def _date(tok: str) -> str | None:
    m = _DATE.match(tok)
    if not m:
        return None
    return bill_texts.mdy(m.group(1), m.group(2), m.group(3))


# "TRANSMIT TO HOUSE: 05/08/98": what follows is that chamber's part, where the overview prints no "HOUSE FIRST READ"
# of its own (1998 4th special SB1007: its House third reading taken for the Senate's, as the validator found)
_TRANSMIT = re.compile(r"TRANSMIT TO (HOUSE|SENATE):?")


def any_rows(text: str, bill: str) -> list[dict]:
    """Every dated row of counts in an overview, with its chamber: a date, up to two words (an action, "DPA"), then
    the ayes and nays (COW actions, motions to amend): for a roll call whose kind has no row of its own."""
    toks = [t.strip() for t in text.splitlines() if t.strip()]
    origin = "house" if bill.lower().startswith("h") else "senate"
    chamber, out = origin, []
    for i, t in enumerate(toks):
        # (not "TRANSMIT TO ...": a motion's row after the bill went back, the Senate's veto override after "TRANSMIT TO
        # HOUSE" in 2001 HB2152, is matched to its own chamber's roll call page by the chamber it was printed under)
        if t.upper() in ("SENATE FIRST READ:", "HOUSE FIRST READ:"):
            chamber = t.split()[0].lower()
        if d := _date(t):
            k, words = i + 1, 0
            while k < len(toks) and words < 2 and not re.fullmatch(r"\d+", toks[k]) and not _date(toks[k]):
                k, words = k + 1, words + 1
            if k + 1 < len(toks) and re.fullmatch(r"\d+", toks[k]) and re.fullmatch(r"\d+", toks[k + 1]):
                action = " ".join(toks[i + 1 : k]) or None  # "RET ON CAL", "DPA": what the overview says was done
                out.append({"chamber": chamber, "date": d, "ayes": int(toks[k]), "nays": int(toks[k + 1]), "action": action})
    return out


def overview_rows(text: str, bill: str) -> dict[tuple[str, str], list[dict]]:
    """(chamber, "third" or "final") -> that chamber's rows in order: {date, ayes, nays, nv, exc}. The bill's own
    chamber's part comes first, the other's after "SENATE FIRST READ" (a House bill) or "HOUSE FIRST READ"."""
    toks = [t.strip() for t in text.splitlines() if t.strip()]
    origin = "house" if bill.lower().startswith("h") else "senate"
    other = "senate" if origin == "house" else "house"
    out: dict[tuple[str, str], list[dict]] = {}
    chamber = origin
    i = 0
    while i < len(toks):
        t = toks[i].upper()
        if t in ("SENATE FIRST READ:", "HOUSE FIRST READ:"):
            chamber = other if t.split()[0].lower() != origin else origin
        elif tm := _TRANSMIT.fullmatch(t):
            chamber = tm[1].lower()
        if t in ("THIRD READ:", "FINAL READ:") or re.fullmatch(r"(HOUSE|SENATE) FINAL READ:", t):
            kind = "third" if t.startswith("THIRD") else "final"
            if t.startswith(("HOUSE ", "SENATE ")):  # "HOUSE FINAL READ:": the chamber is named
                chamber = t.split()[0].lower()
            j = i + 1
            # the columns' heading (DATE, AYES, ..., "2/3 VOTE" from 2002, RESULT, Vote Detail) up to the first date
            while j < len(toks) and j - i < 16 and not _DATE.match(toks[j]) and not toks[j].endswith(":"):
                j += 1
            while j < len(toks) and (d := _date(toks[j])):
                nums = []
                k = j + 1
                while k < len(toks) and re.fullmatch(r"\d+", toks[k]) and len(nums) < 4:
                    nums.append(int(toks[k]))
                    k += 1
                misc = k < len(toks) and toks[k].upper() == "MISCELLANEOUS MOTION"  # a motion's row, not a reading's
                # the EMER column's "E" after the counts: the emergency clause was voted with the reading (2002 HB2335)
                emer = k < len(toks) and toks[k].upper() == "E"
                start = k
                while (
                    k < len(toks) and not _date(toks[k]) and toks[k].upper() in ("Y", "N", "E", "PASSED", "FAILED", "VOTE DETAIL")
                ):
                    k += 1
                if len(nums) == 4 and not misc:
                    out.setdefault((chamber, kind), []).append(
                        {"date": d, "ayes": nums[0], "nays": nums[1], "nv": nums[2], "exc": nums[3], "emergency": emer,
                         "result": _result(toks[start:k])}
                    )  # fmt: skip
                j = k
            i = j
            continue
        i += 1
    return out


def _result(cells: list[str]) -> str | None:
    """The RESULT column's word after a row's counts, "passed" or "failed", where the overview prints one (the EMER,
    AMEND and RFE columns before it hold "E" or "Y"): the chamber's own record of the vote, which a count of the ayes
    against a majority does not overrule (2000 SB1506's Senate third reading, 16-14, printed FAILED, the bill's final
    disposition "Failed in Senate on Third Reading")."""
    got = [c.lower() for c in cells if c.upper() in ("PASSED", "FAILED")]
    return got[-1] if got else None


_SECTION = re.compile(r"(?:(HOUSE|SENATE) )?(THIRD READ|FINAL READ|CONCURRENCE|COW ACTION \d+|MOTION TO AMEND \d+):", re.I)
_SECTION_KIND = {"THIRD READ": "third", "FINAL READ": "final", "CONCURRENCE": "concur"}
_SECTION_MOTION = {"third": "third reading", "final": "final reading", "concur": "concur",
                   "cow": "committee of the whole", "motion": "cow motion to amend", "misc": "miscellaneous motion"}  # fmt: skip


def overview_votes(text: str, bill: str) -> list[dict]:
    """Every roll call an overview prints the counts of: {chamber, kind (third, final, concur, cow, motion), date,
    ayes, nays, nv, exc, about}. A COW action's row has its action ("DPA") before the counts, and 0 0 0 0 where the
    Committee of the Whole voted by voice (left out); a motion to amend's row is followed by what was moved."""
    toks = [t.strip() for t in text.splitlines() if t.strip()]
    origin = "house" if bill.lower().startswith("h") else "senate"
    other = "senate" if origin == "house" else "house"
    chamber, out, i = origin, [], 0
    while i < len(toks):
        t = toks[i].upper()
        if t in ("SENATE FIRST READ:", "HOUSE FIRST READ:"):
            chamber = other if t.split()[0].lower() != origin else origin
        elif tm := _TRANSMIT.fullmatch(t):
            chamber = tm[1].lower()
        m = _SECTION.fullmatch(t)
        if not m or i + 1 >= len(toks) or toks[i + 1].upper() != "DATE":
            i += 1
            continue
        if m.group(1):
            chamber = m.group(1).lower()
        sec = re.sub(r" \d+$", "", m.group(2).upper())
        kind = _SECTION_KIND.get(sec) or ("cow" if sec == "COW ACTION" else "motion")
        j = i + 1
        while j < len(toks) and j - i < 16 and not _DATE.match(toks[j]) and not toks[j].endswith(":"):
            j += 1
        while j < len(toks) and (d := _date(toks[j])):
            k = j + 1
            if kind == "cow" and k < len(toks) and not re.fullmatch(r"\d+", toks[k]):
                k += 1  # the action: DP, DPA, ...
            nums = []
            while k < len(toks) and re.fullmatch(r"\d+", toks[k]) and len(nums) < 4:
                nums.append(int(toks[k]))
                k += 1
            about, row_kind, row_chamber = None, kind, chamber
            if kind == "motion" and k + 1 < len(toks) and toks[k].upper() == "COW MOTION" and not toks[k + 1].endswith(":"):
                about = toks[k + 1]
            if k < len(toks) and toks[k].upper() == "MISCELLANEOUS MOTION":
                # a row under a reading's that is a motion of its own, its label after the counts (2001 SB1480's
                # "Senator Lopez moved that the Senate request the return of SB 1480", as the validator found
                # taken for a House third reading); the chamber by its seats
                row_kind = "misc"
                about = toks[k + 1] if k + 1 < len(toks) and not toks[k + 1].endswith(":") else None
                seats = sum(nums)
                row_chamber = "senate" if seats == 30 else "house" if seats == 60 else chamber
                k += 1 + (about is not None)
            start = k
            while k < len(toks) and not _date(toks[k]) and toks[k].upper() in ("Y", "N", "E", "PASSED", "FAILED", "VOTE DETAIL"):
                k += 1
            if len(nums) == 4 and nums[0] + nums[1] > 0:
                out.append({"chamber": row_chamber, "kind": row_kind, "date": d, "ayes": nums[0], "nays": nums[1],
                            "nv": nums[2], "exc": nums[3], "about": about,
                            "emergency": start < len(toks) and toks[start].upper() == "E",
                            "result": _result(toks[start:k])})  # fmt: skip
            j = k
        i = max(j, i + 1)
    return out


def overview_text(p: Path) -> str:
    """An overview's text: its later capture (``bills_late/``, ``scripts/spiders/legtext_overview_wayback.py``) when
    one was fetched, since a capture early in the session lists no votes to date a roll call from (2001-2002)."""
    late = p.parent.parent / "bills_late" / p.name
    return bill_texts.html_text((late if late.exists() else p).read_text(errors="replace"))


def _urls(log: Path = bill_texts.LEGTEXT_LOG) -> dict[str, str]:
    # every roll call page the reader takes, not the readings' alone (523 COW, motion and concurrence votes had
    # no link)
    return bill_texts.wayback_urls(
        lambda line: (
            '"wayback_url"' in line
            and re.search(r"\.[hs](?:third|final|motion|cow|concur|misc)\.\d+\.html?|o\.html?\b", line, re.I)
        ),
        log,
    )


def read_session(folder: Path, urls: dict[str, str] | None = None) -> list[dict]:
    """A session folder's floor roll calls in the journals' vote shape."""
    urls = _urls() if urls is None else urls
    bills = folder / "bills"
    if not bills.is_dir():
        return []
    overviews: dict[str, dict] = {}
    printed: dict[str, list[dict]] = {}
    overview_url: dict[str, str | None] = {}  # a row only the overview gives cites the overview's page
    moved_rows: dict[str, list[dict]] = {}
    for p in bills.iterdir():
        if m := _OVERVIEW.match(p.name):
            t = overview_text(p)
            overviews[m.group(1).upper()] = overview_rows(t, m.group(1)) | {"any": any_rows(t, m.group(1))}
            printed[m.group(1).upper()] = overview_votes(t, m.group(1))
            overview_url[m.group(1).upper()] = urls.get(str(p))
            moved_rows[m.group(1).upper()] = misc_motions(t)
    votes = []
    for p in sorted(bills.iterdir()):
        m = _ROLL.match(p.name)
        if not m:
            continue
        text = bill_texts.html_text(p.read_text(errors="replace"))
        if "BILL STATUS VOTES" not in text:
            continue
        members = roll_call(text)
        if not members:
            continue
        bill = m.group("bill").upper()
        chamber = "house" if m.group("ch").lower() == "h" else "senate"
        if len(members) >= SEATS[chamber] + 20:
            # both chambers' votes on one page (1997 HB2207's final reading: 90 names, its senators among them): not this
            # chamber's count; the overview's row of counts stands for it
            continue
        kind = m.group("kind").lower()
        n = int(m.group("n"))
        by_kind: dict[str, list[str]] = {}
        for name, k in members:
            by_kind.setdefault(k, []).append(name)
        ayes, nays = len(by_kind.get("yes", [])), len(by_kind.get("no", []))
        if kind in ("motion", "cow", "concur", "misc"):
            # no row of its own: the overview's one row in the chamber with the same ayes and nays, if only one
            same = [
                r
                for r in overviews.get(bill, {}).get("any", [])
                if r["chamber"] == chamber and (r["ayes"], r["nays"]) == (ayes, nays)
            ]
            row = same[0] if len({r["date"] for r in same}) == 1 else None
        else:
            rows = overviews.get(bill, {}).get((chamber, kind), [])
            row = rows[n - 1] if n <= len(rows) else None
        # an undated roll call is not in doubt (its names are its counts): the reason goes in a note, not `checks`
        checks, date, why = [], None, None
        if len(members) > SEATS[chamber]:
            checks.append(f"{len(members)} names for {SEATS[chamber]} seats")
        elif 0 < SEATS[chamber] - len(members) <= 2 and kind in ("third", "final"):
            # a seat with no name on a reading's roll call is vacant (2001 Senate, April 23-25: 29 names, the site's
            # "Vac 1", the validator's round 75)
            by_kind["vacant"] = [""] * (SEATS[chamber] - len(members))
        if row and (row["ayes"], row["nays"]) == (ayes, nays):
            date = row["date"]
        elif row:
            why = f"undated: the overview's row {n} counts {row['ayes']}-{row['nays']}, the roll call {ayes}-{nays}"
        else:
            why = "undated: no row of the bill's status overview for this roll call"
        # what a miscellaneous motion moved, as the overview's row of the same counts in the chamber words it
        about = None
        if kind == "misc":
            moved = {
                r["about"] for r in moved_rows.get(bill, []) if r["chamber"] == chamber and (r["ayes"], r["nays"]) == (ayes, nays)
            }
            about = next(iter(moved)) if len(moved) == 1 else None
        if override(about):
            motion, outcome, basis = _override_outcome(chamber, ayes)
        elif kind in ("motion", "cow", "concur", "misc"):
            # the page's own heading names the motion ("COW Motion to Amend", "Committee of the Whole")
            head = re.search(r"BILL STATUS VOTES FOR \S+ - (.+)", text)
            motion = (head.group(1).strip() if head else ("committee of the whole" if kind == "cow" else "motion")).lower()
            # the page's "Concurrence" is the journals' and the overviews' "concur" (1998 HB2003, 2000 SB1173)
            motion = {"concurrence": _SECTION_MOTION["concur"]}.get(motion, motion)
            outcome = "passed" if ayes > nays else "failed"
            basis = f"counted: {ayes} ayes against {nays} nays"
        elif date and row and row.get("result"):
            motion = "third reading" if kind == "third" else "final reading"
            outcome, basis = row["result"], f"printed: the overview's RESULT, {row['result'].upper()}"
        else:
            motion = "third reading" if kind == "third" else "final reading"
            outcome = "passed" if ayes >= _MAJORITY[chamber] else "failed"
            basis = f"counted: {ayes} ayes against the {_MAJORITY[chamber]} a majority needs"
        votes.append({
            "chamber": chamber, "date": date, "measure": bill, "motion": motion,
            "outcome": outcome, "title": None,
            # the overview's action on that day ("RET ON CAL": the bill stayed on the calendar), for a roll call the
            # overview prints no row of its own for (validation round 38, 2002 HCR2002)
            "context": about or (f"the overview: {row['action']}" if kind in ("motion", "cow", "concur", "misc") and row
                                 and row.get("action") else None),
            "order": None, "emergency": bool(row and row.get("emergency") and date),
            "outcome_basis": basis,
            "notes": [f"azleg.gov's bill status roll call ({p.name})", *([why] if why else [])],
            "url": urls.get(str(p)),
            "tallies": [{"kind": k, "count": len(v), "names": v} for k, v in by_kind.items()],
            "checks": checks, "page": None,
        })  # fmt: skip
    # the overview's rows no saved roll call page gives (the crawl kept some pages and not others): counts, no names
    held: dict[tuple, list[str | None]] = {}
    for v in votes:
        c = {b["kind"]: b["count"] for b in v["tallies"]}
        held.setdefault((v["measure"], v["chamber"], c.get("yes", 0), c.get("no", 0)), []).append(v["date"])
    for bill, rows in sorted(printed.items()):
        for r in rows:
            dates = held.get((bill, r["chamber"], r["ayes"], r["nays"]), [])
            if r["date"] in dates or None in dates:
                # one page stands for one row: two motions of a day with the same counts and one page saved leave the
                # other row (it had been hidden too)
                dates.remove(r["date"] if r["date"] in dates else None)
                continue
            motion = _SECTION_MOTION[r["kind"]]
            if r["kind"] == "misc" and override(r["about"]):
                motion, outcome, basis = _override_outcome(r["chamber"], r["ayes"])
            elif r.get("result"):
                outcome, basis = r["result"], f"printed: the overview's RESULT, {r['result'].upper()}"
            elif r["kind"] in ("third", "final"):
                outcome = "passed" if r["ayes"] >= _MAJORITY[r["chamber"]] else "failed"
                basis = f"counted: {r['ayes']} ayes against the {_MAJORITY[r['chamber']]} a majority needs"
            else:
                outcome = "passed" if r["ayes"] > r["nays"] else "failed"
                basis = f"counted: {r['ayes']} ayes against {r['nays']} nays"
            tallies = [{"kind": k, "count": n, "names": []}
                       for k, n in (("yes", r["ayes"]), ("no", r["nays"]), ("not voting", r["nv"]), ("excused", r["exc"])) if n]  # fmt: skip
            votes.append({
                "chamber": r["chamber"], "date": r["date"], "measure": bill, "motion": motion,
                "outcome": outcome, "title": None, "context": r["about"] if r["kind"] == "misc" else None,
                "order": None, "emergency": bool(r.get("emergency")), "outcome_basis": basis,
                "notes": [f"azleg.gov's bill status overview ({bill.lower()}o.htm): counts only, no roll call page saved",
                          *([f"moved: {r['about']}"] if r["about"] else [])],
                "url": overview_url.get(bill), "tallies": tallies, "checks": [], "page": None,
            })  # fmt: skip
    return votes


def render(slug: str, year: int, votes: list[dict], folder: str) -> str:
    votes = sorted(votes, key=lambda v: (["senate", "house"].index(v["chamber"]), v["date"] or "9", v["measure"] or ""))
    fm = {
        "kind": "floor-votes",
        "session": slug,
        "year": year,
        "version": 1,
        "source": f"azleg.gov's bill status roll calls ({folder}, as the bill-text crawl saved them)",
        "source_url": [],
        "sha256": [],
        "votes": len(votes),
        "checks_failed": sum(1 for v in votes if v["checks"]),
        "sworn_in": [],
    }
    out = [
        frontmatter.dump(fm),
        "",
        "The floor roll calls azleg.gov's bill status pages printed for the session (`azlex_tools.bill_status.bill_status_votes`), "
        "each member's name as printed. The date is the bill status overview's for that reading where its counts are "
        "the roll call's; a note says why one is undated. The outcome is the overview's printed result where it gives one, "
        "else counted against a majority of the chamber.",
        "",
    ]
    for chamber in ("senate", "house"):
        mine = [v for v in votes if v["chamber"] == chamber]
        if not mine:
            continue
        out += [f"## {'Senate' if chamber == 'senate' else 'House'}", ""]
        for v in mine:
            out += [f"### {' · '.join(x for x in (v['date'] or 'undated', v['measure'], v['motion'], v['outcome']) if x)}", ""]
            out.append(f"- outcome basis: {v['outcome_basis']}")
            if v.get("emergency"):  # the overview's EMER "E": the emergency clause voted with the reading
                out.append("- emergency: yes")
            if v.get("context"):
                out.append(f"- context: {v['context']}")
            if v.get("url"):
                out.append(f"- url: {v['url']}")
            for n in v["notes"]:
                out.append(f"- note: {n}")
            for b in v["tallies"]:
                out.append(f"- {b['kind']} {b['count']}: {', '.join(b['names'])}")
            for c in v["checks"]:
                out.append(f"- check: {c}")
            out.append("")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    return bill_texts.session_main(
        argv,
        __doc__,
        read_session=read_session,
        render=render,
        out_name=journal_votes.OUT_NAME,
        max_legislature=47,
        urls=_urls,
        describe=lambda votes: f"{len(votes)} roll calls, {sum(1 for v in votes if v['date'])} dated",
        held=lambda out: "holds the journals' votes" if out.exists() and "bill status" not in out.read_text()[:400] else None,
        write_help="write floor-votes.md beside each session lacking the journals'",
    )


if __name__ == "__main__":
    raise SystemExit(main())
