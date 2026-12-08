"""The diagnostic scripts' pure parts, on synthetic data (no OCR run)."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from azlex_tools import frontmatter

SCRIPTS = Path(__file__).parent.parent / "scripts"


def _load(name):
    (path,) = SCRIPTS.glob(f"*/{name}.py")
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _volume(tmp_path: Path) -> Path:
    vol = tmp_path / "session-laws"
    pages = {
        1: "CHAPTER 1\nAN ACT\nSection 1. a\n",
        2: "CHAPTER 2\nAN ACT\nSection 1. b\n",
        3: "CHAP TER 3\nSENATE BILL 1\nSection 1. c\n",
        4: "CHAPTER 4\nSection 1. d\n",
        5: "HOUSE CONCURRENT RESOLUTION 2001\nSection 1. e\n",
        6: "PROPOSITION 201\nOFFICIAL TITLE\nSection 1. f\n",
    }
    for n, text in pages.items():
        frontmatter.write_if_changed(vol / "pages" / f"p{n:04d}.md", frontmatter.dump({"page": n}) + "\n" + text)
    for ch, pg in ((1, 1), (2, 2), (4, 4)):
        frontmatter.write_if_changed(
            vol / "sections" / f"chapter-{ch}" / "chapter.md",
            frontmatter.dump({"chapter": str(ch), "pages": [pg]}) + f"\nCHAPTER {ch}\n",
        )
        frontmatter.write_if_changed(
            vol / "sections" / f"chapter-{ch}" / "section-1.md",
            frontmatter.dump({"chapter": str(ch), "section": "1", "pages": [pg]}) + "\nSection 1.\n",
        )
    frontmatter.write_if_changed(
        vol / "sections" / "hcr-2001" / "section-1.md", frontmatter.dump({"section": "1", "pages": [5]}) + "\nSection 1. e\n"
    )
    frontmatter.write_if_changed(
        vol / "sections" / "hcr-2001" / "section-1-p0006.md",
        frontmatter.dump({"section": "1", "pages": [6]}) + "\nSection 1. f\n",
    )
    return vol


def test_gap_diag_reports_gaps_and_duplicates(tmp_path):
    gd = _load("gap_diag")
    vol = _volume(tmp_path)
    assert gd.chapter_pages(vol) == {1: 1, 2: 2, 4: 4}
    assert gd.gaps_of(gd.chapter_pages(vol)) == [3]
    ((g, lo, hi, hits),) = gd.gap_report(vol, [3])
    assert (g, lo, hi) == (3, 2, 4) and any("CHAP TER 3" in h for h in hits)
    dups = gd.dup_report(vol)
    assert dups[0][0] == "hcr-2001" and dups[0][1] == 6 and "PROPOSITION 201" in dups[0][2]
    assert gd.main([str(vol)]) == 0 and gd.main([str(vol), "--dups"]) == 0


def test_ocr_experiment_scores_and_summary():
    oe = _load("ocr_experiment")
    good = "Section 13-105, Arizona Revised Statutes, is amended to read:\n13-105. Definitions\n"
    bad = "Section l3-105, Anzona Ravised Statutes, 1s amended to read:\n"
    results = {("v", 1, "base"): (bad, 80.0), ("v", 1, "words"): (good, 91.0)}
    s = oe.summarise(results)
    assert s["base"]["garble"] == 3 and s["words"]["garble"] == 0  # Anzona, Ravised, "1s amended"
    assert s["base"]["secnum"] == 0 and s["words"]["secnum"] == 2
    assert s["words"]["good"] == 2 and s["words"]["mean_conf"] == 91.0
    diffs = oe.line_differences(results, [("v", 1)], "words")
    assert diffs and "Anzona" in diffs[0] and "words" in diffs[0]
    assert "words" in oe.VARIANTS and oe.VARIANTS["base"] == []


def test_probe_split_accepts_comma_joined_ids(tmp_path, capsys, monkeypatch):
    probe_split = _load("probe_split")
    vol = _volume(tmp_path)
    monkeypatch.setattr(probe_split, "volume_dirs", lambda args: [Path(a) for a in args])
    assert probe_split.main([f"{vol},{vol}", "-v"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 3 and lines[-1].startswith("TOTAL")


def test_session_dates_from_certificates_and_title_pages():
    import datetime as dt

    sd = _load("session_dates")
    # Laws 1931: "the 14th day of March" and a colon after the ordinal
    (r,) = sd.readings(
        "That the Regular Session of the Tenth: Legis- lature of the State of Arizona was convened at the Capitol, "
        "in the City of Phoenix, January 12, 1931, and adjourned sine die on the 14th day of March, 1931."
    )
    assert (r["legislature"], r["n"], r["kind"], r["convened"], r["sine_die"]) == (
        10,
        0,
        "regular",
        dt.date(1931, 1, 12),
        dt.date(1931, 3, 14),
    )
    # Laws 2013 prints "Fiftieth" for the 51st: the legislature follows from the year
    (r,) = sd.readings(
        "The First Regular Session of the Fiftieth Legislature of the State of Arizona convened at the Capitol in the "
        "City of Phoenix, January 14, 2013 and was adjourned sine die on June 14, 2013."
    )
    assert (r["legislature"], r["printed_legislature"], r["n"]) == (51, 50, 1)
    # Laws 1921's title page; Laws 2010's "January 1]" and "Apri]"
    (r,) = sd.readings(
        "OF THE Regular Session OF THE Fifth Legislature OF THE STATE OF ARIZONA Session Began January 10, 1921 "
        "Session Adjourned March 10, 1921"
    )
    assert (r["legislature"], r["convened"], r["sine_die"]) == (5, dt.date(1921, 1, 10), dt.date(1921, 3, 10))
    (r,) = sd.readings(
        "The Second Regular Session of the Forty-ninth Legislature of the State of Arizona convened at the Capitol "
        "in the City of Phoenix, January 1], 2010 and was adjourned sine die on Apri] 29, 2010."
    )
    assert (r["convened"], r["sine_die"]) == (dt.date(2010, 1, 11), dt.date(2010, 4, 29))
    # a sine die years after convening is a misread year
    (r,) = sd.readings(
        "The Second Special Session of the Forty-first Legislature convened at the Capitol in the City of Phoenix, "
        "March 11, 1993 and was adjourned sine die on March 16, 1998."
    )
    assert r["sine_die"] is None


def test_session_dates_read_1912s_title_page_and_settle_by_two_readers():
    import datetime as dt

    sd = _load("session_dates")
    # Laws 1912: the day in words, the year after "A.D.", OCR's "E'GHTEENTH" and "i912"
    (r,) = sd.readings(
        "REGULAR SESSION FIRST LEGISLATURE OF THE STATE OF ARIZONA SESSION BEGUN ON THE E'GHTEENTH DAY OF MARCH, "
        "A.D. 1912, AND ENDED ON THE EIGHTEENTH DAY OF MAY, A. D. i912"
    )
    assert (r["legislature"], r["kind"], r["convened"], r["sine_die"]) == (
        1,
        "regular",
        dt.date(1912, 3, 18),
        dt.date(1912, 5, 18),
    )
    c, a, b = dt.date(1917, 1, 8), dt.date(1917, 3, 8), dt.date(1917, 3, 3)
    # the OCR alone: every reading must agree
    assert sd.settled([{"convened": c, "sine_die": None, "reader": "ocr"}]) is None
    # with vision-model readings: a date two readers give, where no other date has two
    rs = [
        {"convened": c, "sine_die": None, "reader": "ocr"},
        {"convened": c, "sine_die": a, "reader": "glm-ocr"},
        {"convened": c, "sine_die": a, "reader": "deepseek-ocr-2"},
    ]
    assert sd.settled(rs) == (c, a)
    rs[2]["sine_die"] = b  # the two vision readers disagree and the OCR has none: not settled
    assert sd.settled(rs) is None


def test_session_dates_read_the_patterns_of_the_users_readings():
    # the title pages and certificates a human reviewer read from the review server (2026-11-15)
    import datetime as dt

    sd = _load("session_dates")
    got = lambda text: [(r["legislature"], r["n"], r["kind"], r["convened"], r["sine_die"]) for r in sd.readings(text)]
    d = dt.date
    # 1913: "began on the third day of February, A.D. 1913", "A.D, 1913"
    assert got("SECOND SPECIAL SESSION FIRST LEGISLATURE OF THE STATE OF ARIZONA SESSION BEGAN ON THE THIRD DAY OF "
               "FEBRUARY, A.D. 1913, AND ENDED ON THE SEVENTH DAY OF APRIL, A.D, 1913") == [(1, 2, "special", d(1913, 2, 3), d(1913, 4, 7))]  # fmt: skip
    # 1915: the day in words
    assert got("FIRST SPECIAL SESSION OF THE SECOND LEGISLATURE OF THE STATE OF ARIZONA Session Began April Twenty-Third, 1915. "
               "Session Adjourned May Twenty-Ninth, 1915.") == [(2, 1, "special", d(1915, 4, 23), d(1915, 5, 29))]  # fmt: skip
    # 1922: "April 15th. 1922", the legislature before the session
    assert got("Fifth Legislature OF THE STATE OF ARIZONA Special Session Session Began February 15th, 1922 Session Adjourned "
               "April 15th. 1922") == [(5, 0, "special", d(1922, 2, 15), d(1922, 4, 15))]  # fmt: skip
    # 1927: a reconvening is not a convening
    assert got("Eighth Legislature REGULAR SESSION 1927 Regular Session Convened January 10, 1927 Regular Session Recessed "
               "March 13 to March 18, 1927 Regular Session Reconvened Friday, March 18, 1927 Regular Session Adjourned "
               "Sine Die April 20, 1927") == [(8, 0, "regular", d(1927, 1, 10), d(1927, 4, 20))]  # fmt: skip
    # 1928: a weekday before the month
    assert got("Eighth Legislature Sixth Special Session Sixth Special Session convened at 8:30 P. M. December 31, 1928. "
               "Sixth Special Session adjourned sine die Tuesday January 1st, 1929, at 3:10 A. M.")[0][3:] == (d(1928, 12, 31), d(1929, 1, 1))  # fmt: skip
    # 1934: a bare range under the heading
    assert got("of the Eleventh Legislature Third Special Session of the State of Arizona November 26, 1934 - December 14, "
               "1934") == [(11, 3, "special", d(1934, 11, 26), d(1934, 12, 14))]  # fmt: skip
    # 1944: two sessions under one heading, each line naming its own
    assert [r[1] for r in got(
            "ACTS of the First and Second Special Sessions Sixteenth Legislature of the State of Arizona 1944 First "
            "Special Session Convened February 15, 1944 First Special Session Adjourned February 24, 1944 Second Special "
            "Session Convened February 25, 1944 Second Special Session Adjourned March 16, 1944"
        )
    ] == [1, 2]  # fmt: skip
    # 1978: one day for both, and the certificate's hours
    assert got("Thirty - Third Legislature FIRST SPECIAL SESSION Convened and Sine Die June 29, 1978") == [(33, 1, "special", d(1978, 6, 29), d(1978, 6, 29))]  # fmt: skip
    assert got("the First Special Session of the Thirty-third Legislature of the State of Arizona which convened at the State "
               "Capitol in the City of Phoenix at 10:00 a.m., June 29, 1978 and was adjourned sine die at 11:31 a.m. on June "
               "29, 1978.")[0][3:] == (d(1978, 6, 29), d(1978, 6, 29))  # fmt: skip


def test_the_review_server_refuses_another_sites_post_and_a_foreign_host():
    # a page from another site in the browser could post a reading credited to the reviewer
    import http.client
    import threading
    from http.server import ThreadingHTTPServer

    rs = _load("review_server")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), rs.Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:

        def ask(method, headers, body=""):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            c.request(method, "/page/20954/1", body=body, headers=headers)
            return c.getresponse().status

        here = {"Host": f"127.0.0.1:{port}", "Content-Type": "application/x-www-form-urlencoded"}
        assert ask("POST", {**here, "Origin": "https://evil.example"}, "text=x&checked=page") == 403
        assert ask("POST", here, "text=x&checked=page") == 403  # no token
        assert ask("GET", {"Host": "attacker.example:80"}) == 403  # DNS rebinding
    finally:
        srv.shutdown()


def test_the_review_servers_name_and_bill_queue_lists_shows_and_saves_and_the_answer_becomes_a_roster_correction(
    tmp_path, monkeypatch
):
    import http.client
    import threading
    import urllib.parse
    from http.server import ThreadingHTTPServer

    import pymupdf

    from azlex_tools.people import rosters

    rs, apply = _load("review_server"), _load("names_apply")
    pdfs = tmp_path / "files"
    pdfs.mkdir()
    for node, text in (("20970", "Cochise County D. A. Adam Bisbee"), ("282719", "SIGNED BY GOVERNOR")):
        doc = pymupdf.open()
        for _ in range(2):
            doc.new_page().insert_text((72, 100), text)
        doc.save(pdfs / f"{node}.pdf")
    names, bills = tmp_path / "names-queue.tsv", tmp_path / "bill-files-queue.tsv"
    cols = "item label person_key library_id library_name session chamber as_read node page".split()
    row = ["N01", "D. A. Adam / Adams", "adam-d-a-10-house", "10", "Adams, David Anderson"]
    names.write_text(
        "# a comment\n" + "\t".join(cols) + "\n"
        + "\t".join([*row, "10th-legislature-1st-regular-session", "house", "D. A. Adam", "20970", "1"]) + "\n"
        + "\t".join([*row, "11th-legislature-1st-regular-session", "house", "D. A. Adams", "20970", "2"]) + "\n"
    )  # fmt: skip
    bills.write_text(
        "item\tyear\tbill\tsession\tnode\tpage\tfile\tindex_reading\tquestion\n"
        "B1\t1980\tHB2343\t34th-legislature-2nd-regular-session\t282719\t1\thouse file\tsigned, no act\tWhich chapter?\n"
    )
    for k, v in {
        "QUEUE": tmp_path / "none.md", "DATES": tmp_path / "none2.md", "PAGES": tmp_path / "pages",
        "PDF": tmp_path / "nopdf", "JOURNALS": [], "DOWNLOADS": [pdfs], "CACHE": tmp_path / "cache",
        "NAMES": names, "NAME_ANSWERS": tmp_path / "names", "BILLS": bills, "BILL_ANSWERS": tmp_path / "bill-files",
    }.items():  # fmt: skip
        monkeypatch.setattr(rs, k, v)
    monkeypatch.delenv("AZLEX_DOWNLOADS", raising=False)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), rs.Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    here = {"Host": f"127.0.0.1:{port}", "Content-Type": "application/x-www-form-urlencoded"}

    def ask(method, path, body=""):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request(method, path, body=body, headers=here)
        r = c.getresponse()
        return r.status, r.read(), r.getheader("Location")

    try:
        status, body, _ = ask("GET", "/")
        assert status == 200 and b'href="/name/N01"' in body and b'href="/bill/B1"' in body and b"2 of 2 left" in body
        status, body, _ = ask("GET", "/name/N01")
        assert status == 200 and b"Adams, David Anderson" in body and body.count(b'class="hit"') == 2  # marked
        assert ask("GET", "/img/20970/1.png")[0] == 200
        status, body, _ = ask("GET", "/bill/B1?p=2")
        assert status == 200 and b"Which chapter?" in body and b"page 2 of 2" in body
        assert ask("GET", "/name/N09")[0] == 404
        form = {"how0": "typed", "name0": "D. A. Adams", "how1": "read", "name1": "D. A. Adams", "note": "plain s"}
        assert ask("POST", "/name/N01", urllib.parse.urlencode(form))[0] == 403  # no token
        status, _, to = ask("POST", "/name/N01", urllib.parse.urlencode({**form, "token": rs.TOKEN}))
        assert status == 303 and to == "/"
        status, _, to = ask("POST", "/bill/B1?p=2", urllib.parse.urlencode({"answer": "ch. 99", "token": rs.TOKEN}))
        assert status == 303 and "page: 2" in (tmp_path / "bill-files" / "B1.md").read_text()
        saved = (tmp_path / "names" / "N01.md").read_text()
        assert "read_by: a human reviewer" in saved and "note: plain s" in saved
        assert rs.saved_names("N01")[("10th-legislature-1st-regular-session", "house", "D. A. Adam")] == "D. A. Adams"
        assert b"0 of 2 left" in ask("GET", "/")[1]
        status, body, _ = ask("GET", "/name/N01")  # the answer shown again on the page
        assert b'value="D. A. Adams" spellcheck' in body and b'value="plain s"' in body
    finally:
        srv.shutdown()
    out = tmp_path / "name_slips.tsv"
    assert apply.main(["--answers", str(tmp_path / "names"), "--out", str(out)]) == 0
    slips = rosters.reviewed_slips(out)
    assert list(slips) == [("10th-legislature-1st-regular-session", "house", "D. A. Adam")]  # the row read alike: none
    printed, note = slips[("10th-legislature-1st-regular-session", "house", "D. A. Adam")]
    assert printed == "D. A. Adams" and note.startswith("OCR misread as D. A. Adam; the page (20970 p. 1) read by a human")
    monkeypatch.setattr(rosters, "REVIEWED_SLIPS", out)
    assert rosters.read_slip("10th-legislature-1st-regular-session", "house", "D. A. Adam") == (printed, note)
    assert rosters.read_slip("21st-legislature-1st-regular-session", "house", "Rlijah Allen")[0] == "Elijah Allen"


def test_the_review_servers_opinion_queue_pages_through_and_a_saved_page_becomes_the_opinion_s_text(tmp_path, monkeypatch):
    import http.client
    import threading
    import urllib.parse
    from http.server import ThreadingHTTPServer

    import pymupdf

    from azlex_tools import ag_opinions as ao

    rs, oq = _load("review_server"), _load("opinions_queue")
    # an item's OCR: page 1 read well, pages 2 and 3 poorly; a second item, citing nothing, poorer still
    ocr, pdfs = tmp_path / "ocr", tmp_path / "files"
    pdfs.mkdir()
    for node, pages in (("59001", [(91.0, "March 2, 1945 Dear Sir"), (55.0, "the fee fixed by § 43-5101 of the Codc"),
                                   (62.0, "Very truly yours")]),
                        ("59002", [(40.0, "illegible carbon")])):  # fmt: skip
        doc = pymupdf.open()
        for n, (conf, text) in enumerate(pages, 1):
            (ocr / node).mkdir(parents=True, exist_ok=True)
            (ocr / node / f"p{n:04d}.txt").write_text(text)
            (ocr / node / f"p{n:04d}.json").write_text(json.dumps({"confidence": conf}))
            doc.new_page().insert_text((72, 100), text)
        doc.save(pdfs / f"{node}.pdf")
    manifest = tmp_path / "manifest_node41.tsv"
    manifest.write_text(
        "node_id\ttitle\tcollection_path\turl\n"
        "59001\tArizona Attorney General Opinion 45-002\tAttorney General Opinions, 1944-1947, John L. Sullivan\t\n"
        "59002\tArizona Attorney General Opinion 45-003\tAttorney General Opinions, 1944-1947, John L. Sullivan\t\n"
    )
    monkeypatch.setattr(ao, "REVIEWED", tmp_path / "opinions")
    got = oq.rows(manifest, ocr)
    # the page of the opinion citing a statute first, though another page reads worse
    assert [(r["node"], r["page"]) for r in got] == [("59001", 2), ("59001", 3), ("59002", 1)]
    assert got[0]["cites"] == "AC1939 43-5101" and got[0]["number"] == "45-002"
    queue = tmp_path / "opinions-queue.tsv"
    monkeypatch.setattr(oq, "OUT", queue)
    monkeypatch.setenv("AZLEX_DOWNLOADS", str(tmp_path))
    monkeypatch.setenv("AZLEX_OCR", str(ocr))
    assert oq.main(["--out", str(queue)]) == 0
    for k, v in {
        "QUEUE": tmp_path / "none.md", "DATES": tmp_path / "none2.md", "PAGES": tmp_path / "pages", "PDF": tmp_path / "x",
        "JOURNALS": [], "DOWNLOADS": [pdfs], "CACHE": tmp_path / "cache", "NAMES": tmp_path / "n.tsv",
        "BILLS": tmp_path / "b.tsv", "OPINIONS": queue, "OPINION_ANSWERS": tmp_path / "opinions",
    }.items():  # fmt: skip
        monkeypatch.setattr(rs, k, v)
    monkeypatch.setattr(rs, "_VISION", {("59001", 3): {}})  # no vision readings here
    srv = ThreadingHTTPServer(("127.0.0.1", 0), rs.Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    here = {"Host": f"127.0.0.1:{port}", "Content-Type": "application/x-www-form-urlencoded"}

    def ask(method, path, body=""):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request(method, path, body=body, headers=here)
        r = c.getresponse()
        return r.status, r.read(), r.getheader("Location")

    try:
        status, body, _ = ask("GET", "/")
        assert status == 200 and b"3 of 3 left" in body and b'href="/opinion/59001/2"' in body
        status, body, _ = ask("GET", "/opinion/59001/2")
        assert status == 200 and b"Opinion 45-002" in body and b"AC1939 43-5101" in body and b"our Tesseract OCR" in body
        assert b'href="/opinion/59001/3" accesskey="n"' in body and b"previous" not in body
        assert b"of the Codc" in body and b'src="/img/59001/2.png"' in body
        assert ask("GET", "/opinion/59001/1")[0] == 404  # read well: not queued
        text = "the fee fixed by § 43-5102 of the Code"
        assert ask("POST", "/opinion/59001/2", urllib.parse.urlencode({"text": text}))[0] == 403  # no token
        status, _, to = ask("POST", "/opinion/59001/2", urllib.parse.urlencode({"text": text, "token": rs.TOKEN}))
        assert status == 303 and to == "/opinion/59001/3"
        saved = (tmp_path / "opinions" / "59001" / "p0002.md").read_text()
        assert "read_by: a human reviewer" in saved and "edited: true" in saved and saved.endswith(text + "\n")
        status, body, _ = ask("GET", "/")
        assert b"2 of 3 left" in body
        status, body, _ = ask("GET", "/opinion/59001/2")  # the saved reading shown again
        assert b"your saved reading" in body and b"43-5102" in body
    finally:
        srv.shutdown()
    # the index takes the saved page in place of the OCR, and reads the cites again from it
    (item,) = ao.load_amp(ao.read_manifest(manifest)[:1], ocr)
    assert item["reviewed_pages"] == [2] and item["low_pages"] == [3] and "43-5102" in item["text"]
    assert [s for s, _, _ in ao.cites(item)] == ["43-5102"]


@pytest.mark.slow
def test_every_queued_name_is_a_roster_row_as_read_slip_keys_it():
    # a correction keyed on another form of the name (the index's, not the members.md row's) would never apply
    from azlex_tools.people import rosters

    rs = _load("review_server")
    root = Path("ars")
    if not root.exists():
        pytest.skip("no ars/ here")
    for rows in rs.name_items().values():
        for r in rows:
            (mp,) = root.glob(f"*/{r['session']}/members.md")
            assert r["as_read"] in {m["name"] for m in rosters.load_session(mp) if m["chamber"] == r["chamber"]}


def test_listings_are_never_cached_but_pages_are():
    # robots.txt, CDX and azleg.gov's title listings replayed day one forever
    from scrapy import Request

    from azlex import settings
    from azlex.middlewares import FreshListingsMiddleware

    m = FreshListingsMiddleware()
    fresh = lambda u: (m.process_request(r := Request(u)), r.meta.get("dont_cache", False))[1]
    assert fresh("https://www.azleg.gov/robots.txt") and fresh("https://web.archive.org/cdx/search/cdx?url=azleg.gov")
    assert fresh("https://www.azleg.gov/arsDetail?title=13")
    assert not fresh("https://www.azleg.gov/viewdocument/?docName=https://www.azleg.gov/ars/13/03601.htm")
    assert 404 in settings.HTTPCACHE_IGNORE_HTTP_CODES and 429 not in settings.RETRY_HTTP_CODES


def test_import_vlm_takes_a_halfs_part_before_or_after_its_page(tmp_path):
    """DeepSeek's halves runs name a half before its page ("…canvass1974ge_L_p0003.txt"), GLM-OCR's after it."""
    spec = importlib.util.spec_from_file_location("import_vlm", SCRIPTS / "import_vlm.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    run = tmp_path / "run"
    run.mkdir()
    (run / "files__hist__canvass1974ge_L_p0003.txt").write_text("left")
    (run / "files__hist__canvass1974ge_p0003_R.txt").write_text("right")
    (run / "files__hist__canvass1974ge_p0003.txt").write_text("whole")
    root = tmp_path / "vlm"
    mod.main([str(run), "--reader", "deepseek-ocr-2-free", "--model", "m", "--render", "r", "--root", str(root)])
    got = sorted(p.name for p in (root / "files__hist__canvass1974ge").iterdir())
    assert got == ["p0003.deepseek-ocr-2-free.md", "p0003_L.deepseek-ocr-2-free.md", "p0003_R.deepseek-ocr-2-free.md"]
