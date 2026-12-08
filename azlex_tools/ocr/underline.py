"""Find the words a session-law page prints underlined: the wording a bill ADDS.

In the 1978-82 and 1990-95 volumes the bill form prints added language in
ordinary lower case with a rule under it (the footer says "Changes or
additions in text are indicated by underline" in 1978-82, "Additions are
indicated by underline" in 1990-95); in the other bill-form years additions
are in capitals. Nothing in the OCR text shows an underline, so this pass
finds them on the page image, over the same hOCR words and binarised page
the strikeout pass uses (``azlex_tools.ocr.strikeout``).

An underline is a thin horizontal rule below the baseline: through the
descenders in 1981-82 and 1990-95 (about 0.3-0.45 x-height down), well below
them in 1978-79 (0.5-0.95 x-height down, just above the next line's capitals).
A strike runs through the x-height middle, so the two never share rows. A
word is underlined when, in some single row of the zone from 0.1 x-height
below its baseline down to the lesser of 1.0 x-height and a little above the
next line's capitals, one run of ink (gaps of up to 2 px bridged) covers most
of the word's width. Letters do not do that below the baseline: descenders
are a few columns wide and the baseline serifs lie above the zone, so only a
rule crosses the gaps between the letters. The footer and the running head
are left alone (the footer underlines its own word "underline").

The pass marks words only. It never changes the page text: added words are
part of the law, so the clean text keeps them, and the marks travel in a
separate list (see ``added_spans``).
"""

from __future__ import annotations

import math
import re
from typing import Any, cast

from azlex_tools.ocr.strikeout import _ALNUM, EDGE, Line
from azlex_tools.ocr.strikeout import _FOOTER as _STRIKE_FOOTER

VERSION = 1  # recorded in the sidecar as "underline"; bump when the test changes

ZONE_TOP = 0.12  # x-heights below the baseline where the zone starts (above it: letter bottoms, the flat foot of 2, L, E)
ZONE_BOTTOM = 1.05  # x-heights below the baseline where it ends ...
NEXT_CLEAR = 1.15  # ... or this many x-heights above the next line's baseline, whichever is higher
BRIDGE = 2  # px of gap bridged inside a rule (scans break thin rules)
COVER = 0.7  # share of the word's width one run in one row must cover
TRIM = 2  # px left out at each end of a word box (glyph overhang)
REACH = 40  # px a run is followed beyond the word on either side
MIN_RUN = 0.6  # x-heights; the covering run is at least this long (a lone letter's foot is shorter)
RULE_MAX = 8  # px; thickest rule followed down before looking under it
BELOW_GAP = 2  # px under the rule's lower edge where the row under it is read ...
BELOW_DARK = 0.2  # ... across the run (near the word) and must be at most this dark: under an underline lie only
# descender tails; under a strike, the letter bodies; under the tops of a line of capitals, their stems
NEAR = 0.25  # x-heights; a row this close under the baseline can be the letters' feet run together
NEAR_FILL = 0.93  # ... so there the word's columns must be this dark unbridged (feet leave 1-2 px gaps)

# The sessions whose bill form prints additions underlined. Every regular and special-session
# volume of these years carries the underline footer, and none of 1983-89 or 1996 on does
# (checked on the OCR cache, 2026-10-20); before 1978 there is no bill form.
UNDERLINE_YEARS = frozenset(range(1978, 1983)) | frozenset(range(1990, 1996))


def wants_underline(year: int) -> bool:
    return year in UNDERLINE_YEARS


# The footers of the underline years: "Changes or additions in text are indicated by underline;"
# (1978-82, even pages, which strikeout's footer pattern does not know) and "Additions are
# indicated by underline; deletions by strikeout" (1990-95). Each underlines the word "underline".
_FOOTER = re.compile(_STRIKE_FOOTER.pattern + r"|indicated\s+by\s+underline|additions\s+in\s+text", re.I)

_GAP = re.compile(rb"(?<=\x01)\x00{1,%d}(?=\x01)" % BRIDGE)
_RUN = re.compile(rb"\x01+")


def _runs(dark: bytes, width: int, y: int, x0: int, x1: int) -> list[tuple[int, int]]:
    seg = _GAP.sub(lambda m: b"\x01" * len(m.group()), dark[y * width + x0 : y * width + x1])
    return [(m.start() + x0, m.end() + x0) for m in _RUN.finditer(seg)]


def mark_underlined(dark: bytes, width: int, height: int, pars: list[list[Line]]) -> int:
    """Set ``added`` on the words the page prints underlined; returns how many."""
    lines = [ln for ls in pars for ln in ls if ln.words]
    if not lines:
        return 0
    top = min(lines, key=lambda ln: ln.y0)
    bottom = max(lines, key=lambda ln: ln.y1)
    n = 0
    for ln in lines:
        if (
            (ln is top and ln.y1 <= height * EDGE)
            or (ln is bottom and ln.y0 >= height * (1 - EDGE))
            or (ln.y0 >= height * (1 - EDGE) and _FOOTER.search(" ".join(w.text for w in ln.words)))
        ):
            continue
        xh = ln.xheight
        if xh < 6:
            continue
        cache: dict[int, list[tuple[int, int]]] = {}
        lx0, lx1 = max(0, ln.x0 - REACH), min(width, ln.x1 + REACH)
        below = [l2 for l2 in lines if l2 is not ln and l2.x0 < ln.x1 and l2.x1 > ln.x0]
        for w in ln.words:
            if not _ALNUM.search(w.text):
                continue
            x0, x1 = w.x + TRIM, w.x + w.w - TRIM
            if x1 - x0 < 4:  # a narrow box (Tesseract sometimes boxes an "a" 6 px wide): the whole box
                x0, x1 = w.x, w.x + w.w
                if x1 - x0 < 3:
                    continue
            mid = w.x + w.w // 2
            base = ln.baseline(mid)
            lo, hi = base + ZONE_TOP * xh, base + ZONE_BOTTOM * xh
            nxt = [l2.baseline(mid) for l2 in below if l2.x0 < w.x + w.w and l2.x1 > w.x and l2.baseline(mid) > base + 0.3 * xh]
            if nxt:
                hi = min(hi, min(nxt) - NEXT_CLEAR * xh)
            best = 0.0
            for y in range(max(0, math.ceil(lo)), min(height, int(hi) + 1)):
                if y not in cache:
                    cache[y] = _runs(dark, width, y, lx0, lx1)
                for a, b in cache[y]:
                    if b > x0 and a < x1 and b - a >= MIN_RUN * xh:
                        cov = (min(b, x1) - max(a, x0)) / (x1 - x0)
                        if (
                            cov >= COVER
                            and _below(dark, width, height, max(a, x0 - REACH), min(b, x1 + REACH), y) <= BELOW_DARK
                            and (y - base >= NEAR * xh or _row_dark(dark, width, y, x0, x1) >= NEAR_FILL)
                        ):
                            best = max(best, cov)
                if best >= COVER:
                    break
            cast(Any, w).ul_score = best  # for diagnostics
            if best >= COVER:
                w.added = True
                n += 1
    return n


def _row_dark(dark: bytes, width: int, y: int, x0: int, x1: int) -> float:
    return dark[y * width + x0 : y * width + x1].count(1) / max(1, x1 - x0)


def _below(dark: bytes, width: int, height: int, x0: int, x1: int, y: int) -> float:
    """Darkness of the row just under the rule through row y (the rule's thickness skipped):
    a rule under the letters has at most descender tails there, a strike through the letter
    bodies has the lower half of the x-height."""
    yy = y
    while yy + 1 < height and yy - y < RULE_MAX and _row_dark(dark, width, yy + 1, x0, x1) >= COVER:
        yy += 1
    yy += BELOW_GAP
    return _row_dark(dark, width, yy, x0, x1) if yy < height else 0.0
