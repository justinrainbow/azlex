"""The Joint Legislative Budget Committee's fiscal notes azleg.gov posted for bills (``legtext/<NN>leg/<n><R|S>/fiscal/``),
as the bill-text crawl saved them from Wayback (``data/research/legtext/files/<NN>leg_<n><R|S>/fiscal/``): written beside
each session as ``fiscal-notes.md`` (one JSON object a line).

A note prints a header ("BILL # HB 2035", "TITLE:", "SPONSOR:", "STATUS: As Amended by Senate APPROP", "PREPARED BY:")
and then its description and estimated impact; the header's fields are kept where legible, the text whole. The bill is
the file name's ("HB2035.DOCX.htm", "hb2016.doc.htm"), the one azleg.gov posted the note under: a header can misprint it
("BILL # SB 2217" in HB2217.DOCX.htm, 2025) or name a companion first ("BILL # HB 2454 & HCR 2011" in hcr2011.htm,
1998). JLBC staff's estimate, not the bill's text.

    uv run python -m azlex_tools.bill_status.bill_status_fiscal_notes data/research/legtext/files --root ars --write
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import cast

from azlex_tools import frontmatter
from azlex_tools.bill_status import bill_texts
from azlex_tools.bill_status.bill_status_amendments import _text, clean


def _pdf_lines(p: Path) -> str:
    """A PDF's text rebuilt from its words' places: some notes' text layers hold each line in pieces a column-width
    long, in an order that cuts words ("Estimated Imp" ... "pact"); words are grouped by line and read left to right.
    2016's notes print each line twice, clipped and whole, so a clipped copy lies inside a word already read ("BY:"
    and "B" at its place) and a word's pieces abut with no space between ("Ritl" "and", "assis" "tance;"): on such a
    page the copies are dropped and the abutting pieces joined. Elsewhere abutting words are a table's cells, kept apart."""
    import pymupdf

    out = []
    try:
        for page in pymupdf.open(p):
            lines: dict[int, list] = {}
            for x0, y0, x1, y1, word, *_ in cast(list, page.get_text("words")):
                lines.setdefault(round(y1 / 3), []).append((x0, x1, word))
            read = [_read_line(sorted(lines[key])) for key in sorted(lines)]
            clipped = sum(n for _, n in read) >= 5
            out += [(_read_line(sorted(lines[key]), clipped)[0] if clipped else t) for key, (t, _) in zip(sorted(lines), read)]
            out.append("")
    except Exception:  # noqa: BLE001 - a damaged capture is skipped, not fatal
        return ""
    return "\n".join(out)


def _read_line(words: list, clipped: bool = False) -> tuple[str, int]:
    """One line's words left to right, and the number of clipped copies in it (words inside the one before)."""
    text, end, start, copies = "", None, 0.0, 0
    for x0, x1, word in words:
        if end is not None and text and x1 <= end + 0.5 and x0 >= start - 0.5:
            copies += 1
            if clipped:
                continue
        if clipped and end is not None and text and end - 0.5 <= x0 < end + 0.3:
            text += word
        elif end is not None and x0 < end - 0.5 and text:
            # a clipped piece repeats the edge of the next one ("Imp" + "pact"): join, dropping the overlap
            k = next((k for k in range(min(len(word), 4), 0, -1) if text.endswith(word[:k])), 0)
            text += word[k:]
        else:
            text += (" " if text else "") + word
        if end is None or x1 > end:
            start = x0
        end = x1 if end is None else max(end, x1)
    return text, copies


OUT_NAME = "fiscal-notes.md"
_FILE = re.compile(rf"^(?P<bill>{bill_texts.MEASURE}\s?\d{{4}})(?P<rest>.*?)\.(?:html?|pdf)$", re.I)
# the header's labels, a colon after each, spaced at times ("TITLE : ASRS; retirement window", 1999)
_LABEL = {
    "title": r"(?<!BILL )TITLE",
    "sponsor": r"SPONSORS?",
    "status": r"STATUS",
    "requested_by": r"REQUESTED\s+BY",
    "prepared_by": r"PREPARED\s+BY",
}
_NEXT = r"BILL\s*#?\s*TITLE\s*:|" + "|".join(rf"{x}\s*:" for x in _LABEL.values())
# what follows the header: its first section's heading, or the figures' table ("FISCAL YEAR 2001 2002 2003", "FISCAL
# ANALYSIS"), as capitalized (a title's "revised statutes" or a "Fiscal Analyst" after a name is not one)
_BODY = r"(?-i:REVISED|(?:DESCRIPTION|Description|EXPLANATION|Explanation|ESTIMATED|Estimated|ANALYSIS|Analysis|FISCAL)\b)"
# a field's value runs to the next label or the body; an empty one (a label straight after another, as a PDF's layout
# reorders the header: "REQUESTED BY: PREPARED BY: FISCAL YEAR ...") is no value
_FIELD = {
    k: re.compile(rf"{label}\s*:\s*(?!{_NEXT}|{_BODY})(.+?)\s*(?={_NEXT}|{_BODY}|$)", re.I | re.S) for k, label in _LABEL.items()
}
# a later note's PDF layout prints its title before the label, or the title's first line before it and the rest
# after ("# HB 2271 tax deduction; 529 education plans BILL TITLE: SPONSOR:", "# HB 2101 ASRS; terminated employees;
# contributiosn BILL TITLE: refunds SPONSOR:"), a companion's number beside its own ("# HB 2111/HCR 2004 ..."), and in
# 2009-2014 without the "#" ("HB 2043 corporations and LLC omnibus BILL # TITLE: SPONSOR:", "Fiscal Note HB 2581 STOs;
# credits; administration BILL # TITLE:")
_NUMBER = r"[HS]\.?\s*[BCJMR]+\.?\s*\d{4}"
_TITLE_FIRST = re.compile(
    rf"(?:^|#|Fiscal\s+Note)\s*{_NUMBER}(?:\s*[/&]\s*{_NUMBER})?\s+(.+?)\s+BILL\s*#?\s*TITLE\s*:\s*(.*?)\s*(?={_NEXT}|{_BODY}|$)",
    re.I | re.S,
)


def _flat(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip(" :;.")


def read_file(p: Path, url: str | None = None) -> dict | None:
    m = _FILE.match(p.name)
    if not m:
        return None
    raw = _pdf_lines(p) if p.suffix.lower() == ".pdf" else ""
    text = clean(raw if len(raw.strip()) >= 80 else _text(p))
    if len(text) < 80:
        return None
    text = re.sub(r"[ \t]*(?<!\n)\n(?!\n)[ \t]*", " ", text)  # the page's line breaks, one word a line at times
    head = text[:1200]
    fields = header_fields(head)
    bill = re.sub(r"[\s.]", "", m.group("bill")).upper()
    return {"bill": bill, **fields, "revised": bool(REVISED.search(head)), "text": text, "file": p.name,
            "url": url}  # fmt: skip


# a status as the notes print it, at the end of a title its sponsor and status ran into
_STATUS_AT_END = re.compile(
    r"^(?P<title>.+?)\s+(?P<sponsor>[A-Z][A-Za-z'\-]+)\s+"
    r"(?P<status>As Introduced|(?:House|Senate) Engrossed|As (?:Amended|Passed|Transmitted)\b.*|Conference\b.*)$"
)


def header_fields(head: str) -> dict:
    """The header's title, sponsor, status, requester and author from a note's first characters. A 2004-2008 PDF layout
    prints the sponsor and status after the title and their labels empty after them ("TITLE: ASRS; retiree health
    insurance Arzberger As Introduced SPONSOR: STATUS: REQUESTED BY: Senate", 2004 sb1176): the title's end is read as
    the sponsor's surname and the status where both labels are empty."""
    fields = {k: ((_flat(x.group(1))[:200] or None) if (x := rx.search(head)) else None) for k, rx in _FIELD.items()}
    if x := _TITLE_FIRST.search(head):
        fields["title"] = _flat(f"{x.group(1)} {x.group(2)}")[:200] or None
    if (
        (title := fields.get("title"))
        and not fields.get("sponsor")
        and not fields.get("status")
        and re.search(r"SPONSORS?\s*:\s*STATUS\s*:", head, re.I)
        and (x := _STATUS_AT_END.match(title))
    ):
        fields.update(title=x["title"], sponsor=x["sponsor"], status=x["status"])
    return fields


# the header's REVISED, printed spaced out at times ("R E V I S E D", 2001 hb2475r)
REVISED = re.compile(r"\bREVISED\b|\bR E V I S E D\b")


def read_session(folder: Path, urls: dict[str, str]) -> list[dict]:
    d = folder / "fiscal"
    if not d.is_dir():
        return []
    return [r for p in sorted(d.iterdir()) if (r := read_file(p, urls.get(str(p))))]


def _urls(log: Path = bill_texts.LEGTEXT_LOG) -> dict[str, str]:
    return bill_texts.wayback_urls(lambda line: "/fiscal/" in line and '"wayback_url"' in line, log)


def render(slug: str, year: int, rows: list[dict], folder: str) -> str:
    fm = {"kind": "fiscal-notes", "session": slug, "year": year, "version": 1,
          "source": f"azleg.gov's fiscal notes ({folder}, as the bill-text crawl saved them)",
          "notes": len(rows), "bills": len({r["bill"] for r in rows})}  # fmt: skip
    out = [frontmatter.dump(fm), "",
           "The Joint Legislative Budget Committee's fiscal notes azleg.gov posted for the session's bills "
           "(`azlex_tools.bill_status.bill_status_fiscal_notes`): the header's bill, title, sponsor, status and author where "
           "legible, and the text. JLBC staff's estimate, not the bill's. One JSON object a line.", ""]  # fmt: skip
    for r in sorted(rows, key=lambda r: (r["bill"][:1], int(re.sub(r"\D", "", r["bill"]) or 0), r["file"])):
        out.append(json.dumps(r, ensure_ascii=False))
    return "\n".join(out) + "\n"


def load_session(path: Path) -> tuple[dict, list[dict]]:
    fm, body = frontmatter.read(path)
    return fm, [json.loads(line) for line in body.splitlines() if line.startswith("{")]


def main(argv: list[str] | None = None) -> int:
    return bill_texts.session_main(
        argv,
        __doc__,
        read_session=read_session,
        render=render,
        out_name=OUT_NAME,
        max_legislature=None,
        urls=_urls,
        describe=lambda rows: f"{len(rows)} fiscal notes on {len({r['bill'] for r in rows})} bills",
    )


if __name__ == "__main__":
    raise SystemExit(main())
