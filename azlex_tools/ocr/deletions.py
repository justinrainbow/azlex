"""Show the wording a bill struck from the statute, in place, as ``~~deleted~~``, and the
wording it added (where the volume prints additions underlined) as ``++added++``.

The strikeout pass (``azlex_tools.ocr.strikeout``) leaves struck words out of
the cached page text and keeps the page with them marked as
``pNNNN.marked.txt``. The splitter still works on the clean text, so the
splits never depend on the marks; this module then carries the marks
into each split unit:

* Every unit line is a run of the clean page tokens (the splitter only
  drops running-head lines and breaks lines), so units are matched to the
  page token stream line by line, moving forward.
* A struck run belongs to the span it falls in: it goes right after the
  kept token before it, in whatever unit that token landed. A run whose
  token before it is in no unit (a running head) goes after the last
  token that is; a run with none before it, before the first. A whole
  struck line is a run like any other, so a deletion between the end of
  section 2 and the heading of section 3 stays in section 2.
* The marks are added to the reflowed unit body, one ``~~...~~`` per
  place, so that ``strip_struck`` of the result is exactly the clean body.
  A unit for which that fails keeps its clean body.

Added words are clean tokens themselves, so ``++`` only wraps body tokens the
units already hold; a run of them closes at a struck run or a line break. Only
units of statute-amending text ("is amended", "amended by adding", "is added")
get them: an underline in an appropriation table or a form is not an addition.

``strip_struck`` is the one helper readers use to get the clean text back (it drops
``~~...~~`` runs and unwraps ``++...++`` ones).
"""

from __future__ import annotations

import bisect
import difflib
import itertools
import re
from collections.abc import Set
from typing import cast

# "~~words~~" as marked_text writes it: no space just inside the tildes, whitespace or an edge outside,
# a letter or digit inside (the strikeout pass never marks a bare dash). A struck word may itself end in
# a tilde ("~~asses~~~"). OCR noise ("Ste- ~~ nographer", "~~~ ~~~") never has that shape.
RUN = r"(?<!\S)~~(?!\s)[^\n]*?[^\W_][^\n]*?(?<!\s)~~(?!\S)"
_RUN = re.compile(RUN)
_RUN_AFTER = re.compile(" " + RUN)
_RUN_LEAD = re.compile(r"^" + RUN + " ?", re.M)
# "++words++": wording the bill added (printed underlined in 1978-82 and 1990-95; see underline.py).
# The words are part of the clean text; only the delimiters are marks. Same shape rules as RUN.
ADD = r"(?<!\S)\+\+(?![\s+])([^\n]*?[^\W_][^\n]*?)(?<![\s+])\+\+(?!\S)"
_ADD = re.compile(ADD)
_TOKEN_OR_RUN = re.compile(RUN + "|" + ADD + r"|\S+")
# The text of a unit that amends a statute (or a session law). Only such units get ++added++ marks:
# elsewhere an underline is not an addition mark but a table heading or a sum rule (general
# appropriation acts) or a form's blank, so the words stay unmarked there (the text is the same).
_AMENDING = re.compile(r"\b(?:is|are)\s+amended\b|\bamended\s+by\s+adding\b|\b(?:is|are)\s+added\b", re.I)


def amends(body: str) -> bool:
    """Whether a unit body is statute-amending text, where additions are marked."""
    return _AMENDING.search(body) is not None


# The rule through a struck word's x-height turns letters into others (e to o or c, s to c), and the
# strip read again with the rule erased (strikeout.py) often keeps them. Measured on the struck text
# of azleg.gov's chaptered laws, OCR letter -> printed letter:
_SWAP = {
    "c": "es",
    "e": "oca",
    "o": "esac",
    "a": "se",
    "g": "scq",
    "f": "r",
    "i": "tl",
    "h": "lb",
    "j": "l",
    "v": "c",
    "u": "a",
    "b": "dh",
    "t": "l",
    "s": "g",
}
_SWAPS = 3  # at most this many letters of a word changed
_SHORT = frozenset("the and for any are not all may its has was but one two six ten per who use set own due".split())
_TINY = {
    "ef": "of",
    "te": "to",
    "er": "or",
    "ie": "is",
    "tho": "the",
    "ard": "and",
    "anc": "and",
    "fon": "for",
    "fer": "for",
    "ene": "one",
}
_LETTERS = re.compile(r"[A-Za-z]+")


def _mend_word(word: str, known: frozenset[str]) -> str | None:
    """The statute word an unknown struck word was printed as, when one alone is the fewest swaps away;
    a three-letter result only if it is a common short word (OCR fragments find too many)."""
    low = word.lower()
    if low in _TINY:
        new = _TINY[low]
    else:
        if len(low) < 3 or low in known:
            return None
        slots = [i for i, ch in enumerate(low) if ch in _SWAP]
        new = None
        for n in range(1, min(_SWAPS, len(slots)) + 1):
            found = set()
            for at in itertools.combinations(slots, n):
                for letters in itertools.product(*(_SWAP[low[i]] for i in at)):
                    t = list(low)
                    for i, ch in zip(at, letters):
                        t[i] = ch
                    t = "".join(t)
                    if t in known and (len(t) > 3 or t in _SHORT):
                        found.add(t)
            if found:
                if len(found) == 1:
                    new = found.pop()
                break
        if new is None:
            return None
    if word.isupper() and len(word) > 1:
        return new.upper()
    return new.capitalize() if word[0].isupper() else new


def mend_struck(marked: str) -> tuple[str, int]:
    """``marked`` with the misread letters of its struck words put back (see _SWAP), and how many
    words changed. Only words inside ``~~...~~`` runs change, so the kept text is the same; a run with
    no word of four letters or more, or two thirds one- and two-letter fragments, is junk and stays as read."""
    from azlex_tools.ocr.strikeout import vocabulary

    known = vocabulary()
    changed = 0

    def run(m: re.Match) -> str:
        nonlocal changed
        words = _LETTERS.findall(m.group())
        if not any(len(w) >= 4 for w in words) or sum(len(w) >= 3 for w in words) * 3 < len(words):
            return m.group()

        def word(w: re.Match) -> str:
            nonlocal changed
            new = _mend_word(w.group(), known)
            if new is None or new == w.group():
                return w.group()
            changed += 1
            return new

        return _LETTERS.sub(word, m.group())

    return _RUN.sub(run, marked), changed


_LONG_LINE = 5  # tokens; a line this long is matched anywhere ahead, a shorter one only nearby
_NEAR = 400  # tokens
_WINDOW = 2000  # tokens; longer units are aligned window by window


def strip_struck(text: str) -> str:
    """``text`` without its marks: ``~~...~~`` runs dropped (with the one space each brought
    along), ``++...++`` runs unwrapped (added words are part of the clean text)."""
    if "++" in text:
        text = _ADD.sub(r"\1", text)
    if "~~" not in text:
        return text
    return _RUN_LEAD.sub("", _RUN_AFTER.sub("", text))


def has_struck(text: str) -> bool:
    return bool(text) and "~~" in text and _RUN.search(text) is not None


def has_added(text: str) -> bool:
    return bool(text) and "++" in text and _ADD.search(text) is not None


def has_marks(text: str) -> bool:
    return has_struck(text) or has_added(text)


def parse_marks(clean: str, marked: str) -> tuple[dict[int, list[str]], set[int]] | None:
    """The struck runs of a page, keyed by how many kept tokens precede them (``{k: [run, ...]}``
    with each run's words without the tildes), and the indexes of the kept tokens printed as
    added (``++...++``). None when the marked page's kept tokens are not the clean page's
    tokens (the two files come from different readings)."""
    kept: list[str] = []
    runs: dict[int, list[str]] = {}
    added: set[int] = set()
    for m in _TOKEN_OR_RUN.finditer(marked):
        tok = m.group()
        if _RUN.fullmatch(tok):
            runs.setdefault(len(kept), []).append(tok[2:-2])
        elif m.group(1) is not None:  # ++added words++
            for word in m.group(1).split():
                added.add(len(kept))
                kept.append(word)
        else:
            kept.append(tok)
    if kept != clean.split():
        return None
    return runs, added


def _blocks(a: list[str], b: list[str]) -> list[tuple[int, int, int]]:
    """The matching blocks of ``a`` and ``b`` as ``(i, j, n)``. A whole-unit match is
    quadratic, so a long unit (an over-run act can hold 100,000 words) is matched in
    windows of ``_WINDOW`` tokens, each committed up to three quarters of its length."""
    if len(a) <= 2 * _WINDOW:
        return cast(
            "list[tuple[int, int, int]]",
            [tuple(m) for m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks() if m.size],
        )
    out: list[tuple[int, int, int]] = []
    i = j = 0
    while i < len(a) and j < len(b):
        ea, eb = min(len(a), i + _WINDOW), min(len(b), j + _WINDOW + _WINDOW // 4)
        found = [m for m in difflib.SequenceMatcher(None, a[i:ea], b[j:eb], autojunk=False).get_matching_blocks() if m.size]
        final = ea == len(a) or eb == len(b)
        if not final:  # clip at three quarters of the window, away from its edge
            cut = (ea - i) * 3 // 4
            found = [(x, y, min(n, cut - x)) for x, y, n in found if x < cut]
        if not found:
            if final:
                break
            i += _WINDOW // 2
            continue
        out.extend((i + x, j + y, n) for x, y, n in found)
        if final:
            break
        x, y, n = found[-1]
        i, j = i + x + n, j + y + n
    return out


def parse_marked(clean: str, marked: str) -> dict[int, list[str]] | None:
    """The struck runs of :func:`parse_marks` alone."""
    parsed = parse_marks(clean, marked)
    return None if parsed is None else parsed[0]


def marked_bodies(
    pages: list[str], marked: dict[int, str], units: list[dict], bodies: list[str], skip: Set[int] = frozenset()
) -> list[str | None]:
    """For each unit, its body with the struck runs of ``marked`` (``{page_no: marked text}``)
    in place, and its added runs where the unit amends a statute (``amends``), or None when
    no mark falls in it. ``bodies`` are the clean unit bodies
    (``reflow`` of the unit lines); ``skip`` the pages the splitter left out."""
    # the clean token stream of the pages the splitter read, and the runs after each token
    stream: list[str] = []
    runs_at: dict[int, list[str]] = {}  # stream index of the token before the run (-1: none) -> runs
    added_at: set[int] = set()  # stream indexes of added tokens
    for page_no, text in enumerate(pages, start=1):
        if page_no in skip:
            continue
        start = len(stream)
        toks = text.split()
        if page_no in marked:
            runs, added = parse_marks(text, marked[page_no]) or ({}, set())
            for k, rs in runs.items():
                runs_at.setdefault(start + k - 1, []).extend(rs)
            added_at |= {start + k for k in added}
        stream.extend(toks)
    out: list[str | None] = [None] * len(units)
    if not runs_at and not added_at:
        return out
    where: dict[str, list[int]] = {}
    for i, t in enumerate(stream):
        where.setdefault(t, []).append(i)

    def find(toks: list[str], cursor: int) -> int | None:
        hits = where.get(toks[0], [])
        for s in hits[bisect.bisect_left(hits, cursor) :]:
            if len(toks) < _LONG_LINE and s > cursor + _NEAR:
                return None
            if stream[s : s + len(toks)] == toks:
                return s
        return None

    # stream index -> (unit, body token); body tokens as (start, end) spans
    owner: dict[int, tuple[int, int]] = {}
    spans: list[list[tuple[int, int]]] = []
    cursor = 0
    for ui, unit in enumerate(units):
        flat: list[str] = []
        pos: list[int | None] = []
        for line in unit["lines"]:
            toks = line.split()
            if not toks:
                continue
            s = find(toks, cursor)
            flat.extend(toks)
            if s is None:
                pos.extend([None] * len(toks))
            else:
                pos.extend(range(s, s + len(toks)))
                cursor = s + len(toks)
        body_spans = [m.span() for m in re.finditer(r"\S+", bodies[ui])]
        spans.append(body_spans)
        body_toks = [bodies[ui][a:b] for a, b in body_spans]
        for a, b, n in _blocks(flat, body_toks):
            for j in range(n):
                if (p := pos[a + j]) is not None:
                    owner[p] = (ui, b + j)
    if not owner:
        return out
    owned = sorted(owner)
    after: dict[tuple[int, int], list[str]] = {}
    before: dict[tuple[int, int], list[str]] = {}
    for s, rs in sorted(runs_at.items()):
        i = bisect.bisect_right(owned, s) - 1
        if i >= 0:
            after.setdefault(owner[owned[i]], []).extend(rs)
        else:
            before.setdefault(owner[owned[0]], []).extend(rs)
    added = {owner[s] for s in added_at if s in owner}  # (unit, body token)
    amending = {u for u in {u for u, _ in added} if amends(bodies[u])}  # once per unit: a body can be huge
    added = {(u, t) for u, t in added if u in amending}
    for ui in {u for u, _ in after} | {u for u, _ in before} | {u for u, _ in added}:
        body = bodies[ui]
        parts, last, open_ = [], 0, False
        for t, (a, b) in enumerate(spans[ui]):
            if (ui, t) in before:
                parts.append(body[last:a] + "~~" + " ".join(before[ui, t]) + "~~ ")
                last = a
            if (ui, t) in added and not open_:
                parts.append(body[last:a] + "++")
                last, open_ = a, True
            if open_:  # an added run ends at a token not added, a struck run or a line break
                nxt = spans[ui][t + 1] if t + 1 < len(spans[ui]) else None
                if not (
                    nxt
                    and (ui, t + 1) in added
                    and (ui, t + 1) not in before
                    and (ui, t) not in after
                    and "\n" not in body[b : nxt[0]]
                ):
                    parts.append(body[last:b] + "++")
                    last, open_ = b, False
            if (ui, t) in after:
                parts.append(body[last:b] + " ~~" + " ".join(after[ui, t]) + "~~")
                last = b
        parts.append(body[last:])
        text = "".join(parts)
        out[ui] = text if strip_struck(text) == body else None
    return out
