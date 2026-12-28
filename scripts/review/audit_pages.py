"""The human read of a sampled audit's subsample, served by review_server.py under ``/audit``.

The packet (``data/research/audit-histories/packet``) holds one file a human item in ``human/<item>.json``: the act
text's relevant passages with their page and a link to the whole unit, and the compilation text. The index's answer,
``answers/<item>.json``, is shown only once the person has saved their own reading. Each item is answered in two
steps, both saved to ``verdicts-human/<item>.md``:

1. **The reading.** What the person reads in the act text: the events, dates and end state for a history (part A),
   or the act section's changes (part B).
2. **The verdicts.** For each fact of the index's answer: agrees, wrong, not in the text shown (the act text and
   compilations on the page do not hold it) or cannot tell, with a note, and the changes the index lacks. Verdicts are
   saved once: a second set is refused, like a second reading.

The person's own words are saved indented four spaces, so no line they type can read as a heading or front matter.
The item's stratum is not shown: it is drawn from the index's history (the first event's period).

Each fact is the index's claim in words ("The index says Laws 1990, ch. 5, sec. 2 repealed this section, in force
1990-09-15."; "The index says: in force now. It lists no change to this section, and holds its text in the compilations
of ..."), shown only once the reading is saved; the answer as served stays folded below. An item with no act text asks
for what the compilations show; an act section's prompt asks which statute sections it changes, or none and what it is.

``/audit/practice`` serves practice items from outside the sample and every packet (``practice/items``, ``answers`` and
``model``) on the same pages. Their saves go to ``verdicts-practice/`` and are never counted: the front page, the
counts and every reader of the audit read ``verdicts-human/`` only. A practice item shows its model answer once its
verdicts are saved (a real item never shows one), and a form clears the practice answers: the practice items' own
files in that folder, nothing else.

A saved page credits the person only for what it says they checked (reviewed.py's rule): ``checked`` lists the
facts given a verdict. Neither machine reader opens ``verdicts-human/`` before its own read is recorded.

``/audit/disagreements`` lists the entries the two machine readers judged differently (a JSONL file:
``AZLEX_AUDIT_DISAGREEMENTS``, else ``disagreements.jsonl`` beside the packet), shortest first. Each entry's page shows
the index's answer, the two readers as the first and the second (never by side), and the whole text of each act unit
from the index (``AZLEX_DB``, else ``dist/azlex.sqlite``). One pick an entry is saved, never replaced, to
``verdicts-human/disagreements/<id>.json``, the first or second reader stored as the side it is.

Each entry's page also shows the evidence both readers had for its item: the item's packet file
(``packet/items/<item>.md``, the same file for both), its compilations with a link to each year's snapshot source, and
each act unit, folded (the entry's own units open, else the first), its text beside the volume's scan: the unit's
pages from its first to the next unit's first, opening at a page whose OCR holds the item's number. An act from
azleg.gov's chaptered text has no scan: its source is linked. The evidence is the item's, not the entry's, and holds
nothing of either reader's: it shows no more of the index's answer than the readers saw before they read it, and it
is shown only where the page is (an entry on a human item not yet judged is held back or confirmed first, so a person
never meets an item's evidence here before reading it blind on its own page).
"""

from __future__ import annotations

import datetime as dt
import functools
import gzip
import html
import json
import os
import re
import sqlite3
import zlib
from pathlib import Path

AUDIT = Path("data/research/audit-histories")
VERDICTS = ("agrees", "wrong", "not in the text shown", "cannot tell")
_HEAD = "## The reader's own reading\n\n"
_VERDICTS = "\n## The verdicts\n"


# A wrong fact about a change says which part is wrong: the machine readers judge such a fact on three counts (the
# event, its effective date, its condition), and these are the same three, for setting a person's verdict against theirs
PARTS = ("the change", "the day", "the marking")
_EVENT_FACT = re.compile(r"(?:^|: )The index says Laws \d{4}, ch\. ")


def has_parts(fact: str) -> bool:
    """A fact about one change (an event of a history): the facts the machine readers judged on three counts."""
    return bool(_EVENT_FACT.search(fact))


def verdict_rows(text: str) -> list[dict[str, str]]:
    """The saved verdicts' table, read by its header: each row's fact number, fact, verdict, part and note. A table
    saved before parts were asked for (four columns) reads with an empty part."""
    rows: list[dict[str, str]] = []
    cols: list[str] = []
    for ln in text.splitlines():
        if not ln.startswith("|"):
            if cols and rows:
                break
            continue
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if cells and cells[0] == "#":
            cols = cells
            continue
        if not cols or set("".join(cells)) <= set("-: "):
            continue
        r = dict(zip(cols, cells + [""] * (len(cols) - len(cells))))
        rows.append({"n": r.get("#", ""), "fact": r.get("fact", ""), "verdict": r.get("verdict", ""),
                     "part": r.get("part", ""), "note": r.get("note", "")})  # fmt: skip
    return rows


class AlreadySaved(Exception):
    """The verdicts for this item are saved; they are never replaced."""


_ITEM = re.compile(r"[AB]\d{3}")
# the ten longest human items, optional with partial judging allowed (data/verify/audits/histories_seed1211_protocol.md,
# fixed by id from the frozen packet's estimates); the other items are the human subsample
OPTIONAL = frozenset({"A160", "A258", "A352", "A331", "A190", "A027", "A163", "A013", "A216", "A260"})
# human items withdrawn before their blind read (protocol amendment 2, if approved: opened for a trial run of the pages
# and coached), each with its replacement, the next undrawn item of its stratum in the seeded order
# (scripts/verify/audit_replace.py). A replacement takes the withdrawn item's place among the 34 required items; a
# withdrawn item is listed nowhere and its page is not served.
REPLACED = {"A136": "A169", "B039": "B040"}


def packet() -> Path:
    return AUDIT / "packet"


# ---- practice: items outside the sample and every packet, on the same pages, saved apart and never counted -------
#
# ``practice/items/<P01>.json`` (the form of packet/human/), ``practice/answers/<P01>.json`` (the index's answer, as in
# packet/answers/) and ``practice/model/<P01>.json`` (a model answer: each fact's verdict and why). A practice save goes
# to ``verdicts-practice/`` only; nothing of the real audit (the gate, the counts, the first-stage block) reads it.
_PRACTICE = re.compile(r"P\d{2}")


def practice_dir() -> Path:
    return AUDIT / "practice"


def practice_saves() -> Path:
    return AUDIT / "verdicts-practice"


def _base(practice: bool) -> str:
    return "/audit/practice" if practice else "/audit"


def answer_file(item: str, practice: bool = False) -> Path:
    return (practice_saves() if practice else AUDIT / "verdicts-human") / f"{item}.md"


def items(practice: bool = False) -> list[dict]:
    """The human items (or the practice items), shortest first (the estimated minutes, then the item)."""
    out = []
    folder, ok = (practice_dir() / "items", _PRACTICE) if practice else (packet() / "human", _ITEM)
    for f in sorted(folder.glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        if ok.fullmatch(d.get("item", "")) and (practice or d["item"] not in REPLACED):
            out.append(d)
    return sorted(out, key=lambda d: (d.get("minutes", 0), d["item"]))


def item(name: str, practice: bool = False) -> dict | None:
    if not (_PRACTICE if practice else _ITEM).fullmatch(name) or (not practice and name in REPLACED):
        return None
    f = (practice_dir() / "items" if practice else packet() / "human") / f"{name}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def index_answer(name: str, practice: bool = False) -> dict:
    f = (practice_dir() if practice else packet()) / "answers" / f"{name}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def model_answer(name: str) -> dict:
    """A practice item's model answer; a real item has none."""
    f = practice_dir() / "model" / f"{name}.json"
    return json.loads(f.read_text(encoding="utf-8")) if _PRACTICE.fullmatch(name) and f.exists() else {}


def saved(name: str, practice: bool = False) -> dict:
    """The saved page's front matter and its two parts: {"stage", "reading", "verdicts"}; empty when none is saved."""
    f = answer_file(name, practice)
    if not f.exists():
        return {}
    text = f.read_text(encoding="utf-8")
    fm = re.match(r"(?s)---\n(.*?)\n---\n", text)
    head = fm.group(1) if fm else ""
    m = re.search(r"(?m)^stage: (\w+)$", head)
    i = text.find(_HEAD)
    reading = text[i + len(_HEAD) :].split(_VERDICTS, 1)[0] if i >= 0 else ""
    reading = "\n".join(ln[4:] if ln.startswith("    ") else ln for ln in reading.splitlines()).strip()
    return {"stage": m.group(1) if m else "", "reading": reading, "text": text, "front": head}


def _indent(v: str) -> str:
    """The person's words as an indented block: no line of theirs can start a heading or a front-matter line."""
    lines = v.replace("\r", "").strip().splitlines()
    return "\n".join(("    " + ln) if ln.strip() else "" for ln in lines)


_VERB = {
    "add": "added this section",
    "amend": "amended this section",
    "repeal": "repealed this section",
    "expire": "ended this section (it expired)",
    "transfer": "transferred this section",
    "mention": "names this section without changing it (a mention the index could not read as a change)",
}


def _event_claim(e: dict) -> str:
    """One event as the index's claim, in words: "The index says Laws 1989, ch. 215, sec. 6 added this section, in force
    1989-09-15." """
    law = f"Laws {e.get('year')}, ch. {e.get('chapter')}, sec. {e.get('act_section') or '?'}"
    a = e.get("action") or ""
    if a == "renumber":
        what = f"renumbered this section as {e['new_number']}" if e.get("new_number") else "renumbered this section"
    elif a == "renumber_in":
        what = "renumbered a section to this number" + (f" from {e['new_number']}" if e.get("new_number") else "")
    else:
        what = _VERB.get(a, f"{a} this section")
    if isinstance(vo := e.get("version_only"), dict) and vo.get("version"):
        what += f", only the version {vo['version']}"
    when = f"in force {e['effective']}" if e.get("effective") else "with no day the index can give"
    if e.get("applies_from"):
        when += f", applying back to {e['applies_from']} (retroactive)"
    elif e.get("effective_kind") == "retroactive":
        when += ", and marks it retroactive, with no day it reaches back to"
    out = f"The index says {law} {what}, {when}" + (" (the day is uncertain)" if e.get("uncertain") else "") + "."
    if nte := e.get("never_took_effect"):
        out += (
            " It says this change never took effect"
            + (f" ({nte['by']})" if isinstance(nte, dict) and nte.get("by") else "")
            + "."
        )
    if failed := e.get("condition_failed"):
        out += " It says its condition failed" + (f": {failed.rstrip('.')}." if isinstance(failed, str) else ".")
    elif met := e.get("condition_met"):
        out += " It says its condition was met" + (f": {met.rstrip('.')}." if isinstance(met, str) else ".")
    elif e.get("enactment_requirement") or e.get("effective_kind") == "conditional":
        out += " It marks the change as conditional" + (
            ", on a condition it does not settle." if "does not settle" in (e.get("effective_source") or "") else "."
        )
    return out


def _years(answer: dict) -> list[int]:
    r = answer.get("result") or {}
    ys = (answer.get("coverage") or {}).get("snapshot_years_for_section") or [
        s.get("compilation_year") for s in r.get("snapshots") or [] if isinstance(s, dict)
    ]
    return sorted({int(y) for y in ys if y})


def _list(xs: list) -> str:
    xs = [str(x) for x in xs]
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def end_claim(answer: dict) -> str:
    """The end state the history gives, in words: in force now, or gone (how and when); the changes it lists; the
    compilations that hold the text."""
    r = answer.get("result") or {}
    evs = [e for e in r.get("events") or [] if isinstance(e, dict) and e.get("action") != "mention"]
    ended = None
    for e in evs:
        gone = e.get("action") in ("repeal", "expire") or (e.get("action") == "renumber" and e.get("new_number"))
        if gone and not e.get("never_took_effect") and not e.get("condition_failed") and not e.get("version_only"):
            ended = e
        elif e.get("action") in ("add", "renumber_in"):
            ended = None
    if ended:
        how = {"repeal": "repealed", "expire": "expired", "renumber": f"renumbered as {ended.get('new_number')}"}[ended["action"]]
        state = f"gone: {how} by Laws {ended.get('year')}, ch. {ended.get('chapter')}, sec. {ended.get('act_section')}, " + (
            f"in force {ended['effective']}" if ended.get("effective") else "with no day the index can give"
        )
    else:
        state = "in force now"
    if evs:
        last = evs[-1]
        marked = sum(
            1
            for e in evs
            if e.get("never_took_effect")
            or e.get("condition_failed")
            or e.get("enactment_requirement")
            or e.get("effective_kind") == "conditional"
        )
        lists = (
            f"It lists {len(evs)} change{'s' if len(evs) > 1 else ''} to this section"
            + (f" (counting {marked} it marks conditional or never in force)" if marked else "")
            + f", the last listed by Laws {last.get('year')}, ch. {last.get('chapter')}"
        )
    else:
        lists = "It lists no change to this section"
    ys = _years(answer)
    held = f"holds its text in the compilations of {_list(ys)}" if ys else "no compilation holds its text"
    return f"The index says: {state}. {lists}, and {held}."


def _row_claim(row: dict) -> str:
    what = (
        f"section {row['section']}"
        if row.get("section")
        else " ".join(f"{k} {row[f'scope_{k}']}" for k in ("title", "chapter", "article") if row.get(f"scope_{k}"))
        or "a part of the statutes"
    )
    verb = {"add": "adds", "amend": "amends", "repeal": "repeals", "renumber": "renumbers", "transfer": "transfers",
            "mention": "names, without changing,"}.get(row.get("action") or "", f"{row.get('action')}s")  # fmt: skip
    out = f"The index says this act section {verb} {what}" + (f" as {row['new_number']}" if row.get("new_number") else "")
    return out + (f" (the index rates its own reading: {row['confidence']} confidence)." if row.get("confidence") else ".")


NO_ROW = "The index says this act section changes no section of the Arizona Revised Statutes (it has no row for it)."


def _earlier(until: object) -> str:
    """The label of a fact about an earlier section under the number: the index's ``until`` is the year the number was
    used again (the re-add), not the day the earlier section ended."""
    return f"Of the earlier section under this number (before the number was used again in {until}): "


def facts(d: dict, answer: dict) -> list[str]:
    """The facts of the index's answer the person judges, each the index's claim in words (get_section_history's
    result: events, reused_number_eras, earlier_section_with_this_number, predecessor, scheduled_repeal,
    conditional_enactment; or an act section's rows)."""
    out: list[str] = []
    if d["kind"] == "A":
        r = answer.get("result") or {}
        groups: list[tuple[str, list]] = [("", r.get("events") or [])]
        for i, era in enumerate(r.get("reused_number_eras") or [], 1):
            groups.append((_earlier(era.get("until")), era.get("events") or []))
        if isinstance(early := r.get("earlier_section_with_this_number"), dict):
            groups.append((_earlier(early.get("until")), early.get("events") or []))
        for pre, evs in groups:
            out += [pre + _event_claim(e) for e in evs if isinstance(e, dict)]
        if isinstance(pred := r.get("predecessor"), dict):
            out.append(
                f"The index says this section was renumbered here from {pred.get('section')} by {pred.get('renumbered_by')}."
            )
        for key in ("scheduled_repeal", "conditional_enactment"):
            for x in r.get(key) or []:
                when = x.get("date") or x.get("condition") or "no date"
                out.append(f"The index says Legislative Council lists a {x.get('kind')} ({when}): {x.get('act_citation')}.")
        out.append(end_claim(answer))
        eras = r.get("reused_number_eras") or []
        if eras or r.get("earlier_section_with_this_number"):
            untils = [str(x.get("until")) for x in eras] + (
                [str(early.get("until"))] if isinstance(early := r.get("earlier_section_with_this_number"), dict) else []
            )
            out.append(
                "The index says the number was used for more than one section: the facts marked as of the earlier "
                f"section belong to a section before the number was used again in {_list(untils)}, the others to the "
                "section that holds the number since."
            )
    else:
        out += [_row_claim(row) for row in answer.get("act_section_rows") or [] if isinstance(row, dict)]
        if not out:
            out.append(NO_ROW)
    return out


HELP = (
    "<details class='help'><summary><b>How to read an item</b> (what you judge, the verdicts, the dates, the shapes of "
    "item)</summary>"
    "<p><b>What you judge.</b> Each fact is the index's claim, written out. Judge what it states against the text on the "
    "page. It is <i>wrong</i> if anything it states is wrong: a fact half right (right section, wrong day) is wrong. It "
    "is also <i>wrong</i> if it leaves out a marking the text shows: the text shows the change never took effect or "
    "was conditional and the fact does not say so, or the text settles the day it took effect and the fact gives "
    "none. Anything else it leaves out (a retroactive reach, for example) does not make it wrong: write it in the "
    "fact's note, and a change the index lacks in the box for those. When a fact about a change is wrong, tick which "
    "part: the change itself (the act section, what it did, the new number), the day, or the marking (never took "
    "effect, conditional); more than one if more than one is wrong.</p>"
    "<p><b>The verdicts.</b> <i>agrees</i>: the text on the page says the same. <i>wrong</i>: it says something else "
    "(say what in the note). <i>not in the text shown</i>: nothing on the page holds what is needed to check it. "
    "<i>cannot tell</i>: the text that would settle it is damaged or ambiguous, and nothing else on the page settles "
    "it. If another part of the page does (the act's title, the section's heading, the page image), judge by that and "
    "say in the note what you used. Leave a fact at - if you did not check it: it is saved as not checked.</p>"
    '<p><b>The dates.</b> "In force" is the day a change takes effect. "From and after December 31, 1998" means in '
    "force January 1, 1999. With no dating clause an act takes effect on its session's general effective date, printed "
    "under the act. An emergency act takes effect on the approval day. A dating or conditional section that names your "
    "section governs it, even in an emergency act: check that yours is in its list. A retroactive clause does not move "
    'the day a change is in force; the index gives the earlier day it reaches as "applying back to".</p>'
    "<p><b>The compilations.</b> Each is filed under a year; it may have been captured later in that year or after, "
    "and so already hold a change in force after it. A year missing from the compilations proves nothing unless that "
    "year holds the whole title. A change before the first compilation shown would not show: say so in the note, not "
    "as wrong.</p>"
    "<p><b>An item with no act text.</b> Some section items show only the compilations. Read what they show: the years "
    "the section appears in, whether its text changes between them. The index's answer then says it lists no change.</p>"
    "<p><b>An act section that changes nothing.</b> An emergency clause, an appropriation or a dating section changes no "
    'A.R.S. section; the index says so as "it has no row for it".</p>'
    "<p><b>Practice.</b> <a href='/audit/practice'>The practice items</a> show each shape on items from outside the "
    "sample, with a model answer after you save; they are never counted.</p></details>"
)

# One worked example, folded beside the form it is for: a plain amendment with a dating section, from outside the sample
# and every packet. It is the practice item on 12-907, so that item's own page leaves it out.
EXAMPLE_TITLE = "section 12-907"
EXAMPLE = (
    "<details class='help'><summary><b>An example</b> (an amendment with a dating section)</summary>"
    '<p>The page shows Laws 2012, ch. 322, sec. 5: "Section 12-907, Arizona Revised Statutes, is amended to read ...", '
    "and the act's sec. 17: \"Sections 12-284, ... 12-907 ... as amended by this act, are effective from and after June "
    '30, 2013."</p>'
    "<p><b>A reading.</b> Changes: Laws 2012, ch. 322, sec. 5 amends 12-907 (the heading and the notice of appeal). "
    "Dates: sec. 17 names 12-907, so in force July 1, 2013, not the general effective date. End state: in force now; "
    "the later compilations hold the amended text.</p>"
    '<p><b>A fact and its verdict.</b> "The index says Laws 2012, ch. 322, sec. 5 amended this section, in force '
    '2013-07-01." <i>agrees</i>, note: "sec. 17 names 12-907: from and after June 30, 2013." Had it said in force '
    '2012-08-02, the general effective date: <i>wrong</i>, part: the day, note: "sec. 17 delays it to July 1, '
    '2013."</p></details>'
)


STYLE = """
.au{max-width:72rem;margin:0 auto}.unit{background:#fff;border:1px solid #ddd;padding:.6rem .8rem;margin:.6rem 0}
.unit pre,.comp pre{white-space:pre-wrap;font:13px/1.45 ui-monospace,Menlo,monospace;margin:.4rem 0}
.comp{background:#fff;border:1px solid #ddd;padding:.6rem .8rem;margin:.4rem 0}.why{color:#666;font-size:13px}
.ansbox{background:#f3f7ff;border:1px solid #b9cbe8;padding:.6rem .8rem;margin:.8rem 0}
.au textarea{width:100%;box-sizing:border-box;height:7rem;font:14px/1.45 ui-monospace,Menlo,monospace}
.ev{display:grid;grid-template-columns:1fr 1fr;gap:1rem}.ev .txt{max-height:80vh;overflow:auto}
.ev .scan{display:flex;flex-direction:column;gap:.3rem}.ev iframe{width:100%;height:75vh;border:1px solid #ddd}
.ev .pages{font-size:12px;max-height:5rem;overflow:auto}details.unit>summary{padding:.2rem 0}
.au select{font:inherit}.fact td{vertical-align:top}.fact input[type=text]{width:100%;box-sizing:border-box}
.help{background:#fffbea;border:1px solid #e8d9a0;padding:.5rem .8rem;margin:.6rem 0}.help p{margin:.4rem 0}
"""


def _units_html(d: dict, base: str = "/audit") -> str:
    out = []
    for u in d.get("units") or []:
        img = (
            f'<a href="/img/{html.escape(str(u["node"]))}/{int(u["page"])}.png" target="_blank">page image (node {html.escape(str(u["node"]))}, p. {int(u["page"])})</a>'
            if u.get("node") and u.get("page")
            else "no page image"
        )
        out.append(
            f'<div class="unit"><b>{html.escape(u["cite"])}</b> · {img} · <a href="{base}/{d["item"]}/unit/{int(u["uid"])}" '
            f'target="_blank">this act section\'s whole text</a><div class="why">Shown because {html.escape(u["why"])}. '
            "The passage is an excerpt: if it stops short, open the whole text.</div>"
            + "".join(f'<div class="why">{html.escape(x)}</div>' for x in u.get("act") or [])
            + f"<pre>{html.escape(u['passage'])}</pre>"
            + (
                '<div class="why"><b>This act\'s own dating provisions</b> (another act may also date this section):</div>'
                + "".join(
                    f'<div class="why">{html.escape(e["cite"])}</div><pre>{html.escape(e["text"])}</pre>'
                    for e in u.get("effective") or []
                )
                if u.get("effective")
                else ""
            )
            + (
                f"<details><summary class='why'>The act's sections ({len(u['sections'])}), by the opening line of "
                f"each</summary><pre>{html.escape(chr(10).join(u['sections']))}</pre></details>"
                if u.get("sections")
                else ""
            )
            + "</div>"
        )
    return "".join(out) or '<p class="note">No act unit was found for this item.</p>'


def _comp_html(d: dict) -> str:
    comps = d.get("compilations")
    if comps is None:
        return ""
    if not comps:
        return f'{_COMP_HEAD}<p class="note">No compilation holds this number.</p>'
    return _COMP_HEAD + "".join(
        f'<div class="comp"><b>{html.escape(c["years"])}</b>: {html.escape(c["place"])}: {html.escape(c["heading"] or "")}'
        f"<pre>{html.escape(c['text'])}</pre></div>"
        for c in comps
    )


_COMP_HEAD = (
    "<h2>Compilations</h2><p class='note'>The compilations held for this number, from 1997 to 2026 (not every year is "
    "held); the same text in several years is shown once, with the years it covers.</p>"
)

READ_NO_UNIT = (
    "No act text is shown for this item: the reading is what the compilations show: in which years the section appears, "
    "whether its text changes between them, and that no change is shown"
)
READ_B = (
    "Which sections of the Arizona Revised Statutes it changes, and how (add, amend, repeal, renumber as, transfer; or a "
    "title, chapter or article); if none, write none and say what the section is"
)


def _saved_rows(s: dict) -> list[tuple[str, str, str]]:
    """The saved verdicts' rows: (fact number, verdict with its part, note), as the person entered them."""
    return [
        (r["n"], f"{r['verdict']} ({r['part']})" if r["part"] else r["verdict"], r["note"])
        for r in verdict_rows(s.get("text", ""))
    ]


def _saved_verdicts_html(s: dict) -> str:
    """The verdicts as saved, shown back: each fact's verdict and note, the changes the index lacks and the note."""
    text = s.get("text", "")
    if s.get("stage") != "verdicts" or _VERDICTS not in text:
        return ""
    part = text[text.index(_VERDICTS) + len(_VERDICTS) :]
    part = part[part.index("| # |") :] if "| # |" in part else part
    return f"<div class='ansbox'><b>Your verdicts (saved; they are not replaced)</b><pre>{html.escape(part.strip())}</pre></div>"


def _model_html(name: str, fs: list[str], s: dict) -> str:
    """A practice item's model answer, shown once its verdicts are saved: each fact's verdict and why, beside the
    person's own."""
    m = model_answer(name)
    if not m or s.get("stage") != "verdicts":
        return ""
    mine = {n: f"{v}: {note}" if note else v for n, v, note in _saved_rows(s)}
    model = list(m.get("facts") or [])
    model += [{}] * (len(fs) - len(model))
    rows = "".join(
        f"<tr><td>{html.escape(f)}</td><td>{html.escape(mine.get(str(i + 1), ''))}</td>"
        f"<td><b>{html.escape(str(x.get('verdict', '')))}</b></td><td>{html.escape(str(x.get('why', '')))}</td></tr>"
        for i, (f, x) in enumerate(zip(fs, model, strict=False))
    )
    return (
        "<div class='ansbox'><h2>The model answer</h2>"
        + (f"<p><b>The reading.</b> {html.escape(m.get('reading', ''))}</p>" if m.get("reading") else "")
        + f"<table><tr><th>fact</th><th>yours</th><th>model</th><th>why</th></tr>{rows}</table>"
        + (f"<p><b>What the item teaches.</b> {html.escape(m.get('lesson', ''))}</p>" if m.get("lesson") else "")
        + "</div>"
    )


def page_html(d: dict, token: str, nxt: str | None, base_style: str = "", practice: bool = False) -> str:
    """Step 1 (no reading saved): the texts and the reading form. Step 2: the reading, the index's answer (each fact the
    index's claim in words), the verdicts. A practice item saves apart and, once judged, shows its model answer."""
    name, s, base = d["item"], saved(d["item"], practice), _base(practice)
    head = (
        f"<header><a href='{base}'>← the {'practice' if practice else 'audit'}'s items</a>"
        f"<strong>{'Practice ' if practice else ''}{name}: {html.escape(d['title'])}</strong>"
        f"<span class='note'>about {d.get('minutes', '?')} min</span>"
        + (f"<a href='{base}/{nxt}'>next item not yet done →</a>" if nxt else "")
        + "</header>"
    )
    banner = (
        "<p class='help'><b>Practice.</b> Not part of the audit: nothing saved here is counted. After you save your verdicts "
        "a model answer is shown.</p>"
        if practice
        else ""
    )
    texts = f"<h2>The act text</h2><p class='note'>{html.escape(d.get('guide', ''))}</p>{_units_html(d, base)}{_comp_html(d)}"
    example = "" if practice and d.get("title") == EXAMPLE_TITLE else EXAMPLE
    kept = (
        "Saved apart and never counted; clear the practice answers on the practice page to start again."
        if practice
        else "Saved once: it is kept as you wrote it and not replaced."
    )
    if not s.get("reading"):
        if d["kind"] == "A" and not d.get("units"):
            fields = (
                f"<label>{READ_NO_UNIT}:</label><textarea name='events' required></textarea>"
                "<label>Any dates the compilations or their notes give:</label><textarea name='dates'></textarea>"
                "<label>The end state (in force now, or gone: when and how), and any reuse of the number:</label>"
                "<textarea name='end'></textarea>"
            )
        elif d["kind"] == "A":
            fields = (
                "<label>The changes you find (one a line: act, section, what it does, and the new number if it "
                "renumbers):</label>"
                "<textarea name='events' required></textarea>"
                "<label>Their effective dates, and any that never took effect or were conditional:</label>"
                "<textarea name='dates'></textarea>"
                "<label>The end state (in force now, or gone: when and how), and any reuse of the number:</label>"
                "<textarea name='end'></textarea>"
            )
        else:
            fields = f"<label>{READ_B}:</label><textarea name='changes' required></textarea>"
        form = (
            f"<form class='ansbox' method='post' action='{base}/{name}/reading'><input type='hidden' name='token' "
            f"value='{token}'><p><b>Your reading first.</b> The index's answer is shown once this is saved.</p>{fields}"
            f"<p><button type='submit'>Save my reading</button> <span class='note'>{kept}</span></p></form>"
        )
        body = banner + HELP + texts + example + form
    else:
        ans = index_answer(name, practice)
        fs = facts(d, ans)
        rows = "".join(
            f"<tr class='fact'><td>{html.escape(f)}</td><td><select name='v{i}'><option value=''>-</option>"
            + "".join(f"<option>{v}</option>" for v in VERDICTS)
            + "</select>"
            + (
                "<div class='note'>if wrong, which part:</div>"
                + "".join(f"<label><input type='checkbox' name='p{i}' value='{p}'> {p}</label><br>" for p in PARTS)
                if has_parts(f)
                else ""
            )
            + f"</td><td><input type='text' name='n{i}'></td></tr>"
            for i, f in enumerate(fs)
        )
        form = (
            f"<form class='ansbox' method='post' action='{base}/{name}/verdict'><input type='hidden' name='token' "
            f"value='{token}'><h2>The index's answer</h2><p class='note'>Judge each fact against the act text and the "
            "compilations above; leave a fact at - if you did not check it: it is saved as not checked.</p>"
            f"<table><tr><th>fact</th><th>verdict</th><th>note</th></tr>{rows}</table>"
            "<label>Changes the index lacks (one a line), if any:</label><textarea name='missing'></textarea>"
            "<label>A note on the item (optional):</label><textarea name='note' style='height:4rem'></textarea>"
            f"<p><button type='submit'>Save my verdicts</button> <span class='note'>{kept}</span></p>"
            "<details><summary class='note'>The data behind the facts above (the index's answer as served; the facts "
            "are what you judge)</summary><pre>"
            f"{html.escape(json.dumps(ans, indent=1)[:20000])}</pre></details></form>"
        )
        reading = f"<div class='ansbox'><b>Your reading (saved)</b><pre>{html.escape(s['reading'])}</pre></div>"
        if s.get("stage") == "verdicts":
            body = reading + _saved_verdicts_html(s) + (_model_html(name, fs, s) if practice else "") + banner + texts
        else:
            body = banner + HELP + texts + reading + example + form
    return (
        f"<!doctype html><html lang='en'><meta charset='utf-8'><title>{name}</title><style>{base_style}{STYLE}</style>"
        f"{head}<main class='au'>{body}</main></html>"
    )


def front_html(base_style: str = "") -> str:
    its = items()
    if not its:
        return f"<!doctype html><meta charset='utf-8'><p>No audit items in the packet.</p>{_dis_link()}"
    need = [d for d in its if d["item"] not in OPTIONAL]
    extra = [d for d in its if d["item"] in OPTIONAL]
    need_min, extra_min = sum(d.get("minutes", 0) for d in need), sum(d.get("minutes", 0) for d in extra)
    left = [d for d in need if saved(d["item"]).get("stage") != "verdicts"]

    def row(d: dict) -> str:
        return (
            f"<tr><td><a href='/audit/{d['item']}'>{d['item']}</a>"
            + {"verdicts": " <span class='done'>done</span>", "reading": " <span class='note'>reading saved</span>"}.get(
                saved(d["item"]).get("stage", ""), ""
            )
            + (" <span class='note'>optional</span>" if d["item"] in OPTIONAL else "")
            + f"</td><td>{html.escape(d['title'])}</td><td>{d.get('minutes', '?')} min</td></tr>"
        )

    head = "<tr><th>item</th><th>what</th><th>about</th></tr>"
    opt = (
        f"<h2>Optional: {len(extra)} long items</h2><p>About {round(extra_min / 60, 1)} hours ({extra_min} minutes) more. "
        "Read any of them if you wish and judge as much of each as you checked; they are reported apart from the "
        f"items above.</p><table>{head}{''.join(row(d) for d in extra)}</table>"
        if extra
        else ""
    )
    return (
        "<!doctype html><html lang='en'><meta charset='utf-8'><title>The audit's human items</title>"
        f"<style>{base_style}{STYLE}</style><header><a href='/'>← review queue</a><strong>Audit, seed 1211: the human subsample</strong></header>"
        f"<main class='au'><p><b>{len(need)} items to read, about {round(need_min / 60, 1)} hours ({need_min} minutes)</b>, "
        f"shortest first; {len(left)} left. The times are estimated from the length of the text each item shows; writing "
        "your reading and judging the facts come on top, so expect longer. Each item has two "
        "steps: write what you read in the act text, save, then judge the index's answer fact by fact. Leave a fact "
        "unjudged if you did not check it. <a href='/audit/practice'>Practice items</a> (never counted) show each shape of "
        f"item first, with a model answer.</p>{HELP}<table>{head}{''.join(row(d) for d in need)}</table>{opt}{_dis_link()}"
        "</main></html>"
    )


def unit_html(d: dict, uid: int) -> str | None:
    for u in d.get("units") or []:
        if int(u["uid"]) == uid:
            return (
                f"<!doctype html><meta charset='utf-8'><title>{html.escape(u['cite'])}</title><h3>{html.escape(u['cite'])}"
                f"</h3><pre style='white-space:pre-wrap'>{html.escape(u.get('full') or u['passage'])}</pre>"
            )
    return None


def _one_line(v: str) -> str:
    return re.sub(r"\s+", " ", v.replace("|", "/")).strip()


def save_reading(d: dict, form: dict[str, list[str]], practice: bool = False) -> Path:
    keys = ("events", "dates", "end") if d["kind"] == "A" else ("changes",)
    labels = {"events": "Changes", "dates": "Dates", "end": "End state", "changes": "Changes"}
    parts = "\n\n".join(f"**{labels[k]}.**\n\n{_indent(form.get(k, [''])[0])}" for k in keys)
    f = answer_file(d["item"], practice)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(
        f"---\nitem: {d['item']}\nstage: reading\n{'practice: true' + chr(10) if practice else ''}"
        f"reading_saved: {dt.datetime.now().isoformat(timespec='seconds')}\nread_by: a human reviewer\n---\n\n"
        f"# {d['item']}: {d['title']}\n\n{_HEAD}{parts}\n",
        encoding="utf-8",
    )
    return f


def save_verdicts(d: dict, form: dict[str, list[str]], practice: bool = False) -> Path:
    """The verdicts, after the reading (which is kept as saved): ``checked`` names the facts given one. Saved once."""
    s = saved(d["item"], practice)
    if s.get("stage") == "verdicts":
        raise AlreadySaved(d["item"])
    if not s.get("reading"):
        raise ValueError("no reading saved")
    fs = facts(d, index_answer(d["item"], practice))
    rows, checked = [], []
    for i, label in enumerate(fs):
        v = form.get(f"v{i}", [""])[0]
        v = v if v in VERDICTS else ""
        if v:
            checked.append(str(i + 1))
        ticked = set(form.get(f"p{i}", []))
        part = "; ".join(p for p in PARTS if p in ticked) if has_parts(label) else ""
        rows.append(f"| {i + 1} | {_one_line(label)} | {v or 'not checked'} | {part} | {_one_line(form.get(f'n{i}', [''])[0])} |")
    missing = _indent(form.get("missing", [""])[0])
    note = _indent(form.get("note", [""])[0])
    body = s["text"][len(s["front"]) + 9 :]  # after "---\n" front "\n---\n"
    front = (
        s["front"]
        .replace("stage: reading", "stage: verdicts", 1)
        .replace(
            "read_by: a human reviewer",
            f"verdicts_saved: {dt.datetime.now().isoformat(timespec='seconds')}\nchecked: [{', '.join(checked)}]\n"
            "read_by: a human reviewer",
            1,
        )
    )
    text = f"---\n{front}\n---\n" + body.rstrip() + "\n"
    text += (
        _VERDICTS + "\nEach fact of the index's answer, as a human reviewer judged it after saving the reading "
        "above. A fact marked not checked is not credited. The part names what is wrong in a fact about a change.\n\n"
        "| # | fact | verdict | part | note |\n|---|---|---|---|---|\n"
        + "\n".join(rows)
        + "\n\n**Changes the index lacks.**\n\n"
        + (missing or "none given")
        + "\n"
        + (f"\n**Note.**\n\n{note}\n" if note else "")
    )
    answer_file(d["item"], practice).write_text(text, encoding="utf-8")
    return answer_file(d["item"], practice)


def next_open(here: str, practice: bool = False) -> str | None:
    keys = [d["item"] for d in items(practice)]
    if here not in keys:
        return None
    i = keys.index(here)
    later = [k for k in keys[i + 1 :] + keys[:i] if saved(k, practice).get("stage") != "verdicts"]
    return later[0] if later else None


def clear_practice() -> int:
    """Remove the practice answers: only the practice items' files in the practice folder (``P01.md`` ...), nothing
    else; the number removed."""
    folder = practice_saves().resolve()
    n = 0
    for f in sorted(practice_saves().glob("*.md")) if practice_saves().is_dir() else []:
        r = f.resolve()
        if r.parent != folder or not _PRACTICE.fullmatch(r.stem) or f.is_symlink():
            continue
        r.unlink()
        n += 1
    return n


def practice_front_html(token: str, base_style: str = "") -> str:
    its = items(practice=True)

    def row(d: dict) -> str:
        st = saved(d["item"], True).get("stage", "")
        return (
            f"<tr><td><a href='/audit/practice/{d['item']}'>{d['item']}</a>"
            + {"verdicts": " <span class='done'>done</span>", "reading": " <span class='note'>reading saved</span>"}.get(st, "")
            + f"</td><td>{html.escape(d['title'])}</td><td>{html.escape(d.get('teaches', ''))}</td>"
            f"<td>{d.get('minutes', '?')} min</td></tr>"
        )

    table = (
        f"<table><tr><th>item</th><th>what</th><th>the shape it shows</th><th>about</th></tr>{''.join(row(d) for d in its)}</table>"
        if its
        else "<p>No practice items.</p>"
    )
    return (
        "<!doctype html><html lang='en'><meta charset='utf-8'><title>Audit practice</title>"
        f"<style>{base_style}{STYLE}</style><header><a href='/audit'>← the audit's items</a><strong>Audit practice</strong></header>"
        "<main class='au'><p class='help'><b>Practice items, outside the sample and every packet.</b> The same pages as "
        "the audit's items; your answers are saved apart and never counted. After you save your verdicts on an item, a "
        "model answer with its reasons is shown. The items are listed shortest first.</p>"
        f"{HELP}{table}<form method='post' action='/audit/practice/clear'><input type='hidden' name='token' value='{token}'>"
        "<p><button type='submit'>Clear my practice answers</button> <span class='note'>removes the practice answers "
        "only</span></p></form></main></html>"
    )


# ---- the two machine readers' disagreements: a human picks ------------------------------------------------------------
#
# Each entry of the disagreements file is an audit fact (or a change one reader called missing) the two machine readers
# judged differently. The page shows them as the first and the second reader (``first_is`` names which side is first)
# and never names a side: not in the page, the form or the URL. The pick is turned back into the side on saving.
#
# An entry shows the index's answer and both readers' notes, so an entry on an item of the human subsample (the
# packet's human/ folder, read at each request) waits for that item's own blind read: until its verdicts are saved, an
# entry on a required item is held back (left off the list, its page refused), and one on an optional item is listed
# last and opened only through a confirm step; its pick records ``item_read_blind_first: false`` (the key is left out of
# every other pick).

PICKS = {
    "first": "First reader is right",
    "second": "Second reader is right",
    "neither": "Neither: both wrong",
    "index": "The index's answer is right",
    "cannot_tell": "Cannot tell from the text",
}
_ID = re.compile(r"[0-9a-f]{6,40}")
OCR = Path("data/azmemory/ocr")


def disagreements_file() -> Path:
    """The disagreements file (JSONL, one entry a line): ``AZLEX_AUDIT_DISAGREEMENTS``, else the audit's own copy."""
    return Path(os.environ.get("AZLEX_AUDIT_DISAGREEMENTS") or AUDIT / "disagreements.jsonl")


def index_db() -> Path:
    """The index the unit text is read from: ``AZLEX_DB``, else dist/azlex.sqlite (as recover_sections.py)."""
    return Path(os.environ.get("AZLEX_DB") or "dist/azlex.sqlite")


def pick_file(eid: str) -> Path:
    return AUDIT / "verdicts-human" / "disagreements" / f"{eid}.json"


def disagreements() -> list[dict]:
    """The entries, shortest first (``length``, then the id)."""
    f = disagreements_file()
    if not f.exists():
        return []
    out = [json.loads(ln) for ln in f.read_text(encoding="utf-8").splitlines() if ln.strip()]
    out = [d for d in out if _ID.fullmatch(str(d.get("id", ""))) and d.get("first_is") in ("A", "B")]
    return sorted(out, key=lambda d: (d.get("length", 0), d["id"]))


def disagreement(eid: str) -> dict | None:
    if not _ID.fullmatch(eid):
        return None
    return next((d for d in disagreements() if d["id"] == eid), None)


def blind(d: dict) -> str:
    """ "held" for an entry on a required human item whose verdicts are not saved, "optional" for one on an optional
    human item whose verdicts are not saved, "" for any other entry."""
    name = str(d.get("item", ""))
    if item(name) is None or saved(name).get("stage") == "verdicts":
        return ""
    return "optional" if name in OPTIONAL else "held"


def held_html(d: dict) -> str:
    name = html.escape(str(d.get("item", "")))
    return (
        f"<!doctype html><meta charset='utf-8'><title>Read this item first</title><p>Read this item first: "
        f"<a href='/audit/{name}'>/audit/{name}</a>. This entry opens once your verdicts on it are saved.</p>"
    )


def confirm_html(d: dict, base_style: str = "") -> str:
    name, eid = html.escape(str(d.get("item", ""))), d["id"]
    return (
        f"<!doctype html><html lang='en'><meta charset='utf-8'><title>{name}</title><style>{base_style}{STYLE}</style>"
        "<header><a href='/audit/disagreements'>← the disagreements</a></header><main class='au'>"
        f"<p>This entry is on {name}, an optional item you have not judged yet. It shows the index's answer and both "
        f"readers' notes: opening it ends the chance of a blind read of {name}. <a href='/audit/{name}'>Read the item "
        f"first</a>, or <a href='/audit/disagreements/{eid}/open'>open the entry anyway</a>.</p></main></html>"
    )


def _sides(d: dict) -> tuple[str, str]:
    """The sides behind the first and the second reader."""
    first = d["first_is"]
    return first, "B" if first == "A" else "A"


def picked(eid: str) -> dict:
    f = pick_file(eid)
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def _shown_pick(d: dict, p: dict) -> str:
    """A saved pick as the page names it: the side turned back into first or second."""
    side = str(p.get("pick", ""))
    if side in ("A", "B"):
        return PICKS["first" if side == _sides(d)[0] else "second"]
    return PICKS.get(side, side)


def save_pick(d: dict, form: dict[str, list[str]]) -> Path:
    """Save the pick once (never replaced): the first or second reader stored as the side it is. ValueError: no pick,
    or ("held") the entry waits for its item's own read."""
    choice = form.get("pick", [""])[0]
    if choice not in PICKS:
        raise ValueError("no pick")
    state = blind(d)
    if state == "held":
        raise ValueError("held")
    first, second = _sides(d)
    side = {"first": first, "second": second}.get(choice, choice)
    rec = {
        "id": d["id"], "item": d.get("item"), "kind": d.get("kind"), "key": d.get("key"), "n": d.get("n"),
        "pick": side, "note": form.get("note", [""])[0].replace("\r", "").strip(),
        "saved": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"), "read_by": "a human reviewer",
    }  # fmt: skip
    if state == "optional":
        rec["item_read_blind_first"] = False
    f = pick_file(d["id"])
    f.parent.mkdir(parents=True, exist_ok=True)
    try:
        with f.open("x", encoding="utf-8") as fh:  # "x": an existing pick is never replaced, even by a racing save
            fh.write(json.dumps(rec, indent=1, ensure_ascii=False) + "\n")
    except FileExistsError:
        raise AlreadySaved(d["id"]) from None
    return f


def next_unpicked(here: str) -> str | None:
    keys = [d["id"] for d in disagreements() if d["id"] == here or not blind(d)]
    if here not in keys:
        return None
    i = keys.index(here)
    later = [k for k in keys[i + 1 :] + keys[:i] if not pick_file(k).exists()]
    return later[0] if later else None


def unit_text(uid: int) -> dict | None:
    """An act unit from the index: its text, citation path, first page and the volume's node (for the page image)."""
    db = index_db()
    if not db.exists():
        return None
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as con:
        row = con.execute(
            "SELECT u.path, u.page_first, u.chars, u.body_z, a.node_id FROM act_units u JOIN acts a ON a.id = u.act_id"
            " WHERE u.id = ?",
            (uid,),
        ).fetchone()
    if row is None:
        return None
    path, page, chars, body, node = row
    text = zlib.decompress(body).decode("utf-8", "replace") if body else ""
    return {"path": path, "page": page, "chars": chars, "text": text, "node": node}


def _unit_block(eid: str, uid: int, info: dict) -> str:
    u = unit_text(uid)
    page = (u or {}).get("page") or info.get("page")
    node = (u or {}).get("node")
    img = (
        f'<a href="/img/{html.escape(str(node))}/{int(page)}.png" target="_blank">page image (node '
        f"{html.escape(str(node))}, p. {int(page)})</a>"
        if node and page
        else "no page image"
    )
    head = (
        f"<b>unit {uid}</b> · {html.escape(str(info.get('path') or (u or {}).get('path') or ''))} · {img} · "
        f"<a href='/audit/disagreements/{eid}/unit/{uid}' target='_blank'>the unit alone</a>"
    )
    if u is None:
        return f"<div class='unit'>{head}<p class='note'>Not in the index ({html.escape(str(index_db()))}).</p></div>"
    warn = (
        f"<p class='note'>The index's unit is {html.escape(str(u['path']))}, not the one the readers saw.</p>"
        if info.get("path") and info["path"] != u["path"]
        else ""
    )
    return f"<div class='unit'>{head}{warn}<pre>{html.escape(u['text'])}</pre></div>"


# ---- the evidence both readers had: the item's packet file, with each act unit's scan --------------------------------

_UNIT_HEAD = re.compile(
    r"(?:### (Laws .+?) \(unit (\d+); page (\d+|None)\)|## The act section \(unit (\d+), page (\d+|None),.*)$"
)
_ACT_LINE = re.compile(r"- Laws (\d{4}), (\S+), chapter (\S+?)(?: \(.*)?$")
_VOL_LINE = re.compile(r"- volume node (\S+), pages (\S+)-(\S+); source (\S+)$")
_SEC = re.compile(r"sec\. (\w+)$")
_NUMBER = re.compile(r"# [AB]\d{3}: section (\S+)$")
_SKIP = ("- Human subsample:", "- Stratum:")


def evidence(name: str) -> dict | None:
    """The item's packet file as both readers had it, in parts: ``number`` (a part A item's section), ``head`` (the
    lines before the first heading), and ``parts`` (each heading with its lines and its act units, each unit with its
    citation, the unit number and page the packet gives, its act and volume lines, and its lines). The paragraph that
    tells a reader how to proceed (it names the answers file) and the subsample and stratum lines are left out."""
    f = packet() / "items" / f"{name}.md"
    if not _ITEM.fullmatch(name) or not f.exists():
        return None
    out: dict = {"number": None, "head": [], "parts": []}
    part: dict | None = None
    unit: dict | None = None
    instructions = False
    fence = False
    for ln in f.read_text(encoding="utf-8").splitlines():
        if ln.startswith("```"):
            fence = not fence
        if not fence and ln.startswith("Read the ") and not out["parts"]:
            instructions = True
        if instructions:
            instructions = bool(ln.strip())
            continue
        if not fence and (m := _NUMBER.match(ln)):
            out["number"] = m.group(1)
        if not fence and (m := _UNIT_HEAD.match(ln)):
            if ln.startswith("## "):  # a part B item: its act section is a part with one unit
                part = {"title": "The act section", "lines": [], "units": []}
                out["parts"].append(part)
            cite = m.group(1) or (out["head"][0].split(": ", 1)[-1] if out["head"] else "")
            page = m.group(3) or m.group(5)
            unit = {"cite": cite, "uid": int(m.group(2) or m.group(4)), "page": int(page) if page and page != "None" else None,
                    "lines": [], "act": None, "vol": None}  # fmt: skip
            assert part is not None
            part["units"].append(unit)
            continue
        if not fence and ln.startswith("## "):
            part, unit = {"title": ln[3:], "lines": [], "units": []}, None
            out["parts"].append(part)
            continue
        if not fence and ln.startswith(_SKIP):
            continue
        holder = unit["lines"] if unit else part["lines"] if part else out["head"]
        holder.append(ln)
        if not fence and (m := _ACT_LINE.match(ln)):
            (unit or out).__setitem__("act", (int(m.group(1)), m.group(2), m.group(3)))
        if not fence and (m := _VOL_LINE.match(ln)):
            (unit or out).__setitem__("vol", m.groups())
    for p in out["parts"]:
        for u in p["units"]:
            u["act"] = u["act"] or out.get("act")
            u["vol"] = u["vol"] or out.get("vol")
    return out


def _lines_html(lines: list[str]) -> str:
    """Packet lines: fenced text as a block, the rest as notes."""
    out, block, fence = [], [], False
    for ln in lines:
        if ln.startswith("```"):
            if fence:
                out.append(f"<pre>{html.escape(chr(10).join(block))}</pre>")
                block = []
            fence = not fence
            continue
        if fence:
            block.append(ln)
        elif ln.strip():
            out.append(f"<div class='why'>{html.escape(ln)}</div>")
    if block:
        out.append(f"<pre>{html.escape(chr(10).join(block))}</pre>")
    return "".join(out)


def unit_pages(slug: str, chapter: str, number: str) -> tuple[int | None, int | None, str | None, str | None]:
    """An act unit's first and last page in the index (the last: the page the act's next unit opens on, else the act's
    last page), its volume's node and the act's source, found by session, chapter and section number (a unit's id is
    not kept from one build to the next)."""
    db = index_db()
    if not db.exists():
        return None, None, None, None
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as con:
        try:
            act = con.execute(
                "SELECT id, node_id, page_last, source_url FROM acts WHERE session_slug = ? AND chapter = ? AND kind = 'act'",
                (slug, chapter),
            ).fetchone()
        except sqlite3.OperationalError:
            return None, None, None, None
        if act is None:
            return None, None, None, None
        units = con.execute("SELECT number, page_first FROM act_units WHERE act_id = ? ORDER BY id", (act[0],)).fetchall()
    i = next((k for k, (n, _) in enumerate(units) if n == number), None)
    if i is None:
        return None, None, act[1], act[3]
    first = units[i][1]
    nxt = next((pg for _, pg in units[i + 1 :] if pg), None)
    last = nxt if nxt and first and nxt >= first else act[2] if act[2] and first and act[2] >= first else first
    return first, last, act[1], act[3]


@functools.lru_cache(maxsize=512)
def pages_holding(node: str, lo: int, hi: int, number: str) -> tuple[int, ...]:
    """The pages from ``lo`` to ``hi`` whose OCR text holds ``number`` (hyphen spaced or not)."""
    if not number or hi - lo > 1500:
        return ()
    pat = re.compile(r"(?<![\d.])" + r"\s*-\s*".join(re.escape(x) for x in number.split("-", 1)) + r"(?![\d])")
    hits = []
    for pg in range(lo, hi + 1):
        f = OCR / node / f"p{pg:04d}.hocr.gz"
        if f.exists():
            with gzip.open(f, "rt", encoding="utf-8", errors="replace") as fh:
                if pat.search(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", fh.read()))):
                    hits.append(pg)
    return tuple(hits)


def scan_html(frame: str, node: str | None, lo: int | None, hi: int | None, number: str | None, source: str | None) -> str:
    """The scan beside a unit's text: one frame, opening at the first page that holds the item's number (else the
    unit's first page), and a link for each of the unit's pages that shows it in the frame. No script: the links target
    the frame by name, and the frame loads only when its unit is open."""
    if not node or node == "None" or not lo:
        link = (
            f"<a href='{html.escape(source)}' target='_blank' rel='noopener'>the act's source</a>"
            if source and source.startswith("http")
            else "no source link"
        )
        return f"<div class='scan'><p class='note'>No scan: this act's text is azleg.gov's chaptered text. {link}.</p></div>"
    hi = hi if hi and hi >= lo else lo
    hits = pages_holding(node, lo, hi, number or "")
    start = hits[0] if hits else lo
    n = html.escape(node)

    def a(pg: int) -> str:
        b = f"<b>{pg}</b>" if pg in hits else str(pg)
        return f"<a href='/img/{n}/{pg}.png' target='{frame}'>{b}</a>"

    pages = list(range(lo, hi + 1))
    if len(pages) > 400:  # a very long unit: its ends, the pages that hold the number and those around them
        keep = set(pages[:20] + pages[-20:]) | {p + d for p in hits for d in range(-3, 4)}
        pages = [p for p in pages if p in keep]
    links = " ".join(a(p) for p in pages)
    held = f"; in <b>bold</b>, the pages whose OCR holds {html.escape(number)}" if hits and number else ""
    nxt = f" · <a href='/img/{n}/{start + 1}.png' target='{frame}'>next page ({start + 1})</a>" if start + 1 <= hi else ""
    return (
        f"<div class='scan'><div class='note'>Volume {n}, pages {lo}-{hi}{held}. Opens at p. {start}{nxt} · "
        f"<a href='/img/{n}/{start}.png' target='_blank'>the page alone</a></div>"
        f"<iframe name='{frame}' src='/img/{n}/{start}.png' loading='lazy' title='scan, volume {n}'></iframe>"
        f"<div class='pages'>{links}</div></div>"
    )


def _comp_sources(number: str | None) -> str:
    """Each compilation year's snapshot source, from the index (a compilation has no scan)."""
    db = index_db()
    if not number or not db.exists():
        return ""
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as con:
        try:
            rows = con.execute(
                "SELECT compilation_year, min(source_url) FROM section_versions WHERE section = ? AND source_url LIKE"
                " 'http%' GROUP BY compilation_year ORDER BY compilation_year",
                (number,),
            ).fetchall()
        except sqlite3.OperationalError:
            return ""
    if not rows:
        return ""
    return (
        "<div class='why'>Each year's snapshot (no scan): "
        + " · ".join(f"<a href='{html.escape(u)}' target='_blank' rel='noopener'>{y}</a>" for y, u in rows)
        + "</div>"
    )


def evidence_html(d: dict) -> str:
    """The item's evidence on an entry's page: the parts of its packet file, each act unit folded (the entry's own
    units open, else the first) with its text beside its scan."""
    name = str(d.get("item", ""))
    ev = evidence(name)
    if ev is None:
        return f"<h2>The evidence the readers had</h2><p class='note'>No packet file for {html.escape(name)}.</p>"
    own = {int(u) for u in d.get("units") or []}
    all_units = [u for p in ev["parts"] for u in p["units"]]
    opened = {u["uid"] for u in all_units if u["uid"] in own} or ({all_units[0]["uid"]} if all_units else set())
    out = [
        "<h2>The evidence the readers had</h2><p class='note'>The item's packet, as both readers had it "
        f"({len(all_units)} act units). An act unit's text is the passages the packet gave; its scan is beside it."
        "</p>",
        _lines_html(ev["head"]),
    ]
    for p in ev["parts"]:
        out.append(f"<h3>{html.escape(p['title'])}</h3>{_lines_html(p['lines'])}")
        if p["title"].startswith("Compilations"):
            out.append(_comp_sources(ev["number"]))
        for u in p["units"]:
            act, vol = u["act"], u["vol"]
            sec = _SEC.search(u["cite"])
            first = last = node = source = None
            if act and sec:
                first, last, node, source = unit_pages(act[1], act[2], sec.group(1))
            node = node or (vol[0] if vol else None)
            source = source or (vol[3] if vol else None)
            lo = u["page"] or first
            hi = last if last and lo and first == lo else (int(vol[2]) if vol and vol[2].isdigit() else lo)
            frame = f"scan-{u['uid']}"
            alone = (
                f" · <a href='/audit/disagreements/{d['id']}/unit/{u['uid']}' target='_blank'>the unit alone, from the index</a>"
                if act and sec
                else ""
            )
            out.append(
                f"<details class='unit'{' open' if u['uid'] in opened else ''}><summary><b>{html.escape(u['cite'])}</b>"
                f" (unit {u['uid']}{f', p. {lo}' if lo else ''}){alone}</summary><div class='ev'><div class='txt'>"
                f"{_lines_html(u['lines'])}</div>{scan_html(frame, node, lo, hi, ev['number'], source)}</div></details>"
            )
    return "".join(out)


def _packet_unit(d: dict, uid: int) -> dict | None:
    ev = evidence(str(d.get("item", "")))
    return next((u for p in (ev or {}).get("parts", []) for u in p["units"] if u["uid"] == uid), None)


def _reader_html(title: str, s: dict) -> str:
    w = s.get("warned")
    warned = "yes" if w is True else "no" if w is False else "not given"
    rows = [("verdict", s.get("verdict") or ""), ("warned", warned)]
    rows += [(k, s[k]) for k in ("act", "change") if s.get(k)]
    rows.append(("note", s.get("note") or ""))
    return (
        f"<div class='comp'><h3>{title}</h3><table>"
        + "".join(f"<tr><th>{k}</th><td>{html.escape(str(v))}</td></tr>" for k, v in rows)
        + "</table></div>"
    )


def disagreement_html(d: dict, token: str, nxt: str | None, base_style: str = "") -> str:
    eid = d["id"]
    first, second = _sides(d)
    head = (
        "<header><a href='/audit/disagreements'>← the disagreements</a>"
        f"<strong>{html.escape(str(d.get('item', '')))}: {html.escape(str(d.get('kind', '')))}</strong>"
        + (f"<a href='/audit/disagreements/{nxt}'>next →</a>" if nxt else "")
        + "</header>"
    )
    about = (
        "<table>"
        + "".join(
            f"<tr><th>{k}</th><td>{html.escape(str(v))}</td></tr>"
            for k, v in (
                ("item", d.get("item", "")),
                ("stratum", d.get("stratum", "")),
                ("kind", f"{d.get('kind', '')} ({d.get('key', '')})"),
                ("the index's answer", d.get("answer", "")),
            )
        )
        + "</table>"
    )
    readers = _reader_html("First reader", d[first.lower()]) + _reader_html("Second reader", d[second.lower()])
    info = d.get("unit_info") or {}
    units = "".join(_unit_block(eid, int(u), info.get(str(u)) or {}) for u in d.get("units") or [])
    units = units or "<p class='note'>No act unit was given for this entry.</p>"
    if p := picked(eid):
        form = (
            f"<div class='ansbox'><b>Picked (saved, not replaced):</b> {html.escape(_shown_pick(d, p))}"
            + (f"<pre>{html.escape(p.get('note', ''))}</pre>" if p.get("note") else "")
            + "</div>"
        )
    else:
        radios = "".join(
            f"<label><input type='radio' name='pick' value='{k}' required> {html.escape(v)}</label><br>" for k, v in PICKS.items()
        )
        form = (
            f"<form class='ansbox' method='post' action='/audit/disagreements/{eid}'><input type='hidden' "
            f"name='token' value='{token}'><p><b>Which is right?</b> Saved once; a pick is not replaced.</p>{radios}"
            "<label>A note (optional):</label><textarea name='note' style='height:4rem'></textarea>"
            "<p><button type='submit'>Save my pick</button></p></form>"
        )
    body = f"{about}<h2>The two readers</h2>{readers}{form}<h2>The act text</h2>{units}{evidence_html(d)}"
    return (
        f"<!doctype html><html lang='en'><meta charset='utf-8'><title>{html.escape(str(d.get('item', '')))}</title>"
        f"<style>{base_style}{STYLE}</style>{head}<main class='au'>{body}</main></html>"
    )


def _listed() -> tuple[list[dict], list[dict], int]:
    """The ordinary entries, the ones on optional items not yet judged (both shortest first), and how many are held."""
    ds = disagreements()
    states = [blind(d) for d in ds]
    plain = [d for d, b in zip(ds, states, strict=True) if not b]
    opt = [d for d, b in zip(ds, states, strict=True) if b == "optional"]
    return plain, opt, states.count("held")


def disagreements_front_html(base_style: str = "") -> str:
    plain, opt, held = _listed()
    done = sum(pick_file(d["id"]).exists() for d in plain + opt)

    def rows(ds: list[dict], answer: bool) -> str:
        return "".join(
            f"<tr><td><a href='/audit/disagreements/{d['id']}'>{html.escape(str(d.get('item', '')))}</a>"
            + (" <span class='done'>picked</span>" if pick_file(d["id"]).exists() else "")
            + f"</td><td>{html.escape(str(d.get('kind', '')))}</td>"
            + (f"<td>{html.escape(str(d.get('answer', '')))}</td>" if answer else "")
            + "</tr>"
            for d in ds
        )

    held_line = (
        f"<p class='note'>{held} more are held back until the items they are on are read and judged on their own "
        "pages; each joins this list once its item's verdicts are saved.</p>"
        if held
        else ""
    )
    opt_part = (
        f"<h2>On optional items not yet judged: {len(opt)}</h2><p>Opening one of these ends the chance of a blind "
        "read of its item: the entry shows the index's answer and both readers' notes. Read the item first if you "
        f"mean to.</p><table><tr><th>item</th><th>kind</th></tr>{rows(opt, False)}</table>"
        if opt
        else ""
    )
    body = (
        f"<p><b>{done} of {len(plain) + len(opt)} picked.</b> Two machine readers judged these differently; pick "
        f"which is right. Shortest first.</p>{held_line}<table><tr><th>item</th><th>kind</th><th>the index's answer"
        f"</th></tr>{rows(plain, True)}</table>{opt_part}"
        if plain or opt or held
        else f"<p>No disagreements file at {html.escape(str(disagreements_file()))}.</p>"
    )
    return (
        "<!doctype html><html lang='en'><meta charset='utf-8'><title>The readers' disagreements</title>"
        f"<style>{base_style}{STYLE}</style><header><a href='/audit'>← the audit's items</a><strong>The readers' "
        f"disagreements</strong></header><main class='au'>{body}</main></html>"
    )


def _dis_link() -> str:
    """A line for the readers' disagreements, where the file has entries."""
    plain, opt, held = _listed()
    if not (ds := plain + opt) and not held:
        return ""
    done = sum(pick_file(d["id"]).exists() for d in ds)
    return (
        f"<h2>The readers' disagreements</h2><p><a href='/audit/disagreements'>{len(ds)} entries the two machine "
        f"readers judged differently</a>: {done} picked" + (f"; {held} more held back" if held else "") + ".</p>"
    )


def _unit_by_cite(slug: str, chapter: str, number: str) -> dict | None:
    db = index_db()
    if not db.exists():
        return None
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as con:
        try:
            row = con.execute(
                "SELECT u.id FROM act_units u JOIN acts a ON a.id = u.act_id WHERE a.session_slug = ? AND a.chapter = ?"
                " AND a.kind = 'act' AND u.number = ? ORDER BY u.id LIMIT 1",
                (slug, chapter, number),
            ).fetchone()
        except sqlite3.OperationalError:
            return None
    return unit_text(row[0]) if row else None


def disagreement_unit_html(d: dict, uid: int) -> str | None:
    if uid in {int(u) for u in d.get("units") or []}:
        u = unit_text(uid)
    elif (pu := _packet_unit(d, uid)) and pu["act"] and (sec := _SEC.search(pu["cite"])):
        u = _unit_by_cite(pu["act"][1], pu["act"][2], sec.group(1))  # an id is not kept between builds: by citation
    else:
        return None
    if u is None:
        return None
    return (
        f"<!doctype html><meta charset='utf-8'><title>unit {uid}</title><h3>{html.escape(str(u['path']))}</h3>"
        f"<pre style='white-space:pre-wrap'>{html.escape(u['text'])}</pre>"
    )
