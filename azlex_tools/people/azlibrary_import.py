"""The State Library's legislator pages (``azlex_tools.people.azlibrary_page``, saved in a browser, one file per library
id) turned into data files: an official source since 2026-11-25 (ADR 0004), ranked below the period rosters and
journals, so where they disagree the difference is recorded and nothing is overwritten.

Three outputs:

1. ``data/member_changes/azlibrary.tsv``: the mid-term changes the pages record from the 42nd Legislature (1995) on,
   where ``member_changes`` has none (the journals and Richards' History stop in 1996). One row a change, merged from
   the leaver's page and the successor's ("resigned 2/22/2010 and was replaced by Frank Antenori"; "sworn in 1/12/2012
   to replace Sen. Kyrsten Sinema who resigned"), in the columns the journals' rows use.
2. ``data/review/azlibrary_member_changes_<date>.md`` and ``.tsv``: the pages' changes up to 1994 against the existing
   rows (journals, Richards): a review list with the evidence on both sides, nothing applied.
3. ``data/special_sessions/azlibrary.tsv`` and ``data/review/azlibrary_special_sessions_<date>.md``: who sat in each
   special session by the pages, and who sat in a special but not the legislature's regular sessions, or the reverse.

Facts only: names, chambers, districts, counties, parties, dates and the journal a biography cites, no biography prose.

    uv run python -m azlex_tools.people.azlibrary_import "$AZLEX_DOWNLOADS/people" [--db dist/azlex.sqlite]
"""

from __future__ import annotations

import argparse
import collections
import csv
import datetime as dt
import difflib
import re
import sqlite3
from pathlib import Path

from azlex_tools import sessions_data
from azlex_tools.journals import member_changes as MC
from azlex_tools.people import azlibrary_page as Z

COVERAGE = 0.8  # a special session's pages list at least this share of its regular members
CHANGES_FROM = 42  # member_changes is read from the journals and Richards to 1996: the 42nd Legislature (1995) on, none
SOURCE = "State Library"
URL = "https://apps.azlibrary.gov/officials/Legislators/Person/{}"
CHANGE_COLUMNS = ("session_slug", "chamber", "county", "where", "left", "how", "left_date", "successor",
                  "appointed_date", "seated_date", "node_id", "pages", "certainty", "cite")  # fmt: skip
SPECIAL_COLUMNS = ("session_slug", "chamber", "library_id", "name", "party", "district", "county", "city",
                   "in_regular", "note")  # fmt: skip


def ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def read_pages(folder: Path) -> dict[int, Z.Page]:
    """The saved pages, ``<library_id>.html``, read as text."""
    return {
        int(f.stem): Z.parse(f.read_text(encoding="utf-8", errors="replace"))
        for f in sorted(folder.glob("*.html"))
        if f.stem.isdigit()
    }


class Slugs:
    """(legislature, regular/special, ordinal) -> the session's slug in data/sessions.yaml ("13th Legislature,
    Regular" is the 13th's only regular session, ``13th-legislature-regular-session`` where sessions.yaml has that)."""

    def __init__(self) -> None:
        self.by: dict[tuple[int, str, int], str] = {}
        for s in sessions_data.load().values():
            m = re.match(r"(?:(\d+)(?:st|nd|rd|th)\s+)?(Regular|Special)\s+Session", s.session, re.I)
            if m:
                self.by.setdefault((s.legislature, m.group(2).lower(), int(m.group(1) or 1)), s.slug)

    def __call__(self, leg: int | None, kind: str | None, n: int | None) -> str:
        if leg is None or kind is None:
            return ""
        return self.by.get((leg, kind, n or 1)) or f"{ordinal(leg)}-legislature-{ordinal(n or 1)}-{kind}-session"


def where_of(s: Z.Service) -> str:
    return f"District {s.district}" if s.district else (s.district_county or s.get("county"))


def chamber_of(s: Z.Service) -> str:
    return s.get("chamber").strip().lower()


# --- 1 and 2: the pages' changes -----------------------------------------------------------------------------------


def page_change_rows(pages: dict[int, Z.Page], slugs: Slugs) -> list[dict]:
    """Every change a page's service notes record, one side each: the page's legislator as the one who left or as
    the successor, the other named as the note names them."""
    out = []
    for lid, page in pages.items():
        for s in page.service:
            for c in Z.page_changes(s.get("notes")):
                row = {
                    "legislature": s.legislature,
                    "session_slug": slugs(s.legislature, s.session, s.number),
                    "chamber": chamber_of(s),
                    "county": s.get("county"),
                    "where": where_of(s),
                    "library_id": lid,
                    "note": s.get("notes"),
                    "how": c["how"],
                    "left": "",
                    "left_date": "",
                    "successor": "",
                    "appointed_date": "",
                    "seated_date": "",
                }
                if c["role"] == "left":
                    row.update(left=page.name, successor=c["other"], role="left")
                    if c["date_kind"] in ("left", "noted"):
                        row["left_date"] = c["date"]
                else:
                    row.update(left=c["other"], successor=page.name, role="successor", left_date=c.get("other_date", ""))
                    row["appointed_date" if c["date_kind"] == "appointed" else "seated_date"] = c["date"]
                surnames = [MC._key(n)[0] for n in (row["left"], row["successor"]) if n]
                row["cite"] = cite_for(page, surnames, c["date"] or c.get("other_date", ""), s.legislature)
                out.append(row)
    return out


def cite_for(page: Z.Page, surnames: list[str], date: str, leg: int | None) -> str:
    """The journal the biography cites beside the change, kept only where it names the change's year or legislature
    (a biography cites each of a long career's journals; the first naming the surname can be another term's)."""
    cite = Z.citation(page.paragraphs, surnames, date)
    marks = [m for m in (date[:4], f"{ordinal(leg)} Legislature" if leg else "") if m]
    return cite if any(m in cite for m in marks) else ""


def _fill(a: str, b: str) -> tuple[str, str | None]:
    """The merged value of two pages' fields and, where both give one and they differ, the other."""
    if not a or not b or a == b:
        return a or b, None
    return a, b


def merge_changes(rows: list[dict]) -> list[dict]:
    """One change from the pages of its two sides (the same legislature and chamber, the one who left or the
    successor the same person by surname and first given name), each page's own legislator's name kept over the
    other page's spelling of it. Where the two pages differ on a date, the change is ``uncertain`` and says so."""
    out: list[dict] = []
    for r in sorted(rows, key=lambda r: (r["legislature"] or 0, r["chamber"], r["library_id"])):
        hit = next(
            (
                o
                for o in out
                if o["legislature"] == r["legislature"]
                and o["chamber"] == r["chamber"]
                and (
                    (o["left"] and r["left"] and _person(o["left"], r["left"]))
                    or (o["successor"] and r["successor"] and _person(o["successor"], r["successor"]))
                )
            ),
            None,
        )
        if hit is None:
            out.append({**r, "library_ids": [r["library_id"]], "sides": {r["role"]}, "differ": [], "notes": [r["note"]]})
            continue
        hit["library_ids"].append(r["library_id"])
        hit["sides"].add(r["role"])
        hit["notes"].append(r["note"])
        # a page's own legislator's name over the other page's spelling of it
        if r["role"] == "left":
            hit["left"] = r["left"]
        if r["role"] == "successor":
            hit["successor"] = r["successor"]
            hit["session_slug"] = r["session_slug"]  # the change is recorded where the successor sat
        # a page that says only that the seat was vacated ("vacated his seat on January 28, 2010", Waring) says nothing
        # against the other page's how
        if "vacated" in (hit.get("how"), r.get("how")):
            hit["how"] = next((h for h in (hit.get("how"), r.get("how")) if h and h != "vacated"), "vacated")
            r = {**r, "how": hit["how"]}
        for k in ("left", "successor", "how", "left_date", "appointed_date", "seated_date", "cite", "county", "where"):
            v, other = _fill(hit.get(k, ""), r.get(k, ""))
            hit[k] = v
            if other and k in ("left_date", "appointed_date", "seated_date", "how"):
                hit["differ"].append(f"{k} {other} (Person/{r['library_id']})")
    return out


_HONORIFIC = re.compile(r"^(?:(?:Rev|Dr|Mrs|Mr|Hon|Rep|Sen)\.\s*|(?:Sister|Representative|Senator)\s+)+")
_SUFFIX = re.compile(r"(?:,?\s+(?:M\.\s?D\.|Ph\.\s?D\.|Jr\.?|Sr\.?|II|III|IV)|,\s*[A-Z]{2,4})+\s*$")  # ", CSJ"


def plain(name: str) -> str:
    """A name for comparing: titles, degrees and generations off, a nickname in quotes or parentheses off, "Dunn,
    Clare" turned round ("Dr. Charles William Sechrist, M.D." -> "Charles William Sechrist")."""
    n = re.sub(r"[\"“][^\"“”]*[\"”]|\([^)]*\)", " ", name)
    n = re.sub(r"\b[A-Z][a-z]+/([A-Z][a-z]+)\b", r"\1", n)  # "Francois/Francis": the second
    n = re.sub(r"\b([A-Z])\.(?=[A-Z]\b)", r"\1. ", n)  # "K.W. Lines": the initials apart
    n = _SUFFIX.sub("", _HONORIFIC.sub("", n.strip()))
    if m := re.fullmatch(r"\s*([A-Z][A-Za-z'’-]+),\s*(.+)", n):
        n = f"{m.group(2)} {m.group(1)}"
    return re.sub(r"\s+", " ", n).strip(" ,")


def _sur(name: str) -> str:
    return MC._key(plain(name))[0]


def _person(a: str, b: str) -> bool:
    return _sur(a) == _sur(b) and MC.given_agree(plain(a), plain(b))


def _same_surname(a: str, b: str) -> bool:
    return bool(a and b) and _sur(a) == _sur(b)


def _near_surname(a: str, b: str) -> bool:
    """One surname as two sources spell it ("Maloney" / "Malony", "Caine" / "Cain", "Pomeroy" / "Poms")."""
    x, y = _sur(a), _sur(b)
    return bool(x and y) and (x[:3] == y[:3] or difflib.SequenceMatcher(None, x, y).ratio() >= 0.75)


_SHORT = {"wm": "william", "chas": "charles", "geo": "george", "jas": "james", "thos": "thomas", "jno": "john"}


def _nicknames(name: str) -> set[str]:
    return {MC.fold_name(x) for x in re.findall(r"[\"“]([^\"“”]+)[\"”]", name)}


def _given_same(x: str, y: str, nick: set[str]) -> bool:
    """One given name as two sources write it: the same, a short form ("Wm."), one the start of the other ("Fred" /
    "Frederick", "Ray" / "Raymond"), the page's own nickname ("Larry" for Lawrence), or a letter apart ("Philip" /
    "Phillip")."""
    x, y = _SHORT.get(x, x), _SHORT.get(y, y)
    return (
        x == y
        or x.startswith(y)
        or y.startswith(x)
        or x in nick
        or y in nick
        or (len(x) > 4 and len(y) > 4 and difflib.SequenceMatcher(None, x, y).ratio() >= 0.85)
    )


def _given_conflict(a: str, b: str) -> bool:
    """Whether two names of one surname spell their first given name out differently ("Robert I. Gleason" / "Roger
    Irving Gleason"), both spelling it out (``_given_same`` aside)."""
    ga, gb = plain(a).split()[:-1], plain(b).split()[:-1]
    if not ga or not gb:
        return False
    x, y = MC.fold_name(ga[0]), MC.fold_name(gb[0])
    return len(x) > 1 and len(y) > 1 and not _given_same(x, y, _nicknames(a) | _nicknames(b))


def _fuller_form(a: str, b: str) -> bool:
    """Whether one name is the other with more of it given ("Mary Elizabeth Kelley" / "Elizabeth Kelley", "Edward
    Lewis Irvine" / "Lewis Irvine", "W. G. Rosenbaum" / "William George Rosenbaum"): the same surname, and the shorter
    name's given names each standing in the longer's, by name or initial."""
    pa, pb = plain(a).split(), plain(b).split()
    if not pa or not pb or _sur(a) != _sur(b):
        return False
    short, long_ = sorted((pa[:-1], pb[:-1]), key=len)
    folded = [MC.fold_name(x) for x in long_]
    return all(
        any(f == MC.fold_name(g) or (len(MC.fold_name(g)) == 1 and f[:1] == MC.fold_name(g)) for f in folded) for g in short
    )


def change_record(c: dict) -> dict:
    """A merged change as a row of ``data/member_changes/azlibrary.tsv``."""
    ids = sorted(set(c["library_ids"]))
    certainty = "both pages" if c["sides"] == {"left", "successor"} else "one page"
    if c["differ"]:
        certainty = "uncertain: the pages differ: " + "; ".join(c["differ"])
    return {
        "session_slug": c["session_slug"],
        "chamber": c["chamber"],
        "county": c["county"],
        "where": c["where"],
        "left": c["left"],
        "how": c["how"] if c["how"] in ("resigned", "died", "expelled") else "",
        "left_date": c["left_date"] if re.fullmatch(r"\d{4}-\d\d-\d\d", c["left_date"]) else "",
        "successor": c["successor"],
        "appointed_date": c["appointed_date"],
        "seated_date": c["seated_date"],
        "node_id": "; ".join(f"Person/{i}" for i in ids),
        "pages": "",
        "certainty": certainty,
        "cite": c["cite"],
    }


CHANGES_HEADER = """\
# Mid-term member changes from the 42nd Legislature (1995) on, read from the State Library's legislator pages ("Arizona
# State Legislators: Then & Now", apps.azlibrary.gov/officials), saved by a human reviewer's browser 2026-11-25 (no code
# fetched the site), by azlex_tools.people.azlibrary_import: facts only. An official source since 2026-11-25 (ADR 0004),
# ranked below the journals and rosters (member_changes.combine: journal, Richards, then this file).
# Columns as journals.tsv, plus cite: session_slug = the session the change is recorded in (the successor's, else the
# leave's). where = "District N" (or the county). left, successor = as the pages print them (each page's own name for
# its legislator). how = resigned, died or expelled (blank: the page does not say). left_date, appointed_date,
# seated_date (sworn in, took the oath, seated) as the pages give them, made dates. node_id = the library's pages,
# "Person/<id>" (URL https://apps.azlibrary.gov/officials/Legislators/Person/<id>); pages blank. certainty = "both
# pages" (the leaver's and the successor's pages record it), "one page", or "uncertain: " and why. cite = the journal
# a page's biography cites beside the change, as it prints it.
"""


def write_tsv(rows: list[dict], columns: tuple[str, ...], path: Path, header: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        f.write(header)
        w = csv.DictWriter(f, columns, delimiter="\t", lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: str(r.get(k, "") or "").replace("\t", " ").replace("\n", " ") for k in columns})


# --- 2: the review list ----------------------------------------------------------------------------------------------


def existing_changes(folder: Path = MC.SOURCES_DIR) -> list[dict]:
    """member_changes as the index builds it (``combine`` of the period sources), this importer's own file left out."""
    return MC.combine([r for r in MC.load(folder) if r["source"] != "azlibrary"])


def _leg(slug: str) -> int | None:
    m = re.match(r"(\d+)", slug)
    return int(m.group(1)) if m else None


def _mrs(name: str) -> bool:
    return bool(re.match(r"\s*Mrs\.?\s", name))


def review(page_changes: list[dict], existing: list[dict]) -> list[dict]:
    """Each page change before the 42nd Legislature against the existing rows of its legislature: what differs, with
    the page's note and the existing row's sources. Kinds: missing, widow mix-up, left differs, successor differs,
    name, left_date, appointed_date, seated_date (each "missing" where the existing row has none, "differs" where it has
    another), chamber."""
    out = []
    for c in page_changes:
        if (c["legislature"] or 0) >= CHANGES_FROM:
            continue
        same_leg = [e for e in existing if _leg(e["session_slug"]) == c["legislature"]]
        hits = [e for e in same_leg if _same_surname(c["left"], e["left"]) or _same_surname(c["successor"], e["successor"])]
        if not hits:  # a surname spelled another way on one side
            hits = [e for e in same_leg if _near_surname(c["left"], e["left"]) and _near_surname(c["successor"], e["successor"])]
        here = [e for e in hits if e["chamber"] == c["chamber"]]
        if not hits:
            # a change under the legislature before or after (a seat filled between legislatures)
            near = [
                e
                for e in existing
                if abs((_leg(e["session_slug"]) or 0) - (c["legislature"] or 0)) == 1
                and (_same_surname(c["left"], e["left"]) or _same_surname(c["successor"], e["successor"]))
            ]
            out.append(_finding(c, near[0] if near else None, "missing" if not near else "under another legislature"))
            continue
        e = here[0] if here else hits[0]
        if not here:
            out.append(_finding(c, e, "chamber", f"page {c['chamber']}, existing {e['chamber']}"))
        widow = c["left"] and e["left"] and _mrs(e["left"]) and not _mrs(c["left"]) and _same_surname(c["left"], c["successor"])
        if widow:
            out.append(
                _finding(
                    c, e, "widow mix-up", f"existing left {e['left']!r}; the page: {c['left']} left, {c['successor']} succeeded"
                )
            )
        for side in ("left", "successor"):
            a, b = c[side], e[side]
            if a and not b:
                out.append(_finding(c, e, f"{side} missing", f"page {a!r}"))
            elif not a or not b or _mrs(a) or _mrs(b) or _fuller_form(a, b):
                continue
            elif "/" in a and _sur(b) in a.lower():  # the page gives both spellings ("Thomas Malony/Maloney")
                continue
            elif _same_surname(a, b) and _given_conflict(a, b):
                out.append(_finding(c, e, "name", f"{side}: page {a!r}, existing {b!r}"))
            elif _near_surname(a, b) and not _same_surname(a, b):
                out.append(_finding(c, e, "name", f"{side}: page {a!r}, existing {b!r}"))
            elif not _same_surname(a, b):
                out.append(_finding(c, e, f"{side} differs", f"page {a!r}, existing {b!r}"))
        for k in ("left_date", "appointed_date", "seated_date"):
            a, b = c[k], e.get(k) or ""
            if a and not b:
                out.append(_finding(c, e, f"{k} missing", f"page {a}"))
            elif a and b and a[: len(b)] != b[: len(a)]:
                out.append(_finding(c, e, f"{k} differs", f"page {a}, existing {b}"))
    return out


def _finding(c: dict, e: dict | None, kind: str, detail: str = "") -> dict:
    return {
        "kind": kind,
        "legislature": c["legislature"],
        "session_slug": c["session_slug"],
        "chamber": c["chamber"],
        "left": c["left"],
        "successor": c["successor"],
        "detail": detail,
        "library_ids": "; ".join(f"Person/{i}" for i in sorted(set(c["library_ids"]))),
        "page_note": " | ".join(dict.fromkeys(c["notes"])),
        "cite": c["cite"],
        "existing": "" if e is None else (
            f"{e['session_slug']} {e['chamber']}: {e['left'] or '-'} -> {e['successor'] or '-'}; left {e['left_date'] or '-'}, "
            f"seated {e['seated_date'] or '-'}; " + "; ".join(f"{s} {n} p. {p}" for s, n, p in e["refs"])
        ),
    }  # fmt: skip


REVIEW_COLUMNS = ("kind", "legislature", "session_slug", "chamber", "left", "successor", "detail", "library_ids",
                  "page_note", "cite", "existing")  # fmt: skip


# --- 3: special sessions -----------------------------------------------------------------------------------------------


def special_rosters(pages: dict[int, Z.Page], slugs: Slugs) -> tuple[list[dict], dict[str, dict]]:
    """Who sat in each special session by the pages, each row marked whether the page also lists a regular session of
    that legislature in the same chamber; and per special session, the regular sessions' members its pages leave out
    (by the pages that list the legislature's regular sessions but not this special)."""
    regular: dict[tuple[int, str], set[int]] = collections.defaultdict(set)
    specials: dict[str, list[tuple[int, Z.Service]]] = collections.defaultdict(list)
    leg_of: dict[str, int] = {}
    for lid, page in pages.items():
        for s in page.service:
            if s.legislature is None:
                continue
            if s.session == "regular":
                regular[(s.legislature, chamber_of(s))].add(lid)
            elif s.session == "special":
                slug = slugs(s.legislature, "special", s.number)
                specials[slug].append((lid, s))
                leg_of[slug] = s.legislature
    rows, summary = [], {}
    for slug, sat in sorted(specials.items(), key=lambda kv: (leg_of[kv[0]], kv[0])):
        leg = leg_of[slug]
        by_ch: dict[str, set[int]] = collections.defaultdict(set)
        for lid, s in sat:
            ch = chamber_of(s)
            by_ch[ch].add(lid)
            in_reg = lid in regular[(leg, ch)]
            rows.append(
                {
                    "session_slug": slug,
                    "chamber": ch,
                    "library_id": lid,
                    "name": pages[lid].name,
                    "party": s.party_code or s.get("party"),
                    "district": s.district or "",
                    "county": s.get("county"),
                    "city": s.get("city"),
                    "in_regular": "yes" if in_reg else "no",
                    "note": "" if in_reg else _why_not_regular(pages[lid], leg),
                }
            )
        special_only = sorted((ch, lid) for ch, v in by_ch.items() for lid in v if lid not in regular[(leg, ch)])
        reg = sum(len(regular[(leg, ch)]) for ch in ("house", "senate"))
        summary[slug] = {
            "legislature": leg,
            "sat": {ch: len(v) for ch, v in by_ch.items()},
            "coverage": sum(len(v) for v in by_ch.values()) / reg if reg else 0.0,
            "special_only": special_only,
            "unexplained": [
                (ch, lid)
                for ch, lid in special_only
                if not any(Z.page_changes(x.get("notes")) for x in pages[lid].service if x.legislature == leg)
            ],
            "regular_only": sorted(
                (ch, lid) for ch in ("house", "senate") for lid in regular[(leg, ch)] if lid not in by_ch.get(ch, set())
            ),
        }
    return rows, summary


def _why_not_regular(page: Z.Page, leg: int) -> str:
    """Why a page lists a special session but no regular one of the legislature: a change it records, or its other
    chamber's regular session."""
    notes = [s.get("notes") for s in page.service if s.legislature == leg and s.get("notes")]
    other = sorted({chamber_of(s) for s in page.service if s.legislature == leg and s.session == "regular"})
    bits = []
    if other:
        bits.append("regular session in the " + ", ".join(other))
    if notes:
        bits.append("note: " + "; ".join(dict.fromkeys(notes))[:160])
    return "; ".join(bits)


SPECIAL_HEADER = """\
# Special-session members by the State Library's legislator pages (saved 2026-11-25; ADR 0004), written by
# azlex_tools.people.azlibrary_import: one row a page's service row in a special session. in_regular = "yes" where the
# same page lists a regular session of that legislature in the same chamber; "no" marks a member who sat in the special
# session but not in that legislature's regular sessions by the page (note: the page's other chamber, or its change
# note). The index lends each special session its legislature's regular roster (get_legislature): this file is the
# evidence for giving special sessions their own, not yet used by the index. Party D/R/I/L as the page gives it.
"""


# --- the reports -------------------------------------------------------------------------------------------------------


def index_specials(db: Path | None) -> dict[str, int]:
    """slug -> how many roster rows the index holds for a special session itself (0: it lends the regular roster)."""
    if db is None or not db.exists():
        return {}
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    out = dict(con.execute("SELECT session_slug, COUNT(*) FROM members WHERE session_slug LIKE '%special%' GROUP BY 1"))
    con.close()
    return out


def review_md(findings: list[dict], date: str) -> str:
    kinds = collections.Counter(f["kind"] for f in findings)
    lines = [
        f"# The State Library's pages against member_changes (to 1994): a review list, {date}",
        "",
        "Written by `azlex_tools.people.azlibrary_import` from the State Library's legislator pages (saved 2026-11-25) "
        "and `data/member_changes` (the journals and Richards' History, combined as the index combines them). Nothing "
        "is applied: the period sources rank first (ADR 0004), so each line is a proposal for a reviewer, with the "
        "page's note and the existing row's sources. The machine-readable rows are in the .tsv beside this file.",
        "",
        f"{len(findings)} findings: " + ", ".join(f"{k} {n}" for k, n in kinds.most_common()) + ".",
        "",
    ]
    order = ["widow mix-up", "left differs", "successor differs", "name", "missing", "under another legislature",
             "chamber", "left missing", "successor missing", "left_date differs", "seated_date differs",
             "appointed_date differs", "left_date missing", "seated_date missing", "appointed_date missing"]  # fmt: skip
    for k in sorted(kinds, key=lambda k: order.index(k) if k in order else 99):
        lines += [f"## {k} ({kinds[k]})", "", "| legislature | chamber | left -> successor | detail | page | existing |",
                  "|---|---|---|---|---|---|"]  # fmt: skip
        for f in sorted((f for f in findings if f["kind"] == k), key=lambda f: (f["legislature"] or 0, f["left"])):
            page = f"{f['library_ids']}: {f['page_note']}" + (f" ({f['cite']})" if f["cite"] else "")
            lines.append(
                f"| {f['session_slug']} | {f['chamber']} | {f['left'] or '-'} -> {f['successor'] or '-'} | {f['detail']} | "
                f"{_cell(page)} | {_cell(f['existing'])} |"
            )
        lines.append("")
    return "\n".join(lines)


def _cell(s: str) -> str:
    return s.replace("|", "/").replace("\n", " ")


def specials_md(summary: dict[str, dict], index: dict[str, int], pages: dict[int, Z.Page], date: str) -> str:
    """The special sessions table: the pages' members per chamber, the pages' coverage (the special's members over the
    legislature's regular members, by the pages), the index's own roster rows, the special-only members (with a
    change note on their page, or none), and the regular members whose pages leave the special out where coverage
    is full enough to read anything into it."""
    full = [k for k, s in summary.items() if s["coverage"] >= COVERAGE]
    lines = [
        f"# Special sessions by the State Library's pages, {date}",
        "",
        "Written by `azlex_tools.people.azlibrary_import`; the rows are in `data/special_sessions/azlibrary.tsv`. For "
        "each special session a page lists: the members the pages seat in each chamber; coverage, the special's "
        "members over the legislature's regular members by the pages (the pages list special sessions for nearly "
        "every member to the 19th Legislature, 1949-50, and for a handful after); the roster rows the index holds for "
        "the session itself (0: it lends the regular session's roster); the members who sat in the special and in no "
        "regular session of the legislature in that chamber, split by whether their page records a seat change; and, "
        f"where coverage is at least {COVERAGE:.0%}, the regular members whose pages leave the special out.",
        "",
        f"{len(summary)} special sessions on the pages; {len(full)} with coverage of at least {COVERAGE:.0%}. Special-only "
        f"members: {sum(len(s['special_only']) for s in summary.values())} rows "
        f"({sum(len(s['unexplained']) for s in summary.values())} with no change note on the page).",
        "",
        "| session | house | senate | coverage | index rows | special only: change on the page | no change note | regular only |",
        "|---|---:|---:|---:|---:|---|---|---|",
    ]
    for slug, s in summary.items():
        explained = [x for x in s["special_only"] if x not in s["unexplained"]]
        ro = _names(s["regular_only"], pages) if s["coverage"] >= COVERAGE else f"({len(s['regular_only'])}; pages sparse)"
        lines.append(
            f"| {slug} | {s['sat'].get('house', 0)} | {s['sat'].get('senate', 0)} | {s['coverage']:.0%} | "
            f"{index.get(slug, 0)} | {_names(explained, pages)} | {_names(s['unexplained'], pages)} | {ro} |"
        )
    return "\n".join(lines) + "\n"


def _names(xs: list, pages: dict[int, Z.Page]) -> str:
    return _cell(", ".join(f"{pages[i].name} ({ch[0].upper()}, {i})" for ch, i in xs)) or "-"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("folder", type=Path, help="the saved pages, <library_id>.html")
    ap.add_argument("--db", type=Path, default=Path("dist/azlex.sqlite"), help="read only: the special sessions' rosters")
    ap.add_argument("--date", default=dt.date.today().isoformat())
    args = ap.parse_args(argv)
    pages = read_pages(args.folder)
    slugs = Slugs()
    merged = merge_changes(page_change_rows(pages, slugs))
    later = [change_record(c) for c in merged if (c["legislature"] or 0) >= CHANGES_FROM]
    write_tsv(later, CHANGE_COLUMNS, MC.SOURCES_DIR / "azlibrary.tsv", CHANGES_HEADER)
    findings = review(merged, existing_changes())
    stem = Path(f"data/review/azlibrary_member_changes_{args.date}")
    write_tsv(findings, REVIEW_COLUMNS, stem.with_suffix(".tsv"))
    stem.with_suffix(".md").write_text(review_md(findings, args.date), encoding="utf-8")
    rows, summary = special_rosters(pages, slugs)
    write_tsv(rows, SPECIAL_COLUMNS, Path("data/special_sessions/azlibrary.tsv"), SPECIAL_HEADER)
    Path(f"data/review/azlibrary_special_sessions_{args.date}.md").write_text(
        specials_md(summary, index_specials(args.db), pages, args.date), encoding="utf-8"
    )
    print(f"pages {len(pages)}; changes from the 42nd Legislature {len(later)}; review findings {len(findings)}; "
          f"special-session rows {len(rows)} in {len(summary)} sessions")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
