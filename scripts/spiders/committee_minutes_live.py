"""Committee minutes PDFs from www.azleg.gov itself (``legtext/<NN>leg/<S>/comm_min/<chamber>/<file>.pdf``), for the
sessions the Wayback Machine barely captured (2017 on; ``committee_minutes_wayback.py`` has one to six files a session).

azleg.gov serves no directory listing and its sitemap names no minutes, so the files' addresses come from the
bills' overview pages on apps.azleg.gov, read in a human reviewer's own browser by the validator (decided
2026-11-14): one address per line in ``data/research/committee_minutes_live/urls_<NN>leg_<S>.txt``. Only
those PDFs are fetched, from www.azleg.gov, one request every 240 s while the ARS crawl runs there at its 120 s
(robots.txt's Crawl-delay; an extra request every 3-5 minutes is allowed). Files land beside the Wayback ones
(``data/research/committee_minutes/pdf/<NN>leg_<s>/<chamber>/<file>``) and are recorded in the same
``minutes.jsonl`` (``wayback_url`` null, ``source`` "azleg.gov"), so the minutes reader takes them as it does those. A
run resumes: addresses already recorded, or already held from the Wayback Machine, are skipped.

    uv run scrapy runspider scripts/spiders/committee_minutes_live.py   # no -o: it writes minutes.jsonl itself
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import unquote

import pymupdf
import scrapy
from scrapy import Request

from azlex_tools.safepath import inside

ROOT = Path("data/research/committee_minutes")
URLS = Path("data/research/committee_minutes_live")
LEGTEXT = Path("data/research/legtext")
LEGTEXT_URLS = Path("data/research/legtext_live")
_DOC = re.compile(r"/legtext/(\d+)leg/(\w+)/(bills|adopted|proposed)/([^/?#]+\.(?:html?|pdf))$", re.I)
# the conference committees' amendments and minority reports, outside legtext/ (".../ccamendments/51LEG/2R/h.2703JK10.DOC.htm",
# "//ccamendments/48leg/1R/H.2779-CCA5.DOC.htm"): collected from the Documents tabs too, none in any crawl until now
_CC = re.compile(r"/+(ccamendments|ccminrpt)/(\d+)leg/(\w+)/([^/?#]+\.(?:html?|pdf))$", re.I)


def doc_target(url: str) -> tuple[str, str, str] | None:
    """(session folder, folder, file name) a bill document is saved under: "51leg_2R", "adopted" or "ccamendments"."""
    if m := _DOC.search(url):
        return f"{m[1]}leg_{m[2].upper()}", m[3].lower(), unquote(m[4])
    if m := _CC.search(url):
        return f"{m[2]}leg_{m[3].upper()}", m[1].lower(), unquote(m[4])
    return None


def _one_slash(url: str) -> str:
    """The address with one slash after the host: azleg.gov refused all 156 "//ccamendments/..." addresses with 403
    (2026-11-16..18), while the conference amendments it served were asked for with one slash."""
    return re.sub(r"^(https?://[^/]+)/{2,}", r"\1/", url)


_PATH = re.compile(r"/legtext/(\d+)leg/(\w+)/comm_min/([^/]+)/([^/?#]+\.pdf)$", re.I)


class CommitteeMinutesLiveSpider(scrapy.Spider):
    name = "committee_minutes_live"
    allowed_domains = ["www.azleg.gov", "azleg.gov"]
    custom_settings = {
        "ROBOTSTXT_OBEY": True,
        "CONCURRENT_REQUESTS": 1,
        "DOWNLOAD_DELAY": 240,
        "RANDOMIZE_DOWNLOAD_DELAY": False,
        "DOWNLOAD_MAXSIZE": 100 * 1024 * 1024,  # 2025's House minutes are scans of up to 90 MB
        "HTTPCACHE_ENABLED": False,
        "RETRY_TIMES": 2,
    }

    def __init__(self, root: str = str(ROOT), urls: str = str(URLS), first: str = "", **kw):
        super().__init__(**kw)
        self.root, self.urls = Path(root), Path(urls)
        # -a first=49leg: those lists' minutes before the rest (otherwise the latest sessions first)
        self.first = first

    def legtext(self, held_urls: set[str]):
        """Bill versions and amendments the Wayback Machine never captured, from the addresses the validator collected
        (``data/research/legtext_live/urls_*.txt``, decided 2026-11-15), into ``data/research/legtext/files``
        beside the Wayback ones and recorded in ``legtext.jsonl`` the same way."""
        log = LEGTEXT / "legtext.jsonl"
        have = set()
        if log.exists():
            for line in log.read_text().splitlines():
                if line.strip():
                    r = json.loads(line)
                    have.add(re.sub(r"^https?://[^/]+", "", r["url"]).lower())
        for f in sorted(LEGTEXT_URLS.glob("urls_*.txt"), reverse=True):
            for url in map(_one_slash, f.read_text().split()):
                got = doc_target(url)
                path = re.sub(r"^https?://[^/]+", "", url).lower()
                if not got or path in have or url.lower() in held_urls:
                    continue
                have.add(path)
                session, folder, name = got
                out = LEGTEXT / "files" / session / folder / name
                if out.exists():
                    continue
                yield Request(url, callback=self.save_doc, cb_kwargs={"out": out, "session": session, "folder": folder})

    def save_doc(self, response, out: Path, session: str, folder: str):
        body = response.body
        kind = "pdf" if body.startswith(b"%PDF") else "html" if re.search(rb"<html|<body|<p\b", body[:4096], re.I) else None
        if kind is None:
            self.logger.warning("neither PDF nor HTML: %s", response.url)
            return
        out = inside(LEGTEXT, out)  # a decoded name never writes outside it
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(body)
        rec = {"file": str(out), "url": response.url, "wayback_url": None,
               "timestamp": dt.datetime.now(dt.UTC).strftime("%Y%m%d%H%M%S"), "session_folder": session, "folder": folder,
               "type": kind, "sha256": hashlib.sha256(body).hexdigest(), "source": "azleg.gov"}  # fmt: skip
        with (LEGTEXT / "legtext.jsonl").open("a") as fh:
            fh.write(json.dumps(rec) + "\n")
        yield rec

    async def start(self):
        log = self.root / "minutes.jsonl"
        held, done, minutes = set(), set(), []
        if log.exists():
            for line in log.read_text().splitlines():
                if line.strip():
                    r = json.loads(line)
                    held.add(r["pdf"].lower())
                    done.add(r["url"].lower())
        lists = sorted(self.urls.glob("urls_*.txt"), reverse=True)  # the latest sessions first
        for f in sorted(lists, key=lambda f: not (self.first and self.first in f.name)):  # stable: -a first's lists lead
            for url in map(_one_slash, f.read_text().split()):
                m = _PATH.search(url)
                if not m or url.lower() in done:
                    continue
                session, chamber, name = f"{m[1]}leg_{m[2].lower()}", m[3].lower(), unquote(m[4])
                out = self.root / "pdf" / session / chamber / name
                if str(out).lower() in held or out.exists():
                    continue
                done.add(url.lower())
                minutes.append(Request(url, callback=self.save, cb_kwargs={"out": out, "session": session, "chamber": chamber}))
        # one queue for both, alternating, so azleg.gov still sees one request every 240 s
        docs = list(self.legtext(done))
        for i in range(max(len(minutes), len(docs))):
            for q in (minutes, docs):
                if i < len(q):
                    yield q[i]

    def save(self, response, out: Path, session: str, chamber: str):
        if not response.body.startswith(b"%PDF"):
            self.logger.warning("not a PDF: %s", response.url)
            return
        out = inside(self.root, out)  # a decoded name never writes outside it
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(response.body)
        try:
            pages = len(pymupdf.open(out))
        except (pymupdf.FileDataError, RuntimeError):
            pages = None
        rec = {
            "pdf": str(out),
            "url": response.url,
            "wayback_url": None,
            "timestamp": dt.datetime.now(dt.UTC).strftime("%Y%m%d%H%M%S"),
            "session_folder": session,
            "chamber": chamber,
            "sha256": hashlib.sha256(response.body).hexdigest(),
            "pages": pages,
            "source": "azleg.gov",
        }
        # written as each file lands (a feed export holds its items until the spider closes)
        with (self.root / "minutes.jsonl").open("a") as fh:
            fh.write(json.dumps(rec) + "\n")
        yield rec
