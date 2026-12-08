"""Act sections the index lost (the OCR ran them into a neighbour, so no unit carries their number), read from the
page by the machine readers review_settle uses: the volume's text layer, GLM-OCR and DeepSeek-OCR-2.

For each act with a gap in its section numbers, each reader's "Sec. N." opening sentence on the act's pages is parsed
by the act parser. A section is recovered when

- two readers give the same high-confidence changes (a page with one reader is listed for the GPU worker, not settled);
- every number they give is within two digits of a number in our Tesseract text of the same page (the guard: it is
  not itself a reader), or is named in the act's title; a whole chapter's or article's change needs each of its
  numbers printed after its word somewhere on the page (``scope_in_ocr``: each pair is looked for on its own, not
  as one phrase);
- on a page another act shares, the act's title names every number (that act's own Sec. N. may be the one read);
- the changes are not already in the act (a section filed under another number: a duplicate unit, a neighbour).

A section whose readers find no change (an appropriation, a purpose clause) makes no row. Recovered sections are
printed as queue rows with the action ``missing`` and the changes, for ``review_move`` (labelled as read by machines);
the rest, where a reader finds a change but the guard or agreement fails, as rows for a human reviewer with the readings as
hints.

    uv run python scripts/review/recover_sections.py --act 8297           # report only
"""

from __future__ import annotations

import argparse
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from review_settle import READERS, Pages, near, passage  # noqa: E402

from azlex_tools.session_laws import acts  # noqa: E402

DB = Path(__import__("os").environ.get("AZLEX_DB", "dist/azlex.sqlite"))


def tesseract(node: str, page: int) -> str:
    f = Path(f"data/azmemory/ocr/{node}/p{page:04d}.txt")
    return f.read_text(errors="replace") if f.exists() else ""


def _form(action, section, new, title, chapter, article) -> str:
    """A change in the corrections grammar (``azlex_tools.session_laws.reviewed``): what review_move writes and the index reads."""
    if section:
        return f"{action} {section}" + (f" > {new}" if new else "")
    return f"{action} title {title}" + (f" chapter {chapter}" if chapter else "") + (f" article {article}" if article else "")


def scope_in_ocr(change: str, ocr: str) -> bool:
    """A whole chapter's or article's change ("add title 41 chapter 7 article 3") holds only where the Tesseract
    text prints each of its numbers after its word ("chapter 7"); a section's change is checked by its number. With
    no such check its guard was ``all([])``, always true."""
    if re.match(r"\S+ \d+[A-Z]?-", change):
        return True
    parts = re.findall(r"\b(title|chapter|article) (\d+(?:\.\d+)?)", change)
    # "articles 32 and 33" prints article 33 a few words after its word
    return bool(parts) and all(re.search(rf"\b{w}s?\s+(?:[\d.]+[A-Z]?,?\s+(?:and\s+|through\s+)?){{0,4}}{re.escape(n)}\b", ocr, re.I)
                               for w, n in parts)  # fmt: skip


def changes(sentence: str, sec: str) -> list[str]:
    """The high-confidence A.R.S. changes the parser reads in a reader's passage, sections and whole chapters or articles
    alike, its subsections split as review_settle does."""
    sentence = re.sub(r"\s+(?=[B-Z]\.\s+[A-Z])", "\n\n", sentence)
    u = acts.classify_unit(acts.Unit(number=sec, text=f"Sec. {sec}. {sentence}\n\nText."))
    out = [
        _form(c.action, c.section, c.new_number, c.scope_title, c.scope_chapter, c.scope_article)
        for c in acts.parse_unit_changes(u)
        if c.confidence == "high" and c.target_kind == "ars" and (c.section or c.scope_title)
    ]
    return sorted(set(out))


def label(con: sqlite3.Connection, aid: int) -> tuple[int, str]:
    """The act's year and chapter as the queue writes them, a special session named ("3 (3rd S.S.)")."""
    year, chapter, slug = con.execute("SELECT year, chapter, session_slug FROM acts WHERE id = ?", (aid,)).fetchone()
    if m := re.search(r"(\d+)(?:st|nd|rd|th)-special", slug):
        k = int(m.group(1))
        chapter = f"{chapter} ({k}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(k if k < 20 else k % 10, 'th') } S.S.)"
    return year, chapter


def gaps(con: sqlite3.Connection, aid: int) -> list[int]:
    nums = {int(n) for (n,) in con.execute("SELECT number FROM act_units WHERE act_id = ?", (aid,)) if n and n.isdigit()}
    return [n for n in range(1, max(nums, default=0)) if n not in nums]


def recover(con: sqlite3.Connection, pages: Pages, aid: int) -> tuple[list, list, list]:
    year, node, first, last, title = con.execute(
        "SELECT year, node_id, page_first, page_last, title_text FROM acts WHERE id = ?", (aid,)
    ).fetchone()
    title = title or ""
    held = {_form(*r) for r in con.execute(
        "SELECT action, section, new_number, scope_title, scope_chapter, scope_article FROM act_sections WHERE act_id = ?",
        (aid,))}  # fmt: skip
    settled, user, one_reader = [], [], []
    reviewed_secs = {x for (x,) in con.execute("SELECT DISTINCT act_section FROM act_sections WHERE act_id = ?", (aid,))}
    for n in gaps(con, aid):
        sec = str(n)
        if sec in reviewed_secs:  # a section a human reviewer or an earlier run already read
            continue
        for page in range(first, last + 1):
            sents = {r: passage(pages.text(r, node, page), sec) for r in READERS}
            got = {r: changes(s, sec) for r, s in sents.items() if s}
            got = {r: c for r, c in got.items() if c}
            if not got:
                continue
            ocr = tesseract(node, page)
            read = re.findall(r"\d+[A-Z]?-\d+(?:\.\d+)?[a-z]?|\b\d{3,5}[a-z]?\b", ocr)
            agree = [(a, b) for i, a in enumerate(got) for b in list(got)[i + 1 :] if got[a] == got[b]]
            hint = "; ".join(f"{r}: {s[:160]}" for r, s in sents.items() if s)
            if not agree:
                (one_reader if len(got) == 1 else user).append((sec, page, node, got, hint))
                break
            ch = got[agree[0][0]]
            nums = [x for c in ch for x in re.findall(r"\d+[A-Z]?-\d+(?:\.\d+)?[a-z]?", c)]
            guard = all(any(near(x, y) for y in read) or x in title for x in nums) and all(scope_in_ocr(c, ocr) for c in ch)
            # a page another act shares may print that act's section of the same number: there, the act's own title
            # must name every number
            if con.execute(
                "SELECT 1 FROM acts WHERE node_id = ? AND id != ? AND page_first <= ? AND page_last >= ?",
                (node, aid, page, page),
            ).fetchone():
                guard = guard and bool(nums) and all(x in title for x in nums)
            new = [c for c in ch if c not in held]
            if guard and new:
                settled.append((sec, page, node, new, f"{agree[0][0]} and {agree[0][1]} agree"))
            elif not guard:
                user.append((sec, page, node, got, hint))
            break
    return settled, user, one_reader


def main(argv: list[str] | None = None) -> int:
    assert __doc__ is not None
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--act", type=int, nargs="+", required=True)
    ap.add_argument("--write", action="store_true", help="add the settled sections to the queue and move them")
    args = ap.parse_args(argv)
    rows, moves = [], []
    queue, done = Path("data/review/low-confidence.md"), Path("data/review/reviewed.md")
    nxt = 1 + max(int(m) for f in (queue, done) for m in re.findall(r"(?m)^\| (\d+) \|", f.read_text()))
    con = sqlite3.connect(DB)
    pages = Pages()
    for aid in args.act:
        settled, user, one = recover(con, pages, aid)
        print(f"act {aid}: gaps {gaps(con, aid)}")
        for sec, page, node, ch, why in settled:
            print(f"  settle sec. {sec} p. {page} ({why}): " + "; ".join(ch))
            year, chapter = label(con, aid)
            url = f"[p. {page}](https://azmemory.azlibrary.gov/nodes/view/{node})"
            rows.append(f"| {nxt} | {year} | {chapter} | {sec} | missing |  | no unit of its own: our OCR ran it into a"
                        f" neighbour |  | {url} | |")  # fmt: skip
            moves.append(f"{nxt}=read by machines ({why}, matching our OCR's numbers)::" + "; ".join(ch))
            nxt += 1
        # "user": the readers disagree, or they agree and our OCR's numbers do not bear them out (the guard failed)
        for kind, items in (
            ("the readers disagree or our OCR does not bear them out", user),
            ("only one reader could read it", one),
        ):
            for sec, page, node, got, hint in items:
                print(f"  for a human reviewer ({kind}) sec. {sec} p. {page}: {hint[:160]}")
                year, chapter = label(con, aid)
                url = f"[p. {page}](https://azmemory.azlibrary.gov/nodes/view/{node})"
                read = "; ".join(f"{r}: {', '.join(c)}" for r, c in got.items())
                rows.append(f"| {nxt} | {year} | {chapter} | {sec} | missing |  | no unit of its own (our OCR ran it into"
                            f" a neighbour); {kind}: {read[:200].replace('|', '/')} | {hint[:400].replace('|', '/')} | {url} | |")  # fmt: skip
                nxt += 1
    if args.write and rows:
        with queue.open("a") as fh:
            fh.write("\n".join(rows) + "\n")
        if moves:  # the settled ones; the rest stay in the queue for a human reviewer
            subprocess.run([sys.executable, "scripts/review/review_move.py", *moves], check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
