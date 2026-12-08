"""Check the persons' names in the index against the State Library's full list of legislators ("Arizona State
Legislators: Then & Now", apps.azlibrary.gov/officials), as the maintainer exported it from their own browser: a
review report only, no data changed.

Each person is matched by the library id first, where a Wayback capture of the legislator's page joins its roster
entries (``azlex_tools.people.azlibrary.claimed``), then by name: every roster spelling of the person against every
list name, surname plus given names, initials or nickname (``persons.names_ok``), suffixes and punctuation ignored.

    exact       the surname the same and the given names as the list prints them: in full, the first name with the
                middle ones as initials, the first name alone, or the nickname ("Tony Abril", "Norman H. Abell")
    normalized  the surname the same (letters only) and the names compatible otherwise: initials, "Wm.", a nickname
    near        a likely misreading: the same surname and a given name a letter or two off, or a surname close to the
                list's (same first letter or ending) with compatible given names

A person takes a library id only where the match is one to one, at the best level on both sides.

    uv run python scripts/review/azlibrary_names.py --pdf "<export>.pdf"   # write the list TSV, then the report
    uv run python scripts/review/azlibrary_names.py                         # the report from the tracked TSV
"""

from __future__ import annotations

import argparse
import collections
import difflib
import json
import re
import sqlite3
from pathlib import Path

from azlex_tools.people import azlibrary as A
from azlex_tools.people import persons as P
from azlex_tools.people.azlibrary import level, surname_keys

DB = Path("dist/azlex.sqlite")
REPORT = Path("data/review/azlibrary_names_2026-11-25.md")
HEADER = """The Arizona State Library's "Arizona State Legislators: Then & Now" database (apps.azlibrary.gov/officials),
its full list of legislators as the maintainer exported it from the search page in their own browser on 2026-11-25
(a 67-page PDF, "ArizonaLegislators-11_25_2026 8_58_25 AM.pdf"). No code fetched the site.
It lists the elected legislators by name only: no years, chambers or districts. Public officials' names, a public record.
Read by azlex_tools.people.azlibrary.read_export_pdf: each name with the id of the link on it
(apps.azlibrary.gov/officials/Legislators/Person/<library_id>). The page headers and footers are not names.
Columns: library_id. surname (a "/" between the library's two spellings, as printed). suffix (Jr., Sr., II-IV,
degrees: M.D., D.D.S., Ph.D., CSJ). given = first and middle names, titles (Dr., Rev., Sister) left out.
nickname = the quoted names, "; " between two. raw = the line as printed.
Rebuild: uv run python scripts/review/azlibrary_names.py --pdf "<the export>.pdf\""""
LEVELS = ("exact", "normalized", "near")


def unserved(checked: set[int], path: Path = A.LIBRARY) -> list[tuple[int, str]]:
    """The captured pages the build's links leave out: no service rows read (``azlibrary.load``), or no name
    ``azlibrary._entry`` can parse. Id and the page's name."""
    if not path.exists():
        return []
    kept = checked
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        page = json.loads(line)
        if page["legislator_id"] not in kept:
            out.append((page["legislator_id"], re.split(A._SECTIONS, page.get("heading") or "")[0].strip()))
    return out


def _source(con: sqlite3.Connection, rows: list[int]) -> str:
    """Where the index's spelling is printed: the roster (session, chamber, Arizona Memory node and page)."""
    out = []
    for slug, ch, node, page in con.execute(
        f"SELECT session_slug, chamber, node_id, page FROM members WHERE id IN ({','.join('?' * len(rows))}) "
        "ORDER BY year, chamber LIMIT 2",
        rows,
    ):
        out.append(f"{slug} {ch}" + (f", node {node} p. {page}" if node else ", roster capture"))
    return "; ".join(out)


def appointees(con: sqlite3.Connection, ents: list[dict], ent_pid: dict[int, int]) -> dict[int, str]:
    """person -> why: a member row noted "appointed", a predecessor's row noted "succeeded by" the person (in the same
    legislature), or the successor in member_changes (data/member_changes/*.tsv, journals and Richards to 1996)."""
    out = {}
    for pid, note in con.execute(
        "SELECT pm.person_id, m.note FROM members m JOIN person_members pm ON pm.member_id = m.id WHERE m.note LIKE '%appointed%'"
    ):
        out.setdefault(pid, f"roster note: {note}")
    by_leg = collections.defaultdict(list)
    for i, e in enumerate(ents):
        by_leg[e["leg"]].append(i)
    for slug, name, note in con.execute("SELECT session_slug, name, note FROM members WHERE note LIKE '%succeeded by %'"):
        leg = P.legislature(slug)
        for m in re.finditer(r"succeeded by (.+?)(?:,| \(|;|$)", note):
            pn = P.parse_name(m.group(1))
            if not pn or leg is None:
                continue
            succ = {"sur": pn[0], "given": pn[1], "forms": {pn[1]}, "nicks": set(), "bracketed": set(), "suffix": set()}
            for i in by_leg[leg]:
                if i in ent_pid and P.names_ok(ents[i], succ):
                    out.setdefault(ent_pid[i], f"roster note on {name} ({slug}): {note}")
    for pid, slug, left, src, refs in con.execute(
        "SELECT pm.person_id, c.session_slug, c.left_name, c.source, c.refs FROM member_changes c "
        "JOIN person_members pm ON pm.member_id = c.successor_member_id"
    ):
        out.setdefault(pid, f"member_changes ({src}): succeeded {left}, {slug}; refs {refs}")
    return out


_NOT_GIVEN = re.compile(r",?\s*\b(?:Pres|Speaker|President)\b\.?|\(\s*[DR]\s*\)", re.I)


def reparsed(name: str, by_key: dict) -> set[int]:
    """List names a roster spelling matches once read again with its commas as the periods the OCR took them for and
    an office left off ("A, C, Stanton", "Augusta, T. Larson", "Joe C. Haldiman, Pres."): the parser's misreading
    of the row, not the name's."""
    n = _NOT_GIVEN.sub(" ", name)
    n = re.sub(r"\s*,\s*", ". ", n) if not re.match(r"^[A-Z][A-Za-z'\- ]+, [A-Z][a-z]", n) else n
    pn = P.parse_name(n)
    if not pn or pn == P.parse_name(name):
        return set()
    e = {"sur": pn[0], "given": pn[1], "forms": {pn[1]}, "names": {n}, "nicks": set(), "bracketed": set(), "suffix": set()}
    return {lid for k in surname_keys(e) for lid, le in by_key.get(k, []) if (lv := level(e, le)) is not None and lv <= 1}


def junk(name: str) -> bool:
    """A roster row that is no name: digits, a stray "=", a heading's words, a run of letters no name has."""
    return bool(re.search(r"\d|=|\b(?:majority|minority|appointed|replace)\b|[a-z]{15,}", name, re.I))


def _years(p: dict) -> str:
    return f"{p['first']}-{p['last']}" if p["first"] != p["last"] else str(p["first"])


def _overlap(a: dict, b: dict) -> bool:
    return a["first"] <= b["last"] and b["first"] <= a["last"]


def report(con: sqlite3.Connection, res: dict) -> str:
    ents, by_pid, persons, lib, cands, got = (res[k] for k in ("ents", "by_pid", "persons", "lib", "cands", "got"))
    best = {pid: min(cands[pid].values(), default=9) for pid in persons}
    by_id = {pid for pid in res["fixed"]}
    matched = {pid for pid in persons if pid in got or best[pid] <= 1}
    ambiguous = matched - set(got)
    exact = {pid for pid in matched if pid not in by_id and best[pid] == 0}
    norm = {pid for pid in matched if pid not in by_id and best[pid] == 1}
    unmatched = sorted(set(persons) - matched, key=lambda p: (persons[p]["first"], persons[p]["key"]))
    claimants = collections.defaultdict(set)
    for pid, cs in cands.items():
        for lid, lv in cs.items():
            if lv <= 1:
                claimants[lid].add(pid)
    for pid, lid in got.items():
        claimants[lid].add(pid)
    free = [lid for lid in lib if not claimants[lid]]
    ent_pid = {i: pid for pid, idx in by_pid.items() for i in idx}
    appointed = appointees(con, ents, ent_pid)

    def spellings(pid):
        return sorted({n for i in by_pid[pid] for n in ents[i]["names"]})

    def rows_of(pid, name=None):
        return [r for i in by_pid[pid] for r in ents[i]["rows"] if name is None or name in ents[i]["names"]]

    near, near_taken, appoint, none = [], [], [], []
    for pid in unmatched:
        if pid in appointed:
            appoint.append(pid)  # also under (a) when a near list name is theirs
        cs = sorted((lid for lid, lv in cands[pid].items() if lv == 2), key=lambda x: lib[x]["raw"])
        free_cs = [lid for lid in cs if not claimants[lid]]
        if free_cs:
            near.append((pid, free_cs))
        elif cs:
            near_taken.append((pid, cs))
        elif pid not in appointed:
            none.append(pid)
    by_key = res["by_key"]
    parse_fail, not_name, wives, no_cand = [], [], [], []
    for pid in none:
        names_ = spellings(pid)
        evident = sorted({lid for n in names_ for lid in reparsed(n, by_key)}, key=lambda x: lib[x]["raw"])
        same_sur = sorted(
            {lid for i in by_pid[pid] for k in surname_keys(ents[i]) for lid, _ in by_key.get(k, [])},
            key=lambda x: lib[x]["raw"],
        )
        if evident:
            parse_fail.append((pid, evident))
        elif any(junk(n) for n in names_):
            not_name.append((pid, []))
        elif any(ents[i].get("mrs") for i in by_pid[pid]) and same_sur:
            wives.append((pid, same_sur))
        else:
            no_cand.append(pid)

    def closeness(pid, lid):
        sk = {A.surname_key(ents[i]["sur"]) for i in by_pid[pid]}
        r = max(difflib.SequenceMatcher(None, s, A.surname_key(lib[lid]["surname"])).ratio() for s in sk)
        g1 = lambda g: (g.split() or [""])[0].lower().strip(".")
        gr = max(
            difflib.SequenceMatcher(None, " ".join(ents[i]["given"]), P.fold(lib[lid]["given"]).replace(".", " ")).ratio()
            for i in by_pid[pid]
        )
        return r + gr / 2 + (g1(lib[lid]["given"]) in {g for i in by_pid[pid] for g in ents[i]["given"]})

    def near_rank(item):
        pid, cs = item
        return (-(len(cs) == 1), -max(closeness(pid, lid) for lid in cs), persons[pid]["first"])

    near.sort(key=near_rank)
    near_taken.sort(key=near_rank)

    def is_parse(pid):
        return any("(" in n for n in spellings(pid))

    def clash(pid, lid):
        """Every roster form's second given name an initial other than the list's."""
        lg = [w for w in P.fold(lib[lid]["given"]).replace(".", " ").split()]
        forms = [ents[i]["given"] for i in by_pid[pid] if len(ents[i]["given"]) >= 2]
        return len(lg) >= 2 and bool(forms) and all(g[1][0] != lg[1][0] for g in forms)

    def top_score(pid, lid):
        sk = {A.surname_key(ents[i]["sur"]) for i in by_pid[pid]}
        r = max(difflib.SequenceMatcher(None, x, A.surname_key(lib[lid]["surname"])).ratio() for x in sk)
        if r < 0.8 or clash(pid, lid) or is_parse(pid):
            return None
        chambers = {ents[i]["chamber"] for i in by_pid[pid]}
        p = persons[pid]
        beside = any(
            ents[j]["chamber"] in chambers and persons[q]["first"] - 2 <= p["last"] and p["first"] <= persons[q]["last"] + 2
            for q in claimants[lid]
            for j in by_pid[q]
        )
        return closeness(pid, lid) + (0.5 if beside else 0) + (0.5 if not claimants[lid] else 0)

    top = sorted(
        ((sc, pid, lid) for pid, cs in near + near_taken for lid in cs if (sc := top_score(pid, lid)) is not None),
        key=lambda x: (-x[0], persons[x[1]]["first"]),
    )
    seen_p, top20 = set(), []
    for sc, pid, lid in top:
        if pid not in seen_p:
            seen_p.add(pid)
            top20.append((pid, lid))
    top20 = top20[:20]
    multi = {lid: ps for lid, ps in claimants.items() if len(ps) > 1}
    split, weak_split, namesakes, split_pids = [], [], [], set()
    for lid, ps in sorted(multi.items(), key=lambda x: lib[x[0]]["raw"]):
        ps = sorted(ps, key=lambda p: persons[p]["first"])
        only = all({x for x, lv in cands[p].items() if lv <= 1} <= {lid} for p in ps)
        apart = not any(_overlap(persons[a], persons[b]) for i, a in enumerate(ps) for b in ps[i + 1 :])
        line = f"- {lib[lid]['raw']} ({lid}): " + "; ".join(
            f"{persons[p]['key']} ({_years(persons[p])}, {LEVELS[min(cands[p].get(lid, 0), 2)]}"
            + (", id" if got.get(p) == lid else "")
            + ")"
            for p in ps
        )
        gaps = [persons[b]["first"] - persons[a]["last"] for a, b in zip(ps, ps[1:])]
        weak = only and any(cands[q].get(lid, 0) == 1 for q in ps) and max(gaps) > 10
        if only and not weak:
            split_pids.update(ps)
        tag = " [weak: a name compatible only by initials, more than 10 years apart]" if weak else ""
        tag += "" if apart or not only else " [years overlap]"
        (weak_split if weak else split if only else namesakes).append(line + tag)
    out = []
    w = out.append
    w("# The index's legislators against the State Library's list, 2026-11-25")
    w("")
    w(
        "The persons table in dist/azlex.sqlite (built from the rosters) against the State Library's list of "
        f"legislators ({len(lib)} names, data/azlibrary/legislators_list_2026-11-25.tsv, the maintainer's own export "
        "of 2026-11-25). The list is of elected legislators, names only. Read by scripts/review/azlibrary_names.py; "
        "no data changed: the fixes below are proposals for a human reviewer."
    )
    w("")
    w("## After release")
    w("")
    w("Approved 2026-11-25 to wait until after the release (about 11/27): joining the possible splits below into one")
    w("person each, and the reviewed.py spelling corrections the misreadings propose (each after reading the page).")
    w("Done for the release: the degree fix for the captures, and persons.library_id for the persons matched one to")
    w("one (the ambiguous matches and the possible splits get none yet).")
    w("")
    w("## Numbers")
    w("")
    w(f"- persons in the index: {len(persons)}")
    w(f"- matched by library id (a Wayback capture's service joins the entries, and the list carries the id): {len(by_id)}")
    w(f"- matched exactly by name (surname and given names as the list prints them): {len(exact)}")
    w(f"- matched after normalization (initials, abbreviations, nicknames, punctuation, suffixes ignored): {len(norm)}")
    w(f"- of the matched, one to one (the person can carry the library id): {len(got)}")
    w(f"  - by the capture's id {len(by_id)}, by name {len(got) - len(by_id)}")
    w(f"- matched but ambiguous (two list names, or a list name two persons share equally): {len(ambiguous)}")
    w(f"- persons matching no list name: {len(unmatched)}")
    w(f"  - (a) likely misreadings: {len(near) + len(near_taken)}")
    w(f"    - (a1) beside a near list name no person matches: {len(near)}")
    w(
        f"    - (a2) beside a near list name another person matches (likely one legislator split, one spelling misread): {len(near_taken)}"
    )
    w(
        f"  - (b) appointees, who may never have been elected: {len(appoint)} (those beside a near list name are counted under (a) too)"
    )
    w(f"  - (c) no candidate by the name rules: {len(none)}")
    w(
        f"    - (c1) a roster row the parser misreads (a comma for a period, an office), with an evident list name: {len(parse_fail)}"
    )
    w(f"    - (c2) not a name (a heading or OCR noise read as a member): {len(not_name)}")
    w(f"    - (c3) a wife under her husband's name (Mrs. and his initials), a list name of the surname: {len(wives)}")
    w(f"    - (c4) no candidate: {len(no_cand)}")
    w(f"- list names matching no person: {len(free)}")
    w(f"- list names matching two or more persons: {len(multi)}")
    w(f"  - possible splits (the only compatible list name of each of its persons): {len(split)}, {len(split_pids)} persons")
    w(f"  - weak possible splits (initials only, over 10 years apart): {len(weak_split)}")
    w(f"  - namesakes: {len(namesakes)}")
    w(
        f"- persons who could carry a library id once the possible splits (not the weak ones) are joined: "
        f"{len(set(got) | split_pids)}"
    )
    agree = [c for c in res["cap_check"] if c[3]]
    w(
        f"- Wayback captures with service: {len(res['cap_check'])}; their ids on the list: "
        f"{sum(c[2] is not None for c in res['cap_check'])}; the capture's name agreeing with the list's for the same id: "
        f"{len(agree)}; captures joining one person: {len(res['fixed'])}"
    )
    w("")
    w("Levels: exact = the same surname (letters only) and given names a roster prints as the list does (in full, the")
    w("first name with middle initials, the first name alone, or the nickname). normalized = the same surname and names")
    w("compatible by the persons table's own rules (persons.names_ok: initials, Wm., nicknames). near = the same surname")
    w("with a first name a letter or two off, or a surname close to the list's (same first letter or ending, a ratio of")
    w("0.75 or more) with compatible given names or the same first initial.")
    w("")

    w("## Top 20 likely misreadings")
    w("")
    w("From (a1) and (a2) together: the surname close (a ratio of 0.8 or more), the middle initials not clashing, not a")
    w("parse artifact; a list name no other person matches, or one held by a person beside them in years and chamber,")
    w("ranks higher. Read the page first (see (a) for the proposal).")
    w("")
    w("| # | person (years) | index spelling(s) | list name (library id) | the list name's other person | roster source |")
    w("|---|---|---|---|---|---|")
    for n, (pid, lid) in enumerate(top20, 1):
        p = persons[pid]
        other = ", ".join(f"{persons[q]['key']} ({_years(persons[q])})" for q in sorted(claimants[lid])) or "none"
        w(
            f"| {n} | {p['key']} ({_years(p)}) | {'; '.join(spellings(pid))} | {lib[lid]['raw']} ({lid}) | {other} | "
            f"{_source(con, rows_of(pid))} |"
        )
    w("")

    w("## Library ids from the Wayback captures")
    w("")
    differ = [c for c in res["cap_check"] if c[3] is False]
    for lid, name, raw, _, n, _p in differ:
        w(f'- the names differ for {lid}: capture "{name}", list "{raw}"')
    degree = [c for c in res["cap_check"] if c[0] in (1456, 1253, 309, 163, 143)]
    w('Five captures print a degree after the name, which persons.parse_name took for the given names ("John F. Wettaw,')
    w('Ph.D." as "ph", "d"), so the captures joined no roster entry. Fixed 2026-11-25 (approved for the release):')
    w(
        'azlibrary._entry leaves the degrees (M.D., D.D.S., Ph.D.) and "Dr." off first. Each now joins its roster entries (the persons they are):'
    )
    w("")
    for lid, name, raw, _, n, _p in degree:
        w(
            f'- {lid}: capture "{name}", list "{raw}", persons its roster entries are: {n}'
            + ("" if n else " (no roster row of the name: not in the index)")
        )
    w("")
    lone = [c for c in res["cap_check"] if c[0] not in res["fixed"].values() and not (c[3] and c[5] is False)]
    by_lid = {lid: pid for pid, lid in got.items()}
    w(f"The other {len(lone)} captures with service join no single person (their service names no roster entry, or")
    w("entries another capture claims too); whether the name match gave the id a person anyway:")
    w("")
    served = {c["id"]: c["service"] for c in A.load()}
    for lid, name, raw, _, n, _p in lone:
        q = by_lid.get(lid)
        sv = sorted(served.get(lid, []), key=lambda x: (x[0], x[1]))
        span = f"legislatures {sv[0][0]}-{sv[-1][0]}, {'/'.join(sorted({x[1] for x in sv}))}" if sv else "no service"
        w(
            f'- {lid}: "{name}" (the capture: {span}), persons its roster entries are: {n}; by name: '
            + (f"{persons[q]['key']} ({_years(persons[q])})" if q else "none")
        )
    w("")
    gone = unserved({c[0] for c in res["cap_check"]})
    lines = [line for line in A.LIBRARY.read_text(encoding="utf-8").splitlines()] if A.LIBRARY.exists() else []
    w(
        f"The capture file holds {len(lines)} pages of {len({json.loads(x)['legislator_id'] for x in lines})} legislators "
        f"(some legislators captured twice); every legislator's name was checked above, {len(gone)} left out."
    )
    for lid, name in gone:
        w(f'- {lid}: capture "{name}", list "{lib[lid]["raw"] if lid in lib else "(not on the list)"}"')
    w("")

    w("## (a) Likely misreadings")
    w("")
    w("A person matching no list name, beside a list name close to theirs. Most likely first. Each shows the index's")
    w("spellings, the person's years, the roster behind the spelling (session, chamber, Arizona Memory node and PDF")
    w("page), and the list's name. A near name is a candidate, not proof. The proposal for each: read the page. If it")
    w("prints the list's spelling, the OCR misread it: add a reviewed.py correction of the row. If it prints the")
    w("index's spelling (a period roster's own spelling, \"Francis W. Munds\" for Frances Willard; or the list's error),")
    w('leave the row alone and join the person to the list by its library id. Rows tagged "parse" are the parser\'s')
    w("misreading of a row printed correctly (a parenthesis dropped), a code fix rather than a correction.")
    w("")
    w("### (a1) The list name matches no other person")
    w("")
    w("| # | person (years) | index spelling(s) | list name (library id) | roster source |")
    w("|---|---|---|---|---|")
    for n, (pid, cs) in enumerate(near, 1):
        p = persons[pid]
        names = "; ".join(spellings(pid))
        listed = "; ".join(f"{lib[lid]['raw']} ({lid})" for lid in cs)
        flag = (" (appointed)" if pid in appointed else "") + (" (parse)" if is_parse(pid) else "")
        w(f"| {n} | {p['key']} ({_years(p)}){flag} | {names} | {listed} | {_source(con, rows_of(pid))} |")
    w("")
    w("### (a2) The list name matches another person")
    w("")
    w("The near list name is already another person's: where the years are apart or the seat is the same, likely one")
    w("legislator the index holds as two persons, one of them under a misread spelling (a split to join as well as a")
    w("spelling to correct).")
    w("")
    w("| # | person (years) | index spelling(s) | list name (library id): the person it matches | roster source |")
    w("|---|---|---|---|---|")
    for n, (pid, cs) in enumerate(near_taken, 1):
        p = persons[pid]
        names = "; ".join(spellings(pid))
        listed = "; ".join(
            f"{lib[lid]['raw']} ({lid}): "
            + ", ".join(f"{persons[q]['key']} ({_years(persons[q])})" for q in sorted(claimants[lid]))
            for lid in cs
        )
        flag = (" (appointed)" if pid in appointed else "") + (" (parse)" if is_parse(pid) else "")
        w(f"| {n} | {p['key']} ({_years(p)}){flag} | {names} | {listed} | {_source(con, rows_of(pid))} |")
    w("")

    w("## (b) Appointees")
    w("")
    w("Persons matching no list name who were appointed to a vacancy (a roster note, or the successor in")
    w("data/member_changes/*.tsv): the library lists elected legislators, so it may leave them out.")
    w(f"Of the {len(appointed)} appointed persons in the index, {len(set(appointed) - set(unmatched))} match a list name.")
    w("")
    for pid in appoint:
        p = persons[pid]
        w(f"- {p['key']} ({_years(p)}): {'; '.join(spellings(pid))}. {appointed[pid]}. Roster: {_source(con, rows_of(pid))}")
    w("")

    w("## (c) No candidate by the name rules")
    w("")

    def c_line(pid, lids=()):
        p = persons[pid]
        extra = f" List: {'; '.join(lib[x]['raw'] + f' ({x})' for x in lids)}." if lids else ""
        return f"- {p['key']} ({_years(p)}): {'; '.join(spellings(pid))}. Roster: {_source(con, rows_of(pid))}.{extra}"

    w("### (c1) A row the parser misreads, with an evident list name")
    w("")
    w("Read again with its commas as periods or an office left off, the row matches a list name: a code fix in")
    w("persons.parse_name (or a reviewed.py correction of the row), not a misread name.")
    w("")
    out.extend(c_line(pid, lids) for pid, lids in parse_fail)
    w("")
    w("### (c2) Not a name")
    w("")
    w("A heading, a note or OCR noise the roster reader took for a member: rows to drop on review.")
    w("")
    out.extend(c_line(pid) for pid, _ in not_name)
    w("")
    w("### (c3) A wife under her husband's name")
    w("")
    w("\"Mrs.\" with her husband's initials (or name), which the persons rules keep apart from his name; the list's")
    w("legislators of that surname, one of them likely her (by her own name, the list's form).")
    w("")
    out.extend(c_line(pid, lids) for pid, lids in wives)
    w("")
    w("### (c4) No candidate")
    w("")
    w("A name the OCR damaged beyond the near rule, a member the list lacks (the latest sessions; an appointee no note")
    w("records after 1996, when member_changes ends), or a list name under another surname (a married name).")
    w("")
    free_by_sur = collections.defaultdict(list)
    for lid in free:
        for le in A.export_entries(lib[lid]):
            free_by_sur[le["sur_key"]].append(lid)
    for pid in no_cand:
        sks = {k for i in by_pid[pid] for k in surname_keys(ents[i])}
        firsts = {ents[i]["given"][0] for i in by_pid[pid] if ents[i]["given"] and len(ents[i]["given"][0]) > 1}
        hint = sorted({lid for k in sks for lid in free_by_sur.get(k, [])})
        hint += [  # a married name: the roster's surname among the list's given names ("Graham, Lisa", "Keegan, Lisa Graham")
            lid
            for lid in free
            if lid not in hint
            and sks & {A.surname_key(w) for w in lib[lid]["given"].split()[1:]}
            and firsts & {P.fold(w).strip(" .") for w in lib[lid]["given"].split()[:1]}
        ]
        w(c_line(pid, hint))
    w("")

    w("## List names matching no person")
    w("")
    w("Legislators the index lacks (a roster not read, a session missing), or holds under a spelling the rules don't")
    w("join; a near person from (a) is named where there is one.")
    w("")
    near_by_lid = collections.defaultdict(list)
    for pid, cs in near + near_taken:
        for lid in cs:
            near_by_lid[lid].append(pid)
    for lid in sorted(free, key=lambda x: lib[x]["raw"]):
        nb = near_by_lid.get(lid)
        extra = f" (near: {'; '.join(persons[p]['key'] for p in nb)})" if nb else ""
        w(f"- {lib[lid]['raw']} ({lid}){extra}")
    w("")

    w("## List names matching two or more persons")
    w("")
    w("A possible split is a list name that is the only list name compatible with each of its persons: one legislator")
    w("the index holds as two or more persons (years that overlap are marked: a second roster spelling or a misread")
    w("home in the same years). Otherwise namesakes: one of the persons is as compatible with another list name")
    w("(initials shared by several legislators, a father and son), so the list alone can't join them.")
    w("")
    w(f"### Possible splits ({len(split)})")
    w("")
    out.extend(split)
    w("")
    w(f"### Weak possible splits ({len(weak_split)})")
    w("")
    out.extend(weak_split)
    w("")
    w(f"### Namesakes ({len(namesakes)})")
    w("")
    out.extend(namesakes)
    w("")
    return "\n".join(out) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--pdf", type=Path, help="the export to read into the list TSV first")
    ap.add_argument("--db", type=Path, default=DB)
    ap.add_argument("--out", type=Path, default=REPORT)
    a = ap.parse_args()
    if a.pdf:
        rows = A.read_export_pdf(a.pdf)
        A.write_export(rows, header=HEADER)
        print(f"{A.EXPORT}: {len(rows)} names")
    rows = A.read_export()
    con = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
    res = A.match(con, rows, A.load())
    a.out.write_text(report(con, res), encoding="utf-8")
    print(f"{a.out}: {len(res['persons'])} persons, {len(res['got'])} with a library id")


if __name__ == "__main__":
    main()
