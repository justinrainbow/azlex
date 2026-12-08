"""Word corrections for session-law OCR, learned from the compiled statutes (``scripts/ocr/learn_ocr_fixes.py``).

An act that amends a section prints it whole, and the Wayback capture of that section after the act took
effect reads the same, so lining the two up word by word shows what Tesseract misreads on these pages:
"attomey" for "attorney", "shal" for "shall", "ifthe" for "if the". ``ocr_fixes.json`` holds the readings
that, in the pairs it was learned from, were nearly always that misreading and are no statute word.

The section files apply them (``azmemory_ingest``); the page files stay the raw reading. Only volumes
from ``FROM_YEAR`` on are corrected: the pairs, and every check of the table, start in 1995, and older
volumes are set in other type. Struck wording (``~~...~~``) is left alone (``deletions.mend_struck``
has its own table), and so is any word touching a digit, hyphen, period or section sign, where section
numbers and sums are written. The case of the reading is kept: "IFTHE" becomes "IF THE".
"""

from __future__ import annotations

import functools
import json
import re
from pathlib import Path

TABLE = Path(__file__).with_name("ocr_fixes.json")
FROM_YEAR = 1995
_STRUCK = re.compile(r"(~~.*?~~)", re.S)


@functools.lru_cache(None)
def fixes() -> dict[str, str]:
    return json.loads(TABLE.read_text(encoding="utf-8"))["fixes"] if TABLE.exists() else {}


@functools.lru_cache(None)
def _pattern() -> re.Pattern | None:
    keys = sorted(fixes(), key=len, reverse=True)
    if not keys:
        return None
    # two-word readings join across a space or one line break, never a blank line
    alts = [r"(?:[ \t]+|[ \t]*\n[ \t]*)".join(map(re.escape, k.split())) for k in keys]
    return re.compile(r"(?<![A-Za-z0-9§.\-])(?:" + "|".join(alts) + r")(?![A-Za-z0-9\-§])", re.I)


def _cased(read: str, fix: str) -> str:
    letters = [c for c in read if c.isalpha()]
    if len(letters) > 1 and all(c.isupper() for c in letters):
        return fix.upper()
    if letters and letters[0].isupper():
        return fix[0].upper() + fix[1:]
    return fix


def correct(text: str) -> tuple[str, int]:
    """``text`` with the learned corrections made outside struck runs, and how many were made."""
    pat = _pattern()
    if pat is None:
        return text, 0
    n = 0

    def fix(m: re.Match) -> str:
        nonlocal n
        n += 1
        return _cased(m.group(0), fixes()[" ".join(m.group(0).lower().split())])

    parts = _STRUCK.split(text)
    return "".join(p if i % 2 else pat.sub(fix, p) for i, p in enumerate(parts)), n


def correct_tokens(tokens: list[str], table: dict[str, str]) -> list[tuple[str, str | None]]:
    """Lower-case word tokens with ``table`` applied: (word, the reading it replaced or None)."""
    out: list[tuple[str, str | None]] = []
    i = 0
    while i < len(tokens):
        two = " ".join(tokens[i : i + 2])
        key = two if i + 1 < len(tokens) and two in table else tokens[i] if tokens[i] in table else None
        if key is None:
            out.append((tokens[i], None))
            i += 1
            continue
        out.extend((w, key) for w in table[key].split())
        i += len(key.split())
    return out
