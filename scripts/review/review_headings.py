"""Settle review-queue "add" rows inside whole-title or whole-chapter additions from the section headings the page
prints. Only the act section's own pages are searched (the ``pages:`` of its unit file): a long act prints the same
number as a heading elsewhere (1977 ch. 142 adds chapter 11 in sec. 60 and renumbers into chapter 41 in sec. 171; a
search of the whole act once confirmed the title's misread 13-4102 from sec. 171's page).

- Rule ``body``, for a row whose number the body and the act's title print differently: the body's number is a section
  heading in two readers (the volume's text layer, GLM-OCR, DeepSeek-OCR-2, our Tesseract text), or in one whose
  heading is the one the compilations give that number, and no reader prints the title's number as a heading.
- Rule A: the row's number is a heading in the text layer and the act does not already hold it.
- Rule B: one heading with the same number after the hyphen under another title (a misread title number).
- Rule C: one heading a single digit away.

Writes a JSON list of (row, section, page, rule, readers) to argv[1]; the rows are moved with ``review_move`` and a
label saying which readers print the heading, on which page.
"""

import json
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from review_settle import READERS, Pages  # noqa: E402

from azlex_tools.session_laws import reviewed  # noqa: E402

_HEAD = r"(?m)^\W{0,3}§?\s*(\d{1,2}[A-Z]?-\d{2,5}(?:\.\d{1,3})?)\.\s+([A-Z][^\n]{0,60})"


def unit_pages(con: sqlite3.Connection, aid: int, sec: str) -> tuple[str, list[int]]:
    """The volume and the pages the act section's unit was split from."""
    path, node = con.execute("select path, node_id from acts where id=?", (aid,)).fetchone()
    f = Path("ars") / path / f"section-{sec}.md"
    m = re.search(r"^pages: \[([\d, ]+)\]", f.read_text()[:3000], re.M) if node and f.exists() else None
    pages = [int(x) for x in m.group(1).split(",")] if m else []
    return node, list(range(pages[0], pages[-1] + 1)) if pages else []


def headings(pages: Pages, node: str, pp: list[int]) -> dict[str, dict[str, tuple[int, str]]]:
    """Per reader, the section headings its text prints on the pages: number -> (page, heading)."""
    out: dict[str, dict[str, tuple[int, str]]] = {}
    for r in (*READERS, "our OCR"):
        for p in pp:
            f = Path(f"data/azmemory/ocr/{node}/p{p:04d}.txt")
            t = (f.read_text(errors="replace") if f.exists() else "") if r == "our OCR" else pages.text(r, node, p) or ""
            for m in re.finditer(_HEAD, t):
                if not re.fullmatch(r"\d+-" + str(p), m.group(1)):  # not a running page number
                    out.setdefault(r, {}).setdefault(m.group(1), (p, m.group(2)))
    return out


def main() -> None:
    con = sqlite3.connect("dist/azlex.sqlite")
    pages = Pages()
    key = lambda s: re.sub(r"[^a-z]", "", (s or "").lower())[:14]  # noqa: E731
    one = lambda x, y: len(x) == len(y) and sum(i != j for i, j in zip(x, y)) == 1  # noqa: E731
    out = []
    for line in Path("data/review/low-confidence.md").read_text().splitlines():
        if not re.match(r"^\| \d+ \|", line):
            continue
        c = [x.strip() for x in line.strip()[1:-1].split("|")]
        if c[9] or c[4] != "add" or not c[5] or c[5].startswith(("AC", "RC", "RS")):
            continue
        row = {"year": int(c[1]), "chapter": re.sub(r"\s*\(.*\)$", "", c[2]), "act_section": c[3], "action": "add", "as_read": c[5]}  # fmt: skip
        if m := re.search(r"\((?:(\d+)\w\w S\.S\.|(regular))\)", c[2]):
            row["session"] = m.group(1) or "regular"
        aid = reviewed._act(con, row, [])
        if not aid:
            continue
        node, pp = unit_pages(con, aid, c[3])
        if not pp:
            continue
        heads = headings(pages, node, pp)
        have = {
            x
            for (x,) in con.execute(
                "select section from act_sections where act_id=? and section is not null and confidence='high'", (aid,)
            )
        }
        a = c[5]
        pick = rule = None
        who: list[str] = []
        if m := re.search(r"number read as (\S+) in the body, (\S+) in the title", c[6]):
            body, title = m.groups()
            who = [r for r, h in heads.items() if body in h]
            comp = {key(h) for (h,) in con.execute("select distinct heading from section_versions where section=?", (body,))}
            known = any(key(heads[r][body][1]) in comp for r in who)
            if not any(title in h for h in heads.values()) and (len(who) >= 2 or (who and known)):
                pick, rule = body, "body"
        else:
            nums = set(heads.get("text layer", {}))
            who = ["text layer"]
            if a in nums and a not in have:
                pick, rule = a, "A"
            else:
                rest = a.partition("-")[2]
                same = [h for h in nums if h.split("-", 1)[1] == rest and h not in have]
                dig = [h for h in nums if h not in have and one(h.replace("-", ""), a.replace("-", ""))]
                pick, rule = (same[0], "B") if len(same) == 1 else ((dig[0], "C") if len(dig) == 1 else (None, None))
        pg = [heads[r][pick][0] for r in who if pick in heads.get(r, {})]
        print(c[0], c[1], c[2], a, "->", pick, rule, who if pick else "", pg[:1])
        if pick:
            out.append((int(c[0]), pick, pg[0], rule, who))
    json.dump(out, open(sys.argv[1], "w"))
    print(len(out), "single candidates")


if __name__ == "__main__":
    main()
