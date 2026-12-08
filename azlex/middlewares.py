"""Downloader middleware: what the HTTP cache must not keep.

The cache (``settings.HTTPCACHE_*``) is the raw-bytes archive of what does not change: a section's page, a capture.
A listing does change: robots.txt, the Wayback Machine's CDX listings (new captures appear), azleg.gov's title
index and title listings (a section added or repealed). Those are fetched fresh every run.

A CDX listing that comes back as an HTML page (the Wayback Machine's "Temporarily Offline" notice, served with
status 200) is not a listing: it is dropped with an error and counted (``cdx/not_a_listing``), so no callback reads
an outage as "no captures".
"""

from __future__ import annotations

import datetime as dt
import re

from scrapy.exceptions import IgnoreRequest

_CDX = re.compile(r"/cdx/search/cdx\b")
# anchored to the scheme and host: a Wayback capture of an azleg.gov listing (web.archive.org/web/<ts>/https://www.azleg.gov/
# arsDetail/...) is a fixed copy and is cached; only azleg.gov's own listing changes
_FRESH = re.compile(
    r"^https?://[^/]+/robots\.txt$|^https?://web\.archive\.org/cdx/search/cdx\b"
    r"|^https?://(?:www\.)?azleg\.gov/arstitle/?$|^https?://(?:www\.)?azleg\.gov/arsDetail\b"
    # the chambers' journal listings (a new journal is posted), the Secretary of State's election pages and candidate
    # files (filings change until the election), and a Wayback "latest capture" address (web/2id_/: a newer one comes)
    r"|^https?://(?:www\.)?azsenate\.gov/senate-journals/?$|^https?://(?:www\.)?azhouse\.gov/house-journal/?$"
    r"|^https?://web\.archive\.org/web/2id_/",
    re.I,
)
# the Secretary of State's election pages and candidate files change until the election: fresh for this year's and last
# year's elections only (an earlier year's 139 pages, 1998-2016, are fixed: fetched again every run, about 12 minutes)
_SOS_ELECTION = re.compile(
    r"^https?://apps\.azsos\.gov/election/(\d{4})/.*(?:electioninformation\.htm|candidate[^/]*|writein[^/]*|write-in[^/]*"
    r"|withdrawn[^/]*|fulllisting[^/]*)$",
    re.I,
)


def _fresh(url: str) -> bool:
    if _FRESH.search(url):
        return True
    m = _SOS_ELECTION.search(url)
    return bool(m) and int(m[1]) >= dt.date.today().year - 1


class FreshListingsMiddleware:
    """Marks a listing's request ``dont_cache``: it is neither served from nor stored in the cache."""

    def process_request(self, request, spider=None):
        if _fresh(request.url.split("#")[0]):
            request.meta["dont_cache"] = True
        return None

    def process_response(self, request, response, spider=None):
        if _CDX.search(request.url) and not_a_listing(response.body):
            if spider is not None:
                spider.logger.error("CDX gave an HTML page, not a listing (Wayback offline?): %s", request.url)
                if getattr(spider, "crawler", None) and spider.crawler.stats:
                    spider.crawler.stats.inc_value("cdx/not_a_listing")
            raise IgnoreRequest(f"CDX not a listing: {request.url}")
        return response


def not_a_listing(body: bytes) -> bool:
    """Whether a CDX response is an HTML page ("Temporarily Offline") rather than lines or JSON."""
    head = body[:2048].lstrip().lower()
    return head.startswith((b"<!doctype", b"<html")) or b"<html" in head[:500] or b"temporarily offline" in head


class IgnoredStatusPolicy:
    """The cache's policy: a stored response is used, as with Scrapy's DummyPolicy, except one whose status the settings'
    HTTPCACHE_IGNORE_HTTP_CODES now ignore (a 404 stored before 404 was ignored replayed forever: six of laws_live's
    pages), which is fetched again."""

    def __init__(self, settings):
        from scrapy.extensions.httpcache import DummyPolicy

        self._dummy = DummyPolicy(settings)
        self.ignore = {int(x) for x in settings.getlist("HTTPCACHE_IGNORE_HTTP_CODES")}  # "-s" gives strings

    def should_cache_request(self, request):
        return self._dummy.should_cache_request(request)

    def should_cache_response(self, response, request):
        return self._dummy.should_cache_response(response, request)

    def is_cached_response_fresh(self, cachedresponse, request):
        return cachedresponse.status not in self.ignore

    def is_cached_response_valid(self, cachedresponse, response, request):
        # asked after the fetch a stale response caused: an ignored status gives way to the new response (True kept the
        # stored 404 and threw the new page away, so each run fetched again and still replayed the 404)
        return cachedresponse.status not in self.ignore
