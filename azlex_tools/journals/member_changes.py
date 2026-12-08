"""Mid-session member changes, 1912-1996, from the journals: a member who resigned, died or was expelled, and who was
appointed to the seat and when seated.

The index has members' notes from azleg.gov only from 2006 on; before that a replacement is two names on a roster with
nothing to link them. The journals say it: a credentials report ("has examined the credentials of Mrs. Mabel Ellis,
Yavapai county, district No. 1, appointed to fill the unexpired term of Mr. Henry Rush, resigned", 1953 House), a
board of supervisors' appointment ("Riley, appointed by the Board of Supervisors of Greenlee County as a State Senator
to fill the vacancy caused by the resignation of C. C. Olney", 1934 Senate), a roster's note ("*Senator Harold C. Giss
was deceased on April 15, 1973. The Yuma County Board of Supervisors on April 26, 1973, appointed Representative Jones
Osborn, of Yuma, to succeed him", 1973 Senate). Each sentence that names a seat changing hands is read for the member
who left, how, the successor and the county or district; each name is matched to the legislature's members (the
index's ``members``) and the day the page prints is the date. Sentences on the same change from both journals, or from
a credentials report and the oath, are one change. Rows another source gives (``data/member_changes/*.tsv``, a
History's members list) are read beside them, and a change both give is checked: they should agree.

    uv run python -m azlex_tools.journals.member_changes data/research/azmemory_manifest/manifest_2026-11-19.tsv \\
        --db dist/azlex.sqlite --out member_changes.tsv --report member_changes.md
"""

from __future__ import annotations

import argparse
import collections
import csv
import difflib
import re
import sqlite3
import sys
import unicodedata
from collections.abc import Iterable
from pathlib import Path

from azlex_tools.journals import journal_votes as jv

OCR_DIR = Path("data/research/azmemory_downloads/ocr")
SOURCES_DIR = Path("data/member_changes")
MONTHS: tuple[str, ...] = tuple("January February March April May June July August September October November December".split())
_DATE = rf"(?:{'|'.join(MONTHS)})\.?\s+\d{{1,2}},?\s*\d{{4}}"

# a title before a name, not the name's
_TITLE = r"(?:(?:the\s+late|Senator|Representative|Mr\.|Mrs\.|Miss|Hon\.?|Honorable|Dr\.)\s+)*"
# a name as the journals print it: words with capitals or initials ("C. C. Olney", "Jones Osborn", "A. C. McCall",
# "Milton O. Lindner", "W. Vincent Thelander, Sr.", "Derek Van Dyke")
# (and "Geo. Sellers", "Wm. Spaid", "DeSouza", "McCALL", "K.W. Lines")
_WORD = r"(?:(?:Geo|Wm|Jas|Chas|Thos|Jno|Robt|Jos|Saml|Edw)\.|[A-Z][a-zA-Z'’]+|[A-Z]\.(?:[A-Z]\.)?)"
_NAME = rf"{_WORD}(?:\s+(?:{_WORD}|De|Van|La|\([A-Z][a-z]+\)|Jr\.|Sr\.))*(?:,\s+(?:Jr|Sr)\.)?"
# the sentence speaks of a seat in the legislature, not a board or commission the governor fills
_LEGISLATIVE = re.compile(
    r"\b(?:Senate|House|Senator|Representative|[Ll]egislature|credentials|seat|[Bb]oard\s+of\s+[Ss]upervisors|"
    r"Suffrage\s+and\s+Elections)\b"
)
_NOT_LEGISLATIVE = re.compile(
    r"\b(?:[Cc]ommission(?!er\s+of)|[Ss]tate\s+[Bb]oard\s+of|[Bb]oard\s+of\s+[Rr]egents|member\s+of\s+the\s+state|"
    r"[Ii]ndustrial|[Hh]ighway|[Dd]irector|[Ss]uperintendent|[Jj]udge|[Jj]ustice|[Cc]hief\s+[Cc]lerk|"
    r"[Ss]ecretary\s+of\s+the\s+Senate|[Aa]ttach|United\s+States|Congress|[Pp]resident\s+of\s+the\s+United)"
)
_CHANGE = re.compile(r"appoint|credentials|succeed|oath\s+of\s+office|resign|deceased|died|death|vacanc|expel|unexpired")
# the member who left: after the words that name a vacancy's cause
_LEFT = re.compile(
    rf"(?:unexpired\s+term|vacancy|place|succeed|resignation|death|expulsion|passing)\s+"
    rf"(?:of\s+|caused\s+by\s+the\s+(?:resignation|death|expulsion)\s+of\s+|created\s+by\s+the\s+(?:resignation|death|expulsion)\s+of\s+|"
    rf"by\s+the\s+(?:resignation|death)\s+of\s+)?{_TITLE}(?P<n>{_NAME})"
)
# "*Senator Harold C. Giss was deceased on April 15, 1973" (a roster's note), "Senator Slipher resigned"
_LEFT_WAS = re.compile(rf"{_TITLE}(?P<n>{_NAME})\s+(?:was\s+deceased|died|resigned|was\s+expelled)\b")
# "the unexpired portion of Mr. Skelly's term", "occasioned by Mr. Payton's resignation"
_LEFT_POSSESSIVE = re.compile(rf"{_TITLE}(?P<n>{_NAME})['’]s?\s+(?:term|resignation|death|seat)\b")
# the successor: the credentials examined, the one appointed, or the oath administered
# a name before "appointed": "Walter J. Thalheimer had been appointed by the board of supervisors"
_BEFORE_APPOINTED = re.compile(
    rf"{_TITLE}(?P<n>{_NAME}),?\s+(?:of\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?,?\s+|[A-Z][a-z]+\s+[Cc]ounty,?\s+|"
    rf"(?:[Ll]egislative\s+)?[Dd]istrict\s+(?:No\.\s*)?\d+,?\s+)*(?:(?:who\s+)?(?:was|had\s+been|has\s+been)\s+)?"
    rf"(?:duly\s+)?appointed\b"
)
_SUCCESSOR = [
    re.compile(rf"credentials\s+of\s+(?:the\s+new\s+members?[^,]*,\s*)?{_TITLE}(?P<n>{_NAME})"),
    # a roster's note: "*John R. Bradshaw, member from Maricopa County, Sixth District, appointed ..." (1923 House)
    re.compile(rf"\*\s*{_TITLE}(?P<n>{_NAME}),\s+member\s+from\b"),
    # a credentials report's list: "Maricopa County: Mr. James E. DeSouza to succeed Mr. Frank W. Beer (resigned)"
    re.compile(rf"(?:^|:\s+){_TITLE}(?P<n>{_NAME}),?\s+to\s+succeed\b"),
    _BEFORE_APPOINTED,
    re.compile(rf"appointed\s+{_TITLE}(?P<n>{_NAME}),?\s+(?:of\s+[A-Z][a-z]+,?\s+)?to\s+(?:succeed|fill)"),
]
_HOW = [(r"resign", "resigned"), (r"expel|expuls", "expelled"), (r"death|deceased|died|passing|\blate\b", "died")]
_WHERE = re.compile(
    r"(?P<w>(?:[Ll]egislative\s+)?[Dd]istrict\s+(?:No\.\s*)?\d+[A-Z]?|[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\s+[Cc]ounty|"
    r"[Cc]ounty\s+of\s+[A-Z][a-z]+)"
)
# the day of the appointment, as printed: "appointed by the Maricopa County Board of Supervisors, July 6, 1976",
# "appointed ... on 4/19 to fill vacancy", "appointed by Pima County Board of Supervisors 8-7-81"
_APPOINTED_DATE = re.compile(
    rf"appointed\b[^.;]{{0,90}}?\b(?:on\s+(?:the\s+)?)?(?P<d>{_DATE}|\d{{1,2}}[/-]\d{{1,2}}(?:[/-]\d{{2,4}})?\b)|"
    rf"\bon\s+(?P<d2>{_DATE}),?\s+appointed\b"
)
_LEFT_DATE = re.compile(rf"(?:resigned|deceased|died|resignation)(?:\s+(?:on|effective|as\s+of))?\s+(?P<d>{_DATE})")
# words that open a sentence or close a phrase, no name's
_STOP = {
    "The", "This", "That", "Senate", "House", "Board", "County", "Committee", "Your", "Mr", "Arizona", "State",
    "Supervisors", "Legislature", "Governor", "President", "Speaker", "Pursuant", "Whereas", "Resolved", "JOURNAL",
    "SENATE", "HOUSE", "Legislative", "District", "Suffrage", "Elections", "Credentials", "Honorable", "Members",
    "Member", "Representatives", "Of", "On", "In", "At", "His", "Her", "Counties", "Hon", "Special", "Regular", "Session",
    "First", "Second", "Third", "Fourth", "Fifth", "Sixth", "Seventh", "Eighth", "Ninth", "Tenth",
}  # fmt: skip
_COUNTIES = (
    "Apache Cochise Coconino Gila Graham Greenlee Maricopa Mohave Navajo Pima Pinal Santa Cruz Yavapai Yuma La Paz"
).split()
_SESSION_LINE = re.compile(
    rf"\b({'|'.join(o.upper() for o in jv._ORDINALS)})\s+(REGULAR|SPECIAL)\s+SESSION", re.I
)  # "SECOND SPECIAL SESSION—1933", "First Special Session"


def clean_name(n: str) -> str:
    """A printed name without the words around it the patterns take in: a title, a county, a running head's capitals
    ("OF THE SENATE Riley"), an ordinal of a session's name."""
    words = n.replace("’", "'").split()
    while len(words) > 1 and re.fullmatch(r"[A-Z]{2,}", words[0]):  # a running head's words
        words = words[1:]
    while words and words[0].strip(".,") in _STOP | set(_COUNTIES):
        words = words[1:]
    while words and words[-1].strip(".,") in _STOP | set(_COUNTIES) and words[-1] not in ("Jr.", "Sr."):
        words = words[:-1]
    name = " ".join(words).strip(" ,")
    # a fragment, not a name: "IL", "Hon", a session's words in capitals
    if re.fullmatch(r"[A-Z]{1,3}|Hon|(?:[A-Z]+\s*)+", name) and not re.fullmatch(r"[A-Z][a-z].*", name):
        return ""
    return name


def sentences(text: str) -> list[str]:
    """A page's sentences, its lines joined and words broken at a line's end mended."""
    t = re.sub(r"(?<=[a-z])-\s+(?=[a-z])", "", re.sub(r"\s+", " ", text))
    return [
        s.strip()
        for s in re.split(
            r"(?<!\bMr)(?<!\bMrs)(?<!\bNo)(?<!\bDr)(?<!\bSt)(?<!\bGeo)(?<!\bWm)(?<!\bJas)(?<!\bChas)(?<!\bThos)"
            r"(?<!\bJno)(?<!\bRobt)(?<!\bJos)(?<!\bSaml)(?<!\bEdw)(?<!\bJr)(?<!\b[A-Z])\.\s+(?=[A-Z*])",
            t,
        )
        if s.strip()
    ]


# a seat filled: one appointed to fill a vacancy or succeed a member
_FILLED = re.compile(
    r"appoint\w*\b.{0,250}?\b(?:to\s+fill|to\s+succeed|vacanc|unexpired\s+term|in\s+place\s+of)|"
    r"\b(?:to\s+fill|to\s+succeed)\b.{0,120}?\bappoint"
)
_NOT_A_SEAT = re.compile(
    r"\b(?:[Cc]ommittee|[Cc]ouncil|[Cc]onferees?|FCC|[Cc]onference|[Pp]ost\s+[Aa]uditor|[Vv]eterinarian|"
    r"Speaker\s+Pro\s+Tempore|as\s+[Cc]hairman|[Ss]ergeant|[Cc]ommission(?!er)|"
    # a board the governor fills ("the Arizona Development Board", 1957 Senate), not a board of supervisors
    r"[Bb]oard\b(?!\s+of\s+[Ss]upervisors))"
)
_A_SEAT = re.compile(
    r"[Bb]oard\s+of\s+[Ss]upervisors|unexpired\s+(?:term|portion)|credentials|[Ll]egislative\s+[Dd]istrict|"
    r"member\s+from|as\s+a\s+(?:State\s+)?(?:Senator|Representative)|(?:his|her)\s+seat"
)
_FILLS = re.compile(
    r"to\s+fill|to\s+succeed|vacanc|unexpired|[Bb]oard\s+of\s+[Ss]upervisors|as\s+a\s+(?:State\s+)?(?:Senator|Representative)"
)
# a member who left: a resignation, death or expulsion of a Senator, Representative or member
_LEFT_SEAT = re.compile(r"\bresign|\bdeceased\b|\bdied\b|\bdeath\b|\bexpel|\bexpulsion\b")
_A_MEMBER = re.compile(r"\b(?:Senator|Representative|member\s+of\s+(?:this|the)\s+(?:House|Senate)|(?:his|her)\s+seat)\b")


# a page that reports on new members' credentials or oath: its list's lines need not name the House or Senate
_SEAT_PAGE = re.compile(
    r"credentials|Suffrage\s+and\s+Elections|entitled\s+to\s+(?:his|her|their)\s+seats?|oath\s+of\s+office", re.I
)


# a member's wife spoken of: "the death of Mrs. Hinton, the wife of the Honorable A. E. Hinton" (1929 House), "the
# death of Mrs. James Minotto" (1943 Senate), "Commemorative of Mrs. Chas. R. Waters, Deceased" (1919 House)
_WIFE = re.compile(r"\b(?:wife|widow)\s+of\b|Commemorative\s+of\s+Mrs\.", re.I)


def _a_wife(s: str, m: re.Match) -> bool:
    """Whether the leaver ``m`` read from ``s`` is a member's wife, not the member: printed "Mrs." where the sentence
    speaks of a wife or widow, or the words "wife of" or "widow of" stand just before the name."""
    title = s[m.start() : m.start("n")]
    before = s[max(0, m.start("n") - 40) : m.start("n")]
    return bool(re.search(r"\bMrs\.?", title) and _WIFE.search(s)) or bool(
        re.search(r"\b(?:wife|widow)\s+of\s+(?:the\s+)?\S*\s*$", before)
    )


def read_sentence(s: str, seat_page: bool = False) -> dict | None:
    """The change a sentence names, if it names one: {left: [names], successors: [names], how, where, left_date}. A
    seat filled ("appointed ... to fill the vacancy caused by the resignation of", a credentials report on one so
    appointed), or a member who left ("the resignation of Senator Dougherty")."""
    if not _LEGISLATIVE.search(s) and not seat_page:
        return None
    filled = bool(_FILLED.search(s)) or (seat_page and bool(re.search(r"\bto\s+succeed\b", s)))
    if _NOT_LEGISLATIVE.search(s) and not re.search(r"credentials|[Bb]oard\s+of\s+[Ss]upervisors|\bseat\b", s):
        return None
    if not filled and not (_LEFT_SEAT.search(s) and _A_MEMBER.search(s)):
        return None
    # a committee's or an office's place filled or left, not a seat: "Senator Connor appointed, vice Senator Hill" on
    # a standing committee, "Preble appointed to replace Grace" on a conference committee, a post auditor; "Senator
    # Hechtman resigned as a member of the special committee", "Representative Goodwin's resignation as Chairman of the
    # Appropriations Committee" (1912, 1982): no seat changed hands, whether or not anyone is named to the place
    if _NOT_A_SEAT.search(s) and not _A_SEAT.search(s):
        return None
    left = [
        n
        for rx in (_LEFT, _LEFT_POSSESSIVE, _LEFT_WAS)
        for m in rx.finditer(s)
        if (n := clean_name(m.group("n"))) and not _a_wife(s, m)
    ]
    left = list(dict.fromkeys(left))
    succ = []
    if filled:
        for rx in _SUCCESSOR:
            for m in rx.finditer(s):
                # a name before "appointed" only where the words after it fill the seat
                after = re.split(r"\*|\bappointed\b", s[m.end() : m.end() + 160])
                if rx is _BEFORE_APPOINTED and not _FILLS.search(
                    after[1] if len(after) > 1 and not after[0].strip() else after[0]
                ):
                    continue
                succ.append(clean_name(m.group("n")))
    succ = [n for n in dict.fromkeys(succ) if n and n not in left]
    if not left and not succ:
        return None
    how = next((v for k, v in _HOW if re.search(k, s, re.I)), "")
    # how the first one named left, read beside the name first ("... of Elijah Allen (deceased). James B. Phillips
    # ... of Jack Hays, resigned", 1953 House): the sentence's word only where none stands by it
    hows = []
    for n in left:
        at = s.find(n)
        near = s[at + len(n) : at + len(n) + 30] if at >= 0 else ""
        hows.append(next((v for k, v in _HOW if re.search(k, near, re.I)), how))
    how = hows[0] if hows else how
    where = _WHERE.search(s)
    # each successor's own county or district, the first named after the name ("Paul C. Keefe, appointed by the Board
    # of Supervisors of Yavapai County ..., and Daniel E. Rienhardt, appointed by the Board of Supervisors of Gila
    # County", 1934 Senate)
    wheres = []
    for n in succ:
        at = s.find(n)
        w = _WHERE.search(s, at + len(n), at + len(n) + 160) if at >= 0 else None
        wheres.append(normal_where(w.group("w")) if w else "")
    ld = _LEFT_DATE.search(s)
    ad = _APPOINTED_DATE.search(s)
    # the day of an appointment the sentence prints though it names no successor ("appointed by Maricopa County Board
    # of Supervisors on 4/19 to fill unexpired term of Nancy K. Wessel", 1993: an index entry whose name heads it)
    seat_appointed = (iso(ad.group("d") or ad.group("d2")) or ad.group("d") or "") if ad else ""
    ad = ad if succ else None
    district = re.search(r"\b[Dd]istrict\s+(?:No\.\s*)?(\d+)\b", s)
    return {
        "hows": hows,
        "wheres": wheres,
        "appointed_date": (iso(ad.group("d") or ad.group("d2")) or ad.group("d") or "") if ad else "",
        "left": left,
        "successors": succ,
        "how": how,
        "where": normal_where(where.group("w")) if where else "",
        "seat_appointed": seat_appointed,
        "district": f"District {district.group(1)}" if district else "",
        "left_date": iso(ld.group("d")) if ld else "",
    }


def _parts(s: str) -> list[str]:
    """A sentence listing several appointments ("Peter Riley, appointed ... of C. C. Olney; Paul C. Keefe, appointed
    ... of John F. Connor"), one part each."""
    parts = [p for p in re.split(r";\s+", s) if p.strip()]
    return parts if sum(1 for p in parts if re.search(r"appoint", p)) > 1 else [s]


def short_date(printed: str, year: int) -> str:
    """ "1/22" in a 1991 journal -> 1991-01-22; "12/20/85" -> 1985-12-20; a full date as ``iso``; else ""."""
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", printed):
        return printed
    if m := re.fullmatch(r"(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2}|\d{4}))?", printed):
        mo, d = int(m.group(1)), int(m.group(2))
        y = int(m.group(3)) if m.group(3) else year
        y = y + 1900 if y < 100 else y
        return f"{y:04d}-{mo:02d}-{d:02d}" if 1 <= mo <= 12 and 1 <= d <= 31 else ""
    return iso(printed)


def iso(printed: str) -> str:
    m = re.match(r"([A-Z][a-z]+)\.?\s+(\d{1,2}),?\s*(\d{4})", printed)
    if not m or m.group(1) not in MONTHS:
        return ""
    return f"{m.group(3)}-{MONTHS.index(m.group(1)) + 1:02d}-{int(m.group(2)):02d}"


def normal_where(w: str) -> str:
    """ "Yavapai county" -> "Yavapai"; "Legislative District 17" / "district No. 1" -> "District 17"."""
    if m := re.search(r"[Dd]istrict\s+(?:No\.\s*)?(\d+[A-Z]?)", w):
        return f"District {m.group(1)}"
    if "Santa Cruz" in w:
        return "Santa Cruz"
    return next((x for x in re.findall(r"[A-Z][a-z]+", w) if x in _COUNTIES), "")


# --- journals, their pages, and each page's day and session


def journals(manifest: Path, years: range = range(1912, 1997)) -> list[dict]:
    """Every House, Senate and joint journal of ``years`` the manifest lists, with where its text is: the OCR cache,
    else a held PDF's text layer (the manifest's "held:" note)."""
    out = []
    with manifest.open(encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            if "journal" not in r["kind"] or int(r["year"]) not in years:
                continue
            kind = r["kind"]
            chamber = "house" if kind.startswith("house") else "senate" if kind.startswith("senate") else None
            held = (r.get("note") or "").removeprefix("held:").strip() if (r.get("note") or "").startswith("held:") else ""
            out.append({"node": r["node_id"], "year": int(r["year"]), "chamber": chamber, "title": r["title"], "held": held})
    return out


def pages(j: dict, ocr_dir: Path = OCR_DIR) -> Iterable[tuple[int, str]]:
    d = ocr_dir / j["node"]
    if d.is_dir():
        for p in sorted(d.glob("p*.txt")):
            if re.fullmatch(r"p\d+", p.stem):
                yield int(p.stem[1:]), p.read_text(encoding="utf-8", errors="replace")
    elif j["held"] and Path(j["held"]).exists():
        import pymupdf

        doc = pymupdf.open(j["held"])
        for i in range(doc.page_count):
            yield i + 1, str(doc[i].get_text())


def default_session(j: dict) -> tuple[str, str]:
    m = re.search(r"\b(\d)(?:st|nd|rd|th)\s+(RS|SS)\b", j["title"])
    if m:
        return jv._ORDINALS[int(m.group(1)) - 1], "regular" if m.group(2) == "RS" else "special"
    return "first", "special" if re.search(r"\bSS\b", j["title"]) else "regular"


def page_context(j: dict, text_pages: list[tuple[int, str]]) -> dict[int, tuple[str | None, str]]:
    """Each page's day and session: the day its head prints, or the page before's (a day runs on over a page whose
    head prints only the journal's name), none on other pages (a roster, an index, a history of bills: their dates
    are not the day they stand on); the session a head names, carried forward (a journal of two sessions, "First and
    Second Special Session", turns at the second's head)."""
    from azlex_tools.journals import journal_chapters as jc

    skip = jc.history_pages(text_pages)  # the history of bills, the index: their dates are not their pages'
    day, session, out, headed = None, default_session(j), {}, -99
    for page, text in text_pages:
        before = day
        for line in text.splitlines()[:12]:
            s = line.strip()
            if m := jv._DAY.match(s):
                day = f"{int(m.group(3)):04d}-{MONTHS.index(m.group(1).title()) + 1:02d}-{int(m.group(2)):02d}"
            elif d := jv._bare_day(s.upper().rstrip(".,"), j["year"]):
                day = d
            if (m := _SESSION_LINE.search(s)) and len(s) < 60:
                session = (m.group(1).lower(), m.group(2).lower())
        if day != before or any(jv._DAY.match(x.strip()) for x in text.splitlines()[:12]):
            headed = page
        out[page] = (day if page - headed <= 20 and page not in skip else None, jv.slug_from_year(j["year"], *session))
    return out


# --- the legislature's members


def legislature(slug: str) -> str:
    return slug.split("-legislature")[0]


def rosters(db: Path) -> dict[str, list[dict]]:
    """Legislature ("11th") -> its members of every session the index holds: name, chamber, counties, district."""
    con = sqlite3.connect(f"file:{db.resolve()}?mode=ro", uri=True)
    out: dict[str, list[dict]] = collections.defaultdict(list)
    for slug, chamber, name, counties, district in con.execute(
        "SELECT session_slug, chamber, name, counties, district FROM members WHERE year <= 1997"
    ):
        out[legislature(slug)].append(
            {"slug": slug, "chamber": chamber, "name": name, "counties": counties or "", "district": district}
        )
    return out


_SUFFIX_ANY = re.compile(r",?\s+(?:Jr|Sr|II|III|IV)\b\.?(?=,|\s|$)")
_DEGREE_ANY = re.compile(r",?\s*\b(?:M\.\s?D|Ph\.\s?D|D\.\s?D\.\s?S)\b\.?")


def _plain(name: str) -> str:
    """A printed name as the matcher compares it: accents folded ("Terán", "Quiñonez", "Luna-Nájera"), a hyphen a
    space ("Stahl-Hamilton" as "Stahl Hamilton"), the parenthesis, degree and generation off ("Robert Clark Cannell,
    M.D.", "Funkhouser III, David"), and "Surname, Given" turned about, a surname of two words or capitals too
    ("Young Wright, Nancy", "TERÁN, Raquel", "Giss, Harold C.")."""
    n = "".join(ch for ch in unicodedata.normalize("NFKD", name) if not unicodedata.combining(ch)).replace("’", "'")
    n = _SUFFIX_ANY.sub("", _DEGREE_ANY.sub("", re.sub(r"\([^)]*\)", " ", n)))
    n = re.sub(r"\s+", " ", n).strip(" ,")
    if "," in n and (given := n.split(",", 1)[1].strip()):
        n = f"{given} {n.split(',', 1)[0].strip()}"
    return n.replace("-", " ")


def _key(name: str) -> tuple[str, str]:
    name = _plain(name)
    w = [x for x in name.replace(".", ". ").split() if x]
    w = [x for x in w if x.strip(".") not in ("Mr", "Mrs", "Miss", "Dr", "Hon", "Senator", "Representative")]
    return (w[-1].lower().strip(".,") if w else "", w[0][0].lower() if len(w) > 1 else "")


def given_agree(a: str, b: str) -> bool:
    """Whether two printed names' first given names agree: the same initial where both print one, or the one name
    read a letter apart by the OCR ("Rlijah Allen" for Elijah, the 1953 roster). Never a wife or widow printed by her
    husband's initials against a name without "Mrs." ("Mrs. W. G. Rosenbaum", the 1949 roster's, is not W. G.
    Rosenbaum, who died before it was printed)."""
    if _mrs(a) != _mrs(b) and (_wife_form(a) or _wife_form(b)):
        return False
    ga, gb = _given(a)[1], _given(b)[1]
    if not ga or not gb:
        return True
    x, y = fold_name(ga[0]), fold_name(gb[0])
    if not x or not y or x[:1] == y[:1]:
        return True
    # a nickname one side prints in quotes as the other's given name ('Franklin "Jake" Lars Flake' / "Flake, Jake")
    if y in {fold_name(n) for n in _nicks(a)} or x in {fold_name(n) for n in _nicks(b)}:
        return True
    return len(x) >= 4 and len(y) >= 4 and difflib.SequenceMatcher(None, x, y).ratio() >= 0.8


def _mrs(name: str) -> bool:
    return bool(re.search(r"\bMrs\b", name))


def _wife_form(name: str) -> bool:
    """A woman printed by her husband's initials: "Mrs. W. G. Rosenbaum"."""
    given = _bare_given(name)
    return _mrs(name) and bool(given) and all(len(g) == 1 for g in given)


def _initials(name: str) -> list[str]:
    return [g[0] for g in _bare_given(name)]


def _nicks(name: str) -> set[str]:
    """The nicknames a name prints in quotes ('Franklin "Jake" Lars Flake': "Jake")."""
    return {q.strip() for q in re.findall(r"[\"“”]([^\"“”]+)[\"“”]", name) if q.strip()}


def _bare_given(name: str) -> list[str]:
    """A name's given names folded, its quoted nickname left out."""
    return [g for g in (fold_name(w) for w in _given(re.sub(r"[\"“”][^\"“”]*[\"“”]", " ", name))[1]) if g]


def spellings(a: dict, b: dict) -> bool:
    """Two roster rows of one legislature that are one member printed two ways ("Pierce, Gary L." and "Pierce, Gary",
    "Thomas B. Richey" and "Richey, Thomas B", the 45th and 32nd): the same chamber and surname, the district and
    county alike where both print one, and the given names alike word for word as far as the shorter goes, never an
    initial against a name spelled out ("M. J. Francis" is not "Mrs. Mary Francis", 1931: his widow) nor a "Mrs." with
    her husband's initials against a name without it."""
    if a["chamber"] != b["chamber"] or _key(a["name"])[0] != _key(b["name"])[0]:
        return False
    if a.get("district") is not None and b.get("district") is not None and a["district"] != b["district"]:
        return False
    ca = {c.strip().lower() for c in (a.get("counties") or "").split(",") if c.strip()}
    cb = {c.strip().lower() for c in (b.get("counties") or "").split(",") if c.strip()}
    if ca and cb and not ca & cb:
        return False
    ga, gb = _bare_given(a["name"]), _bare_given(b["name"])
    if not ga or not gb or any(x != y for x, y in zip(ga, gb)):
        return False
    mrs = lambda n: bool(re.search(r"\bMrs\b", n))  # noqa: E731
    return mrs(a["name"]) == mrs(b["name"]) or not all(len(g) == 1 for g in ga + gb)


def match(name: str, roster: list[dict], chamber: str | None = None, spellings_ok: bool = True) -> dict | None:
    """The member a printed name is: same surname, and the first given names agreeing (``given_agree``); one member
    only, or one member the legislature's rosters print two ways (``spellings``: the fuller form is returned), or of
    two members the one whose given names are the name's own ("M. J. Francis" beside "Mrs. Mary Francis", 1931).
    Not ``spellings_ok``: one printed form only."""
    surname = _key(name)[0]
    found = {
        (m["name"], m["chamber"]): m
        for m in roster
        if _key(m["name"])[0] == surname and given_agree(name, m["name"]) and (chamber is None or m["chamber"] == chamber)
    }
    if len(found) == 1:
        return next(iter(found.values()))
    if not spellings_ok:
        return None
    rows = list(found.values())
    if len(rows) > 1 and all(spellings(rows[0], r) for r in rows[1:]):
        return max(rows, key=lambda r: (len(_bare_given(r["name"])), len(r["name"]), r["name"]))
    own = [r for r in rows if _bare_given(r["name"]) == _bare_given(name) and _bare_given(name)]
    if own and all(spellings(own[0], r) for r in own[1:]):
        return own[0]
    # else the one whose initials are the name's, one side printing initials only ("Milton O. Lindner, Sr." beside the
    # 1955 rosters' "M. O. (Moe) Lindner" and "M. A. (Moe) Lindner": Richards' History prints "M. O. Lindner")
    given = _bare_given(name)
    own = [
        r
        for r in rows
        if given
        and _initials(r["name"]) == _initials(name)
        and (all(len(g) == 1 for g in given) or all(len(g) == 1 for g in _bare_given(r["name"])))
    ]
    if own and all(spellings(own[0], r) for r in own[1:]):
        return own[0]
    return None


def library_nicknames(export: list[dict]) -> dict[tuple[str, str], set[str]]:
    """(surname, nickname) -> the given names the State Library's list gives a legislator of that surname known by that
    nickname (``azlibrary.read_export``): ("wieden", "gus") -> {"August"}, from 'Wieden, August "Gus" C. F.'."""
    out: dict[tuple[str, str], set[str]] = collections.defaultdict(set)
    for r in export:
        given = (r.get("given") or "").split()
        for nick in (r.get("nickname") or "").split(";"):
            if given and nick.strip():
                out[(_key(r["surname"])[0], fold_name(nick))].add(given[0])
    return out


def alternate_names(name: str, nicknames: dict[tuple[str, str], set[str]] | None = None) -> list[str]:
    """Other forms of a change's printed name to match by: a "Mrs." form it prints in parentheses ("Josephine Bailey
    (Mrs. Weldon Bailey)", the 22nd Legislature's roster's "Mrs. Weldon Bailey"), and the given name the State
    Library's list gives the nickname it uses, where the list has one legislator of the surname known by it ("Gus
    Wieden": "August Wieden")."""
    out = [m.strip() for m in re.findall(r"\((Mrs\.\s+[^)]+)\)", name)]
    surname, given = _given(name)
    if nicknames and given:
        fulls = nicknames.get((surname, fold_name(given[0])), set())
        if len(fulls) == 1:
            out.append(" ".join([next(iter(fulls)), *given[1:], _plain(name).split()[-1]]))
    return out


def page_names(c: dict, name: str, pages_dir: Path) -> list[str]:
    """The other names ("Other Known Names") the State Library's pages a change cites give ("Person/519": Lowell S.
    Gleason's, "Mike Gleason", as the 43rd Legislature's rosters print him), those of ``name``'s surname. The pages
    are a build input outside git (``persons.PAGES``): none where they are not held."""
    from azlex_tools.people import azlibrary_page

    surname, out = _key(name)[0], []
    for _, node, _ in c.get("refs") or []:
        for lid in re.findall(r"Person/(\d+)", node or ""):
            page = pages_dir / f"{lid}.html"
            if page.exists():
                names = azlibrary_page.parse(page.read_text(encoding="utf-8", errors="replace")).other_names
                out += [n for n in names if _key(n)[0] == surname]
    return out


def widow_of(successor: str, left: str) -> str:
    """The form a roster may print a successor in who took her husband's seat: "Mrs." and his name, where she has
    his surname and the change names him without "Mrs." ("Edwynne C. (Polly) Rosenbaum", who succeeded W. G.
    Rosenbaum in 1949: the 19th Legislature's rosters print "Mrs. W. G. Rosenbaum"); "" otherwise."""
    if not successor or not left or _mrs(left) or _key(successor)[0] != _key(left)[0]:
        return ""
    return f"Mrs. {bare_name(left)}"


CLOSE_SURNAME = 0.85  # "Liberman" / "Lieberman" 0.94, "Peshlaki" / "Peshlakai" 0.93, "Liguori" / "LIGOURI" 0.86


def close_match(
    name: str, roster: list[dict], chamber: str, district: int | None, county: str, not_ids: Iterable[int] = ()
) -> dict | None:
    """The member a change's name means where its spelling and the roster's differ by a letter or two ("Aaron
    Liberman" for Aaron Lieberman, the 2022 House journal's footnote): of the chamber's members in the seat (the
    district, else the county), not the change's other side (``not_ids``), those whose surname is close
    (``CLOSE_SURNAME``) and whose first given name agrees (``given_agree``), where they are one member (``spellings``).
    None where no seat is known, or none or two members fit."""
    if not name or not chamber or (district is None and not county):
        return None
    surname = _key(name)[0]
    if len(surname) < 4:
        return None
    skip = set(not_ids)
    found = [
        r
        for r in roster
        if r["chamber"] == chamber
        and r["id"] not in skip
        and (r.get("district") == district if district is not None else county in (r.get("counties") or ""))
        and difflib.SequenceMatcher(None, surname, _key(r["name"])[0]).ratio() >= CLOSE_SURNAME
        and given_agree(name, r["name"])
    ]
    rows = list({r["name"]: r for r in found}.values())
    if not rows or not all(spellings(rows[0], r) for r in rows[1:]):
        return None
    return max(rows, key=lambda r: (len(_bare_given(r["name"])), len(r["name"]), r["name"]))


# --- the changes


# a resolution on a member's death ("A Concurrent Resolution on the death of the Honorable Dr. Charles W. Sechrist",
# 1965 Senate): its sentences tell the member's life ("was appointed to the Twenty-sixth Legislature to fill a vacancy
# caused by the death of the elected Representative"), not a seat filled now
_MEMORIAL = re.compile(
    r"(?:resolution|memorial)\W+(?:\w+\W+){0,6}?(?:on|upon)\s+the\s+death\s+of\s+(?:the\s+)?(?:honorable\s+)?"
    r"(?:dr\.\s+)?(?:(?:representative|senator)\s+)?(?P<n>[a-z][\w.'’ ]{2,80}?)\s*"
    # the name ends at a comma or quote, "was"/"who", "of" (his county), or a sentence's end: a period after a word (not
    # an initial, "Mrs." or "Jr.") before a word in capitals or one that opens a sentence ("on the death of
    # Representative Harold Giss. WHEREAS, ...", "Senator Frank Lee. The ...")
    r"(?:[,\"”]|\s+was\b|\s+who\b|\s+of\b|$|(?<=(?-i:[a-z]{2}))(?<!\bmr)(?<!\bmrs)(?<!\bdr)(?<!\bjr)(?<!\bsr)\.\s+"
    r"(?=(?-i:[A-Z]{2,}|(?:The|Whereas|He|She|His|Her|In|Be|Now)\b)))",
    re.I | re.M,
)


def memorial_names(text: str) -> list[str]:
    """The names of the members a page's resolutions on a death speak of, as printed ("Charles W. Sechrist"; "John
    Smith" and "Jane Doe" of "the Honorable John Smith and the Honorable Jane Doe")."""
    joined = re.sub(r"\s+", " ", re.sub(r"(?<=\w)-\s*\n\s*(?=\w)", "", text))  # "Reso-\nlution"
    out = []
    for m in _MEMORIAL.finditer(joined):
        for n in re.split(r"\s+and\s+(?:the\s+)?(?:honorable\s+)?(?:dr\.\s+)?", m["n"], flags=re.I):
            if n := n.strip(" .,"):
                out.append(n)
    return out


def memorial_subjects(text: str) -> set[str]:
    """The surnames of the members a page's resolutions on a death speak of."""
    return {n.split()[-1].strip(".,").lower() for n in memorial_names(text)}


def _memorial_subject(successor: str, names: list[str]) -> bool:
    """Whether a successor a sentence names is the subject of a resolution on a death: the same person, not the surname
    alone. Both must print given names that agree, and both or neither "Mrs." (a widow appointed to her husband's seat,
    "Mrs. Thelma Bollinger" beside "Bert Bollinger", or printed by his name, "Mrs. Weldon Bailey", is another person).
    A surname alone on either side is no proof: the mention is kept (a false successor can be seen and reviewed)."""
    return any(
        _key(n)[0] == _key(successor)[0]
        and _bare_given(n)
        and _bare_given(successor)
        and _mrs(n) == _mrs(successor)
        and given_agree(n, successor)
        for n in names
    )


def read_journal(j: dict, ocr_dir: Path = OCR_DIR) -> list[dict]:
    """Every sentence of a journal that names a seat changing hands, as a mention: the page, its day and session."""
    text_pages = list(pages(j, ocr_dir))
    ctx = page_context(j, text_pages)
    out = []
    memorial: list[str] = []
    for page, text in text_pages:
        seat_page = bool(_SEAT_PAGE.search(re.sub(r"\s+", " ", text)))
        # a resolution runs on to the next page: its subject stays one page more
        here = memorial_names(text)
        subjects, memorial = here + memorial, here
        for s in (part for sent in sentences(text) for part in _parts(sent)):
            if len(s) > 1200 or not (r := read_sentence(s, seat_page)):
                continue
            # a memorial's subject named as appointed, with no one named as leaving: the member's life, not a change
            if not r["left"] and any(_memorial_subject(n, subjects) for n in r["successors"]):
                continue
            day, slug = ctx[page]
            out.append({**r, "node": j["node"], "journal": j["chamber"], "year": j["year"], "page": page, "day": day,
                        "session_slug": slug, "quote": s})  # fmt: skip
    return out


def changes(mentions: list[dict], members: dict[str, list[dict]]) -> list[dict]:
    """The changes the mentions give, each once: a mention naming the one who left and the successor is a change; one
    naming only a member who left (resigned, died, expelled) or only a successor is joined to another of the same
    legislature, chamber and county or district. Names are the index's members' where one matches."""
    rows: list[dict] = []

    def chamber_of(m: dict, left: list[str], succ: list[str], roster: list[dict]) -> str | None:
        # the seat the sentence names decides ("to the House of Representatives as a member ... the seat left vacant
        # by the resignation of Neilson Brown", 1955 House: a Representative who is a Senator on the next roster);
        # else the one who left, by a whole name (a surname alone may be another member's: "Mr. Hubbard's term",
        # 1977 House, Keith W. Hubbard, not Senator Arthur J. Hubbard); a successor may come from the other chamber
        # ("appointed Representative Jones Osborn ... to succeed him", 1973 Senate)
        if named := seat_chamber(m["quote"]):
            return named
        for n in left:
            if _bare_given(n) and (hit := match(n, roster)):
                return hit["chamber"]
        if m["journal"]:
            return m["journal"]
        for n in succ:
            if hit := match(n, roster):
                return hit["chamber"]
        if re.search(r"\bState\s+Senator\b|\bSenator\b|\bthe\s+Senate\b", m["quote"]) and not re.search(
            r"\bRepresentative|\bthe\s+House\b", m["quote"]
        ):
            return "senate"
        if re.search(r"\bRepresentative|\bthe\s+House\b", m["quote"]) and not re.search(r"\bSenator\b", m["quote"]):
            return "house"
        return m["journal"]

    for m in mentions:
        roster = members.get(legislature(m["session_slug"]), [])
        succ = list(m["successors"])
        # a member of the legislature, not a memorial's: checked where the sentence names no successor (a member
        # appointed mid-legislature who then resigns is on no roster: C. C. Olney, 1933-34)
        left = (
            m["left"]
            if succ
            else [
                n
                for n in m["left"]
                if match(n, roster) and (_bare_given(n) or surname_match(n, roster, seat_chamber(m["quote"]) or m["journal"], m))
            ]
        )
        # a leaver on no roster of the legislature (a roster printed after the session names the successor in the
        # seat: Harold C. Giss, died 1973, the 31st's roster lists Jones Osborn): kept only if an arrival on the same
        # page joins it (``merge``), so a memorial of a former member is not taken for a change
        provisional = not succ and not left and bool(m["left"]) and bool(re.search(r"\b(?:Senator|Representative)\b", m["quote"]))
        if provisional:
            left = m["left"][:1]
        if not left and not succ:
            continue
        if not left and not re.search(r"appoint|credentials|oath|succeed|unexpired|vacanc", m["quote"]):
            continue
        chamber = chamber_of(m, left, succ, roster)
        for i in range(max(len(left), len(succ), 1)):
            lv = left[i] if i < len(left) else ""
            sc = succ[i] if i < len(succ) else ""
            if not lv and not sc:
                continue
            lm = (match(lv, roster, chamber) if _bare_given(lv) else surname_match(lv, roster, chamber, m)) if lv else None
            sm = match(sc, roster, chamber) if sc else None
            appointed = short_date(m.get("appointed_date", ""), m["year"]) if sc else ""
            # from 1967 the seat is a district: the district the sentence names over the county ("appointed by
            # Maricopa County Board of Supervisors ... of Nancy K. Wessel ... State Representative of District 19")
            district_where = m.get("district", "") if m["year"] >= DISTRICTS_FROM else ""
            # a page's day is no seating day where the appointment came after it (a member's note in the back matter)
            seated = m["day"] if sc and m["day"] and not (appointed and appointed > m["day"]) else ""
            rows.append(
                {
                    "session_slug": m["session_slug"],
                    "chamber": chamber or "",
                    "where": dict(zip(m["successors"], m.get("wheres") or [])).get(sc)
                    or (m["where"] if m["where"].startswith("District") else district_where or m["where"])
                    or (lm or sm or {}).get("counties", "")
                    or "",
                    "left": (lm or {}).get("name") or lv,
                    "how": dict(zip(m["left"], m.get("hows") or [])).get(lv, m["how"]) if lv else "",
                    "left_date": m["left_date"],
                    "successor": (sm or {}).get("name") or sc,
                    "seated_date": seated,
                    "appointed_date": appointed,
                    "node": m["node"],
                    "page": m["page"],
                    "quote": m["quote"],
                    "matched": f"{'left' if lm else ''}{'+' if lm and sm else ''}{'successor' if sm else ''}",
                    "provisional": provisional,
                    "_appointed": short_date(m.get("seat_appointed", ""), m["year"]),
                    "_year": m["year"],
                }
            )
    return merge(rows)


# the seat's chamber as a sentence names it: "appointed ... as a State Senator", "Resigned ... as Representative from
# District 21" (1977 House), "appointed ... to the House of Representatives as a member of the legislature" (1955)
_SEAT_CHAMBER = re.compile(
    r"\bas\s+(?:a\s+)?(?:State\s+)?(?P<a>Senator|Representative)\b|\bto\s+the\s+(?P<b>House\s+of\s+Representatives|"
    r"Senate)\s+as\s+a\s+member\b"
)


def seat_chamber(quote: str) -> str | None:
    """The chamber of the seat a sentence names (``_SEAT_CHAMBER``), where it names one only."""
    got = {"senate" if (x.group("a") or x.group("b")).startswith("Sen") else "house" for x in _SEAT_CHAMBER.finditer(quote)}
    return got.pop() if len(got) == 1 else None


def surname_match(name: str, roster: list[dict], chamber: str | None, m: dict) -> dict | None:
    """The member a leaver printed by surname alone is ("Mr. Hubbard's term", "Senator Slipher resigned"): of the
    chamber's members of the surname in the mention's session (else in its legislature: a session's roster may print
    the successor in the seat), those in the county or district the sentence names where it names one; one member
    only, else none (the 1977 House's Keith W. Hubbard is on no roster of the 33rd Legislature: not Senator Arthur J.
    Hubbard). No chamber, none."""
    if not chamber:
        return None
    surname = _key(name)[0]
    rows = [r for r in roster if r["chamber"] == chamber and _key(r["name"])[0] == surname]
    rows = [r for r in rows if r.get("slug") == m.get("session_slug")] or rows
    where = m.get("where") or ""
    if d := re.fullmatch(r"District (\d+)[A-Z]?", where):
        rows = [r for r in rows if r.get("district") is None or str(r["district"]) == d.group(1)]
    elif where:
        rows = [r for r in rows if not r.get("counties") or where in r["counties"]]
    if not rows or not all(r["name"] == rows[0]["name"] or spellings(rows[0], r) for r in rows[1:]):
        return None
    hit = match(name, roster, chamber)  # the form the legislature's rosters print fullest, where it is this member
    if hit and (hit["name"] == rows[0]["name"] or spellings(hit, rows[0])):
        return hit
    return max(rows, key=lambda r: (len(_bare_given(r["name"])), len(r["name"]), r["name"]))


def _same(a: str, b: str) -> bool:
    return bool(a and b) and _key(a) == _key(b) or (bool(a and b) and _key(a)[0] == _key(b)[0])


def _one_person(a: str, b: str) -> bool:
    """The same surname and first given names that agree (``_same`` takes the surname alone)."""
    return _same(a, b) and given_agree(a, b)


DISTRICTS_FROM = 1967  # legislative districts, not counties, are the seats from the 28th Legislature (1967) on


def _one_seat(a: dict, b: dict) -> bool:
    """Whether a leave alone and an arrival alone are one seat's change: the same county before 1967; from 1967 the
    same district, never a county alone (Maricopa County had many districts: Nancy Wessel of District 19 and Barry Wong,
    appointed to District 18 in Jane Dee Hull's place, 1993), or the same day of appointment the two print, their
    districts not two ("appointed ... on 4/19 to fill unexpired term of Nancy K. Wessel" and "David L. Eberhart
    appointed ... on 4/19 to fill vacancy")."""
    wa, wb = a["where"], b["where"]
    if min(a.get("_year") or 0, b.get("_year") or 0) < DISTRICTS_FROM:
        return bool(wa and wa == wb)
    if wa.startswith("District") and wa == wb:
        return True
    two_districts = wa.startswith("District") and wb.startswith("District") and wa != wb
    da, db = a.get("appointed_date") or a.get("_appointed"), b.get("appointed_date") or b.get("_appointed")
    return bool(da and da == db and re.fullmatch(r"\d{4}-\d{2}-\d{2}", da)) and not two_districts


def merge(rows: list[dict]) -> list[dict]:
    """One row a change: mentions of the same seat (legislature, chamber, the one who left or the successor) joined,
    the earliest seating day kept, each source cited."""
    out: list[dict] = []
    for r in sorted(rows, key=lambda r: (r["session_slug"], r["seated_date"] or "9999", r["page"])):
        hit = None
        for o in out:
            if legislature(o["session_slug"]) != legislature(r["session_slug"]) or (
                o["chamber"] and r["chamber"] and o["chamber"] != r["chamber"]
            ):
                continue
            if (_same(o["left"], r["left"])) or (_same(o["successor"], r["successor"])):
                hit = o
                break
            # a leave alone and an arrival alone of the same seat: the same county or district, or the same page
            one_each = (o["left"] and not o["successor"] and r["successor"] and not r["left"]) or (
                o["successor"] and not o["left"] and r["left"] and not r["successor"]
            )
            if one_each:
                same_page = (o["node"], o["page"]) == (r["node"], r["page"])
                if same_page or _one_seat(o, r):
                    hit = o
                    break
        if hit is None:
            out.append({**r, "sources": [(r["node"], r["page"], r["quote"])], "disagree": []})
            continue
        for k in ("left", "how", "left_date", "successor", "where", "chamber", "appointed_date"):
            if not hit[k] and r[k]:
                hit[k] = r[k]
            elif hit[k] and r[k] and k in ("left_date",) and hit[k] != r[k]:
                hit["disagree"].append(f"{k}: {hit[k]} / {r[k]} (p. {r['page']})")
        if r["seated_date"] and (not hit["seated_date"] or r["seated_date"] < hit["seated_date"]):
            hit["seated_date"] = r["seated_date"]
        # a district over a county from 1967 (an arrival's "Maricopa County Board of Supervisors", a leave's "District
        # 18"), and each side matched where either mention matched it
        if r["where"].startswith("District") and not hit["where"].startswith("District") and r.get("_year", 0) >= DISTRICTS_FROM:
            hit["where"] = r["where"]
        sides = {x for x in (hit["matched"] + "+" + r["matched"]).split("+") if x}
        hit["matched"] = "+".join(x for x in ("left", "successor") if x in sides)
        hit["sources"].append((r["node"], r["page"], r["quote"]))
        hit["provisional"] = hit.get("provisional") and r.get("provisional")
    return [o for o in out if not (o.get("provisional") and not o["successor"])]


# --- other sources


TRACKED = SOURCES_DIR / "journals.tsv"
# changes a human reviewer read from a journal where the journals' reading has none (the journal's, a reviewed ref)
HUMAN_REVIEW = SOURCES_DIR / "human_review.tsv"


def other_sources(folder: Path = SOURCES_DIR) -> list[dict]:
    """The rows another source gives (``data/member_changes/*.tsv`` but this module's own ``journals.tsv``: Richards'
    History), each with its file."""
    out = []
    for f in sorted(folder.glob("*.tsv")):
        if f.name in (TRACKED.name, HUMAN_REVIEW.name):
            continue
        lines = [x for x in f.read_text(encoding="utf-8").splitlines() if x and not x.startswith("#")]
        for r in csv.DictReader(lines, delimiter="\t"):
            out.append({**r, "file": f.name})
    return out


def compare(rows: list[dict], others: list[dict]) -> list[str]:
    """Where another source and the journals give the same change, the fields that disagree; and the other source's
    changes the journals do not give."""
    notes = []
    for o in others:
        hit = next(
            (
                r
                for r in rows
                if legislature(r["session_slug"]) == legislature(o["session_slug"])
                and (_same(r["left"], o["left"]) or _same(r["successor"], o["successor"]))
            ),
            None,
        )
        if hit is None:
            notes.append(f"{o['file']}: {o['left']} -> {o['successor']} ({o['session_slug']}): not in the journals read")
            continue
        for k, ok in (("left", "left"), ("successor", "successor"), ("how", "how"), ("left_date", "left_date"),
                      ("seated_date", "seated_date"), ("chamber", "chamber")):  # fmt: skip
            a, b = hit.get(k) or "", o.get(ok) or ""
            if a and b and (k in ("left", "successor") and not _same(a, b) or k not in ("left", "successor") and a != b):
                notes.append(f"{o['file']}: {o['left']} -> {o['successor']}: {k} {b!r} there, {a!r} in the journals")
        hit.setdefault("also", []).append(o["file"])
    return notes


COLUMNS = ["session_slug", "chamber", "where", "left", "how", "left_date", "successor", "appointed_date", "seated_date",
           "node", "page", "quote", "uncertain"]  # fmt: skip


def uncertain(r: dict) -> str:
    why = []
    if "left" not in r["matched"] and r["left"]:
        why.append("the one who left not matched to the roster")
    if "successor" not in r["matched"] and r["successor"]:
        why.append("the successor not matched to the roster")
    if not r["left"]:
        why.append("who left not read")
    if not r["successor"]:
        why.append("no successor read")
    if r["successor"] and not r["seated_date"]:
        why.append("seating day not read")
    why += r.get("disagree", [])
    return "; ".join(why)


def write_tsv(rows: list[dict], path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(COLUMNS)
        for r in sorted(rows, key=lambda r: (r["session_slug"], r["chamber"], r["seated_date"] or r["left_date"])):
            src = r["sources"][0]
            w.writerow([r["session_slug"], r["chamber"], r["where"], r["left"], r["how"], r["left_date"],
                        r["successor"], r.get("appointed_date", ""), r["seated_date"], src[0], "; ".join(str(s[1]) for s in r["sources"]),
                        re.sub(r"\s+", " ", src[2])[:400], uncertain(r)])  # fmt: skip


TRACKED_COLUMNS = ["session_slug", "chamber", "county", "where", "left", "how", "left_date", "successor",
                   "appointed_date", "seated_date", "node_id", "pages", "certainty"]  # fmt: skip
TRACKED_HEADER = """\
# Mid-session member changes, 1912-1996, read from the House and Senate journals (Arizona Memory Project items, their
# Tesseract OCR) by azlex_tools.journals.member_changes: facts and pages only.
# Rebuild: uv run python -m azlex_tools.journals.member_changes data/research/azmemory_manifest/manifest_2026-11-19.tsv \\
#   --db dist/azlex.sqlite --tracked data/member_changes/journals.tsv
# Columns: session_slug = the session the change is recorded in (the successor's seating, else the leave). chamber.
# county = the seat's county where the journal names one; where = the county or "District N" as named. left = the
# member who left (the index's members' name where one matches), how = resigned, died or expelled (blank: not read),
# left_date. successor, appointed_date (as the journal prints it, made a date), seated_date (the day page's date the
# change stands on). node_id, pages = the journal and its scan pages. certainty = "journal", or "uncertain: " and why.
"""


def write_tracked(rows: list[dict], path: Path = TRACKED) -> None:
    """The tracked file the index reads: no text of the journals, the facts and their pages."""
    lines = [TRACKED_HEADER.rstrip("\n"), "\t".join(TRACKED_COLUMNS)]
    for r in sorted(rows, key=lambda r: (r["session_slug"], r["chamber"], r["seated_date"] or r["left_date"], r["left"])):
        why = uncertain(r)
        where = r["where"]
        lines.append(
            "\t".join(
                [
                    r["session_slug"],
                    r["chamber"],
                    "" if where.startswith("District") else where.split(",")[0],
                    where,
                    r["left"],
                    r["how"],
                    r["left_date"],
                    r["successor"],
                    r.get("appointed_date", ""),
                    r["seated_date"],
                    r["sources"][0][0],
                    "; ".join(dict.fromkeys(str(x[1]) for x in r["sources"])),
                    f"uncertain: {why}" if why else "journal",
                ]  # fmt: skip
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# --- the sources read together, for the index


def load(folder: Path = SOURCES_DIR) -> list[dict]:
    """Every source's rows (``journals.tsv``, ``richards.tsv``), each with its source: "journal" or the file's stem. A
    change a human reviewer read from a journal (``human_review.tsv``) is the journal's, its ``basis`` the reviewed
    ref ``combine`` adds."""
    out = []
    for f in sorted(folder.glob("*.tsv")):
        lines = [x for x in f.read_text(encoding="utf-8").splitlines() if x and not x.startswith("#")]
        source = "journal" if f.name in (TRACKED.name, HUMAN_REVIEW.name) else f.stem
        for r in csv.DictReader(lines, delimiter="\t"):
            out.append({k: (v or "").strip() for k, v in r.items()} | {"source": source})
    return out


def legislature_of(slug: str) -> str:
    return slug.split("-")[0]


# the 2007-2025 journals' footnotes (azleg_journals) last: they fill what the State Library's rows lack (a date, a
# successor) and add the changes it has none of, its districts and sessions kept
SOURCE_RANK = {"journal": 0, "richards": 1, "azlibrary": 2, "azleg_journals": 3}  # one not named ranks with Richards


_FIELDS = ("left", "how", "left_date", "successor", "seated_date", "county", "appointed_date")


def _two_changes(a: dict, b: dict) -> bool:
    """Two rows of one surname that are two changes, not one: both name a successor, not the same person, and the
    leavers' first given names begin with different letters, neither a "Mrs." (Richards' History, the 10th
    Legislature's 1st special session: "Renz L. Jennings" resigned, Rose F. Godfrey appointed; "J. F. Jennings" died,
    Charles Jennings appointed)."""
    if not (a.get("successor") and b.get("successor")) or _same(a["successor"], b["successor"]):
        return False
    la, lb = a.get("left") or "", b.get("left") or ""
    ga, gb = _bare_given(la), _bare_given(lb)
    return bool(ga and gb) and ga[0][0] != gb[0][0] and not (_mrs(la) or _mrs(lb))


def combine(rows: list[dict]) -> list[dict]:
    """One change from each source's rows of the same seat (legislature, chamber, the one who left or the successor;
    not two changes of one surname, ``_two_changes``): the journal's facts first, another source's where the journal
    has none; where they differ, the journal's, with the other's value said ("disagree": [(field, value, source)]).
    Which row gave each kept value, and each other value, is kept for the note's words (``_from``, ``_said``: (source,
    node_id)), so two journals of one source are told apart ("the 2022 House journal", "the 2021 Senate journal")."""
    out: list[dict] = []
    # the period sources first: the journal, Richards' History, then a later compilation (the State Library's pages)
    for r in sorted(rows, key=lambda r: SOURCE_RANK.get(r["source"], 1)):
        hit = next(
            (
                o
                for o in out
                if legislature_of(o["session_slug"]) == legislature_of(r["session_slug"])
                and o["chamber"] == r["chamber"]
                and (_same(o["left"], r["left"]) or _same(o["successor"], r["successor"]))
                and not _two_changes(o, r)
            ),
            None,
        )
        # a human reviewer's reading of the page (human_review.tsv): its basis a "reviewed" ref, as apply_reviewed's
        reviewed = [("reviewed", "", r["basis"])] if r.get("basis") else []
        ref = (r["source"], r.get("node_id", ""))
        if hit is None:
            out.append({**r, "sources": [r["source"]],
                        "refs": [(r["source"], r.get("node_id", ""), r.get("pages", "")), *reviewed], "disagree": [],
                        "_from": {k: ref for k in _FIELDS if r.get(k)}, "_said": {}})  # fmt: skip
            continue
        hit["sources"].append(r["source"])
        hit["refs"] += [(r["source"], r.get("node_id", ""), r.get("pages", "")), *reviewed]
        for k in _FIELDS:
            a, b = hit.get(k) or "", r.get(k) or ""
            if not a and b:
                hit[k] = b
                hit["_from"][k] = ref
            elif k in ("left", "successor") and a and b and _truncated(a) and not _truncated(b):
                hit[k] = b  # the OCR lost the surname ("J. W.", "Hubert H."): the other source's name
                hit["_from"][k] = ref
            elif k in ("left", "successor") and a and b and _fuller(a, b):
                hit[k] = b  # one person, the other source's name the fuller ("Riley" / "Peter Riley")
                hit["_from"][k] = ref
            elif a and b and a != b and not (k in ("left", "successor") and _same(a, b)):
                hit["disagree"].append((k, b, r["source"]))
                hit["_said"].setdefault((k, b), ref)
        # the leaver kept is the successor, the other source's leaver of the surname another person: the other's
        # (the 1960 Senate journal's "Bollinger" read as the roster's Mrs. Thelma Bollinger, who succeeded C. Clyde
        # Bollinger; Richards' History names him)
        a, b, s = hit.get("left") or "", r.get("left") or "", hit.get("successor") or ""
        if a and b and s and _one_person(a, s) and not _one_person(b, s) and not given_agree(a, b):
            hit["disagree"].append(("left", a, hit["_from"].get("left", ("", ""))[0]))
            hit["_said"].setdefault(("left", a), hit["_from"].get("left", ref))
            hit["left"] = b
            hit["_from"]["left"] = ref
        # a session the History names where the journal's row has only the legislature's
        if re.fullmatch(r"\d+(?:st|nd|rd|th)-legislature", hit["session_slug"]) and "session" in r["session_slug"]:
            hit["session_slug"] = r["session_slug"]
    return out


REVIEWED = SOURCES_DIR / "reviewed" / "corrections.tsv"


def apply_reviewed(changes: list[dict], path: Path = REVIEWED) -> list[dict]:
    """The reviewed corrections (``data/member_changes/reviewed/corrections.tsv``), in file order: each finds the one
    combined change of its legislature and chamber whose leaver or successor has the surname the row names (blank:
    any) and sets one field, the value it replaces kept in ``disagree`` and the basis in ``refs`` ("reviewed"). A row
    that finds no change, or two, is skipped and reported."""
    if not path.exists():
        return changes
    lines = [x for x in path.read_text(encoding="utf-8").splitlines() if x and not x.startswith("#")]
    for r in csv.DictReader(lines, delimiter="\t"):
        leg, ch = legislature_of(r["session_slug"]), r["chamber"]

        def fits(name: str, want: str) -> bool:
            return not want or bool(name) and _key(name)[0] == _key(want)[0]

        hits = [
            c
            for c in changes
            if legislature_of(c["session_slug"]) == leg
            and c["chamber"] == ch
            and fits(c.get("left") or "", r["match_left"])
            and fits(c.get("successor") or "", r["match_successor"])
            and (r["match_left"] or not c.get("left") or r["field"] != "left")  # "who left" blank: fill only an empty one
        ]
        if len(hits) != 1:
            print(f"member_changes: reviewed correction not applied ({len(hits)} changes fit): {dict(r)}", file=sys.stderr)
            continue
        c = hits[0]
        old = c.get(r["field"]) or ""
        if old and old != r["value"]:
            c.setdefault("disagree", []).append((r["field"], old, "before review"))
        c[r["field"]] = r["value"]
        c.get("_from", {}).pop(r["field"], None)  # a reviewed value: no one source's
        c.setdefault("refs", []).append(("reviewed", "", r["basis"]))  # in refs, not sources: no second source
    return changes


def _given(name: str) -> tuple[str, list[str]]:
    """(surname, given names and initials in order) of a printed name: "Peter Riley" ("riley", ["Peter"]),
    "Riley, Peter" the same, "J. W. Greenhalgh" ("greenhalgh", ["J.", "W."])."""
    n = _plain(name)
    w = [x for x in n.replace(".", ". ").split() if x.strip(".") not in ("Mr", "Mrs", "Miss", "Dr", "Hon")]
    return (fold_name(w[-1]) if w else "", w[:-1])


def fold_name(w: str) -> str:
    return re.sub(r"[^a-z]", "", w.lower())


def _fuller(a: str, b: str) -> bool:
    """Whether ``b`` is a fuller form of the name ``a``, one person: the same surname, ``a``'s given names or
    initials standing in ``b`` in order, and ``b`` with one more or one spelled out ("Riley" / "Peter Riley",
    "J. Ney Miles" / "John Ney Miles"; not "Frank Beer" / "Fred Beer")."""
    (sa, ga), (sb, gb) = _given(a), _given(b)
    if not sa or sa != sb or len(gb) < len(ga):
        return False
    if any(fold_name(x)[:1] != fold_name(y)[:1] for x, y in zip(ga, gb)):
        return False
    if any(len(fold_name(x)) > 1 and fold_name(x) != fold_name(y) for x, y in zip(ga, gb)):
        return False  # a given name spelled out in both, and not the same
    return len(gb) > len(ga) or any(len(fold_name(x)) == 1 and len(fold_name(y)) > 1 for x, y in zip(ga, gb))


def _truncated(name: str) -> bool:
    """A name the OCR cut short: initials or a given name and initial, no surname ("J. W.", "Hubert H.")."""
    w = name.split()
    return not w or bool(re.fullmatch(r"[A-Z]\.?", w[-1]))


_SOURCE_WORDS = {
    "journal": "the journal",
    "richards": "Richards' History",
    "azlibrary": "the State Library's page",
    "azleg_journals": "the journal",
    "canvass": "the Secretary of State's canvass",
}


def note_words(c: dict, side: str) -> str:
    """A member's note in plain words: the leaver's "resigned 1933-07-10; succeeded by C. C. Olney, seated
    1933-07-18", the successor's "appointed to succeed Harry W. Hill (resigned); seated 1933-07-18", and where the
    sources disagree which was followed: "(the journal; Richards' History gives 1933-07-11)"."""
    # "other": "seat vacated" where the leaver had sat (``sat``: a left date, or a roster row of an earlier session of the
    # legislature: Carreon's seat "declared vacated" by the supervisors in 1940, Quelland removed in 2010), else "not
    # seated" (Hathaway, under 25 in 1955; Myers, who never qualified in 1961)
    other_how = "seat vacated" if c.get("sat") else "not seated"
    how = {"resigned": "resigned", "died": "died", "expelled": "expelled", "other": other_how,
           "contest": "unseated in a contest", "recalled": "recalled",
           "declined to take the oath": "declined to take the oath"}.get(c["how"], "left the seat")  # fmt: skip
    if side == "left":
        words = how + (f" {c['left_date']}" if c["left_date"] else "")
        if c["successor"]:
            words += f"; succeeded by {note_name(c['successor'])}" + (f", seated {c['seated_date']}" if c["seated_date"] else "")
        if c.get("note"):  # a reviewed change's own words on the leaver ("left to become a member of ...")
            words += f"; {c['note']}"
    else:
        words = (f"appointed to succeed {note_name(c['left'])} ({how})" if c["left"] else "appointed to fill a vacancy") + (
            f"; seated {c['seated_date']}" if c["seated_date"] else ""
        )
    shown = {"left": ("left_date", "successor", "seated_date"), "successor": ("left", "seated_date")}[side]
    # a source's other reading, not a value a human reviewer corrected ("before review": the record's provenance, kept in
    # member_changes.disagree, not words for a reader)
    diffs = [(k, v, src) for k, v, src in c["disagree"] if k in shown and src != "before review"]
    if diffs:
        first = _SOURCE_WORDS.get(c["sources"][0]) or c["sources"][0]
        frm, said = c.get("_from") or {}, c.get("_said") or {}

        def kept(k: str) -> str:
            return source_words(*frm[k]) if k in frm else first

        def other(k: str, v: str, src: str) -> str:
            return source_words(*said[(k, v)]) if (k, v) in said else _SOURCE_WORDS.get(src) or src

        leads = list(dict.fromkeys(kept(k) for k, _, _ in diffs))
        if len(leads) == 1:
            words += " (" + leads[0] + "; " + "; ".join(f"{other(k, v, src)} gives {v}" for k, v, src in diffs) + ")"
        else:  # each value from its own source: "(the 2021 Senate journal; the 2022 House journal gives ...)"
            words += "".join(f" ({kept(k)}; {other(k, v, src)} gives {v})" for k, v, src in diffs)
    return words


def source_words(source: str, node: str = "") -> str:
    """A source in a note's words: one of the 2007-2025 journals by its year and chamber ("house-2022": "the 2022
    House journal"), so two of them are told apart; else the source's own words (``_SOURCE_WORDS``)."""
    if source == "azleg_journals" and (m := re.fullmatch(r"(house|senate)-(\d{4})", node or "")):
        return f"the {m[2]} {m[1].title()} journal"
    return _SOURCE_WORDS.get(source) or source


def roster_spelling(c: dict, side: str, roster_name: str) -> dict:
    """The change with its ``side`` name ("left", "successor") as another source spells it, where the roster row the
    side is linked to prints that surname and not the kept one: the 2022 House journal's footnote prints "Aaron
    Liberman", the 2021 Senate journal's "Aaron Lieberman", as the rosters and the roll calls do. The kept spelling takes
    the other's place in ``disagree``. The change as it was otherwise."""
    kept = c.get(side) or ""
    sur = _given(roster_name)[0]
    if not kept or not sur or _given(kept)[0] == sur:
        return c
    if any(k == side and src == "before review" for k, _v, src in c["disagree"]):
        return c  # a value a human reviewer set stands, whatever a source or the roster spells
    alts = [(i, v) for i, (k, v, src) in enumerate(c["disagree"]) if k == side and src != "before review" and _given(v)[0] == sur]
    if len(alts) != 1:
        return c
    i, v = alts[0]
    frm, said = dict(c.get("_from") or {}), dict(c.get("_said") or {})
    was, now = frm.get(side), said.pop((side, v), None)
    if now:
        frm[side] = now
    else:
        frm.pop(side, None)
    if was:
        said[(side, kept)] = was
    disagree = [*c["disagree"][:i], (side, kept, was[0] if was else c["sources"][0]), *c["disagree"][i + 1 :]]
    return {**c, side: v, "disagree": disagree, "_from": frm, "_said": said}


_TITLE_OFF = re.compile(r"^(?:(?:Dr|Mrs|Mr|Hon)\.\s*)+")
_DEGREE_OFF = re.compile(r",?\s*\b(?:M\.\s?D|Ph\.\s?D|D\.\s?D\.\s?S)\b\.?\s*$")


def bare_name(name: str) -> str:
    """A name without the title and degree a source prints round it ("Dr. Andrew "Andy" Wilkinson Nichols, M.D." ->
    "Andrew "Andy" Wilkinson Nichols"), its nickname and generation kept."""
    return _DEGREE_OFF.sub("", _TITLE_OFF.sub("", name.strip())).strip(" ,")


_HONOR_OFF = re.compile(r"^(?:(?:Dr|Hon)\.\s*)+")


def note_name(name: str) -> str:
    """A name as a change's note gives it: the title of honour and degree off, as on the member's own row
    ("Andrew "Andy" Wilkinson Nichols"); "Mrs." kept, a widow named for her husband ("Mrs. W. G. Rosenbaum")."""
    return _DEGREE_OFF.sub("", _HONOR_OFF.sub("", name.strip())).strip(" ,")


def roster_form(name: str, rows: list[str]) -> str:
    """A name in the form its session's roster prints (``rows``, the roster's names): "Surname, Given" where most of
    them are ("Nichols, Andrew "Andy" Wilkinson", 2001), else as given ("Harold C. Giss"). A Jr. or Sr. goes after
    the given names ("Lindner, Milton O., Sr.")."""
    if not rows or sum("," in r for r in rows) * 2 <= len(rows) or re.match(r"^[^\s,]+,", name):
        return name
    m = re.match(r"^(?P<n>.+?)(?:,?\s+(?P<sfx>Jr|Sr|II|III|IV)\.?)?$", name.strip())
    n, sfx = (m.group("n"), m.group("sfx")) if m else (name, None)
    words = n.split()
    if len(words) < 2:
        return name
    out = f"{words[-1]}, {' '.join(words[:-1])}"
    return out + (f", {sfx}." if sfx in ("Jr", "Sr") else f" {sfx}" if sfx else "")


def _iso(s: str) -> str | None:
    return s if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s or "") else None


def predecessor(c: dict, session_rows: list[dict], convened: str | None, sine_die: str | None) -> tuple[str, str]:
    """Whether a change's leaver, whom no member row of the legislature was matched to, sat in the change's session
    and is missing from its roster: ("add", why), or ("skip", why) / ("hold", why). A session's printed roster lists
    the members as the volume went to press, so a member who left during the session can be missing from it (2001's
    Senate prints Marilyn Jarrett and Virginia Yrun, not Russell Bowers and Andy Nichols, whose seats they took).

    ``session_rows`` are the members the session's own roster has (name, chamber, district, counties). The leaver sat
    in the session when they left on or after the day it convened, or, with no date, when the successor was seated
    after it adjourned; one who left before it convened did not (Ned King died 1996-11-28, before the 43rd
    Legislature met). A leaver the source names by surname only is held, and one a row of the session's chamber may
    be is not added: the same surname and first given name, in the same district or county where both give one (the
    roster may list them under another spelling: "Flake, Jake" for Franklin "Jake" Lars Flake, 2008; W. L. (Tay)
    Cook of Cochise is not Harold L. Cook of Pima, 1965)."""
    left = bare_name(c.get("left") or "")
    if not left or not c.get("chamber"):
        return "skip", "who left not read"
    if len(re.sub(r"[\"“][^\"“”]*[\"”]|\([^)]*\)", " ", left).split()) < 2:
        return "hold", "a surname only"
    if not session_rows:
        return "skip", "the session has no roster of its own (it lends its legislature's regular roster)"
    surname = _key(left)[0]
    where = c.get("where") or ""
    district = int(where.split()[1]) if re.fullmatch(r"District \d+", where) else None
    county = c.get("county") or ""

    def seat_agrees(r: dict) -> bool:
        if district is not None and r.get("district") is not None:
            return r["district"] == district
        return not county or not r.get("counties") or county in r["counties"]

    # the name, and the quoted nickname as the given name ("Franklin "Jake" Lars Flake": "Jake Flake")
    forms = [left] + [f"{n} {surname.title()}" for n in re.findall(r"[\"“]([^\"“”]+)[\"”]", left)]
    same = [
        r["name"]
        for r in session_rows
        if r["chamber"] == c["chamber"]
        and _key(bare_name(r["name"]))[0] == surname
        and any(given_agree(f, bare_name(r["name"])) for f in forms)
        and seat_agrees(r)
    ]
    if same:
        return "skip", f"on the roster, not linked: {same[0]}"
    went, seated = _iso(c.get("left_date") or ""), _iso(c.get("seated_date") or c.get("appointed_date") or "")
    if went and convened:
        if went < convened:
            return "skip", f"left {went}, before the session convened {convened}"
        return "add", f"left {went}, on or after the session convened {convened}"
    if seated and sine_die and seated > sine_die:
        return "add", f"no date of leaving; the successor seated {seated}, after the session adjourned {sine_die}"
    return "hold", "no date of leaving, and the successor seated during the session or on no date"


ADDED_NOTE = "not on the session's printed roster: added from the record of the change"
LIBRARY_PARTY_NOTE = "party from the State Library's page"


CARRIED_NOTE = "not on the session's printed roster: carried from the legislature's earlier roster"


def join_notes(*parts: str | None) -> str:
    """A member's note from its parts, "; " between them, each part's closing full stop dropped first ("... who died
    on March 10, 2006." then "appointed to succeed ...": not ".; "); a stop that ends an abbreviation ("Jr.", "D.") is
    kept."""
    return "; ".join(re.sub(r"(?<=[a-z0-9]{2})\.$", "", p.strip()) for p in parts if p and p.strip())


def carried_note(c: dict, from_slug: str) -> str:
    """A carried leaver's note (``index._carry_leaver``): the roster the row is from, and the record that has them
    leave during this session."""
    src = " and ".join(dict.fromkeys(_SOURCE_WORDS.get(s) or s for s in c["sources"]))
    from azlex.sessions import session_name

    return (
        f"{CARRIED_NOTE}, that of {session_name(from_slug)} (party and seat as there), as the record of the change has"
        f" them leave during this session ({src})"
    )


def predecessor_note(c: dict) -> str:
    """The added leaver's note, before the change's own words: where the row comes from. Its party is not inferred;
    the build fills it from the State Library's page after the persons step (``index.fill_added_leaver_parties``)."""
    src = " and ".join(dict.fromkeys(_SOURCE_WORDS.get(s) or s for s in c["sources"]))
    return f"{ADDED_NOTE} ({src})"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("manifest", type=Path)
    ap.add_argument("--db", type=Path, default=Path("dist/azlex.sqlite"), help="an index whose members table to match")
    ap.add_argument("--ocr-dir", type=Path, default=OCR_DIR)
    ap.add_argument("--out", type=Path, help="the research file: every row with the journal's sentence (not tracked)")
    ap.add_argument("--tracked", type=Path, help=f"the tracked file of facts and pages ({TRACKED})")
    args = ap.parse_args(argv)
    members = rosters(args.db)
    mentions = [m for j in journals(args.manifest) for m in read_journal(j, args.ocr_dir)]
    rows = changes(mentions, members)
    notes = compare(rows, other_sources())
    if args.out:
        write_tsv(rows, args.out)
    if args.tracked:
        write_tracked(rows, args.tracked)
    print(f"{len(mentions)} mentions, {len(rows)} changes", file=sys.stderr)
    for n in notes:
        print(n, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
