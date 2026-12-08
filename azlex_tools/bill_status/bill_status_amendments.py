"""The adopted amendments azleg.gov posted for each bill (``legtext/<NN>leg/<n><R|S>/adopted/``, 1997 on), as the
bill-text crawl saved them from Wayback (``data/research/legtext/files/<NN>leg_<n><R|S>/adopted/``): written beside each
session as ``adopted-amendments.md`` (one JSON object a line).

A file's name gives the chamber that adopted it (h, s), the bill (a number of 1000-1999 is a Senate bill, 2000-2999 a
House bill, or the measure named: "hcr2004"), and the committee ("govref", "APPROPRIATIONS") or, for a floor amendment,
its sponsor ("FloorHENDRIX"); "SE" marks a strike-everything amendment ("H.2568-SE-HHS.pdf"). The amendment's own
heading ("AMENDMENTS TO S.B. 1012") names the bill where it is legible, and wins. The text is kept whole; ``cites`` lists
the A.R.S. sections it names. A scan with no text layer (2025-26) is read by Tesseract, cached beside it
(``<file>.ocr.txt``), and its row says so (``text_from`` "ocr").

    uv run python -m azlex_tools.bill_status.bill_status_amendments data/research/legtext/files --root ars --write
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Iterable
from pathlib import Path
from typing import cast

from azlex_tools import frontmatter
from azlex_tools.bill_status import bill_texts
from azlex_tools.textkeys import fold

OUT_NAME = "adopted-amendments.md"  # adopted and proposed both, each with its status
_FILE = re.compile(
    r"^(?:(?P<ch>[hs])\.)?(?P<bill>(?:[hs]\.?\s?(?:c\.?\s?r|j\.?\s?r|c\.?\s?m|m|r|b)\.?\s?)?\d{4})[-_ ]?(?P<rest>.*?)"
    r"(?:\.docx?)?\.(?P<ext>html?|pdf)$",
    re.I,
)
# a memorial's too: "SENATE AMENDMENTS TO S.C.M. 1001" (filed "s.1001rul.scm.htm"), not SB1001
_HEAD = re.compile(r"AMENDMENTS?\s+TO\s+(H|S)\.?\s*(B|C\.?\s*R|J\.?\s*R|C\.?\s*M|J\.?\s*M|M|R)\.?\s*(\d{4})", re.I)
_CITE = re.compile(r"\b\d{1,2}[A-Z]?-\d{3,5}(?:\.\d{1,3})?\b")
# a memorial's is its "representing clause" (2023 HCM2003); a PDF's line numbers may fall between the words
_W = r"(?:\s+\d{1,2}\b)*\s+"
# "the" is sometimes left out: "Strike everything after enacting clause and insert:" (2009 S.1256NRIPD.pdf, 2000 HB2710)
_SE = re.compile(rf"strike{_W}everything{_W}after{_W}(?:the{_W})?(?:enacting|resolving|representing){_W}clause", re.I)


OCR_SUFFIX = ".ocr.txt"  # the Tesseract reading of a scan with no text layer, cached beside it


def cite_key(s: str) -> tuple:
    """A section's sort key: by number part by part ("9-101" before "9-1011", "13A-..." after "13-..."), then by the
    printed form, so "36-2201.01" and "36-2201.1" (both part 1) always fall in one order."""
    parts = tuple((int(m.group(1) or -1), m.group(2)) for x in re.split(r"[-.]", s) if (m := re.match(r"(\d*)(.*)", x)))
    return parts, s


def ocr_pdf(p: Path) -> str:
    """A scanned PDF's text by Tesseract, with the session-law scans' settings (``eng``, 300 dpi grey, psm 3), cached
    beside it (``<file>.ocr.txt``) so a rebuild reads the cache; "" where tesseract is not installed."""
    import shutil
    import subprocess
    import tempfile

    import pymupdf

    if not shutil.which("tesseract"):
        return ""
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        for i, page in enumerate(cast("Iterable[pymupdf.Page]", pymupdf.open(p))):
            img = Path(tmp) / f"p{i}.png"
            page.get_pixmap(dpi=300, colorspace=pymupdf.csGRAY).save(img)
            r = subprocess.run(["tesseract", str(img), "-", "--psm", "3", "-l", "eng"], capture_output=True, text=True)
            out.append(r.stdout)
    text = "\n\f".join(out)
    p.with_name(p.name + OCR_SUFFIX).write_text(text, encoding="utf-8")
    return text


def _text(p: Path) -> str:
    """The file's text: a scan's cached OCR where there is one, never read now (the fiscal notes' reader)."""
    return _read(p, ocr="cache")[0]


def _read(p: Path, ocr: str = "read") -> tuple[str, str | None]:
    """The file's text, and "ocr" where it is Tesseract's reading of a scan (a PDF with no text layer, 2025-26's
    committee amendments): the cache beside the file, else read now and cached (``ocr`` "read"); "cache" reads only
    a cache, "off" neither (a scan has no text)."""
    if p.suffix.lower() == ".pdf":
        import pymupdf

        try:
            text = "\n".join(cast(str, page.get_text()) for page in pymupdf.open(p))
        except Exception:  # noqa: BLE001 - a damaged capture is skipped, not fatal
            text, damaged = "", True
        else:
            damaged = False
        if len(text.strip()) >= 60:
            return text, None
        cache = p.with_name(p.name + OCR_SUFFIX)
        if ocr == "off":
            read = ""
        elif cache.exists():
            read = cache.read_text(encoding="utf-8")
        else:
            read = ocr_pdf(p) if ocr == "read" and not damaged else ""
        return (read, "ocr") if read.strip() else (text, None)
    return bill_texts.html_text(p.read_text(errors="replace")), None


_NAV = re.compile(r"\n?\s*Bills \|.*$", re.S)  # the A.L.I.S. site's footer ("Bills | Members | FloorCalendars ...")


def clean(text: str) -> str:
    text = _NAV.sub("", text)
    text = re.sub(r"Click here to return to the A\.L\.I\.S\. Home Page\.?", "", text)
    text = re.sub(r"[ -‏�]+", " ", text).replace("‑", "-")
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def bill_of(name_bill: str, text: str) -> str:
    """The bill: the heading's ("AMENDMENTS TO S.B. 1012"), else the file name's (1xxx Senate, 2xxx House)."""
    if m := _HEAD.search(text[:1500]):
        kind = re.sub(r"[\s.]", "", m.group(2)).upper()
        chamber, number = m.group(1).upper(), m.group(3)
        if (chamber == "S") != number.startswith("1"):
            # a heading that names a number no measure of that chamber has ("S.B. 2119" on the Senate's amendment to
            # H.B. 2119, "S.B. 2005" in the file "s.1005sm"): the file name's number where it gives one, and the
            # chamber that numbers it (the Senate's from 1001, the House's from 2001)
            name = re.sub(r"[\s.]", "", name_bill)
            number = name if name.isdigit() and len(name) == 4 else number
            chamber = "S" if number.startswith("1") else "H"
        return f"{chamber}{kind}{number}"
    b = re.sub(r"[\s.]", "", name_bill).upper()
    if b.isdigit():
        b = ("SB" if b.startswith("1") else "HB") + b
    return b


# the page title azleg.gov's HTML amendments carry (1997 on): "SCR1049 - 552R - H-Land, Agriculture & Rural Affairs -
# Strike Everything-Adopted", "SB1565 - 451R - S-Valadez Floor Amendment, reference to printed bill-Adopted"
_TITLE = re.compile(
    r"^(?P<bill>[A-Z]{2,3}\s?\d{4})\s*-\s*\w+\s*-\s*(?P<ch>[HS])\s*-\s*(?P<body>.*?)"
    r"(?P<se>\s*-\s*Strike\s+Everything)?\s*-\s*(?P<status>Adopted|Proposed)\s*$",
    re.I,
)


def page_title(p: Path) -> dict | None:
    """The parts of an HTML amendment's <title>: its bill, chamber, committee or floor amendment, whether it struck
    everything, and whether it was posted as adopted or proposed. None for a PDF or a title of another form (a
    conference amendment's is its file name)."""
    if p.suffix.lower() not in (".htm", ".html"):
        return None
    m = re.search(r"(?is)<title>(.*?)</title>", p.read_text(errors="replace")[:20000])
    if not m:
        return None
    raw = re.sub(r"\s+", " ", html.unescape(m[1])).strip()
    t = _TITLE.match(raw)
    if not t:
        return None
    body = t["body"].strip(" -")
    lead = re.match(r"(?i)strike\s+everything\s+amendment\s*-\s*", body)  # "Strike Everything Amendment - Education"
    return {"title": raw, "bill": re.sub(r"\s", "", t["bill"]).upper(), "chamber": {"H": "house", "S": "senate"}[t["ch"].upper()],
            "body": body[lead.end():] if lead else body, "strike_everything": bool(t["se"] or lead),
            "status": t["status"].lower()}  # fmt: skip


def title_mismatch(r: dict, t: dict, folder: str) -> list[str]:
    """What the title says otherwise than the file's name and heading did (reported, never overriding them). A file
    name's code is often not a committee's at all (a member's draft "LIVINGSTON2", a floor amendment's "KERR0449",
    debris "WPD"), so the committee is compared only where the name spells one out ("NATURAL RESOURCES ENERGY  WATER")
    or where the title and the name disagree on a floor amendment."""
    out = []
    if t["bill"] != r["bill"]:
        out.append(f"bill {t['bill']}")
    if r["chamber"] and t["chamber"] != r["chamber"]:
        out.append(f"chamber {t['chamber']}")
    if folder in ("adopted", "proposed") and t["status"] != folder:
        out.append(f"status {t['status']}")
    floor = re.match(r"(?i)\s*([A-Za-z' -]+?)\s+(?:floor|flr)\b", t["body"])
    code = re.sub(r"\d+$", "", r["committee"] or "").strip()
    if floor:
        surname = re.sub(r"[^a-z]", "", floor[1].split()[-1].lower())[:5]
        named = (r["floor_sponsor"] or code).lower().replace(" ", "")
        if " " in code.strip() or (r["floor_sponsor"] and surname and surname not in named):
            out.append(f"floor {t['body']}")
    elif " " in code and code != "CONFERENCE COMMITTEE":
        name = t["body"].upper().replace(",", "").replace("&", "")
        if code.replace(" ", "") != name.replace(" ", "") and not abbreviates(code, t["body"]):
            out.append(f"committee {t['body']}")
    elif r["floor_sponsor"] and folder == "adopted" and not r["committee"] and "floor" in r["file"].lower():
        out.append(f"committee {t['body']}")  # the name says a floor amendment, the title a committee's
    return out


# words after "floor" in a file's name that are not the sponsor's: "Floor Amendment P. Contreras", "FloorMARSHALLcorrected",
# "FloorBARTO_Merged", "farnsworth e no. 1"; a connective ends the name ("SCHAPIRA SUBSTITUTE TO ANDERSON")
_NOT_SPONSOR = {"floor", "flr", "amendment", "amendments", "amend", "substitute", "corrected", "revised", "merged",
                "updated", "summary", "number", "no"}  # fmt: skip
_GLUED = re.compile(r"(?i)(?<=[a-z]{3})(?:corrected|revised|merged)$")


def sponsor_of(words: str) -> str | None:
    """The sponsor's name in what follows "floor" in a file's name: its words of two letters or more, a two-word
    surname whole ("brophy mcgee2": Brophy Mcgee), an initial, a number and a word that is no name left out
    ("Amendment P. Contreras": Contreras; "MARSHALLcorrected": Marshall; "amendment2": None)."""
    out = []
    for w in re.findall(r"[A-Za-z'’-]+", words):
        if w.lower() in ("to", "and", "for"):
            break
        w = _GLUED.sub("", w).strip("'’-")
        if len(w) >= 2 and w.lower() not in _NOT_SPONSOR:
            out.append(w)
    return " ".join(out).title() or None


def read_file(p: Path, url: str | None = None, ocr: str = "read") -> dict | None:
    """One amendment's row, or None for a file of another name or with no text. ``ocr`` is ``_read``'s: the session's
    proposed amendments are read "off" (their scans, 2025-26, are not read; the adopted ones are)."""
    m = _FILE.match(p.name)
    if not m:
        return None
    raw, text_from = _read(p, ocr)
    text = clean(raw)
    if len(text) < 60:
        return None
    rest = m.group("rest").strip(" -_.")
    bill = bill_of(m.group("bill"), text)
    # a resolution's file names its kind after the number ("s.1002scr.gov.htm", "h.2004hcr.rul"): the kind is the
    # bill's, not the committee's ("SCR.GOV" was stored for GOV, "SCRHARTLEY" for a floor amendment by Hartley)
    # (only as the measure's own token, and only where the name gave the number alone: "scr1003crandell300" is
    # Crandell's, not "Andell"'s)
    if (kind := re.match(r"[HS](CR|JR|CM|JM|M|R)\d", bill)) and m.group("bill").isdigit():
        stripped = re.sub(rf"(?i)^(?:[hs]{kind[1]}[\s._-]*|{kind[1]}[\s._-]+)(?=[a-z])", "", rest)
        # after the code ("s.1001rul.scm.htm", "s.2003ges.hcm.htm"), or before the file's number ("s.1005scm1056fs")
        stripped = re.sub(rf"(?i)(?<=[a-z])[\s._-]+[hs]?{kind[1]}$", "", stripped)
        stripped = re.sub(rf"(?i)^[hs]{kind[1]}(?=\d+[a-z])", "", stripped)
        if stripped != rest:
            # what follows the kind: a committee's code with a stray dot ("g.ore", "a.ppr"), a sponsor's floor amendment
            # ("bundgaardfl"), or only the file's own extension ("wpd")
            rest = stripped.replace(".", "")
            if rest.lower() == "wpd":
                rest = ""
            elif re.fullmatch(r"(?i)[a-z'-]{3,}fl", rest):
                rest = "floor " + rest[:-2]
    # the file's own debris around a committee's code (1997-2002): an extension ("rul.wpd"), the file's number before
    # the code ("1005.app")
    # an extension ("rul.wpd", "x.wpm", "y.dot"), the file's number before the code with or without a dot ("1005.app",
    # "220canr"), dots inside a code ("gov.ref")
    cleaned = re.sub(r"(?i)\.(?:wpd|wpm|dot|docx?|txt|rtf)$", "", rest)
    cleaned = re.sub(r"^\d+\.?(?=[A-Za-z])", "", cleaned)
    numbered = cleaned != rest  # "1008.can", "amen.wpd": a code from a file name, never a sponsor's name
    cleaned = re.sub(r"(?i)^se\.(?=[a-z])", "SE-", cleaned)  # "SE.WM": a strike-everything of WM, not "SEWM"
    if re.fullmatch(r"[A-Za-z]+(?:\.[A-Za-z]+)+", cleaned):
        cleaned, numbered = cleaned.replace(".", ""), True
    rest = "" if re.fullmatch(r"\d+", cleaned) else cleaned  # a bare number names nothing
    title = page_title(p)
    se_from = [why for why, yes in (("file name", re.search(r"(?:^|[-_ ])SE\d*(?:[-_ ]|$)", rest, re.I)),
                                    ("text", _SE.search(text[:3000])), ("title", title and title["strike_everything"])) if yes]  # fmt: skip
    se = bool(se_from)
    numbered_se = bool(re.search(r"(?:^|[-_ ])SE\d+(?:[-_ ]|$)", rest, re.I))  # "SE2-": a member's, not "RUL-SE"
    rest = re.sub(r"(?:^|[-_ ])SE\d*(?=[-_ ]|$)", "", rest, flags=re.I).strip(" -_.")
    # a member's floor amendment: "bowersfl", "solomon#1", the name a numbered strike-everything carries ("se2-knaperek"),
    # a numbered floor amendment's ("F2-MESNARD", "P1-GOODALE"; 2012 HB2606's "Mesnard Floor Amendment", as the site lists it)
    if fp := re.fullmatch(r"(?i)(?:[fp]\d+|f[li])-([a-z'-]{3,})", rest):  # "FL-BIGGS", "FI-" its misread
        rest = "floor " + fp[1]
    if rest.upper() == "AM":  # "S.2606AM": "amendment" in the file's name, no committee (2012 HB2606's Senate CE amendment)
        rest = ""
    if fl := re.fullmatch(r"(?i)([a-z'-]{3,})(?:fl|#\d+)", rest):
        rest = "floor " + fl[1]
    elif numbered_se and re.fullmatch(r"(?i)[a-z'-]{3,}", rest):
        rest = "floor " + rest
    floor = re.match(r"(?i)floor\s*(.*)", rest) or (
        None if m.group("ch") or numbered else re.match(r"([A-Za-z'-]{3,})\d*$", rest)
    )  # a floor amendment named for its sponsor, the chamber not given
    sponsor = sponsor_of(floor.group(1)) if floor else None
    if floor and not sponsor and (words := floor_heading(text)):  # "h.hb2539 floor amendment2": "SINEMA FLOOR AMENDMENT"
        sponsor = " ".join(words).title()
    r = {
        "chamber": {"h": "house", "s": "senate"}.get((m.group("ch") or "").lower()),  # none on "1001nelson955.pdf"
        "bill": bill,
        # a committee's name in the file's name lost its "&" to the site ("h.2706health  human services.docx.htm",
        # "H.2098WAYS  MEANS.DOCX.htm"): the two spaces left are the "&"
        "committee": None if floor else (re.sub(r"(?<=\w)  (?=\w)", " & ", re.sub(r"(?i)_merged$", "", rest)).upper() or None),
        "_file_code": numbered,
        "floor_sponsor": sponsor,
        "strike_everything": se,
        "cites": sorted(set(_CITE.findall(text)), key=cite_key),
        "text": text,
        "file": p.name,
        "url": url,
    }
    if text_from:
        r["text_from"] = text_from  # Tesseract's reading of a scan: its words, names and cites may have slips
    if se_from:
        r["strike_everything_source"] = se_from[0]  # the file's name, else its text, else its title
    if title:
        r["title"] = title["title"]
        if bad := title_mismatch(r, title, p.parent.name.lower()):
            r["title_mismatch"] = bad
    return r


# the amendment's own heading of a floor amendment: "GUENTHER FLOOR AMENDMENT", "GRACE FLOOR AMENDMENT #1",
# "LANDRUM TAYLOR FLOOR AMENDMENT", "FARNSWORTH SUBSTITUTE FLOOR AMENDMENT"; the A.L.I.S. pages' title line
# (1997-2002) says it too: "SB1286 - 441R - S-Guenther Floor - reference to printed bill-Adopted"
_FLOOR_HEAD = re.compile(r"(?m)^[ \t]*([A-Z][A-Z'-]+(?: [A-Z][A-Z'-]+){0,2})[ \t]*\n?[ \t]*FLOOR[ \t]+AMENDMENT\b")
_ALIS_FLOOR = re.compile(r"\b[SH]-([A-Z][A-Za-z'-]+(?: [A-Z][A-Za-z'-]+)?) Floor\b")
_NOT_A_NAME = {"SUBSTITUTE", "CORRECTED", "REVISED", "AMENDED", "SENATE", "HOUSE", "PROPOSED", "THE", "TO"}
# the committee a proposed amendment's first lines name, between the legislature and the session: "Forty-ninth
# Legislature / Appropriations / Second Regular Session", the House's as a code ("GOV", "APPROP"); 2001-2003 on the
# legislature's line ("Forty-fifth Legislature ED"), where a floor amendment puts its sponsor ("Legislature Bee");
# a long name over two lines ("Fifty-third Legislature Health and Human / Services / Second Regular Session"); the
# House's 2005-06 split Appropriations as "Approp(P)" or "Approp / (P)" (its adopted copy: "COMMITTEE ON
# APPROPRIATIONS (P)"; the committees' pages: "Appropriations (B)"), "K-12 / Education", "O'Halleran"; 2002's session
# broken over two lines ("Legislature Health / Second Regular / Session")
_NAME_CHARS = r"[A-Za-z0-9,&.'’\- ]"
_HEADER_COMMITTEE = re.compile(
    rf"\bLegislature[ \t]*\n?[ \t]*([A-Za-z]{_NAME_CHARS}{{1,70}}?(?:[ \t]*\n[ \t]*[A-Za-z&]{_NAME_CHARS}{{1,40}}?)?"
    r"(?:[ \t]*\n?[ \t]*\([A-Z]\))?)[ \t]*\n"
    r"[ \t]*(?:First|Second|Third|Fourth|Fifth|Sixth|"
    r"Seventh|Eighth|Ninth|Tenth)[ \t]+(?:Regular|Special)\s+Session"
)


def floor_heading(text: str) -> list[str]:
    """The words of the member's name a floor amendment's own heading gives ("GUENTHER", "LANDRUM TAYLOR"), [] if its
    first lines name no floor amendment's sponsor."""
    head = text[:2000]
    m = _FLOOR_HEAD.search(head) or _ALIS_FLOOR.search(head)
    if not m:
        return []
    return [w for w in m.group(1).upper().split() if w not in _NOT_A_NAME]


# a floor amendment's heading with the member's name as the drafters print it, before the chamber's "AMENDMENTS TO":
# "GRAY L FLOOR AMENDMENT", "C. GRAY FLOOR AMENDMENT", "FARNSWORTH E SUBSTITUTE FLOOR AMENDMENT", "GABALDÓN FLOOR
# AMENDMENT", "JAMES P. WEIERS FLOOR AMENDMENT"; the House's floor amendment explanations (2015) name the member after
# the bill instead: "HOUSE FLOOR AMENDMENT EXPLANATION Bill Number: HB 2675 Olson"
_UC = "A-ZÀ-ÖØ-Þ"
_FLOOR_NAMED = re.compile(
    rf"((?:[{_UC}][{_UC}'’.-]*[ \t]*\n?[ \t]*){{0,4}}?[{_UC}][{_UC}'’.-]*)[ \t]*\n?[ \t]*(?:SUBSTITUTE\s+)?FLOOR\s+AMENDMENT\b"
)
_EXPLAINED_BY = re.compile(
    r"\bFLOOR\s+AMENDMENT\s+EXPLANATION\b.{0,200}?\bBill\s+Number:\s*[HS]\.?\s?[A-Z.]{1,5}\s?\d{4}\s+"
    r"((?:[A-Z]\.\s?)?[A-Z][A-Za-zÀ-ÿ'’-]+(?:\s[A-Z]\b\.?)?)"
    r"|\bBill\s+Number:\s*[HS]\.?\s?[A-Z.]{1,5}\s?\d{4}\s+((?:[A-Z]\.\s?)?[A-Z][A-Za-zÀ-ÿ'’-]+(?:\s[A-Z]\b\.?)?)"
    r"(?=.{0,200}?\bFLOOR\s+AMENDMENT\s+EXPLANATION\b)",
    re.S,
)
_NOT_NAME_WORDS = {"CORRECTED", "REVISED", "AMENDED", "SENATE", "HOUSE", "PROPOSED", "THE", "TO", "OF", "SECOND",
                   "FIRST", "THIRD", "REGULAR", "SPECIAL", "SESSION"}  # fmt: skip


def _sponsor_form(words: list[str]) -> str | None:
    """A heading's name as a floor sponsor is written: "Gray, L" (GRAY L, C. GRAY), "Weiers, J" (JAMES P. WEIERS),
    "Landrum Taylor", "Gabaldón", "Olson"."""
    words = [w for w in words if w.strip(".")]
    if not words:
        return None
    dotted = [i for i, w in enumerate(words) if re.fullmatch(r"[^\W\d_]\.", w)]
    if dotted and dotted[-1] < len(words) - 1:  # given names first: "C. GRAY", "JAMES P. WEIERS"
        return words[-1].strip(".").title() + ", " + words[0][0].upper()
    if len(words) > 1 and len(words[-1].strip(".")) <= 2:  # "GRAY L", "WEIERS JP", "FARNSWORTH E."
        return " ".join(words[:-1]).title() + ", " + words[-1].strip(".").upper()
    return " ".join(words).title()


def floor_sponsor_of(text: str) -> str | None:
    """The member a floor amendment's own heading names, as a floor sponsor is written ("Gray, L", "Olson"), where the
    first lines say FLOOR AMENDMENT before the chamber's "AMENDMENTS TO" and name no committee ("COMMITTEE ON ...");
    None otherwise (a committee's amendment, or a heading naming no member)."""
    head = text[:1500]
    if re.search(r"\bCOMMITTEE\s+ON\s+[A-Z]", head):
        return None
    to = re.search(r"\bAMENDMENTS?\s+TO\b", head)
    for m in _FLOOR_NAMED.finditer(head, 0, to.start() if to else len(head)):
        words = m.group(1).split()
        while words and words[0].strip("+").upper() in _NOT_NAME_WORDS | {""}:
            words.pop(0)
        if words and words[-1].upper() not in _NOT_NAME_WORDS and (who := _sponsor_form(words)):
            return who
    if e := _EXPLAINED_BY.search(head):
        return _sponsor_form((e.group(1) or e.group(2)).split())
    return None


def header_committee(text: str) -> str | None:
    """The committee a proposed amendment's first lines name ("Appropriations", "GOV"), None where they name none."""
    m = _HEADER_COMMITTEE.search(text[:400])
    if (
        not m
        or not m.group(1)[0].isupper()  # "trans", "g GOV": a stray line, not a committee's name
        or re.search(r"(?i)\b(?:session|legislature|rereferral|amendments?)\b", m.group(1))
    ):
        return None
    name = re.sub(r"\s*\(([A-Z])\)$", r" (\1)", m.group(1).strip())  # "Approp(P)", "Approp / (P)": "Approp (P)"
    return re.sub(r"\s+", " ", name).strip(" .,-")


_COMMITTEE_ON = re.compile(r"\bCOMMITTEE\s+ON\s+([A-Z][A-Z,&.' \t\n-]{2,90}?)\s*\n\s*(?:SENATE|HOUSE)\b")


def committee_name(text: str) -> str | None:
    """The committee's name as the amendment's heading prints it: the name in its first lines ("Natural Resources,
    Energy & Water"), else its "COMMITTEE ON ..." line as printed, in capitals; None for a code ("GOV") or none."""
    if (h := header_committee(text)) and re.search(r"[a-z]", h):
        return h
    if m := _COMMITTEE_ON.search(text[:1500]):
        return re.sub(r"\s+", " ", m.group(1)).strip(" .,")
    if m := _YOUR_COMMITTEE.search(text[:1500]):
        return re.sub(r"\s+", " ", m.group(1)).strip(" .,")
    return None


# a 1997 Rules committee report, with no "COMMITTEE ON ..." line: "Mr. Speaker: Your Committee on Rules reports that it
# has had under consideration SENATE BILL 1269" (43leg_1R h.1269am.htm)
_YOUR_COMMITTEE = re.compile(r"\bYour\s+Committee\s+on\s+([A-Z][A-Za-z,&' \t\n-]{2,60}?)\s+reports\b")
_COMMITTEE_ON_P = re.compile(r"\bCOMMITTEE\s+ON\s+([A-Z][A-Z,&.' \t\n-]{2,90}?)(?:[ \t]*\([A-Z]\))?[ \t]*\n\s*(?:SENATE|HOUSE)\b")


def committee_on(text: str) -> str | None:
    """The committee an amendment's "COMMITTEE ON ..." line names, its "(P)" left out ("COMMITTEE ON APPROPRIATIONS
    (P)": APPROPRIATIONS); None where there is none."""
    if m := _COMMITTEE_ON_P.search(text[:1500]):
        return re.sub(r"\s+", " ", m.group(1)).strip(" .,")
    if m := _YOUR_COMMITTEE.search(text[:1500]):
        return re.sub(r"\s+", " ", m.group(1)).strip(" .,").upper()
    return None


def code_letters(code: str) -> str:
    """A file name's code as letters only, a floor amendment's marks left out: "BE#1" BE, "FLRWN2" WN, "JKFL2" JK,
    "DOWNING FL" DOWNING, "KA (2)" KA."""
    c = re.sub(r"#\d+|\(\d+\)|\d+", "", code.upper())
    c = re.sub(r"^(?:FLOOR|FLR|FL)(?=[A-Z]{2})|(?:FLOOR|FLR|FL)$", "", c.strip())
    return re.sub(r"[^A-Z]", "", c)


def _in_order(letters: str, word: str) -> bool:
    it = iter(word)
    return all(ch in it for ch in letters)


def code_fits(letters: str, given: str, surname: str) -> bool:
    """Whether a file name's code could be the member's: the initials ("JK" John Kavanagh), or the surname's letters in
    order from its first ("GU" Guenther, "GN" Gnant, "SP" Spitzer), or the name's from its first ("CHC" Chad Campbell,
    "GRAYL" Gray, Linda)."""
    s = letters.lower()
    given = re.sub(r"[^a-z]", "", given.lower())
    surname = re.sub(r"[^a-z]", "", surname.lower())
    if len(s) < 2 or not surname:
        return False
    if given and s == given[0] + surname[0]:
        return True
    if s[0] == surname[0] and (_in_order(s[1:], surname[1:]) or _in_order(s[1:], surname[1:] + given)):
        return True
    return bool(given) and s[0] == given[0] and _in_order(s[1:], given[1:] + surname)


_NOT_A_WORD = {"and", "of", "on", "the", "house", "senate", "committee", "joint"}  # "House Ethics Committee" is not HC


def abbreviates(code: str, name: str) -> bool:
    """Whether a committee's code shortens its name: "APP" Appropriations, "PSHS" Public Safety and Human Services,
    "CED" Commerce and Economic Development, "APPROPS" Approps: the code is the starts of the name's words, in order,
    from the first word. A drafter's or chair's initials ("RP", "KC") do not ("RP" is not Retirement and Rural
    Development's: its P starts no word)."""
    c = re.sub(r"[^a-z]", "", code.lower())
    words = [w for w in re.findall(r"[a-z]+", name.lower()) if w not in _NOT_A_WORD]
    if not c or not words:
        return False
    if len(c) >= 3 and c[0] == words[0][0] and _in_order(c[1:], words[0][1:]):
        return True  # one word's letters: "APPROPS" Appropriations, "HLTH" Health

    def starts(rest: str, i: int) -> bool:
        if not rest:
            return True
        return any(
            words[j].startswith(rest[:k]) and starts(rest[k:], j + 1)
            for j in range(i, len(words) if i else 1)
            for k in range(min(len(rest), len(words[j])), 0, -1)
        )

    if starts(c, 0):
        return True
    if " " not in code.strip():
        return False
    # a code that spells the name out, its "and" too ("WAYS AND MEANS"); never an initial "and" ("CA" is not
    # Commerce and Agriculture's)
    words = [w for w in re.findall(r"[a-z]+", name.lower()) if w not in _NOT_A_WORD - {"and", "of", "on", "the"}]
    return bool(words) and starts(c, 0)


def surname_keys(name: str) -> set[str]:
    """A roster name's surname as a file name's code spells it, letters only: "Burns, Robert "Bob"" burns, "Kate
    Brophy McGee" mcgee, "O'Halleran, Tom" ohalleran and halleran, "Stahl Hamilton, Stephanie" stahlhamilton and
    hamilton."""
    n = re.sub(r"[\"“”][^\"“”]*[\"“”]|\([^)]*\)", " ", name).strip()
    n = re.sub(r"(?i),?\s+(?:Jr|Sr|II|III|IV)\.?$", "", n).strip(" ,")
    surname = n.split(",", 1)[0] if "," in n else (n.split() or [""])[-1]
    f = fold(surname)
    keys = {re.sub(r"[^a-z]", "", f)} | set(f.replace("-", " ").split()[-1:])
    return {k for k in keys if len(k) >= 3}


def _md_tables(path: Path) -> dict[str, list[str]]:
    """The first cells of a session file's tables under its "## Senate" and "## House" headings (members.md's names,
    committees.md's committees)."""
    out: dict[str, list[str]] = {"senate": [], "house": []}
    if not path.exists():
        return out
    chamber = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            chamber = "senate" if "Senate" in line else "house" if "House" in line else None
        elif chamber and line.startswith("| ") and not line.startswith("|---"):
            cell = line.strip("|").split("|")[0].strip()
            if cell and cell not in ("name", "committee"):
                out[chamber].append(cell)
    return out


def session_roster(session_dir: Path | None) -> dict[str, set[str]]:
    """Each chamber's members' surname keys, from the session's ``members.md``; a special session with no roster of its
    own takes the same year's, else the same legislature's (as the index's roster does). {} with none."""
    if session_dir is None:
        return {}
    dirs = [session_dir, *sorted(d for d in session_dir.parent.iterdir() if d.is_dir() and d != session_dir)]
    if leg := re.match(r"\d+\w\w-legislature", session_dir.name):
        dirs += sorted(session_dir.parent.parent.glob(f"*/{leg.group(0)}-*"), reverse=True)
    for d in dirs:
        names = _md_tables(d / "members.md")
        if any(names.values()):
            return {ch: {k for n in ns for k in surname_keys(n)} for ch, ns in names.items()}
    return {}


def member_code(code: str) -> tuple[str, str] | None:
    """A file name's code as a member's surname and initial: "PEARCE" (Pearce, ""), "PEARCE441", "BENNETT_2",
    "ALLEN S0306" (Allen, S), "FARNSWORTH E. (12)", "F1-CAMPBELL CH" (Campbell, CH), "DOWNING FL", "SE2-KNAPEREK",
    "F1-THORPE NUMBER 1", "BENNETTFLOOR", "BOLICK.1", "GOWAN SE.1", "SINEMA FLOOR AMENDMENT", "SCHAPIRA SUBSTITUTE TO ANDERSON"; None
    for a code of another shape ("APP", "RP1", "NATURAL RESOURCES ENERGY  WATER" checked by the caller against the
    roster)."""
    c = re.sub(r"(?i)^(?:F[LI]|[FP]\d+|SE\d*)[-_ ]+", "", code.strip().upper())
    c = re.sub(r"[-_ ]+(?:FLOOR|FLR|SUBSTITUTE)\b.*$", "", c)  # "SINEMA FLOOR AMENDMENT", "BORRELLI FLOOR AND ..."
    c = re.sub(r"(?<=[A-Z]{3})FLOOR$", "", c)  # "BENNETTFLOOR", "HATATHLIEFloor"
    for _ in range(3):  # the marks after the name, in any order: "GOWAN SE.1", "FARNSWORTH E. (12)", "THORPE NUMBER 1"
        c = re.sub(r"(?:[-_ .]*(?:#\d+|\(\d+\)|\d+|NUMBER))+$", "", c)
        c = re.sub(r"[-_ ]*(?:FL|[-_ ]SE)$", "", c)
    m = re.fullmatch(r"([A-Z][A-Z'’-]{2,})(?:[ _]([A-Z]{1,2})\.?)?", c)
    return (m.group(1), m.group(2) or "") if m else None


def member_named(code: str | None, roster: dict[str, set[str]], committee_names: Iterable[str], text: str = "") -> str | None:
    """The member's name a committee code is, as a floor sponsor is written ("Pearce", "Allen, S"): a code whose
    surname is a member's of the session (either chamber's), or the name the amendment's own floor-amendment heading
    gives ("NICHOLS FLOOR AMENDMENT": 2001's roster as read lacks Nichols and Bowers), and that shortens none of the
    session's committees; None otherwise."""
    if not code or code == "CONFERENCE COMMITTEE" or not (mc := member_code(code)):
        return None
    surname, initial = mc
    keys = set().union(*roster.values()) if roster else set()
    keys |= {k for w in floor_heading(text) for k in surname_keys(w)}
    if re.search(rf"(?i)\b{re.escape(surname)}\s+FLOOR\s+AMENDMENT\b", text[:2000]):  # "NICHOLS FLOOR / AMENDMENT"
        keys |= surname_keys(surname)
    if not (surname_keys(surname) & keys) or any(abbreviates(code, n) for n in committee_names):
        return None
    return surname.title() + (f", {initial}" if initial else "")


def _header_code(r: dict, h: str, rows: list[dict]) -> str:
    """The code a proposed draft's heading committee ("Approp (P)") takes: the code of the bill's own adopted
    amendments of that chamber that shortens it (HB2035's "APP"), else the session's commonest code of the chamber that
    does, else the name as the heading prints it."""
    same = [x for x in rows if x["chamber"] == r["chamber"] and x["committee"] and x["committee"] != "CONFERENCE COMMITTEE"]
    on_bill = [x["committee"] for x in same if x["bill"] == r["bill"] and x["status"] == "adopted"]
    for code in on_bill:
        code = re.sub(r"\d+$", "", code).strip()
        if abbreviates(code, h):
            return code
    counts: dict[str, int] = {}
    for x in same:
        code = re.sub(r"\d+$", "", x["committee"]).strip()
        if abbreviates(code, h):
            counts[code] = counts.get(code, 0) + 1
    return max(counts.items(), key=lambda kv: (kv[1], kv[0]))[0] if counts else h


def read_session(folder: Path, urls: dict[str, str], session_dir: Path | None = None) -> list[dict]:
    """The session's amendments: those posted as adopted, and those posted as proposed (offered; not every one was
    adopted, and an adopted one is often posted in both folders, so a proposed copy of an adopted file is left out).

    A committee code that is a member's surname (``session_dir``'s ``members.md``) is never kept as the committee: an
    adopted one is the member's floor amendment (the Senate's "s.1228waring.doc.htm", "Legislature Waring" in its
    heading), a proposed one the member's draft, which takes the committee its heading names ("Forty-seventh
    Legislature Approp(P)": APP), else is the member's (``floor_sponsor``, committee blank)."""
    out = []
    adopted_files: set[str] = set()
    file_codes: set[int] = set()
    # a conference committee's amendment (``ccamendments/``, from the Documents tabs: no crawl kept them) is adopted with
    # the conference report; its file's name gives the drafter's initials ("h.2703JK10"), not a committee
    for status, sub in (("adopted", "adopted"), ("adopted", "ccamendments"), ("proposed", "proposed")):
        d = folder / sub
        if not d.is_dir():
            continue
        for p in sorted(d.iterdir()):
            # the same file posted in both, whatever its extensions ("S.1429FLOORBENNETT1.DOCX.htm" proposed,
            # "S.1429FLOORBENNETT1.PDF" adopted)
            if status == "proposed" and _TWIN_EXT.sub("", p.name).lower() in adopted_files:
                continue
            if urls and str(p) not in urls:
                # a file a running crawl has saved but not yet recorded (the feed is written behind the files): read
                # at the next run, with its address, never without where it came from
                continue
            r = read_file(p, urls.get(str(p)), ocr="off" if status == "proposed" else "read")
            if not r:
                continue
            if r.pop("_file_code", False):
                file_codes.add(id(r))
            if sub == "ccamendments":
                r["committee"], r["floor_sponsor"] = "CONFERENCE COMMITTEE", None
            r["status"] = status
            out.append(r)
            if status == "adopted":
                adopted_files.add(_TWIN_EXT.sub("", p.name).lower())
    roster = session_roster(session_dir)
    names = [n for ns in _md_tables(session_dir / "committees.md").values() for n in ns] if session_dir else []
    member: dict[int, str] = {}  # each row whose committee code is a member's name: the name
    for r in out:
        if who := member_named(r["committee"], roster, names, r["text"]):
            member[id(r)] = who
    committees = {
        re.sub(r"\d+$", "", r["committee"]).strip()
        for r in out
        if r["status"] == "adopted" and r["committee"] and id(r) not in member
    }
    for r in out:
        if r["status"] == "proposed" and r["committee"] and id(r) not in member:
            # a name the session's adopted amendments never use as a committee is a member's ("DIAZ", "PAYNE2")
            code = re.sub(r"\d+$", "", r["committee"]).strip()
            if code not in committees and re.fullmatch(r"[A-Z'-]{3,}", code) and id(r) not in file_codes:
                member[id(r)] = code.title()
    for r in out:  # the member's, until the heading says otherwise
        if id(r) in member:
            r["committee"], r["floor_sponsor"] = None, member[id(r)]
    keys = set().union(*roster.values()) if roster else set()
    for r in out:
        if id(r) not in member:
            continue
        # the committee the heading names, where it names no floor amendment and no member: a proposed member's draft
        # ("Forty-seventh Legislature Approp(P)"), an adopted file named for a member that is a committee's
        # amendment (2005's H.2382-SE-PEARCE: "COMMITTEE ON APPROPRIATIONS (P)"); else the member's floor amendment
        h = header_committee(r["text"]) or committee_on(r["text"])
        floor = (
            re.search(r"(?i)floor|flr", r["file"])
            or floor_heading(r["text"])
            or re.search(r"\bFLOOR\s+AMENDMENT\b", r["text"][:800])
        )
        named = surname_keys(h or "") & (keys | surname_keys(member[id(r)].split(",")[0]))  # "Legislature Pearce"
        if h and not floor and not re.search(r"(?i)\bfloor\b|\bflr\b", h) and not named:
            r["committee"], r["floor_sponsor"] = _header_code(r, h, out), None
    for r in out:
        # a file name's code read as a sponsor ("s.2313fin#2.doc.htm", "H.SCR1042-SE2-JUD.pdf", "h.2404-se2-eut") where
        # the heading names the committee ("COMMITTEE ON FINANCE") and no floor amendment: the committee's, its code
        # the file's where that shortens the name, else the session's; so a proposed draft's first lines' committee
        # where the code shortens it and it is no member's name ("s.1151232gov#5": "Forty-sixth Legislature Government")
        if id(r) in member or not r["floor_sponsor"] or r["committee"]:
            continue
        code = r["floor_sponsor"].upper()
        if not (h := committee_on(r["text"])):
            h = header_committee(r["text"])
            if not h or not abbreviates(code, h) or surname_keys(h) & keys:
                continue
        if (
            re.search(r"(?i)floor|flr", r["file"])
            or floor_heading(r["text"])
            or re.search(r"\bFLOOR\s+AMENDMENT\b", r["text"][:800])
        ):
            continue
        r["committee"], r["floor_sponsor"] = code if abbreviates(code, h) else _header_code(r, h, out), None
    for r in out:
        # a committee's report whose file name carries no code ("h.1269am.htm", the 1997 House Rules reports: "Your
        # Committee on Rules reports that it has had under consideration SENATE BILL 1269"): the committee it names
        if not r["committee"] and not r["floor_sponsor"] and (m := _YOUR_COMMITTEE.search(r["text"][:1500])):
            r["committee"] = _header_code(r, re.sub(r"\s+", " ", m.group(1)).strip(" .,"), out)
    return merge_twins(out)


_TWIN_EXT = re.compile(r"(?:\.docx?)?\.(?:html?|pdf)$", re.I)


def merge_twins(rows: list[dict]) -> list[dict]:
    """One row for an amendment posted twice, as "<name>.DOCX.htm" and "<name>.pdf" (the same Word file): the HTML
    one, whose text has no line numbers, unless its text is much the shorter (a capture cut short); its flags and cites
    from both, so a strike-everything either reading shows is kept (2022 SCR1049's LARA amendment, round 90)."""
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        groups.setdefault((r.get("status"), _TWIN_EXT.sub("", r["file"]).lower()), []).append(r)
    out = []
    for group in groups.values():
        if len(group) == 1:
            out.append(group[0])
            continue
        pdfs = [r for r in group if r["file"].lower().endswith(".pdf")]
        htms = [r for r in group if not r["file"].lower().endswith(".pdf")]
        if not pdfs or not htms:
            out.extend(group)  # not twins: two files of one kind
            continue
        htm, pdf = max(htms, key=lambda r: len(r["text"])), max(pdfs, key=lambda r: len(r["text"]))
        keep, other = (htm, pdf) if len(htm["text"]) >= 0.6 * len(pdf["text"]) else (pdf, htm)
        keep = dict(keep)
        keep["strike_everything"] = bool(htm["strike_everything"] or pdf["strike_everything"])
        keep["cites"] = sorted(set(htm["cites"]) | set(pdf["cites"]), key=cite_key)
        keep["chamber"] = keep["chamber"] or other["chamber"]
        if not keep["committee"] and not keep["floor_sponsor"]:  # one or the other, never a committee and a sponsor
            keep["committee"], keep["floor_sponsor"] = other["committee"], other["floor_sponsor"]
        keep["twin_file"] = other["file"]
        out.append(keep)
        out.extend(r for r in group if r is not htm and r is not pdf)
    return out


def _urls(log: Path = bill_texts.LEGTEXT_LOG) -> dict[str, str]:
    # the conference committees' amendments were fetched from azleg.gov itself (no Wayback capture): their own address
    return bill_texts.wayback_urls(
        lambda line: ("/adopted/" in line or "/proposed/" in line or "/ccamendments/" in line) and '"wayback_url"' in line,
        log,
        live=True,
    )


def render(slug: str, year: int, rows: list[dict], folder: str) -> str:
    fm = {"kind": "adopted-amendments", "session": slug, "year": year, "version": 1,
          "source": f"azleg.gov's adopted amendments ({folder}, as the bill-text crawl saved them)",
          "amendments": len(rows), "adopted": sum(r.get("status") == "adopted" for r in rows),
          "bills": len({r["bill"] for r in rows}),
          "strike_everything": sum(r["strike_everything"] for r in rows)}  # fmt: skip
    out = [frontmatter.dump(fm), "",
           "The amendments azleg.gov posted as adopted for the session's bills (`azlex_tools.bill_status.bill_status_amendments`): "
           "the chamber, the committee or the floor amendment's sponsor, whether it struck everything after the "
           "enacting clause, the A.R.S. sections it names, and its text. One JSON object a line.", ""]  # fmt: skip
    for r in sorted(rows, key=lambda r: (r["bill"][:1], int(re.sub(r"\D", "", r["bill"]) or 0), r["chamber"] or "", r["file"])):
        out.append(json.dumps(r, ensure_ascii=False))
    return "\n".join(out) + "\n"


def load_session(path: Path) -> tuple[dict, list[dict]]:
    fm, body = frontmatter.read(path)
    return fm, [json.loads(line) for line in body.splitlines() if line.startswith("{")]


def main(argv: list[str] | None = None) -> int:
    return bill_texts.session_main(
        argv,
        __doc__,
        read_session=read_session,
        pass_session_dir=True,
        render=render,
        out_name=OUT_NAME,
        max_legislature=None,
        urls=_urls,
        describe=lambda rows: (
            f"{len(rows)} amendments on {len({r['bill'] for r in rows})} bills, "
            f"{sum(r['strike_everything'] for r in rows)} strike-everything"
        ),
    )


if __name__ == "__main__":
    raise SystemExit(main())
