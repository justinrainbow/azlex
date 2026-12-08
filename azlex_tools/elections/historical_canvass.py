"""The Secretary of State's election returns and official canvasses of 1911-1990, as Arizona Memory holds them (the
State Library's scans, each with a text layer of its own OCR): every race's votes, candidate by candidate and county by
county, for the elections before the canvasses ``azlex_tools.elections.canvass_results`` reads (generals from 1974,
primaries from 1992). Only the figures, names, parties and offices are taken, no prose.

The pages are typed or typeset tables in one of a few layouts:

- a column for each county and the total, a race's heading ("GOVERNOR", "REPRESENTATIVE IN CONGRESS"), a party's line
  ("(Democratic)", "Democratic:") and under it a row for each candidate ("Hayden, Carl (D)", "(D) John Taylor",
  "H. F. Ashurst (D)"): 1911-1990;
- a district's own heading over its counties' columns ("STATE SENATOR, DIST. NO. 1  Maricopa Mohave Yavapai Yuma
  Total"), the legislative races of 1966-1990;
- the counties' Legislature, listed county by county with one figure a candidate ("APACHE COUNTY", "Senators:",
  "Dist. No. 1"), 1950-1964: legislators were elected by county until 1966.

Each page is read twice: by Tesseract (300 dpi, ``--psm 6``) and by the scan's own text layer, both placed by where
they stand on the page. A row's figures must sum to its total; where Tesseract's do not and the text layer's do, the
text layer's are taken, and where neither does, the figures where the two readings differ are tried each way and a
combination that sums is taken (``read`` says which: "ocr", "azmemory-ocr", "ocr+azmemory-ocr" where they agree,
"ocr+azmemory-ocr-sum" where combined). A row no reading checks keeps Tesseract's, ``checks`` saying how it disagrees.

The readings are written under ``data/research/sos/canvass_historical/`` in the format the index loads
(``canvass_results.render``: ``<year>/<session>/election-results.md`` beside the session the election chose), and the
index loads that tree after the canvasses beside the sessions (an election already loaded from there is skipped).

    uv run python -I -m azlex_tools.elections.historical_canvass ocr      # Tesseract's readings, cached
    uv run python -I -m azlex_tools.elections.historical_canvass read     # the readings' rows, JSON lines
    uv run python -I -m azlex_tools.elections.historical_canvass write    # the rows beside their sessions
"""

from __future__ import annotations

import argparse
import csv
import itertools
import json
import re
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from azlex_tools import downloads

SOURCE = downloads.root() or Path("azleg-downloads")  # AZLEX_DOWNLOADS: files/<node>.pdf and the manifest
MANIFEST = "manifest_node255745.tsv"
OUT_ROOT = Path("data/research/sos/canvass_historical")
CACHE = OUT_ROOT / "ocr"
DPI = 300

# a word's place on the page at DPI (x0, y0, x1, y1) and its text
Word = tuple[float, float, float, float, str]

COUNTIES = ("Apache", "Cochise", "Coconino", "Gila", "Graham", "Greenlee", "La Paz", "Maricopa", "Mohave", "Navajo",
            "Pima", "Pinal", "Santa Cruz", "Yavapai", "Yuma")  # fmt: skip
TOTAL = "TOTAL"
_HEAD_KEYS = {c.upper().replace(" ", ""): c for c in COUNTIES} | {"SANTA": "Santa Cruz", "CRUZ": "Santa Cruz", "PAZ": "La Paz"}

# the elections the volumes hold, by Arizona Memory's node: the one item read for each election (the others are
# compared with it); the 1942 general is a handwritten ledger photographed (a JPEG, not read)
ITEMS: dict[str, str] = {
    "282122": "1911 Primary", "282121": "1911 General",
    "102630": "1912 Primary", "102390": "1912 General",
    "102632": "1914 Primary", "102393": "1914 General",
    "102633": "1916 Primary", "102396": "1916 General",
    "102634": "1918 Primary", "102399": "1918 General",
    "102635": "1920 Primary", "102402": "1920 General",
    "282124": "1922 Primary", "282123": "1922 General",
    "102638": "1924 Primary", "102639": "1924 General",
    "282125": "1925 Special", "282126": "1927 Special",
    "102640": "1926 Primary", "282066": "1926 General",
    "102411": "1928 Primary", "102412": "1928 General",
    "102415": "1930 Primary", "102416": "1930 General",
    "102419": "1932 Primary", "102420": "1932 General",
    "102422": "1933 Special Primary", "282127": "1933 Special",
    "102424": "1934 Primary", "102425": "1934 General",
    "102428": "1936 Primary", "102429": "1936 General",
    "102432": "1938 Primary", "102433": "1938 General",
    "102641": "1940 Primary", "282067": "1940 General",
    "102643": "1942 Primary",
    "102645": "1944 Primary", "282128": "1944 General",
    "102646": "1946 Primary", "282073": "1946 General",
    "102647": "1948 Primary", "282072": "1948 General",
    "266196": "1950 General",
    "102649": "1952 Primary", "102648": "1952 General",
    "102651": "1954 Primary", "283937": "1954 General",
    "102653": "1956 Primary", "102652": "1956 General",
    "283938": "1958 Primary", "102654": "1958 General",
    "102656": "1960 Primary", "102655": "1960 General",
    "102658": "1962 Primary", "102657": "1962 General",
    "102660": "1964 Primary", "102659": "1964 General",
    "102662": "1966 Primary", "102661": "1966 General",
    "102664": "1968 Primary", "102663": "1968 General",
    "102666": "1970 Primary", "102665": "1970 General",
    "102668": "1972 Primary", "102667": "1972 General",
    "102670": "1974 Primary", "102672": "1976 Primary", "102674": "1978 Primary", "102676": "1980 Primary",
    "102679": "1982 Primary", "102681": "1984 Primary", "102683": "1986 Primary", "102685": "1988 Primary",
    "102687": "1990 Primary",
}  # fmt: skip
# the volumes that cover an election another item is read for: compared with it, never loaded
OTHERS: dict[str, str] = {
    "102631": "1912-1928 compilation", "102403": "1921 Report of the Secretary of State",
    "102636": "1922 General (14 counties)", "102637": "1922 Primary and General", "102650": "1952 General (November 2)",
    "325667": "1950 Election Results", "282069": "1942 General (handwritten)", "102629": "1906 territorial returns",
}  # fmt: skip


# a general's statewide offices of one seat
_STATEWIDE_OFFICES = ("Governor", "Secretary of State", "Attorney General", "State Treasurer", "State Auditor",
                      "Superintendent of Public Instruction", "State Mine Inspector")  # fmt: skip

# ---------------------------------------------------------------------------------------------------------------- words


def tsv_lines(path: Path) -> list[list[Word]]:
    """Tesseract's words (its TSV) in its own lines, each left to right."""
    out: dict[tuple[int, int, int], list[Word]] = {}
    with path.open(encoding="utf-8", errors="replace") as f:
        for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            t = (r.get("text") or "").strip()
            if r.get("level") != "5" or not t:
                continue
            x, y, w, h = (float(r[c]) for c in ("left", "top", "width", "height"))
            out.setdefault((int(r["block_num"]), int(r["par_num"]), int(r["line_num"])), []).append((x, y, x + w, y + h, t))
    return [sorted(ws) for _, ws in sorted(out.items(), key=lambda kv: _mid_y(kv[1]))]


def _mid_y(ws: Sequence[Word]) -> float:
    return sorted((w[1] + w[3]) / 2 for w in ws)[len(ws) // 2]


def layer_lines(lines: list[list[Word]], layer: list[Word]) -> list[list[Word]]:
    """The text layer's words placed on Tesseract's lines: each word on the line whose middle (the line's slope taken
    from its own words, a scan being turned a little) is nearest at the word's place, within half a line's height."""
    fits = []
    for ws in lines:
        xs = [(w[0] + w[2]) / 2 for w in ws]
        ys = [(w[1] + w[3]) / 2 for w in ws]
        h = sorted(w[3] - w[1] for w in ws)[len(ws) // 2]
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        var = sum((x - mx) ** 2 for x in xs)
        slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / var if var > 0 and len(ws) >= 3 else 0.0
        slope = max(-0.02, min(0.02, slope))
        fits.append((mx, my, slope, h))
    out: list[list[Word]] = [[] for _ in lines]
    for w in layer:
        x, y = (w[0] + w[2]) / 2, (w[1] + w[3]) / 2
        best, gap = None, None
        for i, (mx, my, slope, h) in enumerate(fits):
            d = abs(my + slope * (x - mx) - y)
            if d <= max(h * 0.6, 8) and (gap is None or d < gap):
                best, gap = i, d
        if best is not None:
            out[best].append(w)
    return [sorted(ws) for ws in out]


def page_layer(page, dpi: int = DPI) -> list[Word]:
    """The scan's own text layer (Arizona Memory's OCR), its words placed as on a page rendered at ``dpi``."""
    import pymupdf

    k = dpi / 72
    m = page.rotation_matrix
    out = []
    for w in page.get_text("words"):
        r = pymupdf.Rect(w[:4]) * m
        out.append((r.x0 * k, r.y0 * k, r.x1 * k, r.y1 * k, w[4]))
    return out


# -------------------------------------------------------------------------------------------------------------- columns


def head_of(text: str) -> str | None:
    """The column a heading word names ("MARICOPA", "M:.RICOPA", "Cochise", "TOTAL", "Totals", "Zotal"), or None."""
    t = re.sub(r"[^A-Za-z]", "", text).upper()
    if len(t) < 3:
        return None
    if t in _HEAD_KEYS:
        return _HEAD_KEYS[t]
    if re.fullmatch(r"[A-Z]?[O0]?TALS?|[A-Z]OTAL[A-Z]?|TOTAL[A-Z]{0,2}", t) and len(t) >= 4:
        return TOTAL
    best, score = None, 0.0
    for k, c in _HEAD_KEYS.items():
        if len(k) < 4:
            continue
        s = SequenceMatcher(None, t, k).ratio()
        if s > score:
            best, score = c, s
    return best if score >= 0.7 and len(t) >= 4 else None


@dataclass
class Columns:
    """A table's columns: each heading's middle across the page, left to right."""

    names: list[str]
    centres: list[float]

    def zone_start(self) -> float:
        """Where the first column's figures may begin: half the gap to the next before its middle."""
        if len(self.centres) >= 2:
            gap = min(b - a for a, b in zip(self.centres, self.centres[1:]))
            return self.centres[0] - max(gap * 0.6, 60)
        return self.centres[0] - 200

    def place(self, x: float) -> str:
        return self.names[min(range(len(self.centres)), key=lambda i: abs(self.centres[i] - x))]


def header_of(line: Sequence[Word], la_paz: bool = False) -> tuple[int, Columns] | None:
    """A line of column headings (the counties and the total): the index of its first heading word and the columns. At
    least four counties, or the total and one county (a district's own heading names only its counties)."""
    found = [(i, head_of(w[4])) for i, w in enumerate(line)]
    hits = [(i, c) for i, c in found if c]
    counties = {c for _, c in hits if c != TOTAL}
    if not (len(counties) >= 4 or (TOTAL in {c for _, c in hits} and counties)):
        return None
    names: list[str] = []
    centres: list[float] = []
    hits = [(i, c) for i, c in hits if c]
    for i, c in hits:
        w = line[i]
        x = (w[0] + w[2]) / 2
        if c is None:
            continue
        if names and names[-1] == c:  # "SANTA CRUZ" as two words: one column
            centres[-1] = (centres[-1] + x) / 2
            continue
        names.append(c)
        centres.append(x)
    return hits[0][0], _filled(Columns(names, centres), la_paz)


def _filled(cols: Columns, la_paz: bool = False) -> Columns:
    """A full heading (eight counties or more, in alphabetical order) with a county's heading misread: the county put
    where it stands in the counties' order, between its neighbours (before the first or after the last read, at their
    spacing)."""
    order = {c: i for i, c in enumerate(COUNTIES)} | {TOTAL: len(COUNTIES)}
    pairs = [(n, x) for n, x in zip(cols.names, cols.centres)]
    kept: list[tuple[str, float]] = []
    for n, x in pairs:
        if n not in {k for k, _ in kept}:
            kept.append((n, x))
    if sum(n != TOTAL for n, _ in kept) < 8 or any(order[a] > order[b] for (a, _), (b, _) in zip(kept, kept[1:])):
        # a district's few counties, or the counties in an order of the page's own (1930: Mohave, Pima, Navajo, Pinal)
        return Columns([n for n, _ in kept], [x for _, x in kept])
    la_paz = any(n == "La Paz" for n, _ in kept) or la_paz
    full = [c for c in COUNTIES if c != "La Paz" or la_paz] + [TOTAL]
    at = {n: x for n, x in kept}
    idx = [full.index(n) for n, _ in kept if n in full]
    out: list[tuple[str, float]] = []
    for k, c in enumerate(full):
        if c in at:
            out.append((c, at[c]))
            continue
        lo = max((i for i in idx if i < k), default=None)
        hi = min((i for i in idx if i > k), default=None)
        if lo is not None and hi is not None:
            x = at[full[lo]] + (at[full[hi]] - at[full[lo]]) * (k - lo) / (hi - lo)
        elif len(idx) >= 2:
            # before the first heading read or after the last: at the spacing of the two nearest
            i0, i1 = (idx[0], idx[1]) if hi is not None else (idx[-2], idx[-1])
            step = (at[full[i1]] - at[full[i0]]) / (i1 - i0)
            x = at[full[i0]] + step * (k - i0)
        else:
            continue
        out.append((c, x))
    return Columns([n for n, _ in out], [x for _, x in out])


def figure_columns(lines: Sequence[Sequence[Word]], n: int) -> list[float] | None:
    """Where the figures of a page's full rows stand, gathered into columns: their middles, left to right, where there
    are ``n`` columns."""
    xs: list[float] = []
    for line in lines:
        figs = [(w[0] + w[2]) / 2 for w in join_figures(line) if figure_options(w[4])]
        if len(figs) >= n - 5:
            xs += figs
    if not xs:
        return None
    xs.sort()
    groups: list[list[float]] = [[xs[0]]]
    for x in xs[1:]:
        if x - groups[-1][-1] > 45:
            groups.append([x])
        else:
            groups[-1].append(x)
    support = max(len(g) for g in groups)
    groups = [g for g in groups if len(g) >= max(2, support // 4)]
    return [sum(g) / len(g) for g in groups] if len(groups) == n else None


def turned_heads(turned: Sequence[Sequence[Word]], height: float) -> list[tuple[str, float, float]]:
    """The column headings of a page read turned a quarter clockwise (the 1928-1930 canvasses print the counties'
    names on their side): each as (column, its middle across the page, its middle down the page)."""
    out = []
    for line in turned:
        for w in line:
            if c := head_of(w[4]):
                out.append((c, (w[1] + w[3]) / 2, height - (w[0] + w[2]) / 2))
    return out


def columns_from_figures(
    lines: Sequence[Sequence[Word]], la_paz: bool = False, heads: Sequence[tuple[str, float, float]] = ()
) -> Columns | None:
    """A page's columns where no heading line is read: where its figures stand (``figure_columns``), each named by the
    turned heading over it (``turned_heads``), the rest in the counties' order and the total last."""
    full = [c for c in COUNTIES if c != "La Paz" or la_paz] + [TOTAL]
    centres = figure_columns(lines, len(full))
    if centres is None:
        return None
    names: list[str | None] = [None] * len(centres)
    for c, x, _ in heads:
        i = min(range(len(centres)), key=lambda k: abs(centres[k] - x))
        if abs(centres[i] - x) <= 80 and names[i] is None and c not in names:
            names[i] = c
    missing = [c for c in full if c not in names]
    slots = [i for i, n in enumerate(names) if n is None]
    for i, c in zip(slots, missing):
        names[i] = c
    return Columns([n or "" for n in names], centres)


# -------------------------------------------------------------------------------------------------------------- figures

_FIG = re.compile(r"^[.,'`]?(\d{1,3}(?:[,.]\s?\d{3})+|\d+)[.,;:'`]?$")


def figure(text: str) -> int | None:
    """A figure as printed ("1,712", "26281", "4859."); None for a word that is not one."""
    t = text.strip().replace("O", "0") if re.fullmatch(r"[\dO,.]+", text.strip()) else text.strip()
    m = _FIG.match(t)
    if not m:
        return None
    digits = re.sub(r"\D", "", m[1])
    return int(digits) if digits else None


# the letters OCR reads for a typed digit (the 1930s-1960s canvasses' typewriter face): each a digit it may be
_LOOKALIKE: dict[str, str] = {
    "B": "8", "S": "35", "s": "35", "$": "35", "§": "5", "L": "1", "l": "1", "I": "1", "i": "1", "|": "1", "!": "1",
    "]": "1", "[": "1", "O": "0", "o": "0", "D": "0", "Q": "0", "e": "2", "Z": "2", "z": "2", "A": "4", "G": "6",
    "b": "6", "g": "9", "q": "9", "T": "7", "?": "7", "t": "1", "f": "1", "&": "8", "a": "2",
}  # fmt: skip


def figure_options(text: str) -> list[int]:
    """The figures a word may be: as printed, else with the letters OCR mistakes for digits read as each digit they
    may be ("B062" 8062, "S607" 3607 or 5607); none for a word that is mostly not digits."""
    v = figure(text)
    if v is not None:
        return [v]
    t = re.sub(r"^[^\w$§|\]\[]+|[^\w?]+$", "", text.strip())
    t = t.replace(",", "").replace(".", "")
    if not t or len(t) > 7 or sum(c.isdigit() for c in t) < max(1, len(t) - 2):
        return []
    choices = [_LOOKALIKE.get(c, c if c.isdigit() else "") for c in t]
    if any(not c for c in choices):
        return []
    out = []
    for combo in itertools.product(*choices):
        if len(out) >= 8:
            break
        out.append(int("".join(combo)))
    return out


def join_figures(line: Sequence[Word]) -> list[Word]:
    """A figure split at its comma ("1,   601", "8;   750"): one word."""
    out: list[Word] = []
    for w in line:
        if (
            out
            and re.fullmatch(r"\d{3}[.,]?", w[4])
            and re.fullmatch(r"\d{1,3}[,;.]", out[-1][4])
            and w[0] - out[-1][2] < (w[3] - w[1]) * 2.5
        ):
            p = out.pop()
            w = (p[0], min(p[1], w[1]), w[2], max(p[3], w[3]), p[4][:-1] + "," + w[4])
        out.append(w)
    return out


# ------------------------------------------------------------------------------------------------------------ the rows

_PARTY_WORDS = {
    "DEMOCRATIC": "Democratic", "DEMOCRAT": "Democratic", "REPUBLICAN": "Republican", "SOCIALIST": "Socialist",
    "PROGRESSIVE": "Progressive", "PROHIBITION": "Prohibition", "INDEPENDENT": "Independent", "LABOR": "Labor",
    "COMMUNIST": "Communist", "UNION": "Union", "WORKERS": "Workers", "FARMER": "Farmer-Labor",
    "AMERICAN": "American", "INDUSTRIAL": "Industrial", "LIBERTARIAN": "Libertarian", "PEOPLES": "Peoples",
    "SOCIALISTLABOR": "Socialist Labor", "NONPARTISAN": "Nonpartisan",
}  # fmt: skip
# a party as a candidate's line prints it, in brackets before or after the name ("(D)", "(Soc)", "(Prog)", "(AIP)")
_PARTY_MARK = r"\(\s*(?P<p>[A-Za-z][A-Za-z.\- ]{0,14}?)\s*[)}\]]"
_PARTY_AFTER = re.compile(r"^(?P<name>.*?)[\s,]*" + _PARTY_MARK + r"\s*(?P<rest>.*)$")
_PARTY_BEFORE = re.compile(r"^\s*" + _PARTY_MARK + r"\s*(?P<name>.+)$")
_PARTY_LINE = re.compile(r"^\W*\(?\s*(?P<p>[A-Za-z][A-Za-z\- ]+?)(?:\s*[-–]\s*(?P<nominee>[A-Za-z. ]+))?\s*\)?\s*[:;.]?\W*$")

# the offices kept and their names as the index holds them (``canvass_results.office_of``), from the headings as the
# volumes print them; a heading that is none of these (a judge of the superior court, a county's offices) is a race
# not kept, its candidates skipped
_OFFICES: tuple[tuple[str, str], ...] = (
    (r"PRESIDENTIAL\s*ELECT|ELECTORS?\s*(?:FOR|OF)\s*PRESIDENT|PRESIDENT(?:IAL)?\s+AND\s+VICE", "Presidential Electors"),
    (r"(?:UNITED\s*STATES|U\.?\s*S\.?|ATES)\s*SENAT", "U.S. Senator"),
    (r"ONGRES|U\.?\s*S\.?\s*REP", "U.S. Representative in Congress"),
    (r"^(?:FOR\s+)?GOVERNOR\b", "Governor"),
    (r"SECRETARY\s*OF\s*STATE", "Secretary of State"),
    (r"STATE\s*AUDITOR|^AUDITOR\b", "State Auditor"),
    (r"STATE\s*TREASURER|^TREASURER\b", "State Treasurer"),
    (r"ATTORNEY\s*GENERAL", "Attorney General"),
    (r"SUP[ET]\S*\.?\s*(?:OF\s*)?PUBLIC\s*INSTRUCTION|PUBLIC\s*INSTRUCTION", "Superintendent of Public Instruction"),
    (r"CORPORATION\s*COMMISSION", "Corporation Commissioner"),
    (r"MINE\s*INSPECTOR", "State Mine Inspector"),
    (r"TAX\s*COMMISSION", "Tax Commissioner"),
    (r"(?:JUDGE|JUSTICE)S?\s*(?:OF\s*)?(?:THE\s*)?SUPREME\s*COURT", "Justice of the Supreme Court"),
    (r"(?:STATE|ATE|TATE)\s*SE[NW]|^SENATORS?\b|SENATOR\W*$", "State Senator"),
    (r"(?:STATE|ATE|TATE)\s*REP|^REPRESENTATIVES?\s*[:;.,]?$", "State Representative"),
)  # fmt: skip
_OFFICE_RES = [(re.compile(p, re.I), o) for p, o in _OFFICES]
# a heading that ends one race and starts another not kept ("JUDGE OF THE SUPERIOR COURT", "REFERENDUM MEASURE")
_OTHER_HEAD = re.compile(
    r"(?i)\b(?:JUDGE|JUSTICE|COURT|SUPERIOR|SHERIFF|ASSESSOR|RECORDER|SUPERVISOR|CLERK|ATTORNEY|COUNTY|PRECINCT|"
    r"CONSTABLE|PEACE|MEASURE|PROPOSITION|AMENDMENT|REFERRED|INITIATIVE|REFERENDUM|SCHOOL|BOARD|MAYOR|COUNCIL|"
    r"REGISTRATION|REGISTERED|VOTERS|BALLOTS|VOTES\s*CAST|DELEGATE|COMMITTEE|PRECINCT|CONSTITUTION|QUESTION)\b"
)
_DISTRICT = re.compile(
    r"(?i)\b(?:DIST(?:RICT|\.|,)?|DIV(?:ISION|\.)?)\s*(?:NO[.,]?\s*|#\s*)?(?P<n>\d{1,2}|[IlLJ](?=\s|$)|\](?=\s|$)|[Oo]ne|[Tt]wo|[Tt]hree)\b"
    r"|\b(?P<o>1st|2nd|3rd|4th|First|Second|Third|Fourth)\s*(?:CONG\w*\.?\s*)?DIST|#\s*(?P<h>\d{1,2})\b"
)
_ORDINAL = {"1st": 1, "2nd": 2, "3rd": 3, "4th": 4, "first": 1, "second": 2, "third": 3, "fourth": 4, "one": 1, "two": 2,
            "three": 3, "i": 1, "l": 1, "j": 1, "]": 1}  # fmt: skip


_FEDERAL = {"State Senator": "U.S. Senator", "State Representative": "U.S. Representative in Congress"}


def _sequenced(heading: tuple[str | None, int | None], st: dict[str, Any]) -> tuple[str | None, int | None]:
    """A legislative race's district where its heading's number is lost or misread, from the races' order (1966-1990:
    each district's Senate race, then its House race): a House race after a Senate race is that district's; a Senate
    race with no number read is the next district's. ``st`` keeps the heading before."""
    office, district = heading
    if office in _FEDERAL and st.get("year", 9999) < 1966:
        # before 1966 the counties canvassed their own Legislature: a statewide table's "SENATOR" is the U.S. Senate's
        # ("U, S, SENATOR" misread, 1911), its "REPRESENTATIVE" the Congress's ("REPRESENTATIVE TN SONGRESS", 1936)
        office = _FEDERAL[office]
    before = st.get("heading")
    if office in _LEGISLATIVE and district is None and st.get("district_line"):
        # "DISTRICT NO. 6" on a line of its own over the district's two races (1972, 1976-1990): used by them only
        district = st["district_line"]
        if office == "State Representative":
            st["district_line"] = None
        st["heading"] = (office, district)
        return office, district
    if office in _LEGISLATIVE and district is not None:
        st["district_line"] = None
    if office == "State Representative" and before and before[0] == "State Senator" and before[1]:
        district = before[1]
    elif office == "State Senator" and district is None and before and before[1] and before[0] in _LEGISLATIVE:
        district = before[1] + 1
    st["heading"] = (office, district)
    return office, district


_LEGISLATIVE = ("State Senator", "State Representative")


def office_heading(text: str) -> tuple[str | None, int | None] | None:
    """A race's heading as (office, district): ("Governor", None), ("State Senator", 5), (None, None) for a race not
    kept ("JUDGE OF THE SUPERIOR COURT"); None where the text is not a heading."""
    t = re.sub(r"\s+", " ", text).strip(" .:-_—")
    letters = re.sub(r"[^A-Za-z]", "", t)
    if len(letters) < 5:
        return None
    for rx, office in _OFFICE_RES:
        if rx.search(t):
            if office == "Justice of the Supreme Court" and re.search(r"(?i)appeals|superior", t):
                return None, None
            if office == "Attorney General" and re.search(r"(?i)county", t):
                return None, None
            d = _DISTRICT.search(t)
            district = None
            if d:
                n = d["n"] or d["o"] or d["h"]
                district = int(n) if n.isdigit() else _ORDINAL.get(n.lower())
            return office, district
    upper = sum(c.isupper() for c in letters) / len(letters)
    if _OTHER_HEAD.search(t) and (upper > 0.7 or re.search(r"(?i)^(?:judge|justice|county|proposition|referendum)", t)):
        return None, None
    return None


def party_line(text: str) -> tuple[str, str | None] | None:
    """A party's line over its candidates ("(Democratic)", "Democratic:", "REPUBLICAN PARTY", "(Democratic -
    Roosevelt)"): the party as printed and the presidential nominee an electors' slate names; None where it is not
    one."""
    t = re.sub(r"\s+", " ", text).strip()
    m = _PARTY_LINE.match(t)
    if not m:
        return None
    words = re.sub(r"(?i)\b(?:party|ticket)\b", "", m["p"]).split()
    if not words or len(words) > 3:
        return None
    key = "".join(w.upper() for w in words).replace("-", "")
    hit = _PARTY_WORDS.get(key) or next(
        (v for k, v in _PARTY_WORDS.items() if len(key) >= 5 and SequenceMatcher(None, key, k).ratio() >= 0.8), None
    )
    if not hit:
        return None
    return hit, (m["nominee"].strip() if m["nominee"] else None)


def split_party(label: str) -> tuple[str, str | None]:
    """A candidate's label as (name, party printed): "Hayden, Carl (D)", "(D) John Taylor", "H. F. Ashurst (Soc)",
    "William T. (Bill) Brooks (D)" (the last bracket that is a party's; a nickname's is the name's)."""
    t = re.sub(r"\s+", " ", label).strip(" :;_-—~'‘’`").lstrip(".")
    t = re.sub(r"(?<![A-Z])\.+$", "", t).strip()  # a speck after the name, not an initial's period
    t = re.sub(r"^[{\[]\s*([A-Z]{1,3})\s*[)}\]]", r"(\1)", t)  # "{R}", "[D)"
    t = re.sub(r"^[a-z1]?\s*([DR])[)}]\s+", r"(\1) ", t)  # its opening bracket lost ("D) Harold C. Giss", "1D}")
    if (m := _PARTY_BEFORE.match(t)) and _party_code(m["p"]):
        return m["name"].strip(), _party_code(m["p"])
    marks = [m for m in re.finditer(_PARTY_MARK, t) if _party_code(m["p"]) and len(t) - m.end() <= 4]
    if marks:
        m = marks[-1]
        return (t[: m.start()] + t[m.end() :]).strip(" ,"), _party_code(m["p"])
    # a bracket Tesseract lost ("Lewis M. Johnson €)", "Smith C)", "Mit Simms D", "John W. Murphy =D")
    if "," not in t and (m := re.search(r"\s[€(=]?([DRC])\)?$", label.strip())):  # not an initial ("John R.")
        return t[: m.start()].strip(" ,"), m[1]
    return t, None


def _party_code(p: str) -> str | None:
    """A party mark as printed, tidied ("Soc", "D", "Prog"); None for one that is not a party (a nickname's bracket)."""
    q = p.strip(" .").replace(" ", "")
    if re.fullmatch(
        r"(?i)[DRSIP]|Dem|Rep|Soc|Pro|Prog|Proh|Ind|Lab|Com|AIP|LBT|Lib|SL|SLP|SW|SWP|PRO|PEO|Peo|LRU|NP|AI|PC|LBR|USL|Comm|Un|U",
        q,
    ):
        return q if not q.islower() else q.upper()
    if q.upper() in _PARTY_WORDS:
        return _PARTY_WORDS[q.upper()]
    return None


def person_name(name: str) -> str:
    """A name as printed, surname first or not, as given name and surname: "Hayden, Carl" as "Carl Hayden", "Hunt,
    Geo. W. P." as "Geo. W. P. Hunt", "Vipperman, J. H., Jr." as "J. H. Vipperman, Jr."; Tesseract's "We" and "He" for
    a typed "W." and "H." made initials again."""
    n = re.sub(r"\s+", " ", name).strip(" ,;:_-—~*'`‘")
    n = re.sub(r"^[.\s]+|(?<![A-Z])\.+$", "", n).strip()  # a stray period, not an initial's
    n = re.sub(r"\b(?!De)([A-Z])e\b\.?(?=[\s,]|$)", r"\1.", n)
    n = re.sub(r"\b([A-Z])[,]\s", r"\1. ", n)  # "Lewis W, Douglas"
    n = re.sub(r"\s+([.,])", r"\1", n)
    if "," in n:
        sur, _, rest = n.partition(",")
        suffix = ""
        if m := re.search(r",?\s*\b(Jr|Sr|II|III|IV)\.?$", rest):
            suffix = ", " + m[1] + ("." if m[1] in ("Jr", "Sr") else "")
            rest = rest[: m.start()]
        rest = rest.strip(" ,")
        if rest and not re.fullmatch(r"(?i)jr|sr|ii|iii", rest) and re.search(r"[A-Za-z]", sur):
            n = f"{rest} {sur.strip()}{suffix}"
    n = re.sub(r"\(\s*Mrs?s?\.?\s*\)|\(Miss\)", lambda m: m[0].strip("()"), n)
    return re.sub(r"\s+", " ", n).strip()


Cells = dict[str, list[int]]  # each column's figures as a reading may have it, the likeliest first


@dataclass
class Row:
    """A candidate's row: the race's heading, the party, the name and party as printed, and each reading's figures."""

    office: str
    district: int | None
    party: str | None
    name: str
    readings: dict[str, Cells]  # each reading's figures ("ocr" Tesseract's at 300 dpi, "layer" the text layer's ...)
    page: int
    label: str = ""
    nominee: str | None = None
    county: str | None = None  # a county's legislature (before 1966): the county that elected it
    sub: int | None = None  # its House district within the county ("Dist. No. 4")
    section: str | None = None  # a primary's party heading over the race
    write_in: bool = False


def _label_and_cells(line: Sequence[Word], cols: Columns | None) -> tuple[str, Cells]:
    """A line's words left of the columns (its label) and its figures, each under the column nearest it (where two
    words stand under one heading, the nearer); a figure left of the first column is the label's (a district's
    number), and a word in the columns that is no figure is dropped."""
    words = join_figures(line)
    start = cols.zone_start() if cols else float("inf")
    label_words: list[Word] = []
    figs: list[tuple[Word, list[int]]] = []
    for w in words:
        x = (w[0] + w[2]) / 2
        opts = figure_options(w[4]) if cols and x >= start else []
        if opts:
            figs.append((w, opts))
        elif cols and x >= start and (figs or len(re.sub(r"[^A-Za-z]", "", w[4])) <= 3):
            continue  # a speck or a misread word among the figures
        else:
            label_words.append(w)
    cells: Cells = {}
    if cols:
        taken: dict[str, tuple[Word, list[int]]] = {}
        for w, opts in figs:
            c = cols.place((w[0] + w[2]) / 2)
            if c in taken:
                ci = cols.centres[cols.names.index(c)]
                prev = taken[c][0]
                if abs((w[0] + w[2]) / 2 - ci) >= abs((prev[0] + prev[2]) / 2 - ci):
                    continue
            taken[c] = (w, opts)
        cells = {c: opts for c, (_, opts) in taken.items()}
    return " ".join(w[4] for w in label_words), cells


def check(figures: dict[str, int]) -> str | None:
    """None where the counties' figures sum to the total; else how they disagree."""
    total = figures.get(TOTAL)
    if total is None:
        return "no total"
    s = sum(v for c, v in figures.items() if c != TOTAL)
    return None if s == total else f"counties sum to {s:,}, total {total:,}"


def _first(cells: Cells) -> dict[str, int]:
    return {c: v[0] for c, v in cells.items() if v}


def _strict(cells: Cells) -> bool:
    return all(len(v) == 1 for v in cells.values())


def _source(reader: str) -> str:
    """A reading's source as ``read`` names it: Tesseract's readings (each setting) "ocr", the text layer's
    "azmemory-ocr"."""
    return "azmemory-ocr" if reader == "layer" else "ocr"


def reconcile(readings: dict[str, Cells]) -> tuple[dict[str, int], str, str | None]:
    """One row's figures from its readings (Tesseract's at each setting, ``ocr`` first; the text layer's, ``layer``).
    The first reading as read whose counties sum to its total, and with it every reading that reads each figure the
    same (``read`` "ocr+azmemory-ocr", "ocr", "azmemory-ocr"); else, among each column's figures as any reading has it
    or may have it (a letter read for a digit), the one set that sums and that the readings agree with most
    ("ocr+azmemory-ocr-sum", several sets as likely: none taken); else the first reading's, unchecked, ``checks``
    saying how. Returns (figures, read, checks)."""
    firsts = {r: _first(c) for r, c in readings.items()}
    primary = firsts.get("ocr") or next(iter(firsts.values()), {})
    for r, c in readings.items():
        f = firsts[r]
        if f and _strict(c) and TOTAL in f and check(f) is None:
            same = sorted({_source(q) for q, g in firsts.items() if g == f}, key=lambda x: x != "ocr")
            return f, "+".join(same), None
    cols = sorted({c for cells in readings.values() for c in cells})
    if TOTAL not in cols:
        return primary, "ocr", check(primary)
    votes: dict[str, dict[int, int]] = {c: {} for c in cols}
    for cells in readings.values():
        for c, opts in cells.items():
            for k, v in enumerate(opts):
                votes[c][v] = votes[c].get(v, 0) + (2 if k == 0 else 0)  # a figure as read counts; a lookalike may only fill
                votes[c].setdefault(v, 0)
    options = {c: sorted(vs, key=lambda v: -vs[v])[:4] for c, vs in votes.items()}
    free = [c for c in cols if len(options[c]) > 1]
    fixed = {c: options[c][0] for c in cols if len(options[c]) == 1}
    size = 1
    for c in free:
        size *= len(options[c])
    if size <= 300_000:
        best: tuple[int, dict[str, int]] | None = None
        ties = 0
        target_free = TOTAL in free
        rest = sum(v for c, v in fixed.items() if c != TOTAL)
        for combo in itertools.product(*(options[c] for c in free)):
            trial = dict(zip(free, combo))
            total = trial[TOTAL] if target_free else fixed[TOTAL]
            if rest + sum(v for c, v in trial.items() if c != TOTAL) != total:
                continue
            score = sum(votes[c][trial[c]] for c in free)
            if best is None or score > best[0]:
                best, ties = (score, {**fixed, **trial}), 0
            elif score == best[0]:
                ties += 1
        if best is not None and not ties:
            return best[1], "ocr+azmemory-ocr-sum", None
    return primary, "ocr", check(primary)


MEASURE = "Ballot Measure"  # a ballot measure's yes or no row ("300 ----- YES", "100 Yes"): for the checks only
_MEASURE_ROW = re.compile(r"(?i)^\W*(\d{3})\b\W*(?:[-–—.~_]+\s*)*(yes|no)\b")
_NOT_A_NAME = re.compile(
    r"(?i)^\W*(?:page|november|october|september|december|august|july|june|total|totals|dated|compiled|precincts?|"
    r"registration|ballots|votes\s+cast|majority|plurality)\b|\bpage\s*\d+\s*$"
)


def _is_heading_text(text: str) -> bool:
    letters = re.sub(r"[^A-Za-z]", "", text)
    return len(letters) >= 5 and sum(c.isupper() for c in letters) / len(letters) > 0.75


def read_table(
    lines: list[list[Word]],
    others: dict[str, list[list[Word]]],
    page: int,
    state: dict[str, Any] | None = None,
    heads: Sequence[tuple[str, float, float]] = (),
) -> tuple[list[Row], dict[str, Any]]:
    """The candidates of a page of county columns, from Tesseract's lines and the other readings' words placed on
    them (``layer_lines``). ``state`` carries the race and party a page's first rows continue from the page before
    ("(Continued)")."""
    st: dict[str, Any] = dict(state or {})
    cols: Columns | None = st.get("cols")
    office, district, party, nominee = st.get("office"), st.get("district"), st.get("party"), st.get("nominee")
    section = st.get("section")  # a primary's party, over all its races ("DEMOCRATIC PARTY")
    rows: list[Row] = []
    pending: tuple[str, float] | None = None  # a candidate's name whose figures are on the next line
    if not any(header_of(line, st.get("la_paz", False)) for line in lines):
        cols = columns_from_figures(lines, st.get("la_paz", False), heads) or cols
    for i, line in enumerate(lines):
        h = header_of(line, st.get("la_paz", False))
        if h:
            at, new = h
            if len(new.names) >= 2:
                cols = new
                before = " ".join(w[4] for w in line[:at]).strip()
                if (m := re.search(r"(?i)\bDIST(?:RICT)?\W*(?:N[O0]\W*)?(\S{1,2})?\W*$", before)) and not office_heading(before):
                    # "DISTRICT 2" over its counties' columns, its races' headings below (1976-1990)
                    n = m[1] if m[1] and m[1].isdigit() else None
                    st["district_line"] = int(n) if n else (st.get("district_line") or 0) + 1
                    st["heading"] = None
                    office = None
                    pending = None
                    continue
                if before and (oh := office_heading(before)):
                    office, district = _sequenced(oh, st)
                    party = nominee = None
                pending = None
                continue
        if cols is None:
            continue
        label, figs = _label_and_cells(line, cols)
        readings = {"ocr": figs} | {k: _label_and_cells(o[i], cols)[1] for k, o in others.items() if i < len(o)}
        text = re.sub(r"\s+", " ", label).strip(" :-_—~|'‘’`").lstrip(".")
        whole = re.sub(r"\s+", " ", " ".join(w[4] for w in line)).strip()
        if (m := re.match(r"(?i)^\W*DIST(?:RICT|\.)?\W*(?:N[O0]\W*)?(\d{1,2})?\b(?P<rest>.*)$", whole)) and all(
            head_of(w) or not re.search(r"[A-Za-z]{3}", w) for w in m["rest"].split()
        ):
            st["district_line"] = int(m[1]) if m[1] else (st.get("district_line") or 0) + 1
            continue
        if len(figs) <= 1 and not text.startswith("(") and (oh := office_heading(whole)) and oh[0] and _is_heading_text(whole):
            # a race's heading whose district's number stands among the columns ("STATE REPRESENTATIVE, Dist, 2")
            office, district = _sequenced(oh, st)
            party = nominee = None
            pending = None
            continue
        if not figs:
            if not text:
                continue
            pl = party_line(text)
            if pl:
                if _is_heading_text(text) and not re.search(r"[(:]", text) and not nominee:
                    section, party = pl[0], None  # a primary's party heading
                else:
                    party, nominee = pl
                pending = None
                continue
            oh = office_heading(text)
            if oh and (_is_heading_text(text) or oh[0] is not None):
                office, district = _sequenced(oh, st)
                party = nominee = None
                pending = None
                continue
            if re.search(r"(?i)\bcontinued\b|official|canvass|compiled|secretary|page\s*\d|returns|election", text):
                continue
            if office and re.search(r"[A-Za-z]{2}", text) and len(text) <= 60:
                pending = (text, (line[0][1] + line[0][3]) / 2)
            continue
        if pending and (not text or (len(text.split()) <= 2 and not text.startswith("(") and pending[0].startswith("("))):
            text = f"{pending[0]} {text}".strip()  # a name run onto the line of its figures ("(D) Edward G. (Bunch) / Guerrero")
        pending = None
        if m := _MEASURE_ROW.match(text):
            rows.append(Row(office=MEASURE, district=None, party=None, name=f"{int(m[1])} {m[2].capitalize()}",
                            readings=readings, page=page, label=text))  # fmt: skip
            continue
        if not office or not re.search(r"[A-Za-z]{3}", text) or _NOT_A_NAME.search(text):
            continue
        if (c := head_of(text.split()[0])) and (c != TOTAL or len(text.split()) == 1):
            continue  # a row labelled by a county or the total: a table set the other way (counties down the page)
        name, printed = split_party(text)
        rows.append(
            Row(office=office, district=district, party=printed or party, name=name, readings=readings,
                page=page, label=text, nominee=nominee, section=section)
        )  # fmt: skip
    st.update(cols=cols, office=office, district=district, party=party, nominee=nominee, section=section)
    return rows, st


# -------------------------------------------------------------- the counties' Legislature, listed county by county


def _county_word(text: str) -> bool:
    t = re.sub(r"[^A-Za-z]", "", text).upper()
    return len(t) >= 4 and SequenceMatcher(None, t, "COUNTY").ratio() >= 0.6


def list_blocks(lines: Sequence[Sequence[Word]]) -> list[float]:
    """Where each column of a list page begins (the 1950-1964 Legislature: two or three columns of counties): the
    left edges of its county headings ("APACHE COUNTY:") and office lines ("Senators:"), gathered."""
    lefts: list[float] = []
    for line in lines:
        for a, b in zip(line, line[1:]):
            if head_of(a[4]) not in (None, TOTAL) and _county_word(b[4]):
                lefts.append(a[0])
        for w in line:
            if re.fullmatch(r"\W*(?:Senators?|Representatives?|Dis[tf][.,]?)\W*", w[4], re.I):
                lefts.append(w[0])
    if not lefts:
        return []
    lefts.sort()
    groups: list[list[float]] = [[lefts[0]]]
    for x in lefts[1:]:
        if x - groups[-1][-1] > 250:
            groups.append([x])
        else:
            groups[-1].append(x)
    return [min(g) - 30 for g in groups if len(g) >= 2]


def _in_block(line: Sequence[Word], blocks: Sequence[float], k: int) -> list[Word]:
    lo = blocks[k]
    hi = blocks[k + 1] if k + 1 < len(blocks) else float("inf")
    return [w for w in line if lo <= w[0] < hi]


_LIST_OFFICE = re.compile(r"(?i)^\W*(senat\w*|rep\w*sent\w*)\W*$")
_LIST_SUB = re.compile(r"(?i)^\W*Dis\w*[.,]?\s*\S{0,4}?\s*(\d{1,2})?\W*$")
_LIST_MARK = re.compile(r"\(\s*(?P<p>[A-Za-z][A-Za-z\- ]{0,10}?)\s*[)}\]]")


def read_list(
    lines: list[list[Word]], others: dict[str, list[list[Word]]], page: int, state: dict[str, Any] | None = None
) -> list[Row]:
    """The candidates of a page listing the counties' Legislature: under each county's heading, its Senators and its
    Representatives (by the county's House district, "Dist. No. 4", where it has several), a candidate a line with the
    party's letter and one figure, the county's own total."""
    blocks = list_blocks(lines)
    if not blocks:
        return []
    rows: list[Row] = []
    st = state if state is not None else {}
    county = st.get("county")
    for k in range(len(blocks)):
        office, sub = st.get("office"), st.get("sub")
        for i, line in enumerate(lines):
            ws = join_figures(_in_block(line, blocks, k))
            if not ws:
                continue
            text = " ".join(w[4] for w in ws).strip()
            if len(ws) >= 2 and _county_word(ws[1][4]) and _is_heading_text(ws[0][4] + ws[1][4]):
                # each county lists its Senators first (their line misread is still theirs: "nm ate °", 1958)
                county, office, sub = _next_county(ws[0][4], county), "State Senator", None
                continue
            if m := _LIST_OFFICE.match(text):
                office = "State Senator" if m[1].lower().startswith("sen") else "State Representative"
                sub = None
                continue
            if re.match(r"(?i)^\W*Dis[tf]", text) and len(text) <= 16:
                m = re.search(r"(\d{1,2})\W*$", text)
                sub = int(m[1]) if m else (sub or 0) + 1
                continue
            last = ws[-1]
            opts = figure_options(last[4])
            if not (county and office and opts and re.search(r"[A-Za-z]{3}", text)):
                continue
            label = " ".join(w[4] for w in ws[:-1])
            marks = list(_LIST_MARK.finditer(label))
            mark = next((m for m in reversed(marks) if _list_party(m["p"]) or re.search(r"(?i)w\w*te", m["p"])), None)
            party = _list_party(mark["p"]) if mark else None
            write_in = bool(mark and re.search(r"(?i)w\w*te", mark["p"]))
            name = (label[: mark.start()] + label[mark.end() :]) if mark else label
            readings: dict[str, Cells] = {"ocr": {county: opts}}
            for key, o in others.items():
                if i < len(o):
                    got = [
                        w for w in join_figures(_in_block(o[i], blocks, k)) if abs(w[2] - last[2]) < 120 and figure_options(w[4])
                    ]
                    if got:
                        readings[key] = {county: figure_options(got[-1][4])}
            rows.append(Row(office=office, district=sub, party=party, name=name.strip(), readings=readings, page=page,
                            label=label, county=county, sub=sub, write_in=write_in))  # fmt: skip
        st.update(county=county, office=office, sub=sub)  # the next column (or page) goes on with them
    return rows


def _next_county(word: str, before: str | None) -> str:
    """A list page's county heading: the county the word reads as, else (misread, "GREZILSE") the likeliest of the
    counties after the one before it (the pages list them alphabetically)."""
    if (c := head_of(word)) not in (None, TOTAL):
        return c
    rest = [c for c in COUNTIES if before is None or c > before] or list(COUNTIES)
    t = re.sub(r"[^A-Za-z]", "", word).upper()
    return max(rest[:3], key=lambda c: SequenceMatcher(None, t, c.upper().replace(" ", "")).ratio())


def _list_party(mark: str) -> str | None:
    """A list page's party letter as Tesseract reads its italic face: D ("D", "0", "O"), R ("R", "2", "B", "®")."""
    m = mark.strip()
    if re.fullmatch(r"[DO0]\)?|[DO0]{1,2}", m):
        return "D"
    if re.fullmatch(r"[R2B8®&P]{1,2}[f]?", m):
        return "R"
    return _party_code(m)


def reconcile_one(readings: dict[str, Cells]) -> tuple[int | None, str]:
    """A county's own race's figure from its readings (no total to sum it to): the figure as most readings read it,
    and which agree."""
    seen: dict[int, list[str]] = {}
    for r, cells in readings.items():
        for opts in cells.values():
            if len(opts) == 1:
                seen.setdefault(opts[0], []).append(r)
    if not seen:
        first = next((o[0] for c in readings.values() for o in c.values() if o), None)
        return first, "ocr"
    v = max(seen, key=lambda x: (len(seen[x]), "ocr" in seen[x]))
    return v, "+".join(sorted({_source(r) for r in seen[v]}, key=lambda x: x != "ocr"))


# -------------------------------------------------------------------------------------------------------------- volumes


def manifest(source: Path = SOURCE) -> dict[str, dict[str, str]]:
    """Arizona Memory's record of each item downloaded (node id, title, URL), by node."""
    with (source / MANIFEST).open(encoding="utf-8") as f:
        return {r["node_id"]: r for r in csv.DictReader(f, delimiter="\t")}


def _scaled(lines: list[list[Word]], k: float) -> list[Word]:
    return [(w[0] * k, w[1] * k, w[2] * k, w[3] * k, w[4]) for line in lines for w in line]


# Tesseract's readings of a page, cached as TSV beside each other: (name, settings, dpi)
READINGS = (("psm6", ["--psm", "6"], 300), ("psm4", ["--psm", "4"], 300), ("d400", ["--psm", "6"], 400))


def ocr_item(node: str, cache: Path, source: Path = SOURCE) -> int:
    """Tesseract's readings of an item's pages (``READINGS``), and of each page with no heading line read, the page
    turned a quarter (its headings set on their side); each cached, an existing one kept. Returns the pages read."""
    import os
    import subprocess
    import tempfile

    import pymupdf

    cache.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "OMP_THREAD_LIMIT": "1"}
    doc = pymupdf.open(source / "files" / f"{node}.pdf")
    n = 0
    for i, page in ((k + 1, doc[k]) for k in range(doc.page_count)):
        with tempfile.TemporaryDirectory() as tmp:
            for name, args, dpi in READINGS:
                out = cache / f"{node}_{i}_{name}"
                if out.with_suffix(".tsv").exists():
                    continue
                png = Path(tmp) / f"{dpi}.png"
                if not png.exists():
                    page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY).save(png)
                subprocess.run(["tesseract", str(png), str(out), *args, "-c", "preserve_interword_spaces=1", "tsv"],
                               capture_output=True, env=env, check=False)  # fmt: skip
                n += 1
            turn = cache / f"{node}_{i}_turn"
            if not turn.with_suffix(".tsv").exists() and not any(
                header_of(line) for line in tsv_lines(cache / f"{node}_{i}_psm6.tsv")
            ):
                m = pymupdf.Matrix(DPI / 72, DPI / 72).prerotate(90)
                png = Path(tmp) / "turned.png"
                page.get_pixmap(matrix=m, colorspace=pymupdf.csGRAY).save(png)
                subprocess.run(["tesseract", str(png), str(turn), "--psm", "11", "tsv"], capture_output=True, env=env,
                               check=False)  # fmt: skip
    return n


def halves(lines: Sequence[Sequence[Word]], width: float) -> list[float]:
    """Where a page set in columns of races divides (the 1970-1990 Legislature: "STATE SENATOR, DIST. NO. 1" or
    "DISTRICT 7" at the left margin and again past the middle, three across in 1990): the left edge of each column's
    headings after the first, less a margin; none for a page of one table."""
    starts = []
    for line in lines:
        for k, w in enumerate(line):
            nxt = line[k + 1][4] if k + 1 < len(line) else ""
            if k and w[0] - line[k - 1][2] < 150:
                continue  # not the first word of its column
            if (re.fullmatch(r"(?i)\W*STATE\W*", w[4]) and re.match(r"(?i)\W*(?:SEN|REP)", nxt)) or (
                re.fullmatch(r"(?i)\W*DIST(?:RICT|\.)?\W*", w[4]) and re.match(r"(?i)\W*(?:N[O0]\W*)?\d", nxt)
            ):
                starts.append(w[0])
    if not starts:
        return []
    starts.sort()
    groups: list[list[float]] = [[starts[0]]]
    for x in starts[1:]:
        if x - groups[-1][-1] > width * 0.12:
            groups.append([x])
        else:
            groups[-1].append(x)
    groups = [g for g in groups if len(g) >= 2]
    if len(groups) < 2 or groups[0][0] > width * 0.2:
        return []
    return [min(g) - 40 for g in groups[1:]]


def _split(lines: Sequence[Sequence[Word]], lo: float, hi: float) -> list[list[Word]]:
    return [[w for w in line if lo <= w[0] < hi] for line in lines]


def read_item(node: str, election: str, cache: Path, source: Path = SOURCE) -> list[Row]:
    """An item's candidates (and its ballot measures' rows, ``MEASURE``), page by page, from its cached readings."""
    import pymupdf

    doc = pymupdf.open(source / "files" / f"{node}.pdf")
    state: dict[str, Any] = {"la_paz": int(election[:4]) >= 1983, "year": int(election[:4])}
    listing: dict[str, Any] = {}
    rows: list[Row] = []
    for i, page in ((k + 1, doc[k]) for k in range(doc.page_count)):
        main = cache / f"{node}_{i}_psm6.tsv"
        if not main.exists():
            continue
        lines = tsv_lines(main)
        if not lines:
            continue
        others = {"layer": layer_lines(lines, page_layer(page))}
        for name, _, dpi in READINGS[1:]:
            f = cache / f"{node}_{i}_{name}.tsv"
            if f.exists():
                others[name] = layer_lines(lines, _scaled(tsv_lines(f), DPI / dpi))
        turn = cache / f"{node}_{i}_turn.tsv"
        heads = turned_heads(tsv_lines(turn), page.rect.width * DPI / 72) if turn.exists() else []
        if sum(1 for line in lines if line and head_of(line[0][4]) not in (None, TOTAL)) >= 5:
            continue  # a table set the other way (counties down the page, candidates' names turned: 1912-1918)
        cuts = halves(lines, page.rect.width * DPI / 72)
        if cuts:
            got = []
            edges = [float("-inf"), *cuts, float("inf")]
            for lo, hi in zip(edges, edges[1:]):
                part = _split(lines, lo, hi)
                keep = [k for k, line in enumerate(part) if line]
                sub = {key: [_split(o, lo, hi)[k] for k in keep] for key, o in others.items()}
                more, state = read_table([part[k] for k in keep], sub, i, state, heads)
                got += more
        else:
            got, state = read_table(lines, others, i, state, heads)
        if not any(header_of(line) for line in lines) and (listed := read_list(lines, others, i, listing)):
            got = [r for r in got if r.office == MEASURE] + listed
        rows += got
    return rows


def records(rows: Iterable[Row], election: str, url: str) -> list[dict[str, Any]]:
    """The candidates as the index loads them (``canvass_results.FIELDS``): the figures reconciled, the name given name
    first, the party as printed (a party's line "(Democratic)" over the candidate: "Democratic"). A row no reading
    gives a total for is left out (a line of the page's text read as a candidate)."""
    out = []
    for r in rows:
        if r.office == MEASURE:
            continue
        if r.county:
            v, read = reconcile_one(r.readings)
            if v is None:
                continue
            figures, checks = {r.county: v, TOTAL: v}, "a county's own race: one figure, no total to check it by"
        else:
            figures, read, checks = reconcile(r.readings)
        if TOTAL not in figures:
            continue
        name = person_name(r.name)
        if len(re.sub(r"[^A-Za-z]", "", name)) < 3:
            continue
        counties = {c: v for c, v in figures.items() if c != TOTAL}
        out.append({
            "election": election, "office": r.office, "district": r.district,
            "party": r.party or r.section, "candidate": name, "write_in": r.write_in, "winner": False,
            "votes": figures[TOTAL], "counties": counties, "checked": checks is None, "checks": checks,
            "page": r.page, "read": read, "source_url": f"{url}#page={r.page}",
        })  # fmt: skip
    return _one_nominee_a_party(out) if election.endswith(" General") else out


# a general's one-seat statewide races: two candidates of one major party in one of them is a heading misread (the
# next race's candidates run on under it: 1936's Corporation Commission under State Auditor)
_ONE_NOMINEE = (*_STATEWIDE_OFFICES, "Tax Commissioner")
_MAJOR = {"D": "D", "Dem": "D", "Democratic": "D", "R": "R", "Rep": "R", "Republican": "R"}
MISFILED = "two candidates of one party: a race's heading probably misread, its candidates run into this one"


def _one_nominee_a_party(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A general's rows, each of a one-seat statewide race that has two candidates of one major party left unchecked
    (``MISFILED``), so no winner is taken from its votes."""
    seen: dict[tuple, list[dict[str, Any]]] = {}
    for r in rows:
        if r["office"] in _ONE_NOMINEE:
            seen.setdefault((r["office"], r["district"]), []).append(r)
    for race in seen.values():
        parties = [_MAJOR.get(r["party"] or "") for r in race]
        if any(parties.count(p) > 1 for p in ("D", "R")):
            for r in race:
                r["checked"], r["checks"] = False, MISFILED
    return rows


def measure_records(rows: Iterable[Row], election: str) -> list[dict[str, Any]]:
    """The ballot measures' yes and no rows (``MEASURE``) with their totals, for the checks."""
    out = []
    for r in rows:
        if r.office != MEASURE:
            continue
        figures, read, checks = reconcile(r.readings)
        number, side = r.name.split()
        out.append({"election": election, "number": int(number), "side": side.lower(), "votes": figures.get(TOTAL),
                    "checked": checks is None, "read": read, "page": r.page})  # fmt: skip
    return out


def session_of(election: str, sessions: dict[str, int]) -> tuple[int, str]:
    """The session an election chose, whose folder its rows are written in (``sessions``: each session's slug and
    year, in the order convened): a general's or a primary's the next year's first regular session (1911's: the first
    Legislature's of 1912); an election that chose none (1912's, a special) that of its own year."""
    ey = int(election[:4])
    tries = [ey + 1] if ey % 2 == 0 and "Special" not in election else []
    tries += [ey, ey + 1]
    for y in tries:
        slug = next((s for s, sy in sessions.items() if sy == y and "regular" in s), None)
        if slug:
            return y, slug
    raise LookupError(f"{election}: no session to write it beside")


def write(rows_by_election: dict[str, list[dict[str, Any]]], out_root: Path, sessions: dict[str, int]) -> dict[str, int]:
    """Each session's rows (``canvass_results.render``), at ``<out_root>/<year>/<session>/election-results.md``."""
    from azlex_tools.elections import canvass_results

    by: dict[tuple[int, str], list[dict[str, Any]]] = {}
    for election, rows in sorted(rows_by_election.items()):
        by.setdefault(session_of(election, sessions), []).extend(rows)
    counts = {}
    for (y, slug), rows in sorted(by.items()):
        d = out_root / str(y) / slug
        d.mkdir(parents=True, exist_ok=True)
        (d / canvass_results.OUT_NAME).write_text(canvass_results.render(slug, y, rows), encoding="utf-8")
        counts[slug] = len(rows)
    return counts


# ---------------------------------------------------------------------------------------------------------------- checks

_STATEWIDE = _STATEWIDE_OFFICES
_ROSTER_OFFICE = {"Secretary of State": "Secretary of State", "Attorney General": "Attorney General",
                  "State Treasurer": "State Treasurer", "State Auditor": "State Auditor", "Governor": "Governor",
                  "Superintendent of Public Instruction": "Superintendent of Public Instruction",
                  "State Mine Inspector": "State Mine Inspector"}  # fmt: skip


def _surname(name: str) -> str:
    from azlex_tools.index import name_keys

    return name_keys(name)[0]


def _near(a: str, b: str) -> bool:
    return bool(a and b) and (a == b or (min(len(a), len(b)) >= 4 and SequenceMatcher(None, a, b).ratio() >= 0.8))


def check_sums(con) -> tuple[list[tuple[str, str, int | None, int, int]], int, int]:
    """Check (a): each contest whose candidates' county figures do not all sum to their totals (a county's own race,
    one figure, is not counted): (election, office, district, candidates, unchecked); and the contests and
    candidates read."""
    rows = con.execute(
        "SELECT election, office, district, COUNT(*), SUM(checked = 0) FROM election_results WHERE source_url LIKE"
        " '%azmemory%' AND (checks IS NULL OR checks NOT LIKE 'a county%') GROUP BY election, office, district"
        " ORDER BY election_year, election, office, district"
    ).fetchall()
    return [r for r in rows if r[4]], len(rows), sum(r[3] for r in rows)


def check_rosters(con) -> list[dict[str, Any]]:
    """Check (b), the Legislature: for each general election read with legislative races, the members of the
    Legislature it seated (the session the rows are beside) against its races' leaders, by district (1966 on) or by
    county (before): the members found among the candidates, and of those, how many led their race (within its
    seats: one Senator, two Representatives a district; a county's members of the chamber)."""
    out = []
    for (election,) in con.execute(
        "SELECT DISTINCT election FROM election_results WHERE source_url LIKE '%azmemory%' AND election LIKE '% General'"
        " AND office IN ('State Senator', 'State Representative') ORDER BY election_year"
    ).fetchall():
        slug = con.execute("SELECT session_slug FROM election_results WHERE election = ? LIMIT 1", (election,)).fetchone()[0]
        ey = int(election[:4])
        cands = con.execute(
            "SELECT office, district, counties, candidate, votes FROM election_results WHERE election = ? AND office IN"
            " ('State Senator', 'State Representative')",
            (election,),
        ).fetchall()
        races: dict[tuple, list] = {}
        for office, district, counties, cand, votes in cands:
            county = next(iter(json.loads(counties))) if ey < 1966 and counties and len(json.loads(counties)) == 1 else None
            races.setdefault((office, district if ey >= 1966 else None, county), []).append((votes or 0, _surname(cand)))
        members = con.execute("SELECT chamber, district, counties, name FROM members WHERE session_slug = ?", (slug,)).fetchall()
        found = led = 0
        for chamber, district, counties, name in members:
            office = "State Senator" if chamber == "senate" else "State Representative"
            sk = _surname(name)
            if ey >= 1966:
                pool = [races.get((office, district, None), [])]
                seats = 1 if chamber == "senate" else 2
            else:
                pool = [v for (o, _, c), v in races.items() if o == office and c and c.lower() in (counties or "").lower()]
                seats = sum(1 for m in members if m[0] == chamber and (m[2] or "") == (counties or ""))
            hit = [(rank, race) for race in pool for rank, (_, s) in enumerate(sorted(race, reverse=True)) if _near(s, sk)]
            if hit:
                found += 1
                led += any(rank < seats for rank, _ in hit)
        out.append({"election": election, "session": slug, "members": len(members), "found": found, "led": led,
                    "races": len(races)})  # fmt: skip
    return out


def check_officers(con) -> list[tuple[str, str, str, str, str]]:
    """Check (b), the statewide officers: each general's leader in a statewide race against the officer the index
    holds for the session the election seated (``officials``, from 1936; the Governor before then by the acts'
    signatures): (election, office, leader, holder, verdict)."""
    out = []
    for election, office in con.execute(
        "SELECT DISTINCT election, office FROM election_results WHERE source_url LIKE '%azmemory%' AND election LIKE"
        f" '% General' AND office IN ({','.join('?' * len(_STATEWIDE))}) ORDER BY election_year, office",
        _STATEWIDE,
    ).fetchall():
        if con.execute(
            "SELECT 1 FROM election_results WHERE election = ? AND office = ? AND checked = 0", (election, office)
        ).fetchone():
            out.append((election, office, "", "", "not every candidate's figures sum: no leader taken"))
            continue
        lead = con.execute(
            "SELECT candidate, session_slug, year FROM election_results WHERE election = ? AND office = ? ORDER BY votes"
            " DESC LIMIT 1",
            (election, office),
        ).fetchone()
        holders = [
            n for (n,) in con.execute("SELECT name FROM officials WHERE session_slug = ? AND office = ?", (lead[1], office))
        ]
        if not holders and office == "Governor":
            holders = [n for (n,) in con.execute("SELECT DISTINCT name FROM governor_signatures WHERE year = ?", (lead[2],))]
        if not holders:
            out.append((election, office, lead[0], "", "no officer in the index"))
            continue
        ok = any(_near(_surname(lead[0]), _surname(h)) for h in holders)
        out.append((election, office, lead[0], "; ".join(sorted(set(holders))), "agrees" if ok else "differs"))
    return out


def check_measures(con, readings: Path) -> tuple[list[tuple], int]:
    """Check (c): each ballot measure's yes and no as these volumes print them against ``ballot_measures``: (year,
    number, yes read, no read, yes indexed, no indexed, verdict); and the measures read."""
    read: dict[tuple[int, int], dict[str, int | None]] = {}
    for line in readings.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        if not r.get("measure") or r.get("votes") is None:
            continue
        y = int(r["election"][:4])
        n = r["number"] if r["side"] == "yes" else r["number"] - 1
        read.setdefault((y, n), {})[r["side"]] = r["votes"]
    out = []
    for (y, n), v in sorted(read.items()):
        # ``ballot_measures.election`` is the election's year (``year`` the session's); a number can be on two
        # ballots in a year (1950's general and its special): either agreeing
        got = con.execute(
            "SELECT yes, no FROM ballot_measures WHERE number = ? AND substr(election, 1, 4) = ? AND yes IS NOT NULL",
            (n, str(y)),
        ).fetchall()
        if not got:
            out.append((y, n, v.get("yes"), v.get("no"), None, None, "not in ballot_measures"))
            continue
        same = [g for g in got if v.get("yes") in (None, g[0]) and v.get("no") in (None, g[1])]
        yes, no = (same or got)[0]
        out.append((y, n, v.get("yes"), v.get("no"), yes, no, "agrees" if same else "differs"))
    return out, len(read)


# the other volumes read for check (d), and the elections' years each covers
COMPARED: dict[str, tuple[int, ...]] = {"102636": (1922,), "102637": (1922,), "102403": (1920,), "102650": (1952, 1954)}


def compare_volumes(con, others: dict[str, list[dict[str, Any]]]) -> list[tuple[str, int, int, int]]:
    """Check (d): another volume's candidates (``COMPARED``) against the rows loaded for the same years, matched by
    office and surname: (volume, candidates with a total, matched, agreeing totals)."""
    out = []
    for vol, recs in others.items():
        years = COMPARED[vol]
        loaded = con.execute(
            f"SELECT office, candidate, votes FROM election_results WHERE election_year IN ({','.join('?' * len(years))})",
            years,
        ).fetchall()
        matched = agree = 0
        for r in recs:
            hit = [v for o, c, v in loaded if o == r["office"] and _near(_surname(c), _surname(r["candidate"]))]
            if hit:
                matched += 1
                agree += r["votes"] in hit
        out.append((vol, len(recs), matched, agree))
    return out


def compilation_measures(cache: Path, node: str = "102631") -> list[tuple[int, int, str, int]]:
    """The 1912-1928 compilation's measures (each "316 YES 10,995" after a heading "Voted on at General Election,
    November 3, 1914"): (year, number, side, votes), as Tesseract reads them."""
    out = []
    year = None
    for path in sorted(cache.glob(f"{node}_*_psm6.tsv"), key=lambda p: int(p.name.split("_")[1])):
        for line in tsv_lines(path):
            text = " ".join(w[4] for w in line)
            if m := re.search(r"(19[12]\d)", text):
                year = int(m[1])
            if year and (m := re.match(r"^\W*(\d{3})\s+(YES|NO)\W+([\d,.]+)\W*$", text, re.I)):
                v = figure(m[3])
                if v is not None:
                    out.append((year, int(m[1]), m[2].lower(), v))
    return out


# check (e): contests read against the page images by eye (election, office, district, page, what the page shows)
SPOT_CHECKS: tuple[tuple[str, str, int | None, int, str], ...] = (
    ("1912 Primary", "U.S. Representative in Congress", None, 1, "totals 3,614, 1,034, 1,680, 453 as read"),
    ("1926 General", "U.S. Senator", None, 1, "Hayden 44,591, Cameron 31,845 as read"),
    ("1936 General", "Governor", None, 2, "Stanford 87,678, Campbell 36,114, Lindeman 260 as read; Stanford's name misread"),
    ("1936 General", "Secretary of State", None, 2, "Kerby 80,439, McQuillan 34,864 as read"),
    ("1936 General", "U.S. Representative in Congress", None, 2, "the four totals as read (its heading misread until the pre-1966 rule)"),
    ("1946 General", "Governor", None, 1, "Osborn 73,595, Brockett 48,867 and every county as read; \"Bruce DL.\" misread"),
    ("1958 General", "State Senator", None, 1, "Apache: Greer 1,712, Lockhart 1,691 as read; Representatives' rows filed as Senators (misread line)"),
    ("1972 General", "State Mine Inspector", None, 3, "Taylor 256,764, McCutchan 310,128 as read; \"Jorn\" for John"),
    ("1972 General", "Tax Commissioner", None, 3, "Kennedy 302,418, Freestone 279,242 as read"),
    ("1990 Primary", "State Senator", 1, 4, "Hays 10,167, Springer 10,370 (the text layer's, Tesseract read 16,370) as read"),
)  # fmt: skip


def review(db: Path, readings: Path, cache: Path, source: Path = SOURCE) -> str:
    """The checks' report (counts only): (a) the contests whose counties do not sum; (b) the winners against the
    rosters and the officers; (c) the ballot measures; (d) the volumes read twice; (e) the contests checked by eye."""
    import sqlite3

    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    lines = ["# Elections 1911-1990 from Arizona Memory's returns: checks", "",
             "Generated by `azlex_tools.elections.historical_canvass review` on the rebuilt index. Counts only.", ""]  # fmt: skip
    per = con.execute(
        "SELECT election, COUNT(*), SUM(checked), COUNT(DISTINCT office || '|' || COALESCE(district, '') || '|' ||"
        " CASE WHEN checks LIKE 'a county%' THEN counties ELSE '' END) FROM election_results WHERE source_url LIKE"
        " '%azmemory%' GROUP BY election ORDER BY election_year, election"
    ).fetchall()
    lines += ["## The elections read", "", "| election | candidates | checked | contests |", "|---|---|---|---|"]
    lines += [f"| {e} | {n} | {c} | {k} |" for e, n, c, k in per]
    bad, contests, cands = check_sums(con)
    lines += ["", "## (a) County figures against the printed total", "",
              f"{contests} contests with county columns ({cands} candidates); {contests - len(bad)} sum for every "
              f"candidate; {len(bad)} have at least one candidate whose counties do not sum to the total as read "
              "(the figures kept as read, `checked` no, `checks` saying how):", "",
              "| election | office | district | candidates | not summing |", "|---|---|---|---|---|"]  # fmt: skip
    lines += [f"| {e} | {o} | {d or ''} | {n} | {u} |" for e, o, d, n, u in bad]
    county = con.execute(
        "SELECT COUNT(*) FROM election_results WHERE source_url LIKE '%azmemory%' AND checks LIKE 'a county%'"
    ).fetchone()[0]
    lines += ["", f"A county's own legislative race (before 1966) prints one figure, the county's: {county} candidates, "
              "nothing to sum, never `checked`.", ""]  # fmt: skip
    lines += ["## (b) Winners against the index", "", "### The Legislature against the rosters", "",
              "The members of the Legislature each general seated, found among its candidates (same race, surname "
              "alike), and how many of those led their race within its seats.", "",
              "| election | session | members | found | led | races read |", "|---|---|---|---|---|---|"]  # fmt: skip
    for r in check_rosters(con):
        lines.append(f"| {r['election']} | {r['session']} | {r['members']} | {r['found']} | {r['led']} | {r['races']} |")
    officers = check_officers(con)
    tally: dict[str, int] = {}
    for *_, verdict in officers:
        tally[verdict] = tally.get(verdict, 0) + 1
    lines += ["", "### Statewide officers against the officeholders", "",
              "The leader of each statewide race in a general against the officer the index holds for the session it "
              "seated (`officials` from 1936; for the Governor before then, the acts' signatures): "
              + ", ".join(f"{n} {k}" for k, n in sorted(tally.items())) + ".", "",
              "| election | office | |", "|---|---|---|"]  # fmt: skip
    lines += [f"| {e} | {o} | {v} |" for e, o, _, _, v in officers if v != "agrees"]
    first = con.execute(
        "SELECT office, candidate, votes, checked FROM election_results WHERE election = '1911 General'"
        " ORDER BY office, votes DESC"
    ).fetchall()
    lines += ["", "### 1911-1912: the territory's last election and the state's first", "",
              "The first state election (December 12, 1911) seated the first Legislature and the officers who took "
              "office at statehood (February 14, 1912); its rows are beside the first Legislature's regular session. "
              "Each race read:", ""]  # fmt: skip
    by_office: dict[str, list[tuple[str, int, int]]] = {}
    for office, cand, votes, checked in first:
        by_office.setdefault(office, []).append((cand, votes, checked))
    for office, cands in by_office.items():
        if all(c for *_, c in cands):
            lines.append(f"- {office}: {len(cands)} candidates, every one summing")
        else:
            lines.append(f"- {office}: {len(cands)} candidates, {sum(not c for *_, c in cands)} not summing: no leader taken")
    gov = [n for (n,) in con.execute("SELECT DISTINCT name FROM governor_signatures WHERE year = 1912")]
    lines += [f"- the 1912 acts' Governor in the index: {len(gov)} named",
              "- the 1906 territorial returns (node 102629) are left out: no state session to place them beside.", ""]  # fmt: skip
    measures, n_read = check_measures(con, readings)
    mt: dict[str, int] = {}
    for *_, v in measures:
        mt[v] = mt.get(v, 0) + 1
    lines += ["## (c) Ballot measures against ballot_measures", "",
              f"{n_read} measures' yes and no rows read from these volumes: " + ", ".join(f"{n} {k}" for k, n in sorted(mt.items())) + ".", "",
              "| year | number | yes read | no read | yes indexed | no indexed | |", "|---|---|---|---|---|---|---|"]  # fmt: skip
    lines += [f"| {y} | {n} | {a} | {b} | {c} | {d} | {v} |" for y, n, a, b, c, d, v in measures if v != "agrees"]
    others = {}
    for node in COMPARED:
        if (source / "files" / f"{node}.pdf").exists():
            others[node] = [r for r in records(read_item(node, f"{COMPARED[node][0]} General", cache, source), "", "")]
    lines += ["", "## (d) The same election in two volumes", "",
              "Candidates of the other volumes, matched to the rows loaded for the same years by office and surname:", "",
              "| volume | candidates read | matched | same total |", "|---|---|---|---|"]  # fmt: skip
    for vol, n, matched, agree in compare_volumes(con, others):
        lines.append(f"| {vol} {OTHERS.get(vol, '')} | {n} | {matched} | {agree} |")
    comp = compilation_measures(cache)
    year_read: dict[tuple[int, int, str], int] = {}
    for line in readings.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        if r.get("measure") and r.get("votes") is not None:
            year_read[(int(r["election"][:4]), r["number"], r["side"])] = r["votes"]
    agree_year = sum(1 for y, n, side, v in comp if year_read.get((y, n, side)) == v)
    in_year = sum(1 for y, n, side, _ in comp if (y, n, side) in year_read)
    agree_bm = 0
    in_bm = 0
    for y, n, side, v in comp:
        num = n if side == "yes" else n - 1
        got = con.execute(
            "SELECT yes, no FROM ballot_measures WHERE number = ? AND substr(election, 1, 4) = ? AND yes IS NOT NULL",
            (num, str(y)),
        ).fetchall()
        if got:
            in_bm += 1
            agree_bm += any((g[0] if side == "yes" else g[1]) == v for g in got)
    lines += ["", f"The 1912-1928 compilation (node 102631) prints the measures' totals: {len(comp)} yes or no totals "
              f"read from it; {in_year} also read from a year's volume, {agree_year} the same; {in_bm} in "
              f"ballot_measures, {agree_bm} the same. Its candidates' pages are not read.", ""]  # fmt: skip
    lines += ["## (e) Contests checked against the page images", ""]
    if SPOT_CHECKS:
        lines += ["| election | office | district | page | the page |", "|---|---|---|---|---|"]
        lines += [f"| {e} | {o} | {d or ''} | {p} | {t} |" for e, o, d, p, t in SPOT_CHECKS]
    unread = [f"{n} ({OTHERS[n]})" for n in ("282069", "325667", "102629") if n in OTHERS]
    lines += ["", "## Not read", "", "- " + "; ".join(unread),
              "- volumes read but with no candidates found: "
              + ", ".join(f"{k} ({v})" for k, v in ITEMS.items() if v not in {e for e, *_ in per}), ""]  # fmt: skip
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("step", choices=("ocr", "read", "write", "review"))
    ap.add_argument("--report", type=Path, help="review: where the report is written")
    ap.add_argument("--source", type=Path, default=SOURCE, help="the downloads (files/<node>.pdf and the manifest)")
    ap.add_argument("--cache", type=Path, default=CACHE, help="Tesseract's readings")
    ap.add_argument("--out", type=Path, default=OUT_ROOT)
    ap.add_argument("--items", nargs="*", help="these nodes only")
    ap.add_argument("--db", type=Path, default=Path("dist/azlex.sqlite"), help="the index whose sessions are known")
    args = ap.parse_args(argv)
    items = {k: v for k, v in ITEMS.items() if not args.items or k in args.items}
    if args.step == "ocr":
        for node in items:
            if (args.source / "files" / f"{node}.pdf").exists():
                print(node, ocr_item(node, args.cache, args.source), file=sys.stderr)
        return 0
    meta = manifest(args.source)
    readings = args.out / "readings.jsonl"
    if args.step == "review":
        text = review(args.db, readings, args.cache, args.source)
        if args.report:
            args.report.write_text(text, encoding="utf-8")
        else:
            print(text)
        return 0
    if args.step == "read":
        args.out.mkdir(parents=True, exist_ok=True)
        with readings.open("w", encoding="utf-8") as f:
            for node, election in items.items():
                rows = read_item(node, election, args.cache, args.source)
                recs = records(rows, election, meta[node]["url"])
                for r in recs:
                    f.write(json.dumps({"node": node, **r}, ensure_ascii=False) + "\n")
                for m in measure_records(rows, election):
                    f.write(json.dumps({"node": node, "measure": True, **m}, ensure_ascii=False) + "\n")
                print(f"{node} {election}: {len(recs)} candidates, {sum(r['checked'] for r in recs)} checked", file=sys.stderr)
        return 0
    import sqlite3

    con = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    sessions = dict(con.execute("SELECT slug, year FROM sessions ORDER BY convened").fetchall())
    by: dict[str, list[dict[str, Any]]] = {}
    for line in readings.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        if r.get("measure"):
            continue
        r.pop("node")
        by.setdefault(r["election"], []).append(r)
    for slug, n in write(by, args.out, sessions).items():
        print(f"{slug}: {n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
