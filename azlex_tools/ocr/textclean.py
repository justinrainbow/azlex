"""Clean-up rules for OCR text of scanned statute volumes.

Page files keep the raw OCR output. These helpers are applied when the
text is split into sections:

* ``strip_running_heads`` removes page numbers and running headers such as
  ``76 LAWS OF ARIZONA``, ``CH-11``, ``Ch. 127``, ``37th LEGISLATURE`` or
  ``FIRST REGULAR SESSION-1985`` from the top and bottom of a page.
* ``fix_dot_leaders`` collapses table-of-contents dot leaders, including
  the letter soup OCR engines make of them, into a single ellipsis.
* ``reflow`` joins hard-wrapped lines into paragraphs and repairs
  end-of-line hyphenation, keeping genuine compounds like ``Twenty-third``.
"""

from __future__ import annotations

import functools
import gzip
import re
from pathlib import Path

_ORDINALS = "FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|TENTH|\\d{1,2}(?:ST|ND|RD|TH)"
_HEAD_RES = [
    re.compile(r"^\d{1,4}$"),
    re.compile(r"^[ivxlc]{1,8}$", re.I),
    re.compile(r"^(?:\d{1,4}\s+)?LAWS\s+OF\s+ARIZONA(?:\s+\d{1,4})?$", re.I),
    re.compile(r"^(?:\d{1,4}\s+)?SESSION\s+LAWS(?:\s+\d{1,4})?$", re.I),
    re.compile(r"^CH[.\-]?\s*\d{1,4}(?:[.,]?\s*§\s*\d{1,3})?(?:\s+\S{0,4})?$", re.I),
    re.compile(rf"^(?:\S{{0,4}}\s*)?(?:{_ORDINALS})\s+LEGISLATURE(?:\s+CH[.\-]?\s*\d{{1,4}}(?:[.,]?\s*§\s*\d{{1,3}})?)?$", re.I),
    # "FIRST REGULAR SESSION--1997 - Ch. 229, § 1": from 1990 on the head also names the chapter and section
    re.compile(
        rf"^(?:\d{{1,4}}\s+)?(?:{_ORDINALS})\s+(?:REGULAR|SPECIAL)\s+SESSION(?:\s*[-–—~]+\s*[\dil]\d{{3}})?"
        r"(?:\s*[-–—~”‘\"'.,;:©]{0,2}\s*CH[.,]?\s*\d{1,4}(?:[.,]?\s*(?:§|SEC\.?)?\s*[\dI]{1,3})?)?(?:\s+\d{1,4})?$",
        re.I,
    ),
    re.compile(r"^(?:CH[.\-]?\s*\d{1,4}(?:[.,]?\s*§\s*\d{1,3})?\s+)?(?:\S{0,4}\s*)?(?:" + _ORDINALS + r")\s+LEGISLATURE$", re.I),
    # the facing head with its ordinal misread ('53" LEGISLATURE', "5ist", "53™") or "Ch," / "Sec." / no §
    re.compile(r"^CH[.,\-]?\s*\d{1,4}(?:[.,]?\s*(?:§|SEC\.?)?\s*\d{1,3})?\s+\d{1,2}\S{0,3}\s+LEGISLATURE$", re.I),
    # page footers, often OCR'd together with the facing header or the next act's catchline
    re.compile(r"^.{0,12}Additions are indicated by UPPER CASE.{0,80}$", re.I),
    re.compile(r"^.{0,12}Additions in text are indicated by CAPITALS.{0,120}$", re.I),
    # the same with the page number first, "Changes or additions ...", underline years, and the
    # footer's second line on its own ("deletions by strikeouts 123")
    re.compile(
        r"^(?:\d{1,4}\s+)?(?:Changes\s+or\s+)?additions(?:\s+in\s+text)?\s+are\s+indicated\s+by\s+"
        r"(?:CAPITALS|UPPER\s*CASE|underline).{0,80}$",
        re.I,
    ),
    re.compile(r"^(?:\d{1,5}\s+)?deletions\s+by\s+[se]tri[kc]\S{0,7}\s*[-–—]?(?:\s+\d{1,5}\]?)?$", re.I),
    # abbreviated resolution/memorial running head: "S.C.R. 1001", "H.C.M.2001", "H.R. 2001"
    re.compile(r"^[HS]\.\s*(?:[CJ]\.\s*)?[MR]\.\s*(?:NO\.?\s*)?\d{1,4}$", re.I),
]
_MAX_HEAD_LINES = 4
_MAX_FOOT_LINES = 2


def is_running_head(line: str) -> bool:
    s = line.strip()
    if not s or len(s) > 120:
        return False
    return any(r.match(s) for r in _HEAD_RES)


def strip_running_heads(text: str) -> str:
    """``text`` without the running heads and page numbers at its top and bottom. Where a blank line
    separated a removed head from the text, one is kept: it marks the paragraph break the head stood
    in (a section heading at the top of the next page stays on a line of its own once pages join)."""
    lines = text.split("\n")
    i, removed = 0, 0
    while i < len(lines) and removed < _MAX_HEAD_LINES:
        if not lines[i].strip():
            i += 1
            continue
        if is_running_head(lines[i]):
            i += 1
            removed += 1
            continue
        break
    top = removed and i > 0 and not lines[i - 1].strip()
    j, removed = len(lines), 0
    while j > i and removed < _MAX_FOOT_LINES:
        if not lines[j - 1].strip():
            j -= 1
            continue
        if is_running_head(lines[j - 1]):
            j -= 1
            removed += 1
            continue
        break
    bottom = removed and j < len(lines) and not lines[j].strip()
    return "\n".join([""] * bool(top) + lines[i:j] + [""] * bool(bottom))


# Dot leaders: real dots, or the letter soup OCR produces from them, ending in a page ref.
_LEADER_TAIL = re.compile(
    r"(?:\s*(?:[.,·_'\"`~\-]|\b[ecsoanuvprt.]{5,}\b|\b[ecsoanuvprt]{2,4}\.+)){2,}[\s.,·_\-]*"
    r"(?=\s*\d{1,4}(?:\s*[-–]\s*\d{1,4})?\s*$)"
)
_LEADER_RUN = re.compile(r"(?:\s*\.){4,}")


def fix_dot_leaders(line: str) -> str:
    fixed = _LEADER_TAIL.sub(" … ", line)
    fixed = _LEADER_RUN.sub(" … ", fixed)
    return re.sub(r"\s{2,}", " ", fixed).strip()


# Webster's Second International (1934, public domain): the web2 list macOS ships as /usr/share/dict/words,
# bundled so that every machine joins hyphenated words alike (Ubuntu ships a different list, or none)
DICTIONARY = Path(__file__).with_name("dict_words.txt.gz")


@functools.lru_cache(None)
def _dictionary() -> frozenset[str]:
    if DICTIONARY.exists():
        with gzip.open(DICTIONARY, "rt", encoding="utf-8", errors="ignore") as f:
            return frozenset(w.strip().lower() for w in f)
    p = Path("/usr/share/dict/words")
    if p.exists():
        return frozenset(w.strip().lower() for w in p.read_text(encoding="utf-8", errors="ignore").splitlines())
    return frozenset()


def join_hyphenated(left: str, right: str) -> str:
    """Join ``left`` (ending in '-') with ``right`` (next line), deciding
    whether the hyphen was a line break or a real compound."""
    stem = left[:-1]
    m = re.search(r"([A-Za-z]+)$", stem)
    n = re.match(r"([A-Za-z]+)", right)
    if not m or not n:
        return left + " " + right
    a, b = m.group(1), n.group(1)
    words = _dictionary()
    joined = (a + b).lower()
    if b[0].isupper() and not a[0].isupper():
        return left + right  # "Twenty-\nThird" style is rare; uppercase after hyphen usually a name/compound
    if joined in words:
        return stem + right
    if words and a.lower() in words and b.lower() in words and len(a) > 2 and len(b) > 2:
        return left + right  # both halves are words: keep the compound hyphen
    return stem + right


_PARA_START = re.compile(
    r"^(?:Sec(?:tion)?\.?\s*\d|§\s*\d|\(\s*[a-z0-9]{1,3}\s*\)|[A-Z]\.\s|\d{1,3}\.\s|WHEREAS|CHAPTER\b|ARTICLE\b|AN ACT\b"
    r"|Be it enacted|Approved\b|APPROVED\b|Filed\b|NOW, THEREFORE|STATEMENT NO|RESOLVED|MEMORIAL\b)",
)


def reflow(text: str) -> str:
    """Join wrapped lines into paragraphs. A blank line, or a line that
    starts an enumerated unit, begins a new paragraph."""
    paras: list[list[str]] = []
    cur: list[str] = []
    for raw in text.split("\n"):
        line = raw.strip()
        if not line:
            if cur:
                paras.append(cur)
                cur = []
            continue
        if cur and _PARA_START.match(line) and not cur[-1].endswith("-"):
            paras.append(cur)
            cur = []
        cur.append(line)
    if cur:
        paras.append(cur)
    out = []
    for lines in paras:
        buf = lines[0]
        for nxt in lines[1:]:
            if buf.endswith("-") and not buf.endswith("--"):
                buf = join_hyphenated(buf, nxt)
            else:
                buf = buf + " " + nxt
        out.append(fix_dot_leaders(buf))
    return "\n\n".join(out)
