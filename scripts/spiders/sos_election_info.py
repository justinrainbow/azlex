"""The Secretary of State's election information pages (``apps.azsos.gov/election/<year>/<election>/
electioninformation.htm``, 1998 on) and the candidate files they link: every candidate who filed (``candidates.csv``,
the partisan, independent and full listings), the write-in candidates, those withdrawn or removed, the judges up for
retention and the ballot measures' pages.

Seeds are the election information pages the Wayback listing ``data/research/sos/cdx/apps_election.txt`` names; each
page's links inside its own election folder whose names say what they are (candidates, write-ins, withdrawn, retain,
ballot measures, full listing) are followed. Fetched from apps.azsos.gov itself, whose robots.txt allows
``/election/`` at a 5 s crawl delay; a file the site no longer serves is taken from its latest Wayback capture (3 s).
Saved under ``data/research/sos/info/<year>/<election>/<file>``; each item records the URL, where it came from and the
sha256.

    uv run scrapy runspider scripts/spiders/sos_election_info.py -o data/research/sos/info/info.jsonl
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import cast
from urllib.parse import unquote, urljoin

import scrapy
from scrapy import Request

from azlex_tools.safepath import inside

ROOT = Path("data/research/sos/info")
LISTING = Path("data/research/sos/cdx/apps_election.txt")
_FOLDER = re.compile(r"(?i)^https?://apps\.azsos\.gov(?::80)?/election/((?:19|20)\d\d)/([^/]+)/")
_WANTED = re.compile(r"(?i)(candidate|writein|write-in|withdrawn|retain|ballotmeasure|fulllisting)[^/]*\.(htm|html|csv)$")


def seeds(listing: Path = LISTING) -> list[str]:
    out = set()
    for line in listing.read_text(errors="replace").splitlines():
        f = line.split()
        if len(f) < 2:
            continue
        url = f[1].split("?")[0]
        if re.search(r"(?i)/electioninformation\.htm$", url) and _FOLDER.match(url):
            out.add(re.sub(r"(?i)^https?://apps\.azsos\.gov(?::80)?", "https://apps.azsos.gov", url))
    # the even years' general and primary pages the listing may miss (2018, 2022, 2024): a 404 costs one request
    have = {u.lower() for u in out}
    for year in range(1998, 2027, 2):
        for election in ("general", "primary"):
            u = f"https://apps.azsos.gov/election/{year}/{election}/electioninformation.htm"
            if not any(h.startswith(f"https://apps.azsos.gov/election/{year}/{election}/") for h in have):
                out.add(u)
    return sorted(out, key=str.lower)


class SosElectionInfo(scrapy.Spider):
    name = "sos_election_info"
    custom_settings = {
        "DOWNLOAD_DELAY": 5,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
        "ROBOTSTXT_OBEY": True,
        "USER_AGENT": "azlex-research (statute history project; +bot@azlex.ai)",
        "HTTPERROR_ALLOWED_CODES": [404],
        "AUTOTHROTTLE_ENABLED": False,
    }

    async def start(self):
        seen = set()
        for url in seeds():
            if url.lower() in seen:
                continue
            seen.add(url.lower())
            yield Request(url, callback=self.parse_info, cb_kwargs={"url": url})

    def _save(self, response, url: str, source: str):
        m = cast(re.Match[str], _FOLDER.match(url))  # the spider asks only for URLs in an election's folder
        year, election = m[1], m[2].lower()
        name = unquote(url.rsplit("/", 1)[-1])
        path = ROOT / year / election / name
        path = inside(ROOT, path)  # a decoded name never writes outside it
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(response.body)
        return {"url": url, "fetched_from": source, "fetched_url": response.url, "year": int(year),
                "election": election, "file": str(path), "bytes": len(response.body),
                "sha256": hashlib.sha256(response.body).hexdigest()}  # fmt: skip

    def _missing(self, url: str, callback):
        # the latest capture of a file the site no longer serves (Wayback's own 3 s is kept by the per-domain delay)
        return Request(f"https://web.archive.org/web/2id_/{url}", callback=callback, cb_kwargs={"url": url, "wayback": True},
                       dont_filter=True)  # fmt: skip

    def parse_info(self, response, url: str, wayback: bool = False):
        if response.status == 404:
            if not wayback:
                yield self._missing(url, self.parse_info)
            return
        yield self._save(response, url, "wayback" if wayback else "live")
        m = cast(re.Match[str], _FOLDER.match(url))
        folder = f"/election/{m[1]}/{m[2]}/".lower()
        for href in response.css("a::attr(href)").getall():
            target = urljoin(url, href.strip())
            target = re.sub(r"^https?://web\.archive\.org/web/\d+(?:id_)?/", "", target)
            target = re.sub(r"(?i)^https?://apps\.azsos\.gov(?::80)?", "https://apps.azsos.gov", target)
            low = target.lower()
            if folder in low and _WANTED.search(low.split("?")[0]):
                yield Request(target, callback=self.parse_file, cb_kwargs={"url": target})

    def parse_file(self, response, url: str, wayback: bool = False):
        if response.status == 404:
            if not wayback:
                yield self._missing(url, self.parse_file)
            return
        yield self._save(response, url, "wayback" if wayback else "live")
