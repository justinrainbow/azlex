"""The typed forms at the front of a bill file, read from a page's rows (``pages.rows``): what each prints about the
bill's course. Each reader returns plain values; how far each is trusted is decided by ``facts``.

* **History report** (the Senate's from 1983, the House's in 1983 and 1992-96), a computer printout::

      SENATE HISTORY REPORT / Forty-second Legislature - Second Regular Session / SB1271
      SPONSORS: BURNSB P BREWER C GNANT C ...          (P prime, C co-sponsor; 1983-92 the names alone)
      TITLE: councils; boards; committees; repeal      (NOW: the title as amended)
      SENATE FIRST READ: 01/25/96   SECOND READ: 01/30/96
      COMMITTEES: ASSIGNED COMMITTEES ACTION
      01/30/96 PE 02/07/96 (5-0-2-0) DPA              (assigned, committee, reported, its vote, its action)
      COWACTION: 02/15/96 ACTION: DPA
      THIRD READ: DATE AYES NAYS NV EXC ... / 02/21/96 27 3 0 0 Y
      TRANSMIT TO HOUSE: 02/21/96 ... TRANSMITTED TO: GOVERNOR 04/10/96 / ACTION: SIGNED 04/16/96 / CHAPTER: 190

  The 1983 printout boxes each value in brackets ("[04/25/83] ACTION [SIGNED 1", "CHAPTER [252 J").
* **Senate record** (the Senate's collection, 1975-82): a printed form, its entries typed beside dates::

      Senate Record of Senate Bill No. 1365 by Senators Hill, Kolbe ... / relating to / public officers; vacancy
      2/9/82 Introduction and first reading / 2/10 Second reading; referred to: ... / Gov 2/24 amend, do pass
      3/16 Third reading ... Ayes 21 Noes 9 Not Voting 0 / 4/9 Governor's action: Approved XXX Disapproved

* **Cover memo** (the House's collection, 1979-80): "SENATE BILL 1199 - SIGNED BY GOVERNOR / CHAPTER 168 - LAWS OF
  1979 / (INCLUDES HB 2354) / FINAL VERSION - HOUSE ENGROSSED COPY", "HOUSE BILL 2051 - HELD IN COMMITTEES".
* **House form** (the House's collection, 1976-95): "HOUSE BILL 2415 / Introduced by Representatives Kilian,
  Steffey: Carson ... / intensive probation reimbursement", then a printed status form written on by hand, which is
  left to the vision readers.

Codes (committees PE, GOVOP; actions DPA, PFCA, C&P) are kept as printed.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Sequence

# --- dates and counts ------------------------------------------------------------------------------------------------

# "02/21/96", "[04/25/83]", "(02/09/831", "0208/83" (a slash lost), "06.16/88"
_DATE = re.compile(r"(?<!\d)(\d{2})\s?(?:[/.]\s?(\d{2})\s?[/.]?|(\d{2})\s?[/.])\s?(\d{2})(?!\d)")
# "2/9/82", "2/10", "3/ 30"
_SHORT_DATE = re.compile(r"(?<![\d/])(\d{1,2})\s?/\s?(\d{1,2})(?:\s?/\s?(\d{2}))?(?![\d/])")


def full_date(text: str, years: tuple[int, ...]) -> tuple[str | None, str | None]:
    """The first MM/DD/YY in ``text`` that is a real day of one of ``years``: (ISO date, as printed)."""
    for m in _DATE.finditer(text):
        y = 1900 + int(m.group(4))
        if y not in years:
            continue
        try:
            return dt.date(y, int(m.group(1)), int(m.group(2) or m.group(3))).isoformat(), m.group(0)
        except ValueError:
            continue
    return None, None


class Years(tuple):
    """A session's years, with the day it convened (``convened``): a date printed without its year in a month before the
    convening month is the next year's."""

    convened: dt.date | None = None

    def __new__(cls, years, convened: dt.date | None = None):
        out = super().__new__(cls, years)
        out.convened = convened
        return out


def short_date(text: str, years: tuple[int, ...]) -> tuple[str | None, str | None]:
    """The first M/D or M/D/YY in ``text``, in the session's first year unless printed (a two-year session's second
    year is printed, or the month is before the session's)."""
    convened = getattr(years, "convened", None)
    for m in _SHORT_DATE.finditer(text):
        y = 1900 + int(m.group(3)) if m.group(3) else years[0]
        if not m.group(3) and convened and int(m.group(1)) < convened.month and convened.year + 1 in years:
            y = convened.year + 1  # a session convened late in a year: "1/09" after "11/12/79" is the next January
        if y not in years:
            continue
        try:
            return dt.date(y, int(m.group(1)), int(m.group(2))).isoformat(), m.group(0)
        except ValueError:
            continue
    return None, None


_COUNTS = re.compile(r"\((\d{1,2})\s?-\s?(\d{1,2})(?:\s?-\s?(\d{1,2}))?(?:\s?-\s?(\d{1,2}))?(?:\s?-\s?(\d{1,2}))?\)")


def committee_counts(text: str) -> list[int] | None:
    """A committee's vote as the report prints it: "(5-0-2-0)" (ayes, nays, absent or not voting, excused; the House
    from 1996 adds a fifth)."""
    m = _COUNTS.search(text)
    return [int(g) for g in m.groups() if g is not None] if m else None


# --- history report --------------------------------------------------------------------------------------------------

REPORT_HEAD = re.compile(r"\b(SENATE|HOUSE)\s+HISTORY\s+REPORT\b")
# the report's labels, each a row's start (the 1983 printout's "SENATE FIRST [0208/83]"; 1988's "SENATE THIRD RERD:")
_CH = r"(?:(SENATE|HOUSE)\s+)?"
REPORT_LABELS: list[tuple[str, re.Pattern]] = [
    ("sponsors", re.compile(r"^\W{0,3}SPONSOR\S*\s*:?\s*(.*)$")),
    ("title", re.compile(r"^\W{0,3}TITLE\b\s*:?\s*(.*)$")),
    ("now", re.compile(r"^\W{0,3}NOW\b\s*:?\s*(.*)$")),
    ("notations", re.compile(r"^\W{0,3}NOTATIONS?\b(.*)$")),
    ("first_read", re.compile(rf"^\W{{0,3}}{_CH}FIRST(?:\s+R\S*)?\s*:?\s*(.*)$")),
    ("second_read", re.compile(rf"^\W{{0,3}}{_CH}SECOND(?:\s+R\S*)?\s*:?\s*(.*)$")),
    ("committees", re.compile(r"^\W{0,3}(?:COMMITTEES?\s*:|ASSIGNED\s+COMMITTEE)\s*(.*)$")),
    ("cow", re.compile(r"^\W{0,3}COW\s*(?:ACTION|DATE)\S*\s*:?\s*(.*)$")),
    ("third_read", re.compile(rf"^\W{{0,3}}{_CH}THIRD\s+R\S*\s*:?\s*(.*)$")),
    ("final_read", re.compile(rf"^\W{{0,3}}{_CH}FINAL\s+(?:R\S*|PASSAGE)\s*:?\s*(.*)$")),
    ("concurrence", re.compile(rf"^\W{{0,3}}{_CH}CONCURRENCE\s*:?\s*(.*)$")),
    ("conference", re.compile(r"^\W{0,3}(?:CONFERENCE\s+COMMITTEE|(?:SENATE|HOUSE)\s+CC\b)(.*)$")),
    ("caucus", re.compile(r"^\W{0,3}MA\S*\s+CAUCUS|^\W{0,3}MI\S*\s+CAUCUS")),
    ("amendments", re.compile(r"^\W{0,3}AMENDMENT\S*(.*)$")),
]
# "TRANSMITTED TO: GOVERNOR 04/10/96", "[04/06/84] TRANSMITTED TO (COVERNOR  1" (1984's OCR)
_TRANSMIT = re.compile(
    r"TRANSMIT\S*\s+TO\s*:?\s*\W{0,2}\s*(HOUSE|SENATE|[GC6]OVERNOR|GOV\S*|SECRETARY\s+OF\s+STATE|SEC\S*\s+OF\s+STATE)"
)
# "ACTION: SIGNED 04/16/96", "[04/25/83] ACTION [SIGNED", "ACTION: LINE ITEM VETO - SIGNED 03/28/92", and as 1984's OCR
# reads it, "AUTION BGIONED", "ACTION (SIgmep."
_ACTION = re.compile(
    r"(?:^|[\]\)\s])(A[CU]?\S?TI?[O0]N)\s*:?\s*[\[\(]?\s*([A-Za-z]{4,9}\b(?:\s+(?:LAW|SIGNATURE)|\s+ITEM\s+VETO\W+SIGNED)?)"
)
ACTION_WORDS = {"SIGNED": "signed", "VETOED": "vetoed", "VETO": "vetoed", "FILED": "filed", "HELD": "held", "FAILED": "failed"}
# SIGNED and VETOED as the printouts' OCR reads them (the 1983-84 boxes' bracket often read as a letter before the word:
# "CSIGNED", "LBIONED"), each the whole word as it stands in the OCR, case aside: every one seen after ACTION on a
# report page, save those too far gone to tell ("IONE", "ENED", "BINED") and those that are another word ("SINE", "LINE",
# "FISHED", "SHOULD") or could be another action ("CBTONED", "TIONED", "STONED", "RETON"); "SIGN" and "SIGH" are the
# word cut short by its box, and "SIeHeD" is SIGNED (HELD is no Governor's action)
_SIGNED_MISREADS = (
    "SIGHED SIEHED CSIGNED ISIGNED ESIGNED TSIGNED USIGNED BIGNED IBIGNED EBIGNED LBIGNED CBIGNED HBIGNED HBIGNEY GIGNED "
    "LGIGNED IGIGNED QIGNED CQIGNED LQIGNED UOIGNED LOIGNED LOIGINED USTGINED SICNED SECNED OICNED EBICNED LBICNED "
    "SIGN SIGH SIGNER GNED SLGNED BLGNED LBLGNED SBLGNED LSLGNED LSLIGNED STGNED SHGNED SIGNE SIGMEP SLGNEP ISIGNEP "
    "IGNED BIONED LBIONED UBIONED QIONED ABIONED BGIONED EBIONED EEIONED EIONED IBIONED ISIONED LGIONED LSIONED SIONED "
    "BIENED ABIENED BBIENED IBIENED UBIENED ASIENED SIENED BIBNED ABIBNED BBIBNED LBIBNED TBIDNED UDIDNED"
)
_VETOED_MISREADS = "YETOED CVETOED CVETQED CYETOED HVETOED IVETOED KVETOED INETOED NETOED VETQED"
ACTION_MISREADS: dict[str, str] = {w: "signed" for w in _SIGNED_MISREADS.split()} | {
    w: "vetoed" for w in _VETOED_MISREADS.split()
}


def action_word(word: str) -> str | None:
    """The Governor's action a word is: one of ``ACTION_WORDS`` (or a misread of one listed in ``ACTION_MISREADS``),
    the whole word exactly, case aside. None for any other word: "ASSIGNED" is not SIGNED, "FINAL" not FILED, and an
    unreadable "CBTONED" is no action at all."""
    first = re.sub(r"[^A-Z]", "", (word.split() or [""])[0].upper())
    if first in ("WITHOUT", "BECAME"):
        return "law without signature"
    if re.sub(r"[^A-Z]", "", word.upper()) == "LINEITEMVETOSIGNED":
        return "signed"  # 1992's "LINE ITEM VETO - SIGNED": signed, some items vetoed
    return ACTION_WORDS.get(first) or ACTION_MISREADS.get(first)


_CHAPTER = re.compile(r"^\W{0,3}CHAPTER\s*:?\s*\W{0,2}\s*([0-9lIO]{1,3})\b")
_BILL = re.compile(r"^\W{0,3}([HS])\s?([BCJMR]{1,2})\s?(\d{4})\b")
# a tally row: its date, then ayes, nays, not voting, excused
_TALLY = re.compile(r"^\W{0,3}(\S{6,10})\s+(\d{1,2})\s+(\d{1,2})\s+(\d{1,2})(?:\s+(\d{1,2}))?\b(.*)$")
SEATS = {"senate": 30, "house": 60}


def _label(row: str) -> tuple[str | None, re.Match | None]:
    for name, rx in REPORT_LABELS:
        if m := rx.match(row):
            return name, m
    return None, None


def is_report(rows: Sequence[str]) -> bool:
    head = rows[:12]
    if any(REPORT_HEAD.search(r) for r in head):
        return True
    names = {_label(r)[0] for r in rows[:40]} - {None}
    return len(names & {"sponsors", "title", "first_read", "committees", "third_read"}) >= 3


def is_report_continuation(rows: Sequence[str]) -> bool:
    """A report's next page: its first rows are the report's labels or its last lines."""
    head = rows[:8]
    if any(REPORT_HEAD.search(r) for r in head):
        return False
    hits = sum(1 for r in head if _label(r)[0] or _TRANSMIT.search(r) or _ACTION.search(r) or _CHAPTER.match(r))
    return hits >= 2


def _sponsor_row(row: str, years: tuple[int, ...]) -> bool:
    """A row of the sponsors' names running on: capitals, no date, no lower-case word."""
    return not full_date(row, years)[0] and not re.search(r"\b[a-z]{3,}", row) and bool(re.search(r"[A-Z]{3,}", row))


def _names(text: str | list[str]) -> list[dict]:
    """The report's sponsor names: "BURNSB P BREWER C GNANT Cc" (each marked P or C, 1993 on), "DOUGHERTY  ALSTON"
    (the names alone), "[KUNASEK LINDEMAN 1" (1983's box). Given rows, a name ends with its row."""
    rows = [text] if isinstance(text, str) else text
    toks: list[str] = []
    for r in rows:
        toks += [t for t in re.split(r"\s+", re.sub(r"[\[\]{}()|_]", " ", r)) if t] + ["\n"]
    out: list[dict] = []
    marked = any(t in ("P", "C", "Cc") for t in toks)
    cur: list[str] = []
    for t in toks:
        if t == "\n":
            if cur:
                out.append({"name": " ".join(cur), "role": None})
                cur = []
            continue
        if t in ("P", "C", "Cc", "c") and cur:
            out.append({"name": " ".join(cur), "role": "prime" if t == "P" else "cosponsor"})
            cur = []
            continue
        if not re.fullmatch(r"[A-Z][A-Z'.-]{1,}|[A-Z]\.?|DE|LA|MC\w*", t):
            if cur:
                out.append({"name": " ".join(cur), "role": None})
                cur = []
            continue
        if marked:
            cur.append(t)  # a name runs to its marker ("DE LONG P")
        else:
            out.append({"name": t, "role": None})
    if cur:
        out.append({"name": " ".join(cur), "role": None})
    names = [n for n in out if len(re.sub(r"[^A-Z]", "", n["name"])) >= 3]
    for i, n in enumerate(names):
        n["position"] = i + 1
        if n["role"] is None:
            n["role"] = "sponsor"
    return names


def history_report(rows: Sequence[str], years: tuple[int, ...]) -> dict:
    """A history report's facts, as printed: the bill, sponsors, title (and the amended title), events, and its last
    lines (transmitted, the Governor's action, chapter).

    Where Tesseract lost the labels' column (the House's 1996 reports print it faint), the rows are read by their
    place: the marked names (``P``, ``C``) under the bill, the short title in lower case under them, a date alone
    before the first committees (the first reading) and after them (the second), each block of committees one
    chamber's (the bill's own, then the other's), and a tally under its column heads: AMEND among them on a third
    reading, EMER without AMEND on a final reading, neither on a concurrence."""
    out: dict = {"form": "history report", "events": [], "sponsors": []}
    for r in rows[:6]:
        if m := REPORT_HEAD.search(r):
            out["report_chamber"] = m.group(1).lower()
        if (m := _BILL.match(r)) and "bill" not in out:
            out["bill"] = f"{m.group(1)}{m.group(2)}{int(m.group(3))}"
    origin = "senate" if (out.get("bill") or out.get("report_chamber", "senate")[0].upper())[0] == "S" else "house"
    other = "house" if origin == "senate" else "senate"
    chamber = origin
    blocks = 0  # committee blocks seen: the first is the bill's own chamber's
    section = None
    sponsor_text: list[str] = []
    title_text: list[str] = []
    now_text: list[str] = []
    labelled = {"sponsors": False, "title": False}
    pending_tally: tuple[str, str | None] | None = None  # (event, chamber) waiting for its row
    after_committees = False

    def event(kind: str, date: str | None, printed: str | None, **kw) -> None:
        out["events"].append({"event": kind, "chamber": kw.pop("chamber", chamber), "date": date, "printed": printed, **kw})

    for i, row in enumerate(rows):
        if REPORT_HEAD.search(row) or _BILL.match(row) and i < 6:
            continue
        name, m = _label(row)
        t = _TRANSMIT.search(row)
        a = _ACTION.search(row)
        if a and action_word(a.group(2)) in (None, "held", "failed") and not _TRANSMIT.search(row):
            a = None  # "ACTION: DPA", "ACTION: RETAINED": the Committee of the Whole's
        c = _CHAPTER.match(row)
        heads = _TALLY_HEAD.search(row)
        if name is None and _ASSIGNED.search(row):
            name, m = "committees", None
        if name is None and heads and not (t or a or c):
            kind = "third reading" if "AMEND" in row else "final reading" if "EMER" in row else "concurrence"
            ch = chamber if kind == "third reading" else origin
            pending_tally = (kind, ch)
            section = None
            continue
        if name is None and not (t or a or c):
            if section == "sponsors" and _sponsor_row(row, years):
                sponsor_text.append(row)
                continue
            if section == "title" and not full_date(row, years)[0] and not _MARKED.search(row):
                if labelled["title"] or re.match(r"^\W?[a-z]", row):
                    title_text.append(row)
                    continue
            if section in ("sponsors", "title"):
                section = None
            if section == "now":
                now_text.append(row)
                continue
            if pending_tally is not None:
                if _tally_row(row, years, out, *pending_tally):
                    pending_tally = None
                    continue
                if _is_committee_row(row, years):
                    pending_tally = None  # the next block's committees: the tally's own row was misread
            cow = _COW_ACTION.match(row)
            if cow:  # "02/05/96 ACTION: DPA": the Committee of the Whole's action, its label lost
                date, printed = full_date(row, years)
                if date:
                    event("committee of the whole", date, printed, action=cow.group(1))
                section = None
                continue
            if section == "committees" and _committee_row(row, years, out, chamber):
                after_committees = True
                continue
            # the labels lost: the rows by their place
            if not labelled["sponsors"] and not sponsor_text and blocks == 0 and _MARKED.search(row):
                sponsor_text.append(row)
                section = "sponsors"
                continue
            if (
                not labelled["title"]
                and not title_text
                and blocks == 0
                and re.match(r"^\W?[a-z][a-z]{2,}", row)
                and not full_date(row, years)[0]
            ):
                title_text.append(row)
                section = "title"
                continue
            date, printed = full_date(row, years)
            if date and re.fullmatch(r"\W*\S{6,10}\W*", row) and blocks <= 1:
                kind = "first reading" if blocks == 0 else "second reading" if after_committees else None
                if kind and not any(e["event"] == kind and e["chamber"] == chamber for e in out["events"]):
                    event(kind, date, printed, basis="place")
                section = None
            continue
        if t:
            to = t.group(1).split()[0].lower()
            to = "governor" if to[1:].startswith("ov") else to
            date, printed = full_date(row, years)
            event("transmitted", date, row.strip(), to="secretary of state" if to.startswith("sec") else to)
            if to in ("house", "senate"):
                chamber = to
            section = None
            continue
        if a and name != "cow":
            date, printed = full_date(row, years)
            kind = action_word(a.group(2)) or "unknown"
            event("governor", date, row.strip(), action=kind, chamber="governor")
            out["action"] = {"value": kind, "date": date, "printed": row.strip()}
            section = None
            continue
        if c:
            n = re.sub(r"[lI]", "1", c.group(1)).replace("O", "0")
            if int(n) > 0:  # "CHAPTER: 000", the printout's empty box
                out["chapter"] = {"value": int(n), "printed": row.strip()}
            section = None
            continue
        rest = (m.group(m.lastindex) if m and m.lastindex else "") or ""
        named = m.group(1) if m and name in ("first_read", "second_read", "third_read", "final_read", "concurrence") else None
        if named:
            chamber = named.lower()
        section = name
        if name in labelled:
            labelled[name] = True
        if name == "sponsors":
            sponsor_text.append(rest)
        elif name == "title":
            title_text.append(rest)
        elif name == "now":
            now_text.append(rest)
        elif name in ("first_read", "second_read"):
            date, printed = full_date(rest, years)
            kind = name.replace("_read", " reading")
            if "WAIVED" in rest and not date:
                event(kind, None, rest.strip(), action="waived")
            elif date:
                event(kind, date, printed)
        elif name == "committees":
            blocks += 1
            if not named and blocks == 2 and not any(e["event"] == "transmitted" for e in out["events"]):
                chamber = other  # the second block, its chamber's label lost
            after_committees = False
            if _committee_row(rest, years, out, chamber):
                after_committees = True
        elif name == "cow":
            date, printed = full_date(rest, years)
            act = re.search(r"(?:ACTION\s*:?\s*)?\b(DPA/SE|DPA|DP|DNP|RET\S*|HELD|FAILED)\b", rest.replace(printed or "", ""))
            if date:
                event("committee of the whole", date, printed, action=act.group(1) if act else None)
        elif name in ("third_read", "final_read", "concurrence"):
            kind = {"third_read": "third reading", "final_read": "final reading", "concurrence": "concurrence"}[name]
            if not _tally_row(rest, years, out, kind, chamber):
                pending_tally = (kind, chamber)
            continue
        pending_tally = None
    # a chapter stands only beside the Governor's action or a dated transmittal to him: the empty box of a bill held
    # reads as "[O01" or "[8 1" (1983)
    sent = any(e["event"] == "transmitted" and e.get("to") == "governor" and e.get("date") for e in out["events"])
    if "chapter" in out and not (sent or (out.get("action") or {}).get("value") in ("signed", "law without signature")):
        out["chapter_unsupported"] = out.pop("chapter")
    out["sponsors"] = _names(sponsor_text)
    out["title"] = _clean_title(" ".join(title_text))
    out["title_now"] = _clean_title(" ".join(now_text))
    if any(re.search(r"\bHeld\s+in\s+Committee", r, re.I) for r in rows):
        out["held"] = next(r.strip() for r in rows if re.search(r"\bHeld\s+in\s+Committee", r, re.I))
    return out


_TALLY_HEAD = re.compile(r"\bDATE\W+(?:\S+\W+)?AYES\W+NAYS\b")
_ASSIGNED = re.compile(r"^\W{0,3}(?:\S{1,3}\s+)?ASSIGNED\s+COMMITTEE")
_COW_ACTION = re.compile(r"^\W{0,3}\S{6,10}\s+ACTION\s*:?\s*(DPA/SE|DPA|DP|DNP|RETAINED|RET\S*|HELD|FAILED|PFCA?|S/E)\b")
_MARKED = re.compile(r"\b[A-Z]{3,}\s+[PC]\b")


def _clean_title(text: str) -> str | None:
    t = re.sub(r"\s+", " ", re.sub(r"[\[\]{}|]", " ", text)).strip(" :-_")
    return t if len(re.sub(r"[^A-Za-z]", "", t)) >= 4 else None


_CODE = re.compile(r"^[A-Z][A-Za-z&/]{1,9}$")
# what a committee did, as printed: none of these is a committee's code
ACTION_CODES = {
    "DP", "DPA", "DNP", "DPA/SE", "DPS", "PFC", "PFCA", "C&P", "HELD", "RETAINED", "RET", "W/D", "WD", "S/E", "SE",
    "OF", "FAILED", "Y", "N", "W", "FL", "W/FL", "DPSO", "NO", "REC",
}  # fmt: skip


def _committee_row(row: str, years: tuple[int, ...], out: dict, chamber: str | None) -> bool:
    """ "01/30/96 PE 02/07/96 (5-0-2-0) DPA", "02/03/92 FIN 02/17/92 DP (6-1-2-0)", "[02/09/83] [ED 1 [DPA 1
    [93/10/83]": assigned, committee, reported, the vote, the action, each where printed. False where the row is none."""
    text = re.sub(r"[\[\](){}|]", " ", re.sub(_COUNTS, " ", row))
    if re.search(r"ASSIGNED|COMMITTEES\s+ACTION|TAKEN\s+BY|CAUCUS", text):
        return False
    assigned, printed = full_date(text, years)
    if assigned is None or printed is None:
        return False
    at = text.find(printed) + len(printed)
    after = text[at:]
    toks = after.split()
    codes = [t.strip(":;,.") for t in toks if _CODE.match(t.strip(":;,.")) and not _DATE.match(t)]
    committee = next((t for t in codes if t.upper() not in ACTION_CODES), None)
    if committee is None:
        return False
    action = next((t for t in codes if t.upper() in ACTION_CODES and t not in ("Y", "N", "W")), None)
    reported, _ = full_date(after, years)
    out["events"].append(
        {"event": "referred", "chamber": chamber, "date": assigned, "printed": row.strip(), "committee": committee}
    )
    if reported or action:
        out["events"].append(
            {
                "event": "committee report",
                "chamber": chamber,
                "date": reported,
                "printed": row.strip(),
                "committee": committee,
                "action": action,
                "counts": committee_counts(row),
            }
        )
    return True


def _is_committee_row(row: str, years: tuple[int, ...]) -> bool:
    """A committee's row, not a floor tally's: its vote in parentheses ("(5-6-0-3-0)"), or its two dates with a code
    between ("01/20/96 RULES 02/19/96 PFC": assigned, the committee, reported), where a floor row prints its counts."""
    if committee_counts(row):
        return True
    _, printed = full_date(row, years)
    if printed is None:
        return False
    toks = re.sub(r"[\[\](){}|]", " ", row[row.find(printed) + len(printed) :]).split()
    code = toks[0].strip(":;,.") if toks else ""
    return bool(_CODE.match(code)) and code.upper() not in ACTION_CODES and bool(full_date(" ".join(toks[1:2]), years)[0])


def _tally_row(row: str, years: tuple[int, ...], out: dict, kind: str, chamber: str | None) -> bool:
    """A floor vote's row ("02/21/96 27 3 0 0 Y", "03/28/96 57 2 1 0 Y PASSED"): its date and counts. False where the
    row holds no date (the column heads) or is a committee's ("03/25/96 APPROP 03/28/96 (0-14-1-2-0) FAILED", the
    next block's first row where the tally's own date is misread): a committee row is never a floor tally. Nor is a
    row of an action ("(04/16/84) ACTION CBTONED..", the Governor's, its word unreadable)."""
    date, printed = full_date(row, years)
    if not date or _is_committee_row(row, years) or _ACTION.search(row):
        return False
    after = row[row.find(printed) + len(printed) :] if printed else row
    nums = re.findall(r"(?<![\d/])(\d{1,3})(?![\d/])", after)
    counts = [int(n) for n in nums[:4]]
    result = None
    if m := re.search(r"\b(PASSED|FAILED|ADOPTED|CONCUR\S*)\b", after):
        result = m.group(1).lower()
    ev = {"event": kind, "chamber": chamber, "date": date, "printed": row.strip(), "result": result}
    if len(counts) >= 2:
        ev["counts"] = counts
    out["events"].append(ev)
    return True


# --- Senate record ---------------------------------------------------------------------------------------------------

RECORD_HEAD = re.compile(r"Senate\s+Record\s+of\s+(House|Senate)\s+(Bill|Concurrent|Joint|Resolution|Memorial)", re.I)
_RECORD_NUMBER = re.compile(r"No\.?\s*_*\s*(\d{1,4})")
_ROW_DATE = re.compile(r"^\W{0,4}(\d{1,2})\s?/\s?(\d{1,2})(?:\s?/\s?(\d{2}))?\b\W*(.*)$")
_AYES = re.compile(r"Ayes\s*_*\s*(\d{1,2})\s*_*\s*No\S*\s*_*\s*(\d{1,2})\s*_*\s*(?:Not\s*Voting\s*_*\s*(\d{1,2}))?", re.I)


def is_senate_record(rows: Sequence[str]) -> bool:
    return any(RECORD_HEAD.search(r) for r in rows[:8])


def senate_record(rows: Sequence[str], years: tuple[int, ...]) -> dict:
    """The Senate's record of a measure (1975-82): its sponsors (a Senate measure's), title and the typed entries,
    each beside its date."""
    out: dict = {"form": "senate record", "events": [], "sponsors": []}
    head_i = next((i for i, r in enumerate(rows[:8]) if RECORD_HEAD.search(r)), 0)
    head = rows[head_i]
    h = RECORD_HEAD.search(head)
    if h and (m := _RECORD_NUMBER.search(head[h.end() :])):
        out["number"] = int(m.group(1))
        out["measure_word"] = h.group(2).lower()
    by: list[str] = []
    if m := re.search(r"\bby\s+(?:Senators?|Sen\.)?\s*(.*)$", head, re.I):
        by.append(m.group(1))
    i = head_i + 1
    while i < len(rows) and not re.match(r"(?i)^\W*relating\s+to\b", rows[i]) and len(by) and i - head_i <= 3:
        if _ROW_DATE.match(rows[i]):
            break
        by.append(rows[i])
        i += 1
    if by:
        out["sponsors"] = _plain_names(" ".join(by))
    title: list[str] = []
    rel = next((k for k in range(head_i, min(head_i + 6, len(rows))) if re.search(r"(?i)\brelating\s+to\b", rows[k])), None)
    if rel is not None:
        first = re.split(r"(?i)\brelating\s+to\.?", rows[rel], maxsplit=1)[1]
        first = re.sub(r"(?i)\bChap\S*\s*No\S*.*$", "", first)
        title.append(first)
        for r in rows[rel + 1 : rel + 4]:
            if _ROW_DATE.match(r) or re.search(r"(?i)Passed\s+by|Introduction|reading", r):
                break
            title.append(r)
    out["title"] = _clean_title(" ".join(title))
    if m := re.search(r"(?i)\bChap\S*\s*No\.?\s*_*\s*(\d{1,3})\b", " ".join(rows[: head_i + 6])):
        out["chapter"] = {"value": int(m.group(1)), "printed": m.group(0)}
    measure_chamber = "house" if re.search(r"(?i)of\s+House", head) else "senate"
    for r in rows[head_i + 1 :]:
        m = _ROW_DATE.match(r)
        if not m:
            continue
        date, printed = short_date(f"{m.group(1)}/{m.group(2)}" + (f"/{m.group(3)}" if m.group(3) else ""), years)
        text = m.group(4).strip(" |_")
        if not date or len(re.sub(r"[^A-Za-z]", "", text)) < 3:
            continue
        ev = _record_entry(text, measure_chamber)
        if ev is None:
            continue
        ev.update(date=date, printed=r.strip())
        if reported := ev.pop("reported", None):  # "3/10 Gov 3/18 do pass": referred the 10th, reported the 18th
            when, _ = short_date(reported, years)
            if when:
                out["events"].append({"event": "referred", "chamber": "senate", "committee": ev["committee"],
                                      "date": date, "printed": r.strip()})  # fmt: skip
                ev["date"] = when
        if a := _AYES.search(text):
            ev["counts"] = [int(x) for x in a.groups() if x is not None]
        out["events"].append(ev)
        if ev["event"] == "governor":
            out["action"] = {"value": ev["action"], "date": date, "printed": r.strip()}
    return out


def _record_entry(text: str, measure_chamber: str) -> dict | None:
    """One typed entry of the Senate record, by its printed words."""
    low = text.lower()
    if "governor" in low:
        x = re.search(r"Approved\s*(X{2,}|x{2,})|(X{2,}|x{2,})\s*Approved", text)
        v = re.search(r"Disapproved\s*(X{2,}|x{2,})", text)
        action = "vetoed" if v else "signed" if x else None
        if action is None:
            return None
        return {"event": "governor", "chamber": "governor", "action": action}
    if re.search(r"passed\s+by\s+house", low):
        return {"event": "third reading" if "final" not in low else "final reading", "chamber": "house", "result": "passed"}
    if re.search(r"failed.*house", low):
        return {"event": "third reading", "chamber": "house", "result": "failed"}
    if "introduction" in low or "first reading" in low:
        return {"event": "first reading", "chamber": "senate"}
    if "second reading" in low:
        return {"event": "second reading", "chamber": "senate"}
    if "rules report" in low:
        return {"event": "committee report", "chamber": "senate", "committee": "Rules", "action": text[12:].strip() or None}
    if "committee of the whole" in low:
        return {"event": "committee of the whole", "chamber": "senate", "action": text.split("--")[-1].strip() or None}
    if "third reading" in low or re.search(r"\bi?\s*Reading\s+Ayes", text):
        res = "failed" if "fail" in low else "passed" if "pass" in low else None
        return {"event": "third reading", "chamber": "senate", "result": res}
    if "final reading" in low:
        return {"event": "final reading", "chamber": "senate"}
    if "concurred" in low and "refused" not in low:
        return {"event": "concurrence", "chamber": "house" if "house concurred" in low else "senate"}
    if low.startswith("reported by committee"):
        return {"event": "committee of the whole", "chamber": "senate", "action": text[21:].strip(" :-_") or None}
    if "transmitted to house" in low or "returned to house" in low:
        return {"event": "transmitted", "chamber": "senate", "to": "house"}
    if "transmitted to governor" in low:
        return {"event": "transmitted", "chamber": "senate", "to": "governor"}
    # a committee's report: "Gov 3/ 30 amend, maj do pass", "Approp withdrawn"
    if m := re.match(
        r"^([A-Z][A-Za-z&,. ]{1,24}?)\s+(?:(\d{1,2}\s?/\s?\d{1,2})\s+)?((?:amend|do\s+pass|maj|min|held|withdrawn|do\s+not)\b.*)$",
        text,
    ):
        return {
            "event": "committee report",
            "chamber": "senate",
            "committee": m.group(1).strip(" ,."),
            "action": m.group(3).strip(),
            "reported": m.group(2),
        }
    return None


# a house form's "Introduced by Mr. Lindman of District 5 by request": the district's number lost to the OCR, its word
# read as a name ("Dist", "District by request") or run on after one ("Lindman of Dist")
_DISTRICT_ONLY = re.compile(r"(?i)^(?:of\s+)?dist(?:rict)?\.?(?:\s+by(?:\s+request)?)?$")
# (and as the OCR reads it: "ofDistrict", "gf Dist", "Distrct", "Disteict"; a bare "Flake Dist" after a short name)
_OF_DISTRICT = re.compile(r"(?i)(?:\s+[og]f\s*|(?<=[a-z])of)dist\w{0,4}\b.*$")
_BARE_DISTRICT = re.compile(r"(?i)^(\S+(?:\s\S+)?)\s+dist\.?$")


def split_fused(name: str, surnames: set[str] | frozenset[str]) -> list[str] | None:
    """A history report's two sponsors read as one word, where the line between them was lost: two members' surnames
    run together ("BARRHINK"), or with the initial the report prints after a surname two members share between them
    ("GUTIERREZAKUNASEK": "GUTIERREZ A", Alfredo, then KUNASEK; "GUTIERREZIKUNASEK", the initial misread, still
    parts KUNASEK off). ``surnames``: the session's members' surname keys, both chambers. Only a word in capitals that
    is no member's surname, and only where it parts one way; else None ("CGCUTIERREZAKLINASEK" is left as read)."""
    word = name.strip()
    k = word.lower()
    if " " in word or not word.isalpha() or not word.isupper() or k in surnames or len(k) < 6:
        return None
    ways = []
    for i in range(3, len(k) - 2):
        a, b = k[:i], k[i:]
        if a in surnames and b in surnames:
            ways.append([word[:i], word[i:]])
        if a in surnames and len(b) > 3 and b[1:] in surnames:
            ways.append([f"{word[:i]} {word[i]}", word[i + 1 :]])
    return ways[0] if len(ways) == 1 else None


def clean_sponsors(names: list[dict], surnames: set[str] | frozenset[str] = frozenset()) -> list[dict]:
    """The sponsor entries without the district fragments: an entry that is only the district's word dropped, a
    trailing " of Dist..." cut from a name ("Lindman of Dist" Lindman), two sponsors read as one word parted where
    ``surnames`` (the session's members') part it (``split_fused``; each keeps the word as printed, ``fused``), the
    rest renumbered in order."""
    out = []
    for n in names:
        name = _BARE_DISTRICT.sub(r"\1", _OF_DISTRICT.sub("", n["name"])).strip(" .,")
        if not name or _DISTRICT_ONLY.match(name) or _DISTRICT_ONLY.match(n["name"].strip(" .,")):
            continue
        parts = split_fused(name, surnames) if surnames else None
        for part in parts or [name]:
            out.append({**n, "name": part, "position": len(out) + 1, **({"fused": name} if parts else {})})
    return out


def _plain_names(text: str) -> list[dict]:
    """ "Hill, Kolbe, Pritzlaff, Runyan, Steiner", "Kilian, Steffey: Carson, Hartdegen" -> names, first listed first;
    a name after "Senators" or "Representatives" carries that chamber ("Representatives Kilian, ... Senators
    Higuera")."""
    out = []
    chamber = None
    for piece in re.split(r"(?i)\b(Senators?|Representatives?|Reps?\.|Sens?\.)\s*", text):
        if re.fullmatch(r"(?i)Senators?|Sens?\.", piece):
            chamber = "senate"
            continue
        if re.fullmatch(r"(?i)Representatives?|Reps?\.", piece):
            chamber = "house"
            continue
        for part in re.split(r"[,;:]|\band\b", piece):
            name = re.sub(r"[^A-Za-z'. -]", "", part).strip(" .-")
            if len(re.sub(r"[^A-Za-z]", "", name)) < 3 or not name[:1].isupper():
                continue
            if re.search(r"(?i)^(?:relating|introduced|by|of|the|house|senate|bill|no)$", name):
                continue
            entry = {"name": name, "role": "sponsor", "position": len(out) + 1}
            if chamber:
                entry["chamber"] = chamber
            out.append(entry)
    return clean_sponsors(out)


# --- cover memo ------------------------------------------------------------------------------------------------------

COVER = re.compile(
    r"^\W{0,3}(HOUSE|SENATE)\s+(BILL|CONCURRENT\s+RESOLUTION|JOINT\s+RESOLUTION|CONCURRENT\s+MEMORIAL|JOINT\s+MEMORIAL"
    r"|RESOLUTION|MEMORIAL)\s+(\d{3,4})\s*[-—–]+\s*([A-Z][A-Z ,.;'()/-]{3,})"
)
_COVER_CHAPTER = re.compile(r"^\W{0,3}CHAPTER\s+(\d{1,3})\s*[-—–]*\s*LAWS")


def cover_memo(rows: Sequence[str]) -> dict | None:
    """The House's cover memo (1979-80): the measure, its outcome as the clerk typed it, the chapter."""
    for i, r in enumerate(rows[:14]):
        m = COVER.match(r)
        if not m:
            continue
        phrase = re.sub(r"\s+", " ", m.group(4)).strip(" .-")
        out: dict = {"form": "cover memo", "measure_chamber": m.group(1).lower(), "number": int(m.group(3)), "phrase": phrase}
        out["measure_word"] = m.group(2).lower()
        out["outcome"] = cover_outcome(phrase)
        for r2 in rows[i + 1 : i + 6]:
            if c := _COVER_CHAPTER.match(r2):
                out["chapter"] = {"value": int(c.group(1)), "printed": r2.strip()}
            if inc := re.match(r"^\W*\(INCLUDES\s+(.*?)\)?$", r2):
                out["includes"] = inc.group(1)
            if fv := re.match(r"^\W*FINAL\s+VERSION\s*[-—–]+\s*(.*)$", r2):
                out["final_version"] = fv.group(1).strip()
        return out
    return None


def cover_outcome(phrase: str) -> str:
    p = phrase.upper()
    if "SIGNED" in p:
        return "signed"
    if "VETO" in p:
        return "vetoed"
    if "WITHOUT" in p and "SIGNATURE" in p or "BECAME LAW" in p:
        return "law without signature"
    if "FILED" in p or "SECRETARY OF STATE" in p:
        return "filed"
    if "FAILED" in p or "DEFEATED" in p:
        return "failed"
    if "HELD" in p or "NOT RECEIVED" in p or "AWAITING" in p:
        return "held"
    return "unknown"


# --- House form ------------------------------------------------------------------------------------------------------

# "HOUSE BILL 2415", "House Bil 2004 introduced by Representative Ratliff" (1977), "SENATE BILL 1024"
HOUSE_FORM_HEAD = re.compile(
    r"^\W{0,3}(HOUSE|SENATE|House|Senate|Hou\S{2}|Sen\S{3})\s+(BILL|Bil\S{0,2}|CONCURRENT|Concurrent|JOINT|Joint|RESOLUTION|"
    r"Resolution|MEMORIAL|Memorial)\b[^0-9]{0,30}?(\d{1,4})\b"
)
_INTRO_IN_HEAD = re.compile(r"(?i)\bintroduced\s+by\S*\s*(.*)$")
_INTRO = re.compile(r"(?i)^\W{0,3}Introduced\s+by\S*\s*(.*)$")
_FORM_LABEL = re.compile(
    r"(?i)^\W{0,3}(?:Senate\s+Action|House\s+Action|First\s+Reading|Second\s+Reading|Referred|Rules|Committee\s+of|"
    r"Third\s+Reading|Consent|Engross|Governor)"
)


def house_form(rows: Sequence[str]) -> dict | None:
    """The typed head of a chamber's form (1976-95): the measure, "Introduced by ..." (or the names alone, the label
    unread: "Representatives English, McConnell: Barr,") and the short title under it."""
    head_i = next((i for i, r in enumerate(rows[:6]) if HOUSE_FORM_HEAD.match(r)), None)
    if head_i is None:
        return None
    m = HOUSE_FORM_HEAD.match(rows[head_i])
    if m is None:
        return None
    in_head = _INTRO_IN_HEAD.search(rows[head_i][m.end() :])
    if in_head:  # "House Bil 2004 introduced by Representative Ratliff"
        rows = [*rows[:head_i], rows[head_i], "Introduced by " + in_head.group(1), *rows[head_i + 1 :]]
    intro_i = next((i for i, r in enumerate(rows[head_i : head_i + 5], head_i) if _INTRO.match(r) or _BY_NAMES.match(r)), None)
    if intro_i is None:
        return None
    word = m.group(1)[0].upper()
    out: dict = {"form": "house form", "measure_chamber": "house" if word == "H" else "senate", "number": int(m.group(3))}

    def left(r: str) -> str:  # the row's left column: the form's labels to the right ("Meredith,  | Rules |") cut off
        return re.split(r"\s{2,}|\s\|", r, maxsplit=1)[0].strip()

    im = _INTRO.match(rows[intro_i])
    by = [left(im.group(1) if im else rows[intro_i])]
    j = intro_i + 1
    # the names run on while a row ends in a comma and the next starts with a name ("Hermon, Herstam, ..."); the
    # short title under them is in lower case ("intensive probation reimbursement")
    while j < len(rows) and j - intro_i <= 4 and by[-1].endswith((",", ":", ";", "-")) and re.match(r"^\W?[A-Z]", rows[j]):
        by.append(left(rows[j]))
        j += 1
    out["sponsors"] = _plain_names(" ".join(by))
    title: list[str] = []
    for r in rows[j : j + 4]:
        r = left(r)
        if _FORM_LABEL.match(r):
            break
        if not re.match(r"^\W?[a-z][a-z]{2,}", r):
            if title:
                break
            continue  # a mark between the names and the title ("bee", "d form P")
        title.append(r)
        if not r.rstrip().endswith((",", ";")):
            break
    out["title"] = _clean_title(" ".join(title))
    # the readings the clerk typed on the House's record ("First Reading 1/10/77", "Second Reading 2-17-71")
    out["events"] = []
    for r in rows[:30]:
        if rm := re.match(r"(?i)^\W{0,3}(First|Second)\s*Reading\s+(\d{1,2})\s?[/-]\s?(\d{1,2})\s?[/-]\s?(\d{2})\b", r):
            kind = rm.group(1).lower() + " reading"
            if not any(e["event"] == kind for e in out["events"]):
                d, _ = full_date(f"{int(rm.group(2)):02d}/{int(rm.group(3)):02d}/{rm.group(4)}", tuple(range(1900, 2000)))
                if d:
                    out["events"].append({"event": kind, "chamber": out["measure_chamber"], "date": d, "printed": r.strip()})
    return out


_BY_NAMES = re.compile(r"^\W{0,3}(?:Representatives?|Senators?)\s+[A-Z]")
