"""The Arizona State Library's "Arizona State Legislators: Then & Now" database, as the Wayback Machine captured it
(``scripts/spiders/azlibrary_legislators_wayback.py``): each legislator's names and the sessions they served, by
chamber and county. A build input beside the rosters: a legislator the library names joins their roster entries in
the persons table (``azlex_tools.people.persons``), across years the rosters alone can't bridge ("Eddie" and "Edwin W."
Farnsworth; H. A. Davis, 1912 and 1925). The maintainer's decision, 2026-10-30. Only the pages Wayback captured are here
(241 of about 1,700 legislators)."""

from __future__ import annotations

import collections
import difflib
import itertools
import json
import re
import sqlite3
from pathlib import Path

from azlex_tools.people import persons as P

LIBRARY = Path("data/azlibrary/legislators.jsonl")
_SESSION = re.compile(r"(\d+)(?:st|nd|rd|th) Legislature")
_SECTIONS = r"\s+(?:General Information|Biographical Information|Legislative Resolution|Military Service|Employment|Arizona Legislative Service|Sources|Additional Notes)\b"


def load(path: Path = LIBRARY) -> list[dict]:
    """Each captured legislator: id, name, the name's forms (with the other names the page gives, "Stan Turley"), the
    page's Wayback address, and service as (legislature, chamber, county) per session."""
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        page = json.loads(line)
        name = re.split(_SECTIONS, page.get("heading") or "")[0].strip()
        known = re.search(r"Other Known Names:\s*(.+?)\s+(?:Gender|Date of Birth|Place of Birth):", page.get("text") or "")
        names = [name] + (re.split(r"[;,]\s*(?![JS]r\b)", known.group(1)) if known else [])
        service = []
        for row in page.get("pairs") or []:
            m = _SESSION.match(row[0])
            if m and len(row) >= 2 and row[1].lower() in ("house", "senate"):
                service.append((int(m.group(1)), row[1].lower(), (row[5] if len(row) > 5 else "").lower() or None))
        if name and service:
            out.append(
                {"id": page["legislator_id"], "name": name, "names": names, "url": page.get("wayback_url"), "service": service}
            )
    return out


# a degree or "Dr.", before the name or after it, with or without periods: "John F. Wettaw, Ph.D.", "Dr. Charles
# William Sechrist, M.D.", "Frank William Boville, D.D.S." (persons.parse_name would read "Ph.D." as the given names)
_DEGREE = re.compile(r",?\s*\b(?:M\.?D|D\.?D\.?S|Ph\.?D)\b\.?|\bDr\b\.?\s*")


def strip_degrees(name: str) -> str:
    return re.sub(r"\s+", " ", _DEGREE.sub(" ", name)).strip(" ,")


def _entry(leg: dict) -> dict | None:
    """The library's legislator as a persons entry (names only), for ``persons.names_ok``; degrees and "Dr." left off."""
    forms = [f for f in (P.parse_name(strip_degrees(n)) for n in leg["names"]) if f]
    if not forms:
        return None
    suffix = {m.group(1).lower() for n in leg["names"] if (m := re.search(r"\b(Jr|Sr|II|III|IV)\b\.?", n))}
    return {
        "sur": forms[0][0],
        "given": forms[0][1],
        "forms": {f[1] for f in forms},
        "nicks": {n for name in leg["names"] for n in P.nicknames(name)},
        "bracketed": set(),
        "suffix": suffix,
        "mrs": False,
    }


def claimed(ents: list[dict], library: list[dict]) -> dict[int, list[int]]:
    """Library id -> the roster entries its service names. An entry is taken only where the legislature, chamber,
    surname, given names and county agree, and only by one library legislator (two who could both claim it leave it
    alone): "Mrs. W. G. Rosenbaum" (1949) is not William George."""
    by_leg = collections.defaultdict(list)
    for i, e in enumerate(ents):
        by_leg[(e["leg"], e["chamber"])].append(i)
    found: dict[int, set[int]] = {}
    claims: dict[int, set[int]] = collections.defaultdict(set)
    for leg in library:
        lib = _entry(leg)
        if lib is None:
            continue
        got = set()
        for n, chamber, county in leg["service"]:
            for i in by_leg[(n, chamber)]:
                e = ents[i]
                if (not county or not e["counties"] or county in e["counties"]) and P.names_ok(e, lib):
                    got.add(i)
        found[leg["id"]] = got
        for i in got:
            claims[i].add(leg["id"])
    return {
        lid: sorted((i for i in got if claims[i] == {lid}), key=lambda i: (ents[i]["leg"], ents[i]["chamber"]))
        for lid, got in found.items()
    }


def links(ents: list[dict], library: list[dict]) -> list[tuple[int, int, int]]:
    """(i, j, library id): the roster entries each library legislator's service names (``claimed``), joined to the
    first of them."""
    return [(mine[0], j, lid) for lid, mine in claimed(ents, library).items() for j in mine[1:]]


# The library's full list of legislators, as the maintainer exported it from the database's search page (a PDF, one
# name per line, each a link to the legislator's page): names and ids only, no years or districts.
EXPORT = Path("data/azlibrary/legislators_list_2026-11-25.tsv")
EXPORT_COLUMNS = ("library_id", "surname", "suffix", "given", "nickname", "raw")
_PERSON_URL = re.compile(r"/officials/Legislators/Person/(\d+)$")
_SUFFIX = re.compile(r"^(?:Jr|Sr|II|III|IV|V|M\.?D|D\.?D\.?S|Ph\.?D|CSJ)\.?$")  # birth order, degrees, a religious order
_TITLES = re.compile(r"\b(?:(?:Dr|Rev|Mrs|Mr|Hon)\.|Sister\b)\s*")
_QUOTED = re.compile(r"[\"“”]([^\"“”]+)[\"“”]")


def parse_export_name(raw: str) -> dict:
    """The export's "Last, [Suffix,] [Title] First Middle "Nickname"" as its parts: 'Abril, Sr., Anthony "Tony"
    Rodriquez' is Abril, Sr., Anthony Rodriquez, Tony. Titles ("Dr.", "Rev.") are left out of the given names (the raw
    keeps them); a suffix part may carry two ("Jr. M.D."); several nicknames are joined by "; "."""
    raw = re.sub(r"\s+", " ", raw).strip()
    surname, _, rest = raw.partition(",")
    parts = [p.strip() for p in rest.split(",")]
    suffix = []
    while len(parts) > 1 and parts[0] and all(_SUFFIX.match(w) for w in parts[0].split()):
        suffix.append(parts.pop(0))
    rest = ", ".join(parts)
    nickname = "; ".join(q.strip() for q in _QUOTED.findall(rest) if q.strip())
    given = re.sub(r"\s+", " ", _TITLES.sub(" ", _QUOTED.sub(" ", rest))).strip()
    return {"surname": surname.strip(), "suffix": ", ".join(suffix), "given": given, "nickname": nickname, "raw": raw}


def read_export_pdf(path: Path) -> list[dict]:
    """Each name in the exported PDF with the library id of the link on it (``page.get_links()``, the link's rectangle
    read back as its text), in the file's order. Only lines carrying a legislator link are names: the page headers and
    footers ("Page N of 67 | State of Arizona Research Library") carry none. Reads the file only, fetches nothing."""
    import pymupdf

    out = []
    with pymupdf.open(path) as doc:
        for page in doc:
            for link in page.get_links():
                m = _PERSON_URL.search(link.get("uri") or "")
                text = page.get_textbox(link["from"]).strip()
                if m and text:
                    out.append({"library_id": int(m.group(1)), **parse_export_name(text)})
    return out


def write_export(rows: list[dict], path: Path = EXPORT, header: str = "") -> None:
    lines = [f"# {line}" if line else "#" for line in header.splitlines()] + ["\t".join(EXPORT_COLUMNS)]
    lines += ["\t".join(str(r[c]) for c in EXPORT_COLUMNS) for r in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def read_export(path: Path = EXPORT) -> list[dict]:
    if not path.exists():
        return []
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")]
    rows: list[dict] = [dict(zip(lines[0].split("\t"), line.split("\t"))) for line in lines[1:]]
    return [{**r, "library_id": int(r["library_id"])} for r in rows]


def surname_key(s: str) -> str:
    """A surname as compared across spellings: letters only ("O'Connor", "O’Connor", "OConnor" alike)."""
    return re.sub(r"[^a-z]", "", P.fold(s))


def export_entries(row: dict) -> list[dict]:
    """The export's name as persons entries (``persons.names_ok``), one per spelling it offers: each "/" alternative
    ("Malony/Maloney", "Micheal/Michael"), and each part of a double surname ("Adams White": Adams White, White, Adams).
    Suffixes are left off (the rosters often omit them), so a Jr. matches his father's name too."""
    surs = [s for s in row["surname"].split("/") if s.strip()]
    givens = [" ".join(ws) for ws in itertools.product(*([a for a in w.split("/") if a] for w in row["given"].split()))]
    nicks = {re.sub(r"[^a-z]", "", P.fold(n)) for n in row["nickname"].split(";") if n.strip()}
    out, seen = [], set()
    for sur in surs:
        words = re.split(r"[\s-]+", sur.strip())
        forms = {sur.strip(), *([w for w in words if len(w) >= 3] if len(words) > 1 else [])}
        for s in sorted(forms):
            for g in givens:
                pn = P.parse_name(f"{s}, {g}") if g.strip() else None
                if pn is None:
                    continue
                key = (surname_key(s), pn[1])
                if key in seen:
                    continue
                seen.add(key)
                out.append(
                    {
                        "sur": P.fold(s).split()[-1].strip("'-") if len(words) == 1 else surname_key(s),
                        "sur_key": surname_key(s),
                        "given": pn[1],
                        "forms": {pn[1]},
                        "nicks": nicks,
                        "bracketed": set(),
                        "suffix": set(),
                        "mrs": False,
                    }
                )
    return out


# Matching the roster's persons to the exported list (scripts/review/azlibrary_names.py reports it; the build stores
# the one-to-one matches as persons.library_id).


def exact_forms(lib: dict) -> set[tuple[str, ...]]:
    """The given names as the list prints them, in the forms a roster prints them spelled out."""
    g = lib["given"]
    mids = tuple(w[0] for w in g[1:])
    firsts = [g[0]] if g else []
    heads = [*firsts, *(n for n in lib["nicks"] if len(n) > 2)]
    out = {g} | {(f, *mids[:k]) for f in heads for k in range(len(mids) + 1)}  # "Norman H." for Norman Harlow Blackstock
    return {f for f in out if f and len(f[0]) > 1}


def near_surname(a: str, b: str) -> bool:
    if a == b or min(len(a), len(b)) < 4 or abs(len(a) - len(b)) > 2:
        return False
    if a[0] != b[0] and a[-3:] != b[-3:]:
        return False
    return P.edit1(a, b) or difflib.SequenceMatcher(None, a, b).ratio() >= 0.75


def near_given(e: dict, lib: dict) -> bool:
    """The same surname, the first names spelled out on both sides and a letter or two apart ("Hairy", "Harry")."""
    a, b = e["given"][:1], lib["given"][:1]
    if not a or not b or len(a[0]) < 3 or len(b[0]) < 3 or a[0][0] != b[0][0]:
        return False
    return difflib.SequenceMatcher(None, a[0], b[0]).ratio() >= 0.7


_PARTICLE = {"de", "del", "della", "la", "le", "van", "von", "mc", "mac", "st", "di", "du", "da"}


def surname_keys(e: dict) -> set[str]:
    """A roster entry's surname as compared, and a surname printed in two words ("Evo J. De Concini", "De Long,
    Bill") as one ("deconcini", "delong"), which persons.parse_name cuts to its last word."""
    out = {surname_key(e["sur"])}
    if "-" in e["sur"]:  # "Ugenti-Rita": each part too ("Ugenti, Michelle" on the list)
        out |= {surname_key(w) for w in e["sur"].split("-") if len(w) >= 3}
    for name in e.get("names") or ():
        n = P.fold(re.sub(r"[\"“”][^\"“”]*[\"“”]|\([^)]*\)", " ", name))
        if "," in n:
            words = n.split(",")[0].split()
        else:
            words = n.replace(".", " ").split()
            words = words[-2:] if len(words) >= 3 and words[-2].strip("'") in _PARTICLE else words[-1:]
        if len(words) == 2 and words[0].strip("'") in _PARTICLE:
            out.add(surname_key("".join(words)))
    return out


def level(e: dict, lib: dict) -> int | None:
    """0 exact, 1 normalized, 2 near, None: a roster entry against one of the list's names."""
    e0 = {**e, "suffix": set()}
    sks = surname_keys(e)
    if lib["sur_key"] in sks or lib["sur_key"] in {surname_key(f) for f in e.get("formers", ())}:
        if P.names_ok({**e0, "sur": lib["sur"], "formers": set()}, lib):
            spelled = e.get("forms", set()) | {e["given"]}
            given_is = {g for g in spelled if not (g and g[-1].strip("'") in _PARTICLE)} | {
                g[:-1] for g in spelled if g and g[-1].strip("'") in _PARTICLE
            }
            return 0 if given_is & exact_forms(lib) else 1
        return 2 if near_given(e, lib) else None
    if not any(near_surname(sk, lib["sur_key"]) for sk in sks):
        return None
    if not e["given"] or not lib["given"]:
        return None
    # the given names compatible, or at least the first initial the same ("M. G. Cunniiff", "Michael James Glen")
    same = e["given"][0][0] == lib["given"][0][0] or any(P.given_ok(x, y) for x in P.givens(e) for y in P.givens(lib))
    return 2 if same else None


def suffixes(text: str) -> set[str]:
    return {m.lower() for m in re.findall(r"\b(Jr|Sr|II|III|IV)\b", text)}


def resolve(cands: dict[int, dict[int, int]], fixed: dict[int, int], sfx_p: dict, sfx_l: dict) -> dict[int, int]:
    """person -> library id, one to one: the ids the captures fix, then each person whose best candidates are one list
    name that no other unassigned person is as good a match for (a suffix that disagrees removes a candidate)."""
    got = dict(fixed)
    while True:
        taken = set(got.values())
        best_of = {}
        for p, cs in cands.items():
            if p in got:
                continue
            cs = {lid: lv for lid, lv in cs.items() if lid not in taken and lv <= 1}
            if sfx_p.get(p) and any(sfx_l.get(lid) for lid in cs):
                cs = {lid: lv for lid, lv in cs.items() if not sfx_l.get(lid) or sfx_l[lid] & sfx_p[p]} or cs
            if cs:
                b = min(cs.values())
                best_of[p] = (b, {lid for lid, lv in cs.items() if lv == b})
        claim = collections.defaultdict(list)
        for p, (b, lids) in best_of.items():
            for lid in lids:
                claim[lid].append((b, p))
        new = {}
        for p, (b, lids) in best_of.items():
            if len(lids) == 1:
                lid = next(iter(lids))
                top = min(x for x, _ in claim[lid])
                if b == top and [q for x, q in claim[lid] if x == top] == [p]:
                    new[p] = lid
        if not new:
            return got
        got |= new


def match(con: sqlite3.Connection, rows: list[dict], captures: list[dict]) -> dict:
    ents = P.load(con)
    pid_of_row = dict(con.execute("SELECT member_id, person_id FROM person_members"))
    ent_pid = [pid_of_row.get(e["rows"][0]) for e in ents]
    persons = {
        pid: {"key": k, "name": n, "first": f, "last": la}
        for pid, k, n, f, la in con.execute("SELECT id, key, name, first_year, last_year FROM persons")
    }
    by_pid = collections.defaultdict(list)
    for i, pid in enumerate(ent_pid):
        if pid is not None:
            by_pid[pid].append(i)
    lib = {r["library_id"]: r for r in rows}
    lib_ents = {lid: export_entries(r) for lid, r in lib.items()}
    by_key = collections.defaultdict(list)
    for lid, les in lib_ents.items():
        for le in les:
            by_key[le["sur_key"]].append((lid, le))

    # the library id first: the captures' service joins roster entries to the legislator
    cap_check, fixed, cap_multi = [], {}, {}
    for lid, mine in claimed(ents, captures).items():
        pids = {ent_pid[i] for i in mine if ent_pid[i] is not None}
        cap = next(c for c in captures if c["id"] == lid)
        agrees = as_parsed = None
        if lid in lib:
            ce = _entry(cap)
            agrees = bool(ce) and any(P.names_ok({**ce, "suffix": set()}, le) for le in lib_ents[lid])
            raw = _entry(cap)
            as_parsed = bool(raw) and any(P.names_ok({**raw, "suffix": set()}, le) for le in lib_ents[lid])
        cap_check.append((lid, cap["name"], lib[lid]["raw"] if lid in lib else None, agrees, len(pids), as_parsed))
        if len(pids) == 1 and lid in lib:
            fixed[next(iter(pids))] = lid
        elif len(pids) > 1:
            cap_multi[lid] = pids

    # by name: every roster entry of each person against every list name with the same or a near surname
    keys = list(by_key)
    near_keys = {}
    cands: dict[int, dict[int, int]] = collections.defaultdict(dict)
    for pid, idx in by_pid.items():
        for i in idx:
            e = ents[i]
            pool = []
            for sk in surname_keys(e):
                if sk not in near_keys:
                    near_keys[sk] = [k for k in keys if k == sk or near_surname(sk, k)]
                pool += [x for k in near_keys[sk] for x in by_key[k]]
            pool += [x for f in e.get("formers", ()) for x in by_key.get(surname_key(f), [])]
            for lid, le in pool:
                lv = level(e, le)
                if lv is not None and lv < cands[pid].get(lid, 9):
                    cands[pid][lid] = lv
    sfx_p = {pid: set().union(*(ents[i].get("suffix") or set() for i in idx)) for pid, idx in by_pid.items()}
    sfx_l = {lid: suffixes(r["suffix"]) for lid, r in lib.items()}
    got = resolve(cands, fixed, sfx_p, sfx_l)
    return {
        "ents": ents,
        "by_pid": by_pid,
        "persons": persons,
        "lib": lib,
        "cands": cands,
        "fixed": fixed,
        "got": got,
        "cap_check": cap_check,
        "cap_multi": cap_multi,
        "by_key": by_key,
    }


def index_library_ids(con: sqlite3.Connection, captures: list[dict], export: list[dict]) -> int:
    """persons.library_id (added here, nullable): the library's id for each person the list matches one to one, by a
    capture's id or by name (``match``); none for a person two list names fit equally, or a list name two persons
    share (a namesake, or one legislator held as two persons). Names, keys and the persons themselves are unchanged."""
    if "library_id" not in {r[1] for r in con.execute("PRAGMA table_info(persons)")}:
        con.execute("ALTER TABLE persons ADD COLUMN library_id INTEGER")
        con.execute("CREATE INDEX IF NOT EXISTS ix_persons_library ON persons(library_id)")
    if not export:
        return 0
    got = match(con, export, captures)["got"]
    con.executemany("UPDATE persons SET library_id = ? WHERE id = ?", [(lid, pid) for pid, lid in sorted(got.items())])
    return len(got)
