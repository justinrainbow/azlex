"""Ballot measure results, from the election results the Session Laws print.

Many volumes print the official canvass of the election before the session: the Secretary of State's proclamation
("the whole number of votes cast for and against each proposed measure was as follows: PROPOSITION 100: A
concurrent resolution ... Yes 440,859 No 649,041"), or tables of the results by county. The split records these
pages in the volume README as ``election_results`` blocks. Here each measure's number, its description and its
statewide votes for and against are read from them (the single-block re-read of the page where one exists, the page
OCR otherwise) and written per session as ``ballot-measures.md``. Candidate races are not read.

A measure the page OCR gives no votes for takes them from the vision-model readings of its pages (``azlex_tools.ocr.vlm``)
only where two independent readers give the same figure for the same measure and the same side, on every page they
read it from (``vlm_votes``); its ``votes from`` names them.

    uv run python -m azlex_tools.elections.elections [--root ars] [--year 2017 ...]
"""

from __future__ import annotations

import argparse
import collections
import json
import re
import sys
from pathlib import Path

from azlex_tools import frontmatter
from azlex_tools.ocr import vlm
from azlex_tools.ocr.azmemory_ingest import back_matter_blocks, back_matter_kind
from azlex_tools.people.rosters import OCR_ROOT

VERSION = 2
OUT_NAME = "ballot-measures.md"
CANVASS_NAME = "ballot-measures-canvass.md"  # the Secretary of State's canvass, read by azlex_tools.elections.sos_canvass

MEASURE = re.compile(
    r"^\W*(?:P?ROPOSITION|PROP\.?|MEASURE|Referendum\s+Measure|Initiative\s+Measure)\s+(?:NO\.?\s*)?(\d{1,3})\b\W*(.*)$", re.I
)  # ">roposition 101:": the P lost (1981)
VOTE = re.compile(r"^\W*(YES|NO|FOR|AGAINST)\b[^\d\n]{0,6}?([\d][\d,. ]{2,})\W*$", re.I)  # "No ’ 56,566", "[No [| 1580101 ‘|"
VOTES_INLINE = re.compile(
    r"\b(YES|FOR)\b[^\d\n]{0,6}?([\d][\d,.]{2,})\D{0,12}?\b(NO|AGAINST)\b[^\d\n]{0,6}?([\d][\d,.]{2,})", re.I
)
ELECTION = re.compile(
    r"(?:(General|Special|Primary)\s+Election)[^.]{0,80}?(\b(?:19|20)\d{2}\b)|(\b(?:19|20)\d{2}\b)\s+(GENERAL|SPECIAL|PRIMARY)\s+ELECTION",
    re.I,
)


# an election's own heading, not a description that names one ("Proposition 303 of the 1998 general election"):
# "2016 GENERAL ELECTION RESULTS", "2016 General Election - Nov 08, 2016", "GENERAL ELECTION 2016"
HEADING_LINE = re.compile(
    r"^\W*(?:(?:19|20)\d{2}\s+)?(?:\w+\s+)?(?:GENERAL|SPECIAL|PRIMARY)\s+ELECTION\b[^a-z]{0,40}$"
    r"|^\W*(?:(?:19|20)\d{2}\s+)?(?:General|Special|Primary)\s+Election\s*[-–—»]\s*\w{3}\.?\s+\d{1,2},?\s+\d{4}\W*$"
)
# a county tally table's heading or a row of its figures read as a measure's description ("2004 General Election -
# November 2, 2004 Compiled and Issued ...", "YES 5.804 E504 ..."): a number read from the table, no measure of its own.
# A real measure's text comes first, the table after it ("Relating to initiative and referendum ... Apache Cochise", 2023)
TALLY_TEXT = re.compile(
    r"^\W*(?:(?:19|20)\d{2}\s+(?:General|Special|Primary)\s+Election\b|(?:YES|NO)\b\W*[\d,.]{3,}|[\d,.]{3,}\s)", re.I
)


MAX_VOTES = 6_000_000  # more than Arizona has ever cast: digits run together by the OCR


def _int(s: str) -> int | None:
    d = re.sub(r"\D", "", s)
    return int(d) if d and int(d) <= MAX_VOTES else None


def page_lines(vol: Path, page_no: int) -> list[str]:
    """A page's lines: the single-block re-read where one is cached (tables keep their rows), else the page OCR."""
    fm, body = frontmatter.read(vol / "pages" / f"p{page_no:04d}.md")
    block = OCR_ROOT / str(fm.get("node_id")) / f"p{page_no:04d}.block.json"
    if block.exists():
        try:
            return [l[2].replace("~~", "") for l in json.loads(block.read_text())["lines"]]
        except (KeyError, ValueError):
            pass
    return [l for l in body.replace("++", "").replace("~~", "").splitlines() if l.strip()]


def results_pages(vol: Path) -> list[int]:
    fm = frontmatter.read(vol / "README.md")[0] if (vol / "README.md").exists() else {}
    pages = {p for kind, lo, hi in back_matter_blocks(fm) if kind == "election_results" for p in range(lo, hi + 1)}
    # from 2016 the results heading runs over the measures' own pages too, which the split keeps as the measures' units
    for f in sorted((vol / "pages").glob("p*.md"))[-400:]:
        if back_matter_kind(frontmatter.read(f)[1]) == "election_results":
            pages.add(int(f.stem[1:]))
    pages |= {p + 1 for p in pages if p + 2 in pages and p + 1 not in pages}  # a page whose head the OCR lost
    return sorted(pages)


def parse(lines: list[tuple[int, str]]) -> list[dict]:
    """The measures and their statewide votes from the results pages' lines, in order.

    A two-column canvass read as one column lists several headings before their descriptions and votes ("PROPOSITION
    300 / 301 / 302 / 303", then each one's text, YES and NO in turn), and a page can open with the end of the last
    page's measure. So the text and votes go to the oldest measure still waiting for its votes: a bare NO line, or a
    TOTAL row, completes it. Where a table prints the counties first, their rows add to the measure and the largest
    yes and no figures (the state's totals) are taken."""
    out, waiting, election = [], [], None
    for i, (page, line) in enumerate(lines):
        e = ELECTION.search(line) or (ELECTION.search(" ".join(l for _, l in lines[i : i + 2])) if election is None else None)
        if e and election is None:
            election = f"{e.group(2) or e.group(3)} {(e.group(1) or e.group(4)).title()}"
            for w in waiting:  # the measures listed above the election's heading ("PROPOSITION 123", 2017)
                w["election"] = w["election"] or election
        elif e and HEADING_LINE.match(line):
            now = f"{e.group(2) or e.group(3)} {(e.group(1) or e.group(4)).title()}"
            if now != election:
                # the next election's results begin ("2016 GENERAL ELECTION RESULTS" after the May special's
                # measures, 2017): a measure of the last one still waiting for its votes has none printed
                waiting = [w for w in waiting if w["election"] == now]
                election = now
        m = MEASURE.match(line)
        if m and re.match(r"(?:of|to|and|or|as|in)\b", m.group(2), re.I):
            m = None  # a description citing a measure ("Proposition 303 of the 1998 general election, Section 1;")
        if m and (same := next((w for w in waiting + out[::-1] if w["number"] == int(m.group(1))), None)):
            # "PROPOSITION 129" and then "PROPOSITION 129: Proposing an amendment ...": one measure (2023); and the
            # heading again atop the measure's later pages is a running head
            if (iv := VOTES_INLINE.search(m.group(2))) and not (same["_yes"] and same["_no"]):
                # "Proposition 104 Yes 385,035 No 406,944" closing the measure's own page (1981)
                same["_yes"].append(_int(iv.group(2)))
                same["_no"].append(_int(iv.group(4)))
                same.setdefault("_at", page)
                waiting = [w for w in waiting if w is not same]
            elif m.group(2).strip(" :.-") and not same["description"]:
                same["description"] = m.group(2).strip(" :.-")
            continue
        if m:
            waiting = [w for w in waiting if not (w["_yes"] or w["_no"])]  # a table's measure is done when the next begins
            if m.group(2).strip(" :.-"):
                waiting = []  # a heading with its own text ("PROPOSITION 306: Amends ...") ends the wait for any before it
            cur = {
                "number": int(m.group(1)),
                "description": m.group(2).strip(" :.-") or None,
                "yes": None,
                "no": None,
                "pages": [page],
                "election": election,
                "_yes": [],
                "_no": [],
            }
            out.append(cur)
            if iv := VOTES_INLINE.search(m.group(2)):  # "Proposition 104 Yes 385,035 No 406,944": a summary row
                cur["_yes"].append(_int(iv.group(2)))
                cur["_no"].append(_int(iv.group(4)))
                cur.setdefault("_at", page)
                cur["description"] = m.group(2)[: iv.start()].strip(" :.-") or None
            else:
                waiting.append(cur)
            continue
        if re.fullmatch(r"\W*TOTALS?\W*", line, re.I) and waiting and not any(w["_yes"] or w["_no"] for w in waiting):
            # a canvass whose state totals stand in a column of their own after the county rows, yes and no for each
            # measure in turn ("TOTAL / 536.365 / 518.349 / 719,554 / 302.195": Props 123 and 124, May 2016)
            figure = lambda t: re.fullmatch(r"\W*\d{1,3}(?:[,.]\d{3})+\W*", t)
            run = 0
            while i + 1 + run < len(lines) and figure(lines[i + 1 + run][1]):
                run += 1
            if run == 2 * len(waiting):  # exactly the column, not a candidates' table ending in TOTAL (1987, 2005)
                figures = [_int(t) for _, t in lines[i + 1 : i + 1 + run]]
                for w, (y, n_) in zip(list(waiting), zip(figures[::2], figures[1::2])):
                    w["_yes"].append(y)
                    w["_no"].append(n_)
                    w.setdefault("_at", page)
                    w["_column"] = True
                waiting = []
                continue
        if not waiting:
            continue
        cur = waiting[0]
        if page not in cur["pages"]:
            cur["pages"].append(page)
        inline = VOTES_INLINE.search(line)
        v = VOTE.match(line)
        if inline or v:
            cur.setdefault("_at", page)
        if inline:
            cur["_yes"].append(_int(inline.group(2)))
            cur["_no"].append(_int(inline.group(4)))
            if re.match(r"^\W*(?:TOTALS?|STATE)\b", line, re.I) or inline.start() == 0:
                waiting.pop(0)  # the state's total, or a measure's only row
        elif v:
            yes = v.group(1).upper() in ("YES", "FOR")
            (cur["_yes"] if yes else cur["_no"]).append(_int(v.group(2)))
            if cur["_yes"] and cur["_no"]:
                waiting.pop(0)  # both votes read, in either order ("[No | 1580101", "| Yes | 723,138")
        elif not cur["_yes"] and not cur["_no"] and len(cur["description"] or "") < 600 and re.search(r"[a-z]{3}", line):
            cur["description"] = " ".join(filter(None, [cur["description"], line.strip()]))
    # a totals column read for measures whose figures are far above the other measures' turnout is another table's
    # (1991's "Proposition 303": a race's 2.9 million votes in an election of about one million)
    top = lambda xs: max((x for x in xs if x), default=0)
    turnout = max((top(c["_yes"]) + top(c["_no"]) for c in out if not c.get("_column")), default=0)
    for c in out:
        if c.pop("_column", False) and turnout and top(c["_yes"]) + top(c["_no"]) > 1.15 * turnout:
            c["_yes"], c["_no"] = [], []
    named = collections.Counter(c["number"] for c in out)  # a number headed twice may be another's misread (1976: 103 as 105)
    merged: dict[int, dict] = {}
    for c in out:
        c["named"] = named[c["number"]]
        ys, ns = [x for x in c.pop("_yes") if x], [x for x in c.pop("_no") if x]
        c["yes"], c["no"] = (max(ys) if ys else None), (max(ns) if ns else None)
        if c["yes"] and c["no"] and min(c["yes"], c["no"]) < 0.02 * max(c["yes"], c["no"]):
            # no statewide measure has gone fifty to one: the smaller figure is misread ("NO 77", "No | 1.1898")
            c["yes" if c["yes"] < c["no"] else "no"] = None
        c["passed"] = (c["yes"] > c["no"]) if c["yes"] is not None and c["no"] is not None else None
        prev = merged.get(c["number"])
        if prev is None or (prev["yes"] is None and c["yes"] is not None):
            merged[c["number"]] = c  # a measure named twice (summary and table): keep the reading with votes
    numbers = set(merged)

    def fits(c):  # a measure's number in the year's series: 100, 101, 102 ... 200, 201 ...
        return c["number"] % 100 == 0 or c["number"] - 1 in numbers

    seen: dict[tuple, dict] = {}
    for c in sorted(merged.values(), key=lambda c: c.get("_at") or 0):
        if c["yes"] is None or c["no"] is None:
            continue
        first = seen.setdefault((c["election"], c["yes"], c["no"]), c)
        if first is c:
            continue
        # No two measures poll the same yes and no: one number is misread. The one that fits the series keeps the
        # votes (1994: the canvass's "163" is 103); where both fit, the canvass read first does (1980 "Proposition
        # 800", its own page headed "PROPOSITION 300"). A misread copy one digit off the other is dropped.
        keep, lose = (c, first) if fits(c) and not fits(first) else (first, c)
        seen[(c["election"], c["yes"], c["no"])] = keep
        lose["yes"] = lose["no"] = lose["passed"] = None
        lose["description"] = (
            f"[votes not shown: read the same as Proposition {keep['number']}'s, one number misread] "
            + (lose["description"] or "")
        ).strip()
        a, b = str(keep["number"]), str(lose["number"])
        if len(a) == len(b) and sum(x != y for x, y in zip(a, b)) == 1 and not fits(lose):
            del merged[lose["number"]]
    for c in merged.values():
        c.pop("_at", None)
    return sorted(merged.values(), key=lambda c: c["number"])


# a measure's heading anywhere on a line with no vote label ("ELECTION RESULTS ON PROPOSITION 308", "Proposition 100
# SCR 1020 ... S.C.R. No. 6 ..."); another race's heading ends the measure (judges' retention, offices)
_PROP_ANY = re.compile(r"\bPROP(?:OSITION)?\.?\s*(?:NO\.?\s*)?(\d{3})\b", re.I)
_OTHER_HEAD = re.compile(
    r"\b(?:JUDGE|JUSTICE|SENATOR|REPRESENTATIVE|GOVERNOR|SECRETARY\s+OF\s+STATE|ATTORNEY\s+GENERAL"
    r"|TREASURER|SUPERINTENDENT|MINE\s+INSPECTOR|CORPORATION\s+COMMISS\w*|BE\s+RETAINED|CONGRESS\w*"
    r"|PRESIDENT|ELECTORS?|SUPERVISOR|SHERIFF|ASSESSOR|RECORDER|MAYOR|COUNCIL)\b",
    re.I,
)
_SIDE_CELL = re.compile(r"^\W*(YES|NO|FOR|AGAINST)\W*$", re.I)
_CELL_FIG = re.compile(r"^\W*\d{1,3}(?:[,. ]\d{3})*\W*$|^\W*\d{4,7}\W*$")
MIN_TOTAL = 10_000  # no statewide measure has polled fewer, for or against


def _total(segment: list[str]) -> int | None:
    """The total of one side's cells: the last one, a clean figure of at least MIN_TOTAL, not a year, and no smaller
    than any county figure before it. A last cell read badly ("1,l44,495", "[?]") is an unread row, never the
    county before it."""
    cells = [c for c in segment if c.strip()]
    if not cells or not _CELL_FIG.match(cells[-1]):
        return None
    total = int(re.sub(r"\D", "", cells[-1]))
    others = [int(re.sub(r"\D", "", c)) for c in cells[:-1] if _CELL_FIG.match(c)]
    if total < MIN_TOTAL or (len(cells[-1].strip()) == 4 and 1900 <= total <= 2099) or any(o > total for o in others):
        return None
    return total


def _side_rows(text: str):
    """(measure, side, cells of that side) for each vote row of a reading, the measure as the headings above give it.
    A label counts only as a cell of its own or at the start of a line ("YES | ...", "No 1,189,872"), so "for" or
    "no" in prose does not; a line holding two pairs ("YES | 1,250,320 | | No | 1,189,872") gives both."""
    prop = None
    for line in text.splitlines():
        cells = [c.strip() for c in line.split("|")] if "|" in line else None
        sides = [k for k, c in enumerate(cells) if _SIDE_CELL.match(c)] if cells else []
        start = re.match(r"^\W*(YES|NO|FOR|AGAINST)\b[\s:*]*(.*)$", line, re.I) if not sides else None
        if not sides and not start:
            if m := _PROP_ANY.search(line):
                prop = int(m.group(1))
            elif _OTHER_HEAD.search(line):
                prop = None
            continue
        if cells and sides and (m := _PROP_ANY.search(" ".join(cells[: sides[0]]))):  # "Proposition 300 | Yes 434,162 | ..."
            prop = int(m.group(1))
        if prop is None:
            continue
        if start:  # "YES 1,233,323" or "Yes | 13,108 | ... " without its own cell
            rest = start.group(2)
            parts = [c.strip() for c in rest.split("|")] if "|" in rest else rest.split()
            yield prop, "yes" if start.group(1).upper() in ("YES", "FOR") else "no", parts
            continue
        assert cells is not None  # sides are found only in cells
        for a, b in zip(sides, sides[1:] + [len(cells)]):
            yield prop, "yes" if cells[a].strip("* ").upper() in ("YES", "FOR") else "no", cells[a + 1 : b]


_RESOLUTION_REF = re.compile(r"\b([SH])\.?\s?([CJ])\.?\s?R\.?\s?(?:No\.?\s*)?(\d{1,4})\b", re.I)


def _ref(text: str | None) -> str | None:
    """The resolution a measure's heading or description names first ("SCR 1010", "H.C.R. No. 1"), as "SCR1010"."""
    m = _RESOLUTION_REF.search(text or "")
    return f"{m.group(1)}{m.group(2)}R{int(m.group(3))}".upper() if m else None


def heading_refs(text: str) -> dict[int, set[str]]:
    """measure -> the resolutions its headings in a reading name ("Proposition 105 SCR 1003 ...")."""
    out: dict[int, set[str]] = {}
    for line in text.splitlines():
        if (m := _PROP_ANY.search(line)) and (r := _ref(line[m.end() : m.end() + 40])):
            out.setdefault(int(m.group(1)), set()).add(r)
    return out


def labelled_figures(text: str) -> list[tuple[int, str, int]]:
    """(measure, "yes"/"no", statewide figure) from a reading that keeps its row labels (``_side_rows``): each side's
    last cell, where it is a total (``_total``)."""
    return [(p, s, t) for p, s, seg in _side_rows(text) if (t := _total(seg)) is not None]


def summed_rows(text: str) -> set[tuple[int, str, int]]:
    """(measure, side, total) for the rows of a reading whose county figures add up to the row's total: a reading of
    the whole row, every cell read, not only its last figure."""
    out = set()
    for p, s, seg in _side_rows(text):
        cells = [c for c in seg if c.strip()]
        if len(cells) >= 4 and all(_CELL_FIG.match(c) for c in cells) and (t := _total(cells)) is not None:
            figs = [int(re.sub(r"\D", "", c)) for c in cells]
            if sum(figs[:-1]) == t:
                out.add((p, s, t))
    return out


def _figures(line: str) -> list[int | None]:
    """The line's cells that are figures, in order; an unread one ("[?]") as None."""
    cells = [c.strip() for c in line.split("|") if c.strip()]
    return [None if "[?]" in c else int(re.sub(r"\D", "", c)) for c in cells if _CELL_FIG.match(c) or "[?]" in c]


def _overlap(a: int | None, b: int | None) -> bool:
    """The column both halves hold reads the same in each, allowing a half that cut the figure's first digits off
    ("32,380" for 132,380)."""
    if a is None or b is None:
        return False
    x, y = str(a), str(b)
    return x == y or (min(len(x), len(y)) >= 3 and (x.endswith(y) or y.endswith(x)))


def halves_figures(left: str, right: str) -> list[tuple[int, str, int]]:
    """The same from a page read as two halves. Each vote row of the left half is paired with the right half's row of
    figures whose first figure is the left row's last (the column the halves both hold), in order; the pair's total is
    the right row's last figure, where it is a total no smaller than any figure of the row in either half."""
    lrows = []
    prop = None
    for line in left.splitlines():
        cells = [c.strip() for c in line.split("|")] if "|" in line else [line]
        start = re.match(r"^\W*(YES|NO)\b", line, re.I)
        figs = _figures(line)
        if not start:
            if not figs or len(figs) < 2:
                if m := _PROP_ANY.search(line):
                    prop = int(m.group(1))
                elif _OTHER_HEAD.search(line):
                    prop = None
                continue
            lrows.append((None, figs))  # another race's row: kept for the pairing, never a measure's
            continue
        lrows.append(((prop, start.group(1).lower()) if prop is not None else None, figs))
    rrows = []
    for line in right.splitlines():
        cells = [c.strip() for c in line.split("|") if c.strip()]
        figs = _figures(line)
        if len(figs) >= 3:
            rrows.append((figs, cells))
    out, j = [], 0
    for lab, lfigs in lrows:
        if not lfigs:
            continue
        # the column both halves hold: one of the left row's last two figures is one of the right row's first two
        # (the cut can fall inside a column: "132,380 | 3,269" on the left, "32,380 | 3,269 | ..." on the right)
        k = next((k for k in range(j, len(rrows)) if any(_overlap(a, b) for a in lfigs[-2:] for b in rrows[k][0][:2])), None)
        if k is None:
            continue
        j = k + 1
        figs, cells = rrows[k]
        total = _total(cells)
        if lab and total is not None and all(f is None or f <= total for f in lfigs):
            out.append((lab[0], lab[1], total))
    return out


def reader_refs(number: int, page_refs: list[tuple[str, int]], *, root: Path = vlm.VLM_ROOT) -> set[str]:
    """The resolutions the readings' headings name for a measure, over its pages."""
    out: set[str] = set()
    for node, page in page_refs:
        for (_, part), (_, text) in vlm.readings(node, page, root=root).items():
            out |= heading_refs(text).get(number, set())
    return out


def _same_measure(c: dict, refs: list[tuple[str, int]], root: Path) -> bool:
    """The measure the page OCR describes is the one the readers head with its number: where both name a resolution,
    they name the same one (1976: the OCR's "105" is SCR 1010, Proposition 103; the readers' 105 is SCR 1003)."""
    mine = _ref((c.get("description") or "")[:60])
    theirs = reader_refs(c["number"], refs, root=root)
    return not (mine and theirs) or mine in theirs


def reader_figures(
    numbers: set[int], page_refs: list[tuple[str, int]], *, root: Path = vlm.VLM_ROOT, summed: set | None = None
) -> dict[tuple[int, str], dict[str, set[int]]]:
    """(measure, side) -> reader -> the figures it reads for that side on the pages. ``summed``, if given, collects
    the (measure, side, total) rows a reading gives whole, county figures adding up to the total (``summed_rows``)."""
    seen: dict[tuple[int, str], dict[str, set[int]]] = {}
    for node, page in page_refs:
        by_reader: dict[str, list] = {}
        rd = vlm.readings(node, page, root=root)
        for (reader, part), (_, text) in rd.items():
            if part is None:
                by_reader.setdefault(reader, []).extend(labelled_figures(text))
                if summed is not None:
                    summed |= summed_rows(text)
        for reader in {r for r, part in rd if part == "L"}:
            if (reader, "R") in rd:
                by_reader.setdefault(reader, []).extend(halves_figures(rd[(reader, "L")][1], rd[(reader, "R")][1]))
        for reader, figs in by_reader.items():
            for prop, side, fig in figs:
                if prop in numbers:
                    seen.setdefault((prop, side), {}).setdefault(reader, set()).add(fig)
    return seen


def vlm_votes(
    numbers: set[int], page_refs: list[tuple[str, int]], *, root: Path = vlm.VLM_ROOT, summed: set | None = None
) -> dict[tuple[int, str], tuple[int, str]]:
    """(measure, side) -> (figure, readers) where two or more readers give one figure for it, each reader the same
    figure on every page it reads it from, and no reader another (``reader_figures``). Where the readers differ, the one
    figure a reading's county cells add up to, if two readers read it (1976's Prop 106 yes: 225,488 in two readings
    and in the counties' sum, 225,498 in a third)."""
    summed = set() if summed is None else summed
    seen = reader_figures(numbers, page_refs, root=root, summed=summed)
    out = {}
    for key, per_reader in seen.items():
        values = {v for vs in per_reader.values() for v in vs}
        if len(values) == 1 and len(per_reader) >= 2:
            out[key] = (values.pop(), "+".join(sorted(per_reader)))
            continue
        sums = {f for n, sd, f in summed if (n, sd) == key}
        readers = sorted(r for r, vs in per_reader.items() if sums & vs)
        if len(sums) == 1 and len(readers) >= 2:
            out[key] = (next(iter(sums)), "+".join(readers))
    return out


def _node(vol: Path) -> str | None:
    return str(frontmatter.read(vol / "README.md")[0].get("node_id")) if (vol / "README.md").exists() else None


def session_measures(session_dir: Path, *, vlm_root: Path = vlm.VLM_ROOT) -> list[dict]:
    found = []
    for vol in sorted(session_dir.glob("session-laws*")):
        lines = [(p, l) for p in results_pages(vol) for l in page_lines(vol, p)]
        node = _node(vol)
        for c in parse(lines):
            c.setdefault("yes", None)
            c.setdefault("no", None)
            c.setdefault("passed", None)
            c["votes_from"] = "page OCR" if c["yes"] is not None or c["no"] is not None else None
            refs = [(node, p) for p in sorted(set(c["pages"]) | set(results_pages(vol)))] if node else []
            same = bool(node) and _same_measure(c, refs, vlm_root)
            if node and c["votes_from"] and same:
                # a figure the page OCR gives is replaced only where two readers read another and a reading gives
                # the row whole, its county figures adding up to it (2022's Prop 130: 1,476,583 as OCR'd, 1,478,583
                # in both readings and in the sum of the counties)
                summed: set = set()
                seen = reader_figures({c["number"]}, refs, root=vlm_root, summed=summed)
                fixed, by = [], set()
                for side in ("yes", "no"):
                    # the one figure a reading's county cells add up to, which two readers read; the book can print
                    # the measure's figure otherwise on another page (2022's Prop 130: 1,478,503 in its own results
                    # box, p1481, 1,478,583 in the proclamation and the canvass), which is noted
                    sums = {f for n, sd, f in summed if n == c["number"] and sd == side}
                    per = seen.get((c["number"], side), {})
                    fig = next(iter(sums)) if len(sums) == 1 else None
                    readers = sorted(r for r, vs in per.items() if fig in vs)
                    if (
                        fig is not None
                        and len(readers) >= 2
                        and c[side] is not None
                        and fig != c[side]
                        and c.get("named", 1) == 1
                    ):
                        also = sorted(
                            v for v in set().union(*per.values()) - {fig, c[side]} if sum(v in vs for vs in per.values()) >= 2
                        )
                        fixed.append(f"{side} {c[side]} as OCR'd" + "".join(f"; also printed as {v}" for v in also))
                        by.add("+".join(readers))
                        c[side] = fig
                        c.setdefault("_reader_sides", set()).add(side)
                if fixed:
                    c["votes_from"] = f"page OCR, corrected by {' and '.join(sorted(by))} ({'; '.join(fixed)})"
                    c["passed"] = (c["yes"] > c["no"]) if c["yes"] is not None and c["no"] is not None else None
            if node and same and (c["yes"] is None or c["no"] is None) and c.get("named", 1) == 1:
                # every results page of the volume, not only the measure's own: a canvass table lists all of them
                # (2022's Prop 308 has its own page, p1512, and its row in the canvass, p1524)
                got = vlm_votes(
                    {c["number"]}, [(node, p) for p in sorted(set(c["pages"]) | set(results_pages(vol)))], root=vlm_root
                )
                yes, no = got.get((c["number"], "yes")), got.get((c["number"], "no"))
                if yes and c["yes"] is None:
                    c["yes"] = yes[0]
                    c.setdefault("_reader_sides", set()).add("yes")
                if no and c["no"] is None:
                    c["no"] = no[0]
                    c.setdefault("_reader_sides", set()).add("no")
                used = [h for sd, h in (("yes", yes), ("no", no)) if h and sd in c.get("_reader_sides", ())]
                if used:  # a side the readers supplied, not one they only confirmed
                    c["votes_from"] = " and ".join(dict.fromkeys(x for x in (c["votes_from"], used[0][1]) if x))
                    c["passed"] = (c["yes"] > c["no"]) if c["yes"] is not None and c["no"] is not None else None
            c["pages"] = [f"{vol.name}/p{p:04d}" for p in c["pages"]]
            found.append(c)
    # a figure the readers supplied still has to look like that election's: no more than the largest measure's whole
    # vote and no less than a tenth of the typical one, against the measures whose votes the page OCR gives, else
    # the other reader-filled ones; with nothing to compare against, it is not used (a county's or a race's figure
    # read as a total)
    for c in found:
        sides = c.pop("_reader_sides", set())
        if not sides:
            continue
        same = [x for x in found if x is not c and x["election"] == c["election"] and x["yes"] and x["no"]]
        peers = [x["yes"] + x["no"] for x in same if x.get("votes_from") == "page OCR"] or [x["yes"] + x["no"] for x in same]
        ok = bool(peers) and all(0.1 * sorted(peers)[len(peers) // 2] <= c[sd] <= 1.1 * max(peers) for sd in sides)
        if not ok:
            for sd in sides:
                c[sd] = None
            c["votes_from"] = (
                "page OCR" if (c["yes"] is not None or c["no"] is not None) and "page OCR" in (c["votes_from"] or "") else None
            )
            c["passed"] = None
    for c in found:
        if c["yes"] is not None and c["no"] is not None:
            c["passed"] = c["yes"] > c["no"]
    year = int(session_dir.parent.name) if session_dir.parent.name.isdigit() else None
    if year and year >= 1977:
        # measures are numbered from 100 since the 1976 election: a two-digit number with no votes is a three-digit
        # one read short ("PROPOSITION 12%" for 129, 2023), and the real one is listed too
        found = [c for c in found if c["number"] >= 100 or c.get("yes") or c.get("no")]
    # a number read only from a county tally page, with no votes and no text but the table's (2005, 2015, 2019)
    return [c for c in found if c.get("yes") or c.get("no") or not TALLY_TEXT.match(c.get("description") or "")]


def render(session_dir: Path, found: list[dict], extra: dict | None = None) -> str:
    fm = {
        "kind": "ballot-measures",
        "session": session_dir.name,
        "year": int(session_dir.parent.name),
        "version": VERSION,
        "measures": len(found),
        "with_votes": sum(c["yes"] is not None for c in found),
        "elections": sorted({c["election"] for c in found if c["election"]}),
        **(extra or {}),
    }
    out = [
        frontmatter.dump(fm),
        "Ballot measures and their statewide votes as the session's Session Laws print the election results, from "
        "the pages' OCR (`azlex_tools.elections.elections`). Figures are as read: check a close result against the page. Where two "
        "measures read the same votes, one number was misread: the measure that fits the year's numbering keeps them "
        "and the other's description says so.",
        "",
        "`votes from` says where a measure's votes were read: the page OCR, or two vision-model readers that gave the "
        "same figures (`azlex_tools.ocr.vlm`).",
        "",
        "| measure | election | yes | no | passed | votes from | description | pages |",
        "|---:|---|---:|---:|---|---|---|---|",
    ]
    for c in found:
        desc = (c["description"] or "").replace("|", " ")
        out.append(
            f"| {c['number']} | {c['election'] or ''} | {c['yes'] if c['yes'] is not None else ''} | "
            f"{c['no'] if c['no'] is not None else ''} | {'' if c['passed'] is None else 'yes' if c['passed'] else 'no'} | "
            f"{c.get('votes_from') or ''} | {desc[:400]} | {', '.join(c['pages'])} |"
        )
    return "\n".join(out) + "\n"


_ROW = re.compile(
    r"^\|\s*(\d+)\s*\|\s*([^|]*?)\s*\|\s*(\d*)\s*\|\s*(\d*)\s*\|\s*(yes|no)?\s*\|(?:\s*([^|]*?)\s*\|)?"
    r"\s*([^|]*?)\s*\|\s*([^|]*?)\s*\|$"
)  # the votes-from column since version 2


def load_session(path: Path) -> list[dict]:
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        m = _ROW.match(line)
        if m:
            out.append(
                {
                    "number": int(m.group(1)),
                    "election": m.group(2) or None,
                    "yes": int(m.group(3)) if m.group(3) else None,
                    "no": int(m.group(4)) if m.group(4) else None,
                    "passed": None if not m.group(5) else m.group(5) == "yes",
                    "votes_from": m.group(6) or None,
                    "description": m.group(7) or None,
                    "pages": [p for p in m.group(8).split(", ") if p],
                }
            )
    return out


def fill_from_canvass(printed: list[dict], canvass: list[dict]) -> list[dict]:
    """The volume's measures with the canvass's figures where the reading has none, and the canvass's measures the
    reading lacks. A figure both give is the reading's; where they differ, it is reported, not replaced."""
    # each canvass measure by its election and number: a number recurs (a 2016 Special's Prop 100 is not the 2016
    # General's the special given the general's figures)
    by_key = {(c["election"], c["number"]): c for c in canvass}
    out = []
    for m in printed:
        if m["election"] is not None:
            c = by_key.pop((m["election"], m["number"]), None)
        else:  # the volume names no election: the canvass's one measure of the number, if one
            same = [k for k in by_key if k[1] == m["number"]]
            c = by_key.pop(same[0]) if len(same) == 1 else None
        m = dict(m)
        if c:
            filled = [side for side in ("yes", "no") if m[side] is None and c[side] is not None]
            for side in ("yes", "no"):
                if m[side] is not None and c[side] is not None and m[side] != c[side]:
                    print(f"{m['number']} {side}: the volume reads {m[side]}, the canvass {c[side]}", file=sys.stderr)
            for side in filled:
                m[side] = c[side]
            if filled:
                m["votes_from"] = f"{m.get('votes_from') or 'page OCR'}; {' and '.join(filled)} from the {c['votes_from']}"
            if m["passed"] is None and m["yes"] is not None and m["no"] is not None:
                m["passed"] = m["yes"] > m["no"]
        out.append(m)
    out += list(by_key.values())
    return sorted(out, key=lambda m: m["number"])


COUNCIL_NAME = "ballot-measures-council.md"


def _one_digit(a: int, b: int) -> bool:
    x, y = str(a), str(b)
    return len(x) == len(y) and sum(p != q for p, q in zip(x, y)) == 1


def _nearest(m: dict, same: list[dict]) -> dict | None:
    """Of the memo measures sharing a measure's year and number, the one whose votes are nearest, compared on the sides
    both have (a side unread on either is not a 0); the only one where there is one; none where the nearest is not
    clear (no side to compare, or a tie)."""
    if len(same) <= 1:
        return same[0] if same else None
    sides = [k for k in ("yes", "no") if m.get(k) is not None]
    scored = []
    for c in same:
        both = [k for k in sides if c.get(k) is not None]
        if both:
            scored.append((sum(abs(m[k] - c[k]) for k in both), c))
    if not scored:
        return None
    scored.sort(key=lambda x: x[0])
    return scored[0][1] if len(scored) == 1 or scored[0][0] < scored[1][0] else None


# the note ``parse`` writes on a measure whose votes another number's reading kept
_NOT_SHOWN = re.compile(r"^\[votes not shown: read the same as Proposition \d+'s, one number misread\]\s*")


def election_key(election: str | None) -> tuple[str, bool] | None:
    """An election's year and whether it was a special, as the memo and a volume can both spell it ("1980" and "1980
    General" are one election, "1980 Special" another); none for an election not read."""
    e = str(election or "")
    return (e[:4], "Special" in e) if e[:4].isdigit() else None


def fill_from_council(found: list[dict], council: list[dict]) -> list[dict]:
    """The measures with Legislative Council's election results memo (``azlex_tools.elections.council_elections``) used last:
    a figure no other source gives is the memo's, and so is one the other source read a single digit off (the
    volume's OCR: 1,085,201 for 1,055,201); a larger difference is reported, not replaced (the memo does not say
    which of a year's elections a measure was on). A measure no other source has is added."""
    # by election and number: a measure number recurs, and only the same election's is the same measure (1950's Prop.
    # 102 on the general and on the special; 1980's Prop. 103); the memo names a special ("1950 Special") but not a
    # general ("1950"), which a volume may ("1980 General"). A list, not a dict: two memo measures of one key (the
    # memo's own misnumbering) are both kept
    rest = list(council)
    out = []
    for m in found:
        key = election_key(m.get("election"))
        same = [c for c in rest if election_key(c["election"]) == key and c["number"] == m["number"]] if key else []
        # two memo measures of one election and number: the one whose votes this measure's are nearest, not the first
        # listed (a volume reading only one of the pair took the other's)
        c = _nearest(m, same)
        m = dict(m)
        if c:
            rest.remove(c)
            notes = []
            for side in ("yes", "no"):
                if m[side] is None and c[side] is not None:
                    m[side] = c[side]
                    notes.append(f"{side} from the memo")
                elif m[side] is not None and c[side] is not None and m[side] != c[side]:
                    if _one_digit(m[side], c[side]):
                        notes.append(f"{side} read as {m[side]:,}; the memo's {c[side]:,}")
                        m[side] = c[side]
                    else:
                        print(f"{m['number']} {side}: {m[side]} here, {c[side]} in Council's memo", file=sys.stderr)
            if notes:
                m["votes_from"] = f"{m.get('votes_from') or 'page OCR'}; {', '.join(notes)} ({c['votes_from']})"
                m["passed"] = m["yes"] > m["no"] if m["yes"] is not None and m["no"] is not None else m["passed"]
                if m["yes"] is not None and m["no"] is not None:
                    # the memo gives the votes ``parse`` held back as another number's ("[votes not shown: read the
                    # same as Proposition 800's ...]", 1980's Prop. 300): the note no longer holds
                    m["description"] = _NOT_SHOWN.sub("", m.get("description") or "") or None
        out.append(m)
    # a memo measure no other source has (each match above took its own memo measure, so what is left is unmatched;
    # 1950's second Proposition 100 beside the first): not one the session holds with no election read (the same
    # measure, its election unknown here)
    held_votes = {(m.get("yes"), m.get("no")) for m in out if m.get("yes") is not None}
    out += [
        c for c in rest
        if not any(m["number"] == c["number"] and not m.get("election") for m in found)
        # nor one whose votes a held measure already has: the memo's own misnumbering (1993: a second "107" with 109's)
        and (c.get("yes"), c.get("no")) not in held_votes
    ]  # fmt: skip
    return sorted(out, key=lambda m: m["number"])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--year", type=int, action="append", help="only these years")
    args = ap.parse_args(argv)
    for s in sorted(args.root.glob("*/*-session*")):
        if not s.is_dir() or not s.parent.name.isdigit() or (args.year and int(s.parent.name) not in args.year):
            continue
        found = session_measures(s)
        if (s / CANVASS_NAME).exists():  # the canvass fills what the volume's reading lacks, or stands in for it
            found = fill_from_canvass(found, load_session(s / CANVASS_NAME))
        if (s / COUNCIL_NAME).exists():  # Council's memo last: gaps, one-digit misreadings, measures no volume prints
            found = fill_from_council(found, load_session(s / COUNCIL_NAME))
        if not found:
            (s / OUT_NAME).unlink(missing_ok=True)  # a file an earlier run wrote is stale
            continue
        (s / OUT_NAME).write_text(render(s, found), encoding="utf-8")
        print(
            f"{s.parent.name} {s.name}: {len(found)} measures, {sum(c['yes'] is not None for c in found)} with votes",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
