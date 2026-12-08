"""The House's and the Senate's summaries of a session's enacted bills, one entry per chapter.

``scripts/spiders/session_summaries.py`` saves each chamber's "Summary of Legislation" (``SummaryComplete.pdf``,
2004 on). The books are born-digital; an entry is a header naming the bill and its chapter, then a paragraph or
more of plain-language summary, sometimes an "Effective:" line. The header has three forms:

    HB 2076 – Chapter 12 –  department of agriculture; continuation          (House, 2004-2014)
    HB 2332 (Chapter 201): NOW: postpartum health; education; advisory       (House, 2015 on)
    criminal justice; 2023-2024. (S.B. 1724/H.B. 2814) – Chapter 137         (Senate; the title may be the line before)

A vetoed bill's entry ("HB 2121 (Vetoed): ...", "(S.B. 1510) – VETOED") is kept for the governor's vetoes; other
entries without a chapter (the index pages' lines) are left out. Written as
``session-summaries.md`` in the session's directory, one section per entry; the index attaches each to the act of
its chapter (``index.index_summaries``).

    uv run python -m azlex_tools.session_laws.summaries data/research/summaries/summaries.wayback.jsonl data/research/summaries/summaries.wayback2.jsonl \\
        data/research/summaries/summaries.live.jsonl data/research/summaries/summaries.live2.jsonl \\
        data/summaries/summaries.azmemory.jsonl --root ars

The last feed, ``data/summaries/summaries.azmemory.jsonl`` (tracked), names the Arizona Memory copies used in place of
an azleg.gov book whose text layer is broken (2021 House, node 257326: azleg.gov's reads letter by letter, "S TATE OF
A RIZONA"); its PDFs are downloaded in a human reviewer's browser to ``data/research/azmemory_downloads/summaries``.
A later feed's book replaces an earlier one's, so it goes last. Each run rewrites every session's file it has a book
for, both chambers together: give it all the feeds.

Before 2004 the books come from the Arizona Memory Project's copies (1973-2003, mostly scans read with Tesseract;
``amp_rows``), listed in its manifest:

    uv run python -m azlex_tools.session_laws.summaries --amp data/research/azmemory_manifest/manifest_2026-11-19.tsv --root ars
"""

from __future__ import annotations

import argparse
import functools
import json
import re
import sys
import unicodedata
from collections.abc import Iterable
from pathlib import Path
from typing import cast

import pymupdf

from azlex_tools import frontmatter

OUT_NAME = "session-summaries.md"
_KIND = r"[HS]\.?\s?(?:B|C\.?R|C\.?M|J\.?R|M|R)\.?"
_BILL = rf"{_KIND}\s?\d{{4}}"
_BILLS = rf"{_BILL}(?:\s*/\s*{_BILL})*"
_HOUSE = re.compile(
    rf"^(?P<bills>{_BILLS})\s*(?:\(\s*Chapter\s+(?P<ch1>\d+)\s*(?P<e1>E\b)?[^)]{{0,20}}\)\s*:"
    rf"|[–—-]\s*Chapter\s+(?P<ch2>\d+)\s*(?P<e2>E\b)?[^–—]{{0,20}}?[–—-])\s*(?P<title>.*)$"
)
# (and its damage: "(H.B. 2002/S.B. 1016 ) – Chapter 2 E", "– Chapter12 LIVS", "(H.B. 2003/S.B. 1014) – 3 E (Third
# Special Session)", 2009 pp. 51-58)
_SENATE = re.compile(
    rf"\((?P<bills>{_BILLS})\s*\)\s*[–—-]\s*(?:Chapter\s*|(?=\d{{1,3}}\s+E\s+\())(?P<ch>\d+)\b\s*(?P<e>\[?E\]?)?"
)
# a vetoed bill: "HB 2121 (Vetoed): SNAP; ...", "HB 2067 – VETOED – board of supervisors; powers", "... (S.B. 1510) – VETOED"
_HOUSE_VETO = re.compile(rf"^(?P<bills>{_BILLS})\s*(?:\(\s*Vetoed\s*\)\s*:|[–—-]\s*VETOED\s*[–—-])\s*(?P<title>.*)$", re.I)
_SENATE_VETO = re.compile(rf"\((?P<bills>{_BILLS})\)\s*[–—-]\s*VETOED\b")
# an entry with no chapter, which ends the one before: a resolution sent to the voters or a memorial, "initiative;
# referendum; signatures (S.C.R. 1015)"; and the books' part headings ("LEGISLATION VETOED", "COMMITTEE ON HEALTH"),
# named one by one, since a budget bill's summary has capitalized headings of its own ("DEPARTMENT OF HEALTH SERVICES")
_UNCHAPTERED = re.compile(rf"\((?:{_BILLS})\)$")
_HEADING = re.compile(
    r"^(?:(?:[A-Z]+\s+(?:REGULAR|SPECIAL)\s+SESSION\s+)?LEGISLATION\s+(?:ENACTED|VETOED)|(?i:VETOED\s+BILLS)\b.*"
    r"|MEMORIALS\s+(?:AND|&)\s+RESOLUTIONS|SECTION\s+[IV]+\b.*|COMMITTEE\s+ON\s+[A-Z].*"
    r"|\(THIS PAGE INTENTIONALLY LEFT BLANK\))$"
)
# a committee's part begins with its chair ("Representative Justin Wilmeth, Chairman"), then its bill index: the entry
# before has ended (2023 House p. 40)
_CHAIR = re.compile(r"^(?:Representative|Senator)\s+[A-Z][\w.'’ -]{2,60},\s+(?:Chairman|Chairwoman|Chairperson|Chair)$")
_ORD = {w: i for i, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth".split(), 1)}
# and in figures, as the House's 2021 book (Arizona Memory's copy) heads its part: "1st Special Session"
_ORD |= {f"{i}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(i, 'th') }": i for i in range(1, 11)}
_SPECIAL = re.compile(
    r"^(?:Summary of Legislation\s*[–—-]?\s*)?(First|Second|Third|Fourth|Fifth|Sixth|Seventh|Eighth|Ninth|Tenth"
    r"|1st|2nd|3rd|[4-9]th|10th)\s+Special\s+Session\b",
    re.I,
)
_INLINE = re.compile(r"\((First|Second|Third|Fourth|Fifth|Sixth|Seventh|Eighth|Ninth|Tenth)\s+Special\s+Session\)", re.I)
_REGULAR = re.compile(r"^(?:First|Second)\s+Regular\s+Session$", re.I)
_NOISE = re.compile(r"^(?:-?\s*\d{1,3}\s*-?|Click here for bill history\.?|.*\(Cont[’']?d\.?\)|[A-Z&,'’.\s-]{6,}COMMITTEE.*)$")


def _norm_bill(text: str) -> str:
    """ "S.B. 1724" and "SB1724" -> "SB1724"."""
    return re.sub(r"[.\s]", "", text).upper()


def _lines(pdf: Path) -> list[tuple[int, str]]:
    out = []
    for n, page in enumerate(cast("Iterable[pymupdf.Page]", pymupdf.open(pdf)), 1):
        text = cast(str, page.get_text())
        lines = [re.sub(r"\s+", " ", unicodedata.normalize("NFKC", l)).strip() for l in text.split("\n")]  # "Eﬀective"
        if text.count("....") > 3:  # an index page: only a session's heading counts ("FOURTH SPECIAL SESSION")
            lines = [l for l in lines if (_SPECIAL.match(l) or _REGULAR.match(l)) and len(l) < 60]
        out += [(n, l) for l in lines]
    # a Senate header whose bill breaks over two lines: "technical correction; guardians (NOW: ...) (S.B." / "1136) –
    # Chapter 144" (2010 p. 40)
    for k in range(len(out) - 1, 0, -1):
        # or whose chapter number does: "... (S.B. 1146) – Chapter" / "107"
        # or whose special session's mark does: "... – Chapter 1 (First Special" / "Session)", "... – Chapter 11 LIVS
        # (Third" / "Special Session)" (2009 pp. 36-63); or a veto's: "(H.B. 2646 / S.B. 1474) –" / "VETOED" (2009 p. 30)
        if (
            (re.search(rf"\({_KIND}$", out[k - 1][1]) and re.match(rf"^\d{{4}}(?:\s*/\s*{_BILL})*\s*\)", out[k][1]))
            or (re.search(rf"\({_BILLS}\)\s*[–—-]\s*Chapter$", out[k - 1][1]) and re.match(r"^\d{1,3}(?:\s*E)?\b", out[k][1]))
            or (
                re.search(rf"\({_BILLS}\s*\)\s*[–—-].*\((?:{'|'.join(_ORD)})(?:\s+Special)?$", out[k - 1][1], re.I)
                and re.match(r"^(?:Special\s+)?Session\)", out[k][1], re.I)
            )
            or (re.search(rf"\({_BILLS}\s*\)\s*[–—-]$", out[k - 1][1]) and re.match(r"^VETOED\b", out[k][1]))
        ):
            out[k - 1 : k + 1] = [(out[k - 1][0], f"{out[k - 1][1]} {out[k][1]}")]
    return out


def rows(pdf: Path, chamber: str | None = None) -> list[dict]:
    """Each entry with a chapter: bills, chapter, emergency, title, text, effective, page, and special (0 for the
    regular session, n for the nth special session, whose entries a book may carry after the regular session's)."""
    out, cur, special, loose = [], None, 0, []
    # a heading in figures ("1st Special Session", 2021 House p. 128) heads a committee's last entries, not a part of
    # the book, and the same heading is on the committee's index page (p. 122): it holds to the end of its own page only
    figures_page = None
    lines = _lines(pdf)
    # (by chamber when given; otherwise by whether any header carries the mark)
    # the Senate's books mark a special session's entry on its header ("– Chapter 1 E (Second Special Session)"), and
    # their standalone "SECOND SPECIAL SESSION" lines are index labels; the House's books head each session's part
    inline = chamber == "senate" if chamber else any(_SENATE.search(l) and _INLINE.search(l) for _, l in lines)
    for i, (page, line) in enumerate(lines):
        if not line or _NOISE.match(line):
            continue
        if not inline and (sp := _SPECIAL.match(line)) and len(line) < 60:
            special, cur = _ORD[sp.group(1).lower()], None
            figures_page = page if sp.group(1)[0].isdigit() else None
            continue
        # where the headers carry the mark, a part's heading in capitals ("THIRD SPECIAL SESSION") is not the text of
        # the entry before it (2009 p. 51)
        if inline and line.isupper() and _SPECIAL.match(line) and len(line) < 60:
            continue
        if _REGULAR.match(line):
            special = 0
            continue
        if figures_page is not None and page != figures_page:
            special, figures_page = 0, None
        m = _HOUSE.match(line)
        s = None if m else _SENATE.search(line)
        hv = None if m or s else _HOUSE_VETO.match(line)
        sv = None if m or s or hv else _SENATE_VETO.search(line)
        if hv:
            m = hv
        elif sv:
            s = sv
        if m or s:
            vetoed = bool(hv or sv)
            if hv:
                bills, chapter, emergency, title = hv.group("bills"), None, False, hv.group("title")
            elif sv:
                bills, chapter, emergency = sv.group("bills"), None, False
                title = line[: sv.start()].strip()
                before = cur["text"] if cur else loose  # (after a part's heading, the lines read since)
                while before and re.match(r"^[a-z(]", before[-1]) and not before[-1].endswith(".") and len(title) < 200:
                    title = f"{before.pop()} {title}".strip()
            elif m:
                bills, chapter = m.group("bills"), m.group("ch1") or m.group("ch2")
                emergency, title = bool(m.group("e1") or m.group("e2")), m.group("title")
            else:
                assert s is not None  # neither m, hv nor sv: s matched
                bills, chapter, emergency = s.group("bills"), s.group("ch"), bool(s.group("e"))
                title = line[: s.start()].strip()
                # "amusement ride safety; administration (NOW: ...)" on the line before "(H.B. 2200) – Chapter 224"
                # (a title starts lowercase and has no closing period; the last line of a summary has one)
                before = cur["text"] if cur else loose  # (after a part's heading, the lines read since)
                while before and re.match(r"^[a-z(]", before[-1]) and not before[-1].endswith(".") and len(title) < 200:
                    title = f"{before.pop()} {title}".strip()
            if inline:
                special = _ORD[sp.group(1).lower()] if (sp := _INLINE.search(line)) else 0
                title = _INLINE.sub("", title).strip()
            cur = {
                "bills": [_norm_bill(b) for b in re.findall(_BILL, bills)],
                "chapter": chapter,
                "emergency": emergency,
                "title": title.rstrip(" .–-"),
                "text": [],
                "effective": None,
                "page": page,
                "special": special,
                "vetoed": vetoed,
            }
            out.append(cur)
            loose = []
            continue
        if cur is None:
            loose.append(line)
            continue
        if _UNCHAPTERED.search(line) or _HEADING.match(line) or _CHAIR.match(line):
            while cur["text"] and re.match(r"^[a-z(]", cur["text"][-1]) and not cur["text"][-1].endswith("."):
                cur["text"].pop()  # the rest of its title, on the lines before
            # a committee's name heads its part, on the line before its chair: "Transportation" / "Representative
            # Frank Carroll, Chairman" (2021 House p. 129)
            if _CHAIR.match(line) and cur["text"] and re.fullmatch(r"[A-Z][A-Za-z&,'’ -]{2,60}", cur["text"][-1]):
                cur["text"].pop()
            cur = None
            continue
        # "HB 2332 (Chapter 201): NOW: postpartum health; ...\ncommittee", unless the next line is a Senate header: then
        # the line begins that header's title (after a "SEE ... COMMITTEE." stub, 2010 p. 10)
        nxt = next((l for _, l in lines[i + 1 : i + 3] if l), "")
        if not cur["text"] and re.match(r"^[a-z]", line) and not (_SENATE.search(nxt) or _SENATE_VETO.search(nxt)):
            cur["title"] = f"{cur['title']} {line}"
            continue
        if len(line) < 80 and (e := re.match(r"^Effective(?::\s*|\s+(?=[A-Z][a-z]+\s+\d))(.+)$", line)):
            cur["effective"] = e.group(1).strip()
            continue
        cur["text"].append(line)
    for r in out:
        r["text"] = re.sub(r"\s+", " ", " ".join(r["text"])).strip()
    return [r for r in out if r["text"]]


def _nth(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def session_dir(root: Path, legislature: str, session: str, special: int = 0) -> Path | None:
    """ "57leg", "1R" -> ars/2025/57th-legislature-1st-regular-session; with special=1, the Legislature's 1st special
    session, in whichever of its two years it met."""
    leg, n = int(legislature[:2]), int(session[:-1])
    if special:
        found = sorted(root.glob(f"*/{_nth(leg)}-legislature-{_nth(special)}-special-session"))
        return found[0] if len(found) == 1 else None
    d = root / str(1967 + 2 * (leg - 28) + (n - 1)) / f"{_nth(leg)}-legislature-{_nth(n)}-regular-session"
    return d if n in (1, 2) and session.endswith("R") and d.is_dir() else None


def agreement(found: list[dict], bills_by_chapter: dict[str, str]) -> float | None:
    """The share of entries whose chapter has a known bill that name that bill."""
    known = [r for r in found if bills_by_chapter.get(r["chapter"])]
    return sum(1 for r in known if bills_by_chapter[r["chapter"]] in r["bills"]) / len(known) if known else None


def render(books: list[tuple[dict, list[dict]]]) -> str:
    fm = {
        "kind": "session-summaries",
        **{f"{b['chamber']}_url": b.get("wayback_url") or b["url"] for b, _ in books},
        **{f"{b['chamber']}_node": b["node"] for b, _ in books if b.get("node")},
        "entries": sum(len(r) for _, r in books),
    }
    out = [
        frontmatter.dump(fm),
        "The House's and the Senate's research staff summaries of the session's enacted bills (each chamber's "
        "Summary of Legislation, `azlex_tools.session_laws.summaries`), one section per entry. A summary is staff's, not the "
        "act's text.",
        "",
    ]
    for book, found in books:
        for r in found:
            flags = " E" if r["emergency"] else ""
            what = "vetoed" if r.get("vetoed") else f"chapter {r['chapter']}{flags}" if r["chapter"] else f"no chapter{flags}"
            out += [
                f"## {book['chamber']} · {what} · {'/'.join(r['bills'])} · page {r['page']}",
                "",
                f"**{r['title']}**" if r["title"] else "",
                "",
                r["text"],
                "",
            ]
            if r["effective"]:
                out += [f"Effective: {r['effective']}", ""]
    return "\n".join(out)


# "no chapter": an Arizona Memory book's entry that names its bill only (the Senate's, 1973-81)
_SECTION = re.compile(r"^## (house|senate) · (?:chapter (\d+)|(vetoed)|no chapter)( E)? · ([A-Z0-9/]*) · page (\d+)$")


def load(path: Path) -> list[dict]:
    fm, body = frontmatter.read(path)
    urls = {c: fm.get(f"{c}_url") for c in ("house", "senate")}
    got, cur = [], None
    for line in body.splitlines():
        if m := _SECTION.match(line):
            cur = {
                "chamber": m.group(1),
                "chapter": m.group(2),
                "emergency": bool(m.group(4)),
                "vetoed": bool(m.group(3)),
                "bills": [b for b in m.group(5).split("/") if b],
                "page": int(m.group(6)),
                "title": None,
                "text": "",
                "effective": None,
                "source_url": urls.get(m.group(1)),
            }
            got.append(cur)
        elif cur is not None and (t := re.fullmatch(r"\*\*(.*)\*\*", line)):
            cur["title"] = t.group(1)
        elif cur is not None and line.startswith("Effective: "):
            cur["effective"] = line[len("Effective: ") :]
        elif cur is not None and line:
            cur["text"] = f"{cur['text']} {line}".strip()
    return got


@functools.cache
def _acts_bills(db: Path | None, d: Path) -> dict[str, str]:
    """chapter -> bill ("HB2332") of the session's acts, from the index when one is given."""
    if not db or not db.exists():
        return {}
    import sqlite3

    con = sqlite3.connect(db)
    return {
        ch: re.sub(r"\s", "", b).upper()
        for ch, b in con.execute(
            "SELECT chapter, bill FROM acts WHERE session_slug = ? AND kind = 'act' AND bill IS NOT NULL", (d.name,)
        )
    }


# --- the Arizona Memory Project's copies (1973-2003) ------------------------------------------------------------
#
# The State Library holds both chambers' books from 1973 on: the Senate's "Legislative Summary" (1973-) and the
# House's "Summary of Appropriations and Significant Legislation" (1976-81), "... and Legislation" (1982-93) and
# "Summary of Legislation" (1994-). Most are scans; the library's own text layer is often unreadable ("I n c r e a s e s",
# a header one word to a line), so a scanned page is read with Tesseract (``azlex_tools.ocr.ocr``) and a born-digital
# page (2000 on) keeps its own text. An entry's header changed over the years:
#
#     Revenue Department - (S.B. 1019)                                      (Senate 1973-81: no chapter)
#     H.B. 2366 - Appropriations for Certain Named Claimants                (Senate 1977-80, a few)
#     Reversion of Appropriated Monies (H.B. 2020) CHAPTER 5                (Senate 1982-84)
#     credit card interest rate (H.B. 2241) - Chapter 211                   (Senate 1985-2003)
#     H.B. 2121 - Chapter 15 (Livestock Sanitary Board; Membership)         (House 1976-99)
#     HB 2001 - Chapter 1 [E] - AHCCCS; state emergency medical eligibility (House 2000-02)
#
# An entry without a chapter is attached by its bill (``index.index_summaries``).

AMP_URL = "https://azmemory.azlibrary.gov/nodes/view/{node}"
_ORDS = "|".join(_ORD)
_A_KIND = r"[HS]\.?\s?(?:B|C\.?\s?R|C\.?\s?M|J\.?\s?R|M|R)\.?"
_A_BILL = rf"{_A_KIND}\s?\d{{4}}"
_A_BILLS = rf"{_A_BILL}(?:\s*(?:/|,|&|and)\s*(?:{_A_BILL}|\d{{4}}))*"
# "Chapter", and OCR's "CHAPTER", "Ch.", "Chapt", "Chanter", "Cha~ter", "Chaoter"
_A_CH = r"(?:CHAPTER|Ch(?:apter|apt|anter|a~ter|aoter|apler|aper)|Ch\.)\s*(?P<ch>\d{1,3})(?P<e>\s*(?:\(E\)|\[E\]|E\b|\*))?"
_DASH = r"\s*[-–—~]+\s*"
# "H.B. 2121 - Chapter 15 (Livestock Sanitary Board; Membership)", "HB 2001 - Chapter 1 [E] - AHCCCS; ...",
# "(HB2198 - Chapter 139)"
_A_LEAD = re.compile(rf"^\(?(?P<bills>{_A_BILLS}){_DASH}{_A_CH}\)?(?:{_DASH}|\s*:\s*|\s+)?(?P<title>.*)$")
_A_LEAD_VETO = re.compile(rf"^(?P<bills>{_A_BILLS}){_DASH}VETOED\b(?:{_DASH})?(?P<title>.*)$")
_A_TAIL_VETO = re.compile(rf"^(?P<title>.*?)\s*\((?P<bills>{_A_BILLS})\)?\s*[-–—]*\s*VETOED\.?$")
# a header whose chapter OCR could not read: "HB 2459 - apte 2 use county jails", "HB 2112 - C ter 26 (E schools; ..."
# (1989): the bill is kept and the chapter left unread, so the entry is attached by its bill
_A_LEAD_DAMAGED = re.compile(
    rf"^(?P<bills>{_A_BILL}){_DASH}(?:C\s?h?\s?a?|a)?\s?[a-z~]{{0,3}}(?:pt|te|ter)[a-z]{{0,3}}\b\s*\d{{0,3}}\s*(?P<title>.*)$"
)
# "HB 2332 (Chapter 201): NOW: postpartum health" (the House's books of 2015 on, for comparing them)
_A_LEAD_PAREN = re.compile(rf"^(?P<bills>{_A_BILLS})\s*\(\s*{_A_CH}\s*\)\s*:\s*(?P<title>.*)$")
# "credit card interest rate (H.B. 2241) - Chapter 211", "Revenue Department - (S.B. 1019)"
_A_TAIL = re.compile(
    rf"^(?P<title>.*?)\s*\((?P<bills>{_A_BILLS})\)"
    rf"(?:(?:{_DASH}(?i:(?P<sp>{_ORDS})\s+Special\s+Session))?(?:{_DASH}|\s+){_A_CH}(?:{_DASH}(?P<note>[A-Z][A-Z ]+))?)?"
    r"\s*[.,]?$"
)
# "H.B. 2366 - Appropriations for Certain Named Claimants" (a title, not a sentence: no lowercase verb after the bill)
_A_LEAD_NOCH = re.compile(rf"^(?P<bills>{_A_BILLS}){_DASH}(?P<title>[A-Z(].*)$")
_A_RUNNING = re.compile(
    r"^(?:-?\s*\d{1,3}\s*-?|Page\s+\d+|[-–—~.\s]*\d{1,3}[-–—~.\s]*|.*\bLegislature\b.{0,20}|(?:First|Second)\s+Regular\s+Session"
    r"|[A-Z0-9&,.'’/()\s-]{2,45}"
    # a committee's part: its name, then its chair and staff ("Senator ..., Chairperson", "..., Research Analyst")
    r"|[A-Z][\w&,.'’\s-]{2,60}\bCommittee(?:\s+\(Cont[’']?d\.?\))?"
    r"|.{0,60},\s+(?:Chairperson|Chairman|Chair|Vice[- ]Chair\w*|Research Analyst|Legislative Research Analyst"
    r"|Committee Assistant|Assistant Research Analyst|Intern|Legislative Intern)\b.*)$"
)


def _ocr_bill(text: str) -> str:
    """OCR's misreadings in a bill number: "§.B. 1019", "S8 1277", "H8 2120", "SB 141 8", "SB 129O"."""
    text = text.replace("§", "S")
    # "S.B, 1018", "HB, 2403", "H,B. 2648": a comma for a period
    text = re.sub(r"\b([HS])[.,]?\s?(B|R|M|C\.?R|C\.?M|J\.?R)[.,](?=\s?\d)", lambda m: f"{m.group(1)}.{m.group(2)}.", text)
    text = re.sub(r"\b([HS]),(?=[BRMCJ])", r"\1.", text)
    text = re.sub(r"\b([HS])8(?=\s?\d)", r"\1B", text)
    text = re.sub(r"\b([HS])\s?B\s?(?=\d)", r"\1B ", text)

    def digits(m: re.Match) -> str:
        return m.group(1) + m.group(2).translate(str.maketrans("OoIl|", "00111")).replace(" ", "")

    return re.sub(rf"({_A_KIND}\s?)([\dOoIl|]{{3}}\s?[\dOoIl|])(?![\w])", digits, text)


def _kind(number: str) -> str:
    """A bill's chamber from its number: the House's are numbered 2001 on, the Senate's 1001 on."""
    return "H" if number.startswith("2") else "S"


def _ocr_header(line: str) -> str:
    """OCR's damage to a header around its bill (House 1989-99, Senate 1992-99):
    '"HB 2446 - Chapter 29', '~ HB 2036 -', "B 2051 - Chapter 254", "2439 - Chapter 341", "HB 2024 = Chapter 243",
    "HB 2168 . Chap ter 89", "(HLB_ 2041) - Chapter 112", "{4.B. 2106)", "(H.B. 2114} -", "D mni B. 2144) - Chapter 232",
    "1047) - Chapter 213"."""
    line = re.sub(r"^[\"'‘’“”~_.,:;\s-]+(?=[(HSB\d])", "", line)
    line = re.sub(r"\bChap\s+ter\b", "Chapter", line)
    # a House header's dash read as "=", "." or ",", or lost: "HB 2024 = Chapter 243", "HB 2327 Chapter 198"
    line = re.sub(rf"^({_A_BILL})\s*(?:[=.,]\s*|\s)(?=(?:CHAPTER|Chapter)\b)", r"\1 - ", line)
    # the kind lost or half lost before a House header's number: "B 2051 - Chapter", "2439 - Chapter"
    line = re.sub(r"^B\.?\s?(\d{4})(?=\s*[-–—~])", lambda m: f"{_kind(m.group(1))}B {m.group(1)}", line)
    line = re.sub(r"^(\d{4})(?=\s*[-–—~]\s*Chapter\b)", lambda m: f"{_kind(m.group(1))}B {m.group(1)}", line)
    # a Senate header's "(H.B. 2041)" with its kind or parenthesis damaged: "(HLB_ 2041)", "{4.B. 2106)", "(H.B. 2114}",
    # "D mni B. 2144)", "(HB. 2262)", ".B. 2008)", "2144) - Chapter 331" (where no bill reads whole in parentheses)
    if not re.search(rf"\(\s*{_A_BILLS}\s*\)", line):
        line, n = re.subn(
            r"[({]?\s*(?:[HS4W]\s?L?\.?\s?)?\.?B[._]?\s?(\d{4})\s*[)}]",
            lambda m: f"({_kind(m.group(1))}.B. {m.group(1)})",
            line,
            count=1,
        )
        line = (
            line
            if n
            else re.sub(
                r"(?:^|(?<=\s))(\d{4})\s*[)}](?=\s*[-–—])", lambda m: f"({_kind(m.group(1))}.B. {m.group(1)})", line, count=1
            )
        )
    return line


def _title_like(text: str, fresh: bool = False) -> bool:
    """A header's title, not a sentence: "Department of Revenue; litigation", "Sale of Subdivided Land"."""
    words = re.findall(r"[A-Za-z][\w'’-]*", text)
    if not words or len(text) > 140 or text.rstrip().endswith("."):
        return False
    if fresh and text[:1].isupper() and len(text) < 80 and not re.search(r"[,;:]$", text.strip()):
        return True
    small = {"of", "and", "for", "the", "to", "in", "on", "a", "an", "by", "or", "with", "from", "at", "as"}
    capped = sum(1 for w in words if w[0].isupper() or w.lower() in small)
    return ";" in text or capped >= 0.75 * len(words)


def amp_header(line: str, fresh: bool = False) -> dict | None:
    """The bills, chapter, emergency mark and title an entry's header line gives; None for any other line. A header
    with no chapter needs a title, not a sentence: one in title case, or (``fresh``: the line starts a paragraph) a short
    one in sentence case ("Civil rights division (S.B. 1181)", 1974)."""
    line = _ocr_header(_ocr_bill(line))
    if "...." in line or len(line) > 200:
        return None
    # a vetoed bill: "HB 2075 - VETOED (*home schoolers; required testing)", "Title (S.B. 1073) - VETOED"
    if m := _A_LEAD_VETO.match(line) or _A_TAIL_VETO.match(line):
        title = re.sub(r"^\((.*?)\)?$", r"\1", m.group("title").strip()).strip(" -–—*")
        return {**_hdr(m.group("bills"), None, None, title), "vetoed": True}
    if m := _A_LEAD.match(line) or _A_LEAD_PAREN.match(line):
        title = m.group("title").strip()
        title = re.sub(r"^\((.*)\)?$", r"\1", title).rstrip(")").strip() if title.startswith("(") else title
        return _hdr(m.group("bills"), m.group("ch"), m.group("e"), title)
    if m := _A_LEAD_DAMAGED.match(line):
        title = re.sub(r"^\(?E?\s*\(?|\)$", "", m.group("title").strip()).strip(" *")
        return {**_hdr(m.group("bills"), None, None, title), "chapter_unread": True}
    if (m := _A_TAIL.match(line)) and (m.group("ch") or _title_like(m.group("title"), fresh)):
        title, ch, e = re.sub(r"[\s,;:-]+$", "", m.group("title")), m.group("ch"), m.group("e")
        # "October Third-Grade Reading Tests - Chapter 98 (S.B. 1206)"
        if not ch and (c := re.search(rf"{_DASH}{_A_CH}$", title)):
            title, ch, e = title[: c.start()], c.group("ch"), c.group("e")
        if not ch and not title:
            return None
        if m.group("note") and "VETO" in m.group("note").upper():  # "... - Chapter 244 - LINE ITEM VETO"
            title = f"{title} (line-item veto)"
        got = {**_hdr(m.group("bills"), ch, e, title), "tail": True}
        if m.group("sp"):  # "(H.B. 2007) - First Special Session - Chapter 5"
            got["special"] = _ORD[m.group("sp").lower()]
        return got
    if (m := _A_LEAD_NOCH.match(line)) and _title_like(m.group("title"), fresh):
        return _hdr(m.group("bills"), None, None, m.group("title").strip())
    return None


def _hdr(bills: str, ch: str | None, e: str | None, title: str) -> dict:
    kinds, out = None, []
    for b in re.findall(rf"{_A_BILL}|\b\d{{4}}\b", bills):
        if b[0].isdigit():  # "(H.B. 2437 & 2129)": the kind of the one before
            if kinds:
                out.append(kinds + b)
            continue
        nb = _norm_bill(b)
        if re.fullmatch(r"[HS]B\d{4}", nb):  # a House bill is numbered 2001 on, a Senate bill 1001 on ("S.B. 2237")
            nb = {"1": "S", "2": "H"}.get(nb[2], nb[0]) + nb[1:]
        kinds = re.match(r"[A-Z]+", nb).group(0)  # type: ignore[union-attr]
        out.append(nb)
    return {"bills": out, "chapter": str(int(ch)) if ch else None, "emergency": bool(e and e.strip()), "title": title}


# a part's heading: "FIFTH SPECIAL SESSION", "Sixth Special Session" (2002), "FIRST REGULAR SESSION"
# a part's heading, after any specks OCR reads before it ("~ FIRST SPECIAL SESSION", "‘SIXTH SPECIAL SESSION", 1999
# House pp. 58, 62)
_A_SPECIAL = re.compile(rf"^[^A-Za-z0-9(]{{0,3}}\s*({_ORDS})\s+SPECIAL\s+SESSION$", re.I)
_A_REGULAR = re.compile(r"^(?:FIRST|SECOND)\s+REGULAR\s+SESSION$", re.I)
_RESOLUTION = re.compile(r"^[HS](?:C?R|C?M)\d")
_A_CAPS_PART = re.compile(r"^(?!.*\bVETO)(?!.*CONT)[A-Z][A-Z&,'’ -]{3,}\s[A-Z][A-Z&,'’ -]{2,58}$")
_A_VETO_PART = re.compile(r"^(?:VETOED\s+BILLS|BILLS\s+VETOED|LEGISLATION\s+VETOED|VETOES)\b[^.]{0,40}$", re.I)
_A_PART = re.compile(r"^(?:LEGISLATION\s+ENACTED|[A-Z][A-Z ,&-]{3,40}\s+(?:RESOLUTIONS|MEMORIALS)|MEMORIALS|RESOLUTIONS)\b.*$")
# a book's tally of bills by what became of them: "Failed in Rules (SB 1442, SB 1443)", "Vetoed by Governor (...)"
_STATUS = re.compile(r"^(?:Failed|Held|Vetoed|Transmitted|Passed|Signed|Substituted|Introduced|Withdrawn)\b")


def amp_rows(lines: list[tuple[int, str]]) -> list[dict]:
    """The entries of an Arizona Memory book's lines ((page, line), in reading order): each header with the text
    that follows it up to the next header. A header split over lines ("(H.B. 2008) -" then "Chapter 262", a title
    whose parenthesis closes on the next line) is joined first; running heads and page numbers are left out."""
    out: list[dict] = []
    cur: dict | None = None
    i, fresh, special, veto_part = 0, True, 0, False
    while i < len(lines):
        page, line = lines[i]
        i += 1
        if not line:
            fresh = True
            continue
        was_fresh, fresh = fresh or (i >= 2 and lines[i - 2][0] != page), bool(re.search(r"[.:]$", line))
        nxt = lines[i][1] if i < len(lines) else ""
        # "(S.B. 1074)- Chapter 273" split after the dash, or "HB 2017 -" / "Chapter 87"
        if re.search(r"[-–—]\s*$", line) and re.match(r"^(?:CHAPTER|Chapter|Ch\.)\s*\d", nxt):
            line, i = f"{line} {nxt}", i + 1
        # "costs (H.B. 2085) - Chapter" / "243"
        elif re.search(r"\b(?:CHAPTER|Chapter)\s*$", line) and re.match(r"^\d{1,3}\b", nxt):
            line, i = f"{line} {nxt}", i + 1
        hdr = amp_header(line, was_fresh)
        if hdr and hdr["chapter"] is None and (not hdr["title"] or _STATUS.match(hdr["title"])):
            hdr = None
        if hdr:
            # "H.B. 2139 - Chapter 105 - City notices and" / "ordinances; publication)": a title's parenthesis open
            # or a title that runs on: "... - City notices and" / "ordinances; publication" / "(NOW: Notices; publications)"
            start = i
            while (
                i < len(lines)
                and i - start < 3  # a title runs on two lines or three, not a page (an unclosed parenthesis)
                and lines[i][1]
                and len(lines[i][1]) < 90
                and (
                    hdr["title"].count("(") > hdr["title"].count(")")
                    or lines[i][1].startswith("(NOW")
                    or (re.match(r"^[a-z*]", lines[i][1]) and not lines[i][1].endswith("."))
                )
            ):
                hdr["title"] = f"{hdr['title']} {lines[i][1]}".strip()
                i += 1
            hdr["title"] = re.sub(r"\s+", " ", hdr["title"]).strip(" -–—:")
            # "[LIV] - *fund transfers 2001 - 2002" (2002): line-item vetoed, and a footnote's asterisk
            if liv := re.match(r"^\[LIV\]\s*[-–—]?\s*", hdr["title"]):
                hdr["title"] = f"{hdr['title'][liv.end() :]} (line-item veto)"
            # and OCR's leftovers of a bracket: "Sexual assault; life imprisonment (}" (1989)
            hdr["title"] = re.sub(r"\s*[({\[]+[})\]]?\s*$", "", hdr["title"].lstrip("*")).strip()
            if hdr["title"].startswith("(") and hdr["title"].endswith(")"):
                hdr["title"] = hdr["title"][1:-1].strip()
            # a Senate header's title begun on the lines before: "(NOW: Use fuels: requlation; taxes H.B. 2170) -" (a
            # title starts lowercase or with "(NOW" and has no closing period; a summary's last line has one)
            if hdr.pop("tail", False) and (not hdr["title"] or hdr["title"].startswith("(NOW")):
                while (
                    cur
                    and cur["text"]
                    and re.match(r"^[a-z(]", cur["text"][-1])
                    and not cur["text"][-1].endswith(".")
                    and len(hdr["title"]) < 200
                ):
                    hdr["title"] = f"{cur['text'].pop()} {hdr['title']}".strip()
            # in a part of vetoes, a resolution or memorial is not one (the governor signs neither; 2000 House: the
            # resolutions after "VETOED BILLS"); a joint resolution, which goes to the governor, can be
            vetoed = hdr.pop("vetoed", False) or (
                veto_part
                and hdr["chapter"] is None
                and not hdr.get("chapter_unread")
                and not all(_RESOLUTION.match(b) for b in hdr["bills"])
            )
            sp = hdr.pop("special", special)
            cur = {**hdr, "text": [], "effective": None, "page": page, "special": sp, "vetoed": vetoed}
            out.append(cur)
            continue
        if (sp := _A_SPECIAL.match(line)) or _A_REGULAR.match(line):
            special, veto_part = (_ORD[sp.group(1).lower()] if sp else 0), False
            continue
        # a part of vetoed bills ("VETOED BILLS", "BILLS VETOED", "Vetoed Bills - continued") and the next part's heading
        if _A_VETO_PART.match(line):
            # the vetoes of the session the heading names, else of the book's regular session: a "FIRST SPECIAL
            # SESSION" part before a committee's "VETOES" (1991 Senate pp. 35, 38) does not carry into it
            sp = re.search(rf"({_ORDS})\s+SPECIAL\s+SESSION", line, re.I)
            veto_part, cur, special = True, None, _ORD[sp.group(1).lower()] if sp else 0
            continue
        # a part's heading ends a part of vetoes: "LEGISLATION ENACTED", or any other heading in capitals ("COMMITTEES
        # AND BOARDS", 1991 Senate p. 69, whose entries are no vetoes); not a continued page's ("... (CONT'D)")
        if veto_part and (_A_PART.match(line) or _A_CAPS_PART.match(line)):
            veto_part = False
        if cur is None or "...." in line or _A_RUNNING.match(line):
            continue
        if len(line) < 80 and (e := re.match(r"^Effective(?: [Dd]ate)?(?::\s*|\s+(?=[A-Z][a-z]+\s+\d))(.+)$", line)):
            cur["effective"] = e.group(1).strip()
            continue
        cur["text"].append(line)
    for r in out:
        text = " ".join(r["text"])
        r["text"] = re.sub(r"\s+", " ", re.sub(r"(\w)- (\w)", r"\1\2", text)).strip()
    # "SEE EDUCATION ACCOUNTABILITY & REFORM COMMITTEE.": the summary is under another committee's heading
    return [r for r in out if r["text"] and r["bills"] and not re.match(r"^SEE\b.{0,80}COMMITTEE\b", r["text"])]


def full_page_image(page) -> bool:
    """A scan's page: one picture covers most of it."""
    area = abs(page.rect)
    return any(abs(pymupdf.Rect(im["bbox"]) & page.rect) >= 0.6 * area for im in page.get_image_info())


def amp_lines(pdf: Path, cache: Path, run_ocr: bool = True) -> list[tuple[int, str]]:
    """A book's lines, (page, line): a scanned page's Tesseract reading (cached under ``cache``), a born-digital
    page's own text."""
    from azlex_tools.ocr import ocr

    with pymupdf.open(pdf) as doc:
        n_pages = len(doc)
        pages = [doc[n - 1] for n in range(1, n_pages + 1)]
        scanned = [n for n, p in enumerate(pages, 1) if full_page_image(p)]
        own = {n: str(p.get_text()) for n, p in enumerate(pages, 1) if n not in scanned}
    missing = [n for n in scanned if not ocr.cached(cache, n)]
    if missing and run_ocr:
        ocr.ocr_pdf(pdf, cache, missing, tessdata_dir=Path("data/tessdata"))
    out = []
    for n in range(1, n_pages + 1):
        if n in own:
            text = own[n]
        else:
            hit = ocr.read_cached(cache, n)
            text = hit[0] if hit else ""
        out += [(n, re.sub(r"\s+", " ", unicodedata.normalize("NFKC", l)).strip()) for l in text.split("\n")]
    return out


AZLEX_FROM = 2004  # azleg.gov's books (the spider's) start here; an Arizona Memory book of a later year is not used


def amp_books(manifest: Path) -> list[dict]:
    """The manifest's House and Senate summary books before ``AZLEX_FROM``: node, url, chamber, year, and the special
    sessions a special session's book covers ("Forty-Fifth Leg Fifth and Sixth SS" -> [5, 6]; [] for a regular
    session's). The Key Bill summaries, a selection of the same bills, are left out."""
    import csv

    out = []
    with open(manifest, encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            title, year = r["title"], int(r["year"])
            if r["kind"] != "legislative summary" or year >= AZLEX_FROM or not re.search(r"\b(?:House|Senate)\b", title):
                continue
            specials = []
            if m := re.search(rf"\b((?:{_ORDS})(?:\s+and\s+(?:{_ORDS}))*)\s+SS\b", title, re.I):
                specials = [_ORD[w.lower()] for w in re.findall(_ORDS, m.group(1), re.I)]
            out.append(
                {
                    "node": r["node_id"],
                    "url": r["url"] or AMP_URL.format(node=r["node_id"]),
                    "chamber": "house" if "House" in title else "senate",
                    "year": year,
                    "specials": specials,
                    "title": title,
                }
            )
    return out


@functools.cache
def _session_acts(db: Path, slug: str) -> dict[str, str]:
    """bill ("HB2001") -> chapter of a session's acts."""
    import sqlite3

    con = sqlite3.connect(db)
    return {
        re.sub(r"\s", "", b).upper(): ch
        for ch, b in con.execute(
            "SELECT chapter, bill FROM acts WHERE session_slug = ? AND kind = 'act' AND bill IS NOT NULL", (slug,)
        )
    }


def place(entry: dict, sessions: list[tuple[Path, dict[str, str]]]) -> Path:
    """The session an entry belongs to, of the book's candidates (its own session first, then the year's special
    sessions): the first whose act of the entry's bill has the entry's chapter (or any chapter, when the entry gives
    none); the book's own session when none has."""
    own = sessions[0][0]
    if entry["special"]:  # under the book's "SIXTH SPECIAL SESSION" heading: that session first, the book's own
        # Legislature's before another's (the 1999 House book's "FIRST SPECIAL SESSION" is the 44th's, its "FIFTH" the
        # 43rd's, which had five)
        tag, leg = f"-{_nth(entry['special'])}-special-session", own.name.split("-legislature")[0]
        sessions = sorted(sessions, key=lambda s: (not s[0].name.endswith(tag), not s[0].name.startswith(leg)))
    if entry.get("vetoed"):  # no act: the session of the book's heading over it, else the book's own
        first = sessions[0][0]
        return first if entry["special"] and first.name.endswith(f"-{_nth(entry['special'])}-special-session") else own
    for d, acts in sessions:
        for b in entry["bills"]:
            if b in acts and (entry["chapter"] is None or acts[b] == entry["chapter"]):
                return d
        if entry["chapter"] is None:  # a bill alone names an act of the book's own session only
            break
    return own


def amp_main(manifest: Path, pdf_dir: Path, ocr_dir: Path, root: Path, db: Path, run_ocr: bool = True) -> dict:
    """Writes ``session-summaries.md`` for each session before ``AZLEX_FROM`` an Arizona Memory book covers."""
    by_session: dict[Path, dict[str, tuple[dict, list[dict]]]] = {}
    stats: dict[str, int] = {}
    for book in amp_books(manifest):
        leg, n = 31 + (book["year"] - 1973) // 2, 1 + (book["year"] - 1973) % 2
        own = [session_dir(root, f"{leg}leg", f"{n}R")] if not book["specials"] else []
        own += [session_dir(root, f"{leg}leg", "1R", s) for s in book["specials"]]
        # a book can carry another session's acts: a special session's held the year before (2002's book, the 45th
        # Legislature's second special session of late 2001), or the next session's (the House's "Fifth and Sixth
        # Special Sessions" book of 2002 is its 2003 book, the 46th Legislature's first regular session's too)
        others = [
            *sorted(root.glob(f"{book['year']}/*-special-session")),
            *sorted(root.glob(f"{book['year'] - 1}/*-special-session")),
            *sorted(root.glob(f"{book['year'] + 1}/*-session")),
        ]
        candidates = [d for d in dict.fromkeys(own + others) if d is not None and int(d.parent.name) < AZLEX_FROM]
        if not candidates:
            print(f"{book['node']} ({book['year']} {book['chamber']}): no session directory", file=sys.stderr)
            continue
        sessions = [(d, _session_acts(db, d.name) if db.exists() else {}) for d in candidates]
        found = amp_rows(amp_lines(pdf_dir / f"{book['node']}.pdf", ocr_dir / book["node"], run_ocr))
        # where a book's headers give the chapter (1982 on), one without is a resolution's, a memorial's or a veto's
        if sum(1 for r in found if r["chapter"]) > len(found) / 2:
            found = [r for r in found if r["chapter"] or r["vetoed"] or r.get("chapter_unread")]
        # a vetoed bill has no act to place it by: one under no special session's heading goes to the regular session
        # most of the book's acts are in (321804, listed as the 45th Legislature's fifth and sixth special sessions,
        # is the House's 2003 book: its vetoes are the 46th Legislature's first regular session's)
        placed = [place(r, sessions) for r in found if not r["vetoed"]]
        regular = [d for d in placed if d.name.endswith("-regular-session")]
        home = max(set(regular), key=regular.count) if regular else None
        for r in found:
            d = home if r["vetoed"] and not r["special"] and home else place(r, sessions)
            _, kept = by_session.setdefault(d, {}).setdefault(book["chamber"], (book, []))
            # a session two books cover (2002's fifth special session: its own book and the fifth and sixth's):
            # the first book's entry of a chapter or bill is kept
            if any((r["chapter"] or r["bills"][0]) == (k["chapter"] or k["bills"][0]) for k in kept):
                continue
            kept.append(r)
        stats[f"{book['year']} {book['chamber']} {book['node']}"] = len(found)
    for d, books in sorted(by_session.items()):
        got = [books[c] for c in ("house", "senate") if c in books]
        (d / OUT_NAME).write_text(render(got), encoding="utf-8")
    return stats


def regular_vetoes(found: list[dict], moved: set[int], kept: set[int]) -> None:
    """In place: vetoed entries (no chapter to place them by) that follow, under the same misplaced special-session
    heading, entries moved back to the regular session are the regular session's too. 2004's House book heads its
    index page "SECOND SPECIAL SESSION" and prints no regular-session heading after it, so its "VETOED BILLS" (pp.
    123-24: HB 2085 ... SB 1278, the 2004 regular session's vetoes) were filed under the 2003 special session.
    ``moved`` holds the ids of the entries moved back by their chapters, ``kept`` of those the special session's acts
    confirm; the last of either before a veto decides (an entry neither confirms, "SB 1398" for chapter 196's SB 1389,
    decides nothing)."""
    last_moved = False
    for r in found:
        if id(r) in moved or id(r) in kept:
            last_moved = id(r) in moved
        elif r["vetoed"] and r["special"] and last_moved:
            r["special"] = 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("feeds", type=Path, nargs="*", help="the spider's feeds; a later feed's book replaces an earlier's")
    ap.add_argument("--amp", type=Path, help="an Arizona Memory manifest: write its books before %d instead" % AZLEX_FROM)
    ap.add_argument("--amp-pdfs", type=Path, default=Path("data/research/azmemory_downloads/summaries"))
    ap.add_argument("--amp-ocr", type=Path, default=Path("data/research/azmemory_downloads/ocr"))
    ap.add_argument("--no-ocr", action="store_true", help="use the OCR cache only (a page not in it reads empty)")
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--db", type=Path, default=Path("dist/azlex.sqlite"), help="the index, to check each book's bills")
    ap.add_argument("--min-agreement", type=float, default=0.95)
    args = ap.parse_args(argv)
    if args.amp:
        for book, n in amp_main(args.amp, args.amp_pdfs, args.amp_ocr, args.root, args.db, not args.no_ocr).items():
            print(f"{book}: {n} entries", file=sys.stderr)
        return 0
    books: dict[tuple, dict] = {}
    for feed in args.feeds:
        for r in map(json.loads, open(feed)):
            books[(r["legislature"], r["session"], r["chamber"])] = r
    by_session: dict[Path, list] = {}
    for (leg, session, chamber), book in sorted(books.items()):
        found = rows(Path(book["pdf"]), chamber)
        # a heading can be missed or misplaced ("SECOND SPECIAL SESSION" on 2004's index page, and no regular-session
        # heading after it): an entry whose chapter and bill fit only the regular session's act belongs there
        regular = _acts_bills(args.db, session_dir(args.root, leg, session) or Path("-"))
        moved: set[int] = set()
        kept: set[int] = set()
        for r in found:
            if r["special"] and (d := session_dir(args.root, leg, session, r["special"])):
                if _acts_bills(args.db, d).get(r["chapter"]) not in r["bills"] and regular.get(r["chapter"]) in r["bills"]:
                    r["special"] = 0
                    moved.add(id(r))
                elif r["chapter"] and _acts_bills(args.db, d).get(r["chapter"]) in r["bills"]:
                    kept.add(id(r))
        regular_vetoes(found, moved, kept)
        for special in sorted({r["special"] for r in found}):
            part = [r for r in found if r["special"] == special]
            d = session_dir(args.root, leg, session, special)
            label = f"{leg}/{session}{f' special {special}' if special else ''} {chamber}"
            if d is None:
                print(f"{label}: no session directory, {len(part)} entries left out", file=sys.stderr)
                continue
            share = agreement(part, _acts_bills(args.db, d))
            if not part or (share is not None and share < args.min_agreement):
                print(
                    f"{label}: left out, {len(part)} entries, bills agree {share if share is None else round(share, 3)}",
                    file=sys.stderr,
                )
                continue
            print(
                f"{d}: {chamber} {len(part)} entries, bills agree {share if share is None else round(share, 3)}", file=sys.stderr
            )
            by_session.setdefault(d, []).append((book, part))
    for d, got in by_session.items():
        (d / OUT_NAME).write_text(render(got), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
