"""Low-confidence changes a human reviewer checked against the page (``data/review/reviewed.md``, in git), applied to the
index after the parser and Council's checks: the row as read gives way to the change the page prints, at high
confidence, its basis saying what settled it.

Each reviewed row names the act (year, chapter), its section, the action and the number as read; its ``corrected``
column gives the changes the page prints, separated by ``;``:

- ``repeal 41-1279.22``; ``renumber 32-741.04 > 32-730.06``; ``repeal RS1913 Civil 3003``;
- ``add_chapter title 45 chapter 6``; ``renumber 43-1086 in title 43 chapter 10 article 5`` (a transfer); ``add_article title 12 chapter 13 article 10``;
- ``amend Laws 1993 special-2 ch 6 § 35``; ``repeal Laws 1923 regular ch 51`` (a whole chapter);
- ``see #346``: another row's corrections cover this one;
- ``only: ...``: the changes are the act section's whole list for their actions; any other reading is dropped;
- ``repeal 36-433 from 1986-04-14``: a change the page dates itself (is repealed from and after April 14, 1986), in
  force the next day (1986-04-15), as Council lists such a date;
- ``repeal AC1939 70-224 on and after 1945-07-01``: one the page dates "on and after July 1, 1945", in force that day;
- ``repeal 38-781.43 on 1992-12-31``: one the page dates "repealed on December 31, 1992", gone that day;
- ``expire 43-1031 on 1985-01-01``: the act sets the section (as it amends it) to expire on that day;
- ``range 13-241 through 13-253``: beside the listed repeals, the range the page prints them as; the index adds the
  decimal sections it knows inside it (``index.range_repeals``);
- ``vetoed: amend 37-521``: what an item-vetoed act section printed; no change, kept in ``item_vetoes``;
- ``none``: not a change (the parser read one from text that makes none; or the Governor item-vetoed the act
  section, the settlement then starting ``item vetoed``).

A row whose action is ``missing`` stands for an act section the parser read nothing from (the OCR ran it into a
neighbour); its corrections are added even though no reading of it is found.

A correction the index already holds (Council's table added it, the parser read it) is raised to high confidence and
given the act section; otherwise it is added. The rows read wrong are deleted.

    uv run python -m azlex_tools.session_laws.reviewed dist/azlex.sqlite --dry-run
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import sqlite3
from pathlib import Path

PATH = Path("data/review/reviewed.md")
BASIS = "reviewed against the page"


def _absorbed(con: sqlite3.Connection, aid: int, held: str | None, row: dict) -> bool:
    """A change the index holds under act section ``held`` belongs to the review row's act section when our OCR ran
    that section into ``held``'s unit: the unit's text holds the row's own "Sec. N." heading, or the act has no unit N
    and ``held`` is the one before it."""
    import zlib

    n = row["act_section"]
    if not n or not held or held == n:
        return False
    # the act has no unit of the row's number and the change sits in the unit just before it (heading misread)
    if (
        n.isdigit()
        and held == str(int(n) - 1)
        and not con.execute("SELECT 1 FROM act_units WHERE act_id = ? AND number = ?", (aid, n)).fetchone()
    ):
        return True
    b = con.execute("SELECT body_z FROM act_units WHERE act_id = ? AND number = ?", (aid, held)).fetchone()
    if not b or b[0] is None:
        return False
    text = zlib.decompress(b[0]).decode(errors="replace")
    # the heading's "Sec." lost too, its catchline kept (". 12. Repeals Title 13, chapter 2, articles 15 ... are
    # repealed", 1977 ch. 142's sec. 9 unit, row 602)
    return bool(
        re.search(rf"\bSec\.?\s*{re.escape(n)}\s*\.", text)
        or re.search(rf"[.:]\s+{re.escape(n)}\.\s+(?:Repeals?|Transfer\s+and\s+renumber)\b", text)
    )


TITLE_ONLY = "cited in the act's title only"  # the parser's basis for a number read from the act's title alone


def basis_of(settled_by: str, n: int) -> str:
    """The change's basis, naming who settled it first: only a human reviewer's own reading says "reviewed against the page"."""
    s = settled_by.lower()
    if s.startswith("item vetoed"):  # the Governor struck the act section: its changes never became law
        why = re.sub(
            r"^item vetoed\s*(?:\((.*)\)|(.*))$", lambda m: m.group(1) or m.group(2), settled_by.strip(), flags=re.S | re.I
        )
        return (
            f"item vetoed by the Governor ({why.strip()}); review row {n}"
            if why.strip()
            else f"item vetoed by the Governor; review row {n}"
        )
    if (
        s.startswith(("your reading", "you"))
        and not any(k in s for k in ("machines", "vision"))
        or s.startswith("covered by")
        and "machines" not in s
        and "text layer" not in s
    ):
        # "your reading of the page" is the queue's own word for it; the served basis names the reviewer instead
        shown = re.sub(r"\byour\b", "the reviewer's", re.sub(r"\byou\b", "the reviewer", settled_by, flags=re.I), flags=re.I)
        head = f"{BASIS} by a human reviewer" + (f" ({shown})" if s != "your reading of the page" else "")
    elif "council" in s and not any(k in s for k in ("machines", "vision", "text layer")):
        head = "settled by Legislative Council's Table of Sections Affected"
    elif any(k in s for k in ("machines", "vision", "text layer")):
        # a cell that says "read by machines (...)" itself gives what is in its parentheses, not the words twice
        said = re.fullmatch(r"read by machines\s*\((.*)\)", settled_by.strip(), flags=re.S | re.I)
        head = f"read by machines, not checked by a person ({said.group(1) if said else settled_by})"
    else:
        raise ValueError(f"review row {n}: cannot tell who settled it from {settled_by!r}")
    return f"{head}; review row {n}"


_READERS = ("text layer", "glm-ocr", "deepseek-ocr-2")


def _readers(settled_by: str) -> int:
    """How many independent machine readers a settlement names as agreeing ("text layer and glm-ocr agree")."""
    s = settled_by.lower()
    return sum(r in s for r in _READERS) if "machines" in s else 0


_ROW = re.compile(r"^\| (\d+) \|")
_LAWS = re.compile(r"^Laws (\d{4}) (regular|special-\d+) ch (\d+)(?: § (\w+))?$")


def load(path: Path = PATH) -> list[dict]:
    """The reviewed rows: {n, year, chapter, act_section, action, as_read, settled_by, changes: [dict] | see: int}."""
    if not path.exists():
        return []
    return load_lines(path.read_text().splitlines())


def load_lines(lines: list[str]) -> list[dict]:
    """``load`` of the table rows among ``lines``."""
    out = []
    for line in lines:
        if not _ROW.match(line):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        n, year, chapter, sec, action, as_read = cells[:6]
        settled_by, corrected = cells[-2], cells[-1]
        session = None
        if m := re.fullmatch(r"(\S+)\s*\((?:(\d+)\w\w S\.S\.|regular)\)", chapter):  # "3 (3rd S.S.)", "3 (regular)"
            chapter, session = m.group(1), (f"{m.group(2)}" if m.group(2) else "regular")
        high = "high-confidence reading" in cells[6]
        basis = basis_of(settled_by, int(n)) if high else ""
        row = {"n": int(n), "year": int(year), "chapter": chapter, "session": session,
               # a high-confidence misreading, queued as such: replaced on a human reviewer's reading, or on a machine
               # settlement naming two or more agreeing readers (decided 2026-11-12: rows out of their act's order,
               # then every row the readers agree against); one reader alone never replaces it
               "replace_high": high
               and (basis.startswith(BASIS) or _readers(settled_by) >= 2 or settled_by.lower().startswith("item vetoed")),
               "act_section": sec or None, "action": action, "as_read": as_read or None,
               "settled_by": settled_by,
               # what the row quotes of the page (hint, page says): the version a repeal names is read from it
               "text": " ".join(cells[6:-2]).replace("\\n", " "),
               # the volume the row's page is in: it tells two sessions' acts of one chapter apart
               "node": (m.group(1) if (m := re.search(r"nodes/view/(\d+)", line)) else None),
               "page": (int(m.group(1)) if (m := re.search(r"\[p\. (\d+)\]", line)) else None)}  # fmt: skip
        if corrected == "none":
            row["changes"] = []
        elif corrected.startswith("vetoed:"):  # what the item-vetoed act section would have done: kept on record
            row["changes"] = []
            row["vetoed"] = [parse_change(c) for c in corrected[7:].split(";") if c.strip()]
        elif m := re.fullmatch(r"see #(\d+)", corrected):
            row["see"] = int(m.group(1))
        else:
            if corrected.startswith("only:"):  # the act section's whole list for these actions: drop any other reading
                row["only"] = True
                corrected = corrected[5:]
            parsed = [parse_change(c) for c in corrected.split(";") if c.strip()]
            row["changes"] = [c for c in parsed if c["action"] != "range"]
            row["ranges"] = [(c["lo"], c["hi"]) for c in parsed if c["action"] == "range"]
        out.append(row)
    return out


_VERSION_NAMED = (
    r"Sections?\s+{sec},\s+Arizona\s+Revised\s+Statutes,\s+(as\s+(?:amended|added)\s+by\s+"
    r"(?:Laws\s+\d{{4}}(?:,\s+(?:chapter|section)\s+\d+(?:\.\d+)?)+|section\s+\d+\s+of\s+this\s+act))"
)
# a row's own note naming the version where the quoted sentence is cut short (row 1482: "sec. 22 repeals the version as
# amended by Laws 1983, ch. 271")
_VERSION_IN_NOTE = re.compile(
    r"repeals the version (as (?:amended|added) by Laws \d{4}, )ch\. (\d+)(?:, sec\. (\d+))?(?=[);,]|$)"
)


_KEPT_VERSION = re.compile(r"(?:^|; )(as (?:amended|added) by (?:Laws \d{4}[^;]*|section \d+ of this act))")


# review rows whose repeal lost the version its sentence names in the last release too: their basis is written as it
# was then, until the next release restores the version for every row (the history served from them would change)
_VERSION_AS_RELEASED = frozenset(
    {71, 99, 100, 113, 130, 131, 136, 179, 181, 217, 219, 741, 742, 764, 790, 928, 933, 1009, 1036, 1038, 1103, 1148, 1175,
     1185, 1209, 1210, 1211, 1213, 1233, 1255, 1307, 1321}
)  # fmt: skip


def _version_named(text: str, section: str) -> str | None:
    """The version of ``section`` a row's quoted sentence names ("Section 13-105, Arizona Revised Statutes, as amended
    by Laws 1981, chapter 264, section 1, is repealed"), in the parser's basis form, or None. None where the quote names
    the section in more than one item: one row then stands for several versions, and naming one would leave the others
    standing (row 1453: items 10 and 11 of Laws 1979, ch. 145, sec. 38 repeal 43-128.02 as amended by Laws 1978, ch. 158
    and as amended by ch. 211)."""
    sec = re.escape(section).replace("\\-", "[-–]")
    if len(re.findall(rf"Sections?\s+{sec},\s+Arizona\s+Revised\s+Statutes", text)) > 1:
        return None
    m = re.search(_VERSION_NAMED.format(sec=sec), text)
    if m:
        return " ".join(m.group(1).split())
    if n := _VERSION_IN_NOTE.search(text):
        return f"{n[1]}chapter {n[2]}" + (f", section {n[3]}" if n[3] else "")
    return None


_VERSION_ACT = re.compile(r"as (?:amended|added) by Laws (\d{4}), chapter (\d+)")


def _version_held(con: sqlite3.Connection, version: str, section: str) -> bool:
    """Whether the index holds the change that made ``version`` of ``section``: an add, amendment or renumbering of the
    section by the act it names ("as added by Laws 1978, chapter 198, section 39"). A version the index cannot place is
    not stamped: the repeal would end nothing the history holds, and the section would be served with no end (row 1471,
    43-123.47). A version "of this act" is the repealing act's own, and is kept."""
    m = _VERSION_ACT.match(version)
    if not m:
        return True
    return (
        con.execute(
            "SELECT 1 FROM act_sections s JOIN acts a ON a.id = s.act_id WHERE a.year = ? AND a.chapter = ?"
            " AND s.section = ? AND s.action IN ('add', 'amend', 'renumber') LIMIT 1",
            (int(m[1]), m[2], section),
        ).fetchone()
        is not None
    )


def parse_change(text: str) -> dict:
    """``repeal 41-1279.22`` -> {action, kind, section, ...}; raises ValueError on anything else. A change the page
    dates ("is repealed from and after April 14, 1986") ends ``from 1986-04-14``, the day printed; its effective date
    (``eff_date``) is the next, the first day in force, and ``clause`` says it as the page does. One the page dates
    "on and after July 1, 1945" ends ``on and after 1945-07-01``, and one it dates "on December 31, 1992" ends ``on
    1992-12-31``: that day is its effective date."""
    if m := re.search(r"\s+from (\d{4}-\d{2}-\d{2})\s*$", text):
        day = dt.date.fromisoformat(m.group(1)) + dt.timedelta(days=1)
        return {**_parse_change(text[: m.start()]), "eff_date": day.isoformat(), "printed": m.group(1),
                "clause": f"from and after {m.group(1)}"}  # fmt: skip
    if m := re.search(r"\s+on and after (\d{4}-\d{2}-\d{2})\s*$", text):
        day = dt.date.fromisoformat(m.group(1))
        return {**_parse_change(text[: m.start()]), "eff_date": day.isoformat(), "clause": f"on and after {m.group(1)}"}
    if (m := re.search(r"\s+on (\d{4}-\d{2}-\d{2})\s*$", text)) and not text.lstrip().startswith("expire "):
        # "are repealed on December 31, 1992" (1991 ch. 175 sec. 6): gone that day, its effective date
        day = dt.date.fromisoformat(m.group(1))
        return {**_parse_change(text[: m.start()]), "eff_date": day.isoformat(), "clause": f"on {m.group(1)}"}
    return _parse_change(text)


def _parse_change(text: str) -> dict:
    action, _, rest = text.strip().partition(" ")
    rest = rest.strip()
    if action == "range":
        if m := re.fullmatch(r"(\d+[A-Z]?-\d+) through (\d+[A-Z]?-\d+)", rest):
            return {"action": "range", "kind": "ars", "lo": m.group(1), "hi": m.group(2)}
        raise ValueError(f"cannot read the correction {text!r}")
    if m := _LAWS.match(rest):
        return {"action": action, "kind": "session_law", "target_year": int(m.group(1)), "target_session": m.group(2),
                "target_chapter": m.group(3), "target_section": m.group(4)}  # fmt: skip
    if m := re.fullmatch(r"title (\d+[A-Z]?)(?: chapter (\d+(?:\.\d+)?))?(?: article (\d+(?:\.\d+)?))?", rest):
        return {"action": action, "kind": "ars", "section": None, "scope_title": m.group(1), "scope_chapter": m.group(2),
                "scope_article": m.group(3)}  # fmt: skip
    if m := re.fullmatch(r"(\d+[A-Z]?-\d+(?:\.\d+)?) on (\d{4}-\d{2}-\d{2})", rest) if action == "expire" else None:
        # "expire 43-1031 on 1985-01-01": the act's own expiration of the section (as it amended it), not a repeal
        return {"action": "expire", "kind": "ars", "section": m.group(1), "new_number": None, "eff_date": m.group(2)}
    scope = {}
    if m := re.search(r"\s+in title (\d+[A-Z]?)(?: chapter (\d+(?:\.\d+)?))?(?: article (\d+(?:\.\d+)?))?$", rest):
        # "renumber 43-1086 in title 43 chapter 10 article 5": transferred for placement there
        scope = {"scope_title": m.group(1), "scope_chapter": m.group(2), "scope_article": m.group(3)}
        rest = rest[: m.start()]
    new = None
    if " > " in rest:
        rest, new = (s.strip() for s in rest.split(" > ", 1))
    if m := re.fullmatch(r"RS1913 (Civil|Penal) \d+[a-z]?", rest):
        return {"action": action, "kind": "rs1913", "section": rest, "new_number": new}
    if re.fullmatch(r"AC1939 \d+-\d+[a-z]?", rest):
        return {"action": action, "kind": "code1939", "section": rest, "new_number": new}
    if re.fullmatch(r"RC1928 \d+[a-z]?", rest):
        return {"action": action, "kind": "rc1928", "section": rest, "new_number": new}
    if re.fullmatch(r"\d+[A-Z]?-\d+(?:[A-Z]\d+)?(?:\.\d+)?", rest):  # "47-4A503": UCC article 4A
        return {"action": action, "kind": "ars", "section": rest, "new_number": new, **scope}
    raise ValueError(f"cannot read the correction {text!r}")


def _act(con: sqlite3.Connection, row: dict, changes: list[dict]) -> int | None:
    """The act a reviewed row is in: the year's act of that chapter holding the row as read."""
    # a resolution too ("1984 HCR-2001", row 134: such rows dropped)
    ids = [
        a for (a,) in con.execute(
            "SELECT id FROM acts WHERE kind IN ('act', 'measure', 'resolution') AND year = ? AND chapter = ?",
            (row["year"], row["chapter"]),
        )
    ]  # fmt: skip
    if row.get("session"):  # the session the queue names, even where one act of the chapter is held (the other unsplit)
        want = r"-regular-session" if row["session"] == "regular" else rf"-{row['session']}(?:st|nd|rd|th)-special-session"
        named = [a for a in ids if re.search(want, _slug(con, a))]
        if len(named) == 1:
            return named[0]
        if not named:
            return None
        ids = named  # two acts of that session's chapter: the volume and the page choose among them only
    if len(ids) > 1 and row.get("node"):  # the volume the row's page is in (row 781: 1984 ch. 6, regular or special)
        inside = {s for (s,) in con.execute("SELECT session_slug FROM volumes WHERE node_id = ?", (row["node"],))}
        mine = [a for a in ids if _slug(con, a) in inside]
        if len(mine) == 1:
            return mine[0]
        ids = mine or ids
        if len(ids) > 1 and row.get("page"):  # one volume binding them all (1987's four sessions): the act on the page
            on = [a for a in ids if con.execute(
                "SELECT 1 FROM acts WHERE id = ? AND page_first <= ? AND ? <= COALESCE(page_last, page_first)",
                (a, row["page"], row["page"])).fetchone()]  # fmt: skip
            if len(on) == 1:
                return on[0]
    if len(ids) <= 1:
        return ids[0] if ids else None
    held = [a for a in ids if _as_read(con, a, row, changes)]
    return held[0] if len(held) == 1 else None


def _slug(con: sqlite3.Connection, aid: int) -> str:
    return con.execute("SELECT session_slug FROM acts WHERE id = ?", (aid,)).fetchone()[0]


def _as_read(con: sqlite3.Connection, aid: int, row: dict, changes: list[dict]) -> list[dict]:
    """The low-confidence rows of the act section the reviewed row stands for."""
    # a high-confidence reading is replaced only on a human reviewer's own reading of the page (a list's misread number)
    conf = "" if row.get("replace_high") else " AND confidence = 'low'"
    q = "SELECT * FROM act_sections WHERE act_id = ? AND NULLIF(act_section, '') IS ? AND action = ?" + conf
    rows = con.execute(q, (aid, row["act_section"], row["action"])).fetchall()
    cols = [d[0] for d in con.execute("SELECT * FROM act_sections LIMIT 0").description]
    rows = [dict(zip(cols, r)) for r in rows]
    if row["as_read"]:
        found = [r for r in rows if r["section"] == row["as_read"]]
        if found or row["action"] != "mention":
            return found
        # a mention queued from the finished index was still the parser's change when the review rows are applied: a
        # number no A.R.S. section has becomes a mention in a later step of the build (rows 1580 and 1589, "86-540"
        # and "68-1203" read as repeals). The row stands for that low-confidence reading, whatever its action then
        # and at whatever confidence, where no A.R.S. section can have the number: that later step takes those at any
        from azlex_tools.index import _impossible_number

        conf = "" if _impossible_number(row["as_read"]) else " AND confidence = 'low'"
        q = "SELECT * FROM act_sections WHERE act_id = ? AND NULLIF(act_section, '') IS ? AND section = ?" + conf
        return [dict(zip(cols, r)) for r in con.execute(q, (aid, row["act_section"], row["as_read"]))]
    if row["action"] == "mention":  # the act section's unreadable mentions, whatever number they hold
        # a session law's mention with no target read is an unread citation too ("Laws 1992, chapter 208. section 20.",
        # row 1486); one naming its target stays
        mentions = [r for r in rows if r["target_kind"] != "session_law" or r["target_year"] is None]
        if mentions:
            return mentions
        # the parser now reads the sentence's list of articles or chapters (one scope row each) where it read a mention:
        # the review settled that sentence, and its reading replaces the list's rows (rows 483 and 557: the section
        # renumberings and the chapter the reviewer read; rows 382, 383 and others: none, the section renumberings carry
        # the transfer)
        import zlib

        from azlex_tools.session_laws.acts import Unit, list_scopes

        body = con.execute(
            "SELECT body_z FROM act_units WHERE act_id = ? AND number = ? ORDER BY id LIMIT 1", (aid, row["act_section"])
        ).fetchone()
        if not body or not body[0]:
            return []
        scopes = list_scopes(Unit(number=row["act_section"], text=zlib.decompress(body[0]).decode(errors="replace")))
        listed = con.execute(
            "SELECT * FROM act_sections WHERE act_id = ? AND NULLIF(act_section, '') IS ? AND section IS NULL"
            " AND target_kind = 'ars' AND confidence = 'high'",
            (aid, row["act_section"]),
        ).fetchall()
        found = [
            r
            for r in (dict(zip(cols, x)) for x in listed)
            if (r["action"], r["scope_title"], r["scope_chapter"], r["scope_article"]) in scopes
        ]
        # what the sentence's mention held: the scope its list rows share (the chapter of "articles 10 and 11"), not the
        # first row's article, for the review's changes that take it
        keys = ("scope_title", "scope_chapter", "scope_article")
        for i, key in enumerate(keys):
            if len({r[key] for r in found}) > 1:
                for r in found:
                    r.update(dict.fromkeys(keys[i:]))
                break
        return found
    laws = [c for c in changes if c["kind"] == "session_law"]
    if laws:  # a session law read with the year wrong: the same chapter and section
        same = [r for r in rows if r["target_kind"] == "session_law" and any(
            str(r["target_chapter"]) == c["target_chapter"] and str(r["target_section"] or "") == str(c["target_section"] or "")
            for c in laws)]  # fmt: skip
        if same:
            # the same sentence's other low-confidence readings of that chapter ("sections 13 and 28" for 13 and 23,
            # 1990 ch. 363 sec. 13) go with it
            return same + [
                r
                for r in rows
                if r not in same
                and r["target_kind"] == "session_law"
                and r["confidence"] == "low"
                and any(str(r["target_chapter"]) == c["target_chapter"] for c in laws)
            ]
        # the chapter is right and the sections misread, a correct one already raised by another step ("sections 13
        # and 28" beside a high-confidence 13, 1990 ch. 363 sec. 13): the low-confidence readings of that chapter
        chapter = [
            r
            for r in rows
            if r["target_kind"] == "session_law"
            and r["confidence"] == "low"
            and any(str(r["target_chapter"]) == c["target_chapter"] for c in laws)
        ]
        if chapter:
            return chapter
        # another digit misread too: the act section's one session-law reading, for one correction
        one = [r for r in rows if r["target_kind"] == "session_law"]
        if len(one) == 1 and len(laws) == 1:
            return one
        # read as a repeal or amendment of nothing ("Laws 1978, chapter 8, Arizona Revised Statutes, is repealed")
        return [r for r in rows if r["section"] is None and r["target_kind"] != "session_law" and r["confidence"] == "low"]
    return [r for r in rows if r["section"] is None and r["target_kind"] != "session_law"]


def _named(number: str, text: str | None) -> bool:
    """``text`` names the A.R.S. number whole ("REPEALING SECTION 41-3006.16," names 41-3006.16, not 41-3006.1)."""
    return bool(text) and re.search(rf"(?<![\d.-]){re.escape(number)}(?!\.?\d)", text or "") is not None


def _confirmed(con: sqlite3.Connection, aid: int, number: str | None) -> bool:
    """The act's own title, or Legislative Council's Table of Sections Affected for the act, names ``number``."""
    if not number:
        return False
    title = con.execute("SELECT title_text FROM acts WHERE id = ?", (aid,)).fetchone()
    if title and _named(number, title[0]):
        return True
    if not _has_table(con, "council_sections"):
        return False
    return any(
        sec == number or _named(number, note)
        for sec, note in con.execute("SELECT section, note FROM council_sections WHERE act_id = ?", (aid,))
    )


def _machine_overruled(con: sqlite3.Connection, aid: int, row: dict, changes: list[dict]) -> bool:
    """A machine settlement that would replace a number the act's title or Council names with one neither names but
    another act on the same page names in its title: the readers read that neighbouring act (review row 1251: 2006
    ch. 67, "REPEALING SECTION 41-3006.16", Council 41-3006.16; ch. 66 on the same page 287 repeals 41-3006.26). The
    act's own reading stands; only a person's reading replaces it."""
    try:
        machine = basis_of(row["settled_by"], row["n"]).startswith("read by machines")
    except ValueError:  # a settlement the row's own load did not need to name (a "see #" row's)
        return False
    if not machine or not row.get("page") or not _confirmed(con, aid, row["as_read"]):
        return False
    numbers = [c["section"] for c in changes if c.get("kind") == "ars" and c.get("section")]
    if not numbers or any(_confirmed(con, aid, n) for n in numbers):
        return False
    # the readers' number is the title's of another act printed on the page: they read that act's sentence (a title
    # misread alone, the readers and the volume's text layer agreeing on one digit, is no such evidence)
    return any(
        _named(n, title)
        for (title,) in con.execute(
            "SELECT title_text FROM acts WHERE session_slug = (SELECT session_slug FROM acts WHERE id = ?) AND id <> ?"
            " AND page_first <= ? AND COALESCE(page_last, page_first) >= ?",
            (aid, aid, row["page"], row["page"]),
        )
        for n in numbers
    )


_DATING_UNITS = ("effective_date", "conditional", "retroactivity", "emergency")


def _clause_date(
    con: sqlite3.Connection,
    aid: int,
    act_section: str,
    action: str,
    section: str | None,
    new_number: str | None = None,
    row_id: int | None = None,
) -> dict | None:
    """The date the act's own clauses give a change a review adds where the parser read none in that act section: its
    effective-date, conditional and retroactivity units, as the index holds them, read by the parser's date code for
    that change together with the act's other rows ("B. The remainder of this act is effective from and after December
    31, 1990", 1990 ch. 374, for a section the parser could not read). Read alone, a change can take a subsection that
    names only another statute of its act section: 1991 ch. 229 sec. 17 C dates "Sections 13-4401 through 13-4435"
    from December 31, 1991 and D "Section 13-4436" from June 30, 1992; 13-4413 alone took D's date. ``row_id`` is the
    change's own row, left out of the others. None where no clause dates it: it takes the act's date."""
    import zlib

    from azlex_tools.session_laws import acts

    got = con.execute(
        "SELECT a.signed_date, s.general_effective_date FROM acts a LEFT JOIN sessions s ON s.slug = a.session_slug"
        " WHERE a.id = ?",
        (aid,),
    ).fetchone()
    if not got:
        return None
    day = lambda v: dt.date.fromisoformat(v) if v else None  # noqa: E731
    units = [
        acts.Unit(number=n, kind=k, heading=h, text=zlib.decompress(b).decode("utf-8", "replace"))
        for n, k, h, b in con.execute(
            "SELECT number, kind, heading, body_z FROM act_units WHERE act_id = ? AND body_z IS NOT NULL ORDER BY id", (aid,)
        )
        if k in _DATING_UNITS
    ]
    if not units:
        return None
    others = [
        acts.Change(u, a, section=x, new_number=n)
        for i, u, a, x, n in con.execute(
            "SELECT id, COALESCE(act_section, ''), action, section, new_number FROM act_sections"
            " WHERE act_id = ? AND target_kind = 'ars' AND action <> 'mention' ORDER BY id",
            (aid,),
        )
        if i != row_id
    ]
    c = acts.Change(act_section, action, section=section, new_number=new_number)
    acts.parse_effective(units, day(got[1]), day(got[0]), [*others, c])
    if not c.eff_kind:
        return None
    return {"eff_kind": c.eff_kind, "eff_date": c.eff_date.isoformat() if c.eff_date else None, "eff_clause": c.eff_clause,
            "eff_uncertain": int(c.eff_uncertain), "note": c.basis}  # fmt: skip


def _has_table(con: sqlite3.Connection, name: str) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone() is not None


def withdrawn_rows(rows: list[dict]) -> set[int]:
    """The rows a human reviewer's later reading withdraws: the earlier row's correction is the number the later row
    reads as wrong (row 724's 9-1252, read again as 9-1262 by row 1628), so the earlier row is not applied, the later
    one is judged against what the parser reads, and the earlier reading is no fact of the register."""
    withdrawn = set()
    for b in rows:
        if not b["as_read"] or "changes" not in b or not basis_of(b["settled_by"], b["n"]).startswith(BASIS):
            continue
        for a in rows:
            # (a row that read the same number and only confirmed it put nothing there: rows 637 and 729)
            if (
                a["n"] < b["n"]
                and a["as_read"] != b["as_read"]
                and all(a.get(k) == b.get(k) for k in ("year", "chapter", "session", "act_section", "action"))
            ):
                if any(c.get("section") == b["as_read"] for c in a.get("changes") or []):
                    withdrawn.add(a["n"])
    return withdrawn


def apply(con: sqlite3.Connection, log=print, path: Path = PATH) -> dict:
    from azlex_tools.index import _acts_by_session_chapter

    rows = load(path)
    by_n = {r["n"]: r for r in rows}
    acts_by = _acts_by_session_chapter(con)
    # not_found: the row's reading is gone (the parser reads it now, mostly), or a "missing" row's changes are not held
    # after it is applied; no_act: no act could be told, a real miss
    # not_found_unsettled: of those, the rows whose changes the index does not hold at high confidence after this
    stats = {"rows": len(rows), "deleted": 0, "raised": 0, "added": 0, "not_found": [], "not_found_unsettled": [], "no_act": [],
             "machine_overruled": []}  # fmt: skip
    withdrawn = withdrawn_rows(rows)
    stats["withdrawn"] = sorted(withdrawn)
    plan = []  # every row read wrong goes first, so that one row's correction cannot raise another's misreading
    for row in rows:
        if row["n"] in withdrawn:
            continue
        changes = row.get("changes") or by_n.get(row.get("see"), {}).get("changes") or []
        seen = by_n.get(row.get("see"), {})
        if seen and all(seen.get(k) == row.get(k) for k in ("year", "chapter", "act_section", "action", "as_read")):
            continue  # a later row settles this very reading again (row 105, a machine's, under the reviewer's row 1621)
        aid = _act(con, row, changes)
        if aid is None:
            stats["no_act"].append(row["n"])
        elif row["as_read"] and _machine_overruled(con, aid, row, changes):
            stats["machine_overruled"].append(row["n"])  # the reading stands: the act's title or Council names it
            continue
        old = _as_read(con, aid, row, changes) if aid is not None else []
        # a "missing" row has no reading to find: it is judged below by whether the index then holds its changes
        if not old and row["action"] != "missing" and not by_n.get(row.get("see"), {}).get("only"):
            stats["not_found"].append(row["n"])  # an "only:" list may have dropped it already
        if aid is not None:
            plan.append((row, aid, old[0] if old else None))
            if row["settled_by"].lower().startswith("item vetoed") and _has_table(con, "item_vetoes"):
                was = row.get("vetoed") or ([{"action": row["action"], "section": row["as_read"]}] if row["as_read"] else [])
                for c in was:
                    if con.execute(  # one record of a vetoed change, however many rows settle it
                        "SELECT 1 FROM item_vetoes WHERE act_id = ? AND act_section IS ? AND action = ? AND section IS ?",
                        (aid, row["act_section"], c["action"], c.get("section")),
                    ).fetchone():
                        continue
                    con.execute(
                        "INSERT INTO item_vetoes (act_id, act_section, action, section, basis) VALUES (?, ?, ?, ?, ?)",
                        (aid, row["act_section"], c["action"], c.get("section"), basis_of(row["settled_by"], row["n"])),
                    )
        for r in old:
            con.execute("DELETE FROM act_sections WHERE id = ?", (r["id"],))
            stats["deleted"] += 1
        if row.get("only") and aid is not None and basis_of(row["settled_by"], row["n"]).startswith(BASIS):
            for action in {c["action"] for c in changes}:
                listed = {c.get("section") for c in changes if c["action"] == action}
                for rid, sec in con.execute(
                    "SELECT id, section FROM act_sections WHERE act_id = ? AND NULLIF(act_section, '') IS ? AND action = ?"
                    " AND section IS NOT NULL", (aid, row["act_section"], action)
                ).fetchall():  # fmt: skip
                    if sec not in listed:
                        con.execute("DELETE FROM act_sections WHERE id = ?", (rid,))
                        stats["deleted"] += 1
    for row, aid, keep in plan:
        if "see" in row:
            continue
        changes = row["changes"]
        # the row as read is gone (the parser reads it now): raise a matching change, add none beside the parser's
        # (a row opened for a section the parser read nothing from, action "missing", adds what the page prints)
        only_raise = keep is None and row["action"] != "missing"
        read_as = bool(keep)  # a row as read the review replaces, whose date the parser worked out
        keep = keep or {}
        basis = basis_of(row["settled_by"], row["n"])
        # the note on where the row's date came from stays with the date the row keeps (the review checked the number,
        # not the date): "...; review row 726; effective date from sec. 449 B of this act (the remainder of the act)"
        date_notes = [n for n in (keep.get("basis") or "").split("; ") if n.startswith("effective date ")]
        kept_basis = "; ".join([basis, *date_notes])
        for c in changes:
            if row["action"] == "add_article" and c["action"] == "add_article" and c.get("section") is None:
                _follow_article(con, aid, row, keep, c)
            if c["kind"] == "session_law":
                where = ("target_kind = 'session_law' AND target_year = ? AND target_session = ? AND target_chapter = ?"
                         " AND target_section IS ?")  # fmt: skip
                args = (c["target_year"], c["target_session"], c["target_chapter"], c["target_section"])
            elif c["section"] is None:  # a chapter or an article
                where = "section IS NULL AND scope_title IS ? AND scope_chapter IS ? AND scope_article IS ?"
                args = (c["scope_title"], c["scope_chapter"], c["scope_article"])
            else:
                where, args = "section = ?", (c["section"],)
            have = con.execute(
                f"SELECT id, act_section FROM act_sections WHERE act_id = ? AND action = ? AND {where}",
                (aid, c["action"], *args),
            ).fetchall()
            # only the review's own act section's rows, or one a "missing" row takes in from the unit its act section was
            # run into: another act section's like change is that section's own (an act amending one section twice, in
            # neighbouring act sections, "as amended by section 1 of this act": 1992 ch. 205, row 1195); where its own
            # section holds none, the review adds its change there
            elsewhere = bool(have) and bool(row["act_section"])
            have = [
                h
                for h in have
                if not row["act_section"]
                or not h[1]
                or h[1] == row["act_section"]
                or (row["action"] == "missing" and _absorbed(con, aid, h[1], row))
            ]
            elsewhere = elsewhere and not have
            if have:
                con.executemany(
                    # the page's new number and placement win over the reading's
                    # an act section our OCR ran into its neighbour (a "missing" row) is the page's, not the neighbour's
                    "UPDATE act_sections SET confidence = 'high', act_section = CASE WHEN ? THEN ? ELSE"
                    " COALESCE(NULLIF(act_section, ''), ?) END,"
                    " new_number = COALESCE(?, new_number), scope_title = COALESCE(?, scope_title),"
                    " scope_chapter = COALESCE(?, scope_chapter), scope_article = COALESCE(?, scope_article),"
                    # the date the page gives the change itself wins over the act section's own effective date
                    " eff_date = COALESCE(?, eff_date), eff_kind = CASE WHEN ? IS NULL THEN eff_kind ELSE 'stated' END,"
                    # a date the page gives is certain, where the parser could not read it ("Janvary 1, 1999")
                    " eff_uncertain = CASE WHEN ? IS NULL THEN eff_uncertain ELSE 0 END,"
                    " eff_clause = COALESCE(?, eff_clause),"
                    # in this order: a basis read from the act's title only takes the review's (what settled it is the
                    # page; row 602); a row raised in another act section, not absorbed, keeps its own basis, which later
                    # index steps read (1977 ch. 142 sec. 135's "as so renumbered" amendment, raised by row 747 of sec. 68);
                    # a basis already naming a review row is kept; an empty one takes the review's; any other is followed by
                    # the review's (row 1469's twenty adds)
                    " basis = CASE WHEN basis = ? OR basis LIKE ? THEN ? || SUBSTR(basis, ?)"
                    " WHEN NOT ? OR basis LIKE '%review row %' THEN basis"
                    " WHEN NULLIF(basis, '') IS NULL THEN ? ELSE basis || '; ' || ? END WHERE id = ?",
                    [
                        (
                            _absorbed(con, aid, h[1], row) if row["action"] == "missing" else False,
                            row["act_section"],
                            row["act_section"],
                            c.get("new_number"),
                            c.get("scope_title"),
                            c.get("scope_chapter"),
                            c.get("scope_article"),
                            c.get("eff_date"),
                            c.get("eff_date"),
                            c.get("eff_date"),
                            f"{c.get('clause') or 'from and after ' + c.get('printed', c['eff_date'])} (review row {row['n']})"
                            if c.get("eff_date")
                            else None,
                            TITLE_ONLY,
                            f"{TITLE_ONLY};%",
                            basis,
                            len(TITLE_ONLY) + 1,
                            (h[1] or "") == (row["act_section"] or "")
                            or (row["action"] == "missing" and _absorbed(con, aid, h[1], row)),
                            basis,
                            basis,
                            h[0],
                        )
                        for h in have
                    ],  # fmt: skip
                )
                # a raised repeal keeps the version the page's sentence names, where its basis has none (row 742)
                if (
                    c["action"] == "repeal"
                    and c.get("section")
                    and int(row["n"]) not in _VERSION_AS_RELEASED
                    and (v := _version_named(f"{row.get('text') or ''} {basis or ''}", c["section"]))
                    and _version_held(con, v, c["section"])
                ):
                    con.executemany(
                        "UPDATE act_sections SET basis = ? || '; ' || basis WHERE id = ? AND basis NOT LIKE ?"
                        " AND basis NOT LIKE ?",
                        [(v, h[0], "%as amended by%", "%as added by%") for h in have],
                    )
                stats["raised"] += 1
                continue
            if only_raise and not elsewhere:
                continue
            # a change the parser read nothing of: the act's clauses date it, as they date the changes the parser read
            dated = keep
            note = kept_basis if not c.get("eff_date") else basis
            if (
                not read_as
                and not c.get("eff_date")
                and (cd := _clause_date(con, aid, row["act_section"], c["action"], c.get("section")))
            ):
                dated = cd
                note = "; ".join([basis, *[n for n in (cd["note"] or "").split("; ") if n.startswith("effective date ")]])
            # the version the page's sentence repeals stays on the change, as the parser writes it ("as amended by Laws
            # 1981, chapter 264, section 1"): without it the history reads a repeal of the whole section (row 1148); a
            # row that settles another matter of the same change (its date, row 1488) keeps the version the replaced
            # reading had
            if (
                c["action"] == "repeal"
                and c.get("section")
                and int(row["n"]) not in _VERSION_AS_RELEASED
                and (
                    version := _version_named(f"{row.get('text') or ''} {basis or ''}", c["section"])
                    or (
                        (m := _KEPT_VERSION.search(keep.get("basis") or ""))
                        and keep.get("section") == c["section"]
                        and keep.get("action") == c["action"]
                        and m.group(1)
                    )
                )
                and _version_held(con, version, c["section"])
            ):
                note = f"{version}; {note}" if note else version
            target_act = None
            if c["kind"] == "session_law":
                target_act = acts_by.get((c["target_year"], c["target_session"], c["target_chapter"].lstrip("0")))
            con.execute(
                "INSERT INTO act_sections (act_id, act_section, action, section, new_number, scope_title, scope_chapter,"
                " scope_article, basis, target_kind, confidence, eff_kind, eff_date, eff_clause, eff_uncertain,"
                " target_year, target_session, target_chapter, target_section, target_act_id)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,'high',?,?,?,?,?,?,?,?,?)",
                (aid, row["act_section"], c["action"], c.get("section"), c.get("new_number"),
                 *((c["scope_title"], c["scope_chapter"], c["scope_article"]) if "scope_title" in c
                   else (keep.get("scope_title"), keep.get("scope_chapter"), keep.get("scope_article"))), note, c["kind"],
                 "stated" if c.get("eff_date") else dated.get("eff_kind"), c.get("eff_date") or dated.get("eff_date"),
                 f"{c.get('clause') or 'from and after ' + c.get('printed', c['eff_date'])} (review row {row['n']})" if c.get("eff_date") else dated.get("eff_clause"),
                 dated.get("eff_uncertain") or 0,
                 c.get("target_year"), c.get("target_session"), c.get("target_chapter"), c.get("target_section"),
                 target_act),
            )  # fmt: skip
            stats["added"] += 1
    # a row whose reading is gone is settled when every change it gives is held at high confidence (its "none" is
    # settled by the reading's being gone); otherwise its correction is lost, which is the one to look into
    for row, aid, _keep in plan:
        if "see" in row:
            continue
        if row["action"] == "missing":
            # applied when the index holds every change it gives; otherwise its correction is lost
            if any(not _held(con, aid, c) for c in row["changes"]):
                stats["not_found"].append(row["n"])
                stats["not_found_unsettled"].append(row["n"])
            continue
        if row["n"] not in stats["not_found"]:
            continue
        if any(not _held(con, aid, c) for c in row["changes"]):
            stats["not_found_unsettled"].append(row["n"])
    log(f"reviewed corrections: {stats}")
    return stats


def _follow_article(con: sqlite3.Connection, aid: int, row: dict, keep: dict, c: dict) -> None:
    """An article the review corrects (row 1470: 1981 ch. 320 sec. 3 adds article 7, read as article 1) is where the act
    section's added sections of that chapter go: those placed in the article as read, or in the chapter with no article,
    follow it, where the act section adds that one article of the chapter."""
    others = con.execute(
        "SELECT COUNT(*) FROM act_sections WHERE act_id = ? AND NULLIF(act_section, '') IS ? AND action = 'add_article'"
        " AND scope_title IS ? AND scope_chapter IS ? AND scope_article IS NOT ? AND scope_article IS NOT ?",
        (aid, row["act_section"], c["scope_title"], c["scope_chapter"], c["scope_article"], keep.get("scope_article")),
    ).fetchone()[0]
    if others:
        return
    con.execute(
        "UPDATE act_sections SET scope_article = ? WHERE act_id = ? AND NULLIF(act_section, '') IS ? AND action = 'add'"
        " AND scope_title IS ? AND scope_chapter IS ? AND (scope_article IS NULL OR scope_article IS ?)",
        (c["scope_article"], aid, row["act_section"], c["scope_title"], c["scope_chapter"], keep.get("scope_article")),
    )


def _held(con: sqlite3.Connection, aid: int, c: dict) -> bool:
    """The index holds change ``c`` of act ``aid`` at high confidence."""
    if c["kind"] == "session_law":
        where = "target_kind = 'session_law' AND target_year = ? AND target_session = ? AND target_chapter = ? AND target_section IS ?"
        args = (c["target_year"], c["target_session"], c["target_chapter"], c["target_section"])
    elif c["section"] is None:
        where = "section IS NULL AND scope_title IS ? AND scope_chapter IS ? AND scope_article IS ?"
        args = (c["scope_title"], c["scope_chapter"], c["scope_article"])
    else:
        where, args = "section = ?", (c["section"],)
    return bool(
        con.execute(
            f"SELECT 1 FROM act_sections WHERE act_id = ? AND action = ? AND confidence = 'high' AND {where}",
            (aid, c["action"], *args),
        ).fetchone()
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("db", type=Path)
    ap.add_argument("--path", type=Path, default=PATH)
    ap.add_argument("--dry-run", action="store_true", help="apply in a transaction and roll it back")
    args = ap.parse_args(argv)
    if args.dry_run:
        con = sqlite3.connect(args.db)  # rolled back: the file is left as it was
        apply(con, path=args.path)
        con.rollback()
        return 0
    # into a copy renamed over the index, never the file in place: a staged release hard-links the index, and a
    # write in place would change it under its MANIFEST's sha256
    import shutil

    from azlex_tools.index import _lock

    lock = _lock(args.db)  # not while a build or refresh writes the index (the copy would miss its changes)
    tmp = args.db.with_name(args.db.name + ".reviewed.tmp")
    shutil.copyfile(args.db, tmp)
    con = sqlite3.connect(tmp)
    try:
        apply(con, path=args.path)
        con.commit()
    finally:
        con.close()
    os.replace(tmp, args.db)
    lock.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
