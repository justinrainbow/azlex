"""Settle review-queue rows (``data/review/low-confidence.md``) that machine readers agree on, and write each row's
readings in its ``hint`` column for a human reviewer.

Readers of the row's page: the volume's own text layer (Arizona Memory's OCR, pre-2020 volumes; the 2020-2024
layers are defective), GLM-OCR and DeepSeek-OCR-2 (``data/azmemory/vlm``). From each, the act section's opening
sentence ("Sec. 12. REPEAL. Sections 11-1301, ... are hereby repealed.") is parsed by the act parser itself, so lists
and ranges come out as the parser would read them. A row is settled when

- two readers give the same high-confidence changes, of the row's action;
- the sentence matches our own OCR of this act's section (difflib ratio >= 0.6), so it is not the other act's
  section of the same number on a shared page;
- every settled number is within two digits of a number our OCR read for the row, or is named in the act's title
  (the sentence's wording alone matches any act's: "Section X, Arizona Revised Statutes, is amended to read").

The settled changes never drop other readings (``only:`` is kept for a human reviewer's own readings); the index labels them
as read by machines, not checked by a person.

    uv run python scripts/review/review_settle.py            # report only
    uv run python scripts/review/review_settle.py --write    # move settled rows, refresh the hints
"""

from __future__ import annotations

import argparse
import difflib
import re
import sqlite3
import subprocess
import sys
import zlib
from pathlib import Path
from typing import cast

from azlex_tools.session_laws import acts, reviewed

QUEUE = Path("data/review/low-confidence.md")
DB = Path("dist/azlex.sqlite")
_ROW = re.compile(r"^\| (\d+) \|")
_PAGE = re.compile(r"\[p\. (\d+)\]\(https://azmemory\.azlibrary\.gov/nodes/view/(\d+)\)")
_END = re.compile(
    r"(?:is|are)\s+(?:hereby\s+)?(?:further\s+)?(?:amended[^:]{0,40}?(?:to\s+read|as\s+follows)|repealed)[^.:]{0,160}?[.:]"
)
READERS = ("text layer", "glm-ocr", "deepseek-ocr-2")


def _flat(t: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"-\s*\n\s*(?=[a-z])", "", t).replace("§", ""))


class Pages:
    def __init__(self) -> None:
        self.docs: dict = {}

    def text(self, reader: str, node: str, page: int) -> str | None:
        if reader == "text layer":
            import pymupdf

            if node not in self.docs:
                f = Path(f"data/azmemory/pdf/{node}.pdf")
                self.docs[node] = pymupdf.open(f) if f.exists() else None
            d = self.docs[node]
            if d is None or not 0 < page <= d.page_count:
                return None
            return _flat(d[page - 1].get_text())
        f = Path(f"data/azmemory/vlm/{node}/p{page:04d}.{reader}.md")
        if not f.exists():
            return None
        t = f.read_text().split("---", 2)[-1]
        return _flat(re.sub(r"<\|ref\|>.*?<\|/det\|>", "", t, flags=re.S))


def passage(text: str | None, sec: str) -> str | None:
    """The act section's opening sentence on the page, through its verb."""
    if not text:
        return None
    m = re.search(rf"(?:Sec\.|Section|SECTION|Sec)\s*{re.escape(sec)}\s*\.\s*", text)
    if not m:
        return None
    rest = text[m.end() : m.end() + 1500]
    e = _END.search(rest)
    return rest[: e.end()].strip() if e else None


def changes_of(sentence: str, sec: str, year: int) -> list[tuple]:
    # a reader's passage runs a section's subsections together; each is its own paragraph, as in our OCR, or the verb
    # of "B. Title 28, chapter 8, article 3 ... is repealed." falls on a section A only cites (1974 ch. 139 sec. 25)
    sentence = re.sub(r"\s+(?=[B-Z]\.\s+[A-Z])", "\n\n", sentence)
    u = acts.Unit(number=sec, text=f"Sec. {sec}. {sentence}\n\nText.")
    acts.classify_unit(u)
    out = []
    for c in acts.parse_unit_changes(u):
        if c.target_kind == "session_law" and c.target_year and c.target_chapter:
            # low until the index finds the law it names; checked below against the acts the index holds
            law = f"Laws {c.target_year} {c.target_session} ch {c.target_chapter}"
            out.append((c.action, law + (f" § {c.target_section}" if c.target_section else ""), None))
            continue
        if c.confidence != "high" or not c.section:
            continue
        s = c.section
        if year < 1956 and re.fullmatch(r"\d+-\d+[a-z]?", s):
            s = "AC1939 " + s
        out.append((c.action, s, c.new_number))
    return sorted(set(out))


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s)


def near(a: str, b: str) -> bool:
    a, b = _digits(a), _digits(b)
    if not a or not b:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) <= 2
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.75


def law_ok(con: sqlite3.Connection, law: str, why: str) -> bool:
    """A session law the readers name: the index holds that act (and its section), and our OCR read the same chapter and
    section give or take a digit ("Laws 1998, chapter 252, section 138" for "Laws 1993, chapter 252, section 133")."""
    from azlex_tools.index import _acts_by_session_chapter

    m = re.fullmatch(r"Laws (\d{4}) (\S+) ch (\d+)(?: § (\w+))?", law)
    if not m:
        return False
    year, session, chapter, section = int(m.group(1)), m.group(2), m.group(3), m.group(4)
    aid = _acts_by_session_chapter(con).get((year, session, chapter.lstrip("0")))
    if not aid or (section and not con.execute(
        "SELECT 1 FROM act_units WHERE act_id = ? AND number = ?", (aid, section)
    ).fetchone()):  # fmt: skip
        return False
    o = re.search(r"chapter (\d+)(?:, section (\w+))?", why)
    one = lambda a, b: len(a) == len(b) and sum(x != y for x, y in zip(a, b)) <= 1  # noqa: E731
    return bool(o and one(o.group(1), chapter) and (not section or (o.group(2) and one(o.group(2), section))))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--skip", type=int, nargs="*", default=[], help="rows to leave for a human reviewer")
    args = ap.parse_args(argv)
    con = sqlite3.connect(DB)
    pages = Pages()
    settle, hints = [], {}
    for line in QUEUE.read_text().splitlines():
        if not _ROW.match(line):
            continue
        c = [x.strip() for x in line.strip()[1:-1].split("|")]
        if c[9] or "skip" in c[7]:
            continue
        pm = _PAGE.search(line)
        if not pm:
            continue
        n, year, sec, action = int(c[0]), int(c[1]), c[3], c[4]
        page, node = int(pm.group(1)), pm.group(2)
        row = {"year": year, "chapter": re.sub(r"\s*\(.*\)$", "", c[2]), "act_section": sec or None, "action": action,
               "as_read": c[5] or None}  # fmt: skip
        if m := re.search(r"\((?:(\d+)\w\w S\.S\.|(regular))\)", c[2]):
            row["session"] = m.group(1) or "regular"
        aid = reviewed._act(con, row, [])
        sents = {r: passage(pages.text(r, node, page), sec) for r in READERS}
        # a section heading changed is not the section amended: left to a human reviewer
        sents = {
            r: s for r, s in sents.items() if not (s and re.search(r"(?i)\bsection\s+heading|heading\s+(?:of|for)\s+section", s))
        }
        got = {r: changes_of(s, sec, year) for r, s in sents.items() if s}
        # our OCR of this act's section, and what it and the title read
        ocr = ""
        title = ""
        if aid:
            b = con.execute("SELECT body_z FROM act_units WHERE act_id = ? AND number = ?", (aid, sec)).fetchone()
            ocr = _flat(zlib.decompress(b[0]).decode()) if b else ""
            title = con.execute("SELECT title_text FROM acts WHERE id = ?", (aid,)).fetchone()[0] or ""
        read = re.findall(r"\d+[A-Z]?-\d+(?:\.\d+)?[a-z]?|\b\d{3,5}[a-z]?\b", " ".join((c[5], c[6], ocr[:1500])))
        agree = [(r1, r2) for i, r1 in enumerate(got) for r2 in list(got)[i + 1 :] if got[r1] and got[r1] == got[r2]]
        verdict = None
        if agree:
            r1, r2 = agree[0]
            ch = got[r1]
            sent = cast(str, sents[r1])  # got holds only the readers with a passage
            body = re.sub(rf"^(?:Sec\.|Section)\s*{re.escape(sec)}\.\s*", "", ocr)
            ratio = difflib.SequenceMatcher(None, body[: len(sent) + 10].lower(), sent.lower(), autojunk=False).ratio()
            in_title = lambda s: re.sub(r"^\w+\d* ", "", s) in title  # noqa: E731
            ok_nums = all(
                law_ok(con, s, c[6]) if s.startswith("Laws ") else any(near(s, r) for r in read) or in_title(s) for _, s, _ in ch
            )
            listed = {s for _, s, _ in ch}
            others = set()  # what the index already reads elsewhere in this act section
            if aid:
                others = {x for (x,) in con.execute(
                    "SELECT section FROM act_sections WHERE act_id = ? AND act_section IS ? AND section IS NOT NULL"
                    " AND NOT (confidence = 'low' AND section IS ?)", (aid, sec, row["as_read"]))}  # fmt: skip
            # a misread number corrects to one the act section does not already hold (else the readers stopped short
            # of the sentence that has it)
            fits = (
                not row["as_read"] or row["as_read"] in listed or any(near(row["as_read"], x) and x not in others for x in listed)
            )
            # the section's whole list only when our OCR shows no further sentence of the same action after this one
            tail = body[len(sent) - 40 :] if len(body) > len(sent) else ""
            more = bool(
                re.search(
                    r"\b(?:is|are)\s+(?:hereby\s+)?"
                    + {"repeal": "repealed", "amend": "amended", "add": "amended by adding"}.get(action, action),
                    tail,
                )
            )
            # a "mention" row (the parser could not tell the change) takes the one action the readers give
            acts_ok = {a for a, _, _ in ch} == {action} or (action == "mention" and len({a for a, _, _ in ch}) == 1)
            if acts_ok and ratio >= 0.6 and ok_nums and fits:
                verdict = (n, f"{r1} and {r2} agree, matching our OCR", ch, not more)
        if verdict and n not in args.skip:
            settle.append(verdict)
            continue
        hint = "; ".join(f"{r}: {s[:180]}" for r, s in sents.items() if s)
        if hint:
            hints[n] = hint.replace("|", "/")
    for n, why, ch, whole in settle:
        print(n, why, [s for _, s, _ in ch], "whole list" if whole else "")
    print(f"{len(settle)} rows to settle, {len(hints)} hints")
    if args.write and settle:
        moves = []
        for n, why, ch, whole in settle:
            corr = "; ".join(f"{a} {s}" + (f" > {new}" if new else "") for a, s, new in ch)
            moves.append(f"{n}=read by machines ({why})::{corr}")  # "only:" is for a human reviewer's own readings
        subprocess.run([sys.executable, "scripts/review/review_move.py", *moves], check=True)
    if args.write:
        out = []
        for line in QUEUE.read_text().splitlines():
            m = _ROW.match(line)
            if m and int(m.group(1)) in hints:
                cells = line.strip()[1:-1].split("|")
                flag = "(may be another act's section" if "may be another act" in cells[7] else ""
                keep = re.sub(
                    r"(?:\(may be another act's section[^)]*\)\s*)?(?:both readers|GLM|DeepSeek|text layer|glm-ocr|deepseek-ocr-2):.*$",
                    "",
                    cells[7],
                ).strip(" ;")
                cells[7] = " " + "; ".join(x for x in (keep, (flag + ") " if flag else "") + hints[int(m.group(1))]) if x) + " "
                line = "|" + "|".join(cells) + "|"
            out.append(line)
        QUEUE.write_text("\n".join(out) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
