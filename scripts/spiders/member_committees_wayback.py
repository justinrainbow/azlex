"""Committee assignments from azleg.gov's member pages (2017 on), as the Wayback Machine captured them.

From 2017 the redesigned site shows a committee's agendas on its committee page, and each member's committees on the
member's page: ``senate-member/?legislature=55&session=123&legislator=1955`` has a "Committee Assignments" table
(committee, position). One CDX query per chamber lists the captures; for each member and session the latest capture
is fetched raw (id_ mode) and read. ``azlex_tools.people.committees --member-pages`` turns the items into each session's
``committees.md``. The session a page shows is its URL's; the page's session list names it.

A page asked for without a session (``senate-member/?legislature=53&legislator=1774``) shows the session current when
it was captured (Common Crawl's captures showed it: a 2026 capture of a 56th Legislature page lists the 57th's
committees). Such captures are kept per member and session by capture date (``REGULAR``), only while their
legislature's sessions are current, and carry ``session_from: "capture date"``; ``azlex_tools.people.committees`` checks
the session against the committee IDs the page lists.

web.archive.org is a different host from azleg.gov; the spider asks it once every 3 s. It lives outside
``azlex/spiders`` and runs on its own:

    uv run scrapy runspider scripts/spiders/member_committees_wayback.py -O data/research/wayback/member_committees.jsonl
"""

from __future__ import annotations

import datetime as dt
import html
import re

import scrapy
from scrapy import Request

from azlex.sessions import legislature_for_year
from azlex.spiders.ars_wayback import cdx_rows, cdx_url, snapshot_url
from azlex.wayback import page_url

# the redesigned site's member pages, and the path they had in 2017 ("Senate/Senate-member/?legislature=53&...")
CHAMBERS = {
    "senate": ["www.azleg.gov/senate-member/", "www.azleg.gov/Senate/Senate-member/"],
    "house": ["www.azleg.gov/house-member/", "www.azleg.gov/House/House-member/"],
}
# 2017 to the current legislature, from the year; ``-a legislatures=57`` for one
LEGISLATURES = range(53, legislature_for_year(dt.date.today().year) + 1)
_Q = re.compile(r"legislature=(\d+)(?:&session=(\d+))?&legislator=(\d+)", re.I)
# each regular session's id, legislature and first day: the site's current session from that day to the next one's
REGULAR = [
    ("117", 53, "20170109"),
    ("119", 53, "20180108"),
    ("121", 54, "20190114"),
    ("122", 54, "20200113"),
    ("123", 55, "20210111"),
    ("125", 55, "20220110"),
    ("127", 56, "20230109"),
    ("128", 56, "20240108"),
    ("129", 57, "20250113"),
    ("130", 57, "20260112"),
]


def current_session(timestamp: str, legislature: int) -> str | None:
    """The regular session current on azleg.gov at a capture's date, if it is one of the page's legislature's. A
    capture of a legislature after the last one ``REGULAR`` lists gives "" (its session id is not known here: the
    page's own selected session names it, ``parse_member_page``) rather than being dropped."""
    now = [(sid, leg) for sid, leg, start in REGULAR if start <= timestamp[:8]]
    then = legislature_for_year(int(timestamp[:4]))
    if then > REGULAR[-1][1]:
        # one key a legislator for such a legislature's undated pages: its two sessions are not told apart until
        # REGULAR lists them (add each new session's id and first day)
        return "" if legislature == then else None
    return now[-1][0] if now and now[-1][1] == legislature else None


def _text(sel) -> str:
    return " ".join(" ".join(sel.css("::text").getall()).split())


def parse_member_page(response, session_id: str) -> dict | None:
    """The member's name and title, the session the page shows (its list's entry for the URL's session) and the
    committee assignments."""
    name = " ".join((response.css("div.two-thirds h3::text").get() or "").split())  # not its "Sponsored Bills" link
    sessions = {o.attrib.get("value"): _text(o) for o in response.css("option[value]")}
    session_id = session_id or response.css("option[selected]::attr(value)").get() or ""
    assignments = [
        {
            "committee": _text(row.css("td:nth-child(1)")),
            "position": _text(row.css("td:nth-child(2)")),
            "committee_id": (
                re.search(r"commid=(\d+)", row.css("td:nth-child(1) a::attr(href)").get() or "", re.I) or [None, None]
            )[1],
        }
        for row in response.css("table#committee-table tbody tr")
    ]
    if not name:
        return None
    return {
        "name": name,
        "session_id": session_id or None,
        "title": _text(response.css("div.two-thirds h5")) or None,
        "session": re.sub(r"^\d{4}\s*-\s*", "", sessions.get(session_id, "")) or None,
        "assignments": [a for a in assignments if a["committee"]],
    }


class MemberCommitteesWaybackSpider(scrapy.Spider):
    name = "member_committees_wayback"
    allowed_domains = ["web.archive.org"]
    custom_settings = {
        "DOWNLOAD_DELAY": 3,
        "DOWNLOAD_DELAY_JITTER": 0,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
        "DOWNLOAD_TIMEOUT": 300,
        "RETRY_TIMES": 5,
        "RETRY_HTTP_CODES": [500, 502, 503, 504, 522, 524, 408],  # not 429: asked to slow down, not retried
    }

    def __init__(self, legislatures: str | None = None, **kw):
        super().__init__(**kw)
        self.legislatures = [int(x) for x in legislatures.split(",")] if legislatures else list(LEGISLATURES)

    async def start(self):
        for chamber, prefixes in CHAMBERS.items():
            for prefix in prefixes:
                yield Request(
                    cdx_url(prefix, matchType="prefix", **{"from": "2017"}),
                    callback=self.parse_cdx,
                    cb_kwargs={"chamber": chamber},
                    dont_filter=True,
                )

    def parse_cdx(self, response, chamber: str):
        latest: dict[tuple[str, str, str], dict] = {}  # (legislature, session, legislator) -> the latest capture
        for row in cdx_rows(response):
            m = _Q.search(html.unescape(row["original"]))
            if not m or int(m.group(1)) not in self.legislatures:
                continue
            sid = m.group(2) or current_session(row["timestamp"], int(m.group(1)))
            if sid is None:
                continue
            key = (m.group(1), sid, m.group(3))
            row = {**row, "dated": not m.group(2)}
            rank = lambda r: (not r["dated"], r["timestamp"])  # a page asked for the session first, then the latest
            if key not in latest or rank(row) > rank(latest[key]):
                latest[key] = row
        self.logger.info("%s: %d member-sessions", chamber, len(latest))
        for (leg, sid, lid), row in sorted(latest.items()):
            yield Request(
                snapshot_url(row["timestamp"], row["original"]),
                callback=self.parse_page,
                cb_kwargs={
                    "chamber": chamber,
                    "legislature": int(leg),
                    "session_id": sid,
                    "legislator_id": lid,
                    "timestamp": row["timestamp"],
                    "original": row["original"],
                    "dated": row["dated"],
                },
            )

    def parse_page(
        self,
        response,
        chamber: str,
        legislature: int,
        session_id: str,
        legislator_id: str,
        timestamp: str,
        original: str,
        dated: bool = False,
    ):
        got = parse_member_page(response, session_id)
        if got:
            yield {
                "chamber": chamber,
                "legislature": legislature,
                "legislator_id": legislator_id,
                "timestamp": timestamp,
                "original": original,
                **({"session_from": "capture date"} if dated else {}),
                "wayback_url": page_url(timestamp, original),
                **got,
            }
