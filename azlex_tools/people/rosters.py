"""The members of each Legislature, from the rosters printed at the front of the Session Laws.

Most volumes list the Senate and the House of Representatives on a few pages before the
authentication certificate, in one of three forms:

- 1923–1954, Senate: ``Cochise—Ralph C. Cowan (D) ........ McNeal`` (county, name, party, home);
- 1923–2012: ``McCune, Debbie (D) ....... Phoenix ....... 20`` (name, party, home, district from 1967);
- 2013 on, a table: ``1  Maricopa, Yavapai  Karen Fann  R  Prescott`` (district, counties, name,
  party, home), a member's counties running on over the lines below.

The page OCR loses rows of these lists to the leaders and the table rules, so the roster pages
are read again here with Tesseract's single-block layout (``--psm 6``) and the best model, which
keeps each printed line whole, and parsed line by line. A line naming the chamber ("MEMBERS OF THE
SENATE", "Representatives  Home City  District") switches the chamber for the lines after it.
The result is written per session as ``members.md`` (``write_session``).

    uv run python -m azlex_tools.people.rosters [--root ars] [--year 2017 ...] [--workers 8]
"""

from __future__ import annotations

import argparse
import collections
import csv
import difflib
import io
import json
import re
import subprocess
import sys
import tempfile
import unicodedata
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import cast

from azlex.sessions import SEATS
from azlex_tools import frontmatter
from azlex_tools.ocr import vlm

VERSION = 4
DISTRICTS_FROM = 1967  # the first rosters by legislative district (the 28th Legislature); before them, counties
MAX_PAGES = 12  # 2013 on: two House pages, a Senate page each side of them
DPI = 300
FRONT = 60  # the rosters stand within the first pages of a volume
OCR_ROOT = Path("data/azmemory/ocr")
PDF_ROOT = Path("data/azmemory/pdf")
TESSDATA = Path("data/tessdata")
OUT_NAME = "members.md"

COUNTIES = (
    "Apache",
    "Cochise",
    "Coconino",
    "Gila",
    "Graham",
    "Greenlee",
    "La Paz",
    "Maricopa",
    "Mohave",
    "Navajo",
    "Pima",
    "Pinal",
    "Santa Cruz",
    "Yavapai",
    "Yuma",
)
_COUNTY = "|".join(c.replace(" ", r"\s+") for c in COUNTIES)
HEADING = re.compile(
    r"^\W*(?:MEMBERS\s+OF\s+THE\s+)?(SENATE|HOUSE(?:\s+OF\s+REPRESENTATIVES)?)\W*$"
    r"|^\W*MEMBERS\s+OF\s+THE\s+(SENATE|HOUSE)"
    r"|^\W*(Senators?|Representatives?)\s+(?:\W\s+)?(?:Home|District|County)"
    r"|^\W*(SENATE|HOUSE)\s+LEADERSHIP|^\W*(Senators|Representatives)\W*$"
    # 1936: "OFFICERS OF THE HOUSE OF REPRESENTA-" heads the House's officers, which follow the Senate's roster
    r"|^\W*OFFICERS\s+OF\s+THE\s+(SENATE|HOUSE)",
    re.I,
)
# a roster's first heading; "MENIBERS OF THE SENATE" as read (1957)
START = re.compile(
    r"^\W*ME(?:M|NI|IM|RN)BERS\s+OF\s+THE\s+(?:SENATE|HOUSE)|^\W*OFFICERS\s+AND\s+MEMBERS\s+OF\s+THE\s+[A-Z-]+\s+LEGISLATURE|^\W*(?:SENATE|HOUSE)\s+LEADERSHIP|^\W*(?:Senators?|Representatives?)\s+(?:\W\s+)?Home\s+(?:City|Town)",
    re.I | re.M,
)
END = re.compile(r"^\W*(AUTHENTICATION|ORDER\s+OF\s+ACTS|TABLE\s+OF\s+CONTENTS|CHAPTER\W+BILL)", re.I | re.M)
# "(D)", and its misreadings: the brackets lost or read as "{", "}", "Y" ("{R)", "(R}", "(RY", "LauraR)", "Jack A.D)"),
# the letter as "DO", "OD", "0", "©", "ID", "1D" or "BR"; "Marshall Humphrey RR)" (1963); "Solomon, Ruth (1D)" (2001,
# as Tesseract and both vision readers read it)
PARTY = re.compile(
    r"[({]\s*(D|R|I|L|Dem|Rep|Ind|Lib|RR|DD|ID|1D|BR)\s*\.?\s*[)}Y]"
    r"|(?:(?<=\s)|(?<=[a-z.]))(D|R|DO|OD|RR|DD|0|©)[)}]"
    # 1927: the word with its opening bracket lost ("Fred Sutter Dem.)"), and "Mem.)", "(Derm.)" as read
    r"|(?:(?<=\s)|(?<=[({]))(Dem|Rep|Mem|Derm)\.?\s*[)}]"
)
PARTIES = {
    "d": "D",
    "dem": "D",
    "r": "R",
    "rep": "R",
    "i": "I",
    "ind": "I",
    "l": "L",
    "lib": "L",
    "rr": "R",
    "dd": "D",
    "id": "D",
    "1d": "D",
    "do": "D",
    "od": "D",
    "0": "D",
    "©": "D",
    "br": "R",
    "mem": "D",
    "derm": "D",
}  # "(RR)" and "(ID)" are a doubled R and a D read with its serif ("(1D)" too)
LEADER = re.compile(r"(?:[._\-—–·•~=:'\"*+|]{2,}|(?<=\s)[._\-·•|](?=\s)|\b[oce]{3,}\b)+")
DIGITS = str.maketrans({"S": "5", "s": "5", "O": "0", "o": "0", "l": "1", "I": "1", "|": "1", "B": "8", "T": "7"})
TABLE_ROW = re.compile(
    rf"^(?P<district>[\dSOlI|B\[]{{1,2}})\W*\s+(?P<counties>(?:(?:{_COUNTY})\W*\s*)*)\W*(?P<name>[A-Z].+)\s+(?P<party>[RDIL?])\s+[:;,.]?\s*(?P<home>[A-Z].*)$"
)  # the last party letter: "MESNARD, |]. D R Chandler" (2022); "?" for a mark a reading lost (vlm_page_text)
# a table row with no district: the district's second member, or a member appointed in the session. 2015: a speck
# read as a letter before the name ("P Karen Fann"), an accent misread ("Rosanna Gabaldén"), "R : Phoenix"
TABLE_MORE = re.compile(
    rf"^\W*(?P<counties>(?:(?:{_COUNTY})\W*\s+)*)\W*(?:[A-Z]\s+)?(?P<name>[A-Z][A-Za-zÀ-ÿ.,'’-]+(?:\s+[\"“]?[A-Z][A-Za-zÀ-ÿ.,'’\"”-]*){{1,4}})\W*\s+(?P<party>[RDIL?])\s+[:;,.]?\s*(?P<home>[A-Z].*)$"
)
NOTE = re.compile(r"\((?P<note>(?:resigned|appointed|expelled|died|deceased|elected|sworn)[^)]*)\)?", re.I)
TABLE_START = re.compile(r"^[\dSOlI|B\[]{1,2}\W*\s+[A-Za-z]")
DISTRICT_ONLY = re.compile(
    rf"^(?P<district>[\dSOlI|B\[]{{1,2}})\W*\s+(?P<counties>(?:(?:{_COUNTY})\W*\s*)+)(?:[A-Z]{{1,3}})?[\W\s]*$"
)  # "14 Cochise. GH"
# "Thomas, Rhonda ______ Glendale ______ 16": a member whose party is not legible, kept only with a district
NO_PARTY = re.compile(
    r"^(?P<name>[A-Z][A-Za-z'’-]+(?:\s[A-Z][A-Za-z'’-]+)?,\s?[A-Z][A-Za-z.]*(?:\s[A-Z][A-Za-z.]*){0,2})"
    r"(?P<rest>[)}\s]{0,3}[._\-—–]{3,}.*)$"
)
# 1931-1966, House: members listed under their county ("COCHISE COUNTY", then "1 Ralph Cowan (D) ..... McNeal"),
# each with its place in the county's list, which is not a district
# "co MARICOPA COUNTY =", "APACHE COUNTY Co" (1963): a speck or two read as letters beside the heading; "GRAHAM COUNTY
# 1", '"7 "GRAHAM COUNTY', "7 YAVAPAI COUNTY" (1964-1965): a speck read as a digit; "MOHAVE. COUNTY", "GREENLEE.
# COUNTY", "Sa NAVAJO, COUNTY" (1956-1963): a speck read as a stop or comma after the county
COUNTY_HEAD = re.compile(rf"^\W*(?:[a-z0-9]{{1,3}}\W+)?(?P<county>{_COUNTY})[.,]?\s+COUNTY\b\W*(?:[A-Za-z0-9]{{1,3}}\W*)?$", re.I)
# 1935: the county alone, in capitals ("COCHISE"); a county in lower case on its own line runs on a table row
BARE_COUNTY_HEAD = re.compile(r"^\W*(?P<county>" + "|".join(c.upper().replace(" ", r"\s+") for c in COUNTIES) + r")\W*$")
SEAT_NUMBER = re.compile(r"^[\W\d.,°*]*?\d{1,2}[°.,*]?\s+(?=\S)")
FIRST_NUMBER = re.compile(r"^\W*\d{1,2}[°.,*]?\s+(?=\S)")
COMMA_ROW = re.compile(rf"^\*?(?P<county>{_COUNTY}),\s*(?P<rest>.+)$")  # "*Coconino, Hugh E. Campbell": a footnote's star
# 1923's House: "Apache County, John H., Udall... R.", the party a letter after the leaders and no home
COUNTY_LIST_ROW = re.compile(
    rf"^\W*(?P<county>{_COUNTY})\s+County,\s*(?P<name>[A-Z].*?[a-z]{{2,}})[\s.,_\-—…:]+(?P<party>[DRIL])\.?[\s\W_]*$"
)
DASH_ROW = re.compile(rf"^[^A-Za-z]*(?P<county>{_COUNTY})\s*[—–-]+\s*(?P<rest>.+)$")  # "| . Cochise—Ralph Cowan"
# 1953-1966 senates: the county beside its first senator only ("Apache Milford Hall", then "Walter Pulsipher")
# "Santa, Cruz", "SantaCruz" and "Santa-Cruz" (1964) as read; "Joe Haldiman, Jr" (1955)
SPACE_ROW = re.compile(
    rf"^[^A-Za-z]*(?P<county>Santa[\s,-]*Cruz|{_COUNTY})\s+(?P<rest>[A-Z][^,]*\s[^,]*(?:,\s*(?:Jr|Sr)\b\.?)?)$"
)


def _tsv(png: Path, tessdata_dir, *extra: str) -> list[dict]:
    cmd = [
        "tesseract",
        str(png),
        "-",
        "--psm",
        "6",
        *(["--tessdata-dir", str(tessdata_dir)] if tessdata_dir else []),
        *extra,
        "tsv",
    ]
    out = subprocess.run(cmd, capture_output=True, text=True).stdout
    return [r for r in csv.DictReader(io.StringIO(out), delimiter="\t", quoting=csv.QUOTE_NONE) if (r.get("text") or "").strip()]


def read_page(page, tessdata_dir: Path | str | None = TESSDATA) -> dict:
    """The page read again as one block of lines, the best model: each line's text and its top and bottom (pixels at
    ``DPI``), and, where a column of district numbers closes the lines, that column read again (``read_districts``)."""
    import pymupdf

    with tempfile.TemporaryDirectory() as td:
        img = Path(td, "p.png")
        page.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY).save(img)
        lines: dict[tuple, list[dict]] = {}
        for w in _tsv(img, tessdata_dir):
            lines.setdefault((w["block_num"], w["par_num"], w["line_num"]), []).append(w)
    out = []
    for ws in lines.values():
        top, bottom = min(int(w["top"]) for w in ws), max(int(w["top"]) + int(w["height"]) for w in ws)
        last = ws[-1]
        out.append([top, bottom, " ".join(w["text"] for w in ws), int(last["left"]), int(last["left"]) + int(last["width"])])
    return {"lines": out, "districts": read_districts(page, out, tessdata_dir)}


def read_districts(page, lines: list[list], tessdata_dir: Path | str | None = TESSDATA) -> dict:
    """The district column of a "Name (D) ...... Home ...... 20" roster, read again as a narrow strip of digits.

    Read with the page, the thin numerals come out wrong one time in seven (9 as 3, 26 as 20, 25 as 23); alone in a
    strip and held to digits they come out right nearly always. The strip spans the lines' last words where those are
    one or two digits. Three readings (the best model at 300 and 450 dpi, the default model at 600) are returned as
    ``reads``, each a list of [vertical centre in pixels at ``DPI``, digits], for ``parse_pages`` to vote on.

    The numeral 1 of these rosters is a bare stroke that Tesseract drops or reads as I ("11" comes back "1"), so the
    shapes in each member line's cell are counted too (``numeral_shapes``): ``cells`` holds [centre, shapes], a "1"
    for each narrow shape and a "?" for each other numeral."""
    import pymupdf

    ends = [(l[3], l[4]) for l in lines if PARTY.search(l[2]) and re.fullmatch(r"\W*[\dSOlI|B]{1,2}\W*", l[2].split()[-1])]
    if len(ends) < 5:
        return {}
    lefts, rights = sorted(e[0] for e in ends), sorted(e[1] for e in ends)
    x0, x1 = lefts[len(lefts) // 4] - 25, rights[-1] + 15  # the leaders end where the numbers begin
    k = 72 / DPI
    reads = []
    with tempfile.TemporaryDirectory() as td:
        for dpi, model in ((DPI, tessdata_dir), (450, tessdata_dir), (600, None)):
            img = Path(td, f"s{dpi}.png")
            page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, clip=pymupdf.Rect(x0 * k, 0, x1 * k, page.rect.height)).save(img)
            f = DPI / dpi
            reads.append(
                [
                    [round((int(w["top"]) + int(w["height"]) / 2) * f), w["text"]]
                    for w in _tsv(img, model, "-c", "tessedit_char_whitelist=0123456789")
                    if w["text"].isdigit()
                ]
            )
    cells = [[round((l[0] + l[1]) / 2), numeral_shapes(page, x0, x1, l[0] - 2, l[1] + 2)] for l in lines if PARTY.search(l[2])]
    return {"reads": reads, "cells": cells}


def numeral_shapes(page, x0: int, x1: int, top: int, bottom: int) -> str:
    """The numerals in a cell as "1" (a stroke no wider than a third of its height) or "?" (any other numeral).

    A leader's dots stand on the baseline, so only the columns inked in the upper half of the cell's ink count; the
    runs of such columns are the numerals."""
    import pymupdf

    k = 72 / DPI
    pix = page.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY, clip=pymupdf.Rect(x0 * k, top * k, x1 * k, bottom * k))
    w, h, s, n = pix.width, pix.height, pix.samples, pix.stride
    inked = [y for y in range(h) if any(s[y * n + x] < 140 for x in range(w))]
    if not inked:
        return ""
    y0, y1 = inked[0], inked[-1]
    cols = [any(s[y * n + x] < 140 for y in range(y0, y0 + max(1, (y1 - y0) // 2))) for x in range(w)] + [False]
    runs, start = [], None
    for x, c in enumerate(cols):
        if c and start is None:
            start = x
        elif not c and start is not None:
            runs.append(x - start)
            start = None
    runs = [r for r in runs if r >= 3]  # specks
    return "".join("1" if r <= (y1 - y0) / 3 else "?" for r in runs)


def cached_page(
    node: str, page_no: int, *, ocr_root: Path = OCR_ROOT, pdf_root: Path = PDF_ROOT, tessdata_dir: Path | str | None = TESSDATA
) -> dict:
    """``read_page`` kept beside the page's OCR as ``pNNNN.block.json``."""
    cache = Path(ocr_root, node, f"p{page_no:04d}.block.json")
    if cache.exists():
        doc = json.loads(cache.read_text())
        if doc.get("version") == VERSION:
            return doc
    import pymupdf

    with pymupdf.open(Path(pdf_root, f"{node}.pdf")) as doc:
        got = read_page(doc[page_no - 1], tessdata_dir)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"version": VERSION, **got}))
    return {"version": VERSION, **got}


_ORDINALS = {
    w: i
    for i, w in enumerate(
        "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth "
        "thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth".split(),
        1,
    )
}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60}
_LEGISLATURE = re.compile(
    r"\b((?:twenty|thirty|forty|fifty|sixty)(?:[-\s]+[a-z]+)?|[a-z]+th|first|second|third)\s+LEGISLATURE\b", re.I
)


def heading_legislature(body: str) -> int | None:
    """The Legislature a roster page's heading names ("MEMBERS OF THE SENATE TWENTIETH LEGISLATURE OF ARIZONA",
    "OFFICERS AND MEMBERS OF THE THIRTY-SEVENTH LEGISLATURE"), from its first lines."""
    m = _LEGISLATURE.search(" ".join(body.strip().splitlines()[:6]))
    if not m:
        return None
    w = re.sub(r"\s+", "-", m.group(1).lower())
    if w in _ORDINALS:
        return _ORDINALS[w]
    if w.endswith("ieth") and w[:-4] + "y" in _TENS:  # "twentieth"
        return _TENS[w[:-4] + "y"]
    tens, _, unit = w.partition("-")
    return _TENS[tens] + _ORDINALS[unit] if tens in _TENS and unit in _ORDINALS else None


def pages_dir(vol_dir: Path) -> Path:
    """A volume's page files: its own ``pages``, or for the second numbering run of a combined volume the first
    run's, which its README names (``pages_dir``)."""
    own = vol_dir / "pages"
    if own.is_dir() or not (vol_dir / "README.md").exists():
        return own
    rel = frontmatter.read(vol_dir / "README.md")[0].get("pages_dir")
    return (vol_dir / rel).resolve() if rel else own


def roster_pages(vol_dir: Path, first: int = FRONT, legislature: int | None = None) -> list[tuple[str, int]]:
    """(node id, page) of the pages from the first roster heading to the authentication or the order of acts. With
    ``legislature``, a roster whose heading names another Legislature is passed over: a combined volume (1950-1951)
    prints only the later Legislature's."""
    out, on = [], False
    for p in sorted(pages_dir(vol_dir).glob("p*.md"))[:first]:
        fm, body = frontmatter.load(p.read_text(encoding="utf-8", errors="replace"))
        if START.search(body) and not re.search(r"\bCONTENTS\b", body, re.I):  # not the table of contents' line
            named = heading_legislature(body) if not on else None  # within a roster, a heading is not checked: the
            if legislature and named and named != legislature:  # 2021 volume's page 10 misprints "FIFTY-FOURTH"
                continue
            on = True
        elif on and END.search("\n".join(body.strip().splitlines()[:4])):
            break
        if on and fm.get("node_id"):
            out.append((str(fm["node_id"]), int(fm["page"])))
    return out[:MAX_PAGES]


def _clean(s: str) -> str:
    s = re.sub(r"(?<![\w.])[|]?\](?=\.)", "J", s)  # "MESNARD, |]. D" (2022): J. D. Mesnard
    s = re.sub(r"(?<=[A-Z])\.(?=[\"”](?:\s|$))", "\x00", s)  # a nickname's last initial, not a leader: "T.J." (2023)
    s = re.sub(r"\s+", " ", LEADER.sub(" ", s.replace("++", "").replace("~~", "").replace("|", " "))).strip(" .,;:")
    s = s.replace("\x00", ".")
    s = re.sub(r"^[©®#*‘’'\-—–·•~=:;_]+\s*", "", s)  # "© William A. Sullivan", "- Robert R. Hathaway": a speck before it
    return re.sub(r"(?:\s+(?:\W+|[a-z]))+$", "", s)  # "Sun City !", "Payson i"


_COUNTY_ALT = "|".join(c.replace(" ", r"\s+") for c in COUNTIES)


def junk_name(name: str) -> bool:
    """A row's "name" that no name has the shape of: a digit or a mark no name prints ("Majority TL SEIN NHI 07.8",
    "Pockets, = 0", the 2001 House: a heading and the page's edge read as rows), after ``tidy_name``'s repairs."""
    return bool(re.search(r"[0-9=<>{}\[\]|_~@#$%^&+]", tidy_name(name)))


def tidy_name(name: str) -> str:
    """A member's name without the specks a reading leaves before it, its spaces put back where the reading lost them
    (``respace``), ("i 8 Jack Cummard", "ima—Henry A. Dalton",
    "} William A. Sullivan"), a county read into it ("i Pima, A. W. Olcott"), and with a lone initial read as a digit
    put back: 0 is O ("G. 0. (Sonny) Biles"), 8 is S ("L. 8. (Dick) Adams, Jr.", "C. 8. "Clint" Anderson": the pages
    print S, 1951-1953)."""
    n = re.sub(r"^(?:[a-z]{1,4}[—–-]+|(?:[a-z]{1,3}|\d{1,2}|[{}\[\]'‘’|])\s+)+(?=[A-Z\"“])", "", name)
    n = re.sub(r"^[{}\[\]|'‘’]+(?=[A-Z])", "", n)
    rest = re.match(rf"^(?:{_COUNTY_ALT})\s*,\s+(.+)$", n)
    if rest and n != name and len(rest.group(1).split()) >= 2 and re.search(r"[A-Za-z]{3,}\W*$", rest.group(1)):
        n = rest.group(1)  # only where specks came before it: "Graham, Lisa" is a surname and a given name
    if " " not in n and len(n) >= 6 and re.search(r"[,.(]|[a-z][A-Z]", n):
        n = respace(n)
    n = re.sub(r"(?<=[A-Z]\. )1(?= \()", "I.", n)  # "W. 1 (Ike) Lowry" (1957): the initial I read as a one
    n = re.sub(r",(?=[A-Z])", ", ", n)  # "Vogt,Janson T Ted\"" (2011)
    n = re.sub(r"(?<![\w.])([A-Z]) (?=[a-z]{3,}\b)", r"\1", n)  # "W arner B. Mattice" (1952): a space read in a word
    n = re.sub(r"(?<=[a-z]{3})\d\b", "", n)  # a stray digit on a surname: "Weiers1, Jim" (2001)
    # a nickname whose opening mark the reading lost: "Guerrero, Edward G. Bunch)" (1977-1986), 'Vogt, Janson T
    # Ted"', 'Mesnard, Javan D J.D."' (2011); and a stray mark before the name ('"M J. (Buck) Brown', 1963)
    if "(" not in n:
        n = re.sub(r"(?<=\s)([A-Z][\w.'’-]*)\)$", r"(\1)", n)
    if n.count('"') == 1 and n.endswith('"'):
        n = re.sub(r'(?<=\s)([A-Z][\w.\'’-]*)"$', r'"\1"', n)
    if (n.count('"') + n.count("“") + n.count("”")) % 2:
        n = re.sub(r'^["“”][^A-Za-z]*(?=[A-Z])', "", n)
    return re.sub(r"(?<![\w.])0\.(?=\s|$)", "O.", re.sub(r"(?<![\w.])8\.(?=\s|$)", "S.", n))


# the presiding officer's title printed after the name: "Joe C. Haldiman, Pres" (1935), "Vernon G. Davis (Speaker)"
# (1937)
_TITLE_IN_NAME = re.compile(r"^(?P<name>.+?)(?:,\s*(?P<a>Pres(?:ident)?|Speaker)\.?|\s*\((?P<b>Pres(?:ident)?|Speaker)\))$")


def title_in_name(m: dict) -> None:
    """A member's name without the presiding officer's title printed after it, the title taken as the role."""
    t = _TITLE_IN_NAME.match(m["name"])
    if not t:
        return
    office = "Speaker" if (t.group("a") or t.group("b")) == "Speaker" else "President"
    m["name"] = t.group("name").strip(" ,")
    roles = [r for r in (m.get("role") or "").split("; ") if r]
    if office not in roles:
        m["role"] = "; ".join([*roles, office])


def respace(name: str) -> str:
    """A name read with its spaces lost ("Hull,JaneDee", "McConnell,SamA.,Jr", "W.E.Craig", 1947-1981): a space after
    each comma and stop, before a bracket, and where a capital follows a small letter, not within Mc, Mac, De, La, Le
    or O' ("McConnell", "DeLong")."""
    n = re.sub(r"([,.])(?=[A-Za-z(\"“])", r"\1 ", name)
    n = re.sub(r"(?<=\S)(?=\()", " ", n)
    n = re.sub(r"(?<![A-Z])(?<!\bMc)(?<!\bMac)(?<!\bDe)(?<!\bLa)(?<!\bLe)(?<!\bDi)(?<=[a-z])(?=[A-Z])", " ", n)
    return n


def _leader_word(w: str) -> bool:
    """A dot leader read as letters: "ccoovevevviereiie", "eens", "weieiiiitiirieiecrcereee"."""
    return (
        w.islower()
        or not re.search(r"[A-Za-z]{2}", w)
        or re.search(r"(.)\1\1", w.lower()) is not None
        # few letters over and over; a capitalized word of a name ("LALLAH", "Lallah" Ruth) only with fewer still
        or (len(w) >= 6 and len(set(w.lower())) / len(w) < (0.45 if w[0].isupper() and len(w) <= 8 else 0.55))
    )


def table_row(line: str) -> re.Match | None:
    """A 2013-on table row (``TABLE_ROW``), not a list's line with a seat number before the name: a name of one letter
    or with a party mark in brackets in it is no table row's ("1. E. L Tidwell (D) Safford", 1956: the initial L read as
    the party; "5. Jim Holley (R) oon L EIDE", 1963)."""
    m = TABLE_ROW.match(line)
    if m and (PARTY.search(m.group("name")) or not re.search(r"[A-Za-z]{2}", m.group("name"))):
        return None
    return m


# a county list's numbered line whose party mark no reading of ``PARTY`` makes out: a token of one to three marks with
# a bracket ("28. Ruth Peck (RB). deen PROENIX", "20. Derek Van Dyke [053 TO =) Tet", 1964; "6 J. Irvin Burk (DP)...
# Phoenix", 1937); the party unknown (None), the home the vision readings' (``agreed_names``)
GARBLED_PARTY = re.compile(
    r"^\W*\d{1,2}[°.,*]?\s+(?P<name>[A-Z](?:[^()\[\]{}\d]|\([A-Z][a-z]+\))*?[A-Za-z.”\")])\s*,?\s+"
    r"(?!\([A-Z][a-z]+\)\s+[A-Z][a-z])(?P<mark>[({\[][^\s(){}\[\]]{1,3}[)}\]]?|[^\s(){}\[\]]{1,3}[)}\]])(?=[\s.…_,]|$)(?P<rest>.*)$"
)  # a nickname in brackets is the name's ("M. G. (Pop) Miniken (OD)", 1966), not the mark


# 1923: a line led by its county ("Greenlee, H. A. Elliott (Denv.) .... Clifton"; the House's "Maricopa County,
# Robert L. Finch RR.", "Maricopa County, O. C. Ludwig ........ Du"), the mark garbled the same way
GARBLED_COUNTY_ROW = re.compile(
    rf"^\W*(?P<county>{_COUNTY})(?P<list>\s+County)?,\s*(?P<name>[A-Z][A-Za-z.'’ ]*?[a-z]{{2,}})\s*,?\s+"
    r"(?P<mark>[({\[][^\s(){}\[\]]{1,4}[)}\]]?|[A-Za-z]{1,2}\.?$)(?P<rest>.*)$"
)


def garbled_party_line(line: str, numbered: bool = True) -> dict | None:
    """A member from a county list's numbered line whose party mark is garbled (``GARBLED_PARTY``; only with
    ``numbered``), or from a line led by its county (``GARBLED_COUNTY_ROW``): the name only, of two to five name's
    words, the party None."""
    line = line.strip()
    # (the leaders' dots taken out, and the letters a leader leaves among them: "Ludwig ....o.oooc.... Du")
    c = GARBLED_COUNTY_ROW.match(re.sub(r"\s+(?:[oceia.]+\s+)*", " ", LEADER.sub(" ", line)).strip())
    if c and c.group("mark")[0] not in "({[" and not c.group("list"):
        c = None  # a bare letter for the mark only in the House's "County," list
    m = c or (GARBLED_PARTY.match(line) if numbered else None)
    if not m:
        return None
    name = _clean(m.group("name"))
    if not _name_words(re.sub(r"\(([A-Z][a-z]+)\)", r"\1", name).split()) or len(name.split()) < 2:
        return None
    # the town after the leaders where it reads as one ("Mesa"), else none ("deen PROENIX", "TO =) Tet")
    words = [w for w in re.split(r"[\s.…:;,'’]+", LEADER.sub(" ", m.group("rest"))) if w and not _leader_word(w)]
    home = " ".join(words) if re.fullmatch(r"[A-Z][a-z]{2,}(?: [A-Z][a-z]{2,})?", " ".join(words)) else None
    counties = [x for x in COUNTIES if c and re.fullmatch(x.replace(" ", r"\s+"), c.group("county"))]
    return {"name": name, "party": None, "district": None, "counties": counties, "home": home, "party_garbled": True}


def parse_line(line: str, garbled: bool = False) -> dict | None:
    """One member from a roster line, or None. ``garbled``: a county list's numbered line with a party mark no
    reading makes out is a member too (``garbled_party_line``)."""
    line = line.strip()
    m = table_row(line)
    if m:
        d = m.group("district").translate(DIGITS)
        return {
            "name": _clean(m.group("name")),
            "party": m.group("party").strip("?") or None,
            "district": int(d) if d.isdigit() else None,
            "counties": [c for c in COUNTIES if re.search(c.replace(" ", r"\s+"), m.group("counties"))],
            "home": _clean(m.group("home")),
            "table": True,
        }
    m = COUNTY_LIST_ROW.match(line)
    if m:
        name = _clean(LEADER.sub(" ", m.group("name"))).replace(",", "")
        name = re.sub(r"(?:\s+[a-z]+)+$", "", name)  # "Rosa McKay ieeeeeee": a leader read as letters
        return {
            "name": re.sub(r"\s+", " ", name).strip(),
            "party": m.group("party"),
            "district": None,
            "counties": [c for c in COUNTIES if re.fullmatch(c.replace(" ", r"\s+"), m.group("county"), re.I)],
            "home": None,
        }
    p = PARTY.search(line)
    bare = None if p else NO_PARTY.match(line)
    if not p and not bare:
        return garbled_party_line(line, numbered=garbled)
    if p:
        before, after = line[: p.start()], line[p.end() :]
    else:
        assert bare is not None  # one of the two matched
        before, after = bare.group("name"), bare.group("rest")
    counties = []
    d = DASH_ROW.match(before.strip())
    if d:
        counties, before = [next(c for c in COUNTIES if re.fullmatch(c.replace(" ", r"\s+"), d.group("county")))], d.group("rest")
    c = None if counties else COMMA_ROW.match(before.strip())
    if c and len(c.group("rest").split()) >= 2 and re.search(r"[A-Za-z]{2,}\W*$", c.group("rest")):
        # 1923-1931: "Apache, Fred T. Colter (D)", the county before the whole name; "Graham, Lisa" is a surname
        counties, before = [next(x for x in COUNTIES if re.fullmatch(x.replace(" ", r"\s+"), c.group("county")))], c.group("rest")
    name = _clean(before)
    if not re.search(r"[A-Za-z]{2}", name):
        return None
    words = [w for w in re.split(r"[\s.…:;,'’]+", LEADER.sub(" ", after)) if w and re.search(r"\w", w)]
    district = None
    tail = [w.translate(DIGITS) for w in words[-2:]]
    if tail and re.fullmatch(r"0\d{1,2}", tail[-1]):  # "Mesa 021": a leader's last dot read as 0
        tail[-1] = tail[-1][1:]
    if tail and re.fullmatch(r"\d{1,2}", tail[-1]) and not re.search(r"[a-z]", words[-1]):
        if len(tail) == 2 and re.fullmatch(r"\d", tail[0]) and len(tail[1]) == 1 and not re.search(r"[a-z]", words[-2]):
            district, words = int(tail[0] + tail[1]), words[:-2]  # "1 8" for 18
        else:
            district, words = int(tail[-1]), words[:-1]
    home = " ".join(w for w in words if not _leader_word(w)) or None
    if bare and district is None:
        return garbled_party_line(line, numbered=garbled)  # "Maricopa County, O. C. Ludwig ...... Du" (1923)
    party = PARTIES[next(g for g in p.groups() if g).lower()] if p else None
    glued = re.search(r"\s+\(?(RY|RR|DD|DY)\)?$", name) if not party else None
    if glued:  # "Giordano, Gary RY ....." (1986): the mark read as letters, its brackets lost
        name, party = name[: glued.start()], glued.group(1)[0]
    return {"name": name, "party": party, "district": district, "counties": counties, "home": home}


# the chambers' officers, as the leadership pages and the rosters' heads print them
ROLES = (
    "President Pro Tempore",
    "President",
    "Speaker Pro Tempore",
    "Speaker",
    "Majority Leader",
    "Minority Leader",
    "Assistant Majority Leader",
    "Assistant Minority Leader",
    "Majority Whip",
    "Minority Whip",
    "Democratic Leader",
    "Republican Leader",
    "Assistant Democratic Leader",
    "Assistant Republican Leader",
    "Democratic Whip",
    "Republican Whip",
    "Democratic Caucus Chair",
    "Republican Caucus Chair",
    "Majority Floor Leader",
    "Minority Floor Leader",
    "Chief Clerk",
    "Assistant Chief Clerk",
    "Deputy Chief Clerk",
    "Secretary",
    "Assistant Secretary",
    "Sergeant at Arms",
    "Parliamentarian",
    "Chaplain",
)
_ROLE_KEYS = [(re.sub(r"[^a-z]", "", r.lower()), r) for r in ROLES]
OFFICERS = {
    "Chief Clerk",
    "Assistant Chief Clerk",
    "Deputy Chief Clerk",
    "Secretary",
    "Assistant Secretary",
    "Sergeant at Arms",
    "Chaplain",
}  # the chambers' staff, not members


def _role(words: list[str]) -> tuple[float, str] | None:
    """How well the words spell an office, and which: read loosely ("PIESIAENT", "MAJOTIY LRRUEE", "Sergeantat Arms")."""
    key = re.sub(r"[^a-z]", "", " ".join(words).lower())
    if len(key) < 5:
        return None
    return max((difflib.SequenceMatcher(None, key, k).ratio(), r) for k, r in _ROLE_KEYS)


_NAME_WORD = re.compile(r"[\"“]?(?:Mc|Mac|De|O['’])?[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ.'’\"“”-]*,?|[A-Z]\.?|Jr\.?|Sr\.?|III?|IV")


def _name_words(words: list[str], most: int = 5) -> list[str] | None:
    """The words of a name (``most`` of them: a leadership line's two names, a holder and a successor, take nine), the
    specks a leader leaves in capitals ("TT", "SSR") taken out; None if any word is not a name's."""
    keep = [w for w in words if not (re.fullmatch(r"[A-Z]{2,3}", w) and not re.search(r"[AEIOUY]", w))]
    return keep if keep and len(keep) <= most and all(_NAME_WORD.fullmatch(w) for w in keep) else None


# the opening of an address to the legislature, a governor's message's: "Mr. President, Mr. Speaker, and Members of the
# Senate and ..." (the special sessions' volumes, 1952-1965), not an office and its holder
SALUTATION = re.compile(
    r"^\W*(?:Mr|Mrs|Madam|Madame)\.?\s+(?:President|Speaker)\b\W+(?:and\s+)?(?:Mr|Mrs|Madam|Members|Ladies)\b", re.I
)


OTHER_OFFICE = re.compile(r"^\W*(?:Chairman|Commissioner|Governor|Justice|Judge|Treasurer|Auditor)\b", re.I)


# a staff officer's title, which no member holds: read as a name where a staff line's own name passed for an office
_STAFF_WORD = re.compile(r"(?i)Stenographers?|Clerks?|Doorkeepers?|Typists?|Messengers?|Pages?|Janitors?|Watchm[ae]n")


def leadership_line(line: str) -> tuple[str, str] | None:
    """(office, name) of a leadership line: "Majority Leader ........ ANDY BIGGS" or "JAVAN D. MESNARD Speaker of
    the House"; None for any other line."""
    if PARTY.search(line) or SALUTATION.match(line) or OTHER_OFFICE.match(line) or re.search(r"\bState\s+House\b", line):
        return None  # a governor's message's opening, or a state official's line ("Chairman—Frank Luke ... State House")
    # the footnote marks a departed leader carries ("*RAQUEL TERÁN", "**MARCELINO QUINONEZ") are not the name's
    clean = re.sub(r"\((?:elected|appointed|effective|resigned|deceased|died)[^)]*\)", " ", line.replace("*", " "), flags=re.I)
    clean = re.sub(r"\s+of\s+the\s+(?:House|Senate)\s*$", "", clean.strip(), flags=re.I)
    if re.search(r"\d", clean):
        return None
    # a leader, however the OCR broke it: dots, or a run of letters read from them ("..c.cvcsivrmimmmsesmirs")
    leader = sum(clean.count(c) for c in "._…") >= 3 or any(len(w) >= 8 and _leader_word(w) for w in clean.split())
    words = [w for w in re.split(r"[\s…_—–]+|\.{2,}", LEADER.sub(" ", clean)) if w and w.strip(".,")]
    words = [w for w in words if re.fullmatch(r"[A-Z]\.?", w) or not (w[0].islower() or _leader_word(w.strip('.,"“”')))]
    best = None
    for n in range(1, min(4, len(words) - 1) + 1):
        for first, office, name in ((True, words[:n], words[n:]), (False, words[-n:], words[:-n])):
            r = _role(office)
            nw = _name_words(name, 9)
            if not r or not nw:
                continue
            word = re.sub(r"[^a-z]", "", office[0].lower())
            # a misread office word ("PIESIAENT", "SPRAKEY") only before a leader, where the leadership lists set it
            # (two words too: "MAJOTIEY LEAGT" is Majority Leader, not "Majority Whip" with a name "LEAGT ANDREW")
            loose = first and n <= 2 and len(word) >= 7 and word[0] == r[1][0].lower() and leader
            need = 0.55 if loose else 0.78
            score = r[0] + 0.05 * n  # "Speaker Pro Tempore" over "Speaker" when both fit
            if r[0] >= need and (best is None or score > best[0]):
                best = (score, r[1], " ".join(nw).strip(" ,"), first)
    if best and (m := re.match(r"(.+?)\s+(?:Speaker|President)['’]s$", best[2])):
        best = (*best[:2], m.group(1).strip(" ,"), best[3])  # "Newcomb, Dorothy ...... Speaker's Secretary"
    if best and (_COUNTY_NAME.match(best[2]) or re.match(r"(?i)of\b", best[2])):
        return None  # a county ("Maricopa County.... President", 1936: ``county_officer``) or the rest of an office's
        # words ("SECRETARY OF STATE", the officials' heading): no one's name
    if best and (
        _STAFF_WORD.fullmatch(best[2].strip(" .,"))
        or re.search(r"\bof\s+State\W*$", clean, re.I)
        or (best[3] and re.fullmatch(r"[a-z]{2,}", re.sub(r"[^\w]", "", clean.split()[-1])))
    ):
        return None  # a staff line's title read as the name ("MARJORIE HEINLE ....Stenographer", 1929, the name taken
        # for "Majority Whip"), a line ending in an office's own words ("Secretary of State", 1955: the state's officer,
        # not the chamber's), or a sentence whose words run on past the "name" ("our sister states of California and
        # Nevada have", 1965)
    if best and re.search(r"\b(?:Speaker|President|Members|Ladies|Gentlemen)\b", best[2], re.I):
        return None  # a message's prose: "President and Mr. Speaker, the drafts", "President of the Senate, the Speaker"
    return (best[1], best[2]) if best else None


# 1936's officers: the county and the office on the line under the officer's name and party
_COUNTY_OFFICE = re.compile(rf"^\W*(?:{_COUNTY})\s+County\b[\s.…_,:-]*(?P<office>[A-Za-z][A-Za-z -]+?)\W*$", re.I)
_COUNTY_NAME = re.compile(rf"^\W*(?:{_COUNTY})(?:\s+County)?\W*$", re.I)


def county_officer(line: str, above: str) -> tuple[str, str] | None:
    """(office, name) of an officer whose line gives the county and office ("Maricopa County.... President") under a
    line of the name and party ("JOE C. HALDIMAN (Dem.)", Laws 1936); None for any other line."""
    m = _COUNTY_OFFICE.match(line)
    if not m:
        return None
    r = _role(m.group("office").split())
    row = parse_line(above) if above else None
    if not r or r[0] < 0.85 or not row or row["counties"] or not row.get("party"):
        return None
    name = row["name"].strip(" ,")
    return (r[1], name) if _name_words(name.split()) and not _COUNTY_NAME.match(name) else None


def _surname(name: str) -> str:
    """A member's surname in letters only: "Landrum Taylor, Leah" and "Thomas R. Shope, Jr" give landrumtaylor, shope."""
    n = re.sub(r",?\s+(?:Jr|Sr|II|III|IV)\.?$", "", re.sub(r"[\"“”][^\"“”]*[\"“”]", " ", name).strip(), flags=re.I).strip(" ,")
    sur = n.split(",")[0] if "," in n else (n.split() or [""])[-1]
    sur = unicodedata.normalize("NFKD", sur.lower())  # "Chávez" is chavez, not chvez
    return re.sub(r"[^a-z]", "", sur)


def _role_holders(members: list[dict], ld: dict) -> list[dict]:
    """The members of the officer's chamber whose surname the officer's name holds ("LEAH LANDRUM TAYLOR",
    "FRANICANTENORI" read joined); where two share it ("Hernandez"), the given name decides."""
    letters = re.sub(r"[^a-z]", "", unicodedata.normalize("NFKD", ld["name"].lower()))  # "GABALDÓN" is gabaldon
    hits = [
        m
        for m in members
        if m["chamber"] == ld["chamber"]
        and len(_surname(m["name"])) >= 3
        and (_surname(m["name"]) in letters or (len(letters) >= 7 and letters in _surname(m["name"])))
    ]
    given = lambda m: re.sub(r"[^a-z]", "", m["name"].lower().replace(_surname(m["name"]), "", 1))[:3]
    if not hits and (last := re.sub(r"[^a-z]", "", (ld["name"].lower().split() or [""])[-1])) and len(last) >= 5:
        # the scan's edge cut the name ("Speaker ..... JAMES P. WEIEI", "BOB ROBSO", Laws 2008, 21014 p. 7; the
        # roster prints Weiers, James P. and Robson, Bob): the last word, or it but a letter the cut left, begins the
        # surname, and the given name agrees
        hits = [
            m
            for m in members
            if m["chamber"] == ld["chamber"]
            and len(sur := _surname(m["name"])) > len(last) - 1
            and (sur.startswith(last) or sur.startswith(last[:-1]))
            and sur != last
            and given(m)
            and letters.startswith(given(m))
        ]
        return hits if len(hits) == 1 else []
    if len(hits) > 1:
        hits = [m for m in hits if given(m) in letters]
    return hits


def assign_roles(members: list[dict], leaders: list[dict]) -> list[dict]:
    """Give each member the offices the leadership lines name them for (``_role_holders``); return the officers who
    are not members."""
    others = []
    for ld in leaders:
        # "Parliamentarian ... VACANT", however much of the dots the OCR read as letters ("RES AT ARR A VACANT")
        if re.search(r"\bVACANT\W*$", ld["name"], re.I):
            continue
        hits = _role_holders(members, ld)
        if ld["role"] not in OFFICERS and (len(hits) == 1 or (len(hits) > 1 and _names_cover(ld["name"], hits))):
            # one member; or two on one line: co-holders ("LUPE CONTRERAS MARTIN QUEZADA", the Senate's two whips)
            # each hold it, and with an effective date ("DENISE "MITZI" EPSTEIN (Effective March 2, 2023) JUAN
            # MENDEZ") the later named holds it from that date
            order = sorted(hits, key=lambda m: _name_at(ld["name"], m))
            for i, m in enumerate(order):
                # the later named; or the only one matched where a name comes before it on the line ("D. ADAMS
                # (elected April 28, 2011) ANDREW M. TOBIN", 2011's Speaker, Adams's given name lost)
                successor = ld.get("effective") and (
                    i > 0 or (len(order) == 1 and (ld.get("successor_line") or _name_at(ld["name"], m) >= 4))
                )
                role = f"{ld['role']} (Effective {ld['effective']})" if successor else ld["role"]
                m["role"] = "; ".join(dict.fromkeys(filter(None, [*(m.get("role") or "").split("; "), role])))
        else:
            others.append(ld)
    for m in members:  # an office read both plain and with its date (two readings of one line): the dated one
        roles = (m.get("role") or "").split("; ")
        dated = {r.split(" (Effective ")[0] for r in roles if " (Effective " in r}
        if dated:
            m["role"] = "; ".join(r for r in roles if r not in dated)
    return others


# a successor's date: "(Effective March 2, 2023)", or "(elected April 28, 2011)" beside a "(resigned ...)" (2011's House)
_EFFECTIVE = re.compile(r"\(\s*(?:effective|elected|appointed)\s+([^)]*?\d{4})\s*\)", re.I)
_SUCCESSOR_LINE = re.compile(r"^\W*\(\s*(?:effective|elected|appointed)\s+([^)]*?\d{4})\s*\)[\s.…_]*\*{0,2}\s*(\S.*?)\s*$", re.I)


def _effective(text: str) -> str:
    """An effective date as printed, tidied: "June 21.2023" is "June 21, 2023"."""
    return re.sub(r"(\d)\s*[.,]\s*(\d{4})", r"\1, \2", " ".join(text.split()))


def _name_at(name: str, m: dict) -> int:
    """Where the member's surname falls in an officer's name (letters only), for the order two are printed in."""
    letters = re.sub(r"[^a-z]", "", unicodedata.normalize("NFKD", name.lower()))
    i = letters.find(_surname(m["name"]))
    return i if i >= 0 else len(letters)


def _names_cover(name: str, hits: list[dict]) -> bool:
    """The officer's name is the hits' names and nothing else: every word of it is a word of one of theirs (a
    nickname's quotes and initials aside)."""
    words = lambda n: {w for w in re.sub(r"[^a-z ]", " ", unicodedata.normalize("NFKD", n.lower())).split() if len(w) > 1}  # noqa: E731
    theirs = set().union(*(words(m["name"]) for m in hits))
    return bool(words(name)) and words(name) <= theirs


def chamber_of(line: str) -> str | None:
    m = HEADING.match(line.strip())
    if not m:
        return None
    word = next(g for g in m.groups() if g)
    return "senate" if word.lower().startswith("sen") else "house"


def _fix_counties(line: str) -> str:
    """A table line's misread counties put right ("Fina," "Sraham," "LaPaz," "Coconine,") and stray words dropped
    ("8 oi, Frank Pratt"). A word is taken for a county only while counties are expected: after the district number
    or at the start of the line, and, unless it is one exactly, with the comma that runs counties on."""
    m = re.match(r"^(\W*(?:[\dSOlI|B\[]{1,2}\W*\s+)?)", line)
    assert m is not None  # it can match nothing, so it always matches
    head, rest, out = m.group(1), line[m.end() :], []
    while True:
        w = re.match(r"([A-Za-z]+(?:\s[A-Z][a-z]+)?)(,?)\s+", rest)
        if not w:
            break
        word, comma = w.group(1), w.group(2)
        exact = next((c for c in COUNTIES if c.replace(" ", "").lower() == word.replace(" ", "").lower()), None)
        if not exact and " " in word:  # "Santa Cruz" read whole, or a county and the start of a name
            w = re.match(r"([A-Za-z]+)(,?)\s+", rest)
            assert w is not None  # the longer match above began with a word and a space
            word, comma = w.group(1), w.group(2)
            exact = next((c for c in COUNTIES if c.lower() == word.lower()), None)
        close = None
        if not exact and word[0].islower():  # "yorap ’ Steve B. Montenegro": names are capitalised
            close = ""
        elif not exact and comma and not re.search(r"[A-Z]{2}", word):  # "PENA, Michele", "DeGRAZIA, Domingo" are
            # surnames, not a misread Pima and Graham
            score, close = max((difflib.SequenceMatcher(None, word.lower(), c.lower()).ratio(), c) for c in COUNTIES)
            close = close if score >= 0.5 else ("" if word[0].islower() else None)
        got = exact if exact is not None else close
        if got is None:
            break
        if got:
            out.append(got + comma)
        rest = rest[w.end() :]
    return head + " ".join(out) + (" " if out else "") + rest


def _vote(districts: dict, top: int | None, bottom: int | None, page_read: int | None = None) -> int | None:
    """The district the strip readings give for the line between top and bottom, checked against the line's numeral
    shapes: of the readings with as many numerals as the cell holds and 1s where its strokes are (the page's own
    reading among them), the most common, the first on a tie. A cell of bare strokes is read from them alone ("11"
    read as "1"); one whose numerals no reading fits takes the readings' 1s from the strokes ("21" read as "2")."""
    if top is None or not districts:
        return None
    assert bottom is not None  # a read line has both edges; a plain-text line neither
    mid = (top + bottom) / 2
    near = lambda rows: min(((abs(y - mid), t) for y, t in rows if abs(y - mid) <= 14), default=(0, None))[1]
    got = [g for g in [near(r) for r in districts["reads"]] + [str(page_read) if page_read else None] if g]
    shapes = near(districts["cells"])
    if shapes and set(shapes) == {"1"}:
        got = [shapes]
    elif shapes:
        fits = [g for g in got if len(g) == len(shapes) and all(c == "1" for c, s in zip(g, shapes) if s == "1")]
        if fits:
            got = fits
        elif got and (others := [c for c in got[0] if c != "1"]) and len(others) == shapes.count("?"):
            it = iter(others)
            got = ["".join("1" if c == "1" else next(it) for c in shapes)]
    best = collections.Counter(got).most_common()
    read = (best[0][0] if len(best) == 1 or best[0][1] > best[1][1] else got[0]) if got else None
    return int(read) if read and read.isdigit() and 1 <= int(read) <= 30 else None


_NICKNAME_ONLY = re.compile(r"[\"“”][A-Z][A-Za-z.'’ -]*[\"“”]")  # a line's name that is a quoted nickname alone
_SURNAME_GIVEN = re.compile(r"[A-Z][A-Za-z'’-]+(?:\s[A-Z][A-Za-z'’-]+)?,\s?[A-Z][A-Za-z.]*(?:\s[A-Z][A-Za-z.]*){0,2}")
_OFFICIALS_HEAD = re.compile(r"^\W*(?:(?:ELECTIVE|ELECTED)\s+)?(?:STATE\s+)?OFFICIALS\W*$")


def parse_pages(pages: Sequence[tuple[int, dict | str]], leaders: list[dict] | None = None) -> list[dict]:
    """Members from the roster pages (``read_page``, or plain text), in order, each with its chamber and page.
    Leadership lines (``leadership_line``) are appended to ``leaders`` with their chamber."""
    out, chamber, last, pending, county, beside = [], None, None, None, None, None
    last: dict | None
    above, above_row, before, before_row = "", None, "", None  # the line before, and the member read from it
    officials_page: int | None = None  # the state officials' page among the roster's: its "Secretary" lines are no chamber's
    open_cell = False  # the last county a table row or run-on line read had its comma: the cell runs on
    for page_no, page in pages:
        if isinstance(page, str):
            page = {"lines": [[None, None, t] for t in page.splitlines()], "districts": {}}
        for top, bottom, line, *_ in page["lines"]:
            line = line.replace("®", "").strip()
            if line:
                before, before_row, above, above_row = above, above_row, line, None
            raw = line  # as read, before a member's note is taken out (a leader's "(elected April 28, 2011)" is one)
            note = NOTE.search(line)
            if note:  # "(resigned July 28, 2017)", on the member's line or the one below it
                line = (line[: note.start()] + line[note.end() :]).strip()
                if last is not None and not re.search(r"[A-Za-z]{2}", line):
                    last["note"] = " ".join(filter(None, [last.get("note"), _clean(note.group("note"))]))
                    continue
            ch = chamber_of(line)
            if ch:
                chamber, pending, county, beside = ch, None, None, None
                continue
            head = COUNTY_HEAD.match(line) or BARE_COUNTY_HEAD.match(line)
            if head:
                county = next(c for c in COUNTIES if re.fullmatch(c.replace(" ", r"\s+"), head.group("county"), re.I))
                continue
            # a successor on a line of its own under the office ("Minority Leader ... *RAQUEL TERÁN" then "(Effective
            # March 2, 2023) DENISE "MITZI" EPSTEIN"): the office above, from that date
            succ = _SUCCESSOR_LINE.match(line) if leaders else None
            if leaders and succ and _name_words(succ.group(2).split()) and leaders[-1]["page"] == page_no:
                prev = leaders[-1]
                leaders.append({"chamber": prev["chamber"], "role": prev["role"], "name": succ.group(2).strip(),
                                "page": page_no, "effective": _effective(succ.group(1)), "successor_line": True})  # fmt: skip
                continue
            if _OFFICIALS_HEAD.match(line):
                officials_page = page_no  # "OFFICIALS / STATE OF ARIZONA" (1927-1931): the boards' secretaries follow
                continue
            lead = leadership_line(line) if leaders is not None and officials_page != page_no else None
            if leaders is not None and (co := county_officer(line, before)):
                # "JOE C. HALDIMAN (Dem.)" over "Maricopa County.... President" (1936): the officer is the line above,
                # read as a member of its own, and the county is no name
                lead = co
                if before_row is not None and out and out[-1] is before_row:
                    out.pop()
                    last = out[-1] if out else None
            if lead:
                assert leaders is not None  # a leadership line is read only with leaders to add to
                role, name = lead
                where = "senate" if role.startswith("President") else "house" if role.startswith("Speaker") else chamber
                if where and not any(x["role"] == role and x["chamber"] == where for x in leaders):
                    ld = {"chamber": where, "role": role, "name": name, "page": page_no}
                    if eff := _EFFECTIVE.search(raw):  # "A (Effective June 21, 2023) B": B holds it from then
                        ld["effective"] = _effective(eff.group(1))
                    leaders.append(ld)
                continue
            # a table runs on over the page break: a district's second member can open the next page (2021, Osborne)
            table = last is not None and last.get("table") and last["page"] >= page_no - 1
            if table or TABLE_START.match(line):
                line = _fix_counties(line)
            d = DISTRICT_ONLY.match(line)
            if d and chamber:  # "5 LaPaz, : :", the district's member on the line below
                pending = d
                continue
            # (a garbled party mark: only on a numbered line of a county's list)
            r, new_district = parse_line(line, garbled=bool(county and chamber)), bool(table_row(line))
            if not r and (table or pending):
                m = TABLE_MORE.match(line)
                if m:  # the district's members share one list of counties, which runs on below them
                    here = [c for c in COUNTIES if re.search(c.replace(" ", r"\s+"), m.group("counties"))]
                    if pending:
                        dist = pending.group("district").translate(DIGITS)
                        counties = [c for c in COUNTIES if re.search(c.replace(" ", r"\s+"), pending.group("counties"))] + here
                        r = {"district": int(dist) if dist.isdigit() else None, "counties": counties}
                        new_district, pending = True, None
                    else:
                        assert last is not None  # no pending district: a table runs on from ``last``
                        last["counties"] += here
                        r = {"district": last["district"], "counties": last["counties"]}
                    r.update(
                        name=_clean(m.group("name")).rstrip("*"),
                        party=m.group("party").strip("?") or None,
                        home=_clean(m.group("home")),
                        table=True,
                    )
            if r and _NICKNAME_ONLY.fullmatch(r["name"]) and before_row is None and _SURNAME_GIVEN.fullmatch(_clean(before)):
                # a name wrapped over two lines, its quoted nickname on the second with the party and home ("Hershberger,
                # Winifred" over "“Freddy” (R) ---- Oro Valley ---- 12", 1993-1995)
                r["name"] = f"{_clean(before)} {r['name']}"
            if r and r["counties"]:
                beside = None
            elif r and chamber == "senate" and not county and not r.get("table"):
                sp = SPACE_ROW.match(r["name"])
                if sp:  # the county beside the first of its senators; the next senator, with none, shares it
                    c = next(x for x in COUNTIES if x.replace(" ", "") == re.sub(r"[\s,-]", "", sp.group("county")))
                    r.update(counties=[c], name=_clean(sp.group("rest")))
                    beside = c
                elif beside:
                    r["counties"], beside = [beside], None
            by_county = bool(r and county and not r.get("table") and not r["counties"])
            if by_county:
                assert r is not None  # by_county needs a row
                # "D.M.Penny" is a name of three; "2 8.0. Williams" (S. O.) keeps its initials
                named = lambda n: len(n.split()) >= 2 or len(re.findall(r"[A-Za-z]+", n)) >= 2
                bare_name = next(
                    (n for n in (SEAT_NUMBER.sub("", r["name"]), FIRST_NUMBER.sub("", r["name"])) if named(n)), r["name"]
                )
                r.update(counties=[county], district=None, name=bare_name)
                part = re.match(r"^(Northern|Southern)\W+(?=[A-Z])", r["name"])
                if part:  # "Northern. Clara Osborne Botzum": Yuma County's two senate districts (1943-1945)
                    r.update(name=r["name"][part.end() :], note=f"{part.group(1)} district")
            if r and chamber:
                if not r.get("table") and not by_county:
                    r["district"] = _vote(page["districts"], top, bottom, r["district"]) or r["district"]
                if r.get("table"):
                    r["head"] = r if new_district else cast(dict, last).get("head", last)
                if note:
                    r["note"] = "; ".join(filter(None, [r.get("note"), _clean(note.group("note"))]))
                r.update(chamber=chamber, page=page_no)
                out.append(r)
                last = above_row = r
            elif last is not None and (last["page"] == page_no or (open_cell and last["page"] == page_no - 1)) and not r:
                # a table member's counties run on below the row: "Santa Cruz", "Pinal,"; over the page break where
                # the cell's last county had its comma ("13 Maricopa, Sine Kerr", "Yavapai," then "Yuma" atop the next
                # page, 2019). The district's members share the cell: each of them takes the counties (2017 LD4,
                # "Maricopa, / Pima, / Pinal, / Yuma" beside three members)
                more = [c for c in COUNTIES if re.search(c.replace(" ", r"\s+"), line)] if COUNTY_LINE.match(line) else []
                if more and last["counties"]:
                    group = [x for x in out if last.get("head") is not None and x.get("head") is last["head"]] or [last]
                    for x in {id(x["counties"]): x for x in group}.values():
                        x["counties"] += [c for c in more if c not in x["counties"]]
                    open_cell = _runs_on(line, open_cell)
                continue
            if r and r.get("table"):
                open_cell = r["_cell_open"] = _runs_on(line, open_cell if not new_district else False)
    _number_districts(out)
    for r in out:
        r.pop("head", None)
    return out


def _runs_on(line: str, before: bool) -> bool:
    """Whether a table line's county cell ends with a comma, to run on below ("13 Maricopa, Sine Kerr", "Yavapai,"); a
    line with no counties at its start (a district's second member) leaves the cell as it was (``before``)."""
    cell = re.match(rf"^\W*(?:[\dSOlI|B\[]{{1,2}}\W*\s+)?((?:(?:{_COUNTY})\W*\s*)+)", line)
    return cell.group(1).rstrip().endswith(",") if cell else before


def _number_districts(members: list[dict]) -> None:
    """The district column counts up from 1 in each chamber; a number read out of turn ("|", "I", "[8" and "25"
    for 1, 11, 6 and 23) is put back in turn when the next district's number agrees with that turn."""
    for chamber in ("senate", "house"):
        heads = [m for m in members if m["chamber"] == chamber and m.get("head") is m]
        prev = 0
        for i, h in enumerate(heads):
            read, nxt = h["district"], (heads[i + 1]["district"] if i + 1 < len(heads) else None)
            if read != prev + 1 and (read is None or not prev < read <= 30 or nxt == prev + 2 or nxt is None):
                h["district"] = prev + 1
            prev = h["district"]
        for m in members:
            if m["chamber"] == chamber and m.get("head") is not None:
                m["district"] = m["head"]["district"]


DISTRICT_HEAD = re.compile(
    r"^[^A-Za-z]*(?:[A-Za-z]{1,3}\s+)?DISTRICT\s+NO\.?\s*([\dSOlI|B§]{1,2})(?!\w)\W*(.*)$", re.I
)  # "3 DISTRICT NO. 8", "Bea DISTRICT NO. 8", "NO. §"
COLUMNS_HEAD = re.compile(r"^\W*Senators?\W*\s+Representatives?\W*$", re.I)
_PARTY_MARK = re.compile(r"\(\s*([DRIL])\s*\)")
# a subdistrict's label alone on its line, 1967-1970: Maricopa's run 8-A to 8-O, Pima's 7-A to 7-F. The OCR reads
# 8-I as "8-1" and 8-O as "8-0" (1967 Session Laws pp. 24-25), and leaves a speck after a label ("8-D i", "1-F pl")
SUBDISTRICT_HEAD = re.compile(r"^\W*(\d)?\s*[-–—]\s*([A-O01l|])(?:\s+[a-z|]{1,2})?\W*$")
# a line of a district heading's counties alone: "MOHAVE, YAVAPAI, COCONINO, GILA,", "MARICOPA & NAVAJO COUNTIES"
COUNTY_LINE = re.compile(rf"^\W*(?:(?:{_COUNTY})\W*(?:&|and)?\W*)+(?:COUNT(?:Y|IES)\W*)?$", re.I)
SUBDISTRICT_LETTER = {"0": "O", "1": "I", "l": "I", "|": "I"}


def district_pages(vol_dir: Path, first: int = FRONT, most: int = MAX_PAGES) -> list[tuple[str, int]]:
    """(node id, page) of the pages that list the members by district (1967-1974): from the first page with a
    "DISTRICT NO. n" heading, the run of pages that go on naming members ("8-D / Senator / David B. Kret (R)")."""
    out, on, gap = [], False, 0
    for p in sorted(pages_dir(vol_dir).glob("p*.md"))[:first]:
        fm, body = frontmatter.load(p.read_text(encoding="utf-8", errors="replace"))
        starts = bool(re.search(r"^\W*DISTRICT\s+NO\.?\s*\d+", body, re.M)) and "Representatives" in body
        names = len(_PARTY_MARK.findall(body)) >= 2 and bool(re.search(r"^\W*(?:Senators?|Representatives?)\b", body, re.M))
        if starts or (on and names):
            on, gap = True, 0
            if fm.get("node_id"):
                out.append((str(fm["node_id"]), int(fm["page"])))
        elif on:
            gap += 1
            if gap > 1:
                break  # the list is over; a later reprint is not read twice
    return out[:most]


def _entries(line: str) -> list[tuple[str, str]]:
    """(name, party) of each member on a line: "Boyd Tenney (R) Gladys Gardner (R)" (1967-1971) or
    "(R) Boyd Tenney (R) Ray Everett" (1973)."""
    marks = list(_PARTY_MARK.finditer(line))
    if not marks:
        return []
    if line.lstrip().startswith("("):  # the party first
        spans = [(m.end(), marks[i + 1].start() if i + 1 < len(marks) else len(line)) for i, m in enumerate(marks)]
    else:
        spans = [(marks[i - 1].end() if i else 0, m.start()) for i, m in enumerate(marks)]
    out = []
    for (a, b), m in zip(spans, marks):
        name = _clean(line[a:b]).lstrip("*").strip()
        if re.search(r"[A-Za-z]{2}", name):
            out.append((name, m.group(1)))
    # a member footnoted with "*" and no party mark after the last one: the line's second member ("John B. Conlan (R)
    # *Peter Kay", the 1969 House's 8-C, the representative appointed; 1969 Session Laws p. 25)
    if not line.lstrip().startswith("(") and (
        tail := re.fullmatch(
            r"\s*\*\s*([A-Z][a-z]+\.?(?:\s+[A-Z]\.)*(?:\s+[A-Z][\w'’-]+){1,2})\s*\W?\s*", line[marks[-1].end() :]
        )
    ):
        out.append((tail.group(1), ""))
    return out


_STREET = re.compile(
    r"^(?:Box|Route|Rt|Rte|St|Street|Ave|Avenue|Dr|Drive|Rd|Road|Lane|Blvd|Way|Place|Pl|Star|Arizona|District|Circle|Court"
    r"|Ct|Trail|Terrace|Highway|Hwy|Calle|Camino|Paseo|Via)$",
    re.I,
)  # "4249 West District Tucson", "Calle Mecedora Tucson": the street, not the town


def _city(line: str) -> str | None:
    """The town of an address line ("Globe, Arizona 85501", "Box 4640 Yuma, Arizona 85364", "Groom Creek Route
    Prescott, Arizona"): the capitalised words before ", Arizona", back to a number, an abbreviation or a street word."""
    line = re.sub(r"\bSt\.(?=[A-Z])", "St. ", line)  # "Box 220 St.Johns"
    m = list(re.finditer(r"([^,;]*?)\s*[,;]\s*Ariz", line))  # "Scottsdale; Arizona"
    if not m:
        return None
    words, before = [], m[-1].group(1).split()
    while before and re.fullmatch(r"[A-Z][a-z]+", before[-1]) and not _STREET.match(before[-1]) and len(words) < 3:
        words.insert(0, before.pop())
    if (
        len(words) >= 2
        and before
        and re.fullmatch(r"\d+|[NSEW]\.?", before[-1])
        and not (len(before) >= 2 and re.fullmatch(r"(?:Box|Drawer|Route|Rt|Rte|Star)\.?", before[-2], re.I))
    ):  # (not a box's number: "Box 127 Casa Grande")
        # a house number or a direction, then the street's name with no street word: "208 West Dale Flagstaff",
        # "1622 W. Clarendon Phoenix"
        while len(words) >= 2 and words[0] in ("North", "South", "East", "West"):
            words = words[1:]
        words = words[1:]
    if words and before and re.fullmatch(r"St\.?", before[-1]) and (len(before) == 1 or re.fullmatch(r"\d+", before[-2])):
        words.insert(0, "St")  # "Box 98 St. Johns", as the earlier rosters print it ("St Johns"); not "Main St. Phoenix"
    if len(words) >= 2 and before and re.fullmatch(r"(?:Calle|Camino|Paseo|Via|Avenida)", before[-1]):
        words = words[1:]  # "Calle Mecedora Tucson": the street's name follows its word ("El Camino Tempe" has none)
    return " ".join(words) or None


def parse_district_pages(pages: list[tuple[int, dict]], homes: bool = False) -> list[dict]:
    """Members from the district lists of 1967-1974: under each "DISTRICT NO. n—COUNTIES" heading a column of
    senators and a column of representatives. A line with two members holds one of each; a member alone on a line
    is placed by where the line ends against the "Representatives" heading. With ``homes`` (a vision-model reading,
    each column read on its own), a member's address runs on below the name or after it, and its town is the home."""
    out, district, counties, rep_x, mode, sub = [], None, [], None, None, None
    wrapped = False  # just under a "DISTRICT NO. n" heading that has not yet printed COUNTY or COUNTIES
    under_head = False  # the line just under a "Senator: Representatives:" heading: a senator and a representative
    pending: list[dict] = []  # the members of the last line of names, left to right, still without a town
    for page_no, page in pages:
        for top, bottom, line, last_left, last_right in page["lines"]:
            towns = [] if homes else _cities(line)  # a reading with homes places its towns itself, below
            if towns and not _entries(line) and pending:
                # the address lines under a line of names: "Mesa, Arizona 85203 Mesa, Arizona 85204" (1973, the
                # senator's town then the representative's), or one town under a member alone on the line
                if len(towns) == len(pending):
                    for m, town in zip(pending, towns):
                        # a vision-model reading of the column, where both readers give the town, comes first; the
                        # page OCR's ("Gooliazs" for Coolidge, 1969) only where they give none
                        m["_town"] = town
                    pending = []
                continue
            d = DISTRICT_HEAD.match(line)
            if d:
                n = d.group(1).translate(DIGITS)
                district = int(n) if n.isdigit() else (district or 0) + 1
                counties = [c for c in COUNTIES if re.search(c.replace(" ", r"\s+"), d.group(2), re.I)]
                mode, sub = None, None
                wrapped = not re.search(r"COUNT", d.group(2), re.I)  # the counties may run on below the heading
                continue
            if wrapped and COUNTY_LINE.match(line.strip()):
                # the heading's counties on the lines below it, wrapped: "DISTRICT NO. 2 / MOHAVE, YAVAPAI, COCONINO,
                # GILA, / MARICOPA & NAVAJO COUNTIES" (1973 Session Laws p. 25): every line up to the one with COUNTIES
                more = {c for c in COUNTIES if re.search(c.replace(" ", r"\s+"), line, re.I)}
                counties = [c for c in COUNTIES if c in more or c in counties]
                wrapped = not re.search(r"COUNT", line)
                continue
            wrapped = False
            sd = SUBDISTRICT_HEAD.match(line.strip())
            if sd and district is not None:  # "8-D": a subdistrict of Maricopa (8) or Pima (7), 1967-1970; "-A" read
                # without its district's number, and a 7 read as 1 ("1-F pl", 1968 4th special session): only Pima and
                # Maricopa have subdistricts, so another number is the current district's
                n = int(sd.group(1)) if sd.group(1) in ("7", "8") else district
                letter = SUBDISTRICT_LETTER.get(sd.group(2), sd.group(2))
                district, sub, mode = n, f"{n}-{letter}", None
                continue
            if homes and (lead := re.match(r"^\W*(Senators?|Representatives?)\s+(?=\(|[A-Z])", line)):
                # "Representatives (D) Edward G. (Bunch) Guerrero Box 521 ...": the label and the first name on one line
                mode, line = "senate" if lead.group(1).startswith("Sen") else "house", line[lead.end() :]
            label = re.match(r"^\W*(Senators?|Representatives?)\W*$", line.strip(), re.I)
            if label:  # one column: the label sets the chamber of the names below it
                mode = "senate" if label.group(1).lower().startswith("sen") else "house"
                continue
            if district is not None and not counties and re.search(r"COUNT", line) and not _PARTY_MARK.search(line):
                counties = [c for c in COUNTIES if re.search(c.replace(" ", r"\s+"), line, re.I)]  # 1973: on its own line
                continue
            if COLUMNS_HEAD.match(line):
                rep_x, mode, under_head = last_left, None, True  # where "Representatives" begins
                continue
            if district is None:
                continue
            found = _entries(line)
            # under the heading, the senator and a representative whose party mark the reading lost: "F. T. "Limie"
            # Gibbings (D) Etta Mae Hutcheson" (1971 Session Laws p. 22): the name after the senator's mark is hers
            if under_head and len(found) == 1 and not homes and (marks := list(_PARTY_MARK.finditer(line))):
                tail = re.fullmatch(
                    r"\s*\*?\s*((?:[A-Z][a-z]+\.?|[A-Z]\.)(?:\s+(?:[A-Z][a-z]+\.?|[A-Z]\.|“[^”]+”))*\s+[A-Z][\w'’-]+)\s*\W?\s*",
                    line[marks[-1].end() :],
                )
                if tail and not re.search(r"\d|Arizona|\b(?:Box|Route|Street|Avenue|Ave|Road|Drive)\b", tail.group(1)):
                    found = [*found, (tail.group(1), "")]
            if found:
                under_head = False
            if homes:  # "(D) A. V. "Bill" Hardt 1089 E.Oak Globe, Arizona 85501": the address after the name
                found = [(re.split(r"\s+(?=\d|Box\b|Rt\b|Route\b|P\.\s?O\.)", n)[0].strip(" ,"), p) for n, p in found]
                city = _city(line)
                if city and not found and out and out[-1]["home"] is None and out[-1]["page"] == page_no:
                    out[-1]["home"] = city
            if len(found) >= 2:
                chambers = ["senate"] + ["house"] * (len(found) - 1)
            elif found:
                chambers = [mode or ("house" if rep_x is not None and last_left >= rep_x - 40 else "senate")]
            else:
                continue
            pending = []
            for (name, party), chamber in zip(found, chambers):
                rep = re.match(r"^Replacing\s+([A-Z][a-z]+\.?(?:\s+[A-Z]\.)*\s+[A-Z][\w'’-]+)\s+(?=[A-Z])", name)
                if rep:  # "*Replacing John C. Pritzlaff (Resigned)" under the senator, run on into the next column's member
                    name = name[rep.end() :]
                    senator = next((m for m in reversed(out) if m["chamber"] == "senate" and m["district"] == district), None)
                    if senator is not None and "replacing" not in (senator.get("note") or ""):
                        senator["note"] = "; ".join(filter(None, [senator.get("note"), f"replacing {rep.group(1)}"]))
                if any(m["name"] == name and m["chamber"] == chamber and m["district"] == district for m in out):
                    continue
                out.append(
                    {
                        "chamber": chamber,
                        "name": name,
                        "party": party,
                        "district": district,
                        "counties": list(counties),
                        "home": _city(line) if homes and len(found) == 1 else None,
                        "page": page_no,
                        **({"note": f"subdistrict {sub}"} if sub else {}),
                    }
                )
                if out[-1]["home"] is None and not homes:
                    pending.append(out[-1])
    return out


def _cities(line: str) -> list[str]:
    """Every town an address line names, left to right ("Mesa, Arizona 85203 Mesa, Arizona 85204"): the capitalised
    words before each ", Arizona"."""
    out = []
    for m in re.finditer(r"((?:[A-Z][a-z]+\.?\s+){0,2}[A-Z][a-z]+)\s*[,;]\s*Ariz", line):
        words = [w for w in m.group(1).split() if not _STREET.match(w)]
        # a town of two words begins with one of these ("Casa Grande", "Window Rock", "St. Johns"); before another
        # town the word is the street's ("E. Montebello Phoenix, Arizona")
        while len(words) > 1 and words[-2].rstrip(".") not in _TOWN_FIRST:
            words = words[1:]
        if words:
            out.append(" ".join(words))
    return out


_TOWN_FIRST = set(
    "Casa Window San Santa Sun Paradise Fort Apache Bullhead Lake Show Fountain Queen Sierra Pinetop Litchfield Arizona"
    " Bisbee Golden Valley Black Canyon Cave Del El Rio Saint St Grand Green New Peach Big Pine Little Chino Oracle"
    " Camp Gila Dennehotso Many Tuba Ganado Kayenta Chinle Holbrook".split()
)


def _job(job: tuple) -> tuple[str, int, dict]:
    node, page_no, ocr_root, pdf_root, tessdata_dir = job
    return node, page_no, cached_page(node, page_no, ocr_root=Path(ocr_root), pdf_root=Path(pdf_root), tessdata_dir=tessdata_dir)


VLM_READER = "glm-ocr"  # the vision-model reading of the roster pages, where one is cached (azlex_tools.ocr.vlm)


def vlm_page_text(text: str) -> str:
    """A vision-model reading of a roster page as the printed lines ``parse_line`` reads: a table row's cells joined
    ("12 | Maricopa, Pinal | Edwin W. Farnsworth | R | Gilbert"), the district put last where it comes first ("1 Karen
    Fann (R) Prescott", 2014), and a line whose party mark was lost ("Court, Steve (Mesa 18", 2010) given leaders, so
    it reads as a member with no party."""
    out = []
    for line in _split_pairs(_unlatex(text).splitlines()):
        line = re.sub(r"\s*\|\s*", " ", line).strip()
        line = re.sub(r"(?<=[a-z])([\"“])(?=[A-Z][^\"“”]{0,12}[\"”])", r" \1", line)  # 'Denise"Mitzi" Epstein' (2023)
        if m := re.match(r"^(\d{1,2})\.?\s+(.+?\([DRIL]\)\*?.*)$", line):  # "1. Steve Pierce (R) Prescott" (2016)
            line = f"{m.group(2)} {m.group(1)}"
        elif (
            m := re.match(r"^(\d{1,2})\s+([A-ZÀ-Þ][A-Za-zÀ-ÿ'’ -]+,\s?[A-Z][^\s,]*(?:\s[A-Z]\.)*)\s+([A-Z][a-z][^,]*)$", line)
        ) and not re.search(r"\s[RDIL]\s", line):
            # "10 CLODFELTER, Todd Tucson" (2018), "16 FARNSWORTH, David C. Mesa" (2020): the party mark lost; a table
            # row with no party, so the member below
            # it ("ENGEL, Kirsten D Tucson") is in district 10, not the 9 above
            line = f"{m.group(1)} {m.group(2)} ? {m.group(3)}"
        if "(" not in line and (
            m := re.match(
                r"^([A-Z][A-Za-z'’ -]+,\s?[A-Z][a-z]+(?:\s[A-Z]\.)?)\s+([A-Z][A-Za-z.]+(?:\s[A-Z][A-Za-z.]+){0,2})\s+(\d{1,2})$",
                line,
            )
        ):  # "Gorman, Pamela Anthem 6" (2005): printed without a party, so the leaders stand for it
            line = f"{m.group(1)} ____ {m.group(2)} {m.group(3)}"
        # not a party mark: "Apache, E. J. Whiting (Rep.)...St. Johns" (1929)
        line = re.sub(r"^([A-Z][A-Za-z'’ -]+,\s?[^()]+?)\s\((?=[A-Z][a-z])(?!(?:Dem|Rep|Ind|Lib)\b)", r"\1 ____ ", line)
        out.append(line)
    return "\n".join(out)


def _split_pairs(lines: list[str]) -> list[str]:
    """A table cell holding a district's two members, its second party and home on the row below ("13 | DUNN, Timothy
    M. OSBORNE, Joanne | R | Yuma |" then "R | Goodyear |", 2019-2021), as a row for each, the second without the
    district number as the page prints it (a numbered row opens the next district). The second name starts at
    the surname before the cell's second comma: words with two capitals running ("POWERS HANNLEY", "DeGRAZIA")."""
    out, i = [], 0
    while i < len(lines):
        line, i = lines[i], i + 1
        cells = [c.strip() for c in line.split("|") if c.strip()]
        # a page's first row run into the table's head, the district's second member carried from the page before:
        # "District | CountyYavapai,Yuma | MemberJoanne Osborne | PartyR | Home CityGoodyear" (2021)
        if (
            len(cells) == 5
            and cells[0] == "District"
            and all(c.startswith(h) and len(c) > len(h) for c, h in zip(cells[1:], ("County", "Member", "Party", "Home City")))
        ):
            out.append(f"{cells[2][6:]} | {cells[3][5:]} | {cells[4][9:]} |")
            continue
        j = next((k for k in range(i, len(lines)) if lines[k].strip()), len(lines))
        more = [c.strip() for c in lines[j].split("|") if c.strip()] if j < len(lines) else []
        names = cells[1] if len(cells) == 4 and re.fullmatch(r"\d{1,2}", cells[0]) and cells[1].count(",") == 2 else ""
        if names and len(more) == 2 and re.fullmatch(r"[RDIL]", more[0]):
            words = names[: names.rindex(",")].split()
            k = len(words)
            while k > 1 and re.search(r"[A-ZÀ-Þ]{2}", words[k - 1]):
                k -= 1
            if 1 < k < len(words) and "," in " ".join(words[:k]):
                first, second = " ".join(words[:k]), " ".join(words[k:]) + names[names.rindex(",") :]
                out += [f"{cells[0]} | {first} | {cells[2]} | {cells[3]} |", f"{second} | {more[0]} | {more[1]} |"]
                i = j + 1
                continue
        glued = _camel_pair(cells, more)
        if glued:
            out += glued
            i = i if re.fullmatch(r"[RDIL]{2,4}", cells[3]) else j + 1
            continue
        out.append(line)
    return out


_JOIN = re.compile(
    r"(?<!\bMc)(?<!\bMac)(?<!\bDe)(?<!\bDi)(?<!\bLa)(?<!\bLe)(?<!\bVan)(?<!O['’])(?<=[a-zà-ÿ.])(?=[A-ZÀ-Þ][a-zà-ÿ])"
)


def _camel_pair(cells: list[str], more: list[str]) -> list[str] | None:
    """2019's reading of a district's two members: "13 | Maricopa, Yavapai, Yuma | Timothy DunnJoanne Osborne | R |
    YumaGoodyear |" then "R |  |", or both parties in one cell ("RR", 2021), the names and homes run together where a
    lowercase letter meets a capital. A row
    for each, where the names and the homes each split once into two (a name of two words or more each side)."""
    if len(cells) != 5 or not re.fullmatch(r"\d{1,2}", cells[0]):
        return None
    if re.fullmatch(r"[RDIL]{2}", cells[3]):  # both parties in the one cell, no row below ("RR", 2021)
        parties = (cells[3][0], cells[3][1])
    elif re.fullmatch(r"[RDIL]{3,4}", cells[3]):  # misread ("DRDR" for D, D): the page OCR's party is taken
        parties = ("?", "?")
    elif re.fullmatch(r"[RDIL]", cells[3]) and len(more) == 1 and re.fullmatch(r"[RDIL]", more[0]):
        parties = (cells[3], more[0])
    else:
        return None
    names = [
        m.start()
        for m in _JOIN.finditer(cells[2])
        if len(cells[2][: m.start()].split()) >= 2 and len(cells[2][m.start() :].split()) >= 2
    ]
    homes = [m.start() for m in _JOIN.finditer(cells[4])]
    if len(names) != 1 or len(homes) != 1:
        return None
    n, h = names[0], homes[0]
    return [
        f"{cells[0]} | {cells[1]} | {cells[2][:n].strip()} | {parties[0]} | {cells[4][:h]} |",
        f"{cells[2][n:].strip()} | {parties[1]} | {cells[4][h:]} |",
    ]


def _unlatex(text: str) -> str:
    """A reading's math marks as print: "($R$)$^1$" (2000) is "(R)", "$^{*}$" a footnote star, "$^{2}$" dropped."""
    text = re.sub(r"\$\^\{?(\*+)\}?\$", r"\1", text)
    text = re.sub(r"\$\^\{?\w{1,3}\}?\$", "", text)
    return re.sub(r"\(\$([DRIL])\$\)", r"(\1)", text)


_FOOTNOTE = re.compile(r"^[^\w*\n]{0,3}(\*{1,6})(?!\*)\s*([A-Z][^*\n]{15,})$", re.M)
_STARRED_NAME = re.compile(
    r"([A-ZÀ-Þ][A-Za-zÀ-ÿ'’ -]+,\s?[^*\n|,]{1,30}?|[A-Z][a-zà-ÿ]+(?: [A-Z][\w.'’-]*){1,3}?)(\*{1,6})(?!\*)"
)


# names both readings got wrong, as the page image prints them (checked by eye, 2026-10-25); a name the book itself
# misprints ("Leski", 2009; "Bustmante", 2003) is kept as printed. Keyed by year and the name as read.
PRINTED_NAMES = {
    (1973, "Frank C. McFElhaney"): "Frank C. McElhaney",
    (1977, "Hareelson, Juanita"): "Harelson, Juanita",
    (2021, "Raquel Terdn"): "Raquel Terán",
    (2021, "César Chavez"): "César Chávez",
    (2022, "PINGERELELI, Beverly"): "PINGERELLI, Beverly",
}


# names the roster's reading got wrong that the person's own other rows and the State Library's list spell as the page
# image prints them (each page checked by eye, 2026-11-30): (session, chamber, the name as read) -> the name as
# printed. Applied when the index loads the roster (``index.index_people``), the row noting the reading ("OCR misread as
# Rlijah Allen"). Not a name the book itself prints otherwise: "A. C. Petterson" (1919, 38753 p. 836) and "Michelle
# Reagan" (2013, 21022 p. 12) are printed so, and kept.
READ_SLIPS = {
    ("21st-legislature-1st-regular-session", "house", "Rlijah Allen"): "Elijah Allen",  # 252936 p. 17
    ("21st-legislature-1st-regular-session", "house", "Clara S. Haber]"): "Clara S. Haberl",  # 252936 p. 17
    ("22nd-legislature-2nd-regular-session", "house", "Ruth I. Humt"): "Ruth I. Hunt",  # 252942 p. 20
    ("23rd-legislature-1st-regular-session", "house", "Lillhan Retzloff"): "Lillian Retzloff",  # 20930 p. 26
    ("25th-legislature-1st-special-session", "house", "Arnold Elias (D) ccccrinrceereeercereceeeceeeeenees"): "Arnold Elias",  # 252944 p. 11
    ("25th-legislature-1st-special-session", "senate", "Co Thelma Bollinger"): "Thelma Bollinger",  # 252944 p. 7
    ("25th-legislature-1st-special-session", "senate", "Co Evan Mecham"): "Evan Mecham",  # 252944 p. 7
    ("26th-legislature-2nd-regular-session", "senate", "Santa-Cruz R. G. Michelena"): "R. G. Michelena",  # 20938 p. 19
    ("27th-legislature-4th-special-session", "senate", "Co Darvil McBride"): "Darvil McBride",  # 20929 p. 7
}  # fmt: skip


# districts a roster page misprints, each checked on the page image (every reading of it, Tesseract, GLM-OCR and
# DeepSeek-OCR-2, gives the printed number): (session, chamber, the name as read, the district printed) -> (the
# district the member sat for, why). Applied when the index loads the roster (``index.index_people``), the row noting
# the misprint. Each is the member's district in the other session of the legislature and on the State Library's
# page, and the printed number leaves one district a member over its seats and another a member short.
DISTRICT_MISPRINTS: dict[tuple[str, str, str, int | None], tuple[int, str]] = {
    ("43rd-legislature-1st-regular-session", "house", "Gonzales, Sally Ann", 16): (
        10,
        'the roster (20950 p. 8) misprints district 16 ("Gonzales, Sally Ann (D) ... Tucson ... 16"); district 10 by'
        " the 1998 roster and the State Library's page, and the printed 16 gives District 16 three House members and"
        " District 10 one",
    ),
    ("47th-legislature-1st-regular-session", "house", "Allen, John M", 7): (
        11,
        'the roster (20995 p. 9) misprints district 7 ("Allen, John M. (R) ... Scottsdale ... 7"); district 11 by the'
        " 2006 roster and the State Library's page, and the printed 7 gives District 7 three House members and"
        " District 11 one",
    ),
}


def district_misprint(slug: str, chamber: str, name: str, district: int | None) -> tuple[int | None, str | None]:
    """A roster row's district put right where the page misprints it (``DISTRICT_MISPRINTS``), and a note saying so."""
    if (fix := DISTRICT_MISPRINTS.get((slug, chamber, name, district))) is not None:
        return fix
    return district, None


# names a human reviewer read on the page in the review server (``data/review/names/<item>.md``), where the page prints
# other than the index read: the rows ``scripts/review/names_apply.py`` writes, as READ_SLIPS with the reviewer's note
REVIEWED_SLIPS = Path("data/review/name_slips.tsv")
REVIEWED_COLUMNS = ("session", "chamber", "as_read", "printed", "note")
_reviewed: dict[Path, dict[tuple[str, str, str], tuple[str, str]]] = {}


def reviewed_slips(path: Path | None = None) -> dict[tuple[str, str, str], tuple[str, str]]:
    """``REVIEWED_SLIPS`` by row: (session, chamber, the name as read) -> (the name as printed, the note)."""
    path = path or REVIEWED_SLIPS
    if path not in _reviewed:
        out = {}
        if path.exists():
            lines = [x for x in path.read_text(encoding="utf-8").splitlines() if x and not x.startswith("#")]
            for r in csv.DictReader(lines, delimiter="\t", quoting=csv.QUOTE_NONE):
                out[(r["session"], r["chamber"], r["as_read"])] = (r["printed"], r["note"])
        _reviewed[path] = out
    return _reviewed[path]


def read_slip(slug: str, chamber: str, name: str) -> tuple[str, str | None]:
    """A roster row's name as the page prints it, and a note of the reading it puts right (``READ_SLIPS``, then the
    names a human reviewer read in the review server, ``REVIEWED_SLIPS``)."""
    printed = READ_SLIPS.get((slug, chamber, name))
    if printed:
        return printed, f"OCR misread as {name}"
    if reviewed := reviewed_slips().get((slug, chamber, name)):
        return reviewed
    return name, None


def footnote_notes(members: list[dict], texts: list[tuple[int, str]]) -> None:
    """A member starred on the page ("13 KERR, Sine* R Buckeye", 2018) takes the footnote with as many stars ("*Sworn in
    January 8, 2018 to replace Steve Montenegro who resigned December 15, 2017.") as its note, where it has none; the
    longest reading of the footnote among the texts of that page (the page OCR wraps it), a member's marks from the
    first text that gives them. A count two footnotes of one text share, or two members' marks, is left: the stars
    were miscounted ("****" twice, 2024)."""
    for page in {p for p, _ in texts}:
        notes: dict[str, str] = {}
        marks: dict[tuple[str, str], str] = {}
        doubtful: set[str] = set()
        for p, text in texts:
            if p != page:
                continue
            text = re.sub(r"[ \t]*\|[ \t]*", " ", text)  # a table's cells, its rows kept apart
            here: dict[str, str] = {}
            for m in _FOOTNOTE.finditer(text):
                stars, note = m.group(1), m.group(2).strip()
                if stars in here and here[stars][:12] != note[:12]:
                    doubtful.add(stars)
                here[stars] = note
                if len(note) > len(notes.get(stars, "")):
                    notes[stars] = note
            for m in _STARRED_NAME.finditer(text):
                marks.setdefault(_given_key(m.group(1)), m.group(2))
        counts = collections.Counter(marks.values())
        doubtful |= {stars for stars, n in counts.items() if n > 1}
        for m in members:
            stars = marks.get(_given_key(m["name"]))
            note = notes.get(stars, "") if stars is not None and stars not in doubtful else ""  # no stars: no note
            # not a note about the member's own departure ("to replace Senator Chester Crandell who died", 2014)
            replaced = re.search(r"replace\w*\s+((?:[A-Z][\w.]*\s+){1,4}?[A-Z][\w'’-]+)", note)
            if replaced and replaced.group(1).split()[0] in ("Senator", "Representative"):
                replaced = replaced.group(1).split(None, 1)[-1]
            elif replaced:
                replaced = replaced.group(1)
            if (
                m.get("page") == page
                and note
                and not m.get("note")
                and len(_surname(m["name"])) >= 3
                and not (replaced and _given_key(replaced) == _given_key(m["name"]))
            ):
                m["note"] = note


def _given_key(name: str) -> tuple[str, str]:
    """A name's surname and the first three letters of its given name: two Grays (Chuck, Linda, 2006) apart."""
    n = re.sub(r"[\"“”][^\"“”]*[\"“”]", " ", name)
    given = n.split(",", 1)[1] if "," in n else " ".join(n.split()[:-1])
    return _surname(name), re.sub(r"[^a-z]", "", given.lower())[:3]


def starred(text: str) -> set[str]:
    """The surnames a roster reading marks with a footnote star ("Andrea Dalessandro*", "Alice Crandell**"): members
    appointed or sworn in during the session."""
    return {_surname(m.group(1)) for m in re.finditer(r"([A-ZÀ-Þ](?:[^\W\d_]|['’ .-]){2,40}?)\*+", _unlatex(text))}  # "Muñoz**"


def merge_vlm(members: list[dict], seen: list[dict], year: int, stars: set[str] | None = None) -> tuple[list[dict], dict]:
    """The members as a vision-model reading of the pages gives them, member by member against the page OCR's: a
    member both readings hold takes the name, district, home and counties of the vision-model reading and the party
    of either (it can lose the mark, "Court, Steve (Mesa 18"); one only the vision model reads is added; one only the
    page OCR reads is dropped only where it looks like a misread of a member the vision model has ("Idein, Lori" for
    Klein), and is otherwise kept."""
    used: set[int] = set()
    out, stats = [], {"matched": 0, "vlm_only": 0, "ocr_only_kept": 0, "ocr_only_dropped": 0}
    stars = stars or set()
    # a member appointed during the session is printed, with a footnote star, on the line below the one replaced and
    # with no district of its own ("2 Linda Lopez (D) Tucson / Andrea Dalessandro* (D) Sahuarita", 2014): the district
    # above, where the list runs in district order on that page (never in an alphabetical list)
    for c in ("senate", "house"):
        rows = [v for v in seen if v["chamber"] == c]
        dist = [v["district"] for v in rows if v["district"] is not None]
        ordered = len(dist) >= 5 and sum(a <= b for a, b in zip(dist, dist[1:])) >= 0.9 * (len(dist) - 1)
        for prev, v in zip(rows, rows[1:]):
            if (
                ordered
                and v["district"] is None
                and prev["district"] is not None
                and prev["page"] == v["page"]
                and _surname(v["name"]) in stars
            ):
                v["district"], v["_inherited"] = prev["district"], True
    for v in seen + members:  # the footnote star is no part of the name ("*Ruiz", 1991; "Muñoz**")
        v["name"] = re.sub(r"^\s*\*+\s*|\s*\*+\s*$", "", v["name"]).strip()

    def fold(t: str) -> str:
        return unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()

    def tokens(name: str) -> list[str]:
        return [t for t in re.split(r"[^a-z]+", fold(name)) if len(t) >= 2]

    def alike(m: dict, v: dict) -> float:
        # whole words only ("orr" is not in "Borrelli"); the page OCR's name can run on into the leaders
        # ("Juan Carlos Escamilla....eoeeee", 2014), so any of its words may be the surname ("Muiioz" for Muñoz)
        sur = surname(v["name"])
        return max([1.0 if t == sur else _ratio(t, sur) for t in tokens(m["name"])] or [0.0])

    def surname(name: str) -> str:
        name = re.sub(r",?\s*\b(?:Jr|Sr|II|III|IV)\b\.?\s*$", "", name)  # "Thomas R. Shope, Jr"
        t = tokens(re.sub(r",.*$", "", name)) if "," in name else tokens(name)[-1:]
        return t[0] if "," in name and t else t[-1] if t else ""

    def run_together(v: dict) -> bool:
        # a table cell holding a district's two members ("Timothy DunnJoanne Osborne", "BOLDING, Reginald RODRIGUEZ,
        # Diego", "Reginald Bolding, Jr.Diego", 2019-2021): neither member's name. Two names joined with no space are
        # two members only where each side holds a member's surname ("Hull,JaneDee" is one)
        name = v["name"]
        if len(re.findall(r"\b[A-ZÀ-Þ'’-]{2,},", name)) >= 2 or re.search(r"\b(?:Jr|Sr|II|III|IV)\.?(?=[A-ZÀ-Þ][a-zà-ÿ])", name):
            return True
        surnames = {surname(m["name"]) for m in members if m["chamber"] == v["chamber"]} - {""}
        for j in re.finditer(r"(?<![A-Z][a-z])(?<!\bMac)(?<!\bVan)(?<=[a-zà-ÿ])(?=[A-ZÀ-Þ][a-zà-ÿ])", name):
            before, after = tokens(name[: j.start()]), tokens(name[j.start() :])
            if before and after and before[-1] in surnames and any(t in surnames for t in after):
                return True
        return False

    together = [v for v in seen if run_together(v)]
    seen = [v for v in seen if not any(v is t for t in together)]
    stats["run_together"] = len(together)
    for v in seen:
        cands = [(i, m) for i, m in enumerate(members) if i not in used and m["chamber"] == v["chamber"] and alike(m, v) >= 0.8]
        best = max(cands, key=lambda im: (alike(im[1], v), im[1]["district"] == v["district"]), default=None)
        if best is None:
            if len(tokens(v["name"])) < 2:  # a county or a heading read as a member ("Pinal", 2021)
                stats["vlm_only_ignored"] = stats.get("vlm_only_ignored", 0) + 1
                v["_ignored"] = True
                continue
            out.append({k: x for k, x in v.items() if not k.startswith("_")} | {"read_from": VLM_READER})
            stats["vlm_only"] += 1
            continue
        i, m = best
        used.add(i)
        district = (
            v["district"]
            if v["district"] is not None and not (v.get("_inherited") and m["district"] is not None)
            else m["district"]
        )
        v["_matched"] = True
        out.append(
            {
                **m,
                "name": v["name"],
                "district": district,
                "party": v["party"] or m["party"],
                "home": v["home"] or m["home"],
                # the reading's counties, but not where the reading's cell ends on a comma and holds only some of the
                # page OCR's: a cell the reading cut where it wraps ("13 Maricopa, Sine Kerr", 2019; the OCR's
                # "Maricopa, / Yavapai," and "Yuma" atop the next page)
                "counties": m["counties"]
                if v.get("_cell_open") and set(v["counties"]) < set(m["counties"])
                else v["counties"] or m["counties"],
                "note": m.get("note") or v.get("note"),
                "read_from": f"{VLM_READER} and page OCR",
                "_ocr_district": m["district"],
            }
        )
        stats["matched"] += 1
    for i, m in enumerate(members):
        if i in used:
            continue

        # a misread of a member the reading has (a similar surname in the same chamber) is dropped; anything else is a
        # member the reading lost, and is kept
        # a member the page OCR reads twice ("Loeeeeeeee Karen Fannie" below "Karen Fann", 2016) is dropped too; a
        # misread is of a line on the same page, in the same district where both give one ("Engel" is not "Weninger")
        def misread_of(v: dict) -> bool:
            if v["chamber"] != m["chamber"] or v.get("_ignored"):
                return False
            if v.get("_matched"):
                return alike(m, v) >= 0.8 and m["district"] in (None, v["district"])
            return (
                alike(m, v) >= 0.6
                and v["page"] == m["page"]
                and (None in (m["district"], v["district"]) or m["district"] == v["district"])
            )

        if any(misread_of(v) for v in seen) or (m["district"] is None and junk_name(m["name"])):
            stats["ocr_only_dropped"] += 1  # or a heading or leader read as a row ("Pockets, = 0", 2001)
        else:
            out.append(m)
            stats["ocr_only_kept"] += 1
    # a chamber with more members than seats: a member only the page OCR reads is a misread, not a member more, where
    # it looks like one the reading has ("OHallerar™, +; KL" 11 beside O'Halleran 1, 2001), or is in a district the
    # reading's members already fill and looks like one of them ("HUFFNAD, SLEVE" beside Huffman, 2003)
    if year >= 1967:
        for c, per in (("senate", 1), ("house", 2)):
            extra = sum(r["chamber"] == c for r in out) - SEATS[c]
            read = [r for r in out if r["chamber"] == c and "read_from" in r]
            for r in [r for r in out if r["chamber"] == c and "read_from" not in r][::-1]:
                if extra <= 0:
                    break
                there = [x for x in read if x["district"] == r["district"]]
                if any(
                    v["chamber"] == c
                    and not v.get("_ignored")
                    and _ratio(surname(r["name"]), surname(v["name"])) >= (0.8 if v.get("_matched") else 0.6)
                    for v in seen
                ) or (
                    len(there) >= per
                    and (
                        any(_ratio(surname(r["name"]), surname(x["name"])) >= 0.5 for x in there)
                        # or no name at all: "oor Tim" for Weiers, "alt, = 22 72" for Avelar (2001)
                        or re.search(r"^[a-z]|[\d=]", r["name"]) is not None
                        # or a misread of a member seated elsewhere: "HUFFNAD, SLEVE" for Huffman (26), in 11 (2003)
                        or any(
                            x is not r and _ratio(surname(r["name"]), surname(x["name"])) >= 0.7
                            for x in out
                            if x["chamber"] == c and "read_from" in x
                        )
                    )
                ):
                    out.remove(r)
                    extra -= 1
                    stats["ocr_only_kept"] -= 1
                    stats["ocr_only_dropped"] += 1
    # where the readings give a member different districts, the page OCR's where the reading's would seat more members
    # in a district than it has and the page OCR's would not (a reading's district can run on from the row above)
    if year >= 1967:
        for c, per in (("senate", 1), ("house", 2)):
            count = collections.Counter(r["district"] for r in out if r["chamber"] == c)
            for r in out:
                alt = r.get("_ocr_district")
                if (
                    r["chamber"] == c
                    and alt is not None
                    and r["district"] is not None
                    and alt != r["district"]
                    and count[r["district"]] > per
                    and count[alt] < per
                ):
                    count[r["district"]] -= 1
                    count[alt] += 1
                    r["district"] = alt
                    stats["district_from_ocr"] = stats.get("district_from_ocr", 0) + 1
    for r in out:
        r.pop("_ocr_district", None)
    return out, stats


AGREED_READERS = ("glm-ocr", "deepseek-ocr-2")  # 1923-1966: a name changes only where both read it alike


def agreed_names(members: list[dict], readings: list[list[dict]], by_district: bool = False) -> dict:
    """The names of the county-headed rosters (1923-1966) as two vision-model readings of the pages both give them,
    where they differ from the page OCR's ("Dzn Angius" for Dan, "Jim HOEY", "LeeF.Dover"). A reading's member is
    this member's only where each is the other's closest name in the chamber (two Williamses read "L. 8S." and
    "8.0." are not both L. S.) and their counties agree where both give one. A reading never adds or drops a member,
    and the page's quotes are kept ("“Tay”"). A member with no home takes the town both give (1967-1974, whose page
    OCR runs the two columns' addresses together). ``by_district``: a member is matched within its district too, not
    only its chamber, where a reading's column labels are unreliable ("Senator: Representatives:" on one line, 1972);
    the chamber stays the page OCR's. Returns the names changed and the homes added."""

    def letters(name: str) -> str:
        return re.sub(r"[^a-z]", "", name.lower())

    def closest(m: dict, rows: list[dict]) -> dict | None:
        rows = [v for v in rows if v["chamber"] == m["chamber"] or (by_district and v["district"] == m["district"])]
        return max(rows, key=lambda v: _ratio(letters(v["name"]), letters(m["name"])), default=None)

    def partner(m: dict, rows: list[dict]) -> dict | None:
        v = closest(m, rows)
        if v is None or _ratio(letters(v["name"]), letters(m["name"])) < 0.75 or closest(v, members) is not m:
            return None
        if by_district:  # the district places the member; a reading's counties can belong to the heading above
            return v  # ("Fred Koory, Jr" of district 8 under Pima's, 1970)
        return v if not (m["counties"] and v["counties"]) or set(m["counties"]) & set(v["counties"]) else None

    changed, homes, filled, parties = 0, 0, 0, 0
    for m in members:
        got = [partner(m, rows) for rows in readings]
        if None in got:
            continue
        got = cast(list[dict], got)
        marks = {v.get("party") for v in got}
        if m.pop("party_garbled", None) and len(marks) == 1 and None not in marks:
            m["party"] = marks.pop()  # a mark the page OCR garbled ("Ruth Peck (RB)"), as both readings give it
            parties += 1
        towns = {v.get("home") for v in got}
        if not m.get("home") and len(towns) == 1 and None not in towns:
            m["home"] = towns.pop()
            homes += 1
        counties = {tuple(v.get("counties") or ()) for v in got}
        if not m.get("counties") and len(counties) == 1 and () not in counties:
            m["counties"] = list(counties.pop())  # "Mohave, Kean St. Charles" (1929), the county run into the name
            filled += 1
        names = {re.sub(r"\s+", " ", v["name"]).strip() for v in got}
        if len(names) != 1:
            continue
        name = names.pop()
        if name.count("(") != name.count(")") or name.count('"') % 2 or len(name.split()) < 2:
            continue  # "R. T. Bob) Jones": both lost the bracket
        if re.search(r"[\d:;]", name) or unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode() == m["name"]:
            continue  # "J: J. Glancy"; an accent the page OCR has not ("Chávez")
        if "“" in m["name"]:
            name = re.sub(r'"([^"]*)"', r"“\1”", name)
        if "’" in m["name"]:
            name = name.replace("'", "’")
        if name != m["name"]:
            m["name"] = name
            changed += 1
    if by_district:
        # a home is the address under the name, wherever a reading seats it: 1970's subdistricts of Maricopa ("8-A"
        # to "8-M") come out under the wrong label or column in both readings, so a member with no home takes the
        # town both give for exactly its name (one row each)
        for m in members:
            if m.get("home"):
                continue
            got = [[v for v in rows if letters(v["name"]) == letters(m["name"])] for rows in readings]
            if all(len(g) == 1 for g in got) and sum(letters(x["name"]) == letters(m["name"]) for x in members) == 1:
                towns = {g[0].get("home") for g in got}
                if len(towns) == 1 and None not in towns:
                    m["home"] = towns.pop()
                    homes += 1
    return {"names_agreed": changed, "homes_agreed": homes, "counties_agreed": filled} | (
        {"parties_agreed": parties} if parties else {}
    )


def other_parties(members: list[dict], rows: list[dict]) -> int:
    """A member with no party takes the mark of the other reader's row with the same name (letters only) in the same
    chamber and district, where exactly one such row has one. Returns the parties added."""

    def letters(name: str) -> str:
        return re.sub(r"[^a-z]", "", unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower())

    added = 0
    for m in members:
        if m.get("party") or m.get("district") is None:
            continue
        marks = {
            v["party"]
            for v in rows
            if v.get("party")
            and (v["chamber"], v["district"]) == (m["chamber"], m["district"])
            and letters(v["name"]) == letters(m["name"])
        }
        if len(marks) == 1:
            m["party"] = marks.pop()
            m["note"] = "; ".join(filter(None, [m.get("note"), f"party from {AGREED_READERS[1]}'s reading"]))
            added += 1
    return added


def _reading_names(text: str) -> list[str]:
    """The name at the head of each line of a reading of a district list, with or without its party mark: the label
    and the address after it dropped ("Senator: Sandra D. O'Connor 3651 E.Denton Lane ..." is Sandra D. O'Connor)."""
    out = []
    for line in vlm_page_text(text).splitlines():
        line = re.sub(r"^\W*(?:Senators?|Representatives?)\W*", "", line.strip())
        line = re.sub(r"^\([A-Z]\)\s*", "", line)
        if re.match(r"^[^(\d]*,\s*Ariz", line):
            continue  # the town line ("Paradise Valley, Arizona 85253")
        name = re.split(r"\s*\([A-Z]\)|\s+(?=\d|Box\b|Rt\b|Route\b|P\.\s?O\.)|,", line)[0].strip(" *")
        if re.fullmatch(r"[A-Z][\w.'’“”\"() -]+ [A-Z][\w'’-]+", name) and not DISTRICT_HEAD.match(name):
            out.append(name)
    return out


def split_run_together(members: list[dict], readings: list[str]) -> int:
    """A district list's two members on one line of the page OCR, run together where the first lost its party mark
    as printed ("Sandra D. O'Connor Ruth Adams (R)", 1971), as two: where every reading gives two names, one line
    after the other, whose letters are the member's. The first is the district's senator where it has none. Returns
    the members split."""

    def letters(name: str) -> str:
        return re.sub(r"[^a-z]", "", name.lower())

    pairs = [list(zip(names, names[1:])) for names in map(_reading_names, readings)]
    split = 0
    for m in list(members):
        got = [next(((a, b) for a, b in ps if letters(a) + letters(b) == letters(m["name"])), None) for ps in pairs]
        if not got or None in got or len(set(got)) != 1:
            continue
        first, second = cast(tuple[str, str], got[0])
        senate = any(x["chamber"] == "senate" and x["district"] == m["district"] for x in members)
        i = members.index(m)
        members[i : i + 1] = [
            {**m, "name": first, "party": None, "chamber": m["chamber"] if senate else "senate"},
            {**m, "name": second},
        ]
        split += 1
    return split


def rejoin_wrapped(members: list[dict], readings: list[str]) -> int:
    """A senator's name printed on two lines ("Christopher T. “Chris”" over "Johnson (R)", 1967), whose first line the
    page OCR runs into the representative beside it ("Christopher T. “Chris” Rex J. Farley (R)") and whose second it
    reads as a member of its own ("Johnson"): put back together where a reading gives both names whole, and the
    letters of the two rows are exactly theirs. The senator goes to the senate where the district (or subdistrict)
    has none. Returns the members rejoined."""

    def letters(name: str) -> str:
        return re.sub(r"[^a-z]", "", name.lower())

    names = {letters(n): n for text in readings for n in _reading_names(text)}
    rejoined = 0
    for tail in [m for m in members if re.fullmatch(r"[A-Z][a-z'’-]+", m["name"])]:
        seat = (tail["district"], tail.get("note"), tail["page"])
        for m in members:
            if m is tail or (m["district"], m.get("note"), m["page"]) != seat:
                continue
            ends = [n for k, n in names.items() if k and letters(m["name"]).endswith(k) and len(k) < len(letters(m["name"]))]
            for whole in ends:
                head = letters(m["name"])[: -len(letters(whole))]
                if head + letters(tail["name"]) not in names:
                    continue
                words = m["name"].split()
                first = next(i for i in range(1, len(words)) if letters(" ".join(words[i:])) == letters(whole))
                tail["name"], m["name"] = f"{' '.join(words[:first])} {tail['name']}", " ".join(words[first:])
                same = [x for x in members if x["chamber"] == "senate" and (x["district"], x.get("note")) == seat[:2]]
                if not same:
                    tail["chamber"] = "senate"
                rejoined += 1
                break
            else:
                continue
            break
    return rejoined


def titled(text: str, ocr: dict | str) -> str:
    """A reading of a roster page with the chamber's title line of the page OCR put first, where the reading has none:
    DeepSeek-OCR-2 leaves out "MEMBERS OF THE HOUSE NINETEENTH LEGISLATURE" (1949), and without it no member is
    read."""
    if any(chamber_of(line) for line in text.splitlines()):
        return text
    lines = ocr.splitlines() if isinstance(ocr, str) else [x[2] for x in ocr["lines"]]
    head = next((line for line in lines if chamber_of(line)), None)
    return f"{head}\n{text}" if head else text


def session_members(
    session_dir: Path,
    ex: ProcessPoolExecutor,
    *,
    ocr_root: Path = OCR_ROOT,
    pdf_root: Path = PDF_ROOT,
    tessdata_dir: Path | str | None = TESSDATA,
    vlm_root: Path = vlm.VLM_ROOT,
) -> tuple[list[dict], list[str], list[dict], dict | None] | None:
    """The members a session's volumes list (from the first volume that lists any), the pages read, the officers
    who are not members (the members' own offices are set on them as ``role``), and how a vision-model reading of
    the pages was merged in (``merge_vlm``), where every roster page has one."""
    leg = re.match(r"(\d+)(?:st|nd|rd|th)-legislature", session_dir.name)
    for vol in sorted(session_dir.glob("session-laws*")):
        pages = roster_pages(vol, legislature=int(leg.group(1)) if leg else None)
        if not pages:
            continue
        texts = list(ex.map(_job, [(n, p, str(ocr_root), str(pdf_root), tessdata_dir) for n, p in pages]))
        leaders: list[dict] = []
        members = parse_pages([(p, t) for _, p, t in texts], leaders)
        if members:
            plain = [(p, frontmatter.read(pages_dir(vol) / f"p{p:04d}.md")[1]) for _, p in pages]
            year = int(session_dir.parent.name)
            merge_page_reading(members, parse_pages(plain, []), year)
            second = None
            read = [(p, vlm.readings(n, p, root=vlm_root).get((VLM_READER, None))) for n, p in pages]
            if year >= 1967 and all(r is not None for _, r in read):
                read = cast(list[tuple[int, tuple[dict, str]]], read)
                stars = set().union(*(starred(r[1]) for _, r in read))
                read_leaders: list[dict] = []
                members, second = merge_vlm(
                    members, parse_pages([(p, vlm_page_text(r[1])) for p, r in read], read_leaders), year, stars
                )
                # an office the page OCR lost to the leaders ("IKATEN FANN. copiimm... IP IESIORNL", 2020) is taken
                # from the reading's line ("Karen Fann...President"), and a name both read alike in the reading's
                # spelling ("Jor Kubacki", "Joe Kubacki"); so is a staff officer's name, and a member's office the
                # reading gives a member the page OCR's garbled name does not match ("LRRUEE LEO DESI" as Majority
                # Whip, 2024: Teresa Martinez)
                for ld in read_leaders:
                    # a handover ("(effective November 10, 2011)...STEVE PIERCE") is its own entry beside the office's
                    # first holder, not the same one (2011: the page OCR lost "President...RUSSELL PEARCE")
                    same = [
                        x
                        for x in leaders
                        if (x["chamber"], x["role"]) == (ld["chamber"], ld["role"])
                        and bool(x.get("effective")) == bool(ld.get("effective"))
                    ]
                    if not same:
                        leaders.append(ld)
                    elif (
                        not ld.get("effective")
                        and _role_holders(members, ld)
                        and _role_holders(members, same[0])
                        and not {m["name"] for m in _role_holders(members, ld)}
                        & {m["name"] for m in _role_holders(members, same[0])}
                    ):
                        # both name members, different ones: the reading's line ("President...RUSSELL PEARCE", 2011),
                        # which the vision readers read whole where the page OCR ran two lines together
                        same[0]["name"] = ld["name"]
                    elif (
                        _ratio(same[0]["name"], ld["name"]) >= 0.6
                        or (
                            ld["role"] in OFFICERS
                            and len(ld["name"].split()) >= 2
                            and not re.search(r"\b(?:Assistant|Deputy|Chief|Clerk|Secretary|Sergeant)\b", ld["name"], re.I)
                        )
                        or (_role_holders(members, ld) and not _role_holders(members, same[0]))
                    ):
                        same[0]["name"] = ld["name"]
                        for k in ("effective", "successor_line"):  # a handover's date goes with its names
                            if ld.get(k):
                                same[0][k] = ld[k]
                second = {"reader": VLM_READER, "revision": read[0][1][0].get("revision"), **second}
                # a party mark the page OCR and this reading both lost ("Rios, Rebecca (Apache Junction", 2007) is the
                # other reader's, for the same name in the same district ("Rios, Rebecca (D)")
                other = [vlm.readings(n, p, root=vlm_root).get((AGREED_READERS[1], None)) for n, p in pages]
                if any(m.get("party") is None for m in members) and all(x is not None for x in other):
                    other = cast(list[tuple[dict, str]], other)
                    second["party_from_other"] = other_parties(
                        members, parse_pages([(p, vlm_page_text(x[1])) for (_, p), x in zip(pages, other)], [])
                    )
            elif year < 1967:
                both = [[(p, vlm.readings(n, p, root=vlm_root).get((r, None))) for n, p in pages] for r in AGREED_READERS]
                if all(x is not None for got in both for _, x in got):
                    both = cast(list[list[tuple[int, tuple[dict, str]]]], both)
                    ocr = {p: t for _, p, t in texts}
                    agreed = agreed_names(
                        members,
                        [parse_pages([(p, titled(vlm_page_text(x[1]), ocr[p])) for p, x in got], []) for got in both],
                    )
                    second = {"reader": "+".join(sorted(AGREED_READERS)), **agreed}
            footnote_notes(members, [(p, r[1]) for p, r in read if r is not None] + plain)  # the reading's marks first
            for m in members:
                m.pop("party_garbled", None)
                m.pop("_cell_open", None)
                m["name"] = tidy_name(m["name"])
                title_in_name(m)
            return members, [f"{n} p{p}" for n, p in pages], assign_roles(members, leaders), second
    for vol in sorted(session_dir.glob("session-laws*")):  # 1967-1974: the members by district, in two columns
        pages = district_pages(vol)
        if not pages:
            continue
        texts = list(ex.map(_job, [(n, p, str(ocr_root), str(pdf_root), tessdata_dir) for n, p in pages]))
        members = parse_district_pages([(p, t) for _, p, t in texts])
        if members:
            second = None
            both = [[vlm.readings(n, p, root=vlm_root).get((r, None)) for n, p in pages] for r in AGREED_READERS]
            if all(x is not None for got in both for x in got):
                both = cast(list[list[tuple[dict, str]]], both)
                # a reading's columns come labelled ("Senators", "Representatives"), each name on a line of its own
                read = [
                    parse_district_pages(
                        [
                            (p, {"lines": [[0, 0, line, 0, 0] for line in vlm_page_text(x[1]).splitlines()]})
                            for (_, p), x in zip(pages, got)
                        ],
                        homes=True,
                    )
                    for got in both
                ]
                split = split_run_together(members, ["\n".join(x[1] for x in got) for got in both])
                rejoined = rejoin_wrapped(members, ["\n".join(x[1] for x in got) for got in both])
                second = {"reader": "+".join(sorted(AGREED_READERS)), **agreed_names(members, read, by_district=True)}
                if split:
                    second["split"] = split
                if rejoined:
                    second["rejoined"] = rejoined
            for m in members:
                m["name"] = tidy_name(m["name"])
                town = m.pop("_town", None)
                if not m.get("home") and town:
                    m["home"] = town
            return members, [f"{n} p{p}" for n, p in pages], [], second
    return None


def _ratio(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


def merge_page_reading(members: list[dict], plain: list[dict], year: int) -> int:
    """The single-block re-read keeps the district column but loses a member whose party mark it garbles ("Allen,
    Carolyn S. 17.9", 2007), and can read one district number down a whole column (2007's senators "11"). The page's
    own OCR, parsed the same way, mostly has every name and party but few districts. Where a chamber is short of its
    seats the page's members it lacks are added (in the page's order, after the member above them); a member's
    missing party is taken from the page, and so is a district the chamber holds too many of. Returns the changes."""
    if year < 1967:
        return 0
    changed = 0
    for chamber, seats in SEATS.items():
        mine = [m for m in members if m["chamber"] == chamber]
        theirs = [m for m in plain if m["chamber"] == chamber]
        if not mine or not theirs:
            continue
        per = seats // 30

        def match(p):
            sur = _surname(p["name"])
            best = max(mine, key=lambda m: _ratio(m["name"], p["name"]) + (_surname(m["name"]) == sur))
            return best if (_surname(best["name"]) == sur and sur) or _ratio(best["name"], p["name"]) >= 0.8 else None

        counts = collections.Counter(m["district"] for m in mine if m["district"] is not None)
        suspect = {d for d, n in counts.items() if n > per}  # every member read with it, not just the extra ones
        prev = None
        for p in theirs:
            m = match(p)
            if m is None:
                if (
                    len(mine) < seats
                    and p.get("party")
                    and re.fullmatch(r"[A-Z][A-Za-z'’ .-]+,\s?[A-Z][A-Za-z.\"“” ]+", p["name"])
                ):
                    new = {**p, "district": p["district"] if p.get("district") and counts[p["district"]] < per else None}
                    new["note"] = "; ".join(filter(None, [p.get("note"), "from the page's own OCR; the re-read missed this row"]))
                    at = members.index(prev) + 1 if prev is not None else members.index(mine[0])
                    members.insert(at, new)
                    mine.append(new)
                    if new["district"]:
                        counts[new["district"]] += 1
                    prev, changed = new, changed + 1
                continue
            prev = m
            if not m.get("party") and p.get("party"):
                m["party"], changed = p["party"], changed + 1
                m["note"] = "; ".join(filter(None, [m.get("note"), "party from the page's own OCR"]))
            d = p.get("district")
            if d and d != m["district"] and (m["district"] is None or m["district"] in suspect) and counts[d] < per:
                if m["district"] is not None:
                    counts[m["district"]] -= 1
                m["note"] = "; ".join(
                    filter(
                        None,
                        [
                            m.get("note"),
                            f"district from the page's own OCR (re-read {m['district']})"
                            if m["district"] is not None
                            else "district from the page's own OCR",
                        ],
                    )
                )
                m["district"], changed = d, changed + 1
                counts[d] += 1
    return changed


def align_to_sibling(members: list[dict], sibling: list[dict]) -> int:
    """2014 and 2016 print the district before the name and the OCR reads the dot leaders on both sides of it as
    words ("Svrininen Kelli Ward", "Hoc AL Melvin", "2 ccoecseveenene Andrea Dalessandro ccccvcceceee"), so no
    district is read. A legislature's districts are the same in both its sessions: each member is matched to the
    other session's member whose name is a run of the printed words (best match first, each used once), and takes
    that member's district and counties; the name stays the printed words. A member found in neither (one appointed
    in the second year, marked "*" in print) keeps the printed words without the leaders and the district of the
    member above. Returns how many were matched."""
    for m in members:  # a leader run glued to the name: "Lela Alston.eecccceicccnceinenceees"
        m["name"] = re.sub(r"(?<=[A-Za-z])[.,]+[a-z]{3,}\S*", "", m["name"])
    scored = []
    for i, m in enumerate(members):
        words = [w.strip(".,;:*|") for w in m["name"].split()]
        for j, s in enumerate(sibling):
            if s["chamber"] != m["chamber"] or s.get("district") is None:
                continue
            full = [w.strip(".,") for w in s["name"].split() if w.strip(".,")]
            # the whole name, and its first and last words ("Carlyle W. Begay" printed "Carlyle Begay", the 2015
            # roster's "Cruz John Ackerley" a county run into "John Ackerley")
            for want in dict.fromkeys(tuple(x) for x in (full, full[:1] + full[-1:], full[-2:]) if len(x) >= 2):
                for k in range(len(words) - len(want) + 1):
                    window = words[k : k + len(want)]
                    score = sum(_ratio(a, b) for a, b in zip(window, want)) / len(want) - 0.01 * (len(want) < len(full))
                    if score >= 0.8:
                        scored.append((score, i, j, " ".join(window)))
    used_m, used_s = set(), set()
    for score, i, j, printed in sorted(scored, key=lambda t: -t[0]):
        if i in used_m or j in used_s:
            continue
        used_m.add(i)
        used_s.add(j)
        members[i].update(
            name=printed,
            district=sibling[j]["district"],
            counties=members[i].get("counties") or list(sibling[j].get("counties") or []),
        )
    for i, m in enumerate(members):
        if i not in used_m:
            m["_starred"] = "*" in m["name"]
            words = [w for w in m["name"].replace("*", " ").split() if not _leader_word(w) and re.search(r"[A-Za-z]{2}", w)]
            m["name"] = " ".join(words) or m["name"]
    for chamber, seats in (("senate", 1), ("house", 2)):
        _fill_in_order([m for i, m in enumerate(members) if m["chamber"] == chamber], seats, {id(members[i]) for i in used_m})
    for m in members:
        m.pop("_starred", None)
    return len(used_m)


def _fill_in_order(rows: list[dict], seats: int, known: set[int]) -> None:
    """The districts of a chamber's unmatched members from the list's order: districts count up, ``seats`` members
    each, and a member marked "*" (appointed to a seat) follows the one replaced. A run of unmatched members between
    two known districts is filled only when it fits the open seats exactly; a starred member takes the district of
    the member above."""
    count: dict[int, int] = collections.Counter(m["district"] for m in rows if id(m) in known)
    i = 0
    while i < len(rows):
        if id(rows[i]) in known:
            i += 1
            continue
        j = i
        while j < len(rows) and id(rows[j]) not in known:
            j += 1
        run = rows[i:j]
        d = rows[i - 1]["district"] if i > 0 else 0
        n = rows[j]["district"] if j < len(rows) else None
        plain = [m for m in run if not m["_starred"]]
        before = (seats - count[d] if d else 0) + seats * ((n or d + 1) - d - 1)
        if d is not None and n is not None and len(plain) == before:
            cur = d
            for m in run:
                if not m["_starred"]:
                    if not cur or count[cur] >= seats:
                        cur += 1
                    count[cur] += 1
                m["district"] = cur or None
        elif d and n is not None and before == 0 and len(plain) <= seats - count[n]:
            for m in run:  # the next district's own members, read before its matched one
                m["district"] = n
                count[n] += 0 if m["_starred"] else 1
        elif d and n is not None and before == 0 and count[n] >= seats:
            for m in run:  # no seat open: members appointed to the seat above, their star unread
                m["district"] = d
        elif d:
            for m in run:
                if m["_starred"] and m is run[0]:
                    m["district"] = d
        i = j
    if seats == 1:  # one senator a district: "13, 13, 15" is a district the other session read wrong
        for a, b, c in zip(rows, rows[1:], rows[2:]):
            if a["district"] and a["district"] == b["district"] and c["district"] == a["district"] + 2 and not b.get("_starred"):
                b["district"], b["counties"] = a["district"] + 1, []


def sibling_session(session_dir: Path) -> Path | None:
    """The other regular session of the same legislature with a ``members.md`` that has districts."""
    leg = session_dir.name.split("-legislature-")[0]
    for d in sorted(session_dir.parent.parent.glob(f"*/{leg}-legislature-*-regular-session")):
        f = d / OUT_NAME
        if d != session_dir and f.exists() and any(m.get("district") is not None for m in load_session(f)):
            return f
    return None


def name_county(name: str) -> str:
    """The first word of a name, as a county's name would be compared: accents and the comma dropped, lower case."""
    import unicodedata

    return unicodedata.normalize("NFKD", name.partition(" ")[0]).encode("ascii", "ignore").decode().strip(",").lower()


def without_county(name: str) -> str:
    """A name the county column ran into, its accent misread ("Mariçopa Jennifer Pawlik", 2019): the name alone."""
    first, _, rest = name.partition(" ")
    plain = name_county(name)
    # "Graham" is a given name too: a county only before its comma ("Graham, Jos. H. Lines", 1925)
    if len(rest.split()) >= 2 and plain in {c.lower() for c in COUNTIES if " " not in c}:
        if plain != "graham" or first.endswith(","):
            return rest
    return name


def render_session(
    session_dir: Path, members: list[dict], pages: list[str], officers: list[dict] | None = None, second: dict | None = None
) -> str:
    by = {c: [m for m in members if m["chamber"] == c] for c in ("senate", "house")}
    fm = {
        "kind": "members",
        "session": session_dir.name,
        "year": int(session_dir.parent.name),
        "version": VERSION,
        "source_pages": pages,
        "senate": len(by["senate"]),
        "house": len(by["house"]),
        "with_district": sum(1 for m in members if m["district"] is not None),
    }
    if second and "names_agreed" in second:
        fm["second_reading"] = second["reader"]
        fm["second_reading_counts"] = (
            f"names both readings give {second['names_agreed']}"
            + (f", homes {second['homes_agreed']}" if second.get("homes_agreed") else "")
            + (f", counties {second['counties_agreed']}" if second.get("counties_agreed") else "")
            + (f", garbled party marks {second['parties_agreed']}" if second.get("parties_agreed") else "")
            + (f", run-together lines split {second['split']}" if second.get("split") else "")
            + (f", wrapped names rejoined {second['rejoined']}" if second.get("rejoined") else "")
        )
    elif second:
        fm["second_reading"] = second["reader"]
        fm["second_reading_revision"] = second.get("revision")
        fm["second_reading_counts"] = (
            f"matched {second['matched']}, vision model only {second['vlm_only']}, page OCR only "
            f"kept {second['ocr_only_kept']}, dropped {second['ocr_only_dropped']}"
            + (f", run-together names ignored {second['run_together']}" if second.get("run_together") else "")
            + (f", district from page OCR {second['district_from_ocr']}" if second.get("district_from_ocr") else "")
            + (f", party from {AGREED_READERS[1]} {second['party_from_other']}" if second.get("party_from_other") else "")
        )
    lines = [
        frontmatter.dump(fm),
        "The members of the Senate and the House of Representatives as the session's Session Laws list them, read "
        "again from the page images (`azlex_tools.people.rosters`). Names are as printed and as read: check a name against "
        "the page before relying on its spelling.",
        "",
    ]
    if second and "names_agreed" in second:
        lines += [
            "The pages were also read by two vision models (glm-ocr, deepseek-ocr-2); a name is theirs where both "
            "give it alike and it differs from the page OCR's, and a missing home or county is the one both give "
            "(`second_reading_counts`).",
            "",
        ]
    elif second:
        lines += [
            f"The pages were also read by a vision model ({second['reader']}), whose names and districts are used where "
            "both readings hold a member, with the party of either (`second_reading` counts them).",
            "",
        ]
    for c in ("senate", "house"):
        if not by[c]:
            continue
        lines += [
            f"## {'Senate' if c == 'senate' else 'House of Representatives'}",
            "",
            "| name | party | district | counties | home | page | note | role |",
            "|---|---|---:|---|---|---:|---|---|",
        ]
        for m in by[c]:
            lines.append(
                f"| {m['name']} | {m['party'] or ''} | {m['district'] if m['district'] is not None else ''} | "
                f"{', '.join(dict.fromkeys(m['counties']))} | {m['home'] or ''} | {m['page']} | {m.get('note') or ''} | "
                f"{m.get('role') or ''} |"
            )
        lines.append("")
    if officers:
        lines += [
            "## Officers",
            "",
            "Officers the volume names who are not among the members read (the chambers' staff, "
            "or a member whose name was not matched).",
            "",
            "| chamber | role | name | page |",
            "|---|---|---|---:|",
        ]
        for o in officers:
            lines.append(f"| {o['chamber'] or ''} | {o['role']} | {o['name']} | {o['page']} |")
        lines.append("")
    return "\n".join(lines)


_ROW = re.compile(
    r"^\|\s*([^|]+?)\s*\|\s*([RDIL]?)\s*\|\s*(\d*)\s*\|\s*([^|]*?)\s*\|\s*([^|]*?)\s*\|\s*(\d*)\s*\|\s*([^|]*?)\s*\|(?:\s*([^|]*?)\s*\|)?$"
)
_OFFICER_ROW = re.compile(r"^\|\s*(senate|house)?\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*(\d+)\s*\|$")


_LINE_NUMBER = re.compile(r"^\d{1,3}\s*[.:]\s*(?=['‘’\"“]?[A-Z0-9])")


def roster_name(name: str) -> str:
    """A roster name with the OCR's line number taken off ("33: Champe Raftery", "28. RuthPeck"): an initial read as
    a zero is an O ("8.0. Williams": O. Williams), a speck before the name goes, and a name the number ran into a
    single word is split where a capital follows a small letter, not inside Mc, Mac or De ("RuthPeck": Ruth Peck)."""
    rest = _LINE_NUMBER.sub("", name, count=1)
    if rest == name:
        return name
    rest = re.sub(r"^0\.(?=\s?[A-Z])", "O.", rest).lstrip("'‘’\"“ ")
    if " " not in rest:
        rest = re.sub(r"(?<!\bMc)(?<!\bMac)(?<!\bDe)(?<=[a-z])(?=[A-Z][a-z])", " ", rest)
    return rest.strip()


# what a roster's footnote mark means, as the page's own key prints it (each page read 2026-11-30): (session, mark) ->
# the key's words
MARK_KEYS = {
    ("10th-legislature-1st-regular-session", "*"): "deceased",  # 20970 p. 50: "* Deceased." "** Appointed."
    ("20th-legislature-1st-special-session", "*"): "deceased",  # 252933 p. 18: "*Deceased", Rosalio Ronquillo appointed
    ("21st-legislature-1st-regular-session", "*"): "deceased",  # 252936 p. 17: "*Deceased; William S. Porter"
}


def mark_note(slug: str, mark: str) -> str:
    """A member's note for a footnote mark beside the name: what the page's key says it means ("marked * on the
    roster: deceased"), else that the page does not say. A key's word printed before a name ("*Deceased; William S.
    Porter", 1953) is the earlier member's, the successor printed in their place."""
    word = re.sub(r"^\*+\s*", "", mark)
    if word:
        return f"the roster prints “{mark}” before the name: the seat's earlier member, {word.lower()}"
    if key := MARK_KEYS.get((slug, mark)):
        return f"marked {mark} on the roster: {key}"
    return f"marked {mark} on the roster (the page's own mark, unexplained)"


def load_session(path: Path) -> list[dict]:
    """The members of a ``members.md``, each name with the OCR's line number taken off (``roster_name``) and the
    specks and digit initials of a reading put right (``tidy_name``)."""
    out, chamber = [], None
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            chamber = "officers" if "Officers" in line else "senate" if "Senate" in line else "house"
            continue
        if chamber == "officers":
            continue
        m = _ROW.match(line)
        if m and chamber:
            # a roster's footnote mark before a name ("*James W. Ewing", 1953 Senate) and its words ("*Deceased;
            # H. S. Corbett": the mark printed beside the successor): the name without them, the mark kept as a note
            printed, mark = m.group(1), None
            if mk := re.match(
                r"^\s*((?:\*+\s*)?(?:(?:Deceased|Resigned|Appointed|Expelled|Died)\s*[;:,]\s*)?)(?=\S)", printed, re.I
            ):
                if mk.group(1).strip():
                    mark, printed = mk.group(1).strip().rstrip(";:,. "), printed[mk.end() :]
            out.append(
                {
                    "chamber": chamber,
                    "name": tidy_name(roster_name(printed)),
                    "party": m.group(2) or None,
                    "district": int(m.group(3)) if m.group(3) else None,
                    "counties": [c for c in m.group(4).split(", ") if c],
                    "home": m.group(5) or None,
                    "page": int(m.group(6)) if m.group(6) else None,  # none on a web page's (member_roster)
                    "note": "; ".join(x for x in (mark_note(path.parent.name, mark) if mark else "", m.group(7) or "") if x)
                    or None,
                    "role": m.group(8) or None,
                }
            )
    # a heading or the page's edge read as a row ("Majority TL SEIN NHI 07.8", "Pockets, = 0", the 2001 House): no
    # district in a roster whose rows have one, and no name's shape
    if out and sum(r["district"] is not None for r in out) >= 0.9 * len(out):
        out = [r for r in out if r["district"] is not None or not junk_name(r["name"])]
    # a roster that prints its names "Surname, Given" prints one without the comma now and then ("Lesko Debbie",
    # 2011): where nine in ten of its names carry the comma, a two-word name without one is read the same way
    commas = sum("," in r["name"] for r in out)
    if out and commas >= 0.9 * len(out):
        for r in out:
            words = r["name"].split()
            if "," not in r["name"] and len(words) == 2 and all(w[:1].isupper() for w in words):
                r["name"] = f"{words[0]}, {words[1]}"
    return out


def load_officers(path: Path) -> list[dict]:
    """The officers section of a ``members.md``: chamber, role, name, page."""
    out, on = [], False
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            on = "Officers" in line
            continue
        m = _OFFICER_ROW.match(line) if on else None
        # a file written before the salutation was told apart: "Mr. Speaker, Members Senate" as the President
        if m and re.search(r"\b(?:Speaker|President|Members|Ladies|Gentlemen)\b", m.group(3), re.I):
            continue
        if m and m.group(2) != "role":
            out.append({"chamber": m.group(1) or None, "role": m.group(2), "name": m.group(3), "page": int(m.group(4))})
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--year", type=int, action="append", help="only these years")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--tessdata-dir", type=Path, default=TESSDATA)
    args = ap.parse_args(argv)
    sessions = [
        d
        for d in sorted(args.root.glob("*/*-session*"))
        if d.is_dir() and d.parent.name.isdigit() and (not args.year or int(d.parent.name) in args.year)
    ]
    with ProcessPoolExecutor(args.workers) as ex:
        for s in sessions:
            got = session_members(s, ex, tessdata_dir=args.tessdata_dir)
            if not got:
                continue
            members, pages, officers, second = got
            # no district 0 exists: such a row is a misread of another page's line (2000: "Crascost, JR ... 0", the
            # leadership page's Speaker Jeff Groscost, who is on the roster in his own row)
            if int(s.parent.name) < DISTRICTS_FROM:  # the county's seats, numbered in its list: no district yet
                for m in members:
                    m["district"] = None
            dropped = [m["name"] for m in members if m.get("district") == 0]
            if dropped:
                members = [m for m in members if m.get("district") != 0]
                print(f"{s.name}: dropped {dropped} (district 0)", file=sys.stderr)
            for m in members:
                name = PRINTED_NAMES.get((int(s.parent.name), m["name"]), m["name"])
                name = cast(str, name)
                m["name"] = without_county(name)
                if m["name"] != name and not m.get("counties"):  # the county is the member's: kept in its column
                    m["counties"] = [next(c for c in COUNTIES if c.lower() == name_county(name))]
            if (
                members
                and all(m.get("district") is None for m in members)
                and int(s.parent.name) >= 1967
                and (sib := sibling_session(s))
            ):
                n = align_to_sibling(members, load_session(sib))
                print(f"{s.name}: {n} of {len(members)} members matched to {sib.parent.name}", file=sys.stderr)
            (s / OUT_NAME).write_text(render_session(s, members, pages, officers, second), encoding="utf-8")
            print(
                f"{s.parent.name} {s.name}: senate {sum(m['chamber'] == 'senate' for m in members)}, "
                f"house {sum(m['chamber'] == 'house' for m in members)}, "
                f"district {sum(m['district'] is not None for m in members)}",
                file=sys.stderr,
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
