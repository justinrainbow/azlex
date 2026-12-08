"""The members of a session from the rosters at the front of its House and Senate journals (born-digital, 2014 on).

A session whose Session Laws volume is not printed yet has no roster of its own (``azlex_tools.people.rosters`` reads the
volumes). Each chamber's journal prints both chambers' members at its front, as a table::

    District  County     Member         Party  Home City        (House journal, 2025)
    14        Maricopa   Laurin Hendrix R      Gilbert
    DISTRICT  REPRESENTATIVE  PARTY  HOME CITY                   (Senate journal, 2025)
    13        WENINGER, Jeff  R      Chandler

The words are placed in the header's columns; a district and its counties stand for the lines under them. A member
is kept where both journals list them, by name, with the same district and party, and the House journal's row is
written (it prints the counties). The result is ``members.md``, read by the index like a volume's roster.

A session with a volume roster has the members as they stood when the volume went to press. The journals print theirs
after the session, with a note on each member who left and who took the seat ("Don Shooter (expelled 2/1/2018)").
A member the volume lacks who left on or after the day the session convened sat in it: ``--departed`` writes those
beside the volume's roster as ``members-departed.md``, which the index adds to the session's members. One who left
before (Steve Montenegro, resigned December 15, 2017, before the 2018 session) is not added.

The House journal's front also has a leadership page, with the second whip a volume's roster leaves out and notes on
who stepped down and when ("Andrés Cano stepped down on June 14, 2023"). ``--leadership`` writes it beside the
volume's roster as ``leadership.md``; the index gives those roles to members the roster gives none, and the journal's
wording replaces a roster role that names the same office.

    uv run python -m azlex_tools.journals.journal_members --year 2025 --session 57th-legislature-1st-regular-session
    uv run python -m azlex_tools.journals.journal_members --year 2024 --session 56th-legislature-2nd-regular-session --departed
    uv run python -m azlex_tools.journals.journal_members --year 2023 --session 56th-legislature-1st-regular-session --leadership
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import cast

from azlex_tools import frontmatter
from azlex_tools.people import persons, rosters

JOURNALS = Path("data/research/journals")
DEPARTED_NAME = "members-departed.md"
LEADERSHIP_NAME = "leadership.md"
SOURCE = "journal"
VERSION = 1
# a journal's address: the chambers post them (scripts/spiders/journals.py)
URLS = {
    "senate": "https://www.azsenate.gov/SenateJournals/{year}%20Senate%20Journal.pdf",
    "house": "https://www.azhouse.gov/HouseJournals/{year}%20House%20Journal.pdf",
}
_HEADS = {
    "district": re.compile(r"^district$", re.I),
    "county": re.compile(r"^county$", re.I),
    "member": re.compile(r"^(?:member|representative|senator)s?$", re.I),
    "party": re.compile(r"^party$", re.I),
    "home": re.compile(r"^home$", re.I),
}
_CHAMBER = re.compile(r"MEMBERS\s+OF\s+THE\s+(SENATE|HOUSE\s+OF\s+REPRESENTATIVES)", re.I)


def journal_id(chamber: str, year: int) -> str:
    """The id a journal is cited by in the index (``journals.node_id``): it has no Arizona Memory item."""
    return f"{chamber}-journal-{year}"


def page_rows(page, chamber: str) -> list[dict]:
    """The member rows of one roster page: words placed in the header's columns, line by line."""
    # not the page's number at its foot ("v", "vi")
    words = [(w[0], w[1], w[4]) for w in page.get_text("words") if w[1] < page.rect.height - 70]
    lines: dict[int, list[tuple[float, str]]] = {}
    for x, y, t in words:
        key = next((k for k in lines if abs(k - y) < 3), round(y))
        lines.setdefault(key, []).append((x, t))
    ys = sorted(lines)
    head_y = next((y for y in ys if sum(any(r.match(t) for r in _HEADS.values()) for _, t in lines[y]) >= 3), None)
    if head_y is None:
        return []
    cols = sorted(
        (x, name) for x, t in lines[head_y] for name, r in _HEADS.items() if r.match(t)
    )  # left edge of each column, in order
    cols = [c for i, c in enumerate(cols) if not i or c[1] != cols[i - 1][1]]

    def column(x: float) -> str:
        return next((name for left, name in reversed(cols) if x >= left - 4), cols[0][1])

    out, district, counties = [], None, []
    for y in ys:
        if y <= head_y:
            continue
        if sorted(lines[y])[0][1].startswith("*") and len(lines[y]) > 3:  # a footnote: the table has ended
            break
        cells: dict[str, list[str]] = {}
        for x, t in sorted(lines[y]):
            cells.setdefault(column(x), []).append(t)
        cell = {k: " ".join(v) for k, v in cells.items()}
        if (d := cell.get("district", "")).isdigit():
            district, counties = int(d), []
        if cell.get("county"):
            counties += [c.strip() for c in cell["county"].split(",") if c.strip()]
        name, party = cell.get("member", "").strip(), cell.get("party", "").strip()
        if name.endswith("*") and not party and out:  # a member appointed to the seat above, under it
            prev = out[-1]
            out.append({**prev, "name": name.rstrip("*").strip(), "home": cell.get("home") or None, "starred": True})
            continue
        if not name or party not in ("R", "D", "I", "L") or district is None:
            if name and out and not party and not cell.get("home"):  # a name over two lines
                out[-1]["name"] += " " + name
            continue
        starred = name.endswith("*")
        name = name.rstrip("*").strip()
        out.append(
            {
                "chamber": chamber,
                "name": name,
                "party": party,
                "district": district,
                "counties": counties,  # the district's counties so far; filled in as its lines are read
                "home": cell.get("home") or None,
                "page": page.number + 1,
                "starred": starred,
            }
        )
    return out


def roster(pdf: Path, first_pages: int = 15) -> list[dict]:
    """Both chambers' members as one journal's front matter lists them."""
    import pymupdf

    doc = pymupdf.open(pdf)
    out, chamber, notes = [], None, []
    for i in range(min(first_pages, len(doc))):
        page = doc[i]
        text = cast(str, page.get_text())
        if m := _CHAMBER.search(text):
            chamber = "senate" if m.group(1).upper() == "SENATE" else "house"
        if chamber:
            out += page_rows(page, chamber)
            # "*Kiana Sears was appointed ... to fill the vacancy left by the resignation of Senator Eva Burch on March
            # 14, 2025." (House journal), "*Sworn in March 31, 2025 to replace Senator Eva Burch ..." (Senate journal),
            # which may stand on the next page of the table
            notes += [
                (chamber, re.sub(r"\s+", " ", n).strip())
                for n in re.findall(r"^\s*\*+\s*(\S.*?)(?=^\s*\*|\Z)", text, re.M | re.S)
            ]
    for m in out:
        m["counties"] = list(dict.fromkeys(m["counties"]))
        starred = m.pop("starred", False)
        sur = (persons.parse_name(m["name"]) or ("",))[0]
        # the note naming the member: the starred one, and the one whose seat they took
        mine = [n for c, n in notes if c == m["chamber"] and sur and sur in persons.fold(n)]
        m["note"] = mine[0] if mine and (starred or len(mine) == 1) else None
    return out


def leadership(pdf: Path, first_pages: int = 15) -> list[tuple[str, str, str]]:
    return leadership_page(pdf, first_pages)[1]


def leadership_page(pdf: Path, first_pages: int = 15) -> tuple[int | None, list[tuple[str, str, str]]]:
    """(chamber, role, name) from the leadership page at the journal's front: each role on its line, the names in
    capitals under it ("Speaker" / "STEVE B. MONTENEGRO"; "Majority Leader (Effective June 27, 2025)" / "JOHN
    KAVANAGH"; "Minority Whips" / "LUPE CONTRERAS" / "MARTIN QUEZADA"). A footnote's stars, before the name or after
    it ("ANDRÉS CANO*"), put its sentence on the role. A vacant office is left out."""
    import pymupdf

    doc = pymupdf.open(pdf)
    for i in range(min(first_pages, len(doc))):
        text = cast(str, doc[i].get_text())
        if not re.search(r"^\s*HOUSE\s+LEADERSHIP\s*$", text, re.M) or "....." in text:
            continue
        out = []
        # each chamber's part has its own footnotes ("*   Andrés Cano stepped down on June 14, 2023" in the House's,
        # "*   Raquel Terán stepped down on March 2, 2023" in the Senate's)
        for m in re.finditer(
            r"^\s*(HOUSE|SENATE)\s+LEADERSHIP\s*$(.*?)(?=^\s*(?:HOUSE|SENATE)\s+LEADERSHIP\s*$|\Z)", text, re.M | re.S
        ):
            chamber, part, role = ("house" if m.group(1) == "HOUSE" else "senate"), m.group(2), None
            notes = {
                st: re.sub(r"\s+", " ", n).strip().rstrip(".") + "."
                for st, n in re.findall(r"^[ \t]*(\*+)[ \t]*([A-Z].*?)(?=\n[ \t]*\n|\n[ \t]*\*|\Z)", part, re.M | re.S)
            }
            for line in (x.strip() for x in part.splitlines()):
                if not line or re.match(r"\*+\s*[A-Z][a-z]", line):  # a footnote
                    continue
                # "DAVID M. GOWAN, Sr.", "THOMAS R. SHOPE, Jr.": the suffix is not in capitals
                bare = re.sub(r",?\s+(?:Sr|Jr)\.?$", "", line.strip("*").strip())
                if bare.upper() == bare and re.search(r"[A-Z]{2}", bare):
                    lead, trail = re.match(r"\**", line), re.search(r"\**$", line)
                    assert lead is not None and trail is not None  # a run of stars, possibly empty, always matches
                    stars = lead.group(0) or trail.group(0)
                    name = line.strip("*").strip()
                    if role and name != "VACANT":
                        out.append((chamber, f"{role} ({notes[stars]})" if stars in notes else role, name))
                elif re.search(r"[a-z]", line):
                    role = re.sub(r"\bWhips\b", "Whip", line)
        return i + 1, out
    return None, []


def with_roles(members: list[dict], roles: list[tuple[str, str, str]]) -> int:
    """Each leader's role on the member of that chamber the name fits (``same`` by name alone); returns how many."""
    n = 0
    for chamber, role, name in roles:
        hits = [
            m
            for m in members
            if m["chamber"] == chamber
            and (a := persons.parse_name(name.title()))
            and (b := persons.parse_name(m["name"]))
            and a[0] == b[0]
            and persons.given_ok(a[1], b[1])
        ]
        if len(hits) == 1:
            hits[0]["role"] = "; ".join(x for x in (hits[0].get("role"), role) if x)
            n += 1
    return n


def same(a: dict, b: dict) -> bool:
    """One member in both journals: the same chamber, district and party, the surname alike to a slip ("Liguori",
    "LIGOURI") and the given names compatible ("Stacey", 'Anastasia "Stacey"')."""
    import difflib

    if (a["chamber"], a["district"], a["party"]) != (b["chamber"], b["district"], b["party"]):
        return False
    na, nb = persons.parse_name(a["name"]), persons.parse_name(b["name"])
    if not (na and nb):
        return False
    given = (
        persons.given_ok(na[1], nb[1])
        or bool(set(persons.nicknames(a["name"])) & set(nb[1]))
        or bool(set(persons.nicknames(b["name"])) & set(na[1]))
    )
    return given and (na[0] == nb[0] or difflib.SequenceMatcher(None, na[0], nb[0]).ratio() >= 0.8)


def agreed(house: list[dict], senate: list[dict]) -> tuple[list[dict], dict]:
    """The House journal's rows that the Senate journal's roster also holds, and a member who left the seat whom
    the appointed member's note names; counts of what each holds alone."""
    kept, matched = [], set()
    for m in house:
        hit = next((i for i, o in enumerate(senate) if i not in matched and same(m, o)), None)
        if hit is not None:
            matched.add(hit)
            kept.append(m)
        elif m.get("note") and (pn := persons.parse_name(m["name"])) and pn[0] in persons.fold(m["note"]):
            kept.append(m)  # "the resignation of Senator Eva Burch": left the seat before the Senate's list
    return kept, {
        "both": len(matched),
        "left_the_seat": len(kept) - len(matched),
        "house_journal_only": len(house) - len(kept),
        "senate_journal_only": len(senate) - len(matched),
    }


_MONTHS: Sequence[str] = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_LEFT = re.compile(
    r"\b(resign\w*|expell?ed|deceased|passed\s+away|died)\b\W{0,6}(?:\w+\s+){0,4}?(?:on\s+)?"
    r"(?:(\d{1,2})/(\d{1,2})/(\d{2,4})|([A-Z][a-z]{2})[a-z]*\.?\s+(\d{1,2}),?\s+(\d{4}))",
    re.I,
)


def left_on(m: dict) -> dt.date | None:
    """The day a member left the seat, from the note on the name ("(Resigned 1/26/24)", "(expelled 2/1/2018)") or
    the journal's footnote ("Frank Pratt passed away September 21, 2021")."""
    sur = (persons.parse_name(m["name"]) or ("",))[0]
    for text in (m["name"], m.get("note") or ""):
        for hit in _LEFT.finditer(text):
            if text is not m["name"] and sur not in persons.fold(text[max(0, hit.start() - 60) : hit.start()]):
                continue  # the footnote's sentence about someone else
            if hit.group(2):
                y = int(hit.group(4))
                return dt.date(y + 2000 if y < 100 else y, int(hit.group(2)), int(hit.group(3)))
            if hit.group(5).lower()[:3] in _MONTHS:
                return dt.date(int(hit.group(7)), _MONTHS.index(hit.group(5).lower()[:3]) + 1, int(hit.group(6)))
    return None


def plain(m: dict) -> dict:
    """The name without its bracketed note ("Laura Terech (Resigned 6/30/24)"), which goes to the note."""
    said = " ".join(re.findall(r"\(([^)]*)\)", m["name"]))
    name = re.sub(r"\s*\([^)]*\)\s*", " ", m["name"]).strip()
    # of the footnote, the sentences on this member: not "Timothy M. Dunn was appointed ...", the successor's
    sur = (persons.parse_name(name) or ("",))[0]
    own = " ".join(x for x in re.split(r"(?<=[a-z0-9]\.)\s+(?=[A-Z])", m.get("note") or "") if sur and sur in persons.fold(x))
    return {**m, "name": name, "note": "; ".join(x for x in (said, own) if x) or None}


def departed(kept: list[dict], volume: list[dict], convened: dt.date) -> list[dict]:
    """The journals' members the volume's roster lacks who left the seat on or after the session convened."""
    out = []
    for m in kept:
        if any(same(m, v) for v in volume):
            continue
        day = left_on(m)
        if day and day >= convened:
            out.append(plain(m))
    return out


def render(sdir: Path, year: int, members: list[dict], counts: dict, left: bool = False) -> str:
    fm = {
        "kind": "members",
        "session": sdir.name,
        "year": year,
        "version": VERSION,
        "source": SOURCE,
        "source_pages": sorted({f"{journal_id('house', year)} p{m['page']}" for m in members}),
        "journal_nodes": [journal_id("house", year)],
        "journal_titles": [f"{year}, Journal of the House of Representatives, State of Arizona"],
        "journal_urls": [URLS["house"].format(year=year)],
        "journal_chambers": ["house,senate"],
        "senate": sum(1 for m in members if m["chamber"] == "senate"),
        "house": sum(1 for m in members if m["chamber"] == "house"),
        "with_district": len(members),
        "readings": ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in counts.items()),
    }
    intro = (
        "Members who left their seat during the session, whom the session's Session Laws roster (`members.md`) does "
        "not list: the front of the House journal lists them with the date (`azlex_tools.journals.journal_members`), where "
        "the Senate journal's roster lists the same member, district and party. The journals are born-digital."
        if left
        else "The members of the Senate and the House of Representatives as the front of the session's House journal "
        "lists them (`azlex_tools.journals.journal_members`), where the Senate journal's roster lists the same member, district "
        "and party: the Session Laws volume of the session is not printed yet. The journals are born-digital."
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
        for m in sorted(rows, key=lambda m: (m["district"], m["name"])):
            lines.append(
                f"| {m['name']} | {m['party']} | {m['district']} | {', '.join(m['counties'])} | {m['home'] or ''} |"
                f" {m['page']} | {m.get('note') or ''} | {m.get('role') or ''} |"
            )
        lines.append("")
    return "\n".join(lines)


def render_leadership(sdir: Path, year: int, page: int, roles: list[tuple[str, str, str]]) -> str:
    fm = {
        "kind": "leadership",
        "session": sdir.name,
        "year": year,
        "version": VERSION,
        "source": SOURCE,
        "source_pages": [f"{journal_id('house', year)} p{page}"],
        "journal_nodes": [journal_id("house", year)],
        "journal_titles": [f"{year}, Journal of the House of Representatives, State of Arizona"],
        "journal_urls": [URLS["house"].format(year=year)],
        "journal_chambers": ["house,senate"],
        "roles": len(roles),
    }
    intro = (
        "The leaders of the Senate and the House of Representatives as the leadership page at the front of the "
        "session's House journal lists them (`azlex_tools.journals.journal_members`), with the journal's notes on who stepped "
        "down and when. The index gives a role to a member of the session's roster who has none (fill-only)."
    )
    lines = [frontmatter.dump(fm), intro, "", "| chamber | role | name |", "|---|---|---|"]
    lines += [f"| {c} | {r} | {n} |" for c, r, n in roles]
    return "\n".join(lines) + "\n"


def load_leadership(path: Path) -> list[tuple[str, str, str]]:
    """(chamber, role, name) rows of a ``leadership.md``."""
    out = []
    for line in frontmatter.read(path)[1].splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 3 and cells[0] in ("house", "senate"):
            out.append((cells[0], cells[1], cells[2]))
    return out


def roles_for(members: list[dict], roles: list[tuple[str, str, str]]) -> dict[int, str]:
    """Index into ``members`` -> the journal's roles of that member ("; " between two), where the name fits one."""
    got: dict[int, list[str]] = {}
    for chamber, role, name in roles:
        a = persons.parse_name(name.title())
        hits = [
            i
            for i, m in enumerate(members)
            if m["chamber"] == chamber
            and a
            and (b := persons.parse_name(m["name"]))
            and a[0] == b[0]
            and persons.given_ok(a[1], b[1])
        ]
        if len(hits) == 1:
            got.setdefault(hits[0], []).append(role)
    return {i: "; ".join(r) for i, r in got.items()}


def offices(role: str) -> list[str]:
    """The offices a role names without the journal's notes: "Minority Leader (Raquel Terán stepped down on March 2,
    2023.)" is the volume's "Minority Leader", which the journal's wording then replaces."""
    return sorted(re.sub(r"\s*\([^)]*\)", "", r).strip() for r in role.split(";"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--session", required=True)
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--journals", type=Path, default=JOURNALS)
    ap.add_argument("--departed", action="store_true", help="beside a volume's roster: the members who left during it")
    ap.add_argument("--leadership", action="store_true", help="beside a volume's roster: the journal's leadership page")
    args = ap.parse_args(argv)
    sdir = args.root / str(args.year) / args.session
    if args.leadership:
        page, roles = leadership_page(args.journals / f"house-{args.year}.pdf")
        if roles:
            assert page is not None  # roles come only with their page
            (sdir / LEADERSHIP_NAME).write_text(render_leadership(sdir, args.year, page, roles), encoding="utf-8")
        print(f"{sdir}: {len(roles)} roles", file=sys.stderr)
        return 0
    if args.departed:
        from azlex_tools import sessions_data

        house = roster(args.journals / f"house-{args.year}.pdf")
        senate = roster(args.journals / f"senate-{args.year}.pdf")
        kept, counts = agreed(house, senate)
        left = departed(kept, rosters.load_session(sdir / rosters.OUT_NAME), sessions_data.load()[args.session].convened)
        out = sdir / DEPARTED_NAME
        if left:
            out.write_text(render(sdir, args.year, left, {**counts, "left_during_the_session": len(left)}, left=True))
        elif out.exists():
            out.unlink()
        print(f"{sdir}: {len(left)} left during the session: {[m['name'] for m in left]}", file=sys.stderr)
        return 0
    # the journals' roster replaces one read from azleg.gov's roster page (azlex_tools.people.member_roster), not a volume's
    if (sdir / rosters.OUT_NAME).exists() and frontmatter.read(sdir / rosters.OUT_NAME)[0].get("source") not in (
        SOURCE,
        "member roster",
    ):
        print(f"{sdir / rosters.OUT_NAME} exists: the volume's roster is the session's", file=sys.stderr)
        return 1
    house = roster(args.journals / f"house-{args.year}.pdf")
    senate = roster(args.journals / f"senate-{args.year}.pdf")
    members, counts = agreed(house, senate)
    counts["roles"] = with_roles(members, leadership(args.journals / f"house-{args.year}.pdf"))
    (sdir / rosters.OUT_NAME).write_text(render(sdir, args.year, members, counts), encoding="utf-8")
    print(f"{sdir}: {counts}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
