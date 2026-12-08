"""Session-law amendments from Legislative Council's "Affected Session Laws".

Council publishes, cumulatively, every section of a session law that a later act amended, repealed or added to
(``www.azleg.gov/alisPDFs/council/2024_Affected_Session_Laws.pdf``, fetched by ``scripts/spiders/council_memos.py``).
Part I lists them by the amending act's year and session, one line each:

    1979
    L74, ch 11, sec 5 ............ Amended ............ Ch 141
      (as am by L75, ch 45, sec 1 & L77, ch 122, sec 1)
    First Special Session
    L80, 2SS, ch 2, sec 9 ........ Repealed ........... Ch 1

The 2026 edition is a scan whose text layer leaves out the year headings; they are read from the page image by
tesseract and put back among the lines by their height on the page.

The December 2000 and September 2004 editions are scans of an older layout, which the current reader cannot use:
the table is the same, but the dotted leaders spoil the text layer. They are read from the page images by
tesseract (``--older``) and parsed by ``older_rows``; Part I as above and Part II (the same entries by the target
law's year, ``L81, ch 321, sec 11 ... Amended by L82, ch 6``). Each reading is noisy, so an entry the current edition
lacks is added only when two readings (the two parts of one edition, or the two editions) give it alike; its note
says which edition. The 2000 edition's Part I ends at 2000, the 2004 edition's at 2004.

Written as ``ars/session-laws-affected.md``; the index checks its own session-law changes against it and adds the
ones the act's text did not give (``index.reconcile_session_laws``).

    uv run python -m azlex_tools.session_laws.affected_laws data/research/council/2024_Affected_Session_Laws.pdf --root ars \\
        --url https://www.azleg.gov/alisPDFs/council/2024_Affected_Session_Laws.pdf
    uv run python -m azlex_tools.session_laws.affected_laws data/research/council/2026_Affected_Session_Laws.pdf --root ars --merge \\
        --url https://www.azleg.gov/alisPDFs/council/2026_Affected_Session_Laws.pdf \\
        --older "$AZLEX_DOWNLOADS/files/339329.pdf" --older "$AZLEX_DOWNLOADS/files/321688.pdf"
"""

from __future__ import annotations

import argparse
import difflib
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, cast

import pymupdf

from azlex_tools import frontmatter
from azlex_tools.session_laws.acts import sections_in_list

OUT_NAME = "session-laws-affected.md"
FIELDS = ["year", "session", "chapter", "action", "target_year", "target_session", "target_chapter", "target_section", "note"]
_ORD = {
    w: i for i, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth".split(), 1)
}
_YEAR = re.compile(r"^(19[789]\d|20\d\d)$")
_SESSION = re.compile(r"^(\w+)\s+Special\s+Session$", re.I)
_ENTRY = re.compile(
    r"^\{?\s*L\s*(\d{2}),\s*(?:(\d{1,2})\s*SS,\s*)?ch\s*(\d{1,3})(?:,\s*(\d{1,2})\s*SS)?(?:,\s*secs?\.?\s*(.+?))?\s*"
    r"(?:\(as am[^)]*\)?\s*)?[.…]{2,}\s*(Amended|Repealed|Added|Renumbered|Transferred)\w*(?:\s+and\s+[a-z ]+?)?\s*[.…]{2,}\s*Ch\s*(\d{1,3})\b",
    re.I,
)


def _unscan(line: str) -> str:
    """The 2026 scan's misreadings: "Am.ended", "lSS", "Ll 7" / "L 1 7" / "L2 l" for L17 and L21, "ch 3 09"."""
    line = re.sub(r"(?<=[A-Za-z])\.(?=[a-z])", "", line)
    line = re.sub(r"\b[lI](?=SS\b)", "1", line)
    line = re.sub(
        r"\bL\s*([\dlI])\s*([\dlI])(?=,)", lambda m: "L" + (m.group(1) + m.group(2)).replace("l", "1").replace("I", "1"), line
    )
    return re.sub(r"(?i)\b(ch)\s+(\d{1,2}) (\d{1,2})(?=,)", r"\1 \2\3", line)


def _year(two: str, amending: int) -> int:
    y = 2000 + int(two)
    return y if y <= amending else 1900 + int(two)


def _heading_years(page: pymupdf.Page, dpi: int = 200) -> list[tuple[float, str]]:
    """(top, "1979") for each year the page image shows alone on its line, read by tesseract as sparse text."""
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "page.png"
        page.get_pixmap(dpi=dpi).save(png)
        tsv = subprocess.run(["tesseract", str(png), "-", "--psm", "11", "tsv"], capture_output=True, text=True).stdout
    words = [
        (int(r[7]), int(r[9]), r[11].strip())
        for r in (r.split("\t") for r in tsv.splitlines()[1:])
        if len(r) > 11 and r[11].strip()
    ]
    return [
        (top * 72 / dpi, w)
        for top, h, w in words
        if _YEAR.match(w) and not any(abs(t2 - top) < h / 2 for t2, _, w2 in words if w2 is not w)
    ]


def _scanned(page: pymupdf.Page) -> bool:
    return any(
        (i["bbox"][2] - i["bbox"][0]) * (i["bbox"][3] - i["bbox"][1]) > 0.9 * page.rect.width * page.rect.height
        for i in page.get_image_info()
    )


def _lines(pdf: Path) -> list[str]:
    doc = pymupdf.open(pdf)
    if not _scanned(doc[0]):
        return [l.strip() for page in doc for l in cast(str, page.get_text()).split("\n") if l.strip()]
    out = []  # a scan: each page's lines in order, with the headings its text layer left out read from the image
    for page in doc:
        found = [
            (l["bbox"][1], "".join(s["text"] for s in l["spans"]).strip())
            for b in cast(dict, page.get_text("dict"))["blocks"]
            for l in b.get("lines", [])
        ]
        found = [(y, t) for y, t in found if t]
        if "Part I" in out or any(t == "Part I" for _, t in found):
            have = [y for y, t in found if _YEAR.match(t)]
            found += [(y, t) for y, t in _heading_years(page) if all(abs(y - h) > 8 for h in have)]
        out += [t for _, t in sorted(found, key=lambda x: x[0])]
    return out


def rows(pdf: Path) -> list[dict]:
    """Part I's rows, one per target section ("secs 3 through 5" is three)."""
    lines = _lines(pdf)
    start = next(i for i, l in enumerate(lines) if l == "Part I")
    out, year, session, note_open = [], None, "regular", False
    for line in lines[start + 1 :]:
        if line.startswith("Part II"):
            break
        line = _unscan(line)
        if _YEAR.match(line):
            year, session = int(line), "regular"
            continue
        if (m := _SESSION.match(line)) and m.group(1).lower() in _ORD:
            session = f"special-{_ORD[m.group(1).lower()]}"
            continue
        m = _ENTRY.match(line)
        if not m or not year:
            if out and (line.startswith("(") or note_open):  # "(as am by L75, ch 45, sec 1 & L77, ch 122, sec 1)"
                out[-1]["note"] = f"{out[-1]['note']} {line}".strip()
                note_open = out[-1]["note"].count("(") > out[-1]["note"].count(")")
            continue
        note_open = False
        secs = sections_in_list(re.sub(r"-", " through ", (m.group(5) or "").replace("&", " and "))) if m.group(5) else [None]
        special = m.group(2) or m.group(4)  # "L80, 2SS, ch 2" or "L80, ch 253, 2SS"
        for s in secs:
            out.append(
                {
                    "year": year,
                    "session": session,
                    "chapter": m.group(7),
                    "action": m.group(6).lower(),
                    "target_year": _year(m.group(1), year),
                    "target_session": f"special-{special}" if special else "regular",
                    "target_chapter": m.group(3),
                    "target_section": s,
                    "note": "",
                }
            )
    return out


# --- the older editions (Dec 2000, Sep 2004): scanned, read by tesseract ---------------------------------------------

_D = r"[0-9OoIl|!]"  # a digit as tesseract misreads it (l, I and | for 1; O for 0)
_DIGIT_FIX = str.maketrans("OoIl|!i]", "00111111")
_SEC_WORD = r"[sS][eEcCoOB€9][eEcC]s?\.?"
_OLD_HEAD = re.compile(
    rf"^[{{(\[\\|]*\s*[Ll]\s*({_D}\s?{_D})[,.;]?\s*(?:({_D})\s*SS[,.;]?\s*)?[cC][hH]?\.?[,.;]?\s*({_D}{{1,3}})\b[,.;]?\s*"
    rf"(?:({_D})\s*SS[,.;]?\s*)?(?:{_SEC_WORD}\s*([0-9lI][0-9lI\]]*(?:\s*(?:-|&|,|and|through)\s*[0-9lI][0-9lI\]]*)*))?"
)
_OLD_TAIL1 = re.compile(rf"\b[Cc][hb][i.:']?\s*({_D}\s?{_D}?\s?{_D}?)[\]|./,;:' ]*$")
_OLD_TAIL2 = re.compile(
    rf"\b(?P<act>Am\w*|AM\w*|Re\w*|Ad\w*)\b[^A-Za-z]*?\s*(?:\w+\s+)?\bb\S{{0,3}}\s*[Ll]\s*(?P<y>{_D}\s?{_D})[,.;]?\s*"
    rf"(?:(?P<s>{_D})\s*SS[,.;]?\s*)?[cC][hH]?\.?[,.;]?\s*(?P<c>{_D}\s?{_D}?\s?{_D}?)[\]|.]?\s*$"
)
_PART = re.compile(r"^Part\s+(I|II|Il|I1|lI|l1|11)$")
_OLD_YEAR = re.compile(r"^[1Il2][9g0O][0-9OolIi]{2}$")


def _num(token: str) -> str:
    return re.sub(r"\s+", "", token).translate(_DIGIT_FIX)


def _act(word: str) -> str | None:
    w = word.lower()
    if w.startswith("am"):
        return "amended"
    if w.startswith("rep"):
        return "repealed"
    if w.startswith("ad") and len(w) > 2:
        return "added"
    return None


def _amending_year(two: str) -> int:
    n = int(two)
    return 2000 + n if n <= 30 else 1900 + n


def _ocr_page(png: bytes) -> str:
    env = {**os.environ, "OMP_THREAD_LIMIT": "1"}
    return subprocess.run(["tesseract", "stdin", "stdout", "--psm", "4"], input=png, capture_output=True, env=env).stdout.decode(
        "utf-8", "replace"
    )


def _text_headings(page: pymupdf.Page) -> list[tuple[float, str]]:
    """(how far down the page, "1994") for each year the page's own text layer has alone on a line; the layer's
    headings are clean where its columns are not."""
    found = [
        (l["bbox"][1] / page.rect.height, "".join(sp["text"] for sp in l["spans"]).strip())
        for b in cast(dict, page.get_text("dict"))["blocks"]
        for l in b.get("lines", [])
    ]
    return [(y, t) for y, t in found if _YEAR.match(t)]


def _ocr_lines(pdf: Path, cache: Path | None = None, workers: int = 6) -> list[str]:
    """Each page's lines in order, from tesseract on the page image at 300 dpi (psm 4); pages kept in ``cache`` if given.
    A year heading the text layer has and tesseract lost is put back at the same height on the page."""
    doc = pymupdf.open(pdf)
    texts: dict[int, str] = {}
    todo = []
    for i in range(len(doc)):
        hit = cache / f"{pdf.stem}_p{i:03d}.txt" if cache else None
        if hit and hit.exists():
            texts[i] = hit.read_text(encoding="utf-8")
        else:
            todo.append(i)
    with ThreadPoolExecutor(workers) as pool:
        futures = {i: pool.submit(_ocr_page, doc[i].get_pixmap(dpi=300).tobytes("png")) for i in todo}
        for i, f in futures.items():
            texts[i] = f.result()
            if cache:
                cache.mkdir(parents=True, exist_ok=True)
                (cache / f"{pdf.stem}_p{i:03d}.txt").write_text(texts[i], encoding="utf-8")
    out: list[str] = []
    for i in sorted(texts):
        page = [l.strip() for l in texts[i].split("\n") if l.strip()]
        for y, year in _text_headings(doc[i]):
            if year not in page:
                page.insert(min(round(y * len(page)), len(page)), year)
        out += page
    return out


def _old_edition(lines: Sequence[str]) -> str:
    """The edition's last amending year, from the running head "AFFECTED SESSION LAWS 1978 - 2000"."""
    for l in lines:
        if m := re.match(r"^AFFECTED SESSION LAWS\s+1978\s*-\s*([2Z][0O]{2}[0-9O])$", l):
            return _num(m.group(1).replace("Z", "2"))
    return "older"


def _old_cite(m: re.Match, amending: int) -> dict[str, Any] | None:
    two = _num(m.group(1))
    if len(two) != 2 or not two.isdigit():
        return None
    special = _num(m.group(2) or m.group(4) or "")
    chapter = _num(m.group(3))
    if not chapter.isdigit() or int(chapter) == 0 or (special and (not special.isdigit() or int(special) == 0)):
        return None  # a special session is "1SS" to "9SS"; "OSS" is a misread
    secs: list[str | None] = [None]
    if m.group(5):
        listed = re.sub(r"(?<=\d)\]", "1", m.group(5).replace("&", " and ")).replace("l", "1").replace("I", "1")
        listed = re.sub(r"\s*-\s*", " through ", listed)
        secs = list(sections_in_list(listed)) or [None]
    return {
        "target_year": _year(two, amending),
        "target_session": f"special-{special}" if special else "regular",
        "target_chapter": chapter,
        "secs": secs,
    }


def _old_part_one(lines: Sequence[str]) -> list[dict]:
    """Part I of an older edition: a line's citation, its action and the amending chapter, under year and session headings."""
    out, year, session = [], None, "regular"
    for line in lines:
        bare = line.replace(" ", "")
        if _OLD_YEAR.match(bare):
            y = int(_num(bare.replace("g", "9")))
            if 1978 <= y <= 2010 and (year is None or 0 <= y - year <= 4):
                year, session = y, "regular"
            continue
        if "Special" in line and len(line) < 40:
            word = difflib.get_close_matches(line.split()[0].lower(), _ORD, 1, 0.7)
            if word:
                session = f"special-{_ORD[word[0]]}"
            continue
        if not year:
            continue
        head = _OLD_HEAD.match(line)
        tail = _OLD_TAIL1.search(line)
        if not head or not tail or tail.start() < head.end() - 1:
            continue
        act = next(
            (
                _act(w)
                for w in re.findall(r"[A-Za-z]{4,}", line[head.end() : tail.start()])
                if w[:2].lower() in ("am", "re", "ad")
            ),
            None,
        )
        chapter = _num(tail.group(1))
        cite = _old_cite(head, year)
        if not act or not cite or not chapter.isdigit() or int(chapter) == 0:
            continue
        for s in cite["secs"]:
            out.append(
                {
                    "year": year,
                    "session": session,
                    "chapter": chapter,
                    "action": act,
                    "target_year": cite["target_year"],
                    "target_session": cite["target_session"],
                    "target_chapter": cite["target_chapter"],
                    "target_section": s,
                    "note": "",
                }
            )
    return out


def _old_part_two(lines: Sequence[str]) -> list[dict]:
    """Part II of an older edition: ``L81, ch 321, sec 11 .... Amended by L82, 6SS, ch 4``, a citation that runs over
    lines (``(as am by L91, ch 251, sec 1 &`` ... ``L92, ch 62, sec 8)``) read as one."""
    out, pending = [], ""
    for line in lines:
        text = f"{pending} {line}".strip() if pending else line
        tail = _OLD_TAIL2.search(text)
        head = _OLD_HEAD.match(text)
        if not tail or not head:
            pending = text if head and text.count("(") > text.count(")") and len(text) < 300 else ""
            continue
        pending = ""
        act = _act(tail.group("act"))
        two, chapter = _num(tail.group("y")), _num(tail.group("c"))
        if not act or len(two) != 2 or not two.isdigit() or not chapter.isdigit() or int(chapter) == 0:
            continue
        year = _amending_year(two)
        special = _num(tail.group("s") or "")
        cite = _old_cite(head, year)
        if not cite or tail.start() < head.end() - 1 or (special and (not special.isdigit() or int(special) == 0)):
            continue
        for s in cite["secs"]:
            out.append(
                {
                    "year": year,
                    "session": f"special-{special}" if special else "regular",
                    "chapter": chapter,
                    "action": act,
                    "target_year": cite["target_year"],
                    "target_session": cite["target_session"],
                    "target_chapter": cite["target_chapter"],
                    "target_section": s,
                    "note": "",
                }
            )
    return out


def older_rows(pdf: Path, cache: Path | None = None) -> tuple[str, dict[str, list[dict]]]:
    """("2000", {"part I": rows, "part II": rows}) of an older, scanned edition, read by tesseract."""
    lines = _ocr_lines(pdf, cache)
    return older_rows_from_lines(lines)


def older_rows_from_lines(lines: Sequence[str]) -> tuple[str, dict[str, list[dict]]]:
    marks = [i for i, l in enumerate(lines) if _PART.match(l)]
    one = next(i for i in marks if lines[i] == "Part I")
    two = next((i for i in marks if i > one and lines[i] != "Part I"), len(lines))
    one_rows = _old_part_one(lines[one + 1 : two])
    label = _old_edition(lines)
    if label == "older" and one_rows:  # the running head unread: the last year's heading
        label = str(max(r["year"] for r in one_rows))
    return label, {"part I": one_rows, "part II": _old_part_two(lines[two + 1 :])}


def key(r: dict) -> tuple:
    return tuple(
        str(r.get(k)) if r.get(k) is not None else ""
        for k in ("year", "session", "chapter", "action", "target_year", "target_session", "target_chapter", "target_section")
    )


def fill(
    current: list[dict], editions: dict[str, dict[str, list[dict]]], min_readings: int = 2
) -> tuple[list[dict], dict[tuple, set[str]]]:
    """``current`` with the older editions' rows added where no current row has the same key, and where at least
    ``min_readings`` readings (an edition's Part I or Part II) give it. Also every candidate's readings."""
    have = {key(r) for r in current}
    seen: dict[tuple, set[str]] = {}
    sample: dict[tuple, dict] = {}
    for edition, parts in editions.items():
        for part, found in parts.items():
            for r in found:
                seen.setdefault(key(r), set()).add(f"{edition} {part}")
                sample.setdefault(key(r), r)
    added = []
    sectioned = {k[:-1] for k in set(seen) | have if k[-1]}
    for k, readings in seen.items():
        if k in have or len(readings) < min_readings:
            continue
        if not k[-1] and k[:-1] in sectioned:  # a reading that lost the section where another has it
            continue
        editions_of = sorted({x.split()[0] for x in readings})
        added.append(
            {**sample[k], "note": "from the " + " and ".join(editions_of) + " edition" + ("s" if len(editions_of) > 1 else "")}
        )
    added.sort(key=lambda r: (r["year"], r["session"] != "regular", r["session"], int(r["chapter"]), r["target_year"]))
    return sorted(current + added, key=lambda r: r["year"]), seen


def render(found: list[dict], source: str, url: str | None) -> str:
    fm = {"kind": "session-laws-affected", "source": source, "source_url": url, "rows": len(found)}
    out = [
        frontmatter.dump(fm),
        "Sections of session laws that later acts amended, repealed or added to, as Legislative Council's Affected "
        "Session Laws (part I) lists them by the amending act (`azlex_tools.session_laws.affected_laws`). `year`, `session` and "
        "`chapter` are the amending act's; `target_*` the session law it changed.",
        "",
        "| " + " | ".join(FIELDS) + " |",
        "|" + "---|" * len(FIELDS),
    ]
    out += [
        "| " + " | ".join(str(r.get(k) if r.get(k) is not None else "").replace("|", " ") for k in FIELDS) + " |" for r in found
    ]
    return "\n".join(out) + "\n"


def load(path: Path) -> list[dict]:
    got = []
    for line in path.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) == len(FIELDS) and cells[0].isdigit():
            r: dict[str, Any] = {k: v or None for k, v in zip(FIELDS, cells)}
            r["year"], r["target_year"] = int(r["year"]), int(r["target_year"])
            got.append(r)
    return got


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("pdf", type=Path)
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--url", help="where the book was published")
    ap.add_argument(
        "--merge", action="store_true", help="keep the rows already written and add only this edition's later amending years"
    )
    ap.add_argument("--older", type=Path, action="append", default=[], help="an older, scanned edition (2000, 2004) to fill from")
    ap.add_argument("--ocr-cache", type=Path, help="a directory for the older editions' page text, to read each page once")
    args = ap.parse_args(argv)
    found = rows(args.pdf)
    when = re.search(
        r"\b([A-Z][a-z]+)\s+(\d{4})\s*\n\s*\(Updated",
        "\n".join(cast(str, p.get_text()) for p in list(cast("Iterable[pymupdf.Page]", pymupdf.open(args.pdf)))[:1]),
    )
    source = "Legislative Council, Affected Session Laws" + (f", {when.group(1)} {when.group(2)}" if when else "")
    out = args.root / OUT_NAME
    if args.merge and out.exists():  # a scanned edition reads worse than the born-digital one before it
        kept = load(out)
        last = max(r["year"] for r in kept)
        later = [r for r in found if r["year"] > last]
        fm, _ = frontmatter.read(out)
        source = f"{fm.get('source') or 'an earlier edition'}; {last + 1} on from {source}"
        found = kept + later
        args.url = " ".join(u for u in (fm.get("source_url"), args.url) if u) or None
    if args.older:
        editions = {}
        for pdf in args.older:
            label, parts = older_rows_from_lines(_ocr_lines(pdf, args.ocr_cache))
            editions[label] = parts
        before = len(found)
        found, _ = fill(found, editions)
        source += (
            f"; {len(found) - before} entries the above lack from the Affected Session Laws editions of {' and '.join(editions)}"
        )
    out.write_text(render(found, source, args.url), encoding="utf-8")
    print(f"{len(found)} rows, {len({r['year'] for r in found})} years", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
