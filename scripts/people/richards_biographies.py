"""Extract facts (never prose) from Richards' History of the Arizona State Legislature,
the Biographies volumes 19-20 (Arizona Legislative Council, 1982; Arizona Memory nodes below).

The volumes are in copyright. This script reads the PDFs in place (pdftotext, no writes to the
source drive) and writes only short facts and page numbers to
data/person_facts/richards_biographies.tsv, then links each biography to the persons table of
dist/azlex.sqlite in data/person_facts/richards_biographies_links.tsv.

Run:  uv run python -I scripts/people/richards_biographies.py [--pdf-dir DIR] [--scratch DIR]
"""

from __future__ import annotations

import argparse
import difflib
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

from azlex_tools import downloads

ROOT = Path(__file__).resolve().parents[2]
NODES = [
    "40792",
    "40686",
    "40797",
    "40819",
    "40676",
    "40773",
    "40749",
    "40843",
    "40796",
    "40826",
    "40809",
]
SOURCE = (
    "J. Morris Richards, History of the Arizona State Legislature, vols. 19-20 (Biographies I-II), "
    "Arizona Legislative Council, 1982; Arizona Memory Project nodes " + ", ".join(NODES)
)

COLUMNS = [
    "name",
    "born",
    "birthplace",
    "died",
    "death_place",
    "party",
    "counties",
    "service",
    "occupation",
    "node_id",
    "page",
]

HEADER = [
    f"# Source: {SOURCE}.",
    "# Facts and page numbers only: no sentences or prose from the biographies are kept here (the volumes are in copyright).",
    "# One row per biography, in the order of the volumes. Read by scripts/people/richards_biographies.py from the PDF text layers and a 300 dpi Tesseract reading (the text layer's field kept where both parse).",
    "# Columns (a blank means the entry does not state it, or the text layer was too garbled to read it):",
    "#   name        the name as headed, whitespace tidied",
    "#   born        YYYY-MM-DD, or YYYY-MM or YYYY when only that is printed",
    "#   birthplace  place name as printed (town, state or country)",
    "#   died        same formats as born",
    "#   death_place place name as printed",
    "#   party       Democratic, Republican, Populist, Progressive or Socialist, as the entry's opening states it",
    "#   counties    Arizona counties represented, ';'-separated",
    "#   service     chamber and legislature numbers as printed, e.g. 'House 1-2; Senate 5-7'; 'Leg' when the chamber is not given",
    "#   occupation  a short label from a fixed vocabulary, taken from the entry's opening",
    "#   node_id     Arizona Memory node of the volume",
    "#   page        page of the PDF file (1 = its cover), where the entry begins",
    "# Both readings have OCR errors (a digit read as another); values are as read and are not corrected.",
]

COUNTIES = [
    "Apache",
    "Cochise",
    "Coconino",
    "Gila",
    "Graham",
    "Greenlee",
    "La Paz",
    "Maricopa",
    "Mohave",
    "Navajo",
    "Pima",
    "Pinal",
    "Santa Cruz",
    "Yavapai",
    "Yuma",
]

MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]
PLACE_WORDS = ["of", "de", "la", "del", "el", "los", "las", "du", "on", "in", "near", "and"]
STATES = [
    "Alabama", "Arizona", "Arkansas", "California", "Colorado", "Connecticut", "Delaware", "Florida", "Georgia", "Idaho",
    "Illinois", "Indiana", "Iowa", "Kansas", "Kentucky", "Louisiana", "Maine", "Maryland", "Massachusetts", "Michigan",
    "Minnesota", "Mississippi", "Missouri", "Montana", "Nebraska", "Nevada", "New Hampshire", "New Jersey", "New Mexico",
    "New York", "North Carolina", "North Dakota", "Ohio", "Oklahoma", "Oregon", "Pennsylvania", "Rhode Island",
    "South Carolina", "South Dakota", "Tennessee", "Texas", "Utah", "Vermont", "Virginia", "Washington", "West Virginia",
    "Wisconsin", "Wyoming", "Mexico", "Canada", "England", "Ireland", "Scotland", "Germany", "Sonora",
]  # fmt: skip
MONTH_ALIASES = {"dune": "June", "duly": "July", "oanuary": "January", "oune": "June", "juno": "June"}

ORD_UNITS = {
    "first": 1,
    "second": 2,
    "third": 3,
    "fourth": 4,
    "fifth": 5,
    "sixth": 6,
    "seventh": 7,
    "eighth": 8,
    "ninth": 9,
}
ORD_SIMPLE = {
    "tenth": 10,
    "eleventh": 11,
    "twelfth": 12,
    "thirteenth": 13,
    "fourteenth": 14,
    "fifteenth": 15,
    "sixteenth": 16,
    "seventeenth": 17,
    "eighteenth": 18,
    "nineteenth": 19,
    "twentieth": 20,
    "thirtieth": 30,
}
_ord_alts = [f"twenty\\s*-?\\s*{u}" for u in ORD_UNITS] + [f"thirty\\s*-?\\s*{u}" for u in ORD_UNITS]
_ord_alts += list(ORD_SIMPLE) + list(ORD_UNITS)
ORD_RE = re.compile(
    r"\b(?=[A-Z])((?i:"
    + "|".join(_ord_alts)
    + r"))\b(?!\s+and\s+\w+\s+(?:Special|Regular|Extraordinary))(?!\s+(?:Special|Regular|Extraordinary|Called|Session|term|time|ballot|year|place|election))"
)


def ordinal_value(word: str) -> int:
    w = re.sub(r"[\s-]+", "-", word.lower())
    if w in ORD_SIMPLE:
        return ORD_SIMPLE[w]
    if w in ORD_UNITS:
        return ORD_UNITS[w]
    tens, unit = w.split("-")
    return (20 if tens == "twenty" else 30) + ORD_UNITS[unit]


OCCUPATIONS = [
    ("rancher", r"ranch(?:er|man)|stockm[ae]n|cattleman|cattle(?:\s+raiser)?|sheepman|stockraiser"),
    ("farmer", r"farm(?:er|ers)|agriculturist|orchardist|dairyman|cotton\s+grower|grower"),
    ("attorney", r"attorney|lawyer|law\s+practice|judge"),
    ("dentist", r"dentist"),
    ("veterinarian", r"veterinarian"),
    ("physician", r"physician|doctor|surgeon|osteopath|optometrist"),
    ("teacher", r"teacher|educator|professor|school\s+(?:superintendent|principal)|principal"),
    ("miner", r"miner\b|mining\s+(?:man|engineer|operator|company|executive)|mine\s+(?:owner|operator|manager)|prospector"),
    ("banker", r"banker|bank\s+(?:president|cashier|executive|manager)"),
    ("merchant", r"merchant|storekeeper|retailer|grocer|trader|trading\s+post|department\s+store"),
    ("businessman", r"businessman|business\s*man|business\s+executive|business\s+owner"),
    ("druggist", r"druggist|pharmacist"),
    ("contractor", r"contractor|builder"),
    ("newspaperman", r"newspaper(?:man|\s+publisher|\s+editor|\s+owner|\s+reporter)?|publisher|editor|journalist"),
    ("real estate", r"real\s+estate|realtor|developer"),
    ("insurance", r"insurance"),
    ("engineer", r"engineer"),
    ("railroad man", r"railroad(?:er|\s+man|\s+employee|\s+conductor)?|railway|locomotive|brakeman"),
    ("laborer", r"laborer|labor\s+leader|union\s+(?:official|organizer|leader)|machinist|carpenter|electrician|plumber|mechanic"),
    ("hotelman", r"hotel(?:man|\s+owner|\s+keeper)|innkeeper|restaurateur|restaurant"),
    ("clergyman", r"minister|clergyman|pastor|priest|preacher"),
    ("rancher", r"cowboy|cowman|livestock"),
    ("accountant", r"accountant|auditor|bookkeeper"),
    ("lumberman", r"lumber(?:man)?|sawmill"),
    ("housewife", r"housewife|homemaker"),
    ("trucker", r"trucker|trucking|freight"),
    ("manufacturer", r"manufactur"),
    ("official", r"county\s+(?:recorder|assessor|treasurer|clerk|sheriff)|sheriff|postmaster|city\s+(?:clerk|manager)"),
    ("dealer", r"dealer|automobile|garage|salesman"),
    ("clerk", r"clerk"),
]
OCC_RES = [(lab, re.compile(r"\b(?:" + pat + r")", re.I)) for lab, pat in OCCUPATIONS]

PARTIES = [
    ("Democratic", r"democrat(?:ic)?"),
    ("Republican", r"republican"),
    ("Populist", r"populist"),
    ("Progressive", r"progressive"),
    ("Socialist", r"socialist"),
]
PARTY_RES = [(p, re.compile(r"\b" + r, re.I)) for p, r in PARTIES]

HEADING_RE = re.compile(r"[A-Z\"][A-Z0-9 .,'\-()\"&]{4,70}")
SKIP_HEADINGS = {"BIOGRAPHIES", "INDEX", "CONTENTS OF THIS FILE"}


def parse_index(text: str) -> list[str]:
    """Names from a volume's own index ('Surname, Given, page') as 'GIVEN SURNAME', only those read cleanly."""
    pos = text.find("Index - Biographies")
    out = []
    if pos < 0:
        return out
    for line in text[pos:].split("\n"):
        for piece in re.split(r"\s{4,}", line.strip()):
            m = re.match(r"^(.+?),\s*(.*?),?\s*(\d{1,3})\.?$", piece.strip())
            if not m:
                continue
            surname, given = m.group(1).translate(str.maketrans("3", "J")), m.group(2).translate(str.maketrans("3", "J"))
            given = re.sub(r",?\s*\b(?:Jr|Sr)\.?$", "", given).strip(" ,")
            toks = (given + " " + surname).split()
            if all(re.fullmatch(r"[A-Za-z]{2,}|[A-Z]\.|\([^)]*\)|\([A-Z][a-z]+\)\.?", t.rstrip(",")) for t in toks) and toks:
                out.append(" ".join(t.rstrip(",") for t in toks).upper())
    return out


def repair_names(rows: list[dict[str, str]], index_names: list[str]) -> None:
    """Take the word breaks of the volume's index for names the text layer ran together or split."""
    by_letters: dict[str, list[str]] = {}
    for n in index_names:
        by_letters.setdefault(re.sub(r"[^A-Z]", "", re.sub(r"\([^)]*\)", "", n)), []).append(n)
    for r in rows:
        nm = r["name"]
        nm = re.sub(r"\b([A-Z]{3,})([A-Z])\.(?=\s|$)", r"\1 \2.", nm)  # KEITHS. BROWN -> KEITH S. BROWN
        letters = re.sub(r"[^A-Z]", "", re.sub(r"\([^)]*\)", "", re.sub(r",?\s*(?:JR|SR)\.?$", "", nm.upper())))
        cands = by_letters.get(letters, [])
        if len(cands) == 1 and surname_key(nm) != surname_key(cands[0]) and len(cands[0].split()) > len(nm.split()):
            nm = cands[0]
        r["name"] = nm


def pdf_text(pdf: Path) -> str:
    return subprocess.run(["pdftotext", "-layout", str(pdf), "-"], check=True, capture_output=True, text=True).stdout


def norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def tidy_name(s: str) -> str:
    s = norm_ws(s)
    if not s.isupper():  # body-derived mixed-case names: rejoin stray lowercase fragments
        s = re.sub(r"(?<=[A-Za-z]) (?!(?:de|la|del|van|von|y|el|dos|las|los)\b)(?=[a-z]{1,3}\b)", "", s)
        s = re.sub(r"\bJ r\b", "Jr", s)
    s = re.sub(r"\s+([.,])", r"\1", s)
    return s


def _opens_entry(heading: str, lines: list[str], li: int) -> bool:
    """True when the text right after this line opens with the name the line spells."""
    letters = re.sub(r"[^A-Za-z]", "", heading).upper()
    ahead = " ".join(x.strip() for x in lines[li + 1 : li + 8] if x.strip())
    return len(letters) >= 5 and bool(body_prefix_name(letters, ahead))


def split_entries(text: str) -> list[tuple[str, int, str]]:
    """Return (heading, pdf_page, body) for each biography in the volume text."""
    cut = text.find("Index - Biographies")
    if cut > 0:
        text = text[:cut]
    entries: list[tuple[str, int, list[str]]] = []
    page = 1
    lines = text.split("\n")
    for li, line in enumerate(lines):
        if "\f" in line:
            page += line.count("\f")
            line = line.replace("\f", "")
        s = line.strip()
        indent = len(line) - len(line.lstrip())
        t = s.translate(str.maketrans("310", "JIO"))
        t = re.sub(r"\b(Mc|Mac|Du|De|D')(?=[A-Z])", lambda m: m.group(1).upper(), t)
        if (
            indent >= 8
            and HEADING_RE.fullmatch(t)
            and not re.search(r"\d", t)
            and sum(c.isalpha() for c in t) >= 5
            and (" " in t or len(t) >= 8)
            and t not in SKIP_HEADINGS
            and "FICHE" not in t
        ):
            s = t
            entries.append((s, page, []))
        elif (
            indent >= 12
            and 5 <= len(s) <= 50
            and s.upper() not in SKIP_HEADINGS
            and not re.search(r"[0-9;:]", s)
            and _opens_entry(s, lines, li)
        ):
            entries.append((s.upper(), page, []))  # a heading the text layer set in lower case or mixed case
        elif entries:
            entries[-1][2].append(line)
    out = []
    for h, p, b in entries:
        body = "\n".join(b)
        # a heading with no space (ADOLPHBERKY) counts only if the entry opens with that name
        if " " not in h and not body_prefix_name(re.sub(r"[^A-Z]", "", h), body):
            continue
        out.append((h, p, body))
    return out


def clean_body(body: str) -> str:
    b = re.sub(r"-\s*\d+\s*-|-\s*(?:\d\s*)+-", " ", body)  # page marks like -6 5 4-
    b = re.sub(r"\bS\s+tate\b", "State", b)
    b = re.sub(
        r"\b([TSFEN]) (?=(?:wenty|hirty|ixth|eventh|econd|ifth|ourth|irst|ighth|inth|enth|leventh|welfth|hirteenth|ourteenth"
        r"|ifteenth|ixteenth|eventeenth|ighteenth|ineteenth|hird)\b)",
        r"\1",
        b,
    )
    b = re.sub(r"\bCou\s?nt\s?y\b", "County", b)
    for c in COUNTIES:
        if " " not in c:
            b = re.sub(r"\b" + r"\s?".join(c) + r"(?=\s+County)", c, b)
    b = re.sub(r"\bH e\b", "He", b)
    b = re.sub(r"\bS he\b", "She", b)
    b = re.sub(r"\b([SMF]) ?t ?\.", r"\1t.", b)
    b = re.sub(r"\b(St|Mt|Ft|Dr|Mr|Mrs|Jr|Sr)\.", "\\1\u0001", b)
    b = re.sub(r"\b(?:bom|bora|borne)\b", "born", b)
    return norm_ws(b)


def unspace(name: str) -> str:
    """Rejoin letter-spaced capitals around lone initials ('R A LPH A. L Y K E' -> 'RALPH A. LYKE')."""
    toks = name.split()
    if sum(1 for t in toks if len(t) <= 2 and not t.endswith(".")) < 1 or any(
        t in {"DE", "LA", "DEL", "DI", "VAN", "VON", "MC", "EL", "LOS", "LAS", "DOS", "Y", "ST", "JR", "SR", "J", "R"}
        for t in toks
    ):
        return name
    if not any(t.endswith(".") for t in toks):
        return name  # nothing marks a word boundary
    suffix = ""
    m = re.search(r",?\s*(J\s*R|S\s*R)\.?$", name)
    if m:
        suffix = ", " + m.group(1).replace(" ", "") + "."
        toks = name[: m.start()].split()
    out: list[str] = []
    group: list[str] = []

    def flush() -> None:
        if group:
            out.append("".join(group) if any(len(t) <= 2 for t in group) else " ".join(group))
            group.clear()

    for t in toks:
        if t.endswith(".") and len(t) <= 2:
            flush()
            out.append(t)
        else:
            group.append(t)
    flush()
    return " ".join(out) + suffix


def body_prefix_name(letters: str, body: str) -> str:
    """The words at the start of the entry whose letters spell the heading's letters, else ''."""
    bw = norm_ws(body).split(" ")
    for start in range(3):
        acc = ""
        for i in range(start, min(start + 8, len(bw))):
            acc += re.sub(r"[^A-Za-z]", "", bw[i]).upper()
            if acc == letters:
                return tidy_name(" ".join(bw[start : i + 1]).rstrip(","))
            if len(acc) > len(letters):
                break
    return ""


def name_for_heading(heading: str, body: str) -> str:
    words = heading.split()
    shorts = sum(1 for w in words if len(w) <= 2 and not w.endswith("."))
    if shorts >= 2 or len(words) == 1:
        letters = re.sub(r"[^A-Z]", "", heading)
        found = body_prefix_name(letters, body)
        if found:
            return found
        # middle names printed in the text only: take the opening name up to the first comma
        m = re.match(r"((?:[A-Z][\w.'()\"-]*\s+){1,6}[A-Z][\w'-]*)\s*[,]", norm_ws(body))
        if m and re.sub(r"[^A-Z]", "", m.group(1).upper())[-5:] == letters[-5:]:
            return tidy_name(m.group(1))
    return unspace(tidy_name(heading))


def parse_date(txt: str) -> str:
    """Parse the first date in txt: 'Month D, YYYY' / 'Month YYYY' / 'in YYYY' -> ISO or ''."""
    m = re.search(r"([A-Za-z]{3,9})\.?\s+(\d{1,2})\s*,?\s*(\d{4})\b", txt)
    if m:
        mon = month_of(m.group(1))
        if mon:
            return f"{m.group(3)}-{mon:02d}-{int(m.group(2)):02d}"
    m = re.search(r"\b([A-Z][a-z]{2,8})\s*,?\s+(\d{4})\b", txt)
    if m:
        mon = month_of(m.group(1))
        if mon:
            return f"{m.group(2)}-{mon:02d}"
    m = re.search(r"\b(?:in|of|on)\s+(1[789]\d\d|20\d\d)\b", txt)
    if m:
        return m.group(1)
    return ""


def month_of(tok: str) -> int:
    t = tok.lower()
    if t in MONTH_ALIASES:
        t = MONTH_ALIASES[t].lower()
    for i, m in enumerate(MONTHS, 1):
        if t == m.lower():
            return i
    close = difflib.get_close_matches(t, [m.lower() for m in MONTHS], n=1, cutoff=0.8)
    if close and len(t) >= 4:
        return [m.lower() for m in MONTHS].index(close[0]) + 1
    return 0


DATE_RE = r"(?:[A-Za-z]{3,9}\.?\s+\d{1,2}\s*,?\s*\d{4}|[A-Z][a-z]{2,8}\s*,?\s+\d{4}|\d{4})"


def clean_place(p: str) -> str:
    p = p.replace("\u0001", ".").strip(" ,.;")
    p = re.sub(r"\s+", " ", p)
    p = re.sub(r"^(?:the|a)\s+(?:town|city|village|community|farm|ranch)\s+of\s+", "", p, flags=re.I)
    p = re.sub(r"\s+(?:to|the|son|daughter|a|an)$", "", p, flags=re.I)
    p = re.sub(r"\s+\d.*$", "", p)
    p = re.sub(r"^.*\b(?:Hospital|Home|Hospice|Clinic|Center|Sanatorium)\s+(?:in|at)\s+", "", p)
    p = re.sub(r"\s+(?:at|on|where|after|when|and|which|but|during|following|from|while|since)\b.*$", "", p)
    p = re.sub(r",\s*(?:" + "|".join(MONTHS) + r")\b.*$", "", p)
    kept = []
    for part in p.split(","):
        part = part.strip()
        if not part or not (part[0].isupper() or part.lower().startswith("the ")):
            break
        kept.append(part)
    p = ", ".join(kept)
    p = re.sub(r"\s+,", ",", p)
    p = re.sub(r"\s+", " ", p)
    p = re.sub(r"\s+(?:about|to|of a|of the|state|inthe|in the|in northern|in southern|in)\b.*$", "", p)
    p = re.sub(r"\s+(?:" + "|".join(MONTHS) + r"|In|On|During)\b.*$", "", p)
    if re.search(r"\b(?:Hospital|Center|Clinic|Home|Sanatorium|Hospice)$", p):
        return ""
    p = re.sub(r"\b([A-Z]) (?=[a-z]{2,})", r"\1", p)
    for _ in range(3):
        p = re.sub(r"(?<=[A-Za-z]) (?!(?:" + "|".join(PLACE_WORDS) + r")\b)(?=[a-z]{1,8}\b)", "", p)
    p = re.sub(r"\s+,", ",", p)
    head, sep, tail = p.rpartition(",")
    if sep:
        compact = re.sub(r"[^a-z]", "", tail.lower())
        for st in STATES:
            if compact == re.sub(r"[^a-z]", "", st.lower()):
                p = fix_spaced(head) + ", " + st
                break
    p = p[:80].strip(" ,.;")
    if any(w[0].islower() and w not in PLACE_WORDS for w in re.findall(r"[A-Za-z']+", p)):
        return ""
    if re.fullmatch(r"\w+", p) and (month_of(p) or p in {"San", "St", "Santa", "Mt", "Ft", "Fort", "Mayk", "Jme"}):
        return ""
    return p


FULL_DATE_RE = re.compile(r"([A-Za-z0-9]{3,9})\.?\s+(\d{1,2})\s*,?\s*(\d{4})\b")


GARBLED_DATE_RE = re.compile(r"([A-Za-z0-9]{3,9})\.?\s+(\d{1,2})\s*,?\s*(\S{4})(?=[\s,.;]|$)")
MONTH_YEAR_RE = re.compile(r"\b([A-Z][a-z]{2,8})\s+(1[789]\d\d)\b")


def first_full_date(txt: str) -> tuple[str, int, int]:
    """First date in txt, OCR-tolerant: (iso, start, end); iso is '' when the year is unreadable."""
    tr = str.maketrans("3", "J")
    for m in FULL_DATE_RE.finditer(txt):
        mon = month_of(m.group(1).translate(tr))
        if mon and 1 <= int(m.group(2)) <= 31:
            return f"{m.group(3)}-{mon:02d}-{int(m.group(2)):02d}", m.start(), m.end()
    for m in GARBLED_DATE_RE.finditer(txt):
        if month_of(m.group(1).translate(tr)) and 1 <= int(m.group(2)) <= 31:
            return "", m.start(), m.end()
    for m in MONTH_YEAR_RE.finditer(txt):
        mon = month_of(m.group(1))
        if mon:
            return f"{m.group(2)}-{mon:02d}", m.start(), m.end()
    return "", -1, -1


def fix_spaced(p: str) -> str:
    p = re.sub(r"(?<=[A-Za-z]) (?!(?:de|la|del|van|von|y|el|dos|las|los|of|on|in|at|by|to|du)\b)(?=[a-z]{1,3}\b)", "", p)
    return re.sub(r"\s+([,.])", r"\1", p)


def find_born(b: str) -> tuple[str, str]:
    m = re.search(r"\bborn\b", b, re.I)
    if not m:
        return "", ""
    seg = b[m.end() : m.end() + 220]
    seg = re.split(r"(?<=[a-z\d])\.\s+(?=[A-Z])", seg, maxsplit=1)[0]
    date, ds, de = first_full_date(seg)
    if not date and ds < 0:
        ym = re.match(r"\s*(?:(?:in|about|during)\s+)?(1[789]\d\d)\b", seg)
        if ym:
            date = ym.group(1)
        else:
            ym = re.match(r"\s*(?:at|in|near)\s+((?:[A-Z][\w.\'()-]*,?\s+){1,5}?)(?:in|about)\s+(1[789]\d\d)\b", seg)
            if ym:
                date = ym.group(2)
    pm = re.match(r"\s*(?:on\s+(?:a|the)\s+\w+\s+)?(?:at|in|near|on)\s+(.*)", seg)
    place = ""
    if ds >= 0 and re.fullmatch(r"\s*(?:on|in|about)?\s*", seg[:ds]):
        pm = re.match(r"\s*,?\s*(?:at|in|near)\s+(.*)", seg[de:])
        ds = -1
    if pm:
        rest = pm.group(1)
        if ds >= 0:
            # the date may sit before or after the place
            cut = ds - (len(seg) - len(rest))
            if cut > 0:
                rest = rest[:cut]
        rest = re.split(
            r"[;.]|,?\s+(?:son|daughter|the\s+son|the\s+daughter|and|where|but|when|his|her|a\s+son)\b", rest, maxsplit=1
        )[0]
        rest = re.sub(r",?\s+(?:on|in)\s*$", "", rest)
        rest = re.sub(r",?\s+(?:on|in)\s+\d.*$", "", rest)
        rest = re.sub(r",?\s+on\s+(?:the|a)\b.*$", "", rest)
        place = fix_spaced(rest)
        if re.match(r"\d", place) or not place[:1].isupper():
            place = ""
    return date, clean_place(place)


def find_died(b: str, surname: str = "") -> tuple[str, str]:
    head = b[:900].lower()
    female = len(re.findall(r"\b(?:she|her)\b", head)) > len(re.findall(r"\b(?:he|his|him)\b", head))
    ms = list(re.finditer(r"\b(?:died|passed away|was killed|was drowned|death came)\b", b))
    for m in reversed(ms):
        before = b[max(0, m.start() - 70) : m.start()]
        if re.search(
            r"\b(?:his|her|their)\s+(?:\w+\s+)?(?:father|mother|wife|husband|brother|brothers|sister|sisters|son|sons|daughter|parents|parent|first wife|second wife|grandfather|uncle|children|child|spouse)\b[^.]*$"
            r"|\b(?:wife|husband|father|mother|brother|sister|son|daughter|parents|child|children)\b[^.]*\band\s*$"
            r"|\b(?:wife|husband|father|mother|brother|sister|son|daughter|parents),?\s+\w+(?:\s+\w+){0,3}\s*,?\s*$",
            before,
        ):
            continue
        subject = re.split(r"[.;,:]", before)[-1].lower().strip()
        if female and re.search(r"\b(?:he|mr)\.?$", subject):
            continue
        if not female and re.search(r"\b(?:she|mrs|miss)\b", subject):
            continue
        if not (re.search(r"\b(?:he|she)$", subject) or (surname and surname in subject)):
            continue
        seg = b[m.end() : m.end() + 200]
        seg = re.split(r"(?<=[a-z\d])\.\s+(?=[A-Z])", seg, maxsplit=1)[0]
        seg = re.split(r"\b(?:survived|whom|leaving|married|his\s+widow|her\s+husband)\b", seg, maxsplit=1)[0]
        d = ""
        seg = re.split(r"\b(?:at the age|at age|aged)\b", seg, maxsplit=1)[0]
        mm = re.match(r"(?:\s*\S+){0,10}?\s+(?:(?:on|in)\s+)?(" + DATE_RE + r")", seg)
        if mm:
            d = (
                parse_date("on " + mm.group(1))
                if re.search(r"\d{1,2}\s*,?\s*\d{4}", mm.group(1))
                else parse_date("in " + mm.group(1))
            )
            if len(mm.group(1)) == 4 and mm.group(1).isdigit():
                d = mm.group(1)
        if not d:
            return "", ""
        place = ""
        pm = re.match(
            r"\s*(?:\w+\s+){0,6}?(?:at|in)\s+((?:the\s+)?[A-Z][^,.;]*?(?:,\s*[A-Z][A-Za-z .]*?)?)\s*(?:,?\s+on\s+|\s+in\s+(?=\d{4})|,\s*\d|\s+at the age|$)",
            seg,
        )
        if pm:
            place = pm.group(1)
            place = re.sub(r"^(?:the\s+)?(?:Memorial|Veterans|Good Samaritan|St\.|Saint)\b.*", "", place)
        # home place: "died at his Phoenix home on ..." -> Phoenix
        hm = re.match(r"\s*(?:\w+\s+){0,4}?(?:his|her)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s+(?:home|residence|ranch)", seg)
        if hm:
            place = hm.group(1)
        return d, clean_place(place)
    return "", ""


def find_party(b: str) -> str:
    first = b[:450]
    best = ("", 10**9)
    for p, rx in PARTY_RES:
        m = rx.search(first)
        if m and m.start() < best[1]:
            best = (p, m.start())
    return best[0]


def find_counties(b: str) -> str:
    first = b[:700]
    names = "|".join(COUNTIES)
    found: list[str] = []
    pats = [
        rf"(?:from|by|of|for)\s+((?:(?:{names})(?:\s*,\s*|\s+and\s+|\s+&\s+)?)+)\s+Count",
        rf"((?:(?:{names})(?:\s*,\s*|\s+and\s+)?)+)\s+County\s+(?:constituents|voters|residents|citizens|Democrats|Republicans)",
        rf"represent\w*\s+((?:(?:{names})(?:\s*,\s*|\s+and\s+)?)+)\s+Count",
    ]
    for pat in pats:
        for m in re.finditer(pat, first):
            for c in COUNTIES:
                if re.search(rf"\b{c}\b", m.group(1)) and c not in found:
                    found.append(c)
        if found:
            break
    if not found:
        m = re.search(rf"\b({names})\s+Count", first)
        if m:
            found.append(m.group(1))
    return ";".join(found)


def find_occupation(b: str) -> str:
    first = b[:260]
    first = re.split(r"\b(?:was|were)\s+(?:elected|sent|appointed|born)", first, maxsplit=1)[0]
    first = re.split(r"\b(?:committees?|chairman|member of the)\b", first, maxsplit=1)[0]
    best = ("", 10**9)
    for lab, rx in OCC_RES:
        m = rx.search(first)
        if m and m.start() < best[1]:
            best = (lab, m.start())
    return best[0]


def compress(nums: list[int]) -> str:
    nums = sorted(set(nums))
    out: list[str] = []
    i = 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        out.append(str(nums[i]) if i == j else f"{nums[i]}-{nums[j]}")
        i = j + 1
    return ",".join(out)


CHAMBER_RE = re.compile(
    r"\b(House of Representatives|lower house|House|Representatives?|Assembly|State Senate|upper house|Senate|Senator)\b"
)


def find_service(b: str) -> str:
    """Legislature numbers by chamber from the opening (up to the 'born' sentence)."""
    m = re.search(r"\bborn\b", b, re.I)
    intro = b[: m.start()] if m else b[:900]
    intro = intro[:1100]
    toks: list[tuple[int, str, object]] = []
    for c in CHAMBER_RE.finditer(intro):
        ch = "Senate" if "enat" in c.group(1) or "upper" in c.group(1) else "House"
        toks.append((c.start(), "ch", ch))
    for o in ORD_RE.finditer(intro):
        if o.group(1) == "First" and not re.match(r"\s+(?:Arizona|State|Legislat|Session of)", intro[o.end() : o.end() + 20]):
            continue
        toks.append((o.start(), "ord", (ordinal_value(o.group(1)), o.end())))
    toks.sort(key=lambda t: t[0])
    chambers = {t[2] for t in toks if t[1] == "ch"}
    svc: dict[str, list[int]] = {}
    cur = ""
    pending: list[int] = []
    range_from = None
    for pos, kind, val in toks:
        if kind == "ch":
            cur = str(val)
            if pending:
                svc.setdefault(cur, []).extend(pending)
                pending = []
        else:
            num, end = val  # type: ignore[misc]
            if range_from is not None:
                lo = range_from
                rng = list(range(lo, num + 1)) if num >= lo else [num]
                svc.setdefault(cur or "", []).extend(rng)
                range_from = None
            else:
                svc.setdefault(cur or "", []).append(num)
            if re.match(r"\s*(?:through|to)\s+(?:the\s+)?(?=[A-Z])", intro[end : end + 20]):
                range_from = num
    pending_unknown = svc.pop("", [])
    if pending_unknown:
        if len(chambers) == 1:
            svc.setdefault(str(next(iter(chambers))), []).extend(pending_unknown)
        else:
            svc["Leg"] = pending_unknown
    parts = []
    for ch in ("House", "Senate", "Leg"):
        if svc.get(ch):
            parts.append(f"{ch} {compress(svc[ch])}")
    return "; ".join(parts)


def opening_years(b: str) -> str:
    """Years 1911-1966 printed in the opening (before 'born'), used only to link rows with no ordinals."""
    m = re.search(r"\bborn\b", b, re.I)
    intro = b[: m.start()] if m else b[:900]
    ys = sorted({int(y) for y in re.findall(r"\b(19[1-6]\d)\b", intro[:1100]) if 1911 <= int(y) <= 1966})
    return ",".join(map(str, ys))


def extract(heading: str, page: int, body: str, node: str) -> dict[str, str]:
    name = name_for_heading(heading, body)
    b = clean_body(body)
    born, bplace = find_born(b)
    died, dplace = find_died(b, surname_key(name))
    return {
        "name": name,
        "born": born,
        "birthplace": bplace,
        "died": died,
        "death_place": dplace,
        "party": find_party(b),
        "counties": find_counties(b),
        "service": find_service(b),
        "occupation": find_occupation(b),
        "node_id": node,
        "page": str(page),
        "_years": opening_years(b),
    }


# ---------------------------------------------------------------- linking


def surname_key(name: str) -> str:
    n = re.sub(r"\(.*?\)", " ", name)
    n = re.sub(r"[^A-Za-z' -]", " ", n)
    n = re.sub(r"\b(?:jr|sr|ii|iii|iv)\b", " ", n, flags=re.I)
    w = norm_ws(n).split(" ")
    return re.sub(r"[^a-z]", "", w[-1].lower()) if w and w[0] else ""


def given_key(name: str) -> list[str]:
    """Given-name tokens (nicknames in parentheses included), lowercase, without the surname."""
    n = re.sub(r"\b(?:jr|sr|ii|iii|iv)\b\.?", " ", name, flags=re.I)
    paren = re.findall(r"\(([^)]*)\)", n)
    n = re.sub(r"\(.*?\)", " ", n)
    n = re.sub(r"\b(?:dr|mrs|mr|miss|hon|judge|rev)\b\.?", " ", n, flags=re.I)
    w = [re.sub(r"[^a-z]", "", x.lower()) for x in norm_ws(re.sub(r"[^A-Za-z' -]", " ", n)).split(" ")]
    w = [x for x in w if x]
    toks = w[:-1]
    for q in paren:
        toks.extend(re.sub(r"[^a-z]", "", x.lower()) for x in q.split() if x)
    return [t for t in toks if t]


def name_score(a: str, b: str) -> float:
    ga, gb = given_key(a), given_key(b)
    if not ga or not gb:
        return 0.6
    if ga == gb or (ga[0] == gb[0] and len(ga[0]) > 1):
        return 1.0
    if ga[0] == gb[0]:
        return 0.9
    full_a = [t for t in ga if len(t) > 1]
    full_b = [t for t in gb if len(t) > 1]
    if set(full_a) & set(full_b):
        return 0.9
    for x in full_a:
        for y in full_b:
            if len(min(x, y, key=len)) >= 2 and (x.startswith(y) or y.startswith(x)):
                return 0.85
    for x in full_a:
        for y in full_b:
            if abbrev_of(x, y) or abbrev_of(y, x):
                return 0.85
    if ga[0][0] == gb[0][0] and (len(ga[0]) == 1 or len(gb[0]) == 1):
        return 0.8
    if ga[0][0] == gb[0][0]:
        return 0.5
    if {t[0] for t in ga} & {t[0] for t in gb}:
        return 0.65
    return 0.0


def parse_service(service: str) -> list[tuple[str, set[int]]]:
    out = []
    for part in service.split(";"):
        part = part.strip()
        if not part:
            continue
        ch, _, nums = part.partition(" ")
        s: set[int] = set()
        for x in nums.split(","):
            if "-" in x:
                a, b = x.split("-")
                s.update(range(int(a), int(b) + 1))
            elif x.strip().isdigit():
                s.add(int(x))
        out.append((ch.lower(), s))
    return out


ABBREV = {"jno": "john", "jos": "joseph", "wm": "william", "chas": "charles", "jas": "james", "geo": "george"}


def abbrev_of(short: str, long: str) -> bool:
    """'thos' for 'thomas', 'wm' for 'william': same first letter, letters in order, shorter."""
    if ABBREV.get(short) == long:
        return True
    if len(short) < 2 or len(short) >= len(long) or short[0] != long[0]:
        return False
    it = iter(long)
    return all(ch in it for ch in short)


def link(rows: list[dict[str, str]], db: Path) -> list[tuple[str, str, str]]:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    q = """select p.id, m.name, m.surname_key, m.chamber, pm.legislature, m.year
           from persons p join person_members pm on pm.person_id = p.id
           join members m on m.id = pm.member_id"""
    persons: dict[int, dict] = {}
    for pid, mname, skey, chamber, leg, year in con.execute(q):
        d = persons.setdefault(pid, {"names": set(), "svc": [], "years": set(), "keys": set()})
        d["names"].add(mname)
        d["keys"].add(skey or "")
        d["svc"].append((chamber, leg))
        d["years"].add(year)
    by_surname: dict[str, set[int]] = {}
    for pid, d in persons.items():
        for k in d["keys"]:
            by_surname.setdefault(k, set()).add(pid)
    results = []
    for r in rows:
        key = f"{r['node_id']}:{r['page']}:{r['name']}"
        sk = surname_key(r["name"])
        svc = parse_service(r["service"])
        years = {int(y) for y in r.get("_years", "").split(",") if y}
        pool = set(by_surname.get(sk, set()))
        if not pool:
            words = re.sub(r"[^A-Za-z ]", " ", r["name"]).lower().split()
            if len(words) > 2:
                pool = set(by_surname.get("".join(words[-2:]), set()))
        if not pool and sk:
            for k in difflib.get_close_matches(sk, list(by_surname), n=3, cutoff=0.85):
                pool |= by_surname[k]
        cands: list[tuple[float, float, int]] = []
        for pid in pool:
            d = persons[pid]
            ns = max(name_score(r["name"], n) for n in d["names"])
            if ns == 0.0:
                continue
            if svc:
                total = sum(len(legs) for _, legs in svc)
                exact = sum(
                    1 for ch, legs in svc for leg in legs if any((ch == "leg" or c == ch) and leg == lg for c, lg in d["svc"])
                )
                loose = sum(1 for _, legs in svc for leg in legs if any(leg == lg for _, lg in d["svc"]))
                chamber_ok = any(ch == "leg" or ch == c for ch, _ in svc for c, _ in d["svc"])
                ov = exact / total if exact else 0.4 * loose / total
                if ov == 0.0 and ns >= 0.85 and chamber_ok:
                    ov = 0.1  # name and chamber agree; the roster's legislature numbers may be incomplete
            elif years:
                ov = len(years & d["years"]) / len(years)
            else:
                continue  # no service and no years printed: nothing but the name to go on
            if ov == 0.0:
                continue
            cands.append((ns, ov, pid))
        cands.sort(reverse=True)
        if not cands:
            continue
        top = cands[0]
        ties = [c for c in cands if (c[0], c[1]) == (top[0], top[1])]
        if len(ties) > 1:
            for c in ties:
                results.append((key, str(c[2]), "ambiguous"))
        elif top[0] >= 0.9 and top[1] >= 0.5:
            results.append((key, str(top[2]), "exact"))
        elif top[0] >= 0.6:
            results.append((key, str(top[2]), "close"))
    return results


# ---------------------------------------------------------------- main


def ocr_text(ocr_dir: Path, node: str) -> str:
    """A volume's text from the Tesseract pages (pNNNN.txt), in the layout split_entries reads:
    pages joined by form feeds, and a short line set apart by blank lines (a heading) indented."""
    pages = sorted((ocr_dir / node).glob("p[0-9][0-9][0-9][0-9].txt"))
    out = []
    for pg in pages:
        lines = pg.read_text().split("\n")
        res = []
        for i, ln in enumerate(lines):
            prev_blank = i == 0 or not lines[i - 1].strip()
            next_blank = i + 1 >= len(lines) or not lines[i + 1].strip()
            if ln.strip() and len(ln.strip()) < 50 and prev_blank and next_blank:
                ln = " " * 24 + ln.strip()
            res.append(ln)
        out.append("\n".join(res))
    return "\f".join(out)


def rows_from(text: str, node: str) -> list[dict[str, str]]:
    return [extract(h, pg, body, node) for h, pg, body in split_entries(text)]


def _letters(s: str) -> str:
    return re.sub(r"[^a-z]", "", s.lower())


def _valid(col: str, val: str) -> bool:
    """Does the value parse: a date in range, a known county, a place that is capitalised words."""
    if not val:
        return False
    if col == "born":
        return 1780 <= int(val[:4]) <= 1962
    if col == "died":
        return 1911 <= int(val[:4]) <= 2010
    if col in ("birthplace", "death_place"):
        return bool(re.fullmatch(r"[A-Z][\w.'() -]*(?:, [A-Z][\w.'() -]*)*", val))
    return True


MERGE_COLUMNS = ["born", "birthplace", "died", "death_place", "party", "counties", "service", "occupation"]


def first_service_year(service: str) -> int:
    nums = [int(x) for part in service.split(";") for x in re.findall(r"\d+", part.partition(" ")[2].replace("-", " "))]
    if not nums:
        return 0
    n = min(nums)
    return 1912 if n == 1 else 1915 + 2 * (n - 2)


def merge_rows(
    text_rows: list[dict[str, str]], ocr_rows: list[dict[str, str]], index_letters: set[str]
) -> tuple[list[dict[str, str]], list[tuple[str, str, str, str, str, str]]]:
    """Per row, the text layer's field unless it is blank or does not parse and the Tesseract field does;
    where both parse and differ the text layer's stays and the pair is listed."""
    by_key = {(r["node_id"], _letters(r["name"])): r for r in ocr_rows}
    by_page: dict[tuple[str, str], list[dict[str, str]]] = {}
    for r in ocr_rows:
        by_page.setdefault((r["node_id"], r["page"]), []).append(r)
    used: set[int] = set()
    merged: list[dict[str, str]] = []
    disagreements = []
    for t in text_rows:
        o = by_key.get((t["node_id"], _letters(t["name"])))
        if o is None:
            cands = [
                c
                for pg in (int(t["page"]) - 1, int(t["page"]), int(t["page"]) + 1)
                for c in by_page.get((t["node_id"], str(pg)), [])
                if id(c) not in used
            ]
            best = difflib.get_close_matches(_letters(t["name"]), [_letters(c["name"]) for c in cands], n=1, cutoff=0.8)
            o = next((c for c in cands if _letters(c["name"]) == best[0]), None) if best else None
        row = dict(t)
        if o is not None:
            used.add(id(o))
            if _letters(t["name"]) not in index_letters and _letters(o["name"]) in index_letters:
                row["name"] = o["name"]
            for col in MERGE_COLUMNS:
                tv, ov = t[col], o[col]
                if not ov or tv == ov:
                    continue
                if col in ("born", "died") and _valid(col, tv) and _valid(col, ov) and ov.startswith(tv):
                    row[col] = ov  # the same date, read in full
                elif not _valid(col, tv) and (_valid(col, ov) or not tv):
                    row[col] = ov
                elif _valid(col, ov):
                    disagreements.append((t["node_id"], t["page"], row["name"], col, tv, ov))
            fy = first_service_year(row["service"] or o["service"])
            for col in ("born", "died"):
                if row[col] != t[col] and fy:  # a value taken from the Tesseract reading must not contradict the service
                    y = int(row[col][:4])
                    if (col == "died" and y < fy) or (col == "born" and y > fy - 18):
                        row[col] = t[col]
            if len(o.get("_years", "")) > len(row.get("_years", "")):
                row["_years"] = o["_years"]
        merged.append(row)
    for o in ocr_rows:
        if id(o) not in used:
            merged.append(dict(o))  # a biography only the Tesseract reading found
    merged.sort(key=lambda r: (NODES.index(r["node_id"]), int(r["page"])))
    return merged, disagreements


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf-dir", default=str(downloads.files() or "azleg-downloads/files"))  # AZLEX_DOWNLOADS
    ap.add_argument("--ocr-dir", default="", help="Tesseract pages DIR/<node>/pNNNN.txt; read with the text layer and merged")
    ap.add_argument("--ocr-only", action="store_true", help="with --ocr-dir: use the Tesseract reading alone")
    ap.add_argument("--scratch", default="")
    ap.add_argument("--db", default=str(ROOT / "dist" / "azlex.sqlite"))
    args = ap.parse_args()
    text_rows: list[dict[str, str]] = []
    ocr_rows: list[dict[str, str]] = []
    index_names: list[str] = []
    for node in NODES:
        if not (args.ocr_dir and args.ocr_only):
            text = pdf_text(Path(args.pdf_dir) / f"{node}.pdf")
            if args.scratch:
                (Path(args.scratch) / f"{node}.txt").write_text(text)
            text_rows += rows_from(text, node)
            index_names.extend(parse_index(text))
        if args.ocr_dir:
            otext = ocr_text(Path(args.ocr_dir), node)
            ocr_rows += rows_from(otext, node)
            index_names.extend(parse_index(otext))
    repair_names(text_rows, index_names)
    repair_names(ocr_rows, index_names)
    disagreements: list[tuple[str, str, str, str, str, str]] = []
    if args.ocr_dir and args.ocr_only:
        rows = ocr_rows
    elif args.ocr_dir:
        idx = {_letters(re.sub(r"\([^)]*\)", "", n)) for n in index_names}
        rows, disagreements = merge_rows(text_rows, ocr_rows, idx)
    else:
        rows = text_rows
    out = ROOT / "data" / "person_facts"
    out.mkdir(parents=True, exist_ok=True)
    with (out / "richards_biographies.tsv").open("w") as f:
        f.write("\n".join(HEADER) + "\n")
        f.write("\t".join(COLUMNS) + "\n")
        for r in rows:
            f.write("\t".join(r[c] for c in COLUMNS) + "\n")
    if disagreements:
        with (out / "richards_biographies_disagreements.tsv").open("w") as f:
            f.write(
                "# Fields where the PDF text layer and the Tesseract reading both parse and differ; the text layer's value is kept in\n"
                "# richards_biographies.tsv. Facts only.\n"
                "node_id\tpage\tname\tfield\ttext_layer\ttesseract\n"
            )
            for d in disagreements:
                f.write("\t".join(d) + "\n")
    if Path(args.db).exists():
        links = link(rows, Path(args.db))
        with (out / "richards_biographies_links.tsv").open("w") as f:
            f.write(
                "# Links from richards_biographies.tsv rows to persons.id in dist/azlex.sqlite.\n"
                "# bio_row is node_id:page:name (stable key); how is exact, close or ambiguous (ambiguous: one row per tied person).\n"
            )
            f.write("bio_row\tperson_id\thow\n")
            for k, pid, how in links:
                f.write(f"{k}\t{pid}\t{how}\n")
    print(
        len(text_rows),
        "text-layer rows;",
        len(ocr_rows),
        "tesseract rows;",
        len(rows),
        "written;",
        len(disagreements),
        "disagreements",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
