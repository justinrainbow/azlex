"""The Executive Budget's agency tables, from the Governor's Office of Strategic Planning and Budgeting's agency detail
books (``data/research/ospb/files/``, ``scripts/spiders/ospb_wayback.py``; FY2002-FY2027), read into
``ars/finance/exec-fy<YYYY>.md``.

Each agency's pages print its appropriated funds in tables (by program, by expenditure object, by appropriated fund,
its special line items), in thousands of dollars, with a column for the actual spending of two fiscal years before
the book's (FY 2024 Actual in the FY 2026 book), the current appropriation, and the Governor's recommendation. The
reader keeps every table row with its columns as printed (labels such as "FY 2024 Actual"), the agency the page's
header or footer names, and the page; its check is the book's own: an agency's tables of one kind end in the same
"Agency Total" in each column.

    uv run python -m azlex_tools.finance.exec_budget "data/research/ospb/files/Documents/2025/FY 2026 Agency Detail Book.pdf" \\
        --fiscal-year 2026
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from azlex_tools import frontmatter
from azlex_tools.finance import afr

OUT_DIR = Path("ars/finance")
_FIG = r"\(?-?[\d,]+(?:\.\d+)?\)?|-|N/A"
_FIG_RE = re.compile(rf"^(?:{_FIG})$")
_LABEL = re.compile(r"(?i)^(?:actual|approp\.?|appropriation|exec\.?\s*rec\.?|exec\.?\s*bud\.?|executive budget|exp\.?\s*plan|net change|budget|expenditure plan|estimate|"
                    r"recommendation|expected|baseline|request|executive|approp|actuals?)$")  # fmt: skip
_AGENCY = (
    re.compile(r"^\s*FY \d{4}(?: and FY \d{4})? Executive Budget\s+\d+\s+(.+?)\s*$"),
    re.compile(r"^\s*Agency Operating Detail\s+(.+?)\s+\d+\s*$"),
    re.compile(r"^\s*\d+\s+(.+?)\s{3,}FY \d{4}(?: and FY \d{4})? Executive Budget\s*$"),
)
_FIG_ROW = re.compile(rf"(?:\s+(?:{_FIG})){{2,}}\s*$")  # a line ending in two figures or more: a table's row
_TOTAL = re.compile(r"(?i)^(?:agency total|agency - approp|total)")


def _cells(line: str) -> list[tuple[int, int, str]]:
    """A line's cells set apart by two spaces or more: (start, end, text). Figures printed one space apart
    ("1,022,711.1 1,079,276.8", a wide number crowding its neighbour) are cells each; a name's last word and a figure
    one space apart ("Funds 1,022,711.1") are split too."""
    out = []
    for m in re.finditer(r"\S+(?: \S+)*", line):
        words = list(re.finditer(r"\S+", m.group()))
        # the figures that end the cell, a year after "FY" ("FY 2015") being a label's, not a figure
        first = len(words)
        while first > 0 and _FIG_RE.match(words[first - 1].group()) and not (first > 1 and words[first - 2].group() == "FY"):
            first -= 1
        if len(words) > 1 and first < len(words):
            if first:  # the name before the figures
                out.append((m.start(), m.start() + words[first - 1].end(), m.group()[: words[first - 1].end()]))
            out += [(m.start() + w.start(), m.start() + w.end(), w.group()) for w in words[first:]]
        else:
            out.append((m.start(), m.end(), m.group()))
    return out


def _num(s: str) -> float | None:
    s = s.strip()
    if s in ("-", "N/A"):
        return None if s == "N/A" else 0.0
    neg = s.startswith("(") or s.startswith("-")
    v = float(re.sub(r"[^\d.]", "", s) or 0)
    return -v if neg else v


def _agency(text: str) -> str | None:
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    if lines and re.search(r"(?i)AGENCY.S WEBSITE", text) and not re.search(r"Executive Budget|\d", lines[0]):
        return lines[0]  # FY2021-FY2024: an agency's first page opens with its name, above its description
    for line in lines[-3:]:
        m = re.match(r"^\d*\s*Agency Operating Detail\s*-\s*(.+?)\s*\d*$", line)
        if m and not re.fullmatch(r"(?i)general government|health and welfare|education|protection and safety|"
                                  r"transportation|natural resources|inspection and regulation", m[1].strip()):  # fmt: skip
            return m[1].strip()  # FY2009: the footer names the agency (FY2005's names the function)
    for line in text.splitlines():
        for rx in _AGENCY:
            if (m := rx.match(line)) and not re.search(r"(?i)table of contents", m[1]):
                if name := re.sub(r"\s{2,}.*$", "", m[1].strip()).strip():
                    return name
    if lines and (m := re.match(r"^([A-Z]{3})\s{2,}([A-Z][^\d]+?)(?:\s{3,}|$)", lines[0])):
        return m[2].strip()  # FY2002-FY2010: an agency's first page opens with its code and name ("HGA  Office of ...")
    return None


def _header(lines: list[str], i: int) -> tuple[str | None, list[tuple[int, str]]] | None:
    """A table's header at line ``i``: its title cell (if printed there) and each column's (right edge, label), the
    label joined from the words printed over that column on up to three lines above ("FY 2024" / "Actual")."""
    cells = _cells(lines[i])
    labels = [c for c in cells if _LABEL.match(c[2]) or re.fullmatch(r"(?i)(?:fy\s*)?\d{4}\s+\w.*", c[2])]
    if len(labels) < 3:
        return None
    title = cells[0][2] if cells and cells[0] not in labels else None
    cols = [(c[1], c[2]) for c in labels]
    for j in range(max(0, i - 3), i):
        above = [c for c in _cells(lines[j]) if re.fullmatch(r"FY ?\d{4}|Executive|Enacted|Recommended", c[2])]
        fys = [c for c in above if c[2].startswith("FY")]
        if len(fys) == len(cols):  # one year over each column: in order
            cols = [(e, t if t.startswith("FY") else f"{fy[2]} {t}") for (e, t), fy in zip(cols, fys)]
            above = [c for c in above if c not in fys]
        for s_, e_, t_ in above:
            k = min(range(len(cols)), key=lambda k: abs(cols[k][0] - e_))
            if abs(cols[k][0] - e_) <= 14 and t_ not in cols[k][1] and not (t_.startswith("FY") and "FY" in cols[k][1]):
                cols[k] = (cols[k][0], f"{t_} {cols[k][1]}")
    out = []
    for e, t in cols:
        t = re.sub(r"\s+", " ", re.sub(r"\.(?=[A-Za-z])", ". ", t))  # "Exp.Plan" as "Exp. Plan"
        if (m := re.search(r"FY \d{4}", t)) and "Executive" in t and "Budget" in t:
            t = f"{m[0]} Executive Budget"  # "FY 2026" / "Executive" / "Budget" printed over one column
        out.append((e, t))
    if any("Expected" in t for _, t in out):
        return "performance", out  # a performance measures table: counts, not dollars
    return title, out


# a figure as the books print money, in thousands with one decimal ("1,538.3", "(12.0)", "0.0", "-"): a count or a
# rating printed beside a money table ("2", "6098", "95%") is not one
_MONEY_FIG = re.compile(r"^\(?-?[\d,]*\d\.\d\)?$|^-$")


def _fused(cells: list[tuple[int, int, str]], cols: list[tuple[int, str]]) -> tuple[tuple, tuple] | None:
    """A line holding two tables' rows side by side: ((name, figures) of the row under the header's columns, (name,
    figures) of the row printed to their right), where the header's last column ends before a name that its own
    figures follow; else None, and the line reads as one row, as before. ("Risk Management 72,150.6 92,959.5 100,222.6
    99,681.6    SLI External Legal Services 2,480.5 5,592.2 6,585.3 6,585.3")"""
    n = len(cols)
    edge = max(e for e, _ in cols) + 4
    left = [c for c in cells if c[1] <= edge]
    right = cells[len(left) :]
    if len(left) <= n or len(right) <= n or not right[0][2][:1].isalpha():
        return None
    if not all(_FIG_RE.match(c[2]) for c in left[-n:]) or not all(_FIG_RE.match(c[2]) for c in right[-n:]):
        return None
    lname, rname = " ".join(c[2] for c in left[:-n]).strip(), " ".join(c[2] for c in right[:-n]).strip()
    if not lname or not rname or any(_FIG_RE.match(c[2]) for c in left[:-n]) or any(_FIG_RE.match(c[2]) for c in right[:-n]):
        return None
    return (lname, left[-n:]), (rname, right[-n:])


def read(pdf: Path) -> list[dict]:
    rows: list[dict] = []
    agency = None
    table = cols = sub = None
    for pno, text in enumerate(afr.pages(pdf), 1):
        page_agency = _agency(text)
        if page_agency and page_agency != agency:
            table = cols = None  # a new agency's pages: no table runs on into them
        agency = page_agency or agency
        lines = text.splitlines()
        # a table open at the foot of the page runs on onto this one, for the rows printed straight after the page's
        # header (its agency total after the break); the first other line ends it
        carried = cols is not None
        title_above = None
        for i, line in enumerate(lines):
            if not line.strip():
                continue
            if carried and not _FIG_ROW.search(line):
                if re.search(r"Executive Budget|Agency Operating Detail|Table of Contents|in thousands", line):
                    continue  # the page's header or footer
                cols = None  # not a row of the table: it does not run on here
                carried = False
            h = _header(lines, i)
            if h:
                title, cols = h
                table = title or title_above
                sub = None
                continue
            cells = _cells(line)
            if cols and cells:
                n = len(cols)
                figs = [c for c in cells if _FIG_RE.match(c[2].replace(" ", ""))]
                if len(figs) >= n and all(_FIG_RE.match(c[2]) for c in cells[-n:]):
                    if (pair := _fused(cells, cols)) and table != "performance":
                        # two tables printed side by side, read as one line (FY2008-FY2013): the table's own row,
                        # its figures under its header, and the row printed beside it, with the figures and labels a
                        # whole-line reading gave it
                        for k, part in enumerate(pair):
                            if k == 1 and not all(_MONEY_FIG.match(c[2]) for c in part[1]):
                                continue  # a performance measure printed beside ("Number of ... 2 1 1 1"): not money
                            rows.append({"agency": agency, "table": " / ".join(x for x in (table, sub) if x) or None,
                                         "name": part[0], "values": {lab: _num(c[2]) for (_, lab), c in zip(cols, part[1])},
                                         "page": pno})  # fmt: skip
                        if _TOTAL.match(pair[0][0]) and pair[0][0].lower().startswith("agency total"):
                            cols = None
                            carried = False
                        continue
                    name = " ".join(c[2] for c in cells[:-n]).strip()
                    if not name:
                        continue
                    if table == "performance":
                        continue
                    values = {lab: _num(c[2]) for (_, lab), c in zip(cols, cells[-n:])}
                    rows.append({"agency": agency, "table": " / ".join(x for x in (table, sub) if x) or None,
                                 "name": name, "values": values, "page": pno})  # fmt: skip
                    if _TOTAL.match(name) and name.lower().startswith("agency total"):
                        cols = None  # the table ends with its agency total
                        carried = False
                    continue
                if not re.search(r"\d", line) and len(cells) == 1 and rows and rows[-1]["page"] == pno:
                    t = cells[0][2]
                    if len(t) < 40 and t[0].islower() or (t.split()[0][0].isupper() and len(t.split()) <= 3 and
                                                          not t.isupper() and rows[-1]["table"] == table):  # fmt: skip
                        # a row's name wrapped onto a second line ("Oversight")
                        if not _LABEL.match(t):
                            rows[-1]["name"] += " " + t
                            continue
                    sub = t  # a heading inside the table ("Category", "Appropriated Fund")
                    continue
            if cells and not re.search(r"\d", line) and len(cells) <= 2:
                title_above = cells[0][2]
    return rows


def checks(rows: list[dict]) -> list[dict]:
    """The agencies whose tables of one kind do not end in the same agency total, column by column."""
    totals: dict[tuple, dict[str, list]] = {}
    for r in rows:
        # a special line items table totals only those items
        name = r["name"].lower()
        if (
            name.startswith("agency total")
            and "appropriated" in name
            and "non" not in name
            and "special line" not in (r["table"] or "").lower()
        ):
            for k, v in r["values"].items():
                totals.setdefault((r["agency"], r["name"]), {}).setdefault(k, []).append(v)
    return [{"agency": a, "total": n, "column": k, "values": vs}
            for (a, n), cols in totals.items() for k, vs in cols.items() if len(set(vs)) > 1]  # fmt: skip


def render(rows: list[dict], fiscal_year: int, source: dict, problems: list[dict]) -> str:
    labels = sorted({k for r in rows for k in r["values"]})
    fm = {
        "kind": "executive_budget",
        "fiscal_year": fiscal_year,
        "rows": len(rows),
        "agencies": len({r["agency"] for r in rows}),
        "columns": labels,
        "totals_differing": json.dumps(problems),
        **source,
    }
    out = [
        frontmatter.dump(fm),
        f"The agency tables of the FY {fiscal_year} Executive Budget's agency detail book (the Governor's Office of "
        "Strategic Planning and Budgeting), in thousands of dollars as printed (`azlex_tools.finance.exec_budget`). `values` "
        "holds each column under its printed label: the actual of two years before, the appropriation, the "
        "recommendation.",
        "",
        "| agency | table | name | values | page |",
        "|---|---|---|---|---:|",
    ]
    for r in rows:
        vals = json.dumps(r["values"], ensure_ascii=False)
        out.append(f"| {r['agency'] or ''} | {r['table'] or ''} | {r['name'].replace('|', '/')} | {vals} | {r['page']} |")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("pdf", type=Path)
    ap.add_argument("--fiscal-year", type=int, required=True)
    ap.add_argument("--out", type=Path, default=OUT_DIR)
    ap.add_argument("--log", type=Path, default=Path("data/research/ospb/files.jsonl"))
    args = ap.parse_args(argv)
    source = {}
    if args.log.is_file():
        for line in args.log.read_text().splitlines():
            r = json.loads(line)
            if Path(r["file"]) == args.pdf:
                source = {"source_url": r["url"], "wayback_url": r["wayback_url"], "sha256": r["sha256"]}
    rows = read(args.pdf)
    problems = checks(rows)
    args.out.mkdir(parents=True, exist_ok=True)
    out = args.out / f"exec-fy{args.fiscal_year}.md"
    out.write_text(render(rows, args.fiscal_year, source, problems))
    print(f"FY{args.fiscal_year}: {len(rows)} rows, {len({r['agency'] for r in rows})} agencies, "
          f"{len(problems)} totals differing -> {out}")  # fmt: skip
    return 0


# what a printed column holds, from its label
_KINDS = (
    (re.compile(r"(?i)supplemental"), "supplemental_recommendation"),
    (re.compile(r"(?i)net change"), "change"),
    (re.compile(r"(?i)exec|recommend|budget\b"), "recommendation"),
    (re.compile(r"(?i)exp\. plan|expenditure plan"), "expenditure_plan"),
    (re.compile(r"(?i)approp"), "appropriation"),
    (re.compile(r"(?i)actual"), "actual"),
    (re.compile(r"(?i)estimate"), "estimate"),
)


def kind_of(label: str) -> tuple[int | None, str | None]:
    """A column label's fiscal year and what it holds: "FY 2024 Actual" -> (2024, "actual"). A label with no year
    (the revenue appendix's "Actual") gives (None, None)."""
    m = re.search(r"FY ?(\d{4})", label)
    if not m:
        return None, None
    for rx, kind in _KINDS:
        if rx.search(label.replace(m[0], "")):
            return int(m[1]), kind
    return int(m[1]), None


def load(path: Path) -> tuple[dict, list[dict]]:
    """A written file's front matter and rows (``values`` parsed)."""
    meta, body = frontmatter.read(path)
    rows = []
    for line in body.splitlines():
        if not line.startswith("| ") or line.startswith("| agency |") or line.startswith("|---"):
            continue
        cells = line[2:].rstrip(" |").split(" | ")
        if len(cells) != 5:
            continue
        agency, table, name, values, page = cells
        rows.append({"agency": agency or None, "table": table or None, "name": name, "values": json.loads(values),
                     "page": int(page)})  # fmt: skip
    return meta, rows


def files(root: Path) -> list[Path]:
    return sorted((root / "finance").glob("exec-fy*.md"))


if __name__ == "__main__":
    raise SystemExit(main())
