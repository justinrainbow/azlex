"""The members of the 1st-5th Legislatures (1912-1922), from the rosters at the front of the House and Senate
journals, which the Session Laws of those years do not print.

The journals list each chamber in one of four forms:

- 1912, House: ``Don C. Babbitt ......... Maricopa County ........ Phoenix`` (name, county, home);
- 1912, Senate: ``Cochise County, C. W. Roberts and W. P. Sims`` (a county, its senators);
- 1915: ``Cochise County: Wm. J. Graham, D.; Sam P. Briscoe, D.; ...`` (a county, its members and parties);
- 1917-1921: ``Gila County ....... James R. Heron ....... D ....... Globe`` (county, name, party, home), the
  1921 Senate as a table with "County Name Politics Home Address" over it.

Each page is read three ways: by the two vision models (``azlex_tools.ocr.vlm``: GLM-OCR and DeepSeek-OCR-2) and by
Tesseract as one block of lines (``rosters.read_page``). A member is kept when two of the three give the same county
and the same name (case and punctuation aside), as the name the vision readers agree on, else GLM-OCR's; or when
the two vision readers are a letter apart ("Cunniff" / "Cunniiff"), as GLM-OCR reads it. The journals are Arizona
Memory items, cited by their own title and link. The result is written beside the legislature's regular session as
``members.md``, the file the index reads for the Session Laws rosters; get_legislature lends it to the legislature's
special sessions.

    uv run python -m azlex_tools.journals.journal_rosters [--root ars] [--pdf-dir data/research/journals_early/pdf]

From 1922 to 1996 (``--memory``) the rosters, officers and leaders at the front of the Arizona Memory journals are
read from the scans' text layer instead, with Tesseract's reading as a second one for a misread surname; see the
section below.

    uv run python -m azlex_tools.journals.journal_rosters --memory [--only SLUG,...] [--compare report.md]
"""

from __future__ import annotations

import argparse
import collections
import difflib
import re
import sys
from pathlib import Path

from azlex_tools import frontmatter
from azlex_tools.ocr import vlm
from azlex_tools.people import rosters

PDF_DIR = Path("data/research/journals_early/pdf")
VERSION = 1
READERS = ("glm-ocr", "deepseek-ocr-2")
SOURCE = "journal"

# (session folder, journal item, its Arizona Memory title, [(page, chamber)])
JOURNALS = [
    (
        "1912/1st-legislature-regular-session",
        "38743",
        "1912, Journal of the Legislative Assembly, State of Arizona, First Legislature, Regular Session",
        [(11, "house"), (13, "senate")],
    ),
    (
        "1915/2nd-legislature-1st-regular-session",
        "167306",
        "1915, Journal of the Arizona Legislature, State of Arizona, Second Legislature, 1st Regular Session",
        [(3, "senate"), (4, "house")],
    ),
    (
        "1917/3rd-legislature-regular-session",
        "38750",
        "1917, Journal of the Arizona Legislature, State of Arizona, Third Legislature, Regular Session",
        [(4, "senate"), (5, "house")],
    ),
    (
        "1919/4th-legislature-regular-session",
        "38753",
        "1919, Journal of the Arizona Legislature, State of Arizona, Fourth Legislature, Regular Session",
        [(4, "senate"), (836, "house")],  # the House's journal is the volume's second half
    ),
    (
        "1921/5th-legislature-regular-session",
        "38746",
        "1921, Journal of the House of Representatives, State of Arizona, Fifth Legislature, Regular Session",
        [(4, "house")],
    ),
    (
        "1921/5th-legislature-regular-session",
        "45213",
        "1921, Journal of the Senate, State of Arizona, Fifth Legislature, Regular Session",
        [(3, "senate")],
    ),
]

COUNTIES = "Apache Cochise Coconino Gila Graham Greenlee Maricopa Mohave Navajo Pima Pinal Santa Cruz Yavapai Yuma".split()
COUNTIES = [c for c in COUNTIES if c not in ("Santa", "Cruz")] + ["Santa Cruz"]
# a county as printed or misread ("Coehise", "Gda", "COCHISE COURT"): the first three letters and one more
_COUNTY = re.compile(r"^\W*(Santa\s+Cruz|[A-Z][A-Za-z]{2,9})\.?(?:\s+Co(?:unty|urt|unt|\w{0,4})\b\.?)?[\s.,:_-]*", re.I)
_PARTY = re.compile(r"^(?:D|R|Dem|Rep|Demo|Repub|Soc|Prog|I|Ind)\.?$", re.I)
_PARTIES = {"d": "D", "dem": "D", "demo": "D", "r": "R", "rep": "R", "repub": "R", "i": "I", "ind": "I"}
_LEADERS = re.compile(r"\s*(?:[.·…_~—-]{2,}|\s{3,}|\s*\|\s*)\s*")


def county_of(word: str) -> str | None:
    """A printed county ("Coehise", "GILA", "Gda") as its name: the county whose first two letters it shares and
    that it matches best."""
    w = re.sub(r"[^a-z ]", "", word.lower()).strip()
    if not w:
        return None
    for c in COUNTIES:
        if w == c.lower():
            return c
    best = difflib.get_close_matches(w, [c.lower() for c in COUNTIES], n=1, cutoff=0.6)
    return next((c for c in COUNTIES if best and c.lower() == best[0] and c.lower()[:1] == w[:1]), None)


def _name_ok(s: str) -> bool:
    letters = re.sub(r"[^A-Za-z]", "", s)
    return len(letters) >= 4 and " " in s.strip() and not re.search(r"\d|County\b|Legislature|Session|STATE", s, re.I)


def _clean_name(s: str) -> str:
    s = re.sub(r"\s+", " ", s).strip(" .,;:-_")
    return re.sub(r"\s*\((?:Mrs|Miss)\.?\)$", "", s)


_COUNTY_LINE = re.compile(r"^(.+?County)\s*[:,]\s*(.+)$")


def _join_wrapped(lines: list[str]) -> list[str]:
    """A 1915 county's line ("Yavapai County: Francis W. Munds (Mrs.), D.; Morris") run on over the next ("Goldwater,
    D."): joined where the line lists members with their parties and its last does not end in one, and the next line
    is no county's or committee's."""
    out: list[str] = []
    for raw in lines:
        line = raw.strip()
        if not line or re.fullmatch(r"[a-z_]{2,12}", line):
            continue  # (a reading's blank line between the two, or DeepSeek-OCR-2's layout label, "text")
        prev = out[-1] if out else ""
        if (
            line
            and _COUNTY_LINE.match(prev)
            and re.search(r",\s*[DR]\.?\s*;", prev)
            and not re.search(r",\s*[DR]\.?\s*$", prev)
            and not ((c := _COUNTY_LINE.match(line)) and county_of(c.group(1).replace("County", "")))
            and not re.match(r"^[A-Z][A-Z ,&]{3,}[—-]", line)
            and not re.search(r"\bMEMBERS\b|\bLEGISLATURE\b", line, re.I)
        ):
            out[-1] = f"{prev} {line}"
            continue
        out.append(line)
    return out


def parse_text(text: str, chamber: str, join: bool = True) -> list[dict]:
    """Members (chamber, county, name, party, home) from one reading of a roster page; with ``join``, a 1915 county's
    line run on over the next joined (``_join_wrapped``)."""
    out: list[dict] = []
    county = None
    lines = _join_wrapped(text.splitlines()) if join else text.splitlines()
    start = next((i for i, x in enumerate(lines) if re.search(r"\bMEMBERS\s+OF\b", x, re.I)), 0)
    for raw in lines[start:]:  # the state officers and commissions above the roster (1915) are not members
        line = raw.strip()
        if not line or re.search(r"\bMEMBERS\b|\bLEGISLATURE\b|^(?:HOUSE|SENATE)\b|Home Address|Politics", line, re.I):
            continue
        if re.match(r"^[A-Z][A-Z ,&]{3,}[—-]", line):  # "RULES—The Speaker, Johns, Powers.": a committee
            break
        m = re.match(r"^(.+?County)\s*[:,]\s*(.+)$", line)
        if m and county_of(m.group(1).replace("County", "")):  # 1915 and the 1912 Senate: a county, then its members
            county = county_of(m.group(1).replace("County", ""))
            entries = re.split(r";\s*|\s+and\s+", m.group(2))
            for e in entries:
                pm = re.match(r"^(.+?),\s*([DR])\.?$", e.strip())
                name, party = (pm.group(1), pm.group(2)) if pm else (e, None)
                if _name_ok(_clean_name(name)):
                    out.append({"chamber": chamber, "county": county, "name": _clean_name(name), "party": party, "home": None})
            continue
        cells = [c for c in _LEADERS.split(line) if c.strip()]
        if not cells:
            continue
        # "Apache County ... Name ... D ... Home", "Apache W. A. Saunders ... Rep ... St Johns", "Name ... X County ... Home"
        first = _COUNTY.match(cells[0])
        lead = county_of(first.group(1)) if first else None
        # a member's given name a county's first letters ("Paul C. Keefe .... Yavapai", 1943 Senate: "Paul" is near
        # "Pinal"): where the next cell is a county as printed, the line is the name, then its county (the 1912 House)
        if (
            lead
            and len(cells) >= 2
            and first
            and first.group(1).lower() != lead.lower()
            and not re.search(r"\bCo(?:unty)?\b", cells[0], re.I)
            and (c2 := _COUNTY.match(cells[1]))
            and (exact := county_of(c2.group(1))) is not None
            and c2.group(1).lower() == exact.lower()
        ):
            lead = None
        name = party = home = None
        if lead and first and (rest := cells[0][first.end() :].strip()):
            cells = [rest] + cells[1:]
            county = lead
        elif lead and len(cells) == 1:  # "Gila County" alone: its senators on the line below
            county = lead
            continue
        elif lead:
            county = lead
            cells = cells[1:]
        elif len(cells) >= 2 and (c2 := _COUNTY.match(cells[1])) and county_of(c2.group(1)):  # 1912 House
            county = county_of(c2.group(1))
            cells = [cells[0]] + cells[2:]
        elif not county:
            continue
        else:  # 1912 Senate: "J. F. Hechtman and Alfred Kinney" under "Gila County"
            for e in re.split(r"\s+and\s+", re.sub(r",\s*[DR]\.?$", "", line)):
                if _name_ok(_clean_name(e)):
                    out.append({"chamber": chamber, "county": county, "name": _clean_name(e), "party": None, "home": None})
            continue
        if not cells:
            continue
        if " and " in cells[0] and len(cells) == 1:
            names = re.split(r"\s+and\s+", cells[0])
        else:
            names = [cells[0]]
        for c in cells[1:]:
            if _PARTY.match(c.strip()) and party is None:
                party = _PARTIES.get(c.strip(" .").lower())
            elif home is None and re.search(r"[A-Za-z]{3}", c):
                home = re.sub(r"\s+", " ", c).strip(" .")
        for n in names:
            pm = re.match(r"^(.+?)\s+([DR])\.?$", n.strip())  # "Fred Sutter D."
            if pm:
                n, party = pm.group(1), party or pm.group(2)
            if _name_ok(_clean_name(n)):
                out.append({"chamber": chamber, "county": county, "name": _clean_name(n), "party": party, "home": home})
    return out


def _key(m: dict) -> tuple:
    return (m["chamber"], m["county"], re.sub(r"[^a-z]", "", m["name"].lower()))


def agree(readings: dict[str, list[dict]]) -> tuple[list[dict], dict]:
    """The members two of the readings give (``_key``), in the order of the first reading to give each, and counts."""
    keys = {r: collections.OrderedDict((_key(m), m) for m in ms) for r, ms in readings.items()}
    seen, out = set(), []
    order = [r for r in ("glm-ocr", "deepseek-ocr-2", "tesseract") if r in keys]
    for r in order:
        for k, m in keys[r].items():
            if k in seen:
                continue
            seen.add(k)
            have = [x for x in order if k in keys[x]]
            if len(have) < 2:
                continue
            vision = [keys[x][k] for x in have if x != "tesseract"]
            best = dict(vision[0] if vision else m)
            for x in have:  # a party or home the agreeing readings give
                best["party"] = best.get("party") or keys[x][k].get("party")
                best["home"] = best.get("home") or keys[x][k].get("home")
            best["read_by"] = "+".join(have)
            out.append(best)
    # the two vision readers a letter apart ("M. G. Cunniff" / "Cunniiff", "Claypool" / "Claypooi"), the third
    # reading neither: kept as GLM-OCR reads it
    left = {r: [k for k in keys.get(r, {}) if k not in {_key(m) for m in out}] for r in READERS}
    near = 0
    for k in left["glm-ocr"]:
        for j in left["deepseek-ocr-2"]:
            if k[:2] == j[:2] and difflib.SequenceMatcher(None, k[2], j[2]).ratio() >= 0.9:
                out.append({**keys["glm-ocr"][k], "read_by": "glm-ocr~deepseek-ocr-2"})
                left["deepseek-ocr-2"].remove(j)
                near += 1
                break
    # the two a given name apart, one reading's the other's misread ("Morris Goldwater" / "Me Goldwater", 1915): the
    # same surname and first letter, and the third reading neither: kept as the reader with the longer name reads it
    sur = lambda m: re.sub(r"[^a-z]", "", m["name"].split()[-1].lower()) if m["name"].split() else ""  # noqa: E731
    for k in list(left["glm-ocr"]):
        if k in {_key(m) for m in out}:
            continue
        a = keys["glm-ocr"][k]
        for j in left["deepseek-ocr-2"]:
            b = keys["deepseek-ocr-2"][j]
            if k[:2] == j[:2] and sur(a) and sur(a) == sur(b) and a["name"][:1] == b["name"][:1] and len(a["name"].split()) >= 2:
                out.append({**(a if len(k[2]) >= len(j[2]) else b), "read_by": "glm-ocr~deepseek-ocr-2"})
                left["deepseek-ocr-2"].remove(j)
                near += 1
                break
    counts = {r: len(v) for r, v in keys.items()}
    counts["kept"] = len(out)
    counts["near"] = near
    return out, counts


def page_readings(node: str, page: int, chamber: str, pdf_dir: Path = PDF_DIR, tesseract: bool = True) -> dict:
    texts = {r: body for (r, part), (_, body) in vlm.readings(node, page).items() if part is None and r in READERS}
    if tesseract and (pdf_dir / f"{node}.pdf").exists():
        import pymupdf

        with pymupdf.open(pdf_dir / f"{node}.pdf") as doc:
            texts["tesseract"] = "\n".join(line[2] for line in rosters.read_page(doc[page - 1])["lines"])
    # (Tesseract's lines run the page's two columns together: no line of it is joined to the next)
    return {r: parse_text(t, chamber, join=r != "tesseract") for r, t in texts.items()}


def render(sdir: Path, journals: list[tuple[str, str, list[tuple[int, str]]]], members: list[dict], counts: list[str]) -> str:
    by = {c: [m for m in members if m["chamber"] == c] for c in ("senate", "house")}
    fm = {
        "kind": "members",
        "session": sdir.name,
        "year": int(sdir.parent.name),
        "version": VERSION,
        "source": SOURCE,
        "source_pages": [f"{node} p{p}" for node, _, pages in journals for p, _ in pages],
        "journal_nodes": [node for node, _, _ in journals],
        "journal_titles": [title for _, title, _ in journals],
        "journal_urls": [vlm_url(node) for node, _, _ in journals],
        "journal_chambers": [",".join(sorted({c for _, c in pages})) for _, _, pages in journals],
        "senate": len(by["senate"]),
        "house": len(by["house"]),
        "with_district": 0,
        "readings": "; ".join(counts),
    }
    lines = [
        frontmatter.dump(fm),
        "The members of the Senate and the House of Representatives as the legislature's journals list them at the "
        "front (`azlex_tools.journals.journal_rosters`): the Session Laws of these years print no roster. Each page was read "
        "by two vision models and by Tesseract, and a member is kept where two of the three agree on the name and "
        "county. Names are as printed and as read: check a name against the page before relying on its spelling. A "
        "chamber missing below is one whose roster page was not found.",
        "",
    ]
    for c in ("senate", "house"):
        if not by[c]:
            continue
        lines += [
            f"## {'Senate' if c == 'senate' else 'House of Representatives'}",
            "",
            "| name | party | district | counties | home | page | note | role |",
            "|---|---|---:|---|---|---:|---|---|",
        ]
        for m in by[c]:
            lines.append(f"| {m['name']} | {m['party'] or ''} |  | {m['county']} | {m['home'] or ''} | {m['page']} |  |  |")
        lines.append("")
    return "\n".join(lines)


def vlm_url(node: str) -> str:
    return f"https://azmemory.azlibrary.gov/nodes/view/{node}"


def write_all(root: Path = Path("ars"), pdf_dir: Path = PDF_DIR, tesseract: bool = True) -> dict[str, int]:
    by_session: dict[str, list] = collections.defaultdict(list)
    for sdir, node, title, pages in JOURNALS:
        by_session[sdir].append((node, title, pages))
    written = {}
    for sdir, journals in by_session.items():
        members, counts = [], []
        for node, _, pages in journals:
            for page, chamber in pages:
                kept, n = agree(page_readings(node, page, chamber, pdf_dir, tesseract))
                members += [{**m, "page": page} for m in kept]
                counts.append(f"{node} p{page}: " + ", ".join(f"{k} {v}" for k, v in n.items()))
        path = root / sdir / rosters.OUT_NAME
        if not path.parent.is_dir():
            continue
        if path.exists() and frontmatter.read(path)[0].get("source") != SOURCE:
            continue  # a Session Laws roster stands
        path.write_text(render(path.parent, journals, members, counts), encoding="utf-8")
        written[sdir] = len(members)
    return written


def write_early_officers(root: Path = Path("ars"), pdf_dir: Path = PDF_DIR) -> dict[str, int]:
    """The officers the early journals (``JOURNALS``, 1912-1921) list at their front, as each session's
    ``journal-officers.md``: the same file and reading as the Arizona Memory journals' (``journal_officers``)."""
    import pymupdf

    by_session: dict[str, list[tuple[str, str]]] = collections.defaultdict(list)
    for sdir, node, title, _ in JOURNALS:
        if (node, title) not in by_session[sdir]:
            by_session[sdir].append((node, title))
    written = {}
    for sdir, journals in by_session.items():
        path = root / sdir / MEMORY_OFFICERS
        if not path.parent.is_dir() or (path.exists() and frontmatter.read(path)[0].get("source") != MEMORY_SOURCE):
            continue
        officers = []
        for node, _ in journals:
            if (pdf_dir / f"{node}.pdf").exists():
                with pymupdf.open(pdf_dir / f"{node}.pdf") as doc:
                    # the leaders only, their names read clean: the text layer of these scans garbles the staff's
                    # lists ("REV. B:ER'l'RA:\'D R. COCKN", 1917) and loses a line's order where the leaders run apart
                    officers += [
                        {**o, "node": node}
                        for o in journal_officers(doc)
                        if office_name(o["office"]) in LEADER_OFFICES
                        and re.fullmatch(
                            r"(?:[A-Z][a-z]*\.?|Mc[A-Z][a-z]+|[A-Z][a-z]+)(?:\s(?:[A-Z]\.|Mc[A-Z][a-z]+|[A-Z][a-z]+))+", o["name"]
                        )
                    ]
        if officers:
            js = [{"node_id": node, "title": title} for node, title in journals]
            path.write_text(render_officers(path.parent, js, officers), encoding="utf-8")
            written[sdir] = len(officers)
    return written


def main(argv: list[str] | None = None) -> int:
    assert __doc__ is not None
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", type=Path, default=Path("ars"))
    ap.add_argument("--pdf-dir", type=Path, default=PDF_DIR)
    ap.add_argument("--memory", action="store_true", help="the Arizona Memory journals, 1922-1996 (journal-members.md)")
    ap.add_argument("--only", help="with --memory: these sessions (slugs, comma-separated)")
    ap.add_argument("--officers", action="store_true", help="the early journals' officers pages (journal-officers.md)")
    ap.add_argument("--manifest", type=Path, default=latest_manifest(), help="with --memory: its held journals too")
    ap.add_argument("--compare", type=Path, help="with --memory: write the comparison with the index here")
    ap.add_argument("--index-members", type=Path, default=Path("data/research/index_extract/members_1922_1996.tsv"))
    ap.add_argument("--index-officials", type=Path, default=Path("data/research/index_extract/officials_1922_1996.tsv"))
    args = ap.parse_args(argv)
    if args.memory:
        done = write_memory(args.root, MEMORY_DIR, set(args.only.split(",")) if args.only else None, args.manifest)
        for slug, s in done.items():
            print(
                f"{slug}: senate {s['counts']['senate']}, house {s['counts']['house']}, officers {len(s['officers'])}, "
                f"changes {len(s['changes'])}, second reading {s['second']}",
                file=sys.stderr,
            )
        if args.compare:
            args.compare.write_text(compare_report(done, args.index_members, args.index_officials), encoding="utf-8")
        return 0
    if args.officers:
        for sdir, n in write_early_officers(args.root, args.pdf_dir).items():
            print(f"{sdir}: {n} officers", file=sys.stderr)
        return 0
    for sdir, n in write_all(args.root, args.pdf_dir).items():
        print(f"{sdir}: {n} members", file=sys.stderr)
    return 0


def load_journals(fm: dict) -> list[dict]:
    """The journals a ``members.md`` written here names: node_id, title, source_url and chambers."""
    return [
        {"node_id": str(n), "title": t, "source_url": u, "chambers": c.split(",")}
        for n, t, u, c in zip(
            fm.get("journal_nodes") or [],
            fm.get("journal_titles") or [],
            fm.get("journal_urls") or [],
            fm.get("journal_chambers") or [],
            strict=False,
        )
    ]


# --- the Arizona Memory journals, 1922-1996 -----------------------------------------------------------------------
#
# From 1922 the House and Senate journals print their chamber's roster at the front ("MEMBERS OF THE HOUSE OF
# REPRESENTATIVES"), and from the 1920s a page of the chamber's officers, later its leadership. The library's text
# layer keeps each word's place on the page, and the roster's columns are read from those places:
#
# - 1922-1966, by county: ``Cochise County ____ Howard Barkell ____ R.`` (with the home town after it from 1927), or
#   name first: ``Kitchel, Dan S. (D) ____ Cochise ____ Bisbee ____ Retired`` (the 1965 Senate);
# - 1966 on, by district: ``1  Mohave,  John U. Hays .... R  Hays Ranch, Box 395``, the district's number on its first
#   member's line and its counties down the column beside its members.
#
# A row is a line with a party (D, R, "(D)"); the name is the text before the party that is no county or district.
# ``--memory`` writes each session's rosters beside it as ``journal-members.md`` and its officers as
# ``journal-officers.md``, a second source beside the Session Laws' rosters the index reads (``members.md``), which
# they do not replace: ``journal_rosters_compare`` lists where the two differ.

MEMORY_DIR = Path("data/research/azmemory_downloads/journals")
MEMORY_MEMBERS = "journal-members.md"
MEMORY_OFFICERS = "journal-officers.md"
MEMORY_SOURCE = "journal text layer"
MEMORY_VERSION = 1
_MEMORY_COUNTIES = COUNTIES + ["La Paz"]  # La Paz from 1983
_ORDINALS = (
    "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth "
    "sixteenth seventeenth eighteenth nineteenth"
).split()
_TENS = {"twenty": 20, "thirty": 30, "forty": 40}
_LEADER_RUN = re.compile(r"(?:[._·•\-~—–=:;,'`\"!|*]\s?){3,}|_+")
_PARTY_CELL = re.compile(r"^[.,·•]?\s?\(?(D|R|Dem|Rep|n)[\).:_L]*$")  # ".D", "·R", "n" (a D) as read
_HEADING = re.compile(
    r"MEMBERS\s+OF\s+THE\s+(S\s?E\s?N\s?A\s?T\s?E|HOUSE)"
)  # in capitals: not "the members of the House" in a day's text


def ordinal(word: str) -> int | None:
    """ "Twenty-Sixth" -> 26, "Eighth" -> 8, "Fortieth" -> 40."""
    w = word.lower().replace("—", "-")
    if w in _ORDINALS:
        return _ORDINALS.index(w) + 1
    tens, _, unit = w.partition("-")
    if not unit and tens.endswith("ieth") and tens[:-4] + "y" in _TENS:
        return _TENS[tens[:-4] + "y"]
    if tens in _TENS and unit in _ORDINALS[:9]:
        return _TENS[tens] + _ORDINALS.index(unit) + 1
    return None


def session_slugs(title: str) -> list[str]:
    """The sessions an Arizona Memory journal's title names ("1957, HJ Twenty-Third Leg, 1st RS" ->
    23rd-legislature-1st-regular-session; "1933, SJ Eleventh Leg, 1st and 2nd SSs" -> both special sessions)."""
    m = re.search(r"\b[HS]J\s+([A-Za-z-]+)\s+Leg,\s*(.+?)\s*$", title)
    if not m or not (leg := ordinal(m.group(1))):
        return []
    suffix = lambda n: "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    base = f"{leg}{suffix(leg)}-legislature-"
    part = m.group(2).replace("First", "1st")
    kind = "regular" if re.search(r"\bRS\b", part) else "special" if re.search(r"\bSSs?\b", part) else None
    if not kind:
        return []
    nums = re.findall(r"(\d+)(?:st|nd|rd|th)", part)
    if not nums:
        return [f"{base}{kind}-session"]
    return [f"{base}{n}{suffix(int(n))}-{kind}-session" for n in nums]


Word = tuple[float, float, str, float]  # left, right, text, middle


def page_lines(page) -> list[list[Word]]:
    """The page's words as lines, top to bottom: (left, right, text, middle) left to right."""
    lines: dict[float, list[Word]] = {}
    for x0, y0, x1, y1, t, *_ in page.get_text("words"):
        y = (y0 + y1) / 2
        key = next((k for k in lines if abs(k - y) < 3.5), y)
        lines.setdefault(key, []).append((x0, x1, t, y))
    return [sorted(lines[k]) for k in sorted(lines)]


def tesseract_lines(ocr_dir: Path, page: int) -> list[list[Word]] | None:
    """A page's words as Tesseract read them (the cache's ``pNNNN.tsv.gz``, ``azlex_tools.ocr.ocr``) as lines like
    ``page_lines``, in the PDF's points; None where the page has no reading."""
    import gzip
    import json

    tsv = ocr_dir / f"p{page:04d}.tsv.gz"
    if not tsv.exists():
        return None
    meta = ocr_dir / f"p{page:04d}.json"
    dpi = json.loads(meta.read_text()).get("dpi", 300) if meta.exists() else 300
    k = 72 / dpi
    lines: dict[tuple, list[Word]] = {}
    with gzip.open(tsv, "rt", encoding="utf-8", errors="replace") as f:
        next(f, None)
        for row in f:
            c = row.rstrip("\n").split("\t")
            if len(c) < 12 or c[0] != "5" or not c[11].strip():
                continue
            left, top, width, height = (int(x) for x in c[6:10])
            key = (int(c[2]), int(c[3]), int(c[4]))  # block, paragraph, line
            lines.setdefault(key, []).append((left * k, (left + width) * k, c[11], (top + height / 2) * k))
    # Tesseract's lines by their middle, top to bottom; its blocks split a printed line into columns: rejoin them
    merged: dict[float, list] = {}
    for words in sorted(lines.values(), key=lambda ws: sum(w[3] for w in ws) / len(ws)):
        y = sum(w[3] for w in words) / len(words)
        key = next((m for m in merged if abs(m - y) < 4), y)
        merged.setdefault(key, []).extend(words)
    return [sorted(merged[y]) for y in sorted(merged)]


def cells(line: list[Word], gap: float = 12) -> list[tuple[float, float, str]]:
    """A line's cells, (left, right, text): words apart by more than ``gap`` or by a run of leaders; a bracketed party on its
    own ("Huso, William (D)")."""
    out: list[list] = []
    end = None  # the right edge of the last word, None after a leader
    for x0, x1, t, *_ in line:
        pieces = _LEADER_RUN.split(t)
        for i, piece in enumerate(pieces):
            piece = piece.strip()
            if not piece or not re.search(r"[A-Za-z0-9]", piece):
                end = None
                continue
            new = (
                i > 0
                or end is None
                or not out
                or x0 - end > gap
                or bool(re.fullmatch(r"\([DR]\)\W*", piece))
                or bool(re.fullmatch(r"\([DR]\)\W*", out[-1][2]))
            )
            if new:
                out.append([x0, x1, piece])
            else:
                out[-1][1] = x1
                out[-1][2] += " " + piece
            end = x1 if i == len(pieces) - 1 else None
    return [(a, b, t) for a, b, t in ((a, b, t.strip(" _·-~,:;'`|!*")) for a, b, t in out) if t]


def counties_in(text: str) -> list[str] | None:
    """The counties a cell names ("Cochise County", "Pima&", "Coconino,", "& Navajo", "Santa Cruz") or None."""
    t = re.sub(r"\b(?:County|Co\.?|Counties)\b", " ", text, flags=re.I)
    parts = [p.strip(" .,&_'~") for p in re.split(r"[,&]|\band\b", t) if p.strip(" .,&_'~")]
    if not parts:
        return [] if re.fullmatch(r"\W*(?:&|and)?\W*", text) else None
    out = []
    for p in parts:
        if len(p.split()) > 2 or (len(p.split()) == 2 and p.lower() not in ("santa cruz", "la paz")):
            return None
        c = _memory_county(p)
        if not c:
            return None
        out.append(c)
    return out


def _memory_county(word: str) -> str | None:
    w = re.sub(r"[^a-z ]", "", word.lower()).strip()
    if len(w) < 4:
        return None
    for c in _MEMORY_COUNTIES:
        if w == c.lower():
            return c
    best = difflib.get_close_matches(w, [c.lower() for c in _MEMORY_COUNTIES], n=1, cutoff=0.75)
    return next((c for c in _MEMORY_COUNTIES if best and c.lower() == best[0] and c.lower()[0] == w[0]), None)


def _district(token: str) -> int | None:
    """A district's number as read: "14", "l6" (16), "2o" (20), "2L" (21), "Z" (2), "L" (1)."""
    t = token.rstrip(".-_")
    if not re.fullmatch(r"[\dlILoOzZ]{1,2}|[\dlILzZ][SB]", t) or re.fullmatch(r"[oO]+", t):  # "ZS": 25
        return None
    n = int(t.translate(str.maketrans("lILoOzZSB", "111002258")))
    return n if 1 <= n <= 30 else None


def _peel(text: str) -> tuple[list[str], str, int | None]:
    """The district's number and the counties at the front of a cell ("1 Mohave", "z Coconino, Sam A. McConnell"),
    and the rest."""
    words, out, district = text.split(), [], None
    while words:
        if district is None and not out and len(words) >= 2 and (d := _district(words[0])) is not None:
            district, words = d, words[1:]
            continue
        two = " ".join(words[:2]).rstrip(",")
        if len(words) >= 2 and two.lower() in ("santa cruz", "la paz"):
            out.append(_memory_county(two) or two)
            words = words[2:]
            continue
        if words[0].strip(",&") and (c := counties_in(words[0])):
            out += c
            words = words[1:]
            continue
        if words[0] in ("&", "and") and out:
            words = words[1:]
            continue
        break
    return out, " ".join(words), district


def _party(text: str) -> str | None:
    m = _PARTY_CELL.match(text.strip())
    return ("D" if m.group(1) == "n" else m.group(1)[0]) if m else None


def _person(text: str) -> str | None:
    """A cell's text as a member's name ("Kitchel, Dan S." -> "Dan S. Kitchel"), or None."""
    t = re.sub(r"\s+", " ", text).strip(" ,;:_-")
    t = re.sub(r"^0\.(?=\s*[A-Z])", "O.", t)  # "0. S. FRENCH" (1955): the O read as a zero
    t = re.sub(r"^[^A-Za-z\"“]+", "", t)
    t = re.sub(r"^(?:[a-z]{1,2}\s+)+(?=[A-Z])", "", t)  # "o o James J. Sossaman": specks before the name
    t = re.sub(r"\s*\((?:[A-Z][a-z]+\s+)?[A-Z][a-z]+\s+County\)$", "", t)  # "E. L. JAMESON (Mohave County)" (1947)
    t = re.sub(r"(?<=[a-z]{3})[j\]]\.(?=\s+[A-Z])", " J.", t)  # "Donnaj. Gagnon", "Donna]. Gagnon" (1994-1996): the J's initial
    t = re.sub(r"(?<=[A-Za-z]{3})\.$", "", t)  # "Udall." (not "Jr." or "J.")
    t = re.sub(r"(?<=[a-z])[:·;](?=[a-z])", "", t)  # "McCo:rmick", "Rogei·s": a speck in a word
    t = re.sub(r"^(?:[LlIzZ]|Cruz)\s+(?=[A-Z][a-z])", "", t)  # "L Louis B. Ellsworth": district 1 ("L"), "Santa | Cruz"
    t = re.sub(r"\b([A-Z]),(?=\s+[A-Z(])", r"\1.", t)  # "C, T. Reddington": an initial's stop read as a comma
    t = re.sub(r"\b([A-Z]),\.", r"\1.", t)  # "Robert E,. Morrow"
    t = re.sub(r"\b([A-Z])[·•]", r"\1.", t)  # "A· C. Bernard"
    t = re.sub(r"(?<=[A-Za-z] )0\.(?= [A-Z])", "O.", t)  # "James 0. Thomas" (1975 House): the initial O read as a zero
    t = re.sub(r"\b([A-Z]) ([a-z]{2,})", r"\1\2", t)  # "J oseph N. Curtis": a name read apart
    t = re.sub(r",?\s*\bM\.\s?D\.?(?=,|\s|$)", "", t).strip(" ,")  # "Singer, Paul L., M.D."
    big = [w for w in t.split() if len(w.strip(".,")) > 1]
    if (
        big and sum(w.isupper() or bool(re.match(r"(?:Mc|Mac)[A-Z]{2}", w)) for w in big) > len(big) / 2
    ):  # "MARK W. KILLIAN", "ROBERT J. McLENDON"
        t = " ".join(_title(w) for w in t.split())
    if not _name_ok(t) and not re.fullmatch(r"[A-Z][a-z]+", t):
        return None
    if re.search(r"\b(?:Speaker|President|Clerk|Secretary|Sergeant|Chaplain|Member|Party|District|Address)\b", t):
        return None
    # "Kitchel, Dan S.", "De Long, William", not "Frank W. Sharpe, Jr." nor "John U, Hays" (a stop read as a comma)
    if m := re.fullmatch(r"((?:(?:De|Del|La|Le|Van|Von|St\.?|Mc|Mac)\s+)?[A-Z][A-Za-z'’\-]+),\s+(.+)", t):
        if not re.fullmatch(r"(?:Jr|Sr|II|III|Mrs|Dr)\.?", m.group(2)):
            sur, given = m.group(1), m.group(2)
            suffix = re.search(r",?\s*\b(Jr|Sr|II|III)\.?$", given)
            given = given[: suffix.start()].strip(" ,") if suffix else given
            t = f"{given} {sur}" + (f", {suffix.group(1)}" if suffix else "")
    return t


def _title(word: str) -> str:
    """A word in capitals as a name is written: "KILLIAN" -> "Killian", "McLENDON" -> "McLendon", "O'CONNOR" ->
    "O'Connor"; an initial ("W.") as it is."""
    if len(word.rstrip(".,")) <= 1 or not word.isupper() and not re.match(r"(?:Mc|Mac)[A-Z]{2}", word):
        return word
    w = word.lower().capitalize()
    w = re.sub(r"^(Mc|Mac|O')([a-z])", lambda m: m.group(1) + m.group(2).upper(), w)
    return re.sub(r"-([a-z])", lambda m: "-" + m.group(1).upper(), w)


def roster_rows(lines: list[list[Word]], chamber: str, page: int, by_county: bool | None = None) -> list[dict]:
    """The members of one roster page's lines: each line with a party is one, its district and counties those beside
    it. ``by_county`` (to 1966): the county on the member's line or the last one above it, and a county's own district
    number where it has one; else (from 1967) every county down the column from the district's number to the next.
    None: by county where most members have a county on their line."""
    rows: list[dict] = []
    district, county, district_counties = None, None, collections.defaultdict(list)
    # the party column, where the lines with a party have it: a line with none there ("Mary Dwyer ____  Box 2774,
    # Phoenix") is a member whose party was not read
    xs = sorted(c[0] for line in lines for i, c in enumerate(cells(line)) if i > 0 and _party(c[2]))
    party_x = xs[len(xs) // 2] if len(xs) >= 3 else None
    for line in lines:
        cs = cells(line)
        if not cs:
            continue
        # ".D 208 W. Dale": the party, then the address (in the party column, or an address after it)
        for j, (x, x1, t) in enumerate(cs):
            if (m := re.match(r"(\S+)\s+(.+)", t)) and j and _party(m.group(1)):
                if (party_x is not None and abs(x - party_x) < 6) or re.match(r"(?:\d|P\.?\s?O|Box)", m.group(2)):
                    cs[j : j + 1] = [(x, x, m.group(1)), (x + 8, x1, m.group(2))]
                    break
        pi = next((i for i, (_, _, t) in enumerate(cs) if _party(t) and i > 0), None)
        if pi is None:  # "Richard G. Kleindienst. R.": the party run into the name
            for j, (x, x1, t) in enumerate(cs):
                if (m := re.fullmatch(r"(.+\S{3,}\.?)\s+([DR]\.?)", t)) and len(m.group(1).split()) >= 2:
                    cs[j : j + 1] = [(x, x1, m.group(1)), (x1, x1, m.group(2))]
                    pi = j + 1
                    break
        if pi is None and party_x is None and len(cs) >= 3 and counties_in(cs[1][2]) and "," in cs[0][2]:
            # "Bollinger, C. Clyde ...... Mohave ...... Oatman ...... Restaurant" (the 1949-1953 Senate): no party
            cs.insert(1, (cs[1][0], cs[1][0], "?"))
            pi = 1
        if pi is None and party_x is not None and not any(_OFFICES.search(t) for _, _, t in cs):
            k = next((i for i, c in enumerate(cs) if c[0] >= party_x - 6), None)
            if k and cs[k - 1][0] < party_x - 40:
                cs.insert(k, (party_x, party_x, "?"))
                pi = k
        own: list[str] = []
        name_parts, after, span = [], [], []
        for i, (x, x1, t) in enumerate(cs):
            if i == 0 and len(cs) > 2 and (d := _district(t)) is not None:
                district = d
                continue
            if (pi is None or i < pi) and (cs_ := counties_in(t)) is not None:
                if not name_parts:  # a county before the name
                    own += cs_
                    continue
            if pi is None:
                continue
            if i < pi and not name_parts:  # "Mohave & John U. Hays", "z Coconino, Sam A. McConnell": the county and
                # district run into the name
                lead, t, d = _peel(t)
                own += lead
                district = d if d is not None else district
            if i < pi and t:
                name_parts.append(t)
                span += [x, x1]
            elif i > pi:
                after.append(t)
        district_counties[district] += own
        if own:
            county = own[-1]
        if pi is None or not name_parts:
            continue
        name, note = split_note(" ".join(name_parts))
        name = _person(name)
        if not name or len(name.split()) < 2 or re.match(r"(?:Rev|Rabbi|Elder|Father|Msgr|Bishop|Senators|Members)\b", name):
            continue  # a chaplain ("Rabbi Albert Plotkin"), a heading, a name cut short
        row_county = own[0] if own else None
        home = None
        for t in after:  # "Cochise Bisbee Retired" (1965 Senate): a county after the party, then the home
            if row_county is None and (cs_ := counties_in(t)):
                row_county = cs_[0]
                continue
            if home is None and re.fullmatch(r"[A-Z][A-Za-z.' ]{2,}", t) and not re.match(r"(?:P\.?\s?O|Box)\b", t):
                home = t.strip(" .")
            break
        rows.append(
            {
                "own_county": bool(own),
                "chamber": chamber,
                "name": name,
                "party": _party(cs[pi][2]),
                "box": (min(span), max(span), sum(w[3] for w in line) / len(line)) if len(line[0]) > 3 else None,
                "district": district,
                "county": row_county or county,
                "home": home,
                "note": note,
                "page": page,
            }
        )
    by_district = len({r["district"] for r in rows if r["district"] is not None}) >= 2
    if by_district and next((r["district"] for r in rows if r["district"] is not None), None) == 2:
        for r in rows:  # district 1's number missing from the text layer (the 1995 House)
            if r["district"] is not None:
                break
            r["district"] = 1
        district_counties[1] = district_counties[None] + district_counties[1]
    # 1953-1966 the House's counties have districts of their own ("Maricopa County, District 9"): the county stands on
    # the member's line, and the district is the county's
    if by_county is None:
        by_county = sum(r["own_county"] for r in rows) > len(rows) / 2
    for r in rows:
        if by_district and not by_county:
            r["counties"] = list(dict.fromkeys(district_counties.get(r["district"], [])))
        else:
            r["district"] = r["district"] if by_district else None
            r["counties"] = [r["county"]] if r["county"] else []
        del r["county"], r["own_county"]
    return rows


def _junk(name: str) -> int:
    """How much of a name looks misread: letters the alphabet of names lacks ("McCo:rmick", "Rogei·s"), a capital
    inside a word ("PuLsipher", not "McLendon" or "DeWitt"), digits."""
    odd = len(re.findall(r"[^A-Za-z .,'\"“”()\-]", name)) + len(re.findall(r"\d", name))
    caps = sum(
        1
        for w in re.findall(r"[A-Za-z']+", name)
        if re.search(r"[a-z][A-Z]", re.sub(r"^(?:Mc|Mac|De|La|Le|Van|O')(?=[A-Z])", "", w))
    )
    return odd + caps


def reread_name(row: dict, lines: list[list[Word]] | None) -> str | None:
    """The name in a row's box as another reading of the page gives it (Tesseract's, ``tesseract_lines``)."""
    if not lines or not row.get("box"):
        return None
    x0, x1, y = row["box"]
    words = [w for line in lines for w in line if abs(w[3] - y) < 5 and x0 - 4 <= (w[0] + w[1]) / 2 <= x1 + 4]
    text = " ".join(t for _, _, t in cells(sorted(words), gap=20))
    return _person(_peel(text)[1]) if text else None


def second_reading(rows: list[dict], ocr_dir: Path | None) -> dict[str, int]:
    """A surname the text layer misread ("McCo:rmick", "McQuiUan", ``_junk``) as Tesseract reads it in the row's box,
    where Tesseract's is clean and like it ("McCormick"); the given names stay the text layer's, which Tesseract reads
    worse on these pages. ``read`` says where the name is from. Returns counts."""
    pages: dict[int, list | None] = {}
    n: collections.Counter = collections.Counter()
    for r in rows:
        r["read"] = "text layer"
        if ocr_dir is None:
            continue
        if r["page"] not in pages:
            pages[r["page"]] = tesseract_lines(ocr_dir, r["page"])
        other = reread_name(r, pages[r["page"]])
        if not other:
            n["no second reading"] += 1
            continue
        mine, theirs = r["name"].split(), other.split()
        sur = next((i for i in range(len(mine) - 1, -1, -1) if not re.fullmatch(r"(?:Jr|Sr|II|III)\.?,?", mine[i])), -1)
        tsur = next((w for w in reversed(theirs) if not re.fullmatch(r"(?:Jr|Sr|II|III)\.?,?", w)), "")
        a, b = re.sub(r"[^a-z]", "", mine[sur].lower()), re.sub(r"[^a-z]", "", tsur.lower())
        if a == b:
            n["surname agrees"] += 1
        elif _junk(mine[sur]) > _junk(tsur) == 0 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.75:
            r["text_layer"] = r["name"]
            r["name"] = " ".join(mine[:sur] + [tsur.strip(",")] + mine[sur + 1 :])
            r["read"] = "text layer, surname Tesseract"
            n["surname from tesseract"] += 1
        else:
            n["surname differs"] += 1
    return dict(n)


def journal_roster(doc, first_pages: int = 45, year: int | None = None, own: str | None = None) -> tuple[list[dict], list[int]]:
    """The members a journal's front pages list, and the pages they stand on: from a "MEMBERS OF THE ..." heading on,
    page after page while the pages give members. Before any heading, a page of members is of the journal's ``own``
    chamber (the 1991 House journal's scan lacks the roster's first page, and its heading)."""
    out, pages, chamber = [], [], None
    by_county = None if year is None else year < 1967
    n = min(first_pages, len(doc))
    heads = [(i, h.group(1)[0] == "S") for i in range(n) if (h := _HEADING.search(doc[i].get_text()))]
    # the other chamber's roster heading first, with the journal's own roster before it lacking its heading
    headless = bool(own and heads and heads[0][1] != (own == "senate"))
    for i in range(n):
        page = doc[i]
        head = _HEADING.search(page.get_text())
        if head:
            chamber = "senate" if head.group(1).startswith("S") else "house"
        if not chamber and headless and i < heads[0][0] and len(roster_rows(page_lines(page), str(own), i + 1, by_county)) >= 8:
            chamber = own
        if not chamber:
            continue
        rows = roster_rows(page_lines(page), chamber, i + 1, by_county)
        if len(rows) < 2 and not head:
            if pages:
                break
            continue
        out += rows
        if rows:
            pages.append(i + 1)
    return out, pages


_OFFICES = re.compile(
    r"\b(?:Speaker|President|Chief\s+Clerk|Secretary(?!\s+(?:to|of\s+State))|Sergeant[\s-]+at[\s-]+Arms|Chaplain|"
    r"(?:Majority|Minority)\s+Floor\s+Leader|(?:Majority|Minority|Assistant\s+\w+)\s+(?:Leader|Whip)|Floor\s+Leader|Whip|Pro\s+Tem\w*|Assistant\s+Chief\s+Clerk|"
    r"Assistant\s+Secretary)\b",
    re.I,
)
# 1912: "OFFICERS OF THE FIRST STATE LEGISLATURE", each chamber's list on a page of its own under that heading
_OFFICER_PAGE = re.compile(
    r"OFFICERS\s+OF\s+THE\s+(SENATE|HOUSE)|(HOUSE|SENATE)\s+LEADERSHIP|ELECTIVE\s+OFFICERS"
    r"|OFFICERS\s+OF\s+THE\s+[A-Z]+\s+ST\s?A\s?TE\s+LEGISLATURE",
    re.I,
)


# a chamber's heading over its leaders: "HOUSE LEADERSHIP", "OFFICERS OF THE SENATE", "HOUSE REPUBLICANS" (1977-1980)
_CHAMBER_HEAD = re.compile(
    r"\b(HOUSE|SENATE)\s+(?:LEADERSHIP|REPUBLICANS|DEMOCRATS)\b|OFFICERS\s+OF\s+THE\s+(SENATE|HOUSE)", re.I
)


def _office_only(text: str) -> str | None:
    """The office a cell is all of ("Speaker", "Minority Floor Leader", "Sergeant at Arms"), or None."""
    text = re.sub(r"(?<=[A-Za-z])-(?=[A-Za-z])", " ", text)  # "Sergeant-at-arms" (1955)
    o = _office(text)
    if not o or not _OFFICES.match(text.strip()):
        return None
    rest, want = re.sub(r"[^a-z]", "", text.lower()), re.sub(r"[^a-z]", "", o.lower())
    return o if rest in (want, want + "s") else None


def _officer_name(text: str) -> str | None:
    """A cell's text as an officer's name (``_person``), not one holding an office's words ("Sue Dye, Majority Whip")."""
    n = _person(text)
    return n if n and not _OFFICES.search(n) else None


# a name and the first words of its office, the rest on the line below: "Edward G. Guerrero, Minority" (1975)
_OFFICE_START = re.compile(r"(.+?),\s*((?:Majority|Minority|Assistant)(?:\s+(?:Majority|Minority))?)")


def _held_name(text: str) -> str | None:
    """A cell's text as the name over an office on the line below: two words or more (not "Presideni"), and not an
    office's words misread ("Assistant Secr-etary", "Secretray")."""
    n = _officer_name(text)
    if not n or len(n.split()) < 2:
        return None
    r = rosters._role(n.split())
    return n if not r or r[0] < 0.75 else None


def _name_and_office(text: str) -> tuple[str, str] | None:
    """(office, name) of a cell printed "Frank Kelley, Speaker" or "Sam A. McConnell, Jr., Speaker Pro Tempore"
    (1977-1980), or None."""
    name, comma, office = text.rpartition(",")
    if not comma or not (o := _office_only(office)) or not (n := _officer_name(name)):
        return None
    return o, n


def officer_rows(lines: list[list[Word]], chamber: str, page: int) -> list[dict]:
    """(chamber, office, name) from an officers or leadership page: "Dan P. Jones ...... Speaker", "Speaker ......
    MARK W. KILLIAN", "Frank Kelley, Speaker" (1977-1980), or a name with its office on the line below in the same
    column ("JOHN C. SMITH, JR." over "Speaker", 1953; "S. H. "Hal" Runyan," over "Assistant Minority Leader", 1978).
    A "HOUSE LEADERSHIP" / "SENATE LEADERSHIP" / "HOUSE REPUBLICANS" heading changes the chamber (not "SENATE AND
    HOUSE LEADERSHIP" over both), and so does the presiding officer heading each chamber's list: a Speaker's is the
    House's, a President's the Senate's."""
    out = []
    # the cells of the line above that are a name alone, or a name and the first word of its office ("Edward G.
    # Guerrero, Minority" over "Floor Leader", 1975)
    above: list[tuple[float, float, str, str]] = []
    for line in lines:
        text = " ".join(w[2] for w in line)
        h = _CHAMBER_HEAD.search(text)
        if h and not re.search(r"(?:HOUSE|SENATE)\s+AND\s+(?:HOUSE|SENATE)", text, re.I):
            chamber = "house" if (h.group(1) or h.group(2)).upper() == "HOUSE" else "senate"
            above = []
            continue
        cs = cells(line)
        got: list[tuple[str, str]] = []
        names: list[tuple[float, float, str, str]] = []
        if len(cs) >= 2 and not any(_name_and_office(t) for _, _, t in cs):
            left, right = cs[0][2], " ".join(t for _, _, t in cs[1:])
            if _OFFICES.match(right) and (n := _officer_name(left)) and (o := _office(right)):
                got.append((o, n))
            elif _OFFICES.match(left) and (n := _officer_name(right)) and (o := _office(left)):
                got.append((o, n))
        if not got:
            for x0, x1, t in cs:
                if pair := _name_and_office(t):
                    got.append(pair)
                elif (
                    up := [a for a in above if -5 <= x0 - a[0] <= 30 or abs((a[0] + a[1]) / 2 - (x0 + x1) / 2) < 25]
                    # else the nearest name starting left of it: offices set in their own indented column, "HARRY S.
                    # RUPPELIUS" at x 80 over "Speaker" at 155 (1955, 38727 p. 4)
                    # (a line of offices alone: not "RILLA s DEAN Assistant Secretary" under "LOUISE C. BRIMHALL
                    # Secretray", 1967)
                    or (
                        all(_office_only(c[2]) for c in cs)
                        and [a for a in above if -5 <= x0 - a[0] <= 90 and not any(a[0] < b[0] <= x0 + 5 for b in above)]
                    )
                ) and (o := _office_only(f"{up[0][3]} {t}".strip())):
                    got.append((o, up[0][2]))
                elif (m := _OFFICE_START.fullmatch(t)) and (n := _held_name(m.group(1))):
                    names.append((x0, x1, n, m.group(2)))
                elif n := _held_name(t):
                    names.append((x0, x1, n, ""))
        above = names
        for office, name in got:
            if re.match(r"Speaker\b(?! Pro)", office):
                chamber = "house"
            elif re.match(r"President\b(?! Pro)", office):
                chamber = "senate"
            out.append({"chamber": chamber, "office": office, "name": name, "page": page})
    return out


def _office(text: str) -> str | None:
    t = re.sub(r"[^A-Za-z \-]", "", text).strip()
    t = re.sub(r"\s+", " ", t).replace("Major ity", "Majority")
    # "Speaker Piro Tempore" (1986), "Speaker Pro Tern": the Pro read otherwise, the office still the Speaker's deputy
    t = re.sub(r"\b(Speaker|President)\s+P\w{0,3}o\s+T[eo]\w*", r"\1 Pro Tempore", t)
    m = _OFFICES.search(t)
    if not m:
        return None
    # "Speaker of the House", "Speaker Pro Tempore", "Majority Leader": the office as printed, title case
    word = re.match(
        r"(?:Assistant\s+)?[A-Za-z]+(?:[\s-]+(?:at|of|Pro|Tempore|Tem|Leader|Whip|Clerk|[Aa]rms|Secretary|"
        r"the|House|Senate|Floor|Chief)\b)*",
        t[m.start() :],
    )
    if not word:
        return None
    return (
        re.sub(r"\s+", " ", word.group(0))
        .strip()
        .title()
        .replace("At-Arms", "at-Arms")
        .replace(" Of ", " of ")
        .replace(" The ", " the ")
    )


# a journal's roster page, and the heading of its table ("Dis | County | Member | Party", "County | Representative")
_ROSTER_PAGE = re.compile(r"MEMBERS\s+OF\s+THE\s+(HOUSE|SENATE)\b")
_TABLE_HEAD = re.compile(r"\b(?:County|Dis|District)\b.*\b(?:Member|Representative|Senator|Party)\b", re.I)


def journal_officers(doc, first_pages: int = 30) -> list[dict]:
    """The officers and leaders a journal's front pages list."""
    out = []
    for i in range(min(first_pages, len(doc))):
        text = doc[i].get_text()
        if not (h := _OFFICER_PAGE.search(text[:600])):
            if r := _ROSTER_PAGE.search(text[:300]):
                # the roster's own page heads it with the presiding officer and staff ("FRANK KELLEY" over "Speaker",
                # 1977; "FRANK KELLEY  Speaker", 1979): the lines above the table's heading, so no member is read
                lines = page_lines(doc[i])
                head = next((k for k, ln in enumerate(lines) if _TABLE_HEAD.search(" ".join(w[2] for w in ln))), 0)
                out += officer_rows(lines[:head], r.group(1).lower(), i + 1)
            continue
        g = next(x for x in h.groups() if x) if any(h.groups()) else "HOUSE"
        out += officer_rows(page_lines(doc[i]), "senate" if g.upper() == "SENATE" else "house", i + 1)
    seen, kept = set(), []
    for o in out:
        k = (o["chamber"], o["office"], o["name"])
        if k not in seen:
            seen.add(k)
            kept.append(o)
    return kept


# the first day's election of the presiding officer: "On roll call, Mr. Stan Turley of District 8-B, Maricopa County,
# was elected Speaker of the House of Representatives" (1957-1977); "Senator Carpenter was elected President of the
# Senate" (1965)
_ELECTED = re.compile(
    r"\b(?:On\s+roll\s+call,?\s+(?:Mr|Mrs|Miss)\.?\s+(?P<name>[A-Z][^,]{2,40}?)\s+of\s+(?:District\s+[\w-]+,\s+)?"
    r"[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\s+County,?|Senator\s+(?P<sen>[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?))\s+was\s+(?:duly\s+)?"
    r"elected\s+(?P<office>Speaker|President)\s+of\s+the\s+(?:House|Senate)\b"
)
# the presiding officer named with a county when calling the chamber to order: 'The Speaker, W. L. "Tay" Cook, of
# Cochise County, called the House' (1958), '... Cook O'f Cochise County' (1962)
_CALLED = re.compile(
    r"\bThe\s+(?P<office>Speaker|President),\s+(?:(?:Mr|Mrs|Senator|Representative|Hon|Honorable)\.?\s+)?(?P<name>[A-Z][^,()]{2,40}?)"
    r",?\s+(?:of|O'?f)\s+(?:District\s+[\w-]+,\s+)?[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\s+[Cc]ounty\b"
)
# "order by Mr. Langham, Speaker of the House" (1951): a surname alone, matched to the one member who has it by the index
_MR_OFFICE = re.compile(r"\b(?:Mr|Mrs)\.\s+((?:Mc|Mac|De)?[A-Z][a-z]{2,}),\s+(Speaker|President)\b(?!\s+[Pp]ro\b)")
# the Speaker elected by surname and county, then taking the chair by full name: 'Mr. Cook (Cochise) was elected
# speaker ... Mr. W. L. "Tay" Cook took the chair' (1957)
_TOOK_CHAIR = re.compile(
    r"\bwas\s+(?:duly\s+)?elected\s+(?P<office>speaker|president)\b.{0,600}?\b(?:Mr|Mrs|Senator)\.?\s+"
    r"(?P<name>[A-Z][^,()]{2,40}?)\s+took\s+the\s+chair",
    re.I,
)
# the presiding officer named in the journal's own days: "Speaker Cook called the House to order", "President Carpenter"
# not a vote list's "The President Smith (Graham)", where the President's column runs into the next name (1955)
_NAMED = re.compile(
    r"(?<!The )(?<!the )\b(Speaker|President)\s+(?!Pro\b|Pro-|Of\b|The\b|And\b)((?:Mc|Mac|De)?[A-Z][a-z]{2,})\b(?!['’]s)"
)
_NOT_SURNAMES = {"Arizona", "The", "Mr", "Mrs", "Dr", "Reverend", "Rev", "Pastor", "Father", "Secretary", "Pledge",
                 "House", "Senate", "Representative", "County", "Legal", "Without", "Burton", "Dis"}  # fmt: skip


def journal_presiding(doc, kind: str, first_pages: int = 60) -> list[dict]:
    """The presiding officer a House or Senate journal's own text names (the officers pages aside): its first day's
    election (``_ELECTED``) with the name as printed, and the surname its days print after "Speaker" or "President"
    ("Speaker Akers called the House to order"), where one surname is three or more of them and at least twice the
    next (1976's Senate special session: Stump 24, Corbet 13, neither taken). The surname alone is matched to the
    session's member by the index; the page is the first that prints it."""
    office, chamber = ("Speaker", "house") if kind == "house journal" else ("President", "senate")
    out, called, counts, first, mr = [], [], collections.Counter(), {}, collections.Counter()
    for i in range(min(first_pages, len(doc))):
        text = re.sub(r"\s+", " ", doc[i].get_text())
        text = re.sub(r"(?<=[A-Za-z])- (?=[a-z])", "", text)  # "Mr. Rup- pelius, Speaker" (1956): a name broken at a line
        for m in _ELECTED.finditer(text):
            name = _person(m.group("name") or m.group("sen") or "")
            if m.group("office") == office and name and not out:
                out.append({"chamber": chamber, "office": office, "name": name, "page": i + 1})
        for m in _CALLED.finditer(text):
            name = _person(m.group("name"))
            if m.group("office") == office and name and len(name.split()) >= 2 and not called:
                called.append({"chamber": chamber, "office": office, "name": name, "page": i + 1})
        for m in _TOOK_CHAIR.finditer(text):
            name = _person(m.group("name"))
            if m.group("office").title() == office and name and len(name.split()) >= 2 and not called:
                called.append({"chamber": chamber, "office": office, "name": name, "page": i + 1})
        for name, word in _MR_OFFICE.findall(text):
            # not an address: "I think, Mr. President, Speaker of the House, ..." (1938)
            if word == office and name not in _NOT_SURNAMES and name not in ("President", "Speaker", "Chairman"):
                mr[name] += 1
                first.setdefault(name, i + 1)
        for word, name in _NAMED.findall(text):
            if word == office and name not in _NOT_SURNAMES:
                counts[name] += 1
                first.setdefault(name, i + 1)
    out += called
    top = counts.most_common(2)
    if top and top[0][1] >= 3 and (len(top) == 1 or top[0][1] >= 2 * top[1][1]):
        out.append({"chamber": chamber, "office": office, "name": top[0][0], "page": first[top[0][0]]})
    elif len(mr) == 1:  # "Mr. Langham, Speaker of the House", the only surname so printed
        name = next(iter(mr))
        out.append({"chamber": chamber, "office": office, "name": name, "page": first[name]})
    return out


# a member's change during the session as the journal's body records it: "resignation of Elliott J. Flood, Yavapai
# County" (1941), "appointed ... to fill the vacancy", "the oath of office to Senator ...", "the death of Senator ..."
_CHANGE = re.compile(
    r"\b(?:resignation\s+of\s+(?:Senator|Representative|Mr\.|Mrs\.|Miss|Member)?\s*[A-Z]|"
    r"(?:appointed|named)\b.{0,120}\bto\s+fill\s+the\s+vacancy|vacancy\s+(?:created|caused|left)\s+by|"
    r"(?:death|passing)\s+of\s+(?:Senator|Representative|Member)\s+[A-Z]|"
    r"oath\s+of\s+office\s+to\s+(?:Senator|Representative|Member)(?:-(?:elect|designate))?\s+[A-Z]|"
    r"has\s+resigned\s+(?:as|from)\s+(?:a\s+)?(?:Senator|Representative|member|the\s+(?:Senate|House)))"
)
# a sentence's end: not the stop of an initial ("Elliott J. Flood") or of "Mr.", "Mrs.", "No."
_SENTENCE_END = re.compile(r"(?<!\b[A-Z])(?<!\bMr)(?<!\bMrs)(?<!\bDr)(?<!\bNo)(?<!\bSt)\.\s+(?=[A-Z])")
_NOTE = re.compile(r"\s*\(([^)]*(?:resign|deceas|died|appoint|replac|sworn|elected|vice)[^)]*)\)", re.I)


def journal_changes(doc, skip: int = 0) -> list[dict]:
    """Sentences on a member resigning, dying or being appointed or sworn in to a seat, with their pages: candidates
    to read on the page."""
    out = []
    for i in range(skip, len(doc)):
        text = re.sub(r"-\s*\n\s*", "", doc[i].get_text())
        text = re.sub(r"\s+", " ", text)
        if text.count(";") > 15:  # an index or a list of bills' titles
            continue
        for x in _SENTENCE_END.split(text):
            if m := _CHANGE.search(x):  # the sentence, or 200 characters either side where the stops were not read
                x = x if len(x) <= 400 else x[max(0, m.start() - 200) : m.end() + 200]
                out.append({"page": i + 1, "text": x.strip()})
    return out


def split_note(name: str) -> tuple[str, str | None]:
    """A roster's bracketed note on a member ("Elliott Flood (resigned)") apart from the name."""
    notes = _NOTE.findall(name)
    return _NOTE.sub("", name).strip(" ,"), "; ".join(n.strip() for n in notes) or None


def held_journals(manifest: Path | None) -> list[dict]:
    """The manifest's House and Senate journals of 1922-1996 held before the downloads (its note "held: <path>", the
    1927-1945 and 1971-1979 regular sessions' in ``journals_early/pdf``): node_id, year, kind, title, and the PDF."""
    import csv

    if manifest is None or not manifest.exists():
        return []
    out = []
    with open(manifest, encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            held = re.match(r"held:\s*(\S+\.pdf)", r.get("note") or "")
            if held and r["kind"] in ("house journal", "senate journal") and 1922 <= int(r["year"]) <= 1996:
                out.append({"node_id": r["node_id"], "year": r["year"], "kind": r["kind"], "title": r["title"], "pdf": held[1]})
    return out


def latest_manifest(manifest_dir: Path = Path("data/research/azmemory_manifest")) -> Path | None:
    return max(manifest_dir.glob("manifest_*.tsv"), default=None)


def memory_journals(
    list_tsv: Path = MEMORY_DIR / "list.tsv", root: Path = Path("ars"), manifest: Path | None = None
) -> dict[str, list[dict]]:
    """session slug -> the journals of it (node_id, year, kind, title), 1922-1996, from the downloads' list and the
    journals the manifest says are held elsewhere (``held_journals``). A legislature's only regular session ("RS") is
    its "1st-regular-session" where the session folders name it so."""
    import csv

    out: dict[str, list[dict]] = collections.defaultdict(list)
    with open(list_tsv, encoding="utf-8") as f:
        listed = list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))
    known = {r["node_id"] for r in listed}
    for r in listed + [h for h in held_journals(manifest) if h["node_id"] not in known]:
        if 1922 <= int(r["year"]) <= 1996 and "Index" not in r["title"]:
            for slug in session_slugs(r["title"]):
                first = slug.replace("-regular-session", "-1st-regular-session")
                if slug.endswith("legislature-regular-session") and not any(root.glob(f"*/{slug}")):
                    slug = first if any(root.glob(f"*/{first}")) else slug
                out[slug].append(r)
    return out


def merge_rosters(by_journal: dict[str, list[dict]]) -> tuple[list[dict], dict]:
    """One chamber list from each journal of a session: a member the House and the Senate journal (or two volumes) both
    list once, with the journals that list them; counts of what each holds."""
    from azlex_tools.people import persons

    out: list[dict] = []
    for node, rows in by_journal.items():
        for r in rows:
            a = persons.parse_name(r["name"])
            hit = next(
                (
                    o
                    for o in out
                    if o["chamber"] == r["chamber"]
                    # (not two members one journal lists apart, of two counties: "A. J. Morgan" of Cochise and "John
                    # M. Morgan" of Pima, the 1927 House's roll call)
                    and not (
                        node in o["nodes"]
                        and r.get("counties")
                        and o.get("counties")
                        and set(r["counties"]) != set(o["counties"])
                    )
                    and a
                    and (b := persons.parse_name(o["name"]))
                    and persons.edit1(a[0], b[0])
                    and persons.given_ok(a[1], b[1])
                ),
                None,
            )
            if hit:
                hit["nodes"].append(node)
                for k in ("party", "district", "home"):
                    hit[k] = hit[k] or r[k]
                hit["counties"] = hit["counties"] or r["counties"]
            else:
                out.append({**r, "node": node, "nodes": [node]})
    counts = {c: sum(1 for m in out if m["chamber"] == c) for c in ("senate", "house")}
    return out, counts


def render_memory(sdir: Path, journals: list[dict], members: list[dict], pages: dict[str, list[int]], changes) -> str:
    fm = {
        "kind": "journal-members",
        "session": sdir.name,
        "year": int(sdir.parent.name),
        "version": MEMORY_VERSION,
        "source": MEMORY_SOURCE,
        "source_pages": [f"{j['node_id']} p{p}" for j in journals for p in pages.get(j["node_id"], [])],
        "journal_nodes": [j["node_id"] for j in journals],
        "journal_titles": [j["title"] for j in journals],
        "journal_urls": [vlm_url(j["node_id"]) for j in journals],
        "senate": sum(1 for m in members if m["chamber"] == "senate"),
        "house": sum(1 for m in members if m["chamber"] == "house"),
        "with_district": sum(1 for m in members if m["district"] is not None),
    }
    lines = [
        frontmatter.dump(fm),
        "The members of the Senate and the House of Representatives as the rosters at the front of the session's "
        "journals list them, read from the Arizona Memory scans' text layer (`azlex_tools.journals.journal_rosters`). A second "
        "source beside the Session Laws' roster (`members.md`), which it does not replace. Names are as printed and as "
        "read: check a name against the page before relying on its spelling.",
        "",
    ]
    for c in ("senate", "house"):
        rows = [m for m in members if m["chamber"] == c]
        if not rows:
            continue
        lines += [
            f"## {'Senate' if c == 'senate' else 'House of Representatives'}",
            "",
            "| name | party | district | counties | home | node | page | note | read |",
            "|---|---|---:|---|---|---|---:|---|---|",
        ]
        for m in rows:
            read = m["read"] + (f" ({m['text_layer']})" if m.get("text_layer") else "")
            lines.append(
                f"| {m['name']} | {m['party'] or ''} | {m['district'] or ''} | {', '.join(m['counties'])} | "
                f"{m['home'] or ''} | {m['node']} | {m['page']} | {m.get('note') or ''} | {read} |"
            )
        lines.append("")
    if changes:
        lines += [
            "## Changes during the session",
            "",
            "Sentences of the journals on a member resigning, dying or appointed to a seat, as read (to check on the page).",
            "",
            "| node | page | text |",
            "|---|---:|---|",
        ]
        lines += [f"| {c['node']} | {c['page']} | {c['text'].replace('|', '/')} |" for c in changes]
        lines.append("")
    return "\n".join(lines)


def render_officers(sdir: Path, journals: list[dict], officers: list[dict]) -> str:
    fm = {
        "kind": "journal-officers",
        "session": sdir.name,
        "year": int(sdir.parent.name),
        "version": MEMORY_VERSION,
        "source": MEMORY_SOURCE,
        "source_pages": sorted({f"{o['node']} p{o['page']}" for o in officers}),
        "journal_nodes": [j["node_id"] for j in journals],
        "journal_titles": [j["title"] for j in journals],
        "journal_urls": [vlm_url(j["node_id"]) for j in journals],
        "officers": len(officers),
    }
    lines = [
        frontmatter.dump(fm),
        "The officers and leaders of the Senate and the House of Representatives as the front of the session's "
        "journals lists them (`azlex_tools.journals.journal_rosters`), read from the scans' text layer.",
        "",
        "| chamber | office | name | node | page |",
        "|---|---|---|---|---:|",
    ]
    lines += [f"| {o['chamber']} | {o['office']} | {o['name']} | {o['node']} | {o['page']} |" for o in officers]
    return "\n".join(lines) + "\n"


OCR_DIRS = (MEMORY_DIR.parent / "ocr", MEMORY_DIR.parent / "ocr_front")


# The roster pages of the 1922-1996 journals whose text layer gives no roster, read instead by the two vision models
# and Tesseract, a member kept where two of the three agree (``agree``): node -> [(page, chamber, where the list starts,
# where it ends)], the bounds a regex on the page's text (None: the page's start or end).
VLM_PAGES: dict[str, list[tuple[int, str, str | None, str | None]]] = {
    # 1927 House: no roster page; the first day's roll call of the members-elect, by county, then the credentials report
    "334023": [
        (1, "house", r"members-elect\s+present:?", None),
        (2, "house", None, r"Without objection|The Chairman|Committee on Credentials"),
    ],
    # 1933 House: "MEMBERS OF THE HOUSE OF REPRESENTATIVES", its text layer read past use ("MEMBEBS ... REPBESENTATIVES")
    "252054": [(4, "house", None, None), (5, "house", None, None)],
    # 1943 Senate: the roster page (PDF p. 4) blank in the scan; the credentials report's list, name then county
    "45412": [(6, "senate", r"entitled\s+to\s+seats\s+as\s+follows:?", None)],
}
VLM_READERS = ("glm-ocr", "deepseek-ocr-2")
# a list's end where no bound is given: the sentence after it ("Mr. Henning moved the adoption of the report", 1943)
_LIST_END = re.compile(r"\b(?:moved|seconded|Motion\s+by)\b")
# a member the credentials report seats who missed the roll call: "... as well as Mr. Norviel who was absent at time
# roll was called, are qualified and entitled to their seats" (1927 House p. 2)
_SEATED_ABSENT = re.compile(r"as\s+well\s+as\s+(?:Mr|Mrs|Miss)\.?\s+([A-Z][a-z'’]+)\s+who\s+was\s+absent")
# a party with a note on the member: "D (Resigned)" (1933 House, J. Lee Loveless)
_PARTY_NOTE = re.compile(r"^([DR])\.?\s*\(([A-Za-z ]+)\)$")


def vlm_page_text(text: str, start: str | None = None, end: str | None = None) -> str:
    """A reading of a roster page set for ``parse_text``: within its bounds (the list's end where none is given:
    ``_LIST_END``), initials apart ("H.H.Baker" for "H. H. Baker"), and a run of leaders with a stray stop in it one
    leader ("Paul C. Keefe .......... . Yavapai", 1943 Senate p. 6, read as a name, a "." and a county)."""
    if start and (m := re.search(start, text)):
        text = text[m.end() :]
    if end and (m := re.search(end, text)):
        text = text[: m.start()]
    elif not end and start and (m := _LIST_END.search(text)):
        text = text[: text.rfind("\n", 0, m.start()) + 1] if "\n" in text[: m.start()] else text[: m.start()]
    text = re.sub(r"\b([A-Z])\.(?=[A-Z][a-z]|[A-Z]\.)", r"\1. ", text)
    text = re.sub(r"(?<=[a-z])\.(?=[A-Z][a-z])", ". ", text)
    return re.sub(r"(?:\s*[.·…]){3,}(?:\s+[.·…])*\s*", " ........ ", text)


def vlm_roster(node: str, ocr_dir: Path | None) -> tuple[list[dict], list[int], dict]:
    """The members of a journal's ``VLM_PAGES``, as two of GLM-OCR, DeepSeek-OCR-2 and Tesseract (the OCR cache's
    page text) read them: rows as ``journal_roster`` gives them, ``read`` naming the readers; and the counts."""
    rows, pages, counts = [], [], {}
    for page, chamber, start, end in VLM_PAGES.get(node, []):
        texts = {r: body for (r, part), (_, body) in vlm.readings(node, page).items() if part is None and r in VLM_READERS}
        tess = ocr_dir / f"p{page:04d}.txt" if ocr_dir else None
        if tess is not None and tess.exists():
            texts["tesseract"] = tess.read_text(encoding="utf-8", errors="replace")
        if len(texts) < 2:
            continue
        kept, n = agree({r: parse_text(vlm_page_text(t, start, end), chamber) for r, t in texts.items()})
        counts[f"{node} p{page}"] = n
        for m in kept:
            note, party = None, m["party"]
            if (pn := _PARTY_NOTE.match(m.get("home") or "")) and not party:
                party, note, m["home"] = pn.group(1), pn.group(2).lower(), None
            rows.append(
                {"chamber": chamber, "name": m["name"], "party": party, "district": None,
                 "counties": [m["county"]] if m["county"] else [], "home": m.get("home"), "page": page, "note": note,
                 "read": m["read_by"].replace("glm-ocr", "GLM-OCR").replace("deepseek-ocr-2", "DeepSeek-OCR-2").replace("tesseract", "Tesseract")}
            )  # fmt: skip
        # one the credentials report seats who missed the roll call, as every reading of the page names him
        absent = {r: set(_SEATED_ABSENT.findall(re.sub(r"\s+", " ", t))) for r, t in texts.items()}
        if len(absent) == 3 and (both := set.intersection(*absent.values())):
            for name in sorted(both - {r["name"].split()[-1] for r in rows}):
                rows.append(
                    {"chamber": chamber, "name": name, "party": None, "district": None, "counties": [], "home": None,
                     "page": page, "note": "absent at the roll call; the credentials report seats him",
                     "read": "GLM-OCR+DeepSeek-OCR-2+Tesseract"}
                )  # fmt: skip
        pages.append(page)
    return rows, pages, counts


def memory_session(slug: str, journals: list[dict], pdf_dir: Path = MEMORY_DIR, changes: bool = True, ocr_dirs=OCR_DIRS) -> dict:
    """A session's members, officers and changes from its journals."""
    import pymupdf

    rosters_, pages, officers, found, second = {}, {}, [], [], collections.Counter()
    for j in journals:
        with pymupdf.open(Path(j["pdf"]) if j.get("pdf") else pdf_dir / f"{j['node_id']}.pdf") as doc:
            own = {"house journal": "house", "senate journal": "senate"}.get(j.get("kind", ""))
            ocr_dir = next((d / j["node_id"] for d in ocr_dirs if (d / j["node_id"]).is_dir()), None)
            rows, ps = journal_roster(doc, year=int(j["year"]), own=own)
            offs = journal_officers(doc) + journal_presiding(doc, j.get("kind", ""))
            staff = {
                re.sub(r"[^a-z]", "", o["name"].lower())
                for o in offs
                if re.search(r"Clerk|Secretary|Sergeant|Chaplain", o["office"])
            }
            # the clerk or secretary on the roster's page, read as a member whose party was not read
            rows = [r for r in rows if r["party"] or re.sub(r"[^a-z]", "", r["name"].lower()) not in staff]
            second.update(second_reading(rows, ocr_dir))
            if j["node_id"] in VLM_PAGES:  # the roster the text layer does not give, as two of three readers read it
                read, ps_vlm, _ = vlm_roster(j["node_id"], ocr_dir)
                if read:
                    have = {r["chamber"] for r in rows}
                    rows = rows + [r for r in read if r["chamber"] not in have]
                    ps = sorted(set(ps) | set(ps_vlm))
            rosters_[j["node_id"]], pages[j["node_id"]] = rows, ps
            officers += [{**o, "node": j["node_id"]} for o in offs]
            if changes:
                found += [{**c, "node": j["node_id"]} for c in journal_changes(doc, skip=max(ps, default=0))]
    members, counts = merge_rosters(rosters_)
    seen, kept = set(), []
    for o in officers:
        k = (o["chamber"], o["office"], o["name"].lower())
        if k not in seen:
            seen.add(k)
            kept.append(o)
    return {
        "slug": slug,
        "year": int(journals[0]["year"]),
        "members": members,
        "pages": pages,
        "officers": kept,
        "changes": found,
        "counts": counts,
        "second": dict(second),
    }


def name_key(name: str) -> str:
    """A name's letters, the way the readings slip aside: spacing and case ("MARCYBYRD", "Art Hamil Ton"), l for I
    ("KlLLIAN"), and "\\/" for M ("J\\/L J. Flannon")."""
    from azlex_tools.people import persons

    n = name.replace("\\/", "m").replace("/\\", "m")
    return re.sub(r"[^a-z]", "", persons.fold(n)).replace("l", "i")


def same_officer(a: str, b: str) -> bool:
    """Two readings of one officer's name: the same letters (``name_key``), or one's surname in the other's letters
    ("Hamilton, Art" in "Art Hamil Ton"), or the surnames a letter or two apart ("Flannon" / "Hannon")."""
    from azlex_tools.people import persons

    ka, kb = name_key(a), name_key(b)
    if not ka or not kb:
        return False
    if ka == kb:
        return True
    # the same words in another order or with an initial more: "Barr, Burton" / "Burton Barr", "Rios, Peter" /
    # "Peter D. Rios" (the Session Laws' rosters print the surname first)
    words = lambda n: {name_key(w) for w in re.split(r"[\s,]+", n) if len(name_key(w)) >= 2}
    wa, wb = words(a), words(b)
    if wa and wb and (wa <= wb or wb <= wa) and min(len(wa), len(wb)) >= 2:
        return True
    # a long name a letter apart: "LALLUH RUTH" / "Lallah Ruth"
    if min(len(ka), len(kb)) >= 8 and difflib.SequenceMatcher(None, ka, kb).ratio() >= 0.9:
        return True
    sur = lambda n: name_key((persons.parse_name(n) or (n,))[0])
    sa, sb = sur(a), sur(b)
    if (len(sb) >= 5 and sb in ka) or (len(sa) >= 5 and sa in kb):
        return True
    raw = lambda n: re.sub(r"[^a-z]", "", persons.fold((persons.parse_name(n) or (n,))[0]))
    ra, rb = raw(a), raw(b)
    # the ending alike too: a capital misread at the front ("Fl" for H), not another surname ("Smith" / "Smyth")
    return min(len(ra), len(rb)) >= 5 and ra[-4:] == rb[-4:] and difflib.SequenceMatcher(None, ra, rb).ratio() >= 0.75


def canonical_names(sessions: list[dict]) -> int:
    """A name read with its spacing or case lost ("MARCYBYRD", "Bobstump", "Art Hamil Ton", "MARK W. KlLLIAN") as the
    journals print it elsewhere, in this session or another: the commonest well-formed reading of the same letters
    (``name_key``) with more words, or the same words cleaner. Returns how many names changed."""
    forms: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for s in sessions:
        for x in s["members"] + s["officers"]:
            if len(x["name"].split()) >= 2 and not _junk(x["name"]) and not x["name"].isupper():
                forms[name_key(x["name"])][x["name"]] += 1
    n = 0
    for s in sessions:
        for x in s["members"] + s["officers"]:
            best = forms.get(name_key(x["name"]))
            if not best:
                continue
            # the commonest; between forms as common, the one with fewer words ("Art Hamilton", not "Art Hamil Ton")
            counted = best
            form = max(counted, key=lambda f: (counted[f], -len(f.split())))
            other_words = len(x["name"].split()) != len(form.split())
            if form != x["name"] and (other_words or _junk(x["name"]) or x["name"].isupper()):
                x["read_as"] = x["name"]
                x["name"] = form
                n += 1
    return n


def write_memory(
    root: Path = Path("ars"), pdf_dir: Path = MEMORY_DIR, only: set[str] | None = None, manifest: Path | None = None
) -> dict[str, dict]:
    done, where = {}, {}
    for slug, journals in sorted(memory_journals(pdf_dir / "list.tsv", root, manifest).items()):
        if only and slug not in only:
            continue
        sdir = next(iter(root.glob(f"*/{slug}")), None)
        if sdir is None:
            continue
        done[slug], where[slug] = memory_session(slug, journals, pdf_dir), (sdir, journals)
    print(f"names read run together or split, put as printed elsewhere: {canonical_names(list(done.values()))}", file=sys.stderr)
    for slug, s in done.items():
        sdir, journals = where[slug]
        if s["members"]:
            (sdir / MEMORY_MEMBERS).write_text(
                render_memory(sdir, journals, s["members"], s["pages"], s["changes"]), encoding="utf-8"
            )
        if s["officers"]:
            (sdir / MEMORY_OFFICERS).write_text(render_officers(sdir, journals, s["officers"]), encoding="utf-8")
    return done


def compare(journal: list[dict], index_rows: list[dict]) -> dict:
    """The journal's members against the index's (one session): matched by surname (a letter apart in a long one)
    and compatible given names, within a chamber; with the party, district or county they disagree on."""
    from azlex_tools.people import persons

    left = list(range(len(index_rows)))
    both, diffs, journal_only = [], [], []
    for m in journal:
        a = persons.parse_name(m["name"])
        hit = next(
            (
                i
                for i in left
                if index_rows[i]["chamber"] == m["chamber"]
                and a
                and (b := persons.parse_name(index_rows[i]["name"]))
                and persons.edit1(a[0], b[0])
                and persons.given_ok(a[1], b[1])
            ),
            None,
        )
        if hit is None and a:  # the given names misread ("L.Loren M. Farr" / "Lorin M. Farr"): the one of that surname
            same_sur = [
                i
                for i in left
                if index_rows[i]["chamber"] == m["chamber"]
                and (b := persons.parse_name(index_rows[i]["name"]))
                and persons.edit1(a[0], b[0])
            ]
            hit = same_sur[0] if len(same_sur) == 1 else None
        near = False
        if hit is None and a:  # one source spells the surname otherwise ("Kelley" / "Kelly", "Martenson" / "Martensen")
            close = [
                i
                for i in left
                if index_rows[i]["chamber"] == m["chamber"]
                and (b := persons.parse_name(index_rows[i]["name"]))
                and persons.given_ok(a[1], b[1])
                and (
                    (r := difflib.SequenceMatcher(None, a[0], b[0]).ratio()) >= 0.8
                    or (r >= 0.6 and a[1] and len(a[1][0]) > 2 and a[0][0] == b[0][0])  # "Hugo B. Fanner" / "Hugo Farmer"
                )
            ]
            hit, near = (close[0], True) if len(close) == 1 else (None, False)
        if hit is None:
            journal_only.append(m)
            continue
        left.remove(hit)
        x = index_rows[hit]
        both.append((m, x))
        said = [f"name {m['name']} / {x['name']}"] if near else []
        if m.get("party") and x.get("party") and m["party"] != x["party"]:
            said.append(f"party {m['party']} / {x['party']}")
        if m.get("district") and x.get("district") and str(m["district"]) != str(x["district"]):
            said.append(f"district {m['district']} / {x['district']}")
        jc = set(m.get("counties") or [])
        xc = {c.strip() for c in re.split(r"[,;]", x.get("counties") or "") if c.strip()}
        if jc and xc and not jc & xc:
            said.append(f"counties {', '.join(sorted(jc))} / {', '.join(sorted(xc))}")
        if said:
            diffs.append((m, x, said))
    return {"both": both, "diffs": diffs, "journal_only": journal_only, "index_only": [index_rows[i] for i in left]}


# the offices a journal's officers page gives that the index may fill: a member's role, or a staff officer's
LEADER_OFFICES = (
    "Speaker",
    "Speaker Pro Tempore",
    "President",
    "President Pro Tempore",
    "Majority Leader",
    "Minority Leader",
    "Assistant Majority Leader",
    "Assistant Minority Leader",
    "Majority Whip",
    "Minority Whip",
    "Majority Floor Leader",
    "Minority Floor Leader",
)
STAFF_OFFICES = ("Chief Clerk", "Assistant Chief Clerk", "Secretary", "Assistant Secretary", "Sergeant at Arms", "Chaplain")


def office_name(office: str) -> str | None:
    """A journal's office as the index names it ("Speaker of the House" -> Speaker, "Sergeant At Arms" -> Sergeant at
    Arms, "Speaker Pro Tem" -> Speaker Pro Tempore), or None for one the index does not keep."""
    o = re.sub(r"\s+of\s+the\s+(?:House|Senate)$", "", office.strip(), flags=re.I)
    o = re.sub(r"\s+", " ", o.replace("-", " ")).title().replace(" At ", " at ")
    o = re.sub(r"\bPro Tem\w*", "Pro Tempore", o)
    return o if o in LEADER_OFFICES or o in STAFF_OFFICES else None


def load_memory_officers(path: Path) -> list[dict]:
    """The rows of a ``journal-officers.md``: chamber, office, name, node, page."""
    out = []
    for line in frontmatter.read(path)[1].splitlines():
        c = [x.strip() for x in line.strip().strip("|").split("|")]
        if len(c) == 5 and c[0] in ("house", "senate") and c[4].isdigit():
            out.append({"chamber": c[0], "office": c[1], "name": c[2], "node": c[3], "page": int(c[4])})
    return out


def _tsv(path: Path) -> list[dict]:
    import csv

    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))


def index_rows_for(slug: str, year: int, members: list[dict]) -> tuple[str | None, list[dict]]:
    """The index's members of a session, or for a special session without a roster of its own those of its
    legislature's latest regular session before it (the session it lends them from): (the session read, rows)."""
    by: dict[str, list[dict]] = collections.defaultdict(list)
    for r in members:
        by[r["session_slug"]].append(r)
    if by.get(slug):
        return slug, by[slug]
    leg = slug.split("-legislature-")[0]
    regular = sorted(
        (int(rs[0]["year"]), s)
        for s, rs in by.items()
        if s.startswith(f"{leg}-legislature-") and "regular" in s and int(rs[0]["year"]) <= year
    )
    return (regular[-1][1], by[regular[-1][1]]) if regular else (None, [])


_ROLE_OFFICES = ("Speaker", "President", "Majority Leader", "Minority Leader", "Majority Whip", "Minority Whip")


def compare_officers(officers: list[dict], index_members: list[dict], officials: list[dict]) -> list[str]:
    """The journal's presiding officers and leaders against the roles the index gives its members and its officials:
    one line for each the index lacks or names otherwise."""
    from azlex_tools.people import persons

    out = []
    for o in officers:
        office = re.sub(r"\s+of\s+the\s+\w+$", "", o["office"])
        if office not in _ROLE_OFFICES and office not in ("Chief Clerk", "Secretary"):
            continue
        body = "House of Representatives" if o["chamber"] == "house" else "Senate"
        held = [m["name"] for m in index_members if m["chamber"] == o["chamber"] and office in (m.get("role") or "")]
        held += [x["name"] for x in officials if x["body"] == body and x["office"] == office]
        a = persons.parse_name(o["name"])
        same = any((b := persons.parse_name(h)) and a and persons.edit1(a[0], b[0]) for h in held)
        if not same:
            had = "; ".join(held) if held else "none"
            out.append(f"{o['chamber']} {office}: journal {o['name']} ({o['node']} p{o['page']}); index {had}")
    return out


def compare_report(done: dict[str, dict], members_tsv: Path, officials_tsv: Path) -> str:
    """Markdown: each session's journal rosters against the index's members and officials."""
    members, officials = _tsv(members_tsv), _tsv(officials_tsv)
    lines = [
        "# Journal rosters against the index, 1922-1996",
        "",
        "Each session's members as the front of its journals lists them (`azlex_tools.journals.journal_rosters --memory`) "
        "against the index's members, which come from the Session Laws' rosters. A special session without a roster "
        "in the index is compared with its legislature's regular session. The journal is a second source: a "
        "difference is a place to look at both pages, not a correction.",
        "",
        "| session | journal S | journal H | index S | index H | both | journal only | index only | field differences |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    detail = []
    for slug, s in sorted(done.items(), key=lambda kv: (kv[1]["year"], kv[0])):
        if not s["members"]:
            continue
        read, rows = index_rows_for(slug, s["year"], members)
        chambers = {m["chamber"] for m in s["members"]}
        rows_c = [r for r in rows if r["chamber"] in chambers]  # a chamber the journals do not list is not compared
        c = compare(s["members"], rows_c)
        n = lambda ms, ch: sum(1 for m in ms if m["chamber"] == ch)
        lines.append(
            f"| {slug}{'' if read in (slug, None) else f' (index: {read})'} | {n(s['members'], 'senate')} | "
            f"{n(s['members'], 'house')} | {n(rows, 'senate')} | {n(rows, 'house')} | {len(c['both'])} | "
            f"{len(c['journal_only'])} | {len(c['index_only'])} | {len(c['diffs'])} |"
        )
        said = [
            f"- journal only: {m['chamber']} {m['name']} ({m['party']}) — {m['node']} p{m['page']}" for m in c["journal_only"]
        ]
        said += [f"- index only: {x['chamber']} {x['name']} ({x['party']})" for x in c["index_only"]]
        said += [
            f"- {m['chamber']} {m['name']}: {'; '.join(d)} (journal / index) — {m['node']} p{m['page']}" for m, x, d in c["diffs"]
        ]
        offs = [x for x in officials if x["session_slug"] == (read or slug)]
        said += [f"- officer: {x}" for x in compare_officers(s["officers"], rows, offs)]
        if said:
            detail += [f"## {slug}", "", *said, ""]
    return "\n".join(lines + [""] + detail)


if __name__ == "__main__":
    raise SystemExit(main())


def load_memory_members(path: Path) -> list[dict]:
    """The rows of a session's ``journal-members.md`` in the shape ``rosters.load_session`` gives, with ``node`` (the
    journal's Arizona Memory node) added: the roster the index falls back on where the Session Laws volume prints
    none (the 1975 corrected edition)."""
    out: list[dict] = []
    chamber = None
    header: list[str] | None = None
    for line in frontmatter.read(path)[1].splitlines():
        if line.startswith("## "):
            chamber = {"senate": "senate", "house": "house"}.get(line[3:].strip().split()[0].lower())
            header = None
            continue
        if not line.startswith("|") or chamber is None:
            continue
        cols = [c.strip() for c in line.strip().strip("|").split("|")]
        if header is None:
            header = [c.lower() for c in cols]
            continue
        if set(line) <= set("|-: "):
            continue
        row = dict(zip(header, cols, strict=False))
        if not row.get("name"):
            continue
        district = row.get("district") or ""
        page = row.get("page") or ""
        out.append(
            {
                "chamber": chamber,
                "name": rosters.tidy_name(row["name"]),
                "party": row.get("party") or None,
                "district": int(district) if district.isdigit() else None,
                "counties": [c.strip() for c in (row.get("counties") or "").split(",") if c.strip()],
                "home": row.get("home") or None,
                "page": int(page) if page.isdigit() else None,
                "note": row.get("note") or None,
                "role": None,
                "node": row.get("node") or None,
            }
        )
    return out
