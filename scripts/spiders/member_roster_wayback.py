"""azleg.gov's member roster (``MemberRoster/?body=H``, ``?body=S``) as the Wayback Machine captured it during a session.

The roster lists each chamber's members as they stand: name (a leader's office after it, "Julie Willoughby -- Majority
Whip"), district, party, and for a member who left, the date in place of the contact cells ("Joseph Chaplik 3 R
Resigned on 3/2 to run for Congress"). A session with no Session Laws volume and no journal yet has no other roster;
``azlex_tools.people.member_roster`` turns the captures into its ``members.md``.

A capture shows the session its session list has selected, which is not always the current one (a 2026-10-15 capture
of ``?body=S`` shows the 54th Legislature's 2020 session): each capture is read and keeps the session it shows. The
chamber is the members' links' (``House/House-member/?legislature=57&session=130&legislator=2419``). Each capture
since the session convened is fetched, so the first that shows a new member bounds the day they took the seat.

web.archive.org asks for one request every 3 s. The spider lives outside ``azlex/spiders`` and runs on its own:

    uv run scrapy runspider scripts/spiders/member_roster_wayback.py -a since=20260112 \
        -O data/research/wayback/member_roster.jsonl
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import scrapy
from scrapy import Request

from azlex.spiders.ars_wayback import cdx_rows, cdx_url, snapshot_url
from azlex.wayback import page_url

PREFIX = "www.azleg.gov/MemberRoster/"
RAW = Path("data/research/wayback/member_roster")
# the roster itself: no query, or only the chamber ("?body=h" too); not the tracking-link variants
_PLAIN = re.compile(r"^https?://(?:www\.)?azleg\.gov/memberroster/?(?:\?body=[hs])?$", re.I)
_MEMBER = re.compile(r"/(House|Senate)/\1-member/\?legislature=(\d+)&session=(\d+)&legislator=(\d+)", re.I)


def _text(sel) -> str:
    return " ".join(" ".join(sel.css("::text").getall()).split())


def parse_roster(response) -> dict:
    """The session the capture shows and its members: chamber, name, role, district, party, legislator id, and the
    note a member who left has in place of the contact cells."""
    picked = response.css("select#SessionControl option[selected]")  # not marked on every capture: each row's link has it
    rows = []
    for tr in response.css("table tr"):
        cells = tr.css("td")
        link = cells[0].css("a::attr(href)").get() if cells else None
        m = _MEMBER.search(link or "")
        if not m:
            continue
        a = cells[0].css("a")
        rows.append(
            {
                "chamber": m.group(1).lower(),
                "legislature": int(m.group(2)),
                "session_id": m.group(3),
                "legislator_id": m.group(4),
                "name": " ".join(" ".join(a.xpath("text()").getall()).split()),
                "role": re.sub(r"^\s*--\s*", "", _text(a.css("strong"))) or None,
                "district": _text(cells[1]) if len(cells) > 1 else None,
                "party": _text(cells[2]) if len(cells) > 2 else None,
                # "Resigned on 3/2 to run for Congress": the cells after the party, when they are not contact details
                "note": " ".join(t for t in (_text(c) for c in cells[3:]) if t and not re.match(r"Email:|Room |\(\d{3}\)", t))
                or None,
            }
        )
    return {
        "session_id": picked.attrib.get("value") if picked else None,
        "session": re.sub(r"^\d{4}\s*-\s*", "", _text(picked)) if picked else None,
        "members": rows,
    }


class MemberRosterWaybackSpider(scrapy.Spider):
    name = "member_roster_wayback"
    allowed_domains = ["web.archive.org"]
    custom_settings = {
        "DOWNLOAD_DELAY": 3,
        "DOWNLOAD_DELAY_JITTER": 0,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
        "DOWNLOAD_TIMEOUT": 300,
        "RETRY_TIMES": 5,
        "RETRY_HTTP_CODES": [500, 502, 503, 504, 522, 524, 408],  # not 429: asked to slow down, not retried
    }

    def __init__(self, since: str = "20260112", **kw):
        super().__init__(**kw)
        self.since = since

    async def start(self):
        yield Request(cdx_url(PREFIX, matchType="prefix", **{"from": self.since}), callback=self.parse_cdx, dont_filter=True)

    def parse_cdx(self, response):
        rows = [r for r in cdx_rows(response) if _PLAIN.match(r["original"]) and "html" in r.get("mimetype", "html")]
        self.logger.info("%d roster captures since %s", len(rows), self.since)
        for row in sorted(rows, key=lambda r: r["timestamp"]):
            yield Request(
                snapshot_url(row["timestamp"], row["original"]),
                callback=self.parse_page,
                cb_kwargs={"timestamp": row["timestamp"], "original": row["original"]},
            )

    def parse_page(self, response, timestamp: str, original: str):
        RAW.mkdir(parents=True, exist_ok=True)
        raw = RAW / f"{timestamp}-{hashlib.sha1(original.encode()).hexdigest()[:8]}.html"
        raw.write_bytes(response.body)
        got = parse_roster(response)
        yield {
            "timestamp": timestamp,
            "original": original,
            "wayback_url": page_url(timestamp, original),
            "sha256": hashlib.sha256(response.body).hexdigest(),
            "raw": str(raw),
            **got,
        }
