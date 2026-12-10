"""Every race's votes, candidate by candidate and county by county, from the Secretary of State's official statewide
canvasses (``scripts/spiders/sos_canvass.py``; ``azlex_tools.elections.sos_canvass`` reads their ballot measures).

A canvass page is a table: a column for each of the fifteen counties and the TOTAL, a race's heading ("STATE SENATOR -
DISTRICT NO. 5", "U.S. Senator") and under it a row for each candidate ("(DEM) Herb Guenther *", the asterisk the
winner's; "(Write-In)" after a write-in candidate's name). The columns' order and the text's order differ by year
(1998-2014 print the TOTAL first, 2016 and 2022 last, and 2022's text runs out of column order), so the figures are
placed by where they stand on the page: each under the column heading nearest it. The 1998-2014 files set the headings
in a font whose text is shifted ("727$/" for TOTAL, "0DULFRSD" for Maricopa): shifted back by 29.

A row is checked: its counties' figures must sum to its TOTAL (``checks`` says where they do not). A county where the
race is not on the ballot prints "---" or nothing.

    uv run python -m azlex_tools.elections.canvass_results data/research/sos/canvass/2010/2010__General__Canvass2010GE.pdf
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Callable, Iterable
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, cast

from azlex_tools.textkeys import unaccent

COUNTIES = (
    "Apache", "Cochise", "Coconino", "Gila", "Graham", "Greenlee", "La Paz", "Maricopa", "Mohave", "Navajo", "Pima",
    "Pinal", "Santa Cruz", "Yavapai", "Yuma",
)  # fmt: skip
_COLUMN_WORDS = {
    **{c.split()[0].lower(): c for c in COUNTIES},
    "lapaz": "La Paz",
    "paz": "La Paz",
    "cruz": "Santa Cruz",
    "santacruz": "Santa Cruz",
    "total": "TOTAL",
}
_FIGURE = re.compile(r"^(?:\d{1,3}(?:,\d{3})+|\d+|-{2,3})$")
# a stray mark before it and a brace for its bracket in a text layer (2016 general: "· (REP) DEBBIE LESKO*",
# "(REP} SONNY BORRELLI *")
_CANDIDATE = re.compile(r"^[·•]?\s*\((?P<party>[A-Z]{1,4}|\?)[)}]\s*(?P<name>.+?)\s*(?P<win>\*)?\s*$")
# a candidate the 2000-2016 text layers mark with a longer label than a party's code: a write-in ("(Write-In) Selena A.
# Naumoff (Write-In)"), an independent ("(INDEPENDENT) Dave Ewoldt", '(INDEPENDENT "NONPARTISAN") Harley Meyer'), one
# nominated under their own name ("(KYRSTEN SINEMA) Kyrsten Sinema") or a party's name ("(REFORM PARTY) Stanley
# Lenihan"), two together ("(NONPARTISAN & INDEPENDENT) Ted Downing", 2010 general, SD28); a dash run onto the name
# ("Harley Meyer---") is a county's "---"
_LABELLED = re.compile(
    r"^[·•]?\s*\((?P<label>[A-Za-z][A-Za-z\" .&-]{4,40})\)\s*(?P<name>[A-Z][^()]*?(?:\s*\(Write-?In\))?)-*\s*(?P<win>\*)?\s*$"
)


def _labelled(text: str) -> dict | None:
    """``_LABELLED``'s candidate as ``_CANDIDATE`` gives one: none for a write-in's, a party's name as printed ("REFORM
    PARTY", and "INDEPENDENT AMERICAN PARTY" too: a party, not an independent), the party IND for an independent's
    label (the code these canvasses print for one from 1998 on) or the candidate's own name; None for a line that is not
    such a candidate."""
    m = _LABELLED.match(text)
    if not m:
        return None
    label, name = m["label"].strip(), m["name"].strip()
    letters = lambda t: re.sub(r"[^a-z]", "", t.lower())  # noqa: E731
    bare = re.sub(r"\s*\(Write-?In\)\s*$", "", name, flags=re.I)
    if re.fullmatch(r"(?i)write-?\s?in", label):
        party = None
    elif re.search(r"(?i)\bparty\b", label):
        party = label.upper()
    elif re.search(r"(?i)\bindependent\b", label) or letters(label) == letters(bare):
        party = "IND"
    else:
        return None
    return {"party": party, "name": name, "win": bool(m["win"])}


# a party code a text layer misprinted ("(REf') PAUL BABEU", 2016 general, CD1: REP): three letters once the marks are
# taken out, one of them unlike a code the page prints for another candidate. Read on text-layer pages only, and kept
# only where exactly one of the page's codes is that one letter away (``_slipped``)
_SLIP = re.compile(r"^[·•]?\s*\((?P<code>[A-Za-z][A-Za-z'’.]{2,3})[)}]\s*(?P<name>[A-Z][^()]*?)\s*(?P<win>\*)?\s*$")


def _slipped(code: str, codes: set[str]) -> str | None:
    """The one code of ``codes`` that ``code`` (its letters, upper-cased) is a single letter from, else None."""
    letters = re.sub(r"[^A-Za-z]", "", code).upper()
    near = [c for c in codes if len(c) == len(letters) == 3 and sum(a != b for a, b in zip(c, letters)) == 1]
    return near[0] if len(near) == 1 else None


# a district table's first cell ("District No.6", "DISTRICT NO. 12", 1978's "District. No. 29", "District No, 13") and
# the bare office headings under it
_DISTRICT_CELL = re.compile(r"^\s*Dist(?:rict\.?|\.)\s*(?:No[.,]?)?\s*(\d{1,2})\s*$", re.I)
# a one-county district's heading naming its county in brackets ("State Senator (Pima)", "STATE SENATOR, District 13
# (Pima)"), its table's one column the Total (1976, 1978)
_IN_COUNTY = re.compile(r"\s*\(([A-Za-z ]+)\)\s*$")
_OFFICE_DISTRICT = re.compile(
    r"^(?P<office>.*?\b(?:Senator|Representatives?))\s*,?\s*-?\s*Dist(?:rict|\.)\s*(?:No\.?)?\s*(?P<n>\d{1,2})\b", re.I
)
_LEGISLATIVE_HEADING = re.compile(r"^\s*(?:State\s+Senator|State\s+Representatives?)\s*$", re.I)
# the 1974-1990 canvasses mark a party with its letter: (D), (R), (L)
_PARTY_LETTER: dict[str | None, str] = {"D": "DEM", "R": "REP", "L": "LBT"}
# the one-letter marks those canvasses print: (D), (R), (L), (I) Independent, (N), (G)
_PARTY_LETTERS_PRINTED = frozenset("DRLING")
_SKIP_HEAD = re.compile(
    r"^(?:STATE OF ARIZONA OFFICIAL CANVASS|Page Number|Compiled and Issued|Report Date|.*\bElection\s*-\s*\w+"
    r"|\*\s*Elected|\*\s*Nominated|Page\s+\d+\s+of\s+\d+"
    # the turnout block above the races: its percentages are not figures, so its lines would read as a heading
    r"|PERCENT\s+TURNOUT|Total\s+Voter\s+Turnout|BALLOTS\s+CAST|(?:Total\s+Eligible\s+)?REGISTRATION\b|PRECINCTS\b)",
    re.I,
)
# a race's heading ending in its number ("STATE SENATOR - DISTRICT NO. 5", "DIVISION 2"): the number is the heading's
_DATED = re.compile(
    r"\b(?:JANUARY|FEBRUARY|MARCH|APRIL|MAY|JUNE|JULY|AUGUST|SEPTEMBER|OCTOBER|NOVEMBER|DECEMBER)\s+\d{1,2},?\s*\d{4}(?:\s*\([^)]*\))?$",
    re.I,
)
_NUMBERED = re.compile(r"(?:\bNO\.?|\bDISTRICT|\bDIVISION|\bSEAT|\bPOSITION)\s*$", re.I)


def unshift(word: str) -> str:
    """A heading set in the 1998-2014 files' shifted font, shifted back ("727$/" -> "TOTAL")."""
    return "".join(chr(ord(c) + 29) if 33 <= ord(c) <= 93 else c for c in word)


def _column(word: str) -> str | None:
    w = re.sub(r"[^a-z]", "", word.lower())
    if w in _COLUMN_WORDS:
        return _COLUMN_WORDS[w]
    u = re.sub(r"[^a-z]", "", unshift(word).lower())
    if u in _COLUMN_WORDS:
        return _COLUMN_WORDS[u]
    # a county's name a letter misread in a typed header ("MONAVE" for Mohave, "FINAL" for Pinal): the one name of its
    # length a letter off
    near = {c for k, c in _COLUMN_WORDS.items() if len(k) == len(w) >= 4 and sum(a != b for a, b in zip(k, w)) == 1}
    return near.pop() if len(near) == 1 else None


def _lines(words: list[tuple]) -> list[list[tuple]]:
    """Words (x0, y0, x1, y1, text) in lines: those whose vertical middles are within 3 points."""
    out: list[list[tuple]] = []
    for w in sorted(words, key=lambda w: ((w[1] + w[3]) / 2, w[0])):
        mid = (w[1] + w[3]) / 2
        if out and abs((out[-1][0][1] + out[-1][0][3]) / 2 - mid) <= 3:
            out[-1].append(w)
        else:
            out.append([w])
    return [sorted(l, key=lambda w: w[0]) for l in out]


def parse_page(words: list[tuple], slips: bool = False) -> list[dict]:
    """The rows of one page: race headings and candidates, each candidate's figures by column. ``slips``: a text
    layer's page, whose misprinted party code is read as the page's code it is one letter from (``_SLIP``)."""
    header = [w for w in words if _column(w[4]) and not _FIGURE.match(w[4])]
    if len({_column(w[4]) for w in header}) < 10:
        return []  # no county table on this page
    # the heading line: the one holding the most columns (a row's label "Total Eligible Registration" is not one); a
    # heading set on two lines ("Santa" over "Cruz") within 12 points of it
    lines = _lines(header)
    best = max(lines, key=lambda l: len({_column(w[4]) for w in l}))
    mid = sum((w[1] + w[3]) / 2 for w in best) / len(best)
    near = [w for w in header if abs((w[1] + w[3]) / 2 - mid) <= 12]
    on_line = {_column(w[4]) for w in best}
    # the line's own headings, and a nearby word only for a column the line lacks (not the "Total" row label below it)
    head = [w for w in near if w in best or _column(w[4]) not in on_line]
    cols: dict[str, list[float]] = {}
    for w in head:
        cols.setdefault(cast(str, _column(w[4])), []).append((w[0] + w[2]) / 2)
    centre = {c: sum(xs) / len(xs) for c, xs in cols.items()}
    head_bottom = max(w[3] for w in head)
    left_edge = min(centre.values()) - 40
    rows: list[dict] = []
    pending = None
    for line in _lines([w for w in words if w[1] > head_bottom]):
        line = _join_split(line)
        figs = [w for w in line if _FIGURE.match(w[4].replace(" ", "")) and (w[0] + w[2]) / 2 >= left_edge]
        # the row's words left of the counties' columns (OCR reads a "---" placeholder as "~e — 7m"); a race's heading
        # can run across the columns, so a row of no figures keeps all its words
        left = [w for w in line if w not in figs and (w[2] <= left_edge + 30 or not figs)]
        text = " ".join(w[4] for w in left).strip()
        # a heading's number read as a figure: the heading's own words, whichever column they run across, end in it
        whole = " ".join(w[4] for w in sorted(line, key=lambda w: w[0])).strip()
        if (
            len(figs) == 1
            and not _CANDIDATE.match(text)
            and (
                _NUMBERED.search(text)
                or re.search(r"(?:\bNO\.?|\bDISTRICT|\bDIVISION|\bSEAT|\bPOSITION)\s*\d{1,2}$", whole, re.I)
            )
        ):
            ends = re.search(r"(?:\bNO\.?|\bDISTRICT|\bDIVISION|\bSEAT|\bPOSITION)\s*\d{1,2}$", whole, re.I)
            text, figs = (whole if ends else f"{text} {figs[0][4]}"), []
        elif figs and not _CANDIDATE.match(text) and _DATED.search(whole):
            # a heading ending in a date ("CORPORATION COMMISSIONER - TERM EXPIRING JANUARY 3, 2005"): its year (and
            # day) are not figures
            text, figs = whole, []
        if not figs:
            if not text or _SKIP_HEAD.match(text):
                continue
            if pending and pending["figures"] == {} and not _CANDIDATE.match(text):
                pending["name"] = f"{pending['name']} {text}".strip()  # a name run onto the next line ("(Write- / In)")
                continue
            # the end of a long name set under it, the winner's asterisk after it (2016's SD16: "(REP) DAVID CHRISTIAN"
            # over "FARNSWORTH*"): one capitalised word, no office's, right after the candidate's row
            if (
                pending
                and rows
                and rows[-1] is pending
                and pending["figures"]
                and re.fullmatch(r"[A-Z][A-Z'’.-]{2,}\s*\*?", text)
                and not _OFFICE_WORD.search(text)
                and not _SKIP_HEAD.match(text)
            ):
                # a hyphenated surname broken at its hyphen ("RASMUSSEN-" over "LACOTTA") joins without a space
                gap = "" if pending["name"].endswith("-") else " "
                pending["name"] = f"{pending['name']}{gap}{text.rstrip(' *')}"
                pending["winner"] = pending["winner"] or text.endswith("*")
                continue
            if rows and rows[-1].get("kind") == "race" and not rows[-1].get("closed"):
                rows[-1]["race"] = f"{rows[-1]['race']} {text}"
            else:
                rows.append({"kind": "race", "race": text})
            continue
        if rows and rows[-1].get("kind") == "race":
            rows[-1]["closed"] = True
        by_col: dict[str, int | None] = {}
        order = sorted(centre, key=centre.__getitem__)
        figs = sorted(figs, key=lambda w: w[0])
        # one figure a column: in the columns' order; else each under the heading nearest it
        placed = (
            list(zip(order, figs))
            if len(figs) == len(order)
            else [(min(centre, key=lambda k: abs(centre[k] - (w[0] + w[2]) / 2)), w) for w in figs]
        )
        for c, w in placed:
            v = w[4].replace(",", "").replace(" ", "")
            if c in by_col:  # two figures under one heading: the row is not read
                by_col["_clash"] = 1
            by_col[c] = None if v.startswith("-") else int(v)
        m = _CANDIDATE.match(text)
        if m:
            name = m["name"]
            pending = {"kind": "candidate", "party": m["party"], "name": name, "winner": bool(m["win"]), "figures": by_col}
            rows.append(pending)
        elif lab := _labelled(text):
            # a long label pushes the name's last words past the counties' edge ("(VOTE INDEPENDENT VOTE) Gene
            # Chewning"): the row's words left of its first figure, a dash run onto the last ("Meyer---") dropped
            first_fig = min(w[0] for w in figs)
            whole_left = " ".join(
                re.sub(r"-{2,}$", "", w[4]) for w in sorted(line, key=lambda w: w[0]) if w not in figs and w[0] < first_fig
            )
            lab = _labelled(whole_left.strip()) or lab
            name = lab["name"] if lab["party"] is not None or _WRITE_IN.search(lab["name"]) else f"{lab['name']} (Write-In)"
            pending = {"kind": "candidate", "party": lab["party"], "name": name, "winner": lab["win"], "figures": by_col}
            rows.append(pending)
        elif slips and (sm := _SLIP.match(text)) and sm["code"] != sm["code"].upper():
            pending = {"kind": "candidate", "party": None, "name": sm["name"], "winner": bool(sm["win"]), "figures": by_col,
                       "_slip": sm["code"], "_text": text}  # fmt: skip
            rows.append(pending)
        elif text:
            rows.append({"kind": "line", "label": text, "figures": by_col})  # registration, ballots cast, precincts
        elif pending and not pending["figures"]:
            pending["figures"] = by_col
    # a misprinted code: the page's code one letter from it, else the row is no candidate's
    codes = {r["party"] for r in rows if r.get("kind") == "candidate" and r.get("party") and "_slip" not in r}
    for i, r in enumerate(rows):
        if "_slip" in r:
            code = _slipped(r.pop("_slip"), codes)
            text = r.pop("_text")
            rows[i] = {**r, "party": code} if code else {"kind": "line", "label": text, "figures": r["figures"]}
    return rows


def _join_split(line: list[tuple]) -> list[tuple]:
    """A figure the text layer split at its comma ("31 ,695", 2016): one word."""
    out: list[tuple] = []
    for w in line:
        if out and re.fullmatch(r",\d{3}(?:,\d{3})*", w[4]) and re.fullmatch(r"\d{1,3}(?:,\d{3})*", out[-1][4]):
            p = out.pop()
            w = (p[0], min(p[1], w[1]), w[2], max(p[3], w[3]), p[4] + w[4])
        out.append(w)
    return out


def _check(figures: dict) -> str | None:
    if figures.get("_clash"):
        return "two figures under one column heading"
    total = figures.get("TOTAL")
    counties = [v for c, v in figures.items() if c != "TOTAL" and v is not None]
    if total is None:
        return "no TOTAL"
    if sum(counties) != total:
        return f"counties sum to {sum(counties):,}, TOTAL {total:,}"
    return None


def ocr_words(page, dpi: int = 400) -> list[tuple]:
    """A scanned page's words with their places (Tesseract's TSV), in points as the page is read. A table scanned on
    its side (the 2024 primary's, set landscape on a portrait page) is read turned a quarter either way, whichever
    reading holds the most column headings."""
    best: list[tuple] = []
    for turn in (0, 90, 270):
        words = _tesseract(page, dpi, turn)
        if len({_column(w[4]) for w in words if _column(w[4])}) >= 10:
            return deskewed(words)
        if len(words) > len(best) and turn == 0:
            best = words
    return best


_SKEW = 0.002  # a slope below this (a point in 500 across) is left as scanned: lines are grouped within 3 points


def deskewed(words: list[tuple]) -> list[tuple]:
    """A scan's words with its tilt taken out, so a row's name and its figures fall on one line: the slope of the
    column headings' line (least squares through their middles), each word's height shifted by it from the headings'
    centre. The 2026 general's pages lean 0.4-0.6 degrees, the TOTAL some 4 points above the name across the page, and
    ``_lines`` (3 points) parted nearly every row from its name."""
    head = [w for w in words if _column(w[4]) and not _FIGURE.match(w[4])]
    if len(head) < 8:
        return words
    mids = sorted((w[1] + w[3]) / 2 for w in head)
    median = mids[len(mids) // 2]
    head = [w for w in head if abs((w[1] + w[3]) / 2 - median) <= 8]
    xs = [(w[0] + w[2]) / 2 for w in head]
    ys = [(w[1] + w[3]) / 2 for w in head]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    spread = sum((x - mx) ** 2 for x in xs)
    if len(head) < 8 or not spread:
        return words
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / spread
    if abs(slope) < _SKEW:
        return words
    out = []
    for x0, y0, x1, y1, t in words:
        dy = slope * ((x0 + x1) / 2 - mx)
        out.append((x0, y0 - dy, x1, y1 - dy, t))
    return out


def _tesseract(page, dpi: int, turn: int) -> list[tuple]:
    import csv
    import io
    import subprocess
    import tempfile

    import pymupdf

    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "p.png"
        m = pymupdf.Matrix(dpi / 72, dpi / 72).prerotate(turn)
        page.get_pixmap(matrix=m, colorspace=pymupdf.csGRAY).save(png)  # rendered as displayed, then turned
        tsv = subprocess.run(
            ["tesseract", str(png), "-", "--psm", "6", "-c", "preserve_interword_spaces=1", "tsv"],
            capture_output=True,
            text=True,
        ).stdout
    k = 72 / dpi
    out = []
    for r in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        t = (r.get("text") or "").strip()
        if t and r.get("level") == "5" and re.search(r"[A-Za-z0-9]", t):
            x, y, w, h = (int(r[c]) * k for c in ("left", "top", "width", "height"))
            out.append((x, y, x + w, y + h, t))
    return out


def page_words(page) -> tuple[list[tuple], str]:
    """A page's words as it is read: its text layer's, else Tesseract's."""
    import pymupdf

    if len(page.get_text().strip()) > 200:
        m = page.rotation_matrix  # a landscape page stored turned: its words as the page is read
        words = [(*tuple(pymupdf.Rect(w[:4]) * m), w[4]) for w in page.get_text("words")]
        return [(min(a, c), min(b, d), max(a, c), max(b, d), t) for a, b, c, d, t in words], "text"
    return ocr_words(page), "ocr"


_WRITE_IN = re.compile(r"\s*[({\[]\s*Wr+i+te\b[^)}\]]*[)}\]]?\s*$|\s*[({\[]\s*Write-?\s*I+n[)}\]]\s*", re.I)


def write_in_of(name: str) -> tuple[str, bool]:
    """A candidate's name without its write-in mark, and whether it had one: "(Write-In)", its OCR variants
    ("(Write-In}", "{Write-in}", "(Write-Iin)") and its first half where the canvass broke it over two lines
    ("(Write-"). A reader's TeX after a name ("Karen Fann$\\cdot$", GLM-OCR) is no part of it."""
    name = re.sub(r"\s+", " ", re.sub(r"\$[^$]*\$", " ", name)).strip()
    bare = re.sub(r"\s+", " ", _WRITE_IN.sub(" ", name)).strip()
    return bare, bare != name


def parse(pdf: Path) -> list[dict]:
    """The canvass's candidates: ``{race, party, name, write_in, winner, votes, counties, page, checks, read}``."""
    import pymupdf

    out = []
    with pymupdf.open(pdf) as doc:
        race = None
        for i, page in enumerate(cast("Iterable[pymupdf.Page]", doc), 1):
            words, read = page_words(page)
            for r in parse_page(words, slips=read == "text"):
                if r["kind"] == "race":
                    # a heading names an office; a line of OCR noise between rows ("In)", "Nominated", a party's
                    # turnout) is no heading, and the race goes on
                    if _OFFICE_WORD.search(r["race"]):
                        # the tail of a write-in mark broken over two lines runs into the next heading ("In) ...")
                        race = re.sub(r"^\W*(?:Write-?\s*)?In\)\s*", "", re.sub(r"\s+", " ", r["race"]).strip())
                    continue
                if r["kind"] != "candidate":
                    continue
                name, write_in = write_in_of(r["name"])
                figures = r["figures"]
                out.append(
                    {
                        "race": race,
                        "party": r["party"],
                        "name": name,
                        "write_in": write_in,
                        "winner": r["winner"],
                        "votes": figures.get("TOTAL"),
                        "counties": {c: figures.get(c) for c in COUNTIES if figures.get(c) is not None},
                        "page": i,
                        "read": read,
                        "checks": _check(figures),
                    }
                )
    return out


# a nonpartisan ballot's candidate (a recall: "Jerry Lewis *", "Olivia Cortes (Withdrawn)"), read only below a
# header row, under a legislative race's heading; turnout, registration and YES/NO lines are not candidates
_NO_PARTY = re.compile(r"^(?P<party>)(?P<name>[A-Z][A-Za-z.'’\" -]+?(?:\s*\((?:Withdrawn|Write-?In)\))?)\s*(?P<win>\*)?\s*$")
_NOT_A_NAME = re.compile(
    r"(?i)^(?:total|precincts|registration|ballots|turnout|registered|votes|over|under|yes|no|be\s+retained|other|others"
    r"|democratic|republican|libertarian|green|no\s+labels|independent)\b"
)
# the races a candidate runs in without a party mark: a legislative seat (a recall's ballot is nonpartisan)
_NONPARTISAN_RACE = re.compile(r"(?i)\bsenat|\brepresentative\b|\brecall\b")


def _spaced(line: str) -> list[str]:
    """A table row a reader wrote without cell marks ("(REP) Trent Franks * -- -- 172,809 -- 172,809", "Apache
    Cochise ... La Paz ... TOTAL"): the name, then a cell a figure or a dash; a header line a cell a column."""
    words = re.sub(r"\b(La|Santa)\s+(Paz|Cruz)\b", r"\1\2", line).split()
    if sum(_column(w) is not None for w in words) >= 10:
        return ["", *words]
    # a district table's header (1974-1990, "District No. 6    Maricopa    Plima    Pinal    Total"): its cells set
    # apart by wide gaps, the first the district
    wide = [c for c in re.split(r"\s{3,}", line.strip()) if c]
    if len(wide) >= 3 and _column(wide[-1].replace(" ", "")) == "TOTAL" and not _FIGURE.match(wide[1].replace(" ", "")):
        return wide
    i = len(words)
    while i > 0 and re.fullmatch(r"[-–—]+|" + _FIGURE.pattern.strip("^$"), words[i - 1]):
        i -= 1
    return [" ".join(words[:i]), *words[i:]] if len(words) - i >= 2 else [line]


_BLOCK_LABEL = re.compile(r"table|text|title|image|figure|sub_title|table_caption")


def _header_by_place(named: list[str | None], cells: list[str]) -> list[str | None]:
    """A statewide header's columns with a heading no word matches filled in by its place: a cell between two counties
    one apart in the canvass's order is the county between them, one between the last county read and TOTAL the
    county after it ("COCOMINGO" between Cochise and Gila is Coconino, "TURA" between Yavapai and TOTAL is Yuma:
    GLM-OCR's 1990 page 2, whose rows summed to nothing with the two columns lost)."""
    order = [*COUNTIES, "TOTAL"]
    out = list(named)
    for i in range(1, len(out) - 1):
        if out[i] is not None or not (cells[i] or "").strip() or _FIGURE.match(cells[i].replace(" ", "")):
            continue
        before, after = out[i - 1], out[i + 1]
        if before in order and after in order and order.index(after) - order.index(before) == 2:
            fill = order[order.index(before) + 1]
            if fill not in out:
                out[i] = fill
    return out


# a mark before a name that is no party's: an asterisk or a dot ("* Sandy Greeneltch (Write-in)", 1982; GLM-OCR's
# "$\\cdot$ Sandy Greeneltch")
_LEADING_MARK = re.compile(r"^(?:[*·•]|\$\\cdot\$)\s*")


def _party_less_write_in(cell: str) -> re.Match[str] | None:
    """A write-in the canvass prints with no party's mark ("(Write-in) Harold Bates", 1974): its name as ``_NO_PARTY``
    matches it, in a partisan race too, since the write-in mark says it is a candidate's row. A one-word name is a
    reader's fragment (GLM-OCR's "BAUM (Write-in)" with Rosenbaum's figures, 1994 primary), not a candidate."""
    name, write_in = write_in_of(_LEADING_MARK.sub("", cell))
    return _NO_PARTY.match(name) if write_in and len(name.split()) >= 2 and not _NOT_A_NAME.match(name) else None


# a race heading that names the one party its candidates stand for (1980's presidential electors: "PRESIDENT OF THE
# UNITED STATES (Barry Commoner, President, LaDonna Harris, Vice President) Citizens Party - Presidential Electors")
# every "<Name> Party" it prints counts, one or two capitalised words ("Citizens", "Workers World"): a heading naming two
# ("... Republican Party and Democratic Party") carries neither
_HEADING_PARTY = re.compile(r"\b(?P<party>[A-Z][a-z]+(?: [A-Z][a-z]+)?) Party\b")


def _heading_party(race: str | None) -> str | None:
    """The party a race's heading names, as printed ("Citizens", "Communist", "Workers World"), where it names one."""
    found = {m["party"] for m in _HEADING_PARTY.finditer(race or "")}
    return found.pop() if len(found) == 1 else None


def _joined_write_ins(lines: list[str]) -> list[str]:
    """A candidate's cell a reader broke over two lines, its write-in mark on the second with the row's figures
    ("(I) Frank Henry Beversdorf, Sr." then "(Write-in) | | ... | 2 |", GLM-OCR, 1982): one row again."""
    out: list[str] = []
    for line in lines:
        cells = _split_cells(line.strip()) if " | " in line or line.strip().startswith("|") else []
        if (
            cells
            and out
            and cells[0]
            and not write_in_of(cells[0])[0]
            and _CANDIDATE.match(out[-1].strip())
            and " | " not in out[-1]
        ):
            out[-1] = f"{out[-1].strip()} {cells[0]} | " + " | ".join(cells[1:])
            continue
        out.append(line)
    return out


def reading_rows(
    text: str, nonpartisan: bool = False, short: list[dict] | None = None, unmarked_write_ins: bool = True
) -> list[dict]:
    """A vision-model reading's candidates (``vlm.plain`` text: a table row a line, cells " | "-joined): the header row
    names the columns, a row of one cell is a race's heading, a "(DEM) Name" row a candidate's figures by column.
    A row with fewer cells than the header (a "--" lost, so no figure's column is known) is no row; given ``short``,
    its name and sorted digits are added there, a witness of digits like ``loose_rows``'s. ``unmarked_write_ins``: a
    write-in with no party's mark in a partisan race is a candidate (``_party_less_write_in``); not in a half of a page,
    whose edge cuts a name's head, party mark and all (DeepSeek-OCR-2's right half of the 1994 primary's p. 5: "AVID C.
    FARNSWORTH (Write-in)" for "(R) DAVID C. FARNSWORTH")."""
    cols: list[str | None] = []
    race = None
    district = None  # a district table's number (1974-1990), for the bare office headings under it
    county = None  # a one-county district's county, from its heading's brackets (1976, 1978)
    out = []
    # the rows under a new district's table before any office heading (1974's page 3: "| Dist. No. 4 | Apache | ... |
    # Total |", then Hardt's row, its "State Senator" line unread): settled by the heading after them, else dropped
    unheaded: list[dict] | None = None
    dropped: list[dict] = []

    def settle(next_race: str | None) -> None:
        """The unheaded rows of the district: its Senator's where the next heading is the district's House race (the
        canvass prints the Senate race first) and they are one candidate a party; else not read."""
        nonlocal unheaded
        if unheaded:
            parties = [r["party"] for r in unheaded]
            nxt = office_of(next_race or "")
            if (
                nxt[0].rstrip("s") == "State Representative"
                and nxt[1] == district
                and all(parties)
                and len(set(parties)) == len(parties)
            ):
                for r in unheaded:
                    r["race"] = f"State Senator - District No. {district}"
            else:
                dropped.extend(unheaded)
        unheaded = None

    for line in _joined_write_ins(text.splitlines()):
        # a row's cells, empty ones kept: a district's race leaves the counties outside it blank
        raw = re.sub(
            r"(?i)\bRER?PRESENT(?:IVE|ATIVES?)\b",
            lambda m: "Representative" if m[0].istitle() else "REPRESENTATIVE" if not m[0].upper().endswith("S") else m[0],
            line.strip(),
        )  # "STATE REPRESENTIVE" (1994)
        if _BLOCK_LABEL.fullmatch(raw):  # DeepSeek-OCR-2's grounding label for the block that follows, not a heading
            continue
        cells = _split_cells(raw) if " | " in line or raw.startswith("|") else _spaced(raw)
        if (
            len(cells) >= 2
            and re.fullmatch(r"\([A-Z]{1,4}\)", cells[0])
            and cells[1]
            and not _FIGURE.match(cells[1].replace(" ", ""))
        ):
            cells = [f"{cells[0]} {cells[1]}", *cells[2:]]  # the party's mark in a cell of its own: "(D) | Ted M. Martinez"
        if (
            len(cells) >= 3
            and cells[0]
            and not _CANDIDATE.match(cells[0])
            and _OFFICE_DISTRICT.match(cells[0])
            and _CANDIDATE.match(cells[1] or "")
        ):
            # a race's heading run into its first candidate's row ("| State Senator - District No. 22 | (REP) Steve
            # Robinson * | — | ...", 2024 primary, DeepSeek-OCR-2's Free OCR): the heading, then the row
            race = re.sub(r"\s+", " ", cells[0]).strip()
            cells = cells[1:]
        for i in range(len(cells) - 1):  # a heading split in two ("Santi | Cruz"): one column
            if cells[i + 1].lower() == "cruz" and cells[i].lower().startswith("san"):
                cells[i : i + 2] = ["Santa Cruz"]
                break
        named = [_column(c.replace(" ", "")) if c and not _FIGURE.match(c.replace(" ", "")) else None for c in cells]
        heads = [n for n in named if n is not None]
        # a district's own small table (1974-1990: "District No. 6 | Maricopa | Pima | Pinal | Total"): its counties
        # and TOTAL name the columns, its first cell the district the office headings under it are for
        small = (
            len(heads) >= 2 and heads[-1] == "TOTAL" and len(set(heads)) == len(heads) and not _CANDIDATE.match(cells[0] or "")
        )
        # a district wholly in one county prints that county alone and no Total (1992: "DISTRICT 13 | PIMA"): its one
        # figure is the TOTAL too
        alone = len(heads) == 1 and heads[0] != "TOTAL" and bool(_DISTRICT_CELL.match(cells[0] or ""))
        if alone:
            named = [*named, "TOTAL"]
        # a Total column alone under a district ("Dist. No. 13 | Total") or an office and district ("STATE SENATOR,
        # District 13 (Pima) | Total"): its county is the heading's bracketed one
        bare = _IN_COUNTY.sub("", cells[0] or "")  # "District No. 10 (Pima)": its county apart
        total_only = heads == ["TOTAL"] and bool(_DISTRICT_CELL.match(bare) or _OFFICE_DISTRICT.match(bare))
        if len(heads) >= 10 or small or alone or total_only:
            # by place in a table's cells only: a line spaced out without them (DeepSeek's Free OCR) drifts
            delimited = " | " in line or raw.startswith("|")
            cols = _header_by_place(named, cells) if len(heads) >= 10 and delimited else named
            county = None
            if total_only and (od := _OFFICE_DISTRICT.match(_IN_COUNTY.sub("", cells[0]))):
                settle(None)
                district = int(od["n"])
                race = f"{od['office'].strip()} - District No. {district}"
                county = (c := _IN_COUNTY.search(cells[0])) and _column(c[1].replace(" ", ""))
                continue
            new_district = (m := _DISTRICT_CELL.match(bare)) and int(m[1])
            if new_district and new_district != district:
                # another district's table: the race before it is not its race (Hardt, 1974's LD4 Senator, was stored
                # under LD2's House race)
                settle(None)
                race, unheaded = None, []
            district = new_district
            if total_only and (c := _IN_COUNTY.search(cells[0])):
                county = _column(c[1].replace(" ", ""))
            # the race in the header's first cell ("Governor | Apache | Cochise | ...")
            if cells[0] and named[0] is None and _OFFICE_WORD.search(cells[0]) and not _CANDIDATE.match(cells[0]):
                race = re.sub(r"\s+", " ", cells[0]).strip()
            continue
        first = cells[0] if cells else ""
        m = cast(
            "re.Match[str] | None",
            _CANDIDATE.match(first)
            or (
                cols
                and (nonpartisan or (race and _NONPARTISAN_RACE.search(race)))
                and not _NOT_A_NAME.match(first)
                and _NO_PARTY.match(first)
            )
            or (
                unmarked_write_ins
                and cols
                and any(c and _FIGURE.match(c.replace(" ", "")) for c in cells[1:])
                and _party_less_write_in(first)
            )
            or None,
        )
        if m and not _CANDIDATE.match(first) and _LEGISLATIVE_HEADING.match(first):
            m = None  # "State Representative" in a row of empty cells (1982): the next heading, not a candidate
        # a county outside the race: "---" (text layer), "-" or "—" (a reader)
        figs = ["" if re.fullmatch(_DASHES, f) else f for f in (c.replace(" ", "") for c in cells[1:])]
        if m and not cols and len(figs) == len(COUNTIES) + 1 and figs[-1] and _FIGURE.match(figs[-1]):
            # a reading with no header row (2012 primary, GLM-OCR's whole page): a row of every county and the TOTAL
            # is in the canvass's own order
            cols = [None, *COUNTIES, "TOTAL"]
        if m and cols and figs and all(not f or _FIGURE.match(f) for f in figs):
            # the columns the figures stand under: the header's, right-aligned (TOTAL last under TOTAL)
            heads = [c for c in cols if c is not None]
            while len(figs) > len(heads) and not figs[-1]:  # an empty column after TOTAL ("| 277 |  |")
                figs = figs[:-1]
            if len(heads) == 2 and heads[-1] == "TOTAL" and len([f for f in figs if f]) == 1:
                figs = [next(f for f in figs if f)] * 2  # a one-county table's figure, its TOTAL unprinted
            if heads == ["TOTAL"] and county and len(figs) == 1:
                heads, figs = [county, "TOTAL"], figs * 2  # a Total column alone: the heading's county's figure
            if len(figs) < len(heads):
                digits = sorted(int(f.replace(",", "")) for f in figs if f and not f.startswith("-"))
                if short is not None and digits:
                    short.append({"race": race, "party": _PARTY_LETTER.get(m["party"], m["party"]) or None,
                                  "name": write_in_of(m["name"])[0], "winner": False, "write_in": False, "figures": {},
                                  "every": digits})  # fmt: skip
                continue
            # every figure the row holds: a reader whose header drops a county ("Pinal") still read the row's digits (its
            # cells under the header's columns are the witness otherwise: a stray figure past them is dropped)
            every = sorted(int(f.replace(",", "")) for f in figs if f and not f.startswith("-"))
            exact = len(figs) == len(heads)  # a cell for each column: none extra or lost to shift the row by
            figs = figs[-len(heads) :]
            by_col = {c: (None if not f or f.startswith("-") else int(f.replace(",", ""))) for c, f in zip(heads, figs)}
            name, write_in = write_in_of(m["name"])
            party = m["party"] or None
            # a mark no reader could make out ("(?)"), or a letter no 1974-1990 canvass prints (GLM-OCR's "(C)" under
            # 1990's highlighter for an (R)): no party, not a wrong one
            if party == "?" or (party and len(party) == 1 and party not in _PARTY_LETTERS_PRINTED):
                party = None
            # a write-in under a heading that names its party (1980's Commoner, Citizens Party): that party, not none
            unmarked = write_in or bool(re.search(r"Write-?\s*In", first, re.I))
            if party is None and unmarked and (heading := _heading_party(race)):
                party = heading
            if race is None and unheaded is not None:
                unheaded.append(row := {})
            else:
                row = {}
            row.update({"race": race, "party": _PARTY_LETTER.get(party, party), "name": name, "winner": bool(m["win"]),
                        "write_in": write_in or bool(re.search(r"Write-?\s*In", first, re.I)), "figures": by_col,
                        "every": every, "exact": exact})  # fmt: skip
            out.append(row)
        elif first and not any(c and _FIGURE.match(c.replace(" ", "")) for c in cells[1:]) and not _SKIP_HEAD.match(first):
            # a party-less line naming an office is the next race's heading, not a party-less candidate ("Governor"
            # after a congressional district's race)
            heading = not m or (not _CANDIDATE.match(first) and _KNOWN_OFFICE.search(first))
            if (d := _DISTRICT_CELL.match(first)) and not any(cells[1:]):
                # "DISTRICT 11" on a line of its own (1992-1996): the district of the office headings that follow
                settle(None)
                district, race = int(d[1]), None
                continue
            if heading and len(first) > 3 and not _NOT_A_NAME.match(first):
                race = re.sub(r"\s+", " ", " ".join(c for c in cells if c)).strip()
                if (c := _IN_COUNTY.search(race)) and _column(c[1].replace(" ", "")):
                    county, race = _column(c[1].replace(" ", "")), _IN_COUNTY.sub("", race)
                    if (od := _OFFICE_DISTRICT.match(race)) and not district:
                        district, race = int(od["n"]), f"{od['office'].strip()} - District No. {od['n']}"
                if district and _LEGISLATIVE_HEADING.match(race):  # "State Senator" under "District No. 6"
                    race = f"{race} - District No. {district}"
                settle(race)
    settle(None)
    return [r for r in out if not any(r is x for x in dropped)]


def _placed_elsewhere(row: dict, readings: dict[str, list[dict]], key) -> str | None:
    """A checked OCR row whose figures a reader gives alike, summing too, but under other counties ("glm-ocr puts
    3,532 under Gila, the OCR under Graham"), or None."""
    mine = {c: v for c, v in row["counties"].items() if v}
    # another reader giving the figures under the OCR's own counties bears it out: one reader's columns drifting (a
    # page read in halves, across the cut) does not unsettle it
    for rows in readings.values():
        g = next((x for x in rows if key(x) == key(row)), None)
        if g and {c: v for c, v in g["figures"].items() if c != "TOTAL" and v} == mine:
            return None
    for reader, rows in sorted(readings.items()):
        g = next((x for x in rows if key(x) == key(row)), None)
        if not g or _check(g["figures"]) is not None or g["figures"].get("TOTAL") != row["votes"]:
            continue
        theirs = {c: v for c, v in g["figures"].items() if c != "TOTAL" and v}
        if sorted(theirs.values()) == sorted(mine.values()) and theirs != mine:
            moved = [
                (v, c, next((k for k, x in mine.items() if x == v and k not in theirs), "?"))
                for c, v in theirs.items()
                if mine.get(c) != v
            ]
            return "; ".join(f"{reader} puts {v:,} under {c}, the OCR under {o}" for v, c, o in moved)
    return None


_PARTIES = ("DEM", "REP", "LBT", "GRN", "AEL", "IND", "NOL", "AIP", "REF", "NAT", "NLP", "SOC", "PRO")


def _party(p: str | None) -> str | None:
    """A party code as the OCR misreads it ("BEM", "GEM" for DEM): the one known code a letter off, else as read."""
    if not p or p in _PARTIES:
        return p
    near = [q for q in _PARTIES if len(q) == len(p) and sum(a != b for a, b in zip(q, p)) == 1]
    return near[0] if len(near) == 1 else p


def _race_from(r: dict, g: dict) -> dict:
    """The reader's race for a row whose own is no heading (OCR noise, or none); or, where two readers put the row
    under one race of the same office as the OCR's but another district (2012 general: Hale and Peshlakai under
    LD7, the OCR under LD6), theirs."""
    mine = r.get("race") or ""
    # no heading, or a candidate's line the OCR ran into one ("(REP) Bradley D. Bettencourt a", 2026 primary: its
    # "court" is no office)
    if (not _OFFICE_WORD.search(mine) or re.match(r"\(\w{3}\)", mine)) and g.get("race") and _OFFICE_WORD.search(g["race"]):
        return {"race": g["race"]}
    if g.get("_race_agreed") and g.get("race"):
        mine, theirs = office_of(r.get("race") or ""), office_of(g["race"])
        if mine[0] == theirs[0] and theirs[1] is not None and mine[1] != theirs[1]:
            return {"race": g["race"]}
    return {}


def _figures(g: dict) -> dict:
    f = g["figures"]
    return {"votes": f.get("TOTAL"), "counties": {c: f[c] for c in COUNTIES if f.get(c) is not None}, "checks": None}


def _surname(name: str) -> str:
    """A name's surname: its last word, or where the canvass prints "Last, First" (1976: "Hubbard, Arthur J., Sr."),
    the words before the first comma; a suffix after a comma ("Arthur J. Hubbard, Sr.") does not make it so."""
    head, _, rest = name.partition(",")
    if rest.strip() and not re.fullmatch(r"(?i)\s*(?:jr|sr|ii|iii|iv)\.?\s*", rest):
        name = head
    # a stop run into the next word is a space ("JOHN C.ZAJAC" is zajac, not czajac)
    words = re.sub(r"[^a-z ]", "", unaccent(name).lower().replace("-", " ").replace(".", " ")).split()  # "Peña": pena
    words = [w for w in words if w not in {"jr", "sr", "ii", "iii", "iv"}]
    return words[-1] if words else ""


def _given(name: str) -> str:
    """A name's letters before its surname ("robertbob" of 'Robert "Bob" Burns'); "" where only the surname is read."""
    sur = _surname(name)
    words = re.sub(r"[^a-z ]", " ", unaccent(name).lower().replace(".", " ")).split()
    while words and words[-1] in {"jr", "sr", "ii", "iii", "iv"}:
        words.pop()
    if words and words[-1] == sur:
        words.pop()
    return "".join(words)


def _namesakes(row: dict, g: dict) -> bool:
    """Whether an existing row (the OCR's ``votes``/``counties``, or a reader's added one) and a reader's row ``g`` of
    one party and surname are two people: both read a given name, neither an initial or a start of the other nor near
    alike, and their figures apart (no TOTAL in common and no county figure but 0 shared)."""
    a, b = _given(row["name"]), _given(g["name"])
    if not a or not b:
        return False
    if a.startswith(b) or b.startswith(a) or SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.6:
        return False
    mine = {"TOTAL": row.get("votes"), **(row.get("counties") or {})}
    theirs = g["figures"]
    if mine["TOTAL"] is not None and mine["TOTAL"] == theirs.get("TOTAL"):
        return False
    return not any(v and theirs.get(c) == v for c, v in mine.items() if c != "TOTAL")


def _model(reader: str) -> str:
    """The model behind a reading: "deepseek-ocr-2-free" (another prompt) and "glm-ocr-halves" (the page in halves)
    are deepseek-ocr-2 and glm-ocr."""
    return re.sub(r"-(?:free|halves|tables|tb|loose|short|half-[LRTB])\b", "", reader)


def _digits_only(reader: str) -> bool:
    """A reading whose table cells drift (DeepSeek-OCR-2's Free OCR: an extra or a missing "—" moves a row's
    figures a county over): its digits bear out another model's reading, its columns are not used."""
    return "-free" in reader or reader.endswith("-loose")


def _values(r: dict) -> list[int]:
    return sorted(v for v in r["figures"].values() if v is not None)


def _cols(r: dict) -> set[str]:
    return {c for c, v in r["figures"].items() if c != "TOTAL" and v is not None}


def _with_ocr(row: dict, readings: dict[str, list[dict]], key) -> tuple[str, dict] | None:
    """A reader's row for an unchecked OCR row that the OCR bears out: its counties sum to its TOTAL, the OCR read every
    county figure it gives and read it alike, read no other county's, and the OCR's TOTAL (if it read one) is the same."""
    for reader, rows in sorted(readings.items()):
        g = next((x for x in rows if key(x) == key(row)), None)
        if not g or _check(g["figures"]) is not None:
            continue
        f = g["figures"]
        given = {c: v for c, v in f.items() if c != "TOTAL" and v is not None}
        extra = [c for c, v in row["counties"].items() if v and c not in given]  # the OCR's figure where it gives none
        if (
            given
            and not extra
            and all(row["counties"].get(c) == v for c, v in given.items())
            and row["votes"] in (None, f.get("TOTAL"))
        ):
            return reader, g
    return None


def mend(
    ocr: list[dict], readings: dict[str, list[dict]], page: int, race: str | None = None, fit=None, printed=None
) -> tuple[list[dict], int]:
    """A scanned page's candidates mended from two readers: a candidate whose figures both readers give alike and whose
    counties sum to the TOTAL takes them (``read`` names the readers); a candidate the OCR missed is added where both
    readers have it (under ``race`` where the readers give none: a race whose heading is on an earlier page). An
    unchecked OCR row the readers do not settle together takes one reader's figures where the OCR bears them out
    (``_with_ocr``: every county figure read alike by both, summing to the TOTAL).
    Returns the page's candidates and how many the readers settled."""
    key = lambda r: (_party(r["party"]), re.sub(r"[^a-z]", "", r["name"].lower()))
    agreed: dict[tuple, tuple[dict, str, bool]] = {}  # key -> (row, readers, both laid the figures out alike)
    layout = {k: v for k, v in readings.items() if not _digits_only(k)}
    ra = rb = None
    # two readings by different models laid out alike (a model's halves and its whole page are one reader)
    for (ra, a), (rb, b) in [(x, y) for i, x in enumerate(sorted(layout.items())) for y in sorted(layout.items())[i + 1 :]]:
        if _model(ra) == _model(rb):
            continue
        bb = {key(r): r for r in b}
        for r in a:
            o = bb.get(key(r))
            if key(r) not in agreed and o and o["figures"] == r["figures"] and _check(r["figures"]) is None:
                # the race that names a district where the other reader's lost it (1994 primary: "STATE SENATOR
                # NARICOPA" for "STATE SENATOR - District No. 3")
                if office_of(r.get("race") or "")[1] is None and office_of(o.get("race") or "")[1] is not None:
                    r = {**r, "race": o["race"]}
                # both readers under one district: that race outweighs the OCR's (a heading it misplaced)
                same_race = r.get("race") and o.get("race") and office_of(r["race"]) == office_of(o["race"])
                agreed[key(r)] = ({**r, "_race_agreed": bool(same_race)}, f"{ra}+{rb}", True)
        # the same row under a name one reader spelled a letter off ("Loren Tapahe", "Loren Tapabe") or with no party
        # mark: every figure alike, two or more of them, the names near and the parties not apart (1974-1994 scans)
        taken = {id(x) for x, _, _ in agreed.values()}
        ocr_keys = {key(x) for x in ocr}
        # only on a page the OCR read no rows of (a scan the vision models alone read): elsewhere the OCR's row names
        # the candidate, and a near match would take a reader's slip over it
        for r in a if not ocr else []:
            if key(r) in agreed or _check(r["figures"]) is not None or len([v for v in r["figures"].values() if v]) < 2:
                continue
            for o in b:
                if id(o) in taken or o["figures"] != r["figures"] or key(o) in agreed:
                    continue
                if r["party"] and o["party"] and _party(r["party"]) != _party(o["party"]):
                    continue
                if SequenceMatcher(None, key(r)[1], key(o)[1], autojunk=False).ratio() < 0.8:
                    continue
                # the spelling the OCR's own row of the page has, else GLM-OCR's (the 1974-1994 scans have no OCR rows):
                # never a reader's misreading over a name already right ("McCally" for McSally)
                first, second = (
                    (o, r)
                    if (key(o) in ocr_keys and key(r) not in ocr_keys)
                    or (key(r) not in ocr_keys and _model(rb) == "glm-ocr" and _model(ra) != "glm-ocr")
                    else (r, o)
                )
                g = {**first, "party": first["party"] or second["party"]}
                if office_of(g.get("race") or "")[1] is None and office_of(second.get("race") or "")[1] is not None:
                    g["race"] = second["race"]
                agreed[key(g)] = ({**g, "_race_agreed": False}, f"{ra}+{rb}-near", True)
                taken.add(id(o))
                break
    # one reading whose counties sum to its TOTAL, and another model's of the same candidate with that TOTAL, its own
    # counties not summing, and every county alike but one or two, each a one-figure slip: the summing reading's
    # figures, on a scan no OCR read only (1974's Governor: GLM-OCR's Castro is 100 over in one county; 1974's
    # Corporation Commission: Bud Tims, the Claude readings apart in Apache and Greenlee, 1,856 and 1,085 summing).
    # Two readings that both sum and differ are settled only by a third model's reading with one's differing cells
    # and none of the other's (1988's SD4: Hardt's 2,290 and 328, or 2,298 and 320; GLM-OCR's text has the first)
    if not ocr:
        near_name = lambda a, b: SequenceMatcher(None, key(a)[1], key(b)[1], autojunk=False).ratio() >= 0.8  # noqa: E731
        for (ra, a), (rb, b) in [(x, y) for x in sorted(layout.items()) for y in sorted(layout.items()) if x[0] != y[0]]:
            if _model(ra) == _model(rb):
                continue
            for r in a:
                total = r["figures"].get("TOTAL")
                if not total or _check(r["figures"]) is not None or len(_cols(r)) < 2:
                    continue
                if any(near_name(x, r) and x["figures"].get("TOTAL") == total for x, _, _ in agreed.values()):
                    continue
                for o in b:
                    if o["figures"].get("TOTAL") != total or _cols(o) != _cols(r) or not near_name(o, r):
                        continue
                    if r["party"] and o["party"] and _party(r["party"]) != _party(o["party"]):
                        continue
                    apart = [c for c in _cols(r) if r["figures"][c] != o["figures"][c]]
                    if not (1 <= len(apart) <= 2 and all(_one_slip(r["figures"][c], o["figures"][c]) for c in apart)):
                        continue
                    label = f"{ra}+{rb}-slip"
                    if _check(o["figures"]) is None:
                        # both sum (1988's SD4: Hardt's 2,290 and 328, or 2,298 and 320): a third model's reading of the
                        # candidate with every one of this reading's cells where the two differ, and none of the
                        # other's, settles it (GLM-OCR's text has 2,290 and 328)
                        mine, theirs = {r["figures"][c] for c in apart}, {o["figures"][c] for c in apart}
                        third = [
                            x
                            for rw, rows in readings.items()
                            if _model(rw) not in (_model(ra), _model(rb))
                            for x in rows
                            if near_name(x, r)
                            and mine <= set(x.get("every") or _values(x))
                            and not theirs & set(x.get("every") or _values(x))
                        ]
                        if not third:
                            continue
                        label = f"{ra}+{rb}-slip-witnessed"
                    agreed[key(r)] = ({**r, "party": r["party"] or o["party"], "_race_agreed": False}, label, True)
                    break
    # a one-county district's table (1974-1990: "Dist. No. 5 (Yuma)", a Total column alone) the two models read alike
    # but for the county in its heading (GLM-OCR's "(Pima)"): the TOTAL both read, the county left unsaid
    for (ra, a), (rb, b) in [(x, y) for i, x in enumerate(sorted(layout.items())) for y in sorted(layout.items())[i + 1 :]]:
        if _model(ra) == _model(rb):
            continue
        bb = {key(r): r for r in b}
        for r in a:
            o = bb.get(key(r))
            if key(r) in agreed or not o or r["figures"] == o["figures"]:
                continue
            ca, cb = _cols(r) - {"TOTAL"}, _cols(o) - {"TOTAL"}
            # both name one county, apart; or one names it and the other prints the Total alone (a Total-only table
            # whose county one reader took from the heading's brackets, 1976): nothing contradicts that county
            if not ((len(ca) == 1 and len(cb) == 1 and ca != cb) or (len(ca) + len(cb) == 1)):
                continue
            total = r["figures"].get("TOTAL")
            if not total or total != o["figures"].get("TOTAL") or set(r["figures"].values()) != {total}:
                continue
            if set(o["figures"].values()) != {total}:
                continue
            if office_of(r.get("race") or "") != office_of(o.get("race") or ""):
                continue
            named = r if ca else o if cb else None
            figures = dict(named["figures"]) if named and len(ca) + len(cb) == 1 else {"TOTAL": total}
            agreed[key(r)] = ({**r, "figures": figures, "_race_agreed": True}, f"{ra}+{rb}-total", True)
    # two models' readings alike to the digits but laid out apart (a half page's columns shifted one county: Rogers's
    # 10,479 under La Paz for Maricopa, 2012 primary): the one whose counties the district's map holds, where only
    # one does (``fit``: race -> counties -> True, False or None where no map is held)
    if fit is not None:
        for (ra, a), (rb, b) in [(x, y) for i, x in enumerate(sorted(layout.items())) for y in sorted(layout.items())[i + 1 :]]:
            if _model(ra) == _model(rb):
                continue
            bb = {key(r): r for r in b}
            for r in a:
                o = bb.get(key(r))
                if key(r) in agreed or not o or _check(r["figures"]) is not None or _check(o["figures"]) is not None:
                    continue
                if _values(r) != _values(o) or r["figures"] == o["figures"]:
                    continue
                fa, fb = fit(r.get("race") or race, _cols(r)), fit(o.get("race") or race, _cols(o))
                if fa is True and fb is False:
                    agreed[key(r)] = (r, f"{ra}+{rb}-digits", True)
                elif fb is True and fa is False:
                    agreed[key(r)] = (o, f"{rb}+{ra}-digits", True)
    # a reader whose cells drift (DIGITS_ONLY) bears out a layout reader's digits, not their columns: the same figures
    # (the TOTAL among them), with the columns those of another of the race's candidates on the page or the OCR's row
    by_key = {key(r): r for r in ocr}
    for lr, rows in sorted(layout.items()):
        # another model's reading, not the same model's under another prompt
        # on a scan no OCR read, a layout reading by another model bears out digits too, its columns not used (1976's
        # LD12: DeepSeek's Kromko 13,689 under Gila, where the Claude readings give Pima 13,689 and 13,669)
        witnesses = sorted(
            (k, v) for k, v in readings.items() if _model(k) != _model(lr) and (_digits_only(k) or (not ocr and k in layout))
        )
        for dr, drows in witnesses:
            dd = {key(r): r for r in drows}
            for g in rows:
                k, o = key(g), dd.get(key(g))
                if dr.endswith("-short-loose") and not (k in by_key and by_key[k]["checks"]):
                    continue  # a row short of a cell bears out only a row the OCR read and could not check
                if o is None and (dr.endswith("-loose") or (_digits_only(dr) and k in by_key and by_key[k]["checks"])):
                    # a name and its figures found anywhere in a reading's text, its party mark misread ("(B) Peter
                    # Rios", "ID) Lola Alston"), or, for a row the OCR read and could not check, a letter of it lost
                    # ("MICHELLE UGENI-RITA", 2016 primary, the Free OCR): the one near name of the witness's
                    near = [x for x in drows if SequenceMatcher(None, k[1], key(x)[1], autojunk=False).ratio() >= 0.8]
                    o = near[0] if len(near) == 1 else None
                # a one-county row (the county's figure is the TOTAL): the witness's TOTAL alone bears it out, its cells
                # cut short (2012 general: "68,527" for Kavanagh's Maricopa 68,527 and TOTAL 68,527)
                one = bool(o) and len(_cols(g)) == 1 and set(_values(o) or o.get("every") or ()) == set(_values(g))
                if (
                    k in agreed
                    or not o
                    or _check(g["figures"]) is not None
                    or (_values(g) not in (_values(o), o.get("every")) and not one)
                ):
                    continue
                cols = _cols(g)
                # the race's other candidates, or (a legislative district's one table: its two chambers print the same
                # counties, 1974-1990) the other chamber's in the district: Swink, unopposed for SD7 in 1980
                dist = office_of(g.get("race") or "")
                peers = [
                    x for x in rows
                    if x is not g and _check(x["figures"]) is None
                    and (x["race"] == g["race"] or (dist[0] in _LEGISLATIVE and dist[1]
                         and office_of(x.get("race") or "")[1] == dist[1] and office_of(x.get("race") or "")[0] in _LEGISLATIVE))
                ]  # fmt: skip
                ocr_row = by_key.get(k)
                # or one county the district's map holds: a candidate in a district across counties prints a figure in
                # each, so one figure that is the TOTAL is the district's one county (2012's CD8: Trent Franks, his row
                # atop page 6 under page 5's heading, Maricopa 172,809; the digits-only witness put it under Gila)
                in_map = len(cols) == 1 and fit is not None and fit(g.get("race") or race, cols) is True
                # or a statewide race's one candidate (1986: Rose Mofford, unopposed for Secretary of State): every
                # county, as the page's other statewide candidates print them
                alone = (
                    not peers
                    and not dist[1]
                    and (dist[0] in _ONE_ROW_OFFICES or dist[0].startswith("Corporation Commissioner"))
                    and len(cols - {"TOTAL"}) >= 14
                    and any(x is not g and _check(x["figures"]) is None and _cols(x) == cols for x in rows)
                )
                # the peers are the same reading's rows: a table that reader shifted a column shifts them alike (2016
                # primary, LD5: Jones's and Cobb's Mohave figures under Navajo, La Paz's under Maricopa). Their columns
                # stand only with a witness outside that reading: the district's map holding every column, or a
                # second reader laying a row of the race out under the same columns (two models alike, or the OCR)
                by_peers = any(_cols(x) == cols for x in peers)
                if by_peers and fit is not None and (mapped := fit(g.get("race") or race, cols)) is not None:
                    by_peers = mapped
                elif by_peers:
                    here = office_of(g.get("race") or race or "")
                    by_peers = (
                        # a statewide race's row in every county: no column of it can have moved
                        (here[1] is None and len(cols) >= len(COUNTIES) - 1)
                        # a district's own table (1974-1996: "DISTRICT 22 | MARICOPA"), a figure under each of its
                        # counties: the printed header is the district's county list, and a shifted row leaves one blank
                        or (len(set(g["figures"]) - {"TOTAL"}) < len(COUNTIES) - 1 and set(g["figures"]) - {"TOTAL"} == cols)
                        or any(
                            office_of(x.get("race") or race or "") == here and _cols(x) == cols
                            for rw, xs in layout.items()
                            if _model(rw) != _model(lr)
                            for x in xs
                            if _check(x["figures"]) is None
                        )
                        or any(office_of(x.get("race") or "") == here and set(x["counties"]) == cols for x in ocr)
                        # no map and no second reader: the reader's own row, a cell under every column of its header
                        # and none over (Jones's 2016 row had a dash too many)
                        or bool(g.get("exact"))
                    )
                if by_peers or (ocr_row and set(ocr_row["counties"]) == cols) or in_map or alone:
                    # the name as the witness spaces it, where the layout reader ran it together ("JohnKavanagh")
                    if " " not in g["name"].strip() and " " in o["name"].strip():
                        g = {**g, "name": o["name"]}
                    agreed[k] = (g, f"{lr}+{dr}", False)
    if not ocr:
        agreed = {k: (_settled_name(g, readings, key, printed), label, alike) for k, (g, label, alike) in agreed.items()}
        # one candidate settled twice, under two spellings or two races (1988's Susan Kayler: the Claude readings'
        # LD28 and GLM-OCR's under a heading it misplaced, LD20): the same figures and a near name are one row, the
        # one two table readings agree on kept over one a text witness bears out
        kept: dict[tuple, tuple] = {}
        for k, (g, label, alike) in sorted(agreed.items(), key=lambda kv: "-loose" in kv[1][1]):
            twin = next(
                (
                    x
                    for x, (h, _, _) in kept.items()
                    if _values(h) == _values(g) and SequenceMatcher(None, key(h)[1], key(g)[1], autojunk=False).ratio() >= 0.8
                ),
                None,
            )
            if twin is None:
                kept[k] = (g, label, alike)
        agreed = kept
    settled = 0
    out, matched = [], set()
    for r in ocr:
        g, label, alike = agreed.pop(key(r), (None, None, False))
        if g and (alike or r["checks"]):  # a digits-only witness settles an unchecked row, never outweighs a checked one
            matched.add(len(out))
            new = _figures(g)
            # two readers alike outweigh the OCR even where its own figures sum: it misreads a digit in a cell and the
            # TOTAL together (2012 primary, Petersen 42,430 and 42,500 for 12,430 and 12,500), or reads a figure under
            # the next county (2012 primary, Winn's Cochise figure under Coconino)
            if r["checks"] or (new["votes"], new["counties"]) != (
                r["votes"],
                {c: v for c, v in r["counties"].items() if v is not None},
            ):
                r = {**r, **new, **_race_from(r, g), "party": g["party"] or r["party"], "read": label}
                settled += 1
            elif alike:  # the figures alike: the race and party the readers give (Holt under LD10 for LD11)
                r = {**r, **_race_from(r, g), "party": g["party"] or r["party"]}
        elif g:
            matched.add(len(out))
        elif r["checks"] and (one := _with_ocr(r, layout, key)):
            # one reader and the OCR: every county figure the reader gives is the OCR's too, and they sum to its TOTAL
            matched.add(len(out))
            reader, g = one
            r = {**r, **_figures(g), **_race_from(r, g), "read": f"{reader}+tesseract"}
            settled += 1
        if r.get("read") == "ocr" and not r["checks"] and (moved := _placed_elsewhere(r, layout, key)):
            # its figures sum, but a reader puts one under another county: a sum cannot tell the column
            r = {**r, "checks": moved}
        out.append(r)
    for g, label, alike in agreed.values():
        # the OCR's own row under a name it misread ("Mlchele Reagan"): the same party's closest unmatched name
        near = [(SequenceMatcher(None, key(g)[1], key(r)[1], autojunk=False).ratio(), i) for i, r in enumerate(out)
                if i not in matched and _party(r["party"]) == _party(g["party"])]  # fmt: skip
        score, i = max(near, default=(0.0, -1))
        if score >= 0.75:
            matched.add(i)
            r = out[i]
            # an unchecked row, or a checked one two models' readings alike outweigh (Antenori's 17,266, a digit
            # misread in the cell and the TOTAL together, for 17,260)
            if r["checks"] or (alike and (_figures(g)["votes"], _figures(g)["counties"]) != (r["votes"], r["counties"])):
                out[i] = {
                    **r,
                    "name": g["name"],
                    "party": g["party"] or r["party"],
                    **_figures(g),
                    **_race_from(r, g),
                    "read": label,
                }
                settled += 1
            elif alike:  # the figures alike: the readers' name and party for the OCR's misreading ("BEM Steve Fariey")
                out[i] = {**r, "name": g["name"], "party": g["party"] or r["party"], **_race_from(r, g)}
            continue  # a checked OCR row stands: its figures added up too
        same = [
            i
            for i, r in enumerate(out)
            if r["party"] == g["party"]
            and _surname(r["name"]) == _surname(g["name"])
            and office_of(r.get("race") or "") == office_of(g.get("race") or race or "")
        ]
        # the OCR's unchecked row under the surname alone ("Lyon" for Hollace Lyon, 2018 HD11: counties summing to
        # 108,002 against a TOTAL of 97,992): the readers' row in its place
        loose = [i for i in same if i not in matched and out[i].get("read") == "ocr" and out[i]["checks"]]
        if len(loose) == 1 and len(same) == 1:
            i = loose[0]
            matched.add(i)
            out[i] = {**out[i], "name": g["name"], "party": g["party"] or out[i]["party"], **_figures(g),
                      **_race_from(out[i], g), "read": label}  # fmt: skip
            settled += 1
            continue
        # a name too unlike to settle, but the same surname in the race: not added beside it, unless the two are two
        # people: given names apart and figures apart (1992 general, House 17: Brenda Burns 34,071 and Robert "Bob"
        # Burns 28,135, two readers alike)
        # the OCR's row under the surname alone, its figures the readers' to the digit ("Ansari", 2024 general CD3,
        # where two readers give "Yassamin Ansari" and 143,336): the readers' name
        bare = [i for i in same if i not in matched and not _given(out[i]["name"])]
        fig = _figures(g)
        if alike and len(same) == 1 and len(bare) == 1:
            i = bare[0]
            mine = {c: v for c, v in (out[i].get("counties") or {}).items() if v is not None}
            if (out[i].get("votes"), mine) == (fig["votes"], fig["counties"]):
                matched.add(i)
                out[i] = {**out[i], "name": g["name"], "party": g["party"] or out[i]["party"]}
                continue
        if any(not _namesakes(out[i], g) for i in same):
            continue
        # a name and a party no reader made out, the figures settled (1990's Superintendent "(?) ?" and Mine Inspector
        # "(?) ? K. Martin", under the highlighter): not added, a candidate the index cannot name. A row with its party
        # and part of its name read stays, the "?" kept (1988's "(D) Laura ?", 15,029)
        if not g["party"] and ("?" in g["name"] or not key(g)[1]):
            continue
        out.append({"race": g["race"] or race, "party": g["party"], "name": g["name"], "write_in": g["write_in"],
                    "winner": g["winner"], "page": page, **_figures(g), "read": label})  # fmt: skip
        if g.get("_name_apart"):  # the Claude readings give the name's party apart: not checked
            out[-1]["checks"] = g["_name_apart"]
        settled += 1
    # a piece of a name printed on two lines that the OCR read as a row of its own ('"Robbie"' of 'Robert "Robbie"
    # Hernandez / McDonald Jr.', 2026 primary), no TOTAL to it, or a name the OCR cut short with a figure of the settled
    # row's: dropped where the readers settled the whole name
    letters = lambda r: key(r)[1]
    whole = [x for x in out if x.get("read") != "ocr"]
    out = [
        r for r in out
        if not (r.get("read") == "ocr" and r["checks"] and len(letters(r)) >= 4
                and any(_party(x["party"]) == _party(r["party"]) and letters(r) in letters(x) and letters(r) != letters(x)
                        # no figures, or a figure of the settled row's own: the same candidate read twice ("Shelley" with
                        # Shelley Renne-Leon's 25,651, 2018 HD14)
                        # a shared county figure that is not 0: ("Greenlee", 0) is any small race's, not the candidate's
                        and (r.get("votes") is None or r.get("votes") == x.get("votes")
                             or any(v for _, v in set((r.get("counties") or {}).items()) & set((x.get("counties") or {}).items())))
                        for x in whole))
    ]  # fmt: skip
    # the winner's asterisk Tesseract lost ("(REP) Andy Biggs *" read without it, 2026 primary): kept where two
    # models' readings print it for the candidate (the OCR's own mark stands either way)
    marks: dict[tuple, set[str]] = {}
    for reader, rows in readings.items():
        for g in rows:
            if g.get("winner"):
                marks.setdefault(key(g), set()).add(_model(reader))
    out = [{**r, "winner": True} if not r.get("winner") and len(marks.get(key(r), ())) >= 2 else r for r in out]
    return out, settled


def _settled_name(g: dict, readings: dict[str, list[dict]], key, printed=None) -> dict:
    """A row two readers settled on a scan no OCR read (1974-1996), its name and party as the page prints them. The
    figures are settled already; the spelling is the Claude readings', which leave a "?" rather than guess, where a
    Claude reading of the page has one row of a name near it (its table row or its text: "Raul H. Castro", "Georgia
    Staton", "Ray Rottas", "DeConcini", "Cummiskey" where GLM-OCR or DeepSeek read "Paul", "State", "Rettas",
    "DeGoncini", "Cusmelkey"), and the two Claude readings, where both have it, spell it alike. Else the row's own
    name, the one the two readers that settled its figures give (where the Claude readings differ, "Van Dorpe" and
    "Van Doren", that can be either: a spelling left unsettled), unless it has a letter no reader made out ("Mah?ey"):
    then GLM-OCR's of the same figures, else the one most readers give. A name of the row's own letters keeps its spacing. The
    party is the Claude reading's where it gives one, else the row's, else the one every reader gives; a mark under
    the 1990 highlighter is not guessed."""
    letters = key(g)[1]
    if not letters:
        return g
    near = lambda r: SequenceMatcher(None, letters, key(r)[1], autojunk=False).ratio() >= 0.8  # noqa: E731
    if apart := _party_apart_claude(g, readings, key, near, printed):
        return apart
    claude: dict[str, list[dict]] = {}
    for reader, rows in readings.items():
        m = _model(reader)
        if m in ("claude-fresh", "claude-fresh-sonnet"):
            hits = [r for r in rows if near(r) and "?" not in r["name"] and key(r)[1]]
            if g["party"]:
                hits = [r for r in hits if not r["party"] or _party(r["party"]) == _party(g["party"]) or key(r)[1] == letters]
            claude.setdefault(m, []).extend(hits)
    spelled = {m: {key(r)[1]: r for r in hits} for m, hits in claude.items() if hits}  # a reading without the row: no say
    sure = [next(iter(v.values())) for v in spelled.values() if len(v) == 1]
    party = g["party"]
    if sure and len(sure) == len(spelled) and len({key(r)[1] for r in sure}) == 1:
        pick = next((r for r in sure if r in claude.get("claude-fresh", [])), sure[0])
        name = pick["name"]
        party = _party(pick["party"]) or party
    elif "?" not in g["name"]:
        name = g["name"]
    else:
        same = [(reader, r) for reader, rows in readings.items() if not _digits_only(reader) for r in rows
                if r["figures"] == g["figures"] and near(r) and "?" not in r["name"] and key(r)[1]]  # fmt: skip
        if not same:
            return g
        counts: dict[str, int] = {}
        for _, r in same:
            counts[r["name"]] = counts.get(r["name"], 0) + 1
        best = max(counts.values())
        glm = next((r["name"] for reader, r in same if _model(reader) == "glm-ocr" and counts[r["name"]] == best), None)
        name = glm or max(counts, key=lambda n: counts[n])
    if re.sub(r"[^a-z]", "", name.lower()) == letters:
        name = g["name"]
    # a write-in every Claude reading of the row gives no party is printed with none ("(Write-in) Harold Bates", 1974):
    # not another reader's stray mark (DeepSeek-OCR-2's "(R)", left from the line above)
    unmarked = g.get("write_in") and sure and len(sure) == len(spelled) and not any(r["party"] for r in sure)
    if not party and not unmarked:
        parties = {_party(r["party"]) for rows in readings.values() for r in rows if r["party"] and near(r)}
        party = parties.pop() if len(parties) == 1 else None
    return {**g, "name": name, "party": party}


def _party_apart_claude(g: dict, readings: dict[str, list[dict]], key, near, printed) -> dict | None:
    """The row where the two Claude readings of the page give its candidate two party marks (1988 HD12: "(N) Wynonia
    Brewington Burke" and "(R) Hymonia Brewington Burke"; GLM-OCR's "(R) Myronia Brewington Durke" settled the figures
    with the second): no reader's mix of name and party stands. The name and party are the reading's whose spelling
    the canvass prints elsewhere (``printed``: letters -> whether another page's Claude reading has them; page 2
    prints the New Alliance ticket's "Wynonia Brewington Burke"), where exactly one does; else the row's name with no
    party. Either way the row is not checked (``_name_apart`` says why). None where the Claude readings do not differ
    on the party."""
    rows: dict[str, dict] = {}
    for reader, rs in readings.items():
        m = _model(reader)
        if m in ("claude-fresh", "claude-fresh-sonnet") and m == reader:  # each table reading itself, no variant
            hits = [r for r in rs if near(r) and "?" not in r["name"] and key(r)[1] and r["party"]]
            if len(hits) == 1:
                rows[m] = hits[0]
    parties = {_party(r["party"]) for r in rows.values()}
    if len(rows) < 2 or len(parties) < 2:
        return None
    said = "; ".join(f"{_public(m)} ({r['party']}) {r['name']}" for m, r in sorted(rows.items()))
    shown = [r for r in rows.values() if printed is not None and printed(key(r)[1])]
    if len(shown) == 1:
        pick = shown[0]
        why = f"the readers give the party apart ({said}); name and party as the reading whose spelling the canvass prints elsewhere"
        return {**g, "name": pick["name"], "party": _party(pick["party"]), "_name_apart": why}
    return {**g, "party": None, "_name_apart": f"the readers give the party apart ({said}); party left unsaid"}


def _public(reader: str) -> str:
    from azlex_tools.ocr import vlm

    return vlm.public_label(reader) or reader


_LOOSE = re.compile(
    r"[(\[{|I]\s*(?P<party>[A-Z?]{1,4})\s*[)}\]]\s*(?P<name>[A-Za-z*\"“”'][^|\d()\[\]{}]*?)\s*"
    r"(?P<figs>(?:\|?\s*\d{1,3}(?:,\d{3})*\s*)+)"
)


def loose_rows(text: str) -> list[dict]:
    """Every "(P) Name  figures" a reading's text holds, wherever it sets them (several in one table row, "(B) Peter
    Rios | 641 | 6,170 | 11,228 | 722 | 18,761 | (B) Jesus ..."; a name and its figure on a line of their own,
    "(D) Lola Alston 16,405"): the name and the sorted digits, for a witness of digits (``mend``), never a row."""
    out = []
    for m in _LOOSE.finditer(text):
        name = m["name"].strip(" *|\"“”'")
        digits = sorted(int(f.replace(",", "")) for f in re.findall(r"\d{1,3}(?:,\d{3})*", m["figs"]))
        if len(re.sub(r"[^a-z]", "", name.lower())) >= 4 and digits:
            out.append({"race": None, "party": None, "name": name, "winner": False, "write_in": False, "figures": {},
                        "every": digits})  # fmt: skip
    return out


def _cells(line: str) -> list[str]:
    raw = line.strip()
    if " | " in raw:
        return _split_cells(raw)
    return _spaced(raw)


def _split_cells(raw: str) -> list[str]:
    """A table row's cells, empty ones kept. A reader's markdown row can close a cell with no space before the bar
    ("| 8,898| 453,819|") and bold a heading ("**Governor**")."""
    raw = re.sub(r"\*\*", "", raw).strip()
    return [c.strip() for c in re.split(r"\s*\|\s*", re.sub(r"^\|\s?|\s?\|$", "", raw))]


# a blank cell as the readers print it: "---", "-", "—", and GLM-OCR's CJK "一" (2012 primary)
_DASHES = r"[-–—一－]+"


def _blank_or_figure(c: str) -> bool:
    c = c.replace(" ", "")
    return not c or bool(re.fullmatch(_DASHES, c)) or bool(_FIGURE.match(c))


# a race's heading names an office (a half's other lines are its running head and column names, cut short)
_OFFICE_WORD = re.compile(
    r"DISTRICT|SENAT|REPRESENTATIVE|GOVERNOR|SECRETARY|ATTORNEY|TREASURER|SUPERINTENDENT|INSPECTOR|CORPORATION|"
    r"CONGRESS|JUSTICE|JUDGE|PROPOSITION|PRESIDENT|COMMISSION|MINE|BOARD|MEMBER|ELECTOR|RECALL|COURT|COUNCIL",
    re.I,
)


def halves_rows(left: str, right: str) -> list[dict]:
    """A page read as a left and a right half that share a column (a reader that stops at a run of dashes reads each
    half whole): the left half's candidates, in order, each with the right half's row of figures in the same place.
    The left's cells stand under the first columns, the right's under the last (it begins mid-table); a column both
    halves read must agree, and the halves must hold as many rows, else nothing is read."""
    if not re.search(r"\d,\d{3}", right):
        # a narrow table the left half holds whole, the right half blank or a reader's counting loop (1974-1990's
        # district tables): the left half alone is the reading
        return reading_rows(left)
    cols = [*COUNTIES, "TOTAL"]
    race, names = None, []
    above = 0  # the left's rows of figures that are no candidate's (registration, ballots cast), above its candidates
    for line in left.splitlines():
        cells = _cells(line)
        first = cells[0] if cells else ""
        m = _CANDIDATE.match(first)
        figures_only = [c for c in cells[1:] if c]
        if not m and first and figures_only and all(_FIGURE.match(c.replace(" ", "")) for c in figures_only):
            # one below a candidate: the halves' rows are not paired by place
            above = -1 if names or above < 0 else above + 1
            continue
        if m:
            figs = [c for c in cells[1:] if c]
            # the cell at the cut may be a figure's head ("5,1"): its column is read from the right half
            if all(_blank_or_figure(c) for c in figs[:-1]) and (not figs or re.fullmatch(r"[\d,.\s–—一－-]*", figs[-1])):
                names.append((race, m, figs))
        elif first and not any(_FIGURE.match(c.replace(" ", "")) for c in cells[1:]) and not _SKIP_HEAD.match(first):
            if _OFFICE_WORD.search(first) and not any(_column(w) is not None for w in first.split()):
                race = re.sub(r"\s+", " ", first).strip(" |")
    figure_rows = []
    for line in right.splitlines():
        cells = [c for c in _cells(line) if c]
        edge_ok = bool(cells) and bool(re.fullmatch(r"[\d,.\s–—一－-]*", cells[0]))  # the cell at the cut: a figure's tail
        if (
            len(cells) >= 2
            and edge_ok
            and all(_blank_or_figure(c) for c in cells[1:])
            and any(_FIGURE.match(c.replace(" ", "")) for c in cells)
        ):
            figure_rows.append(cells)
    # a reader that numbers the right half's rows (2012 primary, GLM-OCR: "1 | — | 34 | ..."): the numbers run 1, 2,
    # 3 ... and are no column
    if figure_rows and all(r[0] == str(i + 1) for i, r in enumerate(figure_rows)) and len(figure_rows) > 2:
        figure_rows = [r[1:] for r in figure_rows]
    # the right half's rows above the candidates (the registration and ballots-cast block, 2012's CD8 special primary):
    # where the left holds as many such rows above its candidates, the candidates are the right's last rows. Each row
    # then sums only with its left figure, a check a row misplaced by a line cannot pass, so every row must hold one
    # and sum, else nothing is read
    tail = bool(names) and above > 0 and len(figure_rows) == len(names) + above
    if tail:
        figure_rows = figure_rows[-len(names) :]
    if not names or len(names) != len(figure_rows):
        return []
    as_int = lambda c: (
        None if not c or not _FIGURE.match(c.replace(" ", "")) or c.startswith("-") else int(c.replace(",", "").replace(" ", ""))
    )
    out = []
    for (r_race, m, lfigs), rfigs in zip(names, figure_rows):
        if len(lfigs) + len(rfigs) < len(cols) or len(lfigs) > len(cols) or len(rfigs) > len(cols):
            return []  # the halves must cover the table between them
        lcols, rcols = cols[: len(lfigs)], cols[len(cols) - len(rfigs) :]
        lv = dict(zip(lcols, map(as_int, lfigs)))
        rv = dict(zip(rcols, map(as_int, rfigs)))
        by_col: dict[str, int | None] = {}
        for c in cols:
            if c not in rv:
                by_col[c] = lv[c]
            elif c not in lv:
                by_col[c] = rv[c]
            # the cut runs through the shared columns: a half's cell at the cut is read short ("5,1" for "5,279",
            # "394" for "1,394"); the half where the column is not at the cut reads it whole
            elif c != lcols[-1]:
                by_col[c] = lv[c]
            elif c != rcols[0]:
                by_col[c] = rv[c]
            else:  # at the cut in both halves: alike, or one the other's tail
                v, w = lv[c], rv[c]
                if v != w and not (v is not None and w is not None and (str(v).endswith(str(w)) or str(w).endswith(str(v)))):
                    return []
                by_col[c] = max(x for x in (v, w) if x is not None) if (v is not None or w is not None) else None
        name, write_in = write_in_of(m["name"])
        if tail and (_check(by_col) is not None or not any(v for v in lv.values() if v) or not any(rv.values())):
            return []
        out.append({"race": r_race, "party": m["party"], "name": name, "winner": bool(m["win"]),
                    "write_in": write_in, "figures": by_col})  # fmt: skip
    return out


_DIST_HEAD = re.compile(r"(?i)^\s*Dist(?:rict\.?|\.)?\s*No\b")


def side_by_side(html_text: str) -> str | None:
    """GLM-OCR's reading of a page of small district tables printed side by side (1974-1990) as one HTML table, its
    rows cut back into each district's own table: a "Dist. No." header cell starts a table at its column, and a
    candidate's cell that also holds the office ("State Senator<br>(D) Rob Stump") gives the office's heading first.
    Lines in ``reading_rows``' form, each table whole before the next; None when the reading is not such a table."""
    from html.parser import HTMLParser

    class _Rows(HTMLParser):
        def __init__(self):
            super().__init__()
            self.rows, self.cell, self.span = [], None, 1

        def handle_starttag(self, tag, attrs):
            if tag == "tr":
                self.rows.append([])
            elif tag in ("td", "th"):
                self.cell, self.span = [], int(dict(attrs).get("colspan") or 1)
            elif tag == "br" and self.cell is not None:
                self.cell.append("\n")

        def handle_endtag(self, tag):
            if tag in ("td", "th") and self.cell is not None and self.rows:
                self.rows[-1].append(("".join(self.cell).strip(), self.span))
                self.cell = None

        def handle_data(self, data):
            if self.cell is not None:
                self.cell.append(data)

    if "<table" not in html_text:
        return None
    p = _Rows()
    p.feed(html_text)
    out: list[str] = []
    starts: list[int] = []
    blocks: dict[int, list[str]] = {}

    def flush():
        for s in starts:
            out.extend(blocks.get(s, []))
        blocks.clear()

    for row in p.rows:
        placed, col = [], 0
        for text, span in row:
            placed.append((col, text))
            col += span
        heads = [c for c, t in placed if _DIST_HEAD.match(t)]
        if len(heads) >= 1 and (len(heads) > 1 or not starts or heads != starts[:1]):
            if heads and placed[0][0] == heads[0] or len(heads) > 1:
                flush()
                starts = heads
        if len(starts) < 2:
            continue

        def seg(c):
            return max(s for s in starts if s <= c) if c >= starts[0] else None

        cells: dict[int, list[str]] = {}
        for c, t in placed:
            if (s := seg(c)) is not None:
                cells.setdefault(s, []).append(t)
        for s, cs in cells.items():
            if not cs or not cs[0]:
                continue  # a row with no name in this table (a reader's repeated figures)
            first, rest = cs[0], cs[1:]
            if _DIST_HEAD.match(first):
                blocks.setdefault(s, []).append("| " + " | ".join([first, *rest]) + " |")
                continue
            parts = [x.strip() for x in first.split("\n") if x.strip()]
            for office in parts[:-1]:
                blocks.setdefault(s, []).append(f"| {office} |")
            if parts:
                line = [parts[-1], *rest]
                blocks.setdefault(s, []).append("| " + " | ".join(line) + " |" if rest else f"| {parts[-1]} |")
    flush()
    return "\n".join(out) if out else None


def mend_feed(
    rows: list[dict], root: Path | None = None, files: dict[str, str | None] | None = None
) -> tuple[list[dict], dict[str, int]]:
    """A canvass reading's candidates (``parse``'s rows with their ``file``) with every scanned page that two readers
    have read mended (``mend``), and every name's write-in mark taken off. Text-layer pages are left as they are."""
    from azlex_tools import frontmatter
    from azlex_tools.ocr import vlm

    root = root or vlm.VLM_ROOT
    stats = {"pages": 0, "settled": 0}
    by_file: dict[str, list[dict]] = {}
    base_urls: dict[str, str | None] = {}
    for r in rows:
        name, w = write_in_of(r["name"])
        by_file.setdefault(r["file"], []).append({**r, "name": name, "write_in": bool(r["write_in"] or w)})
    for file, url in (files or {}).items():  # a canvass the OCR read no candidates from, which a reader may have
        if file not in by_file and (root / Path(file).stem).is_dir():
            by_file[file] = []
            stats.setdefault("files_without_ocr", 0)
            stats["files_without_ocr"] += 1
            base_urls[file] = url
    out = []
    shares = _map_shares()
    for file, got in by_file.items():
        node = Path(file).stem
        year = (m := re.search(r"/canvass/(\d{4})/", file)) and int(m[1])
        if year and "special" in node.lower():
            # a special election fills a seat as it was last elected, on the map of that general (2012's CD8 special:
            # Cochise, Pima, Pinal and Santa Cruz on the 2002 map, not the 2012 map's Maricopa CD8)
            year -= 2 if year % 2 == 0 else 1

        def fit(race_text, cols, year=year):
            """Whether a district race's counties as read are all its map's (None: no map, or no district)."""
            mapped = shares(year, office_of(race_text or "")) if year else None
            return None if not mapped or not cols else all(c in mapped for c in cols)

        base = {k: got[0][k] for k in ("file", "url") if k in got[0]} if got else {"file": file, "url": base_urls.get(file)}
        pages = sorted({r["page"] for r in got} | {int(f.name[1:5]) for f in (root / node).glob("p[0-9][0-9][0-9][0-9].*.md")})
        # each page's Claude readings as letters, for a spelling the canvass prints on another page
        claude_text = {
            int(f.name[1:5]): re.sub(r"[^a-z]", "", frontmatter.read(f)[1].lower())
            for f in sorted((root / node).glob("p[0-9][0-9][0-9][0-9].claude-fresh*.md"))
        }
        race = None
        for p in pages:
            here = [r for r in got if r["page"] == p]
            got_readings = vlm.readings(node, p, root=root)
            # a recall's ballot is nonpartisan throughout: its candidates carry no party mark, under a heading or not
            recall = "recall" in node.lower()
            read: dict[str, list[dict]] = {}
            for (rd, part), (_, text) in got_readings.items():
                if part is None:
                    # a row a reader lost a cell of (2012's CD8 special general: DeepSeek-OCR-2's Barber row a "--"
                    # short): its digits, a witness beside the reading
                    short: list[dict] = []
                    read[rd] = reading_rows(text, recall, short=short)
                    if short:
                        read[f"{rd}-short-loose"] = short
            for rd in list(read):
                # district tables a reader set side by side in one HTML table (GLM-OCR, 1974-1990): cut apart
                raw = root / node / f"p{p:04d}.{rd}.md"
                if raw.is_file() and (cut := side_by_side(frontmatter.read(raw)[1])):
                    if len(rows := reading_rows(cut, recall)) > len(read[rd]):
                        read[f"{rd}-tables"] = rows  # beside the reading as it parses, which can hold rows this loses
            if not here:
                # a scan no OCR read: each reading's names and figures wherever its text sets them, as a witness of
                # digits only (DeepSeek's district tables run several candidates into one row)
                for (rd, part), (_, text) in got_readings.items():
                    if part is None and (loose := loose_rows(text)):
                        read[f"{rd}-loose"] = loose
                    # a half read alone: the small district tables wholly in it (1976's SD20, Alston's Total in the
                    # right half, the whole page's cell unread), and its names and figures as a witness
                    if part in ("L", "R") and (rows := reading_rows(text, recall, unmarked_write_ins=False)):
                        read[f"{rd}-half-{part}"] = rows
                    if part in ("L", "R") and (loose := loose_rows(text)):
                        read.setdefault(f"{rd}-halves-loose", []).extend(loose)
            for (rd, part), (_, text) in got_readings.items():  # a page read as halves: one reading of it
                if part == "L" and (rd, "R") in got_readings:
                    read[f"{rd}-halves"] = halves_rows(text, got_readings[(rd, "R")][1])
                # read as a top and a bottom half: each row whole (every column and the TOTAL), the top's rows then the
                # bottom's (2018's page 9: GLM-OCR's whole page lost HD21-22, its top half has them, as the fresh
                # reading does); a row the cut split agrees with no other reader and does not sum
                if part == "T" and (rd, "B") in got_readings:
                    short = []
                    read[f"{rd}-tb"] = reading_rows(text + "\n\n" + got_readings[(rd, "B")][1], recall, short=short)
                    if short:  # a row a cell short (2018's page 9: GLM-OCR's bottom half, Amish Shah's 39,363 twice)
                        read[f"{rd}-tb-short-loose"] = short
            # the race the next page goes on with: the page's last in print order (the OCR's rows, else a reader's), not
            # the mended rows' last, which ends with the rows the mend added (2012's page 5 ends on CD8, its mended
            # rows on CD2: Trent Franks atop page 6 was looked for under CD2)
            printed = next((r["race"] for r in reversed(here) if r.get("race")), None) or next(
                (r["race"] for rows in sorted(read.values(), key=len, reverse=True) for r in reversed(rows) if r.get("race")),
                None,
            )
            if read and all(r["read"] == "ocr" for r in here):
                elsewhere = lambda letters, p=p: any(letters in t for q, t in claude_text.items() if q != p)  # noqa: E731
                here, n = mend(here, read, p, race, fit=fit, printed=elsewhere)
                here = [{**base, **r} for r in here]
                stats["pages"] += 1
                stats["settled"] += n
            out.extend(here)
            race = printed or next((r["race"] for r in reversed(here) if r.get("race")), race)
    return out, stats


def _one_slip(a: int, b: int) -> bool:
    """Two figures one OCR slip apart: a digit misread, dropped or added (34,756 for 31,756; 4,704 for 4,794)."""
    x, y = sorted((str(a), str(b)), key=len)
    if len(x) == len(y):
        return sum(p != q for p, q in zip(x, y)) == 1
    return len(y) == len(x) + 1 and any(y[:i] + y[i + 1 :] == x for i in range(len(y)))


_LEGISLATIVE = ("State Senator", "State Representative")
# the statewide offices one candidate may run for unopposed, every county printing a figure (``mend``)
_ONE_ROW_OFFICES = ("Governor", "Secretary of State", "Attorney General", "State Treasurer", "State Auditor",
                    "Superintendent of Public Instruction", "State Mine Inspector", "U.S. Senator")  # fmt: skip


def _by_value(read: list[int], files: list[int]) -> tuple[int, int, int] | None:
    """The counties' figures found among a row's figures as read, each read figure used once, whatever county column
    the scan put it under (2018's LD2: Sizer's Santa Cruz 3,197 read under Yavapai): (exact, one slip off, the
    files' count) where at least half are exact, at least one, four in five exact or a slip off, and every figure read
    is one of them but a stray of ten or less (LD2's "6" under Maricopa). Else None."""
    pool, left = list(read), []
    for f in files:
        if f in pool:
            pool.remove(f)
        else:
            left.append(f)
    exact, slip = len(files) - len(left), 0
    for f in left:
        if (m := next((a for a in pool if _one_slip(a, f)), None)) is not None:
            pool.remove(m)
            slip += 1
    n = len(files)
    if exact and 2 * exact >= n and 5 * (exact + slip) >= 4 * n and all(a <= 10 for a in pool):
        return exact, slip, n
    return None


def misplaced(rows: list[dict], root: Path | None = None) -> tuple[list[dict], int]:
    """A checked scanned row under a district race the counties' own results files do not name it in, whose every
    county figure as read is theirs for one other district of its office, moved there: a reader's row that took the
    race from the page before (2018's Renne-Leon, LD14's, under LD8). An unchecked row of that district on the same
    page with the same TOTAL (the OCR's reading of the candidate, "Shelley") is the same candidate and gives way."""
    from azlex_tools.elections import county_detail

    root = root or county_detail.ROOT
    moves: dict[int, str] = {}
    # each election's county files parsed once (parsed for every row they took 54 of the mend's 59 minutes)
    files: dict[tuple, dict | None] = {}
    for i, r in enumerate(rows):
        year = (m := re.search(r"/canvass/(\d{4})/", r.get("file", ""))) and m[1]
        race = office_of(r.get("race") or "")
        if r.get("checks") or r.get("read") == "text" or r.get("write_in") or not year or race[1] is None:
            continue
        kind = election_of(r["file"], int(year)).split(" ", 1)[1]
        if (year, kind) not in files:
            whole = len(county_detail.counties(year, kind, root)) >= len(COUNTIES)
            files[(year, kind)] = county_detail.totals(year, kind, root) if whole else None
        totals = files[(year, kind)]
        if totals is None:
            continue
        keys = county_detail.surname_keys(r["name"])
        if not totals.get(race) or any(k in totals[race] for k in keys):
            continue
        there = [
            rc for rc, by in totals.items() if rc[0] == race[0] and rc != race for k in keys if by.get(k) == r.get("counties")
        ]
        if len(there) == 1:
            moves[i] = f"{there[0][0]} - District No. {there[0][1]}"
    if not moves:
        return rows, 0
    gone = set()
    for i, to in moves.items():
        r = rows[i]
        gone |= {
            j for j, o in enumerate(rows)
            if o.get("checks") and o.get("file") == r["file"] and o.get("page") == r.get("page")
            and o.get("votes") == r.get("votes") and office_of(o.get("race") or "") == office_of(to) and o.get("party") == r.get("party")
        }  # fmt: skip
    out = []
    for j, r in enumerate(rows):
        if j in gone:
            continue
        if j in moves:
            was = r["race"]
            r = {
                **r,
                "race": moves[j],
                "witness": f"the counties' own results put it in {moves[j]}, every figure as read theirs (was under {was})",
            }
        out.append(r)
    return out, len(moves)


def maricopa_districts(rows: list[dict], root: Path | None = None) -> tuple[list[dict], int]:
    """A scanned canvass's row under a district race Maricopa's own canvass does not name it in, moved to the one
    other district of its office (its party's, in a primary) where the county names it with the same Maricopa
    figure: a heading the scan lost ran its candidates into the race above (2012's senators under LD19, 2024's
    LD15 house race under LD1). Checked or not, the figures stay as they are; a row whose candidate that district
    already has from the same canvass stays where it is."""
    from azlex_tools.elections import maricopa_canvass
    from azlex_tools.elections.county_detail import surname_keys

    root = root or maricopa_canvass.ROOT
    cache: dict[str, dict] = {}
    have = {(r.get("file"), office_of(r.get("race") or ""), r.get("party"), k) for r in rows for k in surname_keys(r["name"])}
    n = 0
    out = []
    for r in rows:
        year = (m := re.search(r"/canvass/(\d{4})/", r.get("file", ""))) and m[1]
        election = year and election_of(r["file"], int(year))
        race = office_of(r.get("race") or "")
        fig = (r.get("counties") or {}).get("Maricopa")
        if (
            r.get("read") == "text"
            or r.get("write_in")
            or election not in maricopa_canvass.FILES
            or race[1] is None
            or fig is None
        ):
            out.append(r)
            continue
        if election not in cache:
            cache[election] = maricopa_canvass.totals(election, root)
        party = r.get("party") if election.endswith("Primary") else None
        keys = surname_keys(r["name"])
        # a district the county's canvass does not print (2024's LD1, outside it; a "District 45" misread) holds no
        # row with a Maricopa figure either
        if any(k in cache[election].get((party, *race), {}) for k in keys):
            out.append(r)
            continue
        there = {
            d for (p, office, d), by in cache[election].items()
            if p == party and office == race[0] and d != race[1] and any(by.get(k) == fig for k in keys)
        }  # fmt: skip
        if len(there) != 1 or any((r["file"], (race[0], d), r.get("party"), k) in have for d in there for k in keys):
            out.append(r)
            continue
        (d,) = there
        why = f"Maricopa's own canvass names it, with its Maricopa figure, in district {d}, not {race[1]}"
        out.append({**r, "race": f"{race[0]} - District No. {d}", "witness": "; ".join(filter(None, [r.get("witness"), why]))})
        n += 1
    return out, n


def with_district_map(rows: list[dict], path: Path | None = None) -> tuple[list[dict], int]:
    """A scanned canvass's district row, in an election under a redistricting map held (``districts``), with a figure
    under a county the district's map does not reach, and none under exactly one county the map gives it a share of at
    least 1% of its people, where the two are side by side in the canvass's columns: the figure was read under its
    neighbour's heading (2025's CD7 special primary: Santa Cruz's under Yavapai, which the page prints as "---"). The
    figure moves to the map's county; checked or not, the figures are unchanged. A county the map misses (a sliver
    holding no block group's centre: LD30's Yavapai) is never a reason, as no county of the map is then missing."""
    from azlex_tools.elections import districts

    path = path or districts.OUT
    if not path.is_file():
        return rows, 0
    by_map: dict[tuple, dict[str, int]] = {}
    # each kind's maps' years (2002's legislative map was used from 2004, its congressional from 2002)
    spans: dict[str | None, set[tuple[int, int]]] = {}
    for line in path.read_text().splitlines():
        d = json.loads(line)
        by_map[(d["first_year"], d["kind"], d["district"])] = d.get("counties") or {}
        spans.setdefault(d["kind"], set()).add((d["first_year"], d["last_year"]))
    n = 0
    out = []
    for r in rows:
        year = (m := re.search(r"/canvass/(\d{4})/", r.get("file", ""))) and int(m[1])
        race = office_of(r.get("race") or "")
        kinds: dict[str | None, str] = {"State Senator": "legislative", "State Representative": "legislative",
                                        "U.S. Representative in Congress": "congressional"}  # fmt: skip
        kind = kinds.get(race[0])
        span = next((a for a, b in sorted(spans.get(kind, ())) if year and a <= year <= b), None)
        mapped = by_map.get((span, kind, race[1])) if span and kind and race[1] else None
        read = {c: v for c, v in (r.get("counties") or {}).items() if v}
        if not mapped or r.get("read") == "text" or not read:
            out.append(r)
            continue
        people = sum(mapped.values()) or 1
        extra = [c for c in read if c not in mapped]
        missing = [c for c, p in mapped.items() if p >= people / 100 and c not in (r.get("counties") or {})]
        if (
            len(extra) == 1
            and len(missing) == 1
            and extra[0] in COUNTIES
            and missing[0] in COUNTIES
            and abs(COUNTIES.index(extra[0]) - COUNTIES.index(missing[0])) == 1
        ):
            counties = {(missing[0] if c == extra[0] else c): v for c, v in r["counties"].items()}
            why = f"the district's map reaches {missing[0]}, not {extra[0]}, the next column: the figure read under its neighbour"
            out.append({**r, "counties": counties, "witness": "; ".join(filter(None, [r.get("witness"), why]))})
            n += 1
        else:
            out.append(r)
    return out, n


def with_maricopa(rows: list[dict], root: Path | None = None) -> tuple[list[dict], int]:
    """``with_county_canvass`` for Maricopa County's own official canvasses (``maricopa_canvass``)."""
    from azlex_tools.elections import maricopa_canvass

    root = root or maricopa_canvass.ROOT
    return with_county_canvass(
        rows, "Maricopa", set(maricopa_canvass.FILES), lambda election: maricopa_canvass.totals(election, root), "maricopa"
    )


def with_county_canvasses(rows: list[dict], root: Path | None = None) -> tuple[list[dict], int]:
    """``with_county_canvass`` for each county canvass the Secretary of State posts that ``county_canvass`` reads."""
    from azlex_tools.elections import county_canvass

    root = root or county_canvass.ROOT
    n = 0
    for county in sorted({c for _, c in county_canvass.FILES}):
        elections = {e for e, c in county_canvass.FILES if c == county}
        rows, k = with_county_canvass(
            rows, county, elections, lambda election, c=county: county_canvass.totals(election, c, root), "county-canvass"
        )
        n += k
    return rows, n


def added_by_county(
    rows: list[dict], root: Path | None = None, sources: list[tuple[str, set[str], Callable[[str], dict], str]] | None = None
) -> tuple[list[dict], int]:
    """A candidate one vision reader alone has on a scanned page (``mend`` adds only what two readers give alike), in a
    district its map puts wholly in one county, added where that county's own official canvass gives the reader's
    figure for the race and surname: the reader's row sums (the county's figure is its TOTAL), the map says the
    county is the district's, and the county's canvass is the result (2012 general, LD26-LD29: DeepSeek-OCR-2 read
    the page's names away). ``sources``: (county, elections, totals_of, tag), Maricopa's and the counties' canvasses
    the Secretary of State posts by default."""
    from azlex_tools.elections.county_detail import surname_keys
    from azlex_tools.ocr import vlm

    if sources is None:
        from azlex_tools.elections import county_canvass, maricopa_canvass

        sources = [("Maricopa", set(maricopa_canvass.FILES), maricopa_canvass.totals, "maricopa")]
        for county in sorted({c for _, c in county_canvass.FILES}):
            sources.append((county, {e for e, c in county_canvass.FILES if c == county},
                            lambda e, c=county: county_canvass.totals(e, c), "county-canvass"))  # fmt: skip
    root = root or vlm.VLM_ROOT
    shares = _map_shares()
    import unicodedata

    def letters(n: str) -> str:  # "Terán" and "Teran" alike; a reader's TeX ("Farley$\cdot$") dropped
        n = unicodedata.normalize("NFKD", re.sub(r"\$[^$]*\$", "", n)).encode("ascii", "ignore").decode()
        return re.sub(r"[^a-z]", "", n.lower())

    cache: dict[tuple, dict] = {}
    by_file: dict[str, list[dict]] = {}
    for r in rows:
        by_file.setdefault(r["file"], []).append(r)
    added: list[dict] = []
    moved = 0
    for file, got in by_file.items():
        year = (m := re.search(r"/canvass/(\d{4})/", file)) and int(m[1])
        if not year or all(r.get("read") == "text" for r in got):
            continue
        election = election_of(file, year)
        node = Path(file).stem
        here = {(office_of(r.get("race") or ""), r.get("party"), letters(r["name"])) for r in got}
        surnames = {(office_of(r.get("race") or ""), r.get("party"), letters(_surname(r["name"]))) for r in got}
        base = {k: got[0][k] for k in ("file", "url") if k in got[0]}
        # the race a page goes on with where its first rows have no heading: the last of the page before (2012's
        # CD8: Trent Franks at the top of page 6, under page 5's heading)
        last_race: dict[int, str] = {}
        for r in got:
            if r.get("race") and r.get("page") is not None:
                last_race[r["page"]] = r["race"]
        for p in sorted({int(f.name[1:5]) for f in (root / node).glob("p[0-9][0-9][0-9][0-9].*.md")}):
            carried = last_race[max(q for q in last_race if q < p)] if any(q < p for q in last_race) else None
            readings = vlm.readings(node, p, root=root)
            for (rd, part), (_, text) in sorted(readings.items(), key=lambda kv: (kv[0][0], kv[0][1] or "")):
                if part is not None and part != "L":
                    continue
                if part == "L":
                    if (rd, "R") not in readings:
                        continue
                    cand, label = halves_rows(text, readings[(rd, "R")][1]), f"{rd}-halves"
                else:
                    cand, label = reading_rows(text), rd
                if _digits_only(label):
                    continue
                for g in cand:
                    race = office_of(g.get("race") or carried or "")
                    cols = _cols(g)
                    if not g["party"] or race[1] is None or len(cols) != 1 or _check(g["figures"]) is not None:
                        continue
                    (county,) = cols
                    mapped = shares(year, race)
                    if not mapped or [c for c, n in mapped.items() if c != county and n >= (sum(mapped.values()) or 1) / 100]:
                        continue
                    name = re.sub(r"\$[^$]*\$", "", g["name"]).strip()
                    if (
                        (race, g["party"], letters(name)) in here
                        or any((race, g["party"], s) in surnames for s in (letters(_surname(name)),))
                        or any(o == race and pa == g["party"] and letters(name).endswith(su) for o, pa, su in surnames if su)
                    ):
                        continue
                    for c, elections, totals_of, tag in sources:
                        if c != county or election not in elections:
                            continue
                        if (c, election) not in cache:
                            cache[(c, election)] = totals_of(election)
                        by = cache[(c, election)].get((g["party"] if election.endswith("Primary") else None, *race)) or {}
                        total = g["figures"].get("TOTAL")
                        fig = next((by[k] for k in surname_keys(name) if k in by), None)
                        if fig is None:
                            # the county's spelling of the surname ("IANUZZO" for Iannuzo), where its figure is the
                            # reader's to the vote
                            keys = surname_keys(name)
                            fig = next((v for k, v in by.items() if v == total and keys and
                                        SequenceMatcher(None, k, keys[0], autojunk=False).ratio() >= 0.75), None)  # fmt: skip
                        if fig is not None and fig == total:
                            why = f"a district wholly in {county} by its map: {county}'s own canvass gives the reader's figure"
                            # the OCR's own row under a name it misread ("Ruben Gailege"), in this race or, with the
                            # same TOTAL, under another district of the office ("Eric Meyer" under LD27 for LD28)
                            near = [(SequenceMatcher(None, letters(name), letters(r["name"]), autojunk=False).ratio(), i)
                                    for i, r in enumerate(got) if r.get("party") == g["party"]
                                    and office_of(r.get("race") or "")[0] == race[0]
                                    and (office_of(r.get("race") or "") == race or r.get("votes") == fig
                                         or {c: v for c, v in (r.get("counties") or {}).items() if v}
                                         == _figures(g)["counties"])]  # fmt: skip
                            score, i = max(near, default=(0.0, -1))
                            if score >= 0.75:
                                r = got[i]
                                if office_of(r.get("race") or "") != race or r.get("checks"):
                                    r.update({"race": g.get("race") or carried, "name": name, **_figures(g), "read": f"{label}+{tag}",
                                              "witness": why})  # fmt: skip
                                    moved += 1
                                break
                            row = {**base, "race": g.get("race") or carried, "party": g["party"], "name": name, "write_in": g["write_in"],
                                   "winner": g["winner"], "page": p, **_figures(g), "read": f"{label}+{tag}",
                                   "witness": why}  # fmt: skip
                            added.append(row)
                            here.add((race, g["party"], letters(name)))
                            surnames.add((race, g["party"], letters(_surname(name))))
                            break
    return rows + added, len(added) + moved


def moved_by_map(rows: list[dict], shares=None) -> tuple[list[dict], int]:
    """A district race's row whose counties as read its district's map does not hold, moved to the one district of
    the office whose map holds them all and that has room for it: in a general, no candidate of its party where the
    race (Congress, the Senate) shows two of the party, else no candidate at all; in a primary, none of its party.
    2012 general: Kirkpatrick's and Paton's CD1 rows under CD4; Linda Lopez's SD2 row under SD1."""
    shares = shares or _map_shares()
    one_seat = ("U.S. Representative in Congress", "State Senator")
    by_race: dict[tuple, list[int]] = {}
    for i, r in enumerate(rows):
        office, district = office_of(r.get("race") or "")
        if office in (*one_seat, "State Representative") and district and r.get("party"):
            by_race.setdefault((r["file"], office, district), []).append(i)
    labels = {"U.S. Representative in Congress": "U.S. REPRESENTATIVE IN CONGRESS", "State Senator": "STATE SENATOR",
              "State Representative": "STATE REPRESENTATIVE"}  # fmt: skip
    moved = 0
    for (file, office, district), idx in list(by_race.items()):
        year = (m := re.search(r"/canvass/(\d{4})/", file)) and int(m[1])
        kind = election_of(file, year).split(" ", 1)[1] if year else ""
        if kind not in ("General", "Primary"):
            continue
        for i in list(idx):
            r = rows[i]
            if r.get("write_in"):
                continue
            cols = {c for c, v in (r.get("counties") or {}).items() if v}
            here = shares(year, (office, district))
            if not cols or here is None or cols <= set(here):
                continue
            twice = office in one_seat and sum(rows[j]["party"] == r["party"] for j in by_race[(file, office, district)]) >= 2

            def room(d: int) -> bool:
                there = [rows[j] for j in by_race.get((file, office, d), [])]
                if kind == "Primary" or twice:
                    return not any(x["party"] == r["party"] for x in there)
                return not there

            fits = [d for d in range(1, 31) if d != district and (m := shares(year, (office, d))) and cols <= set(m) and room(d)]
            if len(fits) == 1:
                d = fits[0]
                rows[i] = {
                    **r,
                    "race": f"{labels[office]} - DISTRICT NO. {d}",
                    "witness": f"moved from district {district} by the map",
                }
                by_race[(file, office, district)].remove(i)
                by_race.setdefault((file, office, d), []).append(i)
                moved += 1
    return rows, moved


def added_from_county_files(rows: list[dict], root: Path | None = None) -> tuple[list[dict], int]:
    """A general's legislative candidate the scanned canvass's rows lack (a row no two readers gave: 2018's Alma
    Hernandez HD3, Victoria Steele SD9, Tony Rivero HD21), added from the counties' own results files where every
    county's file is held: the candidate's figures as the files give them (their sum the TOTAL), the name and party
    the same year's primary prints for that surname in the race. A surname the primary does not have is not added."""
    from azlex_tools.elections import county_detail

    root = root or county_detail.ROOT
    by_file: dict[str, list[dict]] = {}
    for r in rows:
        by_file.setdefault(r.get("file", ""), []).append(r)
    added: list[dict] = []
    for file, got in by_file.items():
        year = (m := re.search(r"/canvass/(\d{4})/", file)) and int(m[1])
        if not year or not election_of(file, year).endswith("General"):
            continue
        if len(county_detail.counties(year, "General", root)) < len(COUNTIES):
            continue
        totals = county_detail.totals(year, "General", root)
        primary = [r for f, rs in by_file.items() if (y := re.search(r"/canvass/(\d{4})/", f)) and int(y[1]) == year
                   and election_of(f, year).endswith("Primary") for r in rs]  # fmt: skip
        have = {}
        for r in got:
            have.setdefault(office_of(r.get("race") or ""), set()).update(county_detail.surname_keys(r["name"]))
        base = {k: got[0][k] for k in ("file", "url") if k in got[0]}
        for race, by in totals.items():
            if race[0] not in _LEGISLATIVE or race[1] is None:
                continue
            for key, counties in by.items():
                if key in have.get(race, set()):
                    continue
                p = [
                    r for r in primary if office_of(r.get("race") or "") == race and key in county_detail.surname_keys(r["name"])
                ]
                if len({r["party"] for r in p}) != 1:
                    continue
                total = sum(counties.values())
                # the candidate the canvass holds in another district of the office, with this figure: that row, misplaced,
                # not a second candidate (added again it would count twice)
                if any(
                    office_of(r.get("race") or "")[0] == race[0]
                    and office_of(r.get("race") or "") != race
                    and r.get("party") == p[0]["party"]
                    and r.get("votes") == total
                    and key in county_detail.surname_keys(r["name"])
                    for r in got
                ):
                    continue
                label = {"State Senator": "STATE SENATOR", "State Representative": "STATE REPRESENTATIVE"}[race[0]]
                added.append({**base, "race": f"{label} - DISTRICT NO. {race[1]}", "party": p[0]["party"],
                              "name": re.sub(r"\s*\*\s*$", "", p[0]["name"]), "write_in": False, "winner": False,
                              "page": None, "votes": total, "counties": dict(counties), "checks": None,
                              "read": "county-files", "witness": f"the counties' own {year} general results files"})  # fmt: skip
                have.setdefault(race, set()).add(key)
    return rows + added, len(added)


def placed_only(rows: list[dict]) -> tuple[list[dict], int]:
    """The 1974-1996 canvasses' rows (read by the vision models alone: no OCR row stands behind them) kept only where
    their race names an office and, for a district's office, its district: a heading the readers lost leaves a row
    under no race or the wrong one. A presidential preference canvass's rows are its one race's. Returns the rows
    and how many were dropped."""
    districted = ("State Senator", "State Representative", "U.S. Representative in Congress")
    keep = []
    for r in rows:
        if "/files__hist__" in r.get("file", "") and not re.search(r"ppe", r["file"], re.I) and r.get("read") != "results96":
            office, district = office_of(r.get("race") or "")
            # an office the canvasses' other years hold (not a judge's retention: "Retain", "Do Not Retain")
            known = any(office.startswith(k) for k in _CANONICAL.values())
            if not office or not known or (office in districted and district is None):
                continue
        keep.append(r)
    return keep, len(rows) - len(keep)


def named_by_primary(rows: list[dict]) -> tuple[list[dict], int]:
    """A general's name a text layer garbled, a word of it in small letters among capitals (2016's SD16, "scan PRIOR"),
    named as the same year's primary prints the party's candidate of that surname in that race ("SCOTT PRIOR"), where
    the primary has one. Returns the rows and how many were named."""
    norm = lambda n: re.sub(r"[^a-z]", "", unicodedata_fold(_surname(n)))  # noqa: E731
    primary: dict[tuple, set[str]] = {}
    for r in rows:
        year = (m := re.search(r"/canvass/(\d{4})/", r.get("file", ""))) and int(m[1])
        if year and election_of(r["file"], year).endswith("Primary"):
            primary.setdefault((year, office_of(r.get("race") or ""), r.get("party"), norm(r["name"])), set()).add(r["name"])
    n, out = 0, []
    for r in rows:
        year = (m := re.search(r"/canvass/(\d{4})/", r.get("file", ""))) and int(m[1])
        words = re.findall(r"[A-Za-z]+", r["name"])
        garbled = any(w.islower() for w in words) and any(w.isupper() and len(w) > 1 for w in words)
        if year and garbled and election_of(r["file"], year).endswith("General"):
            names = primary.get((year, office_of(r.get("race") or ""), r.get("party"), norm(r["name"])), set())
            if len(names) == 1:
                (name,) = names
                r = {**r, "name": name, "witness": f"named as the {year} primary prints the candidate ('{r['name']}' as read)"}
                n += 1
        out.append(r)
    return out, n


def moved_by_general(rows: list[dict]) -> tuple[list[dict], int]:
    """A primary's district row under the wrong district (a heading lost or misread: the 2012 primary's LD9 and LD10
    candidates under LD8; 2024's Gabaldon under LD24), moved to the district the same year's general gives the
    party's candidate of that surname, where the row's counties are all in that district's map and not all in the
    map of the district it is under. A candidate who lost the primary goes with the race's others: where most of
    the race's moved rows went to one district and its counties fit that district's map, it follows them."""
    shares = _map_shares()
    norm = lambda n: re.sub(r"[^a-z]", "", unicodedata_fold(_surname(n)))
    general: dict[tuple, int] = {}
    for r in rows:
        year = (m := re.search(r"/canvass/(\d{4})/", r.get("file", ""))) and int(m[1])
        if year and election_of(r["file"], year).endswith("General"):
            office, district = office_of(r.get("race") or "")
            if office in _LEGISLATIVE and district:
                general[(year, office, r.get("party"), norm(r["name"]))] = district

    def fits(r, year, office, district) -> bool | None:
        mapped = shares(year, (office, district))
        if not mapped:
            return None
        return all(c in mapped for c, v in (r.get("counties") or {}).items() if v)

    moved: dict[tuple, list] = {}
    n = 0
    out = []
    for r in rows:
        year = (m := re.search(r"/canvass/(\d{4})/", r.get("file", ""))) and int(m[1])
        office, district = office_of(r.get("race") or "")
        if year and office in _LEGISLATIVE and district and election_of(r["file"], year).endswith("Primary"):
            to = general.get((year, office, r.get("party"), norm(r["name"])))
            if to is None:  # the surname a letter misread ("Gabaldén" for Gabaldon): the one near it
                near = [d for (y, o, p, sn), d in general.items() if (y, o, p) == (year, office, r.get("party"))
                        and SequenceMatcher(None, sn, norm(r["name"]), autojunk=False).ratio() >= 0.85]  # fmt: skip
                to = near[0] if len(set(near)) == 1 else None
            if to and to != district and fits(r, year, office, to) and fits(r, year, office, district) is False:
                moved.setdefault((r["file"], r.get("race")), []).append(to)
                r = {**r, "race": _with_district(r["race"], to),
                     "witness": f"moved from district {district}: the {year} general's candidate of the party and surname, and the map"}  # fmt: skip
                n += 1
        out.append(r)
    # the race's others, where most of its moved rows went to one district and their counties fit it
    for i, r in enumerate(out):
        key = (r.get("file"), r.get("race"))
        if key not in moved or r.get("witness", "").startswith("moved from district"):
            continue
        to = max(set(moved[key]), key=moved[key].count)
        if moved[key].count(to) * 2 < len(moved[key]):
            continue
        year = int(cast(re.Match[str], re.search(r"/canvass/(\d{4})/", r["file"]))[1])
        office, district = office_of(r.get("race") or "")
        if fits(r, year, office, to) and fits(r, year, office, district) is False:
            out[i] = {**r, "race": _with_district(r["race"], to),
                      "witness": f"moved from district {district} with the race's others (the map)"}  # fmt: skip
            n += 1
    return out, n


def _with_district(race: str, district: int) -> str:
    """A race heading with its district number replaced, where ``office_of`` reads it."""
    m = re.search(r"((?:DISTRICT|DIST\.?)\s*(?:NO\s?[.,]{0,2}|#)?\s*)(\d{1,2})\b", race, re.I)
    return race[: m.start(2)] + str(district) + race[m.end(2) :] if m else f"{race} District No. {district}"


def unicodedata_fold(s: str) -> str:
    import unicodedata

    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()


_VISION = {"claude-fresh", "claude-fresh-sonnet", "claude-fable", "glm-ocr", "deepseek-ocr-2"}
_VISION_SUFFIX = re.compile(r"-(?:near|halves|free|tables|tb|total|digits)\b.*$")


def _total_agreed(read: str | None) -> bool:
    """Whether a row's figures rest on more than one OCR reading: the PDF's own text layer ("text"), or two distinct
    vision readers ("claude-fresh+deepseek-ocr-2-near"); not a reading with another source beside it ("ocr+maricopa",
    "glm-ocr+tesseract": one reader)."""
    if read == "text":
        return True
    readers = {_VISION_SUFFIX.sub("", part) for part in (read or "").split("+")}
    return len({x for x in readers if x in _VISION or x.startswith("vision-model")}) >= 2


def single_county_totals(rows: list[dict], shares=None) -> tuple[list[dict], int]:
    """A TOTAL the counties settle. A race whose district its map puts wholly in one county: the TOTAL is that county's
    figure. A row with no TOTAL read, where that county's figure is read and is the row's one county, takes it, and says
    so; a TOTAL read is never replaced by the county's figure, only said to differ (2018 general, HD24: Amish Shah's
    TOTAL read 3 and Maricopa 30,563, where the readers give 39,363 for both)."""
    shares = shares or _map_shares()
    n = 0
    out = []
    for r in rows:
        year = (m := re.search(r"/canvass/(\d{4})/", r.get("file") or "")) and int(m[1])
        counties = {c: v for c, v in (r.get("counties") or {}).items() if v is not None}
        mapped = shares(year, office_of(r.get("race") or "")) if year else None
        total, summed = r.get("votes"), sum(counties.values())
        if (
            total is not None
            and len(counties) > 1
            and len(str(total)) == len(str(summed)) + 1
            and any(str(total)[:i] + str(total)[i + 1 :] == str(summed) for i in range(len(str(total))))
        ):
            # a TOTAL read with one digit too many, the counties' sum once that digit is gone (2016 primary, HD1: Corin
            # Hammond's 135,213 for the counties' 13,213): the sum
            note = f"TOTAL read {total:,}, one digit more than the counties' sum {summed:,}: the sum"
            r = {**r, "votes": summed, "checks": "; ".join(filter(None, [r.get("checks"), note]))}
            n += 1
            out.append(r)
            continue
        if mapped and len(mapped) == 1 and len(counties) == 1 and set(counties) == set(mapped):
            ((county, figure),) = counties.items()
            if r.get("votes") != figure:
                if r.get("votes") is not None:
                    # a TOTAL read, though not the county's figure: one OCR reading of the county is no better than
                    # one of the TOTAL (2018 general, HD24: Maricopa read 30,563 where three readers give 39,363), so
                    # the TOTAL stands, unchecked, and the difference is said
                    how = "as two readers read it" if _total_agreed(r.get("read")) else "as read"
                    note = f"TOTAL {r.get('votes')}, {how}; {county}'s figure, the whole district, read {figure}"
                    r = {**r, "checks": "; ".join(filter(None, [r.get("checks"), note]))}
                else:
                    note = f"no TOTAL read; the district lies wholly in {county}, whose figure is the total"
                    r = {**r, "votes": figure, "checks": "; ".join(filter(None, [r.get("checks"), note]))}
                    n += 1
        out.append(r)
    return out, n


def _map_shares(path: Path | None = None):
    """(year, race) -> the counties of the district's map in force that year with their people, or None where no map
    is held (``districts``)."""
    from azlex_tools.elections import districts

    path = path or districts.OUT
    by_map: dict[tuple, dict[str, int]] = {}
    spans: dict[str | None, set[tuple[int, int]]] = {}
    if path.is_file():
        for line in path.read_text().splitlines():
            d = json.loads(line)
            by_map[(d["first_year"], d["kind"], d["district"])] = d.get("counties") or {}
            spans.setdefault(d["kind"], set()).add((d["first_year"], d["last_year"]))
    kinds: dict[str | None, str] = {"State Senator": "legislative", "State Representative": "legislative",
                                    "U.S. Representative in Congress": "congressional"}  # fmt: skip

    def shares(year: int | None, race: tuple) -> dict[str, int] | None:
        kind = kinds.get(race[0])
        span = next((a for a, b in sorted(spans.get(kind, ())) if year and a <= year <= b), None)
        return by_map.get((span, kind, race[1])) if span and kind and race[1] else None

    return shares


def with_county_canvass(rows: list[dict], county: str, elections: set[str], totals_of, tag: str) -> tuple[list[dict], int]:
    """A scanned canvass's unchecked candidates settled by one county's own official canvass (``totals_of(election)``:
    race -> surname -> the county's votes). In a district wholly inside the county (the counties its checked
    candidates print, either chamber's for a legislative district, are that county alone) the county's figure is the
    result, taken where the county's figure or the TOTAL as read is it or one digit off. In a race across counties the
    county's figure is put in its column, taken where the other counties as read and it sum to the TOTAL as read and
    the race is in the county (a checked candidate prints it, or it is statewide); or, where the county's figure was
    read under a county the race is not in (2024's LD19: Pima's under Navajo), it is moved to the county's column,
    taken where the counties so read are the race's and sum to the TOTAL as read. A checked row is never changed."""
    from azlex_tools.elections.county_detail import surname_keys

    cache: dict[str, dict] = {}
    shares = _map_shares()
    printed: dict[tuple[str, tuple], set[str]] = {}
    for r in rows:
        if not r.get("checks"):
            printed.setdefault((r.get("file", ""), office_of(r.get("race") or "")), set()).update(r.get("counties") or {})
    n = 0
    out = []
    for r in rows:
        year = (m := re.search(r"/canvass/(\d{4})/", r.get("file", ""))) and m[1]
        election = year and election_of(r["file"], int(year))
        if not r.get("checks") or r.get("read") == "text" or r.get("write_in") or election not in elections:
            out.append(r)
            continue
        if election not in cache:
            cache[election] = totals_of(election)
        race = office_of(r.get("race") or "")
        by = cache[election].get((r.get("party") if election.endswith("Primary") else None, *race)) or {}
        got = next((by[k] for k in surname_keys(r["name"]) if k in by), None)
        peers = printed.get((r["file"], race), set())
        if race[0] in _LEGISLATIVE and race[1] is not None and not peers:
            peers = set().union(*(printed.get((r["file"], (o, race[1])), set()) for o in _LEGISLATIVE))
        read, total = r.get("counties") or {}, r.get("votes")
        near = lambda a: a is not None and (a == got or _one_slip(a, cast(int, got)))
        if got is None:
            out.append(r)
            continue
        others = {c: v for c, v in read.items() if c != county}
        wrong = [c for c, v in read.items() if v == got and c != county and race[1] is not None and peers and c not in peers]
        # wholly in the county by what its candidates print, and by the district's map where one is held (2024's LD23:
        # its checked rows printed Maricopa alone, the map gives Yuma, Pima and Pinal too)
        mapped = shares(int(year), race) if year else None
        alone = mapped is None or not [c for c, p in mapped.items() if c != county and p >= (sum(mapped.values()) or 1) / 100]
        if race[1] is not None and peers == {county} and alone and (near(read.get(county)) or near(total)):
            new, why = {county: got}, f"a district wholly in {county}: the county's own canvass gives its result"
        elif (
            (race[1] is None or county in peers)
            and total is not None
            and others
            and (race[1] is None or set(others) <= peers)
            and sum(others.values()) + got == total
        ):
            new, why = {**others, county: got}, f"{county}'s own canvass gives its column, the TOTAL as read the sum"
        elif (
            len(wrong) == 1
            and county in peers
            and county not in read
            and set(moved := {(county if c == wrong[0] else c): v for c, v in read.items()}) <= peers
            and (sum(moved.values()) == total if total is not None else set(moved) == peers)
        ):
            new = moved
            why = f"{county}'s own canvass gives the figure read under {wrong[0]}, a county the race is not in"
        else:
            out.append(r)
            continue
        out.append({**r, "votes": sum(new.values()), "counties": new, "checks": None, "read": f"{r['read']}+{tag}",
                    "witness": f"{why} (was: {r['checks']})"})  # fmt: skip
        n += 1
    return out, n


def with_county_detail(rows: list[dict], root: Path | None = None) -> tuple[list[dict], int]:
    """A scanned canvass's unchecked candidates settled by the counties' own results files (``county_detail``): a
    row whose TOTAL as read is the counties' sum, or whose every figure as read is the county's own (no TOTAL read),
    takes the counties' figures; so does one whose figures as read are theirs or one digit off, at least half of them
    exact, and none in a county the files do not give it. Only where the files cover the race: every county's file is there, a statewide
    race is in all fifteen, and (with no TOTAL read) a district race is in every county its checked candidates print
    (a race with no checked candidate is left). A row the files name in no other race, or name twice under one surname, is left as read; one they name in
    just one other district of its office is moved to that district (a heading the scan lost), and settled there only
    if its TOTAL as read is their sum. A checked row is never changed."""
    from azlex_tools.elections import county_detail

    root = root or county_detail.ROOT
    cache: dict[tuple[str, str], tuple[dict, set[str]]] = {}
    printed: dict[tuple[str, tuple], set[str]] = {}  # a canvass's race -> the counties its checked rows print
    for r in rows:
        if not r.get("checks"):
            printed.setdefault((r.get("file", ""), office_of(r.get("race") or "")), set()).update(r.get("counties") or {})
    n = 0
    out = []
    for r in rows:
        year = (m := re.search(r"/canvass/(\d{4})/", r.get("file", ""))) and m[1]
        if not r.get("checks") or r.get("read") == "text" or r.get("write_in") or not year:
            out.append(r)
            continue
        kind = election_of(r["file"], int(year)).split(" ", 1)[1]
        if (year, kind) not in cache:
            cache[(year, kind)] = (county_detail.totals(year, kind, root), county_detail.counties(year, kind, root))
        totals, have = cache[(year, kind)]
        race = office_of(r.get("race") or "")
        cands = totals.get(race) or {}
        covers = {c for by in cands.values() for c in by}  # every county the race is in, as the files have it
        read = r.get("counties") or {}
        peers = printed.get((r["file"], race), set())
        if race[0] in _LEGISLATIVE and race[1] is not None and not peers:
            # a legislative district's senate and house seats are elected in the same counties
            peers = set().union(*(printed.get((r["file"], (o, race[1])), set()) for o in _LEGISLATIVE))
        # a TOTAL as read guards itself (a county the files lack leaves their sum short of it); figures alone do not
        whole = (
            covers == set(COUNTIES) if race[1] is None else r.get("votes") is not None or (peers and covers >= peers | set(read))
        )
        # figures matched by value, not by the county column they are read under, need the race's counties from
        # elsewhere: all fifteen for a statewide race, else those its checked candidates print
        by_value = covers == set(COUNTIES) if race[1] is None else bool(peers) and covers >= peers
        if len(have) < len(COUNTIES) or not (whole or by_value):
            out.append(r)
            continue
        det = next((cands[k] for k in county_detail.surname_keys(r["name"]) if k in cands), None)
        moved = None
        if not det and race[1] is not None and whole:
            # a district's heading lost in the scan runs its candidates into the race above: a surname the files
            # have in no candidate of this district and in one other district of the office is that district's
            keys = county_detail.surname_keys(r["name"])
            there = {rc: by[k] for rc, by in totals.items() if rc[0] == race[0] and rc != race for k in keys if k in by}
            if len(there) == 1:
                ((moved, det),) = there.items()
                r = {**r, "race": f"{moved[0]} - District No. {moved[1]}"}
                if r.get("votes") != sum(det.values()):  # in its district, its figures as read
                    out.append({**r, "checks": f"{r['checks']}; district {moved[1]} by the counties' own results"})
                    continue
        if not det:
            out.append(r)
            continue
        own = {c: v for c, v in det.items() if v or c in read}
        total = sum(own.values())
        if moved:
            why = f"the counties' own results put it in district {moved[1]}, its TOTAL as read their sum (was: {r['checks']})"
        elif whole and r.get("votes") == total:
            why = f"TOTAL as read is the counties' own results' sum; county figures from them (was: {r['checks']})"
        elif whole and r.get("votes") is None and read and read == own:
            why = f"every county figure as read is the county's own result (was: {r['checks']})"
        elif (
            whole
            and (race[1] is None or (peers and covers >= peers | set(read)))
            and read
            and set(read) <= set(own)
            and (figs := [(read[c], own[c]) for c in read] + ([(r["votes"], total)] if r.get("votes") is not None else []))
            and all(a == b or _one_slip(a, b) for a, b in figs)
            and 2 * sum(a == b for a, b in figs) >= len(figs)
        ):
            why = (
                f"{sum(a == b for a, b in figs)} of {len(figs)} figures as read are the counties' own results, the rest "
                f"one digit off; figures from them (was: {r['checks']})"
            )
        elif by_value and read and (got := _by_value(list(read.values()), [v for v in own.values() if v])):
            exact, slip, of = got
            why = (
                f"{exact} of the counties' {of} own results are among the figures as read, under whatever column"
                + (f", {slip} more one digit off" if slip else "")
                + f"; figures from them (was: {r['checks']})"
            )
        else:
            out.append(r)
            continue
        out.append({**r, "votes": total, "counties": own, "checks": None, "read": f"{r['read']}+county-files", "witness": why})
        n += 1
    return out, n


def _party_apart(a: str | None, b: str | None) -> bool:
    """Two rows' party marks that name two parties: both known codes (a one-letter slip mended), and not alike. A mark
    no party has ("BEN" for DEM, 2012) or none is no evidence against."""
    pa, pb = _party(a), _party(b)
    return bool(pa and pb and pa in _PARTIES and pb in _PARTIES and pa != pb)


def _rank(r: dict) -> tuple:
    """A row's standing against its twin: checked, then a known party code, then two readers' table reading over a
    witness's loose text or the OCR alone."""
    read = r.get("read") or ""
    return (r.get("checks") is None, _party(r.get("party")) in _PARTIES, read != "ocr", "-loose" not in read)


def deduped(rows: list[dict]) -> tuple[list[dict], int]:
    """One row a candidate: two rows of a canvass's race are one candidate where their names are alike letter for
    letter (2012 general: Paul Newman read twice, the OCR's under a misread "BEN" and unchecked), or where their
    figures are the same to the vote (TOTAL 10 or more and every county alike) and their names near (1988 SD11:
    "Jaime P. Gutierrez" and the loose reading's "Jaime P. Baliorrez", 24,930); their parties must not name two
    parties. The row checked, of a known party and read by two readers is kept, taking the other's party where it has
    none. Returns the rows and how many were dropped."""
    letters = lambda r: re.sub(r"[^a-z]", "", (r.get("name") or "").lower())  # noqa: E731
    groups: dict[tuple, list[int]] = {}
    for i, r in enumerate(rows):
        groups.setdefault((r.get("file"), office_of(r.get("race") or "")), []).append(i)
    drop: set[int] = set()
    for idx in groups.values():
        for x, i in enumerate(idx):
            for j in idx[x + 1 :]:
                if i in drop or j in drop:
                    continue
                a, b = rows[i], rows[j]
                if _party_apart(a.get("party"), b.get("party")) or not letters(a) or not letters(b):
                    continue
                same = letters(a) == letters(b)
                twins = (
                    a.get("votes") is not None
                    and a["votes"] >= 10
                    and a.get("votes") == b.get("votes")
                    and bool(a.get("counties"))
                    and {c: v for c, v in a["counties"].items() if v} == {c: v for c, v in (b.get("counties") or {}).items() if v}
                    and (
                        _surname(a["name"]) == _surname(b["name"])
                        or SequenceMatcher(None, letters(a), letters(b), autojunk=False).ratio() >= 0.6
                    )
                )
                if not (same or twins):
                    continue
                keep, lose = (i, j) if _rank(a) >= _rank(b) else (j, i)
                k, o = rows[keep], rows[lose]
                party = k.get("party") if _party(k.get("party")) in _PARTIES else (o.get("party") or k.get("party"))
                rows[keep] = {**k, "party": _party(party)}
                drop.add(lose)
    return [r for i, r in enumerate(rows) if i not in drop], len(drop)


OUT_NAME = "election-results.md"
JOINT_TICKET = "Governor and Lieutenant Governor"  # the office a ticket runs for (2026 on)
FIELDS = ["election", "office", "district", "party", "candidate", "write_in", "winner", "votes", "counties", "checked",
          "checks", "page", "read", "source_url"]  # fmt: skip
_KINDS = (
    (r"recount", "Recount"), (r"recall", "Recall"), (r"ppe|presidential", "Presidential Preference"),
    (r"special.*primary|se-primary", "Special Primary"), (r"special|sge", "Special"), (r"primary|_pe\b|pe\.pdf|0910|0822", "Primary"),
    (r"general|ge\b|_ge|1203|dec05", "General"),
)  # fmt: skip


def election_of(path: str, year: int) -> str:
    """ "2024 Primary", "2010 Special" from a canvass's path (``2018_0910_signed_statewide_canvass.pdf``, September:
    the primary's)."""
    low = path.lower()
    kind = next((k for pat, k in _KINDS if re.search(pat, low)), "General")
    return f"{year} {kind}"


_KNOWN_OFFICE = re.compile(
    r"(?i)\b(?:State Representative|State Senat(?:or|e)|U\.S\. Senator|(?:U\.S\. )?Representative in Congress|"
    r"Corporation Commission(?:er)?|Governor|Attorney General|Superintendent of Public Instruction|Secretary of State|"
    r"State Treasurer|State Mine Inspector|President of the United States|Presidential Electors)\b"
)
_CANONICAL = {
    k.lower(): k
    for k in (
        "State Representative", "State Senator", "U.S. Senator", "U.S. Representative in Congress",
        "Corporation Commissioner", "Governor", "Attorney General", "Superintendent of Public Instruction",
        "Secretary of State", "State Treasurer", "State Mine Inspector", "President of the United States",
        "Presidential Electors",
    )
}  # fmt: skip
# what may follow an office's name in a heading: the term of a seat filled for part of one ("U.S. Senator (Term
# Expires Jan. 2023)"); anything else after it is OCR noise or a candidate's line run in
_QUALIFIER = re.compile(r"(?i)^\s*\((?:term|short|unexpired|full)[^)]*\)\s*$")


def office_of(race: str) -> tuple[str, int | None]:
    """ "STATE SENATOR - DISTRICT NO. 5" as ("State Senator", 5); "U.S. Senator" as ("U.S. Senator", None)."""
    r = re.sub(r"\s+", " ", (race or "").replace("，", ", ")).strip(" -")  # a reader's full-width comma
    r = re.sub(r"(?i)\bU\s?\.?\s?S\s?[.,]\s?", "U.S. ", r)  # "U.S, ", "U.s, ", "U. S."
    # the 1974-1994 canvasses' own names for an office, and a typed slip ("STATE MINE INSECTOR")
    r = re.sub(r"(?i)\bUnited States Senator\b", "U.S. Senator", r)
    r = re.sub(r"(?i)\bRer?present(?:ive|ative)\b", "Representative", r)
    # the 1974-1980 canvasses' House heading, without "in Congress": "U. S. REPRESENTATIVE, DIST. NO. 1", "UNITED
    # STATES REPRESENTATIVE, DISTRICT 2"
    r = re.sub(r"(?i)^United States Representative\b", "U.S. Representative", r)
    r = re.sub(r"(?i)^U\.S\. Representative\b(?!\s+in\s+Congress)\s*,?", "U.S. Representative in Congress", r)
    r = re.sub(r"(?i)^(?:State\s+)?Treasurer$", "State Treasurer", r)
    r = re.sub(r"(?i)\bMine Ins[ep]{1,2}c?tor\b", "Mine Inspector", r)  # "INSECTOR", "INSEPTOR"
    r = re.sub(r"(?i)^Mine Inspector$", "State Mine Inspector", r)  # 1982: "MINE INSPECTOR", no "State"
    r = re.sub(
        r"(?i)^(?:Superintendent\s+)?Of Public Instruction$", "Superintendent of Public Instruction", r
    )  # its first line lost
    # a seat's term alone (its "CORPORATION COMMISSIONER" line lost, 1978): only the Commission's seats print one
    r = re.sub(r"(?i)^(Term (?:Expiring|Ending) First Monday in January,? \d{4})$", r"Corporation Commissioner, \1", r)
    m = re.search(r"\s*-?\s*(?:DISTRICT|DIST\.?)\s*(?:NO\s?[.,]{0,2}|#)?\s*(\d{1,2})\b", r, re.I)
    district = int(m[1]) if m else None
    office = (r[: m.start()] + r[m.end() :]).strip(" -") if m else r
    if office.isupper():
        # each word capitalized, a bracketed one too ("(THREE SEATS)": "(Three Seats)")
        office = " ".join(re.sub(r"^(\W*)(\w+)", lambda m: m[1] + m[2].capitalize(), w) if w[:1] == "(" else w.capitalize()
                          for w in office.split())  # fmt: skip
        office = re.sub(r"\bU\.s\.", "U.S.", office)
        office = re.sub(r"\b(Of|In|The|And|For)\b", lambda m: m[1].lower(), office)
    # a known office after OCR noise or a candidate's line run into the heading ("(LBT) U.S. Representative in
    # Congress", "50,0147 State Representative"): the office
    if k := _KNOWN_OFFICE.search(office):
        name = _CANONICAL.get(
            re.sub(r"(?i)^corporation commission$", "corporation commissioner",
                   re.sub(r"(?i)^state senate$", "state senator", k[0])).lower()
        )  # fmt: skip
        name = name or "U.S. Representative in Congress"  # "Representative in Congress" alone
        rest = office[k.end() :]
        rest = re.sub(r"(?i)^\s*-?\s*(?:DISTRICT|DIST\.?)\s*(?:NO\s?[.,]?|#)?\s*$", "", rest)  # its number lost
        # a seat's term after a dash ("- Term Expiring January 1, 2007"): kept, in brackets, so a short term's race is
        # apart from the full term's
        rest = re.sub(
            r"(?i)^\s*[-,]?\s*(term\b[^()]*?)\s*(?:\(([^)]*)\))?\s*$", lambda m: f" ({m[1]}{'; ' + m[2] if m[2] else ''})", rest
        )
        if rest.isupper():  # "(TERM EXPIRING FIRST MONDAY IN JANUARY, 1985)" as the others print it
            rest = re.sub(r"\b(Of|In|The|And|For)\b", lambda m: m[1].lower(), rest.title())
        office = name + rest if _QUALIFIER.match(rest) else name
    return office, district


def session_for(election_year: int) -> tuple[int, str]:
    """The session an election chose: the regular session of the year after (2024's primary and general: 2025's)."""
    from azlex_tools.session_laws import tosa

    y = election_year + 1 if election_year % 2 == 0 else election_year
    return y, tosa.regular_slug(y)


def render(slug: str, year: int, rows: list[dict]) -> str:
    from azlex_tools import frontmatter

    elections = sorted({r["election"] for r in rows})
    fm = {
        "kind": "election-results",
        "session": slug,
        "year": year,
        "version": 1,
        "elections": elections,
        "candidates": len(rows),
        "checked": sum(bool(r["checked"]) for r in rows),
    }
    lines = [
        frontmatter.dump(fm),
        "Every race's votes, candidate by candidate, from the Secretary of State's official statewide canvasses of the "
        "elections before this session (`azlex_tools.elections.canvass_results`). `checked` is yes where the candidate's county "
        "figures sum to the TOTAL; where they do not, the figures are as read (often a scan's OCR) and `checks` says "
        "how they disagree. `read` is the page's text layer or Tesseract's reading of a scan.",
        "",
        "| " + " | ".join(FIELDS) + " |",
        "|" + "|".join("---" for _ in FIELDS) + "|",
    ]
    for r in rows:
        cells = []
        for f in FIELDS:
            v = r.get(f)
            if f == "counties":
                v = "; ".join(f"{c} {n}" for c, n in (v or {}).items())
            elif isinstance(v, bool):
                v = "yes" if v else ""
            cells.append("" if v is None else str(v).replace("|", "/"))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def load_session(path: Path) -> tuple[dict, list[dict]]:
    from azlex_tools import frontmatter

    fm, body = frontmatter.read(path)
    rows = []
    for line in body.splitlines():
        if not line.startswith("| ") or line.startswith("| election |"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split(" | ")]
        if len(cells) != len(FIELDS):
            continue
        r: dict[str, Any] = dict(zip(FIELDS, cells))
        r["district"] = int(r["district"]) if r["district"] else None
        r["votes"] = int(r["votes"]) if r["votes"] else None
        r["page"] = int(r["page"]) if r["page"] else None
        for f in ("write_in", "winner", "checked"):
            r[f] = r[f] == "yes"
        r["counties"] = {m[1]: int(m[2]) for part in r["counties"].split("; ") if (m := re.match(r"(.+) (\d+)$", part.strip()))}
        rows.append(r)
    return fm, rows


def clean_name(name: str, read: str | None) -> str:
    """A candidate's name without the reading's debris: a text layer's letter-spaced name rejoined ("Jon Ky l",
    "Gail Grif f in": the 2000 primary's kerning), a scan's stray letters after it dropped ("Debbie Lesko oe")."""
    # the footnote marks the 1984-1994 scans print before a name ("* Ruth Nebbia **", "(LML)*** John Parsons"); the
    # page itself, linked from the row, still shows them
    name = re.sub(r"^[*\s]+", "", name)
    # a nickname set between asterisks for quotes ("Alexander *Big Al* Schneider", 1996), a mark after a name
    # ("Mcfadden*", "Geoffrey Weber * (Withdrew)", "Chester Crandell ** (Deceased)"), and a comma read for an
    # initial's stop ("Cary D, Dolego", "Jack C, Jackson, Jr.")
    name = re.sub(r"\*([A-Za-z][A-Za-z .'-]*[A-Za-z.])\*", r'"\1"', name)
    if read and "results96" in read:
        # the 1996 results pages' footnote: "* Withdrew from race after ballots were printed" ("McFADDEN*")
        name = re.sub(r"\s*\*+\s*$", " (Withdrew)", name)
    name = re.sub(r"\s*\*+(?=\s|$)", "", name)
    name = re.sub(r"(?<=\w )([A-Z]),(?= [A-Z])", r"\1.", name)
    words = name.split()
    if read == "text":
        out: list[str] = []
        particles = {"de", "la", "del", "da", "di", "du", "van", "von", "le", "y", "dos", "das"}
        for w in words:
            if (
                out
                and re.fullmatch(r"[a-z]{1,4}", w)
                and w not in particles
                and out[-1].lower() not in particles
                and re.search(r"[a-z]$", out[-1])
            ):
                out[-1] += w
            else:
                out.append(w)
        while len(out) > 2 and re.fullmatch(r"[\d*.,'`•·]+", out[-1]):
            out.pop()
        return " ".join(out)
    while len(words) > 2 and re.fullmatch(r"[a-z]{1,2}", words[-1]):
        words.pop()
    # a stray figure or mark after the name ("John Fillmore 2", "TONY RIVERO * .")
    while len(words) > 2 and re.fullmatch(r"[\d*.,'`•·]+", words[-1]):
        words.pop()
    return " ".join(words)


def write_sessions(results: Path, root: Path) -> dict[str, int]:
    """The reading of every canvass (a JSON line a candidate, from ``main``) written beside the sessions, each row
    citing its canvass (the URL ``canvass.jsonl`` beside the results records for the file, with its page)."""
    log = results.with_name("canvass.jsonl")
    urls = {(x := json.loads(line))["file"]: x.get("url") for line in log.open() if line.strip()} if log.exists() else {}
    by: dict[int, list[dict]] = {}
    for line in results.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        year = int(m[0]) if (m := re.search(r"(?:19|20)\d\d", Path(r["file"]).name)) else None
        if year is None:
            continue
        # a column heading a reader took for a candidate ("Candidate No", 2024 primary, Corporation Commissioner: 0
        # votes in every county)
        if re.fullmatch(r"candidates?(?:\s+(?:no\.?|name|names))?", r["name"].strip(), re.I) and not r.get("votes"):
            continue
        office, district = office_of(r["race"])
        election = election_of(r["file"], year)
        if not office and election.endswith("Presidential Preference"):  # a page that goes on with the last race
            office = "President of the United States"
        if office == "President of the United States" and district is not None:
            # the vote by congressional district the 1996 preference canvass prints after the state's (page 3): a
            # district's share of the one statewide race, not a race of its own; not held
            continue
        name = clean_name(r["name"], r.get("read"))
        if office == "Governor" and re.search(r"(?i)lieutenant\s+governor", r["race"] or ""):
            # one ticket, one vote (2026 on): the office as the unofficial count names it, and the ticket's two names
            # parted by the slash the scan's reading can lose ("Andy Biggs (REP) Sine Kerr (REP)")
            office = JOINT_TICKET
            name = re.sub(r"(\([A-Z]{2,4}\))\s+(?=[A-Z])", r"\1 / ", name)
        row = {
            "election": election,
            "office": office,
            "district": district,
            "party": r["party"],
            "candidate": name,
            "write_in": r["write_in"],
            "winner": r["winner"],
            "votes": r["votes"],
            "counties": r["counties"],
            "checked": r["checks"] is None,
            "checks": r["checks"],
            "page": r["page"],
            "read": r.get("read"),
            "source_url": (u := r.get("url") or urls.get(r["file"])) and (f"{u}#page={r['page']}" if r.get("page") else u),
        }
        by.setdefault(year, []).append(row)
    from azlex_tools.session_laws import tosa

    counts: dict[str, int] = {}
    files: dict[tuple[int, str], list[dict]] = {}
    for ey, rows in sorted(by.items()):
        # the session the election chose; one not begun yet (the 2026 primary's 2027 session) has no folder, so the
        # election's own year's session holds it until then
        for y, slug in (session_for(ey), (ey, tosa.regular_slug(ey))):
            if (root / str(y) / slug).is_dir():
                files.setdefault((y, slug), []).extend(rows)
                break
        else:
            print(f"election results of {ey}: no session folder to write {len(rows)} candidates beside", file=sys.stderr)
            counts[f"skipped {ey}"] = len(rows)
    for (y, slug), rows in sorted(files.items()):
        (root / str(y) / slug / OUT_NAME).write_text(render(slug, y, rows), encoding="utf-8")
        counts[slug] = len(rows)
    # the copy written beside the election's own year's session before the session it chose had a folder (the 2026
    # canvass beside the 57th Legislature's 2nd regular session): stale once the chosen session holds it
    for ey in by:
        y, slug = ey, tosa.regular_slug(ey)
        stale = root / str(y) / slug / OUT_NAME
        if (y, slug) not in files and (y, slug) != session_for(ey) and stale.is_file():
            stale.unlink()
            counts[f"removed {y}/{slug}"] = 1
    return counts


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("pdf", type=Path, nargs="*")
    ap.add_argument("--write", type=Path, metavar="RESULTS", help="a reading's JSON lines, written beside the sessions")
    ap.add_argument("--mend", type=Path, metavar="RESULTS", help="mend a reading's JSON lines from the vision readings")
    ap.add_argument("--out", type=Path, help="where --mend writes (default RESULTS_mended.jsonl)")
    ap.add_argument("--root", type=Path, default=Path("ars"))
    args = ap.parse_args(argv)
    if args.mend:
        # the reading stays as read; the mended copy is written beside it, so a later reader can be added to it
        rows = [json.loads(line) for line in args.mend.open()]
        log = args.mend.with_name("canvass.jsonl")  # every canvass fetched, with its URL
        files = {(r := json.loads(x))["file"]: r.get("url") for x in log.open() if x.strip()} if log.exists() else None
        rows, stats = mend_feed(rows, files=files)
        rows, stats["moved"] = misplaced(rows)
        rows, stats["county_files"] = with_county_detail(rows)
        rows, stats["map_columns"] = with_district_map(rows)
        rows, stats["maricopa_moved"] = maricopa_districts(rows)
        rows, stats["maricopa"] = with_maricopa(rows)
        rows, stats["county_canvass"] = with_county_canvasses(rows)
        rows, stats["county_added"] = added_by_county(rows)
        rows, stats["moved_by_general"] = moved_by_general(rows)
        rows, stats["named_by_primary"] = named_by_primary(rows)
        rows, stats["moved_by_map"] = moved_by_map(rows)
        from azlex_tools.elections import sos_results96

        rows, stats["results96"] = sos_results96.with_results96(rows)
        rows, stats["single_county"] = single_county_totals(rows)
        rows, stats["unplaced"] = placed_only(rows)
        rows, stats["general_from_county_files"] = added_from_county_files(rows)
        rows, stats["deduped"] = deduped(rows)
        out = args.out or args.mend.with_name(args.mend.stem + "_mended.jsonl")
        with out.open("w") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(
            f"{out}: {len(rows)} candidates; {stats['pages']} pages re-read, {stats['settled']} candidates settled, "
            f"{stats['county_files']} by the counties' own files, {stats['moved']} moved to their district by them, {stats['maricopa']} by Maricopa's canvass, {stats['maricopa_moved']} moved to their district by it, {stats['county_canvass']} by other counties' canvasses, {stats['map_columns']} columns relabelled by the district map, {stats['county_added']} one reader's added by a county's canvass, {stats['moved_by_general']} moved to their district by the general, {stats['moved_by_map']} by the map, {stats['results96']} 1996 rows by the results pages, {stats['unplaced']} historic rows with no race dropped, {stats['general_from_county_files']} general candidates from the counties' files, {stats['deduped']} rows of a candidate read twice dropped"
        )
        return 0
    if args.write:
        for slug, n in write_sessions(args.write, args.root).items():
            print(f"{slug}: {n}")
        return 0
    for pdf in args.pdf:
        for r in parse(pdf):
            print(json.dumps({"file": str(pdf), **r}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
