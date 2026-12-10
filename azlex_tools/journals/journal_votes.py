"""Floor roll calls from the Senate and House journals.

Each day's journal prints the roll calls taken on the floor: the order of business, a sentence saying what was
voted ("The following bills were read the third time by number and title, passed on roll call vote and signed in
open session"), then for each measure its number and title and the tally, every member named::

    House Bill 2116: An Act providing expenditure authority for school districts that previously
    undercounted students.

    AYES 59: Allen J, Andrade, Barto, Biasiucci, ..., Udall, Weninger, Speaker Bowers

    NOT VOTING 1: Chávez
    (Emergency)                                                                    (House, January 30, 2019)

A vote is kept with what the page gives: the chamber, the session (a special session's pages follow the regular
session's in the same journal, under their own running head), the day (the page's head), the measure, the motion
(from the sentence that introduces it, else the order of business), each tally with its printed count and the names
as printed, and the outcome where the journal states it. Two checks are recorded, never used to drop a vote: the
names listed agree with each printed count, and the counts add up to the chamber's 30 or 60 seats. A tally block of
PRESENT and ABSENT with no AYES is a quorum call, not a vote, and is left out.

    uv run python -m azlex_tools.journals.journal_votes data/research/journals --root ars

The journals of 1997-2013 the Arizona Memory Project holds (one item per chamber and session, scanned, its text layer
the library's OCR) are read the same way from a manifest of its items (``manifest_journals``, ``from_scan``): each
vote cites the item, and a session's file gains the chamber it lacks (``merge``), never replacing a chamber another
journal gave. With ``--out`` each journal's votes are written alone, to compare with the votes the index has.

    uv run python -m azlex_tools.journals.journal_votes --manifest data/research/azmemory_manifest/manifest_2026-11-19.tsv \\
        --files <folder of the items' PDFs> --years 2003-2013 --root ars --jobs 6
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from collections.abc import Sequence
from collections.abc import Set as AbstractSet
from pathlib import Path

from azlex.sessions import SEATS
from azlex_tools import frontmatter
from azlex_tools.session_laws import tosa

OUT_NAME = "floor-votes.md"
# the tallies in the order the journals print them; NOES (Senate) and NAYS (House) are both "no"
TALLIES = {
    "AYES": "yes",
    "NOES": "no",
    "NAYS": "no",
    "NOT VOTING": "not voting",
    "EXCUSED": "excused",
    "ABSENT": "absent",
    "VACANT": "vacant",
    "PRESENT": "present",
}
# the motions on a measure's passage, whose outcome its count decides
PASSAGE = {"third reading", "final reading", "conference report", "veto override"}
KINDS = ["yes", "no", "not voting", "excused", "absent", "vacant", "present"]


def _tally_words(s: str) -> str:
    """The 1991 House's longer tally words as the others: "EXCUSED FROM VOTING PURSUANT TO RULE 14D 1: Baird" is
    EXCUSED 1, and "VACANCIES IN DISTRICTS 6, 25 AND 26: 3" (the seats left by the year's resignations) VACANT 3."""
    # (and with no count: "EXCUSED FROM VOTING: Baird")
    s = re.sub(r"^EXCUSED\s+FROM\s+VOTING(?:\s+PURSUANT\s+TO\s+RULE\s+\w+)?(?=\s*\d*\s*:)", "EXCUSED", s)
    # (the districts as "6, 25 AND 26": no run of digits and spaces the engine could split every way, which hung on a
    # long line of the 1991 House journal)
    if m := re.match(r"^VACANC(?:Y|IES)\s+IN\s+(DISTRICTS?\s+\d+(?:\s*,\s*\d+)*(?:\s*,?\s*(?:AND|&)\s+\d+)?)\s*:\s*(\d+)\s*$", s):
        s = f"VACANT {m.group(2)}: {m.group(1).title()}"
    return s


# "AYES 27: Allen S, ...", "NOES 0", "AYES 23:· Aboud" (2007's OCR), "PRESENT: Aboud, ... President Bee--30"
# "NOT VOTING I: Pierce": OCR's I or l for a 1 before the colon (2015's scanned pages)
# "AYES: 30 Barton, ..." (2021 House): the count after the colon
_TALLY = re.compile(
    r"^(AYES|NOES|NAYS|NOT VOTING|EXCUSED|ABSENT|VACANT|PRESENT)\b\s*(?::\s*(?=\d+\s+[A-Z]))?(\d+|[Il](?=\s*[:;]))?\s*[:;·.,–-]*\s*(.*)$"
)
_MEASURES = {
    "bill": "B",
    "joint resolution": "JR",
    "concurrent resolution": "CR",
    "concurrent memorial": "CM",
    "joint memorial": "JM",
    "resolution": "R",
    "memorial": "M",
}
# "Senate Bill 1227:", "House Concurrent Resolution 2001:", "HB 2116:", "SCR1001:"
_MEASURE = re.compile(
    r"^(?:(Senate|House)\s+(Bill|Joint Resolution|Concurrent Resolution|Concurrent Memorial|Joint Memorial|Resolution|Memorial)"
    # a note before the colon: "Senate Bill 1825(Substituted for HB 2897): An Act ..." (2021); "(On Reconsideration)" is
    # the motion's, read where the vote is (a reconsidered passage)
    r"|([SH])(B|JR|CR|CM|JM|R|M))\s*(\d{3,4}|(?:(?<=Bill )|(?<=Resolution )|(?<=Memorial ))\d{1,2})\s*(?:\((?![^)]*(?i:reconsideration))[^)]{0,80}\)\s*)?[:;]\s*(.*)$"  # not "Senate Bill 1043, do pass amended" (a report)
)
# "Senate Bill 1086"; "Senate Bill No. 30" (1967-1970: the numbers of one to three digits, after "No.")
_MEASURE_IN_TEXT = re.compile(
    r"\b(Senate|House)\s+(Bill|Joint Resolution|Concurrent Resolution|Concurrent Memorial|Joint Memorial)\s+"
    # and "House Bill 2, entitled:" (1969-1970), "Senate Bill 9, An Act relating to ..." (1971 Senate)
    # ("Senate Bill No, 24": the stop read as a comma, the 1955 Senate)
    r"(?:(\d{3,4})|[Nn][Oo][.,]?\s*(\d{1,4})|(\d{1,3})(?=['’]?,\s*(?:entitled|by|An['’]?|A)\b))\b"
)
# (before 1997, and a resolution or memorial of one chamber: "Senate Memorial No. 1, by Senators Holsclaw, ...", 1968
# Senate)
_MEASURE_IN_TEXT_WIDE = re.compile(
    r"\b(Senate|House)\s+(Bill|Joint Resolution|Concurrent Resolution|Concurrent Memorial|Joint Memorial|Resolution|Memorial)\s+"
    # and "House Bill 2, entitled:" (1969-1970), "Senate Bill 9, An Act relating to ..." (1971 Senate)
    # ("Senate Bill No, 24": the stop read as a comma, the 1955 Senate)
    r"(?:(\d{3,4})|[Nn][Oo][.,]?\s*(\d{1,4})|(\d{1,3})(?=['’]?,\s*(?:entitled|by|An['’]?|A)\b))\b"
)
_WEEKDAY = r"(?:Mon|Tues?|Wed(?:nes)?|Thur?s?|Fri|Satur|Sun)[a-z.]*day"
_MONTHS: tuple[str, ...] = tuple("January February March April May June July August September October November December".split())
# "Thursday, January 31, 2019", "Tues.day, April 3, 2007" (OCR)
# "Monday, April 30, 2018", and "Monday, April 30, 2018 Day" where the head's day count is set on two lines
_DAY = re.compile(
    rf"^\s*{_WEEKDAY.replace('[a-z.]*', '[a-z.]*')}\s*,?\s*({'|'.join(_MONTHS)})\s+(\d{{1,2}}),?\s*(\d{{4}})(?:\s+Day)?\s*$", re.I
)
# the day count's first line ("One Hundred Thirteenth"): number words only, so a surname alone on a line is kept
_NUMBER = r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|[a-z]+teen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|and)"
_ORDINAL = (
    r"(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth|[a-z]+teenth|[a-z]+tieth|hundredth)"
)
_DAY_COUNT = re.compile(rf"^\s*(?:{_NUMBER}[- ]){{0,4}}{_ORDINAL}\s*$", re.I)
_ORDINALS: tuple[str, ...] = tuple("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth".split())
# a page's running head for its session: "FIRST SPECIAL SESSION", "First Regular Session", "FIRST REGULAR SESSION – 2021"
_SESSION = re.compile(rf"^\s*({'|'.join(_ORDINALS)})\s+(regular|special)\s+session\s*(?:[–-]\s*\d{{4}})?\s*$", re.I)
# a special session's running head in the 1977-1986 journals: "58 SENATE JOURNAL -- SECOND SPECIAL SESSION",
# "HOUSE JOURNAL-FIRST SPECIAL SESSION 11"
_SESSION_HEAD = re.compile(
    rf"^\s*(?:\d{{1,4}}\s+)?(?:HOUSE|SENATE)\s+JOURNAL\s*[-–—]+\s*({'|'.join(_ORDINALS)})\s+(REGULAR|SPECIAL)\s+SESSION"
    r"(?:\s+\d{1,4})?\s*$",
    re.I,
)
_RUNNING = re.compile(
    # ("344 JOURNAL OF THE: HOUSE", 1963 House: a speck read after THE)
    r"^\s*(?:\d{1,4}|(?:\d{1,4}\s+)?(?:JOURNAL OF THE[:;.,]? (?:SENATE|HOUSE)(?: OF REPRESENTATIVES)?|HOUSE JOURNAL|SENATE JOURNAL"
    r"|(?:[A-Za-z]+[- ]){0,4}[A-Za-z]+(?:st|nd|rd|th)[ .]{0,2}Day)"  # "Seventeenth Day", "Thirty-second Day"
    r"(?:\s+\d{1,4})?"  # the page's number beside it: "JOURNAL OF THE SENATE 155", "98 JOURNAL OF THE HOUSE" (1977-1986)
    r"\s*[.'·_]{0,3})\s*$"  # a scan's specks after a head: "JOURNAL OF THE SENATE .", "Eighth.Day" (1999-2001 Senate)
    # (or around the page's number: "JOURNAL OF THE SENATE : 155", "98 } JOURNAL OF THE HOUSE", "JOURNAL OF THE HOUSE: 98",
    # "‘JOURNAL OF THE HOUSE 98", the 1957-1996 scans)
    r"|^\s*[^\w\s]{0,2}\s*(?:\d{1,4}\s*[^\w\s]{0,2}\s*)?JOURNAL OF THE[^\w\s]{0,2} (?:SENATE|HOUSE)(?: OF REPRESENTATIVES)?"
    r"(?:\s*[^\w\s]{0,2}\s*\d{1,4})?\s*[^\w\s]{0,3}\s*$",
    re.I,
)
# the orders of business a roll call is taken under, and the motion each implies when no sentence says
_ORDERS = [
    (r"CONFERENCE", "conference report"),
    (r"FINAL (?:READING|PASSAGE)", "final reading"),
    (r"CONCURRENCE", "concur"),
    (r"THIRD READING|CONSENT CAL", "third reading"),
    (r"RECONSIDER", "reconsider"),
    (r"COMMITTEE OF THE WHOLE", "committee of the whole"),
    (r"EXECUTIVE (?:CONFIRMATION|NOMINATION)|CONFIRMATION", "confirmation"),
    (r"UNFINISHED BUSINESS", None),
]
# a motion to pass a measure over the Governor's veto, not a sentence that only names an override or a veto (a bill's
# title, "school district budget override elections", 1977 Senate HB2025): "moved the passage of Senate Bill 39, the
# Governor's veto notwithstanding" (OCR: "nctwithstanding", "not- withstanding", "notwith- standing"), "become law the
# governor's veto to the contrary notwithstanding" (1947-1980 House), "be passed, overriding the Governor's veto"
# (1981-1984 House), "that the House override the Governors veto of House Bill 2378" (2003), "moved the passage of
# Senate Bill 1635 to override the Governor's veto", "announced the motion required a two-thirds vote to override";
# "pursuant to Article V, Section 7 of the Constitution of Arizona, that House Bill 2509 become law notwithstanding the
# Governor's objections" (2023 House p. 407: the word before the objections, not after)
_OVERRIDE_MOTION = (
    r"\bveto\b[^.]{0,40}?\bn[oc]t-?\s?with-?\s?stand"
    r"|\bobjections?\b[^.]{0,60}?\bn[oc]t-?\s?with-?\s?stand"
    r"|\bn[oc]t-?\s?with-?\s?standing\s+(?:the\s+)?(?:Gov\S*\s+)?(?:objections?|veto)\b"
    r"|\boverrid(?:e|ing)\s+(?:of\s+)?(?:the\s+)?(?:Gov|veto)"
    r"|\bthe\s+override\s+(?:failed|passed|carried|prevailed|motion)"  # "on the roll call vote the override failed to pass"
    r"|\bover\s+the\s+(?:Gov\S*\s+)?veto\b"
    r"|\bveto\b[^.]{0,60}?\bbe\s+overridden\b"  # "moved that the Governor's veto of Senate Bill 1002 be overridden"
)
_NOT_AN_OVERRIDE = r"\bdeclines?\s+to\s+entertain\b[^.]{0,80}?\boverrid|\blegal\s+challenge\s+to\s+the\s+Governor"
# the measure an override's own motion names: "House Bill 19 become law the Governor's veto to the contrary
# notwithstanding" (1964 House: a number of two digits and no "No."), "moved the passage of House Bill 2378 to
# override the Governor's veto" (2003 Senate), "override the Governors veto of House Bill 2378" (2003 House)
_OVERRIDE_MEASURE = re.compile(
    r"\b(Senate|House)\s+(Bill|Joint Resolution|Concurrent Resolution|Concurrent Memorial|Joint Memorial|Resolution|Memorial)"
    r"\s+(?:[Nn][Oo][.,]?\s*)?(\d{1,4})\b(?=[^.]{0,160}?(?:" + _OVERRIDE_MOTION + r"|\bbecome\s+law\b))"
    r"|\bveto\s+of\s+(Senate|House)\s+(Bill|Joint Resolution|Concurrent Resolution|Concurrent Memorial|Joint Memorial"
    r"|Resolution|Memorial)\s+(?:[Nn][Oo][.,]?\s*)?(\d{1,4})\b",
    re.I,
)


def override_measure(texts: Sequence[str]) -> str | None:
    """The measure an override motion names ("SB1635"), read from the last of ``texts`` that names one
    (``_OVERRIDE_MEASURE``): the vote's own paragraph, then the ones before it since the last vote ("Senator Pace moved
    the passage of Senate Bill 1635 to override the Governor's veto ..." / "The President announced the motion required
    a two-thirds vote to override the Governor's veto. The motion carried by the following vote:", 2021 Senate p. 474)."""
    for text in reversed(texts):
        text = re.sub(r"(?<=[a-z])- (?=[a-z])", "", text)  # "Sen- ate Bill No. 28" broken at the line
        if found := list(_OVERRIDE_MEASURE.finditer(text)):
            m = found[-1]
            house, kind, number = (m.group(1), m.group(2), m.group(3)) if m.group(1) else (m.group(4), m.group(5), m.group(6))
            return house.title()[0] + _MEASURES[re.sub(r"\s+", " ", kind).lower()] + number
    return None


def override_need(n_seats: int) -> int:
    """The ayes a veto override needs: two-thirds of the members elected (Ariz. Const. art. V, sec. 7), rounded up
    (13 of 19 senators, 39 of 58 representatives: the 1948 House's SB47, 38-9, was "Lost")."""
    return -(-2 * n_seats // 3)


def passage_need(motion: str | None, n_seats: int) -> int:
    """The ayes a passage motion needs: two-thirds for a veto override (``override_need``), else a majority."""
    return override_need(n_seats) if motion == "veto override" else n_seats // 2 + 1


# a motion to reconsider, moved or "Motion by" a member (the titles' stops are no sentence's end), or a rule suspended
# for its purpose
_RECONSIDER_MOTION = (
    r"\b(?:moved|motion\s+(?:made\s+)?by)\b(?:[^.]|\b(?:Mr|Mrs|Ms|Messrs|Dr|No)\.){0,160}?\breconsider"
    r"|purpose of reconsideration"
)
# the motion a sentence introducing roll calls names, most specific first
_MOTIONS = [
    # an appeal of the Chair's ruling during a bill's debate ("Mr. Lieberman appealed the ruling of the Chair ... Failed
    # by the following vote", 2021 SB1485; 2019 SB1451 in Committee of the Whole): the site's "Misc Motion", not the
    # bill's reading
    (r"appealed\s+the\s+(?:ruling|decision)\s+of\s+the\s+chair|appeal\s+of\s+the\s+(?:chair|ruling)", "miscellaneous motion"),
    # "Motion by Member De Los Santos that the motion by Member Biasiucci be amended ..." (2024 HB2209): the site's
    # "Motion to Amend" in Committee of the Whole, not the Committee's report
    (r"\bmotion\b[^.]{0,120}?\bthat\s+the\s+motion\s+by\b[^.]{0,120}?\bbe\s+amended", "cow motion to amend"),
    # a motion to reconsider (or to suspend a rule for it) names the vote it would undo: "moved that the Senate
    # reconsider its action whereby it failed to pass Senate Bill 1457 on Final Reading" is not a final reading; nor
    # "Motion by Mr. Wilson, seconded by Mr. Bagnall, that the House re- consider its action whereby on Third Reading of
    # Bills, it failed to pass Senate Bill No. 186" (1957 House p. 463)
    (_RECONSIDER_MOTION, "reconsider"),
    # a chamber's refusal to concur and its request for a conference ("that the House do not concur in the Senate
    # amendments to House Bill 2412 and a Free Conference Committee be appointed", 1987): a motion, not the report's
    # adoption
    (
        r"\b(?:do|does|did)\s+not\s+concur\b|\brefuse[sd]?\s+to\s+concur\b"
        r"|\bconference\s+committee\s+be\s+appointed\b|\brequest\w*\s+(?:a\s+)?(?:free\s+)?(?:joint\s+)?conference\b"
        r"|\bconferees\s+be\s+instructed\b",
        "miscellaneous motion",
    ),
    # (and "that the House adopt the Free Joint Conference Report on House Concurrent Resolution No. 1", 1956 House)
    (r"conference committee|conference report", "conference report"),
    (r"\bfinal time\b|final reading|final passage", "final reading"),
    (r"\bconcur(?:s|red|rence)?\b", "concur"),  # not "Concurrent Resolution"
    (r"third time|third reading", "third reading"),
    (r"reconsider", "reconsider"),
    (r"committee of the whole", "committee of the whole"),
    (r"confirm|nominat", "confirmation"),
    # a motion that speaks of an override without making one: "Whereas, the House declines to entertain an attempt to
    # override the Governor's purported line-item veto of House Bill 2661 ... I move that the House ... join with the
    # Senate to bring a legal challenge to the Governor's line-item veto" (2006 House p. 119, carried 37-18 on a majority)
    (_NOT_AN_OVERRIDE, "miscellaneous motion"),
    (_OVERRIDE_MOTION, "veto override"),
]
_BARE_RESULT = re.compile(
    r"\W*(?:[A-Z][\w ]{0,60}?\s)?(?:passed|failed|carried|lost|prevailed)\b[^.]{0,60}?by the following\s+(?:roll call\s+)?vote[:.]?[·\s]*",  # "vote:··" (a scan's specks; not 2023's "vote:*/**", a remote member's mark)
    re.I,
)
# the sentence's counts set apart from it by the page's end ("... The motion was agreed to on roll call which resulted:"
# / "Ayes 26, Not voting 2, as follows:", 1959 Senate pp. 450-451): the one paragraph
_BARE_COUNTS = re.compile(
    r"(?:(?:Ayes|Noes|Nays|Not\s+voting|Absent|Excused)\s+\d{1,2}\s*,?\s*(?:and\s+)?)+as\s+follows\s*[:;.]?", re.I
)
# "The following bills were read the third time by number and title, passed on roll call vote and signed ..."
# an item of the Committee of the Whole's report as the House journal lists it: "HB 2094, do pass amended", "SB 1124,
# failed to pass", "HB 2061, be retained on the Calendar"
_REPORT_ITEM = re.compile(
    r"\b([HS](?:B|CR|CM|JR|JM|R|M))\s?(\d{4}),\s*(?=do\s+pass|failed|be\s+retained|be\s+held|retained)", re.I
)
_INTRO = re.compile(r"^The following\b.*\broll call\b", re.I | re.S)
# a heading's sentence of any wording, roll call or none: "The following bill failed to obtain the three-fourths vote
# required pursuant to Article IV, Part l, Section l, Constitution of Arizona:" (2007 Senate SB1188)
_HEAD_SENTENCE = re.compile(r"^The following\b", re.I)
# a measure's heading the reader takes for a paragraph: "House Bill 2748 (on Reconsideration): An Act ..." (2022 House)
_RECONSIDERED_HEAD = re.compile(r"^(?:Senate|House)\s+\w+(?:\s+\w+)?\s+\d{4}\s*\(\s*on\s+reconsideration\s*\)\s*:", re.I)
# a single measure's heading ("The following bill was ...", "The following measure failed ..."), not a run's ("bills")
_SINGULAR_HEAD = re.compile(r"^The following\s+(?:bill|measure|resolution|memorial)\b(?!s)", re.I)
# the emergency's failing, not the measure's: "failed to receive a two-thirds vote to enact the emergency" (2015 House
# SB1271), "failed to obtain the emergency clause and failed to obtain the three-fourths vote" (2009 Senate HB2603)
# only the emergency's or a section's failing, the measure itself passing: "failed to receive the two-thirds vote
# necessary to enact the emergency" (2012 House HB2775), "failed to receive the three-fourths vote required to enact
# section I of the bill" (2012 House SB1122)
_EMERGENCY_FAILED = re.compile(
    r"\bfail\w*\s+to\s+(?:obtain|receive|get)\s+(?:the\s+|a\s+)?(?:required\s+)?"
    r"(?:two-thirds\s+vote\s+(?:(?:required|necessary)\s+)?(?:to\s+enact|for)\s+the\s+emergency|emergency"
    r"|three-fourths\s+vote\s+(?:(?:required|necessary)\s+)?to\s+enact\s+sections?\s+[\w.,\s-]{1,60}?\s+of\s+the"
    r"\s+(?:bill|measure))(?:\s+clause)?"
    # a section's failing printed before the verb: "signed in open session and transmitted to the House (Section 3 of the
    # bill failed to obtain the affirmative three-fourths vote ...)" (2005 Senate SB1118, 17-12, vetoed: the bill passed)
    r"|\bsections?\s+[\w.,\s-]{1,40}?\s+of\s+the\s+(?:[bo]ill|measure)\s+fail\w*\s+to\s+(?:obtain|receive|get)\b",
    re.I,
)


def heading_result(text: str | None) -> str | None:
    """The result a heading's sentence prints of the measures under it: "passed" ("... passed on roll call vote and
    signed in open session", "PASSED on roll call vote, FAILED to obtain the required three-fourths vote ... to enact
    sections 36-2856 ... of the measure": the measure passed, a part did not), "failed" ("... failed on roll call vote",
    "failed to pass", "failed to obtain the three-fourths vote", "failed to receive the number of votes required for
    enactment"), None where it prints neither or only the emergency's or a section's failing (``_EMERGENCY_FAILED``);
    "passed" too where it prints the measure signed in open session or sent on, and no failing of its own."""
    if not text:
        return None
    t = re.sub(r"\s+", " ", re.sub(r"(?<=[a-z])- (?=[a-z])", "", text))
    t = re.sub(r"\bfail\w*\s+to\s+pass\b", "failed", t, flags=re.I)
    if re.search(r"\b(?:passed|adopted)\b", t, re.I):
        return "passed"
    if re.search(r"\bfail(?:ed|s)?\b", _EMERGENCY_FAILED.sub(" ", t), re.I):
        return "failed"
    # signed and sent on, no failing of its own printed: "read on Third Reading ..., signed in open session and
    # transmitted to the House" (2005 Senate SB1118)
    if re.search(r"\bsigned\s+in\s+open\s+session\b|\btransmitted\s+to\s+the\s+(?:House|Senate|Governor)\b", t, re.I):
        return "passed"
    return None


_HEADING = re.compile(r"^[A-Z][A-Z ,'’&().:-]{5,}$")


def _date(m: re.Match) -> str:
    return f"{int(m.group(3)):04d}-{_MONTHS.index(m.group(1).title()) + 1:02d}-{int(m.group(2)):02d}"


def slug_from_year(year: int, ordinal: str, kind: str) -> str:
    """The session a journal's pages belong to: its year's regular session, or a special session of that
    legislature ("53rd-legislature-1st-special-session")."""
    regular = tosa.regular_slug(year)
    if kind.lower() == "regular":
        return regular
    n = _ORDINALS.index(ordinal.lower()) + 1
    return re.sub(r"-\d+(?:st|nd|rd|th)-regular-session$", f"-{tosa.ordinal(n)}-special-session", regular)


def measure(m: re.Match) -> str:
    """ "HB2116", "SCR1001" from a measure heading or mention."""
    if m.group(1):
        return m.group(1)[0] + _MEASURES[m.group(2).lower()] + m.group(5)
    return m.group(3) + m.group(4) + m.group(5)


def lines(
    doc, year: int | None = None, text=None, session: tuple[str, str] | None = None
) -> list[tuple[int, str | None, str | None, str]]:
    """(page, date, session, line) for every line of the journal's text that is not a page's running head; the date
    and session are those of the page's own head, carried forward from the last page that printed one, each head's
    day settled by ``settle_head`` (the journal's year or the next, the weekday it prints, the heads before it), so a
    day that is no calendar day is never given. ``text`` reads a page
    (``scan_text`` for a library's scan; else its text layer as is); ``session`` is the one the journal is of, until
    a head says another (an Arizona Memory journal is one session's, bound alone)."""
    out, day = [], None
    after = None  # the calendar day a sitting ran into past midnight, while the heads still print the day it began
    evening = None  # the head day whose sitting has printed a p.m. time
    for i, page in enumerate(doc):
        body = False  # a line of the page's text, not its head, seen yet
        lead = False  # a scan's blank line seen in its head
        for raw in (text(page) if text else page.get_text()).splitlines():
            s = raw.strip()
            # a head with a mark before it ("* Monday, June 22, 2009", 2009 House p. 339); the 2020 House journal's
            # "NOT VOING – Cook, Gabaldón, Kern"
            s = re.sub(r"^[*•·]\s*(?=" + _WEEKDAY + r")", "", s, flags=re.I)
            s = re.sub(r"^NOT\s+VO[IT]?ING\b", "NOT VOTING", s)
            # the page's number on the head's line: "124 Thursday, February 5, 1981", "... 1981 125" (1977-1986)
            m = _DAY.match(s) or (None if body else _DAY.match(re.sub(r"^\d{1,4}\s+|\s+\d{1,4}$", "", s)))
            if new := (_date(m) if m else (_bare_day(s, year) or (None if body else (_head_day(s) or _misread_head(s))))):
                new = settle_head(new, s, day, year)
                if new is None:  # an impossible day and none before it to keep: the head is dropped
                    continue
                if new != day:
                    after = None
                day = new
                continue
            # "At 12:16 a.m. on June 14, 2013 the Senate stood at recess" under heads of June 13: the votes after it
            # were taken on the 14th (2013 SB1374's final reading; 2021 SB1823's third reading)
            if day and (m := _RECONVENED.search(s)):
                # a sitting recessed and called to order days later under the same heads ("the President called the
                # Senate to order on Friday, June 27, 2025 at 10:42 a.m.", heads of June 25): that day's
                when = _date(m)
                if calendar_day(when) and day < when <= _next_day(day, 7):
                    after = when
            elif day and (m := _PAST_MIDNIGHT.search(s)):
                when = _date(m)
                if _next_day(day) == when:
                    after = when
                elif when == day:
                    # "At 12:39 a.m., Wednesday, July 1, 1992, Speaker Hull called the House to order" under heads of
                    # July 1 after the 9:56 p.m. recess of June 30's sitting (1992 House p. 573; 1993's p. 394, April
                    # 17): the heads already give the calendar day, so a later small-hours time is not another midnight
                    evening = None
            # a small-hours time with no date after the sitting's afternoon ("the Senate at 12:17 a.m. resolved itself
            # into Committee of the Whole", 2008, under heads of June 25 after its p.m. business): past midnight; a
            # time after "until" is the next sitting's
            elif day and not after:
                clock = re.sub(r"\buntil\b.*$", "", s, flags=re.I)
                # an evening time, 5 to 11 p.m.: the 2022 House's "at 12:17 p.m." then "At 12:19 a.m., the House
                # Additional Committee of the Whole was dissolved" is a misprint for p.m., not midnight
                if re.search(r"\b(?:[5-9]|1[01]):\s?\d\d\s*p\.\s?m\.", clock):
                    evening = day
                elif evening == day and re.search(r"\b(?:12|[1-5]):\s?\d\d\s*a\.\s?m\.", clock):
                    after = _next_day(day)
            if m := _SESSION_HEAD.match(s):  # "SENATE JOURNAL -- SECOND SPECIAL SESSION" (1977-1986), its page number by it
                session = (m.group(1).lower(), m.group(2).lower())
                continue
            if m := _SESSION.match(s):
                session = (m.group(1), m.group(2))
                continue
            # an OCR'd page's stray ":" or "|" (2009 House); not a dash, the histories' title mark on a line of its own
            # the day count only in the head: "Forty-ninth" alone on a line of a bill's title (2009) is the title's
            if (
                _RUNNING.match(s)
                or (not body and _DAY_COUNT.match(s))
                # an OCR'd speck in the page's head ("IAI" over "NAYS", 2009 House p. 157)
                or (not body and re.fullmatch(r"[A-Z]{1,3}", s) and s not in ("AYES", "NAYS", "NOES"))
                or (not body and re.fullmatch(r"\d{1,4}\.", s))  # a scan's page number "468." (1997 House p. 477)
                # a scan's rules and specks: "------______ ,_, __" over a page's head (1998 Senate p. 276), a rule
                # under a page's last tally (1999 Senate p. 377, its NOES over the page)
                or (text and len(s) >= 4 and re.fullmatch(r"[\W_]+", s))
                # a scan's specks between two tallies ("· ··", 1997 House p. 512)
                or (re.fullmatch(r"[\W_]{1,3}", s.replace(" ", "")) and len(s) <= 8 and not re.search(r"[-–—]", s))
            ):
                continue
            if text and not body and not s:
                # a scan's head is set apart from the text by the space a paragraph's end takes (``scan_text``): a
                # paragraph run on from the page before is not ended by it
                lead = True
                continue
            if text and not body and s and lead:
                prev = next((r[3] for r in reversed(out) if r[3]), "")
                if prev and not (re.match(r"[a-z\d(]", s) or not re.search(r"[.:;)]\s*$", prev)):
                    out.append((i + 1, after or day, session, ""))
                lead = False
            body = body or bool(s)
            out.append((i + 1, after or day, session, s))
    return out


# a page head's day as a scan's OCR reads it: the weekday garbled ("l\\1onday", "1vlonday", "M.onday"), the words run
# together or a mark after the month, a 1 read as I or l, a 0 as O, an 8 as B, a 5 as S ("Februaryl0, 1997", "March
# I 0, 1997", "Aprill, 1997", "Monday,AprilB,2002", "Monday,AprillS,2002", "Tuesday, March, 16, 2004"), the year in
# letters or marks ("January 18, l 999", "February 6, 200 l", "January 20, 200?"), a speck after it ("March 3, 2005 _");
# 1997-2013 House
_HEAD_DAY = re.compile(
    rf"^\s*[^\s,;]{{5,12}}\s*[,;._]*\s*((?i:{'|'.join(_MONTHS)}))\s*[,.-]?\s*([\dIlOBS](?:\s?[\dIlOBS])?)\s*[,.;]\s*"
    r"([\dIlOX?~'’](?:\s?[\dIlOX?~'’]){3})\s*[\W_]*$"
)


# a day's heading with no year, in capitals on a line of its own: "WEDNESDAY, JANUARY 12" (1947-1956, both chambers),
# the year the journal's
_BARE_DAY = re.compile(
    rf"^(?:MONDAY|TUESDAY|WEDNESDAY|THURSDAY|FRIDAY|SATURDAY|SUNDAY)\s*[,.]?\s*({'|'.join(m.upper() for m in _MONTHS)})"
    r"\s+(\d{1,2})\s*[,.]?$"
)


def _bare_day(s: str, year: int | None) -> str | None:
    """The day of a heading that prints no year (``_BARE_DAY``), before 1957 only, in the journal's year."""
    if not year or year >= 1957 or not (m := _BARE_DAY.match(s)) or not 1 <= int(m.group(2)) <= 31:
        return None
    return f"{year:04d}-{[x.upper() for x in _MONTHS].index(m.group(1)) + 1:02d}-{int(m.group(2)):02d}"


def _head_day(s: str) -> str | None:
    """The day a page head prints, as YYYY-MM-DD, read through a scan's OCR slips (``_HEAD_DAY``); a year it does not
    print plainly is 0000 (``lines`` takes the journal's)."""
    if not (m := _HEAD_DAY.match(s)):
        return None
    digits = lambda x: x.replace(" ", "").translate(str.maketrans("IlOBS", "11085"))
    day, year = int(digits(m.group(2))), digits(m.group(3)).replace("’", "").replace("'", "")
    year = int(year) if year.isdigit() and len(year) == 4 else 0
    if not 1 <= day <= 31:
        return None
    month = [x.lower() for x in _MONTHS].index(m.group(1).lower()) + 1
    return f"{year:04d}-{month:02d}-{day:02d}"


def calendar_day(day: str | None) -> bool:
    """Whether ``day`` (YYYY-MM-DD) is a real calendar day: not "1963-03-35", not a year 0000."""
    import datetime as dt

    try:
        return day is not None and dt.date.fromisoformat(day).year > 1
    except ValueError:
        return False


# the weekday a page head opens with, its page number perhaps before it: "TUESDAY, MARCH 5, 1963", "124 Thursday, ..."
_HEAD_WEEKDAY = re.compile(r"^\W*(?:\d{1,4}\s+)?(mon|tue|wed|thu|fri|sat|sun)[a-z.]*day\b", re.I)
_WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def settle_head(new: str, head: str, day: str | None, year: int | None) -> str | None:
    """The day a page head gives, from ``new`` as read off it (YYYY-MM-DD; the year 0000 where the head prints none
    plainly, the day perhaps none: "TUESDAY, MARCH 35, 1963"), the head's own text, the day the heads before it gave,
    and the journal's year.

    The day is that of the journal's year, a head that prints another being misprinted or misread ("Thursday, March 2,
    2016" in the 2017 House journal; "2004" in 2014's; "May 16, 1371"), except: a December of the year before is kept;
    and in a session that runs over the new year, a day after an autumn head is the next year's where the weekday
    the head prints is that year's ("Tuesday, January 8" after December 1979's heads in the 1979-1980 journal of the
    2nd special session is 1980's: 1979's January 8 was a Monday; with no weekday read, where the head prints the next
    year). A day whose weekday is not the one the head prints, or that is no calendar day, is a misread: the day before
    it where that has the weekday (a page of a day's sitting: "TUESDAY, MARCH 35, 1963", "TUESDAY, MARCH 26, 1962"
    among heads of March 20, "Monday, May 16, 1371" among May 10), else the next day within a week that has it
    ("THURSDAY, MARCH 29" after Wednesday, March 19, 1947: the 20th, the session's last day). None where no day can
    be given (an impossible day with no head before it)."""
    import datetime as dt

    def real(y: int, m: int, d: int) -> dt.date | None:
        try:
            return dt.date(y, m, d) if y > 1 else None
        except ValueError:
            return None

    y, mo, d = int(new[:4]), int(new[5:7]), int(new[8:10])
    if not year:
        return new if calendar_day(new) else day
    if y == year - 1 and mo == 12 and calendar_day(new):
        return new
    wd = _WEEKDAYS.index(w.group(1).lower()) if (w := _HEAD_WEEKDAY.match(head)) else None
    prev = dt.date.fromisoformat(day) if day else None
    over_new_year = prev is not None and (prev.year == year + 1 or (prev.year == year and prev.month >= 10))
    found = []
    for yy in (year, year + 1):
        c = real(yy, mo, d)
        if c is None or (yy == year and prev is not None and prev.year == year + 1):  # the heads past the new year
            continue
        # the next year's day: after an autumn head, within four months of it, by its weekday (or the year it prints)
        if yy == year + 1 and not (
            over_new_year and prev is not None and (c - prev).days <= 120 and (wd is not None or y == year + 1)
        ):
            continue
        if wd is not None and c.weekday() != wd:
            continue
        found.append(c)
    if found:
        later = [c for c in found if prev is None or c >= prev]
        return (later or found)[0].isoformat()
    if prev is None:
        c = real(year, mo, d)
        return c.isoformat() if c else None
    # the day the heads before gave, its weekday misread or misprinted: the day stands ("472 Wednesday, May 28, 1992"
    # among heads of Thursday, May 28, 1992 Senate)
    if wd is None or prev.weekday() == wd or real(year, mo, d) == prev:
        return day
    after = next(prev + dt.timedelta(days=k) for k in range(1, 8) if (prev + dt.timedelta(days=k)).weekday() == wd)
    # the next day with the weekday, the printed day a misread of it ("29" for the 20th, "17" for the 7th, 1957 House;
    # "Jeomary 19" read as May) or no calendar day; but a calendar day within the week after the heads before, its
    # digits not one edit from the weekday's day's, is the day as printed and its weekday the misprint: "Wednesday,
    # June 10, 2021" after Monday, June 7's heads (2021 House p. 482, the text layer, no OCR; the next day's journal
    # approves "the Journal of Thursday, June 10, 2021")
    printed = real(year, mo, d)
    a, b = str(d), str(after.day)
    one_edit = (len(a) == len(b) and sum(x != y for x, y in zip(a, b)) == 1) or (
        abs(len(a) - len(b)) == 1 and any(s[:i] + s[i + 1 :] == t for s, t in ((a, b), (b, a)) for i in range(len(s)))
    )
    if printed is not None and 0 < (printed - prev).days <= 7 and not one_edit:
        return printed.isoformat()
    return after.isoformat()


# a page's head as Tesseract misreads it, its page number beside it: "Thowsday, Jamary 30, 1986 77" (1986 House)
_MISREAD_HEAD = re.compile(
    r"^\s*(?:\d{1,4}\s+)?[A-Za-z]{5,10}[,.]?\s+([A-Za-z]{3,10})\s+(\d{1,2}),?\s+(19\d\d)(?:\s+\d{1,4})?\s*$"
)


def _misread_head(s: str) -> str | None:
    """The day of a page head whose weekday and month are misread (``_MISREAD_HEAD``), the month the one its letters
    are nearest, or None."""
    import difflib

    if not (m := _MISREAD_HEAD.match(s)):
        return None
    month = difflib.get_close_matches(m.group(1).lower(), [x.lower() for x in _MONTHS], n=1, cutoff=0.6)
    if not month or not 1 <= int(m.group(2)) <= 31:
        return None
    return f"{int(m.group(3)):04d}-{[x.lower() for x in _MONTHS].index(month[0]) + 1:02d}-{int(m.group(2)):02d}"


def scan_text(page) -> str:
    """A scanned page's text layer (a library's OCR) as ``page.get_text()`` gives it, with a blank line where the
    space before a line is plainly more than the page's line spacing: the OCR prints no blank lines, and the reader
    takes a paragraph's end (a title's, a motion's) from one. The 2003 House journal sets its lines 8.4 points apart
    and its paragraphs 16.8."""
    rows = [
        (line["bbox"][1], "".join(s["text"] for s in line["spans"]))
        for block in page.get_text("dict", flags=_pymupdf().TEXTFLAGS_TEXT)["blocks"]
        for line in block.get("lines", [])
    ]
    steps = sorted(b[0] - a[0] for a, b in zip(rows, rows[1:]) if b[0] - a[0] > 2)
    pitch = steps[len(steps) // 4] if steps else 0  # the lines of a paragraph are most of a page's
    out, last = [], None
    for y, text in rows:
        if last is not None and pitch and y - last > 1.5 * pitch:
            out.append("")
        out.append(text)
        last = y
    return "\n".join(out) + "\n"


_PAST_MIDNIGHT = re.compile(
    rf"\b(?:12|1|2|3|4|5):\d\d\s*a\.\s?m\.?,?\s*(?:on\s+)?(?:{_WEEKDAY},?\s*)?({'|'.join(_MONTHS)})\s+(\d{{1,2}}),?\s*(\d{{4}})",
    re.I,
)


_RECONVENED = re.compile(
    rf"\bcalled\s+(?:the\s+(?:Senate|House)\s+)?to\s+order\s+on\s+(?:{_WEEKDAY},?\s*)?({'|'.join(_MONTHS)})\s+(\d{{1,2}}),?\s*(\d{{4}})",
    re.I,
)


def _next_day(day: str, days: int = 1) -> str:
    import datetime as dt

    return (dt.date.fromisoformat(day) + dt.timedelta(days=days)).isoformat()


# a line of prose, not names: three words in lower case ("Senator Verschoor's motion carried by the following")
_PROSE = re.compile(r"(?:\b[a-z]{3,}\b.*){3}")
_UNFINISHED = re.compile(r"(?:[,-]|\b(?:Speaker|President|Pro Tempore|Speaker Pro|Chairman|Majority Leader))\s*$")


# the count printed after the names: "... President Bee--30" (2007), "... Speaker Kelley--55." / "-55." / "--5 5."
# (1977-1981, where the tally word stands alone: "AYES:")
_TOTAL = re.compile(
    # "--9. i": a speck after it; "Turley — 54." (1967-1970); "Walker—27. NCEE EA" (Tesseract's specks after it, no comma)
    # "Speaker Cook—T74" (Tesseract, 1959): a letter read in the dash
    # (or a mark: "—>51", '—"71', "—®6"; "—174" for "—74", which ``parse`` reads as 74 where 74 are named)
    # ("Speaker Cook—42, ’", 1961 House p. 655: two specks)
    # ("Speaker Barkley—=66." and "Pugh, Tenney—2:", 1964 House p. 412: a "=" in the dash, a colon for the stop)
    r"\s*[-–—]{1,2}\s*[A-Z>\"“”®'=]?(\d(?:\s?\d){0,2})\s*\.?\s*(?:[a-z.,:'’‘]\s*){0,2}$|\s*-{2,}\s*(\d+)\s*\.?\s*$"
    r"|\s*[-–—]{1,2}\s*(\d\d?)\.\s+[^,a-z]{1,40}$"
)


# the count after the names as the scans' OCR misreads it, letters and marks in or by its digits: "Pugh—b5", "Sims—©6",
# "Speaker Cook—#67", "Wood—1T7" (17), "Mr. Speaker—4l1" (41), "Timmerman—1I1" (11), "Wilson—12," (1947-1964)
_LOOSE_TOTAL = re.compile(
    # (not a district after an initial: "Dunn, P.- (18),", 1978 House p. 514)
    r"(?<=[A-Za-z)])\s*[-–—]{1,2}\s*[^\w\s,()]{0,2}[A-Za-z]?\s*(\d[\dIlT]{0,2}|[IlT]\d{1,2})\s*[.,:;]?\s*(?:[^\w\s()]\s*){0,2}$"
    # (or marks and a letter between its digits: "Speaker Cook—5b4", "—=6\"7", "Walker—1'7", "Mr. Speaker—4d7")
    r"|(?<=[A-Za-z)])\s*[-–—]{1,2}\s*[^\w\s,()]{0,2}(\d[^\s\d,()]{1,2}\d)\s*[.,:;]?\s*$"
)


def loose_total(text: str) -> int | None:
    """The count after a list's names (``total``), else as the OCR misreads it (``_LOOSE_TOTAL``): its digits alone."""
    if (n := total(text)) is not None:
        return n
    m = _LOOSE_TOTAL.search(text)
    digits = re.sub(r"\D", "", m.group(1) or m.group(2)) if m else ""
    return int(digits) if digits else None


# a page's running head inside a list of names as the scans' OCR reads it: "408 JOURNAL OF THE:-HOUSE", "Lhd JOURNAL OF
# THE HOUSE", "[oe] [es] JOURNAL OF THE HOUSE", "184 HOUSE JOURNAL—SPECIAL SESSION" (no word of prose in it), or a
# head's weekday or day alone: "THURSDAY", "154 Thursday", "MAY 9", "April 16"
# (the whole head garbled too: "THURSDAY, MAY §, 1977", 1977 House p. 590; "MARCH 27%", "March &"; a month alone, not
# May, a surname)
_MONTH = "|".join(_MONTHS)
_HEAD_WORDS = re.compile(
    rf"^\W*(?:\d{{1,4}}\W*)?(?:{_WEEKDAY}(?:\W+(?:{_MONTH})\b[^a-z]{{0,14}})?|(?:{_MONTH})\s*[^a-z\s]{{1,6}}(?:\s*\d{{4}})?"
    rf"|(?:{_MONTH.replace('May|', '')}))\W*(?:\d{{1,4}})?\W*$",
    re.I,
)


def head_in_list(s: str) -> bool:
    """Whether a line inside a list of names is a page's head (``_HEAD_WORDS``, or a short line with JOURNAL and no
    word of prose), not names."""
    if not s:
        return False
    if _HEAD_WORDS.match(s):
        return True
    # (and a head's day count, "Sixty-sixth-Day", 1979 House p. 341)
    if re.fullmatch(r"\W*(?:[A-Za-z]+[- ]){0,4}[A-Za-z]+(?:st|nd|rd|th)[ .-]{0,2}Day\W*", s):
        return True
    return len(s) <= 60 and bool(re.search(r"\bJOURNAL\b", s)) and not re.search(r"\b[a-z]{4,}\b", s)


def stacked_columns(block: list[dict]) -> None:
    """Tallies whose words the OCR read one under the other before their names, set in two columns ("AYES 5:" /
    "NOES 25:" / "Dye, Morrison, Pena, Walsh, Weeks" / "Corbet, Davidson, ...", the 1975 Senate's list of bills failed
    in Committee of the Whole): the names all fall to the last tally. Where the names are as many as the tallies'
    counts and each tally's share ends at a line's end, each takes its own; else the names are not kept, none can be
    assigned."""
    k = 0
    while k < len(block):
        run = [block[k]]
        while k + len(run) < len(block) and not run[-1]["names"] and run[-1]["count"] is not None:
            run.append(block[k + len(run)])
        k += len(run)
        if len(run) < 2 or not run[-1]["names"] or any(b["count"] is None for b in run):
            continue
        last, lines_ = run[-1], [x for x in run[-1]["_lines"] if x]
        if len(last["names"]) == last["count"]:
            continue
        # (a tally's word the OCR garbled among the names, "NGT VOTING 2: Davis", 1975 Senate p. 834: none is assigned)
        if any(re.search(r"[\d:;]|\b[A-Z]{3,}\b", n) for n in last["names"]):
            last["names"] = []
            continue
        shares: list[list[str]] = []
        start = 0
        for b in run[:-1]:
            end = next(
                (e for e in range(start + 1, len(lines_) + 1) if len(names(" ".join(lines_[start:e]))) >= b["count"]), None
            )
            if end is None or len(names(" ".join(lines_[start:end]))) != b["count"]:
                break
            shares.append(names(" ".join(lines_[start:end])))
            start = end
        rest = names(" ".join(lines_[start:])) if len(shares) == len(run) - 1 else []
        if len(shares) == len(run) - 1 and len(rest) == last["count"]:
            for b, share in zip(run, [*shares, rest]):
                b["names"] = share
        else:
            last["names"] = []


_WORD = {"yes": "ayes", "no": "nays", "not voting": "not voting", "excused": "excused", "absent": "absent", "present": "present"}


def seat_filled_counts(block: list[dict], n_seats: int) -> list[str]:
    """A printed count the OCR misread where the rest of the vote fills the chamber's seats (before 1997): one tally
    whose count disagrees with its names, every other tally's count agreeing with its names (or printed without
    names). Where its names and the other counts fill the seats and the printed count does not ("Excused: Cole,
    Estes, Franklin, Kutch Schaffer—35", 1951 House HB272: 39 + 27 + 1 + 5 named = 72; "Ayes 10, Noes 17, not voting
    2" with seven noes named, 1947 Senate SB11: 19 seats), the count is the names'. Where the seats less the other
    counts leave a number whose digits stand in order in the one read, the names one short of it or as many ("Nays
    ...—186", 1956 House SB175: 16 left, 15 named, "Camp-bell Cook" one name for two), the count is that number. The
    count read kept in a note; nothing changes where more than one tally disagrees."""
    # (a vacancy's "names" are its districts, "Districts 25 And 26": never the tally weighed)
    off = [b for b in block if b["kind"] != "vacant" and b["count"] is not None and b["names"] and b["count"] != len(b["names"])]
    # (no name that is a tally's word or a count the list ran on into: "NOT VOTING 1: Lena")
    if any(
        re.search(r"\b(?:NOT\s+VOTING|NAYS|NOES|AYES|EXCUSED|ABSENT)\b|\d\s*:", n)
        for b in block
        if b["kind"] != "vacant"
        for n in b["names"]
    ):
        return []
    if len(off) != 1 or any(b["count"] is None and b["kind"] != "vacant" and not b["names"] for b in block):
        return []
    b = off[0]
    other = sum(x["count"] if x["count"] is not None else len(x["names"]) for x in block if x is not b)
    named, printed = len(b["names"]), b["count"]
    if other + printed == n_seats:
        return []
    if other + named == n_seats:
        b["count"] = named
        return [
            f"the {_WORD[b['kind']]} printed {printed} misread: {named} are named, and with the other counts they fill the {n_seats} seats"
        ]
    left = n_seats - other
    if left > 0 and named in (left - 1, left) and _within(left, printed):
        b["count"] = left
        return [
            f"the {_WORD[b['kind']]} printed {printed} misread: {left} fill the {n_seats} seats with the other counts ({named} named)"
        ]
    return []


def _within(n: int, read: int | str) -> bool:
    """Whether the digits of ``n`` stand in order within the count read (77 in 717, 16 in 186, 7 in 17)."""
    it = iter(str(read))
    return len(str(read)) > len(str(n)) and all(d in it for d in str(n))


def total(text: str) -> int | None:
    """The count a tally prints after its names (``_TOTAL``), or None."""
    m = _TOTAL.search(text)
    return int((m.group(1) or m.group(2) or m.group(3)).replace(" ", "")) if m else None


_PARTICLES = "Van|Von|Vander|De|Del|Della|Di|Da|Du|La|Le|Mac|Mc|St\\.?"


def column_names(text: str) -> list[str]:
    """The names of a tally set in columns with no commas between them (the 1947-1956 Senate: "Arnold Greer Simms" /
    "Bourdon Haldiman Smith (Santa Cruz)" / "Goff The President"): each word a surname, with a county or district in
    parentheses after it, a title before it ("The President", "Mr. Speaker", "Mrs. Frohmiller") and an initial before
    it kept with it."""
    out: list[str] = []
    # (not a speck, "i", nor a running head the list ran over: "292 JOURNAL OF THE SENATE")
    text = re.sub(
        r"\b\d{1,4}\s+JOURNAL\s+OF\s+THE\s+(?:SENATE|HOUSE)\b|\bJOURNAL\s+OF\s+THE\s+(?:SENATE|HOUSE)\s+\d{1,4}\b", " ", text
    )
    # (a mark before a county's parenthesis: 'Farmer Herron "(Pinal) Townsend', 1948 Senate, fifth special session p. 142)
    text = re.sub(r"[\"'‘’“”]+(?=\()", "", text)
    words = [w.rstrip(",") for w in re.sub(r"[|]", " ", text).split() if not re.fullmatch(r"[\W_]+|[a-z]{1,2}|\d+", w)]
    i = 0
    while i < len(words):
        w = words[i]
        if w.startswith("(") and out:  # "Smith (Santa Cruz)": the county is the name's, as far as a county's words go
            # (its ")" the OCR can lose or misread: "Smith (Graham! Brown", "Smith (Santa Cruz Collins")
            county = re.sub(r"[^A-Za-z]", "", w)
            if county == "Santa" and i + 1 < len(words) and re.sub(r"[^A-Za-z]", "", words[i + 1]) == "Cruz":
                county, i = "Santa Cruz", i + 1
            out[-1] += f" ({county})"
        # a title or initial before a name, or a surname's particle: "Van Arsdale", "De Concini", "Mac Donald"
        elif (
            re.fullmatch(r"(?:The|Mr\.?|Mrs\.?|Miss|[A-Z]\.|" + _PARTICLES + ")", w)
            and i + 1 < len(words)
            and words[i + 1][:1].isupper()
        ):
            out.append(w + " " + words[i + 1])
            i += 1
        else:
            out.append(w.strip(".,;:"))
        i += 1
    return [n for n in out if n]


def _more_columns(rows: list, j: int) -> bool:
    """Whether the next line with text after ``j`` is a short line of names set in columns: capitalised words, a
    county in parentheses, no sentence (``column_names``)."""
    nxt = next((r[3] for r in rows[j + 1 : j + 6] if r[3]), "")
    if not nxt or len(nxt) > 60 or _PROSE.search(nxt) or _TALLY.match(nxt) or _MEASURE.match(nxt) or _HEADING.match(nxt):
        return False
    words = [w for w in re.sub(r"\([^)]*\)|[|]", " ", nxt).split()]
    return bool(words) and all(re.fullmatch(r"(?:[A-Z][a-zA-Z'’-]+|[A-Z]\.|The|Mr\.?|Mrs\.?)", w) for w in words)


def names(text: str, counties: bool = True) -> list[str]:
    """The names of a tally as printed: comma-separated, a "--30" total (2007) left off, a line-end hyphen joined.
    ``counties=False``: a list whose names are whole and comma-separated (the bill status pages' of 1997-2002), where
    a word in parentheses is a nickname inside a name ("Franklin L. (Jake) Flake"), not a journal's county after one."""
    text = _TOTAL.sub("", text)
    # 2007's OCR: a comma inside a name ("Flal,e" for Flake), a period for a comma ("O'Halleran. Pesquiera")
    text = re.sub(r"(?<=[a-z]),(?=[a-z])", "", text)
    text = re.sub(r"(?<=[a-z]{2})[.:]\s+(?=[A-Z])", ", ", text)  # 2015's OCR: "Driggs: Farnsworth D"
    # a district after an initial as Tesseract reads its marks: "Dunn, C. {13)", "P. (18}", "P. (I8)", "Dunn, Cc. (13)"
    # (1979 House): "C. (13)"
    text = re.sub(
        r"\b([A-Z])(?:(?<=([A-Z]))(?i:\2))?([.:;,]{0,3})\s*[({]\s*([\dIl]{1,2})\s*[)}]",
        lambda m: f"{m.group(1)}{m.group(3)} ({m.group(4).translate(str.maketrans('Il', '11'))})",
        text,
    )
    # an initial's stop read as marks before the district: "Dunn, C:: (13)", "Dunn, C: (13)" (1977 House) for "C. (13)"
    text = re.sub(r"\b([A-Z])[:;,.]{1,3}\s*(?=\((?:Dist\.?\s*)?\d{1,2}\))", r"\1. ", text)
    # a colon read for a comma with a space before it: "Jordan, King :" / "Knaperek, ..." (1995 2nd SS House)
    # (not an initial's mark: "Gray C, Gray :C, Hale", 2006 Senate p. 396, stays as printed, not a second "Gray C")
    text = re.sub(r"(?<=[a-z])\s+:\s*(?=[A-Z](?![,;.]|\s*$)|$)", ", ", text)
    # a district's ")" with no comma after it: "A. Gutierrez (Dist. 23) J. Gutierrez (Dist. 11)" (1979 Senate)
    text = re.sub(r"(\((?:District\s+|Dist\.?\s*)?\d{1,2}\))\s+(?=[A-Z])", r"\1, ", text)
    # a county's ")" with no comma after it, or a comma before the county: "Simms (Greenlee) Sutherland", "Simms,
    # (Greenlee), Smith", "Martin, (Yavapai)" (1951 House pp. 377, 474, 624)
    if counties:
        text = re.sub(r"(?<=[a-z]),\s*(?=\([A-Z][a-z]+(?: [A-Z][a-z]+)?\))", " ", text)
        text = re.sub(r"(\([A-Z][a-z]+(?: [A-Z][a-z]+)?\))\s+(?=[A-Z][a-z])", r"\1, ", text)
    # a footnote's mark with no comma after it: "Ellsworth (Gila)* Farr* Grimes®, ...", "Wine* Wood" (1955 House p. 465,
    # the members excused marked)
    text = re.sub(r"(?<=[A-Za-z)])[*®#†]+\s+(?=[A-Z])", ", ", text)
    # "Dalessandro * " is a member voting remotely (2021: "* - Member Remote")
    out = []
    # "Campbell and Kret" (the 1967-1970 Senate)
    # (a count misread after the last name, left on it where the list ran on past it: "Wilson—12", "Timmerman—1I1")
    for n in (
        re.sub(r"\s+", " ", _LOOSE_TOTAL.sub("", x)).strip(" .;:·*®#†") for x in re.split(r"[,;]|\s+and\s+(?=[A-Z])", text)
    ):
        # "Jackson, Jr" (2003 House): a suffix set off by a comma is its name's
        # "Dunn, C. (13), Dunn, P. (18)" (1978-1981 House): the initial with its stop
        if (re.fullmatch(r"[A-Z]\.?(?: \(\d{1,2}\))?", n) or re.fullmatch(r"(?:Jr|Sr)\.?", n)) and out:
            # "Gr~r, C": an initial cut from its name by a misread comma; "Farnsworth, D (16)" (2020)
            out[-1] += " " + n
        elif n:
            out.append(n)
    return out


def _motion(sentence: str | None, order: str | None) -> str:
    # "House Bill 2209 (On Reconsideration): An Act ...": the reading's own title, the vote a second third reading
    if sentence:
        sentence = re.sub(r"\(\s*on\s+reconsideration\s*\)", " ", sentence, flags=re.I)
        # the House's note after a call for a roll call, "(A majority of the elected Members--31--is required on roll
        # call votes on Third Reading and Final Passage of Bills. ...)", "(In accordance with Rule 12 -- when a motion to
        # recommend is defeated -- ...)" (1997 House): what each vote needs, not the motion
        sentence = re.sub(
            r"\((?:A\s+majority\s+of\s+the\s+elected|In\s+accordance\s+with\s+Rule)[^)]*\)", " ", sentence, flags=re.I
        )
        sentence = re.sub(r"(?<=[a-z])- (?=[a-z])", "", sentence)  # "re- consider", "Read- ing": broken at the line
    # a roll call on a motion (``on_motion``): never a reading, whatever reading the motion speaks of ("Motion by ...
    # that House Bill No. 18 be placed under the Order of Business, Third Reading of Bills ... Carried by the following
    # vote", 1961 House); one no pattern names is a miscellaneous motion, not the order of business's reading
    readings = ("third reading", "final reading") if sentence and on_motion(sentence) else ()
    # the vote's own sentence where the text holds one ("*House Bill 2190 failed to pass Committee of the Whole by the
    # following vote:" after "... placed under Third Reading of Bills.", 2015 Senate): not an earlier sentence's words
    if sentence and (own := re.findall(r"[^.]*\bby\s+the\s+following\s+(?:roll\s+call\s+)?vote", sentence, re.I)):
        for pat, kind in _MOTIONS:
            if kind not in readings and re.search(pat, own[-1], re.I):
                return kind
    for pat, kind in _MOTIONS:
        if sentence and kind not in readings and re.search(pat, sentence, re.I):
            return kind
    for pat, kind in _ORDERS:
        if order and kind and re.search(pat, order):
            # (the order's reading is not a motion's: "THIRD READING OF BILLS" over "Motion by Mr. Miles ... that an
            # editorial ... be inserted in the Journal", 1953 House p. 220; its other kinds, a motion in Committee of
            # the Whole or on a nomination, stand)
            return "miscellaneous motion" if kind in readings else kind
    return "miscellaneous motion" if readings else "unknown"


# a sentence that reads a measure or passes it ("Carried, and House Bill No. 81, as amended by the Senate, was read in
# full, and passed the House, on Final Passage, by the following vote:", 1951 House): the measure's vote, not a motion's
_READ_OR_PASSED = re.compile(
    r"\bwas\s+(?:then\s+)?read\b|\bread\s+the\s+(?:third|final)\s+time\b|\bon\s+(?:third|final)\s+reading\s+and\s+passed\b"
    r"|\bpassed\s+the\s+(?:House|Senate)\b|\b(?:Bill|Resolution|Memorial)\s+(?:No\.\s*)?\d+[^.]{0,80}?\b(?:passed|failed)\b",
    re.I,
)
# a motion to pass a measure (its reading's own roll call): "moved the passage of Senate Bill 39", "moved that House Bill
# 19 be passed"
_PASSAGE_MOTION = re.compile(
    r"\bmoved\s+(?:the\s+)?(?:final\s+)?passage\b|\bmotion\s+for\s+(?:the\s+)?(?:final\s+)?passage\b"
    r"|\b(?:moved|motion)\b[^.]{0,40}?\bthat\b[^.]{0,120}?\bbe\s+(?:finally\s+|now\s+)?passed\b|\bbecome\s+law\b",
    re.I,
)


def on_motion(text: str) -> bool:
    """Whether the roll call a paragraph leads into is on a motion its text makes ("Motion by Mr. Miles, seconded by Mr.
    Johnson, that an editorial ... be inserted in the Journal. Carried by the following vote:", 1953 House p. 220;
    "Substitute motion that the House stand adjourned carried by the following vote", 2024 House): the paragraph moves
    something (not a motion to pass the measure, ``_PASSAGE_MOTION``), and the roll call's own sentence reads no measure
    and passes none (``_READ_OR_PASSED``)."""
    text = re.sub(r"(?<=[a-z])- (?=[a-z])", "", text)
    # (not the House's note on what a vote needs: "(In accordance with Rule 17, when a motion to recommend is defeated
    # ...)", ``_motion``)
    text = re.sub(r"\((?:A\s+majority\s+of\s+the\s+elected|In\s+accordance\s+with\s+Rule)[^)]*\)", " ", text, flags=re.I)
    if not re.search(r"\bmotion\b|\bmoved\b", text, re.I) or _PASSAGE_MOTION.search(text):
        return False
    sents = _sentences(text)
    own = next((x for x in reversed(sents) if _ROLL_CALL_SENTENCE.search(x)), sents[-1] if sents else "")
    return not _READ_OR_PASSED.search(own)


def printed_result(text: str | None) -> str | None:
    """The result the journal prints of a paragraph's own roll call, in the sentence leading into it: "Carried by the
    following vote", "The motion failed by the following vote", "was then put and lost by the following vote" (``_outcome``
    of that sentence alone, a result said of the vote itself); None where it prints none."""
    if not text:
        return None
    sents = _sentences(re.sub(r"(?<=[a-z])- (?=[a-z])", "", text))
    own = next((x for x in reversed(sents) if _ROLL_CALL_SENTENCE.search(x)), None)
    if not own or not re.search(
        r"\bby\s+the\s+following\b|\bmotion\s+(?:was\s+)?(?:failed|lost|did\s+not\s+carry|carried|prevailed)\b"
        r"|\bdecided\s+in\s+the\b",
        own,
        re.I,
    ):
        return None
    return _outcome(own, loose=False)


_SUSPEND_1947 = re.compile(
    r"\brules\s+be\s+(?:further\s+)?suspended|\bsuspend(?:ed)?\s+the\s+rules|\bbe\s+advanced\s+to\s+the\s+order\b", re.I
)
_OWN_OUTCOME_1947 = re.compile(
    r"\b(?:motion|report|amendment|resolution)\s+(?:was\s+)?(lost|carried|agreed\s+to|adopted|defeated|prevailed|failed)\b"
    r"|^\W*(Lost|Carried|Failed|Adopted)\b[^.]{0,40}\bby\s+the\s+following",
    re.I,
)


def _sentences(text: str) -> list[str]:
    """A paragraph's sentences, split at a stop before a capital, not after "No.", "Mr.", "Mrs." or an initial."""
    return [
        x
        for x in re.split(
            r"(?<!\bNo\.)(?<!\bNos\.)(?<!\bMr\.)(?<!\bMrs\.)(?<!\bMessrs\.)(?<!\b[A-Z]\.)(?<=[.;])\s+(?=[A-Z(])", text
        )
        if x.strip()
    ]


_ROLL_CALL_SENTENCE = re.compile(r"\broll\s+call\b|\bby\s+the\s+following\b|\bwhich\s+resulted\b", re.I)


def suspension(own: str) -> bool:
    """Whether a paragraph's roll call is on a motion to suspend the rules or advance a bill (``_SUSPEND_1947``): the
    sentence holding the roll call moves it ("moved that the rules be suspended ... on roll call"), or reads "The
    motion was agreed to on roll call" after the sentence that moved it. Not a bill's own reading the same paragraph
    goes on to: "... be read the third time. The motion carried. House Bill No. 5 was read the third time ... and
    passed on roll call" (1951 Senate)."""
    sents = _sentences(re.sub(r"(?<=[a-z])- (?=[a-z])", "", own))  # "The mo- tion", "sus- pended": broken at the line
    at = next((i for i in range(len(sents) - 1, -1, -1) if _ROLL_CALL_SENTENCE.search(sents[i])), None)
    if at is None:
        return bool(_SUSPEND_1947.search(own))
    if _SUSPEND_1947.search(sents[at]):
        return True
    # "The motion was agreed to on roll call", or a bare result, "Lost by the following vote:": the motion's sentence
    # before it ("... moved that ...", "Motion by Mr. Schaffer, seconded by Mr. Petrie, that the rules be suspended")
    bare = re.match(r"\W*(?:Lost|Carried|Failed|Adopted|Prevailed|Defeated)\b", sents[at], re.I)
    moves = r"\bmoved\b|\bMotion\s+by\b|\bmotion\s+that\b"  # (and "renewed his motion that the rules be suspended")
    if (re.search(r"\bmotion\b", sents[at], re.I) or bare) and not re.search(moves, sents[at], re.I):
        moved = next((x for x in reversed(sents[:at]) if re.search(moves, x, re.I)), None)
        return bool(moved and _SUSPEND_1947.search(moved))
    return False


def procedural_1947(v: dict, before: list[str], context: str | None) -> None:
    """A 1947-1956 roll call on a motion, read from its own sentence and the paragraphs since the last vote: the bill a
    motion speaks of where its own sentence names none ("Mr. Kimball moved the adoption of the report" after the
    paragraph on the conference committee's report on House Bill No. 309, 1952 Senate p. 570); a motion to suspend the
    rules or advance a bill (not the bill's reading: "moved that the rules be suspended and House Bill No. 283 be
    advanced to the order of business, third reading"), a conference report's adoption; and the outcome the motion's
    own sentence states ("The motion was lost on roll call", "Lost by the following vote"), before any count's."""
    own = context or ""
    wider = re.sub(r"(?<=[a-z])- (?=[a-z])", "", " ".join([*before, own]))
    # (only a sentence that speaks of a measure named before: "the report", "the bill"; not a motion to adjourn, 1955
    # House p. 629, whose paragraph before was on Senate Bill No. 59)
    if not v["measure"] and re.search(r"\bthe\s+(?:\w+\s+)?(?:report|bill|resolution|memorial|measure)\b", own, re.I):
        found = list(_MEASURE_IN_TEXT_WIDE.finditer(wider))
        # "the report": the bill a sentence on the report names, not one read between (1952 Senate p. 570: HB 309's
        # conference report, SB 40's first reading, then "moved the adoption of the report")
        if found and re.search(r"\breport\b", own, re.I):
            on_report = [
                m
                for para in [*before, own]
                for x in _sentences(re.sub(r"(?<=[a-z])- (?=[a-z])", "", para))
                if re.search(r"\breport|\bconference", x, re.I)
                for m in _MEASURE_IN_TEXT_WIDE.finditer(x)
            ]
            found = on_report or found
        if found:
            m = found[-1]
            v["measure"] = m.group(1)[0] + _MEASURES[m.group(2).lower()] + (m.group(3) or m.group(4) or m.group(5))
    if suspension(own):
        v["motion"] = "miscellaneous motion"
    elif re.search(r"\badopt(?:ion|ed)?\b[^.]{0,80}\breport\b|\breport\b[^.]{0,40}\bbe\s+adopted", own, re.I) and re.search(
        r"conference", wider, re.I
    ):
        v["motion"] = "conference report"
    # the outcome nearest the roll call: "The amendment was adopted. ... The motion was lost on roll call" lost
    if outcomes := list(_OWN_OUTCOME_1947.finditer(own)):
        m = outcomes[-1]
        word = (m.group(1) or m.group(2)).lower()
        v["outcome"] = "failed" if word in ("lost", "defeated", "failed") else "passed"
        v["outcome_basis"] = "journal"


def _outcome(text: str, loose: bool = True) -> str | None:
    """ "passed" or "failed" as a line says it of the measure or motion; a part that failed ("passed without the
    emergency and Section 36-2806 failed to obtain the three-fourths", "RFEIR - Failed Section 1") is not the
    measure's failing. ``loose=False``: only a result said of the vote itself, not a bare "pass" anywhere in the
    paragraph ("which passed the House on March 3", "shall House Bill 2002 pass, the Governor's veto
    notwithstanding?")."""
    t = text.lower()
    # an appeal of the Chair's ruling, put as "shall the ruling be overturned": "was not overturned" is the appeal's
    # failing, and the clerk's "Carried" after the question does not say which side won, so the count decides
    # (2020 and 2024 House "passed" on 27-31 and 29-31)
    if re.search(r"\bnot\s+(?:been\s+)?overturned\b", t):
        return "failed"
    if re.search(r"\b(?:ruling|decision)\s+of\s+the\s+chair\s+(?:was\s+)?overturned\b", t):
        return "passed"
    if re.search(r"\b(?:shall|should)\s+the\s+(?:chair['’]s\s+)?(?:ruling|decision)\b[^?]{0,200}?\bbe\s+overturned", t):
        return None
    # "The motion failed by the following vote" after "... do pass amended be amended ...": the motion's own word
    # (OCR: "fai.led", 2007 Senate HB2241)
    t = re.sub(r"\bfai[.,]\s?led\b", "failed", t)
    # the 1947-1956 Senate's question put and answered: "The President put the question 'Shall the recommendation of
    # the Committee of the Whole, that Senate Bill No. 3 do not pass, be accepted?', which was decided in the negative"
    # (1948 Senate p. 60)
    if m := re.search(r"\bdecided\s+in\s+the\s+(negative|affirmative)\b", t):
        return "failed" if m.group(1) == "negative" else "passed"
    # the clause that leads into the tally, nearest it, before any other: "The motion carried and the bills reported
    # do pass ... were placed under Third Reading of Bills. *House Bill 2302 failed to pass Committee of the Whole by
    # the following vote:" (2009 Senate p. 286; 2011's SB1401, 2015's HB2190); "requested a roll call vote, which
    # failed by the following:" (1986 Senate HB2125, 1988's HB2202); "failed by the following roll call vote" (1988
    # House SCR1006); the verb nearest it: "the House reconsider its action whereby ... it passed House Bill 33 was then
    # put and lost by the following vote" (1963 House)
    lead = re.findall(
        r"\b(fail(?:ed)?\s+to\s+pass|passed|failed|[fj]ai\s?led|carried|lost|adopted|prevailed)\b"
        r"(?=[^.;:*]{0,80}?\bby\s+the\s+following\b)",
        t,
    )
    if lead:
        return "passed" if lead[-1] in ("passed", "carried", "adopted", "prevailed") else "failed"
    if m := re.search(r"motion (?:was )?(failed|lost|did not carry|carried|prevailed)", t):
        return "passed" if m.group(1) in ("carried", "prevailed") else "failed"
    # the House's "... be given a do pass amended recommendation, including the Clark #1 floor amendment ... Failed by
    # the following vote:" (2016 SB1516): the word before the tally is the motion's, not the report's "do pass"
    # (OCR: "Jailed", "Fai led", "FAILED" cut to "FA")
    if m := re.search(r"\b(passed|failed|[fj]ai\s?led|carried|lost|adopted|prevailed)\s+by\s+the\s+following\s+vote", t):
        return "passed" if m.group(1) in ("passed", "carried", "adopted", "prevailed") else "failed"
    if re.search(r"fail(?:ed)? to pass|\bdid not pass\b|\blost\b|not adopted", t):
        return "failed"
    if not loose:
        return None
    t = re.sub(r"\bdo (?:not )?pass(?: amended)?\b", "", t)  # a committee report's recommendation, not an outcome
    # the question put, not its answer: "Motion by Mr. Lane ... that the report of the Committee of the Whole, as
    # amended, be adopted and the bills be properly [assigned]" (1985 House p. 322, its outcome on another line), so
    # the count decides
    t = re.sub(r"\bbe\s+(?:adopted|passed|accepted|confirmed|concurred\s+in)\b", "", t)
    if re.search(r"\bpass(?:ed)?\b|\badopted\b|\bcarried\b|\bconfirmed\b|\bconcurred\b", t):
        return "passed"
    if re.search(r"\bfail(?:ed)?\b", t) and not re.search(r"section|rfe|three-fourths|two-thirds|emergency", t):
        return "failed"
    return None


# a scan's tally word broken by the OCR ("A YES 54:", "VA CANT 1:", 2003 House) and its count read in letters
# ("NAYS IO:" for 10, "NOT VOTING I 0:", "NAYS 1 :", 1997-2002 House)
_SPLIT_TALLY = re.compile(r"^(?:A\s+YES|N\s*A\s+YS|NA\s*Y\s+S|N\s+OES|NO\s+ES|VA\s+CANT|VAC\s+ANT|EXCU\s+SED|EX\s+CUSED)\b")
_LETTER_COUNT = re.compile(r"^(AYES|NOES|NAYS|NOT VOTING|EXCUSED|ABSENT|VACANT)\s+([\dIlO](?:\s?[\dIlO])?)\s*(?=[:;])")


# a measure's heading with its number broken or read in letters: "House Bill 203 7:", "Senate Bill II 68:", "Senate
# Bill 1 I 84:", "HouseBill2119:AnAct" (1997 House)
_SCAN_MEASURE = re.compile(
    r"^(Senate|House)\s*(Bill|Joint\s+Resolution|Concurrent\s+Resolution|Concurrent\s+Memorial|Joint\s+Memorial|Resolution|Memorial)"
    r"\s*([\dIlO](?:\s?[\dIlO]){3})\s*(?=[:;(])"
)


# "by the follovving vote:", "by the follo,ving vote", "by the foIJowing vote", "by the followingvote:" (1997-2004 House)
_FOLLOWING = re.compile(r"\b(by\s+the\s+)(?!following\s)fo[^\s]{3,7}g\s*(?=(?:roll\s+call\s+)?vote\b)", re.I)


# a measure's heading in capitals, its title after a comma or colon: "HOUSE BILL 2076, An Act relating to
# transportation; ..." (1977-1979 House), "SENATE BILL 1030: An Act relating to taxation of income" (1978 Senate)
_SENTENCE_COUNTS = re.compile(
    r"\b(Ayes|Noes|Nays|Not voting|Absent|Excused)\s+(\d{1,2})\b(?=[,.;:]|\s+as\s+follows|\s+and\b)", re.I
)
_CAPS_MEASURE = re.compile(
    r"^(SENATE|HOUSE)\s+(BILL|JOINT RESOLUTION|CONCURRENT RESOLUTION|CONCURRENT MEMORIAL|JOINT MEMORIAL|RESOLUTION|MEMORIAL)"
    # "SENATE BILL.1105:" (Tesseract); "HOUSE BILL 21, entitled, An Act, relating to crimes" (1967-1970)
    # "HOUSE BILL NO. 104, prohibiting discrimination ..." (1957-1966: the subject in small letters)
    r"\s*\.?\s*(?:[Nn][Oo]\.?\s*)?(\d{1,4})[,:]\s+(?:entitled,?\s+)?(?=An?\s+[A-Za-z]|[a-z])"
)


# "Not voting" as Tesseract reads it: "Note voting", "Not Voting", "NOt VOLING", "not Voting" (1962 Senate p. 256,
# SB 71's third reading: "Note voting: Richards." taken for a name in the Noes), "Not veting", "Net voting", "Nor VOTING"
# (1971 Senate pp. 371, 869: the not-voting member lost and the tally a seat short)
_NOT_VOTING_READ = r"N[oO0e][tTr][eE]?\s+[VvW][oO0e][a-zA-Z]{2,5}"


# the sentence's summary of a roll call, its names in the table or lists after it: "Ayes: 28, as follows:" (1955 Senate
# p. 156), "Ayes: 26, Not voting 2, as follows:" (1959 Senate p. 451), "resulted: Ayes 28, Not voting: 2, as follows:"
# (1968 Senate p. 451): counts, not a tally whose names are "28, as follows"
_AS_FOLLOWS_END = re.compile(r"\bas\s+follows\s*[:;.]?\s*$", re.I)
_SUMMARY_COUNT = re.compile(r"\b(Ayes|Noes|Nays|Not\s+voting|Absent|Excused)\s*[:;]\s*(\d{1,2})(?=\s*,)", re.I)


def summary_counts(s: str) -> str:
    """A line that ends a sentence's summary of the counts ("Ayes: 28, as follows:") with the colon after each tally's
    word taken out ("Ayes 28, as follows:"), so it reads as the sentence's counts (``_SENTENCE_COUNTS``), not as a tally
    whose names are the words after it."""
    if not _AS_FOLLOWS_END.search(s):
        return s
    return _SUMMARY_COUNT.sub(r"\1 \2", s)


# the back matter: an index page's head ("2030 INDEX TO HOUSE JOURNAL", "INDEX TO SENATE JOURNAL 833"), the list of
# bills that failed in Committee of the Whole after the last day ("The following bills FAILED TO PASS on roll call in
# Committee of the Whole:", the 1975-1989 Senate) and the heads over it ("BILLS FAILED IN COMMITTEE OF THE WHOLE 679",
# "678 SUPPLEMENT")
_INDEX_HEAD = re.compile(r"^\W*(?:\d{1,4}\s+)?INDEX\s+TO\s+(?:THE\s+)?(?:SENATE|HOUSE)\b", re.I)
_FAILED_COW_LIST = re.compile(r"^The\s+following\s+bills\s+FAILED\s+TO\s+PASS\s+on\s+roll\s+call\s+in\s+Committee\b", re.I)
_BACK_HEAD = re.compile(r"\bINDEX\b|\bFAILED\b|\bSUPPLEMENT\b|\bCOMMITTEE\s+OF\s+THE\s+WHOLE\b|JOURNAL")
_LIST_MEASURE = re.compile(
    r"^(?:Senate|House)\s+(?:Bill|Joint\s+Resolution|Concurrent\s+Resolution|Concurrent\s+Memorial|Joint\s+Memorial|Resolution|Memorial)"
    r"\s+\d{1,4}\s*[,—–-]"  # "Senate Concurrent Memorial 1001 — balanced national budget" (1975 Senate p. 834)
)


def back_matter_pages(rows: Sequence[tuple]) -> set[int]:
    """The pages of a journal's index (before 1997): those whose first or second line of text is an index's head
    (``_INDEX_HEAD``)."""
    firsts: dict[int, list[str]] = {}
    for r in rows:
        if r[3] and len(firsts.setdefault(r[0], [])) < 2:
            firsts[r[0]].append(r[3])
    return {p for p, ls in firsts.items() if any(_INDEX_HEAD.match(x) for x in ls)}


_WITHOUT_EMERGENCY = re.compile(r"\bwithout\s+(?:the\s+)?emergency\b", re.I)


def without_emergency(text: str) -> bool:
    """Whether a journal's line on a vote says the measure passed without its emergency clause ("Without Emergency",
    "Senate Bill 1734 passed without the emergency.")."""
    return bool(_WITHOUT_EMERGENCY.search(text))


def split_tally_words(rows: list[tuple], counted: bool = False) -> list[tuple]:
    """A line a tally's word opens inside a list of names, split before it: "Smith, Wilson Note voting: Jones" (the
    columns run together) is the noes' last names, then the not-voting's. ``counted`` (the journals before 1997): the
    word with its count too, "Camping, Pena, Runyan, Stinson, NOT VOTING 1: Lena" (1973 Senate p. 443)."""
    out = []
    n = r"\s*\d{0,2}" if counted else ""
    for r in rows:
        s = r[3] or ""
        m = re.search(
            rf"(?<=[A-Za-z.,)])\s+(?={_NOT_VOTING_READ}{n}\s*[:;]|(?:Excused|Absent|EXCUSED|ABSENT|NOT VOTING){n}\s*[:;])", s
        )
        if m and (not counted or re.search(r"[A-Za-z]{2}", s[: m.start()])) and not _PROSE.search(s[: m.start()]):
            out += [(*r[:3], s[: m.start()]), (*r[:3], s[m.end() :])]
        else:
            out.append(r)
    return out


def _scan_tally(s: str) -> str:
    """A scanned line's tally or measure heading as the journal prints it (``_SPLIT_TALLY``, ``_LETTER_COUNT``,
    ``_SCAN_MEASURE``)."""
    # (only a misreading: "NOT VOTING 3; Hermon" and "Not voting 2, as follows:" stay as the rules below read them)
    s = re.sub(rf"^(?!NOT VOTING\b|Not voting\b){_NOT_VOTING_READ}(?=\s*(?:\d{{1,2}}\s*)?[:;])", "Not voting", s)
    if (m := _SCAN_MEASURE.match(s)) and not m.group(3).isdigit():
        number = m.group(3).replace(" ", "").translate(str.maketrans("IlO", "110"))
        s = f"{m.group(1)} {m.group(2)} {number}{s[m.end(3) :]}"
    s = _FOLLOWING.sub(r"\1following ", s)
    # "..., Williams, Speaker pro tempore Barr—56." (1970 House p. 635): a name in the list, not prose (``_PROSE``)
    s = re.sub(r"\b(Speaker|President)\s+pro\s+tem(?:pore)?\b(?=\s+[A-Z])", r"\1 Pro Tempore", s)
    s = re.sub(r"^VACANC(?:Y|IES)(?=\s*[:\d])", "VACANT", s)  # "VACANCY: Kret--1." (1979 House, first special session)
    # the 1967-1970 Senate's tally word in small letters: "Ayes: Blansett, ...", "Not voting: Kret." (the count in the
    # sentence before, ``_SENTENCE_COUNTS``), "Ayes 29: Campbell, ...", "Ayes 30, as follows: ...", "Ayes, 30, as follows:"
    # (and as Tesseract reads them: "Nees 7:", "Nges 2:", "Aves 5:", "Not voting :4:", "Not voting 1; Cardella", a speck
    # before the word, 1967-1971 Senate)
    s = re.sub(r"^[.,:~©'\"“”‘’\s]+(?=(?:Ayes|Noes|Not voting)\s*\d{1,2}\s*:)", "", s)
    s = re.sub(r"^(?:Nees|Nges|Notes)(?=\s*\d{1,2}\s*:)", "Noes", s)
    s = re.sub(r"^Aves(?=\s*\d{1,2}\s*:)", "Ayes", s)
    s = re.sub(r"^(Ayes|Noes|Not voting)\s*:\s*(\d{1,2})\s*:", r"\1 \2:", s)
    # a tally's word with a letter lost or misread: "ays: Burch—1." (1951 House p. 233), "Nayes: Andersen, ..." (1955
    # House p. 105), "xcused:", "EXUSED:", "Apsent:" (1957-1996)
    s = re.sub(r"^(?:ays|Nayes)(?=\s*[:;]\s*[A-Z])", "Nays", s)
    s = re.sub(r"^(?:xcused|EXUSED)(?=\s*\d{0,2}\s*[:;])", "Excused", s)
    s = re.sub(r"^Apsent(?=\s*\d{0,2}\s*[:;])", "Absent", s)
    s = re.sub(r"^(Ayes|Noes|Nays|Not voting|Absent|Excused)\s*,?\s*(\d{1,2})\s*,?\s*as\s+follows\s*:(?=\s*[A-Z])", r"\1 \2:", s)
    s = re.sub(r"^(Ayes|Noes|Nays|Not voting|Absent|Excused)(?=\s*\d{0,2}\s*:|\s*\d{1,2}\s*;)", lambda m: m.group(1).upper(), s)
    # "WAYS 23 Cooper, Franks" (Tesseract, 1986 House); not "WAYS AND MEANS", the committee
    s = re.sub(r"^[WN]A[YVI]S(?=\s*\d)", "NAYS", s)
    # a chamber's word misread in a measure's heading: "Sepate Bill 1307:" (Tesseract, 1986 House)
    s = re.sub(r"^(?:Se[a-z]{2}te|S[a-z]nate)(?=\s+(?:Bill|Joint|Concurrent)\b)", "Senate", s)
    s = re.sub(r"^(?:Ho[a-z]se|H[a-z]use)(?=\s+(?:Bill|Joint|Concurrent)\b)", "House", s)
    # "Bill" as Tesseract reads it in a heading: "Senate Rill No. 96", "SENATE BRILL 1205", "SENATE BILI. NO. 105",
    # "House Bill’ 2003", "Senate ‘Bill 1101"; "Resolution Wo. 8" (1967-1996)
    # ("Senate Bili 1062:", 1982 Senate p. 150)
    s = re.sub(r"^(Senate|House)\s+[‘'’]?(?:[RB]ill|Brill|Bil[i1])[’']?(?=\s+(?:No\.?\s*)?\d)", r"\1 Bill", s)
    s = re.sub(r"^(SENATE|HOUSE)\s+[‘'’]?(?:[RB]RILL|BILI\.?|RILL)(?=\s+(?:NO\.?\s*)?\d)", r"\1 BILL", s)
    s = re.sub(r"^((?:Senate|House)\s+(?:\w+\s+){1,2})Wo\.(?=\s*\d)", r"\1No.", s)
    if m := _CAPS_MEASURE.match(s):  # "HOUSE BILL 2076, An Act relating to ..." (1977-1979)
        s = f"{m.group(1).title()} {m.group(2).title()} {m.group(3)}: {s[m.end() :]}"
    # a speck before a tally word: ". NOT VOTING I: Henderson" (1998 Senate p. 122)
    # ('"AYES 16' too, and "* AYES 28: Aguirre", 1995 House first special session p. 11)
    s = re.sub(r"^[.,·'_\s\"“”‘’*]+(?=(?:AYES|NOES|NAYS|NOT VOTING|EXCUSED|ABSENT|VACANT|A YES)\b)", "", s)
    s = _SPLIT_TALLY.sub(lambda m: re.sub(r"\s+", "", m.group(0)), s)
    if (m := _LETTER_COUNT.match(s)) and m.group(2) not in ("I", "l"):  # a lone I or l is _TALLY's to read as 1
        count = m.group(2).replace(" ", "").translate(str.maketrans("IlO", "110"))
        s = f"{m.group(1)} {count}{s[m.end() :]}"
    return s


# the next measure's own sentence, not a line on this vote's: "Senate Bill No. 35, by Senator Giss, entitled: ...",
# "HOUSE BILL NO. 56, entitled, An Act" (its title's words, "the governor", are no closing line of the vote before)
_NEXT_MEASURE = re.compile(
    r"^(?:Senate|House)\s+(?:\w+\s+){0,2}?(?:Bill|Resolution|Memorial)\s+(?:No\.?\s*)?\d{1,4}\s*,\s*(?:by\b|entitled\b|relating\b|An?\b)",
    re.I,
)
# a line after a vote that names its measure again: the bill signed in open session, transmitted or returned
_CLOSING = re.compile(r"\bsign(?:ed|ing)\b|\btransmitted\b|\breturned\s+to\s+the\b|\bGovernor\b", re.I)


def named_after(lines: list[str], kind: str | None = None) -> str | None:
    """The measure the lines after a vote name in a closing sentence (``_CLOSING``): "Senate Bill No. 46 was signed in
    open session", "Mr. President announced the signing in open session of Senate Bill No. 46", "House Bill 5 was
    signed ... transmitted to the Governor" (1947-1996); the first such sentence's that names a measure of ``kind``
    (the vote's own, "SB"), else the first such sentence's, or None."""
    text = re.sub(r"(?<=[a-z])- (?=[a-z])", "", " ".join(lines))
    text = re.sub(
        r"\b(?:SENATE|HOUSE)\s+(?:BILL|JOINT RESOLUTION|CONCURRENT RESOLUTION|CONCURRENT MEMORIAL|JOINT MEMORIAL"
        r"|RESOLUTION|MEMORIAL)\b",
        lambda m: m.group(0).title(),
        text,
    )
    named = []
    for sentence in re.split(r"(?<=[.:;])\s+(?=[A-Z(])", text):
        if _CLOSING.search(sentence) and (m := _MEASURE_IN_TEXT_WIDE.search(sentence)):
            named.append(m.group(1)[0] + _MEASURES[m.group(2).lower()] + (m.group(3) or m.group(4) or m.group(5)))
    return next((x for x in named if kind and re.sub(r"\d", "", x) == kind), named[0] if named else None)


def _one_digit_apart(a: str, b: str) -> bool:
    """Whether two numbers differ by one digit changed, added or dropped."""
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) <= 1
    if abs(len(a) - len(b)) != 1:
        return False
    long, short = (a, b) if len(a) > len(b) else (b, a)
    return any(long[:i] + long[i + 1 :] == short for i in range(len(long)))


def _fill_from_after(v: dict, later: str, known: set[str], tallied: dict[str, set[tuple]] | None) -> int:
    """A vote no heading or sentence named a measure for, given the one the journal names after it ("House Bill 2076
    was signed in open session by Speaker Kelley") where that line closes a passage (third or final reading, a
    conference report, a veto), the measure is a bill the session has (``known``) or the histories' tallies hold the
    vote's divided count for it (``tallied``), and the vote's own context names no other measure. Returns 1 if
    filled."""
    if v.get("motion") not in PASSAGE:
        return 0
    named = {
        m.group(1)[0] + _MEASURES[m.group(2).lower()] + (m.group(3) or m.group(4) or m.group(5))
        for m in _MEASURE_IN_TEXT_WIDE.finditer(v.get("context") or "")
    }
    if named - {later}:
        return 0
    count = lambda kinds: sum(
        b["count"] if b["count"] is not None else len(b["names"]) for b in v["tallies"] if b["kind"] in kinds
    )
    yes, no, nv = count({"yes"}), count({"no"}), count({"not voting", "excused", "absent", "vacant", "present"})
    tally_fit = (no > 0 or nv > 0) and (yes, no, nv) in (tallied or {}).get(later, set())
    if later not in known and not tally_fit:
        return 0
    v["measure"] = later
    v["notes"].append(f"no measure read before the vote; the journal names {later} after it")
    return 1


_SUBJECT_IN_CONTEXT = re.compile(
    r"\b(?:Bill|Resolution|Memorial)\s+(?:No\.?\s*)?\d{1,4},\s*(.+?),\s+(?:as\s+amended\b[^,]*,\s+)?(?:was|on|passed)\b", re.I
)
_NOT_SUBJECT = {"relating", "amending", "section", "sections", "arizona", "code", "providing", "prescribing", "bill"}


def _subject_words(text: str) -> set[str]:
    text = re.sub(r"(?<=[a-z])- (?=[a-z])", "", text.lower())
    return {re.sub(r"s$", "", w) for w in re.findall(r"[a-z]{4,}", text)} - _NOT_SUBJECT


def act_title_fits(v: dict, act_title: str | None) -> bool:
    """Whether a vote's measure, as its heading or sentence names it, is the act whose title is ``act_title``: the
    subject the journal gives it ("House Bill No. 118, relating to minimum age for game and fish licenses, was read
    the third time", 1953 Senate p. 418) in the act's title ("RELATING TO GAME AND FISH COMMISSION; PRE- SCRIBING
    MINIMUM AGE FOR LICENSES", 1953 ch. 37): two words or more, and three in four of them."""
    if not act_title:
        return False
    m = _SUBJECT_IN_CONTEXT.search(re.sub(r"(?<=[a-z])- (?=[a-z])", "", v.get("context") or ""))
    subject = _subject_words(v.get("title") or (m.group(1) if m else ""))
    return len(subject) >= 2 and len(subject & _subject_words(act_title)) * 4 >= len(subject) * 3


def heading_check(
    votes: list[dict], known: set[str], tallied: dict[str, set[tuple]] | None = None, acts: dict[str, str] | None = None
) -> int:
    """A vote whose heading's measure differs from the one the journal names after it (``named_after``), the heading's
    read where Tesseract may have misread its number ("Senate Bill No. 48" for 46, 1968 Senate), the two of one kind
    (a Senate bill, a House concurrent resolution): the later one taken
    where it is a bill the session has (``known``: its history of bills' heads and its acts) and the heading's is not,
    or where the histories' tallies of that chamber (``tallied``: bill -> (yes, no, not voting)) hold the vote's counts
    for the later one and not the heading's; otherwise the heading kept. Either way a note. A vote with no measure
    takes the later one under the same tests (``_fill_from_after``). The heading stands where the session enacted its
    measure under a title the vote's subject fits (``acts``: bill -> act title, ``act_title_fits``) and enacted none
    as the later one (1953 Senate p. 418: HB 118 "relating to minimum age for game and fish licenses", ch. 37, not HB
    113, whose history's tally the count fits). Returns the votes changed."""
    changed = 0
    for v in votes:
        later = v.pop("_named_after", None)
        head = v.get("measure")
        if later and not head:
            changed += _fill_from_after(v, later, known, tallied)
            continue
        # (a misread changes the number, not the words: "Senate Bill No. 48" for 46; a closing line on another kind of
        # measure, "the heading reads HB82; ... SB135", is another item's)
        if not later or not head or later == head or re.sub(r"\d", "", later) != re.sub(r"\d", "", head):
            continue
        counts = (
            sum(b["count"] if b["count"] is not None else len(b["names"]) for b in v["tallies"] if b["kind"] == k)
            for k in ("yes", "no")
        )
        yes, no = counts
        nv = sum(
            b["count"] if b["count"] is not None else len(b["names"]) for b in v["tallies"] if b["kind"] not in ("yes", "no")
        )
        fits = lambda bill: (yes, no, nv) in (tallied or {}).get(bill, set())
        # a misread is one digit read wrong, added or lost ("1687" for 167, "118" for 113); two numbers further apart
        # (SB1013 and SB1036, HB2308 and HB2481) are another item's line, not a misreading
        # (or the vote's own sentence names the later one too: "... the signing in open session of Senate Bill No. 61
        # ... to the House, Senate Bill No. 80, by Senators Corbett and Wine, entitled", 1962 Senate p. 192, the bill
        # before's line run into this one's sentence)
        in_context = later in {
            m.group(1)[0] + _MEASURES[m.group(2).lower()] + (m.group(3) or m.group(4) or m.group(5))
            for m in _MEASURE_IN_TEXT_WIDE.finditer(v.get("context") or "")
        }
        if not _one_digit_apart(re.sub(r"\D", "", head), re.sub(r"\D", "", later)) and not in_context:
            continue
        # a tally fit alone moves a heading only on a divided or incomplete count: a unanimous one fits most bills
        # (1957 Senate p. 511: SB 105's final reading, 28-0-0, is not SB 106's for SB 106's history printing 28-0-0)
        tally_fit = fits(later) and not fits(head) and (no > 0 or nv > 0)
        enacted = acts or {}
        if later not in enacted and act_title_fits(v, enacted.get(head)):
            v["notes"].append(f"the heading reads {head}, the act of that title; the journal names {later} after the vote")
        elif (later in known and (head not in known or in_context)) or tally_fit:
            v["measure"] = later
            v["notes"].append(f"measure read {head} in the heading; the journal names {later} after the vote")
            changed += 1
        else:
            v["notes"].append(f"the heading reads {head}; the journal names {later} after the vote")
    return changed


def parse(lines_in: Sequence[tuple[int, str | None, str | None, str]], chamber: str, year: int) -> list[dict]:
    """The roll calls in a journal's lines (``lines``)."""
    # an OCR'd speck on a line of its own inside a list of names ("Seel," / "-" / "Stevens" / "a" / "NOT VOTING 20",
    # 2009 House p. 425): not a line of the journal's
    rows: list = [r for r in lines_in if not re.fullmatch(r"[a-z]|[-–—~]", r[3] or "")]
    rows = [(*r[:3], re.sub(r"^NO[EfF][:;.]?S\b", "NOES", r[3])) if r[3] else r for r in rows]  # OCR's "NOf:S 23"
    rows = [(*r[:3], summary_counts(r[3])) if r[3] else r for r in rows]
    rows = [(*r[:3], _tally_words(_scan_tally(r[3]))) if r[3] else r for r in split_tally_words(rows, year < 1997)]
    # a count's last 1 read as "]", "|", "l" or "I" ("AYES 5]: Antenori", 2009 House p. 396, 51 ayes)
    rows = [
        (*r[:3], re.sub(r"^(AYES|NOES|NAYS|NOT VOTING|EXCUSED|ABSENT|VACANT)\s+(\d)[\]|lI!](?=\s*[:;])", r"\1 \g<2>1", r[3]))
        if r[3]
        else r
        for r in rows
    ]
    # a tally's word on a line of its own, its count and names on the next (2009's OCR: "NAYS" / "22: Antenori, ...")
    joined: list[tuple] = []
    for r in rows:
        if (
            joined
            and re.match(r"\d+\s*[:;]", r[3])
            and re.fullmatch(r"AYES|NOES|NAYS|NOT VOTING|EXCUSED|ABSENT|VACANT", joined[-1][3])
        ):
            joined[-1] = (*joined[-1][:3], f"{joined[-1][3]} {r[3]}")
        else:
            joined.append(r)
    rows = joined
    votes: list[dict] = []
    order = sentence = head = head_day = None
    head_fresh = False
    current: dict | None = None  # the measure whose heading came last, until its vote is taken
    para: list[str] = []  # the paragraph being read
    last = None  # the paragraph before it: a motion's own text ("The motion failed by the following vote:")
    recent: list[str] = []  # the paragraphs since the last heading, for an "original motion" named later
    since = 0  # where in `recent` the paragraphs after the last vote begin (1947-1956: a motion's bill named before)
    concurred_day, concurred = None, set()  # the bill numbers a concurrence motion of that day named
    index_pages = back_matter_pages(rows) if year < 1997 else set()
    failed_list = False  # under the back matter's list of the bills that failed in Committee of the Whole
    i = 0
    while i < len(rows):
        page, day, sess, s = rows[i]
        if year < 1997 and s:
            if _FAILED_COW_LIST.match(s):
                failed_list = True
            elif failed_list and _HEADING.match(s) and not _BACK_HEAD.search(s):
                failed_list = False
        t = _TALLY.match(s)
        # the lines after a vote, to its next measure's heading: where the journal names its bill again ("Senate Bill
        # No. 46 was signed in open session ...", ``named_after``)
        if year < 1997 and votes and "_after" in votes[-1] and s and not t:
            if _MEASURE.match(s) or _NEXT_MEASURE.match(s) or len(votes[-1]["_after"]) >= 12:
                votes[-1]["_after_done"] = True
            if not votes[-1].get("_after_done"):
                votes[-1]["_after"].append(s)
        if not t:
            if not s:
                if para:
                    text = " ".join(para)
                    # "Failed by the following vote:" under the motion's own paragraph: the two are one context
                    last = f"{last} {text}" if last and (_BARE_RESULT.fullmatch(text) or _BARE_COUNTS.fullmatch(text)) else text
                    recent.append(text)
                    # the bills the chamber concurred on this day (a heading clears `recent`; the vote may come after one)
                    if concur := re.search(
                        # not a refusal ("refuse to concur ... and request a Conference Committee": a conference follows)
                        r"(?<!refuse to )(?<!refused to )(?<!not )\bconcur\w*\s+in\s+the\s+(?:Senate|House)\s+amendments?\s+to\s+(?:House|Senate)\s+\w+(?:\s+\w+)?\s+([\d,\sand]+)",
                        text,
                        re.I,
                    ):
                        if concurred_day != day:
                            concurred_day, concurred = day, set()
                        concurred |= set(re.findall(r"\d{4}", concur.group(1)))
                    if _INTRO.match(last):
                        sentence = last
                    # the heading's sentence the next measure's heading comes under (any other paragraph ends it, but
                    # for a measure's heading read as a paragraph, "House Bill 2748 (on Reconsideration): An Act ...",
                    # 2022 House p. 255, ``_RECONSIDERED_HEAD``, and a footnote, "* - Member Remote" after each vote of
                    # 2020-2022)
                    if _HEAD_SENTENCE.match(text):
                        head, head_fresh, head_day = text, True, day
                    elif not _RECONSIDERED_HEAD.match(text) and not text.startswith("*"):
                        head, head_fresh = None, False
                    para = []
                i += 1
                continue
            if _HEADING.match(s) and not _MEASURE.match(s):
                for pat, kind in _ORDERS:
                    if re.search(pat, s):
                        order, sentence, head, head_fresh = s, None, None, False
                        break
                para, last, current, recent, since = [], None, None, [], 0
                i += 1
                continue
            if m := _MEASURE.match(s):
                # a measure heading: the title runs on until a blank line or the tally
                title = [m.group(6)]
                j = i + 1
                while j < len(rows):
                    # a title broken by a blank line the scan's reading put in it ("... amending section 37-604, ARS," /
                    # "" / "ARS.", Tesseract 1977-1986): the next line reads on from it
                    if (
                        not rows[j][3]
                        and rows[j][0] == rows[j - 1][0]
                        and j + 1 < len(rows)
                        and rows[j + 1][0] == rows[j][0]
                        # (a speck before it: "- as amended by Laws 1994, ...", 1995 Senate p. 439)
                        and re.match(r"(?:[-–—~'‘’.,]\s*)?(?:[a-z\d]|ARS\b)", rows[j + 1][3])
                        and not re.search(r"[.:]\s*$", rows[j - 1][3])
                    ):
                        j += 1
                        continue
                    # a long title runs on past a page's end: the new page's blank lines are not the title's end
                    if not rows[j][3] and rows[j][0] != rows[j - 1][0]:
                        k = j
                        while k < len(rows) and not rows[k][3] and rows[k][0] == rows[j][0]:
                            k += 1
                        # what follows reads on from the title ("repealing section 43-1032, ARS; ...")
                        if k < len(rows) and re.match(r"[a-z\d(]|ARS\b", rows[k][3]):
                            j = k
                            continue
                    # nor an order of business's heading: "Senate Bill 1582 -- Members Biggs, ..." (a conference committee's
                    # list) ran on through "THIRD READING OF BILLS" (2007 Senate, HB2515 labelled a conference report,
                    # as the validator found)
                    nxt = rows[j][3]
                    if (
                        not nxt
                        or _TALLY.match(nxt)
                        or _MEASURE.match(nxt)
                        or (_HEADING.match(nxt) and any(re.search(p, nxt) for p, _ in _ORDERS))
                    ):
                        break
                    title.append(rows[j][3])
                    j += 1
                if para and _INTRO.match(" ".join(para)):
                    sentence = " ".join(para)
                if para and _HEAD_SENTENCE.match(" ".join(para)):
                    head, head_fresh, head_day = " ".join(para), True, day
                current = {
                    "measure": measure(m),
                    "title": re.sub(r"\s+", " ", " ".join(title)).strip(),
                    "page": page,
                    "date": day,
                    "session": sess,
                    # the heading's sentence over it, and whether this is the first measure after it (a single
                    # measure's heading is its first's alone: "The following bill was read on Third Reading ... and
                    # failed to pass on roll call:" over SCR1023, then SB1029, SB1408 ..., 2023 Senate pp. 283-284)
                    "head": head if head_fresh or not _SINGULAR_HEAD.match(head or "") else None,
                    "head_first": head_fresh,
                    "head_day": head_day,
                }
                head_fresh = False
                para, last = [], None
                i = j
                continue
            # a sentence after a vote that states its result: "(Senate Bill 1227 passed with the emergency.)"
            if (
                votes
                and votes[-1].get("_open")
                and (s.startswith("(") or re.match(r"(?:Senate|House) \w+ \d{4} (?:passed|failed)", s))
            ):
                v = votes[-1]
                v["notes"].append(s.strip("() "))
                if _outcome(s):
                    v["outcome"], v["outcome_basis"] = _outcome(s), "stated"
                elif v["motion"] == "veto override" and re.search(
                    r"\bfail(?:ed|s)?\s+to\s+(?:obtain|receive|get)\s+the\s+(?:required\s+)?two-thirds", s, re.I
                ):
                    # "(Failed to obtain the required two-thirds vote)" after an override's tally (2023 House p. 407):
                    # the override's failing, not a part's (the emergency's two-thirds is a bill's, not an override's)
                    v["outcome"], v["outcome_basis"] = "failed", "stated"
                # "(Emergency)": the vote carried the emergency clause; "(Without Emergency)", "passed without the
                # emergency" is the bill passed without it (the note keeps the words), not an emergency vote
                if re.search(r"emergency", s, re.I) and not without_emergency(s):
                    v["emergency"] = True
                i += 1
                continue
            para.append(s)
            # text between a measure's heading and a tally: the heading was a list's (bills introduced); but not the
            # vote's own sentence, "On roll call HOUSE BILL 2076 passed the House by the following vote:" (1977-1979)
            if not re.match(r"On\s+roll\s+call\b", " ".join(para), re.I):
                current = None
            if votes:
                votes[-1]["_open"] = False
            i += 1
            continue
        # a tally block: one vote's AYES, NOES, ... until something else
        block, j = [], i
        while j < len(rows):
            tm = _TALLY.match(rows[j][3])
            if not tm:
                if not rows[j][3]:
                    j += 1
                    continue
                # a name's end the OCR set apart, its line a word of its own ("... Wilcox, President" / "" / "orter." /
                # "" / "Not voting 1: Cardella.", 1969 Senate p. 498): the tally after it, of a kind the block has not
                # had, still this vote's
                if block and re.fullmatch(r"[A-Za-z’'-]{1,14}[.,]?", rows[j][3].strip()):
                    ahead = next((k for k in range(j + 1, min(j + 3, len(rows))) if rows[k][3]), None)
                    nxt = _TALLY.match(rows[ahead][3]) if ahead is not None else None
                    if ahead is not None and nxt and TALLIES[nxt.group(1)] not in {"yes"} | {b["kind"] for b in block}:
                        j = ahead
                        continue
                # a page's head the OCR misread ("One Hundredth Pay", 2007 House p. 358) between a vote's AYES and
                # its NAYS over the page: the first lines of the new page, a tally right after them
                if block and rows[j][0] != rows[j - 1][0]:
                    ahead = next(
                        (k for k in range(j, min(j + 4, len(rows))) if rows[k][0] == rows[j][0] and _TALLY.match(rows[k][3])),
                        None,
                    )
                    first = all(r[0] != rows[j][0] for r in rows[max(0, j - 1) : j])
                    # (a tally of a kind the block has not had: an AYES there is the next vote's)
                    nxt = _TALLY.match(rows[ahead][3]) if ahead is not None else None
                    if (
                        nxt
                        and first
                        and TALLIES[nxt.group(1)] not in {"yes"} | {b["kind"] for b in block}
                        and not any(_MEASURE.match(r[3]) for r in rows[j:ahead])
                    ):
                        j = int(ahead or j)
                        continue
                break
            kind, count, rest = TALLIES[tm.group(1)], tm.group(2), tm.group(3)
            count = "1" if count in ("I", "l") else count
            listed = [rest] if rest else []
            j += 1
            # the names run on to the count (over blank lines and page breaks), or to the next tally or measure
            while j < len(rows):
                nxt = rows[j][3]
                if year < 1997:
                    # a page's running head the OCR misread past ``_RUNNING`` inside a list over the page ("Wil-" /
                    # "son—12," / "408 JOURNAL OF THE:-HOUSE", 1955 House p. 405), or a head's weekday or day on a
                    # line of its own ("THURSDAY", "MAY 9", "154 Thursday"): no name
                    if head_in_list(nxt):
                        j += 1
                        continue
                    # the count printed after the names ends them ("... Stump, Warner, Wil-" / "son—12,"): the next
                    # line is not the list's (a head, the next sentence)
                    if count is None and listed and loose_total(listed[-1]) is not None:
                        break
                    # the next measure's numbers ("Senate Bills Nos. 183 ...", 1957 Senate p. 519)
                    if re.match(r"(?:Senate|House)\s+(?:Bills?|Joint|Concurrent|Resolution|Memorial)\b", nxt):
                        break
                if (
                    _PROSE.search(nxt)
                    or _TALLY.match(nxt)
                    or _MEASURE.match(nxt)
                    # a note, not a member's district run onto the line ("A. Gutierrez" / "(23), J. Gutierrez (11)", 1981)
                    # (or "(District 27), Goodwin (District 12)", 1973 House)
                    # (or a county, "Brown" / "(Apache), Buehl, ...", 1957-1966 House)
                    or (
                        nxt.startswith("(")
                        and not re.match(
                            # (or "(Dist. 23), J. Gutierrez (Dist. 11), ...", the 1979 Senate)
                            r"\((?:District\s+|Dist\.?\s*)?\d{1,2}\)\s*[,.]|\([A-Z][a-z]+(?: [A-Z][a-z]+)?\)\s*(?:,|[-–—]\s*\d)",
                            nxt,
                        )
                    )
                    or re.match(r"\*\s*-", nxt)
                    or (nxt and _HEADING.match(nxt))
                ):
                    break
                have = len(names(" ".join(listed)))
                # a name broken over the line ("Speaker" / "Mesnard", "Ugenti-" / "Rita") runs on past the count
                # and so does an initial set on the next line ("President Pierce" / "S", 2012), or the last word of a
                # surname of two right before the next tally, heading or measure (2009's OCR: "Young" / "Wright" / "NOT VOTING
                # 8: ...", "Young" / "Wright" / "UNFINISHED BUSINESS")
                after = next((r[3] for r in rows[j + 1 :] if r[3]), "")
                if (
                    count is not None
                    and have >= int(count)
                    and not (listed and _UNFINISHED.search(listed[-1]))
                    and not re.fullmatch(r"[A-Z]{1,2}\.?", nxt.strip())
                    and not (
                        re.fullmatch(r"[A-Z][a-z]+", nxt.strip())
                        # (or the next bill of a list, "Van" / "Arsdell" / "Senate Bill 1206, exempt employment", 1975)
                        and (_TALLY.match(after) or _HEADING.match(after) or _MEASURE.match(after) or _LIST_MEASURE.match(after))
                    )
                ):
                    break
                if not nxt:
                    # a list that runs on past a blank line Tesseract put in it ("... Jennings," / "" / "Johnson, ...
                    # Walker—27.", 1970 House): its count, printed after the names, still to come
                    # (or none listed yet: "AYES" / "" / "Ackerman, Bourdon, ...", the 1957 Senate)
                    if count is None and (not listed or listed[-1].rstrip().endswith(",")):
                        j += 1
                        continue
                    # a column of names on past a blank line ("... Stanton" / "" / "The President", the 1947-1956
                    # Senate), its count in the sentence before: the next line a short one of names, no sentence
                    if (
                        count is None
                        and year < 1957
                        and (_more_columns(rows, j) or (listed and listed[-1].rstrip().endswith("-")))
                    ):
                        # (or a name broken at the line over a blank line Tesseract put in the list: "... Ken-" / "" /
                        # "nedy (Pima), Lee, ...", 1955 House p. 578)
                        j += 1
                        continue
                    if count is None or have >= int(count):
                        break
                    j += 1
                    continue
                listed.append(nxt)
                j += 1
            run_on = re.sub(r"(?<=[A-Za-z])-\s+(?=[A-Z])", "-", " ".join(listed))  # "Ugenti-" / "Rita"
            run_on = re.sub(r"(?<=[a-z])-\s+(?=[a-z])", "", run_on)  # "Rock-" / "well" (1967-1970): a word broken at the line
            after_names = count is None
            if count is None:  # "AYES:" / "Abril, ... Speaker Kelley--55." (1977-1981): the count after the names
                count = total(run_on)
                # "Pugh—b5", "Wood—1T7", "Timmerman—1I1": the dash's count misread, taken only where the names agree
                # with it (else the names count, as for a list with no count read)
                if count is None and year < 1997 and (loose := loose_total(run_on)) is not None:
                    if loose == len(
                        column_names(run_on) if year < 1957 and run_on.count(",") * 4 < len(run_on.split()) else names(run_on)
                    ):
                        count = loose
            # (the 1947-1956 Senate prints its tallies' names in columns, no comma between them)
            # (a stray comma the OCR read after a name, "Christensen Kimball Platt,", 1949 Senate p. 89, is no list's)
            # (two names on a row of their own too: "Head Henning", 1947 Senate p. 470; a title's, "The President", is one)
            columns = year < 1957 and len(run_on.split()) >= 2 and run_on.count(",") * 4 < len(run_on.split())
            listed_names = column_names(run_on) if columns else names(run_on)
            # (and "-. Kromko", 1977 House p. 189: a dash and a stop before the name)
            if year < 1997:  # a speck at a name's edge: "‘Kret", "+ Todd", "Wilcox~" (1979 House)
                listed_names = [x for x in (re.sub(r"^[\"'‘’“”+=~|\-.:;·\s]+|[~|\s]+$", "", n) for n in listed_names) if x]
            # the count after the names as Tesseract reads the dash before it (1957-1970): "Rockwell—17." for "—7.",
            # "—717" for "—77", "—186" for "—16": the names' count where its digits stand in order in the one read
            if after_names and count is not None and int(count) != len(listed_names) and _within(len(listed_names), count):
                count = len(listed_names)
            # "NAYS 23 Cooper, Franks" for "NAYS 2: Cooper, Franks" (Tesseract, 1986): the colon read as a 3, no colon left
            if (
                count is not None
                and len(str(count)) >= 2
                and str(count).endswith("3")
                and int(str(count)[:-1]) == len(listed_names)
                and not re.search(r"[:;]", tm.group(0)[: tm.start(3)])
            ):
                count = str(count)[:-1]
            block.append(
                {
                    "kind": kind,
                    "count": int(count) if count is not None else None,
                    "names": listed_names,
                    "_after": after_names,
                    "_lines": listed,
                }
            )
        # a second AYES where the journal misprints its NAYS heading ("AYES 48: Allen J, ... AYES 12: Andrade, Blanc,
        # ...", 2019 House SB1498): the second is the nays, where the block names none and no member is in both
        ayes = [b for b in block if b["kind"] == "yes"]
        if len(ayes) == 2 and not any(b["kind"] == "no" for b in block) and not set(ayes[0]["names"]) & set(ayes[1]["names"]):
            ayes[1]["kind"] = "no"
        i = max(j, i + 1)  # (a block that read nothing still moves on)
        if not block:
            continue
        if any(b["count"] is None for b in block):
            # "... passed on roll call which resulted: Ayes 29, Noes 1, Not voting 1, as follows:" (1967-1970 Senate)
            said = {TALLIES[w.upper()]: int(n) for w, n in _SENTENCE_COUNTS.findall(" ".join(para) if para else last or "")}
            for b in block:
                if b["count"] is None and b["kind"] in said:
                    b["count"] = said[b["kind"]]
        # a count after the names that disagrees with them where all the names fill the chamber's seats ("NOT VOTING:
        # ... Schellenberg—1." for 7, 1962 House): the names' count, the one read kept in a note
        read_as = []
        n_seats = seats(chamber, year)
        if n_seats and sum(len(b["names"]) for b in block) == n_seats:
            for b in block:
                if b["_after"] and b["count"] is not None and b["count"] != len(b["names"]):
                    read_as.append(f"{b['kind']} count read {b['count']}, {len(b['names'])} named")
                    b["count"] = len(b["names"])
        if year < 1997:
            stacked_columns(block)
        if n_seats and year < 1997:
            read_as += seat_filled_counts(block, n_seats)
        for b in block:
            b.pop("_after", None)
            b.pop("_lines", None)
        kinds = {b["kind"] for b in block}
        if "yes" not in kinds and "no" not in kinds:
            continue  # a quorum call
        context = " ".join(para) if para else last
        # "Senator McComish's original motion passed by the following vote" after a substitute motion and an appeal
        # (2014 Senate, HB2705): the vote is on that member's own motion, paragraphs before
        if context and (om := re.search(r"\b([A-Z][\w'’-]+)['’]s\s+original\s+motion", context)):
            moved = next((x for x in reversed(recent) if re.search(rf"\b{re.escape(om[1])}\b[^.]{{0,40}}\bmoved\b", x)), None)
            if moved and moved not in context:
                context = f"{moved} {context}"
        # a sentence the page broke ("... Senate Bill No. 22, by Mr. Haldiman," / "deputy registration officers, was read
        # the third time ...", 1947-1956): the paragraph it began in before it
        if year < 1957 and context and context[:1].islower():
            before = next((x for x in reversed(recent) if x not in context), None)
            if before is not None:
                context = f"{before} {context}"
        # the back matter's index of bills ("4-28 Third Reading, passed amended, 55 ayes, 4 not voting, 1 VACANCY ...
        # 1366, 1367", 1973 House p. 2030): no roll call; but for its list of the bills that failed in Committee of the
        # Whole, each under its number and subject ("Senate Bill 1094, increasing pharmacy, other permit fees", the
        # 1975-1982 Senate's index)
        in_list = failed_list and bool(context) and bool(_LIST_MEASURE.match(context or ""))
        if (page in index_pages or (current or {}).get("page") in index_pages) and not in_list:
            current, para, last = None, [], None
            continue
        mention, cow_item = None, None
        if current is None:
            # OCR's "Senate Bill I 086" for 1086 (2007 Senate)
            ctx = re.sub(r"(\bBills?\s+)[Il]\s?(\d{3})\b", r"\g<1>1\2", context or "")
            # a scan's "House Bill 253 7", "Senate Bill 101 9", "House bill 2555" (1997 House)
            ctx = re.sub(r"\b(Senate|House)\s+bill\b", r"\1 Bill", ctx)
            if year < 1957:  # a word broken at the line's end: "Senate Concur- rent Resolution No. 13" (1955 Senate)
                ctx = re.sub(r"(?<=[a-z])- (?=[a-z])", "", ctx)
            # "On roll call HOUSE BILL 2001 passed the House" (1977-1979)
            ctx = re.sub(
                # (and "On roll call HOUSE RESOLUTION NO. 16 was adopted", 1961 House p. 472)
                r"\b(?:SENATE|HOUSE)\s+(?:BILL|JOINT RESOLUTION|CONCURRENT RESOLUTION|CONCURRENT MEMORIAL|JOINT MEMORIAL|RESOLUTION|MEMORIAL)\b",
                lambda m: m.group(0).title(),
                ctx,
            )
            ctx = re.sub(
                r"(\b(?:Senate|House)\s+(?:Bill|Joint Resolution|Concurrent Resolution|Concurrent Memorial|Joint Memorial)\s+)"
                r"([\dIlO](?:\s?[\dIlO]){3})(?![\w.-])",
                lambda m: m.group(1) + m.group(2).replace(" ", "").translate(str.maketrans("IlO", "110")),
                ctx,
            )
            # the measure the motion names, not a bill an earlier sentence of the paragraph listed ("... resolved itself
            # into Committee of the Whole for consideration of Senate Bill 1028 ... Senator Harper moved the portion of
            # the Committee of the Whole report that Senate Bill 1086 ...", 2007)
            moved = list(
                re.finditer(
                    r"\b(?:Senator|Representative|Mr\.|Ms\.|Mrs\.)\s+[A-Z][\w'’-]+(?:\s[A-Z]\w*)?\s+moved\b|\bMotion by\b", ctx
                )
            )
            in_text = _MEASURE_IN_TEXT_WIDE if year < 1997 else _MEASURE_IN_TEXT
            mention = (in_text.search(ctx, moved[-1].start()) if moved else None) or in_text.search(ctx)
            # the Committee of the Whole's report read as a list, the roll call on the last item before it ("HB 2274, do
            # pass amended HB 2033, do pass amended HB 2061, be retained on the Calendar HB 2094, do pass amended Failed
            # by standing vote, 18 ayes, 20 nays; passed by the following roll call vote:", 1997 House): that item's
            if not moved and (end := re.search(r"\bby\s+(?:standing|voice|the\s+following)\b", ctx)):
                listed = list(_REPORT_ITEM.finditer(ctx, 0, end.start()))
                if listed:
                    mention = None
                    cow_item = listed[-1].group(1) + listed[-1].group(2)
        v = {
            "chamber": chamber,
            "year": year,
            "session": slug_from_year(year, *((current or {}).get("session") or sess or ()))
            if ((current or {}).get("session") or sess)
            else tosa.regular_slug(year),
            "date": (current or {}).get("date") or day,
            "page": (current or {}).get("page") or page,
            "measure": (current or {}).get("measure")
            or (
                mention.group(1)[0]
                + _MEASURES[mention.group(2).lower()]
                + (mention.group(3) or mention.group(4) or mention.group(5))
                if mention
                else cow_item
            ),
            "title": (current or {}).get("title"),
            "motion": _motion(sentence if current else context, order),
            "order": order,
            "context": None if current else context,
            "outcome": _outcome((sentence if current else context) or ""),
            "outcome_basis": "journal" if _outcome((sentence if current else context) or "") else None,
            "emergency": False,
            "tallies": block,
            "notes": [],
            "_open": True,
            "_head": (current or {}).get("head"),
            "_head_first": bool((current or {}).get("head_first")),
            "_head_day": (current or {}).get("head_day"),
        }
        if current is None and context and _RECONSIDERED_HEAD.match(context) and head:
            # a measure's heading read as a paragraph, under the heading's sentence before it
            v["_head"] = head if head_fresh or not _SINGULAR_HEAD.match(head) else None
            v["_head_first"], v["_head_day"], head_fresh = head_fresh, head_day, False
        if year < 1997:
            v["_after"] = []
        # a heading's title that runs on into the vote's own sentence, "general appropriation bill, as amended by the Free
        # Joint Conference Committee, was read in full and passed the House on Final Passage by the following vote:"
        # (1953 House p. 592, under THIRD READING OF BILLS): the final passage it says, not the order's third reading
        if (
            current
            and v["motion"] in ("third reading", "unknown")
            and (own := re.findall(r"[^.]*\bby\s+the\s+following\s+(?:roll\s+call\s+)?vote", v["title"] or "", re.I))
            and re.search(r"\bfinal\s+(?:passage|time|reading)\b", re.sub(r"(?<=[a-z])- (?=[a-z])", "", own[-1]), re.I)
        ):
            v["motion"] = "final reading"
        if v["motion"] == "conference report" and v["measure"]:
            # a bill the chamber concurred in the other's amendments to, read the final time under a heading the clerk
            # kept from the conference report before it ("Motion by Member Toma that the House concur in the Senate
            # amendments to House Bills 2182, ..., 2633 ... Carried. FINAL PASSAGE The following bill, as per report of
            # Conference Committee, ...": 2022 HB2633 had no conference): its final reading
            if concurred_day == v["date"] and re.sub(r"\D", "", v["measure"]) in concurred:
                v["motion"] = "final reading"
                v["notes"].append("final reading after concurrence: the heading's conference report is the bill before's")
        if in_list:
            # the list gives each bill's tally and no day: the motion is Committee of the Whole's, the bill failed in it
            v["date"], v["motion"], v["outcome"], v["outcome_basis"] = None, "committee of the whole", "failed", "journal"
            v["notes"].append(
                "from the journal's list of bills that failed to pass in Committee of the Whole, which gives no day"
            )
        elif year < 1957 and not current:
            procedural_1947(v, recent[since:], context)
        elif year < 1997 and not current and context and suspension(context):
            # 1957-1996: a roll call on a motion to suspend the rules and advance a bill is the motion's, not the bill's
            # reading ("Mr. Giss moved that an emergency be declared, the rules be suspended and that Senate Bill No.
            # 21 ... be advanced to ... third reading of bills for today. The motion was agreed to on roll call",
            # 1957 Senate p. 72); the bill's own reading follows with its own roll call
            v["motion"] = "miscellaneous motion"
        # the motion moved paragraphs before a vote whose own paragraph names none ("Senator Bee requested a roll call
        # vote. ... The motion passed by the following vote:" after his motion to bring a legal challenge to the
        # Governor's line-item veto, 2006 Senate p. 108): not the order of business's reading
        if (
            not current
            and not any(re.search(p, context or "", re.I) for p, _ in _MOTIONS)
            and any(re.search(_NOT_AN_OVERRIDE, x, re.I) for x in recent[since:])
        ):
            v["motion"], declined = "miscellaneous motion", True
        else:
            declined = False
        # an override with no measure read: the bill its own motion names, in the vote's paragraph or the ones before it
        # since the last vote ("Senator Bee moved the passage of House Bill 2378 to override the Governor's veto." /
        # "President Bennett announced that the motion required a two-thirds vote ...", 2003 Senate p. 428); and the bill
        # whose veto a motion declining an override speaks of ("MOTION TO AUTHORIZE LEGAL CHALLENGE OF GOVERNOR'S" /
        # "LINE ITEM VETO OF HOUSE BILL 2661", 2006 Senate p. 108)
        if (v["motion"] == "veto override" or declined) and not v["measure"]:
            if found := override_measure([*recent[since:], *([context] if context else [])]):
                v["measure"] = found
                v["notes"].append(f"measure read from the override motion: {found}")
        v["notes"] += read_as
        v["checks"] = check(v)
        votes.append(v)
        # the paragraphs before stay for an "original motion" voted after a substitute's own vote (2008 Senate, HB2211:
        # Cheuvront moved, Gould's substitute failed by a roll call, then "Senator Cheuvront's original motion failed",
        # as the validator found unfiled); a heading still clears them
        current, para, last, recent = None, [], None, recent[-15:]
        since = len(recent)
    acted = governor_acted(rows)
    for k, v in enumerate(votes):
        v.pop("_open", None)
        v.pop("_after_done", None)
        head, first, head_day = v.pop("_head", None), v.pop("_head_first", False), v.pop("_head_day", None)
        # the result the heading's sentence prints, kept for ``apply_thresholds`` (a requirement another vote records
        # is never carried to a vote the journal prints as passed)
        v["_printed"] = heading_result(head)
        if "_after" in v:
            v["_named_after"] = named_after(v.pop("_after"), re.sub(r"\d", "", v["measure"]) if v["measure"] else None)
        # a bill passes with a majority of the members, 16 of 30 or 31 of 60 (Ariz. Const. art. 4, pt. 2, sec. 15), a
        # veto is overridden by two-thirds: the count decides where no line of the vote's own says, since the sentence
        # introducing a run of votes is written for its first ("The following bill was read ... and failed to pass")
        n_seats = seats(chamber, year)
        if n_seats is None:  # the seats unknown (before 1955): the journal's own words, else more ayes than noes
            v["notes"].append("seats unknown")
            if v["motion"] in PASSAGE and v["outcome_basis"] not in ("stated", "journal"):
                count = lambda kind: sum(
                    b["count"] if b["count"] is not None else len(b["names"]) for b in v["tallies"] if b["kind"] == kind
                )
                v["outcome"], v["outcome_basis"] = (
                    ("passed" if count("yes") > count("no") else "failed"),
                    "count: ayes over noes, the seats unknown",
                )
            continue
        need = passage_need(v["motion"], n_seats)
        if (
            v["_printed"] == "failed"
            and v["outcome_basis"] != "stated"
            and v["motion"] in (PASSAGE - {"veto override"}) | {"reconsider"}
            and v["measure"]
        ):
            # the failing a heading prints decides its measure's vote over the count: the first measure under it ("The
            # following bill, as amended by the Senate, was read the final time by number and title, failed to obtain
            # the three-fourths vote on roll call vote", 2022 House HB2050 at 36-22; "The following bills ... failed on
            # roll call vote" printed for one bill, 2016 HB2405 at 36-23), or a later one whose own line records a
            # larger requirement the count falls short of ("The following bills were read the third time ..., failed
            # on roll call vote" / HB2068 at 34-22 / "(Requirement For Enactment Initiative Referendum of Section )",
            # 2018 House); not a later one else (the 2018 Senate's run under "The following bills ... failed to pass"
            # goes on to SCM1007 at 30-0 and SB1291 "passed with the emergency", p. 186)
            # Only the vote the heading is printed with, on its own day (never another vote of the measure); and not
            # where the journal's own record says the measure passed (``failed_heading_overruled``): the count decides
            # it then, both noted. A failing it decides at a majority of the members keeps a note of the majority.
            yes = sum(b["count"] if b["count"] is not None else len(b["names"]) for b in v["tallies"] if b["kind"] == "yes")
            own = own_requirement(v)
            if (first or (own and yes < math.ceil(n_seats * own[0] - 1e-9))) and head_day in (None, v["date"]):
                overruled = failed_heading_overruled(v, yes, n_seats, acted, votes[k + 1 :])
                if overruled is None:
                    v["outcome"], v["outcome_basis"] = "failed", "journal"
                    if yes >= n_seats // 2 + 1:
                        v["notes"].append(f"the journal prints it failed; its {yes} ayes are a majority of the {n_seats} members")
                    continue
                v["notes"].append(overruled)
        # a measure's vote on reconsideration is its passage taken again ("passed with the emergency on reconsideration")
        # (a motion to reconsider whose own line says it passed or failed is decided by those voting: 2021 SB1457's
        # 15-14 motions passed)
        # the result the journal prints of the vote's own paragraph ("Motion by Mrs. Thode ... that the House adopt the
        # report of the Free Joint Conference Committee on Senate Bill No. 48. Carried by the following vote:", 1959
        # House p. 672) stands where the count agrees or cannot decide it (no count; a motion to reconsider, decided by
        # those voting); where the seat count says otherwise ("Passed by the following vote:" at 30 ayes of 60, 1988
        # House), the outcome is left blank, both noted (a veto override keeps its own rule below; a vote under a heading
        # takes the count: the sentence introducing a run of votes is written for its first)
        printed = printed_result(v["context"]) if v["outcome_basis"] == "journal" else None
        if printed and printed == v["outcome"] and v["motion"] in (PASSAGE - {"veto override"}) | {"reconsider"}:
            counted = [b for b in v["tallies"] if b["kind"] in ("yes", "no")]
            if v["motion"] in PASSAGE and counted:
                n_of = lambda kind: sum(  # noqa: E731
                    b["count"] if b["count"] is not None else len(b["names"]) for b in v["tallies"] if b["kind"] == kind
                )
                yes, no = n_of("yes"), n_of("no")
                if printed != ("passed" if yes >= need else "failed"):
                    v["outcome"], v["outcome_basis"] = None, "printed and count disagree"
                    v["notes"].append(f"printed {printed}; count {yes}-{no}, {need} ayes needed")
            continue
        if (v["motion"] in PASSAGE or (v["motion"] == "reconsider" and v["measure"] and v["outcome_basis"] != "journal")) and v[
            "outcome_basis"
        ] != "stated":
            yes = ayes_for_outcome(v, n_seats)
            by_count = "passed" if yes >= need else "failed"
            if (
                v["motion"] == "veto override"
                and v["context"]
                and v["outcome_basis"] == "journal"
                and v["outcome"]
                and _outcome(v["context"], loose=False) == v["outcome"]
            ):
                # (only a result said of the vote itself: a bare "pass" in the motion's words is no result, and the
                # count decides)
                # an override's result as the journal prints it in the motion's own paragraph ("... become law
                # notwithstanding the Governor's objections. FAILED by the following roll call vote:", 2023 House
                # HB2509 at 35-23) stands where the count against the override's threshold agrees: two-thirds of the
                # members elected, three-fourths for an emergency measure (Ariz. Const. art. V, sec. 7; between the
                # two, an emergency measure becomes law without its clause, ``emergency``, so either word fits);
                # where the count says otherwise, the outcome is left blank, both noted
                need3 = -(-3 * n_seats // 4)
                if v["emergency"]:
                    counted = "passed" if yes >= need3 else "failed" if yes < need else None
                else:
                    counted = by_count
                if counted and v["outcome"] != counted:
                    no = sum(b["count"] if b["count"] is not None else len(b["names"]) for b in v["tallies"] if b["kind"] == "no")
                    v["notes"].append(
                        f"printed {v['outcome']}; count {yes}-{no}, {need3 if counted == 'passed' and v['emergency'] else need} ayes needed"
                    )
                    v["outcome"], v["outcome_basis"] = None, "printed and count disagree"
                continue
            v["outcome"], v["outcome_basis"] = by_count, "count"
            if v["emergency"] and need <= yes < -(-2 * n_seats // 3):
                # the emergency clause needs two-thirds (art. IV, pt. 1, sec. 1(3)); a majority short of it passes the bill
                # without the clause
                v["outcome"], v["outcome_basis"] = (
                    "passed",
                    "count: a majority, short of the two-thirds for the emergency: passed without it",
                )
    return votes


# the Governor's action on a bill as a journal records it: "On May 6, 2010 the Governor vetoed Senate Bill 1179 with the
# following message:" (2010 Senate)
_GOVERNOR_ACTED = re.compile(
    r"\bGovernor\b[^.;:]{0,60}?\b(vetoed|approved|signed)\s+(Senate|House)\s+Bill\s+(?:No\.\s*)?(\d{1,4})\b", re.I
)


def governor_acted(rows: Sequence[tuple[int, str | None, str | None, str]]) -> dict[str, str]:
    """The bills a journal records the Governor vetoing, approving or signing ("SB1179" -> "veto"), by its own
    words (``_GOVERNOR_ACTED``)."""
    text = re.sub(r"\s+", " ", " ".join(r[3] for r in rows if r[3]))
    out: dict[str, str] = {}
    for m in _GOVERNOR_ACTED.finditer(text):
        out.setdefault(f"{m.group(2)[0].upper()}B{m.group(3)}", "veto" if m.group(1).lower() == "vetoed" else "approval")
    return out


def failed_heading_overruled(v: dict, yes: int, n_seats: int, acted: dict[str, str], later: Sequence[dict]) -> str | None:
    """Why a failing the heading prints over a vote does not decide it, the journal's own record saying the measure
    passed; None where nothing does. Its ayes are three-fourths of the members or more, past any vote a measure needs
    (2022 House HB2134 on reconsideration, 53-4 under "failed on roll call vote", March 10, p. 275; the bill went on to the
    Senate); or it is the measure's last passage vote in the journal and the journal records the Governor's veto or
    approval of the bill (2010 Senate SB1179's final reading, 22-8 under "read on Final Reading ... and failed to pass",
    p. 378, then "On May 6, 2010 the Governor vetoed Senate Bill 1179", p. 403)."""
    if yes >= (most := math.ceil(n_seats * 3 / 4 - 1e-9)):
        # (worded without "three-fourths": a note naming it is read as the measure's requirement, ``THRESHOLDS``)
        return f"the journal prints it failed; its {yes} ayes are {most} of the {n_seats} members or more, past any vote a measure needs"
    gov = acted.get(v["measure"] or "")
    if gov and v["motion"] in PASSAGE and not any(w["measure"] == v["measure"] and w["motion"] in PASSAGE for w in later):
        return f"the journal prints it failed, but records the Governor's {gov} of the bill after it, its last vote here"
    return None


# a measure needing more than a majority, as a line of one of its votes says: "passed with the three-fourths vote
# required pursuant to article IV" (a voter-protected measure, Ariz. Const. art. IV, pt. 1, sec. 1(6)), "with the
# two-thirds vote required pursuant to Article IX" (a net increase in state revenue, art. IX, sec. 22); the House's mark
# after a vote, "(Requirement For Enactment Initiative Referendum)" or "RFEIR" (2009), the whole measure's three-fourths
# (not a part's, "... of Section 1, 2", nor "Without Requirement For Enactment ..."; "of Section )", no section
# printed, is the whole's: 2018 HB2064)
THREE_FOURTHS = "the three-fourths a voter-protected measure needs (art. IV, pt. 1, sec. 1)"
THRESHOLDS = [
    (re.compile(r"three-fourths", re.I), 3 / 4, THREE_FOURTHS),
    (
        re.compile(
            r"\bRFEIR\b(?!\s*-?\s*(?:Failed\s+)?Sec)"
            r"|(?<!Without\s)Requirement\s+For\s+Enactment\s+Initiative\s+Referendum(?!\s+of\s+(?:the\s+)?Sec\w*\.?\s*\d)",
            re.I,
        ),
        3 / 4,
        THREE_FOURTHS,
    ),
    (
        re.compile(r"two-thirds vote[^.]*article\s+IX|article\s+IX[^.]*two-thirds", re.I),
        2 / 3,
        "the two-thirds a revenue increase needs (art. IX, sec. 22)",
    ),
]
# the mark with no kind printed, "(Requirement For Enactment)" (2012 HB2526, 2024 HB2866, 2025 HB2297): two-thirds
# (art. IX, sec. 22) or three-fourths (art. IV), the journal does not say which; a count short of two-thirds is short
# of either, one past it decides nothing
_RFE_UNSAID = re.compile(r"(?<!Without\s)Requirement\s+For\s+Enactment\s*\)?\s*$", re.I)


def own_requirement(v: dict) -> tuple[float, str] | None:
    """The larger vote a vote's own lines record its measure needs (``THRESHOLDS``), the largest; the unsaid mark
    (``_RFE_UNSAID``) as two-thirds, the least it can mean; None where its lines record none."""
    found = [(frac, label) for n in v.get("notes") or [] for pat, frac, label in THRESHOLDS if pat.search(n)]
    if not found and any(_RFE_UNSAID.search(n) for n in v.get("notes") or []):
        found = [(2 / 3, "the two-thirds or three-fourths its requirement for enactment calls for")]
    return max(found, default=None)


def apply_thresholds(votes: list[dict], only: list[dict] | None = None) -> int:
    """A session's votes on a measure judged by its count against a requirement another of its votes records (the
    note is printed on one chamber's vote, often not the other's): past it, "passed"; a majority short of it stays
    "passed", with a note of the requirement (``outcome_basis`` says which: a mark alone never unmakes a majority);
    short of a majority, "failed" as before. Returns the votes
    judged. With ``only``, those votes alone are judged (the requirement still read from all). A vote whose heading
    prints it passed (``heading_result``) keeps its outcome: a requirement is never carried to it, and where its own
    line records the three-fourths its count is under, a note says so (2025 House SB1299 at 32-24, "PASSED on roll call
    vote, FAILED to obtain the required three-fourths vote ... to enact sections 36-2856 ... of the measure")."""
    need: dict[str, tuple[float, str]] = {}
    for v in votes:
        text = " ".join(v.get("notes") or [])
        for pat, frac, label in THRESHOLDS:
            if v["measure"] and pat.search(text) and frac > need.get(v["measure"], (0, ""))[0]:
                need[v["measure"]] = (frac, label)
    n = 0
    for v in votes if only is None else only:
        if v.get("_printed") == "passed" and v["outcome"] == "passed":
            own = own_requirement(v)
            n_seats = seats(v["chamber"], v.get("year"))
            yes = sum(t["count"] if t["count"] is not None else len(t["names"]) for t in v["tallies"] if t["kind"] == "yes")
            caveat = "the printed count is under the three-fourths a voter-protected measure needs"
            if own and own[1] == THREE_FOURTHS and n_seats and yes < math.ceil(n_seats * 3 / 4 - 1e-9):
                if caveat not in v["notes"]:
                    v["notes"].append(caveat)
                continue
            # (a count past the requirement still says so)
            if not (
                v["measure"] in need
                and n_seats
                and (v.get("outcome_basis") or "").startswith("count")
                and yes >= math.ceil(n_seats * need[v["measure"]][0] - 1e-9)
            ):
                continue
        if v["measure"] not in need or not (v.get("outcome_basis") or "").startswith("count") or v["motion"] not in PASSAGE:
            continue
        frac, label = need[v["measure"]]
        n_seats = seats(v["chamber"], v.get("year"))
        if n_seats is None:
            continue
        yes = sum(t["count"] if t["count"] is not None else len(t["names"]) for t in v["tallies"] if t["kind"] == "yes")
        if yes >= math.ceil(n_seats * frac - 1e-9):  # 23 of 30 and 45 of 60; 20 and 40
            v["outcome"], v["outcome_basis"] = "passed", f"count: past {label}"
        elif yes >= n_seats // 2 + 1:
            # a requirement another vote's line records never unmakes a majority the journal prints no failing of: the
            # outcome stays passed, with the caveat (2023 Senate SB1029 at 17-13, the House's vote marked three-fourths)
            v["outcome"], v["outcome_basis"] = "passed", f"count: a majority, short of {label}"
            caveat = f"passed on a majority as the journal leaves it; another vote of the measure records it needs {label}"
            if caveat not in v["notes"]:
                v["notes"].append(caveat)
        else:
            continue
        n += 1
    return n


_AMENDMENT = re.compile(
    r"floor amendment|amendment\s*#|\bto amend\b|\bbe amended\b|\bamend the report\b|\bconcur in the\b[^.]*amendments"
    r"|\badopt(?:ion of)? the\b[^.]*\bamendment",
    re.I,
)
_PROCEDURE = re.compile(
    r"suspend|adjourn|recess|reconsider(?:ed)? the vote|\breport\b[^.]*\bbe adopted|adopt(?:ion of)? the report|point of order"
    r"|ruling of the chair|\bprevious question\b|\bmotion to\b|\bmoved that\b|\bwithdraw|\brefer|\bsine die\b|\bcall of the",
    re.I,
)
_CALENDAR = re.compile(
    r"\bmotion (?:by [^.]{0,40}? )?that\b|\bsubstitute motion\b|\bbe calendared\b|\bplaced on the [^.]{0,20}calendar\b", re.I
)
_NOMINATION = re.compile(r"nominat|confirm|appointment of", re.I)
# "the Gould floor amendment #2", "the Cheuvront #2 floor amendment", "Senator Miranda moved", "Motion by Mr. Kavanagh"
_MOVER = re.compile(
    # "the Kolodin #1, #2 and #3 floor amendments" (2025 House, SB1739, as the validator found unread)
    r"\bthe\s+([A-Z][A-Za-zÀ-ÿ'’-]+(?:\s[A-Z][A-Za-zÀ-ÿ'’-]+)?)(?:\s*#\d+(?:\s*(?:,|and|,\s*and)\s*#\d+)*)?\s+floor amendments?"
    r"|(?:Senator|Representative|Member|Mr\.|Ms\.|Mrs\.)\s+([A-Z][A-Za-zÀ-ÿ'’-]+(?:\s[A-Z][A-Za-zÀ-ÿ'’-]+)?)\s+(?:moved|made)"
    r"|\bMotion\s+by\s+(?:Senator|Representative|Member|Mr\.|Ms\.|Mrs\.)\s+([A-Z][A-Za-zÀ-ÿ'’-]+(?:\s[A-Z][A-Za-zÀ-ÿ'’-]+)?)\s+that"
)


def question(v: dict) -> tuple[str | None, str | None]:
    """(what the roll call decided, whose floor amendment it was, else who moved it): "measure" (its passage: a vote under its own heading, or a
    passage motion with no motion text before it), "amendment" (a floor amendment, an amendment to the Committee of
    the Whole's report, concurring in the other chamber's amendments), "procedure" (suspending rules, adopting a
    report, adjourning, a point of order ...), "nomination"; None where the text before the vote does not say."""
    ctx = v.get("context") or ""
    if ctx.startswith("the overview: "):
        return None, None  # azleg.gov's bill status action ("the overview: RET ON CAL"), not the journal's prose
    if not ctx:
        return ("measure" if v.get("measure") and v["motion"] in PASSAGE | {"reconsider", "concur"} else None), None
    # the bill's own heading on reconsideration ("Senate Bill 1047 (On Reconsideration): An Act ...", 2024 House):
    # the vote is its passage, read again (the validator found the question blank)
    if re.match(r"(?:Senate|House) \w+(?: \w+)? \d{4} \(On Reconsideration\)", ctx):
        return "measure", None
    if v["motion"] == "reconsider" and re.search(_RECONSIDER_MOTION, re.sub(r"(?<=[a-z])- (?=[a-z])", "", ctx), re.I):
        return "procedure", None  # to reconsider a concurrence in amendments is not itself an amendment (2021 SB1457)
    if _AMENDMENT.search(ctx):
        # not an amendment the motion leaves out ("excluding the Olson floor amendment and including the Clark #1
        # floor amendment": Clark's, 2016 HB2695, as the validator found)
        found = list(_MOVER.finditer(ctx))
        kept = [m for m in found if not re.search(r"\bexclud\w*\s+$", ctx[max(0, m.start() - 12) : m.start()])]
        # the floor amendment's author where the text names one, else the member who moved (decided 2026-11-15:
        # "Senator Quezada moved ... to include the Mendez #2 floor amendment" is Mendez's)
        named = [m for m in kept if m.group(1)]
        m = (named or kept or found or [None])[0]
        return "amendment", (m.group(1) or m.group(2) or m.group(3)) if m else None
    # not a motion that names a bill's subject ("Senator Hernandez moved ... the late introduction of a bill relating to
    # the repeal of ARS 13-3603", 2024 Senate): a member's motion is weighed below
    if (
        v["motion"] in PASSAGE
        and re.search(r"\bARS\b|relating to|\bAn Act\b|\bA (?:Concurrent|Joint)\b", ctx)
        and not re.search(r"\bmoved\b|\bMotion by\b", ctx)
    ):
        return "measure", None  # the measure's long title run on past its heading
    if v["motion"] == "confirmation" and _NOMINATION.search(ctx):
        return "nomination", None
    if _PROCEDURE.search(ctx):
        return "procedure", None
    # a motion on the calendar or the order of business ("Substitute motion that House Bill 2677 be placed on the
    # Active Calendar", "Motion by Member Gress that ... be calendared": 2024, as the validator found taken for
    # readings), not one to concur or to pass a measure over a veto
    if _CALENDAR.search(ctx) and not re.search(r"\bconcur|become law notwithstanding", ctx, re.I) and v["motion"] != "concur":
        return "procedure", None
    return None, None


# the seats of 1947-1954 as the journals' own roll calls fill them: the total nine votes in ten add up to in each
# chamber's regular-session journal (the Senate's 19, 91-97% of its votes; the House's 58 in 1947 and 1949, 72 in
# 1951-1952, 80 in 1953-1954, 73-93%), the Session Laws' rosters being incomplete in these years (1951's lists 16
# senators and 66 representatives)
_SEATS_1947 = [(1947, 1950, 19, 58), (1951, 1952, 19, 72), (1953, 1954, 19, 80)]


def ayes_for_outcome(v: dict, n_seats: int | None) -> int:
    """The ayes a vote's outcome is counted from: the printed count (else the names listed); the names where the
    printed counts do not fill the chamber's seats, the named lists do, and only the ayes' printed count disagrees with
    its names ("AYES 2: l: Ableser, Aboud, ... President Bennett", 22 names, with NOES 2 and NOT VOTING 6 as named:
    2006 Senate HB2863's final reading, chapter 344). The check on the count stays, and the note ("22 ayes named; the
    journal prints 2") is what the index takes the vote's ayes from (``named_ayes``)."""
    t = v["tallies"]
    yes = sum(b["count"] if b["count"] is not None else len(b["names"]) for b in t if b["kind"] == "yes")
    named = sum(len(b["names"]) for b in t)
    if (
        n_seats
        and named == n_seats
        and sum(b["count"] if b["count"] is not None else len(b["names"]) for b in t) != n_seats
        and all(b["count"] in (None, len(b["names"])) for b in t if b["kind"] != "yes")
    ):
        by_names = sum(len(b["names"]) for b in t if b["kind"] == "yes")
        if by_names != yes:
            v["notes"].append(f"{by_names} ayes named; the journal prints {yes}")
            return by_names
    return yes


_NAMED_AYES = re.compile(
    r"^(?:outcome counted from the names: (\d+) ayes named, \d+ printed|(\d+) ayes named; the journal prints \d+)$"
)


def named_ayes(notes: list[str]) -> int | None:
    """The ayes named where a vote's outcome was counted from the names (``ayes_for_outcome``'s note, in either wording),
    else None: the count a user should see beside the outcome, the printed one staying in the checks and the note."""
    for note in notes or []:
        m = _NAMED_AYES.match(note)
        if m:
            return int(m.group(1) or m.group(2))
    return None


def seats(chamber: str, year: int | None) -> int | None:
    """The chamber's seats in a year: 28 senators (two from each county) and 80 representatives from 1955 to 1966, as
    the Session Laws' rosters list them; 30 and 60 from 1967 (the districts of 1966); 1947-1954 as the journals' roll
    calls fill them (``_SEATS_1947``). Before 1947 the apportionments changed and the rosters are not complete: None
    (unknown)."""
    if year is not None and year < 1955:
        return next(({"senate": s, "house": h}[chamber] for lo, hi, s, h in _SEATS_1947 if lo <= year <= hi), None)
    if year is not None and year <= 1966:
        return {"senate": 28, "house": 80}[chamber]
    return SEATS[chamber]


def _vacant_seats_named(text: str, printed: int | None) -> int:
    """The seats a VACANT tally names by district ("Districts 6, 25 and 26": 3). A district's number the OCR split
    with a space ("District 1 9", 2006 Senate p. 245; "District 2 9", 2003 House p. 106) is one district where the
    split reading names more seats than the count prints and the joined one (a district 1-30) names as many."""
    split = len(re.findall(r"\b\d{1,2}\b", text))
    if printed is None or split == printed:
        return split
    joined = re.sub(
        r"\b(\d) (\d)\b", lambda m: m.group(1) + m.group(2) if 1 <= int(m.group(1) + m.group(2)) <= 30 else m.group(0), text
    )
    n = len(re.findall(r"\b\d{1,2}\b", joined))
    return n if n == printed else split


def check(v: dict) -> list[str]:
    """What does not add up in a vote: a count the names listed disagree with, or counts that do not fill the
    chamber's seats."""
    out = []
    for b in v["tallies"]:
        # a vacant seat is named by its district or not at all ("VACANT 1:"); several by their districts' numbers
        # ("VACANT 3: Districts 6, 25 and 26", 1991 House: 3, not the two pieces a comma leaves)
        if b["kind"] == "vacant" and b["names"] and re.search(r"\bDistricts?\b", " ".join(b["names"]), re.I):
            seats_named = _vacant_seats_named(" ".join(b["names"]), b["count"])
            if b["count"] is not None and b["count"] != seats_named:
                out.append(f"{b['kind']}: {b['count']} printed, {seats_named} named")
            continue
        if b["count"] is not None and b["count"] != len(b["names"]) and not (b["kind"] == "vacant" and not b["names"]):
            out.append(f"{b['kind']}: {b['count']} printed, {len(b['names'])} named")
    total = sum(b["count"] if b["count"] is not None else len(b["names"]) for b in v["tallies"])
    n_seats = seats(v["chamber"], v.get("year"))
    if n_seats is None:  # the seats unknown: only the counts against the names
        return out
    if total != n_seats:
        out.append(f"counts add up to {total}, not {n_seats}")
    named = sum(len(b["names"]) for b in v["tallies"] if b["kind"] != "vacant")  # "VACANT 1: District 24" (2003)
    if named > n_seats:  # a name read twice, or another vote's names run on
        out.append(f"{named} names for {n_seats} seats")
    return out


# a presiding officer is printed under the title: "President Fann", "Speaker Pro Tempore Grantham"
_TITLE = re.compile(r"^(?:Speaker Pro Tempore|President Pro Tempore|Speaker|President|Chairman|Chairwoman)\s+")
# "Allen S", "Farnsworth D (16)", "Contreras L", "Stahl Hamilton"
# "Allen S", "Farnsworth D (16)", "Campbell CH" (Chad; "Campbell CL" is Cloves), "Weiers JP"
_VOTER = re.compile(
    r"^(.+?)(?:\s+(?!(?:Jr|Sr)\b)([A-Z](?:\.?\s?[A-Za-z])?)\.?)?(?:\s*\((\d{1,2})\))?$"
)  # "Campbell Ch" (2009); not "Jr"


def voter(printed: str) -> tuple[str, str | None, int | None]:
    """(surname key, given initial, district) of a name as a tally prints it."""
    key, initial, district, _given, _county = voter_parts(printed)
    return key, initial, district


# the counties a tally names a member by where two share a surname: "Smith (Graham)", "Smith (Santa Cruz)" (1956)
_COUNTIES = ("apache", "cochise", "coconino", "gila", "graham", "greenlee", "la paz", "maricopa", "mohave", "navajo",
             "pima", "pinal", "santa cruz", "yavapai", "yuma")  # fmt: skip
# a qualifier in brackets after the surname: "Goodwin (District 27)", "Simms( Greenlee)", "Sims (Maricopa" (its
# bracket unread), "Flake (Jake)", "Harper (Dist. 4}"
_QUALIFIER = re.compile(r"\s*\(\s*([^()]*?)\s*[)}]?\s*$")
_DISTRICT_QUALIFIER = re.compile(r"^(?:Di\w*\W*)?(\d{1,2})$")


def _county(text: str) -> str | None:
    """The county a bracketed qualifier names, a letter misread allowed ("Yavapal")."""
    k = re.sub(r"[^a-z]", "", text.lower())  # "Mari~ copa"
    letters = {c.replace(" ", ""): c for c in _COUNTIES}
    if k in letters:
        return letters[k]
    near = [c for w, c in letters.items() if len(k) >= 5 and len(w) == len(k) and sum(x != y for x, y in zip(w, k)) == 1]
    return near[0] if len(near) == 1 else None


def voter_parts(printed: str) -> tuple[str, str | None, int | None, tuple[str, ...], str | None]:
    """(surname key, given initial, district, given names, county) of a name as a tally prints it: the given names
    those printed before the surname ("Wayne Gardner", 2000) or in brackets after it ("Flake (Jake)"), a nickname in
    quotes among them; the district "(27)" or "(District 27)"; the county "(Graham)"."""
    from azlex_tools.index import _SUFFIX, fold, name_keys

    # an initial set off by a mark or read in lower case (2007's "Gray-C", 'Gray "C', "Gray c")
    # (a space or hyphen before it: "Arzber~r" is Arzberger)
    printed = re.sub(r"^(.*[a-z])[\W_]*[\s-][\W_]*([A-Za-z])$", lambda m: f"{m[1]} {m[2].upper()}", printed.strip())
    # a reader's math markup ("Tovar \\( ^{1} \\)", DeepSeek-OCR-2's footnote mark); a first letter set apart ("W eiers JP")
    printed = re.sub(r"\s*\\\(.*?\\\)\s*", " ", printed).strip()
    printed = re.sub(r"^([A-Za-z]) ([a-z]{3,})", lambda m: m[1].upper() + m[2], printed)
    printed = _TITLE.sub("", printed)
    given: tuple[str, ...] = ()
    county = district_q = None
    if (q := _QUALIFIER.search(printed)) and q.start() > 0:
        text = q.group(1)
        if d := _DISTRICT_QUALIFIER.match(text):
            district_q = int(d.group(1))
        elif c := _county(text):
            county = c
        elif re.fullmatch(r"[A-Z][a-z]{2,}", text) and q.group(0).rstrip().endswith(")"):  # "Flake (Jake)", not "Crandal( Crump"
            given = (fold(text),)
        if district_q or county or given:
            printed = printed[: q.start()].strip()
    m = _VOTER.match(printed)
    assert m is not None  # (``_VOTER`` matches any line: its parts are optional but the surname)
    surname, initial, district = m.group(1), re.sub(r"[.\s]", "", m.group(2) or "") or None, m.group(3)
    key = name_keys(surname)[0]
    if not given and "," not in surname:
        # "Mike Gardner", 'Robert "Bob" Burns': the words before the surname (a joined surname's first part too:
        # "Cajero Bedford" gives "cajero", which Olivia Cajero Bedford's name holds)
        nick = re.findall(r"[\"“”]([^\"“”]+)[\"“”]", surname)
        bare = _SUFFIX.sub("", re.sub(r"[\"“”][^\"“”]*[\"“”]|\([^)]*\)?", " ", surname).strip())
        # (whole words only: "Hu_ppenthal" is one name misread, not "Hu" and "ppenthal")
        words = [fold(w) for w in bare.split()[:-1] if re.fullmatch(r"[A-ZÀ-Þ][a-zà-ÿ'’]+", w)]
        given = tuple(dict.fromkeys([*words[:1], *(fold(n) for n in nick)]))
    return key, initial, int(district) if district else district_q, given, county


# a roster note's day a member took the seat: "Sworn in on January 9, 2006 to replace ...", "Swommn in September 24"
_SWORN = re.compile(rf"\bSw\w*\s+in\w*\s+(?:on\s+)?({'|'.join(_MONTHS)})\s+(\d{{1,2}}),?\s*(\d{{4}})")


# the journal's own record of a member taking a seat: "Sylvia Allen sworn in June 16, 2008" (a roster footnote, 2008)
_JOURNAL_SWORN = re.compile(
    rf"([A-ZÀ-Þ][a-zà-ÿ'’.]+(?:\s+[A-ZÀ-Þ][\wà-ÿ'’.-]*){{1,3}})\s+(?:was\s+)?sworn\s+in(?:\s+on)?\s+"
    rf"(?:{_WEEKDAY},?\s+)?({'|'.join(_MONTHS)})\s+(\d{{1,2}}),?\s*(\d{{4}})"
)


def sworn_in(doc) -> list[str]:
    """Each "<Name> sworn in <Month D, YYYY>" a journal prints, as "Name YYYY-MM-DD"."""
    out = []
    for page in doc:
        for m in _JOURNAL_SWORN.finditer(re.sub(r"\s+", " ", page.get_text())):
            name = re.sub(r"^(?:Senator|Representative|Member|Mr\.|Ms\.|Mrs\.)\s+", "", m.group(1))
            item = f"{name} {int(m.group(4)):04d}-{_MONTHS.index(m.group(2).title()) + 1:02d}-{int(m.group(3)):02d}"
            if item not in out:
                out.append(item)
    return out


def seated_from(note: str | None) -> str | None:
    """The day a roster note says the member was sworn in, as YYYY-MM-DD."""
    m = _SWORN.search(note or "")
    return _date(m) if m else None


# a roster note's own dates, each a part of its own between semicolons: "appointed to succeed Doug Quelland (resigned);
# seated 2010-08-04", "resigned 2002-05-24; succeeded by Noemi Rodriguez Norris"; not the successor's ("died
# 1965-07-05; succeeded by Harold L. Huffer, seated 1965-09-13") nor the predecessor's ("to succeed X (resigned)")
_NOTE_SEATED = re.compile(r"(?:^|;)\s*seated\s+(\d{4}-\d{2}-\d{2})\b")
_NOTE_LEFT = re.compile(r"(?:^|;)\s*(?:resigned|died|expelled)\s+(\d{4}-\d{2}-\d{2})\b")


def tenure(note: str | None) -> tuple[str | None, str | None]:
    """(the day a roster note says the member was seated, the day it says they resigned, died or were expelled), each
    as YYYY-MM-DD, None where it gives none; neither where the note gives both or says the seat was not taken or
    vacated (a change of ``how`` "other"), two
    members' records run together ("died 1959-06-03; succeeded by Thelma Bollinger, seated 1960-01-11; appointed to
    succeed Mrs. Thelma Bollinger (died); seated 1960-01-11", 1959-1960)."""
    first = _NOTE_SEATED.search(note or "")
    left = _NOTE_LEFT.search(note or "")
    if (first and left) or re.search(r"\bnot seated\b|\bseat vacated\b", note or ""):
        return None, None
    return (first[1] if first else None, left[1] if left else None)


def _distance(a: str, b: str) -> int:
    """Levenshtein distance between two surname keys."""
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


# the clerks' labels for namesakes whose initials fit both: the House's two J. P. Weiers (2005-2012) are "Weiers J"
# (James P., "Jim", district 10) and "Weiers JP" (Jerry P., district 12). 2009's quorum calls name them in full: on the
# three days only "Weiers Jerry" was excused (April 23, June 9 and 10), that day's roll calls have "Weiers JP" not
# voting; the Senate's histories of House bills agree (Weiers JP's are Jerry's game and fish and vehicle bills).
_LABELS: dict[tuple[str, str | None], str] = {("weiers", "J"): "james", ("weiers", "JP"): "jerry"}


def _names_of(r: dict) -> list[str]:
    """A roster member's given and middle names, the first parts of a joined surname, and a nickname in quotes or
    brackets ("Thomas N. “Tom” Goodwin", "M.J. (Buck) Brown")."""
    from azlex_tools.index import fold

    nick = re.findall(r"[\"“”(]([^\"“”()]+)[\"“”)]", r.get("name") or "")
    return [*(r["name_key"] or "").split()[:-1], *(w for n in nick for w in fold(n).split())]


def settles(printed: str, r: dict) -> bool:
    """Whether a tally's name itself says it is this member, beyond the surname: a given name printed in full that is
    the member's ("Mike Gardner"), an initial of the member's ("Allen S"), the member's district ("Goodwin (District
    12)") or county ("Smith (Graham)")."""
    from azlex_tools.index import fold

    _key, initial, district, given, county = voter_parts(printed)
    names = _names_of(r)
    if given and any(w in given for w in names):
        return True
    if initial and names and names[0][:1] == initial[0].lower():
        return True
    if district and r.get("district") == district:
        return True
    return bool(county and r.get("counties") and county in [fold(c) for c in r["counties"].split(",")])


def resolve(printed: str, roster: list[dict], day: str | None = None, taken: AbstractSet[int] = frozenset()) -> int | None:
    """The roster member (``id``, ``surname_key``, ``name_key``, ``district``, ``from``) a tally's name is, where
    exactly one fits: by surname, then the initial and district the journal adds where two members share a surname;
    then by who could have voted that ``day`` (not a member sworn in later: 2014's Crandell is Chester, his widow
    took the seat after the session) and who else the vote names (``taken``: a plain "Allen" beside "Allen S" is the
    other Allen). Failing an exact surname, one a letter apart (2007's OCR: "Hup2enthal"), "rn" read as "m"
    ("Bums"), or letters lost to marks ("A~irre")."""
    from azlex_tools.index import fold, name_keys
    from azlex_tools.people.persons import edit1

    # the OCR's "1(" for a K at a name's head ("1(avanagh", 2010 House): never a district or county, which follow a space
    printed = re.sub(r"^\s*[1lI]\((?=[a-z]{3})", "K", printed)
    key, initial, district, given, county = voter_parts(printed)
    if not key:
        return None

    def narrow(found):
        label = _LABELS.get((key, initial))
        if label and len(found) > 1 and any((r["name_key"] or "").startswith(label + " ") for r in found):
            return [r for r in found if (r["name_key"] or "").startswith(label + " ")]
        if initial:
            # two letters: the first name's first two ("CH": Chad), or its initial and the middle one ("JP": James P.)
            def fits(r, initial):
                given = (r["name_key"] or "").split()[:-1]
                i = initial.lower()
                return bool(given) and (
                    given[0].startswith(i) or (len(i) == 2 and given[0][:1] == i[0] and len(given) > 1 and given[1][:1] == i[1])
                )

            fit = [r for r in found if fits(r, initial)]
            if not fit and re.search(r"[Iil1]", initial):  # an L read as I ("Gray I", "Campbell CI" for CL)
                fit = [r for r in found if fits(r, re.sub(r"[Iil1]", "L", initial))]
            found = fit
        if given and len(found) > 1:
            # a given name printed in full: of two members, the one of that name ("Gary Richardson", 1998). Not to
            # rule a member out: a roster prints the name the member went by ("Gleason, Mike" is printed "Lowell S.
            # Gleason", "Robson, Bob" "Robert Robson")
            found = [r for r in found if any(w in given for w in _names_of(r))] or found
        if district:
            found = [r for r in found if r["district"] == district]
        if county:
            # "Smith (Santa Cruz)" (1956): not a member the roster places in another county
            found = [r for r in found if not r.get("counties") or county in [fold(c) for c in r["counties"].split(",")]]
        if len(found) > 1 and day:
            found = [r for r in found if not r.get("from") or r["from"] <= day] or found
        if len(found) > 1 and taken:
            found = [r for r in found if r["id"] not in taken] or found
        return found

    def near(key, surname):
        """The one member a surname the OCR misread can be."""
        parts = fold(surname).replace("-", " ").split()
        # a married name joined to the one the roster prints (2015's "Ugenti-Rita" on a roster of "Ugenti")
        found = narrow([r for r in roster if r["surname_key"] in parts[:-1]]) if len(parts) > 1 else []
        if not found and len(parts) > 1:
            # a hyphened name the roster keys run together (1991's "McCune–Davis", its dash no hyphen)
            found = narrow([r for r in roster if r["surname_key"] == "".join(parts)])
        if not found:
            alts = {key, key.replace("m", "rn"), key.replace("rn", "m")}
            found = narrow([r for r in roster if r["surname_key"] in alts - {key}])
        if not found:
            found = narrow([r for r in roster if r["surname_key"] and edit1(r["surname_key"], key)])
        if not found:
            # an ñ the OCR read as "fi", "ti", "ri", "ii" or "f" ("Pefia", "Petia", "Pefa" for Peña, 1987-1996 Senate):
            # before a vowel, as a Spanish name's ñ always is, the one surname on the roster it then spells
            tilde = {key[: m.start()] + "n" + key[m.end() :] for m in re.finditer(r"(?:[ftri]i|f)(?=[aeiou])", key)}
            found = narrow([r for r in roster if r["surname_key"] in tilde])
        if not found and len(key) >= 4:
            # the OCR's commonest slips, l for i and a doubled letter read once ("Rlos" for Rios, "Bigs" for Biggs)
            canon = lambda k: re.sub(r"(.)\1", r"\1", k.replace("rn", "m").replace("l", "i"))
            found = narrow([r for r in roster if r["surname_key"] and canon(r["surname_key"]) == canon(key)])
        if not found and (len(key) >= 5 or (len(key) >= 4 and initial)):
            # one letter misread in a short surname (2009's roster "Leski" for Lesko; "Grar L" for Gray), the one
            # member it fits
            one = lambda a, b: len(a) == len(b) and sum(x != y for x, y in zip(a, b)) == 1
            found = narrow([r for r in roster if r["surname_key"] and one(r["surname_key"], key)])
        if not found and len(key) >= 4:
            # a letter added or lost in a short surname ("Yees" for Yee, 2015's DeepSeek-OCR-2 reading), the one
            # surname on the roster that close, none other within two
            apart = {r["surname_key"]: _distance(r["surname_key"], key) for r in roster if r["surname_key"]}
            close = [k for k, d in apart.items() if d == 1 and abs(len(k) - len(key)) == 1]
            if len(close) == 1 and not any(d <= 2 for k, d in apart.items() if k != close[0]):
                found = narrow([r for r in roster if r["surname_key"] == close[0]])
        if not found and len(key) >= 4:
            # the first letter lost ("esko", "cLain" for McLain)
            found = narrow(
                [r for r in roster if (r["surname_key"] or "").endswith(key) and len(r["surname_key"]) <= len(key) + 2]
            )
        if not found and len(key) >= 6 and " " not in surname.strip():  # not two run together ("navanagh Konopnic")
            # two letters misread in a long surname (2007's "Pesqmera", "Flalce", "Versclioor"): the one surname on
            # the roster that close, none other within three
            apart = {r["surname_key"]: _distance(r["surname_key"], key) for r in roster if r["surname_key"]}
            close = [k for k, d in apart.items() if d <= 2]
            if len(close) == 1 and not any(d <= 3 for k, d in apart.items() if k != close[0]):
                found = narrow([r for r in roster if r["surname_key"] == close[0]])
        return found

    found = narrow([r for r in roster if r["surname_key"] == key])
    if not found and not any(r["surname_key"] == key for r in roster):
        surname = _TITLE.sub("", printed).split("(")[0].strip()
        surname = re.sub(r"\s+[A-Z]\.?$", "", surname)
        marked = re.search(r"[^A-Za-zÀ-ÿ' .-]", surname)
        if marked and len(re.findall(r"[A-Za-zÀ-ÿ]", surname)) < 2:
            return None  # marks and no letters to read: any short surname would fit
        if marked:  # "A~irre", "H~er": the marks stand for one to three letters
            pat = re.compile(
                "^"
                + "".join(".{1,3}" if not c.isalpha() else re.escape(c.lower()) for c in re.sub(r"[^A-Za-zÀ-ÿ]+", "~", surname))
                + "$"
            )
            found = narrow([r for r in roster if r["surname_key"] and pat.match(r["surname_key"])])
            if not found:
                # or for no letter, or a misread one: "Hu_ppenthal", "Arzberg_er", "HuJ?penthal", "Verscli.oor"
                surname = re.sub(r"[^A-Za-zÀ-ÿ' -]", "", surname)
                if (clean := name_keys(surname)[0]) and len(clean) >= 4:
                    found = narrow([r for r in roster if r["surname_key"] == clean]) or near(clean, surname)
        else:
            found = near(key, surname)
    return found[0]["id"] if len(found) == 1 else None


# the two vision-model readers whose agreement mends a tally (azlex_tools.ocr.vlm, the azlex-vlm-reread skill)
READERS = ("glm-ocr", "deepseek-ocr-2")


_REGION = re.compile(r"text|title|sub_title")
_LABEL = re.compile(r"^(?:text|title|sub_title) \| ")


def reread(v: dict, node: str, root: Path | None = None, readers: dict | None = None) -> list[dict] | None:
    """The tallies of a vote whose checks fail, from the vision models' readings of its page and the next. A
    reader's vote on the measure that adds up is taken where the other reader prints the same counts and nearly the
    same names (a ratio of 0.95 over the names run together: a reader that drops a comma between two names fails
    the count but still reads them); GLM-OCR's where both add up, else each tally from the reader whose names fill
    it, where the tallies so taken add up. Else None."""
    import difflib

    from azlex_tools.ocr import vlm

    got = {}
    for reader in READERS:
        text = []
        for page in (v["page"], v["page"] + 1):
            r = vlm.readings(node, page, **({"root": root} if root else {})).get((reader, None))
            if r:
                text.append(r[1])
        if not text:
            return None
        # DeepSeek-OCR-2 labels each region ("text", "title", "sub_title"), on a line of its own or before a " | " on
        # the region's first ("text | NOT VOTING 3: Crandall, McGuire, Weiers JP"): the labels are not the journal's
        rows = [
            (v["page"], v["date"], None, _LABEL.sub("", re.sub(r"\*\*|__", "", line).strip()))
            for line in "\n".join(text).splitlines()
        ]
        rows = [r for r in rows if not _RUNNING.match(r[3]) and not _DAY.match(r[3]) and not _REGION.fullmatch(r[3])]
        same = [x for x in parse(rows, v["chamber"], v["year"]) if x["measure"] == v["measure"]]
        if len(same) != 1:
            return None
        # in one order of kinds: a reader may set a region out of the printed order (GLM-OCR's NOT VOTING before NAYS)
        got[reader] = {**same[0], "tallies": sorted(same[0]["tallies"], key=lambda t: KINDS.index(t["kind"]))}
    if readers is not None:  # each reader's vote, for a caller that weighs them name by name
        readers.update(got)
    counts = {r: [(t["kind"], t["count"]) for t in x["tallies"]] for r, x in got.items()}
    if len(set(map(tuple, counts.values()))) != 1:
        return None
    joined = {r: re.sub(r"[^a-z]", "", " ".join(n for t in x["tallies"] for n in t["names"]).lower()) for r, x in got.items()}
    if difflib.SequenceMatcher(None, *joined.values(), autojunk=False).ratio() < 0.95:
        return None
    good = [r for r in READERS if not got[r]["checks"]]
    if good:
        return got[good[0]]["tallies"]
    # neither adds up whole (GLM-OCR runs "Jones Lopes" together, DeepSeek-OCR-2 drops a name from the ayes): each
    # tally from the reader whose names fill its count, kept where the tallies so taken add up
    merged = []
    for parts in zip(*(got[r]["tallies"] for r in READERS)):
        fill = [t for t in parts if t["count"] is None or t["count"] == len(t["names"])]
        if not fill:
            return None
        merged.append(fill[0])
    return merged if not check({**v, "tallies": merged}) else None


def with_ocr(v: dict, read: dict[str, list[dict]]) -> tuple[list[dict], list[str]] | None:
    """A vote neither reader gives whole, nor the two tally by tally (``reread``), taken with the OCR as a third
    reading: each kind's count printed alike by every source that prints it, and by at least two; its names from a
    source whose names fill that count (the OCR's first, then GLM-OCR's, then DeepSeek-OCR-2's), nearly the same
    as each other source's (a ratio of 0.9 over the names run together); kept where the tallies so taken add up.
    2009's House: DeepSeek-OCR-2 whole on the ayes but dropping the NOT VOTING line, the OCR whole on it. Returns
    the tallies and the names only the chosen source gives ("Meza (deepseek-ocr-2)")."""
    import difflib

    sources = {"ocr": v["tallies"], **read}
    joined = lambda t: re.sub(r"[^a-z]", "", " ".join(t["names"]).lower())
    key = lambda n: re.sub(r"[^a-z]", "", n.lower())
    merged, alone = [], []
    for kind in KINDS:
        parts = {s: t for s, ts in sources.items() if (t := next((x for x in ts if x["kind"] == kind), None))}
        if not parts:
            continue
        counts = {t["count"] for t in parts.values()}
        if len(parts) < 2 or len(counts) != 1 or None in counts:
            return None
        fill = [s for s, t in parts.items() if t["count"] == len(t["names"])]
        if not fill:
            return None
        t = parts[fill[0]]
        if any(difflib.SequenceMatcher(None, joined(t), joined(o), autojunk=False).ratio() < 0.9 for o in parts.values()):
            return None
        others = {key(n) for s, o in parts.items() if s != fill[0] for n in o["names"]}
        others_run = "".join(joined(o) for s, o in parts.items() if s != fill[0])
        names = list(t["names"])
        for i, n in enumerate(names):
            if key(n) in others or key(n) in others_run:
                continue
            # a name only the chosen source gives, near one another source gives and this tally lacks, well formed:
            # that one ("Goadale" for the OCR's Goodale, the OCR's "i Pancrazi" for Pancrazi)
            near = [o for s, x in parts.items() if s != fill[0] for o in x["names"] if not _garbled(o)]
            near = [o for o in difflib.get_close_matches(n, near, n=3, cutoff=0.75) if key(o) not in map(key, names)]
            if near:
                names[i] = near[0]
            else:
                alone.append(f"{n} ({fill[0]})")
        merged.append({**t, "names": names})
    return (merged, alone) if merged and not check({**v, "tallies": merged}) else None


def _mend(ocr: list[dict], read: dict[str, list[dict]]) -> tuple[list[dict], list[str]] | None:
    """A vote the OCR reads whole, its names mended where both readers print the same name in the same place
    (2007's "A~irre", "Ruppenthal" for Aguirre, Huppenthal); where they differ the OCR's name stays (the readers'
    "Goodman" against the OCR's Goodale), unless the OCR's is plainly misread ("eza", "MUP"): then one reader's,
    from a reader that gives the tally whole. Returns the tallies and the names one reader alone gave ("Meza
    (glm-ocr)"); None where the readers give other counts or mend nothing."""
    order = lambda ts: sorted(ts, key=lambda t: KINDS.index(t["kind"]))
    ocr, read = order(ocr), {r: order(ts) for r, ts in read.items()}
    if any([(t["kind"], t["count"]) for t in ts] != [(t["kind"], t["count"]) for t in ocr] for ts in read.values()):
        return None
    out, mended, alone = [], False, []
    for k, o in enumerate(ocr):
        names = list(o["names"])
        # a reader that runs two names together is no guide to this tally
        whole = {r: ts[k]["names"] for r, ts in read.items() if len(ts[k]["names"]) == len(names)}
        for i, n in enumerate(names):
            heard = {got[i] for got in whole.values()}
            if not heard or n in heard:
                continue
            agreed = len(whole) == len(read) > 1 and len(heard) == 1
            if agreed or _garbled(n):
                r, got = next(iter(whole.items()))
                names[i], mended = got[i], True
                if not agreed:
                    alone.append(f"{got[i]} ({r})")
        out.append({**o, "names": names})
    return (out, alone) if mended else None


def _garbled(name: str) -> bool:
    """A name the OCR plainly misread: a mark in it, lower case where a name has capitals, or a run of capitals
    ("eza", "MUP", "Weiers ]", "Konopnic ki"); not one that reads as a name ("Goodale", "Campbell CL")."""
    words = re.sub(r"^(?:Speaker|President)(?: Pro Tempore)? ", "", name).split()
    word = r"[A-ZÀ-Þ][a-zà-ÿ'’.-]+(?:[A-Z][a-zà-ÿ'’-]+)?"  # "Goodale", "McGee", "DeGrazia", "Blackwater-Nygren"
    return (
        not words
        or not re.fullmatch(word, words[0])
        or any(not re.fullmatch(rf"{word}|[A-Z]{{1,2}}\.?|\(\d{{1,2}}\)", w) for w in words[1:])
    )


def mend_names(votes: list[dict], known_elsewhere: dict[str, int] | None = None) -> int:
    """A tally whose names are one or two more or fewer than its printed count, mended against the names the
    journal's other tallies print (those whose names fill their counts): two names the OCR ran together where both
    are the journal's and the two as one are not ("Seel Stevens", 2010 House), or one name a misread comma broke
    where the two as one are the journal's ("Ca, ero Bedford" for Cajero Bedford, "Haq, er"), each in a note. Returns
    the votes mended. ``known_elsewhere``: the names of the same legislature's other journals of the chamber, for a
    journal too small to know its members by itself (a special session's one roll call: "Grace Groscost", 1995 3rd
    SS House)."""
    import collections
    import difflib

    known = collections.Counter(
        n for v in votes for t in v["tallies"] if t["count"] is not None and t["count"] == len(t["names"]) for n in t["names"]
    )
    if known_elsewhere:
        known.update(known_elsewhere)
    frequent = [n for n, c in known.items() if c >= 3]
    mended = 0
    for v in votes:
        notes = []
        for t in v["tallies"]:
            names, count = list(t["names"]), t["count"]
            if count is None or not 0 < abs(len(names) - count) <= 2 or t["kind"] == "vacant":
                continue
            done = []
            while len(names) != count:
                best = None
                if len(names) > count:  # a name broken in two
                    for k in range(len(names) - 1):
                        a, b = names[k], names[k + 1]
                        joined = [f"{a} {b}"]
                        if b[:1].islower():  # the comma read for a letter: the one name of the journal's that close
                            joined += [a + b] + difflib.get_close_matches(a + b, frequent, n=1, cutoff=0.85)
                        for j in joined:
                            if known[j] >= 3 and known[j] > max(known[a], known[b]) and (not best or known[j] > best[0]):
                                best = (known[j], k, [j], 2, f"{a}, {b} as {j}")
                else:  # two names run together
                    for k, n in enumerate(names):
                        parts = n.split(" ", 1)
                        if len(parts) == 2 and known[n] <= 1 and min(known[parts[0]], known[parts[1]]) >= 3:
                            score = min(known[parts[0]], known[parts[1]])
                            if not best or score > best[0]:
                                best = (score, k, parts, 1, f"{n} as {parts[0]}, {parts[1]}")
                if not best:
                    break
                _, k, new, width, said = best
                names[k : k + width] = new
                done.append(said)
            if len(names) == count and done:
                t["names"] = names
                notes += done
        if notes:
            v["notes"].append("names mended against the journal's other tallies: " + "; ".join(notes))
            v["checks"] = check(v)
            mended += 1
    return mended


def tesseract_text(ocr_dir: Path):
    """A page's text as Tesseract read it into the OCR cache (``azlex_tools.ocr.ocr``: ``pNNNN.txt``, its paragraphs set
    apart by blank lines), for a scan whose text layer is thin or garbled (1977-1986: "House Bill ZIHO", "NAYS Z");
    the text layer (``scan_text``) where the cache lacks the page."""

    def text(page) -> str:
        p = ocr_dir / f"p{page.number + 1:04d}.txt"
        # the page's last blank lines are no paragraph's end: a title runs on over the page
        return p.read_text(encoding="utf-8", errors="replace").rstrip() + "\n" if p.exists() else scan_text(page)

    return text


_TALLY_WORD_1947 = r"(?:Ayes|Nays|Noes|Not\s+[Vv]oting|Absent|Excused|AYES|NAYS|NOES|NOT\s+VOTING|ABSENT|EXCUSED)\b"


def tidy_1947(rows: list[tuple[int, str | None, str | None, str]]) -> list[tuple[int, str | None, str | None, str]]:
    """The 1947-1956 journals' tallies as Tesseract reads them, set right before ``parse``: a speck before a tally's
    word ("~ Nays: Allen, ...", 1952 House), "Not Voting:" in capitals (1954 House), and the count after the dash read
    with a letter in it ("Wilkinson—a3", "Tshudy—a8." for "—3", "—8")."""
    out = []
    for page, day, sess, s in rows:
        # a page's running head the OCR misread past ``_RUNNING`` ("JOURNAL OF THE HOUSE [7%] 73", 1951 House p. 373):
        # no line of the text, so a list it fell inside runs on over it
        if len(s) < 50 and re.match(r"^(?:\d{1,4}\s+)?JOURNAL\s+OF\s+THE\s+(?:HOUSE|SENATE)\b(?!\s+[a-z])", s):
            continue
        # a scan's specks read as marks between a table's names ("- Bollinger ~*~ Herron", "Carpenter } : Hunt", ". .",
        # 1949 Senate p. 89): not words; a line of specks alone is no line (a blank would end the list)
        if s and not re.search(r"[—–]\s*\d", s):
            t = re.sub(r"\s+", " ", re.sub(r"(?<!\S)[^\w\s(]{1,3}(?!\S)", " ", s)).strip()
            if not t:
                continue
            s = t
        s = re.sub(rf"^[~\-•·'\"`*_.,:;|]+\s*(?={_TALLY_WORD_1947})", "", s)
        s = re.sub(r"^Not\s+Voting\b", "Not voting", s)
        s = re.sub(r"^(Nay|Aye)\s*:", r"\1s:", s)  # "Nay: Gilbert—1." (a tally of one, 1947 House p. 150)
        # the colon read as a semicolon, stop or comma: "Absent; Allen, Cummard, ..." (1951 House p. 666), "Ayes, Abels"
        s = re.sub(r"^(Ayes|Nays|Noes|Absent|Excused|Not voting)\s*[;.,‘’']\s*(?=[A-Z][a-z])", r"\1: ", s)
        s = re.sub(r"^Aves\s*:", "Ayes:", s)  # "Aves: Abels, Bagnall, ..." (1955 House, second special session p. 178)
        # "Deceased: Riley—1." (1952 House p. 658, the day the Speaker announced his death): the seat vacant
        s = re.sub(r"^Deceased\s*:", "VACANT:", s)
        # "..., Wim-" / "berly, Mr. Speaker pro tempore—48.": a name in the list, not three words of prose (``_PROSE``)
        s = re.sub(r"\b(Speaker|President)\s+pro\s+tem(?:pore)?\b", r"\1 Pro Tempore", s)
        s = re.sub(
            r"(?<=[A-Za-z)])\s*[—–-]+\s*[Il](\d?)\s*\.?\s*$", lambda m: "—" + (m.group(1) or "1") + ".", s
        )  # "Ong—I1", "—l."
        # (and "Mr. Speaker-=686", "Willis-?5": a mark read with the dash; the digits left for the names to weigh)
        s = re.sub(r"(?<=[A-Za-z)])\s*[—–-]+\s*(?:[^\w\s.]|[a-zA-Z]){1,2}\s*(\d{1,3})\s*\.?\s*$", r"—\1.", s)
        out.append((page, day, sess, s))
    return out


def reflow_tsv(tsv: str) -> str:
    """A page's text rebuilt from Tesseract's word boxes (the cache's ``pNNNN.tsv.gz``) in the page's own order: each
    printed line top to bottom, its words left to right, a blank line where the gap above a line is wider than a line.
    Tesseract's text follows its blocks, so a table set in columns comes out a column at a time ("Cook" / "Giss" /
    "Herron" / ... before "AYES", 1954 Senate p. 344) and a running head can land inside a list ("Chrisi08 JOURNAL OF
    THE HOUSE", 1947 House); read by its rows, "AYES" / "Cook Prochnow Spikes" / "Giss Simer Sullivan" is the table."""
    import statistics

    words = []
    for row in tsv.splitlines()[1:]:
        c = row.split("\t")
        if len(c) < 12 or c[0] != "5" or not c[11].strip():
            continue
        left, top, width, height = (int(x) for x in c[6:10])
        words.append((top + height / 2, left, height, c[11]))
    if not words:
        return ""
    h = statistics.median(w[2] for w in words) or 1
    lines: list[list] = []  # [centre, [words]]
    for w in sorted(words):
        if lines and abs(w[0] - lines[-1][0]) <= 0.55 * h:
            lines[-1][1].append(w)
            lines[-1][0] = statistics.mean(x[0] for x in lines[-1][1])
        else:
            lines.append([w[0], [w]])
    # a paragraph opens with its first line indented (the journals set no space between paragraphs): a blank line
    # before it, as before a line the space above sets apart
    lefts = sorted(min(x[1] for x in ws) for _, ws in lines)
    margin = lefts[len(lefts) // 4] if lefts else 0
    out, prev = [], None
    for centre, ws in lines:
        left = min(x[1] for x in ws)
        text = " ".join(x[3] for x in sorted(ws, key=lambda x: x[1]))
        # (a line of prose: not a row of a table of names, set in from the margin too)
        indented = 1.2 * h < left - margin < 6 * h and len(text) > 45
        if prev is not None and (centre - prev > 2.1 * h or indented):
            out.append("")
        out.append(text)
        prev = centre
    return "\n".join(out) + "\n"


def tsv_text(ocr_dir: Path):
    """A page's text as ``reflow_tsv`` rebuilds it from the cache's word boxes (1947-1956), else Tesseract's text, else
    the text layer (``tesseract_text``)."""
    import gzip

    fallback = tesseract_text(ocr_dir)

    def text(page) -> str:
        p = ocr_dir / f"p{page.number + 1:04d}.tsv.gz"
        if p.exists():
            got = reflow_tsv(gzip.open(p, "rt", encoding="utf-8", errors="replace").read())
            if got.strip():
                return got
        return fallback(page)

    return text


def infer_vacancy(votes: list[dict], min_votes: int = 10, share: float = 0.9) -> str | None:
    """A seat vacant from a day on that the journal does not print as VACANT, inferred from the totals: where, from a
    day on, nine in ten of a chamber's roll calls whose names agree with their counts add up to one short of the seats
    (and at least ``min_votes`` of them do), each such vote is noted "one seat vacant from <day>, inferred from the
    totals" and its add-up check dropped (1952 House: 72 seats, 71 from 1952-02-25 on). Returns the day, or None."""
    if not votes:
        return None
    n = seats(votes[0]["chamber"], votes[0].get("year"))
    if n is None:
        return None

    def total(v: dict) -> int:
        return sum(b["count"] if b["count"] is not None else len(b["names"]) for b in v["tallies"])  # as ``check`` adds

    clean = sorted(
        (v for v in votes if v.get("date") and not any("printed" in c or "names for" in c for c in v["checks"])),
        key=lambda v: v["date"],
    )
    for i, v in enumerate(clean):
        if total(v) != n - 1 or any(b["kind"] == "vacant" for b in v["tallies"]):
            continue
        after = clean[i:]
        short = [x for x in after if total(x) == n - 1]
        # (on two sitting days at least, as ``infer_vacancy_window`` asks: one day's roll calls one short are a member
        # absent and in no tally)
        if len(short) >= min_votes and len(short) >= share * len(after) and len({x["date"] for x in short}) >= 2:
            day = v["date"]
            for x in votes:
                if x.get("date") and x["date"] >= day and x["checks"] == [f"counts add up to {n - 1}, not {n}"]:
                    x["checks"] = []
                    x["notes"].append(f"one seat vacant from {day}, inferred from the totals")
            return day
    return None


def infer_vacancy_window(votes: list[dict], min_votes: int = 8, share: float = 0.8) -> tuple[str, str] | None:
    """A seat vacant for a stretch of days the journal does not print as VACANT, inferred from the totals: the longest
    run of two or more sitting days on each of which at least eight in ten of the roll calls whose names agree with their counts
    fill one seat short (``min_votes`` of them in all), before the run's last day is the journal's last. Each such vote
    is noted "one seat vacant from <day> to <day>, inferred from the totals" and its add-up check dropped (the 1967
    Senate: Senator Carpenter "deceased on February 7, 1967", John Gregovich appointed and seated after). Returns the
    first and last day, or None. ``infer_vacancy`` takes a vacancy that lasts to the journal's end."""
    if not votes:
        return None
    n = seats(votes[0]["chamber"], votes[0].get("year"))
    if n is None:
        return None

    def total(v: dict) -> int:
        return sum(b["count"] if b["count"] is not None else len(b["names"]) for b in v["tallies"])

    by_day: dict[str, list[int]] = {}
    for v in votes:
        if v.get("date") and not any("printed" in c or "names for" in c for c in v["checks"]):
            k = by_day.setdefault(v["date"], [0, 0])
            k[0] += total(v) == n - 1 and not any(b["kind"] == "vacant" for b in v["tallies"])
            k[1] += 1
    days = sorted(by_day)
    best, run = None, []
    for d in days + [None]:
        if d is not None and by_day[d][0] >= share * by_day[d][1] and by_day[d][0]:
            run.append(d)
            continue
        # (two sitting days at least: a day's roll calls one short are a member absent and in no tally, not a seat)
        if len(run) >= 2 and d is not None and sum(by_day[x][0] for x in run) >= min_votes:
            if best is None or len(run) > len(best):
                best = list(run)
        run = []
    if best is None:
        return None
    first, last = best[0], best[-1]
    for x in votes:
        if x.get("date") and first <= x["date"] <= last and x["checks"] == [f"counts add up to {n - 1}, not {n}"]:
            x["checks"] = []
            x["notes"].append(f"one seat vacant from {first} to {last}, inferred from the totals")
    return first, last


def from_scan(
    pdf: Path,
    chamber: str,
    year: int,
    session: tuple[str, str],
    url: str | None = None,
    stats: dict | None = None,
    ocr_dir: Path | None = None,
) -> list[dict]:
    """The roll calls of one session's journal as a library scanned it (an Arizona Memory Project item: its text
    layer the library's OCR, with no blank lines), each vote citing the item's ``url``; with ``ocr_dir``, as
    Tesseract read it (``tesseract_text``). ``stats`` takes the count of lines that open with AYES (``ayes_lines``),
    against which the votes read can be weighed."""
    reader = (tsv_text(ocr_dir) if year < 1957 else tesseract_text(ocr_dir)) if ocr_dir else scan_text
    rows = lines(_pymupdf().open(pdf), year, reader, session)
    if year < 1957:
        rows = tidy_1947(rows)
    votes = parse(rows, chamber, year)
    mend_names(votes)
    if infer_vacancy(votes) is None:
        infer_vacancy_window(votes)
    if stats is not None:
        stats["ayes_lines"] = sum(1 for r in rows if re.match(r"AYES\b", _scan_tally(r[3])))
    for v in votes:
        v["url"] = url
    return votes


def from_pdf(pdf: Path, node: str | None = None) -> list[dict]:
    """The roll calls of a journal; with ``node`` (its name in the reading cache, "senate-journal-2007"), a vote
    whose checks fail takes the tallies both vision-model readers agree on (``read_by``); one that adds up, the
    names both readers read alike, or one where the OCR's is plainly misread, where they give the same counts
    (``_mend``)."""
    chamber, year = Path(pdf).stem.split("-")
    doc = _pymupdf().open(pdf)
    votes = parse(lines(doc, int(year)), chamber, int(year))
    if node:
        for v in votes:
            # a vote that does not add up, or one that does with a count the OCR lost ("NAYS" / "12:" / "<Ableser"),
            # takes the readers' tallies; one that adds up keeps the OCR's, with the names both readers read alike
            unsure = v["checks"] or any(t["count"] is None and t["names"] for t in v["tallies"])
            readers: dict = {}
            if not v["measure"]:
                continue
            read_by = "+".join(READERS)
            if not (tallies := reread(v, node, readers=readers)):
                if not (v["checks"] and len(readers) == len(READERS)):
                    continue
                if (got := with_ocr(v, {r: readers[r]["tallies"] for r in READERS})) is None:
                    continue
                tallies, alone = got
                read_by += "+ocr, each tally from one whose names fill it"
                if alone:
                    read_by += "; one source: " + ", ".join(alone)
            elif not unsure:
                if (got := _mend(v["tallies"], {r: readers[r]["tallies"] for r in READERS})) is None:
                    continue
                tallies, alone = got
                if alone:  # say which names rest on one reader, not the two
                    read_by += "; one reader: " + ", ".join(alone)
            v["tallies"], v["checks"], v["read_by"] = tallies, check({**v, "tallies": tallies}), read_by
            if v["outcome_basis"] == "count":
                yes = sum(t["count"] or 0 for t in tallies if t["kind"] == "yes")
                need = passage_need(v["motion"], seats(chamber, int(year)) or SEATS[chamber])
                v["outcome"] = "passed" if yes >= need else "failed"
    return votes


def source_name(s: dict) -> str:
    """ "the House journal (2003)", "the House journal (2003), Arizona Memory Project item 38792"; a source already
    named (a file's front matter kept) as it is."""
    if s.get("name"):
        return s["name"]
    item = f", Arizona Memory Project item {s['item']}" if s.get("item") else ""
    return f"the {s['chamber'].title()} journal ({s['year']}){item}"


def render(slug: str, year: int, votes: list[dict], sources: list[dict]) -> str:
    # a day that is no calendar day ("1963-03-35") is never written: ``lines`` settles every head's day
    if bad := next((v for v in votes if v["date"] and not calendar_day(v["date"])), None):
        raise ValueError(f"{slug}: a {bad['chamber']} vote on p. {bad['page']} dated {bad['date']}, no calendar day")
    votes = sorted(votes, key=lambda v: (["senate", "house"].index(v["chamber"]), v["date"] or "", v.get("page") or 0))
    fm = {
        "kind": "floor-votes",
        "session": slug,
        "year": year,
        "version": 1,
        "source": "; ".join(source_name(s) for s in sources),
        # a kept file's sources come as its lists
        "source_url": [u for s in sources for u in (s["url"] if isinstance(s["url"], list) else [s["url"]])],
        "sha256": [h for s in sources for h in (s["sha256"] if isinstance(s["sha256"], list) else [s["sha256"]])],
        "votes": len(votes),
        "checks_failed": sum(1 for v in votes if v["checks"]),
        # the journals' "<Name> sworn in <date>": the day a member the roster gives no date for took the seat
        "sworn_in": sorted({x for s in sources for x in s.get("sworn_in") or []}),
    }
    out = [
        frontmatter.dump(fm),
        "",
        "The floor roll calls the journals print for the session (`azlex_tools.journals.journal_votes`), each with the names "
        "as printed. `check` notes a vote whose printed counts and listed names disagree, or whose counts do not "
        "fill the chamber's seats: the journal's text (OCR in the earliest years) is then in doubt.",
        "",
    ]
    for chamber in ("senate", "house"):
        mine = [v for v in votes if v["chamber"] == chamber]
        if not mine:
            continue
        out += [f"## {'Senate' if chamber == 'senate' else 'House'}", ""]
        for v in mine:
            head = " · ".join(x for x in (v["date"] or "undated", v["measure"] or "no measure", v["motion"], v["outcome"]) if x)
            out += [f"### {head}", "", f"- page: {v['page']}"]
            if v["title"]:
                out.append(f"- title: {v['title']}")
            if v["context"]:
                out.append(f"- context: {v['context'][:400]}")
            if v["order"]:
                out.append(f"- order: {v['order']}")
            if v["emergency"]:
                out.append("- emergency: yes")
            if v.get("read_by"):
                out.append(f"- read by: {v['read_by']}")
            if v.get("outcome_basis"):
                out.append(f"- outcome basis: {v['outcome_basis']}")
            if v.get("url"):
                out.append(f"- url: {v['url']}")
            for n in v["notes"]:
                out.append(f"- note: {n}")
            for b in v["tallies"]:
                count = "" if b["count"] is None else f" {b['count']}"
                out.append(f"- {b['kind']}{count}: {', '.join(b['names'])}")
            for c in v["checks"]:
                out.append(f"- check: {c}")
            out.append("")
    return "\n".join(out)


_ITEM = re.compile(r"^- ([a-z ]+?)(?: (\d+))?: ?(.*)$")


def load_session(path: Path) -> tuple[dict, list[dict]]:
    """(front matter, votes) of a ``floor-votes.md``."""
    fm, body = frontmatter.read(path)
    votes, chamber, v = [], None, None
    # the bill status pages' names (1997-2002) are whole: no county in parentheses to set apart ("Franklin L. (Jake)
    # Flake" had been read as two members, "Franklin L. (Jake)" and "Flake", on each of his votes)
    counties = "bill status" not in str(fm.get("source") or "")
    for line in body.splitlines():
        if line.startswith("## "):
            chamber = "senate" if "Senate" in line else "house"
        elif line.startswith("### "):
            parts = line[4:].split(" · ")
            date, meas, motion = parts[0], parts[1], parts[2]
            v = {
                "chamber": chamber,
                "date": None if date == "undated" else date,
                "measure": None if meas == "no measure" else meas,
                "motion": motion,
                "outcome": parts[3] if len(parts) > 3 else None,
                "title": None,
                "context": None,
                "order": None,
                "emergency": False,
                "outcome_basis": None,
                "notes": [],
                "tallies": [],
                "checks": [],
            }
            votes.append(v)
        elif v is not None and (m := _ITEM.match(line)):
            key, count, val = m.group(1), m.group(2), m.group(3)
            if key in KINDS:
                v["tallies"].append({"kind": key, "count": int(count) if count else None, "names": names(val, counties)})
            elif key == "page":
                v["page"] = int(val)
            elif key == "emergency":
                v["emergency"] = True
            elif key == "note":
                v["notes"].append(val)
            elif key == "check":
                v["checks"].append(val)
            elif key in ("title", "context", "order"):
                v[key] = val
            elif key == "outcome basis":
                v["outcome_basis"] = val
            elif key == "read by":
                v["read_by"] = val
            elif key == "url":  # the vote's own page (the bill status roll calls of 1997-2002)
                v["url"] = val
    return fm, votes


# "2003, HJ Forty-Sixth Leg, 1st RS"; a session over two years, "1979-1980, HJ Thirty-Fourth Leg, 2nd SS"; two
# sessions bound together, "1981, HJ Thirty-Fifth Leg, 5th and 6th SS" (the first's; the heads give the second's)
# "1949, HJ Nineteenth Leg, RS": a legislature's only regular session, its first
_TITLE_ITEM = re.compile(r"^(\d{4})(?:-\d{4})?, ([HS])J .*?, (?:(\d+)(?:st|nd|rd|th)(?: and \d+(?:st|nd|rd|th))? )?(RS|SS)s?\s*$")


def manifest_journals(manifest: Path, files: Path, years: range) -> list[dict]:
    """The House and Senate journals an Arizona Memory manifest lists (priority, year, kind, title, node_id, url,
    note: "2003, HJ Forty-Sixth Leg, 1st RS", "2010, SJ Forty-Ninth Leg, 7th SS") for ``years``, each with its PDF in
    ``files`` (<node_id>.pdf), its chamber, year and session."""
    import csv

    out = []
    with manifest.open(encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            if r["kind"] not in ("house journal", "senate journal") or int(r["year"]) not in years:
                continue
            m = _TITLE_ITEM.match(r["title"])
            if not m:
                print(f"{r['node_id']}: title not read: {r['title']!r}", file=sys.stderr)
                continue
            out.append(
                {
                    "chamber": "house" if m.group(2) == "H" else "senate",
                    "year": int(m.group(1)),
                    "session": (_ORDINALS[int(m.group(3) or 1) - 1], "regular" if m.group(4) == "RS" else "special"),
                    "item": r["node_id"],
                    "url": r["url"],
                    "title": r["title"],
                    "pdf": files / f"{r['node_id']}.pdf",
                }
            )
    return out


# a journal before 1997 (one chamber's roll calls of one session) is kept where fewer than this share of its roll calls
# fail their checks (the user's bar, 2026-11-22; tests/test_floor_vote_bar.py holds the ars/ tree to it)
BAR_PERCENT = 15


def over_bar(votes: list[dict], year: int) -> bool:
    """Whether one chamber's ``votes`` from a journal before 1997 fail their checks at ``BAR_PERCENT`` or more."""
    return year < 1997 and bool(votes) and 100 * sum(1 for v in votes if v["checks"]) >= BAR_PERCENT * len(votes)


def merge(
    path: Path, slug: str, year: int, votes: list[dict], srcs: list[dict], replace: bool = False
) -> tuple[str | None, dict]:
    """The session's file with a library journal's ``votes`` added: a chamber the file already holds from a journal
    is kept and the new votes for it left out; one it holds from azleg.gov's bill status pages is kept too, unless it
    holds fewer than a tenth as many votes as the journal gives (2003's one House vote): then the journal's replace
    them. A chamber from a journal before 1997 over the bar (``over_bar``) is not added, as on a first run (a file
    moved aside) as on a rerun. Returns the text to write (None where nothing is added) and, per chamber, what was
    done."""
    old, kept = [], []
    if path.exists():
        fm, old = load_session(path)
        kept = [
            {
                "name": fm["source"],
                "url": fm.get("source_url") or [],
                "sha256": fm.get("sha256") or [],
                "sworn_in": fm.get("sworn_in") or [],
            }
        ]
    done, add = {}, []
    if replace and kept:
        old, kept, done = _replaced(old, kept[0], votes, srcs)
    for chamber in ("senate", "house"):
        new = [v for v in votes if v["chamber"] == chamber]
        had = [v for v in old if v["chamber"] == chamber]
        if not new:
            continue
        if had and (f"the {chamber.title()} journal" in kept[0]["name"] or 10 * len(had) >= len(new)):
            done[chamber] = f"kept the file's {len(had)}, the journal's {len(new)} left out"
            continue
        if over_bar(new, year):
            flagged = sum(1 for v in new if v["checks"])
            done[chamber] = f"the journal's {len(new)} left out: {flagged} fail their checks, over the {BAR_PERCENT}% bar"
            continue
        if had:
            old = [v for v in old if v["chamber"] != chamber]
            done[chamber] = f"the journal's {len(new)} replace the file's {len(had)}"
        else:
            done[chamber] = f"the journal's {len(new)} added"
        add += new
    if not add:
        return None, done
    if not old:
        kept = []
    apply_thresholds(old + add, only=add)
    used = [s for s in srcs if any(v["chamber"] == s["chamber"] for v in add)]
    return render(slug, year, old + add, kept + used), done


def _replaced(old: list[dict], kept: dict, votes: list[dict], srcs: list[dict]) -> tuple[list[dict], list[dict], dict]:
    """``merge`` with ``--replace``: a chamber the file holds from the very Arizona Memory item read again is taken out
    of the file, its votes and its source (each source in the front matter one name, URL and hash, in order), so the
    item's new reading goes in as on a first run. A file whose sources do not line up so is left as it is."""
    names = str(kept["name"]).split("; ")
    urls, shas = list(kept["url"]), list(kept["sha256"])
    done: dict = {}
    if not (len(names) == len(urls) == len(shas)):
        return old, [kept], {"replace": "the file's sources do not line up; kept"}
    for chamber in ("senate", "house"):
        if not any(v["chamber"] == chamber for v in votes):
            continue
        items = {str(s["item"]) for s in srcs if s["chamber"] == chamber and s.get("item")}
        mine = [
            k
            for k, n in enumerate(names)
            if n.startswith(f"the {chamber.title()} journal")
            and re.search(r"\bitem (\d+)$", n)
            and re.search(r"\bitem (\d+)$", n).group(1) in items  # pyright: ignore[reportOptionalMemberAccess]
        ]
        if not mine:
            continue
        old = [v for v in old if v["chamber"] != chamber]
        names = [n for k, n in enumerate(names) if k not in mine]
        urls = [u for k, u in enumerate(urls) if k not in mine]
        shas = [h for k, h in enumerate(shas) if k not in mine]
        done[f"{chamber} replaced"] = True
    rest = [{**kept, "name": "; ".join(names), "url": urls, "sha256": shas}] if names else []
    return old, rest, done


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("folder", type=Path, nargs="?", help="the journals' folder (data/research/journals)")
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--dry-run", action="store_true", help="print the counts, write nothing")
    ap.add_argument("--manifest", type=Path, help="an Arizona Memory manifest: read the journals it lists instead")
    ap.add_argument("--files", type=Path, help="the folder of the manifest's PDFs, <node_id>.pdf")
    ap.add_argument("--years", default="1997-2013", help="the manifest's years to read (1997-2013)")
    ap.add_argument("--out", type=Path, help="with --manifest: write each journal's votes alone here, for comparison")
    ap.add_argument("--jobs", type=int, default=1, help="with --manifest: the journals read at once")
    ap.add_argument(
        "--acts",
        type=Path,
        help="with --manifest: an azlex.sqlite whose acts table gives each session's bills, for the heading check",
    )
    ap.add_argument(
        "--replace",
        action="store_true",
        help="with --manifest: a chamber a session's file holds from an item read again is replaced by the new reading",
    )
    ap.add_argument(
        "--ocr",
        type=Path,
        help="with --manifest: read each item from this OCR cache (<dir>/<node_id>/pNNNN.txt) where it has one",
    )
    args = ap.parse_args(argv)
    if args.manifest:
        return _main_manifest(args)
    if not args.folder:
        ap.error("a journals' folder or --manifest")
    meta = {}
    if (args.folder / "journals.jsonl").exists():
        for line in (args.folder / "journals.jsonl").read_text().splitlines():
            r = json.loads(line)
            meta[Path(r["pdf"]).name] = r
    by_slug: dict[str, tuple[int, list[dict], list[dict]]] = {}
    for pdf in sorted(args.folder.glob("*-[12][0-9][0-9][0-9].pdf")):
        chamber, year = pdf.stem.split("-")
        votes = from_pdf(pdf, f"{chamber}-journal-{year}")
        r = meta.get(pdf.name) or {"url": None, "sha256": hashlib.sha256(pdf.read_bytes()).hexdigest()}
        src = {
            "chamber": chamber,
            "year": int(year),
            "url": r["url"],
            "sha256": r["sha256"],
            "sworn_in": sworn_in(_pymupdf().open(pdf)),
        }
        failed = sum(1 for v in votes if v["checks"])
        print(
            f"{pdf.name}: {len(votes)} votes, {failed} with a check, "
            f"{sum(1 for v in votes if v['motion'] == 'unknown')} motion unknown",
            file=sys.stderr,
        )
        for v in votes:
            y, got, srcs = by_slug.setdefault(v["session"], (int(year), [], []))
            got.append(v)
            if src not in srcs:
                srcs.append(src)
    if args.dry_run:
        return 0
    for slug, (year, votes, srcs) in sorted(by_slug.items()):
        raised = apply_thresholds(votes)
        if raised:
            print(f"{slug}: {raised} votes judged against a two-thirds or three-fourths requirement", file=sys.stderr)
        dirs = sorted(args.root.glob(f"*/{slug}"))
        if not dirs:
            print(f"{slug}: no session folder, {len(votes)} votes not written", file=sys.stderr)
            continue
        (dirs[0] / OUT_NAME).write_text(render(slug, year, votes, srcs), encoding="utf-8")
    return 0


def _read_journal(j: dict) -> tuple[dict, list[dict], dict, dict]:
    """One manifest journal's votes, its source and its ``from_scan`` stats."""
    stats: dict = {}
    votes = from_scan(j["pdf"], j["chamber"], j["year"], j["session"], j["url"], stats, j.get("ocr_dir"))
    src = {
        "chamber": j["chamber"],
        "year": j["year"],
        "item": j["item"],
        "url": j["url"],
        "sha256": hashlib.sha256(j["pdf"].read_bytes()).hexdigest(),
        "sworn_in": sworn_in(_pymupdf().open(j["pdf"])),
    }
    return j, votes, src, stats


def small_journals_mended(read: list[tuple]) -> None:
    """A journal of fewer than 30 roll calls (a special session's) has its names mended (``mend_names``) against the
    names its legislature's other journals of the chamber print as well as its own."""
    import collections

    def legislature(j: dict) -> int:
        return (j["year"] - 1911) // 2

    clean: dict[tuple, collections.Counter] = collections.defaultdict(collections.Counter)
    for j, votes, _, _ in read:
        for v in votes:
            for t in v["tallies"]:
                if t["count"] is not None and t["count"] == len(t["names"]):
                    clean[(legislature(j), j["chamber"], j["item"])].update(t["names"])
    for j, votes, _, _ in read:
        if len(votes) >= 30:
            continue
        others = collections.Counter()
        for (leg, chamber, item), names in clean.items():
            if leg == legislature(j) and chamber == j["chamber"] and item != j["item"]:
                others.update(names)
        if others:
            mend_names(votes, others)


def headings_checked(read: list[tuple], acts: Path | None = None) -> None:
    """Each pre-1997 journal's votes' headings set against the bill the journal names after each vote
    (``heading_check``), by the bills its session has: the heads of its journals' histories of bills (their OCR, as
    ``journal_chapters`` reads them), the acts an index's ``acts`` table gives the session (``acts``, an
    azlex.sqlite), and the tallies the histories print (``journal_tallies``)."""
    import collections
    import sqlite3

    from azlex_tools.journals import journal_chapters as jc
    from azlex_tools.journals import journal_tallies as jt

    by_session: dict[str, list[tuple]] = collections.defaultdict(list)
    for j, votes, _, _ in read:
        if j["year"] < 1997 and votes:
            by_session[votes[0]["session"]].append((j, votes))
    enacted: dict[str, set[str]] = collections.defaultdict(set)
    titles: dict[str, dict[str, str]] = collections.defaultdict(dict)  # slug -> bill -> its act's title
    if acts and acts.exists():
        con = sqlite3.connect(f"file:{acts}?mode=ro", uri=True)
        for slug, bill, title in con.execute(
            "SELECT session_slug, bill, title_text FROM acts WHERE bill IS NOT NULL AND year < 1997"
        ):
            enacted[slug].add(bill)
            if title:
                titles[slug][bill] = title
        con.close()
    for slug, journals in by_session.items():
        known = set(enacted.get(slug, ()))
        tallied: dict[str, dict[str, set[tuple]]] = collections.defaultdict(lambda: collections.defaultdict(set))
        for j, _ in journals:
            if not j.get("ocr_dir"):
                continue
            pages = jc.journal_pages(j["item"], j["ocr_dir"].parent)
            known |= jc.history_bills(pages, j["year"], j["chamber"])
            for x in jt.history_tallies(pages, j["year"], j["chamber"]):
                tallied[x["chamber"]][x["bill"]].add((x["yes"], x["no"], x["nv"]))
        for j, votes in journals:
            heading_check(votes, known, tallied[j["chamber"]], titles.get(slug))


def _main_manifest(args) -> int:
    """The journals an Arizona Memory manifest lists, each one session's: their votes added to the session's file
    where it lacks that chamber (``merge``), or with ``--out`` written alone (``<slug>-<chamber>.md``)."""
    lo, _, hi = args.years.partition("-")
    by_slug: dict[str, tuple[int, list[dict], list[dict]]] = {}
    found = []
    for j in manifest_journals(args.manifest, args.files or Path("."), range(int(lo), int(hi or lo) + 1)):
        if j["pdf"].exists():
            if args.ocr and (args.ocr / j["item"]).is_dir():
                j["ocr_dir"] = args.ocr / j["item"]
            found.append(j)
        else:
            print(f"{j['item']} ({j['title']}): no PDF at {j['pdf']}", file=sys.stderr)
    from concurrent.futures import ProcessPoolExecutor

    with ProcessPoolExecutor(max(1, args.jobs)) as pool:
        read = list(pool.map(_read_journal, found))
    small_journals_mended(read)
    headings_checked(read, args.acts)
    for j, votes, src, stats in read:
        print(
            f"{j['item']} ({j['title']}): {len(votes)} votes ({stats['ayes_lines']} lines open with AYES), "
            f"{sum(1 for v in votes if v['checks'])} with a check, "
            f"{sum(1 for v in votes if v['motion'] == 'unknown')} motion unknown, "
            f"{sum(1 for v in votes if not v['measure'])} no measure",
            file=sys.stderr,
        )
        for v in votes:
            y, got, srcs = by_slug.setdefault(v["session"], (j["year"], [], []))
            got.append(v)
            if src not in srcs:
                srcs.append(src)
    if args.dry_run:
        return 0
    for slug, (year, votes, srcs) in sorted(by_slug.items()):
        if args.out:
            args.out.mkdir(parents=True, exist_ok=True)
            for chamber in ("senate", "house"):
                mine = [v for v in votes if v["chamber"] == chamber]
                if mine:
                    apply_thresholds(mine)
                    text = render(slug, year, mine, [s for s in srcs if s["chamber"] == chamber])
                    (args.out / f"{slug}-{chamber}.md").write_text(text, encoding="utf-8")
            continue
        dirs = sorted(args.root.glob(f"*/{slug}"))
        if not dirs:
            print(f"{slug}: no session folder, {len(votes)} votes not written", file=sys.stderr)
            continue
        text, done = merge(dirs[0] / OUT_NAME, slug, year, votes, srcs, args.replace)
        print(f"{slug}: {done}", file=sys.stderr)
        if text is not None:
            (dirs[0] / OUT_NAME).write_text(text, encoding="utf-8")
    return 0


def _pymupdf():
    """pymupdf, imported on first use: the MCP server imports this module (through member_changes) without the
    pipeline extra that installs it (scripts/smoke_wheel.py)."""
    import pymupdf

    return pymupdf


if __name__ == "__main__":
    sys.exit(main())
