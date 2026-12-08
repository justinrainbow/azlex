"""Turn locally saved Arizona Memory Project PDFs into Markdown.

    uv run azlex-ingest data/azmemory/pdf [--manifest data/azmemory/manifest.json] [--out ars]

Pass 1 writes one Markdown file per PDF page (the faithful record of the
embedded OCR text layer, or of a local Tesseract pass with ``--ocr``).
Pass 2 splits that text into sections using the
numbering conventions of each volume family, after stripping running heads,
re-flowing hard-wrapped lines and repairing end-of-line hyphenation
(see textclean.py); those files are marked `heuristic: true` and keep the
page range they came from. Each chapter also gets a `chapter.md` holding the
act's heading and preamble (and the whole act when it has no sections).
Where the OCR cache holds a page with its struck-through words marked
(``pNNNN.marked.txt``), the page file and the units split from it show
that wording in place as ``~~deleted~~``; the split itself is always made
on the clean text (see deletions.py).

PDFs are expected as <node_id>.pdf; metadata comes from the manifest that
azmemory_collect.js produced in the browser.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import itertools
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

from slugify import slugify

from azlex.sessions import ordinal, ordinal_word_to_int
from azlex_tools import frontmatter
from azlex_tools.frontmatter import write_if_changed
from azlex_tools.ocr import deletions, ocrfix, textclean

AZMEMORY = "https://azmemory.azlibrary.gov/nodes/view/"
_YEAR_RE = re.compile(r"\b(18[89]\d|19\d{2}|20\d{2})\b")
# Session-law titles come in many shapes, e.g.
#   Session laws, State of Arizona, 1912, First Legislature, Regular Session
#   Session laws, State of Arizona, 1931-32, Tenth Legislature, 1st Special Session
#   Session laws, State of Arizona, 1980 Thirty-Fourth Legislature, 2nd Regular Session
#   Session laws, State of Arizona, 1973, Volume 2, Thirty-First Legislature, 1st Regular Session, Chapters 136 to End
#   Session laws, State of Arizona, 1944, Acts of the Sixteenth Legislature, 1st and 2nd Special Sessions
_SL_PREFIX_RE = re.compile(r"^Session laws,?\s+State of Arizona,?\s+(\d{4})(?:-(\d{2,4}))?\b(.*)$", re.I)
_LEG_RE = re.compile(r"([A-Za-z]+(?:-[A-Za-z]+)?|\d+(?:st|nd|rd|th))\s+Legislature", re.I)
_SESS_RE = re.compile(r"((?:\d+(?:st|nd|rd|th)?\s+)?(?:and\s+\d+(?:st|nd|rd|th)?\s+)?(?:Regular|Special)(?:\s+Sessions?)?)", re.I)
_VOL_RE = re.compile(r"Volume\s+(\d+)", re.I)
_CHAPTERS_RE = re.compile(r"Chapters?\s+(\d+)\s+to\s+(?:Chapters?\s+)?(\d+|End)", re.I)


@dataclass
class Volume:
    node_id: str
    title: str
    year: int
    kind: str  # session-laws | code | ars-title | other
    session_slug: str | None
    volume_slug: str
    legislature: int | None = None
    legislatures: list[int] = field(default_factory=list)  # every legislature the title names
    year_end: int | None = None  # "1950-1951": the later year

    @property
    def rel_dir(self) -> Path:
        base = Path(str(self.year))
        if self.session_slug:
            return base / self.session_slug / self.volume_slug
        return base / self.volume_slug


def _session_laws(node_id: str, title: str, m: re.Match) -> Volume:
    year, rest = int(m.group(1)), m.group(3)
    year_end = None
    if m.group(2):  # "1950-1951" or "1931-32"
        tail = int(m.group(2))
        year_end = tail if tail > 99 else year - year % 100 + tail
    legs = [n for n in (ordinal_word_to_int(x) for x in _LEG_RE.findall(rest)) if n]
    leg = legs[0] if legs else None
    sess_m = _SESS_RE.search(rest)
    if sess_m:
        phrase = re.sub(r"\s+", " ", sess_m.group(1)).strip()
        if "session" not in phrase.lower():
            phrase += " Session"
    else:
        phrase = "Session"
    leg_part = f"{ordinal(leg)} Legislature" if leg else "Legislature"
    session_slug = slugify(f"{leg_part} {phrase}")
    parts = ["session-laws"]
    if vol := _VOL_RE.search(rest):
        parts.append(f"volume-{vol.group(1)}")
    if ch := _CHAPTERS_RE.search(rest):
        parts.append(f"chapters-{ch.group(1)}-to-{ch.group(2).lower()}")
    if "corrected edition" in rest.lower():
        parts.append("corrected-edition")
    return Volume(node_id, title, year, "session-laws", session_slug, "-".join(parts), leg, legs, year_end)


_SESSION_CUE = re.compile(
    r"\b(First|FIRST|Second|SECOND|Third|THIRD|Fourth|FOURTH|Fifth|FIFTH|Sixth|SIXTH|Seventh|SEVENTH|Eighth|EIGHTH"
    r"|Ninth|NINTH|Tenth|TENTH|\d{1,2}(?:st|nd|rd|th|ST|ND|RD|TH))\s+(Regular|REGULAR|Special|SPECIAL)\s+(?:Session|SESSION)\b"
)
_SESSION_CUE_SKIP = re.compile(
    r"\b(?:of|at|by|in|to|the|laws|chapter|ch\.)\s+\S*\s*$", re.I
)  # "...passed at the Fourth Special Session"
_LEG_CUE = re.compile(
    r"\b([A-Z][a-z]+(?:-[A-Za-z]+)?|[A-Z]+(?:-[A-Z]+)?|\d{1,2}(?:st|nd|rd|th|ST|ND|RD|TH))\s+(?:Legislature|LEGISLATURE)\b"
)
_COMBINED_SESSIONS = re.compile(r"(\d+(?:st|nd|rd|th))-and-\d+(?:st|nd|rd|th)-(regular|special)-sessions")
_SESSION_LOOKBACK = 8  # pages before a run's first chapter that may carry its title page


def running_heads(pages: list[str], min_pages: int = 3) -> frozenset[str]:
    """Lines printed on at least ``min_pages`` pages: running heads such as
    "First Special Session", which must not vote for a session."""
    seen: dict[str, int] = {}
    for text in pages:
        for line in {re.sub(r"\s+", " ", l.strip()) for l in text.splitlines() if l.strip()}:
            seen[line] = seen.get(line, 0) + 1
    return frozenset(l for l, n in seen.items() if n >= min_pages)


def detect_session(
    vol: Volume, pages: list[str], first_page: int, last_page: int, ignore: frozenset[str] = frozenset()
) -> tuple[str | None, int]:
    """The (session slug, year) for a numbering run of ``vol``, read from the session
    named on title lines between ``first_page`` and ``last_page`` (1-based,
    inclusive): "FIRST SPECIAL SESSION OF THE", "Second Special Session Convened".
    Only capitalised cues count, so a mention in running text ("passed at the
    fourth special session of") does not. The legislature is read the same way
    when the title names several ("Nineteenth Legislature ... and Twentieth
    Legislature"), and a later legislature takes the title's later year. The slug
    is None when the pages name no session, or several equally often."""
    sessions: dict[str, int] = {}
    legs: dict[int, int] = {}
    window = pages[max(first_page, 1) - 1 : max(last_page, 0)]
    chapter_pat = PATTERNS["session-laws"]["chapter"]
    for i, text in enumerate(window):
        lines = text.splitlines()
        if i == len(window) - 1:
            # the last page is the run's first chapter page: only its lines above the heading are
            # title matter; the act's own title may name other sessions ("EXPENSES OF THE FIRST
            # SPECIAL SESSION")
            lines = list(itertools.takewhile(lambda l: not chapter_pat.match(l), lines))
        for line in lines:
            line = line.strip()
            if len(line) > 90 or re.sub(r"\s+", " ", line) in ignore:
                continue
            if (m := _SESSION_CUE.search(line)) and not _SESSION_CUE_SKIP.search(line[: m.start()]):
                word = m.group(1)
                n = int(re.sub(r"\D", "", word)) if word[0].isdigit() else ordinal_word_to_int(word.lower().capitalize())
                if n:
                    phrase = f"{ordinal(n)} {m.group(2).title()} Session"
                    sessions[phrase] = sessions.get(phrase, 0) + 1
            if len(vol.legislatures) > 1 and (m := _LEG_CUE.search(line)):
                word = m.group(1)
                n = int(re.sub(r"\D", "", word)) if word[0].isdigit() else ordinal_word_to_int(word.lower().capitalize())
                if n in vol.legislatures:
                    legs[n] = legs.get(n, 0) + 1
    leg, year = vol.legislature, vol.year
    if legs:
        best_leg = sorted(legs.items(), key=lambda kv: -kv[1])
        if len(best_leg) == 1 or best_leg[0][1] > best_leg[1][1]:
            leg = best_leg[0][0]
            if vol.year_end and leg == max(vol.legislatures):
                year = vol.year_end
    if not sessions:
        return None, year
    best = sorted(sessions.items(), key=lambda kv: -kv[1])
    if len(best) > 1 and best[0][1] == best[1][1]:
        return None, year
    leg_part = f"{ordinal(leg)} Legislature" if leg else "Legislature"
    return slugify(f"{leg_part} {best[0][0]}"), year


def run_session_slug(vol: Volume, pages: list[str], first_page: int, last_page: int) -> str | None:
    return detect_session(vol, pages, first_page, last_page)[0]


def session_dirs_for_runs(vol: Volume, pages: list[str], units: list[dict], out: Path) -> dict[int, tuple[Path, str | None]]:
    """Where each numbering run's ``sections/`` tree goes. Run 1 stays in the volume's
    own directory unless the title names several sessions ("1st and 2nd Special
    Sessions") and the pages name one; a later run is a further session bound into
    the volume and goes under that session's slug beside the volume, or under
    ``<volume slug>-run-N`` when the pages do not say which session it is. The
    title page is looked for on the pages before the run's first chapter page."""
    vol_dir = out / vol.rel_dir
    if not units:
        return {1: (vol_dir, None)}  # nothing recognised (1958 1st special session: 17 pages, no headings)
    runs = sorted({u.get("run", 1) for u in units})
    first_page = {r: min(min(u["pages"]) for u in units if u.get("run", 1) == r) for r in runs}
    combined_title = "-and-" in (vol.session_slug or "")
    dirs: dict[int, tuple[Path, str | None]] = {}
    ignore = running_heads(pages) if len(runs) > 1 or combined_title else frozenset()
    for i, r in enumerate(runs):
        if r == 1 and not combined_title or vol.kind != "session-laws":
            dirs[r] = (vol_dir, None)
            continue
        # the title page sits a few pages before the run's first chapter, or at the top of its first page
        lo = 1 if i == 0 else max(first_page[runs[i - 1]] + 1, first_page[r] - _SESSION_LOOKBACK)
        slug, year = detect_session(vol, pages, lo, first_page[r], ignore)
        if slug is None and r == 1:
            # the front matter names every bound session equally often: the first run is the first named
            slug = _COMBINED_SESSIONS.sub(r"\1-\2-session", vol.session_slug or "")
            if slug == vol.session_slug:
                dirs[r] = (vol_dir, None)
                continue
        if slug is None:
            slug = f"{vol.session_slug}-run-{r}"
        if slug == vol.session_slug and year == vol.year:
            dirs[r] = (vol_dir, None)
        else:
            dirs[r] = (out / str(year) / slug / vol.volume_slug, slug)
    return dirs


def classify(node_id: str, title: str) -> Volume:
    title = re.sub(r"\s+", " ", title).strip()
    m = _SL_PREFIX_RE.match(title)
    if m:
        return _session_laws(node_id, title, m)

    years = [int(y) for y in _YEAR_RE.findall(title)]
    year = max(years) if years else 0
    lowered = title.lower()
    if (
        "revised statutes title" in lowered
        or re.search(r"arizona revised statutes[.,]?\s+title\s+\d+", lowered)
        or re.search(r"^\d{4} arizona revised statutes, title", lowered)
    ):
        kind = "ars-title"
    elif any(k in lowered for k in ("revised code", "revised statutes", "arizona code", "compiled laws", "code,")):
        kind = "code"
    else:
        kind = "other"
    return Volume(node_id, title, year, kind, None, slugify(title)[:120] or node_id)


# Catalogue errors in the library's titles, by node id: (as catalogued, as printed). The 1953
# regular session is the Twenty-First Legislature's; the catalogue's "Twentieth" collided with
# the real 1951 book under one session slug.
CATALOGUE_FIXES: dict[str, tuple[str, str]] = {
    "252936": ("Twentieth Legislature", "Twenty-First Legislature"),
}


def classify_all(titles: dict[str, str]) -> dict[str, Volume]:
    """Classify every manifest entry; volumes that would share a folder get
    their node id appended so no two PDFs ever write to the same place."""
    titles = {n: (t.replace(*CATALOGUE_FIXES[n]) if n in CATALOGUE_FIXES else t) for n, t in titles.items()}
    vols = {node_id: classify(node_id, title) for node_id, title in titles.items()}
    by_dir: dict[Path, list[str]] = {}
    for node_id, v in vols.items():
        by_dir.setdefault(v.rel_dir, []).append(node_id)
    for ids in by_dir.values():
        if len(ids) > 1:
            for node_id in ids:
                vols[node_id].volume_slug += f"-node-{node_id}"
    return vols


def load_manifest(path: Path | None) -> dict[str, str]:
    if not path or not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    items = data.get("items", data if isinstance(data, list) else [])
    return {str(i["node_id"]): i["title"] for i in items}


# ---- section split heuristics ------------------------------------------------

PATTERNS = {
    # Act headings are printed in capitals on a line of their own; mixed-case
    # "Chapter IV, Title LXII of the Revised Statutes" is a cross-reference.
    "session-laws": {
        # OCR spellings seen in print: CHAPTER, CHAP TER, CHAFTER, CHARTER, GHAPTER, CHAPTL R, CHAPTRR, CHAT R, CH.APTER, a leading quote;
        # a margin note may precede it ("Oh. 11 | CHAPTER 11."), and G or € may stand for 6 ("CHAPTER 1G5", "CHAPTER €7");
        # a stray mark may follow a number of two or more digits as a lone digit ("CHAPTER 23 7"); a dash may precede the number
        # ("CHAPTER -82"); "CHAPPRR" (1976), "CHAPPTER" (1984); the margin's "Senate" or "Regular Session" before it (1933); the mixed-case spelling ("Chapter 127", "chapter 13 SECRETARY OF STATE", "hapter" in the line) is
        # "CHARTERS." (the end of a title, "RELATING TO COUNTY / CHARTERS.", 1993 vol. 2 p. 667; an index entry, 1912 special session p. 337) is the
        # word CHARTER and a stray S, not the spelling "CHARTER" plus an S for 5: no fuzzy CHAPTER is glued to a letter
        # a heading only where the splitter finds the next number due with a bill line or "AN ACT" behind it
        "chapter": re.compile(
            r"^\s*(?:[A-Za-z]{1,3}\.?\s*(?:\d{1,3}\s*)?[,.|]?\s*|(?:Senate|House|Regular\s+Session|(?:First|Second|Third)?\s*Special\s+Session)\s+)?[^A-Za-z0-9]{0,4}(?:(?!CHARTER[A-Za-z])[CG]H\.?A(?:[PFR]{1,2}\s?T[EBLSR]|T|PPR)\s?R|[Cc]hapter)[.,]?\s*(?:[NH][Oo][.,]?\s*)?\.?\s*[-—]?\s*([0-9IVXLC£&$§OoSlBZzG€|!Hi\]]{1,6})(?:(?<=\d\d) \d(?=\s*$))?[.:;,]?\s*[^A-Za-z0-9]{0,3}\s*"
            r"(?:[a-z_]\s*)?(?:\(?(?:Senate|House|SENATE|HOUSE|[SH]\.\s?B\.|[SH]B)\s*(?:Bill|BILL)?.{0,16}|[‘'\"_]?\s*f?or use until.*|\|\s*[A-Za-z]{0,4}[.,]?|(?<=\d)\s+SECRETARY OF STATE)?$"
        ),
        # "Sec. 2." / "Section 1." / OCR "See. 2."; the number is followed by a period, the end of
        # the line or a capitalised word. A wrapped cross-reference "section 15-766." never matches.
        # A stray line number or punctuation may precede the keyword ("4 Section 1.", "; Section 1."); OCR glyphs
        # stand in for digits ("Sec. 1O.", "Section i.", "Sec. |.") when a period or comma follows. The keyword may read
        # "Soe"/"Sce"; a quote mark or a 3-4 digit page number may precede it ("‘Sec. 2.", "217 Sec. 14."); a hyphen or colon
        # may stand for the period ("Sec- 37.", "Sec.-17.", "Sec. 9:", "Sec. 126.:", "Sec. 8- Section"). The sequence ladder
        # below still decides whether the line is a heading. A lowercase or split keyword ("section 1. Section 8-230.02",
        # "Sect ion 1. Section ...", "Section-t. Section ...") or a clipped "ec. 4, Title 28" is read only when an amended
        # statute follows ("Section NN-", "Title N"); the ladder then demands the number due.
        "section": re.compile(
            r"^\s*(?:(?:[^\s,]{1,2}|\d{3,4})\s+){0,2}[‘’“”\"'`~_*—-]{0,3}\s*(?:S(?:ec|EC|ee|oe|ce)(?:tion|TION)?\.?|§(?=\s*\d)|(?:[Ss]ection|Sect ion|ec\.)(?=\s*(?:[1tIl]\.\s+Section\s+\d|\d{1,3},\s*Title\s+\d)))\s*[.,:-]?\s*(\d{1,3}[A-Za-z]?|[0-9OoIli|!]{1,3}(?=\s*[.,])|t(?=\.\s+Section\s+\d))(?!\d|-\S|,\d{3})(?:\s*[.,:]+|\s*$|\s+(?=[A-Z\"'(])|\s*-\s+(?=Sec))"
        ),
        # Memorials and resolutions follow the acts without chapter numbers:
        # "HOUSE CONCURRENT RESOLUTION 2001", "SENATE MEMORIAL NO. 3".
        # (a single confusable glyph, "NO. t", stands for 1 when the resolution's title follows)
        "resolution": re.compile(
            r"^\s*(HOUSE|SENATE)\s+(CONCURRENT\s+|JOINT\s+)?(MEMORIAL|RESOLUTION)\s+(?:N[Oo][.,]?\s*)?(\d{1,4}|[tlI|!])[.,]?\s*$"
        ),
        # 1955 and 1996-97 volumes head each resolution by its abbreviation alone, "H.C.R. 2013" /
        # "H. C. R. 2002" / "H.R. 1", with the "A CONCURRENT RESOLUTION ..." title on the next lines.
        "resolution_abbrev": re.compile(r"^\s*([HS])\.\s?(?:([CJ])\.\s?)?([RM])\.\s?(?:No\.?\s*)?(\d{1,4})\s*$"),
        # Long code-style acts restart section numbering under each "ARTICLE 2." heading.
        # (a wrapped line of a capitalised act title, "ARTICLE 7, ARIZONA REVISED STATUTES, FOR PLACEMENT", is not one)
        "article": re.compile(
            r"^\s*(?:ARTICLE|Article)\s+(\d{1,3}|[IVXLC]{1,6})[.:,]?(?!.*\b(?:ARIZONA|REVISED|STATUTES|CHAPTER|SECTIONS?|TITLE|LAWS)\b)(?:\s+[A-Z][A-Z0-9 ,;:'\"()./-]*)?\s*$"
        ),
        # A measure divided into "Subdivision One" ... "Subdivision Four" (1927 2nd special session, ballot 304-305)
        # restarts its section numbering under each, as articles do.
        "subdivision": re.compile(
            r"^\s*(?:Sub-?division|SUB-?DIVISION)\s+(One|Two|Three|Four|Five|Six|Seven|Eight|Nine|Ten|\d{1,2})\.?\s*$"
        ),
        # An act printed without a chapter number (vetoed or referred bills at the back of a volume) is
        # headed by its bill line alone: "HOUSE BILL NO. 162" / "SENATE BILL 1431".
        "bill": re.compile(r"^\s*\(?(HOUSE|SENATE)\s+BILL\s+(?:NO\.?\s*)?(\d{1,4})\)?\.?\s*$"),
        # Initiative and referendum measures printed after the acts: "(On Official Ballot Nos. 300-301)".
        "measure": re.compile(r"^\s*\(On Offi\w*al Ballot Nos?\.?\s*([\d][\d\s,and-]*)\.?\)", re.I),
        # Modern volumes reprint ballot propositions with the election results: "PROPOSITION 201" / "OFFICIAL TITLE".
        # (stray OCR marks around the heading are tolerated, 1997 vol. 3: "PROPOSITION 100 ’", "- PROPOSITION 101", "PROPOSITION 201°",
        # "PROPOSITION 203 -"; a parenthesis is a reference in the text, "(PROPOSITION 100)")
        "proposition": re.compile(r"^\s*(?:[_\-–]\s*)?PROPOSITION\s+(\d{3})[^\w(:]{0,3}$"),  # "_ PROPOSITION 204" (2007 vol. 2)
        # Early volumes head each ballot measure "INITIATIVE MEASURE" / "REFERENDUM" above its act text.
        "measure_head": re.compile(r"^\s*(INITIATIVE|REFERENDUM)(?:\s+(?:MEASURE|PETITION))?\s*$"),
    },
    "code": {
        "chapter": re.compile(r"^\s*CHAPTER\s+(\d{1,3}|[IVXLC]{1,6})\b", re.I),
        "article": re.compile(r"^\s*ARTICLE\s+(\d{1,3}|[IVXLC]{1,6})\b", re.I),
        "section": re.compile(r"^\s*(?:§\s*)?(\d{1,5})\.\s+(?=[A-Z\"'])"),
    },
    "ars-title": {
        "chapter": re.compile(r"^\s*CHAPTER\s+(\d{1,3}(?:\.\d)?)\b", re.I),
        "article": re.compile(r"^\s*ARTICLE\s+(\d{1,3}(?:\.\d)?)\b", re.I),
        "section": re.compile(r"^\s*(?:§\s*)?(\d{1,2}-\d{1,5}(?:\.\d{2})?)\.\s"),
    },
}


_ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}


def roman_to_int(s: str) -> int:
    total, prev = 0, 0
    for ch in reversed(s.upper()):
        v = _ROMAN[ch]
        total += -v if v < prev else v
        prev = max(prev, v)
    return total


_CONFUSABLE_DIGITS = {
    ("3", "8"),
    ("8", "3"),
    ("0", "8"),
    ("8", "0"),
    ("5", "6"),
    ("6", "5"),
    ("1", "7"),
    ("7", "1"),
    ("0", "6"),
    ("6", "0"),
}


# pairs read as one another only when the heading names its amended statute, the number due being the one a parked heading does not already confirm ("Sec. 3. Section 20-1586" for 9, 1977 ch 152)
_CONFUSABLE_DIGITS_NAMED = {("3", "9"), ("9", "3"), ("3", "5"), ("5", "3")}


def _one_confusable_digit_off(a: str, b: str, pairs: set | None = None) -> bool:
    if len(a) != len(b):
        return False
    diffs = [(x, y) for x, y in zip(a, b) if x != y]
    return len(diffs) == 1 and (diffs[0] in _CONFUSABLE_DIGITS or (pairs is not None and diffs[0] in pairs))


def _extra_digit(a: str, b: str) -> bool:
    """``a`` is ``b`` with one stray digit before or after it: "38" for "3", "12" for "2"."""
    return len(a) == len(b) + 1 and (a[:-1] == b or a[1:] == b)


_SECTION_GLYPHS = str.maketrans({"t": "1", "O": "0", "o": "0", "I": "1", "l": "1", "i": "1", "|": "1", "!": "1"})
_CONFUSABLE = str.maketrans(
    {
        "£": "5",
        "$": "5",
        "§": "5",
        "O": "0",
        "o": "0",
        "l": "1",
        "I": "1",
        "|": "1",
        "!": "1",
        "H": "1",
        "i": "1",
        "]": "1",
        "S": "5",
        "B": "8",
        "Z": "2",
        "z": "2",
        "G": "6",
        "€": "6",
        "&": "",
    }
)


def _edit_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


_MAX_CHAPTER_GAP = 3


def repair_chapter_number(raw: str, current: int | None) -> tuple[str | None, bool]:
    """Interpret an OCR'd session-law chapter heading given the chapter
    currently open. Chapters are numbered sequentially, so a number far out
    of sequence is not a heading (a cross-reference such as "TITLE 32,
    CHAPTER 18." wrapped onto its own line, or an ARS chapter an act inserts);
    one within edit distance 1 of the expected number is OCR damage ("£0" for
    50, "8&4" for 84, "7" for 17, "82" for 52) and is repaired.

    Returns (number, repaired); number is None when the line is not a heading.
    """
    token = raw.strip().rstrip(".:;,")
    digits = re.sub(r"\D", "", token.translate(_CONFUSABLE))
    if (
        "&" in token
        and current is not None
        and re.sub(r"\D", "", token.replace("&", "8").translate(_CONFUSABLE)) == str(current + 1)
    ):
        return str(current + 1), True
    if not digits:
        return None, False
    changed = digits != token
    if current is not None and len(digits) > len(str(current + 1)) and re.match(r"^\D\d+$|^\d+\D$", token):
        digits = re.sub(r"\D", "", token)  # "i116": the glyph is noise, not a digit
    if current is None:
        return digits.lstrip("0") or digits, changed
    n, expected = int(digits), current + 1
    if n == current:
        return None, False  # repeated heading (continuation page)
    if expected <= n <= expected + _MAX_CHAPTER_GAP:
        return str(n), changed
    if len(digits) <= len(str(expected)) and _edit_distance(digits, str(expected)) <= 1 and (len(str(expected)) > 1 or changed):
        return str(expected), True
    return None, False


# A section number followed by a comma and cross-reference vocabulary ("Sec. 3, Chapter 49,
# S. L. 1921", "Section 836, R. S. 1913", "Sec. 1, Subdiv. 32") is a citation, not a heading.
_XREF_WORDS = re.compile(
    r"(?:chap(?:ter)?|ch|laws?|title|art(?:icle)?|sec(?:tion)?|subdiv(?:ision)?|par(?:agraph)?|"
    r"revised|session|penal|civil|political|code|constitution|township|range|page|"
    r"S\.\s*L\.|R\.\s*S\.|A\.\s*R\.\s*S\.|of|and|as|relating)\b",
    re.I,
)
# The line before a quoted statute's own heading: "... is amended to read:" / "as follows:".
_QUOTE_CUE = re.compile(r"\b(?:to read|as follows)\s*[:;.,]?\s*[\"'“]?\s*$", re.I)
_QUOTE_COMPACT_CUE = re.compile(r"\bfollowing\s*:\s*$", re.I)
_QUOTED_ACT = re.compile(r"\bin title and form\b", re.I)
_NEVER = re.compile(r"(?!x)x")
_NUMBER_WORDS = {w: i for i, w in enumerate("one two three four five six seven eight nine ten".split(), 1)}
# "Section 2. Definitions." / "Section 7, Miscellaneous Provisions.": a title-case caption alone on its line
# (the section keyword spelled out, no statute citation, no digits after the number).
_MODEL_CAPTION = re.compile(r"^\s*Section\s+\d{1,2}\s*[.,]\s+[A-Z][a-z]+(?:[ ;,]+[A-Za-z]+){0,7}\s*[.\s]*$")
# The act's own voice, never found in a quoted statute heading.
_AMENDING = re.compile(r"\b(?:amended|repealed|added|renumbered|is hereby|appropriat)", re.I)
# Text that belongs to the start of an act whose "CHAPTER n" heading the OCR lost.
_ENACT_CUE = re.compile(r"^AN ACT\b|^Be it enacted|enacted by the (?:Legislature|People)", re.I)
# OCR sometimes drops the spaces of a capitalised title: "ACONCURRENT MEMORIALURGING THE CONGRESS"
_ACT_TITLE = re.compile(
    r"^(?:AN ACT\b|(?:A ?)?(?:JOINT ?|CONCURRENT ?|HOUSE ?|SENATE ?)*(?:RESOLUTION|MEMORIAL)(?!S\b)(?:\b|(?=[A-Z])))", re.I
)
_BALLOT_CUE = re.compile(r"PROPOSITION\s+\d|ELECTION RESULTS|OFFICIAL BALLOT|referendum|initiative", re.I)
_MAX_SECTION_GAP = 3
# a land description names the township and range after the section: "Sec. 4, T 14 S, R 13 E; thence" (1953 ch. 42)
_LAND_DESC = re.compile(r"T\.?\s?[\d'’]{1,3}\s?[NS]\b")
_ENACT_LOOKBACK = 60
# A back-of-volume index page carries a "Chapter Page" column header near the top.
_INDEX_PAGE = re.compile(r"^\s*Chapter\s+Page\s*$", re.M)
# The 1937-1947 indexes head the column "Chap." alone (1946 3rd special session pp. 78-82). A page that also opens a
# back-matter block ("INDEX") is left to the block, which keeps the pages after it out of the last unit.
_INDEX_PAGE_CHAP = re.compile(r"^\s*Chap\.\s*$", re.M)
# Back matter the volumes print among or after the acts. A page opening with one of these headings begins a block
# whose pages join no unit, until a page opens with a unit's own heading: the governor's veto letters ("GOVERNOR'S
# MESSAGES", "VETO MESSAGES"), the vetoed bills themselves (1939-1971, "BILLS VETOED"), the subject index, and the
# election results or official canvass.
_BACK_MATTER = (
    ("vetoed_bills", re.compile(r"^\W*BILLS\s+VETOED\W*$", re.I)),
    # the Governor's proclamation declaring the measures and amendments law: it quotes each resolution it declares
    ("proclamation", re.compile(r"^\W*PROCLAMATION\W*$")),
    ("veto_messages", re.compile(r"^\W*(?:GOVERNOR['’]?S\s+(?:VETO\s+)?MESSAGES|VETO\s+MESSAGES)\W*$", re.I)),
    ("governor_message", re.compile(r"^\W*SPECIAL\s+MESSAGE\s+OF\s+THE\s+GOVERNOR\W*$", re.I)),
    (
        "index",
        re.compile(
            r"^\W*(?:(?i:INDEX\s+TO\s+REFERENDUM)|INDEX\s+TO\s+ACTS(?:\W+[A-Z ]+SESSION)?|INDEX(?:\s*(?:&|AND)\s*TABLES)?|INDEX,?\s+LAWS\s+OF\s+ARIZONA)\W*$"
        ),
    ),
    (
        "election_results",
        re.compile(
            r"^\W*(?:(?:STATE\s+OF\s+ARIZONA\s+)?OFFICIAL\s+CANVASS(?:\s+OF\s+(?:THE\s+)?(?:GENERAL\s+)?ELECTION\s+RETURNS)?"
            r"|(?:\d{4}\s+)?(?:GENERAL\s+|SPECIAL\s+|PRIMARY\s+)?ELECTION\s+(?:RESULTS|RETURNS)"
            r"|GENERAL\s+ELECTION\s+RETURNS\b.*)\W*$",
            re.I,
        ),
    ),
)
# The tables of the official canvass: the page header or the footer line the Secretary of State prints on each page,
# or the turnout block that opens the statewide table. Read from the first lines of a page, in the OCR's spellings.
_CANVASS_PAGE = re.compile(
    r"OFFICIAL\s+CANVASS|Report\s+Da\w*\W*Ti\w*|Compiled\s+and\s+Issued|Complied\s+and\s+Issued"
    r"|Voter\s+Turnout|Total\s+Ballots\s+Cast",
    re.I,
)
_RESULTS_HEAD = re.compile(r"ELECTION\s+RESULTS", re.I)
_NEXT_PART = re.compile(
    r"^\W*(?:(?:SENATE\s+|HOUSE\s+)?(?:CONCURRENT\s+|JOINT\s+)?(?:MEMORIALS|RESOLUTIONS)(?:\s+AND\s+(?:MEMORIALS|RESOLUTIONS))?"
    r"|INITIATIVE\s+(?:AND\s+REFERENDUM\s+)?MEASURES|REFERRED\s+MEASURES|PROPOSITIONS|ACTS)\W*$"
)
# a bill line among the vetoed bills, in whatever case the volume sets it ("Senate Bill 39", 1969)
_VETOED_BILL = re.compile(r"^\s*\(?(House|Senate)\s+Bill\s+(?:No\.?\s*)?(\d{1,4})\)?\.?\s*$", re.I)
_VETO_LETTER_BILL = re.compile(r"\b(House|Senate)\s+Bill\s+(?:No\.?\s*)?(\d{1,4})\W+bearing\s+my\s+veto\b", re.I)


def _bill_after_veto_letter(lines: list[str], cut: int, lo: int) -> tuple[str, int] | None:
    """("HB-194", index of its bill line) where the act starting at ``cut`` is headed by a bill line alone, within
    the three lines above, and the Governor's letter before it returns that same bill "bearing my veto" ("I am
    herewith handing you House Bill No. 194 bearing my veto.", 1935 p. 557); else None."""
    for b in range(cut - 1, max(lo, cut - 4) - 1, -1):
        if (m := _VETOED_BILL.match(lines[b])) is None:
            continue
        before = " ".join(l.strip() for l in lines[max(lo, b - _ENACT_LOOKBACK) : b])
        hits = [(h.group(1).lower(), int(h.group(2))) for h in _VETO_LETTER_BILL.finditer(before)]
        if hits and hits[-1] == (m.group(1).lower(), int(m.group(2))):
            return f"{m.group(1)[0].upper()}B-{int(m.group(2))}", b
        return None
    return None


_MEASURE_TEXT = re.compile(r"OFFICIAL\s+TITLE|^AN\s+(?:ACT|INITIATIVE)|PROPOSING|AMENDING|Be it enacted", re.I | re.M)


def back_matter_blocks(readme_fields: dict) -> list[tuple[str, int, int]]:
    """(kind, first page, last page) of each back-matter block a volume README records ("index 689-712")."""
    out = []
    for item in readme_fields.get("back_matter") or []:
        m = re.fullmatch(r"(\w+) (\d+)-(\d+)", str(item))
        if m:
            out.append((m.group(1), int(m.group(2)), int(m.group(3))))
    return out


def back_matter_kind(page_text: str) -> str | None:
    """The kind of back-matter block a page opens, from its first three lines; None for any other page. The
    "INDEX" that heads a general appropriations act's own index of agencies (1978-1985) is the act's."""
    lines = [l.strip() for l in page_text.split("\n") if l.strip()][:6]
    if re.match(r"PROPOSED\s+AMENDMENTS\s+TO\s+THE\s+CONSTITUTION\b.*\bReferred\s+to\s+the\s+People", " ".join(lines[:6]), re.I):
        return "referred_measures"  # the title page of the measures referred to the voters (1925), set over several lines
    for i, line in enumerate(lines[:3]):
        for kind, rx in _BACK_MATTER:
            if rx.match(line):
                if kind == "index" and any(re.search(r"APPROPRIATIONS?\s+B", l, re.I) for l in lines[i + 1 : i + 4]):
                    return None
                return kind
    return None


# What follows a real chapter heading within a few lines: the bill number or "AN ACT".
_ACT_MARKER = re.compile(r"^\s*\(?(?:(?:Senate|House)\s+Bill|[SH]\.\s?B\.|[SH]B\s?\d|AN\s+ACT\b)", re.I | re.M)
# "REFERENDUM / AMENDMENT TO THE CONSTITUTION OF THE STATE OF ARIZONA. / BE IT ENACTED BY THE PEOPLE": a measure that
# is an amendment has no "AN ACT" line (1917 p. 269, the prohibition referendum)
_PEOPLE_ENACT = re.compile(r"^\W*BE\s+IT\s+ENACTED\s+BY\s+THE\s+PEOPLE\b", re.I | re.M)
_DUPLICATE_PAGE_RATIO = 0.95  # two scans of one printed page differ only by OCR noise
_DUPLICATE_PAGE_MIN = 300  # normalised characters; short pages (title pages, blanks) are not compared


def _cite_fragment(line: str, m: re.Match) -> bool:
    """``§ 4, Every trust...`` or ``§14, 20-401.06`` is a citation wrapped onto a new
    line, not a section heading: the section sign with a comma for its period."""
    return "§" in line[: m.start(1)] and "," in line[m.end(1) : m.end()]


def _page_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())[:1500]


# "CHAPTER 72 Senate Bill No. 153" as a page key has it
_KEY_HEADING = re.compile(r"chapter(\d{1,3})(?:senate|house)bill(?:no)?(\d{1,4})")


# a bill or resolution a page names, as printed: "Senate Bill 1394", "SENATE RESOLUTION No. 3", "House Joint
# Resolution No. 2001", "Senate. Bill 1014" (OCR), "HB 2207", "S. B. 1031", "SCR 1002"
_NAMED_MEASURE = re.compile(
    r"\b(Senate|House)\W{1,3}(?:(Joint|Concurrent)\W{1,3})?(Bill|Resolution|Memorial)\W{1,3}(?:No\b\W{0,3})?(\d{1,4})\b"
    r"|\b([HS])\.?\s?([JC])?\.?\s?([BRM])\.?\s?(\d{4})\b",
    re.I,
)


def page_measures(text: str) -> frozenset[str]:
    """The bills and resolutions a page names anywhere on it, as "SB1394", "HR3", "HJR2001"."""
    out = set()
    for m in _NAMED_MEASURE.finditer(text):
        if m.group(1):
            out.add(f"{m.group(1)[0]}{(m.group(2) or '')[:1]}{m.group(3)[0]}{int(m.group(4))}".upper())
        else:
            out.add(f"{m.group(5)}{m.group(6) or ''}{m.group(7)}{int(m.group(8))}".upper())
    return frozenset(out)


# a printed page number beside the running head ("552 LAWS OF ARIZONA", "LAWS OF ARIZONA 439") or at either end of
# the footer ("572 Additions are indicated by UPPER CASE; deletions by strikeout", "... by strikeout 793"), on a
# page's first two or last five lines
_FOLIO = re.compile(
    r"^\W{0,3}(\d{1,4})\s+LAWS\s+OF\s+ARIZONA\b|\bLAWS\s+OF\s+ARIZONA\s+(\d{1,4})\W{0,3}$"
    r"|^\W{0,3}(\d{1,4})\s+Additions\s+are\s+indicated\b|\bdeletions\s+by\s+\S+(?:\s+\S+)?\W{0,3}\s+(\d{1,4})\W{0,3}$",
    re.I,
)
# or a number alone on the page's first or last line: not a list number ("3.", "(3)") or a date's year ("1919,").
# Further in, a line of its own is a table's figure or an index entry's page. A year printed alone (a title page's
# "1912") is still read: refusing four-digit numbers loses as many real page numbers (2032, 2969) as wrong ones
_FOLIO_ALONE = re.compile(r"^[^\w.,]{0,3}(\d{1,4})[^\w.,)]{0,3}$")
_DUPLICATE_PAGE_LINES = 0.7  # two scans of one page match line by line at 0.74 or more; distinct pages at 0.62 or less


def page_folios(text: str) -> frozenset[int]:
    """The printed page numbers read on a page: beside the running head or in the footer on its first two or last five
    lines, or alone on its first or last line."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    out = {int(next(g for g in m.groups() if g)) for line in lines[:2] + lines[-5:] if (m := _FOLIO.search(line))}
    out |= {int(m.group(1)) for line in lines[:1] + lines[-1:] if (m := _FOLIO_ALONE.match(line))}
    return frozenset(out)


def _line_match(text: str, prev_text: str) -> float:
    """How far two pages agree line by line (difflib over their non-blank lines)."""
    a, b = ([line.strip() for line in t.splitlines() if line.strip()] for t in (text, prev_text))
    return difflib.SequenceMatcher(None, b, a, autojunk=False).ratio()


def duplicate_page(
    prev_key: str | None,
    key: str,
    prev_marks: tuple[frozenset[str], frozenset[int]] | None = None,
    marks: tuple[frozenset[str], frozenset[int]] | None = None,
    prev_text: str | None = None,
    text: str | None = None,
) -> bool:
    """True when ``key`` is a rescan of the page ``prev_key`` was made from. Printed
    volumes were sometimes scanned twice in a row (1997 vol. 2 pp. 331-332, 2016
    vol. 1 pp. 1043-1044); the second copy repeats headings and restarts sections.

    ``marks`` are a page's ``(page_measures, page_folios)``, read from the whole page (the key holds only its first
    1500 characters). Two pages are not one when both name bills or resolutions and the names differ, and both
    print a page number and the numbers differ. Pages that open alike but print another letter or resolution are
    kept: the 2005 budget veto letters (vol. 2 pp. 779-794, one letter for each of 16 bills, each page opening with
    the end of the one before), 1983 1st special p. 62 (the veto of SB 1014 after SB 1012's), 1951 1st special p. 60
    (House Resolution 3 after Senate Resolution 3), 1981 p. 1289 (HJR 2001 after SJR 1001), 2018 vol. 2
    pp. 1274-1275 (the teacher-pay veto letters). Both tests, because the OCR of a rescan can misread a bill
    number but not its page number too: 2017 vol. 2 p. 805 reads "S. B. 1520" for p. 804's "S. B. 1526", and both
    print 2032. A page with no name or no page number read is compared by its key as before.

    ``prev_text`` and ``text``, the pages' whole text: a page whose key matches but that prints the next page number
    (the one before's plus one) and matches the page before line by line below 0.7 is the next printed page, not a
    rescan. An act amending a section a
    second time, or a proclamation repeating the one before, opens like the page before it (2003 vol. 1 p. 507, ch. 132
    sec. 2 on 38-738; 2016 vol. 2 p. 2969; 2010 8th special p. 2821). Both tests again: a rescan's OCR can misread its
    page number (1925 p. 600 reads "552" for p. 599's "556", and matches line by line at 0.84), and a rescan's degraded
    OCR can match the page before at as little as 0.30 (2017 vol. 2 p. 805): the number must be the next one, not just
    another."""
    if prev_key is None or len(key) < _DUPLICATE_PAGE_MIN or len(prev_key) < _DUPLICATE_PAGE_MIN:
        return False
    if prev_marks and marks:
        (prev_names, prev_folios), (names, folios) = prev_marks, marks
        if prev_names and names and prev_names != names and prev_folios and folios and not prev_folios & folios:
            return False  # different letters or resolutions in the same words, on different printed pages
    heads, prev_heads = set(_KEY_HEADING.findall(key)), set(_KEY_HEADING.findall(prev_key))
    if heads and prev_heads and heads != prev_heads:
        return False  # sibling acts of near-identical text, each with its own heading (1959 chs 71 and 72)
    sm = difflib.SequenceMatcher(None, key, prev_key, autojunk=False)
    if not (
        sm.real_quick_ratio() >= _DUPLICATE_PAGE_RATIO
        and sm.quick_ratio() >= _DUPLICATE_PAGE_RATIO
        and sm.ratio() >= _DUPLICATE_PAGE_RATIO
    ):
        return False
    if prev_marks and marks and prev_text is not None and text is not None:
        (_, prev_folios), (_, folios) = prev_marks, marks
        if (
            not prev_folios & folios
            and any(f - 1 in prev_folios for f in folios)
            and _line_match(text, prev_text) < _DUPLICATE_PAGE_LINES
        ):
            return False  # the next printed page, opening like the one before
    return True


# "Be it enacted by the Legislature of the State of Arizona: 4 Section 1. Section 39-103, ..." (one OCR line)
_ENACT_JOIN = re.compile(
    r"(enacted by the (?:Legislature|People)[^:]{0,60}:)[ 	]*\S{0,3}[ 	]*(?=(?:Sect?ion|Sec\.)\s+[1lI|]\b)"
)
# A heading OCR'd onto the end of the previous sentence: "... has been refused. Sec. 2. Repeal",
# after a closing quote ('known as the "Smoke-Free Arizona Act." Section 2.') or joined by an underscore
# where the measures in 2007 vol. 2 lost their line breaks ("... are repealed._Section 4.", "by statute_Section 7.")
_MIDLINE_HEADING = re.compile(
    r"(?:(?:(?<=[.:;])[ \t]+|(?<=[.:;][\"”’'])[ \t]+|(?<=\S)_)"
    r"(?=(?:[^\s,]{1,2}[ \t]+){0,2}(?:Sec\.|See\.|Section|SEC\.|SECTION)[ \t]+[\d$OoIl|!]{1,3}[A-Za-z]?\.[ \t])"
    r"|(?<=,)[ \t]+(?=(?:[^\s,]{1,2}[ \t]+){0,2}(?:Sec\.|See\.|Section)[ \t]+[\d$OoIl|!]{1,3}[A-Za-z]?\.[ \t]))"
)


# punctuation glued to the keyword ("‘Sec. 2.", "-Sec. 8."): a quote mark OCR'd onto the heading, or the opening quote of quoted statute text
# the amended statute named after a comma that stands for the period: "Sec. 2, Title 30, chapter 5, ..." / "Sec. 29, Section 20-864, ..."
_AMEND_LEAD = re.compile(r"(?:Title\s+\d+,\s*chapter\s+\d|Sections?\s+\d{1,3}-\d)")
# a keyword not spelt "Sec."/"Section" with a capital: lowercase, split or clipped
_ODD_KEY = re.compile(r"^\s*(?:(?:[^\s,]{1,2}|\d{3,4})\s+){0,2}[^\w\s]{0,3}\s*(?:section\b|Sect ion|ec\.)")
_GLUED_MARK = re.compile(r"^\s*(?:(?:[^\s,]{1,2}|\d{3,4})\s+){0,2}[^\w\s]{1,3}S")


# A heading whose number or keyword the OCR mangled, read only as the number due next (ADR 0003: no invented numbers).
# "Sec. §. Section 6-943, Arizona Revised Statutes, is amended" (5), "Sec. S." (5 or 8), "Sec. G." (6), "Sec. B." (8),
# "Sec. 2]." (21), "Sec. Ll." / "See. IL." (11); a digit under a mangled keyword ("Sex, 3.", "Scc. 8.", lowercase "sec. 6.");
# an act's first marker after the enacting clause ("Section J.", "Section {.", "Section }.", "atin 1.", "Sextion 1.").
_BAD_KEY = (
    r"Sex|Scc|Sece|Secx|Sac|Bec|pec|sec|section|Sevtion|Sextion|Secticn|Secton|Segtion|Scction|Sectlon|ection|atin|Séc|ec|see"
)
_GOOD_KEY = r"Section|SECTION|Sec|See"
_GARBLED_HEAD = re.compile(
    r"^(?P<lead>\s*(?:(?:[^\s,]{1,2}|\d{3,4})\s+){0,2})(?P<stray>-?[a-z]{2,5}\s+)?(?P<kw>"
    + _GOOD_KEY
    + "|"
    + _BAD_KEY
    + r")(?P<kdot>[.,]?)\s*(?P<tok>[^\s.,:;]{1,3}?)\s*[.,:]\s*(?P<rest>\S.*)$"
)
_NAMES_STATUTE = re.compile(
    r"S(?:ections?|ec\.)\s+\d{1,5}(?:-\d{1,5}(?:\.\d+)?)?[,.]\s+(?:Arizona\s+(?:Revised\s+Statutes|Code)|Revised\s+Code)\b"
)
_AMENDED_STATUTE = re.compile(r"(?:S[a-zé]{2,7}\.?|Title)\s+\d+(?:-\d|,\s*cha|,\s*(?:Revised Code|Arizona Code))")
_HEADING_CAPTION = re.compile(
    r"(?:Repeal|Emergency|Appropriations?|Effective|Delayed|Severability|Retroactiv|Conditional|Short title|"
    r"Legislative|Purpose|Intent|Definitions?)\b"
)
_GLYPH_VALUES = {
    "§": (5, 6, 8, 9),
    "S": (5, 8),
    "G": (6,),
    "B": (8, 3),
    "Ll": (11,),
    "LL": (11,),
    "IL": (11,),
    "Il": (11,),
    "Li": (11,),
    "J": (1,),
    "{": (1,),
    "}": (1,),
    "{!": (1,),
    "t": (1,),
    "L": (1,),
    "I": (1,),
    "]": (1,),
    "1]": (1, 11),
    "Ui": (11,),
    "fo": (10,),
    "€": (6,),
    "Z": (2,),
    "@": (8,),
    "&": (6, 8),
}
# one glyph inside a multi-digit number ("3G" is 36, "a4" is 44, "18%" is 181, "(44" is 644, "T17" is 717)
_NUMBER_GLYPH = {"G": "6", "a": "4", "%": "1", "(": "6", "T": "7"}


def _after_enacting(unit: dict) -> bool:
    """The unit's last text is the enacting clause (``Be it enacted ...:``): the next line is the act's first marker."""
    tail = [l for l in unit["lines"] if l.strip()][-3:]
    return bool(tail) and tail[-1].rstrip().endswith(":") and any("enacted" in l.lower() for l in tail)


# An act heading with debris before it or a clipped keyword: "_.See. 159. Section 28-2269, Arizona Revised Statutes, ...",
# "the cov* «= ec. 146. Section 32-3620, ...", "Sec.”7. Section ...", "Sec. $4. Section ..." ($ for 8). Read only when the
# same line goes on to name the amended statute and the number is exactly the one due (see buried_heading).
BURIED_HEAD = re.compile(
    r"^(?P<lead>[^\n]{0,24}?)(?<![A-Za-z0-9])(?:S(?:ec|ee)|sec|ec)[.,]?[ \t]*[‘’“”\"'`]?[ \t]*(?P<tok>\$?\d{1,3})"
    r"[.\-]?[ \t]+(?P<rest>Section[ \t]+\d{1,2}-\d{1,5}(?:\.\d+)?,[ \t]*Arizona[ \t]+Revised[ \t]+Statutes\b.*)$"
)


def buried_heading(line: str, due: int) -> tuple[str, str, str] | None:
    """``Sec. <due>.`` behind debris: returns the rewritten line, the printed token when it differs from the number
    (``$4`` for 84) and the lead when it holds a word of the text above. None unless the number is exactly the one due."""
    m = BURIED_HEAD.match(line)
    if not m:
        return None
    tok = m["tok"]
    if tok.replace("$", "8", 1) != str(due):
        return None
    lead = m["lead"].strip() if re.search(r"[A-Za-z]{3}", m["lead"]) else ""
    return f"Sec. {due}. {m['rest']}", tok if tok != str(due) else "", lead


def repair_heading(line: str, due: int, first: bool) -> tuple[str, str, str] | None:
    """Read a section heading the pattern rejects as ``Sec. <due>.`` when the damage is one glyph of the number or of the
    keyword and the number due next is among the digits that glyph can stand for. Returns the rewritten line and the printed
    token (and a glued stray word). The text behind the number must name an amended statute (or, for a mangled number, a stock caption); the first
    marker after the enacting clause (``first``) needs nothing behind it. Anything else stays text."""
    m = _GARBLED_HEAD.match(line)
    if not m:
        return None
    kw, tok, rest = m["kw"], m["tok"], m["rest"]
    if m["stray"]:
        # a word of the strikeout text glued to the heading ("reads Sec. 6. Section 32-144, Arizona Revised Statutes"):
        # the heading is read only when it is exactly the number due and names its statute
        if tok == str(due) and kw in ("Sec", "Section") and _NAMES_STATUTE.match(rest):
            return f"{m['lead']}Sec. {due}. {rest}", "", m["stray"].strip()
        return None
    if tok.isdigit():
        values = {int(tok)}
    elif re.fullmatch(r"\d\]", tok):
        values = {int(tok[0]), int(tok[0] + "1")}
    else:
        values = set(_GLYPH_VALUES.get(tok, ()))
        glyphs = [c for c in tok if not c.isdigit()]
        if len(tok) > 1 and len(glyphs) == 1 and glyphs[0] in _NUMBER_GLYPH:
            values.add(int(tok.replace(glyphs[0], _NUMBER_GLYPH[glyphs[0]])))
    if due not in values:
        return None
    bad_key = re.fullmatch(_BAD_KEY, kw) is not None
    if tok.isdigit() and not bad_key:
        return None  # a well-spelled heading the pattern turned down (lowercase text behind it): not ours
    if kw == "sec" and m["kdot"] == "." and tok.isdigit() and not first and re.match(r"[A-Z][A-Za-z]", rest):
        # lowercase "sec. 10. Title 34, ..." / "sec. 3. EMERGENCY.": the keyword the OCR lowercased, read only as the exact number due
        # (a lowercase "sec. 3." out of sequence, or the first marker, goes through the checks below or stays text)
        return f"{m['lead']}Sec. {due}. {rest}", "", ""
    if not (first or _AMENDED_STATUTE.match(rest) or (not tok.isdigit() and _HEADING_CAPTION.match(rest))):
        return None
    if first and not (bad_key or not tok.isdigit()):
        return None
    return f"{m['lead']}Sec. {due}. {rest}", tok, ""


def _section_number(raw: str) -> tuple[int, str]:
    m = cast("re.Match[str]", re.match(r"(\d+)([A-Za-z]?)", raw))
    return int(m.group(1)), m.group(2).upper()


def first_chapter_hint(vol: Volume) -> int | None:
    """The first chapter of a multi-volume book, from its catalog title
    ("Volume 2, Chapters 136 to End")."""
    m = re.search(r"chapters-(\d+)-to", vol.volume_slug)
    return int(m.group(1)) if m else None


# what follows a proposition's number in a list or a tally, never in a measure
_TALLY_ROW = re.compile(
    r"^\W*(?:YES|NO)\b|^\s*(?:[_\-–]\s*)?PROPOSITION\s+\d{3}[^\w(:]{0,3}$|^\W*\d{4}\s+(?i:(?:[A-Z]+\s+)?ELECTION\s+RESULTS)\W*$"
)
# the label above a measure's row in the canvass tables
_CANVASS_LABEL = re.compile(r"^\W*PROPOSED\s+(?:AMENDMENT|BY\s+INITIATIVE|BY\s+THE\s+LEGISLATURE|MEASURE)\b", re.I)
# "APPENDIX / A / Being Complete Text of CHAPTER 64" (1954 p. 484): an act reprinted at the back, numbered by its own sections
_APPENDIX = re.compile(r"^\W*APPENDIX\W*$")
# where a proclamation ends: the Governor's signature clause and the Secretary of State's attestation
_SIGNED = re.compile(r"IN\s+WITNESS\s+WHEREOF|^\W*ATTEST\b", re.I)
# An operative clause: what a resolution's own text has and its quotation in a proclamation lacks.
_OPERATIVE = re.compile(r"\bBe\s+it\s+(?:resolved|enacted)\b|\bResolved\b", re.I)


def _opens_unit(
    pats: dict, line: str, following: list[str], kind: str, deeper: list[str] | None = None, prev: str = "", signed: bool = True
) -> bool:
    """Whether a line in back matter opens a unit: a chapter, resolution, measure or bill heading with its act behind
    it. In election results a proposition or ballot heading needs the measure's text below it."""
    if kind == "proclamation" and deeper is not None:
        following = deeper  # the proclamation's pages leave blank lines between the lines of a heading (1935 p. 675)
    after = "\n".join(following)
    if (m := pats["chapter"].match(line)) and _ACT_MARKER.search(line[m.end() :] + "\n" + after):
        return True
    if kind == "election_results" and _CANVASS_LABEL.match(prev) and ("resolution" in pats and pats["resolution"].match(line)):
        return False  # a row label of the canvass table ("PROPOSED AMENDMENT TO THE CONSTITUTION BY THE LEGISLATURE" above it)
    if "proposition" in pats and pats["proposition"].match(line) and kind == "election_results":
        if _TALLY_ROW.match(next((l for l in following if l.strip()), "")) or (
            pats["proposition"].match(prev)
            and not re.match(r"\W*OFFICIAL\s+TITLE", next((l for l in following if l.strip()), ""), re.I)
        ):
            return False  # a tally row ("PROPOSITION 201 / YES / NO") or one line of a list of propositions, not a measure
    for key in ("resolution", "resolution_abbrev"):
        titled = any(_ACT_TITLE.match(l.strip()) for l in following if l.strip())
        if not titled and kind == "election_results" and key == "resolution" and deeper is not None:
            # a measure's own heading in the results: "OFFICIAL TITLE" above it or its operative clause below
            # (1999 vol. 2 p. 901 "SENATE CONCURRENT RESOLUTION 1009 / PROPOSING AN AMENDMENT ...")
            titled = bool(re.match(r"\W*OFFICIAL\s+TITLE", prev, re.I) or _OPERATIVE.search("\n".join(deeper)))
        if key in pats and pats[key].match(line) and titled:
            # the resolution quoted in a proclamation has its title but no operative clause behind it (1954 p. 481)
            return kind != "proclamation" or bool(_OPERATIVE.search(after))
    if kind == "vetoed_bills" and _VETOED_BILL.match(line):
        return True
    if "bill" in pats and pats["bill"].match(line):
        return bool(_ENACT_CUE.search(after) or _ACT_TITLE.match(after.strip()))
    for key in ("proposition", "measure", "measure_head"):
        if key in pats and pats[key].match(line):
            if kind == "proclamation" and not signed:
                return False  # a measure quoted in the proclamation, before the Governor signs it (1957 p. 326)
            return bool(_MEASURE_TEXT.search(after) or _ACT_MARKER.search(after))
    return False


# The Secretary of State's report line at the head of a canvass page ("Report Date/Time: 11/25/2002 11:28 AM", in the
# OCR's spellings: "Reporl Dale/Time"), which no measure's own text carries.
_CANVASS_REPORT = re.compile(r"^\W*Rep\w{2,4}\s+D\w{2,4}\W{0,2}T\w{2,4}\b", re.I)


def _canvass_follows(pages: list[str], page_no: int) -> bool:
    """Whether page ``page_no`` (1-based) is a canvass table page. The page opens with the report line; or it carries
    no election-results head though the page before did (volumes that run the head on every page) and it, or one of
    the next three pages, shows the canvass lines in its first ten lines."""

    def top(i: int) -> list[str]:
        return [l for l in pages[i].split("\n") if l.strip()][:10] if 0 <= i < len(pages) else []

    if any(_CANVASS_REPORT.match(l.strip()) for l in top(page_no - 1)[:3]):
        return True
    if any(_RESULTS_HEAD.search(l) for l in top(page_no - 1)[:3]) or not any(
        _RESULTS_HEAD.search(l) for l in top(page_no - 2)[:3]
    ):
        return False  # only where the head ran on the page before: older volumes print it once, on the first page
    return any(_CANVASS_PAGE.search(l) for i in range(page_no - 1, page_no + 3) for l in top(i))


def _renumber_misread_twins(out: list[dict]) -> None:
    """A chapter number read twice where the first heading sits out of order in the place of a number never seen
    (1976: 102, "105", 104, 105, with 103 missing; 1956: 40, "44", 42; 1988: 320, "323", 322): the first heading
    is that number misread by one digit. The volumes' bill tables confirm it (HB 2352 is chapter 103)."""
    segs: list[list] = []  # [chapter, run, first index, end index]
    for i, u in enumerate(out):
        if segs and segs[-1][0] == u["chapter"] and segs[-1][1] == u.get("run"):
            segs[-1][3] = i + 1
        else:
            segs.append([u["chapter"], u.get("run"), i, i + 1])
    seen = {(s[0], s[1]) for s in segs}
    for k in range(1, len(segs) - 1):
        (x, run, lo, hi), prev, nxt = segs[k], segs[k - 1], segs[k + 1]
        if not (x and x.isdigit() and prev[0] and prev[0].isdigit() and nxt[0] and nxt[0].isdigit() and prev[1] == run == nxt[1]):
            continue
        due = str(int(prev[0]) + 1)
        if (
            int(due) < int(nxt[0]) < int(x)
            and (due, run) not in seen
            and len(due) == len(x)
            and sum(a != b for a, b in zip(due, x)) == 1
            and any(s[0] == x and s[1] == run for s in segs[k + 2 :])
        ):
            for u in out[lo:hi]:
                u["chapter"] = due
                u.setdefault("chapter_raw", x)
            segs[k][0] = due
            seen.add((due, run))


_RUNNING_CH = re.compile(r"\bCh\.?\s*(\d{1,3})\b")


_RUNNING_CH_SECTION = re.compile(r"\bCh\.?\s*(\d{1,3}),?\s*§")

# "Section 3-709 is amended to read:" with no "Sec. N." before it: the form of an act printed without section labels (1967 ch. 58).
# No comma after the number: "Section 61-903, Arizona Code of 1939 is amended" is the one amendment of a one-section act.
_UNLABELLED_AMEND = re.compile(r"^Section\s+\d{1,2}-\d{1,5}(?:\.\d+)?\s+is\s+amended\s+(?:to\s+read|by\s+adding)\b")


def _unlabelled_start(unit: dict) -> int | None:
    """Index of the first line after the chapter unit's enacting clause when what follows it (if anything) is a
    "Title N, ..." amendment, else None: the unit is not an act whose labels were left out."""
    lines = unit["lines"]
    enact = next(
        (i for i in range(len(lines) - 1, -1, -1) if re.search(r"enacted by the (?:Legislature|People)", lines[i])), None
    )
    if enact is None:
        return None
    at = enact + 1
    while at < len(lines) and not lines[at].strip():
        at += 1
    if at < len(lines) and not re.match(r"Title\s+\d+,", lines[at]):
        return None
    return at


def _number_bill_units_from_running_heads(out: list[dict], pages: list[str]) -> None:
    """An act whose CHAPTER line the OCR lost (or misread past repair) is filed under its bill ("HB-2367"). Where the
    chapter after the last one is missing and the act's later pages carry that number in their running head ("SECOND
    REGULAR SESSION—1986 Ch. 390"), the act is that chapter (1986 chs 390 and 391)."""
    seen = {u["chapter"] for u in out}
    prev = None
    i = 0
    while i < len(out):
        u = out[i]
        j = i
        while j < len(out) and out[j]["chapter"] == u["chapter"] and out[j].get("run") == u.get("run"):
            j += 1
        ch = u["chapter"] or ""
        if prev is not None and re.fullmatch(r"[HS]B-\d+", ch) and str(prev + 1) not in seen and not u.get("vetoed"):
            want = str(prev + 1)
            later = sorted({p for x in out[i:j] for p in x["pages"]})[1:]
            heads = [
                m.group(1)
                for p in later
                if 0 < p <= len(pages)
                for l in [l for l in pages[p - 1].splitlines() if l.strip()][:2]
                if (m := _RUNNING_CH.search(l))
            ]
            if heads and heads.count(want) * 2 > len(heads):
                for x in out[i:j]:
                    x["chapter"], x["chapter_inferred"] = want, True
                seen.add(want)
                ch = want
        if ch.isdigit():
            prev = int(ch)
        i = j


# A line that ends inside a citation ("... 18 UNITED STATES CODE", "... UNDER", "... TITLE 36"): a
# "CHAPTER 44" after it continues the sentence. Terminal punctuation ends the match, so it never fires after one.
_CITE_TAIL = re.compile(r"(?:\bCODE|\bTITLE\s+\d+[A-Z]?|\b(?:OF|UNDER|IN|TO|AND|OR))\s*$", re.I)


def _session_page_lines(text: str) -> list[str]:
    """A session-law page's lines as the splitter reads them: running heads stripped, an enacting clause and a
    mid-line section heading broken onto their own lines."""
    cleaned = textclean.strip_running_heads(text)
    cleaned = _ENACT_JOIN.sub(r"\1\n", cleaned)
    return _MIDLINE_HEADING.sub("\n", cleaned).splitlines()


def _printed_act_headings(pages: list[str], pats: dict) -> list[tuple[int, int, int]]:
    """Every ``CHAPTER n`` line of a session-law volume with a bill line or "AN ACT" behind it, as
    (page, line index, number), the number read through the confusable glyphs ("£1" is 51). Index pages are
    passed over, as the split passes them over."""
    found: list[tuple[int, int, int]] = []
    for page_no, text in enumerate(pages, start=1):
        top = "\n".join(text.split("\n")[:8])
        if _INDEX_PAGE.search(top) or (_INDEX_PAGE_CHAP.search(top) and back_matter_kind(text) is None):
            continue
        lines = _session_page_lines(text)
        for li, line in enumerate(lines):
            m = pats["chapter"].match(line)
            if not m or re.fullmatch(r"[IVXLC]+", m.group(1)):
                continue
            if not _ACT_MARKER.search("\n".join([line[m.end() :]] + lines[li + 1 : li + 5])):
                continue
            digits = re.sub(r"\D", "", m.group(1).translate(_CONFUSABLE)).lstrip("0")
            if digits:
                found.append((page_no, li, int(digits)))
    return found


def _printed_jump_holds(headings: list[tuple[int, int, int]], n: int, page_no: int, li: int) -> bool:
    """Whether a printed chapter number ``n`` that jumps past the open chapter by more than the usual gap is the
    book's own number: some volumes print their chapters with gaps (1913 2nd special session: 23, then 51, 52, 53,
    54, 59, 70; 3rd special session: 3, then 39, 40, 50, 59). The numbering after it in the same run must stay above
    it, and at least one heading must follow. OCR noise that adds a digit ("CHAPTER 381." for 31, "1306," for 136)
    is followed by a lower number (32, 137) and fails; a last chapter has nothing to confirm it and is not trusted.
    The run ends where the numbering starts again at 1 (a second session bound into the volume)."""
    later: list[int] = []
    for p, i, x in headings:
        if (p, i) <= (page_no, li):
            continue
        if x == 1:
            break
        later.append(x)
    return bool(later) and all(x >= n for x in later) and any(x > n for x in later)


def split_sections(
    pages: list[str],
    kind: str,
    first_chapter: int | None = None,
    dropped: list[int] | None = None,
    blocks: list[dict] | None = None,
) -> list[dict]:
    """Split page texts into units: one per section, plus one per chapter
    (``section`` is None) holding the act's heading and preamble.

    Arabic chapter numbers are top-level. A roman-numbered chapter while an
    arabic chapter is open is a sub-chapter inside that act (long acts that
    re-enact a whole code use them); a roman chapter with no chapter open is
    a top-level chapter whose number was printed in roman numerals.

    Session-law sections are sequence-checked like chapters: a heading is
    accepted when it continues the act's numbering (allowing a small gap for
    lost pages). One that restarts or jumps is a quoted statute's own
    heading, a citation or OCR damage and stays in the current unit, unless
    the following heading continues from it, in which case both are real and
    the first is split out retroactively. A restart right after an enacting
    clause means the OCR lost a ``CHAPTER n`` heading; the chapter is
    inferred from the sequence.

    Back matter (``back_matter_kind``) joins no unit: from a page that opens with
    its heading, lines are passed over until a unit's heading with its title or
    enacting clause behind it;
    in election results a proposition heading counts only with the measure's
    text behind it, not as a line of the tally. Each block is appended to
    ``blocks`` as ``{"kind", "pages"}``; a part heading ("MEMORIALS AND
    RESOLUTIONS") also ends a block. A bill printed among the vetoed bills
    is marked ``vetoed``.
    """
    pats = PATTERNS.get(kind)
    if not pats:
        return []
    sequenced = kind == "session-laws"
    printed_heads = _printed_act_headings(pages, pats) if sequenced else []
    out: list[dict] = []
    # before the first chapter is found, a volume that is known to start at chapter n
    # only accepts a heading that reads (or repairs to) n
    seed = first_chapter - 1 if first_chapter else None
    chapter = subchapter = article = None
    chapter_raw: str | None = None
    last_no: int | None = None  # last numeric chapter; the sequence survives resolutions and measures
    current: dict | None = None
    run_start = 0  # index in `out` where the current numbering run began
    run_first: int | None = None  # its first chapter number
    run_has_sections = False
    seen_chapters: set[int] = set()
    measure_count = 0
    run = 1  # numbering run; 2 and up are further sessions bound into the volume
    sec_last: int | None = None  # last accepted section number in this chapter
    sec_suffix = ""
    pending_article: str | None = None  # "ARTICLE n" seen since the last accepted section
    chapter_inferred = article_inferred = False  # numbered from the sequence, no heading recognised
    shadow: tuple[int, dict, int, str] | None = None  # (number, unit, line index, printed number) of a rejected heading
    back: dict | None = None  # the back-matter block being passed over
    vetoed_mode = False  # since "BILLS VETOED": a bill heading opens a vetoed bill
    measures_in_results = False  # a measure opened among the election results, whose heading runs on every page
    proclamation_end: int | None = None  # page where a proclamation's block ended on a unit: its quoted measures follow
    shell_resolution: tuple[str, str] | None = None  # (chapter, abbrev) of a resolution held by its "CHAPTER n" shell
    preamble: list[tuple[int, str]] = []  # lines seen before any unit opened

    def start(section: str | None, page_no: int, line: str) -> dict:
        nonlocal current, vetoed_mode
        if section is None and not re.fullmatch(r"[HS]B-\d+", str(chapter)):
            vetoed_mode = False  # the vetoed bills end where a resolution, measure or chapter begins
        current = {
            "chapter": chapter,
            "subchapter": subchapter,
            "article": article,
            "section": section,
            "pages": [page_no],
            "lines": [line.strip()],
        }
        if chapter_raw:
            current["chapter_raw"] = chapter_raw
        if chapter_inferred:
            current["chapter_inferred"] = True
        if article_inferred:
            current["article_inferred"] = True
        if run > 1:
            current["run"] = run
        if section is not None and out and out[-1].get("vetoed") and out[-1]["chapter"] == chapter:
            current["vetoed"] = True
        elif section is not None and out:
            prev = next((u for u in reversed(out) if u["chapter"] == chapter and u["section"] is None), None)
            if prev is not None and prev.get("vetoed"):
                current["vetoed"] = True
        out.append(current)
        return current

    def quoted_in_proclamation(page_no: int, following: list[str]) -> bool:
        """A resolution heading in the pages after a proclamation, with no operative clause behind it: the proclamation
        quotes the resolutions it declares (1973 pp. 1008-1021, 1971 p. 1041), they are not the volume's own."""
        return (
            proclamation_end is not None and page_no - proclamation_end <= 30 and not _OPERATIVE.search("\n".join(following[:10]))
        )

    def hold_in_shell(abbrev: str, line: str) -> bool:
        """A resolution heading right under a bare "CHAPTER 203" (2021, 2019, 2024; "CHAPTER 2 / H.C. R. 2001" in 2001):
        the resolution became that chapter, so its text goes in the chapter's unit and the chapter keeps its number
        instead of leaving an empty chapter behind. The heading printed again is held too."""
        nonlocal shell_resolution
        if shell_resolution == (chapter, abbrev):
            return True
        if (
            current is not None
            and current["section"] is None
            and chapter
            and chapter.isdigit()
            and all(pats["chapter"].match(l) for l in current["lines"] if l.strip())
        ):
            current["lines"].append(line.strip())
            shell_resolution = (chapter, abbrev)
            return True
        return False

    def reset_sections(heading: bool = True) -> None:
        """Forget the section sequence; a recognised heading also clears the inferred flags."""
        nonlocal sec_last, sec_suffix, shadow, pending_article, chapter_inferred, article_inferred
        sec_last, sec_suffix, shadow, pending_article = None, "", None, None
        if heading:
            chapter_inferred = article_inferred = False

    def split_tail(unit: dict, index: int, page_no: int, **fields) -> dict:
        """Move unit["lines"][index:] into a new unit that follows it."""
        nonlocal current
        new = {
            "chapter": unit["chapter"],
            "subchapter": unit["subchapter"],
            "article": unit["article"],
            "section": None,
            "pages": [page_no],
            "lines": unit["lines"][index:],
        }
        if unit.get("run"):
            new["run"] = unit["run"]
        new.update(fields)
        del unit["lines"][index:]
        while unit["lines"] and not unit["lines"][-1]:
            unit["lines"].pop()
        out.insert(out.index(unit) + 1, new)
        current = new
        return new

    def renumber_heading(unit: dict, number: str, printed: str) -> None:
        """Write a repaired section number into the unit's heading line ("Section 38." -> "Section 3.")
        and keep what the page printed as ``section_raw``, as ``chapter_raw`` does for chapters."""
        if unit["lines"] and (hm := pats["section"].match(unit["lines"][0])):
            head = unit["lines"][0]
            unit["lines"][0] = head[: hm.start(1)] + number + head[hm.end(1) :]
        unit["section_raw"] = printed

    def infer_chapter(page_no: int, li: int) -> bool:
        """The current unit ends with the start of a new act (title and enacting
        clause) but no chapter heading was recognised: carve those lines into
        a new chapter unit numbered from the sequence."""
        nonlocal chapter, subchapter, article, chapter_raw, chapter_inferred, article_inferred, last_no
        if current is None or chapter is None:
            return False
        lines = current["lines"]
        lo = max(0, len(lines) - _ENACT_LOOKBACK)
        hits = [i for i in range(lo, len(lines)) if _ENACT_CUE.search(lines[i])]
        if not hits:
            return False
        if any(_QUOTED_ACT.search(l) for l in lines[lo : hits[-1]]):
            return False  # "an act, in title and form as follows": the enacting clause of the act a measure proposes
        title = [i for i in range(lo, len(lines)) if _ACT_TITLE.match(lines[i])]
        cut = title[-1] if title and title[-1] <= hits[-1] else hits[-1]
        raw = None
        for j in range(cut - 1, max(lo, cut - 4) - 1, -1):  # a mangled heading just above the title
            if re.match(r"^C\S{4,8}\b", lines[j]) and len(lines[j]) <= 16:
                raw, cut = lines[j], j
                break
            if len(lines[j]) > 24:  # skip blank and bill-number lines ("(House Bill 12)", "S.B. 1")
                break
        if raw is None and (vetoed := _bill_after_veto_letter(lines, cut, lo)):
            # the bill the Governor's letter just above returns "bearing my veto", printed after it with no
            # chapter number (1935 HB 194): a vetoed bill, not the next chapter
            name, at = vetoed
            chapter, subchapter, article, chapter_raw = name, None, None, None
            chapter_inferred = article_inferred = False
            split_tail(current, at, page_no, chapter=name, subchapter=None, article=None, vetoed=True)
            return True
        printed = None
        if raw:
            token = re.sub(r"^\S+\s*", "", raw)
            pdigits = re.sub(r"\D", "", token.split()[0].translate(_CONFUSABLE)).lstrip("0") if token.split() else ""
            printed = int(pdigits) if pdigits else None
        if chapter.isdigit() and printed is not None and printed == int(chapter):
            return False  # the current chapter's own heading again: a page scanned twice, not a new act
        if chapter.isdigit():
            expected = int(chapter) + 1
            if printed is not None and (
                expected <= printed <= expected + _MAX_CHAPTER_GAP
                or (printed > expected + _MAX_CHAPTER_GAP and _printed_jump_holds(printed_heads, printed, page_no, li))
            ):
                number = str(printed)
            else:
                number = str(expected)
        elif chapter.startswith("BALLOT-") and printed is None:
            # several measures printed under one "(On Official Ballot Nos. 302-308)" line: number them
            base, _, n = chapter.rpartition("-m")
            number = f"{base if n.isdigit() else chapter}-m{int(n) + 1 if n.isdigit() else 2}"
        elif (
            raw is None
            and not vetoed_mode
            and current.get("vetoed")
            and re.fullmatch(r"[HS]B-\d+", chapter)
            and last_no is not None
        ):
            # an act whose CHAPTER line is lost entirely, after a bill the letter before it vetoed (1935 HB 194, which
            # left the sequence at 107): the sequence's next chapter, not more of the vetoed bill. Under a BILLS VETOED
            # heading (vetoed_mode) the acts that follow are more vetoed bills, so this does not apply there.
            number = str(last_no + 1)
        else:
            # After the resolutions only a printed (if mangled) heading can place an act, and
            # only one that fits the volume's numbering: a long act moved to the back of the
            # volume, not a chapter of another session that a resolution refers to.
            token = re.sub(r"^\S+\s*", "", raw or "")
            digits = re.sub(r"\D", "", token.translate(_CONFUSABLE)).lstrip("0")
            if not digits or last_no is None or int(digits) > last_no + _MAX_CHAPTER_GAP:
                return False
            if any(_BALLOT_CUE.search(l) for l in lines[lo:cut]):
                return False  # an act of an earlier session reprinted with the election results
            number = digits
        chapter, subchapter, article = number, None, None
        if number.isdigit():
            last_no = int(number)
        chapter_raw = raw
        chapter_inferred, article_inferred = True, False
        fields = {"chapter": chapter, "subchapter": None, "article": None, "chapter_inferred": True}
        if raw:
            fields["chapter_raw"] = raw
        split_tail(current, cut, page_no, **fields)
        return True

    prev_key: str | None = None
    prev_marks: tuple[frozenset[str], frozenset[int]] | None = None
    prev_page: str | None = None
    for page_no, text in enumerate(pages, start=1):
        if sequenced and (
            _INDEX_PAGE.search("\n".join(text.split("\n")[:8]))
            or (_INDEX_PAGE_CHAP.search("\n".join(text.split("\n")[:8])) and back_matter_kind(text) is None)
        ):
            continue  # index pages list "Sec. 1. Short title ... 42" entries that are not headings
        if sequenced:
            key, marks = _page_key(text), (page_measures(text), page_folios(text))
            if duplicate_page(prev_key, key, prev_marks, marks, prev_page, text):
                if dropped is not None:
                    dropped.append(page_no)
                continue  # the same printed page scanned twice
            prev_key, prev_marks, prev_page = key, marks, text
        bk = back_matter_kind(text) if sequenced and out else None
        if bk == "election_results" and measures_in_results:
            bk = None  # "2016 GENERAL ELECTION RESULTS" heads every page, the measures' own text included
        elif bk:
            measures_in_results = False
        elif measures_in_results and sequenced and _canvass_follows(pages, page_no):
            # the canvass tables after the last measure: no running "ELECTION RESULTS" head, and the Secretary
            # of State's canvass lines on this page or within the next three (2017 p. 1340, 2021 vol. 3 p. 1170)
            bk, measures_in_results = "election_results", False
        if bk:
            proclamation_end = None
            back = {"kind": bk, "pages": [page_no]}
            vetoed_mode = bk == "vetoed_bills"
            if blocks is not None:
                blocks.append(back)
        elif back is not None:
            back["pages"].append(page_no)
        cleaned = textclean.strip_running_heads(text)
        if sequenced:
            cleaned = _ENACT_JOIN.sub(r"\1\n", cleaned)
            cleaned = _MIDLINE_HEADING.sub("\n", cleaned)
        lines_on_page = cleaned.splitlines()
        if sequenced and back is None and current is not None and chapter and chapter.isdigit():
            top = [l for l in text.splitlines() if l.strip()][:2]
            rh = next((m for l in top if (m := _RUNNING_CH_SECTION.search(l))), None)
            n = int(rh.group(1)) if rh else None
            nxt = [l for l in pages[page_no].splitlines() if l.strip()][:2] if page_no < len(pages) else []
            ahead = textclean.strip_running_heads(pages[page_no]).splitlines() if page_no < len(pages) else []
            later = next((int(m.group(1)) for l in nxt if (m := _RUNNING_CH_SECTION.search(l))), None)
            if (
                n is not None
                and int(chapter) < n <= int(chapter) + _MAX_CHAPTER_GAP
                and n not in seen_chapters
                and (later is None or later >= n)  # 2017 p. 1066 "Ch. 335" between two "Ch. 333": a misread head
                and not any(pats["chapter"].match(l) for l in lines_on_page)
                # 2017 vol. 2 p. 537 ends chapter 278 under a "Ch. 279, § 6" head: the heading of 279 itself is still ahead
                and not any((hm := pats["chapter"].match(l)) and hm.group(1).strip() == str(n) for l in ahead)
            ):
                # "Ch. 14, § 1 46th LEGISLATURE" atop a page whose act's heading was on a page missing from the scan
                # (2004 vol. 1, 2016 vol. 1, 1993 vol. 2): its text is that chapter's, not the last one's
                assert rh is not None  # n is only set from rh
                chapter, subchapter, article, chapter_raw = str(n), None, None, None
                last_no = max(last_no or 0, n)
                seen_chapters.add(n)
                reset_sections()
                chapter_inferred = True
                start(None, page_no, rh.string.strip())
        held_here = 0  # lines of this page passed over as back matter
        for li, line in enumerate(lines_on_page):
            if vetoed_mode and back is None and _NEXT_PART.match(line):
                vetoed_mode = False  # "MEMORIALS AND RESOLUTIONS" after the last vetoed bill
                continue
            if (
                sequenced
                and current is not None
                and _APPENDIX.match(line)
                and sum(1 for l in lines_on_page[:li] if l.strip()) < 2
            ):
                # the page opens an appendix: its own unit, so the reprinted act's text is neither a resolution's nor back matter
                letter = next((l.strip() for l in lines_on_page[li + 1 : li + 4] if l.strip()), "")
                chapter = "APPENDIX-" + (letter if re.fullmatch(r"[A-Z]", letter) else "A")
                subchapter = article = chapter_raw = None
                back = None
                reset_sections()
                start(None, page_no, line)
                continue
            if back is not None:
                if _NEXT_PART.match(line) and not (back["kind"] == "index" and line.rstrip().endswith(":")):
                    # an index topic ("HOUSE CONCURRENT MEMORIALS:") is not the part heading it spells
                    back = None  # "MEMORIALS AND RESOLUTIONS": the back matter is over, the next part's units follow
                    continue
                if not _opens_unit(
                    pats,
                    line,
                    lines_on_page[li + 1 : li + 6],
                    back["kind"],
                    lines_on_page[li + 1 : li + 11],
                    next((l for l in reversed(lines_on_page[:li]) if l.strip()), ""),
                    back.get("signed", False),
                ):
                    held_here += bool(line.strip())
                    if _SIGNED.search(line):
                        back["signed"] = True
                    continue  # back matter: no unit's text
                measures_in_results = back["kind"] == "election_results"
                if not held_here and len(back["pages"]) > 1 and back["pages"][-1] == page_no:
                    back["pages"].pop()  # the block ended with the page before: none of this one is back matter
                proclamation_end = page_no if back["kind"] == "proclamation" else None
                back = None
            m = pats["chapter"].match(line)
            if m and re.search(r"[Cc]hapter", line[: m.start(1)]):
                due = int(chapter) if chapter and chapter.isdigit() else last_no
                if due is None:
                    due = seed if seed is not None else 0  # a volume's first chapter ("Chapter 1", 1976 1st special session)
                if not (
                    kind == "session-laws"
                    and due is not None
                    and re.sub(r"^[iIl|!](?=\d)", "", m.group(1)) == str(due + 1)  # "Chapter i126"
                    and _ACT_MARKER.search("\n".join([line[m.end() :]] + lines_on_page[li + 1 : li + 5]))
                ):
                    m = None  # "chapter 13" in running text
            if (
                m
                and kind == "session-laws"
                and current is not None
                and current["section"] is None
                and str(chapter).startswith(("BALLOT-", "MEASURE-"))
                and re.sub(r"\D", "", m.group(1).translate(_CONFUSABLE)) != str((last_no or 0) + 1)
            ):
                # the chapter a referred measure was given by the session that passed it, printed under its ballot line:
                # "(On Official Ballot No. 100-101) / | CHAPTER 75 / (HOUSE BILL No. 28) / REFERENDUM MEASURE" (the
                # 1925 volume p. 553, Laws 1923 ch. 75 referred to the 1924 election), the measure's own heading and not
                # an act of the volume's session (taken for chapter 85, one digit from 75, after its chapter 84)
                current["lines"].append(line.strip())
                if current["pages"][-1] != page_no:
                    current["pages"].append(page_no)
                continue
            if m:
                num = m.group(1)
                current_no = int(chapter) if chapter and chapter.isdigit() else last_no
                is_roman = re.fullmatch(r"[IVXLC]+", num) is not None
                if (
                    is_roman
                    and current_no is not None
                    and set(num) <= {"I"}
                    and len(num) == len(str(current_no + 1))
                    and num.replace("I", "1") == str(current_no + 1)
                ):
                    is_roman, num = False, str(current_no + 1)  # "CHAPTER III." where 111 is due: ones read as I
                # a roman chapter is the open act's own sub-chapter when it does not continue the act numbering, or when
                # it continues the act's run of roman sub-chapters: a code's "CHAPTER I." to "CHAPTER VII." in chapter 2
                # (1927 4th special session), where III would otherwise be taken for chapter 3
                continues_sub = (
                    is_roman
                    and subchapter is not None
                    and re.fullmatch(r"[IVXLC]+", subchapter or "") is not None
                    and roman_to_int(subchapter) + 1 == roman_to_int(num)
                )
                if (
                    is_roman
                    and chapter is not None
                    and kind == "session-laws"
                    and (roman_to_int(num) != (current_no or 0) + 1 or continues_sub)
                ):
                    subchapter, article, chapter_raw = num.upper(), None, None
                elif is_roman:
                    chapter, subchapter, article = str(roman_to_int(num)), None, None
                    last_no = int(chapter)
                    chapter_raw = num if chapter != num else None
                elif kind != "session-laws":
                    chapter, subchapter, article, chapter_raw = num, None, None, None
                else:
                    digits = re.sub(r"\D", "", num.translate(_CONFUSABLE))
                    if (
                        current_no is not None
                        and digits.isdigit()
                        and int(digits) == run_first
                        and int(digits) < current_no
                        and not run_has_sections
                    ):
                        # A front table of contents lists every chapter heading; the body then
                        # restarts the sequence. Drop the section-less run and start over.
                        del out[run_start:]
                        current_no, last_no = None, None
                        seen_chapters.clear()
                    lookahead = []
                    for nxt in lines_on_page[li + 1 : li + 5]:
                        if pats["chapter"].match(nxt):
                            break
                        lookahead.append(nxt)
                    followed_by_act = bool(_ACT_MARKER.search("\n".join([line[m.end() :]] + lookahead)))
                    prev_text = next((l for l in reversed(current["lines"]) if l), "") if current else ""
                    if (
                        num.strip().rstrip(".:;,") == "1"
                        and current_no is not None
                        and current_no >= 2
                        and run_has_sections
                        and followed_by_act
                        and 1 in seen_chapters
                    ):
                        # The numbering starts again at a printed "CHAPTER 1" with an act behind it: a
                        # second session bound into the same volume (1944: 1st and 2nd special sessions;
                        # 1933: the 1st special session after the regular session). Keep the printed
                        # numbers and mark the run; the ingest files it under its own session.
                        run += 1
                        run_start, run_first, run_has_sections = len(out), 1, False
                        seen_chapters.clear()
                        current_no, last_no = None, None
                    elif (
                        followed_by_act
                        and digits.isdigit()
                        and current_no is not None
                        and 1 < int(digits) <= current_no
                        and any(u["chapter"] == str(int(digits) - 1) and not u.get("chapter_raw") for u in out)
                        and any(u["chapter"] == digits for u in out)
                        and all(
                            re.fullmatch(r"[IVXLC]+", u.get("chapter_raw") or "")
                            for u in out
                            if u["chapter"] and u["chapter"].isdigit() and int(u["chapter"]) >= int(digits)
                        )
                    ):
                        # "CHAPTER III" to "CHAPTER VII" inside a code act were taken for chapters 3-7; the
                        # printed arabic "CHAPTER 3." with a bill behind it (1927) shows they were the
                        # act's own divisions. Demote them to sub-chapters and take the heading.
                        for u in out:
                            if u["chapter"] and u["chapter"].isdigit() and int(u["chapter"]) >= int(digits):
                                u["chapter"], u["subchapter"] = str(int(digits) - 1), u.pop("chapter_raw")
                        seen_chapters -= {n for n in seen_chapters if n >= int(digits)}
                        current_no = last_no = int(digits) - 1
                    if current_no is not None and chapter_inferred and digits.isdigit() and int(digits) == current_no:
                        fixed, repaired = str(current_no), digits != num  # the print confirms what we inferred
                    elif (
                        digits.isdigit()
                        and int(digits) in seen_chapters
                        and digits == num.strip().rstrip(".:;,")
                        and not (followed_by_act and int(digits) != current_no)
                    ):
                        fixed, repaired = None, False  # a chapter already seen: running head or cross-reference
                    elif (
                        followed_by_act
                        and digits.isdigit()
                        and current_no is not None
                        and chapter is not None
                        and chapter.isdigit()  # not a chapter of an earlier session quoted by a referred measure (1928)
                        and int(digits) > current_no + 1 + _MAX_CHAPTER_GAP
                        and int(digits) not in seen_chapters
                        and _printed_jump_holds(printed_heads, int(digits), page_no, li)
                    ):
                        # the book's own number past a gap in its numbering (1913 2nd special session: 23, then
                        # "CHAPTER £1." for 51, 52, 53): kept, not repaired to the next number due
                        fixed, repaired = str(int(digits)), digits != num.strip().rstrip(".:;,")
                    else:
                        fixed, repaired = repair_chapter_number(num, current_no if current_no is not None else seed)
                    if (
                        fixed is None
                        and followed_by_act
                        and current_no is not None
                        and digits.isdigit()
                        and len(str(current_no + 1)) > 1
                        and len(digits) == len(str(current_no + 1)) + 1
                        and digits.endswith(str(current_no + 1))
                        and digits == num.strip().rstrip(".:;,")
                    ):
                        fixed, repaired = str(current_no + 1), True  # "CHAPTER 229" for 29: a stray digit from the line above
                    if (
                        fixed is not None
                        and digits.isdigit()
                        and current_no is not None
                        and len(digits) < len(fixed)
                        and not followed_by_act
                    ):
                        # "CHAPTER 6." inside a code act (Probate Code chapter 6), not chapter 76 missing a digit
                        fixed = None
                    if (
                        fixed is not None
                        and not followed_by_act
                        and current is not None
                        and current["section"] is not None
                        and (
                            repaired
                            or line[m.end() :].strip()
                            or prev_text.rstrip().endswith(",")
                            or _QUOTE_CUE.search(prev_text)
                        )
                        and not any(_ENACT_CUE.search(l) for l in lines_on_page[li + 1 : li + 9])
                    ):
                        # Statute text inside a section, not an act: "TITLE 36, / CHAPTER 17." wrapped
                        # from a citation, "CHAPTER 3. C. ABANDONED MONIES ...", or the heading of a
                        # code chapter the act adds ("CHAPTER 41 / MANAGEMENT OF CHARITABLE FUNDS /
                        # ARTICLE 1"), or a line right after "is amended by adding chapter 4, / to read:" (2014
                        # Department of Child Safety). A real heading is followed by a bill line, "AN ACT" or, when
                        # the OCR mangled those ("iN ACT"), the enacting clause a few lines down.
                        fixed = None
                    if (
                        fixed is not None
                        and current is not None
                        and current["section"] is None
                        and re.search(r"\b(?:ADDING|AMENDING|REPEALING|TRANSFERRING)\s*$|\bTITLE\s+\d+,\s*$", prev_text, re.I)
                    ):
                        fixed = None  # an act's title wrapped onto it: "... BY ADDING / CHAPTER 6." (1987 3rd special session)
                    if (
                        (fixed is None or repaired)
                        and digits.isdigit()
                        and current_no is not None
                        and followed_by_act
                        and current_no - _MAX_CHAPTER_GAP <= int(digits) < current_no
                        and int(digits) not in seen_chapters
                    ):
                        fixed, repaired = digits, digits != num  # printed out of order (1956: 40, 44, 42, 43)
                    if (
                        fixed is None
                        and not followed_by_act
                        and not line[m.end() :].strip()
                        and prev_text.rstrip().endswith(",")
                        and not prev_text.lstrip().startswith("Approved")
                    ):  # "Approved March 17th, 1919, / CHAPTER 76."
                        # a citation wrapped onto it: "... PURSUANT TO TITLE 41, / CHAPTER 6." (2011 vol. 2 p. 1259,
                        # Proposition 203): the previous line stops mid-sentence, so this is its end, not a sub-chapter
                        assert current is not None  # prev_text is "" without an open unit
                        current["lines"].append(line.strip())
                        continue
                    if (
                        fixed is None
                        and current is not None
                        and digits.isdigit()
                        and current_no is not None
                        and int(digits) < current_no
                        and not followed_by_act
                        and int(digits) not in seen_chapters
                        and not line[m.end() :].strip()
                        and (line.rstrip().endswith((",", ";")) or _CITE_TAIL.search(prev_text))
                    ):
                        # a federal code chapter cited across the line break ("... UNDER 18 UNITED STATES CODE /
                        # CHAPTER 44,", 2021 ch. 348): a comma after the number, or a previous line that stops
                        # mid-citation with no closing punctuation, makes it text, not a sub-chapter heading
                        current["lines"].append(line.strip())
                        continue
                    if (
                        fixed is None
                        and current is not None
                        and digits.isdigit()
                        and current_no is not None
                        and int(digits) < current_no
                        and not followed_by_act
                        and int(digits) not in seen_chapters
                        and re.search(r"\d", num)
                        and int(digits) > 0
                    ):
                        # a real digit is required, and no code chapter is numbered 0: "CHAPTER oy" (1975 ch. 69
                        # p. 312) read as 0 only through the confusable table and took 48 pages as subchapter 0
                        subchapter, article, chapter_raw = digits, None, None  # arabic sub-chapter of a code act
                        reset_sections()
                        start(None, page_no, line)
                        continue
                    if fixed is None:
                        if current is not None:  # not a heading: keep the line as text
                            current["lines"].append(line.strip())
                        continue
                    if current_no is None:
                        run_start, run_first, run_has_sections = len(out), int(fixed), False
                    chapter, subchapter, article = fixed, None, None
                    last_no = max(last_no or 0, int(fixed))
                    seen_chapters.add(int(fixed))
                    chapter_raw = num if repaired else None
                proclamation_end = None
                reset_sections()
                start(None, page_no, line)
                continue
            if "article" in pats and ((m := pats["article"].match(line)) or (m := pats.get("subdivision", _NEVER).match(line))):
                num = m.group(1)
                num = str(_NUMBER_WORDS[num.lower()]) if num.lower() in _NUMBER_WORDS else num
                num = str(roman_to_int(num)) if re.fullmatch(r"[IVXLC]+", num) else num
                if not sequenced:
                    article = num
                    reset_sections()
                    continue
                # Only a restart of the section numbering confirms a structural article;
                # otherwise the line is an article heading inside quoted statute text. An
                # ARTICLE line right after "is amended by adding article 7, to read:" is quoted.
                if current is not None:
                    prev_text = next((l for l in reversed(current["lines"]) if l), "")
                    in_title = current["section"] is None and not any("enacted" in l.lower() for l in current["lines"])
                    if not _QUOTE_CUE.search(prev_text) and not in_title:
                        pending_article = num
                    current["lines"].append(line.strip())
                    if current["pages"][-1] != page_no:
                        current["pages"].append(page_no)
                continue
            if "measure" in pats and (m := pats["measure"].match(line)):
                chapter = "BALLOT-" + re.sub(r"\D+", "-", m.group(1)).strip("-")
                subchapter = article = chapter_raw = None
                reset_sections()
                start(None, page_no, line)
                continue
            if (
                "bill" in pats
                and (m := pats["bill"].match(line) or (vetoed_mode and _VETOED_BILL.match(line)))
                and current is not None
                and (
                    vetoed_mode
                    or (
                        current["section"] is not None
                        and not any(_BALLOT_CUE.search(l) for l in current["lines"][-_ENACT_LOOKBACK:])
                    )
                )
            ):
                # a bill line that does not follow a chapter heading starts an unnumbered act (vetoed or
                # referred bills at the back of a volume), unless it is a measure reprinted with election results
                chapter = f"{m.group(1)[0]}B-{int(m.group(2))}"
                subchapter = article = chapter_raw = None
                reset_sections()
                start(None, page_no, line)
                if vetoed_mode:
                    current["vetoed"] = True
                continue
            if (
                "measure_head" in pats
                and pats["measure_head"].match(line)
                and (
                    _ACT_MARKER.search("\n".join(lines_on_page[li + 1 : li + 5]))
                    or _PEOPLE_ENACT.search("\n".join(lines_on_page[li + 1 : li + 10]))
                )
            ):
                just_started = (
                    current is not None and current["section"] is None and str(chapter).startswith(("MEASURE-", "BALLOT-"))
                )
                if just_started:
                    assert current is not None
                    current["lines"].append(line.strip())  # the heading of the measure whose unit is already open
                elif str(chapter).startswith("BALLOT-"):
                    base, _, n = str(chapter).rpartition("-m")  # another measure under the same ballot line
                    chapter = f"{base if n.isdigit() else chapter}-m{int(n) + 1 if n.isdigit() else 2}"
                    subchapter, article, chapter_raw = None, None, None
                    reset_sections()
                    start(None, page_no, line)
                else:
                    measure_count += 1
                    chapter, subchapter, article, chapter_raw = f"MEASURE-{measure_count}", None, None, None
                    reset_sections()
                    start(None, page_no, line)
                continue
            if "proposition" in pats and (m := pats["proposition"].match(line)):
                prop = f"PROP-{m.group(1)}"
                if prop == chapter:
                    continue  # repeated heading
                if _TALLY_ROW.match(next((l for l in lines_on_page[li + 1 :] if l.strip()), "")) or (
                    pats["proposition"].match(next((l for l in reversed(lines_on_page[:li]) if l.strip()), ""))
                    and not re.match(r"\W*OFFICIAL\s+TITLE", next((l for l in lines_on_page[li + 1 :] if l.strip()), ""), re.I)
                ):
                    # a line of a list of propositions or a tally row ("PROPOSITION 201 / YES / NO"), not a measure:
                    # the summary and tabulation pages are election results, passed over until a measure opens
                    measures_in_results = False
                    back = {"kind": "election_results", "pages": [page_no]}
                    if blocks is not None:
                        blocks.append(back)
                    held_here += 1
                    continue
                chapter, subchapter, article, chapter_raw = prop, None, None, None
                reset_sections()
                start(None, page_no, line)
                continue
            if "resolution_abbrev" in pats and (m := pats["resolution_abbrev"].match(line)):
                abbrev = m.group(1) + (m.group(2) or "") + m.group(3) + "-" + m.group(4)
                following = [l.strip() for l in lines_on_page[li + 1 : li + 6] if l.strip()][:2]
                for k, l in enumerate(
                    following
                ):  # the title may follow an "INTRODUCED BY ..." line; another heading ends the look
                    if pats["resolution_abbrev"].match(l) or pats["resolution"].match(l):
                        following = following[:k]
                        break
                if (
                    abbrev != chapter
                    and any(_ACT_TITLE.match(l) for l in following)
                    and not quoted_in_proclamation(page_no, lines_on_page[li + 1 : li + 11])
                ):
                    if hold_in_shell(abbrev, line):
                        continue
                    chapter, subchapter, article, chapter_raw = abbrev, None, None, None
                    proclamation_end = None
                    reset_sections()
                    start(None, page_no, line)
                    continue
                # otherwise a running head ("S.C.R. 1044" above body text) or a reference: plain text
            if "resolution" in pats and (m := pats["resolution"].match(line)):
                number = m.group(4)
                if quoted_in_proclamation(page_no, lines_on_page[li + 1 : li + 11]):
                    number = None
                elif not number.isdigit():  # "NO. t": accept as 1 only when the resolution's title follows
                    following = [l.strip() for l in lines_on_page[li + 1 : li + 6] if l.strip()][:2]
                    if not any(_ACT_TITLE.match(l) for l in following):
                        number = None
                    number = "1" if number else None
                if number is None:
                    pass  # plain text
                else:
                    abbrev = m.group(1)[0] + (m.group(2) or " ")[0].strip() + m.group(3)[0] + "-" + number
                    if abbrev == chapter:  # running head repeating the heading
                        continue
                    if hold_in_shell(abbrev, line):
                        continue
                    if (
                        current is not None
                        and current["section"] is None
                        and str(chapter).startswith("PROP-")
                        and sum(1 for l in current["lines"] if l.strip()) <= 4
                    ):
                        # "PROPOSITION 300 / OFFICIAL TITLE / SENATE CONCURRENT RESOLUTION 1005" among the election
                        # results: the resolution's heading is the measure's title line, not another unit
                        current["lines"].append(line.strip())
                        continue
                    chapter, subchapter, article, chapter_raw = abbrev, None, None, None
                    proclamation_end = None
                    reset_sections()
                    start(None, page_no, line)
                    continue
            if (
                sequenced
                and current is not None
                and sec_last is None
                and chapter
                and chapter.isdigit()
                and _UNLABELLED_AMEND.match(line)
                and not pats["section"].match(line)
                and (current.get("section_inferred") or (current["section"] is None and _unlabelled_start(current) is not None))
            ):
                # An act printed with no "Sec. N." labels at all (1967 ch. 58): each "Section 3-709 is amended to read:" opens a
                # section numbered in order, and the "Title 3, chapter 5, ..." paragraph after the enacting clause is the first.
                # The numbers are not printed, so every such unit carries section_inferred (ADR 0003).
                if current["section"] is None:
                    at = _unlabelled_start(current)
                    nxt = 1
                    if at < len(current["lines"]):
                        split_tail(current, at, page_no, section="1", section_inferred=True, pages=list(current["pages"]))
                        nxt = 2
                else:
                    nxt = int(current["section"]) + 1
                start(str(nxt), page_no, line)
                current["section_inferred"] = True
                if chapter is not None:
                    run_has_sections = True
                continue
            orig_line, glyph_print, fixed_head, stray_word = line, None, None, ""
            lettered = pats["section"].match(line)  # "Sec. 3G." is read as 3G; it may be the 36 due, with a 6 read as G
            if (
                sequenced
                and current is not None
                and (not lettered or re.fullmatch(r"\d+[A-Za-z]", lettered.group(1)))
                and (sec_last is not None or (current["section"] is None and _after_enacting(current)))
            ):
                fixed_head = repair_heading(line, 1 if sec_last is None else sec_last + 1, sec_last is None)
                if fixed_head:
                    line, glyph_print, stray_word = fixed_head
                    glyph_print = glyph_print or None
            if (
                sequenced
                and current is not None
                and not fixed_head
                and not pats["section"].match(line)
                and (sec_last is not None or (current["section"] is None and _after_enacting(current)))
                and (bh := buried_heading(line, 1 if sec_last is None else sec_last + 1))
            ):
                line, glyph_print, stray_word = bh
                glyph_print = glyph_print or None
            if (m := pats["section"].match(line)) and not _cite_fragment(line, m):
                raw = m.group(1)
                printed_raw = None  # set when the number is repaired; the heading is rewritten and the print kept
                if not raw.isdigit() and (not raw[:1].isdigit() or re.fullmatch(r"\d{1,3}[OoIli]", raw)):
                    glyphs = raw.translate(_SECTION_GLYPHS)  # "1O" -> "10", "i" -> "1"
                    raw = glyphs if glyphs.isdigit() else raw
                if not sequenced or current is None:
                    if chapter is not None:
                        run_has_sections = True
                    start(raw, page_no, line)
                    continue
                rest = line[m.end() :].strip()
                if raw.isdigit() and re.fullmatch(r"[lLI|!]\.?", rest):
                    raw += "1"  # "Sec. 1 L" is "Sec. 11."
                num, suffix = _section_number(raw)
                weak = "," in line[m.end(1) : m.end()]  # comma where the period should be
                bare = not line[m.end(1) : m.end()].strip()  # "SECTION 8 PROGRAM": no punctuation at all
                shouting = not re.search(r"[a-z]", line)  # act titles are set in capitals
                fits = num == (1 if sec_last is None else sec_last + 1)
                prev_line = next((l for l in reversed(current["lines"]) if l), "")
                accept = False
                in_title = current["section"] is None and not any("enacted" in l.lower() for l in current["lines"])
                # "Sec. 2, Title 30, chapter 5, ..." opens an amendment when it is the number due (a gap of a few
                # lost headings is tolerated): the comma is the OCR's period
                amend_lead = (
                    weak
                    and bool(_AMEND_LEAD.match(rest))
                    and (fits or (sec_last is not None and sec_last + 1 < num <= sec_last + 1 + _MAX_SECTION_GAP))
                )
                model_text = False
                if _LAND_DESC.match(rest):
                    pass  # "Sec. 3, T 14 S, R 11 E; thence": a township and range land description, not a heading
                elif (
                    not fits
                    and current["section"] is not None
                    and _MODEL_CAPTION.match(line)
                    and re.match(r"\W*Sec\.", current["lines"][0] if current["lines"] else "")
                    and any(_QUOTE_CUE.search(l) for l in current["lines"][:3])
                    and not any(_ENACT_CUE.search(l) for l in current["lines"])
                ):  # (a new act whose "CHAPTER" heading
                    # was misread opens with "Section 1. Heading change", 2001 ch 250)
                    model_text = True  # "Section 2. Definitions." inside a quoted model statute (2012-14 tobacco escrow
                    # statute, 44-7101): this act's headings read "Sec. N.", so a spelled-out title-case caption
                    # inside an open amended-to-read block is the quoted text's own
                elif _ODD_KEY.match(line) and (not fits or in_title or _QUOTE_CUE.search(prev_line)):
                    pass  # "section 1. Section 8-230.02" is the first section only; a lowercase keyword elsewhere is running text
                elif weak and _XREF_WORDS.match(rest) and not amend_lead and not (fits and _AMENDING.search(line)):
                    pass  # a citation ("Sec. 3, Chapter 49, S. L. 1921")
                elif _GLUED_MARK.match(line) and (not fits or in_title or pending_article is not None):
                    pass  # "‘Sec. 2." opens a quoted statute's own section unless it is the next number due
                    # (and a first section before any enacting clause, or one under an ARTICLE heading, is quoted text:
                    # a resolution's "“SECTION 1.", the Prohibition amendment in 1918 chapter 13)
                elif _GLUED_MARK.match(line) and _QUOTE_COMPACT_CUE.search(prev_line):
                    pass  # '"Section 3. Nature, size ..." after "replaced with the following:" is the quoted text's own (2000 compact)
                elif re.match(r"\s*[“\"‘]", rest) and ":" in line[m.end(1) : m.end()]:
                    pass  # "Section 7: “The appropriations ..." opens quoted statute text
                elif in_title and re.match(r"^\s*(?:\S{1,2}\s+){0,2}(?:SECTION|SEC\.)", line):
                    pass  # a wrapped line of the act's capitalised title ("CHAPTER 158, / SECTION 2. ...")
                elif (weak or bare or not line.lstrip().upper().startswith("S")) and shouting and rest:
                    pass  # a wrapped line of an act title ("SECTION 3, AND AMENDING SECTION 41-2373.01", "1, SECTION 2.")
                elif _QUOTE_CUE.search(prev_line) and not (
                    sec_last is not None and num == sec_last + 1 and _AMENDING.search(line)
                ):
                    pass  # the quoted statute's own heading (some text layers misplace a
                    # wrapped "read:" above the heading, hence the sequence escape)
                elif pending_article is not None and (sec_last is None or num <= sec_last):
                    article, sec_last = pending_article, None  # numbering restarts per article
                    article_inferred = False
                    accept = True
                elif sec_last is None:
                    accept = True
                elif num == 1 and suffix and infer_chapter(page_no, li):
                    accept, suffix = (
                        True,
                        "",
                    )  # "Seetion 1s" under a new act's title and enacting clause (1934 3rd special session ch 5)
                elif num == sec_last + 1 or (num == sec_last and suffix and suffix != sec_suffix):
                    accept = True
                elif (
                    num == 2
                    and sec_last == 7
                    and not weak
                    and out
                    and out[-1] is current
                    and len(out) > 1
                    and out[-2]["section"] is None
                    and out[-2]["chapter"] == chapter
                ):
                    # the act's first section was read as 7 for 1 and the next heading is 2: the sequence mends it
                    renumber_heading(current, "1", "7")
                    current["section"], sec_last = "1", 1
                    accept = True
                elif amend_lead:
                    accept = True
                elif shadow is not None and shadow[0] == sec_last + 1 and num == shadow[0] + 1 and not weak:
                    # "Section 38." was parked as a stray-digit reading of 3 (1925 p. 607); "Sec. 4." confirms it
                    s_num, s_unit, s_index, s_raw = shadow
                    new = split_tail(s_unit, s_index, s_unit["pages"][-1], section=str(s_num))
                    renumber_heading(new, str(s_num), s_raw)
                    current["pages"] = [s_unit["pages"][-1]] if s_unit["pages"] else [page_no]
                    accept = True
                elif not weak and sec_last + 1 < num <= sec_last + 1 + _MAX_SECTION_GAP:
                    accept = True
                elif (
                    not weak
                    and not suffix
                    and _one_confusable_digit_off(
                        str(num),
                        str(sec_last + 1),
                        _CONFUSABLE_DIGITS_NAMED
                        if _AMENDED_STATUTE.match(rest) and not (shadow is not None and num == shadow[0] + 1)
                        else None,
                    )
                ):  # (not a heading that confirms a parked one)
                    printed_raw, num = str(num), sec_last + 1  # "Sec. 8." where 3 is due: the typeface's 3 reads as 8
                    accept = True
                elif num <= sec_last and infer_chapter(page_no, li):
                    accept = True
                elif shadow is not None and num == shadow[0] + 1:
                    s_num, s_unit, s_index, _s_raw = shadow
                    fields = {"section": str(s_num)}
                    if sec_last is not None and s_num <= sec_last and article and article.isdigit():
                        # numbering restarted inside an act with articles: an article heading was lost
                        article, article_inferred = str(int(article) + 1), True
                        fields.update(article=article, article_inferred=True)
                    split_tail(s_unit, s_index, s_unit["pages"][-1], **fields)
                    current["pages"] = [s_unit["pages"][-1]] if s_unit["pages"] else [page_no]
                    accept = True
                if not accept:
                    current["lines"].append(orig_line.strip())
                    if current["pages"][-1] != page_no:
                        current["pages"].append(page_no)
                    if (
                        not weak
                        and not glyph_print
                        and not model_text
                        and not _QUOTE_CUE.search(prev_line)
                        and not _GLUED_MARK.match(line)
                    ):
                        # (a glued quote mark marks quoted text, never a heading to confirm later)
                        # park the heading; a stray-digit reading of the due number ("38" for 3) is
                        # parked as that number so the next heading can confirm it
                        lost = (
                            _NAMES_STATUTE.match(rest)
                            and not suffix
                            and (
                                num == sec_last
                                or (
                                    len(str(num)) + 1 == len(str(cast(int, sec_last) + 1))
                                    and str(cast(int, sec_last) + 1).endswith(str(num))
                                )
                            )
                        )
                        # (the same for "Sec. 2." printed twice or "Sec. 6." for 16 when the heading names its statute:
                        # parked as the number due, a later heading confirms it)
                        parked = (
                            sec_last + 1
                            if sec_last is not None and not suffix and (_extra_digit(str(num), str(sec_last + 1)) or lost)
                            else num
                        )
                        shadow = (parked, current, len(current["lines"]) - 1, str(num))
                    continue
                if chapter is not None:
                    run_has_sections = True
                sec_last, sec_suffix, shadow, pending_article = num, suffix, None, None
                if stray_word:  # a word of the text above the heading, glued to it
                    current["lines"].append(stray_word)
                start(str(num) + suffix, page_no, line)
                if printed_raw:
                    renumber_heading(current, str(num), printed_raw)
                if glyph_print:
                    current["section_raw"] = glyph_print  # the print is kept, as for a repaired chapter number
                continue
            if current is None:
                if not out and line.strip():
                    preamble.append((page_no, line.strip()))  # text before the first heading (an unnumbered first act)
                continue
            if line.strip():
                current["lines"].append(line.strip())
                if current["pages"][-1] != page_no:
                    current["pages"].append(page_no)
            elif current["lines"] and current["lines"][-1]:
                current["lines"].append("")
    for unit in out:
        while unit["lines"] and not unit["lines"][-1]:
            unit["lines"].pop()
    # An unnumbered first act (1912 prints "ACTS" then "AN ACT" with no "CHAPTER 1"):
    # when the first heading found is 2 and sections precede it, they are chapter 1.
    first = next((u for u in out if u["chapter"] is not None), None)
    if kind == "session-laws" and first is not None and first["chapter"] == "2":
        for unit in out:
            if unit is first:
                break
            if unit["section"] is not None:
                unit["chapter"], unit["chapter_inferred"] = "1", True
        # Its heading, title and enacting clause precede "Section 1.": from the last "AN ACT" on they are chapter 1's unit.
        start_at = next((i for i in range(len(preamble) - 1, -1, -1) if re.match(r"AN\s+ACT\b", preamble[i][1], re.I)), None)
        if start_at is not None and out and out[0]["chapter"] == "1" and out[0].get("chapter_inferred"):
            head = preamble[start_at:]
            out.insert(
                0,
                {
                    "chapter": "1",
                    "subchapter": None,
                    "article": None,
                    "section": None,
                    "pages": sorted({n for n, _ in head}),
                    "lines": [l for _, l in head],
                    "chapter_inferred": True,
                },
            )
    if kind == "session-laws":
        _renumber_misread_twins(out)
        _number_bill_units_from_running_heads(out, pages)
    return out


_RESOLUTION_ID = re.compile(r"(?:[HS][CJ]?[MR]|[HS]B|BALLOT|PROP|MEASURE)-[\d-]+(?:-m\d+)?")


def unit_path(unit: dict) -> Path:
    parts = []
    if unit["chapter"] and _RESOLUTION_ID.fullmatch(unit["chapter"]):
        parts.append(unit["chapter"].lower())  # hcr-2001/, scm-3/, ballot-300-301/
    elif unit["chapter"]:
        parts.append(f"chapter-{slugify(unit['chapter'])}")
    if unit.get("subchapter"):
        parts.append(f"subchapter-{slugify(unit['subchapter'])}")
    if unit["article"]:
        parts.append(f"article-{slugify(unit['article'])}")
    name = f"section-{slugify(unit['section'])}.md" if unit["section"] else "chapter.md"
    return Path(*parts, name)


# ---- writing -----------------------------------------------------------------


@dataclass
class OcrOptions:
    mode: str = "none"  # none | missing | all | low-confidence | strikeouts
    cache_dir: Path = Path("data/azmemory/ocr")
    dpi: int = 300
    lang: str = "eng"
    psm: int = 3
    workers: int | None = None
    tessdata_dir: Path | None = None  # another model, e.g. data/tessdata holding tessdata_best eng.traineddata
    conf_below: float = 93.0  # low-confidence mode: re-read cached pages under this mean word confidence
    strikeouts: str = "auto"  # drop struck-through words: auto (volumes from 1978 on), on, off
    check_rotation: bool = False  # missing mode: give cached pages the current rotation trial (ocr.py) too


STRIKEOUTS_FROM = 1978  # the first session laws printed in bill form (deletions struck through)


def wants_strikeouts(ocr: OcrOptions, vol: Volume) -> bool:
    return ocr.strikeouts == "on" or (ocr.strikeouts == "auto" and vol.year >= STRIKEOUTS_FROM)


def ingest_pdf(pdf: Path, vol: Volume, out: Path, do_sections: bool, ocr: OcrOptions | None = None) -> tuple[int, int]:
    import pymupdf

    ocr = ocr or OcrOptions()
    sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
    vol_dir = out / vol.rel_dir
    pages: list[str] = []
    with pymupdf.open(pdf) as doc:
        for page in doc:
            pages.append(cast(str, page.get_text("text")))
    page_meta: list[dict] = [{"ocr_source": "embedded text layer"} for _ in pages]
    marked: dict[int, str] = {}  # page -> the page with its struck words in place as ~~deleted~~

    if ocr.mode != "none":
        from azlex_tools.ocr import ocr as ocr_mod

        cache = ocr.cache_dir / vol.node_id
        strike = wants_strikeouts(ocr, vol)
        replace = False
        if ocr.mode == "low-confidence":
            # read cached pages again with the given model where the first pass was weak,
            # then use every cached page as usual
            weak = ocr_mod.low_confidence_pages(cache, len(pages), ocr.conf_below, ocr_mod.model_label(ocr.tessdata_dir))
            if weak:
                ocr_mod.ocr_pdf(
                    pdf,
                    cache,
                    weak,
                    dpi=ocr.dpi,
                    lang=ocr.lang,
                    psm=ocr.psm,
                    workers=ocr.workers,
                    tessdata_dir=ocr.tessdata_dir,
                    replace=True,
                    strikeouts=strike,
                    year=vol.year,
                )
            wanted = [i for i, t in enumerate(pages, start=1) if not t.strip() or ocr_mod.cached(cache, i)]
        elif ocr.mode == "strikeouts":
            # give cached pages that predate the strikeout pass that pass, each with the model that read it
            # (tessdata_best pages need --tessdata-dir; without it they are left alone)
            if strike:
                for model, todo in ocr_mod.pages_without_strikeouts(cache, len(pages), vol.year).items():
                    tessdata = ocr.tessdata_dir if model != "fast" else None
                    if model != "fast" and (tessdata is None or ocr_mod.model_label(tessdata) != model):
                        print(
                            f"{pdf.name}: {len(todo)} pages read by the {model} model keep their struck words: "
                            f"pass --tessdata-dir for that model",
                            file=sys.stderr,
                        )
                        continue
                    ocr_mod.ocr_pdf(
                        pdf,
                        cache,
                        todo,
                        dpi=ocr.dpi,
                        lang=ocr.lang,
                        psm=ocr.psm,
                        workers=ocr.workers,
                        tessdata_dir=tessdata,
                        replace=True,
                        strikeouts=True,
                        year=vol.year,
                    )
            wanted = [i for i, t in enumerate(pages, start=1) if not t.strip() or ocr_mod.cached(cache, i)]
        else:
            wanted = [i for i, t in enumerate(pages, start=1) if ocr.mode == "all" or not t.strip() or ocr_mod.cached(cache, i)]
            # with a model named explicitly, "all" also reads again the pages another model read, or that
            # lack the strikeout pass; without one, cached pages are kept so a plain --ocr all never
            # downgrades a tessdata_best page to the fast model
            replace = ocr.mode == "all" and ocr.tessdata_dir is not None
        # a re-split from the cache (missing) reads no cached page again unless asked to
        results = ocr_mod.ocr_pdf(
            pdf,
            cache,
            wanted,
            dpi=ocr.dpi,
            lang=ocr.lang,
            psm=ocr.psm,
            workers=ocr.workers,
            tessdata_dir=ocr.tessdata_dir,
            replace=replace,
            strikeouts=strike,
            year=vol.year,
            check_rotation=ocr.mode != "missing" or ocr.check_rotation,
        )
        for page_no, (text, meta) in results.items():
            pages[page_no - 1] = text
            page_meta[page_no - 1] = {"ocr_source": ocr_mod.describe(meta), "ocr_confidence": meta.get("confidence")}
            if meta.get("kept"):  # not read again this run (said on stderr, and here in the page's record)
                page_meta[page_no - 1]["ocr_kept"] = f"{meta['kept']}: {meta.get('failed')}"
            struck_any = meta.get("struck_words") or meta.get("recovered_words") or meta.get("added_words")
            m = ocr_mod.read_marked(cache, page_no) if struck_any else None
            if m and deletions.parse_marked(text, m) is not None:  # same reading as the text, or left out
                m, mended = deletions.mend_struck(m)
                marked[page_no] = m
                page_meta[page_no - 1].update(struck_words=meta.get("struck_words", 0), deletions="marked")
                if mended:
                    page_meta[page_no - 1]["struck_mended"] = mended
                for key in ("recovered_words", "reread_words", "vocab_reread_words"):
                    if meta.get(key):
                        page_meta[page_no - 1][key] = meta[key]
                if meta.get("added_words"):  # underline years: ++added++ words in the page and its units
                    page_meta[page_no - 1].update(added_words=meta["added_words"], additions="marked")

    common = {
        "node_id": vol.node_id,
        "volume_title": vol.title,
        "volume_kind": vol.kind,
        "year": vol.year,
        "source": "azmemory",
        "source_url": AZMEMORY + vol.node_id,
        "pdf_sha256": sha,
        "page_count": len(pages),
    }
    n_pages = 0
    for i, text in enumerate(pages, start=1):
        meta = page_meta[i - 1]
        fm = dict(common, page=i, **meta)
        if not text.strip():
            fm["needs_ocr"] = meta["ocr_source"] == "embedded text layer"
            body = "*(no text layer on this page)*\n" if fm["needs_ocr"] else "*(no text recognised on this page)*\n"
        else:
            fm["needs_ocr"] = False
            body = marked.get(i, text).strip() + "\n"
        if write_if_changed(vol_dir / "pages" / f"p{i:04d}.md", frontmatter.dump(fm) + "\n" + body):
            n_pages += 1

    n_sections = 0
    dropped: list[int] = []  # pages skipped as a second scan of the previous page
    run_dirs: dict[int, tuple[Path, str | None]] = {}  # run -> (sections root, session slug if not the volume's)
    units: list[dict] = []
    blocks: list[dict] = []  # back matter passed over by the split
    if do_sections:
        units = split_sections(pages, vol.kind, first_chapter_hint(vol), dropped, blocks)
        run_dirs = session_dirs_for_runs(vol, pages, units, out)
        bodies = [textclean.reflow("\n".join(unit["lines"])) for unit in units]
        shown: list[str | None] = [None] * len(units)
        if marked:  # the struck wording, carried into the units split from the clean text
            skip = set(dropped) | {
                i
                for i, t in enumerate(pages, start=1)
                if vol.kind == "session-laws" and _INDEX_PAGE.search("\n".join(t.split("\n")[:8]))
            }
            skip |= {p for b in blocks for p in b["pages"] if not any(p in u["pages"] for u in units)}
            shown = deletions.marked_bodies(pages, marked, units, bodies, skip)
        taken: dict[Path, set[Path]] = {}
        for ui, unit in enumerate(units):
            root = run_dirs[unit.get("run", 1)][0]
            rel = unit_path(unit)
            seen = taken.setdefault(root, set())
            if rel in seen:  # OCR noise or restarted numbering: keep both, disambiguate by page
                rel = rel.with_name(f"{rel.stem}-p{unit['pages'][0]:04d}{rel.suffix}")
                n = 2
                while rel in seen:
                    rel = rel.with_name(f"{rel.stem}-{n}{rel.suffix}")
                    n += 1
            seen.add(rel)
            fm = dict(
                common,
                chapter=unit["chapter"],
                subchapter=unit.get("subchapter"),
                article=unit["article"],
                section=unit["section"],
                pages=unit["pages"],
                heuristic=True,
            )
            if unit.get("chapter_raw"):
                fm["chapter_raw"] = unit["chapter_raw"]  # heading as OCR printed it, before sequence repair
            if unit.get("section_raw"):
                fm["section_raw"] = unit["section_raw"]  # section number as printed; the heading line carries the repair
            if unit.get("chapter_inferred"):
                fm["chapter_inferred"] = True  # no heading in print; numbered from the sequence
            if unit.get("article_inferred"):
                fm["article_inferred"] = True
            if unit.get("section_inferred"):
                fm["section_inferred"] = True  # the act prints no section labels; numbered in order
            if unit.get("run"):
                fm["numbering_run"] = unit["run"]  # a later session bound into the same printed volume
            if unit.get("vetoed"):
                fm["vetoed"] = True  # printed among the bills vetoed: not law unless passed over the veto
            body = (shown[ui] or bodies[ui]) + "\n"
            if vol.kind == "session-laws" and vol.year >= ocrfix.FROM_YEAR:
                body, fixed = ocrfix.correct(body)  # learned word corrections; the page files keep the reading
                if fixed:
                    fm["ocr_fixed"] = fixed
            if write_if_changed(root / "sections" / rel, frontmatter.dump(fm) + "\n" + body):
                n_sections += 1
        for run, (root, slug) in sorted(run_dirs.items()):
            if root == vol_dir:
                continue
            pages_dir = Path(os.path.relpath(vol_dir / "pages", root))
            fm = dict(common, session_slug=slug, numbering_run=run, pages_dir=str(pages_dir))
            named = slug is not None and not slug.endswith(f"-run-{run}")
            note = f"\n# {vol.title}\n\nNumbering run {run} of the printed volume; its page files are under `{pages_dir}`. " + (
                "The session was read from the title lines before its first chapter.\n"
                if named
                else "The pages name no session; the slug marks the numbering run only.\n"
            )
            write_if_changed(root / "README.md", frontmatter.dump(fm) + note)

    sources = sorted({m["ocr_source"] for m in page_meta})
    routed = {str(r): s for r, (_, s) in run_dirs.items() if s}
    readme = frontmatter.dump(
        dict(
            common,
            ocr_sources=sources,
            **({"ocr_kept_pages": kept} if (kept := [i for i, m in enumerate(page_meta, 1) if m.get("ocr_kept")]) else {}),
            **({"duplicate_pages": dropped} if dropped else {}),
            **({"session_runs": routed} if routed else {}),
            **({"back_matter": [f"{b['kind']} {b['pages'][0]}-{b['pages'][-1]}" for b in blocks]} if blocks else {}),
        )
    ) + (
        f"\n# {vol.title}\n\n{len(pages)} pages. Page files under `pages/`"
        + split_note(do_sections, units, run_dirs, vol_dir)
        + ". Text source: "
        + "; ".join(sources)
        + "."
        + (
            f" Pages {', '.join(map(str, dropped))} are second scans of the page before them and were left out of the split.\n"
            if dropped
            else "\n"
        )
    )
    write_if_changed(vol_dir / "README.md", readme)
    return n_pages, n_sections


def split_note(do_sections: bool, units: list[dict], run_dirs: dict[int, tuple[Path, str | None]], vol_dir: Path) -> str:
    """The README clause that says where (and whether) the split units are."""
    if not do_sections:
        return ""
    if not units:
        return ". No acts or resolutions were found in these pages (title page, proclamation and other front matter only), so there is no `sections/` tree"
    here = sum(1 for u in units if run_dirs.get(u.get("run", 1), (vol_dir,))[0] == vol_dir)
    elsewhere = sorted(
        {str(root) for run, (root, _) in run_dirs.items() if root != vol_dir and any(u.get("run", 1) == run for u in units)}
    )
    parts = []
    if here:
        parts.append(", heuristic section split under `sections/`")
    if elsewhere:
        parts.append(
            (", " if not here else "; ")
            + "further numbering runs are split under "
            + ", ".join(f"`{os.path.relpath(r, vol_dir)}/sections/`" for r in elsewhere)
        )
    return "".join(parts)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf_dir", type=Path)
    ap.add_argument("--manifest", type=Path, default=Path("data/azmemory/manifest.json"))
    ap.add_argument("--out", type=Path, default=Path("ars"))
    ap.add_argument("--no-sections", action="store_true")
    ap.add_argument("--classify-only", action="store_true", help="print how manifest titles would be classified and exit")
    ap.add_argument("--only", help="comma-separated node ids to process (default: every PDF)")
    ap.add_argument(
        "--ocr",
        choices=["none", "missing", "all", "low-confidence", "strikeouts"],
        default="none",
        help="run local Tesseract on no-text pages (missing) or every page (all); "
        "either mode also reuses any page already in the OCR cache; low-confidence and "
        "strikeouts read again the cached pages that a better model, or the strikeout pass, "
        "has not seen",
    )
    ap.add_argument("--ocr-cache", type=Path, default=Path("data/azmemory/ocr"))
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--lang", default="eng")
    ap.add_argument("--psm", type=int, default=3, help="Tesseract page segmentation mode")
    ap.add_argument("--workers", type=int, help="OCR worker processes (default: cpu count - 2)")
    ap.add_argument(
        "--tessdata-dir", type=Path, help="directory holding another model (e.g. tessdata_best eng.traineddata + configs/)"
    )
    ap.add_argument(
        "--conf-below",
        type=float,
        default=93.0,
        help="low-confidence mode: re-read cached pages whose mean word confidence is under this",
    )
    ap.add_argument(
        "--strikeouts",
        choices=["auto", "on", "off"],
        default="auto",
        help="leave struck-through (deleted) words out of OCR'd pages: auto applies it to "
        f"volumes from {STRIKEOUTS_FROM} on, when the session laws went to bill form",
    )
    ap.add_argument(
        "--check-rotation",
        action="store_true",
        help="with --ocr missing, also give cached pages the current rotation trial (reads them "
        "again turned; the other OCR modes always do)",
    )
    ap.add_argument(
        "--reverse",
        action="store_true",
        help="process volumes in descending node-id order (a second machine working towards the first)",
    )
    args = ap.parse_args(argv)
    ocr = OcrOptions(
        args.ocr,
        args.ocr_cache,
        args.dpi,
        args.lang,
        args.psm,
        args.workers,
        args.tessdata_dir,
        args.conf_below,
        args.strikeouts,
        args.check_rotation,
    )

    titles = load_manifest(args.manifest)
    volumes = classify_all(titles)
    if args.classify_only:
        for node_id, v in volumes.items():
            print(f"{node_id}\t{v.kind}\t{v.rel_dir}\t{v.title}")
        return 0

    pdfs = sorted(args.pdf_dir.glob("*.pdf"), reverse=args.reverse)
    if args.only:
        keep = set(args.only.split(","))
        pdfs = [p for p in pdfs if p.stem in keep]
    if not pdfs:
        print(f"no PDFs in {args.pdf_dir}", file=sys.stderr)
        return 1
    for pdf in pdfs:
        node_id = pdf.stem
        title = titles.get(node_id)
        if not title:
            print(f"skip {pdf.name}: not in manifest", file=sys.stderr)
            continue
        vol = volumes[node_id]
        try:
            n_pages, n_sections = ingest_pdf(pdf, vol, args.out, not args.no_sections, ocr)
        except KeyboardInterrupt:
            print(
                f"interrupted while processing {pdf.name}; the OCR cache is complete for every "
                f"finished page and the same command resumes from it",
                file=sys.stderr,
            )
            return 130
        print(f"{pdf.name}: {vol.kind} -> {vol.rel_dir} ({n_pages} pages written, {n_sections} sections written)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
