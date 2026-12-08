"""The governor's signature as the Session Laws print it under a proclamation, a veto letter or a message
("B. B. MOEUR, Governor.", "(Signed) R. T. Jones / GOVERNOR", "NOW, THEREFORE, I, R. T. JONES, Governor of the
State ..."). The volumes of 1938-1949 print no officials list and no governor's message, and the messages of the
1930s are read without a name, so these lines are there the only record of who was governor."""

from __future__ import annotations

import re
from pathlib import Path

from azlex_tools import frontmatter

_SIGNED = re.compile(r"^\s*(?:\(\s*signed\s*\)|signed|/s/)\s*|\s*(?:\(\s*(?:signed|signature)\s*\)|/s/)\s*$", re.I)
_NAME = re.compile(r"^(?:[A-Z][A-Za-z'’]*\.?\s?){1,4}[A-Z][A-Za-z'’]{2,}$")
_GOVERNOR_LINE = re.compile(r"^\s*governor\s*\.?\s*$", re.I)
_PROCLAIMS = re.compile(r"\bI,\s+((?:[A-Z][A-Za-z'’]*\.?\s?){1,4}[A-Z][A-Za-z'’]{2,}),\s+Governor\s+of\s+the\s+State", re.I)


# words of the tables and headings that print a "Governor" column or line beside them, never of a name
_NOT_NAME = set(
    """and of the for to by in on bills vetoed act acts commission board department building buildings grounds
salaries salary general appropriation appropriations river state county counties office fund capitol attorney auditor
treasurer secretary game fish apache cochise coconino gila graham greenlee maricopa mohave navajo pima pinal santa cruz
yavapai yuma la paz page approved filed hon""".split()
)
# "JESUS GUTIERREZ CAZARES, GOVERNOR / OF SONORA": another state's governor
_OTHER_STATE = re.compile(r"^\s*of\s+(?!(?:the\s+state\s+of\s+)?arizona\b)\w", re.I)


def _name(raw: str, given: set[str]) -> str | None:
    """A signature's name, or None for what only looks like one: a table row ("GAME AND FISH COMMISSION"), a
    heading ("BILLS VETOED"), county names. ``given`` (the rosters' given names) admits a name whose words would
    otherwise be refused."""
    name = re.sub(r"\s+", " ", _SIGNED.sub("", raw)).strip(" ,.")
    if not _NAME.match(name) or len(name.split()) < 2:
        return None
    words = [w.rstrip(".").lower() for w in name.split()]
    if any(w in _NOT_NAME for w in words):
        return None
    # a first word of two letters is a speck or a clipped word ("RI MOFFORD", "OF"), unless the rosters know it
    return name if len(words[0]) != 2 or words[0] in given else None


def signatures(text: str, given: set[str], how: bool = False) -> list:
    """The names signed as governor on a page; with ``how``, (name, "signed" | "proclaims") pairs. A proclamation
    ("I, John C. Phillips, Governor of the State of Arizona") names the governor in office even where he signs
    nothing else (1930)."""
    out = []
    lines = [ln for ln in text.splitlines() if ln.strip()]
    for i, ln in enumerate(lines):
        head, _, tail = ln.rpartition(",")
        after = (
            1 if head and _GOVERNOR_LINE.match(tail) else 2 if i + 1 < len(lines) and _GOVERNOR_LINE.match(lines[i + 1]) else 0
        )
        if not after or (i + after < len(lines) and _OTHER_STATE.match(lines[i + after])):
            continue
        n = _name(head if after == 1 else ln.rstrip(" ,"), given)  # "B. B. MOEUR, Governor." / the name over "Governor"
        if n:
            out.append((n, "signed"))
    out += [(n, "proclaims") for m in _PROCLAIMS.finditer(text) if (n := _name(m.group(1), given))]
    return out if how else [n for n, _ in out]


_MON = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
_DONE = re.compile(r"this\s+\d{1,2}(?:st|nd|rd|th)?\s+day\s+of\s+" + _MON + r",?\s*(?:A\.\s*D\.,?\s*)?(\d{4})", re.I)
_DATED = re.compile(r"\b" + _MON + r"\.?\s+\d{1,2},?\s+(\d{4})\b", re.I)


def _page(p: Path) -> str:
    return frontmatter.read(p)[1] if p.exists() else ""


def dated_year(p: Path, text: str, name: str, how: str) -> int | None:
    """The year of the document the name signs: a proclamation's closing "Done at Phoenix ... this 28th day of
    November, 1932" (after the name, perhaps on the next page), or a letter's date (the last date before it)."""
    at = max(text.find(name.split()[-1]), 0)
    if how == "proclaims":
        nxt = _page(p.with_name(f"p{int(p.stem[1:]) + 1:04d}.md"))
        found = [int(m.group(1)) for m in _DONE.finditer(" ".join((text[at:] + "\n" + nxt).split())[:3000])][:1]
    else:
        prev = _page(p.with_name(f"p{int(p.stem[1:]) - 1:04d}.md"))
        w = " ".join((prev + "\n" + text[: at + len(name) + 120]).split())[-1600:]
        found = ([int(m.group(1)) for m in _DONE.finditer(w)] or [int(m.group(1)) for m in _DATED.finditer(w)])[-1:]
    return found[0] if found else None


def scan_volume(vol: Path, given: set[str]) -> list[tuple[str, str, str, int | None]]:
    """(name, page ref "<volume folder>/pNNNN", "signed" | "proclaims", the document's year or None) for each
    signature in a volume's pages."""
    out = []
    for p in sorted((vol / "pages").glob("p*.md")):
        text = _page(p)
        for name, how in signatures(text, given, how=True):
            out.append((name, f"{vol.name}/{p.stem}", how, dated_year(p, text, name, how)))
    return out
