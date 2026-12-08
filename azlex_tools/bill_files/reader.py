"""A reader for Arizona Memory's "Legislative Bill Files" (collection 73, 1969-1996), built on the 1969 batch.

Each item is one measure's file as a chamber kept it, filmed page by page. In 1969 (the Senate's files: every Senate
measure and the House measures sent to the Senate) a file holds, in the order filed:

* the printed **introduced** bill, its first page a **jacket**: the printed status form ("STATE OF ARIZONA / 29th
  LEGISLATURE / 1st REGULAR SESSION / HOUSE / H. B. 1 / INTRODUCED / JAN. 14, 1969", "Referred to | Date | Reported
  Out", "Committee of Whole", "3rd Reading -- Aye No Absent", "Senate Action", "Sent to Governor  Action"), then
  "Introduced by ...", the title and the first lines of the bill. The 1969 forms were left blank; the facts a jacket
  prints are the chamber, number, introduced date, sponsors and title;
* **amendments**: the House's ("A D O P T E D / HOUSE OF REPRESENTATIVES / HOUSE AMENDMENTS TO H.B. 8 / (Reference to
  printed bill)"), the Senate's ("Twenty-ninth Legislature / First Regular Session / JUDICIARY / SENATE AMENDMENT TO
  S.B. 2 / (Reference is to printed bill)", "A-D-O-P-T-E-D" where adopted), a conference committee's ("Free Joint
  Conference Committee Amendment to S.B. 3"), and the Senate's floor amendment sheets (handwritten);
* **typed reprints** of the bill ("State of Arizona / House of Representatives / Twenty-ninth Legislature / First
  Regular Session / HOUSE BILL 19 / AN ACT"), line-numbered. No version is printed on them; a hand note in the top
  margin ("Hse eng", "Sen eng", "Conference") and, on a House bill received by the Senate, a "REFERRED TO COMMITTEES
  ON" stamp are left for a vision-model reading;
* **conference committee reports** ("Mr. President: / Mr. Speaker: / Your Simple Joint Conference Committee on House
  Bill 17 ...").

Later years add staff summaries, fact sheets and veto messages; their kinds are recognised by heading, and a page no
rule knows is ``other`` (or ``unreadable`` where the text layer is mostly noise).

Each page is classified, consecutive pages are grouped into documents (a heading starts one, a page without one
continues the last), and the jacket's facts are read, each marked ``clean`` (it passed a stated test) or ``uncertain``.
What only a vision model can read (handwriting, stamps, a jacket form with ink on it) is listed per bill, not guessed.

The text is the fresh 300 dpi Tesseract reading where ``--ocr-dir`` has the page (``<dir>/<node>/pNNNN.txt`` or
``<dir>/ocr/<node>/pNNNN.txt``), else the PDF's own (old, noisy) text layer; each page records which.

    uv run python -m azlex_tools.bill_files.reader --pdf-dir data/research/bill_files_pdf/1969 \\
        --manifest data/research/bill_files_pdf/1969/manifest_node73_1969.tsv --out data/research/bill_files \\
        [--ocr-dir data/research/bill_files_ocr]

Writes ``<out>/<year>/<session_slug>/<BILL>/bill.md`` (front matter: the bill, node, documents, jacket facts, vision
queue) and one ``NN-<kind>.md`` per document with its text.
"""

from __future__ import annotations

import argparse
import csv
import dataclasses
import datetime as dt
import difflib
import json
import re
import sys
from collections import Counter
from pathlib import Path

import pymupdf

from azlex_mcp.store import normalize_bill
from azlex_tools import sessions_data
from azlex_tools.bill_files import house_record

# --- page text -------------------------------------------------------------------------------------------------------


def ocr_root(ocr_dir: Path | None) -> Path | None:
    """The directory holding ``<node>/pNNNN.txt``: ``ocr_dir`` itself or its ``ocr/``."""
    if ocr_dir is None:
        return None
    return ocr_dir / "ocr" if (ocr_dir / "ocr").is_dir() else ocr_dir


def page_texts(pdf: Path, node: str, ocr_dir: Path | None) -> list[tuple[str, str]]:
    """(text, source) per page: the fresh reading ("ocr") where present, else the PDF's text layer ("pdf")."""
    root = ocr_root(ocr_dir)
    out = []
    with pymupdf.open(pdf) as doc:
        for i in range(doc.page_count):
            page = doc[i]
            fresh = root / node / f"p{i + 1:04d}.txt" if root else None
            if fresh is not None and fresh.exists():
                out.append((fresh.read_text(encoding="utf-8", errors="replace"), "ocr"))
            else:
                out.append((str(page.get_text()), "pdf"))
    return out


def page_readings(pdf: Path, node: str, ocr_dir: Path | None) -> list[tuple[str, str | None]]:
    """(the PDF's text layer, the fresh reading or None) per page."""
    root = ocr_root(ocr_dir)
    out: list[tuple[str, str | None]] = []
    with pymupdf.open(pdf) as doc:
        for i in range(doc.page_count):
            fresh = root / node / f"p{i + 1:04d}.txt" if root else None
            ocr = fresh.read_text(encoding="utf-8", errors="replace") if fresh is not None and fresh.exists() else None
            out.append((str(doc[i].get_text()), ocr))
    return out


def lines_of(text: str) -> list[str]:
    """The page's non-empty lines, whitespace collapsed, and the rules and margin marks Tesseract reads at a line's
    ends ("| Be it enacted", "/ AN ACT", "... ELEC TIONS ij - Hy |") taken off."""
    out = []
    for raw in text.splitlines():
        x = re.sub(r"\s+", " ", raw).strip()
        x = re.sub(r"^(?:[|/\\‘’'—_~]\s?)+(?=\S)", "", x)
        x = re.sub(r"(?:\s+\S{1,3}){0,3}\s+\|$", "", x)
        if x:
            out.append(x)
    return out


def quality(text: str) -> float:
    """The share of the page's tokens that look like words (``_wordlike``): about 0.6-0.9 on a page the OCR read, under
    0.3 on one it turned to noise ("l •1 Ml&MWiM. ta -ttiat N le~")."""
    toks = text.split()
    if not toks:
        return 0.0
    return sum(1 for t in toks if _wordlike(t)) / len(toks)


def _wordlike(tok: str) -> bool:
    """A word in lower or mixed case ("enacted", "Arizona"), or in capitals, the bills' new matter ("SUBSECTION"):
    with a vowel and a consonant, and no letter three times running ("IIIAI", "llll")."""
    m = re.fullmatch(r"[\"'(]?([A-Za-z][a-z]{2,}|[A-Z]{3,})[.,;:)\"']{0,2}", tok)
    if not m:
        return False
    w = m.group(1).lower()
    return bool(re.search("[aeiouy]", w) and re.search("[^aeiouy]", w)) and not re.search(r"(.)\1\1", w)


# --- classification --------------------------------------------------------------------------------------------------

# the jacket's printed form; three or more of these on a page make it a jacket
JACKET_ANCHORS = {
    "state": re.compile(r"S\s?T\s?A\s?T\S{0,2}\s+\S{1,2}\s+A\S"),  # STATE OF ARIZONA, STAT( OF, ST A TE OF All I LONA
    "legislature": re.compile(r"G\s?I\s?S\s?L|LEGIS|GISLA"),  # 29th LEGISLATURE, LE GISLATURE, LtGISLATUFH, U:GISLATURE
    "session": re.compile(r"^(?:1st|ht|lrt|1tt|Ist|lst|1s1)\s|\bREGULAR\s+SESSION\b|\bSPECIAL\s+SESSION\b"),
    "referred": re.compile(
        r"(?:rr|r\S?cd|tcd|ntd|r\W\Wd|rNI|f\S{0,2}r\S{0,2}d)\S{0,4}\s*\S{0,2}\s+(?:to|lo|tu|t|10|lO|111)\S?$|Referred"
    ),
    "reported": re.compile(r"^\S{0,12}\s?\S{0,4}\s?Ou[tl]$|Reported\s+Out"),
    "whole": re.compile(r"\bComm\S*\s+o[fr]\s+Wh", re.I),
    "introduced": re.compile(r"\bIN\S{0,3}DUC|\bIN\S{1,4}[D0O]UC"),  # INTRODUCED, INTIODUCID, INnoDUCID, INTRO0UClD
    "governor": re.compile(r"\bSent\s+to\s+G|Gov\S*nor\b.{0,20}Act", re.I),
    "rules": re.compile(r"^[RH]u[lh1]\S{0,3}$|^Rules$"),
    "chamber": re.compile(r"^(?:H\s?O\s?U\s?S\s?E|S\s?E\s?N\s?A\s?T\s?E|SI\s?NATE)$"),
}
# the House's record of a bill (1971 on, the House's collection): "House Bill 301 / Introduced by ... / First Reading
# 2-16-71 / Second Reading 2-17-71 / Referred to Committees on | Date reported | Recommendations / Rules Report /
# Committee of Whole House / Enrolling & Engrossing Report / Third Reading _ Ayes _ Nays _ Not voting / Senate Action /
# Governor's Action / Chapter No.", its entries written by hand; three or more of these make a page that record
HOUSE_RECORD_ANCHORS = {
    "first_reading": re.compile(r"(?i)^F\S{1,5}\s*Rea\S*"),
    "second_reading": re.compile(r"(?i)^Second\s*Rea\S*"),
    "third_reading": re.compile(r"(?i)^Th\S{2,3}\s*Rea\S*"),
    "date_reported": re.compile(r"(?i)\bDate\s+reported\b"),
    "recommendations": re.compile(r"(?i)^Recommend\S*"),
    "chapter_no": re.compile(r"(?i)Chapter\s*No\b"),
    "committees_on": re.compile(r"(?i)\bto\s+Committees\s+on\b"),
    "engrossing": re.compile(r"(?i)Enrolling\s*&?\s*Engross"),
    "governors_action": re.compile(r"(?i)Governor.s\s+Action"),
    "bill_box": re.compile(r"^H\S{2,4}\s+Bill(?:\s+\d{1,4})?$"),
}
# its typed readings: "FlratRea~ 2-16-71", "Second Rea~ 2-17-71"
RECORD_READING = re.compile(r"(?i)^(F\S{1,5}|Second)\s*Rea\S*\s+(\d{1,2})-(\d{1,2})-(\d{2})\b")
# a running head of a printed bill's later page: "H. B. 10", "H.8,7", "S. B. 1", "H. C. M. 3", "s. 8. 98"
PRINTED_HEAD = re.compile(r"^[HhSs]\s*[.,]\s*(?:[B8]|[CJ]\s*\.?\s*[RM]|[RM])\s*[.,]?\s*\d{1,4}\b\S{0,2}$")
# a typed reprint's running head: "H 10", "SB 3", "HB 126", "H1' 19", "II 43", "S 105", "SR 3"
TYPED_HEAD = re.compile(r"^(?:[HS][B8R]?|H1'|II|Ill|[~,]B|1:e:1)\s*\d{1,4}\S?$")
# a typed reprint's head: two or more of these within its first lines
TYPED_ANCHORS = {
    "state": re.compile(r"^St\S{1,3}\s+\S{1,2}\s+Ar\S*", re.I),
    "house": re.compile(r"^Hou\S{0,3}\s+\S{1,3}\s+Rep\S*|^Senate$|^[lS][eB]nate$", re.I),
    # "Twenty-ninth Legislature", "Tventy•ninth Legi1lature", "Thirtieth Legislature" (1971-72), "Fortieth ..."
    "legislature": re.compile(
        r"^(?:T\S{1,4}nt\S{0,3}|1\S{2,4}nt\S{0,2})[-\s•]*n\S{0,2}nth\b"  # the 1969 OCR's "...ninth" forms
        r"|^[A-Za-z1•]{4,10}(?:[-\s•]+[A-Za-z1•]{3,8})?\s+L\S{0,2}[gcsi1]\S{2,}$",
        re.I,
    ),
    # "First Regular Session", "Fir1t Regular Se11ion", "Second Special Session"
    "session": re.compile(
        r"^(?:F\S{1,3}[rs]\S{0,2}t|Sec\S{2,3}|Th\S{1,2}rd|Fo\S{1,2}rth|Fi\S{1,2}th|Six\S{1,2}|Sev\S{2,4}|Eig\S{2,3}|Ni\S{2,3})"
        r"\s+(?:R\S{1,6}|Sp\S{2,6})\s+S\S*",
        re.I,
    ),
    "bill": re.compile(r"\b(?:B\S{0,2}L\S?L|BILL|RESOLUTION|MEMORIAL)\s+[0-9lIO]{1,4}\b", re.I),
    "act": re.compile(
        r"^A[NnLl1i]{1,2}\s+AC\S?$|^AN ACT$|^A\s+(?:CONCURRENT|JOINT)\s+(?:RESOLUTION|MEMORIAL)|^A\s+(?:RESOLUTION|MEMORIAL)$"
    ),
}
# an amendment's heading line: "SENATE AMENDMENT TO H.B. 1", "HOUSE AMENDMENTS TOH. B. 5", "HOOSE AM!Ntl(ENTS TOH. B. 10"
# the measure an amendment heading names: "TO H.B. 1", "TOH. 8. 173", "TO II. 8. 1", "TO S.C.R. 2", "to S.B. 3"
AMEND_TARGET = re.compile(r"\b(?:T[O0Cv]|to)\s*(H|S|II|1I|I1)\s*[.,]?\s*([B8R]|[CJ]\s*[.,]?\s*[RM]|M)\s*[.,]?\s*(\d{1,4})\b")
# an amendment heading: "SENATE AMENDMENT TO H.B. 1", "HOUSE AMENDMENTS TOH. B. 5", "SENATE i\\Mi::NOMENT TO H.B. 125",
# "Senate Amendment to H.B. 1 (continued)", "Free Joint Conference Committee amend1111>nt to S.B. 3"
AMEND_HEAD = re.compile(
    r"(?:MENT|MNT|NT|ENT)S?\S{0,2}\s*T[O0C]\s*\S{0,3}\s*[.,]?\s*[A-Z8]|\b[Aa]m\S{2,9}n\S?t\S{0,2}\s+to\s+[HS]\W"
)
REFERENCE = re.compile(r"^[({]\s*R\S{0,4}c?\S*nc\S*\s+(?:\S{1,2}\s+)?(?:t|lo|to)\S?\s+(.*?)\)?$|^\(Reference", re.I)
CONTINUED = re.compile(r"[({]\s*\S?ont\S*|\bcontinu\w*\)", re.I)
# an amendment's later page: "Senate Amendment to H.B. 1 (continued)", "Senate amt. .. Jment to S1B1 98 (continueuJ",
# "Senate mendment to S,B, 98 (cont. Jed)", "Scn,•tc Ar:cndr c11t. to S,B , 120 (cc, .' t.)"
CONT_HEAD = re.compile(r"(?i)(?:amend|am\S{0,6}ment|mendment|\bamr|\bam\S{0,3}\b|ndr).{0,30}?[({]\s*\S?[co]\S*")
ADOPTED = re.compile(r"^A[\s.-]*[DO0][\s.-]*[O0D][\s.-]*[PpRr]")  # ADOPTED, A D O P T E D, A-D-0-P-T-E-D, A O O P T E D
CONF_WORD = re.compile(r"(?i)\bco\S{0,3}f\S{0,4}re?\b|\bconf\S*\s+co")  # CONFERENCE, "CO~ffr.RE CF. CQ,IMlITEE"
CONFERENCE_ADDRESS = re.compile(r"^[MH]r\.?\s*\S{0,2}(?:res\S*|resi\S*|Spe\S*)\s*:?$", re.I)
CONFERENCE = re.compile(r"\b(Simple|Free|Fr\S{1,2})\s+(?:Joint\s+)?Conf\S*", re.I)
FLOOR_SHEET = re.compile(r"FLOOR\s+AMENDMENT\s+\S?HEET|\bI\s+move\s+\S{2,4}\s+follow", re.I)
SUMMARY = re.compile(r"\bFACT\s+SHEET\b|\b(?:BILL|STAFF)\s+SUMMARY\b|^SUMMARY\b|\bSUMMARY\s+OF\b", re.I)
VETO = re.compile(r"\bveto(?:ed|ing)?\b.*\b(?:H\.?\s?B|S\.?\s?B|House Bill|Senate Bill)|\bI\s+am\s+(?:returning|vetoing)\b", re.I)
GOVERNOR_LETTER = re.compile(r"\bOFFICE\s+OF\s+THE\s+GOVERNOR\b|\bEXECUTIVE\s+OFFICE\b", re.I)


def heads(lines: list[str], n: int = 14) -> list[str]:
    """A page's first ``n`` lines with words in them: the left column of line numbers and the film's corner marks
    ("1", "2", "L", "r", "--") left out, which the OCR often reads before the heading."""
    return [x for x in lines if len(re.sub(r"[^A-Za-z]", "", x)) >= 3][:n]


def line_numbered(lines: list[str]) -> bool:
    """A page of bill text: a left column of line numbers ("1 the etat• superintendent", "12 diatrictl", or the
    printed bill's "I.", "3.", "4." each on its own line), six or more."""
    n = sum(1 for x in lines if re.match(r"^[0-9Il]{1,2}[.,]?(?:\s|$)", x))
    return n >= 6


def jacket_score(lines: list[str]) -> set[str]:
    head = lines[:45]
    return {k for k, rx in JACKET_ANCHORS.items() if any(rx.search(x) for x in head)}


def house_record_score(lines: list[str]) -> set[str]:
    head = lines[:60]
    return {k for k, rx in HOUSE_RECORD_ANCHORS.items() if any(rx.search(x) for x in head)}


def typed_score(lines: list[str]) -> set[str]:
    head = lines[:16]
    return {k for k, rx in TYPED_ANCHORS.items() if any(rx.search(x) for x in head)}


@dataclasses.dataclass
class Page:
    number: int  # 1-based, the PDF's page
    text: str
    source: str  # "ocr" | "pdf"
    kind: str = (
        "other"  # jacket | bill_text | amendment | floor_amendment | conference_report | summary | veto | other | unreadable
    )
    start: bool = False  # this page opens a document
    attrs: dict = dataclasses.field(default_factory=dict)
    alt_text: str | None = None  # the other reading, where there are two
    alt_source: str | None = None


# how much a kind says: a heading of its own beats a page that only continues one; among those, the rarer kind
KIND_RANK = {
    "jacket": 6,
    "conference_report": 5,
    "floor_amendment": 5,
    "veto": 5,
    "summary": 5,
    "amendment": 4,
    "bill_text": 3,
    "other": 1,
    "unreadable": 0,
}


def choose(number: int, pdf_text: str, ocr_text: str | None) -> Page:
    """One page from its two readings: the PDF's old text layer and the fresh 300 dpi Tesseract reading.

    The fresh reading's words are better, but it loses what the old layer keeps: the bill's left column of line
    numbers and its running head ("H 43"), read as noise ("OW 00 NN Ou LN"), and on some pages nearly all the text
    (308473 p. 3 empty, 308482 p. 2 eleven characters). So each reading is classified and

    * the kind is the one that says more (``KIND_RANK``; a page that opens a document over one that continues; the fresh
      reading on a tie), its heading's facts with it;
    * the text kept is the fresh reading's unless its share of word-like tokens is lower by more than 0.05, or it is
      thin (under 200 characters, or under 30 % of the old layer's, where that has 600 or more);
    * a page is unreadable only where both readings are.

    The other reading is kept on the page (``alt_text``) for the jacket, whose facts are read from both."""
    old = classify(number, pdf_text, "pdf")
    if ocr_text is None:
        return old
    new = classify(number, ocr_text, "ocr")
    n_old, n_new = len(pdf_text.strip()), len(ocr_text.strip())
    thin = n_new < 200 and n_old >= 600 or (n_old >= 600 and n_new < 0.3 * n_old)
    if thin:
        old.attrs = {**old.attrs, "fresh_thin": True}
        old.alt_text, old.alt_source = ocr_text, "ocr"
        return old

    def rank(p: Page) -> tuple[bool, int]:
        return (p.start, KIND_RANK.get(p.kind, 1))

    by = new if rank(new) >= rank(old) else old
    if by.kind == "unreadable" and new.kind == "unreadable" and old.kind != "unreadable":
        by = old
    keep_new = quality(ocr_text) >= quality(pdf_text) - 0.05
    text, source, alt, alt_source = (ocr_text, "ocr", pdf_text, "pdf") if keep_new else (pdf_text, "pdf", ocr_text, "ocr")
    kind = by.kind
    if kind == "unreadable" and quality(text) >= 0.3:
        kind = "other"
    page = Page(number, text, source, kind, by.start, {**by.attrs, "kind_from": by.source}, alt, alt_source)
    return page


def classify(number: int, text: str, source: str) -> Page:
    """One page's kind, whether it opens a document, and what its heading says."""
    lines = lines_of(text)
    p = Page(number, text, source)
    top = heads(lines)
    record = house_record_score(lines)
    if len(record) >= 4 or len(record) >= 3 and len(jacket_score(lines)) < 3:  # the House's form names its fields too
        p.kind, p.start = "jacket", True
        p.attrs = {"form": "house record"}
        return p
    if len(jacket_score(lines)) >= 3:
        p.kind, p.start = "jacket", True
        p.attrs = {"form": "printed"}
        return p
    if len(record) >= 3:
        p.kind, p.start = "jacket", True
        p.attrs = {"form": "house record"}
        return p
    if any(FLOOR_SHEET.search(x) for x in lines[:20]):
        p.kind, p.start = "floor_amendment", True
        p.attrs = {"chamber": "senate" if any(re.search(r"SENATE", x) for x in lines[:6]) else None}
        return p
    if sum(1 for x in top if CONFERENCE_ADDRESS.match(x)) >= 1 and any(CONFERENCE.search(x) for x in lines[:20]):
        p.kind, p.start = "conference_report", True
        p.attrs = conference_attrs(lines)
        return p
    if any(CONT_HEAD.search(x) for x in top[:4]):
        p.kind = "amendment"
        p.attrs = {**amendment_attrs(lines), "continued": True}
        return p
    amend_at = amend_heading(top)
    ref_at = next((i for i, x in enumerate(top) if REFERENCE.match(x)), None)
    if amend_at is not None and any(CONTINUED.search(x) for x in top[: amend_at + 2]):
        p.kind = "amendment"
        p.attrs = {**amendment_attrs(lines), "continued": True}
        return p
    if amend_at is not None or (ref_at is not None and ref_at < 10):
        p.kind, p.start = "amendment", True
        p.attrs = amendment_attrs(lines)
        return p
    typed = typed_score(lines)
    intro_by = any(INTRODUCED_BY.match(x) and not JACKET_ANCHORS["introduced"].search(x) for x in lines[:16])
    if len(typed) >= 3 or ({"bill", "act"} <= typed) or (intro_by and len(typed) >= 2):
        if intro_by:  # a typed introduced bill: its head is its jacket
            p.kind, p.start = "jacket", True
            p.attrs = {"form": "typed"}
            return p
        p.kind, p.start = "bill_text", True
        p.attrs = {"form": "typed", "version": None, "version_note": "not printed (typed reprint)"}
        return p
    if any(GOVERNOR_LETTER.search(x) for x in top) or any(VETO.search(x) for x in lines[:30]):
        p.kind, p.start = "veto", True
        return p
    if any(SUMMARY.search(x) for x in top[:6]):
        p.kind, p.start = "summary", True
        return p
    if any(PRINTED_HEAD.match(x) for x in lines[:4]):
        p.kind = "bill_text"
        p.attrs = {"form": "printed", "basis": "running head"}
        return p
    if any(TYPED_HEAD.match(x) for x in lines[:4]):
        p.kind = "bill_text"
        p.attrs = {"form": "typed", "basis": "running head"}
        return p
    if line_numbered(lines):  # a typed bill's page, or a Senate amendment's (its form is line-numbered too)
        p.kind = "bill_text"
        p.attrs = {"form": "typed", "basis": "line numbers"}
        return p
    if quality(text) < 0.3:
        p.kind = "unreadable"
    return p


# --- headings --------------------------------------------------------------------------------------------------------


def _conf_kind(word: str) -> str:
    """ "Simple", "FREE", "Frc~" -> "Simple" / "Free"."""
    return "Free" if word[:2].lower() == "fr" else "Simple"


def _ratio(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, re.sub(r"[^A-Za-z]", "", a).upper(), b).ratio()


def _chamber_word(word: str) -> str | None:
    """ "SENATE", "Si:NATE", "3c:NATi", "SBNATB" -> "senate"; "HOUSE", "HOOSE" -> "house"."""
    w = re.sub(r"[^A-Za-z]", "", word).upper()
    if not w:
        return None
    s = difflib.SequenceMatcher(None, w, "SENATE").ratio()
    h = difflib.SequenceMatcher(None, w, "HOUSE").ratio()
    if max(s, h) < 0.5:
        return None
    return "senate" if s > h else "house"


def amendment_attrs(lines: list[str]) -> dict:
    """An amendment's heading as printed: chamber, whose (a committee, the floor, a conference committee), the version
    it refers to, whether marked adopted, a corrected copy, and the typed date at its foot ("2/20/69")."""
    top = heads(lines)
    head_i = amend_heading(top)
    head = top[head_i] if head_i is not None else ""
    out: dict = {"heading": head or None}
    conf = next((m for x in top if (m := CONFERENCE.search(x))), None)
    if conf or CONF_WORD.search(head):
        out["chamber"] = "conference"
        out["whose"] = f"{_conf_kind(conf.group(1))} Joint Conference Committee" if conf else "Conference Committee"
    else:
        first = re.split(r"\s+", head.strip())[0] if head else ""
        chamber = _chamber_word(first)
        basis = "heading"
        if chamber is None and any(re.search(r"HOUSE\s+OF\s+REP|H\S?OSE\s+OF", x, re.I) for x in top[:6]):
            chamber, basis = "house", "layout"  # the House's form: "A D O P T E D / HOUSE OF REPRESENTATIVES"
        elif chamber is None and any(
            TYPED_ANCHORS["legislature"].search(x)
            or TYPED_ANCHORS["session"].search(x)
            or re.search(r"(?i)^[t1li]\S{2,5}[-\s]*n\S{0,2}n\s?t\s?h|twenty|thirt|fort", x)
            for x in top[:6]
        ):
            chamber, basis = "senate", "layout"  # the Senate's form: "Twenty-ninth Legislature / First Regular Session"
        out["chamber"] = chamber
        if chamber:
            out["chamber_basis"] = basis
        # a Senate amendment's sponsor line: between the session line and the heading ("JUDICIARY",
        # "COMMERCE & INDUSTRY", "SENATE FLOOR AMENDMENT")
        sess_i = next((i for i, x in enumerate(top) if re.search(r"Re\S{0,3}ul\S{0,3}r\s+\S?e\S{0,3}s\S*on", x, re.I)), None)
        whose = None
        if sess_i is not None and head_i is not None and head_i > sess_i + 1:
            between = [
                x
                for x in top[sess_i + 1 : head_i]
                if not ADOPTED.match(x)
                and not re.search(r"CORRECTED|REVISED|^\S{0,3}$|^[-.\s]+$", x, re.I)
                and len(re.sub(r"[^A-Za-z]", "", x)) >= 4
            ]
            whose = " ".join(between) or None
        out["whose"] = whose
    ref = next((m for x in top if (m := REFERENCE.match(x))), None)
    out["reference"] = (ref.group(1) or "").strip(" )") if ref and ref.group(1) else (ref.group(0) if ref else None)
    out["adopted"] = any(ADOPTED.match(x) for x in top[:6])
    out["corrected_copy"] = any(re.search(r"CORRECTED\s+COPY", x, re.I) for x in top)
    out["revised_report"] = any(re.search(r"Revised\s+Report", x, re.I) for x in top)
    if m := AMEND_TARGET.search(head):
        out["target_printed"] = m.group(0)
        out["target"] = measure(m.group(1), m.group(2), m.group(3))
    return out


def measure(chamber: str, kind: str, number: str) -> str:
    """The index's form of an OCR'd measure: ("H", "8", "1") -> "HB1", ("II", "B", "1") -> "HB1", ("S", "C.R", "2") ->
    "SCR2"."""
    c = "H" if chamber.upper() in ("H", "II", "1I", "I1") else "S"
    k = re.sub(r"[^A-Z8]", "", kind.upper()).replace("8", "B")
    return f"{c}{k}{int(number)}"


def amend_heading(top: list[str]) -> int | None:
    """The index of an amendment's heading among a page's first lines: a line naming the measure amended
    ("... TO H.B. 1") with an amendment word, or any line naming one just above an "(Reference ..." line."""
    for i, x in enumerate(top):
        if AMEND_HEAD.search(x) and (AMEND_TARGET.search(x) or re.search(r"AMEND|Amend|amend", x)):
            return i
        if AMEND_TARGET.search(x) and i + 1 < len(top) and REFERENCE.match(top[i + 1]):
            return i
    return None


MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
LONG_DATE = re.compile(
    r"\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2})\s*[.,]?\s*(19\d\d)\b",
    re.I,
)
SLASH_DATE = re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})/(\d{2})(?![\d/])")


def conference_attrs(lines: list[str]) -> dict:
    """A conference committee report's heading: Simple or Free, the bill, its typed date, a substitute or majority
    report."""
    head = " ".join(lines[:20])
    out: dict = {}
    if m := CONFERENCE.search(head):
        out["committee"] = f"{_conf_kind(m.group(1))} Joint Conference Committee"
    if m := re.search(
        r"Conf\S*\s+Co\S*\s+on\s+((?:House|Senate|lfouse|Hou\S{1,3})\s+\S{2,5}\s*(?:No\.?\s*)?\S{1,4})", head, re.I
    ):
        out["bill_printed"] = m.group(1)
        out["bill"] = normalize_bill(
            re.sub(r"(?i)\b(?:lfouse|Hou\S{1,3})\b", "House", re.sub(r"(?i)\bB\S{1,3}l\b", "Bill", m.group(1)))
        )
    if d := LONG_DATE.search(head):
        out["date"] = _iso(d)
    out["substitute"] = bool(re.search(r"\bSUBST\S*", head))
    out["majority"] = bool(re.search(r"\bA\s+majority\s+of\s+your\b", head, re.I))
    return out


def _iso(m: re.Match) -> str | None:
    try:
        return dt.date(int(m.group(3)), MONTHS[m.group(1)[:3].lower()], int(m.group(2))).isoformat()
    except (ValueError, KeyError):
        return None


# --- documents -------------------------------------------------------------------------------------------------------


@dataclasses.dataclass
class Document:
    kind: str  # bill | amendment | floor_amendment | conference_report | summary | veto | other
    pages: list[Page]
    attrs: dict = dataclasses.field(default_factory=dict)

    @property
    def page_numbers(self) -> list[int]:
        return [p.number for p in self.pages]


_DOC_KIND = {"jacket": "bill", "bill_text": "bill"}
_PAGE_KIND = {"bill": "bill_text"}


def group(pages: list[Page]) -> list[Document]:
    """Consecutive pages into documents: a page that opens one starts it; a later page joins the one before it,
    except a bill's running head or line-numbered text after a document that is not a bill (a reprint whose head the
    OCR lost), which starts a bill of its own."""
    docs: list[Document] = []
    for p in pages:
        kind = _DOC_KIND.get(p.kind, p.kind)
        cur = docs[-1] if docs else None
        if p.start or cur is None:
            attrs = dict(p.attrs)
            if p.kind == "jacket":
                attrs = {"form": p.attrs.get("form"), "version": "introduced"}
                attrs["version_note"] = (
                    "printed INTRODUCED on the jacket" if attrs["form"] == "printed" else "typed, Introduced by on its head"
                )
            elif p.kind in ("bill_text", "unreadable", "other") and not p.start:
                attrs = {"form": p.attrs.get("form"), "version": None, "version_note": "head not read"}
                kind = "bill" if p.kind == "bill_text" else kind
            docs.append(Document(kind, [p], attrs))
            continue
        if (
            p.kind == "bill_text"
            and p.attrs.get("basis") == "line numbers"
            and cur.kind == "amendment"
            and quality(p.text) >= 0.12
        ):
            p.kind, p.attrs = "amendment", {**p.attrs, "by_position": True}
        elif p.kind == "bill_text" and cur.kind != "bill":
            docs.append(Document("bill", [p], {"form": p.attrs.get("form"), "version": None, "version_note": "head not read"}))
            continue
        if p.kind == "amendment" and cur.kind not in ("amendment", "floor_amendment"):
            docs.append(Document("amendment", [p], {**p.attrs, "continued_from_lost_head": True}))
            continue
        if p.kind == "other":  # a page with no heading of its own: the document's, by position
            p.kind = _PAGE_KIND.get(cur.kind, cur.kind)
            p.attrs = {**p.attrs, "by_position": True}
        cur.pages.append(p)
    return docs


def document_text(doc: Document) -> str:
    return "\n\n".join(
        f"<!-- page {p.number} ({p.source}{', ' + p.kind if p.kind != doc.kind else ''}) -->\n{p.text.strip()}" for p in doc.pages
    )


def amend_title(doc: Document) -> str | None:
    """The title an amendment gives the bill ("Amend title to read: AN ACT relating to ..."), as printed."""
    text = "\n".join(p.text for p in doc.pages)
    m = re.search(
        r"Am\S{1,2}nd\s+t\S{1,3}le\s+t\S\s+r\S{1,3}d\s*:?\s*(.*?)(?:\n\s*\n|\n\s*-\s*\d+\s*-|\n\s*\d{1,2}/\d{1,2}/\d{2}|\Z)",
        text,
        re.I | re.S,
    )
    return re.sub(r"\s+", " ", m.group(1)).strip()[:600] if m else None


def typed_date(doc: Document) -> str | None:
    """The typed date at an amendment's foot ("2/20/69"), as an ISO date where it parses."""
    text = "\n".join(p.text for p in doc.pages)
    for m in SLASH_DATE.finditer(text):
        try:
            return dt.date(1900 + int(m.group(3)), int(m.group(1)), int(m.group(2))).isoformat()
        except ValueError:
            continue
    return None


# --- the jacket ------------------------------------------------------------------------------------------------------

JACKET_BILL = re.compile(r"^([HS])\s*[.,]?\s*([B8]|[CJ]\s*[.,]?\s*[RM]|R|M)\s*[.,]?\s*_*\s*(\d{1,4})(?:\s+\S)?\s*_*$")
SHORT_DATE = re.compile(r"\b(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)[A-Z]*[.,]?\s*(\d{1,2})\s*[.,]?\s*(19\d\d)\b", re.I)
INTRODUCED_BY = re.compile(r"^\S{0,3}[nr]\S{0,4}duc\S{0,3}\s+b\S{0,2}(?:\s+(.*))?$|^Introduced\s+by\b\s*(.*)$")
TITLE_START = re.compile(
    r"^(?:AN\s+ACT|A\s+(?:CONCURRENT|JOINT)\s+(?:RESOLUTION|MEMORIAL)|A\s+(?:RESOLUTION|MEMORIAL)|AN ACl)\b", re.I
)
TITLE_END = re.compile(r"^(?:\d{1,2}\.?\s+)?Be\s+it\s+(?:enacted|resolved)|^Whereas|^To\s+the\s+", re.I)


def fact(value, status: str, read: str | None = None, note: str | None = None) -> dict:
    """A jacket fact: its value, "clean" or "uncertain", the text it was read from, a note."""
    out = {"value": value, "status": status}
    if read is not None:
        out["read"] = read
    if note:
        out["note"] = note
    return out


def jacket_facts(page: Page, expect_bill: str, expect_chamber: str, session: sessions_data.Session, roster: dict) -> dict:
    """What the jacket prints, each fact tested: chamber and number equal to the item's title; introduced date parses
    and falls within the session; each sponsor's surname is on the chamber's roster."""
    lines = lines_of(page.text)
    top = lines[:30]
    out: dict = {"page": page.number, "anchors": sorted(jacket_score(lines))}
    ch = next(
        (
            x
            for x in top
            if JACKET_ANCHORS["chamber"].match(x)
            or JACKET_CHAMBER_IN_LINE.search(x)
            or HOUSE_RECORD_ANCHORS["bill_box"].match(x)
            or re.match(r"^(?:Senat\S?\s?\S?|House\s+of\s+Rep\S*)$", x)
            or (len(x) <= 9 and x.upper() == x and _chamber_word(x) and max(_ratio(x, "HOUSE"), _ratio(x, "SENATE")) >= 0.8)
        ),
        None,
    )
    if ch:
        chamber = "house" if ch.replace(" ", "")[0] == "H" else "senate"
        out["chamber"] = fact(chamber, "clean" if chamber == expect_chamber else "uncertain", ch)
    else:
        out["chamber"] = fact(None, "uncertain", note="not read")
    bill, bill_line = jacket_bill(lines)
    if bill:
        out["bill"] = fact(bill, "clean" if bill == expect_bill else "uncertain", bill_line)
    else:
        out["bill"] = fact(None, "uncertain", note="not read")
    intro_i = next((i for i, x in enumerate(top) if JACKET_ANCHORS["introduced"].search(x)), None)
    date = None
    for x in top[intro_i : intro_i + 4] if intro_i is not None else top:
        if d := SHORT_DATE.search(x):
            date = (d, x)
            break
    if date:
        d, raw = date
        try:
            when = dt.date(int(d.group(3)), MONTHS[d.group(1)[:3].lower()], int(d.group(2)))
            ok = session.convened <= when <= session.sine_die
            out["introduced"] = fact(when.isoformat(), "clean" if ok else "uncertain", raw, None if ok else "outside the session")
        except ValueError:
            out["introduced"] = fact(None, "uncertain", raw, "does not parse")
    else:
        out["introduced"] = fact(None, "uncertain", note="not read")
    out["session"] = jacket_session(top, session)
    if page.attrs.get("form") == "house record":
        out["form_kind"] = "house record"
        for m in (RECORD_READING.match(x) for x in lines[:60]):
            if not m:
                continue
            key = "first_reading" if m.group(1).lower().startswith("f") else "second_reading"
            try:
                when = dt.date(1900 + int(m.group(4)), int(m.group(2)), int(m.group(3)))
            except ValueError:
                out[key] = fact(None, "uncertain", m.group(0), "does not parse")
                continue
            ok = session.convened <= when <= session.sine_die
            out[key] = fact(when.isoformat(), "clean" if ok else "uncertain", m.group(0), None if ok else "outside the session")
    out["sponsors"] = sponsors(
        lines, roster.get(expect_chamber, []), roster.get("house" if expect_chamber == "senate" else "senate", [])
    )
    out["title"] = title(lines)
    return out


# the "Introduced by" line as the old text layer may read it, among the lines just above AN ACT: "lntrodul~d hy Ma.,onty
# of ( ommittcc", "( u ,plln'-l1H'U b~ ,\\kmbl•t" (Co-sponsored by Members)
LOOSE_BY = re.compile(r"^.{0,22}?\b[bh][y)}~>J]\s+(.+)$")
TITLE_IN_LINE = re.compile(r"\b(?:RE\s?\S?ATING|MAKING|PROPOSING)\b.*$")


JACKET_LEG = re.compile(r"\b(\d{1,2})\s*(?:st|nd|rd|th|tp|h)\s+L(?:\s?\S?\s?G?I?S|E?\s*$)", re.I)  # "29th LEGISLATURE", "29th LE"
JACKET_BILL_IN_LINE = re.compile(r"(?:^|[\s'’])([HS])\s?[.,]\s?([B8]|[CJ]\s?[.,]\s?[RM]|R|M)\s?[.,]\s?(\d{1,4})\b")
# the jacket's chamber in capitals among the form's labels ("j SENATE se ‘ \\"), not "Senate Action" or "HOUSE BILL"
JACKET_CHAMBER_IN_LINE = re.compile(r"(?:^|\s)(?:HOUSE|SENATE)(?!\s+(?:OF|BILL|AMEND|CONCUR|JOINT|RESOL|MEMOR|Action))(?:\s|$)")
JACKET_SESSION = re.compile(r"^(1st|2nd|3rd|\dth|ht|lrt|1tt|Ist|lst|2no|2nd)\s+(\S{0,3}\s?\S*G\S*\s?\S*|SPECIAL)\s+S", re.I)


def jacket_measure(page: Page) -> str | None:
    """The measure a jacket's box names, from both readings: None where they read two different numbers."""
    a = jacket_bill(lines_of(page.text))[0]
    b = jacket_bill(lines_of(page.alt_text))[0] if page.alt_text else None
    if a and b and a != b:
        return None
    return a or b


def merge_jackets(a: dict, b: dict) -> dict:
    """One jacket's facts from its two readings (``a`` the page's kept text, ``b`` the other). A fact both read alike is
    clean if either passes its test (two readings agreeing); one read by only one reading keeps that reading's status;
    two different values: the one that passes its test where only one does, else uncertain with both. Sponsors and
    title: the reading with more sponsor names on the roster, and the longer title."""
    out = dict(a)
    for k in ("session", "chamber", "bill", "introduced"):
        x, y = a.get(k) or {}, b.get(k) or {}
        vx, vy = x.get("value"), y.get("value")
        if k == "session":  # read only where the session's number is
            vx = vx if vx and vx.get("session") else None
            vy = vy if vy and vy.get("session") else None
        if vx is None and vy is None:
            out[k] = x
        elif vy is None:
            out[k] = x
        elif vx is None:
            out[k] = y
        elif vx == vy:
            clean = "clean" in (x["status"], y["status"]) or x.get("note") == y.get("note") == "partly read"
            out[k] = {**x, "status": "clean" if clean else x["status"], "readings": "both"}
            if clean:
                out[k].pop("note", None)
        elif (x["status"] == "clean") != (y["status"] == "clean"):
            good = x if x["status"] == "clean" else y
            out[k] = {**good, "readings": f"differ: {x.get('read')!r} / {y.get('read')!r}"}
        else:
            out[k] = fact(None, "uncertain", note=f"readings differ: {vx} / {vy}")
            out[k]["read"] = f"{x.get('read')} / {y.get('read')}"

    def clean_names(j: dict) -> int:
        sp = j.get("sponsors") or {}
        return sum(n["status"] == "clean" for n in sp.get("names", [])) + (2 if sp.get("status") == "clean" else 0)

    if clean_names(b) > clean_names(a):
        out["sponsors"] = b["sponsors"]
    ta, tb = (a.get("title") or {}).get("value") or "", (b.get("title") or {}).get("value") or ""
    if quality(tb) > quality(ta) + 0.1 or (not ta and tb):
        out["title"] = b["title"]
    return out


def jacket_session(top: list[str], session: sessions_data.Session) -> dict:
    """The legislature and session the jacket prints ("29th LEGISLATURE / 1st REGULAR SESSION"): clean where both read
    and equal the item's (a 1968 bill's jacket, "28th LEGISLATURE / 2nd REGULAR SESSION", is filed among 1969's)."""
    leg = next((int(m.group(1)) for x in top if (m := JACKET_LEG.search(x))), None)
    ses = next((m.group(0) for x in top if (m := JACKET_SESSION.match(x))), None)
    nth = None
    if ses:
        first = ses.split()[0].lower()
        nth = {"1st": 1, "ht": 1, "lrt": 1, "1tt": 1, "ist": 1, "lst": 1, "2nd": 2, "2no": 2, "3rd": 3}.get(first)
    m = re.match(r"\d+", session.session)
    want = int(m.group(0)) if m else None
    regular = "Regular" in session.session
    value = {"legislature": leg, "session": nth, "special": bool(ses and "SPECIAL" in ses.upper())}
    ok = leg == session.legislature and nth == want and value["special"] != regular
    read = " / ".join(x for x in (str(leg) if leg else None, ses) if x) or None
    differs = nth is not None and nth != want  # a legislature's number alone is often misread ("211TH", "2ttt'I")
    note = None if ok else "not the item's session" if differs else "partly read" if read else "not read"
    return fact(value, "clean" if ok else "uncertain", read, note)


def jacket_bill(lines: list[str]) -> tuple[str | None, str | None]:
    """The measure in a jacket's box ("H. B. 1", "S.B.3", "H 8 129"): the index's form and the line read. A line of its
    own first; else, above the sponsors, a dotted one beside the form's labels ("H.B. 1 Committee of Whole", the fresh
    reading's order)."""
    for i, x in enumerate(lines[:30]):  # the House's record: "House Bill 301", or "HOUM Bill" over "301"
        if m := re.match(r"^(H\S{2,4}|S\S{3,5})\s+Bill(?:\s+(\d{1,4}))?$", x):
            num = m.group(2) or (lines[i + 1] if i + 1 < len(lines) and re.fullmatch(r"\d{1,4}", lines[i + 1]) else None)
            if num:
                return measure("H" if x[0] == "H" else "S", "B", num), x if m.group(2) else f"{x} {num}"
    raw = next((x for x in lines[:30] if JACKET_BILL.match(x)), None)
    if raw is not None:
        m = JACKET_BILL.match(raw)
        assert m
        return measure(m.group(1), m.group(2), m.group(3)), raw
    for x in lines[:30]:
        if INTRODUCED_BY.match(x) or TITLE_START.match(x):
            break
        if m := JACKET_BILL_IN_LINE.search(x):
            return measure(m.group(1), m.group(2), m.group(3)), x
    return None, None


FORM_LABEL = re.compile(r"(?i)\b(?:Action|Governor|Aye|Absent|Reading|Whole|Referred|Rules)\b")


def sponsor_text(lines: list[str]) -> tuple[str | None, int]:
    """The "Introduced by ..." text, run over its lines up to the title, and the line after it. Where no line reads
    "Introduced by", the line with a "by" among the six above AN ACT."""
    found = None
    for i, x in enumerate(lines[:60]):
        m = INTRODUCED_BY.match(x)
        if m and not JACKET_ANCHORS["introduced"].search(x):
            found = (i, m.group(1) or m.group(2) or "")
            break
    if found is None:
        act = next((i for i, x in enumerate(lines[:80]) if TITLE_START.match(x)), None)
        if act is not None:
            for i in range(max(0, act - 6), act):
                if (m := LOOSE_BY.match(lines[i])) and not JACKET_ANCHORS["introduced"].search(lines[i]):
                    found = (i, m.group(1))
                    break
                if c := re.search(r"(?i)\b(?:majority\s+of\s+)?committee\s+on\b", lines[i]):
                    found = (i, lines[i][c.start() :])  # "ntrod t v Majority of Committee on Com erce and Industry"
                    break
    if found is None:
        return None, 0
    i, first = found
    parts = [first]
    if not first.strip():  # a bare "Introduced by": the fresh reading can put the names' first lines above it
        above = []
        for x in reversed(lines[max(0, i - 5) : i]):
            if FORM_LABEL.search(x) or SHORT_DATE.search(x) or any(rx.search(x) for rx in JACKET_ANCHORS.values()):
                break
            above.insert(0, x)
        parts = above
    j = i + 1
    while (
        j < len(lines) and not TITLE_START.match(lines[j]) and not re.match(r"^(?:RELATING|MAKING|PROPOSING)\b", lines[j], re.I)
    ):
        parts.append(lines[j])
        j += 1
        if j - i > 6:
            break
    text = TITLE_IN_LINE.sub("", " ".join(parts)).strip()
    text = re.sub(r"\s*\S{0,3}\s*\bA[NnLl]\s+ACT\b.*$", "", text).strip()  # "..., Holley. ._ AN ACT"
    return text, j


COMMITTEE_SPONSOR = re.compile(r"(?i)\(?\s*\S?\s?o?mm\S{2,6}\s+o[nr]\s+(.*)$")
COMMITTEE_WORD = re.compile(r"(?:^|[\s(])(\S{5,10})\s+o[nr]\s+(.*)$")


def committee_sponsor(raw: str) -> re.Match | None:
    """ "Majority of Committee on Education", "Ma.,onty of ( ommittcc on FinJncc", "CollDlttee on Rules": the committee's
    name is group 1 of the match returned (of ``COMMITTEE_SPONSOR``, else a word like "Committee" before "on")."""
    if m := COMMITTEE_SPONSOR.search(raw):
        return m
    m = COMMITTEE_WORD.search(raw)
    if m and _ratio(m.group(1), "COMMITTEE") >= 0.6:
        return re.search(re.escape(m.group(1)) + r"\s+o[nr]\s+(.*)$", raw)
    return None


_PREFIX = re.compile(r"^(?:(?:Senators?|Members?|Representatives?|Miss)\s+|(?:Messrs|Mrs?|Mmes)[.,]\s*)", re.I)


def sponsors(lines: list[str], members: list[dict], others: list[dict] | None = None) -> dict:
    """The sponsors as printed and each name against the chamber's roster: "clean" where the surname is a member's
    (and, where the jacket gives a district, that member's district); "uncertain" with the nearest surname otherwise.
    A committee ("Majority of Committee on Education") is a sponsor of its own kind. A name only on ``others`` (the
    other chamber's roster) is uncertain, with that member named."""
    raw, _ = sponsor_text(lines)
    if raw is None:
        return {"printed": None, "names": [], "status": "uncertain", "note": "no Introduced by line read"}
    out: dict = {"printed": raw, "names": []}
    if m := committee_sponsor(raw):
        name = re.sub(r"\s+", " ", m.group(1)).strip(" .")
        out["committee"] = name
        out["majority"] = bool(re.search(r"(?i)\bma\S{0,4}ty\b", raw[: m.start(1)]))
        # clean: "Committee on" read as printed and every word of the name a plain word ("Commerce & Industry")
        plain = all(re.fullmatch(r"[A-Z][a-z]+|[A-Z]+|and|&|of|the", t) for t in name.split())
        out["status"] = "clean" if plain and re.search(r"(?i)\bCommittee\s+on\b", raw) else "uncertain"
        return out
    surnames: dict[str, list[dict]] = {}
    for mem in members:
        surnames.setdefault(mem["surname"], []).append(mem)
    other: dict[str, list[dict]] = {}
    for mem in others or []:
        other.setdefault(mem["surname"], []).append(mem)
    statuses = []
    for grp in re.split(r"[;:]", raw):  # "of District 8; Gardner", "of District |: Koory" (the fresh reading)
        grp = re.sub(r"(?i)\bco-?\s*sponsors?\b[:,]?", ",", grp)
        district = None
        if dm := DISTRICT.search(grp):
            district = dm.group(1)
            grp = grp[: dm.start()]
        grp = _PREFIX.sub("", grp.strip())
        lead = grp.split(maxsplit=1)
        if lead and max(_ratio(lead[0], w) for w in ("SENATORS", "SENATOR", "MEMBERS", "REPRESENTATIVES")) >= 0.7:
            grp = lead[1] if len(lead) > 1 else ""
        for name in re.split(r",|&|\band\b|\.\s", grp):
            name = re.sub(r"\s+o[fl]$", "", _PREFIX.sub("", name.strip(" .")).strip())  # "Sawyer ol" (of)
            if not name or len(re.sub(r"[^A-Za-z]", "", name)) < 2:
                continue
            if dm := DISTRICT.search(name):  # "Gardner of District 1, Fenn" within a group
                district, name = dm.group(1), name[: dm.start()].strip()
            for part in split_surnames(name, surnames):
                entry = match_member(part, surnames, district)
                if entry["status"] == "uncertain" and other:
                    alt = match_member(part, other, district)
                    if alt["status"] == "clean":
                        entry["other_roster"] = alt["member"]  # on the other chamber's roster in members.md
                out["names"].append(entry)
                statuses.append(entry["status"])
    out["status"] = "clean" if statuses and all(s == "clean" for s in statuses) else "uncertain"
    return out


DISTRICT = re.compile(r"(?i)\b(?:o[fl]\s+)*District\s+(\S+?)[.,]?\s*$")


def split_surnames(name: str, surnames: dict[str, list[dict]]) -> list[str]:
    """ "Fenn Pacheco" (a comma lost) -> ["Fenn", "Pacheco"] where each word is a member's surname and the whole is
    not; else [name]."""
    words = name.split()
    key = re.sub(r"[^a-z]", "", words[-1].lower()) if words else ""
    if len(words) > 1 and all(re.sub(r"[^a-z]", "", w.lower()) in surnames for w in words) and key in surnames:
        return words
    return [name]


def match_member(name: str, surnames: dict[str, list[dict]], district: str | None) -> dict:
    """A sponsor's name against the roster's surnames: clean where it names one member (in the jacket's district,
    where several share it); else uncertain, with the nearest surname."""
    key = re.sub(r"[^a-z]", "", name.split()[-1].lower()) if name.split() else ""
    hits = surnames.get(key, [])
    if district and len(hits) > 1:
        hits = [h for h in hits if str(h["district"]) == re.sub(r"\D.*", "", district)] or hits
    if len(hits) == 1:
        return {"read": name, "member": hits[0]["name"], "district": hits[0]["district"], "status": "clean"}
    entry: dict = {"read": name, "status": "uncertain"}
    near = difflib.get_close_matches(key, list(surnames), n=1, cutoff=0.6)
    if len(hits) > 1:
        entry["note"] = "surname shared by " + ", ".join(h["name"] for h in hits)
    elif near:
        entry["nearest"] = surnames[near[0]][0]["name"]
    return entry


TITLE_LEAD = re.compile(r"^(?:RELATING|MAKING|PROPOSING|PROVIDING|APPROPRIATING)\b", re.I)


def title(lines: list[str]) -> dict:
    """The title as printed under AN ACT, up to the enacting clause. The OCR's order can put the form's labels between
    AN ACT and the title ("AN ACT / Dale / Reported Out / RELATING"), or the title before AN ACT (the fresh reading of
    a jacket, its columns read apart)."""
    start = next((i for i, x in enumerate(lines[:80]) if TITLE_START.match(x)), None)
    rel = next((i for i, x in enumerate(lines[:80]) if TITLE_LEAD.match(x)), None)
    parts: list[str] = []
    if rel is not None and (start is None or rel < start):
        lead = rel
    elif start is None:
        return fact(None, "uncertain", note="not read")
    else:
        lead = next((i for i in range(start + 1, min(start + 9, len(lines))) if TITLE_LEAD.match(lines[i])), start + 1)
        m = TITLE_START.match(lines[start])
        rest = lines[start][m.end() :].strip() if m else ""
        if rest:  # "AN ACT Relating to Education; ..." on one line
            parts, lead = [rest], start + 1
    for x in lines[lead : lead + 13]:
        if TITLE_END.match(x) or TITLE_START.match(x) or re.fullmatch(r"[0-9Il]{1,2}[.,]?", x):
            break
        parts.append(x)
    text = re.sub(r"\s+", " ", " ".join(parts)).strip()
    return fact(text or None, "uncertain", note="OCR text, not compared")


# --- the form's ink --------------------------------------------------------------------------------------------------


def form_ink(pdf_page: pymupdf.Page) -> float | None:
    """The dark share of the jacket's status form (right of "STATE OF ARIZONA", above "Introduced by"), its ruled lines
    left out, rendered in memory at 100 dpi: the printed labels alone give 0-0.05 on the 1969 jackets (all blank); a
    form written on gives more. None where the anchors are not found."""
    words = [(float(w[0]), float(w[1]), float(w[2]), float(w[3]), str(w[4])) for w in pdf_page.get_text("words")]
    state = [w for w in words if re.fullmatch(r"(?i)STATE|ST.TE", w[4]) and w[1] < pdf_page.rect.height * 0.45]
    if not state:
        return None
    s = state[0]
    intro = [w[1] for w in words if re.match(r"^\S{0,3}[nr]\S{0,4}duc", w[4]) and w[4][1:2].islower() and w[1] > s[3] + 40]
    y1 = (min(intro) - 4) if intro else s[1] + 0.25 * pdf_page.rect.height
    left = [w[2] for w in words if s[1] - 5 < w[1] < y1 and w[0] < s[0] + 140 and w[2] < s[0] + 200]
    x0 = max(left + [s[2]]) + 12
    clip = pymupdf.Rect(x0, s[1] - 12, min(pdf_page.rect.width * 0.88, x0 + 330), y1)
    if clip.is_empty or clip.width < 50 or clip.height < 30:
        return None
    pix = pdf_page.get_pixmap(dpi=100, clip=clip, colorspace=pymupdf.csGRAY)
    w, h, buf = pix.width, pix.height, pix.samples
    dark = 0
    for y in range(h):
        row = buf[y * w : (y + 1) * w]
        n = sum(1 for b in row if b < 100)
        if n <= 0.4 * w:  # a ruled line is left out
            dark += n
    return round(dark / (w * h), 4)


FORM_INK_THRESHOLD = 0.06  # above the 1969 blank forms' 0.046 maximum


# --- the item --------------------------------------------------------------------------------------------------------


class NotABill(ValueError):
    """An item whose title names no bill, resolution or memorial (a chamber's calendars, 1973)."""


TITLE_RE = re.compile(
    r"^(\d{4})(?:-\d{4})?\s+(\d+)\w*\s+Legislature,\s*(\d+\w*\s+(?:Regular|Special)\s+Session)-(\w+),\s*(.+?)\s*$"
)


def parse_title(title_text: str) -> dict:
    """ "1969 29th Legislature, 1st Regular Session-Senate, House Bill 0001" -> year, legislature, session, collection
    chamber, bill ("HB1"), the measure's chamber."""
    m = TITLE_RE.match(title_text)
    if not m:
        raise NotABill(f"unexpected title: {title_text!r}")
    # "Senate Substitute Bill 0068" (1970): the substitute keeps the bill's number, so it files under SB68
    measure = m.group(5)
    # the catalog's own typos: "Conurrent Resolution" (21 titles), "Resolution _2", "Senate Memorial1002"
    measure = re.sub(r"\bConurrent\b", "Concurrent", measure, flags=re.I)
    measure = re.sub(r"(Bill|Resolution|Memorial)\s*_?\s*(\d)", r"\1 \2", measure, flags=re.I)
    substitute = bool(re.search(r"\bSubstitute\s+Bill\b", measure, re.I))
    bill = normalize_bill(re.sub(r"\bSubstitute\s+(?=Bill\b)", "", measure, flags=re.I))
    if bill is None:
        raise NotABill(f"no bill in title: {title_text!r}")
    return {
        "substitute": substitute,
        "year": int(m.group(1)),
        "year_end": int(r.group(1)) if (r := re.match(r"^\d{4}-(\d{4})", title_text)) else int(m.group(1)),
        "legislature": int(m.group(2)),
        "session": m.group(3),
        "collection": m.group(4).lower(),
        "bill": bill,
        "chamber": "house" if bill.startswith("H") else "senate",
    }


class NoSession(NotABill):
    """A title whose session data/sessions.yaml does not hold (the 35th Legislature's 3rd and 5th special
    sessions, 1981): listed and skipped, not read."""


def session_for(info: dict, sessions: dict[str, sessions_data.Session]) -> sessions_data.Session:
    """The session in data/sessions.yaml with the title's legislature and session name ("1st Regular Session") and
    its year. A session that ran into the next year is titled "1973-1974" and filed under either year, and a special
    session that convened in one year and ended in the next ("1979 ... 2nd Special Session", held as 1980) matches on
    the year it convened. Where no year agrees but the legislature and name pick out one session, that session is
    taken: the catalog files 410 of 1985's Senate bills under "1986 37th Legislature, 1st Regular Session"."""
    named = [
        s for s in sessions.values() if s.legislature == info["legislature"] and s.session.lower() == info["session"].lower()
    ]
    years = range(info["year"], info.get("year_end", info["year"]) + 1)
    hits = [s for s in named if s.year in years or s.convened.year in years]
    if len(hits) != 1 and len(named) == 1:
        hits = named
    if len(hits) != 1:
        raise NoSession(f"no single session for {info}")
    return hits[0]


def load_roster(members_md: Path) -> dict[str, list[dict]]:
    """members.md's tables: chamber -> [{name, surname, district}]."""
    out: dict[str, list[dict]] = {"senate": [], "house": []}
    if not members_md.exists():
        return out
    chamber = None
    for line in members_md.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            chamber = "senate" if "Senate" in line else "house" if "House" in line else None
            continue
        if chamber is None or not line.startswith("| ") or line.startswith("| name") or line.startswith("|---"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        name = cells[0]
        toks = [
            t
            for t in re.sub(r"[“”\"(].*?[”\")]", " ", name).replace(",", " ").split()
            if t.strip(".") not in ("Jr", "Sr", "II", "III")
        ]
        if not toks:
            continue
        out[chamber].append(
            {"name": name, "surname": re.sub(r"[^a-z]", "", toks[-1].lower()), "district": cells[2] if len(cells) > 2 else None}
        )
    return out


@dataclasses.dataclass
class Item:
    node: str
    title: str
    info: dict
    session: sessions_data.Session
    pages: list[Page]
    docs: list[Document]
    jacket: dict | None
    vision: list[dict]

    @property
    def slug(self) -> str:
        return self.session.slug


def read_item(
    pdf: Path,
    row: dict,
    sessions: dict[str, sessions_data.Session],
    ars_root: Path,
    ocr_dir: Path | None,
    vlm_dir: Path | None = None,
    indexes: dict[str, house_record.Index] | None = None,
) -> Item:
    info = parse_title(row["title"])
    session = session_for(info, sessions)
    pages = [choose(i + 1, old, new) for i, (old, new) in enumerate(page_readings(pdf, row["node_id"], ocr_dir))]
    if vlm_dir is not None:  # a page sent for the House record's reading is that record, whatever its text says
        for p in pages:
            if house_record.has_reading(vlm_dir, row["node_id"], p.number):
                p.kind, p.start, p.attrs = "jacket", True, {**p.attrs, "form": "house record"}
    docs = group(pages)
    roster = load_roster(ars_root / str(session.year) / session.slug / "members.md")
    jacket = None
    vision: list[dict] = []
    with pymupdf.open(pdf) as doc:
        for d in docs:
            first = d.pages[0]
            if d.kind == "amendment":
                d.attrs["title_amended"] = amend_title(d)
                d.attrs["typed_date"] = typed_date(d)
                if re.search(r"(?i)floor", str(d.attrs.get("whose") or "")):
                    vision.append(
                        {"page": first.number, "what": "floor amendment: its result is written by hand beside the heading"}
                    )
            if d.kind == "bill" and first.kind == "jacket":
                d.attrs["measure"] = jacket_measure(first)
                if jacket is None:
                    jacket = jacket_facts(first, info["bill"], info["chamber"], session, roster)
                    if first.alt_text:
                        alt = dataclasses.replace(first, text=first.alt_text, source=first.alt_source or "pdf")
                        jacket = merge_jackets(jacket, jacket_facts(alt, info["bill"], info["chamber"], session, roster))
                    d.attrs["measure"] = jacket["bill"]["value"] or d.attrs["measure"]
                    ink = form_ink(doc[first.number - 1])
                    jacket["form_ink"] = ink
                    if vlm_dir is not None and house_record.has_reading(vlm_dir, row["node_id"], first.number):
                        first.attrs["form"] = "house record"  # a page sent for the House record's reading is one
                    if first.attrs.get("form") == "house record":
                        jacket["form"] = "house record"
                        open_fields = (
                            "committee reports, readings, third reading tally, Senate action, Governor's action, chapter"
                        )
                        if vlm_dir is not None:
                            window = (session.convened, session.sine_die)
                            got = house_record.read_record(vlm_dir, row["node_id"], first.number, session.year, window)
                            if got:
                                index = (indexes or {}).get(session.slug)
                                rec = house_record.settle_record(got.get("glm"), got.get("deepseek"), info["bill"], index)
                                rec["readers"] = sorted(got)
                                jacket["house_record"] = rec
                                left = [k for k, v in rec.items() if isinstance(v, dict) and v.get("status") == "uncertain"]
                                open_fields = ", ".join(left) if left else ""
                        if open_fields:
                            vision.append(
                                {
                                    "page": first.number,
                                    "what": "the House's record of the bill, written by hand: "
                                    + open_fields
                                    + (" (the two readings do not settle these)" if "house_record" in jacket else ""),
                                }
                            )
                    elif ink is None:
                        jacket["form"] = "not measured"
                        vision.append({"page": first.number, "what": "jacket status form: anchors not found, look for entries"})
                    elif ink > FORM_INK_THRESHOLD:
                        jacket["form"] = "inked"
                        vision.append(
                            {"page": first.number, "what": "jacket status form has entries (referred, readings, votes, action)"}
                        )
                    else:
                        jacket["form"] = "blank"
            elif d.kind == "bill" and first.start:
                vision.append(
                    {
                        "page": first.number,
                        "what": "typed reprint: the handwritten version note in its top margin, and any stamp (the Senate's referral on a House bill)",
                    }
                )
            elif d.kind == "floor_amendment":
                vision.append(
                    {"page": first.number, "what": "floor amendment sheet: bill, mover, result and count are handwritten"}
                )
            elif d.kind == "conference_report":
                vision.append({"page": d.pages[-1].number, "what": "conference report: signatures"})
        for p in pages:
            if p.kind == "unreadable":
                vision.append({"page": p.number, "what": "text layer unreadable: re-read the page"})
    return Item(row["node_id"], row["title"], info, session, pages, docs, jacket, sorted(vision, key=lambda v: v["page"]))


# --- writing ---------------------------------------------------------------------------------------------------------


def _fm(fields: dict) -> str:
    """Front matter with each value as JSON (valid YAML flow; azlex_tools.frontmatter.load reads it back)."""
    return "---\n" + "".join(f"{k}: {json.dumps(v, ensure_ascii=False)}\n" for k, v in fields.items()) + "---\n"


def doc_name(i: int, d: Document, prefix: str = "") -> str:
    tag = d.kind
    if d.kind == "bill":
        tag += "-" + (d.attrs.get("version") or "unlabeled")
    elif d.kind == "amendment" and d.attrs.get("chamber"):
        tag += "-" + d.attrs["chamber"]
    return f"{prefix}{i:02d}-{tag}.md"


def doc_summary(i: int, d: Document, prefix: str = "") -> dict:
    out = {"file": doc_name(i, d, prefix), "kind": d.kind, "pages": d.page_numbers}
    for k in (
        "measure",
        "version",
        "version_note",
        "form",
        "chamber",
        "whose",
        "reference",
        "adopted",
        "target",
        "committee",
        "date",
        "typed_date",
    ):
        if d.attrs.get(k) not in (None, False, ""):
            out[k] = d.attrs[k]
    return out


def bill_dir(out: Path, item: Item) -> Path:
    return out / str(item.session.year) / item.slug / item.info["bill"]


def file_prefix(group: list[Item], item: Item) -> str:
    """The prefix of a file's document names in its bill's folder: none where the bill has one file; its collection
    ("house-", "senate-") where each chamber's collection holds one (1971 on); else its node."""
    if len(group) == 1:
        return ""
    if len({i.info["collection"] for i in group}) == len(group):
        return f"{item.info['collection']}-"
    return f"{item.node}-"


def merge_files(jackets: list[tuple[str, dict | None]]) -> dict | None:
    """One bill's jacket facts from its files' jackets (each chamber's collection keeps a copy, 1971 on): a fact the
    same in every file that reads it keeps its best status (clean in one is clean); different values are uncertain, each
    quoted with its file's collection. Sponsors and title from the file whose sponsors have most names on the roster."""
    read: list[tuple[str, dict]] = [(c, j) for c, j in jackets if j]
    if not read:
        return None
    if len(read) == 1:
        return read[0][1]
    out = dict(read[0][1])
    for k in ("session", "chamber", "bill", "introduced"):
        facts = [(c, j.get(k) or {}) for c, j in read if (j.get(k) or {}).get("value") is not None]
        if k == "session":  # a session read in part ("30th", or "1st REGULAR" alone) is not compared
            facts = [(c, f) for c, f in facts if f["value"].get("legislature") and f["value"].get("session")]
        values = {json.dumps(f["value"], sort_keys=True) for _, f in facts}
        if not facts:
            continue
        if len(values) == 1:
            best = next((f for _, f in facts if f["status"] == "clean"), facts[0][1])
            out[k] = {**best, "files": len(facts)}
        else:
            out[k] = fact(None, "uncertain", note="the files differ: " + "; ".join(f"{c} {f['value']}" for c, f in facts))

    def clean_names(j: dict) -> int:
        sp = j.get("sponsors") or {}
        return sum(n["status"] == "clean" for n in sp.get("names", [])) + (2 if sp.get("status") == "clean" else 0)

    best = max(read, key=lambda cj: clean_names(cj[1]))[1]
    out["sponsors"], out["title"] = best.get("sponsors"), best.get("title")
    out["page"] = None
    out["from_files"] = [c for c, _ in read]
    return out


def write_bill(out_dir: Path, group: list[Item]) -> None:
    """One bill's folder: bill.md (every file of the bill, its documents, the jackets merged) and one .md per
    document. ``group`` is the bill's files, the bill's own chamber's collection first."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.md"):
        old.unlink()
    first = group[0]
    kinds: Counter[str] = Counter()
    sources: Counter[str] = Counter()
    documents, files, vision = [], [], []
    for item in group:
        pre = file_prefix(group, item)
        kinds.update(p.kind for p in item.pages)
        sources.update(p.source for p in item.pages)
        for i, d in enumerate(item.docs, 1):
            documents.append({**doc_summary(i, d, pre), "collection": item.info["collection"], "node_id": item.node})
        files.append(
            {
                "node_id": item.node,
                "collection": item.info["collection"],
                "title": item.title,
                "source_url": f"https://azmemory.azlibrary.gov/nodes/view/{item.node}",
                "pages": len(item.pages),
                "documents": len(item.docs),
                **({"substitute": True} if item.info.get("substitute") else {}),
                **({"jacket": item.jacket} if len(group) > 1 else {}),
            }
        )
        vision += [{**v, "node_id": item.node, "collection": item.info["collection"]} for v in item.vision]
    fields = {
        "kind": "bill-file",
        "bill": first.info["bill"],
        "session_slug": first.slug,
        "year": first.session.year,
        "node_id": first.node,  # files[0]'s; every file is under `files`
        "title": first.title,
        "collection": first.info["collection"],
        "source_url": f"https://azmemory.azlibrary.gov/nodes/view/{first.node}",
        "pages": sum(len(i.pages) for i in group),
        "page_sources": dict(sources),
        "page_kinds": dict(sorted(kinds.items())),
        "files": files,
        "documents": documents,
        "jacket": merge_files([(i.info["collection"], i.jacket) for i in group]) if len(group) > 1 else first.jacket,
        "vision": vision if len(group) > 1 else first.vision,
        "reader": "azlex_tools.bill_files.reader",
    }
    body = [
        f"# {first.info['bill']} ({first.session.year}), Arizona Memory node{'s' if len(group) > 1 else ''} "
        + ", ".join(i.node + (" (" + i.info["collection"] + ")" if len(group) > 1 else "") for i in group),
        "",
    ]
    body.append("Research output, not in the index. Facts marked `clean` passed the reader's test (chamber and number equal")
    body.append("the item's title; the introduced date parses and falls within the session; a sponsor's surname is on the")
    body.append("chamber's roster); the rest are `uncertain`. Handwriting and stamps are listed under `vision`, not read.")
    if len(group) > 1:
        body.append("Each chamber's collection holds a file of this bill; a fact the files read differently is uncertain.")
    body.append("")
    body.append("| # | file | kind | pages | detail |")
    body.append("|---:|---|---|---|---|")
    for item in group:
        pre = file_prefix(group, item)
        for i, d in enumerate(item.docs, 1):
            s = doc_summary(i, d, pre)
            detail = "; ".join(f"{k}: {v}" for k, v in s.items() if k not in ("file", "kind", "pages"))
            pr = f"{d.page_numbers[0]}-{d.page_numbers[-1]}" if len(d.pages) > 1 else str(d.page_numbers[0])
            body.append(f"| {i} | {item.info['collection']} {item.node} | {d.kind} | {pr} | {detail} |")
    (out_dir / "bill.md").write_text(_fm(fields) + "\n" + "\n".join(body) + "\n", encoding="utf-8")
    for item in group:
        pre = file_prefix(group, item)
        for i, d in enumerate(item.docs, 1):
            meta = {
                "bill": item.info["bill"],
                "session_slug": item.slug,
                "node_id": item.node,
                "collection": item.info["collection"],
                "document": i,
                **doc_summary(i, d, pre),
            }
            meta["page_kinds"] = [p.kind for p in d.pages]
            meta["page_sources"] = [p.source for p in d.pages]
            if d.attrs.get("title_amended"):
                meta["title_amended"] = d.attrs["title_amended"]
            if d.attrs.get("heading"):
                meta["heading"] = d.attrs["heading"]
            (out_dir / doc_name(i, d, pre)).write_text(_fm(meta) + "\n" + document_text(d) + "\n", encoding="utf-8")


def read_manifest(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [r for r in csv.DictReader(f, delimiter="\t") if r.get("status", "ok") == "ok"]


def date_order(items: list[Item]) -> int:
    """Each chamber numbers its measures of a kind as they are introduced, so the clean introduced dates rise with the
    number (H.B. 1 Jan. 14 ... H.B. 213 Feb. 12). The dates off the longest run that never falls are demoted to
    uncertain: a day misread inside the session ("JAN. 16" for the printed "JAN. 15") passes the window test but not
    this one. Returns how many were demoted. Only a whole batch can be checked: a run with ``--node`` checks those."""
    groups: dict[str, list[tuple[int, dt.date, dict]]] = {}
    for item in items:
        j = item.jacket
        if not j or j["introduced"]["status"] != "clean" or j["session"].get("note") == "not the item's session":
            continue
        m = re.match(r"([A-Z]+)(\d+)$", item.info["bill"])
        if m:
            groups.setdefault(m.group(1), []).append((int(m.group(2)), dt.date.fromisoformat(j["introduced"]["value"]), j))
    demoted = 0
    for rows in groups.values():
        rows.sort(key=lambda r: r[0])
        keep = longest_rising([d for _, d, _ in rows])
        for k, (_, _, j) in enumerate(rows):
            if k not in keep:
                j["introduced"]["status"] = "uncertain"
                j["introduced"]["note"] = "out of order with the dates of the measures numbered around it"
                demoted += 1
    return demoted


def longest_rising(values: list) -> set[int]:
    """The indexes of a longest run of ``values`` that never falls (ties allowed)."""
    best = [1] * len(values)
    prev = [-1] * len(values)
    for i in range(len(values)):
        for k in range(i):
            if values[k] <= values[i] and best[k] + 1 > best[i]:
                best[i], prev[i] = best[k] + 1, k
    if not values:
        return set()
    i = max(range(len(values)), key=lambda x: best[x])
    out = set()
    while i != -1:
        out.add(i)
        i = prev[i]
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--pdf-dir", type=Path, required=True)
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--ocr-dir", type=Path, default=None, help="the fresh Tesseract reading (<dir>[/ocr]/<node>/pNNNN.txt)")
    ap.add_argument("--ars-root", type=Path, default=Path("ars"), help="for the session's members.md (sponsor roster)")
    ap.add_argument("--node", action="append", help="only these nodes")
    ap.add_argument(
        "--vlm-dir", type=Path, default=None, help="the vision readings of the House records (<dir>/<reader>-b*/<node>_pNNNN.txt)"
    )
    ap.add_argument(
        "--db", type=Path, default=Path("dist/azlex.sqlite"), help="the index, read only, to settle a fact one reader gives"
    )
    args = ap.parse_args(argv)
    sessions = sessions_data.load()
    rows = read_manifest(args.manifest)
    if args.node:
        rows = [r for r in rows if r["node_id"] in set(args.node)]
    kinds: Counter[str] = Counter()
    docs: Counter[str] = Counter()
    items = []
    indexes: dict[str, house_record.Index] = {}
    for row in rows:
        pdf = args.pdf_dir / f"{row['node_id']}.pdf"
        if not pdf.exists():
            print(f"missing {pdf}", file=sys.stderr)
            continue
        try:
            if args.vlm_dir is not None:
                slug = session_for(parse_title(row["title"]), sessions).slug
                if slug not in indexes and args.db.exists():
                    indexes[slug] = house_record.Index.load(args.db, slug)
            items.append(read_item(pdf, row, sessions, args.ars_root, args.ocr_dir, args.vlm_dir, indexes))
        except NotABill as e:
            # an item of the collection that is no bill file ("1973 ... -House Calendars"): listed, not read
            print(f"skipped {row['node_id']}: {e}", file=sys.stderr)
    demoted = date_order(items)
    groups: dict[Path, list[Item]] = {}
    for item in items:
        groups.setdefault(bill_dir(args.out, item), []).append(item)
        kinds.update(p.kind for p in item.pages)
        docs.update(d.kind for d in item.docs)
    for path, group in groups.items():
        # the bill's own chamber's collection first ("H" bills: the House's)
        group.sort(key=lambda i: (i.info["collection"][0].upper() != i.info["bill"][0], i.node))
        write_bill(path, group)
    both = sum(1 for g in groups.values() if len({i.info["collection"] for i in g}) > 1)
    print(
        f"{len(items)} items, {len(groups)} bills ({both} in both chambers' collections); pages {dict(kinds)}; "
        f"documents {dict(docs)}; introduced dates out of order {demoted}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
