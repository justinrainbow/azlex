"""Committee rosters from the legislature's committee pages, as the Wayback Machine captured them.

From 2003 to 2016 azleg.gov (and before it azleg.state.az.us) served one page per committee,
``CommitteeInfo.asp?Committee_ID=n``: its name, its kind ("Senate Standing Committee"), and each member with
their position (Chairman, Vice-Chairman, Member), under a header naming the session shown ("Forty-eighth
Legislature - Second Regular Session"). One CDX query per host lists the captures; for each committee the latest
capture of each month is fetched raw (id_ mode) and read. ``azlex_tools.people.committees --wayback`` turns the items into
each session's ``committees.md``.

web.archive.org is a different host from azleg.gov, so this spider runs at one request every 3 seconds (the Wayback Machine's pace, ADR 0004).

    uv run scrapy crawl committees_wayback -O data/research/wayback/committees.jsonl
"""

from __future__ import annotations

import re

import scrapy
from scrapy import Request

from azlex.spiders.ars_wayback import cdx_rows, cdx_url, snapshot_url
from azlex.wayback import page_url

HOSTS = ["azleg.gov", "azleg.state.az.us"]
_ID = re.compile(r"Committee_ID=(\d+)", re.I)
_SESSION = re.compile(r"([A-Z][a-z]+(?:-[a-z]+)?\s+Legislature\s*-\s*[A-Za-z]+\s+(?:Regular|Special)\s+Session)")


def _text(sel) -> str:
    return " ".join(" ".join(sel.css("::text").getall()).split())


def parse_committee_page(response) -> dict | None:
    """The committee, its kind, the session the page shows and its members, from a CommitteeInfo.asp page."""
    session = _SESSION.search(
        " ".join(response.css("a.headerlinks ::text, font.headerlinks ::text").getall()) or response.text[:20000]
    )
    name = (response.css("font[size='5'] strong::text").get() or "").strip()  # the first: "Committee Minutes" follows
    kind = " ".join(
        response.xpath("//font[@size='5']/ancestor::td[1]//div[contains(@style,'font-weight')]//text()").getall()
    ).strip()
    members = []
    for row in response.xpath("//tr[td/a[contains(@href,'MembersPage.asp')]]"):
        a = row.xpath("./td[1]/a")
        href = a.xpath("@href").get() or ""
        member_id = re.search(r"Member_ID=(\d+)", href)
        legislature = re.search(r"Legislature=(\d+)", href)
        members.append(
            {
                "name": " ".join(a.xpath(".//text()").getall()).strip(),
                "position": _text(row.xpath("./td[2]")),
                "member_id": member_id.group(1) if member_id else None,
                "legislature": int(legislature.group(1)) if legislature else None,
            }
        )
    if not name or not members:
        return None
    return {
        "committee": " ".join(name.split()),
        "kind": " ".join(kind.split()) or None,
        "session": " ".join(session.group(1).split()) if session else None,
        "members": members,
    }


class CommitteesWaybackSpider(scrapy.Spider):
    name = "committees_wayback"
    allowed_domains = ["web.archive.org"]
    custom_settings = {
        "DOWNLOAD_DELAY": 3,
        "DOWNLOAD_DELAY_JITTER": 0,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
        "DOWNLOAD_TIMEOUT": 300,
        "RETRY_TIMES": 5,
        "RETRY_HTTP_CODES": [500, 502, 503, 504, 522, 524, 408],  # not 429: too many requests is a sign to stop
    }

    async def start(self):
        for host in HOSTS:
            yield Request(
                cdx_url(f"{host}/CommitteeInfo.asp*", **{"filter": "mimetype:text/html"}),
                callback=self.parse_cdx,
                dont_filter=True,
            )

    def parse_cdx(self, response):
        latest: dict[tuple[str, str], dict] = {}  # (committee id, YYYYMM) -> the month's latest capture
        for row in cdx_rows(response):
            m = _ID.search(row["original"])
            if not m:
                continue
            key = (m.group(1), row["timestamp"][:6])
            if key not in latest or row["timestamp"] > latest[key]["timestamp"]:
                latest[key] = row
        self.logger.info("%s: %d committee-months", response.url[:120], len(latest))
        for (cid, _), row in sorted(latest.items()):
            yield Request(
                snapshot_url(row["timestamp"], row["original"]),
                callback=self.parse_page,
                cb_kwargs={"committee_id": cid, "timestamp": row["timestamp"], "original": row["original"]},
            )

    def parse_page(self, response, committee_id: str, timestamp: str, original: str):
        got = parse_committee_page(response)
        if got:
            yield {
                "committee_id": committee_id,
                "timestamp": timestamp,
                "original": original,
                "wayback_url": page_url(timestamp, original),
                **got,
            }
