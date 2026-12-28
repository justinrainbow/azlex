"""Conditions on another bill's becoming law, settled by the chapter that bill became: an act, or the statutes a clause
names, waits until a named bill of the same legislature and session "is enacted into law" ("This act is effective only
if Senate Bill 1158, forty-second legislature, first regular session, ... is enacted into law", 1995 ch. 197 sec. 8).
Where that bill is one chapter of that very session, the condition is met: the act takes its date (the later of the
session's general date and the day the bill was approved, or the date the act prints), the act's note says so and an
``act_conditions`` row names the chapter. Where the clause waits on the bill's taking effect ("is enacted into law and
becomes effective", 1991 4th S.S. ch. 4; "on the date on which house bill 2025 becomes effective", 1978 ch. 15), the
day is the named act's own date in force, settled in order along a chain. A condition with more in it than a bill's
becoming law (a federal approval beside the bill, 1991 4th S.S. ch. 3), a bill that is not one chapter of that session
(1992 ch. 327), or a named chapter with no approval date is left as it is, listed.

A row that waits alone ("Sections 2, 5, 7, ... are effective from and after June 30, 1998 only if House Bill 2255 ... is
enacted", 1997 ch. 220 sec. 109) takes the clause's date, or the act's, and a note in its basis, placed before its date
note (``index.date_note_last`` keeps that last): "condition met: H.B. 2255 became law as Laws 1997, ch. 222 (approved
April 29, 1997), in force July 1, 1998, the date the clause prints"."""

from __future__ import annotations

import datetime as dt
import difflib
import json
import re
import sqlite3
import zlib
from dataclasses import dataclass, field

from azlex_tools.session_laws import conditions

_MONTHS = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
_UNITS: list[str] = [
    "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth", "eleventh", "twelfth"
]  # fmt: skip
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60}
_TENTHS = {"twentieth": 20, "thirtieth": 30, "fortieth": 40, "fiftieth": 50, "sixtieth": 60}
_WHOLE = re.compile(
    r"^\W{0,3}(?:Because\b(?:[^()]*\([^)]*\)|[^(),]*)\s*,\s*)?(?:The\s+provisions\s+of\s+)?this\s+act\W{0,2}\s", re.I
)
_IF = re.compile(r"\b(?:unless|only\s+if|until)\b", re.I)
_BILL = re.compile(r"\b(house|senate|H\.\s?B\.|S\.\s?B\.)\s*(?:bil\S*\s*)?(\d{1,4})\b", re.I)
_SESSION = re.compile(
    r"\b([a-z]+(?:-[a-z]+)?)\s+[il1]?[ei]g[il1]s\w*ture,?\s*([a-z]+)\s+(regular|special)\s+s?ession", re.I
)  # "thirty-third iegislature, second regular session", "forth-ninth legislature, sixth special session"
_BECOMES = re.compile(
    r"enacted\s+into\s+law\s+and\s+becomes\s+effective|on\s+the\s+date\s+on\s+which\s+(?:house|senate)\s+bill\s+\d+\s+becomes\s+effective",
    re.I,
)
# anything beside a bill's becoming law: a federal approval, a vote, an appropriation, a filing (the bill's subject,
# "relating to ...", is dropped first)
_OTHER = re.compile(
    r"following\s+conditions|(?:^|\s)\d\.\s|federal|approv|appropriat|voter|election|court|filed|adoption|notif|receiv|monies|funding",
    re.I,
)
# "becomes effective only if House Bill 2521 ... does not become law" (2021 ch. 265 sec. 3 A): met only if it failed
_NEGATIVE = re.compile(
    r"\b(?:does|do|is|are)\s+not\s+(?:become\s+law|enacted)\b|\bnot\s+(?:be\s+)?enacted\b|\bfails?\b|\bveto", re.I
)
# "unless senate bill 1129, section 2, ... is enacted", "section 15-980, ..., as added by S.B. 1405, section 5, ... as
# transmitted to the governor becomes law" (2001 ch. 380, 2004 ch. 341): one section of the bill, which a line-item veto
# could have struck
_BILL_SECTION = re.compile(r"\b(?:bill|B\.)\s*\d{1,4},?\s*section\s+\d+|as\s+transmitted\s+to\s+the\s+governor", re.I)
_PRINTED = re.compile(rf"\beffective\s+(from\s+and\s+after|on)\s+({_MONTHS}\s+\d{{1,2}},?\s+\d{{4}})", re.I)
# the section of a named bill the condition waits on: "senate bill 1223, section 24", "House Bill 2830, section 3"
_NAMED_SECTION = re.compile(r"\b(house|senate|H\.\s?B\.|S\.\s?B\.)\s*(?:bil\S*\s*)?(\d{1,4}),?\s*section\s+(\d{1,3})\b", re.I)
# the act's own date printed in another unit: "This act is effective from and after June 30, 1984" (1983 1st S.S.
# ch. 15 sec. 3; "This act js effective", the OCR's)
_ACT_PRINTED = re.compile(
    rf"(?:^|[.:;]\s|\b(?:dates?|Effective)\s)(?:The\s+provisions\s+of\s+)?this\s+act\s+(?:\S{{2}}|shall\s+(?:become|be)|becomes)"
    rf"\s+effective\s+(from\s+and\s+after|on)\s+({_MONTHS}\s+\d{{1,2}},?\s+\d{{4}})",
    re.I,
)
# "is filed in the office of the secretary of state after final action by the governor or following adoption of house
# bill 2002 notwithstanding his objection" (1981 7th S.S. ch. 2): met when the named chapter was filed
_FILED = re.compile(r"\bis\s+filed\s+in\s+the\s+office\s+of\s+the\s+secretary\s+of\s+state\b.*", re.I | re.S)
_FILED_ON = re.compile(
    rf"Filed\s+(?:in|with)\s+the\s+Office\s+of\s+the\s+Secretary\s+of\s+State,?\s+({_MONTHS}\s+\d{{1,2}},?\s+\d{{4}})", re.I
)
# what a condition says the bill is about: "Senate Bill 1184, ..., relating to motor carriers, is enacted"
_RELATING = re.compile(
    r"\brelating\s+to\s+(.+?)(?=,|\.|;|\s+(?:is|are)\s+(?:enacted|not|filed)\b|\s+becomes?\b|\s+does\b|\s+and\s+if\b|\s+as\s+(?:passed|transmitted)\b|$)",
    re.I,
)
_PLAIN = set(
    "relating enacted into passed legislature provisions that this with from have which their thereof section sections"
    " bill house senate session regular special first second third becomes become effective date laws arizona revised"
    " statutes".split()
)


def _ordinal(word: str) -> int | None:
    w = word.lower().replace("forth", "forty")
    if m := re.fullmatch(r"([a-z]+)-([a-z]+)", w):
        t = difflib.get_close_matches(m.group(1), list(_TENS), 1, 0.75)
        u = difflib.get_close_matches(m.group(2), _UNITS, 1, 0.75)
        return _TENS[t[0]] + _UNITS.index(u[0]) + 1 if t and u else None
    t = difflib.get_close_matches(w, list(_TENTHS) + _UNITS, 1, 0.8)
    return (_TENTHS.get(t[0]) or _UNITS.index(t[0]) + 1) if t else None


def _nth(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def words(d: dt.date) -> str:
    """2026-07-01 as "July 1, 2026", as conditions.py writes a day."""
    return f"{d.strftime('%B')} {d.day}, {d.year}"


def _day(v: str | None) -> dt.date | None:
    return dt.date.fromisoformat(v) if v else None


@dataclass
class Named:
    bill: str  # "S.B. 1158"
    act_id: int
    label: str  # "Laws 1995, ch. 101"
    approved: dt.date | None
    in_force: dt.date | None
    # how it became law, where not by the Governor's approval: "passed over the Governor's veto December 7, 1981, filed
    # December 7, 1981"
    how: str = ""
    sections: list[str] = field(default_factory=list)  # the sections of it the condition names, found in the chapter


@dataclass
class Condition:
    """What a condition sentence waits on, read: the bills, whether it waits on their taking effect, the date the
    sentence prints, and why it cannot be settled (``held``) where it cannot."""

    sentence: str
    named: list[Named] = field(default_factory=list)
    becomes: bool = False
    printed: dt.date | None = None
    held: str = ""
    failed: bool = False  # "only if [the bill] does not become law", and it became law: the change never took effect
    # the bills' subjects as the condition gives them, and how each was compared with the named chapter
    described: list[tuple[str, str]] = field(default_factory=list)


def _label(year: int, slug: str, chapter: str) -> str:
    ss = re.search(r"(\d+\w\w)-special", slug)
    return f"Laws {year}, {ss.group(1)} S.S., ch. {chapter}" if ss else f"Laws {year}, ch. {chapter}"


def sentence_of(con: sqlite3.Connection, aid: int, clause: str) -> str:
    """The whole sentence a stored clause (cut at 300 characters) begins, from the unit that holds it."""
    flat = re.sub(r"\s+", " ", clause or "").strip()
    # the conditional units first: a part's clause can open as an amending sentence does ("Section 36-2939, Arizona
    # Revised Statutes, as amended by House Bill 2521, section 4 ...", 2021 ch. 265 sec. 3 B and sec. 2)
    for (bz,) in con.execute(
        "SELECT body_z FROM act_units WHERE act_id = ? AND body_z IS NOT NULL ORDER BY kind IS NOT 'conditional', id", (aid,)
    ):
        u = re.sub(r"\s+", " ", zlib.decompress(bz).decode("utf-8", "replace"))
        if flat[:80] and flat[:80] in u:
            # to the act's closing line, or the next section (1960 ch. 87: "... are enacted as law. Sec. 38. EMERGENCY")
            said = re.split(
                r"\b(?:Approved|Filed)\b|\bSec\.\s*\d+\.|\bVetoed\s+by\s+the\s+Governor\b", u[u.index(flat[:80]) :], maxsplit=1
            )[0]
            # the volume's note on a general appropriation act's page, not the act's words (2009 ch. 12)
            return re.sub(r"\s*Shaded\s+material\s+indicates\s+line-item\s+vetoed\.?", "", said, flags=re.I).strip()
    return flat


def _texts(con: sqlite3.Connection, aid: int) -> list[str]:
    return [
        zlib.decompress(bz).decode("utf-8", "replace")
        for (bz,) in con.execute("SELECT body_z FROM act_units WHERE act_id = ? AND body_z IS NOT NULL", (aid,))
    ]


_LETTERED = re.compile(r"(?:^|(?<=[.,]\s))(?=[A-Z]\.\s+(?:Section|Sections|The\s+provisions)\b)")
_ARS = re.compile(r"\b\d{1,2}[A-Z]?-\d{3,4}(?:\.\d+)?\b")


_OWN_UNITS = re.compile(r"\bsections?\s+((?:\d{1,3}(?:\s*(?:,|and|through)\s*)*)+)\s*of\s+this\s+act\b", re.I)


def _own_units(subject: str) -> set[str]:
    """The act's own sections a part's subject names: "Section 36-2939, ..., as amended by section 2 of this act" (2021
    ch. 265 sec. 3 B), "Section 10 of this act" (2004 ch. 341 sec. 13 B)."""
    out: set[str] = set()
    for m in _OWN_UNITS.finditer(subject):
        for a, b in re.findall(r"(\d+)(?:\s*through\s*(\d+))?", m.group(1)):
            out |= {str(n) for n in range(int(a), int(b) + 1)} if b and 0 < int(b) - int(a) < 600 else {a}
    return out


def subsections(sentence: str) -> list[tuple[str, set[str], set[str]]]:
    """A clause in lettered subsections, each naming its own statutes and bill ("A. Section 48-6414 ... does not become
    effective unless Senate Bill 1575 ... B. Section 48-6415 ... unless House Bill 2692", 2007 ch. 252): each part with
    the A.R.S. sections its subject names and the act's own sections ("as amended by section 2 of this act"), which tell
    apart two changes of one statute (2021 ch. 265). One part, naming nothing, where the clause is not lettered."""
    parts = [p.strip() for p in _LETTERED.split(sentence) if p.strip()]
    if len(parts) < 2:
        return [(sentence, set(), set())]
    out = []
    for p in parts:
        subject = _IF.split(p, maxsplit=1)[0]
        out.append((p, set(_ARS.findall(subject)), _own_units(subject)))
    return out


# rows ruled on 2026-12-12 to follow the server's reading, confined to them in this release: a condition naming no
# session means the act's own (Laws 1998, ch. 289, sec. 13, on H.B. 2142), and "only if [a bill] does not become law"
# fails when the bill became law (Laws 2021, ch. 265, sec. 1, on H.B. 2521); by session and chapter
_OWN_SESSION_RULED = {("43rd-legislature-2nd-regular-session", "289")}
_NEGATIVE_RULED = {("55th-legislature-1st-regular-session", "265")}


def read(con: sqlite3.Connection, sentence: str, own: tuple[str, str] | None = None) -> Condition | None:
    """The bills a condition sentence waits on, found as chapters of the very session it names; None where the sentence
    names no bill. ``own``: the act's session and chapter, for the rows ruled on above."""
    parts = _IF.split(sentence, maxsplit=1)
    if len(parts) < 2:
        return None
    head, tail = parts
    bills = list(dict.fromkeys(_BILL.findall(tail)))
    if not bills:
        return None
    cond = Condition(sentence)
    filed = bool(_FILED.search(tail))
    if filed:
        tail = _FILED.sub("is filed", tail)
    if _OTHER.search(re.sub(r"\brelating\s+to\b[^,.]*", "", tail).replace("is filed", "")):
        cond.held = "the condition is more than a named bill's becoming law"
        return cond
    if _NEGATIVE.search(tail):
        if own not in _NEGATIVE_RULED or re.search(r"\bor\s+is\s+enacted\b", tail, re.I):
            cond.held = "the condition is that a bill does not become law"
            return cond
        cond.failed = True
    wanted: dict[str, list[str]] = {}
    for house, number, sec in _NAMED_SECTION.findall(tail):
        wanted.setdefault(("HB" if house[0].upper() == "H" else "SB") + number, []).append(sec)
    if _BILL_SECTION.search(tail) and not wanted:
        cond.held = "the condition is that a section of the bill becomes law, and names no section the index can look up"
        return cond
    sm = _SESSION.search(tail)
    legislature, nth = (_ordinal(sm.group(1)), _ordinal(sm.group(2))) if sm else (None, None)
    if not sm and own in _OWN_SESSION_RULED:
        slug = own[0]  # no session named: the act's own
    elif not sm or not legislature or not nth:
        cond.held = "the session the bill is named in is not read"
        return cond
    else:
        slug = f"{_nth(legislature)}-legislature-{_nth(nth)}-{sm.group(3).lower()}-session"
    cond.becomes = bool(_BECOMES.search(tail))
    if pm := _PRINTED.search(head + " " + tail):
        d = dt.datetime.strptime(re.sub(r",?\s+", " ", pm.group(2)), "%B %d %Y").date()
        cond.printed = d + dt.timedelta(days=1) if pm.group(1).lower().startswith("from") else d
    for house, number in bills:
        code = ("HB" if house[0].upper() == "H" else "SB") + number
        found = con.execute(
            "SELECT id, year, chapter, signed_date, effective_date, over_veto, overridden_date, title_text FROM acts"
            " WHERE session_slug = ? AND upper(replace(replace(bill, ' ', ''), '.', '')) = ?",
            (slug, code),
        ).fetchall()
        if len(found) != 1:
            cond.held = f"{code[0]}.B. {number} is not one chapter of the {slug.replace('-', ' ')}"
            return cond
        bid, year, chapter, signed, in_force, over_veto, overridden, title = found[0]
        named = Named(f"{code[0]}.B. {number}", bid, _label(year, slug, chapter), _day(signed), _day(in_force))
        if over_veto and not signed and (passed := _day(overridden)):
            named.approved, named.how = passed, f"passed over the Governor's veto {words(passed)}"
        if filed:
            on = next((m for t in reversed(_texts(con, bid)) if (m := _FILED_ON.search(re.sub(r"\s+", " ", t)))), None)
            if not on:
                cond.held = f"the condition is that {named.bill} is filed, and the index holds no filing date for it"
                return cond
            day = dt.datetime.strptime(re.sub(r",?\s+", " ", on.group(1)), "%B %d %Y").date()
            named.approved = day
            named.how = (named.how + ", " if named.how else "") + f"filed in the Office of the Secretary of State {words(day)}"
        # what the condition says the bill is about, against what the chapter is about
        if (said := _described(tail, number)) is not None:
            how = _compare_subject(con, bid, said, title or "")
            cond.described.append((said, how))
            if how == "another subject":
                cond.held = (
                    f"{named.bill} is described as relating to {said}; {named.label} is on another subject"
                    f" ({_relating_of(title or '')})"
                )
                return cond
        if code in wanted:
            why = _sections_present(con, bid, slug, code, wanted[code])
            if why:
                cond.held = f"the condition is that {named.bill}, section {', '.join(wanted[code])}, becomes law: {why}"
                return cond
            named.sections = wanted[code]
        cond.named.append(named)
    return cond


def _stems(text: str) -> set[str]:
    return {w[:5] for w in re.findall(r"[a-z]{4,}", text.lower()) if w not in _PLAIN}


def _described(tail: str, number: str) -> str | None:
    """The subject the condition gives a bill: the "relating to ..." after its number, before the next bill named."""
    at = [m for m in _BILL.finditer(tail) if m.group(2) == number]
    if not at:
        return None
    after = tail[at[0].end() :]
    if nxt := _BILL.search(after):
        after = after[: nxt.start()]
    m = _RELATING.search(after)
    return re.sub(r"\s+", " ", m.group(1)).strip() if m and _stems(m.group(1)) else None


def _relating_of(title: str) -> str:
    m = re.search(r"relating\s+to\s+([^;]+)", title, re.I)
    return ("relating to " + m.group(1).strip().lower()) if m else re.sub(r"\s+", " ", title)[:80].lower()


def _compare_subject(con: sqlite3.Connection, bid: int, said: str, title: str) -> str:
    """How a bill's described subject compares with the chapter: "title" where a word of it is in the chapter's title,
    "text" where every word of it is in the chapter's own words (its conditions on other bills left out), "another
    subject" where neither, "not compared" where the index holds neither a title nor text."""
    want = _stems(said)
    have = _stems(title)
    if any(t.startswith(w) or w.startswith(t) for w in want for t in have):
        return "title"
    body = " ".join(
        zlib.decompress(bz).decode("utf-8", "replace")
        for (bz,) in con.execute(
            "SELECT body_z FROM act_units WHERE act_id = ? AND body_z IS NOT NULL AND kind IS NOT 'conditional'", (bid,)
        )
    )
    if not title.strip() and not body.strip():
        return "not compared"
    words_ = {w[:5] for w in re.findall(r"[a-z]{4,}", body.lower())}
    return "text" if want <= words_ else "another subject"


def _sections_present(con: sqlite3.Connection, bid: int, slug: str, code: str, sections: list[str]) -> str:
    """Why the named sections of a chapter may not have become law, or "": each must be a unit of the chapter as the
    index holds it, with no item veto of it recorded and no veto letter for the bill."""
    have = {str(r[0]) for r in con.execute("SELECT number FROM act_units WHERE act_id = ?", (bid,))}
    if missing := [s for s in sections if s not in have]:
        return f"the index holds no section {', '.join(missing)} of the chapter"
    if con.execute(
        "SELECT 1 FROM item_vetoes WHERE act_id = ? AND act_section IN (%s)" % ",".join("?" * len(sections)), (bid, *sections)
    ).fetchone():
        return "the index records an item veto of it"
    if con.execute(
        "SELECT 1 FROM vetoes WHERE session_slug = ? AND upper(replace(replace(bill, ' ', ''), '.', '')) = ?", (slug, code)
    ).fetchone():
        return "the index holds a veto letter for the bill"
    return ""


def settle(
    cond: Condition, general: dt.date | None, dated: dict[int, dt.date], base: str = "the session's general effective date"
) -> tuple[dt.date, str] | str:
    """The day in force and what kind of date it is, or why it is held. ``general``: the date the act would otherwise
    take (``base`` says which: the session's general date, or for a row the act's own date). ``dated``: the named
    acts' dates settled here, for a chain."""
    if cond.held:
        return cond.held
    days = []
    for n in cond.named:
        day = (n.in_force or dated.get(n.act_id)) if cond.becomes else n.approved
        if day is None:
            return (
                "the named act has no date in force of its own yet" if cond.becomes else "the named chapter has no approval date"
            )
        days.append(day)
    met = max(days)
    if cond.printed:
        return (cond.printed, "the date the act prints") if cond.printed >= met else (met, "the day the condition was met")
    if general and general >= met:
        return general, base
    return met, "the day the named act took effect" if cond.becomes else "the day the named bill became law"


def _became(cond: Condition, who: str) -> str:
    """ "the bill this act waited on, S.B. 1158, became law as Laws 1995, ch. 101 (approved April 14, 1995)"."""

    def one(n: Named) -> str:
        when = n.how or (f"approved {words(n.approved)}" if n.approved else "approval date unknown")
        took = f", in force {words(n.in_force)}" if cond.becomes and n.in_force else ""
        return f"{n.label} ({when}{took})"

    if len(cond.named) == 1:
        n = cond.named[0]
        return f"the bill {who} waited on, {n.bill}, became law as {one(n)}"
    return f"the bills {who} waited on became law: " + " and ".join(f"{n.bill} as {one(n)}" for n in cond.named)


def _evidence(n: Named) -> str:
    """The ``act_conditions`` basis: how the named bill was found, and for a section of it, what the index holds."""
    found = f"{n.bill} is {n.label} in the index, by its printed bill number"
    if n.sections:
        found += (
            f", and its section {', '.join(n.sections)} is in that chapter as the index holds it, with no item veto of it"
            " or veto letter for the bill recorded"
        )
    return found


def act_note(cond: Condition, day: dt.date, how: str) -> str:
    tail = "" if how == "the date the act prints" else "; not a date the act prints"
    return f"In force {words(day)}, {how}: {_became(cond, 'this act')}{tail}."


def row_note(cond: Condition, day: dt.date, how: str) -> str:
    """The row's note: one part of its basis, no "; " in it."""
    n = cond.named
    became = " and ".join(
        f"{x.bill} section {', '.join(x.sections)} became law in {x.label} ({x.how or f'approved {words(x.approved)}'})"
        if x.sections
        else f"{x.bill} became law as {x.label} ({x.how or f'approved {words(x.approved)}'})"
        for x in n
        if x.approved
    )
    how = how.replace("the act prints", "the clause prints")
    return f"condition met: {became}, in force {words(day)}, {how}"


def _act_printed(con: sqlite3.Connection, aid: int) -> dt.date | None:
    """The act's own whole-act date printed in an effective-date unit beside its condition ("This act is effective from
    and after June 30, 1984", 1983 1st S.S. ch. 15 sec. 3), where it prints one only; None otherwise."""
    days = set()
    for (bz,) in con.execute(
        "SELECT body_z FROM act_units WHERE act_id = ? AND kind = 'effective_date' AND body_z IS NOT NULL", (aid,)
    ):
        flat = re.sub(r"\s+", " ", zlib.decompress(bz).decode("utf-8", "replace"))
        for m in _ACT_PRINTED.finditer(flat):
            said = flat[m.start() : flat.find(".", m.end()) + 1 or len(flat)]
            if re.search(r"\bexcept\b|retroactiv", said, re.I):
                continue
            d = dt.datetime.strptime(re.sub(r",?\s+", " ", m.group(2)), "%B %d %Y").date()
            days.add(d + dt.timedelta(days=1) if m.group(1).lower().startswith("from") else d)
    return days.pop() if len(days) == 1 else None


def apply(con: sqlite3.Connection, log=print) -> dict:
    """Settle the whole-act conditions (in order, for chains) and then the rows that wait alone."""
    con.executescript(conditions.SCHEMA)
    if not any(r[1] == "condition_act_id" for r in con.execute("PRAGMA table_info(act_conditions)")):
        con.execute("ALTER TABLE act_conditions ADD COLUMN condition_act_id INTEGER REFERENCES acts(id)")  # an older table
    stats: dict = {
        "acts_met": [], "acts_held": [], "rows_met": [], "rows_held": [], "rows_dated": 0, "rows_unmatched": [],
        "described": [],
    }  # fmt: skip
    acts = []
    for aid, y, ch, slug, clause, general, signed in con.execute(
        "SELECT a.id, a.year, a.chapter, a.session_slug, a.effective_clause, s.general_effective_date, a.signed_date"
        " FROM acts a"
        " LEFT JOIN sessions s ON s.slug = a.session_slug WHERE a.effective_kind = 'conditional'"
        " AND a.effective_date IS NULL ORDER BY a.id"
    ).fetchall():
        if not _WHOLE.match(re.sub(r"\s+", " ", clause or "")):
            continue
        sentence = sentence_of(con, aid, clause)
        if (cond := read(con, sentence)) is None:
            continue
        # an emergency act is in force when approved: then the condition is met on the later of the two approvals
        emergency = con.execute(
            "SELECT 1 FROM act_units WHERE act_id = ? AND kind = 'emergency'", (aid,)
        ).fetchone() or re.search(r"emergency\s+measure", " ".join(_texts(con, aid)), re.I)
        if emergency and not signed:
            continue
        if cond.printed is None and not cond.held:
            cond.printed = _act_printed(con, aid)
        stats["described"] += [f"{_label(y, slug, str(ch))}: relating to {d} ({how})" for d, how in cond.described]
        base = (_day(signed), "the day the act was approved (an emergency measure)") if emergency else (_day(general), None)
        acts.append((aid, _label(y, slug, str(ch)), base, cond))
    dated: dict[int, dt.date] = {}
    settled: dict[int, tuple[dt.date, str]] = {}
    for _ in range(len(acts) + 1):  # a chain settles in order; what is left is a cycle, or waits on an unsettled act
        grew = False
        for aid, _label_, (general, base), cond in acts:
            if aid in settled:
                continue
            got = settle(cond, general, dated, *([base] if base else []))
            if not isinstance(got, str):
                settled[aid], dated[aid] = got, got[0]
                grew = True
        if not grew:
            break
    for aid, lab, (general, base), cond in acts:
        if aid not in settled:
            stats["acts_held"].append(f"{lab}: {settle(cond, general, dated)} | {cond.sentence[:200]}")
            continue
        day, how = settled[aid]
        note = act_note(cond, day, how)
        old = con.execute("SELECT effective_note FROM acts WHERE id = ?", (aid,)).fetchone()[0]
        con.execute(
            "UPDATE acts SET effective_date = ?, effective_uncertain = 0, effective_note = ? WHERE id = ?",
            (day.isoformat(), f"{note} {old}" if old else note, aid),
        )
        # a row the act's condition made wait, dated with the act: the act's note says why
        stats["rows_dated"] += con.execute(
            "UPDATE act_sections SET eff_date = ?, eff_uncertain = 0 WHERE act_id = ? AND eff_kind = 'conditional'"
            " AND eff_date IS NULL AND (eff_clause = (SELECT effective_clause FROM acts WHERE id = ?)"
            # or marked conditional by Council's table ("C"), on the act's condition (2007 ch. 226)
            " OR eff_clause LIKE 'Legislative Council''s Table of Sections Affected%')",
            (day.isoformat(), aid, aid),
        ).rowcount
        for n in cond.named:
            con.execute(
                "INSERT INTO act_conditions (act_id, sections, except_sections, measure_id, passed, clause, basis, in_force,"
                " in_force_note, condition_act_id) VALUES (?, NULL, '[]', NULL, 1, ?, ?, ?, ?, ?)",
                (aid, cond.sentence[:300], _evidence(n),
                 day.isoformat(), how, n.act_id),
            )  # fmt: skip
        stats["acts_met"].append(f"{lab}: {day} ({how}) | {', '.join(f'{n.bill} = {n.label}' for n in cond.named)}")
    # the rows that wait alone, on a bill
    done: set[int] = set()
    for aid, clause, lab, act_date, general in con.execute(
        "SELECT DISTINCT s.act_id, s.eff_clause, a.year || ',' || a.session_slug || ',' || a.chapter, a.effective_date,"
        " ss.general_effective_date FROM act_sections s JOIN acts a ON a.id = s.act_id"
        " LEFT JOIN sessions ss ON ss.slug = a.session_slug WHERE s.eff_kind = 'conditional' AND s.eff_clause IS NOT NULL"
        " AND s.eff_clause IS NOT a.effective_clause"
    ).fetchall():
        sentence = sentence_of(con, aid, clause)
        if _WHOLE.match(sentence):
            continue
        y, slug, ch = lab.split(",")
        label = _label(int(y), slug, ch)
        parts = subsections(sentence)
        conds = [(part, statutes, units, read(con, part, (slug, ch))) for part, statutes, units in parts]
        if all(c is None for *_, c in conds):
            continue
        stats["described"] += [f"{label}: relating to {d} ({how})" for *_, c in conds if c for d, how in c.described]
        if len(parts) > 1 and any(not st and not un for _, st, un, _ in conds):
            # a lettered clause is settled part by part only where every part names the changes it holds
            stats["rows_held"].append(f"{label}: a part of the clause names no statute or section of the act | {sentence[:200]}")
            continue
        # the rows that wait on this sentence: those holding it, and those holding one of its lettered parts as their
        # clause (2004 ch. 293 sec. 5 B), each settled once
        flat = re.sub(r"\s+", " ", sentence)
        waiting = [
            (rid, unit, sec, basis)
            for rid, unit, sec, basis, held in con.execute(
                "SELECT id, COALESCE(act_section, ''), section, basis, eff_clause FROM act_sections WHERE act_id = ?"
                " AND eff_kind = 'conditional' AND eff_clause IS NOT NULL"
                " AND eff_clause IS NOT (SELECT effective_clause FROM acts WHERE id = ?)",
                (aid, aid),
            )
            if rid not in done and (held == clause or re.sub(r"\s+", " ", held)[:80] in flat)
        ]
        if not waiting:
            continue
        done.update(r[0] for r in waiting)

        def mine(i: int, unit: str, sec: str | None) -> bool:
            """Whether a waiting change is part i's: the part that names its act section, else the one part naming its
            statute and no act section (two changes of one statute, 2021 ch. 265)."""
            if len(parts) == 1:
                return True
            by_unit = [j for j, (_, _, un, _) in enumerate(conds) if unit in un]
            if by_unit:
                return by_unit == [i]
            by_statute = [j for j, (_, st, un, _) in enumerate(conds) if sec in st and not un]
            return by_statute == [i]

        if len(parts) > 1:
            for rid, unit, sec, _b in waiting:
                if not any(mine(i, unit, sec) for i in range(len(parts))):
                    stats["rows_unmatched"].append(f"{label}: sec. {unit} {sec}: no one part of the clause names it")
        own = _day(act_date) and act_date != general
        base = (_day(act_date) or _day(general), "the act's date" if own else "the session's general effective date")
        for i, (part, _statutes, _units, cond) in enumerate(conds):
            if cond is None:
                continue
            if cond.failed and not cond.held:
                # the bill it waited on not becoming law: it did, so the change never took effect; left undated
                n = cond.named[0]
                note = f"condition failed: {n.bill} became law as {n.label}{f' (approved {words(n.approved)})' if n.approved else ''}: this change never took effect"
                for rid, _unit, sec, basis in waiting:
                    if mine(i, _unit, sec):
                        con.execute(
                            "UPDATE act_sections SET basis = ?, eff_uncertain = 0 WHERE id = ?",
                            (f"{basis}; {note}" if basis else note, rid),
                        )  # settled: it never took effect, so nothing about it is uncertain
                        stats.setdefault("rows_failed", []).append(f"{label}: sec. {_unit} {sec} | {part[:160]}")
                continue
            got = settle(cond, base[0], dated, base[1])
            if isinstance(got, str):
                stats["rows_held"].append(f"{label}: {got} | {part[:200]}")
                continue
            day, how = got
            note = row_note(cond, day, how)
            rows = [(rid, unit, basis) for rid, unit, sec, basis in waiting if mine(i, unit, sec)]
            if not rows and len(parts) > 1:
                continue  # a part whose rows another sentence holds settles them there
            for rid, _unit, basis in rows:
                con.execute(
                    "UPDATE act_sections SET eff_date = ?, eff_uncertain = 0, basis = ? WHERE id = ?",
                    (day.isoformat(), f"{basis}; {note}" if basis else note, rid),
                )
            for n in cond.named:
                con.execute(
                    "INSERT INTO act_conditions (act_id, sections, except_sections, measure_id, passed, clause, basis,"
                    " in_force, in_force_note, condition_act_id) VALUES (?, ?, '[]', NULL, 1, ?, ?, ?, ?, ?)",
                    (aid, json.dumps(sorted({u for _, u, _ in rows})), part[:300],
                     _evidence(n), day.isoformat(), how, n.act_id),
                )  # fmt: skip
            stats["rows_met"].append(f"{label}: {len(rows)} rows, {day} ({how}) | {part[:160]}")
    log(
        f"conditions on a bill: {len(stats['acts_met'])} acts met, {len(stats['acts_held'])} held;"
        f" {len(stats['rows_met'])} row conditions met, {len(stats['rows_held'])} held"
    )
    return stats
