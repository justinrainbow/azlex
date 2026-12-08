"""An election's Arizona races from civicAPI (civicapi.org), a free election-results API with no key (decided
2026-11-15, ADR 0004): until the Secretary of State's canvass, a count later than the reading of the
SoS results site (``data/research/sos_unofficial/``); for earlier elections, a check on the canvasses read from the
SoS PDFs, never stored.

civicAPI asks attribution for any non-personal use ("please either link to civicapi.org or list our name
somewhere"): the README and the MCP sources list name it, and every row taken from it says so.

``api/v2/race/search`` lists the races of a province between two dates (50 a page, ``offset``); ``api/v2/race/<id>``
gives a race's candidates, votes and county results. Each race is saved raw to
``data/research/civicapi/<date>/race_<id>.json`` and recorded in ``races.jsonl`` there (url, fetched, sha256). One
request every 3 s (robots.txt allows all and names no delay). A run fetches each race again: the count changes.

    uv run scrapy runspider scripts/spiders/civicapi_races.py -a date=2026-11-03
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path

import scrapy
from scrapy import Request

from azlex_tools.safepath import inside

API = "https://civicapi.org/api/v2"
ROOT = Path("data/research/civicapi")
# the races the index holds from the canvasses: the Legislature, Congress, the statewide offices (not judges,
# counties, cities, school boards, or the chambers' statewide summary rows)
KINDS = {
    "State Senate", "State House", "House of Representatives", "Senate", "Governor", "Secretary of State",
    "Attorney General", "Treasurer", "Superintendent of Public Instruction", "Education", "Mine Inspector",
    "Corporation Commission", "Corporation Commissioner", "President",
}  # fmt: skip


CHAMBERS = {"State Senate", "State House", "House of Representatives"}


class CivicapiRacesSpider(scrapy.Spider):
    name = "civicapi_races"
    allowed_domains = ["civicapi.org"]
    custom_settings = {
        "ROBOTSTXT_OBEY": True,
        "CONCURRENT_REQUESTS": 1,
        "DOWNLOAD_DELAY": 3,
        "HTTPCACHE_ENABLED": False,
        "RETRY_TIMES": 2,
        "USER_AGENT": "azlex-research (Arizona legislative data; civicAPI attributed; +bot@azlex.ai)",
    }

    def __init__(self, date: str = "2026-11-03", province: str = "AZ", **kw):
        super().__init__(**kw)
        self.date, self.province = dt.date.fromisoformat(date), province
        self.out = ROOT / date
        self.out.mkdir(parents=True, exist_ok=True)

    def _search(self, offset: int) -> Request:
        day = self.date
        url = (f"{API}/race/search?province={self.province}&startDate={day - dt.timedelta(days=1)}"
               f"&endDate={day + dt.timedelta(days=1)}&limit=50&offset={offset}")  # fmt: skip
        return Request(url, callback=self.listed, cb_kwargs={"offset": offset})

    async def start(self):
        yield self._search(0)

    def listed(self, response, offset: int):
        races = response.json().get("races") or []
        for r in races:
            # a chamber's statewide summary ("Arizona State Senate", 30 seats, no district) is not a race
            summary = r.get("type") in CHAMBERS and not r.get("district")
            if r.get("type") in KINDS and not summary:
                yield Request(f"{API}/race/{r['id']}", callback=self.race, cb_kwargs={"listed": r})
        if len(races) == 50:
            yield self._search(offset + 50)

    def race(self, response, listed: dict):
        body = response.body
        path = inside(self.out, self.out / f"race_{listed['id']}.json")  # an id the listing gives never writes outside it
        path.write_bytes(body)
        rec = {"race_id": listed["id"], "type": listed.get("type"), "name": listed.get("election_name"),
               "district": listed.get("district"), "file": str(path), "url": response.url,
               "fetched": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
               "last_updated": response.json().get("last_updated"), "sha256": hashlib.sha256(body).hexdigest()}  # fmt: skip
        with (self.out / "races.jsonl").open("a") as fh:
            fh.write(json.dumps(rec) + "\n")
        yield rec
