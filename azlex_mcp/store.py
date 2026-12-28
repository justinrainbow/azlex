"""Queries over the azlex SQLite index, shared by the MCP server and tests.

Every public function returns the envelope ``{"result", "coverage",
"caveats"}`` (ADR 0003). Caveat codes are fixed and documented in
``skills/azlex-statutes/references/caveats.md``.
"""

from __future__ import annotations

import collections
import datetime as dt
import difflib
import functools
import json
import re
import sqlite3
from collections.abc import Sequence
from pathlib import Path
from typing import cast

from azlex.sessions import session_name
from azlex_mcp import citations
from azlex_tools import ag_opinions
from azlex_tools.journals import emergency
from azlex_tools.ocr.deletions import has_added, has_struck
from azlex_tools.people import places
from azlex_tools.session_laws import acts as acts_mod
from azlex_tools.session_laws import prop105
from azlex_tools.textkeys import fold, unz

CAVEAT_CODES = (
    "snapshot_gap",
    "partial_title",
    "multiple_versions",
    "effective_uncertain",
    "ocr_text",
    "parser_recall",
    "live_crawl_in_progress",
    "truncated",
    "not_found",
    "no_snapshot",
    "struck_text",
    "added_text",
    "repealed",
    "ambiguous",
    "reprint",
    "number_reused",
    "chaptered_version",
    "voter_protected",
    "scheduled_repeal",
    "conditional_enactment",
    "emergency_disputed",
    "roster_from_other_session",
    "seat_changes_from_journals",
    "roster_as_captured",
    "inferred_link",
    "redirected",
    "older_code",
    "journal_only",
    "captured_only",
    "district_figures",
    "winner_inferred",
    "referendum_rejected",
    "never_took_effect",
    "not_yet_effective",
    "budgetary_basis",
    "appropriation_link",
    "missing_years",
    "no_expenditure_printed",
    "agency_not_printed",
    "unofficial_results",
    "item_veto",
    "attribution_required",
    "opinion_advisory",
    "text_not_released",
    "refiled_snapshot",
    "signed_uncertain",
    "over_veto",
    "general_appropriation",
    "enactment_requirement",
    "repealed_but_compiled",
    "argument_ignored",
    "condition_settled",
    "retroactive_in_part",
    "amended_late",
    "date_settled",
)
DEFAULT_MAX_CHARS = 60_000
MAX_LISTED = 200  # units or changes of one act listed in full; the rest by act_section=
_SECTION_IN = re.compile(r"(\d{1,2}-\d{1,5}[A-Za-z]?\d*(?:\.\d{1,3})*)")
# the dashes a section number is typed or pasted with in place of a hyphen: hyphen and non-breaking hyphen, figure
# dash, en and em dash, horizontal bar, minus sign, small and fullwidth hyphen-minus
_DASHES = re.compile("[\u2010-\u2015\u2212\ufe63\uff0d]")


# the only SQLite errors a tool answers as "not held": an index built before a table or column existed. Any other
# (a locked or corrupt file, an I/O error, a malformed query) is raised, and the server reports a tool error rather
# than a confident empty answer
_SCHEMA_GAP = re.compile(r"no such (?:table|column)|has no column named")
# a search's own words that FTS5 cannot parse: the query's fault, answered as such
_FTS_INPUT = re.compile(r"^fts5:|syntax error|unterminated string|unknown special query|malformed MATCH|no such column: \w+$")


def _schema_gap(e: sqlite3.OperationalError) -> None:
    """Return when ``e`` says a table or column is missing; else raise it."""
    if not _SCHEMA_GAP.search(str(e)):
        raise e


class _Index(sqlite3.Connection):
    """A connection that knows the file it opened, keyed once at open (``file_key``): a file replaced under it
    (fetch-data's os.replace) is another file with another key, so the two never share a cache entry."""

    file_key: tuple | None = None


def open_db(path: str | Path) -> sqlite3.Connection:
    # read-only; the MCP runtime may call tools from a worker thread
    # the path as a proper file URI: "#" or "%20" in a raw path opened an empty database
    p = Path(path).expanduser().resolve()
    if not p.is_file():
        raise FileNotFoundError(f"no index at {p}")
    st = p.stat()
    con = sqlite3.connect(f"{p.as_uri()}?mode=ro", uri=True, check_same_thread=False, factory=_Index)
    con.file_key = (str(p), st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
    con.row_factory = sqlite3.Row
    return con


def _limit(limit, default: int, cap: int) -> int:
    """A caller's ``limit``, bounded: none, zero or a negative is the default; more than ``cap`` is ``cap`` (an
    unbounded limit returned 17 MB)."""
    try:
        n = int(limit)
    except (TypeError, ValueError):
        return default
    return default if n <= 0 else min(n, cap)


def _party_code(con: sqlite3.Connection, table: str, alias: str) -> str:
    """``<alias>.party_code`` where the index has it (azlex_tools.people.parties), else NULL: one code per party beside the
    printed ``party``."""
    return f"{alias}.party_code" if "party_code" in {c[1] for c in con.execute(f"PRAGMA table_info({table})")} else "NULL"


ENACTMENT_REQUIREMENT_NOTE = (
    "The act's effective clause is the two-thirds vote Ariz. Const. art. IX, sec. 22 requires of a measure raising state "
    "revenue, not an emergency clause: like an emergency measure it took effect on the Governor's signature, but the act "
    "as enacted prints no emergency clause (a version of the bill before amendment may have carried one)."
)


def _enactment_requirements(con: sqlite3.Connection) -> dict[int, str]:
    """The acts whose effective clause is art. IX, sec. 22's two-thirds requirement (``acts.enactment_requirement``):
    act id -> the requirement; empty for an index built before the column."""
    try:
        return dict(con.execute("SELECT id, enactment_requirement FROM acts WHERE enactment_requirement IS NOT NULL"))
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return {}


def _mark_enactment_requirements(con: sqlite3.Connection, out):
    """``enactment_requirement`` on each event of a tool's result that shows an act's effective kind as "emergency"
    where the act's clause is art. IX, sec. 22's two-thirds (an added key, only there), and on get_act's act where it
    has one; the ``enactment_requirement`` caveat once per result that holds one. Nothing else in ``out`` changes."""
    if not isinstance(out, dict) or not isinstance(out.get("result"), (dict, list)):
        return out
    reqs = _enactment_requirements(con)
    found = False

    def walk(x):
        nonlocal found
        if isinstance(x, dict):
            aid = x.get("act_id")
            if aid in reqs and x.get("effective_kind") == "emergency" and "enactment_requirement" not in x:
                x["enactment_requirement"] = reqs[aid]
            if x.get("enactment_requirement"):
                found = True
            for v in x.values():
                if isinstance(v, (dict, list)):
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                if isinstance(v, (dict, list)):
                    walk(v)

    res = out["result"]
    if isinstance(res, dict) and "enactment_requirement" in res and not res["enactment_requirement"]:
        del res["enactment_requirement"]  # get_act's act: the column, kept only where it is set
    walk(res)
    caveats = out.get("caveats")
    if found and isinstance(caveats, list) and not any(c.get("code") == "enactment_requirement" for c in caveats):
        caveats.append(caveat("enactment_requirement", ENACTMENT_REQUIREMENT_NOTE))
    return out


def _with_enactment_requirements(fn):
    """``fn``'s result with ``_mark_enactment_requirements`` applied (get_act, get_section, get_section_history,
    diff_section)."""

    @functools.wraps(fn)
    def wrapped(con, *args, **kwargs):
        return _mark_enactment_requirements(con, fn(con, *args, **kwargs))

    return wrapped


# an argument a tool does not take, and the ones it does that the caller may have meant: said, never guessed
_ARG_ALIASES = {
    "year": ("year_or_slug",),
    "session": ("year_or_slug",),
    "slug": ("year_or_slug",),
    "citation": ("section",),
    "statute": ("section",),
    "ars": ("section",),
    "date": ("as_of", "date_from"),
    "at": ("as_of",),
    "before": ("date_to", "year_to"),
    "until": ("date_to", "year_to"),
    "after": ("date_from", "year_from"),
    "since": ("date_from", "year_from", "amended_since"),
    "from": ("date_from", "year_from"),
    "to": ("date_to", "year_to"),
    "start": ("date_from", "year_from"),
    "end": ("date_to", "year_to"),
    "q": ("query", "text"),
    "text": ("query",),
    "term": ("query",),
    "keywords": ("query",),
    "id": ("act_id", "person_id"),
}
# "page" is not offered offset: offset counts rows or characters, not pages


_JSON_TYPES = {bool: "boolean", int: "integer", float: "number", str: "string", list: "array", dict: "object"}


def _types(schema: dict) -> set[str]:
    """The JSON types an argument's schema accepts (an anyOf's, its null left out); empty where it does not say."""
    out = set()
    for s in [schema, *schema.get("anyOf", [])]:
        t = s.get("type")
        out |= set(t if isinstance(t, list) else [t] if t else [])
    return out - {"null"}


# the largest integer the index can compare with (SQLite's 64-bit integers): a larger one fails in the query
INT_LIMIT = 2**63 - 1


def _fits(value, schema: dict) -> bool:
    """A value given could be what the argument takes: a word is never offered a boolean or a number argument
    (q="water" for get_amendments' text, a boolean), but a string of ASCII digits is offered an integer one, which the
    tools accept as its number (after="2020" for year_from). Other digits ("２０２０") and a number too large for the
    index fit none: the argument's validation or the query would reject them. A value or schema that says nothing
    fits."""
    want = _types(schema)
    kind = next((name for t, name in _JSON_TYPES.items() if type(value) is t), None)
    if not want or kind is None:
        return True
    if kind == "string" and re.fullmatch(r"[0-9]+", value) and want & {"integer", "number"}:
        # a digit string is taken as its number: past the index's limit it fits no argument that takes one, even where
        # the schema also takes a string (date="<40 digits>" for as_of), since the tool refuses it as too large
        return int(value) <= INT_LIMIT
    if kind == "integer" and not _in_range(value):
        return False
    return kind in want or (kind == "integer" and "number" in want)


def _in_range(number: int) -> bool:
    """Whether SQLite holds the integer: -2**63 to 2**63 - 1."""
    return -INT_LIMIT - 1 <= number <= INT_LIMIT


def _year_like(value) -> bool:
    """A value that reads as a year (2020, "2020"): never offered an id argument, which would take it as a row's id."""
    return re.fullmatch(r"(1[89]|20)[0-9]{2}", str(value)) is not None and not isinstance(value, bool)


def suggested_arguments(takes, given) -> dict[str, list[str]]:
    """For each argument given that the tool does not take, the tool's own arguments it may have meant (_ARG_ALIASES):
    one not given already, whose schema accepts the value given. ``takes`` is the tool's argument names or their
    schemas by name, ``given`` the names given or the arguments with their values."""
    schemas = takes if isinstance(takes, dict) else dict.fromkeys(takes, {})
    values = given if isinstance(given, dict) else dict.fromkeys(given)
    out = {}
    for a, v in values.items():
        if a in schemas:
            continue
        alts = [t for t in _ARG_ALIASES.get(a.lower(), ()) if t in schemas and t not in values]
        alts = [t for t in alts if not isinstance(given, dict) or _fits(v, schemas[t] or {})]
        # id=2020 is a year more often than act 2020: an id argument is not offered for a year-like value
        alts = [t for t in alts if not (isinstance(given, dict) and t.endswith("_id") and _year_like(v))]
        if alts:
            out[a] = alts
    return out


def _words(name: str) -> str:
    return name.replace("_", " ")


def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def too_large(takes: dict, given: dict) -> str | None:
    """The message for an integer argument beyond what the index can compare with (amended_since with 40 digits fails
    in SQLite), None where every one is within it. ``takes``: the tool's argument schemas by name; ``given``: the
    arguments with their values."""
    for name, value in given.items():
        schema = takes.get(name)
        if schema is None or not _types(schema) & {"integer", "number"} or isinstance(value, bool):
            continue
        digits = value if isinstance(value, str) and re.fullmatch(r"-?[0-9]+", value.strip()) else None
        number = int(digits) if digits is not None else value if isinstance(value, int) else None
        if number is not None and not _in_range(number):
            return f"{_words(name)} is too large: give a number of at most {INT_LIMIT} ({len(str(INT_LIMIT))} digits)"
    return None


def _inclusive(alias: str, alts: list[str]) -> str:
    """Where the word given excludes its bound and the argument offered includes it (before=2020 is year_to=2019)."""
    if alias.lower() not in ("before", "after") or not any(t.endswith(("_from", "_to")) for t in alts):
        return ""
    return f" (which includes the year or day given, where {alias.lower()} does not)"


def ignored_arguments(takes: list[str] | dict, given: list[str] | dict, failed: bool = False) -> dict | None:
    """The caveat for arguments a tool does not take (None when every one given is the tool's): the call is answered
    as if they were not given, and the caveat names them, the tool's own arguments the caller may have meant (an
    alias such as year for year_or_slug whose schema takes the value given, never its value moved over), and all the
    arguments the tool takes. ``takes``: the names, or the schemas by name; ``given``: the names, or the arguments
    with their values. failed: the call failed anyway (a required argument missing), so the text says nothing of an
    answer."""
    ignored = [a for a in given if a not in takes]
    if not ignored:
        return None
    meant = [
        f"the {' or '.join(_words(t) for t in alts)} argument for {_words(a)}" + _inclusive(a, alts)
        for a, alts in suggested_arguments(takes, given).items()
    ]
    them = "it" if len(ignored) == 1 else "them"
    left_out = "" if failed else f", so the answer leaves {them} out"
    give = f"; use {_and(meant)} if that is what was meant" if meant else ""
    takes_words = _and([_words(t) for t in takes]) if takes else "nothing"
    text = f"This tool does not take {_and([_words(a) for a in ignored])}{left_out}{give}. It takes {takes_words}."
    return caveat("argument_ignored", text, ignored=ignored)


# the note the build adds to a row whose retroactive day reaches only the part of the section its clause names
# (azlex_tools.session_laws.retro_part): served as a caveat, since a history shows an event's basis only for a repeal
_RETRO_PART_NOTE = re.compile(
    r'the retroactive day reaches only the part of \S+ the clause names \([^)]*\), not the whole amendment: "[^"]*"'
    # the act names two or more parts of the section, each with its day (retro_part.note_many)
    r'|the retroactive days reach only the parts of \S+ the clauses name, each from its own day: [^"]*?The clauses: '
    r'"[^"]*"(?: / "[^"]*")*'
    # a clause the OCR misreads, read as both vision readers print it (clause_readings): the caveat quotes the readers'
    # words, so it says so (1990 ch. 239 sec. 7, p. 949)
    r"(?:; clause read by machines, not checked by a person: both vision readers print '[^']*' \(p\. \d+\) where our OCR"
    r" reads '[^']*')*"
)


# the note the build adds to an act whose day a later act moved, in force only after the day it moved, applied by a
# ruling (azlex_tools.session_laws.amended_dates.late_note)
_LATE_NOTE = re.compile(
    r"Laws \d{4}, ch\. \w+, sec\. \w+ moved this act's day from [^.]*\. [^;]*? The index serves the moved day\."
)


def _amended_late(note: str | None, **extra) -> list[dict]:
    """The ``amended_late`` caveat, in the act's note's words, where the act carries one."""
    return [caveat("amended_late", m.group(0), **extra) for m in _LATE_NOTE.finditer(note or "")]


def _amended_late_events(con: sqlite3.Connection, events: list[dict]) -> list[dict]:
    """One ``amended_late`` caveat for each act of a history's events whose note carries it."""
    out: list[dict] = []
    seen: set = set()
    for e in events:
        aid = e.get("act_id") if isinstance(e, dict) else None
        if aid is None or aid in seen:
            continue
        seen.add(aid)
        row = con.execute("SELECT effective_note FROM acts WHERE id = ?", (aid,)).fetchone()
        # the session too: a special session's act is named by it ("Laws 1990, 3rd S.S., ch. 9")
        out += _amended_late(
            row[0] if row else None,
            act={"year": e.get("year"), "chapter": e.get("chapter"), "session_slug": e.get("session_slug")},
        )
    return out


# the note the build adds to a row whose dating section a later act amended, where the amendment could not be read in
# full (azlex_tools.session_laws.amended_dates.unread_note): the row keeps the date as enacted, marked uncertain
_UNREAD_NOTE = re.compile(
    r"Laws \d{4}, [^;]*? amended the section that dates this change \([^)]*\), but the amendment could not be read in"
    r" full: [^;]*? The date shown is the one that section gave before the amendment, and may not be the date this"
    r" change took effect\."
)


def _unread_amendments(events: list[dict]) -> list[dict]:
    """One ``effective_uncertain`` caveat for each event whose basis carries the build's unread-amendment note, in the
    note's words, naming the act section; once for a note that two act sections share, word for word (42-1384: Laws
    1980, 2nd S.S., ch. 8, secs. 79 and 99, both dated by its sec. 83)."""
    out: list[dict] = []
    for e in events:
        if not isinstance(e, dict) or not (m := _UNREAD_NOTE.search(e.get("basis") or "")):
            continue
        if any(c["text"] == m.group(0) for c in out):
            continue
        out.append(
            caveat(
                "effective_uncertain",
                m.group(0),
                act={"year": e.get("year"), "chapter": e.get("chapter"), "act_section": e.get("act_section")},
            )
        )
    return out


# the note data/review/date_settlements.tsv adds to a change it settles (azlex_tools.session_laws.date_settlements
# .basis_note): who read it and the act's words, to the end of the basis or the build's next note
_SETTLED_NOTE = re.compile(
    r"effective date settled by reading the act's words, (?P<by>[^:]*): (?P<words>.*?)"
    r"(?=; effective date from |; as amended by |; Laws \d{4}, [^;]*? amended the section that dates|$)"
)

# the note the build adds where a later act dates these sections by name (amended_dates.cross_act): the day shown is
# that act's own ("effective date from sec. 11 of Laws 1995, ch. 1, which dates these sections of this act")
_NAMED_DATING = re.compile(
    r"effective date from sec\. [^;]*? of (?P<act>Laws \d{4}, (?:\d+\w\w S\.S\., )?ch\. \d+), which dates these sections"
    r" of this act"
)


def _dated_by_name(basis: str, by: list[tuple[str, int]]) -> list[tuple[str, int]]:
    """The acts of ``by`` (from ``_effective_date_amended_by``) left once those whose words date the change by name are
    taken out: the day shown is theirs, so they did not leave it unsure (15-824: Laws 1995, ch. 1, sec. 11)."""
    named = {m.group("act") for m in _NAMED_DATING.finditer(basis)}
    return [b for b in by if re.sub(r"\s*\(.*$", "", b[0]) not in named]


def _failed_text(con: sqlite3.Connection, failed: list[dict]) -> str:
    """The changes whose act waited on a condition that failed, one sentence per condition: the acts (or act sections)
    that waited on it named together, then the condition once (42-2003: three acts of 2018 waited on Proposition 305)."""
    by_why: dict[str, list[str]] = {}
    for e in failed:
        name = _act_label(con, {"id": e["act_id"], **e}) + (
            f", sec. {e['act_section']}," if e.get("condition_failed_part") else ""
        )
        names = by_why.setdefault(e["condition_failed"], [])
        if name not in names:
            names.append(name)
    parts = []
    for why, names in by_why.items():
        if len(names) == 1:
            parts.append(f"{names[0]} {why}")
        else:  # the names hold commas: a list of them is set off by semicolons
            names = [n.rstrip(",") for n in names]
            parts.append(f"{'; '.join(names[:-1])}; and {names[-1]} each {why}")
    n = sum(len(v) for v in by_why.values())
    if all(e.get("condition_failed_part") for e in failed):
        tail = "that change never took effect." if n == 1 else "those changes never took effect."
    else:
        tail = "its changes never took effect." if n == 1 else "their changes never took effect."
    return "; ".join(parts) + ": " + tail


def _settled_lead(by: str) -> str:
    """The served lead-in to a settlement row's words, from the file's settled_by ("read by machine, not checked by a
    person (the act's words, as the index holds them)"): who read the date and whose words follow, said once."""
    m = re.fullmatch(r"read by (?P<who>.+?), not checked by a person \((?P<whose>[^()]*?)'s words, as the index holds them\)", by)
    if not m:
        return f"the date was read from the act's words, {by}"
    whose = "the act" if m["whose"] == "the act" else m["whose"]
    return f"the date was read by {m['who']} from {whose}'s words and not checked by a person; the words, as the index holds them"


def _settled_dates(con: sqlite3.Connection, events: list[dict]) -> list[dict]:
    """One caveat for each event a row of the date settlements file settled or noted, in the row's own words: who
    read them, and the words. ``effective_uncertain`` where the row leaves the date uncertain, ``date_settled`` where it
    gives the day or notes it; none for a change that never took effect, which its own caveat names."""
    out: list[dict] = []
    for e in events:
        if not isinstance(e, dict) or e.get("never_took_effect") or not (m := _SETTLED_NOTE.search(e.get("basis") or "")):
            continue
        label = _act_label(con, {"id": e.get("act_id"), **e})
        out.append(
            caveat(
                "effective_uncertain" if e.get("uncertain") else "date_settled",
                f"{label}, sec. {e.get('act_section')}: {_settled_lead(m['by'])}: {m['words']}",
                act={"year": e.get("year"), "chapter": e.get("chapter"), "act_section": e.get("act_section")},
            )
        )
    return out


def _retroactive_in_part(events: list[dict]) -> list[dict]:
    """One ``retroactive_in_part`` caveat for each event whose basis carries the build's part note, in the note's words."""
    out: list[dict] = []
    for e in events:
        if not isinstance(e, dict) or not (m := _RETRO_PART_NOTE.search(e.get("basis") or "")):
            continue
        text = m.group(0)
        out.append(
            caveat(
                "retroactive_in_part",
                text[0].upper() + text[1:],
                act={
                    "year": e.get("year"),
                    "chapter": e.get("chapter"),
                    "session_slug": e.get("session_slug"),
                    "act_section": e.get("act_section"),
                },
            )
        )
    return out


def caveat(code: str, text: str, **extra) -> dict:
    assert code in CAVEAT_CODES, code
    return {"code": code, "text": text, **extra}


# a code before the A.R.S., as the index labels its sections: "AC1939 38-502", "RC1928 2158", "RS1913 Civil 2498"
_OLD_CODE_IN = re.compile(
    r"^\W*(?:(AC)\W*(1939)|(RC)\W*(1928)|(RS)\W*(1913|1901)\W*(Civil|Penal))\W*(?:Code\W*)?(?:§|¶|Sec\w*\.?|Par\w*\.?)?\s*"
    r"(\d[\w.-]*)\W*$",
    re.I,
)


def normalize_old_code(text) -> str | None:
    """ "RC1928 2158", "rs 1913 civil 2498", "AC1939 § 38-502" -> the index's label of that code's section."""
    m = _OLD_CODE_IN.match(str(text) if text is not None else "")
    if not m:
        return None
    code, year = next((m.group(i).upper(), m.group(i + 1)) for i in (1, 3, 5) if m.group(i))
    part = f" {m.group(7).capitalize()}" if m.group(7) else ""
    return f"{code}{year}{part} {m.group(8).lower()}"


def normalize_section(text) -> str | None:
    """'A.R.S. § 13-3601', 'ARS 13-3601.01', '13-3601 ' -> '13-3601'; None for an older code's label ("AC1939 38-502"
    is the 1939 Code's section, not A.R.S. 38-502: only get_section_history reads those)."""
    text = _DASHES.sub("-", str(text)) if text is not None else ""  # "13–3601": an en dash, em dash or minus sign
    if normalize_old_code(text):
        return None
    m = _SECTION_IN.search(text)
    return m.group(1) if m else None


_MEASURE_WORDS = {
    "bill": "B",
    "joint resolution": "JR",
    "concurrent resolution": "CR",
    "concurrent memorial": "CM",
    "joint memorial": "JM",
    "resolution": "R",
    "memorial": "M",
}


def normalize_bill(text: str) -> str | None:
    """ "H.B. 2001", "House Bill No. 2001" -> "HB2001"; a resolution or memorial keeps its kind: "HJR 2001",
    "House Joint Resolution 2001" -> "HJR2001", "S.C.M. 1003" -> "SCM1003"."""
    m = re.search(r"\b([SH])\.?\s*(B|C\.?\s*R|C\.?\s*M|J\.?\s*M|J\.?\s*R|R|M)\.?\s*(\d{1,4})\b", text or "", re.I)
    if m:
        return f"{m.group(1).upper()}{re.sub(r'[^A-Z]', '', m.group(2).upper())}{int(m.group(3))}"
    m = re.search(
        r"\b(Senate|House)\s+(Bill|Joint\s+Resolution|Concurrent\s+Resolution|Concurrent\s+Memorial|Joint\s+Memorial"
        r"|Resolution|Memorial)\s+(?:No\.?\s*)?(\d{1,4})",
        text or "",
        re.I,
    )
    if not m:
        return None
    return f"{m.group(1)[0].upper()}{_MEASURE_WORDS[' '.join(m.group(2).lower().split())]}{int(m.group(3))}"


def _bill_param(bill: str) -> str:
    """A tool's `bill` as the index stores it, the same in every tool: "H.B. 2001", "hb 2001", "House Bill No. 2001"
    -> "HB2001", "HCR 2004" -> "HCR2004" (normalize_bill); anything else upper-cased without spaces or dots."""
    return normalize_bill(str(bill)) or re.sub(r"[\s.]", "", str(bill)).upper()


def _resolution_chapter(bill: str | None) -> str | None:
    """The chapter key a resolution or memorial is indexed under: "HCR2004" -> "HCR-2004"; None for a bill."""
    m = re.fullmatch(r"([HS](?:JR|CR|CM|JM|R|M))(\d+)", bill or "")
    return f"{m.group(1)}-{m.group(2)}" if m else None


_RELATING = re.compile(r"\bRELATING\s+TO\b\s*", re.I)
_TAIL = re.compile(
    r"^(?:and\b|with\s+an\s+emergency|now,?\s+therefore|therefore\b|declaring\s+an\s+emergency|providing\s+(?:a\s+)?penalt)", re.I
)
_RUNNING_HEADER = re.compile(
    r"\.\s+(?:FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH)\s+(?:REGULAR|SPECIAL)\s+SESSION\b.*$", re.I | re.S
)
# the volume's legend for marked text, with the page number before it, leaked from the page foot (2019 ch. 318:
# "MEDICAL MARIJUANA. 2154 Additions are indicated hy UPPER CASE")
_LEGEND = re.compile(
    r"[.\s]+(?:\d{1,4}\s+)?(?:Changes or additions|Additions|Deletions)\b[^;]{0,20}\bindicated\b.*$", re.I | re.S
)


def act_subject(title_text: str | None) -> str | None:
    """The short subject of an act from its title: the last 'relating to' clause ("RELATING TO DOMESTIC VIOLENCE"),
    or, for titles without one (appropriations, early acts), the title's last clause. None when the title is empty."""
    t = (title_text or "").strip()
    if not t:
        return None
    # a "relating to" inside a repeal describes the repealed law ("to Repeal Paragraph 1324 ... Relating to Process
    # and Returns", 1912 ch. 49), not this act
    hits = [h for h in _RELATING.finditer(t) if not re.search(r"\brepeal", t[: h.start()].split(";")[-1], re.I)]
    clause = t[hits[-1].end() :] if hits else t
    if hits:
        clause = clause.split(";")[0]
    else:  # the last clause, unless it is only a tail ("and Making Appropriation Therefor", "with an Emergency Clause")
        parts = [p.strip() for p in clause.split(";") if p.strip()]
        last = parts[-1] if parts else ""
        clause = parts[0] if len(parts) > 1 and _TAIL.match(last) else last
    clause = _LEGEND.sub("", _RUNNING_HEADER.sub("", clause)).strip().rstrip(".").strip()
    return clause[:200] or None


def _subjects(rows: list[dict]) -> list[dict]:
    """Replace a joined title_text column with the derived subject."""
    for r in rows:
        r["subject"] = act_subject(r.pop("title_text", None))
    return rows


def _has_table(con: sqlite3.Connection, name: str) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (name,)).fetchone() is not None


def _rows(con: sqlite3.Connection, sql: str, params=()) -> list[dict]:
    return [dict(r) for r in con.execute(sql, params)]


def _dict_rows(con: sqlite3.Connection, sql: str, params=()) -> list[dict]:
    """``_rows`` on a connection whatever its row factory."""
    cur = con.execute(sql, params)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur]


def _meta(con: sqlite3.Connection) -> dict:
    return {k: json.loads(v) for k, v in con.execute("SELECT key, value FROM meta")}


def _built_on(con: sqlite3.Connection) -> str:
    """The day the index was built (meta built_at), else today: what had happened by then is what it can hold."""
    try:
        row = con.execute("SELECT value FROM meta WHERE key = 'built_at'").fetchone()
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        row = None
    try:
        return str(json.loads(row[0]))[:10] if row else dt.date.today().isoformat()
    except (ValueError, TypeError):
        return dt.date.today().isoformat()


def _sessions_without_acts(con: sqlite3.Connection, year_from: int = 1997, year_to: int = 9999) -> list[str]:
    """The sessions of ``year_from`` to ``year_to`` with acts to index and none indexed: not one the volume says
    enacted nothing (sessions.yaml's note), nor one not yet convened when the index was built."""
    built = _built_on(con)
    return [
        slug
        for slug, convened, note in con.execute(
            "SELECT slug, convened, source_note FROM sessions WHERE year >= ? AND year <= ? AND acts_indexed = 0"
            " ORDER BY year, slug",
            (year_from, year_to),
        )
        if _NO_LEGISLATION not in (note or "") and not (convened and str(convened)[:10] > built)
    ]


def _acts_indexed(con: sqlite3.Connection) -> dict:
    """How many sessions have acts in the index and the span of their years; the full roster is the coverage tool's."""
    n, lo, hi = con.execute("SELECT COUNT(*), MIN(year), MAX(year) FROM sessions WHERE acts_indexed > 0").fetchone()
    return {"sessions": n, "year_from": lo, "year_to": hi}


def _title_completeness(con: sqlite3.Connection, title: int | None) -> dict:
    if title is None:
        return {}
    return {
        str(r["compilation_year"]): {"archived": r["archived"], "listed": r["listed"]}
        for r in con.execute("SELECT compilation_year, archived, listed FROM coverage WHERE title = ? ORDER BY 1", (title,))
    }


def _compilation_years(con: sqlite3.Connection) -> list[int]:
    return [r[0] for r in con.execute("SELECT year FROM compilations ORDER BY year")]


def _general_effective(con: sqlite3.Connection, year: int) -> dt.date:
    r = con.execute("SELECT general_effective_date FROM sessions WHERE year = ? AND session LIKE '%Regular%'", (year,)).fetchone()
    if r and r[0]:
        return dt.date.fromisoformat(r[0])
    return dt.date(year, 9, 15)  # typical for Arizona when the session record is missing


def _post_effective_capture(con: sqlite3.Connection, sec: str, year: int, wayback_timestamp: str | None) -> dict | None:
    """A snapshot filed under `year` whose Wayback capture came on or after the next regular session's general
    effective date, when an act of that session in effect by the capture changed the section: azleg.gov may already
    have printed the next year's text (13-3112's 2010 snapshot, captured 2011-07-29, holds Laws 2011 ch. 85). From
    the capture date alone the filing is not wrong (in 1998-2001 azleg.gov often updated later), so this is a caution,
    not a refiling."""
    ts = wayback_timestamp or ""
    if not re.fullmatch(r"\d{8}\d*", ts):
        return None
    captured = f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}"
    if captured < _general_effective(con, year + 1).isoformat():
        return None
    acts = _rows(
        con,
        "SELECT DISTINCT e.year, e.session_slug, e.chapter, e.bill, e.action, e.effective FROM events e"
        " WHERE e.section = ? AND e.year = ? AND e.action != 'mention' AND e.effective IS NOT NULL AND e.effective <= ?"
        " ORDER BY e.effective, e.chapter",
        (sec, year + 1, captured),
    )
    if not acts:
        return None
    named = ", ".join(dict.fromkeys(f"Laws {a['year']}, ch. {a['chapter']}" for a in acts))
    return caveat(
        "snapshot_gap",
        f"The {year} snapshot of {sec} was captured on {captured}, after {named} took effect and changed it, so its "
        f"text may already be the {year + 1} text rather than the {year} compilation's. Compare it with that act "
        f"before quoting it as the law of {year}.",
        acts=acts,
        captured=captured,
    )


def _pre_effective_capture(con: sqlite3.Connection, sec: str, older: int, newer: int, row, versions: int) -> dict | None:
    """The newer side of a diff captured before an act that changes the section took effect: an act of a year after
    the older side's and no later than the newer side's, taking effect before the next regular session's general
    effective date (so within the newer compilation's year; a repeal set years ahead is not a late capture). The newer
    text does not yet hold that act's change, so the diff does not show it (28-3154's 1999 snapshot, captured
    1999-11-11, before Laws 1999, ch. 14 took effect on 2000-01-01, is the 1998 text word for word). Not where the
    newer year has more than one version: azleg.gov prints a delayed change as a version of its own. A caution about
    the pair, beside the text as filed."""
    captured = _capture_date([row])
    if not captured or newer <= older or versions > 1:
        return None
    acts = _rows(
        con,
        "SELECT DISTINCT e.year, e.session_slug, e.chapter, e.bill, e.action, e.effective FROM events e"
        " WHERE e.section = ? AND e.year > ? AND e.year <= ? AND e.action != 'mention' AND e.effective IS NOT NULL"
        " AND e.effective > ? AND e.effective < ? ORDER BY e.effective, e.chapter",
        (sec, older, newer, captured, _general_effective(con, newer + 1).isoformat()),
    )
    if not acts:
        return None
    named = " and ".join(dict.fromkeys(f"Laws {a['year']}, ch. {a['chapter']}" for a in acts))
    one = len({(a["year"], a["chapter"]) for a in acts}) == 1
    days = ", ".join(dict.fromkeys(a["effective"] for a in acts))
    text = (
        f"The {newer} text of {sec} was captured on {captured}, before {named} took effect ({days}), so it does not"
        f" show what {'that act' if one else 'those acts'} changed, and this diff leaves it out."
    )
    return caveat(
        "snapshot_gap",
        text,
        acts=acts,
        captured=captured,
    )


def _capture_date(rows: list) -> str | None:
    """The day the snapshot's earliest version was captured (its Wayback timestamp, else when it was fetched live)."""
    days = []
    for r in rows:
        ts, fetched = r["wayback_timestamp"] or "", r["fetched_at"] or ""
        if re.fullmatch(r"\d{8}\d*", ts):
            days.append(f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}")
        elif re.match(r"\d{4}-\d{2}-\d{2}", fetched):
            days.append(fetched[:10])
    return min(days) if days else None


def _has_column(con: sqlite3.Connection, table: str, column: str) -> bool:
    """A table's or view's column: an index built before it lacks it."""
    return any(r[1] == column for r in con.execute(f"PRAGMA table_info({table})"))


def _unset_applies_from(rows: list[dict]) -> list[dict]:
    """The applies_from key only on an event that has one (a retroactive change, or an act that applies from a date)."""
    for r in rows:
        if r.get("applies_from") is None:
            r.pop("applies_from", None)
    return rows


_CLAUSE_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November",
           "December")  # fmt: skip
_CLAUSE_DATE = re.compile(rf"({'|'.join(_CLAUSE_MONTHS)})\s+(\d{{1,2}}),?\s+(\d{{4}})")
_APPLIES_SENTENCE = re.compile(
    r"[^.;]*?\b(?:retroactiv\w*|appl(?:y|ies) to (?:taxable|tax) (?:years|periods)|applies? (?:from|to)\b)[^.]*\.", re.I
)
_APPLIES_WORDS = re.compile(
    r"\b(?:retroactiv\w*|appl(?:y|ies) to (?:taxable|tax) (?:years|periods)|applies? (?:from|to)\b)", re.I
)


def _applies_sentences(text: str):
    """The sentences _APPLIES_SENTENCE finds, as its finditer finds them, found from the words instead: its leading
    ``[^.;]*?`` is retried from every position of a long unit with few stops (2020 ch. 37's 177 sections took 2 s).
    A match runs from the last period or semicolon before the words (or where the search resumes) to the first period
    after them."""
    pos = 0
    while m := _APPLIES_WORDS.search(text, pos):
        end = text.find(".", m.end())
        if end < 0:
            return
        start = max(text.rfind(".", pos, m.start()), text.rfind(";", pos, m.start())) + 1 or pos
        yield text[max(start, pos) : end + 1]
        pos = end + 1


_CLAUSE_HEADING = re.compile(
    r"\A(?:(?:Retroactiv(?:ity|e application)|Effective dates?|Applicability|Application|Purpose)\s*[;:,.]?\s*(?:and\s+)?)+",
    re.I,
)


_ACT_SUBJECT = re.compile(r"\b(?:This act|The provisions of this act|Sections? [\w ,.-]{1,80}? of this act)\b", re.I)


def _act_applies_clause(con: sqlite3.Connection, act_id: int, applies_from: str) -> dict | None:
    """The act's own sentence giving the date it applies from ("This act applies retroactively to taxable years
    beginning from and after December 31, 2005"): the first one in its text naming that date, or the day before it
    ("from and after"); None where no sentence names it."""
    try:
        want = dt.date.fromisoformat(applies_from)
        units = con.execute("SELECT number, page_first, body_z FROM act_units WHERE act_id = ? ORDER BY id", (act_id,))
    except (ValueError, sqlite3.OperationalError):
        return None
    for number, page, body in units:
        # the unit opens with its number and heading ("Sec. 2. Effective date"), not part of the sentence; the heading
        # read can run on into the sentence, so only its usual words are taken off
        text = re.sub(r"\A\s*Sec\.\s*\w+\.\s*", "", re.sub(r"\s+", " ", unz(body)))
        text = _CLAUSE_HEADING.sub("", text)
        for found in _applies_sentences(text):
            # the act's own sentence, from its subject ("This act", "The provisions of this act", "Sections 1 and 2 of
            # this act"): not a definition or a transition rule naming a date (a "financing statement ... before")
            if not (subject := _ACT_SUBJECT.search(found)):
                continue
            sentence = found[subject.start() :]
            for d in _CLAUSE_DATE.finditer(sentence):
                try:
                    got = dt.date(int(d[3]), _CLAUSE_MONTHS.index(d[1]) + 1, int(d[2]))
                except ValueError:
                    continue
                if want in (got, got + dt.timedelta(days=1)):
                    return {"text": sentence.strip(" \"'"), "act_section": number, "page": page}
    return None


def _applies_from_source(con: sqlite3.Connection, events: list[dict]) -> list[dict]:
    """An event whose applies_from date is its act's and that shows no clause of its own gets the act's own sentence
    beside it (``applies_from_clause``): the date is not left without its source. The event's kind is left as it is."""
    found: dict[int, dict | None] = {}
    for e in events:
        if not e.get("applies_from") or e.get("clause") or not e.get("act_id"):
            continue
        if e["act_id"] not in found:
            row = con.execute("SELECT applies_from FROM acts WHERE id = ?", (e["act_id"],)).fetchone()
            act_from = row[0] if row else None
            found[e["act_id"]] = _act_applies_clause(con, e["act_id"], act_from) if act_from else None
            found[e["act_id"]] = found[e["act_id"]] and {**found[e["act_id"]], "applies_from": act_from}  # pyright: ignore[reportGeneralTypeIssues]
        got = found[e["act_id"]]
        if got and got["applies_from"] == e["applies_from"]:
            e["applies_from_clause"] = {k: got[k] for k in ("text", "act_section", "page")}
    return events


def _refilings(con: sqlite3.Connection, sec: str) -> list[dict]:
    """The section's Wayback snapshots the index refiled because they hold the next year's text (index.py,
    refile_late_snapshots)."""
    if not _has_table(con, "refiled_snapshots"):
        return []
    return _rows(con, "SELECT * FROM refiled_snapshots WHERE section = ? ORDER BY from_year", (sec,))


def _captured(ts: str | None) -> str:
    ts = ts or ""
    return f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}" if len(ts) >= 8 else "an unknown date"


def _refiled_caveat(sec: str, r: dict) -> dict:
    """In words what a refiling did and on what evidence: the share of the amending act's new wording the capture holds."""
    words = f"{r['found']} of the {r['new_runs']} four-word runs that act's new wording adds"
    if r["action"] == "moved":
        text = (
            f"The {r['to_year']} snapshot of {sec} is a Wayback capture of {_captured(r['wayback_timestamp'])}, which by "
            f"its date would be filed under {r['from_year']}. It already carries {r['act']} ({words}), so it is given as "
            f"the {r['to_year']} text. Its archive file is still under {r['from_year']}."
        )
    else:
        text = (
            f"The Wayback capture of {sec} of {_captured(r['wayback_timestamp'])}, which by its date would be the "
            f"{r['from_year']} snapshot, already carries {r['act']} ({words}). The {r['to_year']} compilation has its "
            f"own snapshot, so this capture is not used, and {r['from_year']} has no snapshot of {sec}."
        )
    return caveat(
        "refiled_snapshot",
        text,
        from_year=r["from_year"],
        to_year=r["to_year"],
        action=r["action"],
        act=r["act"],
        captured=_captured(r["wayback_timestamp"]),
    )


def _refiled_capture(r: dict) -> dict:
    return {"from_year": r["from_year"], "file": r["file"], "act": r["act"], "new_runs": r["new_runs"], "found": r["found"]}


# a compilation holding this share of a title's listed sections speaks for the listing (2026: 1,702 of 1,703 in title 28)
_LISTING_HELD = 0.99


def _not_in_complete_listing(completeness: dict, title, sec: str, chosen: int, target: int) -> dict | None:
    """A later compilation, at or before the year asked, holds every section azleg.gov listed for the title, and this
    section is not among them: azleg.gov no longer listed it (8-526.01 and 36-1803 in 2026), so it was most likely
    repealed, renumbered or moved after the snapshot returned, not left unchanged."""
    later = [
        int(y)
        for y, c in completeness.items()
        if str(y).isdigit()
        and chosen < int(y) <= target
        and c.get("listed")
        and (c.get("archived") or 0) >= _LISTING_HELD * c["listed"]
    ]
    if not later:
        return None
    # a compilation holding every listed section first; one short of a few only where none does
    full = [y for y in later if completeness[str(y)]["archived"] >= completeness[str(y)]["listed"]]
    y = min(full or later)
    c = completeness[str(y)]
    if full:
        held = f"The {y} compilation holds every section azleg.gov listed for title {title}, and {sec} is not among them"
    else:  # 28, 29, 41 and 49 in 2026: a handful listed but not archived, of which this could be one
        held = (
            f"The {y} compilation holds {c['archived']} of the {c['listed']} sections azleg.gov listed for title {title}, "
            f"and {sec} is not among them (unless it is one of the {c['listed'] - c['archived']} not archived)"
        )
    return caveat(
        "snapshot_gap",
        f"{held}: azleg.gov most likely no longer listed it then, so it was probably repealed, renumbered or moved "
        f"after {chosen}. Its history may name the act.",
        not_listed_in=y,
    )


def resolve_year(con: sqlite3.Connection, as_of) -> tuple[int, str]:
    """(target compilation year, how it was derived)."""
    years = _compilation_years(con)
    if as_of is None or as_of == "":
        return max(years), "latest compilation present"
    s = str(as_of).strip()
    if re.fullmatch(r"\d{4}", s):
        return int(s), f"compiled after the {s} regular session"
    try:
        d = dt.date.fromisoformat(s)
    except ValueError:
        raise ValueError(f'as_of {as_of!r} is neither a year ("2003") nor a date ("2003-06-30")') from None
    # every year in the archive's span counts, not only years with a snapshot: the law as of a
    # date is the compilation of the last regular session whose general effective date has passed
    span = range(min(years), max(max(years), d.year) + 1)
    eligible = [y for y in span if _general_effective(con, y) <= d]
    if not eligible:
        return min(years), f"{d} precedes every compilation; using the earliest"
    return max(eligible), f"last regular session whose general effective date is on or before {d}"


def _truncate(text: str, max_chars: int, offset: int = 0) -> tuple[str, bool]:
    # a page of at least one character from offset 0 on: a negative or zero size would page forever
    max_chars = int(max_chars) if max_chars and int(max_chars) > 0 else DEFAULT_MAX_CHARS
    offset = max(int(offset or 0), 0)
    chunk = text[offset : offset + max_chars]
    return chunk, offset + max_chars < len(text)


def _version_row(r: sqlite3.Row | dict, body: bool = True, max_chars: int = DEFAULT_MAX_CHARS) -> tuple[dict, bool]:
    d = dict(r)
    blob = d.pop("body_z", None)
    truncated = False
    if body:
        text = unz(blob)
        d["body"], truncated = _truncate(text, max_chars)
    d["capture"] = {
        "source": d.get("source"),
        "wayback_timestamp": d.get("wayback_timestamp"),
        "creation_date": d.get("creation_date"),
        "fetched_at": d.get("fetched_at"),
        "source_url": d.get("source_url"),
    }
    if d.get("section") and d.get("compilation_year"):
        d["capture"]["citation"] = citations.snapshot(d["section"], d["compilation_year"], d["capture"])
    return d, truncated


def _volume(con: sqlite3.Connection, *, node_id=None, slug=None, vdir=None) -> dict | None:
    """A Session Laws volume by its Arizona Memory item, or by session and folder, or a legislative journal by its
    item; None in an index built before the volumes table, or for a volume it doesn't list."""
    try:
        if node_id is not None:
            r = con.execute("SELECT * FROM volumes WHERE node_id = ? ORDER BY session_slug LIMIT 1", (str(node_id),)).fetchone()
        else:
            r = con.execute("SELECT * FROM volumes WHERE session_slug = ? AND dir = ?", (slug, vdir)).fetchone()
        if r is None and node_id is not None:  # a legislative journal a roster was read from
            r = con.execute("SELECT * FROM journals WHERE node_id = ?", (str(node_id),)).fetchone()
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return None
    return dict(r) if r else None


def _page_citations(con: sqlite3.Connection, slug: str, pages: Sequence[object] | None) -> list[str]:
    """Citations for printed pages, one per volume with its pages as runs. A page is "<volume folder>/pNNNN" or, in
    the officials lists, "<Arizona Memory item> pN" ("house-journal-2025 pN" for a journal the chamber posts); a veto
    letter azleg.gov posts is cited by its URL. An entry that is not a string (an index that holds a page entry as a
    bare number) is left out."""
    by_vol: dict[tuple[str, str], list[int]] = {}
    refs = [ref for ref in pages or [] if isinstance(ref, str)]
    out = [citations.veto_letter(ref) for ref in refs if ref.startswith("https://")]  # azlex_tools.governor.govlettr
    for ref in refs:
        m = re.fullmatch(r"(.+)/p(\d+)|(\d+|[a-z]+-journal-\d{4}) p(\d+)", ref)  # an item, or a journal posted
        if m:
            key = ("dir", m.group(1)) if m.group(1) else ("node", m.group(3))
            by_vol.setdefault(key, []).append(int(m.group(2) or m.group(4)))
    for (how, ref), nums in by_vol.items():
        vol = _volume(con, slug=slug, vdir=ref) if how == "dir" else _volume(con, node_id=ref)
        c = citations.volume(vol, pages=nums)
        if c:
            out.append(c)
    return out


# bases that make a repeal event no evidence the section left the law: a number the index repaired from a misread
# one (index.py, "section read as 15-982; 15-902 is the number the compilations know") and a version made by the
# same act (acts._BASIS, "as amended by this act")
_REPEAL_NOT_EVIDENCE = re.compile(
    r"^section read as |^as (?:amended|added|renumbered|transferred|redesignated) by (?:section \d+ of )?this act\b"
)


def _event_order(a: dict, general: dict | None = None) -> tuple:
    """Acts of one year in the order they took effect, then by chapter as a number (ch. 3 before ch. 170; a
    ballot measure, "PROP-201", after the chapters). An act with no date of its own takes its session's
    general effective date (``general``: {session slug: date})."""
    ch = a.get("chapter") or ""
    num = (0, int(ch)) if ch.isdigit() else (1, int(re.sub(r"\D", "", ch) or 0))
    return a["year"], a.get("effective") or (general or {}).get(a.get("session_slug")) or "", num


def _effective_year(a: dict) -> int:
    return int(a["effective"][:4]) if a.get("effective") else a["year"]


def _own_temporary_section(rep: dict, changes: list[dict]) -> bool:
    """A repeal "as added (or amended) by this act" of a section the act added or amended once and changed no other
    way, from a later date than that change (Laws 2022 ch. 314: sec. 5 adds 41-703.01, sec. 6 repeals it "as added by
    this act" from and after June 30, 2026; Laws 2022 ch. 285 amends 15-951 and repeals it "as amended by this act"
    from and after June 30, 2023): the section's own sunset, not the end of one version of several."""
    if not re.match(r"as (?:added|amended) by (?:section \d+ of )?this act\b", rep.get("basis") or "") or not rep.get(
        "effective"
    ):
        return False
    if rep.get("own_sunset"):  # get_section's gap acts: the add came before the snapshot (_mark_own_sunsets)
        return True
    same = [
        a
        for a in changes
        if (a["year"], a.get("session_slug"), a["chapter"]) == (rep["year"], rep.get("session_slug"), rep["chapter"])
        and a["action"] != "repeal"
    ]
    return (
        len(same) == 1
        and same[0]["action"] in ("add", "amend")
        and bool(same[0].get("effective"))
        and same[0]["effective"] < rep["effective"]
    )


# a repeal that names one version of a section by the act that made it: "Section 15-1401, Arizona Revised Statutes, as
# amended by Laws 1997, chapter 300, section 10, is repealed" (Laws 1998, ch. 113, sec. 6)
_VERSION_REPEALED = re.compile(r"(?:^|; )(?:the version )?(as (?:amended|added) by Laws \d{4}\b[^;]*)")
# a repeal of the version "as amended by section 4 of this act": the act's own amendment, read as a Laws citation
_THIS_ACT_VERSION = re.compile(r"\bas\s+(amended|added)\s+by\s+(?:section|§)\s*(\d+)\s+of\s+this\s+act\b", re.I)


def _this_act_version(con: sqlite3.Connection, sec: str, e: dict) -> str | None:
    """The basis of a repeal of the version "as amended by section 4 of this act" written as the version repeal it is
    ("the version as amended by Laws 1993, chapter 112, section 4"), where an amendment of the section takes effect the
    day of the repeal: the versions change places that day (18-217: 1993 ch. 112 sec. 20 repeals the version its sec. 4
    amended from July 2, 1994, the day 1992 ch. 335 sec. 3 and 1993 ch. 112 sec. 5 amend it). None for any other
    repeal: one "as added by section 5 of this act" with no such amendment ends the section (28-1009.01)."""
    if e.get("action") != "repeal" or not e.get("effective") or not e.get("act_id"):
        return None
    if not (m := _THIS_ACT_VERSION.search(e.get("basis") or "")):
        return None
    if not con.execute(
        "SELECT 1 FROM events WHERE section = ? AND action = 'amend' AND effective = ? LIMIT 1", (sec, e["effective"])
    ).fetchone():
        return None
    return f"the version as {m[1].lower()} by Laws {e['year']}, chapter {e['chapter']}, section {m[2]}"


# what shows a section outlived a repeal: another act's later change of it (an add is a new section, not this one)
_CONTINUES = ("amend", "renumber", "repeal")


def _continued_outside(e: dict, era: dict) -> bool:
    """Whether what shows version repeal ``e``'s section went on lies outside ``e``'s era, so is of the section that
    held the number after it (42-136: the earlier section ends in 1985; Laws 1987, ch. 181 amends the one added then)."""
    by = e.get("_continued_by")
    if isinstance(by, int):
        return by >= era["until"]
    # an event of the era, of its last year at the latest (20-1002's era ends in 1975 and holds Laws 1976, ch. 150's
    # repeal of one of its versions: no evidence it went on)
    return by is not None and (not any(f is by for f in era["events"]) or by["year"] > era["until"])


def _versions_text(con: sqlite3.Connection, versions: list[dict], eras: list[dict]) -> str:
    """The multiple_versions caveat: each version repeal's note, those in a reused-number era said of the earlier
    section that held the number."""

    def said(e: dict) -> str | None:
        line = f"{_act_label(con, {'id': e['act_id'], **e})}, sec. {e['act_section']} {e['note']}"
        era = next((x for x in eras if any(f is e for f in x["events"])), None)
        if not era:
            return line
        # what shows it continued must lie in that era: evidence from the era after is of the current section (42-136:
        # the earlier section ends in 1985; Laws 1987, ch. 181's amendment is of the section re-added then)
        if _continued_outside(e, era):
            return None
        return f"of the earlier section under this number (before {era['until']}), {line}"

    text = "; ".join(dict.fromkeys(x for e in versions if (x := said(e))))
    if not text:
        return ""
    return (
        text[:1].upper()
        + text[1:]
        + '. A repeal that names one version ("as amended by Laws ...") ended that version only; the history '
        "marks each such repeal."
    )


def _mark_version_repeals(con: sqlite3.Connection, events: list[dict], snaps: list[dict], plainest: bool = True) -> list[dict]:
    """The repeals among ``events`` (in history order) that ended one version of the section, not the section: the
    repeal names the version ("as amended by Laws 1997, chapter 300, section 10") and the section went on, another
    act changing it later, or a compilation after the repeal's year holding it, with no add between. Each such event
    gets ``version_only`` (the version named, and what shows the section continued) and ``note``; returns them."""
    marked = []
    for i, e in enumerate(events):
        if e["action"] != "repeal" or not (m := _VERSION_REPEALED.search(e.get("basis") or "")):
            continue
        act = (e["year"], e.get("session_slug"), e["chapter"])
        # the change whose version this repeals is no evidence the section outlived it (42-177: 1995 ch. 249 sec. 19
        # repeals it "as amended by Laws 1994, chapter 323, section 25", which is not to show it went on)
        named = _versions_named(m.group(1)) if plainest else set()

        def cited(f: dict) -> bool:
            return (f["year"], str(f["chapter"]), str(f.get("act_section") or "")) in named

        shown, earlier_act, whole = None, False, False
        year: dict | int | None = None  # the event that shows the section continued, or the compilation's year
        fallback: dict | None = None
        # another act's amendment of the same date that the order puts before the repeal shows the section went on that
        # day (38-921: 1973 ch. 172 amends it the day ch. 157 repeals the version as amended by 1972 ch. 192)
        same_day = (
            next(
                (
                    f
                    for kind in ("amend", "renumber")
                    for f in events[:i]
                    if f["action"] == kind
                    and not cited(f)
                    and (f["year"], f.get("session_slug"), f["chapter"]) != act
                    and f.get("effective")
                    and f.get("effective") == e.get("effective")
                    and not any(
                        g["action"] in ("add", "renumber_in")
                        and (g["year"], g.get("session_slug"), g["chapter"]) == (f["year"], f.get("session_slug"), f["chapter"])
                        for g in events
                    )
                ),
                None,
            )
            if plainest
            else None
        )
        for f in events[i + 1 :]:
            # (nor a change a later act cancelled before its date: it never showed the section going on)
            if (
                (f["year"], f.get("session_slug"), f["chapter"]) == act
                or f["action"] == "mention"
                or cited(f)
                or f.get("never_took_effect")
            ):
                continue
            # the next other act's change decides, by what it does most plainly to the section: an amendment before its
            # repeal of another version (2016 ch. 79 amends one version and repeals the other); an add (or anything
            # else) is not this section going on
            key = (f["year"], f.get("session_slug"), f["chapter"])
            its = [g for g in events[i + 1 :] if (g["year"], g.get("session_slug"), g["chapter"]) == key and not cited(g)]
            if plainest:  # (the reused-number eras read the act's first change, as in 0.1.0)
                adds = [g for g in its if g["action"] in ("add", "renumber_in")]
                # another act that only adds the section on the repeal's date (or with no date, that year) is a
                # version of that day, not the section's end (36-436.03: 1981 ch. 320; 28-5709: 1997 ch. 8): look past it
                if (
                    adds
                    and len(adds) == len(its)
                    and all((g.get("effective") or None) in (e.get("effective"), None) and g["year"] == e["year"] for g in adds)
                ):
                    continue
                # an act that adds or renumbers into the section begins it again (13-604.01: 2026 ch. 109 adds a new
                # section and repeals it later; 28-453: 1995 ch. 132 enacts title 28 anew): no continuation, unless it
                # also amends it
                if adds:
                    # an act that also amends it shows it went on by that amendment (1992 ch. 299 of 49-480); one that
                    # adds it without amending it begins it again
                    # one that repeals the section by number before enacting a new one shows the section stood until then
                    # (1990 ch. 339 secs. 15 and 16 of 32-1432)
                    # (not the act's own later repeal of the section it adds: 13-604.01, 2026 ch. 109 sec. 2, from
                    # October 1, 2028, ends the new section, not the old one)
                    f = next(
                        (g for g in its if g["action"] == "amend"),
                        next(
                            (
                                g
                                for g in its
                                if _whole_repeal(g)
                                and g["year"] >= e["year"]
                                and (g.get("effective") or "") <= min((a.get("effective") or "") for a in adds)
                            ),
                            adds[0],
                        ),
                    )
                else:
                    f = next((g for kind in _CONTINUES for g in its if g["action"] == kind), f)
                    # an act that only repeals another version shows it less plainly than a later act's amendment:
                    # keep it, and look on (15-342: 2011 ch. 238 of that day, 2012 ch. 167's amendment)
                    if f["action"] == "repeal":
                        fallback = fallback or f
                        continue
            if f["action"] in _CONTINUES:
                shown = {"act": _act_label(con, {"id": f["act_id"], "kind": f.get("act_kind"), **f}), "action": f["action"]}
                year = f
                whole = plainest and _whole_repeal(f)
                earlier_act = f["year"] < e["year"]  # an earlier act whose change takes effect after the repeal
            break
        if shown is None and fallback:
            shown = {
                "act": _act_label(con, {"id": fallback["act_id"], "kind": fallback.get("act_kind"), **fallback}),
                "action": "repeal",
            }
            year = fallback
            earlier_act = fallback["year"] < e["year"]
            whole = _whole_repeal(fallback)
        # (only where nothing later, or only a later version repeal, shows it: the new order put that day's amendment first)
        if same_day and (shown is None or shown["action"] == "repeal"):
            shown = {
                "act": _act_label(con, {"id": same_day["act_id"], "kind": same_day.get("act_kind"), **same_day}),
                "action": same_day["action"],
            }
            year = same_day
            earlier_act, whole = False, False
        else:
            same_day = None
        if shown is None:
            readd = min((f["year"] for f in events[i + 1 :] if f["action"] in ("add", "renumber_in")), default=None)
            later = [
                s["compilation_year"]
                for s in snaps
                if s["compilation_year"] > _effective_year(e) and (readd is None or s["compilation_year"] < readd)
            ]
            if later:
                shown = {"compilation": min(later)}
                year = min(later)  # a compilation's year
        # the repeal's own act amending another version of the section (1995 ch. 249 secs. 18 and 19 of 42-177; 2016 ch.
        # 79): where nothing else, nor a compilation, shows it
        own = (
            next(
                (
                    g
                    for g in events
                    if g is not e
                    and g["action"] == "amend"
                    and (g["year"], g.get("session_slug"), g["chapter"]) == act
                    and not cited(g)
                ),
                None,
            )
            if plainest
            else None
        )
        if own and shown is None:
            shown, earlier_act, whole = {"act": "the same act", "action": "amend"}, False, False
            year = own
            same_day = None
        if shown is None:
            continue
        version = m.group(1).strip(" ,")
        how = (
            "the same act amended another version of it"
            if shown.get("act") == "the same act"
            else f"{shown['act']} {'repealed' if whole else _ACTION_PAST.get(shown['action'], shown['action'])} it "
            + ("the same day" if same_day else "with a later effective date" if earlier_act else "later")
            if "act" in shown
            else f"the {shown['compilation']} compilation holds it"
        )
        e["version_only"] = {"version": version, "section_continued": shown}
        e["_continued_by"] = year  # read while the history is built, then removed
        e["note"] = f"repealed the version of {e.get('section') or 'this section'} {version}; the section continued ({how})"
        marked.append(e)
    return marked


def _versions_named(version: str) -> set[tuple[int, str, str]]:
    """The (year, chapter, act section) changes a version repeal's "as amended by Laws 1994, chapter 323, section 25"
    (or "... sections 5 and 6", "... chapter 2, section 3 and chapter 4, section 5") names."""
    out = set()
    for law in re.split(r"(?=\bLaws \d{4}\b)", version):
        if not (y := re.match(r"Laws (\d{4})\b", law)):
            continue
        for ch in re.finditer(r"chapter (\w+), sections? ((?:\d+[\w.]*(?:,? (?:and|through) |, )?)+)", law):
            nums = re.findall(r"\d+[\w.]*", ch[2])
            if " through " in ch[2] and len(nums) == 2 and nums[0].isdigit() and nums[1].isdigit():
                nums = [str(n) for n in range(int(nums[0]), int(nums[1]) + 1)]
            out |= {(int(y[1]), ch[1], n) for n in nums}
    return out


def _whole_repeal(e: dict) -> bool:
    """A repeal of the section by its number: not of one version, nor with its chapter or article."""
    return e["action"] == "repeal" and not _VERSION_REPEALED.search(e.get("basis") or "") and not e.get("scope")


_ACTION_PAST = {"amend": "amended", "renumber": "renumbered", "repeal": "repealed a version of"}


def _renumbered_after(acts: list[dict], general: dict | None = None) -> dict | None:
    """The act that renumbered the section, if the last change after the snapshot is a renumber to a known number and
    that act changed the section no other way (no number reused: 26-113, renumbered 26-104 by Laws 2015 ch. 208)."""
    changes = sorted((a for a in acts if a["action"] != "mention"), key=lambda a: _event_order(a, general))
    last = changes[-1] if changes else None
    if not last or last["action"] != "renumber" or not last.get("new_number"):
        return None
    same = (last["year"], last.get("session_slug"), last["chapter"])
    if any((a["year"], a.get("session_slug"), a["chapter"]) == same and a["action"] != "renumber" for a in changes):
        return None
    return last


# a condition on the voters' approval of a referred measure: "do not become effective unless the Constitution of
# Arizona is amended as prescribed in Senate concurrent resolution 1023, fifty-third legislature, ..." (2017 ch. 163)
_ON_RESOLUTION = re.compile(
    r"\b(?:unless|only\s+if)\b[^.]{0,200}?\b(House|Senate)\s+concurrent\s+resolution\s+(?:No\.\s*)?(\d{3,4})\b", re.I
)


def _condition_measure(con: sqlite3.Connection, act_id: int) -> dict | None:
    """The referred measure an act's conditional enactment waits on (a concurrent resolution of the act's own session,
    put to the voters), with the vote as the index holds it (_referred); None if the condition is anything else."""
    try:
        act = con.execute("SELECT session_slug FROM acts WHERE id = ?", (act_id,)).fetchone()
        bodies = con.execute("SELECT body_z FROM act_units WHERE act_id = ? AND kind = 'conditional'", (act_id,)).fetchall()
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return None
    found = {(m.group(1)[0].upper(), m.group(2)) for b in bodies for m in _ON_RESOLUTION.finditer(re.sub(r"\s+", " ", unz(b[0])))}
    if not act or len(found) != 1:
        return None
    house, number = found.pop()
    res = con.execute(
        "SELECT id FROM acts WHERE kind = 'resolution' AND session_slug = ? AND chapter = ?",
        (act[0], f"{house}CR-{number}"),
    ).fetchone()
    referred = _referred(con, res[0]) if res else None
    return referred if referred and referred["passed"] is not None else None


def _mark_conditions(con: sqlite3.Connection, sec: str, gap_acts: list[dict]) -> None:
    """On a gap act's repeal on a condition: the condition's clause (condition), and, where the condition is the voters'
    approval of a referred measure the index holds the vote of, whether it was met (condition_met, condition_failed)."""
    for a in gap_acts:
        if a["action"] != "repeal" or a.get("effective_kind") != "conditional" or not a.get("act_id"):
            continue
        row = con.execute(
            "SELECT clause FROM events WHERE act_id = ? AND section = ? AND action = 'repeal'", (a["act_id"], sec)
        ).fetchone()
        if row and row[0] and not row[0].startswith("Legislative Council"):  # not Council's bare "COND"
            a["condition"] = row[0]
        if m := _condition_measure(con, a["act_id"]):
            vote = f"the voters {'approved' if m['passed'] else 'rejected'} Proposition {m['proposition']} ({m['election']})"
            a["condition_met" if m["passed"] else "condition_failed"] = vote


def _repealed_on_unknown_condition(acts: list[dict], general: dict | None = None) -> dict | None:
    """The last change after the snapshot, if it is a repeal on a condition not known to be met or failed."""
    changes = sorted((a for a in acts if a["action"] != "mention"), key=lambda a: _event_order(a, general))
    last = changes[-1] if changes else None
    if (
        last
        and last["action"] == "repeal"
        and last.get("effective_kind") == "conditional"
        and not last.get("condition_met")
        and not last.get("condition_failed")
    ):
        return last
    return None


def _dates_moved(con: sqlite3.Connection, sec: str, captured: str, upto: int) -> dict | None:
    """A change of the section by an act whose effective-date section a later act amended, where the date matters to
    the snapshot returned: the date the index gives is after the capture, or the latest amendment came in the year of
    the capture or the year before, so a postponement may still be pending (41-1712: Laws 2022 ch. 311 gives 2025-07-01,
    moved by Laws 2024 ch. 213 and Laws 2026 ch. 130; the 2026 compilation prints "Eff. 7/1/27")."""
    found = []
    for e in _rows(
        con,
        "SELECT e.year, e.session_slug, e.chapter, e.bill, a.kind, e.act_id, e.action, e.effective, e.effective_kind"
        " FROM events e JOIN acts a ON a.id = e.act_id"
        " WHERE e.section = ? AND e.action != 'mention' AND e.effective_kind = 'stated' AND e.year <= ?",
        (sec, upto),
    ):
        if not (by := _effective_date_amended_by(con, e, upto)):
            continue
        if (e["effective"] or "") > captured or max(y for _, y in by) >= int(captured[:4]) - 1:
            found.append(
                f"{', '.join(b for b, _ in by)} amended the effective-date section of {_act_label(con, e)}, which dates "
                f"its change of {sec} {e['effective']}"
            )
    if not found:
        return None
    return caveat(
        "effective_uncertain",
        "; ".join(dict.fromkeys(found)) + ": the date may have moved, so the date shown may not be the one in force. "
        "Check the later act.",
    )


def _restated_by(con: sqlite3.Connection, e: dict) -> tuple[dict, dict] | None:
    """A later act's section that amended event ``e``'s act section and makes the same change again with its own date
    (1997 2nd special session ch. 4 sec. 44 amended Laws 1997 ch. 220 sec. 59, whose renumberings it restates from
    July 1, 1998): (that act section, {date, kind} it gives), the later of two; None where no act did."""
    try:
        row = con.execute(
            "SELECT b.act_id, b.session_slug, b.year, b.chapter, b.act_section, b.effective, b.effective_kind"
            " FROM act_sections s JOIN events b ON b.act_id = s.act_id AND b.act_section = s.act_section"
            " WHERE s.target_kind = 'session_law' AND s.action = 'amend' AND s.target_act_id = ? AND s.target_section = ?"
            " AND b.section = ? AND b.action = ? AND b.new_number IS ? AND b.act_id != ?"
            " ORDER BY b.year DESC, b.act_id DESC LIMIT 1",
            (e["act_id"], e["act_section"], e["section"], e["action"], e.get("new_number"), e["act_id"]),
        ).fetchone()
    except sqlite3.OperationalError as err:  # an index built before target_act_id
        _schema_gap(err)
        return None
    if not row:
        return None
    by = {k: row[k] for k in ("session_slug", "year", "chapter", "act_section", "act_id")}
    return by, {"date": row["effective"], "kind": row["effective_kind"]}


def _effective_date_amended_by(con: sqlite3.Connection, e: dict, upto: int = 9999) -> list[tuple[str, int]]:
    """The later acts, of ``upto`` or before, that amended the act section giving the date of event ``e``'s act (its
    "Effective date" section): the date may have moved (Laws 2022 ch. 311 sec. 10, amended by Laws 2024 ch. 213 and Laws
    2026 ch. 130; Laws 2018 ch. 287 sec. 9, by Laws 2019 ch. 5). The new date is not read."""
    if e.get("effective_kind") != "stated" or not e.get("act_id"):
        return []
    slug = e.get("session_slug") or ""
    sp = re.match(r"\d+\w\w-legislature-(\d+)\w\w-special-session", slug)
    session = f"special-{sp.group(1)}" if sp else "regular"
    try:
        rows = con.execute(
            "SELECT DISTINCT b.year, b.session_slug, b.chapter, b.kind FROM act_units u"
            " JOIN act_sections s ON s.target_section = u.number AND s.action != 'repeal'"
            " AND (s.target_act_id = u.act_id OR s.target_act_id IS NULL AND s.target_year = ? AND s.target_session = ?"
            " AND s.target_chapter = ?)"
            " JOIN acts b ON b.id = s.act_id"
            " WHERE u.act_id = ? AND u.kind = 'effective_date' AND b.id != u.act_id AND b.year >= ? AND b.year <= ?"
            " ORDER BY b.year, b.chapter",
            (e["year"], session, e["chapter"], e["act_id"], e["year"], upto),
        ).fetchall()
    except sqlite3.OperationalError as err:
        _schema_gap(err)
        return []
    # an amendment made only after the date had passed did not move it; once one came before, the date is not known
    # and every later one counts (Laws 2022 ch. 311: 2025-07-01, moved by 2024 ch. 213, again by 2026 ch. 130)
    if not rows or rows[0]["year"] > int((e.get("effective") or "9999")[:4]):
        return []
    return list(dict.fromkeys((_act_label(con, dict(r)), r["year"]) for r in rows))


def _mark_own_sunsets(con: sqlite3.Connection, sec: str, gap_acts: list[dict]) -> None:
    """Mark (own_sunset) a gap act's repeal "as added (or amended) by this act" where that act added or amended the
    section once, from an earlier date, and changed it no other way, that change being before the snapshot and so not
    among the gap acts."""
    for a in gap_acts:
        if (
            a["action"] != "repeal"
            or not a.get("act_id")
            or not re.match(r"as (?:added|amended) by (?:section \d+ of )?this act\b", a.get("basis") or "")
        ):
            continue
        own = con.execute(
            "SELECT action, effective FROM events WHERE act_id = ? AND section = ? AND action NOT IN ('repeal', 'mention')",
            (a["act_id"], sec),
        ).fetchall()
        if len(own) == 1 and own[0][0] in ("add", "amend") and own[0][1] and a.get("effective") and own[0][1] < a["effective"]:
            a["own_sunset"] = True


def _repealed_after(acts: list[dict], general: dict | None = None) -> dict | None:
    """The act that repealed the section, if the last real change after the snapshot is a repeal (36-2921, Laws 2018 ch. 284)."""
    # a repeal on a condition is not evidence of one (Council's "C": 2005 ch. 248's theme park districts, repealed
    # only if no bonds were issued; its date is the act's own, not the condition's)
    changes = sorted(
        (
            a
            for a in acts
            if a["action"] != "mention"
            and not (a["action"] == "repeal" and a.get("effective_kind") == "conditional" and not a.get("condition_met"))
        ),
        key=lambda a: _event_order(a, general),
    )
    last = changes[-1] if changes else None
    if not last or last["action"] != "repeal":
        return None
    if _REPEAL_NOT_EVIDENCE.search(last.get("basis") or "") and not _own_temporary_section(last, changes):
        # a repeal that is evidence, in force the same day, stands (2011 ch. 218: sec. 1 repeals 23-730.01 effective
        # January 1, 2013; sec. 4 repeals the version it added "from and after December 31, 2012", the same day)
        tied = [
            a
            for a in changes
            if a["action"] == "repeal"
            and _event_order(a, general) == _event_order(last, general)
            and not _REPEAL_NOT_EVIDENCE.search(a.get("basis") or "")
        ]
        if not tied:
            return None
        last = tied[-1]
    same = (last["year"], last.get("session_slug"), last["chapter"])
    if any(
        (a["year"], a.get("session_slug"), a["chapter"]) == same
        and a["action"] != "repeal"
        # the act's own delayed repeal of what it added (2008 ch. 128: 15-1650.01 added 2008, repealed from and after
        # September 30, 2018) ends the section; a repeal and re-enactment on one day does not
        and not (a.get("effective") and last.get("effective") and a["effective"] < last["effective"])
        for a in changes
    ):
        return None  # repealed and re-added (or amended) by the same act: the section is still law
    return last


def _repeal_confirmed(completeness: dict, effective_year: int, snapshot_years: list[int]) -> list[int]:
    """Compilations after the repeal took effect that hold nearly all of the title (>= 90%) and lack the section."""
    return sorted(
        int(y)
        for y, c in completeness.items()
        if int(y) > effective_year and int(y) not in snapshot_years and c.get("listed") and c["archived"] >= 0.9 * c["listed"]
    )


def _failed_measures(con: sqlite3.Connection) -> dict[tuple[int, str], str]:
    """{(volume year, "PROP-206"): election} for ballot measures the voters rejected: their text is printed, never law."""
    return {
        (r["year"], f"PROP-{r['number']}"): r["election"]
        for r in con.execute("SELECT year, number, election FROM ballot_measures WHERE passed = 0")
    }


def _measure_join(con: sqlite3.Connection) -> str:
    """The join of a referred act (``a``) to its ballot_measures row (``b``): volume year, number and, where the index
    records it, the election's kind (index.py MEASURE_JOIN)."""
    join = "b.year = a.measure_year AND b.number = a.measure_number"
    if _has_column(con, "acts", "measure_special"):
        join += " AND (a.measure_special IS NULL OR (COALESCE(b.election, '') LIKE '%Special%') = a.measure_special)"
    return join


def _settled_condition(con: sqlite3.Connection, e: dict) -> dict | None:
    """Whether the ballot measure change ``e``'s act waited on passed, where a settled row names it
    (``act_conditions``, from data/review/conditions.md): {passed, why}; or the bill it waited on became law, where the
    build found it a chapter of the act's session (``condition_act_id``, bill_conditions): {passed, why, source} in the
    words the history gives a bill condition it settles itself ("House Bill 2255 became law as Laws 1997, ch. 222").
    None where no row covers the change."""
    try:
        # bill rows (bill_conditions) where the table has them; else the ballot measures alone, as before
        bill_col = (
            any(r[1] == "condition_act_id" for r in con.execute("PRAGMA table_info(act_conditions)"))
            and con.execute(
                "SELECT 1 FROM act_conditions WHERE act_id = ? AND condition_act_id IS NOT NULL", (e.get("act_id"),)
            ).fetchone()
            is not None
        )
        cur = con.execute(
            "SELECT c.*, b.number, b.election"
            + (
                ", n.bill AS named_bill, n.year AS named_year, n.chapter AS named_chapter, n.session_slug AS named_slug"
                " FROM act_conditions c LEFT JOIN acts n ON n.id = c.condition_act_id"
                if bill_col
                else ", NULL AS named_bill FROM act_conditions c"
            )
            + " LEFT JOIN ballot_measures b ON b.id = c.measure_id WHERE c.act_id = ?"
            " AND (c.measure_id IS NULL OR b.id IS NOT NULL)",
            (e.get("act_id"),),
        )
        names = [d[0] for d in cur.description]
        rows = [dict(zip(names, r)) for r in cur.fetchall()]
    except sqlite3.OperationalError as err:
        _schema_gap(err)
        return None
    n = str(e.get("act_section") or "")
    for c in rows:
        sections, excepted, passed = c["sections"], c["except_sections"], c["passed"]
        waits = n in json.loads(sections) if sections else n not in json.loads(excepted or "[]")
        if not waits:
            continue
        if c.get("named_bill"):
            m = re.fullmatch(r"([HS])B(\d+)", re.sub(r"[\s.]", "", c["named_bill"]).upper())
            ss = re.search(r"(\d+\w\w)-special", c["named_slug"] or "")
            laws = (
                f"Laws {c['named_year']}, {ss[1]} S.S., ch. {c['named_chapter']}"
                if ss
                else (f"Laws {c['named_year']}, ch. {c['named_chapter']}")
            )
            bill = f"{'House' if m and m[1] == 'H' else 'Senate'} Bill {m[2] if m else c['named_bill']}"
            # a condition on sections of the bill (bill_conditions: "its section 24 is in that chapter ...")
            part = re.search(r"its section ([\w.]+(?:, [\w.]+)*) is in that chapter", c.get("basis") or "")
            why = f"{bill} section {part[1]} became law in {laws}" if part else f"{bill} became law as {laws}"
            # a row that prints its own date, in an act that waited on the bill as a whole, takes its own date
            own = sections is None and bool(e.get("effective")) and e.get("effective") != c.get("in_force")
            note = c.get("in_force_note") or ""
            # a clause a later act amended ("the date the act prints as amended by Laws 1996, ch. 76, sec. 307") names it
            amended = re.fullmatch(r"the date the act prints( as amended by .+)", note)
            printed = own or note in ("the date the act prints", "the date the clause prints") or bool(amended)
            return {
                "passed": True,
                "why": why,
                "dated": bool(c.get("in_force")) and (own or e.get("effective") == c.get("in_force")),
                "source": f"the act's own effective-date clause{amended[1] if amended and not own else ''}, whose condition was met"
                if printed
                else why,
                "whole": sections is None,  # the act waited as a whole: every row of it, whatever its own kind
            }
        if c.get("measure_id") is None:
            continue
        vote = f"{c['election']} Proposition {c['number']}"
        # the day in force the row gives (data/review/conditions.md): the day the condition was met, said as such
        day = c.get("in_force") if passed and e.get("effective") == c.get("in_force") else None
        when = f"; in force {_long_day(day)}, {c['in_force_note']}" if day and c.get("in_force_note") else ""
        # the measure an act referred to the voters (2018 ch. 338 sec. 60 waits on Laws 2017, ch. 139: Proposition 305)
        try:
            referred = con.execute(
                "SELECT a.id, a.year, a.session_slug, a.kind, a.chapter, a.bill FROM acts a JOIN ballot_measures b"
                " ON b.year = a.measure_year AND b.number = a.measure_number WHERE b.id = ? AND a.kind = 'act' LIMIT 1",
                (c.get("measure_id"),),
            ).fetchone()
        except sqlite3.OperationalError as err:
            _schema_gap(err)
            referred = None
        what = (
            f"the voters' approval of {_act_label(con, dict(zip(('id', 'year', 'session_slug', 'kind', 'chapter', 'bill'), referred)))}, referred to them, which they"
            if referred
            else "an amendment to the Constitution of Arizona that the voters"
        )
        return {
            "passed": bool(passed),
            "why": f"waited on {what} {'approved' if passed else 'rejected'} ({vote}){when}",
            "dated": bool(when),  # met, and the change is given the day it was met
        }
    return None


def _condition_names_sections(con: sqlite3.Connection, act_id: object) -> bool:
    """Whether the act's ballot-measure condition (data/review/conditions.md) names the act sections that wait, rather
    than waiting as a whole."""
    try:
        row = con.execute(
            "SELECT 1 FROM act_conditions WHERE act_id = ? AND measure_id IS NOT NULL AND sections IS NOT NULL", (act_id,)
        ).fetchone()
    except sqlite3.OperationalError as err:
        _schema_gap(err)
        return False
    return row is not None


def _rejected_acts(con: sqlite3.Connection) -> set[tuple[str, str]]:
    """(session slug, chapter) of the acts, and the resolutions, referred to the voters and rejected (index.py
    link_referred_acts, link_referred_measures)."""
    try:
        return {
            (r[0], r[1])
            for r in con.execute(
                f"SELECT a.session_slug, a.chapter FROM acts a JOIN ballot_measures b ON {_measure_join(con)}"
                " WHERE (a.kind = 'act' AND a.measure_link = 'referendum'"
                " OR a.kind = 'resolution') AND b.passed = 0"
            )
        }
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return set()


_ABBREV = {
    "HCR": "H.C.R.",
    "SCR": "S.C.R.",
    "HJR": "H.J.R.",
    "SJR": "S.J.R.",
    "HCM": "H.C.M.",
    "SCM": "S.C.M.",
    "HJM": "H.J.M.",
    "SJM": "S.J.M.",
    "HM": "H.M.",
    "SM": "S.M.",
    "HR": "H.R.",
    "SR": "S.R.",
}


def _special(slug: str | None) -> str:
    """ ", 3rd S.S." for an act of a special session (Arizona's own form, "Laws 1987, 3rd S.S., ch. 1"), else ""."""
    m = re.match(r"\d+\w\w-legislature-(\d+\w\w)-special-session", slug or "")
    return f", {m.group(1)} S.S." if m else ""


def _act_label(con: sqlite3.Connection, a: dict) -> str:
    chapter, year, ss = a.get("chapter") or "", a["year"], _special(a.get("session_slug"))
    if chapter.startswith("PROP-"):
        r = con.execute("SELECT election FROM ballot_measures WHERE year = ? AND number = ?", (year, chapter[5:])).fetchone()
        return f"Proposition {chapter[5:]}" + (f" ({r['election']})" if r and r["election"] else f" (Laws {year})")
    m = re.fullmatch(r"([A-Z]{2,3})-(\d+)", chapter)
    if a.get("kind") == "resolution" and m and m.group(1) in _ABBREV:  # resolutions have no chapter: "S.C.R. 1001 (2023)"
        return f"{_ABBREV[m.group(1)]} {m.group(2)} ({year}{ss})"
    b = re.fullmatch(r"BALLOT-(\d+)-(\d+)(?:-M\d+)?", chapter)
    if b:  # to 1971 a measure is known by its ballot numbers: "Ballot Nos. 304-305 (Laws 1927, 2nd S.S.)"
        return f"Ballot Nos. {b.group(1)}-{b.group(2)} (Laws {year}{ss})"
    if a.get("kind") not in (None, "act"):  # "MEASURE-1": a measure the volume prints without a number
        return f"Laws {year}{ss}, {chapter.replace('-', ' ', 1).lower()}"
    return f"Laws {year}{ss}, ch. {chapter}" + (f" ({a['bill']})" if a.get("bill") else "")


def _referred(con: sqlite3.Connection, act_id: int) -> dict | None:
    """The proposition a concurrent resolution put to the voters, and how they voted (index.py
    link_referred_measures); None for an index built before the link, or a resolution not referred."""
    try:
        a = con.execute("SELECT measure_year, measure_number FROM acts WHERE id = ?", (act_id,)).fetchone()
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return None
    if not a or a["measure_number"] is None:
        return None
    # the row of the act's own election where a number was on two ballots of the year (1950's HCR 10 was the
    # special election's Prop 102, approved; the general's, rejected, is another measure)
    m = con.execute(
        f"SELECT b.election, b.yes, b.no, b.passed FROM acts a JOIN ballot_measures b ON {_measure_join(con)} WHERE a.id = ?",
        (act_id,),
    ).fetchone()
    return {
        "proposition": a["measure_number"],
        "printed_in": a["measure_year"],
        "election": m["election"] if m else None,
        "yes": m["yes"] if m else None,
        "no": m["no"] if m else None,
        "passed": None if not m or m["passed"] is None else bool(m["passed"]),
    }


# --- tools ----------------------------------------------------------------------


def _origin_pointer(con: sqlite3.Connection, sec: str, snapshot_years: list[int]) -> str:
    """Where the section's number begins, as get_section_history holds it, for an answer asked before its first
    snapshot: the act that added it ("added by Laws 2000, ch. 176, § 8") or renumbered another section to it ("was
    24-633.01 until Laws 1990, ch. 374, § 230"), the last such by the first snapshot's year (a number reused after a
    repeal began again then); empty where the history holds neither."""
    events = (get_section_history(con, sec).get("result") or {}).get("events") or []
    events = [e for e in events if not e.get("condition_failed")]  # a change that never took effect began nothing
    first = min(snapshot_years, default=9999)
    began = [e for e in events if e.get("action") in ("add", "renumber_in") and (e.get("year") or 0) <= first]
    e = began[-1] if began else None
    if not e:
        return ""
    # a repeal or a renumbering away after it (by the first snapshot) ends that number's line: the section held later (13-3601, renumbered from
    # 13-201 in 1977 and repealed in 1978) began again by an act the history does not hold, so say nothing
    if any(
        f.get("action") in ("repeal", "renumber", "renumber_out")
        and e["year"] <= (f.get("year") or 0) <= first
        and (f.get("year"), f.get("chapter")) != (e["year"], e["chapter"])
        for f in events
    ):
        return ""
    cite = f"Laws {e['year']}, ch. {e['chapter']}" + (f", § {e['act_section']}" if e.get("act_section") else "")
    eff = f", effective {e['effective']}" if e.get("effective") else ""
    if e["action"] == "renumber_in" and e.get("new_number"):
        return f" Per get_section_history, {sec} was {e['new_number']} until {cite} renumbered it{eff}."
    if e["action"] != "add":
        return ""
    # two acts that add the number on one date (42-1495: 1986 chs. 38 and 251) are both named, by chapter
    alike = [x for x in began if x["action"] == "add" and (x["year"], x.get("effective")) == (e["year"], e.get("effective"))]
    if len(alike) > 1:
        alike.sort(key=lambda x: _history_order(x)[4])
        cite = f"Laws {e['year']}, " + " and ".join(
            f"ch. {x['chapter']}" + (f", § {x['act_section']}" if x.get("act_section") else "") for x in alike
        )
    return f" Per get_section_history, {sec} was added by {cite}{eff}{_sunset_clause(events, e, snapshot_years)}."


def _sunset_clause(events: list[dict], e: dict, snapshot_years: list[int]) -> str:
    """The adding act's own repeal of a section no snapshot holds (a sunset: dated after the add, 15-817's 2011-07-01
    by Laws 2006, ch. 358), as "; the same act repealed it from <date>" ("repeals it from" while the date is still to
    come); empty where a snapshot holds the section, the repeal is dated at or before the add (an act that repeals and
    re-adds), or another act changed the section on or after that date (a sunset since put off, 36-448.07)."""
    if snapshot_years or not e.get("effective"):
        return ""
    own = (e["year"], e["chapter"])
    days = [f["effective"] for f in events if f.get("action") == "repeal" and (f.get("year"), f.get("chapter")) == own
            and f.get("effective") and f["effective"] > e["effective"]]  # fmt: skip
    if not days:
        return ""
    day = max(days)
    if any((f.get("year"), f.get("chapter")) != own and (f.get("effective") or "") >= day for f in events):
        return ""
    verb = "repeals" if day > dt.date.today().isoformat() else "repealed"
    return f"; the same act {verb} it from {day}"


@_with_enactment_requirements
def get_section(
    con: sqlite3.Connection,
    section: str,
    as_of=None,
    version: int | None = None,
    max_chars: int = DEFAULT_MAX_CHARS,
    compilation_year: int | None = None,
) -> dict:
    sec = normalize_section(section)
    caveats: list[dict] = []
    if not sec:
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", f"{section!r} is not an ARS section number")]}
    try:
        target, how = resolve_year(con, as_of)
    except ValueError as e:
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", str(e))]}
    info = con.execute("SELECT * FROM sections WHERE section = ?", (sec,)).fetchone()
    snapshot_years = json.loads(info["snapshot_years"]) if info else []
    title = info["title"] if info else (int(sec.split("-")[0]) if sec.split("-")[0].isdigit() else None)
    chosen = max((y for y in snapshot_years if y <= target), default=None)
    if compilation_year is not None:  # that compilation exactly, or none
        target, how = int(compilation_year), "compilation_year"
        chosen = target if target in snapshot_years else None
        if chosen is None:
            return {
                "result": None,
                "coverage": {"target_compilation_year": target, "target_derived_from": how, "chosen_compilation_year": None,
                             "snapshot_years_for_section": snapshot_years},
                "caveats": [caveat("not_found", f"No {target} compilation snapshot holds {sec}; held: {snapshot_years}."
                                   + (_origin_pointer(con, sec, snapshot_years) if not snapshot_years or target < min(snapshot_years) else ""))],
            }  # fmt: skip
    coverage = {
        "target_compilation_year": target,
        "target_derived_from": how,
        "chosen_compilation_year": chosen,
        "snapshot_years_for_section": snapshot_years,
        "title_completeness": _title_completeness(con, title),
        "acts_indexed": _acts_indexed(con),
        "sessions_without_acts": _sessions_without_acts(con),
    }
    if chosen is None:
        later = [y for y in snapshot_years if y > target]
        text = (
            f"No snapshot of {sec} at or before {target}; the earliest is {later[0]}."
            if later
            else f"No compilation snapshot holds {sec}."
        )
        if info and (info["first_act_id"] or info["last_act_id"]):
            text += " Acts that cite it are listed by get_section_history."
        text += _origin_pointer(con, sec, snapshot_years)
        return {"result": None, "coverage": coverage, "caveats": [caveat("no_snapshot", text)]}
    rows = con.execute(
        "SELECT * FROM section_versions WHERE section = ? AND compilation_year = ? ORDER BY version", (sec, chosen)
    ).fetchall()
    if version is not None:
        held = [r["version"] for r in rows]
        rows = [r for r in rows if r["version"] == version]
        if not rows:  # not every version silently
            return {"result": None, "coverage": coverage, "caveats": [caveat(
                "not_found", f"No version {version} of {sec} in the {chosen} compilation; it holds {held}.")]}  # fmt: skip
    versions, truncated = [], False
    for r in rows:
        d, t = _version_row(r, True, max_chars)
        versions.append(d)
        truncated |= t
    coverage["capture"] = versions[0]["capture"]
    if late := _post_effective_capture(con, sec, chosen, versions[0]["capture"]["wayback_timestamp"]):
        caveats.append(late)
    for r in _refilings(con, sec):
        if r["action"] == "moved" and r["to_year"] == chosen:  # the capture given as the next year's text
            for v in versions:
                v["capture"]["refiled"] = _refiled_capture(r)
            caveats.append(_refiled_caveat(sec, r))
        elif r["action"] == "dropped" and chosen < r["from_year"] <= target:  # why the year asked has no snapshot
            caveats.append(_refiled_caveat(sec, r))
    if unlisted := _not_in_complete_listing(coverage["title_completeness"], title, sec, chosen, target):
        caveats.append(unlisted)
    if len(rows) > 1:
        caveats.append(
            caveat(
                "multiple_versions",
                f"{len(rows)} alternate texts of {sec} exist in the {chosen} compilation "
                "(usually one carries a delayed effective date); all are returned, pass version= to pick one.",
            )
        )
    # what is in force: as of the date asked, by the end of the year asked, or today
    dated_as_of = isinstance(as_of, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", as_of)
    in_force_by = str(as_of) if dated_as_of else f"{target}-12-31" if as_of else dt.date.today().isoformat()
    if pending := _not_yet_effective(con, sec, chosen, rows, snapshot_years, in_force_by, as_of):
        caveats.append(pending)
    if moved := _dates_moved(con, sec, _capture_date(rows) or f"{chosen}-12-31", target):
        caveats.append(moved)
    probable = None  # the snapshot_gap caveat saying the text is probably unchanged, if one is given
    if chosen < target:
        # an act of the snapshot's year or before that took effect after the capture changed the law after it too
        # (Laws 2021 ch. 320 repealed 36-3608 from 2026-01-01; the 2024 snapshot still holds it)
        captured = _capture_date(rows) or f"{chosen + 1}-12-31"
        applies = ", e.applies_from" if _has_column(con, "events", "applies_from") else ""
        gap_acts = _unset_applies_from(
            _subjects(
                _rows(
                    con,
                    "SELECT e.year, e.session_slug, e.chapter, e.bill, a.kind, e.action, e.basis, e.effective, e.effective_kind,"
                    f" e.uncertain{applies}, a.title_text, e.act_id, e.act_section, e.new_number FROM events e"
                    " JOIN acts a ON a.id = e.act_id"
                    " WHERE e.section = ? AND (e.year > ? OR e.action != 'mention' AND e.effective > ? AND e.effective <= ?)",
                    (sec, chosen, captured, in_force_by),
                )
            )
        ) + [
            e
            for e in _scope_gap_events(con, sec)
            if e["action"] == "repeal"
            and (e["year"] > chosen or (e["effective"] or "") > captured and (e["effective"] or "") <= in_force_by)
        ]
        failed = _failed_measures(con)
        refused = _rejected_acts(con)
        general = {r[0]: r[1] for r in con.execute("SELECT slug, general_effective_date FROM sessions")}
        cancelled = set()
        for a in gap_acts:
            # a delayed repeal later acts moved or cancelled before its date, as get_section_history gives it (15-2021:
            # 2002 ch. 330's July 1, 2004, moved to July 1, 2005)
            if a["action"] == "repeal" and (chain := _repeal_date_moved(con, {**a, "section": sec})):
                a["effective"] = chain["date"]
                if chain["cancelled"] and not chain["cancelled"].get("again"):
                    cancelled.add(id(a))
                elif chain["cancelled"]:
                    a["uncertain"] = 1
        gap_acts = sorted(
            (
                a
                for a in gap_acts
                if id(a) not in cancelled
                and (a["year"], a["chapter"]) not in failed
                and (a["session_slug"], a["chapter"]) not in refused
                # a measure that never took effect, whatever its chapter (1998's Prop 301, printed as "MEASURE-1")
                and a.get("effective_kind") not in ("rejected", "not_on_ballot")
                and not _repealed_before_effective(con, a)  # its act section repealed before it took effect
            ),
            key=lambda a: _event_order(a, general),
        )
        _mark_own_sunsets(con, sec, gap_acts)
        _mark_conditions(con, sec, gap_acts)
        for a in gap_acts:
            a.pop("act_id", None)
            a.pop("act_section", None)
            if a.get("new_number") is None or a["action"] != "renumber":
                a.pop("new_number", None)
        dated = isinstance(as_of, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", as_of)
        if dated:
            gap_acts = [a for a in gap_acts if a["effective"] is None or a["effective"] <= as_of]
        elif as_of:  # as of a year: that year's acts and before, in effect by its end
            gap_acts = [
                a for a in gap_acts if a["year"] <= target and (a["effective"] is None or a["effective"] <= f"{target}-12-31")
            ]
        # no act after the snapshot is evidence the text stands only where every session in between has its acts
        # indexed; a session without them could have changed it unseen
        unseen = _sessions_without_acts(con, chosen + 1, target)
        # nor where the act parser read too little of a session's text to rule a change out (under 95% of its
        # units classified, as the parser_recall caveat counts them)
        weak = {
            r[0]: round(r[1] / r[2], 3)
            for r in con.execute(
                "SELECT a.session_slug, SUM(a.units_classified), SUM(a.units_total) FROM acts a"
                " JOIN sessions s ON s.slug = a.session_slug WHERE s.year > ? AND s.year <= ? GROUP BY a.session_slug",
                (chosen, target),
            )
            if r[2] and r[1] / r[2] < 0.95
        }
        when = as_of or target
        if gap_acts:
            text = (
                f"The newest snapshot of {sec} at or before {target} is from {chosen}; {len(gap_acts)} indexed act(s) "
                f"touched it after that. The text as of {when} is not known."
            )
        elif unseen:
            text = (
                f"The newest snapshot of {sec} at or before {target} is from {chosen}; no indexed act touched it after "
                f"that, but {len(unseen)} session(s) in between have no acts indexed, so a change there would not show. "
                f"The text as of {when} is not known."
            )
        elif weak:
            text = (
                f"The newest snapshot of {sec} at or before {target} is from {chosen}; no indexed act touched it after "
                f"that, but the act parser read under 95% of {len(weak)} session(s) in between, so a change there may "
                f"not show. The text as of {when} is not known."
            )
        else:
            text = (
                f"The newest snapshot of {sec} at or before {target} is from {chosen}. No indexed act touched it after "
                f"that, and the act parser read nearly all of every session in between, so the text is probably "
                f"unchanged; no compilation after {chosen} confirms it."
            )
        extra = {"sessions": unseen} if unseen else {"parser_recall": weak} if weak and not gap_acts else {}
        caveats.append(gap := caveat("snapshot_gap", text, acts=gap_acts, **extra))
        if not (gap_acts or unseen or weak):
            probable = gap
        # only what was in force by then counts: as of a year, an act of that year or before that has taken effect by
        # its end; as of now, one in effect today (a delayed repeal, "from and after June 30, 2028", is not yet law)
        in_force = [
            a
            for a in gap_acts
            if (dated or not as_of or a["year"] <= target) and (a["effective"] is None or a["effective"] <= in_force_by)
        ]
        rep = _repealed_after(in_force, general)
        if not rep and (cond := _repealed_on_unknown_condition(in_force, general)):
            caveats.append(
                caveat(
                    "effective_uncertain",
                    f"{_act_label(con, cond)} repealed {sec} after the {chosen} snapshot, but only on a condition, and the "
                    f"index cannot tell whether it was met: the section may have been repealed. The condition: "
                    f"{cond.get('condition') or 'see the act'}",
                    act=cond,
                )
            )
        ren = None if rep else _renumbered_after(in_force, general)
        if ren and not any(y > _effective_year(ren) for y in snapshot_years):
            new = ren["new_number"]
            row = con.execute("SELECT snapshot_years FROM sections WHERE section = ?", (new,)).fetchone()
            held = [y for y in (json.loads(row[0] or "[]") if row else []) if y >= _effective_year(ren)]
            eff = f" effective {ren['effective']}" if ren["effective"] else ""
            caveats.append(
                caveat(
                    "snapshot_gap",
                    f"{_act_label(con, ren)} renumbered {sec} as {new}{eff}, after the {chosen} snapshot; the text returned "
                    "is from before. "
                    + (
                        f"The section continues as {new}, which the {held[-1]} compilation holds: ask for {new}."
                        if held
                        else f"No compilation since holds {new}; its history may say more."
                    ),
                    renumbered_to=new,
                    act=ren,
                )
            )
        # a compilation after the repeal took effect that still holds the section: one version repealed, or re-added
        if rep and not any(y > _effective_year(rep) for y in snapshot_years):
            by = _act_label(con, rep)
            eff = f" effective {rep['effective']}" if rep["effective"] else ""
            if rep.get("condition_met"):  # 38-905.01: Laws 2017 ch. 163, on Proposition 125's approval in 2018
                eff = f" on a condition met when {rep['condition_met']}"
            # the compilation of the repeal's own year counts where the repeal took effect by that year's general
            # effective date (Laws 2021 ch. 320, 36-3608 from 2026-01-01: the 2026 compilation lacks it)
            eff_year = _effective_year(rep)
            if rep["effective"] and rep["effective"] <= _general_effective(con, eff_year).isoformat():
                eff_year -= 1
            confirmed = _repeal_confirmed(coverage["title_completeness"], eff_year, snapshot_years)
            if confirmed:
                text = (
                    f"{by} repealed {sec}{eff}, after the {chosen} snapshot; the text returned is from before the repeal. "
                    f"The {', '.join(map(str, confirmed))} compilation(s) hold at least 90% of title {title} and lack it."
                )
            else:
                text = (
                    f"The index records a repeal of {sec} by {by}{eff}, after the {chosen} snapshot, but no later compilation "
                    "is complete enough to confirm it. Treat the section as probably repealed and check the act text."
                )
            if re.search(r"\bthe version as (?:amended|added) by Laws|^as (?:amended|added) by Laws", rep.get("basis") or ""):
                text += (
                    f" The act names one version ({rep['basis'].split('; ')[-1]}): the section may continue in its other version."
                )
            caveats.append(
                caveat(
                    "repealed",
                    text + " A repeal can be of one version only: check get_section_history.",
                    act=rep,
                    confirmed_by=confirmed,
                )
            )
    cov = coverage["title_completeness"].get(str(chosen))
    if cov and cov.get("listed") and cov["archived"] < cov["listed"]:
        caveats.append(
            caveat(
                "partial_title", f"The {chosen} compilation holds {cov['archived']} of {cov['listed']} sections of title {title}."
            )
        )
    if (
        chosen == max(_compilation_years(con))
        and versions[0]["source"] == "live"
        and cov
        and cov.get("listed")
        and cov["archived"] < cov["listed"]
    ):
        missing = cov["listed"] - cov["archived"]
        caveats.append(
            caveat(
                "live_crawl_in_progress",
                f"{missing} of the {cov['listed']} sections azleg.gov lists for title {title} were not archived in the "
                f"{chosen} compilation.",
            )
        )
    if truncated:
        caveats.append(caveat("truncated", f"Body cut at {max_chars} characters; raise max_chars for the rest."))
    result = {"section": sec, "compilation_year": chosen, "versions": versions}
    _voter_protection(con, sec, result, caveats)
    _scheduled_repeal(con, sec, in_force_by, result, caveats)
    if probable is not None and (why := _not_unchanged(con, sec, chosen, in_force_by, unlisted, caveats)):
        probable["text"] = (
            f"The newest snapshot of {sec} at or before {target} is from {chosen}. No indexed act touched it after "
            f"that, but {why}, so the text as of {as_of or target} is not known."
        )
    return {"result": result, "coverage": coverage, "caveats": caveats}


def _not_unchanged(
    con: sqlite3.Connection, sec: str, chosen: int, in_force_by: str, unlisted: dict | None, caveats: list[dict]
) -> str | None:
    """Why a snapshot with no indexed act after it may still not be the law: a later compilation no longer lists the
    section, its history ends in a repeal in force by then (3-504: Laws 1992 ch. 354, effective 1994-01-01, though the
    1997 snapshot holds it), or Council's delayed repeal of it has taken effect (35-462)."""
    why = []
    if unlisted:
        why.append(f"the {unlisted['not_listed_in']} compilation, nearly complete for the title, lacks it")
    failed, refused = _failed_measures(con), _rejected_acts(con)
    general = {r[0]: r[1] for r in con.execute("SELECT slug, general_effective_date FROM sessions")}
    history = [
        a
        for a in _rows(
            con,
            "SELECT e.year, e.session_slug, e.chapter, e.bill, a.kind, e.action, e.basis, e.effective, e.effective_kind,"
            " e.act_id, e.act_section FROM events e JOIN acts a ON a.id = e.act_id WHERE e.section = ? AND e.year <= ?",
            (sec, chosen),
        )
        if (a["year"], a["chapter"]) not in failed
        and (a["session_slug"], a["chapter"]) not in refused
        and a.get("effective_kind") not in ("rejected", "not_on_ballot")
        and (a["effective"] is None or a["effective"] <= in_force_by)
        and not _repealed_before_effective(con, a)
    ]
    _mark_own_sunsets(con, sec, history)
    if rep := _repealed_after(history, general):
        eff = f", effective {rep['effective']}" if rep["effective"] else ""
        why.append(f"its history ends in a repeal ({_act_label(con, rep)}{eff}) that the {chosen} snapshot does not show")
    for c in caveats:
        if c["code"] == "scheduled_repeal" and re.search(r"no longer holds it: it was repealed|may no longer be law", c["text"]):
            why.append("Legislative Council lists a repeal of it that has taken effect")
            break
    return "; ".join(why) or None


# the note under a compiled section's heading: "(L26, Ch. 200, sec. 2. Eff. 7/1/27)", "(Eff. 1/1/28)",
# "(L25, Ch. 122, sec. 2; Conditionally Eff.)"; "Eff. until 7/1/28" is the version in force until then
_NOTE_EFF = re.compile(r"\bEff\.\s*(\d{1,2})/(\d{1,2})/(\d{2,4})\b")
_NOTE_CONDITIONAL = re.compile(r"\bConditionally\s+Eff\b", re.I)


def _version_note(body: str) -> str | None:
    """The parenthesized note printed between the heading and the text, if any."""
    for line in body.split("\n")[1:5]:
        line = line.strip()
        if line.startswith("(") and line.endswith(")"):
            return line
        if line:
            return None
    return None


def _note_takes_effect(note: str | None) -> tuple[str | None, bool]:
    """(the date the note says the version takes effect, ISO; whether it takes effect on a condition)."""
    if not note:
        return None, False
    m = _NOTE_EFF.search(note)
    if m:
        y = int(m.group(3))
        y = y if y >= 100 else 2000 + y if y < 70 else 1900 + y
        try:
            return dt.date(y, int(m.group(1)), int(m.group(2))).isoformat(), False
        except ValueError:
            return None, False
    return None, bool(_NOTE_CONDITIONAL.search(note))


def _pending_version(body: str, in_force_by: str) -> tuple[str | None, bool, str | None] | None:
    """(date, conditional, note) when the version's note says it is not yet in force by ``in_force_by``, else None."""
    note = _version_note(body)
    date, conditional = _note_takes_effect(note)
    if date and date > in_force_by:
        return date, False, note
    if conditional:
        return None, True, note
    return None


def _not_yet_effective(
    con: sqlite3.Connection, sec: str, chosen: int, rows: list, snapshot_years: list[int], in_force_by: str, as_of
) -> dict | None:
    """Every text returned is one not yet in force by ``in_force_by``: its note gives a later effective date
    (28-3318, "(L26, Ch. 200, sec. 2. Eff. 7/1/27)") or a condition beside an earlier text that had none (49-542), or the
    section is new and the act adding it takes effect later (28-2014, added by Laws 2026 ch. 246 from 2027-01-01). Names
    the newest earlier snapshot holding a text in force, if any: that is the law until then."""
    when = as_of if as_of else f"today ({in_force_by})"
    pending = []
    for r in rows:
        p = _pending_version(unz(r["body_z"]), in_force_by)
        if p is None:
            pending = []
            break
        pending.append((r["version"], *p))
    changes = _rows(
        con,
        "SELECT e.year, e.session_slug, e.chapter, e.bill, a.kind, e.action, e.act_section, e.effective, e.effective_kind"
        " FROM events e JOIN acts a ON a.id = e.act_id WHERE e.section = ? AND e.year <= ? AND e.action != 'mention'",
        (sec, chosen),
    )
    # a new section: every change the index holds takes effect later, one of them adding it, and no snapshot before
    adds = [c for c in changes if c["action"] in ("add", "renumber_in")]
    if (
        not changes
        or any(
            not c["effective"]
            or c["effective"] <= in_force_by
            or c["effective_kind"] in ("conditional", "rejected", "not_on_ballot")
            for c in changes
        )
        or not adds
        or any(y < min(c["year"] for c in adds) for y in snapshot_years)
    ):
        adds = []
    if not pending and not adds:
        return None
    earlier = None
    for y in sorted((y for y in snapshot_years if y < chosen), reverse=True):
        bodies = [unz(b[0]) for b in con.execute(
            "SELECT body_z FROM section_versions WHERE section = ? AND compilation_year = ?", (sec, y))]  # fmt: skip
        if any(_pending_version(b, in_force_by) is None for b in bodies):
            earlier = y
            break
    if adds and earlier is None:
        first = min(adds, key=lambda c: c["effective"])
        by = _act_label(con, first) + (f", sec. {first['act_section']}" if first.get("act_section") else "")
        text = (
            f"{sec} is not yet law as of {when}: {by} added it effective {first['effective']}. "
            f"The {chosen} compilation prints it ahead of that date."
        )
        return caveat("not_yet_effective", text, takes_effect=[first["effective"]], in_force_snapshot=None)
    if pending and all(cond for _, _, cond, _ in pending) and earlier is None:
        return None  # a section in effect only on a condition, never otherwise: conditional_enactment's to say
    parts = [
        f"version {v} takes effect {date} {note}" if date else f"version {v} takes effect only on a condition {note}"
        for v, date, _, note in pending
    ]
    one = len(pending) == 1
    text = (
        f"The {chosen} text of {sec} returned is not yet in force as of {when}: {'; '.join(parts)}. "
        f"The text in force {'then' if as_of else 'now'} is not in the {chosen} compilation"
    )
    text += (
        f"; the {earlier} snapshot holds the text before {'that change' if one else 'those changes'} "
        f"(get_section with compilation_year={earlier})."
        if earlier
        else ", and no earlier snapshot holds it."
    )
    return caveat(
        "not_yet_effective",
        text,
        takes_effect=[date for _, date, _, _ in pending if date],
        in_force_snapshot=earlier,
    )


def _norm_heading(h: str | None) -> str:
    return re.sub(r"[^a-z ]", "", (h or "").lower()).strip()


# words of a heading's form, not its subject: "...; exceptions; violation; classification; definitions"
_HEADING_FORM_WORDS = frozenset(
    "exception exceptions violation violations classification classifications definition definitions penalty penalties "
    "applicability application purpose purposes requirements scope".split()
)


def _act_section_number(e: dict) -> float | None:
    m = re.match(r"\d+", str(e.get("act_section") or ""))
    return float(m[0]) if m else None


def _repeal_undone(con: sqlite3.Connection, e: dict, by: str) -> bool:
    """Whether a session-law repeal in force on or before ``by`` repealed the act section making repeal ``e``."""
    if not e.get("act_id") or not e.get("act_section"):
        return False
    try:
        row = con.execute(
            "SELECT 1 FROM act_sections s JOIN acts a ON a.id = s.act_id WHERE s.target_kind = 'session_law'"
            " AND s.action = 'repeal' AND s.target_act_id = ? AND (s.target_section IS NULL OR s.target_section = ?)"
            " AND a.id <> ? AND COALESCE(s.eff_date, a.effective_date) <= ?",
            (e["act_id"], str(e["act_section"]), e["act_id"], by),
        ).fetchone()
    except sqlite3.OperationalError as err:
        _schema_gap(err)
        return False
    return row is not None


def _rewriting_repeal(con: sqlite3.Connection, x: dict, add: dict, act: tuple, events: list[dict]) -> bool:
    """Whether ``x`` is the repeal by which ``add``'s act ends the section before adding it again: a repeal of the
    section by number in the same act, in force no later than the add; printed before the add (a lower act section:
    1978 ch. 96 secs. 1 and 2, 1993 ch. 83 secs. 2 and 4), not the act's own later repeal of the section it adds (2003
    ch. 200 sec. 13 of 12-115, dated the same day as sec. 1's add); and of a section standing then, not one an earlier
    act had repealed already (12-115: 1997 ch. 79 sec. 6, from 1998), unless a session-law repeal in force by then undid
    that repeal (28-702.01: 1987 ch. 68 sec. 4 repeals 1986 ch. 331 sec. 2's conditional repeal)."""
    if not (
        _whole_repeal(x)
        and (x["year"], x.get("session_slug"), str(x["chapter"])) == act
        and (x.get("effective") or "") <= (add.get("effective") or "")
    ):
        return False
    rn, an = _act_section_number(x), _act_section_number(add)
    if rn is None or an is None or rn >= an:
        return False
    if re.search(r"\bas added by (?:section \d+ of )?this act\b", x.get("basis") or "", re.I):
        return False
    before = [
        e
        for e in events
        if e["action"] != "mention"
        and (e["year"], e.get("session_slug"), str(e["chapter"])) != act
        and (e.get("effective") or f"{e['year']}") < (x.get("effective") or f"{x['year']}")
        and not (_whole_repeal(e) and _repeal_undone(con, e, x.get("effective") or f"{x['year']}"))
    ]
    if before:
        last = max(before, key=lambda e: (e.get("effective") or f"{e['year']}", e["year"]))
        if _whole_repeal(last) or (last["action"] == "renumber" and last.get("new_number") not in (None, x.get("section"))):
            return False  # the section was already gone
    return True


def _single_rewrite(con: sqlite3.Connection, sec: str, add: dict, events: list[dict]) -> bool:
    """One act that repeals this section by number and adds it again, and repeals and adds no neighbouring section (the
    same title, chapter and article as the compilations place them, else within 20 of its number): a rewrite."""
    act = (add["year"], add.get("session_slug"), str(add["chapter"]))
    if not any(_rewriting_repeal(con, x, add, act, events) for x in events):
        return False
    if con.execute(
        "SELECT 1 FROM act_sections WHERE act_id = ? AND action IN ('repeal', 'renumber') AND scope_title = ?"
        " AND scope_chapter IS NOT NULL AND section IS NULL",
        (add["act_id"], sec.split("-")[0]),
    ).fetchone():
        return False  # the act repeals a chapter or an article of the title: a run
    rows = con.execute(
        "SELECT section, action, basis FROM act_sections WHERE act_id = ? AND section IS NOT NULL AND section != ?"
        " AND action IN ('repeal', 'add') AND scope_chapter IS NULL",
        (add["act_id"], sec),
    ).fetchall()
    rep = {r[0] for r in rows if r[1] == "repeal" and not _VERSION_REPEALED.search(r[2] or "")}
    both = rep & {r[0] for r in rows if r[1] == "add"}

    def place(s: str):
        return con.execute(
            "SELECT title, chapter, article FROM section_versions WHERE section = ? ORDER BY compilation_year DESC LIMIT 1",
            (s,),
        ).fetchone()

    mine = place(sec)
    title, num = sec.split("-")[0], sec.split("-")[1].split(".")[0]
    for s in both:
        if s.split("-")[0] != title:
            continue
        theirs = place(s)
        if mine and theirs:
            if tuple(mine) == tuple(theirs):
                return False
        elif num.isdigit() and (n := s.split("-")[1].split(".")[0]).isdigit() and abs(int(n) - int(num)) <= 20:
            return False
    return True


def _share_subject(old: str | None, new: str | None) -> bool:
    """Whether a new heading shares a word of the old one's subject (four letters or more, not a word of its form):
    "Compulsory school attendance; exceptions; violation" and "School instruction; definition; exceptions" do."""
    subject = {w for w in re.findall(r"[a-z]{4,}", _norm_heading(old)) if w not in _HEADING_FORM_WORDS}
    return bool(subject & set(re.findall(r"[a-z]{4,}", _norm_heading(new))))


def _headings_differ(old: str | None, new: str | None, words: bool = False) -> bool:
    """Two headings of one number name different sections: less than 0.8 alike, letters only. A reworded heading is the
    same section ("Certified public accountant; qualifications", then "Certified public accountants; qualifications":
    32-721, repealed and enacted anew by 2003 ch. 82); another subject is not ("Commission for postsecondary education",
    then "Water infrastructure finance authority of Arizona": 41-3027.02). ``words``: also the same section where the old
    heading's words are found in the new one, in any order or cut at the line's end ("Parental consent: definition:
    violation: classification", then "Parental consent; violation; classification; definitions": 36-2152)."""
    was, now = _norm_heading(old), _norm_heading(new)
    if difflib.SequenceMatcher(None, was, now).ratio() >= 0.8:
        return False
    if not words:
        return True
    ws = re.findall(r"[a-z]{4,}", was)  # "and", "of", "to" show nothing
    have = re.findall(r"[a-z]+", now)
    # a word as the OCR read it ("Qvertaking") is found when close to one in the new heading
    # one word is too little to tell ("Definitions" before 28-1602's photo enforcement)
    found = sum(bool(difflib.get_close_matches(w, have, 1, 0.85)) for w in ws) / len(ws) if len(ws) > 1 else 0
    return found < 0.8


def _printed_heading(con: sqlite3.Connection, sec: str, e: dict, run_on: bool = False) -> str | None:
    """The heading an act prints for the section where it adds or amends it ("41-1517. Motion picture production tax
    incentives; duties; definitions"). ``run_on``: also one the OCR ran on from the sentence before (below), for a
    transfer's placement only; the reused-number eras do not take it (16-101's 1973 heading would carry the section's
    first words, "Qualifications of registrant Every resident ...", and part it from its 1979 recodification)."""
    row = con.execute(
        "SELECT body_z FROM act_units WHERE act_id = ? AND number = ? ORDER BY id", (e["act_id"], str(e["act_section"]))
    ).fetchone()
    if not row or not row[0]:
        return None
    text = unz(row[0])
    m = re.search(rf"(?m)^\s*{re.escape(sec)}\.\s+([A-Za-z][^\n]{{3,120}})", text)
    # the OCR may run the heading on from the last sentence of the section before (1985 ch. 361: "... A PART OF THE
    # SEWERAGE SYSTEM. 36-1341.02. Purposes for which public improvements may be undertaken"): a number that follows a
    # sentence's end and is followed by its own full stop and a capital is the heading; a citation follows a word
    if not m and run_on:
        m = re.search(rf"(?<=[.:;] ){re.escape(sec)}\.\s+([A-Z][^\n]{{3,120}})", text)
    return m.group(1).strip() if m else None


def _part_earlier_section(result: dict, sec: str, first: dict, caveats: list) -> None:
    """Move the events before renumbering-in ``first`` (another section's, under this number) out of ``result["events"]``
    into ``earlier_section_with_this_number``, with its caveat."""
    events = result["events"]
    earlier = [e for e in events if e["year"] < first["year"] and e["action"] != "renumber_in"]
    if not earlier:
        return
    result["events"] = [e for e in events if all(e is not x for x in earlier)]
    result["earlier_section_with_this_number"] = {
        "until": first["year"],
        "events": earlier,
        "note": f"Before Laws {first['year']}, ch. {first['chapter']} renumbered {first['new_number']} to {sec}, "
        f"{sec} was another section; these acts changed that one.",
    }
    caveats.append(
        caveat(
            "snapshot_gap",
            f"{sec} was reused: the acts before {first['year']} amended an earlier section "
            f"with this number, not the text the snapshots show. Its successor is not recorded; look for "
            f"the recodification's own renumbering.",
        )
    )


def _recodification_repeals(events: list[dict]) -> list[dict]:
    """The repeals of a whole title by an act that also adds the section (``_scope_repeals`` with ``recodified``)."""
    adds = {(a["year"], a["chapter"]) for a in events if a["action"] == "add"}
    return [
        x
        for x in events
        if x["action"] == "repeal"
        and not x.get("version_only")
        and (re.fullmatch(r"Title \S+", x.get("scope") or "") or x.get("_reenacts"))
        and (x["year"], x["chapter"]) in adds
    ]


def _title_mention(e: dict) -> bool:
    """A mention of the section in an act's title only: the act did nothing its text shows to the number. A mention in
    the body (no basis, or a sentence the parser read as a repeal or an amendment it could not place) may be a change
    the parser missed, and stays in the eras' way as before."""
    return e.get("action") == "mention" and "title only" in (e.get("basis") or "")


def _did_not_happen(e: dict) -> bool:
    """An event the reused-number eras pass over: a title-only mention, a change that never took effect, or a change by a referred
    act the voters rejected."""
    return _title_mention(e) or bool(e.get("never_took_effect")) or (e.get("referred_as") or {}).get("passed") is False


def _reuse_eras(
    events: list[dict], differs=lambda add, recodified=False, shown=False: True
) -> tuple[list[tuple[list[dict], dict, str]], list[dict]]:
    """A number repealed or renumbered away and later added again by another act holds a different section from that
    add on (41-1517: renumbered to 49-413 in 2002, added for film production in 2005, repealed in 2012, added again for
    motion pictures in 2022). The repeal or renumbering must be the last thing another act did to the number before the
    add: one followed by an amendment had not taken effect (a delayed repeal), and a repeal and add in one act is a
    rewrite; so is an add ``differs`` rejects (the same heading either side). Returns the earlier eras as (events,
    the add that ended them, "repeal" or "renumber") and the current era's events, in the order given."""
    eras, cur, done = [], [], set()
    # an act that repealed the whole title and enacted a new one (a recodification renumbers: an amendment to the old
    # 28-401 is not a change to the 28-401 Laws 1995, ch. 132 enacted) ends the earlier section, though the repeal and
    # the add are one act; its repeal may sort after its add, so it is looked for in the whole history, and is shown
    # only where it parts an earlier section
    recod = _recodification_repeals(events)
    # an act's removal of its own version ("as added by section 2 of this act") where the act adds the section twice,
    # one in force that day or later, swaps one version of its own for another (1992 ch. 291 and 1994 ch. 176 of 5-382: a
    # version until June 30, 1994, then the lasting one): no end of the section. One whose act adds it once ends it
    # (1993 ch. 191's 42-271.04; 1991 ch. 175's 38-810.01, a sunset)
    swaps = {
        id(x)
        for x in events
        if x["action"] in ("repeal", "renumber")
        and _ADDED_BY_THIS_ACT.search(x.get("basis") or "")
        and len(adds := [y for y in events if y["action"] == "add" and (y["year"], y["chapter"]) == (x["year"], x["chapter"])])
        > 1
        and any((y.get("effective") or "") >= (x.get("effective") or "") for y in adds)
    }
    for e in events:
        if id(e) in done:
            continue
        # an amendment of the add's own year "as added by" the add's act (1997 ch. 266 of 15-1071, "as added by Laws
        # 1997, chapter 4") amends the new section, though it took effect first: it goes with the add
        ahead = []
        if e["action"] == "add":
            mark = re.compile(rf"as added by Laws {e['year']}, chapter {re.escape(str(e['chapter']))}\b", re.I)
            ahead = [
                x
                for x in cur
                if x["year"] == e["year"]
                and x["chapter"] != e["chapter"]
                and x["action"] == "amend"
                and mark.search(x.get("basis") or "")
            ]
        rest = [x for x in cur if all(x is not a for a in ahead)]
        # a mention ("cited in the act's title only", 1991 Proposition 303 of 42-1491) changes nothing: the removal before it
        # is still the last thing done to the number; nor does what did not happen: a change that never took effect (1988
        # ch. 5's repeal of 41-1401, repealed before its day) or a referred act's the voters rejected (1984 H.C.R. 2001's
        # add and repeal of 36-437)
        # a measure printed as rejected or not on the ballot (1984 Proposition 302's text in the 1985 volume) ends nothing
        # where nothing before it took effect either: its repeal of 36-3203 follows only the measure's own add
        happened = [x for x in rest if not _did_not_happen(x) and x.get("effective_kind") not in ("rejected", "not_on_ballot")]
        last = [
            x
            for x in rest
            if (x["year"], x["chapter"]) != (e["year"], e["chapter"])
            and id(x) not in swaps
            and not _did_not_happen(x)
            and (happened or x.get("effective_kind") not in ("rejected", "not_on_ballot"))
        ][-1:]
        if e["action"] == "add":
            own = [x for x in recod if (x["year"], x["chapter"]) == (e["year"], e["chapter"]) and id(x) not in done]
            done |= {id(x) for x in own}
            # one that took effect before the act's add (Laws 1974, ch. 187: sec. 5 from the general date, sec. 6 from
            # January 1, 1975) is in the history already
            whole = any(x.get("_one_history") for x in own)
            own = [x for x in own if not any(x is y for y in cur)]
            ends = bool(last) and last[0]["action"] in ("repeal", "renumber")
            # a repeal by a later act that took effect before this add's day, and is of this add (the add is marked as
            # never taking effect by a repeal of that day, or the repeal names it, "as added by Laws 1981, chapter 207"),
            # cancelled the add (14-1406: 2003 ch. 212 adds it from January 1, 2006; 2004 ch. 148 repeals it on August
            # 25, 2004): where nothing before the repeal added, amended or renumbered in the number, there was no earlier
            # section. One that names no add ended the section the number held (28-1609: 1996 ch. 333)
            if (
                ends
                and last[0]["action"] == "repeal"
                and any(
                    last[0]["year"] > a["year"]
                    and bool(a.get("effective"))
                    and (last[0].get("effective") or "") < a["effective"]
                    and (
                        ((a.get("never_took_effect") or {}).get("effective") or "-") == last[0].get("effective")
                        or re.search(
                            rf"as added by Laws {a['year']}, chapter {re.escape(str(a['chapter']))}\b", last[0].get("basis") or ""
                        )
                    )
                    # this add, or one before it that the repeal cancelled (the 2008 add of 14-1406 is no new section)
                    for a in [e] + [x for x in rest if x["action"] == "add" and x.get("never_took_effect")]
                )
                and not any(
                    x["action"] in ("add", "amend", "renumber_in")
                    for x in rest
                    if not _did_not_happen(x) and x.get("effective_kind") not in ("rejected", "not_on_ballot")
                )
            ):
                ends = False
            # another act's removal of the same day parts the add only where the headings show it: two acts of one day
            # have no order of their own (2016 chs. 27 and 28, mirror acts, of 9-500.36; 1998 ch. 69's repeal of the
            # article ch. 303 adds again, 11-361; 1977 ch. 136's of the article ch. 130 enacts anew, 20-664)
            # acts of one year only: an earlier year's act that takes effect the same day was enacted before, and the
            # add after it is ordered by that (13-1206: 1977 ch. 142 renumbers it 13-3806 and 1978 ch. 215 enacts a new
            # one, both from October 1, 1978; 28-2012: 1996 ch. 76's repeal of the day 1997 ch. 1 enacts the recodified
            # one, the old section gone with its chapter since 1989)
            same_day = (
                ends
                and last[0]["year"] == e["year"]
                and bool(e.get("effective"))
                and last[0].get("effective") == e.get("effective")
            )
            # a repeal of one version of the section (28-5709's 1997 ch. 1, "as added by Laws 1995, chapter 132") did
            # not end the section by itself: an add after it is a new section only where the headings show it (13-604)
            shown_only = same_day or bool(last and last[0].get("version_only"))
            if not whole and (
                (ends and (differs(e, False, True) if shown_only else differs(e)))
                or (not ends and own and last and differs(e, True))
            ):
                # the unit's repeal by the adding act is the end where what stood before it was a repeal of one version
                # only (13-3307: 1979 ch. 195 repeals the version "as amended by Laws 1978, chapter 201"; 1987 ch. 71
                # sec. 3 repeals the chapter, sec. 4 adds the section again)
                kept = (
                    own
                    if not ends
                    else [x for x in own if x.get("_reenacts") and _VERSION_REPEALED.search(last[0].get("basis") or "")]
                )
                eras.append((rest + kept, e, last[0]["action"] if ends else "repeal"))
                cur = ahead
            else:
                # a chapter or article repealed and enacted again under the same heading: one history, the repeal shown
                # before the act's add (21-301: Laws 1970, ch. 124, secs. 6 and 7)
                cur.extend(x for x in own if x.get("_reenacts"))
        cur.append(e)
    return eras, cur


def _voter_protection(con: sqlite3.Connection, sec: str, result: dict, caveats: list) -> None:
    """A section the voters enacted or amended (Legislative Council's Proposition 105 table): its rows, and the
    caveat that the legislature may amend it only to further the measure and by three-fourths of each house."""
    try:
        rows = _rows(
            con,
            "SELECT section, action, election, fund, type, prop, later_action FROM voter_protected WHERE number = ?"
            " ORDER BY election, id",
            (sec,),
        )
    except sqlite3.OperationalError as e:  # an index built before the table
        _schema_gap(e)
        return
    if not rows:
        return
    out = []
    for r in rows:
        r = prop105.normalize(r)  # an index built before "2006 $" was split
        v = prop105.version(r.pop("section"))
        if v is not None:
            r["version"] = v  # 13-1204's two versions, each amended by 2024 Prop. 311
        if r not in out:
            out.append(r)
    result["voter_protected"] = out
    props = ", ".join(dict.fromkeys(f"{r['election']} Prop. {r['prop']} ({r['action'].lower()})" for r in out))
    versions = sorted({r["version"] for r in out if "version" in r})
    if len(versions) > 1:
        props += f", in versions {' and '.join(str(v) for v in versions)} of the section"
    caveats.append(
        caveat(
            "voter_protected",
            f"Voter-protected: {props}. The legislature may amend it only to further the "
            "measure's purposes, by three-fourths of each house, and may not repeal it (Ariz. Const. art. IV, "
            "pt. 1, sec. 1, para. 6), as Legislative Council's Proposition 105 table lists it.",
        )
    )


_SESSION_LAW = re.compile(r"L(\d{2}),\s*(?:(\d)SS,\s*)?Ch\.\s*(\d+),\s*sec\.\s*(\d+)", re.I)
_COUNCIL_LAWS = re.compile(r"\bL(\d{2}),\s*(?:(\d)SS,\s*)?Ch\.\s*(\d+)")
_ORDINAL = {"1": "1st", "2": "2nd", "3": "3rd"}


def _laws_citation(text: str) -> str:
    """Council's abbreviated session-law citations written out: "L19, Ch. 1, sec. 8" as "Laws 2019, ch. 1, sec. 8",
    "L18, 1SS, Ch. 1" as "Laws 2018, 1st S.S., ch. 1". Council's list starts in the 2000s, but a two-digit year after
    this one is read as of the 1900s."""

    def full(m: re.Match) -> str:
        yy = int(m[1])
        year = 2000 + yy if 2000 + yy <= dt.date.today().year else 1900 + yy
        ss = f"{_ORDINAL.get(m[2], m[2] + 'th')} S.S., " if m[2] else ""
        return f"Laws {year}, {ss}ch. {m[3]}"

    return _COUNCIL_LAWS.sub(full, text)


def _complete_after(con: sqlite3.Connection, sec: str, date: str) -> tuple[int, str, bool] | None:
    """The newest compilation that holds every section its listing names for `sec`'s title and was made after `date`:
    (year, when it was made, whether it holds `sec`). In one, a section missing is gone; one still there is law."""
    title = sec.split("-")[0]
    if not title.isdigit():
        return None
    for (year,) in con.execute(
        "SELECT compilation_year FROM coverage WHERE title = ? AND listed > 0 AND archived >= listed"
        " ORDER BY compilation_year DESC LIMIT 1",
        (int(title),),
    ):
        made = con.execute(
            "SELECT MAX(creation_date) FROM section_versions WHERE compilation_year = ? AND title = ?", (year, int(title))
        ).fetchone()[0]
        if not made or made <= date:
            return None
        held = (
            con.execute(
                "SELECT 1 FROM section_versions WHERE section = ? AND compilation_year = ? AND chars >= 200", (sec, year)
            ).fetchone()
            is not None
        )
        return year, made, held
    return None


def _added_after(con: sqlite3.Connection, sec: str, date: str) -> list[str]:
    """The acts that added `sec` after it was repealed on `date` (15-217: repealed July 1, 2025, added by Laws 2025,
    ch. 242), taking an act without its own date to come in the year of its session."""
    return list(
        dict.fromkeys(
            f"Laws {r['year']}, ch. {r['chapter']}"
            for r in _rows(
                con,
                "SELECT year, chapter, effective FROM events WHERE section = ? AND action = 'add' AND year >= ? ORDER BY year",
                (sec, int(date[:4])),
            )
            if (r["effective"] or f"{r['year']}-12-31") > date
        )
    )


_CITED_ACT = re.compile(r"L(\d{2}),\s*(?:(\d)SS,\s*)?Ch\.\s*(\d+)", re.I)


def _repeal_changed_since(con: sqlite3.Connection, r: dict) -> tuple[list[str], list[str], list[str], list[dict], bool]:
    """The acts after Council's list (its ``edition``, the newest session it reads) that changed the session-law section
    setting a delayed repeal, which may have moved its date; and the acts of any year that repealed it, undoing the
    repeal (Laws 2025 ch. 238 sec. 9 repealed Laws 2023 ch. 138 sec. 2, 26-107's repeal, though Council's 2026 list,
    reading the 2025 session, still gives it). A repeal that a later act's amendment outlives was of one version only
    (Laws 2013 ch. 168 and 2019 ch. 279 repealed versions of Laws 2008 ch. 243 sec. 6; Laws 2026 ch. 134 amends another).

    An act of the edition's own year counts when Council's citation does not name it ("as amended by L25, Ch. 55"):
    the list can miss one (its 2026 edition gives 31-291's article July 1, 2026 from Laws 2021 ch. 403 sec. 15, which
    Laws 2025 ch. 229 sec. 3 had moved to after June 30, 2029). The third list holds those of the edition's year that
    amended the section, not repealed it: Council read their session and still gave the old date, so it may be stale.
    The fourth holds every uncited amending act's section (act_id, act_section, year, label), newest last, whose text
    may state the moved date (_moved_repeal_date). The last says whether an act repealing it took effect before the
    repeal's date, so the repeal never happened."""
    rows = []
    if (m := _SESSION_LAW.search(r["act_citation"] or "")) and r["edition"]:
        yy, special, chapter, act_sec = m.groups()
        law_year = 2000 + int(yy) if 2000 + int(yy) <= r["edition"] else 1900 + int(yy)
        rows = _rows(
            con,
            "SELECT DISTINCT a.id AS act_id, a.year, a.session_slug, a.chapter, s.act_section, s.action,"
            " COALESCE(s.eff_date, a.effective_date) AS effective FROM act_sections s JOIN acts a ON a.id = s.act_id"
            " WHERE s.target_year = ? AND s.target_session = ? AND s.target_chapter = ? AND s.target_section = ?"
            " AND a.year >= ? ORDER BY a.year, CAST(a.chapter AS INTEGER)",
            (law_year, f"special-{special}" if special else "regular", chapter, act_sec, law_year),
        )
    cited = {(int(yy), sp or "", str(int(ch))) for yy, sp, ch in _CITED_ACT.findall(r["act_citation"] or "")}

    def uncited(x: dict) -> bool:
        if x["year"] > r["edition"]:
            return True
        sp = re.search(r"(\d)(?:st|nd|rd|th)-special", x["session_slug"] or "")
        return x["year"] == r["edition"] and (x["year"] % 100, sp.group(1) if sp else "", str(x["chapter"])) not in cited

    last_amend = max((x["year"] for x in rows if x["action"] != "repeal"), default=0)
    later = [x for x in rows if uncited(x)]
    moved = list(dict.fromkeys(f"Laws {x['year']}, ch. {x['chapter']}" for x in later))
    amended = list(
        dict.fromkeys(
            f"Laws {x['year']}, ch. {x['chapter']}" for x in later if x["year"] == r["edition"] and x["action"] != "repeal"
        )
    )
    undoing = [x for x in rows if x["action"] == "repeal" and x["year"] > last_amend]
    undone = list(dict.fromkeys(f"Laws {x['year']}, ch. {x['chapter']}" for x in undoing))
    # repealed before the day it was to take effect: the repeal never happened (26-107's, 2028, by Laws 2025 ch. 238)
    cancelled = bool(r.get("date")) and any((x["effective"] or f"{x['year']}-99") < r["date"] for x in undoing)
    amends = [
        {"act_id": x["act_id"], "act_section": x["act_section"], "year": x["year"],
         "label": f"Laws {x['year']}, ch. {x['chapter']}, sec. {x['act_section']}"}
        for x in later if x["action"] != "repeal"
    ]  # fmt: skip
    return moved, undone, amended, amends, cancelled


_REPEAL_MONTHS = {m: i for i, m in enumerate(
    ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
     "december"), start=1)}  # fmt: skip
_REPEALED_AFTER = re.compile(
    # the struck year the OCR printed beside the new one, read as junk: "December 31, 3888 1993" (1988 ch. 251 sec. 11),
    # "+697 1991", "1995 ++1997"; and before the month: "2063 JULY 1, 2004" (2003 ch. 223 sec. 9)
    # "repealed FOR TAXABLE YEARS BEGINNING from and after" (2009 ch. 33 sec. 26); the struck day and year left after a
    # struck month ("~~June~~ 30-2023 DECEMBER 31, 2022": 2022 ch. 314 sec. 8)
    r"(?P<subject>[^\n]*?)\b(?:[i1l]s|are)\s+repealed\s+(?:for\s+taxable\s+years\s+beginning\s+)?from\s+and\s+after\s+"
    r"(?:[+~]*\d{1,4}(?:[-\u2014]\d{4})?\s+)?(?P<month>[a-z]+)\s+"
    r"(?P<day>\d{1,2}),\s*(?:[+~]*\d{3,4}\s*[+~]*\s*(?=\d{4}\b))?(?P<year>\d{4})",
    re.I,
)
# a date given as a session's end: "is repealed from and after THE DATE OF THE SINE DIE ADJOURNMENT OF THE FORTY-EIGHTH
# LEGISLATURE, SECOND REGULAR SESSION" (2007 ch. 234 sec. 2, 15-103), read as that day where the index holds it
_SINE_DIE = re.compile(
    r"\bthe\s+date\s+of\s+the\s+sine\s+die\s+adjournment\s+of\s+the\s+(?P<leg>[a-z]+(?:[-\s][a-z]+)?)\s+legislature,\s*"
    r"(?P<ses>first|second|third|fourth|fifth|sixth|seventh|eighth|ninth)\s+(?P<kind>regular|special)\s+session\b",
    re.I,
)
_ORDINAL_UNITS = {
    w: i + 1 for i, w in enumerate("first second third fourth fifth sixth seventh eighth ninth".split())
} | {"tenth": 10, "eleventh": 11, "twelfth": 12, "thirteenth": 13, "fourteenth": 14, "fifteenth": 15, "sixteenth": 16,
     "seventeenth": 17, "eighteenth": 18, "nineteenth": 19}  # fmt: skip
_ORDINAL_TENS = {"twent": 20, "thirt": 30, "fort": 40, "fift": 50, "sixt": 60, "sevent": 70}


def _ordinal_number(words: str) -> int | None:
    """ "forty-eighth" 48, "fiftieth" 50, "nineteenth" 19; None where the words are not an ordinal."""
    w = words.lower().replace(" ", "-")
    if w in _ORDINAL_UNITS:
        return _ORDINAL_UNITS[w]
    tens, _, unit = w.partition("-")
    base = next((n for k, n in _ORDINAL_TENS.items() if tens.startswith(k)), None)
    if base is None:
        return None
    if not unit:
        return base if tens.endswith("ieth") else None
    return base + _ORDINAL_UNITS[unit] if tens.endswith("y") and unit in _ORDINAL_UNITS and _ORDINAL_UNITS[unit] < 10 else None


def _sine_die_said(con: sqlite3.Connection, e: dict) -> str:
    """Where the act that moved ``e``'s repeal names a session's end, not a day (``_SINE_DIE``): said, with the day
    the sessions table gives it."""
    by = e.get("amended_by") or {}
    text = _amending_text(con, {**by, "target": (e.get("year"), str(e.get("chapter")), str(e.get("act_section")))})
    m = _SINE_DIE.search(text)
    if not m:
        return ""
    day = _sine_die_dated(con, m[0])
    if day == m[0]:
        return ""
    named = " ".join(m[0].lower().split())
    return f' (the act names "{named}" in place of a day: {day}, as the index gives it)'


OPEN_SESSION_NOTE = "The session has not adjourned; no sine die or general effective date yet."


def _session_row(sess: sqlite3.Row) -> dict:
    """A sessions row as served: one that has convened and has no sine die has not adjourned, and says so
    (``sine_die_note``), so that its null sine die and general effective date are not taken for gaps in the index."""
    out = dict(sess)
    if out.get("convened") and not out.get("sine_die"):
        out["sine_die_note"] = OPEN_SESSION_NOTE
    return out


def _sine_die_dated(con: sqlite3.Connection, text: str) -> str:
    """``text`` with a session's end named in words ("the date of the sine die adjournment of the forty-eighth
    legislature, second regular session") replaced by that day as the sessions table gives it ("June 27, 2008"), so the
    repeal readers take it as a date; left as it is where the index does not hold the day."""

    def day(m: re.Match) -> str:
        leg = _ordinal_number(m["leg"])
        n = _ORDINAL_UNITS.get(m["ses"].lower())
        if leg is None or n is None:
            return m[0]
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n, "th")
        try:
            row = con.execute(
                "SELECT sine_die FROM sessions WHERE legislature = ? AND session = ?",
                (leg, f"{n}{suffix} {m['kind'].capitalize()} Session"),
            ).fetchone()
        except sqlite3.OperationalError as err:
            _schema_gap(err)
            return m[0]
        if not row or not row[0]:
            return m[0]
        d = dt.date.fromisoformat(row[0])
        return f"{d.strftime('%B')} {d.day}, {d.year}"

    return _SINE_DIE.sub(day, text)


_ACT_UNIT = re.compile(r"title\s+(\d+),\s*chapter\s+([\d.]+)(?:,\s*article\s+([\d.]+))?", re.I)
_SECTION_NUMBER = re.compile(r"\b\d+-\d+(?:\.\d+)?\b")


def _moved_repeal_date(con: sqlite3.Connection, amends: list[dict], sec: str, citation: str) -> tuple[str, str] | None:
    """The one date the newest amending act that states any gives `sec` (``_repeal_dates``), with that act's label; None
    where it states none, or two (a date on each of two conditions)."""
    for a in reversed(amends):
        if dates := _repeal_dates(con, a, sec, citation):
            return (dates[0], a["label"]) if len(dates) == 1 else None
    return None


def _repeal_dates(con: sqlite3.Connection, a: dict, sec: str, citation: str) -> list[str]:
    """The repeal dates act section `a`, amending the session-law section, states for `sec`: its text as amended, struck words (~~2026~~) left out ("repealed from and after June 30, 2029" gives
    2029-07-01, 31-291's article by Laws 2025 ch. 229 sec. 3). A sentence naming `sec` wins over one naming its
    chapter or article (Laws 2025 ch. 239 sec. 8 repeals 36-1803 to 36-1807 after December 31, 2026 and the rest of
    title 36, chapter 16 after June 30, 2027). Every date found at the nearest level, in order, without repeats; empty
    where the text states none that can be placed."""
    text = re.sub(r"~~.*?~~", "", _struck_title_kept(_sine_die_dated(con, _amending_text(con, a))), flags=re.S)
    # a struck date the OCR did not mark, the new one marked as added: "June30 ++December 31,++ 1990" (1990 ch. 379)
    text = re.sub(r"\b[A-Za-z]+\s*\d{1,2},?\s*\+\+\s*([A-Za-z]+\s+\d{1,2},?)\s*\+\+", r"\1", text)
    text = _ocr_section_numbers(text)
    named, units = [], []
    for m in _REPEALED_AFTER.finditer(text):
        # the sentence that names the section, not one before it on the line (2001 ch. 114 sec. 6: its 28-8528
        # sentence is struck; the next one, for 30-723, dates nothing of 28-8528)
        subject = re.split(r"(?<=[a-z\d)])\.\s+(?=[A-Z][a-z])(?!Arizona\s+Revised)", m["subject"])[-1]  # not "LAWS 2008. CHAPTER"
        month = _REPEAL_MONTHS.get(m["month"].lower())
        if not month:
            continue
        try:
            when = (dt.date(int(m["year"]), month, int(m["day"])) + dt.timedelta(days=1)).isoformat()
        except ValueError:
            continue
        if a.get("year") and not a["year"] <= int(m["year"]) <= a["year"] + 60:  # an OCR year (2802 for 2002)
            continue
        if re.search(r"\bsections?\s+\d+\b[^\n]*\bof\s+this\s+act\b", subject, re.I):
            continue  # "Section 34 of this act is repealed": the act's own section, not a statute
        if re.search(r"\bthe\s+following\b", subject, re.I):  # "B. The following are repealed ...:" and a list
            items = re.split(r"\n\s*[A-Z]\.\s", text[m.end() :], maxsplit=1)[0]
            if sec in _SECTION_NUMBER.findall(items):
                named.append(when)
            continue
        if sec in _SECTION_NUMBER.findall(subject):
            named.append(when)
        elif u := _ACT_UNIT.search(subject):
            units.append((u.groups(), when))
        elif not _SECTION_NUMBER.findall(subject) and not re.search(r"\bsections?\b", subject, re.I):
            units.append((None, when))  # "This article is repealed from and after ...": no number to read
    # two dates for the section in one text: a date on each of two conditions (2004 ch. 185 sec. 5: June 30, 2005
    # if the federal government reauthorizes welfare reform by July 1, 2004, else June 30, 2006): not read
    if named:
        return list(dict.fromkeys(named))
    if units:
        row = con.execute(
            "SELECT title, chapter, article FROM section_versions WHERE section = ? ORDER BY compilation_year DESC LIMIT 1",
            (sec,),
        ).fetchone()
        cu = _UNIT.search(citation or "")  # Council's "Title 31, Ch. 2, Art. 7"
        hits = set()
        for unit, when in units:
            if unit is None and len(units) == 1:
                hits.add(when)
            if unit is None:
                continue
            t, c, art = unit
            if row and str(row[0]) == t and str(row[1]) == c and (art is None or str(row[2]) == art):
                hits.add(when)
            elif cu and cu.groups() == unit:
                hits.add(when)
        # no compilation or citation places the section, and the text states one date for every unit it names
        # (1989 ch. 2 sec. 7: "Title 16, chapter 8, article 2 ... is repealed from and after June 30, 1991", 16-1121)
        if not hits and not row and not cu and len({w for _, w in units}) == 1:
            hits.add(units[0][1])
        return sorted(hits)  # two dates for the unit holding the section (2004 ch. 185's article 9): not read
    return []


def _scheduled_repeal(con: sqlite3.Connection, sec: str, in_force_by: str, result: dict, caveats: list) -> None:
    """Legislative Council's Statutory Delayed Repeals: a repeal an act set for a later date or a condition, or a
    statute in effect only once a condition is met; and any act after the sessions the list reads that amended the
    session-law section setting it, which may have moved the date. Once the date has passed, the newest whole-title
    compilation made after it says whether the section went."""
    try:
        rows = _rows(
            con,
            "SELECT number, kind, citation, et_seq, date, condition, act_citation, subject, edition, source"
            " FROM delayed_repeals WHERE number = ?",
            (sec,),
        )
    except sqlite3.OperationalError as e:  # an index built before the table
        _schema_gap(e)
        return
    rows += _unit_repeals(con, sec, {r["citation"] for r in rows})
    if not rows and (printed := _printed_only_repeal(con, sec)):
        result.setdefault("scheduled_repeal", []).append(printed["row"])
        caveats.append(caveat("scheduled_repeal", printed["text"], changed_since=[]))
        return
    # Council's list gives the day a repeal takes effect (1/1/44 for an act's "from and after December 31, 2043")
    for r in rows:
        what = sec if r["citation"] == sec else f"{r['citation']}, which holds {sec},"
        by = f"by {_laws_citation(r['act_citation'])}" + (f" ({r['subject']})" if r["subject"] else "")
        moved, undone, amended, amends, _ = _repeal_changed_since(con, r)
        listed_only = False  # the caveat opens with the list's date, not as fact
        superseded = None  # Council's date, where a later act states another (31-291: July 1, 2026, moved to 2029)
        restated = None  # the later act that states Council's own date (Laws 2025 ch. 239 sec. 8 keeps 36-1803's)
        if r["kind"] == "repeal" and r["date"] and not undone and (mv := _moved_repeal_date(con, amends, sec, r["citation"])):
            amended = []  # the act states the date: it is not stale
            if mv[0] != r["date"]:
                superseded = {"council_date": r["date"], "date_source": mv[1]}
                r = {**r, "date": mv[0], **superseded}
            else:
                restated = mv[1]
        if r["kind"] == "conditional":
            code = "conditional_enactment"
            deadline = f"by {r['date']}" if r["date"] else (r["condition"] or "no deadline").lower()
            text = f"{what} takes effect only once a condition is met ({deadline}), {by}: the compiled text may not be in effect."
        elif undone:  # 2025 ch. 208 repealed Laws 2012, ch. 287, sec. 2, which was to repeal 38-961's article
            when = f" effective {r['date']}" if r["date"] else ""
            code, text = (
                "scheduled_repeal",
                (
                    f"{what} was set to be repealed{when} "
                    f"{by}, but {', '.join(undone)} repealed that provision, so the repeal is undone if it took effect first."
                ),
            )
        elif r["date"] and amended:  # a later act changed the repeal: Council's date, passed or not, may be stale
            code, text = (
                "scheduled_repeal",
                (
                    f"{what} was set to be repealed effective {r['date']} {by}, but {', '.join(amended)} later amended "
                    "that provision, which Council's list does not cite: the date given is Council's, and the repeal "
                    "may have moved."
                ),
            )
        elif r["date"] and r["date"] <= in_force_by and (again := _added_after(con, sec, r["date"])):
            code, text = (
                "scheduled_repeal",
                (f"{what} was set to be repealed effective {r['date']} {by}, and {', '.join(again)} added it again."),
            )
        elif r["date"] and r["date"] <= in_force_by and (later_comp := _complete_after(con, sec, r["date"])):
            comp, made, held = later_comp
            code, text = (
                "scheduled_repeal",
                (
                    f"{what} was set to be repealed effective {r['date']} {by}, "
                    + (
                        f"but the {comp} compilation (made {made}, the whole title) still holds it: the repeal did not take, "
                        "or a later act added it again."
                        if held
                        else f"and the {comp} compilation (made {made}, the whole title) no longer holds it: it was repealed."
                    )
                ),
            )
        elif r["date"] and r["date"] <= in_force_by:
            code, text = (
                "scheduled_repeal",
                f"{what} was set to be repealed effective {r['date']} {by}: the text returned may no longer be law.",
            )
        elif r["date"] and not superseded and not restated and (since := [m for m in moved if m not in amended]):
            # a later act changed the provision setting the date: Council's date is not stated as fact (41-608.04's
            # 2027-01-01, which Laws 2026 ch. 134 moved; the 2026 compilation prints "(Rpld. 1/1/32)")
            listed_only = True
            code, text = (
                "scheduled_repeal",
                f"Legislative Council's list gives {what} as repealed effective {r['date']} {by}, but since that list "
                f"{', '.join(since)} changed the session-law section that sets it, so that date may no longer hold"
                f"{_printed_heading_note(con, sec)}.",
            )
        elif r["date"]:
            code, text = "scheduled_repeal", f"{what} is set to be repealed effective {r['date']} {by}."
        else:
            code, text = "scheduled_repeal", f"{what} is to be repealed on a condition ({r['condition'] or 'see the act'}) {by}."
        if superseded:
            text += (
                f" {superseded['date_source']} moved it there from {superseded['council_date']}, the date Council's list"
                " still gives; check the act."
            )
        elif restated:
            text += f" {restated}, a later act that changed the session-law section that sets it, states the same date."
        elif (since := [m for m in moved if m not in amended]) and not undone and not listed_only:
            text += f" Since that list, {', '.join(since)} changed the session-law section that sets it, which may have moved the date."
        if amended and not r["date"] and not undone:
            text += f" {', '.join(amended)}, which Council's citation does not name, also amended the session-law section that sets it."
        result.setdefault(code, []).append({**r, "changed_since": moved})
        # after a moved day the caveat ends on Council's earlier day: the list's source line would read as if Council
        # listed the new one (45-615.01)
        caveats.append(
            caveat(code, text if superseded else f"{text} As {r['source']} lists it; check the act.", changed_since=moved)
        )


def _printed_only_repeal(con: sqlite3.Connection, sec: str) -> dict | None:
    """A repeal the section's text prints under its heading ("(Rpld. 10/1/28)", "(Conditionally Rpld.)") that no row of
    Council's list holds, by get_scheduled_repeals' rules for such rows: the newest text that mentions a repeal, and not
    a date before the years the list reads nor an undated repeal of a section a later whole-title compilation no longer
    lists. The act setting it is named where exactly one indexed repeal of the section gives the printed date (or, for
    one with no date, is conditional): 13-604.01's by Laws 2026 ch. 109 sec. 2."""
    found = None
    for y, b in con.execute(
        "SELECT compilation_year, body FROM fts_sections WHERE fts_sections MATCH 'Rpld' AND section = ?", (sec,)
    ):
        found = (int(y), b)  # the last, as get_scheduled_repeals keeps it
    if found is None or not (p := printed_repeal(found[1], found[0])):
        return None
    y = found[0]
    lists = _rows(con, "SELECT DISTINCT edition, source FROM delayed_repeals WHERE edition IS NOT NULL")
    newest = max(lists, key=lambda r: r["edition"], default=None)
    through = newest["edition"] if newest else dt.date.today().year - 1
    if p["date"] and p["date"] < f"{through}-01-01":
        return None
    if not p["date"]:
        title = int(sec.split("-")[0]) if sec.split("-")[0].isdigit() else None
        if title is not None:
            done = _title_completeness(con, title)
            top = max((int(k) for k in done if str(k).isdigit()), default=y)
            if _not_in_complete_listing(done, title, sec, y, top):
                return None
    named = _rows(
        con,
        "SELECT a.year, a.chapter, s.act_section, s.eff_kind, s.eff_date FROM act_sections s JOIN acts a ON a.id = s.act_id"
        " WHERE s.section = ? AND s.action = 'repeal'",
        (sec,),
    )
    if p["date"]:
        setting = [r for r in named if r["eff_kind"] == "stated" and r["eff_date"] == p["date"]]
    else:
        setting = [r for r in named if p["conditional"] and r["eff_kind"] == "conditional"]
    act = (
        f"Laws {setting[0]['year']}, ch. {setting[0]['chapter']}, sec. {setting[0]['act_section']}"
        if len(setting) == 1 and setting[0]["act_section"]
        else None
    )
    m = re.search(r"\d{4}", newest["source"] or "") if newest else None
    listed = f"Legislative Council's list ({m.group(0)})" if m else "Legislative Council's list"
    head = f'The {y} compilation prints "{p["printed"]}" under {sec}\'s heading: '
    if p["date"]:
        text = head + (
            f"a repeal set for {p['date']} by {act}, which {listed} does not hold."
            if act
            else f"a repeal set for {p['date']} that {listed} does not hold. Find the act that sets it before relying on the date."
        )
    else:
        text = head + (
            f"a repeal on a condition, by {act}, that {listed} does not hold; the text gives no date."
            if act
            else f"a repeal on a condition that {listed} does not hold; the text gives no date. Find the act that sets it."
        )
    row = {
        "kind": "conditional_repeal" if p["conditional"] else "repeal", "citation": sec, "date": p["date"],
        "condition": "conditionally repealed; the text gives no date" if p["conditional"] else None,
        "source": PRINTED_SOURCE, "printed": p["printed"], "compilation_year": y,
    }  # fmt: skip
    return {"row": row, "text": text}


def _unit_repeals(con: sqlite3.Connection, sec: str, seen: set) -> list[dict]:
    """Council's rows for a chapter or article that holds ``sec`` though the row numbers another of its sections
    (Title 36, Ch. 16 is listed under 36-1801; it holds 36-1802 to 36-1807), by the sections get_scheduled_repeals
    gives the unit (_unit_sections)."""
    head = con.execute(
        "SELECT title, chapter, article FROM section_versions WHERE section = ? ORDER BY compilation_year DESC LIMIT 1",
        (sec,),
    ).fetchone()
    if not head:
        return []
    found = []
    for r in _rows(
        con,
        "SELECT kind, citation, et_seq, date, condition, act_citation, subject, edition, source FROM delayed_repeals"
        " WHERE et_seq = 1 AND number != ? ORDER BY id",
        (sec,),
    ):
        m = _UNIT.match(r["citation"] or "")
        if (
            r["citation"] in seen
            or not m
            or (int(m[1]), m[2]) != (head[0], head[1])
            or (m[3] and m[3] != head[2])
            or sec not in _unit_sections(con, r["citation"], r["edition"])
        ):
            continue
        seen.add(r["citation"])
        found.append(r)
    return found


def _printed_heading_note(con: sqlite3.Connection, sec: str) -> str:
    """ "; the 2026 compilation's heading prints (Rpld. 1/1/32)": the dated repeal note the newest compilation prints
    under the section's heading, or nothing."""
    row = con.execute(
        "SELECT compilation_year, body_z FROM section_versions WHERE section = ?"
        " ORDER BY compilation_year DESC, version DESC LIMIT 1",
        (sec,),
    ).fetchone()
    note = printed_repeal(unz(row[1]), int(row[0])) if row and row[1] else None
    return f"; the {row[0]} compilation's heading prints {note['printed']}" if row and note and note["date"] else ""


def _emergency_disputed(con: sqlite3.Connection, act_id: int) -> str | None:
    """Why an act printed with an emergency clause may have taken the general effective date instead: Legislative
    Council's Table of Sections Affected lists its sections as general ("G") and none as emergency, and none of the House's
    or Senate's staff summaries of it mentions an emergency (2011 ch. 357, 2016 ch. 372). The clause can fail its two-thirds
    vote while the print keeps it. None unless both say so."""
    try:
        row = con.execute("SELECT * FROM acts WHERE id = ?", (act_id,)).fetchone()
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return None
    if not row:
        return None
    note = dict(row).get("effective_note") if hasattr(row, "keys") else None
    # the build gave it the general effective date (index.fix_failed_emergencies); a measure's note is its
    # proclamation's (index.fix_measure_effective), not a failed emergency clause
    # only the note fix_failed_emergencies writes: a rejected measure's ("Rejected by the voters ...", kind 'rejected') and
    # a proclamation's are not a failed clause
    if note and row["effective_kind"] == "general" and note.startswith("The act prints an emergency clause"):
        why = (
            "The bill passed over the veto short of the three-fourths an emergency measure needs"
            if "three-fourths" in note
            else "The clause failed its two-thirds vote"
        )
        return f"{note} {why}, so the general effective date is given; the printed clause is kept in effective_clause."
    if row["effective_kind"] != "emergency":
        return None
    if journal := emergency.passed_without_emergency(con, act_id):
        failed = (
            "the bill passed over the veto short of the three-fourths an emergency measure needs"
            if "three-fourths" in journal
            else "the clause failed its two-thirds vote"
        )
        return f"The act prints an emergency clause, but {journal}: {failed}, so the act takes the general effective date."
    try:
        codes = [
            r[0] for r in con.execute("SELECT effective FROM council_sections WHERE act_id = ? AND effective <> ''", (act_id,))
        ]
        summaries = [r[0] or "" for r in con.execute("SELECT text FROM act_summaries WHERE act_id = ?", (act_id,))]
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return None
    if (
        not codes
        or not summaries
        or any(re.sub(r"[()]", "", c).upper().startswith("E") for c in codes)
        or not all(re.match(r"G|\d", re.sub(r"[()]", "", c).upper()) for c in codes)
        or not any(re.sub(r"[()]", "", c).upper().startswith("G") for c in codes)
        or any("emergenc" in s.lower() for s in summaries)
    ):
        return None
    return (
        f"The act prints an emergency clause, but Legislative Council lists its {len(codes)} sections as taking effect on the "
        f"general effective date and the {len(summaries)} staff summar{'y' if len(summaries) == 1 else 'ies'} of it name no emergency: "
        "the clause may have failed its two-thirds vote. Treat the effective date as the general one unless the journal shows otherwise."
    )


def own_scopes(con: sqlite3.Connection, act_id: int, sec: str) -> set[tuple[str, str, str | None]]:
    """The (title, chapter, article) an act puts ``sec`` in as it adds or amends it: the add's own placement, or the
    chapter or article the same act section adds (2022 ch. 330 sec. 2 adds title 36, chapter 16, holding 36-1802)."""
    rows = con.execute(
        "SELECT act_section, scope_title, scope_chapter, scope_article FROM act_sections WHERE act_id = ? AND section = ?"
        " AND action IN ('add', 'amend')",
        (act_id, sec),
    ).fetchall()
    out = {(str(r[1]), str(r[2]), r[3] and str(r[3])) for r in rows if r[1] and r[2]}
    units = {r[0] for r in rows if r[0]}
    if units:
        out |= {
            (str(t), str(c), a and str(a))
            for t, c, a in con.execute(
                "SELECT scope_title, scope_chapter, scope_article FROM act_sections WHERE act_id = ? AND section IS NULL"
                " AND action IN ('add_chapter', 'add_article') AND scope_title IS NOT NULL AND scope_chapter IS NOT NULL"
                f" AND act_section IN ({','.join('?' * len(units))})",
                (act_id, *sorted(units)),
            )
        }
    return {s for s in out if s[0] == sec.split("-")[0]}


def in_own_scope(scopes: set[tuple[str, str, str | None]], title, chapter, article) -> bool:
    """A repeal of title ``title``, chapter ``chapter`` (article ``article``) reaches a section the act placed in one of
    ``scopes`` (``own_scopes``)."""
    return bool(chapter) and any(
        t == str(title) and c == str(chapter) and (not article or a == str(article)) for t, c, a in scopes
    )


_AS_ADDED_BY_THIS_ACT = re.compile(r"^as added by (?:section \d+ of )?this act\b")


_ADDING_LEAD = re.compile(
    r"Title\s+(\d+),\s+chapter\s+(\d+(?:\.\d+)?)(?:,\s+article\s+(\d+(?:\.\d+)?))?,\s+Arizona\s+Revised\s+Statutes,"
    # "..., as added by Laws 1995, chapter 132, section 3, is amended by adding article 2" (1996 ch. 76 sec. 214)
    r"(?:\s+as\s+(?:added|amended)\s+by\s+Laws\s+\d{4}(?:,\s+[a-z]+\s+special\s+session)?(?:,\s+(?:chapter|sections?)\s+[\d.]+(?:\s+and\s+[\d.]+)?)+,)?"
    # "is amended, by adding" and "is amended. by adding" as printed (1960 ch. 126, 1961 ch. 62); "article 5.2 to read" is
    # article 5.2, not a range "article 5 to ..." read back into article 5 (1956 ch. 6, 1974 ch. 198)
    r"\s+[\w‘'\"]?is\s+amended[.,]?\s+by\s+adding\s+(?:a\s+)?(?:new\s+)?"
    r"(?:(sections?)|article\s+(\d+(?:\.\d+)?)(?![\d.])(?!\s*(?:to|through)\s+(?!read\b))|(articles))"
    r"|Title\s+(\d+),\s+Arizona\s+Revised\s+Statutes,\s+[\w‘'\"]?is\s+amended[.,]?\s+by\s+adding\s+(?:a\s+)?(?:new\s+)?chapter\s+(\d+(?:\.\d+)?)"
    # a whole title ("Arizona Revised Statutes are amended by adding a new title 43", 1978 ch. 213): its sections are
    # placed by the chapter and article headings printed over them
    r"|(?:The\s+)?Arizona\s+Revised\s+Statutes,?\s+(?:is|are)\s+amended\s+by\s+adding\s+(?:a\s+)?new\s+title\s+(\d+)\b",
    re.I,
)


def _adding_lead(body: str) -> re.Match | None:
    """``_ADDING_LEAD`` in the first 400 characters of an adding unit (its whitespace collapsed), the lead-in's chapter
    and title also read in the order "Chapter 3, title 41, Arizona Revised Statutes, ..." (1956 ch. 6 sec. 1): the two are
    swapped in place, the same length, so the match's offsets are the unit's own."""
    head = re.sub(
        r"\b[Cc]hapter(\s+)(\d+(?:\.\d+)?),(\s+)title(\s+)(\d+),",
        lambda m: f"Title{m[1]}{m[5]},{m[3]}chapter{m[4]}{m[2]},",
        body[:400],
        count=1,
    )
    return _ADDING_LEAD.search(head)


# a heading the adding unit prints over its sections: "ARTICLE 1. GENERAL PROVISIONS", "CHAPTER 14 UNIFORM COMMERCIAL CODE"
_PRINTED_ARTICLE = re.compile(r"\b(?:ARTICLE|Article)\s+(\d+(?:\.\d+)?)\.\s+[A-Z]")
_PRINTED_CHAPTER = re.compile(r"\b(?:CHAPTER|Chapter)\s+(\d+(?:\.\d+)?)\.?\s+[A-Z]{2}")


# a heading pattern that is a cross-reference, by what stands before it: "... TITLE 41, CHAPTER 6, ARTICLE 1. THE HEARING
# ..." (1973 ch. 116 sec. 2), "pursuant to article 2. The ...", "of chapter 3. ..."
_NOT_A_HEADING_BEFORE = re.compile(
    r"(?:\b(?:title|chapter|article)\s+[\d.]+\s*,\s*(?:and\s+)?"
    r"|\b(?:of|to|in|under|and|or|by|with|this|that|said|the|under|through|see|per)\s*)$",
    re.I,
)
# a section number in a list a "section(s)" begins, not that section's heading: "as provided in sections 44-2212 and
# 44-2315. Whether ..." (1967 ch. 3 sec. 5)
_LISTED_SECTION_BEFORE = re.compile(r"\bsections?\s+(?:(?!\.\s)[^;:])*?(?:,|\band\b|\bor\b|\bthrough\b|\bto\b)\s*$", re.I)


def _headings(pattern: re.Pattern, text: str, start: int, end: int) -> list[re.Match]:
    """The matches of a heading ``pattern`` in ``text[start:end]`` that stand as headings, not cross-references."""
    return [
        h
        for h in pattern.finditer(text, start, end)
        if not _NOT_A_HEADING_BEFORE.search(text[max(0, h.start() - 40) : h.start()])
    ]


def _section_heading(text: str, sec: str, start: int) -> re.Match | None:
    """``sec``'s own heading line in an adding unit ("44-2201. SHORT TITLE"), not a mention of it in a list of sections."""
    pattern = re.compile(rf"(?<![\d.-]){re.escape(sec)}\.\s+[A-Z]")
    m = pattern.search(text, start)
    while m and (
        re.search(r"\bsections?\s+$", text[max(0, m.start() - 12) : m.start()], re.I)
        or _LISTED_SECTION_BEFORE.search(text[max(0, m.start() - 120) : m.start()])
    ):
        m = pattern.search(text, m.end())
    return m


def _printed_place(text: str, sec: str, start: int, header: str | None = None) -> tuple[str | None, str | None] | None:
    """The chapter and article headings an adding unit prints before ``sec``'s own heading ("ARTICLE 1. GENERAL
    PROVISIONS 44-2201. SHORT TITLE", 1967 ch. 3 sec. 5, which adds chapter 14, articles 1 to 10): None where the
    section's heading is not found after ``start``. A heading pattern a cross-reference makes ("TITLE 41, CHAPTER 6,
    ARTICLE 1. THE HEARING") is not a heading, nor is the running page header ``header`` prints, the act's own chapter."""
    m = _section_heading(text, sec, start)
    if not m:
        return None
    articles = _headings(_PRINTED_ARTICLE, text, start, m.start())
    chapters = [c for c in _headings(_PRINTED_CHAPTER, text, start, m.start()) if c[1] != header]
    article = articles[-1][1] if articles and (not chapters or articles[-1].start() > chapters[-1].start()) else None
    if article and len(articles) >= 1 and (after := _headings(_PRINTED_ARTICLE, text, m.start(), len(text))):
        # "ARTICLE 2. ... ARTICLE 8. ... ARTICLE 4." (1992 ch. 113 sec. 2, an OCR'd 3): a heading above both the one
        # before it and the one after it, those two in order, is misread, and places nothing
        before = float(articles[-2][1]) if len(articles) >= 2 else None
        nxt = float(after[0][1])
        if before is not None and before < nxt < float(article):
            article = None
    return (chapters[-1][1] if chapters else None), article


def _highest_article(con: sqlite3.Connection, title: str, chapter: str) -> float | None:
    """The highest article any compilation holds in title ``title``, chapter ``chapter``; None where it holds none (the
    compilations begin in the late 1990s, so a chapter gone before then has none)."""
    key = (id(con), str(title), str(chapter))
    if key in _HIGHEST_ARTICLE:
        return _HIGHEST_ARTICLE[key]
    try:
        rows = con.execute(
            "SELECT DISTINCT article FROM section_versions WHERE section >= ? AND section < ? AND chapter = ?",
            (f"{title}-", f"{title}.", str(chapter)),
        ).fetchall()
    except sqlite3.OperationalError as err:
        _schema_gap(err)
        return None
    nums = [float(a) for (a,) in rows if a and re.fullmatch(r"\d+(?:\.\d+)?", str(a))]
    if len(_HIGHEST_ARTICLE) > 4096:
        _HIGHEST_ARTICLE.clear()
    _HIGHEST_ARTICLE[key] = max(nums) if nums else None
    return _HIGHEST_ARTICLE[key]


_HIGHEST_ARTICLE: dict[tuple[int, str, str], float | None] = {}


def _adding_place(
    con: sqlite3.Connection, body: str, sec: str, title: str, own_chapter: str | None = None
) -> tuple[str, str, int | None] | None:
    """Where an adding unit (``body``, its whitespace collapsed) places ``sec``: (chapter, article, where its heading
    stands), from the lead-in, or for a lead-in adding a chapter or a run of articles from the headings printed over the
    section. An article heading of 20 or more, above every article the compilations hold in the chapter, is an OCR
    misreading ("ARTICLE 38" for 3, 1980 ch. 248 sec. 3): it gives no placement, and the lead-in's stands. None where the lead-in is not one
    adding to ``title``."""
    m = _adding_lead(body)
    if not m or (m[1] or m[7] or m[9]) != title:
        return None
    chapter, article = (m[2], m[3] or m[5] or "") if m[1] else (m[8] or "", "")
    heading = _section_heading(body, sec, m.end())
    if m[6] or m[8] or m[9]:
        # the running page header, the act's own chapter ("CHAPTER 69", 1975 ch. 69 sec. 2 adding title 10, chapter 1,
        # articles 1 to 12), is no chapter heading of the title, unless the lead-in adds that chapter
        header = own_chapter if own_chapter and own_chapter != (m[2] or m[8]) else None
        place = _printed_place(body, sec, m.end(), header)
        if m[9] and place and place[0]:
            chapter = place[0]
        if place and place[1]:
            # the compilations leave many sections' article unread, so a lower one is not taken for a misreading
            top = _highest_article(con, title, place[0] or chapter)
            if float(place[1]) < 20 or float(place[1]) <= (top or 0):
                chapter, article = place[0] or chapter, place[1]
    if not chapter:
        return None  # a new title whose chapter heading over the section is not read
    return chapter, article, heading.start() if heading else None


def _placed_by_adding_act(con: sqlite3.Connection, sec: str) -> list[tuple]:
    """Where the acts that add ``sec`` place it, from each adding unit's own words ("Title 42, chapter 3, article 5,
    Arizona Revised Statutes, is amended by adding sections 42-681, 42-682, 42-683 ...", "... chapter 1 ... by adding
    article 5.1", "Title 44 ... by adding chapter 14"): (effective, year, chapter, article, "Laws Y, ch. C, § N") in
    date order. For a section no compilation holds, as a chapter's or an article's repeal reaches it only by where it
    sat."""
    title = sec.split("-")[0]
    out = []
    for r in _rows(
        con,
        "SELECT e.act_id, e.act_section, e.year, e.chapter, e.effective, u.body_z FROM events e"
        " JOIN act_units u ON u.act_id = e.act_id AND u.number = e.act_section"
        " WHERE e.section = ? AND e.action = 'add'",
        (sec,),
    ):
        body = re.sub(r"\s+", " ", unz(r["body_z"]) if r["body_z"] else "")
        m = _adding_lead(body)
        if not (place := _adding_place(con, body, sec, title, str(r["chapter"]))) or not m:
            continue
        chapter, article, _ = place
        if m[1] and m[4] and not re.search(rf"\b{re.escape(sec)}\b", unz(r["body_z"])[:2000]):
            continue  # the lead-in adds other sections; this one the parser read elsewhere in the unit
        label = f"Laws {r['year']}, ch. {r['chapter']}, § {r['act_section']}"
        out.append((r["effective"] or f"{r['year']}-99", r["year"], chapter, article, label, r["act_id"]))
    return sorted(out)


def _unit_heading(con: sqlite3.Connection, act_id: int, act_section: str, chapter: str, article: str | None) -> str | None:
    """The heading an act section prints for the article (else the chapter) it adds: "ARTICLE 2. COUNCIL ON CHILDREN'S
    BEHAVIORAL HEALTH"."""
    body = con.execute(
        "SELECT body_z FROM act_units WHERE act_id = ? AND number = ? ORDER BY id LIMIT 1", (act_id, str(act_section))
    ).fetchone()
    text = re.sub(r"\s+", " ", unz(body[0]) if body and body[0] else "")
    unit = rf"ARTICLE\s+{re.escape(str(article))}" if article else rf"CHAPTER\s+{re.escape(str(chapter))}"
    m = re.search(unit + r"\.?\s+([A-Z][A-Z0-9 ,;:'&\-]{3,120}?)(?=\s+ARTICLE|\s+\d{1,2}[A-Za-z]?-\d|\s+[A-Z][a-z]|$)", text)
    return m[1].strip(" ,;") if m else None


def _subject_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]+", text.lower()) if len(w) > 3 and w not in ("relating", "arizona")}


def _names_another_unit(con: sqlite3.Connection, r: dict, title: str, placed: tuple) -> bool:
    """Scope repeal ``r`` names its chapter or article by subject ("Title 36, chapter 34, article 2 ... relating to the
    council on children's behavioral health, is repealed", Laws 1999, ch. 262, sec. 18), and the act that placed the
    section there (``placed``, of ``_placed_by_adding_act``) gave the unit another heading while a different act gave a
    like-numbered unit that subject (Laws 1988, ch. 136's article 2, the council; ch. 315's article 2, a service system,
    since compiled as article 3): the repeal is of the other act's unit, and does not reach the section."""
    body = con.execute(
        "SELECT body_z FROM act_units WHERE act_id = ? AND number = ? ORDER BY id LIMIT 1", (r["act_id"], str(r["act_section"]))
    ).fetchone()
    text = re.sub(r"\s+", " ", unz(body[0]) if body and body[0] else "")
    chapter, article = str(r["scope_chapter"]), (str(r["scope_article"]) if r["scope_article"] else None)
    unit = rf"chapter\s+{re.escape(chapter)}\b" + (rf",\s+article\s+{re.escape(article)}\b" if article else "")
    m = re.search(unit + r"[^.;]*?\brelating to ([^,.;]+)", text, re.I)  # the subject in the unit's own sentence
    if not m or not (subject := _subject_words(m[1])):
        return False
    own_section = placed[4].rsplit("§ ", 1)[-1]
    own = _unit_heading(con, placed[5], own_section, chapter, article)
    if own is None or subject <= _subject_words(own):
        return False
    action = "add_article" if article else "add_chapter"
    try:
        others = con.execute(
            "SELECT s.act_id, s.act_section FROM act_sections s JOIN acts a ON a.id = s.act_id WHERE s.section IS NULL"
            " AND s.action = ? AND s.scope_title = ? AND s.scope_chapter = ? AND coalesce(s.scope_article, '') = ?"
            " AND a.year <= ? AND s.act_id NOT IN (?, ?)",
            (action, title, chapter, article or "", r["year"], placed[5], r["act_id"]),
        ).fetchall()
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return False
    return any(
        (h := _unit_heading(con, act_id, n, chapter, article)) is not None and subject <= _subject_words(h)
        for act_id, n in others
    )


def _scope_unit_reading(con: sqlite3.Connection, r: dict, title: str) -> tuple[bool, str | None, int | None]:
    """What scope row ``r``'s own unit says of the chapter it removes: whether it repeals only the chapter's heading
    ("The chapter heading of title 20, chapter 10 ... is repealed", 1994 ch. 189 sec. 2), the date a delayed repeal
    states ("Title 15, chapter 11 ... is repealed on January 1, 1994", 1988 ch. 237 sec. 21; "from and after" a date
    gives the next day), and the year of the act it says added the chapter ("as added by Laws 1995, chapter 132",
    1996 ch. 76 sec. 1)."""
    body = con.execute(
        "SELECT body_z FROM act_units WHERE act_id = ? AND number = ? ORDER BY id LIMIT 1", (r["act_id"], str(r["act_section"]))
    ).fetchone()
    text = re.sub(r"\s+", " ", unz(body[0]) if body and body[0] else "")
    text = re.sub(r"\bJanvary\b", "January", text)  # the OCR's month in Laws 1988, ch. 239, sec. 4
    # the chapter alone, in a list ("Title 37, chapters 1 and 2 ... are repealed", Laws 1988, ch. 239, sec. 4), or after
    # another chapter's article ("Title 45, chapter 1, article 1 and chapter 2 ... are repealed on January 1, 2001",
    # Laws 1990, ch. 13, sec. 5)
    chapter = re.escape(str(r["scope_chapter"]))
    listed = r"(?:[\w.]+(?:\s*,\s*(?:and\s+)?|\s+and\s+))*"
    after = rf"chapter\s+[\w.]+,\s+articles?\s+{listed}[\w.]+\s+and\s+chapter\s+"
    for m in re.finditer(rf"\btitle\s+{title},\s+(?:chapters?\s+{listed}|{after}){chapter}\b", text, re.I):
        end = re.search(
            r"\b(?:is|are)\s+(?:repealed|transferred)\b(?:\s+(on|from\s+and\s+after)\s+" + _CLAUSE_DATE.pattern + ")?",
            text[m.end() :],
        )
        if not end or re.search(r"\btitle\s+\d", text[m.end() : m.end() + end.start()], re.I):
            continue
        heading = bool(re.search(r"\bheadings?\s+of\s+$", text[max(0, m.start() - 40) : m.start()], re.I))
        when = None
        if end[1] and end[2]:
            try:
                d = dt.date(int(end[4]), _CLAUSE_MONTHS.index(end[2]) + 1, int(end[3]))
                when = (d + dt.timedelta(days=1 if end[1].lower() != "on" else 0)).isoformat()
            except ValueError:
                pass
        added = re.search(r"\bas\s+added\s+by\s+Laws\s+(\d{4})", text[m.end() : m.end() + end.start()], re.I)
        return heading, when, int(added[1]) if added else None
    return False, None, None


def _scope_listed_sections(con: sqlite3.Connection, r: dict) -> set[str] | None:
    """The sections a scope repeal names as the whole of what it repeals: Laws 1973, ch. 157, sec. 60 repeals "Title
    41, chapter 4, articles 2, 2.1, 3, 4 and 5, Arizona Revised Statutes, as composed of the following listed sections"
    and lists them (41-731 to 41-797); the sections Laws 1972, ch. 141 had added to those articles (41-739, 41-761) are
    not among them and stayed. None where the unit gives no such list, or where the list holds a range ("41-731
    through 41-737"), whose sections between its ends the list does not print: the whole articles' repeal stands."""
    body = con.execute(
        "SELECT body_z FROM act_units WHERE act_id = ? AND number = ? ORDER BY id LIMIT 1", (r["act_id"], str(r["act_section"]))
    ).fetchone()
    text = re.sub(r"\s+", " ", unz(body[0]) if body and body[0] else "")
    m = re.search(r"\bas\s+composed\s+of\s+the\s+following\s+listed\s+sections\b", text, re.I)
    if not m:
        return None
    listed = text[m.end() :]
    if re.search(rf"{_SECTION_NUMBER.pattern}\s*(?:,\s*)?(?:through|to|thru|[-–—])\s*(?:sections?\s+)?\d", listed, re.I):
        return None
    return set(_SECTION_NUMBER.findall(listed))


def _scope_repeals(
    con: sqlite3.Connection, sec: str, acting: set[int], changed_in: set[int] | None = None, recodified: bool = False
) -> list[dict]:
    """The repeals of a whole title, chapter or article that held `sec` ("Titles 2, 18 and 28, Arizona Revised Statutes,
    are repealed", 1995 ch. 132), as events of `sec`. Where the section sat is the latest compilation's before the act,
    else the earliest one held; a section no compilation holds matches only a title's repeal. An act that also adds or
    amends `sec` (acts in `acting`) re-enacted it, so its repeal of the chapter is not the section's end. With no
    compilation before the act, a repeal reaches `sec` only when an act changed `sec` in an earlier year (`changed_in`, the
    years of its events): a repealed number is often filled again (title 32, chapter 5: repealed 1958, new sections 1984;
    title 28: repealed 1995, recodified the same year). A transfer of a whole chapter or article ("Title 9, chapter 6 ...
    is transferred and renumbered for placement in title 48 ... as chapter 4") is placed the same way, as a renumber
    without a new number (its basis says where the sections went). With ``recodified``, the repeal of the whole title by
    an act that also adds `sec` (a recodification: 1995 ch. 132's title 28, 1979 ch. 209's title 16) is an event too,
    for the history to part the number's earlier section from the one the act enacted (``_reuse_eras``)."""
    title = sec.split("-")[0]
    if not title.isdigit():
        return []
    try:
        rows = _rows(
            con,
            "SELECT s.act_id, s.act_section, s.action, s.scope_title, s.scope_chapter, s.scope_article, s.basis, s.confidence,"
            " a.session_slug, a.year, a.kind AS act_kind, a.chapter, a.bill, a.title_text,"
            " COALESCE(s.eff_date, a.effective_date) AS effective, COALESCE(s.eff_kind, a.effective_kind) AS effective_kind,"
            " (s.eff_uncertain OR a.effective_uncertain) AS uncertain, COALESCE(s.eff_clause, a.effective_clause) AS clause"
            " FROM act_sections s JOIN acts a ON a.id = s.act_id WHERE s.action IN ('repeal', 'renumber') AND s.section IS NULL"
            " AND s.target_kind = 'ars' AND s.scope_title = ?",
            (title,),
        )
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return []
    places = con.execute(
        "SELECT compilation_year, chapter, article FROM section_versions WHERE section = ? ORDER BY compilation_year", (sec,)
    ).fetchall()
    rows.sort(key=lambda r: (r["effective"] or f"{r['year']}-99", r["year"]))  # the first removal first
    out = []
    own: dict[int, set] = {}
    added: list[tuple] | None = None
    ends: list[tuple] | None = None
    placed_by: dict[tuple, sqlite3.Row | dict] = {}
    lives: list[tuple] | None = None
    for r in rows:
        mine = reach = False
        recod = (
            recodified and r["act_id"] in acting and (_recodifies(con, r, title, sec) or _reenacts_unit(con, r, sec, changed_in))
        )
        if r["act_id"] in acting and not recod:
            # an act that adds or amends `sec` and repeals its chapter or article later ("as added by this act, is
            # repealed from and after December 31, 2026", 2022 ch. 330) set the section's end: that repeal is an event
            if r["action"] != "repeal" or not _delayed_past_own(con, r, sec):
                continue
            if r["act_id"] not in own:
                own[r["act_id"]] = own_scopes(con, r["act_id"], sec)
            # placed by the act itself, else (an amendment) by the compilations as any other repeal is
            mine = in_own_scope(own[r["act_id"]], title, r["scope_chapter"], r["scope_article"])
        if not mine and _AS_ADDED_BY_THIS_ACT.search(r["basis"] or ""):
            continue  # the chapter or article the act itself adds (2019 ch. 270's article 9), not the one it replaced
        if (
            not mine
            and r["action"] == "repeal"
            and sec in _NOT_REACHED.get((r["year"], str(r["chapter"])), ())
            and _readds_and_section_lives_on(con, r, sec)
        ):
            continue  # the act re-adds the chapter it repeals, and the section is amended next: it was re-enacted
        if not r["scope_chapter"] and not (r["basis"] or "").startswith("Titles "):
            # a title-only repeal is often a chapter the OCR or the parser lost; sure only as "Titles 2, 18 and 28", or
            # where the act's own title repeals the whole title (1981 ch. 1: "repealing title 15, Arizona Revised
            # Statutes, except chapter 9, article 4"), its exception honoured
            whole = _whole_title_repeal(r, title)
            if whole is None or _in_excepted_part(sec, *whole):
                continue
            if not recod and r["act_id"] in acting:
                continue  # an act that names `sec` re-enacted it with the new title (a rewrite, one section)
            reach = not recod  # whether it ended the section is seen against the section's other events, below
        before = [p for p in places if p[0] < r["year"]][-1:]
        if (
            not mine
            and not before
            and r["effective_kind"] in ("rejected", "not_on_ballot")
            and r["scope_chapter"]
            and r["scope_article"]
            and places
            and con.execute(
                "SELECT 1 FROM events WHERE section = ? AND action IN ('add', 'renumber_in') AND year > ? AND year <= ?"
                " AND coalesce(effective_kind, '') NOT IN ('rejected', 'not_on_ballot')",
                (sec, r["year"], places[0][0]),
            ).fetchone()
        ):
            # an article repeal, or an article renumbering, in a measure that never took effect, placed only by a
            # compilation of a section added (or renumbered into the number) after it (36-3311, added in 2025 and placed
            # by the 2026 compilation, is not reached by 1985's Proposition 302).
            # A chapter repeal of the kind (the same measure's of 36-3203) is served as the last release served it until
            # the rule is widened
            continue
        same_year = r["action"] == "renumber" and not places and r["year"] in (changed_in or ())  # placed below
        if not mine and not before and not same_year and not any(y < r["year"] for y in (changed_in or ())):
            continue  # no evidence the section existed when its title, chapter or article was repealed
        if not mine and r["scope_chapter"]:
            if lives is None:
                lives = _own_lives(con, sec)
            when = (r["effective"] or f"{r['year']}-99", r["year"])
            # ended also by a repeal of one version that names its last add or amendment (``_last_version_ends``), or by
            # an earlier repeal of its chapter or article shown on it where the unit has since been enacted again without
            # it (36-1201: 1989 ch. 94 sec. 3's chapter 10, before 1998 ch. 178 sec. 18 repealed the new chapter 10);
            # not where an add of the section enacted by then waits for its day (40-601: 1981 ch. 207's, of July 1, 1982,
            # which 1982 ch. 286's repeal of the chapter cancelled)
            this_unit = f"Title {title}, chapter {r['scope_chapter']}" + (
                f", article {r['scope_article']}" if r["scope_article"] else ""
            )
            gone = _last_version_ends(con, sec) + [
                (e["effective"] or f"{e['year']}-99", e["year"], False)
                for e in out
                if e["action"] == "repeal"
                and e["scope"] == this_unit  # that very unit
                # not where the act section repeals other articles too: the section may be in one of those (38-822, of
                # article 3.1, shown with article 3's repeals: Laws 1985, ch. 309, sec. 3 repeals "articles 3 and 3.1")
                and not any(
                    x["act_id"] == r["act_id"]
                    and x["act_section"] == r["act_section"]
                    and x["scope_chapter"] == r["scope_chapter"]
                    and x["scope_article"] != r["scope_article"]
                    for x in rows
                )
                and e.get("effective_kind") not in ("rejected", "not_on_ballot")
                and not _took_no_effect(con, e)
                and any(
                    (e["effective"] or f"{e['year']}-99") <= (a[0] or f"{a[1]}-99") <= when[0]
                    and (a[2] == "add_chapter" or str(a[3]) == str(r["scope_article"]))
                    for a in _chapter_enacted_anew(con, title, str(r["scope_chapter"]))
                )
            ]
            waiting = con.execute(
                "SELECT 1 FROM events WHERE section = ? AND action = 'add' AND year <= ? AND effective > ? LIMIT 1",
                (sec, r["year"], when[0]),
            ).fetchone()
            closed = _closed_at(lives, when, [p[0] for p in places]) or (
                bool(gone) and not waiting and _closed_at(sorted(lives + gone), when, [p[0] for p in places])
            )
            if closed and not (_unit_names(con, r["act_id"], r["act_section"], sec)):
                # the section's own repeal or renumbering had ended it, with no add since: not in the chapter (unless the
                # act section names it, as 1973 ch. 157, sec. 60 lists 41-754 a month after 1972 ch. 141 moved it)
                continue
        if mine:
            where = None
        elif r["scope_chapter"]:
            at = before or places[:1]
            prior: list[tuple] = []
            if not places:
                # in no compilation: placed where the act that added it, before this repeal, says it goes (1985 ch.
                # 264 adds 42-683 to title 42, chapter 3, article 5; 1997 ch. 150 repeals chapter 3)
                if added is None:
                    added = _placed_by_adding_act(con, sec)
                at_r = (r["effective"] or f"{r['year']}-99", r["year"])
                # a transfer of the whole chapter carries what another act added to it that day (1985 ch. 190 sec. 15
                # moves title 36, chapter 11 to title 48 the day 1985 ch. 361 adds its article 2: 36-1341.12); a repeal
                # of that day against an add of that day is left as it was
                prior = [
                    x
                    for x in added
                    if (x[0], x[1]) < at_r or (r["action"] == "renumber" and (x[0], x[1]) == at_r and x[5] != r["act_id"])
                ]
                at = [(prior[-1][4], prior[-1][2], prior[-1][3])] if prior else []
                if prior and placed_by.get(prior[-1]) is not None:
                    continue  # a placement holds to the section's first removal: this add's is already used
                if prior and ends is None:
                    ends = sorted(
                        (x["effective"] or f"{x['year']}-99", x["year"])
                        for x in _dict_rows(
                            con, "SELECT * FROM events WHERE section = ? AND action IN ('repeal', 'renumber')", (sec,)
                        )
                        if not _VERSION_REPEALED.search(x["basis"] or "") and not _this_act_version(con, sec, x)
                    )
                when = (r["effective"] or f"{r['year']}-99", r["year"])
                if prior and any((prior[-1][0], prior[-1][1]) < end < when for end in ends or ()):
                    continue  # the section's own repeal came first
                if prior and _placement_lapsed(con, sec, title, prior[-1], r, rows, when):
                    continue
                if prior and _names_another_unit(con, r, title, prior[-1]):
                    continue  # the repeal names, by its subject, the like-numbered article another act added
            if (
                not at
                or str(at[0][1]) != str(r["scope_chapter"])
                or (r["scope_article"] and str(at[0][2]) != str(r["scope_article"]))
            ):
                continue
            where = f"{at[0][0]} compilation" if places else at[0][0]
            if not places and not (r["action"] == "repeal" and _took_no_effect(con, {**r, "section": sec})):
                # a repeal that never took effect uses no placement (41-995: 1995 ch. 147's repeal of title 41, chapter
                # 5, article 8, cancelled by 1996 ch. 161, which repeals the article itself)
                placed_by[prior[-1]] = r
        else:
            where = None
        effective = r["effective"]
        if r["scope_chapter"] and not mine:
            heading, delayed, _ = _scope_unit_reading(con, r, title)
            if heading:
                continue  # only the chapter's heading: its sections stay
            if (listed := _scope_listed_sections(con, r)) is not None and sec not in listed:
                continue  # the articles "as composed of the following listed sections": only those went
            if not places:
                # a delayed repeal at its own date, for a section placed by its adding act (36-3425: 1990 ch. 41 repeals
                # chapter 34 on January 1, 1996); a compiled section's sunsets were often moved by later acts, which
                # this does not read, so they keep the act's date as before
                effective = delayed or effective
        scope = (
            f"Title {title}"
            + (f", chapter {r['scope_chapter']}" if r["scope_chapter"] else "")
            + (f", article {r['scope_article']}" if r["scope_article"] else "")
        )
        found = _transfer_destination(con, sec, r) if r["action"] == "renumber" else None
        moved = found[0] if found else None
        out.append(
            {
                "section": sec,
                "act_id": r["act_id"],
                "session_slug": r["session_slug"],
                "year": r["year"],
                "act_kind": r["act_kind"],
                "chapter": r["chapter"],
                "bill": r["bill"],
                "act_section": r["act_section"],
                "action": r["action"],
                "new_number": moved,
                "confidence": r["confidence"],
                "basis": f"{'repealed' if r['action'] == 'repeal' else 'transferred'} with {scope}"
                + (
                    f" (where the act itself places {sec})"
                    if mine
                    else f" (where {where} places {sec})"
                    if where and not places
                    else f" (where the {where} places {sec})"
                    if where
                    else ""
                )
                + (
                    (
                        f"; its new number, {moved}, is taken from the compilation's headings, not read from the act"
                        if found and found[1] == "headings"
                        else f"; its new number, {moved}, is taken from its place in the run, the compilation's"
                        " headings of the sections on both sides agreeing, not read from the act"
                    )
                    if moved
                    else "; its new number is not given"
                    if r["action"] == "renumber"
                    else ""
                )
                + (f": {r['basis']}" if r["basis"] else ""),
                "effective": effective,
                "effective_kind": r["effective_kind"],
                "uncertain": r["uncertain"],
                "clause": r["clause"],
                "subject": act_subject(r["title_text"]),
                "scope": scope,
                "_reach": reach,
                # a chapter or article repealed and enacted again by one act (``_reenacts_unit``)
                "_reenacts": bool(recod and r["scope_chapter"]),
                "_one_history": bool(recod and r["scope_chapter"]) and _began_that_day(con, r, sec),
                # "Titles 2, 18 and 28 ... are repealed" (1995 ch. 132), by an act holding no row of `sec`
                "_titles": not r["scope_chapter"] and not recod and (r["basis"] or "").startswith("Titles "),
            }
        )
    seen: set[tuple] = set()
    for e in list(out):
        if e["_reenacts"]:
            if (key := (e["act_id"], e["act_section"])) in seen:
                out.remove(e)  # a chapter's row and an article's of one act section: one repeal
            seen.add(key)
    others = [e for e in out if not e["_reach"]]
    # a whole-title repeal of a section an earlier repeal of its chapter or article had ended, the section placed there
    # by its adding act's own row (15-1621: 1980 2nd S.S. ch. 9 sec. 84's chapter 16, before 1981 ch. 1's title 15):
    # that chapter's repeal is the section's end, shown in the title's place
    for w in [e for e in out if e["scope"] == f"Title {title}" and e["action"] == "repeal"]:
        placed = _placed_chapter_ends(con, sec, w)
        last = _last_before(_title_repeal_rows(con, sec, w, others), w) if placed else None
        hit = [p for p in placed if p[0] == last]
        if not hit or last is None or last[4] != "repeal":
            continue
        # only where the title's repeal would be shown without that chapter's: one already left off stays so
        if w["_reach"]:
            shown = _title_repeal_reaches(con, sec, w, places, others, placed=False)
        else:
            shown = not (w["_titles"] and _gone_before(_title_repeal_rows(con, sec, w, others, placed=False), w))
        if not shown:
            continue
        _, label, x = hit[0]
        src = next(
            q
            for q in rows
            if (q["act_id"], str(q["act_section"]), str(q["scope_chapter"]), str(q["scope_article"]))
            == (x["act_id"], str(x["act_section"]), str(x["scope_chapter"]), str(x["scope_article"]))
        )
        scope = f"Title {title}, chapter {src['scope_chapter']}" + (
            f", article {src['scope_article']}" if src["scope_article"] else ""
        )
        if any(e["act_id"] == src["act_id"] and e["scope"] == scope for e in out):
            w["_drop"] = True
            continue
        delayed = _scope_unit_reading(con, src, title)[1]
        out.append(
            {
                **{k: w[k] for k in w if k.startswith("_")},
                "section": sec,
                "act_id": src["act_id"],
                "session_slug": src["session_slug"],
                "year": src["year"],
                "act_kind": src["act_kind"],
                "chapter": src["chapter"],
                "bill": src["bill"],
                "act_section": src["act_section"],
                "action": "repeal",
                "new_number": None,
                "confidence": src["confidence"],
                "basis": f"repealed with {scope} (where {label} places {sec})" + (f": {src['basis']}" if src["basis"] else ""),
                "effective": delayed or src["effective"],
                "effective_kind": src["effective_kind"],
                "uncertain": src["uncertain"],
                "clause": src["clause"],
                "subject": act_subject(src["title_text"]),
                "scope": scope,
                "_reach": False,
                "_titles": False,
                "_drop": False,
            }
        )
        w["_drop"] = True
    return [
        {k: v for k, v in e.items() if k not in ("_reach", "_titles", "_drop")}
        for e in out
        if not e.get("_drop")
        and (not e["_reach"] or _title_repeal_reaches(con, sec, e, places, others))
        and not (e["_titles"] and _gone_before(_title_repeal_rows(con, sec, e, others), e))
    ]


# "is transferred and renumbered for placement in title 48, Arizona Revised Statutes, as chapter 14" (1985 ch. 190
# sec. 15); "is transferred for placement as title 41, chapter 14, article 1.1" (1978 ch. 188 sec. 14)
_TRANSFER_PLACEMENT = re.compile(
    r"placement\s+(?:in|as)\s+(?:the\s+new\s+)?title\s+(\d+)(?:,\s*chapter\s+([\d.]+))?"
    r"(?:[^.]*?\bas\s+chapter\s+([\d.]+))?",
    re.I,
)


# a transfer's run, matched once against its destination chapter: (file, act, act section, title, chapter, run) ->
# (the destination's sections and headings, each run member's match)
_TRANSFER_RUN_CACHE: dict[tuple, tuple[list, dict[str, tuple[str, bool] | None]]] = {}


def _transfer_destination(con: sqlite3.Connection, sec: str, r: dict) -> tuple[str, str] | None:
    """The number a transfer of `sec`'s chapter or article gave it, where the act prints none: the section of the
    destination chapter whose heading, in the earliest compilation holding it, is `sec`'s heading, the only one that
    is, where every section of `sec`'s number run (36-1341 to 36-1341.41) matched so lands at one offset (36-1341.12 at
    48-2053, 36-1341 at 48-2041). A section whose heading was read but matches none takes the number at the run's
    offset where the nearest matched sections on both sides hold it and the destination chapter holds that number
    unmatched (36-1341.15, "Cost of publican", between 48-2055 and 48-2057: 48-2056, compiled "Costs"). Returns the
    number and how it was found ("headings" or "place"); None where the act names no destination chapter or neither
    settles it. One matched section alone gives no offset to check: it places only on a heading the same as its own
    (where two or more match, they must agree on one offset)."""
    m = _TRANSFER_PLACEMENT.search(r["basis"] or "")
    if not m or not (chapter := m[2] or m[3]):
        return None
    base = sec.split(".")[0]
    key = _file_key(con)
    key = key and (key, r["act_id"], str(r.get("act_section")), m[1], chapter, r["year"], base)
    if key and key in _TRANSFER_RUN_CACHE:
        dest, matched = _TRANSFER_RUN_CACHE[key]
    else:
        dest, matched = None, None
    if dest is None:
        dest = con.execute(
            "SELECT section, heading FROM section_versions v WHERE title = ? AND chapter = ? AND compilation_year >= ? "
            "AND compilation_year = (SELECT MIN(compilation_year) FROM section_versions w WHERE w.section = v.section "
            "AND w.title = v.title AND w.chapter = v.chapter AND w.compilation_year >= ?) GROUP BY section",
            (m[1], chapter, r["year"], r["year"]),
        ).fetchall()
    if not dest or sec in {d for d, _ in dest}:
        return None  # the chapter holds the section at its own number (2014 ch. 1 sec. 28 keeps 8-503)

    def heading(s: str) -> str | None:
        row = con.execute(
            "SELECT heading FROM section_versions WHERE section = ? AND compilation_year <= ? "
            "ORDER BY compilation_year DESC LIMIT 1",
            (s, r["year"]),
        ).fetchone()
        if row and row[0]:
            return row[0]
        for e in _rows(con, "SELECT * FROM events WHERE section = ? AND action = 'add' AND year <= ?", (s, r["year"])):
            if h := _printed_heading(con, s, e, run_on=True):
                return h
        return None

    def match(s: str) -> tuple[str, bool] | None:
        # an OCR'd heading ends at the line ("Plans; specifications; estimate of cost;") and may be misread
        # ("Redenotion"): compared with the compiled heading's same length, at 85 per cent alike; with whether it is
        # the same
        h = _norm_heading(heading(s))
        if len(h) < 4:
            return None
        rated = [(d, difflib.SequenceMatcher(None, h, _norm_heading(dh)[: max(len(h), 4)]).ratio()) for d, dh in dest]
        hits = [(d, q) for d, q in rated if q >= 0.85]
        return (hits[0][0], hits[0][1] == 1.0) if len(hits) == 1 else None

    def parts(s: str) -> tuple[int, int] | None:
        # None for a lettered number (47-4A101) or another the run's arithmetic cannot use
        whole, _, part = s.split("-", 1)[1].partition(".")
        return (int(whole), int(part or 0)) if whole.isdigit() and (part or "0").isdigit() else None

    if matched is None:
        # the run: the sections of `sec`'s number the act does not renumber itself (1996 ch. 192 sec. 2 prints 25-337
        # as 25-408; 25-337.02, added that day, is left to the compilation: 25-414)
        printed = {
            x
            for (x,) in con.execute(
                "SELECT section FROM act_sections WHERE act_id = ? AND action = 'renumber' AND new_number IS NOT NULL",
                (r["act_id"],),
            )
        }
        matched = {
            x: match(x)
            for (x,) in con.execute(
                "SELECT DISTINCT section FROM events WHERE section = ? OR section GLOB ?", (base, base + ".*")
            )
            if x not in printed
        }
        if key:
            if len(_TRANSFER_RUN_CACHE) > 4096:
                _TRANSFER_RUN_CACHE.clear()
            _TRANSFER_RUN_CACHE[key] = (dest, matched)
    me = parts(sec)
    if me is None:
        return None
    pairs = [(px, pd) for x, hit in matched.items() if hit and (px := parts(x)) and (pd := parts(hit[0]))]
    exact = [hit[1] for hit in matched.values() if hit]
    # one offset: the number moved whole (45-2360.01 as 48-3620.01) or the run's decimals made whole numbers
    # (36-1341.12 as 48-2053)
    moved = {(d[0] - x[0], d[1] - x[1]) for x, d in pairs}
    spread = {d[0] - x[1] for x, d in pairs} if all(d[1] == 0 for _, d in pairs) else set()
    if len(moved) != 1 and len(spread) != 1:
        return None
    if len(pairs) == 1 and not (len(exact) == 1 and exact[0]):
        return None  # one section matched, at 85 per cent: no second to check its offset against
    mine = matched[sec] if sec in matched else match(sec)
    if mine:
        # a lettered destination (47-4A101) is in no offset checked: not given
        return (mine[0], "headings") if parts(mine[0]) else None
    if len(_norm_heading(heading(sec))) < 4:
        return None  # no heading read: nothing to place
    below = [p for p in pairs if p[0] < me]
    above = [p for p in pairs if p[0] > me]
    if not below or not above:
        return None
    if len(moved) == 1:
        dw, dp = next(iter(moved))
        want = (me[0] + dw, me[1] + dp)
    else:
        want = (next(iter(spread)) + me[1], 0)
    taken = {d for _, d in pairs}
    found = [d for d, _ in dest if want not in taken and parts(d) == want]
    return (found[0], "place") if len(found) == 1 else None


# chapter repeals that, in this release, do not reach the sections named, by act (year, chapter). Laws 1974, ch. 185
# repeals title 36, chapter 5 and adds a new one; its sec. 2, read whole by two vision readers, adds 36-511 to 36-524 in
# article 2 and none of these numbers: the sections now under them are the act's 36-511 to 36-517 renumbered down by
# seven before 1979 by no act in our text (Laws 1979, ch. 64 amends them under these numbers), and 36-525 is not in the
# act. The 1958 sections of these numbers did end in 1974, but this release's reading of an earlier act's adds first
# brought the repeal to them, and serving it alone shows sections in force as repealed: they are served as the last
# release served them. The rule (``_readds_and_section_lives_on``) is right for every such act and comes with the next
# release; the 1974 act's other sections (36-504, 36-505, 36-508, 36-526 to 36-528) are served as the last release served
# them, with the repeal.
_NOT_REACHED: dict[tuple[int, str], frozenset[str]] = {
    (1974, "185"): frozenset({"36-506", "36-507", "36-509", "36-510", "36-525"}),
}


def _readds_and_section_lives_on(con: sqlite3.Connection, r: sqlite3.Row | dict, sec: str) -> bool:
    """Whether the act of chapter repeal ``r`` adds that same chapter anew ("Title 36 ... is amended by adding a new
    chapter 5, articles 1 through 9", 1974 ch. 185 sec. 2) and the next change of ``sec`` after the repeal is an
    amendment, not an add: the section went on in the new chapter, though the act's list of the sections it adds, as
    read, leaves it out (36-509, amended 1988). A section the new chapter does not hold again ends with the repeal."""
    if not r["scope_chapter"]:
        return False
    # the same chapter, or the same article of it, added anew; an article repealed and another added is not a
    # re-enactment (1977 ch. 136 repeals title 20, chapter 3, article 6 and adds its article 7)
    if r["scope_article"]:
        sql = " AND scope_chapter = ? AND scope_article = ?"
        args: tuple = (r["scope_chapter"], r["scope_article"])
    else:
        sql = " AND ((scope_chapter = ? AND scope_article IS NULL) OR basis = ? OR basis LIKE ?)"
        args = (r["scope_chapter"], f"a new chapter {r['scope_chapter']}", f"a new chapter {r['scope_chapter']},%")
    if not con.execute(
        "SELECT 1 FROM act_sections WHERE act_id = ? AND section IS NULL AND action IN ('add_chapter', 'add_article')"
        " AND scope_title = ?" + sql,
        (r["act_id"], r["scope_title"], *args),
    ).fetchone():
        return False
    when = r["effective"] or f"{r['year']}-99"
    nxt = con.execute(
        "SELECT action FROM events WHERE section = ? AND action IN ('add', 'amend', 'renumber', 'repeal')"
        " AND COALESCE(effective, year || '-99') > ? ORDER BY COALESCE(effective, year || '-99'), year LIMIT 1",
        (sec, when),
    ).fetchone()
    return bool(nxt) and nxt[0] == "amend"


def _own_lives(con: sqlite3.Connection, sec: str) -> list[tuple]:
    """The section's own adds and ends, in order: (date, year, True) for an add, an amendment or a renumbering to it,
    (date, year, False) for its whole repeal or a renumbering away (not a repeal of one version, "as amended by Laws
    ...", nor a change by a measure the voters rejected or that was not on the ballot: 2009 Proposition 200's repeal of
    6-1263), nor a delayed repeal a later act cancelled or moved past, or repealed before its day, which the history
    shows as never taking effect (``_repeal_date_moved``, ``_repealed_before_effective``); one a later act re-dated
    ends the section on its new day."""
    cur = con.execute(
        "SELECT section, action, effective, year, new_number, basis, effective_kind, act_id, act_section, session_slug, chapter"
        " FROM events WHERE section = ? AND action IN ('add', 'amend', 'renumber_in', 'repeal', 'renumber')",
        (sec,),
    )
    cols = [d[0] for d in cur.description]
    out = []
    for e in (dict(zip(cols, r)) for r in cur.fetchall()):
        action, eff, year = e["action"], e["effective"], e["year"]
        if e["effective_kind"] in ("rejected", "not_on_ballot"):
            continue
        if action == "repeal" and (_VERSION_REPEALED.search(e["basis"] or "") or _this_act_version(con, sec, e)):
            continue
        if action == "renumber" and e["new_number"] in (None, sec):
            continue
        if action == "repeal":
            chain = _repeal_date_moved(con, e)
            if chain and chain["cancelled"] or _repealed_before_effective(con, e):
                continue
            if chain and chain["by"] and chain["date"]:
                eff = chain["date"]
        out.append((eff or f"{year}-99", year, action in ("add", "amend", "renumber_in")))
    return sorted(out)


def _last_version_ends(con: sqlite3.Connection, sec: str) -> list[tuple]:
    """The section's repeals of one version ("as amended by Laws 1973, chapter 90, section 2") that name its last add or
    amendment before them, as ends in ``_own_lives``' shape: with no other version standing, the repeal ended the
    section (14-1042: added 1961, amended 1973 ch. 90, repealed by 1974 ch. 118 sec. 22 "as amended by Laws 1973,
    chapter 90")."""
    events = _dict_rows(
        con,
        "SELECT action, effective, year, chapter, basis, effective_kind FROM events WHERE section = ?"
        " AND action IN ('add', 'amend', 'renumber_in', 'repeal')",
        (sec,),
    )
    out = []
    for e in events:
        m = _VERSION_REPEALED.search(e["basis"] or "") if e["action"] == "repeal" else None
        named = re.search(r"Laws (\d{4}),[^;]*?chapter ([\w.]+)", m[1]) if m else None
        if not named or e["effective_kind"] in ("rejected", "not_on_ballot"):
            continue
        at = (e["effective"] or f"{e['year']}-99", e["year"])
        prior = sorted(
            (x["effective"] or f"{x['year']}-99", x["year"], str(x["chapter"])) for x in events if x["action"] != "repeal"
        )
        prior = [x for x in prior if (x[0], x[1]) < at]
        # another act of the named one's year, or in force the same day, also made a version (11-771.32: 1980 chs. 8 and
        # 240; 13-3307: renumbered in and amended from October 1, 1978): that one stood, and the section with it
        if (
            prior
            and (str(prior[-1][1]), prior[-1][2]) == (named[1], named[2])
            and not any(x[1] == prior[-1][1] or x[0] == prior[-1][0] for x in prior[:-1])
        ):
            out.append((at[0], at[1], False))
    return out


def _unit_names(con: sqlite3.Connection, act_id: int, act_section: object, sec: str) -> bool:
    """The act section's own text names ``sec`` whole (a list or table of the sections it repeals or moves: 2017 ch. 76,
    sec. 17's 41-2198; not 41-2198.01 for 41-2198)."""
    body = con.execute(
        "SELECT body_z FROM act_units WHERE act_id = ? AND number = ? ORDER BY id LIMIT 1", (act_id, str(act_section))
    ).fetchone()
    text = unz(body[0]) if body and body[0] else ""
    return re.search(rf"(?<![\d.-]){re.escape(sec)}(?![\d]|\.\d)", text) is not None


def _closed_at(lives: list[tuple], when: tuple, compiled: list[int]) -> bool:
    """Whether the section's last own event before ``when`` (date, year) ended it: a scope repeal or transfer then does
    not reach it, wherever a later compilation places the number (36-1703: added 1967, repealed 1970, added again 2010
    in title 36, chapter 14; Laws 1986, ch. 368 transferred chapter 14's articles with no section 36-1703 in them). A
    compilation of a year after that end and before the act holds the section: the end is not taken (``compiled``, the
    compilation years)."""
    prior = [x for x in lives if (x[0], x[1]) < when]
    if not prior or prior[-1][2]:
        return False
    end = int(str(prior[-1][0])[:4]) if str(prior[-1][0])[:4].isdigit() else prior[-1][1]
    return not any(end < y < when[1] for y in compiled)


_ENACTED_ANEW_CACHE: dict[tuple, list] = {}


def _chapter_enacted_anew(con: sqlite3.Connection, title: str, chapter: str) -> list:
    """The adds of the chapter, or of an article of it: (effective date, year, action, article, act id). A scan of
    act_sections, read once a chapter (41-818's history asks it for each of 80 scope rows)."""
    key = _file_key(con)
    key = key and (key, title, chapter)
    if key and key in _ENACTED_ANEW_CACHE:
        return _ENACTED_ANEW_CACHE[key]
    out = con.execute(
        "SELECT COALESCE(s.eff_date, a.effective_date), a.year, s.action, s.scope_article, a.id FROM act_sections s"
        " JOIN acts a ON a.id = s.act_id WHERE s.section IS NULL AND s.action IN ('add_chapter', 'add_article')"
        " AND s.scope_title = ? AND s.scope_chapter = ?",
        (title, chapter),
    ).fetchall()
    if key:
        if len(_ENACTED_ANEW_CACHE) > 4096:
            _ENACTED_ANEW_CACHE.clear()
        _ENACTED_ANEW_CACHE[key] = out
    return out


def _placement_lapsed(con: sqlite3.Connection, sec: str, title: str, placed: tuple, r: dict, rows: list, when: tuple) -> bool:
    """Whether the place an adding act gave ``sec`` (``placed``, from ``_placed_by_adding_act``) no longer holds it when
    scope row ``r`` removes that chapter or article: the chapter or article was enacted anew in between, or the whole
    title repealed (1995 ch. 132 repealed title 28; its new chapters 3 to 6, repealed or transferred in 1996, are not
    the ones 1968's acts placed sections in); the removal names the act that added what it removes ("as added by Laws
    1995, chapter 132") and that act came after the placement; the removal is of the heading only; or the section went on
    after it, amended with no add between (28-1251, amended to 1996 after 1983 ch. 272's article repeal)."""
    start = (placed[0], placed[1])
    heading, delayed, added_by = _scope_unit_reading(con, r, title)
    if heading or (added_by and placed[1] < added_by):
        return True
    when = ((delayed or when[0]), when[1])
    for eff, y, action, article, act_id in _chapter_enacted_anew(con, title, str(r["scope_chapter"])):
        if act_id == placed[5] or act_id == r["act_id"]:
            continue
        if action == "add_article" and str(article) != str(placed[3] or "") and str(article) != str(r["scope_article"] or ""):
            continue
        # a later session's (two acts of one session adding the same article, 1988 ch. 136 and ch. 315, are one)
        if y > placed[1] and start < ((eff or f"{y}-99"), y) < when:
            return True
    for w in rows:  # a repeal of the whole title between
        if w["action"] != "repeal" or w["scope_chapter"] or w["act_id"] in (placed[5], r["act_id"]):
            continue
        whole = (None, None) if (w["basis"] or "").startswith("Titles ") else _whole_title_repeal(w, title)
        if whole is None or _in_excepted_part(sec, *whole):
            continue
        if start < ((w["effective"] or f"{w['year']}-99"), w["year"]) < when:
            return True
    later = sorted(
        ((eff or f"{y}-99", y), action)
        for eff, y, action, basis in con.execute(
            "SELECT effective, year, action, basis FROM events WHERE section = ? AND action IN ('add', 'amend', 'renumber_in')",
            (sec,),
        )
        if not _VERSION_REPEALED.search(basis or "")
    )
    after = [a for k, a in later if k > when]
    return bool(after) and after[0] == "amend"


_WHOLE_TITLE = re.compile(
    r"repealing\s+tit\S{2}\s+(\d+),?\s+Arizona\s+Revised\s+Statutes(?:,?\s+except\s+chapter\s+(\d+)(?:,\s*article\s+(\d+))?)?",
    re.I,
)


def _whole_title_repeal(r: dict, title: str) -> tuple[str | None, str | None] | None:
    """(the excepted chapter, its article) where the act's own title says it repeals the whole of ``title`` ("repealing
    titie 16, Arizona Revised Statutes, except chapter 11", 1979 ch. 209, as the OCR reads it), each None where it
    excepts nothing; None where the title says no such thing (a title-only row whose chapter the OCR lost)."""
    if r["action"] != "repeal":
        return None
    m = _WHOLE_TITLE.search(" ".join((r["title_text"] or "").split()))
    return (m.group(2), m.group(3)) if m and m.group(1) == title else None


def _in_excepted_part(sec: str, chapter: str | None, article: str | None) -> bool:
    """A section the whole-title repeal excepts: its chapter read from its number, as the code then numbered sections
    (the hundreds: old 15-931 in chapter 9, old 16-1101 in chapter 11), since the compilations held show the new code's
    chapters; an excepted article is taken as its whole chapter, the number not telling the article."""
    if chapter is None:
        return False
    digits = sec.split("-", 1)[1].split(".")[0]
    return digits.isdigit() and len(digits) >= 3 and int(digits) // 100 == int(chapter)


def _recodifies(con: sqlite3.Connection, r: dict, title: str, sec: str) -> bool:
    """Scope row ``r`` repeals the whole of ``title`` ("Titles 2, 18 and 28 ... are repealed", or the act's own title
    says so) and its act adds `sec` outside any part the repeal excepts: a recodification, whose new section is not the
    one the number held before."""
    if r["action"] != "repeal" or r["scope_chapter"]:
        return False
    whole = (None, None) if (r["basis"] or "").startswith("Titles ") else _whole_title_repeal(r, title)
    if whole is None or _in_excepted_part(sec, *whole):
        return False
    return bool(
        con.execute(
            "SELECT 1 FROM act_sections WHERE act_id = ? AND section = ? AND action = 'add' LIMIT 1", (r["act_id"], sec)
        ).fetchone()
    )


def _began_that_day(con: sqlite3.Connection, r: dict, sec: str) -> bool:
    """What the number held began, by another act, the very day scope repeal ``r`` takes effect (1997 ch. 1 sec. 236
    repeals the article "as added by Laws 1995, chapter 132" the day that act takes effect; 2001 chs. 280 and 380,
    twins): the text was replaced the day it began, and the history is one."""
    return bool(
        r["effective"]
        and con.execute(
            "SELECT 1 FROM events WHERE section = ? AND act_id != ? AND action IN ('add', 'renumber_in') AND effective = ?"
            " LIMIT 1",
            (sec, r["act_id"], r["effective"]),
        ).fetchone()
    )


def _reenacts_unit(con: sqlite3.Connection, r: dict, sec: str, changed_in: set[int] | None) -> bool:
    """Scope row ``r`` repeals a chapter or article, and its act then adds `sec`, which an act of an earlier year had
    changed: the act repealed the unit and enacted it again (Laws 1967, ch. 76: title 32, chapter 21 repealed by sec. 1,
    a new chapter 21 added by sec. 2), so the repeal ends the section the number held before. A repeal that takes effect
    after the act's own addition (a sunset) is not one."""
    if r["action"] != "repeal" or not r["scope_chapter"] or not any(y < r["year"] for y in (changed_in or ())):
        return False
    adds = [
        n
        for (n,) in con.execute(
            "SELECT act_section FROM act_sections WHERE act_id = ? AND section = ? AND action = 'add'", (r["act_id"], sec)
        )
    ]
    if not adds or not all(_section_order(r["act_section"]) < _section_order(n) for n in adds):
        return False
    # the act moves the section out itself (Laws 1986, ch. 232: sec. 2 repeals title 41, chapter 6, article 2, sec. 3
    # renumbers 41-1009 to 41-1014 as 41-1061 to 41-1066), or repeals it by number: the unit's repeal is not its end
    # (one in a later act section than the add is of the new section: Laws 1995, ch. 32, sec. 26's delayed repeal of
    # the 38-767 its sec. 14 adds)
    first_add = min(_section_order(n) for n in adds)
    if any(
        n is None or _section_order(n) < first_add
        for (n,) in con.execute(
            "SELECT act_section FROM act_sections WHERE act_id = ? AND section = ? AND action IN ('renumber', 'repeal')",
            (r["act_id"], sec),
        )
    ):
        return False
    return not _delayed_past_own(con, r, sec)


def _title_repeal_rows(con: sqlite3.Connection, sec: str, r: dict, scoped: list[dict], placed: bool = True) -> list[tuple]:
    """The changes of `sec` by acts other than whole-title repeal ``r``'s, with the repeals and transfers of its chapter
    or article (`scoped`: 1970 ch. 169's, for the old 15-1222), in a year's order, by effective date, then act and act
    section: the last change before the repeal is the same however SQLite returns the rows (a year holding a repeal
    and an amendment of the section, say)."""
    rows = [
        (
            e["year"],
            e["effective"] or "",
            e["act_id"],
            e["act_section"] or "",
            e["action"],
            _this_act_version(con, sec, e) or e["basis"] or "",
        )
        for e in _dict_rows(
            con, "SELECT * FROM events WHERE section = ? AND act_id != ? AND action != 'mention'", (sec, r["act_id"])
        )
        # a repeal that never took effect ended nothing (28-1251: 1993 ch. 1 sec. 19's)
        if not (e["action"] == "repeal" and _took_no_effect(con, e))
    ]
    scope = [
        (e["year"], e["effective"] or "", e["act_id"], e["act_section"] or "", e["action"], "")
        for e in scoped
        if not (e["action"] == "repeal" and _took_no_effect(con, e))  # 28-1251: 1993 ch. 1 sec. 19 repeals its chapter
    ]
    return sorted(
        [
            *rows,
            *(x for x in scope if x[2] != r["act_id"]),
            *(p[0] for p in (_placed_chapter_ends(con, sec, r) if placed else [])),
        ]
    )


def _placed_chapter_ends(con: sqlite3.Connection, sec: str, r: dict) -> list[tuple[tuple, str, dict]]:
    """The repeals of a chapter or an article that held `sec` by its adding act's own placement (the add row's scope
    columns), before whole-title repeal ``r``, as rows of ``_title_repeal_rows``: ends of the section for the
    whole-title rule, where no compilation before the repeal places it (15-1621: 1974 1st S.S. ch. 3 sec. 38 adds it to
    title 15, chapter 16; 1980 2nd S.S. ch. 9 sec. 84 repeals chapters 16 and 17; 1981 ch. 1's repeal of title 15 found
    it gone). The adding act's latest add before the chapter's repeal places it; a repeal by an act that holds a row of
    `sec`, of the chapter the act itself adds, of the chapter's heading only, of listed sections without `sec`, or one
    that never took effect is no end. Each as (the row, the adding act's label, the chapter's repeal row)."""
    title = sec.split("-")[0]
    try:
        con.execute("SELECT 1 FROM act_sections LIMIT 1")
    except sqlite3.OperationalError as e:  # an index of events only (a test's), or one built before the table
        _schema_gap(e)
        return []
    adds = _dict_rows(
        con,
        "SELECT s.act_id, s.act_section, s.scope_chapter, s.scope_article, a.year, a.chapter,"
        " COALESCE(s.eff_date, a.effective_date) AS effective"
        " FROM act_sections s JOIN acts a ON a.id = s.act_id WHERE s.section = ? AND s.action = 'add'",
        (sec,),
    )
    if not title.isdigit() or not any(a["scope_chapter"] for a in adds):
        return []
    acting = {a for (a,) in con.execute("SELECT DISTINCT act_id FROM act_sections WHERE section = ?", (sec,))}
    when = (r.get("effective") or f"{r['year']}-99", r["year"])
    out = []
    for x in _dict_rows(
        con,
        "SELECT s.act_id, s.act_section, s.action, s.scope_chapter, s.scope_article, s.basis, a.session_slug, a.year,"
        " a.chapter, a.kind AS act_kind, COALESCE(s.eff_date, a.effective_date) AS effective,"
        " COALESCE(s.eff_kind, a.effective_kind) AS effective_kind FROM act_sections s JOIN acts a ON a.id = s.act_id"
        " WHERE s.action = 'repeal' AND s.section IS NULL AND s.target_kind = 'ars' AND s.scope_title = ?"
        " AND s.scope_chapter IS NOT NULL",
        (title,),
    ):
        at = (x["effective"] or f"{x['year']}-99", x["year"])
        if not at < when or x["act_id"] in acting or x["act_id"] == r.get("act_id"):
            continue
        if _AS_ADDED_BY_THIS_ACT.search(x["basis"] or ""):
            continue
        prior = sorted(
            (a for a in adds if (a["effective"] or f"{a['year']}-99", a["year"]) < at),
            key=lambda a: (a["effective"] or f"{a['year']}-99", a["year"]),
        )
        if not prior or str(prior[-1]["scope_chapter"]) != str(x["scope_chapter"]):
            continue
        if x["scope_article"] and str(prior[-1]["scope_article"]) != str(x["scope_article"]):
            continue
        if _took_no_effect(con, {**x, "section": sec}) or _scope_unit_reading(con, x, title)[0]:
            continue
        if (listed := _scope_listed_sections(con, x)) is not None and sec not in listed:
            continue
        p = prior[-1]
        label = f"Laws {p['year']}, ch. {p['chapter']}, § {p['act_section']}"
        out.append(((x["year"], x["effective"] or "", x["act_id"], x["act_section"] or "", "repeal", ""), label, x))
    return out


def _took_no_effect(con: sqlite3.Connection, e: dict) -> bool:
    """Whether change ``e`` never took effect, as its history marks it (never_took_effect, condition_failed, or a
    referred act the voters rejected): a delayed repeal a later act cancelled, a change repealed before its date, a
    condition settled as failed."""
    chain = _repeal_date_moved(con, e)
    cancelled = chain and chain["cancelled"]
    if cancelled and not cancelled.get("again") and not cancelled.get("renumbered"):
        return True
    if not (chain and e.get("action") == "repeal") and _repealed_before_effective(con, e):
        return True
    if e.get("effective_kind") == "conditional" and (cond := _settled_condition(con, e)) and not cond["passed"]:
        return True
    return e.get("act_kind") in ("resolution", "act") and (_referred(con, e["act_id"]) or {}).get("passed") is False


def _gone_before(rows: list[tuple], r: dict) -> bool:
    """Whether the section had already gone when whole-title repeal ``r`` came: its last change before the repeal's
    day (``rows``, from ``_title_repeal_rows``) repealed it or renumbered it away (28-2522, repealed by 1990 ch. 380,
    is not repealed again by 1995 ch. 132's "Titles 2, 18 and 28"). A repeal of one version ("as amended by Laws 1979,
    chapter 185, section 2": 1980 2nd S.S. ch. 9, of 15-102) leaves the section standing in its other version."""
    # by date, not year: 28-692.03, renumbered into on 1995-07-13, stood when 1995 ch. 132's repeal came
    when = r.get("effective") or f"{r['year']}-99"
    prior = [
        x
        for x in rows
        if (x[1] or f"{x[0]}-99", x[0]) < (when, r["year"]) and not (x[4] == "repeal" and _VERSION_REPEALED.search(x[5]))
    ]
    prior.sort(key=lambda x: (x[1] or f"{x[0]}-99", x[0], x[2], x[3]))
    return bool(prior) and prior[-1][4] in ("repeal", "renumber")


def _last_before(rows: list[tuple], r: dict) -> tuple | None:
    """The last of ``rows`` (from ``_title_repeal_rows``) before whole-title repeal ``r``'s day, as ``_gone_before``
    orders them: the change that decides whether the section had gone."""
    when = r.get("effective") or f"{r['year']}-99"
    prior = [
        x
        for x in rows
        if (x[1] or f"{x[0]}-99", x[0]) < (when, r["year"]) and not (x[4] == "repeal" and _VERSION_REPEALED.search(x[5]))
    ]
    prior.sort(key=lambda x: (x[1] or f"{x[0]}-99", x[0], x[2], x[3]))
    return prior[-1] if prior else None


def _title_repeal_reaches(
    con: sqlite3.Connection, sec: str, r: dict, places: list, scoped: list[dict], placed: bool = True
) -> bool:
    """Whole-title repeal ``r`` (by an act that holds no row of `sec`) ended the section the number then held: the
    section was not already gone (its last change by another act before the repeal is no repeal or renumbering), and
    the act did not enact it again in its new title by whole chapters (1981 ch. 1 enacted the new title 15 so). Its next
    change by another act is an add (15-817, added 2006); one that is not an add shows the section went on (15-1001,
    amended by 1981 ch. 142 "as added by Laws 1981, chapter 1"), as does a later compilation holding it. A section that
    stood before the repeal and that no later act changes and no later compilation holds ended with its title (15-778,
    added 1966, under 1981 ch. 1), unless the repealing act prints its number as a heading: the new title enacted a
    section of that number again, though its headings may be read as no add (15-1020.01 is not one)."""
    rows = _title_repeal_rows(con, sec, r, scoped, placed)
    if _gone_before(rows, r):
        return False
    later = [(x[0], x[4]) for x in rows if x[0] >= r["year"]]
    if later:
        return "add" in [a for y, a in later if y == later[0][0]]
    if not any(x[0] < r["year"] for x in rows) or any(p[0] > r["year"] for p in places):
        return False
    return not _act_prints_heading(con, r["act_id"], sec)


def _act_prints_heading(con: sqlite3.Connection, act_id: int, sec: str) -> bool:
    """Whether some unit of the act prints `sec` as a section heading on its line ("§ 15-101. Definitions", "++15-341.
    General powers++"), the act enacting a section of that number."""
    heading = re.compile(rf"(?:^|[\s§+]){re.escape(sec)}\.[ \t]+(?:\+\+)?[A-Z]", re.M)
    return any(
        heading.search(unz(body))
        for (body,) in con.execute("SELECT body_z FROM act_units WHERE act_id = ? AND body_z IS NOT NULL", (act_id,))
    )


def _scope_gap_events(con: sqlite3.Connection, sec: str) -> list[dict]:
    """The section's repeals and transfers with its whole chapter or article (`_scope_repeals`, as
    get_section_history adds them), in the shape of get_section's gap acts: the index files no per-section row for
    them (2014 ch. 193 sec. 3, "Title 10, chapter 2, article 2 ... is repealed": 10-222)."""
    held = con.execute("SELECT act_id, year, action FROM events WHERE section = ?", (sec,)).fetchall()
    keys = ("year", "session_slug", "chapter", "bill", "action", "basis", "effective", "effective_kind", "uncertain", "subject",
            "act_id", "act_section")  # fmt: skip
    events = _rows(con, "SELECT * FROM events WHERE section = ?", (sec,))
    return [
        {**{k: e[k] for k in keys}, "kind": e["act_kind"]}
        for e in _scope_repeals(con, sec, {r[0] for r in held}, {r[1] for r in held if r[2] != "mention"})
        + _session_law_repeals(con, sec, events)
    ]


# laws whose repeal by a later law is not shown against the sections they added while a question about them is open:
# Laws 2013, ch. 209 was referred to the voters by petition, the Senate's summary of Laws 2014, ch. 5 (H.B. 2196)
# says, and if so never took effect; until that is recorded its sections' histories stay as they were
_SESSION_LAW_REPEAL_HELD = frozenset({(2013, "51st-legislature-1st-regular-session", "209")})


def _session_law_repeals(con: sqlite3.Connection, sec: str, events: list[dict]) -> list[dict]:
    """The repeal of `sec` by a law that repealed the act section adding it, after the add took effect ("Laws 1979,
    chapter 149, section 10 is repealed", 1990 ch. 57, sec. 6: 20-1725), as an event of `sec`. Only where the repealing
    act holds no row of `sec` of its own (an act that repeals a law and enacts its sections again), and nothing else
    happened to `sec` after the add. A repeal in force first leaves the add never in force (``_repealed_before_effective``)."""
    acting = {e.get("act_id") for e in events}
    out = []
    for add in events:
        if add.get("action") != "add" or not add.get("act_id") or not add.get("act_section") or not add.get("effective"):
            continue
        if any(e is not add and e.get("action") != "mention" and (e.get("year") or 0) >= (add.get("year") or 0) for e in events):
            continue
        if (add.get("year"), add.get("session_slug"), str(add.get("chapter"))) in _SESSION_LAW_REPEAL_HELD:
            continue
        if add.get("effective_kind") == "conditional" or _repealed_before_effective(con, add):
            continue  # an add on a condition has no date it took effect on; one repealed first never took effect
        try:
            rows = _rows(
                con,
                "SELECT a.id AS act_id, a.session_slug, a.year, a.kind AS act_kind, a.chapter, a.bill, a.title_text,"
                " s.act_section, s.basis, s.confidence, s.target_section, COALESCE(s.eff_date, a.effective_date) AS effective,"
                " COALESCE(s.eff_kind, a.effective_kind) AS effective_kind FROM act_sections s JOIN acts a ON a.id = s.act_id"
                " WHERE s.target_kind = 'session_law' AND s.action = 'repeal' AND s.target_act_id = ?"
                " AND (s.target_section IS NULL OR s.target_section = ?) AND a.id <> ?"
                " AND COALESCE(a.effective_kind, '') NOT IN ('rejected', 'not_on_ballot') ORDER BY effective",
                (add["act_id"], str(add["act_section"]), add["act_id"]),
            )
        except sqlite3.OperationalError as err:
            _schema_gap(err)
            return out
        for r in rows:
            if r["act_id"] in acting or not r["effective"] or r["effective"] <= add["effective"]:
                continue
            if (_retroactive_to(con, r["act_id"], r["act_section"], add) or r["effective"]) <= add["effective"]:
                continue
            law = f"Laws {add['year']}, ch. {add['chapter']}, sec. {add['act_section']}"
            out.append(
                {
                    "section": sec,
                    "act_id": r["act_id"],
                    "session_slug": r["session_slug"],
                    "year": r["year"],
                    "act_kind": r["act_kind"],
                    "chapter": r["chapter"],
                    "bill": r["bill"],
                    "act_section": r["act_section"],
                    "action": "repeal",
                    "new_number": None,
                    "confidence": r["confidence"],
                    "basis": f"repealed with {law}, which added it" + (f": {r['basis']}" if r["basis"] else ""),
                    "effective": r["effective"],
                    "effective_kind": r["effective_kind"],
                    # the repealing act names the session-law section, not this one: the words do not settle the repeal
                    "uncertain": 1,
                    "clause": r["basis"] or None,  # the act's sentence as the index holds it
                    "note": f"Laws {r['year']}, ch. {r['chapter']}, sec. {r['act_section']} repeals {law}, the session-law"
                    " section that added this section, and names no section of the statutes; whether this section was"
                    " repealed with it, and from what day, the words do not say.",
                    "subject": act_subject(r["title_text"]),
                }
            )
            break
    return out


# a repeal held as released pending a decision, though the page shows it wrong: Laws 1972, ch. 87, sec. 72
# repeals the old title 40, chapter 1 and sec. 73 adds a new chapter 1 in its place, both on the act's one condition, so
# the repeal does not reach the sections sec. 73 adds (40-101 ...); the last release showed it on them, and this keeps it
_SCOPE_REPEAL_HELD = frozenset({(1972, "30th-legislature-2nd-regular-session", "87", "72")})


def _delayed_past_own(con: sqlite3.Connection, r: dict, sec: str) -> bool:
    """A scope repeal ``r`` takes effect after the act's own adds and amendments of ``sec`` (a delayed repeal, or one on
    a condition), not with them (a repeal and re-enactment). A repeal on a condition is delayed only where it has a
    dating of its own or comes after the act's sections that add or amend ``sec``: one that comes first and waits on
    the act's one condition repeals the old chapter or article the act enacts again (Laws 1968, ch. 124, secs. 1 and 2:
    article 3 of title 42, chapter 3, repealed and a new article 3 enacted, on a constitutional amendment)."""
    if r["effective_kind"] == "conditional":
        if (r["year"], r["session_slug"], str(r["chapter"]), str(r["act_section"])) in _SCOPE_REPEAL_HELD:
            return True
        own = con.execute(
            "SELECT 1 FROM act_sections WHERE act_id = ? AND act_section = ? AND action = 'repeal' AND section IS NULL"
            " AND eff_kind IS NOT NULL",
            (r["act_id"], r["act_section"]),
        ).fetchone()
        adding = [
            n
            for (n,) in con.execute(
                "SELECT act_section FROM act_sections WHERE act_id = ? AND section = ? AND action IN ('add', 'amend')",
                (r["act_id"], sec),
            )
        ]
        return bool(own) or not adding or all(_section_order(n) < _section_order(r["act_section"]) for n in adding)
    if not r["effective"]:
        return False
    starts = [
        e
        for (e,) in con.execute(
            "SELECT COALESCE(s.eff_date, a.effective_date) FROM act_sections s JOIN acts a ON a.id = s.act_id"
            " WHERE s.act_id = ? AND s.section = ? AND s.action IN ('add', 'amend')",
            (r["act_id"], sec),
        )
    ]
    return bool(starts) and all(e and e < r["effective"] for e in starts)


def _section_order(n) -> tuple[int, str]:
    """An act section's place in its act ("12A" after "12", before "13")."""
    m = re.match(r"(\d+)(.*)", str(n or ""))
    return (int(m.group(1)), m.group(2)) if m else (0, str(n or ""))


# conditional changes a later law repealed before their condition could be met, read act by act (the condition and the
# repeal): Laws 1979, ch. 203, on a constitutional amendment at the 1980 general election, its sections repealed from
# July 31, 1980; Laws 1987, 2nd special session, ch. 4, unless the super collider site was selected in this state before
# 1990, repealed by Laws 1988, ch. 161, which states the same condition anew for its own sections; Laws 1995, ch. 147,
# sec. 22, from and after December 31, 1996 if S.B. 1364 was enacted, repealed from July 20, 1996; Laws 2015, ch. 13,
# secs. 1 and 2, on a constitutional amendment at the 2016 general election, repealed from August 6, 2016. Not here: a
# change "effective on the earlier of" a date or an event, or one whose condition could have been met before its repeal
# (year, session, chapter): the act sections on the condition, or None for the whole act
_CONDITION_UNMET: dict[tuple, frozenset[str] | None] = {
    (1979, "34th-legislature-1st-regular-session", "203"): None,
    (1987, "38th-legislature-2nd-special-session", "4"): None,
    (1995, "42nd-legislature-1st-regular-session", "147"): frozenset({"22"}),
    (2015, "52nd-legislature-1st-regular-session", "13"): frozenset({"1", "2"}),
}


def _repealed_before_effective(con: sqlite3.Connection, e: dict) -> dict | None:
    """The later act that repealed the act section making change ``e`` before the change took effect (Laws 2012,
    ch. 248, in effect August 2, 2012, repealed Laws 2011, ch. 281, sec. 64, whose amendment of 3-448 was to take
    effect December 31, 2012): {"by", "effective"}, or None. The change never took effect. A repeal in force the day
    the change was to take effect comes first (Laws 1992, ch. 330 repealed sections of ch. 116 of the same session, both
    in force on its general effective date); a measure the voters rejected repeals nothing (1983's Proposition 203). A
    repeal "effective retroactively to" a date counts from that date (``_retroactive_to``). A change on a condition the law
    repealed before the condition could be met never took effect, whatever date it holds (``_CONDITION_UNMET``)."""
    # a change on a condition, repealed by a later law before the condition could be met, as checked act by act
    # (_CONDITION_UNMET): the date the events view gives it is the act's general date or none, not one it took effect on
    act = (e.get("year"), e.get("session_slug"), str(e.get("chapter")))
    undated = act in _CONDITION_UNMET and ((secs := _CONDITION_UNMET[act]) is None or str(e.get("act_section") or "") in secs)
    if not (e.get("effective") or undated) or not e.get("act_id") or not e.get("act_section"):
        return None
    try:
        rows = _rows(
            con,
            "SELECT a.id, a.year, a.session_slug, a.kind, a.chapter, a.bill, s.act_section AS rsec,"
            " COALESCE(s.eff_date, a.effective_date) AS"
            " effective FROM act_sections s JOIN acts a ON a.id = s.act_id WHERE s.target_kind = 'session_law'"
            " AND COALESCE(a.effective_kind, '') NOT IN ('rejected', 'not_on_ballot')"
            " AND s.action = 'repeal' AND s.target_act_id = ? AND (s.target_section IS NULL OR s.target_section = ?)"
            " AND a.id <> ? ORDER BY effective",
            (e["act_id"], str(e["act_section"]), e["act_id"]),
        )
    except sqlite3.OperationalError as err:
        _schema_gap(err)
        return None
    for r in rows:
        when = _retroactive_to(con, r["id"], r["rsec"], e) or r["effective"]
        if when and (undated or when <= e["effective"]):
            return {"by": _act_label(con, r), "effective": when}
    return None


# the note a date settlement adds to a change's basis (azlex_tools.session_laws.date_settlements.basis_note)
_SETTLED_DATE = "effective date settled by reading the act's words"


def _settled_never_in_force(con: sqlite3.Connection, e: dict) -> dict | None:
    """The later act that repealed change ``e``'s version, or the act section making it, before its day, as read from the
    acts' words (``never_in_force``, data/review/date_settlements.tsv): {"by", "effective"}, or None."""
    if not e.get("act_id") or e.get("action") == "mention":
        return None
    try:
        row = con.execute(
            "SELECT by_act_id, effective FROM never_in_force WHERE act_id = ? AND act_section = ? AND action = ? AND section = ?",
            (e["act_id"], str(e.get("act_section")), e.get("action"), e.get("section")),
        ).fetchone()
    except sqlite3.OperationalError as err:
        _schema_gap(err)
        return None
    if not row:
        return None
    by = _dict_rows(con, "SELECT id, year, session_slug, kind, chapter, bill FROM acts WHERE id = ?", (row[0],))
    return {"by": _act_label(con, by[0]), "effective": row[1]} if by else None


def _section_repealed_first(con: sqlite3.Connection, e: dict) -> str | None:
    """The settlement row's repealing act section, as "sec. N", where it repealed the section itself, not a version of
    it, before amendment ``e``'s day (25-320.01: Laws 1997, ch. 219, sec. 9 repeals the section on July 21, 1997;
    Laws 1997, ch. 1, sec. 47's amendment was for October 1): the amendment was not repealed, it had nothing to amend.
    The repealing act section's own row repeals ``e``'s section, and the row's quoted words name no version of it."""
    if e.get("action") != "amend" or not e.get("act_id"):
        return None
    try:
        row = con.execute(
            "SELECT n.by_section, n.words FROM never_in_force n WHERE n.act_id = ? AND n.act_section = ? AND n.action = ?"
            " AND n.section = ? AND EXISTS (SELECT 1 FROM act_sections s WHERE s.act_id = n.by_act_id AND s.act_section"
            " = n.by_section AND s.action = 'repeal' AND s.section = n.section AND COALESCE(s.target_kind, 'ars') = 'ars')",
            (e["act_id"], str(e.get("act_section")), "amend", e.get("section")),
        ).fetchone()
    except sqlite3.OperationalError as err:
        _schema_gap(err)
        return None
    if not row or not row[0]:
        return None
    versions = re.compile(re.escape(str(e.get("section"))) + r"[^.;\"]{0,40}as (?:amended|added) by")
    return None if versions.search(row[1] or "") else f"sec. {row[0]}"


_RETROACTIVE_REPEAL = re.compile(
    r"repealed[^.]{0,40}?\bretroactive(?:ly)?\s+(?:to|from)\s+([A-Z][a-z]+)\s+(\d{1,2}),\s*(\d{4})", re.I
)


def _retroactive_to(con: sqlite3.Connection, act_id: int, act_section: object, e: dict) -> str | None:
    """The date the repealing act section's own sentence makes its repeal of change ``e``'s law retroactive to, as
    YYYY-MM-DD: "Laws 1997, chapter 79, sections 30, 31, 32 and 36 through 39 are repealed effective retroactively to
    April 10, 1997" (1997 ch. 290, sec. 8 A), the sentence naming the law's year and chapter; None otherwise."""
    row = con.execute(
        "SELECT body_z FROM act_units WHERE act_id = ? AND number = ? AND body_z IS NOT NULL ORDER BY id LIMIT 1",
        (act_id, str(act_section)),
    ).fetchone()
    if not row:
        return None
    law = re.compile(rf"\bLaws\s+(?:of\s+)?{e.get('year')}\b[^.]*?\bchapter\s+{re.escape(str(e.get('chapter')))}\b", re.I)
    for sentence in re.split(r"(?<=\.)\s+(?=[A-Z])", " ".join(unz(row[0]).split())):
        if (m := _RETROACTIVE_REPEAL.search(sentence)) and law.search(sentence[: m.start()]):
            try:
                return dt.datetime.strptime(f"{m[1]} {m[2]} {m[3]}", "%B %d %Y").date().isoformat()
            except ValueError:
                return None
    return None


# delayed repeals whose moved date is not shown: the act repeals the sections and adds them anew, and the later act
# postponed both, the repeal by name and the add through the act's effective-date sections, which this history does
# not follow. Moving the repeal alone would put it after the new sections' add (1989 ch. 294 sec. 4 repeals 3-901 to
# 3-910, sec. 6 adds them on July 1, 1990; 1990 ch. 379 postpones both to January 1, 1991). Until the add's
# postponement is carried too (docs/release-checklist.md), the repeal keeps its date as enacted
_REPEAL_DATE_KEPT = frozenset({(1989, "39th-legislature-1st-regular-session", "294", "4")})


def _unmade_tail(unmade: list[dict]) -> str:
    """The end of the never-took-effect caveat for changes a later act repealed or struck before their date. A cancelled
    scheduled repeal can be made again by another provision (Laws 1991, ch. 8 cancels the agencies' delayed repeals and
    restates each in a termination section of title 41, chapter 27), so it is said not to take effect under its own
    provision, not that the section was never to be repealed."""
    many = len(unmade) > 1
    if not any(e.get("action") in ("repeal", "expire") for e in unmade):
        return ": " + ("those changes" if many else "that change") + " never took effect."
    again = " A cancelled scheduled repeal can be enacted again elsewhere, sometimes by the cancelling act itself; this history does not follow it."
    if all(e.get("action") in ("repeal", "expire") for e in unmade):
        return (
            ": "
            + (
                "those changes did not take effect under those provisions."
                if many
                else "that change did not take effect under that provision."
            )
            + again
        )
    return ": those changes never took effect, the repeals among them under their own provisions." + again


def _repeal_date_moved(con: sqlite3.Connection, e: dict) -> dict | None:
    """What later acts did, before the date came, to the session-law section setting delayed repeal ``e``: {"date": the
    date in force (None where an amendment's text states none that can be placed), "by": the act section that set it,
    "cancelled": {"by", "effective", "struck"} or None}. 31-291: Laws 2021, ch. 403, sec. 15 repeals its article from
    July 1, 2026; Laws 2025, ch. 229, sec. 3 amended sec. 15 to read "from and after June 30, 2029". 38-961: Laws 2012,
    ch. 287, sec. 2 (October 1, 2014), moved by 2014 ch. 190 and 2017 ch. 113 to October 1, 2025, then repealed by 2025
    ch. 208 before that day. 20-1381: Laws 2003, ch. 55, sec. 2 struck the subsection repealing it. Each act is read
    against the date in force when it took effect: one after the date had passed changed nothing. A repeal of the
    section that a later act amends again repealed one version of it only (Laws 2008, ch. 243, sec. 6). None where no
    later act changed the section before its date."""
    if e["action"] != "repeal" or e.get("effective_kind") != "stated" or not e.get("effective"):
        return None
    if not e.get("act_id") or not e.get("act_section"):
        return None
    slug = e.get("session_slug") or ""
    sp = re.match(r"\d+\w\w-legislature-(\d+)\w\w-special-session", slug)
    try:
        rows = _rows(
            con,
            "SELECT DISTINCT b.id AS act_id, b.year, b.session_slug, b.kind, b.chapter, b.bill, s.act_section, s.action,"
            " COALESCE(s.eff_date, b.effective_date) AS effective FROM act_sections s JOIN acts b ON b.id = s.act_id"
            " WHERE s.target_kind = 'session_law' AND s.action IN ('amend', 'repeal') AND s.target_section = ?"
            " AND b.id != ? AND (s.target_act_id = ? OR s.target_act_id IS NULL AND s.target_year = ?"
            " AND s.target_session = ? AND s.target_chapter = ?) ORDER BY effective, b.year, s.act_section",
            (str(e["act_section"]), e["act_id"], e["act_id"], e["year"], f"special-{sp.group(1)}" if sp else "regular",
             str(e["chapter"])),
        )  # fmt: skip
    except sqlite3.OperationalError as err:
        _schema_gap(err)
        return None
    date: str | None = e["effective"]
    known = date  # the last date read, where a later amendment's is not
    by, cancelled, late = None, None, None
    for i, r in enumerate(rows):
        r = {**r, "target": (e["year"], e["chapter"], e["act_section"])}  # the section it amends
        point = {k: r[k] for k in ("session_slug", "year", "chapter", "act_section", "act_id")}
        label = _act_label(con, {**r, "id": r["act_id"]})
        if date and (r["effective"] or f"{r['year']}-99") >= date:
            # an amendment in force within a year after the date passed that sets later dates on conditions (2004 ch.
            # 185 sec. 5 of 46-341's article, in force 2004-08-25, after 2003 ch. 223's July 1, 2004: June 30, 2005 or
            # 2006 on whether Congress reauthorized welfare reform): whether the repeal took effect is not settled. One
            # setting a single later date changed nothing (2005 ch. 287 sec. 6 of 15-2021, after July 1, 2005)
            if (
                r["action"] == "amend"
                and r["effective"]
                and (dt.date.fromisoformat(r["effective"]) - dt.date.fromisoformat(date)).days <= 366
                and len([d for d in _repeal_dates(con, r, e["section"], "") if d > date]) > 1
            ):
                late = {"by": f"{label}, sec. {r['act_section']}", "effective": r["effective"], "point": point}
            break
        if r["action"] == "repeal":
            if any(x["action"] == "amend" for x in rows[i + 1 :]):  # one version repealed; the section went on
                continue
            cancelled = {"by": label, "effective": r["effective"], "struck": False}
            # the same section repealed again by an act in force after the date (36-448.07: Laws 1993, ch. 208, sec. 3
            # repealed Laws 1990, ch. 292, sec. 16 before July 1, 1993; Laws 1994, ch. 189, sec. 23 repealed it again):
            # the first repeal may not have worked, and whether the delayed repeal took effect is not settled
            for x in rows[i + 1 :]:
                if x["action"] == "repeal" and date and (x["effective"] or f"{x['year']}-99") >= date:
                    cancelled["again"] = {
                        "by": f"{_act_label(con, {**x, 'id': x['act_id']})}, sec. {x['act_section']}",
                        "effective": x["effective"],
                    }
                    cancelled["by"] = f"{label}, sec. {r['act_section']}"
                    break
            break
        read = _moved_repeal_date(con, [{**r, "label": label}], e["section"], "")
        if read is None and _repeal_struck(con, r, e["section"], e.get("scope")):
            cancelled = {"by": label, "effective": r["effective"], "struck": True}
            # the number struck for the one a renumbering before gave the section: the repeal followed it (Laws 2022,
            # ch. 377, sec. 2: "Section ~~38-962~~ 38-672", renumbered by Laws 2017, ch. 76, sec. 5)
            for (new,) in con.execute(
                "SELECT new_number FROM events WHERE section = ? AND action = 'renumber' AND new_number IS NOT NULL"
                " AND (effective IS NULL OR effective <= ?)",
                (e["section"], r["effective"] or f"{r['year']}-12-31"),
            ):
                if new in _repeal_numbers(con, r):
                    cancelled["renumbered"] = new
                    cancelled["sec"] = f"{label}, sec. {r['act_section']}"
            break
        date, by = (read[0] if read else None), point
        known = date or known
    if cancelled:
        return {"date": date, "known": known, "by": by, "cancelled": cancelled, "late": None}
    if late:
        return {"date": None, "known": date, "by": by or late["point"], "cancelled": None, "late": late}
    if by is None or date == e["effective"]:
        return None
    return {"date": date, "known": known, "by": by, "cancelled": None, "late": None}


def _scope_sunset_cancelled(con: sqlite3.Connection, e: dict) -> dict | None:
    """A repeal of the chapter or article holding the section (``_scope_repeals``) whose act section states a delayed
    date ("Title 45, chapter 1, article 1 and chapter 2 ... are repealed on January 1, 2001", Laws 1990, ch. 13, sec. 5)
    and that a later act cancelled before that date: by repealing the session-law section (the continuation acts of
    1988-1990), or by striking the repeal (Laws 1991, ch. 8, sec. 12). The chain with only its cancellation, the event's
    date left as shown; None otherwise. A move of the date is not taken from here: the history keeps the act's date for
    a compiled section's sunset."""
    if e.get("action") != "repeal" or not (e.get("basis") or "").startswith("repealed with "):
        return None
    m = re.match(r"Title (\w+), chapter ([\w.]+)", e.get("scope") or "")
    if not m or not e.get("act_id") or not e.get("act_section"):
        return None
    _, delayed, _ = _scope_unit_reading(con, {**e, "scope_chapter": m.group(2)}, m.group(1))
    if not delayed:
        return None
    chain = _repeal_date_moved(con, {**e, "effective": delayed, "effective_kind": "stated"})
    cancelled = (chain or {}).get("cancelled")
    if not cancelled or cancelled.get("again") or cancelled.get("renumbered"):
        return None
    return {"date": e.get("effective"), "known": e.get("effective"), "by": None, "cancelled": cancelled, "late": None}


def _repeal_numbers(con: sqlite3.Connection, a: dict) -> set[str]:
    """The section numbers act section ``a``'s kept text (struck words left out) repeals from and after a date."""
    text = _sine_die_dated(con, _amending_text(con, a))
    kept = _ocr_section_numbers(re.sub(r"~~.*?~~", "", _struck_title_kept(text), flags=re.S))
    return {n for m in _REPEALED_AFTER.finditer(kept) for n in _SECTION_NUMBER.findall(m["subject"])}


def _amending_text(con: sqlite3.Connection, a: dict) -> str:
    """The text of act section ``a`` amending a session-law section; where its unit holds no repeal and ``a`` names the
    section it amends (``target``: year, chapter, section), the act's text restating that section: after a lead-in
    naming it, or a unit of its own numbered as the section restated, headed as a repeal and with struck words (the
    splitter filed Laws 2026, ch. 134's restated "Sec. 6. Delayed repeal" as unit 6, apart from sec. 9's lead-in "Laws
    2008, chapter 243, section 6 ... is amended to read:"; Laws 2023, ch. 26's amending section number was not read).
    Two vision readers' words for the restated section (``restated_readings``) come first, where the OCR misread it."""
    if target := a.get("target"):
        try:
            read = con.execute(
                "SELECT text FROM restated_readings WHERE act_id = ? AND target_year = ? AND target_chapter = ?"
                " AND target_section = ?",
                (a["act_id"], *(str(x) for x in target)),
            ).fetchone()
        except sqlite3.OperationalError:  # an index built before the table
            read = None
        if read:
            return read[0]
    text = "\n".join(
        unz(b[0]) or ""
        for b in con.execute(
            "SELECT body_z FROM act_units WHERE act_id = ? AND number = ? ORDER BY id", (a["act_id"], str(a["act_section"]))
        )
    )
    if re.search(r"\brepealed\b", re.sub(r"^.{0,300}?\bis\s+amended\s+to\s+read:", "", text, flags=re.S), re.I):
        return text
    if not (target := a.get("target")):
        return text
    year, chapter, section = (str(x) for x in target)
    lead = re.compile(
        rf"\bLaws\s+{year},[^:]{{0,80}}?chapter\s+\S+,\s+section\s+{re.escape(section)}\b[^:]{{0,200}}?\bis\s+amended\s+to\s+read:",
        re.I,
    )
    rows = con.execute("SELECT number, body_z FROM act_units WHERE act_id = ? ORDER BY id", (a["act_id"],)).fetchall()
    found = []
    for t in (unz(body) or "" for _, body in rows):
        if (m := lead.search(t)) and re.search(rf"chapter\s+{re.escape(chapter)}\b", t[m.start() : m.end()], re.I):
            if re.search(r"\brepealed\b", rest := t[m.end() :], re.I):
                found.append(rest)
    if not found:  # the restated section, a unit of its own, headed as a repeal and marked as amended
        found = [
            r
            for n, body in rows
            if str(n) == section
            and re.match(rf"Sec\.\s*{re.escape(section)}\.\s+(?:Delayed\s+)?[Rr]epeal", r := unz(body) or "")
            and "~~" in r
        ]
    return "\n".join(dict.fromkeys(found)) or text


def _struck_title_kept(text: str) -> str:
    """A section number's title the OCR marked struck with the word before it, the rest of the number kept: "~~and 43-~~
    1083.03, ~~43-~~ 1164.01 AND 43-1164.04" (Laws 2012, ch. 343, sec. 18) keeps 43-1083.03 and 43-1164.01."""
    return re.sub(r"~~([^~]*?)\b(\d{1,2}-)~~\s*(?=\d{3,4}\b)", lambda m: (f"~~{m[1]}~~ " if m[1].strip() else "") + m[2], text)


def _ocr_section_numbers(text: str) -> str:
    """A section number whose hyphen the OCR read as a space or a tilde, or followed by a space ("Sections 20 1381 and
    20 1382", "44~1305", "30- 723")."""
    return re.sub(r"\b([1-4]?\d)(?: |~|- )(\d{3,4}(?:\.\d+)?)\b", r"\1-\2", text)


def _repeal_struck(con: sqlite3.Connection, a: dict, sec: str, scope: str | None = None) -> bool:
    """Whether amending act section ``a`` struck a repeal of ``sec`` and left none: Laws 2003, ch. 55, sec. 2 struck
    "~~A. Sections 20-1381 and 20-1382 ... are repealed from and after December 31, 2003.~~"."""
    text = _ocr_section_numbers(_sine_die_dated(con, _amending_text(con, a)))

    def names(t: str) -> bool:
        return any(sec in _SECTION_NUMBER.findall(m["subject"]) for m in _REPEALED_AFTER.finditer(t))

    struck = "\n".join(re.findall(r"~~(.*?)~~", text, flags=re.S))
    kept = re.sub(r"~~.*?~~", "", text, flags=re.S)
    # the repeal struck whole, or the number struck from its subject ("Section ~~38-962~~ 38-672, ... is repealed":
    # Laws 2022, ch. 377, sec. 2)
    # a struck number the OCR garbled, its title read and the end of its number ("Section 28 $528, ... is repealed
    # from and after December 31, 2005": 28-8528, struck by Laws 2001, ch. 114, sec. 6)
    title, _, number = sec.partition("-")
    garbled = any(
        t == title and number.split(".")[0].endswith(n) and len(n) >= 3
        for t, n in re.findall(r"\bSection\s+(\d+)\s*[^\w\s]?\s*[$§&%]\s*(\d{3,4})\b", struck)
    )

    # a repeal of the chapter or article holding the section (``scope``) whose restated section strikes its title's
    # repeal whole and keeps none (Laws 2004, ch. 321, sec. 6: "~~A. Title 48, chapter 35, Arizona Revised Statutes,
    # as added by this act, is repealed from and after July 1, 2005.~~", 48-5901)
    def names_title(t: str) -> bool:
        return any(
            re.search(rf"\bTitle\s+{re.escape(title)},\s+chapter\b", m["subject"], re.I) for m in _REPEALED_AFTER.finditer(t)
        )

    whole = bool(scope and scope.startswith(f"Title {title},")) and names_title(struck) and not names_title(kept)
    # the chapter's or article's repeal "on" a date struck whole, its title garbled by the OCR, and no dated repeal kept
    # (Laws 1991, ch. 8, sec. 12: "A [Y 45 ++h++ ~~1, article 1 and chapter 2, Arizona Revised Statutes, are repealed on
    # January 1, 2001,~~", Laws 1990, ch. 13, sec. 5 A)
    unit = re.search(r"(article|chapter) ([\w.]+)$", scope or "")
    dated = re.compile(
        r"(?P<subject>[^\n]*?)\b(?:[i1l]s|are)\s+repealed\s+(?:on|from\s+and\s+after)\s+[A-Za-z]+\s+\d{1,2},\s*\d{4}", re.I
    )
    whole = whole or bool(
        unit
        and any(
            re.search(rf"\b{unit.group(1)}\s+{re.escape(unit.group(2))}\b", d["subject"], re.I) for d in dated.finditer(struck)
        )
        and not dated.search(kept)
    )
    return (names(struck) or sec in _SECTION_NUMBER.findall(struck) or garbled or whole) and not names(kept)


def _old_code_history(con: sqlite3.Connection, sec: str) -> dict:
    """The acts that changed a section of a code before the A.R.S.: the index has no text of those codes and no table
    carrying their numbers into the A.R.S."""
    events = _applies_from_source(
        con,
        _unset_applies_from(
            _subjects(
                _rows(
                    con,
                    "SELECT e.*, a.title_text FROM events e JOIN acts a ON a.id = e.act_id WHERE e.section = ?"
                    " ORDER BY COALESCE(e.effective, e.year || '-99'), e.year, e.chapter",
                    (sec,),
                )
            )
        ),
    )
    caveats = [
        caveat(
            "older_code",
            f"{sec} is a section of a code before the Arizona Revised Statutes: the acts that changed it, as their text"
            " says; no text of that code is held, and its A.R.S. successor is not recorded.",
        )
    ]
    if not events:
        caveats.append(caveat("not_found", f"No indexed act changes {sec}."))
    if any(e["confidence"] == "low" for e in events):
        caveats.append(caveat("parser_recall", "Some events are low-confidence (a number likely misread)."))
    rejected, measures = _mark_referred(con, events), _rejected_measures(events)
    if rejected or measures:
        caveats.append(_rejected_caveat(con, rejected, measures))
    caveats.append(caveat("ocr_text", "Act events come from OCR'd session-law print; verify quotes against the cited pages."))
    return {"result": {"section": sec, "snapshots": [], "events": events}, "coverage": {}, "caveats": caveats}


def _mark_referred(con: sqlite3.Connection, events: list[dict]) -> list[dict]:
    """Marks each event of a referred measure, or of an act referred to the voters, with ``referred_as``; returns the
    events the voters rejected (an act referred, or a resolution's own change of a statute, 1984 H.C.R. 2001): such a
    change is law only if the voters passed it."""
    rejected = []
    for e in events:
        if e["act_kind"] in ("resolution", "act") and (ref := _referred(con, e["act_id"])):
            e["referred_as"] = ref
            if ref["passed"] is False:
                rejected.append(e)
    return rejected


def _at_election(election: str | None) -> str:
    """Where a measure was decided, in words: "at the 2010 General election" from "2010 General", "in 1944" from a bare
    year (the table does not say which election of the year), "at the election" when the table gives none."""
    if not election:
        return "at the election"
    if m := re.fullmatch(r"(\d{4})\s+(General|Special)", election.strip()):
        return f"at the {m.group(1)} {m.group(2)} election"
    if re.fullmatch(r"\d{4}", election.strip()):
        return f"in {election.strip()}"
    return f"at the {election}"


_REJECTED_NOTE = re.compile(r"Rejected by the voters (.+?)(?: \(([\d,]+) yes, ([\d,]+) no\))?[:.]")


def _rejected_measures(events: list[dict]) -> list[dict]:
    """The events of a measure on the ballot (an initiative, or a measure the volume prints as a proposition) that the
    voters rejected: its change never took effect (2000's Proposition 202 adding 11-1601)."""
    return [e for e in events if e.get("act_kind") == "measure" and e.get("effective_kind") == "rejected"]


def _rejected_measure_named(con: sqlite3.Connection, e: dict) -> tuple[str, str, tuple | None]:
    """A rejected measure's name and where the voters rejected it, from its act's note (the contest it is the text of:
    1981's Proposition 103 was on the 1980 special ballot too, approved there), and the note's vote."""
    a = con.execute("SELECT kind, chapter, year, session_slug, effective_note FROM acts WHERE id = ?", (e["act_id"],)).fetchone()
    chapter = a["chapter"] or ""
    name = f"Proposition {chapter[5:]}" if chapter.startswith("PROP-") else _act_label(con, dict(a))
    m = _REJECTED_NOTE.match(a["effective_note"] or "")
    where = m.group(1) if m else ""
    vote = (int(m.group(2).replace(",", "")), int(m.group(3).replace(",", ""))) if m and m.group(2) else None
    return name, where, vote


def _rejected_caveat(con: sqlite3.Connection, rejected: list[dict], measures: list[dict] | None = None) -> dict:
    """The caveat naming the referred acts and the ballot measures the voters rejected, whose changes never took
    effect: one caveat, each act or measure named once. A measure that is the volume's printing of a referred act
    already named (the same election and vote: 1999's MEASURE-1 is 1997 ch. 104, Proposition 301) is not named again."""
    said = {(e["referred_as"]["yes"], e["referred_as"]["no"]) for e in rejected if e["referred_as"]["yes"] is not None}
    said |= {(f"Proposition {e['referred_as']['proposition']}", _at_election(e["referred_as"]["election"])) for e in rejected}
    named = list(
        dict.fromkeys(
            f"{name} was rejected by the voters {where}" if where else f"{name} was put to the voters and rejected"
            for name, where, vote in (_rejected_measure_named(con, e) for e in measures or [])
            if vote not in said and (name, where) not in said
        )
    )
    text = _rejected_referred_caveat(con, rejected)["text"] if rejected else ""
    if named:
        text += (
            (" " if text else "")
            + "; ".join(named)
            + (": their changes never took effect." if len(named) > 1 else ": its changes never took effect.")
        )
    return caveat("referendum_rejected", text)


def _rejected_referred_caveat(con: sqlite3.Connection, rejected: list[dict]) -> dict:
    """The caveat naming the referred acts the voters rejected, whose changes never took effect."""
    return caveat(
        "referendum_rejected",
        "; ".join(
            dict.fromkeys(
                f"{_act_label(con, {'id': e['act_id'], **e})} was referred to the voters and rejected "
                f"{_at_election(e['referred_as']['election'])} (Proposition {e['referred_as']['proposition']})"
                for e in rejected
            )
        )  # fmt: skip
        + (
            ": their changes never took effect."
            if len({e["act_id"] for e in rejected}) > 1
            else ": its changes never took effect."
        ),
    )


_REMOVALS = ("repeal", "renumber")
_OF_A_VERSION = re.compile(r"\bas\s+(?:amended|added)\s+by\s+Laws\b", re.I)
# "as added by this act", or by one of its sections ("as added by section 6 of this act": 1984 HCR 2001 of 36-437)
_ADDED_BY_THIS_ACT = re.compile(r"\bas\s+added\s+by\s+(?:(?:section|§)\s*\d+\w*\s+of\s+)?this\s+act\b", re.I)
_AMENDED_BY_THIS_ACT = re.compile(r"\bas\s+amended\s+by\s+this\s+act\b", re.I)
_AMENDS_AS_ADDED = re.compile(r"\bas\s+added\s+by\s+Laws\s+(\d{4}),\s+chapter\s+(\w+)", re.I)


def _within_act(e: dict, renumbers_in: bool = False) -> int:
    """An event's place among its act's events of one date: a mention, or a removal of one version of the section
    ("as amended by Laws 1994, chapter 102, section 5": 1995 ch. 241 repeals that version of 42-683 and amends the
    other), first; then amendments and repeals or renumberings of the section itself, in the act's own section order
    (2014 ch. 119 amends 23-492 in sec. 1 and repeals it in sec. 7; 1965's measure 2 repeals paragraphs of 40-881 in
    sec. 3 and amends the section in sec. 4); then an add or a renumbering into the number (an act that repeals a section and enacts it anew,
    10-11801); then a removal of the section "as added by this act" (1993 ch. 191 adds 42-271.04 and repeals it), or a
    renumbering away "as amended by this act" by an act that also renumbered a section into the number
    (``renumbers_in``: 1997 ch. 220 puts 8-230.02 under 8-230.01 in sec. 25 and moves it to 8-322 in sec. 51)."""
    action, basis = e.get("action"), e.get("basis") or ""
    if action == "mention":
        return 0
    if action in _REMOVALS:
        if _ADDED_BY_THIS_ACT.search(basis) or (renumbers_in and action == "renumber" and _AMENDED_BY_THIS_ACT.search(basis)):
            return 4
        return 0 if _OF_A_VERSION.search(basis) else 1
    return 3 if action in ("add", "renumber_in") else 1


def _cancelled_before(e: dict, add: dict) -> bool:
    """Whether ``e``, enacted before the act of ``add``, never took effect, cancelled by a later act on a day before
    ``add`` took effect (a change of a later act cancelled before the add is of the section that add begins: 42-15012's
    1998 ch. 1 sec. 67)."""
    nte = e.get("never_took_effect")
    when = nte.get("effective") if isinstance(nte, dict) else None
    return bool(when) and e["year"] < add["year"] and when < (add.get("effective") or f"{add['year']}-99")


# sections whose history keeps an emergency act's day in the year its session met, though the act is filed under the
# next year (``_own_day``). The rule is right for every such act, but in this release it is applied only where this
# release's own data made the history wrong: review row 1380 adds 44-293.01 by 1980 2nd S.S. ch. 2 (in force December
# 14, 1979), which then sorted after 1980 ch. 200's repeal of April 23, 1980 and served the section in force. The same
# act's other sections (6-513.01, 44-291.01, 44-1201.01, 44-1203.01, 44-1204.01) are served as the last release served
# them until the general rule ships.
_EARLY_EMERGENCY = frozenset({"44-293.01"})


def _own_day(e: dict, eff: str) -> str:
    """The day an event is placed at: its effective date, but one before its act's year (a retroactive date) at that
    year's end. A ballot measure's own date, and an emergency act's where ``_EARLY_EMERGENCY`` names the section, are kept: a measure is filed under the next
    session's year, and an emergency act takes effect when signed, which a session filed under the next year may do in
    the year it convened (1980 2nd S.S. ch. 2, convened November 12, 1979, in force December 14, 1979, adds 44-293.01
    before 1980 ch. 200 repeals it)."""
    if eff[:4] >= str(e["year"]) or (eff and (e.get("act_kind") == "measure" or e.get("_early_emergency"))):
        return eff
    return f"{e['year']}-99"


def _era_order(e: dict) -> tuple:
    """The order the reused-number eras are found in: effective date (a retroactive one at its act's year), year and
    chapter as text, ties in the index's row order. Kept as it was in 0.1.0 so that the same-date order below changes
    no era, but for events of one date from different sessions."""
    eff = e["effective"] or ""
    # a ballot measure is filed under the next session's year but takes effect on its own date (1996's Proposition 200,
    # effective November 5, 1996, before the 1997 acts that amend 13-901.01): not a retroactive date
    when = _own_day(e, eff)
    # of one date from two sessions, the session approved last goes last, as in the history (``_history_sort``)
    return (when, e["year"], e.get("_session_block", ""), e["chapter"])


def _history_order(e: dict, act_step: int = 0, within: float | None = None) -> tuple:
    """An event's place in a section's history: its effective date, but a retroactive one (Laws 2001 ch. 314,
    "retroactive to December 31, 1982") at its act's own year, not decades before the act that made the section.
    Events of one date and session go by ``act_step`` (``_history_sort``), then by chapter as a number (ch. 9 before
    ch. 10: the order of enactment), then by ``_within_act``."""
    eff = e.get("_sort_at") or e["effective"] or ""
    # a ballot measure is filed under the next session's year but takes effect on its own date (1996's Proposition 200,
    # effective November 5, 1996, before the 1997 acts that amend 13-901.01): not a retroactive date
    when = _own_day(e, eff)
    ch = str(e["chapter"] or "")
    num = (0, int(ch), "") if ch.isdigit() else (1, 0, ch)
    return (when, e["year"], e.get("session_slug") or "", act_step, num, _within_act(e) if within is None else within)


def _cancelled_at(events: list[dict]) -> bool:
    """A change that never took effect because a later act cancelled it before its date sorts at the day the
    cancellation took effect, not at the date it never reached (49-373: 1989 ch. 280 sec. 6's repeal from 2000, cancelled
    by 1991 ch. 8, went after 1998 ch. 72's real repeal and ended the history). Never later than its own date, and never
    before its own act's other events of the section (the add or amendment it belongs with). Where the section had not
    begun before the cancellation day (no event of another act that took effect is placed before that day), never
    before the add or renumbering in that begins it, even one of that day (42-5029: 1998 3rd S.S. ch. 1 sec. 52,
    cancelled July 9, 1998, stays after 1997 ch. 150's renumbering in of January 1, 1999; 4-203.03: 1988 ch. 130's add
    and repeal, cancelled July 8, 1988, after ch. 294's add of that day); where it had, at the cancellation day whatever was added later
    (49-442: 1990 ch. 42 sec. 14's repeal from 2001, cancelled in 1991, stays before 2000 ch. 353's repeal and add). Not
    moved at all where the cancellation came before its act's year. Places compare by ``_history_order``, so an undated
    or retroactive event counts. On a floor's own day it goes after that day's events; at its cancellation day with no
    floor, before them (28-1254: 1983 ch. 272's repeal cancelled August 13, 1986, then 1986 ch. 128's repeal and add of
    that day). Sets ``_sort_at``, a working key not in the answer, cleared first so
    that a second call starts afresh (the version-repeal marks are another step's); True if any event has one."""
    moved = False
    for e in events:
        e.pop("_sort_at", None)
    for e in events:
        nte = e.get("never_took_effect")
        when = nte.get("effective") if isinstance(nte, dict) else None
        own = e.get("effective")
        if not (when and own and when < own and own[:4] >= str(e["year"]) and when[:4] >= str(e["year"])):
            continue
        place = _history_order(e)[0]
        others = [f for f in events if f is not e and f.get("action") != "mention" and not f.get("never_took_effect")]
        same = [_history_order(f)[0] for f in others if f.get("act_id") == e.get("act_id")]
        begun = any(_history_order(f)[0] < when for f in others if f.get("act_id") != e.get("act_id"))
        starts = [] if begun else [
            _history_order(f)[0] for f in others if f.get("action") in ("add", "renumber_in") and _history_order(f)[0] <= place
        ]  # fmt: skip
        floor = [*same, *([min(starts)] if starts else [])]
        at = max([when, *floor])
        e["_sort_at"] = own if at >= place else at + ("~" if at in floor else "")
        moved = True
    return moved


def _table_renumbers(events: list[dict]) -> bool:
    """An act that takes a section out of a number and brings another into it, in the same act section or a later one,
    rewrites the number; where the act dates the move in earlier than the move out, the move out still goes first,
    placed at the move in's day, before it, so the number is not left ended. A renumbering table (Laws 2016, ch. 232,
    sec. 24 moves 3-3498 to 3-3497 and 3-3499 to 3-3498; sec. 59 dates 3-3498 "as renumbered and amended by this act"
    from July 1, 2016, the rest taking the general date of August 6), and a repeal and an add (Laws 1978, ch. 198:
    sec. 27 repeals 36-564 from January 1, 1979, by sec. 42, and sec. 28 adds it anew from the general date). A removal
    of the act's own version ("as added by this act") is a sunset, and stays, as does every removal of an act that has
    one. Run after ``_cancelled_at``, whose
    ``_sort_at`` it keeps; True if it moved any event."""
    moved = False
    for e in events:
        if (
            e.get("action") not in ("repeal", "renumber")
            or not e.get("effective")
            or e.get("_sort_at")
            or _ADDED_BY_THIS_ACT.search(e.get("basis") or "")
            or _sec_number(e) < 0  # a Council row's scheduled repeal (15-817: 2006 ch. 358's, from 2011) has no act section
        ):
            continue
        ins = [
            x
            for x in events
            if x.get("action") in ("add", "renumber_in")
            and x.get("act_id") == e.get("act_id")
            and _sec_number(x) >= _sec_number(e)
            and x.get("effective")
            and x["effective"] < e["effective"]
            # a conditional add's day is not settled (8-301: 1997 ch. 222's, served from July 1, 1998)
            and x.get("effective_kind") != "conditional"
        ]
        # an act that also ends its own add ("as added by this act") dates each step on purpose (23-730.01: 2011 ch. 218
        # repeals the old section from 2013, adds one from 2011 and repeals that from 2013)
        sunset = any(
            x.get("act_id") == e.get("act_id") and _ADDED_BY_THIS_ACT.search(x.get("basis") or "")
            for x in events
            if x.get("action") in ("repeal", "renumber")
        )
        if ins and not sunset:
            e["_sort_at"] = min(_history_order(x)[0] for x in ins)
            moved = True
    return moved


def _sec_number(e: dict) -> int:
    """An event's act section as a number, or -1 where it has none (a Council row) or is not a plain number."""
    sec = str(e.get("act_section") or "")
    return int(sec) if sec.isdigit() else -1


def _history_sort(events: list[dict]) -> None:
    """Sort a section's events in place. Of one date and session, acts go by what each does to the section:
    - a repeal of the whole title, chapter or article by an act that does nothing else to the section first
      (``_scoped``: a recodification, which another act's amendment of that day amends as enacted anew);
    - then the acts that amend it and do not remove it, among them one that repeals one version and amends another
      (2026 ch. 184 of 48-261: the section goes on, amended);
    - then the acts that only add it or only remove it, by chapter, the order of enactment (41-3027.02: 2022 ch. 21
      repeals 2019's section, then ch. 366 adds another; 22-248: 2021 ch. 401 repeals ch. 172's add; 38-956: 2014
      ch. 215's amendment does not outlast ch. 44's repeal). An act whose every event on the section removes it removes
      it, whichever versions it names (1996 ch. 192 renumbers one version of 12-2454.01 and repeals the other);
    - then the acts that remove it and also amend or enact it, in ``_within_act``'s order.
    An amendment by an act that also adds or renumbers a section into the number, made in that act section or a later
    one, amends the section brought in, so it follows the add and the act's removals of the section going out (32-701:
    2003 ch. 82 sec. 1 repeals it, sec. 2 renumbers 32-701.01 to it "and, as so renumbered, is amended"; 13-701: 1978
    ch. 201 sec. 105 amends it "as transferred and renumbered by section 104"). One in an earlier act section amends
    the section going out and keeps its place.
    An amendment "as added by" another act of that date follows that act's add (16-907's 2016 ch. 347). A transfer
    of the whole chapter or article on the day another act adds the section to it follows the add (36-1341.12: 1985
    ch. 361 adds it to title 36, chapter 11, which 1985 ch. 190 moves to title 48). A scoped repeal
    by an act that also adds or amends the section comes after that act's own events, where the reused-number eras
    expect it."""
    by_act: dict = {}
    for e in events:
        if not _scoped(e) and e.get("action") != "mention":
            by_act.setdefault(e.get("act_id"), []).append(e)
    step: dict = {}
    renumbers_in: set = set()
    for act, evs in by_act.items():
        removals = [e for e in evs if e.get("action") in _REMOVALS]
        itself = any(not _OF_A_VERSION.search(e.get("basis") or "") for e in removals) or len(removals) == len(evs)
        enacts = [e for e in evs if e.get("action") not in _REMOVALS]
        adds = any(e.get("action") in ("add", "renumber_in") for e in enacts)
        if any(e.get("action") == "renumber_in" for e in enacts):
            renumbers_in.add(act)
        if removals and itself:
            step[act] = 2 if enacts else 1
        else:
            step[act] = 1 if adds else 0
    own = {e.get("act_id") for e in events if not _scoped(e)}
    acts = {(str(e.get("year")), str(e.get("chapter"))): e for e in events if e.get("action") in ("add", "renumber_in")}

    begins = [e for e in events if e.get("action") in ("add", "renumber_in")]
    add_days = {_history_order(e)[0] for e in begins if e.get("action") == "add" and not _scoped(e)}
    begins_at: dict = {}
    for b in begins:
        if not _scoped(b) and _sec_number(b) >= 0:
            begins_at[b.get("act_id")] = min(begins_at.get(b.get("act_id"), 10**6), _sec_number(b))
    only = begins[0] if len(begins) == 1 else None
    earlier = (
        any(_history_order(x)[0] < _history_order(only)[0] for x in events if x.get("action") != "mention" and not _scoped(x))
        if only
        else True
    )  # (read before the sort: list.sort empties the list while it runs)

    def added_by(e: dict) -> dict | None:
        """The add an amendment amends "as added by" (or, with no such phrase, the section's only add, by another act
        of the same date, where nothing in the history comes before it): the amendment goes after it, on its date if the
        amendment's own is earlier (1997 ch. 266, effective July 1, amends 15-1071 "as added by Laws 1997, chapter 4",
        effective July 21)."""
        if e.get("action") != "amend":
            return None
        m = _AMENDS_AS_ADDED.search(e.get("basis") or "")
        add = acts.get((m[1], m[2])) if m else None
        if (
            not add
            and only
            and only.get("act_id") != e.get("act_id")
            and not earlier
            and _history_order(e)[0] == _history_order(only)[0]
        ):
            add = only
        if not add or add is e or _history_order(add)[0] < _history_order(e)[0]:
            return None
        return add

    def key(e: dict) -> tuple:
        act = e.get("act_id")
        within: float = _within_act(e, act in renumbers_in)
        if e.get("action") == "amend" and act in begins_at and _sec_number(e) >= begins_at[act]:
            within = 3.5  # amends the section the act brought in (``_history_sort``)
        if not _scoped(e):
            if add := added_by(e):
                return (
                    *_history_order(add)[:3],
                    3,
                    _history_order(e)[4],
                    within,
                    int(sec) if (sec := str(e.get("act_section") or "")).isdigit() else 0,
                )
            return (
                *_history_order(e, step.get(act, 0), within),
                int(sec) if (sec := str(e.get("act_section") or "")).isdigit() else 0,
            )
        if act not in own:
            if e.get("action") == "renumber" and _history_order(e)[0] in add_days:
                # a transfer of the chapter carries the section another act added to it that day: after the add
                return (*_history_order(e, 3, within), 0)
            return (*_history_order(e, -1, within), 0)
        return (*_history_order(e, step.get(act, 0), 5), 0)

    # events of one date from two or more sessions of a year (a special session sitting beside the regular one): each
    # session's events keep the order above, and the sessions go by approval, the session whose acts were approved
    # last coming last (42-1482: 1990 3rd S.S. ch. 3 amends it, approved July 2; 1990 ch. 408 amends it, approved July
    # 10; both in force September 27, 1990). An act with no approval date counts its session's last day. A session goes
    # by its latest approval: where approvals interleave (one session's acts on July 2 and 12, the other's on July 10),
    # the whole of the first goes last
    sessions: dict = {}
    for e in events:
        if e.get("action") != "mention":
            o = _history_order(e)
            sessions.setdefault(o[:2], {}).setdefault(o[2], []).append(e.get("_approved") or "9999")
    block = {(*k, slug): max(days) for k, by in sessions.items() if len(by) > 1 for slug, days in by.items()}

    def ordered(e: dict) -> tuple:
        t = key(e)
        if (at := block.get(t[:3])) is not None:
            e["_session_block"] = at
        return (t[0], t[1], at or "", *t[2:])

    events.sort(key=ordered)
    # an amendment that sorts after its add on the add's later date keeps its own date, and says it takes effect with
    # the add (1997 ch. 266, effective July 1, amends 15-1071 "as added by" ch. 4, effective July 21)
    for e in events:
        if not _scoped(e) and (add := added_by(e)) and _history_order(add)[0] > _history_order(e)[0]:
            e["takes_effect_with"] = {
                "act": f"Laws {add['year']}, ch. {add['chapter']}",
                "act_section": str(add["act_section"]) if add.get("act_section") else None,
                "action": add["action"],
                "effective": add.get("effective"),
            }


def _approval_days(con: sqlite3.Connection, events: list[dict]) -> None:
    """Each event's act's approval date as ``_approved`` (a working key, not in the answer), else its session's last
    day: the order of events of one date from different sessions (``_history_sort``)."""
    ids = sorted({e["act_id"] for e in events if e.get("act_id") is not None})
    if not ids:
        return
    try:
        days = dict(
            con.execute(
                f"SELECT a.id, COALESCE(a.signed_date, s.sine_die) FROM acts a LEFT JOIN sessions s ON s.slug = a.session_slug"
                f" WHERE a.id IN ({','.join('?' * len(ids))})",
                ids,
            ).fetchall()
        )
    except sqlite3.OperationalError as err:
        _schema_gap(err)
        return
    for e in events:
        e["_approved"] = days.get(e.get("act_id"))


def _scoped(e: dict) -> bool:
    """A repeal or transfer of the whole title, chapter or article that held the section (``_scope_repeals``): a
    recodification, which another act's amendment of the same day amends as enacted anew (1981 ch. 1's title 15)."""
    return (e.get("basis") or "").startswith(("repealed with ", "transferred with "))


@_with_enactment_requirements
def get_section_history(
    con: sqlite3.Connection,
    section: str,
    year_from: int | None = None,
    year_to: int | None = None,
    counts_only: bool = False,
    include_opinions: bool = False,
) -> dict:
    """A section's snapshots and the acts that changed it. ``year_from``/``year_to`` keep the events of acts of those
    years and the snapshots of those compilation years; ``counts_only`` gives the events per year and per action and the
    snapshot years, without the events. ``include_opinions`` adds the Attorney General's opinions that cite the section
    (``opinions``), whatever their year."""
    out = _section_history(con, section)
    # a caveat given twice, field for field, is given once (11-584's snapshot gap, built once for each of its events)
    seen: list[dict] = []
    for c in out.get("caveats") or []:
        if c not in seen:
            seen.append(c)
    if len(seen) != len(out.get("caveats") or []):
        out = {**out, "caveats": seen}
    if include_opinions and out["result"] is not None:
        _opinions_citing(con, section, out)
    if year_from is None and year_to is None and not counts_only:
        return out
    return _history_narrowed(out, year_from, year_to, counts_only)


def _history_narrowed(out: dict, year_from, year_to, counts_only: bool) -> dict:
    """A history cut to a span of years, or to its counts: computed on the whole history first (a reused number's
    eras and the caveats need every event), then narrowed; the caveats are kept."""
    res = out["result"]
    if res is None:
        return out
    lo = int(year_from) if year_from is not None else None
    hi = int(year_to) if year_to is not None else None

    def keep(y) -> bool:
        return y is not None and (lo is None or y >= lo) and (hi is None or y <= hi)

    filtered: dict = {}
    if lo is not None:
        filtered["year_from"] = lo
    if hi is not None:
        filtered["year_to"] = hi
    if lo is not None or hi is not None:
        before = len(res["events"]), len(res["snapshots"])
        res["events"] = [e for e in res["events"] if keep(e["year"])]
        res["snapshots"] = [s for s in res["snapshots"] if keep(s["compilation_year"])]
        if (earlier := res.get("earlier_section_with_this_number")) is not None:
            earlier["events"] = [e for e in earlier["events"] if keep(e["year"])]
        for era in res.get("reused_number_eras") or []:
            era["events"] = [e for e in era["events"] if keep(e["year"])]
            era["snapshots"] = [s for s in era["snapshots"] if keep(s["compilation_year"])]
        filtered["events_kept"] = f"{len(res['events'])} of {before[0]}"
        filtered["snapshots_kept"] = f"{len(res['snapshots'])} of {before[1]}"
        filtered["by"] = "an event by its act's year, a snapshot by its compilation year"
    if counts_only:
        filtered["counts_only"] = True
        by_year: dict[int, int] = {}
        by_action: dict[str, int] = {}
        for e in res["events"]:
            by_year[e["year"]] = by_year.get(e["year"], 0) + 1
            by_action[e["action"]] = by_action.get(e["action"], 0) + 1
        counts = {
            "section": res["section"],
            "events_total": len(res["events"]),
            "events_by_year": dict(sorted(by_year.items())),
            "events_by_action": dict(sorted(by_action.items(), key=lambda kv: -kv[1])),
            "snapshot_years": sorted({s["compilation_year"] for s in res["snapshots"]}),
        }
        earlier_n = len((res.get("earlier_section_with_this_number") or {}).get("events") or []) + sum(
            len(era["events"]) for era in res.get("reused_number_eras") or []
        )
        if earlier_n:
            counts["events_of_earlier_sections_with_this_number"] = earlier_n
        for k in ("predecessor", "voter_protected", "scheduled_repeal", "opinions"):
            if k in res:
                counts[k] = res[k]
        out["result"] = counts
    out["coverage"] = {**out["coverage"], "filtered": filtered}
    return out


def _named_as(con: sqlite3.Connection, e: dict, sec: str) -> str | None:
    """How the unit making change ``e`` names ``sec``: the first "as added by ..." or "as amended by ..." after the
    number and before the next "section" (a list shares its words: "sections 42-14151 and 42-14153, ..., as amended by
    this act") or the verb ("added by this act", "amended by this act", "amended by laws 2000,
    chapter 37, section 32"), "" where it names the number with neither, None where its text does not hold the number
    (a misprinted or misread one: 2011 ch. 285 sec. 3's "14-1101")."""
    try:
        row = con.execute(
            "SELECT body_z FROM act_units WHERE act_id = ? AND number = ?", (e["act_id"], str(e.get("act_section") or ""))
        ).fetchone()
    except sqlite3.OperationalError as err:
        _schema_gap(err)
        return None
    text = re.sub(r"\s+", " ", unz(row[0])) if row and row[0] else ""
    named = None
    for m in re.finditer(rf"(?<![\d.-]){re.escape(sec)}(?![\d.])", text):
        rest = re.split(r"\bsections?\b|\b(?:is|are)\s+repealed\b", text[m.end() :], maxsplit=1, flags=re.I)[0]
        q = re.search(
            r"\bas\s+(added|amended)\s+by\s+(this\s+act|laws\s+\d{4},\s+chapter\s+\d+(?:,\s+section\s+\d+)?)", rest, re.I
        )
        said = q[1].lower() + " by " + re.sub(r"\s+", " ", q[2].lower()) if q else ""
        if said == "added by this act":
            return said
        named = said if named is None or said else named
    return named


def _misread_own_repeals(con: sqlite3.Connection, sec: str, events: list[dict]) -> list[tuple[dict, list[str]]]:
    """Repeals of `sec` "as added by this act" by an act that adds no `sec`, with the sections it does add: the number
    is misprinted or misread (Laws 2011, ch. 285, sec. 3 prints "Section 14-1101 ... as added by this act"; the act adds
    only 14-1110). Such a repeal attaches only to a section the act adds."""
    out = []
    for e in events:
        if e["action"] != "repeal" or not e.get("act_id") or "as added by this act" not in (e.get("basis") or ""):
            continue
        if _named_as(con, e, sec) not in (None, "added by this act"):
            continue  # the sentence names `sec` otherwise ("sections 42-14151 and 42-14153, ..., as amended by this act")
        adds = [
            r[0]
            for r in con.execute(
                "SELECT DISTINCT section FROM events WHERE act_id = ? AND action = 'add' ORDER BY section", (e["act_id"],)
            )
        ]
        if sec not in adds:
            out.append((e, adds))
    return out


def _section_history(con: sqlite3.Connection, section: str) -> dict:
    if old := normalize_old_code(section):  # before the A.R.S. form: "AC1939 38-502" holds one
        return _old_code_history(con, old)
    sec = normalize_section(section)
    if not sec:
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", f"{section!r} is not an ARS section number")]}
    # one line per snapshot: enough to pick a year; get_section returns the full record and capture evidence
    snaps = _rows(
        con,
        "SELECT compilation_year, version, heading, chars, source, wayback_timestamp, creation_date, path"
        " FROM section_versions WHERE section = ? ORDER BY compilation_year, version",
        (sec,),
    )
    # an act with no effective date read goes at the end of its own year, not after every dated one
    events = _applies_from_source(
        con,
        _unset_applies_from(
            _subjects(
                _rows(
                    con,
                    "SELECT e.*, a.title_text FROM events e JOIN acts a ON a.id = e.act_id WHERE e.section = ?",
                    (sec,),
                )
            )
        ),
    )
    for e in events:
        if version := _this_act_version(con, sec, e):
            e["basis"] = version
    if scoped := _scope_repeals(
        con, sec, {e["act_id"] for e in events}, {e["year"] for e in events if e["action"] != "mention"}, recodified=True
    ):
        events = events + scoped
    if repealed := _session_law_repeals(con, sec, events):
        events = events + repealed  # a law's repeal of the act section that added the section, after it took effect
    read = {id(e): i for i, e in enumerate(events)}  # the index's row order, the eras' tie-break
    if sec in _EARLY_EMERGENCY:
        for e in events:
            if e.get("effective_kind") == "emergency":
                e["_early_emergency"] = True
    _approval_days(con, events)
    _history_sort(events)
    misread = _misread_own_repeals(con, sec, events)
    events = [e for e in events if not any(e is m for m, _ in misread)]
    followed = []  # delayed repeals that went with the section to the number a renumbering gave it
    unsettled = []  # delayed repeals whose cancellation a second act repeated after the date
    rejected = []
    failed = []  # changes whose act waited on an amendment the voters rejected (data/review/conditions.md)
    unmade = []
    section_first = []  # amendments whose section a later act repealed before their day (_section_repealed_first)
    unbilled: list[tuple[dict, str]] = []
    moved = []
    restated = []
    repeal_moved = []
    recods = _recodification_repeals(events)  # the act's add carries what is said of its date
    for e in events:
        # a change the build left unsure in words of its own (an amendment of its dating section not read in full, a
        # settlement row) stays unsure whatever the server settles below: a condition met does not read those words
        b = e.get("basis") or ""
        e["_unsure_noted"] = bool(e.get("uncertain")) and bool(_UNREAD_NOTE.search(b) or _SETTLED_NOTE.search(b))
        if any(e is r for r in recods):
            continue
        chain = _repeal_date_moved(con, e)  # a delayed repeal's date as later acts moved it, or its cancellation
        if chain is None and (sunset := _scope_sunset_cancelled(con, e)):
            chain = sunset  # a chapter's or article's delayed repeal a later act cancelled: it never took effect
        kept = (e.get("year"), e.get("session_slug"), str(e.get("chapter")), str(e.get("act_section"))) in _REPEAL_DATE_KEPT
        if chain and chain["by"] and chain["date"] != e["effective"] and not kept:
            e["effective_as_enacted"] = e["effective"]
            e["amended_by"], e["effective_as_amended"] = chain["by"], {"date": chain["date"], "kind": "stated"}
            # a later amendment whose date is not read leaves the repeal undated, not at the last date read
            e["effective"] = chain["date"]
            if chain["date"] is None:
                e["uncertain"] = 1
                e["effective_last_read"] = chain["known"]
            if chain.get("late"):
                e["amended_after_date"] = {k: chain["late"][k] for k in ("by", "effective")}
            repeal_moved.append(e)
        if chain and chain["cancelled"] and chain["cancelled"].get("again"):
            e["uncertain"] = 1
            e["cancellation_unsettled"] = chain["cancelled"]
            unsettled.append(e)
        elif chain and chain["cancelled"] and (new := chain["cancelled"].get("renumbered")):
            e["followed_to"], e["followed_by"] = new, chain["cancelled"]["sec"]
            followed.append(e)
        elif chain and chain["cancelled"]:
            e["never_took_effect"] = chain["cancelled"]
            unmade.append(e)
        elif (gone := _repealed_before_effective(con, e)) and not (chain and e.get("action") == "repeal"):
            e["never_took_effect"] = gone
            unmade.append(e)
        elif gone := _settled_never_in_force(con, e):
            e["never_took_effect"] = gone
            if first := _section_repealed_first(con, e):
                e["_section_repealed_by"] = first
                section_first.append(e)
            else:
                unmade.append(e)
        # a change that never took effect has no date to be unsure of, and one a settlement row dated from the amended
        # words is sure of it: a later act moving its day says nothing more (Laws 1995, ch. 197 as its 4th S.S. ch. 4
        # amends it); nor does an act whose own words date the change by name, for the day shown is that act's (Laws 1995,
        # ch. 1, sec. 11 on 1994, 9th S.S., ch. 2's 15-824 and 15-825)
        settled = not e.get("uncertain") and _SETTLED_NOTE.search(e.get("basis") or "")
        if (
            e["action"] != "mention"
            and not e.get("never_took_effect")
            and not settled
            and (
                by := (
                    _dated_by_name(e.get("basis") or "", _effective_date_amended_by(con, e))
                    if not e.get("uncertain")
                    else _effective_date_amended_by(con, e)
                )
            )
        ):
            e["effective_date_amended_by"] = [b for b, _ in by]
            moved.append(e)
        if e["action"] != "mention" and (later := _restated_by(con, e)):
            e["amended_by"], e["effective_as_amended"] = later
            restated.append(e)
        if e.get("effective_kind") == "conditional" and (bill := _bill_condition(con, e)) and not bill[0]:
            unbilled.append((e, bill[1]))  # its condition is that a bill not become law, and it did
        # a referred measure, or an act referred to the voters, is law only if the voters passed it
        if e["act_kind"] in ("resolution", "act") and (ref := _referred(con, e["act_id"])):
            e["referred_as"] = ref
            if ref["passed"] is False:  # an act referred, or a resolution's own change of a statute (1984 H.C.R. 2001)
                rejected.append(e)
        if (
            e["action"] != "mention"
            and (cond := _settled_condition(con, e))
            # a bill condition the build settled on a whole act covers every row of it, whatever the row's own kind; one
            # on named sections, only the rows that wait (2007 ch. 252 sec. 3 adds 48-6401 to 48-6415; two wait)
            and (e.get("effective_kind") == "conditional" or cond.get("whole"))
        ):
            if cond["passed"]:
                e["condition_met"] = cond["why"]
                if cond.get("source") and cond["dated"]:
                    e["effective_source"] = cond["source"]  # a bill condition the build settled, as _conditional_dates words it
                if cond["dated"] and not (e.get("uncertain") and _SETTLED_DATE in (e.get("basis") or "")):
                    e["uncertain"] = 0  # settled: the day the condition was met, said as such (unless a reading of the
                    # act's words left the date unsettled: data/review/date_settlements.tsv)
            else:
                e["condition_failed"], e["effective"] = cond["why"], None
                e["uncertain"] = 0  # settled: it never took effect
                if _condition_names_sections(con, e["act_id"]):
                    e["condition_failed_part"] = True  # only the act sections the condition names waited
                failed.append(e)
    if _cancelled_at(events) | _table_renumbers(events) or repeal_moved:
        _history_sort(events)
    events = [e for e in events if not any(e is f for f in followed)]
    for e in restated:  # the later act's own event of the change, where this history holds it, points back
        by = e["amended_by"]
        for f in events:
            if (f.get("act_id"), f.get("act_section"), f["action"], f.get("new_number")) == (
                by["act_id"],
                by["act_section"],
                e["action"],
                e.get("new_number"),
            ):
                f["restates"] = {k: e.get(k) for k in ("year", "session_slug", "chapter", "act_section", "act_id")}
    versions = _mark_version_repeals(con, events, snaps)
    info = con.execute("SELECT * FROM sections WHERE section = ?", (sec,)).fetchone()
    title = info["title"] if info else None
    caveats = []
    for e in unsettled:
        c = e["cancellation_unsettled"]
        caveats.append(
            caveat(
                "effective_uncertain",
                f"{_act_label(con, {'id': e['act_id'], **e})}, sec. {e['act_section']} set this repeal for {e['effective']}; "
                f"{c['by']}, in force {c['effective']}, repealed that section before the date, and {c['again']['by']}, in "
                f"force {c['again']['effective']}, repealed it again after the date. Whether the first repeal worked, and so "
                "whether this repeal took effect, is not settled: check both acts.",
            )
        )
    for e in followed:
        caveats.append(
            caveat(
                "scheduled_repeal",
                f"{_act_label(con, {'id': e['act_id'], **e})}, sec. {e['act_section']} set a repeal of {sec} for "
                f"{e.get('effective_as_enacted') or e['effective']}; the section was renumbered {e['followed_to']} before "
                f"that date, and {e['followed_by']} names {e['followed_to']} in that repeal: it went with the section and is not "
                f"part of this history. Ask for {e['followed_to']}.",
                renumbered_to=e["followed_to"],
            )
        )
    for e, adds in misread:
        caveats.append(
            caveat(
                "ambiguous",
                f'{_act_label(con, {"id": e["act_id"], **e})}, sec. {e["act_section"]} repeals {sec} "as added by this act"'
                + (f", but the act adds {', '.join(adds)}, not {sec}" if adds else ", but the index read no section the act adds")
                + ": the act may have printed the wrong number (2011 ch. 285 prints 14-1101 for the 14-1110 it adds), the"
                " number may be misread, or the index may have missed an add; the repeal is left out of this history.",
                act={"year": e["year"], "chapter": e["chapter"], "act_section": e["act_section"]},
            )
        )
    if versions:
        caveats.append(caveat("multiple_versions", _versions_text(con, versions, [])))
    caveats += _retroactive_in_part(events)
    caveats += _unread_amendments(events)
    caveats += _settled_dates(con, events)
    caveats += _amended_late_events(con, events)
    measures = _rejected_measures(events)
    if rejected or measures:
        caveats.append(_rejected_caveat(con, rejected, measures))
    if failed:
        caveats.append(
            caveat(
                "never_took_effect",
                _failed_text(con, failed),
            )
        )
        for e in failed:
            e.pop("condition_failed_part", None)
    for e in section_first:
        caveats.append(
            caveat(
                "never_took_effect",
                f"{_act_label(con, {'id': e['act_id'], **e})}, sec. {e['act_section']} would have amended {e['section']}"
                f" from {_long_day(e['effective'])}, but {e['never_took_effect']['by']}, {e['_section_repealed_by']}"
                f" repealed the section first, effective {_long_day(e['never_took_effect']['effective'])}; the amendment"
                " never took effect.",
            )
        )
    if unmade or unbilled:
        caveats.append(
            caveat(
                "never_took_effect",
                "; ".join(
                    dict.fromkeys(
                        [
                            *(
                                f"{_act_label(con, {'id': e['act_id'], **e})}, sec. {e['act_section']} ({e['action']}"
                                + (
                                    f", to take effect {_long_day(e['effective'])}) was "
                                    if e["effective"]
                                    else ", its date not read) was "
                                )
                                + f"{'struck from that section' if e['never_took_effect'].get('struck') else 'repealed'} by "
                                f"{e['never_took_effect']['by']}, in effect "
                                f"{_long_day(e['never_took_effect']['effective'])}"
                                for e in unmade
                            ),
                            *(
                                f"{_act_label(con, {'id': e['act_id'], **e})}, sec. {e['act_section']} ({e['action']}) was to take "
                                f"effect only if a bill did not become law, and {why}"
                                for e, why in unbilled
                            ),
                        ]
                    )
                )
                + _unmade_tail([*unmade, *({"action": "unbilled"} for _ in unbilled)]),
            )
        )
    if moved:
        caveats.append(
            caveat(
                "effective_uncertain",
                "; ".join(
                    dict.fromkeys(
                        f"{', '.join(e['effective_date_amended_by'])} amended the effective-date section of "
                        f"{_act_label(con, {'id': e['act_id'], **e})}"
                        for e in moved
                    )
                )
                + ": the date shown for "
                + ("those changes" if len(moved) > 1 else "that change")
                + " may not be the one in force; check the later act.",
            )
        )
    for e in repeal_moved:
        first = f"{_act_label(con, {'id': e['act_id'], **e})}, sec. {e['act_section']}"
        later = _act_label(con, {"id": e["amended_by"]["act_id"], **e["amended_by"]}) + (
            f", sec. {e['amended_by']['act_section']}" if e["amended_by"]["act_section"] else ""
        )
        if e["effective_as_amended"]["date"]:
            caveats.append(
                caveat(
                    "scheduled_repeal",
                    f"{first} set this repeal for {e['effective_as_enacted']}; {later} amended that section to set it "
                    f"for {e['effective']}{_sine_die_said(con, e)}, the date the history gives.",
                )
            )
        elif late := e.get("amended_after_date"):
            last = e["effective_last_read"]
            caveat_text = (
                f"{first} set this repeal for {e['effective_as_enacted']}"
                + (f"; {later} amended that section to set it for {last}" if last != e["effective_as_enacted"] else "")
                + f"; {late['by']}, in force {late['effective']}, after that date had passed, amended that section again to "
                "set later dates on a condition: whether the repeal took effect is not settled, and the history gives it no date. "
                "Check both acts."
            )
            caveats.append(caveat("effective_uncertain", caveat_text))
        else:
            last = e["effective_last_read"]
            caveat_text = (
                f"{first} set this repeal for {e['effective_as_enacted']}"
                + (f" (moved by a later act to {last})" if last != e["effective_as_enacted"] else "")
                + f"; {later} amended that section before that date, and the date it sets is not read: the history gives "
                "this repeal no date. It may have been put off, brought forward or cancelled; check the act."
            )
            caveats.append(caveat("effective_uncertain", caveat_text))
    if restated:
        pairs = dict.fromkeys(
            (_act_label(con, {"id": e["act_id"], **e}), _act_label(con, {"id": e["amended_by"]["act_id"], **e["amended_by"]}))
            for e in restated
        )
        caveats.append(
            caveat(
                "effective_uncertain",
                "; ".join(f"{later} amended {first} and made its change again" for first, later in pairs)
                + ": the earlier act's change is shown with the date as enacted and, beside it, the date as amended.",
            )
        )
    if not snaps and not events:
        caveats.append(caveat("not_found", f"{sec} appears in no snapshot and no indexed act."))
    # a void change has no date to be unsure of, and one whose own caveat says why (the unread-amendment note, a
    # settlement row) needs no general one
    if any(
        e["uncertain"]
        and not e.get("condition_failed")
        and not _UNREAD_NOTE.search(e.get("basis") or "")
        and not _SETTLED_NOTE.search(e.get("basis") or "")
        for e in events
    ):
        caveats.append(caveat("effective_uncertain", _NO_FIRM_DATE))
    if any(e["confidence"] == "low" for e in events):
        caveats.append(
            caveat("parser_recall", "Some events are low-confidence mentions (cited in a title or an unparsed clause).")
        )
    disputed = [_act_label(con, {"id": e["act_id"], **e}) for e in events if _emergency_disputed(con, e["act_id"])]
    if disputed:
        caveats.append(
            caveat(
                "emergency_disputed",
                f"{', '.join(dict.fromkeys(disputed))}: printed with an emergency clause, but the journal's vote, or "
                "Legislative Council and the staff summaries, show the clause failed its two-thirds vote (three-fourths "
                "over a veto); the act takes "
                "the general effective date (get_act gives the evidence).",
            )
        )
    recall = _rows(con, "SELECT session_slug, SUM(units_classified) AS c, SUM(units_total) AS t FROM acts GROUP BY session_slug")
    weak = {r["session_slug"]: round(r["c"] / r["t"], 3) for r in recall if r["t"] and r["c"] / r["t"] < 0.95}
    if weak:
        caveats.append(caveat("parser_recall", "Sessions where the act parser classified under 95% of units.", sessions=weak))
    missing = _sessions_without_acts(con)
    if missing:
        caveats.append(
            caveat(
                "snapshot_gap",
                f"{len(missing)} session(s) since 1997 that enacted laws have no acts indexed yet; changes made there "
                "are invisible (sessions that enacted nothing, or had not convened when the index was built, are not "
                "counted).",
                sessions=missing,
            )
        )
    for s in snaps:
        if late := _post_effective_capture(con, sec, s["compilation_year"], s["wayback_timestamp"]):
            caveats.append(late)
    for r in _refilings(con, sec):
        caveats.append(_refiled_caveat(sec, r))
        for s in snaps:
            if r["action"] == "moved" and s["compilation_year"] == r["to_year"]:
                s["refiled_from"] = r["from_year"]
    caveats.append(caveat("ocr_text", "Act events come from OCR'd session-law print; verify quotes against the cited pages."))
    years = [s["compilation_year"] for s in snaps]
    result = {"section": sec, "snapshots": snaps, "events": events}
    # A number another section was renumbered to: before that, the number was a different section's (Title 42 was
    # recodified in 1997-98, 42-1834 becoming 42-1204 while the old luxury tax 42-1204 went elsewhere)
    moved_in = [e for e in events if e["action"] == "renumber_in"]
    moved_after_eras: dict | None = None
    # a section renumbered to the number before the title's recodification was ended by it: the recodification's repeal
    # parts it from what the recodification enacted there (the reused-number eras), not a renumbering (1977 ch. 26 moved
    # the federal highway aid sections 26-401 to 26-404 to 28-2201 to 28-2204; 1995 ch. 132 repealed title 28 and
    # enacted fleet registration there, which 1996 ch. 76's table renumbered in)
    recods = _recodification_repeals(events)
    if recods and any(e["year"] < min(x["year"] for x in recods) for e in moved_in):
        moved_in = []
    if moved_in:
        first = min(moved_in, key=lambda e: (e["effective"] or str(e["year"]), e["year"]))
        cut = (first["year"], first["chapter"])
        # the renumbering parts the earlier section here, not the recodification's repeal (Title 28's 1995-97 table);
        # but where the recodification repealed the section before the renumbering in, that repeal ended the section
        # the acts before it changed, and the reused-number eras keep it: only what the recodification enacted under the
        # number is the earlier section here (28-2511: the 1985 section, repealed with title 28 on 1997-01-01; 1995 ch.
        # 132's bicycle section; 1996 ch. 76 sec. 7's 28-1211, renumbered in on 1997-10-01)
        kept = [d for d in recods if (d["effective"] or str(d["year"])) <= (first["effective"] or str(first["year"]))]
        if kept:
            moved_after_eras = first  # the eras part the section the recodification repealed first; then this
        else:
            events = result["events"] = [e for e in events if all(e is not d for d in recods)]
            _part_earlier_section(result, sec, first, caveats)
        result["predecessor"] = {"section": first["new_number"], "renumbered_by": f"Laws {first['year']}, ch. {cut[1]}"}
    # a repeal and re-enactment under the same heading is the same provision anew (2008's trust code, 14-1404 to
    # 14-1408): its history stays one. The headings are the snapshots' either side of the add, else those the acts
    # print (the earlier section's last add or amendment, and the add); with neither, the order of events decides
    basis: dict[int, str] = {}

    def differs(add: dict, recodified: bool = False, shown: bool = False) -> bool:
        # ``recodified``: the add's own act repealed the whole title, nothing else parting the earlier section
        # ``shown``: only headings show it (the order of events is not enough)
        # the earlier section's own snapshots: from its add, if one is indexed
        since = max(
            (e["year"] for e in result["events"] if e is not add and e["action"] == "add" and e["year"] < add["year"]), default=0
        )
        before = [x["heading"] for x in snaps if since <= x["compilation_year"] < add["year"]][-1:]
        after = [x["heading"] for x in snaps if x["compilation_year"] >= add["year"]][:1]
        if before and after:
            basis[id(add)] = "snapshot headings"
            if shown:
                # where only headings may show it, a reworded heading is the same section (32-721's 2003 ch. 82, "Certified
                # public accountant; qualifications" repealed and enacted as "Certified public accountants; ...")
                return _headings_differ(before[0], after[0], words=True)
            return _norm_heading(before[0]) != _norm_heading(after[0])
        prior = [
            e
            for e in result["events"]
            if e is not add
            and e["action"] in ("add", "amend")
            # an amendment by another act of the add's own year "as added by" the add's act amends the new section
            # (15-1071's 1997 ch. 266); a later year's amendment of it stays (1997 ch. 1 of 28-955, "as added by Laws
            # 1996, chapter 76": its heading is the section's own, carried over)
            and not (
                e["year"] == add["year"]
                and str(e["chapter"]) != str(add["chapter"])
                and re.search(
                    rf"as added by Laws {add['year']}, chapter {re.escape(str(add['chapter']))}\b", e.get("basis") or "", re.I
                )
            )
            and (
                e["year"] < add["year"]  # a recodification took effect late (1995 ch. 132, in 1997): not its own new text
                if recodified
                else (e["effective"] or str(e["year"])) <= (add["effective"] or str(add["year"]))
            )
        ]
        old = next((h for e in reversed(prior) if (h := _printed_heading(con, sec, e))), None)
        if recodified and not old:
            # the old section's heading printed by an act of the recodification's own years that took effect before it
            # (28-965: 1996 ch. 134's "Fuel tank caps", in force 1996-07-20, before 1995 ch. 132's 1997-01-01)
            start = add["effective"] or str(add["year"])
            prior_eff = sorted(
                (
                    e
                    for e in result["events"]
                    if e is not add
                    and e["action"] in ("add", "amend")
                    and add["effective"]
                    and e["effective"]
                    and e["effective"] < start
                    and not re.search(
                        rf"as added by Laws {add['year']}, chapter {re.escape(str(add['chapter']))}\b",
                        e.get("basis") or "",
                        re.I,
                    )
                ),
                key=lambda e: e["effective"],
            )
            old = next((h for e in reversed(prior_eff) if (h := _printed_heading(con, sec, e))), None)
        new = _printed_heading(con, sec, add)
        if (
            old
            and (later := new or (after[0] if after else None))
            and _share_subject(old, later)
            and _single_rewrite(con, sec, add, result["events"])
        ):
            # one act that repeals this section alone by number and adds it again, under a heading sharing a word of the
            # old one's subject, rewrites it (2003 ch. 200 of 12-115: "Surcharge on filing and appearance fees; deposit"
            # repealed, "Additional filing, appearance and answer or response fees; deposit" added); a run of sections
            # repealed and enacted anew, or a heading sharing none, may be another section (1982 ch. 229 of 15-1601)
            return False
        if old and new:
            basis[id(add)] = "printed headings"
            return _headings_differ(old, new, words=shown)
        if old and after and recodified:
            # a recodification prints no heading per section: its section as the first snapshot after holds it (16-101,
            # "Qualifications of registrant" before and after 1979 ch. 209: the number carried over)
            # the printed heading is often cut at the line's end ("Period of suspension or revocation;") and the new one
            # longer (28-857: "Overtaking and passing school bus; violation;" became "School bus signs; overtaking and
            # passing school bus; violation; ..."): the old heading's words found in the new one also show it carried over
            basis[id(add)] = "printed and snapshot headings"
            return _headings_differ(old, after[0], words=True)
        if old and after and shown:
            # where only headings may show it, the old section's printed heading and the new one's first snapshot
            # (36-682: "Article application; exceptions", 2021 ch. 409, then "Vaccinations; enforcement prohibition")
            basis[id(add)] = "printed and snapshot headings"
            return _headings_differ(old, after[0], words=True)
        basis[id(add)] = "event order only"
        return not shown

    # the eras are found in the order of 0.1.0 (``_era_order``), and each keeps the same-date order above
    rank = {id(e): i for i, e in enumerate(result["events"])}
    # (``differs`` reads the history too, and the version repeals are marked in it, as the eras read them: their marks
    # in the new order are put back after)
    # a change that never took effect (its act waited on an amendment the voters rejected) neither parts the number nor
    # gives the earlier section's heading (1972 ch. 87's repeal and re-enactment of title 40, chapter 1): filed by its
    # year with the section that held the number then
    void = [e for e in result["events"] if e.get("condition_failed")]
    result["events"] = [e for e in result["events"] if not e.get("condition_failed")]
    result["events"] = sorted(result["events"], key=lambda e: (_era_order(e), read.get(id(e), len(read))))
    marks = {id(e): {k: e.pop(k) for k in ("version_only", "note", "_continued_by") if k in e} for e in result["events"]}
    _mark_version_repeals(con, result["events"], snaps, plainest=False)
    eras, cur = _reuse_eras(result["events"], differs)
    for e in result["events"]:
        for k in ("version_only", "note", "_continued_by"):
            e.pop(k, None)
        e.update(marks[id(e)])
    eras = [(sorted(era, key=lambda e: rank[id(e)]), add, ended) for era, add, ended in eras]
    cur = sorted(cur, key=lambda e: rank[id(e)])
    for v in void:
        segment = next((era for era, add, _ in eras if v["year"] < add["year"]), cur)
        segment.append(v)
        segment.sort(key=lambda e: rank[id(e)])
    # in the new order an era can open on the earlier section's removal by the act that adds the new one (2005 ch. 143
    # of 45-2601: sec. 6 repeals, sec. 7 adds): that removal ends the era before, as it did in 0.1.0
    segments = [era for era, _, _ in eras] + [cur]
    for k, (_, add, _) in enumerate(eras, start=1):
        at = next((i for i, e in enumerate(segments[k]) if e is add), None)
        moved = [
            e
            for e in segments[k][: at or 0]
            if e["action"] in _REMOVALS and (e["year"], e["chapter"]) == (add["year"], add["chapter"])
        ] + [
            # an amendment enacted before the add, dated after it (a delayed version: 2002 ch. 160 sec. 2 and 2003
            # ch. 188 sec. 18 of 36-342, in force 2006-07-01, after 2004 ch. 117 added the number again), amends the
            # earlier section
            e
            for e in segments[k]
            if e["action"] == "amend" and e is not add and e["year"] < add["year"]
        ]
        if moved:
            segments[k - 1].extend(moved)
            segments[k][:] = [e for e in segments[k] if all(e is not m for m in moved)]
        # a change cancelled before the add that begins this section (3-108: 1990 ch. 374's repeal from 2002, cancelled
        # by 1991 ch. 298, before 1998 ch. 241 added the number again) was of the section that held the number then,
        # in its place in that section's history
        for e in [e for e in segments[k] if e is not add and _cancelled_before(e, add)]:
            segments[k].remove(e)
            later = next((i for i, f in enumerate(segments[k - 1]) if rank[id(f)] > rank[id(e)]), len(segments[k - 1]))
            segments[k - 1].insert(later, e)
    cur = segments[-1]
    # a chapter or article repealed and enacted again by one act, nothing parting the section there: the repeal reads
    # before the act's add, the order the act gives them (21-301: Laws 1970, ch. 124, sec. 6 repeals, sec. 7 adds), in
    # the present section's history and in an earlier one's (10-123: Laws 1975, ch. 69, secs. 1 and 2)
    for seg in segments:
        for x in [e for e in seg if e.get("_reenacts")]:
            own_add = next(
                (i for i, e in enumerate(seg) if e["action"] == "add" and (e["year"], e["chapter"]) == (x["year"], x["chapter"])),
                None,
            )
            at = next(i for i, e in enumerate(seg) if e is x)
            if own_add is not None and own_add < at:
                seg.insert(own_add, seg.pop(at))
    result["events"] = cur  # all of them where nothing parts (a recodification's repeal aside: see _reuse_eras)
    if moved_after_eras is not None:
        _part_earlier_section(result, sec, moved_after_eras, caveats)
        cur = result["events"]
    if eras:
        result["snapshots"] = [s for s in snaps if s["compilation_year"] >= eras[-1][1]["year"]]
        earlier, start = [], None
        for era, add, ended in eras:
            earlier.append(
                {
                    "until": add["year"],
                    "events": era,
                    "snapshots": [
                        s
                        for s in snaps
                        if (start is None or s["compilation_year"] >= start) and s["compilation_year"] < add["year"]
                    ],
                    "reuse_shown_by": basis.get(id(add), "event order only"),
                    "note": f"Laws {add['year']}, ch. {add['chapter']} added {sec} again after it was "
                    f"{'repealed' if ended == 'repeal' else 'renumbered'}; "
                    f"these entries concern the earlier section.",
                }
            )
            start = add["year"]
        result["reused_number_eras"] = earlier
        # a version repeal of an earlier section is said of that section, not of this one (13-604's 2008 ch. 301)
        # one whose evidence of going on lies after its era is of the current section: no note (the re-add ends it)
        for e in versions:
            era = next((x for x in earlier if any(f is e for f in x["events"])), None)
            if era and _continued_outside(e, era):
                e.pop("version_only", None)
                e.pop("note", None)
        versions = [e for e in versions if "note" in e]
        for c in caveats:
            if c.get("code") == "multiple_versions":
                c["text"] = _versions_text(con, versions, earlier)
        caveats[:] = [c for c in caveats if c.get("code") != "multiple_versions" or c["text"]]
        caveats.append(
            caveat(
                "number_reused",
                f"{sec} was repealed or renumbered and later added again: the entries "
                f"under reused_number_eras concern other sections that held this number "
                f"(each era's reuse_shown_by says whether headings or only the order of events show it).",
                added_again=[f"Laws {a['year']}, ch. {a['chapter']}" for _, a, _ in eras],
            )
        )
    if not snaps and events:
        first = _first_compilation_year(con)
        caveats.append(
            caveat(
                "no_snapshot",
                f"No compiled text of {sec} is held"
                + (f" (compilations are captured from {first} on; the section is in none of them)" if first else "")
                + "; its history comes from the acts alone.",
            )
        )
    coverage = {
        "snapshot_years_for_section": sorted(set(years)),
        "title_completeness": _title_completeness(con, title),
        "acts_indexed": _acts_indexed(con),
        "sessions_without_acts": missing,
    }
    if lives := _repeal_outlived(
        con, result, [*rejected, *failed, *unmade, *(e for e, _ in unbilled)], coverage["title_completeness"]
    ):
        caveats.append(lives)
    _voter_protection(con, sec, result, caveats)
    _scheduled_repeal(con, sec, dt.date.today().isoformat(), result, caveats)
    _undate_conditional(con, sec, result)
    for e in _all_events(result):
        if e.get("_unsure_noted") and not e.get("condition_failed") and not e.get("never_took_effect"):
            e["uncertain"] = 1
    # a date the undating settled (a condition met, Council's or the act's date) leaves no event unsure: the general
    # caveat, said before, goes where none is left
    if not any(e.get("uncertain") and not e.get("condition_failed") for e in _all_events(result)):
        caveats[:] = [c for c in caveats if not (c["code"] == "effective_uncertain" and c["text"] == _NO_FIRM_DATE)]
    if unsettled := _repeal_on_unsettled_condition(con, sec, result):
        caveats.append(unsettled)
    _strip_private(result)  # the keys read while the history was built ("_continued_by"), wherever an event went
    return {"result": result, "coverage": coverage, "caveats": caveats}


def _strip_private(o, seen: set[int] | None = None) -> None:
    """Remove, in place, every dict key beginning with "_" anywhere in ``o``: a working mark, never part of an answer."""
    seen = set() if seen is None else seen
    if id(o) in seen:
        return
    seen.add(id(o))
    if isinstance(o, dict):
        for k in [k for k in o if isinstance(k, str) and k.startswith("_")]:
            del o[k]
        for v in o.values():
            _strip_private(v, seen)
    elif isinstance(o, (list, tuple)):
        for v in o:
            _strip_private(v, seen)


_DATED_ON_CONDITION = re.compile(
    r"(?:effective|operative|repealed|in\s+effect)\s+(?:on\s+(?:and\s+after\s+)?|from\s+and\s+after\s+|beginning\s+)"
    r"(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4}",
    re.I,
)


_BILL_CONDITION = re.compile(
    r"\b(House|Senate) Bill (\d{3,4})\b(?:,\s*([a-z-]+) legislature,\s*([a-z]+) (regular|special) session)?[^.;]{0,160}?"
    r"\b(does not become law|do not become law|(?:is|are) not enacted(?: into law)?|becomes? law|is enacted|are enacted)",
    re.I,
)
# a condition beside a bill's becoming law (bill_conditions._OTHER's kinds, without a filing, which the bill's becoming
# law answers)
_FURTHER_CONDITION = re.compile(
    r"following\s+conditions|federal|approv|appropriat|voter|vote\s+of|election|court|notif|receiv|monies|funding"
    r"|selection|certif",
    re.I,
)
_ORDINAL_WORDS = {
    w: n
    for n, w in enumerate(
        "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth "
        "fifteenth sixteenth seventeenth eighteenth nineteenth".split(),
        start=1,
    )
}
_TENS_WORDS = {"twentieth": 20, "thirtieth": 30, "fortieth": 40, "fiftieth": 50, "sixtieth": 60}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60}


def _ordinal(word: str) -> int | None:
    word = word.lower()
    if word in _ORDINAL_WORDS:
        return _ORDINAL_WORDS[word]
    if word in _TENS_WORDS:
        return _TENS_WORDS[word]
    tens, _, unit = word.partition("-")
    return _TENS[tens] + _ORDINAL_WORDS[unit] if tens in _TENS and unit in _ORDINAL_WORDS else None


def _bill_condition(con: sqlite3.Connection, e: dict) -> tuple[bool, str, str | None] | None:
    """A change on the condition that a bill of the act's own session becomes law, or does not ("does not become
    effective unless House Bill 2035, fifty-fifth legislature, first regular session ... becomes law"; "only if House
    Bill 2521 ... does not become law"), where the index holds whether it did: (met, the reason, the date in force where
    met: the later of the act's general date and the bill's own). None where no such bill is named or it is not found."""
    clause = e.get("clause") or ""
    found = list(_BILL_CONDITION.finditer(clause))
    # a sentence that names sections of this act conditions only those ("A. Section 36-2939, as amended by section 1 of
    # this act, becomes effective only if House Bill 2521 ... does not become law. B. ...": not sec. 2's version)
    own = rf"\b(?:section|sections|§§?)\s+(?:[\d, ]+(?:and|through)\s+)?{re.escape(str(e.get('act_section') or ''))}\b[^.]*?of this act"
    named = r"\b(?:section|sections|§§?)\s+[\d, ]+(?:(?:and|through)\s+\d+\s*)?(?:,\s*)?of this act"
    found = [
        f
        for f in found
        if not re.search(named, sentence := clause[clause.rfind(".", 0, f.start()) + 1 : f.end()], re.I)
        or (e.get("act_section") and re.search(own, sentence, re.I))
    ]
    if len(found) != 1 or not e.get("session_slug"):
        return None
    m = found[0]
    # the rest of the sentence after the bill: a further condition beside the bill's becoming law leaves the change
    # unsettled ("unless both senate bill 1261 ... is enacted into law and the final site selection is made before
    # January 1, 1990 to locate the proposed federal superconducting super collider in this state", 1988 ch. 312 sec. 20)
    end = re.search(r"\.(?:\s+[A-Z]|\s*$)", clause[m.end() :])
    rest = re.sub(r"\brelating\s+to\b[^,.]*", "", clause[m.end() : m.end() + end.start() if end else len(clause)])
    if _FURTHER_CONDITION.search(rest):
        return None
    if m[3]:  # the session named must be the act's own
        own = re.match(r"(\d+)\w*-legislature-(\d+)\w*-(regular|special)", e["session_slug"])
        if not own or (int(own[1]), int(own[2]), own[3]) != (_ordinal(m[3]), _ordinal(m[4]), m[5].lower()):
            return None
    bill = ("HB" if m[1].lower() == "house" else "SB") + m[2]
    row = con.execute(
        "SELECT a.id, a.year, a.chapter, a.effective_date, g.effective_date FROM acts a, acts g"
        " WHERE a.session_slug = ? AND REPLACE(a.bill, ' ', '') = ? AND a.kind = 'act' AND g.id = ?",
        (e["session_slug"], bill, e["act_id"]),
    ).fetchone()
    if not row:
        return None
    became = f"{m[1].capitalize()} Bill {m[2]} became law as Laws {row[1]}, ch. {row[2]}"
    if "not" in m[6].lower():
        if re.match(r"\s*,?\s*or\b", clause[m.end() :]):
            return None  # "is not enacted into law or is enacted into law but does not amend title 8, chapter 3" (1997 ch. 222)
        return False, became, None
    if not row[3]:  # the bill's act has no date of its own (1993 ch. 1 on HB 2003, ch. 3, itself conditional)
        return True, became, None
    dates = [d for d in (row[3], row[4]) if d]
    return True, became, max(dates)


_BRANCH = re.compile(
    r"\b([12])\.\s*From\s+and\s+after\s+([A-Z][a-z]+\.?\s+\d{1,2},?\s*\d{4}),?\s+if\s+the\s+amendments?\b[^.]{0,300}?"
    r"\b(?:is|are)\s+(not\s+)?approved\s+by\s+a\s+vote\s+of\s+the\s+people\s+at\s+the\s+(special|general)\s+election\s+"
    r"(?:conducted|held)\s+on\s+[A-Z][a-z]+\s+\d{1,2},\s*(\d{4})",
    re.I,
)


def _branch_condition(con: sqlite3.Connection, e: dict) -> tuple[str | None, str] | None:
    """A repeal on one of two dated branches, each on the voters' approval or rejection of the constitutional
    amendments put to one election (2017 ch. 76 sec. 19 of 35-319: "1. From and after August 6, 2016, if the amendments
    ... are not approved ... at the special election conducted on May 17, 2016. 2. From and after June 30, 2025, if
    [they] are approved"): the date of the branch the vote settles, with that reason, where every constitutional
    amendment the index holds for that election had the same outcome (2016 Special: Propositions 123 and 124, both
    approved); else no date, with the reason. None where the act's unit is not of this form."""
    row = con.execute(
        "SELECT body_z FROM act_units WHERE act_id = ? AND number = ?", (e.get("act_id"), str(e.get("act_section") or ""))
    ).fetchone()
    if not row or not row[0]:
        return None
    branches = list(_BRANCH.finditer(re.sub(r"\s+", " ", unz(row[0]))))
    if len(branches) != 2 or {b[3] is None for b in branches} != {True, False}:
        return None
    if len({(b[4].lower(), b[5]) for b in branches}) != 1:
        return None
    election = f"{branches[0][5]} {branches[0][4].title()}"
    votes = con.execute(
        "SELECT number, passed FROM ballot_measures WHERE election = ? AND kind LIKE 'constitutional amendment%'"
        " AND same_as IS NULL AND not_on_ballot IS NULL",
        (election,),
    ).fetchall()
    # the amendments the clause names, by article ("article X, section 7 ... and article XI": 2016's Proposition 123
    # alone, whose pamphlet title amends both; 124 amends article XXIX), where the pamphlet's titles say
    named = {a.upper() for a in re.findall(r"\barticle\s+([IVXL]+)\b", branches[0][0], re.I)}
    titles: dict[int, set[str]] = {}
    try:
        for number, title in con.execute(
            "SELECT number, official_title FROM pamphlet_measures WHERE election = ? AND language = 'en'", (election,)
        ):
            titles[number] = set(re.findall(r"\bARTICLE\s+([IVXL]+)\b", (title or "").upper()))
    except sqlite3.OperationalError as err:  # an index built before the pamphlets
        _schema_gap(err)
    if named and titles:
        votes = [v for v in votes if titles.get(v[0], set()) & named]
    outcomes = {p for _, p in votes}
    if not votes or len(outcomes) != 1 or None in outcomes:
        return (
            None,
            f"the act's two dated conditions wait on the {election} election's amendments, which the index does not settle",
        )
    passed = outcomes.pop() == 1
    b = next(b for b in branches if (b[3] is None) == passed)
    day = acts_mod.effective_day(f"from and after {b[2]}")
    nums = [str(n) for n in sorted(v[0] for v in votes)]
    props = f"Proposition {nums[0]}" if len(nums) == 1 else f"Propositions {', '.join(nums[:-1])} and {nums[-1]}"
    why = (
        f"the voters {'approved' if passed else 'rejected'} "
        + (
            f"the amendment{'s' if len(nums) > 1 else ''} the act names ({props}, {election} election)"
            if named and titles
            else f"every constitutional amendment of the {election} election ({props})"
        )
        + f": the act's condition {b[1]} applies"
    )
    return (day.isoformat() if day else None), why


def _clause_date(e: dict, sec: str) -> str | None:
    """The date an act's conditional effective-date clause prints for change ``e`` of ``sec`` ("effective from and after
    June 30, 1998 only if House Bill 2255 ... becomes law": 1998-07-01), unless the sentence excepts the section
    ("This act is effective from and after June 30, 2020, except section 28-4301 ... and section 41-3451 ... become
    effective on the date ...", 2019 ch. 252: the date is the rest of the act's)."""
    clause = e.get("clause") or ""
    m = _DATED_ON_CONDITION.search(clause)
    if not m or not (day := acts_mod.effective_day(m[0])):
        return None
    rest = re.split(r"\.\s+(?=[A-Z])", clause[m.end() :], maxsplit=1)[0]
    if (x := re.search(r"\bexcept\b", rest, re.I)) and (
        re.search(rf"(?<![\d.-]){re.escape(sec)}(?![\d-]|\.\d)", rest[x.end() :])
        or (
            e.get("act_section")
            and re.search(rf"\bsections?\s+(?:[\d, ]+and\s+)?{e['act_section']}\b[^.]*?of this act", rest[x.end() :])
        )
    ):
        return None
    return day.isoformat()


_NO_FIRM_DATE = "Some events have no firm effective date; their clause text is included."


def _all_events(result: dict) -> list[dict]:
    """A history's events, those of its earlier sections under the number too (the section renumbered away before
    another took the number, and the reused-number eras): every event the answer shows."""
    return [
        *(result.get("events") or []),
        *((result.get("earlier_section_with_this_number") or {}).get("events") or []),
        *(e for era in result.get("reused_number_eras") or [] for e in era.get("events") or []),
    ]


def _vote_words(m: dict) -> str:
    """The voters' result on a measure a condition waits on, in words."""
    return f"the voters {'approved' if m['passed'] else 'rejected'} Proposition {m['proposition']} ({m['election']})"


def _undate_conditional(con: sqlite3.Connection, sec: str, result: dict) -> None:
    """A change on a condition that has no date of its own is shown with none (``effective`` null; ``clause`` holds the
    condition), not with its act's general date: 2026 ch. 237 sec. 5 repeals 36-2979 et seq. three years after a
    federal approval, not on September 12, 2026. The history keeps its order, which puts such a change at that date.
    A clause that prints a date with its condition ("effective from and after June 30, 1998 only if House Bill 2255
    ...") gives that date. Otherwise, where something says the change took effect, the answer says so with its source
    (``effective_source``):
    Legislative Council's Table of Sections Affected listing it on the general date ("G", the act's date kept), as an
    emergency ("E", the date the act was signed) or on a date it prints; Council's "(Condition met)", and the voters'
    approval of the measure the condition waits on, as ``condition_met`` (no date: the index holds no in-force date for
    either)."""
    rows = {
        (act_id, str(act_section or ""), "renumber_in" if action == "renumber" and section != sec else action): section
        for act_id, act_section, action, section in con.execute(
            "SELECT act_id, act_section, action, section FROM act_sections WHERE eff_kind = 'conditional'"
            " AND eff_date IS NULL AND (section = ? OR (action = 'renumber' AND new_number = ?))",
            (sec, sec),
        )
    }
    events = list(result.get("events") or [])
    for era in result.get("reused_number_eras") or []:
        events += era.get("events") or []
    # a conditional repeal of the section's chapter or article with no date of its own, which the history gives the
    # section (49-1032: 2004 ch. 273 sec. 7 repeals title 49, chapter 6, articles 2 and 3 when a fund has received sixty
    # million dollars, not on the act's general date of August 25, 2004)
    for e in events:
        key = (e.get("act_id"), str(e.get("act_section") or ""), e.get("action"))
        if (
            e.get("effective_kind") == "conditional"
            and e.get("action") == "repeal"
            and key not in rows
            and con.execute(
                "SELECT 1 FROM act_sections WHERE act_id = ? AND COALESCE(act_section, '') = ? AND action = 'repeal'"
                " AND section IS NULL AND scope_title IS NOT NULL AND eff_kind = 'conditional' AND eff_date IS NULL",
                (key[0], key[1]),
            ).fetchone()
        ):
            rows[key] = sec
    if not rows:
        return
    council: dict = {}
    measure: dict = {}
    for e in events:
        key = (e.get("act_id"), str(e.get("act_section") or ""), e.get("action"))
        if e.get("effective_kind") != "conditional" or key not in rows or e.get("condition_failed"):
            continue  # a failed condition settles it: no date (data/review/conditions.md)
        act = e["act_id"]
        if key not in council:
            listed_rows = con.execute(
                "SELECT act_section, effective FROM council_sections WHERE act_id = ? AND section = ?", (act, rows[key])
            ).fetchall()
            # Council's row for this act section; else its rows for the section, where they agree (2006 ch. 308's
            # 38-881 is listed G and C with no act section: that says nothing)
            codes = {(c or "").strip() for n, c in listed_rows if str(n or "") == key[1] and key[1]}
            if not codes:
                codes = {(c or "").strip() for n, c in listed_rows if not n}
            council[key] = codes.pop() if len(codes) == 1 else ""
        bill = _bill_condition(con, e)
        if bill and not bill[0]:
            e["effective"], e["condition_failed"] = None, f"This change never took effect: {bill[1]}."
            e["uncertain"] = 0  # settled: it never took effect
            continue
        if branch := _branch_condition(con, e):
            # "is repealed: 1. From and after D1, if [the amendments] are not approved ... at the special election
            # conducted on May 17, 2016. 2. From and after D2, if [they] are approved ..." (2017 ch. 76 sec. 19)
            e["effective"], e["effective_source"] = branch
            if branch[0]:
                e["condition_met"], e["uncertain"] = branch[1], 0
            continue
        if day := _clause_date(e, sec):
            e["effective"] = day  # the act prints a date and a condition: the date, the condition in clause
            if bill:
                e["effective_source"] = "the act's own effective-date clause, whose condition was met"
                e["condition_met"] = bill[1]
                e["uncertain"] = 0  # the date printed, the condition met by an act the index holds
            else:
                e["effective_source"] = "the act's own effective-date clause, on a condition the index does not settle"
            continue
        if bill:
            e["effective"], e["effective_source"], e["condition_met"] = bill[2], bill[1], bill[1]
            e["uncertain"] = int(not bill[2])
            continue
        code = council[key]
        listed = f"Legislative Council's Table of Sections Affected: {code}"
        if act not in measure:
            measure[act] = _condition_measure(con, act)
        # the voters' approval of the measure the condition waits on settles it whatever date Council's table gives
        # (38-856: Laws 2016, ch. 2's repeal, listed G, waited on Proposition 124, approved): met, and the date firm
        voted = (
            measure[act]
            if measure[act] and measure[act]["passed"] and not e.get("condition_met") and not e.get("condition_failed")
            else None
        )
        if voted:
            e["condition_met"] = _vote_words(voted)
        met = bool(e.get("condition_met")) and not e.get("condition_failed")  # met by the vote, or already (a review row)
        if code.startswith("G"):
            e["effective_source"] = listed  # the act's general date, as the event already gives it
            if met:
                e["uncertain"] = 0
            continue
        if code.startswith("E"):
            signed = con.execute("SELECT signed_date FROM acts WHERE id = ?", (act,)).fetchone()
            e["effective"] = signed[0] if signed and signed[0] else None
            e["effective_source"] = listed
            if met:
                e["uncertain"] = int(not e["effective"])
            continue
        if m := re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{2})", code):
            e["effective"] = f"20{m[3]}-{int(m[1]):02d}-{int(m[2]):02d}"
            e["effective_source"] = listed
            if met:
                e["uncertain"] = 0
            continue
        e["effective"] = None
        if code == "(Condition met)":
            e["condition_met"] = "Legislative Council's Table of Sections Affected reports the condition met"
            continue
        if (m := measure[act]) and not e.get("condition_met") and not e.get("condition_failed"):
            e["condition_met" if m["passed"] else "condition_failed"] = _vote_words(m)


def _repeal_outlived(con: sqlite3.Connection, result: dict, void: list[dict], completeness: dict) -> dict | None:
    """The repealed_but_compiled caveat: the history's last change is a repeal, yet compilations after the repeal took
    effect hold the section (15-751: 2000 Proposition 203 repealed title 15, chapter 7, article 3.1 and enacted it anew,
    and the index holds the repeal, not the enactment). ``void`` are events that never took effect. Not raised when a
    compilation after the last that holds the section holds at least 90% of the title and lacks it: the repeal is borne
    out, and the compilations between held a page the repeal had not yet removed (1997's title 3, chapter 5)."""
    failed = _failed_measures(con)  # a measure the voters rejected repealed nothing (2010 Proposition 302)
    changes = [
        e
        for e in result["events"]
        if e["action"] != "mention"
        and all(e is not v for v in void)
        and (e["year"], str(e["chapter"])) not in failed
        and not e.get("version_only")  # a repeal of one version: the history's note says the section went on
        and not (e["action"] == "repeal" and e.get("effective_kind") == "conditional" and not e.get("condition_met"))
        # a delayed repeal a later act amended to a date not read: it may not have come yet (42-1009, 2030-01-01 until
        # Laws 2026, ch. 137)
        and not (e["action"] == "repeal" and "effective_last_read" in e)
    ]
    if not changes or changes[-1]["action"] != "repeal":
        return None
    last = changes[-1]
    since = int(str(last["effective"] or last["year"])[:4])
    later = sorted({s["compilation_year"] for s in result["snapshots"] if s["compilation_year"] > since})
    if not later or _repeal_confirmed(completeness, later[-1], later):
        return None
    span = str(later[0]) if len(later) == 1 else f"{later[0]}-{later[-1]}"
    return caveat(
        "repealed_but_compiled",
        f"The history's last change is a repeal ({_act_label(con, {'id': last['act_id'], **last})}), but the compilations of {span} hold the "
        "section, so it was enacted again (an act that repeals and re-enacts a section on one date lists the repeal "
        "last), a later act put the repeal off or cancelled it, or an enactment is missing from the history; the text "
        "served is the compilations'.",
    )


def _repeal_on_unsettled_condition(con: sqlite3.Connection, sec: str, result: dict) -> dict | None:
    """The effective_uncertain caveat, in words, where the history's last change is a repeal on a condition the index
    does not settle and the latest compilation still holds the section: what the condition was, that the index does
    not know whether it was met, and the compilations after the act that hold the section (5-810: 2002 ch. 288 repeals
    it from and after December 31, 2002 only if the voters ended the tourism and sports authority, and the 2003, 2004
    and 2026 compilations hold it). A section the latest compilation lacks is left to its history: the condition may
    have been met. A repeal the voters' approval, Council's table or a later act settles says so on its event
    instead."""
    changes = [e for e in result.get("events") or [] if e["action"] != "mention" and not e.get("condition_failed")]
    if not changes:
        return None
    last = changes[-1]
    if last["action"] != "repeal" or last.get("effective_kind") != "conditional" or last.get("condition_met"):
        return None
    try:
        top = con.execute("SELECT MAX(compilation_year) FROM section_versions").fetchone()[0]
        live = (
            top
            and con.execute(
                "SELECT 1 FROM section_versions WHERE section = ? AND compilation_year = ? LIMIT 1", (sec, top)
            ).fetchone()
        )
    except sqlite3.OperationalError as e:  # an index built before the table
        _schema_gap(e)
        return None
    if not live:
        return None
    label = _act_label(con, {"id": last.get("act_id"), **last})
    clause = re.sub(r"\s+", " ", str(last.get("clause") or last.get("condition") or "")).strip()
    if clause.startswith("Legislative Council"):
        # Council's table marks the change conditional ("C", "COND") and the history's event carries no words of the
        # condition, though the act's text may print it (2010 ch. 117 sec. 18; 2009 ch. 161 sec. 9; 2014 ch. 263 sec.
        # 27)
        said = (
            " Legislative Council's Table of Sections Affected lists the repeal as conditional; the history holds no"
            " words of the condition, and the act's text may print it."
        )
    elif clause:
        if not clause.endswith((".", '"', ")")) or re.search(r"(?:^|\s)\d+\.$", clause):  # "... the following: 1."
            clause += " ..."  # the clause as the index holds it, cut short
        said = f" The condition, as the act prints it: {clause}"
    else:
        said = " The act's text gives the condition."
    when, general = "", ""
    if day := last.get("effective"):
        own = con.execute("SELECT effective_date FROM acts WHERE id = ?", (last.get("act_id"),)).fetchone()
        if own and own[0] == day:  # the act's own date, which the condition may have put off
            general = f" The date shown, {_long_day(day)}, is the act's, not the condition's."
        else:  # a date the clause or Council's table gives (2018 ch. 225 sec. 11: August 1, 2023)
            when = f", from {_long_day(day)},"
    since = str(day or last["year"])
    # a compilation of the repeal's own year holds the section after a repeal on January 1 (5-810: 2003)
    later = sorted(
        {
            y
            for s in result.get("snapshots") or []
            if (y := s["compilation_year"]) > int(since[:4]) or (y == int(since[:4]) and since[4:] == "-01-01")
        }
    )
    held = ""
    if later:
        span = _and([str(y) for y in later]) if len(later) <= 4 else f"{len(later)} years from {later[0]} to {later[-1]}"
        held = f" The compilations of {span} still hold {sec}: the condition may not have been met."
    return caveat(
        "effective_uncertain",
        f"{label} repealed {sec} on a condition{when} and the index does not know whether the condition was met: it"
        f" cannot say the section was repealed.{general}{held}{said}",
        act={"id": last.get("act_id"), "year": last["year"], "chapter": last.get("chapter")},
    )


def _first_compilation_year(con: sqlite3.Connection) -> int | None:
    """The first year whose compilation holds any section's text (1997, a few hundred; most titles from 1999)."""
    try:
        row = con.execute("SELECT MIN(year) FROM compilations WHERE section_files > 0").fetchone()
    except sqlite3.OperationalError as e:  # an index built before the table
        _schema_gap(e)
        return None
    return row[0] if row else None


def _chapter_param(chapter) -> str:
    """A chapter as the acts table holds it: "130", "PROP-207", "HCR-2004"; the word typed before a number dropped
    ("ch. 130", "Chapter 130", "CHAPTER-130", "Ch 130")."""
    s = str(chapter).strip().upper()
    return re.sub(r"^(?:CHAPTER|CH)\b\.?[\s\-]*(?=\d)", "", s)


def _find_acts(con: sqlite3.Connection, year_or_slug, chapter=None, bill=None) -> list[sqlite3.Row]:
    s = str(year_or_slug)
    where: list[tuple[str, object]] = [("a.year = ?", int(s))] if s.isdigit() else [("a.session_slug = ?", s)]
    if chapter is not None:
        where.append(("a.chapter = ?", _chapter_param(chapter)))
    if bill:
        b = _bill_param(bill)
        res = _resolution_chapter(b)
        # a resolution is indexed by its number as its chapter ("HCR-2004"), or as a chapter's bill when the session
        # laws give it one ("CHAPTER 203 / HOUSE JOINT RESOLUTION 2001")
        where.append(("(a.bill = ? OR a.chapter = ?)", (b, res)) if res else ("a.bill = ?", b))
    # regular sessions first, then special sessions by number ("2nd" before "10th"), so "Laws 2018, ch. 1" is the
    # regular session's (the ambiguous caveat names the others)
    sql = (
        "SELECT a.* FROM acts a WHERE " + " AND ".join(w for w, _ in where) + " ORDER BY a.year,"
        " a.session_slug LIKE '%-special-session', CAST(SUBSTR(a.session_slug, INSTR(a.session_slug, 'legislature-') + 12) AS INTEGER),"
        " a.session_slug, a.kind, CAST(a.chapter AS INTEGER), a.chapter"
    )
    rows = con.execute(sql, [x for _, p in where for x in (p if isinstance(p, tuple) else (p,))]).fetchall()
    if bill and chapter is None:
        # a ballot measure printed in the volume after its election carries the bill that referred it, a measure of an
        # earlier session (PROP-304 of 1998, H.B. 2158, in 1999's volume): the same number in this session is another
        # bill (1999's H.B. 2158, on diabetes), so the measure is not this session's act of that bill
        def others_bill(r) -> bool:
            if r["kind"] != "measure":
                return False
            try:
                n, linked = con.execute(
                    "SELECT COUNT(*), COALESCE(SUM(act_id = ?), 0) FROM sponsors WHERE session_slug = ? AND measure = ?",
                    (r["id"], r["session_slug"], r["bill"]),
                ).fetchone()
            except sqlite3.OperationalError:
                return False
            return bool(n) and not linked

        rows = [r for r in rows if not others_bill(r)]
    return rows


def _measure_filed_next_year(con: sqlite3.Connection, year: int, chapter, bill) -> tuple[list[sqlite3.Row], dict | None]:
    """A ballot measure asked for under its election's year ("PROP-207" of 2020) that the index holds with the next
    year's volume, where the Session Laws print the measures of a November election: the rows and a caveat saying so,
    or ([], None). Not where the next year's measure of that number is of another election."""
    if chapter is None or not re.fullmatch(r"PROP-\d+", str(chapter).strip().upper()):
        return [], None
    rows = _find_acts(con, year + 1, str(chapter).strip().upper(), bill)
    number = int(str(chapter).strip().upper()[5:])
    rows = [
        r
        for r in rows
        if not (
            elections := [
                e or ""
                for (e,) in con.execute(
                    "SELECT election FROM ballot_measures WHERE session_slug = ? AND number = ?", (r["session_slug"], number)
                )
            ]
        )
        or any(e.startswith(str(year)) for e in elections)
    ]
    if not rows:
        return [], None
    return rows, caveat(
        "redirected",
        f"No {chapter} is held under {year}: Proposition {number} of the {year} election is filed under the {year + 1} "
        f"volume ({rows[0]['session_slug']}), where the Session Laws print a November election's measures; this is "
        "that act.",
    )


def _acts_not_held(con: sqlite3.Connection, year_or_slug) -> list[dict]:
    """The sessions a year (or a session) asks for that enacted laws, had convened by the build and have no acts
    held, each with the sessions table's note on why: a list of the year's acts is silent about them otherwise."""
    years = asked_years(con, year_or_slug) or []
    slugs = [s for y in years for s in _sessions_without_acts(con, y, y)]
    if not str(year_or_slug).strip().isdigit() and not re.fullmatch(r"\d{4}\s*-\s*\d{4}", str(year_or_slug).strip()):
        slugs = [s for s in slugs if s == str(year_or_slug).strip()]
    if not slugs:
        return []
    notes = dict(con.execute(f"SELECT slug, source_note FROM sessions WHERE slug IN ({','.join('?' * len(slugs))})", slugs))
    return [caveat("not_found", f"{s}: no acts are held for it" + (f" (the session's note: {notes[s]})" if notes.get(s) else "")
                   + "; its laws are not in this list or in any answer built on the acts.") for s in slugs]  # fmt: skip


def _unread(con: sqlite3.Connection, year_or_slug, chapter) -> str:
    """A chapter numbered between chapters the index holds was enacted: its pages were lost from the scan or not
    read (Laws 1977, ch. 25, a blank page)."""
    if not str(chapter or "").isdigit():
        return ""
    n, gaps = int(chapter), []
    for slug in {r["session_slug"] for r in _find_acts(con, year_or_slug, None, None)}:
        nums = [
            int(r[0])
            for r in con.execute("SELECT chapter FROM acts WHERE session_slug = ? AND kind = 'act'", (slug,))
            if str(r[0] or "").isdigit()
        ]
        if nums and min(nums) < n < max(nums):
            gaps.append(slug)
    if not gaps:
        return ""
    return (
        f" Chapter {n} falls between chapters the index holds for {', '.join(sorted(gaps))}, so it was enacted, but its"
        " pages are missing from the scanned volume or were not read; check another copy of the Session Laws."
    )


DOUBLE_LOAD_NOTE = "one appropriation the AFR shows twice"  # appropriations.Linker.DOUBLE_LOAD_NOTE begins so


def _act_appropriations(con: sqlite3.Connection, act_id: int, act_section=None, listed: int = 50) -> dict | None:
    """The AFR lines linked to an act (ADR 0013): how many, their totals, and the first `listed` of them."""
    try:
        sql = (
            "SELECT a.id AS line_id, a.fiscal_year, a.agency, a.division, a.name, a.code, l.column_name, l.amount, l.unit, l.confidence, l.basis,"
            " a.carry_in, a.supplemental, a.net, a.expended, a.lapsed, a.carry_out FROM appropriation_acts l JOIN appropriations a"
            " ON a.id = l.appropriation_id WHERE l.act_id = ?"
        )
        params: list = [act_id]
        if act_section is not None:
            sql += " AND l.unit = ?"
            params.append(str(act_section))
        rows = _rows(con, sql + " ORDER BY a.fiscal_year, l.amount DESC", params)
    except sqlite3.OperationalError as e:  # an index built before the tables
        _schema_gap(e)
        return None
    if not rows:
        return None
    # the AFR's double load: one appropriation shown twice, the receiving agency's line and a transfer line under
    # another agency (the Department of Transportation's "HURF TO DPS TRANSFER - DOUBLE LOAD"); the act's figure counts once
    for r in rows:
        if DOUBLE_LOAD_NOTE in (r.pop("basis") or ""):
            r["note"] = (
                "one appropriation the AFR shows twice: the receiving agency's line and this transfer line; counted once in"
                " appropriated_as_enacted"
            )
    # a line linked by both its general and capital amounts counts its spending once
    lines = {r["line_id"]: r for r in rows if "note" not in r}.values()
    totals = {"amount": sum(r["amount"] for r in rows if "note" not in r)} | {
        c: sum(r[c] or 0 for r in lines) for c in ("carry_in", "supplemental", "net", "expended", "lapsed", "carry_out")
    }
    return {"lines": len(rows), "fiscal_years": sorted({r["fiscal_year"] for r in rows}),
            # what the act printed, then the report's year: the mid-year supplementals, reversions and transfers
            # (net of each other) and earlier years' authority carried in make the net, which is what was spent,
            # lapsed or carried out; the act's amount less spending is not "unspent" money
            "totals": {"appropriated_as_enacted": totals["amount"], "carried_in": totals["carry_in"],
                       "mid_year_changes": totals["supplemental"], "net_after_changes": totals["net"],
                       "expended": totals["expended"], "lapsed": totals["lapsed"], "carry_out": totals["carry_out"],
                       "note": "net_after_changes = expended + lapsed + carry_out; appropriated_as_enacted is the "
                               "act's own figure, before mid_year_changes and carried_in"},
            "listed": rows[:listed]}  # fmt: skip


_SUMMARY_DATE = re.compile(r"^\s*([A-Z][a-z]+)\s+(\d{1,2}),?\s+(\d{4})\s*\.?\s*$")


def _summary_dates_differ(con: sqlite3.Connection, act: dict, summaries: list[dict]) -> str | None:
    """A staff summary whose effective date (where it is a date alone) is none of the act's: its own date or a section's,
    each the first day in force ("from and after December 31, 2024" is held as January 1, 2025). Laws 2023 ch. 204: the
    House's summary says July 1, 2024; the act's sections take effect January 1, 2025. The dates are kept. A summary
    that gives the day the act prints after "from and after" (1986 ch. 410's Senate summary, "December 31, 1986")
    quotes the act and agrees with it."""
    from azlex_tools.session_laws.acts import effective_day, parse_date

    held = {act.get("effective_date")} | {
        r[0] for r in con.execute("SELECT DISTINCT eff_date FROM act_sections WHERE act_id = ?", (act["id"],))
    }
    held = {d for d in held if d and re.fullmatch(r"\d{4}-\d\d-\d\d", d)}
    if not held:
        return None
    clauses = {act.get("effective_clause")} | {
        r[0] for r in con.execute("SELECT DISTINCT eff_clause FROM act_sections WHERE act_id = ?", (act["id"],))
    }
    printed = {
        p.isoformat()
        for c in clauses
        if c and (p := parse_date(c)) and (e := effective_day(c)) and e != p and e.isoformat() in held
    }
    said = []
    for s in summaries:
        m = _SUMMARY_DATE.match(s.get("effective") or "")
        if not m:
            continue
        try:
            day = dt.datetime.strptime(f"{m[1]} {m[2]} {m[3]}", "%B %d %Y").date()
        except ValueError:
            continue
        if day.isoformat() not in held | printed:
            said.append(f"the {(s.get('chamber') or 'staff').capitalize()}'s summary gives {day:%B} {day.day}, {day.year}")
    if not said:
        return None
    acts = [f"{d:%B} {d.day}, {d.year}" for d in sorted(dt.date.fromisoformat(x) for x in held)]
    return (
        f"The staff summaries disagree with the act on when it takes effect: {'; '.join(said)}, but the act gives "
        f"{', '.join(acts[:-1]) + ' and ' + acts[-1] if len(acts) > 1 else acts[0]}. The act's own dates are given; "
        "read its effective date clauses before relying on either."
    )


def _long_day(iso: str) -> str:
    """ "1949-03-18" -> "March 18, 1949"; a value that is no ISO day as it is."""
    try:
        d = dt.date.fromisoformat(iso)
    except (TypeError, ValueError):
        return str(iso)
    return f"{d:%B} {d.day}, {d.year}"


def _act_id_ignores(act: dict, year_or_slug, chapter, bill) -> dict | None:
    """What get_act says where ``act_id`` names an act and the year, chapter or bill given with it name another
    (get_act(year_or_slug=2023, chapter="130", act_id=7)): the act id decides, and the argument_ignored caveat names the
    others (``ignored``, as for an argument the tool does not take); None where they agree or none is given."""
    off = []
    if year_or_slug is not None:
        given = str(year_or_slug).strip()
        if given not in (str(act.get("year")), act.get("session_slug")):
            off.append(("year_or_slug", f"year_or_slug={given}"))
    if chapter is not None and str(chapter).strip().upper() != str(act.get("chapter") or "").upper():
        off.append(("chapter", f"chapter={chapter}"))
    if bill is not None and re.sub(r"[\s.-]", "", str(bill)).upper() != re.sub(r"[\s.-]", "", str(act.get("bill") or "")).upper():
        off.append(("bill", f"bill={bill}"))
    if not off:
        return None
    text = (
        f"act_id {act.get('id')} names Laws {act.get('year')}, ch. {act.get('chapter')}; the {', '.join(s for _, s in off)}"
        " given with it name another act and were not used. Leave out act_id to find the act by year and chapter or bill."
    )
    return caveat("argument_ignored", text, ignored=[a for a, _ in off])


@_with_enactment_requirements
def get_act(
    con: sqlite3.Connection,
    year_or_slug=None,
    chapter=None,
    bill=None,
    include_text: bool = False,
    act_section: str | None = None,
    max_chars: int = DEFAULT_MAX_CHARS,
    offset: int = 0,
    lists: bool = True,
    act_id: int | None = None,
) -> dict:
    """One act (see the tool's description). ``lists=False`` gives its header facts and counts without the units,
    changes, summaries, later amendments and item vetoes listed (the 1980 Groundwater Management Act's lists are
    ~140k characters). ``act_id`` (the id other tools' rows carry: a vote's, a bill's) names the act alone."""
    offset = max(int(offset or 0), 0)
    chapter = None if chapter is None else str(chapter)  # chapter=130 as a number: the chapter "130"
    ignored = None
    if act_id is not None:
        rows = con.execute("SELECT * FROM acts WHERE id = ?", (int(act_id),)).fetchall()
        if not rows:
            return {"result": None, "coverage": {}, "caveats": [caveat("not_found", f"No act with id {act_id}.")]}
        ignored = _act_id_ignores(dict(rows[0]), year_or_slug, chapter, bill)
        year_or_slug, chapter, bill = rows[0]["session_slug"], rows[0]["chapter"], None
    elif year_or_slug is None:
        return {"result": None, "coverage": {}, "caveats": [caveat(
            "not_found", "Give a year or session (with a chapter or bill), or an act id.")]}  # fmt: skip
    else:
        rows = _find_acts(con, year_or_slug, chapter, bill)
    filed_next = None
    if not rows and act_id is None and str(year_or_slug).strip().isdigit():
        rows, filed_next = _measure_filed_next_year(con, int(str(year_or_slug).strip()), chapter, bill)
    if (
        act_id is None
        and chapter
        and re.fullmatch(r"[HS][JC][RM]-\d+", str(chapter).upper())
        and all(not r["units_total"] for r in rows)
    ):
        # a resolution the session laws give a chapter ("CHAPTER 203 / HOUSE JOINT RESOLUTION 2001") is that chapter
        held = str(chapter).upper().replace("-", "")
        rows = [r for r in _find_acts(con, year_or_slug, None, None) if r["bill"] == held] or rows
    if not rows:
        vetoed = _vetoes_of(con, year_or_slug, bill) if bill else []
        if vetoed:
            return {
                "result": {"vetoed": vetoed},
                "coverage": {},
                "caveats": [
                    caveat(
                        "not_found",
                        f"{_bill_param(bill or '')} has no chapter in {year_or_slug}: the governor "
                        "vetoed it (the result lists the veto). Call get_vetoes for the letter's text.",
                    )
                ],
            }
        return {
            "result": None,
            "coverage": {},
            "caveats": [
                caveat(
                    "not_found", f"No act for {year_or_slug} chapter={chapter} bill={bill}." + _unread(con, year_or_slug, chapter)
                ),
                *(_acts_not_held(con, year_or_slug) if year_or_slug is not None else []),
            ],
        }
    if len(rows) > 1 and chapter is None and bill is None:
        page = rows[offset : offset + 200]
        listing = [
            {
                "id": r["id"],
                "session_slug": r["session_slug"],
                "kind": r["kind"],
                "chapter": r["chapter"],
                "bill": r["bill"],
                "subject": act_subject(r["title_text"]),
                "title_text": (r["title_text"] or "")[:200],
            }
            for r in page
        ]
        more = len(rows) > offset + len(page)
        return {
            "result": {"acts": listing, "count": len(rows), "offset": offset},
            "coverage": {},
            "caveats": (
                [
                    caveat(
                        "truncated",
                        f"Listing {offset + 1}-{offset + len(page)} of {len(rows)}; pass offset={offset + len(page)} "
                        "for the next, or chapter= or bill= for one act.",
                    )
                ]
                if more
                else []
            )
            + (_acts_not_held(con, year_or_slug) if year_or_slug is not None else []),
        }
    act = dict(rows[0])
    others = sorted({r["session_slug"] for r in rows[1:]} - {act["session_slug"]})
    units = _rows(
        con, "SELECT id, number, kind, heading, page_first, chars, path FROM act_units WHERE act_id = ? ORDER BY id", (act["id"],)
    )
    applies = ", s.applies_from" if _has_column(con, "act_sections", "applies_from") else ""
    changes = _rows(
        con,
        "SELECT s.act_section, s.action, s.section, s.new_number, s.scope_title, s.scope_chapter, s.scope_article,"
        f" s.basis, s.target_kind, s.confidence, s.eff_kind, s.eff_date, s.eff_clause, s.eff_uncertain{applies}, s.target_year,"
        " s.target_session, s.target_chapter, s.target_section, s.target_act_id, t.session_slug AS target_session_slug"
        " FROM act_sections s LEFT JOIN acts t ON t.id = s.target_act_id WHERE s.act_id = ? ORDER BY s.id",
        (act["id"],),
    )
    _unset_applies_from(changes)  # a change's own retroactive date, where it has one; the act's is the act's applies_from
    if act.get("applies_from") and not act.get("effective_clause"):  # the act's date beside the act's own sentence
        if got := _act_applies_clause(con, act["id"], act["applies_from"]):
            act["applies_from_clause"] = got
    for c in changes:  # the session-law fields only where the change is to a session law
        if c["target_kind"] != "session_law":
            for k in ("target_year", "target_session", "target_chapter", "target_section", "target_act_id",
                      "target_session_slug"):  # fmt: skip
                c.pop(k, None)
    # later acts that amended or repealed this one ("Laws 2000, chapter 404, section 12 is amended")
    amended_by = _rows(
        con,
        "SELECT s.target_section AS act_section, s.action, a.id AS act_id, a.session_slug, a.year, a.chapter,"
        " s.act_section AS by_section, s.confidence FROM act_sections s JOIN acts a ON a.id = s.act_id"
        " WHERE s.target_act_id = ? ORDER BY a.year, a.id, s.id",
        (act["id"],),
    )
    chaptered = not act["node_id"] and "/session-laws-chaptered-azleg/" in (act["path"] or "")
    caveats = [
        caveat(
            "chaptered_version",
            "Text is the chaptered version on azleg.gov (or its Wayback capture): no "
            "Session Laws volume is printed yet for this session.",
        )
        if chaptered
        else caveat("ocr_text", "Text is OCR of the printed Session Laws; see the page files for provenance per page.")
    ]
    if others:  # "1990 chapter 7" is ch. 7 of the regular session and of the 3rd special session
        caveats.append(
            caveat(
                "ambiguous",
                f"{len(others)} other session(s) of {act['year']} also match: {', '.join(others)}. "
                f"This is {act['session_slug']}; pass that session's slug for another one.",
            )
        )
    settled = (
        act["effective_kind"] == "conditional"
        and act["effective_date"]
        and (act["effective_note"] or "").startswith("In force ")  # conditions.py's note: the day the condition was met
    )
    caveats += _amended_late(act.get("effective_note"))
    if settled:
        # a condition settled by the measure it waited on (data/review/conditions.md): the date is the day it was met
        caveats.append(caveat("condition_settled", f"The act waited on a condition, now met. {act['effective_note']}"))
    elif act["effective_uncertain"]:
        caveats.append(
            caveat(
                "effective_uncertain",
                f"The act's effective date could not be fixed: it {act['effective_note'][0].lower()}{act['effective_note'][1:]}"
                if act["effective_kind"] == "proclamation" and act["effective_note"]
                # a measure or referred resolution whose result the index does not hold: its note says so
                else f"The act's effective date could not be fixed: {act['effective_note']}"
                if act["effective_kind"] in (None, "general") and act["effective_note"]
                else "The act's effective date could not be fixed; see effective_clause.",
            )
        )
    if act.get("over_veto"):  # never signed: the Legislature overrode the Governor's veto
        when = f" on {_long_day(act['overridden_date'])}" if act.get("overridden_date") else ""
        vetoed = f" (he disapproved it on {_long_day(act['vetoed_date'])})" if act.get("vetoed_date") else ""
        caveats.append(
            caveat("over_veto", f"The act was passed over the Governor's veto{when}; the Governor did not sign it{vetoed}.")
        )
    if GENERAL_APPROPRIATION_NOTE in (act.get("effective_note") or ""):  # index.note_general_appropriations
        caveats.append(caveat("general_appropriation", GENERAL_APPROPRIATION_NOTE))
    if act.get("signed_note"):  # an approval date that cannot be right as printed, no record giving another
        caveats.append(caveat("signed_uncertain", act["signed_note"]))
    if text := _emergency_disputed(con, act["id"]):
        general = con.execute("SELECT general_effective_date FROM sessions WHERE slug = ?", (act["session_slug"],)).fetchone()
        caveats.append(caveat("emergency_disputed", text, general_effective_date=general[0] if general else None))
    if act["units_total"] and act["units_classified"] < act["units_total"]:
        caveats.append(
            caveat(
                "parser_recall",
                f"{act['units_total'] - act['units_classified']} of {act['units_total']} units were not classified.",
            )
        )
    if act["chapter_inferred"]:
        caveats.append(
            caveat("parser_recall", "The chapter number was inferred from the sequence; the printed heading was lost.")
        )
    result = {k: v for k, v in act.items()}
    result["subject"] = act_subject(act["title_text"])
    vol = _volume(con, node_id=act["node_id"]) or (
        {"source_url": act["source_url"], "year": act["year"]} if act["source_url"] else None
    )
    result["citation"] = (
        citations.chaptered(_act_label(con, act), act["source_url"])
        if chaptered
        else citations.act(_act_label(con, act), vol, act["page_first"], act["page_last"])
    )
    if act_section is not None:  # one unit asked for: its own entry and changes, not the whole act's
        held = [u["number"] for u in units]
        units = [u for u in units if u["number"] == str(act_section)]
        changes = [c for c in changes if c["act_section"] == str(act_section)]
        if not units:  # not empty text with nothing said: a statement about the index, not the act (2016 ch. 372)
            this = {"resolution": "this resolution", "measure": "this measure"}.get(act["kind"], "this act")
            text = (f"The index holds no section {act_section} of {this}; its sections: "
                    f"{', '.join(str(h) for h in held[:40])}{f' and {len(held) - 40} more' if len(held) > 40 else ''}.")  # fmt: skip
            nums = [int(h) for h in held if str(h).isdigit()]
            if str(act_section).isdigit() and any(n < int(act_section) for n in nums) and any(n > int(act_section) for n in nums):
                text += (
                    f" Section {act_section} falls between sections the index holds, so it may be on a page the split left"
                    " out or misread, and the act's changes may still hold its change without a section number."
                    if act["kind"] == "act"
                    # a measure's or resolution's units can carry the numbers of the sections it amends (1976 SCR 1009)
                    else " The numbers of a measure's or resolution's units can be those of the constitution's or"
                    " statute's sections it amends, so a number between them need not be missing."
                )
            caveats.append(caveat("not_found", text))
    result["units_count"], result["changes_count"] = len(units), len(changes)
    total_chars = sum(u["chars"] or 0 for u in units)
    changes_by_action = dict(collections.Counter(c["action"] for c in changes))
    # nothing is listed without the lists, so the caveat that only the first of each are listed does not apply
    if lists and (len(units) > MAX_LISTED or len(changes) > MAX_LISTED):  # 1985 ch. 190: 261 units, 1,260 changes, ~480 KB
        caveats.append(
            caveat(
                "truncated",
                f"The act has {len(units)} units and {len(changes)} changes; the first {MAX_LISTED} "
                "of each are listed. Pass act_section= for one unit's changes, or use get_section_history "
                "for a section.",
            )
        )
        units, changes = units[:MAX_LISTED], changes[:MAX_LISTED]
    if act_section is not None:
        amended_by = [c for c in amended_by if c["act_section"] in (str(act_section), None)]
    result["units"] = units
    result["changes"] = changes
    try:  # act sections the Governor item-vetoed: printed in the act, never law, so not among `changes`
        vetoed_items = _rows(
            con,
            "SELECT act_section, action, section, basis FROM item_vetoes WHERE act_id = ? ORDER BY CAST(act_section AS INTEGER), id",
            (act["id"],),
        )
    except sqlite3.OperationalError as e:  # an index built before the table
        _schema_gap(e)
        vetoed_items = []
    if act_section is not None:
        vetoed_items = [v for v in vetoed_items if v["act_section"] == str(act_section)]
    if vetoed_items:
        result["item_vetoed"] = vetoed_items
        caveats.append(
            caveat(
                "item_veto",
                f"The Governor item-vetoed {len({v['act_section'] for v in vetoed_items})} of this act's sections "
                "(listed as item-vetoed): what they printed never became law and is not among the act's changes. Only "
                "sections "
                "checked so far are listed; call get_vetoes for the letter.",
            )
        )
    result["amended_by"] = amended_by[:MAX_LISTED]
    # each chamber's staff summary (Summary of Legislation): staff's words, not the act's; ``matched_by`` says how the
    # entry was put on this act ("chapter", "bill", "bill, confirmed": 1973-81 entries name only their bill)
    cols = "chamber, title, text, effective, page, source_url"
    try:
        result["summaries"] = _rows(
            con, f"SELECT {cols}, matched_by FROM act_summaries WHERE act_id = ? ORDER BY chamber", (act["id"],)
        )
    except sqlite3.OperationalError:  # an index built before matched_by, or before the table
        try:
            result["summaries"] = _rows(con, f"SELECT {cols} FROM act_summaries WHERE act_id = ? ORDER BY chamber", (act["id"],))
        except sqlite3.OperationalError as e:
            _schema_gap(e)
            result["summaries"] = []
    if said := _summary_dates_differ(con, act, result["summaries"]):
        caveats.append(caveat("effective_uncertain", said))
    if money := _act_appropriations(con, act["id"], act_section):
        result["appropriations"] = money
        caveats.append(caveat("budgetary_basis", "The act's appropriations are the AFR's lines (Legal Budgetary Basis): what "
                              "the act's sections appropriated, then spent, lapsed and carried out that fiscal year."))  # fmt: skip
        caveats.append(caveat("appropriation_link", "An AFR line is linked to this act only where one of its sections "
                              "prints the line's amount and names the agency; get_appropriations(act_id=) lists them in full."))  # fmt: skip
    if act["kind"] == "act" and (ref := _referred(con, act["id"])):
        result["referred_as"] = ref
        if ref["passed"] is False:
            caveats.append(
                caveat(
                    "referendum_rejected",
                    f"This act was referred to the voters and rejected {_at_election(ref['election'])} "
                    f"(Proposition {ref['proposition']}, {ref['yes']:,} yes to {ref['no']:,} no): it never took effect."
                    if ref["yes"] is not None and ref["no"] is not None
                    else f"This act was referred to the voters and rejected {_at_election(ref['election'])} "
                    f"(Proposition {ref['proposition']}): it never took effect.",
                )
            )
    if act["kind"] == "measure" and act.get("effective_kind") == "rejected":  # an initiative the voters rejected
        note = act.get("effective_note") or ""
        caveats.append(
            caveat(
                "referendum_rejected",
                f"This measure was {note[0].lower()}{note[1:]}"
                if note.startswith("Rejected by the voters")
                else "This measure was put to the voters and rejected: it never took effect.",
            )
        )
    if act["kind"] == "resolution":
        result["referred_as"] = _referred(con, act["id"])
        if act.get("reprint_of"):
            orig = con.execute("SELECT * FROM acts WHERE id = ?", (act["reprint_of"],)).fetchone()
            result["reprint"] = {k: orig[k] for k in ("session_slug", "year", "chapter", "bill", "kind")}
            caveats.append(
                caveat(
                    "reprint",
                    f"This is the volume's reprint of {_act_label(con, dict(orig))}, printed with the "
                    "election results; its changes are listed under the original only.",
                    act_id=act["reprint_of"],
                )
            )
    if include_text or act_section is not None:
        if act_section is not None:
            blobs = con.execute(
                "SELECT body_z FROM act_units WHERE act_id = ? AND number = ? ORDER BY id", (act["id"], str(act_section))
            ).fetchall()
        else:
            blobs = con.execute("SELECT body_z FROM act_units WHERE act_id = ? ORDER BY id", (act["id"],)).fetchall()
        full = "\n\n".join(unz(b[0]) for b in blobs)
        text, truncated = _truncate(full, max_chars, offset)
        result["text"] = text
        result["text_offset"], result["text_total_chars"] = max(int(offset or 0), 0), len(full)
        if has_struck(text):
            caveats.append(
                caveat(
                    "struck_text",
                    "Text in ~~double tildes~~ is wording the bill struck from the statute, "
                    "kept in place; it is rough OCR of struck-through print. The PDF page or the earlier "
                    "statute snapshot is the exact source.",
                )
            )
        if has_added(text):
            caveats.append(
                caveat(
                    "added_text",
                    "Text in ++double pluses++ is wording the bill added, found from the "
                    "underline the volume prints under additions (1978-82 and 1990-95). The words are "
                    "part of the act; the marks are a detector's reading and can miss a short addition. "
                    "They are given only in sections that amend a statute; elsewhere (an appropriation "
                    "table, a new act) added wording is not marked. The PDF page is the exact source.",
                )
            )
        if truncated:
            caveats.append(
                caveat(
                    "truncated",
                    f"Text continues; call again with offset={max(offset, 0) + (max_chars if max_chars and max_chars > 0 else DEFAULT_MAX_CHARS)}.",
                )
            )
    else:
        result["text"] = None
        result["text_total_chars"] = total_chars
    sess = con.execute("SELECT * FROM sessions WHERE slug = ?", (act["session_slug"],)).fetchone()
    coverage = {"session": _session_row(sess) if sess else {"slug": act["session_slug"]}, "acts_indexed": _acts_indexed(con)}
    if not lists:  # the header facts and counts only
        result["changes_by_action"] = changes_by_action
        del result["units"], result["changes"]  # units_count and changes_count are already given
        result["amended_by_count"] = len(amended_by)
        del result["amended_by"]
        result["summaries_count"] = len(result.pop("summaries"))
        if "item_vetoed" in result:
            result["item_vetoed_count"] = len(result.pop("item_vetoed"))
        if "appropriations" in result:
            result["appropriations"].pop("listed", None)
        coverage["filtered"] = {
            "lists": "left out: the units, changes, summaries, later amendments and item vetoes are counted, not listed"
        }
    if filed_next:
        caveats.insert(0, filed_next)
    if ignored:
        caveats.insert(0, ignored)
    return {"result": result, "coverage": coverage, "caveats": caveats}


def _fts_query(q: str) -> str:
    q = q.strip()
    # FTS syntax only where the caller plainly wrote it: quotes, a prefix star, or an operator; a colon or a
    # parenthesis alone is the query's text ("Laws 2023 (chapter 130)" errored)
    if re.search(r'["*]|\b(?:AND|OR|NOT|NEAR)\b', q):
        # the caller wrote FTS syntax; a section number outside quotes is still one term ("42-3371", not 42 minus a
        # column named 3371)
        parts = re.split(r'("[^"]*")', q)
        return "".join(x if x.startswith('"') else re.sub(r'(?<![\w"])(\w+(?:[-.]\w+)+)(?![\w"])', r'"\1"', x) for x in parts)
    # each word once, and at most 16: "water water water ..." is one term, not fifty
    toks = list({t.lower(): t for t in re.findall(r"[\w\-.]+", q)}.values())[:16]
    return " ".join(f'"{tok}"' for tok in toks) or '""'


def _bill_terms(q: str) -> tuple[list[str], list[str]]:
    """A bill search's terms, (three letters or more, shorter): a term of one or two letters matches nearly every title
    and scans them all (16 s for "a"), so it only narrows what the longer terms found, as a whole word ("tax EV")."""
    terms = [t.lower() for t in (re.findall(r'"([^"]+)"', q) or q.split()) if t.upper() not in ("AND", "OR", "NOT")]
    return [t for t in terms if len(t) >= 3], [t for t in terms if len(t) < 3]


# a title's words set off by spaces, for a whole-word match of a short term
_TITLE_WORDS = "(' ' || LOWER(REPLACE(REPLACE(REPLACE(REPLACE(title, ',', ' '), ';', ' '), '.', ' '), '-', ' ')) || ' ') LIKE ?"


def _like_text(term: str) -> str:
    """A term as LIKE text: its "%" and "_" (and the escape itself) literal, not wildcards ("tax _" matched 20 bills)."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _like(column: str, term: str) -> str:
    """``column LIKE ?`` for a term, with an ESCAPE clause only where the term holds a wildcard character: the trigram
    index answers a LIKE with no ESCAPE (0.03 s) and scans with one."""
    return f"{column} LIKE ?" + (" ESCAPE '\\'" if re.search(r"[%_\\]", term) else "")


def _word_start(text: str | None, term: str) -> bool:
    return bool(text) and re.search(r"(?<![a-z0-9])" + re.escape(term.lower()), text.lower()) is not None


def _search_bills(
    con: sqlite3.Connection, q: str, year_from, year_to, limit: int, offset: int = 0, count: list | None = None
) -> list[dict]:
    """Bills whose titles hold every term: the short titles of the versions azleg.gov posted (1997 on), of the staff's
    fact sheets (1997-2006) and of the chambers' sponsor lists (2007 on), passed or not, newest first; each with the act it became where it became law."""
    terms, short = _bill_terms(q)
    if not terms:
        if count is not None:
            count.append(0)
        return []
    words = _TITLE_WORDS.removesuffix(" LIKE ?")
    like = " AND ".join([_like("LOWER(title)", t) for t in terms] + [_like(words, t) for t in short])
    params: list = [f"%{_like_text(t)}%" for t in terms] + [f"% {_like_text(t)} %" for t in short]
    years = ""
    if year_from:
        years += " AND year >= ?"
    if year_to:
        years += " AND year <= ?"
    yparams = [y for y in (year_from, year_to) if y]
    # each term at the start of a word: "rental" is no match for "parental", while "tax" still finds "taxation"
    con.create_function("word_start", 2, _word_start, deterministic=True)
    starts = "".join(" AND word_start(title, ?)" for _ in terms)
    like += starts
    params += list(terms)
    if _has_table(con, "fts_bill_titles"):
        # the trigram index answers the same LIKE '%term%' without scanning the three tables
        tlike = " AND ".join([_like("title", t) for t in terms] + [_like(words, t) for t in short]) + starts
        head = f"WITH t AS MATERIALIZED (SELECT session_slug, year, bill, title, act_id, src FROM fts_bill_titles WHERE {tlike}{years})"
        reps = 1
    else:  # an index built before the table
        head = (
            "WITH t AS (SELECT session_slug, year, bill, title, act_id, 'version' AS src FROM bill_versions"
            f" WHERE title IS NOT NULL AND {like}{years}"
            " UNION ALL SELECT session_slug, year, bill, title, act_id, 'fact sheet' FROM bill_summaries"
            f" WHERE title IS NOT NULL AND {like}{years}"
            " UNION ALL SELECT DISTINCT session_slug, year, measure, title, act_id, 'sponsor list' FROM sponsors"
            f" WHERE title IS NOT NULL AND title <> '' AND {like}{years})"
        )
        reps = 3
    sql = head + (
        " SELECT t.session_slug, t.year, t.bill, MAX(t.title) AS title, a.id AS act_id,"
        " GROUP_CONCAT(DISTINCT t.src) AS found_in, a.kind AS act_kind, a.chapter, a.signed_date,"
        # the governor's veto of the whole bill (a line-item veto leaves the act standing, so it does not count here)
        " EXISTS (SELECT 1 FROM vetoes v WHERE v.session_slug = t.session_slug AND v.bill = t.bill"
        " AND NOT COALESCE(v.line_item, 0)) AS vetoed,"
        " (SELECT v.date FROM vetoes v WHERE v.session_slug = t.session_slug AND v.bill = t.bill"
        " AND NOT COALESCE(v.line_item, 0) ORDER BY v.id LIMIT 1) AS veto_date"
        " FROM t LEFT JOIN acts a ON a.id = COALESCE((SELECT MAX(act_id) FROM t t2 WHERE t2.session_slug = t.session_slug"
        " AND t2.bill = t.bill), (SELECT MIN(id) FROM acts x WHERE x.session_slug = t.session_slug AND x.bill = t.bill))"
        " GROUP BY t.session_slug, t.bill ORDER BY t.year DESC, t.session_slug DESC, t.bill LIMIT ? OFFSET ?"
    )
    rows = _rows(con, sql, [*params, *yparams] * reps + [limit, max(0, int(offset or 0))])
    for r in rows:
        r["vetoed"] = bool(r["vetoed"])
    if count is not None:  # every bill matching, for "the 50 newest of 312"
        head = sql.split(" SELECT t.session_slug", 1)[0]
        count.append(con.execute(head + " SELECT COUNT(*) FROM (SELECT 1 FROM t GROUP BY session_slug, bill)",
                                 [*params, *yparams] * reps).fetchone()[0])  # fmt: skip
    return rows


def _search_all(con: sqlite3.Connection, q: str, kind: str, year_from, year_to, limit: int, offset: int = 0) -> dict:
    out: dict = {"sections": [], "acts": [], "messages": [], "bills": []}
    if kind in ("bills", "all"):
        try:
            n: list = []
            out["bills"] = _search_bills(con, q, year_from, year_to, limit, offset, n)
            out["_bills_matched"] = n[0] if n else None
        except sqlite3.OperationalError as e:  # an index built before the bill tables
            _schema_gap(e)
            out["bills"] = []
    if kind in ("sections", "all"):
        sql = (
            "SELECT section, compilation_year, heading, snippet(fts_sections, 3, '[', ']', ' … ', 14) AS snippet, bm25(fts_sections) AS rank"
            " FROM fts_sections WHERE fts_sections MATCH ?"
        )
        params: list = [q]
        if year_from:
            sql += " AND compilation_year >= ?"
            params.append(year_from)
        if year_to:
            sql += " AND compilation_year <= ?"
            params.append(year_to)
        sql += " ORDER BY rank LIMIT ? OFFSET ?"
        params += [limit, max(0, int(offset or 0))]
        out["sections"] = _rows(con, sql, params)
    if kind in ("acts", "all"):
        sql = (
            "SELECT f.act_id, f.unit_id, f.year, a.session_slug, a.kind, a.chapter, a.bill, a.title_text, u.number AS act_section, u.heading,"
            " snippet(fts_acts, 3, '[', ']', ' … ', 14) AS snippet, bm25(fts_acts) AS rank"
            " FROM fts_acts f JOIN acts a ON a.id = f.act_id LEFT JOIN act_units u ON u.id = f.unit_id WHERE fts_acts MATCH ?"
        )
        params = [q]
        if year_from:
            sql += " AND f.year >= ?"
            params.append(year_from)
        if year_to:
            sql += " AND f.year <= ?"
            params.append(year_to)
        sql += " ORDER BY rank LIMIT ? OFFSET ?"
        params += [limit, max(0, int(offset or 0))]
        out["acts"] = _subjects(_rows(con, sql, params))
    if kind in ("messages", "all"):
        sql = (
            "SELECT f.session_slug, f.year, g.title, g.governor, snippet(fts_messages, 2, '[', ']', ' … ', 14) AS snippet,"
            " bm25(fts_messages) AS rank FROM fts_messages f JOIN governor_messages g ON g.session_slug = f.session_slug"
            " WHERE fts_messages MATCH ?"
        )
        params = [q]
        if year_from:
            sql += " AND f.year >= ?"
            params.append(year_from)
        if year_to:
            sql += " AND f.year <= ?"
            params.append(year_to)
        sql += " ORDER BY rank LIMIT ? OFFSET ?"
        params += [limit, max(0, int(offset or 0))]
        out["messages"] = _rows(con, sql, params)
    return out


# a query that is a citation of one section and nothing else: "A.R.S. § 13-3601(A)", "ARS 13-3601", "section 41-1092.03",
# "Ariz. Rev. Stat. 13-1105", "§ 13-3601"
_CITE_QUERY = re.compile(
    r"^\s*(?:A\.?\s?R\.?\s?S\.?|Ariz\.?\s+Rev\.?\s+Stat\.?|Arizona\s+Revised\s+Statutes|sections?|sec\.?)?[\s§,.]*"
    r"(\d{1,2}-\d{1,5}(?:\.\d{1,3})?)\s*(?:\(\s*[A-Za-z0-9]{1,3}\s*\))*\s*[.,]?\s*$",
    re.I,
)


# a query that cites several sections and nothing else: "A.R.S. §§ 13-3601 and 13-1105", "13-3601, 13-1105"
_SEC = r"\d{1,2}-\d{1,5}(?:\.\d{1,3})?"
_CITES_QUERY = re.compile(
    r"^\s*(?:A\.?\s?R\.?\s?S\.?|Ariz\.?\s+Rev\.?\s+Stat\.?|Arizona\s+Revised\s+Statutes|sections?|secs?\.?)?[\s§,.]*"
    rf"{_SEC}(?:\s*\([A-Za-z0-9]{{1,3}}\))*(?:\s*(?:,|and|&|;)\s*(?:§\s*)?{_SEC}(?:\s*\([A-Za-z0-9]{{1,3}}\))*)+\s*[.,]?\s*$",
    re.I,
)


_SEARCH_KINDS = ("all", "sections", "acts", "messages", "bills")


def search(
    con: sqlite3.Connection,
    query: str,
    kind: str = "all",
    year_from: int | None = None,
    year_to: int | None = None,
    limit: int = 20,
    offset: int = 0,
) -> dict:
    limit = _limit(limit, 20, 50)
    if kind not in _SEARCH_KINDS:
        return {
            "result": None,
            "coverage": {},
            "caveats": [caveat("not_found", f"No search kind {kind!r}; use one of: {', '.join(_SEARCH_KINDS)}.")],
        }
    if kind == "acts" and (m := _CITE_QUERY.match(query or "")):
        # a citation searched in the acts: the acts printing that number, not an any-term search over its digits
        hits = search(con, f'"{m.group(1)}"', "acts", year_from, year_to, limit, offset)
        hits.setdefault("coverage", {})["read_as"] = f"a citation of section {m.group(1)}, in the acts"
        return hits
    if kind in ("all", "sections") and _CITES_QUERY.match(query or ""):
        # several sections cited (§§): each one's newest version within the years, at once (an any-term search took
        # 3.9 s and ranked them as text)
        secs = list(dict.fromkeys(re.findall(rf"(?<![\d.-])({_SEC})(?![\d.-])", query)))
        hits, missing = [], []
        for sec in secs:
            row = con.execute(
                "SELECT section, compilation_year, heading FROM section_versions WHERE section = ?"
                " AND compilation_year >= COALESCE(?, 0) AND compilation_year <= COALESCE(?, 9999)"
                " ORDER BY compilation_year DESC LIMIT 1",
                (sec, year_from, year_to),
            ).fetchone()
            if row:
                hits.append({"section": row[0], "compilation_year": row[1], "heading": row[2], "snippet": None, "rank": None})
            else:
                missing.append(sec)
        caveats = [caveat("not_found", f"Not held in a compilation{' within the years asked' if year_from or year_to else ''}: "
                          f"{', '.join(missing)}.")] if missing else []  # fmt: skip
        return {
            "result": {"sections": [] if offset else hits, "acts": [], "messages": [], "bills": []} if hits else None,
            "coverage": {"read_as": f"a citation of sections {', '.join(secs)}: get_section gives each one's text"},
            "caveats": caveats,
        }
    if kind in ("all", "sections") and (m := _CITE_QUERY.match(query or "")):
        # a pasted citation ("A.R.S. § 13-3601(A)"): the section itself, not an any-term search over its digits and
        # letters (4-7 s, and the section not among the first ten)
        # the newest version within the years asked; a page past the first holds nothing more
        row = con.execute(
            "SELECT section, compilation_year, heading FROM section_versions WHERE section = ?"
            " AND compilation_year >= COALESCE(?, 0) AND compilation_year <= COALESCE(?, 9999)"
            " ORDER BY compilation_year DESC LIMIT 1",
            (m.group(1), year_from, year_to),
        ).fetchone()
        sec = m.group(1)
        compiled = row or con.execute("SELECT 1 FROM section_versions WHERE section = ? LIMIT 1", (sec,)).fetchone()
        in_acts = not compiled and con.execute("SELECT 1 FROM act_sections WHERE section = ? LIMIT 1", (sec,)).fetchone()
        if not compiled and not in_acts:
            # a section neither a compilation nor an act holds: said at once, not an any-term search over its digits
            return {
                "result": None,
                "coverage": {"read_as": f"a citation of section {sec}"},
                "caveats": [
                    caveat(
                        "not_found",
                        f"No section {sec} is held in any compilation or act; get_section_history says whether "
                        "one renumbered it.",
                    )
                ],
            }
        if in_acts:
            # a section an act added and no compilation holds yet (27-257, SB1336 of 2026): the acts that cite it
            hits = search(con, f'"{sec}"', "acts", year_from, year_to, limit, offset)
            hits.setdefault("caveats", []).insert(
                0,
                caveat(
                    "snapshot_gap",
                    f"Section {sec} was added by an act and is not yet in a compilation: the acts citing it are "
                    "listed; get_citations gives every act and section citing it.",
                ),
            )
            hits.setdefault("coverage", {})["read_as"] = f"a citation of section {sec}, held in act text only"
            return hits
        if compiled and not row:
            # held, but in no compilation within the years asked: said, with the years it is held
            years = [y for (y,) in con.execute(
                "SELECT DISTINCT compilation_year FROM section_versions WHERE section = ? ORDER BY 1", (sec,))]  # fmt: skip
            return {
                "result": None,
                "coverage": {"read_as": f"a citation of section {sec}"},
                "caveats": [
                    caveat(
                        "snapshot_gap",
                        f"Section {sec} is held in compilations of {years[0]}-{years[-1]}, none within the years asked.",
                        years=years,
                    )
                ],  # fmt: skip
            }
        if row:
            hit = {"section": row[0], "compilation_year": row[1], "heading": row[2], "snippet": None, "rank": None}
            return {
                "result": {"sections": [] if offset else [hit], "acts": [], "messages": [], "bills": []},
                "coverage": {
                    "read_as": f"a citation of section {row[0]}: get_section gives its text, "
                    "get_citations the acts and sections citing it"
                },  # fmt: skip
                "caveats": [],
            }
    q = _fts_query(query)
    caveats = []
    try:
        out = _search_all(con, q, kind, year_from, year_to, limit, offset)
        terms = re.findall(r'"([^"]+)"', q)
        # a page past the last row holding every term is the end of them, not a search for any term
        past_end = bool(offset) and not any(out.values()) and any(_search_all(con, q, kind, year_from, year_to, 1, 0).values())
        if not any(out.values()) and q != query.strip() and len(terms) > 1 and not past_end:
            # no row holds every term: the rows holding any of them, ranked, and say so
            out = _search_all(con, " OR ".join(f'"{t}"' for t in terms), kind, year_from, year_to, limit, offset)
            if any(out.values()):
                caveats.append(
                    caveat(
                        "not_found",
                        "No text holds all of the terms; these results hold any of them, best "
                        "matches first. Fewer or other words (an OCR-misread term finds nothing) may do better.",
                        matched="any term",
                    )
                )
        elif kind == "all" and not offset and not out.get("sections") and any(v for k, v in out.items() if k != "_bills_matched"):
            # other records hold every term but no section does: an empty list of sections is no answer that the
            # statutes say nothing (an act's "empowerment scholarship accounts" found, "school voucher" not in 15-2406)
            caveats.append(
                caveat(
                    "not_found",
                    "No statute section holds all of these words, though other records do. The statutes may word it "
                    'otherwise ("drunk driving" is "driving under the influence" there); fewer or other words may find '
                    "the sections.",
                    sections="none hold every term",
                )
            )
    except sqlite3.OperationalError as e:
        if not _FTS_INPUT.search(str(e)) and not _SCHEMA_GAP.search(str(e)):
            raise  # a locked, corrupt or unreadable index is an error, not "no results"
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", f"search syntax error: {e}")]}
    meta = _meta(con)
    bills_matched = out.pop("_bills_matched", None)
    if kind in ("bills", "all") and query and not _bill_terms(query)[0] and _bill_terms(query)[1]:
        caveats.append(
            caveat(
                "not_found",
                "Bill titles were not searched: every term is one or two letters "
                f"({', '.join(_bill_terms(query)[1])}); such a term only narrows a search with a longer one.",
            )
        )
    coverage = {
        "bills_matched": bills_matched,
        "sections_searched": "newest snapshot text of each section (year bounds apply to that snapshot's year)",
        "acts_searched": f"act units of sessions from {meta.get('fts_acts_from', 1997)} on (year bounds apply to the session year)",
        "messages_searched": "the governor's messages, 1912 on (Arizona Memory's message volumes and the Session Laws)",
        "bills_searched": "bills' short titles, passed or not: the versions azleg.gov posted (1997 on, as Wayback holds "
        "them), the staff's fact sheets (1997-2006) and the sponsor lists (2007 on); every term must appear in the title; "
        "newest first; page with offset",
        "fts_sections_rows": meta.get("fts_sections"),
        "fts_acts_rows": meta.get("fts_acts"),
    }
    # a section cited among other words ("domestic violence 13-3601"): that section first, whatever the ranking gave
    # every section cited, in the order cited, on the first page only (a later page is the ranking's own)
    cited = list(dict.fromkeys(re.findall(r"(?<![\d.-])(\d{1,2}-\d{1,5}(?:\.\d{1,3})?)(?![\d.-])", query or "")))
    if kind in ("all", "sections") and cited and not offset:
        pinned = []
        for sec in cited:
            found = [x for x in out.get("sections") or [] if x.get("section") == sec]
            if not found and (row := con.execute(
                "SELECT section, compilation_year, heading FROM section_versions WHERE section = ?"
                " AND compilation_year >= COALESCE(?, 0) AND compilation_year <= COALESCE(?, 9999)"
                " ORDER BY compilation_year DESC LIMIT 1", (sec, year_from, year_to)).fetchone()):  # fmt: skip
                found = [{"section": row[0], "compilation_year": row[1], "heading": row[2], "snippet": None, "rank": None}]
            pinned += found[:1]
        if pinned:
            keep = {x["section"] for x in pinned}
            out["sections"] = pinned + [x for x in out.get("sections") or [] if x.get("section") not in keep]
    # a year range before the act text begins: an empty list there means "not searchable", not "no act mentions it"
    acts_from = int(meta.get("fts_acts_from", 1997) or 1997)
    if kind in ("acts", "bills", "all") and (year_from or year_to) and int(year_from or 0) < acts_from:
        whole = year_to is not None and int(year_to) < acts_from
        caveats.append(
            caveat(
                "not_found",
                (f"The years asked are before {acts_from}" if whole else f"Part of the years asked is before {acts_from}")
                + f": the text of acts and bills is searchable only from {acts_from} on, so "
                + ("an empty list here does not mean no act mentions it. " if whole else "earlier acts are not among these. ")
                + "Earlier acts are indexed by number, title and the sections they change: a section's history lists them, "
                "and the governor's messages are searchable from 1912.",
            )
        )
    caveats.append(caveat("ocr_text", "Act snippets are OCR text; a missed hit may be an OCR error."))
    return {"result": out, "coverage": coverage, "caveats": caveats}


def _paragraphs(text: str) -> list[str]:
    return [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", text) if p.strip()]


def _renumbered_between(con: sqlite3.Connection, sec: str, year_a: int, year_b: int) -> list[dict]:
    """A diff by number alone compares two different sections when an act renumbered this section away, or another
    section to this number, between the two years (Laws 2003, ch. 133 moved 20-1691.01 to 20-1691.02 and that one on to
    20-1691.03). The act's own year counts too: its snapshot may be from before or after the change."""
    lo, hi = sorted((year_a, year_b))
    rows = con.execute(
        "SELECT s.section, s.new_number, a.year, a.chapter FROM act_sections s JOIN acts a ON a.id = s.act_id "
        "WHERE s.action = 'renumber' AND s.confidence = 'high' AND (s.section = ? OR s.new_number = ?) "
        "AND a.year BETWEEN ? AND ? ORDER BY a.year, a.chapter",
        (sec, sec, lo, hi),
    ).fetchall()
    moves = []
    for r in rows:
        laws = f"Laws {r['year']}, ch. {r['chapter']}"
        moves.append(
            (
                f"{laws} renumbered {sec} to {r['new_number']}"
                if r["new_number"]
                else f"{laws} renumbered {sec} (its new number not read)"
            )
            if r["section"] == sec
            else f"{laws} renumbered {r['section']} to {sec}"
        )
    if not moves:
        return []
    return [
        caveat(
            "number_reused",
            f"{'; '.join(dict.fromkeys(moves))}. The two years may show different sections under the number {sec}, so "
            f"this diff may compare two sections rather than one section's change. See the section's history.",
        )
    ]


@_with_enactment_requirements
def diff_section(
    con: sqlite3.Connection,
    section: str,
    year_a: int,
    year_b: int,
    version_a: int | None = None,
    version_b: int | None = None,
    max_chars: int = DEFAULT_MAX_CHARS,
) -> dict:
    sec = normalize_section(section)
    if not sec:
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", f"{section!r} is not an ARS section number")]}

    def pick(year, version):
        if not str(year).strip().isdigit():
            return []
        rows = con.execute(
            "SELECT * FROM section_versions WHERE section = ? AND compilation_year = ? ORDER BY version", (sec, int(year))
        ).fetchall()
        if version is not None:
            rows = [r for r in rows if r["version"] == version]
        return rows

    a, b = pick(year_a, version_a), pick(year_b, version_b)
    caveats = []
    if not a or not b:
        missing = [y for y, rows in ((year_a, a), (year_b, b)) if not rows]
        return {
            "result": None,
            "coverage": {
                "snapshot_years_for_section": json.loads(
                    (con.execute("SELECT snapshot_years FROM sections WHERE section = ?", (sec,)).fetchone() or ["[]"])[0]
                )
            },
            "caveats": [caveat("no_snapshot", f"No snapshot of {sec} for {missing}; diff refused rather than guessed.")],
        }
    for label, rows in (("a", a), ("b", b)):
        if len(rows) > 1:
            caveats.append(
                caveat(
                    "multiple_versions",
                    f"{len(rows)} versions in year {label}; using version {rows[0]['version']}, pass version_{label}= to choose.",
                )
            )
    ra, rb = a[0], b[0]
    for year, r in ((int(year_a), ra), (int(year_b), rb)):
        if late := _post_effective_capture(con, sec, year, r["wayback_timestamp"]):
            caveats.append(late)
    older, newer, newer_rows = (int(year_a), int(year_b), b) if int(year_b) >= int(year_a) else (int(year_b), int(year_a), a)
    newer_row = rb if newer_rows is b else ra
    if early := _pre_effective_capture(con, sec, older, newer, newer_row, len(pick(newer, None))):
        caveats.append(early)
    refiled = {r["to_year"]: r for r in _refilings(con, sec) if r["action"] == "moved"}
    for year in dict.fromkeys((int(year_a), int(year_b))):
        if year in refiled:
            caveats.append(_refiled_caveat(sec, refiled[year]))
    caveats.extend(_renumbered_between(con, sec, int(year_a), int(year_b)))
    pa, pb = _paragraphs(unz(ra["body_z"])), _paragraphs(unz(rb["body_z"]))
    diff = "\n".join(
        difflib.unified_diff(
            pa,
            pb,
            fromfile=f"{sec} ({year_a}, v{ra['version']}, {ra['source']} {ra['wayback_timestamp'] or ra['fetched_at'] or ''})",
            tofile=f"{sec} ({year_b}, v{rb['version']}, {rb['source']} {rb['wayback_timestamp'] or rb['fetched_at'] or ''})",
            lineterm="",
            n=1,
        )
    )
    text, truncated = _truncate(diff, max_chars)
    if truncated:
        caveats.append(caveat("truncated", f"Diff cut at {max_chars} characters."))
    return {
        "result": {
            "section": sec,
            "a": _version_row(ra, False)[0],
            "b": _version_row(rb, False)[0],
            "identical": pa == pb,
            "diff": text,
        },
        "coverage": {
            "snapshot_years_for_section": [
                r[0]
                for r in con.execute(
                    "SELECT DISTINCT compilation_year FROM section_versions WHERE section = ? ORDER BY 1", (sec,)
                )
            ]
        },
        "caveats": caveats,
    }


def get_citations(
    con: sqlite3.Connection,
    section: str,
    kind: str = "all",
    limit: int = 200,
    year_from: int | None = None,
    year_to: int | None = None,
    changes_only: bool = False,
    counts_only: bool = False,
) -> dict:
    """Everything that refers to an ARS section: acts (by unit) and compiled sections, however the citation
    is written ("A.R.S. § 13-1401", "section 13-1401, Arizona Revised Statutes", a bare number). ``year_from`` and
    ``year_to`` keep acts of those years and snapshots of those compilation years, ``changes_only`` the act units that
    change the section, and ``counts_only`` gives the counts without the rows."""
    sec = normalize_section(section)
    if not sec:
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", f"{section!r} is not an ARS section number")]}
    limit = _limit(limit, 200, 1000)
    narrowed = year_from is not None or year_to is not None or changes_only or counts_only
    lo = int(year_from) if year_from is not None else None
    hi = int(year_to) if year_to is not None else None
    # narrowed, every matching row is read (the filters and counts apply to all of them) and the limit applied after
    years_sql, years_params = "", []
    if lo is not None:
        years_sql, years_params = years_sql + " AND a.year >= ?", [*years_params, lo]
    if hi is not None:
        years_sql, years_params = years_sql + " AND a.year <= ?", [*years_params, hi]
    acts_rows = (
        _subjects(
            _rows(
                con,
                "SELECT a.id AS act_id, a.year, a.session_slug, a.kind AS act_kind, a.chapter, a.bill, a.title_text, u.number AS act_section,"
                " u.kind AS unit_kind, c.form, c.context,"
                # the unit that cites the section is the one that changes it, not another of the act's (2022 ch. 387 sec. 6
                # amends 43-1021 and only cites 43-1082); a citation not tied to a unit, the act
                " EXISTS(SELECT 1 FROM act_sections s WHERE s.act_id = a.id AND s.section = ? AND s.action <> 'mention'"
                " AND (u.number IS NULL OR s.act_section = u.number)) AS changes_it"
                " FROM cites c JOIN acts a ON a.id = c.act_id LEFT JOIN act_units u ON u.id = c.source_id"
                " WHERE c.kind = 'act_unit' AND c.section = ?" + years_sql + " ORDER BY a.year, a.chapter, u.id LIMIT ?",
                (sec, sec, *years_params, -1 if narrowed else limit + 1),  # one past the limit: whether any was cut
            )
        )
        if kind in ("acts", "all")
        else []
    )
    # a unit that renumbered another section into this one changes it too (1997 ch. 150 sec. 87 made 42-1310.01
    # into 42-5061); looked up once, as a second EXISTS in the query took minutes
    moved_in = {
        (r[0], r[1])
        for r in con.execute("SELECT act_id, act_section FROM act_sections WHERE action = 'renumber' AND new_number = ?", (sec,))
    }
    for r in acts_rows:
        if not r["changes_it"] and any(
            a == r["act_id"] and (r["act_section"] is None or n == r["act_section"]) for a, n in moved_in
        ):
            r["changes_it"] = 1
    sec_rows = (
        _rows(
            con,
            "SELECT v.section AS citing_section, v.compilation_year, v.heading, c.form, c.context"
            " FROM cites c JOIN section_versions v ON v.id = c.source_id WHERE c.kind = 'section_version' AND c.section = ?"
            " ORDER BY v.section, v.compilation_year DESC",
            (sec,),
        )
        if kind in ("sections", "all")
        else []
    )
    if narrowed:  # the snapshots of the years asked for, before each citing section's newest is taken
        sec_rows = [
            r for r in sec_rows if (lo is None or r["compilation_year"] >= lo) and (hi is None or r["compilation_year"] <= hi)
        ]
    newest: dict[str, dict] = {}
    for r in sec_rows:  # one row per citing section, from its newest snapshot
        newest.setdefault(r["citing_section"], r)
    caveats = [
        caveat("ocr_text", "Act citations come from OCR'd print; a garbled number may be missed or mis-cited."),
        caveat("snapshot_gap", "Compiled-section citations cover only sections and years that have a snapshot."),
    ]
    if older := _cited_in_older_snapshot(con, newest, hi):
        caveats.append(
            caveat(
                "snapshot_gap",
                f"{len(older)} citing section{'s' if len(older) > 1 else ''} ({', '.join(older[:10])}"
                f"{' ...' if len(older) > 10 else ''}) cite{'' if len(older) > 1 else 's'} it only in an older snapshot, "
                "whose year the row gives as its snapshot year: the newer snapshots of that number do not cite it. The "
                "citation may have been taken out, or the number then held another section; read that year's text "
                "before relying on it.",
            )
        )
    sections = list(newest.values())[:limit]
    caveats[:] = [c for i, c in enumerate(caveats) if c not in caveats[:i]]  # one of each
    if narrowed:
        return _citations_narrowed(con, sec, acts_rows, newest, limit, lo, hi, changes_only, counts_only, caveats)
    act_units = len(acts_rows)
    if act_units > limit:  # counted whole, not as the rows returned
        act_units = con.execute(
            "SELECT COUNT(*) FROM cites c JOIN acts a ON a.id = c.act_id WHERE c.kind = 'act_unit' AND c.section = ?", (sec,)
        ).fetchone()[0]
        acts_rows = acts_rows[:limit]
    if act_units > limit or len(newest) > limit:
        caveats.append(
            caveat("truncated", f"Only the first {limit} rows per kind are returned (counts give the whole); raise limit.")
        )
    return {
        "result": {
            "section": sec,
            "acts": acts_rows,
            "sections": sections,
            "counts": {"act_units": act_units, "citing_sections": len(newest)},
        },
        "coverage": {
            "acts_indexed": _acts_indexed(con),
            "sessions_without_acts": _sessions_without_acts(con),
            "snapshot_years": _compilation_years(con),
        },
        "caveats": caveats,
    }


def _cited_in_older_snapshot(con: sqlite3.Connection, newest: dict[str, dict], hi: int | None) -> list[str]:
    """The citing sections whose cite is matched only in a snapshot older than their newest (to ``hi``, where the
    years are bounded): each such row gets ``snapshot_year`` (the snapshot matched) and ``newest_snapshot_year``.
    A citing section matched in its newest snapshot is left as it was."""
    if not newest:
        return []
    found: dict[str, int] = {}
    names = list(newest)
    for i in range(0, len(names), 500):
        chunk = names[i : i + 500]
        found.update(
            con.execute(
                f"SELECT section, MAX(compilation_year) FROM section_versions WHERE section IN ({','.join('?' * len(chunk))})"
                " AND compilation_year <= COALESCE(?, 9999) GROUP BY section",
                [*chunk, hi],
            ).fetchall()
        )
    older = []
    for name, r in newest.items():
        if (top := found.get(name)) is not None and r["compilation_year"] < top:
            r["snapshot_year"], r["newest_snapshot_year"] = r["compilation_year"], top
            older.append(name)
    return older


def _citations_narrowed(con, sec, acts_rows, newest, limit, lo, hi, changes_only, counts_only, caveats) -> dict:
    """get_citations with years, changes only or counts: every matching row was read, so the counts are whole and the
    limit applies after the filters."""
    filtered: dict = {}
    if lo is not None:
        filtered["year_from"] = lo
    if hi is not None:
        filtered["year_to"] = hi
    if lo is not None or hi is not None:
        filtered["by"] = "an act unit by its act's year, a citing section by its snapshot's compilation year"
    if changes_only:
        acts_rows = [r for r in acts_rows if r["changes_it"]]
        filtered["changes_only"] = "only the act units that change the section"
        caveats.append(
            caveat(
                "parser_recall",
                "These are the changing units whose own text names the section. A change known another way (a renumbering "
                "table, Legislative Council's table of sections affected, the chaptered version, a page a human reviewer "
                "read) is not among them: the section's history gives every change of the section.",
            )
        )
    caveats[:] = [c for i, c in enumerate(caveats) if c not in caveats[:i]]  # one of each
    coverage = {
        "acts_indexed": _acts_indexed(con),
        "sessions_without_acts": _sessions_without_acts(con),
        "snapshot_years": _compilation_years(con),
    }
    counts = {
        "act_units": len(acts_rows),
        "act_units_changing_it": sum(1 for r in acts_rows if r["changes_it"]),
        "acts": len({r["act_id"] for r in acts_rows}),
        "citing_sections": len(newest),
    }
    if counts_only:
        filtered["counts_only"] = True
        by_year: dict[int, dict] = {}
        for r in acts_rows:
            e = by_year.setdefault(r["year"], {"act_units": 0, "changing_it": 0})
            e["act_units"] += 1
            e["changing_it"] += 1 if r["changes_it"] else 0
        coverage["filtered"] = filtered
        return {
            "result": {"section": sec, "counts": counts, "act_units_by_year": dict(sorted(by_year.items()))},
            "coverage": coverage,
            "caveats": caveats,
        }
    if len(acts_rows) > limit or len(newest) > limit:
        caveats.append(
            caveat("truncated", f"Only the first {limit} rows per kind are returned (counts give the whole); raise limit.")
        )
    coverage["filtered"] = filtered
    return {
        "result": {"section": sec, "acts": acts_rows[:limit], "sections": list(newest.values())[:limit], "counts": counts},
        "coverage": coverage,
        "caveats": caveats,
    }


_ROSTER_GAPS_REST = (
    "Districts are not given before 1967 (members were elected by county); in 1967-1970 Maricopa and Pima members "
    "carry their lettered subdistrict in the member's note. A few sessions list fewer members than sat (2000, 2001, "
    "2007 among them); a member missing from a roster may simply not have been read."
)
_JOURNAL_ROSTER = "from the journal's roster"  # the index's note on a member read from a journal (the volume prints none)
_ROSTER_GAPS_CACHE: dict[tuple, str] = {}


def _roster_gaps(con: sqlite3.Connection) -> str:
    """What the rosters lack, from the members table: the years from 1948 with no member held (to 1947 the Session
    Laws list one roster a legislature), the sessions whose roster is a journal's (the volume prints none), a
    session listing only some districts, then the gaps every roster shares."""
    key = _file_key(con)
    if key and key in _ROSTER_GAPS_CACHE:
        return _ROSTER_GAPS_CACHE[key]
    parts = []
    try:
        lo, hi = con.execute("SELECT MIN(year), MAX(year) FROM members").fetchone()
        held = {y for (y,) in con.execute("SELECT DISTINCT year FROM members")}
        journal = [y for (y,) in con.execute(
            "SELECT DISTINCT year FROM members WHERE note LIKE ? ORDER BY 1", (f"%{_JOURNAL_ROSTER}%",))]  # fmt: skip
        short = [(y, n) for y, n in con.execute(  # a session after 1972 (30 districts) listing fewer districts
            "SELECT year, MAX(CAST(district AS INTEGER)) FROM members WHERE year >= 1973 AND district GLOB '[0-9]*'"
            " GROUP BY session_slug HAVING COUNT(DISTINCT district) < 30 AND MAX(CAST(district AS INTEGER)) < 30"
            " ORDER BY 1")]  # fmt: skip
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        lo = hi = None
        held, journal, short = set(), [], []
    if lo is not None and hi is not None:
        missing = [y for y in range(max(lo, 1948), hi + 1) if y not in held]
        parts.append(
            f"Rosters are held for {lo}-{hi} (one a legislature to 1947)"
            + (f", none for {', '.join(map(str, missing))}" if missing else "") + "."
        )  # fmt: skip
    if journal:
        parts.append(
            f"{', '.join(map(str, journal))}: the Session Laws print no roster; the members are the journals' roster "
            "(each row's note says so)."
        )
    for y, n in short:
        parts.append(f"{y}'s roster lists only districts 1-{n}.")
    out = " ".join([*parts, _ROSTER_GAPS_REST])
    if key:
        _ROSTER_GAPS_CACHE[key] = out
    return out


def _sessions_for(con: sqlite3.Connection, year_or_slug) -> list[str]:
    s = str(year_or_slug).strip()
    if s.isdigit():
        rows = con.execute(
            "SELECT DISTINCT session_slug FROM (SELECT session_slug, year FROM members UNION "
            "SELECT session_slug, year FROM officials UNION SELECT session_slug, year FROM governor_messages UNION "
            "SELECT session_slug, year FROM vetoes UNION SELECT session_slug, year FROM ballot_measures UNION "
            "SELECT session_slug, year FROM committees) "
            "WHERE year = ? ORDER BY session_slug",
            (int(s),),
        ).fetchall()
        return [r[0] for r in rows]
    return [s]


# "Swommn in" (2014's OCR) is sworn in too
_JOINED = re.compile(r"\b(?:appointed|sw[oa]r?[nm]+\s+in|elected\s+to\s+fill|replac|took\s+the\s+seat)", re.I)
_LEFT = re.compile(r"\b(?:resign(?:ed|ation)|expelled|died|death|deceased|passed\s+away|removed|recalled|vacat)", re.I)
# a note's words about another member: the predecessor a member replaced ("to replace Steve Montenegro who resigned
# December 15, 2017"), or, in the note the two share, the successor ("Kiana Sears was appointed ... to fill the vacancy
# left by the resignation of Senator Eva Burch")
_APPOINTEE = re.compile(r"^(.{3,60}?)\s+was\s+(?:appointed|sworn\s+in|elected)", re.I)
_PREDECESSOR = re.compile(
    r"(?:\bto\s+replace\w*\s+(?:Senator\s+|Representative\s+)?(?P<a>[^,;.]{3,60}?)\s+who\b[^.;]*"
    r"|\b(?:resignation|death|expulsion|removal)\s+of\s+(?:Senator\s+|Representative\s+)?(?P<b>[A-Z][^,;.]{2,60}?)(?=\s+on\b|[,;.]|$)"
    # the index's own words for a change (member_changes.note_words): "appointed to succeed Harry W. Hill (resigned)"
    r"|\bto\s+succeed\s+(?P<c>[^();]{3,80}?)\s*\((?:resigned|died|expelled|left\s+the\s+seat|unseated\s+in\s+a\s+contest|recalled)\))",
    re.I,
)


_SUFFIX = re.compile(r"(?:Sr|Jr|II|III|IV|IIT|JI)\.?", re.I)  # "IIT", "JI": III and II as OCR reads them after a comma
_TITLE = re.compile(r"(?:Judge|Dr|Mrs?|Miss)\.?", re.I)
_PREFIXED = re.compile(r"(Mc|Mac|De|Di|Du|La|Le|Van|Von|O')([A-Z]{2,}.*)")  # "McCAIN", "DeCONCINI": capitals after a prefix


def _cap(word: str) -> str:
    """One word of an all-capitals name in normal case: "MCGARR" McGarr, "O'CONNOR" O'Connor, "LUNA-NAJERA"
    Luna-Najera, "McCAIN" McCain; leading punctuation stays ('"TJ' is left as printed by the caller)."""
    m = _PREFIXED.fullmatch(word)
    if m:
        return m.group(1) + m.group(2)[:1] + m.group(2)[1:].lower()
    lead_m = re.match(r"^\W*", word)
    assert lead_m is not None  # `^\W*` matches every string
    lead = lead_m.group(0)
    w = "-".join(p[:1].upper() + p[1:].lower() for p in word[len(lead) :].split("-"))
    w = re.sub(r"^(Mc|O')([a-z])", lambda x: x.group(1) + x.group(2).upper(), w)
    return lead + w


def _suffix(part: str) -> str:
    return {"IIT": "III", "JI": "II"}.get(part.rstrip(".").upper(), part)


def display_name(name: str | None) -> str | None:
    """A printed name as "Given Surname" in normal case, whatever form the volume used: "Gallardo, Steve",
    "SCHWIEBERT, Judy", "MARSHALL, David Sr" (David Marshall Sr), "Henderson, James, Jr" (James Henderson Jr),
    "Fred C. Struckmeyer, Jr" (as printed), "JANICE K. BREWER" (Janice K. Brewer), "JOHN McCAIN" (John McCain)."""
    if not name:
        return name
    n = " ".join(name.split())
    if "," in n:
        parts = [p.strip() for p in n.split(",") if p.strip()]
        suffixes = [_suffix(p) for p in parts[1:] if _SUFFIX.fullmatch(p)]
        titles = [p for p in parts[1:] if _TITLE.fullmatch(p)]
        rest = [p for p in parts if p not in suffixes and p not in titles and _suffix(p) not in suffixes]
        tail = _SUFFIX.search(rest[-1]) if rest and len(rest) > 1 else None
        if (
            tail and tail.end() == len(rest[-1]) and " " in rest[-1] and rest[-1][: tail.start()].endswith(" ")
        ):  # "MARSHALL, David Sr"
            suffixes.insert(0, _suffix(tail.group(0)))
            rest[-1] = rest[-1][: tail.start()].strip()
        if rest and all(len(p.rstrip(".")) == 1 for p in rest[:-1]) and len(rest) > 2:  # "A, C, Stanton": initials
            n = " ".join(rest)
        elif len(rest) == 1:  # "Fred C. Struckmeyer, Jr": given name first, the comma only before the suffix
            n = " ".join(titles + rest)
        else:  # surname first: "Hubbard, Arthur J., Sr", "Taylor, Jack, J"
            n = " ".join(titles + rest[1:] + rest[:1])
        n = " ".join([n] + suffixes)
    words = n.split()
    caps = lambda w: (
        (w.isupper() and len(w) > 1 or bool(_PREFIXED.fullmatch(w)))
        and ("." not in w or len(re.sub(r"\W", "", w)) > 2)
        and not re.fullmatch(r"(?:II|III|IV)", w)
        and not re.fullmatch(r"\W.{0,3}|\(.*\)?", w)
    )
    if any(caps(w) and len(re.sub(r"\W", "", w)) > 2 for w in words):  # capitals: the surname or the whole name
        # initials ("J.D.", "K."), numerals, nicknames ('"TJ') and party marks ("(D)") stay as printed
        words = [_cap(w) if caps(w) else w for w in words]
    return " ".join(words)


def _names(rows: list[dict]) -> list[dict]:
    """Each row's name for display, and its home as the Arizona place it names ("TUESON" Tucson), with the printed
    forms kept as ``name_printed`` and ``home_printed`` when they differ."""
    for r in rows:
        shown = display_name(r.get("name"))
        if shown != r.get("name"):
            r["name_printed"], r["name"] = r["name"], shown
        place = places.match(r.get("home"))
        if place and place != r.get("home"):
            r["home_printed"], r["home"] = r["home"], place
    return rows


def _member_partial(rows: list[dict]) -> list[dict]:
    """A member's partial term, from the roster's note: "Appointed 5/5/23" joined mid-term, "Expelled 4/12/23" or
    "resigned July 28, 2017" left."""
    _names(rows)
    for r in rows:
        # (not a roster's footnote mark, "marked *Deceased on the roster": the mark may be printed beside the
        # successor, as the 1953 Session Laws print it)
        # ("marked * on the roster: deceased", "the roster prints “Deceased” before the name: ...": rosters.mark_note)
        note = re.sub(
            r"(?:marked\s+\S+\s+on\s+the\s+roster(?::[^;]*|\s*\([^)]*\))?|the\s+roster\s+prints\s+“[^”]*”\s+before\s+the"
            r"\s+name:[^;]*);?\s*",
            "",
            r.get("note") or "",
        )
        name = r.get("name_printed") or r.get("name") or ""
        surname = fold(name.split(",")[0] if "," in name else (name.split() or [""])[-1])
        given = fold((name.split(",")[1] if "," in name else name).split()[0]) if name.split() else ""

        def mine(who: str) -> bool:
            # the member, not another of the surname ("to replace Senator Chester Crandell", in Alice Crandell's
            # note): where the words name a given name, it must be the member's
            w = fold(who)
            return bool(surname) and surname in w and (len(who.split()) < 2 or not given or given in w)

        appointee = _APPOINTEE.search(note)
        joined = _JOINED.search(note) and (not appointee or mine(appointee[1]))
        # the departure is the member's own unless the note's departure is another's
        # (each phrase taken out on its own: a roster's "to replace ... who resigned" and the index's "to succeed ...
        # (resigned)" in one note, 2024's Sarah Liguori)
        own = note
        for m in _PREDECESSOR.finditer(note):
            if not mine(m["a"] or m["b"] or m["c"] or ""):
                own = own.replace(m[0], " ")
        left = _LEFT.search(own)
        if (
            appointee
            and not mine(appointee[1])
            and not any(mine(m["a"] or m["b"] or m["c"] or "") for m in _PREDECESSOR.finditer(note))
        ):
            left = None  # a note about another member's appointment, with no word of this member's leaving
        if joined or left:
            r["partial_term"] = {"inferred": True, "joined_mid_term": bool(joined), "left_mid_term": bool(left), "note": note}
    return rows


def _replacements(con: sqlite3.Connection, slug: str, members: list[dict]) -> None:
    """A district with more members than seats (one senator, two representatives) and a member who joined mid-term:
    the member the joiner replaced is the one the legislature's later rosters no longer name (2011: Russell Pearce,
    recalled, and Lewis sworn in 11/22/2011; Kirk Adams, resigned, and Justin Pierce sworn in May 25, 2011). That
    member's partial_term says left_mid_term (inferred) and replaced_by; the joiner's says replaced. Where the later
    rosters do not single the member out, nothing is marked."""
    sess = con.execute("SELECT legislature, convened, year FROM sessions WHERE slug = ?", (slug,)).fetchone()
    if not sess or sess["legislature"] is None:
        return
    later = con.execute(
        "SELECT slug FROM sessions WHERE legislature = ? AND slug != ? AND (convened > ? OR (convened IS NULL AND year > ?))",
        (sess["legislature"], slug, sess["convened"] or "", sess["year"] or 0),
    ).fetchall()
    # no later session (a legislature's last): the notes' pairings still hold, the later-roster test is skipped
    on_later: set | None = set() if later else None
    if later:
        assert on_later is not None  # set() whenever there is a later session
        marks = ",".join("?" * len(later))
        for pid, name, ch in con.execute(
            f"SELECT p.key, m.name, m.chamber FROM members m LEFT JOIN person_members pm ON pm.member_id = m.id"
            f" LEFT JOIN persons p ON p.id = pm.person_id WHERE m.session_slug IN ({marks})",
            [r[0] for r in later],
        ):
            on_later.add(pid or (ch, fold(name)))
    # a member who moved chambers mid-term (2014: Andrea Dalessandro, House to Senate): the entry in the chamber
    # they left, where the other chamber's entry joined mid-term, left mid-term
    for m in members:
        other = [
            o for o in members
            if o is not m and o["chamber"] != m["chamber"] and (o.get("partial_term") or {}).get("joined_mid_term")
            and ((o["person_id"] and o["person_id"] == m["person_id"]) or fold(o["name"]) == fold(m["name"]))
        ]  # fmt: skip
        if other and not (m.get("partial_term") or {}).get("joined_mid_term"):
            m["partial_term"] = {**(m.get("partial_term") or {}), "inferred": True, "joined_mid_term": False,
                                 "left_mid_term": True, "note": f"moved to the {other[0]['chamber']} mid-term"}  # fmt: skip
    groups: dict[tuple, list[dict]] = {}
    for m in members:
        groups.setdefault((m["chamber"], m["district"]), []).append(m)
    # a member the legislature's earlier roster does not name, in a seat whose earlier member is gone from this one
    # (2022's Neal Carter, HD8, after Frank Pratt): joined mid-term, inferred, succeeding that member
    earlier_slug = con.execute(
        "SELECT slug FROM sessions WHERE legislature = ? AND slug != ? AND convened < ? AND"
        " EXISTS (SELECT 1 FROM members WHERE session_slug = sessions.slug) ORDER BY convened DESC LIMIT 1",
        (sess["legislature"], slug, sess["convened"] or ""),
    ).fetchone()
    if earlier_slug:
        earlier: dict[tuple, list[tuple]] = {}
        for pid, name, ch, d in con.execute(
            "SELECT p.key, m.name, m.chamber, m.district FROM members m LEFT JOIN person_members pm ON pm.member_id = m.id"
            " LEFT JOIN persons p ON p.id = pm.person_id WHERE m.session_slug = ?",
            (earlier_slug[0],),
        ):
            earlier.setdefault((ch, d), []).append((pid or (ch, fold(name)), name))
        for (ch, d), ms in groups.items():
            before = earlier.get((ch, d), [])
            seats = 1 if ch == "senate" else 2
            if len(before) != seats or len(ms) != seats:
                continue
            ids = {k for k, _ in before}
            new_ones = [m for m in ms if (m["person_id"] or (ch, fold(m.get("name_printed") or m["name"]))) not in ids
                        and not (m.get("partial_term") or {}).get("joined_mid_term")]  # fmt: skip
            now = {m["person_id"] or (ch, fold(m.get("name_printed") or m["name"])) for m in ms}
            gone = [n for k, n in before if k not in now]
            if len(new_ones) == len(gone) == 1:
                m = new_ones[0]
                gone_name = " ".join(reversed([x.strip() for x in gone[0].split(",", 1)])) if "," in gone[0] else gone[0]
                m["partial_term"] = {**(m.get("partial_term") or {}), "inferred": True, "joined_mid_term": True,
                                     "left_mid_term": bool((m.get("partial_term") or {}).get("left_mid_term")),
                                     "note": m.get("note") or f"not on the legislature's earlier roster, where {gone_name} held the seat",
                                     "replaced": gone_name}  # fmt: skip
    for (ch, _), ms in groups.items():
        seats = 1 if ch == "senate" else 2
        joiners = [m for m in ms if (m.get("partial_term") or {}).get("joined_mid_term")]
        # a district over its seats with no note of who joined (1993 HD18): the later rosters alone can say who left
        if len(ms) <= seats:
            continue

        def surname(m: dict) -> str:
            n = m.get("name_printed") or m["name"]
            return fold(n.split(",")[0] if "," in n else (n.split() or [""])[-1])

        # a joiner whose note names the member replaced ("to replace Representative Don Shooter who was expelled"):
        # that pairing first, the named member marked left whatever the later rosters say (2018 HD13)
        left_already = [m for m in ms if m not in joiners and (m.get("partial_term") or {}).get("left_mid_term")]
        pairs: list[tuple[dict, dict | None]] = []
        for j in joiners:
            named = [m for m in ms if m not in joiners and surname(m) and surname(m) in fold(j.get("note") or "")]
            if len(named) == 1 and all(named[0] is not p[0] for p in pairs):
                pairs.append((named[0], j))
        unpaired = [j for j in joiners if all(j is not p[1] for p in pairs)]
        taken = [p[0] for p in pairs]
        rest = [m for m in ms if m not in joiners and m not in taken and m not in left_already]
        # the members still to find: those over the seats, less the ones already known to have left
        need = len(ms) - seats - len({id(m) for m in left_already} | {id(m) for m in taken})
        gone = (
            [m for m in rest if (m["person_id"] or (ch, fold(m.get("name_printed") or m["name"]))) not in on_later]
            if on_later is not None
            else []
        )
        if need <= 0 or len(gone) != need:
            gone = []
        pairs += [(m, unpaired[i] if len(gone) == len(unpaired) else None) for i, m in enumerate(gone)]
        # a member whose own note says they left, and the one joiner left unpaired: they pair
        if len(unpaired) == 1 and len(gone) == 0 and len([m for m in left_already if m not in taken]) == 1:
            pairs.append(([m for m in left_already if m not in taken][0], unpaired[0]))
        for m, j in pairs:
            # a recall election in the district the successor won, the member on its ballot: the member was recalled
            recalled = None
            if j and con.execute("SELECT 1 FROM sqlite_master WHERE name = 'election_results'").fetchone():
                office = "State Senator" if ch == "senate" else "State Representative"
                ballot = con.execute(
                    "SELECT election, candidate, winner FROM election_results WHERE election LIKE '%Recall%' AND office = ?"
                    " AND district = ? AND election_year IN (?, ?)",
                    (office, m["district"], sess["year"] or 0, (sess["year"] or 0) - 1),
                ).fetchall()
                jw = next((r for r in ballot if surname(j) and surname(j) in fold(r[1]) and r[2]), None)
                mw = next((r for r in ballot if surname(m) and surname(m) in fold(r[1])), None)
                if jw and mw:
                    recalled = f"recalled; {j['name']} elected at the {jw[0]} election"
            m["partial_term"] = {
                **(m.get("partial_term") or {}),
                "inferred": True,
                "joined_mid_term": bool((m.get("partial_term") or {}).get("joined_mid_term")),
                "left_mid_term": True,
                "note": (m.get("note") or "")
                or recalled
                or (
                    "not on the legislature's later rosters; a member joined mid-term"
                    if joiners
                    else "not on the legislature's later rosters"
                ),
                **({"replaced_by": j["name"]} if j else {}),
            }
            if j:
                j["partial_term"]["replaced"] = m["name"]


def _serving(m: dict, members: list[dict]) -> bool:
    """Whether a roster row counts as a seat's member: not one who left mid-term, but a leaver the sources' facts name
    (inferred false) only where the successor is a row too, so each seat is counted once (the 1953 roster prints
    Elijah Allen and William S. Porter, but not Jack Hays's successor, seated in October)."""
    pt = m.get("partial_term") or {}
    if not pt.get("left_mid_term"):
        return True
    if pt.get("inferred") is False:
        return not any(
            o is not m and o["chamber"] == m["chamber"] and _same_member(o["name"], pt.get("replaced_by")) for o in members
        )
    return False


def _legislature_changes(con: sqlite3.Connection, slug: str) -> list[dict]:
    """The member changes of the session's legislature (``member_changes``), earliest first, each name as shown: a
    title of honour and a degree off ("Dr. Andrew "Andy" Wilkinson Nichols, M.D." is shown as his row names him); the
    table keeps the source's spelling."""
    from azlex_tools.journals import member_changes

    m = re.match(r"(\d+)(?:st|nd|rd|th)-legislature", slug)
    if not m:
        return []
    try:
        rows = _rows(con, "SELECT * FROM member_changes WHERE legislature = ?", (int(m.group(1)),))
    except sqlite3.OperationalError as e:  # an index built before the table
        _schema_gap(e)
        return []
    for r in rows:
        for k in ("left_name", "successor_name"):
            if r[k]:
                r[k] = member_changes.note_name(r[k])
    _side_rows(con, rows)
    return sorted(rows, key=lambda r: r["seated_date"] or r["left_date"] or r["appointed_date"] or "9999")


def _side_rows(con: sqlite3.Connection, changes: list[dict]) -> None:
    """Each change's ``left_ids`` and ``successor_ids``: the member rows of the person its linked row
    (``left_member_id``, ``successor_member_id``) belongs to (``person_members``), every session of the legislature;
    None where the side is not linked. ``left_person`` / ``successor_person``: whether the persons table placed the
    linked row (else the linked row alone, and the member's other rows by name: an index without persons, a row the
    persons step has not seen)."""
    linked = sorted({c[k] for c in changes for k in ("left_member_id", "successor_member_id") if c.get(k) is not None})
    rows_of: dict[int, set[int]] = {i: {i} for i in linked}
    placed: set[int] = set()
    if linked:
        try:
            q = ",".join("?" * len(linked))
            for mid, other in con.execute(
                f"SELECT a.member_id, b.member_id FROM person_members a JOIN person_members b ON b.person_id = a.person_id"
                f" WHERE a.member_id IN ({q})",
                linked,
            ):
                rows_of[mid].add(other)
                placed.add(mid)
        except sqlite3.OperationalError:  # an index built before the persons table
            pass
    for c in changes:
        for side in ("left", "successor"):
            mid = c.get(f"{side}_member_id")
            c[f"{side}_ids"] = rows_of.get(mid, set()) if mid is not None else None
            c[f"{side}_person"] = mid in placed


def _same_member(name: str, other: str | None) -> bool:
    """One member by surname and first given name, the way ``member_changes`` matches them (an OCR's letter slip in
    the given name allowed: "Rlijah Allen" is Elijah Allen), a title of honour and degree off ("Dr. Andrew "Andy"
    Wilkinson Nichols, M.D.", the State Library's form). "Mrs." is kept: a widow printed by her husband's initials is
    not her husband ("Mrs. W. G. Rosenbaum", 1949)."""
    if not other:
        return False
    from azlex_tools.journals import member_changes

    name, other = member_changes.note_name(name), member_changes.note_name(other)
    return member_changes._given(name)[0] == member_changes._given(other)[0] != "" and member_changes.given_agree(name, other)


def _own_given(name: str | None) -> list[str]:
    """A name's given names as ``member_changes`` compares them: folded, a title, degree and quoted nickname off."""
    from azlex_tools.journals import member_changes

    return member_changes._bare_given(member_changes.bare_name(name or ""))


def _successor_party(own: str | None, predecessor: str | None, how: str | None) -> tuple[str | None, str | None, str | None]:
    """(party, party_source, party_note) of an appointed successor: the party a roster prints for them ("roster"), else
    the member's they replaced ("predecessor": a county board appoints from the departed member's party). Where the
    roster's differs from the predecessor's, the roster's, the difference noted. Not for a successor seated after a
    contest or elected in a recall, who was not appointed."""
    if own:
        note = (
            f"the roster prints {own}; the predecessor's party was {predecessor}" if predecessor and predecessor != own else None
        )
        return own, "roster", note
    if predecessor and how not in ("contest", "recalled"):
        return predecessor, "predecessor", None
    return None, None, None


def _ocr_variant(printed: str, spelled: str) -> bool:
    """Whether a printed name and a source's are one member only by the OCR-slip allowance: the first given names'
    initials differ ("Rlijah" / "Elijah"), the names a letter or so apart. Not a widow printed by her husband's
    initials, whom the index links by the change ("Mrs. W. G. Rosenbaum" is not a misreading of Edwynne)."""
    import difflib

    from azlex_tools.journals import member_changes

    a, b = member_changes._given(printed)[1], member_changes._given(spelled)[1]
    if not a or not b:
        return False
    x, y = member_changes.fold_name(a[0]), member_changes.fold_name(b[0])
    return x[:1] != y[:1] and len(x) >= 4 and len(y) >= 4 and difflib.SequenceMatcher(None, x, y).ratio() >= 0.8


def _partial_from_changes(members: list[dict], changes: list[dict], ids: list[int] | None = None) -> None:
    """A member's partial_term from the member changes the journals and Richards' History give: left_mid_term with how,
    the day and replaced_by on the one who left; joined_mid_term with replaced and the days on the successor. These
    are the sources' facts (inferred false), and replace an inference from a roster note (``_member_partial``,
    ``_replacements``) for the member they name. ``ids``: the members' row ids, in order: a side the index linked
    (``_side_rows``) is the member whose row it names, whatever the spelling ("Sarah Liguori" for the 2024 roster's
    "LIGOURI, Sarah"); a side not linked, the member of the name (``_same_member``)."""
    row_ids = ids if ids is not None and len(ids) == len(members) else [None] * len(members)

    def mine(m: dict, mid: int | None, c: dict, side: str) -> bool:
        if c["chamber"] != m["chamber"]:
            return False
        linked = c.get(f"{side}_ids")
        if linked is not None and mid is not None:
            if mid in linked:
                return True
            other = c.get("successor_ids" if side == "left" else "left_ids") or set()
            if c.get(f"{side}_person") or mid in other:
                return False  # the person's rows are known, or the row is the change's other side
        return _same_member(m["name"], c[f"{side}_name"])

    for m, mid in zip(members, row_ids, strict=True):
        mine_left = [c for c in changes if mine(m, mid, c, "left")]
        mine_in = [c for c in changes if mine(m, mid, c, "successor")]
        # a change whose two sides both fit the member's name (M. J. Francis, died 1931, and his widow Mary Francis,
        # who took his seat: "M." fits both): the side whose given names are the member's own
        for c in [c for c in mine_left if c in mine_in]:
            own = _own_given(m["name"])
            left_own, in_own = own == _own_given(c["left_name"]), own == _own_given(c["successor_name"])
            if left_own and not in_own:
                mine_in.remove(c)
            elif in_own and not left_own:
                mine_left.remove(c)
        if not mine_left and not mine_in:
            continue
        # a roster's OCR slip in the given name ("Rlijah Allen"), matched only by the tolerant rule: the spelling both
        # sources agree on is shown, the printed form kept as name_printed
        agreed = next((c for c in mine_left + mine_in if c["source"] == "both"), None)
        if agreed is not None:
            spelled = agreed["left_name"] if agreed in mine_left else agreed["successor_name"]
            if spelled and _ocr_variant(m["name"], spelled):
                m.setdefault("name_printed", m["name"])
                m["name"] = spelled
        pt: dict = {"inferred": False, "joined_mid_term": bool(mine_in), "left_mid_term": bool(mine_left),
                    "note": m.get("note") or ""}  # fmt: skip
        if mine_in:
            c = mine_in[0]
            pt.update({"replaced": c["left_name"], "appointed_date": c["appointed_date"], "seated_date": c["seated_date"],
                       "source": c["source"]})  # fmt: skip
            before = next(
                (o for o, oid in zip(members, row_ids, strict=True) if o is not m and mine(o, oid, c, "left")),
                None,
            )
            party, source, note = _successor_party(m.get("party"), (before or {}).get("party"), c["how"])
            if party:
                m["party"] = party
                pt["party_source"] = source
            if note:
                pt["party_note"] = note
        if mine_left:
            c = mine_left[-1]
            pt.update({"how": c["how"], "left_date": c["left_date"], "source": c["source"],
                       **({"replaced_by": c["successor_name"]} if c["successor_name"] else {})})  # fmt: skip
        m["partial_term"] = pt


def _seat_changes(
    con: sqlite3.Connection, slug: str, members: list[dict], changes: list[dict], roster_from: str | None = None
) -> list[dict]:
    """A special session with no roster of its own, given the regular session's: the seats that changed hands by then.
    A change counts where its session (the successor's seating, else the leave) convened no later than this one, or,
    for a change the sources give no session, where its day is no later than this session's sine die. Each leaver's
    row is marked present false with not_member {how, date}; each successor is added as a row (added true) with
    fills {person_id, name} of the leaver, the same fields as a roster row. A change the borrowed roster already
    shows is not one since it: a successor seated by the roster's own session's start, or already a row of it (Frank
    W. Beer, on the 1933 regular roster for J. Lee Loveless); nor is one whose leaver is on no row. Returns the
    changes applied, ISO dates."""
    here = con.execute("SELECT convened, sine_die FROM sessions WHERE slug = ?", (slug,)).fetchone()
    if not here:
        return []
    convened = {r[0]: r[1] for r in con.execute("SELECT slug, convened FROM sessions")}
    start = convened.get(roster_from or "") or ""
    applied = []
    for c in changes:
        if start and c["seated_date"] and c["seated_date"] <= start:
            continue
        if c["session_slug"] in convened:
            ok = (convened[c["session_slug"]] or "") <= (here["convened"] or "")
        else:
            day = c["seated_date"] or c["left_date"]
            # a session not adjourned (sine_die NULL) is open-ended
            ok = bool(day and day <= (here["sine_die"] or "9999-12-31"))
        if ok:
            applied.append(c)

    def person(member_id: int | None) -> str | None:
        if member_id is None:
            return None
        try:
            r = con.execute(
                "SELECT p.key FROM person_members pm JOIN persons p ON p.id = pm.person_id WHERE pm.member_id = ?", (member_id,)
            ).fetchone()
        except sqlite3.OperationalError:
            return None
        return r[0] if r else None

    leg_m = re.match(r"(\d+)", slug)
    leg = int(leg_m.group(1)) if leg_m else 0

    def party(member_id: int | None, name: str = "", chamber: str = "", county: str | None = None) -> str | None:
        """The successor's party as a roster prints it for the same person: their rows linked as one person, else, for
        a successor on no roster of this legislature (most appointees), the same name in the same chamber and county
        on the next three legislatures' rosters (Daniel E. Rienhardt, Senate 1934, again in 1937-1940)."""
        if member_id is None:
            if not name:
                return None
            later = [
                r["party"]
                for r in con.execute(
                    "SELECT name, party, counties, session_slug FROM members WHERE chamber = ? AND party IS NOT NULL"
                    " AND CAST(session_slug AS INTEGER) BETWEEN ? AND ?",
                    (chamber, leg + 1, leg + 3),
                )
                if _same_member(r["name"], name) and (not county or not r["counties"] or county in r["counties"])
            ]
            return max(set(later), key=later.count) if later else None
        try:
            r = con.execute(
                "SELECT m.party, COUNT(*) n FROM person_members a JOIN person_members b ON b.person_id = a.person_id"
                " JOIN members m ON m.id = b.member_id WHERE a.member_id = ? AND m.party IS NOT NULL"
                " GROUP BY m.party ORDER BY n DESC LIMIT 1",
                (member_id,),
            ).fetchone()
        except sqlite3.OperationalError:
            r = None
        if r:
            return r[0]
        r = con.execute("SELECT party FROM members WHERE id = ?", (member_id,)).fetchone()
        return r[0] if r else None

    out = []
    for c in applied:
        leaver = next(
            (
                m
                for m in members
                if m["chamber"] == c["chamber"] and m.get("present", True) and _same_member(m["name"], c["left_name"])
            ),
            None,
        )
        printed = bool(c["successor_name"]) and any(
            m["chamber"] == c["chamber"] and not m.get("added") and _same_member(m["name"], c["successor_name"]) for m in members
        )
        if leaver is not None and printed:
            # leaver and successor both rows of the lent roster (Russell Bowers, from the record of the change, beside
            # Marilyn Jarrett, 2001): the leaver gone by this session, the successor already shown
            leaver["present"] = False
            leaver["not_member"] = {"how": c["how"], "date": c["left_date"], "by": c["seated_date"]}
            continue
        if leaver is None or printed:
            continue  # the roster already shows it, or does not show the seat's member: nothing to mark
        leaver["present"] = False
        # (the day the member left where a source gives it; by: the day the successor was seated)
        leaver["not_member"] = {"how": c["how"], "date": c["left_date"], "by": c["seated_date"]}
        left = {"person_id": leaver.get("person_id") or person(c["left_member_id"]), "name": c["left_name"]}
        county = leaver.get("counties") or c["county"]  # the seat's county as the roster prints it, over a source's
        if c["successor_name"]:
            own = party(c["successor_member_id"], c["successor_name"], c["chamber"], county)
            p_party, p_source, p_note = _successor_party(own, leaver.get("party"), c["how"])
            row = {
                "chamber": c["chamber"],
                "name": c["successor_name"],
                "party": p_party,
                "party_source": p_source,
                "district": leaver.get("district")
                if c["district"] is None
                else int(re.sub(r"\D", "", c["district"]) or 0) or None,
                "counties": county,
                "home": None,
                "note": None,
                "role": None,
                "node_id": None,
                "page": None,
                "person_id": person(c["successor_member_id"]),
                "member_id": c["successor_member_id"],
                "added": True,
                "fills": left,
                "partial_term": {
                    "inferred": False,
                    "joined_mid_term": True,
                    "left_mid_term": False,
                    "note": "",
                    "replaced": c["left_name"],
                    "appointed_date": c["appointed_date"],
                    "seated_date": c["seated_date"],
                    "source": c["source"],
                    **({"party_source": p_source} if p_source else {}),
                    **({"party_note": p_note} if p_note else {}),
                },  # fmt: skip
            }
            members.append(row)
        out.append(
            {
                "chamber": c["chamber"],
                "county": county,
                "district": c["district"],
                "left": left,
                "how": c["how"],
                "left_date": c["left_date"],
                "successor": {"person_id": person(c["successor_member_id"]), "name": c["successor_name"]}
                if c["successor_name"]
                else None,
                "appointed_date": c["appointed_date"],
                "seated_date": c["seated_date"],
                "session_slug": c["session_slug"],
                "source": c["source"],
                "refs": json.loads(c["refs"] or "[]"),
            }
        )
    return out


def _roster_session(con: sqlite3.Connection, slug: str) -> str | None:
    """The session of the same legislature whose printed roster stands for one with none (most are special
    sessions, printed in a pamphlet without a roster): the latest convened before it, else the first after. The
    legislature is the slug's ("34th-legislature-1st-special-session"), and a session without a convening date
    is placed at the start of its year."""
    m = re.match(r"(\d+)(?:st|nd|rd|th)-legislature-", slug)
    if not m:
        return None
    when = lambda r: r["convened"] or f"{r['year']}-01-01"
    rows = con.execute(
        "SELECT slug, year, convened FROM sessions WHERE slug LIKE ? AND slug != ?"
        " AND EXISTS (SELECT 1 FROM members WHERE session_slug = sessions.slug)",
        (f"{m.group(0)}%", slug),
    ).fetchall()
    rows = sorted(rows, key=when)
    own = con.execute("SELECT year, convened FROM sessions WHERE slug = ?", (slug,)).fetchone()
    before = [r["slug"] for r in rows if own and when(r) <= when(own)]
    return before[-1] if before else (rows[0]["slug"] if rows else None)


def _from_sibling(con: sqlite3.Connection, slug: str, members: list[dict], cols: str = "") -> list[dict]:
    """A district the session's printed roster lists short of the same legislature's nearest fuller roster (a roster
    page lost from the scan: 1974's districts 24-30; a name the OCR did not read), filled from that roster: each
    member it lists there under a surname this session's district lacks, marked ``roster_from`` with a note.

    Only a member seated in this session is filled: not one who joined after its sine die (a later roster's
    successor: 2021's Teresa Martinez, seated 2021-11-01, for Bret Roberts), nor one who left before it convened (Sam
    Lena, who declined the oath in 1975, is not a 1976 member), nor one an earlier roster lists in a district where a
    member joined mid-term (2011's Russell Pearce, recalled, beside Jerry Lewis); a joining the sources do not date
    is not taken as in the session. Every member this session's roster prints holds a seat here, a member who left
    after the session too (Bret Roberts, resigned 2021-09-30)."""
    m = re.match(r"(\d+)(?:st|nd|rd|th)-legislature-", slug)
    if not m:
        return []
    when = lambda r: r["convened"] or f"{r['year']}-01-01"  # noqa: E731
    own = con.execute("SELECT year, convened, sine_die FROM sessions WHERE slug = ?", (slug,)).fetchone()
    if not own:
        return []
    # a session not adjourned (convened, no sine die) is open-ended
    start, end = when(own), own["sine_die"] or ("9999-12-31" if own["convened"] else f"{own['year']}-12-31")
    sibs = sorted(
        con.execute(
            "SELECT slug, year, convened FROM sessions WHERE slug LIKE ? AND slug != ?"
            " AND EXISTS (SELECT 1 FROM members WHERE session_slug = sessions.slug)",
            (f"{m.group(0)}%", slug),
        ).fetchall(),
        key=lambda r: abs((int(when(r)[:4]) * 400 + int(when(r)[5:7]) * 31 + int(when(r)[8:10]))
                          - (int(when(own)[:4]) * 400 + int(when(own)[5:7]) * 31 + int(when(own)[8:10]))),
    )  # fmt: skip

    def seated(x: dict) -> bool:
        # a seat's holder on another roster: not a member who left mid-term (a later roster lists the departed beside
        # their successors: 2024's LD5 prints four for two seats)
        return not (x.get("partial_term") or {}).get("left_mid_term")

    # this session's own members all hold its seats, a member who left after it ended too
    have = collections.Counter((x["chamber"], x["district"]) for x in members)
    # the legislature's mid-term changes, by member: the dates a member joined and left
    leg = m.group(0)
    starts: dict[int, list[str | None]] = collections.defaultdict(list)
    ends: dict[int, list[str | None]] = collections.defaultdict(list)
    for c in con.execute(
        "SELECT mc.left_member_id, mc.successor_member_id, mc.left_date, mc.appointed_date, mc.seated_date,"
        " s.convened FROM member_changes mc LEFT JOIN sessions s ON s.slug = mc.session_slug"
        " WHERE mc.session_slug LIKE ?",
        (f"{leg}%",),
    ):
        # the day a successor was seated, else the latest earlier step a source dates, else the session the change
        # is filed under; the day a member left, else the day the successor was seated
        if c[1] is not None:
            starts[c[1]].append(c[4] or max([d for d in (c[3], c[2]) if d], default=None) or c[5])
        if c[0] is not None:
            ends[c[0]].append(c[2] or c[4] or c[3])

    def same_person(mid: int) -> list[int]:
        # the member's entries in the other sessions of the legislature (a change names one of them)
        return [
            r[0]
            for r in con.execute(
                "SELECT pm2.member_id FROM person_members pm JOIN person_members pm2 ON pm2.person_id = pm.person_id"
                " WHERE pm.member_id = ?",
                (mid,),
            )
        ] or [mid]

    def in_session(x: dict, later: bool, joiners: set) -> bool:
        ids = same_person(x["id"])
        joined = [d for i in ids for d in starts.get(i, [])]
        left = [d for i in ids for d in ends.get(i, [])]
        if any(d and d < start for d in left):
            return False  # gone before the session convened
        if joined or (x.get("partial_term") or {}).get("joined_mid_term"):
            # a successor: seated by the session's end, as a source dates it
            return bool(joined) and all(d and d <= end for d in joined)
        # an earlier roster's member in a district where someone joined mid-term may be the one replaced
        return later or (x["chamber"], x["district"]) not in joiners

    # every name the district has, whole and folded: a surname is looked for inside them, so "DE LOS SANTOS, Oscar"
    # finds "Oscar De Los Santos" (its last word alone, "Santos", is not his surname)
    names: dict[tuple, list[str]] = {(x["chamber"], x["district"]): [] for x in members}
    for x in members:
        names[(x["chamber"], x["district"])] += [fold(x["name"]), fold(x.get("name_printed") or "")]
    added: list[dict] = []
    for sib in sibs:
        rows = _member_partial(
            _rows(
                con,
                "SELECT id, chamber, name, party, district, counties, home, note, role, node_id, page FROM members"
                " WHERE session_slug = ? ORDER BY chamber DESC, district, id",
                (sib["slug"],),
            )
        )
        theirs = collections.Counter((x["chamber"], x["district"]) for x in rows if seated(x))
        later = when(sib) > start
        joiners = {
            (x["chamber"], x["district"])
            for x in rows
            if (x.get("partial_term") or {}).get("joined_mid_term") or any(i in starts for i in same_person(x["id"]))
        }
        for x in rows:
            k = (x["chamber"], x["district"])
            if x["district"] is None or theirs[k] <= have[k] or not seated(x):
                continue
            if not in_session(x, later, joiners):
                continue
            n = x.get("name_printed") or x["name"]
            sur = fold(n.split(",")[0] if "," in n else (n.split() or [""])[-1])
            if sur and any(re.search(rf"\b{re.escape(sur)}\b", n) for n in names.setdefault(k, [])):
                continue
            x.pop("partial_term", None)
            x["roster_note"], x["note"] = (
                x["note"],
                (
                    f"not in this session's printed roster (a page lost from the scan, or a name not read); from the "
                    f"roster of {session_name(sib['slug']).removeprefix('the ')}"
                ),
            )
            x["roster_from"] = sib["slug"]
            added.append(x)
            have[k] += 1
            names[k].append(fold(x["name"]))
        if added:
            break  # the nearest session that fills anything
    return added


def get_legislature(
    con: sqlite3.Connection,
    year_or_slug,
    chamber: str | None = None,
    district: int | None = None,
    party: str | None = None,
    include_officials: bool = True,
) -> dict:
    """The members, elected officials and governor of a session (or of each session of a year), as the
    Session Laws list them, with each chamber's seats and the members serving (a replaced member marked).
    ``include_officials=False`` leaves out the officials, volumes, page citations and governor's message heading."""
    slugs = _sessions_for(con, year_or_slug)
    out = []
    for slug in slugs:
        where = ["session_slug = ?"]
        params: list[str | int] = [slug]
        if chamber:
            where.append("chamber = ?")
            params.append({"upper": "senate", "lower": "house"}.get(chamber.lower(), chamber.lower()))
        if district is not None:
            where.append("district = ?")
            params.append(int(district))
        if party:
            where.append("party = ?")
            params.append(party.upper()[:1])
        roster_from = None
        if not con.execute("SELECT 1 FROM members WHERE session_slug = ? LIMIT 1", (slug,)).fetchone():
            roster_from = _roster_session(con, slug)  # no roster printed for the session: the same legislature's
            params[0] = roster_from or slug
        members = _member_partial(
            _rows(
                con,
                "SELECT id, chamber, name, party, district, counties, home, note, role, node_id, page"
                " FROM members WHERE " + " AND ".join(where) + " ORDER BY chamber DESC, district, id",
                params,
            )
        )
        if roster_from is None:
            # filled against the whole roster, then filtered: the same members with and without a filter
            whole = members if len(where) == 1 else _member_partial(
                _rows(
                    con,
                    "SELECT id, chamber, name, party, district, counties, home, note, role, node_id, page"
                    " FROM members WHERE session_slug = ? ORDER BY chamber DESC, district, id",
                    (slug,),
                )
            )  # fmt: skip
            members += [
                x
                for x in _from_sibling(con, slug, whole)
                if (not chamber or x["chamber"] == params[1])
                and (district is None or x["district"] == int(district))
                and (not party or x["party"] == party.upper()[:1])
            ]
        member_ids = [m.pop("id") for m in members]
        _persons_of(con, member_ids, members)  # each member's person_id (get_person)
        for m in members:
            m.setdefault("person_id", None)
        if not chamber and district is None and not party:
            _replacements(con, cast(str, params[0]), members)
        changes = _legislature_changes(con, slug)
        _partial_from_changes(members, changes, member_ids)  # the sources' facts, over a note's inference
        seat_changes = (
            _seat_changes(con, slug, members, changes, roster_from)
            if roster_from is not None and changes and not chamber and district is None and not party
            else []
        )
        offs = _names(
            _rows(
                con,
                "SELECT body, office, name, party, district, note, source_pages, year FROM officials WHERE session_slug = ? ORDER BY id",
                (slug,),
            )
        )
        try:  # an official filled from a journal's officers page cites it ("38778 p3"); one read from the Session Laws' list, none
            journal_nodes = {str(n) for (n,) in con.execute("SELECT node_id FROM journals WHERE session_slug = ?", (slug,))}
        except sqlite3.OperationalError as e:  # an index built before the table
            _schema_gap(e)
            journal_nodes = set()
        for o in offs:
            refs_o = json.loads(o.pop("source_pages", None) or "[]")
            o["journal_page"] = next((r for r in refs_o if str(r).split(" ")[0] in journal_nodes), None)
        _official_persons(con, offs)  # the legislator an official was, before or after, as find_person links them
        for o in offs:
            o.pop("year", None)
        msg = con.execute(
            "SELECT title, governor, governor_from, date FROM governor_messages WHERE session_slug = ?", (slug,)
        ).fetchone()
        sess = con.execute("SELECT * FROM sessions WHERE slug = ?", (slug,)).fetchone()
        # the message's governor gave the session's opening address; the officials list is printed at or after the
        # session and can name a successor
        from_msg = msg["governor"] if msg and msg["governor_from"] in ("heading", "signature") else None
        listed = [o for o in offs if o["office"] == "Governor"]
        governor = from_msg or next((o["name"] for o in listed), None) or (msg["governor"] if msg else None)
        governor_from = (
            "opening message"
            if from_msg
            else "officials list"
            if listed
            else "opening message (governor from the officials list)"
            if governor
            else None
        )
        # the governor can change in a session (1978: Bolin died in March; 1988: Mecham removed in April; 2009:
        # Napolitano left in January): who else held the office then, as the officials list notes it and as the
        # veto letters are signed
        signers = _veto_signers(con, slug)
        surname = lambda n: (n or "").split()[-1].lower() if n else ""  # noqa: E731
        governor_note = None
        if not governor:
            # no message or officials list names the session's governor: the one who signed its veto letters, else
            # the one name signed as governor in its volumes (1937's special sessions, Stanford's proclamations)
            governor, governor_from, governor_note = _governor_from_signatures(con, slug, signers)
        others = [o for o in listed if surname(o["name"]) != surname(governor)] + [
            v for v in signers if surname(v["name"]) != surname(governor)
        ]
        if others:
            governor_note = (
                (
                    f"The governor named is the one {'who gave the opening message' if from_msg else 'the officials list names'}; "
                    if governor
                    else "No opening message or officials list of the session names its governor; "
                )
                + (
                    "the officials list names "
                    + ", ".join(o["name"] + (f" ({o['note']})" if o.get("note") else "") for o in listed)
                    + "; "
                    if len(listed) > 1 or (listed and surname(listed[0]["name"]) != surname(governor))
                    else ""
                )
                + (
                    "the veto letters are signed by "
                    + ", ".join(
                        f"{v['name']} ({v['letters']} letter{'s' if v['letters'] != 1 else ''}, {v['first']} to {v['last']})"
                        for v in signers
                    )
                    if signers
                    else "no veto letter's signer is read"
                )
                + "."
            )
        try:  # the Session Laws volumes that print the session, each an Arizona Memory item
            vols = [
                dict(v)
                for v in con.execute(
                    "SELECT title, source_url, page_count FROM volumes WHERE session_slug = ? ORDER BY dir", (slug,)
                )
            ]
        except sqlite3.OperationalError as e:  # an index built before the volumes table
            _schema_gap(e)
            vols = []
        # unfiltered, a session printed in a volume is kept without a roster, for its dates and volume
        if not members and not offs and not msg and (not vols or chamber or district is not None or party):
            continue
        refs = [f"{m['node_id']} p{m['page']}" for m in members if m.get("node_id") and m.get("page") is not None]
        refs += [
            ref
            for (sp,) in con.execute("SELECT DISTINCT source_pages FROM officials WHERE session_slug = ?", (slug,))
            for ref in json.loads(sp or "[]")
        ]
        try:  # a role from a journal's leadership page (azlex_tools.journals.journal_members)
            refs += [r for (r,) in con.execute("SELECT DISTINCT source_page FROM role_sources WHERE session_slug = ?", (slug,))]
        except sqlite3.OperationalError as e:  # an index built before the table
            _schema_gap(e)
            pass
        cites = _page_citations(con, slug, refs)
        try:  # a roster read from azleg.gov's member roster page (azlex_tools.people.member_roster): the captures
            captures = [
                dict(r)
                for r in con.execute(
                    "SELECT DISTINCT captured, wayback_url FROM roster_captures WHERE session_slug = ? ORDER BY captured",
                    (params[0],),
                )
            ]
        except sqlite3.OperationalError as e:  # an index built before the table
            _schema_gap(e)
            captures = []
        cites += [citations.member_roster(c["wayback_url"], c["captured"]) for c in captures]
        out.append(
            {
                "session_slug": slug,
                "session": _session_row(sess) if sess else None,
                "governor": governor,
                "governor_from": governor_from,
                "governor_person_id": _governor_person(con, governor, sess["year"] if sess else None),
                "veto_signers": signers,
                "governor_note": governor_note,
                "citations": cites,
                "volumes": vols,
                "members": members,
                "roster_from": roster_from if members else None,
                "seat_changes": seat_changes,
                "roster_captured": max((c["captured"] for c in captures), default=None) if members else None,
                "counts": {c: sum(m["chamber"] == c for m in members) for c in ("senate", "house")},
                # the chambers' size (30 senators and 60 representatives since the 1966 reapportionment; earlier
                # sizes are not given), and the members serving: those listed less the ones who left mid-term
                # (replaced, or a seat left vacant) -- counts is everyone who served
                "seats": {"senate": 30, "house": 60} if (sess and (sess["year"] or 0) >= 1967) else None,
                # (at a special session whose seat changes are applied, the members present then: a member who left
                # later in the legislature still served at it)
                "serving": {
                    c: sum(
                        m["chamber"] == c and m.get("present", True) and (bool(seat_changes) or _serving(m, members))
                        for m in members
                    )
                    for c in ("senate", "house")
                },
                "officials": offs,
                "governor_message": dict(msg) if msg else None,
            }
        )
    district_gap = []
    if district is not None and not any(s["members"] for s in out):
        # a district asked of a year whose roster records none (members elected by county, before 1967)
        with_districts = [y for (y,) in con.execute(
            "SELECT year FROM members GROUP BY year HAVING COUNT(district) * 2 > COUNT(*)")]  # fmt: skip
        years = asked_years(con, year_or_slug) or []
        if said := not_covered(with_districts, "members' districts", years, why="members were elected by county"
                               if years and max(years) < 1967 else ""):  # fmt: skip
            district_gap.append(caveat("not_found", said.replace("there are none", "no member sat for the district")
                                       + " Ask without the district (each member's counties are given)."))  # fmt: skip
    if not out:
        filtered = chamber or district is not None or party
        return {
            "result": None,
            "coverage": {},
            "caveats": (district_gap or [caveat(
                "not_found", f"No {'member matches' if filtered else 'roster or officials'} for {year_or_slug}.")])
            + [caveat("parser_recall", _roster_gaps(con))],
        }  # fmt: skip
    caveats = [
        *district_gap,
        caveat(
            "ocr_text",
            "Names are as printed and read by OCR; check a spelling against the page before relying on it. "
            "The lists are the volume's, printed at or after the session, and may show a successor.",
        ),
    ]
    unlisted = [s["session_slug"] for s in out if not s["members"] and not s["officials"]]
    if unlisted and not (chamber or district or party):
        caveats.append(caveat("not_found", f"No roster or officials list is held for {', '.join(unlisted)}."))
    borrowed = [f"{s['session_slug']} (from {s['roster_from']})" for s in out if s["roster_from"]]
    if borrowed:
        with_changes = [s for s in out if s["roster_from"] and s.get("seat_changes")]
        caveats.append(
            caveat(
                "roster_from_other_session",
                "No roster is printed for " + ", ".join(borrowed) + "; the members are the same legislature's roster"
                " from that session. "
                + (
                    "The seats that changed hands between the two sessions are listed as seat changes."
                    if len(with_changes) == len(borrowed)
                    else "A seat filled or vacated between the two sessions is not shown"
                    + (" unless it is listed as a seat change." if with_changes else ".")
                ),
            )
        )
    changed = [s["session_slug"] for s in out if s.get("seat_changes")]
    if changed:
        caveats.append(
            caveat(
                "seat_changes_from_journals",
                "This special session has no roster of its own: the members are the same legislature's printed roster"
                " with the seats that changed hands by then, who left (marked as no longer a member) and who succeeded"
                " (added, not printed on a roster), from the journals and Richards' History of the Arizona State"
                " Legislature.",
            )
        )
    captured = [f"{s['session_slug']} (captured {s['roster_captured']})" for s in out if s["roster_captured"]]
    if captured:
        caveats.append(
            caveat(
                "roster_as_captured",
                "No Session Laws roster or journal is held for " + ", ".join(captured) + "; the members are azleg.gov's"
                " member roster as the Wayback Machine captured it, with no home or county. A seat filled or vacated"
                " after the capture is not shown; a member who took a seat in between has the two captures' dates.",
            )
        )
    short = [
        s["session_slug"]
        for s in out
        if s["members"]
        and not (chamber or district or party)
        and (s["counts"]["senate"] < 30 or s["counts"]["house"] < 60)
        and s["members"][0]["district"] is not None
    ]
    if short:
        caveats.append(
            caveat(
                "parser_recall",
                "Fewer members were read than the chambers seat in: " + ", ".join(short) + ". " + _roster_gaps(con),
            )
        )
    if not include_officials:  # the members only: the session-level lists left out, after the caveats read them
        for s in out:
            for k in ("officials", "volumes", "citations", "governor_message"):
                s.pop(k, None)
        return {
            "result": {"sessions": out},
            "coverage": {
                "roster_gaps": _roster_gaps(con),
                "filtered": {"officials": "left out, with the volumes, the page citations and the governor's message heading"},
            },
            "caveats": caveats,
        }
    return {"result": {"sessions": out}, "coverage": {"roster_gaps": _roster_gaps(con)}, "caveats": caveats}


def _persons_of(con: sqlite3.Connection, member_ids: list[int], members: list[dict]) -> list[dict]:
    """The persons (``azlex_tools.people.persons``) the member rows belong to, each row given its ``person_id``; [] in an
    index built before the persons table."""
    try:
        pm = {
            r[0]: r[1]
            for r in con.execute(
                f"SELECT member_id, person_id FROM person_members WHERE member_id IN ({','.join('?' * len(member_ids))})",
                member_ids,
            )
        }
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return []
    ids = sorted(set(pm.values()))
    if not ids:
        return []
    rows = _rows(
        con,
        f"SELECT id, key AS person_id, name, first_year, last_year, legislatures FROM persons WHERE id IN ({','.join('?' * len(ids))})"
        " ORDER BY first_year, key",
        ids,
    )
    homes = _person_homes(con, [r["id"] for r in rows])
    for r in rows:
        if homes.get(r["id"]):
            r["homes"] = homes[r["id"]]
    key_of = {r.pop("id"): r["person_id"] for r in rows}
    for mid, m in zip(member_ids, members, strict=True):
        m["person_id"] = key_of.get(pm.get(mid))
    return _names(rows)


_KNOWN_HOMES: dict[tuple, set[str]] = {}


def _person_homes(con: sqlite3.Connection, person_ids: list[int]) -> dict[int, list[str]]:
    """Each person's homes over their roster rows, most printed first, a variant the OCR misread folded into the home
    it nearly spells ("SUpPETIOT", "SUPETT" into Superior; "Gllend" into Glendale): one printed less often, starting
    with the same letter and at least 0.55 alike, unless it is itself a place the rosters give four or more people
    (Prescott Valley beside Prescott)."""
    import collections
    from difflib import SequenceMatcher

    if not person_ids:
        return {}
    key = _file_key(con)  # an in-memory index is read each time: ("", 0) had been every one's key
    known = _KNOWN_HOMES.get(key or ("",)) if key is not None else None
    if known is None:
        _KNOWN_HOMES.clear()
        people = {
            h.strip().lower(): n
            for h, n in con.execute(
                "SELECT m.home, COUNT(DISTINCT pm.person_id) FROM members m JOIN person_members pm ON pm.member_id = m.id"
                " WHERE m.home IS NOT NULL GROUP BY m.home"
            )
        }
        # a place four or more people give, unless it is a misreading of one three times as common ("tueson")
        common = sorted(people.items(), key=lambda kv: -kv[1])
        known = {
            h
            for h, n in common
            if n >= 4
            and not any(m >= 3 * n and SequenceMatcher(None, h, o).ratio() >= 0.8 for o, m in common if o != h and m >= 12)
        }
        _KNOWN_HOMES[key or ("",)] = known
    by: dict[int, collections.Counter] = collections.defaultdict(collections.Counter)
    q = (
        "SELECT pm.person_id, m.home FROM person_members pm JOIN members m ON m.id = pm.member_id"
        f" WHERE pm.person_id IN ({','.join('?' * len(person_ids))}) AND m.home IS NOT NULL AND TRIM(m.home) != ''"
    )
    for pid, home in con.execute(q, person_ids):
        by[pid][home.strip()] += 1
    letters = lambda h: re.sub(r"[^a-z ]", "", h.lower()).strip()
    out = {}
    for pid, counts in by.items():
        kept: list[str] = []
        for home, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
            h = letters(home)
            near = next(
                (
                    k
                    for k in kept
                    if (h[:1] == letters(k)[:1] and SequenceMatcher(None, h, letters(k)).ratio() >= 0.55)
                    or SequenceMatcher(None, h, letters(k)).ratio() >= 0.8  # "zGlendale", "LUCSON", "Uma"
                    or h.endswith(" " + letters(k))  # "Gen Del Tucson", "Box Globe"
                    or letters(k).endswith(" " + h)
                    or (len(h) >= 4 and letters(k).startswith(h))  # cut short: "Coolid"
                ),
                None,
            )
            if near is not None and (letters(near).startswith(h) or h.startswith(letters(near))):
                if len(h) > len(letters(near)):  # one cut short of the other ("Coolid", Coolidge): the whole name
                    kept[kept.index(near)] = home
            elif near is not None and home.lower() in known and near.lower() not in known:
                kept[kept.index(near)] = home  # the place's own spelling over a misreading printed more often
            elif near is None or home.lower() in known:
                if not any(letters(k) == h for k in kept):
                    kept.append(home)
        folded = collections.Counter()  # how often each home is printed, whatever its case ("YUMA" and "Yuma" are one)
        for home, n in counts.items():
            folded[letters(home)] += n
        # a scrap where the person has a home besides: two or three letters, or a dot leader read as letters
        from azlex_tools.people.rosters import _leader_word

        # the home's own case: a leader's test starts with all-lowercase, which a lowercased home always was
        cased = lambda h: re.sub(r"[^A-Za-z ]", "", h).strip()
        real = [k for k in kept if k.lower() in known or (len(letters(k).replace(" ", "")) > 3 and not _leader_word(cased(k)))]
        # an unknown spelling as like a known home of theirs as an OCR misread is ("LUCSOR" beside Tucson): the known one
        real = [
            k
            for k in real
            if k.lower() in known
            # a misreading is printed less often than the home it spells: never the person's most printed home (Lupe
            # Contreras, Avondale 12 times, Chandler once, had been served Chandler alone)
            or not any(
                o.lower() in known
                and folded[letters(o)] > folded[letters(k)]
                # as an OCR misread is: the first letter kept ("LUCSOR" for Tucson is the exception, 0.8 alike), not
                # another place of the same ending (Avondale beside Glendale: Quezada's)
                and (
                    (letters(k)[:1] == letters(o)[:1] and SequenceMatcher(None, letters(k), letters(o)).ratio() >= 0.6)
                    or SequenceMatcher(None, letters(k), letters(o)).ratio() >= 0.8
                )
                for o in real
                if o != k
            )
        ]
        # an unknown place in capitals beside another home is the OCR's ("PODER", "TES COLL", "DATKET"): rosters print
        # a home in its own case
        if len(real) > 1:
            top = max(real, key=lambda k: folded[letters(k)])
            real = [k for k in real if k == top or k.lower() in known or not k.replace(" ", "").isupper()] or real
        out[pid] = [k.strip(" _.,-") for k in (real or kept)]
    return out


def _governor_person(con: sqlite3.Connection, name: str | None, year: int | None) -> str | None:
    """The session's governor as a person of the index, where one legislator person's names fit (``_official_persons``):
    Katie Hobbs, Governor from 2023, is the House member of 2011-2012."""
    if not name:
        return None
    one = [{"name": name.title() if name.isupper() else name, "year": year}]
    _official_persons(con, one)
    return one[0]["person_id"]


def _official_persons(con: sqlite3.Connection, offs: list[dict]) -> None:
    """Each official's ``person_id``: the one legislator person whose roster names fit the official's (the same
    surname, the first name spelled out on both sides and alike, the rest compatible as ``azlex_tools.people.persons`` reads
    them), in office within ten years before their first roster and forty after their last, else None. Jane Dee Hull, Secretary of State
    1995-1996, is the House member of 1979-1993; two Hulls who could both fit leave it None."""
    from azlex_tools.people import persons as P

    cache: dict[tuple, str | None] = {}
    for o in offs:
        name = o.get("name") or ""
        first, last = o.get("first_year") or o.get("year"), o.get("last_year") or o.get("year")
        if (name, first, last) not in cache:
            pn, found = P.parse_name(name), set()
            if pn and pn[1]:
                try:
                    rows = con.execute(
                        "SELECT p.key, m.name, p.first_year, p.last_year FROM members m"
                        " JOIN person_members pm ON pm.member_id = m.id JOIN persons p ON p.id = pm.person_id"
                        " WHERE m.surname_key = ?",
                        (pn[0].replace("'", "").replace("-", " ").split()[-1],),
                    ).fetchall()
                except sqlite3.OperationalError as e:  # an index built before the persons table
                    _schema_gap(e)
                    rows = []
                for key, member, p_first, p_last in rows:
                    # and in office within a lifetime of the legislator's years: from ten years before their first
                    # roster to forty after their last (a namesake decades apart is another man)
                    if first and last and p_first and p_last and not (p_first - 10 <= first and last <= p_last + 40):
                        continue
                    mn = P.parse_name(member)
                    # the first name spelled out on both sides and alike: initials alone ("J. J. Shumway", 1929)
                    # fit too many (Jim Shumway, Secretary of State 1988-1991)
                    if (
                        mn
                        and mn[0] == pn[0]
                        and mn[1]
                        and len(mn[1][0]) > 1
                        and len(pn[1][0]) > 1
                        and P.given_ok(mn[1][:1], pn[1][:1])
                        and P.given_ok(mn[1], pn[1])
                    ):
                        found.add(key)
            cache[(name, first, last)] = found.pop() if len(found) == 1 else None
        o["person_id"] = cache[(name, first, last)]


def _seat_persons(con: sqlite3.Connection, seats: list[dict]) -> None:
    """Each committee seat's ``person_id``: the one person of the seat's legislature and chamber whose roster entry has
    the seat's name (its name key, else the surname and compatible given names, ``azlex_tools.people.persons.given_ok``),
    else None. The rosters and committee pages print names differently; two members who could both fit leave it None."""
    from azlex_tools.people import persons as P

    cache: dict[tuple, str | None] = {}
    for s in seats:
        m = re.match(r"(\d+)", s.get("session_slug") or "")
        leg, sur = (int(m.group(1)) if m else None), s.get("surname_key")
        key = (s.get("name"), leg, s.get("chamber"))
        if key not in cache:
            found: set[str] = set()
            if leg and sur:
                try:
                    # a joint committee's member sits in either chamber
                    chambers = ("senate", "house") if s.get("chamber") not in ("senate", "house") else (s.get("chamber"),)
                    rows = con.execute(
                        "SELECT p.key, m.name, m.name_key FROM members m JOIN person_members pm ON pm.member_id = m.id"
                        " JOIN persons p ON p.id = pm.person_id WHERE m.surname_key = ? AND pm.legislature = ?"
                        f" AND m.chamber IN ({','.join('?' * len(chambers))})",
                        (sur, leg, *chambers),
                    ).fetchall()
                    misspelt = not rows
                    if misspelt:  # the roster misspells the surname ("LIGOURI, Sarah", 2024): a letter or two apart
                        rows = [
                            (k, member, nk)
                            for k, member, nk, msk in con.execute(
                                "SELECT p.key, m.name, m.name_key, m.surname_key FROM members m JOIN person_members pm"
                                " ON pm.member_id = m.id JOIN persons p ON p.id = pm.person_id WHERE pm.legislature = ?"
                                f" AND m.chamber IN ({','.join('?' * len(chambers))})",
                                (leg, *chambers),
                            )
                            if msk and P.edit1(msk, sur)
                        ]
                except sqlite3.OperationalError as e:  # an index built before the persons table
                    _schema_gap(e)
                    rows, misspelt = [], False
                found = {k for k, _, nk in rows if nk == s.get("name_key")}
                if not found:
                    pn = P.parse_name(s.get("name") or "")
                    found = {
                        k
                        for k, member, _ in rows
                        if pn
                        and (mn := P.parse_name(member))
                        and (mn[0] == pn[0] or (misspelt and mn[1] and pn[1]))
                        and P.given_ok(mn[1], pn[1])
                    }
                if not found and s.get("name_key") == sur:  # the surname alone ("Smith"): the one member who has it
                    found = {k for k, _, _ in rows}
            cache[key] = found.pop() if len(found) == 1 else None
        s["person_id"] = cache[key]


def _session_partials(con: sqlite3.Connection, slug: str) -> dict[int, dict]:
    """member id -> partial_term for a session's members as get_legislature gives them: the notes' and the
    session-wide inferences (a district over its seats, the later rosters, a successor's pairing)."""
    ms = _member_partial(
        _rows(con, "SELECT id, chamber, name, party, district, note FROM members WHERE session_slug = ?", (slug,))
    )
    ids = [m["id"] for m in ms]
    _persons_of(con, [m.pop("id") for m in ms], ms)
    for m in ms:
        m.setdefault("person_id", None)
    _replacements(con, slug, ms)
    _partial_from_changes(ms, _legislature_changes(con, slug), ids)  # the sources' facts, over a note's inference
    return {i: m["partial_term"] for i, m in zip(ids, ms) if m.get("partial_term")}


def get_person(con: sqlite3.Connection, person_id: str, include_committees: bool = True, include_citations: bool = True) -> dict:
    """One person's whole roster career (``find_person`` gives the ids, ``persons.person_key``): each legislature and chamber they sat in,
    with the session rows, and how each legislature's entry was linked to the one before. A term the member joined or
    left mid-way carries partial_term as get_legislature reads it (joined_in/left_in, replaced/replaced_by)."""
    redirected_from = None
    try:
        p = con.execute("SELECT * FROM persons WHERE key = ?", (str(person_id),)).fetchone()
        if not p:
            # a key an earlier release published, its roster entries now another person's (joined or split)
            alias = None
            try:
                alias = con.execute("SELECT new_key FROM person_key_aliases WHERE old_key = ?", (str(person_id),)).fetchone()
            except sqlite3.OperationalError:
                pass  # an index built before person_key_aliases
            if alias:
                p = con.execute("SELECT * FROM persons WHERE key = ?", (alias[0],)).fetchone()
                redirected_from = str(person_id) if p else None
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        p = None
    if not p:
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", f"No person {person_id}; use find_person.")]}
    rows = _member_partial(
        _rows(
            con,
            "SELECT m.id AS member_id, m.session_slug, m.year, m.chamber, m.name, m.party, m.district, m.counties, m.home,"
            " m.note, m.role, m.node_id, m.page, pm.legislature, pm.linked_by FROM person_members pm"
            " JOIN members m ON m.id = pm.member_id WHERE pm.person_id = ? ORDER BY m.year, m.session_slug, m.chamber DESC",
            (p["id"],),
        )
    )
    # each session's mid-term joinings and leavings as the session-wide reading gives them (get_legislature)
    partials: dict[int, dict] = {}
    for slug in dict.fromkeys(r["session_slug"] for r in rows):
        partials.update(_session_partials(con, slug))
    terms, seen = [], {}
    left_inferred: dict[tuple, bool] = {}  # (legislature, chamber) -> whether the term's last leave is inferred
    for r in rows:
        key = (r["legislature"], r["chamber"])
        pt = partials.get(r.pop("member_id"))
        if key not in seen:
            seen[key] = {
                "legislature": r["legislature"],
                "chamber": r["chamber"],
                "name": r["name"],
                "party": r["party"],
                "district": r["district"],
                "home": r["home"],
                "linked_by": r["linked_by"],
                "sessions": [],
            }
            terms.append(seen[key])
        seen[key]["sessions"].append(r["session_slug"])
        if r.get("role"):  # an office the roster prints beside the member (Speaker, President, a leader)
            roles = seen[key].setdefault("roles", [])
            if r["role"] not in [x["role"] for x in roles]:
                roles.append({"role": r["role"], "sessions": []})
            next(x for x in roles if x["role"] == r["role"])["sessions"].append(r["session_slug"])
        if pt and (pt.get("joined_mid_term") or pt.get("left_mid_term")):
            # the term's: joined in its first session that says so, left in its last
            fresh = "partial_term" not in seen[key]
            term_pt = seen[key].setdefault("partial_term", {"inferred": True, "joined_mid_term": False, "left_mid_term": False})
            # inferred where any of the term's sessions infers it; the sources' facts alone are not
            term_pt["inferred"] = (False if fresh else term_pt["inferred"]) or pt.get("inferred", True) is not False
            if pt.get("left_mid_term"):
                left_inferred[key] = pt.get("inferred", True) is not False
            if pt.get("joined_mid_term") and not term_pt["joined_mid_term"]:
                term_pt.update(joined_mid_term=True, joined_in=r["session_slug"])
                if pt.get("replaced"):
                    term_pt["replaced"] = pt["replaced"]
            if pt.get("left_mid_term"):
                term_pt.update(left_mid_term=True, left_in=r["session_slug"])
                if pt.get("replaced_by"):
                    term_pt["replaced_by"] = pt["replaced_by"]
            if pt.get("note"):
                # each part once: a change's words on each of the term's rows, after one row's own note ("from the
                # journal's roster: ...; left the seat; succeeded by Jacque Steiner", 1975, and the words alone, 1976)
                parts = [p for n in (term_pt.get("note"), pt["note"]) if n for p in n.split("; ")]
                from azlex_tools.journals.member_changes import join_notes

                # each part as joined (its closing stop off), so a part with and without the stop is one
                term_pt["note"] = join_notes(*dict.fromkeys(join_notes(p) for p in parts if p))
    for key, term in seen.items():
        # an inferred leave is not one where the member is on a later regular session's roster of the legislature:
        # they sat to the end (Virginia Yrun, 2001-2002, whose note's "(died)" is her predecessor's)
        tp = term.get("partial_term") or {}
        later = term["sessions"][term["sessions"].index(tp["left_in"]) + 1 :] if tp.get("left_in") else []
        if left_inferred.get(key) and any("regular-session" in s for s in later):
            for k in ("left_mid_term", "left_in", "replaced_by"):
                tp.pop(k, None)
            tp["left_mid_term"] = False
            if not tp.get("joined_mid_term"):
                term.pop("partial_term")
    person = dict(p)
    if not person.get("name_printed"):
        person.pop("name_printed", None)  # an index whose names were printed given name first, or built before the column
    person = _names([person])[0]
    person.pop("full_name_key", None)
    if homes := _person_homes(con, [person["id"]]).get(person["id"]):
        person["homes"] = homes
    person.pop("id")
    person["person_id"] = person.pop("key")
    caveats = [
        caveat(
            "inferred_link",
            "The legislatures are joined by matching names and homes, not by a record of the person; each term says "
            "what linked it (linked_by). A namesake (a son, a cousin) can be joined in error, and one person can be split "
            "where the rosters print the name differently.",
        ),
        caveat("ocr_text", "Names are as printed and read by OCR."),
    ]
    refs = [f"{r['node_id']} p{r['page']}" for r in rows if r.get("node_id") and r.get("page") is not None]
    # committee seats and offices: rows of the person's surnames, kept where they are tied to this person
    surnames = sorted(
        {
            k
            for (k,) in con.execute(
                "SELECT DISTINCT m.surname_key FROM person_members pm JOIN members m ON m.id = pm.member_id WHERE pm.person_id = ?",
                (p["id"],),
            )
            if k
        }
    )
    marks = ",".join("?" * len(surnames))
    seats = (
        _rows(
            con,
            "SELECT session_slug, year, chamber, committee, role, as_of, name, surname_key, name_key FROM committees"
            f" WHERE surname_key IN ({marks}) ORDER BY year, session_slug, committee",
            surnames,
        )
        if surnames and include_committees
        else []
    )
    _seat_persons(con, seats)
    committees = [
        {k: c[k] for k in ("session_slug", "year", "chamber", "committee", "role", "as_of")}
        for c in seats
        if c["person_id"] == person["person_id"]
    ]
    offs = (
        _rows(
            con,
            f"SELECT session_slug, year, body, office, name FROM officials WHERE surname_key IN ({marks}) ORDER BY year, session_slug",
            surnames,
        )
        if surnames
        else []
    )
    _official_persons(con, offs)
    offices = [
        {k: o[k] for k in ("session_slug", "year", "body", "office")} for o in offs if o["person_id"] == person["person_id"]
    ]
    if committees or offices:
        caveats.append(
            caveat(
                "inferred_link",
                "Committee seats and offices are tied to the person by name: a seat where the person's legislature and "
                "chamber have no other member who fits its name, an office where no other legislator does. One left "
                "unsure is not listed.",
            )
        )
    result = {
        "person": person,
        "terms": terms,
        "committees": committees,
        "offices": offices,
        "citations": _page_citations(con, "", refs) if include_citations else [],
    }
    for key, keep in (("committees", include_committees), ("citations", include_citations)):
        if not keep:  # opt-out: left out, not given as empty
            del result[key]
    if redirected_from:
        result["redirected_from"] = redirected_from
        caveats.append(
            caveat(
                "redirected",
                f"{redirected_from} is an earlier release's key for this person; its roster entries are now under "
                f"{person['person_id']} (persons joined or split by the State Library's legislator records).",
            )
        )
    return {"result": result, "coverage": {"roster_gaps": _roster_gaps(con)}, "caveats": caveats}


_ONE_SEAT_OFFICES = ("governor", "secretary of state", "attorney general", "state treasurer",
                     "superintendent of public instruction", "state mine inspector", "u.s. senator",
                     "u.s. representative in congress", "state senator", "president of the united states")  # fmt: skip
_SEATS_PRINTED = re.compile(r"\b(one|two|three|four)\s+seats?\b", re.I)


def _race_seats(office: str | None) -> int | None:
    """The seats a race fills (a primary: each party's nominees): one for a one-seat office, two for the House, the
    count the canvass prints in the office's name ("Three Seats"); else None (the Corporation Commission's seats
    are not printed every year)."""
    low = (office or "").lower()
    if m := _SEATS_PRINTED.search(low):
        return {"one": 1, "two": 2, "three": 3, "four": 4}[m[1].lower()]
    if low.startswith("state representative"):
        return 2
    if low.startswith(_ONE_SEAT_OFFICES):
        return 1
    return None


def _not_doubled(alias: str) -> str:
    """A SQL condition keeping one row of a candidate's result read twice (the same election, office, district,
    candidate and votes; a canvass indexed from two files): the first by id."""
    a = alias
    return (
        f"NOT EXISTS (SELECT 1 FROM election_results d WHERE d.election_year = {a}.election_year AND d.office = {a}.office"
        f" AND d.district IS {a}.district AND d.election = {a}.election AND d.candidate = {a}.candidate"
        f" AND d.votes IS {a}.votes AND d.id < {a}.id)"
    )


def _candidacies(con: sqlite3.Connection, words: list[str], limit: int) -> list[dict]:
    """Every canvass row whose candidate name holds each folded word: winners and losers alike, oldest first."""
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'election_results'").fetchone():
        return []
    out = []
    for r in con.execute(
        "SELECT e.election, e.election_year, e.office, e.district, e.party, "
        + _party_code(con, "election_results", "e")
        + " AS party_code, e.candidate, e.write_in, e.winner,"
        " e.winner_by, e.votes, e.checked, e.member_id, e.source_url, e.page, p.key AS person_id, "
        + (
            "e.status, e.as_of,"
            if "status" in {c[1] for c in con.execute("PRAGMA table_info(election_results)")}
            else "NULL AS status, NULL AS as_of,"
        )
        + " EXISTS (SELECT 1 FROM election_results w WHERE w.election_year = e.election_year AND w.election = e.election AND w.office = e.office"
        " AND w.district IS e.district AND w.winner = 1) AS race_winner_marked"
        " FROM election_results e"
        + (
            " LEFT JOIN persons p ON p.id = e.person_id"
            if "person_id" in {c[1] for c in con.execute("PRAGMA table_info(election_results)")}
            else " LEFT JOIN person_members pm ON pm.member_id = e.member_id LEFT JOIN persons p ON p.id = pm.person_id"
        )
        + " WHERE "
        + _not_doubled("e")
        + " ORDER BY e.election_year, e.election LIKE '%General%', e.election, e.office, e.id"
    ):
        key = fold(r["candidate"])
        if all(w in key for w in words):
            row = dict(r)
            for f in ("write_in", "winner", "checked", "race_winner_marked"):
                row[f] = bool(row[f])
            row["seats"] = _race_seats(row["office"])
            del row["member_id"]
            if row["status"] is None:  # the canvass: a row says it is unofficial only where it is
                del row["status"], row["as_of"]
            out.append(row)
            if len(out) >= limit:
                break
    return out


def _filings(con: sqlite3.Connection, words: list[str], limit: int) -> list[dict]:
    """Every candidate filing (the Secretary of State's candidate lists, 1998-2026: filed, wrote in, withdrew or was
    removed) whose candidate name holds each folded word, oldest first."""
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'candidate_filings'").fetchone():
        return []
    out = []
    for r in con.execute(
        "SELECT f.year, f.election, f.office, f.district, f.party, "
        + _party_code(con, "candidate_filings", "f")
        + " AS party_code, f.candidate, f.kind, f.status, f.status_date, f.filed,"
        " f.source_url, p.key AS person_id FROM candidate_filings f LEFT JOIN persons p ON p.id = f.person_id"
        " ORDER BY f.year, f.election, f.office, f.district"
    ):
        if all(w in fold(r["candidate"]) for w in words):
            out.append(dict(r))
            if len(out) >= limit:
                break
    return out


def _one_edit(a: str, b: str) -> str | None:
    """How ``a`` (a query word) is one letter from ``b`` (a surname), in words, or None: a stray letter before or
    after it, one letter more or missing inside, or one letter different."""
    if a == b or abs(len(a) - len(b)) > 1:
        return None
    if len(a) == len(b):
        return "one letter different" if sum(x != y for x, y in zip(a, b)) == 1 else None
    long, short = (a, b) if len(a) > len(b) else (b, a)
    for i in dict.fromkeys((0, len(long) - 1, *range(len(long)))):  # a letter at either end first: "Fannn"
        if long[:i] + long[i + 1 :] == short:
            if long is a:
                return (
                    "a stray letter before the surname"
                    if i == 0
                    else "a stray letter after the surname"
                    if i == len(a) - 1
                    else "one letter more than the surname"
                )
            return "one letter missing from the surname"
    return None


_NEAR_MIN = 4  # a surname this short or shorter is not looked for inside a query word: "Lee", "Ray" are in too many


def _near_persons(con: sqlite3.Connection, name: str, limit: int) -> list[dict]:
    """The people whose surname a word of ``name`` contains ("AKUNASEK" holds Kunasek) or is one letter from
    (edit distance 1: a stray letter before or after, one more, missing or different), each with the reason: the
    roster's persons, and the officials no roster names."""
    words = [re.sub(r"[^a-z]", "", w) for w in fold(name).split()]
    words = [w for w in words if len(w) >= _NEAR_MIN]
    if not words:
        return []

    def why(sk: str) -> str | None:
        for w in words:
            if (r := _one_edit(w, sk)) is not None:
                return f"{w!r} is the surname {sk!r} with {r}"
        for w in words:
            if len(sk) >= _NEAR_MIN and sk != w and sk in w:
                return f"{w!r} contains the surname {sk!r}"
        return None

    reasons: dict[str, str] = {}
    for table in ("members", "officials"):
        for (sk,) in con.execute(f"SELECT DISTINCT surname_key FROM {table} WHERE surname_key IS NOT NULL"):
            k = re.sub(r"[^a-z]", "", (sk or "").lower())
            if k and k not in reasons and (r := why(k)):
                reasons[k] = r
    if not reasons:
        return []
    out: list[dict] = []
    seen: set = set()
    marks = ",".join("?" for _ in reasons)
    try:
        rows = con.execute(
            "SELECT p.key, p.name, MIN(m.year), MAX(m.year), GROUP_CONCAT(DISTINCT m.chamber), m.surname_key FROM members m"
            " JOIN person_members pm ON pm.member_id = m.id JOIN persons p ON p.id = pm.person_id"
            f" WHERE m.surname_key IN ({marks}) GROUP BY p.id ORDER BY m.surname_key, MIN(m.year)",
            list(reasons),
        ).fetchall()
    except sqlite3.OperationalError as e:  # an index built before the persons table
        _schema_gap(e)
        rows = []
    for key, pname, first, last, chambers, sk in rows:
        seen.add(sk)
        out.append({"person_id": key, "name": pname, "kind": "legislator", "chambers": sorted((chambers or "").split(",")),
                    "first_year": first, "last_year": last, "reason": reasons[sk]})  # fmt: skip
    for oname, office, first, last, sk in con.execute(
        "SELECT name, office, MIN(year), MAX(year), surname_key FROM officials"
        f" WHERE surname_key IN ({marks}) GROUP BY name_key, office ORDER BY surname_key, MIN(year)",
        list(reasons),
    ):
        if sk not in seen:
            out.append({"person_id": None, "name": oname, "kind": "official", "office": office, "first_year": first,
                        "last_year": last, "reason": reasons[sk]})  # fmt: skip
    return out[:limit]


def find_person(con: sqlite3.Connection, name: str, limit: int = 200, near: bool = False) -> dict:
    """Every session whose roster or officials list names a person: each word of `name` must appear in the
    printed name (any order; accents and case ignored). Opt-in `near`: where nothing matches, `near` lists the
    people whose surname a word of the name contains or is one letter from, each with the reason; where something
    matches, `also_near` lists the people whose surname is one letter from a word of the name ("Burgess" and Judy
    Burges)."""
    limit = _limit(limit, 200, 500)
    out = _find_person(con, name, limit)
    if not near or out["result"] is None:
        return out
    res = out["result"]
    found = any(res[k] for k in ("members", "officials", "committees", "governor_messages", "candidacies", "filings"))
    res["near"] = [] if found else _near_persons(con, name, limit)
    if found:
        # a namesake one letter off ("Burgess" asked, Judy Burges in the rosters): listed apart, for a name may be
        # printed either way; `near` stays the list for a name nothing matches
        ids = {m.get("person_id") for m in res["members"]} | {p.get("person_id") for p in res.get("persons") or []}
        names = {o.get("name") for o in res["officials"]}
        res["also_near"] = [
            p
            for p in _near_persons(con, name, limit)
            if " contains the surname " not in p["reason"]
            and not (p["person_id"] in ids if p["person_id"] else p["name"] in names)
        ]
    if res["near"]:
        out["caveats"].append(
            caveat(
                "ambiguous",
                f"Nothing matches {name!r} as printed; near lists {len(res['near'])} people whose surname the name "
                "contains or is one letter from (a letter run onto a name, or a misread one). Each is a guess: check "
                "the reason, then ask for that name.",
            )
        )
    return out


_PARTICLES = ("o", "d", "mc", "mac", "de", "del", "della", "di", "da", "du", "la", "le", "van", "von", "st")


def _particle_splits(word: str) -> list[str]:
    """``word`` split after a surname's particle, where four letters or more follow it: "oconnor" -> "o connor",
    "mcdonald" -> "mc donald" (and "mac donald" for "macdonald")."""
    return [f"{word[: len(p)]} {word[len(p) :]}" for p in _PARTICLES if word.startswith(p) and len(word) - len(p) >= 4]


def _find_person(con: sqlite3.Connection, name: str, limit: int = 200) -> dict:
    limit = _limit(limit, 200, 500)
    words = [w for w in fold(name).split() if len(w) > 1 or len(fold(name).split()) == 1]
    if not words:
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", "Give a name.")]}
    # each word in the name's key or in the name as printed: the key drops a nickname the roster prints beside the
    # name (Russell "Rusty" Bowers, Burns, Robert "Bob"), which "Rusty Bowers" asks for
    # a word written without a particle's apostrophe or space ("Oconnor", "Mcdonald") also matches the key of the name
    # as printed ("o connor": the key turns the apostrophe into a space), the particle a word of its own
    clauses, params = [], []
    for w in words:
        alts, ps = ["name_key LIKE ?", "name LIKE ?"], [f"%{w}%", f"%{w}%"]
        for split in _particle_splits(w):
            alts += ["name_key LIKE ?", "name_key LIKE ?"]
            ps += [f"{split}%", f"% {split}%"]
        clauses.append("(" + " OR ".join(alts) + ")")
        params += ps
    like = " AND ".join(clauses)
    # the printed name, or the person's full name as the State Library gives it ("Robert Marion Denny" finds the
    # rosters' "Bob Denny")
    full = " AND ".join("p.full_name_key LIKE ?" for _ in words)
    full_words = [f"%{w}%" for w in words]
    try:
        con.execute("SELECT full_name_key FROM persons LIMIT 0")
        by_full = f" OR id IN (SELECT pm.member_id FROM person_members pm JOIN persons p ON p.id = pm.person_id WHERE {full})"
    except sqlite3.OperationalError:
        by_full, full = "", ""  # an index built before persons.full_name
    members = _member_partial(
        _rows(
            con,
            f"SELECT id, session_slug, year, chamber, name, party, district, home, note, role FROM members"
            f" WHERE ({like}){by_full} ORDER BY year, session_slug LIMIT ?",
            params + (full_words if full else []) + [limit],
        )
    )
    persons = _persons_of(con, [m.pop("id") for m in members], members)
    offs = _names(
        _rows(
            con,
            f"SELECT session_slug, year, body, office, name, party, district FROM officials WHERE {like}"
            " ORDER BY year, session_slug LIMIT ?",
            params + [limit],
        )
    )
    _official_persons(con, offs)
    seats = _rows(
        con,
        f"SELECT session_slug, year, chamber, committee, role, as_of, name, surname_key, name_key FROM committees WHERE {like}"
        " ORDER BY year, session_slug, committee LIMIT ?",
        params + [limit],
    )
    _seat_persons(con, seats)
    for c in seats:
        del c["surname_key"], c["name_key"]
    msgs = _rows(
        con,
        "SELECT session_slug, year, title, governor FROM governor_messages WHERE "
        + " AND ".join("LOWER(governor) LIKE ?" for _ in words)
        + " ORDER BY year",
        full_words,
    )
    # the summary counts every match, not only the rows listed: each kind read whole, then cut to the limit
    all_runs = _candidacies(con, words, 10**9)
    all_filings = _filings(con, words, 10**9)
    runs, filings = all_runs[:limit], all_filings[:limit]
    # the same match as the member rows above, the full name included, or a full-name find counts no sessions
    full_params = full_words if full else []
    n_members, first, last = con.execute(
        f"SELECT COUNT(*), MIN(year), MAX(year) FROM members WHERE ({like}){by_full}", params + full_params
    ).fetchone()
    try:
        n_persons = con.execute(
            f"SELECT COUNT(DISTINCT pm.person_id) FROM members m JOIN person_members pm ON pm.member_id = m.id"
            f" WHERE ({like.replace('name_key', 'm.name_key').replace('OR name', 'OR m.name')})"
            f"{by_full.replace(' OR id IN', ' OR m.id IN')}",
            params + full_params,
        ).fetchone()[0]
    except sqlite3.OperationalError as e:  # an index built before the persons table
        _schema_gap(e)
        n_persons = len(persons)
    caveats = [
        caveat(
            "ocr_text",
            'Names are matched on their OCR reading; a misread name ("Nguven" for Nguyen) is missed. '
            "Try the surname alone, or a shorter part of it.",
        ),
        caveat("parser_recall", _roster_gaps(con)),
    ]
    if runs:
        caveats.append(
            caveat(
                "parser_recall",
                "Candidacies come from the Secretary of State's statewide canvasses: state, legislative and "
                "congressional races only (no city, county or school races), and only the elections whose canvass "
                "is read.",
            )
        )
    counting = [r for r in runs if r.get("status") == "unofficial"]
    if counting:
        caveats.append(_unofficial_caveat(len(counting), len(runs), "candidacies", {r["election"] for r in counting}, counting))
        caveats += _attribution_caveats(counting)
    if len(members) >= limit or len(offs) >= limit or len(runs) >= limit:
        caveats.append(caveat("truncated", f"Only the first {limit} rows per kind are returned; raise limit."))
    if n_persons > len(persons):
        caveats.append(
            caveat(
                "truncated",
                f"{n_persons} persons match the name; the {len(persons)} listed are those of the roster rows returned, so "
                f"{n_persons - len(persons)} are left out. Every match is counted; ask for more, or give more of the name, "
                "to list them all.",
            )
        )
    terms = sorted({(m["year"], m["chamber"]) for m in members})
    return {
        "result": {
            "query": name,
            "members": members,
            "officials": offs,
            "committees": seats,
            "governor_messages": msgs,
            "candidacies": runs,
            # who filed, wrote in or withdrew, as the Secretary of State listed them before the vote (1998-2026):
            # write-ins and withdrawals the canvass may not print
            "filings": filings,
            "persons": persons,
            "summary": {
                "sessions_as_member": n_members,
                "candidacies": len(all_runs),
                "filings": len(all_filings),
                "primaries_won": sum(1 for r in all_runs if r["winner"] and "Primary" in r["election"]),
                "generals_won": sum(1 for r in all_runs if r["winner"] and "General" in r["election"]),
                "first_year": first if terms else None,
                "last_year": last if terms else None,
            },
        },
        "coverage": {"roster_gaps": _roster_gaps(con)},
        "caveats": caveats,
    }


def _text_refs(pages: Sequence[object] | None) -> list[str]:
    """A page list's entries that are text: a page reference is a string ("<volume folder>/pNNNN", "<node> pN"), and an
    entry of another type is left out, as _page_citations leaves it (an index that holds a page entry as a bare
    number: a row once held 1970's Proposition 102's pages so)."""
    return [ref for ref in pages or [] if isinstance(ref, str)]


def _message_items(con: sqlite3.Connection, pages: Sequence[object] | None) -> dict[str, dict]:
    """The Arizona Memory items ("<node> pN" refs) a message was read from, by node; none in an index built before
    the message_items table."""
    nodes = list(dict.fromkeys(m.group(1) for ref in _text_refs(pages) if (m := re.fullmatch(r"(\d+) p\d+", ref))))
    out: dict[str, dict] = {}
    try:
        for n in nodes:
            row = con.execute("SELECT * FROM message_items WHERE node_id = ?", (n,)).fetchone()
            if row:
                out[n] = dict(row)
    except sqlite3.OperationalError as e:
        _schema_gap(e)
    return out


def _no_message(con: sqlite3.Connection, year_or_slug) -> str:
    """Why no message is held: no volume of the session is held yet (not covered), or a volume held gives none as
    read (which is not to say it prints none)."""
    years = asked_years(con, year_or_slug) or []
    slug = None if str(year_or_slug).strip().isdigit() else str(year_or_slug).strip()
    try:
        held = [y for (y,) in con.execute("SELECT DISTINCT year FROM governor_messages")]
        vols = con.execute(
            "SELECT DISTINCT session_slug, node_id FROM volumes WHERE node_id IS NOT NULL AND "
            + ("session_slug = ?" if slug else f"year IN ({','.join('?' * len(years)) or 'NULL'})"),
            [slug] if slug else years,
        ).fetchall()
        last = con.execute("SELECT MAX(year) FROM volumes WHERE node_id IS NOT NULL").fetchone()[0]
    except sqlite3.OperationalError as e:  # an index built before the volumes table
        _schema_gap(e)
        return f"No governor's message is held for {year_or_slug}."
    if not vols:
        return (
            f"Not covered: no Session Laws volume of {year_or_slug} is held"
            + (f" (the volumes held end with {last}'s; a session's volume is printed after it)" if last else "")
            + f", and the messages are read from the volumes (held for {_years_said(held)}); this is no evidence "
            "that the governor gave none."
        )
    nodes = sorted({str(n) for _, n in vols})
    one = len(nodes) == 1
    return (
        f"No governor's message is held for {year_or_slug}: none was read from the volume{'' if one else 's'} held "
        f"(Arizona Memory {', '.join(nodes)}). {'It' if one else 'They'} may print none, or the message was not "
        "found; check the volume before relying on it."
    )


def get_governor_message(con: sqlite3.Connection, year_or_slug, max_chars: int = DEFAULT_MAX_CHARS, offset: int = 0) -> dict:
    """The governor's message to a session (the opening address, from the 1980s "State of the State")."""
    offset = max(int(offset or 0), 0)
    slugs = _sessions_for(con, year_or_slug)
    rows = [
        r for slug in slugs for r in con.execute("SELECT * FROM governor_messages WHERE session_slug = ?", (slug,)).fetchall()
    ]
    if not rows:
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", _no_message(con, year_or_slug))]}
    if len(rows) > 1:
        listing = [
            {**{k: r[k] for k in ("session_slug", "year", "title", "governor", "date", "chars")}, "day": _veto_day(r["date"])}
            for r in rows
        ]
        return {
            "result": {"messages": listing, "count": len(rows)},
            "coverage": {},
            "caveats": [caveat("truncated", "Several sessions that year printed a message; pass the session slug for one.")],
        }
    r = rows[0]
    full = unz(r["body_z"])
    text, truncated = _truncate(full, max_chars, offset)
    result = {k: r[k] for k in ("session_slug", "year", "title", "governor", "governor_from", "date", "messages")}
    result["day"] = _veto_day(r["date"])  # the date as printed stays in `date`
    result.update(
        source_pages=json.loads(r["source_pages"] or "[]"),
        text=text,
        text_offset=max(int(offset or 0), 0),
        text_total_chars=len(full),
    )
    items = _message_items(con, result["source_pages"])
    if items:  # read from Arizona Memory's own item (azlex_tools.governor.message_pdf); the Session Laws' other messages follow
        by_node: dict[str, list[int]] = {}
        for ref in _text_refs(result["source_pages"]):
            if (m := re.fullmatch(r"(\d+) p(\d+)", ref)) and m.group(1) in items:
                by_node.setdefault(m.group(1), []).append(int(m.group(2)))
        rest = [
            ref
            for ref in _text_refs(result["source_pages"])
            if not ((m := re.fullmatch(r"(\d+) p\d+", ref)) and m.group(1) in items)
        ]
        result["citations"] = [
            c for n, nums in by_node.items() if (c := citations.message_item(items.get(n), nums))
        ] + _page_citations(con, r["session_slug"], rest)
        named = "; ".join(f"{i['title']} ({i['source_url']})" for i in items.values())
        ocr_note = (
            f"The message is read from the Arizona Memory Project's copy of it as an item of its own ({named}), OCR where "
            "that is a scan"
            + (", followed by the session's other messages as the printed Session Laws give them (OCR)" if rest else "")
            + "; quote it sparingly and check figures against the page (each page is marked <!-- item pN -->"
            + (" or <!-- volume/pNNNN -->" if rest else "")
            + ")."
        )
    else:
        result["citations"] = _page_citations(con, r["session_slug"], result["source_pages"])
        ocr_note = (
            "The message is OCR of the printed Session Laws; quote it sparingly and check figures "
            "against the page (each page is marked <!-- volume/pNNNN -->)."
        )
    caveats = [caveat("ocr_text", ocr_note)]
    if truncated:
        caveats.append(
            caveat(
                "truncated",
                f"Text continues; call again with offset={max(offset, 0) + (max_chars if max_chars and max_chars > 0 else DEFAULT_MAX_CHARS)}.",
            )
        )
    return {"result": result, "coverage": {}, "caveats": caveats}


def _no_veto_sentence(con: sqlite3.Connection, year_or_slug, bill: str | None) -> str:
    """get_vetoes' not_found sentence. Before the first year whose veto letters are indexed (1939) the volumes were not
    read for them, so it says the index holds none, not that the volume printed none (1935's one letter, Governor
    Moeur's veto of House Bill No. 194 on p. 557, is read from the page in front of the bill)."""
    what = f"{year_or_slug}" + (f" {bill}" if bill else "")
    y = str(year_or_slug)
    year = (
        int(y)
        if y.isdigit()
        else next(iter(con.execute("SELECT year FROM sessions WHERE slug = ?", (y,)).fetchone() or ()), None)
    )
    # 1935's one letter, read in front of its bill (no veto block in that volume), does not make 1935 the first year
    first = con.execute("SELECT MIN(year) FROM vetoes WHERE kind = 'letter' AND year >= 1939").fetchone()[0]
    if year is not None and first is not None and year < first:
        return (
            f"The index holds no veto letter for {what}: veto letters are indexed from {first} on, and an earlier "
            "volume may print one."
        )
    return f"No veto is printed for {what}."


def _vetoes_of(con: sqlite3.Connection, year_or_slug, bill: str | None = None) -> list[dict]:
    y = str(year_or_slug)
    where: list[str]
    params: list
    where, params = (["year = ?"], [int(y)]) if y.isdigit() else (["session_slug = ?"], [y])
    if bill:
        where.append("bill = ?")
        params.append(_bill_param(bill))
    cols = "session_slug, year, kind, bill, date, addressee, line_item, unnamed, subject, pages"
    try:  # the governor who signed the letter (azlex_tools.governor.vetoes.signed_by)
        return _rows(
            con, f"SELECT {cols}, signer FROM vetoes WHERE " + " AND ".join(where) + " ORDER BY session_slug, id", params
        )
    except sqlite3.OperationalError as e:  # an index built before the column
        _schema_gap(e)
        return _rows(con, f"SELECT {cols} FROM vetoes WHERE " + " AND ".join(where) + " ORDER BY session_slug, id", params)


def _governor_from_signatures(
    con: sqlite3.Connection, slug: str, signers: list[dict]
) -> tuple[str | None, str | None, str | None]:
    """A session's governor where no opening message or officials list names one: (name, governor_from, note) from
    its veto letters' signer, where one governor signed them all, else from the one governor whose signature its
    Session Laws volumes print (a proclamation calling the session, a veto letter); (None, None, a note saying so)
    where neither names one alone."""
    lead = "No opening message or officials list of the session names its governor; "
    if len({(_clean_holder(v["name"]).split() or [""])[-1] for v in signers}) == 1:
        v = signers[0]
        return (
            v["name"],
            "veto letters",
            lead + f"the governor named signed its veto letters ({v['letters']} letter{'s' if v['letters'] != 1 else ''}, "
            f"{v['first']} to {v['last']}).",
        )
    try:
        sigs = con.execute("SELECT name, pages FROM governor_signatures WHERE session_slug = ? ORDER BY id", (slug,)).fetchall()
    except sqlite3.OperationalError as e:  # an index built before the table
        _schema_gap(e)
        sigs = []
    surnames: list[str] = []
    for name, _ in sigs:
        sur = (_clean_holder(name).split() or [""])[-1]
        if sur and not any(difflib.SequenceMatcher(None, _glyphs(sur), _glyphs(o)).ratio() >= 0.8 for o in surnames):
            surnames.append(sur)
    if sigs and not signers and len(surnames) == 1:
        # the cleanest reading: mixed case over capitals ("R. C. Stanford" over "R. C. STANFORD")
        name = min((n for n, _ in sigs), key=lambda n: (n.isupper(), len(n.split()), -len(n)))
        pages = sorted({p for _, ps in sigs for p in _text_refs(json.loads(ps or "[]"))})
        return (
            name,
            "signatures",
            lead + "the governor named is the one whose signature the session's Session Laws volume prints "
            f"({', '.join(pages[:4])}{', ...' if len(pages) > 4 else ''}).",
        )
    if signers or sigs:
        return None, None, None  # more than one governor signs: the note below names them
    return None, None, lead + "no veto letter's signer or signature as governor in its volumes is read."


def _veto_signers(con: sqlite3.Connection, slug: str) -> list[dict]:
    """The governors who signed the session's veto letters, as read under each letter: name, letters, the first and
    last letter's date; in order of the first letter."""
    try:
        rows = con.execute(
            "SELECT DISTINCT signer, date, pages FROM vetoes WHERE session_slug = ? AND kind = 'letter' AND signer IS NOT NULL",
            (slug,),
        ).fetchall()
    except sqlite3.OperationalError as e:  # an index built before the column
        _schema_gap(e)
        return []
    out: dict[str, dict] = {}
    for name, date, _ in rows:
        d = _veto_day(date)
        o = out.setdefault(name, {"name": name, "letters": 0, "first": d, "last": d})
        o["letters"] += 1
        if d and (o["first"] is None or d < o["first"]):
            o["first"] = d
        if d and (o["last"] is None or d > o["last"]):
            o["last"] = d
    return sorted(out.values(), key=lambda o: o["first"] or "9999")


def _veto_day(date: str | None) -> str | None:
    """A letter's date ("April 3 2023") as 2023-04-03; None where it is not a day of the calendar."""
    m = re.match(r"\s*([A-Za-z]{3})[A-Za-z]*\.?\s+(\d{1,2}),?\s+(\d{4})", date or "")
    if not m or m.group(1).lower() not in _MONTHS:
        return None
    try:
        return dt.date(int(m.group(3)), _MONTHS[m.group(1).lower()], int(m.group(2))).isoformat()
    except ValueError:
        return None


FLOOR_VOTE_GAPS = (
    "Floor roll calls come from the chambers' journals: the Senate's 2007-2025 and the House's 2009 and 2014-2025 as "
    "azsenate.gov and azhouse.gov post them; both chambers' 2003-2006 and the House's 2007-2008 and 2010-2013 as the "
    "Arizona Memory Project holds them (read from the library's text layer, so a name may be OCR-damaged; the 2003-2008 "
    "ones print no emergency mark, so the emergency mark there comes from the act, for final passage votes only); and "
    "for "
    "1997-2002 from "
    "azleg.gov's bill status roll calls of the time (third and final readings, the Committee of the Whole's votes and "
    "its motions to amend, as Wayback captured them, each with a link to its page): their outcome is counted "
    "(as its outcome basis says: a reading against a majority of the chamber, a COW vote or motion ayes against nays), and a note says why one is undated where the bill's "
    "status overview gives no matching row. 1947-1996 are read from the Arizona Memory journals' day pages (1947-1956 "
    "from Tesseract's word boxes, 1957-1991 from a Tesseract reading of the scans, 1992-1996 from their text layer) and are checked only against the journal "
    "itself: each tally's names against its printed count, the counts against the chamber's seats (a vote "
    "that fails is noted in its checks); no official record of the Legislature's reaches back past 1997 to compare them with. Where a scan's "
    'count is garbled ("—T74", "717") a tally\'s count is its names\' where their number stands inside the misread one or '
    'the names fill the seats, the misread figure kept in the vote\'s notes ("count read"): such a vote passes that check by '
    "construction. 1962-1996's votes are compared with each journal's history of bills where it prints the bill's "
    "tallies, and each vote says whether they agree. A journal's roll calls are kept where fewer than 15 percent fail these checks (left out: one chamber of seven small special sessions); none before 1947, "
    "and none from committee (the journals print committee reports without "
    'tallies). Names are as the journal prints them ("Allen S", "Farnsworth D (16)"); each is linked to a member of the '
    "session's roster where exactly one member fits (a member who left before the roster was printed, on the year "
    "before's), so a name the 2007 OCR misreads past recognition can be unlinked. A vote's outcome basis says how the outcome is known: 'stated' by a line of "
    "the vote's own, 'journal' by the sentence before it, 'count' from the tally (a majority of the members: 16 of 30 or 31 of "
    "60 from 1967, 15 of 28 or 41 of 80 in 1955-1966, of 19 senators and 58, 72 or 80 representatives in 1947-1954; two-thirds to override a veto; an emergency measure with a majority short of two-thirds passes without its "
    "emergency clause). A 'count' outcome assumes a majority unless a vote on the measure records "
    "more: a basis of 'count: past ...' or 'count: a majority, short of ...' names the requirement (three-fourths for a "
    "voter-protected measure, art. IV, pt. 1, sec. 1; two-thirds for a revenue increase, art. IX, sec. 22); a measure "
    "that needs more but whose votes do not say so can read 'passed' on a majority alone. A vote's checks list a printed count the names disagree with, or counts that do "
    "not fill the seats: the journal text is then in doubt: most often the OCR of 2007's Senate and 2009's House "
    "journals, and the House's 2021 journal, whose own print lists fewer names than its counts on about 75 votes "
    '(HB2294, February 4: "AYES 50" over 45 names).'
)


# the years each chamber's journals hold (FLOOR_VOTE_GAPS, SPONSOR_GAPS): a call whose rows all fall inside them gets
# a one-line caveat, the full note staying in `coverage`
_FLOOR_JOURNAL_YEARS = {
    "senate": {*range(1997, 2003), *range(2007, 2026)},
    "house": {*range(1997, 2003), 2009, *range(2014, 2026)},
}
_SPONSOR_HISTORY_YEARS = set(range(2015, 2026))  # both chambers' histories of bills (and 1997-2006's azleg.gov pages below)


def _session_years(con: sqlite3.Connection, slugs) -> dict[str, int]:
    slugs = sorted(set(slugs))
    if not slugs:
        return {}
    q = "SELECT slug, year FROM sessions WHERE slug IN (" + ",".join("?" * len(slugs)) + ")"
    return {slug: year for slug, year in con.execute(q, slugs)}


def _years_where(col: str, year_or_slug) -> tuple[list[str], list]:
    """A WHERE clause for a year (2023), a range of years ("2019-2024") or a session slug; none for None."""
    if year_or_slug in (None, ""):
        return [], []
    y = str(year_or_slug).strip()
    if m := re.fullmatch(r"(\d{4})\s*[-–]\s*(\d{4})", y):
        return [f"{col}.year BETWEEN ? AND ?"], [int(m.group(1)), int(m.group(2))]
    return ([f"{col}.year = ?"], [int(y)]) if y.isdigit() else ([f"{col}.session_slug = ?"], [y])


def _person_members(con: sqlite3.Connection, person_id: str) -> tuple[dict | None, list[int]]:
    """The person (``person_id``, ``name``) and the member rows linked to them."""
    p = con.execute("SELECT id, key, name FROM persons WHERE key = ?", (str(person_id),)).fetchone()
    if not p:
        return None, []
    ids = [r[0] for r in con.execute("SELECT member_id FROM person_members WHERE person_id = ?", (p[0],))]
    return {"person_id": p[1], "name": p[2]}, ids


def winning_side(outcome: str | None, yes: int | None, no: int | None) -> str | None:
    """The side a roll call went to: "yes" where it passed, "no" where it failed, as the outcome recorded says (a vote
    of 30 to 25 in the House fails short of the 31 a majority of members needs: its ayes lost). With no outcome
    recorded, the larger count; None on a tie. A "passed" with more noes than ayes cannot be (a misread outcome or count,
    2007 HB2241's 5 to 21): the count decides it. ``_WINNING_SIDE_SQL`` is the same rule in SQL."""
    if outcome == "passed" and (no or 0) <= (yes or 0):
        return "yes"
    if outcome == "failed":
        return "no"
    y, n = yes or 0, no or 0
    return "yes" if y > n else "no" if n > y else None


_WINNING_SIDE_SQL = (
    "(CASE WHEN v.outcome = 'passed' AND COALESCE(v.no, 0) <= COALESCE(v.yes, 0) THEN 'yes' WHEN v.outcome ="
    " 'failed' THEN 'no' ELSE (CASE WHEN COALESCE(v.yes, 0) >"
    " COALESCE(v.no, 0) THEN 'yes' WHEN COALESCE(v.no, 0) > COALESCE(v.yes, 0) THEN 'no' END) END)"
)


def _party_of(con: sqlite3.Connection, alias: str = "m") -> str:
    """A member's party as one code (``party_code``: "REP", "DEM"), else as the roster prints it."""
    code = _party_code(con, "members", alias)
    return f"{alias}.party" if code == "NULL" else f"COALESCE({code}, {alias}.party)"


def _party_blocks(
    con: sqlite3.Connection, vote_ids: list[int], member_ids: list[int]
) -> tuple[dict[int, dict[str, dict[str, int]]], dict[int, str | None]]:
    """Each vote's named members by party, {vote_id: {party: {yes, no, not_voting}}} (not voting takes in excused,
    absent and present; a name linked to no roster member, or a member with no party, is "unknown"), and the party
    of the looked-up member on each vote (``member_ids``), as that session's roster gives it. A vote that names no one
    has no block."""
    blocks: dict[int, dict[str, dict[str, int]]] = {}
    own: dict[int, str | None] = {}
    party = _party_of(con)
    for i in range(0, len(vote_ids), 500):
        chunk = vote_ids[i : i + 500]
        q = ",".join("?" * len(chunk))
        for vid, p, vote, n in con.execute(
            f"SELECT fm.vote_id, {party}, fm.vote, COUNT(*) FROM floor_vote_members fm LEFT JOIN members m ON"
            f" m.id = fm.member_id WHERE fm.vote_id IN ({q}) GROUP BY 1, 2, 3",
            chunk,
        ):
            side = vote if vote in ("yes", "no") else "not_voting"
            b = blocks.setdefault(vid, {}).setdefault(p or "unknown", {"yes": 0, "no": 0, "not_voting": 0})
            b[side] += n
        if member_ids:
            ids = ",".join("?" * len(member_ids))
            for vid, p in con.execute(
                f"SELECT fm.vote_id, {party} FROM floor_vote_members fm LEFT JOIN members m ON m.id = fm.member_id"
                f" WHERE fm.vote_id IN ({q}) AND fm.member_id IN ({ids})",
                chunk + member_ids,
            ):
                own.setdefault(vid, p)
    # parties by name, "unknown" last
    ordered = {vid: dict(sorted(b.items(), key=lambda kv: (kv[0] == "unknown", kv[0]))) for vid, b in blocks.items()}
    return ordered, own


def _with_caucus(member_vote: str | None, block: dict | None) -> bool | None:
    """Whether a yes or no went with the majority of the member's own party on the vote (``_party_blocks``, the member
    among them): None where they did not vote yes or no, their party is not known, or the party split evenly."""
    if member_vote not in ("yes", "no") or not block or block["yes"] == block["no"]:
        return None
    return member_vote == ("yes" if block["yes"] > block["no"] else "no")


def _with_party_counts(con: sqlite3.Connection, where: list[str], params: list, member_ids: list[int]) -> dict:
    """Over every vote a member's or person's lookup matched: how often their yes or no went with their own party's
    majority on it (``_with_caucus``), against it, or met an even split (``ties``); ``party_unknown`` counts the yes
    and no votes where the roster gives them no party."""
    party, p2 = _party_of(con), _party_of(con, "m2")
    ids = ",".join("?" * len(member_ids))
    side = lambda v: (
        f"(SELECT COUNT(*) FROM floor_vote_members f2 JOIN members m2 ON m2.id = f2.member_id WHERE f2.vote_id = x.vid"
        f" AND f2.vote = '{v}' AND {p2} = x.mp)"
    )
    c = con.execute(
        "SELECT SUM(mp IS NOT NULL AND cy <> cn AND (cy > cn) = (mv = 'yes')), SUM(mp IS NOT NULL AND cy <> cn AND"
        " (cy > cn) <> (mv = 'yes')), SUM(mp IS NOT NULL AND cy = cn), SUM(mp IS NULL) FROM (SELECT x.mv, x.mp,"
        f" {side('yes')} AS cy, {side('no')} AS cn FROM (SELECT v.id AS vid, fm.vote AS mv, {party} AS mp FROM"
        f" floor_votes v JOIN floor_vote_members fm ON fm.vote_id = v.id AND fm.member_id IN ({ids}) LEFT JOIN members m"
        " ON m.id = fm.member_id WHERE " + (" AND ".join(where) or "1") + " GROUP BY v.id) x WHERE x.mv IN ('yes', 'no'))",
        member_ids + params,
    ).fetchone()
    return {"with": c[0] or 0, "against": c[1] or 0, "ties": c[2] or 0, "party_unknown": c[3] or 0}


def _party_caveats(rows: list[dict], lookup: bool) -> list[dict]:
    out = [
        caveat(
            "inferred_link",
            "Votes by party count each named member under their party on that session's roster; a printed name "
            "linked to no roster member, or a member the roster gives no party, counts as unknown, and not voting "
            "includes the excused and absent."
            + (
                " With party means the member's yes or no went the way most of their own party's members voted yes "
                "or no on that roll call, the member counted among them; an even split is a tie, counted on its own."
                if lookup
                else ""
            ),
        )
    ]
    unnamed = sum(1 for r in rows if "by_party" not in r)
    if unnamed:
        out.append(
            caveat(
                "parser_recall",
                f"{unnamed} of these roll calls name no members (most often 1997-2002's bill status pages, which "
                "give only the counts), so they have no votes by party.",
            )
        )
    return out


def get_floor_votes(
    con: sqlite3.Connection,
    year_or_slug=None,
    bill: str | None = None,
    name: str | None = None,
    motion: str | None = None,
    person_id: str | None = None,
    outcome: str | None = None,
    limit: int = 200,
    offset: int = 0,
    with_majority: bool | None = None,
    order: str | None = None,
    question: str | None = None,
    by_party: bool = False,
    compact: bool = False,
) -> dict:
    """The floor roll calls of a year, a range of years ("2019-2024") or a session: on one `bill` (every vote on it,
    each with the names), one member's votes (`name`, words of it, within the year or session), or one person's
    across every term (`person_id`, `year_or_slug` then optional); else the session's votes, in pages of `limit`
    from `offset`. `motion` ("third reading", ...) and `outcome` ("passed", "failed") narrow any of these. A member's
    or person's lookup gives `counts` over every vote matched (``with_majority`` aside), can keep only the votes with
    (``with_majority=True``) or against (False) the winning side (`winning_side`: the outcome's, the count's where
    none is recorded or a "passed" has more noes), and lists newest first unless ``order="asc"``. ``by_party=True``
    adds each vote's tallies by party (``_party_blocks``), and on a member's or person's lookup whether they voted
    with their own party's majority (``with_party``, per vote and in `counts`). ``compact=True`` leaves each vote's
    title and context out of a member's or person's lookup."""
    limit = _limit(limit, 200, 1000)
    try:
        con.execute("SELECT 1 FROM floor_votes LIMIT 0")
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", "This index holds no floor votes.")]}
    gaps = {"floor_vote_gaps": FLOOR_VOTE_GAPS}
    where, params = _years_where("v", year_or_slug)
    if not where and not person_id:
        return {
            "result": None,
            "coverage": gaps,
            "caveats": [caveat("not_found", "Give a year or session (year_or_slug), or a person (person_id) for every term.")],
        }
    if bill:
        where.append("v.measure = ?")
        params.append(_bill_param(bill))
    if motion:
        where.append("v.motion = ?")
        params.append(motion.lower())
    if outcome:
        where.append("v.outcome = ?")
        params.append(outcome.lower())
    if question:
        where.append("v.question = ?")
        params.append(question.lower())
    member, member_ids = None, []
    if person_id:
        member, member_ids = _person_members(con, person_id)
        if not member:
            return {
                "result": None,
                "coverage": gaps,
                "caveats": [caveat("not_found", f"No person {person_id}; use find_person.")],
            }
    elif name:
        words = fold(name).split()
        found = _rows(
            con,
            "SELECT DISTINCT m.id, m.name, m.chamber, m.district, p.key AS person_id FROM floor_vote_members fm"
            " JOIN floor_votes v ON v.id = fm.vote_id JOIN members m ON m.id = fm.member_id"
            " LEFT JOIN person_members pm ON pm.member_id = m.id LEFT JOIN persons p ON p.id = pm.person_id WHERE "
            + " AND ".join(where + ["m.name_key LIKE ?"] * len(words)),
            params + [f"%{w}%" for w in words],
        )
        if not found:
            return {
                "result": None,
                "coverage": gaps,
                "caveats": [
                    caveat("not_found", f"No roll call in {year_or_slug} names a member matching {name!r}."),
                    caveat("parser_recall", FLOOR_VOTE_GAPS),
                ],
            }
        if len(found) > 1:
            return {
                "result": {"members": found},
                "coverage": gaps,
                "caveats": [caveat("ambiguous", f"{len(found)} members match {name!r}: give more of the name.")],
            }
        member = found[0]
        member_ids = [member.pop("id")]
    counts = None
    if member is not None:
        if not member_ids:
            member_ids = [-1]
        ids = ",".join("?" * len(member_ids))
        where.append(f"v.id IN (SELECT vote_id FROM floor_vote_members WHERE member_id IN ({ids}))")
        params += member_ids
        # the member's vote and the winning side (winning_side), for `counts` and the `with_majority` filter
        mv = f"(SELECT fm.vote FROM floor_vote_members fm WHERE fm.vote_id = v.id AND fm.member_id IN ({ids}) LIMIT 1)"
        side = _WINNING_SIDE_SQL
        c = con.execute(
            f"SELECT COUNT(*), SUM(mv = 'yes'), SUM(mv = 'no'), SUM(mv = 'not voting'), SUM(mv IN ('yes', 'no') AND side"
            f" IS NOT NULL AND mv = side), SUM(mv IN ('yes', 'no') AND side IS NOT NULL AND mv <> side), MIN(year),"
            f" MAX(year) FROM (SELECT v.year, {mv} AS mv, {side} AS side FROM floor_votes v WHERE "
            + (" AND ".join(where) or "1")
            + ")",
            member_ids + params,
        ).fetchone()
        counts = {
            "yes": c[1] or 0,
            "no": c[2] or 0,
            "not_voting": c[3] or 0,
            "with_majority": c[4] or 0,
            "against_majority": c[5] or 0,
            "years": [c[6], c[7]] if c[0] else None,
        }
        if by_party:
            counts["with_party"] = _with_party_counts(con, where, params, member_ids)
        if with_majority is not None:
            where.append(f"{mv} IN ('yes', 'no') AND {side} IS NOT NULL AND ({mv} = {side}) = ?")
            params += member_ids + member_ids + [int(bool(with_majority))]
    cols = {r[1] for r in con.execute("PRAGMA table_info(floor_votes)")}
    read_by = "".join(f", v.{c}" for c in ("read_by", "question", "amendment_by", "history_check") if c in cols)
    clause = " AND ".join(where) or "1"
    total = con.execute(f"SELECT COUNT(*) FROM floor_votes v WHERE {clause}", params).fetchone()[0]
    # a person's or member's votes newest first, other lists in the journal's order, unless `order` says
    if order is not None and order.lower() not in ("asc", "desc"):
        return {"result": None, "coverage": gaps, "caveats": [caveat("not_found", f'No order {order!r}; use "asc" or "desc".')]}
    desc = (order or ("desc" if member is not None else "asc")).lower() == "desc"
    rows = _rows(
        con,
        "SELECT v.id, v.session_slug, v.chamber, v.date, v.measure, v.act_id, v.motion, v.outcome, v.outcome_basis,"
        " v.emergency, v.title, v.context, v.yes, v.no, v.not_voting, v.excused, v.absent, v.vacant, v.checks, v.notes,"
        f" v.page, v.source_url{read_by} FROM floor_votes v WHERE {clause} ORDER BY "
        # an undated roll call (1997-2002) last either way, by its bill
        + (
            "v.date IS NULL, v.date DESC, v.chamber, v.id DESC"
            if desc
            else "v.date IS NULL, v.date, v.chamber DESC, v.measure, v.id"
        )
        + " LIMIT ? OFFSET ?",
        params + [limit, max(0, int(offset or 0))],
    )
    if not rows:
        what = f" on {bill}" if bill else ""
        where_said = f" for {year_or_slug}" if year_or_slug else ""
        return {
            "result": None
            if not total and member is None
            else {
                "floor_votes": [],
                "total": total,
                "offset": offset,
                "limit": limit,
                **({"member": member, "counts": counts} if member is not None else {}),
            },
            "coverage": gaps,
            "caveats": [
                caveat(
                    "not_found",
                    f"No floor roll call{what} is held{where_said}" + (f" past offset {offset}" if total else "") + ".",
                ),
                caveat("parser_recall", FLOOR_VOTE_GAPS),
            ],
        }
    with_names = bool(bill)
    mine = set(member_ids)
    blocks, own_party = _party_blocks(con, [r["id"] for r in rows], member_ids) if by_party else ({}, {})
    for r in rows:
        r["emergency"] = bool(r["emergency"])
        r["checks"] = json.loads(r["checks"]) if r["checks"] else []
        r["notes"] = json.loads(r["notes"]) if r["notes"] else []
        r.setdefault("question", None)
        for k in ("context", "title", "notes", "act_id", "read_by", "amendment_by"):
            if not r.get(k):
                r.pop(k, None)
        names: list[dict] = []
        if member is not None or with_names:
            names = _rows(
                con,
                "SELECT fm.vote, fm.printed, fm.member_id, m.name, p.key AS person_id FROM floor_vote_members fm"
                " LEFT JOIN members m ON m.id = fm.member_id LEFT JOIN person_members pm ON pm.member_id = fm.member_id"
                " LEFT JOIN persons p ON p.id = pm.person_id WHERE fm.vote_id = ? ORDER BY fm.rowid",
                (r["id"],),
            )
        if member is not None:
            mv = next((n["vote"] for n in names if n["member_id"] in mine), None)
            r["member_vote"] = mv
            # the side the vote went to: a member voting against it is `with_majority: false`
            side = winning_side(r["outcome"], r["yes"], r["no"])
            r["with_majority"] = (mv == side) if mv in ("yes", "no") and side else None
            if by_party:
                r["with_party"] = _with_caucus(mv, blocks.get(r["id"], {}).get(own_party.get(r["id"]) or ""))
        if by_party and r["id"] in blocks:
            r["by_party"] = blocks[r["id"]]
        if compact and member is not None:
            r.pop("title", None)
            r.pop("context", None)
        if with_names:
            by: dict = {}
            for n in names:
                by.setdefault(n["vote"], []).append(
                    {
                        "printed": n["printed"],
                        **({"member": n["name"], "member_id": n["member_id"]} if n["member_id"] else {}),
                        **({"person_id": n["person_id"]} if n["person_id"] else {}),
                    }
                )
            r["votes"] = by
        r.pop("id")
    years = _session_years(con, (r["session_slug"] for r in rows))
    inside = rows and all(years.get(r["session_slug"]) in _FLOOR_JOURNAL_YEARS.get(r["chamber"], ()) for r in rows)
    caveats = [
        caveat(
            "parser_recall",
            "Roll calls as the chambers' journals print them, names as printed; the coverage's floor vote gaps note "
            "gives the years each journal holds and what each vote's outcome basis, checks and member link mean."
            if inside
            else FLOOR_VOTE_GAPS,
        )
    ]
    doubtful = [r for r in rows if r["checks"]]
    if doubtful:
        caveats.append(
            caveat("ocr_text", f"{len(doubtful)} of these roll calls do not add up (each roll call's checks say how).")
        )
    undated = [r for r in rows if not r.get("date")]
    if undated:
        caveats.append(caveat("parser_recall", f"{len(undated)} of these roll calls have no date (1997-2002: the bill's "
                              "status overview has no row with their counts; each one's notes say so); they sort last."))  # fmt: skip
    if any(r.get("read_by") for r in rows):
        caveats.append(
            caveat(
                "ocr_text",
                "A roll call marked as read by vision models has the tallies two vision models agree on, where "
                "the journal's OCR text does not add up, or names they mended in one that does; that mark lists any "
                'name only one of the two read ("one reader: Meza (glm-ocr)"), where the OCR\'s was plainly misread.',
            )
        )
    if by_party:
        caveats += _party_caveats(rows, member is not None)
    if offset + len(rows) < total:
        caveats.append(
            caveat(
                "truncated",
                f"Roll calls {offset + 1}-{offset + len(rows)} of {total}: ask for the next page (offset {offset + len(rows)}).",
            )
        )
    result = {"floor_votes": rows, "total": total, "offset": offset, "limit": limit}
    if member is not None:
        result["member"] = member
        result["counts"] = counts
    return {"result": result, "coverage": gaps, "caveats": caveats}


SPONSOR_GAPS = (
    "Sponsors come first from the journals' histories of bills, which name each measure's sponsors in both chambers "
    "(the first chamber's prime sponsors, then co-sponsors, each row's chamber saying whose): the Senate's journals (2007-2025) "
    "for every Senate measure and the House measures sent to the Senate, the House's (2015-2025) for every House "
    'measure; names as printed ("Allen S"), with a member link where one roster member fits. For a measure no history '
    "holds, the Senate journal's index of senators gives its Senate sponsors only (each row's source says which); a House "
    "measure of 2007-2014 that never reached the Senate has no sponsors here, and a senator the index stars as prime "
    "sponsor of a House measure is listed as a sponsor, never its prime sponsor: the star does not tell the role, and "
    "the bill's prime sponsor is a representative the index does not name. For 1997-2006, azleg.gov's pages of "
    "the time (as Wayback captured them, or fetched from azleg.gov where it never did; each row links to the copy read): a bill's status overview (1997-2003) gives each "
    "sponsor's role (prime, cosponsor), else its introduced text's \"Introduced by\" names (those before its colon "
    "prime, those after it co-sponsors); 2005-2006 hold only the bills whose texts were captured. 2026, whose journals "
    "are not posted, takes its introduced bills' names the same way, each linked to the copy read (azleg.gov or Wayback). An index senator's "
    "checks note where the starred or listed items differ from the index's printed totals (2007's OCR). Until "
    "2016 a Senate measure often has several prime sponsors; from 2017 one."
)


_SPONSOR_CAP = 3000  # rows: a wide range of years and a short name could list tens of thousands


def get_sponsors(
    con: sqlite3.Connection,
    year_or_slug=None,
    bill: str | None = None,
    name: str | None = None,
    person_id: str | None = None,
    limit: int = 500,
    offset: int = 0,
    bill_files: bool = False,
) -> dict:
    """Sponsorships in both chambers (the journals' histories of bills, the Senate journal's index of senators, the
    1997-2006 bill status overviews) in a year, a range of years ("2019-2024") or a session: of one `bill` (its prime sponsor
    and co-sponsors), one senator's measures (`name`), or one person's across every term (`person_id`,
    `year_or_slug` then optional). ``bill_files`` (opt-in) adds, under ``bill_file_sponsors``, the sponsors Arizona
    Memory's bill files of 1969-1996 print, with the same filters."""
    if bill_files:
        return _sponsors_with_files(con, year_or_slug, bill, name, person_id, limit, offset)
    try:
        con.execute("SELECT 1 FROM sponsors LIMIT 0")
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", "This index holds no sponsors.")]}
    gaps = {"sponsor_gaps": SPONSOR_GAPS}
    where, params = _years_where("s", year_or_slug)
    if bill:
        where.append("s.measure = ?")
        params.append(_bill_param(bill))
    for w in fold(name or "").split():
        where.append("(LOWER(s.name) LIKE ? OR m.name_key LIKE ?)")
        params += [f"%{w}%", f"%{w}%"]
    person = None
    if person_id:
        person, ids = _person_members(con, person_id)
        if not person:
            return {
                "result": None,
                "coverage": gaps,
                "caveats": [caveat("not_found", f"No person {person_id}; use find_person.")],
            }
        where.append(f"s.member_id IN ({','.join('?' * len(ids)) or 'NULL'})")
        params += ids
    elif not (bill or name) or not _years_where("s", year_or_slug)[0]:
        return {
            "result": None,
            "coverage": gaps,
            "caveats": [
                caveat(
                    "not_found", "Give a year or session (year_or_slug) with a bill or a sponsor's name, or a person (person_id)."
                )
            ],
        }
    cols = {r[1] for r in con.execute("PRAGMA table_info(sponsors)")}
    extra = "".join(f", s.{c}" for c in ("chamber", "source", "page") if c in cols)
    rows = _rows(
        con,
        "SELECT s.session_slug, s.measure, s.act_id, s.name AS printed, m.name AS member, s.member_id, p.key AS person_id,"
        f" s.district, s.role, s.chapter, s.vetoed, s.title, s.checks, s.source_url{extra} FROM sponsors s"
        " LEFT JOIN members m ON m.id = s.member_id LEFT JOIN person_members pm ON pm.member_id = s.member_id"
        " LEFT JOIN persons p ON p.id = pm.person_id"
        " WHERE " + " AND ".join(where) + " ORDER BY s.session_slug, s.role DESC, s.measure, s.name LIMIT ? OFFSET ?",
        params + [(limit := _limit(limit, 500, _SPONSOR_CAP)) + 1, max(0, int(offset or 0))],
    )
    cut = len(rows) > limit
    rows = rows[:limit]
    if not rows:
        said = (
            "No sponsorship is listed"
            + (f" for {year_or_slug}" if year_or_slug else "")
            + (f" {bill}" if bill else "")
            + (f" by {name!r}" if name else "")
            + (f" for {person_id}" if person_id else "")
            + "."
        )
        held = [y for (y,) in con.execute("SELECT DISTINCT year FROM sponsors")]
        if outside := not_covered(held, "sponsorships in its default sources (the journals and azleg.gov's pages)",
                                  asked_years(con, year_or_slug)):  # fmt: skip
            said = outside + (" " + hint if (hint := _bill_files_hint(con, year_or_slug, bill)) else "")
        return {
            "result": None,
            "coverage": gaps,
            "caveats": [caveat("not_found", said), caveat("parser_recall", SPONSOR_GAPS)],
        }
    # the chapter of the act a measure became, and whether the governor vetoed it whole (a line-item veto leaves the
    # act law): from the acts and vetoes tables, which the sponsor rows rarely carry themselves
    chapters = (
        dict(
            con.execute(
                "SELECT id, chapter FROM acts WHERE id IN ("
                + ",".join("?" * len({r["act_id"] for r in rows if r["act_id"]}))
                + ")",
                sorted({r["act_id"] for r in rows if r["act_id"]}),
            ).fetchall()
        )
        if any(r["act_id"] for r in rows)
        else {}
    )
    slugs = sorted({r["session_slug"] for r in rows})
    vetoed = (
        {
            (v[0], v[1])
            for v in con.execute(
                "SELECT session_slug, bill FROM vetoes WHERE COALESCE(line_item, 0) = 0 AND bill IS NOT NULL AND session_slug IN ("
                + ",".join("?" * len(slugs))
                + ")",
                slugs,
            )
        }
        if slugs
        else set()
    )
    for r in rows:
        if r["chapter"] is None and r["act_id"] in chapters:
            r["chapter"] = chapters[r["act_id"]]
        r["vetoed"] = bool(r["vetoed"]) or (r["session_slug"], re.sub(r"\s", "", r["measure"] or "").upper()) in vetoed
        r["checks"] = json.loads(r["checks"]) if r["checks"] else []
        for k in ("act_id", "chapter", "member", "member_id", "person_id", "district", "checks", "page"):
            if r.get(k) in (None, []):
                r.pop(k, None)
    years = _session_years(con, (r["session_slug"] for r in rows))
    inside = rows and all(years.get(r["session_slug"]) in _SPONSOR_HISTORY_YEARS for r in rows)
    caveats = [
        caveat(
            "parser_recall",
            "Sponsors from the journals' histories of bills, names as printed; the coverage's sponsor gaps note gives "
            "the years each source holds."
            if inside
            else SPONSOR_GAPS,
        )
    ]
    if bill and rows[0]["measure"].startswith("H") and not any(r.get("chamber") == "house" for r in rows):
        caveats.append(
            caveat(
                "parser_recall",
                "A House measure no history of bills holds: only its Senate co-sponsors are listed; its House sponsors are "
                "not known from the journals.",
            )
        )
    doubtful = sorted({r["printed"] for r in rows if r.get("checks")})
    if doubtful:
        caveats.append(
            caveat("ocr_text", "The index's totals disagree for " + ", ".join(doubtful) + " (each one's checks say how).")
        )
    result: dict = {"sponsors": rows}
    if person:
        result["person"] = person
    if cut:
        caveats.append(
            caveat(
                "truncated",
                f"{limit} sponsorships from offset {max(0, int(offset or 0))} are returned: ask for the next page "
                f"(offset {max(0, int(offset or 0)) + limit}), or narrow the years or the name.",
                next_offset=max(0, int(offset or 0)) + limit,
            )
        )
    return {"result": result, "coverage": gaps, "caveats": caveats}


def _sponsors_with_files(con, year_or_slug, bill, name, person_id, limit, offset) -> dict:
    """get_sponsors's own answer with the bill files' sponsors beside it (``bill_file_sponsors``); where the index's
    own sources hold none (before 1997), the files' alone."""
    res = get_sponsors(con, year_or_slug, bill, name, person_id, limit, offset)
    if not _bill_files_held(con):
        res["caveats"] = [*res["caveats"], caveat("not_found", "This index holds no bill files (1969-1996).")]
        return res
    rows = _bill_file_sponsorships(con, year_or_slug, bill, name, person_id, _limit(limit, 500, _SPONSOR_CAP))
    if not rows:
        return res
    if res["result"] is None:  # nothing from the journals or azleg.gov: the files' sponsors are the answer
        res = {"result": {"sponsors": []}, "coverage": res["coverage"], "caveats": []}
    res["result"]["bill_file_sponsors"] = rows
    res["coverage"] = {**res["coverage"], **bill_files_coverage(con, year_or_slug)}
    res["caveats"] = [
        *res["caveats"],
        caveat(
            "ocr_text",
            "The bill files' sponsors are under bill_file_sponsors, as printed (the history reports' capitals; prime "
            "marked P from 1993, else role sponsor, first listed first), each with a member link where one roster "
            "member of the chamber fits. " + BILL_FILES_SOURCE,
        ),
    ]
    return res


COMMITTEE_GAPS = (
    "Committee rosters come from outside the Session Laws (each row's as-of date says when): azleg.gov's committee pages as "
    "the Wayback Machine captured them (2003-2016, a few before, each a snapshot of its capture date); the "
    "journals' printed rosters (the Senate's from 2007, the House's for 2009 and from 2015); and from 2017 azleg.gov's member "
    "pages' committee assignments, only for the members whose pages were captured (each row's source gives how many); "
    "and the Senate journal's index of senators (2007 on), each senator's standing committees as the session "
    "closed, for the seats none of the others gives (a senator appointed during the session; 'chair from "
    "2025-02-27' is a seat held from that day). The list of members without seats names the session's members none of these gives a seat. A missing member is not "
    "evidence they sat on no committee."
)


def _members_without_seats(con: sqlite3.Connection, slug: str) -> list[dict]:
    """The session's members (its roster) whom no committee row of the session names, by chamber and surname: the
    same surname, or one a letter or two apart (``persons.edit1``: the roster's "LIGOURI" for the committees'
    "Liguori", 2024) that no other member of the session has."""
    from azlex_tools.people import persons as P

    try:
        missing = [
            dict(r)
            for r in con.execute(
                "SELECT chamber, name, district, surname_key FROM members m WHERE session_slug = ? AND NOT EXISTS"
                " (SELECT 1 FROM committees c WHERE c.session_slug = m.session_slug AND c.chamber IN (m.chamber, 'joint')"
                " AND c.surname_key = m.surname_key) ORDER BY chamber DESC, district, name",
                (slug,),
            )
        ]
        if not missing:
            return []
        members = {k for (k,) in con.execute("SELECT DISTINCT surname_key FROM members WHERE session_slug = ?", (slug,))}
        seats = con.execute("SELECT DISTINCT chamber, surname_key FROM committees WHERE session_slug = ?", (slug,)).fetchall()
    except sqlite3.OperationalError as e:  # an index built before the committees table
        _schema_gap(e)
        return []
    out = []
    for m in missing:
        sk = m.pop("surname_key")
        if not any(c in (m["chamber"], "joint") and k and k not in members and sk and P.edit1(sk, k) for c, k in seats):
            out.append(m)
    return out


COMMITTEE_VOTE_GAPS = (
    "Committee roll calls come from the chambers' committee minutes on azleg.gov (legtext/<legislature>/<session>/"
    "comm_min), captured live or through the Wayback Machine, and from azleg.gov's bill status pages; the years "
    "each chamber holds are said at the end and in coverage. A meeting never captured is missing, so "
    "absence is no evidence. Each gives the bill (or a governor's nominee, with the nominee's name and office), the "
    "motion, the recommendation (DP, DPA, DPA/SE, DNP; 'confirm'), the outcome and the counts: the House's are ayes, "
    "nays, present and absent, the Senate's ayes, nays and not voting. The minutes print only the counts (the "
    "members' votes were an attachment they leave out); a roll call from the bill status pages lists every member's "
    "vote (the years are listed in the coverage, each linked to its Wayback page)."
    " Their committee is named where the minutes filed under its code name it (the same Legislature's, or every "
    "Legislature's alike: about three in four); else it stays the printed code (GES, CANR, a code reused for two "
    "committees such as the Senate's ED), the vote's notes saying which; one the minutes also hold carries the names "
    "on that row. The notes also say where the motion's bill "
    "differs from the heading it sits under."
)
_FEW_VOTES = 100  # a chamber's year with fewer committee votes than this is said to hold only a few
_COMMITTEE_VOTE_COVERAGE: dict[tuple, dict] = {}


def _committee_vote_coverage(con: sqlite3.Connection) -> dict:
    """What committee_votes holds, read from the table: each chamber's votes a year, the years with few, the years
    whose rows list members' votes, and how many minutes files the votes come from."""
    key = _file_key(con)
    if key and key in _COMMITTEE_VOTE_COVERAGE:
        return _COMMITTEE_VOTE_COVERAGE[key]
    by: dict[str, dict[int, int]] = {}
    for chamber, year, n in con.execute(
        "SELECT chamber, year, COUNT(*) FROM committee_votes WHERE chamber IS NOT NULL GROUP BY 1, 2 ORDER BY 1, 2"
    ):
        by.setdefault(str(chamber), {})[int(year)] = n
    try:
        named = [y for (y,) in con.execute(
            "SELECT DISTINCT v.year FROM committee_votes v JOIN committee_vote_members cm ON cm.vote_id = v.id ORDER BY 1")]  # fmt: skip
    except sqlite3.OperationalError as e:  # an index built before the table
        _schema_gap(e)
        named = []
    files = con.execute("SELECT COUNT(DISTINCT source_url) FROM committee_votes WHERE source_url LIKE '%comm_min%'").fetchone()[0]
    out = {
        "votes_by_chamber_year": by,
        "few_votes": {c: [y for y, n in ys.items() if n < _FEW_VOTES] for c, ys in by.items()},
        "member_votes_years": _runs(named),
        "minutes_files": files,
    }
    if key:
        _COMMITTEE_VOTE_COVERAGE[key] = out
    return out


def _committee_vote_held(cov: dict) -> str:
    """Each chamber's years with committee votes, and the years with only a few, in words."""
    parts = []
    for c, ys in sorted(cov["votes_by_chamber_year"].items()):
        few = cov["few_votes"].get(c) or []
        parts.append(
            f"{c.capitalize()} {_years_said(ys)}"
            + (f" (under {_FEW_VOTES} votes in {_years_said(few)})" if few else "")
        )  # fmt: skip
    return "Held by chamber: " + "; ".join(parts) + "." if parts else "No committee votes are held."


def get_committee_votes(
    con: sqlite3.Connection, year_or_slug=None, bill: str | None = None, committee: str | None = None, limit: int = 200
) -> dict:
    """The committee roll calls of a session (or year), optionally on one bill or in one committee."""
    try:
        con.execute("SELECT 1 FROM committee_votes LIMIT 0")
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", "This index holds no committee votes.")]}
    where, params = [], []
    if year_or_slug is not None:
        y = str(year_or_slug)
        where.append("year = ?" if y.isdigit() else "session_slug = ?")
        params.append(int(y) if y.isdigit() else y)
    if bill:
        where.append("bill = ?")
        params.append(_bill_param(bill))
    for w in (w for w in fold(committee or "").split() if w not in ("and", "of", "the", "on")):
        where.append("LOWER(committee) LIKE ?")
        params.append(f"%{w}%")
    if not where:
        return {
            "result": None,
            "coverage": {},
            "caveats": [caveat("not_found", "Give a year or session, a bill or a committee.")],
        }
    sql = " WHERE " + " AND ".join(where)
    total = con.execute("SELECT COUNT(*) FROM committee_votes" + sql, params).fetchone()[0]
    rows = _rows(
        con,
        "SELECT id, session_slug, year, date, chamber, committee, bill, act_id, recommendation, outcome, ayes, nays, counts,"
        " mover, nominee, office, motion, notes, source_url, wayback_url FROM committee_votes"
        + sql
        + " ORDER BY date IS NULL, date, chamber, committee, id LIMIT ?",
        [*params, _limit(limit, 200, 1000)],
    )
    # each member's vote where the roll call printed names (1997-2002, azleg.gov's bill status pages)
    try:
        ids = [r["id"] for r in rows]
        named: dict[int, dict] = {}
        for n in (
            _rows(
                con,
                "SELECT cm.vote_id, cm.vote, cm.printed, cm.member_id, m.name, p.key AS person_id FROM committee_vote_members cm"
                " LEFT JOIN members m ON m.id = cm.member_id LEFT JOIN person_members pm ON pm.member_id = cm.member_id"
                f" LEFT JOIN persons p ON p.id = pm.person_id WHERE cm.vote_id IN ({','.join('?' * len(ids))}) ORDER BY cm.rowid",
                ids,
            )
            if ids
            else []
        ):
            named.setdefault(n["vote_id"], {}).setdefault(n["vote"], []).append(
                {"printed": n["printed"], **({"member": n["name"], "member_id": n["member_id"]} if n["member_id"] else {}),
                 **({"person_id": n["person_id"]} if n["person_id"] else {})}
            )  # fmt: skip
    except sqlite3.OperationalError as e:  # an index built before the table
        _schema_gap(e)
        named = {}
    for r in rows:
        if r["id"] in named:
            r["votes"] = named[r["id"]]
        r.pop("id")
    cov = _committee_vote_coverage(con)
    caveats = [caveat("parser_recall", COMMITTEE_VOTE_GAPS + " " + _committee_vote_held(cov))]
    if not rows:
        said = "No committee roll call matches."
        y = str(year_or_slug) if year_or_slug is not None else ""
        if not y.isdigit() and y:
            y = str((_session_years(con, [y]) or {}).get(y) or "")
        if y.isdigit():
            held = {c: ys.get(int(y), 0) for c, ys in cov["votes_by_chamber_year"].items()}
            none = [c.capitalize() for c, n in sorted(held.items()) if not n]
            if none:
                others = [f"the {c.capitalize()} holds {n}" for c, n in sorted(held.items()) if n]
                said += (
                    f" The index holds no {' or '.join(none)} committee votes for {y}: not covered, so no evidence that "
                    "no committee voted" + (f" ({', '.join(others)})" if others else "") + "."
                )
        caveats.insert(0, caveat("not_found", said))
    return {
        "result": {"total": total, "votes": [{k: v for k, v in r.items() if v is not None} for r in rows]},
        "coverage": {
            "years_by_chamber": {c: _runs(ys) for c, ys in cov["votes_by_chamber_year"].items()},
            "few_votes": {c: _runs(ys) for c, ys in cov["few_votes"].items() if ys},
            "member_votes_years": cov["member_votes_years"],
            "minutes_files": cov["minutes_files"],
        },
        "caveats": caveats,
    }


def get_committees(
    con: sqlite3.Connection,
    year_or_slug=None,
    committee: str | None = None,
    name: str | None = None,
    names_only: bool = False,
    year_from: int | None = None,
    year_to: int | None = None,
    person_id: str | None = None,
    role: str | None = None,
) -> dict:
    """The committees of a session (or each session of a year) and their members, optionally one committee (any
    words of its name) or one person's seats. Opt-in: ``year_from``/``year_to`` (with or without ``year_or_slug``) bound
    the years, ``person_id`` keeps the seats tied to that person (as get_person ties them), ``role`` the seats of that
    role ("chair", "vice chair", "member"; a dated one such as "member until 2024-03-20" counts as its role)."""
    if year_or_slug is None and year_from is None and year_to is None and not person_id:
        return {"result": None, "coverage": {}, "caveats": [caveat(
            "not_found", "Give a year or session, a range of years, or a person.")]}  # fmt: skip
    narrowed = {
        k: v
        for k, v in (("year_from", year_from), ("year_to", year_to), ("person_id", person_id), ("role", role))
        if v is not None and v != ""
    }
    where, params = [], []
    y = str(year_or_slug)
    if year_or_slug is not None:
        where.append("year = ?" if y.isdigit() else "session_slug = ?")
        params.append(int(y) if y.isdigit() else y)
    if year_from is not None:
        where.append("year >= ?")
        params.append(int(year_from))
    if year_to is not None:
        where.append("year <= ?")
        params.append(int(year_to))
    if role:  # "chair" is not "vice chair"; "member until 2024-03-20" is a member's seat
        where.append("(LOWER(role) = ? OR LOWER(role) LIKE ?)")
        params += [str(role).strip().lower(), f"{str(role).strip().lower()} %"]
    if person_id:  # the person's surnames first, then the seats _seat_persons ties to them
        try:
            keys = [k for (k,) in con.execute(
                "SELECT DISTINCT m.surname_key FROM persons p JOIN person_members pm ON pm.person_id = p.id"
                " JOIN members m ON m.id = pm.member_id WHERE p.key = ?", (str(person_id),)) if k]  # fmt: skip
        except sqlite3.OperationalError as e:  # an index built before the persons table
            _schema_gap(e)
            keys = []
        where.append(f"surname_key IN ({','.join('?' * len(keys))})" if keys else "0")
        params += keys
    # "Ways and Means" finds "Ways & Means": the joining words are not matched
    for w in (w for w in fold(committee or "").split() if w not in ("and", "of", "the", "on")):
        where.append("LOWER(committee) LIKE ?")
        params.append(f"%{w}%")
    for w in fold(name or "").split():
        where.append("name_key LIKE ?")
        params.append(f"%{w}%")
    cols = "session_slug, year, chamber, committee, role, name, source, as_of"
    try:  # a seat carried from the legislature's first session (azlex_tools.people.committees.carry_over)
        con.execute("SELECT carried_from FROM committees LIMIT 0")
        cols += ", carried_from"
    except sqlite3.OperationalError as e:  # an index built before the column
        _schema_gap(e)
        pass
    rows = _rows(
        con,
        f"SELECT {cols}{', surname_key' if person_id else ''} FROM committees WHERE " + " AND ".join(where)
        + (" ORDER BY year, session_slug, chamber DESC, committee, id" if narrowed
           else " ORDER BY session_slug, chamber DESC, committee, id"),
        params,
    )  # fmt: skip
    if person_id:
        _seat_persons(con, rows)
        rows = [r for r in rows if r.pop("person_id") == str(person_id)]
        for r in rows:
            r.pop("surname_key", None)
    if narrowed and not rows:
        asked = "; ".join(f"{k}={v!r}" for k, v in (("year_or_slug", year_or_slug), ("committee", committee),
                                                      ("name", name), *narrowed.items()) if v is not None)  # fmt: skip
        return {"result": None, "coverage": {"filtered": narrowed},
                "caveats": [caveat("not_found", f"No committee seat matches {asked}."),
                            caveat("parser_recall", COMMITTEE_GAPS)]}  # fmt: skip
    if not rows and (committee or name):
        # the session has rosters, and none matches the filter: say so, with the committees it has
        held = _rows(
            con,
            "SELECT DISTINCT chamber, committee FROM committees WHERE "
            + ("year = ?" if y.isdigit() else "session_slug = ?")
            + " ORDER BY chamber DESC, committee",
            (params[0],),
        )
        if held:
            asked = "; ".join(f"{k}={v!r}" for k, v in (("committee", committee), ("name", name)) if v)
            text = (
                f"The committee rosters for {year_or_slug} hold no seat matching {asked}. "
                "The committees held: " + "; ".join(f"{r['committee']} ({r['chamber']})" for r in held) + "."
            )
            out = [caveat("not_found", text)]
            if re.search(r"\breference\b|\bCOR\b|\bad hoc\b", f"{committee or ''}", re.I):
                text = (
                    "Committees of reference and ad hoc committees are listed on the Legislature's member pages "
                    "without the session they belong to. Only pages captured while the session asked for was the "
                    "current one are used for them: a later capture shows the members' later seats. Where no such page "
                    "was captured, this index has no members for these committees, which does not mean they had none."
                )
                out.append(caveat("parser_recall", text))
            return {"result": None, "coverage": {}, "caveats": out}
    if not rows:
        # the same legislature's other session may hold one: the 57th's snapshot is filed under its 2nd Regular Session
        slugs = [
            r["slug"]
            for r in _rows(
                con,
                "SELECT slug FROM sessions WHERE " + ("year = ?" if y.isdigit() else "slug = ?"),
                (int(y) if y.isdigit() else y,),
            )
        ]
        legs = {s.split("-legislature")[0] for s in slugs}
        other = [
            r["session_slug"]
            for r in _rows(con, "SELECT DISTINCT session_slug FROM committees")
            if r["session_slug"].split("-legislature")[0] in legs
        ]
        text = f"No committee roster for {year_or_slug}." + (
            f" The same legislature's roster is held under {', '.join(other)}; it stands for its own capture date."
            if other
            else ""
        )
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", text), caveat("parser_recall", COMMITTEE_GAPS)]}
    grouped: dict = {}
    for r in rows:
        key = (r["session_slug"], r["chamber"], r["committee"])
        grouped.setdefault(
            key,
            {
                "session_slug": r["session_slug"],
                "chamber": r["chamber"],
                "committee": r["committee"],
                "source": r["source"],
                "as_of": r["as_of"],
                "members": [],
            },
        )["members"].append(
            {"name": r["name"], "role": r["role"], **({"carried_from": r["carried_from"]} if r.get("carried_from") else {})}
        )
    # one person's seats: the sessions' other members without a seat are not theirs to list
    missing = {} if person_id else {slug: _members_without_seats(con, slug) for slug in sorted({r["session_slug"] for r in rows})}
    caveats = []  # the committee gaps note is the coverage's, given once
    short = {slug: ms for slug, ms in missing.items() if ms}
    carried = sorted({(r["session_slug"], r["carried_from"], r["name"]) for r in rows if r.get("carried_from")})
    if carried:
        by: dict[tuple[str, str], list[str]] = {}
        for slug, frm, who in carried:
            by.setdefault((slug, frm), []).append(who)
        caveats.append(
            caveat(
                "parser_recall",
                "No captured page or printed roster gives these members' seats for the session, so their seats of the "
                "legislature's first session are given, with the session they come from: committees usually carry over, but a change "
                "between the sessions is not known. "
                + "; ".join(
                    f"{session_name(slug).removeprefix('the ')} from {session_name(frm).removeprefix('the ')}: {', '.join(ws)}"
                    for (slug, frm), ws in by.items()
                )
                + ".",
            )
        )
    if short:
        caveats.append(
            caveat(
                "parser_recall",
                "No seat is held for these members, so a committee may be missing them: "
                + "; ".join(
                    f"{session_name(slug).removeprefix('the ')}: {len(ms)} ({', '.join(m['name'] for m in ms[:25])}"
                    f"{', ...' if len(ms) > 25 else ''})"
                    for slug, ms in short.items()
                )
                + ".",
            )
        )
    # a session's source note once, not on each of its committees (a 2025 roster repeated it 93 times: 30 of 78 KB)
    sources = {}
    for c in grouped.values():
        sources.setdefault(c["session_slug"], c.pop("source"))
    committees_out = list(grouped.values())
    if names_only:  # which committees there are, to ask for one by name
        committees_out = [
            {k: c[k] for k in ("session_slug", "chamber", "committee", "as_of")} | {"seats": len(c["members"])}
            for c in committees_out
        ]
    return {
        "result": {"committees": committees_out, "sources": sources, "members_without_seats": missing},
        "coverage": {"committee_gaps": COMMITTEE_GAPS, **({"filtered": narrowed} if narrowed else {})},
        "caveats": caveats,
    }


OFFICE_NAMES = {
    "governor": "Governor",
    "secretary of state": "Secretary of State",
    "attorney general": "Attorney General",
    "treasurer": "State Treasurer",
    "state treasurer": "State Treasurer",
    "auditor": "State Auditor",
    "superintendent": "Superintendent of Public Instruction",
    "mine inspector": "State Mine Inspector",
    "chief justice": "Chief Justice",
    "justice": "Justice",
    "senator": "Senator",
    "representative": "Representative",
    "corporation commissioner": "Commissioner",
    "corporation commission": "Commissioner",
    "commissioner": "Commissioner",
    "supreme court justice": "Justice",
    "supreme court": "Justice",
}
# the words index.note_general_appropriations adds to a general appropriation act's effective_note (kept as the
# index writes them: the MCP server reads an index built from the same commit)
GENERAL_APPROPRIATION_NOTE = (
    "As a general appropriation act this may have taken effect on signing (Ariz. Const. art. 4, pt. 1, § 1(3)); the "
    "date shown is the general effective date."
)
# the full office names in any case ("superintendent of public instruction", "state mine inspector")
_OFFICE_BY_LOWER = {v.lower(): v for v in OFFICE_NAMES.values()}
# one holder printed under two names (reviewed): Lisa Graham, Superintendent of Public Instruction from 1995, is
# listed as "LISA GRAHAM" in the 1995 volume and "LISA GRAHAM KEEGAN" from 1996 (a married name; the State Library's
# legislators list has her House service as "Keegan, Lisa Graham"). Keys and values are as _clean_holder folds them.
HOLDER_ALIASES = {"lisa graham": "lisa graham keegan"}
# an office whose holders the lists print under more than one title within one body (the commission's chairman, the
# court's chief justice): every title counts as holding it, each row keeping its title as the holder's role that year
OFFICE_TITLES = {
    "Commissioner": ("Corporation Commission", ("Commissioner", "Chairman", "Member")),
    "Justice": ("Supreme Court", ("Justice", "Chief Justice", "Vice Chief Justice")),
}
FIXED_TERM = {
    "Governor",
    "Secretary of State",
    "Attorney General",
    "State Treasurer",
    "State Auditor",
    "Superintendent of Public Instruction",
    "State Mine Inspector",
}  # elected together, on the governor's terms
SINGLE_OFFICES = {
    "Governor",
    "Secretary of State",
    "Attorney General",
    "State Treasurer",
    "State Auditor",
    "Superintendent of Public Instruction",
    "State Mine Inspector",
    "Chief Justice",
}
OFFICEHOLDER_GAPS = (
    "Officeholders are read from the officials list most volumes print (1936 on, none 1938-1949) and, for "
    "the governor, from the governor's messages (1912 on) and the governor's signature under proclamations "
    "and veto letters. The volume of 1929 names no governor, so a change of office in that year is not seen; a "
    "governor's term with no message or signature held is missed."
)
# a short form that shares no first letter with the name it stands for: one person under either
_SHORT_FORMS = {
    frozenset(p)
    for p in (
        ("bob", "robert"), ("rob", "robert"), ("bill", "william"), ("dick", "richard"), ("ted", "edward"),
        ("ned", "edward"), ("ted", "theodore"), ("peggy", "margaret"), ("betty", "elizabeth"), ("beth", "elizabeth"),
        ("liz", "elizabeth"), ("tony", "anthony"), ("gene", "eugene"), ("bert", "albert"), ("bert", "herbert"),
        ("kate", "catherine"), ("sandy", "alexander"), ("hank", "henry"), ("jack", "john"), ("polly", "mary"),
    )
}  # fmt: skip
_JUNK = re.compile(r"^(?:[a-z]{1,3}|[b-df-hj-np-tv-z]{2,3})$")  # "tt", "br", "kc": specks of a leader read as letters


def _glyphs(s: str) -> str:
    """Letter pairs the OCR reads for one letter folded to it: "icyl" for kyl, "rn" for m."""
    return s.replace("ic", "k").replace("rn", "m")


def _clean_holder(name: str) -> str:
    words = [w for w in fold(name).split() if not _JUNK.match(w) or len(fold(name).split()) <= 2] or fold(
        name
    ).split()  # "J ON KYL"
    return " ".join(w for w in words if w not in ("jr", "sr", "ii", "iii", "iv"))


_LEFT_EARLY = re.compile(r"\b(?:resigned|deceased|died|impeached|removed|confirmed|sworn\s+in\s+as|appointed\s+to)\b", re.I)


_GIVEN: dict[tuple, set[str]] = {}


def _file_key(con: sqlite3.Connection) -> tuple | None:
    """The index file a connection reads, as (path, size, modification time): what a cache of its answers is kept
    under, so a file replaced by fetch-data is read again; None for an in-memory index, which is not cached at all
    (``id(con)`` was reused by a later connection's, which then got the earlier one's answers)."""
    if (key := getattr(con, "file_key", None)) is not None:
        return key  # the file as opened (open_db), whatever now sits at its path
    row = next((r for r in con.execute("PRAGMA database_list") if r[1] == "main"), None)
    path = row[2] if row else ""
    if not path:
        return None
    st = Path(path).stat()
    return (path, st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)


def _given_names(con: sqlite3.Connection) -> set[str]:
    """Words read as a given name at least three times across the legislators' rosters ("tom", "jan", "adrian")."""
    key = _file_key(con)
    if key is not None and key in _GIVEN:
        return _GIVEN[key]
    counts = collections.Counter()
    for (nk,) in con.execute("SELECT name_key FROM members"):  # not the officials, whose misreadings repeat ("lom horne")
        for w in (nk or "").split()[:-1]:
            counts[w] += 1
    got = {w for w, n in counts.items() if n >= 3 and len(w) > 1}
    if key is not None:
        _GIVEN[key] = got
    return got


def term_start(year: int) -> bool:
    """Whether a governor's term began in January of the year: every odd year to 1969, every fourth from 1971."""
    return year % 2 == 1 if year < 1971 else (year - 1971) % 4 == 0


def senate_term_start(year: int) -> bool:
    """Whether one of Arizona's two U.S. Senate seats began a term in January of the year: class 3 in 2017, 2023 and
    every sixth year from them, class 1 in 2019, 2025 and so on."""
    return year % 6 in (1, 3)


def _congress_partials(canon: str, holders: list[dict], ev: list[dict]) -> None:
    """Partial terms in Congress. A representative first seen in an even year, in a district another held the year
    before, came in mid-term (and that one left); a senator first seen in a year neither seat began a term, the
    record running the year before, came in mid-term, and a senator last seen that year or the one before left."""
    years_seen = {e["year"] for e in ev}

    def flag(h, key, text, sessions):
        p = h.setdefault("partial_term", {"inferred": True, "evidence_sessions": sessions})
        p.setdefault(key, text)
        p["reason"] = "; ".join(filter(None, [p.get("start"), p.get("end")]))

    if canon == "Representative":
        district = {}  # (year, district) -> holders seen
        for h in holders:
            for e in ev:
                if e["cluster"] is h["_c"] and e.get("district"):
                    district.setdefault((e["year"], e["district"]), []).append(h)
        for h in holders:
            first = [e for e in ev if e["cluster"] is h["_c"] and e["year"] == h["first_year"] and e.get("district")]
            if not first or h["first_year"] % 2 == 1:
                continue
            before = [o for o in district.get((h["first_year"] - 1, first[0]["district"]), []) if o is not h]
            if before:
                flag(
                    h,
                    "start",
                    f"took office mid-term: first seen in {h['first_year']} (an even year) in district {first[0]['district']}",
                    h["sessions"][:2],
                )
                for o in before:
                    flag(
                        o,
                        "end",
                        f"left office mid-term: succeeded in district {first[0]['district']} by {h['name']} "
                        f"(first seen {h['first_year']})",
                        o["sessions"][-2:],
                    )
    elif canon == "Senator":
        last = max(years_seen, default=0)
        for h in holders:
            if not senate_term_start(h["first_year"]) and h["first_year"] - 1 in years_seen:
                flag(
                    h,
                    "start",
                    f"took office mid-term: first seen in {h['first_year']}, not a year either seat began a term",
                    h["sessions"][:2],
                )
                for o in holders:
                    if (
                        o is not h
                        and h["first_year"] - 1 <= o["last_year"] <= h["first_year"]
                        and o["last_year"] < last
                        and not senate_term_start(o["last_year"] + 1)
                    ):
                        flag(
                            o,
                            "end",
                            f"left office mid-term: succeeded by {h['name']} (first seen {h['first_year']})",
                            o["sessions"][-2:],
                        )


def _one_letter_apart(a: str, b: str) -> bool:
    """Two spellings one letter apart, case and accents aside ("DeWitt", "DeWit"; not "Márquez", "Marquez")."""
    a, b = fold(a).lower(), fold(b).lower()
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    short, long_ = sorted((a, b), key=len)
    return any(long_[:i] + long_[i + 1 :] == short for i in range(len(long_)))


def _general_winners(con: sqlite3.Connection, canon: str) -> list[tuple[int, str]]:
    """The canvassed general-election winners of a statewide office, (election year, name): the races' own office
    words, a race's term in parentheses aside ("Corporation Commissioner (Term Expiring ...)")."""
    want = "Corporation Commissioner" if canon == "Commissioner" else canon
    try:
        rows = con.execute(
            "SELECT election_year, office, candidate FROM election_results WHERE winner = 1 AND district IS NULL"
            " AND status IS NULL AND election LIKE '% General'"
        ).fetchall()
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return []
    return [(y, c) for y, o, c in rows if re.sub(r"\s*\(.*", "", o).strip() == want]


def _canvass_spelling(h: dict, winners: list[tuple[int, str]]) -> None:
    """A holder whose name the officials lists print one letter from the name of the winner of an election that
    seated them (one held from two years before they are first seen to the year before they are last seen) takes
    the canvass's spelling; the lists' stays in ``variants`` and ``name_from`` says so. The Treasurer the 2015, 2017
    and 2018 volumes print "JEFF DeWITT" is the 2014 canvass's Jeff DeWit."""
    for year, cand in sorted(winners):
        if h["first_year"] - 2 <= year <= h["last_year"] - 1 and _one_letter_apart(cand, h["name"] or ""):
            if h["name"] not in h["variants"]:
                h["variants"] = sorted({*h["variants"], h["name"]})
            h["name_from"] = f"the canvass of the {year} general election; the officials lists print {h['name']}"
            h["name"] = cand
            return


def get_officeholders(con: sqlite3.Connection, office: str, year_from: int | None = None, year_to: int | None = None) -> dict:
    """Who held a statewide office, in order, with the first and last session each is seen in, from the officials
    lists the Session Laws print and, for the governor, the governor's messages."""
    key = re.sub(r"\s+", " ", office.strip().lower())
    canon = OFFICE_NAMES.get(key) or _OFFICE_BY_LOWER.get(key) or office.strip()
    lo, hi = year_from or 0, year_to or 9999
    ev = []  # (year, slug, name, source, note, order)
    if canon in OFFICE_TITLES:
        body, titles = OFFICE_TITLES[canon]
        where = f"o.body = ? AND o.office IN ({','.join('?' * len(titles))})"
        params: tuple = (body, *titles)
    else:
        where = "o.office = ? AND o.body IN ('State', 'Supreme Court', 'Congress', 'Corporation Commission')"
        params = (canon,)
    for i, r in enumerate(
        _rows(
            con,
            "SELECT o.year, o.session_slug, o.name, o.office, o.note, o.district, o.source_pages FROM officials o"
            f" WHERE {where} ORDER BY o.year, o.session_slug, o.id",
            params,
        )
    ):
        ev.append(
            {
                "year": r["year"],
                "slug": r["session_slug"],
                "name": r["name"],
                "source": "officials list",
                "role": r["office"] if canon in OFFICE_TITLES else None,
                "note": r["note"],
                "district": r["district"],
                "pages": json.loads(r["source_pages"] or "[]"),
                "order": i,
            }
        )
    if canon == "Governor":
        years = {s: y for s, y in con.execute("SELECT slug, year FROM sessions")}
        for r in _rows(
            con,
            "SELECT year, session_slug, governor, governor_from, date, session_named, source_pages FROM governor_messages"
            " WHERE governor IS NOT NULL AND governor_from IN ('heading', 'signature')",
        ):
            slug = r["session_named"] or r["session_slug"]
            y = int(r["date"].split()[-1]) if r["date"] else years.get(slug, r["year"])
            ev.append(
                {
                    "year": y,
                    "slug": slug,
                    "name": r["governor"],
                    "source": f"governor's message ({r['governor_from']})",
                    "note": r["date"],
                    "pages": json.loads(r["source_pages"] or "[]"),
                    "order": -1,
                }
            )
        try:  # signed as governor under a proclamation or veto letter: the only record for 1938-1949 (index.py)
            sigs = _rows(
                con, "SELECT year, session_slug, name, pages, proclaims FROM governor_signatures ORDER BY year, session_slug, id"
            )
        except sqlite3.OperationalError as e:
            _schema_gap(e)
            try:
                sigs = _rows(
                    con,
                    "SELECT year, session_slug, name, pages, 0 AS proclaims FROM governor_signatures"
                    " ORDER BY year, session_slug, id",
                )
            except sqlite3.OperationalError as e:
                _schema_gap(e)
                sigs = []
        # a name signed in one session only is another state's governor on a compact (Nevada's Scrugham,
        # Sonora's Gutierrez Cazares) or a predecessor's letter reprinted; keep it only if another source names him
        named = {(_clean_holder(e["name"]).split() or [""])[-1] for e in ev}
        sessions_of = collections.defaultdict(set)
        for r in sigs:
            sessions_of[(_clean_holder(r["name"]).split() or [""])[-1]].add(r["session_slug"])
        # the governors a session's own messages and officials list name: a signature of another in that session's
        # volume, not dated to the year before, is a predecessor's document reprinted after the successor took
        # office (Goddard's proclamation of the 1966 election, "Date: November 29, 1966", in 1967's first special
        # session, whose message names Williams; Campbell's in 1923, Pyle's in 1955)
        session_governors = collections.defaultdict(set)
        for slug, name in con.execute(
            "SELECT COALESCE(session_named, session_slug), governor FROM governor_messages WHERE governor IS NOT NULL"
            " UNION SELECT session_slug, name FROM officials WHERE body = 'State' AND office = 'Governor'"
        ):
            if g := (_clean_holder(name).split() or [""])[-1]:
                session_governors[slug].add(g)
        session_years = {s: y for s, y in con.execute("SELECT slug, year FROM sessions")}

        def reprinted(r: dict, sur: str) -> bool:
            govs = session_governors.get(r["session_slug"])
            if not govs or r["year"] != session_years.get(r["session_slug"], r["year"]):
                return False
            return not any(difflib.SequenceMatcher(None, _glyphs(sur), _glyphs(g)).ratio() >= 0.8 for g in govs)

        for r in sigs:
            sur = (_clean_holder(r["name"]).split() or [""])[-1]
            if sur and reprinted(r, sur):
                continue
            # a proclamation "I, John C. Phillips, Governor of the State of Arizona" is the governor in office (1930)
            if sur and (len(sessions_of[sur]) >= 2 or sur in named or r["proclaims"]):
                ev.append(
                    {
                        "year": r["year"],
                        "slug": r["session_slug"],
                        "name": r["name"],
                        "source": "signature",
                        "note": None,
                        "pages": json.loads(r["pages"] or "[]"),
                        "order": -1,
                    }
                )
    if not any(lo <= e["year"] <= hi for e in ev):
        return {
            "result": None,
            "coverage": {},
            "caveats": [caveat("not_found", f"No holder of {canon} is read."), caveat("parser_recall", OFFICEHOLDER_GAPS)],
        }
    # one person, whatever the OCR made of the name: the surname read loosely ("LWVAN MECHAM", "FIFESYMINGTON").
    # Clustered over the whole record, then cut to the years asked: who was seen first must not depend on the range
    # (asked from 1955, Pyle and McFarland both looked new that year and Pyle's signatures split McFarland's term)
    clusters: list[dict] = []
    given = _given_names(con)

    def other_person(first: str | None, firsts: set[str]) -> bool:
        """A given name that is no reading of any the cluster holds: "nick" beside "kristin" (Myers and Mayes, both on
        the Corporation Commission), "jim" beside "marcia" (Weeks). Only names read as given names elsewhere count, so a
        misread ("lwvan") never splits a person; a short form with another first letter is the same person."""
        return bool(first and firsts) and all(
            first[0] != f[0]  # pyright: ignore[reportOptionalSubscript]
            and frozenset((first, f)) not in _SHORT_FORMS
            and difflib.SequenceMatcher(None, first, f).ratio() < 0.6  # pyright: ignore[reportCallIssue, reportArgumentType]
            for f in firsts
        )

    # a first word the lists print the same way in two years or more is a given name too ("nick", "kristin", "verne":
    # in no legislator's name three times)
    years_of: dict[str, set[int]] = {}
    for e in ev:
        if len(words := _clean_holder(e["name"]).split()) > 1 and len(words[0]) >= 4:
            years_of.setdefault(words[0], set()).add(e["year"])
    for e in sorted(ev, key=lambda e: (e["year"], e["order"])):
        key = _clean_holder(e["name"])
        key = HOLDER_ALIASES.get(key, key)
        sur = key.split()[-1] if key else ""
        w0 = key.split()[0] if len(key.split()) > 1 else ""
        first = w0 if (len(w0) >= 3 and w0 in given) or len(years_of.get(w0, ())) >= 2 else None
        joined = key.replace(" ", "")
        whole = re.sub(r"[^a-z]", "", fold(e["name"]))  # "JOIN KY LL", "JEFF. FLAICE": the whole name read loosely
        c = next(
            (
                c
                for c in clusters
                if c["sur"]
                and sur
                and not other_person(first, c["firsts"])
                and (
                    difflib.SequenceMatcher(None, _glyphs(sur), _glyphs(c["sur"])).ratio() >= 0.8
                    or joined.endswith(c["sur"])
                    or c["joined"].endswith(sur)
                    or difflib.SequenceMatcher(None, whole, c["whole"]).ratio() >= 0.8
                )
            ),
            None,
        )
        if c is None:
            c = {"sur": sur, "joined": joined, "whole": whole, "names": collections.Counter(), "first": e["year"]}
            c["firsts"] = set()
            clusters.append(c)
        if first:
            c["firsts"].add(first)
        c["names"][e["name"]] += 3 if e["source"].startswith("governor's message") else 1
        e["cluster"] = c
    before = [e for e in ev if e["year"] < lo]  # who held it just before the years asked
    before_last = max(before, key=lambda e: (e["year"], e["order"]))["cluster"] if before else None
    ev = [e for e in ev if lo <= e["year"] <= hi]

    def junk(n: str) -> int:
        """Words that are no part of a name: before the surname, a word read as no one's given name elsewhere in the
        index ("ASS", "AE", "LOM", "TT"; an initial is fine), and a run-together word ("FIFESYMINGTON")."""
        words = fold(n).split()
        stray = sum(1 for w in n.split()[:-1] if re.fullmatch(r"[A-Za-z]", w))  # "I JONKYL": a letter with no period
        return sum(1 for w in words[:-1] if len(w) > 1 and w not in given) + sum(1 for w in words if len(w) > 12) + stray

    for c in clusters:
        # the cleanest reading, then the most often read: "ADRIAN FONTES" over "ASS AE ARTIAN FONTES"
        c["display"] = min(c["names"], key=lambda n, c=c: (junk(n) + (len(n.split()) < 2), -c["names"][n], -len(n)))
        if (alias := HOLDER_ALIASES.get(_clean_holder(c["display"]))) is not None:  # the name the alias leads to
            c["display"] = next((n for n in c["names"] if _clean_holder(n) == alias), c["display"])
    holders = []
    if canon in SINGLE_OFFICES:
        convened = {slug: c or "" for slug, c in con.execute("SELECT slug, convened FROM sessions")}
        by_year = collections.defaultdict(list)
        for e in ev:
            by_year[e["year"]].append(e)
        for year, es in sorted(by_year.items()):
            # within a year the lists printed for each session lead or lag a change (1991: the regular session's
            # list names Symington, the later special session's Mofford): hold the order of first appearance
            es.sort(key=lambda e: (convened.get(e["slug"]) or "9999", e["slug"], e["order"]))
            # the holder of the year before goes first: an outgoing governor's proclamations are printed in the next
            # session's volume (Campbell's in 1923, Pyle's in 1955), after the successor took office
            last = holders[-1]["_c"] if holders else before_last
            seen = []
            for e in sorted(es, key=lambda e: (e["cluster"] is not last, e["cluster"]["first"], e["order"])):
                if e["cluster"] not in seen:
                    seen.append(e["cluster"])
            for c in seen:
                if holders and holders[-1]["_c"] is c:
                    h = holders[-1]
                else:
                    h = {"_c": c, "name": c["display"], "first_year": year, "last_year": year, "sessions": [], "evidence": []}
                    holders.append(h)
                h["last_year"] = max(h["last_year"], year)
                for e in es:
                    if e["cluster"] is c:
                        if e["slug"] not in h["sessions"]:
                            h["sessions"].append(e["slug"])
                        h["evidence"].append({k: e[k] for k in ("slug", "source", "note", "pages")})
        for i, h in enumerate(holders):
            first = [x for x in h["evidence"] if x["slug"] == h["sessions"][0]]
            # no other governor that session but the one before (the 1950 volume, printed in 1951, lists Pyle beside
            # Garvey's messages)
            alone = all(o is h or (i > 0 and o is holders[i - 1]) for o in holders if h["sessions"][0] in o["sessions"])
            # a list or a signature in a volume that also covers the next year dates nothing; a message does
            only_lists = all(x["source"] in ("officials list", "signature") and not x["note"] for x in first)
            if (
                canon == "Governor"
                and only_lists
                and alone
                and h["last_year"] > h["first_year"]
                and not term_start(h["first_year"])
                and term_start(h["first_year"] + 1)
            ):
                h["first_year"] += 1  # a list printed just before the term began already names the new governor
                h["dating"] = "listed in a volume printed after the term began"
            seen_before = i > 0 and holders[i - 1]["last_year"] >= h["first_year"] - 1  # no gap in the record between them
            if canon in FIXED_TERM and seen_before and not term_start(h["first_year"]):
                h["partial_term"] = {
                    "inferred": True,
                    "start": f"took office mid-term: first seen in {h['first_year']}, not a year a term began",
                    "evidence_sessions": h["sessions"][:2],
                }
                prev = holders[i - 1]  # and the one before left early
                p = prev.setdefault("partial_term", {"inferred": True, "evidence_sessions": prev["sessions"][-2:]})
                p.setdefault("end", f"left office mid-term: succeeded by {h['name']} (first seen {h['first_year']})")
        governors = get_officeholders(con, "Governor")["result"]["holders"] if canon in FIXED_TERM - {"Governor"} else []
        for h in holders:
            if canon not in FIXED_TERM:
                break
            for g in governors:  # Arizona has no lieutenant governor: the Secretary of State succeeds mid-term
                if (
                    difflib.SequenceMatcher(
                        None, _clean_holder(g["name"]).split()[-1], _clean_holder(h["name"]).split()[-1]
                    ).ratio()
                    >= 0.8
                    and h["last_year"] - 1 <= g["first_year"] <= h["last_year"] + 1
                    and g.get("partial_term", {}).get("start")
                ):
                    p = h.setdefault("partial_term", {"inferred": True, "evidence_sessions": h["sessions"][-2:]})
                    # no year: the governor is first seen in the next list or message, which may be a year after the day
                    # (Bolin, October 1977, first seen 1978; Hull, September 1997, first seen 1998)
                    p["end"] = "left office mid-term: became governor"
            left = next(
                (x for x in h["evidence"] if x["source"] == "officials list" and x["note"] and _LEFT_EARLY.search(x["note"])),
                None,
            )
            if left:  # the list's own note: "resigned 10/77", "impeached 4/4", "Confirmed as U.S. Secretary ..."
                p = h.setdefault("partial_term", {"inferred": True, "evidence_sessions": [left["slug"]]})
                p["end"] = f"left office mid-term: {left['note']}"
                if left["slug"] not in p["evidence_sessions"]:
                    p["evidence_sessions"].append(left["slug"])
        for h in holders:
            if "partial_term" in h:
                h["partial_term"]["reason"] = "; ".join(
                    filter(None, [h["partial_term"].get("start"), h["partial_term"].get("end")])
                )
    else:
        for c in clusters:
            es = [e for e in ev if e["cluster"] is c]
            if not es:  # a person the clustering knows from outside the window asked for: no holder in it
                continue
            holders.append(
                {
                    "_c": c,
                    "name": c["display"],
                    "first_year": min(e["year"] for e in es),
                    "last_year": max(e["year"] for e in es),
                    "sessions": sorted({e["slug"] for e in es}),
                    "evidence": [{k: e[k] for k in ("slug", "source", "role", "note", "pages") if k in e} for e in es],
                }
            )
            if canon in OFFICE_TITLES:  # each title held and its years: {"Chairman": [2023, 2024], "Commissioner": [...]}
                roles: dict[str, list[int]] = {}
                for e in sorted(es, key=lambda e: e["year"]):
                    yrs = roles.setdefault(e["role"], [])
                    if e["year"] not in yrs:
                        yrs.append(e["year"])
                holders[-1]["roles"] = roles
        holders.sort(key=lambda h: (h["first_year"], h["name"]))
        _congress_partials(canon, holders, ev)
    winners = _general_winners(con, canon)
    for h in holders:
        left = (
            next((x for x in h["evidence"] if x["note"] and _LEFT_EARLY.search(x["note"])), None)
            if canon not in FIXED_TERM
            else None
        )
        if left:  # any office: a note that the holder left ("resigned", "died", "appointed to ...")
            p = h.setdefault("partial_term", {"inferred": True, "evidence_sessions": [left["slug"]]})
            p.setdefault("end", f"left office mid-term: {left['note']}")
            p["reason"] = "; ".join(filter(None, [p.get("start"), p.get("end")]))
        h["variants"] = sorted(n for n in h.pop("_c")["names"] if n != h["name"])
        _official_persons(con, [h])  # the legislator they were, where the name fits one (Jane Dee Hull)
        h["name"] = display_name(h["name"])  # "SIDNEY P. OSBORN" as Sidney P. Osborn; the printed forms are in variants
        _canvass_spelling(h, winners)
        h["evidence_count"] = len(h["evidence"])
        if len(h["evidence"]) > 4:  # the first and last two: the record's edges; `sessions` lists them all
            h["evidence"] = h["evidence"][:2] + h["evidence"][-2:]
        for x in h["evidence"]:
            x["citations"] = _page_citations(con, x["slug"], x["pages"])
    caveats = [
        caveat("ocr_text", "Names are as read by OCR and grouped on the surname; check a spelling against the page."),
        caveat("parser_recall", OFFICEHOLDER_GAPS),
    ]
    if canon == "Governor":
        caveats.append(
            caveat(
                "effective_uncertain",
                "Years are the sessions a holder is seen in, not dates of office; a "
                "partial term is inferred from the year a governor is first seen.",
            )
        )
    # the last year any source of the office's record reaches: a holder seen then is last seen there, not out of office
    ends = []
    for table in ("officials", *(("governor_messages", "governor_signatures") if canon == "Governor" else ())):
        try:
            ends.append(con.execute(f"SELECT MAX(year) FROM {table}").fetchone()[0])
        except sqlite3.OperationalError as e:
            _schema_gap(e)
    record_end = max((y for y in ends if y is not None), default=None)
    coverage: dict = {"officeholder_gaps": OFFICEHOLDER_GAPS}
    if record_end is not None:
        coverage["record_ends"] = record_end
        current = [h["name"] for h in holders if h["last_year"] == record_end]
        if current and (year_to is None or int(year_to) > record_end):
            caveats.append(
                caveat(
                    "snapshot_gap",
                    f"The record ends with {record_end} (the last year its sources reach): a term shown ending in {record_end} "
                    f"({', '.join(current)}) is where the record stops, which may not be where the term ends.",
                )
            )
    return {"result": {"office": canon, "holders": holders}, "coverage": coverage, "caveats": caveats}


def _vetoes_known_otherwise(con, year_or_slug, bill, have: set) -> list[dict]:
    """Caveats for vetoes the index knows with no veto row: an act the Legislature passed over the veto (the volume
    prints the act, not the letter: 1976 HB2356), and a journal's vote to override a veto whose letter is not held
    (1949 HB71)."""
    y = str(year_or_slug)
    where, params = ("year = ?", [int(y)]) if y.isdigit() else ("session_slug = ?", [y])
    if bill:
        where += " AND bill = ?"
        params.append(_bill_param(bill))  # pyright: ignore[reportArgumentType]
    out = []
    try:
        acts = con.execute(
            f"SELECT year, session_slug, chapter, bill, vetoed_date, overridden_date FROM acts WHERE {where}"
            " AND over_veto = 1 AND bill IS NOT NULL ORDER BY year, CAST(chapter AS INTEGER)",
            params,
        ).fetchall()
        votes = con.execute(
            f"SELECT year, measure, chamber, outcome, yes, no FROM floor_votes WHERE {where.replace('bill', 'measure')}"
            " AND (lower(motion) LIKE '%overrid%' OR lower(motion) LIKE '%notwithstanding%veto%') ORDER BY date, id",
            params,
        ).fetchall()
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return []
    over = [a for a in acts if a[3] not in have]
    if over:
        said = "; ".join(
            f"Laws {a[0]}, ch. {a[2]} ({a[3]})"
            + (f", vetoed {_long_day(a[4])}" if a[4] else "")
            + (f", passed over the veto {_long_day(a[5])}" if a[5] else "")
            for a in over[:8]
        )
        out.append(caveat("parser_recall", "Passed over the governor's veto, so the volume prints the act and no veto "
                          f"letter: {said}{'; ...' if len(over) > 8 else ''}.", overridden=[a[3] for a in over]))  # fmt: skip
    done = {a[3] for a in acts}
    tried: dict[str, list] = {}
    for yr, m, ch, outcome, yes, no in votes:
        if m not in have and m not in done:
            tried.setdefault(f"{yr} {m}", []).append(
                f"{'House' if ch == 'house' else 'Senate'} {outcome}"
                + (f" {yes}-{no}" if yes is not None and no is not None else f", {yes} yes" if yes is not None else "")
            )
    if tried:
        said = "; ".join(f"{k} ({', '.join(v)})" for k, v in list(tried.items())[:8])
        out.append(caveat("parser_recall", f"The journals record votes to override a governor's veto of {said}"
                          f"{'; ...' if len(tried) > 8 else ''}, whose veto letter is not held: the measure was vetoed, "
                          "and is law only if both chambers passed it over the veto.", override_votes=list(tried)))  # fmt: skip
    return out


def _vetoes_in_bill_files_only(con, year_or_slug, bill, have: set) -> list[dict]:
    """A caveat naming the measures the Legislature's own bill file marks vetoed where no veto letter or journal row is
    held (1980's, mostly): they are vetoes get_vetoes does not list."""
    y = str(year_or_slug)
    where, params = (["year = ?"], [int(y)]) if y.isdigit() else (["session_slug = ?"], [y])
    try:
        found = [
            b
            for (b,) in con.execute(
                "SELECT bill FROM bill_files WHERE outcome = 'vetoed' AND " + where[0] + " ORDER BY bill", params
            )
        ]
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return []
    want = _bill_param(bill) if bill else None
    held = {(h or "").replace(" ", "") for h in have}
    only = [b for b in found if b.replace(" ", "") not in held and (not want or b.replace(" ", "") == want.replace(" ", ""))]
    if not only:
        return []
    return [
        caveat(
            "parser_recall",
            f"{', '.join(only)}: the Legislature's bill file records a veto, but no veto letter or journal entry for it "
            "is held, so it is not among these vetoes. The measure's bill file gives what it records.",
            bills=only,
        )
    ]


def get_vetoes(
    con: sqlite3.Connection,
    year_or_slug,
    bill: str | None = None,
    include_text: bool | None = None,
    max_chars: int = DEFAULT_MAX_CHARS,
    include_summaries: bool = True,
    counts_only: bool = False,
) -> dict:
    """The governor's vetoes in a year or session: one row per bill a veto letter names, with the letter's date
    (`date` as printed, "April 25 2000"; `day` the same as 2000-04-25, null where none is read) and whether it vetoes items of an appropriation, and the vetoed bills printed in full (to 1971). The letter's text
    comes with one `bill` unless `include_text=False` ("what did the veto letter say" is one call).
    ``include_summaries=False`` leaves out the staff summaries; ``counts_only`` gives the totals and a count by month
    without the rows."""
    if include_text is None:
        include_text = bool(bill)
    if counts_only:
        include_text, include_summaries = False, False
    rows = _vetoes_of(con, year_or_slug, bill)
    filed = _vetoes_in_bill_files_only(con, year_or_slug, bill, {r["bill"] for r in rows})
    filed += _vetoes_known_otherwise(con, year_or_slug, bill, {r["bill"] for r in rows})
    if not rows:
        return {
            "result": None,
            "coverage": {},
            "caveats": [
                caveat("not_found", _no_veto_sentence(con, year_or_slug, bill)),
                *filed,
            ],
        }
    for r in rows:
        r["day"] = _veto_day(r["date"])  # the letter's date as printed stays in `date`
        r["pages"] = json.loads(r["pages"] or "[]")
        r["line_item"] = bool(r["line_item"])
        r["citations"] = _page_citations(con, r["session_slug"], r["pages"])
        if not include_summaries:
            continue
        try:  # each chamber's staff summary of the vetoed bill (Summary of Legislation): staff's words
            r["summaries"] = _rows(
                con,
                "SELECT chamber, title, text, page, source_url FROM veto_summaries"
                " WHERE session_slug = ? AND bill = ? ORDER BY chamber",
                (r["session_slug"], r["bill"]),
            )
        except sqlite3.OperationalError as e:  # an index built before the table
            _schema_gap(e)
            r["summaries"] = []
    if include_text:
        y = str(year_or_slug)
        where: list[str]
        params: list
        where, params = (["year = ?"], [int(y)]) if y.isdigit() else (["session_slug = ?"], [y])
        if bill:
            where.append("bill = ?")
            params.append(_bill_param(bill))
        texts = [
            unz(b[0])
            for b in con.execute(
                "SELECT body_z FROM vetoes WHERE body_z IS NOT NULL AND " + " AND ".join(where) + " ORDER BY id", params
            ).fetchall()
        ]
        for r, t in zip([r for r in rows if r["kind"] == "letter"], texts):
            r["text"] = t[:max_chars]
    posted = any(p.startswith("https://") for r in rows for p in r["pages"])
    caveats = [
        caveat(
            "ocr_text",
            (
                "Letters are OCR of the scanned letters azleg.gov posts (the Session Laws volume is not "
                "printed yet); a letter's bill is the one its file is named for"
                if posted
                else "Letters are OCR of the printed Session Laws; a bill number is as read"
            )
            + ". A vetoed bill is law only if the legislature passed it over the veto; the volumes print such "
            "acts with a chapter.",
        )
    ]
    if journal := sorted(r["bill"] for r in rows if r["kind"] == "journal"):
        caveats.append(
            caveat(
                "journal_only",
                f"{', '.join(journal)}: the veto rests on the journal's history of bills alone; the volume prints no "
                "letter that names it.",
            )
        )
    if undated := sorted({r["bill"] for r in rows if r["kind"] == "letter" and r["bill"] and not r["date"]}):
        caveats.append(
            caveat(
                "ocr_text",
                f"{', '.join(undated)}: the letter's date is not read (its subject says why: a letterhead that prints "
                '"DATE" where its date would be, or none read); the day is left out, not taken from the letter\'s text.',
            )
        )
    unnamed = sum(r["unnamed"] or 0 for r in rows)
    if unnamed:
        caveats.append(
            caveat(
                "parser_recall",
                f"{unnamed} vetoed bill(s) are covered by a letter without being named "
                '("along with the twelve other FY2024 budget bills"): the volume does not print their numbers.',
            )
        )
    caveats += filed
    bills = sorted({r["bill"] for r in rows if r["bill"]})
    if counts_only:
        by_month: dict[str, int] = {}
        for r in rows:
            m = _veto_month(r["date"])
            by_month[m] = by_month.get(m, 0) + 1
        return {
            "result": {
                "vetoes_count": len(rows),
                "line_item_count": sum(r["line_item"] for r in rows),
                "by_month": dict(sorted(by_month.items())),
                "bills": bills,
                "bills_named": len(bills),
                "bills_unnamed": unnamed,
                "bills_total": len(bills) + unnamed,
            },
            "coverage": {"filtered": {"counts_only": True}},
            "caveats": caveats,
        }
    return {
        "result": {
            "vetoes": rows,
            "bills": bills,
            "bills_named": len(bills),
            "bills_unnamed": unnamed,
            "bills_total": len(bills) + unnamed,
        },
        "coverage": {} if include_summaries else {"filtered": {"summaries": "left out"}},
        "caveats": caveats,
    }


_MONTHS = {m: i for i, m in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}  # fmt: skip


def _veto_month(date: str | None) -> str:
    """A letter's printed date ("April 3 2023", "May 19, 2023") as its year and month ("2023-04"); "date not read"
    where none was read."""
    m = re.match(r"\s*([A-Za-z]{3})[A-Za-z]*\.?\s+\d{1,2},?\s+(\d{4})", date or "")
    if not m or m.group(1).lower() not in _MONTHS:
        return "date not read"
    return f"{m.group(2)}-{_MONTHS[m.group(1).lower()]:02d}"


# a measure's kind from its own words where Council's memo does not list it (a volume's printing of an election the
# memo numbers otherwise: 1980's special election)
_KIND_WORDS = [
    (re.compile(r"(?i)\binitiative measure\b"), "initiative"),
    (re.compile(r"(?i)\breferendum (?:ordered|referred) by petition\b"), "referendum, referred by petition"),
    (re.compile(r"(?i)\breferendum (?:ordered|referred) by the legislature\b"), "referendum, referred by the Legislature"),
    (re.compile(r"(?i)\bcommission on salaries\b"), "salary commission recommendation"),
    (re.compile(r"(?i)\b(?:concurrent resolution proposing an amendment to the constitution|amending arizona constitution|"
                r"proposing an amendment to the constitution)"), "constitutional amendment, referred by the Legislature"),
]  # fmt: skip


def _kind_from_words(text: str | None) -> str | None:
    return next((k for pat, k in _KIND_WORDS if pat.search(text or "")), None)


# a description the OCR read from the canvass's furniture, not the measure's words: two county names of its column
# heading, "Compiled and Issued by the Arizona Secretary of State", "Winner", a "WHEREAS" of its preamble, the salary
# commission's "(In compliance with Ariz. Const. art. 5 § 13)"
_COUNTIES = (
    r"\b(?:Apache|Cochise|Coconino|Gila|Graham|Greenlee|La\s*Paz|Maricopa|Mohave|Navajo|Pima|Pinal|Santa\s+Cruz"
    r"|Yavapai|Yuma)\b"
)
_TITLE_FILLER = frozenset(
    "the and for of to by in on a an or with from that this its their relating providing act measure proposed amending"
    " state arizona".split()
)


def _title_words(text: str | None) -> frozenset:
    """The words of four letters or more in a title or ballot description, less the filler of acts' titles."""
    return frozenset(w for w in re.findall(r"[a-z]{4,}", (text or "").lower()) if w not in _TITLE_FILLER)


def _measure_by_title(con: sqlite3.Connection, unnumbered: dict, slug: str, description: str | None):
    """A measure the volume prints without its number (the 1973 volume's "MEASURE-2" for 1972's Proposition 200): the
    one of the volume's unnumbered measures whose title holds every word of the ballot description (three at least).
    Of several, the one that changes a section, not its proclamation quoting the title (MEASURE-1); None when that
    does not settle it."""
    words = _title_words(description)
    if len(words) < 3:
        return None
    hits = [a for a, title in unnumbered.get(slug, []) if words <= title]
    if len(hits) > 1:
        hits = [
            a
            for a in hits
            if con.execute("SELECT 1 FROM act_sections WHERE act_id = ? AND action != 'mention' LIMIT 1", (a["id"],)).fetchone()
        ]
    return hits[0] if len(hits) == 1 else None


def _texts_by_title(con: sqlite3.Connection, rows: list[dict], as_printed: dict, unnumbered: dict) -> dict:
    """The unnumbered measure's text for each measure (by ``id`` of its row) its volume prints with no PROP-N act,
    found by title (``_measure_by_title``); an act two measures would take is neither's."""
    found = {
        id(r): a
        for r in rows
        if (r["session_slug"], f"PROP-{r['number']}") not in as_printed
        and (a := _measure_by_title(con, unnumbered, r["session_slug"], r["description"])) is not None
    }
    claims = collections.Counter(a["id"] for a in found.values())
    return {k: a for k, a in found.items() if claims[a["id"]] == 1}


_UNREAD_DESCRIPTION = re.compile(
    rf"{_COUNTIES}.*{_COUNTIES}|\bWHEREAS\b|\bComp\w*\s+and\s+Issued\s+by\b|\bWinner\b|^\W*\(In\s+compliance\s+with\b",
    re.I | re.S,
)


def get_ballot_measures(
    con: sqlite3.Connection,
    year_or_slug=None,
    number: int | None = None,
    include_pamphlet: bool = False,
    max_chars: int = 2000,
) -> dict:
    """Ballot measures and their statewide votes as the Session Laws print the election results: by the session
    (or year) whose volume prints them, by measure number, or both. A contest both Council's memo and a volume
    print is one row (the memo's), with the volume's printing and its votes in `also_printed`. `kind` is the memo's
    section (constitutional amendment, initiative or referendum, and who put it on the ballot; for a measure not yet
    canvassed, the ballot's own wording). A measure of an election not yet canvassed has the yes and no counted so
    far, `status` "unofficial" with `as_of`, and `passed` null. A measure numbered but kept off the ballot has no
    votes and `not_on_ballot`, the reason its source prints ("Ruled off ballot"). `voter_protected` says
    whether Proposition 105 (1998) protects it (an initiative or referendum the voters approved from 1998 on; null
    where its kind or result is unknown), and `voter_protected_sections` how many sections Council's list gives it."""
    where, params = [], []
    y = str(year_or_slug) if year_or_slug is not None else None
    if y is not None:
        if y.isdigit():  # the volume's year or the election's: "Prop 207 in 2020" is printed in 2021's volume
            where.append("(year = ? OR election LIKE ?)")
            params += [int(y), f"{int(y)}%"]
        else:
            where.append("session_slug = ?")
            params.append(y)
    if number is not None:
        where.append("number = ?")
        params.append(int(number))
    # a year given is the election's first ("Prop 207 in 2020"), then the volume's
    first = " (election LIKE ?) DESC," if y is not None and y.isdigit() else ""
    cols = {r[1] for r in con.execute("PRAGMA table_info(ballot_measures)")}
    rows = _rows(
        con,
        "SELECT session_slug, year, number, election, yes, no, passed, description, pages"
        + (", votes_source" if "votes_source" in cols else "")
        + (", subject" if "subject" in cols else "")
        + (", id, same_as" if "same_as" in cols else "")
        + (", kind" if "kind" in cols else "")
        + (", kind_source AS _kind_source" if "kind_source" in cols else "")
        + (", not_on_ballot" if "not_on_ballot" in cols else "")
        + " FROM ballot_measures"
        + (" WHERE " + " AND ".join(where) if where else "")
        + f" ORDER BY{first} year, number LIMIT 2000",  # every measure held (528 in 2026-12) before the reprints fold
        params + ([f"{int(y)}%"] if first and y is not None else []),
    )
    if not rows:
        hint = (
            " A volume prints the election before its session (2021's volume holds the 2020 general election), and"
            " results are held back to the 1914 election."
            if y is None or y.isdigit()
            else ""
        )
        return {
            "result": None,
            "coverage": {},
            "caveats": [
                caveat("not_found", "No ballot measure results match." + hint),
                caveat("parser_recall", MEASURES_VOTED_ONLY),
            ],
        }
    # a contest printed twice (Council's memo and a volume's page): one row, the volume's printing beside it
    misread_reprints = 0
    if "same_as" in cols:
        again: dict[int, list[dict]] = {}
        for r in rows:
            if r["same_as"] is not None:
                again.setdefault(r["same_as"], []).append(r)
        kept = {r["id"] for r in rows if r["same_as"] is None}
        for target, dups in again.items():
            if target not in kept:  # the memo's row is outside this query: fetch it in the volume rows' place
                memo = _rows(
                    con,
                    "SELECT session_slug, year, number, election, yes, no, passed, description, pages, votes_source,"
                    " subject, id, same_as"
                    + (", kind" if "kind" in cols else "")
                    + (", kind_source AS _kind_source" if "kind_source" in cols else "")
                    + " FROM ballot_measures WHERE id = ?",
                    (target,),
                )
                if memo:
                    memo[0]["_by_reprint"] = True  # found by the volume that reprinted it, not by its own year
                    rows.insert(rows.index(dups[0]), memo[0])
                    kept.add(target)
        # every printing of a kept contest, whether or not the filter matched it (a query for 1976 lists the 1978
        # special session's reprint of the 1976 general as a query for 1978 does)
        printings: dict[int, list[dict]] = {}
        if kept:
            marks = ",".join("?" * len(kept))
            for d in _rows(
                con,
                f"SELECT session_slug, year, number, yes, no, pages, same_as FROM ballot_measures WHERE same_as IN ({marks})"
                " ORDER BY id",
                tuple(sorted(kept)),
            ):
                printings.setdefault(d["same_as"], []).append(d)
        for r in rows:
            # a number asked for that only a misread printing has (the governor's proclamation's "800" for 1980's
            # Proposition 300): the answer is the contest's, and says so
            if (
                number is not None
                and r["number"] != int(number)
                and any(d["number"] == int(number) for d in printings.get(r["id"], []))
            ):
                r["note"] = (
                    f'No Proposition {int(number)} was on the ballot: the page\'s "{int(number)}" is a misreading of'
                    f" Proposition {r['number']} (the same yes and no votes), and this is Proposition {r['number']}."
                )
            if r["id"] in printings:
                r["also_printed"] = []
                for d in printings[r["id"]]:
                    printed = {"session_slug": d["session_slug"], "year": d["year"], "yes": d["yes"], "no": d["no"],
                               "pages": json.loads(d["pages"] or "[]")}  # fmt: skip
                    if d["number"] != r["number"]:
                        printed["number"] = d["number"]  # the number as misread
                        printed.setdefault("misread", []).append("number")
                    # a figure the volume's page reads otherwise than Council's memo is the OCR's slip (1978's Prop
                    # 300: 868,229 no for the memo's 368,229): left out, the memo's given
                    off = [k for k in ("yes", "no") if d[k] is not None and r[k] is not None and d[k] != r[k]]
                    for k in off:
                        printed[k] = None
                    if off:
                        printed["misread"] = printed.get("misread", []) + off
                        misread_reprints += 1
                    r["also_printed"].append(printed)
        rows = [r for r in rows if r["same_as"] is None]
        for r in rows:
            del r["id"], r["same_as"]
    # the measures' acts fetched once (a lookup per row scanned the acts table for each: 12 s for all 410)
    as_printed: dict[tuple, sqlite3.Row] = {}
    for a in con.execute("SELECT * FROM acts WHERE kind = 'measure' ORDER BY id"):
        as_printed.setdefault((a["session_slug"], a["chapter"]), a)
    unnumbered: dict[str, list[tuple]] = {}  # the volume's measures printed without their number ("MEASURE-2")
    for a in as_printed.values():
        if str(a["chapter"]).startswith("MEASURE-"):
            unnumbered.setdefault(a["session_slug"], []).append((a, _title_words(a["title_text"])))
    # by volume year, number and election kind (1950's Prop 102 at the general and at the special); a link naming no
    # election answers for either
    referred: dict[tuple, sqlite3.Row] = {}
    try:
        for a in con.execute("SELECT * FROM acts WHERE measure_year IS NOT NULL ORDER BY id"):
            sp = a["measure_special"] if "measure_special" in a.keys() else None
            for k in (bool(sp),) if sp is not None else (False, True):
                referred.setdefault((a["measure_year"], a["measure_number"], k), a)
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        pass
    # the sections Council's Proposition 105 list protects, by the measure that enacted them (election year, number)
    protected: dict[tuple, int] = {}
    try:
        for e, prop, n in con.execute("SELECT SUBSTR(election, 1, 4), prop, COUNT(*) FROM voter_protected GROUP BY 1, 2"):
            if str(prop).isdigit():
                protected[(str(e), int(prop))] = n
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        pass
    # (volume, number) that two elections of the volume share, each with its own row
    elections_of: dict[tuple, set] = {}
    unfolded = " WHERE same_as IS NULL" if "same_as" in cols else ""
    for slug_, num_, el_ in con.execute("SELECT session_slug, number, election FROM ballot_measures" + unfolded):
        e = str(el_ or "")
        if e[:4].isdigit():
            elections_of.setdefault((slug_, num_), set()).add((e[:4], "Special" in e))
    shared = {k for k, v in elections_of.items() if len(v) > 1}
    stamps: dict[str, str] = {}  # when each unofficial count was current, as its candidates' rows say
    try:
        stamps = dict(con.execute("SELECT election, MAX(as_of) FROM election_results WHERE status = 'unofficial' GROUP BY 1"))
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        pass
    by_title = _texts_by_title(con, rows, as_printed, unnumbered)
    for r in rows:
        if "not_on_ballot" in r and r["not_on_ballot"] is None:
            del r["not_on_ballot"]  # put to the voters: the key only where a measure was not
        if y is not None and y.isdigit():
            r["matched_on"] = "volume year" if r["year"] == int(y) or r.get("_by_reprint") else "election year"
        r.pop("_by_reprint", None)
        ey = str(r["election"] or "")[:4]
        counting = (r.get("votes_source") or "").startswith("unofficial results")
        if counting:  # the Secretary of State's count before the canvass (azlex_tools.elections.unofficial_results)
            r["status"] = "unofficial"
            m = re.search(r"as of (\d{4}-\d\d-\d\d) (\d\d:\d\d) MST", r["votes_source"])
            r["as_of"] = stamps.get(r["election"]) or (f"{m[1]}T{m[2]}:00-07:00" if m else None)
            if "matched_on" in r:
                r["matched_on"] = "election year"
        if "kind" in r:
            stored = r.pop("_kind_source", None)  # an index that records where each kind was read
            r["kind_source"] = (stored or ("ballot wording" if counting else "council memo")) if r["kind"] else None
            if not r["kind"] and (k := _kind_from_words(r.get("description"))):
                r["kind"], r["kind_source"] = k, "description"
            # Proposition 105 (1998): a measure the voters approve by initiative or referendum from the 1998 general on
            # can be amended only by three-fourths of each house, and only to further its purpose
            r["voter_protected"] = (
                None if not ey.isdigit() or r["passed"] is None or not r["kind"]
                else bool(r["passed"]) and int(ey) >= 1998 and (r["kind"] == "initiative" or r["kind"].startswith("referendum"))
            )  # fmt: skip
        if (ey, r["number"]) in protected:
            r["voter_protected_sections"] = protected[(ey, r["number"])]
            r["voter_protected"] = True  # Council's list names sections it protects
        act = as_printed.get((r["session_slug"], f"PROP-{r['number']}")) or by_title.get(id(r))
        by = referred.get((r["year"], r["number"], "Special" in str(r["election"] or "")))
        if (r["session_slug"], r["number"]) in shared:
            # a number two of the volume's elections used (1980's general and special): the volume's PROP-N and the
            # resolution linked by year and number are the measure the volume printed, not the memo's other one
            if not json.loads(r["pages"] or "[]"):
                act = by = None
        if act is not None:  # the measure's text as the volume prints it, and what it changes: get_act(chapter=PROP-N)
            r["act"] = {
                "id": act["id"],
                "chapter": act["chapter"],
                "label": _act_label(con, dict(act)),
                "changes": con.execute("SELECT COUNT(*) FROM act_sections WHERE act_id = ?", (act["id"],)).fetchone()[0],
            }
        if by is not None:
            r["referred_by"] = {"id": by["id"], "label": _act_label(con, dict(by))}
        subject = r.get("subject")
        if (r["description"] or "").lstrip().upper().startswith("WHEREAS"):
            # the canvass's preamble read in place of the description: the measure's own title, where it is read
            title = (act["title_text"] if act is not None else None) or (by["title_text"] if by is not None else None)
            r["description"], r["description_source"] = (
                (title, "act title") if title else (subject, "council memo") if subject else (None, "unread")
            )
        elif r["description"] and subject and r["description"].strip() == subject.strip():
            r["description_source"] = "council memo"
        elif r["description"] and counting:
            r["description_source"] = "ballot wording (Secretary of State's results site)"
        elif r["description"] and (r.get("votes_source") or "").startswith("Secretary of State canvass"):
            # the 2024 and 2026 generals: votes and wording both from the canvass file, no printed page
            r["description_source"] = "ballot wording (Secretary of State's canvass)"
        elif r["description"] and (r.get("votes_source") or "").startswith("the Secretary of State's publicity pamphlet"):
            r["description_source"] = "publicity pamphlet (OCR)"  # a measure the pamphlet says was not on the ballot
        elif r["description"] and _UNREAD_DESCRIPTION.search(r["description"]):
            # the canvass's county heading, its compiler's line or its preamble read in place of the description
            # (2022's Prop 310: "Rating to taxation barefiteg ... Yuma TOTAL ... Compiled and Issued by"): not shown
            r["description"], r["description_source"] = None, "unread"
        elif r["description"]:
            r["description_source"] = "printed results (OCR)"  # the volume's page: check it against the page
        if subject:
            r["subject_source"] = "Legislative Council's election results memo"
        r["pages"] = json.loads(r["pages"] or "[]")
        r["citations"] = _page_citations(con, r["session_slug"], r["pages"])
        r["passed"] = None if r["passed"] is None else bool(r["passed"])
    counting = [r for r in rows if r.get("status") == "unofficial"]
    caveats = (
        [_unofficial_caveat(len(counting), len(rows), "measures", {r["election"] for r in counting}, counting)]
        if counting
        else []
    )
    # what is true of the printed results, not of a count read from the results site, nor of figures taken from the
    # Secretary of State's canvass file or Legislative Council's memo (the 2024 and 2026 generals' rows)
    printed = [
        r for r in rows if r.get("status") != "unofficial"
        and not str(r.get("votes_source") or "").startswith(("Secretary of State canvass", "Legislative Council's"))
    ]  # fmt: skip
    if printed:
        caveats += [
            caveat(
                "ocr_text",
                f"Votes are read by OCR from the printed canvass for {len(printed)} of {len(rows)} measures (each "
                "row says where its votes come from); check a close result against the page. "
                "The volume of a session prints the election before it, so 2017's volume holds the 2016 general election.",
            ),
            caveat(
                "parser_recall",
                "Some printed table layouts (1976, 1981) give a measure without its votes. Candidate races are in "
                "get_election_results.",
            ),
        ]
    vlm_read = sorted(
        {
            f"{r['election'] or r['year']} Prop {r['number']}"
            for r in rows
            # a reader named (not Council's memo, the Secretary of State's canvass or an unofficial count)
            if re.search(r"\b(?:claude-[\w.]+|vision-model(?:-\d)?|glm-ocr|deepseek-ocr-2)\b", r.get("votes_source") or "")
        }
    )
    corrected = sorted(
        {f"{r['election'] or r['year']} Prop {r['number']}" for r in rows if "corrected" in (r.get("votes_source") or "")}
    )
    if vlm_read:
        caveats.append(
            caveat(
                "ocr_text",
                "The votes of " + ", ".join(vlm_read) + " were read from the page images by vision "
                "models, which the page OCR could not read: two independent readers gave the same figures "
                "(votes_source names them), but check them against the page before relying on them."
                + (
                    " For " + ", ".join(corrected) + " they corrected a figure the page OCR misread, and the "
                    "county figures they read add up to it."
                    if corrected
                    else ""
                ),
            )
        )
    caveats.append(caveat("parser_recall", MEASURES_VOTED_ONLY))
    if misread_reprints:
        caveats.append(
            caveat(
                "ocr_text",
                "A volume's reprint of a result that reads a figure otherwise than Legislative Council's election "
                "results memo leaves that figure out of the volume's printing and names it as misread: the memo's "
                "figure is the result.",
            )
        )
    if include_pamphlet:
        caveats += _attach_pamphlets(con, rows, max_chars)
    return {"result": {"measures": rows}, "coverage": {}, "caveats": caveats}


# --- the publicity pamphlets (azlex_tools.elections.pamphlets) ------------------------------------------------------

PAMPHLET_PARTS = (
    "official_title", "descriptive_title", "text", "analysis", "fiscal_impact", "council_arguments_for",
    "council_arguments_against", "arguments_for", "arguments_against", "ballot_format",
)  # fmt: skip
_PAMPHLET_HELD = (
    "The pamphlets' text is not given: the Arizona Memory Project labels their scans in copyright, so only the facts "
    "are passed on (the titles, the pages of each part, the number of arguments for and against, the sections a "
    "measure changes). Each pamphlet's link opens the scan, and the pages say where each part is."
)
_PAMPHLET_SPANISH = (
    " A Spanish pamphlet's measure text is the Secretary of State's translation, not the law: the English pamphlet "
    "gives the measure text."
)
# an English measure text the index read but could not verify as the measure's own (pamphlet_parts.released_as
# "held: ...", azlex_tools.elections.pamphlets.Measure.text_release)
_PAMPHLET_UNVERIFIED = (
    "The measure text is not given where the index could not verify that the text it read is the measure's own (its "
    "number printed over it, or the resolution or bill that referred it named in its title): such a text is held back "
    "like the commentary, which the Arizona Memory Project marks in copyright. The link opens the scan, and the pages "
    "say where the text is printed."
)
# a held part in words (the titles are given as facts, so never said held)
_PAMPHLET_PART_WORDS = {
    "text": "the measure text", "analysis": "Legislative Council's analysis",
    "fiscal_impact": "the fiscal impact statement", "council_arguments_for": "Council's arguments for",
    "council_arguments_against": "Council's arguments against", "arguments_for": "the arguments for",
    "arguments_against": "the arguments against", "ballot_format": "the ballot format",
}  # fmt: skip


def _pamphlet_held_words(held: set[str]) -> str:
    """The held parts in words, in the pamphlet's order, a side's arguments for and against said together."""
    words: list[str] = []
    for part in PAMPHLET_PARTS:
        if part not in held or part not in _PAMPHLET_PART_WORDS:
            continue
        if part.endswith("_against") and part[: -len("against")] + "for" in held:
            continue  # said with its arguments for
        if part.endswith("_for") and part[: -len("for")] + "against" in held:
            words.append(_PAMPHLET_PART_WORDS[part] + " and against")
            continue
        words.append(_PAMPHLET_PART_WORDS[part])
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def _pamphlet_held(
    held: set[str], text_given: bool, language: str = "en", many: bool = False, unverified: bool = False
) -> str | None:
    """The text_not_released caveat for the parts held back, or None where none is: the measure text is given (the
    law put to the voters, ADR 0004) and the commentary held back, or, where no measure text is given (a Spanish
    pamphlet's is a translation), the whole text; ``unverified``: an English measure text held back because it could
    not be verified as the measure's own."""
    held = held & set(_PAMPHLET_PART_WORDS)
    if language == "es" and not text_given:  # nothing of a Spanish scan's text is given, a part read or not
        return _PAMPHLET_HELD + _PAMPHLET_SPANISH
    if unverified:
        return _PAMPHLET_UNVERIFIED
    if not held:
        return None
    if "text" in held:
        return _PAMPHLET_HELD
    words = _pamphlet_held_words(held)
    whose, which = ("The pamphlets'", "pamphlets") if many else ("The pamphlet's", "pamphlet")
    verb = "is" if len(held) == 1 else "are"
    given = f"{whose} measure text is given because it is the law put to the voters. " if text_given else ""
    return (
        f"{given}{words[0].upper()}{words[1:]} {verb} held back, since the Arizona Memory Project marks the {which} in "
        "copyright: only their facts are passed on (the pages of each part, the number of arguments for and against), "
        "and the link opens the scan."
    )


_PAMPHLET_READ = (
    "The pamphlet's parts are found by their printed headings, read from the PDF's own text or, for a scanned page, "
    "by OCR, so a part can be missing or start a page early or late, mostly before 1980. The number of arguments is "
    'counted from each argument\'s own heading or its "Paid for by" or "Sponsored by" line: it can be too low where '
    "a person signed an argument with neither, and it is empty where none could be read. Check it against the pages."
)
_PAMPHLET_SECTIONS = (
    "These sections are read from the measure's text as the publicity pamphlet prints it, not from the Session Laws, "
    "whose printing of the measure the index could not read section by section. Check them against the measure as "
    "enacted."
)


def _pamphlet_election(year) -> tuple[int | None, bool | None]:
    """(year, special) from 1998, "1998", "1950 Special", "1950 special"; special None when not said."""
    s = str(year or "").strip()
    m = re.match(r"^(\d{4})\s*(general|special)?\b", s, re.I)
    if not m:
        return None, None
    return int(m[1]), (m[2].lower() == "special") if m[2] else None


def _pamphlet_measure_rows(con: sqlite3.Connection, where: str, params) -> list[dict]:
    return _rows(
        con,
        "SELECT m.id, m.year, m.kind, m.election, m.language, m.number, m.is_primary, m.title, m.official_title,"
        " m.descriptive_title, m.page_first, m.page_last, m.arguments_for, m.arguments_against, m.ballot_measure_year,"
        " m.ballot_session_slug, m.act_id, m.act_link, m.act_changes, m.analysis_summary, m.found_by, p.node_id,"
        " p.url, p.title AS pamphlet_title, p.role, p.text_from, p.text_released, p.rights"
        " FROM pamphlet_measures m JOIN pamphlets p ON p.id = m.pamphlet_id WHERE "
        + where
        + " ORDER BY m.year, m.kind, m.number, m.language, m.is_primary DESC, p.node_id",
        params,
    )


def _pamphlet_parts(con: sqlite3.Connection, mid: int) -> list[dict]:
    """A measure's parts, each with its text (``body_z``) where the index keeps it."""
    return _rows(
        con,
        "SELECT part, page_first, page_last, chars, body_z, released_as FROM pamphlet_parts WHERE pamphlet_measure_id = ?",
        (mid,),
    )


def _pamphlet_unverified(parts: list[dict]) -> bool:
    """Whether a measure's text was read but held back as not verified to be the measure's own."""
    return any(p["part"] == "text" and str(p.get("released_as") or "").startswith("held") for p in parts)


def _pamphlet_released(parts: list[dict]) -> tuple[list[str], set[str]]:
    """(the parts whose text is given, the parts read but held back)."""
    given = [p["part"] for p in parts if p.get("body_z")]
    return given, {p["part"] for p in parts if p.get("chars") and not p.get("body_z")}


def _attach_pamphlets(con: sqlite3.Connection, rows: list[dict], max_chars: int) -> list[dict]:
    """get_ballot_measures(include_pamphlet=True): each measure's ``pamphlet`` block, from the main English printing
    of the pamphlet for its election (titles, Council's analysis summary where the text is given, the number of
    arguments each side, the pages of each part, the link), with the measure's text (the law put to the voters),
    the rest of its text only where the rights allow."""
    if not _table(con, "pamphlet_measures"):
        return [caveat("not_found", "This index has no publicity pamphlets.")]
    found: dict[tuple, dict] = {}
    for m in _pamphlet_measure_rows(con, "m.language = 'en' AND m.is_primary = 1", ()):
        found.setdefault((m["year"], m["kind"] == "special", m["number"]), m)
    held: set[str] = set()
    with_ocr = 0
    sections_used = text_given = unverified = False
    for r in rows:
        ey = str(r.get("election") or "")[:4]
        key = (int(ey), "Special" in str(r.get("election") or ""), r["number"]) if ey.isdigit() else None
        m = found.get(key) if key else None
        if m is None:
            r["pamphlet"] = None
            continue
        parts = _pamphlet_parts(con, m["id"])
        given, not_given = _pamphlet_released(parts)
        block = {
            "node_id": m["node_id"], "url": m["url"], "pamphlet": m["pamphlet_title"],
            "pages": [m["page_first"], m["page_last"]], "title": m["title"], "official_title": m["official_title"],
            "descriptive_title": m["descriptive_title"], "analysis_summary": m["analysis_summary"],
            "arguments_for": m["arguments_for"], "arguments_against": m["arguments_against"],
            "parts": [{"part": p["part"], "pages": [p["page_first"], p["page_last"]]} for p in parts],
            "text_from": m["text_from"], "text_released": bool(given), "text_released_parts": given,
        }  # fmt: skip
        text = next((unz(p["body_z"]) for p in parts if p["part"] == "text" and p.get("body_z")), None)
        if text:
            block["text"], block["text_truncated"] = _truncate(text, max_chars)
        held |= not_given
        text_given |= "text" in given
        unverified |= _pamphlet_unverified(parts)
        if m["text_from"] in ("ocr", "mixed"):
            with_ocr += 1
        if not m["act_changes"]:
            n = con.execute(
                "SELECT COUNT(*) FROM pamphlet_measure_sections WHERE pamphlet_measure_id = ? AND action != 'printed'",
                (m["id"],),
            ).fetchone()[0]
            if n:
                block["sections_from_pamphlet"] = n
                sections_used = True
        r["pamphlet"] = block
    out = [caveat("parser_recall", _PAMPHLET_READ)]
    if said := _pamphlet_held(held, text_given, many=True):
        out.append(caveat("text_not_released", said))
    if unverified and (said := _pamphlet_held(held, text_given, unverified=True)):
        out.append(caveat("text_not_released", said))
    if with_ocr:
        out.append(
            caveat(
                "ocr_text",
                "Some pamphlets are scans read by OCR: their titles may carry misread words. Check a title against the page.",
            )
        )
    if sections_used:
        out.append(
            caveat(
                "parser_recall",
                "Where a measure's act in the index lists no section changes, the pamphlet's count of the sections the "
                "measure changes is given instead (get_pamphlet lists them). " + _PAMPHLET_SECTIONS,
            )
        )
    return out


def get_pamphlet(
    con: sqlite3.Connection,
    year=None,
    number: int | None = None,
    part: str | None = None,
    max_chars: int = 8000,
    language: str = "en",
) -> dict:
    """The initiative and referendum publicity pamphlets of an election: without ``number``, each pamphlet and the
    measures it presents; with it, the measure's parts with their pages (the measure's text, the law put to the
    voters, and the other parts' text only where the rights allow), the A.R.S. sections its printed text changes
    (with their text where the measure's is given), and its ballot measure and act."""
    if not _table(con, "pamphlets"):
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", "This index has no publicity pamphlets.")]}
    n_all, lo, hi = con.execute("SELECT COUNT(*), MIN(year), MAX(year) FROM pamphlets").fetchone()
    coverage = {"pamphlets": n_all, "years": [lo, hi],
                "languages": dict(con.execute("SELECT language, COUNT(*) FROM pamphlets GROUP BY 1"))}  # fmt: skip
    y, special = _pamphlet_election(year)
    if y is None:
        return {"result": None, "coverage": coverage,
                "caveats": [caveat("not_found", f"{year!r} is not an election year (\"2006\", \"1950 Special\").")]}  # fmt: skip
    lang = (language or "en").strip().lower()[:2]
    if part is not None and part not in (*PAMPHLET_PARTS, "sections"):
        return {"result": None, "coverage": coverage, "caveats": [caveat(
            "not_found", f"{part!r} is not a part: one of {', '.join((*PAMPHLET_PARTS, 'sections'))}.")]}  # fmt: skip
    where, params = ["m.year = ?", "m.language = ?"], [y, lang]
    if special is not None:
        where.append("m.kind = ?")
        params.append("special" if special else "general")
    caveats: list[dict] = []
    if number is None:
        pams = _rows(
            con,
            "SELECT id, node_id, title, year, kind, election, language, role, url, pages, text_from, rights,"
            " text_released, measures FROM pamphlets WHERE year = ? AND language = ?"
            + (" AND kind = ?" if special is not None else "")
            + " ORDER BY kind, role != 'pamphlet', node_id",
            params,
        )
        held: set[str] = set()
        unverified = False
        for p in pams:
            pid = p.pop("id")
            p["text_released"] = bool(p["text_released"])
            kept: set[str] = set()
            for name, body, why in con.execute(
                "SELECT x.part, x.body_z IS NOT NULL, x.released_as FROM pamphlet_parts x JOIN pamphlet_measures m"
                " ON m.id = x.pamphlet_measure_id WHERE m.pamphlet_id = ? AND x.chars > 0",
                (pid,),
            ):
                (kept if body else held).add(str(name))
                unverified |= name == "text" and str(why or "").startswith("held")
            p["text_released_parts"] = [x for x in PAMPHLET_PARTS if x in kept]
            p["measures"] = [
                {"number": m["number"], "title": m["title"], "descriptive_title": m["descriptive_title"],
                 "pages": [m["page_first"], m["page_last"]], "arguments_for": m["arguments_for"],
                 "arguments_against": m["arguments_against"], "is_primary": bool(m["is_primary"]),
                 "ballot_measure": bool(m["ballot_measure_year"]), "act_id": m["act_id"]}
                for m in _pamphlet_measure_rows(con, "m.pamphlet_id = ?", (pid,))
            ]  # fmt: skip
        if not pams:
            caveats.append(caveat("not_found", f"No {'Spanish ' if lang == 'es' else ''}pamphlet of {year} is held."))
        else:
            caveats.append(caveat("parser_recall", _PAMPHLET_READ))
            if said := _pamphlet_held(held, any("text" in p["text_released_parts"] for p in pams), lang, many=True):
                caveats.append(caveat("text_not_released", said))
            if unverified and lang == "en":
                caveats.append(caveat("text_not_released", _PAMPHLET_UNVERIFIED))
        return {"result": {"pamphlets": pams} if pams else None, "coverage": coverage, "caveats": caveats}
    where.append("m.number = ?")
    params.append(int(number))
    found = _pamphlet_measure_rows(con, " AND ".join(where), params)
    if not found:
        return {"result": None, "coverage": coverage,
                "caveats": [caveat("not_found", f"No pamphlet of {year} presents Proposition {number}.")]}  # fmt: skip
    m = next((x for x in found if x["is_primary"]), found[0])
    all_parts = _pamphlet_parts(con, m["id"])
    given, held = _pamphlet_released(all_parts)
    out: dict = {
        "year": m["year"], "election": m["election"], "kind": m["kind"], "language": m["language"],
        "number": m["number"], "title": m["title"], "official_title": m["official_title"],
        "descriptive_title": m["descriptive_title"], "analysis_summary": m["analysis_summary"],
        "arguments_for": m["arguments_for"], "arguments_against": m["arguments_against"],
        "pages": [m["page_first"], m["page_last"]],
        "pamphlet": {"node_id": m["node_id"], "title": m["pamphlet_title"], "url": m["url"], "role": m["role"],
                     "text_from": m["text_from"], "rights": m["rights"], "text_released": bool(given),
                     "text_released_parts": given},
        "other_printings": [{"node_id": x["node_id"], "title": x["pamphlet_title"], "role": x["role"], "url": x["url"],
                             "pages": [x["page_first"], x["page_last"]]} for x in found if x is not m],
    }  # fmt: skip
    if m["ballot_measure_year"]:
        bm = con.execute(
            "SELECT election, yes, no, passed, kind FROM ballot_measures WHERE year = ? AND number = ? AND same_as IS NULL"
            " AND session_slug = ? ORDER BY id LIMIT 1",
            (m["ballot_measure_year"], m["number"], m["ballot_session_slug"]),
        ).fetchone()
        if bm:
            out["ballot_measure"] = {"election": bm[0], "yes": bm[1], "no": bm[2],
                                     "passed": None if bm[3] is None else bool(bm[3]), "kind": bm[4]}  # fmt: skip
    if m["act_id"]:
        act = con.execute("SELECT * FROM acts WHERE id = ?", (m["act_id"],)).fetchone()
        if act:
            out["act"] = {"id": act["id"], "label": _act_label(con, dict(act)), "link": m["act_link"],
                          "changes": m["act_changes"]}  # fmt: skip
    cut = 0
    if part != "sections":
        parts = []
        for p in all_parts:
            if part and p["part"] != part:
                continue
            row = {"part": p["part"], "pages": [p["page_first"], p["page_last"]], "chars": p["chars"]}
            blob = p.get("body_z")
            if blob:
                row["text"], truncated = _truncate(unz(blob), max_chars)
                cut += truncated
            parts.append(row)
        out["parts"] = parts
        if part and not parts:
            caveats.append(caveat("not_found", f"The pamphlet's {part.replace('_', ' ')} was not found for this measure."))
    if part in (None, "sections"):
        secs = _rows(
            con,
            "SELECT section, action, act_section, heading, page, basis, source, chars, body_z"
            " FROM pamphlet_measure_sections WHERE pamphlet_measure_id = ? ORDER BY rowid",
            (m["id"],),
        )
        for s in secs:
            blob = s.pop("body_z", None)
            if blob:
                s["text"], truncated = _truncate(unz(blob), max_chars)
                cut += truncated
        out["sections"] = secs
        if secs and not m["act_changes"]:
            caveats.append(caveat("parser_recall", _PAMPHLET_SECTIONS))
    caveats.insert(0, caveat("parser_recall", _PAMPHLET_READ))
    if part is not None:  # only the part asked for (the sections' text is the measure text's)
        held &= {part}
    unverified = _pamphlet_unverified(all_parts) and (part is None or part == "text")
    if said := _pamphlet_held(held, "text" in given, m["language"], unverified=unverified):
        caveats.append(caveat("text_not_released", said))
    if m["text_from"] in ("ocr", "mixed"):
        caveats.append(caveat("ocr_text", "This pamphlet is a scan read by OCR in part: its titles may carry misread words."))
    if cut:
        caveats.append(caveat("truncated", f"Text is shortened to {int(max_chars):,} characters a part here."))
    return {"result": out, "coverage": coverage, "caveats": caveats}


# the printed results are the only source: a referendum or initiative filed and then kept off the ballot (by a court,
# as the Supreme Court did to the 2021 flat tax's referendum in 2022, or short of signatures) leaves no row
_MEASURE_KINDS = {"I": "initiative", "R": "referendum"}


def get_voter_protected(
    con: sqlite3.Connection,
    measure_year: int | None = None,
    measure_number: int | None = None,
    section: str | None = None,
    amended_since: int | None = None,
    limit: int = 200,
) -> dict:
    """The sections Legislative Council's Proposition 105 table lists as voter-protected: each with the measure that
    enacted, amended or repealed it (`election` year, `proposition`, `kind` initiative or referendum, `fund` where
    the measure set up a fund in it, and the measure's subject from the election results where the index has it),
    and Council's later legislative action on it, one entry an act (or a later measure) that changed it, with
    `act_id` (get_act) where the index holds the act. `measure_year` and `measure_number` pick a measure's sections,
    `section` one section; `amended_since` (a year) keeps only the later actions from that year on and the sections
    that have one. In Council's order (by title and section), `limit` rows."""
    limit = _limit(limit, 200, 1000)
    try:
        con.execute("SELECT 1 FROM voter_protected LIMIT 0")
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", "This index holds no voter-protected table.")]}
    meta = con.execute("SELECT source, source_url, COUNT(*), COUNT(DISTINCT number) FROM voter_protected").fetchone()
    coverage = {"source": meta[0], "source_url": meta[1], "rows": meta[2], "sections": meta[3]}
    where, params = [], []
    if measure_year is not None:
        where.append("SUBSTR(vp.election, 1, 4) = ?")  # an index built before "2006 $" was split
        params.append(str(int(measure_year)))
    if measure_number is not None:
        where.append("vp.prop = ?")
        params.append(str(int(measure_number)))
    if section:
        num = normalize_section(section)
        where.append("(vp.number = ? OR vp.section = ?)")
        params += [num or str(section).strip(), str(section).strip()]
    has_actions = _has_table(con, "voter_protected_actions")
    if amended_since is not None:
        if not has_actions:
            return {"result": None, "coverage": coverage,
                    "caveats": [caveat("not_found", "This index does not split the later actions by year; rebuild it.")]}  # fmt: skip
        where.append("EXISTS (SELECT 1 FROM voter_protected_actions a WHERE a.voter_protected_id = vp.id AND a.latest_year >= ?)")
        params.append(int(amended_since))
    clause = " AND ".join(where) or "1"
    total = con.execute(f"SELECT COUNT(*) FROM voter_protected vp WHERE {clause}", params).fetchone()[0]
    rows = _rows(
        con,
        "SELECT vp.id, vp.number, vp.section, vp.action, vp.election, vp.fund, vp.type, vp.prop, vp.later_action"
        f" FROM voter_protected vp WHERE {clause} ORDER BY vp.id LIMIT ?",
        params + [limit],
    )
    when = re.search(r"(\w+ \d{4})$", meta[0] or "")
    as_of = f"as of {when.group(1)}" if when else "as its newest edition held lists them"
    if not rows:
        asked = ", ".join(
            f"{k} {v}"
            for k, v in (("measure year", measure_year), ("proposition", measure_number), ("section", section),
                         ("later action since", amended_since))
            if v is not None
        )  # fmt: skip
        caveats = [caveat("not_found", f"Legislative Council's Proposition 105 table ({as_of}) lists no protected section for {asked}.")]  # fmt: skip
        table_year = int(when.group(1)[-4:]) if when else None
        if measure_year is not None and table_year is not None and int(measure_year) >= table_year:
            # a measure the voters approved after the table: protected all the same (Proposition 105, 1998 on)
            q = ("SELECT number, election FROM ballot_measures WHERE election LIKE ? AND passed = 1 AND same_as IS NULL"
                 " AND (kind = 'initiative' OR kind LIKE 'referendum%') AND description NOT LIKE '%Constitution%'")  # fmt: skip
            qp: list = [f"{int(measure_year)} %"]
            if measure_number is not None:
                q += " AND number = ?"
                qp.append(int(measure_number))
            try:
                later = con.execute(q + " ORDER BY number", qp).fetchall()
            except sqlite3.OperationalError as e:
                _schema_gap(e)
                later = []
            if later:
                said = ", ".join(f"Proposition {n} ({e})" for n, e in later)
                caveats.append(caveat("voter_protected", f"The voters approved {said} after the table's date: the statutes "
                                      f"{'it' if len(later) == 1 else 'they'} enacted are voter-protected all the same, "
                                      "though Council's table does not list them yet. The measure's own text names "
                                      "the sections.", measures=[n for n, _ in later]))  # fmt: skip
        return {"result": None, "coverage": coverage, "caveats": caveats}
    subjects: dict[tuple[str, str], str | None] = {}
    out, unread = [], 0
    for r in rows:
        r = prop105.normalize(r)  # an index built before "2006 $" was split
        key = (r["election"], r["prop"])
        if key not in subjects:
            got = con.execute(
                "SELECT subject FROM ballot_measures WHERE election = ? AND number = ?"
                " ORDER BY same_as IS NOT NULL, subject IS NULL, id LIMIT 1",
                (f"{r['election']} General", int(r["prop"]) if str(r["prop"] or "").isdigit() else -1),
            ).fetchone()
            subjects[key] = got[0] if got else None
        actions: list[dict] = []
        if has_actions:
            for a in _rows(
                con,
                "SELECT text, year, latest_year, kind, special, chapter, prop, act_section, action, action_date, act_id,"
                " as_amended_by"
                " FROM voter_protected_actions WHERE voter_protected_id = ? ORDER BY ord",
                (r["id"],),
            ):
                if amended_since is not None and (a["latest_year"] is None or a["latest_year"] < int(amended_since)):
                    continue
                entry: dict = {"text": a["text"], "year": a["latest_year"], "action": a["action"]}
                if a["kind"] == "session_law":
                    entry["session_law"] = {"year": a["year"], "chapter": a["chapter"], "section": a["act_section"],
                                            "special_session": a["special"]}  # fmt: skip
                elif a["kind"] == "measure":
                    entry["measure"] = {"election": a["year"], "proposition": a["prop"], "section": a["act_section"]}
                else:
                    unread += 1
                if a["action_date"]:
                    entry["action_date"] = a["action_date"]
                if a["as_amended_by"]:
                    entry["as_amended_by"] = json.loads(a["as_amended_by"])
                if a["act_id"]:
                    entry["act_id"] = a["act_id"]
                actions.append(entry)
        elif r["later_action"]:
            actions = [{"text": t.strip()} for t in r["later_action"].split(";") if t.strip()]
        kind = _MEASURE_KINDS.get((r["type"] or "").strip().upper())
        row = {
            "section": r["number"] or r["section"],
            "action": r["action"],
            "measure": {
                "election": int(r["election"]) if str(r["election"]).isdigit() else r["election"],
                "proposition": int(r["prop"]) if str(r["prop"] or "").isdigit() else r["prop"],
                "kind": kind or r["type"],
                "subject": subjects[key],
            },  # fmt: skip
            "later_action": actions,
        }
        if r["section"] != row["section"]:
            row["printed"] = r["section"]  # "13-1204, v.1", "9-461.13* (formerly sec. 3)", "T8, C13" (a chapter)
        unit = prop105.unit(r["section"]) if not r["number"] else {"kind": "section"}
        row["unit"] = unit.pop("kind")  # "section", or a whole "article", "chapter" or "title"
        row.update(unit)  # a unit's title (a number), chapter and article ("11.1"), and its label
        if (v := prop105.version(r["section"])) is not None:
            row["version"] = v
        if r["fund"] and r["fund"].lower() != "n/a":
            row["measure"]["fund"] = r["fund"]
        out.append(row)
    caveats = [
        caveat(
            "voter_protected",
            f"Legislative Council's list of voter-protected sections, {as_of}: a measure or act after it is not "
            "listed. The later actions are the acts Council lists as having changed a protected section since the "
            "voters acted; an amendment may have changed only parts of the section the voters did not enact, so it "
            "needed no three-fourths vote, and a listed amendment is no evidence by itself of the vote it needed or got.",
        )
    ]
    if unread:
        caveats.append(caveat("parser_recall", f"{unread} later actions are kept as Council printed them: the index "
                              "could not read an act or measure in them."))  # fmt: skip
    if total > len(out):
        caveats.append(
            caveat("truncated", f"The first {len(out)} of {total} sections are shown; narrow by measure or section for the rest.")
        )
    result = {"sections": out, "total": total}
    return {"result": result, "coverage": coverage, "caveats": caveats}


MEASURES_VOTED_ONLY = (
    "Measures are listed as the canvasses print them. A measure numbered for the ballot but kept off it is listed only "
    "where Council's election results memo or a publicity pamphlet says so, with no votes and the reason as printed "
    '("Ruled off ballot", "This proposition was removed from the ballot"); another referendum or '
    "initiative that was filed but kept off the ballot, by a court or for want of signatures, is not shown, nor is a "
    "court ruling that later struck down a measure the voters passed."
)


_NO_LEGISLATION = "no legislation enacted"  # sessions.yaml: the volume says the session passed nothing
_NOTE_CUT = 200  # a session's source note in coverage's summary (whole with `detail` or `session`): the journals' quotes


def _cut(text, n: int):
    """``text`` cut to ``n`` characters at a word, an ellipsis marking the cut; anything else as it is."""
    if not isinstance(text, str) or len(text) <= n:
        return text
    return text[:n].rsplit(" ", 1)[0] + " …"


_OCR_DATES = "read from the volume"  # the source note of session dates read by OCR (scripts/diagnostics/session_dates.py)


def _num_key(s: str | None) -> tuple:
    """ "13-4517.01" and "4.1" in the order the A.R.S. prints them: numbers as numbers, letters after."""
    return tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in re.split(r"[-.]", s or ""))


def get_title(con: sqlite3.Connection, title: int | str, year: int | None = None) -> dict:
    """A title's chapters, articles and sections as one compilation holds them: the newest, or the newest at or
    before ``year``. Names are the compilation's; a chapter's sections not under an article are listed directly."""
    try:
        t = int(str(title).strip())
    except ValueError:
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", f"No title {title}; give its number.")]}
    years = [r[0] for r in con.execute("SELECT DISTINCT compilation_year FROM section_versions WHERE title = ? ORDER BY 1", (t,))]
    if not years:
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", f"No compilation held has title {t}.")]}
    caveats = []
    if year is None:  # the newest compilation holding nearly as many of its sections as any does, not one still
        # being collected or one that archived a few sections only
        held = dict(
            con.execute(
                "SELECT compilation_year, COUNT(DISTINCT section) FROM section_versions WHERE title = ? GROUP BY 1", (t,)
            ).fetchall()
        )
        most = max(held.values())
        chosen = max(y for y, n in held.items() if n >= 0.9 * most)
    else:
        chosen = max((y for y in years if y <= int(year)), default=years[0])
    if year is not None and chosen > int(year):  # none at or before the year: the earliest, which is later
        caveats.append(
            caveat("no_snapshot", f"No compilation at or before {year} holds title {t}; this is the earliest, {chosen}'s.")
        )
    elif year is not None and chosen != int(year):
        caveats.append(caveat("snapshot_gap", f"No compilation of {year} holds title {t}; this is the {chosen} compilation's."))
    try:
        names = {
            (r["chapter"], r["article"]): r["name"]
            for r in con.execute(
                "SELECT chapter, article, name FROM headings WHERE compilation_year = ? AND title = ?", (chosen, t)
            )
        }
    except sqlite3.OperationalError as e:  # an index built before the headings table
        _schema_gap(e)
        names = {}
    rows = _rows(
        con,
        "SELECT section, chapter, article, MIN(heading) AS heading, COUNT(*) AS versions FROM section_versions"
        " WHERE title = ? AND compilation_year = ? GROUP BY section",
        (t, chosen),
    )
    chapters: dict = {}
    for r in sorted(rows, key=lambda r: _num_key(r["section"])):
        ch = chapters.setdefault(
            r["chapter"], {"chapter": r["chapter"], "name": names.get((r["chapter"], "")), "sections": [], "articles": {}}
        )
        entry = {"section": r["section"], "heading": r["heading"], "versions": r["versions"]}
        if r["article"]:
            art = ch["articles"].setdefault(
                r["article"], {"article": r["article"], "name": names.get((r["chapter"], r["article"])), "sections": []}
            )
            art["sections"].append(entry)
        else:
            ch["sections"].append(entry)
    out = []
    for key in sorted(chapters, key=lambda c: (c is None, _num_key(c))):
        ch = chapters[key]
        ch["articles"] = [ch["articles"][a] for a in sorted(ch["articles"], key=_num_key)]
        out.append(ch)
    cov = con.execute(
        "SELECT title_name, archived, listed FROM coverage WHERE compilation_year = ? AND title = ?", (chosen, t)
    ).fetchone()
    if cov and cov["listed"] and cov["archived"] < cov["listed"]:
        caveats.append(
            caveat("partial_title", f"The {chosen} compilation holds {cov['archived']} of {cov['listed']} sections of title {t}.")
        )
    if None in chapters:
        caveats.append(caveat("parser_recall", "Some sections were not placed in a chapter; they are listed last."))
    named = con.execute(  # an early compilation may not print the name: the latest one that does
        "SELECT title_name FROM coverage WHERE title = ? AND title_name != '' ORDER BY compilation_year DESC LIMIT 1", (t,)
    ).fetchone()
    name_any = named[0] if named else None
    return {
        "result": {
            "title": t,
            "title_name": (cov["title_name"] if cov else None) or name_any,
            "compilation_year": chosen,
            "years": years,
            "sections": len(rows),
            "chapters": out,
        },
        "coverage": {"archived": cov["archived"] if cov else len(rows), "listed": cov["listed"] if cov else None},
        "caveats": caveats,
    }


def _seats(con: sqlite3.Connection, slug: str) -> dict[str, dict[str, int]]:
    """A session's seats by chamber and party ("" for a member printed without one). A member who left mid-term is
    not counted where a member of the same chamber and district joined mid-term (the successor holds the seat), nor,
    from 1967 (single-member Senate districts, two-member House districts; 1967-1970 Maricopa's and Pima's lettered
    subdistricts), where the district lists more members than it has seats (a successor the roster prints without a
    note)."""
    members = _member_partial(
        _rows(con, "SELECT id, chamber, name, party, district, note FROM members WHERE session_slug = ?", (slug,))
    )
    # the replacements get_legislature infers (a predecessor the later rosters no longer name) count the same way,
    # and a district a lost roster page left short is filled as get_legislature fills it
    members += _from_sibling(con, slug, members)
    _persons_of(con, [m.pop("id") for m in members], members)
    for m in members:
        m.setdefault("person_id", None)
    _replacements(con, slug, members)
    year = (con.execute("SELECT year FROM sessions WHERE slug = ?", (slug,)).fetchone() or [None])[0]
    pt = lambda m: m.get("partial_term", {})

    def seat(m: dict) -> tuple:
        # 1967-1970: Maricopa (8) and Pima (7) elect by lettered subdistrict, each of one senator and two
        # representatives, which the roster prints over each ("8-E"; the member's note keeps it): the subdistrict is
        # the seat, not the district (District 8 had 15 senators and 30 representatives)
        sub = re.search(r"\bsubdistrict (\d+-[A-Z])\b", m.get("note") or "")
        return (m["chamber"], m["district"], sub.group(1) if sub else None)

    joined = {seat(m) for m in members if pt(m).get("joined_mid_term")}
    listed = collections.Counter(seat(m) for m in members)
    seats_of = {"senate": 1, "house": 2}
    dropped = set()
    for i, m in enumerate(members):
        k = seat(m)
        if not pt(m).get("left_mid_term"):
            continue
        over = year and year >= 1967 and m["district"] is not None and listed[k] > seats_of.get(m["chamber"], 99)
        if over or (k in joined and not pt(m).get("joined_mid_term")):
            dropped.add(i)
            listed[k] -= 1
    out: dict[str, dict[str, int]] = {}
    for i, m in enumerate(members):
        if i not in dropped:
            seats = out.setdefault(m["chamber"], {})
            seats[m["party"] or ""] = seats.get(m["party"] or "", 0) + 1
    return {c: dict(sorted(p.items())) for c, p in sorted(out.items(), reverse=True)}


_COVERAGE_CACHE: dict[tuple, dict] = {}


# a build part's headline count, the one the default coverage keeps of its stats ("floor_votes": its votes)
_BUILD_HEADLINE = {
    "persons": "persons", "floor_votes": "votes", "committee_votes": "votes", "bill_versions": "versions",
    "bill_amendments": "amendments", "fiscal_notes": "notes", "election_results": "candidates",
    "districts": "districts", "candidate_filings": "filings", "appropriations": "lines", "executive_budget": "figures",
}  # fmt: skip


def _build_headline(build: dict) -> dict:
    """The build's stats as the default coverage gives them, small (a client's tool-result limit; detail=True gives
    them all): every count and date at the top, the inputs found missing, each part's headline count
    (``_BUILD_HEADLINE``), the act parser's checks (``validation``: its counts, Council's, the chaptered witness's
    and the reviewed rows', a list given as its length but the reviewed corrections the index lacks) and the staff
    summaries' counts; each refresh since the build trimmed alike."""

    def scalars(d: dict) -> dict:
        return {k: v for k, v in d.items() if v is None or isinstance(v, (int, float, str, bool))}

    out = scalars(build)
    if "missing_inputs" in build:
        out["missing_inputs"] = build["missing_inputs"]
    for part, key in _BUILD_HEADLINE.items():
        if isinstance(build.get(part), dict) and key in build[part]:
            out[part] = {key: build[part][key]}
    # the count of unofficial results, beside the candidates: the front page says so while a canvass is awaited
    if "unofficial" in (build.get("election_results") or {}):
        out.setdefault("election_results", {})["unofficial"] = build["election_results"]["unofficial"]
    if isinstance(v := build.get("validation"), dict):
        val = scalars(v)
        for k in ("eligible_titles", "invalid_numbers", "council", "chaptered_witness", "reviewed"):
            x = v.get(k)
            if isinstance(x, list):
                val[k] = len(x)
            elif isinstance(x, dict):
                val[k] = {
                    kk: (xx if kk == "not_found_unsettled" or not isinstance(xx, list) else len(xx))
                    for kk, xx in x.items()
                    if not isinstance(xx, dict)
                }
        out["validation"] = val
    if isinstance(build.get("summaries"), dict):
        out["summaries"] = scalars(build["summaries"])
    if isinstance(build.get("refreshed"), list):
        out["refreshed"] = [
            {**r, "stats": _build_headline(r["stats"])} if isinstance(r, dict) and isinstance(r.get("stats"), dict) else r
            for r in build["refreshed"]
        ]
    return out


def coverage(
    con: sqlite3.Connection,
    detail: bool = False,
    year: int | None = None,
    session: str | None = None,
    recesses: bool = False,
    timeline: bool = False,
    summary: bool = True,
) -> dict:
    """``_coverage``, kept per database file as built (its path, size and modification time): the full detail takes
    seconds to gather and cannot change until the file does. Each caller gets its own copy. ``timeline`` (with
    ``session``) adds each session's per-date counts (``_timeline``). ``summary=False`` (with ``session``) gives the
    session rows alone (and their timeline), without the index-wide summary and its caveats."""
    import copy

    if not summary:
        if session is None:
            return {"result": None, "coverage": {}, "caveats": [caveat(
                "not_found", "Choose a session to see its rows alone.")]}  # fmt: skip
        full = coverage(con, False, None, session, recesses, timeline)
        rows = full["result"]["sessions"].get("rows", [])
        result: dict = {"sessions": {"rows": rows}}
        if timeline:
            result["timeline"] = full["result"]["timeline"]
        # the session rows' own caveats only (their recesses), not the index-wide ones
        caveats = [c for c in full["caveats"] if c.get("sessions")]
        if not rows:
            caveats.append(caveat("not_found", f"No session {session!r} in the index."))
        return {"result": result, "coverage": {"summary": "left out: the session rows only"}, "caveats": caveats}
    if timeline and session:
        out = coverage(con, detail, year, session, recesses)
        out["result"]["timeline"] = [_timeline(con, slug) for slug in _sessions_for(con, session)]
        return out

    row = next((r for r in con.execute("PRAGMA database_list") if r[1] == "main"), None)
    path = row[2] if row else ""
    if not path:  # an in-memory index: nothing to key on
        return _coverage(con, detail, year, session, recesses)
    st = Path(path).stat()
    key = (path, st.st_size, st.st_mtime_ns, bool(detail), None if year is None else str(year), session, bool(recesses))
    got = _COVERAGE_CACHE.get(key)
    if got is None:
        if len(_COVERAGE_CACHE) > 64:
            _COVERAGE_CACHE.clear()
        got = _COVERAGE_CACHE[key] = _coverage(con, detail, year, session, recesses)
    return copy.deepcopy(got)


def _timeline(con: sqlite3.Connection, slug: str) -> dict:
    """A session's days at a glance: per date, the floor roll calls by chamber (the journals' and azleg.gov's bill
    status roll calls), the vetoes (by the letter's date, or the journal's for a veto only the journal records) and
    the acts signed (by their approval date). ``held`` says which of the three the index holds for the session at
    all, so an empty axis reads as "none held", not "none happened"; ``undated`` counts the rows with no date."""
    days: dict[str, dict] = {}

    def day(d: str) -> dict:
        return days.setdefault(d, {"date": d, "roll_calls": {"senate": 0, "house": 0}, "vetoes": 0, "acts_signed": 0})

    undated = {"roll_calls": 0, "vetoes": 0, "acts_signed": 0}
    for d, chamber, n in con.execute(
        "SELECT date, chamber, COUNT(*) FROM floor_votes WHERE session_slug = ? GROUP BY date, chamber", (slug,)
    ):
        if d and chamber in ("senate", "house"):
            day(d)["roll_calls"][chamber] += n
        else:
            undated["roll_calls"] += n
    for (d,) in con.execute("SELECT date FROM vetoes WHERE session_slug = ? AND kind IN ('letter', 'journal')", (slug,)):
        iso = _veto_iso(d)
        if iso:
            day(iso)["vetoes"] += 1
        else:
            undated["vetoes"] += 1
    for d, n in con.execute(
        "SELECT signed_date, COUNT(*) FROM acts WHERE session_slug = ? AND kind = 'act' GROUP BY signed_date", (slug,)
    ):
        if d:
            day(d)["acts_signed"] += n
        else:
            undated["acts_signed"] += n
    held = {
        "roll_calls": bool(con.execute("SELECT 1 FROM floor_votes WHERE session_slug = ? LIMIT 1", (slug,)).fetchone()),
        "vetoes": bool(con.execute("SELECT 1 FROM vetoes WHERE session_slug = ? LIMIT 1", (slug,)).fetchone()),
        "acts_signed": bool(
            con.execute("SELECT 1 FROM acts WHERE session_slug = ? AND kind = 'act' LIMIT 1", (slug,)).fetchone()
        ),
    }
    return {"session": slug, "held": held, "undated": undated, "dates": [days[d] for d in sorted(days)]}


def _veto_iso(d: str | None) -> str | None:
    """A veto letter's date as printed ("February 16 2023", "June 1, 2023") in ISO form; None where it is not one."""
    if not d:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
        return d
    try:
        return dt.datetime.strptime(" ".join(re.sub(r"[,.]", " ", d).split()), "%B %d %Y").date().isoformat()
    except ValueError:
        return None


def _coverage(
    con: sqlite3.Connection, detail: bool = False, year: int | None = None, session: str | None = None, recesses: bool = False
) -> dict:
    """What the index holds, in about 20 KB: each compilation year's totals, the sessions summarised with only their
    exceptions listed (parser recall unknown or under 1, no acts, an unusual date source), the people and build counts. ``year`` adds that compilation's per-title detail, ``session``
    the full rows of the sessions whose slug (or year) matches, ``detail`` both for everything. A full row carries
    the session's ``seats`` by chamber and party (``_seats``), and ``seats_from`` where the roster is borrowed."""
    comps = _rows(
        con,
        "SELECT c.year, c.session, c.sources, c.section_files, c.titles, SUM(v.archived) AS archived,"
        " SUM(v.listed) AS listed FROM compilations c LEFT JOIN coverage v ON v.compilation_year = c.year"
        " GROUP BY c.year ORDER BY c.year",
    )
    for c in comps:
        if detail or (year is not None and str(year).strip().isdigit() and int(year) == c["year"]):
            c["titles_detail"] = _rows(
                con,
                "SELECT title, NULLIF(title_name, '') AS title_name, archived, listed FROM coverage"
                " WHERE compilation_year = ? ORDER BY title",
                (c["year"],),
            )
    rows = _rows(
        con,
        "SELECT s.*, (SELECT ROUND(1.0 * SUM(units_classified) / NULLIF(SUM(units_total), 0), 3) FROM acts a"
        " WHERE a.session_slug = s.slug) AS parser_recall FROM sessions s ORDER BY year, slug",
    )
    for r in rows:  # a session not adjourned says so (``_session_row``)
        if r.get("convened") and not r.get("sine_die"):
            r["sine_die_note"] = OPEN_SESSION_NOTE
    exceptions = [
        {
            k: _cut(r.get(k), _NOTE_CUT) if k == "source_note" else r.get(k)
            for k in ("slug", "year", "acts_indexed", "parser_recall", "source_note", "convened_source", "sine_die_source")
        }
        for r in rows
        if (
            r["parser_recall"] is None
            or r["parser_recall"] < 1
            or not r["acts_indexed"]  # unknown recall too
            or (r["source_note"] and not str(r["source_note"]).startswith(_OCR_DATES))
        )
        and not (not r["acts_indexed"] and _NO_LEGISLATION in (r["source_note"] or ""))
    ]  # nothing to index
    sessions = {
        "count": len(rows),
        "with_acts": sum(1 for r in rows if r["acts_indexed"]),
        "acts_indexed": sum(r["acts_indexed"] or 0 for r in rows),
        "year_from": min((r["year"] for r in rows), default=None),
        "year_to": max((r["year"] for r in rows), default=None),
        "dates_read_by_ocr": sum(1 for r in rows if str(r["source_note"] or "").startswith(_OCR_DATES)),
        # Legislative Council's General Effective Dates page gives another date (a special session's measures that all
        # took effect on signing) or none ("No Legislation"): each such session's two dates and Council's note
        "council_date_differs": [
            {k: r.get(k) for k in ("slug", "general_effective_date", "council_effective_date", "council_note")}
            for r in rows
            if (r.get("council_effective_date") or r.get("council_note"))
            and r.get("council_effective_date") != r.get("general_effective_date")
        ],
        "exceptions_total": len(exceptions),
        "exceptions": exceptions[:25],
    }  # the rest with `detail` or `session`
    if detail:
        sessions["rows"] = rows
    elif session is not None:
        s = str(session)
        sessions["rows"] = [r for r in rows if r["slug"] == s or (s.isdigit() and r["year"] == int(s))]
    # each listed session's seats by chamber and party; a session with no roster of its own takes the one
    # get_legislature borrows (seats_from)
    with_members = {r[0] for r in con.execute("SELECT DISTINCT session_slug FROM members")}
    for r in sessions.get("rows", []):
        src = r["slug"] if r["slug"] in with_members else _roster_session(con, r["slug"])
        if src:
            r["seats"] = _seats(con, src)
            if src != r["slug"]:
                r["seats_from"] = src
    # opt-in: a full row's long recesses (1927's regular session); an empty list where none is recorded, which the
    # caveat below says is not known to be none
    unrecorded = []
    if recesses and _table(con, "session_recesses"):
        for r in sessions.get("rows", []):
            r["recesses"] = _rows(
                con, "SELECT began, ended, note FROM session_recesses WHERE session_slug = ? ORDER BY began", (r["slug"],)
            )
            if not r["recesses"]:
                unrecorded.append(r["slug"])
    count = lambda sql: con.execute(sql).fetchone()[0]
    people = {
        "member_rows": count("SELECT COUNT(*) FROM members"),
        "sessions_with_rosters": count("SELECT COUNT(DISTINCT session_slug) FROM members"),
        "sessions_with_officials": count("SELECT COUNT(DISTINCT session_slug) FROM officials"),
        "governor_messages": count("SELECT COUNT(*) FROM governor_messages"),
        "veto_rows": count("SELECT COUNT(*) FROM vetoes"),
        "ballot_measures": count("SELECT COUNT(*) FROM ballot_measures"),
        "sessions_with_committees": count("SELECT COUNT(DISTINCT session_slug) FROM committees"),
        "roster_gaps": _roster_gaps(con),
        "committee_gaps": COMMITTEE_GAPS,
    }
    build = {k: v for k, v in _meta(con).items() if k != "recall_by_session"}  # the sessions' parser_recall says it
    if not detail:
        build = _build_headline(build)
    caveats = []
    # only while the newest compilation is read from the live site and holds fewer sections than its titles list, as
    # get_section says it
    newest = con.execute(
        "SELECT c.year, c.sources, SUM(v.archived), SUM(v.listed) FROM compilations c"
        " LEFT JOIN coverage v ON v.compilation_year = c.year GROUP BY c.year ORDER BY c.year DESC LIMIT 1"
    ).fetchone()
    if newest and "live" in (newest[1] or "") and newest[3] and (newest[2] or 0) < newest[3]:
        caveats.append(caveat("live_crawl_in_progress", f"The {newest[0]} compilation, read from the live site, holds "
                              f"{newest[2]:,} of the {newest[3]:,} sections its titles list: "
                              f"{newest[3] - newest[2]:,} listed sections were not archived."))  # fmt: skip
    absent = _titles_not_compiled(con)
    if absent:
        caveats.append(
            caveat(
                "snapshot_gap",
                f"Title(s) {', '.join(str(t['title']) for t in absent)} appear in session laws "
                "but in no compilation held (listed as titles not compiled): their text is not known.",
                titles=[t["title"] for t in absent],
            )
        )
    if year is not None and not any(c.get("titles_detail") is not None for c in comps):
        caveats.append(caveat("not_found", f"No compilation for year {year!r}; the years held are listed in the result."))
    if unrecorded:
        caveats.append(
            caveat(
                "parser_recall",
                ("Recesses are not recorded for this session" if len(unrecorded) == 1 else
                 f"Recesses are not recorded for {len(unrecorded)} of these sessions")
                + f" ({', '.join(unrecorded[:10])}{' ...' if len(unrecorded) > 10 else ''}): an empty list of "
                "recesses means none is known, not that the session had none. The index holds only the long recesses read so far.",
                sessions=unrecorded,
            )
        )  # fmt: skip
    return {
        "result": {
            "compilations": comps,
            "titles_not_compiled": absent,
            "sessions": sessions,
            "people": people,
            "appropriations": _appropriations_coverage(con),
            # the years whose floor roll calls the index holds by chamber, as [first, last] runs: the journals' (Senate
            # 2007 on, House 2009 and 2014 on) and azleg.gov's bill status pages (1997-2002)
            "floor_votes": {"years": _floor_vote_years(con)},
            "spans": _spans(con),
            "build": build,
            "sources": citations.SOURCES,
        },
        "coverage": {},
        "caveats": caveats,
    }


def _floor_vote_years(con: sqlite3.Connection) -> dict[str, list[list[int]]]:
    """The years the index holds floor roll calls for, by chamber, as runs, from the rows themselves (a table's own
    list missed the House's one 2003 roll call and would not move when a session is indexed)."""
    try:
        rows = con.execute("SELECT DISTINCT chamber, year FROM floor_votes WHERE year IS NOT NULL").fetchall()
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return {}
    by: dict[str, set] = {}
    for ch, y in rows:
        by.setdefault(ch, set()).add(int(y))
    return {ch: _runs(ys) for ch, ys in sorted(by.items())}


_SPAN_GAPS_MAX = 10


def _spans(con: sqlite3.Connection) -> dict[str, dict]:
    """Each part of the record with the first and last year it holds rows for, read from the rows themselves:
    ``{"from", "to", "unit"}`` ("year", or "fiscal_year" for the Executive Budget books), and ``gaps`` where a few
    years inside the span (at most ``_SPAN_GAPS_MAX``) that ought to hold rows hold none. A year ought to where it is
    an even (election) year for the election parts, a year the sessions table holds for the session parts, any year
    for the budget books. The districts' maps are not continuous: ``years`` lists the first year each map was used.
    A part whose table an older index lacks is left out."""

    def years(sql: str) -> set[int]:
        try:
            return {int(r[0]) for r in con.execute(sql) if r[0] is not None}
        except sqlite3.OperationalError as e:
            _schema_gap(e)
            return set()

    session_years = years("SELECT DISTINCT year FROM sessions")
    out: dict[str, dict] = {}

    def span(name: str, held: set[int], expected=None, unit: str = "year") -> None:
        if not held:
            return
        lo, hi = min(held), max(held)
        s: dict = {"from": lo, "to": hi, "unit": unit}
        if expected is not None:
            gaps = [y for y in range(lo, hi + 1) if expected(y) and y not in held]
            if 0 < len(gaps) <= _SPAN_GAPS_MAX:
                s["gaps"] = gaps
        out[name] = s

    even = lambda y: y % 2 == 0
    in_sessions = lambda y: y in session_years
    for name, kind in (("election_results_general", "General"), ("election_results_primary", "Primary")):
        # exactly "<year> General" / "<year> Primary": not a special primary, recount or recall
        span(
            name, years(f"SELECT DISTINCT election_year FROM election_results WHERE election = election_year || ' {kind}'"), even
        )
    span("candidate_filings", years("SELECT DISTINCT year FROM candidate_filings"), even)
    # the election's year as printed ("1914", "1980 General"); the session's year where it names none
    span(
        "ballot_measures",
        years(
            "SELECT DISTINCT CASE WHEN election GLOB '[0-9][0-9][0-9][0-9]*' THEN CAST(substr(election, 1, 4) AS INTEGER)"
            " ELSE year END FROM ballot_measures"
        ),
        even,
    )
    span("governor_messages", years("SELECT DISTINCT year FROM governor_messages"), in_sessions)
    span("vetoes", years("SELECT DISTINCT year FROM vetoes WHERE kind = 'letter'"), in_sessions)
    per_session = {
        t: years(f"SELECT DISTINCT year FROM {t}")
        for t in ("bill_versions", "bill_amendments", "sponsors", "committee_votes", "fiscal_notes")
    }
    for t, held in per_session.items():
        span(t, held, in_sessions)
    # a session with any measure get_bills lists: its sources' years
    bill_years = set().union(
        per_session["bill_versions"],
        per_session["sponsors"],
        per_session["fiscal_notes"],
        years("SELECT DISTINCT year FROM acts WHERE bill IS NOT NULL AND kind IN ('act', 'resolution')"),
        years("SELECT DISTINCT year FROM vetoes WHERE bill IS NOT NULL"),
        years("SELECT DISTINCT year FROM floor_votes WHERE measure IS NOT NULL"),
    )
    span("bill_pages", bill_years, in_sessions)
    span("rosters", years("SELECT DISTINCT year FROM members"), in_sessions)
    maps = sorted(years("SELECT MIN(first_year) FROM districts GROUP BY map"))
    if maps:
        out["districts"] = {"from": maps[0], "to": maps[-1], "unit": "year", "years": maps}
    # a book is the Governor's budget for its fiscal year (book_year); its tables also print earlier years' actuals
    span("executive_budget", years("SELECT DISTINCT book_year FROM executive_budget"), lambda y: True, "fiscal_year")
    return out


def _runs(years) -> list[list[int]]:
    """Years as [first, last] runs: {1997, 1998, 2009} -> [[1997, 1998], [2009, 2009]]."""
    out: list[list[int]] = []
    for y in sorted(years):
        if out and y == out[-1][1] + 1:
            out[-1][1] = y
        else:
            out.append([y, y])
    return out


def _years_said(years, unit: str = "") -> str:
    """Years in words, as runs: {1997, 1998, 2009} -> "1997-1998, 2009" ("FY" as the unit: "FY1997-FY1998")."""
    return ", ".join(
        f"{unit}{r[0]}" if r[0] == r[-1] else f"{unit}{r[0]}-{unit}{r[-1]}" for r in _runs(years)
    ) or "none"  # fmt: skip


def asked_years(con: sqlite3.Connection, year_or_slug) -> list[int] | None:
    """The years a year_or_slug asks for: a year, a range ("2019-2024") or a session's year; None for none asked or a
    slug the index does not know."""
    if year_or_slug is None:
        return None
    y = str(year_or_slug).strip()
    if y.isdigit():
        return [int(y)]
    if m := re.fullmatch(r"(\d{4})\s*-\s*(\d{4})", y):
        return list(range(int(m[1]), int(m[2]) + 1))
    try:
        row = con.execute("SELECT year FROM sessions WHERE slug = ?", (y,)).fetchone()
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        row = None
    return [int(row[0])] if row and row[0] else None


def not_covered(
    held, what: str, years: list[int] | None = None, year_from=None, year_to=None, unit: str = "", why: str = ""
) -> str | None:
    """For an empty answer: where no year asked for (``years``, bounded by ``year_from`` and ``year_to``) is one the
    index holds (``held``, read from its tables), a sentence saying so: not covered, which is not none. None where a
    year asked is held, or no year was asked."""
    held = sorted({int(h) for h in held if h is not None})
    if (years is None and year_from is None and year_to is None) or not held:
        return None
    lo = int(year_from) if year_from is not None else None
    hi = int(year_to) if year_to is not None else None
    inside = [h for h in held if (years is None or h in years) and (lo is None or h >= lo) and (hi is None or h <= hi)]
    if inside:
        return None
    if years is not None:
        asked = _years_said([y for y in years if (lo is None or y >= lo) and (hi is None or y <= hi)], unit)
    else:
        asked = f"{unit}{lo}-{unit}{hi}" if lo is not None and hi is not None else (
            f"{unit}{lo} on" if lo is not None else f"to {unit}{hi}")  # fmt: skip
    return (
        f"Not covered: the index holds {what} for {_years_said(held, unit)}, and {asked} is outside them"
        + (f" ({why})" if why else "")
        + ", so this empty answer is no evidence that there are none."
    )


def _appropriations_coverage(con: sqlite3.Connection) -> dict | None:
    """The AFR fiscal years held (ADR 0013), each with its lines, the lines whose sums check and those linked to an
    act, and the years published but not held."""
    try:
        years = _rows(
            con,
            "SELECT fiscal_year, COUNT(*) AS lines, SUM(checked) AS checked, COUNT(DISTINCT l.appropriation_id) AS linked"
            " FROM appropriations a LEFT JOIN appropriation_acts l ON l.appropriation_id = a.id GROUP BY fiscal_year"
            " ORDER BY fiscal_year",
        )
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return None
    held = {y["fiscal_year"] for y in years}
    try:  # the Executive Budget books (ADR 0014): their actuals answer the AFR's missing years
        books = [r[0] for r in con.execute("SELECT DISTINCT book_year FROM executive_budget ORDER BY 1")]
        actuals = [r[0] for r in con.execute(
            "SELECT DISTINCT fiscal_year FROM executive_budget WHERE kind = 'actual' ORDER BY 1")]  # fmt: skip
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        books, actuals = [], []
    return {"fiscal_years": years,
            "missing": [{"fiscal_year": y, "why": w, "executive_budget_actual": y in actuals}
                        for y, w in _afr_missing(con).items() if y not in held],
            "executive_budget": {"books": books, "actual_years": actuals}}  # fmt: skip


def _titles_not_compiled(con: sqlite3.Connection) -> list[dict]:
    """ARS titles (1-49) the session laws touch but no compilation holds, such as titles 2 and 24, with what the
    indexed acts say became of them: the last year an act touched one of their sections, the repeals (of sections,
    and of the whole title: 1995 ch. 132 repealed title 2), and the titles their sections were renumbered into. Higher "titles" are Arizona Code (1939) numbers the acts cite."""
    held = {r[0] for r in con.execute("SELECT DISTINCT title FROM coverage")}
    out = []
    for title, n in con.execute(
        "SELECT title, COUNT(*) FROM sections WHERE title BETWEEN 1 AND 49 GROUP BY title ORDER BY title"
    ):
        if title in held:
            continue
        first, last, repealed = con.execute(
            "SELECT MIN(e.year), MAX(e.year), COUNT(DISTINCT CASE WHEN e.action = 'repeal' THEN e.section END)"
            " FROM events e JOIN sections s ON s.section = e.section WHERE s.title = ? AND e.action != 'mention'",
            (title,),
        ).fetchone()
        moved = con.execute(
            "SELECT CAST(substr(e.new_number, 1, instr(e.new_number, '-') - 1) AS INTEGER) AS t, COUNT(DISTINCT e.section),"
            " MIN(e.year), MAX(e.year) FROM events e JOIN sections s ON s.section = e.section"
            " WHERE s.title = ? AND e.action = 'renumber' AND e.new_number LIKE '%-%' GROUP BY t ORDER BY 2 DESC",
            (title,),
        ).fetchall()
        whole = [
            f"Laws {y}, ch. {ch}"
            for y, ch in con.execute(
                "SELECT DISTINCT a.year, a.chapter FROM act_sections s JOIN acts a ON a.id = s.act_id WHERE s.action = 'repeal'"
                " AND s.section IS NULL AND s.target_kind = 'ars' AND s.scope_title = ? AND s.scope_chapter IS NULL"
                " AND s.basis LIKE 'Titles %' ORDER BY a.year",
                (str(title),),
            )
        ]
        out.append(
            {
                "title": title,
                "sections_in_acts": n,
                "first_act_year": first,
                "last_act_year": last,
                "sections_repealed": repealed,
                "title_repealed_by": whole,
                "renumbered_to": [
                    {"title": t, "sections": c, "year_from": y0, "year_to": y1}
                    for t, c, y0, y1 in moved
                    if t != title and 1 <= (t or 0) <= 49
                ],
            }
        )
    return out


def get_district(
    con: sqlite3.Connection,
    district: int | None = None,
    kind: str = "legislative",
    year: int | None = None,
    geometry: bool = False,
    election_year: int | None = None,
    include_figures: bool = True,
    place: str | None = None,
    include_places: bool = False,
) -> dict:
    """A legislative (or congressional) district of a redistricting map: the one the Legislature sitting in `year`
    was elected under (the November election of the even year before), or the one an `election_year`'s election
    used, or the newest map held by default. The commission's figures (population and deviation, its competitiveness
    measure, past statewide results, demographics), the counties it covers with the population of each inside it,
    and for a legislative district its members: those sitting in `year`, those elected in `election_year`, else the
    newest session elected under the map. All districts of the map without `district`. `geometry=True` adds the
    outline (GeoJSON, longitude and latitude). `place` (a city, town or census-designated place: "Flagstaff") gives
    instead the district or districts holding it, each with its share of the place's population
    (``_district_by_place``); ``include_places=True`` adds to each district the places inside it, with the population
    of each inside the district."""
    try:
        con.execute("SELECT 1 FROM districts LIMIT 1")
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", "This index has no district maps.")]}
    kind = (kind or "legislative").strip().lower()
    kind = "congressional" if kind.startswith("cong") or kind in ("cd", "us", "house of representatives") else "legislative"
    maps = _rows(
        con,
        "SELECT DISTINCT map, first_year, last_year, source FROM districts WHERE kind = ? ORDER BY first_year DESC",
        (kind,),
    )
    # the election the map is chosen by: `election_year`, or the one that seated the Legislature sitting in `year`
    # (elected in November of an even year, sitting the two years after it)
    if election_year is not None:
        election = int(election_year)
    elif year is not None:
        election = int(year) - 1 if int(year) % 2 else int(year) - 2
    else:
        election = None
    if election is not None:
        maps = [m for m in maps if m["first_year"] <= election <= (m["last_year"] or 9999)]
    if not maps:
        held = _rows(con, "SELECT DISTINCT map, kind, first_year, last_year FROM districts ORDER BY first_year, kind DESC")
        asked = (
            f"the {election} election" if election_year is not None else f"the Legislature sitting in {year} (elected {election})"
        )
        return {"result": None, "coverage": {"maps": held, "election": election},
                "caveats": [caveat("not_found", f"No district map held covers {asked}.")]}  # fmt: skip
    m = maps[0]
    cols = "kind, district, name, population, figures, counties" + (", geometry" if geometry else "")
    where, params = ["map = ?", "kind = ?"], [m["map"], kind]
    if district is not None:
        where.append("district = ?")
        params.append(int(district))
    rows = _rows(con, f"SELECT {cols} FROM districts WHERE " + " AND ".join(where) + " ORDER BY district", params)
    if not rows:
        return {"result": None, "coverage": {"map": m["map"]},
                "caveats": [caveat("not_found", f"No {kind} district {district} on the {m['map']} map.")]}  # fmt: skip
    session = None
    if kind == "legislative":
        # the members elected in `election`, as of `year` when given (the last session with a roster), else in the
        # newest session elected under the map
        if election is None:
            bounds = (m["first_year"], (m["last_year"] or 9999) + 2)
        else:
            # election_year None: the election came from `year`, which is then given
            bounds = (election, int(cast(int, year)) if election_year is None else election + 2)
        session = con.execute(
            "SELECT session_slug FROM members WHERE year > ? AND year <= ? ORDER BY year DESC, session_slug LIMIT 1",
            bounds,
        ).fetchone()
    if place is not None:
        return _district_by_place(con, place, m, kind, election, session[0] if session else None)
    inside = _places_in(con, m["map"], kind) if include_places else {}
    for r in rows:
        if include_places:
            r["places"] = inside.get(r["district"], [])
        figures = json.loads(r["figures"]) if r["figures"] else {}
        # past statewide races (and the competitiveness measure built from them) are the old votes recounted inside the
        # new lines: kept apart, so they are never read as the results of the district that had the number then
        past = {k: v for k, v in figures.items() if re.search(r"_\d{4}_dem_pct$|^competitiveness_", k)}
        r["figures"] = {k: v for k, v in figures.items() if k not in past}
        r["figures"][f"recounted_on_{m['first_year']}_lines"] = past
        if not include_figures and all(
            v is None for v in [*(x for k, x in r["figures"].items() if not isinstance(x, dict)), *past.values()]
        ):  # opt-out: an earlier map's figure keys, all null, left out
            del r["figures"]
        r["counties"] = json.loads(r["counties"]) if r["counties"] else {}
        if geometry and r.get("geometry"):
            r["geometry"] = json.loads(r["geometry"])
        if session and district is not None:
            r["members"] = _rows(
                con, "SELECT id, chamber, name, party, home, role, note FROM members WHERE session_slug = ? AND district = ?"
                " ORDER BY chamber DESC, name", (session[0], r["district"]))  # fmt: skip
            member_ids = [x.pop("id") for x in r["members"]]
            # the roster note and partial_term as get_legislature gives them (a member who resigned, the one who took
            # the seat), worked out on copies so the other fields stay as the roster prints them
            calc = _member_partial([dict(x) for x in r["members"]])
            _partial_from_changes(calc, _legislature_changes(con, session[0]), member_ids)
            for x, c in zip(r["members"], calc, strict=True):
                if "partial_term" in c:
                    x["partial_term"] = c["partial_term"]
    if m["map"].startswith("tiger-"):  # an earlier map: the Census Bureau's outlines, no commission figures
        caveats = [
            caveat(
                "district_figures",
                "An earlier map, from the Census Bureau's TIGER/Line outlines: no commission figures. The counties, and "
                "each one's population inside the district, are the index's reading of the 2020 census block groups "
                "by their centre point: 2020 counts inside the old lines, not the district's population when drawn.",
            )
        ]
    else:
        caveats = [
            caveat(
                "district_figures",
                "The figures are the Independent Redistricting Commission's analysis of the map. Its past statewide "
                f"results and competitiveness (recounted_on_{m['first_year']}_lines) are earlier elections' votes "
                "recounted inside these boundaries, not the results of the district that had the same number then: for "
                "those, use get_election_results. The counties are the index's reading of the 2020 census block groups "
                "by their centre point.",
            )
        ]
    if include_places:
        caveats.append(caveat("district_figures", _PLACES_CAVEAT if inside else _NO_PLACES))
    if kind == "congressional" and election == m["first_year"] and _has_table(con, "election_results"):
        # a special election in a new map's first year fills a seat of the Congress elected on the map before: the
        # June 2012 special for District 8 (Gabrielle Giffords's seat) was held on the 2002 lines
        specials = con.execute(
            "SELECT DISTINCT district, election FROM election_results WHERE election_year = ? AND election LIKE '%Special%'"
            " AND office LIKE '%Congress%' AND district IS NOT NULL"
            + (" AND district = ?" if district is not None else "")
            + " ORDER BY district, election",
            (election, *([int(district)] if district is not None else [])),
        ).fetchall()
        before = con.execute(
            "SELECT map, MAX(last_year) FROM districts WHERE kind = ? AND last_year < ? GROUP BY map ORDER BY 2 DESC",
            (kind, m["first_year"]),
        ).fetchone()
        by_district: dict[int, list[str]] = {}
        for d, name in specials:
            by_district.setdefault(d, []).append(name)
        for d, races in by_district.items():
            races.sort(key=lambda x: "Primary" not in x)  # the special primary, then the special general
            caveats.append(
                caveat(
                    "district_figures",
                    f"The {' and '.join(races)} election{'s' if len(races) > 1 else ''} for District {d} filled the seat "
                    f"of the Congress elected in {m['first_year'] - 2}, on the earlier lines"
                    + (f" (the {before[0]} map: election_year={before[1]})" if before else "")
                    + f", not on this map, which the {m['first_year']} primary and general used.",
                )
            )
    coverage = {"map": m["map"], "elections": f"{m['first_year']}-{m['last_year']}", "source": m["source"],
                "election": election, "members_session": session[0] if session else None}  # fmt: skip
    return {"result": rows[0] if district is not None else rows, "coverage": coverage, "caveats": caveats}


_PLACES_CAVEAT = (
    "A place's population inside a district is the 2020 census block groups whose centre falls inside both the place "
    "and the district, each block group counted whole, so a place's split between districts is approximate. Places are "
    "the Census Bureau's 2020 cities, towns and census-designated places (CDPs, unincorporated communities); a city's "
    "limits may have moved since. A small place no block group's centre falls inside has no population here and is "
    "listed under the district holding its internal point."
)
_NO_PLACES = "This index holds no Census places; rebuild it with the 2020 place file (data/districts/places.jsonl)."
_PLACE_WORDS = re.compile(r"^(?:the\s+)?(?:city|town)\s+of\s+|,?\s+(?:az|ariz|arizona)\.?$", re.I)
_PLACE_KIND = re.compile(r"\s+(?:city|town|cdp)$", re.I)  # "Flagstaff city", as the Census names it; not "Sun City"


def _places_in(con: sqlite3.Connection, map_id: str, kind: str) -> dict[int, list[dict]]:
    """{district: the places inside it, largest first}: each place's population inside the district (by the block
    groups' centre points) and its share of the place's own, then the small places with no block group's centre whose
    internal point the district holds (population None)."""
    if not _has_table(con, "district_places"):
        return {}
    out: dict[int, list[dict]] = {}
    for r in _rows(
        con,
        "SELECT dp.district, p.name, p.kind, p.geoid, dp.population, p.population AS place_population FROM"
        " district_places dp JOIN places p ON p.geoid = dp.geoid WHERE dp.map = ? AND dp.kind = ?"
        " ORDER BY dp.district, dp.population DESC, p.name",
        (map_id, kind),
    ):
        pop, whole = r.pop("place_population"), r["population"]
        r["share_of_place_pct"] = round(100 * whole / pop, 1) if pop else None
        out.setdefault(r.pop("district"), []).append(r)
    for name, pkind, geoid, point in con.execute(
        "SELECT name, kind, geoid, point_districts FROM places WHERE block_groups = 0 ORDER BY name"
    ):
        for d in json.loads(point or "[]"):
            if d["map"] == map_id and d["kind"] == kind:
                out.setdefault(d["district"], []).append(
                    {"name": name, "kind": pkind, "geoid": geoid, "population": None, "share_of_place_pct": None}
                )
    return out


def _district_by_place(
    con: sqlite3.Connection, place: str, m: dict, kind: str, election: int | None, session: str | None
) -> dict:
    """The districts of map ``m`` holding a Census place: each with the place's population inside it (the 2020 block
    groups by centre point) and its share of the place's; a small place no block group's centre falls inside gets
    the district holding its internal point, without a population. Legislative districts carry the members of
    ``session`` (get_district's)."""
    coverage = {"map": m["map"], "elections": f"{m['first_year']}-{m['last_year']}", "source": m["source"],
                "election": election, "members_session": session}  # fmt: skip
    if not _has_table(con, "places"):
        return {"result": None, "coverage": coverage, "caveats": [caveat("not_found", _NO_PLACES)]}
    given = _PLACE_WORDS.sub("", str(place).strip())
    cols = "geoid, name, namelsad, kind, incorporated, population, block_groups, counties, point_districts, source"
    found, key = [], ""
    # the name as given ("Sun City", "Lake Havasu City"), then without a kind after it ("Flagstaff city"), then words
    for key in dict.fromkeys((fold(given), fold(_PLACE_KIND.sub("", given)))):
        found = _rows(con, f"SELECT {cols} FROM places WHERE name_key = ? ORDER BY incorporated DESC, population DESC", (key,))
        if found:
            break
    if not found and key:
        words = key.split()
        found = _rows(
            con,
            f"SELECT {cols} FROM places WHERE "
            + " AND ".join(["name_key LIKE ?"] * len(words))
            + " ORDER BY incorporated DESC, population DESC",
            [f"%{w}%" for w in words],
        )
    if not found:
        return {"result": None, "coverage": coverage, "caveats": [
            caveat("not_found", f"No Census place (city, town or CDP) is named {place!r}.")]}  # fmt: skip
    if len(found) > 1:
        return {
            "result": {"places": [{k: p[k] for k in ("name", "namelsad", "kind", "population")} for p in found[:50]]},
            "coverage": coverage,
            "caveats": [caveat("ambiguous", f"{len(found)} places match {place!r}: give the full name.")],
        }
    p = found[0]
    coverage["place_source"] = p.pop("source")
    point = [d for d in json.loads(p.pop("point_districts") or "[]") if d["map"] == m["map"] and d["kind"] == kind]
    p["counties"] = json.loads(p["counties"] or "[]")
    p["incorporated"] = bool(p["incorporated"])
    rows = _rows(
        con,
        "SELECT district, population, block_groups FROM district_places WHERE map = ? AND kind = ? AND geoid = ?"
        " ORDER BY population DESC, district",
        (m["map"], kind, p["geoid"]),
    )
    for r in rows:
        r["share_pct"] = round(100 * r["population"] / p["population"], 1) if p["population"] else None
    caveats = [caveat("district_figures", _PLACES_CAVEAT)]
    if not rows:
        rows = [{"district": d["district"], "population": None, "block_groups": 0, "share_pct": None} for d in point]
        caveats.append(
            caveat(
                "district_figures",
                f"No 2020 census block group's centre falls inside {p['name']}, so its population and any split "
                "between districts are not known here: the district given is the one holding the Census Bureau's "
                "internal point of the place. A small place near a district line may reach into another.",
            )
        )
    if kind == "legislative" and session:
        for r in rows:
            r["members"] = _rows(
                con, "SELECT chamber, name, party, role, note FROM members WHERE session_slug = ? AND district = ?"
                " ORDER BY chamber DESC, name", (session, r["district"]))  # fmt: skip
    return {"result": {"place": p, "districts": rows}, "coverage": coverage, "caveats": caveats}


_PARTS_CACHE: dict[tuple, dict] = {}
_LACKING_CACHE: dict[tuple, list] = {}


def _as_of_words(as_of: str | None) -> str:
    """ "2026-11-12T09:06:28-07:00" as a sentence says it: "2026-11-12 09:06, Arizona time"."""
    m = re.match(r"(\d{4}-\d\d-\d\d)[T ](\d\d:\d\d)", as_of or "")
    return f"{m[1]} {m[2]}, Arizona time" if m else "the time the rows give"


def _attribution_caveats(rows: list[dict]) -> list[dict]:
    """A source whose terms ask to be named: civicAPI's unofficial counts (azlex_tools.elections.civicapi_results)."""
    n = sum(1 for r in rows if r.get("read") == "civicAPI")
    if not n:
        return []
    return [
        caveat(
            "attribution_required",
            f"{n} rows are civicAPI's count (civicapi.org, each row's source_url): free to use, but civicAPI asks to "
            "be named or linked wherever its data appears. Credit civicAPI when quoting these figures.",
        )
    ]


def _unofficial_caveat(n: int, of: int, what: str, elections: set, rows: list[dict]) -> dict:
    """The caveat every answer holding an unofficial count carries: which election, as of when, and what it is not."""
    stamps = sorted({r["as_of"] for r in rows if r.get("as_of")})
    civic = any(r.get("read") == "civicAPI" for r in rows)
    site = (
        "the Secretary of State's results export (the file its results site links)"
        if any(r.get("read") == "results export" for r in rows)
        else "the Secretary of State's results site"
    )
    where = site + (" and civicAPI (civicapi.org), race by race" if civic else "")
    return caveat(
        "unofficial_results",
        f"{n} of {of} {what} are an unofficial count ({', '.join(sorted(elections))}) from {where} "
        f"as of {_as_of_words(stamps[-1] if stamps else None)}: not the official canvass. Ballots were "
        "still being counted, so the figures will change and a close race can turn; no winner or result is marked "
        "until the canvass, which replaces these figures. A figure quoted from it should say it is unofficial and as "
        "of when.",
    )


# the districts each districted office had, by election year: the House of Representatives' seats Arizona held
# (4 from 1972, 5 from 1982, 6 from 1992, 8 from 2002, 9 from 2012) and the Legislature's 30 districts (since 1972,
# each electing both chambers at every general and primary)
_DISTRICTED = ("U.S. Representative in Congress", "State Senator", "State Representative")


def _districts_in(office: str, year: int) -> int:
    if office != "U.S. Representative in Congress":
        return 30
    return 4 if year < 1982 else 5 if year < 1992 else 6 if year < 2002 else 8 if year < 2012 else 9


def _districts_lacking(con: sqlite3.Connection) -> list[tuple[int, str, str, int]]:
    """Each district race of a general or a primary (not a special) the index holds rows of the election but none of the
    race: (election year, election, office, district). A district elects at each such election, so the race was held;
    a gap is a page the readings did not settle (1974's general: House district 4), not a race not run."""
    key = _file_key(con)
    if key is not None and key in _LACKING_CACHE:
        return _LACKING_CACHE[key]
    held: dict[tuple[int, str], dict[str, set[int]]] = {}
    try:
        found = con.execute("SELECT DISTINCT election_year, election, office, district FROM election_results").fetchall()
    except sqlite3.OperationalError:  # an index built before the election year was kept: nothing to say
        found = []
    for y, e, o, d in found:
        if not (e.endswith((" General", " Primary")) and "Special" not in e) or y < 1972:
            continue
        races = held.setdefault((y, e), {})
        if o in _DISTRICTED and d is not None:
            races.setdefault(o, set()).add(int(d))
    out = []
    for (y, e), races in sorted(held.items()):
        for o in _DISTRICTED:
            if o == "U.S. Representative in Congress" or races:  # an election read at all reads its districts
                for d in range(1, _districts_in(o, y) + 1):
                    if d not in races.get(o, set()):
                        out.append((y, e, o, d))
    if key is not None:
        _LACKING_CACHE[key] = out
    return out


def _lacking_asked(
    con: sqlite3.Connection, year, office, district, election, election_exact, year_from, year_to, office_group
) -> list[str]:
    """The lacking district races (``_districts_lacking``) a query asked for, as "1974 General, U.S. Representative in
    Congress, district 4"."""
    groups = {"legislature": ("State Senator", "State Representative"), "congress": ("U.S. Representative in Congress",)}
    wanted = groups.get(str(office_group or "").strip().lower())
    out = []
    for y, e, o, d in _districts_lacking(con):
        if year is not None and int(year) != y:
            continue
        if (year_from is not None and y < int(year_from)) or (year_to is not None and y > int(year_to)):
            continue
        if office and office.strip().lower() not in o.lower():
            continue
        if office_group and (wanted is None or o not in wanted):
            continue
        if district is not None and int(district) != d:
            continue
        if election and (e.lower() != election.strip().lower() if election_exact else election.strip().lower() not in e.lower()):
            continue
        out.append(f"{e}, {o}, district {d}")
    return out


def _lacking_caveat(lacking: list[str]) -> dict:
    shown = "; ".join(lacking[:12]) + ("; and more" if len(lacking) > 12 else "")
    return caveat(
        "parser_recall",
        f"The index holds no candidates for these district races, which were held: {shown}. Every district elects "
        "at each general and primary, so the race was on the ballot, but the canvass page was not read well enough to "
        "list its candidates. It is a gap in the index, not a race that was not run: check the canvass before saying "
        "who ran or who won.",
    )


def _election_parts(con: sqlite3.Connection) -> dict[str, dict]:
    """Each election's races read, and for a general or a primary how many of the 30 legislative districts each
    chamber has (every district elects both chambers each election since 1972): ``complete`` is both all 30, else
    False, and says nothing of the statewide races; None for another kind (a special, a recall, a presidential preference, a recount). An election held only
    as an unofficial count says so (``status``, ``as_of``); one with rows settled by a looser check than two readings
    laid out alike (``_looser_read``) counts them (``read_loosely``)."""
    key = _file_key(con)
    if key is not None and key in _PARTS_CACHE:
        return _PARTS_CACHE[key]
    out: dict[str, dict] = {}
    cols = {r[1] for r in con.execute("PRAGMA table_info(election_results)")}
    unofficial = "status" in cols
    for e, races, sen, house, status, as_of, loose in con.execute(
        "SELECT election, COUNT(DISTINCT office || '|' || COALESCE(district, '')),"
        " COUNT(DISTINCT CASE WHEN office = 'State Senator' THEN district END),"
        " COUNT(DISTINCT CASE WHEN office = 'State Representative' THEN district END), "
        + ("MAX(status), MAX(as_of)" if unofficial else "NULL, NULL")
        + (
            ", SUM(CASE WHEN (read LIKE '%-loose' OR read LIKE '%-slip' OR read LIKE '%-slip-witnessed')"
            " AND counties LIKE '%,%' THEN 1 ELSE 0 END)"
            if "read" in cols
            else ", 0"
        )
        + " FROM election_results GROUP BY election"
    ):
        regular = e.endswith((" General", " Primary")) and "Special" not in e
        out[e] = {
            "races": races,
            "legislative_districts": {"State Senator": sen, "State Representative": house},
            "complete": (sen == 30 and house == 30) if regular else None,
        }
        if status:  # a count not yet canvassed (the canvass replaces every row of it)
            out[e].update(status=status, as_of=as_of)
        if loose:
            out[e]["read_loosely"] = loose
    for y, e, o, d in _districts_lacking(con):
        if e in out:
            out[e].setdefault("districts_lacking", []).append(f"{o}, district {d}")
    for p in out.values():
        if p["complete"] is not None:
            p["complete_covers"] = (
                "the 30 legislative districts' Senate and House races only: not the U.S. House races (any district "
                "race the index lacks is in districts_lacking) nor the statewide races"
            )
    if key is not None:
        _PARTS_CACHE[key] = out
    return out


# the canvass mend's looser paths for a scanned row (1974-1996, and some 2012-2024 PDF pages) (azlex_tools/elections/canvass_results.py ``mend``), by
# the ending of the row's ``read`` label: the kind and the row's ``read_note``
_LOOSER_READS = {
    "-slip-witnessed": (
        "witnessed",
        "settled by a looser check than two readings laid out alike: two readings both sum to the same total and "
        "differ in one or two counties by a digit, and a third reading has this one's figures there; a county's "
        "figure may be off by a digit",
    ),
    "-slip": (
        "slip",
        "settled by a looser check than two readings laid out alike: this reading's counties sum to its total, and "
        "another reading with the same total, its counties not summing, differs in one or two counties by a digit; "
        "a county's figure may be off by a digit",
    ),
    "-loose": (
        "loose",
        "settled by a looser check than two readings laid out alike: one reading's counties sum to its total, and "
        "another reading's text has the same figures but not which county each is under; a figure may be under "
        "the wrong county",
    ),
}


def _looser_read(read: str | None) -> tuple[str, str] | None:
    """The kind of looser check (``_LOOSER_READS``) a row's ``read`` label names, and its note; None for another."""
    for end, kind in _LOOSER_READS.items():
        if read and read.endswith(end):
            return kind
    return None


def _looser_caveat(rows: list[dict]) -> dict | None:
    """The ``ocr_text`` caveat for rows settled by a looser check, counted by kind; None when there are none."""
    kinds = [
        k[0]
        for r in rows
        if (k := _looser_read(r.get("read"))) and isinstance(r.get("counties"), dict) and len(r["counties"]) > 1
    ]
    if not kinds:
        return None
    n, slip, witnessed, loose = len(kinds), kinds.count("slip"), kinds.count("witnessed"), kinds.count("loose")
    parts = []
    if slip or witnessed:
        sw = slip + witnessed
        parts.append(
            f"{sw} {'is a reading whose counties sum to its total' if sw == 1 else 'are readings whose counties sum to their totals'}"
            ", accepted where another reading with the same total differs in one or two counties by a digit"
            + (f" ({witnessed} of them where both readings sum and a third reading has this one's figures)" if witnessed else "")
            + ", so a county's figure may be off by a digit"
        )
    if loose:
        parts.append(
            f"{loose} {'is' if loose == 1 else 'are each'} one reading's table borne out by another reading's text, which "
            "has the same figures but not which county each is under, so a figure may be under the wrong county"
        )
    return caveat(
        "ocr_text",
        f"{n} of these candidates' rows {'was' if n == 1 else 'were'} settled from a scanned canvass by a looser check "
        "than two readings laid out alike (a note on each such row says which): "
        + "; ".join(parts)
        + ". Each such row's total is borne out by two readings and its counties sum to it, so the total, and a "
        "winner marked from it, stand. Check the canvass scan before quoting a county's figure.",
    )


def _race_gaps(con: sqlite3.Connection, year, office, election, year_from, year_to, candidate, district) -> str:
    """The races the index knows were held and holds no rows of (``election_race_gaps``) that a query finding no rows
    asked for, as sentences to add to its caveat; "" for none, a query by candidate or district, or an older index."""
    if candidate or district is not None:
        return ""
    try:
        gaps = con.execute("SELECT election_year, election, office, note FROM election_race_gaps").fetchall()
    except sqlite3.OperationalError:
        return ""
    hits = [
        n
        for y, e, o, n in gaps
        if (year is None or int(year) == y)
        and (year_from is None or y >= int(year_from))
        and (year_to is None or y <= int(year_to))
        and (not office or office.strip().lower() in o.lower())
        and (not election or election.strip().lower() in e.lower())
    ]
    return "".join(f" {n}" for n in hits) if office or election or year is not None else ""


def get_election_results(
    con: sqlite3.Connection,
    year: int | None = None,
    office: str | None = None,
    district: int | None = None,
    candidate: str | None = None,
    election: str | None = None,
    person_id: str | None = None,
    offset: int = 0,
    election_exact: bool = False,
    year_from: int | None = None,
    year_to: int | None = None,
    office_group: str | None = None,
    include_coverage: bool = True,
) -> dict:
    """Every race's votes, candidate by candidate, from the official statewide canvasses (generals from 1974, primaries from 1992; an election not
    yet canvassed is the Secretary of State's unofficial count, `status` "unofficial" with `as_of`, no winner marked
    and no county figures): by the election's
    year, the office ("State Senator", "Governor"; a word of it matches), the district, a candidate's name (a word of
    it), or the election ("primary", "general"). Each row has the candidate's party, votes, the counties' figures,
    whether they were checked (the counties sum to the total), the winner mark and its source (`winner_by`) and, for a
    legislative candidate, the roster member (`member_id`) and the person (`person_id`, for get_person; also on a
    congressional or statewide race run under a legislator's full name). `race_winner_marked` says whether the race
    has any winner marked, so a row with `winner` false there lost; `race_note`, on the rows of a general left with no
    winner where the index knows why, says so in plain words (no one won it; or a candidate's row could not be read,
    the next term's holder not among the rows), and the top candidate read is then not the winner; `coverage.election_parts` says per election how
    many races were read and whether every legislative district's races were (`complete`: the 30 districts' Senate and
    House races only, not the U.S. House or statewide races, as `complete_covers` says; `districts_lacking` names each
    district race of the election, U.S. House or legislative, the index holds no candidates for, and a query asking
    for one is told so; a statewide race the index knows it lacks is named where a query for it finds no rows), and
    `read_loosely` how many
    rows were settled by a looser check, where any were; a scanned row so settled (1974-1996, and some 2012-2024 PDF pages) has `read_note` saying how
    (a county's figure may be a digit off, or under the wrong county; the total stands); `seats` the seats the race fills (a primary: each
    party's nominees), null where the canvass does not say (the Corporation Commission most years). `person_id` as a
    filter lists every race a person ran in. Opt-in narrowing, so the caveats speak of the rows asked for:
    `election_exact` matches `election` as a whole name ("2025 Special", not also "2025 Special Primary"), `year_from`
    and `year_to` bound the election year, and `office_group` "legislature" (State Senator, State Representative) or
    "congress" (U.S. Representative, U.S. Senator) takes those offices only."""
    try:
        con.execute("SELECT 1 FROM election_results LIMIT 1")
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", "This index has no election results.")]}
    where, params = [], []
    if year is not None:
        where.append("r.election_year = ?")
        params.append(int(year))
    if office:
        where.append("r.office LIKE ?")
        params.append(f"%{office.strip()}%")
    if district is not None:
        where.append("r.district = ?")
        params.append(int(district))
    if candidate:
        for w in candidate.split():
            where.append("r.candidate LIKE ?")
            params.append(f"%{w}%")
    if election:
        if election_exact:
            where.append("lower(r.election) = lower(?)")
            params.append(election.strip())
        else:
            where.append("r.election LIKE ?")
            params.append(f"%{election.strip()}%")
    if year_from is not None:
        where.append("r.election_year >= ?")
        params.append(int(year_from))
    if year_to is not None:
        where.append("r.election_year <= ?")
        params.append(int(year_to))
    if office_group:
        groups = {"legislature": ("State Senator", "State Representative"), "congress": ("U.S. Representative%", "U.S. Senator%")}
        g = groups.get(str(office_group).strip().lower())
        if g is None:
            return {"result": None, "coverage": {}, "caveats": [caveat(
                "not_found", f"office_group is 'legislature' or 'congress', not {office_group!r}.")]}  # fmt: skip
        where.append("(" + " OR ".join("r.office LIKE ?" for _ in g) + ")")
        params += list(g)
    if person_id:
        # every race a person ran in: through their roster entries, and a non-legislative race under their full name
        where.append("p.key = ?")
        params.append(str(person_id).strip())
    cols = {r[1] for r in con.execute("PRAGMA table_info(election_results)")}
    rows = _rows(
        con,
        "SELECT r.election, r.election_year, r.office, r.district, r.party, "
        + _party_code(con, "election_results", "r")
        + " AS party_code, r.candidate, r.write_in, r.winner, r.votes,"
        " r.counties, r.checked, r.checks, r.page, r.read, r.source_url, r.member_id, m.name AS member_name,"
        " p.key AS person_id, "
        + ("r.candidate_printed, " if "candidate_printed" in cols else "")
        + ("r.status, r.as_of, " if "status" in cols else "NULL AS status, NULL AS as_of, ")
        + ("r.winner_by" if "winner_by" in cols else "NULL AS winner_by")
        + (", r.race_note" if "race_note" in cols else ", NULL AS race_note")
        + ", EXISTS (SELECT 1 FROM election_results w WHERE w.election_year = r.election_year AND w.election = r.election AND w.office = r.office"
        " AND w.district IS r.district AND w.winner = 1) AS race_winner_marked"
        + " FROM election_results r LEFT JOIN members m ON m.id = r.member_id"
        + (
            " LEFT JOIN persons p ON p.id = r.person_id"
            if "person_id" in cols
            else " LEFT JOIN person_members pm ON pm.member_id = r.member_id LEFT JOIN persons p ON p.id = pm.person_id"
        )
        + " WHERE "
        + " AND ".join([*where, _not_doubled("r")])
        + " ORDER BY r.election_year, r.election, r.office, r.district, r.votes DESC, r.id LIMIT 500 OFFSET ?",
        [*params, max(0, int(offset or 0))],
    )
    held: dict[str, list[str]] = {}
    for y, e in con.execute("SELECT DISTINCT election_year, election FROM election_results ORDER BY election_year, election"):
        held.setdefault(str(y), []).append(e)
    parts = _election_parts(con)
    coverage = {"elections": held, "election_parts": parts}
    if not include_coverage:  # opt-out: the elections of the rows returned only, not every one held
        mine = {(r["election_year"], r["election"]) for r in rows}
        coverage = {
            "elections": {
                y: [e for e in es if (int(y), e) in mine] for y, es in held.items() if any((int(y), e) in mine for e in es)
            },
            "election_parts": {e: p for e, p in parts.items() if e in {x for _, x in mine}},
            "trimmed": "the elections of the rows returned only",
        }
    # the district races asked for that the index lacks, worked out before the names below are reused; none for a
    # candidate's races (a race the index lacks says nothing of them)
    lacking = (
        []
        if candidate or person_id
        else _lacking_asked(con, year, office, district, election, election_exact, year_from, year_to, office_group)
    )

    if not rows:
        span = f"{min(held)}-{max(held)}" if held else "none"
        # the years held of the elections asked for ("primary": the primaries' years), against the years asked
        kind = (election or "").strip().lower()
        of_kind = [int(y) for y, es in held.items() if any(
            (e.lower() == kind) if election_exact else (kind in e.lower()) for e in es)]  # fmt: skip
        outside = not_covered(
            of_kind, f"{election.strip()} results" if election else "election results",
            [int(year)] if year is not None else None, year_from, year_to,
        )  # fmt: skip
        return {
            "result": None,
            "coverage": coverage,
            "caveats": [
                caveat(
                    "not_found",
                    (outside + " " if outside else "")
                    + f"No candidates match. Results are read from the Secretary of State's statewide canvasses ({span}; "
                    "the coverage lists each election held); an office matches by a word of its name as the "
                    "canvass prints it." + _race_gaps(con, year, office, election, year_from, year_to, candidate, district),
                ),
                *([_lacking_caveat(lacking)] if lacking else []),
            ],
        }
    for r in rows:
        r["counties"] = json.loads(r["counties"]) if r["counties"] else {}
        for f in ("write_in", "winner", "checked", "race_winner_marked"):
            r[f] = bool(r[f])
        r["seats"] = _race_seats(r["office"])
        if r["race_note"] is None:  # only a general left with no winner says why
            del r["race_note"]
        r["status"] = r["status"] or "official"
        if r["status"] == "official":
            del r["as_of"]
        # only on a row settled by a looser check, and in a race spanning counties: one county's figure is the total,
        # which two readings bear out, so nothing in a one-county row is in doubt
        if (looser := _looser_read(r["read"])) and len(r["counties"]) > 1:
            r["read_note"] = looser[1]
    caveats = []
    counting = [r for r in rows if r["status"] == "unofficial"]
    if counting:
        caveats.append(_unofficial_caveat(len(counting), len(rows), "candidates", {r["election"] for r in counting}, counting))
        caveats += _attribution_caveats(counting)
    partial = sorted({r["election"] for r in rows if parts.get(r["election"], {}).get("complete") is False})
    if partial:
        caveats.append(
            caveat(
                "parser_recall",
                "Read in part: "
                + "; ".join(
                    f"{e} ({parts[e]['legislative_districts']['State Senator']} of 30 Senate and "
                    f"{parts[e]['legislative_districts']['State Representative']} of 30 House districts, {parts[e]['races']} races)"
                    for e in partial
                )
                + ". A race not listed may have been held; the coverage's election parts give each election's count.",
            )
        )
    unchecked = [r for r in rows if not r["checked"] and r["status"] == "official"]
    if unchecked:
        caveats.append(
            caveat(
                "ocr_text",
                f"{len(unchecked)} of {len(rows)} candidates' figures are not checked: their counties do not sum to the "
                "total (each candidate's checks say how). Most are read from a scanned canvass by OCR; check the page before relying "
                "on them.",
            )
        )
    one_reading = [r for r in rows if r["checked"] and r["read"] == "ocr"]
    if one_reading:
        caveats.append(
            caveat(
                "ocr_text",
                f"{len(one_reading)} checked candidates are read from a scanned canvass by OCR alone (read as 'ocr'): "
                "their counties sum to the total, which bears out the digits but not which county each figure is "
                "under. Rely on the total; check the page before quoting a county's figure.",
            )
        )
    # a race read from a scanned page by OCR alone can lack a candidate as well as misread one: the OCR loses a line
    # it cannot read whole (2018's primary, page 6: three of State Senator district 14's five candidates, its winner
    # among them), and nothing else on the page says so
    ocr_races = sorted(
        {(r["election"], r["office"], r["district"]) for r in rows if r["read"] == "ocr" and r["status"] == "official"},
        key=lambda k: (k[0], k[1], k[2] or 0),
    )
    if ocr_races:
        named = [f"{e}, {o}" + (f", district {d}" if d is not None else "") for e, o, d in ocr_races]
        shown = "; ".join(named[:8]) + ("; and more" if len(named) > 8 else "")
        caveats.append(
            caveat(
                "ocr_text",
                f"Candidates may be missing from these races, read from a scanned canvass by OCR alone: {shown}. "
                "The OCR can lose a candidate's whole line, and no check on the page shows it. Check the canvass page "
                "before saying who ran or who won.",
            )
        )
    if looser_caveat := _looser_caveat(rows):
        caveats.append(looser_caveat)
    filled = [r for r in rows if r["winner"] and r["winner_by"] not in (None, "canvass")]
    if filled:
        caveats.append(
            caveat(
                "winner_inferred",
                f"{len(filled)} winners are not marked in the canvass as read, and are filled from other evidence "
                "(each one's winner basis says which): 'roster', on the roster of the Legislature the election seated; 'general', the "
                "party's candidate in that year's general; 'votes', the top candidate of a one-seat race whose "
                "figures all check (for President, the state's plurality, which takes its electoral votes); 'votes "
                "and officials', a Corporation Commission race's top candidates, one for each seat, each on the "
                "officials list of the next term. A general's top candidate who is not the next term's holder (on the "
                "officials list, or the roster of the district) is left unmarked: that race's winner is not read.",
            )
        )
    unread = {
        (r["election"], r["office"], r["district"]): r["race_note"]
        for r in rows
        if r.get("race_note") and r["status"] == "official"
    }
    noted = {(e, o) for (_, e, o) in _RACE_NOTES}
    for (election, office, district), text in unread.items():
        if (election, office) not in noted:
            where = f"{election}, {office}" + (f", district {district}" if district is not None else "")
            caveats.append(caveat("parser_recall", f"{where}: {text}"))
    for (ey, election, office), text in _RACE_NOTES.items():
        if any(r["election_year"] == ey and r["election"] == election and r["office"] == office for r in rows):
            caveats.append(caveat("parser_recall", text))
    if lacking:
        caveats.append(_lacking_caveat(lacking))
    if len(rows) == 500:
        caveats.append(caveat("truncated", f"500 candidates listed from {int(offset or 0)}; narrow by year, office or "
                              f"district, or pass offset={int(offset or 0) + 500} for the next."))  # fmt: skip
    return {"result": {"candidates": rows, "count": len(rows)}, "coverage": coverage, "caveats": caveats}


# a race whose rows as read cannot say who won, and what followed it, in plain words
_RACE_NOTES = {
    (1974, "1974 General", "Attorney General"): (
        "1974 General, Attorney General: the canvass also prints the Republican candidate, N. Warner Lee "
        "(canvass1974ge.pdf page 2). The readers of the scan disagree on his total, so his row is not entered: Bruce "
        "Babbitt's is the only row, and the race was contested."
    ),
    # Bart Fleming's row is entered since two vision-model readings agree on it (2026-12-07); before, neither row was,
    # and the race was named among the races with no rows
    (1974, "1974 General", "State Treasurer"): (
        "1974 General, State Treasurer: the canvass also prints the Democratic candidate, Herbert J. Vogt "
        "(canvass1974ge.pdf page 2). The readers of the scan disagree on his figures, so his row is not entered: Bart "
        "Fleming's is the only row, and the race was contested. Both readings give Fleming the larger total."
    ),
    (1990, "1990 General", "Governor"): (
        "1990 General, Governor: no candidate won the majority the Constitution then required. The canvass notes a "
        "runoff to be held under it and Laws 1990, 5th Special Session, chapter 1, which set it for February 26, "
        "1991; Fife Symington won the runoff (the officials list has him Governor in 1991). This index does not hold "
        "the runoff's votes, and the general has no winner."
    ),
    (1990, "1990 General", "Superintendent of Public Instruction"): (
        "1990 General, Superintendent of Public Instruction: the scanned canvass has a highlighter mark over the "
        "Democratic candidate's name (C. Diane Bishop won, as the officials list has her in 1991), so that row is not "
        "entered: only Bob Miller's is, and he lost. The page's State Treasurer and State Mine Inspector names are "
        "under the same marks, and those races are not entered at all."
    ),
}


def get_bill_versions(
    con: sqlite3.Connection,
    bill: str | None = None,
    year_or_slug: str | int | None = None,
    section: str | None = None,
    limit: int = 200,
) -> dict:
    """Every version of a bill azleg.gov posted (introduced, House, Senate or conference engrossed), as the Wayback
    Machine holds them, in the order the bill passed the chambers (a Senate measure's Senate engrossed version
    before its House engrossed one): by bill, session or year, or by an A.R.S. section a version's act head names
    (the bills that proposed to change it, enacted or not). Each version has its reference title, the act head, the
    sections it names, its Wayback capture and, where the session enacted the bill, the act (`act_id`, for get_act).
    `title` is the version's own (an engrossed version's where its PDF prints one under the label, 2020 on; the HTML
    and older engrossed PDFs print none); `bill_title` the bill's reference title from any of its versions."""
    try:
        con.execute("SELECT 1 FROM bill_versions LIMIT 1")
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", "This index has no bill versions.")]}
    where, params = [], []
    if bill:
        where.append("v.bill = ?")
        params.append(_bill_param(bill))
    if year_or_slug is not None:
        s = str(year_or_slug)
        where.append("v.year = ?" if s.isdigit() else "v.session_slug = ?")
        params.append(int(s) if s.isdigit() else s)
    sec = None
    if section:
        sec = normalize_section(section)
        if not sec:
            return {"result": None, "coverage": {}, "caveats": [caveat("not_found", f"Not a section: {section!r}.")]}
        where.append("v.id IN (SELECT version_id FROM bill_version_sections WHERE section = ?)")
        params.append(sec)
    if not where:
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", "Give a bill, a session or a section.")]}
    limit = _limit(limit, 200, 500)
    rows = _rows(
        con,
        "SELECT v.session_slug, v.year, v.bill, v.version, v.version_name, v.label, v.title, v.act_head,"
        " v.sections_cited, v.chars, v.url, v.wayback_url, v.timestamp, v.act_id, a.chapter AS act_chapter"
        " FROM bill_versions v LEFT JOIN acts a ON a.id = v.act_id WHERE "
        + " AND ".join(where)
        # the order the bill passed the chambers: a Senate measure's Senate engrossed version before its House one
        # (the versions carry no date of their own; the Wayback capture time is not when the version was printed)
        + " ORDER BY v.year, v.session_slug, v.bill, CASE v.version WHEN 'p' THEN 0"
        " WHEN 'h' THEN CASE WHEN v.bill LIKE 'S%' THEN 2 ELSE 1 END"
        " WHEN 's' THEN CASE WHEN v.bill LIKE 'S%' THEN 1 ELSE 2 END"
        " WHEN 'c' THEN 3 ELSE 4 END, v.timestamp LIMIT ?",
        [*params, limit + 1],
    )
    # every answer says which sessions are collected: an empty one is usually a session not captured yet
    held = {slug: (year, n) for slug, year, n in con.execute(
        "SELECT session_slug, year, COUNT(*) FROM bill_versions GROUP BY session_slug, year ORDER BY year, session_slug")}  # fmt: skip
    coverage = {"bill_versions_by_session": {slug: n for slug, (_, n) in held.items()}}
    if not rows:
        asked = str(year_or_slug) if year_or_slug is not None else None
        missing = asked and not any(asked in (slug, str(y)) for slug, (y, _) in held.items())
        why = (
            f"No versions of {asked} are collected yet" if missing
            else "No bill versions match"
        )  # fmt: skip
        return {
            "result": None,
            "coverage": coverage,
            "caveats": [
                caveat(
                    "not_found",
                    f"{why}. Versions come from the Wayback Machine's captures of azleg.gov's legtext folders, collected"
                    f" so far for {len(held)} sessions (listed in coverage): an empty answer usually means a session not"
                    " collected, not that no bill was filed or none proposed the change.",
                )
            ],
        }
    caveats = [
        caveat(
            "captured_only",
            "Versions are those the Wayback Machine captured: a bill's other versions, and other bills, may be missing. "
            "sections_cited are read from the act head, which names the sections a version amends, adds or repeals.",
        )
    ]
    if len(rows) > limit:
        rows = rows[:limit]
        caveats.append(caveat("truncated", f"{limit} versions listed; narrow by bill or session."))
    # an engrossed version prints no reference title: the bill's, from its other versions in the session
    titles = {}
    for slug, b in {(r["session_slug"], r["bill"]) for r in rows}:
        t = con.execute(
            "SELECT title FROM bill_versions WHERE session_slug = ? AND bill = ? AND title IS NOT NULL"
            " ORDER BY CASE version WHEN 'p' THEN 0 ELSE 1 END, timestamp LIMIT 1",
            (slug, b),
        ).fetchone()
        titles[(slug, b)] = t[0] if t else None
    for r in rows:
        r["sections_cited"] = json.loads(r["sections_cited"]) if r["sections_cited"] else []
        r["bill_title"] = titles[(r["session_slug"], r["bill"])]
    return {"result": {"section": sec, "versions": rows, "count": len(rows)}, "coverage": coverage, "caveats": caveats}


_BILL = re.compile(r"([HS])([A-Z]+?)(\d+)$")
_BILL_KIND_ORDER = {"B": 0, "CR": 1, "JR": 2, "R": 3, "CM": 4, "JM": 5, "M": 6}


def _bill_key(bill: str) -> tuple:
    m = _BILL.match(bill)
    return (m.group(1), _BILL_KIND_ORDER.get(m.group(2), 9), int(m.group(3))) if m else ("Z", 9, 0)


def _table(con: sqlite3.Connection, name: str) -> bool:
    return bool(con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone())


# words a session law's subject prints in capitals that stay so in a short title (agencies, programs, roman numerals)
_KEEP_CAPS = frozenset(
    "ARS A.R.S. U.S. U.S.C. AHCCCS ADOT ADEQ DES DPS DUI JLBC JCCR ASRS CPS PSPRS EORP CORP GADA WIFA ASU UA NAU "
    "II III IV VI VII VIII IX XI XII".split()
)


def _short_title_case(subject: str) -> str:
    """An act's printed subject ("TRANSACTION PRIVILEGE TAX; EXEMPTIONS") in the lower case of azleg.gov's short titles
    ("transaction privilege tax; exemptions"), keeping the capitals of a few abbreviations. A subject already in mixed
    case is left alone."""
    if subject != subject.upper():
        return subject
    return " ".join(w if w.strip(",;:()") in _KEEP_CAPS else w.lower() for w in subject.split(" "))


def get_bills(
    con: sqlite3.Connection,
    year_or_slug,
    limit: int = 500,
    offset: int = 0,
    outcome: str | None = None,
    sponsor: str | None = None,
    counts_only: bool = False,
    flag: str | None = None,
    bill_files: bool = False,
) -> dict:
    """Every bill, resolution and memorial of a session (or a year's sessions), one row each, House then Senate, bills
    before resolutions: its reference title, prime sponsor, outcome (`enacted` with the act's `act_id` and `chapter`,
    `filed` for a resolution or memorial transmitted to the Secretary of State, `vetoed` when the Governor vetoed it
    whole, else none known), and whether the index holds its versions, floor votes or a fiscal note. A measure is listed
    when any source names it: sponsors, bill versions, acts, vetoes, floor votes, fiscal notes. ``outcome`` and
    ``sponsor`` narrow the rows, and ``counts_only`` gives the counts by outcome and by prime sponsor without them.
    ``bill_files`` (opt-in) adds Arizona Memory's bill files of 1969-1996: each row's ``bill_file`` (or null), a row
    for each measure only a file names, and a title or prime sponsor from the file where no other source gives one."""
    where, params = _years_where("x", year_or_slug)
    if not where:
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", "Give a year or a session slug.")]}
    w = " AND ".join(where)
    bills: dict[tuple[str, str], dict] = {}

    def row(slug, year, bill):
        b = _bill_param(bill)
        if not b or not _BILL.match(b):
            return None
        return bills.setdefault((slug, b), {
            "session_slug": slug, "year": year, "bill": b, "chamber": "house" if b[0] == "H" else "senate",
            "title": None, "title_source": None, "prime_sponsor": None, "outcome": None, "act_id": None,
            "chapter": None, "line_item_veto": False, "has_versions": False, "has_floor_votes": False,
            "has_fiscal_note": False,
        })  # fmt: skip

    if _table(con, "bill_versions"):
        for slug, year, bill, title in con.execute(
            f"SELECT x.session_slug, x.year, x.bill, x.title FROM bill_versions x WHERE {w}"
            " ORDER BY CASE x.version WHEN 'p' THEN 0 ELSE 1 END, x.timestamp",
            params,
        ):
            if r := row(slug, year, bill):
                r["has_versions"] = True
                if title and not r["title"]:
                    r["title"], r["title_source"] = title, "bill_versions"
    if _table(con, "sponsors"):
        for slug, year, bill, role, name, member, title, vetoed, chamber in con.execute(
            f"SELECT x.session_slug, x.year, x.measure, x.role, x.name, x.member_id, x.title, x.vetoed, x.chamber FROM sponsors x"
            f" WHERE {w} ORDER BY CASE x.role WHEN 'prime' THEN 0 WHEN 'sponsor' THEN 1 ELSE 2 END, x.id",
            params,
        ):
            r = row(slug, year, bill)
            if not r:
                continue
            # the prime sponsor is a member of the bill's own chamber: a senator the Senate journal's index of senators
            # stars beside a House measure is not it (2012 HB2400: the index stars Klein; the prime was Stevens)
            if role in ("prime", "sponsor") and not r["prime_sponsor"] and chamber in (None, r["chamber"]):
                person = con.execute(
                    "SELECT p.key FROM person_members pm JOIN persons p ON p.id = pm.person_id WHERE pm.member_id = ?",
                    (member,),
                ).fetchone() if member and _table(con, "person_members") else None  # fmt: skip
                r["prime_sponsor"] = {"name": name, "member_id": member, "person_id": person[0] if person else None}
            if title and not r["title"]:
                r["title"], r["title_source"] = title, "sponsors"
            elif title and "(now:" in title and "(now:" not in (r["title"] or ""):
                # a strike-everything amendment's new subject, which the journals' list adds and the introduced
                # version's title lacks (2025 HB2100 "made in Arizona special plates (now: watercraft; proof of
                # insurance)"): appended to the title held, from the list (`title_now_source`)
                r["title"] = f"{r['title']} {title[title.index('(now:') :]}"
                r["title_now_source"] = "sponsors"
            if vetoed:
                r["_vetoed"] = True
    for slug, year, bill, aid, chapter, kind, title, summary in con.execute(
        f"SELECT x.session_slug, x.year, x.bill, x.id, x.chapter, x.kind, x.title_text, (SELECT s.title FROM act_summaries s"
        f" WHERE s.act_id = x.id AND s.title IS NOT NULL ORDER BY s.chamber LIMIT 1) FROM acts x"
        f" WHERE {w} AND x.bill IS NOT NULL AND x.kind IN ('act', 'resolution')",
        params,
    ):
        if r := row(slug, year, bill):
            r["outcome"] = "enacted" if kind == "act" else "filed"
            r["act_id"], r["chapter"] = aid, chapter
            if not r["title"] and (t := act_subject(title) or act_subject(summary)):  # no other source titles it
                r["title"], r["title_source"] = _short_title_case(t), "act_title" if act_subject(title) else "act_summary"
    if _table(con, "vetoes"):
        for slug, year, bill, line_item in con.execute(
            f"SELECT x.session_slug, x.year, x.bill, x.line_item FROM vetoes x WHERE {w} AND x.bill IS NOT NULL", params
        ):
            if r := row(slug, year, bill):
                if line_item:
                    r["line_item_veto"] = True
                else:
                    r["_vetoed"] = True
    if _table(con, "floor_votes"):
        for slug, year, bill in con.execute(
            f"SELECT DISTINCT x.session_slug, x.year, x.measure FROM floor_votes x WHERE {w} AND x.measure IS NOT NULL",
            params,
        ):
            if r := row(slug, year, bill):
                r["has_floor_votes"] = True
    if _table(con, "fiscal_notes"):
        for slug, year, bill in con.execute(
            f"SELECT DISTINCT x.session_slug, x.year, x.bill FROM fiscal_notes x WHERE {w} AND x.bill IS NOT NULL", params
        ):
            if r := row(slug, year, bill):
                r["has_fiscal_note"] = True
    if bill_files:  # opt-in: the default rows above are untouched
        _add_bill_files(con, year_or_slug, bills)
    out = []
    for r in bills.values():
        if r.pop("_vetoed", False) and r["outcome"] is None:
            r["outcome"] = "vetoed"
        r["title"] = re.sub(r"\s*¦\s*$", "", r["title"]) if r["title"] else r["title"]  # a captured list's cell bar
        out.append(r)
    out.sort(key=lambda r: (r["year"], r["session_slug"], _bill_key(r["bill"])))
    if not out:
        said = f"No bills of {year_or_slug} in the index." + (
            " " + hint if not bill_files and (hint := _bill_files_hint(con, year_or_slug)) else "")  # fmt: skip
        res = {"result": None, "coverage": {}, "caveats": [caveat("not_found", said)]}
        return _bills_with_files(con, year_or_slug, res) if bill_files else res
    if flag is not None:  # opt-in: the enacted measures whose act carries the flag
        res = _bills_flagged(con, year_or_slug, out, flag, limit, offset, outcome, sponsor, counts_only)
        return _bills_with_files(con, year_or_slug, res) if bill_files else res
    if outcome is not None or sponsor or counts_only:  # opt-in narrowing: the default path below is untouched
        res = _bills_narrowed(con, year_or_slug, out, limit, offset, outcome, sponsor, counts_only)
        return _bills_with_files(con, year_or_slug, res) if bill_files else res
    limit = _limit(limit, 500, 3000)
    offset = max(0, int(offset))
    page = out[offset : offset + limit]
    caveats = [caveat("captured_only", BILLS_CAPTURED_ONLY)]
    if not bill_files and (hint := _bill_files_hint(con, year_or_slug)):
        caveats.append(caveat("captured_only", hint))
    if blank := sum(1 for r in out if not r["prime_sponsor"]):
        caveats.append(caveat("parser_recall", _no_prime_sponsor(blank, len(out))))
    if offset + limit < len(out):
        caveats.append(caveat("truncated", f"{len(page)} of {len(out)} listed from offset {offset}; page with offset."))
    by_outcome = {}
    for r in out:
        by_outcome[r["outcome"] or "none"] = by_outcome.get(r["outcome"] or "none", 0) + 1
    res = {
        "result": {"bills": page, "count": len(page), "total": len(out), "offset": offset, "by_outcome": by_outcome},
        "coverage": {"sessions": sorted({r["session_slug"] for r in out})},
        "caveats": caveats,
    }
    return _bills_with_files(con, year_or_slug, res) if bill_files else res


def _bills_with_files(con: sqlite3.Connection, year_or_slug, res: dict) -> dict:
    """get_bills's answer with the bill files asked for: their coverage by year and what they are."""
    if not _bill_files_held(con):
        res["caveats"] = [*res["caveats"], caveat("not_found", "This index holds no bill files (1969-1996).")]
        return res
    cov = bill_files_coverage(con, year_or_slug)
    res["coverage"] = {**res["coverage"], **cov}
    if cov["bill_files_by_year"]:
        res["caveats"] = [*res["caveats"], caveat("ocr_text", BILLS_FILES_LISTED + " " + BILL_FILES_SOURCE)]
    return res


BILLS_FILES_LISTED = (
    "Each measure's bill file is given with its row, with what the file prints (nothing where no file of it is held); a "
    "measure only a file names has nothing else filled in."
)


BILL_OUTCOMES = ("enacted", "vetoed", "filed", "none")


def _no_prime_sponsor(blank: int, total: int) -> str:
    if blank == total:
        return (
            f"No prime sponsor is read for any of the {total} measures: the index holds no sponsor list it can read for "
            "them. A search by sponsor misses them."
        )
    return (
        f"{blank} of the {total} measures name no prime sponsor: each had one, which the index did not read from the "
        "journal index or introduced version it holds. A search by sponsor misses them."
    )


BILLS_CAPTURED_ONLY = (
    "A measure is listed when a source the index holds names it (sponsor lists, Wayback captures of bill "
    "versions, acts, veto letters, floor votes, fiscal notes): a bill no source names is missing. An outcome "
    "of none means only that no act or whole veto is known."
)


BILL_FLAGS = ("emergency_disputed", "without_signature")


def _bills_flagged(con, year_or_slug, out: list[dict], flag: str, limit, offset, outcome, sponsor, counts_only) -> dict:
    """get_bills with ``flag``: the measures whose act is flagged ``emergency_disputed`` (its emergency clause may have
    failed, as get_act says) or ``without_signature`` (it became law without the Governor's signature), each row with
    the act's ``without_signature`` and ``signed_date``; the other filters then apply as get_bills gives them."""
    want = str(flag).strip().lower()
    if want not in BILL_FLAGS:
        return {"result": None, "coverage": {},
                "caveats": [caveat("not_found", f"The flag {flag!r} is not one of: {', '.join(BILL_FLAGS)}.")]}  # fmt: skip
    ids = sorted({r["act_id"] for r in out if r["act_id"]})
    acts: dict[int, tuple] = {}
    for i in range(0, len(ids), 500):
        chunk = ids[i : i + 500]
        acts.update((r[0], (bool(r[1]), r[2])) for r in con.execute(
            f"SELECT id, without_signature, signed_date FROM acts WHERE id IN ({','.join('?' * len(chunk))})", chunk))  # fmt: skip
    rows = []
    for r in out:
        if r["act_id"] not in acts:
            continue
        if acts[r["act_id"]][0] if want == "without_signature" else _emergency_disputed(con, r["act_id"]):
            rows.append({**r, "without_signature": acts[r["act_id"]][0], "signed_date": acts[r["act_id"]][1]})
    got = _bills_narrowed(con, year_or_slug, rows, limit, offset, outcome, sponsor, bool(counts_only))
    if not rows:
        got["caveats"] = [caveat("captured_only", BILLS_CAPTURED_ONLY),
                          caveat("not_found", f"No act of {year_or_slug} is flagged {want.replace('_', ' ')}.")]  # fmt: skip
    got["coverage"]["filtered"].update(flag=want, measures_before_filter=len(out))
    got["coverage"]["sessions"] = sorted({r["session_slug"] for r in out})
    return got


def _sponsor_matcher(con: sqlite3.Connection, sponsor: str, rows: list[dict]):
    """Whether a row's prime sponsor is ``sponsor``: a person_id (get_person's key) exactly, else every word of a name,
    folded, in the printed name or the linked member's name, as get_sponsors matches a name."""
    s = str(sponsor).strip()
    if any(r["prime_sponsor"] and r["prime_sponsor"]["person_id"] == s for r in rows):
        return lambda p: bool(p) and p["person_id"] == s
    words = fold(s).split()
    keys: dict[int, str] = {}
    ids = sorted({r["prime_sponsor"]["member_id"] for r in rows if r["prime_sponsor"] and r["prime_sponsor"]["member_id"]})
    if ids and _table(con, "members"):
        try:
            for i in range(0, len(ids), 500):
                chunk = ids[i : i + 500]
                keys.update(
                    con.execute(f"SELECT id, name_key FROM members WHERE id IN ({','.join('?' * len(chunk))})", chunk).fetchall()
                )
        except sqlite3.OperationalError as e:  # an index built before name_key
            _schema_gap(e)

    def match(p) -> bool:
        if not p or not words:
            return False
        printed, key = fold(p["name"] or ""), keys.get(p["member_id"]) or ""
        return all(w in printed or w in key for w in words)

    return match


def _bills_narrowed(con, year_or_slug, out: list[dict], limit, offset, outcome, sponsor, counts_only: bool) -> dict:
    """get_bills with an outcome or sponsor filter, or only the counts: the same rows, narrowed, with what was asked
    in coverage."""
    caveats = [caveat("captured_only", BILLS_CAPTURED_ONLY)]
    filtered: dict = {}
    rows = out
    if outcome is not None:
        want = str(outcome).strip().lower()
        if want not in BILL_OUTCOMES:
            return {
                "result": None,
                "coverage": {},
                "caveats": [caveat("not_found", f"The outcome {outcome!r} is not one of: {', '.join(BILL_OUTCOMES)}.")],
            }
        rows = [r for r in rows if (r["outcome"] or "none") == want]
        filtered["outcome"] = want
    if sponsor:
        match = _sponsor_matcher(con, sponsor, rows)
        rows = [r for r in rows if match(r["prime_sponsor"])]
        filtered["sponsor"] = str(sponsor).strip()
    if counts_only:
        filtered["counts_only"] = True
    filtered["measures_before_filter"] = len(out)
    by_outcome: dict[str, int] = {}
    for r in rows:
        by_outcome[r["outcome"] or "none"] = by_outcome.get(r["outcome"] or "none", 0) + 1
    coverage = {"sessions": sorted({r["session_slug"] for r in out}), "filtered": filtered}
    if not rows:
        caveats.append(caveat("not_found", f"No measure of {year_or_slug} matches the outcome or prime sponsor asked for."))
    if blank := sum(1 for r in out if not r["prime_sponsor"]):
        caveats.append(caveat("parser_recall", _no_prime_sponsor(blank, len(out))))
    if counts_only:
        sponsors: dict[tuple, dict] = {}
        unknown = 0
        for r in rows:
            p = r["prime_sponsor"]
            if not p:
                unknown += 1
                continue
            k = (
                ("person", p["person_id"])
                if p["person_id"]
                else ("member", p["member_id"])
                if p["member_id"]
                else ("name", p["name"])
            )
            e = sponsors.setdefault(k, {"name": p["name"], "person_id": p["person_id"], "member_id": p["member_id"],
                                        "introduced": 0, "enacted": 0, "vetoed": 0})  # fmt: skip
            e["introduced"] += 1
            if r["outcome"] in ("enacted", "vetoed"):
                e[r["outcome"]] += 1
        listed = sorted(sponsors.values(), key=lambda e: (-e["introduced"], -e["enacted"], str(e["name"] or "")))
        return {
            "result": {
                "total": len(rows),
                "by_outcome": by_outcome,
                "by_prime_sponsor": listed,
                "no_prime_sponsor_known": unknown,
            },  # fmt: skip
            "coverage": coverage,
            "caveats": caveats,
        }
    limit = _limit(limit, 500, 3000)
    offset = max(0, int(offset))
    page = rows[offset : offset + limit]
    if offset + limit < len(rows):
        caveats.append(caveat("truncated", f"{len(page)} of {len(rows)} listed from offset {offset}; page with offset."))
    return {
        "result": {"bills": page, "count": len(page), "total": len(rows), "offset": offset, "by_outcome": by_outcome},
        "coverage": coverage,
        "caveats": caveats,
    }


# the fiscal years GAO's AFR was published for that the index cannot hold (ADR 0013): no complete capture
def _afr_missing(con: sqlite3.Connection) -> dict[int, str]:
    """Fiscal years between the first and last AFR held that the index does not hold, each with why: computed from
    the data, not a list kept by hand (an empty list had kept ``missing_years`` from ever firing)."""
    try:
        held = {r[0] for r in con.execute("SELECT DISTINCT fiscal_year FROM appropriations")}
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return {}
    if not held:
        return {}
    return {y: "no Annual Financial Report read for it" for y in range(min(held), max(held) + 1) if y not in held}


_APPROPRIATION_COLS = ("carry_in", "general", "capital", "supplemental", "net", "expended", "lapsed", "carry_out")


_AGENCY_GENERIC = re.compile(r"\b(?:ARIZONA|STATE|THE|OF|DEPARTMENT|DEPT)\b")


def _agency_key_aliases(con: sqlite3.Connection) -> dict[str, list[str]]:
    """agency key -> the folded-name keys ("name:...") that are the same agency printed without its code in some years:
    a name key whose words, without the generic ones (Arizona, State, the, Department of), are those of exactly one
    coded agency's printed names ("WATER RESOURCES", 2002-2005, is the Department of Water Resources, WCA)."""
    from azlex_tools.finance.appropriations import name_key

    def core(n: str) -> str:
        return re.sub(r"\s+", " ", _AGENCY_GENERIC.sub(" ", n)).strip()

    coded: dict[str, set] = {}
    named = []
    for agency, key in con.execute("SELECT DISTINCT agency, agency_key FROM appropriations WHERE agency_key IS NOT NULL"):
        if key.startswith("name:"):
            named.append(key)
        elif k := name_key(agency):
            coded.setdefault(core(k), set()).add(key)
    out: dict[str, list[str]] = {}
    for n in sorted(set(named)):
        hits = coded.get(core(n[5:]), set())
        if len(hits) == 1:
            out.setdefault(next(iter(hits)), []).append(n)
    return out


def _appropriations_by_year(
    con,
    sql: str,
    params: list,
    years: list,
    agency_key: str | None,
    fiscal_year: int | None = None,
    aliases: dict[str, list[str]] | None = None,
) -> dict:
    """The matched lines summed by fiscal year (an agency over the years), and beside them, kept apart, the
    Executive Budget's actual for the agency (its appropriated funds' total, from the latest book printing the year):
    the only spending figure for the AFR's missing years."""
    cols = ("carry_in", "general", "capital", "supplemental", "net", "expended", "lapsed", "carry_out")
    agg = ", ".join(f"SUM(a.{c}) AS {c}" for c in cols)
    summed = sql.replace("SELECT a.*", f"SELECT a.fiscal_year, COUNT(*) AS lines, {agg}", 1)
    rows = _rows(con, summed + " GROUP BY a.fiscal_year ORDER BY a.fiscal_year", params)
    aliases = aliases or {}
    keys = (
        [agency_key, *aliases.get(agency_key, [])]
        if agency_key
        else [r[0] for r in con.execute(sql.replace("SELECT a.*", "SELECT DISTINCT a.agency_key", 1), params) if r[0]]
    )
    # an agency printed under a second key in some years counts once
    alias_of = {n: k for k, ns in aliases.items() for n in ns}
    agencies = sorted({alias_of.get(k, k) for k in keys})
    out = {r["fiscal_year"]: {"fiscal_year": r["fiscal_year"], "afr": {k: r[k] for k in ("lines", *cols)}} for r in rows}
    exec_rows = []
    if keys and len(keys) <= 20:
        try:
            exec_rows = _rows(
                con,
                # the agency total of its appropriated funds (alike in the program, object and fund tables), never
                # the non-appropriated funds' total or the special lines' subtotal
                "SELECT fiscal_year, book_year, MAX(thousands) AS thousands, MIN(page) AS page, source_url"
                " FROM executive_budget WHERE kind = 'actual' AND name LIKE 'Agency Total%Appropriated%'"
                " AND name NOT LIKE '%Non%' AND COALESCE(table_name, '') NOT LIKE '%Special Line%'"
                f" AND agency_key IN ({','.join('?' * len(keys))}) GROUP BY fiscal_year, book_year"
                " ORDER BY fiscal_year, book_year",
                keys,
            )
        except sqlite3.OperationalError as e:
            _schema_gap(e)
            pass
    for r in exec_rows:  # ordered by book: the latest book printing the year's actual is kept
        if fiscal_year is not None and r["fiscal_year"] != int(fiscal_year):
            continue
        e = out.setdefault(r["fiscal_year"], {"fiscal_year": r["fiscal_year"], "afr": None})
        e["executive_budget_actual"] = {"thousands": r["thousands"], "book": r["book_year"], "page": r["page"],
                                        "source_url": r["source_url"]}  # fmt: skip
    from azlex_tools.finance import agency_reorgs

    for y, e in out.items():  # an agency split off, merged or renamed that year (a reviewed list)
        if agency_key and (re_ := agency_reorgs.for_agency_year(agency_key, y)):
            e["reorganisation"] = re_
    result = [out[y] for y in sorted(out)]
    caveats = [
        caveat(
            "budgetary_basis",
            "The AFR figure sums the AFR's lines (dollars, Legal Budgetary Basis); the Executive Budget actual "
            "is OSPB's actual for the agency's appropriated funds (thousands). They count differently and are "
            "never added together; for the AFR's missing years only OSPB's figure exists.",
        ),  # fmt: skip
    ]
    if len(agencies) > 1:
        caveats.append(
            caveat(
                "ambiguous", f"The lines matched span {len(agencies)} agency keys; give one of them (agency_key) for one agency."
            )
        )
    coverage = {"fiscal_years": years, "agency_keys": keys[:20]}
    if also := {k: aliases[k] for k in agencies if aliases.get(k)}:
        coverage["printed_under_another_key"] = also
    return {"result": result or None, "coverage": coverage, "caveats": caveats}


def get_appropriations(
    con: sqlite3.Connection,
    agency: str | None = None,
    fiscal_year: int | None = None,
    year: int | None = None,
    chapter: str | None = None,
    name: str | None = None,
    code: str | None = None,
    linked_only: bool = False,
    limit: int = 200,
    session: str | None = None,
    act_id: int | None = None,
    agency_key: str | None = None,
    by_year: bool = False,
    offset: int = 0,
) -> dict:
    """The appropriation lines of GAO's Annual Financial Report (ADR 0013), each with its figures as printed and the
    act section that made it where one is linked; `limit` lines from `offset` (a cut list gives `next_offset`)."""
    try:
        years = [r[0] for r in con.execute("SELECT DISTINCT fiscal_year FROM appropriations ORDER BY 1")]
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", "This index has no appropriations.")]}
    where, params = [], []
    if agency:
        where.append("(a.agency LIKE ? OR a.division LIKE ? OR a.agency_code = ?)")
        params += [f"%{agency}%", f"%{agency}%", str(agency).upper()]
    aliases = _agency_key_aliases(con)
    if agency_key:
        # the agency's lines printed under its folded name in years without its code are its lines too
        keys = [str(agency_key), *aliases.get(str(agency_key), [])]
        where.append(f"a.agency_key IN ({','.join('?' * len(keys))})")
        params += keys
    if fiscal_year is not None:
        where.append("a.fiscal_year = ?")
        params.append(int(fiscal_year))
    if name:
        where.append("a.name LIKE ?")
        params.append(f"%{name}%")
    if code:
        where.append("a.code = ?")
        params.append(str(code).upper())
    if chapter is not None and year is None and not session and act_id is None:
        # a chapter number recurs every year: alone it names no act (it was ignored, and every line returned)
        return {"result": None, "coverage": {}, "caveats": [caveat(
            "not_found", f"Chapter {chapter} recurs every year: give a year (or a session, or an act_id) with it.")]}  # fmt: skip
    if year is not None or linked_only or session or act_id is not None:
        sub, sp = ["l.appropriation_id = a.id"], []
        if act_id is not None:
            sub.append("x.id = ?")
            sp.append(int(act_id))
        if session:
            sub.append("x.session_slug = ?")
            sp.append(str(session))
        if year is not None:
            sub.append("x.year = ?")
            sp.append(int(year))
        if chapter is not None:
            sub.append("x.chapter = ?")
            sp.append(str(chapter))
        where.append("EXISTS (SELECT 1 FROM appropriation_acts l JOIN acts x ON x.id = l.act_id WHERE " + " AND ".join(sub) + ")")
        params += sp
    limit = _limit(limit, 200, 2000)
    sql = "SELECT a.* FROM appropriations a" + (" WHERE " + " AND ".join(where) if where else "")
    if by_year:
        return _appropriations_by_year(con, sql, params, years, agency_key, fiscal_year, aliases)
    total = con.execute(sql.replace("a.*", "COUNT(*)", 1), params).fetchone()[0]
    offset = max(0, int(offset or 0))
    rows = _rows(con, sql + " ORDER BY a.fiscal_year, a.id LIMIT ? OFFSET ?", [*params, limit, offset])
    links: dict[int, list] = {}
    if rows:
        ids = [r["id"] for r in rows]
        for lk in _rows(
            con,
            "SELECT l.appropriation_id, l.column_name, l.unit, l.amount, l.basis, l.confidence, x.id AS act_id, x.year,"
            " x.session_slug, x.chapter, x.bill FROM appropriation_acts l JOIN acts x ON x.id = l.act_id"
            f" WHERE l.appropriation_id IN ({','.join('?' * len(ids))})",
            ids,
        ):
            links.setdefault(lk.pop("appropriation_id"), []).append(lk)
    out = []
    for r in rows:
        line = {
            k: r[k]
            for k in (
                "fiscal_year",
                "statement",
                "function",
                "agency",
                "division",
                "agency_code",
                "agency_key",
                "bfy",
                "code",
                "name",
            )
        }
        if r["fund"]:  # the fund the line is drawn on, where the report prints it ("2152 INFORMATION TECHNOLOGY FUND")
            line["fund"] = r["fund"]
        line["figures"] = {c: r[c] for c in _APPROPRIATION_COLS}
        line["checked"] = bool(r["checked"])
        if r["checks"]:
            line["checks"] = r["checks"]
        line["page"], line["source_url"] = r["page"], r["source_url"]
        line["acts"] = links.get(r["id"], [])
        out.append(line)
    afr_missing = _afr_missing(con)
    missing = [{"fiscal_year": y, "why": w} for y, w in afr_missing.items() if y not in years]
    caveats = [
        caveat(
            "budgetary_basis",
            "The AFR is on Arizona's Legal Budgetary Basis, not GAAP (the ACFR's), and covers "
            "appropriated authority only; non-appropriated funds are outside it.",
        ),  # fmt: skip
        caveat(
            "appropriation_link",
            "A line is linked only where one act section of the budget's session prints its general or "
            "capital amount and names its agency; an unlinked line has no such section found, not no act. "
            "Supplementals and earlier years' carried-in authority are not linked.",
        ),  # fmt: skip
    ]
    linked = {(lk["year"], lk["bill"]): lk for ls in links.values() for lk in ls if lk.get("bill")}
    vetoed_items = []
    for (y, bill), lk in sorted(linked.items(), key=lambda kv: (kv[0][0], str(kv[1]["chapter"]))):
        try:
            got = con.execute(
                "SELECT date FROM vetoes WHERE year = ? AND bill = ? AND line_item = 1 ORDER BY id LIMIT 1", (y, bill)
            ).fetchone()
        except sqlite3.OperationalError as e:
            _schema_gap(e)
            break
        if got:
            vetoed_items.append({"act_id": lk["act_id"], "year": y, "chapter": lk["chapter"], "bill": bill,
                                 "letter": got[0]})  # fmt: skip
    if vetoed_items:  # the Governor's letter vetoing items of the act: some amounts it prints never became law
        said = "; ".join(f"Laws {v['year']}, ch. {v['chapter']} ({v['bill']}, letter {v['letter'] or 'undated'})"
                         for v in vetoed_items[:6])  # fmt: skip
        caveats.append(caveat("appropriation_link", f"The Governor vetoed items of {said}"
                              f"{'; ...' if len(vetoed_items) > 6 else ''}: an amount the act prints may not have become "
                              "law. The financial report's line is what was appropriated; the Governor's letter says which items.",
                              item_vetoed=vetoed_items))  # fmt: skip
    if missing and (fiscal_year is None or int(fiscal_year) in afr_missing):
        caveats.append(caveat("missing_years", "Fiscal years not held: " + "; ".join(
            f"FY{m['fiscal_year']} ({m['why']})" for m in missing) + ". get_executive_budget gives OSPB's actual "
            "spending for those years, per agency, program and fund, in thousands."))  # fmt: skip
    whole = [x for x in out if (f := x.get("figures")) and f.get("net", 0) > 0 and not f.get("expended")
             and f.get("lapsed") == f.get("net")]  # fmt: skip
    if whole:
        caveats.append(caveat(
            "no_expenditure_printed",
            f"{len(whole)} lines print no expenditure and lapse their whole net appropriation: the report records "
            "none against the line, which is not to say nothing was spent."
            + (" From FY2019 the universities' collections funds (U of A, ASU, NAU) are printed this way every year, "
               "so their expended totals drop from FY2018."
               if any("COLLECTIONS" in ((x.get("fund") or "") + " " + x["name"]).upper() for x in whole) else ""),
        ))  # fmt: skip
    if unnamed := sum(not x["agency"] for x in out):
        caveats.append(caveat(
            "agency_not_printed",
            f"{unnamed} lines have no agency: the report prints no agency's name over them (only their fund's, as in "
            "the enterprise funds' statements), or the total closing their group names another than their heading. "
            "The agency code, where printed, still says which agency; they are never given a neighbour's.",
        ))  # fmt: skip
    if total > offset + len(out):
        caveats.append(caveat("truncated", f"{total} lines match; {len(out)} returned from {offset} (page on from "
                              f"offset {offset + len(out)}, raise the limit or narrow).", next_offset=offset + len(out)))  # fmt: skip
    if not out:
        said = not_covered(years, "appropriation lines (the AFR)", [int(fiscal_year)] if fiscal_year is not None else None,
                           unit="FY")  # fmt: skip
        caveats.append(caveat("not_found", said or "No appropriation line matches."))
    return {"result": out or None, "coverage": {"fiscal_years": years, "missing": missing, "matched": total},
            "caveats": caveats}  # fmt: skip


_EXEC_KINDS = ("recommendation", "appropriation", "expenditure_plan", "actual", "change", "estimate",
               "supplemental_recommendation")  # fmt: skip


def _exec_tables_not_adding_up(con: sqlite3.Connection, entries: list[dict]) -> list[dict]:
    """The tables an answer shows ("BY PROGRAM", "BY FUND" ...: lines over an "Agency Total" row) whose lines, as the
    index holds them, add to less or more than the book's printed Agency Total for the same column, beyond the rounding
    of each line to a tenth: a line wrapped onto the next one and lost, or two lines read as one."""
    asked = {(f["book"], e["agency"], e["table"], f["label"]) for e in entries for f in e["from"].values()
             if (e.get("table") or "").upper().startswith("BY")}  # fmt: skip
    out = []
    for book, agency in sorted({(b, a) for b, a, _, _ in asked}, key=lambda x: (x[0], x[1] or "")):
        groups: dict[tuple, dict] = {}
        for table, label, name, value, page, key in con.execute(
            "SELECT table_name, label, name, thousands, page, agency_key FROM executive_budget"
            " WHERE book_year = ? AND agency IS ? AND table_name LIKE 'BY%'",
            (book, agency),
        ):
            if (book, agency, table, label) not in asked or value is None:
                continue
            g = groups.setdefault((table, label), {"lines": [], "total": None, "page": page, "key": key})
            if (name or "").startswith("Agency Total"):
                if g["total"] is None:
                    g["total"], g["page"] = value, page
            else:
                g["lines"].append(value)
        for (table, label), g in sorted(groups.items()):
            if g["total"] is None or not g["lines"]:
                continue
            got = round(sum(g["lines"]), 1)
            if abs(got - g["total"]) > max(0.15, 0.05 * len(g["lines"])):
                out.append({"book": book, "agency": agency, "agency_key": g["key"], "table": table, "label": label,
                            "page": g["page"], "lines": got, "total": g["total"]})  # fmt: skip
    return out


def get_executive_budget(
    con: sqlite3.Connection,
    agency: str | None = None,
    fiscal_year: int | None = None,
    table: str | None = None,
    kind: str | None = None,
    name: str | None = None,
    limit: int = 300,
    agency_key: str | None = None,
    offset: int = 0,
) -> dict:
    """The Executive Budget's agency tables (ADR 0014): for an agency and fiscal year, each program, fund, expenditure
    object or special line with the Governor's recommendation, the appropriation and the actual spending, each from
    the book that printed it, in thousands of dollars."""
    try:
        books = [r[0] for r in con.execute("SELECT DISTINCT book_year FROM executive_budget ORDER BY 1")]
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", "This index has no Executive Budget.")]}
    if not any((agency, agency_key, fiscal_year, table, kind, name)):  # every row of every book: 199k rows, seconds
        return {"result": None, "coverage": {"books": books}, "caveats": [caveat(
            "not_found", "Give an agency (or its agency_key), a fiscal year, a name, a table or a kind.")]}  # fmt: skip
    limit = _limit(limit, 300, 3000)
    where, params = ["fiscal_year IS NOT NULL"], []
    if agency_key:
        where.append("agency_key = ?")
        params.append(str(agency_key))
    elif agency:
        where.append("(agency LIKE ? OR agency_key = ?)")
        params += [f"%{agency}%", str(agency).upper()]
    if fiscal_year is not None:
        where.append("fiscal_year = ?")
        params.append(int(fiscal_year))
    if table:
        where.append("table_name LIKE ?")
        params.append(f"%{table}%")
    if kind:
        where.append("kind = ?")
        params.append(str(kind).lower())
    if name:
        where.append("name LIKE ?")
        params.append(f"%{name}%")
    rows = _rows(
        con,
        "SELECT book_year, agency, agency_key, table_name, name, fiscal_year, kind, label, thousands, page, source_url"
        " FROM executive_budget WHERE " + " AND ".join(where) + " ORDER BY agency, table_name, name, fiscal_year, book_year",
        params,
    )
    # one entry per agency, table, row and fiscal year: each kind's figure from its book (the latest book printing it)
    entries: dict[tuple, dict] = {}
    for r in rows:
        k = (r["agency"], r["table_name"], r["name"], r["fiscal_year"])
        e = entries.setdefault(k, {"agency": r["agency"], "agency_key": r["agency_key"], "table": r["table_name"], "name": r["name"],
                                   "fiscal_year": r["fiscal_year"], "thousands": {}, "from": {}})  # fmt: skip
        if r["kind"] and (r["kind"] not in e["from"] or r["book_year"] >= e["from"][r["kind"]]["book"]):
            e["thousands"][r["kind"]] = r["thousands"]
            e["from"][r["kind"]] = {"book": r["book_year"], "label": r["label"], "page": r["page"],
                                    "source_url": r["source_url"]}  # fmt: skip
    from azlex_tools.finance import agency_reorgs

    for e in entries.values():  # an agency split off, merged or renamed that year (a reviewed list)
        if re_ := agency_reorgs.for_agency_year(e.get("agency_key"), e.get("fiscal_year")):
            e["reorganisation"] = re_
    out = list(entries.values())
    total = len(out)
    offset = max(0, int(offset or 0))
    out = out[offset : offset + limit]
    caveats = [
        caveat(
            "budgetary_basis",
            "The Executive Budget's figures are OSPB's, in thousands of dollars, per agency, program, "
            "fund or special line: its actual is an agency's spending in the year from appropriated funds, not the "
            "AFR's expended per appropriation line (get_appropriations), and the two are never added together.",
        ),  # fmt: skip
    ]
    keys = sorted({e["agency_key"] for e in entries.values() if e.get("agency_key")})  # over every match
    if agency and not agency_key and len(keys) > 1:
        names = sorted({e["agency"] for e in entries.values() if e.get("agency")})
        caveats.append(caveat("ambiguous", f"The agency \"{agency}\" matches {len(keys)} agencies "
                              f"({'; '.join(names[:8])}): give its agency_key (one of {', '.join(keys[:8])}) for one.",
                              agency_keys=keys))  # fmt: skip
    side = sorted({f["book"] for e in out for f in e["from"].values() if 2008 <= f["book"] <= 2013})
    if side:  # a split by column position lost real money rows, so the rows are kept and said so
        caveats.append(caveat("parser_recall", f"The FY{side[0]}-FY{side[-1]} books print each agency's performance "
                              "measures and the Executive's narrative beside its money tables: some rows read from them are "
                              "a performance measure (a rating, a count, a percent: not dollars), or carry the neighbouring "
                              "column's words or figures in their name. Check such a row against its page before quoting it as "
                              "money."))  # fmt: skip
    printed = {(f["book"], e.get("agency_key")) for e in entries.values() for f in e["from"].values()}
    try:
        got = dict(con.execute("SELECT key, value FROM meta WHERE key IN ('executive_budget', 'refreshed')").fetchall())
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        got = {}
    stats = json.loads(got["executive_budget"]) if "executive_budget" in got else None
    for r in json.loads(got.get("refreshed") or "[]"):  # a refresh since the build: its stats, the latest's
        if isinstance(r, dict) and isinstance((r.get("stats") or {}).get("executive_budget"), dict):
            stats = r["stats"]["executive_budget"]
    left = [
        x for x in (stats.get("left_out") or [] if isinstance(stats, dict) else []) if (x["book"], x["agency_key"]) in printed
    ]
    if left:  # two lines of a two-column page read as one (index_executive_budget): neither line's figures are held
        where_ = "; ".join(f'FY{x["book"]} book p. {x["page"]}: "{x["name"]}"' for x in left[:6])
        caveats.append(caveat("parser_recall", f"{len(left)} line{'s' if len(left) > 1 else ''} of these books' tables "
                              f"{'were' if len(left) > 1 else 'was'} read run together with the line printed beside "
                              f"{'them' if len(left) > 1 else 'it'} and left out, so neither line's figures are in these "
                              f"rows ({where_}{'; ...' if len(left) > 6 else ''}).",
                              left_out=left))  # fmt: skip
    if off := _exec_tables_not_adding_up(con, out):
        left_keys = {(x["book"], x["agency_key"]) for x in left}
        said = []
        for t in off[:4]:
            why = " (a line left out, as said above, is one cause)" if (t["book"], t["agency_key"]) in left_keys else ""
            said.append(f"FY{t['book']} book p. {t['page']}, {t['agency']}, {t['table']}, {t['label']}: the lines read add "
                        f"to {t['lines']:,.1f}; the book's total for the agency is {t['total']:,.1f}{why}")  # fmt: skip
        n, examples = len(off), "; ".join(said) + ("; ..." if len(off) > 4 else "")
        text = (
            f"The lines of {n} table{'' if n == 1 else 's'} shown do not add up to the book's own Agency Total, so some "
            f"lines were not read or were misread: {examples}. The Agency Total row is as the book prints it; check the "
            "page before adding up the lines."
        )
        caveats.append(caveat("parser_recall", text, not_adding_up=off))
    afr_missing = _afr_missing(con)
    if fiscal_year is not None and int(fiscal_year) in afr_missing:
        caveats.append(caveat("missing_years", f"The AFR for FY{fiscal_year} is not held ({afr_missing[int(fiscal_year)]}): "
                              "this year's spending is OSPB's actual, from the book two years on."))  # fmt: skip
    if total > offset + len(out):
        caveats.append(caveat("truncated", f"{total} rows match; {len(out)} returned from {offset} (page on from "
                              f"offset {offset + len(out)}, raise the limit or narrow).", next_offset=offset + len(out)))  # fmt: skip
    if not out:
        said = None
        if fiscal_year is not None:
            held = [y for (y,) in con.execute("SELECT DISTINCT fiscal_year FROM executive_budget WHERE fiscal_year IS NOT NULL")]
            said = not_covered(held, "Executive Budget figures", [int(fiscal_year)], unit="FY",
                               why=f"read from the books of {_years_said(books)}")  # fmt: skip
        caveats.append(caveat("not_found", said or "No Executive Budget row matches."))
    return {"result": out or None, "coverage": {"books": books, "matched": total}, "caveats": caveats}


def get_candidate_filings(
    con: sqlite3.Connection,
    year: int | None = None,
    election: str | None = None,
    office: str | None = None,
    district: int | None = None,
    party: str | None = None,
    kind: str | None = None,
    person_id: str | None = None,
    limit: int = 500,
    office_group: str | None = None,
) -> dict:
    """Who filed to run, wrote in, or withdrew, by race: the Secretary of State's candidate lists (1998-2026).
    ``office_group`` "legislature" (State Senator, State Representative) or "congress" (U.S. Representative, U.S.
    Senator) takes those offices only, as in get_election_results."""
    try:
        years = [r[0] for r in con.execute("SELECT DISTINCT year FROM candidate_filings ORDER BY 1")]
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", "This index has no candidate filings.")]}
    where, params = [], []
    if year is not None:
        where.append("f.year = ?")
        params.append(int(year))
    if election:
        where.append("f.election LIKE ?")
        params.append(f"%{str(election).lower().replace(' ', '_')}%")
    if office:
        where.append("(f.office LIKE ? OR f.office_printed LIKE ?)")
        params += [f"%{office}%", f"%{office}%"]
    if district is not None:
        where.append("f.district = ?")
        params.append(int(district))
    if party:
        where.append("f.party LIKE ?")
        params.append(f"{party}%")
    if kind:
        where.append("f.kind = ?")
        params.append(str(kind).lower())
    if person_id:
        where.append("p.key = ?")
        params.append(str(person_id))
    if office_group:
        groups = {
            "legislature": ("State Senator%", "State Representative%"),
            "congress": ("U.S. Representative%", "U.S. Senator%"),
        }
        g = groups.get(str(office_group).strip().lower())
        if g is None:
            return {"result": None, "coverage": {}, "caveats": [caveat(
                "not_found", f"office_group is 'legislature' or 'congress', not {office_group!r}.")]}  # fmt: skip
        where.append("(" + " OR ".join("f.office LIKE ?" for _ in g) + ")")
        params += list(g)
    limit = _limit(limit, 500, 5000)
    base = " FROM candidate_filings f LEFT JOIN persons p ON p.id = f.person_id" + (
        " WHERE " + " AND ".join(where) if where else ""
    )
    total = con.execute("SELECT COUNT(*)" + base, params).fetchone()[0]
    rows = _rows(
        con,
        "SELECT f.year, f.election, f.office, f.district, f.office_printed, f.party, "
        + _party_code(con, "candidate_filings", "f")
        + " AS party_code, f.candidate, f.kind, f.status,"
        " f.status_date, f.filed, f.source_url, p.key AS person_id"
        + base
        + " ORDER BY f.year, f.election, f.office, f.district, f.party, f.candidate LIMIT ?",
        [*params, limit],
    )
    caveats = [
        caveat(
            "parser_recall",
            "Filings are the Secretary of State's lists as published before the vote: a list is a "
            "snapshot (a candidate removed by a later challenge may still show as filed), and 1996 and earlier have "
            "none. Who won is get_election_results.",
        ),  # fmt: skip
    ]
    if district is not None and not office and not office_group:
        # a district number is a legislative district for the Legislature's seats, a congressional one for Congress's
        kinds = {
            "congress" if o.startswith("U.S.") else "legislature"
            for (o,) in con.execute("SELECT DISTINCT f.office" + base, params)
            if o
        }
        if len(kinds) > 1:
            caveats.append(
                caveat(
                    "ambiguous",
                    f"District {district} is two districts here: the State Senator and State Representative rows are of "
                    f"legislative district {district} (the legislative map of their year), the U.S. Representative rows "
                    f"of congressional district {district} (the congressional map). Ask for one office group, the "
                    "legislature or congress, to keep one map.",
                )
            )
    # an election whose only list held is the write-in or withdrawn one: the candidates on the ballot are not here
    listed = {(y, e) for y, e in con.execute("SELECT DISTINCT year, election FROM candidate_filings WHERE kind = 'nomination'")}
    partial = sorted({(r["year"], r["election"]) for r in rows} - listed)
    if partial:
        names = ", ".join(f"{y} {e.replace('_', ' ')}" for y, e in partial[:12])
        caveats.append(
            caveat(
                "parser_recall",
                f"For the {names} election{'s' if len(partial) > 1 else ''}, only the Secretary of State's list of "
                "write-in or withdrawn candidates is held: the candidates who were on the ballot are not in these rows. "
                "The election results give who ran and who won.",
                elections=[f"{y} {e}" for y, e in partial],
            )
        )
    if total > len(rows):
        caveats.append(caveat("truncated", f"{total} filings match; {len(rows)} returned (raise the limit or narrow)."))
    if not rows:
        said = not_covered(years, "candidate filings", [int(year)] if year is not None else None)
        caveats.append(caveat("not_found", said or "No filing matches."))
    return {"result": rows or None, "coverage": {"years": years, "matched": total}, "caveats": caveats}


# a note of an amended version that its status field does not say is: a floor amendment's memo ("FISCAL IMPACT OF HB
# 2547 FLOOR AMENDMENT", 1998) or the status printed out of its place ("(NOW: development fees; cities and towns)
# Nelson As Amended by Senate RULES SPONSOR: STATUS:", 2005 HB2066); not a description's "the bill as amended"
_NOTE_AMENDED = re.compile(r"(?i:\bfloor amendment\b)|\bAs Amended by\b")
# where a note's header ends: its description or figures ("We published a Fiscal Note for the bill As Amended by Senate
# HHS on February 2, 2026", 2026 SB1116R's description, is not its status)
_NOTE_BODY = re.compile(r"\b(?:Description|DESCRIPTION|Estimated Impact|ESTIMATED IMPACT|FISCAL ANALYSIS|FISCAL YEAR)\b")


def _note_version(file: str | None) -> str | None:
    """The mark a later note's file name carries after the bill's number: "hb2547a.htm" -> "a", "SB1214R.DOCX.pdf"
    -> "r", "sb1531 revised.doc.htm" -> "revised", "sb1176-1.doc.htm" and "hb2819(2).doc.pdf" -> "1", "2"; None for the first note."""
    m = re.match(r"(?i)^[a-z]+\s?\d{4}(.*?)\.(?:docx?\.)?(?:html?|pdf)$", file or "")
    return (m.group(1).strip(" -_.()").lower() or None) if m else None


def get_fiscal_notes(
    con: sqlite3.Connection,
    bill: str | None = None,
    year_or_slug=None,
    text: bool = True,
    max_chars: int = 8000,
    limit: int = 50,
) -> dict:
    """The Joint Legislative Budget Committee's fiscal notes azleg.gov posted for a bill (1997 on), a bill's notes in
    the order of their files: the first, then the later ones, whose file name adds a mark (``version``: "a", "b", "r",
    "revised"). ``revised``: the note's header says REVISED; ``amended``: it is a note of an amended version (its
    status "As Amended by ...", or a floor amendment's memo)."""
    try:
        con.execute("SELECT 1 FROM fiscal_notes LIMIT 0")
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", "This index has no fiscal notes.")]}
    where, params = [], []
    if bill:
        where.append("bill = ?")
        params.append(_bill_param(bill))
    if year_or_slug is not None:
        y = str(year_or_slug)
        where.append("year = ?" if y.isdigit() else "session_slug = ?")
        params.append(int(y) if y.isdigit() else y)
    if not where:
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", "Give a bill, a year or a session.")]}
    sql = " FROM fiscal_notes WHERE " + " AND ".join(where)
    total = con.execute("SELECT COUNT(*)" + sql, params).fetchone()[0]
    rows = _rows(
        con,
        "SELECT session_slug, year, bill, act_id, title, sponsor, status, requested_by, prepared_by, revised, chars,"
        " body_z, file, source_url" + sql + " ORDER BY year, session_slug, bill, id LIMIT ?",
        [*params, _limit(limit, 50, 500)],
    )  # fmt: skip
    cut = 0
    for r in rows:
        blob = r.pop("body_z")  # never returned as bytes, text or not
        r["revised"] = bool(r["revised"])
        r["version"] = _note_version(r["file"])
        head = _NOTE_BODY.split(unz(blob)[:1200], maxsplit=1)[0]  # the header only: a description may cite an earlier note
        r["amended"] = bool(re.match(r"(?i)\s*as amended", r["status"] or "") or _NOTE_AMENDED.search(head))
        # the "++4 or fewer units++" marks are the page's underlining, not added wording: a note amends no statute
        r["title"] = r["title"].replace("++", "") if r["title"] else r["title"]
        body = unz(blob).replace("++", "") if text else None
        if body is not None:
            r["text"], truncated = _truncate(body, max_chars, 0)
            cut += bool(truncated)
    years = [y for (y,) in con.execute("SELECT DISTINCT year FROM fiscal_notes ORDER BY 1")]
    caveats = [
        caveat(
            "parser_recall",
            "JLBC's fiscal notes as azleg.gov posted them (Wayback's captures, each with a link to its page): the "
            "staff's estimate of a bill's fiscal impact at one stage (each note's status), not the bill's text and not "
            "an appropriation. "
            "JLBC writes notes for some bills only, and a note Wayback did not capture is missing.",
        ),
    ]
    if cut:
        caveats.append(caveat("truncated", f"{cut} notes cut at {max_chars} characters; raise the max_chars limit."))
    if total > len(rows):
        caveats.append(caveat("truncated", f"{total} notes match; {len(rows)} returned."))
    if not rows:
        said = not_covered(years, "fiscal notes", asked_years(con, year_or_slug))
        caveats.append(caveat("not_found", said or "No fiscal note matches."))
    return {"result": rows or None, "coverage": {"years": years, "matched": total}, "caveats": caveats}


# an amendment's own words that it changes a section: "Section 42-1122, Arizona Revised Statutes, is amended to read",
# "Title 43, chapter 10, article 5, Arizona Revised Statutes, is amended by adding section 43-1082", "Sections 15-101
# and 15-102 ... are repealed"; the bill's printed line numbers fall between the words ("is amended to 12 read")
_LN = r"(?:\s+\d{1,2}(?=\s))*"
_AMENDS = re.compile(
    rf"\b(?:is|are){_LN}\s+(?:hereby{_LN}\s+)?(amended|added|repealed|renumbered)\b"
    rf"(?:{_LN}\s+by{_LN}\s+adding{_LN}\s+(?:a{_LN}\s+new{_LN}\s+)?(?:sections?|articles?|chapters?)\b[^:;]{{0,400}}?(?:to{_LN}\s+read|[:;]))?",
    re.I,
)


def _amendment_changes(body: str) -> set[str]:
    """The A.R.S. sections an amendment's text says it amends, adds or repeals: every section number in the clause
    before "is amended" / "are repealed" (back to the sentence's start), and those after "by adding section"."""
    out: set[str] = set()
    for m in _AMENDS.finditer(body or ""):
        before = body[max(0, m.start() - 800) : m.start()]
        cut = max(before.rfind(". "), before.rfind(".\n"), before.rfind(":"))
        clause = before[cut + 1 :] + m.group(0)
        out.update(_SECTION_IN.findall(clause))
    return out


_ARS_TITLES_CACHE: dict[tuple, frozenset[int]] = {}


def _ars_titles(con: sqlite3.Connection) -> frozenset[int]:
    """The A.R.S. titles the compilations hold (1, 3-49): a cited number of another title ("99-514", Public Law
    99-514) is not a section of the A.R.S."""
    key = _file_key(con)
    got = _ARS_TITLES_CACHE.get(key) if key else None
    if got is None:
        try:
            got = frozenset(int(t) for (t,) in con.execute("SELECT DISTINCT title FROM coverage") if str(t).isdigit())
        except sqlite3.OperationalError as e:
            _schema_gap(e)
            got = frozenset()
        got = got or frozenset(range(1, 50))  # no compilation held: the titles' numbers
        if key:
            _ARS_TITLES_CACHE[key] = got
    return got


def get_amendments(
    con: sqlite3.Connection,
    bill: str | None = None,
    year_or_slug=None,
    chamber: str | None = None,
    strike_everything: bool | None = None,
    section: str | None = None,
    text: bool = True,
    max_chars: int = 6000,
    limit: int = 50,
    newest_first: bool = False,
    offset: int = 0,
    status: str | None = None,
    changes_only: bool = False,
) -> dict:
    """The amendments azleg.gov posted for a bill (1997 on), as adopted or as proposed: the chamber, the committee or the floor
    amendment's sponsor, whether it struck everything after the enacting clause, the A.R.S. sections it names (a number
    of no A.R.S. title, "99-514" for Public Law 99-514, is left out). ``changes_only`` keeps only the cites the
    amendment's own text says it amends, adds or repeals (and, with ``section``, only the amendments that change it)."""
    try:
        con.execute("SELECT 1 FROM bill_amendments LIMIT 0")
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", "This index has no amendments.")]}
    where, params = [], []
    if bill:
        where.append("bill = ?")
        params.append(_bill_param(bill))
    if year_or_slug is not None:
        y = str(year_or_slug)
        where.append("year = ?" if y.isdigit() else "session_slug = ?")
        params.append(int(y) if y.isdigit() else y)
    if chamber:
        where.append("chamber = ?")
        params.append(str(chamber).lower())
    st = None
    if status:
        st = str(status).strip().lower()
        st = {"offered": "proposed"}.get(st, st)  # the rows say 'proposed' for an amendment offered, not adopted
        if st not in ("adopted", "proposed"):
            return {"result": None, "coverage": {}, "caveats": [
                caveat("not_found", f"No amendment status {status!r}: each is 'adopted' or 'proposed'.")]}  # fmt: skip
        where.append("COALESCE(status, 'adopted') = ?")
        params.append(st)
    if strike_everything is not None:
        where.append("strike_everything = ?")
        params.append(int(bool(strike_everything)))
    if section:
        where.append("(' ' || cites || ' ') LIKE ?")
        params.append(f"% {section.strip()} %")
    if not where:
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", "Give a bill, a year, a session or a section.")]}
    sql = " FROM bill_amendments WHERE " + " AND ".join(where)
    order = (" ORDER BY year DESC, session_slug DESC, bill, chamber, id" if newest_first
             else " ORDER BY year, session_slug, bill, chamber, id")  # fmt: skip
    named = None  # with changes_only and a section: the amendments naming it, before its own text is read
    if changes_only and section:
        # whether an amendment changes the section is read from its text, so every amendment naming it is read
        # before the page is cut: matched counts those that change it, and a page is never emptied by the filter
        named = con.execute("SELECT COUNT(*)" + sql, params).fetchone()[0]
        sec = section.strip()
        ids = [i for i, blob in con.execute("SELECT id, body_z" + sql + order, params)
               if sec in _amendment_changes(unz(blob) if blob else "")]  # fmt: skip
        total = len(ids)
        page = ids[max(0, int(offset or 0)) :][: _limit(limit, 50, 500)]
        sql = f" FROM bill_amendments WHERE id IN ({','.join('?' * len(page))})" if page else " FROM bill_amendments WHERE 0"
        params = page
        page_params: list = []
    else:
        total = con.execute("SELECT COUNT(*)" + sql, params).fetchone()[0]
        page_params = [_limit(limit, 50, 500), max(0, int(offset or 0))]
    rows = _rows(
        con,
        "SELECT session_slug, year, bill, act_id, chamber, committee, floor_sponsor, strike_everything, cites, chars,"
        " body_z, file, source_url, COALESCE(status, 'adopted') AS status"
        + (", member_id" if (with_member := _has_column(con, "bill_amendments", "member_id")) else "")
        + (", committee_name" if _has_column(con, "bill_amendments", "committee_name") else "") + sql
        + order + (" LIMIT ? OFFSET ?" if page_params else ""),
        [*params, *page_params],
    )  # fmt: skip
    cut = 0
    titles = _ars_titles(con)
    person_of: dict = {}  # the floor sponsor's person (get_person), where the roster has one member of that surname
    if with_member and (ids := sorted({r["member_id"] for r in rows if r.get("member_id")})):
        try:
            person_of = dict(
                con.execute(
                    "SELECT pm.member_id, p.key FROM person_members pm JOIN persons p ON p.id = pm.person_id"
                    f" WHERE pm.member_id IN ({','.join('?' * len(ids))})",
                    ids,
                )
            )
        except sqlite3.OperationalError as e:
            _schema_gap(e)
    for r in rows:
        if with_member:
            r["floor_sponsor_person_id"] = person_of.get(r.pop("member_id"))
        if not r.get("committee_name"):  # the heading's name of the committee, only where one is known
            r.pop("committee_name", None)
        blob = r.pop("body_z")  # never returned as bytes, text or not
        r["strike_everything"] = bool(r["strike_everything"])
        r["cites"] = [c for c in (r["cites"] or "").split() if not c.split("-")[0].isdigit() or int(c.split("-")[0]) in titles]
        if changes_only:
            changed = _amendment_changes(unz(blob) if blob else "")
            r["cites"] = [c for c in r["cites"] if c in changed]
        body = unz(blob) if text else None
        if body is not None:
            r["text"], truncated = _truncate(body, max_chars, 0)
            cut += bool(truncated)
    extra: dict = {}
    if changes_only:
        extra["filtered"] = {
            "changes_only": "only the cites the amendment's text says it amends, adds or repeals"
            + ("; only the amendments that change the section (matched counts those; named counts all that name it)"
               if section else "")
        }  # fmt: skip
        if named is not None:
            extra["named"] = named
    years = [y for (y,) in con.execute("SELECT DISTINCT year FROM bill_amendments ORDER BY 1")]
    caveats = [
        caveat(
            "parser_recall",
            "The amendments azleg.gov posted as adopted (status 'adopted'), and those it posted as proposed (status "
            "'proposed': offered, not necessarily adopted), 1997 on, as captured from azleg.gov (most through the "
            "Wayback Machine; each with a link to its page). Committee or floor and the bill are read from the file's "
            "name and the amendment's heading; an amendment never captured, or a scanned PDF with no text, is "
            "missing. Adopted is not enacted: a later amendment or the final vote may undo it.",
        ),
    ]
    if cut:
        caveats.append(caveat("truncated", f"{cut} amendments cut at {max_chars} characters; raise the max_chars limit."))
    if total > max(0, int(offset or 0)) + len(rows):  # only where rows past this page were cut
        caveats.append(
            caveat(
                "truncated",
                f"{total} amendments match; {len(rows)} returned from {int(offset or 0)} "
                f"({'newest' if newest_first else 'oldest'} first): page on with a higher offset, or reverse the order (newest_first).",
            )
        )
    if not rows:
        said = not_covered(years, "amendments", asked_years(con, year_or_slug))
        caveats.append(caveat("not_found", said or f"No {st + ' ' if st else ''}amendment matches."))
    return {"result": rows or None, "coverage": {"years": years, "matched": total, **extra}, "caveats": caveats}


def get_bill_summaries(
    con: sqlite3.Connection,
    bill: str | None = None,
    year_or_slug=None,
    chamber: str | None = None,
    text: bool = True,
    max_chars: int = 6000,
    limit: int = 50,
) -> dict:
    """The staff's fact sheets of a bill (1997-2006), one for each stage it reached in each chamber."""
    try:
        con.execute("SELECT 1 FROM bill_summaries LIMIT 0")
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", "This index has no bill fact sheets.")]}
    where, params = [], []
    if bill:
        where.append("bill = ?")
        params.append(_bill_param(bill))
    if year_or_slug is not None:
        y = str(year_or_slug)
        where.append("year = ?" if y.isdigit() else "session_slug = ?")
        params.append(int(y) if y.isdigit() else y)
    if chamber:
        where.append("chamber = ?")
        params.append(str(chamber).lower())
    if not where:
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", "Give a bill, a year or a session.")]}
    sql = " FROM bill_summaries WHERE " + " AND ".join(where)
    total = con.execute("SELECT COUNT(*)" + sql, params).fetchone()[0]
    rows = _rows(
        con,
        "SELECT session_slug, year, bill, act_id, chamber, stage, date, title, chars, body_z, source_url" + sql
        + " ORDER BY year, session_slug, bill, chamber DESC, date IS NULL, date, id LIMIT ?",
        [*params, _limit(limit, 50, 500)],
    )  # fmt: skip
    cut = 0
    for r in rows:
        blob = r.pop("body_z")  # never returned as bytes, text or not
        body = unz(blob) if text else None
        if body is not None:
            r["text"], truncated = _truncate(body, max_chars, 0)
            cut += bool(truncated)
    years = [y for (y,) in con.execute("SELECT DISTINCT year FROM bill_summaries ORDER BY 1")]
    caveats = [
        caveat(
            "parser_recall",
            "The staff's fact sheets as azleg.gov posted them in 1997-2006 (Wayback's captures, each linked): staff's"
            " words, not the bill's, one for each stage a bill reached (its "
            "committee, Caucus and COW, as passed, as transmitted). A stage Wayback did not capture is missing. "
            "For an enacted bill, get_act gives the Summary of Legislation (1973 on).",
        ),  # fmt: skip
    ]
    if cut:
        caveats.append(caveat("truncated", f"{cut} fact sheets cut at {max_chars} characters; raise the max_chars limit."))
    if total > len(rows):
        caveats.append(caveat("truncated", f"{total} fact sheets match; {len(rows)} returned."))
    if not rows:
        said = not_covered(years, "fact sheets", asked_years(con, year_or_slug))
        caveats.append(caveat("not_found", said or "No fact sheet matches."))
    return {"result": rows or None, "coverage": {"years": years, "matched": total}, "caveats": caveats}


# --- Arizona Memory's Legislative Bill Files, 1969-1996 (azlex_tools.bill_files.facts) ------------------------------

BILL_FILES_SOURCE = (
    "From Arizona Memory's Legislative Bill Files (1969-1996): the files each chamber kept of its measures, as the "
    "State Archives filmed them, read by OCR (Tesseract) and, where two vision models read a page alike, by those. "
    "Each fact gives its confidence: high where two readings agree (the two vision models, or the House's and the "
    "Senate's files of the bill), medium where one OCR reading of typed text passed its test (a date within the "
    "session, a tally that fills the chamber's seats), low otherwise. Names, titles and committee codes are as printed "
    "(PE, GOVOP; DPA, PFCA, C&P). An outcome of unknown means no form read gives it; a measure no file holds is missing. "
    "The act check compares the file's outcome and chapter with the session law: a difference is listed, not mended."
)
# the forms each span of years holds, and what each gives (the bench of 2026-11-28; the vision readings fill more)
BILL_FILE_FORMS = (
    "1969-1970: the Senate's files only; the printed jackets give titles and sponsors, their status forms were left "
    "blank, so no outcomes. 1971-1975: the House's record of each House bill, handwritten, read by two vision models "
    "(chapter, the Governor's action, readings and tallies where both agree), and the jackets' sponsors. 1975-1982: "
    "the Senate's typed record of each measure it received (sponsors of Senate measures, title, committee reports, "
    "floor votes, the Governor's action). 1979-1980: the House clerk's cover memo of each file (the outcome, the "
    "chapter). 1983-1996: the Senate's history report of each measure it received, and the House's in 1983 and "
    "1992-1996 (sponsors, short title, committees and their votes, floor votes, transmittals, the Governor's action, "
    "chapter). 1976-1995: the House form's typed head (sponsors, short title); its handwritten entries wait for the "
    "vision readings."
)


def _bill_files_held(con: sqlite3.Connection) -> bool:
    return _table(con, "bill_files")


def _bill_files_hint(con: sqlite3.Connection, year_or_slug, bill: str | None = None) -> str:
    """Where the bill files (opt-in) hold measures of the years asked for (or that bill): a sentence saying how many
    and to ask with bill_files=True; "" where they hold none or none were asked for."""
    where, params = _years_where("b", year_or_slug)
    if not where or not _bill_files_held(con):
        return ""
    if bill:
        where.append("b.bill = ?")
        params.append(_bill_param(bill))
    n = con.execute("SELECT COUNT(*) FROM bill_files b WHERE " + " AND ".join(where), params).fetchone()[0]
    if not n:
        return ""
    held = _bill_param(bill) if bill else f"{n:,} measure{'s' if n != 1 else ''}"
    return (
        f"Arizona Memory's bill files hold {held} of {year_or_slug}, with the sponsors and outcomes they print: ask "
        "again with bill_files=True."
    )


def bill_files_coverage(con: sqlite3.Connection, year_or_slug=None) -> dict:
    """By year: the measures the bill files hold and how many of each fact were read."""
    where, params = _years_where("b", year_or_slug)
    w = (" WHERE " + " AND ".join(where)) if where else ""
    # the files with a sponsor or an event, each list read once (DISTINCT over the same years), not once a file: an index
    # built before bill_file_sponsors(bill_file_id) was indexed has none to look a file up by, and a correlated EXISTS
    # there scanned all of that table for every file (about 3 s a call for a year of 1969-1996)
    sw, sp = _years_where("s", year_or_slug)
    ew, ep = _years_where("e", year_or_slug)
    by_year: dict = {}
    for r in con.execute(
        "SELECT b.year, COUNT(*), SUM(b.title IS NOT NULL), SUM(b.outcome IS NOT NULL AND b.outcome <> 'unknown'),"
        " SUM(b.chapter IS NOT NULL), SUM(b.signed_date IS NOT NULL), SUM(fs.id IS NOT NULL), SUM(fe.id IS NOT NULL)"
        " FROM bill_files b"
        " LEFT JOIN (SELECT DISTINCT s.bill_file_id AS id FROM bill_file_sponsors s"
        f"{(' WHERE ' + ' AND '.join(sw)) if sw else ''}) fs ON fs.id = b.id"
        " LEFT JOIN (SELECT DISTINCT e.bill_file_id AS id FROM bill_file_events e"
        f"{(' WHERE ' + ' AND '.join(ew)) if ew else ''}) fe ON fe.id = b.id"
        f"{w} GROUP BY b.year ORDER BY b.year",
        [*sp, *ep, *params],
    ):
        by_year[r[0]] = dict(zip(("measures", "title", "outcome", "chapter", "signed_date", "sponsors", "events"), r[1:]))
    return {"bill_files_by_year": by_year, "bill_file_forms": BILL_FILE_FORMS}


def _bill_file_rows(con: sqlite3.Connection, where: list[str], params: list) -> list[dict]:
    w = " AND ".join(where) if where else "1"
    rows = _rows(
        con,
        "SELECT b.id, b.session_slug, b.year, b.bill, b.chamber, b.title, b.title_confidence, b.title_source, b.title_now,"
        " b.outcome, b.outcome_printed, b.outcome_confidence, b.outcome_source, b.last_event, b.chapter,"
        " b.chapter_confidence, b.chapter_source, b.signed_date, b.signed_confidence, b.signed_source, b.act_id,"
        " b.act_check, b.act_note, b.signed_check, b.journal_check, b.files, b.notes"
        f" FROM bill_files b WHERE {w} ORDER BY b.year, b.session_slug, b.bill",
        params,
    )
    for r in rows:
        r["files"] = [
            {**f, "source_url": f"https://azmemory.azlibrary.gov/nodes/view/{f['node_id']}"}
            for f in json.loads(r["files"] or "[]")
        ]
        r["notes"] = json.loads(r["notes"]) if r["notes"] else []
    return rows


def _bill_file_sponsors(con: sqlite3.Connection, ids: list[int]) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = collections.defaultdict(list)
    person = _table(con, "person_members")
    join = " LEFT JOIN person_members pm ON pm.member_id = s.member_id LEFT JOIN persons p ON p.id = pm.person_id"
    for i in range(0, len(ids), 500):
        chunk = ids[i : i + 500]
        for r in _rows(
            con,
            "SELECT s.bill_file_id, s.name, s.role, s.position, s.chamber, s.member_id, m.name AS member,"
            + (" p.key AS person_id," if person else " NULL AS person_id,")
            + " s.confidence, s.source FROM bill_file_sponsors s LEFT JOIN members m ON m.id = s.member_id"
            + (join if person else "")
            + f" WHERE s.bill_file_id IN ({','.join('?' * len(chunk))}) ORDER BY s.bill_file_id, s.position",
            chunk,
        ):
            out[r.pop("bill_file_id")].append(r)
    return out


def _bill_file_block(r: dict, sponsors: list[dict]) -> dict:
    """A bill file's facts as get_bills gives them beside a measure."""
    return {
        "title": r["title"],
        "title_confidence": r["title_confidence"],
        "sponsors": [s["name"] for s in sponsors],
        "outcome": r["outcome"],
        "outcome_printed": r["outcome_printed"],
        "outcome_confidence": r["outcome_confidence"],
        "last_event": r["last_event"],
        "chapter": r["chapter"],
        "chapter_confidence": r["chapter_confidence"],
        "signed_date": r["signed_date"],
        "signed_confidence": r["signed_confidence"],
        "act_check": r["act_check"],
        "act_note": r["act_note"],
        "files": [f["node_id"] for f in r["files"]],
    }


def _add_bill_files(con: sqlite3.Connection, year_or_slug, bills: dict) -> None:
    """get_bills's rows with each measure's bill file (``bill_file``), and a row for each measure only a file names;
    the title and prime sponsor filled from the file where no other source gives them (``title_source`` then
    "bill_files"). The index's own outcome is kept: the file's is under bill_file."""
    where, params = _years_where("b", year_or_slug)
    for r in bills.values():
        r["bill_file"] = None
    if not where or not _bill_files_held(con):
        return
    rows = _bill_file_rows(con, where, params)
    sponsors = _bill_file_sponsors(con, [r["id"] for r in rows])
    for r in rows:
        sp = sponsors.get(r["id"], [])
        row = bills.setdefault((r["session_slug"], r["bill"]), {
            "session_slug": r["session_slug"], "year": r["year"], "bill": r["bill"], "chamber": r["chamber"],
            "title": None, "title_source": None, "prime_sponsor": None, "outcome": None, "act_id": None,
            "chapter": None, "line_item_veto": False, "has_versions": False, "has_floor_votes": False,
            "has_fiscal_note": False, "bill_file": None,
        })  # fmt: skip
        row["bill_file"] = _bill_file_block(r, sp)
        if not row["title"] and r["title"]:
            row["title"], row["title_source"] = r["title"], "bill_files"
        if not row["prime_sponsor"] and sp:
            first = next((s for s in sp if s["role"] == "prime"), sp[0])
            row["prime_sponsor"] = {"name": first["name"], "member_id": first["member_id"], "person_id": first["person_id"]}


def get_bill_file(con: sqlite3.Connection, bill: str, year_or_slug) -> dict:
    """One measure's bill file (1969-1996): its facts, sponsors and events, each with its confidence and source."""
    if not _bill_files_held(con):
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", "This index holds no bill files.")]}
    b = _bill_param(bill)
    where, params = _years_where("b", year_or_slug)
    if not b or not where:
        return {
            "result": None,
            "coverage": {},
            "caveats": [caveat("not_found", "Give a bill and a year or session (1969-1996).")],
        }
    rows = _bill_file_rows(con, [*where, "b.bill = ?"], [*params, b])
    coverage = bill_files_coverage(con, year_or_slug)
    if not rows:
        return {
            "result": None,
            "coverage": coverage,
            "caveats": [
                caveat(
                    "not_found",
                    f"No bill file of {b} in {year_or_slug}. The files cover 1969-1996, the measures a chamber kept a "
                    "file of; a measure is missing where neither chamber's file survives or was filmed.",
                )
            ],
        }
    sponsors = _bill_file_sponsors(con, [r["id"] for r in rows])
    for r in rows:
        fid = r.pop("id")
        r["sponsors"] = sponsors.get(fid, [])
        r["events"] = _rows(
            con,
            "SELECT date, chamber, event, committee, action, yes, no, not_voting, excused, counts, counts_confidence,"
            " confidence, source, floor_vote_id, floor_vote_check FROM bill_file_events WHERE bill_file_id = ?"
            " ORDER BY date IS NULL, date, id",
            (fid,),
        )
    caveats = [caveat("ocr_text", BILL_FILES_SOURCE)]
    # a floor count the journal's roll call that day contradicts: the journal's is the record (a human reviewer read
    # 20 such pairs against the journals' pages and found the journal right in all 20), the file's kept, marked low;
    # not where the journal's own counts are in doubt (its vote's checks: "137 printed, 37 named", 1989 SB1312)
    against = []
    for r in rows:
        for e in r["events"]:
            if (e.get("floor_vote_check") or "").startswith("differs"):
                doubt = con.execute("SELECT checks FROM floor_votes WHERE id = ?", (e["floor_vote_id"],)).fetchone()
                if doubt and doubt[0]:
                    continue
                e["counts_confidence"] = "low"
                against.append(f"{r['bill']} {e['chamber']} {e['event']} {e['date']} ({e['counts']}; {e['floor_vote_check']})")
    if against:
        caveats.append(
            caveat(
                "ocr_text",
                "The file's floor count and the journal's roll call that day disagree: "
                + "; ".join(against)
                + ". The journal's count is the record (floor_vote_id names its vote); the file's reading is kept, its"
                " counts_confidence low.",
            )
        )
    differ = [r for r in rows if r["act_check"] in ("chapter differs", "another bill's chapter", "no act", "act exists")]
    if differ:
        caveats.append(
            caveat(
                "ocr_text",
                "The file and the session laws disagree: "
                + "; ".join(f"{r['bill']}: {r['act_note']}" for r in differ)
                + ". The session law is the record; the file's reading is kept as read.",
            )
        )
    return {"result": {"bill_files": rows, "count": len(rows)}, "coverage": coverage, "caveats": caveats}


def _bill_file_sponsorships(
    con: sqlite3.Connection, year_or_slug, bill: str | None, name: str | None, person_id: str | None, limit: int
) -> list[dict]:
    """get_sponsors's rows from the bill files: the same filters, the names as printed."""
    if not _bill_files_held(con):
        return []
    where, params = _years_where("s", year_or_slug)
    if bill:
        where.append("s.bill = ?")
        params.append(_bill_param(bill))
    for w in fold(name or "").split():
        where.append("(LOWER(s.name) LIKE ? OR m.name_key LIKE ?)")
        params += [f"%{w}%", f"%{w}%"]
    if person_id:
        _, ids = _person_members(con, person_id)
        where.append(f"s.member_id IN ({','.join('?' * len(ids)) or 'NULL'})")
        params += ids
    if not where:
        return []
    person = _table(con, "person_members")
    join = " LEFT JOIN person_members pm ON pm.member_id = s.member_id LEFT JOIN persons p ON p.id = pm.person_id"
    rows = _rows(
        con,
        "SELECT s.session_slug, s.bill AS measure, b.act_id, s.name AS printed, m.name AS member, s.member_id,"
        + (" p.key AS person_id," if person else " NULL AS person_id,")
        + " s.role, s.position, b.chapter, b.outcome, b.title, s.chamber, s.confidence, s.source"
        " FROM bill_file_sponsors s JOIN bill_files b ON b.id = s.bill_file_id LEFT JOIN members m ON m.id = s.member_id"
        + (join if person else "")
        + " WHERE "
        + " AND ".join(where)
        + " ORDER BY s.session_slug, s.bill, s.position LIMIT ?",
        [*params, limit],
    )
    for r in rows:
        r["source"] = "Arizona Memory's bill files: " + (r["source"] or "")
        for k in ("act_id", "chapter", "member", "member_id", "person_id"):
            if r.get(k) is None:
                r.pop(k, None)
    return rows


# --- the Attorney General's opinions ---------------------------------------------------------------------------------

POOR_OCR = 80  # mean word confidence under which an opinion's OCR is poor: most of the 1933-1955 carbon copies
OPINION_COLS = (
    "o.id, o.number, o.number_printed, o.request_number, o.date, o.year, o.years_from, o.years_to, o.attorney_general,"
    " o.title, o.status, o.variant, o.amended, o.source, o.text_from, o.confidence, o.pages, o.url, o.wayback_url,"
    " o.node_id, o.azmemory_url, o.citation, o.rights, o.chars"
)


def _opinion_extra_cols(con: sqlite3.Connection) -> str:
    """The columns an index built from 2026-11-30 adds: why the text ships (rights_basis), and the pages read under 70
    and the pages a human reviewer read (low_pages, reviewed_pages: for the caveats, not the rows)."""
    return "".join(f", o.{c}" for c in ("rights_basis", *_OPINION_PAGE_LISTS, "also_at") if _has_column(con, "opinions", c))


_OPINION_PAGE_LISTS = ("low_pages", "reviewed_pages")


def _opinion_also_at(rows: list[dict]) -> None:
    """``also_at``: the links of other Arizona Memory items holding the same letter (an index from 2026-12-05), only on
    a row that has them."""
    for r in rows:
        if "also_at" in r:
            v = r.pop("also_at")
            if v:
                r["also_at"] = json.loads(v)


_EARLIER_COLS = ("earlier_act_id", "earlier_reason")  # an index built from 2026-12-05 (tag_earlier_sections)


def _opinion_low_pages(rows: list[dict]) -> None:
    for r in rows:
        for k in _OPINION_PAGE_LISTS:
            if isinstance(r.get(k), str):
                r[k] = json.loads(r[k])


def _opinion_section(section) -> tuple[str, str] | None:
    """(section, code) of a section asked for: "A.R.S. 13-431" -> ("13-431", "ars"); the 1939 Code's "AC1939 38-502" ->
    ("38-502", "code1939"); None when it is neither."""
    if (old := normalize_old_code(section)) and old.startswith("AC1939 "):
        return old.split(" ", 1)[1], "code1939"
    sec = normalize_section(section)
    return (sec, "ars") if sec else None


def _opinion_caveats(rows: list[dict]) -> list[dict]:
    """What every list of opinions says: advice, not law; a cite is a mention; OCR text and the poor scans; the 1939
    Code's numbers; withdrawn and pending rows."""
    out = [
        caveat(
            "opinion_advisory",
            "An Attorney General opinion is advice to the official who asked: it is not binding law, and a court may "
            "decide otherwise. A section listed among an opinion's cites is one its text mentions, found by "
            "pattern, not a holding about that section; read the opinion before saying what it concluded.",
        )
    ]
    # an index built before 2026-11-30 marks Arizona Memory's text "not released": read by OCR all the same
    ocr = [r for r in rows if (r.get("text_from") or "").startswith(("ocr", "not released"))]
    if ocr:
        confs = [r["confidence"] for r in ocr if r.get("confidence") is not None]
        conf = (
            ""
            if not confs
            else f", with a mean word confidence of {min(confs):g}"
            if min(confs) == max(confs)
            else f", with mean word confidences from {min(confs):g} to {max(confs):g}"
        )
        whose = "One opinion's text was" if len(ocr) == 1 else f"{len(ocr)} of these opinions' texts were"
        out.append(
            caveat(
                "ocr_text",
                f"{whose} read by machine (Tesseract OCR) from a scan (Arizona Memory's copies, and azag.gov's "
                f"scanned PDFs){conf}, and the sections cited were found in that reading: check the scan before "
                "quoting a word, a number or a date.",
            )
        )
    low = [r for r in rows if r.get("low_pages")]
    if low:
        out.append(
            caveat(
                "ocr_text",
                f"{'One opinion has' if len(low) == 1 else f'{len(low)} of these opinions have'} pages read with a "
                f"confidence under {ag_opinions.LOW_PAGE}, whose text is likely wrong in places: read by machine; check "
                "the scan before quoting.",
                low_pages={str(r.get("number") or r.get("node_id") or r.get("title")): r["low_pages"] for r in low[:50]},
            )
        )
    human = [r for r in rows if r.get("reviewed_pages")]
    if human:
        out.append(
            caveat(
                "ocr_text",
                f"{'One opinion has' if len(human) == 1 else f'{len(human)} of these opinions have'} pages a human "
                "reviewer read against the scan, in place of the machine's reading (listed by page).",
                reviewed_pages={
                    str(r.get("number") or r.get("node_id") or r.get("title")): r["reviewed_pages"] for r in human[:50]
                },
            )
        )
    poor = [r for r in rows if r.get("confidence") is not None and r["confidence"] < POOR_OCR]
    if poor:
        out.append(
            caveat(
                "ocr_text",
                f"{len(poor)} of these opinions were read from poor scans (a mean OCR confidence under {POOR_OCR}, as "
                "for most of the 1933-1955 carbon copies): their text, dates and the sections found in them may be "
                "misread, and a cite may be missing.",
                poor=[r.get("number") or r.get("node_id") or r.get("title") for r in poor][:50],
            )
        )
    if any(r.get("code1939_cites") for r in rows) or any((r.get("year") or 9999) < ag_opinions.ARS_FROM for r in rows):
        out.append(
            caveat(
                "older_code",
                "Opinions before 1956 cite the 1939 Code (its sections are numbered like the A.R.S.'s, but are other "
                "provisions): those cites are listed apart, marked 1939 Code, and are not A.R.S. sections.",
            )
        )
    counsel = [r for r in rows if str(r.get("node_id") or "") in ag_opinions.HIGHWAY_COUNSEL]
    if counsel:
        which = "This letter was" if len(counsel) == 1 else f"{len(counsel)} of these letters were"
        out.append(
            caveat(
                "opinion_advisory",
                f"{which} written by H. A. Elliott, special counsel to the Highway Department, not by the Attorney "
                "General, and filed in the Attorney General's collections; the Attorney General shown is the one in office "
                "at the time.",
                highway_counsel=[r.get("node_id") for r in counsel][:50],
            )
        )
    withdrawn = [r.get("number") or r.get("title") for r in rows if r.get("status") == "withdrawn"]
    if withdrawn:
        out.append(
            caveat(
                "opinion_advisory",
                f"Withdrawn: {', '.join(map(str, withdrawn[:20]))}. A withdrawn opinion no longer states the Attorney "
                "General's view; look for the opinion that superseded it.",
            )
        )
    if any(r.get("status") == "pending" for r in rows):
        out.append(
            caveat(
                "opinion_advisory",
                "A row with status pending is a request azag.gov lists as not yet answered: there is no opinion to cite.",
            )
        )
    return out


def get_opinions(
    con: sqlite3.Connection,
    number: str | None = None,
    section: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    query: str | None = None,
    limit: int = 50,
    include_text: bool = False,
    max_chars: int = 8000,
) -> dict:
    """The Attorney General's opinions: azag.gov's (1994 on) and the Arizona Memory Project's (node 41; dated from 1894), by
    number, by an A.R.S. section cited, by years, or by words of the title and text."""
    try:
        n_all, lo_all, hi_all = con.execute("SELECT COUNT(*), MIN(year), MAX(year) FROM opinions").fetchone()
        by_source = {k or "none (no text held)": v for k, v in con.execute(
            "SELECT source, COUNT(*) FROM opinions GROUP BY source ORDER BY 2 DESC")}  # fmt: skip
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", "This index has no Attorney General opinions.")]}
    coverage: dict = {"opinions": n_all, "years": [lo_all, hi_all], "by_source": by_source}
    where, params = [], []
    if number:
        s = str(number).strip()
        if re.match(r"(?i)^\W*R\s?\d{2}-\d{3}", s):
            where.append("o.request_number = ?")
            params.append(ag_opinions.request_number(s))
        else:
            wanted = ag_opinions.numbers_for(s) or [s]
            where.append(f"(o.number IN ({','.join('?' * len(wanted))}) OR o.number_printed = ?)")
            params += [*wanted, s]
    sec = None
    if section:
        sec = _opinion_section(section)
        if not sec:
            return {"result": None, "coverage": coverage,
                    "caveats": [caveat("not_found", f"{section!r} is not an A.R.S. section number")]}  # fmt: skip
        where.append("o.id IN (SELECT opinion_id FROM opinion_cites WHERE section = ? AND code = ?)")
        params += list(sec)
    if year_from is not None or year_to is not None:
        lo = int(year_from) if year_from is not None else 0
        hi = int(year_to) if year_to is not None else 9999
        # an item with no date read is kept where its collection's years meet the span
        where.append("(o.year BETWEEN ? AND ? OR (o.year IS NULL AND o.years_from <= ? AND o.years_to >= ?))")
        params += [lo, hi, hi, lo]
    ranked = bool(query and str(query).strip())
    if ranked:  # the best matches first (FTS5's rank), not the oldest
        where.append("o.id IN (SELECT rowid FROM fts_opinions WHERE fts_opinions MATCH ?)")
        params.append(_fts_query(str(query)))
    if not where:
        return {"result": None, "coverage": coverage,
                "caveats": [caveat("not_found", "Give a number, a section, a span of years or a query.")]}  # fmt: skip
    sql = " FROM opinions o WHERE " + " AND ".join(where)
    try:
        total = con.execute("SELECT COUNT(*)" + sql, params).fetchone()[0]
        rows = _rows(
            con,
            f"SELECT {OPINION_COLS}{_opinion_extra_cols(con)}{', o.body_z' if include_text else ''}"
            + (
                " FROM opinions o JOIN (SELECT rowid AS rid, rank FROM fts_opinions WHERE fts_opinions MATCH ?) f"
                " ON f.rid = o.id WHERE " + " AND ".join(where) + " ORDER BY f.rank, o.id LIMIT ?"
                if ranked
                else sql + " ORDER BY o.year IS NULL, o.year, o.date, o.number, o.id LIMIT ?"
            ),
            [*([params[-1]] if ranked else []), *params, _limit(limit, 50, 500)],
        )
    except sqlite3.OperationalError as e:
        if not _FTS_INPUT.search(str(e)):
            raise
        return {"result": None, "coverage": coverage, "caveats": [caveat("not_found", f"The query could not be read: {e}")]}
    _opinion_low_pages(rows)
    _opinion_also_at(rows)
    cites: dict[int, list[tuple]] = {}
    if rows:
        ids = [r["id"] for r in rows]
        tagged = all(_has_column(con, "opinion_cites", k) for k in _EARLIER_COLS)
        for oid, s, code, found, act_id, reason in con.execute(
            f"SELECT opinion_id, section, code, found_in, {'earlier_act_id, earlier_reason' if tagged else 'NULL, NULL'}"
            f" FROM opinion_cites WHERE opinion_id IN ({','.join('?' * len(ids))}) ORDER BY rowid",
            ids,
        ):
            cites.setdefault(oid, []).append((s, code, found, act_id, reason))
    cut = earlier = 0
    for r in rows:
        r["amended"] = bool(r["amended"])
        mine = cites.get(r.pop("id"), [])
        r["cites"] = [c[0] for c in mine if c[1] == "ars"]
        if old := [c[0] for c in mine if c[1] == "code1939"]:
            r["code1939_cites"] = old
        if former := [c[0] for c in mine if c[1] == "ars" and c[4]]:
            r["cites_of_earlier_sections"] = former  # numbers in cites whose section then was another
        if sec:
            r["cite_found_in"] = next((c[2] for c in mine if (c[0], c[1]) == sec), None)
            mark = next((c for c in mine if (c[0], c[1]) == sec and c[4]), None)
            if mark and (words := _earlier_words(con, sec[0], mark[3], mark[4])):
                r["cites_earlier_section"] = words
                earlier += 1
        if include_text:
            blob = r.pop("body_z")
            r["text"] = None
            if blob:
                r["text"], truncated = _truncate(unz(blob), max_chars, 0)
                cut += bool(truncated)
    caveats = _opinion_caveats(rows)
    if earlier:
        caveats.append(_earlier_caveat(sec[0] if sec else None, earlier))
    if any(r.get("cites_of_earlier_sections") for r in rows):
        caveats.append(
            caveat(
                "number_reused",
                "Some numbers an opinion cites then held an earlier section, and each opinion lists them: the "
                "section held under each now was added, renumbered there or its title replaced after the opinion's date "
                "(or the number is misread).",
            )
        )
    for r in rows:
        for k in _OPINION_PAGE_LISTS:
            r.pop(k, None)  # said in the ocr_text caveats
    if cut:
        whose = "One opinion's" if cut == 1 else f"{cut} opinions'"
        caveats.append(
            caveat(
                "truncated",
                f"{whose} text is shortened to {int(max_chars):,} characters here; the link opens it in full.",
            )
        )
    if total > len(rows):
        caveats.append(
            caveat(
                "truncated",
                f"{total} opinions match; the first {len(rows)} are shown. Narrow the search to see the rest.",
            )
        )
    if not rows:
        caveats.append(caveat("not_found", "No opinion matches."))
    coverage["matched"] = total
    return {"result": rows or None, "coverage": coverage, "caveats": caveats}


def _earlier_words(con: sqlite3.Connection, sec: str, act_id: int | None, reason: str | None) -> str | None:
    """What an opinion's cite of an earlier section with this number is, in words (the index's tag_earlier_sections)."""
    if not reason:
        return None
    a = con.execute(
        "SELECT id, year, chapter, bill, kind, session_slug, signed_date FROM acts WHERE id = ?", (act_id,)
    ).fetchone()
    by = _act_label(con, dict(a)) if a else "A later act"
    when = f" on {a['signed_date']}" if a and a["signed_date"] else ""
    did = {
        "title replaced": f"{by} replaced all of title {sec.split('-')[0]}{when}",
        "renumbered": f"{by} renumbered another section to {sec}{when}",
    }.get(reason, f"{by} added the {sec} held now{when}")
    return f"cites an earlier section that had this number: {did}, after this opinion's date (or the number is misread)"


def _earlier_caveat(sec: str | None, n: int) -> dict:
    whose = "One of these opinions" if n == 1 else f"{n} of these opinions"
    return caveat(
        "number_reused",
        f"{whose} {'is' if n == 1 else 'are'} dated before the act that put the section held now under "
        f"{sec or 'a number they cite'}: each cites an earlier section that had this number (or a misread number), "
        "not the section held now, and each such cite says so.",
    )


def _opinions_citing(con: sqlite3.Connection, section: str, out: dict, cap: int = 200) -> None:
    """get_section_history's ``opinions``: the opinions whose text cites the section (number, date, title, status), and
    the caveats that go with them."""
    sec = _opinion_section(section)
    if not sec:
        return
    try:
        rows = _rows(
            con,
            "SELECT o.number, o.number_printed, o.date, o.year, o.attorney_general, o.title, o.status, o.source,"
            " o.text_from, o.confidence, o.url, o.citation, c.found_in"
            + "".join(f", o.{k}" for k in _OPINION_PAGE_LISTS if _has_column(con, "opinions", k))
            + "".join(f", c.{k}" for k in _EARLIER_COLS if _has_column(con, "opinion_cites", k))
            + " FROM opinion_cites c"
            " JOIN opinions o ON o.id = c.opinion_id WHERE c.section = ? AND c.code = ?"
            " ORDER BY o.year IS NULL, o.year, o.date, o.number",
            sec,
        )
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        out["result"]["opinions"] = None
        out["caveats"].append(caveat("not_found", "This index has no Attorney General opinions."))
        return
    _opinion_low_pages(rows)
    caveats = _opinion_caveats(rows) if rows else []
    earlier = 0
    for r in rows:
        for k in _OPINION_PAGE_LISTS:
            r.pop(k, None)  # said in the ocr_text caveats
        act_id, reason = r.pop("earlier_act_id", None), r.pop("earlier_reason", None)
        if words := _earlier_words(con, sec[0], act_id, reason):
            r["cites_earlier_section"] = words
            earlier += 1
    if earlier:
        caveats.append(_earlier_caveat(sec[0], earlier))
    out["result"]["opinions"] = rows[:cap]
    if len(rows) > cap:
        out["caveats"].append(caveat("truncated", f"{len(rows)} opinions cite {sec[0]}; the first {cap} by date are listed."))
    out["caveats"] += caveats


# --- scheduled repeals -------------------------------------------------------------------------------------------------

# the compilation's own note under a section's heading: "(Rpld. 1/1/27)", "(Rpld. 7/1/2030.)", "(Conditionally Rpld.)",
# "(Conditionally Rpld. Delayed Rpld.)"
_PRINTED_REPEAL = re.compile(
    r"^\(\s*(Conditionally\s+)?Rpld\.?\s*(?:(\d{1,2})/(\d{1,2})/(\d{4}|\d{2}))?\.?\s*(?:Delayed\s+Rpld\.?)?\s*\)", re.M
)
PRINTED_SOURCE = "printed in the heading"
_UNIT = re.compile(r"^Title\s+(\d+),\s*Ch\.\s*([\dA-Z.]+)(?:,\s*Art\.\s*([\dA-Z.]+))?", re.I)


def printed_repeal(body: str | None, compilation_year: int) -> dict | None:
    """The repeal a section's text prints under its heading, within its first lines: {date, conditional, printed}; a
    two-digit year is the century nearest the compilation ("1/1/94" in 1997 is 1994, "7/1/35" in 2026 is 2035)."""
    head = "\n".join((body or "").splitlines()[:6])
    m = _PRINTED_REPEAL.search(head)
    if not m:
        return None
    date = None
    if m[4]:
        y = int(m[4])
        if y < 100:
            y = min((1900 + y, 2000 + y), key=lambda c: abs(c - compilation_year))
        try:
            date = dt.date(y, int(m[2]), int(m[3])).isoformat()
        except ValueError:
            date = None
    return {"date": date, "conditional": bool(m[1]), "printed": m[0]}


UNIT_YEARS = 3  # a chapter's sections are those placed in it by a compilation this many years before the list, or later


def _unit_sections(con: sqlite3.Connection, citation: str, edition: int | None) -> list[str]:
    """The sections of a title's chapter or article ("Title 36, Ch. 29, Art. 6"), each by its own newest snapshot, from
    a few years before the list on (36-1803 to 36-1807 are in the 2024 compilation's chapter 16, though the 2026 one
    lists only 36-1801 and 36-1802); a section moved out of the unit since is not in it."""
    m = _UNIT.match(citation or "")
    if not m:
        return []
    where, params = "v.title = ? AND v.chapter = ?", [int(m[1]), m[2]]
    if m[3]:
        where += " AND v.article = ?"
        params.append(m[3])
    since = (edition or dt.date.today().year) - UNIT_YEARS
    rows = con.execute(
        f"SELECT DISTINCT v.section FROM section_versions v WHERE {where} AND v.compilation_year >= ?"
        " AND v.compilation_year = (SELECT MAX(w.compilation_year) FROM section_versions w WHERE w.section = v.section)",
        [*params, since],
    )
    return sorted((r[0] for r in rows), key=_num_key)


def _date_bound(value, end: bool) -> str | None:
    if value is None or str(value).strip() == "":
        return None
    s = str(value).strip()
    if re.fullmatch(r"\d{4}", s):
        return f"{s}-12-31" if end else f"{s}-01-01"
    dt.date.fromisoformat(s)  # a ValueError for anything else
    return s


def _newest_headings(con: sqlite3.Connection, sections: list[str]) -> dict[str, str | None]:
    heads: dict[str, str | None] = {}
    for i in range(0, len(sections), 500):
        part = sections[i : i + 500]
        for s, h in con.execute(
            "SELECT section, heading FROM section_versions v WHERE section IN (" + ",".join("?" * len(part)) + ")"
            " AND compilation_year = (SELECT MAX(compilation_year) FROM section_versions w WHERE w.section = v.section)",
            part,
        ):
            heads[s] = h
    return heads


def _spelled_unit(citation: str) -> str:
    """Council's "Title 38, Ch. 6, Art. 1" as the rest of the answers write it: "title 38, chapter 6, article 1"."""
    out = re.sub(r"\bCh\.\s*", "chapter ", citation)
    out = re.sub(r"\bArt\.\s*", "article ", out)
    return re.sub(r"^Title\b", "title", out)


def get_scheduled_repeals(
    con: sqlite3.Connection,
    date_from: str | None = None,
    date_to: str | None = None,
    title: int | None = None,
    limit: int = 200,
) -> dict:
    """The sections set to be repealed, by date: Legislative Council's Statutory Delayed Repeals (a section, or every
    section of a chapter or article it lists), and the sections whose newest text prints a repeal under its heading
    that Council's list does not hold."""
    try:
        council = _rows(
            con,
            "SELECT number, kind, citation, et_seq, date, condition, act_citation, subject, edition, source, source_url"
            " FROM delayed_repeals ORDER BY id",
        )
    except sqlite3.OperationalError as e:
        _schema_gap(e)
        return {"result": None, "coverage": {}, "caveats": [caveat("not_found", "This index has no scheduled repeals.")]}
    try:
        lo, hi = _date_bound(date_from, False), _date_bound(date_to, True)
    except ValueError:
        return {"result": None, "coverage": {},
                "caveats": [caveat("not_found", "Give the dates as years (2027) or days (2027-07-01).")]}  # fmt: skip
    newest: dict[str, tuple[int, str]] = {}  # the newest text of each section that mentions a repeal
    for s, y, b in con.execute("SELECT section, compilation_year, body FROM fts_sections WHERE fts_sections MATCH 'Rpld'"):
        newest[s] = (int(y), b)
    printed = {s: (y, p) for s, (y, b) in newest.items() if (p := printed_repeal(b, y))}
    editions = sorted({(r["edition"], r["source"]) for r in council if r["edition"]}, reverse=True)
    through = editions[0][0] if editions else dt.date.today().year - 1
    covered: set[str] = set()
    rows: list[dict] = []
    cancelled_out: list[dict] = []
    enactments = 0
    for r in council:
        if r["kind"] == "conditional":  # part III: a statute in effect once a condition is met, not a repeal
            enactments += 1
            covered.add(r["number"])
            continue
        moved, undone, amended, amends, cancelled = _repeal_changed_since(con, r)
        if cancelled:  # 26-107, 38-672, 38-673, 38-961: no longer scheduled
            cancelled_out.append({"citation": r["citation"], "date": r["date"], "undone_by": undone})
            continue
        unit = _unit_sections(con, r["citation"], r["edition"]) if r["et_seq"] else []
        sections = list(dict.fromkeys([r["number"], *unit]))
        for s in sections:
            covered.add(s)
            date, stale, council_date, date_source = r["date"], amended, None, None
            # a later act that states the date decides over Council's (31-291: July 1, 2026 in the list, after June 30,
            # 2029 by Laws 2025 ch. 229 sec. 3)
            if date and not undone and (mv := _moved_repeal_date(con, amends, s, r["citation"])):
                stale = []
                if mv[0] != date:
                    date, council_date, date_source = mv[0], date, mv[1]
            row = {
                "section": s, "date": date, "kind": "repeal" if r["date"] else "conditional_repeal",
                "condition": r["condition"] or None, "citation": r["citation"], "act_citation": r["act_citation"],
                "subject": r["subject"] or None, "source": r["source"], "source_url": r["source_url"],
                "edition": r["edition"], "changed_since": moved, "undone_by": undone,
                "date_changed_by": stale, "council_date": council_date, "date_source": date_source,
            }  # fmt: skip
            if s in printed and printed[s][0] >= (r["edition"] or through) - UNIT_YEARS:  # not an old snapshot's
                y, p = printed[s]
                row["printed"] = p["printed"]
                # a text as new as Council's list that prints another date: one of the two is behind an act
                if p["date"] and date and p["date"] != date and y >= (r["edition"] or through):
                    row["printed_date"] = p["date"]
            rows.append(row)
    completeness: dict[int, dict] = {}

    def not_listed(s: str, y: int | None) -> int | None:
        """A later whole-title compilation that no longer lists the section (_not_in_complete_listing)."""
        t = int(s.split("-")[0]) if s.split("-")[0].isdigit() else None
        if t is None or y is None:
            return None
        if t not in completeness:
            completeness[t] = _title_completeness(con, t)
        top = max((int(k) for k in completeness[t] if str(k).isdigit()), default=y)
        gone = _not_in_complete_listing(completeness[t], t, s, y, top)
        return gone["not_listed_in"] if gone else None

    left_out = 0
    for s, (y, p) in printed.items():
        if s in covered:
            continue
        gone = not_listed(s, y)
        # history, not a schedule: a date before the years Council's list reads (a 1998 snapshot's "(Rpld. 7/1/00)"),
        # or an undated repeal of a section a later whole-title compilation no longer lists
        if (p["date"] and p["date"] < f"{through}-01-01") or (not p["date"] and gone):
            left_out += 1
            continue
        rows.append({
            "section": s, "date": p["date"], "kind": "conditional_repeal" if p["conditional"] else "repeal",
            "condition": "conditionally repealed; the text gives no date" if p["conditional"] else None,
            "citation": s, "act_citation": None, "subject": None, "source": PRINTED_SOURCE, "source_url": None,
            "edition": None, "changed_since": [], "undone_by": [], "date_changed_by": [], "council_date": None,
            "date_source": None, "printed": p["printed"], "compilation_year": y,
            "not_listed_in": gone,
        })  # fmt: skip
    today = dt.date.today().isoformat()
    heads = _newest_headings(con, list({r["section"] for r in rows}))
    for r in rows:
        if "compilation_year" not in r:
            r["compilation_year"] = (newest.get(r["section"]) or (None,))[0] or con.execute(
                "SELECT MAX(compilation_year) FROM section_versions WHERE section = ?", (r["section"],)
            ).fetchone()[0]
            r["not_listed_in"] = not_listed(r["section"], r["compilation_year"])
        r["title"] = int(r["section"].split("-")[0]) if r["section"].split("-")[0].isdigit() else None
        r["heading"] = heads.get(r["section"])
        # not while a later act amended the provision setting it: Council's date may be stale (31-291's article, July 1,
        # 2026 in its list, moved to after June 30, 2029 by Laws 2025 ch. 229)
        r["passed"] = bool(r["date"] and r["date"] <= today and not r["date_changed_by"])
        # an act after the repeal's day that added the section again (15-217: repealed July 1, 2025, added by Laws
        # 2025, ch. 242), as get_section says it
        r["added_again"] = _added_after(con, r["section"], r["date"]) if r["passed"] else []
    kept = [r for r in rows if title is None or r["title"] == int(title)]
    undated_out = 0
    if lo or hi:
        undated_out = sum(1 for r in kept if not r["date"])
        kept = [r for r in kept if r["date"] and (lo is None or r["date"] >= lo) and (hi is None or r["date"] <= hi)]
    kept.sort(key=lambda r: (r["date"] is None, r["date"] or "", _num_key(r["section"])))
    out = kept[: _limit(limit, 200, 2000)]
    coverage = {
        "council_list": editions[0][1] if editions else None,
        "council_through_session": editions[0][0] if editions else None,
        "council_sections": sum(1 for r in rows if r["source"] != PRINTED_SOURCE),
        "printed_only_sections": sum(1 for r in rows if r["source"] == PRINTED_SOURCE),
        # printed in an old snapshot with a date before the list's years, or undated and gone from a later listing
        "printed_only_left_out": left_out,
        "conditional_enactments_not_listed": enactments,
        # Council's rows whose repeal a later act repealed before its date
        "cancelled_left_out": cancelled_out,
        "matched": len(kept),
    }
    if lo or hi:
        coverage["undated_left_out"] = undated_out
    caveats = [
        caveat(
            "scheduled_repeal",
            f"Legislative Council's list is as of its date ({coverage['council_list'] or 'its edition'}, reading the "
            f"sessions through {coverage['council_through_session'] or 'its year'}): a later act may have moved a "
            "date or undone a repeal. The later acts found that amended the session-law section setting a repeal are "
            "named beside it, and those that repealed it are marked as undoing it. Check the act before relying on a "
            "date.",
        )
    ]
    printed_only = [r for r in kept if r["source"] == PRINTED_SOURCE]
    if printed_only:
        caveats.append(
            caveat(
                "scheduled_repeal",
                f"{'One of these sections prints' if len(printed_only) == 1 else f'{len(printed_only)} of these sections print'}"
                " a repeal under the heading that Council's list does not hold. It is read from the section's newest "
                "compiled text, whose year is given and may be old, with no act named; a conditional repeal gives no "
                "date. The section's history may name the act.",
            )
        )
    if any(r.get("printed_date") for r in kept):
        caveats.append(
            caveat(
                "scheduled_repeal",
                "Where the compilation prints another date than Council's list, both are given: check the act.",
            )
        )
    if moved_on := [r for r in kept if r["council_date"]]:
        caveats.append(
            caveat(
                "scheduled_repeal",
                f"{'One of these dates is' if len(moved_on) == 1 else f'{len(moved_on)} of these dates are'} the one a "
                "later act set, which supersedes the date Council's list gives; the row names the act and gives both dates.",
            )
        )
    if stale := [r for r in kept if r["date_changed_by"]]:
        caveats.append(
            caveat(
                "scheduled_repeal",
                f"{'One of these repeals was' if len(stale) == 1 else f'{len(stale)} of these repeals were'} changed by "
                "a later act that Council's citation does not name, listed on its row: the date given is "
                "Council's and may have moved, so it is not counted as passed. Check the act.",
            )
        )
    if passed := [r for r in kept if r["passed"]]:
        caveats.append(
            caveat(
                "scheduled_repeal",
                f"{'One of these dates has' if len(passed) == 1 else f'{len(passed)} of these dates have'} passed: the "
                "section may already be gone. Its page says whether a later compilation still holds it.",
            )
        )
    if again := [r for r in kept if r["added_again"]]:
        caveats.append(
            caveat(
                "scheduled_repeal",
                f"{'One of these sections was' if len(again) == 1 else f'{len(again)} of these sections were'} added again "
                "by an act after the repeal's date (its row names the act): the section may be law again in that act's text.",
            )
        )
    if cancelled_out:
        caveats.append(
            caveat(
                "scheduled_repeal",
                f"Council's list also gives {len(cancelled_out)} repeal{'s' if len(cancelled_out) > 1 else ''} that a "
                "later act repealed before its date ("
                + "; ".join(
                    f"{_spelled_unit(c['citation'])} on {_long_day(c['date'])}, by {', '.join(c['undone_by'])}"
                    for c in cancelled_out
                )
                + "): never to happen, so left out.",
            )
        )
    if enactments:
        caveats.append(
            caveat(
                "conditional_enactment",
                "Council's list also holds "
                + ("one statute that takes effect" if enactments == 1 else f"{enactments} statutes that take effect")
                + " only once a condition is met. "
                + ("It is not a repeal and is not" if enactments == 1 else "They are not repeals and are not")
                + " listed here; each section's page gives its condition.",
            )
        )
    if undated_out:
        caveats.append(
            caveat("scheduled_repeal", f"{undated_out} conditional repeals have no date and are left out of a span of dates.")
        )
    if len(kept) > len(out):
        caveats.append(caveat("truncated", f"{len(kept)} sections match; the first {len(out)} are shown."))
    if not out:
        caveats.append(caveat("not_found", "No scheduled repeal matches."))
    return {"result": out or None, "coverage": coverage, "caveats": caveats}
