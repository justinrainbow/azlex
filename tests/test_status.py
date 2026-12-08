import datetime as dt
import json

from azlex_tools import status
from azlex_tools.ocr.azmemory_ingest import classify_all

NOW = dt.datetime(2026, 10, 27, 12, 0, 0)


def _write(p, text):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    return p


def _root(tmp_path):
    root = tmp_path / "checkout"
    _write(
        root / "ars_live.log",
        "\n".join(
            [
                "2026-10-22 12:10:50 [scrapy.extensions.logstats] INFO: Crawled 4078 pages (at 1 pages/min), scraped 4000 items (at 1 items/min)",
                "2026-10-22 12:14:50 [scrapy.extensions.logstats] INFO: Crawled 4079 pages (at 0 pages/min), scraped 4001 items (at 0 items/min)",
                "2026-10-22 12:14:54 [scrapy.core.engine] INFO: Spider closed (shutdown)",
            ]
        )
        + "\n",
    )
    _write(
        root / "data/research/ars_refresh/refresh.log",
        "\n".join(
            [
                "2026-10-27 11:00:00 [scrapy.utils.log] INFO: Scrapy started",
                "2026-10-27 11:30:00 [scrapy.extensions.logstats] INFO: Crawled 15 pages (at 0 pages/min), scraped 14 items (at 0 items/min)",
                "2026-10-27 11:59:00 [scrapy.extensions.logstats] INFO: Crawled 15 pages (at 0 pages/min), scraped 14 items (at 0 items/min)",
            ]
        )
        + "\n",
    )
    _write(root / "data/research/refresh_list.txt", "13-4517\n13-4518\n")
    index = {
        "kind": "index",
        "title": 13,
        "source_url": "https://www.azleg.gov/arsDetail/?title=13",
        "chapters": [
            {"number": "36", "articles": [{"number": "1", "sections": [{"number": "13-4517"}, {"number": "13-4518"}]}]},
            {"number": "37", "sections": [{"number": "13-4601"}]},
        ],
    }
    lines = [
        index,
        {"kind": "section", "title": 13, "section": "13-4517", "fetched_at": "2026-10-27T18:10:00Z"},
        {"kind": "section", "title": 13, "section": "13-4517", "fetched_at": "2026-10-20T00:00:00Z"},
        {"kind": "section", "title": 13, "section": "13-4601", "fetched_at": "2026-10-21T00:00:00Z"},
    ]
    _write(root / "data/feeds/ars_live.jsonl", "\n".join(json.dumps(r) for r in lines) + '\n{"kind": "sec')  # half-written
    title = "Session laws, State of Arizona, 1912, First Legislature, Regular Session"
    _write(root / "data/azmemory/manifest.json", json.dumps({"items": [{"node_id": "20949", "title": title}]}))
    vol = root / "ars" / classify_all({"20949": title})["20949"].rel_dir
    for i in (1, 2):
        _write(vol / "pages" / f"p000{i}.md", "")
        _write(root / f"data/azmemory/ocr/20949/p000{i}.json", "{}")
    _write(root / "data/azmemory/ocr/20949/p0001.prev.json", "{}")  # an earlier reading is not a page
    _write(root / "dist/_build_10271301.log", "dist/MANIFEST.json: written\n")
    _write(root / "dist/_probe_202610240535.txt", "x: ch 1-2\nTOTAL {'found': 10, 'gaps': 2, 'dups': 3}\n")
    _write(root / "dist/_probe_202610230117.txt", "TOTAL {'found': 9, 'gaps': 4, 'dups': 5}\n")
    _write(root / "dist/_probe_control_after.txt", "TOTAL {'found': 1, 'gaps': 0, 'dups': 0}\n")
    _write(root / "dist/_probe7.txt", "TOTAL {'found': 1, 'gaps': 0, 'dups': 0}\n")
    _write(root / "dist/MANIFEST.json", json.dumps({"stats": {"built_at": "2026-10-27T20:29:17+00:00"}}))
    return root


PS = """\
  101 01:00:00 uv run scrapy crawl ars_live -a only=data/research/refresh_list.txt -s LOG_FILE=data/research/ars_refresh/refresh.log
  102 01:00:00 /x/.venv/bin/python /x/.venv/bin/scrapy crawl ars_live -a only=data/research/refresh_list.txt -s LOG_FILE=data/research/ars_refresh/refresh.log
  201 00:05:00 uv run scrapy runspider scripts/spiders/journals.py -a session=52leg/1R -O out.jsonl
  202 00:05:00 /x/.venv/bin/python /x/.venv/bin/scrapy runspider scripts/spiders/journals.py -a session=52leg/1R -O out.jsonl
  301 00:00:01 grep scrapy
"""


def test_spiders_are_counted_once_per_uv_parent():
    found = status.spiders(status.ps_rows(PS))
    assert [(s["pid"], s["kind"], s["name"]) for s in found] == [
        (101, "crawl", "ars_live"),
        (201, "runspider", "scripts/spiders/journals.py"),
    ]
    assert found[0]["args"] == {"only": "data/research/refresh_list.txt"} and found[1]["output"] == "out.jsonl"


def test_status_reads_crawls_feed_ocr_and_builds(tmp_path):
    r = status.status(_root(tmp_path), ps_text=PS, now=NOW)
    live, refresh = r["crawls"]["ars_live"], r["crawls"]["ars_refresh"]
    assert not live["running"] and live["log"]["state"] == "interrupted" and live["log"]["pages"] == 4079
    # the refresh's count has sat at 15 since 11:30, over ten minutes: stalled
    assert (
        refresh["running"] and refresh["log"]["state"] == "stalled" and refresh["log"]["unchanged_since"] == "2026-10-27T11:30:00"
    )
    assert {a["crawl"] for a in r["alerts"] if "crawl" in a} == {"ars_live", "ars_refresh"}
    feed = live["feed"]
    assert (feed["sections_listed"], feed["sections_fetched"], feed["titles_complete"]) == (3, 2, 0)
    assert feed["newest"]["section"] == "13-4517" and feed["refresh"]["listed"] == 2
    assert [s["name"] for s in r["processes"]["spiders"]] == ["scripts/spiders/journals.py"]
    assert r["ocr"] == {**r["ocr"], "volumes": 1, "volumes_complete": 1, "pages": 2, "pages_cached": 2, "not_split": ["20949"]}
    b = r["builds"]
    assert [p["name"] for p in b["probes"]] == ["_probe_202610230117.txt", "_probe_202610240535.txt"]
    assert b["probes"][-1]["total"]["gaps"] == 2 and not b["latest_log"]["failed"]
    assert b["index_built_at"] == "2026-10-27T20:29:17+00:00"


def test_an_empty_root_reports_nothing_rather_than_failing(tmp_path):
    r = status.status(tmp_path, ps_text="", now=NOW)
    assert r["ocr"] is None and r["builds"] is None and r["feeds"] == [] and r["alerts"] == []
    assert all(c["log"] is None and not c["running"] for c in r["crawls"].values())
    json.dumps(r)  # serialisable as is
