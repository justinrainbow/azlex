"""The Secretary of State's Legislative Filings: every act the Governor approved (or that became law), as the Secretary
of State filed it, one table per session from 1996: bill, chapter, date approved, date filed, subject, effective date
and a link to the chaptered PDF.

The pages (apps.azsos.gov/apps/publicservices/LegislativeFilings/BillSearch.aspx?sid=N) sit under a path the host's
robots.txt disallows, so code does not fetch them: they were saved from the maintainer's own browser (2026-11-16) as
``data/research/sos/legislative_filings/pages/sid_N.html``, beside the session list the allowed index page gives
(``sessions.json``). This module reads them; nothing is fetched.

    uv run python -m azlex_tools.session_laws.sos_filings            # writes filings.jsonl and prints a check against the index
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path("data/research/sos/legislative_filings")
BASE = "https://apps.azsos.gov/apps/publicservices/LegislativeFilings/"
_ORD = {w: i for i, w in enumerate(
    "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth".split(), 1)}  # fmt: skip
_TENS = {"forty": 40, "fifty": 50, "sixty": 60}
_TENTHS = {"fortieth": 40, "fiftieth": 50, "sixtieth": 60}
_ROW = re.compile(r"<tr[^>]*>\s*(<td(?:(?!</?tr\b).)*)", re.S | re.I)  # to the next row's start: never past it
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S | re.I)


def _ordinal(words: str) -> int | None:
    """ "Fifty-seventh" -> 57, "Forty-second" -> 42, "Fifty-eight" (the page's own slip) -> 58."""
    w = words.lower().replace("–", "-").replace(" ", "-")
    if w in _TENTHS:  # "Fiftieth"
        return _TENTHS[w]
    tens, _, unit = w.partition("-")
    if tens not in _TENS:
        return None
    unit = {"eight": "eighth", "nine": "ninth", "nineth": "ninth"}.get(unit, unit)  # the pages' own spellings
    return _TENS[tens] + (_ORD.get(unit, 0) if unit else 0)


def _suffix(n: int) -> str:
    return "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")


def session_slug(label: str) -> str | None:
    """ "Fifty-second Legislature - Second Regular Session (2016)" -> "52nd-legislature-2nd-regular-session"."""
    m = re.match(r"\s*([A-Za-z]+(?:[-–\s][A-Za-z]+)?)\s+Legislature\s*[-–]?\s*([A-Za-z]+)[\s-]*[-–]?\s*(Regular|Special)", label)
    if not m:
        return None
    leg, nth = _ordinal(m[1]), _ORD.get(m[2].lower())
    if not leg or not nth:
        return None
    return f"{leg}{_suffix(leg)}-legislature-{nth}{_suffix(nth)}-{m[3].lower()}-session"


def _date(text: str) -> str | None:
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{2,4})", text.strip())
    if not m:
        return None
    y = int(m[3])
    y += 1900 if y >= 90 and y < 100 else 2000 if y < 100 else 0
    try:
        return dt.date(y, int(m[1]), int(m[2])).isoformat()
    except ValueError:  # a date no calendar has ("02/30/05"): unread, not the whole page's read stopped
        return None


def _bill(text: str) -> str | None:
    """A bill as the index writes it: "HB_2211", "HB2819W/", "JB2335" (a J read for an H) -> "HB2211", "HB2819", "HB2335"."""
    b = re.sub(r"[\s_]+", "", text).upper()
    if re.fullmatch(r"\d{4}", b):  # a number alone: 1xxx a Senate bill, 2xxx a House bill
        return ("SB" if b.startswith("1") else "HB") + b
    m = re.match(r"([A-Z]{1,3})(\d{4})", b)
    if not m:
        return b or None
    kind = {"JB": "HB"}.get(m[1], m[1])
    return kind + m[2]


def rows(page: str) -> list[dict]:
    """The filings table's rows: {bill, chapter, pdf, approved, filed, subject, effective, effective_date}."""
    i = page.find("FilingsGridView")
    if i < 0:
        return []
    table = page[i : page.find("</table>", i)]
    out = []
    for r in _ROW.finditer(table):
        cells = _CELL.findall(r[1])
        if len(cells) < 7:
            continue
        text = [" ".join(html.unescape(re.sub(r"<[^>]+>", " ", c)).split()) for c in cells]
        href = re.search(r'href="([^"]+)"', cells[2])
        chapter = re.fullmatch(r"CH\s*(\d+)", text[1], re.I)
        # the PDF's own number where the printed one disagrees (2000 and 2001 print CH28 twice; the second links CH_29)
        if href and (pdf_ch := re.search(r"CH_0*(\d+)\.pdf", href[1], re.I)):
            chapter = pdf_ch
        out.append({
            "bill": _bill(text[0]),
            "chapter": int(chapter[1]) if chapter else None, "chapter_printed": text[1] or None,
            "pdf": (href[1] if re.match(r"https?://", href[1]) else BASE + href[1]) if href else None,
            "approved": _date(text[3]), "filed": _date(text[4]), "subject": text[5] or None,
            "effective": text[6] or None, "effective_date": _date(text[6]),
        })  # fmt: skip
    return out


def read_all(root: Path = ROOT) -> list[dict]:
    sessions = {s["sid"]: s for s in json.loads((root / "sessions.json").read_text())}
    out = []
    for p in sorted((root / "pages").glob("sid_*.html"), key=lambda p: int(p.stem[4:])):
        sid = int(p.stem[4:])
        s = sessions.get(sid, {})
        slug = session_slug(s.get("session", ""))
        for r in rows(p.read_text(errors="replace")):
            out.append({"sid": sid, "session": s.get("session"), "session_slug": slug, "page_url": s.get("url"), **r})
    return out


def check(con: sqlite3.Connection, filings: list[dict]) -> dict:
    """Each filing against the index's act of that session and chapter: bill, approval date and effective date."""
    c: dict = {"filings": len(filings), "no_slug": 0, "session_not_indexed": 0, "no_act": 0, "matched": 0,
               "bill_differs": 0, "signed_differs": 0, "signed_missing_ours": 0, "examples": {}}  # fmt: skip
    have = {s for (s,) in con.execute("SELECT DISTINCT session_slug FROM acts")}
    for f in filings:
        if not f["session_slug"]:
            c["no_slug"] += 1
            continue
        if f["session_slug"] not in have:
            c["session_not_indexed"] += 1
            continue
        act = con.execute(
            "SELECT bill, signed_date FROM acts WHERE session_slug = ? AND kind = 'act' AND CAST(chapter AS INTEGER) = ?",
            (f["session_slug"], f["chapter"]),
        ).fetchone()
        if not act:
            c["no_act"] += 1
            c["examples"].setdefault("no_act", []).append((f["session_slug"], f["chapter"], f["bill"]))
            continue
        c["matched"] += 1
        bill, signed = act
        if bill and f["bill"] and re.sub(r"\W", "", bill).upper() != f["bill"]:
            c["bill_differs"] += 1
            c["examples"].setdefault("bill_differs", []).append((f["session_slug"], f["chapter"], bill, f["bill"]))
        if not signed and f["approved"]:
            c["signed_missing_ours"] += 1
        elif signed and f["approved"] and signed != f["approved"]:
            c["signed_differs"] += 1
            c["examples"].setdefault("signed_differs", []).append((f["session_slug"], f["chapter"], signed, f["approved"]))
    # the other way: each indexed act of a session the filings cover with no filing of its chapter (a short list on
    # either side shows only from both directions)
    filed: dict[str, set] = {}
    for f in filings:
        if f["session_slug"] and f["chapter"] is not None:
            filed.setdefault(f["session_slug"], set()).add(f["chapter"])
    covered = {f["session_slug"] for f in filings if f["session_slug"]} | set(filed)
    c["acts_not_filed"] = 0
    for slug in sorted(covered & have):
        for (ch,) in con.execute(
            "SELECT CAST(chapter AS INTEGER) FROM acts WHERE session_slug = ? AND kind = 'act' AND chapter GLOB '[0-9]*'",
            (slug,),
        ):
            if ch not in filed.get(slug, set()):
                c["acts_not_filed"] += 1
                c["examples"].setdefault("acts_not_filed", []).append((slug, ch))
    c["examples"] = {k: v[:8] for k, v in c["examples"].items()}
    return c


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--db", type=Path, default=Path("dist/azlex.sqlite"))
    args = ap.parse_args(argv)
    filings = read_all(args.root)
    tmp = args.root / "filings.jsonl.tmp"  # written whole, then moved: a stopped run leaves the last file as it was
    with tmp.open("w") as fh:
        for f in filings:
            fh.write(json.dumps(f) + "\n")
    tmp.replace(args.root / "filings.jsonl")
    print(f"{len(filings)} filings from {len({f['sid'] for f in filings})} sessions -> {args.root / 'filings.jsonl'}")
    if args.db.exists():
        con = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
        print(json.dumps(check(con, filings), indent=1, default=str), file=sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
