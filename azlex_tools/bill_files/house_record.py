"""The House's record of a bill (1971 on, the first page of each House-collection bill file), read from two vision
models' readings of the page (GLM-OCR and DeepSeek-OCR-2), each fact settled by the two readers or by the index.

The form::

    House Bill 301   Introduced by ...
    First Reading 2-16-71            Second Reading 2-17-71
    Referred to Committees on | Date reported | Recommendations
    Rules ............ 3/24   c.p.
    Health & Welfare . 3/19   amend do pass
    Rules Report 3/24   Committee of Whole House 3/24 amend do pass   Enrolling & Engrossing Report 3/24
    Third Reading 3/24 passed 55 Ayes 0 Nays 5 Not voting
    Senate Action 5/7 passed amended 29 Ayes 0 Nays 1 Not voting ... Final Passage 57 ayes 0 nays 3 nv
    Governor's Action 5/10 Signed        Chapter No. 153

Its entries are handwritten. A reader often takes a date's slash for a digit ("5710" for 5/10, "517" for 5/7) or
drops it ("513"): a run of three or four digits gives every month/day it can be (``date_candidates``), each with how it
was read, and the facts are compared as sets.

A fact is accepted (``settle``) when

* the two readers give the same value ("glm+deepseek"), or
* one reader's value is the index's ("glm+acts", "deepseek+floor_votes"): the chapter and signed date against
  ``acts``, the House's third reading and final passage and the Senate's third reading against ``floor_votes``.

Anything else stays uncertain, both readings quoted. Dates must fall within the session (the Governor's within 15 days
after it: he has ten days, Sundays excepted, after adjournment).
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import html
import re
import sqlite3
from collections.abc import Mapping
from pathlib import Path

# the readers that read a page into a loop (the GPU worker, batch b1): GLM alone there
DEEPSEEK_LOOPED = {"306941", "307059", "307135"}
READERS = (("glm", "glm-ocr"), ("deepseek", "deepseek-ocr-2"))

LABELS = {
    "first_reading": r"First\s*Reading",
    "second_reading": r"Second\s*Reading",
    "committees": r"Re\S{0,2}er\S{0,2}ed\s+to\s+Committees\s+on",
    "rules_report": r"Rules\s+Report",
    "committee_of_whole": r"Committee\s+of\s+(?:the\s+)?Whole\s+House",
    "engrossing": r"Enrolling\s*&?\s*Engrossing\s+Report",
    "third_reading": r"Third\s*Reading",
    "senate_action": r"Senate\s+Action",
    "governor": r"Governor.s\s+Action",
    "chapter": r"Chapter\s*No\.?",
}
_LABEL = re.compile("|".join(f"(?P<{k}>{v})" for k, v in LABELS.items()), re.I)
_DATE_TOKEN = re.compile(
    r"(?<![\d/])(\d{1,2}\s?[/-]\s?\d{1,2}(?:\s?[/-]\s?\d{2})?|\d{2,4}|\d\s?/\s?\d)(?![\d/])(?!\s*(?:a?[dy]?ayes|nays|not\b))",
    re.I,
)
_TALLY = re.compile(
    r"([\d/lIO—–-]{1,3})?\s*Ayes?\b\s*([\d/lIO—–-]{1,3})?\s*Nays?\b\s*([\d/lIO—–-]{1,3})?\s*(?:Not\s*voting|N\.?\s?V\.?|xv)",
    re.I,
)
_FINAL = re.compile(
    r"Final\s+Passage\s*([\d/lIO]{1,3})\s*(?:a?d?ayes?|days)\s*([\d/lIO—–-]{1,3})\s*nays?\s*([\d/lIO—–-]{1,3})?\s*(?:not\s*voting|n\.?\s?v\.?|xv)?",
    re.I,
)


# --- a reading ---------------------------------------------------------------------------------------------------------


_NUMBER = re.compile(r"\d{1,5}")


def strip_counting(text: str, least: int = 8, reach: int = 3, gap: int = 12) -> tuple[str, bool]:
    """``text`` without DeepSeek's counting loops: ``least`` or more integers each one more than the last, however
    they are set and whatever repeats between them ("915. 916. 917.", "2649/2650/2651", "3/1597 3/1598",
    "2/435/2022 2/436/2022", "5/7 975. 5/7 976."): the next of a run is found among the following ``reach``
    numbers, at most ``gap`` characters on. The run is cut from its first number to its last, so a loop's first
    entries, which can look like real dates, are cut too; the real text usually follows (vision samples s1 and b2,
    2026-11-25). Also whether a run was cut."""
    nums = [(int(m.group()), m.start(), m.end()) for m in _NUMBER.finditer(text)]
    member = [False] * len(nums)
    spans: list[tuple[int, int]] = []
    i = 0
    while i < len(nums):
        run = [i]
        while True:
            last = run[-1]
            nxt = next(
                (
                    j
                    for j in range(last + 1, min(last + 1 + reach, len(nums)))
                    if nums[j][0] == nums[last][0] + 1 and nums[j][1] - nums[last][2] <= gap
                ),
                None,
            )
            if nxt is None:
                break
            run.append(nxt)
        if len(run) >= least:
            spans.append((nums[run[0]][1], nums[run[-1]][2]))
            for j in run:
                member[j] = True
            i = run[-1] + 1
        else:
            i += 1
    for a, b in reversed(spans):
        # the whole words at the run's ends ("2/435/2022": the "2/" before its first number, the "/2022" after its last)
        while a > 0 and not text[a - 1].isspace():
            a -= 1
        while b < len(text) and not text[b].isspace():
            b += 1
        text = text[:a] + text[b:]
    return text, bool(spans)


def clean(text: str) -> tuple[str, bool]:
    """A reading as plain lines: DeepSeek's grounding tags and enumeration runs ("1. 2. 3. ... 52.") dropped, tables
    as rows ("Rules | 3/24 | c.p."), and lines a reader repeated (a loop) kept once. Also whether it looped (a line
    three times or more, or a phrase repeated within a line)."""
    text = re.sub(r"<\|ref\|>.*?<\|/ref\|><\|det\|>.*?<\|/det\|>", "\n", text, flags=re.S)
    text = re.sub(r"</tr>", "\n", text)
    text = re.sub(r"</t[dh]>", " | ", text)
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text, looped = strip_counting(text)
    out, seen = [], {}
    for raw in text.splitlines():
        line = re.sub(r"\s+", " ", raw).strip(" #|")
        if not line or re.fullmatch(r"(?:\d{1,3}\.\s*){4,}\d*\.?", line):
            continue
        if re.search(r"(.{12,}?)\1{2,}", line):  # "24/27 passed amended 24/27 passed amended ..."
            looped = True
            line = re.sub(r"(.{12,}?)\1{2,}", r"\1", line)
        seen[line] = seen.get(line, 0) + 1
        if seen[line] >= 3:
            looped = True
        if seen[line] > 1:
            continue
        if len(line) >= 15 and any(k.startswith(line) for k in out):  # a repeat cut short ("... 0 Nay")
            looped = True
            continue
        out.append(line)
    return "\n".join(out), looped


def segments(text: str) -> dict[str, str]:
    """The text after each label, up to the next label: the first time each label is read."""
    hits = [(m.start(), m.end(), m.lastgroup) for m in _LABEL.finditer(text)]
    out: dict[str, str] = {}
    for k, (start, end, name) in enumerate(hits):
        stop = hits[k + 1][0] if k + 1 < len(hits) else len(text)
        if name and name not in out:
            out[name] = text[end:stop]
    start = next((e for _, e, n in hits if n == "committees"), None)
    if start is not None:  # the committees run to "Rules Report", the column heads inside them left out
        stop = next((s for s, _, n in hits if n == "rules_report" and s > start), None)
        body = text[start:stop] if stop else out["committees"]
        out["committees"] = re.sub(r"(?i)Date\s+reported|Recommendations", " ", body)
    return out


@dataclasses.dataclass(frozen=True)
class Date:
    """A month/day as read: the ISO dates it can be and how each was read."""

    raw: str
    candidates: tuple[tuple[str, str], ...]  # (ISO date, how)

    @property
    def values(self) -> set[str]:
        return {c for c, _ in self.candidates}


def date_candidates(token: str, year: int, window: tuple[dt.date, dt.date]) -> Date:
    """The month/days a written date can be, within ``window``: "3/24" -> 3/24; "2-16-71" -> 2/16; a slash taken
    for a digit, "5710" -> 5/10 ("slash read as 7"), "517" -> 5/7 ("slash read as 1"); a slash dropped, "517" ->
    5/17, "513" -> 5/13 ("slash dropped")."""
    t = re.sub(r"\s", "", token)
    found: list[tuple[str, str]] = []

    def add(m: str, d: str, how: str) -> None:
        try:
            when = dt.date(year, int(m), int(d))
        except ValueError:
            return
        if window[0] <= when <= window[1] and when.isoformat() not in {c for c, _ in found}:
            found.append((when.isoformat(), how))

    if m := re.fullmatch(r"(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2}))?", t):
        if not m.group(3) or 1900 + int(m.group(3)) == year:
            add(m.group(1), m.group(2), "as written")
    elif re.fullmatch(r"\d{2}", t):  # "57": the slash dropped between a one-digit month and day
        add(t[0], t[1], "slash dropped")
    elif re.fullmatch(r"\d{3,4}", t):
        for i in (1, 2):  # the slash after a one- or two-digit month, read as 1 or 7
            if i < len(t) - 1 and t[i] in "17":
                add(t[:i], t[i + 1 :], f"slash read as {t[i]}")
        for i in (1, 2):  # the slash dropped
            if i < len(t):
                add(t[:i], t[i:], "slash dropped")
    return Date(token, tuple(found))


def number(tok: str | None) -> int | None:
    """A handwritten count: "/" or "l" for 1, "O" for 0, a dash for none."""
    if tok is None:
        return None
    t = tok.strip()
    if re.fullmatch(r"[—–-]+", t):
        return 0
    t = t.replace("/", "1").replace("l", "1").replace("I", "1").replace("O", "0")
    return int(t) if t.isdigit() else None


def tally(seg: str, pattern: re.Pattern = _TALLY) -> tuple[int | None, int | None, int | None] | None:
    m = pattern.search(seg)
    if not m:
        return None
    got = (number(m.group(1)), number(m.group(2)), number(m.group(3)))
    return got if got[0] is not None else None


def first_date(seg: str, year: int, window: tuple[dt.date, dt.date]) -> Date | None:
    m = _DATE_TOKEN.search(seg[:40])
    if not m:
        return None
    d = date_candidates(m.group(1), year, window)
    return d if d.candidates else None


def committees(seg: str, year: int, window: tuple[dt.date, dt.date]) -> list[dict]:
    """Each committee row: on one line ("Rules | 3/24 | c.p.", "Health & Welfare------- 2/24 amend do pass") or, as
    DeepSeek writes the table, its name, date and recommendation on lines of their own."""
    out = []
    lines = [x.strip(" |") for x in seg.splitlines() if x.strip(" |")]
    name_only = re.compile(r"^(?:[\d/-]+\s+re-?refr?\S*\s+)?([A-Z][A-Za-z&,.'() +]+?)[\s.-]*$")
    i = 0
    while i < len(lines):
        line = lines[i]
        m = re.match(r"^(?:[\d/-]+\s+re-?refr?\S*\s+)?([A-Z][A-Za-z&,.'() +]+?)\s*(?:[-.|]{2,}|\|)\s*(.*)$", line)
        if m:
            name, rest = m.group(1), m.group(2).strip(" |.-")
        elif (n := name_only.match(line)) and i + 1 < len(lines) and _DATE_TOKEN.fullmatch(lines[i + 1].strip()):
            name, rest = n.group(1), lines[i + 1].strip()
            i += 1
            if i + 1 < len(lines) and not name_only.match(lines[i + 1]) and not _DATE_TOKEN.search(lines[i + 1]):
                rest += " " + lines[i + 1]
                i += 1
        else:
            i += 1
            continue
        i += 1
        name = re.sub(r"\s+", " ", name).strip(" .,")
        dm = _DATE_TOKEN.search(rest)
        date = date_candidates(dm.group(1), year, window) if dm else None
        rec = rest[dm.end() :].strip(" |.-") if dm else rest
        out.append({"name": name, "date": date, "recommendation": rec or None})
    return out


def parse(text: str, year: int, session_window: tuple[dt.date, dt.date]) -> dict:
    """The form's fields from one reading."""
    body, looped = clean(text)
    seg = segments(body)
    gov_window = (session_window[0], session_window[1] + dt.timedelta(days=15))
    out: dict = {"looped": looped}
    for k in ("first_reading", "second_reading", "rules_report", "engrossing"):
        if k in seg:
            out[k] = first_date(seg[k], year, session_window)
    if "committee_of_whole" in seg:
        out["committee_of_whole"] = first_date(seg["committee_of_whole"], year, session_window)
    if "third_reading" in seg:
        s = seg["third_reading"]
        out["third_reading"] = first_date(s, year, session_window)
        out["third_reading_tally"] = tally(s)
    if "senate_action" in seg:
        s = seg["senate_action"]
        out["senate_action"] = first_date(s, year, session_window)
        out["senate_tally"] = tally(s)
        out["senate_amended"] = bool(re.search(r"(?i)passed\s+amend", s)) or None
        out["final_passage_tally"] = tally(s, _FINAL)
    if "governor" in seg:
        s = seg["governor"]
        out["governor_date"] = first_date(s, year, gov_window)  # the day the House was told: "4/19 Signed (4/16)"
        if m := re.search(r"\(\s*([\d/ -]{2,7}?)\s*\)", s[:80]):  # the day he acted, in parentheses
            signed = date_candidates(m.group(1), year, gov_window)
            out["governor_signed"] = signed if signed.candidates else None
        kind = (
            "vetoed"
            if re.search(r"(?i)veto", s[:60])
            else "without signature"
            if re.search(r"(?i)without", s[:60])
            else "signed"
            if re.search(r"(?i)sign", s[:60])
            else None
        )
        out["governor_action"] = kind
    if "chapter" in seg and (m := re.match(r"\s*([/lI1]?\d{1,3})\b", seg["chapter"])):
        out["chapter"] = int(re.sub(r"^[/lI]", "1", m.group(1)))
    if "committees" in seg:
        out["committees"] = committees(seg["committees"], year, session_window)
    if m := re.search(r"(?i)\bHeld\s+in\s+(\w+)", body):
        out["held_in"] = m.group(1).lower()
    return out


# --- the index -------------------------------------------------------------------------------------------------------


@dataclasses.dataclass
class Index:
    """What the index holds for a session's bills, read only: acts (chapter, signed date) and floor votes."""

    acts: dict[str, dict]
    votes: dict[tuple[str, str, str], list[dict]]

    @classmethod
    def load(cls, db: Path, slug: str) -> Index:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        acts = {
            r["bill"]: dict(r) for r in con.execute("SELECT * FROM acts WHERE session_slug = ? AND bill IS NOT NULL", (slug,))
        }
        votes: dict[tuple[str, str, str], list[dict]] = {}
        for r in con.execute("SELECT * FROM floor_votes WHERE session_slug = ? AND measure IS NOT NULL", (slug,)):
            votes.setdefault((r["measure"], r["chamber"], r["motion"]), []).append(dict(r))
        con.close()
        return cls(acts, votes)

    def vote(self, bill: str, chamber: str, motion: str) -> list[dict]:
        return self.votes.get((bill, chamber, motion), [])


# --- settling --------------------------------------------------------------------------------------------------------


def _quote(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, Date):
        return v.raw
    return str(v)


def _values(v) -> set:
    if v is None:
        return set()
    if isinstance(v, Date):
        return v.values
    if isinstance(v, tuple):
        return {v}
    return {v}


def _how(v, value) -> str | None:
    if isinstance(v, Date):
        return next((h for c, h in v.candidates if c == value), None)
    return None


def tally_matches(t: tuple, vote: dict) -> bool:
    """A record's tally against a floor vote: the same ayes and nays, and the not voting where both give it."""
    yes, no, nv = t
    if yes != vote["yes"] or (no or 0) != (vote["no"] or 0):
        return False
    if nv is None or vote["not_voting"] is None:
        return True
    return nv == (vote["not_voting"] or 0) + (vote["excused"] or 0) + (vote["absent"] or 0) or nv == vote["not_voting"]


def settle(name: str, readings: Mapping[str, object], index_values: tuple[str, set] | None = None) -> dict:
    """One fact from the readers' values (``{"glm": v, "deepseek": v}``) and, where the index has one, its values:
    clean where the two readers' values meet in one value, or where one reader's meets the index's; else uncertain,
    each reading quoted."""
    quotes = {r: _quote(v) for r, v in readings.items() if v is not None}
    sets = {r: _values(v) for r, v in readings.items() if v is not None}
    out: dict = {"status": "uncertain", "value": None, "readings": quotes}
    if len(sets) == 2:
        both = sets["glm"] & sets["deepseek"]
        written = {r: _how(readings[r], next(iter(both))) for r in readings} if len(both) == 1 else {}
        # both readers giving a bare "28" (no slash in either) agree on a number, not a date: a count or a page
        # number read as 2/8 (1974 House records). Such a date stands only where the index has it.
        bare = bool(written) and all(
            h is not None and h != "as written" and h.startswith("slash dropped") for h in written.values()
        )
        if len(both) == 1 and not bare:
            value = next(iter(both))
            out.update(status="clean", value=value, source="glm+deepseek")
            hows = sorted(h for r in readings if (h := _how(readings[r], value)) and h != "as written")
            if hows:
                out["read_as"] = sorted(set(hows))
            if index_values and index_values[1] and value not in index_values[1]:
                out["index_differs"] = f"{index_values[0]} {sorted(map(str, index_values[1]))}"
            return out
        if len(both) > 1:
            out["candidates"] = sorted(map(str, both))
    if index_values and index_values[1]:
        src, known = index_values
        hits = [(r, s & known) for r, s in sets.items() if s & known]
        if hits:
            r, common = hits[0] if len(hits) == 1 else ("glm", hits[0][1])
            value = next(iter(sorted(common, key=str)))
            source = "+".join([x for x, _ in hits] if len(hits) > 1 else [r]) + f"+{src}"
            out.update(status="clean", value=value, source=source)
            how = _how(readings[r], value)
            if how and how != "as written":
                out["read_as"] = [how]
            return out
    if not quotes:
        out["note"] = "not read"
    return out


def settle_record(glm: dict | None, ds: dict | None, bill: str, index: Index | None) -> dict:
    """The House record's facts from the two readers' parses (either may be None), each settled."""
    readers = {"glm": glm or {}, "deepseek": ds or {}}

    def get(field):
        return {r: p.get(field) for r, p in readers.items() if p}

    act = index.acts.get(bill) if index else None
    third = index.vote(bill, "house", "third reading") if index else []
    final = index.vote(bill, "house", "final reading") if index else []
    senate = index.vote(bill, "senate", "third reading") if index else []
    out: dict = {}

    def votes_values(vs: list[dict], field: str) -> set:
        return {v["date"] for v in vs if v.get("date")} if field == "date" else set()

    out["chapter"] = settle(
        "chapter", get("chapter"), ("acts", {int(act["chapter"])}) if act and str(act["chapter"]).isdigit() else None
    )
    # the record gives the day the House was told of the Governor's action ("4/19 Signed (4/16)": a Friday's signing
    # reported the Monday) and, in parentheses, the day he acted: that one is checked against acts.signed_date
    out["governor_date"] = settle("governor_date", get("governor_date"))
    out["governor_signed"] = settle(
        "governor_signed", get("governor_signed"), ("acts", {act["signed_date"]}) if act and act.get("signed_date") else None
    )
    if out["governor_signed"].get("index_differs"):
        # both readers agreeing does not outweigh the volume's printed approval date: in the 16 such records of
        # 1971-75 the volume was right each time (its approval and filing lines, read on the page), the readers
        # misreading the hand 8 times ("(4/6)" read "(4/16)", "(3/20)" read "(3/30)") and the clerk writing another
        # day 8 times ("(4/15)" for April 16); data/review/signed_dates_1971-75.md
        g = out["governor_signed"]
        g.update(status="uncertain", agreed=g.pop("value"), value=None, note="both readers differ from acts.signed_date")
        g.pop("source", None)
    out["governor_action"] = settle("governor_action", get("governor_action"))
    for field in (
        "first_reading",
        "second_reading",
        "rules_report",
        "committee_of_whole",
        "engrossing",
        "senate_amended",
        "held_in",
    ):
        out[field] = settle(field, get(field))
    out["third_reading"] = settle("third_reading", get("third_reading"), ("floor_votes", votes_values(third, "date")))
    # the Senate's action as the House was told of it: often the next sitting day after the Senate's vote (Friday's vote
    # entered Monday), so not checked against the Senate's floor vote date
    out["senate_action"] = settle("senate_action", get("senate_action"))
    for field, vs, seats in (
        ("third_reading_tally", third, 60),
        ("senate_tally", senate, 30),
        ("final_passage_tally", final, 60),
    ):
        out[field] = settle_tally(get(field), vs, seats)
    out["committees"] = settle_committees(glm, ds)
    return {k: v for k, v in out.items() if v.get("readings") or k == "committees" and v.get("rows")}


def settle_tally(readings: Mapping[str, object], votes: list[dict], seats: int | None = None) -> dict:
    """A tally: the readers agreeing, or one reader's matching a floor vote (ayes and nays, and not voting where both
    give it). A reading whose figures add up to more than the chamber's ``seats`` (30 senators, 60 representatives,
    1967 on) is a misread, whoever made it: two readers agreeing on "57 ayes 9 nays" of a 60-seat House, or "120-8-1"
    of the Senate, is not a tally (1971-75 House records)."""
    quotes = {r: list(v) for r, v in readings.items() if isinstance(v, tuple)}
    ts = {r: v for r, v in readings.items() if isinstance(v, tuple) and not (seats and sum(x or 0 for x in v) > seats)}
    out: dict = {"status": "uncertain", "value": None, "readings": quotes}
    if len(ts) == 2 and ts["glm"] == ts["deepseek"]:
        out.update(status="clean", value=list(ts["glm"]), source="glm+deepseek")
        if votes and not any(tally_matches(ts["glm"], v) for v in votes):
            note = "floor_votes " + "; ".join(f"{v['yes']}-{v['no']}-{v['not_voting']}" for v in votes)
            # a floor vote whose ayes the journal's text lost is a gap the record fills, not a difference
            out["index_incomplete" if all(v["yes"] is None or v["no"] is None for v in votes) else "index_differs"] = note
        return out
    hits = [r for r, t in ts.items() if any(tally_matches(t, v) for v in votes)]
    if hits:
        out.update(status="clean", value=list(ts[hits[0]]), source="+".join(hits) + "+floor_votes")
    return out


def _name_key(name: str) -> str:
    return re.sub(r"[^a-z]", "", name.lower().replace("&", "and"))[:10]


def settle_committees(glm: dict | None, ds: dict | None) -> dict:
    """The committee rows: a committee both readers name (by its first letters) with a date both read alike is clean;
    its recommendation, where both read it alike (letters only) too."""
    g = (glm or {}).get("committees") or []
    d = (ds or {}).get("committees") or []
    rows = []
    for row in g:
        other = next((x for x in d if _name_key(x["name"]) == _name_key(row["name"])), None)
        entry: dict = {"name": row["name"], "glm": {"date": _quote(row["date"]), "recommendation": row["recommendation"]}}
        if other:
            entry["deepseek"] = {"date": _quote(other["date"]), "recommendation": other["recommendation"]}
            both = (row["date"].values if row["date"] else set()) & (other["date"].values if other["date"] else set())
            if len(both) == 1:
                entry["date"] = next(iter(both))
            recs = {re.sub(r"[^a-z]", "", (x or "").lower()) for x in (row["recommendation"], other["recommendation"])}
            if len(recs) == 1 and recs != {""}:
                entry["recommendation"] = row["recommendation"]
        entry["status"] = "clean" if "date" in entry else "uncertain"
        rows.append(entry)
    return {"rows": rows, "status": "clean" if rows and all(r["status"] == "clean" for r in rows) else "uncertain"}


def has_reading(vlm_dir: Path, node: str, page: int) -> bool:
    return any(next(vlm_dir.glob(f"{prefix}-b*/{node}_p{page:04d}.txt"), None) for _, prefix in READERS)


def _mode_rank(path: Path) -> tuple[int, str]:
    """Sort key for a reader's batch folders: the default layout first, nocrop next, wholepage last (the last is used)."""
    name = path.parent.name
    return (2 if name.endswith("-wholepage") else 1 if name.endswith("-nocrop") else 0, name)


def read_record(vlm_dir: Path, node: str, page: int, year: int, window: tuple[dt.date, dt.date]) -> dict[str, dict]:
    """The two readers' parses of a page, where their readings are on disk (``<vlm_dir>/<reader>-b*/<node>_pNNNN.txt``);
    DeepSeek's left out where it looped."""
    out: dict[str, dict] = {}
    for key, prefix in READERS:
        if key == "deepseek" and node in DEEPSEEK_LOOPED:
            continue
        # GLM's whole-page reading beats its layout reading on these forms (the layout step drops the typed header and
        # handwriting as "image"; vision sample s1, 2026-11-25); prefer wholepage, then nocrop, then the default
        hits = sorted(vlm_dir.glob(f"{prefix}-b*/{node}_p{page:04d}.txt"), key=_mode_rank)
        if hits:
            parsed = parse(hits[-1].read_text(encoding="utf-8", errors="replace"), year, window)
            if key == "deepseek" and parsed.get("looped"):
                parsed["note"] = "looped: repeated lines kept once"
            out[key] = parsed
    return out
