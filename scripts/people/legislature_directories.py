"""Extract facts (never prose) from the "Directory of the Nth Arizona Legislature" volumes, 1915-2002
(Arizona Legislative Council; Arizona Memory Project node 335342 and the nodes below).

The volumes are in copyright, so the files keep facts and page numbers only: who sat in which chamber, for
which district (or county), of which party, from which city; who sat on which committee in which role; and the
chamber's elected officers and chief staff officers. No street address, telephone number, zip code or other
contact detail is kept, and the staff below the officers (secretaries, aides, attaches) are left out.

The script reads the PDFs in place (pdftotext, no writes to the source drive) and writes three TSVs under
data/directories/: members.tsv, committees.tsv, officers.tsv. It then checks them against dist/azlex.sqlite
(roster and committees) and prints a report; pass --report-only to skip writing.

Run:  uv run python -I scripts/people/legislature_directories.py [--pdf-dir DIR] [--db FILE] [--report-only]

``page`` is the 1-based page of the PDF file (1 = its cover); printed page numbers are missing or doubled in
these scans. Every file is mapped by hand in PARSERS below (the OCR is too noisy for layout detection).
"""

from __future__ import annotations

import argparse
import difflib
import re
import sqlite3
import subprocess
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from azlex_tools import downloads

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "directories"
PDF_DIR = downloads.files() or Path("azleg-downloads/files")  # AZLEX_DOWNLOADS
SOURCE = (
    "Directory of the Nth Arizona Legislature, 17 volumes 1915-2002 (Arizona Legislative Council; "
    "Arizona Memory Project node 335342, files 102984-103000)"
)

MEMBER_COLS = ["legislature", "chamber", "district", "party", "name", "city", "node_id", "page"]
COMMITTEE_COLS = ["legislature", "chamber", "committee", "member", "role", "node_id", "page"]
OFFICER_COLS = ["legislature", "chamber", "office", "name", "node_id", "page"]

COUNTIES = [
    "Apache", "Cochise", "Coconino", "Gila", "Graham", "Greenlee", "La Paz", "Maricopa",
    "Mohave", "Navajo", "Pima", "Pinal", "Santa Cruz", "Yavapai", "Yuma",
]  # fmt: skip


@dataclass
class Volume:
    """What one directory yielded."""

    node: str
    leg: int
    years: str
    members: list[list[str]] = field(default_factory=list)
    committees: list[list[str]] = field(default_factory=list)
    officers: list[list[str]] = field(default_factory=list)
    layouts: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    #  by-member committee rows, kept only to compare the two layouts (not written when by-committee rows exist)
    alt_committees: list[list[str]] = field(default_factory=list)
    dropped: int = 0  # member entries dropped for an unreadable name

    def member(self, chamber, district, party, name, city, page):
        name = san_name(name)
        if not re.match(r"^[A-Za-z][A-Za-z'.\- ]{2,}, [A-Za-z][A-Za-z.' \-]{1,}", name) or name.startswith("."):
            self.dropped += 1  # an entry whose name the OCR left unreadable
            return
        self.members.append([str(self.leg), chamber, district, party, name, san_city(city), self.node, str(page)])

    def committee(self, chamber, committee, member, role, page, into=None):
        row = [str(self.leg), chamber, committee, san_name(member, keep_paren=True), role, self.node, str(page)]
        if not row[3] or not committee.strip():
            return
        row[2] = tidy(re.sub(r"[|\\{}~=<>@#$%^&*+_\[\]]", " ", committee))
        (self.committees if into is None else into).append(row)

    def officer(self, chamber, office, name, page):
        self.officers.append([str(self.leg), chamber, office, san_name(name), self.node, str(page)])


def san_name(name: str, keep_paren: bool = False) -> str:
    """A name with OCR debris removed (digits read for letters, stray marks); whatever remains is as printed."""
    n = re.sub(r"(?<![\dA-Za-z])0(?=\.)", "O", name)
    n = re.sub(r"\"[^\"]*\"" if keep_paren else r"\"[^\"]*\"|\([^)]*\)", " ", n).replace('"', "")  # nicknames
    n = re.sub(r"(?<=[A-Za-z])0(?=[A-Za-z])", "o", n)
    n = re.sub(r"(?<=[A-Za-z])1(?=[A-Za-z])", "l", n)
    n = re.sub(r"[|\\{}~=:;<>@#$%^&*+_\[\]!?\u2022]" if keep_paren else r"[|\\{}~=:;<>@#$%^&*+_\[\]!?\d\u2022]", "", n)
    if keep_paren:
        n = re.sub(r"(?<![()])\d", "", n)
    n = n.replace("\u2019", "'")
    n = re.sub(r"^([^,]+),([A-Za-z]),\s", r"\1\2, ", n)  # a comma inside the surname ('CAMPBEL,L, HUGH')
    n = re.sub(r"\s+", " ", n).strip(" ,")
    return n


def san_city(city: str) -> str:
    c = re.sub(r"[^A-Za-z .'\-]", " ", city)
    c = tidy(re.sub(r"\s+", " ", c))
    if len(c) > 30 or len(c.split()) > 3 or len(c) < 3:
        return ""
    return c


# --- reading the PDFs ----------------------------------------------------------------------------------------------

_SIZES: dict[str, tuple[float, float]] = {}


def page_size(pdf: Path) -> tuple[float, float]:
    key = str(pdf)
    if key not in _SIZES:
        out = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True, check=True).stdout
        m = re.search(r"Page size:\s+([\d.]+) x ([\d.]+)", out)
        assert m, pdf
        _SIZES[key] = (float(m.group(1)), float(m.group(2)))
    return _SIZES[key]


_TEXT_CACHE: dict[tuple, str] = {}
OCR_DIR: Path | None = None  # when set, every page is read from the Tesseract reading there instead of the text layer


def set_source(ocr_dir: Path | None) -> None:
    """Choose the reading the parsers see: the PDF text layer (None) or a Tesseract reading directory."""
    global OCR_DIR
    OCR_DIR = ocr_dir


_OCR_WORDS: dict[tuple, tuple[float, list[tuple[float, float, float, float, str]]]] = {}


def ocr_words(pdf: Path, page: int) -> tuple[float, list[tuple[float, float, float, float, str]]]:
    """(page width, [(left, top, width, height, text)]) of one page of the Tesseract reading (word boxes)."""
    import csv
    import gzip

    assert OCR_DIR is not None
    key = (str(OCR_DIR), pdf.stem, page)
    if key not in _OCR_WORDS:
        path = OCR_DIR / pdf.stem / f"p{page:04d}.tsv.gz"
        width = 1.0
        words = []
        if path.exists():
            with gzip.open(path, "rt") as fh:
                for r in csv.DictReader(fh, delimiter="\t", quoting=csv.QUOTE_NONE):
                    if r["level"] == "1":
                        width = float(r["width"])
                    elif r["level"] == "5" and (r["text"] or "").strip():
                        words.append(
                            (float(r["left"]), float(r["top"]), float(r["width"]), float(r["height"]), r["text"].strip())
                        )
        _OCR_WORDS[key] = (width, words)
    return _OCR_WORDS[key]


def _cluster_lines(words: list[tuple[float, float, float, float, str]]) -> list[tuple[float, list[tuple[float, float, str]]]]:
    """Words grouped into printed lines by vertical position: [(y, [(left, right, text)])] top to bottom."""
    if not words:
        return []
    hs = sorted(w[3] for w in words)
    tol = 0.6 * hs[len(hs) // 2]
    lines: list[list] = []
    for left, top, wd, ht, t in sorted(words, key=lambda w: w[1] + w[3] / 2):
        yc = top + ht / 2
        if lines and abs(lines[-1][0] - yc) <= tol:
            lines[-1][1].append((left, left + wd, t))
            lines[-1][0] = (lines[-1][0] * (len(lines[-1][1]) - 1) + yc) / len(lines[-1][1])
        else:
            lines.append([yc, [(left, left + wd, t)]])
    return [(y, sorted(ws)) for y, ws in lines]


def ocr_text(pdf: Path, page: int, x0: float, x1: float) -> str:
    width, words = ocr_words(pdf, page)
    lo, hi = x0 * width, x1 * width
    sel = [w for w in words if lo <= w[0] + w[2] / 2 < hi or (x0 == 0.0 and x1 == 1.0)]
    if not sel:
        return ""
    cw = sorted(w[2] / max(len(w[4]), 1) for w in sel)[len(sel) // 2] or 10.0
    out = []
    for _y, ws in _cluster_lines(sel):
        line = ""
        for left, _right, t in ws:
            col = int(round((left - lo) / cw))
            line += " " * max(col - len(line), 1 if line else 0) + t
        out.append(line)
    return "\n".join(out) + "\n"


def ptext(pdf: Path, page: int, x0: float = 0.0, x1: float = 1.0) -> str:
    """Layout text of one PDF page (1-based), cropped to the fractions x0..x1 of the page width."""
    key = (str(pdf), page, x0, x1, str(OCR_DIR))
    if key in _TEXT_CACHE:
        return _TEXT_CACHE[key]
    if OCR_DIR is not None:
        _TEXT_CACHE[key] = ocr_text(pdf, page, x0, x1)
        return _TEXT_CACHE[key]
    w, h = page_size(pdf)
    cmd = ["pdftotext", "-layout", "-f", str(page), "-l", str(page)]
    if (x0, x1) != (0.0, 1.0):
        cmd += ["-x", str(int(w * x0)), "-y", "0", "-W", str(int(w * (x1 - x0))), "-H", str(int(h))]
    cmd += [str(pdf), "-"]
    out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.replace("\f", "")
    _TEXT_CACHE[key] = out
    return out


_GUTTER: dict[tuple, float] = {}


def gutter(pdf: Path, page: int) -> float:
    """Fraction of the page width where a two-column page splits: the word-free vertical strip nearest the middle."""
    key = (str(pdf), page, str(OCR_DIR))
    if key in _GUTTER:
        return _GUTTER[key]
    if OCR_DIR is not None:
        w, owords = ocr_words(pdf, page)
        ospans = [(wd[0], wd[0] + wd[2]) for wd in owords]
        obest, obestd = 0.5, 9.0
        for cut in range(int(w * 0.38), int(w * 0.62)):
            if not any(a < cut < b for a, b in ospans):
                d = abs(cut / w - 0.5)
                if d < obestd:
                    obest, obestd = cut / w, d
        _GUTTER[key] = obest
        return obest
    import pymupdf

    with pymupdf.open(pdf) as doc:
        pg = doc[page - 1]
        w = pg.rect.width
        spans = [(float(wd[0]), float(wd[2])) for wd in pg.get_text("words")]
    best, bestd = 0.5, 9.0
    for cut in range(int(w * 0.38), int(w * 0.62)):
        if not any(x0 < cut < x1 for x0, x1 in spans):
            d = abs(cut / w - 0.5)
            if d < bestd:
                best, bestd = cut / w, d
    _GUTTER[key] = best
    return best


def lines_of(text: str) -> list[str]:
    return [ln.rstrip() for ln in text.splitlines()]


# --- cleaning ------------------------------------------------------------------------------------------------------

LEADER = re.compile(r"[.·_\-—=~]{2,}|\s\.(?=\s)|(?<=\w)\s*\.{2,}")
SUFFIX = re.compile(r"[,\s]+(Jr|Sr|II|III|IV)\.?$", re.I)
TITLES = re.compile(r"^(Mrs|Mr|Miss|Ms|Dr|Rev|Hon)\.?\s+", re.I)
PARTICLES = {"de", "del", "la", "van", "von", "st", "st.", "mc", "di", "le", "el", "des"}


def tidy(s: str) -> str:
    s = LEADER.sub(" ", s)
    s = re.sub(r"[|{}\\\[\]<>•]", " ", s)
    s = re.sub(r"\s+", " ", s).strip(" ,;:-_'\"`~")
    s = s.lstrip(" .")
    if s.endswith(".") and not re.search(r"(?<![A-Za-z])[A-Za-z]\.$", s):
        s = s.rstrip(". ")
    return s


def smart_title(s: str) -> str:
    """Title-case a name printed in capitals, keeping Mc/O'/hyphen capitals."""
    out = s.title()
    out = re.sub(r"\bMc([a-z])", lambda m: "Mc" + m.group(1).upper(), out)
    out = re.sub(r"\bMac([a-z])(?=[a-z]{3})", lambda m: "Mac" + m.group(1).upper(), out)
    out = re.sub(r"\bO'([a-z])", lambda m: "O'" + m.group(1).upper(), out)
    out = re.sub(r"\bD'([a-z])", lambda m: "d'" + m.group(1), out)
    return out


def given_first_to_surname_first(name: str) -> str:
    """'Orme Lewis' -> 'Lewis, Orme'; 'A. K. Perry' -> 'Perry, A. K.'; 'Jack Jackson Jr' -> 'Jackson, Jack'."""
    n = tidy(name)
    n = re.sub(r"\([^)]*\)", " ", n)
    n = TITLES.sub("", n.strip())
    n = SUFFIX.sub("", n).strip()
    n = re.sub(r"\s+", " ", n)
    parts = n.split()
    if len(parts) < 2:
        return n
    i = len(parts) - 1
    while i > 1 and parts[i - 1].lower() in PARTICLES:
        i -= 1
    return f"{' '.join(parts[i:])}, {' '.join(parts[:i])}"


def surname_first(name: str) -> str:
    """'Alston, Lela (D)' / 'Colter, Fred T.' -> 'Colter, Fred T.' with titles, suffixes and nicknames dropped."""
    n = re.sub(r"\([^)]*\)", " ", name)
    n = tidy(n)
    n = re.sub(r"^([A-Z][A-Za-z']+)\.\s+(?=[A-Z])", r"\1, ", n)  # 'Haldiman. Joe C' misread for a comma
    if "," not in n:
        return given_first_to_surname_first(n)
    sur, given = n.split(",", 1)
    given = TITLES.sub("", tidy(given))
    given = SUFFIX.sub("", " " + given).strip()
    sur = SUFFIX.sub("", sur).strip()
    return f"{sur}, {given}".strip(" ,")


def surname_of(name: str) -> str:
    return (name.split(",")[0] if "," in name else name).strip()


def norm_key(s: str) -> str:
    s = s.lower()
    s = re.sub(r"[^a-z ]", "", s.replace("-", " "))
    return " ".join(s.split())


def surname_key(name: str) -> str:
    sur = norm_key(surname_of(name))
    return sur.split()[-1] if sur else ""


def city_of(text: str) -> str:
    """The city part of a 'Box 417, Bisbee' / 'Bisbee ....' string: the last comma segment, no digits."""
    t = re.sub(r"[.·_]{2,}", " ", text)
    t = re.split(r",\s*(?:Arizona|Ariz\.?|Ari\w*)\b", t)[0]
    t = t.split(",")[-1]
    t = re.sub(r"\d+", " ", t)
    t = re.sub(r"[^A-Za-z .'-]", " ", t)
    return tidy(t)


# --- surname resolver for committee lists that print surnames only --------------------------------------------------


class Resolver:
    """Resolve a printed (surname[, initial, county, party]) to a full member name of one chamber of one directory:
    only when exactly one member fits; otherwise the name stays as printed (counted in ``ambiguous``)."""

    def __init__(self, members: list[list[str]], chamber: str, fuzzy: float = 0.0):
        self.rows = [m for m in members if m[1] == chamber]
        self.fuzzy = fuzzy
        self.ambiguous = 0
        self.unmatched = 0
        self.resolved = 0
        self.last_ok = False

    def resolve(self, printed: str, initial: str = "", county: str = "", party: str = "") -> str:
        self.last_ok = False
        key = norm_key(surname_of(printed)).split()[-1] if norm_key(surname_of(printed)) else ""
        cands = [m for m in self.rows if surname_key(m[4]) == key]
        if not cands and self.fuzzy and key:
            keys = sorted({surname_key(m[4]) for m in self.rows})
            close = difflib.get_close_matches(key, keys, n=1, cutoff=self.fuzzy)
            if close:
                cands = [m for m in self.rows if surname_key(m[4]) == close[0]]
        if len(cands) > 1 and county:
            narrowed = [m for m in cands if county.lower() in m[2].lower()]
            cands = narrowed or cands
        if len(cands) > 1 and party:
            narrowed = [m for m in cands if m[3] == party]
            cands = narrowed or cands
        if len(cands) > 1 and initial:
            narrowed = [m for m in cands if norm_key(m[4].split(",", 1)[-1]).startswith(initial.lower())]
            cands = narrowed or cands
        if len(cands) == 1:
            self.resolved += 1
            self.last_ok = True
            return cands[0][4]
        if cands:
            self.ambiguous += 1
        else:
            self.unmatched += 1
        return printed


def join_wrapped(lines: list[str]) -> str:
    """Join heading lines: 'Appro·-' + 'priations' (next starts lowercase) glue; otherwise a space."""
    out = ""
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        if out and re.search(r"[-·–]$", out) and (ln[:1].islower() or out.upper() == out or out.endswith("Mc-")):
            out = re.sub(r"[-·–.]+$", "", out) + ln
        else:
            out = (out + " " + ln).strip()
    return out


def clean_heading(h: str) -> str:
    h = re.sub(
        r"^(?:(?:HOUSE|SENATE)\s+)?STANDING\s+COMMITTEES(?:\s+OF\s+(?:THE\s+)?(?:HOUSE|SENATE))?\s+", "", h.strip(), flags=re.I
    )
    h = tidy(h.replace(":", " "))
    h = re.sub(r"\s*\(\d+\)\s*$", "", h)
    h = re.sub(r"\bCont(inued)?\b\.?", "", h, flags=re.I)
    return tidy(h)


# --- 1915 ------------------------------------------------------------------------------------------------------------


def parse_102984(pdf: Path, v: Volume) -> None:
    v.layouts.append("House attaches 1915 only (staff list); no members, committees or labelled officers")


def parse_102985(pdf: Path, v: Volume) -> None:
    v.layouts.append("Senate attaches 1915 only (staff list); the page headed with the Secretary's name")
    txt = ptext(pdf, 1)
    m = re.search(r"OSCAR\s+COLE\s+PHOENIX\s*\n\s*SECRETARY", txt, re.I)
    if m:
        v.officer("senate", "Secretary", "Cole, Oscar", 1)
    else:
        v.notes.append("Secretary not found on the Senate attaches page")


# --- 1917 (3rd) --------------------------------------------------------------------------------------------------------

_M_FIX = [
    (re.compile(r"[lI1\\]+[\\Vv]+[Il1rL:i]+"), "M"),  # lVI, IVI, l\iI: an M
]


def fix_caps(s: str) -> str:
    """OCR repairs for a name printed in capitals: 'vVINSOR' -> WINSOR, 'lVIAHONEY' -> MAHONEY."""
    s = s.replace("’", "'")
    s = re.sub(r"(?<![A-Za-z])[,'\"\\]*[vV\\][iI]?[vV](?=[A-Z])", "W", s)  # vVINSOR, ,VHIPPLE
    s = re.sub(r"(?<![A-Za-z])[,'\"]*[vV]V?(?=[A-Z]{2})", "W", s)
    s = re.sub(r"(?<![A-Za-z])[lI1][\\/]?[VvI1l:i]{1,2}(?=[A-Z])", "M", s)
    s = re.sub(r"(?<![A-Za-z])[,'\"]*i?V(?=[.\s])", "W", s)
    return s


def clean_caps_name(s: str) -> str:
    s = fix_caps(s)
    s = re.sub(r"[^A-Za-z.,\- ]", "", s.replace("'", ""))
    return tidy(s)


def parse_102986(pdf: Path, v: Volume) -> None:
    v.layouts.append(
        "members by county 1917 (surname, initials, city; no party); committees as lists of surnames, first chair unmarked"
    )
    # members: pages 13-19; Senate list then House list
    chamber = ""
    county = ""
    pending: list | None = None
    for pg in range(13, 20):
        for ln in lines_of(ptext(pdf, pg)):
            s = ln.strip()
            if not s:
                continue
            if re.search(r"Members\s+of\s+the\s+Senate|Members\s+of\s+the$", s, re.I) or s.lower().startswith(
                "members of the sen"
            ):
                chamber = "senate"
                continue
            if re.search(r"House\s+of\s+Representatives", s, re.I) and "COUNTY" not in s.upper():
                chamber = "house"
                continue
            if re.fullmatch(r"Members\s+of\s+the", s, re.I):
                continue
            mc = re.fullmatch(r"([A-Z][A-Za-z' ]+?)\s+C[O0]UNTY", s.replace(".", ""), re.I)
            if mc and s.upper() == s.upper():
                county = tidy(mc.group(1)).title()
                if county.upper().startswith(("SANTA CR", "SANTA")):
                    county = "Santa Cruz"
                pending = None
                continue
            mm = re.match(r"^([A-Z0-9'\\\[\]vVlI,.~}{\-!:iV ]{3,}?),\s+(.+)$", s)
            if mm and chamber and county and not re.search(r"Phone|Hotel|Apts|Ave|St\.", s):
                sur = clean_caps_name(mm.group(1))
                rest = re.split(r"\s{5,}", re.sub(r"(?:\s+-)+\s+", "      ", mm.group(2).strip()), maxsplit=1)
                given = clean_caps_name(rest[0])
                city = tidy(rest[1]) if len(rest) > 1 else ""
                role = ""
                gm = re.search(r"\s*,?\s*(President|Speaker)\s*$", given, re.I)
                if gm:
                    role = gm.group(1).title()
                    given = tidy(given[: gm.start()])
                given = re.sub(r"\bMRS\b\.?\s*", "", given, flags=re.I).strip()
                name = smart_title(f"{sur}, {given}")
                name = re.sub(r"\.$", "", name) if False else name
                row_city = city_of(city) if city else ""
                v.member(chamber, county, "", name, row_city, pg)
                pending = v.members[-1] if not row_city else None
                if role:
                    v.officer(chamber, role, name, pg)
                continue
            if pending is not None and not re.search(r"\d|Phone|Hotel|Apts|Ave|St\.|\.\s*$", s) and len(s) < 25:
                pending[5] = city_of(s)
                pending = None
    # officers: Secretary / Chief Clerk
    for pg, chamber_, label in ((20, "senate", "SECRETARY"), (21, "house", "CHIEF CLERK")):
        t = lines_of(ptext(pdf, pg))
        for i, ln in enumerate(t):
            if ln.strip() == label and i + 1 < len(t):
                nm = re.split(r"\s{2,}", t[i + 1].strip())[0]
                nm = clean_caps_name(nm)
                if nm:
                    given = given_first_to_surname_first(smart_title(nm))
                    v.officer(chamber_, "Secretary" if chamber_ == "senate" else "Chief Clerk", given, pg)
                break
    # committees
    for chamber, pages in (("senate", range(2, 6)), ("house", range(6, 13))):
        _committees_1917(pdf, v, chamber, pages)


HEADING_WORDS = set(
    """and of in the rules finance judiciary labor mines mining appropriations constitutional mandates amendments
    referendum suffrage elections education public institutions agriculture irrigation roads live stock health
    statistics corporations banking insurance insu style revision compilation com pilation printing clerks counties
    county affairs state accounting methods business enrolling engrossing militia defense lands ways means good
    efficient government game fish capitol building petitions memorials for senate house representatives
    committees committee referen""".split()
)


HEADING_COMPLETIONS_1917 = {  # headings cut off in the scan; completed only where the volume's own other chamber lists them
    "BANKING AND INSU": "BANKING AND INSURANCE",
    "SUFFRAGE AND": "SUFFRAGE AND ELECTIONS",
    "CONSTITUTIONAL AND REFEREN": "CONSTITUTIONAL AMENDMENTS AND REFERENDUM",
}


def fix_heading_1917(h: str) -> str:
    h = h.upper().replace("COM- PILATION", "COMPILATION").replace("OF.,", "OF").replace("OF.", "OF")
    h = re.sub(r"[^A-Z, ]", "", h)
    h = tidy(h)
    return HEADING_COMPLETIONS_1917.get(h, h)


def _is_heading_line(s: str) -> bool:
    words = re.findall(r"[A-Za-z]+", s)
    return bool(words) and all(w.lower() in HEADING_WORDS for w in words)


def _committees_1917(pdf: Path, v: Volume, chamber: str, pages) -> None:
    res = Resolver(v.members, chamber, fuzzy=0.55)
    counties = {c.upper() for c in COUNTIES}
    heading: list[str] = []
    cur = ""
    last_was_member = False
    since_blank = False
    headless = 0
    unreadable = 0
    for pg in pages:
        for ln in lines_of(ptext(pdf, pg)):
            s = ln.strip()
            if not s:
                since_blank = True
                continue
            if re.fullmatch(r"(The )?Senate|Committees|House of Representatives", s, re.I):
                continue
            if _is_heading_line(s):
                if last_was_member:
                    heading = []
                heading.append(s)
                last_was_member = False
                since_blank = False
                continue
            toks = [re.sub(r"[\s\-.]+$", "", t) for t in re.split(r"\s{2,}", s) if t.strip(" -.")]
            toks = [t for t in toks if t and clean_caps_name(t).upper() not in counties]
            if not toks:
                continue
            if heading:
                cur = fix_heading_1917(clean_heading(join_wrapped(heading)))
                heading = []
            elif since_blank and last_was_member:
                cur = ""  # a block with no heading
                headless += 1
            since_blank = False
            last_was_member = True
            for t in toks:
                name = res.resolve(re.sub(r"^MRS\.?\s+", "", clean_caps_name(t.replace("-", " ")), flags=re.I))
                if name == t or name not in {m[4] for m in res.rows}:
                    unreadable += 1
                    continue
                if cur:
                    v.committee(chamber, cur, name, "member", pg)
    v.notes.append(
        f"1917 {chamber}: {headless} headless member blocks skipped (heading lost to the scan), {unreadable} names unreadable "
        f"or unmatched and dropped; resolver {res.resolved} matched"
    )


# --- shared: committees printed as headings with name lines or run-in sentences --------------------------------------


_COUNTY_WORD = re.compile(r"\b(" + "|".join(c.replace(" ", r"\s+") for c in COUNTIES) + r")\b")


def table_row_fallback(line: str) -> tuple[str, str, str] | None:
    """(name, city, county) of 'Martin, Roy ....... Tucson Pima Salesman ...' when the columns run together
    (a reading without column gaps)."""
    m = re.match(r"^\s*([A-Za-z][A-Za-z'\u2019\- ]+),\s*((?:[A-Z][A-Za-z]*\.?,?\s+){0,2}[A-Z][A-Za-z]*\.?)", line)
    if not m:
        return None
    rest = line[m.end() :]
    hits = list(_COUNTY_WORD.finditer(rest))
    if not hits:
        return None
    two = len(hits) > 1 and re.fullmatch(r"\s+", rest[hits[0].end() : hits[1].start()])
    cty_m = hits[1] if two else hits[0]
    if two:
        city = hits[0].group(1)
    else:
        before = re.sub(r"[.\u2026_c]{2,}", " ", rest[: cty_m.start()]).strip(" .")
        city = re.split(r"\s{2,}", before)[-1].strip() if before else ""
    return f"{m.group(1)}, {m.group(2)}", city, re.sub(r"\s+", " ", cty_m.group(1))


def split_fields(line: str) -> list[str]:
    """Split a table line on leader dots or runs of spaces."""
    parts = re.split(r"\s*(?:\.\s*){2,}\s*|\s{2,}|\s*_{2,}\s*", line.strip())
    return [t for t in (tidy(p) for p in parts) if t]


def county_in(text: str) -> str:
    """A county named in ``text`` (OCR-tolerant), or ''."""
    t = re.sub(r"[^a-z ]", "", text.lower().replace("l\\", "m")).strip()
    for c in COUNTIES:
        if c.lower() == t:
            return c
    close = difflib.get_close_matches(t, [c.lower() for c in COUNTIES], n=1, cutoff=0.8)
    return next((c for c in COUNTIES if c.lower() == close[0]), "") if close else ""


# --- 1929 (9th) ---------------------------------------------------------------------------------------------------------


def parse_102987(pdf: Path, v: Volume) -> None:
    v.layouts.append(
        "members as tables (Senate: occupation, home city; House: home city, county; no party); Senate committees as "
        "lists in two columns with a separate chairmen page; House committees as run-in sentences with chair/vice chair"
    )
    # Senate members, page 5
    for ln in lines_of(ptext(pdf, 5)):
        if re.search(r"SENATE|SENATORS|President|Telephone|Occupation", ln) and not re.search(r"\.{2}", ln):
            m = re.match(r"\s*([A-Z][A-Z. ]+?),\s*(President|Speaker)", ln)
            if m:
                v.officer("senate", "President", given_first_to_surname_first(smart_title(m.group(1))), 5)
            continue
        f = split_fields(ln)
        if len(f) >= 3 and re.match(r"^[.A-Z][A-Za-z.' ]+$", f[0]) and not re.search(r"Hotel|Apts|\d|Address", f[0]):
            name = given_first_to_surname_first(f[0])
            home = city_of(f[2])
            v.member("senate", "", "", name, home, 5)
    for pg, line in ((5, "HARRY W. HILL, President"),):
        pass
    t5 = ptext(pdf, 5)
    m = re.search(r"WM\.?\s+GRAHAM,\s+Secretary", t5)
    if m:
        v.officer("senate", "Secretary", "Graham, Wm.", 5)
    # House members, pages 12-13: names (left) and home city / county (middle) are read apart and paired in order
    unpaired = 0
    for pg in (12, 13):
        for ln in lines_of(ptext(pdf, pg)):
            m = re.search(r"([A-Z][A-Z. ]+?),\s*Speaker", ln)
            if m and pg == 12:
                v.officer("house", "Speaker", given_first_to_surname_first(smart_title(m.group(1))), pg)
            m = re.search(r"([A-Z][A-Z. ]+?),\s*Chief Clerk", ln)
            if m and "Asst" not in ln[: m.start()] and pg == 12:
                v.officer("house", "Chief Clerk", given_first_to_surname_first(smart_title(m.group(1))), pg)
        names = []
        for ln in lines_of(ptext(pdf, pg, 0.0, 0.3)):
            s_ = ln.strip()
            if not s_ or re.search(r"REPRESENTATIVE|HOUSE|Deceased|Speaker|Chief Clerk|HOU", s_):
                continue
            f = split_fields(s_)
            if f and re.match(r"^[*\"\\.]*[A-Z0][A-Za-z.' \"\\~;:]+$", f[0]) and len(re.findall(r"[A-Za-z]", f[0])) >= 5:
                names.append(f[0].lstrip('*"\\ '))
        # home city and county only where they sit on the same printed line as the name (the columns are offset)
        place_by_name: dict[str, tuple[str, str]] = {}
        for ln in lines_of(ptext(pdf, pg)):
            f = split_fields(ln)
            for i, tok in enumerate(f[1:], 1):
                cty = county_in(tok.replace("San. Cruz", "Santa Cruz").replace("San Cruz", "Santa Cruz").replace(",", ""))
                if cty and i >= 2:
                    place_by_name[f[0].lstrip('*"\\ ')] = (city_of(f[i - 1]), cty)
                    break
        for nm in names:
            name = given_first_to_surname_first(nm)
            city, cty = place_by_name.get(nm, ("", ""))
            if not cty:
                unpaired += 1
            v.member("house", cty, "", name, city, pg)
    v.notes.append(f"1929 house: {unpaired} names have no home city or county on their own printed line (left blank)")
    # Senate chairmen (page 8, left column)
    chairs: dict[str, str] = {}
    for ln in lines_of(ptext(pdf, 8, 0.0, 0.5)):
        m = re.match(r"\s*([A-Za-z ,&.]+?)\s*-\s*([A-Z][A-Za-z.' ]+)$", ln)
        if m:
            chairs[m.group(1).strip().lower()] = m.group(2).strip()
    # Senate committees, pages 6-7, two columns
    res = Resolver(v.members, "senate", fuzzy=0.7)
    last_head: dict[int, str] = {}
    n_chair_match = 0
    for pg in (6, 7):
        for ci, (x0, x1) in enumerate(((0.0, 0.5), (0.5, 1.0))):
            head_parts: list[str] = []
            cur = last_head.get(ci, "")
            last_was_member = cur != ""
            for ln in lines_of(ptext(pdf, pg, x0, x1)):
                s = ln.strip()
                if not s or re.search(r"COMMITTEES", s):
                    continue
                core = re.sub(r"\b(and|or)\b", "", s.rstrip(":")).strip()
                if re.fullmatch(r"[A-Z][A-Z ,&]*", core) and "." not in core:
                    if head_parts and last_was_member:
                        head_parts = []
                    if not head_parts or not last_was_member:
                        pass
                    if last_was_member:
                        head_parts = []
                    head_parts.append(s)
                    last_was_member = False
                    # a heading is complete when the next line is a member (or the line ends in a colon)
                    cur = clean_heading(join_wrapped(head_parts))
                    continue
                if not cur:
                    continue
                full = given_first_to_surname_first(s)
                inits = norm_key(full.split(",", 1)[-1])[:1]
                nm = res.resolve(full, initial=inits)
                if not res.last_ok:
                    continue
                role = "member"
                v.committee("senate", cur, nm, role, pg)
                last_was_member = True
            last_head[ci] = cur

    # chairs: from the separate chairmen page, matched to the committee by heading and to the member by surname
    def hkey(h: str) -> str:
        return " ".join(w for w in re.sub(r"[^a-z ]", "", h.lower()).split() if w not in ("and", "of", "the"))

    chair_by_key = {hkey(k): val for k, val in chairs.items()}
    committees_seen: set[str] = set()
    for row in v.committees:
        if row[1] != "senate":
            continue
        committees_seen.add(row[2])
        want = chair_by_key.get(hkey(row[2]))
        if want is None:
            close = difflib.get_close_matches(hkey(row[2]), list(chair_by_key), n=1, cutoff=0.85)
            want = chair_by_key.get(close[0]) if close else None
        if want and difflib.SequenceMatcher(None, surname_key(want), surname_key(row[3])).ratio() >= 0.8:
            row[4] = "chair"
            n_chair_match += 1
    v.notes.append(
        f"1929 senate: {len(committees_seen)} committees; chair set where the separate chairmen page names a listed member "
        f"({n_chair_match} committees; the rest stay 'member'); resolver {res.resolved} matched, {res.unmatched} unmatched dropped"
    )
    # House committees, pages 14-15, two columns of run-in sentences
    hres = Resolver(v.members, "house", fuzzy=0.7)
    for pg in (14, 15):
        for x0, x1 in ((0.0, 0.5), (0.5, 1.0)):
            head_parts = []
            cur = ""
            body: list[str] = []

            def flush(pg=pg):
                nonlocal body
                if cur and body:
                    text = join_wrapped(body)
                    text = re.sub(r"Vice-\s*Chair-?\s*man", "Vice-Chairman", text)
                    for item in re.split(r"[;.]\s*", text):
                        item = tidy(item)
                        if not item:
                            continue
                        role = "member"
                        mm = re.match(r"(.+?),\s*(Vice-?\s*Chair\w*|Chair\w*)", item)
                        if mm:
                            role = "vice chair" if mm.group(2).lower().startswith("vice") else "chair"
                            item = mm.group(1)
                        full = given_first_to_surname_first(item)
                        nm = hres.resolve(full, initial=norm_key(full.split(",", 1)[-1])[:1])
                        if nm != full or surname_key(full) in {surname_key(m[4]) for m in hres.rows}:
                            v.committee("house", cur, nm, role, pg)
                body = []

            for ln in lines_of(ptext(pdf, pg, x0, x1)):
                s = ln.strip()
                if not s or re.search(r"HOUSE STANDING COMMITTEES|^Cont\.?$", s):
                    continue
                if s.endswith(":") and not re.search(r"Chairman|;", s):
                    flush()
                    head_parts.append(s)
                    cur = clean_heading(join_wrapped(head_parts))
                    head_parts = []
                    continue
                if (
                    not body
                    and not s.endswith(":")
                    and re.fullmatch(r"[A-Z][A-Za-z ]+", s)
                    and not re.search(r"Chairman", s)
                    and "," not in s
                ):
                    head_parts.append(s)  # first line of a two-line heading
                    continue
                body.append(s)
            flush()
    v.notes.append(
        f"1929 house: resolver {hres.resolved} matched, {hres.ambiguous} ambiguous, {hres.unmatched} unmatched (kept if a roster surname)"
    )


# --- 1941 (15th) ------------------------------------------------------------------------------------------------------

ROLE_WORDS = re.compile(r"^(Vice[\s-]*Chair\w*|Chair\w*)$", re.I)


def role_of(text: str) -> str:
    t = text.strip().lower()
    if t.startswith("vice"):
        return "vice chair"
    if t.startswith("chair") or t.startswith("chain"):
        return "chair"
    return "member"


def hkey(h: str) -> str:
    """Comparable key of a committee heading: lowercase letters, no 'and'/'of'/'the', first word stems kept."""
    return " ".join(w for w in re.sub(r"[^a-z ]", " ", h.lower()).split() if w not in ("and", "of", "the", "on"))


def runin_items(text: str) -> list[tuple[str, str]]:
    """'Bell, Chairman; Bailey, Vice-Chairman; Pulsipher, Vinson, Wade.' -> [(Bell, chair), (Bailey, vice chair), ...]."""
    text = re.sub(r"Vice-\s*Chair-?\s*man", "Vice-Chairman", text, flags=re.I)
    text = re.sub(r"(?<=\w)-\s+(?=[a-z])", "", text)
    out: list[tuple[str, str]] = []
    for tok in re.split(r"[;,.]\s*", text):
        tok = tidy(tok)
        if not tok:
            continue
        if ROLE_WORDS.match(tok) or re.fullmatch(r"Chair\w*|Vice\W*Chair\w*|Ch\s*airman|Chair-?\s*man", tok, re.I):
            if out:
                out[-1] = (out[-1][0], role_of(tok))
            continue
        out.append((tok, "member"))
    return out


def parse_102988(pdf: Path, v: Volume) -> None:
    v.layouts.append(
        "members as tables (Senate: occupation, home city, no county; House: home city, county; no party); committees by "
        "committee (Senate: lists; House: run-in sentences) and by member (alphabetical lists, used as a cross-check)"
    )
    # Senate members: pages 3 (foot) and 4; officers
    in_table = False
    for pg in (3, 4):
        for ln in lines_of(ptext(pdf, pg)):
            if re.match(r"\s*SENATORS\b", ln):
                in_table = True
            m = re.search(r"([A-Z][A-Z. ]+?),\s*President\b", ln)
            if m and pg == 3:
                v.officer("senate", "President", given_first_to_surname_first(smart_title(m.group(1))), pg)
            m = re.search(r"([A-Z][A-Z. ]+?),\s*Secretary\b", ln)
            if m and pg == 3:
                v.officer("senate", "Secretary", given_first_to_surname_first(smart_title(m.group(1))), pg)
            f = split_fields(ln)
            if (
                in_table
                and len(f) >= 3
                and re.match(r"^[A-Z][A-Za-z' ]+[,.]\s*[A-Za-z]", f[0])
                and not re.search(r"Hotel|SL\.|Dr\.", f[0])
            ):
                v.member("senate", "", "", surname_first(f[0]), city_of(f[2]), pg)
    for pg in (17, 18, 19, 20):
        for ln in lines_of(ptext(pdf, pg)):
            m = re.search(r"([A-Z][A-Z. ]+?),\s*Speaker\b", ln)
            if m and pg == 17:
                v.officer("house", "Speaker", given_first_to_surname_first(smart_title(m.group(1))), pg)
            m = re.search(r"([A-Z][A-Z. ]+?),\s*Chief Clerk\b", ln)
            if m and pg == 17 and not re.search(r"Asst|Assistant", ln[: m.start()]):
                v.officer("house", "Chief Clerk", given_first_to_surname_first(smart_title(m.group(1))), pg)
            f = split_fields(ln)
            if len(f) >= 3 and re.match(r"^[A-Z][A-Za-z' ]+[,.]\s*[A-Za-z]", f[0]):
                cty = county_in(f[2])
                if cty:
                    v.member("house", cty, "", surname_first(f[0]), city_of(f[1]), pg)
                    continue
            fb = table_row_fallback(ln)
            if fb:
                v.member("house", fb[2], "", surname_first(fb[0]), fb[1], pg)
    # Senate standing committees, pages 9-12
    sres = Resolver(v.members, "senate", fuzzy=0.8)
    cur = ""
    head: list[str] = []
    last_member = False
    for pg in (9, 10, 11, 12):
        for ln in lines_of(ptext(pdf, pg)):
            s = ln.strip()
            if not s or re.search(r"STANDING COMMITTEES OF|^SENATE$", s):
                continue
            core = re.sub(r"\b(and|or)\b", "", s.rstrip(":")).strip()
            if re.fullmatch(r"[A-Z][A-Z ,&.'\-]*", core) and not re.search(r"Chairman", s):
                if last_member:
                    head = []
                head.append(s)
                last_member = False
                cur = clean_heading(join_wrapped(head))
                continue
            role = "member"
            mm = re.match(r"(.+?),\s*(Vice[\s-]*Chair\w*|Chair\w*)\s*$", s)
            if mm:
                s, role = mm.group(1), role_of(mm.group(2))
            cm = re.match(r"(.+?)\s*\(([A-Za-z ]+)\)\s*$", s)
            county = ""
            if cm:
                s, county = cm.group(1), cm.group(2)
            nm = sres.resolve(s.replace("Harri.son", "Harrison"), county=county)
            if cur:
                v.committee("senate", cur, nm if sres.last_ok else (f"{s} ({county})" if county else s), role, pg)
            last_member = True
    # House standing committees, pages 28-31 (run-in sentences, heading without colon)
    hres = Resolver(v.members, "house", fuzzy=0.8)
    cur = ""
    body: list[str] = []
    head = []

    def flush(pg: int) -> None:
        nonlocal body
        if cur and body:
            for item, role in runin_items(join_wrapped(body)):
                nm = hres.resolve(item)
                if hres.last_ok or surname_key(item) in {surname_key(m[4]) for m in hres.rows}:
                    v.committee("house", cur, nm, role, pg)
        body = []

    for pg in (28, 29, 30, 31):
        for ln in lines_of(ptext(pdf, pg)):
            s = ln.strip()
            if not s or re.search(r"HOUSE STANDING COMMITTEES|FIFTEENTH LEGISLATURE", s):
                continue
            if (
                "," not in s
                and ";" not in s
                and not s.endswith(".")
                and re.fullmatch(r"[A-Z][A-Za-z &'\-.]+", s)
                and (not body or re.search(r"[.]$", body[-1]))
            ):
                if body:
                    flush(pg)
                    head = []
                head.append(s)
                cur = clean_heading(join_wrapped(head))
                continue
            body.append(s)
            head = []
        flush(pg)
    v.notes.append(
        f"1941 committees by committee: senate resolver {sres.resolved} matched, {sres.ambiguous} ambiguous (county not "
        f"printed for senators), {sres.unmatched} unmatched; house {hres.resolved} matched, {hres.ambiguous} ambiguous"
    )
    # alphabetical lists (cross-check)
    ares = Resolver(v.members, "senate", fuzzy=0.8)
    person = ""
    for pg in (5, 6, 7, 8):
        lines = [ln.strip() for ln in lines_of(ptext(pdf, pg)) if ln.strip()]
        buf: list[str] = []
        for s in lines:
            if re.search(r"ALPHABETICAL LIST|COMMITTEE ASSIGNMENTS", s):
                continue
            if re.fullmatch(r"[A-Z][A-Z.' ]+,\s*[A-Z][A-Z. ]+", s):
                if person and buf:
                    _alt_senate_1941(v, ares, person, buf, pg)
                person, buf = s, []
                continue
            buf.append(s)
        if person and buf:
            _alt_senate_1941(v, ares, person, buf, pg)
            person, buf = "", []
    house_text: list[tuple[int, str]] = []
    for pg in range(21, 28):
        for ln in lines_of(ptext(pdf, pg)):
            if ln.strip() and not re.search(r"ALPHABETICAL|COMMITTEE ASSIGNMENTS|COMMITTE ASSIGNMENTS|COMMITTEE", ln):
                house_text.append((pg, ln.strip()))
    person, buf, ppg = "", [], 0
    hres2 = Resolver(v.members, "house", fuzzy=0.8)
    for pg, s in house_text + [(0, "ZZZ, END")]:
        if re.fullmatch(r"[A-Z][A-Z.'\- ]+,\s*[A-Z][A-Z. ()\"']+", s):
            if person and buf:
                _alt_house_1941(v, hres2, person, buf, ppg)
            person, buf, ppg = s, [], pg
            continue
        buf.append(s)


def _alt_senate_1941(v: Volume, res: Resolver, person: str, buf: list[str], pg: int) -> None:
    nm = res.resolve(surname_first(smart_title(person)), initial=norm_key(person.split(",", 1)[1])[:1])
    if not res.last_ok:
        return
    items: list[str] = []
    for s in buf:
        if items and (items[-1].endswith(("and", "AND")) or re.fullmatch(r"[A-Za-z ]*Referendum", s)):
            items[-1] += " " + s
        elif items and s[:1].islower():
            items[-1] += " " + s
        else:
            items.append(s)
    for it in items:
        role = "member"
        mm = re.match(r"(.+?),\s*(Chair\w*|Vice[\s-]*Chair\w*)$", it)
        if mm:
            it, role = mm.group(1), role_of(mm.group(2))
        v.committee("senate", clean_heading(it), nm, role, pg, into=v.alt_committees)


def _alt_house_1941(v: Volume, res: Resolver, person: str, buf: list[str], pg: int) -> None:
    given = person.split(",", 1)
    nm = res.resolve(surname_first(smart_title(person)), initial=norm_key(given[1])[:1])
    if not res.last_ok:
        return
    text = join_wrapped(buf)
    text = re.sub(r"(?<=\w)\s*[-·]+\s+(?=[a-z])", "", text)
    for it in re.split(r";\s*", text):
        it = tidy(it)
        role = "member"
        mm = re.match(r"(Vice[\s-]*Chairman|Chairman) of (.+)$", it, re.I)
        if mm:
            role, it = role_of(mm.group(1)), mm.group(2)
        if it:
            v.committee("house", clean_heading(it), nm, role, pg, into=v.alt_committees)


# --- 1950 (19th) ------------------------------------------------------------------------------------------------------

_SEP = re.compile(r"\s*(?:\.{2,}|\s-\s|·|'\"|\"|~|\s\.\s|\s•\s|\s=\s)\s*")


def entry_name_city(text: str) -> tuple[str, str]:
    """('Surname, Given', city) of an entry 'Name, Occupation .. Box 417, Bisbee' / 'Name; Occupation· City'."""
    t = tidy(text)
    m = re.match(r"^(.+?(?:,\s*(?:Jr|Sr)\.?)?)\s*[,;]\.?\s+(.*)$", t)
    if not m:
        return surname_first(given_first_to_surname_first(t)), ""
    name, rest = m.group(1), m.group(2)
    pieces = [p for p in _SEP.split(rest) if p.strip()]
    tail = pieces[-1] if len(pieces) > 1 else ""
    city = city_of(tail) if tail else ""
    if len(city.split()) > 3 or re.search(r"\b(Box|Street|Ave|Route|Rd|Dr)\b", city):
        city = ""
    return given_first_to_surname_first(name), city


def county_heading(s: str) -> str:
    m = re.search(r"([A-Za-z0-9.\-\s]{3,}?)\s*C[O0D]U\S{0,4}[YT]", s)
    if not m:
        return ""
    base = re.sub(r"[^a-z ]", "", m.group(1).lower().replace("...", "m")).strip()
    close = difflib.get_close_matches(base, [c.lower() for c in COUNTIES], n=1, cutoff=0.5)
    return next((c for c in COUNTIES if c.lower() == close[0]), "") if close else ""


def parse_102989(pdf: Path, v: Volume) -> None:
    v.layouts.append(
        "members by county 1950 (name, occupation, city; senators left, representatives with district numbers right; party only where '(R)' is printed); no committees or officers"
    )
    for pg in (1, 2):
        county = ""
        left: list[str] = []
        right: list[str] = []
        for ln in lines_of(ptext(pdf, pg)):
            if not ln.strip():
                continue
            ch = county_heading(ln) if re.search(r"C\s*[O0]\s*U\S{0,4}[YT]\b", ln) and sum(c.islower() for c in ln) < 7 else ""
            if ch:
                flush_1950(v, pg, county, left, right)
                county, left, right = ch, [], []
                continue
            if re.search(r"SENATORS|REPRES|LEGISLA|^\s*19\d\d", ln) and not county:
                continue
            m = None
            for mm in re.finditer(r"(?:^|\s)(?:\((?:R|a)\)\s?|#|ff\s|mi\s)?(\d{1,2})\s+(?=[A-Z0-9][a-z\"]?)", ln):
                if mm.start() >= 36 or ln[: mm.start()].strip() == "":
                    m = mm
                    break
            if m and (m.start() >= 36 or not ln[: m.start()].strip()):
                lpart = ln[: m.start()]
                rpart = ln[m.start() :].strip()
            else:
                lpart, rpart = ln, ""
            if lpart.strip():
                if lpart.startswith("  ") and left:
                    left[-1] += " " + lpart.strip()
                else:
                    left.append(lpart.strip())
            if rpart:
                right.append(rpart)
        flush_1950(v, pg, county, left, right)


def _plausible_name(n: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z][A-Za-z'.\- ]+, [A-Z][A-Za-z.\- ]{0,28}", n)) and not re.search(
        r"Compiled|Secretary|Box|Street|\d", n
    )


def flush_1950(v: Volume, pg: int, county: str, left: list[str], right: list[str]) -> None:
    if not county:
        return
    for e in left:
        if re.search(r"SENATORS|REPRES|LEGIS", e):
            continue
        name, city = entry_name_city(e)
        if _plausible_name(name):
            v.member("senate", county, "", name, city, pg)
    cur: list[str] = []
    entries: list[str] = []
    for r in right:
        if re.match(r"^(?:\((?:R|a)\)\s?|#|ff\s|mi\s)?\d{1,2}\s+[A-Z0-9]", r):
            if cur:
                entries.append(" ".join(cur))
            cur = [r]
        elif cur:
            cur.append(r)
        else:
            cur = [r]
    if cur:
        entries.append(" ".join(cur))
    for e in entries:
        party = "R" if re.match(r"^\((R)\)", e) else ""
        mm = re.match(r"^(?:\((?:R|a)\)\s?|#|ff\s|mi\s)?(\d{1,2})\s+(.*)$", e)
        dist, rest = (mm.group(1), mm.group(2)) if mm else ("", e)
        name, city = entry_name_city(rest)
        if _plausible_name(name):
            v.member("house", f"{county}" + (f" {dist}" if dist else ""), party, name, city, pg)


# --- shared: name lists under committee headings (1955 on) ---------------------------------------------------------------

SKIP_LINE = re.compile(
    r"LEGISLATURE|STANDING COMMITTEES|\(Continued\)|Continued\)?$|ALPHABETICAL|ASSIGNMENTS|^SENATE$|^HOUSE$|^Page \d+|^\d{1,3}$",
    re.I,
)


def is_caps_heading(s: str) -> bool:
    """A committee heading printed in capitals (OCR may leave digits for apostrophes; commas allowed)."""
    t = s.rstrip(":").strip()
    if re.search(r"[a-z]", re.sub(r"\b(and|or|of)\b", "", t)):
        return False
    letters = len(re.findall(r"[A-Z]", t))
    return letters >= 3 and not re.search(r"\b[A-Z]\.\s*[A-Z]?\.?\s*$", t) and not re.search(r"\(", t)


NICK = re.compile(r"[\"“”'‘’]{1,2}[A-Za-z ./]*[\"“”'‘’/Ju]{0,3}\s*$")


def named_line(s: str) -> tuple[str, str]:
    """('Surname, Given', role) from 'Arnold, Ben, Chairman' / 'Corbett, Hiram S. "Hi"' / 'Smith (Maricopa)'."""
    role = "member"
    mm = re.search(r",?\s*(Vice[\s-]*Chair\w*|Chair\w*|Vice[\s-]*Chai\w*)\s*$", s, re.I)
    if mm:
        role = role_of(mm.group(1))
        s = s[: mm.start()]
    s = re.sub(r"\s*[\"“”].*$", "", s)  # nickname in quotes to the end
    s = re.sub(r"\b[Jj][Ll]?/{1,2}.*$", "", s)
    return surname_first(s), role


def _cols(pdf: Path, pg: int, columns):
    """The page's column crops: a two-column spec is re-cut at the page's own gutter."""
    if len(columns) == 2 and columns[0][1] == 0.5:
        g = gutter(pdf, pg)
        return ((0.0, g), (g, 1.0))
    return columns


def parse_name_lists(
    v: Volume,
    pdf: Path,
    chamber: str,
    pages,
    res: Resolver,
    columns=((0.0, 0.5), (0.5, 1.0)),
    first_heading: str = "",
) -> tuple[int, int]:
    """Committee blocks: a capitalised heading, then 'Surname, Given[, Chairman]' lines. Returns (rows, unresolved)."""
    cur = first_heading
    head: list[str] = []
    last_member = bool(cur)
    n = bad = 0
    for pg in pages:
        for x0, x1 in _cols(pdf, pg, columns):
            for ln in lines_of(ptext(pdf, pg, x0, x1)):
                s = ln.strip()
                if not s or SKIP_LINE.search(s):
                    continue
                if is_caps_heading(s):
                    if last_member:
                        head = []
                    head.append(s)
                    last_member = False
                    cur = clean_heading(join_wrapped(head))
                    continue
                if not cur or not re.match(r"^[A-Za-z]", s):
                    continue
                printed, role = named_line(s)
                if not re.search(r"[A-Za-z]{3}", printed):
                    continue
                nm = res.resolve(printed, initial=norm_key(printed.split(",", 1)[1])[:1] if "," in printed else "")
                v.committee(chamber, cur, nm if res.last_ok else printed, role, pg)
                last_member = True
                n += 1
                bad += 0 if res.last_ok else 1
    return n, bad


def parse_alpha_lists(v: Volume, pdf: Path, chamber: str, pages, res: Resolver, columns=((0.0, 0.5), (0.5, 1.0))) -> int:
    """By-member lists: 'SURNAME, GIVEN' then one committee per line (', Chairman'); kept only for the cross-check."""
    person = ""
    buf: list[str] = []
    n = 0

    def flush(pg: int) -> None:
        nonlocal buf, n
        if not person or not buf:
            buf = []
            return
        nm = res.resolve(surname_first(smart_title(person)), initial=norm_key(person.split(",", 1)[-1])[:1])
        items: list[str] = []
        for t in buf:
            if items and (items[-1].endswith((",", "and", "of")) or t[:1].islower() or re.match(r"^(Vice|Chair)", t)):
                items[-1] += " " + t
            else:
                items.append(t)
        if res.last_ok:
            for it in items:
                role = "member"
                mm = re.search(r",?\s*(Vice[\s-]*Chair\w*|Chair\w*)\s*$", it, re.I)
                if mm:
                    role, it = role_of(mm.group(1)), it[: mm.start()]
                v.committee(chamber, clean_heading(it), nm, role, pg, into=v.alt_committees)
                n += 1
        buf = []

    last_pg = 0
    for pg in pages:
        for x0, x1 in _cols(pdf, pg, columns):
            for ln in lines_of(ptext(pdf, pg, x0, x1)):
                s = ln.strip()
                if not s or SKIP_LINE.search(s):
                    continue
                if re.fullmatch(r"[A-Z][A-Z.'\- ]+[,.]\s*[A-Z][A-Z. ()\"']+", s) and not re.search(r"Chairman", s, re.I):
                    flush(last_pg)
                    person, last_pg = s, pg
                    continue
                if person:
                    buf.append(s)
    flush(last_pg)
    return n


def officers_1955(v: Volume, pdf: Path, pg: int, chamber: str) -> None:
    for ln in lines_of(ptext(pdf, pg)):
        m = re.match(
            r"\s*(Presiden\w|Secretary|Speaker|Chief Clerk|Majority Leader|Minority Leader)[\s_.\-]{2,}([A-Z][A-Za-z.' ]+?)\s*$",
            ln,
        )
        if m:
            office = {"Presiden": "President"}.get(m.group(1)[:8], m.group(1))
            who = re.sub(r"\bLal la\b", "Lalla", m.group(2))  # OCR split of the first name
            who = re.sub(r"\s+I$", "", who)
            v.officer(chamber, office, given_first_to_surname_first(who), pg)


def member_table(v: Volume, pdf: Path, chamber: str, pages, name_first_col=0, city_col=1, county_col=2, party=False) -> None:
    for pg in pages:
        for ln in lines_of(ptext(pdf, pg)):
            f = split_fields(ln)
            if len(f) > max(city_col, county_col) and re.match(r"^[A-Za-z][A-Za-z' ]+,\s*[A-Za-z]", f[name_first_col]):
                cty = county_in(f[county_col])
                if cty:
                    v.member(chamber, cty, "", surname_first(f[name_first_col]), city_of(f[city_col]), pg)
                    continue
            fb = table_row_fallback(ln)
            if fb:
                v.member(chamber, fb[2], "", surname_first(fb[0]), fb[1], pg)


def parse_102990(pdf: Path, v: Volume) -> None:
    v.layouts.append(
        "members as tables (home city, county; no party; Senate page 7, House pages 18-20); committees by committee "
        "(two-column name lists with Chairman/Vice-Chairman) and by member (alphabetical lists, cross-check)"
    )
    member_table(v, pdf, "senate", [7])
    member_table(v, pdf, "house", [18, 19, 20])
    officers_1955(v, pdf, 6, "senate")
    officers_1955(v, pdf, 17, "house")
    for ch, pages, apages in (("senate", [11, 12, 13, 14], range(8, 12)), ("house", range(27, 32), range(21, 27))):
        res = Resolver(v.members, ch, fuzzy=0.8)
        if ch == "senate":
            # page 11 carries the alphabetical list (left) and the first standing committees (right)
            n, bad = parse_name_lists(v, pdf, ch, [11], res, columns=((0.5, 1.0),))
            n2, bad2 = parse_name_lists(v, pdf, ch, [12, 13, 14], res)
            n, bad = n + n2, bad + bad2
        else:
            n, bad = parse_name_lists(v, pdf, ch, pages, res)
        v.notes.append(
            f"1955 {ch} standing lists: {n} rows, {bad} names not matched to the directory's own members (kept as printed)"
        )
        ares = Resolver(v.members, ch, fuzzy=0.8)
        pg_cols = ((0.0, 0.5), (0.5, 1.0))
        parse_alpha_lists(
            v,
            pdf,
            ch,
            apages if ch == "house" else [8, 9, 10, 11],
            ares,
            columns=pg_cols if ch == "house" else ((0.0, 0.5), (0.5, 1.0)),
        )


# --- 1957 (23rd) ------------------------------------------------------------------------------------------------------

PARTY_TAIL = re.compile(r"\(\s*([DdRrEe])\s*[)J\]jI]?\s*[.,]?\s*$")


def party_of(s: str) -> str:
    m = PARTY_TAIL.search(s.strip())
    if not m:
        return ""
    return {"D": "D", "R": "R", "E": "R"}.get(m.group(1).upper(), "")


def parse_102991(pdf: Path, v: Volume) -> None:
    v.layouts.append("members only: three-column pocket list by county (name, party, city); no committees or officers")
    cols = ((0.0, 0.375), (0.375, 0.675), (0.675, 1.0))
    chamber = "senate"
    county = ""
    county_by = {"senate": "", "house": ""}
    dist = ""
    seen: set[str] = set()
    pending: list | None = None
    for pg in (1, 2):
        for x0, x1 in cols:
            for ln in lines_of(ptext(pdf, pg, x0, x1)):
                s = ln.strip()
                if not s:
                    continue
                if re.fullmatch(r"E?NATE|SENATE|\w*EMBERSHIP of the SE\w*", s):
                    county_by[chamber] = county
                    chamber, pending, county = "senate", None, county_by["senate"]
                    continue
                if re.fullmatch(r"HOUSE|\w*OUSE MEMBERS.*|USE MEMBERS.*|\w*EMBERSHIP of the HO\w*", s):
                    county_by[chamber] = county
                    chamber, pending, county = "house", None, county_by["house"]
                    continue
                if re.search(r"Continued|From Front|YOUR 23rd|LEGISLATURE|^\d{4}$|^\W*$", s) and not re.search(r"\([DR]", s):
                    continue
                if sum(c.islower() for c in s) < 4 and re.search(r"C[O0D]U\S{0,4}[YT]\b", s):
                    c = county_heading(s)
                    if c:
                        if chamber == "senate" and c in seen and pg == 1 and x0 == 0.0:
                            county_by["senate"] = county
                            chamber, seen = "house", set()
                        seen.add(c)
                        county, dist, pending = c, "", None
                        continue
                md = re.match(r"^Dist(?:rict|\.)?\s*No\.?\s*(\d+)", s, re.I)
                if md:
                    if chamber == "senate":  # only House seats carry district numbers
                        county_by["senate"] = county
                        chamber, county = "house", county_by["house"]
                    dist, pending = md.group(1), None
                    continue
                p = party_of(s)
                if p and re.match(r"^[A-Za-z]", s):
                    nm = re.sub(r"\(\s*[DdRrEe]\s*[)J\]jI]?\s*[.,]?\s*$", "", s)
                    nm = re.sub(r"\([^)]*\)", " ", nm)
                    nm = re.sub(r"[,.]\s*$", "", tidy(nm))
                    name = given_first_to_surname_first(nm.replace("..", ".").replace(" ,", ","))
                    district = county + (f" {dist}" if (chamber == "house" and dist) else "")
                    v.member(chamber, district, p, name, "", pg)
                    pending = v.members[-1]
                    continue
                if pending is not None and not pending[5]:
                    c = city_of(s)
                    if re.fullmatch(r"[A-Z][A-Za-z. ]{2,}", c) and len(c.split()) <= 3:
                        pending[5] = c


# --- 1961 (25th) ------------------------------------------------------------------------------------------------------


def parse_102992(pdf: Path, v: Volume) -> None:
    v.layouts.append(
        "members as tables (home city, county; no party; Senate page 2, House pages 10-13); committees by committee "
        "only (one name list per committee, Chairman/Vice-Chairman); no officers printed in this supplement"
    )
    member_table(v, pdf, "senate", [2])
    member_table(v, pdf, "house", [10, 11, 12, 13])
    for ch, pages in (("senate", range(3, 10)), ("house", range(14, 25))):
        res = Resolver(v.members, ch, fuzzy=0.8)
        n, bad = parse_name_lists(v, pdf, ch, pages, res, columns=((0.0, 1.0),))
        v.notes.append(
            f"1961 {ch} committee lists: {n} rows, {bad} names not matched to the directory's own members (kept as printed)"
        )


# --- 1965-66 (27th), 1971-72 (30th), 1981-82 (35th): pocket lists by county / district ------------------------------------


def despace(s: str) -> str:
    """'B i s bee' -> 'Bisbee' when single letters are spread out by the OCR."""
    if len(re.findall(r"\b\w\b", s)) >= 3:
        s = re.sub(r"(?<=\b\w) (?=\w)", "", s)
    return s


def city_before_arizona(line: str) -> str:
    """The city of a 'Phoenix, Arizona 85007' line (OCR-tolerant 'Ari.!:~ona'), else ''."""
    m = re.match(r"^\s*([A-Za-z.\- ']{2,}?)\s*[,;]\s*A\W*r\W*[il]\W*[sz2]\W*[o0]\W*n?\W*a?", line, re.I)
    if not m:
        return ""
    c = despace(tidy(m.group(1)))
    return c if re.fullmatch(r"[A-Za-z][A-Za-z. '\-]+", c) else ""


def county_seq_pick(heading: str, start: int) -> int:
    """Index (>= start) of the county a garbled alphabetical-order heading most likely names."""
    letters = re.sub(r"[^a-z]", "", heading.lower().replace("county", "").replace("counti", ""))
    best, besti = -1.0, start
    for i in range(start, min(start + 3, len(COUNTIES))):
        r = difflib.SequenceMatcher(None, letters, COUNTIES[i].lower().replace(" ", "")).ratio()
        if r > best:
            best, besti = r, i
    return besti


def parse_102993(pdf: Path, v: Volume) -> None:
    v.layouts.append(
        "members only: 1965-66 pocket list by county (name, party, city; senators left, representatives with district numbers "
        "right); no committees or officers"
    )
    pend: list | None = None
    lasth = ["", 0]  # the last House county and district read: district numbers keep rising within a county
    for pg in range(1, 7):
        for x0, x1 in ((0.0, 0.5), (0.5, 1.0)):
            text = lines_of(ptext(pdf, pg, x0, x1))
            chamber = (
                "house"
                if any(re.match(r"^\s*D\W{0,3}[il1!]\W*s\W*t", ln) or re.search(r"Dist\W", ln) for ln in text)
                else "senate"
            )
            if pg == 3:
                chamber = "house"
            county = ""
            dist = ""
            pend = None
            for ln in text:
                s = ln.strip()
                if not s:
                    continue
                if re.search(r"Compiled|Secretary of State|Issued|Page \d|Legislature|LEGI", s, re.I) and "(" not in s:
                    continue
                low = sum(c.islower() for c in s)
                upper = sum(c.isupper() for c in s)
                if (
                    "(" not in s
                    and not re.search(r"\d|Arizona|Ari|Dist|Senator|Representative|HOUSE|SENATE", s, re.I)
                    and upper >= 5
                    and low <= 4
                    and len(s) < 34
                ):
                    c = county_heading(s)
                    if c:
                        county, dist, pend = c, "", None
                    continue
                md = re.match(r"^\W*D\W*[il1!]\W*s\W*t\W*[.\s_!:L1-]*\W*N\W*[ob0]\W*[.,\s_!:-]*([\dl:!]+)", s)
                if md:
                    d = md.group(1).replace("l", "1").replace("!", "1").replace(":", "")
                    dist, pend = d, None
                    continue
                m = (
                    re.match(r"^(.*?)\s*\(\s*([DRdrnE])\s*[)JjI\]]\s*[,.]?\s*$", s)
                    or re.match(r"^(.*?)\s*[\"“]?\s*\(?\s*([DRdn])\)?\s*$", s)
                    if re.search(r"\(\s*[DRdrnE]\W?\s*\)?\s*$|\bI?[DR]\)\s*$", s)
                    else None
                )
                if m and re.match(r"^[A-Za-z.·]", s) and len(m.group(1)) > 4:
                    p = "D" if m.group(2) in "Dd" else ("R" if m.group(2) in "RE" else "D")
                    nm = re.sub(r"\([^)]*\)", " ", m.group(1))
                    nm = re.sub(r"[~\"“”]", "", nm)
                    name = given_first_to_surname_first(tidy(nm.replace("-", " ")))
                    if chamber == "house" and dist.isdigit():
                        if not county and lasth[0] and int(dist) > int(lasth[1]):
                            county = lasth[0]
                        if county:
                            lasth[0], lasth[1] = county, int(dist)
                    district = (county or ("county unread, dist" if chamber == "house" and dist else "")) + (
                        f" {dist}" if chamber == "house" and dist else ""
                    )
                    v.member(chamber, district.strip(), p, name, "", pg)
                    pend = v.members[-1]
                    continue
                if pend is not None and not pend[5]:
                    c = city_before_arizona(s)
                    if c:
                        pend[5] = c


def pm_lines(pdf: Path, page: int, col_split: float = 0.49) -> tuple[list[tuple[float, str]], list[tuple[float, str]]]:
    """Left and right column lines of a PDF page as (y, text), words grouped by their vertical position."""
    if OCR_DIR is not None:
        owidth, ow = ocr_words(pdf, page)
        cols_o: tuple[list, list] = ([], [])
        for left, top, _wd, _ht, t in ow:
            cols_o[0 if left < owidth * col_split else 1].append((top, left, t))
        res = []
        for col in cols_o:
            words_o = [(lf, tp, 1.0, 20.0, t) for tp, lf, t in col]
            res.append([(y, " ".join(t for _l, _r, t in ws)) for y, ws in _cluster_lines(words_o)])
        return res[0], res[1]
    import pymupdf

    with pymupdf.open(pdf) as doc:
        pg = doc[page - 1]
        width = pg.rect.width
        words = pg.get_text("words")
    cols: tuple[list, list] = ([], [])
    for x0, y0, _x1, _y1, w, *_ in words:
        cols[0 if x0 < width * col_split else 1].append((y0, x0, w))
    out = []
    for col in cols:
        col.sort()
        lines: list[list] = []
        for y, x, w in col:
            if lines and abs(lines[-1][0] - y) <= 4.5:
                lines[-1][1].append((x, w))
            else:
                lines.append([y, [(x, w)]])
        out.append([(y, " ".join(w for _, w in sorted(ws))) for y, ws in lines])
    return out[0], out[1]


ENTRY_PARTY = re.compile(r"^\W{0,3}\(?\s*([DREnlJj]{1,2})\s*[)\]JjI]\s*(.*)$")


def party_letter(tok: str) -> str:
    t = tok.upper().replace("L", "D").replace("N", "D")
    return "R" if t.startswith(("R", "E")) else "D"


def parse_102994(pdf: Path, v: Volume) -> None:
    v.layouts.append(
        "members only: 1971-72 pocket list by district (party, name, city; senator left, representatives right; "
        "districts 6-30 on the pages present); no committees or officers"
    )
    district = 5
    for pg in range(2, 7):
        district = {2: 5, 3: 11, 4: 17, 5: 23, 6: 29}[
            pg
        ]  # six districts to a page, 6-30 (the first heading of each page is read)
        left, right = pm_lines(pdf, pg)
        heads = []
        for y, t in left:
            if (
                re.match(r"^\W*D\w{0,3}S\w{0,4}[TIR]\w{0,4}\W*N", t, re.I)
                or re.match(r"^D\W?I\W?S\W?T", t, re.I)
                or re.match(r"^\W*ISTRI\w?T\W*N", t, re.I)
            ):
                printed = re.search(r"\bN\w?\W{0,4}\s*(\d{1,2})\b", t)
                if printed and district + 1 <= int(printed.group(1)) <= district + 2:
                    district = int(printed.group(1))  # a clearly read heading number wins over the running count
                else:
                    district += 1
                heads.append((y, district))
        for chamber, col in (("senate", left), ("house", right)):
            cur_d = 0
            pend = None
            for y, t in col:
                for hy, hd in heads:
                    if hy <= y + 3:
                        cur_d = hd
                if re.match(r"^D\w{0,3}S\w{0,4}[TIR]\w{0,4}\W*N", t, re.I) and chamber == "senate":
                    continue
                m = ENTRY_PARTY.match(t)
                if m and cur_d and len(m.group(2)) > 3 and re.search(r"[A-Za-z]{3}", m.group(2)):
                    nm = re.sub(r"\([^)]*\)|\"[^\"]*\"", " ", m.group(2))
                    nm = re.sub(r"[\"“”~]", "", nm)
                    name = given_first_to_surname_first(tidy(nm))
                    if not _plausible_name(name) or re.search(r"[A-Z]{3}", name):
                        continue
                    v.member(chamber, str(cur_d), party_letter(m.group(1)), name, "", pg)
                    pend = v.members[-1]
                    continue
                if pend is not None and not pend[5]:
                    c = city_before_arizona(t)
                    if c:
                        pend[5] = c


def parse_102996(pdf: Path, v: Volume) -> None:
    v.layouts.append(
        "members only: 1981-82 pocket list by district (party, name, city), districts 7, 14, 21, 28 only; "
        "no committees or officers"
    )
    for pg in range(2, 6):
        dist = ""
        chamber = ""
        for ln in lines_of(ptext(pdf, pg)):
            s = ln.strip()
            m = re.match(r"^D\w{0,3}S\w{0,3}RICT\s+(\d+)", s, re.I) or re.match(r"^D\w{0,3}ST\w*\s+(\d+)", s, re.I)
            if m:
                dist = m.group(1)
                continue
            if re.match(r"STATE\s+SENATOR", s, re.I):
                chamber = "senate"
                continue
            if re.match(r"STATE\s+REPRESENTATIVE", s, re.I):
                chamber = "house"
                continue
            m = ENTRY_PARTY.match(s)
            if m and chamber and dist:
                parts = [p.strip() for p in m.group(2).split(",")]
                nm = parts[0]
                idx = next((i for i, p in enumerate(parts) if re.match(r"A\W*r\W*i\W*z\W*o\W*n", p, re.I)), None)
                city = tidy(re.sub(r"[^A-Za-z .'\-]", "", parts[idx - 1])) if idx and idx >= 2 else ""
                if idx is None and len(parts) >= 2:  # 'Tucson 85712'
                    city = tidy(re.sub(r"[^A-Za-z .'\-]", "", parts[-1]))
                name = given_first_to_surname_first(re.sub(r"\"[^\"]*\"", " ", nm))
                if _plausible_name(name):
                    v.member(chamber, dist, party_letter(m.group(1)), name, city, pg)


# --- officers lists (1977 on) --------------------------------------------------------------------------------------------

OFFICE_PATTERNS = [  # (printed-office regex, normalised office); longest first. Staff offices are not listed.
    (r"Assistant\s+Minority\s+(?:Floor\s+)?Leader", "Assistant Minority Leader"),
    (r"Assistant\s+Majority\s+(?:Floor\s+)?Leader", "Assistant Majority Leader"),
    (r"Assistant\s+Floor\s+Leader", "Assistant Floor Leader"),
    (r"Republican\s+Leader", "Republican Leader"),
    (r"Democratic\s+Leader", "Democratic Leader"),
    (r"Republican\s+Whip", "Republican Whip"),
    (r"Democratic\s+Whip", "Democratic Whip"),
    (r"Floor\s+Leader", "Floor Leader"),
    (r"Majority\s+Floor\s+Leader", "Majority Floor Leader"),
    (r"Minority\s+Floor\s+Leader", "Minority Floor Leader"),
    (r"Majority\s+Leader", "Majority Leader"),
    (r"Minority\s+Leader", "Minority Leader"),
    (r"Majority\s+Whip", "Majority Whip"),
    (r"Minority\s+Whip", "Minority Whip"),
    (r"Speaker\s+Pro\s+Tem\w*", "Speaker Pro Tempore"),
    (r"President\s+Pro\s+Tem\w*", "President Pro Tempore"),
    (r"Speaker\s+of\s+the\s+House", "Speaker"),
    (r"Speaker", "Speaker"),
    (r"Senate\s+Secretary", "Secretary of the Senate"),
    (r"Secretary\s+of\s+the\s+Senate", "Secretary of the Senate"),
    (r"Chief\s+Clerk(?:\s+of\s+the\s+House)?", "Chief Clerk"),
    (r"President", "President"),
]
NOT_OFFICERS = re.compile(
    r"Assistant\s+Chief|Executive\s+Assistant|Administrative|Special\s+Assistant|Sergeant|Parliamentarian|Counsel|Staff|Secretarial",
    re.I,
)


def officer_lines(v: Volume, chamber: str, text: str, pg: int) -> None:
    """Elected officers and chief staff officers from lines like 'Majority Whip Sue Dye ____ 271-5261'."""
    lines = [ln.rstrip() for ln in text.splitlines() if ln.strip()]
    for i, ln in enumerate(lines):
        s = ln.strip()
        if NOT_OFFICERS.search(s) and not re.match(r"(Assistant Minority|Minority|Majority)", s):
            continue
        for pat, office in OFFICE_PATTERNS:
            m = re.match(rf"^{pat}\b\s*[:\-]?\s*(.*)$", s, re.I)
            if not m:
                continue
            rest = m.group(1)
            if not rest.strip() and i + 1 < len(lines) and lines[i + 1].startswith("  "):
                rest = lines[i + 1].strip()
            elif (
                i + 1 < len(lines)
                and lines[i + 1].startswith("  ")
                and not re.search(r"\d{3}|Assistant|Administrative|Executive|Senior|Special", lines[i + 1])
            ):
                rest = rest.strip() + " " + lines[i + 1].strip()  # a name wrapped onto the next line
            rest = re.split(r"\s*[_.—]{2,}|\s*\(\d{3}\)|\s+\d{3}[-\s]*\d{4}|\s{3,}", rest.strip())[0]
            rest = re.sub(r"\s*\d.*$", "", rest)
            nm = given_first_to_surname_first(tidy(rest)) if re.search(r"[A-Za-z]{3}", rest) else ""
            if nm and "," not in nm and re.fullmatch(r"[A-Z][a-z]{3,}", nm):  # only a surname is printed
                res = Resolver(v.members, chamber)
                full = res.resolve(nm)
                nm = full if res.last_ok else ""
            if nm and "," in nm and not re.search(r"\d", nm) and len(nm.split(",", 1)[1].strip(" .")) >= 2:
                v.officer(chamber, office, nm, pg)
            break


# --- 1977 (33rd) ------------------------------------------------------------------------------------------------------

_COMM_HEAD = re.compile(r"^([A-Z][A-Za-z ,&'\-/]+?)\s*\((\d+)\)\s*$")
_COMM_MEMBER = re.compile(
    r"^(?:([A-Z])\.?\s+)?([A-Za-z][A-Za-z'\-]*(?:\s+[A-Za-z][A-Za-z'\-]*)?)\s*\(\s*([DRdr])\s*\)\s*(?:[,.]\s*(.*))?$"
)


def parse_102995(pdf: Path, v: Volume) -> None:
    v.layouts.append(
        "members as tables (party, home city, district; Senate page 13, House pages 23-24); committees by committee "
        "(surname, party, Chairman/Vice-Chairman); officers from the officers-and-staff pages"
    )
    for ch, pages in (("senate", [13]), ("house", [23, 24])):
        for pg in pages:
            for ln in lines_of(ptext(pdf, pg)):
                f = split_fields(ln)
                if len(f) >= 3 and re.match(r"^[A-Za-z][A-Za-z' ]+,\s*[A-Za-z]", f[0]):
                    pm = re.search(r"\(\s*([DR])\s*\)", f[0])
                    dist = district_of(re.sub(r"[^\dIlO]", "", f[2]))
                    if pm and dist:
                        v.member(ch, dist, pm.group(1), surname_first(f[0]), city_of(f[1]), pg)
    officer_lines(v, "senate", ptext(pdf, 11), 11)
    officer_lines(v, "house", ptext(pdf, 22), 22)
    for ch, pages in (("senate", range(14, 20)), ("house", range(25, 40))):
        res = Resolver(v.members, ch)
        cur = ""
        n = bad = 0
        for pg in pages:
            for ln in lines_of(ptext(pdf, pg)):
                s = ln.strip()
                if not s or SKIP_LINE.search(s):
                    continue
                mh = _COMM_HEAD.match(s)
                if mh:
                    cur = clean_heading(mh.group(1))
                    continue
                if re.match(r"^(Mon|Tues|Wednes|Thurs|Fri)day", s):
                    continue
                mm = _COMM_MEMBER.match(s)
                if mm and cur:
                    initial, sur, party, tail = mm.groups()
                    role = role_of(tail) if tail else "member"
                    nm = res.resolve(sur, initial=(initial or "").lower(), party=party.upper())
                    v.committee(
                        ch, cur, nm if res.last_ok else f"{(initial + ' ') if initial else ''}{sur} ({party.upper()})", role, pg
                    )
                    n += 1
                    bad += 0 if res.last_ok else 1
        v.notes.append(f"1977 {ch} committees: {n} rows; {bad} surnames not resolved to one member (kept as printed with party)")


# --- 1996-2002 (42nd-45th) ----------------------------------------------------------------------------------------------

_PARTY_TAG = re.compile(r"[({\[]\s*([DRdrE])\s*[)}\]JjI]\s*(?:[,.]\s*)?(.*)$")
_DIGITS_FIX = str.maketrans({"I": "1", "l": "1", "O": "0", "o": "0", "i": "1"})


def district_of(tok: str) -> str:
    t = tok.strip().translate(_DIGITS_FIX)
    return t if re.fullmatch(r"\d{1,2}", t) and 1 <= int(t) <= 30 else ""


def modern_members(v: Volume, pdf: Path, chamber: str, pages) -> dict[str, list[str]]:
    """Member tables (name, party, district, room, phone) with the member's committee line(s) beneath; returns
    {printed name: [committee text lines]} for the by-member layout."""
    by_member: dict[str, list[str]] = {}
    cur: list[str] | None = None
    for pg in pages:
        for ln in lines_of(ptext(pdf, pg)):
            f = split_fields(ln)
            if len(f) >= 3 and f[1] in ("D", "R") and re.match(r"^[A-Za-z][A-Za-z'.\- ]+,\s*[A-Za-z]", f[0]):
                dist = district_of(f[2]) if len(f) > 2 else ""
                name = surname_first(f[0].replace(",", ", ", 1) if re.match(r"^[^,]+,\S", f[0]) else f[0])
                v.member(chamber, dist, f[1], name, "", pg)
                cur = []
                by_member[name] = cur
                continue
            s = ln.strip()
            if cur is not None and s and not re.search(r"e-?mail|@|^\d+$|NOTES|Page \d+", s, re.I):
                cur.append(s)
    return by_member


def head_key_match(h: str, keys: dict[str, str]) -> str:
    k = hkey(h)
    if k in keys:
        return keys[k]
    close = difflib.get_close_matches(k, list(keys), n=1, cutoff=0.8)
    return keys[close[0]] if close else ""


def parse_modern_committees(v: Volume, pdf: Path, chamber: str, pages, res: Resolver) -> tuple[int, int]:
    cur = ""
    head: list[str] = []
    last_member = False
    n = bad = 0
    for pg in pages:
        for x0, x1 in _cols(pdf, pg, ((0.0, 0.5), (0.5, 1.0))):
            for ln in lines_of(ptext(pdf, pg, x0, x1)):
                s = ln.strip()
                s = (
                    re.sub(r"^(?:SENATE\s+ST(?:ANDING)?|HOUSE\s+STAND(?:ING)?|T?ANDING|T?DING|G|ING)?\s*COMMITTEES\b\s*", "", s)
                    if re.search(r"COMMITTEES|STAND", s) and "(" not in s
                    else s
                )
                s = re.sub(r"^(?:SENATE ST|HOUSE STAND|HOUSE STANDING|SENATE STAND|SENATE STANDING)\s+", "", s)
                if not s or re.search(r"^Page\b|^\d{1,2}$|NOTES|Subcommittee|:\s", s, re.I) and "(" not in s:
                    continue
                if re.match(r"^(Chairman|Chai\w+|man|Chair|Vice|chairman)\b", s, re.I) and "(" not in s:
                    continue
                m = _PARTY_TAG.search(s)
                pm = re.match(r"^(.*?)\s*[({\[]\s*([DRdrE])\s*(?:[)}\]JjI]|$)", s)
                if pm and len(pm.group(1)) > 3:
                    name = pm.group(1)
                    tail = m.group(2) if m else ""
                    role = "member"
                    tl = tail.lower()
                    if re.search(r"vice", tl):
                        role = "vice chair"
                    elif re.search(r"chai", tl):
                        role = "chair"
                    name = re.sub(r"\"[^\"]*\"", " ", name)
                    printed = surname_first(name.replace(",", ", ", 1) if re.match(r"^[^,]+,\S", name) else name)
                    party = "R" if pm.group(2).upper() in "RE" else "D"
                    nm = res.resolve(printed, initial=norm_key(printed.split(",", 1)[-1])[:1], party=party)
                    if cur:
                        v.committee(chamber, cur, nm if res.last_ok else printed, role, pg)
                        n += 1
                        bad += 0 if res.last_ok else 1
                    last_member = True
                    continue
                if re.search(r"\(", s) or len(s) < 3:
                    continue
                if re.fullmatch(r"[A-Z][a-z]+(?: [A-Z]\.?)? [A-Z][a-z]+", s) and not re.search(
                    r"\b(Affairs|Services|Reform|Operations|Resources|Education|Insurance|Finance|Government)\b", s
                ):
                    continue  # a person's name whose party tag was lost to the OCR
                if "/" in s or s.startswith("K-12"):
                    continue  # appropriations subcommittee line
                if last_member:
                    head = []
                head.append(s)
                last_member = False
                cur = modern_heading(join_wrapped(head))
    return n, bad


def modern_heading(h: str) -> str:
    h = re.sub(r"^(?:(?:SENATE|HOUSE)\s+STAND\w*|P?a?ge?\s*\d*|e\s+\d+)\s+", "", h.strip())
    h = clean_heading(h)
    h = re.sub(r"(?<=[A-Za-z])\.(?=[a-z])", "", h)  # 'Bank.ing'
    h = re.sub(r"(?<=[A-Z])0(?=[A-Z])", "O", h)
    h = re.sub(r"\s+[A-Z]$", "", h) if not h.endswith(("K-12", "D")) else h
    h = re.sub(r"\s+(?:Page|Chairman)\b.*$", "", h)
    return tidy(h)


def alt_from_member_lines(v: Volume, chamber: str, by_member: dict[str, list[str]], rows_for_keys: list[list[str]]) -> int:
    keys = {hkey(r[2]): r[2] for r in rows_for_keys if r[1] == chamber}
    n = 0
    for name, lines in by_member.items():
        text = join_wrapped(lines)
        text = re.sub(r"(?<=\w)-\s+(?=[a-z])", "", text)
        for item in re.split(r"[;]\s*", text):
            item = item.strip(" .,")
            if not item:
                continue
            role = "member"
            mm = re.search(r"\((vice[\s-]*chair\w*|chair\w*)\)\s*$", item, re.I)
            if mm:
                role = role_of(mm.group(1))
                item = item[: mm.start()]
            else:
                st = re.search(r"([*•·•'`]{1,3})\s*$", item)
                if st:
                    stars = len(re.findall(r"[*••]", st.group(1)))
                    role = "vice chair" if stars >= 2 else ("chair" if stars == 1 else "member")
                    item = item[: st.start()]
            item = re.sub(r"[*••]+", "", item).strip(" .,")
            comm = head_key_match(item, keys)
            if comm:
                v.committee(chamber, comm, name, role, 0, into=v.alt_committees)
                n += 1
    return n


def modern_officers(v: Volume, pdf: Path, pg_senate: int, pg_house: int) -> None:
    officer_lines(v, "senate", ptext(pdf, pg_senate), pg_senate)
    officer_lines(v, "house", ptext(pdf, pg_house), pg_house)


def parse_modern(v: Volume, pdf: Path, spec: dict, label: str, layout: str) -> None:
    v.layouts.append(layout)
    for ch in ("senate", "house"):
        bm = modern_members(v, pdf, ch, spec[ch + "_members"])
        res = Resolver(v.members, ch, fuzzy=0.8)
        n, bad = parse_modern_committees(v, pdf, ch, spec[ch + "_committees"], res)
        v.notes.append(
            f"{label} {ch} committee lists: {n} rows, {bad} names not matched to the directory's own members (kept as printed)"
        )
        if spec.get("by_member"):
            added = alt_from_member_lines(v, ch, bm, [r for r in v.committees])
            v.notes.append(f"{label} {ch} by-member lines: {added} standing-committee assignments read for the cross-check")
    modern_officers(v, pdf, spec["officers"][0], spec["officers"][1])


def parse_102997(pdf: Path, v: Volume) -> None:
    parse_modern(
        v,
        pdf,
        {
            "senate_members": range(9, 12),
            "senate_committees": range(12, 14),
            "house_members": range(18, 22),
            "house_committees": range(22, 25),
            "officers": (7, 16),
            "by_member": True,
        },
        "1996",
        "members as tables (party, district; no home city; Senate pages 9-11, House 18-21) with each member's committees "
        "beneath ('*' chair, '**' vice chair); committees by committee in two columns (Chair, Vice-chair); officers list",
    )


def parse_102998(pdf: Path, v: Volume) -> None:
    parse_modern(
        v,
        pdf,
        {
            "senate_members": range(12, 16),
            "senate_committees": range(16, 19),
            "house_members": range(22, 28),
            "house_committees": range(28, 33),
            "officers": (10, 20),
            "by_member": True,
        },
        "1998",
        "members as tables (party, district; no home city) with each member's committees beneath ('*' chair, '**' vice "
        "chair); committees by committee in two columns (Chairman, Vice Chairman); officers list",
    )


def parse_102999(pdf: Path, v: Volume) -> None:
    parse_modern(
        v,
        pdf,
        {
            "senate_members": range(12, 16),
            "senate_committees": range(16, 18),
            "house_members": range(22, 30),
            "house_committees": range(30, 34),
            "officers": (10, 20),
            "by_member": True,
        },
        "2000",
        "members as tables (party, district; no home city; e-mail lines skipped) with each member's committees beneath "
        "('*' chair, '**' vice chair); committees by committee in two columns; officers list",
    )


def parse_103000(pdf: Path, v: Volume) -> None:
    parse_modern(
        v,
        pdf,
        {
            "senate_members": range(12, 15),
            "senate_committees": range(15, 17),
            "house_members": range(20, 25),
            "house_committees": range(25, 28),
            "officers": (10, 18),
            "by_member": True,
        },
        "2002",
        "members as tables (party, district; no home city; e-mail lines skipped) with each member's committees beneath "
        "('(chairman)', '(vice chairman)'); committees by committee in two columns; officers list. The House pages print "
        "'43rd Legislature' in their headings; the file's own title (45th, 2002) is used",
    )


# --- driver ----------------------------------------------------------------------------------------------------------------

NODES = [  # (node, legislature, years as titled)
    ("102984", 2, "1915"),
    ("102985", 2, "1915"),
    ("102986", 3, "1917"),
    ("102987", 9, "1929"),
    ("102988", 15, "1941"),
    ("102989", 19, "1950"),
    ("102990", 22, "1955-1956"),
    ("102991", 23, "1957-1958"),
    ("102992", 25, "1961-1962"),
    ("102993", 27, "1966"),
    ("102994", 30, "1972"),
    ("102995", 33, "1977-1978"),
    ("102996", 35, "1982"),
    ("102997", 42, "1996"),
    ("102998", 43, "1998"),
    ("102999", 44, "2000"),
    ("103000", 45, "2002"),
]
PARSERS = {n: globals()[f"parse_{n}"] for n, *_ in NODES}
NO_COMMITTEE_SECTION = {"102984", "102985", "102989", "102991", "102993", "102994", "102996"}


def ordinal(n: int) -> str:
    suf = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf}"


def check_manifest(pdf_dir: Path) -> None:
    """The legislature numbers and years above come from the manifest's titles; stop if the manifest disagrees."""
    manifest = pdf_dir.parent / "manifest_node335342.tsv"
    if not manifest.exists():
        return
    titles = {}
    for ln in manifest.read_text().splitlines()[1:]:
        f = ln.split("\t")
        titles[f[0]] = f[1]
    for node, leg, years in NODES:
        t = titles.get(node, "")
        assert ordinal(leg) in t and years.split("-")[0] in t, (node, t)


def run(pdf_dir: Path) -> list[Volume]:
    check_manifest(pdf_dir)
    vols = []
    for node, leg, years in NODES:
        v = Volume(node, leg, years)
        PARSERS[node](pdf_dir / f"{node}.pdf", v)
        vols.append(v)
    return vols


# --- merging the text-layer and Tesseract readings ---------------------------------------------------------------------------

_WORDS: set[str] | None = None
_EXTRA_WORDS = {
    "livestock",
    "veterans",
    "referendums",
    "referendum",
    "municipalities",
    "enrolling",
    "engrossing",
    "ways",
    "means",
}


def dictionary() -> set[str]:
    global _WORDS
    if _WORDS is None:
        path = Path("/usr/share/dict/words")
        base = {w.strip().lower() for w in path.read_text(errors="ignore").splitlines()} if path.exists() else set()
        _WORDS = base | _EXTRA_WORDS
    return _WORDS


def heading_ok(h: str) -> bool:
    """A committee heading made of real words (short words and ampersands aside)."""
    words = re.findall(r"[A-Za-z']+", h)
    if not words:
        return False
    d = dictionary()
    for w in words:
        lw = w.lower().strip("'")
        if len(lw) <= 2 and lw in {"of", "on", "to", "in", "or", "&", "us"}:
            continue
        if lw in d or lw.rstrip("s") in d or lw.removesuffix("'s") in d:
            continue
        return False
    return True


class Roster:
    """Roster surnames of one legislature, for judging which reading of a name is the real one."""

    def __init__(self, rows: list[tuple]):
        self.items = [(r[0], roster_key(r[1]), given_initial(r[1])) for r in rows]
        self.districts = [(str(r[2]) if r[2] is not None else "") for r in rows]
        self.cache: dict[tuple, bool] = {}

    def conflict(self, chamber: str, name: str, district: str, leg: int) -> bool:
        """The roster has this person (from 1967 on) and gives a different district."""
        if leg < 30 or not district:
            return False
        k, ini = roster_key(name), given_initial(name)
        seen = []
        for (ch, rk, rini), d in zip(self.items, self.districts):
            if ch == chamber and rk == k and d and not (ini and rini and ini != rini):
                seen.append(d)
        return bool(seen) and district not in seen

    def has(self, chamber: str, name: str) -> bool:
        key = (chamber, name)
        if key not in self.cache:
            k = roster_key(name)
            ini = given_initial(name)
            ok = False
            for ch, rk, rini in self.items:
                if ch != chamber or not rk or not k:
                    continue
                if (rk == k or difflib.SequenceMatcher(None, k, rk).ratio() >= 0.8) and not (ini and rini and ini != rini):
                    ok = True
                    break
            self.cache[key] = ok
        return self.cache[key]


def _sim(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


def district_ok(row: list[str], leg: int) -> bool:
    d = row[2]
    if leg >= 30:
        return d.isdigit() and 1 <= int(d) <= 30
    return any(d.startswith(c) for c in COUNTIES)


def _pair(a_rows, b_rows, sim_fn, threshold):
    """Greedy one-to-one pairing of two row lists by similarity: [(i, j)]."""
    cands = []
    for i, ra in enumerate(a_rows):
        for j, rb in enumerate(b_rows):
            sc = sim_fn(ra, rb)
            if sc >= threshold:
                cands.append((sc, i, j))
    cands.sort(reverse=True)
    ua: set[int] = set()
    ub: set[int] = set()
    out = []
    for _sc, i, j in cands:
        if i not in ua and j not in ub:
            ua.add(i)
            ub.add(j)
            out.append((i, j))
    return out


def _near_dup(kind: str, ra: list[str], rb: list[str]) -> bool:
    """Is ``rb`` (a Tesseract row with no partner) only another reading of a text-layer row ``ra``, on any page?"""
    if ra[1] != rb[1]:
        return False
    if kind == "members":
        return (
            _sim(ra[4], rb[4]) >= 0.85 or roster_key(ra[4]) == roster_key(rb[4]) and given_initial(ra[4]) == given_initial(rb[4])
        )
    if kind == "committees":
        return _sim(roster_key(ra[3]), roster_key(rb[3])) >= 0.85 and _sim(hkey(ra[2]), hkey(rb[2])) >= 0.7
    return ra[2] == rb[2]


def merge_table(a_rows, b_rows, kind: str, ros: Roster, leg: int, node: str):
    """Per row keep the reading that parses better; a tie keeps the text layer and is listed as a disagreement.
    Returns (rows, stats, disagreements)."""
    stats = {"layer_only": 0, "ocr_replaced": 0, "ocr_added": 0, "agree": 0, "disagree": 0, "ocr_rejected": 0}
    dis: list[list[str]] = []
    if kind == "members":

        def score(r):
            return int(ros.has(r[1], r[4])) + int(district_ok(r, leg)) + int(not ros.conflict(r[1], r[4], r[2], leg))

        def sim(ra, rb):
            return _sim(ra[4], rb[4]) if ra[1] == rb[1] and ra[7] == rb[7] else 0.0

        def show(r):
            return "|".join([r[4], r[2], r[3], r[5]])[:80]

        thr = 0.75
    elif kind == "committees":

        def score(r):
            return int(heading_ok(r[2])) + int(ros.has(r[1], r[3]))

        def sim(ra, rb):
            if ra[1] != rb[1] or ra[6] != rb[6]:
                return 0.0
            ms = _sim(roster_key(ra[3]), roster_key(rb[3]))
            hs = _sim(hkey(ra[2]), hkey(rb[2]))
            if ms < 0.8 or (hs < 0.8 and heading_ok(ra[2]) and heading_ok(rb[2])):
                return 0.0
            return ms + hs

        def show(r):
            return "|".join([r[2], r[3], r[4]])[:80]

        thr = 0.8
    else:

        def score(r):
            return int(ros.has(r[1], r[3]))

        def sim(ra, rb):
            return 1.0 + _sim(ra[3], rb[3]) if ra[1] == rb[1] and ra[2] == rb[2] else 0.0

        def show(r):
            return "|".join([r[2], r[3]])[:80]

        thr = 1.0
    pairs = _pair(a_rows, b_rows, sim, thr)
    pa = {i: j for i, j in pairs}
    pb = {j for _i, j in pairs}
    out = []
    for i, ra in enumerate(a_rows):
        j = pa.get(i)
        if j is None:
            out.append(ra)
            stats["layer_only"] += 1
            continue
        rb = b_rows[j]
        sa, sb = score(ra), score(rb)
        if sb > sa:
            out.append(rb)
            stats["ocr_replaced"] += 1
        else:
            out.append(ra)
            if re.sub(r"[^a-z0-9|]", "", show(ra).lower()) != re.sub(r"[^a-z0-9|]", "", show(rb).lower()):
                if sa == sb:
                    dis.append([kind, node, ra[1], ra[-1], show(ra), show(rb)])
                    stats["disagree"] += 1
            else:
                stats["agree"] += 1
    full = {"members": 2 + int(any(district_ok(r, leg) for r in a_rows)), "committees": 2}.get(kind, 1)
    for j, rb in enumerate(b_rows):
        if j in pb:
            continue
        if score(rb) == full and not any(_near_dup(kind, ra, rb) for ra in a_rows):
            out.append(rb)
            stats["ocr_added"] += 1
        else:
            stats["ocr_rejected"] += 1
    return out, stats, dis


def merge_volumes(a: list[Volume], b: list[Volume], con: sqlite3.Connection) -> tuple[list[Volume], list[list[str]], dict]:
    merged = []
    all_dis: list[list[str]] = []
    allstats: dict = {}
    for va, vb in zip(a, b):
        ros = Roster(roster(con, va.leg))
        mv = Volume(
            va.node,
            va.leg,
            va.years,
            layouts=list(va.layouts),
            notes=list(va.notes),
            alt_committees=va.alt_committees,
            dropped=va.dropped,
        )
        st = {}
        for kind in ("members", "committees", "officers"):
            rows, stats, dis = merge_table(getattr(va, kind), getattr(vb, kind), kind, ros, va.leg, va.node)
            setattr(mv, kind, rows)
            st[kind] = stats
            all_dis += dis
        allstats[va.node] = st
        merged.append(mv)
    return merged, all_dis, allstats


def dedupe(rows: list[list[str]]) -> list[list[str]]:
    seen: set[tuple] = set()
    out = []
    for r in rows:
        k = tuple(r)
        if k not in seen:
            seen.add(k)
            out.append(r)
    return out


def check_row_fields(rows: list[list[str]], cols: list[str]) -> None:
    for r in rows:
        assert len(r) == len(cols), r
        for f in r:
            assert "\t" not in f and "\n" not in f, r
            assert len(f) <= 80, r


def write_tsv(path: Path, header_lines: list[str], cols: list[str], rows: list[list[str]]) -> None:
    check_row_fields(rows, cols)
    with path.open("w") as fh:
        for ln in header_lines:
            fh.write(f"# {ln}\n")
        fh.write("\t".join(cols) + "\n")
        for r in rows:
            fh.write("\t".join(r) + "\n")


def headers(what: str, cols_doc: list[str]) -> list[str]:
    return [
        f"Source: {SOURCE}.",
        "Facts and page numbers only; no addresses or telephone numbers (the volumes are in copyright; no prose is kept).",
        f"{what}",
        "page = 1-based page of the PDF file (1 = its cover); printed page numbers are missing or doubled in these scans.",
        "Read by scripts/people/legislature_directories.py from the PDF text layers (OCR); names are as printed with obvious OCR repairs, so some noise remains.",
        *cols_doc,
    ]


def write_outputs(vols: list[Volume]) -> dict:
    members, committees, officers = [], [], []
    alt_used = []
    for v in vols:
        members += v.members
        chambers_with_primary = {r[1] for r in v.committees}
        committees += v.committees
        for r in v.alt_committees:  # a chamber with no by-committee list falls back to the by-member layout
            if r[1] not in chambers_with_primary:
                committees.append(r[:-1] + [r[-1] if r[-1] != "0" else "1"])
                alt_used.append(v.node)
        officers += v.officers
    members = dedupe(members)
    committees = dedupe(committees)
    officers = dedupe(officers)
    OUT.mkdir(parents=True, exist_ok=True)
    write_tsv(
        OUT / "members.tsv",
        headers(
            "One row per legislator listed in a directory (a directory is the whole legislature, so the file keeps the legislature number).",
            [
                "Columns: legislature (number), chamber (house/senate), district (number from 1967; before that the county, with the district number within the county where printed),",
                "  party (D/R as printed; blank where not printed), name (Surname, Given), city (home city only; blank where not printed or unreadable), node_id, page",
            ],
        ),
        MEMBER_COLS,
        members,
    )
    write_tsv(
        OUT / "committees.tsv",
        headers(
            "One row per committee assignment: by-committee lists where a directory has them, by-member lists otherwise.",
            [
                "Columns: legislature, chamber (house/senate), committee (as printed, OCR cleaned), member (full name where the surname is unique in the chamber, else as printed),",
                "  role (chair / vice chair / member; where a directory marks no chair every row is member), node_id, page",
            ],
        ),
        COMMITTEE_COLS,
        committees,
    )
    write_tsv(
        OUT / "officers.tsv",
        headers(
            "The chamber's elected officers and chief staff officers only (President, Speaker, Pro Tem, leaders and whips, Secretary of the Senate, Chief Clerk); other staff are left out.",
            ["Columns: legislature, chamber, office (as printed, normalised), name (Surname, Given), node_id, page"],
        ),
        OFFICER_COLS,
        officers,
    )
    return {"members": members, "committees": committees, "officers": officers}


# --- checks against dist/azlex.sqlite ---------------------------------------------------------------------------------------


def roster(con: sqlite3.Connection, leg: int) -> list[tuple]:
    rows = con.execute(
        "SELECT DISTINCT chamber, name, district, party, counties, home FROM members WHERE session_slug LIKE ?",
        (f"{ordinal(leg)}-legislature-%",),
    ).fetchall()
    return rows


def given_initial(name: str) -> str:
    if "," in name:
        g = name.split(",", 1)[1]
    else:
        parts = name.split()
        g = " ".join(parts[:-1])
    g = re.sub(r"\([^)]*\)|\"[^\"]*\"", " ", g)
    g = norm_key(TITLES.sub("", g.strip()))
    return g[:1]


def roster_key(name: str) -> str:
    n = re.sub(r"\([^)]*\)|\"[^\"]*\"", " ", name)
    n = SUFFIX.sub("", n).strip()
    if "," in n:
        sur = n.split(",", 1)[0]
    else:
        parts = n.split()
        sur = parts[-1] if parts else ""
    sur = norm_key(sur)
    return sur.split()[-1] if sur else ""


def match_members(dir_rows: list[list[str]], ros: list[tuple], fuzzy: bool) -> tuple[dict[int, int], set[int]]:
    """{directory index: roster index} within the same chamber (surname, then first initial where both have one)."""
    matched: dict[int, int] = {}
    used: set[int] = set()
    for i, r in enumerate(dir_rows):
        ch, nm = r[1], r[4]
        k = roster_key(nm)
        ini = given_initial(nm)
        best = None
        for j, rr in enumerate(ros):
            if rr[0] != ch or j in used:
                continue
            rk = roster_key(rr[1])
            same = rk == k
            if not same and fuzzy:
                same = difflib.SequenceMatcher(None, k, rk).ratio() >= 0.8
            if not same:
                continue
            rini = given_initial(rr[1])
            if ini and rini and ini != rini:
                continue
            best = j
            break
        if best is not None:
            matched[i] = best
            used.add(best)
    return matched, used


def roster_report(vols: list[Volume], con: sqlite3.Connection) -> list[str]:
    out = ["", "ROSTER CHECK (directory members against dist/azlex.sqlite members of the same legislature)"]
    for v in vols:
        if not v.members:
            out.append(f"{v.node} {ordinal(v.leg)} ({v.years}): no members in this file")
            continue
        ros = roster(con, v.leg)
        if not ros:
            out.append(f"{v.node} {ordinal(v.leg)} ({v.years}): the index has no roster for this legislature")
            continue
        strict = len(match_members(v.members, ros, False)[0])
        matched, used = match_members(v.members, ros, True)
        fz = len(matched)
        n = len(v.members)
        per_chamber = {}
        for ch in ("senate", "house"):
            ids = [i for i, r in enumerate(v.members) if r[1] == ch]
            rids = [j for j, rr in enumerate(ros) if rr[0] == ch]
            per_chamber[ch] = (len(ids), len(rids))
        out.append(
            f"{v.node} {ordinal(v.leg)} ({v.years}): {n} directory members; found in the roster: {strict} exact-surname "
            f"({100 * strict / n:.0f}%), {fz} with OCR-tolerant surnames ({100 * fz / n:.0f}%); roster size senate "
            f"{per_chamber['senate'][1]}, house {per_chamber['house'][1]} (directory: senate {per_chamber['senate'][0]}, "
            f"house {per_chamber['house'][0]})"
        )
        miss = [v.members[i][4] + f" ({v.members[i][1][0]})" for i in range(n) if i not in matched]
        out.append(
            f"    directory names not in the roster ({len(miss)}): " + "; ".join(miss[:40]) + (" ..." if len(miss) > 40 else "")
        )
        ros_miss = [f"{rr[1]} ({rr[0][0]})" for j, rr in enumerate(ros) if j not in used]
        out.append(
            f"    roster names not in the directory ({len(ros_miss)}): "
            + "; ".join(ros_miss[:40])
            + (" ..." if len(ros_miss) > 40 else "")
        )
        pm, dm, pn, dn = [], [], 0, 0
        for i, j in matched.items():
            r, rr = v.members[i], ros[j]
            if r[3] and rr[3]:
                pn += 1
                if r[3] != rr[3][:1].upper():
                    pm.append(f"{r[4]}: dir {r[3]} / roster {rr[3]}")
            if r[2]:
                if v.leg >= 30:
                    if rr[2] is not None:
                        dn += 1
                        if str(rr[2]) != r[2]:
                            dm.append(f"{r[4]}: dir {r[2]} / roster {rr[2]}")
                else:
                    cty = r[2].split(" ")[0] if not r[2].startswith(("Santa", "La ")) else " ".join(r[2].split(" ")[:2])
                    if rr[4] and cty in COUNTIES:
                        dn += 1
                        if cty.lower() not in (rr[4] or "").lower():
                            dm.append(f"{r[4]}: dir {r[2]} / roster {rr[4]}")
        out.append(f"    party disagreements ({len(pm)} of {pn} compared): " + "; ".join(pm[:12]))
        out.append(f"    district/county disagreements ({len(dm)} of {dn} compared): " + "; ".join(dm[:12]))
    return out


def committee_report(vols: list[Volume], con: sqlite3.Connection) -> list[str]:
    out = ["", "COMMITTEE CHECK (directory committees against the index's committees table, years both hold: 1996, 2000, 2002)"]
    for v in vols:
        year = int(v.years.split("-")[0])
        rows = con.execute(
            "SELECT chamber, committee, role, name FROM committees WHERE session_slug LIKE ? AND year = ?",
            (f"{ordinal(v.leg)}-legislature-%", year),
        ).fetchall()
        if year not in (1996, 2000, 2002) or not rows:
            continue
        idx = defaultdict(list)
        for ch, c, role, nm in rows:
            idx[(ch, c)].append((role, nm))
        dir_by = defaultdict(list)
        for r in v.committees:
            dir_by[(r[1], hkey(r[2]))].append(r)
        tot = found = role_ok = role_n = 0
        details = []
        for (ch, c), members in sorted(idx.items()):
            keys = [k for (cc, k) in dir_by if cc == ch]
            close = difflib.get_close_matches(hkey(c), keys, n=1, cutoff=0.75)
            if not close:
                details.append(f"{ch} {c}: no matching committee in the directory ({len(members)} index rows)")
                tot += len(members)
                continue
            drows = dir_by[(ch, close[0])]
            dkeys = {}
            for r in drows:
                dkeys.setdefault(roster_key(r[3]), []).append(r)
            f_ = 0
            for role, nm in members:
                tot += 1
                k = roster_key(nm)
                hit = dkeys.get(k)
                if hit:
                    found += 1
                    f_ += 1
                    role_n += 1
                    role_ok += any(h[4] == role for h in hit)
            details.append(f"{ch} {c} ~ '{drows[0][2]}': {f_}/{len(members)} index rows found; directory lists {len(drows)}")
        out.append(
            f"{v.node} {ordinal(v.leg)} ({year}): {found}/{tot} index committee rows ({100 * found / max(tot, 1):.0f}%) are in the directory; "
            f"role agrees on {role_ok}/{role_n}"
        )
        out += ["    " + d for d in details]
    return out


def layout_report(vols: list[Volume], alt_stats: dict) -> list[str]:
    out = ["", "PER DIRECTORY COUNTS AND LAYOUTS"]
    for v in vols:
        by = Counter((r[1]) for r in v.members)
        cby = Counter(r[1] for r in v.committees)
        ncomm = len({(r[1], r[2]) for r in v.committees})
        out.append(
            f"{v.node} {ordinal(v.leg)} {v.years}: members {len(v.members)} (senate {by['senate']}, house {by['house']}); "
            f"committee rows {len(v.committees)} in {ncomm} committees (senate {cby['senate']}, house {cby['house']}); "
            f"officers {len(v.officers)}"
        )
        out.append("    layouts: " + "; ".join(v.layouts))
        if not v.committees and not v.alt_committees:
            out.append(
                "    committees: " + ("no committee section in this file" if v.node in NO_COMMITTEE_SECTION else "NOT PARSED")
            )
        if v.dropped:
            out.append(f"    member entries dropped because the OCR left no readable name: {v.dropped}")
        for n in v.notes:
            out.append("    note: " + n)
        if v.node in alt_stats:
            a = alt_stats[v.node]
            out.append(f"    by-member vs by-committee layouts: {a}")
    return out


def alt_agreement(vols: list[Volume]) -> dict:
    stats = {}
    for v in vols:
        if not v.alt_committees or not v.committees:
            continue
        prim = defaultdict(set)
        keys = defaultdict(list)
        for r in v.committees:
            keys[r[1]].append(hkey(r[2]))
        for r in v.committees:
            prim[(r[1], hkey(r[2]))].add((roster_key(r[3]), r[4]))
        n = hit = role_hit = 0
        for r in v.alt_committees:
            n += 1
            cand = difflib.get_close_matches(hkey(r[2]), keys[r[1]], n=1, cutoff=0.8)
            if not cand:
                continue
            have = prim[(r[1], cand[0])]
            k = roster_key(r[3])
            if any(x[0] == k for x in have):
                hit += 1
                role_hit += (k, r[4]) in have
        stats[v.node] = (
            f"{n} by-member assignments read; {hit} ({100 * hit / n:.0f}%) found in the by-committee lists; "
            f"role also agrees on {role_hit} ({100 * role_hit / max(hit, 1):.0f}% of those found)"
        )
    return stats


def spot_checks(vols: list[Volume], pdf_dir: Path, rows: dict) -> list[str]:
    out = ["", "SPOT CHECKS (row against the page text)"]
    picks = []
    by_node = {v.node: v for v in vols}
    plan = [
        ("102986", "members"), ("102987", "committees"), ("102988", "members"), ("102990", "committees"),
        ("102991", "members"), ("102992", "committees"), ("102995", "officers"), ("102997", "members"),
        ("102998", "committees"), ("103000", "committees"),
    ]  # fmt: skip
    for node, kind in plan:
        v = by_node[node]
        data = {"members": v.members, "committees": v.committees, "officers": v.officers}[kind]
        if not data:
            continue
        r = data[len(data) // 2]
        picks.append((node, kind, r))
    for node, kind, r in picks:
        page = int(r[-1])
        who = r[4] if kind == "members" else (r[3] if kind in ("committees", "officers") else "")
        sur = surname_of(who).split()[-1] if who else ""
        text = ptext(pdf_dir / f"{node}.pdf", page)
        lines = [ln.strip() for ln in text.splitlines() if sur and sur.lower()[:5] in ln.lower()]
        out.append(f"{node} p{page} {kind}: {'|'.join(r[:-2])}")
        for ln in lines[:2]:
            out.append("      page text: " + re.sub(r"\(\d{3}\)\s*[\d-]+|\d{3}-\d{4}", "[phone]", ln)[:110])
    return out


DISAGREEMENT_COLS = ["table", "node_id", "chamber", "page", "text_layer", "tesseract"]


def write_disagreements(dis: list[list[str]]) -> None:
    write_tsv(
        OUT / "disagreements.tsv",
        headers(
            "Rows both readings (the PDF text layer and a fresh 300 dpi Tesseract reading) parsed equally well but read differently; the files keep the text layer.",
            [
                "Columns: table (members/committees/officers), node_id, chamber, page, text_layer and tesseract (the row's name|district|party|city, committee|member|role, or office|name)",
            ],
        ),
        DISAGREEMENT_COLS,
        sorted(dis, key=lambda r: (r[1], r[0], r[3], r[4])),
    )


def spot_retry_report(a: list[Volume], b: list[Volume], m: list[Volume], con: sqlite3.Connection) -> list[str]:
    out = ["", "DAMAGED SPOTS RETRIED (text layer / Tesseract alone / merged)"]
    by = [{v.node: v for v in vols} for vols in (a, b, m)]

    def trio(fn):
        return " / ".join(str(fn(d)) for d in by)

    out.append(
        "1941 House p19 members: "
        + trio(lambda d: sum(1 for r in d["102988"].members if r[1] == "house" and r[7] == "19"))
        + "; 1941 House members in all: "
        + trio(lambda d: sum(1 for r in d["102988"].members if r[1] == "house"))
    )
    out.append(
        "1966 house rows with county unread: "
        + trio(lambda d: sum(1 for r in d["102993"].members if r[2].startswith("county unread")))
        + "; 1966 members: "
        + trio(lambda d: len(d["102993"].members))
    )

    def dist_bad(d):
        v = d["102994"]
        ros = roster(con, v.leg)
        matched, _ = match_members(v.members, ros, True)
        bad = n = 0
        for i, j in matched.items():
            if v.members[i][2] and ros[j][2] is not None:
                n += 1
                bad += str(ros[j][2]) != v.members[i][2]
        return f"{bad}/{n}"

    out.append("1972 district disagreements with the roster: " + trio(dist_bad))
    out.append(
        "1917 committee rows (senate+house) / headless blocks noted: "
        + trio(lambda d: len(d["102986"].committees))
        + " / "
        + " | ".join("; ".join(re.findall(r"(\d+) headless", n)[0] for n in d["102986"].notes if "headless" in n) for d in by[:2])
    )
    out.append(
        "2002 House Speaker: "
        + trio(lambda d: next((r[3] for r in d["103000"].officers if r[1] == "house" and r[2] == "Speaker"), "not read"))
    )
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--pdf-dir", default=str(PDF_DIR))
    ap.add_argument("--db", default=str(ROOT / "dist" / "azlex.sqlite"))
    ap.add_argument("--report-only", action="store_true", help="parse and report; do not write the TSVs")
    ap.add_argument(
        "--ocr-dir",
        help="a Tesseract reading (DIR/<node_id>/pNNNN.tsv.gz word boxes); each row keeps the reading that parses better",
    )
    args = ap.parse_args(argv)
    pdf_dir = Path(args.pdf_dir)
    set_source(None)
    layer = run(pdf_dir)
    vols = layer
    dis: list[list[str]] = []
    con = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True) if Path(args.db).exists() else None
    extra: list[str] = []
    ocr: list[Volume] = []
    if args.ocr_dir:
        assert con is not None, "--ocr-dir needs the roster in dist/azlex.sqlite to judge the readings"
        set_source(Path(args.ocr_dir))
        try:
            ocr = run(pdf_dir)
        finally:
            set_source(None)
        vols, dis, mstats = merge_volumes(layer, ocr, con)
        extra += ["", "MERGE (rows per reading; kept = text layer unless the Tesseract row parses better)"]
        for node, st in mstats.items():
            extra.append(
                node + ": " + "; ".join(f"{k} {', '.join(f'{x} {y}' for x, y in d.items() if y)}" for k, d in st.items())
            )
    rows = {}
    if not args.report_only:
        rows = write_outputs(vols)
        if args.ocr_dir:
            write_disagreements(dis)
    alt = alt_agreement(vols)
    lines = layout_report(vols, alt)
    if con is not None:
        if args.ocr_dir:
            for label, vs in (("TEXT LAYER ALONE", layer), ("TESSERACT ALONE", ocr)):
                lines += ["", f"=== {label}"]
                lines += [ln for ln in roster_report(vs, con) + committee_report(vs, con) if not ln.startswith("    ")]
                lines += [
                    f"{v.node}: members {len(v.members)}, committee rows {len(v.committees)}, officers {len(v.officers)}"
                    for v in vs
                ]
            lines += ["", "=== MERGED"]
        lines += roster_report(vols, con)
        lines += committee_report(vols, con)
        if args.ocr_dir:
            lines += spot_retry_report(layer, ocr, vols, con)
        con.close()
    lines += extra
    lines += spot_checks(vols, pdf_dir, rows)
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
