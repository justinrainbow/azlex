"""The state's elected officials, from the list printed at the front of the Session Laws.

From the 1930s most volumes open with "Arizona Elected State Officials": the Governor, Secretary of State,
Attorney General, Treasurer, (until 1968) Auditor, Superintendent of Public Instruction, Mine Inspector, the
Corporation Commission (and before 1974 the Tax Commission), the Supreme Court, and from the 1950s the state's
members of Congress. The forms:

- 1937: ``Governor.............R. C. Stanford.............State House`` (office, name, address);
- 1950s–70s: ``GOVERNOR—Howard Pyle (R)................204 Capitol Bldg., Phoenix``;
- 1976 on: ``Governor ................................ JANICE K. BREWER``, the office words often misread
  ("GOVEITIOT", "TTEASULET", "COMMUSSIONET").

The pages are read in the same single-block layout as the rosters (``rosters.cached_page``). Each line's leading
words are matched loosely against the offices below; the name is what is left once the leaders, party and address
are taken off. An office alone on its line takes its name from the next line. Headings ("Corporation Commission",
"Supreme Court", "Arizona Elected U.S. Officials") set the body for the generic offices under them (Chairman,
Commissioner, Justice). The result is written per session as ``officials.md``.

    uv run python -m azlex_tools.people.officials [--root ars] [--year 2017 ...] [--workers 8]
"""

from __future__ import annotations

import argparse
import difflib
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import cast

from azlex_tools import frontmatter
from azlex_tools.ocr import vlm
from azlex_tools.people import rosters
from azlex_tools.textkeys import unaccent

VERSION = 1
OUT_NAME = "officials.md"
FRONT = 40

HEAD = re.compile(
    r"^\W*(?:LIST\s+OF\s+)?(?:ARIZONA\s+)?(?:ELECTED|ELECTIVE)\s+(?:ARIZONA\s+)?STATE\s+OFFICIALS"
    r"|^\W*STATE\s+(?:ELECTED|ELECTIVE)\s+OFFICIALS",
    re.I | re.M,
)
# what may follow the officials on their pages, and ends them
STOP = re.compile(
    r"^\W*(?:ELECTIVE\s+COUNTY|COUNTY\s+OFFICIALS|SENATE\s+LEADERSHIP|HOUSE\s+LEADERSHIP|MEMBERS\s+OF\s+THE"
    r"|.*\bLEGISLATURE\s*$|AUTHENTICATION|ORDER\s+OF\s+ACTS|TABLE\s+OF\s+CONTENTS"
    # 1949-1962: the courts' own page (federal, supreme and superior), the heading sometimes lost in a reading
    r"|ARIZONA\s+COURTS\b|U\.?\s*[S8]\.?\s+DISTRICT\s+COURT|SUPERIOR\s+COURT)",
    re.I,
)

# canonical office -> the ways it is printed
OFFICES = {
    "Governor": ["governor"],
    "Secretary of State": ["secretary of state", "secy of state", "sec'y of state"],
    "Attorney General": ["attorney general", "atty general", "atty. general"],
    "State Treasurer": ["treasurer", "state treasurer"],
    "State Auditor": ["auditor", "state auditor"],
    "Superintendent of Public Instruction": [
        "superintendent of public instruction",
        "supt of public instruction",
        "supt public instruction",
        "supt. of public instruction",
    ],
    "State Mine Inspector": ["mine inspector", "state mine inspector"],
    "Chief Justice": ["chief justice"],
    "Vice Chief Justice": ["vice chief justice"],
    "Justice": ["justice"],
    "Chief Judge": ["chief judge"],  # the Court of Appeals' divisions (1973: read as "Chief Justice" before)
    "Vice Chief Judge": ["vice chief judge"],
    "Presiding Judge": ["presiding judge"],
    "Acting Presiding Judge": ["acting presiding judge"],
    "Judge": ["judge"],
    "Chairman": ["chairman", "chairperson", "chair"],
    "Commissioner": ["commissioner"],
    "Member": ["member"],
    "Senator": ["senator", "senators"],
    "Representative": ["representative", "representatives"],
}
_ALIASES = [(re.sub(r"[^a-z]", "", a), canon) for canon, aliases in OFFICES.items() for a in aliases]
BODIES = {
    "Supreme Court": re.compile(r"^\W*SUPREME\s+COURT(?:\s+OF\s+ARIZONA)?(?:\W+Name\W+Address)?\W*$", re.I),
    "Corporation Commission": re.compile(r"^\W*CORPORATION\s+COMMISSION\W*$", re.I),
    "Tax Commission": re.compile(r"^\W*TAX\s+COMMISSION\W*$", re.I),
    "Court of Appeals": re.compile(r"^\W*COURT\s+OF\s+APPEALS", re.I),
    "Congress": re.compile(
        r"U\.?\s*S\.?\s+(?:ELECTED|ELECTIVE)?\s*OFFICIALS|UNITED\s+STATES\s+(?:ELECTED|ELECTIVE)|"
        r"ELECTED\s+U\.?\s*S\.?\s+OFFICIALS",
        re.I,
    ),
    "State": re.compile(r"STATE\s+(?:ELECTED|ELECTIVE)\s+OFFICIALS|ELECTED\s+STATE\s+OFFICIALS|ELECTIVE\s+ARIZONA\s+STATE", re.I),
}
BODY_LEAD = re.compile(r"^\W*(SUPREME\s+COURT|CORPORATION\s+COMMISSION|TAX\s+COMMISSION)\W+(?=[A-Za-z])")
GENERIC = {
    "Chairman",
    "Commissioner",
    "Member",
    "Justice",
    "Judge",
    "Chief Justice",
    "Vice Chief Justice",
    "Chief Judge",
    "Vice Chief Judge",
    "Presiding Judge",
    "Acting Presiding Judge",
}
APPEALS = {"Chief Judge", "Vice Chief Judge", "Presiding Judge", "Acting Presiding Judge"}
# "DIVISION 1. Dept. A", "DIVISION 2", "Division One", "DEPARTMENT B" (1970-1972, under its division)
_APPEALS_PART = re.compile(
    r"^\W*(?:DIVISION\s+(\d|ONE|TWO)\b\W*(?:Dep(?:t|artment)\.?\s+([A-Z])\b)?|DEPARTMENT\s+([A-Z])\b)\W*", re.I
)
_DIVISION_NUMBER = {"ONE": "1", "TWO": "2"}
ADDRESS = re.compile(
    r"\b(?:State\s+House|\d+\s+(?:State\s+)?Capitol|Capitol\s+B(?:ui)?ld|State\s+Office|Office\s+Building)"
    r"|[({]\s*(?:State|Office|Building)|\s\d{2,}\s+\w+\s+(?:St|Ave|Bldg)",
    re.I,
)
# "(D)", and as the single-block re-reads give it: "(OD)", "(ID)", "(DD)", "(RB)", "(RY" with no close
PARTY = re.compile(r"\(\s*[OI]?([DRIL])[A-Z]?\s*(?:\)|(?=\s))")
# "Dist.\" 3", "Dist :2", and "Dist. I-John J. Rhodes" (1973), the 1 read as a letter before its dash
DISTRICT = re.compile(r"(?:District|Dist\.?)[\s\"'’:;.]*(?:No\.?)?\s*(\d{1,2}|[Il|](?=\s*[-—–]))", re.I)


def _letters(s: str) -> str:
    return re.sub(r"[^a-z']", "", unaccent(s).lower()).replace("'", "")


def match_office(line: str) -> tuple[str, int] | None:
    """The office a line begins with, and how many characters of the line it spans; or None.

    The office words are compared without case or punctuation, loosely enough for the misreadings of the capitals
    ("GOVEITIOT" for GOVERNOR), and the longest close match wins ("Vice Chief Justice" over "Justice")."""
    if re.search(r"\b(?:ARIZONA|OFFICIALS|LEGISLATURE)\b", line, re.I):
        return None  # "STATE OF ARIZONA", "ELECTIVE OFFICIALS": headings
    if re.match(r"^\W*[A-Za-z]+ship\b", line, re.I):
        return None  # a footnote's "Chairmanship September 3, 1985." (1985): the office's word inside a longer one
    words = list(re.finditer(r"[A-Za-z'’]+\.?", line[:80]))
    if len(words) > 2 and _letters(words[0].group(0) + words[1].group(0)) == "unitedstates":
        words = words[2:]  # "UNITED STATES REPRESENTATIVES:" (1971-1974)
    best = None
    for n in range(1, min(5, len(words)) + 1):
        cand = _letters("".join(w.group(0) for w in words[:n]))
        if len(cand) < 4:
            continue
        for alias, canon in _ALIASES:
            r = difflib.SequenceMatcher(None, cand, alias).ratio()
            need = 0.9 if len(alias) <= 6 else 0.72
            # misread capitals only ("GOVEITIOT"): a name in mixed case ("Gordon Farley") is no office
            if (
                n <= 2
                and len(alias) >= 7
                and cand[0] == alias[0]
                and "".join(w.group(0) for w in words[:n]).isupper()
                and len(cand) >= 0.75 * len(alias)
            ):  # not a short word ("TUBER") that shares a few letters
                need = 0.55 if n == 1 else 0.65  # misread capitals: "GOVEITIOT", "TTEASULET", "ALIOTNEY GENETAL"
            if r >= need and (best is None or (r, n) > (best[0], best[1])):
                best = (r, n, canon)
    if best is None:
        return None
    return best[2], words[best[1] - 1].end()


def _junk(w: str) -> bool:
    """A leader read as letters ("eece", "ciiivennn", "iirc."), but not an initial ("K.") or a particle ("de")."""
    core = w.strip(".,;:'’!")
    if not re.search(r"[A-Za-z]", core):
        return True
    # an initial ("K."), two run together ("R.C.", 1951), a particle
    if re.fullmatch(r"[A-Z]\.?|(?:[A-Z]\.){2,3}|[A-Z][a-z]{0,2}\.?|de|van|von|la|del|II|III|IV|JR\.?|SR\.?", w.rstrip(",")):
        return False
    return core.islower() or rosters._leader_word(core)


def _name(rest: str) -> tuple[str | None, str | None, int | None]:
    """The name in what follows the office, its party, and a congressional district."""
    district = DISTRICT.search(rest)
    rest = DISTRICT.sub(" ", rest)
    rest = re.sub(r"^\W*Dist\b\W*", "", rest)  # "Dist Sam Steiger": the number lost
    rest = re.sub(r"[._\-—–=~:;»«“”\"|]{2,}|(?<=\s)[.\-—–_:;|](?=\s)|(?<=\w)[_]+", " ", rest)
    rest = re.sub(r"(?<=[A-Za-z])[*®]+", "", rest)  # a footnote's marks: "George (Duke) Senner***" (1958)
    party = PARTY.search(rest)
    if party:  # the name stands before its party: "Carl Hayden (D)....Phoenix"
        rest = rest[: party.start()]
    a = ADDRESS.search(rest)
    rest = rest[: a.start()] if a else rest
    words = [w for w in rest.replace("—", " ").split() if not _junk(w)]
    # in the capitals of 1976 on, the name is the run of capitals that closes the line ("eece.....BOB CORBIN")
    caps = [
        i
        for i, w in enumerate(words)
        if re.fullmatch(r"(?:Mc|Mac|De|La|Le|O’|O')?[A-ZÀ-Þ][A-ZÀ-Þ.,'’\-]*\.?|[A-Z]\.|JR\.?|III?|IV", w)
    ]
    if caps and len(caps) >= 2 and caps[-1] == len(words) - 1:
        i = len(words) - 1
        while i - 1 in caps:
            i -= 1
        words = words[i:]
    name = " ".join(words).strip(" .,;:'’!|")
    name = re.sub(r"^[^A-Za-z]+", "", name)
    # "Chairman—ZFrank Luke" (1936), "Judge—FEino M. Jacobson" (1973): the dash read as a letter
    name = re.sub(r"^[ZIlF](?=[A-Z][a-z])", "", name)
    name = re.sub(r"\b([A-Z]\.)(?=[A-Z][a-z])", r"\1 ", name)  # "John B.Conlan": the initial run into the surname
    name = re.sub(r"\b([A-Z]\.)(?=[A-Z]\.)", r"\1 ", name)  # "R.C. Stanford": two initials run together
    number = district.group(1) if district else None
    return (
        (name or None),
        (party.group(1) if party else None),
        (int(number) if number and number.isdigit() else 1 if number else None),
    )


NOTE = re.compile(r"\(\s*((?:resigned|deceased|died|appointed|elected|effective|removed|impeached)[^)]*)\)", re.I)


# officers' and officials' names a reading got wrong where the page's other readings, and the person's rows in the
# neighbouring sessions, spell the name as printed: (session, office, the name as read) -> the name as printed. Applied
# when the index loads an officials row (``index.index_people``). Each entry's evidence is in its comment; none was
# checked against the page image by a person.
READ_SLIPS = {
    # the journal's text layer (38775 p. 3) reads "lVL" for the M; the legislature's roster (20975 p. 11) and the
    # 5th special session's journal (38749 p. 2) print A. M. Crawford, Speaker
    ("8th-legislature-1st-special-session", "Speaker", "A. lVL Crawford"): "A. M. Crawford",
    # the journal's text layer (251855 p. 3) reads a speck as a t; the 1st and 3rd special sessions' journals
    # (45219 p. 3, 251856 p. 3) read Paul C. Keefe, President
    ("17th-legislature-2nd-special-session", "President", "PAUtL C. KEEFE"): "PAUL C. KEEFE",
    # the vision model's reading of 20950 p. 5 drops an S; both Tesseract readings of the page give BAYLESS, as the
    # next five sessions' lists do
    ("43rd-legislature-1st-regular-session", "Secretary of State", "BETSEY BAYLES"): "BETSEY BAYLESS",
}  # fmt: skip


def read_slip(slug: str, office: str, name: str) -> str:
    """An officials row's name as printed (``READ_SLIPS``)."""
    return READ_SLIPS.get((slug, office, name), name)


def vote_notes(rows: list[dict], texts: list[str]) -> int:
    """A note's figures as the other readings of the page give them, where they agree with each other and not with
    the row's: Laws 1978, the re-run page OCR's "(deceased 8/78)" for Wesley Bolin, where the earlier OCR and the
    vision model both read "(deceased 3/78)" (he died on March 4, 1978). A note any other reading leaves out, or reads
    alike, stands ("sworn in 4/13", 1988, the vision model's reading against the earlier OCR's "4/18"). Returns how
    many notes changed."""
    n = 0
    for o in rows:
        note = o.get("note")
        if not note or not re.search(r"\d", note):
            continue
        shape = re.sub(r"\d+", "#", note)
        alts = []
        for t in texts:
            got = {" ".join(m.group(1).split()) for m in NOTE.finditer(t)}
            got = {g for g in got if re.sub(r"\d+", "#", g) == shape}
            alts.append(note if note in got else got.pop() if len(got) == 1 else None)
        if len(alts) >= 2 and alts[0] and alts[0] != note and all(a == alts[0] for a in alts):
            o["note"] = alts[0]
            n += 1
    return n


SINGLE = {
    "Governor",
    "Secretary of State",
    "Attorney General",
    "State Treasurer",
    "State Auditor",
    "Superintendent of Public Instruction",
    "State Mine Inspector",
}  # offices one person holds at a time


_OFFICE_ONLY = re.compile(
    r"(?:(?:UNITED|STATES?|ARIZONA|SECRETARY|OF|TREASURER|AUDITOR|MINE|INSPECTOR|SUPT\.?|PUBLIC|INSTRUCTION|"
    r"REPRESENTATIVES?|SENATORS?|ATTORNEY|GENERAL|GOVERNOR|SUPERINTENDENT)[\s.,:]*)+",
    re.I,
)


def _office_name(name: str | None) -> bool:
    """An office or heading read where the name should be ("SECRETARY OF STATE" under "Governor", Laws 1936)."""
    return bool(name) and bool(_OFFICE_ONLY.fullmatch(name.strip()))


def _leaders(line: str) -> bool:
    """Whether a line has a leader, however the OCR read it: dots, dashes, or a run of letters read from them."""
    return bool(re.search(r"[._\-—–]{3,}", line)) or any(
        len(w) >= 6 and rosters._leader_word(w.strip(".,")) for w in line.split()
    )


def _capitals(name: str) -> bool:
    """A name set in capitals, a prefix in lower case allowed: "JACK LaSOTO", "VERNE C. McCUTCHAN"."""
    return all(re.fullmatch(r"(?:Mc|Mac|La|De|Le|Di|Du|Van)?[A-Z][A-Z.'’-]*,?", w) for w in name.split())


def _only_leader_before(line: str, name: str) -> bool:
    """Whether all before the name is leader: "ceeoeo---_ ---......", "Ce eieieeiiiieeeeoo--.-_._"."""
    anchor = name.split()[-2] if len(name.split()) >= 2 else name.split()[0]  # the name's last two words, which a
    before = line[: line.rfind(anchor)]  # misread label never reaches
    words = [w.strip(".,;:_-—–") for w in before.split()]
    return all(
        not w
        or re.fullmatch(r"[A-Z]\.?", w)
        or (len(re.findall(r"[A-Z]", w)) < 2 and (len(w) <= 2 or w.islower() or rosters._leader_word(w)))
        for w in words
    )


def _division_heads(out: list[dict], rest: list[str]) -> None:
    """The courts' own list after the officials ("Eino M. Jacobson, Chief Judge", 1973) names a Court of Appeals
    division's chief and vice chief judges, whom the officials list prints only as a department's "Judge": the
    judge of the same name takes the title."""
    letters = lambda n: re.sub(r"[^a-z]", "", n.lower())
    for line in rest:
        m = re.match(r"^\W*([A-Z][\w.’' -]+?),\s*((?:Vice\s+)?Chief\s+Judge)\b", line.strip())
        if not m:
            continue
        title = " ".join(m.group(2).split()).title()
        for o in out:
            if o["body"] == "Court of Appeals" and o["office"] == "Judge" and letters(o["name"] or "") == letters(m.group(1)):
                o["office"] = title


def parse_lines(lines: list[str]) -> list[dict]:
    """Officials from the lines of the officials pages, in order."""
    out, body, pending, prev_office, just_listed = [], "State", None, None, False
    division: str | None = None
    department: str | None = None
    last_len, last_was_note = 0, False
    for i, raw in enumerate(lines):
        line = raw.strip()
        if not line:
            continue
        part = _APPEALS_PART.match(line)
        if part and body == "Court of Appeals":
            # "DIVISION 1. Dept. A", "DIVISION 2", "DEPARTMENT B": which part of the court the judges below sit in
            div, dept = part.group(1), part.group(2) or part.group(3)
            if div:
                division = f"Division {_DIVISION_NUMBER.get(div.upper(), div)}"
                department = f"Department {dept.upper()}" if dept else None
            elif dept:
                department = f"Department {dept.upper()}"
            if not line[part.end() :].strip():
                continue
        # "DIVISION 2 Chief Judge—James D. Hathaway" (a reading, 1968): the label run into the line, which the loose
        # office match would take for "Vice Chief Judge"
        line = re.sub(r"^\W*DIVISION\s+(?:\d|ONE|TWO)\W*\s+(?=[A-Z][a-z]+\b.*[—–-])", "", line, flags=re.I) or line
        just_listed = bool(out) and (last_len < len(out) or (last_len == len(out) and last_was_note))
        last_was_note = bool(re.fullmatch(r"\([^()]{4,120}\)", line))
        last_len = len(out)
        if STOP.match(line) and out:
            _division_heads(out, lines[i:])
            break
        if re.fullmatch(r"\([^()]{4,120}\)", line) and out:  # "(Sworn in January 21, 2009)": the row above's note
            out[-1]["note"] = "; ".join(filter(None, [out[-1].get("note"), line.strip("()").strip()]))
            continue
        if (
            just_listed
            and prev_office in SINGLE
            and re.fullmatch(r"(?:[A-Z][A-Z'’-]*\.?\s+){1,3}[A-Z][A-Z'’-]+", line)
            and not _office_name(line)
            and not re.search(r"\b(?:COURT|COMMISSION|OFFICIALS|LEGISLATURE|ARIZONA|DEPARTMENT|BOARD)\b", line)
        ):
            # "KEN BENNETT" on a line of its own under "Secretary Of State ... JAN BREWER" and its note (2009): the successor
            out.append({**out[-1], "name": line, "party": None, "note": None})
            continue
        note = NOTE.search(line)  # "Governor ...(resigned 10/77)... RAUL H. CASTRO": the office's change, kept
        if note:
            line = (line[: note.start()] + " " + line[note.end() :]).strip()
            note = " ".join(note.group(1).split())
        if re.search(r"\b(?:retired|resigned|died|deceased|effective|vacan)", line, re.I):
            continue  # a footnote, or a successor named to take office later
        lead = BODY_LEAD.match(line)
        if lead and match_office(line[lead.end() :]):  # "TAX COMMISSION Chairman—Thad M. Moore (D)" (a reading, 1958)
            body, line = " ".join(w.capitalize() for w in lead.group(1).split()), line[lead.end() :].strip()
        hit = next((b for b, rx in BODIES.items() if rx.search(line)), None)
        if (
            not hit
            and re.fullmatch(r"[A-Z][A-Z.,'’ &-]{5,60}", line)
            and not re.search(r"\b(?:NAME|ADDRESS|ARIZONA)\b", line)
            and re.search(r"\b(?:COURTS?|COMMISSION|DIVISION|BOARD|DEPARTMENT|CONGRESS|DISTRICT)\b", line)
            and not match_office(line)
        ):
            hit = line.title()  # "U. S. DISTRICT COURT", "COURT OF APPEALS, DIVISION ONE"
        if hit and re.match(r"^\W*(?:DIVISION|DEPARTMENT|DEPT)\b", hit, re.I) and body == "Court of Appeals":
            continue  # "DEPARTMENT B" (1970-1972): a part of the court, not a body of its own
        if hit:
            body, pending = hit, None
            continue
        m = match_office(line)
        if not m and not out and body == "State" and _name(line)[0] and _leaders(line):
            m = ("Governor", 0)  # the list's first line, its office word past reading ("CFOVBIIION", "KOVEIIOL")
            line = re.sub(r"^\S+", "", line)
        bare = re.sub(r"\([^)]*\)", " ", line)  # its notes aside: "(@Ppointed on 12/01/06)", "(sworn in April 17, ...)"
        if (
            not m
            and prev_office in SINGLE
            and out
            and (_leaders(line) or "(" in line)
            and (nm := _name(bare)[0])
            and len(nm.split()) >= 2
            and _capitals(nm)
            and _only_leader_before(bare, nm)
            and not _office_name(nm)
            and not re.match(r"^\W*[A-Z]{2,}\b", bare[: bare.rfind(nm.split()[-2])] + "x")
        ):
            # "ceeoeo---_(deceased 8/78) ---......WESLEY BOLIN" under "Governor ... RAUL H. CASTRO": a successor
            # (a line opening in capitals, "AHOIIRY GRIEF", or with a word before the name, "SeNBLOL", is an office misread)
            paren = re.search(r"\(([^)]{3,80})\)", line)
            out.append(
                {**out[-1], "name": nm, "party": None, "note": note or (" ".join(paren.group(1).split()) if paren else None)}
            )
            continue
        if m:
            office, end = m
            name, party, district = _name(line[end:])
            if name:
                name = re.sub(r"\s*\([^)]*$", "", name) or None  # "W. W. (Skipper) Dick (Dormers": the address read as a word
            if _office_name(name):
                name = None  # the next office's words, its own name lost: no holder rather than a wrong one
            entry = {
                # a judge's titles are the Court of Appeals' alone, where its heading was lost (1968, 1972)
                "body": "Court of Appeals"
                if office in APPEALS
                else body
                if office in GENERIC or office in ("Senator", "Representative")
                else "State",
                "office": office,
                "name": name,
                "party": party,
                "district": district,
                "note": note,
            }
            # the division as its heading gives it, where the line's own address agrees (Division 1 sits at the
            # Capitol in Phoenix, Division 2 in Tucson): a heading a reading put out of order (1967, 1970, 1972) is
            # no evidence
            seat = "Division 2" if re.search(r"Tucson", line) else "Division 1" if re.search(r"Capitol|Phoenix", line) else None
            if entry["body"] == "Court of Appeals" and division and division == seat:
                where = ", ".join(filter(None, [division, department]))
                entry["note"] = "; ".join(filter(None, [where, note]))
            prev_office = office
            if office in ("Senator", "Representative"):
                entry["body"] = "Congress"
            if name and re.search(r"[A-Za-z]{2}", name):
                out.append(entry)
                pending = None
            else:
                pending = entry
            continue
        if pending is not None:  # "Secretary of State... ....." / "James H. Kerby .......... State House"
            name, party, district = _name(line)
            if name:
                name = re.sub(r"\s*\([^)]*$", "", name) or None
            if _office_name(name):
                continue  # "REPRESENTATIVES:" / "UNITED STATES REPRESENTATIVES:" (1972): the names are still to come
            if name and re.search(r"[A-Za-z]{2}", name):
                pending.update(name=name, party=party or pending["party"])
                out.append(pending)
            pending = None
        elif out and body == "Congress" and out[-1]["office"] in ("Senator", "Representative"):
            # "SENATORS—Carl Hayden (D)....Phoenix" / "Barry M. Goldwater (R)........Phoenix"
            name, party, district = _name(line)
            if name and party:
                out.append({**out[-1], "name": name, "party": party, "district": district or out[-1]["district"]})
    reps = [o for o in out if o["office"] == "Representative"]
    for i, o in enumerate(reps):  # "(District 3)" misread ("Strict 3)", "SC 4)"): the list runs in district order
        if o["district"] is None:
            o["district"] = (reps[i - 1]["district"] or 0) + 1 if i else 1
    return out


# the years a list is printed for, just under its heading ("LIST OF ELECTIVE ARIZONA STATE OFFICIALS / 1937—1938")
_LIST_YEARS = re.compile(r"\b(1[89]\d\d|20\d\d)(?:\s*[-—–]+\s*(1[89]\d\d|20\d\d))?\b")


def printed_years(text: str) -> tuple[int, int] | None:
    """The years the officials' list on a page says it is for, as printed under its heading (within the next
    120 characters), or None where the heading gives none."""
    m = HEAD.search(text or "")
    if not m:
        return None
    y = _LIST_YEARS.search(text[m.start() : m.start() + 120])
    if not y:
        return None
    first, last = int(y[1]), int(y[2] or y[1])
    return min(first, last), max(first, last)


def list_page_years(session_dir: Path, refs: list[str]) -> tuple[int, int] | None:
    """The printed years of the list on a session's source pages (``"20982 p19"``, its volume's page files under
    ``session_dir``), the first page that gives them."""
    for ref in refs:
        node, _, page = ref.partition(" p")
        if not page.isdigit():
            continue
        for path in sorted(session_dir.glob(f"session-laws*/pages/p{int(page):04d}.md")):
            fm, body = frontmatter.read(path)
            if str(fm.get("node_id")) == node and (years := printed_years(body)):
                return years
    return None


def officials_pages(vol_dir: Path, first: int = FRONT) -> list[tuple[str, int]]:
    """(node id, page) of the officials page and the page after it when the list runs on."""
    pages = sorted((vol_dir / "pages").glob("p*.md"))[:first]
    for i, p in enumerate(pages):
        fm, body = frontmatter.load(p.read_text(encoding="utf-8", errors="replace"))
        if HEAD.search(body) and not re.search(r"\bCONTENTS\b", body, re.I) and fm.get("node_id"):
            out = [(str(fm["node_id"]), int(fm["page"]))]
            if i + 1 < len(pages):
                fm2, body2 = frontmatter.load(pages[i + 1].read_text(encoding="utf-8", errors="replace"))
                head2 = "\n".join([l for l in body2.splitlines() if l.strip()][:3])
                if fm2.get("node_id") and not STOP.search(head2) and sum(bool(match_office(l)) for l in body2.splitlines()) >= 3:
                    out.append((str(fm2["node_id"]), int(fm2["page"])))
            return out
    return []


def _job(job: tuple) -> tuple[str, int, dict]:
    return rosters._job(job)


def session_officials(
    session_dir: Path, ex: ProcessPoolExecutor, *, tessdata_dir=rosters.TESSDATA
) -> tuple[list[dict], list[str]] | None:
    for vol in sorted(session_dir.glob("session-laws*")):
        pages = officials_pages(vol)
        if not pages:
            continue
        read = list(ex.map(_job, [(n, p, str(rosters.OCR_ROOT), str(rosters.PDF_ROOT), tessdata_dir) for n, p in pages]))
        lines, where = [], []
        for n, p, page in read:
            for top, bottom, text, *_ in page["lines"]:
                lines.append(text)
                where.append(p)
        found = parse_lines(lines)
        # a vision-model reading of the pages, where every page has one, reads the names the page OCR garbles ("Tt
        # Katie Hobbs", "Hmeotconnor", 2023): its rows are taken where they cover the offices the OCR's do
        read = [vlm.readings(n, p).get((rosters.VLM_READER, None)) for n, p in pages]
        if all(read):
            seen = parse_lines([l for r in cast("list[tuple[dict, str]]", read) for l in r[1].splitlines()])
            if seen and len(seen) >= len(found) - 2:
                return with_page_ocr(seen, found), [f"{n} p{p}" for n, p in pages]
        if found:
            plain = [l for _, p in pages for l in frontmatter.read(vol / "pages" / f"p{p:04d}.md")[1].splitlines()]
            # the pages' earlier OCR and their vision-model reading: two more readings of a note's figures
            readings = [rosters.OCR_ROOT.joinpath(n, f"p{p:04d}.prev.txt") for n, p in pages]
            texts = [
                "\n".join(r.read_text(encoding="utf-8", errors="replace") for r in readings if r.exists()),
                "\n".join(x[1] for n, p in pages if (x := vlm.readings(n, p).get((rosters.VLM_READER, None)))),
            ]
            vote_notes(found, [t for t in texts if t])
            return prefer_well_formed(found, parse_lines(plain)), [f"{n} p{p}" for n, p in pages]
    return None


_NAME_WORD = re.compile(
    r"(?:Mc|Mac|De|O’|O')?[A-Z][a-z]+(?:-[A-Z][a-z]+)?,?|[A-Z]\.,?|(?:Mc|Mac|De)?[A-Z]{2,},?|Jr\.?|\([A-Z][a-z]+\)"
)


_COURT = {"Chief Justice", "Vice Chief Justice", "Justice"}


def with_page_ocr(seen: list[dict], found: list[dict]) -> list[dict]:
    """A vision-model reading's officials (``seen``) with what the page OCR's (``found``) add: the spacing of a name
    the reading ran together or split ("TOMO'HALLERAN" for TOM O'HALLERAN, 2017; "J OE HART"), the members of an office the reading has
    fewer of (a representative it missed, 1951), and each court's or commission's office under its body where the
    reading lost the heading (justices under "State", 2019)."""
    letters = lambda n: re.sub(r"[^a-z]", "", (n or "").lower())
    spaced = {letters(o["name"]): o["name"] for o in found if o["name"]}
    out = []
    for o in seen:
        o["name"] = re.sub(r"(?<=[A-Za-z])\d$", "", o["name"] or "") or None  # a footnote mark: "McGREGOR1" (2005)
        name = spaced.get(letters(o["name"]), o["name"])
        # the same letters, the page OCR's spacing where the reading's lost a space or split a first letter off ("J OE
        # HART", 2014)
        if name and o["name"] and (name.count(" ") > o["name"].count(" ") or re.search(r"\b[A-Z]\b(?!\.)", o["name"])):
            o["name"] = name
        if o["name"]:  # a first letter set apart ("J OE HART"); an initial has its period ("ROBERT M. BRUTINEL")
            o["name"] = re.sub(r"\b([A-Z]) (?=[A-Z]{2,}\b)", r"\1", o["name"])
        if o["office"] in _COURT and o["body"] in ("State", "Corporation Commission"):
            o["body"] = "Supreme Court"
        elif o["office"] in ("Chairman", "Commissioner") and o["body"] == "State":
            o["body"] = "Corporation Commission"
        out.append({**o, "read_from": rosters.VLM_READER})
    for office in dict.fromkeys(o["office"] for o in found):
        mine = [o for o in out if o["office"] == office]
        theirs = [o for o in found if o["office"] == office]
        missing = [
            o
            for o in theirs
            if _well_formed(o["name"])
            and not any(difflib.SequenceMatcher(None, letters(o["name"]), letters(m["name"])).ratio() >= 0.7 for m in mine)
        ]
        out += missing[: max(0, len(theirs) - len(mine))]
    return out


def _well_formed(name: str | None) -> bool:
    """Every word a name's: "Morris K. Udall", "JOHN J. RHODES III", not "MOrris I. WARIL" or "EK. AAI I". A quoted
    nickname is set aside ("Harold A. “Porque” Patten")."""
    name = re.sub(r"\s*[\"“‘'][^\"“”‘’']{2,20}[\"”’']\s*", " ", name or "")
    return bool(name) and len(name.split()) >= 2 and all(_NAME_WORD.fullmatch(w) for w in name.split())


def prefer_well_formed(found: list[dict], plain: list[dict]) -> list[dict]:
    """The single-block re-read keeps a row's layout but can garble a mixed-case name the page's own OCR read
    cleanly (Laws 1968: "MOrriSi EK. AAI I" for "Morris K. Udall"). Each office's rows are paired in order (members of
    Congress by district) and the page's reading taken where only it is well formed."""

    def key(o, i):
        return (o["body"], o["office"], o["district"] if o["office"] == "Representative" else i)

    def keyed(rows):
        seen, out = {}, {}
        for o in rows:
            i = seen[(o["body"], o["office"])] = seen.get((o["body"], o["office"]), -1) + 1
            out.setdefault(key(o, i), o)
        return out

    def surname(n):
        return re.sub(r"[^a-z]", "", (n or "").split()[-1].lower()) if n and n.split() else ""

    alt = keyed(plain)
    for k, o in keyed(found).items():
        a = alt.get(k)
        if not a or _well_formed(o["name"]) or not _well_formed(a["name"]):
            continue
        if o["office"] != "Representative" and (
            any(f["name"] == a["name"] for f in found if f["office"] == o["office"])
            or difflib.SequenceMatcher(None, surname(o["name"]), surname(a["name"])).ratio() < 0.6
        ):
            continue  # paired by order alone: only the same person's name read better (2016: "JEFF. FLAICE", not McCain)
        o["name"], o["party"] = a["name"], o["party"] or a["party"]
    return found


def render_session(session_dir: Path, officials: list[dict], pages: list[str]) -> str:
    gov = next((o["name"] for o in officials if o["office"] == "Governor"), None)
    fm = {
        "kind": "officials",
        "session": session_dir.name,
        "year": int(session_dir.parent.name),
        "version": VERSION,
        "source_pages": pages,
        "governor": gov,
        "officials": len(officials),
    }
    reader = next((o["read_from"] for o in officials if o.get("read_from")), None)
    if reader:
        fm["read_from"] = reader
    lines = [
        frontmatter.dump(fm),
        "The state's elected officials as the session's Session Laws list them, read again from the page images "
        "(`azlex_tools.people.officials`). Names are as printed and as read: check a name against the page before "
        "relying on its spelling. The list is the volume's, printed at or after the session: an official who "
        "took office during the session may be the one shown."
        + (
            f" The names are a vision model's reading of the page ({reader}, `azlex_tools.ocr.vlm`), which reads the "
            "names the page OCR garbles."
            if reader
            else ""
        ),
        "",
        "| body | office | name | party | district | note |",
        "|---|---|---|---|---:|---|",
    ]
    for o in officials:
        lines.append(
            f"| {o['body']} | {o['office']} | {o['name']} | {o['party'] or ''} | {o['district'] or ''} | {o.get('note') or ''} |"
        )
    return "\n".join(lines) + "\n"


_ROW = re.compile(r"^\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*([DRIL]?)\s*\|\s*(\d*)\s*\|(?:\s*([^|]*?)\s*\|)?$")


def load_session(path: Path) -> list[dict]:
    """The officials of an ``officials.md``."""
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        m = _ROW.match(line)
        if m and m.group(1) != "body" and not m.group(1).startswith("-"):
            out.append(
                {
                    "body": m.group(1),
                    "office": m.group(2),
                    "name": m.group(3),
                    "party": m.group(4) or None,
                    "district": int(m.group(5)) if m.group(5) else None,
                    "note": m.group(6) or None,
                }
            )
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--year", type=int, action="append", help="only these years")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--tessdata-dir", type=Path, default=rosters.TESSDATA)
    args = ap.parse_args(argv)
    sessions = [
        d
        for d in sorted(args.root.glob("*/*-session*"))
        if d.is_dir() and d.parent.name.isdigit() and (not args.year or int(d.parent.name) in args.year)
    ]
    with ProcessPoolExecutor(args.workers) as ex:
        for s in sessions:
            got = session_officials(s, ex, tessdata_dir=args.tessdata_dir)
            if not got:
                continue
            found, pages = got
            (s / OUT_NAME).write_text(render_session(s, found, pages), encoding="utf-8")
            gov = next((o["name"] for o in found if o["office"] == "Governor"), None)
            print(f"{s.parent.name} {s.name}: {len(found)} officials, governor {gov}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
