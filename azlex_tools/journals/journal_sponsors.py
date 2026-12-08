"""Senators' bills from the Senate journal's index of senators.

The index (2007 on) lists under each senator the measures they introduced, prime sponsor or co-sponsor, by short
title with the measure's number, its chapter if enacted and a veto, then the senator's totals::

    ALLEN, SYLVIA (R) District 6
    Bills, Memorials and Resolutions introduced:
     *  appropriation; commission for postsecondary education - now: TPT; over the top  (SB 1019, CH 189)
        appropriation; interoperable communication system  (HB 2565)
        legislators; mileage rate; distance  (SB 1558 - VETOED)
    Prime Sponsored Bills = 27
    Co-Sponsored Bills = 29                                                      (2019)

A star at the left margin, on the line of an item's first words, "Denotes prime sponsor". The star is a separate
glyph, sometimes in a separate text block, so it is placed by its height on the page, not by reading order. Each
senator's counted prime sponsorships and items are checked against the printed totals; a senator whose counts
disagree is listed in ``checks`` (2007's journal is OCR; 2009-2010 count more stars than their totals). The House
journals print no such index: House members' sponsorships are not known from them.

    uv run python -m azlex_tools.journals.journal_sponsors data/research/journals --root ars
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import pymupdf

from azlex_tools import frontmatter
from azlex_tools.journals import journal_committees
from azlex_tools.session_laws import tosa

OUT_NAME = "sponsors.md"
# "(SB 1019, CH 189)", "(SB 1558 - VETOED)", "(SB 117 5)" (2007's OCR), "(SB 1368, CH 339 RFE)"
_MEASURE = re.compile(r"\(\s*([SH])\s*(B|CR|JR|CM|JM|R|M)\s*(\d[\d ]{2,4}\d)\s*(?:,\s*CH\s*(\d+))?[^)]*?(-\s*VETOED)?[^)]*\)")
_RUNNING = re.compile(r"^(?:\d+\s+)?INDEX OF SENATORS(?:\s+\d+)?$|^\d{1,4}$")
# the lines of an entry that are not its items: each ends the item being read
_OTHER = re.compile(
    r"^(?:Bills, Memorials|Prime Sponsored|Co-Sponsored|Total Bills|Committee Appointments|Standing Committees|"
    r"Personal Privilege|Explanation of|Excused|Presided|Statutory|Conference Committees|Approval granted|"
    r"Other Committees|Resigned|Sworn|Appointed|President of the Senate|President Pro Tempore|Majority|Minority)"
)
_TOTALS = re.compile(r"Prime Sponsored Bills\s*=\s*(\d+)|Total Bills\s*=\s*(\d+)")


def page_lines(page) -> list[tuple[float, str, bool]]:
    """(height, text, starred) for each line of a page in reading order; a star glyph marks the line whose height
    it is printed at."""
    words = page.get_text("words")  # x0, y0, x1, y1, word, block, line, word number
    stars, by_line = [], {}
    for w in words:
        text = w[4]
        if text in ("*", "•"):
            stars.append(w)
            continue
        if text.startswith("*"):
            stars.append(w)
            text = text[1:]
        if text:
            by_line.setdefault((w[5], w[6]), []).append((w[0], (w[1] + w[3]) / 2, text))
    lines = []
    for ws in by_line.values():
        ws.sort()
        lines.append([ws[0][1], ws[0][0], " ".join(t for _, _, t in ws), False])
    lines.sort(key=lambda x: (round(x[0]), x[1]))
    merged: list[list] = []
    for line in lines:  # the parts of one printed line, split over text blocks
        if merged and abs(merged[-1][0] - line[0]) < 2.5:
            merged[-1][2] += " " + line[2]
        else:
            merged.append(line)
    ys = [(s[1] + s[3]) / 2 for s in stars]
    if not merged or not ys:
        return [(y, t.strip(), st) for y, _, t, st in merged]
    # an OCR'd page (2007) sets its stars a few points off their lines: the shift that brings them closest is taken
    heights = [line[0] for line in merged]
    shift = min((d / 2 for d in range(-12, 13)), key=lambda d: sum(min(abs(h - y - d) for h in heights) for y in ys))
    for y in ys:
        near = min(merged, key=lambda line: abs(line[0] - y - shift))
        if abs(near[0] - y - shift) < 8:
            near[3] = True
    return [(y, t.strip(), st) for y, _, t, st in merged]


def parse(pdf: Path) -> list[dict]:
    """Each senator of the index: ``name`` (as printed, "ALLEN, SYLVIA"), ``party``, ``district``, ``items``
    (measure, prime, chapter, vetoed, title) and the printed totals."""
    doc = pymupdf.open(pdf)
    _, pages = journal_committees.senate_index(pdf)
    pages = list(range(pages[0], pages[-1] + 1)) if pages else []  # every page between: a page's head can be missed
    senators: list[dict] = []
    cur, buf, star = None, [], False
    for p in pages:
        for _, s, starred in page_lines(doc[p - 1]):
            if m := journal_committees._SENATOR.match(s):
                cur = {
                    "name": f"{m.group(1)}, {m.group(2)}",
                    "party": m.group(3),
                    "district": journal_committees.district_number(m.group(4)),
                    "items": [],
                    "prime_printed": None,
                    "total_printed": None,
                    "page": p,
                }
                senators.append(cur)
                buf = []
                continue
            if cur is None or _RUNNING.match(s):
                continue
            for t in _TOTALS.finditer(s):
                if t.group(1):
                    cur["prime_printed"] = int(t.group(1))
                if t.group(2):
                    cur["total_printed"] = int(t.group(2))
            if _OTHER.match(s):
                buf = []
                continue
            if not buf:
                star = starred
            buf.append(s)
            text = " ".join(buf)
            found = list(_MEASURE.finditer(text))
            for m in found:
                title = re.sub(r"\s+", " ", text[: m.start()]).strip(" .")
                cur["items"].append(
                    {
                        "measure": m.group(1) + m.group(2) + m.group(3).replace(" ", ""),
                        "prime": star,
                        "chapter": int(m.group(4)) if m.group(4) else None,
                        "vetoed": bool(m.group(5)),
                        "title": title or None,
                    }
                )
            if found:
                buf = []
    for sen in senators:
        sen["checks"] = check(sen)
    return senators


def check(sen: dict) -> list[str]:
    """Where the starred and listed items differ from the printed totals. Items beyond the totals that are all
    starred (2009-2010: Burns 29 more of each) are measures the totals leave out, likely a special session's,
    and are not counted against the stars."""
    out = []
    prime = sum(1 for i in sen["items"] if i["prime"])
    if None not in (sen["prime_printed"], sen["total_printed"]):
        extra = len(sen["items"]) - sen["total_printed"]
        if extra > 0 and prime - sen["prime_printed"] == extra:
            return []
    if sen["prime_printed"] is not None and prime != sen["prime_printed"]:
        out.append(f"prime: {sen['prime_printed']} printed, {prime} starred")
    if sen["total_printed"] is not None and len(sen["items"]) != sen["total_printed"]:
        out.append(f"total: {sen['total_printed']} printed, {len(sen['items'])} listed")
    return out


def render(slug: str, year: int, senators: list[dict], source: dict) -> str:
    fm = {
        "kind": "sponsors",
        "session": slug,
        "year": year,
        "version": 1,
        "source": f"the Senate journal's index of senators ({year})",
        "source_url": source.get("url"),
        "sha256": source.get("sha256"),
        "senators": len(senators),
        "items": sum(len(s["items"]) for s in senators),
        "checks_failed": sum(1 for s in senators if s["checks"]),
    }
    out = [
        frontmatter.dump(fm),
        "",
        "The measures each senator introduced, as the Senate journal's index of senators lists them "
        "(`azlex_tools.journals.journal_sponsors`): `prime` where the index stars the senator as prime sponsor, else a "
        "co-sponsor. A senator's `check` says where the starred or listed items differ from the printed totals. "
        "The index lists a special session's measures with the regular session's.",
        "",
    ]
    for s in senators:
        out += [f"## {s['name']} ({s['party']}) District {s['district']}", "", f"- page: {s['page']}"]
        if s["prime_printed"] is not None:
            out.append(f"- prime printed: {s['prime_printed']}")
        if s["total_printed"] is not None:
            out.append(f"- total printed: {s['total_printed']}")
        for c in s["checks"]:
            out.append(f"- check: {c}")
        out += ["", "| measure | role | chapter | vetoed | title |", "|---|---|---|---|---|"]
        for i in s["items"]:
            title = (i["title"] or "").replace("|", "/")
            out.append(
                f"| {i['measure']} | {'prime' if i['prime'] else 'cosponsor'} | {i['chapter'] or ''} | "
                f"{'yes' if i['vetoed'] else ''} | {title} |"
            )
        out.append("")
    return "\n".join(out)


_HEAD = re.compile(r"^## (.+?) \(([RDI])\) District (\d+)$")
_ROW = re.compile(r"^\| ([A-Z]+\d+) \| (prime|cosponsor) \| (\d*) \| (yes)? ?\| (.*) \|$")


def load_session(path: Path) -> tuple[dict, list[dict]]:
    """(front matter, senators) of a ``sponsors.md``."""
    fm, body = frontmatter.read(path)
    senators, cur = [], None
    for line in body.splitlines():
        if m := _HEAD.match(line):
            cur = {"name": m.group(1), "party": m.group(2), "district": int(m.group(3)), "items": [], "checks": []}
            senators.append(cur)
        elif cur is not None and line.startswith("- check: "):
            cur["checks"].append(line[len("- check: ") :])
        elif cur is not None and (m := _ROW.match(line)):
            cur["items"].append(
                {
                    "measure": m.group(1),
                    "prime": m.group(2) == "prime",
                    "chapter": int(m.group(3)) if m.group(3) else None,
                    "vetoed": bool(m.group(4)),
                    "title": m.group(5).strip() or None,
                }
            )
    return fm, senators


def main(argv: list[str] | None = None) -> int:
    import json

    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("folder", type=Path, help="the journals' folder (data/research/journals)")
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    meta = {}
    if (args.folder / "journals.jsonl").exists():
        for line in (args.folder / "journals.jsonl").read_text().splitlines():
            r = json.loads(line)
            meta[Path(r["pdf"]).name] = r
    for pdf in sorted(args.folder.glob("senate-[12][0-9][0-9][0-9].pdf")):
        year = int(pdf.stem.split("-")[1])
        senators = parse(pdf)
        bad = [s["name"] for s in senators if s["checks"]]
        print(
            f"{pdf.name}: {len(senators)} senators, {sum(len(s['items']) for s in senators)} items, {len(bad)} with a check",
            file=sys.stderr,
        )
        if args.dry_run or not senators:
            continue
        slug = tosa.regular_slug(year)
        dirs = sorted(args.root.glob(f"*/{slug}"))
        if not dirs:
            print(f"{slug}: no session folder", file=sys.stderr)
            continue
        (dirs[0] / OUT_NAME).write_text(render(slug, year, senators, meta.get(pdf.name, {})), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
