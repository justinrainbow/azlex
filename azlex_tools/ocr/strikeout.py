"""Drop the words a session-law page prints struck through.

From the 1978 volumes on, Arizona Session Laws print each amended section
in bill form: new language in capitals, deleted language struck through
(the page footer says "deletions by strikeout"). Tesseract reads the struck
words as garbage ("Inspeeters—shall—prevent") that lands in the section
text, so the pass here finds them on the page image and removes them from
the page text, keeping what was removed in a sidecar for audit.

A strike line is a thin horizontal rule through the middle of the x-height.
Letters never produce that: a row at the x-height middle is at most about
half dark across a word, the dense rows (x-height top, baseline) lie at the
edges of the body, and nothing but a rule crosses the gaps between words.
So a word is struck when, in a narrow band around the x-height middle that
Tesseract's hOCR line geometry gives (baseline, x-height), some row is dark
across most of the word's width with ink a few pixels above and below it
(a rule through the letter bodies, not the x-height top or the baseline,
which the geometry sometimes lands on), in most 40-pixel chunks (a long
rule drifts a pixel or two), and either that darkness is high on average or
Tesseract itself was unsure of the word, and the dark row also crosses the
empty columns between the letters (aligned crossbars and bold faces darken
a row but leave the letter gaps empty); or when the rule visibly continues
into the space next to the word and the word shows some of it too. The
running head and the footer are left alone. Capitals get a stricter threshold because
aligned crossbars (THE) can darken a middle row; a one-letter token (A, e)
counts only on the rule running into the space beside it, since its own
crossbar fills the band; a token with no letter or digit (a dash) never; a
bare number, like a lone letter, only on the rule running on beside it (the
crossbar of a bold 4 juts past its stem into what looks like a gap, and a
struck list number does have the rule running on). The enacting clause
("Be it enacted") is never struck, nor is the "Sec." heading a section whose number is
not struck (version 9; a struck section has its number struck too).

Version 6 adds:

* the old number or letter of a renumbering: first on a line and followed by
  a clean list marker (``28: 19.``, ``B» C.``), or after "subsection" and
  followed by a lone capital (``subsection B= D``), is struck on any sign of
  the rule, since its position already says what it is;
* the gap-column test chunk by chunk on long tokens, where one row cannot
  follow a drifting or dotty rule;
* a word between two struck words, with the rule on both sides of it or a
  dark band row, is struck too (bold serif faces leave such holes);
* the footer ("deletions by strikeouts") is left alone wherever it sits in
  the bottom tenth, not only as the page's last line;
* a second pass for the struck lines Tesseract drops altogether (see
  ``recover_struck``): their words are added to the marked page only.

Version 7 adds:

* the footer is found on the page's last two lines or anywhere in its bottom
  quarter (from 2008 it starts at 0.78-0.90 of the height, and from 1996 its
  word "strikeout" is itself printed struck), and the top line is skipped only
  when it reads like a running head (2016-18 pages start with body text);
* on a line of capitals the rule is looked for at the lower-case x-height
  middle, and quote marks at a token's ends are left out of its chunks (a
  struck "E.A." among UPPER CASE insertions);
* a token the rule covers only in part ("20-537,—section—20-538,—section",
  "accounts" with a struck comma glued on) is split at the comma or dash where
  the rule starts, or left unstruck; the section numbers stay in the text;
* on a continuous-tone (8-bit) scan the light-grey rules one threshold drops
  are added back from a lighter mask (``add_faint_rules``);
* the second pass deletes a struck two-line box only when the words it reads
  there are the same, and marks an unmarked two-line box whose words it reads
  again instead of adding them twice;
* the page text is always built from the hOCR, so a page run again from its
  kept hOCR (``pNNNN.hocr.gz``) comes out as a fresh reading of it would.

Version 8 adds:

* a struck word read as a dash-joined run (``unless-watved-by-written-consent``: on the grey
  2016-19 scans Tesseract reads the rule as dashes between the words) is read again with
  the rule erased and replaced by the words read under it, struck (``reread_words``); the
  page text is unchanged, since both the old and the new reading are struck.

Version 9 adds:

* every run of struck words is read again the same way, and replaced by the words read under it
  when they are clearly more often statute words (``vocab_reread_words``): the rule through the
  x-height turns o into e, a into e and h into b ("pregram", "dehars", "ealendaryear"), so a
  struck word is read wrong far more often than a kept one. The words a page keeps never change.

The page comes in as 8-bit grayscale samples (PyMuPDF renders it) and is
binarised with Otsu's threshold; most scans are 1-bit originals, so the
threshold only undoes the resampling grey.
"""

from __future__ import annotations

import difflib
import html
import re
from dataclasses import dataclass, field
from typing import NamedTuple, cast

VERSION = 9  # recorded in the sidecar as "strikeouts"; bump when the test changes so pages are redone

CHUNK = 40  # px; a rule is judged chunk by chunk so a slight slope does not matter
BAND = 0.15  # half-height of the band around the x-height middle, as a fraction of x-height
DARK = 0.7  # a chunk is struck when some band row is at least this dark across it
DARK_CAPS = 0.9  # ... for a token of capitals only (aligned crossbars)
DARK_SINGLE = 0.85  # ... for a token one chunk wide, lacking the chunk vote
CHUNK_SHARE = 0.6  # share of chunks that must be struck
MEAN_DARK = 0.75  # a self-detected word also needs this mean chunk darkness ...
UNSURE = 70  # ... or a Tesseract confidence under this (struck words read badly)
GAP_DARK = 0.6  # a space next to a word is crossed by the rule when some band row is this dark
GAP_NEEDS = 0.5  # ... and the word itself must show at least this much in some chunk
INSIDE = 0.1  # the rows a few px above and below the rule must both carry this much ink: the rule
# runs through the body of the letters, whereas the x-height top and the baseline,
# where arcs and serifs align, have little on one side
SNAP = 4  # px; the x-height top and the baseline are looked for this far from where hOCR puts them
GAPCOLS = 4  # a word needs this many empty columns between its letters for the gap-column test ...
GAPCOL_DARK = 0.5  # ... and the rule must cross this share of them (a crossbar or a bold face never does)
EDGE = 0.1  # the first and last line of a page, within this share of its height, are the running
# head and the footer, never struck
HEAD_ZONE = 0.15  # a top line that reads like the running head is one down to this share of the height
HEAD_SHORT = 24  # characters; a top line this short is a running head too (OPENING MESSAGE, 2004 ELECTION RESULTS)
FOOT_ZONE = 0.75  # the footer is looked for on the last two lines and below this share of the height (from
# 2008 the pages have a deep bottom margin: the footer starts at 0.78-0.90)
GAP_MIN, GAP_MAX = 6, 120  # px; spaces considered for the gap test
GAP_TRIM = 3  # px left out of a space next to the word, where a glyph can overflow its box
GAP_THIN = 0.3  # a rule in a space is thin: at most this share of the columns may carry ink in the
# body rows outside the band (a glyph that Tesseract's box left out fills them)
MARKER_DARK = 0.75  # an old list number or letter where a renumbering puts one: struck at this darkness in a chunk
LONG = 4  # chunks; a token this long takes the gap-column test chunk by chunk
MIX_CLEAN = 2.0  # x-heights; a word is struck only in part when the part no rule crosses is this wide ...
MIX_RULE = 0.5  # ... and the rule crosses this many x-heights of gap columns in the other part ...
MIX_SHARE = 0.3  # ... which are at least this share of its columns
MIX_DROP = 4.0  # x-heights; with no comma or dash to split at, a struck word is left unstruck only when its
# uncovered part is this wide
MIX_EDGE = 3  # px; for a word found struck, this much of the rule inside it is enough (the comma glued to it)
MIX_GAPS = 0.9  # ... and holds this many empty letter gaps per x-height of its width ...
MIX_INKED = 0.6  # ... with at most this share of its gap columns inked
MIX_NEAR = 2.0  # characters; the comma or dash it is split at lies this close to where the rule ends
CAPS_XH = 1.2  # a line of capitals whose x-height is this much over the page's lower-case one is measured with that
HOLE_DARK = 0.85  # a word between two struck words is struck with the rule on both sides or a band row this dark
LIGHT = 220  # grey level; on a continuous-tone scan a rule is looked for on the pixels this dark or darker ...
FAINT_LEN = 2.0  # ... as row runs this many x-heights long ...
FAINT_OFF = 0.3  # ... whose rows this many x-heights above and below ...
FAINT_THICK = 0.8  # ... are inked along at most this share of the run


_CAPS = re.compile(r"[A-Z]")
_LOWER_OR_DIGIT = re.compile(r"[a-z0-9]")
_ALNUM = re.compile(r"[A-Za-z0-9]")
_ENACTING = re.compile(r"^\W*Be\s+it\s+enacted\b")
_SEC_HEAD = re.compile(r"^(?:Sec|See|Sce|Scc|Seo|Soc|Sex)[.,:;]?$")  # how "Sec." reads at the head of a section ...
_SEC_NUM = re.compile(r"^\d{1,3}[.,:]$")  # ... followed by its number
_FIGURES = re.compile(r"^\W*\d+\W*$")


@dataclass
class Word:
    x: int
    y: int
    w: int
    h: int
    text: str
    conf: int
    struck: bool = False
    split: tuple[int, str] | None = None  # a struck word the rule covers only in part: (cut, side struck, "L" or "R")
    added: bool = False  # printed underlined (see azlex_tools.ocr.underline)
    reread: bool = False  # read again by the second pass in place of a dash-joined first reading

    def pieces(self) -> list[tuple[str, bool, bool]]:
        """(text, struck, added) of the word, or of its two parts when the rule covers only one of
        them. An underlined word that is split keeps its struck part struck; its other part is the
        added one (a piece is never both)."""
        if not self.split:
            return [(self.text, self.struck, self.added and not self.struck)]
        cut, side = self.split
        left, right = self.text[:cut], self.text[cut:]
        return [(left, side == "L", self.added and side != "L"), (right, side == "R", self.added and side != "R")]


@dataclass
class Line:
    x0: int
    y0: int
    x1: int
    y1: int
    slope: float  # baseline: y = y1 + slope * (x - x0) + offset
    offset: float
    xheight: float
    words: list[Word] = field(default_factory=list)

    def baseline(self, x: int) -> float:
        return self.y1 + self.slope * (x - self.x0) + self.offset


# the attributes in either quote style and any order, a title's properties in any order and with any others beside
# them (``-c hocr_font_info=1`` adds ``x_font`` and ``x_fsize`` after ``x_wconf``): a stricter pattern read such a page
# as no words at all
_PAR = re.compile(r"<p\s[^>]*class=['\"]ocr_par['\"][^>]*>(.*?)</p>", re.S)
_LINE = re.compile(
    r"<span\s(?=[^>]*class=['\"]ocr_(?:line|header|caption|textfloat)['\"])[^>]*title=(['\"])(.*?)\1[^>]*>(.*?)</span>"
    r"\s*(?=<span\s[^>]*class=['\"]ocr_|$)",
    re.S,
)
# a word's own close, past the spans inside it (``-c hocr_char_boxes=1`` wraps each letter in an ocrx_cinfo span: the first
# inner close had made every word its first letter)
_WORD = re.compile(
    r"<span\s(?=[^>]*class=['\"]ocrx_word['\"])[^>]*title=(['\"])(.*?)\1[^>]*>((?:<span\b[^>]*>[^<]*</span>|<(?!/?span\b)[^>]*>|[^<])*)</span>",
    re.S,
)
_WCONF = re.compile(r"x_wconf (\d+)")
_BBOX = re.compile(r"bbox (\d+) (\d+) (\d+) (\d+)")
_BASELINE = re.compile(r"baseline ([-\d.]+) ([-\d.]+)")
_XSIZE = re.compile(r"x_size ([\d.]+)")
_XDESC = re.compile(r"x_descenders ([\d.]+)")
_XASC = re.compile(r"x_ascenders ([\d.]+)")


def parse_hocr(hocr: str) -> list[list[Line]]:
    """Paragraphs of lines of words, with each line's baseline and x-height, from Tesseract's hOCR."""
    pars = []
    for par in _PAR.finditer(hocr):
        lines = []
        for m in _LINE.finditer(par.group(1)):
            title = m.group(2)
            bb, bl, xs = _BBOX.search(title), _BASELINE.search(title), _XSIZE.search(title)
            if not bb:
                continue
            x0, y0, x1, y1 = map(int, bb.groups())
            slope, offset = map(float, bl.groups()) if bl else (0.0, 0.0)
            size = float(xs.group(1)) if xs else float(y1 - y0)
            desc = float(cast(re.Match[str], _XDESC.search(title)).group(1)) if _XDESC.search(title) else 0.0
            asc = float(cast(re.Match[str], _XASC.search(title)).group(1)) if _XASC.search(title) else 0.0
            xheight = size - desc - asc
            if xheight < 6:
                xheight = size * 0.5
            line = Line(x0, y0, x1, y1, slope, offset, xheight)
            for wm in _WORD.finditer(m.group(3)):
                wb, wc = _BBOX.search(wm.group(2)), _WCONF.search(wm.group(2))
                if not wb:
                    continue
                wx0, wy0, wx1, wy1 = map(int, wb.groups())
                conf = int(wc.group(1)) if wc else 0
                # a word holds no space: the layout between its letters' spans is not its text
                text = re.sub(r"\s+", "", html.unescape(re.sub(r"<[^>]+>", "", wm.group(3))))
                if text:
                    line.words.append(Word(wx0, wy0, wx1 - wx0, wy1 - wy0, text, conf))
            line.words.sort(key=lambda w: w.x)
            lines.append(line)
        pars.append(lines)
    return pars


def otsu_threshold(samples: bytes) -> int:
    """The grey level that best splits ink from paper; ink is every level at or under it."""
    hist = [samples.count(bytes([i])) for i in range(256)]
    total = sum(hist)
    sum_all = sum(i * h for i, h in enumerate(hist))
    sum_b = w_b = 0
    best, thr = 0.0, 128
    for i, h in enumerate(hist):
        w_b += h
        if w_b == 0:
            continue
        w_f = total - w_b
        if w_f == 0:
            break
        sum_b += i * h
        between = w_b * w_f * (sum_b / w_b - (sum_all - sum_b) / w_f) ** 2
        if between > best:
            best, thr = between, i
    return thr


def binarise(samples: bytes, thr: int | None = None) -> bytes:
    """One byte per pixel, 1 where the pixel is at or under the threshold (ink)."""
    thr = otsu_threshold(samples) if thr is None else thr
    return samples.translate(bytes([1 if i <= thr else 0 for i in range(256)]))


def add_faint_rules(dark: bytes, gray: bytes, width: int, height: int, xheight: float) -> bytes:
    """``dark`` with the light-grey horizontal rules of a continuous-tone scan added. One threshold for
    the whole page keeps the letters but drops a rule printed lighter than them (8-bit scans from 2017
    on), so the rules are looked for on a lighter mask (grey up to LIGHT): row runs at least
    FAINT_LEN x-heights long whose rows FAINT_OFF x-heights above and below are not inked along most
    of them (a rule is thin; grey table shading is not), and their pixels are added as ink."""
    light = gray.translate(bytes([1 if i <= LIGHT else 0 for i in range(256)]))
    minlen = max(20, round(FAINT_LEN * xheight))
    off = max(3, round(FAINT_OFF * xheight))
    run = re.compile(rb"\x01{%d,}" % minlen)
    out = bytearray(dark)
    for y in range(off, height - off):
        row = light[y * width : (y + 1) * width]
        if row.count(1) < minlen:
            continue
        for m in run.finditer(row):
            x0, x1 = m.span()
            above = light[(y - off) * width + x0 : (y - off) * width + x1].count(1)
            below = light[(y + off) * width + x0 : (y + off) * width + x1].count(1)
            if max(above, below) <= FAINT_THICK * (x1 - x0):
                out[y * width + x0 : y * width + x1] = b"\x01" * (x1 - x0)
    return bytes(out)


class _Page:
    def __init__(self, dark: bytes, width: int, height: int):
        self.d, self.w, self.h = dark, width, height

    def row_dark(self, x0: int, x1: int, y: int) -> float:
        if y < 0 or y >= self.h or x1 <= x0:
            return 0.0
        return self.d[y * self.w + x0 : y * self.w + x1].count(1) / (x1 - x0)

    def band_dark(self, x0: int, x1: int, y0: int, y1: int, inside: int = 0) -> float:
        """The darkest row between y0 and y1 across columns x0..x1, as a fraction. With
        ``inside``, only rows with ink ``inside`` px above and below them count (see INSIDE)."""
        x0, x1 = max(0, x0), min(self.w, x1)
        if x1 <= x0:
            return 0.0
        best = 0.0
        for y in range(max(0, y0), min(self.h, y1 + 1)):
            frac = self.row_dark(x0, x1, y)
            if frac > best and (
                not inside or min(self.row_dark(x0, x1, y - inside), self.row_dark(x0, x1, y + inside)) >= INSIDE
            ):
                best = frac
        return best

    def chunks(self, x: int, w: int, y0: int, y1: int, inside: int) -> list[float]:
        out = []
        for cx in range(x, x + w, CHUNK):
            cw = min(CHUNK, x + w - cx)
            if cw < 12:
                break
            out.append(self.band_dark(cx, cx + cw, y0, y1, inside))
        return out

    def rule_across(self, x0: int, x1: int, y0: int, y1: int, top: int, base: int) -> bool:
        """Whether a thin rule crosses columns x0..x1: some band row is GAP_DARK dark, and the
        body rows outside the band are mostly empty there (a glyph is dark in all of them)."""
        x0, x1 = max(0, x0), min(self.w, x1)
        if x1 - x0 < 3 or self.band_dark(x0, x1, y0, y1) < GAP_DARK:
            return False
        inked = bytearray(x1 - x0)
        for y in range(max(0, top + 2), min(self.h, base - 2)):
            if y0 <= y <= y1:
                continue
            seg = self.d[y * self.w + x0 : y * self.w + x1]
            if seg.count(1):
                inked = bytearray(a | b for a, b in zip(inked, seg))
        return sum(inked) / len(inked) <= GAP_THIN

    def rule_in_gaps(self, x: int, w: int, y0: int, y1: int, top: int, base: int) -> bool | None:
        """Whether the darkest band row runs through the empty columns between the word's
        letters. A column is a gap when it has no ink in the body rows outside the band
        (the top arcs and the baseline serifs are left out); a rule darkens such columns,
        a crossbar or a bold face never does. None when the word has too few gaps to tell."""
        x0, x1 = max(0, x), min(self.w, x + w)
        if x1 - x0 < 2:
            return None
        rows = [y for y in range(top + 2, base - 2) if not y0 <= y <= y1 and 0 <= y < self.h]
        if len(rows) < 2:
            return None
        inked = bytearray(x1 - x0)
        for y in rows:
            seg = self.d[y * self.w + x0 : y * self.w + x1]
            if seg.count(1):
                inked = bytearray(a | b for a, b in zip(inked, seg))
        gaps = [i for i, v in enumerate(inked) if not v]
        if len(gaps) < GAPCOLS:
            return None
        best = 0.0
        for y in range(max(0, y0), min(self.h, y1 + 1)):
            seg = self.d[y * self.w + x0 : y * self.w + x1]
            best = max(best, sum(seg[i] for i in gaps) / len(gaps))
        return best >= GAPCOL_DARK


def _body(line: Line, word: Word, profile: dict[int, float] | None = None) -> tuple[int, int]:
    """(x-height top, baseline) rows at this word. hOCR's baseline and x-height are a fit and
    can sit a few pixels off, enough to land the band on the x-height top, where the arcs of
    a, n and d align into a dark row; so with the line's row ``profile`` both rows are
    snapped to the darkest row within SNAP px."""
    base = line.baseline(word.x + word.w // 2)
    top = base - line.xheight
    if profile:

        def snap(y: float) -> float:
            rows = [r for r in range(int(y) - SNAP, int(y) + SNAP + 1) if r in profile]
            return max(rows, key=profile.__getitem__) if rows else y

        top2, base2 = snap(top), snap(base)
        if base2 - top2 >= 6:
            top, base = top2, base2
    return int(top), int(base)


def _band(line: Line, word: Word, profile: dict[int, float] | None = None) -> tuple[int, int]:
    """The rows around the x-height middle at this word."""
    return _band_of(*_body(line, word, profile))


def _band_of(top: int, base: int) -> tuple[int, int]:
    mid = (top + base) / 2
    half = BAND * (base - top)
    return int(mid - half), int(mid + half)


def _lower_body(page: _Page, lines: list[Line]) -> int:
    """The page's x-height in px as the body rows found on its lines of lower-case text show it."""
    hs = []
    for line in lines:
        if len(line.words) >= 3 and not _heading(line.words):
            profile = {y: page.row_dark(line.x0, line.x1, y) for y in range(line.y0 - SNAP, line.y1 + SNAP + 1)}
            hs.append(_median([b - t for t, b in (_body(line, w, profile) for w in line.words)]))
    return round(_median(hs))


_MARKER = re.compile(r"^(?:\d{1,3}|[A-Za-z])\.$")  # a clean list marker: 12. or B.
_OLD_MARKER = re.compile(r"^[\W\d_]*[A-Za-z]?[\W\d_]*$")  # how a struck old marker reads: 28: B= +9. 6~
_FOOTER = re.compile(
    r"deletions\s+\S?[yv]\b|indicated\s+by\s+(?:CAPITALS|UPPER|underline)|Additions\s+are\s+indicated"
    r"|additions\s+in\s+text",
    re.I,
)  # OCR varies: "deletions hy strikeeut", "deletions by 6teikeoute" (not "deletions of")
_RUNNING_HEAD = re.compile(r"SESSION|LEGISLATURE|MEMORIALS|RESOLUTIONS|RESULTS|MESSAGE|\bCh\s*[.,]\s*\d|^\W*\d+\W*$")
_SUBSECTION = re.compile(r"^subsections?$", re.I)
_NEW_LETTER = re.compile(r"^[A-Z][.,;:]?$")


def _heading(ws: list[Word]) -> bool:
    """A line of capitals and figures only (CHAPTER 344, SENATE BILL 1001)."""
    alpha = [w.text for w in ws if re.search(r"[A-Za-z]", w.text)]
    return bool(alpha) and not any(re.search(r"[a-z]", t) for t in alpha)


def _old_marker(ws: list[Word], i: int) -> bool:
    """Whether word ``i`` sits where a bill strikes an old number or letter and prints the new one
    beside it: first on the line and followed by a clean list marker of the same kind (``28: 19.``,
    ``B» C.``), or after "subsection" and followed by a lone capital (``subsection B= D``), and
    not itself read cleanly as what such a place also holds unstruck ("A. 1.", "subsections A, B")."""
    w = ws[i]
    if not _ALNUM.search(w.text) or not _OLD_MARKER.match(w.text) or i + 1 >= len(ws):
        return False
    if i == 0:
        nxt = ws[1].text
        if len(w.text) > 4 or not _MARKER.match(nxt):
            return False
        if _MARKER.match(w.text) and w.text[0].isdigit() != nxt[0].isdigit():
            return False  # "A. 1." or "1. A.": a subsection and its first paragraph
        return True
    return (
        len(w.text) <= 3
        and not _NEW_LETTER.match(w.text)
        and bool(_SUBSECTION.match(ws[i - 1].text))
        and bool(_NEW_LETTER.match(ws[i + 1].text))
    )


_QUOTES = "\"'“”‘’()[]"


def _inner(w: Word) -> tuple[int, int]:
    """(x, width) of the word without the quote marks and brackets at its ends, at an even share
    of the box per character: a rule through "EA" leaves the quotes' columns empty, and in a short
    token those columns are a whole chunk."""
    t = w.text
    lead = len(t) - len(t.lstrip(_QUOTES))
    trail = len(t) - len(t.rstrip(_QUOTES))
    if not lead and not trail or lead + trail >= len(t):
        return w.x, w.w
    per = w.w / len(t)
    return w.x + round(lead * per), w.w - round((lead + trail) * per)


def _gaps_per_chunk(page: _Page, w: Word, band: tuple[int, int], body: tuple[int, int]) -> bool | None:
    """The gap-column test chunk by chunk, each at its own darkest band row: a long rule drifts
    and a dotty one breaks, so no single row crosses the gaps of a long token. None when no
    chunk has enough gaps to tell."""
    votes = []
    for cx in range(w.x, w.x + w.w, CHUNK):
        cw = min(CHUNK, w.x + w.w - cx)
        if cw < 12:
            break
        v = page.rule_in_gaps(cx, cw, *band, *body)
        if v is not None:
            votes.append(v)
    return sum(votes) / len(votes) >= CHUNK_SHARE if votes else None


def _edge_lines(lines: list[Line], height: int) -> set[int]:
    """ids of the lines that are never struck: the running head (the top line, when it reads like one:
    a session, legislature or chapter, or a page number, in the top HEAD_ZONE, or a short line in the
    top EDGE); the footer ("Additions are indicated by UPPER CASE; deletions by strikeout", its last
    word itself printed struck from 1996 on) on the page's last two lines or anywhere below FOOT_ZONE;
    and the lowest line in the bottom EDGE (a binder's line can sit below the footer)."""
    if not lines:
        return set()
    text = {id(ln): " ".join(w.text for w in ln.words) for ln in lines}
    top = min(lines, key=lambda ln: ln.y0)
    by_bottom = sorted(lines, key=lambda ln: ln.y1)
    out = set()
    if (top.y1 <= height * HEAD_ZONE and _RUNNING_HEAD.search(text[id(top)])) or (
        top.y1 <= height * EDGE and len(text[id(top)]) <= HEAD_SHORT
    ):
        out.add(id(top))  # a page whose body starts at the top edge has no running head (2016-18)
    if by_bottom[-1].y0 >= height * (1 - EDGE):
        out.add(id(by_bottom[-1]))
    low = {id(ln) for ln in by_bottom[-2:]}
    out |= {id(ln) for ln in lines if (ln.y0 >= height * FOOT_ZONE or id(ln) in low) and _FOOTER.search(text[id(ln)])}
    return out


def mark_struck(dark: bytes, width: int, height: int, pars: list[list[Line]]) -> int:
    """Set ``struck`` on the words the page prints struck through; returns how many."""
    page = _Page(dark, width, height)
    n = 0
    all_lines = [line for lines in pars for line in lines if line.words]
    edge = _edge_lines(all_lines, height)
    xb = _lower_body(page, all_lines)
    for lines in pars:
        for line in lines:
            if id(line) in edge:
                continue  # the running head or the footer (a binder's line can sit below the footer)
            ws = line.words
            if _ENACTING.match(" ".join(w.text for w in ws)):
                continue  # "Be it enacted": the B's middle bar juts into the gap beside it, and the clause is never struck
            heading = _heading(ws)
            profile = {y: page.row_dark(line.x0, line.x1, y) for y in range(line.y0 - SNAP, line.y1 + SNAP + 1)}
            bodies = [_body(line, w, profile) for w in ws]
            bands = [_band(line, w, profile) for w in ws]
            xh = line.xheight
            if heading and xb:
                # on a line of capitals the body found is the cap height, but the rule runs through the middle
                # of the lower-case x-height there too (a struck "E.A." among UPPER CASE insertions)
                bodies = [(b - xb, b) if b - t > CAPS_XH * xb else (t, b) for t, b in bodies]
                bands = [_band_of(*body) for body in bodies]
                xh = min(xh, xb)
            gap = [False] * len(ws)
            gap_l = [False] * len(ws)
            gap_r = [False] * len(ws)
            for i in range(len(ws) - 1):
                a, b = ws[i], ws[i + 1]
                gx0, gx1 = a.x + a.w, b.x
                if not GAP_MIN <= gx1 - gx0 <= GAP_MAX:
                    continue
                mid = (gx0 + gx1) // 2
                if page.rule_across(gx0 + GAP_TRIM, mid, *bands[i], *bodies[i]):
                    gap[i] = gap_r[i] = True
                if page.rule_across(mid, gx1 - GAP_TRIM, *bands[i + 1], *bodies[i + 1]):
                    gap[i + 1] = gap_l[i + 1] = True
            inside = max(3, round(xh * 0.2))
            frs = []
            for i, w in enumerate(ws):
                alnum = len(_ALNUM.findall(w.text))
                fr = page.chunks(*_inner(w), *bands[i], inside)
                frs.append(fr)
                if (
                    not heading
                    and _old_marker(ws, i)
                    and (max(fr, default=0.0) >= MARKER_DARK or gap[i] or page.rule_in_gaps(w.x, w.w, *bands[i], *bodies[i]))
                ):
                    w.struck = True  # the position says what it is; any sign of the rule will do
                    n += 1
                    continue
                if alnum == 0:  # a dash or rule is itself a horizontal stroke
                    continue
                caps = len(_CAPS.findall(w.text)) >= 2 and not _LOWER_OR_DIGIT.search(w.text)
                thr = DARK_CAPS if caps else DARK
                if alnum == 1:  # a lone A, e or H is a crossbar wide: only the rule running on past it tells
                    own = False
                elif len(fr) >= 2:
                    voted = sum(f >= thr for f in fr) / len(fr) >= CHUNK_SHARE
                    own = voted and (sum(fr) / len(fr) >= MEAN_DARK or w.conf < UNSURE)
                elif fr:
                    own = fr[0] >= max(thr, DARK_SINGLE)
                else:
                    own = False
                if _FIGURES.match(w.text):
                    own = False  # a bare number: only the rule running on beside it tells (CHAPTER 344 is bold, not struck)
                if own:
                    ingaps = (
                        _gaps_per_chunk(page, w, bands[i], bodies[i])
                        if len(fr) >= LONG
                        else page.rule_in_gaps(w.x, w.w, *bands[i], *bodies[i])
                    )
                    if ingaps is False:
                        own = False  # dark rows, but nothing crosses the gaps between the letters: a crossbar or bold face
                w.struck = own or (gap[i] and (alnum < 2 or max(fr, default=0.0) >= GAP_NEEDS))
                n += w.struck
            for i in range(1, len(ws) - 1):  # a hole in a struck run
                w = ws[i]
                if w.struck or not (ws[i - 1].struck and ws[i + 1].struck) or not _ALNUM.search(w.text):
                    continue
                if (gap_l[i] and gap_r[i]) or max(frs[i], default=0.0) >= HOLE_DARK:
                    w.struck = True
                    n += 1
            n += _mixed(page, ws, bands, bodies, gap_l, gap_r)
            n -= _section_head(ws)
    return n


def _section_head(ws: list[Word]) -> bool:
    """Unstrike the "Sec." heading a section whose number is not struck (a struck section has its number struck
    too; the S's middle stroke and the e's bar can line up into a dark band row); True when it was struck."""
    if len(ws) >= 2 and ws[0].struck and _SEC_HEAD.match(ws[0].text) and _SEC_NUM.match(ws[1].text) and not ws[1].struck:
        ws[0].struck, ws[0].split = False, None
        return True
    return False


def _columns(page: _Page, x0: int, x1: int, band: tuple[int, int], body: tuple[int, int]) -> str:
    """Each column of x0..x1 as G (a glyph: ink in the body rows outside the band), R (no glyph, and the
    rule's row, the darkest band row of the column's chunk, or a row next to it is inked) or . (neither:
    a gap between letters that no rule crosses)."""
    rows = [y for y in range(body[0] + 2, body[1] - 2) if not band[0] <= y <= band[1] and 0 <= y < page.h]
    out = []
    for cx in range(x0, x1, CHUNK):
        cw = min(CHUNK, x1 - cx)
        r = max(range(band[0], band[1] + 1), key=lambda y: page.row_dark(cx, cx + cw, y))
        for x in range(cx, cx + cw):
            if any(page.d[y * page.w + x] for y in rows):
                out.append("G")
            elif any(0 <= y < page.h and page.d[y * page.w + x] for y in (r - 1, r, r + 1)):
                out.append("R")
            else:
                out.append(".")
    return "".join(out)


_CUT = ",;:.—–-"
_DOTS = re.compile(r"\.{2,}")


def _part_struck(page: _Page, w: Word, band: tuple[int, int], body: tuple[int, int], rule: int) -> tuple[str, int] | None:
    """Where a rule starts or ends inside the word: ("R", x) when it covers only the columns right of x,
    ("L", x) only those left of it; None when it covers the whole word or none of it. The covered part
    has no empty gap between letters and ``rule`` gap columns inked or more; the uncovered part, two
    x-heights wide or more, an empty gap at nearly every letter."""
    xh = body[1] - body[0]
    x0, x1 = max(0, w.x), min(page.w, w.x + w.w)
    if x1 - x0 < 2 * xh:
        return None
    cols = _columns(page, x0, x1, band, body)
    lead, trail = len(cols) - len(cols.lstrip(".")), len(cols) - len(cols.rstrip("."))
    core = cols[lead : len(cols) - trail]  # the box's empty margins (and a period at the baseline) left out
    runs = [m.span() for m in _DOTS.finditer(core)]
    if len(runs) < 3:
        return None
    best = None
    for side, struck, clean in (("R", core[runs[-1][1] :], core[: runs[-1][1]]), ("L", core[: runs[0][0]], core[runs[0][0] :])):
        if len(clean) < MIX_CLEAN * xh or struck.count("R") < rule or struck.count("R") < MIX_SHARE * len(struck):
            continue
        # uncovered: an empty gap at nearly every letter, few gap columns inked (a crossbar, a hyphen); a rule
        # with breaks leaves only a few empty gaps in a long struck word
        gaps = clean.count(".") + clean.count("R")
        if len(runs) < MIX_GAPS * len(clean) / xh or clean.count("R") > MIX_INKED * gaps:
            continue
        x = x0 + lead + (runs[-1][1] if side == "R" else runs[0][0])
        if best is None or struck.count("R") > best[2]:
            best = (side, x, struck.count("R"))
    return best[:2] if best else None


def _cut(w: Word, side: str, x: int) -> int | None:
    """The character index to split the word at, for a rule edge at column x: a comma, semicolon, colon,
    period or dash near where x falls at an even share of the box per character (the mark goes with the
    struck part). None when there is none there."""
    t = w.text
    est = (x - w.x) / max(1, w.w) * len(t)
    cuts = [k if side == "R" else k + 1 for k, ch in enumerate(t) if ch in _CUT]
    # a dash or period can be the rule itself read between two struck words ("school-or"): cut there only
    # when the kept part is a word of three letters or more
    cuts = [
        c
        for c in cuts
        if 0 < c < len(t)
        and abs(c - est) <= MIX_NEAR
        and len(_ALNUM.findall(t[:c] if side == "R" else t[c:])) >= (1 if t[c - 1 if side == "L" else c] in ",;:" else 3)
    ]
    return min(cuts, key=lambda c: (abs(c - est), t[c - 1 if side == "L" else c] in "-.")) if cuts else None


def _mixed(page: _Page, ws: list[Word], bands, bodies, gap_l: list[bool], gap_r: list[bool]) -> int:
    """Words the rule covers only in part: a struck one is split where the rule starts or ends at a comma,
    semicolon or dash ("20-537,—section—20-538,—section": 20-537 is kept) or, with no such mark there, left
    unstruck ("accounts" with the rule beginning at the comma glued to it); an unstruck one whose rule runs
    on into the space or struck word beside its covered part is split the same way. Returns
    the change in the number of struck words."""
    dn = 0
    for i, w in enumerate(ws):
        if len(w.text) < 3 or not _ALNUM.search(w.text):
            continue
        if not w.struck and not (gap_l[i] or gap_r[i] or (i > 0 and ws[i - 1].struck) or (i + 1 < len(ws) and ws[i + 1].struck)):
            continue  # no rule beside it: nothing to split off
        xh = bodies[i][1] - bodies[i][0]
        part = _part_struck(page, w, bands[i], bodies[i], MIX_EDGE if w.struck else MIX_RULE * xh)
        if part is None:
            continue
        side, x = part
        cut = _cut(w, side, x)
        if w.struck:
            if cut is None:
                if (x - w.x if side == "R" else w.x + w.w - x) < MIX_DROP * xh:
                    continue  # a short uncovered part may be a faint stretch of the rule: keep the word struck
                w.struck = False
                dn -= 1
            else:
                w.split = (cut, side)
        elif (
            cut is not None
            and _ALNUM.search(w.text[cut:] if side == "R" else w.text[:cut])
            and (
                (side == "R" and (gap_r[i] or (i + 1 < len(ws) and ws[i + 1].struck)))
                or (side == "L" and (gap_l[i] or (i > 0 and ws[i - 1].struck)))
            )
        ):
            w.struck, w.split = True, (cut, side)
            dn += 1
    return dn


def page_text(pars: list[list[Line]], struck: bool = False) -> str:
    """The page as Tesseract's txt output lays it out (paragraphs blank-line separated),
    from the words that are not struck (``struck=True``: only the struck ones). A line
    with nothing left is dropped."""
    out = []
    for lines in pars:
        kept = []
        for line in lines:
            words = [t for w in line.words for t, s, _ in w.pieces() if s == struck and (not s or _ALNUM.search(t))]
            if words:
                kept.append(" ".join(words))
        if kept:
            out.append("\n".join(kept))
    return "\n\n".join(out) + "\n" if out else ""


def marked_text(pars: list[list[Line]]) -> str:
    """The whole page with each run of struck words on a line wrapped as ``~~deleted~~``,
    where the bill struck it: what the act removed, in place, beside what it kept. Words the
    underline pass marked as added (``azlex_tools.ocr.underline``) are wrapped as ``++added++``;
    they stay in the page text."""
    out = []
    for lines in pars:
        kept = []
        for line in lines:
            parts, run, add = [], [], []

            def end_run():
                if run and _ALNUM.search(" ".join(run)):  # a struck comma on its own is just left out
                    parts.append("~~" + " ".join(run) + "~~")
                run.clear()

            def end_add():
                if add:
                    parts.append("++" + " ".join(add) + "++")
                add.clear()

            for t, s, a in (p for w in line.words for p in w.pieces()):
                if s:
                    end_add()
                    run.append(t)
                    continue
                end_run()
                if a:
                    add.append(t)
                    continue
                end_add()
                parts.append(t)
            end_run()
            end_add()
            if parts:
                kept.append(" ".join(parts))
        if kept:
            out.append("\n".join(kept))
    return "\n\n".join(out) + "\n" if out else ""


class PageMarks(NamedTuple):
    text: str  # the page text without the struck words (the added ones kept)
    struck: int  # words the first pass struck
    struck_text: str
    marked: str  # the page with ~~struck~~ and ++added++ runs in place ("" when neither)
    recovered: int  # struck words the second pass read again
    added: int  # words printed underlined (0 unless ``underline``)
    reread: int = 0  # first-pass words of struck runs with a dash-joined reading the second pass replaced
    vocab: int = 0  # first-pass words of other struck runs it replaced, reading more as statute words


HOCR_CHECK_WORDS = 3  # words in Tesseract's text above which an hOCR with none is unread, not a blank page


class HocrUnread(ValueError):
    """The hOCR held no words Tesseract's text has: a format the parser does not read."""


def mark_page(
    gray: bytes,
    width: int,
    height: int,
    hocr: str,
    text: str,
    *,
    recover: bool = True,
    underline: bool = False,
    tessdata_dir=None,
    lang: str = "eng",
    ocr=None,
    gray8: bool = False,
) -> PageMarks:
    """:func:`remove_strikeouts`, and with ``underline`` (volumes whose footer says additions are
    underlined) the words printed underlined marked ``++added++`` in the marked page.

    A word both struck and underlined is taken as underlined: a bill never strikes the wording
    it adds, and the strike test can fire on an underlined word (the rule darkens its gaps). A
    word the rule covers only in part (``Word.split``) keeps its struck part; its other part is
    the added one. The page text is built from the hOCR as :func:`remove_strikeouts` builds it; the
    underline pass never cuts it, it only gets such words back. ``text`` (Tesseract's own reading of the
    page, where known) is the check on the hOCR: words there and none in the hOCR raise :class:`HocrUnread`
    rather than give an empty page."""
    from azlex_tools.ocr.underline import mark_underlined

    pars = parse_hocr(hocr)
    # the hOCR's letters against the text's: a format read short (no words, or each word cut to a letter) is refused
    read = sum(len(w.text) for ls in pars for ln in ls for w in ln.words)
    printed = len(re.sub(r"\s", "", text))
    if len(text.split()) >= HOCR_CHECK_WORDS and read < printed / 2:
        raise HocrUnread(f"the hOCR gives {read} letters; Tesseract's text has {printed}")
    dark = binarise(gray)
    if gray8:
        xh = _median([ln.xheight for ls in pars for ln in ls if len(ln.words) >= 3])
        if xh >= 6:
            dark = add_faint_rules(dark, gray, width, height, xh)
    mark_struck(dark, width, height, pars)
    added = 0
    if underline:
        added = mark_underlined(dark, width, height, pars)
        prefer_added(pars)
    if recover:
        ocr = ocr or (lambda png: _run_tesseract_hocr(png, tessdata_dir, lang))
        first = {id(w) for ls in pars for ln in ls for w in ln.words}
        got = recover_struck(dark, width, height, pars, ocr)
        for ls in pars:  # the second pass marks an unmarked two-line box it reads again: never a section's "Sec."
            for ln in ls:
                if ln.words and id(ln.words[0]) in first:
                    _section_head(ln.words)
    else:
        got = Recovered(0, 0, 0)
    rec = got.added
    # recovered words are all struck; a replaced first reading counts once, as the first pass found it
    n = sum(w.struck for ls in pars for ln in ls for w in ln.words) - rec - got.read + got.reread + got.vocab
    clean = page_text(pars)
    if not (n or rec or added):
        return PageMarks(clean, 0, "", "", 0, 0)
    return PageMarks(
        clean, n, page_text(pars, struck=True) if (n or rec) else "", marked_text(pars), rec, added, got.reread, got.vocab
    )


def prefer_added(pars: list[list[Line]]) -> int:
    """Unstrike the words that are also underlined; returns how many. A word struck only in part
    (``Word.split``) stays as it is: its struck part is struck, its other part added."""
    n = 0
    for ls in pars:
        for ln in ls:
            for w in ln.words:
                if w.added and w.struck and not w.split:
                    w.struck = False
                    n += 1
    return n


def _wrap_added(text: str, pars: list[list[Line]]) -> str:
    """``text`` (Tesseract's own reading) with the added words wrapped as ``++added++``. Since
    strikeout version 7 :func:`mark_page` builds the page text from the hOCR and marks it with
    :func:`marked_text`, so this is only for a text that does not come from the hOCR. hOCR orders a line's words by position and Tesseract's
    text sometimes does not, so the words are matched token by token, not assumed equal."""
    import difflib

    words = [w for ls in pars for ln in ls for w in ln.words]
    spans = [m.span() for m in re.finditer(r"\S+", text)]
    toks = [text[a:b] for a, b in spans]
    flag = [False] * len(toks)
    sm = difflib.SequenceMatcher(None, [w.text for w in words], toks, autojunk=False)
    for a, b, k in sm.get_matching_blocks():
        for i in range(k):
            flag[b + i] = words[a + i].added
    out, last, open_ = [], 0, False
    for i, (a, b) in enumerate(spans):
        if flag[i] and not open_:
            out.append(text[last:a] + "++")
            last, open_ = a, True
        if open_ and not (i + 1 < len(spans) and flag[i + 1] and "\n" not in text[b : spans[i + 1][0]]):
            out.append(text[last:b] + "++")
            last, open_ = b, False
    out.append(text[last:])
    return "".join(out)


def remove_strikeouts(
    gray: bytes,
    width: int,
    height: int,
    hocr: str,
    text: str,
    *,
    recover: bool = True,
    tessdata_dir=None,
    lang: str = "eng",
    ocr=None,
    gray8: bool = False,
) -> tuple[str, int, str, str, int]:
    """(page text without the struck words, how many were struck, the struck text, the page
    with the struck words marked in place, how many struck words the second pass added).

    The page text is always built from the hOCR (``page_text``), struck words or not, so a page run
    again from its kept hOCR comes out exactly as a fresh reading with the same hOCR; ``text``
    (Tesseract's own txt output) is not used. ``gray8`` says the page is a continuous-tone scan,
    whose light-grey rules are looked for too (``add_faint_rules``). With ``recover`` the second
    pass reads the struck lines Tesseract dropped again (with ``lang`` and the model in
    ``tessdata_dir``; ``ocr``, a callable from PNG bytes to hOCR, replaces Tesseract in tests) and
    adds them to the struck and the marked text; where it finds a word of its own in an unmarked
    first-reading box spanning two lines, it marks that box, which then leaves the page text too."""
    m = mark_page(gray, width, height, hocr, text, recover=recover, tessdata_dir=tessdata_dir, lang=lang, ocr=ocr, gray8=gray8)
    return m.text, m.struck, m.struck_text, m.marked, m.recovered


# ---------------------------------------------------------------------------
# Second pass: the words Tesseract dropped because a rule runs through them.
#
# Tesseract leaves out most fully struck lines (whole deleted paragraphs), so the
# first pass never sees them. The second pass finds the long horizontal rules on
# the page, erases them (keeping the letter strokes that cross them), reads just
# those strips again with the page's model, and adds every word it reads there
# that a rule crosses at its x-height middle and that the first reading does not
# already hold. Those words are only ever added as struck, so they never reach the
# page text; the one way the second pass changes the page text is by marking an
# unmarked first reading of a word it reads again (a box spanning two lines).
# A struck word the first pass read as a dash-joined run is read again the same way
# and replaced by the words under it (version 8).

RULE_LEN = 2.5  # x-heights; a rule is a row run of ink at least this long ...
RULE_FILL = 0.8  # ... with this share of it inked (a dotty rule has small breaks) ...
RULE_CLOSE = 3  # ... once breaks up to this many px are bridged
RULE_THICK = 0.35  # x-heights; a column's ink run through a rule no taller than this is the rule alone
REC_MIN_LEN = 4.0  # x-heights; shorter rules are left to the first pass
REC_BODY = 0.03  # a rule through letter bodies has at least this share of ink a little above and below it
# (a rule between lines, an underline or a table rule has none on one side)
REC_ABOVE, REC_BELOW = 1.15, 1.0  # x-heights of page read above and below a rule
REC_COVER = 0.5  # a word read again is struck when a rule runs under this share of its width
REC_OVERLAP = 0.3  # ... and new when no word of the first reading covers this share of it
REC_SAME = 0.6  # a strip word and a first-reading box are the same word when their readings are this alike
REC_TALL = 2.2  # x-heights; a taller first-reading box is junk spanning two lines, not a reading of the word
REREAD_COVER = 0.6  # a run of struck words is replaced when the words read under it span this share of it ...
REREAD_GAP = 2.5  # ... leave no stretch of it this many x-heights wide unread (a word or two the strip lost) ...
REREAD_SAME = 0.5  # ... read this much alike (letters and digits only) and either hold fewer dash joins and score
# no lower as statute words (a run with a dash-joined reading) or score this many letters more:
REREAD_GAIN = 4  # one short word fixed ("ef" to "of") or a longer one in part
REREAD_TALL = 3.0  # x-heights; a struck box up to this tall is one line (brackets and descenders make it
# taller than REC_TALL); a box spanning two is at least the line pitch and a line taller
REREAD_LINE = 0.75  # x-heights; a word read again replaces one only when its baseline is this close to that line's
REREAD_FREE = 7  # from this version on, a page with no struck run in its marked page is what VERSION gives (ocr.py)
VOCAB = "statute_words.txt.gz"  # lower-case words seen 3+ times in the compiled statutes (clean digital text)
_DASHED = re.compile(r"[^\W_][-—–]+[^\W_]+[-—–]+[^\W_]")  # two dash joins between letters or digits
_WORDISH = re.compile(r"[A-Za-z]{2}")  # ... and some letters: "33-531-61" is a section number read so, not words
_JOIN = re.compile(r"(?<=[^\W_])[-—–]+(?=[^\W_])")
_TO_GRAY = bytes([255, 0] + [0] * 254)  # binarised ink (1) to black, paper (0) to white


@dataclass
class Rule:
    y0: int
    y1: int
    x0: int
    x1: int
    rows: list[tuple[int, int, int]] = field(default_factory=list)  # (y, x0, x1) row runs

    @property
    def y(self) -> float:
        return sum(r[0] * (r[2] - r[1]) for r in self.rows) / max(1, sum(r[2] - r[1] for r in self.rows))


def find_rules(dark: bytes, width: int, height: int, xheight: float) -> list[Rule]:
    """Horizontal rules: row runs of ink at least RULE_LEN x-heights long (small breaks bridged),
    joined across neighbouring rows into one rule each, so a drifting rule stays one."""
    minlen = max(30, int(RULE_LEN * xheight))
    gap = re.compile(rb"(?<=\x01)\x00{1,%d}(?=\x01)" % RULE_CLOSE)
    run = re.compile(rb"\x01{%d,}" % minlen)
    segs = []
    for y in range(height):
        row = dark[y * width : (y + 1) * width]
        if row.count(1) < minlen * RULE_FILL:
            continue
        closed = gap.sub(lambda m: b"\x01" * len(m.group()), row)
        for m in run.finditer(closed):
            x0, x1 = m.span()
            if row[x0:x1].count(1) >= RULE_FILL * (x1 - x0):
                segs.append((y, x0, x1))
    rules: list[Rule] = []
    open_: list[Rule] = []
    for y, x0, x1 in segs:
        open_ = [r for r in open_ if y - r.y1 <= 2]
        hits = [r for r in open_ if x0 < r.x1 and x1 > r.x0]
        if not hits:
            hit = Rule(y, y, x0, x1)
            rules.append(hit)
            open_.append(hit)
        else:
            hit = hits[0]
            for other in hits[1:]:  # the segment joins two pieces of one rule
                hit.rows += other.rows
                hit.y0, hit.x0, hit.x1 = min(hit.y0, other.y0), min(hit.x0, other.x0), max(hit.x1, other.x1)
                rules.remove(other)
                open_.remove(other)
        hit.y1, hit.x0, hit.x1 = max(hit.y1, y), min(hit.x0, x0), max(hit.x1, x1)
        hit.rows.append((y, x0, x1))
    return rules


def erase_rules(dark: bytes, width: int, height: int, rules: list[Rule], thick: int) -> bytearray:
    """``dark`` with the rule pixels cleared: in each column a rule crosses, the ink run through
    the rule is cleared when it is no taller than ``thick`` (the rule alone); a taller run is a
    letter stroke crossing the rule and stays."""
    out = bytearray(dark)
    for r in rules:
        for y, x0, x1 in r.rows:
            for x in range(x0, x1):
                if not out[y * width + x]:
                    continue
                a = y
                while a > 0 and dark[(a - 1) * width + x]:
                    a -= 1
                b = y
                while b < height - 1 and dark[(b + 1) * width + x]:
                    b += 1
                if b - a + 1 <= thick:
                    for yy in range(a, b + 1):
                        out[yy * width + x] = 0
    return out


def _median(xs: list[float]) -> float:
    xs = sorted(xs)
    return xs[len(xs) // 2] if xs else 0.0


def _run_tesseract_hocr(png: bytes, tessdata_dir, lang: str = "eng") -> str:
    from azlex_tools.ocr.ocr import run_tesseract

    return cast("tuple[str, float | None, str, str]", run_tesseract(png, lang, 3, tessdata_dir, hocr=True))[3]


class Recovered(NamedTuple):
    added: int  # struck words the first reading dropped, added
    reread: int  # first-pass words of runs with a dash-joined struck reading replaced ...
    read: int  # ... and of all replaced runs, by this many words
    vocab: int = 0  # first-pass words of runs without one, replaced for reading more as statute words


def dash_joined(w: Word) -> bool:
    """A whole struck word whose reading runs words together with dashes (``unless-watved-by-written``): on
    the grey 2016-19 scans Tesseract reads the rule as dashes. Two joins at least, so "twenty-five" and
    "20-537" are not taken for it, and two letters in a row, so "33-531-61" is not; a word struck in part
    or underlined is left alone."""
    return w.struck and not w.split and not w.added and bool(_DASHED.search(w.text)) and bool(_WORDISH.search(w.text))


def needs_reread(marked: str) -> bool:
    """Whether a page's marked text (``pNNNN.marked.txt``) holds a struck run, which the second pass may read
    again: without one, a page of version REREAD_FREE or later is what this version gives (a struck word
    always shows in a run; a run of the page is not always one the second pass reads again)."""
    return "~~" in marked


_VOCAB: frozenset[str] | None = None


def vocabulary() -> frozenset[str]:
    """The statute words (VOCAB), loaded once."""
    global _VOCAB
    if _VOCAB is None:
        import gzip
        from pathlib import Path

        with gzip.open(Path(__file__).with_name(VOCAB), "rt", encoding="utf-8") as f:
            _VOCAB = frozenset(f.read().split())
    return _VOCAB


def vocab_score(text: str) -> int:
    """Letters in statute words less letters in other words (of two letters or more; figures and lone
    letters count for nothing): how much a reading reads like statute text."""
    v = vocabulary()
    return sum(len(t) if t.lower() in v else -len(t) for t in re.findall(r"[A-Za-z]{2,}", text))


def _read_strips(dark: bytes, width: int, height: int, rules: list[Rule], xh: float, ocr) -> list[list[Line]]:
    """The strips of page around ``rules``, the rules erased, stacked into one image with a blank gap
    between them and read with ``ocr``; the lines read come back in page coordinates."""
    thick = max(4, round(RULE_THICK * xh))
    clean = erase_rules(dark, width, height, rules, thick)
    spans = []
    for r in sorted(rules, key=lambda r: r.y):
        y0, y1 = max(0, int(r.y - REC_ABOVE * xh)), min(height, int(r.y + REC_BELOW * xh) + 1)
        x0, x1 = max(0, r.x0 - int(xh)), min(width, r.x1 + int(xh))
        if spans and y0 <= spans[-1][1]:
            spans[-1] = [spans[-1][0], max(spans[-1][1], y1), min(spans[-1][2], x0), max(spans[-1][3], x1)]
        else:
            spans.append([y0, y1, x0, x1])
    sep = int(2 * xh)
    cx0, cx1 = min(s[2] for s in spans), max(s[3] for s in spans)
    cw = cx1 - cx0 + 2 * sep
    img = bytearray()
    offs = []  # (composite y0, composite y1, page y0)
    for y0, y1, x0, x1 in spans:
        img += b"\xff" * (cw * sep)
        offs.append((len(img) // cw, len(img) // cw + y1 - y0, y0))
        for y in range(y0, y1):
            o = y * width
            row = bytearray(b"\xff" * cw)
            row[sep + x0 - cx0 : sep + x1 - cx0] = clean[o + x0 : o + x1].translate(_TO_GRAY)
            img += row
    img += b"\xff" * (cw * sep)
    ch = len(img) // cw
    import pymupdf

    png = pymupdf.Pixmap(pymupdf.csGRAY, cw, ch, bytes(img), False).tobytes("png")
    rpars = parse_hocr(ocr(png))
    for rlines in rpars:  # back to page coordinates
        for rl in rlines:
            cy = (rl.y0 + rl.y1) / 2
            off = min(offs, key=lambda o: 0 if o[0] <= cy < o[1] else min(abs(cy - o[0]), abs(cy - o[1])))
            dy, dx = off[2] - off[0], cx0 - sep
            rl.x0 += dx
            rl.x1 += dx
            rl.y0 += dy
            rl.y1 += dy
            for w in rl.words:
                w.x += dx
                w.y += dy
    return rpars


def _ruled(w: Word, rl: Line, rules: list[Rule]) -> bool:
    """Whether a rule runs under REC_COVER of the strip word's width at its x-height middle."""
    base = rl.baseline(w.x + w.w // 2)
    lo, hi = base - 0.75 * rl.xheight, base - 0.2 * rl.xheight
    cover = bytearray(w.w)
    for r in rules:
        for y, a, b in r.rows:
            if lo <= y <= hi and a < w.x + w.w and b > w.x:
                for x in range(max(a, w.x), min(b, w.x + w.w)):
                    cover[x - w.x] = 1
    return sum(cover) >= REC_COVER * w.w


def recover_struck(dark: bytes, width: int, height: int, pars: list[list[Line]], ocr) -> Recovered:
    """Words Tesseract left out because a rule runs through them: erase the long rules, read the
    strips they cross again with ``ocr`` (PNG bytes to hOCR), and splice each word that a rule
    crosses at its x-height middle and that no word of ``pars`` already holds into ``pars`` as
    struck. A struck junk box spanning two lines gives way to the words read under it only when
    they read the same (otherwise they read the dropped line beside it, and it stays); an unmarked
    box spanning two lines that reads the same as a word under it is that word's first reading and
    is marked struck instead of the word being added.

    Each run of struck words (:func:`_struck_runs`), piece by piece (:func:`_pieces`), is replaced in its
    line by the struck words read under it when they are a better reading of all of it (:func:`_replaces`). The rules that only
    such words cover are read in a strip image of their own, so the strips read for dropped words
    are the same as without this, and nothing but replacements comes from it."""
    lines = [ln for ls in pars for ln in ls if ln.words]
    if not lines:
        return Recovered(0, 0, 0)
    xh = _median([ln.xheight for ln in lines if len(ln.words) >= 3]) or _median([ln.xheight for ln in lines])
    if xh < 6:
        return Recovered(0, 0, 0)
    page = _Page(dark, width, height)
    existing = [w for ln in lines for w in ln.words]
    runs = _struck_runs(lines, xh)
    glines, groups = [ln for ln, _ in runs], [g for _, g in runs]
    targets = {id(w): gi for gi, g in enumerate(groups) for w in g}
    reach = round(0.3 * xh)
    rules, extra = [], []
    for r in find_rules(dark, width, height, xh):
        ym = round(r.y)
        if min(page.row_dark(r.x0, r.x1, ym - reach - 1), page.row_dark(r.x0, r.x1, ym + reach + 1)) < REC_BODY:
            continue  # no letter bodies above and below: a rule between lines, an underline, a table rule
        cover = bytearray(r.x1 - r.x0)
        through = False  # ... through a word of a struck run
        for w in existing:
            if abs(w.y + w.h / 2 - ym) <= xh and w.x < r.x1 and w.x + w.w > r.x0:
                a, b = max(0, w.x - r.x0), min(r.x1, w.x + w.w) - r.x0
                cover[a:b] = b"\x01" * (b - a)
                through = through or id(w) in targets
        if r.x1 - r.x0 >= REC_MIN_LEN * xh and (r.x1 - r.x0) - sum(cover) >= REC_MIN_LEN * xh:
            rules.append(r)
        elif through:
            extra.append(r)  # every stretch was read, some of it as struck runs: those are read again
        # otherwise every stretch the rule crosses was read and none is struck: the first pass judges those words
    added = 0
    under_group: dict[int, list[Word]] = {}  # struck run -> strip words read under it

    def to_target(w: Word, rl: Line, under: list[Word], ruled_by: list[Rule]) -> bool:
        """File a strip word on the line of struck runs it lies over (and no other short first-reading box)
        under the run it overlaps most, when a rule runs through it; True when it lies over one."""
        mid = w.x + w.w // 2
        tgt = [
            e
            for e in under
            if id(e) in targets and abs(rl.baseline(mid) - glines[targets[id(e)]].baseline(mid)) <= REREAD_LINE * xh
        ]
        if not tgt or any(e.h <= REC_TALL * xh for e in under if id(e) not in targets):
            return False
        if _ruled(w, rl, ruled_by):
            e = max(tgt, key=lambda e: min(w.x + w.w, e.x + e.w) - max(w.x, e.x))
            under_group.setdefault(targets[id(e)], []).append(w)
        return True

    replaced: list[Word] = []
    if rules:
        beneath: dict[int, tuple[Word, list[tuple[int, Word]]]] = {}  # tall struck box -> (box, [(strip line, word)])
        for rlines in _read_strips(dark, width, height, rules, xh, ocr):
            for rl in rlines:
                keep, twins = [], []
                for w in rl.words:
                    if not _ALNUM.search(w.text):
                        continue
                    under = [e for e in existing if _overlap(w, e)]
                    if any(e.h <= REC_TALL * xh for e in under):
                        # read already: the first pass judged it; read as a struck run, the word read again may
                        # replace that
                        to_target(w, rl, under, rules)
                        continue
                    tall = under  # junk boxes spanning more than one line
                    if not _ruled(w, rl, rules):
                        continue  # no rule through its middle: not a struck word
                    w.struck = True
                    twin = max((e for e in tall if not e.struck), key=lambda e: _similar(w.text, e.text), default=None)
                    if twin is not None and _similar(w.text, twin.text) >= REC_SAME:
                        twins.append((w, twin))
                        continue
                    keep.append(w)
                    for e in tall:
                        if e.struck:
                            beneath.setdefault(id(e), (e, []))[1].append((id(rl), w))
                # an unmarked first reading of the same word, in a box spanning this line and the next, is the
                # struck word itself: it is marked instead of being added again (short words only along with
                # longer ones, as "of" or "the" can sit at the same place on the next line)
                sure = sum(len(_norm(w.text)) >= 4 for w, _ in twins) >= 2
                for w, e in twins:
                    if sure or len(_norm(w.text)) >= 4:
                        e.struck = True
                    else:
                        keep.append(w)
                if keep:
                    keep.sort(key=lambda w: w.x)
                    added += len(keep)
                    _splice(pars, rl, keep, xh)
        for e, ws in beneath.values():  # a struck junk box gives way only to the strip words that read the same
            by_line: dict[int, list[Word]] = {}
            for rid, w in ws:
                if e.x <= w.x + w.w / 2 <= e.x + e.w:
                    by_line.setdefault(rid, []).append(w)
            if any(
                _similar(" ".join(w.text for w in sorted(g, key=lambda w: w.x)), e.text) >= REC_SAME for g in by_line.values()
            ):
                replaced.append(e)
    if extra:
        for rlines in _read_strips(dark, width, height, extra, xh, ocr):
            for rl in rlines:
                for w in rl.words:
                    if _ALNUM.search(w.text):
                        to_target(w, rl, [e for e in existing if _overlap(w, e)], extra)
    swap: dict[int, list[Word]] = {}  # first word of a replaced piece of a run -> the words read in its place
    reread = vocab = 0
    for gi, ws in under_group.items():
        mine = {id(e) for e in groups[gi]}
        others = [o for o in glines[gi].words if id(o) not in mine]
        # a run's box can reach over a word of its line that is not in it: what is read there is that word
        ws = [w for w in ws if not any(o.x <= w.x + w.w / 2 <= o.x + o.w for o in others)]
        for first, again in _pieces(groups[gi], ws):
            if not _replaces(first, again, xh):
                continue  # a partial or no better reading: the first one stays
            for w in again:
                w.struck = w.reread = True
            swap[id(first[0])] = again
            replaced += first
            if any(dash_joined(e) for e in first):
                reread += len(first)
            else:
                vocab += len(first)
    gone = {id(e) for e in replaced}
    if gone:
        for ls in pars:
            for ln in ls:
                ln.words = sorted((x for w in ln.words for x in swap.get(id(w), [] if id(w) in gone else [w])), key=lambda w: w.x)
    return Recovered(added, reread, sum(len(ws) for ws in swap.values()), vocab)


def _pieces(run: list[Word], ws: list[Word]) -> list[tuple[list[Word], list[Word]]]:
    """A struck run and the strip words read under it, cut where no strip word overlaps two first-pass words
    (by REC_OVERLAP of the narrower): the smallest pieces two readings can be swapped in, so that a word the
    strip read worse is not taken along with one it read better. Each piece is (first words, strip words),
    ordered by x; a first word nothing was read under is a piece of its own."""

    def ov(a: Word, b: Word) -> bool:
        return min(a.x + a.w, b.x + b.w) - max(a.x, b.x) > REC_OVERLAP * min(a.w, b.w)

    first = sorted(run, key=lambda w: w.x)
    owner = list(range(len(first)))  # union-find over the first words

    def root(i: int) -> int:
        while owner[i] != i:
            owner[i] = owner[owner[i]]
            i = owner[i]
        return i

    home: list[tuple[int, Word]] = []
    for w in ws:
        hits = [i for i, e in enumerate(first) if ov(w, e)]
        if not hits:
            hits = [max(range(len(first)), key=lambda i: min(w.x + w.w, first[i].x + first[i].w) - max(w.x, first[i].x))]
        for i in hits[1:]:
            owner[root(i)] = root(hits[0])
        home.append((hits[0], w))
    out: dict[int, tuple[list[Word], list[Word]]] = {}
    for i, e in enumerate(first):
        out.setdefault(root(i), ([], []))[0].append(e)
    for i, w in home:
        out[root(i)][1].append(w)
    return [(f, sorted(a, key=lambda w: w.x)) for f, a in sorted(out.values(), key=lambda p: p[0][0].x)]


def _struck_runs(lines: list[Line], xh: float) -> list[tuple[Line, list[Word]]]:
    """The runs of struck words of a page, each with its line: a word struck in part, underlined, spanning
    two lines or kept ends a run, and a run without a letter or digit is left out."""
    out = []
    for ln in lines:
        run: list[Word] = []
        for w in ln.words + [None]:
            if w is not None and w.struck and not w.split and not w.added and w.h <= REREAD_TALL * xh:
                run.append(w)
                continue
            if any(_ALNUM.search(e.text) for e in run):
                out.append((ln, run))
            run = []
    return out


def _replaces(group: list[Word], ws: list[Word], xh: float) -> bool:
    """Whether the strip words ``ws`` read under a run of struck words ``group`` are a better reading of all
    of it: they span REREAD_COVER of its width and leave no stretch of it REREAD_GAP x-heights wide unread
    (a word the strip lost), read REREAD_SAME alike, and either hold fewer dash joins and score no lower as
    statute words (:func:`vocab_score`; a run with a dash-joined reading) or score REREAD_GAIN more; otherwise
    the first reading, which the strip reading only rarely beats on a word it read well, stays."""
    x0, x1 = min(e.x for e in group), max(e.x + e.w for e in group)
    span = bytearray(x1 - x0)
    for w in ws:
        a, b = max(0, w.x - x0), min(x1 - x0, w.x + w.w - x0)
        if b > a:
            span[a:b] = b"\x01" * (b - a)
    first = " ".join(e.text for e in group)
    hole = max((len(m) for m in span.split(b"\x01")), default=0)
    again = " ".join(w.text for w in ws)
    if not (sum(span) >= REREAD_COVER * (x1 - x0) and hole < REREAD_GAP * xh and _similar(first, again) >= REREAD_SAME):
        return False
    if any(dash_joined(e) for e in group):  # the dash joins go, and the words read no worse for it
        return sum(len(_JOIN.findall(w.text)) for w in ws) < len(_JOIN.findall(first)) and vocab_score(again) >= vocab_score(
            first
        )
    return vocab_score(again) >= vocab_score(first) + REREAD_GAIN


def _norm(t: str) -> str:
    return re.sub(r"[^a-z0-9]", "", t.lower())


def _similar(a: str, b: str) -> float:
    """How alike two readings are, ignoring case, spaces and punctuation (0 to 1)."""
    a, b = _norm(a), _norm(b)
    return difflib.SequenceMatcher(None, a, b).ratio() if a and b else 0.0


def _overlap(a: Word, b: Word) -> bool:
    """Whether the box of ``b`` holds the middle of ``a`` and shares enough of its width."""
    if not b.y <= a.y + a.h / 2 <= b.y + b.h:
        return False
    ov = min(a.x + a.w, b.x + b.w) - max(a.x, b.x)
    return ov > REC_OVERLAP * min(a.w, b.w)


def _splice(pars: list[list[Line]], rl: Line, words: list[Word], xh: float) -> None:
    """Put recovered words into the page line they belong to, or into a new line in reading order."""
    mid = sum(w.x + w.w // 2 for w in words) // len(words)
    best, off = None, 0.5 * xh
    for lines in pars:
        for ln in lines:
            if ln.words and abs(ln.baseline(mid) - rl.baseline(mid)) <= off:
                best, off = ln, abs(ln.baseline(mid) - rl.baseline(mid))
    if best is not None:
        best.words.extend(words)
        best.words.sort(key=lambda w: w.x)
        return
    new = Line(rl.x0, rl.y0, rl.x1, rl.y1, rl.slope, rl.offset, rl.xheight, sorted(words, key=lambda w: w.x))
    yb = rl.baseline(mid)
    after = None
    for pi, lines in enumerate(pars):
        for li, ln in enumerate(lines):
            if ln.words and ln.x1 > rl.x0 and ln.x0 < rl.x1 and ln.baseline(mid) < yb:
                if after is None or ln.baseline(mid) > after[2]:
                    after = (pi, li, ln.baseline(mid))
    if after is None:
        pars.insert(0, [new])
    else:
        pars[after[0]].insert(after[1] + 1, new)
