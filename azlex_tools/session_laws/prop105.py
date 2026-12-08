"""Voter-protected statutes: the sections the voters enacted or amended since 1998's Proposition 105.

Under Ariz. Const. art. IV, pt. 1, sec. 1, paragraphs 6 and 14, the legislature may amend a measure the voters
approved only to further its purposes and by three-fourths of each house, and may not repeal it. Legislative Council
publishes the sections this covers each session in its "Proposition 105 Requirements" book
(``www.azleg.gov/alisPDFs/council/Proposition_105_2024.pdf``, fetched by ``scripts/spiders/council_memos.py``),
whose part I is a table: section, action (Added, Amended, Repealed, T & R), the election, whether the measure
established a fund in it ("$"), initiative (I) or referendum (R), the proposition, and later legislative action.

Written as ``voter-protected.md`` at the root of the tree; the index loads it (``voter_protected``).

    uv run python -m azlex_tools.session_laws.prop105 data/research/council/Proposition_105_2024.pdf --root ars \\
        --url https://www.azleg.gov/alisPDFs/council/Proposition_105_2024.pdf
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import cast

from azlex_tools import frontmatter

OUT_NAME = "voter-protected.md"
FIELDS = ["section", "action", "election", "fund", "type", "prop", "later_action"]
_ROW_START = re.compile(r"^(?:\d{1,2}[A-Z]?-\d{1,5}(?:\.\d{1,3})?[A-Z]?\*?(?:,|\.)?|T\d{1,2}(?:,\s*C[\d.]+)?(?:,\s*A[\d.]+)?)$")
_ACTION = re.compile(r"^(?:Added|Amended|Repealed|T|Transferred)")


def _columns(words) -> dict[str, float] | None:
    line = next(
        (w[1] for w in words if w[4] == "Election" and any(v[4] == "Action" and abs(v[1] - w[1]) < 3 for v in words)), None
    )
    if line is None:
        return None
    x = {w[4].lower().strip("."): w[0] for w in words if abs(w[1] - line) < 3}
    return {
        "section": x["section"],
        "action": x["action"] - 4,
        "election": x["election"] - 4,
        "fund": x["fund"] - 4,
        "type": x["type"] - 4,
        "prop": x["prop"] - 4,
        "later": x["prop"] + 46,
    }


def rows(pdf: Path) -> list[dict]:
    """Part I's rows; a line with no section number continues the row above it ("(formerly sec. 3)"). A section cell
    of three lines has the row's other cells on its middle line: its number, a line above them, opens the row they fill
    ("41-3012.16*", then "(formerly ... Added 2002 n/a R 301", then "41-3012.01)"), not a second number of the row
    before it."""
    import pymupdf  # the PDF extra: the server reads the table's rows through normalize, unit and version

    out, cols = [], None
    doc = pymupdf.open(pdf)
    for page in doc:
        words = cast("list[tuple[float, float, float, float, str, int, int, int]]", page.get_text("words"))
        found = _columns(words)
        if not found and not cols:
            continue
        if not found and cols and not any(_ROW_START.match(w[4]) and w[0] < cols["action"] for w in words):
            break  # past the table: the bill format instructions
        cols = cast("dict[str, float]", found or cols)  # found, or the columns of a page before (checked above)
        header = next(w[1] for w in words if w[4] == "Election") if found else -1
        # facing pages are set a few points apart: shift the columns by where this page's section numbers begin
        left = min((w[0] for w in words if _ROW_START.match(w[4]) and w[0] < cols["action"]), default=cols["section"])
        page_cols = {k: v + (left - cols["section"]) for k, v in cols.items()}
        lines: dict[float, list] = {}
        for w in words:
            if w[1] <= header + 12:
                continue
            key = next((k for k in lines if abs(k - w[1]) < 3), w[1])
            lines.setdefault(key, []).append(w)
        ys = sorted(lines)

        def parts(y):
            ws = sorted(lines[y], key=lambda w: w[0])
            cell = lambda lo, hi: " ".join(w[4] for w in ws if page_cols[lo] <= w[0] < (page_cols[hi] if hi else 9e9)).strip()
            first = " ".join(w[4] for w in ws if w[0] < page_cols["action"]).strip()
            starts = bool(first and (_ROW_START.match(first.split()[0]) or _ROW_START.match(first)))
            return ws, cell, first, starts and bool(_ACTION.match(cell("action", "election"))), starts

        def fills(y) -> bool:
            """The line holds a row's action and the cells after it, with no section number of its own."""
            _, cell, _, is_row, starts = parts(y)
            return not is_row and not starts and bool(_ACTION.match(cell("action", "election")))

        pending = ""  # the first line of a two-line later-action cell, set half a line above its row
        open_row = None  # a row whose number came a line above its action (a three-line section cell)
        for i, y in enumerate(ys):
            ws, cell, first, is_row, starts = parts(y)
            if starts and not is_row and any(fills(z) for z in ys[i + 1 : i + 3] if z - y < 30):
                open_row = {
                    "section": first, "action": "", "election": "", "fund": "", "type": "", "prop": "",
                    "later_action": f"{pending} {cell('later', None)}".strip(),
                }  # fmt: skip
                out.append(open_row)
                pending = ""
                continue
            if open_row is not None and fills(y):
                for k, (lo, hi) in {"action": ("action", "election"), "election": ("election", "fund"),
                                    "fund": ("fund", "type"), "type": ("type", "prop"), "prop": ("prop", "later")}.items():  # fmt: skip
                    open_row[k] = cell(lo, hi)
                if first:
                    open_row["section"] = f"{open_row['section']} {first}"
                if more := cell("later", None):
                    open_row["later_action"] = f"{open_row['later_action']} {more}".strip()
                open_row = None
                continue
            if is_row:
                open_row = None
                later = cell("later", None)
                out.append(
                    {
                        "section": first,
                        "action": cell("action", "election"),
                        "election": cell("election", "fund"),
                        "fund": cell("fund", "type"),
                        "type": cell("type", "prop"),
                        "prop": cell("prop", "later"),
                        "later_action": f"{pending} {later}".strip(),
                    }
                )
                pending = ""
            elif out and ws and not re.fullmatch(r"-\s*\d+\s*-", " ".join(w[4] for w in ws)):
                more = cell("later", None)
                # a two-line cell is centred on its row: its first line sits half a line (7 points) above the row's
                # own line, so it is the next row's, not a third line of the row above
                if more and not first and i + 1 < len(ys) and ys[i + 1] - y < 10 and parts(ys[i + 1])[3] and open_row is None:
                    pending = f"{pending} {more}".strip()
                    continue
                if more:
                    out[-1]["later_action"] = f"{out[-1]['later_action']} {more}".strip()
                if first:
                    out[-1]["section"] = f"{out[-1]['section']} {first}"
    for r in out:
        m = re.match(r"^(\d{1,2}[A-Z]?-\d{1,5}(?:\.\d{1,3})?[A-Z]?)", r["section"])
        r["number"] = m.group(1) if m else None  # "13-1204, v.1", "9-461.13* (formerly sec. 3)": the A.R.S. number
    return dedupe([normalize(r) for r in join_continued(out)])


_CONT = re.compile(r"\s*\(cont\.\)\s*$", re.I)


def join_continued(found: list[dict]) -> list[dict]:
    """A row the table carries over a page ("42-5029 (cont.)") joined to the row before it: its later actions after
    the earlier part's, so an entry broken at the page ("L16," then "Ch. 35, sec. 2 (amended)") reads whole again. A
    section cell that took in the carried-over line ("15-910 15-910 (cont.)") is the section once."""
    out: list[dict] = []
    for r in found:
        r = dict(r)
        section = r.get("section") or ""
        if _CONT.search(section):
            prev = out[-1] if out else None
            head = _CONT.sub("", section).strip()
            if prev is not None and head == (prev.get("number") or prev.get("section")):
                more = r.get("later_action")
                if more:
                    prev["later_action"] = f"{prev['later_action'] or ''} {more}".strip()
                continue
            # "15-910 15-910 (cont.)": the continuation was already folded into this row
            words = head.split()
            if len(words) == 2 and words[0] == words[1]:
                head = words[0]
            r["section"] = head
        out.append(r)
    return out


_LAW = re.compile(r"\bL(\d{2}),?\s*(?:(\d{1,2})SS,\s*)?Ch\.\s*(\d+),?\s*sec\.\s*(\d+)", re.I)
_PROP = re.compile(r"\b(\d{4})\s+Prop\.\s*(\d+),?\s*sec\.\s*(\d+)", re.I)
_DONE = re.compile(r"\((amended|repealed|added|renumbered|transferred[^)]*)(?:\s+([\d/]+))?\)", re.I)


def later_actions(text: str | None) -> list[dict]:
    """Council's later legislative action, one entry a ";"-separated part: the session law ("L04, Ch. 21, sec. 2":
    year, special session, chapter, section) or the later measure ("2024 Prop. 311, sec. 2") that acted, a second one
    it acted through ("..., as amended by L23, Ch. 130, sec. 7"), what it did ("amended", "repealed", with a date
    where printed: "repealed 1/1/33"), and the year of the latest citation in it. A part none of these fit is kept
    as printed, with no year."""
    out = []
    for part in (text or "").split(";"):
        part = part.strip()
        if not part:
            continue
        cites = []
        for m in sorted([*_LAW.finditer(part), *_PROP.finditer(part)], key=lambda m: m.start()):
            if m.re is _LAW:
                yy = int(m.group(1))
                cites.append({"kind": "session_law", "year": (1900 if yy >= 90 else 2000) + yy,
                              "special": int(m.group(2)) if m.group(2) else None, "chapter": int(m.group(3)),
                              "section": m.group(4)})  # fmt: skip
            else:
                cites.append({"kind": "measure", "year": int(m.group(1)), "prop": int(m.group(2)), "section": m.group(3)})
        done = _DONE.search(part)
        out.append(
            {
                "text": part,
                "citation": cites[0] if cites else None,
                "as_amended_by": cites[1] if len(cites) > 1 else None,
                "action": done.group(1).lower() if done else None,
                "action_date": done.group(2) if done and done.group(2) else None,
                "year": max((c["year"] for c in cites), default=None),
            }
        )
    return out


_YEAR_FUND = re.compile(r"^(\d{4})\s*\$$")


def normalize(r: dict) -> dict:
    """A row with Council's fund mark where it belongs. 8-1192's "$" is set so close to its election column that it
    reads as "2006 $" with "(A, B)" alone under fund: the election is "2006", the fund "$ (A, B)". "$(H)" is "$ (H)"."""
    r = dict(r)
    m = _YEAR_FUND.match(r.get("election") or "")
    if m:
        r["election"] = m.group(1)
        fund = (r.get("fund") or "").strip()
        r["fund"] = "$" if not fund or fund.lower() == "n/a" else f"$ {fund}" if not fund.startswith("$") else fund
    if r.get("fund"):
        r["fund"] = re.sub(r"^\$\s*(?=\()", "$ ", r["fund"])
    return r


def _same(r: dict) -> tuple:
    """A row's identity: every field, the section with Council's "13-1204. v.2" read as "13-1204, v.2"."""
    return tuple(re.sub(r"\.\s*(?=v\.\s*\d)", ", ", v) if k == "section" and v else v for k, v in sorted(r.items()))


def dedupe(found: list[dict]) -> list[dict]:
    """The rows in order, a row identical to one before it dropped."""
    seen, out = set(), []
    for r in found:
        if (key := _same(r)) not in seen:
            seen.add(key)
            out.append(r)
    return out


_VERSION = re.compile(r"^\d{1,2}[A-Z]?-[\d.]+[A-Z]?[,.]\s*v\.\s*(\d+)")
_UNIT = re.compile(r"^T(\d{1,2})(?:,?\s*C([\d.]+))?(?:,?\s*A([\d.]+))?(?=$|\s)")


def version(section: str | None) -> int | None:
    """The version of a section printed with one: "13-1204, v.1" is 1, "13-1204. v.2" 2."""
    m = _VERSION.match(section or "")
    return int(m.group(1)) if m else None


# Council's table misprints a unit: the measure's own sections say otherwise. Printed form -> (chapter, why).
UNIT_ERRATA = {
    "T38, C38, A4": ("8", "Council's table prints chapter 38; 2024 Prop. 311 adds article 4 (sections 38-1171 to "
                     "38-1173) to chapter 8, as its official title says"),
}  # fmt: skip


def unit(section: str | None) -> dict:
    """What a printed row protects: a section ("8-1192"), or a whole article, chapter or title written Council's way
    ("T38, C38, A4", "T15 C7 A3.1", "T8, C13"), with its parts (title a number; chapter and article strings, since
    they may be "11.1" or "2.1") and a plain label. Only the leading unit is read from "T23, C2, A8 Article heading
    of T23, C2, A8"."""
    m = _UNIT.match((section or "").strip())
    if not m:
        return {"kind": "section"}
    title, chapter, article = int(m.group(1)), m.group(2), m.group(3)
    if article and not chapter:
        return {"kind": "section"}  # not a form Council prints
    out: dict = {"kind": "article" if article else "chapter" if chapter else "title", "title": title}
    erratum = UNIT_ERRATA.get(m.group(0).strip().rstrip(","))
    if erratum and chapter:
        chapter, out["corrected"] = erratum
    label = f"Title {title}"
    if chapter:
        out["chapter"] = chapter
        label += f", chapter {chapter}"
    if article:
        out["article"] = article
        label += f", article {article}"
    out["label"] = label
    return out


def render(found: list[dict], source: str, url: str | None) -> str:
    fm = {
        "kind": "voter-protected",
        "source": source,
        "source_url": url,
        "rows": len(found),
        "sections": len({r["number"] for r in found if r["number"]}),
    }
    out = [
        frontmatter.dump(fm),
        "The sections the voters enacted or amended since 1998's Proposition 105, as Legislative Council's Proposition "
        "105 Requirements table lists them (`azlex_tools.session_laws.prop105`). The legislature may amend such a section only to "
        "further the measure's purposes, by three-fourths of each house, and may not repeal it (Ariz. Const. art. IV, "
        'pt. 1, sec. 1). `fund` "$" means the measure established a fund in the section; `type` I is an initiative, '
        "R a referendum.",
        "",
        "| " + " | ".join(["number"] + FIELDS) + " |",
        "|" + "---|" * (len(FIELDS) + 1),
    ]
    out += ["| " + " | ".join((r.get(k) or "").replace("|", " ") for k in ["number"] + FIELDS) + " |" for r in found]
    return "\n".join(out) + "\n"


def load(path: Path) -> list[dict]:
    keys = ["number"] + FIELDS
    got = []
    for line in path.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) == len(keys) and cells[0] != "number" and not cells[0].startswith("-"):
            got.append(normalize({k: v or None for k, v in zip(keys, cells)}))
    return got


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("pdf", type=Path)
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--url", help="where the book was published")
    args = ap.parse_args(argv)
    import pymupdf

    found = rows(args.pdf)
    when = re.search(r"\b([A-Z]+)\s+(\d{4})\b", cast(str, pymupdf.open(args.pdf)[0].get_text()))
    source = "Legislative Council, Proposition 105 Requirements" + (f", {when.group(1).title()} {when.group(2)}" if when else "")
    (args.root / OUT_NAME).write_text(render(found, source, args.url), encoding="utf-8")
    print(f"{len(found)} rows, {len({r['number'] for r in found if r['number']})} sections", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
