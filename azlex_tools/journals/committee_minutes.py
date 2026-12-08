"""Committee roll calls from the chambers' committee minutes (``scripts/spiders/committee_minutes_wayback.py``).

A standing committee's minutes of a meeting (azleg.gov ``legtext/<NN>leg/<session>/comm_min/<Chamber>/``) print each
bill heard under a heading, the motions on it, and each roll call's counts, the members' votes being an attachment
the file leaves out::

    SB 1020 – serious offenses; consecutive sentencing – DO PASS AMENDED
    ...
    Senator Gould moved SB 1020 be returned with an AS AMENDED, DO PASS recommendation. The motion CARRIED with a
    roll call vote of 6-1-0 (Attachment 1).                                                        (Senate, 2007)

    Question was called on the motion that HB2078 do pass.  The motion carried by a roll call vote of 8-0-0-2
    (Attachment 4).                                                                                 (House, 2010)

The House's counts are ayes, nays, present and absent; the Senate's ayes, nays and not voting (or absent). Each
file opens with its disposition table ("Committee Action HB2078 – DP (8-0-0-2)"; "Bill Number Disposition SB 1020
DPA SB 1039 DP"), kept to check the votes against. A motion that names another bill than its heading (the 2007
Senate's "Senator Gould moved SB 1020" under SB 1039's) is the heading's, with the mismatch noted.

    uv run python -m azlex_tools.journals.committee_minutes data/research/committee_minutes
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import signal
import sys
from pathlib import Path
from typing import cast
from urllib.parse import unquote, urlparse

from azlex.sessions import year_for

_MONTHS = cast("list[str]", "January February March April May June July August September October November December".split())
_DATE = rf"({'|'.join(_MONTHS)})\s+(\d{{1,2}}),\s*(\d{{4}})"
_WEEKDAY = r"(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day"
_BILL = r"\b([HS](?:B|CR|CM|JR|JM|R|M))\s?(\d{4})\b"
# a bill's heading: "SB 1020 – serious offenses; consecutive sentencing – DO PASS AMENDED"
_HEADING = re.compile(
    _BILL + r"\s+[–—-]+\s*(.{3,160}?)\s+[–—-]+\s+([A-Z][A-Z/&,.]*(?: [A-Z][A-Z/&,.]*){0,5})(?=\s+[A-Z][a-z]|\s*$)"
)
# a section heading of the minutes that is not a bill's ("ARIZONA DEPARTMENT OF GAMING – ADOPTED", an agency budget,
# 2004 Senate Appropriations): it closes the bill heading before it
_OTHER_HEADING = re.compile(
    r"\b(?<![SH]B )(?<![SH]\.B\. )[A-Z][A-Z,&'’()/.]+(?: [A-Z,&'’()/.]+){1,9}\s+[–—-]+\s+"
    r"(?:ADOPTED|HELD|APPROVED|ACCEPTED|PRESENTED|DISCUSSED)(?: AS AMENDED)?(?=\s+[A-Z][a-z])"
)
# "by a roll call vote of 5-3-1"; and the counts alone where the words "roll call vote of" are left out ("The motion
# CARRIED with a 5-3-1.", 2003 Senate Education's HB2008 on reconsideration, its roll call an attachment): only after
# "motion", since testimony reports other committees' votes ("it passed with a 6-0-2 vote" in Judiciary, 2002)
_ROLL = re.compile(
    r"(?:roll\s+call\s+vote\s+of|\bmotion\s+(?:carried|failed|passed)\s+(?:with|by)\s+an?)\s+(\d+)\s*-\s*(\d+)\s*-\s*(\d+)"
    r"(?:\s*-\s*(\d+))?",
    re.I,
)
# "Senator Livingston recommended that the Senate Finance Committee return SB 1213 AS AMENDED, with a DO PASS
# recommendation", "recommended the Committee on Finance return SB 1485", "recommended SB 1109 receive", "recommended
# that the Senate Committee of Commerce recommends HB 2181 receive a DO PASS recommendation", "recommended the 3-page
# Livingston amendment ... be ADOPTED" (2019 Senate Finance and Commerce) move a bill or an amendment as "moved" does;
# in lower case only (a heading's "CONFIRMATION RECOMMENDED" is not a motion)
_RECOMMENDS = r"(?=[^.]{0,160}?\b(?:return|receive|recommends|be\s+ADOPTED)\b)"
_MOTION = re.compile(rf"\bmoved\b|\bmotion that\b|\bQuestion was called\b|(?-i:\brecommended\b){_RECOMMENDS}", re.I)
_MOVER = re.compile(
    r"\b(?:Senator|Representative|Mr\.|Mrs\.|Ms\.|Chairman|Chairwoman|Vice[- ]Chairman)\s+"
    rf"((?:[A-Z]\.\s)?[A-Z][\w'’-]+(?:\s[A-Z][\w'’-]+)?)\s+(?:moved|recommended{_RECOMMENDS})",
)
_OUTCOME = re.compile(r"\bmotion\s+(carried|failed|passed|prevailed)\b", re.I)


def recommendation(motion: str) -> str | None:
    """The motion's recommendation in the clerks' abbreviations: DPA, DP, DNP, DPA/SE (a strike-everything amendment),
    or None (a motion to amend, to hold, to reconsider); C&P, the Rules committees' "is constitutional and in proper
    form" (2010 SB1274's House Rules, as the validator found blank)."""
    m = motion.lower()
    if re.search(r"\bconstitutional\s+and\s+in\s+proper\s+form", m):
        # "HB2019 as amended is constitutional and in proper form": the clerks' AMEND C&P, whether or not a standing
        # committee amended the bill first (the validator, 2010 HB2019, HB2188, HB2309, HB2210 and 2009 HB2007)
        return "AMEND C&P" if re.search(r"\bas\s+amended\b", m) else "C&P"
    if "do not pass" in m:
        return "DNP"
    if "do pass" not in m:
        return None
    if "strike everything" in m or "strike-everything" in m or "s/e" in m:
        return "DPA/SE"
    # amended or not, as the sentence that moves the do-pass says, or an amendment adopted after it ("moved that the
    # Committee return HB 2445 with a DO PASS recommendation. Senator Livingston recommended that the 8-line Mesnard
    # amendment (Attachment E) be ADOPTED.", 2019 Senate Finance): an amendment only spoken of is not ("moved SB 1176 be
    # returned with a DO PASS recommendation. Senator Lopez affirmed that he would not be offering his amendment.",
    # 2000 Senate Appropriations, the table's DP; "would offer an amendment ... on the Floor"); the clerks'
    # misspellings ("AS AMEDED", "AS AMENED", "AS AMMENDED", "AS AMEMDED") are amended
    parts = _SENTENCE.split(m)
    last = max(i for i, s in enumerate(parts) if "do pass" in s)
    if _AMEND.search(parts[last]):
        return "DPA"
    for s in parts[last + 1 :]:
        if _AMEND.search(s) and (
            (re.search(r"\badopt", s) and not re.search(r"\b(?:fail|withdr|not\b|no\b|would|will|floor)", s))
            or re.search(r"\bpassed\s+as\s+amended\b", s)
        ):
            return "DPA"
    return "DP"


# a sentence's end, not a title's or an initial's full stop ("Mr. Smith", "Sen. Bee", "J. Smith")
_SENTENCE = re.compile(r"(?<!\bmr)(?<!\bmrs)(?<!\bms)(?<!\bdr)(?<!\bsen)(?<!\brep)(?<!\bno)(?<!\b[a-z])[.;]\s+(?!do\s+pass)")
_AMEND = re.compile(r"\ba(?:mm?e[nm]d|me[nm]?ded|mened)")


def meeting(text: str, bare: bool = True) -> dict:
    """The minutes' chamber, committee and day. The day from the meeting's own line, or the agenda's ("DATE
    Tuesday, February 11, 2025", a scanned report's where OCR garbles its own: "Tuesday ae 11, 2025"); the first date
    the text prints only where ``bare`` (a text layer: a scan's first legible date is often the day it was received
    or signed, 2025 House NREW's February 13 for February 11's meeting)."""
    chamber = "house" if re.search(r"HOUSE OF REPRESENTATIVES", text) else "senate" if re.search(r"SENATE", text) else None
    cm = re.search(
        # a word may hold digits after its first letter: "EDUCATION K-12", "K-12 EDUCATION" (206 roll calls had no committee)
        r"COMMITTEE ON ([A-Z][A-Z0-9,&'’-]*(?: (?:&|[A-Z][A-Z0-9,&'’-]*))*?)(?=\s+(?:[A-Z][a-z]|\d|Committee|Minutes|MINUTES|DATE|ARIZONA)|\s*$)",
        text,
    )
    # the meeting's own line ("Minutes of Special Meeting Thursday, January 14, 2010", "DATE: January 8, 2007"); a
    # page header's date can be a year off
    dm = (
        re.search(r"Meeting\s+\w+day,\s+" + _DATE, text)
        # a scan's, with OCR's specks between ("Report of Regular Meeting | Thursday, January 22, 2015")
        or re.search(r"Meeting[^0-9]{0,25}?\b" + _WEEKDAY + r",\s+" + _DATE, text)
        or re.search(r"DATE:\s*" + _DATE, text)
        or re.search(r"\bDATE:?\s+" + _WEEKDAY + r",\s+" + _DATE, text)
        or (re.search(_DATE, text) if bare else None)
    )
    day = f"{int(dm[3]):04d}-{_MONTHS.index(dm[1]) + 1:02d}-{int(dm[2]):02d}" if dm else None
    # the Senate's text-layer minutes print the day in figures under the label ("DATE: \n01/13/2010", 2010 VMA)
    if not day and (nm := re.search(r"\bDATE:?\s*(\d{1,2})/(\d{1,2})/(\d{4})\b", text)):
        try:
            day = dt.date(int(nm[3]), int(nm[1]), int(nm[2])).isoformat()
        except ValueError:
            day = None
    return {"chamber": chamber, "committee": cm[1].strip().title() if cm else None, "date": day}


def dispositions(text: str) -> dict[str, str]:
    """The disposition table at the head of the minutes: bill -> "DP", "DPA", "Held", ..."""
    out = {}
    # the House's "Committee Action": "HB2269 – DPA S/E (6-3-0-0)", "HB2027 – HELD", up to the first bill's heading
    action = re.search(r"Committee Action(.{0,3000}?)(?:CONSIDERATION OF BILLS|CALL TO ORDER|$)", text, re.S)
    for m in re.finditer(
        _BILL
        + r"\s+[–—-]\s+((?:DPA|DP|DNP|HELD|FAILED|WITHDRAWN|RETAINED|S/E|DPA/SE)(?:\s+(?:S/E|DPA))?)\b(?:\s*\((\d+(?:-\d+){2,3})\))?",
        action[1] if action else "",
    ):
        out[m[1] + m[2]] = m[3] + (f" ({m[4]})" if m[4] else "")
    # ended by the page's next part: its date line, or the minutes' first section where the attendance came first
    # (2011, 2016 Senate: "... HB 2617 FAILED Committee on Banking and Insurance March 15, 2011 2 Chairman McComish
    # called the meeting to order")
    end = r"(?:DATE:|ATTENDANCE|CHAIRMAN:|EXECUTIVE NOMINATIONS|APPROVAL OF MINUTES|CONSIDERATION OF BILLS|called the meeting to order)"
    if not out and (t := re.search(r"Bill Number\s+Disposition(.{0,2000}?)" + end, text, re.S)):
        for m in re.finditer(
            _BILL + r"\s+(DPA/SE|DPA|DP|DNP|Held|HELD|Not Heard|NOT HEARD|Failed|FAILED|Withdrawn|WITHDRAWN|S/E)\b", t[1]
        ):  # Senate
            out[m[1] + m[2]] = m[3]
    return out


_DOTTED = re.compile(r"\b([HS])\.\s?([BCJMR])\.(?:\s?([RM])\.)?\s?(?=\d{4}\b)")
# a page's running head inside the text: "Committee on Judiciary April 16, 2002 Page 4", "Committee on Finance 6
# February 9, 2004"
_PAGE_HEAD = re.compile(
    r"Committee on [A-Z][A-Za-z,&'’ -]{2,60}?\s+(?:Page\s+)?(?:\d{1,3}\s+)?" + _DATE + r"(?:\s+(?:Page\s+)?\d{1,3}\b)?"
)
# a motion disposed of before the roll call, by voice, division or consent ("The motion FAILED by a voice vote.")
_DISPOSED = re.compile(
    r"\b[Tt]he\s+(?:substitute\s+)?motion\b[^.]{0,300}?\b(?:CARRIED|FAILED|carried|failed|passed|prevailed|"
    r"WITHDRAWN|withdrawn)\b[^.]{0,60}?(?:voice\s+vote|division|show\s+of\s+hands|consent|withdrawn|\.)"
)
# an amendment withdrawn: "Without objection, Senator Martin withdrew his proposed 4-page strike-everything amendment"
# (2005 Senate Appropriations), "The amendment was WITHDRAWN." (2001 Senate Health), "Senator Martin stated that
# without objection the Garcia amendment is withdrawn." (2003 Senate Finance); and a motion named by its mover:
# "Senator Aboud's motion FAILED by voice vote." (2006 Senate Appropriations)
_WITHDRAWN = re.compile(
    r"\bwithdrew\s+(?:his|her|the|their)\b[^.]{0,200}?\bamendment\b"
    r"|\bamendment\s+(?:was|is)\s+(?:WITHDRAWN|withdrawn)\b"
    r"|\b[A-Z][\w'’-]+['’]s\s+motion\s+(?:CARRIED|FAILED|carried|failed)\s+by\s+(?:a\s+)?voice\s+vote\b"
)
# a roll call asked for: "Senator Mendez requested a roll call vote on the Mendez amendment" (2019 Senate Water and
# Agriculture), "A roll call vote was requested", "DIVISION was called"
_ROLL_ASKED = re.compile(
    r"\b(?:requested|asked\s+for|called\s+for)\s+(?:a\s+)?roll\s+call\b|\broll\s+call\s+(?:vote\s+)?was\s+(?:requested|called)\b"
    r"|\bdivision\s+was\s+called\b",
    re.I,
)
# a second vote on the motion just disposed of, with no motion moved between: "The motion FAILED by a voice vote.
# DIVISION was called. The motion FAILED by a division of 4-4." (2005 Senate Judiciary), "... by a hand vote of 2-4",
# "... by a count of hands 3-4-0", or its roll call: one motion, closed once
_REVOTE = re.compile(r"\bdivision\b|\bhands?\b|\bin\s+doubt\b|\broll\s+call\b", re.I)
# the roll call's own sentence naming the motion it decides by its mover, or as the original one: "Senator Huppenthal's
# motion CARRIED with a roll call vote of 6-4-1" (2006 Senate Appropriations), "Senator Leach's original motion",
# "The original Gould motion CARRIED" (2006 Senate Judiciary), "The original motion CARRIED" (2008 Senate Education)
_NAMED_MOTION = re.compile(
    r"\b([A-Z][\w'’-]+)['’]s\s+(?:original\s+)?motion\b|\b[Tt]he\s+original\s+(?:([A-Z][\w'’-]+)\s+)?motion\b"
)
# "Senator Shooter called for a roll call vote on the motion to return HB 2250 with a DO PASS recommendation." (2016
# Senate Appropriations): the motion the roll call decides, as the call words it
_CALLED_MOTION = re.compile(
    r"\bcalled\s+for\s+(?:a|the)\s+(?:roll\s+call\s+)?vote\s+on\s+the\s+motion\s+to\s+(?:return|recommend)\b[^.]*\.\s*$"
)
# a motion to adopt an amendment, from its verb to its sentence's end ("moved his 15-line amendment dated ... be
# ADOPTED", "moved the Burns amendment"), not a bill's motion that mentions one ("moved SB 1308 be returned with an AS
# AMENDED, DO PASS recommendation")
_AMENDING = re.compile(r"(?:(?!recommendation)[^.])*?\bamendment\b(?:(?!recommendation)[^.])*(?:\.|$)", re.I)
# a sentence's end, not the "p.m." of an amendment's date
_SENTENCE_END = re.compile(r"(?<![ap]\.m)(?<!\b[ap])\.(?=\s)")
_RESTATED = re.compile(r"^[Tt]he\s+(?:substitute\s+)?motion\s+(?:to|that)\s")
# a roll call on a request, not a motion ("The request for unanimous consent FAILED by a roll call vote of 4-2-0",
# 2012 Senate Natural Resources and Transportation): no recommendation
_REQUEST = re.compile(r"^[Tt]he\s+request\b|\bunanimous\s+consent\b", re.I)
_HELD = re.compile(r"(?i)HELD|WITHDRAWN|RETAINED|NOT HEARD")


def renumbered(bill: str | None, named: set[str]) -> tuple[str | None, str | None]:
    """A bill number of the other chamber's range, as the minutes misprint it ("HB 1581" for SB 1581, 2001 Senate
    Appropriations; "SB 2396" for HB 2396, 2009): since 1997 (the first minutes held) the House's bills are numbered
    from 2000, the Senate's from 1000 to 1999. The other chamber's bill of that number where the minutes name it
    (``named``), else none; with a note."""
    if not bill or not (m := re.fullmatch(r"([HS])([A-Z]+)(\d)(\d{3})", bill)):
        return bill, None
    if (m[1] == "H") == (m[3] != "1"):
        return bill, None
    other = ("S" if m[1] == "H" else "H") + bill[1:]
    if other in named:
        return other, f"the minutes print {bill}, no {('House', 'Senate')[m[1] == 'S']} bill's number"
    return None, f"the minutes print {bill}, no {('House', 'Senate')[m[1] == 'S']} bill's number; left unset"


def clean(text: str) -> str:
    """The minutes' words as one line, dotted bill numbers closed up ("H.B. 2345" -> "HB 2345") and the pages' running
    heads taken out."""
    text = _DOTTED.sub(lambda m: m[1] + m[2] + (m[3] or "") + " ", re.sub(r"\s+", " ", text))
    return re.sub(r"\s{2,}", " ", _PAGE_HEAD.sub(" ", text))


def _sentence_start(text: str, at: int) -> int:
    i = text.rfind(". ", 0, at)
    return i + 2 if i >= 0 else max(0, at - 120)


def _SE_NEAR(bill: str) -> re.Pattern:  # noqa: N802
    """A strike-everything amendment named with the bill, either way round, within a sentence."""
    num = re.escape(bill[:2]) + r"\s?" + re.escape(bill[2:])
    se = r"strike[- ]?everything"
    return re.compile(rf"{se}[^.]{{0,80}}\b{num}\b|\b{num}\b[^.]{{0,80}}{se}", re.I)


def _HEAD_DISPOSITION(bill: str) -> re.Pattern:  # noqa: N802
    """A bill heading's printed disposition: "SB 1069 – AIMS test; graduation requirement – DO PASS AMENDED"."""
    num = re.escape(bill[:2]) + r"\s?" + re.escape(bill[2:])
    return re.compile(
        rf"\b{num}\s*[–—-][^–—\n]{{0,160}}?[–—-]\s*(DO\s+(?:NOT\s+)?PASS(?:\s+AMENDED)?(?:\s*/\s*STRIKE\s+EVERYTHING)?)"
    )


_MOVER_TITLE = re.compile(
    r"\b(?:Vice[- ]Chairman|Vice[- ]Chair|Chairman|Chairwoman|Chair|Representative|Rep\.|Senator|Sen\.|Mr\.|Ms\.|Mrs\.|Dr\.)\s",
    re.I,
)


def _bills_in(text: str) -> set[str]:
    """The bills a text names ("HB 2284", "SB1020"), as the index writes them."""
    return {m[1] + m[2] for m in re.finditer(_BILL, text)}


def _motion_start(text: str, lead: int, start: int) -> int:
    """Where a motion's words begin: its sentence's start, except where no full stop ends what comes before it (a list
    of those who signed up to speak, a page's running head "COMMITTEE ON APPROPRIATIONS May 5, 2009 8"): "Question was
    called" begins the motion itself, and a "moved" begins with the last title before it ("Chairman Crump moved")."""
    span = text[lead : start + 20]
    if q := list(re.finditer(r"Question was called", span, re.I)):
        return lead + q[-1].start()
    span = text[lead:start]
    titles = list(_MOVER_TITLE.finditer(span))
    if titles and start - lead > 120:  # a sentence of ordinary length keeps its whole subject
        return lead + titles[-1].start()
    return lead


# "Senator Shope called for the vote on HB 2055 with a DO PASS reccomendation." as the sentence before the roll call's
_CALLED = re.compile(r"\bcalled\s+for\s+(?:the|a)\s+vote\s+on\b([^.]*)\.?\s*$")
# "Senator Burges called for a vote on the motion to adopt the Ableser amendment." and, between it and the roll call,
# only its voice vote and the request for the roll
_CALLED_ADOPT = re.compile(r"\bcalled\s+for\s+(?:the|a)\s+vote\s+on\s+the\s+motion\s+to\s+adopt\b[^.]*\bamendment\b[^.]*\.", re.I)
_ONLY_VOICE = re.compile(
    r"(?:\s*The\s+motion\s+(?:CARRIED|FAILED|carried|failed)\s+by\s+(?:a\s+)?voice\s+vote\.|\s*A\s+roll\s+call\s+(?:vote\s+)?was\s+requested\.)*\s*",
)
_ONE = r"\b[HS](?:B|CR|CM|JR|JM|R|M)\s?\d{4}\b"
_LISTED = re.compile(rf"{_ONE}(?:\s*,\s*(?:and\s+)?{_ONE})+(?:\s*,?\s+and\s+{_ONE})?")
# a list printed with the chamber's words once ("Senator Kavanagh moved Senate Bills 1831, 1832, ... 1845 and 1846 with
# a DO PASS recommendation", the 2026 joint budget meetings)
_KINDS = {"bills": "B", "concurrent resolutions": "CR", "joint resolutions": "JR", "concurrent memorials": "CM",
          "joint memorials": "JM", "resolutions": "R", "memorials": "M"}  # fmt: skip
_WORD_LIST = re.compile(
    r"\b(Senate|House)\s+(" + "|".join(k.title().replace(" ", r"\s+") for k in _KINDS) + r")\s+"
    r"(\d{4}(?:\s*,\s*(?:and\s+)?\d{4})+(?:\s*,?\s+and\s+\d{4})?)\b"
)
# "Senator Cirillo moved the following bills be returned with a DO PASS recommendation. Bills were read with their
# short titles: SB 1016 - ... - DO PASS SB 1035 - ..." (2000 Senate Appropriations)
_FOLLOWING = re.compile(r"\bmoved\s+(?:that\s+)?the\s+following\s+bills\b", re.I)


def _list_bills(motion: str) -> tuple[list[str], bool]:
    """The bills a motion moves as a list, and whether the list is one the motion itself frames (the chamber's words
    or "the following bills", where any bill named after is listed) rather than numbers merely run together."""
    if m := _WORD_LIST.search(motion):
        prefix = m[1][0] + _KINDS[re.sub(r"\s+", " ", m[2].lower())]
        return [prefix + n for n in re.findall(r"\d{4}", m[3])], True
    if m := _FOLLOWING.search(motion):
        return list(dict.fromkeys(b[1] + b[2] for b in re.finditer(_BILL, motion[m.end() :]))), True
    if m := _LISTED.search(motion):
        return [b[1] + b[2] for b in re.finditer(_BILL, m.group(0))], False
    return [], False


def _table_agrees(v: dict, table: dict[str, str]) -> bool:
    """Whether the motion names the vote's bill and the disposition table records that vote: the bill listed, not
    held, with the vote's counts where it prints them, else the motion's recommendation (a strike-everything's
    "DPA/SE" for a motion "AS AMENDED, DO PASS"; "FAILED" for a motion that failed)."""
    b, printed = v["bill"], table.get(v["bill"] or "")
    if not printed or _HELD.match(printed) or b not in {m[1] + m[2] for m in re.finditer(_BILL, v["motion"])}:
        return False
    if m := re.search(r"\((\d+(?:-\d+){2,3})\)", printed):
        return m[1] == "-".join(map(str, v["counts"]))
    code = re.sub(r"\s*\(.*", "", printed).replace("DPA S/E", "DPA/SE")
    code = "DPA/SE" if code == "S/E" else code
    if code.upper() == "FAILED":
        return v["outcome"] == "failed"
    rec = v["recommendation"]
    return v["outcome"] == "carried" and rec is not None and (rec == code or {rec, code} == {"DPA", "DPA/SE"})


def votes(text: str) -> list[dict]:
    """Each roll call the minutes record, with the bill and motion it decided: the motion still open when the roll is
    called (a motion to amend moved and disposed of by voice in between is not it), or the motion the roll call's own
    sentence restates ("The motion to return SB 1302 with a DO PASS recommendation CARRIED by a roll call vote")."""
    text = clean(text)
    table = dispositions(text)
    named_in = _bills_in(text)
    heads = [(m.start(), m[1] + m[2], m[4].strip()) for m in _HEADING.finditer(text)]
    others = list(_OTHER_HEADING.finditer(text))
    out = []
    prev_end = 0
    for r in _ROLL.finditer(text):
        since = text[prev_end : r.start()]  # the discussion since the last roll call: this bill's, often long
        prev_end = r.end()
        context = ""
        base = max(0, r.start() - 1500)
        before = text[base : r.start()]
        roll_at = _sentence_start(before, len(before))
        roll = before[roll_at:]
        # a withdrawal from its sentence's start ("Without objection, Senator Martin withdrew ..."), so that the motion
        # before it ends there (never before a motion moved in the same unpunctuated run)
        moved_at = [m.start() for m in _MOTION.finditer(before, 0, roll_at)]
        withdrawals = [
            (max([_sentence_start(before, d.start()), d.start() - 200] + [x + 1 for x in moved_at if x < d.start()]), d.end())
            for d in _WITHDRAWN.finditer(before, 0, roll_at)
        ]
        withdrawn = {a for a, _ in withdrawals}
        disposed = sorted([(d.start(), d.end()) for d in _DISPOSED.finditer(before, 0, roll_at)] + withdrawals)
        starts = [m.start() for m in _MOTION.finditer(before, 0, roll_at) if not any(a <= m.start() < b for a, b in disposed)]
        request = bool(_REQUEST.search(roll))
        if _RESTATED.match(roll) or request:
            motion = roll
        else:
            open_: list[int] = []
            closed: list[int] = []
            last = ""
            for at, kind in sorted([(x, "m") for x in starts] + [(a, "d") for a, _ in disposed]):
                if kind == "m":
                    open_.append(at)
                elif last == "d" and _REVOTE.search(before[at : next(b for a, b in disposed if a == at)]):
                    pass  # the same motion voted again (a division, a count of hands, its roll call)
                elif open_ and (at not in withdrawn or _AMENDING.match(before, open_[-1])):
                    # an amendment withdrawn closes only an amendment's motion: "Senator Jarrett moved SB 1049 be
                    # returned with a DO PASS recommendation. Senator Jarrett withdrew her amendment." (2004 Senate
                    # Judiciary), the amendment never moved, leaves the bill's open
                    closed.append(open_.pop())
                last = kind
            # the roll call asked for on the motion just disposed of, with no motion moved since: "The motion FAILED by
            # voice vote. Senator Mendez requested a roll call vote on the Mendez amendment. ... The motion FAILED with a
            # roll call vote of 3-4-0" (2019 Senate Water and Agriculture, HB 2013): that motion's own roll call
            # (not after a roll call: "The substitute motion FAILED with a roll call vote of 3-5-0. Chairman Hoffman called
            # for a roll call vote on the motion made by Senator Rogers", 2023 Senate Government, HB 2456)
            end = max(b for _, b in disposed) if disposed else 0
            final = next((before[a:b] for a, b in disposed if b == end), "")
            if (
                last == "d"
                and closed
                and not re.search(r"(?i)roll\s+call", final)
                and _ROLL_ASKED.search(before, end, roll_at)
                and not _CALLED_MOTION.search(before, end, roll_at)  # asked for on "the motion to return" the bill
            ):
                open_.append(closed[-1])
            start = open_[-1] if open_ else (starts[-1] if starts else None)
            if start is None:
                motion = before[-300:]
            else:
                # the motion's own words, up to the next motion or disposal moved after it, then the roll call's sentence
                nxt = min([x for x in starts if x > start] + [a for a, _ in disposed if a > start] + [roll_at])
                # the next motion's words begin with its mover ("Senator Garcia moved ..."), not its verb
                if nxt in starts and re.match(r"moved|recommended", before[nxt:]):
                    if (cut := _motion_start(before, _sentence_start(before, nxt), nxt)) > start:
                        nxt = cut
                whole = _sentence_start(before, start)
                lead = _motion_start(before, whole, start)
                context = before[whole:lead]  # what the motion's start leaves out (who signed up, a running head)
                motion = before[lead:nxt].rstrip() + " " + roll
        motion = motion.strip()
        # the roll call's own sentence naming the motion by its mover or as the original one ("Senator Huppenthal's
        # motion CARRIED with a roll call vote of 6-4-1", 2006 Senate Appropriations, SB 1572, after an amendment
        # debated past the window read above; "The original Gould motion CARRIED", 2006 Senate Judiciary, HB 2376,
        # after the amendment's own roll call), where the motion read above recommends nothing: that mover's first
        # motion under the bill's heading (else the first motion there)
        head_at = next((h[0] for h in reversed(heads) if h[0] < r.start()), None)
        if not request and recommendation(motion) is None and (nm := _NAMED_MOTION.search(roll)):
            lo = head_at if head_at is not None and r.start() - head_at < 20000 else max(0, r.start() - 6000)
            span = text[lo : r.start()]
            name = nm[1] or nm[2]
            pat = rf"\b{re.escape(name)}\s+moved\b" if name else _MOTION.pattern
            if first := re.search(pat, span, 0 if name else re.I):
                at = _sentence_start(span, first.start())
                end = _SENTENCE_END.search(span, first.end())
                said = (span[at : end.end() if end else len(span)].strip() + " " + roll).strip()
                if recommendation(said) is not None:  # the bill's motion, not the mover's own amendment
                    motion = said
        # the chairman's call for the roll call on the motion to return the bill, after an amendment's votes ("Senator
        # Shooter called for a roll call vote on the motion to return HB 2250 with a DO PASS recommendation. The motion
        # CARRIED with a roll call vote of 8-0-0", 2016 Senate Appropriations)
        if not request and recommendation(motion) is None and (cm_ := _CALLED_MOTION.search(before, 0, roll_at)):
            motion = (before[_sentence_start(before, cm_.start()) : roll_at].rstrip() + " " + roll).strip()
        # the chairman's call for the vote, just before the roll call, naming another bill than the open motion's
        # ("Senator Shope moved the Committee RECONSIDER the action whereby it failed to pass HB 2055. The motion
        # CARRIED by voice vote. Senator Shope called for the vote on HB 2055 with a DO PASS reccomendation.", 2026
        # Senate Natural Resources, after "Senator Dunn moved that HB 2755 receive a DO PASS recommendation" left
        # open): the vote is on the bill called, as the call words it
        bill_called = False
        if call := _CALLED.search(before, 0, roll_at):
            called = [m[1] + m[2] for m in re.finditer(_BILL, call[1])]
            verb = list(_MOTION.finditer(motion))
            moved = {m[1] + m[2] for m in re.finditer(_BILL, motion[verb[-1].start() :] if verb else motion)}
            if called and called[0] not in moved:
                motion = (before[_sentence_start(before, call.start()) : roll_at].rstrip() + " " + roll).strip()
                bill_called = True
        # the chairman's call for the vote on a motion to adopt an amendment, then only its voice vote and a request
        # for the roll ("Senator Burges called for a vote on the motion to adopt the Ableser amendment. The motion
        # FAILED by voice vote. A roll call vote was requested. The motion FAILED with a roll call vote of 3-4-0", 2015
        # Senate FMFR, SCM 1005, after "Senator Farnsworth moved SCM 1005 be returned with a DO PASS recommendation"
        # left open): the roll call is the amendment's, moved in the motion before the call, not the do-pass
        if (
            not bill_called
            and not request
            and (adopt := list(_CALLED_ADOPT.finditer(before, 0, roll_at)))
            and _ONLY_VOICE.fullmatch(before[adopt[-1].end() : roll_at])
        ):
            call = adopt[-1]
            moved_before = [x for x in starts if x < call.start()]
            first = moved_before[-1] if moved_before else call.start()
            motion = (before[_sentence_start(before, first) : roll_at].rstrip() + " " + roll).strip()
        # the bill the motion itself names, after its "moved" ("Vice-Chairman Boyer moved that HB2400 as amended do
        # pass"); the House's minutes print no heading per bill, so the heading before is often another bill's
        verb = list(_MOTION.finditer(motion))
        named = [m[1] + m[2] for m in re.finditer(_BILL, motion[verb[-1].start() :] if verb else motion)] or [
            m[1] + m[2] for m in re.finditer(_BILL, motion)
        ]
        head = next((h for h in reversed(heads) if h[0] < r.start()), None)
        if head and any(head[0] < o.start() < r.start() for o in others):
            head = None  # an agency budget's or other section's heading after the bill's
        bill = named[0] if named else head[1] if head else None
        # a number misprinted with five digits ("Senator Bee moved H.B. 22284 be returned", 2001 Senate Judiciary): the
        # one bill of these minutes it is with a digit left out (HB2284, on the minutes' own list), not the heading's
        if not named and (typo := re.search(r"\b([HS])\.?\s?B\.?\s?(\d{5})\b", motion)):
            fits = {b for b in _bills_in(text) if b[0] == typo[1] and b[2:] in {typo[2][:i] + typo[2][i + 1 :] for i in range(5)}}
            if len(fits) == 1:
                bill = fits.pop()
        bill, renumber = renumbered(bill, named_in)
        counts = [int(x) for x in r.groups() if x is not None]
        # the roll call's own sentence says how it went ("The motion to return SB 1302 ... CARRIED by a roll call")
        # (the counts' own match holds it where "roll call vote of" is left out: "The motion CARRIED with a 5-3-1")
        oc = re.search(r"\b(carried|failed|passed|prevailed)\b(?=[^.]*$)", roll + r[0], re.I) or next(
            iter(reversed(list(_OUTCOME.finditer(motion)))), None
        )
        mover = _MOVER.search(motion)
        v = {
            "bill": bill,
            "motion": re.sub(
                r"(?<=\.)\s+The [Mm]otion\s+(?:CARRIED|FAILED|carried|failed|passed|prevailed)\b.*$", "", motion.strip()
            ),
            "recommendation": None if request else recommendation(motion),
            "outcome": ("carried" if oc[1].lower() in ("carried", "passed", "prevailed") else "failed") if oc else None,
            "counts": counts,
            "ayes": counts[0],
            "nays": counts[1],
            "mover": mover[1] if mover else None,
            "heading": head[2] if head else None,
            "notes": [renumber] if renumber else [],
        }
        # a governor's nominee: "recommend to the full Senate the CONFIRMATION of Wesley James McCalley as a Member of
        # the Arizona Board of Regents" (no bill)
        if nm := re.search(
            r"CONFIRMATION\s+of\s+(.{3,80}?)\s+(?:as|to\s+serve\s+(?:on|as)|to)\s+(?:an?\s+|the\s+)?(.{3,160}?)(?:[.;]|\s+The\s+motion\b|$)",
            v["motion"],
            re.I,
        ):
            v.update(bill=None, recommendation="confirm", nominee=nm[1].strip(), office=nm[2].strip())
        if v["outcome"] and (v["outcome"] == "failed") == (v["ayes"] > v["nays"]):
            v["notes"].append(f"the minutes print the motion {v['outcome'].upper()} by {'-'.join(map(str, counts))}")
            # a motion with no more ayes than nays did not carry, whatever the minutes print: the Senate secretaries'
            # "The motion CARRIED with a roll call vote of 1-8-0" (2003 SB1033) under a cover page listing it FAILED
            # (2003-2010: 7 votes, as the validator's round 50 led to). A FAILED with more ayes stands: a committee
            # may need a majority of its members
            if v["outcome"] == "carried":
                v["outcome"] = "failed"
        # a do-pass on a bill the minutes just before speak of a strike-everything amendment to (adopted here: "HB2122
        # as amended do pass" after it; or carried from the committee before: Appropriations' "HB2122 do pass"): the
        # clerks' DPA/SE, as apps.azleg.gov prints both of 2009 HB2122's
        # Where the bill's heading prints the committee's disposition, a plain "DO PASS" rules a strike-everything out
        # (2005 SB1069's, explained but not adopted: the site's DP) and "AMENDED/STRIKE EVERYTHING" settles it; the
        # House's "DO PASS AMENDED" is printed for a strike-everything too (2009 HB2019, HCR2057, HB2122: DPA/SE)
        if v["recommendation"] in ("DP", "DPA") and bill:
            told = _HEAD_DISPOSITION(bill).findall(since)
            last = told[-1].upper() if told else ""
            if "STRIKE" in last:
                v["recommendation"] = "DPA/SE"
            elif told and "AMENDED" not in last:
                pass  # a plain "DO PASS": no amendment was adopted
            elif _SE_NEAR(bill).search(since):
                # "DO PASS AMENDED" (the House's headings say no more for a strike-everything) or no heading
                v["recommendation"] = "DPA/SE"
            elif told and v["outcome"] == "carried" and v["recommendation"] == "DP":
                # the heading's "DO PASS AMENDED" over a motion read as a plain do pass (2005 Senate Government,
                # SB1413): the committee's disposition as printed; the disposition table, where it has the bill, still
                # decides (``from_text``)
                v["recommendation"] = "DPA"
                v["notes"].append(f"the motion reads DP; the heading prints {last}")
            if told and "AMENDED" not in last and v["outcome"] == "carried" and v["recommendation"] == "DPA":
                v["recommendation"] = "DP"
                v["notes"].append(f"the motion reads DPA; the heading prints {last}")
        v["_head"] = head[1] if head else None
        v["_context"] = context
        # the same motion's roll call read twice under one heading (2005 Senate Judiciary's SB1160, 7-1-0; 2005
        # Finance's SB1085): once; not a motion only restated ("The motion to ADOPT the amendment FAILED"), which two
        # roll calls may share
        if out and not _RESTATED.match(v["motion"]) and all(out[-1][k] == v[k] for k in ("motion", "counts", "_head")):
            continue
        out.append(v)

    def may_vote(b: str) -> bool:  # a bill the table, where there is one, records as voted on (not HELD)
        return not table or (b in table and not _HELD.match(table[b]))

    # a motion naming a bill voted on elsewhere in the minutes, under the heading of one with no vote of its own, is
    # the clerk's slip (2007 Senate: "Senator Gould moved SB 1020" under SB 1039's heading, after SB 1020's own vote;
    # 2022 Senate NREW: "moved HB 2406" under HB2129's heading, before HB2406's own): the heading's, unless the table
    # holds the heading's bill (2005 Senate JUD SB1151) or a motion on reconsideration names its own bill (2003 House
    # UM: "HB 2385 on reconsideration" under HB2465's heading). A motion naming a bill the table does not list, under
    # the heading of one it does with no vote of its own, is the heading's too (2002 Senate JUD: "HB 2195" under
    # HB2595's; 2005 NRRA: "SB 1002" under SCM1002's)
    voted = [v["bill"] for v in out]
    for i, v in enumerate(out):
        h = v.pop("_head")
        if h and v["bill"] and h != v["bill"]:
            elsewhere = v["bill"] in voted[:i] + voted[i + 1 :]
            unlisted = bool(table) and v["bill"] not in table
            if (
                (elsewhere or unlisted)
                and h not in voted
                and may_vote(h)
                and not re.search(r"(?i)\breconsider", v["motion"])
                and not _list_bills(v["motion"])[0]
            ):
                v["notes"].append(
                    f"the motion names {v['bill']}"
                    + (", which the disposition table does not list" if unlisted and not elsewhere else "")
                )
                v["bill"] = voted[i] = h
            elif not _table_agrees(v, table):
                # the motion names its own bill, which the table does not bear out: the heading may be the vote's
                v["notes"].append(f"the minutes print this vote under the heading of {h}")
            # else the motion names its bill and the table records that vote: the heading before it is only another
            # bill's (the House's minutes print no heading per bill; a strike-everything's old subject, 2009 House
            # HHS HB2078 under HB2375's), and nothing is noted
    # minutes with no heading per bill (the House's): a do-pass motion naming a bill whose own do-pass vote came
    # before, where the text leading to it speaks only of another bill with none ("... signed up in support of SB1236
    # ... on the motion that SB1231 as amended do pass", 2012 House Agriculture and Water): the other bill's
    decided = set()
    for v in out:
        if v["recommendation"] and v["recommendation"] != "confirm" and v["bill"]:
            if v["bill"] in decided and not re.search(r"(?i)\breconsider", v["motion"]):
                verb = list(_MOTION.finditer(v["motion"]))
                lead = v["_context"] + " " + (v["motion"][: verb[-1].start()] if verb else "")
                others = {m[1] + m[2] for m in re.finditer(_BILL, lead)} - {v["bill"]}
                if len(others) == 1 and (y := others.pop()) not in decided and may_vote(y):
                    v["notes"].append(
                        f"the motion names {v['bill']}, its own do-pass vote already taken; the text before it is {y}'s"
                    )
                    v["bill"] = y
            decided.add(v["bill"])
    # one roll call on a list of bills ("Question was called on the motion that HB2004, HB2016, ..., HB2522 and HM2001
    # are constitutional and in proper form", 2014 House Rules): each bill's vote, not the first one's alone
    # (the validator's round 51: 2014 HB2107's Rules vote missing); three bills or more, so a motion naming another
    # bill in passing is not split
    # A list the motion frames as one ("Senate Bills 1831, ... and 1846"; "the following bills") is each listed bill's
    # vote whatever bill the heading before it gave
    expanded = []
    for v in out:
        v.pop("_context", None)
        bills, framed = _list_bills(v["motion"]) if v["bill"] else ([], False)
        if len(bills) >= 3 and (framed or v["bill"] == bills[0]):
            expanded += [{**v, "bill": b, "notes": [*v["notes"], f"one roll call on {len(bills)} bills"]} for b in bills]
        else:
            expanded.append(v)
    return expanded


# a row of the House's "Committee Action" table as OCR reads a scanned report (2015 on): "HB2679 DP 7-2-1-0 8,9",
# "HB2128 C&P as amended 9-0-0-0 1,2"; the Rules committee's consent block, many bills under one vote ("HB2001, HB2013,
# ... 9-0-0-0 5" / "... HB2516 and" / "HCR2017 — C&P")
_ACTION = r"(DPA/SE|DPA\s?S/E|DPA|DP|DNP|FAILED|HELD|C&P)"
# the fourth count lost where the row goes on to its attachments after a space ("HB2639 DP 5-2-0- 25,26", 2025 House
# LARA: the rows before end 21,22 and 23,24): a number after a space and before a comma is the attachments', and the
# row has three counts
_COUNTS4 = (
    r"(\d{1,2})\s?-\s?(\d{1,2})\s?-\s?(\d{1,2})\s?-(?:(\d{1,2})|\s(\d{1,2})(?![\d,])|(?=\s+\d{1,2},))"
    r"(?:\s?-\s?(\d{1,2}))?"
)
_TABLE_ROW = re.compile(r"^\W*([HS])\.?\s?(B|CR|CM|JR|JM|R|M)\.?\s?(\d{4})\b[^\n]*?\b" + _ACTION + r"\b[^\n\d]*?" + _COUNTS4)
_TABLE_BILL = re.compile(r"\b([HS])\.?\s?(B|CR|CM|JR|JM|R|M)\.?\s?(\d{4})\b")


def _table_vote(bill: str, action: str, counts: list[int], line: str, ocr: bool) -> dict:
    rec = re.sub(r"DPA\s?S/E", "DPA/SE", action)
    return {
        "bill": bill, "motion": f"Committee Action table: {line.strip()}",
        "recommendation": rec if rec in ("DP", "DPA", "DPA/SE", "DNP", "C&P") else None,
        "outcome": "failed" if rec == "FAILED" or counts[0] <= counts[1] else "carried",
        "counts": counts, "ayes": counts[0], "nays": counts[1], "mover": None, "heading": None,
        "notes": ["read from the report's Committee Action table" + (" (OCR of a scanned page)" if ocr else "")]
        + (["the fourth count (absent) is unread"] if len(counts) == 3 else []),
    }  # fmt: skip


def _column_table(text: str, ocr: bool = False) -> list[dict]:
    """The table read column by column (a text layer's order, 2025 House: "Bill Action HB2067 DP HB2074 DPA HB2029
    HELD Vote 12-0-0-0 8-4-0-0"): the bills' actions, then the counts in the same order for each action that took a
    roll call (not HELD, W/D or the like). Only where the counts are as many as those actions."""
    flat = " ".join(text.split())
    m = re.search(r"(?i)\bCommittee Action\b(.*?)\bVote\b(.*?)(?:\bAttachments?\b|$)", flat)
    if not m:
        return []
    pairs = [(b[1] + b[2] + b[3], a[1]) for b, a in _pairs(m[1])]
    voted = [(b, a) for b, a in pairs if not re.fullmatch(r"(?i)HELD|W/D|RET(?:AINED)?|NO ACTION|DISCUSSION ONLY", a)]
    counts = [[int(x) for x in c.groups() if x is not None] for c in re.finditer(_COUNTS4, m[2])]
    if not voted or len(counts) != len(voted):
        return []
    return [_table_vote(b, a, n, m[0][:300], ocr) for (b, a), n in zip(voted, counts)]


def _pairs(text: str):
    """Each bill named in a column with the action after it: ("HB2067", "DP")."""
    for b in _TABLE_BILL.finditer(text):
        if a := re.match(r"\s*(" + _ACTION + r"|HELD|W/D)\b", text[b.end() :]):
            yield b, a


def table_votes(text: str, ocr: bool = False) -> list[dict]:
    """The roll calls a House report's "Committee Action" table prints, one a bill (the scanned reports print no
    motion's text): recommendation and counts as the table has them; a consent block's vote is each of its bills'."""
    out = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        bills = [m[1] + m[2] + m[3] for m in _TABLE_BILL.finditer(line)]
        counts = re.search(_COUNTS4, line)
        if len(bills) >= 2 and counts and re.match(r"^\W*[HS]\.?\s?(?:B|CR|CM|JR|JM|R|M)\.?\s?\d{4}\s*,", line):
            block, j = [line], i + 1
            while j < len(lines) and _TABLE_BILL.search(lines[j]) and not re.search(_COUNTS4, lines[j]) and len(block) < 12:
                block.append(lines[j])
                j += 1
                if re.search(r"\b" + _ACTION + r"\b", block[-1]):
                    break
            joined = " ".join(block)
            if act := re.search(r"\b" + _ACTION + r"\b", joined):
                n = [int(x) for x in counts.groups() if x is not None]
                for b in dict.fromkeys(m[1] + m[2] + m[3] for m in _TABLE_BILL.finditer(joined)):
                    out.append(_table_vote(b, act[1], n, joined, ocr))
                i = j
                continue
        if m := _TABLE_ROW.match(line):
            out.append(_table_vote(m[1] + m[2] + m[3], m[4], [int(x) for x in m.groups()[4:] if x is not None], line, ocr))
        i += 1
    if not out:
        out = _column_table(text, ocr)
    # the table printed again on the next page OCR read (2025 House Rules, 02/10: HB2684 twice): one row each
    seen, once = set(), []
    for v in out:
        key = (v["bill"], v["recommendation"], tuple(v["counts"]))
        if key not in seen:
            seen.add(key)
            once.append(v)
    return once


def from_text(text: str, ocr: bool = False) -> dict:
    """A meeting's minutes read: its chamber, committee and day, its disposition table, and its roll calls, each
    checked against the table's counts for its bill where the table prints them."""
    flat = re.sub(r"\s+", " ", text)
    table, found = dispositions(clean(flat)), votes(flat)
    if not found and re.search(r"Committee Action", text):
        found = table_votes(text, ocr)
        named = {m[1] + m[2] + m[3] for m in _TABLE_BILL.finditer(text)}
        for v in found:
            v["bill"], note = renumbered(v["bill"], named)
            if note:
                v["notes"].append(note)
    for v in found:
        printed = table.get(v["bill"] or "")
        m = re.search(r"\((\d+(?:-\d+){2,3})\)", printed or "")
        if m and m[1] != "-".join(map(str, v["counts"])):
            v["notes"].append(f"the disposition table prints {printed}")
        # a motion "AS AMENDED, DO PASS" after a strike-everything amendment the table records as such (2016 Senate
        # CWD, HB2114: "DPA/SE"; the House's "DPA S/E (7-0-0-1)", 2012 TRANS HB2272: the validator's rounds 50-51): the
        # table's finer recommendation. Otherwise too, where the table prints the bill's action, a do pass it records
        # otherwise is the table's, either way (the
        # heading's "DO PASS AMENDED" over a motion "DO PASS": 2010 House Education HB2613, "DPA (8-1-1-0)"; a motion
        # read as amended the table prints DP): on the carried vote its counts match, or the bill's one carried
        # do-pass vote where it prints none. The House's 2009 "DPA" for a strike-everything stays DPA/SE.
        act = re.match(r"(DPA/SE|DPA S/E|DPA|DP)\b(?!\s*S/E)", printed or "")  # not "DP S/E" (2012 TI)
        # one roll call on a list of bills whose motion prints no recommendation ("Without objection, the Chair
        # stated Senator Lopez has moved all the bills indicated: HB 2050, HB 2068, ... and HB 2703. The motion CARRIED
        # by a roll call vote of 12-0-2", 2000 Senate Appropriations, each bill headed "DO PASS"): each bill's
        # recommendation is the do pass the table records for it
        if (
            act
            and v["recommendation"] is None
            and v["outcome"] == "carried"
            and any(n.startswith("one roll call on") for n in v["notes"])
        ):
            v["recommendation"] = act[1].replace(" S/E", "/SE")
            v["notes"].append(f"the motion prints no recommendation; the disposition table prints {printed}")
        rec = v["recommendation"]
        if act and v["outcome"] == "carried" and rec in ("DP", "DPA", "DPA/SE"):
            want = act[1].replace(" S/E", "/SE")
            if m:
                fits = m[1] == "-".join(map(str, v["counts"]))
            else:
                fits = [
                    w["outcome"] == "carried" and w["recommendation"] in ("DP", "DPA", "DPA/SE")
                    for w in found
                    if w["bill"] == v["bill"]
                ].count(True) == 1
            finer = rec == "DPA" and want == "DPA/SE"
            if (fits or finer) and rec != want and not (rec == "DPA/SE" and want == "DPA"):
                v["recommendation"] = want
                if not finer:
                    v["notes"].append(f"the motion reads {rec}; the disposition table prints {printed}")
    # a joint meeting of a Senate and a House committee ("MINUTES OF SPECIAL JOINT MEETING OF THE SENATE COMMITTEE ON
    # FINANCE AND HOUSE COMMITTEE ON WAYS & MEANS", 2026), filed in one chamber's folder: each chamber's members vote
    # on their own, so a vote is the chamber of the member who moved it ("Representative Gress moved House Bills ...",
    # 11-7-0-0, is the House's)
    got = meeting(flat, bare=not ocr)
    if _JOINT.search(flat[:3000]) or _JOINT_NAME.search(got["committee"] or ""):
        for v in found:
            if m := _JOINT_MOVER.search(v["motion"]):
                v["chamber"] = "house" if m[1].startswith("Rep") else "senate"
    return {**got, "dispositions": table, "votes": found}


_JOINT = re.compile(
    r"\bJOINT\s+MEETING\b.{0,200}?\bSENATE\b.{0,300}?\bHOUSE\b|\bJOINT\s+MEETING\b.{0,200}?\bHOUSE\b.{0,300}?\bSENATE\b", re.S
)
# the committee the heading names, both chambers': "Finance And House Committee On Ways & Means"
_JOINT_NAME = re.compile(r"(?i)\band\s+(?:the\s+)?(?:house(?:\s+of\s+representatives)?|senate)\s+committee\s+on\b")
_JOINT_MOVER = re.compile(r"\b(Representative|Senator)\s+(?:[A-Z]\.\s)?[A-Z][\w'’-]+(?:\s[A-Z][\w'’-]+)?\s+moved\b")


OCR_DIR = Path("data/research/committee_minutes/ocr")


def ocr_path(pdf: Path) -> Path:
    return OCR_DIR / pdf.parent.parent.name / pdf.parent.name / (pdf.name + ".txt")


def ocr_first_pages(pdf: Path, pages: int = 2) -> str:
    """Tesseract's reading of a scanned report's first pages (the House's, 2015 on, have no text layer; the
    "Committee Action" table is on the first), cached under ``OCR_DIR`` so the build never runs OCR."""
    import subprocess
    import tempfile

    import pymupdf

    out = ocr_path(pdf)
    if out.exists():
        return out.read_text()
    doc, texts = pymupdf.open(pdf), []
    with tempfile.TemporaryDirectory() as tmp:
        for i in range(min(pages, doc.page_count)):
            png = Path(tmp) / f"p{i}.png"
            doc[i].get_pixmap(dpi=300, colorspace=pymupdf.csGRAY).save(png)
            texts.append(subprocess.run(["tesseract", str(png), "-", "--psm", "6"], capture_output=True, text=True).stdout)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(texts))
    return out.read_text()


def from_pdf(pdf: Path) -> dict:
    import pymupdf

    text = "".join(cast(str, p.get_text()) for p in pymupdf.open(pdf))
    if len(text.strip()) < 200 and ocr_path(pdf).exists():  # a scan: its cached OCR
        got = from_text(ocr_path(pdf).read_text(), ocr=True)
        # the report's own heading names the committee ("022123 COMMITTEE ON RULES.pdf" is Appropriations' report of
        # February 20, 2023, as its heading says); the file's name, often misspelt ("Approriations", "Heath And Human
        # Services"), only where OCR missed the heading. Both are kept: the session's roster decides between them
        # where one matches it (``roster_committee``), as where OCR splits the heading ("Educati On")
        if m := re.search(r"COMMITTEE ON (.+?)\.pdf$", pdf.name, re.I):
            # a day's report in parts ("COMMITTEE ON EDUCATION 2.pdf", "... PART 2"): the committee, not "Education 2"
            named = re.sub(r"(?i)\s+(?:part\s+)?\d+$", "", m[1].strip()).title()
        else:
            named = committee_from_name(pdf.name)  # "030716 RULES.PDF"
        if not got["committee"]:
            got["committee"] = named
        elif named and named != got["committee"]:
            got["committee_file"] = named
        return _from_file(got, pdf)
    got = from_text(text)
    if not got["committee"]:  # a heading the pattern does not read: the file's own name ("10-27-11 ETHICS MINUTES.PDF")
        got["committee"] = committee_from_name(pdf.name)
    return _from_file(got, pdf)


def _from_file(got: dict, pdf: Path) -> dict:
    """The chamber the file itself gives: its folder on azleg.gov ("House", "Senate"), over the text's (the 2005
    Senate Appropriations minutes of February 22 name the House of Representatives in passing); the text's only
    where the file has no such folder. The day only where the minutes' own is not legible: the date the file's name
    opens with ("01142025 ...", "061013 ..."; the 2025 House reports a scan's received date misdated all bear their
    meeting's day there), kept as ``name_date`` and noted on each vote; never a scan's first legible date."""
    if pdf.parent.name.lower() in ("house", "senate"):
        got["chamber"] = pdf.parent.name.lower()
    if not got.get("date"):
        named = None
        if m := re.match(r"(\d{2})-?(\d{2})-?(\d{4}|\d{2})\b", pdf.name):
            year = int(m[3]) if len(m[3]) == 4 else 2000 + int(m[3])
            named = got["name_date"] = f"{year:04d}-{int(m[1]):02d}-{int(m[2]):02d}"
            got["date"] = named
        for v in got.get("votes", []):
            v["notes"].append(
                "the minutes' meeting day is not legible" + (f"; the day is the file's name's, {named}" if named else "")
            )
    return got


_SHORT_NAMES = {"Rules", "Ethics", "Health", "Finance"}  # committees whose whole name is one short word


def committee_from_name(name: str) -> str | None:
    """The committee a minutes file's name spells after its date: "030716 RULES.PDF" -> "Rules", "033005 K-12
    EDUCATION.PDF" -> "K-12 Education", "10-27-11 ETHICS MINUTES.PDF" -> "Ethics"."""
    m = re.match(r"\d{1,2}-?\d{1,2}-?\d{2,4}\s*([A-Za-z0-9][A-Za-z0-9 &,'-]{2,}?)(?:\s+MINUTES)?\.pdf$", name, re.I)
    if not m or not re.search(r"[A-Za-z]{3}", m[1]):
        return None
    got = re.sub(r"(?i)^committee on\s+", "", m[1].strip())
    # a word the file's clerk added ("JUD REVISED", "PSMRA SPECIAL"), or glued to a one-word name ("HEALTHMIN",
    # "HEALTHSP", "FMPRCORRECTED"): not the committee's; never part of a longer name's last word ("GOVERNMENT ADMIN")
    got = re.sub(r"(?i)\s+(?:min|minutes|corrected|revised|amended|special|sp)$", "", got)
    got = re.sub(r"(?i)\s+(?:part\s+)?\d+$", "", got)  # a report in parts: "AGRICULTURE WATER AND LANDS PART 2"
    if " " not in got.strip():
        got = re.sub(r"(?i)(?<=[a-z]{2})(?:min|minutes|corrected|revised|amended|sp)$", "", got)
    got = got.strip(" -").title()
    if re.fullmatch(r"(?i)jt\s+\w{2,10}", got):  # "JT APPROPS": a joint committee's code, unset as codes are
        return None
    if not got:
        return None
    # a file's code ("JUD", "APPROPS", "NRRA") names no committee the index knows, and azleg.gov's abbreviations list gives
    # bill actions, not committees: left unset; a committee's own name is kept ("Judiciary", "K-12 Education")
    if " " not in got and len(got) <= 7 and got not in _SHORT_NAMES:
        return None
    return got


OUT_NAME = "committee-votes.md"
COLUMNS = [
    "date",
    "chamber",
    "committee",
    "bill",
    "recommendation",
    "outcome",
    "ayes",
    "nays",
    "counts",
    "mover",
    "nominee",
    "office",
    "motion",
    "notes",
    "url",
    "wayback_url",
]


def slug_from_folder(folder: str) -> tuple[str, int] | None:
    """The session and year of a minutes folder: "49leg_2r" -> ("49th-legislature-2nd-regular-session", 2010)."""
    from azlex_tools.people.committees import _suffixed

    m = re.fullmatch(r"(\d+)leg_(\d)([rs])", folder)
    if not m:
        return None
    leg, n = int(m[1]), int(m[2])
    kind = "regular" if m[3] == "r" else "special"
    first = year_for(leg, 1)
    return f"{_suffixed(leg)}-legislature-{_suffixed(n)}-{kind}-session", first + (n - 1 if kind == "regular" else 0)


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, list):
        v = "; ".join(map(str, v)) if v and not isinstance(v[0], int) else "-".join(map(str, v))
    return str(v).replace("|", "\\|").replace("\n", " ")


def file_date(url: str | None, printed: str | None, year: int) -> str | None:
    """The meeting's day: the minutes' own, but where it is of another year than the session's and the file's name
    gives that month and day in the session's year ("021510 ED.PDF", whose minutes print February 15, 2009, for the
    2010 session; "012011 JUD.PDF", printed "1011"), the name's."""
    m = re.match(r"(\d{2})(\d{2})(\d{2})\b", unquote(Path(urlparse(url or "").path).name))
    if not printed or not m or int(printed[:4]) == year:
        return printed
    named = f"{2000 + int(m[3]):04d}-{m[1]}-{m[2]}"
    return named if int(named[:4]) == year and named[5:] == printed[5:] else printed


def _fold(name: str) -> str:
    """A committee's name folded for comparison: "Ways & Means", "Ways And Means", "Committee On Ways and Means"."""
    name = re.sub(r"(?i)^\s*comm?itt?ee?\s+on\s+", "", name)
    return re.sub(r"[^a-z]+", " ", name.lower().replace("&", " and ")).strip()


def session_roster(root: Path, slug: str, year: int) -> dict[str, str]:
    """The committees of a session's ``committees.md`` (or, where it has none, of its Legislature's other sessions),
    chamber-qualified folded name -> the name as the roster prints it most often."""
    from collections import Counter

    from azlex_tools.people import committees

    paths = [root / str(year) / slug / committees.OUT_NAME]
    if not paths[0].exists():
        leg = slug.split("-legislature")[0] + "-legislature-"
        paths = [p for y in (year - 1, year, year + 1) for p in sorted((root / str(y)).glob(f"{leg}*/{committees.OUT_NAME}"))]
    seen: dict[str, Counter] = {}
    for p in paths:
        if p.exists():
            for r in committees.load_session(p)[1]:
                seen.setdefault(f"{r['chamber']}:{_fold(r['committee'])}", Counter())[r["committee"]] += 1
    return {k: c.most_common(1)[0][0] for k, c in seen.items()}


def roster_committee(names: list[str | None], chamber: str | None, roster: dict[str, str]) -> str | None:
    """The first of ``names`` (the minutes' heading, then the file's name) that clearly names one of the chamber's
    committees on the session's roster, as the roster prints it: alike but for "&"/"and", punctuation, case and a
    leading "Committee On" ("Ways And Means" -> "Ways & Means"); a misspelling of one name and no other
    ("Approriations", "Natural Rescources Energy And Water", "Educati On"); or a name followed by OCR's reading of a
    stamp ("Rules Received Chief Clerks Office"). None where none does."""
    import difflib

    mine = {k.split(":", 1)[1]: v for k, v in roster.items() if k.startswith(f"{chamber}:")}
    for name in names:
        if not name:
            continue
        f = _fold(name)
        if f in mine:
            return mine[f]
        ratios = sorted(((difflib.SequenceMatcher(None, f, k).ratio(), k) for k in mine), reverse=True)
        if ratios and ratios[0][0] >= 0.9 and (len(ratios) == 1 or ratios[1][0] < ratios[0][0] - 0.05):
            return mine[ratios[0][1]]
        heads = [k for k in mine if f.startswith(k + " ")]
        if heads:
            k = max(heads, key=len)
            if not re.search(r"\b(?:and|subcommittee|committee|on)\b", f[len(k) :]):
                return mine[k]
    return None


def write_sessions(folder: Path, root: Path) -> dict[str, int]:
    """Each session's roll calls (``committee_votes.jsonl``) as ``<root>/<year>/<session>/committee-votes.md``, where
    the session's directory exists; the session a file belongs to is its folder on azleg.gov (``49leg/2R``)."""
    from azlex_tools import frontmatter

    by: dict[tuple[str, int], list[dict]] = {}
    rosters: dict[tuple[str, int], dict[str, str]] = {}
    recs = [json.loads(line) for line in (folder / "committee_votes.jsonl").read_text().splitlines()]
    # a copy saved beside a file under its name and a number ("03302023 NREW (004).pdf" beside "03302023 NREW.pdf",
    # 2023 Senate), with the same disposition table: the copy, saved after, is the corrected minutes (its HB2022 vote
    # 7-0-0 where the first prints 4-2-1, all else alike), and replaces the file's votes
    by_pdf = {r["pdf"].lower(): r for r in recs}
    replaced: dict[str, str] = {}
    for r in recs:
        if (m := re.fullmatch(r"(.+?)\s*\(\d+\)(\.pdf)", r["pdf"], re.I)) and (orig := by_pdf.get((m[1] + m[2]).lower())):
            if orig.get("dispositions") == r.get("dispositions") and orig is not r:
                replaced[orig["pdf"]] = Path(r["pdf"]).name
    for rec in recs:
        if rec["pdf"] in replaced:
            continue
        folder_name = Path(rec["pdf"]).parts[-3]
        if not (got := slug_from_folder(folder_name)):
            continue
        day = file_date(rec.get("url"), rec.get("date"), got[1])
        if got not in rosters:
            rosters[got] = session_roster(root, *got)
        name = rec.get("committee")
        # title-cased as the minutes' names are ("Health And Human Services"), so a name the roster prints alike but
        # for case stays as it was
        mapped = roster_committee([name, rec.get("committee_file")], rec.get("chamber"), rosters[got])
        name = mapped.title() if mapped else name
        copy_of = next(
            (
                Path(f).name
                for f, c in replaced.items()
                if c == Path(rec["pdf"]).name and Path(f).parent == Path(rec["pdf"]).parent
            ),
            None,
        )
        for v in rec["votes"]:
            if copy_of:
                v = {**v, "notes": [*v.get("notes", []), f"from a corrected copy of {copy_of}, whose votes it replaces"]}
            by.setdefault(got, []).append(
                # a joint meeting's vote keeps the chamber of its own (``from_text``) over the file's folder
                {
                    **v,
                    **{k: rec.get(k) for k in ("url", "wayback_url")},
                    "chamber": v.get("chamber") or rec.get("chamber"),
                    "committee": name,
                    "date": day,
                }  # fmt: skip
            )
    written = {}
    for (slug, year), votes in sorted(by.items()):
        d = root / str(year) / slug
        if not d.is_dir():
            continue
        # one meeting's report filed twice under different names ("022123 COMMITTEE ON RULES.pdf", Appropriations'
        # report of 2023-02-20 beside its own file): a vote another file holds alike is that vote again
        first: dict[tuple, str | None] = {}
        once = []
        for v in votes:
            key = tuple(
                json.dumps(v.get(k))
                for k in ("date", "chamber", "committee", "bill", "recommendation", "outcome", "counts", "nominee")
            )
            if first.setdefault(key, v.get("url")) == v.get("url"):
                once.append(v)
        votes = once
        votes.sort(key=lambda v: (v["date"] or "", v["chamber"] or "", v["committee"] or ""))
        fm = {
            "kind": "committee-votes",
            "session": slug,
            "year": year,
            "version": 1,
            "source": "the chambers' committee minutes on azleg.gov (legtext/.../comm_min), via the Wayback Machine",
            "votes": len(votes),
            "meetings": len({(v["date"], v["chamber"], v["committee"]) for v in votes}),
        }
        out = [
            frontmatter.dump(fm),
            "",
            "Each committee roll call the minutes record (`azlex_tools.journals.committee_minutes`): the bill and the motion it "
            "decided, the recommendation, outcome and counts (House: ayes, nays, present, absent; Senate: ayes, nays, "
            "not voting); the members' votes are an attachment the minutes leave out. A meeting whose minutes the "
            "Wayback Machine did not capture is missing.",
            "",
            "| " + " | ".join(COLUMNS) + " |",
            "|" + "---|" * len(COLUMNS),
        ]
        out += ["| " + " | ".join(_cell(v.get(c)) for c in COLUMNS) + " |" for v in votes]
        (d / OUT_NAME).write_text("\n".join(out) + "\n")
        written[slug] = len(votes)
    return written


def load_session(path: Path) -> tuple[dict, list[dict]]:
    from azlex_tools import frontmatter

    fm, body = frontmatter.read(path)
    rows = []
    for line in body.splitlines():
        if not line.startswith("| ") or line.startswith("| date |"):
            continue
        cells = [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line.strip()[1:-1])]
        if len(cells) != len(COLUMNS):
            continue
        r: dict = dict(zip(COLUMNS, (c or None for c in cells)))
        for k in ("ayes", "nays"):
            r[k] = int(r[k]) if r[k] and r[k].isdigit() else None
        rows.append(r)
    return fm, rows


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("folder", type=Path, help="data/research/committee_minutes (minutes.jsonl and pdf/)")
    ap.add_argument("--write", type=Path, metavar="ROOT", help="write each session's committee-votes.md under ROOT (ars)")
    ap.add_argument("--ocr", action="store_true", help="OCR the first pages of every scanned report (no text layer)")
    args = ap.parse_args()
    if args.ocr:
        import pymupdf

        n = 0
        for pdf in sorted((args.folder / "pdf").glob("*/*/*")):
            if ocr_path(pdf).exists():
                continue
            try:
                if len("".join(cast(str, p.get_text()) for p in pymupdf.open(pdf)).strip()) >= 200:
                    continue
                ocr_first_pages(pdf)
                n += 1
            except Exception as e:  # one unreadable file is not the batch's
                print(f"{pdf}: {e}", file=sys.stderr)
        print(f"{n} scanned reports read by OCR into {OCR_DIR}")
        return 0
    if args.write:
        written = write_sessions(args.folder, args.write)
        print(f"{len(written)} sessions, {sum(written.values())} roll calls")
        return 0
    out = args.folder / "committee_votes.jsonl"

    def too_long(*_):
        raise TimeoutError("over 30 s")

    signal.signal(signal.SIGALRM, too_long)
    n = nv = 0
    with out.open("w", buffering=1) as f:
        for line in (args.folder / "minutes.jsonl").read_text().splitlines():
            rec = json.loads(line)
            signal.alarm(30)  # a file that takes longer is skipped and named, not left to stall the batch
            try:
                got = from_pdf(Path(rec["pdf"]))
            except Exception as e:  # one unreadable file is not the batch's
                print(f"{rec['pdf']}: {e}", file=sys.stderr)
                continue
            finally:
                signal.alarm(0)
            f.write(json.dumps({**{k: rec[k] for k in ("pdf", "url", "wayback_url", "sha256")}, **got}) + "\n")
            n += 1
            nv += len(got["votes"])
    print(f"{out}: {n} minutes, {nv} roll calls")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
