"""Read one session-law act (its ``chapter.md`` and ``section-*.md`` units)
and extract what the index needs: the bill number, the ARS sections the act
amends, adds, repeals or renumbers, and when it takes effect.

Everything here is text heuristics over OCR'd print. The rules are tuned on
acts from 1954, 1989 and 2023 (see ``tests/fixtures/acts``) and record their
own confidence: a citation that could not be validated, or a clause the
rules do not understand, is kept as a ``mention`` with low confidence or as
an ``uncertain`` effective date rather than dropped (ADR 0003, ADR 0007).
"""

from __future__ import annotations

import collections
import datetime as dt
import difflib
import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, cast

from azlex_tools import frontmatter
from azlex_tools.ocr.deletions import has_marks, strip_struck

# --- section-number grammar ------------------------------------------------

# 13-105, 13-105.01, 47-2A101, 9-500.49
SECTION_RE = re.compile(r"\b(\d{1,2}-\d{1,5}[A-Za-z]?\d*(?:\.\d{1,3})*)\b(?!-\d)")
_SECTION_FULL = re.compile(r"^\d{1,2}-\d{1,5}[A-Za-z]?\d*(?:\.\d{1,3})*$")

_MONTHS = {
    m: i
    for i, m in enumerate(
        [
            "january",
            "february",
            "march",
            "april",
            "may",
            "june",
            "july",
            "august",
            "september",
            "october",
            "november",
            "december",
        ],
        start=1,
    )
}
_DATE_RE = re.compile(r"\b([A-Z][a-z]+)\.?\s+([\dIl|\]]{1,2})\W{0,3}\s*(\d{4}|[\dIl|]{4})\b")

_VERSION = re.compile(
    r",?\s*as\s+(?:amended|added)\s+by\s+Laws\s+\d{4},\s*(?:\w+\s+special\s+session,\s*)?chapter\s+\d+(?:,\s*sections?\s+[\d\s,and]+)?",
    re.I,
)
_UNIT_PREFIX = re.compile(
    r"^\s*(?:\S{1,2}\s+)?[\W_]{0,2}(?:Section|SECTION|Sec\.?|SEC\.?|See[.:;]?|Se\s+ction)[\s.,:;\-]{0,4}([\dOoIli|!]{1,3}[A-Za-z]?)(?![-–]\d)[\s.,:;]{0,4}"
)  # "Section 3-709 is amended" is no label (1967 ch. 58)
_ARS = re.compile(
    r"\bA[rn]\w{0,2}zona[.,]?\s+R[ae]v[il1]sed[.,]?\s+Statutes|\bA\.\s?R\.\s?S\.", re.I
)  # Arizona, Anzona, Arnzona, Ravised
# Earlier codifications cited by pre-1956 acts (and the 1913 and 1928 codes before them).
_CODE = re.compile(
    r"(?:(?:supplement to\s+)?Arizona\s+Code(?:\s+Annotated)?(?:,|\s+of)?\s*1\d{3,4}|Revised\s+Code(?:\s+of\s+Arizona)?,?\s*(?:of\s+)?1928"
    r"|Revised\s+Statutes(?:\s+of\s+Arizona)?,?\s*(?:of\s+)?1913|R\.\s*S\.\s*1913|(?:Civil|Penal)\s+Code)",
    re.I,
)
# "as s amended by Laws 1996, chapter 308, section 13" (1997 ch. 15 sec. 14) and "section I" (2019 ch. 233 sec. 2): a
# stray letter and a 1 read as I, l or |, put right in the basis (_basis_digits); "Laws. 1972" and "Laws of 1970"
# (1971 ch. 50), "chapter 240, § 11" (1980-1982), and a version this act also amends, "as amended by Laws 1991, chapter
# 115, section 1 and section 12 of this act" (1991 ch. 289); "as amended by section 3 of this act", this act's own version
_BASIS = re.compile(
    r"as\s+(?:\w\s+)?(?:amended|added|renumbered|transferred|redesignated)\s+by\s+(?:(?:(?:section|§)\s*\d{1,3}\s+of\s+)?this\s+act|Laws\.?\s*(?:of\s+)?\d{4}[^:;]*?(?:sections?|§§?)\s*[\dIl|\s,and]+?"
    r"(?:\s+and\s+(?:by\s+)?(?:(?:section|§)\s*\d+\s+of\s+)?this\s+act)?)\s*(?=,|;|\s(?:is|are)\b)",
    re.I,
)

# a version phrase that ends where its section's part of the sentence ends (_own_basis)
_BASIS_IN_PART = re.compile(_BASIS.pattern.replace(r"(?=,|;|\s(?:is|are)\b)", r"(?=,|;|\s(?:is|are)\b|\s*$)"), re.I)


def _own_basis(text: str, sec: str, subjects: list[str], basis: str | None) -> str | None:
    """The version phrase that follows ``sec`` itself where a sentence names two sections, each with its own ("Section
    18-217 ... as amended by section 4 of this act and section 34-201 ... as amended by section 10 of this act are
    repealed", 1993 ch. 112 sec. 20): read from ``sec`` to the next section the sentence names. ``basis`` (the
    sentence's one phrase) where the sentence holds fewer than two, or none follows ``sec`` before the next section."""
    flat = re.sub(r"\s+", " ", text)
    if len(subjects) < 2 or len(re.findall(r"\bas\s+(?:amended|added)\s+by\b", flat, re.I)) < 2:
        return basis
    at = {x: m.start() for x in subjects if (m := re.search(rf"(?<![\d.-]){re.escape(x)}(?![\d.])", flat))}
    if sec not in at:
        return basis
    end = min((v for v in at.values() if v > at[sec]), default=len(flat))
    part = re.sub(r"[\s,]*(?:and\s+)?(?:sections?\s+)?$", "", flat[at[sec] : end], flags=re.I)
    m = _BASIS_IN_PART.search(part)
    # none of its own: the sentence's, which a list shares ("Sections 48-1031, 43-1074 ... and § 43-1078, Arizona
    # Revised Statutes, as added by § 4 of this act, are repealed", 1982 ch. 2 sec. 7)
    return _basis_digits(m.group(0).strip(" ,")) if m else basis


def _basis_digits(basis: str) -> str:
    """A basis as printed, the OCR's letters in its section numbers read as the 1 they are ("section I" -> "section 1")
    and a stray letter after "as" dropped ("as s amended" -> "as amended")."""
    basis = re.sub(r"^as\s+\w\s+(?=amended|added|renumbered|transferred|redesignated)", "as ", basis, flags=re.I)
    basis = re.sub(r"\bLaws\.?\s*(?:of\s+)?(?=\d{4})", "Laws ", basis)
    return re.sub(
        r"(?<=\bsection )[\dIil|]+\b|(?<=\bsections )[\dIil|]+\b|(?<=, )[\dIil|]+\b(?=\W*$|\s*(?:,|and)\s)|(?<=and )[\dIil|]+\b",
        lambda m: m.group(0).translate(str.maketrans("Iil|", "1111")) if re.search(r"\d|^[Iil|]$", m.group(0)) else m.group(0),
        basis,
    )


_VERB = re.compile(
    r"(?:\b(?:is|are|iS|1[5s])|\bi[$5]|\b[1Il][$5]|\b\w{0,2}s\b|\S?is|[fj1l{\[(\d]s)(?:[.,;:]\s*|\s+)(?:\S{1,2}\s+)?(?:hereby\s+)?(?P<verb>(?:[ae][mn]e[nmr][a-z]{1,2}ed|\w{2,7})[.,]?\s*[-–]?\s*(?:(?:effective|from\s+and\s+after|as\s+provided\s+by\s+section\s+\d+\s+of\s+this\s+act)\b[^:;]{0,70}?,?\s*)?[bhd][yv]\s+(?:\S{1,2}\s+)?(?:a[dcl]d-?\s?i?\s?n[gaqez?]|enacting)\s+(?P<added>.+?)(?=,\s*to\s+read|:|\.(?!\d))|[ae][mn]e[nmr][a-z]{1,2}ed[.,]?(?:\s+(?:effective|from\s+and\s+after)\b[^:;]{0,80}?,?)?(?:\s+\w{1,3})?\s*[-–—]?\s*(?:t[oace]|fo)(?:\s+read)?|[ae][mn]e[nmr][a-z]{1,2}ed[.,]?(?:[\s\W]{0,6}\w{1,3})?[\s\W]{0,6}(?:[tif]o|t[ace])(?:[\s\W]{0,6}(?:read|ead|road))?|[ae][mn]e[nmr][a-z]{1,2}ed,\s+subject\s+to\s+[^,]{1,60},\s+to\s+read|[ae][mn]e[nmr][a-z]{1,2}ed[.,]?(?:\s+\S{1,3})?\s+(?:read|ead|rcad)\b|[ae][mn]e[nmr][a-z]{1,2}ed\s+as\s+provided\b"
    r"|(?:transfer\w{1,2}ed|renu[mn]bered)(?:\s+\W?\w{1,3})?(?:\s+and\s+renu[mn]bered)?(?:\s+from\s+and\s+after\s+[A-Za-z]+\s+\d{1,2},?\s+\d{4},?)?(?:\s+from\s+(?:title|chapter|article)\s+[^:;]{1,120}?,?)?\s+for\s+pl\w{4,8}ent\b(?P<place>[^:;]*?)(?=[:;]|\.\s|$)"
    r"|rep[eé]a[il1]e?d(?P<rdelay>\s+(?:(?:effective\s+)?from\s+and\s+after|on|effective)\s+[A-Z][a-z]+\.?\s+[\dIl|]{1,2}\W{0,3}\s*\d{4})?"
    r"|renu[mn]bered,?\s*(?:respectively,?\s*)?(?:from\s+and\s+after\s+[A-Za-z]+\s+\d{1,2},?\s+\d{4},?\s*)?as\s+(?:(?:sections?|§§?)\s+)?(?P<renum>.+?)(?:,?\s*respectively)?(?=\.(?!\d)|[:;]|$))",
    re.I | re.S,
)
# a delayed repeal on one of two conditions, each with its own date, as numbered items after the verb
_TWO_BRANCH_REPEAL = re.compile(
    r"\brepealed\s*:\s*1\.\s*From\s+and\s+after\s+[A-Z][a-z]+\.?\s+\d{1,2},?\s*\d{4},?\s+if\b.{10,400}?"
    r"\b2\.\s*From\s+and\s+after\s+[A-Z][a-z]+\.?\s+\d{1,2},?\s*\d{4},?\s+if\b[^.]{0,400}\.?",
    re.I | re.S,
)
_SCOPE = re.compile(r"Title\s+(\d{1,2})(?:,\s*chapter\s+([\d.]+))?(?:,\s*article\s+([\d.]+))?", re.I)
_SESSION_LAW_TARGET = re.compile(
    r"\bLaws\s+(?:of\s+)?\d{4}\b|\bchapter\s+\d+,\s*Laws\s+of\s+\d{4}|\bS\.\s*L\.\s*,?\s*\d{4}", re.I
)
_ORDINAL_WORDS = {
    w: i for i, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth".split(), 1)
}
_SL_SESSION = r"(?:(?P<ord>[a-z]+|\d{1,2}(?:st|nd|rd|th))\s+)?(?P<kind>regular|special)\s+session"
# "Laws of 1961, twenty-fifth legislature, first regular session", "enacted by the twenty-third legislature, second
# regular session" (1956-1970s)
_SL_LEGISLATURE = r"(?:(?:enacted\s+by\s+the\s+)?[a-z]+(?:-[a-z]+)?\s+legislature,?\s*)?"
# the session law an act amends, as its section opens: "Laws 2000, chapter 404, section 12, as amended by ..., is amended
# to read:", "Laws 1997, first special session, chapter 7, sections 30 and 31 are repealed" (1970 on); "Sec. 8, Chap. 48,
# Session Laws of 1929, be and the same is hereby amended", "Chapter 29, Session Laws of 1933, is amended by adding
# section 2a" (to 1969)
_SL_MODERN = re.compile(
    r"^Laws\s+(?:of\s+)?(?P<year>\d{4}),\s*(?:" + _SL_LEGISLATURE + _SL_SESSION + r",?\s*)?chapters?\s+(?P<chapter>\d{1,3})"
    r"(?:,\s*(?P<secs>sections?\s+\d+[a-z]?(?:(?:\s*,\s*|\s+and\s+|\s+through\s+)\d+[a-z]?)*))?",
    re.I,
)
_SL_OLD = re.compile(
    r"^(?:(?P<secs>(?:S[ec]{2}(?:tion)?s?\.?|§)\s*\d+[a-z]?(?:(?:\s*,\s*|\s+and\s+|\s+through\s+)\d+[a-z]?)*),\s*)?Chap(?:ter|\.)?\s+(?P<chapter>\d{1,3}),"
    r"\s*(?:Session\s+)?Laws\s+(?:of\s+)?(?P<year>\d{4}),?\s*(?:" + _SL_LEGISLATURE + _SL_SESSION + r",?)?",
    re.I,
)
_SL_VERB = re.compile(
    r"\b(?:is|are|be\s+and\s+(?:the\s+same\s+)?(?:is|are))\s+(?:hereby\s+)?(?P<verb>am\w{2,5}ded|repealed)"
    r"(?:\s+by\s+adding\s+(?:a\s+)?(?:new\s+)?(?P<added>sections?\s*(?:,\s*to\s+be\s+designated\s+)?(?:Sec\.\s*)?\d+[a-z]?"
    r"(?:(?:,\s*|\s+and\s+)\d+[a-z]?)*))?",
    re.I,
)


def session_law_changes(n: str, text: str) -> list[Change]:
    """The changes a unit makes to an earlier session law, when its opening sentence names one; empty when it does not
    read cleanly (a title, an appropriation "in addition to Laws 2007, chapter ...")."""
    head = re.sub(r"^\W*(?:[A-H]\.\s+|That\s+)", "", text)
    m = _SL_MODERN.match(head) or _SL_OLD.match(head)
    if not m:
        return []
    rest = head[m.end() : m.end() + 1500]
    v = _SL_VERB.search(rest)
    # between the citation and the verb only an "as amended by" chain (which may name other laws) or a session
    if not v or re.sub(r"\bas\s+(?:amended|added|renumbered)\b.*", "", rest[: v.start()], flags=re.S).strip(" ,;-—.]'|"):
        return []
    if m.group("kind") and m.group("kind").lower() == "special":
        o = (m.group("ord") or "").lower()
        num = _ORDINAL_WORDS.get(o) or (int(re.sub(r"\D", "", o)) if re.match(r"\d", o) else None)
        if not num:
            return []
        session = f"special-{num}"
    else:
        session = "regular"
    secs = sections_in_list(m.group("secs") or "")
    action = "repeal" if v.group("verb").lower() == "repealed" else "amend"
    if v.group("added"):
        action, secs = (
            "add",
            sections_in_list(re.sub(r"^sections?|to\s+be\s+designated|Sec\.", " ", v.group("added"), flags=re.I)),
        )
    # low until the index finds the law and its section (index.link_session_laws)
    base: dict[str, Any] = dict(
        target_kind="session_law",
        confidence="low",
        basis=re.sub(r"\s+", " ", text[:200]),
        target_year=int(m.group("year")),
        target_session=session,
        target_chapter=m.group("chapter"),
    )
    return [Change(n, action, target_section=s, **base) for s in secs] or [Change(n, action, **base)]


def sections_in_list(text: str) -> list[str]:
    """ "sections 30, 31, 32 and 36 through 39" -> 30, 31, 32, 36, 37, 38, 39."""
    out = []
    for a, b in re.findall(r"(\d+[a-z]?)(?:\s+through\s+(\d+))?", text):
        if b and a.isdigit() and int(b) - int(a) < 100:
            out += [str(i) for i in range(int(a), int(b) + 1)]
        else:
            out.append(a)
    return list(dict.fromkeys(out))


_BILL_TARGET = re.compile(r"\b(?:House|Senate)\s+Bill\s+\d+", re.I)
# the heading on its line, with the "§" the 1978-95 volumes print ("§ 31-341. Definitions", 1978 ch. 159):
# "42-1241.\n\nB. ..." is a citation (1997 ch. 257)
# the OCR's stray marks kept: a dash before the number ("-38-431.02.", 1962 ch. 138) and a period doubled ("8-548.01. . Financial", "8-548.03.. Supplementary", 1976 ch. 17)
_ADDED_HEADING = re.compile(
    r"^(?:§[ \t]*)?(?:-(?=\d))?(\d{1,2}-\d{1,5}[A-Za-z]?\d*(?:\.\d{1,3})*)\.(?:[ \t]?\.){0,2}[ \t]+[A-Z]", re.M
)
# a heading run into the line ("... HEALTH 42-3371. LEVY AND COLLECTION ...", "__42-3372. DISPOSITION"): a capitals
# title must follow, and a citation ("section 42-3102. The", "sections 35-146 and 35-147.") is not one
_ADDED_HEADING_INLINE = re.compile(
    r"(?<![A-Za-z0-9-])(?<!section )(?<!sections )(?<!and )(?<!or )(?<!, )(?<!through )"
    r"(\d{1,2}-\d{1,5}[A-Za-z]?\d*(?:\.\d{1,3})*)\.\s+[A-Z][A-Z,;'-]+\s+[A-Z]{2,}",
    re.I,
)
# a heading the reflow ran onto the end of the paragraph above, after added text in capitals ("... UNDER THIS CHAPTER.
# 36-2803. Rulemaking", Prop 203 of 2010): its title in mixed case, as a citation in the capitals text is not
_ADDED_HEADING_RUN_ON = re.compile(r"(?<=[A-Z0-9]\. )(\d{1,2}-\d{1,5}[A-Za-z]?\d*(?:\.\d{1,3})*)\.[ \t]+[A-Z][a-z]+\b")
# a heading whose period the OCR read as a comma ("16-972, Campaign media spending; ...", Prop 211 of 2022), on its line
# and in mixed case: taken only beside headings read the usual way, of the same title (``_comma_headings``)
# the basis of an add read from a heading with a comma: its number is the heading's, not an OCR slip for a number the
# act's title cites (1977 ch. 142's "13-2911, Interference with ..." is not the title's 13-291)
COMMA_HEADING = "heading read with a comma for its period"
BARE_HEADING = "heading read without its period"
# a heading the OCR printed with no mark after the number, alone on its line with a title in sentence case ("41-857
# State neckwear", 1973 ch. 157 sec. 61): taken only where it fits the headings read with their periods around it
_ADDED_HEADING_BARE = re.compile(
    r"^(?:§[ \t]*)?(\d{1,2}-\d{1,5}(?:\.\d{1,3})*)[ \t]+[A-Z][a-z]+(?:[ \t]+[a-z][a-z,;]*){0,10}"
    r"(?:[ \t]*\n+[ \t]*[A-Z]|[ \t]+[A-Z]{2,}[ \t]+[A-Z]{2,})",  # the body on the next line, or run on in capitals
    re.M,
)
_ADDED_HEADING_COMMA = re.compile(
    r"^(?:§[ \t]*)?(\d{1,2}-\d{1,5}[A-Za-z]?\d*(?:\.\d{1,3})*),[ \t]+"
    r"(?!(?:Arizona|Laws|Revised|Sections?|Subsections?|Paragraphs?|Title|Chapter|Article|As|And|Or|Through)\b)"
    r"(?!(?:ARIZONA|LAWS|REVISED|SECTIONS?|SUBSECTIONS?|PARAGRAPHS?|TITLE|CHAPTER|ARTICLE|AS|AND|OR|THROUGH)\b)"
    r"[A-Z](?:[a-z]+|[A-Z]{2,})\b",  # in capitals too ("45-2354, PRELIMINARY RESOLUTION AND NOTICE", 1959 ch. 113)
    re.M,
)


def _section_key(s: str) -> tuple:
    return tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in re.findall(r"\d+|[A-Za-z]+", s))


def _comma_heading_fits(h: str, at: int, body: str) -> str | None:
    """The number a heading read with a comma stands for, if it fits the headings read with their periods around it:
    after the one before and before the one after (a citation run onto a line, "36-102, Laws 1990", fits neither). One
    followed by a decimal run is the run's base: 1977 ch. 104's "11-768, Weter dnprovement district defined" before
    11-769.01 to 11-769.03 is 11-769 (11-768 is another section), and a number no OCR slip from the base is none."""
    period = [(m.start(), m.group(1)) for m in _ADDED_HEADING.finditer(body) if _SECTION_FULL.match(m.group(1))]
    before = [s for p, s in period if p < at][-1:]
    after = [s for p, s in period if p > at]
    run = []
    for s in after:
        if "." not in s.split("-", 1)[1]:
            break
        run.append(s.split(".")[0])
    if run and "." not in h.split("-", 1)[1]:
        base = collections.Counter(run).most_common(1)[0][0]
        if base == h:
            return h
        return base if _ocr_near(h, base) and (not before or _section_key(before[0]) < _section_key(base)) else None
    if before and _section_key(h) <= _section_key(before[0]):
        return None
    if after and _section_key(h) >= _section_key(after[0]):
        return None
    return h


# a heading on its line after what the volume or the OCR prints before it there: the OCR's line number ("27 13-107. Time
# limitations", 1977 ch. 142 sec. 39), an article's caption in capitals ("ARTICLE 2. VOTING RIGHTS 41-1421. VOTING
# RIGHTS", 1965 ch. 27 sec. 3), or the running page header ("1126 CH—200 LAWS OF ARIZONA 41-2062. Standard weights",
# 1974 ch. 200 sec. 4)
_ADDED_HEADING_PREFIXED = re.compile(
    r"(?:^\d{1,2}[ \t]+"
    r"|^(?:\+\+)?ARTICLE[ \t]+\d+(?:\.\d+)?\.?\"?[ \t]+[A-Z][A-Z ,;'&-]{2,80}?(?:\+\+)?[ \t]+"
    r"|\b\d{1,4}[ \t]+CH[ \t]*[-—–]+[ \t]*\d+[ \t]+LAWS[ \t]+OF[ \t]+ARIZONA[ \t]+"
    r"|\bCH[ \t]*[-—–]+[ \t]*\d+[ \t]+\d{1,4}[ \t]+LAWS[ \t]+OF[ \t]+ARIZONA[ \t]+)"
    r"(?:§[ \t]*)?(\d{1,2}-\d{1,5}[A-Za-z]?\d*(?:\.\d{1,3})*)\.[ \t]+[A-Z]",
    re.M,
)
_ADDED_HEADING_CAPTION = re.compile(
    r"(?:ARTICLE|CHAPTER)\s+[\d.]+[.,]?\s+[A-Z][A-Z ,;'/&()-]*?\s+(\d{1,2}-\d{1,5}[A-Za-z]?\d*(?:\.\d{1,3})*)[.,]\s+[A-Z][a-z]"
)
# the same in capitals, as the added text is ("ARTICLE 1. GENERAL PROVISIONS 45-2601. DEFINITIONS", 1971 ch. 50 sec. 2):
# the caption begins its line, names no section, and the heading's title runs to the line's end (not "... ARTICLE 10.
# EXCEPT AS PROVIDED IN SECTION 41-1092.08, SUBSECTION H")
_ADDED_HEADING_CAPTION_CAPS = re.compile(
    r"^(?:\+\+)?(?:ARTICLE|CHAPTER)[ \t]+[\d.]+\.?[ \t]+(?:(?!SECTION)[A-Z][A-Z,;'/&()-]*[ \t]+){1,10}?"
    r"(\d{1,2}-\d{1,5}[A-Za-z]?\d*(?:\.\d{1,3})*)[.,][ \t]+[A-Z][A-Z ,;'/&()-]*(?:\+\+)?[ \t]*$",
    re.M,
)
# (a number the OCR read as letters or a bar stands in the list: "Sections 5, 10, II, 12 ... of this act", 1986 ch. 368;
# "Sections | and 2 of this act", 2023 ch. 50)
# (``\d++``, possessive: a plain ``\d+`` inside the repeated group lets each number split many ways, and a long list
# that "of this act" does not follow then backtracks exponentially, 14 numbers taking more than 20 s)
# a list may name "sections" again inside it: "sections 3 through 17 and sections 23 and 24 of this act" (1997 ch. 183
# sec. 27), "Sections 1 through 40 and sections 42 through 47 of this act" (1984 ch. 356 sec. 49)
_OF_THIS_ACT = re.compile(
    r"Sections?\s+((?:\d++|(?<![A-Za-z])[Il|]{1,2}(?![A-Za-z])|\s|,|\.|\band\s+sections?\b|\band\b|\bthrough\b)+?)"
    r"\s+of\s+this\s+act",
    re.I,
)
# a session law's section, read out before the act's own sections are: "as amended by Laws 2000, chapter 194, section 7
# and section 3 of this act" (2001 ch. 292 sec. 4) names section 3 of this act, not 7; but "as provided in Chapter 1,
# Section 12 of this act" (1927 4th s.s. ch. 2, an act in chapters) is the act's own
_CHAPTER_SECTION_CITED = re.compile(r"\bchapter\s+\d+[,.]\s*sections?\s+(?:\d+|[|Il])(?![-.\w])(?!\s+of\s+this\s+act)", re.I)
# "This act ...", and to about 1985 "The provisions of this act shall become effective on July 1, 1961" (1960 ch. 120)
# also "Unless otherwise specifically provided herein, provisions of this Act shall become effective ..." (Laws 1949, ch.
# 80; "Unless otherwise provided in this Act, the provisions ...", 1952 ch. 122), and the OCR's "es provisions of this act"
# (1969 ch. 109) and "‘This act" (2020 ch. 5)
_THIS_ACT = re.compile(
    r"^\W{0,3}(?:Unless\s+otherwise\s+(?:specifically\s+)?provided\s+(?:herein|in\s+this\s+act)\s*,\s*)?"
    r"(?:(?:(?:The|[a-z]{1,2})\s+)?provisions\s+of\s+)?(?:This|The)\s+act\b",
    re.I,
)

# Headings of act sections that govern dates or structure (closed vocabulary).
_VOCAB = [
    ("delayed_repeal", re.compile(r"^Delayed\s+repeal\b", re.I)),
    ("renumber", re.compile(r"^Transfer\s+and\s+renumber\b", re.I)),
    ("repeal", re.compile(r"^(?:Repealed|Repe\w{0,3}|Repea\w?|R\s?eals?)\b", re.I)),
    # not "Emergency rules" or "Emergency telecommunications fund"; "Emergency clause, To preserve the public peace" (1933) is one
    ("emergency", re.compile(r"^Emergency\b(?:(?!\s+(?-i:[a-z]))|(?=.{0,40}?\b(?:preserve|peace|immediately)\b))", re.I | re.S)),
    # "Delayed effective date" as the OCR reads it ("Lelayed", "Delaved": Laws 1986, ch. 268; 1994, ch. 289), and a
    # unit whose only line is the sentence ("Sec. 2. The provisions of this act shall become effective on and after
    # January 1, 1936", 1935 ch. 100)
    (
        "effective_date",
        re.compile(
            r"^(?:[DL]e[il1]a[yv]ed\s+)?Effective\s+date(?:\b|s\b(?![^\n]*\brepeal))|^(?:The\s+)?provisions\s+of\s+this\s+act\s+shall\s+(?:become|be)\s+"
            r"effective\s+(?:from|on)\b|^This\s+act\s+(?:is|becomes|shall\s+become)\s+effective\s+(?:from|on)\b",
            re.I,
        ),
    ),
    ("retroactivity", re.compile(r"^Retroactiv", re.I)),
    ("applicability", re.compile(r"^Applicability\b", re.I)),
    # not "CONDITIONAL EFFECTIVE DATE OF FOREIGN TEACHER EXCHANGE", a part's condition (1956 ch. 76); "Conditional
    # enactment of ... AHCCCS eligibility" is (1997 Prop. 203, sec. 5: "Section 4 of this act does not become effective")
    ("conditional", re.compile(r"^Conditional\s+(?:enactment|effective\s+date(?!\s+of\b))\b", re.I)),  # 1998 4th s.s. ch. 4
    ("purpose", re.compile(r"^(?:Purpose|Legislative\s+(?:intent|findings))\b", re.I)),
    ("renumber", re.compile(r"^Renumber\b", re.I)),
    ("conforming", re.compile(r"^Conforming\s+legislation\b", re.I)),
    (
        "heading_change",
        re.compile(
            r"^(?:Heading|Article heading|Chapter heading|Designation)\s+changes?\b|^Title\s+(?:change|of\s+(?:article|chapter))\b|^The (?:title |article |chapter )?(?:heading|designation) (?:of|for)\s*title",
            re.I,
        ),
    ),
    (
        "other",
        re.compile(
            r"^(?:Exemption|Appropriations?|Legislative\s+(?:intent|findings)|Severability|Short\s+title|Definitions?|Intent|"
            r"Transfer|Rulemaking|Rule\s+making|Reporting|Report|Study|Task\s+force|Committee|Fund|Notwithstanding|Legislative council|Legislature)\b",
            re.I,
        ),
    ),
]
_CAPTION_LIKE = re.compile(r"^[A-Z][A-Za-z0-9 ,;:'\"()\-—–]{2,120}$")

_BILL_RES = [
    # "House Bill No. 13", and from 1963 on mostly "House Bill 2201" without the "No."
    re.compile(r"\(?\b(Senate|House)\s+Bill\s+(?:No\.?\s*)?(\d{1,4})\)?", re.I),
    re.compile(r"\b(SENATE|HOUSE)\s+BILL\s+(\d{1,4})\b"),
    # "S. B. 1291", and the print's OCR variants "H, B. 2624", "H, B, 2570", "S$. B. 1154", "HH. B. 2567"
    re.compile(r"(?<![A-Za-z])(H{1,2}|S)\$?[.,]\s?B[.,]\s?(\d{1,4})\b|(?<![A-Za-z])([SH])B\s?(\d{4})\b"),
    # "(S. B. No. 1.)", "(H. B. No. 22.)" (1913)
    re.compile(r"(?<![A-Za-z])([HS])[.,]\s?B[.,]\s?No[.,]?\s*(\d{1,4})\b"),
    # "S.B." read as "8.B." or "5.B."; Senate bills are numbered from 1001
    re.compile(r"(?<![A-Za-z0-9])([85])\s?[.,]\s?B[.,]\s?(1\d{3})\b"),
]
# looser readings, tried only where the patterns above find nothing:
_BILL_RES_OCR = [
    # the 1915-35 prints as the OCR reads them: "(Senate. Bill 58.)", "(House Bill No, 121.)", "(Senate Bili No. 60.)",
    # "(Senate Bul No. 77.)", "(House-Bill No. 28)", "(House ‘Bill No. 101)", "(House Bill No: 166)", "(House Bill
    # No. .35)", "(Substitute House Bill: ‘No. 57.", "(SENATH BILL NO, 100)", "(SENATE BRILL NO, 4)"
    re.compile(
        r"\((?:Substitute\s+)?(Senate|SENATH|House)[.\-]?\s*[‘']?\s*B(?:ill|ili|ul|RILL)\b[.:]?\s*[‘']?\s*"
        r"(?:No\b\s*[.,:]{0,2}\s*\.?\s*)?(\d{1,4})\b",
        re.I,
    ),
    # 1933's "(H. Be. 32)", "(Ho B. 25)", "( He Bs 274 )", "(HE. B. 8)", "(EH. B. 87)", "(H.B.. 260)", "( Ho, Be 8 )"
    re.compile(r"\(\s*E?(H)(?:[eo]|E)?[.,]?\s*B[es]?[.,]{0,2}\s*(\d{1,4})\s*\)"),
]
# "AN ACT", "AN. ACT" (1912); the title ends at the enacting clause, as the OCR reads it too ("Be tt Enacted",
# 1912), or at a preamble ("WHEREAS, the City of Phoenix ...", 1912 ch. 5)
_ACT_TITLE = re.compile(r"AN\.?\s+ACT\b(.*?)(?=Be\s+[it]\S*\s+enacted|(?-i:\bWHEREAS\b)|$)", re.I | re.S)
_ENACTED = re.compile(r"Be\s+[it]\S*\s+enacted", re.I)
# a heading with no "AN ACT" line (1985 ch. 25: "CHAPTER 25 / HOUSE BILL 2122 / RELATING TO TAXATION OF INCOME; ...
# / Be it enacted"): the title is what stands between the chapter and bill lines and the enacting clause
_UNLABELLED_TITLE = re.compile(
    r"\A(?:\s*(?:\|?\s*CHAPTER\b[^\n]*|\(?(?:SENATE|HOUSE)\s+(?:BILL|CONCURRENT|JOINT)[^\n]*|[HS]\.\s?B\.?\s*\d+[^\n]*)\n)+"
    r"\s*((?:RELATING|AMENDING|REPEALING|MAKING|PROVIDING|ESTABLISHING|PRESCRIBING|APPROPRIATING|"
    r"AUTHORIZING|CREATING|TO\s)[^\n].*?)(?=\n\s*Be\s+[it]\S*\s+enacted)",
    re.I | re.S,
)
# a ballot measure whose volume prints only the governor's proclamation: its summary stands for the title
# ("PROPOSITION 306: Amends Sections 16-948 and 16-956, Arizona Revised Statutes; relating to ...", 2019)
_PROCLAIMED_TITLE = re.compile(r"PROPOSITION\s+\d{3}\s*:\s*(.+?)(?=\n\s*(?:YES|NO)\b|\bNOW,?\s+THEREFORE\b|$)", re.S)
_TITLE_CITES = re.compile(
    r"\b(?:AMEND(?:ING|S)|REPEAL(?:ING|S)|ADD(?:ING|S)|RENUMBER(?:ING|S))\s+SECTIONS?\s+([\dA-Z\-., AND]+?)(?:,\s*ARIZONA REVISED STATUTES|;|$)",
    re.I,
)
# "Governor" as OCR reads it: Govemor, Govermor, Goveror, Govemmor, Govenror, Goveruor (2015-17 especially); not
# "governing" or "government" ("resolutions approved by the governing boards")
_GOVERNOR = r"Gov[a-z]{2,5}(?:or|er|ar)\b"
_APPROVED = re.compile(
    r"(?:A?pp?r(?:[eo]v?e?d?)?|\br[eo]ved)\.?\s+by\s+th[e™]?\.?\s*"
    + _GOVERNOR
    + r"[\W_]{0,5}\s*([A-Z]\s?[a-z!\]]+)(?:\.\s*|[.'’:,]?\s+|['’:])((?:[\dIl|\]§&] ?){0,2}[\dIl|\]§&])\W{0,3}\s*(\d{4})\b",
    re.I,
)  # not "15875" (1975): the loose reading takes the session's year
# (1975-77: "Approved by th™Governor — April 20, 1976", "roved by the Governor -— June 27, 1976" with "Ap" lost, "Appro by
# the Governor", "Approved. by the Governor"; 1943 "Governor, Feb. 19, 1943."; 1947 "Governor—_March 18", "J uly 2";
# 2001 "_2yspproved by"; 2013 "June'19, 2013"; a day with a digit too many, "March 138, 1947", is read against the
# filing date: _day)
# the closing line with its "Approved" garbled or lost ("Appr d by the Governor - May 26, 1977", "by the Governor -
# June 11, 1975", "Approve: the Governor — May 21, 1976", "e Governor — June 13, 1975", "oved by the Governor ~ May 26,
# 1977"): the dash before the date
# marks it; read only from the act's last unit
_BY_GOVERNOR = re.compile(
    r"(?:\bby\s+th[e™]?\.?|\b(?:th)?e)\s*"
    + _GOVERNOR
    + r"\s*[-–—_~]{1,3}\s*([A-Z][a-z!\]]+)\.?\s+([\dIl|\]]{1,2})\W{0,3}\s*(\d{4})\b"
)
_FILED = re.compile(
    r"Fil\w{0,3}\s+in\s+the\s+Office\s+of\s+the\s+Secretary\s+of\s+State\W{0,3}\s*([A-Z][a-z]+)\.?\s+(\d{1,2})\W{0,3}\s*(\d{4})",
    re.I,
)
# to 1941 the act closes on its own line "Approved March 15, 1933." / "APPROVED FEBRUARY 25, 1933." (not the "approved
# March 3, 1927" of a citation inside a sentence)
_APPROVED_BARE = re.compile(
    r"^\W{0,3}(?:Approved|APPROVED)[:,]?\s+([A-Za-z]+(?:[’']y)?)\.?\s+([\dIl|]{1,2})(?:st|nd|rd|th|d|ST|ND|RD|TH|D)?\W{0,3}\s*"
    r"(\d{4})\W{0,3}(?:$|[.,]\s)",
    re.M,
)  # "Approved March 17th, 1921."; "APPROVED FEBRUARY 9TH, 1933. State of ..."; "APPROVED JUNE 23, 1933, State of ...";
# "Approved, March 14, 1913."; "Approved March 3d, 1921."; "Approved Feb’y 3rd, 1921."
_APPROVED_THIS = re.compile(
    r"^\W{0,3}Approved,?\s+this\s+([\dIl|]{1,2})(?:st|nd|rd|th|d)?\s+day\s+of\s+([A-Za-z]+),?\s*(\d{4})\b", re.M
)  # "Approved this 24th day of March, 1925." (1925-1929): the day first


# --- data ------------------------------------------------------------------


@dataclass
class Heading:
    bill: str | None
    bill_raw: str | None
    title_text: str
    enacting_clause: bool
    title_source: str = "ocr"  # or "read by glm-ocr+deepseek-ocr-2" (reading_title)
    bill_loose: bool = False  # read by _BILL_RES_OCR: the index drops it where another act of the volume has the bill


@dataclass
class Unit:
    number: str  # "1", "2", "12A"
    text: str  # body without front matter
    path: str | None = None
    pages: list[int] = field(default_factory=list)
    kind: str = "unclassified"  # amendment | other | <vocabulary> | unclassified
    heading: str | None = None  # caption text ("Delayed repeal", "Appropriation; ...")
    marked: str | None = None  # the body as given, when it shows struck wording as ~~deleted~~ or added as ++added++

    def __post_init__(self):
        # The struck wording is rough OCR of what the bill deleted: show it, never parse it.
        if self.marked is None and has_marks(self.text):
            self.marked, self.text = self.text, strip_struck(self.text).strip()


@dataclass
class Change:
    act_section: str
    action: str  # amend | add | repeal | renumber | add_chapter | add_article | mention
    section: str | None = None
    new_number: str | None = None
    scope_title: str | None = None
    scope_chapter: str | None = None
    scope_article: str | None = None
    basis: str | None = None
    target_kind: str = "ars"  # ars | session_law | bill
    confidence: str = "high"  # high | low
    eff_kind: str | None = None  # stated | retroactive | conditional
    eff_date: dt.date | None = None
    eff_clause: str | None = None
    eff_uncertain: bool = False
    # a session law the act amends or repeals (target_kind "session_law"): "Laws 2000, chapter 404, section 12"
    target_year: int | None = None
    target_session: str | None = None  # "regular" | "special-N" (the Nth special session)
    target_chapter: str | None = None
    target_section: str | None = None
    # a conditional row's retroactive day: the day its clause gives, kept beside the condition that holds it (1993 ch. 135
    # sec. 1, "effective retroactively to July 1, 1993, subject to the provisions of section 9", where sec. 9 holds it
    # until rules are adopted); the row stays conditional and undated
    applies_from: dt.date | None = None
    # read from a list of articles or chapters (``_scope_lists``), while the act is parsed; not stored
    listed: bool = field(default=False, compare=False, repr=False)
    # a heading only _ADDED_HEADING_PREFIXED reads: taken at its printed number, kept out of the title pairing; not stored
    printed: bool = field(default=False, compare=False, repr=False)


@dataclass
class ActEffective:
    kind: str  # general | emergency | stated | conditional | unknown
    date: dt.date | None
    clause: str | None
    uncertain: bool
    applies_from: dt.date | None = None  # act-level retroactivity, if any


@dataclass
class OverVeto:
    """An act the Legislature passed over the Governor's veto, as its closing lines print it: the day he disapproved
    it, and the day it became law (the last vote overriding the veto, or where none is dated, its filing)."""

    vetoed: dt.date | None
    overridden: dt.date | None


@dataclass
class ParsedAct:
    heading: Heading
    units: list[Unit]
    changes: list[Change]
    effective: ActEffective
    signed: dt.date | None
    unsigned: bool = False  # became law without the governor's signature (Ariz. Const. art. 5, sec. 7)
    signed_source: str | None = None  # "ocr", or "read by glm-ocr+deepseek-ocr-2" (reading_signed)
    over_veto: OverVeto | None = None  # passed over the Governor's veto: never signed (parse_over_veto)

    @property
    def units_total(self) -> int:
        return len(self.units)

    @property
    def units_classified(self) -> int:
        return sum(1 for u in self.units if u.kind != "unclassified")


# --- helpers ---------------------------------------------------------------


def _digits(s: str) -> str:
    return s.replace("I", "1").replace("l", "1").replace("|", "1").replace("]", "1")  # "May I], 2023": May 11


def parse_date(text: str) -> dt.date | None:
    """First 'Month D, YYYY' in text, tolerant of OCR glyphs in the digits."""
    for m in _DATE_RE.finditer(text):
        month = _MONTHS.get(m.group(1).lower())
        if not month:
            continue
        try:
            return dt.date(int(_digits(m.group(3))), month, int(_digits(m.group(2))))
        except ValueError:
            continue
    return None


# the words before a date that make it the last day before the change: "effective from and after December 31, 2010" is
# in force on January 1, 2011, as Legislative Council lists it; OCR's "fram", "fron", "trom", "from end", "afier",
# "from and_ after" (Laws 2022, ch. 1). "After" alone means the same ("This act is effective after December 31, 1994",
# 1994 ch. 290: in force January 1, 1995); "on and after" and "on or after" name the day itself
_FROM_AND_AFTER = re.compile(r"\b[ft]r[oa][mn]\s+[ae]nd[\W_]{0,2}\s*\W?af[ti]er\W{0,2}\s*$", re.I)
_BARE_AFTER = re.compile(r"(?<!\band\s)(?<!\bor\s)\baf[ti]er\W{0,2}\s*$", re.I)
# "after" naming the tax or fiscal years a change applies to, not when it takes effect ("effective for taxable years
# beginning after December 31, 1961", 1962 ch. 66): the date as printed
_YEARS_BEGINNING = re.compile(r"\b(?:taxable|tax|fiscal|calendar|income)\s+years?\s+beginning\s+after\W{0,2}\s*$", re.I)


_ORDINALS = {
    w: i
    for i, w in enumerate(
        "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth"
        " fifteenth sixteenth seventeenth eighteenth nineteenth twentieth".split(),
        start=1,
    )
}
_ORDINALS |= {f"twenty-{w}": 20 + i for w, i in list(_ORDINALS.items())[:9]}
_ORDINALS |= {"thirtieth": 30, "thirty-first": 31}
_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
# "the first day of July, 1937" (Laws 1937, ch. 27); "the first Monday in January, 1945" (1944 2nd S.S., ch. 30)
_WORD_DATE = re.compile(
    r"\bthe\s+(?P<ord>[a-z]+(?:-[a-z]+)?)\s+(?:day\s+of\s+(?P<month>[A-Za-z]+)|(?P<wd>[A-Za-z]+day)\s+(?:in|of)\s+"
    r"(?P<wmonth>[A-Za-z]+))\W{0,3}\s*(?P<year>(?:1[89]|20)\d\d)\b",
    re.I,
)


def _word_date(m: re.Match) -> dt.date | None:
    """The day a date written in words names: the nth day of a month, or the nth weekday in a month."""
    n = _ORDINALS.get(m.group("ord").lower())
    month = _MONTHS.get((m.group("month") or m.group("wmonth")).lower())
    if not n or not month:
        return None
    year = int(m.group("year"))
    if not m.group("wd"):
        try:
            return dt.date(year, month, n)
        except ValueError:
            return None
    if m.group("wd").lower() not in _WEEKDAYS or n > 5:
        return None
    first = dt.date(year, month, 1)
    d = first + dt.timedelta(days=(_WEEKDAYS.index(m.group("wd").lower()) - first.weekday()) % 7 + 7 * (n - 1))
    return d if d.month == month else None


# a date in a clause, its month in capitals too: new language an amendment prints in capitals ("BEGINNING ON JULY 1,
# 1998", 1997 2nd special session ch. 4 sec. 44)
_DAY_RE = re.compile(r"\b([A-Z][a-z]+|[A-Z]{3,9})\.?\s+([\dIl|\]]{1,2})\W{0,3}\s*(\d{4}|[\dIl|]{4})\b")


def effective_day(text: str) -> dt.date | None:
    """The first day in force that the first date in text gives ('Month D, YYYY', its month as printed or in capitals,
    or in words: "the first day of July, 1937", "the third Monday in January, 1980"): the day itself, or the day after
    it where it follows "from and after" (also "effective retroactively to from and after", "repealed from and
    after")."""
    found: list[tuple[int, dt.date]] = []
    for m in _DAY_RE.finditer(text):
        month = _MONTHS.get(m.group(1).lower())
        if not month:
            continue
        try:
            found.append((m.start(), dt.date(int(_digits(m.group(3))), month, int(_digits(m.group(2))))))
        except ValueError:
            continue
        break
    for m in _WORD_DATE.finditer(text):
        if d := _word_date(m):
            found.append((m.start(), d))
            break
    if not found:
        return None
    start, d = min(found)
    before = text[max(0, start - 60) : start]
    after = _FROM_AND_AFTER.search(before) or (_BARE_AFTER.search(before) and not _YEARS_BEGINNING.search(before))
    return d + dt.timedelta(days=1) if after else d


def _close_or_one(m: re.Match) -> str:
    """A ")" after a digit: the 1 OCR misread only where it ends a section number ("15-95)", not "paragraph 1)") that a
    citation's words follow (", Arizona Revised Statutes", "is amended", "to read"), and no "(" is open in the 300
    characters before it, however many abbreviations' stops or line breaks they hold ("(A.R.S. § 41-1092)", "(sec.
    13-1105)", "(as defined in\nsection 13-1105)" close their own parenthesis); else the ")" it is."""
    s, i = m.string, m.start()
    if not re.search(r"\d{1,2}-\d{1,5}(?:\.\s?\d{1,3})?$", s[max(0, i - 20) : i]):
        return ")"
    # a citation's words after it, or the next section of a list ("Sections 13-180), 13-1802, 13-1803 and 13-1804"), or
    # the word "section" before it ("as provided by section 38-49) shall"): not a project's number ("No. 10-74)")
    cited_after = re.match(
        r"\s*,?\s*(?:Arizona\b|A\.\s?R\.\s?S|to read\b|(?:is|are)\s+(?:amended|repealed|added|renumbered)|(?:and\s+)?\d{1,2}-\d)",
        s[m.end() : m.end() + 60],
    )
    named = re.search(r"(?i)(?:\bsections?|§)\s*\d{1,2}-\d{1,5}(?:\.\s?\d{1,3})?$", s[max(0, i - 40) : i])
    if not (cited_after or named):
        return ")"
    start = max(s.rfind("\n\n", 0, i) + 1, i - 300, 0)
    before = s[start:i]
    return ")" if before.count("(") > before.count(")") else "1"


def repair_citation(text: str) -> str:
    """Undo the OCR damage that recurs inside citation sentences only."""
    from azlex_tools.textkeys import unaccent

    text = unaccent(text) if re.search(r"[\u00c0-\u017f]", text) else text
    # ", Arizona Revised Statutes," as OCR damages it ("Arizona Reviesd Statutes", "Ariozna Revised Satutes"), anchored on
    # a number before and a verb after; "Arizona Statutes" with "Revised" lost
    text = re.sub(
        r"(?<=[\d\w])[,.]?\s*[\u2018\u2019'\"\u201c\u201d]*A[a-zA-Z]{2,8}\.?\s+[\u2018\u2019'\"\u201c\u201d]*(?:[KRrk][a-zA-Z\u00e9]{2,8}|evised)['\u2019]?\s*[-\u00a7]?\s*(?:\u00a7\s*)?"
        r"S[a-z]{3,8}['\u2019]?(?=[,.;:]?\s+(?:is|are|ic|fs|1s|i\s?s|\W{0,2}\s*amend)\b)",
        ", Arizona Revised Statutes",
        text,
    )
    text = re.sub(r"(?<=\d)(,?\s*)Arizona\s+Statutes(?=[,;]?\s+(?:is|are)\b)", r"\1Arizona Revised Statutes", text)
    text = re.sub(r"\b(\d{1,2}-\d{1,4})l([a-z]?)(?![A-Za-z\d])", r"\g<1>1\2", text)  # "12-70lc" is 12-701c
    text = re.sub(r"(?<=\d-)\](?=\d)", "1", text)  # "41-]758" is 41-1758
    # the decimal point read as a hyphen before a code name: "Sec. 42-227-01, Arizona" (1962 ch. 103), "Section 36-125 -08,
    # Arizona" (1983 ch. 266) are 42-227.01 and 36-125.08
    text = re.sub(r"\b(\d{1,2}-\d{1,5}) ?-(\d{2})(?=,?\s+(?:Arizona|A\.\s?R\.\s?S\.))", r"\1.\2", text)
    text = re.sub(
        r"(?<=\bas )((?:sections?\s+)?\d{1,2}-\d{2,4})\](?=[,.;]?(?:\s|$))", r"\g<1>1", text
    )  # "as section 49-41]" (2002 ch. 260)
    t = re.sub(r"\bA[rn]\w{0,2}zona\b|\bAriz[a-z]na\b", "Arizona", text)
    t = re.sub(r"\bArizona[\u2019'.,\s]{1,3}Code[.,]?\s+(?:o[ft]|Of)[.\s\-]{0,3}(?=1\d{3})", "Arizona Code of ", t)
    t = re.sub(r"\bArizona\s+Code\s+of\s+1(?!928|913)\d{3,4}\b", "Arizona Code of 1939", t)  # "of 1989", "of 19390"
    t = re.sub(r"\b[i1]\s+(?=amended\b)", "is ", t)
    t = re.sub(r"\b[A-Z][a-z]{0,2}[rzvt][iu]?[zuo]?ona\b(?=[.,\-]?\s*(?:a\s+)?R[ae]v)", "Arizona", t)
    t = re.sub(
        r"\bArizona[.,\-]?\s+(?:a\s+)?(?:R[ae]v\s?[il1]\s?s\s?[ae]d|Rev[a-z]{2}d|Rev\s?ised)[.,]?\s+St\w{1,3}t\w{2,5}\b",
        "Arizona Revised Statutes",
        t,
    )
    t = re.sub(r"\bArizona\s+Revised\s+St(?:at|a)\w{0,4}\b", "Arizona Revised Statutes", t)
    t = re.sub(r"\bR[ae]v[il1]sed\b", "Revised", t)
    t = re.sub(r"\bArizona[\s\W]{1,4}(?:\S{1,2}\s+)?Revised[\s\W]{0,4}(?:\S{1,2}\s+)?Statutes\b", "Arizona Revised Statutes", t)
    t = re.sub(r"\bArizona Revised(?=,?\s+(?:is|are)\s+(?:amended|repealed))", "Arizona Revised Statutes", t)
    t = re.sub(r"\b(?:is|1s)\s+s\s+(?=amended)", "is ", t)
    t = re.sub(r"\bamend-\s+ed\b", "amended", t)
    t = re.sub(r"(?i)\b(sections?\s+)(\d)\s(\d-\d{2,5})", r"\1\2\3", t)
    t = re.sub(r"(?<=\d)\.(?=\s+(?:article|chapter)\s+\d)", ",", t)
    # "Title 30, chapter 4, articie 5" (1988 ch. 290 sec. 6), "articla 1", "articTe 2": one article after a chapter's
    # number. Not a list ("articTés 1, 1.1, 1.2 and 1.3", 1985 ch. 190 sec. 7), which the parser does not read as one
    t = re.sub(r"(?i)(\bchapter\s+[\d.]+,\s*)artic(?:ie|la|te)(?=\s+[\d.]+\b)", r"\1article", t)
    t = re.sub(r"\b(Sections?)(?=\d)", r"\1 ", t)
    t = re.sub(r"\bArizona(?=Revised)", "Arizona ", t)
    t = re.sub(r"\b(amended\s+)b[sy]?[.\s]+(?=add)", r"\1by ", t)
    t = re.sub(r"\bamendedtoread\b|\bamendedtore\b", "amended to read", t)
    t = re.sub(r"(?<![A-Za-z])(is|are)(?=(?:amended|repealed|renumbered)\b)", r"\1 ", t)
    t = re.sub(r"(?<=\d)\s?[—–~-]{1,3}\s?(?=\d)", "-", t)
    t = re.sub(r"(?<=\d)[~`'’](?=-)|(?<=-)[~`'’](?=\d)", "", t)  # "28~-302.01" -> "28-302.01"
    t = re.sub(r"(?<=\b\d)~(?=\d)|(?<=\b\d\d)~(?=\d)", "-", t)  # "5~107.03" -> "5-107.03"
    t = re.sub(r"\b1s\s+(?=amended|repealed|renumbered|added)", "is ", t)
    # "| ]-806.03" -> "11-806.03", "| 6-550" -> "16-550": a title of two characters at most ("| 11-269.27" is not 111)
    t = re.sub(r"[|\]]\s*(?=[\d\]|]?-)", "1", t)
    t = re.sub(r"\|\s*(?=\d-\d)", "1", t)  # "| 1-269.27" -> "11-269.27" (not "1,000 | 2,000")
    t = re.sub(r"(?<=\d)\+\s?(?=\d)", "-", t)  # "28+ 7105" -> "28-7105"
    t = re.sub(r"(\d{1,2}-)\s(?=\d)", r"\1", t)  # "42- 242" -> "42-242"
    # "15-95), to read" -> "15-951": a ")" after a digit is a misread 1 only where no "(" opened earlier in the sentence
    # ("as defined in section 13-1105) and" closes its own parenthesis ~1,300 cites made up)
    t = re.sub(r"(?<=\d)\)(?=[,.\s]|$)", _close_or_one, t)
    t = re.sub(r"(?<=\d-)\](?=\d)", "1", t)  # "41-]758" -> "41-1758"
    # "32-1923.0|" -> "32-1923.01": after a section number only (not "1,000| 2,000", "totals 25| 30|")
    t = re.sub(r"(\d-\d{1,5}(?:\.\d{1,3})?)\|(?=[\s,.;)]|$)", r"\g<1>1", t)
    t = re.sub(r"(\d-\d{1,5}\.\d)\s\|(?=[\s,.;])", r"\g<1>1", t)  # "32-1923.0 | is amended" -> "32-1923.01"
    t = re.sub(r"(?<=\bsection )\|(?=[,.\s])", "1", t)  # "section |," -> "section 1,"
    t = re.sub(r"(\d{1,2}-\d) (\d{2,4})\b", r"\1\2", t)  # "42-1 1057" -> "42-11057"
    t = re.sub(r"(\d{1,2}-\d+)\.\s+(\d{2})\b(?!-\d)", r"\1.\2", t)  # "15-123. 45" -> "15-123.45"
    t = re.sub(r"(?<=\d)\s+(?=\.\d)", "", t)  # "36-125 .03" -> "36-125.03"
    t = re.sub(r"(\b\d{1,2}-\d{3,5}),(\d{2})(?![\d-])", r"\1.\2", t)  # "11-251,05" -> "11-251.05"
    t = re.sub(r"(\d-\d{2,5}\.0)[Il](?![A-Za-z0-9])", r"\g<1>1", t)  # "32-1178.0I" -> "32-1178.01"
    # a damaged verb: "is amend. ed", "is' amended", "is .amended", "are -repealed", "is amneded to read"
    t = re.sub(r"\bamend[-.]?\s*[\u2018\u2019'.;]*\s*ed\b", "amended", t)
    t = re.sub(r"\b(is|are)[\u2018\u2019\u201c'\".*=\-]+\s*(?=amend|repeal)", r"\1 ", t)
    t = re.sub(r"\b(is|are)\s+[\u2018\u2019\u201c'\".*=\-]+\s*(?=amend|repeal|by\s+add)", r"\1 ", t)
    t = re.sub(r"[\u2018\u2019\u201c'\".*]+\s*(?=by\s+adding)", "", t)
    t = re.sub(r"\bis\s+amending\s+by\s+adding", "is amended by adding", t)
    t = re.sub(r"\b((?:is|are)\s+(?:hereby\s+)?)further\s+(?=amended)", r"\1", t)
    # "be amended so as to read", "is hereby amended so as to read" (1912-1930s)
    t = re.sub(r"\bbe\s+amended(?=\s+(?:so\s+as\s+)?to\s+read)", "is amended", t)
    t = re.sub(r"\b(amended)\s+so\s+as\s+(?=to\s+read)", r"\1 ", t)  # "is hereby further amended" (1935 ch. 86)
    t = re.sub(r"\b((?:chapter|article|title)\s+\d+)[il]\b", r"\g<1>1", t)  # "chapter 2i", "title 4l" (1977 ch. 142)
    # a session law misprinted as a statute: "Laws 1976, chapter 32, section 1, Arizona Revised Statutes, is amended"
    # (1977 ch. 6, 1978 ch. 195, 1984 ch. 387)
    t = re.sub(
        r"^(Laws\s+(?:of\s+)?\d{4},[^.\n]{0,80}?chapters?\s+\d{1,3},\s*sections?\s+\d+[a-z]?"
        r"(?:(?:\s*,\s*|\s+and\s+|\s+through\s+)\d+[a-z]?)*),\s*Ariz\w*\s+Revised\s+Stat\w*,?(?=\s+(?:is|are)\b)",
        r"\1",
        t,
    )

    def _fz(m):
        w = m.group(2)
        for tgt in ("amended", "repealed"):
            if w.lower() != tgt and difflib.SequenceMatcher(None, w.lower(), tgt).ratio() >= 0.78:
                return m.group(1) + tgt
        return m.group(0)

    t = re.sub(r"(\b(?:is|are)\s+(?:hereby\s+)?)([A-Za-z]{5,9})(?=\.?\s+(?:to\s+read|by\s+add|as\s+provided))", _fz, t)
    t = re.sub(r"(\b(?:is|are)\s+(?:hereby\s+)?)(repe[a-z]{2,4}|ame[a-z]{2,6}|anend[a-z]*)(?=[.,]?\s*(?:Approved|$))", _fz, t)
    return t


_RANGE_RE = re.compile(r"(\d{1,2}-\d{1,5}(?:\.\d{1,3})?)\s+(?:through|to|thru)\s+(\d{1,2}-\d{1,5}(?:\.\d{1,3})?)")
_MAX_RANGE = 60


def expand_range(a: str, b: str) -> list[str]:
    """'45-317.01 through 45-317.15' -> the fifteen numbers; '13-581 through 13-584' -> four.
    Only ranges that step through one component of the same base are expanded."""
    ta, _, ra = a.partition("-")
    tb, _, rb = b.partition("-")
    if ta != tb:
        return []
    pa, pb = ra.split("."), rb.split(".")
    if len(pa) == len(pb) == 2 and pa[0] == pb[0] and pa[1].isdigit() and pb[1].isdigit() and len(pa[1]) == len(pb[1]):
        lo, hi, width = int(pa[1]), int(pb[1]), len(pa[1])
        if lo < hi <= lo + _MAX_RANGE:
            return [f"{ta}-{pa[0]}.{i:0{width}d}" for i in range(lo, hi + 1)]
    if len(pa) == len(pb) == 1 and ra.isdigit() and rb.isdigit():
        lo, hi = int(ra), int(rb)
        if lo < hi <= lo + _MAX_RANGE:
            return [f"{ta}-{i}" for i in range(lo, hi + 1)]
    return []


_LOOSE_SECTION_RE = re.compile(r"\b(\d{3}-\d{1,5}(?:\.\d{1,3})*)\b")  # "138-3109": a digit OCR'd into the title


def sections_in(text: str, ranges: bool = False, loose: bool = False) -> list[str]:
    out = []
    expanded: dict[str, list[str]] = {}
    if ranges:
        for m in _RANGE_RE.finditer(text):
            expanded[m.group(1)] = expand_range(m.group(1), m.group(2))
    for sm in SECTION_RE.finditer(text):
        s = sm.group(1)
        if not _SECTION_FULL.match(s):
            continue
        if (
            re.fullmatch(r"\d{1,2}-\d{1,2}", s)
            and re.match(r"\s\d{1,3}(?:\.\d{1,3})?\b(?!-)", text[sm.end() :])
            and not re.match(r"\s\d{1,3}\s+(?:and|through|to)\b", text[sm.end() :])
        ):
            continue
        for x in expanded.get(s, [s]):
            if x not in out:
                out.append(x)
    if not out and loose:
        out = list(dict.fromkeys(_LOOSE_SECTION_RE.findall(text)))
    return out


# --- citations: every ARS section a text refers to, however it is written -------------------

# "13-1401", "13-1401.01", "47-2A101"; at least three digits after the hyphen keeps "pages 1-2" out
CITE_NUMBER_RE = re.compile(r"\b(\d{1,2}-(?:\d{3,5}|\d[A-Za-z]\d{2,4})(?:\.\d{1,3})*)\b")
_CITE_SYMBOL = re.compile(r"(?:A\.?\s?R\.?\s?S\.?|§§?)\s*(?:§§?\s*)?(?:sections?\s+)?$", re.I)
_CITE_WORDS_BEFORE = re.compile(
    # possessive: a long list ("sections 28-5101.01, 28-5101.02 and 28-5101.03, to read") backtracked for seconds
    r"(?<![A-Za-z])(?:sections?|secs?\.|§§?)\s*+(?:(?:\d[\d.\-A-Za-z]*+|,|and|or|through|to)\s*+)*+$",
    re.I,
)
_CITE_LIST_TOKEN = re.compile(r"(?:and|or|through|to)\b|\d[\d.\-A-Za-z]*", re.I)
# federal public law and statute citations look like section numbers: "P.L. 93-288", "Pub. L. 95-118"
_NOT_ARS_BEFORE = re.compile(
    r"(?:P\.?\s?L\.?|Pub\.?\s?L(?:aw)?\.?|Public\s+Law|Private\s+Law|U\.?\s?S\.?\s?C\.?|Stat\.)\s*(?:No\.?\s*)?$", re.I
)
_ARS_START = re.compile(r"^Arizona\s+Revised\s+Statutes", re.I)


def _after_is_ars(after: str) -> bool:
    """True when the text after a number continues ', Arizona Revised Statutes' after at most a
    short list of further numbers ("13-1405 and 13-1406, Arizona Revised Statutes"). A token loop,
    not a nested-quantifier regex, because this runs on every number in the corpus."""
    rest = after.lstrip(" ,")
    for _ in range(12):
        m = _CITE_LIST_TOKEN.match(rest)
        if not m:
            break
        rest = rest[m.end() :].lstrip(" ,")
    return bool(_ARS_START.match(rest))


@dataclass
class Cite:
    section: str
    form: str  # ars_symbol ("A.R.S. § 13-1401") | ars_words ("section 13-1401, Arizona Revised Statutes") | section_word | bare
    context: str  # the surrounding phrase, for display and for checking


def _digital(text: str) -> str:
    """Digital text's one repair: a section number broken at a line's end ("section 45- 615."), and odd dashes."""
    text = re.sub(r"(?<=\d)[\u2010-\u2015\u2212]", "-", text)
    return re.sub(r"\b(\d{1,2}-)\s+(?=\d)", r"\1", text)


def cites_in(text: str, exclude: set[str] | None = None, ocr: bool = True) -> list[Cite]:
    """Every ARS section number mentioned in ``text``, once each, with how it was cited and where.
    ``exclude`` drops the text's own number (a compiled section citing itself in its heading). ``ocr`` False: clean
    digital text (the compiled statutes), which the OCR repairs would only damage."""
    out: dict[str, Cite] = {}
    flat = re.sub(r"\s+", " ", repair_citation(text) if ocr else _digital(text))
    for m in CITE_NUMBER_RE.finditer(flat):
        s = m.group(1)
        if exclude and s in exclude:
            continue
        before, after = flat[max(0, m.start() - 60) : m.start()], flat[m.end() : m.end() + 80]
        if _NOT_ARS_BEFORE.search(before[-24:]):
            continue  # a federal citation, not an ARS section
        if _CITE_SYMBOL.search(before):
            form = "ars_symbol"
        elif _after_is_ars(after):
            form = "ars_words"
        elif _CITE_WORDS_BEFORE.search(before):
            form = "section_word"
        else:
            form = "bare"
        ctx = flat[max(0, m.start() - 45) : m.end() + 45].strip()
        prev = out.get(s)
        rank = {"ars_symbol": 3, "ars_words": 3, "section_word": 2, "bare": 1}
        if prev is None or rank[form] > rank[prev.form]:
            out[s] = Cite(section=s, form=form, context=ctx)
    return list(out.values())


def strip_unit_prefix(text: str) -> tuple[str, str]:
    """'Sec. 3. Delayed repeal\\nSection ...' -> ('Delayed repeal\\nSection ...', '3')."""
    m = _UNIT_PREFIX.match(text)
    if not m:
        return text, ""
    return re.sub(r"^[\s“”‘’\"'>~.:;,|*-]{1,4}(?=[A-Za-z])", "", text[m.end() :]), m.group(1)


# --- heading -----------------------------------------------------------------


def parse_heading(chapter_text: str) -> Heading:
    bill = bill_raw = None
    head = "\n".join(chapter_text.split("\n")[:12])
    # the heading's own bill number comes first; a title may name other bills ("AS AMENDED BY SENATE BILL 1010")
    # the act's own bill is printed above its title ("CHAPTER 67 (House Bill No. 120) AN ACT"); a bill the title
    # names is one it amends ("To Amend Sec. 4. of House Bill No. 120, passed at the regular session", 1912)
    title_at = _ACT_TITLE.search(head)
    above = head[: title_at.start()] if title_at else head
    found = [m for m in (rx.search(above) for rx in _BILL_RES) if m]
    loose = not found
    found = found or [m for m in (rx.search(above) for rx in _BILL_RES_OCR) if m]
    if found:
        m = min(found, key=lambda m: m.start())
        groups = [g for g in m.groups() if g is not None]
        chamber = groups[0][0].upper()
        bill, bill_raw = f"{'SB' if chamber in 'S85' else 'HB'}{int(groups[1])}", m.group(0).strip()
    m = _ACT_TITLE.search(chapter_text)
    m = m or _PROCLAIMED_TITLE.search(chapter_text) or _UNLABELLED_TITLE.search(chapter_text)
    title = re.sub(r"\s+", " ", m.group(1)).strip(" .;,-") if m else ""
    return Heading(
        bill=bill,
        bill_raw=bill_raw,
        title_text=title,
        enacting_clause=bool(_ENACTED.search(chapter_text)),
        bill_loose=bool(bill) and loose,
    )


def title_citations(heading: Heading) -> list[str]:
    """ARS sections the act's title says it amends, repeals or adds."""
    found: list[str] = []
    for m in _TITLE_CITES.finditer(heading.title_text):
        for s in sections_in(repair_citation(m.group(1))):
            if s not in found:
                found.append(s)
    return found


# --- units -------------------------------------------------------------------


def classify_unit(unit: Unit) -> Unit:
    rest, _ = strip_unit_prefix(unit.text)
    first = next((l.strip() for l in rest.split("\n") if l.strip()), "")
    repaired = repair_citation(first)
    for kind, rx in _VOCAB:
        if rx.match(first):
            caption = re.split(r"\.\s", first, maxsplit=1)[0] if kind == "other" else first
            unit.kind, unit.heading = kind, caption.rstrip(".").split("\n")[0][:120]
            return unit
    if (m := re.match(r"^([A-Z][A-Z ,;'\-]{2,60})\.\s+[A-Z]", first)) and not re.match(r"^(?:SECTIONS?|TITLE)\b", first):
        rest_after = first[m.end() - 1 :]
        if re.match(r"^\s*(?:Sec(?:tion)?\.?\s*\d|Title\s+\d|Laws\s+(?:of\s+)?\d{4}|Subdivision)", rest_after):
            unit.kind, unit.heading = (
                "amendment",
                m.group(1).strip(),
            )  # "AMENDMENT. Section 1, chapter 101, Laws of 1955, is amended"
            return unit
        unit.kind, unit.heading = "other", m.group(1).strip()  # "EXEMPTION. The sum appropriated ..."
        return unit
    if (
        _ARS.search(repaired[:200])
        or _CODE.search(repaired[:200])
        or re.match(r"^(?:Title|Sections?|Laws|Subdivision|Sec\.?)(?=[\s\d])", repaired)
        or _SESSION_LAW_TARGET.search(repaired[:200])
    ):
        unit.kind, unit.heading = "amendment", None
        return unit
    if _CAPTION_LIKE.match(first.rstrip(".")) and len(first) <= 120:
        unit.kind, unit.heading = "other", first.rstrip(".")
        return unit
    if first:  # a plain sentence, an all-caps budget caption, or text starting "(a)" / a quotation
        caption = first[:1].isupper() and len(first) <= 120 and "." not in first[:-1]
        unit.kind, unit.heading = "other", (first[:120] if caption else None)
        return unit
    unit.kind = "unclassified"
    return unit


# the running head of a page the lead-in ran across ("is amended 746 CH-158 LAWS OF ARIZONA by adding article 3", 1974
# ch. 158; "LAWS OF ARIZONA CH - 102 235")
_RUNNING_HEAD = re.compile(
    r"\s(?:\d{1,4}\s+CH\s*[-—–]+\s*\d+\s+LAWS\s+OF\s+ARIZONA|(?:LAWS\s+OF\s+ARIZONA\s+)?CH\s*[-—–]+\s*\d+\s+LAWS\s+OF\s+ARIZONA\s+\d{1,4})(?=\s)"
)


_CODE_OF_1939 = re.compile(r"\b(?:Arizona\s+Code|Code\s+of\s+19(?:28|39)|Revised\s+Code)\b", re.I)


def _clean_lead_in(text: str) -> str:
    """A lead-in with the OCR's breaks taken out: a running page head inside it, "adding." ("is amended by adding.
    article 3", 1976 ch. 104), a number split at its hyphen or point ("sections 27- 531 to 27- 540", 1962 ch. 102;
    "36-784 to 36-784. 04, inclusive", 1970 ch. 164) and an article's number split at its point ("article 1. 1,")."""
    text = _RUNNING_HEAD.sub("", text)
    text = re.sub(r"\b(adding)[.,](?=\s)", r"\1", text)
    text = re.sub(r"\b(\d{1,2})-\s(\d{2,5})\b", r"\1-\2", text)
    text = re.sub(r"\b(\d{1,2}-\d{2,5})\.\s(\d{2})\b(?=\s*,?\s*(?:inclusive|to\s+read|and\b))", r"\1.\2", text)
    return re.sub(r"\b((?:article|chapter)s?\s+\d+)\.\s(\d)\b(?=\s*,)", r"\1.\2", text, flags=re.I)


# a section heading's number with a long dash ("§ 36—447. Definitions", 1981 ch. 320)
_HEADING_DASH = re.compile(r"(?<=\b\d)\s?[—–]-?\s?(?=\d)|(?<=\b\d\d)\s?[—–]-?\s?(?=\d)")  # "36—-447.06" too
_RANGE_IN = re.compile(
    r"(\d{1,2}[A-Z]?-\d{1,5}(?:\.\d{1,3})?)\s*,?\s*(?:to|through|thru)\s+(\d{1,2}[A-Z]?-\d{1,5}(?:\.\d{1,3})?)", re.I
)


def _order(number: str) -> tuple[str, int, float]:
    """'36-784.04' -> ('36', 784, 0.04): a section number's place in its title."""
    t, _, rest = number.partition("-")
    whole, _, dec = rest.partition(".")
    return t, int(whole) if whole.isdigit() else -1, float("0." + dec) if dec.isdigit() else 0.0


# the basis of an add a range's headings gave: the two vision readers' reading of the unit, where there is one, stands
# in its place (``with_rereads``)
_RANGE_HEADINGS = "in the lead-in's range, by the unit's headings"


def _range_by_headings(added: str, secs: list[str], unit: Unit) -> list[str]:
    """The sections a lead-in's range adds where the range would not expand: an end the OCR misread ("sections 45-2351
    to 45-2871, inclusive" for 45-2371, 1959 ch. 113; "24-901 through 94-917", 1956 ch. 93) or a decimal end
    ("36-784 to 36-784.04", 1970 ch. 164). The range is a claim about which numbers exist; the unit's own section
    headings inside it, two or more, are the adds, with its first number, which the lead-in prints. The misread end the
    parser took alone goes when no heading prints it. Numbers with no heading are not added: ranges skip numbers."""
    out = list(secs)
    body = _HEADING_DASH.sub("-", strip_unit_prefix(unit.text)[0])
    heads = [
        h
        for h in dict.fromkeys(
            _ADDED_HEADING.findall(body) + _ADDED_HEADING_PREFIXED.findall(body) + _ADDED_HEADING_RUN_ON.findall(body)
        )
        if _SECTION_FULL.match(h)
    ]
    for m in _RANGE_IN.finditer(added):
        lo, hi = m.groups()
        if lo in secs and (hi in secs or not secs):
            continue  # expanded
        kl, kh = _order(lo), _order(hi)
        if kl[1] < 0:
            continue
        top = kh[1:] if kh[1:] >= kl[1:] and len(kh[0]) == len(kl[0]) else (10**6, 0.0)
        # a point number's width is the end's ("3-391.083" inside "3-391 to 3-391.12" is a misread, 1964 ch. 111)
        width = len(hi.partition(".")[2]) or len(lo.partition(".")[2])
        inside = [
            h
            for h in heads
            if (k := _order(h))[0] == kl[0]
            and kl[1:] <= k[1:] <= top
            and (not (d := h.partition(".")[2]) or not width or len(d) == width)
        ]
        if len(inside) < 2:
            continue
        if hi not in heads and hi in out and hi != lo:
            out.remove(hi)
        for h in [lo, *inside]:
            if h not in out:
                out.append(h)
    return sorted(out, key=_order) if out != secs else secs


def _operative_clean(unit: Unit) -> str:
    """The operative sentence(s) of a unit: for a captioned unit ("Sec. 3.
    Delayed repeal") the text after the caption; in both cases everything up
    to the first ':' that introduces quoted statute text."""
    body, _ = strip_unit_prefix(unit.text)
    if unit.kind == "amendment" and unit.heading and body.startswith(unit.heading):
        body = body[len(unit.heading) :].lstrip(". ")  # drop a caps caption ("AMENDMENT. Section 1, chapter 101 ...")
    if unit.kind != "amendment":
        first, _, rest = body.partition("\n")
        tail = re.sub(
            r"^(?:Delayed\s+repeal|Repealed|Repeals?|Repea[il1]|Renumber|Transfer\s+and\s+renumber)\.?\s*", "", first, flags=re.I
        )
        body = (tail + "\n" + rest) if tail.strip(" .,;:-") else rest
    # the introducing colon may sit in a later paragraph when a text layer broke the line
    head = body[:4000]
    head = (
        re.sub(
            r"(\b(?:is|are|1s|iS)\s*)[:;]\s*(?=(?:[\u2018\u2019'\".*=\-]+\s*)?(?:a|v)?(?:amend|repeal|renumber))",
            r"\1 ",
            head[:400],
        )
        + head[400:]
    )
    head = re.sub(r"(?<=\d):(?=\d{2}\b)", ".", head[:200]) + head[200:]
    head = re.sub(r"(\d-\d{3,5}):\s*(?=A\w+\s+R\w+)", r"\1, ", head[:200]) + head[200:]
    head = re.sub(r"\b(Sections?)\s*:(?=\s*\d)", r"\1 ", head[:200]) + head[200:]
    head = re.sub(r"(?<=,):\s*(?=(?:article|chapter)\b)", " ", head[:200]) + head[200:]
    if not _CODE_OF_1939.search(head[:400]):  # the codes before 1956 keep the reading they had
        head = _clean_lead_in(head[:600]) + head[600:]
    cut = head.find(":")
    if cut >= 0:
        return repair_citation(head[: cut + 1])
    paras = [p for p in body.split("\n\n") if p.strip()]
    if len(paras) > 1 and (
        not _VERB.search(paras[0]) or (_DANGLING.search(paras[0]) and not _CLOSING.match(paras[1].lstrip(" -.,")))
    ):
        # the sentence ran across a paragraph break: no verb yet, or a verb whose date is in the next paragraph ("is
        # repealed on\n\nJanuary 1, 1994.", 1988 ch. 237 sec. 21)
        return repair_citation(paras[0] + " " + paras[1])
    return repair_citation(paras[0] if paras else "")


# a first paragraph that ends on a date's lead-in or inside the date ("from and after December 31,\n\n2007.", 2001
# ch. 267 sec. 3), the rest in the next. Not on any comma: a renumbering sentence broken after one (2011 ch. 1 sec. 56)
# is read whole by renumber_sentences, under its own basis
_DANGLING = re.compile(
    r"(?:\b(?:on|from\s+and\s+after|effective|after)|\b(?:January|February|March|April|May|June|July|August|September"
    r"|October|November|December)\s+\d{1,2},?)\s*$",
    re.I,
)
# the act's closing lines, which no sentence runs into ("Approved by the Governor, June 21, 1988.")
_CLOSING = re.compile(r"(?:Approved|Filed|Passed)\b", re.I)


def _operative(unit: Unit) -> str:
    out = _operative_clean(unit)
    if unit.marked and not _VERB.search(out):
        alt = Unit(
            number=unit.number,
            text=re.sub(r"~~|\+\+", "", unit.marked).strip(),
            path=unit.path,
            pages=unit.pages,
            kind=unit.kind,
            heading=unit.heading,
            marked="",
        )
        alt_out = _operative_clean(alt)
        if _VERB.search(alt_out):
            return alt_out
    return out


# the order of the 1950s-70s acts: "Chapter 5, title 6", "Article 2 of chapter 1, title 42", "Title 44, article 1, chapter 10"
_SCOPE_CHAPTER_FIRST = re.compile(
    r"\b(?:A[rti]{2,3}cle\s+([\d.]+),?\s*(?:of\s+)?)?chapter\s+([\d.]+),?\s*(?:of\s+)?title\s+(\d{1,2})\b", re.I
)
_SCOPE_ARTICLE_FIRST = re.compile(r"\bTitle\s+(\d{1,2}),\s*article\s+([\d.]+),\s*chapter\s+([\d.]+)\b", re.I)


def _scope(subject: str) -> tuple[str | None, str | None, str | None]:
    m = _SCOPE.search(subject)
    if m and not m.group(2) and (late := re.search(r"chapter\s+([\d.]+),?\s*article\s+([\d.]+)", subject[m.start() :], re.I)):
        return m.group(1), late.group(1), late.group(2)  # "Title 36, Article 6, Chapter 6 Article 1" (Prop 201 of 2006)
    if not (m and m.group(2)):
        if r := _SCOPE_CHAPTER_FIRST.search(subject):
            return r.group(3), r.group(2), r.group(1)
        if r := _SCOPE_ARTICLE_FIRST.search(subject):
            return r.group(1), r.group(3), r.group(2)
    return (m.group(1), m.group(2), m.group(3)) if m else (None, None, None)


def _numbers(listed: str) -> list[str]:
    """ "2 through 7 and 10" as 2, 3, 4, 5, 6, 7, 10; "3, 4, 5 and 5.1" as listed."""
    toks, out = re.findall(r"\d+(?:\.\d+)?|through", listed), []
    for i, t in enumerate(toks):
        if t == "through" and 0 < i < len(toks) - 1 and toks[i - 1].isdigit() and toks[i + 1].isdigit():
            out += [str(x) for x in range(int(toks[i - 1]) + 1, int(toks[i + 1]))]
        elif t != "through":
            out.append(t)
    return out


_TITLES_REPEALED = re.compile(
    r"\bTitles\s+(\d{1,2}(?:\s*,\s*\d{1,2})*,?\s+and\s+\d{1,2}),\s*Arizona\s+Revised\s+Statutes,?"
    r"\s+are\s+repealed\b",
    re.I,
)


# a lead-in's added text naming one section, its number however misread ("section 34452", "a new section 238-681",
# "§ 13-1604", "\".. -gection 28-4459")
_ADDS_ONE_SECTION = re.compile(r"[\W\s]*(?:a\s+)?(?:new\s+)?[\W\s]*(?:\w?(?:section|ection)\b|§)", re.I)

_SO_RENUMBERED = re.compile(r"\bas\s+so\s+renumbered,?\s+(?:is|are)\s+(?:hereby\s+)?(?:further\s+)?amended\b", re.I)


_TRAILING_LETTER = re.compile(r"^\d{1,2}-\d+(?:[a-z]\d*|[A-Z])(?:\.\d+)?$")


def parse_unit_changes(unit: Unit) -> list[Change]:
    """Changes stated by one unit (amendment, repeal, delayed repeal, renumber). A repeal of several chapters or
    articles ("Title 42, chapters 2 through 7 and 10, Arizona Revised Statutes, are repealed", 1997 ch. 150) is one
    scope repeal for each."""
    out = _unit_changes(unit)
    out += _lettered_session_laws(unit, out)
    # an A.R.S. number with a letter after its digits ("41-133B" for 41-1338, 1976 ch. 104; "8-51i", "43-4i01") is no
    # section of the A.R.S.: read at low confidence (the letter inside the number, "47-2A101", "47-4A101", untouched)
    out = [
        replace(c, confidence="low")
        if c.target_kind == "ars"
        and c.confidence == "high"
        and (_TRAILING_LETTER.match(c.section or "") or _TRAILING_LETTER.match(c.new_number or ""))
        else c
        for c in out
    ]
    moved = [c for c in out if c.action == "renumber" and c.section and c.new_number and c.confidence == "high"]
    if (
        len(moved) == 1
        and not any(c.action == "amend" and c.section == moved[0].new_number for c in out)
        and (so := _SO_RENUMBERED.search(re.sub(r"\s+", " ", _operative(unit))))
    ):
        # "Section 13-1293 ... is transferred and renumbered ... as section 13-3833, and as so renumbered, is amended
        # to read:" (1977 ch. 142, sec. 118): the act moves the section and changes its wording, under its new number
        out.append(
            Change(
                act_section=moved[0].act_section,
                action="amend",
                section=moved[0].new_number,
                basis=so.group(0),
                eff_kind=moved[0].eff_kind,
                eff_date=moved[0].eff_date,
                eff_clause=moved[0].eff_clause,
                eff_uncertain=moved[0].eff_uncertain,
            )  # fmt: skip
        )
    if re.search(r"\bdesignations?\s+of\s+(?:the\s+)?(?:titles?|chapters?|articles?)\b", _operative(unit), re.I):
        # "The designations of chapter 1; chapter 1, articles 1 through 3 ... are repealed" (1977 ch. 142, sec. 186):
        # the headings go, not the sections under them
        out = [c for c in out if not (c.action == "repeal" and not c.section and c.target_kind == "ars")]
    if (titles := _TITLES_REPEALED.search(re.sub(r"\s+", " ", _operative(unit)))) and any(
        c.action == "repeal" and not c.section and not c.target_kind == "session_law" for c in out
    ):
        # "Titles 2, 18 and 28, Arizona Revised Statutes, are repealed" (1995 ch. 132, the transportation recodification)
        bare = next(c for c in out if c.action == "repeal" and not c.section and not c.target_kind == "session_law")
        out = [c for c in out if c is not bare] + [
            replace(bare, scope_title=t, scope_chapter=None, scope_article=None, confidence="high", basis=titles.group(0))
            for t in _numbers(titles.group(1))
        ]
    return _numbered_scope_repeals(unit, _scope_lists(unit, out))


# a numbered item that repeals a chapter or article in its own sentence ("1. Sections 41-729 through 41-731 ... are
# repealed. 2. Title 41, chapter 4, article 8, Arizona Revised Statutes, is repealed. 3. Title 41, chapter 6.1 ... is
# repealed.", 1984 ch. 251 sec. 28)
_NUMBERED_SCOPE_REPEAL = re.compile(
    r"(?:^|\n)\s*\d{1,2}\.\s+Title\s+(\d{1,2}),\s*chapter\s+(\d+(?:\.\d+)?)(?:,\s*article\s+(\d+(?:\.\d+)?))?,"
    r"\s*Arizona\s+Revised\s+Statutes,?\s+(?:is|are)\s+repealed\b",
    re.I,
)


def _numbered_scope_repeals(unit: Unit, out: list[Change]) -> list[Change]:
    have = {(c.scope_title, c.scope_chapter, c.scope_article) for c in out if c.action == "repeal" and not c.section}
    for m in _NUMBERED_SCOPE_REPEAL.finditer(unit.text):
        key = (m.group(1), m.group(2), m.group(3))
        if key not in have:
            have.add(key)
            out.append(Change(unit.number, "repeal", scope_title=key[0], scope_chapter=key[1], scope_article=key[2],
                              basis=re.sub(r"\s+", " ", m.group(0)).strip()[:120]))  # fmt: skip
    return out


# a list of a chapter's articles or a title's chapters that the sentence repeals or moves: "Title 11, chapter 5, articles
# 1, 1.1, 1.2 and 1.3, Arizona Revised Statutes, are transferred" (1985 ch. 190, sec. 7, its "articTes" as the OCR read
# it); "Title 42, chapters 2 through 7 and 10 ... are repealed" (1997 ch. 150). A restatement ("The transferred sections,
# previously included in title 9, chapter 6, articles 1 ... 5, are renumbered") or a heading ("the headings of former
# title 45, chapter 3, articles 1 ...") is marked by ``pre``
_NUM = r"\d+(?:\.\d+)?"  # "2.1", not "4." ending a sentence
_LISTED = rf"{_NUM}(?:(?:\s*,\s*(?:and\s+)?|\s+and\s+|\s+through\s+){_NUM})+"
_SCOPE_LIST = re.compile(
    r"(?P<pre>previously\s+included\s+in\s+|headings?\s+of\s+(?:former\s+)?)?\bTitle\s+(?P<t>\d{1,2}),\s*"
    rf"(?:chapter\s+(?P<c>{_NUM}),\s*artic(?:le|te|ie)s|chapters)\s+(?P<list>{_LISTED})"
    r"(?P<tail>(?:(?!previously\s+included|becoming)[^.]){0,220}?)\b(?:is|are)\s+(?P<verb>repealed|transferred|renumbered)\b",
    re.I,
)
# a list joined to the first by "and" in the same sentence ("Title 2, chapters 1, 2 and 4 and title 18, chapters 1, 5, 6
# and 7, Arizona Revised Statutes, are repealed", 1973 ch. 146, sec. 85)
_JOINED_LIST = re.compile(
    rf"\btitle\s+(?P<t>\d{{1,2}}),\s*(?:chapter\s+(?P<c>{_NUM}),\s*artic(?:le|te|ie)s|chapters)\s+(?P<list>{_LISTED})", re.I
)


def _whole_chapter_stated(text: str, t: str, c: str) -> bool:
    """Whether ``text`` moves or repeals the whole of title ``t``, chapter ``c`` in a sentence of its own."""
    return bool(
        re.search(
            rf"\bTitle\s+{t},\s*chapter\s+{re.escape(c)},\s*Arizona\s+Revised\s+Statutes,[^.]{{0,200}}?\b(?:is|are)\s+"
            r"(?:transferred|repealed|renumbered)\b",
            text,
            re.I,
        )
    )


def list_scopes(unit: Unit) -> set[tuple]:
    """(action, title, chapter, article) of each scope row ``_scope_lists`` reads from the unit's lists, its clauses'
    too: the reading that takes the place of a sentence's low mention, which a review row settling that mention
    replaces in turn."""
    classify_unit(unit)
    return {
        (c.action, c.scope_title, c.scope_chapter, c.scope_article) for u in [unit, *_clauses(unit)] for c in _scope_lists(u, [])
    }


def _scope_lists(unit: Unit, out: list[Change]) -> list[Change]:
    """``out`` with one scope row for each article or chapter a list names (``_SCOPE_LIST``), in place of the row for the
    whole chapter or title the parser fell back to. Left as read: a chapter row another sentence of the unit states
    ("A. Title 41, chapter 32 ... is transferred ... Title 41, chapter 32, articles 1, 2 and 3 ... are transferred",
    2016 ch. 80, sec. 3); articles renumbered within their chapter, whose sections keep their numbers ("articles 3 and 4
    ... are renumbered as title 11, chapter 6, articles 5 and 6", 2010 ch. 244, sec. 6), which give no row."""
    text = re.sub(r"\s+", " ", _operative(unit))
    if not re.search(r"\b(?:artic(?:le|te|ie)s|chapters)\b", text, re.I) or re.search(
        r"\bdesignations?\s+of\s+(?:the\s+)?(?:titles?|chapters?|articles?)\b", text, re.I
    ):
        return out
    for m in _SCOPE_LIST.finditer(text):
        if m["pre"]:
            continue
        action = "repeal" if m["verb"].lower() == "repealed" else "renumber"
        after = text[m.end() : m.end() + 160]
        lists = [(m["t"], m["c"], m["list"])] + [(j["t"], j["c"], j["list"]) for j in _JOINED_LIST.finditer(m["tail"])]
        for t, c, listed in lists:
            if (
                action == "renumber"
                and c
                and re.match(
                    rf"(?:\s+and\s+renumbered)?\s+(?:within\s+chapter|(?:for\s+placement\s+)?as\s+(?:title\s+{t},\s*"
                    rf"chapter\s+{re.escape(c)},\s*)?articles?\b)",
                    after,
                    re.I,
                )
            ):
                continue  # renumbered within the chapter: the sections keep their numbers
            if c and _whole_chapter_stated(text, t, c):
                continue  # the whole chapter goes by another sentence; the list restates it
            want = [(t, c, u) if c else (t, u, None) for u in _numbers(listed.lower())]
            rows = [x for x in out if x.action == action and not x.section and x.target_kind == "ars"]
            broad = [
                x
                for x in rows
                if x.scope_title in (t, None)
                and (x.scope_chapter is None or bool(c and x.scope_chapter == c and not x.scope_article))
            ]
            held = {(x.scope_title, x.scope_chapter, x.scope_article) for x in rows if x not in broad}
            like = broad or rows or [x for x in out if x.action == action] or [x for x in out if x.action != "mention"]
            base = like[0] if like else Change(unit.number, action)
            if not broad:
                # a row of another sentence: the list's own date, else none ("B. Title 36, chapter 33, articles 2 and 3
                # ... are repealed from and after December 31, 1987", where A's chapter 32 goes after December 31, 1990:
                # 1984 Proposition 302, sec. 20)
                stated = re.match(
                    r"\s*(?:(?:effective\s+)?from\s+and\s+after|on|effective)\s+[A-Za-z]+\.?\s+\d{1,2},?\s*\d{4}", after, re.I
                )
                day = effective_day(stated.group(0)) if stated else None
                base = replace(
                    base,
                    eff_kind="stated" if stated else None,
                    eff_date=day,
                    eff_clause=stated.group(0).strip() if stated else None,
                    eff_uncertain=bool(stated) and day is None,
                )
            # the basis of the row the list replaces (a transfer's sentence, which says where the sections went; most
            # repeals have none); a transfer that replaces none quotes its sentence to its end
            if broad:
                basis = base.basis
            elif action == "renumber":
                end = re.search(r"(?<!\d)\.(?:\s+(?=[A-Z(])|\s*$)", text[m.start() : m.start() + 400])
                basis = text[m.start() : m.start() + (end.end() if end else 300)].strip()
            else:
                basis = None
            add = [
                replace(base, action=action, section=None, new_number=None, scope_title=w[0], scope_chapter=w[1],
                        scope_article=w[2], basis=basis, confidence="high", target_kind="ars", listed=True)
                for w in want
                if w not in held
            ]  # fmt: skip
            # the low mention the sentence fell back to (no scope read) goes with the rows that read it
            fell = [x for x in out if x.action == "mention" and not x.section and x.scope_title in (t, None)] if add else []
            out = [x for x in out if x not in broad and x not in fell] + add
    return [c for i, c in enumerate(out) if c not in out[:i]]


# in a restated session-law section, a sentence that repeals ("C. Sections 28-231 to 28-234, inclusive, ... and 41-196,
# Arizona Revised Statutes, are repealed effective at such time as ...") and where its subject can start
_REPEALED_VERB = re.compile(r"\b(?:is|are)\s+repealed\b", re.I)
_SUBJECT_START = re.compile(r"\b(?:Sections?|Title)\s+\d", re.I)
# words of a condition, not of a subject: "If the wastewater management authority ... has no debts ... incurred under
# title 49, chapter 2, article 11, ... or if the authority has made other provisions ..., sections 49-371 ... are repealed"
_CONDITION_WORDS = re.compile(r"\b(?:if|unless|when|incurred|under|pursuant)\b", re.I)
_LEADING_CONDITION = re.compile(r"^\W*(?:[A-H]\.\s+)?(?:if|unless|when|upon)\b", re.I)
_TRAILING_CONDITION = re.compile(r"\b(?:unless|if)\b", re.I)
# what a repeal waits on, after "repealed": "effective at such time as the governor by executive order declares ...",
# "if a federal reduced cigarette ignition propensity standard is enacted", "one year after the effective date of ..."
_REPEAL_WAITS = re.compile(
    r"(?:effective\s+)?(?:at\s+such\s+time\s+as|if\b|when\b|upon\b|on\s+the\s+date\b|as\s+soon\s+as\b"
    r"|(?:one|two|three|\d+)\s+(?:days?|months?|years?)\s+after\b)",
    re.I,
)
_DECIMAL = "\u2024"  # a section number's point, kept from ending a sentence


def _title_misread(sec: str, listed: list[str]) -> bool:
    """A number whose title is one digit off its neighbours' in the list, and whose number falls between theirs
    ("19-373" between 49-372 and 49-375): the neighbours' title misread."""
    if sec not in listed:
        return False
    i = listed.index(sec)
    if i == 0 or i == len(listed) - 1:
        return False
    before, after = listed[i - 1].split("-"), listed[i + 1].split("-")
    title, num = sec.split("-", 1)
    if before[0] != after[0] or before[0] == title or len(title) != len(before[0]):
        return False
    if sum(x != y for x, y in zip(title, before[0])) != 1:
        return False
    try:
        return float(before[1]) < float(num) < float(after[1])
    except ValueError:
        return False


def _restated_repeals(unit: Unit, have: list[Change]) -> list[Change]:
    """The repeals of A.R.S. sections that a session-law section, as a unit amends it to read, states. The amended law
    is not reparsed, so these are the unit's own: 1968 4th S.S. ch. 3 sec. 1 rewrote 1968 ch. 209 sec. 10 with a new
    subsection C repealing 41-196 and others when the Department of Public Safety became operative. Each carries the
    law it restates (``target_*``) so the index can drop one the amended section already held (its date moved, not a
    second repeal)."""
    amended = [c for c in have if c.target_kind == "session_law" and c.action == "amend" and c.target_section]
    if len(amended) != 1:
        return []
    text = re.sub(r"\s+", " ", unit.text)
    if not (m := re.search(r"\bamended\s+to\s+read\s*:?", text, re.I)):
        return []
    body = re.sub(r"(?<=\d)\.(?=\d)", _DECIMAL, text[m.end() :])
    body = re.split(r"\bApproved\s+by\s+the\s+Governor\b", body)[0]
    t = amended[0]
    out: list[Change] = []
    heading = body[:120].split(" A. ")[0]  # the restated section's own heading ("Sec. 6. Delayed repeal; conditions")
    for raw in re.split(r"(?<=[.;])\s+(?=[A-Z(])", body):
        if not (verb := _REPEALED_VERB.search(raw)):
            continue
        starts = [
            m.start()
            for m in _SUBJECT_START.finditer(raw, 0, verb.start())
            if not _CONDITION_WORDS.search(raw[m.start() : verb.start()])
        ]
        if not starts:
            continue
        lead, subject = raw[: starts[0]], raw[starts[0] :].replace(_DECIMAL, ".").strip()
        # the year the print struck, kept by the OCR beside the new one: "December 31, 2045 2020" is 2020
        subject = re.sub(r"(\b[A-Z][a-z]+\.?\s+\d{1,2},?\s*)\d{4}\s+(\d{4})\b", r"\1\2", subject)
        if re.match(r"Title\s+\d{1,2},\s*(?!\s|Arizona\b|chapter|article)", subject, re.I):
            continue  # "Title 48, ~~chapter~~ 36": the chapter's word struck, the title is not repealed whole
        # "as added by this act" is the restated law; "AND sections 2, 4 and 5 of this act" (2000 ch. 32) its own sections
        subject = re.sub(r",?\s*as\s+added\s+by\s+(?:section\s+\d+\s+of\s+)?this\s+act\s*,?", ",", subject, flags=re.I)
        subject = re.sub(r",?\s*and\s+sections?\s+\d+(?:[;,]?\s*(?:and\s+)?\d+)*\s+of\s+this\s+act\b", "", subject, flags=re.I)
        if re.search(
            r"\bLaws\s+\d{4}\b|\bthis\s+act\b|\bsections?\s+\d+\s+of\b", subject[: subject.lower().find("repealed")], re.I
        ):
            continue  # a session law's sections, or the act's own ("as added by this act" names the restated law's)
        sentence = raw.replace(_DECIMAL, ".").strip()
        # headed as the unit is, or "Section 41-1292.01" reads as the heading "Section 4"
        for c in _unit_changes(Unit(number=unit.number, text=f"Sec. {unit.number}. {subject}", kind="amendment")):
            if c.action != "repeal" or c.target_kind != "ars" or not (c.section or c.scope_title):
                continue
            tail = subject[subject.lower().rfind("repealed") + len("repealed") :].strip(" .")
            waits = (c.eff_date is None and tail and (_REPEAL_WAITS.match(tail) or waits_on_event(tail, None))) or (
                re.search(r"\b(?:if|unless|when|upon)\b", lead, re.I) or _TRAILING_CONDITION.search(tail)
            )
            waits = waits or re.search(r"\bconditional\b", heading, re.I)  # "Sec. 3. Delayed conditional repeal"
            if waits:  # a date the condition comes with stays: the repeal happens on it only if the condition holds
                c = replace(c, eff_kind="conditional", eff_clause=sentence[:300], eff_uncertain=c.eff_date is None)
            if c.section and _title_misread(c.section, sections_in(subject)):
                continue  # "19-373" between 49-372 and 49-375: a title misread, for a review row, not a number of its own
            out.append(
                replace(
                    c,
                    basis=f"restated in Laws {t.target_year}, ch. {t.target_chapter}, sec. {t.target_section}: {sentence[:160]}",
                    target_year=t.target_year,
                    target_session=t.target_session,
                    target_chapter=t.target_chapter,
                    target_section=t.target_section,
                )
            )
    return out


def _lettered_session_laws(unit: Unit, have: list[Change]) -> list[Change]:
    """Session laws a unit's lettered subsections change, beside the A.R.S. changes its opening sentence gives: "C. Laws
    1997, chapter 300, section 66, as amended by ..., is repealed from and after December 31, 2008." (delayed repeals)."""
    if unit.kind not in ("amendment", "repeal", "delayed_repeal", "other"):
        return []
    seen = {(c.target_year, c.target_session, c.target_chapter, c.target_section) for c in have if c.target_kind == "session_law"}
    out = []
    for m in re.finditer(r"(?:^|\n)\s*[A-Z]\.\s+((?:Laws|Sec(?:tion)?s?\.?\s*\d|Chap(?:ter|\.)?\s+\d)[^\n]{10,600})", unit.text):
        for c in session_law_changes(unit.number, m.group(1)):
            key = (c.target_year, c.target_session, c.target_chapter, c.target_section)
            if key not in seen:
                seen.add(key)
                out.append(c)
    return out


def _verbless(unit: Unit, text: str, n: str) -> list[Change]:
    """ "Section 32-2153, Arizona Revised Statutes, is amet. lei. *9 read:" (1972 ch. 110): the verb is lost to OCR, but the
    quoted statute heading below restates the number. Read as an amendment when the sentence names nothing else it could do."""
    if unit.kind != "amendment":
        return []
    m = re.match(r"^\W{0,3}(?:Sec(?:tion)?\.?\s*)(\d{1,2}-\d{1,5}[A-Za-z]?\d*(?:\.\d{1,3})*)\W{0,2}(?=\s|,|:|$)", text)
    if not m or not _SECTION_FULL.match(m.group(1)) or re.search(r"repea|transfer|renumber|add|chang", text[m.end() :], re.I):
        return []
    s = m.group(1)
    body, _ = strip_unit_prefix(unit.text)
    if not re.search(r"(?:^|[\n:])\s*[§ ]*" + re.escape(s) + r"[.,]?\s+[A-Z][a-z]", body[m.end() :]):
        return []
    return [Change(n, "amend", section=s, basis="verb unreadable; the quoted statute heading restates the number")]


# the codes before the 1939 Arizona Code, numbered by paragraph or section: the Revised Statutes of 1901 and 1913 in a
# Civil and a Penal Code each numbered on its own, the Revised Code of 1928 in one run
_OLD_CODES = ("rs1901", "rs1913", "rc1928")
_OLD_CODE_SUBJECT = re.compile(
    r"^\W*(?:That\s+)?(?:Paragraphs?|Pars?\.|Sections?|Secs?[.,])\s*((?:\d{1,4}[a-z]?\b[.,]?\s*(?:and\s+|&\s+)?)+)", re.I
)


def old_code_changes(n: str, text: str, code: re.Match, vm: re.Match, body: str = "") -> list[Change]:
    """ "That Paragraph 2498, of Chapter IV, Title 10, Revised Statutes of Arizona, 1913, Civil Code, be and the same is
    hereby amended" (1917 ch. 88), "Sec. 2158, Revised Code, 1928, is hereby amended" (1931 ch. 43): the paragraphs or
    sections an act amends or repeals in a code before the 1939 one, labelled with the code ("RS1913 Civil 2498",
    "RC1928 2158"), since no table carries them into the A.R.S.; only where the citation is the sentence's subject and
    the code, and for the Revised Statutes its Civil or Penal Code, is named."""
    if vm.group("renum") or vm.group("place"):
        return []
    near = text[: code.end() + 80]
    subject = re.sub(r"\s*\((?:sec|par)\.?\s*\d+[a-z]?\.?\)", "", text[: code.start()], flags=re.I)
    m = _OLD_CODE_SUBJECT.match(subject)
    # "Article 3, chapter 14, Revised Code of 1928, is amended by adding section 609b" (1937 ch. 36): the sections added
    holder = not m and vm.group("added") and re.match(r"\W*(?:That\s+)?(?:Art\w*\.?|Chap\w*\.?)\s+[\dIVXL]", subject, re.I)
    # the numbers run into the code's chapter, title or part, or its name: not "section 6, of an act amending
    # paragraphs 4892, ..." (1915 2nd s.s. ch. 9), a section of an act
    if not holder and (
        not m
        or not re.match(
            r"\W*(?:(?:of|in)\s+)?(?:the\s+)?(?:Chap\w*\.?|Title|Part|Art\w*\.?|Civil|Penal|Revised|R\.\s*S\.|$)",
            subject[m.end() :],
            re.I,
        )
    ):
        return []
    if re.search(r"Revised\s+Code|Code\s+of\s+1928", near, re.I) and re.search(r"1928", near):
        kind, label = "rc1928", "RC1928"
    elif year := re.search(r"Revised\s+Stat\w*(?:\s+of\s+Arizona)?,?\s*(?:of\s+)?(1901|1913|1918)", near, re.I):
        part = re.search(r"\b(Civil|Penal)\s+Code\b", near, re.I)
        if not part:
            return []
        y = "1913" if year.group(1) == "1918" else year.group(1)  # the OCR's "1918": there were no 1918 statutes
        kind, label = f"rs{y}", f"RS{y} {part.group(1).capitalize()}"
    else:
        return []
    if vm.group("added"):  # "amended by adding a paragraph to be designated Sec. 1352b" (1931 ch. 52)
        after = text[code.end() + vm.start() :][:300]  # the group stops at "Sec."'s point
        new = re.search(r"designated\s+(?:as\s+)?(?:Sec(?:tion)?\.?|Paragraph)\s*(\d{1,4}[a-z]?)\b", after, re.I)
        listed = re.match(
            r"\W*(?:(?:a\s+)?(?:new\s+)?(?:sections?|secs?\.|paragraphs?|pars?\.)\s*)((?:\d{1,4}[a-z]?\b[.,]?\s*(?:and\s+)?)+)",
            vm.group("added"),
            re.I,
        )
        if new:
            action, numbers = "add", [new.group(1)]
        elif holder and listed:
            action, numbers = "add", list(dict.fromkeys(re.findall(r"\d{1,4}[a-z]?", listed.group(1))))
        elif m:  # "Sec. 4412 ... is amended by adding new paragraph 7" (1937 ch. 25): a part of the section
            action, numbers = "amend", list(dict.fromkeys(re.findall(r"\d{1,4}[a-z]?", m.group(1))))
        else:
            return []
    else:
        assert m is not None  # not "added", so no holder: the check above returned when m is None
        action = "repeal" if vm.group("verb").lower().startswith("rep") else "amend"
        numbers = list(dict.fromkeys(re.findall(r"\d{1,4}[a-z]?", m.group(1))))
    basis = re.sub(r"\s+", " ", code.group(0))
    # a list is printed in order: a number out of it is misread ("3008, 3004, 3005, 8006, 3007", 1925 ch. 20 for 3003
    # and 3006)
    whole = [int(cast("re.Match[str]", re.match(r"\d+", x)).group(0)) for x in numbers]
    odd = {
        x for i, x in enumerate(numbers) if (i and whole[i] < whole[i - 1]) or (i + 1 < len(whole) and whole[i] > whole[i + 1])
    }
    # an added section's own heading reads another number: one of the two is misread ("adding section 1438a: Sec.
    # 1488a", 1939 ch. 28)
    if action == "add" and len(numbers) == 1:
        heading = re.search(r"(?::|follows\W*)\s*Sec[.,]?\s*(\d{1,4}[a-z]?)\b", re.sub(r"\s+", " ", body)[:900], re.I)
        if heading and heading.group(1) != numbers[0]:
            odd.add(numbers[0])
    return [
        Change(
            n,
            action,
            section=f"{label} {x}",
            target_kind=kind,
            basis=basis + ("; out of the list's order or its heading's number, likely misread" if x in odd else ""),
            confidence="low" if x in odd else "high",
        )
        for x in numbers
    ]


def _unit_changes(unit: Unit) -> list[Change]:
    if unit.kind == "other" and (
        cm := re.search(
            r"(?:^|\n|\.\s)\s*A\.\s+(Sections?\s+\d{1,2}-\d[^\n]{0,300}?Arizona Revised Statutes,?\s+(?:is|are)\s+(?:repealed|amended)[^\n]*)",
            unit.text,
        )
    ):
        sub = Unit(number=unit.number, text=f"Sec. {unit.number}. {cm.group(1)}", path=unit.path, pages=unit.pages)
        classify_unit(sub)
        return _unit_changes(sub) if sub.kind in ("amendment", "repeal") else []
    if unit.kind not in ("amendment", "repeal", "delayed_repeal", "renumber"):
        return []
    text = re.sub(r"\s+", " ", _operative(unit)).strip()
    n = unit.number
    if lead := re.match(
        r"^\W*(?:\w+\s+){0,2}the\s+following(?:\s+sections?)?\s+(?:is|are)\s+repealed"
        r"(\s+(?:(?:effective\s+)?from\s+and\s+after|on|effective)\s+[A-Z][a-z]+\.?\s+\d{1,2},?\s*\d{4})?\W*$",
        text,
        re.I,
    ):
        # "The following sections are repealed: 1. Section 43-102.02, Arizona Revised Statutes, ..." (1979 on)
        body, _ = strip_unit_prefix(unit.text)
        flat = re.sub(r"\s+", " ", repair_citation(body[:6000]))
        # an item can name one version: "Section 46-456, Arizona Revised Statutes, as amended by Laws 2003, chapter
        # 212, section 14" repeals that act's version, not necessarily the section (2004 ch. 148)
        listed = [
            Change(
                n,
                "repeal",
                section=sec,
                basis='listed under "the following are repealed"'
                + (
                    f"; the version {re.sub(r'[.;]+$', '', v.group(0)).lstrip(', ')}"
                    if (v := _VERSION.match(flat[m.end() :]))
                    else ""
                ),
            )
            for m in re.finditer(
                r"\bSections?\s+(\d{1,2}-[\d.A-Za-z,\s]+?|\d{1,2}-\d[^,]*?(?:\s+through\s+\d{1,2}-\d[\d.]*)?),?\s*"
                r"Arizona\s+Revised\s+Statutes",
                flat,
            )
            for sec in sections_in(m.group(1), ranges=True)
        ]
        # the list's other items: a title's chapter or article ("1. Title 36, chapter 4, article 8, Arizona Revised
        # Statutes. 2. Title 36, chapter 10, Arizona Revised Statutes", 1998 ch. 178 sec. 18), or a session law ("2. Laws
        # 1999, chapter 213, section 10", 2000 ch. 99 sec. 8)
        items = re.split(r"(?:^|\s)\d{1,2}\.\s+(?=[A-Z])", flat.split(":", 1)[1] if ":" in flat else "")[1:]
        for item in items:
            if sc := re.match(
                r"Title\s+(\d{1,2}),\s*chapter\s+(\d{1,2}(?:\.\d)?)(?:,\s*article\s+(\d{1,2}(?:\.\d)?))?,?\s*Arizona\s+Revised"
                r"\s+Statutes",
                item,
                re.I,
            ):
                version = _VERSION.match(item[sc.end() :])
                listed.append(
                    Change(
                        n,
                        "repeal",
                        scope_title=sc.group(1),
                        scope_chapter=sc.group(2),
                        scope_article=sc.group(3),
                        basis=re.sub(r"[.\s]+$", "", item[: sc.end() + (version.end() if version else 0)]).strip(),
                    )
                )
            elif re.match(r"Laws\s+\d{4}", item):
                # the list's verb, which the item does not repeat
                said = re.sub(r"[.\s]+$", "", item) + " is repealed."
                listed += [c for c in session_law_changes(n, said) if c.action == "repeal"]
        if lead.group(1) and listed:
            day = effective_day(lead.group(1).strip())
            for c in listed:
                c.eff_kind, c.eff_date, c.eff_clause, c.eff_uncertain = (
                    "stated",
                    day,
                    re.sub(r"\s+", " ", text)[:300],
                    day is None,
                )
        if listed:
            return listed
    ars = _ARS.search(text)
    if not ars and (code := _CODE.search(text)):
        label = re.sub(r"\s+", " ", code.group(0))
        if "Arizona Code" in label:
            label = re.sub(r"1\d{3,4}", "1939", label)  # the only Arizona Code; OCR garbles the year
        subject, tail = text[: code.start()], text[code.end() :]
        vm = _VERB.search(tail)
        secs = sections_in(subject) if "1939" in label else []
        if (
            vm and not secs and "1939" in label and vm.group("added")
        ):  # "Article 5, chapter 66, Arizona Code of 1939, is amended by adding section 66-513b, to read:"
            return [
                Change(n, "add", section=s, target_kind="code1939", basis=label)
                for s in sections_in(vm.group("added"), ranges=True)
            ] or [Change(n, "mention", target_kind="code", confidence="low", basis=re.sub(r"\s+", " ", text[:200]))]
        if vm and secs:
            action = "repeal" if vm.group("verb").lower().startswith("repealed") else "amend"
            return [Change(n, action, section=s, target_kind="code1939", basis=label) for s in secs]
        if vm and "1939" not in label and (older := old_code_changes(n, text, code, vm, unit.text)):
            return older
        return [Change(n, "mention", target_kind="code", confidence="low", basis=re.sub(r"\s+", " ", text[:200]))]
    if not ars and re.match(r"^\s*Title\s+\d{1,2},\s*(?:chapter|article)\s+[\d.]+", text, re.I) and (vm0 := _VERB.search(text)):
        # "Title 36, chapter 3, article 2, is amended by adding section 36-326.01": the code name was dropped
        # (Prop 201 of 2006 has "Title 36, Article 6, Chapter 6 Article 1 is amended by adding a new 36-601.01")
        text = text[: vm0.start()] + "Arizona Revised Statutes, " + text[vm0.start() :]
        ars = _ARS.search(text)
    if (
        not ars
        and re.match(
            r"^\s*Sections?\s+\d{1,2}-\d{1,5}[^,]{0,12},\s*as\s+(?:amended|added|transferred(?:\s+and\s+renumbered)?|renumbered)\s+by\s+(?:(?:section\s+\d+\s+of\s+)?this\s+act\b|Laws\s+\d{4}\b)",
            text,
            re.I,
        )
        and (vm1 := _VERB.search(text))
    ):
        text = text[: vm1.start()].rstrip(", ") + ", Arizona Revised Statutes, " + text[vm1.start() :]
        ars = _ARS.search(text)
    if (
        not ars
        and re.match(
            r"^\s*Sections?\s+\d{1,2}-\d{1,5}(?:\.\d{1,3})?(?:(?:,\s*|\s+and\s+|\s+through\s+)\d{1,2}-\d{1,5}(?:\.\d{1,3})?)*"
            r"\s+(?:is|are)\s+(?:amended|repealed)\b",
            text,
            re.I,
        )
        and (vm2 := _VERB.search(text))
    ):
        # "Section 3-709 is amended to read:" (1967 ch. 58 omits the code's name; a pre-1956 act's is the 1939 Code's)
        text = text[: vm2.start()].rstrip(", ") + ", Arizona Revised Statutes, " + text[vm2.start() :]
        ars = _ARS.search(text)
    if not ars:
        if _SESSION_LAW_TARGET.search(text):
            return session_law_changes(n, text) or [
                Change(n, "mention", target_kind="session_law", confidence="low", basis=text[:200])
            ]
        if _BILL_TARGET.search(text):
            return [Change(n, "mention", target_kind="bill", confidence="low", basis=text[:200])]
        return _verbless(unit, text, n) or [Change(n, "mention", section=s, confidence="low") for s in sections_in(text)]
    subject, tail = text[: ars.start()], text[ars.end() :]
    basis = None
    if bm := _BASIS.search(tail[:400]):
        basis = _basis_digits(re.sub(r"\s+", " ", bm.group(0)).strip(" ,"))
    vm = _VERB.search(tail)
    if not vm:
        return (
            _verbless(unit, text, n)
            or [Change(n, "mention", section=s, basis=basis, confidence="low") for s in sections_in(subject)]
            or [Change(n, "mention", confidence="low", basis=text[:200])]
        )
    verb = vm.group("verb").lower()
    scope_first = None  # "Title 15, chapter 6, ARS, and sections 15-661 ..., ARS, are repealed": the scope and the sections
    if (
        re.match(r"\s*Title\s+\d", subject)
        and (extra := list(_ARS.finditer(tail[: vm.start()])))
        and vm.group("verb").lower().startswith("repealed")
    ):
        # "Title 15, chapter 6, Arizona Revised Statutes, and sections 15-661 and 15-692, Arizona Revised Statutes, are repealed"
        scope_first = subject
        subject = tail[: extra[-1].start()]
    subjects = sections_in(subject, ranges=True) or sections_in(subject, loose=True)
    title, chapter, article = _scope(scope_first or subject)
    if (
        title
        and not chapter
        and (
            garbled := re.search(
                rf"\b(?i:title)\s+{title},\s*(?i:chapter)\s+([\dIl|]{{1,3}}),(?:\s*(?i:article)\s+(\d+(?:\.\d+)?)\b)?",
                scope_first or subject,
            )
        )
        and re.search(rf"\btitle\s+{title},\s*chapter\s+{_digits(garbled.group(1))},", unit.text, re.I)
    ):
        # "Title 45, chapter I3, ..." (1985 ch. 190, sec. 24), "Title 9, chapter ll, ..." (1986 ch. 281, sec. 1) and
        # "Title 44, chapter Il, article 15" (1987 ch. 317, sec. 43): a 1 the OCR read as I or l, read as the chapter
        # where the act section prints it in digits too ("previously included in title 45, chapter 13"), not the whole
        # title
        chapter, article = _digits(garbled.group(1)), garbled.group(2)
    scope_also = False  # "Title 23 ... is repealed, and sections 36-661 through 36-675, ... are repealed": the scope stays
    if verb.startswith("repealed"):
        # "Sections 46-273 to 46-277, inclusive, ARS, and sections 46-279 to 46-281, inclusive, ARS, are repealed"
        scope_also = not subjects
        flat = _VERSION.sub("", text)
        for m2 in re.finditer(
            r"(?:,|\band\b)\s*(?:and\s+)?(?:the\s+)?[Ss]ections?\s+([\d\-.,\s]+?(?:(?:and|through|to)\s+[\d\-.]+[\d\-.,\s]*?)*)\s*,?\s*"
            r"(?:inclusive,?\s*)?(?:" + _ARS.pattern + ")",
            flat,
            re.I,
        ):
            if m2.start() >= ars.end() and re.search(r"repealed", flat[m2.end() : m2.end() + 160], re.I):
                subjects += [s2 for s2 in sections_in(m2.group(1), ranges=True) if s2 not in subjects]
    from_heading = False
    if not subjects and re.fullmatch(r"\W*(?:Sec(?:tion|\.)?\s*\W*)?", subject.strip(), re.I) and verb.startswith("amended to"):
        # "Section Arizona Revised Statutes, is amended to read:" (1978-1993): the number is in the quoted "§ 44-1848." heading
        hm = re.search(r"\u00a7\s*(\d{1,2}-\d{1,5}[A-Za-z]?\d*(?:\.\d{1,3})*)\.", unit.text) or re.search(
            r"(?:^|\n)\s*(\d{1,2}-\d{1,5}[A-Za-z]?\d*(?:\.\d{1,3})*)[.,]?\s+[A-Z][a-z]", unit.text
        )  # no "§" before it
        if hm and _SECTION_FULL.match(hm.group(1)):
            subjects, from_heading = [hm.group(1)], True
            basis = f"{basis + '; ' if basis else ''}number taken from the section's printed heading"
    loose = {s for s in subjects if not _SECTION_FULL.match(s)}  # kept so the act's title can correct them
    if from_heading:
        loose = set(subjects)
    if (
        not subjects
        and verb.startswith("amended")
        and re.match(r"\W*(?:Sec(?:tion|\.)?\s*\W*)?[\d\s.,\-]{3,14}$", subject.strip(), re.I)
        and (hm2 := re.search(r"(?:^|\n)\s*§?\s*(\d{1,2}-\d{1,5}[A-Za-z]?\d*(?:\.\d{1,3})*)[.,]?\s+[A-Z][a-z]", unit.text))
        and _SECTION_FULL.match(hm2.group(1))
        and re.sub(r"\D", "", re.sub(r"(?i)^\W*(?:Sec(?:tion|\.)?)?", "", subject)) == re.sub(r"\D", "", hm2.group(1))
    ):
        subjects, loose = [hm2.group(1)], {hm2.group(1)}
        basis = f"{basis + '; ' if basis else ''}number read as '{subject.strip()[-14:]}' in the body, {hm2.group(1)} in the quoted heading"
    out: list[Change] = []
    verb = re.sub(r"^[ae][mn]e[nmr][a-z]{1,2}ed", "amended", verb)
    verb = re.sub(r"^transfer\w{1,2}ed", "transferred", verb)
    verb = re.sub(r"^(amended|repealed)[.,;]\s*", r"\1 ", verb)
    verb = re.sub(r"^amended\s+(?:effective|from)\b(?!.*\badd).*", "amended to", verb)
    verb = re.sub(r"^amended(?:\s+\S{1,3})?\s+(?:read|ead|rcad)\b", "amended to", verb)
    verb = re.sub(r"^amended(?:\s+\w{1,3})?\s*[-–—]?\s*(?:t[oace]|fo)", "amended to", verb)
    verb = re.sub(r"^amended,\s+subject\s+to\b.*", "amended to", verb)
    verb = re.sub(
        r"^amended[\s\W]{0,6}(?:\w{1,3}[\s\W]{0,6})?(?:[tif]o|t[ace])(?:[\s\W]{0,6}(?:read|ead|road))?$", "amended to", verb
    )
    verb = re.sub(
        r"^\w{2,7}[.,]?\s*[-–]?\s*(?:(?:effective|from\s+and\s+after|as\s+provided\s+by\s+section\s+\d+\s+of\s+this\s+act)\b[^:;]{0,70}?,?\s*)?[bhd][yv]\s+(?:\S{1,2}\s+)?(?:a[dcl]d-?\s?i?\s?n[gaqez?]|enacting)",
        "amended by adding",
        verb,
    )
    if verb.startswith("amended to") or verb.startswith("amended as provided"):
        if not subjects and (m_raw := re.search(r"\b(\d{1,2}[. ]?\d{3,5}(?:\.\d{1,3})?)\s*[,;]?\s*$", subject)):
            subjects = [m_raw.group(1)]
            loose = set(subjects)  # hyphen lost: kept loose, only the title can confirm it
        for s in subjects:
            out.append(Change(n, "amend", section=s, basis=basis, confidence="low" if s in loose else "high"))
        if not subjects:
            out.append(
                Change(
                    n, "mention", basis=basis, confidence="low", scope_title=title, scope_chapter=chapter, scope_article=article
                )
            )
    elif verb.startswith("amended by adding"):
        added = vm.group("added") or ""
        plain_secs = sections_in(added, ranges=True)
        new_secs = _range_by_headings(added, plain_secs, unit)
        by_heads = new_secs != plain_secs
        # "adding article 4, section 15-851" (1967 ch. 117), "adding a new chapter 5, articles 1, 2, and 3, sections ..."
        # (1958 ch. 101): the article or chapter the sections are added in, itself added
        held_in = re.match(
            r"\W*(?:a\s+)?(?:new\s+)?(article|chapter)\s+(\d+(?:\.\d+)?)\s*,\s*(?:articles?\s+[\d.,\sand]+?,\s*)?sections?\b",
            added,
            re.I,
        )
        if new_secs and held_in and title is not None and {x.split("-")[0] for x in new_secs} == {title}:
            if held_in.group(1).lower() == "article" and chapter is not None and article is None:
                article = held_in.group(2)
                out.append(Change(n, "add_article", basis=repair_citation(added)[:120], scope_title=title,
                                  scope_chapter=chapter, scope_article=article))  # fmt: skip
            elif held_in.group(1).lower() == "chapter" and chapter is None:
                chapter = held_in.group(2)
                out.append(Change(n, "add_chapter", basis=repair_citation(added)[:120], scope_title=title,
                                  scope_chapter=chapter))  # fmt: skip
        if title is None and (whole := re.match(r"\W*(?:a\s+new\s+)?title\s+(\d{1,2})\b", added, re.I)):
            title = whole.group(1)  # "Arizona Revised Statutes, is amended by adding title 47" (1984 ch. 77)
        if new_secs:
            for s in new_secs:
                out.append(
                    Change(
                        n,
                        "add",
                        section=s,
                        basis=f"{basis + '; ' if basis else ''}{_RANGE_HEADINGS}" if by_heads else basis,
                        scope_title=title,
                        scope_chapter=chapter,
                        scope_article=article,
                    )
                )
        else:
            # a whole chapter or article: the sections are the headings in the quoted text
            kind = "add_article" if re.search(r"\barticles?\b", added, re.I) else "add_chapter"
            body, _ = strip_unit_prefix(unit.text)
            body = _HEADING_DASH.sub("-", body)  # "§ 36—447. Definitions" (1981 ch. 320)
            # the OCR's "(" for a title's leading 1 ("§ (6-1017. Unlawful acts by voters", 1979 ch. 209, title 16; "§ (0-1086.",
            # 1979 ch. 65, title 10), only where the lead-in's title is that number: never from the mark alone
            if title is not None and len(title) == 2 and title[0] == "1":
                body = re.sub(rf"(?m)^(§[ \t]*)\((?={title[1]}-\d)", r"\g<1>1", body)
            heads = [h for h in _ADDED_HEADING.findall(body) if _SECTION_FULL.match(h)]
            base = list(heads)
            prefixed = [h for h in _ADDED_HEADING_PREFIXED.findall(body) if _SECTION_FULL.match(h) and h not in heads]
            heads += prefixed
            heads += [h for h in _ADDED_HEADING_RUN_ON.findall(body) if heads and _SECTION_FULL.match(h)]
            commas: dict[str, str] = {}  # the number taken: the basis note
            for m in _ADDED_HEADING_COMMA.finditer(body):
                h = m.group(1)
                if heads and _SECTION_FULL.match(h) and h not in heads and {x.split("-")[0] for x in heads} == {h.split("-")[0]}:
                    fit = _comma_heading_fits(h, m.start(), body)
                    if fit and fit not in heads and fit not in commas:
                        commas[fit] = COMMA_HEADING if fit == h else f"{COMMA_HEADING}, as {h}; {fit} by the headings after it"
            for m in _ADDED_HEADING_BARE.finditer(body):
                h = m.group(1)
                if heads and _SECTION_FULL.match(h) and h not in heads and {x.split("-")[0] for x in heads} == {h.split("-")[0]}:
                    fit = _comma_heading_fits(h, m.start(), body)
                    if fit == h and h not in commas:
                        commas[h] = BARE_HEADING
            plain = list(heads)
            heads += list(commas)
            if not heads:
                heads = [
                    m.group(1)
                    for m in _ADDED_HEADING_INLINE.finditer(body)
                    if _SECTION_FULL.match(m.group(1)) and re.fullmatch(r"[A-Z,;'-]+", body[m.end(1) + 1 :].split()[0])
                ]
            captions = [
                m.group(1)
                for m in [*_ADDED_HEADING_CAPTION.finditer(body), *_ADDED_HEADING_CAPTION_CAPS.finditer(body)]
                if _SECTION_FULL.match(m.group(1)) and m.group(1) not in plain
            ]
            captions = list(dict.fromkeys(captions))
            heads = captions + [h for h in heads if h not in captions]
            # a heading the caption under an article's title reads (with its period or a comma) is no comma heading
            commas = {h: v for h, v in commas.items() if h not in captions}
            # when the unit's title went unread ("Titile 32, Arizona Revised Statutes", 1980 ch. 249), two or more
            # headings of one title witness it
            titles = {h.split("-")[0] for h in heads}
            witnessed = (
                title if title is not None else (next(iter(titles)) if len(titles) == 1 and len(set(heads)) >= 2 else None)
            )
            if (
                title is not None
                and len(titles) == 1
                and len(set(heads)) >= 2
                and (ht := next(iter(titles))) != title
                and len(ht) == len(title)
                and [(a, b) for a, b in zip(title, ht) if a != b] in ([d] for d in _CONFUSABLE_DIGITS)
            ):
                witnessed = title = ht  # "Title 86 ... adding chapter 26" over headings 36-2451 to 36-2453: one misread digit
            elif title is not None and len(titles) == 1 and len(set(heads)) >= 3 and (ht := next(iter(titles))) != title:
                # three or more headings of one title outvote the unit's ("Title 43, chapter 16 ... adding a new chapter 16"
                # over 24 headings 32-17xx, optometry: 1980 ch. 248)
                witnessed = title = ht
            # an added article or chapter with no section headings read: the quoted text opening with the same caption
            # ("ARTICLE 12. TOWING SERVICES") is the second witness
            captioned = bool(
                not heads
                and title is not None
                and (cn := re.search(r"\b(article|chapter)s?\s+([\d.]+)", added, re.I))
                and re.search(
                    r"(?im)^\W{0,4}" + cn.group(1) + r"\s+" + re.escape(cn.group(2).rstrip(".")) + r"[.,]?(?:\s|$)", body
                )
            )
            # "adding chapter 6, which is entitled "DAMS AND RESERVOIRS"": a heading only, the sections moved in by the act's
            # renumbering sentences (1987 ch. 2), so no section heading follows to witness it
            entitled = bool(
                title is not None
                and re.match(r"\W*(?:a\s+new\s+)?(?:chapter|article)\s+[\d.]+\s*,?\s*which\s+is\s+entitled\b", added, re.I)
            )
            # a heading only the prefixed form reads (the older forms, the run-on and inline headings and the captions
            # not reading it) is taken at its printed number and kept out of the act title's pairing (parse_act)
            older = set(base) | set(captions)
            if base:
                older |= set(_ADDED_HEADING_RUN_ON.findall(body)) | set(commas)
            else:
                older |= {  # the inline form, which reads only where no other form does
                    m.group(1)
                    for m in _ADDED_HEADING_INLINE.finditer(body)
                    if _SECTION_FULL.match(m.group(1)) and re.fullmatch(r"[A-Z,;'-]+", body[m.end(1) + 1 :].split()[0])
                }
            printed = set(prefixed) - older
            # the chapter or article the lead-in adds is where its headings' sections go ("adding chapter 13, article 1",
            # 1971 ch. 50 sec. 2; "adding article 3", 1976 ch. 104 sec. 6): one chapter, or one article of the scope's
            # chapter, never a list
            one_ch = re.match(
                r"\W*(?:a\s+)?(?:new\s+)?chapter\s+(\d+(?:\.\d+)?)\b(?:\s*,?\s*(?:and\s+)?article\s+(\d+(?:\.\d+)?)\b)?(?!\s*(?:,\s*\d|and\s+\d|through|to\s+\d))",
                added,
                re.I,
            )
            one_art = re.match(
                r"\W*(?:a\s+)?(?:new\s+)?article\s+(\d+(?:\.\d+)?)\b(?!\s*(?:,\s*\d|and\s+\d|through|to\s+\d))", added, re.I
            )
            head_ch, head_art = chapter, article

            def _caption_agrees(kind: str, num: str) -> bool:
                # where the quoted text prints captions of that kind, one must carry the lead-in's number ("adding article 1"
                # over "ARTICLE 7. NURSING CARE INSTITUTIONS", 1981 ch. 320 sec. 3: review row 1470; the act's own
                # "CHAPTER 117" heading beside "CHAPTER 7 LEGITIMACY OF CHILDREN" agrees, 1975 ch. 117)
                caps = re.findall(rf"(?m)^\W{{0,4}}{kind}\s+(\d+(?:\.\d+)?)\b", body)
                return not caps or num in caps

            if one_ch and chapter is None and _caption_agrees("CHAPTER", one_ch.group(1)):
                head_ch = one_ch.group(1)
                if one_ch.group(2) and _caption_agrees("ARTICLE", one_ch.group(2)):
                    head_art = one_ch.group(2)
            elif one_art and chapter is not None and article is None and _caption_agrees("ARTICLE", one_art.group(1)):
                head_art = one_art.group(1)
            for s in dict.fromkeys(heads):
                # a section heading inside the added article whose title matches the scope is the act's own addition
                sure = witnessed is not None and s.split("-")[0] == witnessed
                out.append(
                    Change(
                        n,
                        "add",
                        section=s,
                        basis=f"{basis + '; ' if basis else ''}{commas[s]}" if s in commas else basis,
                        confidence="high" if sure and commas.get(s, COMMA_HEADING) in (COMMA_HEADING, BARE_HEADING) else "low",
                        scope_title=title,
                        scope_chapter=head_ch if title is not None and s.split("-")[0] == title else chapter,
                        scope_article=head_art if title is not None and s.split("-")[0] == title else article,
                        printed=s in printed,
                    )
                )
            # the number added ("adding a new chapter 5", "adding articles 2 and 3"): the chapter's or article's own, which
            # the scope (the title, or the title and chapter it is added to) does not carry
            nums = []
            if cm := re.match(
                r"\W*(?:a\s+)?(?:new\s+)?(?:chapter|article)s?\s+([\d.]+(?:(?:\s*,\s*|\s+and\s+|\s+through\s+)[\d.]+)*)",
                added,
                re.I,
            ):
                nums = [
                    x.rstrip(".") for x in _numbers(cm.group(1).lower())
                ]  # "adding new chapters 11 through 19" (1997 ch. 150)
            if one_ch and one_ch.group(2) and chapter is None:
                # "adding chapter 13, article 1": the chapter, and its article (not an article 13)
                out.append(Change(n, "add_chapter", basis=repair_citation(added)[:120], scope_title=title,
                                  scope_chapter=one_ch.group(1), confidence="high" if heads or captioned or entitled else "low"))  # fmt: skip
                kind, nums, chapter = "add_article", [one_ch.group(2)], one_ch.group(1)
            # "Title 36, chapter 4, article 2 ... is amended by adding section 36-43 1.02" (1997 ch. 210 sec. 18), its number
            # misread: one section added to the scope, read from its heading; no chapter or article is added. Only where a
            # heading was read: with none ("adding section 23<791, to read: 23-791. Mages paid ...", one line, 1977 ch. 166
            # sec. 18), the add is nowhere else and the scope row stays for the review that corrects it (review row 211)
            said = added
            if not re.search(r"\w", added) and (lead := re.search(r"\badding\b(.{0,80}?)\bto\s+read\b", unit.text, re.I | re.S)):
                said = lead.group(1)  # the OCR's stray mark ended the added text: '... adding\n\n".. -gection 28-4459, to read:'
            one_section = (
                heads and _ADDS_ONE_SECTION.match(said) and not re.search(r"\b(?:chapters?|articles?|titles?)\b", said, re.I)
            )
            for num in [] if one_section else nums or [None]:
                out.append(
                    Change(
                        n,
                        kind,
                        basis=repair_citation(added)[:120],
                        scope_title=title,
                        scope_chapter=num if kind == "add_chapter" and num else chapter,
                        scope_article=num if kind == "add_article" and num else article,
                        confidence="high" if heads or captioned or entitled else "low",
                    )
                )
        # "Section 15-101 is amended by adding subsection C": the subject is the changed section
        if not new_secs and subjects and not re.search(r"\b(?:chapter|article|section)s?\b", added, re.I):
            out = [Change(n, "amend", section=s, basis=basis) for s in subjects]
    elif verb.startswith("rep"):
        rdate = effective_day(vm.group("rdelay") or "")
        eff: dict[str, Any] = (
            dict(eff_kind="stated", eff_date=rdate, eff_clause=vm.group(0).strip()) if vm.group("rdelay") else {}
        )
        if vm.group("rdelay") and rdate is None:
            eff["eff_uncertain"] = True
        elif (
            not vm.group("rdelay")
            and re.match(r"\s*:\s*$", tail[vm.end() :])
            and (two := _TWO_BRANCH_REPEAL.search(re.sub(r"\s+", " ", strip_unit_prefix(unit.text)[0])))
        ):
            # "is repealed: 1. From and after August 6, 2016, if the amendments ... are not approved ... 2. From and after
            # June 30, 2025, if [they] are approved" (2017 ch. 76 sec. 19, 35-319): a date on a condition, read by the
            # store where the index holds the vote
            eff = dict(eff_kind="conditional", eff_date=None, eff_clause=re.sub(r"\s+", " ", two.group(0))[:300],
                       eff_uncertain=True)  # fmt: skip
        if vm.group("rdelay") and _repeal_on_condition(text[: ars.end() + vm.start()], tail[vm.end() :]):
            # "If the wastewater management authority ... has no outstanding ... obligations ..., title 49, chapter 2,
            # article 11 ... is repealed on January 1, 2000" (1989 ch. 280 sec. 6); "is repealed on August 1, 2023 unless
            # the United States environmental protection agency approves ..." (2018 ch. 225 sec. 11): the day, if
            eff["eff_kind"] = "conditional"
        # two dated repeals in one sentence ("... is repealed effective July 1, 1997, and section 12-116 ... is repealed
        # from and after December 31, 1998"): each section the first date after it
        dated = [
            (m.start(), m.group(0))
            for m in re.finditer(
                r"\brepealed\s+(?:(?:effective\s+)?from\s+and\s+after|on|effective)\s+[A-Z][a-z]+\.?\s+\d{1,2},?\s*\d{4}", text
            )
        ]
        for s in subjects:
            own = eff
            if len(dated) > 1 and (at := text.find(s)) >= 0:
                after = next((d for d in dated if d[0] > at), None)
                if after and (day := effective_day(re.sub(r"^repealed\s+", "", after[1]))) and day != rdate:
                    own = {**eff, "eff_date": day, "eff_clause": after[1]}
            out.append(
                Change(
                    n,
                    "repeal",
                    section=s,
                    basis=_own_basis(text, s, subjects, basis),
                    confidence="low" if s in loose else "high",
                    **own,
                )
            )
        if scope_first and subjects:
            out.append(
                Change(
                    n,
                    "repeal",
                    basis=basis,
                    scope_title=title,
                    scope_chapter=chapter,
                    scope_article=article,
                    confidence="high",
                    **eff,
                )
            )
        if not subjects or (scope_also and title is not None):
            out.append(
                Change(
                    n,
                    "repeal",
                    basis=basis,
                    scope_title=title,
                    scope_chapter=chapter,
                    scope_article=article,
                    confidence="low" if title is None else "high",
                    **eff,
                )
            )
    elif verb.startswith("transferred") or (verb.startswith("renumbered") and vm.group("place") is not None):
        place = vm.group("place") or ""
        new = (
            sections_in(re.sub(r"^.*?\bas\s+(?:new\s+)?sections?\s+", "", place))
            if re.search(r"\bas\s+(?:new\s+)?sections?\s+", place)
            else []
        )
        pt, pc, pa = _scope(place)
        if len(new) == len(subjects) and subjects:
            for old, nw in zip(subjects, new):
                out.append(
                    Change(
                        n, "renumber", section=old, new_number=nw, basis=basis, scope_title=pt, scope_chapter=pc, scope_article=pa
                    )
                )
        else:
            for s in subjects:
                out.append(
                    Change(
                        n,
                        "renumber",
                        section=s,
                        basis=basis,
                        confidence="low",
                        scope_title=pt,
                        scope_chapter=pc,
                        scope_article=pa,
                    )
                )
            if not subjects:
                # "Title 9, chapter 6, Arizona Revised Statutes, is transferred and renumbered for placement in title 48 ...
                # as chapter 4" (1985 ch. 190): a scoped renumber, its sections placed by store. A subject naming several
                # chapters or articles ("articles 2, 2.1, 3, 4 and 5") is more than _scope reads, so it stays a mention.
                whole = title is not None and not re.search(r"\b(?:chapters|articles)\b", subject, re.I)
                out.append(
                    Change(
                        n,
                        "renumber" if whole else "mention",
                        basis=re.sub(r"\s+", " ", text[:200]),
                        confidence="high" if whole else "low",
                        scope_title=title,
                        scope_chapter=chapter,
                        scope_article=article,
                    )
                )
    elif verb.startswith("renumbered"):
        new = sections_in(vm.group("renum") or "", ranges=True)
        if len(new) == len(subjects):
            for old, nw in zip(subjects, new):
                out.append(Change(n, "renumber", section=old, new_number=nw, basis=basis))
        else:
            for s in subjects:
                out.append(Change(n, "renumber", section=s, basis=basis, confidence="low"))
    if verb.startswith(("transferred", "renumbered")) and (
        dm := re.search(r"\bfrom\s+and\s+after\s+(?:[-\u2013\u2014]\s*)?[A-Z][a-z]+\.?\s+\d{1,2},?\s*\d{4}", vm.group(0))
    ):
        # "Section 42-1342, ..., as added by this act, is transferred and renumbered from and after December 31, 1998, for
        # placement in title 42, chapter 5, article 1 ... as section 42-5030.01" (1998 3rd S.S. ch. 1 sec. 53): the move's own
        # day, not the act's
        d = effective_day(re.sub(r"\s+", " ", dm.group(0)))
        for c in out:
            if c.action == "renumber" and not c.eff_kind:
                c.eff_kind, c.eff_date, c.eff_clause, c.eff_uncertain = "stated", d, re.sub(r"\s+", " ", dm.group(0)), d is None
    if verb.startswith("amended") and (dm := _AMENDED_FROM.match(tail, vm.start("verb"), vm.start("verb") + 120)):
        # "Section 35-902, ..., is amended effective from and after December 31, 2016, to read:" (2016 ch. 372)
        d = effective_day(re.sub(r"\s+", " ", dm.group(0)))
        for c in out:
            if c.action in ("amend", "add", "add_article", "add_chapter") and not c.eff_kind:
                c.eff_kind, c.eff_date, c.eff_clause, c.eff_uncertain = "stated", d, re.sub(r"\s+", " ", dm.group(0)), d is None
    return out


_CONFUSABLE_DIGITS = {
    ("3", "8"),
    ("8", "3"),
    ("0", "8"),
    ("8", "0"),
    ("5", "6"),
    ("6", "5"),
    ("1", "7"),
    ("7", "1"),
    ("0", "6"),
    ("6", "0"),
    ("1", "4"),
    ("4", "1"),
}


def _ocr_near(body: str, title: str) -> bool:
    """True when two section numbers differ by one OCR-confusable digit or one inserted digit."""
    if body == title or len(body) < len(title):
        return False
    if len(body) == len(title):
        diffs = [(x, y) for x, y in zip(body, title) if x != y]
        return len(diffs) == 1 and diffs[0] in _CONFUSABLE_DIGITS
    if len(body) == len(title) + 1:  # "138-3109" for "13-3109", "438-1076" for "43-1076"
        return any(body[:i] + body[i + 1 :] == title and body[i].isdigit() for i in range(len(body)))
    return False


_PLACEMENT = re.compile(r"for\s+placement\s+(?:in|as)\s+(title\s+\d+[A-Z]?(?:,\s*(?:chapter|article)\s+[\d.]+){0,2})", re.I)
_PAIR_RE = re.compile(r"(\d{1,2}-\d{1,5}(?:\.\d{1,3})?)\s+as\s+(?:sections?\s+)?(\d{1,2}-\d{1,5}(?:\.\d{1,3})?)")


def renumber_pairs(unit: Unit) -> list[Change]:
    """'the first number being replaced by the second number as follows: 33-1602 as 32-2198, 33-1603 as ...'"""
    body, _ = strip_unit_prefix(unit.text)
    if not re.search(r"renumber|transferr|replaced by the second number|succeeded by the latter", body, re.I):
        return []
    pairs = [(o, n) for o, n in _PAIR_RE.findall(repair_citation(body)) if _SECTION_FULL.match(o) and _SECTION_FULL.match(n)]
    if len(pairs) < 2:
        return []
    seen = set()
    out = []
    for o, n in pairs:
        if o not in seen:
            seen.add(o)
            out.append(Change(unit.number, "renumber", section=o, new_number=n, basis="renumbering table"))
    return out


_RENUMBERED_AS = re.compile(
    r"(?:is|are)\s+(?:hereby\s+)?(?:transferred(?:\s+and\s+renumbered)?|renumbered)\b(?:[^.:;]|\.(?=\d))*?\bas\s+"
    r"(?:respectively,?\s+)?(?:a\s+)?(?:new\s+)?(?:sections?|§§?)\s+(?P<new>\d[^:;]*)",
    re.I,
)


def renumber_sentences(unit: Unit) -> list[Change]:
    """Each sentence of a unit that transfers or renumbers sections, whatever comes between the verb and "as":
    "Section 42-139.21, Arizona Revised Statutes, is transferred and renumbered for placement in ... as section
    42-2101" (a unit's second sentence, 1997 ch. 150), "sections 10-201 through 10-218 ... as sections 10-1801 through
    10-1818, respectively" (1996 ch. 76), "is renumbered from and after December 31, 1998 ... as section" (1998 ch. 1),
    "are transferred ... as respectively sections 14-3506 and 14-3507" (1973 ch. 75). Where the sentence first moves the
    article ("Title 11, chapter 3, article 8 ... is transferred ... as article 8, and existing §§ 11-551 through 11-555
    are renumbered, respectively, as §§ 12-281 through 12-285", 1982 ch. 168), the sections' own verb is the one read.
    The whole unit is read: 1996 ch. 76 sec. 7 lists its last renumberings past its 6,000th character."""
    body, _ = strip_unit_prefix(unit.text)
    if not re.search(r"transferred|renumbered", body[:3000], re.I):
        return []
    flat = re.sub(r"\s+", " ", repair_citation(body))
    out = []
    for sentence in re.split(r"(?<=[a-z)\d])\.\s+(?=[A-Z])", flat):
        m = old = None
        for verb in re.finditer(r"\b(?:is|are)\s", sentence):
            m = _RENUMBERED_AS.match(sentence, verb.start())
            if m is None:
                continue
            # the last list before the verb: "... as article 8, and existing §§ 11-551 ..."
            old = re.search(r".*(?:Sections?|§§?)\s+(\d{1,2}-[^:;]*?)(?:,?\s*Arizona\s+Revised|$)", sentence[: m.start()], re.I)
            if old:
                break
        if not old or m is None:
            continue
        olds = sections_in(old.group(1), ranges=True)
        news = sections_in(re.split(r",?\s*Arizona\s+Revised|\s+and,\s+as\s+so", m.group("new"))[0], ranges=True)
        if olds and len(olds) == len(news):
            out += [
                Change(unit.number, "renumber", section=o, new_number=n, basis="renumbering sentence")
                for o, n in zip(olds, news)
                if o != n
            ]
    return out


_AMENDS_SESSION_LAW = re.compile(
    r"^\W{0,3}(?:[A-Z][A-Za-z; ,]{0,60}?\s+)?Laws\s+\d{4},[^.:]{0,120}?\bsections?\s+\d+[^.:]{0,160}?\b(?:is|are)\s+amended\s+to\s+read\b",
    re.S,
)
_BEGINNING_ON = re.compile(
    r"\bBeginning\s+on\s+((?:" + "|".join(_MONTHS) + r")\s+\d{1,2},\s+\d{4})\b[^.]{0,300}?\btransferred\s+and\s+renumbered\b",
    re.I | re.S,
)


def _restated_from(unit: Unit) -> re.Match | None:
    """The day an amended session-law transfer section gives its renumberings, where the unit restates one with a day."""
    body = strip_unit_prefix(unit.text)[0]
    if not _AMENDS_SESSION_LAW.match(body[:400]):
        return None
    m = _BEGINNING_ON.search(body[:1200])
    return m if m and effective_day(m.group(1)) else None  # new language is printed in capitals


_MONTH_NAMES = "January|February|March|April|May|June|July|August|September|October|November|December"
# the last resort for a damaged line ("Approved by f& ernor —- June 6, 19°75", "Approved by the or - May 14, 1975"):
# "Approved by", a month and a day; the year is the session's when the printed one can't be read
# a day with a glyph run into it ("June 2&7", "May 8&6", "July 1&": Laws 1976, chs. 154 and 47; 1988, ch. 335) is no day:
# its first digit alone is not read (parse_signed also leaves a one-digit day with no year read after it, "May 2 Ye AN",
# 1975 ch. 35; "Fedruary 2 Filed", 1976 1st s.s. ch. 1, filed February 27, unless the filing line gives the same day)
_APPROVED_LOOSE = re.compile(
    r"\b(?!Appli)Ap\S{1,4}ed\s+by\b.{0,25}?\b([A-Z][a-z!]{2,8})\s+(\d{1,2})(?![&§])\b\W{0,3}\s*(\S{0,6})"
)  # "Appr¥ed ... Juna 27"


_MONTH_ABBREVIATIONS = {
    "Jan": "January",
    "Feb": "February",
    "Mar": "March",
    "Apr": "April",
    "Jun": "June",
    "Jul": "July",
    "Aug": "August",
    "Sep": "September",
    "Sept": "September",
    "Oct": "October",
    "Nov": "November",
    "Dec": "December",
}


def _month(word: str) -> str | None:
    """A month name as OCR gives it: "FEBRUARY", "Juna" (June), "Apri!" and "Apri]" (April), "Feb" (February), "J uly",
    "Mas" (May), "Apnl" (April)."""
    import difflib

    w = re.sub(r"[’']y$", "", re.sub(r"\s", "", word)).replace("!", "l").replace("]", "l").capitalize()  # "Feb’y"
    if w in _MONTH_NAMES.split("|"):
        return w
    if w in _MONTH_ABBREVIATIONS:
        return _MONTH_ABBREVIATIONS[w]
    close = difflib.get_close_matches(w, _MONTH_NAMES.split("|"), n=1, cutoff=0.6 if len(w) <= 5 else 0.75)
    return close[0] if close and close[0][0] == w[0] else None


def _day(month: str, token: str, year: int, after: str) -> dt.date | None:
    """The day of "March 18, 1947" as printed, or, where it is no day ("March 138", "May 38": a digit too many or
    misread), the reading of it one digit shorter that falls on or up to ten days before the act's filing date."""
    # "May §, 2023" (Laws 2023, chs. 124-126) and "May &, 2019" (Laws 2019, ch. 198): May 8; "May I 1, 2023": May 11
    guessed = "&" in token or " " in token
    token = _digits(token).replace("§", "8").replace("&", "8").replace(" ", "")
    mon = _MONTHS.get(month.lower())
    if not mon or not token.isdigit():
        return None
    f = _FILED.search(after[:400])
    filed = parse_date(f"{f.group(1)} {f.group(2)}, {f.group(3)}") if f else None
    if len(token) <= 2:
        try:
            d = dt.date(year, mon, int(token))
        except ValueError:
            d = None
        # a repaired glyph is trusted only when the act is not then approved after it was filed ("July 1&, 1988",
        # filed July 14: no reading)
        if d and not (guessed and filed and d > filed):
            return d
        if guessed:
            return None
    if not filed:
        return None
    best = None
    for i in range(len(token)):
        c = token[:i] + token[i + 1 :]
        try:
            d = dt.date(year, mon, int(c))
        except ValueError:
            continue
        if 0 <= (filed - d).days <= 10 and (best is None or d > best):
            best = d
    return best


# the closing note of a bill the governor neither signed nor vetoed: "... such bill shall become a law in like manner as
# if he [sic] had signed it" (2006-2022; "in like manner if he", 2021 ch. 447), "(This bill having remained with the Governor ten days ... has become law in
# like manner as if he had signed it ...)" (1979); "This bill having remained with the Governor five days, Sundays
# excepted, and the Legislature being in session, has become a law this ..." (1915-2004), "This bill having not been
# returned to the Legislature within 5 days ... has become law this 29th day of March, 2006"; and "... was filed in the
# Office of the Secretary of State, April 17, 1991, without the Governor's signature" (1934, 1989-1997); "..., it became
# a law this 7th day of March, A. D., 1919" (1915-1927; "hecame", Laws 1919, ch. 43); "... and not having been filed
# with his objections, will become a law the 1st day of January, 1971" (Laws 1969, ch. 146); "withoutthe" (1991 ch. 322);
# "... become law without the signature of the Governor this 21st day ..." (2001 2nd special session, ch. 8); "had signe
# it" (2008 ch. 34); "having remained with the Governor five days" with the rest of the note lost (2001 ch. 123)
_UNSIGNED = re.compile(
    r"\b(?:become|became)\s+(?:a\s+)?law\s+in\s+like\s+manner\s+(?:as\s+)?if\s+(?:he|she)\s*(?:\[sic\]\s*)?"
    r"(?:had\s+)?sign(?:ed|e\b)|\bhaving\s+(?:remained\s+with|not\s+been\s+returned)[^.]{0,250}?\b(?:ha(?:s|ve)\s+become|(?:it\s+)?[bh]ecame|will\s+become)\s+"
    r"(?:a\s+)?law\b|\bwithout\s*(?:the\s*)?Governor.?s\s+signature\b|\bwithout\s+the\s+signature\s+of\s+the\s+Governor\b"
    r"|\bhaving\s+remained\s+with\s+the\s+Governor\s+\w+\s+days\b",
    re.I,
)


# the closing lines of an act passed over the Governor's veto (1912-1976): "Disapproved by the Governor—March 17, 1949, /
# Passed the House and Senate, the governor's veto, notwithstanding—March 18, 1949. / Filed in the Office of the
# Secretary of State—March 19, 1949." (Laws 1949, ch. 59); "DISAPPROVED by the Governor, February 17, 1943. / Passed the
# Legislature notwithstanding the Governor's veto and filed ..." (1943 ch. 11); "Passed over the Governor's veto and filed
# ..." (1927 ch. 96); "This Bill having been returned by the Governor with his objections thereto, and, after
# reconsideration, having passed both Houses by two-thirds vote of each House, has become a law this the 2nd day of
# April, A. D. 1912, the Governor's veto to the contrary notwithstanding" (1912 ch. 2); and with no "notwithstanding",
# "Vetded by the Governor — June 18, 1976 / Passed the Sende - June 21, 1976: 28 Ayes ..." (1976 ch. 104)
_DISAPPROVED = re.compile(
    r"\b(?:Disapproved|DISAPPROVED|Vet\w{1,2}ed)\s+by\s+the\s+" + _GOVERNOR + r"\W{0,4}\s*(?:on\s+)?"
    r"([A-Z][a-z]{2,8})\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b(?:\W{0,3}\s*(\d{4}))?",
    re.I,
)
_OVERRIDDEN = re.compile(
    r"\bveto\W{0,2}\s*(?:(?:to\s+)?the\s+contrary\W{0,2}\s*)?notwithstanding\b|\bover\s+the\s+" + _GOVERNOR + r".{0,2}s\s+veto\b"
    r"|\bnotwithstanding\s+the\s+" + _GOVERNOR + r".{0,2}s\s+veto\b",
    re.I,
)
_SIGNED_LINE = re.compile(r"(?<!Dis)(?<!DIS)\bApproved\s+by\s+the\s+" + _GOVERNOR, re.I)
_ON_DAY = re.compile(
    r"\b(?:(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,3})(?:st|nd|rd|th)?\b(?:\W{0,3}\s*(\d{4}))?"
    r"|(\d{1,2})(?:st|nd|rd|th)?\s+day\s+of\s+([A-Z][a-z]+),?\s*(?:A\.\s*D\.,?\s*)?(\d{4}))"
)


def _closing_day(m: re.Match, year: int | None) -> dt.date | None:
    """A date of an act's closing lines: a printed year one or two digits off the session's, and not the year either
    side of it, is the session's ("March 1, 1948" in the 1943 volume, as the index reads misread approval years; the
    year here is the general effective date's, 1982 for the special session of December 1981); no year, the session's."""
    if m.group(1):
        mon, day, y = _month(m.group(1)), m.group(2), m.group(3)
    else:
        mon, day, y = _month(m.group(5)), m.group(4), m.group(6)
    if y and year and int(y) not in (year - 1, year, year + 1) and sum(a != b for a, b in zip(y, str(year))) <= 2:
        y = str(year)
    y = y or (str(year) if year else None)
    if not (mon and y and day.isdigit()):
        return None
    try:
        return dt.date(int(y), _MONTHS[mon.lower()], int(day))
    except ValueError:  # "June 238, 1947"
        return None


def parse_over_veto(text: str, year: int | None = None) -> OverVeto | None:
    """The veto and its override an act's closing lines print, or None (an act the Governor signed, or that became law
    without his signature)."""
    tail = text[-1500:]
    veto = _DISAPPROVED.search(tail)
    over = _OVERRIDDEN.search(tail) or re.search(r"\breturned\s+by\s+the\s+Governor\s+with\s+his\s+objections\b", tail, re.I)
    if not (veto or over) or _SIGNED_LINE.search(tail):
        return None
    vetoed = _closing_day(veto, year) if veto else None
    year = year or (vetoed.year if vetoed else None)
    start = min(m.start() for m in (veto, over) if m)
    passed: list[dt.date] = []
    for line in re.split(r"\n+|(?<=[.;])(?<!\bA\.)(?<!\bD\.)\s+(?=[A-Z])", tail[max(0, start - 400) :]):  # not "A. D. 1912"
        if re.search(r"\bPassed\b|\bbecome\s+a\s+law\b|notwithstanding|\bover\s+the\b", line, re.I):
            passed += [d for m in _ON_DAY.finditer(line) if (d := _closing_day(m, year)) and (not vetoed or d >= vetoed)]
    if not over and not passed:
        return None  # a veto line and no vote after it: not an override read
    filed = list(_FILED.finditer(tail))
    overridden = max(passed) if passed else (_closing_day(_ON_DAY.search(filed[-1].group(0)), year) if filed else None)  # type: ignore[arg-type]
    return OverVeto(vetoed=vetoed, overridden=overridden)


def parse_signed(units: list[Unit], year: int | None = None) -> dt.date | None:
    for loose in (False, True):
        for u in reversed(units):
            text = re.sub(r"(?<=\d)\(\)(?=\d)", "0", u.text)  # "March 28, 2()23": a zero read as "()"
            if not loose:
                m = _APPROVED.search(text) or _APPROVED_BARE.search(text)
                month, day = (m.group(1), m.group(2)) if m else (None, None)
                if not m and (m := _APPROVED_THIS.search(text)):
                    month, day = m.group(2), m.group(1)
                mon = _month(cast(str, month)) if m else None
                d = _day(mon, cast(str, day), int(m.group(3)), text[m.end() :]) if mon and m else None
            else:  # the act's closing line only: the last unit's end ("approved by the board ... June 1" is statute text)
                if u is not units[-1]:
                    continue
                tail = text[-800:]
                g = next(
                    (
                        x
                        for x in _BY_GOVERNOR.finditer(tail)
                        if not re.search(r"Fil|Secretary", tail[max(0, x.start() - 30) : x.start()])
                    ),
                    None,
                )
                if g and (mon := _month(g.group(1))) and (not year or abs(int(g.group(3)) - year) <= 1):  # not "1577" for 1977
                    d = _day(mon, g.group(2), int(g.group(3)), tail[g.end() :])
                    if d:
                        return d
                m = _APPROVED_LOOSE.search(text[-600:])
                printed = re.sub(r"\D", "", m.group(3)) if m else ""
                if m and len(m.group(2)) == 1 and not printed:
                    # "May 2 Ye AN" over a filing on May 12 (1975 ch. 35): with no year read, a one-digit day may have
                    # lost its second digit; kept where the filing line gives the same day
                    f = list(_FILED.finditer(text[-600:]))
                    if not (f and _month(f[-1].group(1)) == _month(m.group(1)) and f[-1].group(2) == m.group(2)):
                        m = None
                y = int(printed) if len(printed) == 4 and year and abs(int(printed) - year) <= 1 else year
                mon = _month(m.group(1)) if m else None
                d = parse_date(f"{mon} {m.group(2)}, {y}") if mon and y and m else None
            if d:
                return d
    return None


# the verb of a condition ("shall not become effective", "becomes effective only after", "is not effective unless")
_CONDITION_VERB = re.compile(
    r"\b(?:shall|do|does|is|are|will)\s+(?:not\s+)?(?:become\s+|be\s+|take\s+)?(?:effective|effect)\b"
    r"|\bbecomes?\s+effective\b",
    re.I,
)
# "this act" as a condition's whole subject, with the sections it excepts ("The provisions of this act, except § 3 of
# this act, shall not")
_WHOLE_ACT_SUBJECT = re.compile(
    r"^\W{0,3}(?:[A-Z]\.\s+)?(?:(?:The\s+)?provisions\s+(?:of|contained\s+in)\s+)?this\s+act\b"
    r"(?P<rest>(?:(?!\bexcept\b).)*)(?:\bexcept\s+(?P<excepted>.*))?$",
    re.I | re.S,
)
# "as amended by section 3 of this act": the version a statute is named in, not one of the act's sections the subject
# names
_AS_BY_SECTION = re.compile(
    r"\bas\s+(?:amended|added|repealed)\s+by\s+sections?\s+[\d, ]+(?:and\s+\d+\s+)?of\s+this\s+act\b", re.I
)


def _condition_subject(text: str) -> str | None:
    """What a conditional-enactment sentence says waits: the words before its first verb of taking effect, from the
    start of that sentence; None where no such verb is read."""
    m = _CONDITION_VERB.search(text)
    if not m:
        return None
    return re.split(r"(?<=[a-z\d]\.)\s+(?=[A-Z])", text[: m.start()])[-1]


def _act_section_numbers(clause: str) -> list[str]:
    out: list[str] = []
    # every "section N of this act" of the sentence ("..., as amended by section 4 of this act and section 34-201, ..., as
    # amended by section 7 of this act are effective", 2009 ch. 101)
    for a, b in re.findall(
        r"(\d+)(?:\s+through\s+(\d+))?",
        " ".join(
            re.sub(r"(?<![A-Za-z\d])[Il|]{1,2}(?![A-Za-z\d])", lambda x: "1" * len(x[0]), m.group(1))
            for m in _OF_THIS_ACT.finditer(_CHAPTER_SECTION_CITED.sub("chapter", clause))
        ),
    ):  # "Sections 50 through 98 of this act" (2011 ch. 281); "Sections 1 through 449" (1997 ch. 1, 506 sections)
        nums = [str(n) for n in range(int(a), int(b) + 1)] if b and 0 < int(b) - int(a) < 600 else [a]
        out += [n for n in nums if n not in out]
    return out


# "as amended by Laws 2010, chapter 289, section 3 and this act": a cited law, not a chapter scope of the subject
_CITED_LAW = re.compile(
    r"\bLaws\s+\d{4},\s*(?:\w+\s+special\s+session,\s*)?(?:(?:\s*(?:,|\band\b))?\s*chapters?\s+\d+(?:[,.]\s*sections?\s+[\d|\]Il]+(?:\s*(?:,|and)\s*[\d|\]Il]+)*)?)+",
    re.I,
)
# "as amended by this act", "as renumbered and amended by this act" (2016 ch. 232 sec. 59 D), "as renumbered by ..."
# (also more than one verb: "as transferred, renumbered and amended by this act", 2002 ch. 331 sec. 23 B; "as added or
# amended by this act", 2012 ch. 343 sec. 22 A; "as renumbered and amended by this act", 2016 ch. 232 sec. 59 D)
_RENUMBERED = re.compile(r"\brenumbered\b", re.I)
_BY_THIS_ACT = re.compile(
    r"\bas\s+(?:(?:transferred|renumbered|added|amended|repealed)(?:\s*,\s*(?:and\s+)?|\s+(?:and|or)\s+))*"
    r"(?:amended|added|repealed|renumbered)\s+by\s+(?:[^;:]{0,240}?\band\s+(?:by\s+)?)?this\s+act\b",
    re.I,
)
_AMENDED_FROM = re.compile(
    # a dash the OCR read before the month: "from and after\n\n- December 31, 1997" (1997 ch. 79 sec. 11)
    r"[ae][mn]e[nmr][a-z]{1,2}ed[.,]?\s+(?:effective\s+)?from\s+and\s+after\s+(?:[-\u2013\u2014]\s*)?"
    r"([A-Z][a-z]+\.?\s+[\dIl|]{1,2},?\s*\d{4})",
    re.I,
)
_NOT_EFFECTIVE = re.compile(
    r"\b(?:do|does|is|are)\s+not\s+(?:become\s+effective|effective|take\s+effect)\b|\bbecomes?\s+effective\s+(?:on\s+the\s+date\s+prescribed|only)\b"
    r"|\b(?:is|are)\s+effective\s+(?:only\s+(?:if|on|when)|as\s+prescribed)\b",
    re.I,
)


# a conditional clause opening on the act's sections by number alone (whole numbers, never "8-241")
_BARE_SECTION_LIST = re.compile(
    r"^\W{0,3}(?:[A-Z]\.\s+)?Sections?\s+((?:\d{1,3}(?![-\d.])|\s|,|\band\b|\bthrough\b)+?)\s+"
    r"(?=(?:are|is|do|does|shall|become|becomes)\b)",
    re.I,
)


# a year's list of chapters' sections: "Laws 2019, chapter 89, section 1, chapter 120, section 1 and chapter 157, section
# 2"; a section's number as the OCR may read a 1 ("section |", "section I", "section l")
_VERSION_CITED = re.compile(
    r"\bLaws\s+(\d{4}),\s*((?:(?:,|\band\b|\s)*chapter\s+\d+[,.]\s*section\s+(?:\d+|[|Il])(?![-.\w]))+)", re.I
)
_CHAPTER_SECTION = re.compile(r"\bchapter\s+(\d+)[,.]\s*section\s+(\d+|[|Il])(?![-.\w])", re.I)


def _versions_cited(text: str) -> set[tuple[str, str, str]]:
    """The session-law sections a text cites as amending a statute: {("2007", "292", "13")} for "Section 41-2124.01,
    Arizona Revised Statutes, as amended by Laws 2007, chapter 292, section 13 and this act"; each of a year's list
    ("as amended by Laws 2019, chapter 89, section 1, chapter 120, section 1 and ...")."""
    return {
        (m[1], c[1], "1" if c[2] in "|Il" else c[2])
        for m in _VERSION_CITED.finditer(repair_citation(text))
        for c in _CHAPTER_SECTION.finditer(m[2])
    }


def _cited_versions_by_section(text: str) -> dict[str, list[set[tuple[str, str, str]]]]:
    """The versions each statute is named with, in its own lettered part or before its own "and this act": {"28-101":
    [{("2018", "306", "2")}]} for "Section 28-101, ..., as amended by Laws 2018, chapter 306, section 2 and this act and
    section 28-904, ..., as amended by Laws 2018, chapter 306, section 6 and this act"."""
    cited: dict[str, list[set[tuple[str, str, str]]]] = {}
    if not text or not _VERSION_CITED.search(repair_citation(text)):
        return cited
    for part in re.split(r"(?:^|\s)[A-Z]\.\s+(?=[A-Z])", text):
        for chunk in re.split(r"\bthis\s+act\b", part):
            if v := _versions_cited(chunk):
                for s in sections_in(_CITED_LAW.sub("", repair_citation(chunk))):
                    cited.setdefault(s, []).append(v)
    return cited


def _amends_version(c: Change, cited: dict, changes: list[Change], head_of: dict[str, str]) -> bool:
    """Whether a clause naming ``cited`` versions reaches change ``c``: yes unless the clause names a version of its
    statute and another of the act's changes to that statute, not ``c``, is the one whose amending sentence cites it."""
    versions = cited.get(c.section or "")
    if not versions:
        return True
    names = lambda x: any(v <= _versions_cited(head_of.get(x.act_section, "")) for v in versions)
    if not any(names(x) for x in changes if x.section == c.section):
        return True
    return names(c)


def _through_sentence(text: str, cap: int = 300) -> str:
    """A clause quoted to ``cap`` characters, or past it to the end of the sentence the cap falls in, so the quote does
    not stop mid-word ("... only if Senate Bill 1009, for", 1997 ch. 125 sec. 7)."""
    if len(text) <= cap:
        return text
    end = re.compile(r"\.(?=\s+[A-Z(]|\s*$)").search(text, cap - 1)
    return text[: end.end()] if end else text


# (after OCR debris that may hold an underscore: "Conditional enactment _ .Because this act amends ...", 1997 ch. 125)
_BECAUSE = re.compile(r"^[\W_]{0,3}Because\b(?:[^()]*\([^)]*\)|[^(),]*)\s*,\s*", re.I)


# a statute named with the act section that changes it: "Section 41-2124.01, Arizona Revised Statutes, as amended by
# section 13 of this act" ("section |" the scan's 1, 2004 ch. 293 sec. 5 A)
_BY_NAMED_SECTION = re.compile(
    r"\bsections?\s+\d{1,2}-\d[\w.]*(?:\s*(?:,|and|through)\s*(?:sections?\s+)?\d{1,2}-\d[\w.]*)*\s*,\s*Arizona\s+Revised\s+"
    r"Statutes\s*,\s*as\s+(?:amended|added|repealed|renumbered)\s+by\s+sections?\s+[\dIl|]+(?:\s*(?:,|and)\s*[\dIl|]+)*\s+of\s+this\s+act\b",
    re.I,
)


def _own_parts(text: str, changes: list[Change]) -> None:
    """A conditional clause in lettered parts ("A. Section 41-2124, ..., as amended by section 1 of this act, is not
    effective unless ... B. Section 41-2124, ..., as amended by section 2 of this act, is not effective unless ...", 2004
    ch. 293 sec. 5): each row it holds takes as its clause the one part that names its act section, or else the one
    part that names its statute, in place of the whole clause."""
    parts = [p.strip() for p in _SUBSECTION.split(text) if p.strip()]
    if len(parts) < 2:
        return
    # the parts that hold the condition, not a notice duty naming the same sections ("C. The director ... shall
    # promptly provide written notice ...")
    parts = [p for p in parts if _NOT_EFFECTIVE.search(p) or _CONDITION_VERB.search(p)]
    for c in changes:
        if c.eff_kind != "conditional" or c.eff_clause != text[:300]:
            continue
        mine = [p for p in parts if c.act_section in _act_section_numbers(p)]
        if not mine and c.section:
            mine = [p for p in parts if c.section in sections_in(_CITED_LAW.sub("", repair_citation(p)))]
        if len(mine) == 1:
            c.eff_clause = mine[0][:300]


def _conditional_sections(text: str) -> list[str]:
    """The A.R.S. sections a conditional enactment names as its subject ("Section 15-711.01, Arizona Revised Statutes, as
    added by this act, does not become effective unless ...", 2021 ch. 404), one lettered part at a time. Empty when any
    part's subject names more than sections ("Sections 1, 2 and 9 of this act and ...", "title 45, chapter 15, articles 2
    ...") or a part has no subject: the whole act stays conditional."""
    out: list[str] = []
    for part in re.split(r"(?:^|\s)[A-Z]\.\s+(?=[A-Z])", text):
        # the reason before the subject: "Because certain sections of this act amend sections of the Arizona Revised
        # Statutes as amended or added by Senate Bill 1009 (title 28 rewrite; conforming legislation), sections 28-4491
        # and 28-8244, ..., are effective from and after September 30, 1997 only if Senate Bill 1009 ... is enacted"
        # (1997 ch. 221 sec. 244 and the other acts of 1997 that amend sections the title 28 rewrite made)
        part = _BECAUSE.sub("", part)
        # a closing "1" the scan read as "]" or "|": "Section 28-699], Arizona Revised Statutes" (2019 ch. 234 sec. 9)
        part = re.sub(r"(?<=\d-\d\d\d)[\]|](?=,)", "1", part)
        if not part.strip():
            continue
        m = _NOT_EFFECTIVE.search(part)
        if not m and re.search(r"\bonly\s+if\b|\bunless\b|\beffective\b[^.]{0,80}?\bif\b", part, re.I):
            # (or "if": "Section 35-4650, ..., as amended by this act, becomes effective from and after December 31, 1986
            # if federal legislation ... is not enacted as of January 1, 1987", 1986 ch. 415 sec. 30)
            # a date that holds only on a condition: "Section 42-2003, ..., as amended by Laws 2017, chapter 96, section 1, ...
            # and this act, is effective from and after December 31, 2018 only if Laws 2017, chapter 139 ... is approved"
            # (2018 ch. 338 sec. 60): the section waits, not the act
            m = _CONDITION_VERB.search(part)
        if not m:
            if re.search(r"\beffective\b", part, re.I):
                return []
            continue
        subject = _CITED_LAW.sub("", repair_citation(part[: m.start()]))
        if not _BY_THIS_ACT.search(subject) or re.search(
            r"\bof\s+this\s+act\b|\b(?:titles?|chapters?|articles?)\s+\d|\bthis\s+act\s+(?:do|does|is)\b", subject, re.I
        ):
            return []
        secs = sections_in(subject)
        if not secs:
            return []
        out += [s for s in secs if s not in out]
    return out


def _misread_change(sec: str, changes: list[Change]) -> str | None:
    """The act's own change a conditional clause names with one digit too many: "Section 35-4650, ..., as amended by
    this act, becomes effective ... if federal legislation ..." (1986 ch. 415 sec. 30), where the act amends 35-460 and
    no 35-4650. Read only where exactly one change of the act fits, the character dropped is a digit, and (at the one
    caller) no statute the clause names matches any change of the act. The parse cannot see which statutes exist (acts
    are parsed before any compilation is indexed), and the drop alone is no evidence of a misread: over every statute
    the acts cite it would match 467 of 67,802, 243 of them real statutes (13-3822 beside 13-822)."""
    title, _, num = sec.partition("-")
    fits = {
        c.section
        for c in changes
        if c.section
        and c.section.partition("-")[0] == title
        and any(num[i].isdigit() and num[:i] + num[i + 1 :] == c.section.partition("-")[2] for i in range(len(num)))
    }
    return fits.pop() if len(fits) == 1 else None


_FOLLOWING_EFFECTIVE = re.compile(
    r"\s*(The\s+following\s+(?:(?:sections|provisions)\b[^:]{0,60}?\b)?(?:are|is)\s+effective\b[^:]{0,120}):\s*(.*)$", re.I
)  # "The following are effective from and after December 31, 2023:" (2022 ch. 352) names no "sections"
_SUBSECTION = re.compile(r"(?:^|\s)[A-Z]\.\s+(?=[A-Z])")


def retro_whole(part: str, d: dt.date | None, general: dt.date | None, retro_apart: bool) -> bool:
    """A sentence dating the whole act back: "This act shall become effective retroactive from and after January 1,
    1974" (1974 ch. 72). The act takes its general date and the sentence's date is its ``applies_from``, whatever the
    clause's heading, where the date is before the general effective date; a retroactive sentence dated later is left as
    read. Under a heading naming retroactivity (``retro_apart``) a sentence with no date, or no general date to compare,
    is also the act's retroactivity."""
    if not (_THIS_ACT.match(part) and _RETROACTIVE.search(part)):
        return False
    if d is not None and general is not None:
        return d < general
    return retro_apart


# the words before a date that make it a deadline the sentence names, not the day it applies from: "applies
# retroactively to any districts for which the city or town council has not adopted a boundary map by January 1, 2016"
# (2016 ch. 9)
_DEADLINE = re.compile(r"\b(?:by|before|until|prior\s+to|later\s+than)\W{0,2}\s*$", re.I)


_SUBJECT_TO_ANY = re.compile(r"\bsubject\s+to\s+the\s+provisions?\s+of\s+section\s+(\d{1,3})\b(?!\s*-)", re.I)
_SUBJECT_TO = re.compile(r"^\W{0,3}Subject\s+to\s+the\s+provisions?\s+of\s+section\s+(\d{1,3})\s+of\s+this\s+act\b", re.I)
# an exception that opens a sentence about the act: "Except as provided in subsection B of this section, "
_EXCEPT_LEAD = re.compile(r"^\W{0,3}Except\W{0,2}\s+as\s+(?:otherwise\s+)?provided\b[^.]{0,200}?,\s*", re.I)


def retro_day(part: str) -> dt.date | None:
    """The day a retroactivity sentence applies from (``effective_day``), or None where its first date is a deadline
    (``_DEADLINE``)."""
    m = next((m for m in _DATE_RE.finditer(part) if m.group(1).lower() in _MONTHS), None)
    if m and _DEADLINE.search(part[max(0, m.start() - 30) : m.start()]):
        return None
    return effective_day(part)


def lead_in_subsections(text: str) -> list[str] | None:
    """A clause's lettered subsections, where one of them opens a list whose lead-in gives the date ("D. The following
    are effective on October 1, 1989: 1. Sections 11-291 and 11-293 ... 2. ...", 1988 ch. 302; "A. The following are
    effective from and after December 31, 2001: ... B. The following are effective ...", 2001 ch. 22): each read alone,
    so the items take the lead-in's date. None where no subsection opens such a list."""
    subs = [p for p in _SUBSECTION.split(text) if p.strip()]
    return subs if any(_FOLLOWING_EFFECTIVE.match(p) for p in subs) and not _FOLLOWING_EFFECTIVE.match(text) else None


# "Except as provided by Laws 2003, chapter 255, section 8, as amended by this act, this act is effective from and after ..."
# ("Except” as provided in subsection B of this section, this act becomes effective ...", 1985 ch. 266; "Except as provided
# in subsection B of this section, the provisions of this act shall become effective ...", 1980 ch. 253)
_EXCEPT_THIS_ACT = re.compile(
    r"\s*Except\W{0,2}\s+as\s+(?:otherwise\s+)?provided\b[^.]{0,200}?,\s*(?:the\s+provisions\s+of\s+)?this\s+act\s+"
    r"(?:is|becomes|shall\s+(?:be|become))\s+effective\b",
    re.I,
)
# "This act is effective from and after June 30, 2020, except section 28-4301, ... and section 41-3451, ... become
# effective on the date prescribed by ..." (2019 ch. 252): the excepted sections, and what dates them
_EXCEPT_SECTIONS = re.compile(
    r".*?\beffective\b[^.]{0,60}?\d{4}\s*,\s*except\s+(sections?\s+\d{1,2}-\d.+?)\s+(becomes?\s+effective\b.*)$", re.I
)
# the words that make a whole act's effective date wait on an event ("and then only if senate bill number 23 ... is
# enacted into law", 1967 ch. 70; "but not until such time as the constitution of Arizona is amended", 1968 ch. 124;
# "but only on the occurrence of the condition prescribed by ...", 2019 ch. 252; "... September 30, 2001, if: 1. ...")
# ("... and then not until the Constitution of Arizona is amended", 1968 ch. 177; "... and not until ...", ch. 89; "shall
# become operative when the Arizona game and fish commission finds ...", 1954 ch. 7)
_CONDITION = re.compile(
    r"\b(?:and\s+then\s+only\s+if|(?:and\s+then\s+|and\s+|but\s+)not\s+until|but\s+only\s+(?:if|on\s+the\s+occurrence)|only\s+if"
    r"|(?:operative|effective)\s+when)\b|,?\s+if\s*:",
    re.I,
)
# an event with no date that the act or its sections wait on: "shall not become effective until the constitution ... shall
# have been so amended" (1953 ch. 61), "as soon as the compact ... is adopted by at least four of the other states" (1970
# ch. 17), "on the effective date of the agreement between the federal government and this state" (1964 ch. 30), "as of
# the date on which the term of such officer commences" (1946 3rd s.s. ch. 7); "is not effective until thirty days after
# the date that final regulations ... are published" (1992 ch. 280, the verb left out), "is effective as prescribed in
# Laws 2002, chapter 133, section 15" (2006 ch. 56: another act's condition)
_EVENT = re.compile(
    r"\bnot\s+(?:(?:become|be|take)\s+)?(?:effective|operative|effect)\s+until\b|\bas\s+soon\s+as\b"
    r"|\beffective\s+as\s+(?:prescribed|provided)\s+(?:in|by)\s+Laws\s+\d{4},\s*(?:\w+\s+special\s+session,\s*)?chapter\s+\d+,\s*section\s+\d+"
    r"|\bon\s+the\s+effective\s+date\s+of\s+(?:the|an?)\s+(?!act\b)\w+|\bas\s+of\s+the\s+date\s+on\s+which\b"
    r"|\bon\s+the\s+(?:earlier|later)\s+of\b",  # "become effective on the earlier of: 1. July 26, 1993. 2. The date when ..."
    re.I,
)
# "shall take effect on the effective date of this act" (1964 ch. 30): the act's own date, the general one
_ON_THIS_ACTS_DATE = re.compile(r"\bon\s+the\s+effective\s+date\s+of\s+this\s+act\b", re.I)


_AS_AMENDED = re.compile(r"\bas\s+(?:amended|added)\s+by\b", re.I)
# a repeal dated by its own sentence ("are repealed from and after September 30, 2002"), as _unit_changes reads it
_OWN_REPEAL = re.compile(r"^(?:(?:is|are)\s+)?repealed\b", re.I)  # bare: the second of two dated repeals in a sentence


def _repeal_on_condition(before: str, after: str) -> bool:
    """A dated repeal on a condition: its sentence (``before``: the text up to the verb) opens with "If" (capital: a
    condition, not a title's word), or the date is followed (``after``) by "unless" or "if"."""
    flat = re.sub(r"(?<=\d)\.(?=\d)", "", before)
    start = max(flat.rfind(". "), flat.rfind(": "))
    lead = flat[start + 1 :] if start >= 0 else flat
    return bool(re.search(r"\bIf\b", lead)) or bool(re.match(r"\W{0,3}\s*(?:unless|if)\b", after[:40], re.I))


# the words that make a sentence date something
_DATING_VERB = re.compile(
    r"\b(?:effective|operative|in\s+(?:full\s+)?force|take\s+effect|appl(?:y|ies)|repealed|retroactiv\w*|expires?|terminates?)\b",
    re.I,
)


def own_repeal(c: Change) -> bool:
    """A repeal row dated by its own delayed-repeal sentence ("are repealed from and after December 31, 2013")."""
    return c.action.startswith("repeal") and c.eff_kind == "stated" and bool(_OWN_REPEAL.search(c.eff_clause or ""))


_REPEALED_BY = re.compile(r"\brepealed\s+by\b", re.I)  # "as repealed by", "... and repealed by this act" (2020 ch. 78)


def reaches(item: str, c: Change, retroactive: bool = False) -> bool:
    """Whether words dating sections by number reach this change: an item or sentence naming the sections "as amended
    by this act" or "as added by this act" dates the act's amendments of them, not its repeal of the same numbers in
    another act section where that repeal has a date of its own (a repeal with none, of a section the act adds again,
    takes the item's date with the new one) ("Sections 41-1505, ... 41-1518, Arizona Revised Statutes,
    are repealed from and after September 30, 2002", 2001 ch. 22 sec. 10, beside sec. 22's list "Sections ... 41-1518,
    ... as amended by this act"). "Repealed by" ("Section 28-101, ... as amended by Laws 2019, chapter 89, section 2 and
    chapter 120, section 2 and repealed by this act", 2020 ch. 78), or no action named, reaches it."""
    own = c.eff_kind == "stated" and bool(c.eff_clause) and bool(_OWN_REPEAL.search(c.eff_clause or ""))
    if retroactive and c.action.startswith("repeal") and _AS_AMENDED.search(item) and not _REPEALED_BY.search(item):
        # a retroactive day for the sections "as amended by this act" or "as added by this act" reaches the amendment
        # or the new section, not the act's repeal of another version or of the number before it is added again
        # ("Section 49-551, ..., as amended by this act ... apply retroactively", 2002 ch. 260 sec. 22, not sec. 18's
        # repeal of the Laws 2001, ch. 371 version; "Section 37-107, ..., as added by this act", 2010 ch. 243 sec. 20,
        # not sec. 2's repeal)
        return False
    return not (own and c.action.startswith("repeal") and _AS_AMENDED.search(item) and not _REPEALED_BY.search(item))


# a date given by the session's general effective date: "effective from and after the last day of the month of the
# general effective date of the fifty-second legislature, first regular session" (2015 ch. 6), "effective for taxable
# periods beginning from and after the last day of the month of ..." (2016 ch. 232), "is effective, and applies to
# taxable periods beginning, from and after ..." (2018 ch. 338), "effective one year from and after the general
# effective date of the fifty-third legislature, second regular session" (2018 ch. 287)
_GENERAL_RELATIVE = re.compile(
    r"\beffective(?:,\s*and\s+applies\s+to\s+taxable\s+periods\s+beginning,|\s+for\s+taxable\s+periods\s+beginning)?\s+"
    r"(?:(?P<years>one|two|three)\s+years?\s+)?from\s+and\s+after\s+(?P<eom>the\s+last\s+day\s+of\s+the\s+month\s+of\s+)?"
    r"the\s+general\s+effective\s+date\s+of\s+the\s+(?P<leg>[a-z]+(?:-[a-z]+)?)\s+legislature,\s*(?P<ses>first|second|third)"
    r"\s+regular\s+session\b",
    re.I,
)
_OWN_SESSION = re.compile(r"(\d+)(?:st|nd|rd|th)-legislature-(\d+)(?:st|nd|rd|th)-regular-session")
_COMPUTED_NOTE = "effective date computed from the session's general effective date"
_NO_DATE_NOTE = re.compile(r"^\W{0,3}Notwithstanding\b", re.I)
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60}
_UNITS = {w: i for i, w in enumerate("zero first second third fourth fifth sixth seventh eighth ninth".split())}
_UNITS |= {"one": 1, "two": 2, "three": 3}


def _legislature_number(word: str) -> int | None:
    """ "fifty-second" -> 52, "fiftieth" -> 50."""
    w = word.lower()
    if "-" in w:
        tens, unit = w.split("-", 1)
        return _TENS[tens] + _UNITS[unit] if tens in _TENS and unit in _UNITS else None
    return {"twentieth": 20, "thirtieth": 30, "fortieth": 40, "fiftieth": 50, "sixtieth": 60}.get(w)


def general_relative(part: str, general: dt.date | None, own: tuple[str, str] | None) -> dt.date | None:
    """The first day in force of a date given by the act's own session's general effective date (``_GENERAL_RELATIVE``):
    the general date, or the last day of its month, plus the years named, and the day after ("from and after"). None
    where the sentence names another session, or the act's session or general date is unknown."""
    m = _GENERAL_RELATIVE.search(part)
    if not m or general is None or own is None:
        return None
    if (_legislature_number(m.group("leg")), _UNITS[m.group("ses").lower()]) != (int(own[0]), int(own[1])):
        return None
    base = general
    if m.group("eom"):
        base = (base.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
    if m.group("years"):
        n = _UNITS[m.group("years").lower()]
        base = (
            base.replace(year=base.year + n)
            if not (base.month == 2 and base.day == 29)
            else base.replace(year=base.year + n, day=28)
        )
    return base + dt.timedelta(days=1)


# a date given relative to the act's own: "is effective six months after the effective date of this act" (2025 ch. 66
# sec. 15)
_MONTHS_AFTER = re.compile(
    r"\beffective\s+(?P<n>one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\s+months?\s+after\s+the\s+"
    r"effective\s+date\s+of\s+this\s+act\b",
    re.I,
)
# the referendum's ninety days, then the next Sunday: "effective on the first Sunday following ninety days after the close
# of the thirtieth legislature, first regular session" (1971 ch. 172), "on the first Sunday next following the expiration
# of a period of ninety days after the adjournment sine die of the thirty-first legislature, second regular session"
# (1974 ch. 155)
_SUNDAY_AFTER_NINETY = re.compile(
    r"\bfirst\s+Sunday\s+(?:next\s+)?following\s+(?:the\s+expiration\s+of\s+a\s+period\s+of\s+)?ninety\s+days\s+after\s+"
    r"the\s+(?:close|adjournment(?:\s+sine\s+die)?)\s+of\s+the\s+(?P<leg>[a-z]+(?:-[a-z]+)?)\s+legislature,\s*"
    r"(?P<ses>first|second|third)\s+regular\s+session\b",
    re.I,
)
# the month after the general date: "effective the first of the month following the date it would otherwise become
# effective by operation of law" (1974 ch. 139), "effective on the first day of the first calendar month after they would
# otherwise have become effective as provided by law" (1981 2nd s.s. ch. 2)
_MONTH_AFTER_OTHERWISE = re.compile(
    r"\beffective\s+(?:on\s+)?the\s+first\s+(?:day\s+)?of\s+the\s+(?:first\s+calendar\s+)?month\s+(?:following|after)\s+"
    r"(?:the\s+date\s+)?(?:it|they)\s+would\s+otherwise\s+(?:have\s+)?become\s+effective\b",
    re.I,
)
# not a date in force but the tax periods the act reaches: "This act applies to taxable periods beginning the first day of
# the month following the general effective date" (2016 chs. 359 and 368): the act takes the general date
_TAX_PERIODS_MONTH_AFTER = re.compile(
    r"\bappl(?:y|ies)\s+to\s+taxable\s+periods\s+beginning\s+(?:on\s+)?the\s+first\s+day\s+of\s+the\s+month\s+"
    r"following\s+the\s+general\s+effective\s+date\b",
    re.I,
)
_RELATIVE_NOTE = "effective date computed from the act's words and the session's general effective date"
_MONTH_COUNT = {w: i + 1 for i, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split())}


def _first_of_next_month(d: dt.date) -> dt.date:
    return (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)


def _months_later(d: dt.date, n: int) -> dt.date:
    """The same day ``n`` calendar months on, or the month's last day where it has no such day."""
    y, m = divmod(d.month - 1 + n, 12)
    first = dt.date(d.year + y, m + 1, 1)
    return min(first + dt.timedelta(days=d.day - 1), _first_of_next_month(first) - dt.timedelta(days=1))


def relative_day(
    part: str, general: dt.date | None, own: tuple[str, str] | None, act_date: dt.date | None = None
) -> dt.date | None:
    """The first day in force of a date the act gives by counting from another (``_MONTHS_AFTER``,
    ``_SUNDAY_AFTER_NINETY``, ``_MONTH_AFTER_OTHERWISE``). ``general``: the session's general effective date, the
    ninety-first day after its adjournment, so the first Sunday after ninety days is the first Sunday on or after it.
    ``act_date``: the act's own date, for months after it. None where the words name another session or a date the
    index does not have."""
    if m := _MONTHS_AFTER.search(part):
        return _months_later(act_date, _MONTH_COUNT[m.group("n").lower()]) if act_date else None
    if m := _SUNDAY_AFTER_NINETY.search(part):
        if general is None or own is None:
            return None
        if (_legislature_number(m.group("leg")), _UNITS[m.group("ses").lower()]) != (int(own[0]), int(own[1])):
            return None
        return general + dt.timedelta(days=(6 - general.weekday()) % 7)
    if _MONTH_AFTER_OTHERWISE.search(part):
        return _first_of_next_month(general) if general else None
    return None


def waits_on_event(part: str, d: dt.date | None) -> bool:
    """A sentence giving no date that makes the act or its sections wait on an event (``_EVENT``): conditional."""
    return d is None and bool(_EVENT.search(part))


# a sentence dating the act back ("This act shall become effective retroactive from and after December 31, 1974")
_RETROACTIVE = re.compile(r"\bretroactiv", re.I)
# a heading naming retroactivity beside the effective date ("Effective date; retroactivity", "Effective date; conditional
# retroactivity"): there a retroactive sentence with no date is the act's retroactivity too (``retro_whole``)
_RETRO_HEADING = re.compile(r"^\W{0,3}[^.;:]{0,40}?[;,]\s*(?:conditional\s+)?retroactiv", re.I)
# "as provided by aw" (1985 ch. 266); "effective as otherwise provided by law" (1975 ch. 65), "is effective on the general
# effective date" (1986 ch. 415)
_BY_LAW = re.compile(
    r"\beffective\s+as\s+(?:otherwise\s+)?provided\s+by\s+l?aw\b|\beffective\s+on\s+the\s+general\s+effective\s+date\b", re.I
)
# what a provision applies to, not when it takes effect: "shall be applicable only to causes of action accruing on or
# after the effective date of this act" (1978 ch. 19), "apply to any tax liability arising on or after the effective
# date" (1999 ch. 250), "applies to period of disability existing on or after the date of enactment"
_APPLIES_TO = re.compile(r"\b(?:applicable|appl(?:y|ies))\b[^.]{0,200}?\b(?:effective\s+date|date\s+of\s+enactment)\b", re.I)
# the caption of an effective-date clause, compound ("Effective date; expiration This act ...", 1983 ch. 299; "Delayed
# effective date ; This act ...", 1987 ch. 1; "Effective date; condition This act ...", 2010 6th s.s. ch. 2)
# the heading a clause's unit opens with ("Retroactive effect", "Retroactive effective date", "Retroactive application",
# the OCR's "Retroactivit"; 1984 ch. 339 sec. 14, 1995 ch. 189 sec. 8, 1994 ch. 256 sec. 8, 1985 ch. 334 sec. 18)
_CLAUSE_HEADING = re.compile(
    r"^(?:Emergency|(?:[DL]e[il1]a[yv]ed\s+)?Effective\s+dates?|Retroactivit[yv]?|Retroactive\s+(?:effective\s+dates?|effect|application|applicability)|Conditional\s+(?:enactment|effective\s+date)|Delayed\s+repeal)"
    r"(?:\s*[;,]\s*(?:expiration|applicability|retroactivity|conditional\s+(?:enactment|retroactivity)|condition|exceptions?|"
    r"delayed\s+repeal|repeal|purpose|effective\s+dates?))*\s*[.;:]?\s*",
    re.I,
)
# an effective-date clause the splitter ran into the act's last unit ("... are severable. Sec! 3. Effective date This act
# is effective from and after December 31, 2016.", 2016 ch. 51; "Sec. t{. Effective date The provisions of this act ...",
# 1978 ch. 90), or set in a section the act adds to the Code ("56-1007j. EFFECTIVE DATE. Unless otherwise specifically
# provided herein, provisions of this Act shall become effective ...", 1947 ch. 75): the caption with its capitals
_EMBEDDED_EFFECTIVE = re.compile(
    r"(?:\bSec[.,!]{0,2}\s*(\S{1,3}?)\W{0,2}\s+|\b\d{1,2}-\d{3,5}[a-z]?\.\s*)"
    r"(?:(?:[DL]e[il1]a[yv]ed\s+)?Effective\s+dates?|EFFECTIVE\s+DATES?)\b\W{0,3}\s*"
    r"(?=\W{0,2}(?:Unless\s+otherwise|This\s+act|The\s+provisions|A\.\s+Except|Except))"
)


def _clause_sentences(body: str) -> str:
    """A unit's text up to the Governor's approval, on one line."""
    return re.sub(r"\s+", " ", re.split(r"Appr[eo]ved\s+by\s+the\s+" + _GOVERNOR, body, maxsplit=1, flags=re.I)[0]).strip()


# "Except for section 15-951, Arizona Revised Statutes, as amended by this act, this act is effective ..."
_EXCEPT_FOR_THIS_ACT = re.compile(r"\s*Except\s+for\s+(.{1,300}?),\s*this\s+act\s+(?:is|becomes)\s+effective\b", re.I)
# and in the older wording "It is therefore declared to be an emergency measure, to take effect as provided by law" (Laws
# 1976, ch. 11, whose heading the OCR read as "Emergenc"), with the margin's line numbers run in ("declared to be an
# 13 emergency measure", Laws 1976, ch. 13)
_EMERGENCY_CLAUSE = re.compile(
    r"\bthis\s+act\s+is\s+an\s+emergency\s+measure\s+that\s+is\s+necessary\s+to\s+preserve\s+the\s+public\s+peace[^.]*"
    r"|\bdeclared(?:\s+\d{1,2})?\s+to(?:\s+\d{1,2})?\s+be(?:\s+\d{1,2})?\s+an(?:\s+\d{1,2})?\s+emergency(?:\s+\d{1,2})?\s+measure[^.]*"
    # the older wording, 1912-1935: "... an emergency is hereby declared to exist, and this act shall be in full force and
    # effect from and after its passage and approval by the Governor" (Laws 1919, ch. 141; Laws 1933, 1st S.S., ch. 1). The
    # words "an emergency exists" alone also stand in statutes about declared emergencies, so the act's own taking effect
    # must follow in the same sentence
    r"|\bemergency\s+(?:is\s+hereby\s+declared(?:\s+to\s+exist)?|exists)\b[^.]{0,160}?\bthis\s+(?:act|law)\s+(?:shall|should|is)\s+"
    r"[^.]{0,40}?\b(?:force|effect|operative|effective)\b[^.]*"
    # or exempts the act from the referendum, which only an emergency measure may be (Const. art. IV, pt. 1, sec. 1(3));
    # this also reads the clauses whose "this act shall" the OCR broke ("this ' Aci shall", "shail")
    r"|\bemergency\s+(?:is\s+hereby\s+declared|exists)\b[^.]{0,300}?\bexempt(?:ed)?\W{0,2}\s*\S{2,4}\s[^.]{0,60}?\breferendum\b[^.]*",  # "from", or "fvom", "exempted\\from"
    re.I,
)
_NOT_ENACTED = re.compile(r"[\[{(|L]\s*(?:Emergency\s+)?Not\s+en[a-z]{3,6}\b", re.I)
# a clause that failed its two-thirds vote, marked in its heading ("Sec. 3. Emergenc Not Enacted", Laws 1984, ch. 248;
# "[Emergency Not Enacted]") or after it ("Failed to pass the House with sufficient votes to enact the emergency
# clause", Laws 1961, ch. 5)
_FAILED = re.compile(r"\bNot\s+en[a-z]{3,6}\b|\bFailed\s+to\s+pass\b", re.I)
_ON_SIGNATURE = re.compile(
    r"\bthis\s+act\b[^.]{0,260}?\bis\s+effective\s+immediately\s+(?:up)?on\s+the\s+signature\s+of\s+the\s+governor\b[^.]*", re.I
)
_RETRO_VERB = re.compile(r"\b(?:is|are)\s+effective\s+retroactive|\bappl(?:y|ies)\s+retroactive", re.I)


def _retroactive_sections(part: str) -> list[str]:
    """The A.R.S. sections a retroactivity sentence names as its subject ("The provisions of section 42-162, subsection B,
    Arizona Revised Statutes, as amended by this act, apply retroactively to ..."); empty when the subject also names act
    sections or a whole title, chapter or article."""
    m = _RETRO_VERB.search(part)
    if not m:
        return []
    subject = _CITED_LAW.sub("", repair_citation(part[: m.start()]))
    if not re.search(r"Arizona\s+Revised\s+Statutes", subject) or re.search(
        r"\bof\s+this\s+act\b|\b(?:titles?|chapters?|articles?)\s+\d", subject, re.I
    ):
        return []
    return sections_in(subject)


# where a retroactivity sentence's subject lists its items: "Section 15-502, ..., as amended by sections 1 and 2 of this
# act, section 3 of this act, section 15-504, ..., as added by this act, ..." (2010 ch. 98 sec. 18)
_RETRO_ITEM_SPLIT = re.compile(r",?\s+and\s+(?=sections?\s)|,\s*(?=sections?\s)", re.I)


def _retroactive_list_items(part: str) -> list[tuple[list[str], list[str]]]:
    """The A.R.S. items of a retroactivity sentence whose subject also names the act's own sections: each item's sections,
    with the act sections that name its version ("section 15-536, ..., as amended by sections 5 and 6 of this act": 5
    and 6), empty where the item says "as added by this act" or "as amended by this act". ("Section 36-448.02, Arizona
    Revised Statutes, as added by this act, section 36-446.04, Arizona Revised Statutes, as amended by this act, and
    section 19 of this act, are effective retroactively to July 1, 1990", 1990 ch. 292 sec. 17: 36-448.02 and
    36-446.04, by no number.) A subject naming no act section, where the act's sections come after its verb ("Sections
    5-504, ..., as amended by this act, apply retroactively to from and after June 30, 2003 and sections 4, 87 and 92
    of this act ... are effective retroactively", 2003 ch. 263 sec. 102 A), is one item. Empty where an item names a
    whole title, chapter or article."""
    m = _RETRO_VERB.search(part)
    if not m:
        return []
    subject = _CITED_LAW.sub("", repair_citation(part[: m.start()]))
    if re.search(r"\b(?:titles?|chapters?|articles?)\s+\d", subject, re.I):
        return []
    if not _OF_THIS_ACT.search(subject):
        return [(secs, [])] if (secs := _retroactive_sections(part)) else []
    out = []
    for item in _RETRO_ITEM_SPLIT.split(subject):
        if re.search(r"Arizona\s+Revised\s+Statutes", item) and (secs := sections_in(_OF_THIS_ACT.sub(" ", item))):
            out.append((secs, _act_section_numbers(item)))
    return out


# a page's running head the OCR ran into a clause ("Sec. 5. EFFECTIVE DATE CH - 169 800 LAWS OF ARIZONA The provisions of
# this act shall become effective July 1, 1970", 1970 ch. 168; "CH—120, 121 409 LAWS OF ARIZONA", 1974 ch. 120)
_CLAUSE_RUNNING_HEAD = re.compile(
    r"\bCH\s*[-—–]+\s*\d+(?:\s*,\s*\d+)*\s+\d{1,4}\s+LAWS\s+OF\s+ARIZONA\b\s*"
    r"|\b\d{1,4}\s+LAWS\s+OF\s+ARIZONA\s+CH\s*[-—–]+\s*\d+(?:\s*,\s*\d+)*\b\s*"
)
# the act's sections by number alone in an effective-date clause, a 1 read as "|" ("Sections |, 2, 3, 4, 5 and 7 are
# effective from and after June 30, 1998", 1996 ch. 195 sec. 8; "Sections 1 through 39, section 41, section 43 and
# sections 45 through 95 are effective from and after December 31, 1993", 1993 ch. 255 sec. 98)
_EFFECTIVE_BARE_LIST = re.compile(
    r"^\W{0,3}(?:[A-Z]\.\s+)?Sections?\s+((?:\d{1,3}(?![-\d.])|(?<![A-Za-z])[Il|](?![A-Za-z\d])|\s|,|\band\b|\bthrough\b"
    r"|\bsections?\b)+?)\s*,?\s+(?=(?:are|is|shall|become|becomes)\s)",
    re.I,
)
# A.R.S. sections listed alone in an effective-date clause ("A. Sections 38-901, 38-902, 38-903, paragraphs 1, 2, 18 and 19
# of 38-904, 38-905, 38-906, 38-907 and 38-909, shall become effective on July 1, 1968", 1968 ch. 200 sec. 10): whole
# sections only, not one dated paragraph by paragraph
_EFFECTIVE_ARS_LIST = re.compile(
    r"^\W{0,3}(?:[A-Z]\.\s+)?Sections?\s+(?P<list>\d{1,2}-\d[^.]*?)\s*,?\s+(?:shall\s+become|becomes?|is|are)\s+effective\b", re.I
)
_PART_OF_SECTION = re.compile(r"\bof\s+(?:section\s+)?(\d{1,2}-\d{1,5}(?:\.\d{1,3})?)")
# "B. The remainder of this act is effective from and after December 31, 1990" (1990 ch. 374 sec. 449): the changes no
# other clause dates
_REMAINDER = re.compile(
    r"^\W{0,3}(?:[A-Z]\.\s+)?The\s+remainder\s+of\s+this\s+act\s+(?:is|shall\s+(?:be|become))\s+effective\b", re.I
)
# "The effective date of this act, except sections 2 and 8 thereof, is July 1, 1961" (1960 ch. 119 sec. 4)
_DATE_OF_THIS_ACT = re.compile(
    r"^\W{0,3}(?:[A-Z]\.\s+)?The\s+effective\s+date\s+of\s+this\s+act\s*(?:,\s*except\s+(?P<exc>(?:sections?|§§?)\s+[^,]{1,120}?)"
    r"(?:\s+thereof)?\s*,\s*)?(?:is|shall\s+be)\s",
    re.I,
)
_TO_INCLUSIVE = re.compile(r"\b(\d{1,3})\s+to\s+(\d{1,3}),?\s+inclusive,?(?=\s+of\s+this\s+act)", re.I)
_CLAUSE_LETTER = re.compile(r"^\W{0,3}([A-Z])\.\s")


def _clause_note(unit: str, letter: str, remainder: bool = False) -> str:
    """The basis note of a change an effective-date clause dates: "effective date from sec. 449 B of this act (the
    remainder of the act)"; ``letter``: the clause's subsection, or empty."""
    where = f"sec. {unit}{' ' + letter if letter else ''}" if unit else "the act's effective-date clause"
    return f"effective date from {where} of this act" + (" (the remainder of the act)" if remainder else "")


def parse_effective(
    units: list[Unit],
    general_effective_date: dt.date | None,
    signed: dt.date | None,
    changes: list[Change],
    chapter_text: str = "",
) -> ActEffective:
    """Act-level effective date, applying per-act-section overrides to ``changes``. ``chapter_text`` (the act's heading
    text) is searched for an emergency clause no unit holds."""
    kind, date, clause, uncertain, applies_from = "general", general_effective_date, None, general_effective_date is None, None
    by_unit: dict[str, list[Change]] = {}
    for c in changes:
        by_unit.setdefault(c.act_section, []).append(c)

    def keep_retro_day(c: Change, d: dt.date | None) -> None:
        """A retroactive day ``d`` that reaches a conditional row is kept as its ``applies_from``: the condition holds
        when the row takes effect, not the day it applies from. A day on or after the act's own date is no retroactive
        one."""
        if d is not None and (general_effective_date is None or d < general_effective_date):
            c.applies_from = d

    def to_conditional(c: Change, fields: dict) -> None:
        """A row a clause dated retroactive, then a condition holds: the condition replaces the kind, the day stays."""
        if fields.get("eff_kind") == "conditional" and c.eff_kind == "retroactive":
            keep_retro_day(c, c.eff_date)

    def override(numbers: list[str], named_in: str | None = None, **fields) -> None:
        """``named_in``: the clause; a section it reaches only inside a range ("Sections 1 through 449 ... of this
        act", 1997 ch. 1) keeps a date of its own (sec. 317's delayed repeal "from and after December 31, 1998")."""
        spelled = set(re.findall(r"\d+", named_in)) if named_in is not None else None
        for num in numbers:
            for c in by_unit.get(num, []):
                if spelled is not None and num not in spelled and c.eff_kind:
                    continue
                # a delayed repeal's own date stays: the section taking effect is not the repeal happening (1989 ch. 266
                # sec. 26, "repealed on January 1, 2001", in sec. 27's "Sections 1 through 7, ... and 26 of this act are
                # effective from and after June 30, 1990")
                if c.action.startswith("repeal") and c.eff_date and _OWN_REPEAL.search(c.eff_clause or ""):
                    continue
                to_conditional(c, fields)
                for k, v in fields.items():
                    setattr(c, k, v)

    def override_sections(secs: list[str], item: str = "", **fields) -> None:
        override_sections_keeping(secs, item, None, fields)

    def override_sections_keeping(secs: list[str], item: str, keep: set[int] | None, fields: dict) -> None:
        """``item``: the words naming the sections; one saying "as amended by" reaches no repeal (``reaches``). Where
        the words name a version of a statute the act amends twice ("Section 28-101, ..., as amended by Laws 2018,
        chapter 306, section 2 and this act ... are effective from and after August 31, 2020", 2019 ch. 89 sec. 7),
        only the act sections whose amending sentence cites that version take the date, as for a conditional clause;
        with none citing it, every change to the statute does. ``keep``: rows another clause dated, left as they are
        (a delayed repeal's own date keeps that row, not the amendment of the same number beside it)."""
        cited = _cited_versions_by_section(item)
        for c in changes:
            # a renumbering is named by its new number where the words say so ("Sections 3-3491, ..., as renumbered and
            # amended by this act", 2016 ch. 232 sec. 59 D, of sec. 24's 3-3492 renumbered as 3-3491), and then by that
            # alone: the 3-3498 named there is 3-3499's new number, not the old number of 3-3498 renumbered as 3-3497
            if c.action == "renumber" and c.new_number and _RENUMBERED.search(item):
                named = c.new_number in secs
            else:
                named = c.section in secs
            hit = (
                named
                and reaches(item, c, fields.get("eff_kind") == "retroactive")
                and _amends_version(c, cited, changes, head_of)
            )
            if keep is not None and id(c) in keep:
                # ``keep``: rows another clause dated, left as they are; a conditional one keeps the retroactive day too
                if hit and c.eff_kind == "conditional" and fields.get("eff_kind") == "retroactive":
                    keep_retro_day(c, fields.get("eff_date"))
                continue
            if hit:
                to_conditional(c, fields)
                for k, v in fields.items():
                    setattr(c, k, v)

    head_of = {u.number: u.text[:400] for u in units}  # each unit's opening words: what it amends
    conditional_units = {u.number for u in units if u.kind == "conditional"}
    computed_rows: list[tuple[Change, dt.date, str]] = []  # rows dated by general_relative, noted once all is read
    relative_rows: set[str] = set()  # the clauses relative_day dated, whose rows take _RELATIVE_NOTE
    noted_rows: list[tuple[Change, dt.date | None, str, str]] = []  # rows a clause form below dates, with their notes
    clause_unit = ""  # the number of the unit whose clause stated() reads
    own_session = next(((m.group(1), m.group(2)) for u in units if u.path and (m := _OWN_SESSION.search(str(u.path)))), None)

    def stated(text: str, retro_apart: bool = False, printed: str | None = None) -> bool:
        """An effective-date clause applied to the act and its changes; True where a sentence dates the whole act.
        ``retro_apart``: a sentence dating the whole act back before its general effective date is its retroactive
        date (``applies_from``), as in a Retroactivity unit (for a clause headed "Effective date; retroactivity", or
        one run into another unit)."""
        nonlocal kind, date, clause, uncertain, applies_from
        whole = False
        remainder: list[tuple[dt.date, str, str]] = []
        letter = ""  # the subsection the sentence is in ("B. The remainder of this act ...")
        # the act's closing lines run onto the clause where the OCR lost the sentence's end ("... on October 1, 976. d by
        # the Governor ~ June 16, 1975", 1975 ch. 169) are not its date
        text = re.split(r"\s\S{0,9}d\s+by\s+the\s+Governor\b|\sFiled\s+in\s+the\s+[Oo]ffice\b", text, maxsplit=1)[0]
        if subs := lead_in_subsections(text):
            return any([stated(sub, retro_apart, printed) for sub in subs])
        if lm := _FOLLOWING_EFFECTIVE.match(text):
            # "The following sections are effective from and after June 30, 2028: 1. Section 32-109, Arizona Revised
            # Statutes, as amended by section 2 of this act. 2. ..." (2024 ch. 222): the list ends at a lettered subsection
            listed, text = (re.split(r"\s(?=[B-Z]\.\s+[A-Z])", lm.group(2), maxsplit=1) + [""])[:2]
            d = effective_day(lm.group(1))
            fields = dict(
                # a lead-in naming an event: "The following are effective as prescribed in Laws 2005, chapter 143, section
                # 15" (2006 ch. 114)
                eff_kind="conditional" if waits_on_event(lm.group(1), d) else "stated",
                eff_date=d,
                eff_clause=(lm.group(1) + ": " + listed)[:300],
                eff_uncertain=d is None,
            )
            # item by item: one that names the act section ("Section 32-1907 ... as amended by section 28 of this
            # act") dates that act section's change only, not every version of the statute the act makes (2024
            # ch. 222 sec. 27 amends 32-1907 from the general date; sec. 28's version waits for 2028)
            # (items cut at their numbers, and at each "Section 13-3991" where OCR lost the numbers: 2021 ch. 390)
            items = [
                piece
                for item in re.split(r"(?:^|\s)\d{1,3}\.\s+(?=[A-Z])", listed)
                for piece in re.split(r"(?=\bSection\s+\d{1,2}-\d)", item)
            ]
            by_act_section = bool(re.search(r"\bby\s+section\s+\d{1,3}\s+of\b", listed, re.I))
            for item in items:
                named = [
                    s for s in sections_in(_CITED_LAW.sub("", repair_citation(item))) if any(c.section == s for c in changes)
                ]
                # "as amended by section 5 of this act", or its OCR remnant "as amended by section 5 of oe"
                nums = _act_section_numbers(item) or re.findall(
                    r"\bas\s+(?:amended|added)\s+by\s+section\s+(\d{1,3})\s+of\b(?!\s+(?:title|chapter|Laws))", item, re.I
                )
                if nums:
                    for num in nums:
                        for c in by_unit.get(num, []):
                            if not named or c.section in named:
                                for k, v in fields.items():
                                    setattr(c, k, v)
                elif by_act_section:
                    # the list dates act sections, but OCR lost this item's number (2024 ch. 222's items 13 to 27
                    # are columns of statute numbers apart from their "as amended by section 28 of"): of a statute
                    # the act amends twice, the delayed version is the later act section, amending the first
                    for sec in named:
                        mine = [c for c in changes if c.section == sec and reaches(item, c)]
                        last = max((c.act_section for c in mine if c.act_section.isdigit()), key=int, default=None)
                        for c in mine:
                            if len(mine) == 1 or c.act_section == last:
                                for k, v in fields.items():
                                    setattr(c, k, v)
                else:
                    override_sections(named, item, **fields)
        # (a sentence's end the OCR read as a comma: "... the effective date of this act, The provisions of section 4 of
        # this act shall become effective January 1, 1979", 1978 ch. 19)
        split = r"(?<=\.)\s+(?=[A-Z])|,\s+(?=The\s+provisions\s+of\s+sections?\s+\d)"
        # the sentences as printed, before a running head was taken out (``printed``)
        printed_parts = set(re.split(split, printed)) if printed is not None else set()
        for part in re.split(split, text):
            if lm := _CLAUSE_LETTER.match(part + " "):
                letter = lm.group(1)
            d = effective_day(part)
            if (
                d is None
                and _APPLIES_TO.search(part)
                and not _THIS_ACT.match(part)
                # "is effective, and applies to taxable periods beginning, from and after the last day of the month of
                # the general effective date" (2018 ch. 338) is a later day, not read
                and not re.search(r"\b(?:is|are|becomes?)\s+effective\b", part, re.I)
            ):
                continue  # no date of its own: the sections it names take the act's
            if _THIS_ACT.match(part) and _TAX_PERIODS_MONTH_AFTER.search(part) and general_effective_date:
                # the act takes the general date; the month after it is the tax periods it reaches
                applies_from = _first_of_next_month(general_effective_date)
                whole = True
                continue
            if exc := _EXCEPT_FOR_THIS_ACT.match(part):
                # "Except for section 15-951, Arizona Revised Statutes, as amended by this act, this act is effective
                # from and after June 30, 2023" (2022 ch. 285): the act takes the date, the excepted change the
                # general date unless it has its own (sec. 7's delayed repeal of 15-951)
                excepted = exc.group(1)
                nums = _act_section_numbers(excepted)
                named = sections_in(_CITED_LAW.sub("", repair_citation(excepted)))
                for c in changes:
                    if (c.act_section in nums or c.section in named) and not c.eff_kind:
                        c.eff_kind, c.eff_date = "general", general_effective_date
                        c.eff_clause, c.eff_uncertain = part[:300], general_effective_date is None
                whole = True
                if kind != "emergency":
                    kind, date, clause, uncertain = "stated", d, part[:300], d is None
                continue
            if _EXCEPT_THIS_ACT.match(part):
                # "Except as provided in section 10 of this act, this act is effective from and after September 30,
                # 2019" (2019 ch. 157): the act's date, not section 10's (the excepted section dates its own changes)
                # ("Except as provided in subsections A and B of this section, the provisions of this act shall become
                # effective as provided by law", 1981 4th s.s. ch. 1: the general date, which the act has)
                whole = True
                if kind != "emergency" and not (d is None and _BY_LAW.search(part)):
                    kind, date, clause, uncertain = "stated", d, part[:300], d is None
                continue
            if _THIS_ACT.match(part) and (ex := _EXCEPT_SECTIONS.match(part)):
                # "This act is effective from and after June 30, 2020, except section 28-4301, Arizona Revised Statutes,
                # as amended by Laws 2018, chapter 298, section 6 and this act, and section 41-3451, ... become effective
                # on the date prescribed by Laws 2018, chapter 298, section 12 but only on the occurrence of the
                # condition ..." (2019 ch. 252): the act's date, and the excepted sections' own
                e = effective_day(ex.group(2))
                fields = (
                    dict(eff_kind="conditional", eff_date=None, eff_clause=part[:300], eff_uncertain=True)
                    if _CONDITION.search(ex.group(2))
                    else dict(eff_kind="stated", eff_date=e, eff_clause=part[:300], eff_uncertain=e is None)
                )
                for piece in re.split(r"\band\s+(?=sections?\s+\d{1,2}-\d)", ex.group(1), flags=re.I):
                    named = sections_in(_CITED_LAW.sub("", repair_citation(piece)))
                    # of a statute the act amends in two versions, the one amending the version the clause names
                    # (sec. 31 amends 28-4301 "as amended by Laws 2018, chapter 298, section 6"; sec. 30 the 2014 one)
                    cited = re.findall(r"chapter\s+(\d+),\s*section\s+(\d+)", piece, re.I)
                    for sec in named:
                        mine = [c for c in changes if c.section == sec]
                        if len({c.act_section for c in mine}) > 1 and cited:
                            mine = [
                                c
                                for c in mine
                                if any(
                                    re.search(rf"chapter\s+{a},\s*section\s+{b}\b", head_of.get(c.act_section, ""), re.I)
                                    for a, b in cited
                                )
                            ] or mine
                        for c in mine:
                            for k, v in fields.items():
                                setattr(c, k, v)
                whole = True
                if kind != "emergency":
                    kind, date, clause, uncertain = "stated", d, part[:300], d is None
                continue
            if retro_whole(part, d, general_effective_date, retro_apart):
                # "Effective date; retroactivity / The provisions of this act shall become effective retroactive to the
                # tax year beginning from and after December 31, 1977" (1978 ch. 112): the act takes its general date
                applies_from = d
                whole = True
                continue
            if _THIS_ACT.match(part) and _CONDITION.search(part):
                # "This act shall become effective from and after December 31, 1967 and then only if senate bill number
                # 23 ... is enacted into law" (1967 ch. 70), "... only if Senate Bill 1003 ... becomes law" (2010 6th
                # s.s. ch. 2)
                whole = True
                if kind != "emergency":
                    kind, date, clause, uncertain = "conditional", None, part[:300], True
                continue
            if (
                _BY_LAW.search(part)
                and not _MONTH_AFTER_OTHERWISE.search(part)
                and (nums := _act_section_numbers(part.replace("§§", "Sections").replace("§", "Section")))
            ):
                # (not "effective on the first day of the first calendar month after they would otherwise have become
                # effective as provided by law", 1981 2nd s.s. ch. 2: a month later, read below)
                # "Section 11 of this act shall become effective as provided by law" (1985 ch. 266; "§§ 7, 9, 10, 11 and
                # 12 of this act", 1980 ch. 253): the general effective date
                override(
                    nums,
                    eff_kind="general",
                    eff_date=general_effective_date,
                    eff_clause=part[:300],
                    eff_uncertain=general_effective_date is None,
                )
                continue
            if _REMAINDER.match(part):
                if d is not None and not (general_effective_date and d < general_effective_date) and not _CONDITION.search(part):
                    remainder.append((d, part, letter))
                continue  # "... is effective as provided by law": the general date the rows have
            if dm := _DATE_OF_THIS_ACT.match(part):
                # (a date before the general one, with no emergency, is left for review)
                whole = True
                if d is None or (general_effective_date and d < general_effective_date) or _CONDITION.search(part):
                    continue
                exc = (dm.group("exc") or "").replace("§§", "Sections").replace("§", "Section")
                excepted = _act_section_numbers(re.sub(r"\bthereof\b", "", exc) + " of this act") if exc else []
                for c in changes:
                    if c.act_section in excepted and not c.eff_kind:
                        c.eff_kind, c.eff_date = "general", general_effective_date
                        c.eff_clause, c.eff_uncertain = part[:300], general_effective_date is None
                if kind != "emergency":
                    kind, date, clause, uncertain = "stated", d, part[:300], False
                continue
            # "Sections 1 to 9, inclusive, of this act shall become effective on January 1, 1971" (1970 ch. 125)
            nums = _act_section_numbers(_TO_INCLUSIVE.sub(r"\1 through \2", part))
            new_form = False
            if not nums and "§" in part and not _MONTH_AFTER_OTHERWISE.search(part):
                # "The provisions of §§ 2, 3, 4, ... and 35 of this act shall become effective on January 1, 1979" (1978 ch. 198)
                nums = _act_section_numbers(part.replace("§§", "Sections").replace("§", "Section"))
                new_form = bool(nums)
            if not nums and (bare := _EFFECTIVE_BARE_LIST.match(part)):
                listed = re.sub(r"\bsections?\b", " ", bare.group(1), flags=re.I)
                nums = _act_section_numbers(f"Sections {listed} of this act")
                new_form = bool(nums)
            if not nums and _MONTH_AFTER_OTHERWISE.search(part):
                # "Section 28-1591, ... as amended by § 23 of this act is effective on the first day of the first calendar
                # month after it would otherwise have become effective" (1981 2nd s.s. ch. 2 sec. 39 F)
                nums = _act_section_numbers(part.replace("§§", "Sections").replace("§", "Section"))
            named = (
                sections_in(_CITED_LAW.sub("", repair_citation(part)))
                if not nums and not _THIS_ACT.match(part) and _BY_THIS_ACT.search(part)
                else []
            )
            if (
                not nums
                and not named
                and (al := _EFFECTIVE_ARS_LIST.match(part))
                and not re.search(r"Arizona\s+Revised\s+Statutes|\bas\s+(?:amended|added)\b|\bLaws\b", al.group("list"), re.I)
            ):
                in_part = set(_PART_OF_SECTION.findall(al.group("list")))
                named = [
                    x
                    for x in sections_in(al.group("list"), ranges=True)
                    if x not in in_part and any(c.section == x for c in changes)
                ]
                new_form = bool(named)
            if new_form and (
                d is None
                or (general_effective_date and d < general_effective_date)
                or _CONDITION.search(part)
                or re.search(r"\buntil\b|\bexpires?\b|\bterminates?\b", part, re.I)  # "effective until June 30, 1981"
            ):
                continue  # a new form's date before the general date, or waiting on an event: left as it is, for review
            # "Sections 19 and 21 of this act shall become effective retroactively to the tax year beginning from and after
            # December 31, 1976" (1977 ch. 152 "Effective dates"): a date before the act is the sections' retroactive one
            how = (
                "retroactive"
                if _RETROACTIVE.search(part) and (d is None or general_effective_date is None or d < general_effective_date)
                else "stated"
            )
            if waits_on_event(part, d):
                how = "conditional"
            computed = None
            if d is None and (computed := general_relative(part, general_effective_date, own_session)):
                d = computed
            elif d is None and (
                relative := relative_day(
                    part, general_effective_date, own_session, date if kind in ("general", "stated") else None
                )
            ):
                d = computed = relative
                relative_rows.add(part[:300])
            elif d is None and named and not nums and _NO_DATE_NOTE.match(part):
                # "Notwithstanding subsection A of this section, the school facilities board shall use the provisions of
                # section 15-2031 ... in fiscal year 2004-2005 ..." (2004 ch. 274 sec. 8 B): no date of its own, the
                # section keeps subsection A's
                continue
            elif d is not None and (named or nums) and not _DATING_VERB.search(part):
                # a sentence naming the sections and a date that dates nothing: "B. Sections 42-6008 and 42-6009 ... shall
                # not be cited or considered in ... the model city tax code in effect before October 1, 2005" (2005 ch.
                # 116), "B. Before October 1, 2005 ... each employer who chooses to not withhold tax pursuant to section
                # 43-401 ... shall notify each employee" (2005 ch. 311)
                continue
            before = {id(c): c.eff_date for c in changes}
            # "Subject to the provision of section 16 of this act, the provisions of sections 1 through 15 of this act
            # are effective from and after January 1, 1987" (1985 ch. 304), where section 16 is the act's condition: the
            # date holds only if the condition does
            unsure = d is None or bool((sm := _SUBJECT_TO.match(part)) and sm.group(1) in conditional_units)
            # statutes named "as added by section 7 of this act" date that act section's changes to them, not all of
            # its changes ("C. Sections 13-4401 through 13-4435 and section 13-4437, ..., as added by section 7 of this
            # act, are effective from and after December 31, 1991. D. Section 13-4436, ..., as added by section 7 of
            # this act, is effective from and after June 30, 1992", 1991 ch. 229 sec. 17)
            by_only = [n for n in nums if n not in _act_section_numbers(_AS_BY_SECTION.sub("", part))]
            statutes = (
                [
                    x
                    for x in sections_in(_CITED_LAW.sub("", repair_citation(_AS_BY_SECTION.sub("", part))), ranges=True)
                    if any(c.section == x and c.act_section in by_only for c in changes)
                ]
                if by_only
                else []
            )
            if nums and statutes:
                fields = dict(eff_kind=how, eff_date=d, eff_clause=part[:300], eff_uncertain=unsure)
                if direct := [n for n in nums if n not in by_only]:
                    override(direct, named_in=part, **fields)
                for c in changes:
                    # the chapter or article the act section adds comes into force with the first of its sections a
                    # clause dates (1991 ch. 229's chapter 40 with subsection C's sections, not D's one)
                    scope = c.section is None and not c.eff_kind
                    if c.act_section in by_only and (c.section in statutes or scope) and not own_repeal(c):
                        for k, v in fields.items():
                            setattr(c, k, v)
            elif nums:
                override(nums, named_in=part, eff_kind=how, eff_date=d, eff_clause=part[:300], eff_uncertain=unsure)
            elif named:
                override_sections(named, part, eff_kind=how, eff_date=d, eff_clause=part[:300], eff_uncertain=d is None)
            elif _THIS_ACT.match(part) or _EXCEPT_THIS_ACT.match(part):
                whole = True
                if d is None and _ON_THIS_ACTS_DATE.search(part) and not _EVENT.search(part):
                    continue  # the act's own date: the general one it has
                if (
                    printed is not None
                    and part not in printed_parts
                    and d is not None
                    and general_effective_date
                    and d < general_effective_date
                ):
                    continue  # read only past a running head, and before the general date: left for review
                if kind != "emergency":
                    kind, date, clause, uncertain = how if how == "conditional" else "stated", d, part[:300], d is None
            if new_form:
                noted_rows.extend(
                    (c, c.eff_date, part[:300], _clause_note(clause_unit, letter))
                    for c in changes
                    if c.eff_clause == part[:300] and before[id(c)] != c.eff_date
                )
            if computed:
                computed_rows.extend(
                    (c, computed, part[:300])
                    for c in changes
                    if c.eff_date == computed and before[id(c)] != computed and c.eff_clause == part[:300]
                )
        for d, part, sub in remainder:
            # the changes no other clause of the act has dated, the act's own sections named elsewhere in it included
            for c in changes:
                if not c.eff_kind:
                    c.eff_kind, c.eff_date, c.eff_clause, c.eff_uncertain = "stated", d, part[:300], False
                    noted_rows.append((c, d, part[:300], _clause_note(clause_unit, sub, remainder=True)))
        return whole

    for u in units:
        body, _ = strip_unit_prefix(u.text)
        sentences = _clause_sentences(body)
        text = _CLAUSE_HEADING.sub("", sentences)
        if u.kind == "emergency" and _NOT_ENACTED.search(sentences[:120]):
            pass  # "Emergency [Emergency Not Enacted]": the clause failed its two-thirds vote; the act takes the general date
        elif u.kind == "emergency":
            kind, date, clause, uncertain = "emergency", signed, text[:300], signed is None
        elif u.kind == "effective_date":
            clause_unit = u.number
            headless = _CLAUSE_RUNNING_HEAD.sub(" ", text).strip()
            stated(headless, retro_apart=bool(u.heading and _RETRO_HEADING.match(u.heading)), printed=text)
        elif u.kind == "retroactivity":
            parts = re.split(r"(?<=\.)\s+(?=[A-Z])", text)
            # the statutes a sentence of the clause names as this act changes them ("as amended by this act", "as
            # added by this act"): their rows take that sentence's day, not the day another sentence gives paragraphs
            # another law added ("A. Section 42-1310.01, subsection A, paragraph 41, ..., as added by Laws 1994, chapter
            # 240, section 1, applies retroactively to taxable periods beginning from and after June 30, 1990" beside
            # "B. Section 42-1310.01, subsection A, paragraph 42, ..., as amended by this act, applies retroactively to
            # July 17, 1994", 1995 ch. 200 sec. 21)
            own_named = {x for part in parts if _BY_THIS_ACT.search(part) for x in _retroactive_sections(part)}
            for part in parts:
                d = retro_day(part)
                if d and general_effective_date and (d - general_effective_date).days > 365:
                    # a date reached back to more than a year after the act's general date is a misread year ("July 1,
                    # 1998" in a 1993 act, 1993 ch. 18): no date, for the readings to give
                    d = None
                nums = _act_section_numbers(part)
                # a sentence under the heading that dates sections ahead, not back ("C. Section 3 of this act is
                # effective from and after September 30, 1987" beside two retroactive ones, 1987 ch. 352 sec. 5)
                # (a date before the general date is retroactive whatever the words: "effective rewoactively to July 1,
                # 2016", 2016 ch. 13; "is effective to from and after June 30, 1996", 1996 ch. 220)
                ahead = d is not None and general_effective_date is not None and d >= general_effective_date
                how = "stated" if ahead and not _RETROACTIVE.search(part) else "retroactive"
                # a delayed-repeal unit keeps its own date or condition (2017 ch. 76 sec. 22 A names sec. 19, which repeals
                # 35-319 on one of two conditions)
                # (a delayed-repeal unit with neither takes the clause's date: 2010 ch. 117 sec. 19 of 15-1474)
                nums = [
                    x for x in nums if not any(c.eff_kind == "conditional" and c.action == "repeal" for c in by_unit.get(x, []))
                ]
                if (waits := _SUBJECT_TO_ANY.search(part)) and waits.group(1) in conditional_units:
                    # "Section 1 of this act is effective retroactively to July 1, 1993, subject to the provisions of
                    # section 9" (1993 ch. 135 sec. 10), where sec. 9 holds sec. 1 until rules are adopted: it still waits,
                    # and keeps the day it applies from once the condition is met
                    if how == "retroactive":
                        for x in nums:
                            for c in by_unit.get(x, []):
                                if c.eff_kind == "conditional" and not own_repeal(c):
                                    keep_retro_day(c, d)
                    nums = [x for x in nums if not any(c.eff_kind == "conditional" for c in by_unit.get(x, []))]
                if nums:
                    dated_before = {id(c) for c in changes if c.eff_kind}
                    # a delayed repeal keeps its own date: "Section 7 of this act applies retroactively to June 21, 2006"
                    # does not move "Section 36-2007 ... is repealed from and after June 30, 2008" (2007 ch. 222)
                    override(
                        [n for n in nums if not any(own_repeal(c) for c in by_unit.get(n, []))],
                        eff_kind=how,
                        eff_date=d,
                        eff_clause=part[:300],
                        eff_uncertain=d is None,
                    )
                    for n in nums:
                        for c in by_unit.get(n, []):
                            if not own_repeal(c) and any(own_repeal(x) for x in by_unit.get(n, [])):
                                c.eff_kind, c.eff_date, c.eff_clause, c.eff_uncertain = how, d, part[:300], d is None
                    # the A.R.S. sections the same list names beside the act's own (1990 ch. 292 sec. 17); an item naming
                    # its version by act sections is theirs, dated above, even where none of them amends it ("as amended
                    # by section 18 of this act", 1994 ch. 324 sec. 15, of a statute secs. 13 and 14 amend: left for a
                    # reading of the page); a date another clause gave a section is kept
                    for secs, by in _retroactive_list_items(part):
                        if by:
                            continue
                        override_sections_keeping(
                            secs,
                            part,
                            dated_before,
                            dict(eff_kind=how, eff_date=d, eff_clause=part[:300], eff_uncertain=d is None),
                        )
                elif _THIS_ACT.match(part) or _THIS_ACT.match(_EXCEPT_LEAD.sub("", part)):
                    # "Except as provided in subsection B of this section, this act applies retroactively to from and
                    # after June 30, 2021" (2021 ch. 413 sec. 30 A; B dates 28-2007 apart)
                    applies_from = d
                elif named := _retroactive_sections(part):
                    # "Section 38-905, Arizona Revised Statutes, as added by this act, is effective retroactively to July 1, 1990";
                    # a row's date from another clause is kept (2000 ch. 1 states both), and only that row: sec. 25's
                    # delayed repeals of 43-1086 and five more leave sec. 26's day for the six amendments (2000 7th S.S.
                    # ch. 1); a sentence naming only another law's version leaves a statute this act's own sentence names
                    if not _BY_THIS_ACT.search(part):
                        named = [x for x in named if x not in own_named]
                    override_sections_keeping(
                        named,
                        part,
                        {id(c) for c in changes if c.eff_kind},
                        dict(eff_kind="retroactive", eff_date=d, eff_clause=part[:300], eff_uncertain=d is None),
                    )
        elif u.kind == "conditional":
            subject = _condition_subject(text.replace("§§", "Sections").replace("§", "Section"))
            if subject is not None and (whole := _WHOLE_ACT_SUBJECT.match(subject)):
                # "This act shall not become effective unless the voters approve § 3 of this act": the act waits, not
                # the section named after the verb; "The provisions of this act, except § 3 of this act, shall not
                # ...": the act waits, the excepted sections take the general date unless dated otherwise
                # ("except for the provisions of section 116, shall not become effective", 1972 ch. 87: an excepted
                # number with no "of this act" is still one of the act's sections)
                exc = (whole["excepted"] or "").strip(" ,")
                excepted = _act_section_numbers(exc if re.search(r"of\s+this\s+act", exc, re.I) else f"{exc} of this act")
                if not _act_section_numbers(whole["rest"]):
                    kind, date, clause, uncertain = "conditional", None, text[:300], True
                    for c in changes:
                        if c.act_section in excepted and not c.eff_kind:
                            c.eff_kind, c.eff_date = "general", general_effective_date
                            c.eff_clause, c.eff_uncertain = text[:300], general_effective_date is None
                    continue
            nums = _act_section_numbers(text)
            # the act's sections the subjects name, part by part, where they name any: the condition's own words can name
            # another ("Section 23-407, ..., as amended by section 7 of this act, becomes effective only if ... the federal
            # occupational safety and health administration ... rejects the changes ... prescribed in section 23-407,
            # ..., as amended by section 6 of this act", 2016 ch. 356 sec. 21 A: sec. 7 waits, not sec. 6)
            by_subject = [
                n for part in _SUBSECTION.split(text) if (said := _condition_subject(part)) for n in _act_section_numbers(said)
            ]
            if by_subject:
                nums = list(dict.fromkeys(by_subject))
            if nums and subject is not None:
                # "Sections 1 and 2 of this act and § 3 of this act shall not become effective unless ...": both forms
                # in the one subject
                nums += [n for n in _act_section_numbers(subject) if n not in nums]
            if not nums and (marked := _act_section_numbers(text.replace("§§", "Sections").replace("§", "Section"))):
                # "The provisions of § 10 of this act shall not become effective unless the Constitution of Arizona is
                # amended" (1978 ch. 213; "§§ 27, 28 and 29", 1980 ch. 246): the named sections wait on it, the rest of
                # the act keeps its own date. Read only where no "sections N" form names them: 1980 2nd s.s. ch. 8 names
                # its conditional ones so and dates others in "§§" lists beside them. A statute named "as added by § 2 of
                # this act" waits alone, not the rest of its act section (37-909 of the chapter § 2 adds, 1980 ch. 38)
                statutes = [
                    x for x in sections_in(_CITED_LAW.sub("", repair_citation(text))) if any(c.section == x for c in changes)
                ]
                if statutes and re.search(r"\bas\s+(?:amended|added|repealed)\s+by\s+§", text, re.I):
                    override_sections(statutes, eff_kind="conditional", eff_date=None, eff_clause=text[:300], eff_uncertain=True)
                    # the act's sections the subject names beside the statute ("Section 41-104 ..., as amended by § 3 of
                    # this act, and § 1 of this act shall not become effective unless ...": § 1 waits too)
                    if subject is not None and (beside := _act_section_numbers(re.sub(_AS_BY_SECTION, "", subject))):
                        override(beside, eff_kind="conditional", eff_date=None, eff_clause=text[:300], eff_uncertain=True)
                    continue
                nums = marked
            if not nums and (bare := _BARE_SECTION_LIST.match(text)):
                # "Sections 2, 5, 7, 12, 24, 46 through 58 ... are effective from and after June 30, 1998 only if House
                # Bill 2255 ... is enacted" (1997 ch. 220), "Sections 52, 55, 56 and 80 do not become effective unless
                # H.B. 2308 ..." (1996 ch. 284): the act's own sections, named without "of this act"
                nums = _act_section_numbers(f"Sections {bare.group(1)} of this act")
            named = [] if nums else _conditional_sections(text)
            if named and not any(c.section in named for c in changes):
                # a statute the OCR read with a digit too many: the change it names, not the whole act, waits (only where
                # no statute the clause names is a change of the act: see _misread_change)
                named = [_misread_change(x, changes) or x for x in named]
            if nums:
                override(nums, named_in=text, eff_kind="conditional", eff_date=None, eff_clause=text[:300], eff_uncertain=True)
                # the statutes the same unit names beside them ("... of this act and sections 42-1482, 42-1483 and
                # 42-1491, Arizona Revised Statutes, as added by this act, do not become effective unless", 1985 ch. 308).
                # A statute named with the act section that changes it waits through that section alone: "Section 49-542,
                # ..., as amended by section 3 of this act, and section 49-542.03, ..., as amended by this act, do not
                # become effective unless ..." (2021 ch. 27 sec. 9 A) holds sec. 3's 49-542, not sec. 2's
                if _BY_THIS_ACT.search(text):
                    rest = _BY_NAMED_SECTION.sub("", text)
                    beside = [
                        x for x in sections_in(_CITED_LAW.sub("", repair_citation(rest))) if any(c.section == x for c in changes)
                    ]
                    if beside and _BY_THIS_ACT.search(rest):
                        override_sections(
                            beside, eff_kind="conditional", eff_date=None, eff_clause=text[:300], eff_uncertain=True
                        )
                _own_parts(text, changes)
            elif named and any(c.section in named for c in changes):
                # "Section 41-2124.01, ..., as amended by Laws 2007, chapter 292, section 13 and this act, does not become
                # effective unless ..." (2008 ch. 77 sec. 3): one version of a section the act amends twice, each act
                # section amending another version (sec. 1 the one sec. 12 made, sec. 2 the one sec. 13 made). Only the
                # act sections whose amending sentence cites that version wait; with none found, every change does
                # each statute named with its own version, in its own lettered part or before its own "and this act"
                # ("Section 42-5061, ..., as amended by Laws 2019, chapter 273, section 8 ... and this act, and section
                # 42-6004, ..., as amended by Laws 2019, chapter 163, section 24 ... and this act", 2021 ch. 417 sec. 14)
                cited: dict[str, list[set]] = {}
                for part in re.split(r"(?:^|\s)[A-Z]\.\s+(?=[A-Z])", text):
                    for chunk in re.split(r"\bthis\s+act\b", _NOT_EFFECTIVE.split(part, maxsplit=1)[0]):
                        if v := _versions_cited(chunk):
                            for s in sections_in(_CITED_LAW.sub("", repair_citation(chunk))):
                                cited.setdefault(s, []).append(v)

                def names_version(c: Change) -> bool:
                    return any(v <= _versions_cited(head_of.get(c.act_section, "")) for v in cited.get(c.section or "", []))

                found = {c.section for c in changes if c.section in named and names_version(c)}
                for c in changes:
                    # a statute none of whose rows cites the version named keeps today's reading: every row waits
                    if c.section in named and (c.section not in found or names_version(c)):
                        to_conditional(c, {"eff_kind": "conditional"})
                        c.eff_kind, c.eff_date, c.eff_clause, c.eff_uncertain = "conditional", None, _through_sentence(text), True
            else:
                kind, date, clause, uncertain = "conditional", None, text[:300], True
        elif kind == "general" and (im := _ON_SIGNATURE.search(text)):
            # "Pursuant to article IX, section 22, Constitution of Arizona, this act is effective only on the affirmative vote of
            # at least two-thirds ... and is effective immediately on the signature of the governor" (Proposition 108; Council's "E (P108)")
            kind, date, clause, uncertain = "emergency", signed, im.group(0)[:300], signed is None
    if units and not any(u.kind == "effective_date" for u in units):
        # an effective-date clause run into the act's last unit (_EMBEDDED_EFFECTIVE): read as its own unit, where it is
        # not the clause of a session law the unit amends ("Laws 2015, chapter 5, section 3 is amended to read: Sec. 3.
        # Effective date ...") nor numbered before the unit it is in (the same number is the splitter's: 2019 ch. 229's
        # unit 2 holds section 1's text and "Sec. 2. Effective date")
        last = units[-1]
        flat = _clause_sentences(strip_unit_prefix(last.text)[0])
        em = _EMBEDDED_EFFECTIVE.search(flat)
        num = _digits(em.group(1) or "") if em else ""
        if (
            em
            and not re.search(
                r"(?<!by\s)\bLaws\s+\d{4},\s*(?:[\w ]{0,40}session,\s*)?chapter\s+\d+,\s*section\s+\d+\s*,?\s*(?:is|are)\s+amended\b",
                flat[: em.start()],
                re.I,
            )
            and not (num.isdigit() and last.number.isdigit() and int(num) < int(last.number))
        ):
            clause_unit = num
            stated(flat[em.end() :], retro_apart=True)
    if kind == "general" and not any(u.kind == "emergency" for u in units):
        # an emergency clause no unit was cut for: "3. That this act is an emergency measure ..." in a land act's resolved
        # clauses (2021 ch. 203), or "Sec. 4. Emergency" run into another unit's text (2016 ch. 3)
        for blob in [chapter_text] + [u.text for u in units]:
            flat = re.sub(r"\s+", " ", blob)
            if (em := _EMERGENCY_CLAUSE.search(flat)) and not _FAILED.search(flat[max(0, em.start() - 300) : em.end() + 200]):
                kind, date, clause, uncertain = "emergency", signed, em.group(0)[:300], signed is None
                break
    if kind == "general" and not any(u.kind == "emergency" for u in units):
        # no clause read, but the act's title says "... and declaring an emergency" (1912-1955: the clause lost to the scan
        # or cut off, Laws 1933, 1st S.S., chs. 10, 15, 16): an emergency measure on the title's word, marked uncertain,
        # unless the act marks its clause as failing its vote (Laws 1950, 1st S.S., ch. 51)
        head = re.sub(r"\s+", " ", re.split(r"\bBe\s+it\s+enacted\b", chapter_text, maxsplit=1, flags=re.I)[0])
        whole = re.sub(r"\s+", " ", " ".join([chapter_text] + [u.text for u in units]))
        if (tm := re.search(r"\bdeclaring\s+an\s+emergency\b", head, re.I)) and not _FAILED.search(whole):
            kind, date, clause, uncertain = "emergency", signed, "title: " + head[max(0, tm.start() - 120) : tm.end()], True
    for c, day, said, note in noted_rows:
        if c.eff_date == day and c.eff_clause == said and note not in (c.basis or ""):
            c.basis = f"{c.basis + '; ' if c.basis else ''}{note}"
    for c, day, said in computed_rows:
        note = _RELATIVE_NOTE if said in relative_rows else _COMPUTED_NOTE
        if c.eff_date == day and c.eff_clause == said and note not in (c.basis or ""):
            c.basis = f"{c.basis + '; ' if c.basis else ''}{note}"
    return ActEffective(kind=kind, date=date, clause=clause, uncertain=uncertain, applies_from=applies_from)


# --- whole act -----------------------------------------------------------------


def _unit_sort_key(path: Path, fields: dict) -> tuple:
    pages = fields.get("pages") or [0]
    num = re.match(r"(\d+)", str(fields.get("section") or "0"))
    return (pages[0], int(num.group(1)) if num else 0, path.name)


def load_act(act_dir: Path) -> tuple[str, list[Unit]]:
    """The chapter text and the act's units in print order (sub-directories
    such as ``article-N/`` included). Struck wording (``~~deleted~~``) is left
    out of what the parser reads; each unit keeps it in ``marked``."""
    chapter_path = act_dir / "chapter.md"
    chapter_text = strip_struck(frontmatter.read(chapter_path)[1]) if chapter_path.exists() else ""
    units: list[tuple[tuple, Unit]] = []
    for p in sorted(act_dir.rglob("section-*.md")):  # a tie in the sort key keeps file order, not the filesystem's
        fields, body = frontmatter.read(p)
        u = Unit(number=str(fields.get("section") or ""), text=body.strip(), path=str(p), pages=list(fields.get("pages") or []))
        units.append((_unit_sort_key(p, fields), u))
    units.sort(key=lambda t: t[0])
    # A code chapter the act adds ("is amended by adding a new chapter 3, to read:") can be split into its own
    # sub-directory, its text in that directory's chapter.md (1997 ch. 150): the text belongs to the unit before it.
    for p in sorted(act_dir.rglob("*/chapter.md")):
        fields, body = frontmatter.read(p)
        first = (fields.get("pages") or [None])[0]
        before = [u for k, u in units if first is not None and k[0] <= first and Path(cast(str, u.path)).parent != p.parent]
        if body.strip() and before and before[-1].text.rstrip().endswith(":"):
            before[-1].text = f"{before[-1].text.rstrip()}\n\n{body.strip()}"
    return chapter_text, fold_added_text([u for _, u in units])


# an act section adding a title, chapter or article: its added text runs on to the act's next section
_ADDS_TEXT_LEAD = re.compile(
    r"\bamended\s+by\s+adding\b[^:]{0,300}?\b(?:titles?|chapters?|articles?)\b[^:]{0,300}?\bto\s+read\s*:", re.I
)
_ACT_SECTION_OPENS = re.compile(r"\s*(?:Sec|See|Seo)\s*[.,]\s*(\d+[A-Z]?)\s*\.")  # the act's own "Sec. 4."
_INNER_SECTION_OPENS = re.compile(r"\s*(?:\+\+\s*)?(?:Section|SECTION)\s+\d+\s*\.")  # "Section 1." in the added text


def fold_added_text(units: list[Unit]) -> list[Unit]:
    """Units cut inside the text an act section adds, at a "Section N." of that text, put back into that act section
    (Laws 1981, ch. 1, sec. 2's new title 15 cut at "SECTION 1. The commission shall adopt bylaws ..."; Laws 1995,
    ch. 132, sec. 3's new title 28 cut at an interstate agreement's "Section 1. As used in this agreement", whose
    "Section 4." to "Section 8." come before the act's own secs. 4 to 8). A run is folded only where all of these hold:
    the unit before it adds a title, chapter or article ("amended by adding ... to read:"); every unit of the run opens
    "Section N." or "SECTION N." (after "++" or not), never the act's own "Sec. N."; the run ends at the act's next
    section, "Sec. N+1.", or at the act's end; and a number in the run repeats one the act has already. Anything else
    is left as split."""
    out: list[Unit] = []
    i = 0
    while i < len(units):
        host = units[i]
        out.append(host)
        i += 1
        lead = host.text[:800]
        if not (_ADDS_TEXT_LEAD.search(lead) and re.fullmatch(r"\d+", host.number or "")):
            continue
        j = i
        while j < len(units) and _INNER_SECTION_OPENS.match(units[j].text):
            j += 1
        run = units[i:j]
        if not run:
            continue
        nxt = units[j] if j < len(units) else None
        ends = nxt is None or ((m := _ACT_SECTION_OPENS.match(nxt.text)) is not None and m.group(1) == str(int(host.number) + 1))
        seen = {u.number for u in out}
        repeats = any(u.number in seen or u.number in {v.number for v in run[:k]} for k, u in enumerate(run))
        if not (ends and repeats):
            continue
        marked = any(u.marked for u in (host, *run))
        out[-1] = replace(
            host,
            text="\n\n".join(u.text for u in (host, *run)),
            marked="\n\n".join(u.marked or u.text for u in (host, *run)) if marked else None,
            pages=sorted({p for u in (host, *run) for p in u.pages}),
        )
        i = j
    return out


_CLAUSE_SPLIT = re.compile(r"(?<=[.;])\s+(?=(?:[B-Z]|[2-9]|\d{2})\.\s+(?:Sections?|Title)\b)")


def _clauses(unit: Unit) -> list[Unit]:
    """Second and later lettered/numbered clauses of one unit ("A. Section 1-101 ... is repealed. B. Section 1-102 ... is repealed.")."""
    if unit.kind not in ("amendment", "repeal", "delayed_repeal", "renumber", "other"):
        return []
    body, _ = strip_unit_prefix(unit.text)
    head = body[: body.find(":")] if ":" in body[:4000] else body[:4000]
    out = []
    for p in _CLAUSE_SPLIT.split(head)[1:]:
        p = re.sub(r"^(?:[B-Z]|\d{1,2})\.\s+", "", p)  # the clause label ("B. Section ...")
        sub = Unit(number=unit.number, text=f"Sec. {unit.number}. {p}", path=unit.path, pages=unit.pages)
        classify_unit(sub)
        if sub.kind == "other":
            sub.kind = "amendment"
        out.append(sub)
    return out


def _edit_le1(a: str, b: str) -> bool:
    """At most one insertion, deletion or substitution apart."""
    if abs(len(a) - len(b)) > 1:
        return False
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1] <= 1


_HEADING_WITNESS = "in the title and in the quoted heading"


def _quoted_heading(num: str, text: str) -> bool:
    """A quoted statute heading for `num`: "33-1431. Security deposits", or with a comma, "33-1413, Terms" (1988), but not
    a citation ("Section 33-1413, Arizona Revised Statutes", "sections 33-1412, 33-1413")."""
    if re.search(r"(?:^|[\s§])" + re.escape(num) + r"\.\s+[A-Z]", text):
        return True
    return bool(
        re.search(
            r"(?:^|[\s§])(?<![Ss]ection )(?<![Ss]ec\. )(?<!and )(?<!, )"
            + re.escape(num)
            + r",\s+(?!Arizona|Revised|A\.)[A-Z][a-z]",
            text,
            re.M,
        )
    )


def _heading_witness(s: str, changes: list[Change], title_set: set[str], by_unit: dict) -> Change | None:
    """The one amend or add whose body number is a single edit from title number s, where the quoted
    statute heading ("33-1431. Security deposits") reads s and never the body number."""
    heads = [
        c
        for c in changes
        if c.section
        and c.section not in title_set
        and c.action in ("amend", "add")
        and _edit_le1(c.section, s)
        and c.act_section in by_unit
        and _quoted_heading(s, by_unit[c.act_section].text)
        and not _quoted_heading(c.section, by_unit[c.act_section].text)
    ]
    if len(heads) != 1:
        return None
    c = heads[0]
    c.basis = (
        f"{c.basis + '; ' if c.basis else ''}number read as {c.section} in the body, {s} in the title and in the quoted heading"
    )
    c.section, c.confidence = s, "high"  # two witnesses against one; two agreeing vision readings still win (with_rereads)
    return c


def _spaced_witness(units: list, s: str) -> Change | None:
    for u in units:
        if u.kind not in ("amendment", "repeal", "delayed_repeal"):
            continue
        op = re.sub(r"\s+", " ", _operative(u))
        m = _ARS.search(op)
        if not m:
            continue
        subject = re.sub(
            r"^\W*(?:Repeal\s*)?(?:Sections?|Title\s+\d+[^,]*,\s*(?:chapter|article)[^,]*,)?\s*", "", op[: m.start()], flags=re.I
        )
        if re.search(r"[A-Za-z]{3,}", re.sub(r"\bsections?\b", "", subject, flags=re.I)):
            continue
        comp = re.sub(r"[^\d.\-]", "", subject).strip(".")
        if comp != s:
            continue
        vm = _VERB.search(op[m.end() :])
        verb = vm.group("verb").lower() if vm else ""
        action = "repeal" if verb.startswith("rep") else "add" if "add" in verb else "amend" if verb.startswith("amend") else None
        if action:
            return Change(
                u.number,
                action,
                section=s,
                confidence="low",
                basis=f"number read as {subject.strip()!r} in the body, {s} in the title",
            )
    return None


_LETTER_DIGIT = {"f": "1", "t": "1", "i": "1", "I": "1", "l": "1", "L": "1", "B": "8", "O": "0", "o": "0", "S": "5", "Z": "2"}


def _letter_variants(s: str) -> list[str]:
    """A title number with a digit read as a letter ("36-15f", "42-200L"): the numbers it could be."""
    head, _, tail = s.partition("-")
    return [
        head + "-" + tail[:i] + _LETTER_DIGIT[ch] + tail[i + 1 :]
        for i, ch in enumerate(tail)
        if ch in _LETTER_DIGIT and i > 0 and tail[i - 1].isdigit()
    ]


_EMBEDDED = "not at a unit boundary (splitter)"


def _missing_next(label: str, unit: str, numbers: set[str]) -> bool:
    """``label`` is the act section right after ``unit``, one the splitter cut no unit for (units 1 and 3 cut: "2."
    inside unit 1 is sec. 2; "38." inside unit 2 is no section label, a line number or a list's item)."""
    return label.isdigit() and unit.isdigit() and int(label) == int(unit) + 1 and label not in numbers


_EMB_LABEL = re.compile(
    r"(?:(?<=\n)|(?<=\s)|^)\W{0,3}(?:S[eca][cec]|SEC|Sec)[.,:]?\s*(\d{1,3})[.,]\s+"
    r"(?=\W{0,3}(?:Section|Sections|Title|Chapter|Article|Repeal\w*|Rapeal\w*|Pepeal\w*|Sec\b|Laws)\b)"
)
_EMB_SENT = re.compile(
    r"(?:Sections?|Sec\.)\s+\d{1,2}-\d{1,5}[A-Za-z]?\d*(?:\.\d{1,3})*\W{0,3}(?:(?:,|and)\s*\d{1,2}-\d[\d.]*\W{0,3})*"
    r"\s*,?\s*Arizona\s+Revised\s+Statutes\W{0,3}\s+(?:is|are|as)\b"
)


def _embedded_changes(units: list[Unit]) -> list[Change]:
    """Changes read from "Sec. 2. Section 28-426, Arizona Revised Statutes, is repealed." sentences inside a unit,
    where the splitter did not cut. They are filed under the unit that holds the text, its printed label in the note."""
    out = []
    numbers = {u.number for u in units}
    for u in units:
        found = []
        flat = re.sub(r"\s+", " ", repair_citation(u.text))
        for m in _EMB_SENT.finditer(flat):
            if m.start() < 25:
                continue
            lab = None
            for lm in re.finditer(
                r"(?<!chapter )(?<!chapters )(\b\d{1,3},\s)?(?:Sec(?:tion)?|See|Sac)\W{0,2}\s*(\d{1,3})[.,]",
                flat[max(0, m.start() - 90) : m.start()],
                re.I,
            ):
                lab = None if lm.group(1) else lm.group(2)  # not "chapter 166, section 9," of a cited law
            if (
                lab is None
                and (bare := re.search(r"(?:^|\s)\W{0,3}(\d{1,3})\.\s*$", flat[max(0, m.start() - 12) : m.start()]))
                and _missing_next(bare.group(1), u.number, numbers)
            ):
                lab = bare.group(1)  # the label's word lost: ".. 2. Section 41-2373, ..." (1988 ch. 5, no unit 2 cut)
            end = flat.find(":", m.end())
            chunk = flat[m.start() : (end + 1 if 0 <= end < m.end() + 400 else m.end() + 200)]
            sub = Unit(number=lab or u.number, text=f"Sec. {lab or u.number}. " + chunk, path=u.path, pages=u.pages)
            classify_unit(sub)
            found += [(lab, c) for c in parse_unit_changes(sub)]
        ms = [m for m in _EMB_LABEL.finditer(u.text) if m.start() > 15]
        for i, m in enumerate(ms):
            end = ms[i + 1].start() if i + 1 < len(ms) else len(u.text)
            sub = Unit(number=m.group(1), text=f"Sec. {m.group(1)}. " + u.text[m.end() : end], path=u.path, pages=u.pages)
            classify_unit(sub)
            found += [
                (m.group(1), c) for c in parse_unit_changes(sub) + [c for s2 in _clauses(sub) for c in parse_unit_changes(s2)]
            ]
        seen = set()
        for lab, c in found:
            if c.action != "mention" and c.target_kind == "ars" and c.section and (c.action, c.section) not in seen:
                seen.add((c.action, c.section))
                label = f"printed as sec. {lab}, " if lab and lab != u.number else ""
                c.basis = f"{c.basis + '; ' if c.basis else ''}{label}found inside unit {u.number}'s text, {_EMBEDDED}"
                c.act_section = u.number
                out.append(c)
    return out


def parse_act(
    chapter_text: str, units: list[Unit], general_effective_date: dt.date | None = None, signed_reading: dt.date | None = None
) -> ParsedAct:
    """``signed_reading``: the approval date two vision-model readings of the closing page agree on
    (``reading_signed``), used only when the OCR gives none, before the effective date is worked out from it."""
    heading = parse_heading(strip_struck(chapter_text))
    for u in units:
        classify_unit(u)
    changes: list[Change] = []
    for u in units:
        unit_changes = parse_unit_changes(u) + [
            c for sub in _clauses(u) for c in parse_unit_changes(sub) if c.action != "mention"
        ]
        # a scope row the unit's own reading and a clause's both give (a numbered item, "2. Title 41, chapter 4, article
        # 8, Arizona Revised Statutes, is repealed", 1984 ch. 251 sec. 28) is held once
        seen: set[tuple] = set()
        kept = []
        for c in unit_changes:
            key = (c.action, c.scope_title, c.scope_chapter, c.scope_article)
            if c.section is None and c.scope_title and c.action in ("repeal", "renumber"):
                if key in seen:
                    continue
                seen.add(key)
            kept.append(c)
        unit_changes = kept
        if any(c.scope_article and c.listed for c in unit_changes):
            # a list read in one clause, where another clause moves or repeals the whole chapter ("A. Title 36, chapter
            # 14 ... is transferred ... B. ... Title 36, chapter 14, articles 1, 2 and 3 ... are transferred", 1986 ch.
            # 368, sec. 37): the list restates it
            whole = re.sub(r"\s+", " ", _operative(u))
            unit_changes = [
                c
                for c in unit_changes
                if not (c.scope_article and c.listed and _whole_chapter_stated(whole, str(c.scope_title), str(c.scope_chapter)))
            ]
        have = {c.section for c in unit_changes if c.action == "renumber" and c.new_number}
        # a unit amending an earlier session law's transfer section restates that law's renumberings ("Laws 1997,
        # chapter 220, section 56 is amended to read: Sec. 56. Transfer and renumber A. Sections 8-250 and 8-251 ... are
        # transferred and renumbered ... as sections 8-344 and 8-345", 1998 ch. 276 sec. 6): the earlier law's, not new ones
        # (one that gives them a new day, "BEGINNING ON JULY 1, 1998, title 8, chapter 2, articles 6 and 7 ... are
        # transferred and renumbered", 1997 2nd s.s. ch. 4 sec. 44, is this act's: kept, on that day)
        restated = bool(_AMENDS_SESSION_LAW.match(strip_unit_prefix(u.text)[0][:400])) and not _restated_from(u)
        pairs = list(
            {
                (c.section, c.new_number): c
                for c in ([] if restated else renumber_pairs(u) + renumber_sentences(u))
                if c.section not in have
            }.values()
        )
        paired = {c.section for c in pairs}  # a table's pair replaces a renumber read without its new number, or a mention
        # the pair keeps the placement that renumber read ("for placement in title 13, chapter 38, article 15"), else the
        # unit's own one placement phrase
        placed = {c.section: (c.scope_title, c.scope_chapter, c.scope_article) for c in unit_changes
                  if c.action == "renumber" and c.scope_title}  # fmt: skip
        phrases = {_scope(m.group(1)) for m in _PLACEMENT.finditer(repair_citation(strip_unit_prefix(u.text)[0])[:6000])}
        phrases.discard((None, None, None))
        one = next(iter(phrases)) if len(phrases) == 1 else None
        for c in pairs:
            # the more specific of the two (an OCR'd "chapter so encitled" leaves only the title)
            options = [w for w in (placed.get(c.section), one) if w]
            if c.scope_title is None and options:
                c.scope_title, c.scope_chapter, c.scope_article = max(options, key=lambda w: sum(x is not None for x in w))
        unit_changes = [
            c for c in unit_changes if not (c.action in ("renumber", "mention") and not c.new_number and c.section in paired)
        ] + pairs
        if len({c.section for c in unit_changes if c.action == "renumber" and c.new_number}) >= 3:
            # a unit that pairs its numbers ("13-1454 as 13-3924") proves its range: a renumber left without a new
            # number is a misread end of it ("13-1442 through 13-1484" for 1454, 1977 ch. 142)
            unit_changes = [
                c for c in unit_changes if not (c.action == "renumber" and not c.new_number and c.confidence == "low")
            ]
        changes.extend(unit_changes)
    # a title also cites the number a section was renumbered to; a heading only the prefixed form reads does not take a
    # title number from the pairing below (1977 ch. 142: sec. 59's 13-1003 left sec. 72's 13-1803 to pair with 13-1863)
    cited = {c.section for c in changes if c.section and not c.printed} | {c.new_number for c in changes if c.new_number}
    printed = {c.section for c in changes if c.section and c.printed}
    unmatched = [s for s in title_citations(heading) if s not in cited]
    title_set = set(title_citations(heading))
    by_unit = {u.number: u for u in units}
    emb = _embedded_changes(units) if unmatched else []
    for s in sorted(title_set - set(unmatched)):  # a title number met only as a renumber target still has a heading witness
        if not any(c.section == s for c in changes if c.action != "renumber"):
            _heading_witness(s, changes, title_set, by_unit)
    for s in unmatched:
        if not any(c.section == s for c in changes) and _heading_witness(s, changes, title_set, by_unit):
            cited.add(s)
            continue
        if ex := [c for c in emb if c.section == s]:
            changes.extend(ex)
            cited.add(s)
            continue
        if (
            len(
                [
                    v
                    for v in _letter_variants(s)
                    if v
                    in {
                        c.section
                        for c in changes
                        if c.confidence == "high" and c.action in ("amend", "add", "repeal", "renumber")
                    }
                ]
            )
            == 1
        ):
            cited.add(s)  # "36-15f" in the title is the 36-151 the act changes
            continue
        candidates = [
            c
            for c in changes + emb
            if c.section
            and c.section not in title_set
            and c.action in ("amend", "repeal", "add")
            and COMMA_HEADING not in (c.basis or "")
            and BARE_HEADING not in (c.basis or "")
            and not c.printed
            and (
                _ocr_near(c.section, s)
                or (not _SECTION_FULL.match(c.section) and re.sub(r"\D", "", c.section) == re.sub(r"\D", "", s))
            )
        ]
        if len(candidates) == 1:
            c = candidates[0]
            if c not in changes:
                changes.append(c)
            c.basis = f"{c.basis + '; ' if c.basis else ''}number read as {c.section} in the body, {s} in the title"
            c.section, c.confidence = s, "low"
            cited.add(s)
        elif s in printed:
            cited.add(s)  # no body number pairs with it: the heading that prints it is the title's
        elif wit := _spaced_witness(units, s):
            changes.append(wit)
            cited.add(s)
        else:
            changes.append(Change("", "mention", section=s, confidence="low", basis="cited in the act's title only"))
    for c in changes:
        if c.section and not _SECTION_FULL.match(c.section) and c.action != "mention" and c.target_kind not in _OLD_CODES:
            # the action is kept in the note: the index may repair the number against the compilations
            c.basis = f"{c.basis + '; ' if c.basis else ''}number {c.section} is not a valid section number (read as {c.action})"
            c.action, c.section, c.confidence = "mention", None, "low"
    # an act whose sections were lost ("Section J." for "Section 1.") is all heading text, the approval line with it
    year = general_effective_date.year if general_effective_date else None
    signed = parse_signed(units, year) or parse_signed([Unit(number="", kind="", text=chapter_text)], year)
    signed_source = "ocr" if signed else None
    if not signed and signed_reading:
        signed, signed_source = signed_reading, "read by glm-ocr+deepseek-ocr-2"
    over_veto = parse_over_veto(units[-1].text, year) if units else None
    if over_veto:
        # the approval line read is the veto's ("Disapproved by the Governor—March 17, 1949"): no signing; an emergency
        # measure takes effect when the veto is overridden
        signed = signed_source = None
    effective = parse_effective(
        units, general_effective_date, over_veto.overridden if over_veto else signed, changes, chapter_text
    )
    for u in units:
        if m := _restated_from(u):
            for c in changes:
                if c.act_section == u.number and c.action == "renumber":
                    c.eff_kind, c.eff_date, c.eff_clause, c.eff_uncertain = (
                        "stated",
                        effective_day(m.group(1)),
                        m.group(0),
                        False,
                    )
    # the repeals a restated session-law section states, read after the act's dates so neither moves the other (2001
    # ch. 370's retroactivity clause names the sections its restated delayed repeal does)
    for u in units:
        changes += _restated_repeals(u, [c for c in changes if c.act_section == u.number])
    unsigned = bool(units and _UNSIGNED.search(units[-1].text[-1500:]))
    return ParsedAct(
        heading=heading,
        units=units,
        changes=changes,
        effective=effective,
        signed=signed,
        unsigned=unsigned,
        signed_source=signed_source,
        over_veto=over_veto,
    )


# --- second readings ---------------------------------------------------------


def _reading_unit(text: str, number: str, ocr: str) -> str | None:
    """A unit's opening from a page reading: the "Sec. N." passage, up to the next section heading (the quoted
    "13-105. Definitions") or the next unit, that matches the OCR's text of the unit. A page can hold the end of one
    act and the start of the next, each with its own "Section 1."."""
    best, best_ratio = None, 0.0
    ocr_head = re.sub(r"\s+", " ", ocr).lower()[:150]
    for m in re.finditer(rf"(?m)^\W{{0,3}}(?:Sec\.?|Section)\s*{re.escape(number)}\.\s", text):
        rest = text[m.start() : m.start() + 1500]
        stop = re.search(
            r"(?m)^\W{0,3}(?:\d{1,2}-\d{1,5}[A-Za-z]?\d*(?:\.\d{1,3})*\.\s+[A-Z]|(?:Sec\.?|Section)\s*\d+\.\s)",
            rest[m.end() - m.start() :],
        )
        body = rest[: m.end() - m.start() + stop.start()] if stop else rest
        head = re.sub(r"\s+", " ", body).lower()[:150]
        ratio = difflib.SequenceMatcher(None, head, ocr_head, autojunk=False).ratio()
        if ratio > best_ratio:
            best, best_ratio = body, ratio
    return best if best_ratio >= 0.6 else None


def reread_changes(unit: Unit, node: str, *, root: Path | None = None) -> list[Change] | None:
    """The changes of a unit the OCR left unreadable, from the vision-model readings of its pages, used only when two
    readers give the same changes (``azlex_tools.ocr.vlm``: a reading is checked, never trusted alone)."""
    from azlex_tools.ocr import vlm

    per_reader: dict[str, set[tuple]] = {}
    found: dict[str, list[Change]] = {}
    for page in dict.fromkeys(unit.pages[:2]):
        for (reader, part), (_, text) in vlm.readings(node, page, **({"root": root} if root else {})).items():
            if part is not None or reader in per_reader:
                continue
            body = _reading_unit(text, unit.number, unit.text)
            if not body:
                continue
            u = Unit(number=unit.number, text=body, path=unit.path, pages=unit.pages)
            classify_unit(u)
            got = [c for c in parse_unit_changes(u) if c.confidence == "high" and c.section]
            if got:
                per_reader[reader] = {(c.action, c.section, c.new_number) for c in got}
                found[reader] = got
    agreeing = [r for r in per_reader if per_reader[r] == next(iter(per_reader.values()))]
    if len(per_reader) < 2 or len(agreeing) != len(per_reader):
        return None
    # what survives in the OCR must agree: the verb ("is s amended to > read"), and the title number where one is legible
    ocr = unit.text[:500]
    titles = set(re.findall(r"\b(?:Sections?|Title)\s+(\d{1,2})\s?[-.]", ocr))
    verbs = {"amend": r"amend", "repeal": r"repeal", "add": r"add|amend", "renumber": r"renumber|transfer"}
    for c in found[agreeing[0]]:
        if not re.search(verbs.get(c.action, r"$^"), ocr, re.I) or (titles and cast(str, c.section).split("-")[0] not in titles):
            return None
    readers = "+".join(sorted(per_reader))
    return [replace(c, act_section=unit.number, basis=f"read by {readers}") for c in found[agreeing[0]]]


def with_rereads(parsed: ParsedAct, node: str | None, *, root: Path | None = None) -> ParsedAct:
    """Units whose citation the OCR left unread (only low-confidence or no changes) with the changes two vision-model
    readings of the page agree on."""
    if not node:
        return parsed
    by_unit: dict[str, list[Change]] = {}
    for c in parsed.changes:
        by_unit.setdefault(c.act_section, []).append(c)
    changes = list(parsed.changes)
    for u in parsed.units:
        mine = by_unit.get(u.number, [])
        # read when it has a high change of a section, or only scope changes ("adding chapter 4"); a high scope change
        # beside low section changes is a misread number's ("adding section 138-1417" taken for a chapter, 1993 ch. 33)
        sectioned = any(c.section for c in mine)
        if (
            not u.number
            or not u.pages
            or any(
                c.confidence == "high"
                and (c.section or not sectioned)
                and _HEADING_WITNESS not in (c.basis or "")
                and _EMBEDDED not in (c.basis or "")
                and _RANGE_HEADINGS not in (c.basis or "")
                for c in mine
            )
        ):
            continue
        if u.kind not in ("amendment", "repeal", "delayed_repeal", "renumber", "other", "unclassified"):
            continue
        got = reread_changes(u, node, root=root)
        if got:  # a sentence found deeper in the unit's text stays beside the readings of its opening one
            changes = [
                c
                for c in changes
                if c.act_section != u.number or (_EMBEDDED in (c.basis or "") and c.section not in {g.section for g in got})
            ] + got
    # a title's number the readings found in a unit is no longer cited in the title only (1962 ch. 116, 10-211)
    found = {c.section for c in changes if c.section and c.act_section}
    changes = [c for c in changes if not (c.basis == "cited in the act's title only" and c.section in found)]
    return replace(parsed, changes=changes)


def reading_title(node: str, page: int, chapter: str, root: Path | None = None) -> str | None:
    """An act's title from the vision-model readings of its heading page, when the OCR lost it: each reader's text
    from this act's "CHAPTER N" heading on, read as a heading; used only when both readers give a title and the two
    agree (difflib ratio of 0.9 or more, letters and digits only). The GLM-OCR reading's wording is returned."""
    from azlex_tools.ocr import vlm

    base = Path(root or vlm.VLM_ROOT) / str(node)
    titles = []
    for reader in ("glm-ocr", "deepseek-ocr-2"):
        f = base / f"p{int(page):04d}.{reader}.md"
        if not f.exists():
            return None
        text = vlm.plain(frontmatter.read(f)[1])
        at = re.search(rf"\bCHAPTER\s+{re.escape(str(chapter))}\b", text, re.I)
        if not at:
            return None
        titles.append(parse_heading(text[at.start() : at.start() + 4000]).title_text)
    key = lambda t: re.sub(r"[^A-Z0-9]", "", t.upper())
    if not all(titles) or difflib.SequenceMatcher(None, key(titles[0]), key(titles[1]), autojunk=False).ratio() < 0.9:
        return None
    return re.sub(r"^\(?(?:SENATE|HOUSE)\s+BILL\s+(?:No\.?\s*)?\d+\)?\s*", "", titles[0], flags=re.I)  # the bill line run in


def reading_bill(node: str, page: int, chapter: str, root: Path | None = None) -> str | None:
    """An act's bill from the vision-model readings of its heading page, which the index takes over the OCR's when it
    differs or is lost: too garbled ("(4. B., 161)", Laws 1933 ch. 69), or digits misread ("(HOUSE BILL NO, 33)" for
    ch. 43, which both readers give as No. 32):
    each reader's text from this act's "CHAPTER N" heading on, read as a heading by the strict patterns only; the bill
    both readers give."""
    from azlex_tools.ocr import vlm

    base = Path(root or vlm.VLM_ROOT) / str(node)
    bills = []
    for reader in ("glm-ocr", "deepseek-ocr-2"):
        f = base / f"p{int(page):04d}.{reader}.md"
        if not f.exists():
            return None
        text = vlm.plain(frontmatter.read(f)[1])
        at = re.search(rf"\bCHAPTER\s+(?:NO\W?\s*)?{re.escape(str(chapter))}\b", text, re.I)
        if not at:
            return None
        h = parse_heading(text[at.start() : at.start() + 600])
        bills.append(None if h.bill_loose else h.bill)
    return bills[0] if bills[0] and bills[0] == bills[1] else None


def reading_signed(
    node: str, page: int, chapter: str, year: int | None, root: Path | None = None, own_heading: bool = False
) -> dt.date | None:
    """An act's approval date from the vision-model readings of its last page, when the OCR lost it: each reader's
    text from its own heading ("CHAPTER N", when on the page) up to the next act's ("CHAPTER N+1"), read as the
    act's closing; the date both readers give. ``own_heading``: the page is the act's first, so the act before may
    close on it too, and a reader that does not show this act's heading gives no date."""
    from azlex_tools.ocr import vlm

    base = Path(root or vlm.VLM_ROOT) / str(node)
    dates = []
    for reader in ("glm-ocr", "deepseek-ocr-2"):
        f = base / f"p{int(page):04d}.{reader}.md"
        if not f.exists():
            return None
        text = vlm.plain(frontmatter.read(f)[1])
        if str(chapter).isdigit():
            if nxt := re.search(rf"\bCHAPTER\s+{int(chapter) + 1}\b", text, re.I):
                text = text[: nxt.start()]
            if own := re.search(rf"\bCHAPTER\s+{int(chapter)}\b", text, re.I):
                text = text[own.end() :]  # a short act's page also closes the act before it
            elif own_heading:
                return None
        dates.append(parse_signed([Unit(number="", kind="", text=text)], year))
    return dates[0] if dates[0] and dates[0] == dates[1] else None


_LEGIBLE_DAY = re.compile(r"\b([A-Z][a-z]+)\.?\s+(\d{1,2})\b")


# the misread digits two agreeing readers may correct in an effective clause's list of act sections: Tesseract's 5 for
# 6 in "sections 2, 3, 5 and 7" (1977 ch. 174; the page prints 6), and the pairs _CONFUSABLE_DIGITS already holds
_SECTION_DIGIT_PAIRS = {frozenset(p) for p in [("5", "6"), ("3", "8"), ("1", "7"), ("0", "8")]}


def _digit_overrule(ocr: str, reads: list[str]) -> tuple[str, str] | None:
    """(the OCR's act section, the readers') where two readers' clauses are the same (spaces and punctuation aside) and
    differ from the OCR's only in one act section of its list, one digit apart by a listed confusion
    (``_SECTION_DIGIT_PAIRS``); else None."""
    # the sentence alone: a reading's margin numbers can trail it ("... December 31, 1978. 5 6 7 8 9")
    key = lambda t: re.sub(r"[\W_]+", "", re.split(r"(?<=\.)\s+", t.strip(), maxsplit=1)[0]).lower()
    if len(reads) < 2 or len({key(r) for r in reads}) != 1:
        return None
    o, r = _act_section_numbers(ocr), _act_section_numbers(reads[0])
    if len(o) != len(r) or not o:
        return None
    diff = [(a, b) for a, b in zip(o, r) if a != b]
    if len(diff) != 1 or len(diff[0][0]) != len(diff[0][1]):
        return None
    digits = [(x, y) for x, y in zip(*diff[0]) if x != y]
    if len(digits) != 1 or frozenset(digits[0]) not in _SECTION_DIGIT_PAIRS:
        return None
    swapped = re.sub(rf"\b{diff[0][0]}\b", diff[0][1], ocr, count=1)
    return diff[0] if _legible_agrees(swapped, reads[0]) else None


def _legible_agrees(ocr: str, read: str) -> bool:
    """What the OCR's clause still shows agrees with a reader's: the same act sections and A.R.S. sections where the OCR
    names any, and the same month and day where the OCR prints a month's name with a day ("duly 1", "Decembes 31" and
    "October i" show none)."""
    for names in (_act_section_numbers, lambda t: sections_in(repair_citation(t))):
        if (o := set(names(ocr))) and o != set(names(read)):
            return False
    o = next(((m.group(1).lower(), m.group(2)) for m in _LEGIBLE_DAY.finditer(ocr) if m.group(1).lower() in _MONTHS), None)
    r = next(((m.group(1).lower(), m.group(2)) for m in _LEGIBLE_DAY.finditer(read) if m.group(1).lower() in _MONTHS), None)
    return o is None or o == r


def effective_rereads(
    parsed: ParsedAct,
    units: list[Unit],
    node: str | None,
    general_effective_date: dt.date | None,
    chapter_text: str = "",
    *,
    root: Path | None = None,
) -> ParsedAct:
    """Rows, or the act, that an effective-date clause leaves stated with no date because the OCR mangled the date
    ("October 1, 976", "duly 1, 1977", "June 30," with the year lost), or a Retroactivity clause leaves retroactive with
    no date ("retroactively effective to LAly 1, 1988"), dated from the vision-model readings of the
    clause's page: each reader's "Sec. N." passage (``_reading_unit``, as for the change rereads) is parsed in the
    unit's place by the ordinary effective-date code, and a date is taken only where both readers give the same kind
    and date and the OCR's clause agrees in what is legible (``_legible_agrees``). The clause becomes the GLM-OCR
    reading's sentence, and the row's basis says the date was read by the two."""
    from azlex_tools.ocr import vlm

    # a retroactive row's date too ("Sections 2, 3 and 4 of this act are retroactively effective to LAly 1, 1988")
    undated = [i for i, c in enumerate(parsed.changes) if c.eff_kind in ("stated", "retroactive") and c.eff_date is None]
    act_undated = parsed.effective.kind == "stated" and parsed.effective.date is None
    if not node or not (undated or act_undated):
        return parsed
    when = parsed.over_veto.overridden if parsed.over_veto else parsed.signed
    flat = lambda t: re.sub(r"\s+", " ", t or "").strip()
    clauses = {flat(parsed.changes[i].eff_clause)[:60] for i in undated} | (
        {flat(parsed.effective.clause)[:60]} if act_undated else set()
    )
    changes, effective = list(parsed.changes), parsed.effective
    for u in units:
        if (
            u.kind not in ("effective_date", "retroactivity")
            or not u.number
            or not u.pages
            or not any(c and c in flat(u.text) for c in clauses)
        ):
            continue
        # the rows this clause left undated, read again from no date (a range's rows already dated are kept by the
        # clause code: "sections 1 through 15 of this act", 1985 ch. 304)
        here = {i for i in undated if (cl := flat(parsed.changes[i].eff_clause)[:60]) and cl in flat(u.text)}
        per_reader: dict[str, tuple[list[Change], ActEffective]] = {}
        for page in dict.fromkeys(u.pages):
            for (reader, part), (_, text) in vlm.readings(node, page, **({"root": root} if root else {})).items():
                # a reading's margin line numbers ("3 Sec. 10. Effective date") and the grounding labels plain() leaves
                text = re.sub(r"(?m)^(?:text|sub_title|title)\s*$|^\d{1,2}[ \t]+(?=\S)", "", text)
                # a reading run into one paragraph: each "Sec. N." heading on a line of its own (1988 ch. 6, p. 71)
                text = re.sub(r"[ \t]+(?=Sec\.\s*\d{1,3}\.\s+[A-Z])", "\n", text)
                if part is not None or reader in per_reader or not (body := _reading_unit(text, u.number, u.text)):
                    continue
                mine = classify_unit(Unit(number=u.number, text=body, path=u.path, pages=u.pages))
                probe = [
                    replace(c, eff_kind=None, eff_date=None, eff_clause=None, eff_uncertain=False) if i in here else replace(c)
                    for i, c in enumerate(parsed.changes)
                ]
                eff = parse_effective([mine if x is u else x for x in units], general_effective_date, when, probe, chapter_text)
                per_reader[reader] = (probe, eff)
        if len(per_reader) < 2:
            continue
        readers = "+".join(sorted(per_reader))
        (first, e1), *rest = [per_reader[r] for r in sorted(per_reader, reverse=True)]  # glm-ocr's wording first
        # one act section the OCR misread in the clause's list, which the two readers agree on: the rows of both numbers
        # take what the readers' clause gives them (1977 ch. 174: sec. 6's changes its date, sec. 5's the act's)
        ocr_clause = next((changes[i].eff_clause or "" for i in sorted(here)), "")
        overrule = None
        if here and not _legible_agrees(ocr_clause, first[min(here)].eff_clause or ""):
            reads = [next((p[i].eff_clause for i in sorted(here) if p[i].eff_clause), "") or "" for p, _ in per_reader.values()]
            overrule = _digit_overrule(ocr_clause, reads)
        if overrule:
            for i, c in enumerate(changes):
                got = {(p[i].eff_kind, p[i].eff_date) for p, _ in per_reader.values()}
                p = first[i]
                if len(got) != 1 or not (c.act_section in overrule or (i in here and p.eff_date is not None)):
                    continue
                note = (
                    f"effective clause read by {readers}, section {overrule[1]} over the OCR's {overrule[0]}"
                    if c.act_section in overrule
                    else f"effective date read by {readers}"
                )
                changes[i] = replace(
                    c,
                    eff_kind=p.eff_kind,
                    eff_date=p.eff_date,
                    eff_clause=p.eff_clause,
                    eff_uncertain=bool(p.eff_kind) and p.eff_date is None,
                    basis=f"{c.basis + '; ' if c.basis else ''}{note}",
                )
            continue
        for i in sorted(here):
            got = {(p[i].eff_kind, p[i].eff_date) for p, _ in per_reader.values()}
            c, p = changes[i], first[i]
            if len(got) == 1 and p.eff_date is not None and _legible_agrees(c.eff_clause or "", p.eff_clause or ""):
                changes[i] = replace(
                    c,
                    eff_kind=p.eff_kind,
                    eff_date=p.eff_date,
                    eff_clause=p.eff_clause,
                    eff_uncertain=p.eff_uncertain,
                    basis=f"{c.basis + '; ' if c.basis else ''}effective date read by {readers}",
                )
        if act_undated and e1.date is not None and all((e.kind, e.date) == (e1.kind, e1.date) for _, e in rest):
            if _legible_agrees(parsed.effective.clause or "", e1.clause or ""):
                effective = replace(e1, applies_from=parsed.effective.applies_from)
    return replace(parsed, changes=changes, effective=effective)


def parse_act_dir(act_dir: Path, general_effective_date: dt.date | None = None) -> ParsedAct:
    return _parse_act_dir(act_dir, general_effective_date)


def _parse_act_dir(act_dir: Path, general_effective_date: dt.date | None) -> ParsedAct:
    chapter_text, units = load_act(Path(act_dir))
    chapter = Path(act_dir) / "chapter.md"
    fm = frontmatter.read(chapter)[0] if chapter.exists() else {}
    node = fm.get("node_id")
    pages = [p for u in units for p in u.pages] or list(fm.get("pages") or [])
    year = general_effective_date.year if general_effective_date else None
    reading = reading_signed(node, max(pages), fm.get("chapter") or "", year) if node and pages else None
    if not reading and node and pages and max(pages) - 1 >= min(pages):
        # the next page's running head was split onto the act's last section ("State of Arizona / House of
        # Representatives", Laws 1976, ch. 11): the act closes on the page before
        reading = reading_signed(node, max(pages) - 1, fm.get("chapter") or "", year, own_heading=max(pages) - 1 == min(pages))
    parsed = parse_act(chapter_text, units, general_effective_date, signed_reading=reading)
    if not parsed.heading.title_text and node and fm.get("pages") and fm.get("chapter"):
        if title := reading_title(node, fm["pages"][0], fm["chapter"]):
            parsed.heading.title_text, parsed.heading.title_source = title, "read by glm-ocr+deepseek-ocr-2"
    read = with_rereads(parsed, node)
    had = {id(c) for c in parsed.changes}
    if new := [c for c in read.changes if id(c) not in had and c.eff_kind is None]:
        # a change the readings give was not there when the act's dates were worked out: the same clauses, read again
        # over the act's final rows, date it ("Sections 1 through 114 of this act are effective from and after June 30,
        # 1987" and a reread sec. 17, 1986 ch. 368)
        probe = [replace(c) for c in read.changes]
        when = read.over_veto.overridden if read.over_veto else read.signed
        parse_effective(units, general_effective_date, when, probe, chapter_text)
        dated = {id(c): p for c, p in zip(read.changes, probe)}
        for c in new:
            p = dated[id(c)]
            c.eff_kind, c.eff_date, c.eff_clause, c.eff_uncertain = p.eff_kind, p.eff_date, p.eff_clause, p.eff_uncertain
    return effective_rereads(read, units, node, general_effective_date, chapter_text)
