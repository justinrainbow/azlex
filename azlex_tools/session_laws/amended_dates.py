"""Effective dates a later act moves: a session law whose own effective-date provision a later session law amends
("Laws 1995, chapter 250, section 20 is amended to read: Sec. 20. ... C. Sections 1, 4, 5, 8 and 14 are effective on
October 1, ~~1997~~ 1998"). The provision is read again as amended and the act's rows take the dates it then gives.

Each provision's amendments (the session-law change rows linked to it) are applied in the order they took effect, the
last in force winning; each one's own date is read from its act's provisions by the same date code, per act section.
An amendment is not applied, and none after it in that provision's chain, where:

- it has no text (a change Council's Affected Session Laws lists that no act section was read for);
- it names an earlier amendment ("as amended by Laws 1998, chapter 113, section 61") that was not applied before it;
- after it a row that had a date has none, a stated whole-act date falls to the general one, or a row's new date is
  not printed in the amended words (nor the day after one), or an OCR remnant is left beside a date (a loose year after
  a date, a date with no four-digit year);
- it takes effect after the date it moves (a postponement in force only once the old date had passed: 1996 ch. 76
  sec. 306 on 1995 ch. 132 sec. 12), a question of law left to a reviewer;
- the provision as enacted, read again here, does not give a row the date the index holds.

None of these is applied silently: each is listed in the build's validation. A provision on the tax years a section
applies to is left out.

Words struck in the amendment are dropped where the OCR marked them (``~~struck~~``) and where it did not: a token
whose first character is not 1 or 2 ("4996", "$996", "+997") before a month or a year; a year in a date's year slot out
of span, or followed by another year; a bare year or a garbled day ("30", "Jane-30") between "after" and a month.
"""

from __future__ import annotations

import datetime as dt
import re
import sqlite3
import zlib
from collections import defaultdict
from dataclasses import dataclass, field

from azlex_tools.session_laws import acts
from azlex_tools.session_laws.reviewed import BASIS as REVIEWED

DATING = ("effective_date", "conditional", "retroactivity", "emergency")
_HEAD = re.compile(r"effective|retroactiv", re.I)
_TO_READ = re.compile(r"is\s+(?:s\s+)?a[mn][ec]nded\s+to\s+read\s*:?", re.I)
_AS_AMENDED = re.compile(r"as\s+amended\s+by\s+(.*?)(?:,\s*is\s+(?:s\s+)?a[mn][ec]nded|$)", re.I | re.S)
_CITE = re.compile(r"Laws\s+(\d{4}),\s*(?:[a-z\- ]+?session,\s*)?chapter\s+(\d+),\s*section\s+(\d+)", re.I)
_MONTHS = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
_DATE = re.compile(rf"{_MONTHS}\s+\d{{1,2}},?\s+\d{{4}}", re.I)
_TAX_YEAR = re.compile(r"\btax(?:able)?\s+years?\b", re.I)
_SLOT = re.compile(rf"({_MONTHS}\s+\d{{1,2}}[,.]?\s*)([\d+$#]\d{{3}})(?![\d,])", re.I)
_ODD = re.compile(rf"(?<![\d$])([03-9+$#]\d{{3}})(?=[\s,.]*(?:{_MONTHS}\b|(?:1[89]|20)\d\d\b))", re.I)
_BARE = re.compile(rf"(?<=after\s)((?:1[89]|20)\d\d)(?=\s+{_MONTHS}\s+\d)", re.I)
_DAY_REMNANT = re.compile(rf"(?<=after\s)(\d{{1,2}}|(?!{_MONTHS}\b)[A-Za-z]{{3,9}}[-\s]?\d{{1,2}},?)(?=\s+{_MONTHS}\s+\d)", re.I)
_STRAY = re.compile(rf"{_MONTHS}\s+\d{{1,2}},?\s+\d{{4}}\.?\s+(?:1[89]|20)\d\d\b(?!\s*,?\s*{_MONTHS})", re.I)
_NO_YEAR = re.compile(rf"{_MONTHS}\s+\d{{1,2}},\s+\d{{1,3}}\b(?![\d,])", re.I)
_ARS = re.compile(r"\b\d{1,2}[A-Z]?-\d+(?:\.\d+)?")
_MACHINE_READ = re.compile(r"\beffective date read by [\w.+-]+")
_CLOSING = re.compile(r"\b(?:Approved|Filed)\b[^.]*", re.I)


def _flat(text: str) -> str:
    """The amended provision's words on one line, its section line and heading dropped, as a clause is kept."""
    return re.sub(r"\s+", " ", acts.strip_unit_prefix(text)[0]).strip()[:300]


def _day(v: str | None) -> dt.date | None:
    return dt.date.fromisoformat(v) if v else None


def _dating(u: acts.Unit) -> bool:
    return u.kind in DATING or bool(u.heading and _HEAD.search(u.heading))


def label(con: sqlite3.Connection, aid: int) -> str:
    """ "Laws 1996, ch. 76" or "Laws 1994, 9th S.S., ch. 2": the served form (azlex_mcp.store._act_label)."""
    y, ch, slug = con.execute("SELECT year, chapter, session_slug FROM acts WHERE id = ?", (aid,)).fetchone()
    ss = re.search(r"(\d+(?:st|nd|rd|th))-special", slug or "")
    return f"Laws {y}, {ss.group(1)} S.S., ch. {ch}" if ss else f"Laws {y}, ch. {ch}"


def units_of(con: sqlite3.Connection, aid: int) -> list[acts.Unit]:
    return [
        acts.Unit(number=n, kind=k, heading=h, path=p, text=zlib.decompress(b).decode("utf-8", "replace"))
        for n, k, h, p, b in con.execute(
            "SELECT number, kind, heading, path, body_z FROM act_units WHERE act_id = ? AND body_z IS NOT NULL ORDER BY id",
            (aid,),
        )
    ]


def unstrike(text: str, lo: int, hi: int) -> tuple[str, list[str]]:
    """The amended words with struck ones dropped (marked or not) and inserted ones kept; and the struck years caught."""
    caught: list[str] = []
    t = re.sub(r"~~.*?~~", "", text, flags=re.S)
    t = re.sub(r"\+\+(.*?)\+\+", r"\1", t, flags=re.S)

    def drop(m: re.Match) -> str:
        caught.append(m.group(1))
        return ""

    t = _ODD.sub(drop, t)
    t = _BARE.sub(drop, t)
    t = _DAY_REMNANT.sub(drop, t)

    def slot(m: re.Match) -> str:
        y = m.group(2)
        if not y.isdigit() or not (lo <= int(y) <= hi) or re.match(r"[\s,]*(1[89]\d\d|20\d\d)\b", t[m.end() :]):
            caught.append(y)
            return m.group(1)
        return m.group(0)

    return _SLOT.sub(slot, t), caught


def as_this_act(text: str, year: int, chapter: str) -> str:
    """The earlier act named by citation in its own amended words is "this act" ("as added by Laws 2002, chapter 161,
    section 3": "as added by section 3 of this act")."""
    cite = rf"Laws\s+{year},\s*(?:[a-z\- ]+?session,\s*)?chapter\s+{chapter}"
    text = re.sub(rf"{cite}[,|\s]+section\s+(\d+)\b", r"section \1 of this act", text, flags=re.I)
    return re.sub(rf"{cite}\b", "this act", text, flags=re.I)


def _printed(text: str) -> list[dt.date]:
    out = []
    for m in _DATE.finditer(_CLOSING.sub("", text)):
        try:
            out.append(dt.datetime.strptime(re.sub(r",?\s+", " ", m.group(0)), "%B %d %Y").date())
        except ValueError:
            continue
    return out


def _signature(text: str) -> set:
    """What a wording-only amendment leaves alone: each sentence's dates and the act sections and statutes it names."""
    out = set()
    for sent in re.split(r"(?<=\.)\s+(?=[A-Z(])", _CLOSING.sub("", text)):
        ds = tuple(sorted(_printed(sent)))
        if ds:
            sent = acts._AS_BY_SECTION.sub("", sent)
            out.add((ds, tuple(sorted(acts._act_section_numbers(sent))), tuple(sorted(_ARS.findall(sent)))))
    return out


# amendments in force only after the date they move, applied by the user's ruling of 2026-12-12 (decision (c)): Laws 1996,
# ch. 76, secs. 306 and 307 move Laws 1995, ch. 132, sec. 12 and Laws 1995, ch. 147, sec. 23 from January 1, 1997 to
# October 1, 1997, and ch. 76 itself takes effect that day. By the amended provision: year, session, chapter, section.
# Every other such amendment stays held for review.
LATE_RULED = {
    (1995, "42nd-legislature-1st-regular-session", "132", "12"),
    (1995, "42nd-legislature-1st-regular-session", "147", "23"),
}


# struck words the print does not mark, garbled, right before the inserted day in capitals ("from and after
# Beeember3+,1996 SEPTEMBER 30, 1997": Laws 1996, ch. 76, sec. 307)
_GARBLED_BEFORE_INSERT = re.compile(r"\b[A-Za-z]+[\w+]*,\s?\d{4}\s+(?=[A-Z]{3,9}\s\d{1,2},\s\d{4})")


def late_note(link: Link) -> str:
    """The note a ruled late amendment's act carries, served as the ``amended_late`` caveat."""
    assert link.late
    first, own = link.late
    by = link.label.split(", sec.")[0]
    return (
        f"{link.label} moved this act's day from {acts_words(first)} to {acts_words(own)}. {by} itself took effect"
        f" {acts_words(own)}, so read literally the move came after the first day had passed. The index serves the moved"
        " day."
    )


@dataclass
class Link:
    aid: int
    act_section: str | None
    label: str
    own_date: dt.date | None
    own_kind: str
    signed: str | None
    result: str = ""
    in_force: dt.date | None = None  # the day its act came into force, where its own date is a retroactive one
    made_retroactive: dt.date | None = None  # in force after the date it moves, in time only by its retroactivity
    late: tuple[dt.date, dt.date] | None = None  # ruled: in force (second) after the date it moves (first), applied


@dataclass
class Provision:
    """One effective-date provision of an earlier act and what its amendments do to the act's rows."""

    act_id: int
    number: str
    label: str
    status: str = ""
    links: list[Link] = field(default_factory=list)
    text: str = ""  # the provision as amended, where applied
    moved: list[tuple[int, str | None, dt.date | None, str | None, dt.date | None]] = field(default_factory=list)
    act_date: tuple[str, dt.date | None] | None = None  # the act's own date, where it moves
    held: list[tuple[int, str | None, dt.date | None, str | None, dt.date | None]] = field(default_factory=list)
    held_act: str = ""  # why the act's own date, which the amendment would move, is held
    clause: str = ""  # the act's clause as the amended provision gives it
    served: list[str] = field(default_factory=list)  # the amending acts the served history lists beside its rows
    read: dict[int, acts.Change] = field(default_factory=dict)  # each row as the amended provision dates it
    taken_out: set[dt.date] = field(default_factory=set)  # the printed dates the applied amendments take out
    released: dict[int, dt.date] = field(default_factory=dict)  # rows moved off a machine reading of a date taken out
    # the first amendment that could not be read in full, why, and the rows it would change: they keep the date the
    # provision gave before it, marked uncertain with a note (``unread_note``)
    unread: tuple[Link, str, list[int]] | None = None


class _Act:
    """An act's rows and the date code's reading of its provisions, as the build holds them."""

    def __init__(self, con: sqlite3.Connection, aid: int):
        self.con, self.aid = con, aid
        y, ch, signed, general, kind, date = con.execute(
            "SELECT a.year, a.chapter, a.signed_date, s.general_effective_date, a.effective_kind, a.effective_date"
            " FROM acts a LEFT JOIN sessions s ON s.slug = a.session_slug WHERE a.id = ?",
            (aid,),
        ).fetchone()
        self.year, self.chapter, self.signed, self.general = y, str(ch), _day(signed), _day(general)
        self.held = (kind, _day(date))
        self.units = units_of(con, aid)
        self.rows = con.execute(
            "SELECT id, COALESCE(act_section, ''), action, section, new_number, eff_kind, eff_date,"
            " CASE WHEN eff_kind = 'retroactive' THEN applies_from END, basis FROM act_sections"
            " WHERE act_id = ? AND target_kind = 'ars' AND action != 'mention' ORDER BY id",
            (aid,),
        ).fetchall()

    def read(self, number: str, text: str) -> tuple[list[tuple[str | None, dt.date | None]], tuple[str, dt.date | None]]:
        units = [
            acts.Unit(number=u.number, kind=u.kind, heading=u.heading, path=u.path, text=text if u.number == number else u.text)
            for u in self.units
        ]
        changes = [acts.Change(r[1], r[2], section=r[3], new_number=r[4]) for r in self.rows]
        eff = acts.parse_effective(units, self.general, self.signed, changes)
        self.last, self.last_clause = changes, eff.clause
        return [(c.eff_kind, c.eff_date) for c in changes], (eff.kind, eff.date)


_ORDINAL = {w: i for i, w in enumerate(
    "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth".split(), 1)}  # fmt: skip
_RETRO_TO = re.compile(
    rf"retroactive(?:ly)?\s+(?:to|as\s+of|from)\s+(?:(?:the\s+)?from\s+and\s+after\s+)?(?P<date>{_MONTHS}\s+\d{{1,2}},?\s+\d{{4}})",
    re.I,
)
_RETRO_TO_ACT = re.compile(
    r"\bthis\s+act\s+(?:is\s+effective|applies)\s+retroactive(?:ly)?\s+to\s+the\s+effective\s+date\s+of\s+Laws\s+(\d{4}),"
    r"\s*(?:(\w+)\s+special\s+session,\s*)?chapter\s+(\d+)\b",
    re.I,
)


def _session_cite(year: int, slug: str | None) -> str:
    """The words an act names a session law's session by: none for a regular session, "seventh special session," for
    the 7th special session of the year."""
    ss = re.search(r"(\d+)(?:st|nd|rd|th)-special", slug or "")
    if not ss:
        return r"\s*(?!\w+\s+special\s+session)"
    word = next(w for w, i in _ORDINAL.items() if i == int(ss.group(1)))
    return rf"\s*(?:{word}|{ss.group(1)}\w\w)\s+special\s+session,"


def _retro_for(units: list[acts.Unit], cite: str) -> dt.date | None:
    """The date a retroactivity provision of the amending act makes the session-law section it names (``cite``, a
    pattern) apply from: "Laws 2003, chapter 168, section 19, as amended by this act, applies retroactively to from and
    after July 1, 2004" (2004 ch. 323 sec. 17) gives 2004-07-02."""
    for u in units:
        if u.kind != "retroactivity" and not (u.heading and re.search(r"retroactiv", u.heading, re.I)):
            continue
        text = re.sub(r"\s+", " ", _CLOSING.sub("", u.text))
        for sent in re.split(r"(?<=\.)\s+(?=[A-Z(])", text):
            if not re.search(cite, sent, re.I) or not (m := _RETRO_TO.search(sent)):
                continue
            try:
                d = dt.datetime.strptime(re.sub(r",?\s+", " ", m.group("date")), "%B %d %Y").date()
            except ValueError:
                continue
            return d + dt.timedelta(days=1) if re.search(r"from\s+and\s+after", m.group(0), re.I) else d
    return None


def _own_date(
    con: sqlite3.Connection, aid: int, act_section: str, target: tuple[int, str | None, str, str] | None = None
) -> tuple[dt.date | None, str, dt.date | None]:
    """The date an amending act section takes effect, and the day it came into force. The date is its act's provisions
    read for it; else a retroactivity provision naming the section it amends (``target``: year, session slug, chapter,
    section); else the act's retroactive date, or the date of the act it is made retroactive to ("This act is effective
    retroactively to the effective date of Laws 1998, third special session, chapter 1", 1998 ch. 164 sec. 47); else
    the act's date. An amendment its own act makes retroactive to on or before the date it changes counts as in time,
    whenever it came into force: the legislature says so in terms."""
    signed, general, act_date, applies = con.execute(
        "SELECT a.signed_date, s.general_effective_date, a.effective_date, a.applies_from FROM acts a"
        " LEFT JOIN sessions s ON s.slug = a.session_slug WHERE a.id = ?",
        (aid,),
    ).fetchone()
    units = units_of(con, aid)
    c = acts.Change(act_section, "amend", target_kind="session_law")
    acts.parse_effective([u for u in units if _dating(u)], _day(general), _day(signed), [c])
    in_force = c.eff_date if c.eff_date and c.eff_kind in ("stated", "emergency", "general") else _day(act_date)
    if c.eff_date:
        return c.eff_date, c.eff_kind or "stated", in_force
    if target:
        y, slug, ch, sec = target
        cite = rf"\bLaws\s+{y},{_session_cite(y, slug)}\s*chapter\s+{ch},\s*section\s+{sec}\b"
        if d := _retro_for(units, cite):
            return d, "retroactive", in_force
    if applies:
        return _day(applies), "retroactive", in_force
    for u in units:
        if u.kind == "retroactivity" and (m := _RETRO_TO_ACT.search(re.sub(r"\s+", " ", u.text))):
            y, word, ch = int(m.group(1)), (m.group(2) or "").lower(), m.group(3)
            n = _ORDINAL.get(word)
            slug_like = (
                f"%-{n}{'st' if n == 1 else 'nd' if n == 2 else 'rd' if n == 3 else 'th'}-special-session" if n else "%regular%"
            )
            got = con.execute(
                "SELECT effective_date FROM acts WHERE year = ? AND chapter = ? AND session_slug LIKE ?", (y, ch, slug_like)
            ).fetchone()
            if got and got[0]:
                return _day(got[0]), "retroactive", in_force
    return _day(act_date), "act", in_force


def read_provision(con: sqlite3.Connection, aid: int, number: str, amends: list[tuple[int, str | None]]) -> Provision | None:
    act = _Act(con, aid)
    enacted = next((u for u in act.units if u.number == number), None)
    if enacted is None or not _dating(enacted):
        return None
    p = Provision(aid, number, f"{label(con, aid)}, sec. {number}")
    if _TAX_YEAR.search(enacted.text):
        p.status = "tax years: left out"
        return p
    slug = con.execute("SELECT session_slug FROM acts WHERE id = ?", (aid,)).fetchone()[0]
    for a, s in amends:
        own, kind, in_force = _own_date(con, a, s, (act.year, slug, act.chapter, number)) if s else (None, "", None)
        signed = con.execute("SELECT signed_date FROM acts WHERE id = ?", (a,)).fetchone()[0]
        p.links.append(Link(a, s, f"{label(con, a)}, sec. {s or '?'}", own, kind, signed, in_force=in_force))
    p.links.sort(key=lambda x: (x.own_date or dt.date.max, x.signed or "9999", x.label))
    before_rows, before_act = act.read(number, enacted.text)
    # a row moves only where the index holds the date the provision as enacted gives it: one another source dated (a
    # review, a second reading of the clause, Council's table) is held
    held_rows = {r[0] for r, (k, d) in zip(act.rows, before_rows) if (k, d) != (r[5], _day(r[6]) or _day(r[7]))}
    held_rows |= {r[0] for r in act.rows if r[8] and REVIEWED in r[8]}  # a reviewer's row is never moved
    current = enacted.text
    applied: list[Link] = []
    broken = False
    for link in p.links:
        if broken:
            link.result = "after an amendment not applied: not applied"
            continue
        body = next((u.text for u in units_of(con, link.aid) if u.number == link.act_section), "") if link.act_section else ""
        m = _TO_READ.search(body)
        if not m:
            link.result = "no text: not applied"
            broken = True
            continue
        cited = {(int(y), c, s) for y, c, s in _CITE.findall(" ".join(_AS_AMENDED.findall(body[: m.start()])))}
        cited.discard((act.year, act.chapter, number))
        have = {
            (*con.execute("SELECT year, chapter FROM acts WHERE id = ?", (x.aid,)).fetchone(), x.act_section) for x in applied
        }
        have = {(y, str(c), s) for y, c, s in have}
        if cited - have:
            link.result = f"names an amendment not applied before it ({', '.join(f'Laws {y}, ch. {c}, sec. {s}' for y, c, s in sorted(cited - have))}): not applied"
            broken = True
            continue
        hi = (link.own_date.year if link.own_date else act.year) + 25
        new, _ = unstrike(body[m.end() :], act.year - 5, hi)
        new = as_this_act(new, act.year, act.chapter)
        old = as_this_act(current, act.year, act.chapter)
        if _signature(new) == _signature(old):
            link.result = "wording only"
            applied.append(link)
            continue
        rows_b, act_b = act.read(number, old)
        rows_a, act_a = act.read(number, new)
        printed = {d + dt.timedelta(days=k) for d in _printed(new) for k in (0, 1)}
        lost = sum(1 for b, a in zip(rows_b, rows_a) if b[1] and not a[1])
        if act_b[0] != "general" and act_a[0] == "general":
            lost += 1
        unprinted = sum(1 for b, a in zip(rows_b, rows_a) if a != b and a[1] not in printed)
        if act_a != act_b and act_a[1] not in printed:
            unprinted += 1
        odd = _STRAY.search(new) or _NO_YEAR.search(new)
        if odd or lost or unprinted:
            link.result = "unsettled: " + (
                f"OCR remnant {odd.group(0)!r}" if odd else "a row left with no date" if lost else "a date the words do not print"
            )
            if p.unread is None:
                why = (
                    f'the scanned text of it is garbled ("{_flat(odd.group(0))[:60]}")'
                    if odd
                    else "it leaves another change of the act with no date that can be read"
                    if lost
                    else "the date it gives could not be read from its words"
                )
                touched = [r[0] for r, b, a in zip(act.rows, rows_b, rows_a) if a != b and not (r[8] and REVIEWED in r[8])]
                p.unread = (link, why, touched)
            broken = True
            continue
        # the first day the amendment takes away, after the act was signed: a printed date it takes out ("from and
        # after June 30, 2004": July 1), or the general date of a row it gives a date the words print (a statute it
        # adds to a list). In force only after it, it comes too late, unless its own act makes it retroactive to it
        gone = sorted(set(_printed(old)) - set(_printed(new)))
        firsts = [d + dt.timedelta(days=1) for d in gone if not act.signed or d > act.signed + dt.timedelta(days=3)]
        for r, b, a in zip(act.rows, rows_b, rows_a):
            if a != b and b[0] in (None, "general"):  # the date the index holds for it, else the act's general date
                held_d = _day(r[6]) or _day(r[7]) or (act_b[1] if act_b[0] == "general" else None)
                if held_d:
                    firsts.append(held_d)
        if act_a != act_b and act_b[0] == "general" and act_b[1]:
            firsts.append(act_b[1])
        first = min(firsts) if firsts else None
        if first and link.own_date and link.own_date > first:
            if (act.year, slug, str(act.chapter), number) not in LATE_RULED:
                link.result = f"in force {link.own_date}, after the date it moves ({first}): held for review"
                broken = True
                continue
            link.late = (first, link.own_date)  # ruled: the move governs, with a note that it came late
        if first and link.own_kind == "retroactive" and link.in_force and link.in_force > first:
            link.made_retroactive = link.own_date
        link.result = "applied"
        applied.append(link)
        # what it takes out: dates the earlier text printed, and dates its own struck words print ("June 30, 1987
        # 1988", where the scan of the earlier text lost the year)
        struck = set(_printed(body[m.end() :])) - set(_printed(new))
        p.taken_out |= {d + dt.timedelta(days=k) for d in set(gone) | struck for k in (0, 1)}
        current = new
    if broken and not any(x.result == "applied" for x in p.links):
        p.status = next(x.result for x in p.links if x.result not in ("applied", "wording only"))
        return p
    if broken:
        p.status = "held: " + next(x.result for x in p.links if x.result not in ("applied", "wording only"))
        return p
    if current == enacted.text:
        p.status = "no row moves"
        return p
    rows_a, act_a = act.read(number, current)
    p.text = current
    p.read = {r[0]: c for r, c in zip(act.rows, act.last)}
    p.clause = act.last_clause or ""
    if act_a != before_act:
        if before_act == act.held:
            p.act_date = act_a
        else:
            p.held_act = f"the act's date {act.held[1]} is not the one its provisions give ({before_act[1]})"
    for r, b, a in zip(act.rows, before_rows, rows_a):
        if a != b:
            # a row whose date is a machine reading of the clause the amendment changes, the date it takes out, moves
            # with it (1985 ch. 313 sec. 7: "June 30, 1987" read by two vision models, which Laws 1987 moves to 1988)
            held = r[0] in held_rows
            if held and r[8] and REVIEWED not in r[8] and _MACHINE_READ.search(r[8]) and _day(r[6]) in p.taken_out:
                held = False
                p.released[r[0]] = _day(r[6])  # type: ignore[assignment]
            (p.held if held else p.moved).append((r[0], a[0], a[1], b[0], b[1]))
    p.status = "moves" if p.moved or p.act_date else "held: rows dated from another source" if p.held else "no row moves"
    if p.status == "moves":
        # the note counts the served list's acts and names the last applied: it must be the last listed (a provision
        # the history lists none for, not headed an effective-date unit, takes a note without a count)
        p.served = served_list(con, aid, number)
        last = [x for x in p.links if x.result == "applied"][-1].label
        if p.served and not last.startswith(p.served[-1] + ","):
            p.status = f"held: the last amendment applied ({last}) is not the last the history lists ({p.served[-1:] or 'none'})"
            p.moved, p.act_date = [], None
    return p


def served_list(con: sqlite3.Connection, aid: int, number: str) -> list[str]:
    """The later acts that amended the provision, as the served history lists them beside a row
    (``effective_date_amended_by``, azlex_mcp.store._effective_date_amended_by): every act, by year and chapter."""
    y, slug, ch = con.execute("SELECT year, session_slug, chapter FROM acts WHERE id = ?", (aid,)).fetchone()
    sp = re.match(r"\d+\w\w-legislature-(\d+)\w\w-special-session", slug or "")
    session = f"special-{sp.group(1)}" if sp else "regular"
    rows = con.execute(
        "SELECT DISTINCT b.id, b.year, b.chapter FROM act_units u"
        " JOIN act_sections s ON s.target_section = u.number AND s.action != 'repeal'"
        " AND (s.target_act_id = u.act_id OR s.target_act_id IS NULL AND s.target_year = ? AND s.target_session = ?"
        " AND s.target_chapter = ?)"
        " JOIN acts b ON b.id = s.act_id"
        " WHERE u.act_id = ? AND u.number = ? AND u.kind = 'effective_date' AND b.id != u.act_id AND b.year >= ?"
        " ORDER BY b.year, b.chapter",
        (y, session, ch, aid, number, y),
    ).fetchall()
    return list(dict.fromkeys(label(con, r[0]) for r in rows))


def amended_by(p: Provision) -> str:
    """ "Laws 2001, ch. 185, sec. 2" or, where the served history lists more than one amending act, "Laws 2001, ch. 185,
    sec. 2, the last of 7 amendments": the count is the served list's."""
    applied = [x for x in p.links if x.result == "applied"]
    last = applied[-1].label
    if applied[-1].made_retroactive:
        last += f", made retroactive to {applied[-1].made_retroactive.isoformat()}"
    return last if len(p.served) <= 1 else f"{last}, the last of {len(p.served)} amendments"


def note(p: Provision, c: acts.Change | None = None, machine_read: dt.date | None = None) -> str:
    """A moved row's date note, in the form ``date_note_last`` keeps at the end of the basis: the subsection the
    amended provision's reading names, where it names one, and the amendment ("effective date from sec. 20 C of this
    act (as amended by Laws 2001, ch. 185, sec. 2, the last of 5 amendments)"); and, for a row that held a machine
    reading of the date the amendment takes out, that date (", which takes out the date read by machines, 1987-07-01")."""
    own = next((n for n in (c.basis or "").split("; ") if _DATE_NOTE.fullmatch(n)), "") if c else ""
    by = amended_by(p) + (f", which takes out the date read by machines, {machine_read.isoformat()}" if machine_read else "")
    if own.endswith(")"):  # "... of this act (the remainder of the act)"
        return f"{own[:-1]}, as amended by {by})"
    return f"{own or f'effective date from sec. {p.number} of this act'} (as amended by {by})"


_DATE_NOTE = re.compile(r"effective date from sec\. [^;]*? of this act(?: \([^)]*\))?")
_OLD_DATE_NOTES = (_DATE_NOTE, re.compile(r"effective date computed from [^;]*"))


def _printed_move(con: sqlite3.Connection, aid: int, number: str, p: Provision) -> tuple[dt.date, dt.date] | None:
    """For a provision whose amendments were applied but moved no row: where it prints one date as enacted and one other
    as amended, the act's day as held (that date, or the day after for "from and after") and the day the amended words
    give the same way; else None."""
    enacted = next((u.text for u in units_of(con, aid) if u.number == number), "")
    y, ch, held = con.execute("SELECT year, chapter, effective_date FROM acts WHERE id = ?", (aid,)).fetchone()
    before = set(_printed(as_this_act(enacted, y, str(ch))))
    after = set(_printed(as_this_act(p.text, y, str(ch))))
    if len(before) != 1 or len(after) != 1 or before == after or not (h := _day(held)):
        return None
    (b,), (a,) = before, after
    shift = h - b
    if shift not in (dt.timedelta(0), dt.timedelta(1)):
        return None
    return h, a + shift


def unread_note(p: Provision) -> str:
    """The note on a row an amendment of its dating provision would change, where the amendment could not be read in
    full: the row keeps the date the provision gave before it, marked uncertain."""
    link, why, _ = p.unread  # type: ignore[misc]
    return (
        f"{link.label} amended the section that dates this change ({p.label}), but the amendment could not be read in"
        f" full: {why}. The date shown is the one that section gave before the amendment, and may not be the date this"
        " change took effect."
    )


# the note above as the basis holds it (azlex_mcp.store serves it as an effective_uncertain caveat)
UNREAD_NOTE = re.compile(
    r"Laws \d{4}, [^;]*? amended the section that dates this change \([^)]*\), but the amendment could not be read in"
    r" full: [^;]*? The date shown is the one that section gave before the amendment, and may not be the date this"
    r" change took effect\."
)


def with_note(basis: str | None, text: str) -> str:
    """The basis with its date notes (the provision's own, a computed one) replaced by ``text``: a row has one."""
    notes = [n for n in (basis or "").split("; ") if n and not any(x.fullmatch(n) for x in _OLD_DATE_NOTES)]
    return "; ".join([*notes, text])


# rows a later act dates by a unit of its own that the build does not read: (session, chapter, the act sections), the
# act that dates them, and the date it gives. None now: cross_act reads "Laws 1990, chapter 321, sections 1 through 12,
# 14 and 15 are effective on the effective date of this act" (1990 5th S.S. ch. 1 sec. 7 A)
KNOWN_WRONG: tuple[tuple[str, str, set[str], str, str], ...] = ()


# a later act dating an earlier act's sections by its own words, not by amending the earlier act's dating section:
# "Laws 1990, chapter 321, sections 1 through 12, 14 and 15 are effective on the effective date of this act" (1990 5th
# S.S. ch. 1 sec. 7 A); "Laws 1992, chapter 187, section 1, is effective retroactively to May 1, 1992" (1992 ch. 339
# sec. 3). One on tax years ("... and apply retroactively to taxable years beginning ...", 1993 ch. 106 sec. 7) is left
# out, as the amended provisions on tax years are
_CROSS = re.compile(
    rf"\bLaws\s+(\d{{4}}),\s*(?:([a-z]+)\s+special\s+session,\s*)?chapter\s+(\d+),\s*sections?\s+"
    rf"((?:[\dIl|]+(?:\s*(?:,|and|through)\s*)*)+?),?\s+(?:is|are)\s+effective\s+"
    rf"(on\s+the\s+effective\s+date\s+of\s+this\s+act|retroactively\s+to\s+(?:from\s+and\s+after\s+)?{_MONTHS}\s+\d{{1,2}},?\s+\d{{4}}"
    rf"|from\s+and\s+after\s+{_MONTHS}\s+\d{{1,2}},?\s+\d{{4}}|on\s+{_MONTHS}\s+\d{{1,2}},?\s+\d{{4}})",
    re.I,
)


_WAITS = re.compile(r"\b(?:only\s+if|unless|until|subject\s+to)\b", re.I)


def _numbers(listed: str) -> set[str]:
    out: set[str] = set()
    for a, b in re.findall(r"(\d+)(?:\s*through\s*(\d+))?", re.sub(r"(?<![\w])[Il|](?![\w])", "1", listed)):
        out |= {str(n) for n in range(int(a), int(b) + 1)} if b and 0 < int(b) - int(a) < 600 else {a}
    return out


def _when(said: str) -> dt.date:
    m = _DATE.search(said)
    assert m
    d = dt.datetime.strptime(re.sub(r",?\s+", " ", m.group(0)), "%B %d %Y").date()
    return d + dt.timedelta(days=1) if re.search(r"from\s+and\s+after", said, re.I) else d


def cross_act(con: sqlite3.Connection) -> list[str]:
    """Rows a later act dates by a unit of its own (``_CROSS``): on that act's own effective date, a date it prints, or
    retroactively to a day before the row's own first day in force (``applies_from``). A reviewer's row is never moved;
    a named chapter the index does not hold once, or a dating act with no date of its own, is listed."""
    out = []
    for aid, year, slug, own in con.execute(
        "SELECT id, year, session_slug, effective_date FROM acts WHERE kind = 'act' ORDER BY id"
    ).fetchall():
        for u in units_of(con, aid):
            if not _dating(u):
                continue
            flat = re.sub(r"\s+", " ", u.text)
            for m in _CROSS.finditer(flat):
                sentence = flat[m.start() : (flat.find(".", m.end()) + 1) or len(flat)]
                if _TAX_YEAR.search(sentence):
                    continue
                letter = re.search(r"\b([A-Z])\.\s+$", flat[max(0, m.start() - 4) : m.start()])
                where = f"sec. {u.number}{' ' + letter.group(1) if letter else ''} of {label(con, aid)}"
                if _WAITS.search(sentence):
                    # "... are effective from and after June 30, 2009 only if before July 1, 2009 the legislature
                    # appropriates ..." (2009 ch. 34 sec. 20): a condition, for a reading
                    out.append(f"{where}: dates by a condition; not applied | {sentence[:200]}")
                    continue
                ss = m.group(2)
                found = con.execute(
                    "SELECT id, effective_date FROM acts WHERE kind = 'act' AND year = ? AND chapter = ? AND session_slug LIKE ?",
                    (int(m.group(1)), m.group(3), f"%-{_ordinal_word(ss)}-special-session" if ss else "%-regular-session"),
                ).fetchall()
                if len(found) != 1:
                    out.append(f"{where}: Laws {m.group(1)}, ch. {m.group(3)} is not one chapter in the index; not applied")
                    continue
                tid, start = found[0]
                sections = _numbers(m.group(4))
                how = m.group(5)
                rows = con.execute(
                    "SELECT id, act_section, basis, eff_date FROM act_sections WHERE act_id = ? AND target_kind = 'ars'"
                    " AND action != 'mention'",
                    (tid,),
                ).fetchall()
                rows = [r for r in rows if r[1] in sections]
                begins = _day(start)
                if how.lower().startswith("on the effective date"):
                    if not (mine := _day(own)):
                        out.append(f"{where}: the act has no date of its own; not applied")
                        continue
                    day, retro = mine, False
                else:
                    day = _when(how)
                    retro = how.lower().startswith("retroactively") and begins is not None and day < begins
                moved = []
                for rid, unit, basis, held in rows:
                    if basis and REVIEWED in basis:
                        out.append(f"{where}: row {rid} (sec. {unit}) reviewed against the page; not moved")
                        continue
                    was = _day(held) or begins
                    if not retro and was and (mine := _day(own)) and mine > was and day > was:
                        # a postponement in force only once the old date had passed (2026 ch. 130 sec. 10 on 2022 ch.
                        # 311 sec. 5, in force 2025-07-01): a question of law, as for an amended provision
                        out.append(
                            f"{where}: row {rid} (sec. {unit}) in force {was} before {label(con, aid)} took effect"
                            f" ({mine}); not moved to {day}"
                        )
                        continue
                    if retro:
                        text = f"applies from {acts_words(day)}, by {where}, which makes it retroactive"
                        con.execute(
                            "UPDATE act_sections SET applies_from = ?, basis = ? WHERE id = ?",
                            (day.isoformat(), f"{basis}; {text}" if basis else text, rid),
                        )
                    else:
                        text = f"effective date from {where}, which dates these sections of this act"
                        # words that date these sections by name settle them: the note that the act's own dating
                        # section was amended in words not read in full goes (Laws 1995, ch. 1, sec. 11 on 1994, 9th
                        # S.S., ch. 2, secs. 11 and 12)
                        kept = "; ".join(n for n in (basis or "").split("; ") if n and not UNREAD_NOTE.fullmatch(n))
                        con.execute(
                            "UPDATE act_sections SET eff_kind = 'stated', eff_date = ?, eff_clause = ?, eff_uncertain = 0,"
                            " basis = ? WHERE id = ?",
                            (day.isoformat(), sentence[:300], with_note(kept, text), rid),
                        )
                    moved.append(unit)
                if not moved:
                    if not rows:
                        out.append(f"{where}: no change of {label(con, tid)} it names is in the index | {sentence[:200]}")
                    continue
                out.append(
                    f"{where} dates {label(con, tid)} sec. {', '.join(sorted(set(moved), key=lambda x: (len(x), x)))}:"
                    f" {'applies from' if retro else 'in force'} {day.isoformat()} ({len(moved)} rows) | {sentence[:200]}"
                )
    return out


def _ordinal_word(word: str) -> str:
    n = _ORDINAL.get(word.lower())
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}" if n else word


def acts_words(d: dt.date) -> str:
    return f"{d.strftime('%B')} {d.day}, {d.year}"


def known_wrong(con: sqlite3.Connection) -> list[str]:
    """The rows ``KNOWN_WRONG`` names, as the index holds them, for the validation report."""
    out = []
    for slug, chapter, sections, by, date in KNOWN_WRONG:
        for rid, unit, action, section, kind, held in con.execute(
            "SELECT s.id, s.act_section, s.action, s.section, COALESCE(s.eff_kind, a.effective_kind),"
            " COALESCE(s.eff_date, a.effective_date) FROM act_sections s JOIN acts a ON a.id = s.act_id"
            " WHERE a.session_slug = ? AND a.chapter = ? AND s.target_kind = 'ars' AND s.action != 'mention' ORDER BY s.id",
            (slug, chapter),
        ):
            if unit in sections and held != date:
                out.append(
                    f"{label(con, aid_of(con, rid))}: row {rid} (sec. {unit} {action} {section}) holds {kind} {held}; {by} gives {date}"
                )
    return out


def aid_of(con: sqlite3.Connection, rid: int) -> int:
    return con.execute("SELECT act_id FROM act_sections WHERE id = ?", (rid,)).fetchone()[0]


def apply(con: sqlite3.Connection, log=print) -> dict:
    """Read every amended effective-date provision again as amended and move the rows it then dates. The provisions
    applied are kept in a TEMP table (``amended_units``) for the review step, which dates rows it adds from the same
    words."""
    links: dict[tuple[int, str], list[tuple[int, str | None]]] = defaultdict(list)
    for aid, s, taid, tsec in con.execute(
        "SELECT act_id, act_section, target_act_id, target_section FROM act_sections"
        " WHERE target_kind = 'session_law' AND action = 'amend' AND target_act_id IS NOT NULL AND target_section IS NOT NULL"
        " ORDER BY id"
    ).fetchall():
        links[(taid, tsec)].append((aid, s))
    con.execute("CREATE TEMP TABLE IF NOT EXISTS amended_units (act_id INTEGER, number TEXT, text TEXT, amended_by TEXT)")
    stats: dict = {
        "provisions": 0,
        "moved": 0,
        "rows": 0,
        "act_rows": 0,
        "acts_redated": 0,
        "held": [],
        "held_rows": [],
        "not_applied": [],
        "left_out": 0,
    }
    for (taid, tsec), amends in links.items():
        p = read_provision(con, taid, tsec, amends)
        if p is None:
            continue
        stats["provisions"] += 1
        for rid, kind, date, _, _ in p.held:
            # each row held for its date's source, with the date the amendment would give it, for a person to settle
            sid, action, section, k0, d0, basis = con.execute(
                "SELECT act_section, action, section, eff_kind, eff_date, basis FROM act_sections WHERE id = ?", (rid,)
            ).fetchone()
            stats["held_rows"].append(
                f"{p.label}: row {rid} (sec. {sid} {action} {section or ''}): held at {k0 or 'act'} {d0 or ''}"
                f" [{basis or 'no basis'}]; the amendment would give {kind or 'act'} {date or ''}"
            )
        if p.status == "tax years: left out":
            stats["left_out"] += 1
            continue
        if p.status.startswith("held") or "held for review" in p.status:
            stats["held"].append(f"{p.label}: {p.status}" + (f" ({len(p.held)} rows)" if p.held else ""))
            continue
        if p.status not in ("moves", "no row moves"):
            stats["not_applied"].append(f"{p.label}: {p.status}")
            if p.status.startswith("unsettled") and p.unread:
                text = unread_note(p)
                for rid in p.unread[2]:
                    basis = con.execute("SELECT basis FROM act_sections WHERE id = ?", (rid,)).fetchone()[0]
                    kept = [n for n in (basis or "").split("; ") if n and not UNREAD_NOTE.fullmatch(n)]
                    con.execute(
                        "UPDATE act_sections SET eff_uncertain = 1, basis = ? WHERE id = ?", ("; ".join([*kept, text]), rid)
                    )
                stats["unread"] = stats.get("unread", 0) + len(p.unread[2])
                stats["unread_provisions"] = stats.get("unread_provisions", 0) + 1
            continue
        applied = [x for x in p.links if x.result == "applied"]
        late = [x for x in applied if x.late]
        moved_print = None if late or p.status != "no row moves" or not applied else _printed_move(con, taid, tsec, p)
        if p.status == "no row moves" and (late or moved_print):
            # an act whose condition on another bill was met, dated by the day its clause printed, whose clause a later
            # act amended: the act takes the day the clause prints as amended. In time (Laws 1998, ch. 270, sec. 31,
            # moved by Laws 1999, ch. 316, sec. 10 before its first day), or late by a ruling (Laws 1995, ch. 147,
            # sec. 23, on S.B. 1364), with a note that it came late
            first, own = late[-1].late if late else moved_print  # type: ignore[misc]
            by_link = late[-1] if late else applied[-1]
            row = con.execute("SELECT effective_kind, effective_date, effective_note FROM acts WHERE id = ?", (taid,)).fetchone()
            was = f"In force {acts_words(first)}, the date the act prints:"
            if row and row[0] == "conditional" and row[1] == first.isoformat() and (row[2] or "").startswith(was):
                new = f"In force {acts_words(own)}, the date the act prints as amended by {by_link.label}:" + row[2][len(was) :]
                # the clause as amended, as ch. 132's is served
                clause = _GARBLED_BEFORE_INSERT.sub("", unstrike(p.clause or _flat(p.text), first.year, own.year)[0])
                con.execute(
                    "UPDATE acts SET effective_date = ?, effective_clause = ?, effective_note = ? WHERE id = ?",
                    (own.isoformat(), clause, "; ".join([new, *([late_note(late[-1])] if late else [])]), taid),
                )
                # the condition the act waited on, met: in force on the moved day, by the clause as amended
                if con.execute("SELECT 1 FROM sqlite_master WHERE name = 'act_conditions'").fetchone():
                    con.execute(
                        "UPDATE act_conditions SET in_force = ?, clause = ?, in_force_note = ? WHERE act_id = ? AND in_force = ?"
                        " AND in_force_note = 'the date the act prints'",
                        (
                            own.isoformat(),
                            clause,
                            f"the date the act prints as amended by {by_link.label}",
                            taid,
                            first.isoformat(),
                        ),
                    )
                stats.setdefault("late_ruled" if late else "printed_day_moved", []).append(
                    f"{p.label}: {own} (a condition met, the printed day moved)"
                )
                stats["acts_redated"] += 1
            continue
        if p.status != "moves":
            continue
        stats["moved"] += 1
        if p.held or p.held_act:
            stats["held"].append(
                f"{p.label}: {len(p.held)} rows dated from another source held" + (f"; {p.held_act}" if p.held_act else "")
            )
        con.execute("INSERT INTO amended_units VALUES (?, ?, ?, ?)", (taid, tsec, p.text, amended_by(p)))
        for rid, kind, date, _, _ in p.moved:
            c = p.read.get(rid)
            basis = con.execute("SELECT basis FROM act_sections WHERE id = ?", (rid,)).fetchone()[0]
            con.execute(
                "UPDATE act_sections SET eff_kind = ?, eff_date = ?, eff_clause = ?, eff_uncertain = ?, basis = ? WHERE id = ?",
                (
                    kind,
                    date.isoformat() if date else None,
                    (c.eff_clause if c and c.eff_clause else _flat(p.text)),
                    int(bool(c and c.eff_uncertain)),
                    with_note(basis, note(p, c, p.released.get(rid))),
                    rid,
                ),
            )
            stats["rows"] += 1
        if p.act_date:
            kind, date = p.act_date
            text = note(p)
            late = [late_note(x) for x in p.links if x.result == "applied" and x.late]
            if late:
                stats.setdefault("late_ruled", []).append(f"{p.label}: {date}")
            con.execute(
                "UPDATE acts SET effective_kind = ?, effective_date = ?, effective_clause = ?, effective_note ="
                " CASE WHEN effective_note IS NULL OR effective_note = '' THEN ? ELSE effective_note || '; ' || ? END"
                " WHERE id = ?",
                (
                    kind,
                    date.isoformat() if date else None,
                    p.clause or _flat(p.text),
                    "; ".join([text, *late]),
                    "; ".join([text, *late]),
                    taid,
                ),
            )
            # the rows that take the act's date move with it
            moved_ids = {m[0] for m in p.moved}
            for rid, basis in con.execute(
                "SELECT id, basis FROM act_sections WHERE act_id = ? AND target_kind = 'ars' AND action != 'mention'"
                " AND (eff_kind IS NULL OR eff_kind = '')",
                (taid,),
            ).fetchall():
                if rid not in moved_ids:
                    con.execute("UPDATE act_sections SET basis = ? WHERE id = ?", (with_note(basis, text), rid))
                    stats["act_rows"] += 1
            stats["acts_redated"] += 1
    log(
        f"amended effective dates: {stats['provisions']} provisions, {stats['moved']} moved ({stats['rows']} rows,"
        f" {stats['acts_redated']} acts' dates, {stats['act_rows']} rows taking them), {len(stats['held'])} held for review,"
        f" {len(stats['not_applied'])} not applied, {stats['left_out']} on tax years left out"
    )
    stats["cross_act"] = cross_act(con)
    stats["known_wrong"] = known_wrong(con)
    return stats
