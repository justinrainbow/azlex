"""The governor's vetoes, from the veto letters and the vetoed bills the Session Laws print.

Most volumes from 1939 on print the governor's veto letters ("BILLS VETOED", "VETO MESSAGES", from the mid-1990s
"GOVERNOR'S MESSAGES") and, until 1971, the vetoed bills themselves. The split records these pages in the volume
README as ``back_matter`` blocks and marks the bills ``vetoed``. Here the letters are cut apart where one ends and the
next begins (the "EXECUTIVE OFFICE" letterhead, a salutation, or a date at the top after a signature), and each is
read for its date, addressee, the bills it vetoes ("Today I vetoed H.B. 2162", "my veto of House Bill No. 1") and
whether it vetoes items of an appropriation ("I vetoed page 31, line 8"). Written per session as ``vetoes.md``.

    uv run python -m azlex_tools.governor.vetoes [--root ars] [--year 2017 ...]
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import cast

from azlex_tools import frontmatter
from azlex_tools.ocr.azmemory_ingest import back_matter_blocks

VERSION = 1
OUT_NAME = "vetoes.md"
KINDS = ("veto_messages", "vetoed_bills")

MONTHS: str = "January|February|March|April|May|June|July|August|September|October|November|December"
DATE = re.compile(rf"\b({MONTHS})\s+(\d{{1,2}})(?:st|nd|rd|th)?\s*[,.]?\s*(\d{{4}})")  # "March 27th, 1941"
# a month the OCR misread ("Apnil 16, 2024"): a capitalised word close to one, before a day and a year
LOOSE_DATE = re.compile(r"\b([A-Z][a-z]{2,8})\s+(\d{1,2})\s*[,.]?\s*((?:19|20)\d{2})\b")
NUMBERS = {
    w: i
    for i, w in enumerate(
        "one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
        "fifteen sixteen seventeen eighteen nineteen twenty".split(),
        1,
    )
}
# "Today I vetoed SB 1523, along with the twelve other FY2024 budget bills": vetoed bills the letter does not name
UNNAMED = re.compile(r"\balong\s+with\s+(?:the\s+)?(\w+)\s+other\b[^.]{0,80}?\bbills?\b", re.I)
# (and as the OCR reads it: "Office of the Govemor" (2004), "QFFICE OF THE GOVERNOR" (1987))
LETTERHEAD = re.compile(r"^\W*(?:EXECUTIVE\s+OFFICE|[OQ0]FFICE\s+OF\s+THE\s+GOVE(?:RN|M)OR)\W*$", re.I)
SALUTATION = re.compile(
    r"^\W*(?:Dear\s+.{2,60}?|Honorable\s+.{2,60}?|Mr\.\s+(?:President|Speaker)|Madam\s+(?:President|Speaker)"
    r"|(?:President|Speaker|Secretary)\s+[A-Z][\w.'’-]+(?:\s+[A-Z][\w.'’-]+)?)[:;,]\s*$"
)
CLOSING = re.compile(r"^\W*(?:Sincerely|Respectfully|Very\s+truly\s+yours|Yours\s+(?:very\s+)?truly|Cordially)\b", re.I)
BILL = re.compile(
    r"(?:\b(House|Senate)\s+Bil[l1!|I\]]\s+(?:No\.?\s*)?(\d{1,4})|(?<![A-Za-z])([HS$§])\.?\s?B[.,]?\s?(\d{1,4})"
    # a resolution or memorial: "House Joint Resolution 2001" (2012), "H.C.M. 2003"
    r"|\b(House|Senate)\s+(Joint|Concurrent)\s+(Resolution|Memorial)\s+(?:No\.?\s*)?(\d{1,4})"
    r"|(?<![A-Za-z])([HS])\.?\s?([JC])\.?\s?([RM])\.?\s?(\d{1,4}))\b",
    re.I,
)
# a sentence that is itself a veto: "Today, I vetoed SB 1040.", "| have vetoed HB 2254.", "I am vetoing $B1336",
# "Today I reluctantly vetoed Senate Bill 1041" (2011)
VETO_STATEMENT = re.compile(
    r"(?<![A-Za-z])[I|l1\]](?:[’']m\s+(?:also\s+)?[vy]etoing\b|\s+(?:have\s+)?(?:today,?\s+(?:(?:"
    + MONTHS
    + r")\s+\d{1,2},\s+\d{4},\s+)?|also\s+|[a-z]{4,}ly\s+)*(?:[vy]etoed|am\s+(?:also\s+)?[vy]etoing|hereby\s+[vy]eto)\b"
    # "I am forwarding with my veto, $.B. 1280" (1997)
    r"|\s+am\s+(?:forwarding|transmitting|returning)\s+(?:herewith\s+)?with(?:out)?\s+my\s+(?:veto|approval)\b,?)",
    re.I,
)  # "That is why I’m vetoing House Bill 2524" (2016); "I have today, April 21, 1979, vetoed H.B. 2172" (1979)
# the old form's own statement: "I have this day disapproved House Bill No. 14" (1942), "I am disapproving House Bill 16"
DISAPPROVE_STATEMENT = re.compile(
    r"(?<![A-Za-z])I\s+(?:have\s+)?(?:this\s+day\s+|today\s+)?disapproved\b|(?<![A-Za-z])I\s+am\s+disapproving\b", re.I
)
# "Today I vetoed the following bills: S.B. 1215; S.B. 1408; ..." (2021): the list runs on past the sentence, and the
# OCR may set one of its lines further down the letter
FOLLOWING = re.compile(r"\b(?:vetoed|vetoing|veto)\s+the\s+following\s+(?:\w+\s+)?(?:bills?|measures?)\b", re.I)
# a sentence that signs or lets a bill become law: in a letter with no veto statement, "veto" elsewhere recalls an
# earlier one ("Last year, I issued my first veto ... Today I signed SB 1248", 2016; "I am allowing House Bill 2064 to
# become law without my signature", 2006)
SIGNS = re.compile(
    r"(?<![A-Za-z])[I|l1]\s+(?:have\s+)?(?:today\s+|also\s+)*(?:signed|am\s+signing|will\s+sign|am\s+allowing"
    r"|allowed|will\s+allow)\b|\bbecome\s+law\s+without\s+(?:my\s+)?signature|\bwithout\s+my\s+signature\b"
    r"|\bExpression\s+of\s+Executive\s+Intent\b|\bArticle\s+(?:5|V),\s+Section\s+7\b",
    re.I,
)
# a letter that signs a bill, for a line-item letter's bill: also "I had the privilege to sign into law Senate Bill 1577"
# (2001)
SIGNS_INTO = re.compile(SIGNS.pattern + r"|\bsign(?:ed)?\s+into\s+law\b", re.I)
# the old form: "I am transmitting herewith Senate Bill No. 79 ... with my disapproval" (1957)
DISAPPROVES = re.compile(r"\bwith(?:out)?\s+my\s+(?:dis)?approval\b|\bdisapprov", re.I)
_BULLET = re.compile(r"^\s*(?:[e•·*o-]|\d+[.)])\s+(?=\S)")
# wording that rejects a bill, old style or new: a letter with none is no veto, however many bills it names ("Today, I
# signed H.B. 2241", 2021; "H.B. 2156 is being provided without signature", 2022; "Senate Bill 1130 is a start", 2017).
# A line-item letter signs too ("I signed into Law H.B. 2001 ... with the exception of") and says "veto".
REJECTS = re.compile(
    r"\b[vy]eto|without\s+(?:my\s+)?(?:approval|signature\s+and\s+with\s+objections)|disapprov|objections?\b"
    r"|cannot\s+(?:approve|sign)|can\s*not\s+(?:approve|sign)|not\s+approve|withhold",
    re.I,
)
_RECALLED = re.compile(
    r"\b(?:which|that|as|when|whom)\s*$|\b(?:last\s+(?:year|session|July|June|May|April)|previously|earlier"
    r"\s+this\s+year|\d{4},?|yesterday,?|same\s+reasons)\s*$",
    re.I,
)  # "Last July 2, 2007, I vetoed House Bill 2020" (2008); "Yesterday I vetoed House Bill 2006" (1984); "I vetoed
# Senate Bill 1255 for the same reasons I vetoed the identical House Bill 2235" (2008)
# a bill the letter names as approved beside the vetoed one: "incorporated in Senate Bill No. 194, which I have this day
# approved" (1941), "a duplicate of House Bill No. 85 enacted at the same session" (1948), "a companion bill to SB 86"
_COMPANION_AFTER = re.compile(
    r"^\W{0,3}(?:,\s*)?(?:which|that)\s+I\s+(?:have\s+)?(?:this\s+day\s+|also\s+|today\s+)?(?:approved|signed)"
    r"|^[^.]{0,40}\benacted\s+at\s+the\s+same\s+session"
    # "House Bill No. 27 of the First Special Session ... being “An Act relating to ...”, which act I have already
    # approved" (1942): the title runs between
    r"|^[^.]{0,300}?\bwhich\s+act\s+I\s+have\s+(?:already\s+|this\s+day\s+)?approved"
    # a veto of before: "House Bill No. 56 which I disapproved in the First Special Session" (1950)
    r"|^\W{0,3}(?:,\s*)?(?:which|that)\s+I\s+(?:have\s+)?(?:previously\s+)?(?:vetoed|disapproved)",
    re.I,
)
_COMPANION_BEFORE = re.compile(
    r"(?:duplicate\s+of|incorporated\s+in(?:to)?|companion\s+bill\s+to|(?:the\s+)?same\s+as|identical(?:\s+to)?"
    # "a measure I vetoed last year (H.B. 2112)" (1979)
    r"|\b(?:vetoed|disapproved)\s+(?:last\s+(?:year|session)|previously)\W{0,3}"
    # another letter's bill: "This veto is consistent with my actions on House Bill 2631" (2001)
    r"|consistent\s+with\s+my\s+(?:actions?|vetoe?s?)\s+on|my\s+letter\s+on)\s*$",
    re.I,
)
# the old form's subject: "I am transmitting herewith Senate Bill No. 85, being An Act ... with my disapproval" (1958)
_TRANSMITS = re.compile(
    r"\b(?:transmitting|handing|hand|return(?:ing)?|enclos\w+)\s+(?:to\s+)?(?:you\s+)?herewith\b", re.I
)  # "SB 1001, which I vetoed in May": an earlier veto
VETO_CUE = re.compile(r"\b[vy]eto", re.I)  # "Today, | yetoed H.B, 2617." (2019)
LINE_ITEM = re.compile(
    r"\b(?:line[- ]item|items?\s+of\s+appropriation|with\s+the\s+exception\s+of|item\s+veto\b"
    r"|veto\s+(?:[\w-]+\s+){0,3}appropriations?\b"  # "to veto two appropriations contained in House Bill 2208" (2001)
    r"|except\s+for\s+the\s+(?:items?|language)|sub-?\s?division\s+\d+\b[^.]{0,80}\bdisapprov)",
    re.I,
)
# "page 8, lines 1 through 6": the items a line-item letter strikes, but also a veto letter quoting the bill (SB 1201 and
# SB 1316, 2011): a line-item veto only in a letter that signs the rest, and only where the veto strikes the page ("I
# vetoed page 31, line 8"), not a letter signing House Bill 2779 that notes a typo "On page 6, line 14" (2007)
PAGE_LINE = re.compile(r"\b[vy]eto\w*\b[^.]{0,60}?\bpage\s+\d+\s*,\s*lines?\s+\d+", re.I)
# a line-item veto the letter says it cannot make: "Unfortunately, I cannot line item veto this bill" (1989), "Since I
# am precluded from line item vetoing the tax provisions, I must veto the entire bill" (2009)
NO_LINE_ITEM = re.compile(r"\b(?:cannot|can\s*not|not|precluded\s+from)\s+line[- ]item\w*(?:\s+[vy]eto\w*)?", re.I)
RUNNING = re.compile(
    r"^\s*(?:\d{1,4}\s+)?(?:LAWS\s+OF\s+ARIZONA|GOVERNOR['’]?S\s+(?:VETO\s+)?MESSAGES|VETO\s+MESSAGES|BILLS\s+VETOED"
    r"|BY\s+THE|GOVERNOR|STATE\s+OF\s+ARIZONA)(?:\s+\d{1,4})?\s*$",
    re.I,
)


def _bill(m: re.Match) -> str:
    if m.group(5) or m.group(9):  # "HJR2001", "SCM1003"
        chamber, kind, form, num = m.group(5, 6, 7, 8) if m.group(5) else m.group(9, 10, 11, 12)
        return f"{chamber[0].upper()}{kind[0].upper()}{form[0].upper()}{int(num)}"
    chamber = (m.group(1) or m.group(3))[0].upper().replace("$", "S").replace("§", "S")  # "$B1336", "§.B. 1122" (1997)
    return f"{chamber}B{int(m.group(2) or m.group(4))}"


def block_pages(vol: Path) -> list[Path]:
    """The page files of a volume's veto blocks, in order. To 1971 each letter after the first is printed in front of
    its vetoed bill, which the split files as a chapter (``vetoed: true``) outside the block: the pages from the block
    on through the last vetoed bill are read too, short of the next back-matter block. A volume with vetoed bills and
    no block is read on the page in front of the first, where its letter is."""
    fm = frontmatter.read(vol / "README.md")[0] if (vol / "README.md").exists() else {}
    blocks = back_matter_blocks(fm)
    vetoed_last = 0
    vetoed_first = 0
    for chapter in sorted((vol / "sections").glob("*/chapter.md")) if (vol / "sections").is_dir() else []:
        cfm = frontmatter.read(chapter)[0]
        if cfm.get("vetoed") and cfm.get("pages"):
            vetoed_last = max(vetoed_last, max(cfm["pages"]))
            vetoed_first = min(vetoed_first or min(cfm["pages"]), min(cfm["pages"]))
    out: list[int] = []
    for kind, lo, hi in blocks:
        if kind in KINDS:
            later = [b_lo for _, b_lo, _ in blocks if b_lo > hi]
            stop = min(later) - 1 if later else vetoed_last
            out += [n for n in range(lo, max(hi, min(vetoed_last, stop)) + 1) if n not in out]
    if not out and vetoed_first:
        # no veto block, but a vetoed bill: its letter is printed on the page in front of it (1935: Governor Moeur's
        # veto of House Bill No. 194 on p. 557, the bill from p. 558)
        out = [vetoed_first - 1]
    return [p for p in (vol / "pages" / f"p{n:04d}.md" for n in out) if p.exists()]


def letters(lines: list[tuple[str, str]]) -> list[list[tuple[str, str]]]:
    """(page, line) pairs cut into letters: a new one begins at a letterhead, or at a salutation or dated line
    once the letter before has been signed off."""
    out: list[list[tuple[str, str]]] = []
    cur: list[tuple[str, str]] = []
    signed = False
    for page, line in lines:
        starts = bool(LETTERHEAD.match(line)) or (signed and (SALUTATION.match(line) or DATE.fullmatch(line.strip(" .,"))))
        # a letter signed off ends at the next letterhead, whether or not it names a bill: "This bill doesn't do it"
        # (2016's letter on the boards bill, SB 1443) was taken for the next letter's start
        if starts and (any(VETO_CUE.search(l) or BILL.search(l) for _, l in cur) or (signed and LETTERHEAD.match(line))):
            out.append(cur)
            cur, signed = [], False
        cur.append((page, line))
        if CLOSING.match(line):
            signed = True
    if cur and any(REJECTS.search(l) for _, l in cur):
        out.append(cur)
    return out


# a day in words, as the letterheads to the 1960s print it: "October / Twenty-sixth / 1948", "March / Thirty First /
# 1949", "March twenty-fifth, 1957"
_UNITS = "first|second|third|fourth|fifth|sixth|seventh|eighth|ninth"
ORDINAL = (
    rf"(?:(?:twenty|thirty)[\s-]*(?:{_UNITS})|{_UNITS}|tenth|eleventh|twelfth|thirteenth|fourteenth|fifteenth"
    r"|sixteenth|seventeenth|eighteenth|nineteenth|twentieth|thirtieth)"
)
_ORDINAL_DAY = {
    w: i
    for i, w in enumerate(
        "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth "
        "fifteenth sixteenth seventeenth eighteenth nineteenth twentieth".split(),
        1,
    )
} | {"thirtieth": 30}
# the year may stand a few marks of OCR noise after the day ("Thirty First _ ee / 1949")
SPELLED_DATE = re.compile(
    rf"\b({MONTHS})\W+({ORDINAL})\b[^\dA-Za-z]{{0,4}}(?:[a-z_]{{1,3}}[^\dA-Za-z]{{1,4}})?((?:19|20)\d\d)\b", re.I
)
# the old volumes print each vetoed bill after its letter, closed by the day the governor disapproved it:
# "Disapproved by the Governor—April 22, 1969."
DISAPPROVED_ON = re.compile(
    rf"\bDisapproved\s+by\s+the\s+Governor\s*(?:[—–,-]|on)\s*((?:{MONTHS})\s+\d{{1,2}},?\s+\d{{4}})", re.I
)
_MY_DEAR = re.compile(r"^\W*My\s+dear\s+.{2,60}?[:;,]\s*$", re.I)


def _ordinal_day(words: str) -> int:
    """ "Twenty-sixth" -> 26, "Thirty First" -> 31, "tenth" -> 10."""
    m = re.fullmatch(r"(?:(twenty|thirty)[\s-]*)?(\w+)", words.strip().lower())
    assert m
    return {"twenty": 20, "thirty": 30, None: 0}[m.group(1)] + _ORDINAL_DAY[m.group(2)]


def dated(letter: list[tuple[str, str]]) -> tuple[str | None, str | None]:
    """A letter's date and where it was read: ``letterhead``, the lines above the salutation ("March 27th, 1941",
    "October / Twenty-sixth / 1948", "Mav 11, 2010" with its month misread); else, in the old volumes, ``disapproved``,
    the line that closes the vetoed bill printed after the letter ("Disapproved by the Governor—April 22, 1969").
    Never a date from the letter's body or its bill's text ("January 1, 1936" in a bill printed after a 1941 letter;
    an Act of Congress of December 22, 1944 cited in a 1948 letter): a letter dated none of these ways is undated
    (2007's SB 1019 letter prints "DATE" where its date would be)."""
    lines = [l for _, l in letter]
    top = next((i for i, l in enumerate(lines[:15]) if SALUTATION.match(l) or _MY_DEAR.match(l)), None)
    head = "\n".join(lines[: top if top is not None else 8])
    if DATE.search(head):
        return _date(head), "letterhead"
    if m := SPELLED_DATE.search(head):
        month = next(x for x in MONTHS.split("|") if x.lower() == m.group(1).lower())
        return f"{month} {_ordinal_day(m.group(2))} {m.group(3)}", "letterhead"
    if d := _date(head):
        return d, "letterhead"
    if m := DISAPPROVED_ON.search("\n".join(lines)):
        return _date(m.group(1)), "disapproved"
    return None, None


def letter_date(letter: list[tuple[str, str]]) -> str | None:
    """A letter's date (``dated``)."""
    return dated(letter)[0]


def _calendar_day(date: str) -> bool:
    """Whether "May 38 1982" is a day of the calendar."""
    import datetime as dt

    m = re.fullmatch(rf"({MONTHS}) (\d{{1,2}}) (\d{{4}})", date)
    if not m:
        return True
    try:
        dt.date(int(m.group(3)), MONTHS.split("|").index(m.group(1)) + 1, int(m.group(2)))
    except ValueError:
        return False
    return True


def _date(text: str) -> str | None:
    d = DATE.search(text)
    if d:
        return " ".join(d.groups())
    import difflib

    for m in LOOSE_DATE.finditer(text):
        month = [x for x in difflib.get_close_matches(m.group(1), MONTHS.split("|"), n=1, cutoff=0.6) if x[0] == m.group(1)[0]]
        if month:
            return f"{month[0]} {m.group(2)} {m.group(3)}"
    return None


def _listed(after: str) -> list[str]:
    """The bills listed straight after a veto verb: "SB 1026, SB 1028, SB 1030 and SB 1698", not a bill named
    further on ("Today I vetoed HB 2441 Instead, I call upon you to ... send HB 2561")."""
    out, end = [], None
    for m in BILL.finditer(after):
        gap = after[: m.start()] if end is None else after[end : m.start()]
        if (
            end is None
            and not re.fullmatch(r"\W{0,3}", gap)
            or end is not None
            and not re.fullmatch(r"\s*(?:,|and|,\s*and|&|;)\s*", gap)
        ):
            break
        out.append(_bill(m))
        end = m.end()
    return out


def _signed(after: str) -> list[str]:
    """The bill straight after a signing verb: "into Law H.B. 2002", "into law Senate Bill 1577", "House Bill 2011"."""
    m = re.match(r"\s*(?:into\s+law\s*,?\s*)?", after, re.I)
    rest = after[m.end() if m else 0 :]
    return _listed(rest)[:1]


def _companion(sentence: str, m: re.Match) -> bool:
    """A bill named beside the vetoed one as approved or as its twin, not vetoed itself."""
    return bool(_COMPANION_AFTER.search(sentence[m.end() :]) or _COMPANION_BEFORE.search(sentence[: m.start()]))


# Arizona's governors from the first volume that prints veto letters, as they sign, with the years they held office:
# a letter's signature is read as one of them, in office in the letter's year, or as none
GOVERNORS = (
    ("Benjamin B. Moeur", 1933, 1937),  # 1935's one letter, in front of its bill
    ("Robert T. Jones", 1939, 1941),
    ("Sidney P. Osborn", 1941, 1948),
    ("Dan E. Garvey", 1948, 1951),
    ("Howard Pyle", 1951, 1955),
    ("Ernest W. McFarland", 1955, 1959),
    ("Paul J. Fannin", 1959, 1965),
    ("Samuel P. Goddard", 1965, 1967),
    ("Jack Williams", 1967, 1975),
    ("Raul H. Castro", 1975, 1977),
    ("Wesley Bolin", 1977, 1978),
    ("Bruce Babbitt", 1978, 1987),
    ("Evan Mecham", 1987, 1988),
    ("Rose Mofford", 1988, 1991),
    ("Fife Symington", 1991, 1997),
    ("Jane Dee Hull", 1997, 2003),
    ("Janet Napolitano", 2003, 2009),
    ("Janice K. Brewer", 2009, 2015),
    ("Douglas A. Ducey", 2015, 2023),
    ("Katie Hobbs", 2023, 9999),
)
# "Sincerely," and its misreadings ("tocerely,", "Yours very wuly,")
_SIGN_OFF = re.compile(
    r"^\W*(?:\w*cerely|Respectfully|Very\s+truly|Yours\s+(?:very\s+)?\w+\W*$|Yours\s+very\s+trul|Cordially)", re.I
)
_NOT_SIGNATURE = re.compile(r"^\W*(?:cc|ce|c:|enclosure|attachment|honorable|speaker|president|secretary)\b", re.I)


def signed_by(letter: list[tuple[str, str]], year: int | None) -> str | None:
    """The governor who signed the letter: a governor's surname in the lines under its sign-off ("Sincerely,"), or on
    a "/s/" line, of a governor in office in the letter's year. A signature the OCR cannot read ("~~AMET~~" over
    "Bruce Babbitt", 1984) is read from the typed name under it; one with no name read is None, not a guess from
    the date. A Speaker's letter ("E. L. JAMESON, Speaker of the House", 1948) is no governor's."""
    import difflib

    lines = [l for _, l in letter]
    at = max((i for i, l in enumerate(lines) if _SIGN_OFF.match(l)), default=None)
    cand = []
    if at is not None:
        for l in lines[at + 1 : at + 6]:
            if _NOT_SIGNATURE.match(l) or re.search(r"\bSpeaker\b", l):
                break
            cand.append(l)
    cand += [l for l in lines if re.search(r"/\s?s\s?/|\\s\\|\(\s*s(?:igne)?d\s*\)", l, re.I)]
    for l in cand:
        words = [w.lower() for w in re.findall(r"[A-Za-z]{3,}", l)]
        for name, start, end in GOVERNORS:
            if year and not start <= year <= end:
                continue
            surname = name.split()[-1].lower()
            if any(
                w == surname or (len(surname) > 4 and difflib.SequenceMatcher(None, w, surname).ratio() >= 0.8) for w in words
            ):
                return name
    return None


def describe(letter: list[tuple[str, str]]) -> dict:
    text = "\n".join(l for _, l in letter)
    flat = re.sub(r"(?<=\d)[\]|lI](?=\W|$)", "1", " ".join(text.split()))  # "HB 244]" is HB 2441
    flat = re.sub(r"(?<=\b[HS]B \d\d)%(?=\d\b)", "8", flat)  # "HB 25%6" is HB 2586 (2023)
    flat = re.sub(r"\b(House|Senate)[.,]\s+(?=Bil)", r"\1 ", flat)  # "vetoed Senate. Bill 1014" (1983 1st special)
    # "Today I have vetoed 8.B. 1138" (1995): S read as 8, with both stops and four digits; held to the session's
    # records by check_bills (the bill must be one they have vetoed)
    s8 = [f"SB{int(n)}" for n in re.findall(r"(?<![\w.])8\.B\.\s?(\d{4})\b", flat)]
    flat = re.sub(r"(?<![\w.])8\.B\.\s?(?=\d{4}\b)", "S.B. ", flat)
    to = next((cast(re.Match[str], SALUTATION.match(l)).group(0).strip(" :;,") for _, l in letter if SALUTATION.match(l)), None)
    # The bills it vetoes are those of its veto statements ("Today, I vetoed SB 1040.", "I am vetoing SB 1336");
    # "SB 1001, which I vetoed in May" recalls an earlier veto, and "I intend to sign SB 1078" is no veto.
    sentences = re.split(r"(?<!\bNo\.)(?<=[.;:])\s+(?!\d)", flat)  # not inside "Bill No. 5" or "S.B. 1308"
    # a statement dated to another year than the letter's recalls an old veto: "for many of the same reasons I
    # vetoed Senate Bill 1511 on May 6, 2005" (2007)
    date, date_from = dated(letter)
    notes = []
    if date and not _calendar_day(date):  # "May 38, 1982" (1982's SB 1369 letter): no day of the calendar
        notes.append(f"date: printed {date}, no day of the calendar")
        date, date_from = None, None
    elif not date:
        head = [l for _, l in letter[:15]]
        notes.append(
            'date: none read, the letterhead prints "DATE" where its date would be'
            if any(re.fullmatch(r"\W*DATE\W*", l) for l in head)
            else "date: none read from the letterhead"
        )
    year = (date or "")[-4:]
    other_year = lambda x: (
        bool(year) and any(y != year for y in re.findall(rf"\b(?:{MONTHS})\.?\s+\d{{1,2}},?\s+((?:19|20)\d\d)\b", x))
    )  # a day of another year, not a fiscal year's number ("the 2025 fiscal year")
    vetoed = [
        b
        for x in sentences
        for v in VETO_STATEMENT.finditer(x)
        if not _RECALLED.search(x[: v.start()]) and not other_year(x[v.end() :])
        for b in _listed(x[v.end() :])
    ]  # the bills after the verb: "Because SB 1336 overlaps ..., I am vetoing SB 1336"
    lines = [l for _, l in letter]
    at = next((i for i, l in enumerate(lines) if FOLLOWING.search(" ".join(lines[max(0, i - 1) : i + 1]))), None)
    if (
        at is not None
    ):  # the list's lines: bill numbers only ("S.B. 1215; S.B. 1408;"), or a bullet and a bill ("e HB 2017 assured ...")
        for l in lines[at + 1 :]:
            if CLOSING.match(l) or SIGNS.search(l):  # the list is over: "Sincerely", "I have signed ... SB 1081, SB 1181"
                break
            bare = BILL.sub("", l)
            if re.fullmatch(r"[\s,;&.]*(?:and[\s,;&.]*)*", bare) and BILL.search(l):
                vetoed += [_bill(m) for m in BILL.finditer(l)]
            elif (bm := _BULLET.match(l)) and BILL.match(l[bm.end() :]):
                vetoed.append(_bill(cast(re.Match[str], BILL.match(l[bm.end() :]))))
    items = NO_LINE_ITEM.sub(" ", flat)
    line_item = bool(LINE_ITEM.search(items) or (PAGE_LINE.search(items) and SIGNS.search(items)))
    signs = bool(SIGNS_INTO.search(flat))
    of_signed = False  # the bill is the one the letter signs, with items vetoed
    no_veto = False
    if not vetoed and signs and not line_item:
        no_veto = True
    if not vetoed and not no_veto:  # the old form names the bill in the sentence that disapproves it: "I have this day
        # disapproved House Bill No. 14" (1942), else the one it transmits first ("transmitting herewith Senate Bill
        # No. 85 ... with my disapproval"). A title's ";" and ":" do not end the sentence here: "I am handing you
        # herewith House Bill No. 225, “An Act making appropriations ...: providing for ...”, which I have this day
        # approved except as to the appropriations hereinafter enumerated" (1943)
        whole = re.split(r"(?<!\bNo\.)(?<=\.)\s+(?!\d)", flat)
        vetoed = [
            b
            for x in whole
            for v in DISAPPROVE_STATEMENT.finditer(x)
            if not _RECALLED.search(x[: v.start()])
            for b in _listed(x[v.end() :])
        ]
        dis = [x for x in whole if DISAPPROVES.search(x)]
        lead = [x for x in dis if _TRANSMITS.search(x)]
        vetoed = vetoed or [_bill(m) for x in (lead[:1] or dis) for m in BILL.finditer(x) if not _companion(x, m)]
    if not vetoed and not no_veto and line_item and signs:
        # a line-item letter that signs the bill names it in the signing sentence: "Today I signed into Law H.B. 2002
        # ... with the exception of selected lines" (1992), "Today I signed House Bill 2011 ... Consistent with my
        # actions on House Bill 2006, I have exercised my line item veto authority" (2009): never a bill it recalls
        vetoed = [b for x in sentences for v in SIGNS_INTO.finditer(x) for b in _signed(x[v.end() :])][:1]
        of_signed = bool(vetoed)
    if not vetoed and not no_veto:
        # no first-person statement: the first sentence about a veto that names a bill
        first = next((x for x in sentences if VETO_CUE.search(x) and BILL.search(x)), None)
        no_veto = not first and not REJECTS.search(flat)
        vetoed = (
            []
            if no_veto
            else [_bill(m) for m in BILL.finditer(first) if not _companion(first, m)]
            if first
            else [_bill(m) for m in BILL.finditer(flat)][:1]
        )
    unnamed = UNNAMED.search(flat)
    count = unnamed.group(1).lower() if unnamed else None
    signer = signed_by(letter, int(year) if year.isdigit() else None)
    lines_all = [l for _, l in letter]
    off = max((i for i, l in enumerate(lines_all) if _SIGN_OFF.match(l)), default=None)
    if not vetoed and not count and signer is None and off is not None:
        # a letter an officer of the legislature signs is no veto: "As requested by the membership of the House, I
        # hereby ask you to convey to the House, bills vetoed by the governor ... E. L. Jameson, Speaker of the" (1948)
        if any(
            re.search(r"\bSpeaker\s+of\s+the\b|\bPresident\s+of\s+the\s+Senate\b|\bChief\s+Clerk\b", l)
            for l in lines_all[off + 1 : off + 5]
        ):
            no_veto = True
    if not any(LETTERHEAD.match(l) or SALUTATION.match(l) or _MY_DEAR.match(l) or _SIGN_OFF.match(l) for l in lines_all) and (
        re.search(r"\bBe\s+it\s+enacted\b", flat, re.I)
    ):
        # no letter: a vetoed bill printed in full, read where no letter precedes it (1969's SB 39, "Senate Bill 39 /
        # AN ACT ... Disapproved by the Governor—April 22, 1969"), which is a row of its own as printed
        no_veto = True
    return {
        "date": date,
        "date_from": date_from,
        "notes": notes,
        "to": to,
        "bills": list(dict.fromkeys(vetoed)),
        "unnamed": (int(count) if count and count.isdigit() else NUMBERS.get(count or "")) or 0,
        "line_item": line_item,
        "of_signed": of_signed,
        "read_s_as_8": s8,
        "no_veto": no_veto,
        "signer": signer,
        "pages": sorted({p for p, _ in letter}),
        "text": text,
    }


# the session's other records of its bills, to check a letter's bill number against
_SOURCES = (
    "bill-files.md",
    "floor-votes.md",
    "floor-vote-history.md",
    "session-summaries.md",
    "chapter-bill-table.md",
    "journal-bill-chapters.md",
    "bill-sponsors.md",
    "sponsors.md",
    "committee-votes.md",
    "bill-versions.md",
    "fiscal-notes.md",
    "adopted-amendments.md",
)
_BILL_ID = re.compile(r"\b([HS]B)(\d{1,4})\b")
_TABLE_BILL = re.compile(r"^\|\s*(\d+)\s*\|\s*([HS]B\d+)\s*\|", re.M)  # "| 124 | HB2288 | heading | ..."
_ACT = re.compile(r"^\s*AN\s+ACT\b", re.I | re.M)


def _heading_bill(body: str) -> str | None:
    """The bill an act's heading names, before its "AN ACT": "CHAPTER 23 (House Bill No. 27)", "CHAPTER 1 / H. B. 2001"."""
    head = []
    for line in [l for l in body.splitlines() if l.strip()][:4]:
        if _ACT.search(line) or re.search(r"\bAN\s+ACT\b", line, re.I):
            head.append(re.split(r"\bAN\s+ACT\b", line, flags=re.I)[0])
            break
        head.append(line)
    m = BILL.search(" ".join(head))
    return _bill(m) if m else None


def session_facts(session_dir: Path) -> dict:
    """What the session's other records say of its bills: ``known``, the bills they name (bill files, floor votes,
    staff summaries, the chapter tables, sponsors, committee votes); ``acts``, the bills with an act (the chapter
    tables, the journals' chapters, each act's heading); ``vetoed``, the bills a bill file or a staff summary records
    vetoed; ``covered``, the chambers ("HB", "SB") whose bills the records name enough of to say a number is none of
    the session's."""
    known: set[str] = set()
    for name in _SOURCES:
        f = session_dir / name
        if f.exists():
            known |= {f"{a}{int(b)}" for a, b in _BILL_ID.findall(f.read_text(encoding="utf-8"))}
    # each chapter's bill as the chapter tables give it and as the act's own heading does: where they disagree the
    # chapter says nothing of either bill. The journals' history can set a chapter under the entry above its own
    # (1971's "HOUSE BILL 335, ... Chapter 130.", HB 335 a bill vetoed, the act's heading "CHAPTER 130 House Bill 337"),
    # and a heading's number can be misread (1983's "CHAPTER 153 HOUSE BILL 2298" for HB 2293, HB 2298 vetoed): either
    # made a veto look overridden
    tables: dict[str, str] = {}
    for name in ("chapter-bill-table.md", "journal-bill-chapters.md"):
        f = session_dir / name
        if f.exists():
            for ch, b in _TABLE_BILL.findall(f.read_text(encoding="utf-8")):
                tables.setdefault(ch, b)
    headings: dict[str, str] = {}
    for vol in sorted(session_dir.glob("session-laws*")):
        for chapter in sorted((vol / "sections").glob("chapter-*/chapter.md")) if (vol / "sections").is_dir() else []:
            fm, body = frontmatter.read(chapter)
            if not fm.get("vetoed") and (b := _heading_bill(body)):
                headings.setdefault(chapter.parent.name.removeprefix("chapter-"), b)
    by_chapter = {
        ch: tables.get(ch) or headings[ch]
        for ch in tables.keys() | headings.keys()
        if not (ch in tables and ch in headings and tables[ch] != headings[ch])
    }
    acts = set(by_chapter.values())
    vetoed: set[str] = set()
    f = session_dir / "bill-files.md"
    if f.exists():
        vetoed |= set(re.findall(r"^## ([HS]B\d+)\n(?:(?!## ).*\n)*?- outcome: vetoed\b", f.read_text(encoding="utf-8"), re.M))
    f = session_dir / "session-summaries.md"
    if f.exists():
        vetoed |= set(re.findall(r"^## \w+ · vetoed · ([HS]B\d+)\b", f.read_text(encoding="utf-8"), re.M))
    covered = {c for c in ("HB", "SB") if sum(b.startswith(c) for b in known) >= 30}
    return {"known": known, "acts": acts, "vetoed": vetoed, "covered": covered}


def _misread(bill: str) -> list[str]:
    """The numbers a bill's would be with a 3 read as 8 or an 8 as 3 ("Senate Bill 1867" for S.B. 1367, 1991)."""
    m = re.fullmatch(r"([HS]B)(\d+)", bill)
    if not m:
        return []
    digits = m.group(2)
    at = [i for i, d in enumerate(digits) if d in "38"]
    out = []
    for k in range(1, 1 << len(at)):
        x = list(digits)
        for j, i in enumerate(at):
            if k >> j & 1:
                x[i] = "8" if x[i] == "3" else "3"
        out.append(f"{m.group(1)}{int(''.join(x))}")
    return out


def check_bills(letter: dict, facts: dict) -> None:
    """A letter's bills against the session's other records, in place. A number none of them names is a misread where
    the letter itself also names the one bill it would be with a 3 read as 8 (or 8 as 3) and the records have that
    bill vetoed ("I am today vetoing Senate Bill 1831 ... Senate Bill 1331 is bad electoral policy", 1981); else it is
    dropped, as no bill of the session. A number the session enacted is taken for the letter's other number the same
    way ("I have today vetoed House Bill 2288 ... House Bill 2238 prohibits", 1981: HB2288 is chapter 124), and is
    otherwise noted: a veto overridden, or a misread. Each change is noted in ``notes``."""
    named = {_bill(m) for m in BILL.finditer(" ".join(letter.get("text", "").split()))}
    out, notes = [], list(letter.get("notes") or [])
    for b in letter.get("bills") or []:
        chamber = b[:2]
        if b in (letter.get("read_s_as_8") or []) and not (b in facts["known"] and b in facts["vetoed"]):
            notes.append(f"{b} dropped: printed 8.B., and the session's records do not have S.B. {b[2:]} vetoed")
            continue
        if chamber not in facts["covered"]:
            out.append(b)
            continue
        if b not in facts["known"]:
            alt = [c for c in _misread(b) if c in named and c in facts["known"] and c in facts["vetoed"]]
            if len(alt) == 1:
                out.append(alt[0])
                notes.append(
                    f"{alt[0]}: printed {b} in the veto statement, a number of no bill of the session, and {alt[0]} in"
                    " the letter, a bill the session's records have vetoed"
                )
            else:
                notes.append(f"{b} dropped: the letter's number is of no bill the session's records name")
            continue
        if b in facts["acts"] and not letter.get("line_item"):
            alt = [c for c in _misread(b) if c in named and c in facts["known"] and c not in facts["acts"]]
            if len(alt) == 1:
                out.append(alt[0])
                notes.append(
                    f"{alt[0]}: printed {b} in the veto statement, a bill the session enacted, and {alt[0]} in the"
                    " letter, which it did not"
                )
                continue
            notes.append(f"{b}: the session has an act of this bill (a veto overridden, or a misread number)")
        out.append(b)
    letter["bills"] = list(dict.fromkeys(out))
    letter["notes"] = notes


# a letter whose printed date is no day, dated from another copy of the same letter, checked by hand: (session,
# bill) -> (the note the printed date gives, the date, the note that replaces it)
REVIEWED_DATES = {
    ("35th-legislature-2nd-regular-session", "SB1369"): (
        "date: printed May 38 1982, no day of the calendar",
        "May 3 1982",
        "date: printed May 38, 1982, no day of the calendar: May 3, 1982 as the bill files' copies of the letter are"
        " dated (Senate file 279473 p. 51, House file 278779 p. 53)",
    ),
    ("47th-legislature-1st-regular-session", "SB1398"): (
        "date: none read from the letterhead",
        "March 21 2005",
        'date: the letterhead reads "March 2], 2005" (vol. 2 p. 1605): March 21, 2005, the date the same FY 2006'
        " budget veto letter bears for each of the other 15 bills, printed with it on vol. 2 pp. 1599-1614",
    ),
}


def session_vetoes(session_dir: Path) -> tuple[list[dict], list[dict]]:
    """The veto letters and the vetoed bills printed in full, over the session's volumes."""
    found, bills = [], []
    for vol in sorted(session_dir.glob("session-laws*")):
        lines = []
        for p in block_pages(vol):
            body = frontmatter.read(p)[1]
            for l in body.splitlines():
                if l.strip() and not RUNNING.match(l) and not l.startswith("*(no text"):
                    lines.append((f"{vol.name}/{p.stem}", l.rstrip()))
        # a scrap with no bill and no sentence ("- BILLS VETOED / 578 ; LAWS OF ARIZONA") is a heading, not a letter
        found += [
            d
            for d in map(describe, letters(lines))
            if not d.get("no_veto") and (d.get("bills") or d.get("unnamed") or len(d.get("text") or "x" * 200) >= 200)
        ]
    year = int(session_dir.parent.name) if session_dir.parent.name.isdigit() else None
    for f in found:
        d = re.fullmatch(r"(.+ )(\d{4})", f.get("date") or "")
        # (a letterhead's year only: a date the letter cites is no misread of the session's year, "December 22, 1944"
        # in a 1948 letter)
        if (
            year
            and d
            and f.get("date_from", "letterhead") == "letterhead"
            and abs(int(d.group(2)) - year) > 1
            and sum(a != b for a, b in zip(d.group(2), str(year))) == 1
        ):
            f["date"] = f"{d.group(1)}{year} (printed {d.group(2)})"  # "April 22 1998" in the 1993 volume: one digit misread
    # a letter of the year before is a reprint: the 2006 volume prints the veto of April 22, 2005 of House Bill 2143,
    # which the 2005 volume prints too (2006's House Bill 2143 is another bill)
    found = [f for f in found if not (year and re.fullmatch(rf".+ {year - 1}", f.get("date") or ""))]
    for f in found:  # the signer of a governor in office in the letter's year, its misread year put right
        if (y := re.search(r"\b(\d{4})\b", f.get("date") or "")) and "text" in f:
            f["signer"] = signed_by([("", l) for l in f["text"].splitlines()], int(y.group(1)))
    for f in found:  # a day the letterhead misprints, read from another copy of the letter (REVIEWED_DATES)
        for b in f.get("bills") or []:
            if (fix := REVIEWED_DATES.get((session_dir.name, b))) and fix[0] in (f.get("notes") or []):
                f["date"], f["date_from"] = fix[1], "reviewed"
                f["notes"] = [n for n in f["notes"] if n != fix[0]] + [fix[2]]
    facts = session_facts(session_dir)
    for f in found:
        check_bills(f, facts)
        if (
            f.get("line_item")
            and f.get("bills")
            and not f.get("of_signed")
            and facts["acts"]
            and not set(f["bills"]) & facts["acts"]
        ):
            # a line-item veto leaves an act: a letter that vetoes a bill the session did not enact vetoes all of it,
            # whatever else it says ("with the exception of the director" in its account of the bill, 1979; "my May 28,
            # 2004 line item veto message" recalled, 2006; "Subdivision 34, Section 1, Chapter 142, Laws of 1947" in
            # the title of a bill "hereby disapproved", 1948)
            f["line_item"] = False
    found = [f for f in found if f.get("bills") or f.get("unnamed") or len(f.get("text") or "x" * 200) >= 200]
    # the vetoed bills printed in full: every volume's, once each (the loop sat inside the letters' loop and read only
    # the last volume: a bill once per letter, none where no letter was read)
    seen = set()
    for vol in sorted(session_dir.glob("session-laws*")):
        for chapter in sorted((vol / "sections").glob("*/chapter.md")) if (vol / "sections").is_dir() else []:
            fm, body = frontmatter.read(chapter)
            bill = chapter.parent.name.upper().replace("-", "")
            # a "vetoed bill" the split cut from a letter, of a bill the session enacted: "House Bill No. 27 ... which
            # act I have already approved" (1942, chapter 23)
            if fm.get("vetoed") and bill in facts["acts"] and not _ACT.search(body):
                continue
            if fm.get("vetoed") and bill not in seen:
                seen.add(bill)
                title = " ".join(l.strip() for l in body.splitlines()[1:8] if l.strip())
                m = re.search(r"\bRELATING\s+TO\s+(.+?)(?:\.|;|$)", title, re.I)
                bills.append(
                    {
                        "bill": bill,
                        "subject": m.group(1).strip() if m else None,
                        "path": str(chapter.parent.relative_to(session_dir)),
                        "pages": fm.get("pages") or [],
                    }
                )
    return found, bills


NOTE = (
    "The governor's veto letters and the vetoed bills as the session's Session Laws print them, from the pages' "
    "OCR (`azlex_tools.governor.vetoes`). A bill's number is as read: check it against the page. A vetoed bill is not "
    "law unless the legislature passed it over the veto."
)


def sort_date(date: str | None) -> tuple:
    """A letter's date ("April 15, 2025") as a sort key; an unread date last."""
    m = DATE.search(date or "")
    return (int(m.group(3)), MONTHS.split("|").index(m.group(1)), int(m.group(2))) if m else (9999,)


def render(session_dir: Path, found: list[dict], bills: list[dict]) -> str:
    fm = {
        "kind": "vetoes",
        "session": session_dir.name,
        "year": int(session_dir.parent.name),
        "version": VERSION,
        "letters": len(found),
        "bills_vetoed": sorted({b for v in found for b in v["bills"]} | {b["bill"] for b in bills}),
        "line_item_letters": sum(v["line_item"] for v in found),
        "vetoed_bills_printed": len(bills),
        "bills_vetoed_unnamed": sum(v.get("unnamed") or 0 for v in found),
    }
    out = [frontmatter.dump(fm), NOTE, ""]
    if found:
        out += [
            "## Letters",
            "",
            "| date | bills | line item | to | pages | unnamed | signer | notes |",
            "|---|---|---|---|---|---:|---|---|",
        ]
        for v in found:
            out.append(
                f"| {v['date'] or ''} | {', '.join(v['bills'])} | {'yes' if v['line_item'] else ''} | "
                f"{(v['to'] or '').replace('|', ' ')} | {', '.join(v['pages'])} | {v.get('unnamed') or ''} | "
                f"{v.get('signer') or ''} | {'; '.join(v.get('notes') or []).replace('|', ' ')} |"
            )
        out.append("")
    if bills:
        out += ["## Vetoed bills printed", "", "| bill | subject | path |", "|---|---|---|"]
        for b in bills:
            out.append(f"| {b['bill']} | {(b['subject'] or '').replace('|', ' ')} | {b['path']} |")
        out.append("")
    for i, v in enumerate(found, 1):
        out += [
            f"## Letter {i}: {', '.join(v['bills']) or 'no bill read'}{' (line item)' if v['line_item'] else ''}",
            "",
            f"<!-- {', '.join(v['pages'])} -->",
            "",
            v["text"],
            "",
        ]
    return "\n".join(out)


def load_session(path: Path) -> list[dict]:
    """The letters of a ``vetoes.md``: date, bills, line_item, to, pages, unnamed, and where the file gives them, the
    governor who signed it (``signed_by``) and notes (the checks against the session's records, ``check_bills``). Columns are found by the table's header, so a
    file written before a column was added reads as well."""
    out, on, cols = [], False, []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            on, cols = line == "## Letters", []
            continue
        if not on or not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not cols:
            cols = cells
            continue
        if all(re.fullmatch(r"-*:?-+:?", c) for c in cells if c):
            continue
        r = dict(zip(cols, cells, strict=False))
        out.append(
            {
                "date": r.get("date") or None,
                "bills": [b for b in (r.get("bills") or "").split(", ") if b],
                "line_item": r.get("line item") == "yes",
                "to": r.get("to") or None,
                "pages": [p for p in (r.get("pages") or "").split(", ") if p],
                "unnamed": int(r["unnamed"]) if (r.get("unnamed") or "").isdigit() else 0,
                "signer": r.get("signer") or None,
                "notes": [n for n in (r.get("notes") or "").split("; ") if n],
            }
        )
    return out


_PRINTED = re.compile(r"^\|\s*([HS]B\d+)\s*\|\s*([^|]*?)\s*\|\s*([^|]*?)\s*\|$")


def load_printed(path: Path) -> list[dict]:
    """The vetoed bills printed in full that a ``vetoes.md`` lists: bill, subject, path."""
    out, on = [], False
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            on = line == "## Vetoed bills printed"
            continue
        m = _PRINTED.match(line) if on else None
        if m:
            out.append({"bill": m.group(1), "subject": m.group(2) or None, "path": m.group(3)})
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--year", type=int, action="append", help="only these years")
    args = ap.parse_args(argv)
    for s in sorted(args.root.glob("*/*-session*")):
        if not s.is_dir() or not s.parent.name.isdigit() or (args.year and int(s.parent.name) not in args.year):
            continue
        found, bills = session_vetoes(s)
        posted = s / "vetoes-azleg.md"  # azlex_tools.governor.govlettr: the letters azleg.gov posts before a volume prints them
        if not found and not bills and posted.exists():
            (s / OUT_NAME).write_text(posted.read_text(encoding="utf-8"), encoding="utf-8")
            print(f"{s.parent.name} {s.name}: letters from {posted.name}", file=sys.stderr)
            continue
        if not found and not bills:
            (s / OUT_NAME).unlink(missing_ok=True)  # a file an earlier run wrote is stale
            continue
        (s / OUT_NAME).write_text(render(s, found, bills), encoding="utf-8")
        print(
            f"{s.parent.name} {s.name}: {len(found)} letters, {sum(v['line_item'] for v in found)} line item, "
            f"{len(bills)} vetoed bills printed",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
