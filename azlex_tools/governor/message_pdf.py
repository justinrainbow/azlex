"""The governor's messages the Arizona Memory Project holds as items of their own, read into ``governor-message.md``.

``azlex_tools.governor.governor_message`` finds the governor's message among a Session Laws volume's front pages; most volumes
before 1929 print none, and some later ones leave it out. The State Library also scanned the messages themselves:
pamphlets ("Message of Geo. W. P. Hunt, Governor of Arizona, to the First Legislature", 1912), excerpts from the
legislature's journals (1919) and, from the 2000s, the governor's office's own files. A human reviewer downloaded
them in a browser into ``data/research/azmemory_downloads/messages/<node_id>.pdf`` and listed them in a manifest
(priority, year, kind, title, node_id, url, note; the rows of kind "governor's message" are read here). Nothing here
fetches anything.

A scan's text is Tesseract's (``azlex_tools.ocr.ocr``, cached under ``data/research/azmemory_downloads/ocr/<node_id>``):
the scans' own hidden text layers are much poorer. A file the governor's office made (visible text) gives its text.

Each message is placed in the session its title names (the legislature as an ordinal word, "First SS", "Second RS";
no session named is that year's regular session), checked against the date it prints and the session's dates in
``data/sessions.yaml``; ``PLACES`` holds the items whose title alone does not place them, or that need cutting
(a journal's pages around the message, several messages in one item), each read on the page. A session's file is
written only where it has none from the Session Laws: those are never overwritten; a file written here says so in its
front matter (``source: "azmemory-message"``) and ``governor_message`` leaves it in place.

    uv run python -m azlex_tools.governor.message_pdf [--root ars] [--manifest TSV] [--year 1912 ...] [--no-ocr] [--dry-run]
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import difflib
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from azlex.sessions import ordinal, ordinal_word_to_int
from azlex_tools import frontmatter
from azlex_tools.governor import governor_message as gm

VERSION = 1
SOURCE = "azmemory-message"  # the front matter's ``source`` on a file written here
KIND = "governor's message"
FIRST_YEAR = 1912  # statehood; the territorial messages (1864-1909) have no session here
DOWNLOADS = Path("data/research/azmemory_downloads")
PDF_DIR = DOWNLOADS / "messages"
OCR_DIR = DOWNLOADS / "ocr"
MANIFEST_DIR = Path("data/research/azmemory_manifest")

MONTHS = gm.MONTHS
DATE = re.compile(rf"\b({MONTHS})\s+(\d{{1,2}})(?:st|nd|rd|th)?\s*[,.]?\s*(\d{{4}})", re.I)  # "MARCH 18. 1912", "July 25th, 1927"
DATE_WORDS = re.compile(
    rf"\b({MONTHS})\s+((?:twenty|thirty)?[-\s]?(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth"
    r"|eleventh|twelfth|thirteenth|fourteenth|fifteenth|sixteenth|seventeenth|eighteenth|nineteenth|twentieth"
    r"|thirtieth))\s*,?\s*(\d{4})\b",
    re.I,
)
# the line a message opens with, after its heading: "Gentlemen of the Senate and House of Representatives", "Members
# of the Senate ...", "Mr. President, Mr. Speaker", "To the Honorable ..."
SALUTATION = re.compile(
    r"^\W*(?:(?:gentlemen|members|senators|ladies)\b.{0,20}\b(?:of|and)\s+the\b|mr\.?\s+president\b|mr\.?\s+speaker\b"
    r"|to\s+the\s+(?:honorable|senate|members|legislature)\b|honorable\s+(?:senators|members))",
    re.I,
)
# a heading as printed: the existing headings, and "Inaugural Address", "Extemporaneous Address", "Message"
TITLE = re.compile(rf"{gm.HEADING.pattern}|\b(?:inaugural|extemporaneous|opening)\s+(?:address|speech)\b|^\W*messages?\W*$", re.I)
# a name as signed or printed in a heading: "GEO. W. P. HUNT", "Thomas E. Campbell", "SIDNEY P. OSBORN"
# (an initial OCR misread is any one character with its period: "THOMAS £. CAMPBELL")
# and a name may carry its nickname: "R. T. (Bob) JONES")
_NAME = r"(?:(?:Mc|Mac|De)?[A-Z][A-Za-z.’'-]*\.?\s*|\S[.,]\s*|\([A-Z][a-z]+\)\s*){1,4}(?:Mc|Mac|De)?[A-Z][A-Za-z’'-]+"
NAME_LINE = re.compile(rf"^\s*(?:\(Signed\)\s*)?({_NAME})\s*,?\s*$")
SIGNED = re.compile(rf"^\s*(?:\(Signed\)\s*)?({_NAME})\s*,\s*Governor(?:\s+of\s+Arizona)?\.?\s*$", re.I)
GOVERNOR_LINE = re.compile(r"^\W*(?:Acting\s+)?Gov\W{0,2}e?rnor(?:\s+of\s+Arizona)?\W*$", re.I)  # "Gov/ernor" (OCR)
NOT_NAME = re.compile(
    r"\b(?:OF|THE|STATE|AND|TO|LEGISLATURE|SESSION|REGULAR|SPECIAL|MESSAGE|ADDRESS|ARIZONA|GOVERNOR|RESPECTFULLY|SUBMITTED"
    r"|SENATE|HOUSE|JOURNAL|PHOENIX|EXECUTIVE|OFFICE|SINCERELY|YOURS)\b",
    re.I,
)


@dataclass
class Place:
    """Where one message sits in an item, when the defaults (the whole item, from its first page to the signature, in
    the session its title names) are wrong."""

    slug: str | None = None  # the session; None: placed from the title
    pages: tuple[int, int] | None = None  # first and last page of the item that hold the message
    start: str | None = None  # a regex for the line on the first page the message begins with (a journal's page)
    end: str | None = None  # a regex for the message's last line (else the signature, else the last page)
    note: str | None = None  # how it was placed, from the page
    order: int = 0  # among a session's messages: the message that opened it first (its title and governor head the file)


_JOURNAL = "the legislature's journal: the message from its heading to its close"
# Items the title does not place or the whole of which is not the message, each read on its pages (2026-11-19).
PLACES: dict[str, list[Place]] = {
    "129755": [Place(pages=(2, 38), note="p. 1 is the cover, which p. 2 (the title page) prints again")],
    "129757": [Place(pages=(1, 91), note="pp. 92-93 are the pamphlet's errata and its printer's page")],
    "129756": [
        Place(
            slug="1st-legislature-2nd-special-session",
            note="the title's 'Third Session' is the legislature's third, convened February 3, 1913: its 2nd special "
            "session (data/sessions.yaml)",
        )
    ],
    "129761": [Place(start=r"^MESSAGE OF THE GOVERNOR\W*$", note=_JOURNAL)],
    "129783": [Place(start=r"^MESSAGE OF THE GOVERNOR\W*$", note=_JOURNAL)],
    "129784": [Place(start=r"^MESSAGE OF THE GOVERNOR\W*$", note=_JOURNAL)],
    "129764": [
        Place(
            pages=(7, 26),
            note="pp. 3-5 print the proclamation calling the session and pp. 27-30 two veto messages, left out",
        )
    ],
    "129767": [Place(note="the item holds the regular session's message only; the special session's of January 4 is not in it")],
    "129771": [Place(note="the item ends in mid-sentence, on its third page: the rest of the message is not in it")],
    "129776": [Place(order=1, note="the session's second message, after the opening one (129774)")],
    "129785": [Place(pages=(1, 1), order=1, note="the inaugural address, before the session; p. 2 is a blank leaf")],
    "129830": [Place(pages=(1, 23), note="p. 24 is the back cover")],
    "129820": [Place(start=r"^GOVERNOR.S MESSAGE\W*$", note=_JOURNAL)],
    "129754": [Place(start=r"^THE GOVERNOR.S MESSAGE\W*$", note=_JOURNAL)],
    "129823": [Place(start=r"^THE GOVERNOR.S MESSAGE\W*$", note=_JOURNAL)],
    "129813": [Place(start=r"^GOVERNOR.S MESSAGE\W*$", note=_JOURNAL)],
    "129816": [
        Place(
            start=r"^GOVERNOR.S MESSAGE\W*$",
            end=r"what we do here together this year\.",
            note=_JOURNAL + "; p. 8 is in two columns, which OCR reads with the journal's lines among the message's",
        )
    ],
    "129817": [Place(start=r"^THE GOVERNOR.S MESSAGE\W*$", note=_JOURNAL)],
    "129818": [Place(start=r"^GOVERNOR.S MESSAGE\W*$", note=_JOURNAL)],
    "129752": [Place(start=r"^THE GOVERNOR.S MESSAGE\W*$", note=_JOURNAL)],
    "129824": [Place(start=r"^THE GOVERNOR.S MESSAGE\W*$", note=_JOURNAL)],
    "129832": [
        Place(
            end=r"able fiscal plan\.\s*$",
            note="pp. 4-5 print the governor's letter sending the message to the legislature, signed; the message follows",
        )
    ],
    "129788": [
        Place(start=r"^Mr\. President, Mr\. Speaker, and Members of the Seventeenth", note=_JOURNAL + " (given extempore)")
    ],
    "129801": [Place(start=r"^GOVERNOR.S MESSAGE\W*$", note=_JOURNAL)],
    "129825": [Place(start=r"^THE GOVERNOR.S MESSAGE\W*$", note=_JOURNAL)],
}
# Items not read in: what they are instead.
SKIP: dict[str, str] = {
    "129775": "the proclamation calling the 1933 special session, not a message",
    "129779": "the proclamation calling the 1934 special session, not a message",
    "129863": "the proclamation of February 18, 1950 adding subjects to the special session's call, not a message",
    "129802": "the 1952 message again (129801 is the journal's printing), as typed, with a page added in tribute to "
    "Charles A. Carson that the journal does not print",
}


@dataclass
class Message:
    node: str
    row: dict
    slug: str
    pages: list[tuple[int, str]]  # (page number in the item, text as cleaned)
    text_from: str
    title: str | None = None
    governor: str | None = None
    governor_from: str | None = None
    date: str | None = None
    signed: bool = False
    after_signature: int = 0  # lines of the item left after the signature (appendices, the journal going on)
    order: int = 0
    notes: list[str] = field(default_factory=list)


# ---- the manifest and the sessions ---------------------------------------------------------------------------


def manifest_path(directory: Path = MANIFEST_DIR) -> Path | None:
    """The latest manifest (``manifest_YYYY-MM-DD.tsv``)."""
    found = sorted(directory.glob("manifest_*.tsv"))
    return found[-1] if found else None


def load_manifest(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as f:
        return [r for r in csv.DictReader(f, delimiter="\t") if (r.get("kind") or "").strip() == KIND]


_SESSION_ORD = r"(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)"


def title_session(title: str) -> tuple[int | None, str | None, int | None]:
    """(legislature, "regular"/"special" or None, the session's number or None) a manifest title names:
    "1915 SOTS Msg to the Second Leg, First SS" -> (2, "special", 1); "... Twentieth Leg, Second RS" -> (20, "regular", 2)."""
    m = re.search(r"\b((?:twenty|thirty|forty|fifty)-)?([a-z]+)\s+Leg\b", title, re.I)
    leg = ordinal_word_to_int((m.group(1) or "") + m.group(2)) if m else None
    s = re.search(rf"\b(?:{_SESSION_ORD}\s+)?(SS|RS)\b", title, re.I)
    if not s:
        return leg, None, None
    kind = "special" if s.group(2).upper() == "SS" else "regular"
    return leg, kind, ordinal_word_to_int(s.group(1)) if s.group(1) else None


def session_dirs(root: Path, year: int) -> list[str]:
    ydir = root / str(year)
    return sorted(d.name for d in ydir.iterdir() if d.is_dir() and "-session" in d.name) if ydir.is_dir() else []


def place_by_title(title: str, year: int, root: Path) -> tuple[str | None, str]:
    """The session dir the title names, among the year's (or the reason it names none)."""
    leg, kind, n = title_session(title)
    if not leg:
        return None, "no legislature in the title"
    dirs = [d for d in session_dirs(root, year) if d.startswith(f"{ordinal(leg)}-legislature-") and "-and-" not in d]
    if kind == "special":
        want = [
            d
            for d in dirs
            if "special" in d
            and (n is None or f"-{ordinal(n)}-special" in d or (n == 1 and d.endswith("legislature-special-session")))
        ]
    else:
        want = [
            d
            for d in dirs
            if "regular" in d and (n is None or f"-{ordinal(n)}-regular" in d or d.endswith("legislature-regular-session"))
        ]
    if len(want) == 1:
        return want[0], "title"
    return None, f"the title names {len(want)} of the year's sessions ({', '.join(dirs) or 'none'})"


def date_value(date: str | None) -> dt.date | None:
    if not date:
        return None
    m = DATE.search(date)
    if not m:
        return None
    month = [x.lower() for x in MONTHS.split("|")].index(m.group(1).lower()) + 1
    try:
        return dt.date(int(m.group(3)), month, int(m.group(2)))
    except ValueError:
        return None


# ---- the text ------------------------------------------------------------------------------------------------


def born_digital(pdf: Path) -> bool:
    """A file the governor's office made (2000s on), not a scan: no page of it is a picture of the whole page (a scan's
    own text, a scanner's or Acrobat's, is no better than OCR and often worse)."""
    import pymupdf

    with pymupdf.open(pdf) as doc:
        for page in doc:
            area = abs(page.rect)
            if any(abs(pymupdf.Rect(im["bbox"]) & page.rect) >= 0.6 * area for im in page.get_image_info()):
                return False
    return True


# A faint typescript (the 1947 message's carbon copy: broken, dotted strokes) defeats Tesseract at 300 dpi, the page
# reading as scattered letters; read at a low resolution, which joins the dots, as one block of text, it reads well
# (p. 13: mean confidence 44 -> 80, 22 -> 192 confident words). A page read under FAINT_BELOW is read so once, and
# that reading kept where it is the more confident one (FAINT_GAIN points over the first) and finds clearly more
# words of the dictionary (``known_words``: the cover, 3 -> 12); the first is kept as
# ``pNNNN.prev.*`` as ``azlex_tools.ocr.ocr`` keeps a replaced reading.
FAINT_BELOW = 75.0
FAINT_ACCEPT = 60.0  # a picture read again stays a poor reading (1915 p. 12: 24 -> 30) and is not taken
FAINT_GAIN = 5.0
FAINT_VERSION = 6
FAINT_DPI = 120
FAINT_PSM = 6


def known_words(text: str) -> int:
    """The words of three letters or more of a reading the dictionary knows (with a plural's s taken off): how much of
    it is text."""
    from azlex_tools.ocr.textclean import _dictionary

    words = _dictionary()
    return sum(w in words or w.rstrip("s") in words for w in re.findall(r"[a-z]{3,}", text.lower()))


def reread_faint(pdf: Path, cache: Path, n_pages: int) -> list[int]:
    """Read again the pages of a faint typescript (``FAINT_BELOW``); the pages whose new reading was kept."""
    import os

    import pymupdf

    from azlex_tools.ocr import ocr

    todo = []
    for i in range(1, n_pages + 1):
        hit = ocr.read_cached(cache, i)
        if (
            hit
            and (hit[1].get("confidence") or 0) < FAINT_BELOW
            and (hit[1].get("faint_reread") or {}).get("version") != FAINT_VERSION
        ):
            todo.append((i, hit))
    kept = []
    if not todo:
        return kept
    with pymupdf.open(pdf) as doc:
        for i, (text, meta) in todo:
            txt, side = ocr._paths(cache, i)
            earlier = meta.get("faint_reread") or {}
            if earlier.get("kept") and txt.with_name(f"p{i:04d}.prev.txt").exists():  # compare with the first reading
                first_text = txt.with_name(f"p{i:04d}.prev.txt").read_text(encoding="utf-8")
            else:
                first_text = text
            first = earlier.get("first_confidence", meta.get("confidence") or 0)
            turn0 = meta.get("rotate") or 0
            # each way up: 1947 p. 24 reads only turned a quarter, which the OCR's own trial (``ocr.pick_rotation``) did
            # not take from its poor upright reading of the faint page
            tries = []
            for turn in sorted({(turn0 + q) % 360 for q in (0, 90, 180, 270)}, key=lambda t: t != turn0):
                png = ocr.render(doc[i - 1], FAINT_DPI, turn).tobytes("png")
                read = ocr.run_tesseract(png, meta.get("lang", "eng"), FAINT_PSM)
                new, conf = read[0], read[1]
                tries.append((known_words(new), conf or 0, turn, new))
            words, conf, turn, new = max(tries)
            better = conf >= max(FAINT_ACCEPT, first + FAINT_GAIN) and words >= 1.3 * known_words(first_text) + 3
            if better:
                if not txt.with_name(f"p{i:04d}.prev.txt").exists():
                    os.replace(txt, txt.with_name(f"p{i:04d}.prev.txt"))
                    os.replace(side, side.with_name(f"p{i:04d}.prev.json"))
                meta = {**meta, "dpi": FAINT_DPI, "psm": FAINT_PSM, "confidence": conf, "rotate": turn}
                text = new
                kept.append(i)
            meta = {
                **meta,
                "faint_reread": {
                    "version": FAINT_VERSION,
                    "dpi": FAINT_DPI,
                    "psm": FAINT_PSM,
                    "confidence": conf,
                    "first_confidence": first,
                    "kept": better or bool(earlier.get("kept")),
                },
            }
            ocr.write_cache(cache, i, text, meta)
    return kept


def page_texts(pdf: Path, node: str, ocr_dir: Path = OCR_DIR, run_ocr: bool = True) -> tuple[list[str], str]:
    """Each page's text and where it comes from: a scan's Tesseract reading (read and cached here where missing,
    unless ``run_ocr`` is off: such pages come back empty), or a born-digital file's own text."""
    import pymupdf

    from azlex_tools.ocr import ocr

    if born_digital(pdf):
        with pymupdf.open(pdf) as doc:
            return [str(p.get_text("text")) for p in doc], "embedded text layer"
    with pymupdf.open(pdf) as doc:
        n = len(doc)
    cache = ocr_dir / node
    missing = [i for i in range(1, n + 1) if not ocr.cached(cache, i)]
    if missing and run_ocr:
        ocr.ocr_pdf(pdf, cache, missing)
    if run_ocr:
        reread_faint(pdf, cache, n)
    out, labels = [], []
    for i in range(1, n + 1):
        hit = ocr.read_cached(cache, i)
        text = hit[0] if hit else ""
        conf = hit[1].get("confidence") if hit else None
        if conf is not None and conf < PICTURE_CONFIDENCE and len(gm._lines(text)) <= PICTURE_LINES:
            text = ""  # a picture: its few lines are what OCR made of it (an upside-down caption, "ASNOH ALVLS VNOZIYNV")
        out.append(text)
        if hit and ocr.describe(hit[1]) not in labels:
            labels.append(ocr.describe(hit[1]))
    return out, "; ".join(labels) or "not read"


def _key(line: str) -> str:
    return re.sub(r"[^a-z]", "", line.lower())


def running_heads(pages: list[str], top: int = 3, bottom: int = 2) -> set[str]:
    """The lines (letters only, lower case) that recur among the first or last lines of an item's pages: its running
    heads ("GOVERNOR HUNT'S MESSAGE.", "JOURNAL OF THE SENATE"), whatever page number stands beside them."""
    counts: Counter[str] = Counter()
    for text in pages:
        lines = gm._lines(text)
        counts.update({k for k in map(_key, lines[:top] + lines[-bottom:]) if 4 <= len(k) <= 60})
    need = max(3, len(pages) // 5)
    return {k for k, c in counts.items() if c >= need}


# a page number alone on its line ("38", "— 4 —", "xii"); the heading itself ("MESSAGE") is not one, as it is in a
# volume's front pages (``governor_message.RUNNING``)
# or in words at the foot ("Page Three", "Page Twenty-three", 1918)
PAGE_NO = re.compile(r"^\W*(?:[ivxlcdm]+|\d{1,4})\W*$|^\W*page\s+(?:\d{1,3}|[a-z‘'’]+(?:-[a-z]+)?)\W*$", re.I)


def _is_head(line: str, heads: set[str]) -> bool:
    if PAGE_NO.match(line):
        return True
    k = _key(line)
    if not k:
        return not re.search(r"[A-Za-z0-9]", line)
    return k in heads or (len(k) >= 8 and any(difflib.SequenceMatcher(None, k, h).ratio() >= 0.85 for h in heads))


def is_noise(line: str) -> bool:
    """A line OCR made of a picture's edge or a rule ("On ————E—E——EE", "I o}/— (O}le a]"): mostly not letters, and no
    figure in it (a table's line is kept)."""
    s = line.replace(" ", "")
    if s and not re.search(r"[A-Za-z0-9]", s):  # "|", "—_—"
        return True
    return len(s) >= 3 and not re.search(r"\d", s) and sum(c.isalpha() for c in s) < 0.5 * len(s)


PICTURE_CONFIDENCE = 60.0  # a page OCR read this poorly, with a few lines only, is a photograph or a portrait
PICTURE_LINES = 4


def clean_page(text: str, heads: set[str]) -> list[str]:
    """A page's lines without its running head and page number (a few lines at the top and bottom only), and
    without the lines a picture gave (``is_noise``)."""
    lines = [l for l in text.strip("\n").splitlines() if not is_noise(l)]
    for _ in range(4):
        while lines and not lines[0].strip():
            lines.pop(0)
        if lines and _is_head(lines[0], heads):
            lines.pop(0)
    for _ in range(3):
        while lines and not lines[-1].strip():
            lines.pop()
        if lines and _is_head(lines[-1], heads):
            lines.pop()
    return lines


def signature_at(lines: list[str], i: int) -> str | None:
    """The governor's name, where line ``i`` closes the message: "GEO. W. P. HUNT, Governor." or a name above
    "Governor"."""
    m = SIGNED.match(lines[i])
    if m and not NOT_NAME.search(m.group(1)):
        return m.group(1).strip()
    if GOVERNOR_LINE.match(lines[i]):
        prev = next((lines[j] for j in range(i - 1, max(i - 3, -1), -1) if lines[j].strip()), "")
        m = NAME_LINE.match(prev)
        if m and not NOT_NAME.search(m.group(1)) and len(m.group(1).split()) >= 2:
            return m.group(1).strip()
    return None


# ---- one message ---------------------------------------------------------------------------------------------


def cut(texts: list[str], place: Place, heads: set[str]) -> tuple[list[tuple[int, list[str]]], str | None, int, list[str]]:
    """The message's pages, cleaned: (pages, the signed name, lines left after the end, the lines before the start on
    its first page)."""
    first, last = place.pages or (1, len(texts))
    pages = [(n, clean_page(texts[n - 1], heads)) for n in range(first, last + 1)]
    before: list[str] = []
    if place.start:  # the first page (of the place's) with the line on it
        hit = next(
            ((k, i) for k, (_, lines) in enumerate(pages) for i, l in enumerate(lines) if re.search(place.start, l, re.I)),
            None,
        )
        if hit is None:
            raise ValueError(f"start {place.start!r} not found")
        k, at = hit
        before, pages = pages[k][1][:at], [(pages[k][0], pages[k][1][at:])] + pages[k + 1 :]
    # the message ends at the governor's signature (and the date or place under it), else before an appendix ("APPENDIX
    # A. COLORADO RIVER COMPACT.", 1923), else at the place's ``end``, else with its last page; a signature counts only
    # after the message has begun: its salutation, else its first 40 lines (a title page prints the name above
    # "GOVERNOR OF ARIZONA")
    opened = not any(SALUTATION.search(l) for _, ls in pages for l in ls)
    seen = 0
    for k, (n, lines) in enumerate(pages):
        for i in range(len(lines)):
            opened = opened or bool(SALUTATION.search(lines[i]))
            seen += bool(lines[i].strip())
            if not opened or seen < 40:
                continue
            name = None if place.end else signature_at(lines, i)
            stop = None
            if place.end and re.search(place.end, lines[i], re.I):
                stop = i + 1
            elif name:
                stop = i + 1
                while stop < len(lines) and stop <= i + 3 and (not lines[stop].strip() or SIGNED_UNDER.search(lines[stop])):
                    stop += 1
                while stop > i + 1 and not lines[stop - 1].strip():
                    stop -= 1
            elif not place.end and (APPENDIX.match(lines[i]) or JOURNAL_GOES_ON.match(lines[i])):
                stop = i
            if stop is None:
                continue
            rest = lines[stop:]
            left = len(gm._lines("\n".join(rest))) + sum(len(gm._lines("\n".join(p[1]))) for p in pages[k + 1 :])
            pages = pages[:k] + [(n, lines[:stop])]
            return [(n, ls) for n, ls in pages if gm._lines("\n".join(ls))], name, left, before
    return [(n, ls) for n, ls in pages if gm._lines("\n".join(ls))], None, 0, before


APPENDIX = re.compile(r"^\W*APPENDIX\b", re.I)
# a journal's record of what followed the message: "A rising vote of thanks was accorded the Governor."
JOURNAL_GOES_ON = re.compile(
    r"^\W*(?:A\W*)?rising\s+vote\s+of\s+thanks|^\W*Whereupon\b|^\W*Without\s+objection,?\s+at\s+\d"
    r"|^\W*At\s+\d{1,2}:\d{2}\s*[ap]\.?\s*m\b",  # "At 12:34 P.M., the Joint Organization Committee escorted"
    re.I,
)
# what a message prints under the signature: its date and place ("January 11, 1921.", "Phoenix, Arizona")
SIGNED_UNDER = re.compile(rf"\b(?:{MONTHS})\s+\d|^\W*(?:Phoenix|Executive\s+(?:Office|Chamber|Department))\b", re.I)


# "Opening Message of Governor Raul H. Castro" (the heading in capitals is ``governor_message.GOVERNOR``'s)
GOVERNOR_TITLED = re.compile(
    r"\bGovernor\s+((?:[A-Z][a-z]+|[A-Z]\.|Mc[A-Z][a-z]+)(?:\s+(?:[A-Z][a-z]+|[A-Z]\.|Mc[A-Z][a-z]+)){1,3})"
)
# a journal's line before the message: "His Excellency, the Governor of Arizona, Sidney P. Osborn, appeared", "The
# Governor of Arizona, The Honorable Raul Castro, was escorted"
_TITLED = r"((?:[A-Z][a-z]+|[A-Z]\.|Mc[A-Z][a-z]+)(?:\s+(?:[A-Z][a-z]+|[A-Z]\.|Mc[A-Z][a-z]+)){1,3})"
GOVERNOR_JOURNAL = re.compile(
    rf"\b[Gg]overnor\s+of\s+Arizona,\s*(?:[Tt]he\s+Honorable\s+)?{_TITLED}|\bExcellency,\s+{_TITLED},\s+the\s+[Gg]overnor"
)


# The governors these items name, as they print them where OCR reads them cleanly ("GEO. W. P. HUNT, Governor.",
# "SIDNEY P. OSBORN / GOVERNOR"): a name OCR misread ("GEO. W. P. EUNT", "SIDNEY P. QS BORN", "Gen. Ul. [. Hunt") is
# given as its item prints it elsewhere; a name like none of them ("B. Be. NOBUO") is not taken.
GOVERNORS = (
    "GEO. W. P. HUNT",
    "THOMAS E. CAMPBELL",
    "B. B. MOEUR",
    "R. T. JONES",
    "SIDNEY P. OSBORN",
    "DAN E. GARVEY",
    "HOWARD PYLE",
    "PAUL FANNIN",
    "SAMUEL P. GODDARD",
    "JACK WILLIAMS",
    "RAUL H. CASTRO",
    "BRUCE BABBITT",
    "JANET NAPOLITANO",
)


def governor_name(raw: str | None) -> str | None:
    """The name as printed where it reads cleanly (its surname one of ``GOVERNORS``'), the known form where OCR
    misread it, else None."""
    if not raw:
        return None
    name = re.sub(r"^(?:Gov\.?|Governor|(?:The\s+)?Honorable)\s+", "", re.sub(r"\s+", " ", raw).strip(" ,.")).strip()
    letters = re.sub(r"[^A-Z]", "", name.upper())
    best, score = None, 0.0
    for known in GOVERNORS:
        surname = known.split()[-1]
        if name.upper().split()[-1].strip(".,") == surname:
            clean = re.fullmatch(r"(?:[A-Z][A-Za-z]*\.?|\([A-Z][a-z]+\))(?:\s+(?:[A-Z][A-Za-z]*\.?|\([A-Z][a-z]+\)))*", name)
            return name if clean else known
        r = difflib.SequenceMatcher(None, letters, re.sub(r"[^A-Z]", "", known)).ratio()
        if r > score:
            best, score = known, r
    return best if best and score >= 0.8 else None


def _straight(s: str) -> str:
    return s.replace("’", "'").replace("‘", "'")


def describe(pages: list[list[str]], before: list[str], year: int, raw: str = "") -> dict:
    """The heading as printed, the governor a heading names and the date, from the message's heading (its lines before
    the salutation, over its first pages: a title page, then the page the message begins on), the journal's lines just
    before it (where a journal prints the date of the joint session and names the governor), the top of the item's
    page and the message's last lines."""
    lines = [l for ls in pages[:3] for l in gm._lines("\n".join(ls))]
    sal = next((i for i, l in enumerate(lines[:60]) if SALUTATION.search(l)), None)
    head = lines[: sal if sal is not None else 15]
    title = next((l.strip() for l in head if len(l.strip()) <= 70 and TITLE.search(_straight(l))), None)
    name, source = None, None
    for i, line in enumerate(head):
        g = gm.GOVERNOR.search(_straight(line).strip()) or GOVERNOR_TITLED.search(line)
        if g and not NOT_NAME.search(re.sub(r"['’]S$", "", g.group(1))):
            name, source = re.sub(r"['’]S$", "", g.group(1)), "heading"
            break
        m = NAME_LINE.match(line)
        if m and i + 1 < len(head) and GOVERNOR_LINE.match(head[i + 1]) and not NOT_NAME.search(m.group(1)):
            name, source = m.group(1), "heading"  # a title page's "GEO. W. P. HUNT / GOVERNOR OF ARIZONA"
            break
        if re.fullmatch(r"\s*(?:of|by)\s*", line, re.I) and i + 1 < len(head):
            m = NAME_LINE.match(head[i + 1])
            if m and not NOT_NAME.search(m.group(1)) and len(m.group(1).split()) >= 2:
                name, source = m.group(1), "heading"  # "MESSAGE / OF / Geo. W. P. Hunt"
                break
    if name is None and (j := GOVERNOR_JOURNAL.search(" ".join(gm._lines("\n".join(before))))):
        name, source = j.group(1) or j.group(2), "journal"
    tail = gm._lines("\n".join(pages[-1]))[-10:]
    found = [
        (m.group(1), int(m.group(2)), m.group(3))
        for part in (head, gm._lines("\n".join(before)), gm._lines(raw)[:4], tail, lines[:30])
        for m in DATE.finditer(" ".join(part))
    ] + [  # "January / Fifth / 1948" on a typed message's first lines
        (m.group(1), day, m.group(3))
        for m in DATE_WORDS.finditer(" ".join(head))
        if (day := ordinal_word_to_int(m.group(2))) and day <= 31
    ]
    d = next((x for x in found if int(x[2]) == year), None)  # a date of another year is a misreading's
    date = f"{d[0].capitalize()} {d[1]} {d[2]}" if d else None
    if name is None:  # "MESSAGE OF GOVERNOR GEORGE W. P, HUNT TO THE FIFTH SPECIAL SESSION" (1928)
        for line in head:
            if m := re.search(r"\bGOVERNOR\s+(.{4,40}?)\s+TO\s+THE\b", _straight(line)):
                if governor_name(m.group(1)):
                    name, source = m.group(1), "heading"
                    break
    read, name = name, governor_name(name)
    title = title.strip(" .,:;|'\"-—") if title else None
    changed = read if name and read and re.sub(r"\W", "", read.upper()) != re.sub(r"\W", "", name.upper()) else None
    return {"title": title, "governor": name, "governor_from": source if name else None, "date": date, "read_as": changed}


def read_item(row: dict, root: Path, pdf_dir: Path = PDF_DIR, ocr_dir: Path = OCR_DIR, run_ocr: bool = True) -> list[Message]:
    """The messages in one item, each placed in its session."""
    node = row["node_id"].strip()
    year = int(row["year"])
    texts, source = page_texts(pdf_dir / f"{node}.pdf", node, ocr_dir, run_ocr)
    heads = running_heads(texts)
    out = []
    for place in PLACES.get(node, [Place()]):
        slug, how = (place.slug, "read on the page") if place.slug else place_by_title(row["title"], year, root)
        pages, signed, left, before = cut(texts, place, heads)
        if not pages:
            continue
        d = describe(
            [ls for _, ls in pages], before, int(slug_year(root, slug) or year) if slug else year, texts[pages[0][0] - 1]
        )
        read_as = d.pop("read_as")
        msg = Message(node, row, slug or "", [(n, "\n".join(ls).strip()) for n, ls in pages], source, **d, signed=bool(signed))
        msg.order = place.order
        msg.after_signature = left
        raw_signed, signed = signed, governor_name(signed)
        if not signed:  # a signature OCR misread past ``signature_at``: "SIDNEY P. QS BORN / Govjernor"
            tail = gm._lines("\n".join(pages[-1][1]))[-8:]
            at = next(
                (j for j in range(len(tail) - 1, 0, -1) if GOVERNOR_LINE.match(tail[j]) and governor_name(tail[j - 1])), None
            )
            raw_signed, signed = (tail[at - 1].strip(), governor_name(tail[at - 1])) if at else (None, None)
        if signed and d["governor_from"] != "heading":  # the signature over the journal's naming of the governor
            msg.governor, msg.governor_from = signed, "signature"
            read_as = (
                raw_signed if raw_signed and re.sub(r"\W", "", raw_signed.upper()) != re.sub(r"\W", "", signed.upper()) else None
            )
        if read_as and msg.governor:  # the name OCR gave, replaced by the form the items print (``GOVERNORS``)
            msg.notes.append(f"governor read as {read_as!r}, given as {msg.governor}")
        if not slug:
            msg.notes.append(f"not placed: {how}")
        if place.note:
            msg.notes.append(place.note)
        out.append(msg)
    return out


def slug_year(root: Path, slug: str) -> int | None:
    hit = next(iter(sorted(root.glob(f"*/{slug}"))), None)
    return int(hit.parent.name) if hit and hit.parent.name.isdigit() else None


def check_date(msg: Message, sessions: dict) -> str | None:
    """Why the printed date does not fit the session's dates (a week before it convened to its sine die), if it doesn't."""
    s = sessions.get(msg.slug)
    when = date_value(msg.date)
    if s is None or when is None:
        return None
    if s.convened - dt.timedelta(days=7) <= when <= s.sine_die:
        return None
    return f"dated {when}, the session met {s.convened} to {s.sine_die}"


# ---- the file ------------------------------------------------------------------------------------------------


NOTE_KEPT = (
    "The governor's messages to the legislature: first as printed on their own (the legislature's journal, a pamphlet), "
    "from the Arizona Memory Project's copy (`azlex_tools.governor.message_pdf`), then the session's other messages as its "
    "Session Laws print them (`azlex_tools.governor.governor_message`); each page is marked with its source. A scan's text is "
    "OCR. Quote it sparingly and check figures against the page."
)
NOTE = (
    "The governor's message to the legislature as printed on its own (a pamphlet, or the legislature's journal), "
    "from the Arizona Memory Project's scan of it (`azlex_tools.governor.message_pdf`); a scan's text is OCR. Quote it "
    "sparingly and check figures against the page."
)


def render(
    slug: str,
    year: int,
    msgs: list[Message],
    governor_fallback: str | None = None,
    replaced: str | None = None,
    kept: list[list[Path]] | None = None,
) -> str:
    """The file: the items' messages, then any of the volume's ``kept`` (``MERGE``), each with its own pages."""
    kept = kept or []
    first = msgs[0]
    gov, source = (
        (first.governor, first.governor_from)
        if first.governor
        else (governor_fallback, "officials")
        if governor_fallback
        else (None, None)
    )
    nodes = list(dict.fromkeys(m.node for m in msgs))
    rows = {m.node: m.row for m in msgs}
    fm = {
        "kind": "governor-message",
        "session": slug,
        "year": year,
        "version": gm.VERSION,
        "title": first.title,
        "governor": gov,
        "governor_from": source,
        "date": first.date,
        "messages": len(msgs) + len(kept),
        "session_named": None,
        "source_pages": [f"{m.node} p{n}" for m in msgs for n, _ in m.pages]
        + [f"{p.parent.parent.name}/{p.stem}" for v in kept for p in v],
        "source": SOURCE,
        "source_nodes": nodes,
        "source_titles": [rows[n]["title"].strip() for n in nodes],
        "source_urls": [(rows[n].get("url") or f"https://azmemory.azlibrary.gov/nodes/view/{n}").strip() for n in nodes],
        "text_from": list(dict.fromkeys(t for m in msgs for t in m.text_from.split("; "))),
        "reader_version": VERSION,
        "notes": ([f"replaces {replaced}"] if replaced else []) + [f"{m.node}: {n}" for m in msgs for n in m.notes] or None,
        "replaced": replaced,
    }
    out = [frontmatter.dump(fm), NOTE_KEPT if kept else NOTE, ""]
    several = len(msgs) + len(kept) > 1
    for m in msgs:
        if several:
            out += [f"## {m.title or 'Message'}", ""]
        for n, text in m.pages:
            out += [f"<!-- {m.node} p{n} -->", "", text, ""]
    for v in kept:  # as governor_message.render writes them
        out += [f"## {gm.describe(v)['title'] or 'Message'}", ""]
        for p in v:
            body = frontmatter.load(p.read_text(encoding="utf-8", errors="replace"))[1]
            out += [f"<!-- {p.parent.parent.name}/{p.stem} -->", "", gm._clean(body), ""]
    return "\n".join(out)


def placed(row: dict, root: Path) -> list[str | None]:
    """The sessions an item's messages go to, without reading it."""
    node, year = row["node_id"].strip(), int(row["year"])
    return [p.slug or place_by_title(row["title"], year, root)[0] for p in PLACES.get(node, [Place()])]


def has_volume_message(root: Path, slug: str) -> bool:
    """Whether the session has its message from the Session Laws (``governor_message``'s file), more than a stub."""
    year = slug_year(root, slug)
    out = root / str(year) / slug / gm.OUT_NAME if year else None
    return bool(out and out.exists() and not written_here(out) and stub_chars(out) is None and slug not in MERGE)


# A Session Laws file whose message is a stub, its heading and no more (1968's "GOVERNOR'S", 39 characters: the volume
# printed the message's title page and the reader found nothing after it), gives way to the Arizona Memory item's
# message: a body under REPLACE_STUB_UNDER characters, counted as the index counts it (``governor_messages.chars``).
# Any longer file is kept, however partial; the replacement says in its notes what it replaced.
REPLACE_STUB_UNDER = 300


@dataclass(frozen=True)
class Merge:
    """A session whose Session Laws message the item's replaces in part, or joins: the volume's messages
    (``governor_message.messages``, in order) numbered in ``drop`` give way to the item's, the rest are kept after it.
    ``expect`` is how many the volume gives; any other count leaves the session as it is (the reader changed)."""

    drop: tuple[int, ...]
    expect: int
    reason: str


# Decided by a human reviewer (2026-11-19), each from the words the volume's message shares with the item's (journal)
# printing of the opening message; the item is the whole message, the volume's keeps its budget and other messages.
MERGE: dict[str, Merge] = {
    "24th-legislature-2nd-regular-session": Merge(
        (0, 1),
        3,
        "the volume splits the opening message in two (its title page and first pages, then 'Next week when I "
        "deliver the budget message' read as a heading): 95% of the second part's 2,658 words are in the item's, "
        "which has the whole (4,793 words); its budget message is kept",
    ),
    "26th-legislature-2nd-regular-session": Merge(
        (0,),
        2,
        "94% of the volume's opening message (2,653 words) is in the item's (2,978); the volume's OCR of it is "
        "the poorer; its supplemental message is kept",
    ),
    "27th-legislature-1st-regular-session": Merge(
        (0, 1),
        3,
        "the volume splits the opening message in two (its heading page with 'STATE OF THE STATE MESSAGE', then "
        "'tax message'): 94-100% of their words are in the item's (5,036 words); its budget message is kept",
    ),
    "27th-legislature-2nd-regular-session": Merge(
        (0,), 2, "97% of the volume's opening message (4,154 words) is in the item's (4,629); its budget message is kept"
    ),
    "31st-legislature-1st-regular-session": Merge(
        (0,),
        2,
        "99% of the volume's opening message (2,745 words) is in the item's (3,010); its executive budget message is kept",
    ),
    "31st-legislature-2nd-regular-session": Merge(
        (0,),
        2,
        "99% of the volume's opening message (2,138 words) is in the item's (2,362); its executive budget message is kept",
    ),
    # not a replacement: the governor who opened the session on January 12, 2009 (Janet Napolitano) left office on
    # January 21; the Session Laws print her successor's address of March 4 only, which follows hers
    "49th-legislature-1st-regular-session": Merge(
        (),
        1,
        "the opening address of January 12, 2009 (Janet Napolitano), which the Session Laws do not print, before "
        "the address of March 4 (Janice K. Brewer) that they do",
    ),
}


def volume_messages(session_dir: Path) -> list[list[Path]]:
    """The session's messages as ``governor_message`` reads them from its volumes."""
    return [m for vol in sorted(session_dir.glob("session-laws*")) for m in gm.messages(vol)]


def body_chars(path: Path) -> int:
    """The message's length as ``index.py`` stores it: the body after the file's note."""
    return len(frontmatter.read(path)[1].partition("\n\n")[2].strip())


def stub_chars(path: Path) -> int | None:
    """A Session Laws file's body length, where it is a stub (under ``REPLACE_STUB_UNDER``); else None."""
    if not path.exists() or written_here(path):
        return None
    n = body_chars(path)
    return n if n < REPLACE_STUB_UNDER else None


def written_here(path: Path) -> bool:
    """A ``governor-message.md`` this module wrote (not one from the Session Laws)."""
    return path.exists() and frontmatter.read(path)[0].get("source") == SOURCE


def main(argv: list[str] | None = None) -> int:
    from azlex_tools import sessions_data

    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--manifest", type=Path, default=None, help="default: the latest under " + str(MANIFEST_DIR))
    ap.add_argument("--pdf-dir", type=Path, default=PDF_DIR)
    ap.add_argument("--ocr-dir", type=Path, default=OCR_DIR)
    ap.add_argument("--year", type=int, action="append", help="only these years")
    ap.add_argument("--no-ocr", action="store_true", help="read only what the OCR cache holds")
    ap.add_argument("--dry-run", action="store_true", help="report, write nothing")
    args = ap.parse_args(argv)
    path = args.manifest or manifest_path()
    if path is None:
        print(f"no manifest under {MANIFEST_DIR}", file=sys.stderr)
        return 1
    sessions = sessions_data.load()
    by_slug: dict[str, list[Message]] = {}
    for row in load_manifest(path):
        node, year = row["node_id"].strip(), int(row["year"])
        if year < FIRST_YEAR or (args.year and year not in args.year):
            continue
        if node in SKIP:
            print(f"{node} {year} skipped: {SKIP[node]}", file=sys.stderr)
            continue
        if not (args.pdf_dir / f"{node}.pdf").exists():
            print(f"{node} {year}: no PDF", file=sys.stderr)
            continue
        held = [h for h in placed(row, args.root) if h]
        if held and all(has_volume_message(args.root, h) for h in held):  # not read: nothing to fill
            print(f"{node} {year} -> {', '.join(held)}: the Session Laws' message is kept", file=sys.stderr)
            continue
        for msg in read_item(row, args.root, args.pdf_dir, args.ocr_dir, not args.no_ocr):
            if why := check_date(msg, sessions):
                msg.notes.append(why)
            if msg.slug:
                by_slug.setdefault(msg.slug, []).append(msg)
            print(_summary(msg), file=sys.stderr)
    for slug, msgs in sorted(by_slug.items()):
        msgs.sort(key=lambda m: (m.order, date_value(m.date) or dt.date.max))
        year = slug_year(args.root, slug)
        if year is None:
            continue
        out = args.root / str(year) / slug / gm.OUT_NAME
        replaced = frontmatter.read(out)[0].get("replaced") if written_here(out) else None  # kept from the first run
        if (stub := stub_chars(out)) is not None:
            pages = ", ".join(frontmatter.read(out)[0].get("source_pages") or [])
            replaced = (
                f"the Session Laws' message read from the volume ({pages}): a stub of {stub} characters, under "
                f"REPLACE_STUB_UNDER ({REPLACE_STUB_UNDER})"
            )
        kept: list[list[Path]] = []
        if stub is None and slug in MERGE:
            merge, vol = MERGE[slug], volume_messages(out.parent)
            if len(vol) != merge.expect:
                print(f"{year} {slug}: the volume gives {len(vol)} messages, not {merge.expect}: left as it is", file=sys.stderr)
                continue
            kept = [v for i, v in enumerate(vol) if i not in merge.drop]
            dropped = [f"{p.parent.parent.name}/{p.stem}" for i, v in enumerate(vol) if i in merge.drop for p in v]
            if dropped:
                replaced = f"the Session Laws' opening message ({', '.join(dropped)}): {merge.reason}"
            else:
                replaced = None
                msgs[0].notes.append(f"joins the Session Laws' messages: {merge.reason}")
        elif stub is None and out.exists() and not written_here(out):
            print(f"{year} {slug}: kept the Session Laws' message ({len(msgs)} item(s) here)", file=sys.stderr)
            continue
        if not args.dry_run:
            fallback = None if msgs[0].governor else gm.governor_of(out.parent)
            out.write_text(render(slug, year, msgs, fallback, replaced, kept), encoding="utf-8")
        if replaced:
            print(f"{year} {slug}: replaced {replaced}", file=sys.stderr)
        print(f"{year} {slug}: wrote {len(msgs)} message(s), {sum(len(m.pages) for m in msgs)} pages", file=sys.stderr)
    return 0


def _summary(m: Message) -> str:
    pages = f"p{m.pages[0][0]}-p{m.pages[-1][0]}" if m.pages else "-"
    notes = f" [{'; '.join(m.notes)}]" if m.notes else ""
    return (
        f"{m.node} {m.row['year']} -> {m.slug or '?'}: {pages}, {m.text_from}, title {m.title!r}, governor {m.governor!r} "
        f"({m.governor_from}), date {m.date}, signed {m.signed}, {m.after_signature} lines after{notes}"
    )


if __name__ == "__main__":
    sys.exit(main())
