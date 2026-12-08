"""azleg.gov's chaptered versions as a second reading of scanned acts: corrections only, never a replacement.

For sessions before Legislative Council's Table of Sections Affected (2005), the Wayback Machine holds many acts'
chaptered pages (``scripts/spiders/chaptered_laws.py``, both of azleg.gov's domains). ``azlex_tools.session_laws.legtext --witness``
writes them beside the scanned volumes as ``chaptered-azleg-witness/sections/chapter-N/``, a tree the index never
reads as acts. After the Council step, each high-confidence A.R.S. change the act parser reads from such a page is
set against the scanned act of the same session and chapter:

- the index has it: a low-confidence reading becomes high, a mention takes the page's action;
- the index reads another number for the same act section and action, one edit from the page's, that the page does
  not itself list: the page's number (the OCR misread a digit: 28-6303 for 28-6503, Laws 1999, ch. 24);
- neither: the change is added, but only with a second witness that shows the action as well as the number: the
  act's printed title lists it under the same verb ("REPEALING SECTION ..."), the title adds the chapter or article
  the page puts it in, or the scanned act section opens it ("47-9304, Law governing ...", a heading the OCR printed
  with a comma). A section the page merely names ("Notwithstanding section 36-1947, ...") is not added, nor a
  conditional repeal.

The printed volume stays the act's source; a changed or added row's basis names the page and its capture. Nothing is
deleted but a title-only mention whose number a corrected row now holds, and a row Council's table set is not touched. Sessions with Council's table are skipped: from 2009 on the
pages add only differences of interpretation (2026-10-27 measurement).
"""

from __future__ import annotations

import re
import sqlite3
import zlib
from pathlib import Path
from typing import cast

from azlex_tools import frontmatter
from azlex_tools.session_laws import acts
from azlex_tools.session_laws.legtext import WITNESS_DIR

COUNCIL_FILE = "sections-affected.md"  # azlex_tools.session_laws.tosa.OUT_NAME
_NUM = r"\d{1,2}[A-Z]?-\d{3,5}(?:\.\d{1,2})?"
_VERB = {"amend": "AMEND", "repeal": "REPEAL", "add": "ADD"}
_PASSIVE = {"amend": "amended", "repeal": "repealed", "add": "added"}
_CONDITIONAL = re.compile(r"\bis\s+repealed\s+(?:only\s+)?(?:if|unless|on\s+the\s+date\s+that)\b", re.I)


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s)


def _near(a: str, b: str) -> bool:
    return acts._edit_le1(_digits(a), _digits(b))


def witnessed(action: str, section: str, scope_title: str | None, title: str, unit_text: str, held: bool = False) -> str | None:
    """What besides the chaptered page shows this change, or None. ``held``: a compilation holds the section, or the
    scanned act section adds others on both sides of it; the title's "BY ADDING CHAPTER" names no section, so it
    witnesses an added section only with this."""
    up = title.upper()
    for m in re.finditer(r"\b(AMEND|REPEAL|ADD)ING\b([^;]*)", up):
        if m.group(1) == _VERB[action] and any(_near(x, section) for x in re.findall(_NUM, m.group(2))):
            return "the act's title"
    if (
        action == "add"
        and held
        and scope_title
        and re.search(rf"\bTITLE {re.escape(str(scope_title))}\b[^;]*\bBY ADDING (?:CHAPTER|ARTICLE)", up)
    ):
        return "the act's title, which adds its chapter or article"
    if action in ("amend", "add"):
        for line in unit_text.splitlines():
            m = re.match(rf"\s*({_NUM})\s*[.,]\s+\S", line)
            if m and _near(m.group(1), section):
                return "the scanned section's heading"
    opening = re.sub(r"\s+", " ", " ".join(unit_text.split("\n\n")[:2]))[:400]
    if re.search(rf"\bis\s+(?:hereby\s+)?{_PASSIVE[action]}\b", opening, re.I) and any(
        _near(x, section) for x in re.findall(_NUM, opening)
    ):
        return "the scanned section's opening sentence"
    return None


def headed(section: str, scope_title: str | None, title: str, page_unit: str) -> str | None:
    """An added section the page prints as a heading of its own ("10-31003. Amendment by board of directors and
    members", Laws 1997, ch. 205), in an act whose title adds the chapter or article of that title: the page's heading
    and the title together witness it, where a scan that runs the chapter's sections together names none of them."""
    t = scope_title or section.partition("-")[0]
    if not re.search(rf"\bTITLE {re.escape(str(t))}\b[^;]*\bBY ADDING (?:CHAPTER|ARTICLE)", title.upper()):
        return None
    if re.search(rf"(?m)^\s*{re.escape(section)}\.\s+[A-Z]", page_unit):
        return "the act's title, which adds its chapter or article, with the chaptered page's heading for the section"
    return None


def _key(section: str) -> tuple:
    t, _, rest = section.partition("-")
    whole, _, dec = rest.partition(".")
    return (t, int(_digits(whole) or 0), int(_digits(dec) or 0))


def _held(con: sqlite3.Connection, act_id: int, c, council_basis: str) -> bool:
    """A compilation holds the section, or the scan's own reading of the act section adds sections of the same title
    on both sides of it (Laws 1997, ch. 205: 10-3101 and 10-3180 read, 10-3140 lost)."""
    if con.execute(
        "SELECT 1 FROM section_versions WHERE section = ? LIMIT 1", (c.section,)
    ).fetchone():  # sections is built later
        return True
    k = _key(c.section)
    keys = [
        _key(r[0])
        for r in con.execute(
            "SELECT section FROM act_sections WHERE act_id = ? AND act_section = ? AND action = 'add' AND section LIKE ?"
            " AND COALESCE(basis, '') NOT LIKE '%chaptered version%'",
            (act_id, c.act_section, f"{k[0]}-%"),
        )
    ]
    return any(x < k for x in keys) and any(x > k for x in keys)


def _capture(chapter_md: Path) -> str:
    f = frontmatter.read(chapter_md)[0]
    when = str(f.get("captured") or "")
    at = f"Wayback capture {when[:4]}-{when[4:6]}-{when[6:8]}" if len(when) >= 8 else "azleg.gov"
    return f"read from azleg.gov's chaptered version ({f.get('original_url') or f.get('source_url')}, {at})"


def reconcile(con: sqlite3.Connection, root: Path, log, council_basis: str) -> dict:
    stats = {"acts": 0, "no_act": 0, "matched": 0, "promoted": 0, "corrected": 0, "added": 0, "unwitnessed": 0}
    for wdir in sorted(root.glob(f"*/*/{WITNESS_DIR}")):
        sdir = wdir.parent
        if (sdir / COUNCIL_FILE).exists() or any(sdir.glob("session-laws-chaptered-*")):
            continue  # Council's table reads these acts, or the chaptered pages are the act text itself
        slug = sdir.name
        for adir in sorted((wdir / "sections").glob("chapter-*")):
            chapter = adir.name.split("-", 1)[1]
            row = con.execute(
                "SELECT id, title_text FROM acts WHERE session_slug = ? AND chapter = ? AND kind = 'act' AND node_id IS NOT NULL",
                (slug, chapter),
            ).fetchone()
            if not row:
                stats["no_act"] += 1
                continue
            act_id, title = row[0], row[1] or ""
            stats["acts"] += 1
            basis = _capture(adir / "chapter.md")
            page = [
                c
                for c in acts.parse_act_dir(adir).changes
                if c.confidence == "high" and c.section and c.target_kind == "ars" and c.action in _VERB
            ]
            listed = {c.section for c in page}
            for c in page:
                assert c.section is not None  # `page` keeps only changes with a section
                have = con.execute(
                    "SELECT id, action, confidence, basis, act_section FROM act_sections WHERE act_id = ? AND section = ?"
                    " ORDER BY action = 'mention'",
                    (act_id, c.section),
                ).fetchall()
                same = [h for h in have if h[1] == c.action]
                if same:
                    sid, _, conf, b, _ = same[0]
                    if conf != "high" and council_basis not in (b or ""):
                        con.execute(
                            "UPDATE act_sections SET confidence = 'high', basis = ? WHERE id = ?",
                            (f"{b + '; ' if b else ''}{basis}", sid),
                        )
                        stats["promoted"] += 1
                    else:
                        stats["matched"] += 1
                    continue
                near = [
                    r
                    for r in con.execute(
                        "SELECT id, section, basis FROM act_sections WHERE act_id = ? AND act_section = ? AND action = ?"
                        " AND section IS NOT NULL",
                        (act_id, c.act_section, c.action),
                    ).fetchall()
                    if r[1] not in listed and council_basis not in (r[2] or "") and _near(r[1], c.section)
                ]
                mention = have[0] if have and have[0][1] == "mention" and council_basis not in (have[0][3] or "") else None
                if len(near) == 1 and not any(h[4] == c.act_section and h[1] != "mention" for h in have):
                    sid, old, b = near[0]
                    con.execute(
                        "UPDATE act_sections SET section = ?, confidence = 'high', basis = ? WHERE id = ?",
                        (c.section, f"{b + '; ' if b else ''}read as {old}; {c.section} as {basis}", sid),
                    )
                    if mention:  # the title's mention of the number the OCR misread now has its change
                        con.execute("DELETE FROM act_sections WHERE id = ?", (mention[0],))
                    stats["corrected"] += 1
                    continue
                if mention:
                    sid, _, _, b, _ = mention
                    con.execute(
                        "UPDATE act_sections SET action = ?, confidence = 'high', basis = ? WHERE id = ?",
                        (c.action, f"{b + '; ' if b else ''}{basis}", sid),
                    )
                    stats["promoted"] += 1
                    continue
                if any(h[4] == c.act_section for h in have):  # another action in the same act section: left as read
                    stats["matched"] += 1
                    continue
                unit = con.execute(
                    "SELECT body_z FROM act_units WHERE act_id = ? AND number = ?", (act_id, c.act_section)
                ).fetchone()
                text = zlib.decompress(unit[0]).decode("utf-8") if unit and unit[0] else ""
                page_unit = (
                    (adir / f"section-{c.act_section}.md").read_text(encoding="utf-8")
                    if (adir / f"section-{c.act_section}.md").exists()
                    else ""
                )
                why = (
                    None
                    if (c.action == "repeal" and _CONDITIONAL.search(page_unit))
                    else witnessed(c.action, c.section, c.scope_title, title, text, _held(con, act_id, c, council_basis))
                ) or (headed(c.section, c.scope_title, title, page_unit) if c.action == "add" and c.section else None)
                if not why:
                    stats["unwitnessed"] += 1
                    continue
                con.execute(
                    "INSERT INTO act_sections (act_id, act_section, action, section, new_number, basis, target_kind, confidence,"
                    " scope_title, scope_chapter, scope_article) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        act_id,
                        c.act_section,
                        c.action,
                        c.section,
                        c.new_number,
                        f"{basis}; also in {why}",
                        "ars",
                        "high",
                        c.scope_title,
                        c.scope_chapter,
                        c.scope_article,
                    ),
                )
                stats["added"] += 1
    log(f"chaptered witness: {stats}")
    return stats


_PAGE_BILL = re.compile(r"^([HS])\.\s*B\.\s*(\d{4})$", re.M)
_APPROVED = re.compile(r"Approved by the Governor, ([A-Z][a-z]+) (\d{1,2}), (\d{4})")
_MONTHS = cast("list[str]", "January February March April May June July August September October November December".split())


def fill_headings(con: sqlite3.Connection, root: Path, log) -> dict:
    """What a scanned act's heading or closing lost (its first page missing, the approval line unread), from the
    chaptered page of the same session and chapter: fill only, and counted against what the scans read.

    - the bill, where the session's chapter-bill table prints no other for the chapter (2016 ch. 161, SB 1373);
    - the governor's approval date, where the act was signed and the page's year is the session's: the pages misprint
      a year now and then (1999 for Laws 1998, ch. 18) and a day once (May 29 for May 21, Laws 2002, ch. 269);
    - the title, where the page and the scan are one act: the bills agree, or a section the page's title names is in
      the scanned act's text or under its chapter in Council's table.

    Unlike ``reconcile`` this reads every session's pages, Council's table or not."""
    stats = {
        "acts": 0,
        "bill_agree": 0,
        "bill_differ": 0,
        "signed_agree": 0,
        "signed_differ": 0,
        "bill": 0,
        "signed": 0,
        "title": 0,
    }
    for wdir in sorted(root.glob(f"*/*/{WITNESS_DIR}")):
        sdir = wdir.parent
        printed = {}
        if (sdir / "chapter-bill-table.md").exists():
            from azlex_tools.session_laws import bill_tables

            printed = {str(c): v[2] for c, v in bill_tables.load_session(sdir / "chapter-bill-table.md").items() if v[2]}
        council: dict[str, set[str]] = {}
        if (sdir / COUNCIL_FILE).exists():
            from azlex_tools.session_laws import tosa

            for r in tosa.load_session(sdir / COUNCIL_FILE):
                council.setdefault(r["chapter"] or "", set()).add(r["section"] or "")
        for adir in sorted((wdir / "sections").glob("chapter-*")):
            chapter = adir.name.split("-", 1)[1]
            row = con.execute(
                "SELECT id, year, bill, signed_date, without_signature, title_text FROM acts"
                " WHERE session_slug = ? AND chapter = ? AND kind = 'act' AND node_id IS NOT NULL",
                (sdir.name, chapter),
            ).fetchone()
            if not row:
                continue
            act_id, year, bill, signed, without, title = row
            stats["acts"] += 1
            basis = _capture(adir / "chapter.md")
            head = frontmatter.read(adir / "chapter.md")[1]
            m = _PAGE_BILL.search(head)
            page_bill = f"{m.group(1)}B{m.group(2)}" if m else None
            closing = next(
                (a for f in sorted(adir.glob("section-*.md")) for a in _APPROVED.finditer(f.read_text(encoding="utf-8"))), None
            )
            page_signed = (
                f"{closing.group(3)}-{_MONTHS.index(closing.group(1)) + 1:02d}-{int(closing.group(2)):02d}"
                if closing and closing.group(1) in _MONTHS
                else None
            )
            if page_bill and bill:
                stats["bill_agree" if bill == page_bill else "bill_differ"] += 1
            if page_signed and signed:
                stats["signed_agree" if signed == page_signed else "signed_differ"] += 1
            t = re.search(r"^AN ACT (\S.*)$", head, re.M)
            page_title = t.group(1).strip() if t else ""
            if page_title and len(title or "") < 15:
                scanned = " ".join(
                    zlib.decompress(z).decode("utf-8")
                    for (z,) in con.execute("SELECT body_z FROM act_units WHERE act_id = ? AND body_z IS NOT NULL", (act_id,))
                )
                named = re.findall(_NUM, page_title)
                if (bill and bill == page_bill) or any(n in scanned or n in council.get(chapter, ()) for n in named):
                    con.execute("UPDATE acts SET title_text = ?, title_source = ? WHERE id = ?", (page_title, basis, act_id))
                    stats["title"] += 1
            if page_bill and not bill and printed.get(chapter, page_bill) == page_bill:
                con.execute("UPDATE acts SET bill = ?, bill_source = ? WHERE id = ?", (page_bill, basis, act_id))
                stats["bill"] += 1
            if page_signed and not signed and not without and page_signed[:4] == str(year):
                con.execute("UPDATE acts SET signed_date = ?, signed_source = ? WHERE id = ?", (page_signed, basis, act_id))
                stats["signed"] += 1
    log(f"chaptered headings: {stats}")
    return stats
