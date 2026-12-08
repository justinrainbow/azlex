"""Legislative Council's Table of Sections Affected (TOSA): every A.R.S. section a session's acts amended, added,
transferred, renumbered or repealed, with the chapter, the act's section, and when it took effect.

Council posts one per session (``www.azleg.gov/alisPDFs/council/TOSA_55th_2nd_Regular.pdf``, 2005 on; fetched by
``scripts/spiders/council_memos.py``). The PDFs are born-digital tables: a row is a section number, a bracket or a
note ("Renumbered as 1-322"), the chapter, the act's section, the action and the effective date. The columns are
found from each page's header ("Chapter", "Action", "Effective"), so the older layouts read the same way.

Actions: A amended, N added, T transferred and renumbered, # renumbered, R repealed. Effective: G the general
effective date, E an emergency or appropriation (with its date), COND conditional, (RET) retroactive.

    uv run python -m azlex_tools.session_laws.tosa data/research/council/memos.wayback.jsonl --root ars

Written per session as ``sections-affected.md``; the index loads it (``council_sections``) and checks the act
parser's reading against it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pymupdf

import argparse
import json
import re
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import TypedDict, cast

from azlex.sessions import legislature_for_year, ordinal
from azlex_tools import frontmatter

OUT_NAME = "sections-affected.md"

ACTIONS = {"A": "amend", "N": "add", "T": "transfer", "#": "renumber", "R": "repeal"}
_SECTION = re.compile(r"^\d{1,2}[A-Z]?-\d{1,5}(?:\.\d{1,3})?[A-Z]?$")
_DESIGNATION = re.compile(r"^T\.\s*\d")  # "T. 36, Ch. 6, Art. 4.2": a title, chapter or article


class _Columns(TypedDict):
    chapter: float
    section: float | None
    action: float
    effective: float


def _columns(words: list[tuple]) -> _Columns | None:
    """Where the chapter, act-section, action and effective-date columns begin, from the page's header. Numbers
    are right-aligned under their heading, so a column begins well left of its heading word."""
    # the header is the line with "Action" and "Effective"; the first page's legend says "chapter" too
    line = next(
        (w[1] for w in words if w[4] == "Action" and any(v[4] == "Effective" and abs(v[1] - w[1]) < 3 for v in words)), None
    )
    if line is None:
        return None
    heads: dict[str, list[float]] = {}
    for w in words:
        if abs(w[1] - line) < 3:
            heads.setdefault(w[4].lower(), []).append(w[0])
    if not all(k in heads for k in ("chapter", "action", "effective")):
        return None
    chapter, action = heads["chapter"][0], heads["action"][0]
    second = [x for x in heads.get("section", []) if chapter < x < action]  # the act's section, 2014 on
    return {
        "chapter": chapter - 30,
        "section": (chapter + second[0]) / 2 + 12 if second else None,
        "action": action - 12,
        "effective": heads["effective"][0] - 12,
    }


def _bold_boxes(page) -> list[tuple[float, float, float, float]]:
    return [
        s["bbox"]
        for b in page.get_text("dict")["blocks"]
        for l in b.get("lines", [])
        for s in l["spans"]
        if s["flags"] & 16 and s["text"].strip()
    ]


def special_of(doc) -> str | None:
    """The special session a combined table prints in bold ("BOLD TEXT means legislation from the 51st 2nd Special
    Session"), as "51st-legislature-2nd-special-session"."""
    m = re.search(
        r"BOLD\s+TEXT\s+means\s+legislation\s+from\s+the\s+(\d+)(?:st|nd|rd|th)\s+(\d)(?:st|nd|rd|th)\s+Special",
        doc[0].get_text(),
        re.I,
    )
    return f"{ordinal(int(m.group(1)))}-legislature-{ordinal(int(m.group(2)))}-special-session" if m else None


def rows(pdf: Path) -> list[dict]:
    """The table's rows: section, note, chapter, act_section, action, effective, special (the special session a
    combined table's bold row belongs to), page."""
    out, cols = [], None
    import pymupdf  # imported on first use: the MCP server imports this module without the pipeline extra

    doc = pymupdf.open(pdf)
    special = special_of(doc)
    for pno, page in enumerate(cast("Iterable[pymupdf.Page]", doc), 1):
        words = cast("list[tuple]", page.get_text("words"))
        cols = _columns(words) or cols
        if not cols:
            continue
        bold = _bold_boxes(page) if special else []
        lines: dict[float, list] = {}
        for w in words:
            key = next((k for k in lines if abs(k - w[1]) < 3), w[1])
            lines.setdefault(key, []).append(w)
        for y in sorted(lines):
            ws = sorted(lines[y], key=lambda w: w[0])
            left = [w[4] for w in ws if w[0] < cols["chapter"]]
            if not left:
                continue
            first = " ".join(left)
            sec = left[0] if _SECTION.match(left[0]) else None
            if not sec and _DESIGNATION.match(first):
                sec = re.split(r"\s+(?:\}|Renumbered|Transferred)", first)[0].strip()
            if not sec:
                continue
            note = " ".join(left[1:]).strip("} ").strip() if left[0] == sec else first[len(sec) :].strip("} ").strip()
            mid = [w[4] for w in ws if cols["chapter"] <= w[0] < cols["action"]]
            if cols["section"]:  # by column, not by count: a row may lack its act section
                mid = [
                    " ".join(w[4] for w in ws if cols["chapter"] <= w[0] < cols["section"]),
                    " ".join(w[4] for w in ws if cols["section"] <= w[0] < cols["action"]),
                ]
            act = [w[4] for w in ws if cols["action"] <= w[0] < cols["effective"]]
            eff = " ".join(w[4] for w in ws if w[0] >= cols["effective"])
            if not mid or not act or not mid[0].isdigit():
                continue
            cx, cy = (ws[0][0] + ws[0][2]) / 2, (ws[0][1] + ws[0][3]) / 2
            is_bold = any(b[0] <= cx <= b[2] and b[1] <= cy <= b[3] for b in bold)
            # tables to 2013 give the chapter only, and the law the section was in before ("(L11, ch 281, sec 68)")
            out.append(
                {
                    "section": sec,
                    "note": note or None,
                    "chapter": mid[0],
                    "act_section": re.sub(r"^sec\.?\s*", "", mid[1] if len(mid) > 1 else "", flags=re.I) or None,
                    "action": ACTIONS.get(act[0], act[0]),
                    "effective": eff or None,
                    "special": special if is_bold else None,
                    "page": pno,
                }
            )
    return out


_ADDED_BY = re.compile(r"^L(\d{2}),\s*Ch\.\s*(\d+),?\s*sec\.\s*(\d+),?(?:\s+subsection\s+\w+)?$", re.I)
_SUBSECTION = re.compile(r"^subsection\s+\w+$", re.I)


def memo_rows(pdf: Path) -> list[dict]:
    """A renumbering memo's rows: the number an act enacted, the act (chapter and section), the number Council gave
    it. Sections moved with a renumbered chapter or article follow its row without an act of their own and take its
    act. A row with no enacted number (a session law's section Council codified: "L11, Ch. 357, sec. 62, subsection
    A" as 38-818.03) is no act's addition and is skipped, its citation wrapped or not."""
    import pymupdf

    cells = [l.strip() for p in pymupdf.open(pdf) for l in cast(str, p.get_text()).splitlines() if l.strip()]
    return _memo_cells(cells)


def _memo_cells(cells: list[str]) -> list[dict]:
    out: list[dict] = []
    i, by = 0, None
    is_no = lambda c: bool(_SECTION.match(c) or _DESIGNATION.match(c))

    def past_cite(j: int) -> int:  # the cell after a citation and its wrapped "subsection A"
        return j + 1 + (j + 1 < len(cells) and bool(_SUBSECTION.match(cells[j + 1])))

    while i < len(cells):
        if _ADDED_BY.match(cells[i]):  # a citation with no enacted number before it: a codification, not an add
            j = past_cite(i)
            i, by = j + (j < len(cells) and is_no(cells[j])), None
            continue
        if not is_no(cells[i]):
            i += 1
            continue
        m = _ADDED_BY.match(cells[i + 1]) if i + 1 < len(cells) else None
        if m:
            j = past_cite(i + 1)
            if j < len(cells) and is_no(cells[j]):
                enacted, final = cells[i], cells[j]
                # only a chapter's or article's row carries its act to the sections listed after it
                by = (m.group(2), m.group(3)) if _DESIGNATION.match(enacted) else None
                if _SECTION.match(enacted) and _SECTION.match(final):
                    out.append({"enacted": enacted, "chapter": m.group(2), "act_section": m.group(3), "final": final})
                i = j + 1
            else:
                i, by = j, None
            continue
        if by and i + 1 < len(cells) and _SECTION.match(cells[i]) and _SECTION.match(cells[i + 1]):
            out.append({"enacted": cells[i], "chapter": by[0], "act_section": by[1], "final": cells[i + 1]})
            i += 2
            continue
        i += 1
    return out


def apply_memo(rows_: list[dict], memo: list[dict]) -> int:
    """Note each renumbering on the table's row for the act's addition ("Renumbered as 4-262"), adding the row when
    the table has none; the number of rows changed."""
    n = 0
    for m in memo:
        row = next(
            (r for r in rows_ if r["section"] == m["enacted"] and r["chapter"] == m["chapter"] and r["action"] == "add"), None
        )
        if row and not row.get("note"):
            row["note"] = f"Renumbered as {m['final']}"
            n += 1
        elif not row:
            rows_.append(
                {
                    "section": m["enacted"],
                    "action": "add",
                    "chapter": m["chapter"],
                    "act_section": m["act_section"],
                    "effective": None,
                    "note": f"Renumbered as {m['final']}",
                    "page": None,
                    "special": None,
                }
            )
            n += 1
    return n


def regular_slug(year: int) -> str:
    leg = legislature_for_year(year)  # 2025: the 57th
    return f"{ordinal(leg)}-legislature-{'1st' if year % 2 else '2nd'}-regular-session"


FIELDS = ["section", "action", "chapter", "act_section", "effective", "note", "page"]


def render(slug: str, year: int, found: list[dict], item: dict) -> str:
    fm = {
        "kind": "sections-affected",
        "session": slug,
        "year": year,
        "source": "Legislative Council, Table of Sections Affected",
        "file": item["name"],
        "source_url": item.get("wayback_url") or item["url"],
        "rows": len(found),
    }
    out = [
        frontmatter.dump(fm),
        "Every A.R.S. section the session's acts affected, as Legislative Council's Table of Sections Affected lists "
        "it (`azlex_tools.session_laws.tosa`). Actions: amend, add, transfer (and renumber), renumber, repeal. Effective: G is the "
        "general effective date, E an emergency or appropriation.",
        "",
        "| " + " | ".join(FIELDS) + " |",
        "|" + "---|" * len(FIELDS),
    ]
    out += ["| " + " | ".join((str(r[k]) if r[k] is not None else "").replace("|", " ") for k in FIELDS) + " |" for r in found]
    return "\n".join(out) + "\n"


def load_session(path: Path) -> list[dict]:
    rows_ = []
    for line in path.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) == len(FIELDS) and cells[0] not in ("section",) and not cells[0].startswith("-"):
            rows_.append({k: (v or None) for k, v in zip(FIELDS, cells)})
    return rows_


_ORDINAL_WORDS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9}


def title_slug(title: str, year: int) -> str:
    """The session an Arizona Memory table's title names: a special session's own table names its session only there
    ("Table of Sections Affected 49th Legislature, First Special Session 2009"); a combined one ("First Regular and
    First Special Session") is the regular session's, its special rows marked in bold (``special_of``)."""
    own = re.search(r"(\d+)(?:st|nd|rd|th)\s+Legislature,\s+(\w+)\s+Special\s+Session", title, re.I)
    if own and own.group(2).lower() in _ORDINAL_WORDS and "regular" not in title.lower():
        return f"{ordinal(int(own.group(1)))}-legislature-{ordinal(_ORDINAL_WORDS[own.group(2).lower()])}-special-session"
    return regular_slug(year)


def from_azmemory(manifest: Path, files: Path, root: Path) -> int:
    """The Tables of Sections Affected the Arizona Memory Project holds (2006-2016, Legislative Council; downloaded by
    hand into ``files/<node_id>.pdf``, listed in ``manifest``), written only for a session with no table yet: the
    2009-2011 special sessions, whose tables azleg.gov's council folder does not carry."""
    import csv

    n = 0
    for item in csv.DictReader(manifest.open(encoding="utf-8"), delimiter="\t"):
        pdf = files / f"{item['node_id']}.pdf"
        if not pdf.exists() or not (m := re.search(r"\b(\d{4})\s*$", item["title"].strip())):
            continue
        year = int(m.group(1))
        base = title_slug(item["title"], year)
        got = rows(pdf)
        by: dict[str, list] = {}
        for r in got:
            by.setdefault(r["special"] or base, []).append(r)
        for slug, rs in by.items():
            dirs = sorted(root.glob(f"*/{slug}"))
            if not dirs or (dirs[0] / OUT_NAME).exists():
                continue
            src = {"name": f"{item['title'].strip()} (Arizona Memory {item['node_id']})", "url": item["url"]}
            (dirs[0] / OUT_NAME).write_text(render(slug, int(dirs[0].parent.name), rs, src), encoding="utf-8")
            print(f"{dirs[0]}: {len(rs)} rows from Arizona Memory {item['node_id']}", file=sys.stderr)
            n += 1
    return n


def main(argv: list[str] | None = None) -> int:
    assert __doc__ is not None
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("feed", type=Path, nargs="?", help="the council_memos spider's feed (JSON lines)")
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument(
        "--azmemory",
        nargs=2,
        type=Path,
        metavar=("MANIFEST", "FILES"),
        help="also read the Arizona Memory copies (a manifest TSV and the folder of <node_id>.pdf), for sessions with no table",
    )
    args = ap.parse_args(argv)
    if args.azmemory:
        manifest, files = args.azmemory
        print(f"{from_azmemory(manifest, files, args.root)} sessions from Arizona Memory", file=sys.stderr)
    if args.feed is None:
        return 0
    best: dict[str, tuple[int, list, dict, int]] = {}
    for item in map(json.loads, args.feed.read_text().splitlines()):
        if item["kind"] != "tosa" or not item.get("year") or "election" in item["name"].lower():
            continue
        if not re.search(r"regular|\d\s*r\b|\dr\.pdf$|1r\b|reg", item["name"], re.I):
            continue  # a special session's own table: its acts are in the combined one or the volume
        got = rows(Path(item["pdf"]))
        by: dict[str, list] = {}
        for r in got:
            by.setdefault(r["special"] or regular_slug(item["year"]), []).append(r)
        for slug, rs in by.items():
            if slug not in best or len(rs) > best[slug][0]:
                best[slug] = (len(rs), rs, item, item["year"])
    memos = {
        item["year"]: item for item in map(json.loads, args.feed.read_text().splitlines()) if item["kind"] == "renumbering-memo"
    }
    for slug, (n, rs, item, year) in sorted(best.items()):
        if slug == regular_slug(year) and year in memos:
            changed = apply_memo(rs, memo_rows(Path(memos[year]["pdf"])))
            if changed:
                print(f"{slug}: {changed} renumberings from {memos[year]['name']}", file=sys.stderr)
        dirs = sorted(args.root.glob(f"*/{slug}"))
        if not dirs:
            print(f"no session directory for {slug}", file=sys.stderr)
            continue
        (dirs[0] / OUT_NAME).write_text(render(slug, int(dirs[0].parent.name), rs, item), encoding="utf-8")
        print(f"{dirs[0]}: {n} rows from {item['name']}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
