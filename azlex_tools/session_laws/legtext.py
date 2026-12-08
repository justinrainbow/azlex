"""Chaptered laws from azleg.gov's HTML, as a session-law tree the index reads like a scanned volume.

A session ends months before its Session Laws volume is printed and scanned. Meanwhile each act's chaptered
version is on azleg.gov (``legtext/57leg/1R/laws/0005.htm``, fetched by ``scripts/spiders/chaptered_laws.py``). Its
markup carries what the volume will print: wording the act adds is ``span.UP`` (shown in capitals) and wording it
strikes is ``span.O`` (struck through). They are written the way the OCR'd volumes are: added wording in capitals,
struck wording as ``~~deleted~~``, one file per act section, the chapter heading in ``chapter.md``::

    ars/2025/57th-legislature-1st-regular-session/session-laws-chaptered-azleg/sections/chapter-5/section-1.md

The volume directory has no Arizona Memory node; each act's ``source_url`` is the page it was read from.

    uv run python -m azlex_tools.session_laws.legtext data/research/legtext/57leg-1R.*.jsonl --year 2025 \\
        --session 57th-legislature-1st-regular-session
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html as htmllib
import json
import re
import sys
from pathlib import Path
from typing import cast

VOLUME_DIR = "session-laws-chaptered-azleg"
WITNESS_DIR = (
    "chaptered-azleg-witness"  # --witness: a second reading of scanned acts (azlex_tools.session_laws.chaptered_witness)
)
_UNIT = re.compile(r"^(?:Section|Sec\.)\s+(\d+)\.\s")
# an act's section amending an earlier session law ("Sec. 9. Laws 2008, chapter 243, section 6, as amended by ..., is
# amended to read:"): the paragraphs after it quote that law's section, unmarked
_AMENDS_SESSION_LAW = re.compile(r"^(?:Section|Sec\.)\s+\d+\.\s+(Laws\s+\d{4},.*)\bto read:$")


def _cited_sections(citation: str) -> frozenset[int]:
    """The section numbers the first citation of "Laws 2008, chapter 243, section 6, as amended by Laws 2012, chapter
    281, section 2, is amended to read:" names (6, not 2): "sections 3 and 4" gives 3 and 4."""
    first = re.split(r",?\s+as\s+amended\b|\s+(?:is|are)\s+amended\b", citation, maxsplit=1)[0]
    m = re.search(r"\bsections?\s+(\d+(?:(?:\s*,\s*|\s+and\s+|\s*,\s*and\s+)\d+)*)", first)
    return frozenset(int(n) for n in re.findall(r"\d+", m.group(1))) if m else frozenset()


_CLOSING = re.compile(
    r"^(APPROVED BY THE GOVERNOR|FILED IN THE OFFICE OF THE SECRETARY OF STATE|"
    r"PASSED BY THE (?:HOUSE|SENATE)|BECAME LAW WITHOUT)\b(.*)$",
    re.I,
)
_BILL = re.compile(r"^(HOUSE|SENATE)\s+(BILL|CONCURRENT RESOLUTION|JOINT RESOLUTION|CONCURRENT MEMORIAL)\s+(\d{4})$", re.I)
_ABBREV = {"BILL": "B.", "CONCURRENT RESOLUTION": "C. R.", "JOINT RESOLUTION": "J. R.", "CONCURRENT MEMORIAL": "C. M."}
# the pages of the legislature's older domain (azleg.state.az.us, to about 2005) head the act outside its paragraphs:
# 1999-2000 in an <h2>, "Chapter 50 - 441R - S Ver of SB1051"; 2001-2004 in a <pre> box, "CHAPTER 100 ... SENATE BILL 1272"
_OLD_H2 = re.compile(r"^Chapter\s+(\d+)\s+-\s+\d+[RS]\s+-\s+[A-Z]{1,2}\s+Ver\s+of\s+([HS])(B|CR|JR|CM)(\d{4})\b", re.I)
_OLD_CODES = {"B": "BILL", "CR": "CONCURRENT RESOLUTION", "JR": "JOINT RESOLUTION", "CM": "CONCURRENT MEMORIAL"}


def _text(node) -> str:
    """One paragraph's text: added wording in capitals, struck wording as ``~~...~~``, hidden markers dropped."""
    out = []
    for child in node.xpath("node()[not(self::comment() or self::processing-instruction())]"):  # Word's <!--[if ...]-->
        if isinstance(child.root, str):
            out.append(child.root)
            continue
        style = (child.attrib.get("style") or "").replace(" ", "")
        cls = (child.attrib.get("class") or "").split()
        if "display:none" in style:
            continue
        inner = _text(child)
        if "O" in cls or "line-through" in style or child.root.tag in ("strike", "s", "del", "stricken"):
            out.append(f"~~{inner.strip()}~~" if inner.strip() else inner)
        elif "UP" in cls or child.root.tag == "added":
            out.append(inner.upper())
        elif child.root.tag == "br":
            out.append(" ")
        else:
            out.append(inner)
    return "".join(out)


def paragraphs(page: str) -> list[tuple[str, bool]]:
    """Each paragraph's text, and whether it lies in quoted statute text: between the page's hidden START_STATUTE
    and END_STATUTE markers, where a "Sec. 2." is the quoted law's, not the act's."""
    # the older domain's pages: its page break "<np>" is no HTML tag, and its colour <font> tags are left open across
    # paragraphs; either makes a parser hold every later paragraph inside one (struck words are in <s>, added in capitals)
    from parsel import Selector  # Scrapy's (the pipeline extra): not needed to run the server

    sel = Selector(text=re.sub(r"</?(?:np|font)\b[^>]*>", "", page, flags=re.I))
    paras, quoted = [], False
    for p in sel.xpath("//body//p"):
        raw = " ".join(p.xpath(".//text()").getall())
        starts, ends = "START_STATUTE" in raw, "END_STATUTE" in raw
        t = re.sub(r"\s+", " ", htmllib.unescape(_text(p)).replace("\xa0", " ")).strip()
        t = re.sub(r"~~\s*~~", "", t).strip()
        # a section renumbered by a floor amendment: "Section <strike>1.</strike>1. Title 41, ..." (2026 ch. 229)
        t = re.sub(r"^((?:Section|Sec\.)\s+)~~\d+\.~~\s*", r"\1", t)
        t = re.sub(r"^(\d+-\d+(?:\.\d+)?)\s+\.\s", r"\1. ", t)  # the older pages' "38-807 . Survivor pensions"
        if t:
            paras.append((t, (quoted or starts) and not (ends and not starts and t.startswith(("Sec.", "Section")))))
        quoted = (quoted or starts) and not ends
    return paras


def _next_section(words: list) -> int | None:
    """The section number a PDF line opens with ("Sec. 5." or "Section 1."), its words unstruck; else None."""
    if len(words) < 2 or words[0][2] or words[1][2] or words[0][1] not in ("Sec.", "Section"):
        return None
    m = re.fullmatch(r"(\d+)\.", words[1][1])
    return int(m.group(1)) if m else None


def pdf_to_html(data: bytes) -> str:
    """A chaptered law's PDF (``laws/0002.pdf``, born-digital) as the page ``paragraphs`` reads: one ``<p>`` per
    paragraph, struck words in ``span.O``. The PDF numbers its lines in the left margin and sets added wording in
    capitals; struck wording has a thin rule drawn through it. A paragraph opens on a first-line indent, after a
    blank line, or on the governor's and Secretary of State's closing lines; a wrapped heading's hanging line
    continues it. All text after the enacting clause is marked as quoted (START_STATUTE): with no markers to
    say where quoted law ends, only the act's next section number may open a unit."""
    import pymupdf

    doc = pymupdf.open(stream=data, filetype="pdf")
    paras: list[list[str]] = []
    act_sec = 0  # the act's last section number that opened a paragraph
    for page in doc:
        h = page.rect.height
        rules = [d["rect"] for d in page.get_drawings() if d["rect"].height < 2.5 and d["rect"].width > 2]
        rows: dict[int, list] = {}
        for x0, y0, x1, y1, word, *_ in cast(list, page.get_text("words")):
            if y1 < 0.07 * h or y0 > 0.92 * h:
                continue  # the running head ("S.B. 1225") and the page number ("- 1 -")
            mid = y0 + 0.55 * (y1 - y0)
            struck = any(
                r.y0 > y0 + 0.25 * (y1 - y0) and r.y1 < y1 - 0.1 * (y1 - y0) and min(r.x1, x1) - max(r.x0, x0) > 0.5 * (x1 - x0)
                for r in rules
            )
            key = next((k for k in rows if abs(k - mid) < 3), round(mid))
            if m := re.fullmatch(r"(Sec\.|Section)\|(\d+\.)", word):
                # a heading whose space the text layer holds as "|" ("Sec.|10.", Laws 2014, ch. 18): two words
                rows.setdefault(key, []).extend([(x0, m.group(1), struck), (x0 + 0.01, m.group(2), struck)])
                continue
            rows.setdefault(key, []).append((x0, word, struck))
        lines = []
        for y in sorted(rows):
            words = sorted(rows[y])
            if words and words[0][1].isdigit() and len(words) > 1 and words[1][0] - words[0][0] > 8 and words[0][0] < 92:
                words = words[1:]  # the line number in the margin
            elif len(words) == 1 and words[0][1].isdigit() and words[0][0] < 92:
                continue
            if words:
                lines.append((y, words))
        if not lines:
            continue
        xs = sorted(round(w[0][0]) for _, w in lines)
        margin = max(set(xs), key=xs.count) if xs else 0
        margin = min(margin, min(xs))
        prev_y = None
        for y, words in lines:
            indent = words[0][0] - margin
            closing = bool(_CLOSING.match(" ".join(w for _, w, _ in words)))
            gap = prev_y is not None and y - prev_y > 20
            # the act's next section set flush left, not indented: a general appropriations act heads each agency's
            # section so ("Sec. 5. ARIZONA STATE BOARD OF ACCOUNTANCY 2025-26", Laws 2025, ch. 233); a session law's
            # section quoted after "is amended to read:" is set the same way and is not the act's
            number = _next_section(words)
            ahead = number is not None and number == act_sec + 1
            quoting = bool(paras) and re.sub(r"<[^>]+>", "", " ".join(paras[-1])).rstrip().endswith("to read:")
            flush = ahead and not quoting
            if not paras or prev_y is None or gap or closing or 20 < indent < 60 or flush:
                paras.append([])
                if number is not None and ahead and (flush or 20 < indent < 60):
                    act_sec = number
            for _, w, struck in words:
                w = htmllib.escape(w)
                paras[-1].append(f'<span class="O">{w}</span>' if struck else w)
            prev_y = y
    out, quoted = [], False
    for p in paras:
        if re.fullmatch(r"-\s*[ivxlc\d]+\s*-", " ".join(p), re.I):
            continue  # a page number set in the text ("- i -" on the cover)
        text = " ".join(p).replace('</span> <span class="O">', " ")  # a struck run is one span
        marker = ""
        if not quoted and re.sub(r"<[^>]+>", "", text).lower().startswith("be it enacted"):
            quoted, marker = True, '<span style="display:none">START_STATUTE</span>'
        out.append(f"<p>{marker}{text}</p>")
    return "<html><body>" + "\n".join(out) + "</body></html>"


def _closing_line(p: str) -> str:
    """ "APPROVED BY THE GOVERNOR MARCH 25, 2025." as the volumes print it: "Approved by the Governor, March 25, 2025."."""
    m = _CLOSING.match(p)
    assert m is not None  # the caller matched it
    head, rest = m.group(1), m.group(2).strip()
    date = re.match(r"([A-Za-z]+)\s+(\d{1,2}),?\s+(\d{4})", rest)
    if date:
        rest = f"{date.group(1).capitalize()} {int(date.group(2))}, {date.group(3)}."
    return f"{head.capitalize().replace('governor', 'Governor').replace('secretary of state', 'Secretary of State')}, {rest}"


def _old_heading(page: str) -> tuple[str | None, str | None]:
    """Chapter and bill ("SENATE BILL 1051") from an older page's <h2> or <pre> heading."""
    from parsel import Selector

    sel = Selector(text=page)
    for h in sel.xpath("//h2//text()").getall():
        if m := _OLD_H2.match(h.strip()):
            house = "HOUSE" if m.group(2).upper() == "H" else "SENATE"
            return m.group(1), f"{house} {_OLD_CODES[m.group(3).upper()]} {m.group(4)}"
    lines = [re.sub(r"\s+", " ", t).strip() for t in "\n".join(sel.xpath("//pre//text()").getall()).splitlines()]
    chapter = next((m.group(1) for t in lines if (m := re.fullmatch(r"CHAPTER\s+(\d+)", t, re.I))), None)
    return chapter, next((t for t in lines if _BILL.match(t)), None)


def convert(page: str, chapter_hint: int | str | None = None) -> tuple[dict, list[tuple[str, str]]] | None:
    """The heading (chapter, bill, title) and the act's sections as (number, text), in print order. ``chapter_hint``:
    the chapter the page's address gives (``laws/0299.htm``), for an older page whose heading is blank (1997)."""
    marked = paragraphs(page)
    paras = [t for t, _ in marked]
    # an older page's own heading first: an act adding a chapter prints that chapter's "CHAPTER 26" as a paragraph
    chapter, old_bill = _old_heading(page)
    if not chapter and chapter_hint is not None and "<FTITLE" in page.upper():
        chapter = str(int(chapter_hint))  # an empty <h2>: not a paragraph's "CHAPTER 26", which may be one it adds
    chapter_from_old = chapter
    if not chapter:
        chapter = next((m.group(1) for p in paras[:40] if (m := re.fullmatch(r"CHAPTER\s+(\d+)", p, re.I))), None)
    if not chapter:
        return None
    bill = next(
        (
            f"{m.group(1)[0].upper()}. {_ABBREV[m.group(2).upper()]} {m.group(3)}"
            for p in paras[:40] + [old_bill or ""]
            if (m := _BILL.match(p))
        ),
        None,
    )
    start = next((i for i, p in enumerate(paras) if _UNIT.match(p) or p.lower().startswith("be it enacted")), None)
    if start is None:
        return None
    head = paras[:start]
    act_at = next((i for i, p in enumerate(head) if p.lower() == "an act"), None)
    title = " ".join(p for p in head[act_at + 1 :] if not p.startswith("(TEXT OF BILL")) if act_at is not None else ""
    if act_at is None:  # 1999-2000: "AN ACT AMENDING ..." in one paragraph
        title = next((p[7:] for p in head if p.upper().startswith("AN ACT ")), "")
    heading = {"chapter": chapter, "bill": bill, "title": f"AN ACT {title.upper()}".strip()}
    units: list[tuple[str, list[str]]] = [("", [])]  # the enacting clause belongs to the chapter heading
    marks = old_bill is None and chapter_from_old is None  # azleg.gov's pages; the older domain's mark no quoted text
    # a session law's section quoted after "Laws 2008, chapter 243, section 6 ... is amended to read:" carries no
    # START_STATUTE marker (2026 ch. 134 sec. 9): a heading with a number the citation names ("Sec. 6.") is the quoted
    # law's, until the act's next section or a heading of another number, which opens a unit as before (only the
    # cited numbers: an act whose quoted text is missing, or whose next section is misprinted, keeps its sections);
    # right after the citation, even a heading with the act's next number is the quoted law's
    cited: frozenset[int] = frozenset()
    right_after = False
    for p, quoted in marked[start:]:
        m = _UNIT.match(p)
        if m and int(m.group(1)) in cited and (right_after or int(m.group(1)) != int(units[-1][0] or 0) + 1):
            m = None  # the quoted law's heading
        # in quoted text only the act's next section number opens a unit, so a page without END_STATUTE loses none
        # the older domain's pages mark no quoted text, so there every section number must be the next one
        elif m and (quoted or not marks) and int(m.group(1)) != int(units[-1][0] or 0) + 1:
            m = None
        right_after = False
        if m:
            amends = _AMENDS_SESSION_LAW.match(p) if marks and not quoted else None
            cited = _cited_sections(amends.group(1)) if amends else frozenset()
            right_after = bool(cited)
        if m:
            units.append((m.group(1), [p]))
        elif _CLOSING.match(p):
            units[-1][1].append(_closing_line(p))
        else:
            units[-1][1].append(p)
    heading["preamble"] = "\n\n".join(units[0][1])
    return heading, [(n, "\n\n".join(lines)) for n, lines in units[1:]]


def _fm(fields: dict) -> str:
    return "---\n" + "".join(f"{k}: {json.dumps(v)}\n" for k, v in fields.items()) + "---\n\n"


def write_act(out: Path, item: dict, year: int) -> int:
    got = convert(item["html"], item.get("chapter"))
    if not got:
        return 0
    heading, units = got
    adir = out / "sections" / f"chapter-{int(heading['chapter'])}"
    adir.mkdir(parents=True, exist_ok=True)
    for old in adir.glob("section-*.md"):
        old.unlink()
    common = {
        "node_id": None,
        "volume_kind": "chaptered-laws",
        "year": year,
        "source": item["source"],
        "source_url": item.get("wayback_url") or item["url"],
        "original_url": item["url"],
        "captured": item.get("timestamp"),
        "sha256": item["sha256"],
        "chapter": heading["chapter"],
        "subchapter": None,
        "article": None,
    }
    body = [f"CHAPTER {heading['chapter']}"] + ([heading["bill"]] if heading["bill"] else []) + [heading["title"]]
    if heading["preamble"]:
        body.append(heading["preamble"])
    (adir / "chapter.md").write_text(_fm({**common, "section": None, "pages": []}) + "\n\n".join(body) + "\n")
    for n, text in units:
        (adir / f"section-{n}.md").write_text(_fm({**common, "section": n, "pages": []}) + text + "\n")
    return len(units)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("feeds", nargs="+", type=Path, help="chaptered_laws spider feeds (JSONL); later feeds win")
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--session", required=True, help="session slug, e.g. 57th-legislature-1st-regular-session")
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument(
        "--witness",
        action="store_true",
        help="for a session read from its scanned volume: write the acts as a second reading the index checks the"
        " scans against (azlex_tools.session_laws.chaptered_witness), not as acts",
    )
    args = ap.parse_args(argv)
    items: dict[int, dict] = {}
    for f in args.feeds:
        for line in f.read_text().splitlines():
            if line.strip():
                it = json.loads(line)
                items[it["chapter"]] = it
    for it in items.values():
        # a PDF the spider kept is read again, so a change to pdf_to_html reaches the acts without a new crawl
        pdf = Path(it["pdf"]) if it.get("pdf") else None
        if pdf and pdf.exists() and hashlib.sha256(data := pdf.read_bytes()).hexdigest() == it["sha256"]:
            it["html"] = pdf_to_html(data)
    out = args.root / str(args.year) / args.session / (WITNESS_DIR if args.witness else VOLUME_DIR)
    out.mkdir(parents=True, exist_ok=True)
    sources = sorted({it["source"] for it in items.values()})
    (out / "README.md").write_text(
        _fm(
            {
                "node_id": None,
                "volume_kind": "chaptered-laws",
                "year": args.year,
                "page_count": None,
                "volume_title": f"Chaptered laws, {args.year} ({args.session.replace('-', ' ')}), azleg.gov",
                "source_url": "https://www.azleg.gov/",
                "sources": sources,
                "written": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
            }
        )
        + "The chaptered versions on azleg.gov, read before the printed Session Laws volume exists. "
        "Each act's files name the page they came from.\n"
    )
    n_acts = n_units = 0
    for c in sorted(items):
        u = write_act(out, items[c], args.year)
        n_acts += bool(u)
        n_units += u
        if not u:
            print(f"chapter {c}: not read", file=sys.stderr)
    print(json.dumps({"acts": n_acts, "units": n_units, "dir": str(out)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
