"""Standing committee rosters from the Senate and House journals.

On a legislature's first day the presiding officer announces the standing committees, and the journal prints them
(``scripts/spiders/journals.py`` fetches the journals): a committee's name in capitals, then its chair and vice
chair, then its members::

    APPROPRIATIONS
    John Kavanagh, Chairman; Jake Hoffman, Vice-chairman; Lela Alston, Ken Bennett, ...      (Senate, 2023)

    APPROPRIATIONS
    Cobb, Chair; Kavanagh, Vice Chair
    Chávez, Fernandez, Friese, Hoffman, Kaiser, ...                                        (House, 2021)

The House prints surnames (with an initial where two members share one); the Senate full names. A journal of a
legislature's second year often prints no roster at its start; the House's has one at its end ("HOUSE STANDING
COMMITTEES – 2022"), as the year closed. ``rosters`` finds the first printed roster (the start's, else the end's).

    uv run python -m azlex_tools.journals.journal_committees data/research/journals/senate-2023.pdf
"""

from __future__ import annotations

import argparse
import bisect
import re
import sys
import unicodedata
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import cast

import pymupdf

_ROLE = re.compile(r"^(Vice[- ]?(?:Chair(?:man|woman|person)?)|Chair(?:man|woman|person)?|Co-?Chair(?:man)?)$", re.I)
_LIST = re.compile(r"Chair(?:man|woman|person)?\s*[;,]\s*[^;\n]{3,60},\s*Vice", re.I)
_RUNNING = re.compile(
    r"^(?:JOURNAL OF THE (?:SENATE|HOUSE)|HOUSE STANDING COMMITTEES\b.*|SENATE STANDING COMMITTEES\b.*"
    r"|\d{1,4}|(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),? .*\d{4}|\w+ Day"
    # the year-end roster's title, split by its columns: "HOUSE STANDING" / "COMMITTEES", "FIFTY-SEVENTH LEGISLATURE"
    # / "– FIRST REGULAR SESSION"
    r"|(?:HOUSE|SENATE) STANDING|COMMITTEES|STANDING COMMITTEES OF THE|HOUSE OF REPRESENTATIVES|\d{4}-\d{4}|[A-Z]+-\s?[A-Z]+ LEGISLATURE|[A-Z]+ LEGISLATURE|[–-]?\s*[A-Z]+ (?:REGULAR|SPECIAL) SESSION)$"
)
_HEADING = re.compile(r"^[A-Z][A-Z&,'’.\- ]{2,}$")


def roster_runs(doc) -> list[list[int]]:
    """Runs of pages with chair-and-vice-chair lists: a run opens on a page with two or more and goes on while the
    next page has one (a roster's last committees)."""
    counts = [len(_LIST.findall(p.get_text())) for p in doc]
    runs, i = [], 0
    while i < len(counts):
        if counts[i] >= 2:
            run = [i]
            while run[-1] + 1 < len(counts) and counts[run[-1] + 1] >= 1:
                run.append(run[-1] + 1)
            runs.append(run)
            i = run[-1] + 1
        else:
            i += 1
    return runs


def parse(text: str) -> list[dict]:
    """(committee, role, name) rows from a roster's text."""
    lines = [l.strip() for l in text.splitlines()]
    lines = [l for l in lines if l and not _RUNNING.match(l)]
    blocks: list[tuple[str, list[str]]] = []
    for line in lines:
        if _HEADING.match(line) and "CHAIR" not in line:
            if blocks and not blocks[-1][1]:  # a name wrapped over two lines: "NATURAL RESOURCES, ENERGY &" / "WATER"
                blocks[-1] = (f"{blocks[-1][0]} {line}", [])
            else:
                blocks.append((line, []))
        elif blocks:
            blocks[-1][1].append(line)
    out = []
    for name, body in blocks:
        # a line that ends on an officer's title ends its clause: "Cobb, Chair; Kavanagh, Vice Chair" / "Espinoza,
        # Fernandez, ..." (House, 2019-2022), not "Vice Chair Espinoza"
        text = " ".join(f"{l};" if re.search(r"\bChair(?:man|woman|person)?\s*$", l, re.I) else l for l in body)
        if not re.search(r"\bChair", text, re.I):
            continue  # not a roster: the run's surrounding text
        names: list[list[str]] = []
        for tok in re.split(r"\s*[;,]\s*", text):
            tok = tok.strip(" *.")
            # a joint committee's chairman of a year ("Senator Ron Gould, Chairman 2011"): the title, the year aside
            tok = re.sub(r"^((?:Vice[- ]?)?Chair(?:man|woman|person)?)\s+\d{4}$", r"\1", tok, flags=re.I)
            if not tok:
                continue
            if (
                not _ROLE.match(tok)
                and (m := re.fullmatch(r"(.+?)\s+((?:Vice[- ]?)?Chair(?:man|woman|person)?)", tok))
                and not re.fullmatch(r"Vice|Co-?", m[1], re.I)
            ):
                tok, title = m[1], m[2]  # "Livingston Chair" (House, 2018): a comma lost before the title
                names.append([tok, "vice chair" if title.lower().startswith("vice") else "chair"])
                continue
            if _ROLE.match(tok) and names:
                names[-1][1] = (
                    "vice chair" if tok.lower().startswith("vice") else "co-chair" if tok.lower().startswith("co") else "chair"
                )
            elif _ROLE.match(tok):
                continue  # a title with no name before it is no member
            elif re.fullmatch(r"(?:Jr|Sr|II|III|IV)", tok) and names:
                names[-1][0] += f", {tok}."
            elif (
                re.search(r"[A-Za-zÀ-ÿ]", tok)
                and len(tok) <= 40
                and not re.search(r"\b(?:the|of|and|by|was|were|announced)\b", tok)
            ):
                names.append([tok, "member"])
        out += [
            {
                "committee": " ".join(name.split()).title().replace(" And ", " and ").replace(" Of ", " of "),
                "role": role,
                "name": n,
            }
            for n, role in names
        ]
    return out


def _fold(s: str) -> str:
    return re.sub(r"[^a-z ]", "", unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()).strip()


def full_names(rows: list[dict], members: list[str]) -> list[dict]:
    """The House prints surnames ("Cobb", "A. Hernandez", "Stahl Hamilton"): each is the session's member whose name
    ends with it (and starts with its initial), where exactly one does; else it is kept as printed."""
    out = []
    for r in rows:
        printed = r["name"]
        m = re.match(r"^([A-Z])\.\s+(.+)$", printed)
        initial, surname = (m.group(1), m.group(2)) if m else (None, printed)
        key = _fold(surname)

        # the member's surname, not the end of the name as written: "ALLEN, John" (2018) is no match for "John"
        def sur(n):
            return _fold(n.split(",")[0]) if "," in n else _fold(n)

        found = [n for n in members if sur(n) == key or sur(n).endswith(" " + key)]
        if initial:
            given = lambda n: _fold(n.split(",", 1)[1]) if "," in n else _fold(n)  # "HERNANDEZ, Alma" -> "alma"
            found = [n for n in found if given(n)[:1] == initial.lower()]
        out.append({**r, "name": found[0] if len(found) == 1 else printed, "printed": printed})
    return out


def page_text(page) -> str:
    """A roster page's text, column by column where it prints two committees side by side (the House's year-end
    roster: "APPROPRIATIONS" over its members at the left, "LAND, AGRICULTURE & RURAL AFFAIRS" over the
    subcommittee's at the right, both on one line of the text layer); else the page's text as it reads."""
    mid = page.rect.width / 2
    words = page.get_text("words")  # x0, y0, x1, y1, word, block, line, word number
    by_line: dict[tuple[int, int], list] = {}
    for w in words:
        by_line.setdefault((w[5], w[6]), []).append(w)
    lines: dict[tuple[int, int, int], list] = {}
    for (b, ln), ws in by_line.items():
        ws = sorted(ws, key=lambda x: x[0])
        # a line crosses to the right column only over the gutter: a gap of 30 points or more at the middle ("MILITARY
        # AFFAIRS AND PUBLIC SAFETY" runs across it with no gap)
        cut = next((i for i in range(1, len(ws)) if ws[i][0] >= mid - 10 and ws[i][0] - ws[i - 1][2] >= 30), None)
        if ws[0][0] >= mid - 10:
            lines[(1, b, ln)] = ws
        elif cut is None:
            lines[(0, b, ln)] = ws
        else:
            lines[(0, b, ln)], lines[(1, b, ln)] = ws[:cut], ws[cut:]
    # two columns: a committee's name in capitals starts a line right of the middle
    right_heads = [
        ws for (col, _, _), ws in lines.items() if col and _HEADING.match(" ".join(x[4] for x in ws)) and len(ws[0][4]) > 2
    ]
    if len(right_heads) < 2:
        return page.get_text()
    out = []
    for col in (0, 1):
        mine = sorted((ws for k, ws in lines.items() if k[0] == col), key=lambda ws: (round(ws[0][1]), ws[0][0]))
        out += [" ".join(x[4] for x in sorted(ws, key=lambda x: x[0])) for ws in mine]
    return "\n".join(out)


def rosters(pdf: Path) -> tuple[list[dict], list[int]]:
    """The first run of pages that reads as a roster (five committees or more, each with a chair). A House journal's
    year-end roster goes on with the Senate's ("SENATE STANDING COMMITTEES"): those pages are the other chamber's,
    whose own journal prints them, and are left out."""
    doc = pymupdf.open(pdf)
    other = "SENATE" if Path(pdf).stem.startswith("house") else "HOUSE"
    for pages in roster_runs(doc):
        # "SENATE STANDING COMMITTEES" (2018 on), "STANDING COMMITTEES OF THE SENATE" (2016)
        head = rf"^\s*(?:{other}\s+STANDING\s+COMMITTEES|STANDING\s+COMMITTEES\s+OF\s+THE\s+{other})"
        pages = [i for i in pages if not re.search(head, cast(str, doc[i].get_text()), re.M)]
        if not pages:
            continue
        rows = parse("\n".join(page_text(doc[i]) for i in pages))
        if len({r["committee"] for r in rows if r["role"] == "chair"}) >= 5:
            return rows, [i + 1 for i in pages]
    return [], []


# "GABALDÓN, ROSANNA (D) District 21", 'SHOPE, THOMAS "T.J."(R) District 16', "JACKSON JR., JACK (D) District 2";
# the 2007 scan's OCR reads a district's digits as letters: "GRAY, LINDA (R) District IO", "O'HALLERAN, TOM (R)
# District I" (``district_number``)
_SENATOR = re.compile(r"^([A-ZÀ-Þ][A-Za-zÀ-ÿ'’ .-]+?),\s*(.+?)\s*\(([RDI])\)\s*District\s+([\dIlO]{1,2})\s*$", re.M)


def district_number(printed: str) -> int:
    """A district as ``_SENATOR`` reads it, its digits as the OCR may read them: "IO" is 10, "I" and "l" are 1."""
    return int(printed.translate(str.maketrans("IlO", "110")))


_INDEX_RUNNING = re.compile(r"(?m)^\s*(?:INDEX OF SENATORS|\d{1,4})\s*$")
# a seat list ends at the next heading ("Statutory Committees:", "Personal Privilege:", "Explanation of vote:") or at
# the row of stars that closes an entry (2007-2012)
_SECTION = re.compile(r"\n\s*(?:(?:[A-Z][a-z]+ )+Committees?:|Personal Privilege:|Explanation of [Vv]ote:|\*)|\Z")
# what an entry prints after its seats without a heading of its own: "Excused from voting ..... 292", "Presided as
# President Pro Tempore", "Approval granted by the President to participate in floor session remotely" (2021), a
# page's running head ("450 INDEX OF SENATORS"), a dot leader
_INDEX_TAIL = re.compile(
    r"\s+(?:Excused from voting|Presided as|Approval granted|Personal Privilege|(?:\d{1,4}\s+)?INDEX OF SENATORS)\b|\s*\.{5,}"
)
_DATE = re.compile(
    r"(January|February|March|April|May|June|July|August|September|October|November|December)\s*,?\s*(\d{1,2}),?\s*(\d{4})"
)
_MONTHS = {
    m: i for i, m in enumerate("January February March April May June July August September October November December".split(), 1)
}


def _seat(text: str) -> tuple[str, str] | None:
    """(committee, role) of one seat in a senator's list, or None for a stand-in's seat. "Rules, Chairman (appointed
    Chairman February 27, 2025)" is the chair from that day ("chair from 2025-02-27"); "Education (temporarily appointed
    June 6, 2023)" stood in for an absent member and is no seat; "Public Safety, Vice-chairman (temporarily appointed
    as Chairman March 26, 2025)" is the vice chair's seat, the stand-in's part left out."""
    notes = re.findall(r"\(([^)]*)\)", text)
    name = re.sub(r"\([^)]*\)?", " ", text)
    name = " ".join(name.split()).strip(" ,")
    lasting = [n for n in notes if "appointed" in n.lower() and "temporar" not in n.lower()]
    if (
        notes
        and not lasting
        and all("temporar" in n.lower() and not re.search(r"chair", n, re.I) for n in notes if "appointed" in n.lower())
        and any("appointed" in n.lower() for n in notes)
    ):
        return None
    role = "member"
    m = re.match(r"(.*?),\s*((?:Vice[- ]\s*)?Chair(?:man|woman|person)?|Co-?Chair(?:man)?)\s*$", name, re.I)
    if m:
        name, word = m.group(1), m.group(2).lower()
        role = "vice chair" if word.startswith("vice") else "co-chair" if word.startswith("co") else "chair"
    if lasting and (d := _DATE.search(lasting[-1])):
        role = f"{role} from {d.group(3)}-{_MONTHS[d.group(1)]:02d}-{int(d.group(2)):02d}"
    return (name, role) if re.search(r"[A-Za-z]", name) else None


def senate_index(pdf: Path) -> tuple[list[dict], list[int]]:
    """The standing committee seats of each senator in the Senate journal's "Index of Senators" (2007 on), the
    session's record at its close: a senator's heading ("KERR, SINE (R) District 13"), the bills they sponsored,
    then "Committee Appointments" with "Standing Committees: Natural Resources, Energy and Water, Chairman; Rules".
    A senator appointed during the session has their seats here though the roster printed at its start lacks them.
    Each row's ``name`` is the heading's ("Sine Kerr"); ``printed`` is the heading as printed."""
    doc = pymupdf.open(pdf)
    # the running head on a line of its own, not the table of contents' "INDEX OF SENATORS ........ 491"
    pages = [
        i
        for i, p in enumerate(cast("Iterable[pymupdf.Page]", doc))
        if re.search(r"(?m)^\s*INDEX OF SENATORS\s*$", cast(str, p.get_text()))
    ]
    text = "\n".join(_INDEX_RUNNING.sub("", cast(str, doc[i].get_text())) for i in pages)
    heads = list(_SENATOR.finditer(text))
    out = []
    for h, nxt in zip(heads, heads[1:] + [None]):
        body = text[h.end() : nxt.start() if nxt else len(text)]
        m = re.search(r"Standing Committees:", body)
        if not m:
            continue
        rest = body[m.end() :]
        seats = " ".join(rest[: cast("re.Match[str]", _SECTION.search(rest)).start()].split())
        surname = " ".join(w if re.search(r"[a-z]", w) else w.title() for w in h.group(1).split())  # "McCOMISH" kept
        given = h.group(2).title()
        seats = _INDEX_TAIL.split(seats)[0]
        for part in re.split(r";(?![^(]*\))", seats):
            got = _seat(part)
            if got:
                out.append({"committee": got[0], "role": got[1], "name": f"{given} {surname}", "printed": h.group(0).strip()})
    return _known_committees(out), [i + 1 for i in pages]


def _known_committees(rows: list[dict]) -> list[dict]:
    """Each seat on a committee two senators or more sit on. A list printed with commas ("Federalism, Mandates and
    Fiscal Responsibility, State Debt and Budget Reform, Transportation", 2015) is split into such committees; a name
    no other senator's list has, and that does not split, is left out."""
    seen: dict[str, set] = {}
    for r in rows:
        seen.setdefault(r["committee"], set()).add(r["name"])
    known = {c for c, names in seen.items() if len(names) >= 2}
    out = []
    for r in rows:
        if r["committee"] in known:
            out.append(r)
            continue
        parts, words = [], r["committee"].split(", ")
        while words:
            n = next((n for n in range(len(words), 0, -1) if ", ".join(words[:n]) in known), 0)
            if not n:
                break
            parts.append(", ".join(words[:n]))
            words = words[n:]
        if parts and not words and r["role"] == "member":
            out += [{**r, "committee": c} for c in parts]
    return out


# --- the House journal's index of members -----------------------------------------------------------------------
# "DUNN, TIMOTHY M.  (R) District 13 (appointed to office 2/13/2018 to fill vacancy)" then "Member of Committees on
# Energy, Environment and Natural Resources; Land, Agriculture and Rural Affairs; Transportation and Infrastructure
# (appointed to committees 2/19/18)" (2015 on; the 2009 and 2014 indexes print no seats)
_MEMBER = re.compile(
    r"^([A-ZÀ-Þ][A-Za-zÀ-ÿ'’ .-]+?),\s*([^\n(]+?)\s*\(([RDI])\)\s*District\s+(\d+)[ \t]*(\([^)]*(?:\n[^)]*)?\))?", re.M
)
_HOUSE_RUNNING = re.compile(r"(?m)^\s*(?:\d{1,4}\s+)?INDEX TO HOUSE JOURNAL(?:\s+\d{1,4})?\s*$")
# the seat list ends at a blank line (the joint and other committees follow), the bills, or a "personal privilege"
_HOUSE_SEATS_END = re.compile(r"\n\s*\n|Bills, memorials|\n\s*personal privilege|\n\s*\*\*")
ETHICS = "House Ethics Committee"  # the name the members' pages give it (2023 on)
_NUMERIC_DATE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{2}(?:\d{2})?)\b")


def _numeric_date(text: str, year: int) -> str | None:
    """ "2/19/18" or "2/13/2018" as 2018-02-19; a date of another year than the session's (or its December before) is
    not trusted."""
    m = _NUMERIC_DATE.search(text)
    if not m:
        return None
    y = int(m.group(3))
    y = y + 2000 if y < 100 else y
    if y not in (year, year - 1):
        return None
    return f"{y}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"


def house_index(pdf: Path, year: int) -> tuple[list[dict], list[int]]:
    """The standing committee seats of each representative in the House journal's index (2015 on), the session's
    record at its close, like the Senate's index of senators (``senate_index``). A seat a member was appointed to
    mid-session carries its date: "(appointed to committees 2/19/18)" on the whole list is "member from
    2018-02-19", "Banking and Insurance, Chair (appointed Chair 2/19/18)" is "chair from 2018-02-19", and "(removed
    upon expulsion 2/1/18)" ends every seat ("chair until 2018-02-01"). A stand-in's seat ("temporarily appointed
    ...") is no seat. Names of committees are as printed: the caller keeps those its roster knows."""
    doc = pymupdf.open(pdf)
    pages = [i for i, p in enumerate(cast("Iterable[pymupdf.Page]", doc)) if "INDEX TO HOUSE JOURNAL" in cast(str, p.get_text())]
    # the pages naming seats, for the label: the index's subject pages share its running head
    seated = [i + 1 for i in pages if re.search(r"Member of Committees? on", cast(str, doc[i].get_text()))]
    return house_index_seats("\n".join(cast(str, doc[i].get_text()) for i in pages), year), seated or [i + 1 for i in pages]


def house_index_seats(text: str, year: int) -> list[dict]:
    """``house_index``'s seats from the index pages' text."""
    text = _HOUSE_RUNNING.sub("", text)
    heads = list(_MEMBER.finditer(text))
    out = []
    for h, nxt in zip(heads, heads[1:] + [None]):
        body = text[h.end() : nxt.start() if nxt else len(text)]
        m = re.match(r"\s*Member of Committees? on\s+", body)
        if not m:
            continue
        rest = body[m.end() :]
        end = _HOUSE_SEATS_END.search(rest)
        seats = " ".join(rest[: end.start() if end else len(rest)].split())
        whole = " ".join(((h.group(5) or "") + " " + seats).split())
        start = end_ = None
        # "appointed to committees 2/19/18", "assigned to committees 2/15/21", else the day they were appointed to the
        # seat in the House ("Appointed 1/31/24 to fill the vacancy")
        if a := re.search(r"(?:appointed|assigned) to (?:the )?committees?,?\s*(?:on\s+)?([\d/]+)", whole, re.I) or re.search(
            r"appointed\s+(?:on\s+)?(\d{1,2}/\d{1,2}/\d{2,4})\s+to fill", whole, re.I
        ):
            start = _numeric_date(a.group(1), year)
        if r := re.search(
            r"(?<!who )\b(?:removed upon expulsion|resigned|expelled|deceased|died)\b(?:\s+(?:on|effective))?\s*,?\s*(\d{1,2}/\d{1,2}/\d{2,4})",
            whole,
            re.I,
        ):
            end_ = _numeric_date(r.group(1), year)
        surname = " ".join(w if re.search(r"[a-z]", w) else w.title() for w in h.group(1).split())
        given = " ".join(h.group(2).split()).title()
        for part in re.split(r";(?![^(]*\))", seats):
            notes = re.findall(r"\(([^)]*)\)?", part)
            name = " ".join(re.sub(r"\([^)]*\)?|\)", " ", part).split()).strip(" ,.;")
            if not name or not name[0].isupper() or re.search(r"\d", name) or re.match(r"temporar", name, re.I):
                continue
            role = "member"
            rm = re.match(r"(.*?),\s*((?:Vice[- ]\s*)?Chair(?:man|woman|person)?|Co-?Chair(?:man)?)\s*$", name, re.I)
            if rm:
                name, word = rm.group(1), rm.group(2).lower()
                role = "vice chair" if word.startswith("vice") else "co-chair" if word.startswith("co") else "chair"
            # "(appointed Chair 2/19/18)": the chair from that day; a stand-in's note leaves the seat as it is
            own = next(
                (
                    n
                    for n in notes
                    if re.match(r"\s*appointed\b", n, re.I) and not re.search(r"temporar|vacancy|to fill", n, re.I)
                ),
                None,
            )
            when = _numeric_date(own, year) if own else None
            if when:
                role = f"{role} from {when}"
            elif start:
                role = f"{role} from {start}"
            if end_:
                role = f"{role} until {end_}"
            out.append(
                {"committee": name, "role": role, "name": f"{given} {surname}", "printed": h.group(0).split("(")[0].strip()}
            )
        # the House Ethics Committee, in the list of other committees after the standing ones: "House Ethics
        # Committee, Chair; Joint Legislative Audit Committee"
        others = " ".join(re.split(r"Bills, memorials", rest)[0].split())
        if e := re.search(r"House Ethics Committee(?:,\s*((?:Vice[- ]\s*)?Chair(?:man|woman|person)?))?", others):
            word = (e.group(1) or "").lower()
            role = "vice chair" if word.startswith("vice") else "chair" if word else "member"
            if start:
                role = f"{role} from {start}"
            if end_:
                role = f"{role} until {end_}"
            out.append(
                {
                    "committee": ETHICS,
                    "role": role,
                    "name": f"{given} {surname}",
                    "printed": h.group(0).split("(")[0].strip(),
                }
            )
    return out


# --- the House Speaker's changes to committees -------------------------------------------------------------------
# "BUSINESS ON THE SPEAKER'S DESK": "Speaker Mesnard announced that Member Kelli Butler would replace Member Isela
# Blanc on the House Administration Committee." Most such announcements seat a stand-in for a day ("temporarily",
# "for Monday, March 1, 2021"): those are left out.
_WHO = r"(?:former\s+)?(?:Members?|Representatives?|Mr\.|Ms\.|Mrs\.|member)"
_NAME = r"[A-ZÀ-Þ][\wÀ-ÿ'’.-]+(?:\s+(?!and\b|was\b|is\b|would\b|will\b|were\b)[A-ZÀ-Þ][\wÀ-ÿ'’.-]*){0,3}"
_NAMES = rf"{_NAME}(?:\s*(?:,|and)\s*{_NAME})*"
# a clause's committees run to the next change it makes: "... from the Committee on X and was appointed to ...",
# "... to the Committee on X, the appointment of Member ...", "... on X and replaced Member ..."
_COMMITTEES = (
    r"(?P<c>.+?)(?=\s+and\s+(?:was\s+|would be\s+|is\s+)?(?:appointed|Appointed|removed|replaced|assigned)\b"
    r"|,?\s+(?:and\s+)?the\s+(?:appointment|removal|formation)\b|,?\s+and\s+(?:Members?|Representatives?|Mr\.|Ms\.|Mrs\.)\s|$)"
)
# "... removed from the Committee on X and was appointed to the Committee on Y": the same member's new seat
_THEN_APPOINTED = re.compile(r"\s+and\s+(?:was\s+|would be\s+)?[Aa]ppointed\s+to\s+" + _COMMITTEES)
_CHANGES = [
    (
        "replace",
        re.compile(
            rf"{_WHO}\s+(?P<a>{_NAME})\s+(?:replaced|would replace|will replace|replaces)\s+{_WHO}\s+(?P<b>{_NAME})"
            rf"\s+(?:on|as a member of)\s+{_COMMITTEES}"
        ),
    ),
    ("remove", re.compile(rf"{_WHO}\s+(?P<a>{_NAMES})\s+(?:was|would be|is|were)\s+removed\s+from\s+{_COMMITTEES}")),
    (
        "appoint",
        re.compile(
            rf"{_WHO}\s+(?P<a>{_NAMES})\s+(?:was|would be|is|were|will be)\s+(?:appointed|assigned)\s+"
            rf"(?:as\s+(?P<chair>Chairman)\s+of\s+|to\s+(?:fill\s+the\s+vacanc(?:y|ies)\s+on\s+)?){_COMMITTEES}"
        ),
    ),
    ("appoint", re.compile(rf"the appointment of {_WHO}\s+(?P<a>{_NAMES})\s+to\s+{_COMMITTEES}")),
    ("remove", re.compile(rf"the removal of {_WHO}\s+(?P<a>{_NAMES})\s+from\s+{_COMMITTEES}")),
]
_WEEKDAYS = "Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday"
_TEMPORARY = re.compile(
    rf"temporar|temporally|\bonly\b|for today|for the duration|Conference Committee|Sine Die|did not|withdrawn"
    rf"|\b(?:for|on)\s+(?:(?:{_WEEKDAYS}),?\s+)?(?:{'|'.join(_MONTHS)})\s+\d{{1,2}}|\bfor\s+(?:{_WEEKDAYS})\b",
    re.I,
)
_UNTIL = re.compile(rf"\b(?:through|until)\s+(?:(?:{_WEEKDAYS}),?\s+)?((?:{'|'.join(_MONTHS)})\s+\d{{1,2}},?\s*\d{{4}})")


def _date_of(text: str) -> str | None:
    m = _DATE.search(text)
    return f"{int(m.group(3)):04d}-{_MONTHS[m.group(1)]:02d}-{int(m.group(2)):02d}" if m else None


def speaker_changes(text: str, day: str, committees: list[str]) -> list[dict]:
    """The lasting changes an announcement makes, each ``{name, committee, change, date}``: ``change`` "from" (the
    member sits on the committee from ``date``) or "until" (left it that day). Committees are those of
    ``committees`` (the session's House committees) the clause names; a clause naming none is left out."""
    body = re.sub(r"\s+", " ", text)
    lead = re.match(r"^.*?announced\s+(?:that,?\s*)?(?:without objection,\s*)?(?:[^:;]*:\s*)?", body)
    if _TEMPORARY.search(lead.group(0) if lead else ""):
        return []  # "announced the following temporary standing committee changes: ..."
    body = body[lead.end() :] if lead else body
    folded = {c: _fold_name(c) for c in committees}

    def named(text: str) -> list[str]:
        f = " " + _fold_name(text) + " "
        found = [c for c, fc in folded.items() if fc and f" {fc} " in f]
        # "Appropriations" within "Appropriations Subcommittee on Education" is that subcommittee
        return [c for c in found if not any(c != o and f" {folded[c]} " in f" {folded[o]} " for o in found)]

    out = []
    for clause in re.split(r";|\.\s+(?=[A-Z])", body):
        if _TEMPORARY.search(clause):
            continue
        until = _UNTIL.search(clause)
        for kind, pat in _CHANGES:
            for m in pat.finditer(clause):
                if re.search(r"(?i)sub\s*committee", m.group("c")) and not any("ubcommittee" in c for c in named(m.group("c"))):
                    continue  # "the Appropriations Sub Committees on education; ...": not the standing committees
                if kind == "replace":
                    people = [(m.group("a"), "from"), (m.group("b"), "until")]
                else:
                    names = re.split(r"\s*(?:,|\band\b)\s*", m.group("a"))
                    people = [(n, "from" if kind == "appoint" else "until") for n in names if n]
                seats = [(c, change, n) for c in named(m.group("c")) for n, change in people]
                if kind == "remove" and (then := _THEN_APPOINTED.match(clause, m.end("c"))):
                    seats += [(c, "from", n) for c in named(then.group("c")) for n, _ in people]
                for c, change, n in seats:
                    row = {"name": n.strip(), "committee": c, "change": change, "date": day}
                    if kind == "appoint" and m.groupdict().get("chair"):
                        row["role"] = "chair"
                    out.append(row)
                    if until and change == "from":
                        out.append({**row, "change": "until", "date": _date_of(until.group(1))})
    seen, uniq = set(), []
    for r in out:
        k = (r["name"], r["committee"], r["change"])
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    # a member both seated and unseated on one committee the same day: the announcement is not read right
    both = {(r["name"], r["committee"]) for r in uniq if r["change"] == "from" and r["date"] == day} & {
        (r["name"], r["committee"]) for r in uniq if r["change"] == "until" and r["date"] == day
    }
    return [r for r in uniq if (r["name"], r["committee"]) not in both]


# --- the Senate President's stand-ins -----------------------------------------------------------------------------
# "APPOINTMENTS BY THE PRESIDENT": "Senator Kerr was temporarily appointed to the Committee on Finance and Commerce for
# today, January 22, 2024." (2024), "President Yarbrough temporarily appointed Senator Sonny Borrelli to the Committee on
# Judiciary on Thursday, February 16, 2017.", "Senator Leach was appointed to the Committee on Rules temporarily to
# replace Senator Eddie Farnsworth for Tuesday, May 21, 2019.", "The President announced the following appointments to
# temporarily replace Senator Mendez until January 28, 2022: Senator Gonzales to the Committee on Government, Senator
# Steele to the Committee on Finance and ...": a senator seated for a day (or to a day), who holds no seat
# "temporarily", or a seat for one named day: "appointed to the Committee on Appropriations for Thursday, June 13, 2024"
_STAND_IN = re.compile(r"(?i)temporar|\bfor\s+(?:today|(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b)")
_STOOD_IN = re.compile(
    r"\b(?P<replaced>replace\s+)?Senator\s+(?P<name>[A-Z][\w'’.-]*(?:\s+[A-Z][\w'’.-]*){0,2}?)"
    r"(?=\s+(?:[a-z]|to\b|as\b|on\b|for\b)|[,.:]|$)"
)
_COMMITTEE_ON = re.compile(r"\bCommittee\s+on\s+")
_RANGE_UNTIL = re.compile(r"\buntil\s+(?:(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),?\s+)?" + _DATE.pattern)


def stand_ins(sentences: Iterable[tuple[str | None, str]]) -> list[dict]:
    """The senators the President seats on a committee for a day, each ``{name, committee, first, last}`` from the
    journal's sentences (``(day, sentence)``, the day the journal prints for it): ``committee`` is the sentence's words
    from the committee's name on (a name's end is not marked: "Transportation, Technology and Missing Children to
    replace"), folded; ``first`` and ``last`` the days it names ("for today, January 22, 2024"; "until January 28,
    2022" from the day it was announced), else the journal's day."""
    out = []
    for day, s in sentences:
        s = re.sub(r"\s+", " ", s)
        # an appointment's sentence, not a bill's history in the index, which runs on for pages without a full stop
        if len(s) > 800 or not _STAND_IN.search(s) or not _COMMITTEE_ON.search(s) or not re.search(r"(?i)\bappoint", s):
            continue
        until = _RANGE_UNTIL.search(s)
        senators = list(_STOOD_IN.finditer(s))
        on = list(_COMMITTEE_ON.finditer(s))
        for i, c in enumerate(on):
            # the days this appointment names: those after its committee, up to the next one's (a list of the House's
            # messages, each dated, can run into the sentence before it)
            days = [
                d
                for m in _DATE.finditer(s, c.end(), on[i + 1].start() if i + 1 < len(on) else len(s))
                if (d := _date_of(m.group(0)))
            ]
            if until:
                first, last = day, _date_of(until.group(0))
            elif days:
                first, last = min(days), max(days)
            else:
                first = last = day
            if not first or not last:
                continue
            who = [m for m in senators if m.end() <= c.start() and not m.group("replaced")]
            # the senator stood in for: "to temporarily replace Senator Mesnard" after the committee, up to the next
            # one's; else a list's "to temporarily replace Senator Mendez until ...:" before it
            end = on[i + 1].start() if i + 1 < len(on) else len(s)
            replaced = [m for m in senators if m.group("replaced") and c.end() <= m.start() < end] or [
                m for m in senators if m.group("replaced") and m.end() <= c.start()
            ]
            if who:
                out.append(
                    {
                        "name": who[-1].group("name"),
                        "committee": _fold_name(s[c.end() : c.end() + 80]),
                        "first": first,
                        "last": last,
                        "replaced": replaced[0].group("name") if replaced else None,
                    }
                )
    return out


def _senate_lines(pdf: Path) -> list[tuple[str | None, str]]:
    """(day, line) of a Senate journal's text lines, the day the page head prints."""
    from azlex_tools.journals import journal_votes

    return [(day, line.strip()) for _, day, _, line in journal_votes.lines(pymupdf.open(pdf))]


def _sentences(lines: list[tuple[str | None, str]]) -> list[tuple[str | None, str]]:
    """The journal's sentences, each with the day of the page head it falls under."""
    parts, offsets, days, at = [], [], [], 0
    for day, line in lines:
        offsets.append(at)
        days.append(day)
        parts.append(line)
        at += len(line) + 1
    text = " ".join(parts)
    sentences, at = [], 0
    for m in re.finditer(r"(?<=\.)\s+(?=[A-Z])|$", text):
        start, at = at, m.end()
        i = bisect.bisect_right(offsets, start) - 1
        sentences.append((days[i] if i >= 0 else None, text[start : m.start()]))
    return sentences


def senate_stand_ins(pdf: Path) -> list[dict]:
    """``stand_ins`` of a Senate journal: its sentences, each with the day of the page head it falls under."""
    return stand_ins(_sentences(_senate_lines(pdf)))


def appointments(sentences: Iterable[tuple[str | None, str]]) -> list[dict]:
    """The lasting committee appointments in a Senate journal's sentences, each ``{name, committee, day, replaced}``:
    a sentence that appoints a senator to a "Committee on" with none of a stand-in's marks (``_STAND_IN``: "temporarily",
    "for today", "for Monday, ..."), as "The President announced that Senator Mesnard was appointed to the Committee on
    Finance to replace Senator Gray". ``committee`` is folded from the committee's name on, as in ``stand_ins``;
    ``replaced`` is the senator named after the appointee ("Senator Gray to replace Senator Pace and Senator Quezada
    to replace Senator Stahl Hamilton to the Committee on Ethics"), else a list's ("the following appointments to
    replace Senator Mendez: Senator Gonzales to the Committee on Government, ...")."""
    out = []
    for day, s in sentences:
        s = re.sub(r"\s+", " ", s)
        if not day or len(s) > 800 or _STAND_IN.search(s) or not re.search(r"(?i)\bappoint", s):
            continue
        senators = list(_STOOD_IN.finditer(s))
        on = list(_COMMITTEE_ON.finditer(s))
        for i, c in enumerate(on):
            start = on[i - 1].end() if i else 0
            end = on[i + 1].start() if i + 1 < len(on) else len(s)
            here = [m for m in senators if start <= m.start() and m.end() <= c.start()]
            after = [m for m in senators if m.group("replaced") and c.end() <= m.start() < end]
            for j, m in enumerate(here):
                if m.group("replaced"):
                    continue
                nxt = here[j + 1] if j + 1 < len(here) else None
                ahead = [x for x in senators if x.group("replaced") and x.end() <= m.start()]
                replaced = (nxt if nxt and nxt.group("replaced") else None) or (after or ahead[-1:] or [None])[0]
                out.append(
                    {
                        "name": m.group("name"),
                        "committee": _fold_name(s[c.end() : c.end() + 80]),
                        "day": day,
                        "replaced": replaced.group("name") if replaced else None,
                    }
                )
    return out


def committee_key(name: str) -> str:
    """A committee's name folded for matching with the chamber's name off: the member pages' "Senate Ethics" is the
    journal's "Committee on Ethics"."""
    return re.sub(r"^senate\s+", "", _fold_name(name))


def senate_ethics_roster(lines: Sequence[tuple[str | None, str]]) -> list[str]:
    """The senators of the Senate Ethics Committee the journal prints after its standing committees at the session's
    start, a list of its own ("SENATE ETHICS COMMITTEE:", then "Senator Sine Kerr, Chairman", "Senator Tyler Pace",
    ...): the first such list, the names without "Senator" and a title."""
    texts = [t for _, t in lines]
    for i, t in enumerate(texts):
        if re.fullmatch(r"SENATE ETHICS COMMITTEE:?", t):
            names = []
            for u in texts[i + 1 :]:
                m = re.fullmatch(r"Senator\s+(.+?)(?:,\s*(?:Vice[- ])?Chair(?:man|woman|person)?)?", u)
                if not m:
                    break
                names.append(m[1])
            if names:
                return names
    return []


def senate_index_ethics(pdf: Path) -> dict[str, bool]:
    """Each senator the Senate journal's "Index of Senators" lists on the Senate Ethics Committee among their statutory
    committees, by the heading's name ("Sine Kerr"): True for a seat, False for a temporary appointment ("Senate Ethics
    Committee (temporarily appointed February 2, 2021)"; "Senate Ethics, Chairman (temporarily replaced Senator Kerr as
    Chairman)")."""
    doc = pymupdf.open(pdf)
    pages = [
        i
        for i, p in enumerate(cast("Iterable[pymupdf.Page]", doc))
        if re.search(r"(?m)^\s*INDEX OF SENATORS\s*$", cast(str, p.get_text()))
    ]
    return index_ethics("\n".join(_INDEX_RUNNING.sub("", cast(str, doc[i].get_text())) for i in pages))


def index_ethics(text: str) -> dict[str, bool]:
    """``senate_index_ethics`` of the index's text."""
    heads = list(_SENATOR.finditer(text))
    out = {}
    for h, nxt in zip(heads, heads[1:] + [None]):
        body = " ".join(text[h.end() : nxt.start() if nxt else len(text)].split())
        m = re.search(
            r"Statutory Committees:(.*?)(?:Personal Privilege|Explanation of [Vv]ote|Approval granted|Presided|Excused|$)", body
        )
        e = m and re.search(r"Senate Ethics(?: Committee)?(?:,\s*Chairman)?\s*(\([^)]*\))?", m[1])
        if e:
            surname = " ".join(w if re.search(r"[a-z]", w) else w.title() for w in h.group(1).split())
            out[f"{h.group(2).title()} {surname}"] = not re.search(r"(?i)temporar", e[1] or "")
    return out


def senate_record(pdf: Path) -> dict:
    """What a Senate journal says of each senator's seats beside its stand-ins, for telling a stand-in's member-page
    seat from a seat: ``opening``, (name, committee) of the rosters printed at the session's start, the Ethics
    Committee's included; ``closing``, those of the "Index of Senators" at its close (a lasting Ethics seat only);
    ``appointed``, its lasting appointments (``appointments``); ``ethics_read``, whether the index lists the Ethics
    Committee at all."""
    lines = _senate_lines(pdf)
    rows, _ = rosters(pdf)
    index, _ = senate_index(pdf)
    ethics = senate_index_ethics(pdf)
    opening = [(r["name"], r["committee"]) for r in rows] + [(n, "Senate Ethics") for n in senate_ethics_roster(lines)]
    closing = [(r["name"], r["committee"]) for r in index] + [(n, "Senate Ethics") for n, held in ethics.items() if held]
    return {"opening": opening, "closing": closing, "appointed": appointments(_sentences(lines)), "ethics_read": bool(ethics)}


def _fold_name(s: str) -> str:
    from azlex_tools.textkeys import unaccent

    # accents off before the filter: "Gabaldón" is gabaldon, not "gabaldo n"
    return re.sub(r"[^a-z]+", " ", unaccent(s).lower().replace("&", " and ")).strip()


def speaker_announcements(pdf: Path) -> list[tuple[int, str | None, str]]:
    """(page, day, paragraph) of each announcement by the Speaker (or Speaker Pro Tempore) of a change to a
    committee's members."""
    from azlex_tools.journals import journal_votes

    rows = journal_votes.lines(pymupdf.open(pdf))
    out, para, start = [], [], None
    for page, day, _, line in rows + [(0, None, None, "")]:
        if line:
            if not para:
                start = (page, day)
            para.append(line)
            continue
        if para:
            assert start is not None  # set with the paragraph's first line
            t = re.sub(r"\s+", " ", " ".join(para))
            if (
                re.match(r"Speaker[^.]{0,80}announced", t)
                and re.search(r"(?i)committee", t)
                and re.search(r"appoint|remov|replac|assign", t)
            ):
                out.append((start[0], start[1], t))
        para = []
    return out


def main(argv: list[str] | None = None) -> int:
    assert __doc__ is not None
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("pdfs", nargs="+", type=Path)
    args = ap.parse_args(argv)
    for pdf in args.pdfs:
        rows, pages = rosters(pdf)
        committees = sorted({r["committee"] for r in rows})
        print(
            f"{pdf.name}: pages {pages[:1] + pages[-1:]}, {len(committees)} committees, {len(rows)} seats, "
            f"{sum(r['role'] == 'chair' for r in rows)} chairs",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
