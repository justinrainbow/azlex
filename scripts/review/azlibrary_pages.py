"""Check the State Library's legislator pages, as saved in a browser, against the index: a review report only, no
data changed.

Each page (``azlex_tools.people.azlibrary_page``) gives the legislator's names and a service table, one row per
session (session, chamber, party, district, city, county, notes). The page is joined to the index's persons by its
library id (``azlibrary.match``: the one-to-one match, and every person the list name is a candidate for) and by
its service: a roster entry of the same legislature, chamber and county whose name fits the page's (or a "Mrs." of
the surname, for a woman). Kinds of finding:

    1 service missing   a session and chamber the page lists that no row of the person(s) has
    2 service extra     a row of the person(s) in a session the page doesn't list
    3 field             party, district (1967 on), county (to 1975) or city, session by session
    4 change            a mid-term change the page records (appointed, resigned, died, expelled, replaced by)
                        against member_changes
    5 person            one library legislator spread over two or more persons, two folded into one, a wife
                        under her husband's name, a page without service
    6 name              the page's name and other names against the index's

    uv run python -I scripts/review/azlibrary_pages.py "$AZLEX_DOWNLOADS/people"

The pages are read as text only. Writes data/review/azlibrary_pages_2026-11-25.md and .tsv.
"""

from __future__ import annotations

import argparse
import collections
import difflib
import re
import sqlite3
from pathlib import Path

from azlex_tools.people import azlibrary as A
from azlex_tools.people import azlibrary_page as Z
from azlex_tools.people import persons as P
from azlex_tools.people.azlibrary_page import DATE, citation, name_at, norm_date, page_changes  # noqa: F401

DB = Path("dist/azlex.sqlite")
REPORT = Path("data/review/azlibrary_pages_2026-11-25.md")
TSV = Path("data/review/azlibrary_pages_2026-11-25.tsv")
CHECKED = {1083, 54, 66, 1392, 1213, 1214, 431, 1454}  # the human reviewer's checks in azlibrary_names_2026-11-25.md
CHANGES_END = 41  # member_changes is read from the journals and Richards to 1996 (the 42nd Legislature on: none)
MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


# --- the index ---------------------------------------------------------------------------------------------------


def session_slugs(con: sqlite3.Connection) -> dict[tuple[int, str, int], str]:
    """(legislature, regular/special, ordinal) -> slug, from the sessions table and the members' slugs ("Special
    Session" is the 1st; "2nd-legislature-1st-regular-session" and "3rd-legislature-regular-session" alike)."""
    out = {}
    slugs = [r[0] for r in con.execute("SELECT slug FROM sessions")] + [
        r[0] for r in con.execute("SELECT DISTINCT session_slug FROM members")
    ]
    for slug in slugs:
        m = re.match(r"(\d+)(?:st|nd|rd|th)-legislature-(?:(\d+)(?:st|nd|rd|th)-)?(regular|special)-session$", slug)
        if m:
            out.setdefault((int(m.group(1)), m.group(3), int(m.group(2) or 1)), slug)
    return out


# --- helpers ------------------------------------------------------------------------------------------------------


def sur_of(name: str) -> str:
    pn = P.parse_name(re.sub(r"^(?:Mrs|Mr|Dr|Rep|Sen)\.\s+", "", A.strip_degrees(name)))
    return A.surname_key(pn[0]) if pn else ""


def name_keys(name: str) -> set[str]:
    """A name's surname as compared: its last word, and a surname of two words or a hyphen joined ("De Long, Bill",
    "McCune-Davis, Debbie", "Landrum-Taylor")."""
    out = {sur_of(name)}
    if "," in name:
        out.add(A.surname_key(name.split(",")[0]))
    else:
        words = re.sub(r"[\"“”][^\"“”]*[\"“”]|\([^)]*\)", " ", name).split()
        if len(words) >= 3:
            out.add(A.surname_key("".join(words[-2:])))
    return out - {""}


def same_given(a: str, b: str) -> bool:
    """The given names of two names compatible (initials, nicknames), the surnames left aside."""
    pa, pb = P.parse_name(A.strip_degrees(a)), P.parse_name(A.strip_degrees(b))
    if not pa or not pb:
        return False
    na = set(P.nicknames(a)) | P.bracketed(a)
    nb = set(P.nicknames(b)) | P.bracketed(b)
    ga = [pa[1], *((n,) for n in na)]
    gb = [pb[1], *((n,) for n in nb)]
    return bool(na & {g[0] for g in gb if g} or nb & {g[0] for g in ga if g}) or any(P.given_ok(x, y) for x in ga for y in gb)


def first_like(a: str, b: str) -> bool:
    """The first given names spelled out and a letter or so apart ("DBridgie" for Bridgie, the OCR's)."""
    pa, pb = P.parse_name(re.sub(r"\(?\bMrs\b\.?\)?,?", " ", a)), P.parse_name(b)
    if not pa or not pb or not pa[1] or not pb[1] or min(len(pa[1][0]), len(pb[1][0])) < 4:
        return False
    return difflib.SequenceMatcher(None, pa[1][0], pb[1][0]).ratio() >= 0.8


def same_name(a: str, b: str) -> bool:
    pa, pb = P.parse_name(A.strip_degrees(a)), P.parse_name(A.strip_degrees(b))
    if not pa or not pb:
        # a surname alone ("Beaham") against a whole name of it
        sa, sb = sur_of(a) or A.surname_key(a), sur_of(b) or A.surname_key(b)
        return sa == sb
    if A.surname_key(pa[0]) != A.surname_key(pb[0]) and not P.edit1(pa[0], pb[0]):
        return False
    if not pa[1] or not pb[1]:
        return True
    na = set(P.nicknames(a)) | P.bracketed(a)
    nb = set(P.nicknames(b)) | P.bracketed(b)
    ga = [pa[1], *((n,) for n in na)]
    gb = [pb[1], *((n,) for n in nb)]
    return bool(na & {g[0] for g in gb if g} or nb & {g[0] for g in ga if g}) or any(P.given_ok(x, y) for x in ga for y in gb)


def misread_home(raw: str) -> bool:
    """An index home the OCR garbled: a mark that's not a letter, capitals inside a word ("SUpPETIOT"), all capitals,
    or two letters or fewer ("SE", "eT")."""
    raw = raw.strip()
    return bool(
        re.search(r"[^A-Za-z .'’-]", raw) or re.search(r"[a-z][A-Z]", raw) or (raw.isupper() and len(raw) > 2) or len(raw) <= 2
    )


def home(s: str | None) -> str:
    return P.home_key(s or "")


def short(s: str, n: int = 90) -> str:
    s = re.sub(r"\s+", " ", s or "").strip()
    return s if len(s) <= n else s[: n - 1] + "…"


# --- the check ----------------------------------------------------------------------------------------------------


class Check:
    def __init__(self, con: sqlite3.Connection, pages: dict[int, Z.Page]):
        self.con = con
        self.pages = pages
        self.export = {r["library_id"]: r for r in A.read_export()}
        self.m = A.match(con, list(self.export.values()), A.load())
        self.slugs = session_slugs(con)
        self.rows = {
            r[0]: dict(zip(("id", "slug", "year", "chamber", "name", "party", "district", "counties", "home", "note"), r))
            for r in con.execute(
                "SELECT id, session_slug, year, chamber, name, party, district, counties, home, note FROM members"
            )
        }
        self.pid_of = dict(con.execute("SELECT member_id, person_id FROM person_members"))
        self.rows_of = collections.defaultdict(list)
        for mid, pid in self.pid_of.items():
            self.rows_of[pid].append(mid)
        self.persons = self.m["persons"]
        self.roster = collections.defaultdict(list)  # (slug, chamber) -> member ids
        for r in self.rows.values():
            self.roster[(r["slug"], r["chamber"])].append(r["id"])
        self.changes = [
            dict(
                zip(
                    (
                        "id",
                        "slug",
                        "leg",
                        "chamber",
                        "county",
                        "district",
                        "left_id",
                        "left",
                        "how",
                        "left_date",
                        "succ_id",
                        "succ",
                        "appointed",
                        "seated",
                        "source",
                        "refs",
                        "certainty",
                    ),
                    r,
                )
            )
            for r in con.execute(
                "SELECT id, session_slug, legislature, chamber, county, district, left_member_id, left_name, how, "
                "left_date, successor_member_id, successor_name, appointed_date, seated_date, source, refs, certainty "
                "FROM member_changes"
            )
        ]
        self.size = self._sizes()
        self.findings: list[dict] = []
        self.links: dict[int, set[int]] = {}
        self.rank: dict[tuple[int, int], tuple[int, int, float]] = {}
        self.dropped: dict[int, list[int]] = {}
        self.changes_found: list[dict] = []

    def _sizes(self) -> dict[tuple[str, str], tuple[int, int]]:
        """(slug, chamber) -> (rows, the usual size: the most rows a session of the legislature or the ones beside it
        has)."""
        per = {k: len({self.rows[i]["name"] for i in v}) for k, v in self.roster.items()}
        by_leg = collections.defaultdict(list)
        for (slug, ch), n in per.items():
            leg = P.legislature(slug)
            by_leg[(leg, ch)].append(n)
        out = {}
        for (slug, ch), n in per.items():
            leg = P.legislature(slug) or 0
            usual = max(max(by_leg.get((leg + d, ch), [0])) for d in (-1, 0, 1))
            out[(slug, ch)] = (n, usual)
        return out

    def add(self, lid: int, kind: int, sub: str, finding: str, evidence: str = "", index: str = "", **tsv) -> None:
        self.findings.append(
            {"lid": lid, "kind": kind, "sub": sub, "finding": finding, "evidence": evidence, "index": index, **tsv}
        )

    # -- linking

    def page_entry(self, lid: int, page: Z.Page) -> list[dict]:
        """The page's names as persons entries: the list's (``export_entries``) and the page's own heading and other
        names."""
        out = list(A.export_entries(self.export[lid])) if lid in self.export else []
        for n in [page.name, *page.other_names]:
            pn = P.parse_name(A.strip_degrees(n))
            if pn:
                out.append(
                    {
                        "sur": pn[0],
                        "sur_key": A.surname_key(pn[0]),
                        "given": pn[1],
                        "forms": {pn[1]},
                        "nicks": set(P.nicknames(n)),
                        "bracketed": set(),
                        "suffix": set(),
                        "mrs": False,
                    }
                )
        return out

    def link(self, lid: int, page: Z.Page) -> tuple[set[int], dict[int, str]]:
        """The persons the page is: by the id match, the name candidates and the service. pid -> how."""
        ents, how = self.m["ents"], {}
        les = self.page_entry(lid, page)
        female = page.info.get("Gender", "").lower() == "female"
        served = {(s.legislature, s.get("chamber").lower()) for s in page.service}
        counties = {
            (s.legislature, s.get("chamber").lower()): (s.get("county") or s.district_county or "").lower() for s in page.service
        }
        rank: dict[int, int] = {}
        for pid, got in self.m["got"].items():
            if got == lid:
                how[pid], rank[pid] = "the list's one-to-one match", 0
        for pid, cs in self.m["cands"].items():
            if lid in cs and pid not in how:
                how[pid], rank[pid] = f"list name ({('exact', 'normalized', 'near')[cs[lid]]})", 1 + cs[lid]
        sur_keys = {le["sur_key"] for le in les}
        for e in ents:
            k = (e["leg"], e["chamber"])
            if k not in served:
                continue
            c = counties.get(k)
            if c and e["counties"] and c not in e["counties"]:
                continue
            pid = self.pid_of.get(e["rows"][0])
            if pid is None:
                continue
            fits = any((lv := A.level(e, le)) is not None and lv <= 2 for le in les)
            wife = female and e.get("mrs") and A.surname_keys(e) & sur_keys
            if fits or wife:
                if pid not in how:
                    how[pid], rank[pid] = "service" + (" (Mrs. under the husband's name)" if wife and not fits else ""), 4
        # a near or service-only link gives way where the person is another list name's (one to one, or exact or
        # normalized): "James E. Shelley" is not James Franklin Holley
        for pid in [p for p, r in rank.items() if r >= 3]:
            got = self.m["got"].get(pid)
            if (got is not None and got != lid) or any(x != lid and lv <= 1 for x, lv in self.m["cands"].get(pid, {}).items()):
                if not how[pid].endswith("husband's name)"):
                    del how[pid], rank[pid]
        # keep a person only where its rows meet the page's service (a namesake of another era is not the page's)
        keep = {}
        for pid, h in how.items():
            legs = {(P.legislature(self.rows[r]["slug"]), self.rows[r]["chamber"]) for r in self.rows_of[pid]}
            if legs & served or h == "the list's one-to-one match":
                keep[pid] = h
                # how well: the rank, then the share of the person's rows in the page's county and chamber
                rs = [self.rows[r] for r in self.rows_of[pid]]
                agree = sum(
                    1
                    for r in rs
                    if (k := (P.legislature(r["slug"]), r["chamber"])) in served
                    and (not counties.get(k) or counties[k] in (r["counties"] or "").lower() or not r["counties"])
                    and self.city_ok(page, r)
                )
                page_nicks = {x for n in [page.name, *page.other_names] for x in P.nicknames(n)}
                if lid in self.export:
                    page_nicks |= {re.sub(r"[^a-z]", "", P.fold(x)) for x in self.export[lid]["nickname"].split(";") if x.strip()}
                idx_nicks = {x for r in rs for x in (*P.nicknames(r["name"]), *P.bracketed(r["name"]))}
                self.rank[(pid, lid)] = (rank[pid], -len(page_nicks & idx_nicks), -agree / max(1, len(rs)))
        return set(keep), keep

    def served_rows(self, pid: int, page: Z.Page) -> set[int]:
        legs = {(s.legislature, s.get("chamber").lower()) for s in page.service}
        return {r for r in self.rows_of[pid] if (P.legislature(self.rows[r]["slug"]), self.rows[r]["chamber"]) in legs}

    def city_ok(self, page: Z.Page, r: dict) -> bool:
        cities = {home(s.get("city")) for s in page.service if s.legislature == P.legislature(r["slug"])}
        return not r["home"] or not cities or any(P._home_like(home(r["home"]), c) for c in cities)

    # -- the kinds

    def run(self) -> None:
        claimed_by = collections.defaultdict(set)
        linked = {}
        for lid, page in sorted(self.pages.items()):
            linked[lid] = self.link(lid, page)
            for pid in linked[lid][0]:
                claimed_by[pid].add(lid)
        # a person two pages reach goes to the page it fits best (the list's match, then the name, then the county
        # and home); a tie is two library legislators folded into one person
        for pid, lids in list(claimed_by.items()):
            if len(lids) > 1:
                # each page reaching rows of its own (no session both list): two legislators in one person, kept
                served = {x: self.served_rows(pid, self.pages[x]) for x in lids}
                if all(not (served[x] & served[y]) for x in lids for y in lids if x < y):
                    continue
                best = min(self.rank[(pid, x)] for x in lids)
                keep = {x for x in lids if self.rank[(pid, x)] == best}
                for x in lids - keep:
                    linked[x][0].discard(pid)
                    self.dropped.setdefault(x, []).append(pid)
                claimed_by[pid] = keep
        for lid, page in sorted(self.pages.items()):
            pids, how = linked[lid]
            self.links[lid] = pids
            self.check_page(lid, page, pids, how)
        # two library legislators in one person
        for pid, lids in sorted(claimed_by.items()):
            if len(lids) > 1:
                p = self.persons[pid]
                names = "; ".join(f"{self.pages[x].name} ({x})" for x in sorted(lids))
                for x in sorted(lids):
                    self.add(
                        x,
                        5,
                        "fold",
                        f"one index person for {len(lids)} library legislators: {names}",
                        evidence=self.svc_span(self.pages[x]),
                        index=self.pdesc(pid),
                        field="person",
                        page_value=names,
                        index_value=p["key"],
                    )
        self.dedupe_changes()
        # a page without a person whose sessions have rows of the surname: the person is there, under another spelling
        near = collections.defaultdict(list)
        for f in self.findings:
            if f["kind"] == 1 and f["sub"] == "row under another person":
                near[f["lid"]].append(f["index"])
        for f in self.findings:
            if f["kind"] == 5 and f["sub"] == "no person" and near.get(f["lid"]):
                f["sub"] = "no person, rows under another spelling"
                f["finding"] = "no index person joined; the page's sessions have rows of the surname not joined to it"
                f["index"] = "; ".join(sorted(set(near[f["lid"]])))[:300]

    def svc_span(self, page: Z.Page) -> str:
        legs = sorted({(s.legislature or 0, s.get("chamber")) for s in page.service})
        if not legs:
            return "no service rows"
        by = collections.defaultdict(list)
        for leg, ch in legs:
            by[ch].append(leg)
        return "; ".join(f"{ch} {min(v)}-{max(v)}" if min(v) != max(v) else f"{ch} {v[0]}" for ch, v in by.items())

    def pdesc(self, pid: int) -> str:
        p = self.persons[pid]
        return f"{p['key']} ({p['first']}-{p['last']})"

    def check_page(self, lid: int, page: Z.Page, pids: set[int], how: dict[int, str]) -> None:
        name = page.name
        if not page.service:
            self.add(
                lid,
                5,
                "no service",
                "the page has no service table (an empty record)",
                evidence=short(" ".join(f"{k}: {v}" for k, v in page.info.items())),
                index="; ".join(self.pdesc(p) for p in pids) or "no person",
                field="service",
            )
            return
        rows = sorted({r for pid in pids for r in self.rows_of[pid]}, key=lambda r: (self.rows[r]["year"], self.rows[r]["slug"]))
        by_slug = collections.defaultdict(list)
        for r in rows:
            by_slug[(self.rows[r]["slug"], self.rows[r]["chamber"])].append(r)
        slug_any = collections.defaultdict(list)
        for r in rows:
            slug_any[self.rows[r]["slug"]].append(r)
        if not pids:
            self.add(
                lid,
                5,
                "no person",
                "no index person for the page's service",
                evidence=self.svc_span(page),
                index=self.successor_rows(page) or "none",
                field="person",
            )
        if len(pids) > 1:
            parts = "; ".join(f"{self.pdesc(p)} [{how[p]}]" for p in sorted(pids, key=lambda p: self.persons[p]["first"] or 0))
            seen: dict[tuple[str, str], int] = {}
            both = set()
            for p in pids:
                for r in self.rows_of[p]:
                    k = (self.rows[r]["slug"], self.rows[r]["chamber"])
                    if k in seen and seen[k] != p:
                        both.add(k)
                    seen.setdefault(k, p)
            note = (
                f"; {len(both)} session(s) in two of the persons at once (a duplicate row, or a namesake: check before joining)"
                if both
                else ""
            )
            self.add(
                lid,
                5,
                "split" if not both else "split, overlapping",
                f"one library legislator, {len(pids)} index persons{note}",
                evidence=self.svc_span(page),
                index=parts,
                field="person",
                page_value=name,
                index_value="; ".join(self.persons[p]["key"] for p in sorted(pids)),
            )
        forms = [name, *page.other_names]
        if lid in self.export:
            forms.append(f"{self.export[lid]['surname'].split('/')[0]}, {self.export[lid]['given']}")
        for p in pids:
            # under her husband's name: "Mrs." with given names that are not hers ("Mrs. J. H. Westover" for Anna
            # Rebecca; not "Mrs. E. B. Thode", Edna Blodwen's own initials)
            names = {self.rows[r]["name"] for r in self.rows_of[p]} | {self.persons[p]["name"]}
            mrs = [n for n in names if re.search(r"\bMrs\b", n)]
            own = [f for f in forms if not re.search(r"\bMrs\b", f)]  # the page's other names include "Mrs. J. H. ..."
            husband = [
                n for n in mrs if not any(same_given(re.sub(r"\(?\bMrs\b\.?\)?,?", " ", n), f) or first_like(n, f) for f in own)
            ]
            if husband:
                if page.info.get("Gender", "").lower() == "female":
                    self.add(
                        lid,
                        5,
                        "wife",
                        f"a wife under her husband's name: {husband[0]}",
                        evidence=f"page: {name}",
                        index=self.pdesc(p),
                        field="name",
                        page_value=name,
                        index_value=husband[0],
                    )
        # a session the page lists twice (two notes): the notes read together
        first: dict[tuple, Z.Service] = {}
        for s in page.service:
            k = (s.legislature, s.session, s.number, s.get("chamber"))
            if k in first and s.get("notes") and s.get("notes") not in first[k].get("notes"):
                first[k].raw["notes"] = (first[k].get("notes") + "; " + s.get("notes")).strip("; ")
            first.setdefault(k, s)
        page_slugs = set()
        matched: list[tuple[Z.Service, int | None]] = []
        regs = {(s.legislature, s.get("chamber").lower()) for s in page.service if s.session == "regular"}
        for s in page.service:
            ch = s.get("chamber").lower()
            assert s.legislature and s.session and s.number
            slug = self.slugs.get((s.legislature or 0, s.session or "", s.number or 0))
            if (slug, ch) in page_slugs and slug:
                continue  # the page lists the session twice (two notes)
            page_slugs.add((slug, ch))
            if slug and by_slug.get((slug, ch)):
                cands = by_slug[(slug, ch)]
                cty = (s.district_county or s.get("county") or "").lower()
                best = next((r for r in cands if cty and cty in (self.rows[r]["counties"] or "").lower()), cands[0])
                matched.append((s, best))
                continue
            matched.append((s, None))
            self.missing(lid, page, s, slug, ch, slug_any, rows, regs)
        # 2: rows the page doesn't list
        for (slug, ch), rs in sorted(by_slug.items(), key=lambda kv: self.rows[kv[1][0]]["year"]):
            if (slug, ch) not in page_slugs:
                r = self.rows[rs[0]]
                other = [s for s in page.service if self.slugs.get((s.legislature or 0, s.session or "", s.number or 0)) == slug]
                leg = P.legislature(slug)
                specials = [x for x in page.service if x.legislature == leg and x.session == "special"]
                if other:
                    sub = "other chamber"
                elif "special" not in slug:
                    sub = "regular"
                elif specials:
                    sub = "special, the page lists other specials of the legislature"
                else:
                    sub = "special, the page lists no specials of the legislature"
                self.add(
                    lid,
                    2,
                    sub,
                    f"{slug} {ch}: an index row the page doesn't list"
                    + (f" (the page has the {other[0].get('chamber')} that session)" if other else ""),
                    evidence=self.svc_span(page),
                    index=f"member {r['id']} {r['name']} ({self.persons[self.pid_of[r['id']]]['key']})",
                    session_slug=slug,
                    field="service",
                    index_value=f"{ch} {r['name']}",
                )
        self.fields(lid, matched)
        self.page_change_rows(lid, page, pids)
        self.names(lid, page, pids)

    def successor_rows(self, page: Z.Page) -> str:
        sk = sur_of(page.name)
        legs = {(s.legislature, s.get("chamber").lower()) for s in page.service}
        hits = [c for c in self.changes if (c["leg"], c["chamber"]) in legs and sk and sur_of(c["succ"] or "") == sk]
        return "; ".join(f"member_changes {c['id']}: {c['left']} {c['how']}, successor {c['succ']}" for c in hits)

    def congress(self, page: Z.Page) -> bool:
        """A page whose service rows are its legislator's U.S. House terms (no state legislature service in the
        biography, a congressional district)."""
        bio = " ".join(page.paragraphs)
        return not self.links.get(self.lid_of(page)) and bool(re.search(r"Congressional District|\bCongress\b", bio))

    def lid_of(self, page: Z.Page) -> int:
        return next(k for k, v in self.pages.items() if v is page)

    def missing(self, lid, page, s: Z.Service, slug, ch, slug_any, rows, regs) -> None:
        label = s.label
        ev = f"{label}, {s.get('chamber')}, {s.get('district')}, {s.get('city')}"
        tsv = {"session_slug": slug or label, "field": "service", "page_value": f"{ch} {s.get('district')}"}
        if slug is None:
            self.add(lid, 1, "session unknown", f"{label}: no such session in the index", ev, "", **tsv)
            return
        if slug in slug_any:
            other = self.rows[slug_any[slug][0]]
            self.add(
                lid,
                3,
                "chamber",
                f"{slug}: the page says {ch}, the index {other['chamber']}",
                ev,
                f"member {other['id']} {other['name']}",
                **{**tsv, "field": "chamber", "index_value": other["chamber"]},
            )
            return
        n, usual = self.size.get((slug, ch), (0, 0))
        if n == 0:
            if s.session == "special":
                sub = "special, borrowed roster" if (s.legislature, ch) in regs else "special, no roster"
                self.add(
                    lid,
                    1,
                    sub,
                    f"{slug} {ch}: the index has no roster for the special session"
                    + ("; the person has the regular session's row" if sub.endswith("borrowed roster") else ""),
                    ev,
                    "",
                    **tsv,
                )
            else:
                self.add(lid, 1, "no roster", f"{slug} {ch}: the index has no roster for this session", ev, "", **tsv)
            return
        # the roster has a row of the surname (or near) in the county: a person apart, a misreading
        sks = {sur_of(n) for n in [page.name, *page.other_names]} | (
            {A.surname_key(self.export[lid]["surname"].split("/")[0])} if lid in self.export else set()
        )
        sks.discard("")
        cty = (s.get("county") or s.district_county or "").lower()
        near = []
        for mid in self.roster[(slug, ch)]:
            r = self.rows[mid]
            rk = A.surname_key(pn[0]) if (pn := P.parse_name(r["name"])) else ""
            if any(rk == k or A.near_surname(rk, k) for k in sks):
                if not cty or not r["counties"] or cty in r["counties"].lower() or (s.district and r["district"] == s.district):
                    near.append(r)
        if near:
            r = near[0]
            pid = self.pid_of.get(r["id"])
            self.add(
                lid,
                1,
                "row under another person",
                f"{slug} {ch}: a row of the surname, not joined to the person",
                ev,
                f"member {r['id']} {r['name']} ({self.persons[pid]['key'] if pid else 'no person'})",
                **{**tsv, "index_value": r["name"]},
            )
            return
        hits = [c for c in self.changes if c["slug"] == slug and c["chamber"] == ch and sur_of(c["succ"] or "") in sks]
        if hits:
            c = hits[0]
            self.add(
                lid,
                1,
                "successor without a row",
                f"{slug} {ch}: a member_changes successor with no roster row",
                ev,
                f"member_changes {c['id']}: {c['left']} {c['how']}, successor {c['succ']}",
                **{**tsv, "index_value": c["succ"]},
            )
            return
        if usual and n < 0.9 * usual:
            self.add(
                lid,
                1,
                "partial roster",
                f"{slug} {ch}: missing from a partial roster ({n} names, usually {usual})",
                ev,
                "",
                **tsv,
            )
            return
        note = s.get("notes")
        if page_changes(note):
            sub = "joined or left mid-session (the page's note)"
        elif self.congress(page):
            sub = "U.S. House service on the page"
        else:
            sub = "special, own roster" if s.session == "special" else "real gap"
        self.add(
            lid,
            1,
            sub,
            f"{slug} {ch}: not on the index's roster ({n} names)" + (f"; page note: {short(note, 60)}" if note else ""),
            ev,
            "",
            **tsv,
        )

    def fields(self, lid: int, matched: list[tuple[Z.Service, int | None]]) -> None:
        """3: party, district (1967 on), county (to 1975), city. Which side looks wrong: one odd row on one side
        against the same value on both sides in the rows before and after (same chamber)."""
        pairs = [(s, self.rows[r]) for s, r in matched if r is not None]

        def vals(s: Z.Service, r: dict) -> dict[str, tuple[str, str] | None]:
            out: dict[str, tuple[str, str] | None] = {}
            pc = s.party_code
            out["party"] = (pc, r["party"]) if pc and r["party"] else None
            out["district"] = (
                (str(s.district), str(r["district"]))
                if s.district is not None and r["district"] is not None and (s.legislature or 0) >= 28
                else None
            )
            pc_ = (s.district_county or s.get("county") or "").lower() if (s.legislature or 99) <= 27 else ""
            rc = {c.strip().lower() for c in (r["counties"] or "").split(",") if c.strip()}
            out["county"] = (pc_, ", ".join(sorted(rc))) if pc_ and rc else None
            out["city"] = (s.get("city"), r["home"]) if s.get("city") and r["home"] else None
            return out

        rows = [(s, r, vals(s, r)) for s, r in pairs]
        for i, (s, r, v) in enumerate(rows):
            for f, pv in v.items():
                if pv is None:
                    continue
                a, b = pv
                if f == "county":
                    same = a in {c.strip() for c in b.split(",")}
                elif f == "city":
                    same = P._home_like(home(a), home(b)) or home(a) in home(b) or home(b) in home(a)
                else:
                    same = a == b
                if same:
                    continue
                side = self.side(rows, i, f)
                sub = f
                if f == "city" and misread_home(b):
                    sub, side = "city, the index's home misread", side or "the index's home looks misread (OCR)"
                self.add(
                    lid,
                    3,
                    sub,
                    f"{r['slug']} {r['chamber']}: {f} {a} on the page, {b} in the index" + (f"; {side}" if side else ""),
                    f"{s.label}, {s.get('chamber')}, {s.get('party')}, {s.get('district')}, {s.get('city')}, {s.get('county')}",
                    f"member {r['id']} {r['name']}",
                    session_slug=r["slug"],
                    field=f,
                    page_value=a,
                    index_value=b,
                    side=side,
                )

    @staticmethod
    def side(rows, i: int, f: str) -> str:
        s, r, v = rows[i]
        ch = r["chamber"]
        nb = [rows[j] for j in (i - 1, i + 1) if 0 <= j < len(rows) and rows[j][1]["chamber"] == ch and rows[j][2].get(f)]
        if len(nb) < 1:
            return ""
        a, b = v[f]
        page_n = {x[2][f][0] for x in nb}
        idx_n = {x[2][f][1] for x in nb}
        if len(nb) == 2 and len(page_n) == 1 and page_n == idx_n:
            k = next(iter(page_n))
            if f == "city":
                eq = lambda x, y: P._home_like(home(x), home(y))
            elif f == "county":
                eq = lambda x, y: x in {c.strip() for c in y.split(",")} or y in {c.strip() for c in x.split(",")}
            else:
                eq = lambda x, y: x == y
            if eq(b, k) and not eq(a, k):
                return "the page's row is the odd one (likely the library's slip)"
            if eq(a, k) and not eq(b, k):
                return "the index's row is the odd one (likely the index's slip)"
        return ""

    # -- 4

    def page_change_rows(self, lid: int, page: Z.Page, pids: set[int]) -> None:
        for s in page.service:
            for c in page_changes(s.get("notes")):
                slug = self.slugs.get((s.legislature or 0, s.session or "", s.number or 0))
                self.changes_found.append({"lid": lid, "page": page, "svc": s, "slug": slug, "pids": pids, **c})

    def dedupe_changes(self) -> None:
        """One change, from the page of the one who left and the successor's page alike."""
        groups: dict[tuple, list[dict]] = {}
        for c in self.changes_found:
            me = c["page"].name
            left, succ = (me, c["other"]) if c["role"] == "left" else (c["other"], me)
            key = (c["svc"].legislature, c["svc"].get("chamber").lower(), sur_of(left), sur_of(succ) if succ else "")
            k2 = next((k for k in groups if k[:3] == key[:3] and (not k[3] or not key[3] or k[3] == key[3])), None)
            if k2 and not k2[3] and key[3]:
                groups[key] = groups.pop(k2)
                k2 = key
            groups.setdefault(k2 or key, []).append({**c, "left": left, "succ": succ})
        self.change_groups = groups
        for key, cs in groups.items():
            self.compare_change(key, cs)

    def compare_change(self, key: tuple, cs: list[dict]) -> None:
        leg, ch, lk, sk = key
        c0 = cs[0]
        lids = sorted({c["lid"] for c in cs})
        left = next((c["left"] for c in cs if c["role"] == "left"), c0["left"])
        succ = next((c["succ"] for c in cs if c["role"] == "successor"), c0["succ"])
        how = next((c["how"] for c in cs if c["role"] == "left" and c["how"]), "") or next((c["how"] for c in cs if c["how"]), "")
        dates = {c["date_kind"]: c["date"] for c in cs if c["date"]}
        slug = c0["slug"]
        cite = ""
        for c in cs:
            cite = citation(c["page"].paragraphs, [n.split()[-1] for n in (left, succ) if n], c["date"]) or cite
            if cite:
                break
        ev = "; ".join(f'{c["svc"].label}: "{short(c["svc"].get("notes"), 100)}"' for c in cs[:2])
        if cite:
            ev += f" (bio cites: {cite})"
        desc = f"{left} {how or 'left'}" + (f", {succ}" if succ else "") + "".join(f"; {k} {v}" for k, v in sorted(dates.items()))
        lid = lids[0]
        base = {"session_slug": slug or "", "field": "member_change", "page_value": desc}
        hits = [
            m
            for m in self.changes
            if m["leg"] == leg
            and m["chamber"] == ch
            and ((lk and sur_of(m["left"] or "") == lk) or (sk and sur_of(m["succ"] or "") == sk))
        ]
        hits_other_ch = [
            m
            for m in self.changes
            if m["leg"] == leg
            and m["chamber"] != ch
            and ((lk and sur_of(m["left"] or "") == lk) or (sk and sur_of(m["succ"] or "") == sk))
        ]
        hits_near_leg = [m for m in self.changes if abs((m["leg"] or 0) - leg) == 1 and lk and sur_of(m["left"] or "") == lk]
        if not hits:
            if hits_near_leg:
                m = hits_near_leg[0]
                self.add(
                    lid,
                    4,
                    "under the next or previous legislature",
                    f"{desc}: member_changes has it under the {m['leg']}th legislature",
                    ev,
                    self.mc(m),
                    **{**base, "index_value": self.mc(m)},
                    lids=lids,
                )
                return
            if hits_other_ch:
                m = hits_other_ch[0]
                self.add(
                    lid,
                    4,
                    "wrong chamber",
                    f"{desc}: member_changes has it under the {m['chamber']}",
                    ev,
                    self.mc(m),
                    **{**base, "index_value": self.mc(m)},
                    lids=lids,
                )
                return
            sub = "missing, after member_changes ends" if leg > CHANGES_END else "missing"
            self.add(lid, 4, sub, desc, ev, "none", **{**base, "index_value": ""}, lids=lids)
            return
        m = hits[0]
        problems = []
        if lk and sur_of(m["left"] or "") != lk:
            problems.append(f"the one who left: page {left}, index {m['left']}")
        elif left and m["left"] and not same_name(left, m["left"]) and not re.match(r"Mrs\.", m["left"] or ""):
            problems.append(f"the one who left named differently: page {left}, index {m['left']}")
        if re.match(r"Mrs\.", m["left"] or "") and m["succ"] and sur_of(m["succ"]) == sur_of(m["left"]):
            problems.append(
                f'widow mix-up: the index\'s one who left is "{m["left"]}", her successor {m["succ"]}; the page names {left}'
            )
        if sk and m["succ"] and sur_of(m["succ"]) != sk:
            problems.append(f"successor: page {succ}, index {m['succ']}")
        elif succ and m["succ"] and not same_name(succ, m["succ"]):
            problems.append(f"successor named differently: page {succ}, index {m['succ']}")
        elif succ and not m["succ"]:
            problems.append(f"the index has no successor; the page names {succ}")
        if how and m["how"] and how != m["how"] and how != "vacated":
            problems.append(f"how: page {how}, index {m['how']}")
        idx_dates = {"left": m["left_date"], "appointed": m["appointed"], "seated": m["seated"]}
        for k, v in dates.items():
            iv = idx_dates.get(k)
            if k == "noted":
                continue
            if iv and v and not iv.startswith(v) and not v.startswith(iv):
                problems.append(f"{k} date: page {v}, index {iv}")
            elif v and not iv and len(v) == 10:
                problems.append(f"{k} date {v} on the page, none in the index (no date)")
        if problems:
            for p in problems:
                sub = (
                    "widow mix-up"
                    if p.startswith("widow")
                    else (
                        ("date missing in the index" if p.endswith("(no date)") else "date differs")
                        if " date" in p
                        else ("name" if "named" in p or p.startswith(("successor", "the one")) else "other")
                    )
                )
                if "no successor" in p:
                    sub = "successor missing"
                self.add(lid, 4, sub, f"{desc}: {p}", ev, self.mc(m), **{**base, "index_value": self.mc(m)}, lids=lids)

    @staticmethod
    def mc(m: dict) -> str:
        d = "".join(f", {k} {m[k]}" for k in ("left_date", "appointed", "seated") if m[k])
        return (
            f"member_changes {m['id']}: {m['left']} {m['how']}{d}, successor {m['succ'] or 'none'} ({m['slug']}, {m['source']})"
        )

    # -- 6

    def names(self, lid: int, page: Z.Page, pids: set[int]) -> None:
        exp = self.export.get(lid)
        text = " ".join(page.paragraphs)
        if exp is None:
            self.add(
                lid,
                6,
                "not on the list",
                f"{page.name}: the library id is not on the exported list",
                field="name",
                page_value=page.name,
            )
        else:
            pn = P.parse_name(A.strip_degrees(page.name))
            les = A.export_entries(exp)
            if pn and les and not any(A.surname_key(pn[0]) == le["sur_key"] and P.given_ok(pn[1], le["given"]) for le in les):
                self.add(
                    lid,
                    6,
                    "page vs list",
                    f"the page heads it {page.name}, the list prints {exp['raw']}",
                    field="name",
                    page_value=page.name,
                    index_value=exp["raw"],
                )
        if not pn_ok(page.name):
            self.add(lid, 5, "parse", f"the page's name doesn't parse: {page.name}", field="name", page_value=page.name)
        forms = [page.name, *page.other_names] + ([f"{exp['surname'].split('/')[0]}, {exp['given']}"] if exp else [])
        for pid in sorted(pids):
            p = self.persons[pid]
            names = sorted({self.rows[r]["name"] for r in self.rows_of[pid]})
            idx_sur = {sur_of(n) for n in names} - {""}
            page_sur = {sur_of(f) for f in forms} - {""}
            if exp:
                page_sur |= {A.surname_key(s) for s in exp["surname"].split("/")}
                page_sur |= {A.surname_key(w) for s in exp["surname"].split("/") for w in s.split() if len(w) >= 3}
            odd = [n for n in names if name_keys(n) and not name_keys(n) & page_sur]
            wife = bool(re.search(r"\bMrs\b", p["name"]))
            for n in odd:
                self.add(
                    lid,
                    6,
                    "surname",
                    f"the index spells {n}; the page {page.name}" + self.who_right(n, page.name, text),
                    field="surname",
                    page_value=page.name,
                    index_value=n,
                    index=self.pdesc(pid),
                )
            bad_given = [
                n
                for n in names
                if name_keys(n) & page_sur
                and not wife
                and not re.search(r"\bMrs\b", n)
                and not any(same_given(n, f) for f in forms)
            ]
            for n in bad_given:
                self.add(
                    lid,
                    6,
                    "given names",
                    f"the index has {n}; the page {page.name}"
                    + (f" (other names: {', '.join(page.other_names)})" if page.other_names else "")
                    + self.who_right(n, page.name, text),
                    field="given",
                    page_value=page.name,
                    index_value=n,
                    index=self.pdesc(pid),
                )
            del idx_sur

    @staticmethod
    def who_right(idx: str, pg: str, text: str) -> str:
        """Where the page's own biography spells the index's form (and not the heading's), the heading is the slip."""
        a, b = P.parse_name(idx), P.parse_name(pg)
        if not a or not b:
            return ""
        wa = [w for w in (a[0], *a[1]) if len(w) > 2]
        wb = [w for w in (b[0], *b[1]) if len(w) > 2]
        low = P.fold(text)
        diff_a = [w for w in wa if w not in wb]
        diff_b = [w for w in wb if w not in wa]
        ca = sum(len(re.findall(rf"\b{re.escape(w)}\b", low)) for w in diff_a)
        cb = sum(len(re.findall(rf"\b{re.escape(w)}\b", low)) for w in diff_b)
        if diff_a and ca >= 2 and ca >= 3 * cb:
            return (
                f" (the page's biography spells {', '.join(diff_a)} {ca} times, the heading's form never: the index looks right)"
            )
        return ""


def pn_ok(name: str) -> bool:
    return P.parse_name(A.strip_degrees(name)) is not None


# --- output -------------------------------------------------------------------------------------------------------

# Read from the tables below by hand (a human reviewer should check each against the journal or roster first).
TOP = [
    "1. Morris Goldwater (527) is not in the index: his page lists the 2nd Legislature (1915), Senate, Yavapai; the "
    "index's 2nd Legislature Senate roster has 18 names and no Goldwater. The same roster's House lacks two Yavapai "
    "members, J. E. Leeper (836) and Otto Ferdinand Orthel (1066). (kind 1, real gap; kind 5, no person)",
    "2. 6th Legislature (1923) House, Maricopa: Robert Leslie Finch (445), Oswald Cross Ludwig, Jr. (868) and Freeda "
    "Marks (897) are on their pages and not on the index's roster (44 names). (kind 1, real gap)",
    "3. The 32nd Legislature, 1st Regular Session (1975) has no roster in the index at all: eight pages list service "
    "in it. (kind 1, no roster)",
    "4. Verne D. Seidel, Jr. (1256): the page says he was appointed 8/1/1986 to replace Rep. Sam McConnell, who died "
    "7/21/1986; member_changes 97 names Frank McElhaney (died 1985-12-07) as the one who left. (kind 4, name)",
    "5. Tom Smith (1291), sworn in 3/25/1991 to replace Jim Meredith: member_changes 106 has no one who left. (kind 4, name)",
    "6. Mid-term changes before 1997 that member_changes lacks (none under the legislature before or after either): "
    "Dr. C. C. Creighton died on election day 11/6/1962 (replaced by Charles W. Sechrist, 309; member_changes 74 "
    "separately seats a Charles W. Sechrist in the Senate 1965-09-15, 27th Legislature, with no one who left); Dave Jenks resigned effective 5/31/1967 (Albert Faron, 718); Thomas "
    "Goodwin resigned (Joseph P. Hershberger, III, appointed 6/14/1972, 639); Wallace H. Larson died (Augusta T. "
    "Larson appointed July 1954, 828); Sen. A. C. Stanton died 5/21/1956 (no replacement identified, 1309). (kind 4)",
    "7. After 1996, where member_changes has none: Paton (1083, resigned 2/22/2010, Frank Antenori), Bundgaard (181, "
    "resigned 1/6/2012, Judy Burges), Sinema (870, David Lujan sworn in 1/12/2012), Wayne Gardner (499, resigned "
    "6/2/2000, Galen Updike), Jack Jackson, Jr. (706, resigned 7/12/2013, Carlyle Begay), Debra Norris (1040, Noemi "
    "Norris appointed 6/18/2002), Jorge Luis Garcia (1581, died; Maria Garcia sworn in 11/10/2010), Daniel Patterson "
    "(1084, resigned 4/11/2012). (kind 4, missing after member_changes ends)",
    '8. Names wrong in member_changes: "Robert I. Gleason" for Roger Irving Gleason (520, 1944); "Frank T. Poms" for '
    "Franklin Thomas Pomeroy as the one who left (1135; the page has him resigning Sept. 1937, the index seats his "
    'successor 1938-09-15); "Joseph M. Curtis, Jr." for Joseph Nahum Curtis, Jr. (327, 1933). ("Elizabeth Kelley", '
    "1933, is Mary Elizabeth Kelley, 768: the page's note says Mary E.) (kind 4, name)",
    "9. The widow mix-up is confirmed from William George Rosenbaum's own page (1214): \"died 1/12/1949 and was "
    'replaced by wife"; member_changes 51 names "Mrs. W. G. Rosenbaum" as the one who died. (checked; kind 4)',
    "10. Two library legislators in one person: lewis-j-tom-1-house (1912-1931) holds James Thomas Lewis (843, House "
    "1-6) and John Thomas Lewis (844, House 9-10); nelson-w-l-8-house (1927-1936) holds William Louis "
    'Nelson\'s House rows (1032, House 8-9) and a 12th Legislature Senate row printed "Aaron Nelson", in Gus W. '
    "Nelson's Senate years (1030); williams-s-o-8-house (1927-1937) overlaps Lawrence Samuel "
    "Williams (1474). (kind 5, fold; kind 2)",
    "11. 93 pages are split over two or three index persons (90 cleanly, 3 with a session in two persons at once): "
    "among them Jack A. Brown (172, 1963-1974 and 1987-2010), Debbie McCune Davis (934) and Leah Landrum Taylor (823) "
    "under three surnames each, Ruth Adams White (14), and the OCR spellings (Beham, Carsen, Seaburg, Suber, Humt). "
    "(kind 5, split)",
    '12. Wives under their husbands\' names ("Mrs." and given names not hers): Mrs. Weldon Bailey (66), Mrs. H. C. '
    "Caveness (242, Ann Blanche E. Cavness), Mrs. W. G. Rosenbaum (1213), Mrs. J. H. Westover (1454). Mrs. J. E. Bevan "
    '(116) is left out: her page also gives "Mrs. Jessie E. Bevan". The other "Mrs." persons (Thode, Earl, Eliot, '
    "Porter) carry their own names and are splits only. (kind 5, wife)",
    "13. Raúl Grijalva's page (1783) lists 22 sessions (46th-56th Legislature, House) that are his U.S. House terms; "
    "the biography is a congressman's. The library's error: nothing to add to the index. (kind 1)",
    "14. F. T. Gibbings (505): the page has the Senate in the 30th Legislature (1971); the index has him on the House "
    "roster that session (member 5510), so he is split (gibbings-f-t-28-senate, gibbings-f-t-30-house). James Scott "
    "(1248), 5th Legislature Senate, Navajo: Republican on the page, D in the index. (kind 3)",
    "15. Legislators in the index under another spelling, joined to no person of the page: Lisa Graham Keegan (546) "
    "is graham-lisa-40-house (House 1991-1994, her name before marriage); Andrew Phillip Martin (902) is likely "
    '"A. J. Martin" (2nd Legislature Senate, Pima); Michael F. Murphy (1527) is murphy-m-f-6-house (House 1923-1927). '
    "(kind 5, no person, rows under another spelling) Also to confirm: Jane Dee Hull's page (686) lists a 40th "
    "Legislature 6th Special Session (1993) the index's sessions table lacks (it has the 5th and the 7th).",
    "",
    "Where the library looks wrong: five pages (Gonzales 530, McCune Davis 934, Pratt 1142, Wheeler 1457, Ugenti 1559) "
    "leave out the 52nd Legislature, 2nd Regular Session the index has them in; Farnsworth's (431) and Burges's (183) "
    "district in one session against a consistent run; Paton's heading (1083, the biography spells Jonathan); "
    "Grijalva (1783).",
]


KINDS = {
    1: "Service missing in the index",
    2: "Service in the index the page doesn't list",
    3: "District, county, party, city or chamber differences",
    4: "Mid-term changes against member_changes",
    5: "Person-record problems",
    6: "Names",
}


def write(ck: Check, pages: dict[int, Z.Page], out_md: Path, out_tsv: Path, folder: str) -> None:
    F = ck.findings
    for f in F:
        f["name"] = pages[f["lid"]].name if f["lid"] in pages else ""
    by_kind = collections.defaultdict(list)
    for f in F:
        by_kind[f["kind"]].append(f)
    sub_counts = {k: collections.Counter(f["sub"] for f in v) for k, v in by_kind.items()}
    pages_with = {k: len({f["lid"] for f in v}) for k, v in by_kind.items()}
    n_svc = sum(len(p.service) for p in pages.values())
    linked = sum(1 for lid in pages if ck.links.get(lid))
    L = [
        "# The State Library's legislator pages against the index, 2026-11-25",
        "",
        f'{len(pages)} legislator pages of the State Library\'s "Arizona State Legislators: Then & Now" database, saved '
        "by the maintainer in their own browser on 2026-11-25 (one per library id; no code fetched the site), read as "
        "text by azlex_tools.people.azlibrary_page and checked against dist/azlex.sqlite by "
        "scripts/review/azlibrary_pages.py. A review report only: no index data, rosters, persons, member_changes or "
        "reviewed.py changed. The pages are the library's; facts only are taken from them, the biographies quoted "
        "a few words at a time. The machine-readable rows are in azlibrary_pages_2026-11-25.tsv.",
        "",
        'Pages already checked by a human reviewer (azlibrary_names_2026-11-25.md, "Checked by a human reviewer"): '
        + ", ".join(str(x) for x in sorted(CHECKED))
        + "; their findings are marked (checked) below.",
        "",
        "## Counts",
        "",
        f"- pages: {len(pages)}; service rows on them: {n_svc}; pages joined to at least one index person: {linked}",
        f"- findings: {len(F)}, on {len({f['lid'] for f in F})} pages",
    ]
    for k in sorted(KINDS):
        v = by_kind.get(k, [])
        L.append(f"- {k}. {KINDS[k]}: {len(v)} on {pages_with.get(k, 0)} pages")
        for sub, n in sub_counts.get(k, collections.Counter()).most_common():
            L.append(f"  - {sub}: {n}")
    L += ["", "## The most consequential", "", *TOP, ""]
    L += [
        "",
        "How the pages are joined: the person the list's name matches one to one (azlibrary.match), every person the "
        "list name is a candidate for, and every roster entry of a legislature and chamber the page lists whose name "
        'fits the page\'s (the same or a near surname, compatible given names, the same county), or a "Mrs." of the '
        "surname for a woman; a person is kept only where its rows meet the page's service. Session rows are matched "
        'by legislature, session (a bare "Regular" is the 1st regular) and chamber.',
        "",
        'Kind 1\'s subkinds: "special, borrowed roster": a special session the index has no roster of, the person on '
        "the same legislature's regular roster (the index's specials borrow the regular roster: not a gap). "
        '"no roster": a regular session the index has no roster for at all. "partial roster": the index\'s roster '
        'of the session has under nine tenths of the usual names. "row under another person": the session\'s roster '
        "has a row of the surname (or a near one) in the county, not joined to this person (a split or misreading, "
        'see kind 5). "successor without a row": a member_changes successor with no roster row (as Austin). '
        '"special, own roster" and "real gap": a roster the index has, without the legislator.',
        "",
        "Kind 3 compares the party everywhere, the district number from the 28th Legislature (1967) on, the county "
        "where the index's row has one (to 1975), and the city with the index's home. \"Which side\" is said only "
        "where the rows before and after (same chamber) agree on both sides and one side's row is the odd one.",
        "",
        f"Kind 4: member_changes is read to the {CHANGES_END}st Legislature (1993-94); a change after it is "
        '"missing, after member_changes ends", counted apart. A change on two pages (the one who left, the '
        "successor) is one finding, on the first page's id.",
        "",
    ]
    for k in sorted(KINDS):
        v = by_kind.get(k, [])
        L += [f"## {k}. {KINDS[k]}", ""]
        if not v:
            L += ["None.", ""]
            continue
        for sub, _n in sub_counts[k].most_common():
            rows = [f for f in v if f["sub"] == sub]
            L += [
                f"### {sub} ({len(rows)})",
                "",
                "| library id | name | finding | page's evidence | index rows |",
                "|---|---|---|---|---|",
            ]
            if sub in BULK:
                # one line per page: the sessions
                by_lid = collections.defaultdict(list)
                for f in rows:
                    by_lid[f["lid"]].append(f)
                rows = [
                    {
                        **fs[0],
                        "finding": f"{len(fs)}: " + ", ".join(sorted({short_slug(f.get("session_slug") or "") for f in fs})),
                        "evidence": BULK[sub],
                        "index": "",
                    }
                    for fs in by_lid.values()
                ]
                L[-4] = f"### {sub} ({len(v and [f for f in v if f['sub'] == sub])} rows on {len(rows)} pages)"
            for f in sorted(rows, key=lambda f: (f.get("session_slug") or "", f["lid"])):
                lids = f.get("lids") or [f["lid"]]
                mark = " (checked)" if set(lids) & CHECKED else ""
                ids = ", ".join(str(x) for x in lids)
                names = "; ".join(pages[x].name for x in lids if x in pages)
                L.append("| " + " | ".join(cell(x) for x in (ids + mark, names, f["finding"], f["evidence"], f["index"])) + " |")
            L.append("")
    out_md.write_text("\n".join(L).rstrip() + "\n", encoding="utf-8")
    cols = ("library_id", "kind", "session_slug", "field", "page_value", "index_value", "evidence", "subkind")
    T = ["\t".join(cols)]
    for f in sorted(F, key=lambda f: (f["kind"], f["lid"], f.get("session_slug") or "")):
        ev = f["evidence"] + (f" | {f['index']}" if f["index"] else "") + (f" | {f['side']}" if f.get("side") else "")
        vals = (
            str(f["lid"]),
            str(f["kind"]),
            f.get("session_slug") or "",
            f.get("field") or "",
            f.get("page_value") or "",
            f.get("index_value") or "",
            ev,
            f["sub"],
        )
        T.append("\t".join(re.sub(r"[\t\n]+", " ", x) for x in vals))
    out_tsv.write_text("\n".join(T) + "\n", encoding="utf-8")


BULK = {
    "special, borrowed roster": "special sessions with no roster in the index; the regular session's row is there",
    "special, the page lists no specials of the legislature": "the index's special-session rows; the page lists only "
    "the regular sessions of that legislature",
    "U.S. House service on the page": "the biography is of a member of Congress; the rows look like U.S. House terms",
}


def short_slug(slug: str) -> str:
    """'27th-legislature-3rd-special-session' as '27th 3rd sp'."""
    m = re.match(r"(\d+\w\w)-legislature-(?:(\d+\w\w)-)?(regular|special)-session$", slug)
    if not m:
        return slug
    return f"{m.group(1)} {m.group(2) or '1st'} {'sp' if m.group(3) == 'special' else 'reg'}"


def cell(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").replace("|", "/")).strip()


def read_pages(folder: Path) -> dict[int, Z.Page]:
    out = {}
    for f in sorted(folder.glob("*.html")):
        if f.stem.isdigit():
            out[int(f.stem)] = Z.parse(f.read_text(encoding="utf-8", errors="replace"))
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path, help="the saved pages, <library_id>.html")
    ap.add_argument("--db", type=Path, default=DB)
    ap.add_argument("--md", type=Path, default=REPORT)
    ap.add_argument("--tsv", type=Path, default=TSV)
    a = ap.parse_args()
    pages = read_pages(a.folder)
    con = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
    ck = Check(con, pages)
    ck.run()
    write(ck, pages, a.md, a.tsv, str(a.folder))
    c = collections.Counter(f["kind"] for f in ck.findings)
    print(f"{len(pages)} pages, {len(ck.findings)} findings: " + ", ".join(f"{k}: {c[k]}" for k in sorted(c)))


if __name__ == "__main__":
    main()
