"""A finished session's measures the index holds no text of, asked of www.azleg.gov by number (2026, the 57th
Legislature's 2nd Regular Session, first; ``--all`` every 1997-2025 session with holes).

Bill numbers are given in sequence, so a number inside a series' run that ``bill_versions`` lacks is a measure that
was filed: the Wayback Machine never captured its text, or the bill-text crawl never saw it. ``session_bills_live.py``
probes a session under way upward from its highest number; this one fills the holes of a session that is over.

Two steps:

1. ``python scripts/spiders/legtext_missing_bills.py`` (no network) reads ``dist/azlex.sqlite`` and writes the
   candidate TSV (``data/research/legtext/missing_bills_2026.tsv``). A series' numbers are known from every table
   that names the session's measures (bill_versions, sponsors, bill_summaries, floor_votes, acts, bill_files,
   fiscal_notes, bill_amendments, committee_votes, vetoes; the 1997-2006 summaries relabelled by their sheets'
   numbers among them; not veto_summaries, whose 46th Legislature 2nd Special Session rows are 2004's regular
   session vetoes, HB2615 and HB2618), the files held under ``files/<NN>leg_<S>/`` (any folder: an amendment
   ``H.1162COMMERCE.pdf`` names SB1162) and the CDX listings' 200 answers (a 404 or a redirect is no
   evidence: ``SB2043`` and ``HCM2249`` were links that led nowhere; the old domain's listing, ``old_<NN>leg.txt``,
   counts too). Each series runs from its first number (House 2001, Senate 1001) to its highest known, a House number
   after 2999 going on at 4001 (57leg/2R) as ``session_bills_live.next_number`` has it. The highest is trimmed first
   (``trim``): a number the series cannot reach (a Senate 2xxx, a House 3xxx: ``SB2119`` in 1997 is a House bill's
   amendment mislabelled) is dropped, then, from the top down, a number more than ``JUMP`` places past the next
   highest (``HCR2353`` in 2004 after ``HCR2043``); what was dropped is printed. A row is:

   - ``gap``: a number inside the run with no ``bill_versions`` row and no introduced file held;
   - ``tail``: the three numbers past a series' highest (its first three when nothing of it is known: HJR, SJR, SM
     in 2026), each asked only after the one before it was found, so a series' tail stops at its first miss;
   - ``no_introduced`` (confidence ``missing-introduced``, asked only when named): a bill the index holds in a later
     version whose introduced version is neither indexed nor held.

   Each number is one group of two rows: the session's own form (rank 1), then the same name in the other format
   (rank 2), asked only when the first is not the file. The form is the one most of the session's introduced files
   were fetched under (``legtext.jsonl``, the www.azleg.gov addresses): its folder's spelling, the name's case and the
   format, ``57leg/2R/bills/HB2001P.htm`` in 2026, ``47leg/1r/bills/hb2001p.pdf`` in 2005 (the old domain had
   served it as HTML), ``56leg/1r/bills/hb2001p.htm`` in 2023; a session with none takes its other versions' form,
   then the old domain's, then 2026's.

   ``--all`` builds every session folder of the 43rd to 57th Legislatures (1997-2026) but 57leg_2R, which has its own
   run, and writes, for each with a gap, ``missing_bills_<session>.tsv``, then one queue of them all,
   ``missing_bills_queue.tsv``: the sessions of ``PRIORITY`` first (2005, 2010, 2004, 2011, 2012, 2013, 2014, 2003:
   the House's widest holes), then the rest, the most gaps first.

2. ``uv run scrapy runspider scripts/spiders/legtext_missing_bills.py`` reads the TSV and asks each group, one
   request every 120 s (robots.txt's Crawl-delay), robots.txt obeyed, the project's User-Agent; a 403 or 429 closes
   the spider. A hit is a 200 at the address asked (no redirect) whose body is the PDF or HTML its name says. It is
   saved as ``files/<NN>leg_<S>/bills/<name>`` and recorded in ``legtext.jsonl`` (``wayback_url`` null, ``source``
   "azleg.gov") as ``session_bills_live.py`` records its files, so ``azlex_tools.bill_status.bill_texts`` and the
   index's bill versions take it unchanged; every request, hit or not, goes to ``missing_bills.jsonl`` (url, status,
   sha256, time). A run resumes: a group with a hit, held since, or whose addresses were all answered (200, 404,
   410, a redirect) is not asked again, and a tail goes on only past a number found. ``-a confidence=missing-bill``
   is the default (``missing-introduced`` or both, comma-separated, when named); ``-a limit=20`` stops after that
   many requests (a pilot); ``-a tsv=...`` reads another list.

    uv run python scripts/spiders/legtext_missing_bills.py --db dist/azlex.sqlite --root data/research/legtext
    uv run scrapy runspider scripts/spiders/legtext_missing_bills.py    # no -o: it writes its own logs
    uv run python scripts/spiders/legtext_missing_bills.py --all        # 1997-2025: per-session TSVs and the queue
    uv run scrapy runspider scripts/spiders/legtext_missing_bills.py -a tsv=data/research/legtext/missing_bills_queue.tsv
"""

from __future__ import annotations

import argparse
import collections
import csv
import datetime as dt
import hashlib
import json
import re
import sqlite3
from pathlib import Path
from urllib.parse import unquote

import scrapy
from scrapy import Request
from scrapy.exceptions import CloseSpider

from azlex_tools.safepath import inside

ROOT = Path("data/research/legtext")
DB = Path("dist/azlex.sqlite")
SESSION = "57leg_2R"
SLUG = "57th-legislature-2nd-regular-session"
TSV = ROOT / "missing_bills_2026.tsv"
BASE = "https://www.azleg.gov/legtext"
SERIES = ("HB", "SB", "HCR", "SCR", "HJR", "SJR", "HCM", "SCM", "HM", "SM", "HR", "SR")
TAIL = 3
JUMP = 100  # a highest number this many places past the next highest known is a slip, not the series' end
# --all: the sessions asked first (the House's widest holes: 2005, 2010, 2004, 2011, 2012, 2013, 2014, 2003)
PRIORITY = ("47leg_1R", "49leg_2R", "46leg_2R", "50leg_1R", "50leg_2R", "51leg_1R", "51leg_2R", "46leg_1R")
ALL_LEGISLATURES = range(43, 58)  # 1997-2026
ALL_SKIP = ("57leg_2R",)  # its own run (missing_bills_2026.tsv)
QUEUE = "missing_bills_queue.tsv"
# a bill file's address: www.azleg.gov (the server asked), then the old domain (www.azleg.state.az.us, 1997-2005)
_HOST = re.compile(r"^https?://(?:www\.)?azleg\.(gov|state\.az\.us)(?::80)?/legtext/([^/]+)/([^/]+)/bills/([^/?#]+)$", re.I)
# every table that names a session's measures, and its column
TABLES = (("bill_versions", "bill"), ("sponsors", "measure"), ("bill_summaries", "bill"), ("floor_votes", "measure"),
          ("acts", "bill"), ("bill_files", "bill"), ("fiscal_notes", "bill"), ("bill_amendments", "bill"),
          ("committee_votes", "bill"), ("vetoes", "bill"))  # fmt: skip
COLUMNS = ("session", "series", "number", "bill", "kind", "confidence", "rank", "after", "name", "url", "evidence")

_MEASURE = re.compile(r"(?i)(?<![a-z])(hcr|scr|hjr|sjr|hcm|scm|hb|sb|hm|sm|hr|sr)\s?(\d{4})(?!\d)")
_AMEND = re.compile(r"(?i)^([hs])\.(\d{4})(?!\d)")  # "H.1162COMMERCE.pdf": the House's amendment to SB1162
_VERSION = re.compile(r"(?i)^(hcr|scr|hjr|sjr|hcm|scm|hb|sb|hm|sm|hr|sr)(\d{4})([a-z]{0,2})\.(?:html?|pdf)$")


def first_number(series: str) -> int:
    return 2001 if series.startswith("H") else 1001


def next_number(series: str, n: int) -> int:
    """As ``session_bills_live.next_number``: House 2999 -> 4001 (57leg/2R), Senate 1999 -> 3001 (assumed)."""
    if series.startswith("H") and n == 2999:
        return 4001
    if series.startswith("S") and n == 1999:
        return 3001
    return n + 1


def place(series: str, n: int) -> int | None:
    """A number's place in its series' run (``next_number``'s order): House 2001 is 0, 2999 is 998, 4001 is 999; None
    for a number the run never reaches (a Senate 2xxx, a House 3xxx) or one below its first."""
    first, gap_at, resume = (2001, 2999, 4001) if series.startswith("H") else (1001, 1999, 3001)
    if first <= n <= gap_at:
        return n - first
    if n >= resume:
        return n - resume + gap_at - first + 1
    return None


def trim(series: str, nums) -> tuple[list[int], list[int]]:
    """The series' known numbers kept (sorted) and those dropped: one its run never reaches, then, from the top down, a
    highest more than ``JUMP`` places past the next highest (one known number alone is kept)."""
    kept = sorted(n for n in set(nums) if place(series, n) is not None)
    dropped = sorted(n for n in set(nums) if place(series, n) is None)
    while len(kept) > 1 and (place(series, kept[-1]) or 0) - (place(series, kept[-2]) or 0) > JUMP:
        dropped.append(kept.pop())
    return kept, sorted(dropped)


def bill_of_name(name: str) -> tuple[str, int] | None:
    """The measure a file name names: ``HB2001P.htm``, ``H.HB2022_020226_HOUSEENGROSSED.pdf``, ``SCR1044.DOCX.pdf``,
    or an amendment's bare number (``H.1162COMMERCE.pdf``: 1xxx a Senate bill, 2xxx and 4xxx a House one)."""
    if m := _MEASURE.search(name):
        return m[1].upper(), int(m[2])
    if m := _AMEND.match(name):
        n = int(m[2])
        return ("SB" if n < 2000 else "HB"), n
    return None


def doc_url(session: str, name: str, folder: str | None = None) -> str:
    """The address of a bill file: ``folder`` the session's own spelling of its part ("2r", "2R")."""
    leg, sess = session.split("_")
    return f"{BASE}/{leg}/{folder or sess}/bills/{name}"


def read_log(root: Path) -> dict[str, list[tuple[str, str, str]]]:
    """``legtext.jsonl`` read once: session folder -> (folder, file name, url) of every file recorded."""
    out: dict[str, list[tuple[str, str, str]]] = collections.defaultdict(list)
    log = root / "legtext.jsonl"
    if log.exists():
        with log.open() as fh:
            for line in fh:
                if line.strip():
                    r = json.loads(line)
                    if s := r.get("session_folder"):
                        out[s].append((r.get("folder") or "", Path(r.get("file") or "").name, r.get("url") or ""))
    return out


class Form(tuple):
    """A session's way of naming an introduced bill: (folder spelling, prefix upper, suffix upper, extension)."""

    def name(self, bill: str, ext: str | None = None) -> str:
        series = re.match(r"[A-Z]+", bill)[0]  # type: ignore[index]
        num = bill[len(series) :]
        return f"{series if self[1] else series.lower()}{num}{'P' if self[2] else 'p'}.{ext or self[3]}"

    def other(self) -> str:
        return "pdf" if self[3] != "pdf" else "htm"

    def __str__(self) -> str:
        return f"{self[0]}/bills/{self.name('HB2001')}"


def session_form(session: str, records: list[tuple[str, str, str]] | None) -> tuple[Form, dict]:
    """The form most of the session's introduced files were fetched under from www.azleg.gov; failing that its other
    versions', then the old domain's introduced files and other versions; 2026's (``HB2001P.htm`` under the folder's
    own spelling) when nothing was. With the tally it was chosen from."""
    tallies: list[collections.Counter] = [collections.Counter() for _ in range(4)]
    for folder, _, url in records or ():
        if folder != "bills" or not (m := _HOST.match(url)) or not (v := _VERSION.match(m[4])):
            continue
        ext = url.rsplit(".", 1)[-1]
        form = Form((m[3], v[1].isupper(), v[3].isupper() if v[3] else v[1].isupper(), ext.lower()))
        tallies[(0 if m[1].lower() == "gov" else 2) + (0 if v[3].lower() == "p" else 1)][form] += 1
    for t in tallies:
        if t:
            return t.most_common(1)[0][0], {str(f): c for f, c in t.most_common()}
    return Form((session.split("_")[1], True, True, "htm")), {}


def index_bills(db: Path, slug: str) -> tuple[dict[tuple, set[str]], dict[tuple, set[str]]]:
    """(series, number) -> the tables naming it, and -> the versions ``bill_versions`` holds."""
    named: dict[tuple, set[str]] = collections.defaultdict(set)
    versions: dict[tuple, set[str]] = collections.defaultdict(set)
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        for table, col in TABLES:
            try:
                q = f"select distinct {col}{', version' if table == 'bill_versions' else ''} from {table} where session_slug = ?"
                rows = con.execute(q, (slug,)).fetchall()
            except sqlite3.OperationalError:  # an index built before the table
                continue
            for row in rows:
                m = _MEASURE.fullmatch(row[0] or "")
                if not m:
                    continue
                key = (m[1].upper(), int(m[2]))
                named[key].add(table)
                if table == "bill_versions":
                    versions[key].add((row[1] or "").lower())
    finally:
        con.close()
    return named, versions


def held_files(
    root: Path, session: str, log: dict[str, list[tuple[str, str, str]]] | None = None
) -> tuple[dict[tuple, set[str]], set[tuple]]:
    """The session's files on disk and in ``legtext.jsonl`` (``log``: ``read_log``'s, read here when not given):
    (series, number) -> the versions held in ``bills/``, and every measure any folder's file names."""
    versions: dict[tuple, set[str]] = collections.defaultdict(set)
    named: set[tuple] = set()

    def take(folder: str, name: str):
        if folder == "bills" and (m := _VERSION.match(name)):
            versions[(m[1].upper(), int(m[2]))].add(m[3].lower())
        if b := bill_of_name(name):
            named.add(b)

    for d in (root / "files" / session).glob("*"):
        if d.is_dir():
            for p in d.iterdir():
                take(d.name, p.name)
    for folder, name, _ in (read_log(root) if log is None else log).get(session, ()):
        take(folder, name)
    return versions, named


def cdx_bills(cdx_dir: Path, session: str) -> set[tuple]:
    """Measures the CDX listings' 200 answers name under the session's folders, the old domain's too (a 404 or a
    redirect is no evidence)."""
    leg, sess = session.split("_")
    out: set[tuple] = set()
    want = f"/{leg}/{sess}/".lower()
    for listing in sorted(cdx_dir.glob(f"*{leg}.txt")):
        if listing.name not in (f"{leg}.txt", f"new20261115_{leg}.txt", f"old_{leg}.txt"):
            continue
        for line in listing.read_text(errors="replace").splitlines():
            f = line.split()
            if len(f) < 4 or f[3] != "200" or want not in f[1].lower():
                continue
            if b := bill_of_name(unquote(f[1].rsplit("/", 1)[-1])):
                out.add(b)
    return out


def build(
    db: Path = DB,
    root: Path = ROOT,
    session: str = SESSION,
    slug: str = SLUG,
    log: dict[str, list[tuple[str, str, str]]] | None = None,
    info: dict | None = None,
) -> list[dict]:
    """The TSV's rows (see the module's step 1). ``log`` is ``read_log``'s (read here when not given); ``info``, when
    given, takes the session's form, its tally and the numbers ``trim`` dropped."""
    log = read_log(root) if log is None else log
    named, indexed = index_bills(db, slug)
    held, on_disk = held_files(root, session, log)
    listed = cdx_bills(root / "cdx", session)
    form, tally = session_form(session, log.get(session))
    known: dict[tuple, list[str]] = collections.defaultdict(list)
    for k, tables in named.items():
        known[k].extend(sorted(tables))
    for k in on_disk:
        known[k].append("files held")
    for k in listed:
        known[k].append("CDX 200")
    rows: list[dict] = []
    dropped: dict[str, list[str]] = {}

    def group(series: str, n: int, kind: str, confidence: str, after: str, evidence: str):
        bill = f"{series}{n}"
        for rank, ext in ((1, form[3]), (2, form.other())):
            name = form.name(bill, ext)
            rows.append({"session": session, "series": series, "number": n, "bill": bill, "kind": kind,
                         "confidence": confidence, "rank": rank, "after": after, "name": name,
                         "url": doc_url(session, name, form[0]), "evidence": evidence})  # fmt: skip

    for series in SERIES:
        nums, out = trim(series, [n for (s, n) in known if s == series])
        for n in out:
            dropped[f"{series}{n}"] = known[(series, n)]
        top = nums[-1] if nums else None
        if top is not None:
            n = first_number(series)
            while n <= top:
                k = (series, n)
                if k not in indexed and "p" not in held.get(k, set()):
                    why = "; ".join(known[k]) if k in known else f"inside {series}{first_number(series)}-{series}{top}"
                    group(series, n, "gap", "missing-bill", "", why)
                n = next_number(series, n)
        # the tail: past the highest known, or the series' first numbers when none is known
        n = next_number(series, top) if top is not None else first_number(series)
        after = ""
        for i in range(TAIL):
            why = f"past {series}{top}, the highest known" if top is not None else f"no {series} known"
            group(series, n, "tail", "missing-bill", after, f"{why} (tail {i + 1} of {TAIL})")
            after, n = f"{series}{n}", next_number(series, n)
    for k in sorted(indexed):
        if "p" not in indexed[k] and "p" not in held.get(k, set()):
            got = ", ".join(sorted(v.upper() or "?" for v in indexed[k]))
            group(k[0], k[1], "no_introduced", "missing-introduced", "", f"indexed as {got} only")
    if info is not None:
        info.update({"form": str(form), "forms": tally, "dropped": dropped})
    return rows


def write_tsv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, COLUMNS, delimiter="\t", extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def summary(rows: list[dict], delay: int = 120) -> dict:
    """Numbers per series and kind, and the fetch's requests and hours: expected, one HTML request a gap and one a
    tail (most tails stop at their first number); worst, both formats of every row."""
    first = [r for r in rows if int(r["rank"]) == 1]
    per: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for r in first:
        per[r["series"]][r["kind"]] += 1
    out: dict = {"per_series": {s: dict(per[s]) for s in SERIES if s in per}}
    # a gap another table names (its text never fetched) or one nothing names (a number inside the run)
    gaps = [r for r in first if r["kind"] == "gap"]
    unknown = sum(r["evidence"].startswith("inside ") for r in gaps)
    out["gaps"] = {"named": len(gaps) - unknown, "unknown": unknown}
    for conf in ("missing-bill", "missing-introduced"):
        g = [r for r in first if r["confidence"] == conf]
        expected = sum(r["kind"] != "tail" for r in g) + sum(r["kind"] == "tail" and not r["after"] for r in g)
        worst = 2 * len(g)
        out[f"requests_{conf}"] = {"numbers": len(g), "expected": expected, "worst": worst,
                                   "hours_expected": round(expected * delay / 3600, 1),
                                   "hours_worst": round(worst * delay / 3600, 1)}  # fmt: skip
    return out


# -- step 2: the fetch --------------------------------------------------------------------------------------------


def read_tsv(path: Path, confidence: set[str]) -> list[list[dict]]:
    """The candidates, one ranked list a number (its HTML, then its PDF), in the TSV's order."""
    groups: dict[tuple, list] = {}
    with path.open(newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            if r["confidence"] in confidence:
                groups.setdefault((r["session"], r["bill"]), []).append(r)
    return [sorted(g, key=lambda r: int(r["rank"])) for g in groups.values()]


def body_kind(body: bytes) -> str | None:
    """As ``legtext_spaced_names.body_kind``: a PDF, an HTML page that is not an error page, or neither."""
    if body.startswith(b"%PDF"):
        return "pdf"
    head = body[:4096]
    if re.search(rb"<html|<body|<p\b", head, re.I) and not re.search(rb"<title>[^<]*(not found|404|error)", head, re.I):
        return "html"
    return None


class LegtextMissingBillsSpider(scrapy.Spider):
    name = "legtext_missing_bills"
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

    def __init__(self, root: str = str(ROOT), tsv: str = "", confidence: str = "missing-bill", limit: str = "", **kw):
        super().__init__(**kw)
        self.root = Path(root)
        self.tsv = Path(tsv) if tsv else self.root / TSV.name
        self.confidence = {c.strip() for c in confidence.split(",") if c.strip()}
        self.limit = int(limit) if limit else None
        self.log_path = self.root / "missing_bills.jsonl"
        self.sent = self.found = 0
        self.waiting: dict[str, list[list[dict]]] = collections.defaultdict(list)  # a tail number -> the next one

    def _answered(self) -> tuple[set, set]:
        """URLs answered for good (200, a redirect, 404, 410; a refusal, a 5xx or no answer is asked again) and the
        bills found."""
        asked, hits = set(), set()
        if self.log_path.exists():
            for line in self.log_path.read_text().splitlines():
                if line.strip():
                    r = json.loads(line)
                    s = r["status"]
                    if s in (200, 404, 410) or isinstance(s, int) and 300 <= s < 400:
                        asked.add(r["url"])
                    if r.get("hit"):
                        hits.add(r["group"])
        return asked, hits

    def _held(self) -> set[str]:
        """The bills whose introduced version is held now ("57leg_2R/HB2001"), whoever fetched it."""
        out = set()
        sessions = {g[0]["session"] for g in self.groups}
        log = read_log(self.root)  # once, for every session the queue holds
        for session in sessions:
            held, _ = held_files(self.root, session, log)
            out |= {f"{session}/{s}{n}" for (s, n), v in held.items() if "p" in v}
        return out

    async def start(self):
        self.groups = read_tsv(self.tsv, self.confidence)
        self.asked, hits = self._answered()
        self.have = hits | self._held()
        for group in self.groups:
            r = group[0]
            if r["after"] and f"{r['session']}/{r['after']}" not in self.have:
                self.waiting[f"{r['session']}/{r['after']}"].append(group)  # asked once the number before is found
                continue
            if req := self._ask_group(group):
                yield req

    def _ask_group(self, group: list[dict]) -> Request | None:
        gkey = f"{group[0]['session']}/{group[0]['bill']}"
        if gkey in self.have or (self.limit and self.sent >= self.limit):
            return None
        todo = [r for r in group if r["url"] not in self.asked]  # none left: every format answered, a miss
        return self._ask(todo, gkey) if todo else None

    def _ask(self, todo: list[dict], gkey: str) -> Request:
        self.sent += 1
        return Request(todo[0]["url"], callback=self.got, errback=self.failed, dont_filter=True,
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
        wanted = "pdf" if r["name"].lower().endswith(".pdf") else "html"
        moved = response.url.split("?")[0].lower() != url.split("?")[0].lower()
        if response.status != 200 or moved or kind != wanted:
            if response.status == 200:
                self.logger.warning("not the file (%s, %d bytes): %s", response.url, len(body), url)
            self._log(url, response.status, False, gkey)
            self.asked.add(url)
            if len(todo) > 1 and not (self.limit and self.sent >= self.limit):
                yield self._ask(todo[1:], gkey)
            elif len(todo) == 1:
                self.waiting.pop(gkey, None)  # a tail stops at its first miss
            return
        out = inside(self.root, self.root / "files" / r["session"] / "bills" / r["name"])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(body)
        sha = hashlib.sha256(body).hexdigest()
        rec = {"file": str(out), "url": url, "wayback_url": None,
               "timestamp": dt.datetime.now(dt.UTC).strftime("%Y%m%d%H%M%S"), "session_folder": r["session"],
               "folder": "bills", "type": kind, "sha256": sha, "source": "azleg.gov"}  # fmt: skip
        with (self.root / "legtext.jsonl").open("a") as fh:  # as each file lands, so bill_texts sees it
            fh.write(json.dumps(rec) + "\n")
        self._log(url, 200, True, gkey, sha, str(out))
        self.found += 1
        self.have.add(gkey)
        yield rec
        for nxt in self.waiting.pop(gkey, []):  # the tail goes on past a number found
            if req := self._ask_group(nxt):
                yield req

    def failed(self, failure):
        """No answer after the retries: logged as an error (asked again next run); the group's next format waits."""
        self.logger.warning("no answer: %s (%s)", failure.request.url, failure.value)
        self._log(failure.request.url, "error", False, failure.request.cb_kwargs.get("gkey", ""))

    def closed(self, reason):
        self.logger.info("%d files found, %d requests (%s)", self.found, self.sent, reason)


def build_all(
    db: Path, root: Path, skip=ALL_SKIP, legislatures=ALL_LEGISLATURES
) -> tuple[list[tuple[str, list[dict], dict]], list[dict]]:
    """Every session folder held of ``legislatures`` but ``skip``: (session, rows, info) for each with a gap, in the
    queue's order (``PRIORITY`` first, then the most gaps first), and the queue's rows."""
    from azlex_tools.bill_status.bill_texts import session_of, session_slug

    log = read_log(root)
    found = []
    for d in sorted((root / "files").iterdir()) if (root / "files").is_dir() else ():
        s = session_of(d.name)
        if not d.is_dir() or not s or s[0] not in legislatures or d.name in skip:
            continue
        info: dict = {"slug": session_slug(*s)}
        rows = build(db, root, d.name, info["slug"], log, info)
        if any(r["kind"] == "gap" for r in rows):
            found.append((d.name, rows, info))

    def order(item):
        name, rows, _ = item
        gaps = sum(r["kind"] == "gap" and int(r["rank"]) == 1 for r in rows)
        return (PRIORITY.index(name) if name in PRIORITY else len(PRIORITY), -gaps, name)

    found.sort(key=order)
    return found, [r for _, rows, _ in found for r in rows]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="List the session's measure numbers the index holds no text of.")
    ap.add_argument("--db", type=Path, default=DB)
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--session", default=SESSION, help="the bill-text folder, 57leg_2R")
    ap.add_argument("--slug", default=SLUG)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--all", action="store_true", help=f"every 1997-2025 session: a TSV each and {QUEUE}")
    a = ap.parse_args(argv)
    if a.all:
        found, queue = build_all(a.db, a.root)
        report = {}
        for name, rows, info in found:
            write_tsv(rows, a.root / f"missing_bills_{name}.tsv")
            report[name] = {**info, **summary(rows)}
        write_tsv(queue, a.root / QUEUE)
        report["queue"] = summary(queue)
        print(json.dumps(report, indent=1))
        return 0
    rows = build(a.db, a.root, a.session, a.slug)
    write_tsv(rows, a.out or a.root / TSV.name)
    print(json.dumps(summary(rows), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
