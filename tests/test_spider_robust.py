"""Spider robustness."""

import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "spiders"))

from azlex.middlewares import not_a_listing  # noqa: E402
from azlex_tools.safepath import inside  # noqa: E402


def test_a_decoded_name_never_writes_outside_its_folder(tmp_path):
    assert inside(tmp_path, tmp_path / "files" / "2023-11" / "AFR23.pdf") == tmp_path / "files" / "2023-11" / "AFR23.pdf"
    for bad in ("../x.pdf", "files/../../x.pdf", "/etc/passwd"):
        with pytest.raises(ValueError):
            inside(tmp_path, tmp_path / bad)


def test_an_html_page_is_not_a_cdx_listing():
    assert not_a_listing(b"<!DOCTYPE html>\n<html><head><title>Internet Archive: Temporarily Offline</title>")
    assert not not_a_listing(b"20190101000000 http://www.azleg.gov/x 200\n")
    assert not not_a_listing(b'[["timestamp","original"]]') and not not_a_listing(b"")


def test_www_azsos_gov_canvasses_come_from_the_wayback_machine_only(tmp_path):
    import sos_canvass

    (tmp_path / "cdx").mkdir()
    (tmp_path / "cdx" / "apps_election.txt").write_text(
        "20230101000000 https://apps.azsos.gov/election/2022/2022_general_state_canvass.pdf application/pdf 200 X 1\n"
    )
    (tmp_path / "cdx" / "azsos_docs.txt").write_text(
        "20241201000000 https://azsos.gov/sites/default/files/docs/2024_General_Canvass.pdf application/pdf 200 X 1\n"
        "20240801000000 https://www.azsos.gov/sites/default/files/docs/2024_Primary_Canvass.pdf application/pdf 302 X 1\n"
    )
    sp = sos_canvass.SosCanvassSpider(root=str(tmp_path))

    async def urls():
        return [r.url async for r in sp.start()]

    got = asyncio.run(urls())
    assert "https://apps.azsos.gov/election/2022/2022_general_state_canvass.pdf" in got
    assert any(u.startswith("https://web.archive.org/web/20241201000000id_/") for u in got)
    assert not [u for u in got if "azsos.gov/sites" in u and not u.startswith("https://web.archive.org/")]
    assert "web.archive.org" in sp.allowed_domains and "azsos.gov" not in sp.allowed_domains


def test_member_pages_after_the_known_sessions_are_kept():
    import member_committees_wayback as m

    assert m.current_session("20260301000000", 57) == "130"
    assert m.current_session("20270201000000", 58) == ""  # its id read from the page
    assert m.current_session("20270201000000", 57) is None  # the page shows the 2027 session, not 57's
    assert max(m.LEGISLATURES) >= 57


def test_a_cdx_listing_is_saved_one_capture_a_line():
    import cdx_listing

    body = (
        b'[["timestamp","original","mimetype","statuscode","digest","length"],'
        b'["20140501000000","https://www.azleg.gov/ccamendments/51LEG/2R/h.2703JK10.DOC.htm","text/html","200","X","9"]]'
    )
    assert cdx_listing.lines(body) == [
        "20140501000000 https://www.azleg.gov/ccamendments/51LEG/2R/h.2703JK10.DOC.htm text/html 200 X 9"
    ]
    assert "matchType=prefix" in cdx_listing.listing_url("azleg.gov/ccamendments/")


def test_the_wayback_addresses_are_as_the_spiders_built_them():
    from azlex.wayback import capture_url, page_url

    assert capture_url("20140501000000", "http://www.azleg.gov/x.htm") == (
        "https://web.archive.org/web/20140501000000id_/http://www.azleg.gov/x.htm")  # fmt: skip
    assert (
        page_url("20140501000000", "http://www.azleg.gov/x.htm")
        == "https://web.archive.org/web/20140501000000/http://www.azleg.gov/x.htm"
    )


def test_only_the_live_listings_skip_the_cache():
    from azlex.middlewares import _FRESH

    fresh = ["https://www.azleg.gov/arsDetail/?title=13", "https://www.azleg.gov/arstitle/", "https://www.azleg.gov/robots.txt",
             "https://web.archive.org/cdx/search/cdx?url=azleg.gov/ars/"]  # fmt: skip
    kept = ["https://web.archive.org/web/20190101000000id_/https://www.azleg.gov/arsDetail/?title=13",
            "https://web.archive.org/web/20190101000000/https://www.azleg.gov/arstitle/",
            "https://www.azleg.gov/ars/13/03601.htm"]  # fmt: skip
    assert all(_FRESH.search(u) for u in fresh) and not any(_FRESH.search(u) for u in kept)


def test_changing_listings_are_fetched_fresh_and_ignored_statuses_refetched():
    import datetime as dt

    from scrapy.http import Request, Response
    from scrapy.settings import Settings

    from azlex.middlewares import IgnoredStatusPolicy, _fresh

    y = dt.date.today().year
    for u in ("https://www.azsenate.gov/senate-journals/", "https://www.azhouse.gov/house-journal/",
              f"https://apps.azsos.gov/election/{y}/ge/electioninformation.htm",
              f"https://apps.azsos.gov/election/{y - 1}/ge/candidates.csv", "https://web.archive.org/web/2id_/https://x"):  # fmt: skip
        assert _fresh(u), u
    # an earlier year's election pages are fixed: served from the cache
    assert not _fresh("https://apps.azsos.gov/election/2010/ge/candidates.csv")
    assert not _fresh("https://web.archive.org/web/20240101000000id_/https://apps.azsos.gov/election/2024/ge/candidates.csv")
    policy = IgnoredStatusPolicy(Settings({"HTTPCACHE_IGNORE_HTTP_CODES": [404, 500]}))
    req = Request("https://www.azleg.gov/x")
    assert not policy.is_cached_response_fresh(Response(req.url, status=404), req)
    assert policy.is_cached_response_fresh(Response(req.url, status=200), req)


def test_a_stored_ignored_status_gives_way_to_the_new_response(tmp_path):
    from scrapy import Spider
    from scrapy.downloadermiddlewares.httpcache import HttpCacheMiddleware
    from scrapy.http import Request, Response
    from scrapy.utils.test import get_crawler

    class S(Spider):
        name = "s"

    settings = {
        "HTTPCACHE_ENABLED": True,
        "HTTPCACHE_DIR": str(tmp_path),
        "HTTPCACHE_EXPIRATION_SECS": 0,
        "HTTPCACHE_STORAGE": "scrapy.extensions.httpcache.FilesystemCacheStorage",
        "HTTPCACHE_IGNORE_HTTP_CODES": ["404"],
    }  # fmt: skip  (as -s gives it: a string)

    def mw(policy):
        c = get_crawler(S, {**settings, "HTTPCACHE_POLICY": policy})
        c.spider = c._create_spider()
        m = HttpCacheMiddleware.from_crawler(c)
        m.spider_opened(c.spider)
        return m, c.spider

    req = Request("https://www.azleg.gov/x")
    m, sp = mw("scrapy.extensions.httpcache.DummyPolicy")  # an older run stored the 404
    m.storage.store_response(sp, req, Response(req.url, status=404, body=b"old 404"))
    m, sp = mw("azlex.middlewares.IgnoredStatusPolicy")
    r = Request(req.url)
    assert m.process_request(r) is None  # fetched, not served from the cache
    out = m.process_response(r, Response(r.url, status=200, body=b"new page", request=r))
    assert isinstance(out, Response) and out.status == 200 and out.body == b"new page"
