"""A State Library legislator page ("Arizona State Legislators: Then & Now", apps.azlibrary.gov/officials/Legislators/
Person/<id>) as saved from a browser: the name, the general information (other known names, birth and death), the
biography's paragraphs and the "Arizona Legislative Service" table, one row per session. Reads saved files only, never
fetches the site (the pages are untrusted data: text is read, nothing in them is run).

``scripts/review/azlibrary_pages.py`` checks the pages against the index."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field

_DROP = re.compile(r"(?is)<(script|style|noscript)\b.*?</\1\s*>|<!--.*?-->")
_TAG = re.compile(r"<[^>]+>")
_ORD = re.compile(r"^(\d+)(?:st|nd|rd|th)$")
COLUMNS = ("session", "chamber", "party", "district", "city", "county", "office", "notes")
MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
PARTIES = {"democrat": "D", "democratic": "D", "republican": "R", "independent": "I", "libertarian": "L"}


def text(fragment: str) -> str:
    """A fragment's text: tags off, entities read, spaces collapsed."""
    t = re.sub(r"(?i)<br\s*/?>", " ", fragment)
    return re.sub(r"\s+", " ", html.unescape(_TAG.sub(" ", t))).replace("\xa0", " ").strip()


@dataclass
class Service:
    """One row of the service table. ``legislature`` and ``session`` ("regular" or "special") with its ordinal
    (``number``; a bare "Regular" is the 1st) from the session cell; ``district`` the number where the cell starts with
    one ("30 - Cochise, Pima, Santa Cruz (2003-12)"), ``district_county`` and ``county_district`` where it is a county's
    ("Gila-3 - (1923-66 House)", "Gila - (1912-21) (1923-66 Senate)")."""

    raw: dict[str, str]
    legislature: int | None = None
    session: str | None = None
    number: int | None = None
    district: int | None = None
    district_county: str | None = None
    county_district: int | None = None

    def get(self, column: str) -> str:
        return self.raw.get(column, "")

    @property
    def party_code(self) -> str | None:
        return PARTIES.get(self.raw.get("party", "").strip().lower())

    @property
    def label(self) -> str:
        return self.raw.get("session", "")


@dataclass
class Page:
    name: str
    info: dict[str, str] = field(default_factory=dict)
    other_names: list[str] = field(default_factory=list)
    sections: dict[str, str] = field(default_factory=dict)
    paragraphs: list[str] = field(default_factory=list)
    service: list[Service] = field(default_factory=list)


def parse_session(cell: str) -> tuple[int | None, str | None, int | None]:
    """'47th Legislature, 1st Regular' -> (47, 'regular', 1); '13th Legislature, Regular' -> (13, 'regular', 1);
    '8th Legislature, 5th Special' -> (8, 'special', 5)."""
    m = re.match(r"\s*(\d+)(?:st|nd|rd|th)\s+Legislature\s*,?\s*(?:(\d+)(?:st|nd|rd|th)\s+)?(Regular|Special)\b", cell, re.I)
    if not m:
        return None, None, None
    return int(m.group(1)), m.group(3).lower(), int(m.group(2) or 1)


def parse_district(cell: str) -> tuple[int | None, str | None, int | None]:
    """(district number, county, county district number) from the district cell."""
    if m := re.match(r"\s*(\d+)\s*-", cell):
        return int(m.group(1)), None, None
    if m := re.match(r"\s*([A-Za-z .]+?)\s*-\s*(\d+)\s*-", cell):
        return None, m.group(1).strip(), int(m.group(2))
    if m := re.match(r"\s*([A-Za-z .]+?)\s*-\s*\(", cell):
        return None, m.group(1).strip(), None
    return None, None, None


def parse(page_html: str) -> Page:
    """The page's parts. Script, style and comments are dropped first."""
    t = _DROP.sub(" ", page_html)
    h1 = re.search(r"(?is)<h1[^>]*>(.*?)</h1>", t)
    out = Page(name=text(h1.group(1)) if h1 else "")
    if dl := re.search(r'(?is)<dl[^>]*id="generalInfoDetails"[^>]*>(.*?)</dl>', t):
        for dt, dd in re.findall(r"(?is)<dt>(.*?)</dt>\s*<dd>(.*?)</dd>", dl.group(1)):
            label = re.search(r'for="(\w+)"', dt)
            out.info[label.group(1) if label else text(dt)] = text(dd)
    if aka := out.info.get("AKA"):
        out.other_names = [n.strip() for n in re.split(r";\s*|,\s*(?![JS]r\b|I+\b)", aka) if n.strip()]
    # the sections after each <h2>, up to the next
    parts = re.split(r"(?is)<h2[^>]*>(.*?)</h2>", t)
    for i in range(1, len(parts) - 1, 2):
        head, body = text(parts[i]), parts[i + 1]
        if head == "Arizona Legislative Service":
            out.service = _service(body)
            continue
        out.sections[head] = text(body)
        if head not in ("General Information", "Employment"):
            out.paragraphs += [p for p in (text(x) for x in re.split(r"(?i)</p>|<br\s*/?>\s*<br\s*/?>", body)) if p]
    return out


def _service(body: str) -> list[Service]:
    table = re.search(r"(?is)<table[^>]*>(.*?)</table>", body)
    if not table:
        return []
    heads = [text(h).lower() for h in re.findall(r"(?is)<th[^>]*>(.*?)</th>", table.group(1))] or list(COLUMNS)
    rows = []
    for tr in re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", table.group(1)):
        cells = [text(c) for c in re.findall(r"(?is)<td[^>]*>(.*?)</td>", tr)]
        if not cells:
            continue
        raw = dict(zip(heads, cells))
        s = Service(raw=raw)
        s.legislature, s.session, s.number = parse_session(raw.get("session", ""))
        s.district, s.district_county, s.county_district = parse_district(raw.get("district", ""))
        rows.append(s)
    return rows


# --- the changes a service row's note records (moved here from scripts/review/azlibrary_pages.py) ----------------


def norm_date(s: str) -> str:
    """'2/22/2010' 2010-02-22; 'Feb. 22, 2010', 'June 2, 2000' alike; 'Sept. 1937', 'December 1954' to the month."""
    s = s.strip()
    if m := re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4}|\d\d)", s):
        year = m.group(3) if len(m.group(3)) == 4 else f"{20 if int(m.group(3)) < 40 else 19}{m.group(3)}"  # "3/27/19"
        return f"{year}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"
    if m := re.fullmatch(r"([A-Za-z]+)\.?\s+(\d{1,2}),?\s+(\d{4})", s):
        mo = MONTHS.get(m.group(1)[:3].lower())
        return f"{m.group(3)}-{mo:02d}-{int(m.group(2)):02d}" if mo else s
    if m := re.fullmatch(r"([A-Za-z]+)\.?,?\s+(\d{4})", s):
        mo = MONTHS.get(m.group(1)[:3].lower())
        return f"{m.group(2)}-{mo:02d}" if mo else s
    return s


DATE = r"(?:\d{1,2}/\d{1,2}/(?:\d{4}|\d\d)(?!\d)|[A-Z][a-z]+\.?\s+\d{1,2},?\s+\d{4}|[A-Z][a-z]+\.?,?\s+\d{4})"


# --- the page's changes -------------------------------------------------------------------------------------------

_LEADER = re.compile(
    r"\b(?:as|elected) (?:Senate |House )?(?:Assistant )?(?:Speaker|President|Majority|Minority)|appointed Speaker"
)
_TITLE = re.compile(
    r"^\s*(?:(?:his|her)\s+)?(?:(?:wife|husband|daughter|son|mother|father),?\s*)?(?:(?:(?:Rep|Sen|Dr|Mrs|Mr)\.|Representative|Senator)\s*)*"
)
_TOK = r"(?:[A-Z]\.(?:\s?[A-Z]\.)*|[A-Z][A-Za-z'’-]+|[\"“][^\"“”]+[\"”]|\([^)]*\)|Jr\b\.?|Sr\b\.?|II\b|III\b)"
_NAME_RUN = re.compile(rf"(?:{_TOK})(?:(?:\s+|,\s*(?=(?:Jr|Sr|II|III)\b))(?:{_TOK}))*")


def name_at(s: str) -> str:
    """The name a note's words start with: capitalized words and initials ("Rep. Jonathan H. Michael who resigned",
    "Mrs. W. G. (E. C. \"Polly\") Rosenbaum"), titles left off."""
    s = _TITLE.sub("", s)
    m = _NAME_RUN.match(s)
    return m.group(0).strip(" ,") if m else ""


def page_changes(notes: str) -> list[dict]:
    """The seat changes a service row's note records. role: 'left' (the page's legislator left, ``other`` their
    successor) or 'successor' (``other`` the one who left). how: resigned, died, expelled, vacated. date_kind: left,
    appointed, seated (oath, sworn, seated), noted (a resignation noted that day)."""
    n = re.sub(r"\s+", " ", notes).strip()
    n = re.sub(r"office(\d)", r"office \1", n)
    if not n:
        return []
    if _LEADER.search(n) and not re.search(r"\b(resigned|died|expelled)\b.*\breplaced by\b", n):
        return []
    out = []
    # the page's legislator joined, in another's place
    m = re.search(
        rf"\b((?i:took (?:the )?oath of office|sworn in|seated|appointed|filled seat|fill seat|fill the seat))\s*(?:on\s+)?({DATE})?"
        r".*?\b(?:replacing|to replace|vacated by|seat of|replace)\s+",
        n,
    ) or re.search(r"^()()(?i:replaced)\s+(?!by\b)", n)  # "replaced Sen. Jonathon Paton who resigned"
    if m:
        verb = m.group(1).lower()
        kind = "seated" if verb.startswith("took") or verb in ("sworn in", "seated") else "appointed"
        other = name_at(n[m.end() :])
        rest = n[m.end() :]
        w = re.search(rf"\bwho\s+(?:had been\s+)?(resigned|died|expelled)\b(?:\s+(?:effective|on))?\s*({DATE})?", rest)
        out.append(
            {
                "role": "successor",
                "how": w.group(1) if w else "",
                "date": norm_date(m.group(2) or ""),
                "date_kind": kind,
                "other": other,
                "other_date": norm_date(w.group(2) or "") if w else "",  # the day the one replaced left
            }
        )
        return out
    # the page's legislator left
    m = re.search(
        rf"\b(resigned|died|expelled|resignation (?:was )?noted|[Rr]esigned|vacated (?:his|her) seat)(?: (?:House|Senate) seat)?"
        rf"(?: effective| on election day| on)?"
        rf"\s*({DATE})?",
        n,
    )
    if m:
        how = m.group(1).lower()
        kind = "noted" if how.startswith("resignation") else "left"
        how = "resigned" if how.startswith("resignation") else "vacated" if how.startswith("vacated") else how
        r = re.search(r"\breplaced by\s+", n[m.end() :])
        other = name_at(n[m.end() + r.end() :]) if r else ""
        out.append({"role": "left", "how": how, "date": norm_date(m.group(2) or ""), "date_kind": kind, "other": other})
        return out
    if m := re.search(r"\bappointed\s+(.+?) to the position", n):
        out.append({"role": "left", "how": "vacated", "date": "", "date_kind": "", "other": name_at(m.group(1))})
    return out


_CITE = re.compile(r"\(([^()]*(?:\([^()]*\)[^()]*)*\b(?:Journal|Richards)\b[^()]*(?:\([^()]*\)[^()]*)*)\)")


def citation(paragraphs: list[str], surnames: list[str], date: str) -> str:
    """The journal the biography cites beside the change: the first citation in a paragraph naming one of the
    surnames (or the year), shortened."""
    year = date[:4]
    for p in paragraphs:
        low = p.lower()
        if not any(s and s.lower() in low for s in surnames) and not (year and year in p):
            continue
        for m in _CITE.finditer(p):
            c = m.group(1).strip()
            if any(s and s.lower() in low[max(0, m.start() - 600) : m.end()] for s in surnames) or (year and year in c):
                return re.sub(r"\s+", " ", c)[:140]
    return ""
