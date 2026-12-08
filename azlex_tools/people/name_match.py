"""A session-scoped name matcher: each roster entry the OCR read (one per legislature, chamber and printed name,
``persons.load``) tied to a legislator of the State Library's list, using the library's pages as the gazetteer.

For an entry of the 30th Legislature's House, the candidates are the legislators whose page lists the 30th
Legislature's House (30-90 a chamber). Within them, in order:

    exact       the surname and given names as the list prints them (``azlibrary.level`` 0)
    normalized  initials, nicknames, "Wm.", suffixes (``azlibrary.level`` 1, ``persons.names_ok``)
    mrs         "Mrs. <initials> <surname>": the woman of that surname serving that session (the page's gender)
    near        an OCR-weighted edit distance (``ocr_similarity``: rn/m, h/b, e/c, il/l, a doubled letter cheap) over
                the surname and the first given name, accepted only for the single close candidate whose runner-up is
                clearly worse (``NEAR`` and ``MARGIN``)
    elimination the one candidate left once the chamber's other entries are matched, for the one entry left, where
                the two still look alike (``ELIMINATION``)

A page's other names (married names, nicknames: "Lisa Graham Keegan", "Betty") are candidates' names too. County or
district, where both sides give one, breaks a tie between candidates; it never excludes one (the pages write counties
in several ways). An entry nothing fits stays unmatched; nothing is forced ("Pockets" stays unmatched). The printed
name is never changed: a match adds the library id, its level and the runner-up's score.
"""

from __future__ import annotations

import collections
import difflib
import functools
import re
from dataclasses import dataclass, field
from pathlib import Path

from azlex_tools.people import azlibrary as A
from azlex_tools.people import azlibrary_page as Z
from azlex_tools.people import persons as P

LEVELS = ("exact", "normalized", "married", "mrs", "near", "elimination", "exact, outside service",
          "normalized, outside service")  # fmt: skip
OUTSIDE = 6  # a page that lists a session this near, but not the entry's (not yet updated, or a term left out)
# nicknames the persons table's NICK lacks, used here only (to score and to find a variant)
NICK_MORE = {"patty": "patricia", "patsy": "patricia", "pattie": "patricia", "mitzi": "denise", "polly": "mary",
             "peggy": "margaret", "sally": "sarah", "fritzi": "esther", "kal": "kalvert", "lew": "elizabeth"}  # fmt: skip
NEAR = 0.82  # the best candidate's score for a near match
MARGIN = 0.12  # and how far ahead of the runner-up it must be
ELIMINATION = 0.55  # the score the last entry and the last candidate must reach between them

# letter groups the OCR takes for one another, each a cheap substitution (cost CHEAP)
_CONFUSED = [("rn", "m"), ("h", "b"), ("e", "c"), ("i", "l"), ("l", "t"), ("i", "t"), ("n", "u"), ("n", "r"), ("cl", "d"),
             ("o", "a"), ("u", "v"), ("ii", "u"), ("li", "h"), ("vv", "w"), ("c", "o")]  # fmt: skip
CHEAP = 0.3


@dataclass
class Legislator:
    """A library legislator: the list's id and name entries (``azlibrary.export_entries``), the page's other names
    as entries, its gender, and its service as (legislature, chamber) -> counties and districts."""

    library_id: int
    raw: str
    entries: list[dict]
    female: bool = False
    service: dict[tuple[int, str], dict[str, set]] = field(default_factory=dict)


def _entry(name: str) -> dict | None:
    pn = P.parse_name(name)
    if not pn:
        return None
    return {"sur": pn[0], "sur_key": A.surname_key(pn[0]), "given": pn[1], "forms": {pn[1]}, "nicks": set(P.nicknames(name)),
            "bracketed": set(), "suffix": set(), "mrs": False}  # fmt: skip


def gazetteer(rows: list[dict], pages: dict[int, Z.Page]) -> dict[int, Legislator]:
    """The list's legislators with their pages' service and other names."""
    out = {}
    for r in rows:
        lid = int(r["library_id"])
        leg = Legislator(lid, r["raw"], A.export_entries(r))
        page = pages.get(lid)
        if page:
            by_key = {(e["sur_key"], e["given"]): e for e in leg.entries}
            for n in [page.name, *page.other_names]:
                e = _entry(A.strip_degrees(n))
                if not e:
                    continue
                if (e["sur_key"], e["given"]) in by_key:  # the same name: its nickname still counts
                    by_key[(e["sur_key"], e["given"])]["nicks"] = set(by_key[(e["sur_key"], e["given"])]["nicks"]) | e["nicks"]
                else:
                    by_key[(e["sur_key"], e["given"])] = e
                    leg.entries.append(e)
            leg.female = page.info.get("Gender", "").lower() == "female"
            for s in page.service:
                if s.legislature is None:
                    continue
                ch = s.get("chamber").strip().lower()
                d = leg.service.setdefault((s.legislature, ch), {"counties": set(), "districts": set()})
                for c in re.split(r"[,;/]", s.get("county")):
                    if c.strip():
                        d["counties"].add(c.strip().lower())
                if s.district_county:
                    d["counties"].add(s.district_county.lower())
                if s.district:
                    d["districts"].add(s.district)
        out[lid] = leg
    return out


# --- scores ------------------------------------------------------------------------------------------------------------


@functools.cache
def ocr_distance(a: str, b: str) -> float:
    """An edit distance where the OCR's usual confusions cost ``CHEAP``: a letter group for another ("rn" for "m",
    "h" for "b", "e" for "c", "i" for "l"), a letter doubled or a double read once; any other edit costs 1."""
    n, m = len(a), len(b)
    d = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        d[i][0] = float(i)
    for j in range(1, m + 1):
        d[0][j] = float(j)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            best = min(
                d[i - 1][j] + (CHEAP if i > 1 and a[i - 1] == a[i - 2] else 1.0),  # a doubled letter read once
                d[i][j - 1] + (CHEAP if j > 1 and b[j - 1] == b[j - 2] else 1.0),
                d[i - 1][j - 1] + (0.0 if a[i - 1] == b[j - 1] else 1.0),
            )
            for x, y in _CONFUSED:
                for p, q in ((x, y), (y, x)):
                    if i >= len(p) and j >= len(q) and a[i - len(p) : i] == p and b[j - len(q) : j] == q:
                        best = min(best, d[i - len(p)][j - len(q)] + CHEAP)
            d[i][j] = best
    return d[n][m]


def ocr_similarity(a: str, b: str) -> float:
    """1 - the OCR distance over the longer word's length: 1.0 alike, 0 nothing in common."""
    if not a or not b:
        return 0.0
    return max(0.0, 1.0 - ocr_distance(a, b) / max(len(a), len(b)))


def score(e: dict, leg: Legislator) -> float:
    """How alike a roster entry and a legislator are: the surname's OCR similarity, weighted 0.7, and the first given
    name's (an initial against a name: 1 where it is the name's first letter), 0.3; the best of the legislator's
    names."""
    best = 0.0
    sks = A.surname_keys(e)
    for le in leg.entries:
        s = max(ocr_similarity(sk, le["sur_key"]) for sk in sks)
        g = 0.5
        if e["given"] and le["given"]:
            x, y = e["given"][0], le["given"][0]
            if len(x) == 1 or len(y) == 1:
                g = 1.0 if x[0] == y[0] else 0.0
            else:
                canon = lambda w: NICK_MORE.get(w, P.NICK.get(w, w))  # noqa: E731
                g = max(ocr_similarity(x, y), 1.0 if canon(x) == canon(y) else 0.0)
            nicks = set(le.get("nicks") or ()) | set(e.get("nicks") or ())
            if x in nicks or y in nicks:
                g = 1.0
        best = max(best, 0.7 * s + 0.3 * g)
    return round(best, 3)


def place_agrees(e: dict, leg: Legislator) -> bool:
    """The entry's county or district among the legislator's for that legislature and chamber."""
    sv = leg.service.get((e["leg"], e["chamber"])) or {}
    if e.get("districts") and sv.get("districts") and e["districts"] & sv["districts"]:
        return True
    counties = {c.lower() for c in e.get("counties") or ()}
    return bool(counties and sv.get("counties") and {_cty(c) for c in counties} & {_cty(c) for c in sv["counties"]})


def _cty(c: str) -> str:
    return re.sub(r"[^a-z]", "", c.split("-")[0])


# --- matching ---------------------------------------------------------------------------------------------------------


@dataclass
class Match:
    library_id: int | None
    level: str | None
    score: float
    runner_up: float
    runner_up_id: int | None = None
    note: str = ""


_NOISE = re.compile(
    r"\s*(?:\((?:D|R|Dem|Rep)\.?\)|,?\s*(?:Pres|Speaker|President)\.?)\s*.*$"  # "(D) cccc...", ", Pres"
)


def variants(e: dict) -> list[dict]:
    """The entry read again from its printed names cleaned of what the parser stumbles on: a comma for a period
    ("A, C, Stanton", "Augusta, T. Larson"), a stray capital before an initial ("OW. T. Witt", "DM. L. Simms"), a
    leading scrap ("Co J. Morris Riehards"), a party or office after the name ("Arnold Elias (D) cccc", "Joe C.
    Haldiman, Pres"), and a nickname for the given name. Each variant keeps the entry's session; the printed name is
    not changed."""
    out = []
    for name in e["names"]:
        n = _NOISE.sub("", _NOTE_FIRST.sub("", name))
        n = re.sub(r"\b([A-Z]),\s", r"\1. ", n)  # "A, C, Stanton"
        n = re.sub(r"^(\w+),\s+([A-Z]\.)", r"\1 \2", n)  # "Augusta, T. Larson"
        n = re.sub(r"\b[A-Z]([A-Z]\.)", r"\1", n)  # "OW. T." -> "W. T."
        n = re.sub(r"^(?:Co|Dr|Hon)\.?\s+(?=[A-Z])", "", n)  # "Co J. Morris Riehards"
        pn = P.parse_name(n)
        if pn and (pn[0], pn[1]) != (e["sur"], e["given"]):
            out.append({**e, "sur": pn[0], "given": pn[1], "forms": {pn[1]}, "names": {n}})
    first = e["given"][0] if e["given"] else ""
    if first in NICK_MORE:
        out.append({**e, "given": (NICK_MORE[first], *e["given"][1:]), "forms": {(NICK_MORE[first], *e["given"][1:])}})
    return out


def married(e: dict, c: Legislator) -> bool:
    """A married name the other way round: the roster's surname is one of the legislator's middle names (her name
    before marriage, "Graham, Lisa" for Lisa Graham Keegan) and the first names agree."""
    sk = A.surname_key(e["sur"])
    return any(
        len(le["given"]) >= 2
        and sk in {A.surname_key(g) for g in le["given"][1:]}
        and e["given"][:1]
        and P.given_ok(e["given"][:1], le["given"][:1])
        for le in c.entries
    )


def candidates(e: dict, gaz_by_session: dict[tuple[int, str], list[Legislator]]) -> list[Legislator]:
    return gaz_by_session.get((e["leg"], e["chamber"]), [])


def by_session(gaz: dict[int, Legislator]) -> dict[tuple[int, str], list[Legislator]]:
    out: dict[tuple[int, str], list[Legislator]] = collections.defaultdict(list)
    for leg in gaz.values():
        for key in leg.service:
            out[key].append(leg)
    return out


def _one(lids: list[Legislator], e: dict) -> Legislator | None:
    """The single legislator of several, or the one whose county or district agrees."""
    if len(lids) == 1:
        return lids[0]
    placed = [x for x in lids if place_agrees(e, x)]
    return placed[0] if len(placed) == 1 else None


# a roster line that is a note or a heading, not a member: never matched ("Appointed to replace B. C. Rhodes",
# "Majority TL SEIN NHI 07.8")
_NOT_A_NAME = re.compile(r"(?i)^\W*(?:appointed|replac\w*|vacan\w*|majority|minority|district|county)\b")
# a note before the name ("Deceased; William S. Porter"): a cleaned reading drops it
_NOTE_FIRST = re.compile(r"(?i)^\W*(?:deceased|resigned|died|expelled)\s*[;:,.-]\s*")


def not_a_name(e: dict) -> bool:
    return all(_NOT_A_NAME.search(n) for n in e["names"])


def match_entry(e: dict, cands: list[Legislator]) -> Match:
    """One roster entry against its session's candidates: exact, normalized, married, mrs, near (``elimination`` is
    ``match_session``'s). A note or heading read as a member is not matched."""
    if not_a_name(e):
        return Match(None, None, 0.0, 0.0, note="not a name")
    scored = sorted(((score(e, c), c) for c in cands), key=lambda x: -x[0])
    top = scored[0][0] if scored else 0.0

    def runner(c: Legislator) -> tuple[float, int | None]:
        rest = [(s, x) for s, x in scored if x is not c]
        return (rest[0][0], rest[0][1].library_id) if rest else (0.0, None)

    for lv in (0, 1):
        for form in (e, *variants(e)):
            hits = [c for c in cands if any(A.level(form, le) == lv for le in c.entries)]
            if hits:
                c = _one(hits, form)
                if c is None:
                    ru = runner(hits[0])
                    return Match(None, None, top, ru[0], note=f"{LEVELS[lv]}: {len(hits)} candidates, place does not decide")
                note = "" if form is e else f"read as {' '.join(form['given'])} {form['sur']}"
                return Match(c.library_id, LEVELS[lv], score(form, c), *runner(c), note=note)
    wed = [c for c in cands if married(e, c)]
    if len(wed) == 1:
        return Match(wed[0].library_id, "married", score(e, wed[0]), *runner(wed[0]))
    if e.get("mrs") and all(len(g) == 1 for g in e["given"] or ("x",)):
        sks = A.surname_keys(e)
        women = [
            c
            for c in cands
            if c.female and any(le["sur_key"] in sks or any(A.near_surname(k, le["sur_key"]) for k in sks) for le in c.entries)
        ]
        c = _one(women, e)
        if c is not None:
            return Match(c.library_id, "mrs", score(e, c), *runner(c))
    if scored:
        s, c = scored[0]
        ru = scored[1][0] if len(scored) > 1 else 0.0
        if s >= NEAR and s - ru >= MARGIN:
            return Match(c.library_id, "near", s, ru, scored[1][1].library_id if len(scored) > 1 else None)
        return Match(None, None, s, ru, c.library_id, note="no match")
    return Match(None, None, 0.0, 0.0, note="no candidates")


def match_session(ents: list[dict], cands: list[Legislator]) -> list[Match]:
    """A legislature and chamber's entries, each matched; then, where one entry and one candidate are left over, the
    two joined by elimination if they look alike enough."""
    out = [match_entry(e, cands) for e in ents]
    taken = {m.library_id for m in out if m.library_id is not None}
    left = [i for i, m in enumerate(out) if m.library_id is None and m.note != "not a name" and "candidates, place" not in m.note]
    free = [c for c in cands if c.library_id not in taken]
    if len(left) == 1 and len(free) == 1:
        i, c = left[0], free[0]
        s = score(ents[i], c)
        if s >= ELIMINATION:
            out[i] = Match(c.library_id, "elimination", s, out[i].runner_up, note="the one entry and candidate left")
    return out


def outside_service(e: dict, gaz: dict[int, Legislator], taken: set[int]) -> Match | None:
    """An entry no candidate of its session fits, against every legislator whose page lists a session within
    ``OUTSIDE`` legislatures but not this one (a page not yet updated for the 56th and 57th Legislatures, a term or a
    chamber the page leaves out): the one legislator whose name fits exactly or normalized, not already matched in
    that session."""
    for lv in (0, 1):
        hits = {
            c.library_id: c
            for form in (e, *variants(e))
            for c in gaz.values()
            if c.library_id not in taken
            and c.service
            and min(abs(k[0] - e["leg"]) for k in c.service) <= OUTSIDE
            and (e["leg"], e["chamber"]) not in c.service
            and any(A.level(form, le) == lv for le in c.entries)
        }
        if len(hits) == 1:
            c = next(iter(hits.values()))
            near_ = sorted({k[0] for k in c.service}, key=lambda x: abs(x - e["leg"]))[0]
            return Match(c.library_id, LEVELS[6 + lv], score(e, c), 0.0, note=f"the page lists the {near_}th, not this session")
        if hits:
            return None
    return None


def match_all(ents: list[dict], gaz: dict[int, Legislator]) -> list[Match]:
    """Every entry matched, session by session (legislature and chamber), then the entries left over against the
    legislators whose pages stop short of the session (``outside_service``)."""
    sess = by_session(gaz)
    groups: dict[tuple[int, str], list[int]] = collections.defaultdict(list)
    for i, e in enumerate(ents):
        groups[(e["leg"], e["chamber"])].append(i)
    out: list[Match | None] = [None] * len(ents)
    for key, idx in groups.items():
        for i, m in zip(idx, match_session([ents[i] for i in idx], sess.get(key, []))):
            out[i] = m
        taken: set[int] = {m.library_id for i in idx if (m := out[i]) is not None and m.library_id is not None}
        for i in idx:
            m = out[i]
            if m is not None and m.library_id is None and m.note != "not a name" and "candidates, place" not in m.note:
                hit = outside_service(ents[i], gaz, taken)
                if hit is not None and hit.library_id is not None:
                    out[i] = hit
                    taken.add(hit.library_id)
    return [m for m in out if m is not None]


def read_pages(folder: Path) -> dict[int, Z.Page]:
    """The saved pages, ``<library_id>.html``, read as text."""
    return {
        int(f.stem): Z.parse(f.read_text(encoding="utf-8", errors="replace"))
        for f in sorted(folder.glob("*.html"))
        if f.stem.isdigit()
    }


def load_gazetteer(folder: Path, rows: list[dict] | None = None) -> dict[int, Legislator]:
    return gazetteer(rows if rows is not None else A.read_export(), read_pages(folder))


def similarity_report(a: str, b: str) -> str:
    """For the confusion list: the two spellings and their OCR and plain similarity."""
    return f"{a} / {b}: ocr {ocr_similarity(a, b):.2f}, plain {difflib.SequenceMatcher(None, a, b).ratio():.2f}"
