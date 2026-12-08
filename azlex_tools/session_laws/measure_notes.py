"""The Secretary of State's note printed after a measure referred to the voters (Session Laws 1913-1935).

After a measure the voters approved, the volume prints a note: who referred it, when it was filed, the election, the
votes, and the Governor's proclamation that put it in effect::

    NOTE:—The foregoing amendment was referred to the people by the Legislature, filed in the office of the
    Secretary of State, March 24, 1925, and approved by a majority of the votes cast thereon at a Special Election,
    held on September 29th, 1925. There were 11,879 votes cast for said amendment and 9,078 against, and, under the
    provisions of law, by a proclamation of the Governor, dated November 2nd, 1925, took effect on that date.
    SECRETARY OF STATE.

or, for an act that put several questions on one ballot, each question's numbers ("100—Yes—9377. 101—No—3191.").
``parse_notes`` reads them from an act's text; the index puts them on the measure's row and fills ``ballot_measures``
where the election's votes are missing (``azlex_tools.index.index_measure_notes``).
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field

from azlex_tools.session_laws import acts

# "NOTE:—", "NOTE.—", "NOTE :—", "NOTE—", "Note:—", "Note:-" (not the word "note" in running text)
_START = re.compile(r"\b(?:NOTE|Note)\s*[:.]?\s*[-—–]+|\b(?:NOTE|Note)\s*:")
# a note the volume prints with no "NOTE" before it (Laws 1935, p. 597: "The foregoing Referendum ordered by petition
# of the people, was filed in the office of the Secretary of State, June 12th, 1933 and approved by a majority ...")
_BARE_START = re.compile(
    r"\bThe\s+foregoing\s+[A-Za-z][A-Za-z ,]{2,80}?\s+(?:was|were)\s+(?:filed\s+in\s+the\s+office|referred\s+to\s+the\s+people)"
)
# the note ends at its signature: "SECRETARY OF STATE." or "JAMES H. KERBY, Secretary of State." on a line of its own
_END = re.compile(r"Secretary\s+of\s+State\s*\.?\s*(?:\n|$)", re.I)
_MAX = 1600  # a note runs to about 700 characters; the 1927 two-question note to 650

_MONTH = r"([A-Z][A-Za-z!\]]{2,9})\.?"
_DAY = r"((?-i:[0-9SOIl|]{1,2}|f))\s*(?:st|nd|rd|th|d)?"  # "fth": a day lost (1918)
_YEAR = r"((?-i:[0-9SOIl|]{4,5}))"
# "September 29th, 1925", "May 31st, 1927", "December 1,.1930", "the 5th day of November, 1912"
_DATE = rf"(?:the\s+)?(?:{_DAY}\s*\.?\s*day\s+o[ft]\s+{_MONTH}|{_MONTH}\s+{_DAY})[\s,.\-]*(?:A\.\s*D\.,?\s*)?{_YEAR}?"
_ELECTION = re.compile(rf"\bat\s+(?:a|the)\s+(general|special)\s+e[lI1|]ection\s*,?\s*(?:held\s+)?(?:on\s+)?{_DATE}", re.I)
_PROCLAIMED = re.compile(
    rf"(?:proclamation\s+of\s+the\s+Gov\s*ernor\s*,?\s*dated|proclaimed\s+by\s+the\s+Gov\s*ernor\s+on)\s+{_DATE}", re.I
)
_FILED = re.compile(rf"filed\s+in\s+the\s+office\s+of\s+the\s+Secretary\s+of\s+State\s*,?\s*{_DATE}", re.I)
_NUM = r"(\d[\d,.]{2,8}\d)"
# "There were 11,879 votes cast for said amendment and 9,078 against", "... and 20,168 votes cast against it"
_ONE = re.compile(
    rf"There\s+were\s+{_NUM}\s+(?:votes?|voters)\s+(?:cast\s+)?for\s+said\s+\w+\W*\s*and\s+{_NUM}\s+(?:votes?\.?\s+(?:cast\s+)?)?against",
    re.I,
)
# "100—Yes—9377." and "101—No—3191."
_YES = re.compile(r"\b(\d{3})\s*[—–-]+\s*Yes\s*[—–-]+\s*" + _NUM, re.I)
_NO = re.compile(r"\b(\d{3})\s*[—–-]+\s*No\s*[—–-]+\s*" + _NUM, re.I)
# the question a pair of numbers answers: "Amending Fifth Paragraph, Article 22, Constitution of Arizona:"
_LABEL = re.compile(r"((?:Amending|Repealing|Adding|Proposing)\b[^:]{5,200}?Constitution\s+of\s+Arizona)\s*:", re.I)


@dataclass
class Question:
    number: int | None  # the ballot number of "yes", where printed (or the measure's heading gives it)
    yes: int
    no: int
    label: str | None = None  # the question as the note prints it


@dataclass
class Note:
    text: str  # the note as read, whitespace collapsed
    election_kind: str | None  # "General" or "Special", as printed
    election_date: dt.date | None
    approved: bool | None  # "approved by a majority" (True), "rejected" (False)
    questions: list[Question] = field(default_factory=list)
    proclaimed: dt.date | None = None  # the Governor's proclamation, as printed
    proclaimed_year_printed: bool = True  # False: the note prints no year; the election's (or the next) is taken
    filed: dt.date | None = None
    offset: int = 0  # where the note starts in the text it was read from

    @property
    def election(self) -> str | None:
        """ "1925 Special", the way ``ballot_measures.election`` names an election."""
        if not self.election_date:
            return None
        return (
            f"{self.election_date.year} {self.election_kind.capitalize()}" if self.election_kind else str(self.election_date.year)
        )


def _int(s: str) -> int:
    return int(re.sub(r"\D", "", s))


def _digits(s: str) -> str:
    return acts._digits(s).replace("S", "5").replace("O", "0")


def _year(token: str | None, years: range) -> int | None:
    """The printed year, or where the OCR gave it a digit too many ("19380") or one misread, the one reading of it in
    ``years``."""
    if not token:
        return None
    t = _digits(token)
    if not t.isdigit():
        return None
    if len(t) == 4 and int(t) in years:
        return int(t)
    fits = {int(c) for i in range(len(t)) if len(c := t[:i] + t[i + 1 :]) == 4 and int(c) in years} if len(t) == 5 else set()
    return fits.pop() if len(fits) == 1 else None


def _date(m: re.Match, first: int, years: range) -> tuple[dt.date | None, bool]:
    """(date, year printed) from a ``_DATE`` match whose groups start at ``first``: day-of-month or month-day form."""
    g = m.groups()[first : first + 5]
    day, month = (g[0], g[1]) if g[0] else (g[3], g[2])
    name = acts._month(month or "")
    mon = acts._MONTHS.get(name.lower()) if name else None
    d = _digits(day or "")
    if not mon or not d.isdigit():
        return None, False
    year = _year(g[4], years)
    if year is None:
        return None, False
    try:
        return dt.date(year, mon, int(d)), True
    except ValueError:
        return None, False


def _month_day(m: re.Match, first: int) -> tuple[int, int] | None:
    g = m.groups()[first : first + 5]
    day, month = (g[0], g[1]) if g[0] else (g[3], g[2])
    name = acts._month(month or "")
    mon = acts._MONTHS.get(name.lower()) if name else None
    d = _digits(day or "")
    return (mon, int(d)) if mon and d.isdigit() and 1 <= int(d) <= 31 else None


def _clean(text: str) -> str:
    text = re.sub(r"(?<=[a-z])-\s+(?=[a-z])", "", text)  # "Secre- tary", "No- vember"
    text = re.sub(r"[‘’“”\"]", "", text)  # "‘said’ ‘amendment:", "a “majority"
    text = re.sub(r"(?<=\s)_(?=\s)", "", text)  # "dated _ December 14th"
    return re.sub(r"\s+", " ", text).strip()


def parse_note(text: str, volume_year: int, number: int | None = None) -> Note | None:
    """One note's text (from "NOTE" to the signature) read; ``number`` is the measure's ballot number from its heading,
    for a note of one question that prints none. None where it is no election note."""
    t = _clean(text)
    if not re.search(r"\bforegoing\b", t, re.I) or not re.search(r"\be[lI1|]ection\b", t, re.I):
        return None
    years = range(volume_year - 4, volume_year + 1)
    e = _ELECTION.search(t)
    kind = e.group(1).capitalize() if e else None
    edate = _date(e, 1, years)[0] if e else None
    if e and edate is None and kind == "General" and (y := _year(e.groups()[5], years)):
        # the day lost ("the fth day of November, 1918"): a general election's day is the law's, the Tuesday after the
        # first Monday in November
        edate = general_election_day(y)
    approved = (
        True if re.search(r"\bapproved\s+by\s+a\s+ma\s*jority", t, re.I) else False if re.search(r"\breject", t, re.I) else None
    )
    questions: list[Question] = []
    for y in _YES.finditer(t):
        n = int(y.group(1))
        no = next((x for x in _NO.finditer(t, y.end()) if int(x.group(1)) == n + 1), None)
        if no is None:
            continue
        before = t[: y.start()]
        label = list(_LABEL.finditer(before))
        questions.append(Question(n, _int(y.group(2)), _int(no.group(2)), label[-1].group(1).strip() if label else None))
    if not questions and (one := _ONE.search(t)):
        questions.append(Question(number, _int(one.group(1)), _int(one.group(2))))
    proclaimed, printed = None, True
    if p := _PROCLAIMED.search(t):
        proclaimed, printed = _date(p, 0, years)
        if proclaimed is None and edate and (md := _month_day(p, 0)) and not p.groups()[4]:
            # "dated December 14th, became a law" (1914): no year printed; the election's, or the next where the
            # month falls before the election's
            y = edate.year + (1 if md[0] < edate.month else 0)
            try:
                proclaimed, printed = dt.date(y, *md), False
            except ValueError:
                proclaimed = None
    f = _FILED.search(t)
    filed = _date(f, 0, years)[0] if f else None
    return Note(t, kind, edate, approved, questions, proclaimed, printed, filed)


def parse_notes(text: str, volume_year: int, number: int | None = None) -> list[Note]:
    """Every election note in an act's text, in order."""
    out = []
    bare = {m.start() for m in _BARE_START.finditer(text)}
    reached = 0
    for start in sorted({m.start() for m in _START.finditer(text)} | bare):
        if start < reached:  # "NOTE:—The foregoing amendment was referred ...": the words after "NOTE", one note
            continue
        body = text[start : start + _MAX]
        end = _END.search(body, 40)
        if end is None and start in bare:
            continue  # a note with no "NOTE" before it is one only where its signature ends it
        note = parse_note(body[: end.end()] if end else body, volume_year, number)
        reached = start + (end.end() if end else 40)
        if note is not None:
            note.offset = start
            out.append(note)
    return out


def general_election_day(year: int) -> dt.date:
    """The Tuesday after the first Monday of November."""
    d = dt.date(year, 11, 2)
    while d.weekday() != 1:
        d += dt.timedelta(days=1)
    return d


def ballot_number(chapter: str | None) -> int | None:
    """The "yes" number of a measure's heading: BALLOT-100-101 -> 100; none for MEASURE-n or PROP-n."""
    m = re.fullmatch(r"BALLOT-(\d{3})(?:-.*)?", chapter or "")
    return int(m.group(1)) if m else None


def totals_agree(questions: list[Question], within: float = 0.05) -> bool:
    """Two or more questions on one ballot drew about the same number of voters: their totals (yes and no) agree
    within ``within`` of the largest. A misread digit in one figure throws its total off by far more."""
    if len(questions) < 2:
        return False
    totals = [q.yes + q.no for q in questions]
    return (max(totals) - min(totals)) <= within * max(totals)
