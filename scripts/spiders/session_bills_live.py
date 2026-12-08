"""A session's bills, resolutions and memorials from www.azleg.gov as they are filed (``legtext/<NN>leg/<S>/bills/``),
for a session under way (the 58th Legislature's 1st Regular Session, 2027, first): daily monitoring.

azleg.gov serves no listing of a session's bills (apps.azleg.gov, which lists them, is never fetched), so the
introduced versions are probed by number: ``HB2001P.htm`` up, ``SB1001P.htm`` up, and each resolution and memorial
series (HCR, SCR, HJR, SJR, HCM, SCM, HM, SM, HR, SR; House numbers start at 2001, Senate at 1001, as every session in
legtext.jsonl since 1997 has them). A series stops after ``misses`` (25) numbers in a row that are not there beyond
its highest found; a House number after 2999 is 4001 (57leg/2R went HB2999 to HB4001), a Senate one after 1999
assumed 3001. Only ``.htm`` is probed: azleg.gov posts each version as HTML and PDF, and the index reads the HTML.

A run resumes from what is held: the numbers already recorded in ``legtext.jsonl`` are not asked for again, and each
series starts from its highest found. Then, with what is left of ``recheck`` requests (60), the versions that come
later, whose names are predictable, are asked for, the oldest-checked first: each held bill's next version (a House
measure H then S then C, a Senate one S then H then C; a simple resolution only its own chamber's), and the numbers
below a series' highest that were missing. Every request's outcome is logged in ``<state>/probes_<NN>leg_<S>.jsonl``
(the rotation's memory: legtext.jsonl records only hits).

Files land in ``<root>/files/<NN>leg_<S>/bills/<name>`` and are recorded in ``<root>/legtext.jsonl`` as
``committee_minutes_live.py`` records the bill versions it fetches (``wayback_url`` null, ``source`` "azleg.gov"), so
``azlex_tools.bill_status.bill_texts`` and the index take them unchanged. One request every 120 s (robots.txt's
Crawl-delay); a 403 or 429 closes the spider.

    uv run scrapy runspider scripts/spiders/session_bills_live.py -a session=58leg/1R   # no -o: it writes legtext.jsonl
    scripts/monitor_2027.sh                                                             # the same, logged, once a day
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from pathlib import Path

import scrapy
from scrapy import Request
from scrapy.exceptions import CloseSpider

from azlex_tools.safepath import inside

ROOT = Path("data/research/legtext")
STATE = Path("data/research/legtext_live")
BASE = "https://www.azleg.gov/legtext"
HOUSE = ("HB", "HCR", "HJR", "HCM", "HM", "HR")
SENATE = ("SB", "SCR", "SJR", "SCM", "SM", "SR")
SERIES = ("HB", "SB", "HCR", "SCR", "HJR", "SJR", "HCM", "SCM", "HM", "SM", "HR", "SR")
SIMPLE = ("HR", "SR")  # a simple resolution passes one chamber only
_NAME = re.compile(r"^([A-Z]+)(\d{4})([A-Z])\.html?$", re.I)
_SESSION = re.compile(r"^(\d+)leg/(\d+[RS])$", re.I)


def first_number(series: str) -> int:
    return 2001 if series.startswith("H") else 1001


def next_number(series: str, n: int) -> int:
    """The number after ``n``: House numbers skip from 2999 to 4001 (57leg/2R), Senate ones from 1999 to 3001 (assumed:
    the 3000s are the other chamber's otherwise)."""
    if series.startswith("H") and n == 2999:
        return 4001
    if series.startswith("S") and n == 1999:
        return 3001
    return n + 1


def later_versions(series: str) -> str:
    """The versions after the introduced one, in the order a measure gets them."""
    if series in SIMPLE:
        return "h" if series.startswith("H") else "s"
    return "hsc" if series.startswith("H") else "shc"


def doc_url(session: str, series: str, n: int, version: str) -> str:
    return f"{BASE}/{session}/bills/{series}{n}{version.upper()}.htm"


def held_versions(log: Path, folder: str) -> dict[tuple[str, int], set[str]]:
    """(series, number) -> the versions already recorded for the session folder ("58leg_1R"), from legtext.jsonl."""
    held: dict[tuple[str, int], set[str]] = {}
    if not log.exists():
        return held
    key = f'"{folder}"'
    with log.open() as fh:
        for line in fh:
            if key not in line:  # a cheap test first: the log holds every session's files
                continue
            r = json.loads(line)
            if r.get("session_folder") != folder or r.get("folder") != "bills":
                continue
            name = (r.get("url") or r.get("file") or "").rsplit("/", 1)[-1]
            if (m := _NAME.match(name)) and m[1].upper() in SERIES:
                held.setdefault((m[1].upper(), int(m[2])), set()).add(m[3].lower())
    return held


def last_checked(probes: Path) -> dict[str, str]:
    """url -> when it was last asked for, from the probe log."""
    out: dict[str, str] = {}
    if probes.exists():
        for line in probes.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                out[r["url"]] = max(out.get(r["url"], ""), r["time"])
    return out


def rechecks(session: str, held: dict[tuple[str, int], set[str]], checked: dict[str, str], series=SERIES) -> list[str]:
    """The addresses to ask for again, the oldest-checked (or never checked) first: each held bill's next version,
    and the introduced versions missing below a series' highest."""
    todo: list[str] = []
    for s in series:
        nums = sorted(n for (x, n), v in held.items() if x == s and "p" in v)
        if not nums:
            continue
        n = first_number(s)
        while n < nums[-1]:
            if "p" not in held.get((s, n), set()):
                todo.append(doc_url(session, s, n, "p"))
            n = next_number(s, n)
        for n in nums:
            nxt = next((v for v in later_versions(s) if v not in held[(s, n)]), None)
            if nxt:
                todo.append(doc_url(session, s, n, nxt))
    todo.sort(key=lambda u: checked.get(u, ""))  # stable: never checked first, then the oldest
    return todo


class SessionBillsLiveSpider(scrapy.Spider):
    name = "session_bills_live"
    allowed_domains = ["www.azleg.gov", "azleg.gov"]
    custom_settings = {
        "ROBOTSTXT_OBEY": True,
        "CONCURRENT_REQUESTS": 1,
        "DOWNLOAD_DELAY": 120,
        "RANDOMIZE_DOWNLOAD_DELAY": False,
        "DOWNLOAD_MAXSIZE": 50 * 1024 * 1024,
        "HTTPCACHE_ENABLED": False,
        "RETRY_TIMES": 2,
    }

    def __init__(self, session: str = "58leg/1R", root: str = str(ROOT), state: str = str(STATE), series: str = "",
                 misses: str = "25", recheck: str = "60", **kw):  # fmt: skip
        super().__init__(**kw)
        m = _SESSION.match(session)
        if not m:
            raise ValueError(f"session {session!r}: give it as 58leg/1R")
        self.session = f"{m[1]}leg/{m[2].upper()}"
        self.folder = f"{m[1]}leg_{m[2].upper()}"
        self.root, self.state = Path(root), Path(state)
        self.series = tuple(s.strip().upper() for s in series.split(",") if s.strip()) or SERIES
        if bad := [s for s in self.series if s not in SERIES]:
            raise ValueError(f"unknown series {bad}")
        self.misses, self.recheck = int(misses), int(recheck)
        self.probes = self.state / f"probes_{self.folder}.jsonl"
        self.found = 0

    async def start(self):
        held = held_versions(self.root / "legtext.jsonl", self.folder)
        for s in self.series:  # one chain a series: each probe's answer yields the next
            nums = [n for (x, n), v in held.items() if x == s and "p" in v]
            n = next_number(s, max(nums)) if nums else first_number(s)
            yield self._probe(s, n, 0)
        # the rechecks after the new numbers (a lower priority): what the chains leave of the day
        for i, url in enumerate(rechecks(self.session, held, last_checked(self.probes), self.series)[: self.recheck]):
            yield Request(url, callback=self.got, errback=self.failed, priority=-1 - i,
                          meta={"handle_httpstatus_list": [403, 404, 410, 429]}, cb_kwargs={"chain": None})  # fmt: skip

    def _probe(self, series: str, n: int, missed: int) -> Request:
        return Request(doc_url(self.session, series, n, "p"), callback=self.got, errback=self.failed,
                       meta={"handle_httpstatus_list": [403, 404, 410, 429]},
                       cb_kwargs={"chain": (series, n, missed)})  # fmt: skip

    def _log(self, url: str, status: int | str, hit: bool):
        self.probes.parent.mkdir(parents=True, exist_ok=True)
        with self.probes.open("a") as fh:
            rec = {"url": url, "status": status, "hit": hit, "time": dt.datetime.now(dt.UTC).strftime("%Y%m%d%H%M%S")}
            fh.write(json.dumps(rec) + "\n")

    def _next(self, chain, hit: bool):
        if chain is None:
            return
        series, n, missed = chain
        missed = 0 if hit else missed + 1
        if missed >= self.misses:
            self.logger.info("%s: stopped after %d misses at %s%d", series, missed, series, n)
            return
        yield self._probe(series, next_number(series, n), missed)

    def got(self, response, chain):
        url = response.request.url
        if response.status in (403, 429):
            self._log(url, response.status, False)
            raise CloseSpider(f"azleg.gov answered {response.status}: stopped")
        body = response.body
        moved = response.url.split("?")[0].lower() != url.lower()
        html = response.status == 200 and re.search(rb"<html|<body|<p\b", body[:4096], re.I)
        if response.status != 200 or moved or not html:
            if response.status == 200:  # a 200 that is not the file: a redirect to an error page or an empty answer
                self.logger.warning("not the file (%s, %d bytes): %s", response.url, len(body), url)
            self._log(url, response.status, False)
            yield from self._next(chain, False)
            return
        name = url.rsplit("/", 1)[1]
        out = inside(self.root, self.root / "files" / self.folder / "bills" / name)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(body)
        rec = {"file": str(out), "url": url, "wayback_url": None,
               "timestamp": dt.datetime.now(dt.UTC).strftime("%Y%m%d%H%M%S"), "session_folder": self.folder,
               "folder": "bills", "type": "html", "sha256": hashlib.sha256(body).hexdigest(), "source": "azleg.gov"}  # fmt: skip
        # written as each file lands (a feed export holds its items until the spider closes)
        with (self.root / "legtext.jsonl").open("a") as fh:
            fh.write(json.dumps(rec) + "\n")
        self._log(url, 200, True)
        self.found += 1
        yield rec
        yield from self._next(chain, True)

    def failed(self, failure):
        """A request that got no answer (after its retries): logged, and its chain stops (the next run resumes it)."""
        url = failure.request.url
        self.logger.warning("no answer: %s (%s)", url, failure.value)
        self._log(url, "error", False)

    def closed(self, reason):
        self.logger.info("%s: %d new files (%s)", self.session, self.found, reason)
