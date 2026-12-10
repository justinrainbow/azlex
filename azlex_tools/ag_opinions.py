"""Arizona Attorney General opinions, from two sources, as one row per opinion for the index.

- **azag.gov** (``scripts/spiders/azag_opinions_wayback.py`` and ``azag_opinions_live.py``): one record per file in
  ``<azag root>/opinions.jsonl`` (an index page, an opinion's page or PDF, a pending request), 1994 on (files from
  1998). The root is ``$AZLEX_AZAG_OPINIONS``, else ``data/research/azag_opinions`` of the repository the build reads.
  A PDF's text is its text layer, or the ``<name>.ocr.txt`` Tesseract wrote beside a scan with none.
- **Arizona Memory node 41** (12,336 items, 1866 on): ``manifest_node41.tsv`` in the downloads folder
  (``azlex_tools.downloads``), each item's title ("Arizona Attorney General Opinion 24-013") and its collection ("...,
  1937-1944, Joe Conway": the AG and the years), read by Tesseract page by page into ``<OCR root>/<node_id>/pNNNN.txt``
  with its confidence in ``pNNNN.json`` (``$AZLEX_OCR``). Their rights statement says in copyright; the index keeps
  that label as a fact (``rights``) and ships their text all the same: an official's legal opinion is public domain
  under the government edicts doctrine (``rights_basis``; ADR 0004, decided 2026-11-30).

Numbers are written as azag.gov writes them from 1980, when the opinions began to print the "I" ("I24-013",
"I62-001-L" never: before 1980 the print has no prefix and no padding, "62-1-L"). An item of either source with the
same number from 1991 on is one opinion: azag.gov's text where it has one, Arizona Memory's OCR where it does not.

The A.R.S. sections an opinion cites are read with the spiders' own pattern (``ars_sections``); before 1956 a "§
38-502" is the 1939 Code's section, not the A.R.S.'s (``code`` "code1939"), and at any date one its citation gives the
1939 Code ("A.C.A. 1939, § 14-101"). A section its citation gives another code ("Idaho Code § 18-622"), the opinion's
own number in a page's footer, and an A.R.S. section of no A.R.S. title are not cites (``cites``). An Arizona Memory
item's date is its letter's own (``letter_date``): its letterhead's or a later page's running header's, never a date
it refers to ("your letter of November 14, 1979"); none rather than another.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import os
import re
from collections.abc import Iterator
from pathlib import Path

from azlex_tools import downloads

ENV = "AZLEX_AZAG_OPINIONS"
AZAG_ROOT = Path("data/research/azag_opinions")  # relative: the build runs from the repository holding --root
MANIFEST = "manifest_node41.tsv"
ARS_FROM = 1956  # the A.R.S. took effect January 1, 1956: an earlier opinion's "§ 38-502" is the 1939 Code's
I_PREFIX_FROM = 1980  # the year the opinions' own print begins writing "I80-001"
SAME_FROM = 1991  # from here both sources hold the same opinions under the same numbers

AZAG_RIGHTS = "azag.gov: no terms of use found; its text included (ADR 0004, decided 2026-11-29)"
# Every opinion's text ships, Arizona Memory's "IN COPYRIGHT- AZGOVDOC" items' too (ADR 0004, decided 2026-11-30):
# `rights` stays the source's own label, a fact; this is why the text is given all the same
RIGHTS_BASIS = "public domain: government edicts doctrine (an official's legal opinion), per the maintainer's reading"
LOW_PAGE = 70  # a page whose Tesseract mean word confidence is under this is listed as low-confidence (low_pages)
# a human reviewer's readings of the low pages (the review server's opinions queue): one replaces that page's OCR
REVIEWED = Path("data/review/opinions")
READ_BY_HUMAN = "a human reviewer"


AMP_URL = "https://azmemory.azlibrary.gov/nodes/view/{}"
# node 41 items a human reviewer read as no opinion of the Attorney General, left out: a newspaper issue that prints
# none (node 289676, the Jerome News of 1912-02-03, reprints one and stays)
NOT_OPINIONS = {
    "116236": "Arizona Silver Belt, 1897-02-18: a newspaper issue with no Attorney General's opinion in it",
}

# node 41 items a human reviewer read as letters of H. A. Elliott, special counsel to the Highway Department (1928-1930),
# filed in the Attorney General's collections: signed by him or "Special Counsel, Arizona Highway Department", several on
# his firm's letterhead (Elliott & Shimmel). They stay, labelled (store's opinion caveats); his partner's letter (56190)
# and the unsigned resolution (56161) are not among them
HIGHWAY_COUNSEL = frozenset({
    "56148", "56149", "56150", "56151", "56152", "56153", "56154", "56155", "56156", "56158", "56159", "56160", "56162", "56163", "56164", "56165", "56166", "56167", "56168", "56174", "56175", "56176", "56177", "56180", "56181", "56183", "56184", "56185", "56187", "56188", "56189"
})  # fmt: skip

# the spiders' patterns (scripts/spiders/azag_opinions_wayback.py reads them from here)
NUMBER = re.compile(r"(?i)(?<![A-Z0-9])I\s?(\d{2})-(\d{3})(?!\d)")
REQUEST = re.compile(r"(?i)(?<![A-Z0-9])R\s?(\d{2})-(\d{3})(?!\d)")
_MONTHS: list[str] = list("January February March April May June July August September October November December".split())
DATE = re.compile(rf"\b({'|'.join(_MONTHS)})\s+(\d{{1,2}})\s*,?\s+(\d{{4}})\b")
# "A.R.S. § 12-345", "A.R.S.§ 46-140.01", "§§ 16-941(B)(2) and -958", "§ 42-5151 et seq.", "A.R.S. 38-431.01(I)".
# A title is one or two digits and a section three to five ("42-17151") (so "Laws 1999, ch. 3, §§ 1-3" and U.S.C. "§§ 2201-2202"
# are not read as A.R.S.); a continuation "-958" takes the title before it.
# decimals are two digits ("15-943.01"); "15-943.4" is a footnote, as is a digit before a slash ("A.R.S. § 38-2311/":
# 38-231 and its footnote 1, in I81-013)
_SEC = r"\d{1,2}-(?:\d{3,5}(?:\.\d{2})?(?=\d/)|\d{3,5}(?:\.\d{2})?(?!\d))"
_SUB = r"(?:\s?\([A-Za-z0-9]{1,4}\))*"
_CONT = rf"(?:(?:\d/)?{_SUB}\s*(?:,|;|and|or|through|to|&)\s*(?:{_SEC}|-\d{{3,5}}(?:\.\d{{2}})?(?!\d)))"
ARS = re.compile(rf"(?:A\.\s?R\.\s?S\.?\s*(?:§§?|[Ss]ections?|[Ss]ecs?\.)?\s*|§§?\s*)(?<![\d-])({_SEC}){_SUB}((?:{_CONT})*)")
_PIECE = re.compile(rf"({_SEC})|-(\d{{3,5}}(?:\.\d{{2}})?)(?!\d)")
ARS_TITLES = range(1, 50)  # the A.R.S.'s titles run 1 to 49 (the index's sections table holds no other, but OCR noise)
# A bare "§ 16-1602" is not the A.R.S.'s where its own citation names another code just before it: another state's
# ("Idaho Code Ann. § 16-1602(1)(a)", "KAN. STAT. ANN. § 53-506 (1984)", "NEB. REV. STAT. § 76-227"), a uniform or
# model act ("Uniform Com- mercial Code § 9-101"), a city's or county's code. Case kept (and the capitals' form
# given) so that the English "or", "me", "in" are never read as Oregon, Maine or Indiana.
_STATES = (
    "Alabama Alaska California Colorado Connecticut Delaware Florida Georgia Hawaii Idaho Illinois Indiana Iowa Kansas"
    " Kentucky Louisiana Maine Maryland Massachusetts Michigan Minnesota Mississippi Missouri Montana Nebraska Nevada"
    " Ohio Oklahoma Oregon Pennsylvania Tennessee Texas Utah Vermont Virginia Washington Wisconsin Wyoming"
    " Arkansas Ala Ark Cal Calif Colo Conn Del Fla Ga Haw Ill Ind Kan Kans Ky La Me Md Mass Mich Minn Miss Mo Mont Neb Nebr Nev"
    " Okla Or Ore Pa Tenn Tex Vt Va Wash Wis Wyo"
).split()
_STATES_2 = r"New\s+(?:Hampshire|Jersey|Mexico|York)|North\s+(?:Carolina|Dakota)|South\s+(?:Carolina|Dakota)|West\s+Virginia"
_STATES_2 += r"|Rhode\s+Island|N\.\s?[HJMYCD]\.|S\.\s?[CD]\.|R\.\s?I\.|W\.\s?Va\.?|D\.\s?C\.|V\.\s?I\.|P\.\s?R\."
_JURIS = "|".join([*_STATES, *(s.upper() for s in _STATES), _STATES_2, _STATES_2.upper()])
_CODE_TAIL = (
    r"(?i:Code|Stat|Stats|Statutes|Laws)\b\.?(?:\s*(?i:Ann|Annotated)\.?)?"
    r"(?:,?\s*[A-Z][A-Za-z.]*(?:\s+[A-Z&][A-Za-z.]*){0,3})?"  # an article's name: "Md. Code, Election Law § 1-101"
    r"(?:\s*(?i:tit|title)\.?\s*\d+)?(?:\s*\(?(?:Supp\.\s*)?\d{4}\)?)?\s*,?\s*$"
)
_FOREIGN = re.compile(
    rf"(?<![A-Za-z])(?:{_JURIS})(?![A-Za-z])\.?\s*(?:[A-Za-z&’'.,]+\s*){{0,4}}?{_CODE_TAIL}"
    r"|(?i:\b(?:City|Town|Municipal|County|Tribal)\s+Code\s*,?\s*$)"
    r"|\b\d+\s+(?:U\.\s?S\.\s?C|C\.\s?F\.\s?R)\b\.?(?:\s*A\.)?\s*,?\s*$"  # "20 U.S.C. §20-1413(a)": a federal title
)
# a uniform act's own section ("Uniform Com- mercial Code § 9-101, comment 2"): the article's, under title 12 (the
# A.R.S. enacts the code as title 47, so "Uniform Commercial Code § 47-2201" is still the A.R.S.'s)
_UNIFORM = re.compile(
    r"(?i:\b(?:Uniform\s+Com-?\s*mercial\s+Code|U\.\s?C\.\s?C\.|Model\s+[A-Za-z ]{1,40}?(?:Act|Code)))\s*,?\s*$"
)
# a 1939 Code citation: "A.C.A. 1939, § 14-101", "A,C.A, 1939 § 14-101", "Arizona Code Annotated 1939, § 73-203";
# or after the number ("§ 14-101, A.C.A. 1939", "§ 12-827 of the Arizona Code of 1939", "§ 44-1706 of the Arizona Penal
# Code of 1939", "§§ 11-308 ~- - 11-311, A.C.A. 1939", "§ 10-621.C (1939)")
_ACA = (
    r"A\s?[.,]\s?C\s?[.,]\s?A\b\.?|Ariz(?:ona|\.)?\s+Code(?:\s+Ann(?:otated|\.)?)?|Code,?\s+(?:of\s+)?1939|1939\s+Code"
    r"|Ariz(?:ona|\.)?\s+Penal\s+Code,?\s+(?:of\s+)?1939"
)
_CODE1939_BEFORE = re.compile(rf"(?i:{_ACA})\s*,?\s*(?:\(?1939\)?)?\s*,?\s*$")
_CODE1939_AFTER = re.compile(
    rf"^(?:\.[A-Z])?(?:[\s~-]*\d{{1,2}}-\d{{3,5}}(?:\.\d{{2}})?(?!\d))?\s*(?:[,(]?\s*(?:of\s+the\s+)?(?i:{_ACA})|\(1939\))"
)
_ARIZ = re.compile(r"(?i)\bAriz|A\s?[.,]\s?R\s?[.,]\s?S\b")  # "Ariz. Rev. Stat. Ann. § 38-431" is the A.R.S.
_JOIN = re.compile(r"(?i)^[\s,]*(?:and|or|&|through|to)?[\s,]*$")  # "§ 14-101 and § 14-101(a)": one citation


def opinion_number(text: str | None) -> str | None:
    m = NUMBER.search(text or "")
    return f"I{m[1]}-{m[2]}" if m else None


def request_number(text: str | None) -> str | None:
    m = REQUEST.search(text or "")
    return f"R{m[1]}-{m[2]}" if m else None


def year_of(number: str | None) -> int | None:
    """An azag.gov number's year ("I05-001" 2005, "I98-001" 1998): azag.gov holds 1994 on only."""
    if not number:
        return None
    y = int(number[1:3])
    return 1900 + y if y > 50 else 2000 + y


def fits_year(date: str, year: int) -> bool:
    """Whether an opinion numbered in ``year`` ("I90-047", "56-134": 1990, 1956) may bear this date: one of that
    year, or across the turn of a year only, a November or December before it (from the 1950s to the 1970s a year's
    numbers began after the November election: "65-2-L" is dated November 23, 1964, "69-4" December 20, 1968) or a
    January after it. Not a date the letter quotes from years before ("On March 16, 1978, this office issued ...",
    in I90-047) or a law's ("act approved June 16, 1936", in 41-130A)."""
    y, month = int(date[:4]), int(date[5:7])
    return y == year or (y == year - 1 and month >= 11) or (y == year + 1 and month == 1)


# a date the letter refers to, not its own: "your letter of November 14, 1979", "your opinion dated November 23, 1982",
# "In your letter of March 31, 1978 you requested", "effective on July 1, 1979"; and after it, "your December 7, 1988
# letter"
_REFERRED_BEFORE = re.compile(
    r"(?i)(?:\b(?:letters?|requests?|memorand(?:um|a)|memos?|communications?|opinions?|wires?|telegrams?"
    r"|correspondence|questions?|petitions?|reports?|\w?nquir(?:y|ies)|quer(?:y|ies)|conferences?|conversations?)"
    r"\s+(?:\w+\s+){0,3}?(?:dated|of|on|under\s+date\s+of)"
    # OCR's misread "letter" ("lettsr", "lotter", "letier", "lotidr", "lotioyr", "lebiher", "lelbter"), and any one
    # word after "your" or "our" ("your Touser of", "Jour leticr of", "our conferencs of")
    r"|\bl\w{3,6}r\s+(?:dated|of)|\b[YyJj]?our\s+[^\s]{3,10}\s+(?:dated|of)"
    r"|\byou(?:rs|'s)\s+of"  # "In answer to yours of March 30, 1959" (59-87-L), "Ye have you's of January 15, 1936"
    r"|\b(?:effective|operative|approved|signed|elections?|enacted|adopted|received|filed|introduced)\s+(?:\w+\s+){0,3}?"
    r"(?:on|of)?"
    r"|\bsigned\s+into\s+law\s+(?:\w+\s+){0,3}?on"  # 71-37: "was signed into law by the Governor on April 12, 1971"
    r"|\b(?-i:CONCLUSIONS?|ANSWERS?)"  # 62-66-L: "become effective? CONCLUSION: January 7, 1963."
    r"|(?:\b\d{4}|\))\s*\("  # 72-27: "Laws of 1972 (May 19, 1972)"; 78-51: "Op. No. 78-29 (R77-228) (February 14, 1978)"
    r"|\b(?:since|until|before|after|prior\s+to)"
    r"|[\d,]\s*dated"  # "Ariz. Att'y Gen. Op. I22-004, dated October 28, 2022, is withdrawn"
    r")\s*[,:]?\s*['‘’\"“]?$"  # "your letter of ‘December 30,1937" (38-3)
)
_REFERRED_AFTER = re.compile(
    r"(?i)^\s*,?\s*(?:letters?|requests?|inquir(?:y|ies)|memorand(?:um|a)|memos?|opinions?|communications?|telegrams?)\b"
)
# a letter's running header on a later page: "M. L. Brooks, Superintendent | Page two Department of Public Instruction
# May 5, 1950", "Page Tuo", "Page three", "Page - 2 -", "Mr, James R, McDougall -2- March 7, 1938.", "=2~"
_PAGE_MARK = re.compile(
    r"\bPage\s*(?:-\s*)?(?i:t[a-z]{0,3}|three|four|five|six|seven|eight|nine|ten|\d{1,2})\b"
    r"|(?<![\w-])[-=~]\s?\d{1,2}\s?[-=~](?![\w-])"
)
# the salutation ends the letterhead: a date after it is the body's ("Gentlemen: We have your request of ... New York,
# July 1, 1943", in 43-150)
_SALUTATION = re.compile(r"\b(?:Dear\s+[A-Z]|Gentlemen\b|Gentlemens\b|Madam\b)")
LETTERHEAD = 800  # characters from the top where a letter's own date stands (after the office's name and address)
# a formal opinion's question ends its head: a date after it is the body's ("QUESTION: Was the proposed Senate Bill No.
# 94, introduced January 28, 1959, constitutional?", in 59-102); not a label OCR read in a column of empty labels
# ("QUESTIONS: 1. ANSWERS: 1. ... orinion No, 63-25-1L R-119 January 25, 1963", in 63-25-L)
_QUESTION = re.compile(r"\bQUESTIONS?\s*:(?!\s*(?:\d\.\s*)?(?:ANSWERS?|CONCLUSIONS?|QUESTIONS?|REQUESTED|OPINION)\b)")
# a date the opinion's number follows is its head's, wherever OCR put the labels ("REQUESTED BY: OPINION BY: QUESTION:
# CONCLUSION: April 25, 1956 Opinion No. 56-89", "July 10, 1962 Letter Opinion No. 62-74-L")
_OPINION_AFTER = re.compile(r"\W{0,3}(?:Letter\s+)?Opinion\s+No\b")
# the letterhead's own date as OCR may print it: a month that lost its first letter ("ovember 27, 1957", in 57-142),
# no space after the comma ("November 26,1943", in 43-187), an ordinal ("November 26th, 1943")
_CLIPPED = {m[1:]: m for m in _MONTHS if len(m) >= 6}
_HEAD_DATE = re.compile(
    rf"(?<![A-Za-z])({'|'.join([*_MONTHS, *_CLIPPED])})\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:\s*,\s*|\s+)(\d{{4}})\b"
)


_POSSESSIVE = re.compile(r"(?i)\b(?:your|his|her|its|their|our|the|my)\s*$")
# "On February 19, 1945 you addressed to us the following letter", "on May 10, 1952, you addressed this office"
_ON_BEFORE = re.compile(r"\b[Oo]n\s*$")
_ON_AFTER = re.compile(r"\s*,?\s*(?:you|we|I|this\s+office)\b")


def _referred(t: str, m: re.Match) -> bool:
    before = t[max(0, m.start() - 60) : m.start()]
    if _REFERRED_BEFORE.search(before) or (_ON_BEFORE.search(before) and _ON_AFTER.match(t, m.end())):
        return True
    # "your December 7, 1988 letter", not a letterhead's "February 23, 1954 Letter Opinion No. 54-38-L"
    return bool(_POSSESSIVE.search(before) and _REFERRED_AFTER.match(t[m.end() : m.end() + 20]))


def _iso(m: re.Match[str]) -> str | None:
    try:
        return dt.date(int(m[3]), _MONTHS.index(_CLIPPED.get(m[1], m[1])) + 1, int(m[2])).isoformat()
    except ValueError:
        return None


def letter_date(text: str | None, year: int | None, lo: int | None = None, hi: int | None = None) -> str | None:
    return letter_date_how(text, year, lo, hi)[0]


def letter_date_how(
    text: str | None, year: int | None, lo: int | None = None, hi: int | None = None
) -> tuple[str | None, str | None]:
    """An Arizona Memory letter's own date: the first in its letterhead (before the salutation or a formal opinion's
    question, in the first ``LETTERHEAD`` characters, as OCR may print it: ``_HEAD_DATE``), else the one beside a later page's running header ("Page two ... May 5, 1950",
    "-2- March 7, 1938"); only a date that is not one the letter refers to (``_referred``: "your
    letter of November 14, 1979") and that its number's year allows (``fits_year``; from 1980, when the numbers run by
    calendar year, not a November or December before it). Else none: an empty date rather than the request's. With no
    number, a date inside the collection's years (``lo``-``hi``, a year either side)."""
    t = " ".join((text or "").split())

    def ok(m: re.Match) -> str | None:
        if (d := _iso(m)) is None or (_referred(t, m) and not _OPINION_AFTER.match(t, m.end())):
            return None
        if year is not None:
            if not fits_year(d, year) or (year >= I_PREFIX_FROM and int(d[:4]) < year):
                return None
        elif lo is not None and not (lo - 1 <= int(d[:4]) <= (hi or lo) + 1):
            return None
        return d

    top = _SALUTATION.search(t, 60, LETTERHEAD)  # not one OCR read first ("Dear Representative Dunn: ... April 1, 1975")
    end = top.end() + 30 if top else LETTERHEAD
    if question := _QUESTION.search(t, 0, end):
        end = question.start()
    heads = (m for m in _HEAD_DATE.finditer(t, 0, LETTERHEAD) if m.start() < end or _OPINION_AFTER.match(t, m.end()))
    if own := next((d for m in heads if (d := ok(m))), None):
        return own, "letterhead"
    # the date beside a later page's running header: "Page two ... May 5, 1950", "Mr, James R, McDougall -2- March 7,
    # 1938.", "August 19, 1975 Page Three"; the first page's header that has one
    # not a date the letter refers to elsewhere: the header of an enclosure ("your opinion dated September 23, 1983",
    # whose own pages read "Page 2 September 23, 1983", in I83-115)
    # (by the day, however printed: "your letter dated March 3, 1982" and the request's own "March 3 1982 R82- 031 Page
    # Two", in I82-086)
    referred = {_iso(m) for m in DATE.finditer(t) if _referred(t, m)}
    for head in _PAGE_MARK.finditer(t, LETTERHEAD):
        near = [m for m in DATE.finditer(t, max(0, head.start() - 100), head.end() + 100) if _iso(m) not in referred and ok(m)]
        if near:
            return ok(min(near, key=lambda m: min(abs(m.start() - head.end()), abs(head.start() - m.end())))), "page header"
    return None, None


def first_date(text: str | None) -> str | None:
    """The first "Month D, YYYY" in the text, as YYYY-MM-DD."""
    m = DATE.search(text or "")
    if not m:
        return None
    try:
        return dt.date(int(m[3]), _MONTHS.index(m[1]) + 1, int(m[2])).isoformat()
    except ValueError:
        return None


# after a "§NN-NNN": "-L", "~L", "-1" (an "L" read "1"): a letter opinion's number, not a section
_NUMBER_AFTER = re.compile(r"\s?[-~=]\s?[L1l](?![\w-])")
# before a "§" glued to one digit: the words that take a plain number ("Section 57-103"), where the "§" is Tesseract's
# reading of a "5"
_GLUED_BEFORE = re.compile(r"(?i)(?:\bSections?|\bSecs?\.|\bChapters?|\band)\s*$")
CODE1939_TITLES = range(1, 78)  # the 1939 Code's chapters run 1 to 77: "§0-104" is 50-104's footer


def _marked(t: str, m: re.Match, prev: tuple[int, str] | None) -> str:
    """What a "§ NN-NNN" names: "" (the A.R.S., or the 1939 Code before 1956: the year decides), "code1939" where its
    citation names the 1939 Code, "foreign" where it names another code, "number" where it is a letter opinion's number,
    "glued" where its "§" may be a misread "5" (a plain "§7-402" after "Section"). "A.R.S." before it is the A.R.S.'s."""
    if not t.startswith("§", m.start()):
        return ""
    if _NUMBER_AFTER.match(t, m.end(1)):
        return "number"  # "§3-103~L", "§54-165-L": an opinion's number ("53-103-L") in a page's footer, its "5" read "§"
    lo = max(m.start() - 60, prev[0] if prev else 0)
    before = t[lo : m.start()].rsplit(";", 1)[-1]
    if re.fullmatch(r"\d-", t[m.start(1) : m.start(1) + 2]) and t[m.start() + 1].isdigit() and _GLUED_BEFORE.search(before):
        return "glued"  # "Sections 57-401 and §7-402", "Section §7-103", "Chapter §6-404": a "5" read "§"
    if prev and prev[0] > m.start() - 60 and _JOIN.match(before):
        return prev[1]  # "A,C.A, 1939 § 14-101 and § 14-101(a)": the citation before goes on
    if _CODE1939_BEFORE.search(before) or _CODE1939_AFTER.match(t[m.end() : m.end() + 40]):
        return "code1939"
    if ((f := _FOREIGN.search(before)) and not _ARIZ.search(f[0])) or (_UNIFORM.search(before) and int(m[1].split("-")[0]) < 12):
        return "foreign"
    return ""


# "Section 30-505 A.R.S.", "Sections 42-1309 and 42-1310, Arizona Revised Statutes", "A,R.S. Section 15-442", "Sec.
# 15-1471", "Sec- tion 9-103" (split at a line's end): a section cited by the word, with no "§" and no "A.R.S." before it
# (``ARS`` reads those)
WORD = re.compile(
    rf"\b(?:[Ss]ec-?\s?tions?|SEC-?\s?TIONS?|[Ss]ecs?\.)\s*(?<![\d-])({_SEC}){_SUB}((?:{_CONT})*)(?P<split>\.\s\d{{2}}(?![\d,.]?\d))?"
)
# what may stand between a word citation's number and the code it names: a subsection ("(B)", "(4)"), "subdiv. 22",
# "supra", a comma
_WORD_GAP = r"^(?:[a-z]|\.[A-Z](?![a-z]))?(?:[\s,)]|\(\s*[A-Za-z0-9]{1,4}\s*\)|subdiv(?:ision|s?\.)?\s*\d+|supra\b)*"
# the 1939 Code named after the number: "of the 1939 Arizona Code", "ACA, 1939", "A,C.,A. 1939", "Arizona Code 1939",
# "Code of 1939"; not "of the Arizona Code" alone, which an opinion of the A.R.S.'s first years gives the A.R.S. too
# ("Section 15-445 (B) of the Arizona Code", 58-18)
_ACA_NAMED = (
    r"A\s?[.,]{1,2}\s?C\s?[.,]{1,2}\s?A\b|ACA\b|Ariz(?:ona|\.)?\s+Code\s+Ann(?:otated|\.)?|Ariz(?:ona|\.)?\s+(?:Penal\s+)?Code,?\s+(?:of\s+)?1939"
    r"|Code,?\s+(?:of\s+)?1939|1939\s+(?:Ariz(?:ona|\.)?\s+)?Code|\(?1939\)?\s*,?\s*Supp"
    r"|(?:1952|1954)\s+(?:Code\s+)?Supp(?:lement)?\b"  # "former Section 12-711, 1952 Code Supplement" (56-92)
)
_WORD_1939_AFTER = re.compile(rf"{_WORD_GAP}(?:of\s+(?:the\s+)?)?(?:{_ACA_NAMED})", re.I)
# "Section 10-921, supra, (now A,R,S. § 35-152)", "section 16-801 {now A.R.S. § 9-402)": the earlier code's number, the
# A.R.S.'s given after it
_WORD_NOW_AFTER = re.compile(rf"(?i){_WORD_GAP}[(\[{{]?\s*now\s+(?:A\s?[.,]\s?R\s?[.,]\s?S|Ariz|§|sections?)")
_WORD_1928 = re.compile(
    rf"(?i){_WORD_GAP}(?:of\s+(?:the\s+)?)?(?:R\.?\s?C\.?\s*,?\s*1928|Revised\s+Code\s+of\s+1928|1928\s+Code)"
)
_WORD_FOREIGN_AFTER = re.compile(
    rf"{_WORD_GAP}(?:of\s+(?:the\s+)?)?(?:{_JURIS})(?![A-Za-z])\.?\s*(?:Rev(?:ised|\.)\s*)?(?i:Code|Stat|Statutes|Laws)\b"
)
# a section a bill proposes, not one in force: "Section 23-421 of House Bill 2154", "of S.B. 1268", "proposed Section
# 36-2172.A", "Section 15-1213, as it is proposed"
_WORD_BILL_AFTER = re.compile(
    rf"(?i){_WORD_GAP}(?:of\s+(?:the\s+)?(?:(?:House|Senate)\s+Bill|[HS]\.\s?B\.|[HS]B\s?\d|proposed\s+act)"
    r"|as\s+(?:it\s+[il1]s\s+)?proposed)"
)
_WORD_BILL_BEFORE = re.compile(
    r"(?i)\bproposed\s+(?:new\s+)?(?:amendments?\s+to\s+)?$|\b(?:Bill|[HS]\.\s?B\.)\s*(?:No\.\s*)?\d+\s*,?\s*by\s+adding\s+$"
)  # "which would be amended by Senate Bill 1202, by adding sections 41-826 and ..." (75-123)
# the Uniform Commercial Code named anywhere in the opinion: its own "Section 9-402" or "§ 3-104" is not the A.R.S.'s
_UCC_NAMED = re.compile(r"U\.\s?C\.\s?C\.|Uniform\s+Com-?\s*mercial\s+Code", re.I)


def _word_marked(t: str, m: re.Match, prev: tuple[int, str] | None, ucc: bool = False) -> str:
    """What a word citation ("Section 15-442") names: "word" (the A.R.S. from 1956 on), "word:code1939" where its
    citation names the 1939 Code (or the 1928 Code, whose numbers have no dash and are never read), "word:foreign" where
    it names another code (or, in an opinion that names the Uniform Commercial Code, a title 1 to 9 number: the code's
    own article and section), "word:bill" where it is a bill's proposed section; before its number as ``_marked`` reads
    it, or after it."""
    after = t[m.end() : m.end() + 60]
    lo = max(m.start() - 60, prev[0] if prev else 0)
    before = t[lo : m.start()].rsplit(";", 1)[-1]
    if _WORD_BILL_AFTER.match(after) or _WORD_BILL_BEFORE.search(before):
        return "word:bill"
    if _WORD_1939_AFTER.match(after) or _WORD_NOW_AFTER.match(after) or _WORD_1928.match(after):
        return "word:code1939"
    if _WORD_FOREIGN_AFTER.match(after):
        return "word:foreign"
    if prev and prev[0] > m.start() - 60 and _JOIN.match(before) and prev[1].endswith(("code1939", "foreign")):
        # "Section 11-601, A.C.A. 1939 and Section 11-602": the citation before goes on
        return "word:" + prev[1].removeprefix("word:")
    if _CODE1939_BEFORE.search(before) or re.search(r"(?i)\bthe\s+former\s+$", before):
        return "word:code1939"  # "the former Section 12-711" (56-92); not "(formerly Section 11-251 (4))" (61-59)
    title = int(m[1].split("-")[0])
    if ((f := _FOREIGN.search(before)) and not _ARIZ.search(f[0])) or (_UNIFORM.search(before) and title < 12):
        return "word:foreign"
    if ucc and title <= 9:
        return "word:foreign"
    return "word"


def read_sections(text: str | None) -> list[tuple[str, str]]:
    """Every "NN-NNN" section a text cites, subsections dropped, in order of first mention, with what its citation
    names (``_marked``: "", "code1939" or "foreign"; a citation by the word alone, "Section 15-442", ``_word_marked``:
    "word", "word:code1939" or "word:foreign"). A section cited both ways is listed once per way."""
    t = " ".join((text or "").split())
    found = [(m, False) for m in ARS.finditer(t)]
    spans = [(m.start(), m.end()) for m, _ in found]
    found += [(m, True) for m in WORD.finditer(t) if not any(a <= m.start(1) < b for a, b in spans)]
    found.sort(key=lambda f: f[0].start())
    ucc = bool(_UCC_NAMED.search(t))
    kinds = []
    prev: tuple[int, str] | None = None
    for m, by_word in found:
        kinds.append(kind := _word_marked(t, m, prev, ucc) if by_word else _marked(t, m, prev))
        prev = (m.end(), kind)
    # "section 17-307 and section 17-309, subdiv. 22, Arizona Code 1939" (75-131): a word citation joined to the next
    # takes the code that one names
    for i in range(len(found) - 2, -1, -1):
        (m, by_word), (n, _) = found[i], found[i + 1]
        if by_word and kinds[i] == "word" and kinds[i + 1] in ("word:code1939", "word:foreign", "word:bill"):
            if _JOIN.match(t[m.end() : n.start()].replace("section", "").replace("Section", "")):
                kinds[i] = kinds[i + 1]
    out: list[tuple[str, str]] = []
    for (m, by_word), kind in zip(found, kinds):
        title = m[1].split("-")[0]
        if by_word and m["split"] and not m[2]:
            # "Section 41-511. 26, A.R.S.": a decimal section split by OCR (65-43-L), read whole ("41-511.26")
            sec = f"{m[1]}.{m['split'][-2:]}"
            if (sec, kind) not in out:
                out.append((sec, kind))
            continue
        for piece in _PIECE.finditer(m[0][m.start(1) - m.start() : m.end(2) - m.start()]):
            sec = piece[1] or f"{title}-{piece[2]}"
            title = sec.split("-")[0]
            if (sec, kind) not in out:
                out.append((sec, kind))
    return out


def ars_sections(text: str | None) -> list[str]:
    """The A.R.S. sections a text cites ("12-345", "38-431.01"), subsections dropped, in order of first mention: not a
    section its citation gives to another code ("Idaho Code § 18-622", "A.C.A. 1939, § 14-101")."""
    return list(dict.fromkeys(s for s, kind in read_sections(text) if kind in ("", "glued")))


# --- numbers -------------------------------------------------------------------------------------------------------

# Arizona Memory's titles: "Arizona Attorney General Opinion 24-013", "... 62-1-L", "... 75-083 Corrected",
# "... 71-3-C", "... 55-2-ESC", "... 76-120A", "... 76-120a", "... 76-120-A", "... 63-XX, 1963-02-13", a bare "36-67"
_AMP_NUMBER = re.compile(
    r"^(?:(?:Arizona\s+)?Attorney\s+General\s+Opinion\s+)?(\d{2})-(\d{1,3}|XX)(?:-?([A-Da-d]))?(?:-([A-Z]{1,3}))?"
    r"(?:\s+(Corrected))?(?:,\s*(\d{4}-\d{2}-\d{2}))?\s*,?\s*(\(.*\))?\s*$"
)
_RANGE = re.compile(r"^(?:Arizona\s+)?Attorney\s+General\s+Opinion\s+\d{2}-\d{1,3}\s+through\b")
# "(withdrawn and superseded)" on 22-004; not a subject that names withdrawals (I13-008, "Effect of Shelby County on
# Withdrawn Preclearance Submissions")
_WITHDRAWN = re.compile(r"\(\s*withdrawn\b|^\s*withdrawn\b|\bwithdrawn\s+and\s+superseded\b", re.I)
_SUPERSEDING = re.compile(r"(?i)\bis\s+withdrawn\s+and\s+superseded\s+by\s+the\s+following\b")
_COLLECTION = re.compile(r"Attorney General Opinions,\s*(\d{4})\s*-\s*(\d{4}|Present)?\s*,\s*(.+?)\s*$")
_INPUT_NUMBER = re.compile(r"(?i)(?<![\w-])I?\s?(\d{2})\s?-\s?(\d{1,3})(?:-?([A-D])(?![A-Z]))?(?:-([A-Z]{1,3}))?(?![\w-])")


def withdrawn(title: str | None) -> bool:
    return bool(_WITHDRAWN.search(title or ""))


def canonical(year: int, n: int, letter: str = "", suffix: str = "") -> str:
    """The number as the index stores it: "I24-013", "I80-123-L", "76-120A", "62-1-L"."""
    yy = f"{year % 100:02d}"
    tail = (letter or "").upper() + (f"-{suffix.upper()}" if suffix else "")
    return f"I{yy}-{n:03d}{tail}" if year >= I_PREFIX_FROM else f"{yy}-{n}{tail}"


def numbers_for(text) -> list[str]:
    """The stored numbers a caller's number may mean: "I24-013", "24-13", "Opinion 24-013" -> I24-013 (2024) and
    "24-13" (1924); "62-1-L" -> "62-1-L"; [] when it is not a number."""
    m = _INPUT_NUMBER.search(str(text or ""))
    if not m:
        return []
    yy, n = int(m[1]), int(m[2])
    this = dt.date.today().year % 100
    years = [2000 + yy] if yy <= this else []
    years += [1900 + yy]
    return list(dict.fromkeys(canonical(y, n, m[3] or "", m[4] or "") for y in years))


def collection(path: str | None) -> tuple[int | None, int | None, str | None]:
    """(first year, last year, Attorney General) of a node 41 collection: "..., 1937-1944, Joe Conway"; "2023-
    Present" ends this year."""
    m = _COLLECTION.search(path or "")
    if not m:
        return None, None, None
    to = dt.date.today().year if m[2] in (None, "Present") else int(m[2])
    return int(m[1]), to, m[3]


def _century(yy: int, lo: int | None, hi: int | None) -> int:
    """The year of a two-digit year inside (or nearest) a collection's years."""
    choices = [c + yy for c in (1800, 1900, 2000)]
    if lo is None:
        return min(choices, key=lambda y: abs(y - 1960))
    hi = hi or lo
    return min(choices, key=lambda y: 0 if lo - 1 <= y <= hi + 1 else min(abs(y - lo), abs(y - hi)))


def parse_amp_title(title: str, lo: int | None, hi: int | None) -> dict:
    """An Arizona Memory item's number, its date where the title gives one, and what the title says of it."""
    t = " ".join((title or "").split())
    out = {"number": None, "number_printed": None, "date": None, "variant": None, "withdrawn": withdrawn(t)}
    if _RANGE.match(t):
        out["number_printed"] = t.split("Opinion", 1)[1].strip()
        out["variant"] = "several opinions"
        return out
    m = _AMP_NUMBER.match(t)
    if not m:
        return out
    out["number_printed"] = t.split("Opinion", 1)[1].strip() if "Opinion" in t else t
    year = _century(int(m[1]), lo, hi)
    if m[6]:
        out["date"] = m[6]
    if m[2].upper() == "XX":  # unnumbered: "63-XX, 1963-02-13"
        out["variant"] = "unnumbered"
    else:
        out["number"] = canonical(year, int(m[2]), m[3] or "", m[4] or "")
    if m[5]:
        out["variant"] = "corrected"
    out["year"] = year
    return out


# --- inputs --------------------------------------------------------------------------------------------------------


def azag_root() -> Path:
    """``$AZLEX_AZAG_OPINIONS``, else ``data/research/azag_opinions`` (relative to the repository the build reads)."""
    value = os.environ.get(ENV, "").strip()
    return Path(value) if value else AZAG_ROOT


def manifest() -> Path | None:
    r = downloads.root()
    return r / MANIFEST if r else None


def _norm(text: str) -> str:
    return re.sub(r"[ \t]+\n", "\n", re.sub(r"\n{3,}", "\n\n", text.replace("\r", ""))).strip()


def pdf_text(path: Path) -> tuple[str, int | None]:
    """A PDF's text layer and its page count ("", None for a file pymupdf cannot open)."""
    import pymupdf  # the pipeline's: the server never reads PDFs

    try:
        doc = pymupdf.open(path)
    except (pymupdf.FileDataError, RuntimeError, ValueError):
        return "", None
    return _norm("\n\n".join(str(p.get_text()) for p in doc)), len(doc)


def page_text(path: Path) -> str:
    """An opinion page's body text, as the spider reads it (the Drupal body field, else the page's main part)."""
    from parsel import Selector  # scrapy's, in the pipeline

    sel = Selector(text=path.read_bytes().decode("utf-8", "replace"))
    main = sel.css("main, #content, .region-content")[:1] or sel.css("body")[:1]
    body = main.css(".field--name-body")[:1] or main
    blocks = [" ".join(" ".join(b.css("::text").getall()).split()) for b in body.css("p, li, h1, h2, h3, td")]
    text = "\n\n".join(b for b in blocks if b) or " ".join(" ".join(body.css("::text").getall()).split())
    return _norm(text)


def reviewed_page(node: str, page: int, root: Path | None = None) -> Path:
    """Where a human reviewer's reading of an item's page is saved (``scripts/review/review_server.py``)."""
    return (root or REVIEWED) / node / f"p{page:04d}.md"


_BLANK_NOTE = re.compile(r"^\(?\s*(?:this\s+)?(?:page\s+(?:is\s+)?)?(?:empty|blank)(?:\s+page)?\s*\)?\.?$", re.I)


def reviewed_text(path: Path) -> str:
    """A saved reading's text: what follows its front matter. A reviewer's note that the page is blank ("(page is
    empty)", "blank") reads as no text, not as the page's words."""
    text = path.read_text(encoding="utf-8").split("---\n", 2)[-1].strip()
    return "" if _BLANK_NOTE.match(text) else text


def amp_pages(folder: Path, reviewed: Path | None = None) -> tuple[str, int, float | None, list[int], list[int]]:
    """An Arizona Memory item's OCR: its pages' text joined, the page count, the mean word confidence of the machine's
    pages (each page's confidence weighted by its words), the pages read with a confidence under ``LOW_PAGE`` and the
    pages a human reviewer read. A page a human reviewer saved (``reviewed``, default ``REVIEWED``) replaces the
    OCR's: its confidence is the reviewer's, so it is neither in the mean nor low."""
    texts, weighted, words, low, human = [], 0.0, 0, [], []
    pages = sorted(folder.glob("p[0-9]*.txt"))
    for p in pages:
        num = int(p.stem[1:])
        if (r := reviewed_page(folder.name, num, reviewed)).is_file():
            texts.append(reviewed_text(r))
            human.append(num)
            continue
        t = p.read_text(errors="replace")
        texts.append(t.strip())
        try:
            conf = json.loads(p.with_suffix(".json").read_text()).get("confidence")
        except (OSError, ValueError):
            conf = None
        n = len(t.split())
        if conf is not None and n:
            weighted += float(conf) * n
            words += n
            if float(conf) < LOW_PAGE:
                low.append(num)
    return _norm("\n\n".join(texts)), len(pages), round(weighted / words, 1) if words else None, low, human


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()] if path.is_file() else []


def _file(root: Path, rec: dict) -> Path:
    """A record's file: its ``file`` is written from the repository root ("data/research/azag_opinions/live/..."),
    so it is read below ``root`` from the part after ``azag_opinions/``, wherever the root is."""
    f = rec.get("file") or ""
    rel = f.split("azag_opinions/", 1)[1] if "azag_opinions/" in f else f
    return root / rel


def _sha(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def ag_terms(rows: list[dict]) -> list[tuple[int, int, str]]:
    """(first year, last year, Attorney General) of every node 41 collection, oldest first."""
    terms = {collection(r.get("collection_path"))[:3] for r in rows}
    return sorted((lo, hi, ag) for lo, hi, ag in terms if lo is not None and hi is not None and ag)


def ag_for(terms: list[tuple[int, int, str]], date: str | None, year: int | None) -> str | None:
    """The Attorney General in office on a date (the collection whose years hold it; the later one in a year two
    share)."""
    y = int(date[:4]) if date else year
    if y is None:
        return None
    held = [ag for lo, hi, ag in terms if lo <= y <= hi]
    return held[-1] if held else None


def _surname(name: str) -> str:
    words = [w for w in re.split(r"[\s,*]+", name.lower()) if w and w.rstrip(".") not in ("jr", "sr", "ii", "iii")]
    return words[-1] if words else ""


def named_ag(terms: list[tuple[int, int, str]], text: str | None) -> tuple[int, int, str] | None:
    """The one Attorney General a letter's letterhead or signature names beside the office ("K.BERRY PETERSON ATTORNEY
    GENERAL", "K. Berry Peterson Attorney Gemsral", "K. Berry Peterson (Signed) ATTORNEY OENERAL", "ROBERT MORRISON,
    The Attorney General"): the term of the only
    surname of the terms found so in its first or last ``LETTERHEAD`` characters; none where it names none, several, or
    one that two terms share."""
    t = " ".join((text or "").split())
    zone = f"{t[:LETTERHEAD]} | {t[-LETTERHEAD:]}"
    by_surname: dict[str, list[tuple[int, int, str]]] = {}
    for term in terms:
        by_surname.setdefault(_surname(term[2]), []).append(term)
    found = [
        held for who, held in by_surname.items()
        if who and re.search(rf"(?i)(?<![a-z]){re.escape(who)}(?![a-z])[^a-z]{{0,4}}(?:\(signed\)\s*)?(?:the\s+)?attorney\s*[gco]e\w{{4,5}}\b", zone)
    ]  # fmt: skip
    return found[0][0] if len(found) == 1 and len({ag for _, _, ag in found[0]}) == 1 else None


def ag_in_office(terms: list[tuple[int, int, str]], name: str, date: str | None, year: int | None) -> bool:
    """Whether a page's Attorney General may have signed on this date: not one the terms put in office in other
    years only (azag.gov's I13-009, of 2013-09-18, names Kris Mayes, in office from 2023). Whoever the terms never
    name (a chief deputy signing for a recused Attorney General: "Eric J. Bistrow*", "Thomas P. Prose") stands, as
    does anyone in a year the terms do not hold. Names are matched by surname ("Thomas C. Horne", "Tom Horne")."""
    y = int(date[:4]) if date else year
    who = _surname(name)
    if y is None or who not in {_surname(ag) for _, _, ag in terms}:
        return True
    held = [ag for lo, hi, ag in terms if lo <= y <= hi]
    return not held or who in {_surname(ag) for ag in held}


def load_azag(root: Path, log=print) -> list[dict]:
    """azag.gov's opinions, one per number (its pages and PDFs, live and Wayback, merged), and the pending requests
    not yet answered."""
    recs = _read_jsonl(root / "opinions.jsonl")
    if not recs:
        log(f"opinions: {root / 'opinions.jsonl'} not found or empty, no azag.gov opinions")
        return []
    entries: dict[str, list[dict]] = {}
    for r in recs:
        for e in r.get("entries") or []:
            if e.get("opinion_number"):
                entries.setdefault(e["opinion_number"], []).append({**e, "_source": r.get("source")})
    files: dict[str, list[dict]] = {}
    for r in recs:
        if r.get("kind") in ("page", "pdf"):
            for num in r.get("opinion_numbers") or [r.get("opinion_number")]:
                if num:
                    files.setdefault(num, []).append(r)
    answered = {r.get("request_number") for lst in files.values() for r in lst}
    answered |= {e.get("request_number") for lst in entries.values() for e in lst}
    out = []
    for num in sorted(set(files) | set(entries)):
        out.append(_azag_opinion(root, num, files.get(num, []), entries.get(num, [])))
    # a request is pending where the latest live crawl lists it as not yet answered: one a Wayback capture of
    # 2018-2023 listed (R17-020, R18-010) and the live site no longer does is answered, withdrawn or dropped, it is not
    # known which, so it is not listed
    live = max(((r.get("timestamp") or "")[:8] for r in recs if r.get("source") == "azag.gov"), default="")
    pending: dict[str, dict] = {}
    stale: set[str] = set()
    for r in recs:
        req = r.get("request_number")
        if r.get("kind") != "pending" or not req or req in answered:
            continue
        if r.get("source") != "azag.gov" or not live or (r.get("timestamp") or "")[:8] != live:
            stale.add(req)
            continue
        pending[req] = r
    if stale - set(pending):
        log(f"opinions: {len(stale - set(pending))} requests listed pending only in earlier captures, not on azag.gov's "
            f"list of {live or 'no live crawl'}: not listed")  # fmt: skip
    for req, r in sorted(pending.items()):
        out.append({
            "number": None, "number_printed": None, "request_number": req, "date": r.get("date"),
            "year": int(r["date"][:4]) if r.get("date") else None, "attorney_general": r.get("attorney_general"),
            "title": r.get("title"), "status": "pending", "amended": 0, "source": "azag.gov",
            "url": r.get("url"), "wayback_url": r.get("wayback_url"), "pages": None, "text": None, "text_from": None,
            "confidence": None, "sha256": r.get("sha256"), "listed_cites": r.get("ars_sections") or [],
        })  # fmt: skip
    return out


def _first(*values):
    return next((v for v in values if v), None)


def _azag_opinion(root: Path, num: str, recs: list[dict], entries: list[dict]) -> dict:
    live_first = sorted(recs, key=lambda r: (r.get("source") != "azag.gov", -(r.get("timestamp") and int(r["timestamp"]) or 0)))
    pages = [r for r in live_first if r["kind"] == "page"]
    pdfs = sorted((r for r in live_first if r["kind"] == "pdf"),
                  key=lambda r: (r.get("source") != "azag.gov", -(r.get("text_chars") or 0)))  # fmt: skip
    ents = sorted(entries, key=lambda e: e.get("_source") != "azag.gov")
    page, pdf = (pages or [None])[0], (pdfs or [None])[0]
    title = _first(*(p.get("title") for p in pages), *(e.get("title") for e in ents), *(p.get("title") for p in pdfs))
    text, text_from, npages, chosen = "", None, None, None
    for p in pdfs:  # the text layer of the fullest PDF, else Tesseract's reading of a scan
        f = _file(root, p)
        if not f.is_file():
            continue
        t, n = pdf_text(f)
        ocr = f.with_suffix(".ocr.txt")
        if len(t) < 200 and ocr.is_file():
            t, how = _norm(ocr.read_text(errors="replace")), "ocr"
        else:
            how = "pdf text layer"
        if len(t) >= 200:
            text, text_from, npages, chosen = t, how, n or p.get("pages"), p
            break
    if not text:
        for p in pages:
            f = _file(root, p)
            if f.is_file() and len(t := page_text(f)) >= 200:
                text, text_from, chosen = t, "page", p
                break
    url_rec = page or pdf
    url = url_rec.get("url") if url_rec else _first(*(lk for e in ents for lk in e.get("links") or []))
    listed = [s for r in [*recs, *ents] for s in r.get("ars_sections") or []]
    # the opinion's own date where its text prints one (I20-012: the page says October 14, 2020, the PDF's head
    # "December 17, 2020"), else the page's, the index's or the PDF record's
    date = _first(
        azag_letterhead(text, year_of(num)), page and page.get("date"), *(e.get("date") for e in ents), pdf and pdf.get("date")
    )
    return {
        "number": num, "number_printed": num,
        "request_number": _first(*(r.get("request_number") for r in [*pages, *ents, *pdfs])),
        "date": date, "year": int(date[:4]) if date else year_of(num),
        "attorney_general": _first(*(p.get("attorney_general") for p in pages)),
        "title": title, "status": "withdrawn" if withdrawn(title) else "issued",
        "amended": int(any(r.get("amended") for r in [*pages, *ents])),
        "source": "azag.gov" if text else None,
        "url": url, "wayback_url": url_rec.get("wayback_url") if url_rec else None,
        "pages": npages if text else (pdf.get("pages") if pdf else None),
        "text": text or None, "text_from": text_from, "confidence": None,
        "sha256": (chosen or url_rec or {}).get("sha256"),
        "listed_cites": list(dict.fromkeys(listed)),
    }  # fmt: skip


_LETTERHEAD_AZAG = [
    # the formal opinion's head: "ATTORNEY GENERAL OPINION By MARK BRNOVICH ATTORNEY GENERAL December 17, 2020 No. I20-012"
    re.compile(rf"ATTORNEY\s?GENERAL\s+({DATE.pattern})\s+No\."),
    # a letter opinion's: "... • WWW.AZAG.GOV June 16, 2015 Senator Bob Worsley"
    re.compile(rf"(?i:WWW\.AZAG\.GOV)\s+({DATE.pattern})"),
    # a printed web page of 1999-2001: "7/5/12 AG Opinions - June 26, 2000 1/3 www.azag.gov/opinions/2000/I00-017.html
    # To: Dr. Philip E. Geiger June 27, 2000": the letter's date after the address, not the page title's
    re.compile(rf"^\d{{1,2}}/\d{{1,2}}/\d{{2}}\s+AG Opinions\b.{{0,120}}?\.html\s.{{0,160}}?({DATE.pattern})"),
]


def azag_letterhead(text: str | None, year: int | None) -> str | None:
    """The date an azag.gov opinion's text prints in its head (``_LETTERHEAD_AZAG``), in its number's year or the next
    (a superseding opinion of May 18, 2023 is "I22-004"); none for an amended opinion, whose head gives the amendment's
    date ("AMENDED", "Originally issued February 23, 2024 Amended June 23, 2025")."""
    t = " ".join((text or "")[:3000].split())
    if not t or re.search(r"(?i)\bamended\b|originally\s+issued", t[:400]):
        return None
    for pat in _LETTERHEAD_AZAG:
        if m := pat.search(t):
            try:
                d = dt.date(int(m[4]), _MONTHS.index(m[2]) + 1, int(m[3])).isoformat()
            except ValueError:
                continue
            if year is None or year <= int(d[:4]) <= year + 1:
                return d
    return None


def _not_the_letter(target: dict, item: dict) -> bool:
    """Whether azag.gov's PDF text is not the Attorney General's opinion where Arizona Memory's is: it names neither
    the number nor the Attorney General at its head (I20-001's outside counsel's memorandum, "A PROFESSIONAL
    ASSOCIATION ATTORNEYS AT LAW MEMORANDUM"), and Arizona Memory's names the number at its head."""
    t = target.get("text") or ""
    return (
        target.get("text_from") in ("pdf text layer", "ocr")
        and not _names_number(t, item["number"])
        and not re.search(r"(?i)attorney\s?general\b", t[:600])
        and _names_number((item.get("text") or "")[:3000], item["number"])
    )


def _names_number(text: str | None, number: str | None) -> bool:
    """Whether a text names the opinion's number ("I20-001", or OCR's "120-001")."""
    m = _OWN.match(number or "")
    return bool(m and re.search(rf"(?<![\w-])[I1l|]?\s?{m[1]}\s?-\s?{m[2]}(?!\d)", text or ""))


def printed_request(text: str | None, number: str | None) -> str | None:
    """The request number the text prints beside the opinion's own at its head ("No. I99-008 (R99-007)", OCR's "Re:
    [97-002 (R96-051)"): the opinion's own word over azag.gov's records (which give I99-008 "R00-007")."""
    m = _OWN.match(number or "")
    if not m:
        return None
    own = rf"(?<![\w-])[I1l|\[]?\s?{m[1]}\s?-\s?{m[2]}\s*\(\s*R\s?(\d{{2}})\s?-\s?(\d{{3}})\s*\)"
    found = re.search(own, " ".join((text or "")[:3000].split()))
    return f"R{found[1]}-{found[2]}" if found else None


def read_manifest(path: Path) -> list[dict]:
    with path.open(newline="") as fh:
        return list(csv.DictReader(fh, delimiter="\t"))


def load_amp(rows: list[dict], ocr_root: Path | None, log=print) -> Iterator[dict]:
    """Arizona Memory's node 41 items, one each, with their OCR where ``ocr_root`` holds it; not one that is no
    opinion (``NOT_OPINIONS``)."""
    left_out = [r["node_id"] for r in rows if r.get("node_id") in NOT_OPINIONS]
    if left_out:
        log(f"opinions: {len(left_out)} node 41 items left out as no opinion ({', '.join(left_out)})")
    for r in rows:
        if r.get("node_id") in NOT_OPINIONS:
            continue
        lo, hi, ag = collection(r.get("collection_path"))
        p = parse_amp_title(r.get("title") or "", lo, hi)
        folder = ocr_root / r["node_id"] if ocr_root else None
        text, npages, conf, low, human = amp_pages(folder) if folder and folder.is_dir() else ("", 0, None, [], [])
        how = None if not text else READ_BY_HUMAN if human and len(human) == npages else "ocr"
        date, date_how = (
            (p["date"], "title") if p["date"] else letter_date_how(text, p.get("year"), lo, hi) if text else (None, None)
        )
        rights = (r.get("rights_info") or "").split(":", 1)[0].strip()
        yield {
            "number": p["number"], "number_printed": p["number_printed"], "request_number": None,
            "date": date, "date_how": date_how, "year": int(date[:4]) if date else p.get("year"),
            "years_from": lo, "years_to": hi, "attorney_general": ag,
            "title": " ".join((r.get("title") or "").split()) or None,
            "status": "withdrawn" if p["withdrawn"] else "issued", "variant": p["variant"], "amended": 0,
            "source": "Arizona Memory" if text else None, "node_id": r["node_id"],
            "url": r.get("url") or AMP_URL.format(r["node_id"]), "wayback_url": None,
            "pages": npages or None, "text": text or None, "text_from": how, "confidence": conf,
            "low_pages": low or None, "reviewed_pages": human or None, "rights": f"Arizona Memory: {rights}" if rights else None, "listed_cites": [],
        }  # fmt: skip


def merge(azag: list[dict], amp: list[dict], terms: list[tuple[int, int, str]]) -> tuple[list[dict], int]:
    """One list of opinions: an Arizona Memory item numbered as an azag.gov opinion of 1991 on joins it (azag.gov's
    text kept where it has one; the item's id and link kept beside), the first plain item of a number only, its
    corrected or extra copies left as their own rows. Returns the rows and the number of items joined."""
    by_number = {o["number"]: o for o in azag if o.get("number")}
    joined = 0
    out = []
    # a number withdrawn and superseded by an opinion of the same number (I22-004: Arizona Memory's "22-004 (withdrawn
    # and superseded)" holds the superseding opinion of May 18, 2023, its "22-004" the withdrawn one of October 28,
    # 2022): the superseding item is the one issued, and joins azag.gov's; the other is the withdrawn opinion, a row of
    # its own with its own text
    superseding = {i["node_id"] for i in amp if i["number"] and _SUPERSEDING.search(i.get("text") or "")}
    replaced = {i["number"] for i in amp if i["node_id"] in superseding}
    for item in amp:
        if item["number"] in replaced:
            item["status"] = "issued" if item["node_id"] in superseding else "withdrawn"
    for item in amp:
        target = by_number.get(item["number"]) if item["number"] and (item.get("year") or 0) >= SAME_FROM else None
        if item["number"] in replaced and item["node_id"] not in superseding:
            target = None
        if target is not None and not item["variant"] and not target.get("node_id"):
            target["node_id"] = item["node_id"]
            target["azmemory_url"] = item["url"]
            target["years_from"], target["years_to"] = item["years_from"], item["years_to"]
            target["attorney_general"] = target.get("attorney_general") or item["attorney_general"]
            target["status"] = "withdrawn" if item["status"] == "withdrawn" else target["status"]
            # azag.gov's text where it has one; Arizona Memory's where azag.gov has none, or where only Arizona
            # Memory's holds the Attorney General's letter (I20-001: azag.gov's PDF text is the outside counsel's
            # memorandum it concurs in, the letter itself a scan with no text; node 59647 holds it)
            if item.get("text") and (not target.get("text") or _not_the_letter(target, item)):
                for k in ("text", "text_from", "confidence", "low_pages", "reviewed_pages", "pages", "rights"):
                    target[k] = item[k]
                target["source"] = "Arizona Memory"
                if item.get("date"):
                    target["date"], target["year"] = item["date"], int(item["date"][:4])
            joined += 1
            continue
        out.append(item)
    for item in out:
        # an item filed in another Attorney General's collection than its year's (53-65 in "1933-1935, Arthur T.
        # LaPrade", 39-162 in "1935-1937, John L. Sullivan"): the Attorney General of its year; a year beside the
        # collection's own (a January letter of an outgoing one) keeps the collection's
        lo, hi, year = item.get("years_from"), item.get("years_to"), item.get("year")
        # a letter undated in its collection's years whose letterhead or signature names another Attorney General, and
        # whose own date is in that one's years and not the collection's, is that one's (eight of K. Berry Peterson's,
        # of 1931-1932, filed in "1923-1928, John W. Murphy": "K.BERRY PETERSON ATTORNEY GENERAL ... July 6, 1932");
        # not a letter of the collection's years on the last one's stationery (John A. LaSota's of 1978 on "BRUCE E.
        # BABBITT ATTORNEY GENERAL")
        if not item.get("date") and item.get("text") and lo is not None and hi is not None:
            named = named_ag(terms, item["text"])
            if named and named[2] != item.get("attorney_general"):
                date = letter_date(item["text"], item.get("number") and item.get("year"), named[0], named[1])
                if date and named[0] <= int(date[:4]) <= named[1] and not lo <= int(date[:4]) <= hi:
                    item["date"], item["year"], item["attorney_general"] = date, int(date[:4]), named[2]
                    item["date_how"] = "letterhead"
                    continue
        # a date the year after the collection's: the next Attorney General's, but in its first days (an outgoing one
        # signed until the first Monday of January: John W. Murphy's collection, 1923-1928, holds K. Berry Peterson's
        # letters of January 21 to August 31, 1929)
        if lo is not None and hi is not None and year is not None and year == hi + 1 and (item.get("date") or "9")[5:] > "01-07":
            item["attorney_general"] = ag_for(terms, item.get("date"), year) or item.get("attorney_general")
        elif lo is not None and hi is not None and year is not None and not lo - 1 <= year <= hi + 1:
            item["attorney_general"] = ag_for(terms, item.get("date"), year) or item.get("attorney_general")
    out, _ = fold_copies(out)
    for o in azag:
        o.setdefault("rights", AZAG_RIGHTS if o.get("source") == "azag.gov" else o.get("rights"))
        o["request_number"] = printed_request(o.get("text"), o.get("number")) or o.get("request_number")
        if not o.get("attorney_general") or not ag_in_office(terms, o["attorney_general"], o.get("date"), o.get("year")):
            o["attorney_general"] = ag_for(terms, o.get("date"), o.get("year")) or o.get("attorney_general")
    one_spelling(azag)
    return azag + out, joined


def one_spelling(rows: list[dict]) -> int:
    """One spelling of an Attorney General's name across ``rows`` (azag.gov's): names of one surname and first
    initial, one dated inside the other's span ("Tom Horne", 2013-09-18, among "Thomas C. Horne"'s 2011-2015), are one
    person, written as most of the rows write it. Two of a surname whose spans do not meet stay apart. Returns the rows
    changed."""
    spans: dict[str, tuple[str, str, int]] = {}
    for o in rows:
        name, day = o.get("attorney_general"), o.get("date")
        if name and day:
            lo, hi, n = spans.get(name, (day, day, 0))
            spans[name] = (min(lo, day), max(hi, day), n + 1)

    def key(name: str) -> tuple[str, str]:
        return _surname(name), name.strip().lower()[:1]

    to: dict[str, str] = {}
    for name, (lo, hi, n) in spans.items():
        for other, (olo, ohi, on) in spans.items():
            if other != name and key(other) == key(name) and on > n and olo <= lo and hi <= ohi:
                to[name] = other
    changed = 0
    for o in rows:
        if o.get("attorney_general") in to:
            o["attorney_general"] = to[o["attorney_general"]]
            changed += 1
    return changed


def _letters(text: str | None) -> str:
    return re.sub(r"[^a-z]+", "", (text or "").lower())


def _likeness(a: str | None, b: str | None) -> tuple[float, float]:
    """Two OCR'd texts' letters' 4-grams shared (Jaccard) and their openings' sequence ratio (over 1,500 letters);
    (0, 0) where either is under 200 letters."""
    import difflib

    la, lb = _letters(a), _letters(b)
    if len(la) < 200 or len(lb) < 200:
        return 0.0, 0.0
    ga, gb = {la[i : i + 4] for i in range(len(la) - 3)}, {lb[i : i + 4] for i in range(len(lb) - 3)}
    return len(ga & gb) / len(ga | gb), difflib.SequenceMatcher(None, la[:1500], lb[:1500], autojunk=False).ratio()


def same_letter(a: str | None, b: str | None) -> bool:
    """Whether two OCR'd texts are one letter (two scans of it, or the same scan twice): their letters' 4-grams
    mostly shared (Jaccard 0.5 or more), or a good part shared (0.3) with the openings alike (a sequence ratio of 0.8
    over 1,500 letters): Tesseract reads a poor carbon copy differently each time ("Doar lr. Ring: ... April 10th" in
    both of 47-64's scans). Two letters of one number (33-251's two items, to different officials) share a tenth."""
    j, r = _likeness(a, b)
    return j >= 0.5 or (j >= 0.3 and r >= 0.8)


def same_number_copy(a: str | None, b: str | None) -> bool:
    """Whether two items of one number and one Attorney General are scans of one letter: ``same_letter``, or a fifth of
    their 4-grams shared with the openings half alike. Arizona Memory holds 1945-1947's letters (and some of 1953's)
    in two scan series (nodes 585xx-588xx and 686xx-691xx; 66xxx and 324xxx) read so poorly that one letter's two
    scans share 0.2 to 0.5 (46-149: 0.23 and 0.53); two letters of one number share a tenth (33-251: 0.09)."""
    j, r = _likeness(a, b)
    return j >= 0.5 or (j >= 0.3 and r >= 0.8) or (j >= 0.2 and r >= 0.5)


def _fold_date(better: dict, other: dict) -> str | None:
    """The date of two scans of one letter: the one both texts print where only one's is (45-49: letterheads read
    "March 20, 1945" and "March 29, 1946", both second pages "March 28, 1945"), else a letterhead's (or the title's)
    over a later page's header, else the better read's; either where the other has none."""
    dates = [d for d in (better.get("date"), other.get("date")) if d]
    if len(set(dates)) < 2:
        return dates[0] if dates else None

    def printed(o: dict) -> set[str | None]:
        return {_iso(m) for m in DATE.finditer(" ".join((o.get("text") or "").split()))}

    both = printed(better) & printed(other)
    if len(seen := [d for d in dates if d in both]) == 1:
        return seen[0]
    heads = [o["date"] for o in (better, other) if o.get("date_how") in ("letterhead", "title")]
    return heads[0] if heads else dates[0]


def fold_copies(items: list[dict]) -> tuple[list[dict], int]:
    """One row for an Arizona Memory opinion held twice (two items of one number and one Attorney General, not a
    corrected copy, whose texts are one letter: ``same_number_copy``), whatever their dates: the better read (higher
    confidence) is kept, the other's link listed beside it (``also_at``), the date ``_fold_date``'s. Two items whose
    texts are different letters stay two rows. Returns the rows and the number folded."""
    kept: list[dict] = []
    by_number: dict[str, list[dict]] = {}
    folded = 0
    for item in items:
        n: str = item.get("number") or ""
        twin = None
        if n and not item.get("variant") and item.get("source") == "Arizona Memory":
            twin = next(
                (
                    k for k in by_number.get(n, [])
                    if k.get("attorney_general") == item.get("attorney_general")
                    and same_number_copy(k.get("text"), item.get("text"))
                ),
                None,
            )  # fmt: skip
        if twin is None:
            kept.append(item)
            if n and not item.get("variant") and item.get("source") == "Arizona Memory":
                by_number.setdefault(n, []).append(item)
            continue
        better, other = (item, twin) if (item.get("confidence") or 0) > (twin.get("confidence") or 0) else (twin, item)
        if better is item:  # the better read takes the first one's place
            kept[kept.index(twin)] = item
            by_number[n][by_number[n].index(twin)] = item
        date = _fold_date(better, other)
        if date != better.get("date"):
            better["date_how"] = other.get("date_how")
        better["date"], better["year"] = date, int(date[:4]) if date else better.get("year")
        better["also_at"] = [*(better.get("also_at") or []), other["url"], *(other.get("also_at") or [])]
        folded += 1
    return kept, folded


def citation(o: dict) -> str:
    """How to cite one opinion: its number (or the item's title) and date, the AG, and where the text is."""
    head = f"Ariz. Att'y Gen. Op. {o['number']}" if o.get("number") else (o.get("title") or "Ariz. Att'y Gen. Op.")
    if o.get("status") == "pending":
        head = f"Opinion request {o.get('request_number')} (pending)"
    parts = [head]
    if o.get("date"):
        parts.append(f"({o['date']})")
    if o.get("attorney_general"):
        parts.append(f"Attorney General {o['attorney_general']}")
    where = []
    if o.get("url") and "azmemory" not in (o.get("url") or ""):
        where.append(f"Arizona Attorney General, {o['url']}")
    amp = o.get("azmemory_url") or (o.get("url") if "azmemory" in (o.get("url") or "") else None)
    if amp:
        where.append(f"Arizona Memory Project, {amp}")
    return ". ".join([" ".join(parts), *where])


_OWN = re.compile(r"^I?(\d{2})-(\d{1,3})")


def own_sections(number: str | None) -> set[str]:
    """The forms an opinion's own number takes where a page's footer prints it after a cite ("A.R.S. § 13-1645,
    56-103"; "I97-011" as "97-011"): never a section it cites."""
    m = _OWN.match(number or "")
    return {f"{m[1]}-{int(m[2]):03d}"} if m else set()


def own_sections_1939(number: str | None) -> set[str]:
    """The forms an opinion's number before 1956 takes where its footer's "5" is read "§" and the § is taken away:
    "50-104" as "0-104", "53-157-L" as "3-157" or "5-157": never the 1939 Code section it cites."""
    m = _OWN.match(number or "")
    return {f"{m[1][1]}-{int(m[2])}", f"{m[1][0]}-{int(m[2])}", f"{m[1]}-{int(m[2])}"} if m else set()


# the office's list of the year's requests some scans carry after the opinion ("RESEARCH 1956 ... R-58 In re - May a
# school district ...", in 56-156; "RESEARCH FOR 1957 R- 1 Inre- 1. What action ...", in 57-144): not the opinion's
_RESEARCH_LIST = re.compile(r"(?i)\bRESEARCH(?:\s+FOR)?\s+19\d\d\b(?=[\s\S]{0,400}?\bR\s?[-=]\s?\d{1,3}\s+In\s?re\b)")


def cites(o: dict, known: set[str] | frozenset[str] | None = None) -> list[tuple[str, str, str]]:
    """(section, code, found_in) of every section an opinion cites: in its text, and on azag.gov's records; before 1956
    the 1939 Code's ("code1939"), and at any date a section its citation gives to the 1939 Code ("A.C.A. 1939, §
    14-101"). Not a section its citation gives another code ("Idaho Code § 18-622"), nor the opinion's own number (as
    its footer prints it, a "5" read "§" before 1956: ``own_sections_1939``), nor a letter opinion's number ("§3-103~L"),
    nor before 1956 a "§" glued to one digit after "Section" (a misread "5"), nor an A.R.S. section of no A.R.S. title
    (1 to 49) or a 1939 Code section of no chapter of that code (1 to 77); nor one in the list of the year's requests a
    scan carries after the opinion (``_RESEARCH_LIST``). From 1956 on, a section cited by the word alone ("Section
    15-442", ``WORD``), where its citation names no other code: one of ``known`` (the sections the index holds) where
    that is given, since an opinion of the A.R.S.'s first years cites the 1939 Code's by the word too ("Section 16-2010
    provides", 56-20); never in place of the same section cited by "§" or "A.R.S."."""
    year = o.get("year") or o.get("years_from")
    default = "code1939" if year and year < ARS_FROM else "ars"
    own = own_sections(o.get("number"))
    own_1939 = own | own_sections_1939(o.get("number")) if default == "code1939" else own

    def keep(sec: str, code: str) -> bool:
        title = int(sec.split("-")[0])
        if code == "code1939":
            return sec not in own_1939 and title in CODE1939_TITLES
        return sec not in own and title in ARS_TITLES

    found: dict[str, tuple[str, str]] = {}
    by_word: set[str] = set()  # sections ``found`` holds from a word citation alone
    foreign: set[str] = set()
    text = o.get("text") or ""
    if research := _RESEARCH_LIST.search(text):
        text = text[: research.start()]
    read = read_sections(f"{o.get('title') or ''}\n{text}")
    # the code the opinion gives a number where it names one ("Section 9-101, ACA, 1939", 56-39), and none names the
    # A.R.S.: a bare "Section 9-101" of the same opinion is that code's; a number it says a bill proposes is the bill's
    # wherever it stands
    named: dict[str, set[str]] = {}
    for s, kind in read:
        if kind != "word":
            named.setdefault(s, set()).add(kind.removeprefix("word:") or "ars")

    def near(s: str) -> set[str]:
        """The codes the opinion names for the numbers beside a bare ``s``, of its title and hundred (9-101 and 9-103 for
        9-102, 56-39; 36-2172 of a bill for 36-2171 and 36-2173, 74-10-L)."""
        t, _, n = s.partition("-")
        if not n.isdigit():
            return set()
        out = set()
        for s2, codes in named.items():
            t2, _, n2 = s2.partition("-")
            if t2 == t and n2.isdigit() and s2 != s and int(n2) // 100 == int(n) // 100 and abs(int(n2) - int(n)) <= 2:
                out |= codes - {"glued", "number"}
        return out

    for s, kind in read:
        word = kind.startswith("word")
        if kind == "word" and "bill" in named.get(s, set()):
            kind = "word:bill"  # "The proposed Section 15-1213" and later "Section 15-1213, as it 1s proposed" (58-39)
        elif kind == "word" and len(codes := named.get(s, set()) - {"glued", "number"}) == 1 and "ars" not in codes:
            kind = "word:" + codes.pop()
        elif kind == "word" and not named.get(s) and len(codes := near(s)) == 1 and codes <= {"code1939", "bill"}:
            kind = "word:" + codes.pop()
        if word:
            if kind == "word:bill" or default == "code1939" or s in found:
                continue  # a bill's proposed section; before 1956 a citation is read by the "§" alone
            if kind == "word" and known is not None and s not in known:
                continue
            kind = "glued" if kind == "word" else kind.removeprefix("word:")
        elif s in by_word and kind not in ("number", "foreign"):
            del found[s]  # "Section 12-401 of the Code of 1939" and later "A.R.S. § 12-401": the "§" says
            by_word.discard(s)
        if kind == "foreign":
            foreign.add(s)
        elif kind == "number" or (kind == "glued" and default == "code1939"):
            continue  # an opinion's number; before 1956 a "5" read "§" ("Section §7-402" for 57-402), or a "Section
            # NN-NNN" (the 1939 Code's, its citations read only where they name it)
        elif s not in found and keep(s, code := default if kind == "glued" else kind or default):
            found[s] = (code, "text")
            if word:
                by_word.add(s)
    for s in o.get("listed_cites") or []:  # azag.gov's records were read with the spiders' earlier pattern
        if s in found:
            found[s] = (found[s][0], "text, azag.gov" if found[s][1] == "text" else found[s][1])
        elif s not in foreign and keep(s, default):
            found[s] = (default, "azag.gov")
    return [(s, code, how) for s, (code, how) in found.items()]
