def test_a_shorter_listing_is_not_written_over_a_saved_one(tmp_path):
    import importlib.util
    import json
    from pathlib import Path

    from scrapy.http import TextResponse

    spec = importlib.util.spec_from_file_location("cdx_listing", Path("scripts/spiders/cdx_listing.py"))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = tmp_path / "l.txt"
    out.write_text("1 a text/html 200 x 1\n2 b text/html 200 y 1\n")
    body = json.dumps([["timestamp", "original", "mimetype", "statuscode", "digest", "length"]]).encode()
    resp = TextResponse(url=mod.listing_url("p"), body=body, encoding="utf-8")
    spider = mod.CdxListingSpider(prefix="p", out=str(out))
    spider.save(resp)
    assert len(out.read_text().splitlines()) == 2
    spider.replace = True
    spider.save(resp)
    assert out.read_text() == ""
