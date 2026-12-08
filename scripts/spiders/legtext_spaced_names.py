"""Amendments the Wayback Machine never archived because their names hold spaces, asked of www.azleg.gov itself.

azleg.gov names a committee's amendment after the committee ("H.2218NATURAL RESOURCES ENERGY  WATER.DOCX.htm", the
double space a dropped "&") and a member's draft after the member ("H.2411COOK SE.pdf"). The crawlers that fed the
Wayback Machine cut such a link at its first space, so the CDX listings
(``data/research/legtext/cdx/<NN>leg.txt``) hold a stub ("…/56leg/1R/adopted/H.1068MILITARY") that answered 404, and
the file itself was often never captured.

Two steps:

1. ``python scripts/spiders/legtext_spaced_names.py`` (no network) lists every stub of 53leg-58leg and writes
   ``data/research/legtext/spaced_candidates.tsv``: for each stub the file is already held, or up to two ranked
   full names built from the session's own evidence, or "unguessable". Evidence, best first: an exact address the
   validator collected from apps.azleg.gov (``data/research/legtext_live/urls_<NN>leg_<S>.txt``, one address a line,
   spaces kept); a name of the same bill held in another folder, the index or the CDX; the House or Senate committee
   whose code starts with the stub's word (``bill_amendments.committee`` in ``dist/azlex.sqlite`` and the session's
   captured names), joined as that session joins (53leg "AND", 54leg on a double space), with that folder's
   extensions in the order it uses them. A member's surname with an unknown tail ("H.1101COOK") gets three
   ``se-guess`` rows instead: "<stub> SE.DOCX.htm", "<stub> SE.pdf", "<stub>.DOCX.htm" (a floor amendment's,
   "S.2113FLOORBROPHY", stays unguessable).
   Spaced addresses in the validator's lists that no stub names are added too (``validator_only``), and the
   ".DOCX.htm" twin of each 2017-24 amendment held only as a PDF (``twin``; its page title says "Strike Everything"
   where the PDF does not; never a House floor amendment's or a "_Merged" PDF's, posted as PDF alone). And the
   committee amendments of 2017-2026 the session's evidence says were adopted but no file of which is held
   (``missing-committee``): the committee's proposed draft is held, or the committee minutes say "DPA" carried, and
   no minutes say DP alone. Never captured by the Wayback Machine in any form, they are missing from the CDX
   listings the bill-texts crawl was built from (2024 SB1162's ``H.1162COMMERCE.DOCX.htm``, round 91).

2. ``uv run scrapy runspider scripts/spiders/legtext_spaced_names.py`` reads the TSV and asks azleg.gov for each
   stub's first candidate, its second only when the first is not the file, one request every 120 s (robots.txt's
   Crawl-delay), robots.txt obeyed, the project's User-Agent. A name is sent URL-encoded
   (``%20`` for a space). A hit is a 200 at the address asked (no redirect) whose body is the PDF or HTML its name
   says. It is saved as ``files/<NN>leg_<S>/<folder>/<name>`` under the original name and recorded in
   ``legtext.jsonl`` the way the other live fetches are (``source`` "azleg.gov"), so the amendments reader takes it;
   every request, hit or not, goes to ``spaced_names.jsonl`` (url, status, sha256). A run resumes: a stub with a hit,
   or whose candidates were all answered, is not asked again. ``-a confidence=exact,high`` limits the run to those
   rows; the ``se-guess``, ``twin`` and ``missing-committee`` rows are asked only when named (``-a confidence=twin``;
   a missing committee file's formats are one group, the second asked only when the first is not the file); ``-a limit=20``
   stops after that many requests, taken in turn from each session and folder (a pilot); ``-a tsv=...`` reads another
   list. A twin is skipped once its HTML is held (its PDF always is); the amendments reader joins the two
   (``merge_twins``).

    uv run python scripts/spiders/legtext_spaced_names.py --root data/research/legtext \
        --live data/research/legtext_live --db dist/azlex.sqlite
    uv run scrapy runspider scripts/spiders/legtext_spaced_names.py    # no -o: it writes its own logs
"""

from __future__ import annotations

import argparse
import collections
import csv
import datetime as dt
import difflib
import hashlib
import json
import re
import sqlite3
from pathlib import Path
from urllib.parse import quote, unquote

import scrapy
from scrapy import Request
from scrapy.exceptions import CloseSpider

from azlex_tools.safepath import inside

ROOT = Path("data/research/legtext")
LIVE = Path("data/research/legtext_live")
DB = Path("dist/azlex.sqlite")
TSV = ROOT / "spaced_candidates.tsv"
LEGS = range(53, 59)
FOLDERS = ("adopted", "proposed")
BASE = "https://www.azleg.gov/legtext"
COLUMNS = ("session", "folder", "bill", "stub", "stub_url", "kind", "status", "confidence", "rank", "name", "url",
           "evidence")  # fmt: skip

_URL = re.compile(r"^https?://(?:www\.)?azleg\.gov(?::80)?/+legtext/(\d+)leg/(\d+[RS])/(adopted|proposed)/([^?#]+)$", re.I)
_BILL = re.compile(r"^([HS])\.((?:[HS](?:CR|JR|CM|M|R))?\d{3,4})(.*)$", re.I)
_EXTS = re.compile(r"(\.(?:docx?\.)?html?|\.pdf|\.txt)$", re.I)
_ORDINAL = re.compile(r"^(\d+)\w\w-legislature-(\d+)\w\w-(regular|special)-session$")


# -- step 1: the stubs and their candidates ------------------------------------------------------------------------


def split_name(name: str) -> tuple[str, str, str] | None:
    """("H.", "2218", "NATURAL RESOURCES ENERGY  WATER.DOCX.htm") for a file name, None when it names no bill."""
    m = _BILL.match(name)
    return (m[1].upper() + ".", m[2].upper(), m[3]) if m else None


def stem_ext(name: str) -> tuple[str, str]:
    m = _EXTS.search(name)
    return (name[: m.start()], m[1]) if m else (name, "")


def classify(name: str) -> tuple[str, str, str]:
    """(kind, bill, tail) of a cut-off name. ``space_cut``: a bill and a word of letters, the name cut at a space
    after it; ``no_tail``: a bill number alone; ``other_cut``: cut elsewhere (an underscore, a query, a short
    number)."""
    s = split_name(name.rstrip())
    if not s:
        return "other_cut", "", ""
    prefix, num, tail = s
    bill = prefix + num
    if not tail:
        return ("no_tail" if len(re.sub(r"\D", "", num)) == 4 else "other_cut"), bill, ""
    if re.fullmatch(r"[A-Za-z]+", tail):
        return "space_cut", bill, tail
    return "other_cut", bill, tail


def cdx_stubs(cdx_dir: Path, legs=LEGS) -> tuple[dict, dict]:
    """The cut-off names of the listings, one per (session, folder, name) ignoring case, and every full name the
    listings captured with a 200 (key (session, folder) -> names). A stub's case is kept as first listed upper-case
    over lower (``H.1068MILITARY`` over ``h.1068military``)."""
    stubs: dict[tuple, dict] = {}
    captured: dict[tuple, set] = collections.defaultdict(set)
    for leg in legs:
        for listing in (cdx_dir / f"{leg}leg.txt", cdx_dir / f"new20261115_{leg}leg.txt"):
            if not listing.exists():
                continue
            for line in listing.read_text(errors="replace").splitlines():
                f = line.split()
                if len(f) < 4 or not (m := _URL.match(f[1])):
                    continue
                session, folder, name = f"{m[1]}leg_{m[2].upper()}", m[3].lower(), unquote(m[4])
                if _EXTS.search(name):
                    if f[3] == "200":
                        captured[(session, folder)].add(name)
                    continue
                name = name.rstrip()
                key = (session, folder, name.upper())
                kind, bill, tail = classify(name)
                old = stubs.get(key)
                if old is None or (name[:1].isupper() and not old["stub"][:1].isupper()):
                    stubs[key] = {"session": session, "folder": folder, "stub": name, "stub_url": f[1], "kind": kind,
                                  "bill": bill, "tail": tail, "statuses": set()}  # fmt: skip
                stubs[key]["statuses"].add(f[3])
    return stubs, captured


def validator_names(live_dir: Path, legs=LEGS) -> dict[tuple, set]:
    """The amendment addresses the validator read on apps.azleg.gov, one a line (a name may hold spaces)."""
    out: dict[tuple, set] = collections.defaultdict(set)
    for leg in legs:
        for f in sorted(live_dir.glob(f"urls_{leg}leg_*.txt")):
            for line in f.read_text(errors="replace").splitlines():
                if (m := _URL.match(line.strip())) and _EXTS.search(m[4]):
                    out[(f"{m[1]}leg_{m[2].upper()}", m[3].lower())].add(unquote(m[4]))
    return out


def held_names(root: Path) -> dict[tuple, set]:
    """Names on disk under ``files/`` and recorded in ``legtext.jsonl``: (session, folder) -> names."""
    out: dict[tuple, set] = collections.defaultdict(set)
    for d in root.glob("files/*/*"):
        if d.is_dir() and d.name in FOLDERS:
            out[(d.parent.name, d.name)].update(p.name for p in d.iterdir())
    log = root / "legtext.jsonl"
    if log.exists():
        for line in log.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                if r.get("folder") in FOLDERS and r.get("session_folder") and r.get("file"):
                    out[(r["session_folder"], r["folder"])].add(Path(r["file"]).name)
    return out


def session_key(slug: str) -> str | None:
    m = _ORDINAL.match(slug)
    return f"{m[1]}leg_{m[2]}{'R' if m[3] == 'regular' else 'S'}" if m else None


def index_rows(db: Path) -> tuple[dict, dict, dict]:
    """From ``bill_amendments``: committee codes a session's chamber used (session, "H." or "S.") -> Counter; the
    codes each bill had, (session, bill) -> set; the files the index names, (session, folder) -> names."""
    codes: dict[tuple, collections.Counter] = collections.defaultdict(collections.Counter)
    by_bill: dict[tuple, set] = collections.defaultdict(set)
    files: dict[tuple, set] = collections.defaultdict(set)
    if not db.exists():
        return codes, by_bill, files
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        q = "select session_slug, chamber, committee, committee_name, file, status from bill_amendments where year >= 2017"
        for slug, chamber, committee, committee_name, file, status in con.execute(q):
            session = session_key(slug)
            if not session:
                continue
            if file:
                files[(session, status)].add(file)
                if s := split_name(file):
                    by_bill[(session, s[0] + s[1])].add(stem_ext(s[2])[0].upper())
            prefix = {"house": "H.", "senate": "S."}.get(chamber or "")
            # a committee has a name in the index; a member's draft ("DE LOS SANTOS", "FARNSWORTH E0903") has none
            if prefix and committee and committee_name and committee != "CONFERENCE COMMITTEE":
                codes[(session, prefix)][file_code(committee)] += 1
    finally:
        con.close()
    return codes, by_bill, files


def file_code(name: str) -> str:
    """A committee's name as its file names spell it: upper case, commas dropped, "&" dropped (its spaces kept)."""
    return name.upper().replace(",", "").replace("&", "")


def ext_order(names: set[str]) -> list[str]:
    """A folder's extensions by their share among its names that hold a space (committee and member files)."""
    c: collections.Counter = collections.Counter()
    for n in names:
        s = split_name(n)
        if s and " " in s[2]:
            stem, ext = stem_ext(s[2])
            if ext:
                c[ext] += 1
    order = [e for e, _ in c.most_common()] or [".DOCX.htm", ".pdf"]
    seen, out = set(), []
    for e in order:
        if e.lower() not in seen:
            seen.add(e.lower())
            out.append(e)
    return out


def build(root: Path = ROOT, live: Path = LIVE, db: Path = DB, legs=LEGS) -> list[dict]:
    """The TSV's rows: every stub of the listings (and every spaced validator address no stub names)."""
    stubs, captured = cdx_stubs(root / "cdx", legs)
    listed = validator_names(live, legs)
    held = held_names(root)
    codes, by_bill, indexed = index_rows(db)
    rows: list[dict] = []
    stub_bills: set[tuple] = set()

    def pool(session, folder):
        return held[(session, folder)] | captured[(session, folder)] | listed[(session, folder)] | indexed[(session, folder)]

    for key in sorted(stubs, key=lambda k: (k[0], k[1], k[2])):
        s = stubs[key]
        session, folder, stub, bill, tail = s["session"], s["folder"], s["stub"], s["bill"], s["tail"]
        base = {"session": session, "folder": folder, "bill": bill, "stub": stub, "stub_url": s["stub_url"],
                "kind": s["kind"], "status": "", "confidence": "", "rank": "", "name": "", "url": "", "evidence": ""}  # fmt: skip
        if s["kind"] != "space_cut":
            rows.append({**base, "status": "not_space_cut"})
            continue
        head = (bill + tail).upper()  # "H.1068MILITARY"; the full name goes on past a space
        leg = session.split("_")[0]

        def same_bill(names):
            return sorted({n for n in names if n.upper().startswith(head + " ") and _EXTS.search(n)})

        # held already, in this folder (any format)
        have = same_bill(held[(session, folder)])
        if have:
            stems = {stem_ext(n)[0].upper() for n in have}
            stub_bills.update((session, folder, st) for st in stems)
            rows.append({**base, "status": "held", "confidence": "exact", "name": have[0],
                         "evidence": "held: " + "; ".join(have)})  # fmt: skip
            continue
        cands: list[tuple[str, str, str]] = []  # (name, confidence, evidence)
        # a lower-case stub is a lower-cased link: the names are built in capitals, as the validator's own addresses are
        exts = ext_order(held[(session, folder)] | listed[(session, folder)])
        # 1. the validator's own address for this stub
        for n in same_bill(listed[(session, folder)]):
            cands.append((n, "exact", "validator list"))
        # 2. a name of the same bill the Wayback Machine captured (not downloaded) or the index names
        if not cands:
            wb = same_bill(captured[(session, folder)])
            if wb:  # the Wayback Machine has it: a Wayback fetch, not one of azleg.gov
                rows.append({**base, "status": "wayback_capture", "confidence": "exact", "name": wb[0],
                             "evidence": "captured, not downloaded: " + "; ".join(wb)})  # fmt: skip
                continue
        if not cands:
            other = [f for f in FOLDERS if f != folder]
            known = same_bill(indexed[(session, folder)] | set().union(*(pool(session, o) for o in other)))
            stems = list(dict.fromkeys(stem_ext(n)[0].upper() for n in known))
            for st in stems[:2]:
                for e in exts[: 2 if len(stems) == 1 else 1]:
                    cands.append(
                        (st + e, "high" if len(stems) == 1 else "medium", "the bill's name in the other folder or the index")
                    )
        # 3. the committee whose code starts with the word
        if not cands and not tail.upper().startswith("FLOOR"):
            prefix = bill[:2]
            counts: collections.Counter = collections.Counter()
            for sess_key in [k for k in codes if k[0].split("_")[0] == leg and k[1] == prefix]:
                for code, n in codes[sess_key].items():
                    counts[code] += n * (3 if sess_key[0] == session else 1)
            for n in held[(session, "adopted")] | listed[(session, "adopted")] | captured[(session, "adopted")]:
                sp = split_name(n)
                if sp and sp[0] == prefix and (c := stem_ext(sp[2])[0].upper()) in counts:
                    counts[c] += 1  # how often this session's files use the code
            fits = [c for c in counts if " " in c.strip() and c.split(" ")[0] == tail.upper() and len(c) > len(tail)]
            mine = {c for c in by_bill.get((session, bill), set()) if c in fits}
            fits.sort(key=lambda c: (c not in mine, -counts[c], c))
            if fits:
                sure = len(fits) == 1 or len(mine) == 1
                conf = "high" if sure else "medium"
                why = "the bill's committee in the index" if mine else ("the session's only committee" if sure else "a committee")
                why += f" starting {tail.upper()!r}"
                picks = fits[:1] if sure else fits[:2]
                amp = picks[0].replace("  ", " & ")
                if len(picks) == 1 and amp != picks[0] and amp in " ".join(pool(session, "adopted")).upper():
                    # the session also spells it with the "&" (54leg: "H.2042WAYS & MEANS.DOCX.htm"): that second
                    for code in (picks[0], amp):
                        cands.append((bill + code + exts[0], conf, why))
                    picks = []
                for code in picks:
                    st = bill + code
                    for e in exts[: 2 if len(picks) == 1 else 1]:
                        cands.append((st + e, conf, why))
        if not cands:
            why = (
                "member's name, tail unknown" if folder == "proposed" or tail.upper().startswith("FLOOR") else "no committee fits"
            )
            names = " ".join(set().union(*(pool(session, f) for f in FOLDERS)) | set(codes.get((session, bill[:2]), {})))
            if re.search(r"(?<![A-Z])" + re.escape(tail.upper()) + r"[^\x00-\x7f]", names.upper()):
                why = "cut at a non-ASCII letter"
            if why.startswith("member's") and not tail.upper().startswith("FLOOR"):
                # a member's draft is most often "<SURNAME> SE" (strike-everything): asked only with -a confidence=se-guess
                for i, n in enumerate((f"{head} SE.DOCX.htm", f"{head} SE.pdf", f"{head}.DOCX.htm"), 1):
                    rows.append({**base, "status": "candidate", "confidence": "se-guess", "rank": str(i), "name": n,
                                 "url": live_url(session, folder, n), "evidence": f"se-guess: {why}"})  # fmt: skip
                continue
            rows.append({**base, "status": "unguessable", "evidence": why})
            continue
        for i, (n, conf, why) in enumerate(cands[:2], 1):
            stub_bills.add((session, folder, stem_ext(n)[0].upper()))
            rows.append({**base, "status": "candidate", "confidence": conf, "rank": str(i), "name": n,
                         "url": live_url(session, folder, n), "evidence": why})  # fmt: skip
    # spaced validator addresses no stub names and nothing holds
    for (session, folder), names in sorted(listed.items()):
        have = {stem_ext(n)[0].upper() for n in held[(session, folder)]}
        for n in sorted(names):
            sp = split_name(n)
            st = stem_ext(n)[0].upper()
            if not sp or " " not in sp[2] or st in have or (session, folder, st) in stub_bills:
                continue
            stub_bills.add((session, folder, st))
            rows.append({"session": session, "folder": folder, "bill": sp[0] + sp[1], "stub": "", "stub_url": "",
                         "kind": "validator_only", "status": "candidate", "confidence": "exact", "rank": "1", "name": n,
                         "url": live_url(session, folder, n), "evidence": "validator list"})  # fmt: skip
    rows.extend(twin_rows(held))
    rows.extend(missing_committee_rows(held, db))
    return rows


TWIN_LEGS = range(53, 57)  # 57leg (2025-26) posts its amendments as PDF only


def twin_rows(held: dict[tuple, set]) -> list[dict]:
    """The ".DOCX.htm" twin of each amendment held only as a PDF, 2017-24 (``twin``, asked only when named): the HTML
    one carries the page title that says "Strike Everything" (round 90b). Not a House floor amendment's or a
    "_Merged" PDF's: those were posted as PDF alone."""
    rows = []
    for (session, folder), names in sorted(held.items()):
        if int(session[:2]) not in TWIN_LEGS or folder not in FOLDERS:
            continue
        kinds: dict[str, dict[str, str]] = collections.defaultdict(dict)
        for n in names:
            st, ext = stem_ext(n)
            if ext and not n.endswith(".ocr.txt"):
                kinds[st.lower()]["pdf" if ext.lower() == ".pdf" else "htm" if "htm" in ext.lower() else "other"] = n
        for low, got in sorted(kinds.items()):
            sp = split_name(got.get("pdf", ""))
            if "pdf" not in got or "htm" in got or not sp or "merge" in low or (low.startswith("h.") and "floor" in low):
                continue
            st = stem_ext(got["pdf"])[0]
            name = st + (".docx.htm" if st == st.lower() else ".DOCX.htm")
            rows.append({"session": session, "folder": folder, "bill": sp[0] + sp[1], "stub": "", "stub_url": "",
                         "kind": "twin", "status": "candidate", "confidence": "twin", "rank": "1", "name": name,
                         "url": live_url(session, folder, name), "evidence": f"the PDF held: {got['pdf']}"})  # fmt: skip
    return rows


MC_LEGS = range(53, 58)  # 2017-2026


def committee_key(name: str) -> str:
    """A committee's name compared across sources: "Transportation, Technology And Missing Children" and
    "Transportation, Technology and Missing Children" alike, "&" read as "and"."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", name.lower().replace("&", " and ")).split())


def file_bill(bill: str) -> str:
    """The bill as an amendment's file name writes it: "SB1162" -> "1162", a resolution whole ("SCR1044")."""
    return bill[2:] if re.fullmatch(r"[HS]B\d+", bill.upper()) else bill.upper()


def missing_committee_rows(held: dict[tuple, set], db: Path) -> list[dict]:
    """A committee amendment of 2017-2026 the session's evidence says was adopted but no file of it is held
    (``missing-committee``, asked only when named): the committee's proposed draft is held (``H.1162GRESS.pdf``,
    the index naming its committee) or the committee minutes record the bill "DPA" or "DPA/SE", carried. A draft whose
    committee's minutes say DP or failed, and no DPA, was not adopted: no row. The name is the chamber's letter, the
    bill and the committee's code as that session's adopted files spell it (``H.1162COMMERCE``), with the session's
    adopted extensions in the order its files use them (2025-26: PDF alone)."""
    if not db.exists():
        return []
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        amends = con.execute(
            "select session_slug, bill, chamber, committee, committee_name, file, status from bill_amendments where year >= 2017"
        ).fetchall()
        try:
            votes = con.execute(
                "select session_slug, chamber, committee, bill, recommendation, outcome, date from committee_votes where year >= 2017"
            ).fetchall()
        except sqlite3.OperationalError:  # an index built before the committee minutes
            votes = []
    finally:
        con.close()
    prefix_of = {"house": "H.", "senate": "S."}
    codes: dict[tuple, collections.Counter] = collections.defaultdict(collections.Counter)  # (scope, prefix, key) -> codes
    adopted: set[tuple] = set()  # (session, prefix, bill, committee key)
    drafts: dict[tuple, list] = collections.defaultdict(list)
    for slug, bill, chamber, committee, committee_name, file, status in amends:
        session, prefix = session_key(slug), prefix_of.get(chamber or "")
        if not session or int(session[:2]) not in MC_LEGS or not prefix or not committee or not committee_name:
            continue
        key = (session, prefix, file_bill(bill), committee_key(committee_name))
        if status == "adopted":
            adopted.add(key)
            sp = split_name(file or "")
            code = stem_ext(sp[2])[0].upper() if sp else ""
            if code and re.fullmatch(r"[A-Z][A-Z ]*", code) and code.upper() == file_code(committee):
                for scope in (session, session[:5], ""):
                    codes[(scope, prefix, key[3])][code] += 1
        elif status == "proposed":
            drafts[key].append((file, file_code(committee)))
    minutes: dict[tuple, list] = collections.defaultdict(list)
    for slug, chamber, committee, bill, rec, outcome, date in votes:
        session, prefix = session_key(slug or ""), prefix_of.get(chamber or "")
        # Rules reports "C&P"; its DP/DPA rows of 2023-02-21 are another committee's minutes filed under Rules
        if session and int(session[:2]) in MC_LEGS and prefix and committee and bill and committee_key(committee) != "rules":
            ckey = known_committee(committee_key(committee), session, prefix, codes)
            minutes[(session, prefix, file_bill(bill), ckey)].append((rec or "", outcome or "", date or ""))
    exts_of: dict[str, list[str]] = {}
    have_of: dict[str, set[str]] = {}
    rows = []
    for key in sorted(
        set(drafts) | {k for k, v in minutes.items() if any(r.startswith("DPA") and o == "carried" for r, o, _ in v)}
    ):
        session, prefix, bill, ckey = key
        if key in adopted:
            continue
        mins = minutes.get(key, [])
        dpa = [(r, d) for r, o, d in mins if r.startswith("DPA") and o == "carried"]
        if mins and not dpa:
            continue  # the minutes say it went out unamended (or failed): the draft was not adopted
        code = next((codes[(scope, prefix, ckey)].most_common(1)[0][0] for scope in (session, session[:5], "")
                     if codes[(scope, prefix, ckey)]), None)  # fmt: skip
        if code is None and drafts.get(key):
            code = drafts[key][0][1]
        if not code:
            continue
        stem = prefix + bill + code
        if session not in have_of:
            have_of[session] = {stem_ext(n)[0].upper() for n in held[(session, "adopted")]}
        have = have_of[session]
        if {
            stem.upper(),
            (prefix + bill + code.replace("  ", " & ")).upper(),
            (prefix + bill + code.replace("  ", " AND ")).upper(),
        } & have:
            continue
        if session not in exts_of:
            exts_of[session] = adopted_exts(held[(session, "adopted")])
        why = []
        if dpa:
            why.append("minutes: " + ", ".join(f"{r} carried {d}" for r, d in dpa))
        if drafts.get(key):
            why.append("proposed draft held: " + "; ".join(sorted({f for f, _ in drafts[key] if f})))
        for i, e in enumerate(exts_of[session][:2], 1):
            name = stem + e
            rows.append({"session": session, "folder": "adopted", "bill": prefix + bill, "stub": "", "stub_url": "",
                         "kind": "missing_committee", "status": "candidate", "confidence": "missing-committee",
                         "rank": str(i), "name": name, "url": live_url(session, "adopted", name),
                         "evidence": "; ".join(why)})  # fmt: skip
    return rows


def known_committee(ckey: str, session: str, prefix: str, codes: dict[tuple, collections.Counter]) -> str:
    """The minutes' committee name as the session's amendments name it, an OCR slip mended ("Natural Recources Energy
    And Water"): the closest name the session (else the legislature) gave its adopted files, when close enough."""
    for scope in (session, session[:5]):
        known = [k for (sc, p, k) in codes if sc == scope and p == prefix]
        if ckey in known:
            return ckey
        if close := difflib.get_close_matches(ckey, known, n=1, cutoff=0.85):
            return close[0]
    return ckey


def adopted_exts(names: set[str]) -> list[str]:
    """A session's adopted extensions by their share among its committee files (a code of letters, no "FLOOR"):
    ".DOCX.htm" then ".pdf" for 2017-24, ".PDF" for 2025-26, each as most of its files spell it."""
    c: collections.Counter = collections.Counter()
    spellings: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for n in names:
        s = split_name(n)
        if not s:
            continue
        stem, ext = stem_ext(s[2])
        if ext and re.fullmatch(r"[A-Za-z][A-Za-z &]*", stem) and not stem.upper().startswith("FLOOR"):
            norm = ".docx.htm" if "htm" in ext.lower() else ext.lower()
            c[norm] += 1
            spellings[norm][ext] += 1
    return [spellings[e].most_common(1)[0][0] for e, _ in c.most_common()] or [".DOCX.htm", ".pdf"]


def group_id(r: dict) -> str:
    """The file a row seeks: its stub, a missing committee file's stem (its formats one group), else its name."""
    if r["stub"]:
        return r["stub"]
    return stem_ext(r["name"])[0] if r.get("kind") == "missing_committee" else r["name"]


def live_url(session: str, folder: str, name: str) -> str:
    """azleg.gov's address of a file, its name percent-encoded ("H.2218NATURAL%20RESOURCES%20ENERGY%20%20WATER...")."""
    leg, sess = session.split("_")
    return f"{BASE}/{leg}/{sess}/{folder}/{quote(name, safe='')}"


def write_tsv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, COLUMNS, delimiter="\t", extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def summary(rows: list[dict], delay: int = 120) -> dict:
    """Counts for the report: stubs by outcome, and the fetch's requests and hours (one request when the first
    candidate answers, every candidate when none does); the se-guess rows apart, asked only on request."""
    stubs = [r for r in rows if r["stub"] and r["rank"] in ("", "1")]
    by = collections.Counter(r["status"] if r["kind"] == "space_cut" else r["kind"] for r in stubs)
    cand = [r for r in rows if r["status"] == "candidate"]
    first = [r for r in cand if r["rank"] == "1"]
    out = {"stubs": len(stubs), "space_cut": sum(r["kind"] == "space_cut" for r in stubs), "by_outcome": dict(by),
           "stub_confidence": dict(collections.Counter(r["confidence"] for r in first if r["stub"])),
           "validator_only": sum(r["kind"] == "validator_only" for r in first),
           "twin": sum(r["kind"] == "twin" for r in first),
           "missing_committee": dict(sorted(collections.Counter(
               r["session"] + (" minutes" if r["evidence"].startswith("minutes") else " draft only")
               for r in first if r["kind"] == "missing_committee").items())),
           "per_session": dict(sorted(collections.Counter(r["session"] for r in stubs).items()))}  # fmt: skip
    sure = [r for r in cand if r["confidence"] not in ("se-guess", "twin", "missing-committee")]
    for label, group in (("stubs", [r for r in sure if r["stub"]]), ("validator_only", [r for r in sure if r["kind"] == "validator_only"]),
                         ("all", sure), ("se_guess", [r for r in cand if r["confidence"] == "se-guess"]),
                         ("twin", [r for r in cand if r["confidence"] == "twin"]),
                         ("missing_committee", [r for r in cand if r["confidence"] == "missing-committee"]),
                         ("missing_committee_minutes", [r for r in cand if r["confidence"] == "missing-committee"
                                                        and r["evidence"].startswith("minutes")])):  # fmt: skip
        n1, n = sum(r["rank"] == "1" for r in group), len(group)
        out[f"requests_{label}"] = {"expected": n1, "worst": n, "hours_expected": round(n1 * delay / 3600, 1),
                                    "hours_worst": round(n * delay / 3600, 1)}  # fmt: skip
    return out


# -- step 2: the fetch --------------------------------------------------------------------------------------------


def read_tsv(path: Path, confidence: set[str]) -> list[list[dict]]:
    """The candidates, grouped by stub (or by validator name) and ranked: one list per file sought."""
    groups: dict[tuple, list] = {}
    with path.open(newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            if r["status"] != "candidate":
                continue
            if r["confidence"] not in confidence:
                continue
            groups.setdefault((r["session"], r["folder"], group_id(r)), []).append(r)
    return [sorted(g, key=lambda r: int(r["rank"] or 1)) for g in groups.values()]


def spread(groups: list[list[dict]]) -> list[list[dict]]:
    """The groups in turn from each (session, folder), in a fixed scattered order within each, so a pilot's first
    requests sample every session and both folders."""
    buckets: dict[tuple, list] = collections.defaultdict(list)
    for g in groups:
        buckets[(g[0]["session"], g[0]["folder"])].append(g)
    for b in buckets.values():
        b.sort(key=lambda g: hashlib.sha1(g[0]["name"].encode()).hexdigest())
    out, lists = [], [buckets[k] for k in sorted(buckets)]
    for i in range(max((len(b) for b in lists), default=0)):
        out.extend(b[i] for b in lists if i < len(b))
    return out


_KIND = {"pdf": re.compile(r"\.pdf$", re.I), "html": re.compile(r"\.html?$", re.I)}


def body_kind(body: bytes) -> str | None:
    if body.startswith(b"%PDF"):
        return "pdf"
    head = body[:4096]
    if re.search(rb"<html|<body|<p\b", head, re.I) and not re.search(rb"<title>[^<]*(not found|404|error)", head, re.I):
        return "html"
    return None


class LegtextSpacedNamesSpider(scrapy.Spider):
    name = "legtext_spaced_names"
    allowed_domains = ["www.azleg.gov", "azleg.gov"]
    custom_settings = {  # as session_bills_live: robots.txt's 120 s, one at a time
        "ROBOTSTXT_OBEY": True,
        "CONCURRENT_REQUESTS": 1,
        "DOWNLOAD_DELAY": 120,
        "RANDOMIZE_DOWNLOAD_DELAY": False,
        "DOWNLOAD_MAXSIZE": 50 * 1024 * 1024,
        "HTTPCACHE_ENABLED": False,
        "RETRY_TIMES": 2,
    }
    _STATUSES = [301, 302, 303, 307, 308, 400, 403, 404, 410, 429, 500, 503]

    def __init__(self, root: str = str(ROOT), tsv: str = "", confidence: str = "exact,high,medium", limit: str = "",
                 **kw):  # fmt: skip
        super().__init__(**kw)
        self.limit = int(limit) if limit else None  # -a limit=20: a pilot of that many requests, spread over sessions
        self.sent = 0
        self.root = Path(root)
        self.tsv = Path(tsv) if tsv else self.root / "spaced_candidates.tsv"
        self.confidence = {c.strip() for c in confidence.split(",") if c.strip()}
        self.log_path = self.root / "spaced_names.jsonl"
        self.found = 0

    def _answered(self) -> tuple[set, set]:
        """URLs answered for good (200, a redirect, 404, 410: not a refusal, a 5xx or no answer, which are asked
        again) and the groups with a hit."""
        asked, hits = set(), set()
        if self.log_path.exists():
            for line in self.log_path.read_text().splitlines():
                if line.strip():
                    r = json.loads(line)
                    if r["status"] in (200, 404, 410) or isinstance(r["status"], int) and 300 <= r["status"] < 400:
                        asked.add(r["url"])
                    if r.get("hit"):
                        hits.add(r["group"])
        return asked, hits

    def _have(self) -> tuple[set, set]:
        """Files held now, whoever fetched them: (session, folder, stem) on disk, any case or format, and the
        paths ``legtext.jsonl`` records (another spider may have fetched the address since the list was built)."""
        stems, paths = set(), set()
        for (session, folder), names in held_names(self.root).items():
            for n in names:
                stems.add((session, folder, stem_ext(n)[0].lower()))
                if re.search(r"\.html?$", n, re.I):
                    stems.add((session, folder, stem_ext(n)[0].lower(), "htm"))
        log = self.root / "legtext.jsonl"
        if log.exists():
            for line in log.read_text().splitlines():
                if line.strip():
                    paths.add(unquote(re.sub(r"^https?://[^/]+/+", "/", json.loads(line)["url"])).lower())
        return stems, paths

    async def start(self):
        asked, hits = self._answered()
        stems, paths = self._have()
        groups = read_tsv(self.tsv, self.confidence)
        if self.limit:
            groups = spread(groups)
        for group in groups:
            if self.limit and self.sent >= self.limit:
                return
            gid = group_id(group[0])
            gkey = f"{group[0]['session']}/{group[0]['folder']}/{gid}"
            if gkey in hits:
                continue

            def held(r):  # a twin is held when its HTML is (its PDF always is)
                key = (r["session"], r["folder"], stem_ext(r["name"])[0].lower())
                return (key + ("htm",) if r["confidence"] == "twin" else key) in stems

            if any(held(r) or unquote(re.sub(r"^https?://[^/]+", "", r["url"])).lower() in paths for r in group):
                continue
            todo = [r for r in group if r["url"] not in asked]
            if todo:
                yield self._ask(todo, gkey)

    def _ask(self, todo: list[dict], gkey: str) -> Request:
        self.sent += 1
        r = todo[0]
        return Request(r["url"], callback=self.got, errback=self.failed, dont_filter=True,
                       meta={"handle_httpstatus_list": self._STATUSES, "dont_redirect": True},
                       cb_kwargs={"todo": todo, "gkey": gkey})  # fmt: skip

    def _log(self, url: str, status, hit: bool, gkey: str, sha: str | None = None, file: str | None = None):
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        rec = {"url": url, "status": status, "hit": hit, "sha256": sha, "file": file, "group": gkey,
               "time": dt.datetime.now(dt.UTC).strftime("%Y%m%d%H%M%S")}  # fmt: skip
        with self.log_path.open("a") as fh:
            fh.write(json.dumps(rec) + "\n")

    def got(self, response, todo: list[dict], gkey: str):
        r, url = todo[0], response.request.url
        if response.status in (403, 429):
            self._log(url, response.status, False, gkey)
            raise CloseSpider(f"azleg.gov answered {response.status}: stopped")
        body = response.body
        kind = body_kind(body) if response.status == 200 else None
        wanted = "pdf" if _KIND["pdf"].search(r["name"]) else "html"
        moved = response.url.split("?")[0].lower() != url.split("?")[0].lower()
        if response.status != 200 or moved or kind != wanted:
            if response.status == 200:
                self.logger.warning("not the file (%s, %d bytes): %s", response.url, len(body), url)
            self._log(url, response.status, False, gkey)
            if len(todo) > 1 and not (self.limit and self.sent >= self.limit):
                yield self._ask(todo[1:], gkey)
            return
        out = inside(self.root, self.root / "files" / r["session"] / r["folder"] / r["name"])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(body)
        sha = hashlib.sha256(body).hexdigest()
        rec = {"file": str(out), "url": url, "wayback_url": None,
               "timestamp": dt.datetime.now(dt.UTC).strftime("%Y%m%d%H%M%S"), "session_folder": r["session"],
               "folder": r["folder"], "type": kind, "sha256": sha, "source": "azleg.gov"}  # fmt: skip
        with (self.root / "legtext.jsonl").open("a") as fh:  # as each file lands, so the amendments reader sees it
            fh.write(json.dumps(rec) + "\n")
        self._log(url, 200, True, gkey, sha, str(out))
        self.found += 1
        yield rec

    def failed(self, failure):
        """No answer after the retries: logged as an error (asked again next run); the group's next candidate waits."""
        self.logger.warning("no answer: %s (%s)", failure.request.url, failure.value)
        self._log(failure.request.url, "error", False, failure.request.cb_kwargs.get("gkey", ""))

    def closed(self, reason):
        self.logger.info("%d files found (%s)", self.found, reason)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="List the cut-off amendment stubs and their likely full names.")
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--live", type=Path, default=LIVE)
    ap.add_argument("--db", type=Path, default=DB)
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args(argv)
    rows = build(a.root, a.live, a.db)
    write_tsv(rows, a.out or a.root / "spaced_candidates.tsv")
    print(json.dumps(summary(rows), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
