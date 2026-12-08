"""The bill each act of the 1912 regular and special sessions was, from the governor's messages in the legislature's
journal: the Session Laws of 1912-1913 print no bill numbers.

The governor told each chamber of every bill he signed, and the journal prints the message: "I have this day approved
and signed Senate Bill No. 15, entitled: 'An Act to Provide for the Revision and Compilation of the Laws ...'". The
title is set against each act's printed title, and the bill is the act's where:

- the two titles are each other's closest (an act no other approved bill fits as well, a bill no other act fits as
  well: Senate Bills 43 and 48 both "amend Paragraph 3627", and neither is taken), at a ratio of 0.8 or more;
- the journal's own index of the chamber's bills does not list that number under another subject (its Senate Bill 4
  is "An Act to establish a military code", so the message's "Senate Bill No. 4" for new trials is not taken). The
  index paraphrases the titles, so it can only veto: a number it leaves out is no evidence either way. A number the
  index misses is checked against the title the journal prints at the bill's first reading instead ("House Bill
  No. 57, by Saxon; entitled: An Act to Provide for the Investigation of the water resources"), and a vetoed message
  is set aside before the rivals are weighed. The governor's messages are printed in both chambers' journals; each
  is scored by its better-printed copy.

The journal is read from its text layer (Arizona Memory's OCR). The result is written beside the session as
``journal-bills.md``, which the index reads for an act with no bill of its own (``bill_source`` "journal").

    uv run python -m azlex_tools.session_laws.journal_bills [--root ars] [--pdf-dir data/research/journals_early/pdf]
"""

from __future__ import annotations

import argparse
import difflib
import re
import sys
from collections.abc import Set
from pathlib import Path
from typing import cast

from azlex_tools import frontmatter
from azlex_tools.journals import journal_rosters
from azlex_tools.ocr import vlm
from azlex_tools.session_laws import acts

OUT_NAME = "journal-bills.md"
SOURCE = "journal"
VERSION = 1
# session directory -> the journal that prints its governor's messages, and its Arizona Memory title
SESSIONS = {
    "1912/1st-legislature-regular-session": (
        "38743",
        "1912, Journal of the Legislative Assembly, State of Arizona, First Legislature, Regular Session",
    ),
    "1912/1st-legislature-special-session": (
        "252276",
        "1912, Journal of the Legislative Assembly, State of Arizona, First Legislature, Special Session",
    ),
}

_BILL = r"((?:Substitute\s+)?(House|Senate)\s+(Joint\s+)?(Bill|Resolution|Memorial)\s+No\.?\s*([\dIlO]+(?:,\d\b)?))"
# "approved", as the text layer misreads it: "ap- proved", "approv,ed"; "signed": "sigried"
_APPROVED = r"(?:ap-?\s*pro\W?v\W?ed|si\w{2,3}d)"
_APPROVAL = re.compile(
    r"[I1l]\s+have\s+(?:th\w{2,4}\s*·?\s*(?:day|clay)\s+)?"
    + _APPROVED
    + r"(?:\s+and\s+"
    + _APPROVED
    + r")?[^.]{0,40}?"
    + _BILL
    + r",?\s*(?:entitled|being)?\s*[:;,]?\s*[\"“'‘]*\s*(An?\s+Act.{20,1500}?)"
    # the closing quote and "Respectfully" ("~espectfully"); or the signature or next message, the quote unread
    r"(?:[\"”'’]{1,2}\s*[\"“]?\s*(?:[^\w\s]?R?espectful|In this|This|I|The)|(?=\W{0,4}(?:GEO\.|To the Senate and House))|$)",
    re.I,
)
_INDEX_ENTRY = re.compile(r"(?:^|[.;]\s|\d\.\s)(\d{1,3})\s+[^-–]{2,40}?[-–]\s*\.?An\s*\.?Act(.{10,300}?);\s*pages")
_STOP = set(
    "act an the and for of to in on or by with from relating providing provide amend amending state arizona said such"
    " this that same".split()
)


def _number(s: str) -> int:
    return int(
        s.replace(",", "")
        .replace("I", "1")
        .replace("l", "1")
        .replace("O", "0")
        .replace("o", "0")
        .replace("i", "1")
        .replace("L", "1")
    )


def approvals(pages: list[tuple[int, str]]) -> list[dict]:
    """Each bill the governor's messages say he approved, first message first: chamber ("H"/"S"), kind ("B", "JR",
    "JM"), number, title and the journal page."""
    text, starts = "", []
    for p, t in pages:
        starts.append((len(text), p))
        text += re.sub(r"\s+", " ", t) + " "
    out, seen = [], {}
    for m in _APPROVAL.finditer(text):
        kind = {"bill": "B", "resolution": "R", "memorial": "M"}[m.group(4).lower()]
        kind = ("J" + kind) if m.group(3) or kind != "B" else kind
        key = (m.group(2)[0].upper(), kind, _number(m.group(5)))
        page = next(p for s, p in reversed(starts) if s <= m.start())
        # the running head of a page the title runs over ("An Act to Senate] STATE OF ARIZONA. 169 repeal ...")
        title = re.sub(
            r"\s*(?:(?:Senate|House)\]\s*STATE OF ARIZONA[.,]?\s*\d+|\d+(?:[,.]\d)?\s+LEGISLATIVE,?\s+JOURNALS\s*\W?\w+ Session)\s*",
            " ",
            m.group(6),
        )
        if key in seen:  # the message as printed in the other chamber's journal
            seen[key]["copies"].append((title, page))
            continue
        seen[key] = {"chamber": key[0], "kind": key[1], "number": key[2], "title": title, "page": page}
        seen[key]["copies"] = [(title, page)]
        out.append(seen[key])
    return out


def index_titles(pages: list[tuple[int, str]]) -> dict[tuple[str, int], str]:
    """The journal's index of each chamber's bills: (chamber, number) -> the title as the index gives it."""
    out: dict[tuple[str, int], str] = {}
    chamber = None
    for _, t in pages:
        t = re.sub(r"\s+", " ", t)
        if re.search(r"INDEX\.\s*\(Regular Session\.\)\s*FIRST ARIZONA STATE SENATE", t):
            chamber = "S"
        elif re.search(r"INDEX\.\s*HOUSE", t):
            chamber = "H"
        if chamber:
            for m in _INDEX_ENTRY.finditer(t):
                out.setdefault((chamber, int(m.group(1))), "An Act" + m.group(2))
    return out


_INTRODUCED = re.compile(
    r"(House|Senate)\s+Bill\s+No\.?\s*(\d{1,3}),\s*by\s+[^,;:]{2,40}[,;:]\s*entitled[:,]?\s*[\"“'‘]?\s*(An?\s+Act.{10,300}?)(?:[.;][\"”'’]?\s+(?:First|Second|Third|House|Senate)\b|$)"
)


def introduced_titles(pages: list[tuple[int, str]]) -> dict[tuple[str, int], str]:
    """Each bill's title as the journal prints it at first reading ("House Bill No. 57, by Saxon; entitled: An Act to
    Provide for the Investigation of the water resources ..."): (chamber, number) -> title, first reading first."""
    out: dict[tuple[str, int], str] = {}
    for _, t in pages:
        for m in _INTRODUCED.finditer(re.sub(r"\s+", " ", t)):
            out.setdefault((m.group(1)[0], int(m.group(2))), m.group(3))
    return out


def _norm(t: str) -> str:
    return re.sub(r"[^a-z]", "", (t or "").lower())[:300]


def _words(t: str) -> set[str]:
    return {w[:6] for w in re.findall(r"[a-z]{4,}", t.lower()) if w not in _STOP}


def match(bills: list[dict], titles: dict[str, str], index: dict[tuple[str, int], str]) -> dict[str, dict]:
    """chapter -> the approved bill whose title is its, by the rules above."""

    def vetoed(b: dict) -> bool:  # the index has this number as another bill
        listed = index.get((b["chamber"], b["number"])) if b["kind"] == "B" else None
        return bool(listed) and len(_words(listed)) >= 2 and len(_words(listed) & _words(b["title"])) / len(_words(listed)) < 0.15

    # vetoed before the rivals are weighed: the message's "House Bill No. 57" (water resources) is No. 67's text
    bills = [b for b in bills if not vetoed(b)]
    chapters = [c for c, t in titles.items() if t]

    def ratio(t: str, c: str) -> float:
        return difflib.SequenceMatcher(None, _norm(t), _norm(titles[c]), autojunk=False).ratio()

    # a message's best-printed copy: one may run into the next page's text, or lose its end to the page
    score = {
        (i, c): max(ratio(t, c) for t, _ in b.get("copies", [(b["title"], b["page"])]))
        for i, b in enumerate(bills)
        for c in chapters
    }
    out = {}
    for i, b in enumerate(bills):
        ranked = sorted(chapters, key=lambda c: score[i, c], reverse=True)
        if not ranked:
            continue
        c = ranked[0]
        rivals = [score[j, c] for j in range(len(bills)) if j != i]
        if (
            score[i, c] < 0.8
            or (len(ranked) > 1 and score[i, c] - score[i, ranked[1]] < 0.1)
            or (rivals and score[i, c] - max(rivals) < 0.1)
        ):
            continue
        title, page = max(b.get("copies", [(b["title"], b["page"])]), key=lambda tp: ratio(tp[0], c))
        out[c] = {**b, "title": title, "page": page}
    return out


def confirmed(b: dict, readings: list[str | None]) -> bool:
    """Where both vision models' readings of the message's page give the same chamber and number before the same
    title: the number rests on the text layer's digits otherwise, which the title match does not check."""
    if not readings or any(r is None for r in readings):
        return False
    want = _norm(b["title"])[:50]
    for text in readings:
        flat = re.sub(r"\s+", " ", cast(str, text))
        ok = False
        for m in re.finditer(_BILL, flat, re.I):
            if m.group(2)[0].upper() != b["chamber"] or _number(m.group(5)) != b["number"]:
                continue
            t = re.search(r"An?\s+Act\b", flat[m.end() : m.end() + 120])
            got = _norm(flat[m.end() + t.start() : m.end() + t.start() + 400])[: len(want)] if t else ""
            ok = ok or difflib.SequenceMatcher(None, got, want, autojunk=False).ratio() >= 0.8
        if not ok:
            return False
    return True


def _reading(node: str, page: int, reader: str) -> str | None:
    """A reader's text of the message's page, and of the next page where it has read that too: a title that runs over."""
    this, after = ((vlm.readings(node, p).get((reader, None)) or (None, None))[1] for p in (page, page + 1))
    return this if this is None or after is None else this + "\n" + after


def _confirmed_copy(node: str, b: dict) -> dict | None:
    """The message with the page of a copy both readers confirm, the best-matching copy first; None if no copy is."""
    pages = dict.fromkeys([b["page"]] + [p for _, p in b.get("copies", [])])
    return next(({**b, "page": p} for p in pages if confirmed(b, [_reading(node, p, r) for r in journal_rosters.READERS])), None)


def bill_name(b: dict) -> str:
    return f"{b['chamber']}{b['kind']}{b['number']}"


def render(
    sdir: Path, journal: dict, found: dict[str, dict], n_approvals: int, listed: Set[tuple[str, int]] = frozenset()
) -> str:
    """``listed``: the bills the journal's index or first readings give a title, which back a message's number."""
    fm = {
        "kind": "journal-bills",
        "session": sdir.name,
        "year": int(sdir.parent.name),
        "version": VERSION,
        "source": SOURCE,
        "journal_node": journal["node_id"],
        "journal_title": journal["title"],
        "journal_url": journal["source_url"],
        "approvals": n_approvals,
        "matched": len(found),
    }
    lines = [
        frontmatter.dump(fm),
        "The bill each act was, from the governor's messages in the journal that say he approved it, by its title "
        "(`azlex_tools.session_laws.journal_bills`). An act not listed had no message whose title is unmistakably its.",
        "",
        "| chapter | bill | PDF page |",
        "| --- | --- | --- |",
    ]
    for c in sorted(found, key=int):
        lines.append(f"| {c} | {bill_name(found[c])} | {found[c]['page']} |")
    # a misprinted number in such a message is not caught: the readers confirm what the page prints
    alone = [
        c
        for c in sorted(found, key=int)
        if len(found[c].get("copies", [])) < 2 and (found[c]["chamber"], found[c]["number"]) not in listed
    ]
    if alone:
        lines += [
            "",
            "These rest on one printed message and its title alone: the message is in one chamber's journal only,"
            " and the journal's index and first readings do not list the number, so a misprinted number would"
            " not be caught: " + ", ".join(f"chapter {c} ({bill_name(found[c])})" for c in alone) + ".",
        ]
    return "\n".join(lines) + "\n"


def load(sdir: Path) -> dict[str, str]:
    """chapter -> bill, for a session with a ``journal-bills.md``."""
    f = sdir / OUT_NAME
    if not f.exists():
        return {}
    return {
        row.group(1): row.group(2)
        for row in re.finditer(r"^\|\s*(\d+)\s*\|\s*([A-Z]+\d+)\s*\|\s*\d+\s*\|$", frontmatter.read(f)[1], re.M)
    }


def write_all(root: Path = Path("ars"), pdf_dir: Path = journal_rosters.PDF_DIR) -> dict[str, int]:
    import pymupdf

    stats = {}
    for rel, (node, title) in SESSIONS.items():
        sdir = root / rel
        pdf = pdf_dir / f"{node}.pdf"
        if not sdir.is_dir() or not pdf.exists():
            continue
        doc = pymupdf.open(pdf)
        pages = [(i + 1, cast(str, doc[i].get_text())) for i in range(len(doc))]
        journal = {"node_id": node, "title": title, "source_url": journal_rosters.vlm_url(node)}
        titles = {}
        for vol in sorted(sdir.glob("session-laws*")):
            for adir in sorted((vol / "sections").glob("chapter-*")):
                titles.setdefault(adir.name.split("-", 1)[1], acts.parse_act_dir(adir).heading.title_text)
        bills = approvals(pages)
        listed = {**introduced_titles(pages), **index_titles(pages)}
        found = match(bills, titles, listed)
        found = {c: b for c, b in ((c, _confirmed_copy(node, b)) for c, b in found.items()) if b}
        (sdir / OUT_NAME).write_text(render(sdir, journal, found, len(bills), set(listed)), encoding="utf-8")
        stats[rel] = len(found)
        print(f"{rel}: {len(bills)} approvals, {len(found)} acts given a bill", file=sys.stderr)
    return stats


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--pdf-dir", type=Path, default=journal_rosters.PDF_DIR)
    args = ap.parse_args(argv)
    write_all(args.root, args.pdf_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
