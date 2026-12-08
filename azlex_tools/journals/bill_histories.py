"""Sponsors from the journals' histories of bills.

Each chamber's journal closes with a history of every bill it handled, opened by the measure's number, its
sponsors and its short title::

    SENATE BILL 1088, by Senators Burns, Bee, Blendu, Huppenthal: Verschoor - elderly; respite care; technical
    correction (now: appropriations; capital outlay)                                                   (2007)

    SENATE BILL 1062, Senators Finchem: Farnsworth, Rogers; Representative Martinez - legal tender; cryptocurrency
                                                                                                       (2025)

Every name before the colon is a prime sponsor (several until 2016), of either chamber ("Senators Barto, ..., Yee;
Representative Steele: Senators Biggs, ..." makes Steele a prime, 2013 SB1374), those after it co-sponsors. With no
colon, the first group's names are all prime sponsors and, in the House's journal, a group after a semicolon the
other chamber's co-sponsors; in the Senate's journal every group's names are primes (validated against apps.azleg.gov,
2008-2016). The Senate's journals (2007-2025) give every Senate bill and the House bills sent to the Senate; the House's
(2015-2025) every House bill and the Senate bills it received. A measure is read from the journal of the chamber it
began in where that journal holds it.

    uv run python -m azlex_tools.journals.bill_histories data/research/journals --root ars
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import cast

import pymupdf

from azlex_tools import frontmatter
from azlex_tools.journals import journal_votes

OUT_NAME = "bill-sponsors.md"
_KINDS = {
    "BILL": "B",
    "CONCURRENT RESOLUTION": "CR",
    "JOINT RESOLUTION": "JR",
    "CONCURRENT MEMORIAL": "CM",
    "JOINT MEMORIAL": "JM",
    "RESOLUTION": "R",
    "MEMORIAL": "M",
}
_HEAD = re.compile(
    r"^(SENATE|HOUSE) (BILL|CONCURRENT RESOLUTION|JOINT RESOLUTION|CONCURRENT MEMORIAL|JOINT MEMORIAL|RESOLUTION|MEMORIAL)"
    r" (\d{4}),\s*(?:by\s+)?(?=(?:Senators?|Representatives?)\b)(.*)$"
)
# the end of an entry's head: the first dated action ("1/10", "1-24", "Prefiled: 1/7", "12/21", "Introduced: 1-31")
_ACTION = re.compile(r"^(?:\d{1,2}[/-]\d{1,2}\b|Prefiled\b|Introduced:)")  # "Introduced: 1-31" (House, 2016 on)
_GROUP = re.compile(r"^(Senators?|Representatives?)\s+(.*)$")
_LOOSE_HEAD = re.compile(r"^(?:SENATE|HOUSE)\s+(?:BILL|CONCURRENT|JOINT|RESOLUTION|MEMORIAL)\b")
_VETOED = re.compile(r"^(?:\d{1,2}/\d{1,2}\s+)?(?:Governor\s+)?vetoed\b", re.I)
_APPROVED = re.compile(r"^(?:\d{1,2}/\d{1,2}\s+)?(?:Approved by (?:the )?Governor|Governor's signature)\b", re.I)
_HISTORY_HEAD = re.compile(r"^\s*(?:\d{1,4}\s+)?HISTORY OF (?:HOUSE|SENATE) (?:BILLS|RESOLUTIONS|MEASURES)(?:\s+\d{1,4})?\s*$")


def head_parts(text: str) -> tuple[str, str | None]:
    """(sponsors, short title) of an entry's head after the measure's number: the title follows the first " - " or
    " -- " outside a name ("Ugenti-Rita", "Blackwater-Nygren" keep theirs)."""
    # the OCR's other separators before a title, which starts in lower case: "Waring-vehicle license tax", "Miranda -vote
    # by mail", "Waring. serious offenses", "O'Halleran .. domestic relations", "Gray L · private investigator
    # licensing", "Schapira • noncertificated school employees" (2007 Senate)
    m = re.search(
        r"\s+-{1,2}\s+|\s+-{1,2}$|\s+[–—]\s+|\s*[·•]\s+|(?<=[a-z])\s?-{1,2}\s?(?=[a-z0-9])|(?<=[a-z])\s?\.{1,2}\s+(?=[a-z])",
        text,
    )
    if not m:
        return text.strip(), None
    return text[: m.start()].strip(), text[m.end() :].strip() or None


# a journal's cross-references after the short title: "elderly homeowners; class six property  - See HB 2028; SB 1475,
# Ch 222", "... - .Identical to SB 1314", "... - see HB's 2052, 2246"; they name other measures, not this one's subject
# (a strike-everything's "- now: legal presence; traffic violations" is its title and stays)
# (2015-2025 journals also print it closed up or with no dash: "...; purpose-Identical to SB 1350", "gifted pupils;
# funding Identical to SB 1105", "nursing shortage; workforce preparation; planIdentical to HB 2633")
# a 2025 entry with an en dash, or with the cross-reference and no title at all ("– See SB 1424, Ch 69"; "See HB 2972")
_CROSS_REFERENCE = re.compile(
    r"(?:\s+[-\u2013\u2014]{1,2}\s+\.?(?:See|Identical\s+to)\b"
    r"|[\s.\-\u2013\u2014]*Identical\s+to(?:\s+[HS][BCJMR]{1,2}(?![a-z])|\s*$)"
    r"|(?:^|\s*[-\u2013\u2014]{1,2})\s*See\s+[HS][BCJMR]{1,2}'?s?\b).*$",
    re.I | re.S,
)


def short_title(title: str | None) -> str | None:
    """A history's short title without the journal's cross-references to other measures."""
    if not title:
        return title
    return _CROSS_REFERENCE.sub("", title).strip() or None


# the last year the Senate journal's colon-less heads name every sponsor prime: primes on apps.azleg.gov in 2008, 2013,
# 2015 and 2016, co-sponsors after the semicolon in 2019 (SB1472) and 2023; 2017-2018 print no such head
SENATE_ALL_PRIME_UNTIL = 2016


def sponsors(text: str, journal: str | None = None, year: int | None = None) -> list[dict]:
    """The sponsors an entry's head names, each ``{name, chamber, role}``: "Senators Finchem: Farnsworth, Rogers;
    Representative Martinez" is Finchem prime, Farnsworth and Rogers co-sponsors (Senate), Martinez a co-sponsor
    (House)."""
    out = []
    # a note after the names ("Fann (introduced with permission of Committee on Rules)", 2020) is no name's; a
    # district is
    # closed, so an OCR'd "(" ("Kirkpatric!(", 2007) takes nothing after it
    text = re.sub(r"\s*\((?!\d{1,2}\))[^()]{0,120}\)", " ", text)  # "Farnsworth D (16)" keeps its district
    # "Senator Kavanagh:  Representative Terech": a chamber's title opens its own group, whatever comes before it
    # (a colon before a title still ends the primes: it stays on the group before it)
    text = re.sub(r":\s*(?=(?:Senators?|Representatives?)\s)", ":; ", text)
    text = re.sub(r"\s*[:;,]?\s*\b(?=(?:Senators?|Representatives?)\s)", "; ", text).lstrip("; ")
    # the prime sponsors are every name before the colon, of either chamber: "Senators Barto, ..., Yee; Representative
    # Steele: Senators Biggs, ..." (2013 SB1374: Steele is a prime). With no colon, the first group's.
    colon = ":" in text
    past = False  # the colon seen
    for n, group in enumerate(g.strip() for g in text.split(";") if g.strip()):
        m = _GROUP.match(group)
        if not m:
            continue
        chamber = "senate" if m.group(1).startswith("Senator") else "house"
        rest = m.group(2)
        if colon and not past and ":" in rest:
            prime, co = rest.split(":", 1)
            past = True
        elif colon and not past:
            prime, co = rest, ""
        elif not colon and (n == 0 or (journal == "senate" and (year is None or year <= SENATE_ALL_PRIME_UNTIL))):
            # no colon: the first group's names are primes; in the Senate's journal every group's are (2008 HB2132
            # "Representatives McLain, Burges, Groe; Senator Aguirre", 2013 HB2096, 2015 SB1274: all primes on
            # apps.azleg.gov), while the House's prints co-sponsors after a semicolon (2023 HB2063 "Representative
            # Martinez; Senators Carroll, Shope", which the Senate's prints with a colon)
            prime, co = rest, ""
        else:
            prime, co = "", rest.replace(":", ",")
        for role, names in (("prime", prime), ("cosponsor", co)):
            for name in journal_votes.names(names):
                # not a heading printed where a sponsor would be ("Representative HOUSE OF REPRESENTATIVES", 2024)
                if re.search(r"[A-Za-z]{2}", name) and not re.fullmatch(r"[A-Z]+(?:\s+[A-Z]+)+", name):
                    out.append({"name": name, "chamber": chamber, "role": role})
    return out


def _join_heads(
    rows: Sequence[tuple[int, str | None, tuple | None, str]],
) -> list[tuple[int, str | None, tuple | None, str]]:
    """A head a justified line set a word a line ("SENATE" / "BILL" / "1198," / "by" / "Senators", 2016) as one line."""
    out, i = [], 0
    while i < len(rows):
        if rows[i][3] in ("SENATE", "HOUSE"):
            for n in range(2, 10):
                joined = " ".join(r[3] for r in rows[i : i + n] if r[3])
                if _HEAD.match(joined):
                    out.append((*rows[i][:3], joined))
                    i += n
                    break
            else:
                out.append(rows[i])
                i += 1
            continue
        out.append(rows[i])
        i += 1
    return out


def parse(rows: Sequence[tuple[int, str | None, tuple | None, str]], year: int, journal: str | None = None) -> list[dict]:
    """The entries of a journal's histories of bills (``journal_votes.lines``): measure, session, page, sponsors and
    short title as printed."""
    rows = _join_heads(rows)
    out, i = [], 0
    while i < len(rows):
        page, _, sess, line = rows[i]
        m = _HEAD.match(line)
        if not m:
            # an entry's head this does not read ("SENATE BILL 1o34, ..."): what follows is not the last entry's
            if out and _LOOSE_HEAD.match(line):
                out[-1].setdefault("approved", None)
                out[-1].setdefault("vetoed", None)
            # "4/28" / "Approved by Governor ....... 312", "2/16" / "Governor vetoed ..... 183" (the Senate's
            # histories): the entry's approval or veto
            for key, pattern in (("approved", _APPROVED), ("vetoed", _VETOED)):
                if out and pattern.match(line) and key not in out[-1]:
                    d = re.match(r"(\d{1,2})/(\d{1,2})\b", line) or (i and re.fullmatch(r"(\d{1,2})/(\d{1,2})", rows[i - 1][3]))
                    if d and 1 <= int(d[1]) <= 12 and 1 <= int(d[2]) <= 31:
                        out[-1][key] = f"{year:04d}-{int(d[1]):02d}-{int(d[2]):02d}"
                        out[-1][key + "_page"] = page
            i += 1
            continue
        parts, j = [m.group(4)], i + 1
        # a justified head can set a word a line ("Velasquez:" / "Senator" / "Contreras;", 2016), and run onto the
        # next page under its running head ("HISTORY OF HOUSE BILLS")
        while j < len(rows) and j < i + 24 and not _ACTION.match(rows[j][3]) and not _HEAD.match(rows[j][3]):
            if rows[j][3] and not _HISTORY_HEAD.match(rows[j][3]):
                parts.append(rows[j][3])
            j += 1
        text = re.sub(r"(?<=[A-Za-z])-\s+(?=[a-z])", "", " ".join(parts))
        text = re.sub(r"(?<=[A-Za-z])-\s+(?=[A-Z][a-z])", "-", text)  # "Ugenti-" / "Rita" at a line's end
        names, title = head_parts(text)
        title = short_title(title)
        measure = m.group(1)[0] + _KINDS[m.group(2)] + m.group(3)
        session = journal_votes.slug_from_year(year, *sess) if sess else journal_votes.tosa.regular_slug(year)
        out.append(
            {
                "measure": measure,
                "session": session,
                "page": page,
                "title": title,
                "sponsors": sponsors(names, journal, year),
                "printed": names,
            }
        )
        i = j
    _unglue(out)
    return out


# a word no name of a sponsor starts with a lower-case letter ("de", "la" and "van" do)
_TITLE_WORD = re.compile(r"\s(?!(?:de|la|van|von|del|da)\b)[a-z]")


def _unglue(entries: list[dict]) -> None:
    """The last sponsor of an entry whose short title runs onto the name with no separator ("Waringnational guard",
    "Gray Ltechnical correction", "Brown Navajo multipurpose building", 2007 Senate; "Livingston general
    appropriations act", 2025 House): the name is the longest the same journal prints clean elsewhere that the run
    begins with, the rest the entry's title where it has none; with no such name, left as printed."""
    known = sorted(
        {s["name"] for e in entries for s in e["sponsors"] if not _TITLE_WORD.search(s["name"])}, key=len, reverse=True
    )
    for e in entries:
        if not e["sponsors"] or not _TITLE_WORD.search(name := e["sponsors"][-1]["name"]):
            continue
        k = next((k for k in known if len(k) < len(name) and name.startswith(k) and not name[len(k)].isupper()), None)
        if k is None:
            continue
        e["sponsors"][-1]["name"] = k
        if not e["title"]:
            e["title"] = name[len(k) :].strip(' -.·•"') or None


def from_pdf(pdf: Path) -> list[dict]:
    chamber, year = Path(pdf).stem.split("-")
    # (journal_votes.lines declares the session str, but a page's session is a (number, kind) tuple)
    got = parse(
        cast("list[tuple[int, str | None, tuple | None, str]]", journal_votes.lines(pymupdf.open(pdf), int(year))),
        int(year),
        chamber,
    )
    for e in got:
        e["journal"] = chamber
    return got


def choose(entries: list[dict]) -> list[dict]:
    """One entry per session and measure: the journal of the chamber the measure began in where it holds one (its
    own history is the full one), else the other's; an entry naming no sponsor gives way to one that does."""
    best: dict[tuple[str, str], dict] = {}
    for e in entries:
        k = (e["session"], e["measure"])
        own = e["journal"][0].upper() == e["measure"][0]
        rank = (bool(e["sponsors"]), own)
        if k not in best or rank > best[k]["_rank"]:
            best[k] = {**e, "_rank": rank}
    # the approval the Senate's history records, whichever chamber's entry is kept
    for e in entries:
        k = (e["session"], e["measure"])
        for key in ("approved", "vetoed"):
            if e.get(key) and not best[k].get(key):
                best[k] = {**best[k], key: e[key], key + "_page": e[key + "_page"], key + "_journal": e["journal"]}
    return [{k: v for k, v in e.items() if k != "_rank"} for e in best.values()]


def render(slug: str, year: int, entries: list[dict], sources: list[dict]) -> str:
    fm = {
        "kind": "bill-sponsors",
        "session": slug,
        "year": year,
        "version": 1,
        "source": "; ".join(f"the {s['chamber'].title()} journal's history of bills ({s['year']})" for s in sources),
        "source_url": [s["url"] for s in sources],
        "measures": len(entries),
        "sponsors": sum(len(e["sponsors"]) for e in entries),
    }
    out = [
        frontmatter.dump(fm),
        "",
        "Each measure's sponsors as the journals' histories of bills print them (`azlex_tools.journals.bill_histories`): every "
        "name before the colon a prime sponsor, of either chamber, the rest co-sponsors.",
        "",
        "| measure | journal | page | sponsor | chamber | role | title |",
        "|---|---|---|---|---|---|---|",
    ]
    for e in sorted(entries, key=lambda e: (e["measure"][0], e["measure"][1:-4], int(e["measure"][-4:]))):
        title = (e["title"] or "").replace("|", "/")
        for s in e["sponsors"] or [{"name": "", "chamber": "", "role": ""}]:
            out.append(
                f"| {e['measure']} | {e['journal']} | {e['page']} | {s['name']} | {s['chamber']} | {s['role']} | {title} |"
            )
    acted = [(e, key) for e in entries for key in ("approved", "vetoed") if e.get(key)]
    if acted:
        out += [
            "",
            "## The Governor's action",
            "",
            "The day each measure's approval or veto is recorded in a history of bills (the Senate's prints it: \"4/28 "
            'Approved by Governor", "2/16 Governor vetoed"). The printed session laws\' own approval line is the act\'s '
            "date; this fills one they lack, and names the bills a veto letter does not.",
            "",
            "| measure | journal | page | action | date |",
            "|---|---|---|---|---|",
        ]
        for e, key in sorted(acted, key=lambda a: (a[0]["measure"][0], a[0]["measure"][1:-4], int(a[0]["measure"][-4:]), a[1])):
            out.append(f"| {e['measure']} | {e.get(key + '_journal') or e['journal']} | {e[key + '_page']} | {key} | {e[key]} |")
    return "\n".join(out) + "\n"


_ACTION_ROW = re.compile(r"^\| ([A-Z]+\d+) \| (senate|house) \| (\d+) \| (approved|vetoed) \| (\d{4}-\d{2}-\d{2}) \|$")


def load_actions(path: Path) -> list[dict]:
    """The governor's actions in a ``bill-sponsors.md``'s "The Governor's action" table: ``{measure, journal, page,
    action, date}``."""
    _, body = frontmatter.read(path)
    return [
        {"measure": m[1], "journal": m[2], "page": int(m[3]), "action": m[4], "date": m[5]}
        for line in body.splitlines()
        if (m := _ACTION_ROW.match(line))
    ]


def load_approvals(path: Path) -> dict[str, tuple[str, str, int]]:
    """measure -> (approved, journal, page)."""
    return {a["measure"]: (a["date"], a["journal"], a["page"]) for a in load_actions(path) if a["action"] == "approved"}


_ROW = re.compile(r"^\| ([A-Z]+\d+) \| (senate|house) \| (\d+) \| ([^|]*) \| (senate|house|) \| (prime|cosponsor|) \| (.*) \|$")


def load_session(path: Path) -> tuple[dict, list[dict]]:
    """(front matter, rows) of a ``bill-sponsors.md``: one row per measure and sponsor."""
    fm, body = frontmatter.read(path)
    rows = []
    for line in body.splitlines():
        if m := _ROW.match(line):
            rows.append(
                {
                    "measure": m.group(1),
                    "journal": m.group(2),
                    "page": int(m.group(3)),
                    "name": m.group(4).strip(),
                    "chamber": m.group(5) or None,
                    "role": m.group(6) or None,
                    "title": short_title(m.group(7).strip()),
                }
            )
    return fm, rows


def main(argv: list[str] | None = None) -> int:
    assert __doc__ is not None
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("folder", type=Path)
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    meta = {}
    if (args.folder / "journals.jsonl").exists():
        for line in (args.folder / "journals.jsonl").read_text().splitlines():
            r = json.loads(line)
            meta[Path(r["pdf"]).name] = r
    entries, sources = [], {}
    for pdf in sorted(args.folder.glob("*-[12][0-9][0-9][0-9].pdf")):
        got = from_pdf(pdf)
        chamber, year = pdf.stem.split("-")
        print(f"{pdf.name}: {len(got)} entries, {sum(1 for e in got if not e['sponsors'])} with no sponsor read", file=sys.stderr)
        entries += got
        for e in got:
            sources.setdefault(e["session"], [])
            src = {"chamber": chamber, "year": int(year), "url": (meta.get(pdf.name) or {}).get("url")}
            if src not in sources[e["session"]]:
                sources[e["session"]].append(src)
    by_slug: dict[str, list[dict]] = {}
    for e in choose(entries):
        by_slug.setdefault(e["session"], []).append(e)
    if args.dry_run:
        return 0
    for slug, got in sorted(by_slug.items()):
        dirs = sorted(args.root.glob(f"*/{slug}"))
        if not dirs:
            print(f"{slug}: no session folder, {len(got)} measures not written", file=sys.stderr)
            continue
        year = int(dirs[0].parent.name)
        (dirs[0] / OUT_NAME).write_text(render(slug, year, got, sources[slug]), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
