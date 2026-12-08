"""A finished session's measures the index holds no text of: the numbers missing from each series' run, the azleg.gov
fetch (against made-up responses: no network), and a fetched bill's way into the bill versions."""

import asyncio
import csv
import importlib.util
import json
import sqlite3
from pathlib import Path

from scrapy.http import Request, Response

from azlex_tools.bill_status import bill_texts

_spec = importlib.util.spec_from_file_location("legtext_missing_bills", Path("scripts/spiders/legtext_missing_bills.py"))
assert _spec and _spec.loader
M = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(M)

SLUG = "57th-legislature-2nd-regular-session"
FIXTURE = Path("tests/fixtures/legtext/SB1318P.htm")  # a 2026 introduced bill as azleg.gov serves it


def _fixture(tmp: Path) -> tuple[Path, Path]:
    root, db = tmp / "legtext", tmp / "azlex.sqlite"
    con = sqlite3.connect(db)
    for table, col in M.TABLES:
        con.execute(f"create table {table} (session_slug, {col}{', version' if table == 'bill_versions' else ''})")
    held = [f"HB{n}" for n in range(2001, 3000) if n not in (2005, 2999)] + ["HB4001", "SB1001", "SB1003", "SCR1001"]
    con.executemany("insert into bill_versions values (?, ?, 'p')", [(SLUG, b) for b in held])
    con.execute("insert into bill_versions values (?, 'HB4003', 'h')", (SLUG,))  # no introduced version
    con.execute("insert into vetoes values (?, 'HB4003')", (SLUG,))
    con.execute("insert into acts values ('56th-legislature-2nd-regular-session', 'SB1900')")  # another session's
    con.commit()
    con.close()
    (root / "cdx").mkdir(parents=True)
    w = "https://www.azleg.gov/legtext/57leg/2R"
    (root / "cdx" / "57leg.txt").write_text(
        f"20260101000000 {w}/summary/S.1006ATT.DOCX.htm text/html 200 X 1\n"  # SB1006 exists: a staff summary
        f"20260101000000 {w}/bills/SB2043P.htm text/html 404 X 1\n"  # a link that led nowhere: no evidence
        f"20260101000000 {w}/bills/HCM2249P.htm text/html 307 X 1\n"
    )
    bills = root / "files" / "57leg_2R" / "bills"
    bills.mkdir(parents=True)
    (bills / "sb1004p.htm").write_text("<p>x</p>")  # held, not yet indexed: not asked
    (root / "files" / "57leg_2R" / "adopted").mkdir()
    (root / "files" / "57leg_2R" / "adopted" / "H.1005COMMERCE.pdf").write_bytes(b"%PDF")
    return root, db


def test_gaps_tails_and_versions_without_the_introduced_one(tmp_path):
    root, db = _fixture(tmp_path)
    rows = M.build(db, root)
    first = [r for r in rows if r["rank"] == 1]
    gaps = {r["bill"]: r for r in first if r["kind"] == "gap"}
    # House: the run goes 2999 -> 4001, nothing of the 3000s; 4002 lies between 4001 and 4003
    assert {b for b in gaps if b.startswith("HB")} == {"HB2005", "HB2999", "HB4002"}
    # Senate: up to SB1006 (the summary's), SB1004 held, SB2043's 404 and another session's SB1900 no evidence
    assert {b for b in gaps if b.startswith("SB")} == {"SB1002", "SB1005", "SB1006"}
    assert gaps["SB1005"]["evidence"] == "files held" and gaps["SB1002"]["evidence"] == "inside SB1001-SB1006"
    assert not any(r["series"] == "HCM" and r["kind"] == "gap" for r in rows)
    tails = [(r["bill"], r["after"]) for r in first if r["kind"] == "tail" and r["series"] in ("HB", "SB", "SJR")]
    assert tails == [("HB4004", ""), ("HB4005", "HB4004"), ("HB4006", "HB4005"), ("SB1007", ""), ("SB1008", "SB1007"),
                     ("SB1009", "SB1008"), ("SJR1001", ""), ("SJR1002", "SJR1001"), ("SJR1003", "SJR1002")]  # fmt: skip
    noi = [r for r in first if r["kind"] == "no_introduced"]
    assert [(r["bill"], r["confidence"]) for r in noi] == [("HB4003", "missing-introduced")]
    # each number: its HTML, then its PDF
    hb = [r for r in rows if r["bill"] == "HB2005"]
    assert [(r["rank"], r["url"]) for r in hb] == [
        (1, "https://www.azleg.gov/legtext/57leg/2R/bills/HB2005P.htm"),
        (2, "https://www.azleg.gov/legtext/57leg/2R/bills/HB2005P.pdf"),
    ]
    s = M.summary(rows)
    assert s["per_series"]["HB"] == {"gap": 3, "tail": 3, "no_introduced": 1}
    # 6 gaps and 12 series' first tail numbers expected; both formats of all 6 + 36 numbers at worst
    assert s["requests_missing-bill"] == {"numbers": 42, "expected": 18, "worst": 84, "hours_expected": 0.6, "hours_worst": 2.8}


def _response(req: Request, status: int, body: bytes = b"", url: str | None = None) -> Response:
    return Response(url or req.url, status=status, body=body, request=req)


def _start(sp) -> dict:
    async def go():
        return [r async for r in sp.start()]

    return {r.cb_kwargs["gkey"]: r for r in asyncio.run(go())}


def test_the_fetch_asks_html_then_pdf_and_a_tail_stops_at_its_first_miss(tmp_path):
    root, db = _fixture(tmp_path)
    M.write_tsv(M.build(db, root), root / M.TSV.name)
    sp = M.LegtextMissingBillsSpider(root=str(root))
    assert sp.custom_settings["DOWNLOAD_DELAY"] == 120 and sp.custom_settings["ROBOTSTXT_OBEY"] is True
    assert "USER_AGENT" not in sp.custom_settings
    reqs = _start(sp)
    # the gaps and each series' first tail number; not a tail's later numbers, nor the missing introduced versions
    assert "57leg_2R/HB2005" in reqs and "57leg_2R/HB4004" in reqs and "57leg_2R/SJR1001" in reqs
    assert "57leg_2R/HB4005" not in reqs and "57leg_2R/HB4003" not in reqs and "57leg_2R/SB1004" not in reqs
    assert len(reqs) == 18

    # a gap's HTML is a 404: its PDF is asked, and is the file
    g = reqs["57leg_2R/HB2005"]
    assert g.url.endswith("/bills/HB2005P.htm") and g.meta["dont_redirect"]
    nxt = list(sp.got(_response(g, 404), **g.cb_kwargs))
    assert len(nxt) == 1 and nxt[0].url.endswith("HB2005P.pdf")
    got = list(sp.got(_response(nxt[0], 200, b"%PDF-1.7\n"), **nxt[0].cb_kwargs))
    assert (root / "files" / "57leg_2R" / "bills" / "HB2005P.pdf").read_bytes() == b"%PDF-1.7\n"
    assert [g for g in got if isinstance(g, Request)] == []
    rec = json.loads((root / "legtext.jsonl").read_text().splitlines()[-1])
    assert rec["wayback_url"] is None and rec["folder"] == "bills" and rec["type"] == "pdf" and rec["source"] == "azleg.gov"

    # an error page for an HTML name, then a redirect for the PDF: a miss, nothing saved
    e = reqs["57leg_2R/SB1002"]
    nxt = list(sp.got(_response(e, 200, b"<html><title>Page Not Found</title></html>"), **e.cb_kwargs))
    assert list(sp.got(_response(nxt[0], 302), **nxt[0].cb_kwargs)) == []
    assert not list((root / "files" / "57leg_2R" / "bills").glob("SB1002*"))

    # the tail: HB4004 found, so HB4005 is asked; HB4005 missed in both formats, so HB4006 never is
    t = reqs["57leg_2R/HB4004"]
    got = list(sp.got(_response(t, 200, b"<html><body><p>HB4004</p></body></html>"), **t.cb_kwargs))
    t2 = [g for g in got if isinstance(g, Request)]
    assert [r.url.rsplit("/", 1)[-1] for r in t2] == ["HB4005P.htm"]
    nxt = list(sp.got(_response(t2[0], 404), **t2[0].cb_kwargs))
    assert list(sp.got(_response(nxt[0], 404), **nxt[0].cb_kwargs)) == []
    assert "57leg_2R/HB4006" not in sp.waiting.get("57leg_2R/HB4005", [])

    # a second run asks nothing answered or found, and no tail past a miss; the untouched groups again
    again = _start(M.LegtextMissingBillsSpider(root=str(root)))
    assert not {"57leg_2R/HB2005", "57leg_2R/SB1002", "57leg_2R/HB4004", "57leg_2R/HB4005", "57leg_2R/HB4006"} & set(again)
    assert "57leg_2R/HB2999" in again and len(again) == 18 - 3
    log = [json.loads(x) for x in (root / "missing_bills.jsonl").read_text().splitlines()]
    assert [(x["status"], x["hit"]) for x in log][:2] == [(404, False), (200, True)]

    # the missing introduced versions only when named; a limit stops a pilot
    named = _start(M.LegtextMissingBillsSpider(root=str(root), confidence="missing-introduced"))
    assert list(named) == ["57leg_2R/HB4003"]
    assert len(_start(M.LegtextMissingBillsSpider(root=str(root), limit="2"))) == 2


def test_a_refusal_closes_the_spider(tmp_path):
    import pytest
    from scrapy.exceptions import CloseSpider

    root, db = _fixture(tmp_path)
    M.write_tsv(M.build(db, root), root / M.TSV.name)
    sp = M.LegtextMissingBillsSpider(root=str(root))
    r = next(iter(_start(sp).values()))
    with pytest.raises(CloseSpider):
        list(sp.got(_response(r, 429), **r.cb_kwargs))
    # asked again next run: a refusal is not an answer
    assert r.cb_kwargs["gkey"] in _start(M.LegtextMissingBillsSpider(root=str(root)))


def test_a_fetched_bill_reaches_the_bill_versions_with_its_live_address(tmp_path, monkeypatch, capsys):
    """The writer reads the file under the relative path the spider records (run from the checkout, as both are)."""
    body = FIXTURE.read_bytes()
    monkeypatch.chdir(tmp_path)
    root = Path("data/research/legtext")
    root.mkdir(parents=True)
    row = {"session": "57leg_2R", "series": "SB", "number": "1318", "bill": "SB1318", "kind": "gap",
           "confidence": "missing-bill", "rank": "1", "after": "", "name": "SB1318P.htm",
           "url": "https://www.azleg.gov/legtext/57leg/2R/bills/SB1318P.htm", "evidence": ""}  # fmt: skip
    M.write_tsv([row], root / M.TSV.name)
    sp = M.LegtextMissingBillsSpider(root=str(root))
    (req,) = _start(sp).values()
    list(sp.got(_response(req, 200, body), **req.cb_kwargs))
    rec = json.loads((root / "legtext.jsonl").read_text())
    assert rec["file"] == "data/research/legtext/files/57leg_2R/bills/SB1318P.htm"

    assert bill_texts.main([str(root), "--no-text"]) == 0
    (v,) = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert v["bill"] == "SB1318" and v["version"] == "p" and v["session_folder"] == "57leg_2R"
    assert v["url"] == "https://www.azleg.gov/legtext/57leg/2R/bills/SB1318P.htm" and v["wayback_url"] is None
    assert v["title"] == "mammography results; notice; repeal" and v["sections_cited"] == ["36-415"]
    assert v["act_head"].startswith("Repealing section 36-415, Arizona Revised Statutes")
    assert v["sha256"] == rec["sha256"] and v["timestamp"] == rec["timestamp"]

    # written beside the session, and read back as the index reads it
    versions = Path("versions.jsonl")
    versions.write_text(json.dumps(v) + "\n")
    (Path("ars") / "2026" / SLUG).mkdir(parents=True)
    assert bill_texts.write_sessions(versions, Path("ars")) == {SLUG: 1}
    _, rows = bill_texts.load_session(Path("ars") / "2026" / SLUG / bill_texts.OUT_NAME)
    assert rows[0]["url"] == v["url"] and rows[0]["wayback_url"] is None and rows[0]["sections_cited"] == ["36-415"]


def test_a_series_top_drops_numbers_its_run_never_reaches_and_slips_far_past_the_next():
    # a Senate 2xxx (an amendment's mislabel) and a House 3xxx are never reached; 2999 -> 4001 is one place
    assert M.place("SB", 2119) is None and M.place("HB", 3001) is None and M.place("HB", 1999) is None
    assert (M.place("HB", 4001) or 0) - (M.place("HB", 2999) or 0) == 1
    assert M.trim("SB", [1001, 1466, 1468, 2119, 2293]) == ([1001, 1466, 1468], [2119, 2293])
    # from the top down: HCR2353 is 310 places past HCR2043; a sparse run (2005's House) keeps its real top
    assert M.trim("HCR", [2001, 2038, 2043, 2353]) == ([2001, 2038, 2043], [2353])
    sparse = list(range(2001, 2700, 40)) + [2771, 2782]
    assert M.trim("HB", sparse)[0][-1] == 2782
    assert M.trim("HB", [2990, 2998, 4001, 4003]) == ([2990, 2998, 4001, 4003], [])
    assert M.trim("SM", [1210]) == ([1210], [])  # one number alone is kept


def _log(root: Path, session: str, urls: list[str]):
    with (root / "legtext.jsonl").open("a") as fh:
        for u in urls:
            fh.write(json.dumps({"file": f"data/research/legtext/files/{session}/bills/{u.rsplit('/', 1)[-1]}", "url": u,
                                 "session_folder": session, "folder": "bills"}) + "\n")  # fmt: skip


def test_each_session_is_asked_in_its_own_form(tmp_path):
    root = tmp_path / "legtext"
    root.mkdir()
    g, old = "https://www.azleg.gov/legtext", "http://www.azleg.state.az.us:80/legtext"
    # 2005: the old domain served HTML, www.azleg.gov PDFs (the server asked now): PDF first, then HTML
    _log(root, "47leg_1R", [f"{old}/47leg/1r/bills/hb{n}p.htm" for n in range(2001, 2010)]
         + [f"{g}/47leg/1r/bills/hb{n}p.pdf" for n in range(2001, 2004)] + [f"{g}/47leg/1R/bills/hb2001h.htm"])  # fmt: skip
    # a special session only the old domain held; one with nothing but an engrossed version; one with nothing
    _log(root, "45leg_3S", [f"{old}/45leg/3s/bills/sb1001p.htm"])
    _log(root, "50leg_4S", [f"{g}/50leg/4S/bills/HB2001H.htm"])
    log = M.read_log(root)

    def form(s):
        return M.session_form(s, log.get(s))[0]

    assert str(form("47leg_1R")) == "1r/bills/hb2001p.pdf" and form("47leg_1R").other() == "htm"
    assert str(form("45leg_3S")) == "3s/bills/hb2001p.htm"
    assert str(form("50leg_4S")) == "4S/bills/HB2001P.htm"
    assert str(form("51leg_2S")) == "2S/bills/HB2001P.htm"


def _old_fixture(tmp: Path) -> tuple[Path, Path]:
    """Two finished sessions: 2005 (47leg_1R, a sparse House run, PDFs on www.azleg.gov) and 2014 (51leg_2R)."""
    root, db = tmp / "legtext", tmp / "azlex.sqlite"
    con = sqlite3.connect(db)
    for table, col in M.TABLES:
        con.execute(f"create table {table} (session_slug, {col}{', version' if table == 'bill_versions' else ''})")
    s05, s14 = "47th-legislature-1st-regular-session", "51st-legislature-2nd-regular-session"
    con.executemany("insert into bill_versions values (?, ?, 'p')", [(s05, f"HB{n}") for n in (2001, 2002, 2004)])
    con.execute("insert into bill_summaries values (?, 'HB2006')", (s05,))  # a summary names it: known, no text
    con.execute("insert into bill_amendments values (?, 'SB2119')", (s05,))  # a House bill's amendment mislabelled
    con.executemany("insert into bill_versions values (?, ?, 'p')", [(s14, f"HB{n}") for n in (2001, 2003)])
    con.commit()
    con.close()
    (root / "cdx").mkdir(parents=True)
    # the old domain's listing: HB2007 answered 200 there
    (root / "cdx" / "old_47leg.txt").write_text(
        "20050101000000 http://www.azleg.state.az.us:80/legtext/47leg/1r/bills/hb2007p.htm text/html 200 X 1\n"
    )
    _log(root, "47leg_1R", [f"https://www.azleg.gov/legtext/47leg/1r/bills/hb{n}p.pdf" for n in (2001, 2002, 2004)])
    _log(root, "51leg_2R", [f"https://www.azleg.gov/legtext/51leg/2r/bills/hb{n}p.pdf" for n in (2001, 2003)])
    for s in ("47leg_1R", "51leg_2R", "57leg_2R"):  # 57leg_2R has its own run: never in the queue
        (root / "files" / s / "bills").mkdir(parents=True)
    return root, db


def test_all_sessions_a_tsv_each_and_one_queue_in_priority_order(tmp_path):
    root, db = _old_fixture(tmp_path)
    assert M.main(["--all", "--db", str(db), "--root", str(root)]) == 0
    assert sorted(p.name for p in root.glob("missing_bills_*.tsv")) == [
        "missing_bills_47leg_1R.tsv", "missing_bills_51leg_2R.tsv", "missing_bills_queue.tsv"]  # fmt: skip
    with (root / M.QUEUE).open() as fh:
        queue = list(csv.DictReader(fh, delimiter="\t"))
    assert queue[0]["session"] == "47leg_1R" and queue[-1]["session"] == "51leg_2R"
    gaps = {(r["session"], r["bill"]): r for r in queue if r["kind"] == "gap" and r["rank"] == "1"}
    # 2005: up to HB2007 (the old domain's 200); SB2119 no evidence of a Senate run
    assert {b for s, b in gaps if s == "47leg_1R"} == {"HB2003", "HB2005", "HB2006", "HB2007"}
    assert {b for s, b in gaps if s == "51leg_2R"} == {"HB2002"}
    assert gaps[("47leg_1R", "HB2006")]["evidence"] == "bill_summaries"
    assert gaps[("47leg_1R", "HB2005")]["evidence"] == "inside HB2001-HB2007"
    assert [(r["rank"], r["url"]) for r in queue if r["session"] == "47leg_1R" and r["bill"] == "HB2005"] == [
        ("1", "https://www.azleg.gov/legtext/47leg/1r/bills/hb2005p.pdf"),
        ("2", "https://www.azleg.gov/legtext/47leg/1r/bills/hb2005p.htm"),
    ]
    # each queued session's tails, as the 2026 list has them
    firsts = [(r["session"], r["bill"], r["after"]) for r in queue if r["rank"] == "1" and r["kind"] == "tail"]
    assert ("47leg_1R", "HB2008", "") in firsts and ("47leg_1R", "HB2009", "HB2008") in firsts
    assert M.summary(queue)["gaps"] == {"named": 2, "unknown": 3}  # HB2006, HB2007; HB2003, HB2005, 2014's HB2002

    # the spider takes the queue: each session's file under its own folder, recorded with that folder
    sp = M.LegtextMissingBillsSpider(root=str(root), tsv=str(root / M.QUEUE))
    reqs = _start(sp)
    assert "47leg_1R/HB2005" in reqs and "51leg_2R/HB2002" in reqs and "47leg_1R/HB2009" not in reqs
    r = reqs["51leg_2R/HB2002"]
    list(sp.got(_response(r, 200, b"%PDF-1.4\n"), **r.cb_kwargs))
    assert (root / "files" / "51leg_2R" / "bills" / "hb2002p.pdf").exists()
    rec = json.loads((root / "legtext.jsonl").read_text().splitlines()[-1])
    assert rec["session_folder"] == "51leg_2R" and rec["url"] == "https://www.azleg.gov/legtext/51leg/2r/bills/hb2002p.pdf"
    # a second run knows it is held
    assert "51leg_2R/HB2002" not in _start(M.LegtextMissingBillsSpider(root=str(root), tsv=str(root / M.QUEUE)))


def test_a_fetched_old_bill_reaches_its_own_sessions_bill_versions(tmp_path, monkeypatch, capsys):
    """A 2005 file saved under its lower-case name is read and written beside the 47th Legislature's 1st session."""
    body = FIXTURE.read_bytes()
    monkeypatch.chdir(tmp_path)
    root = Path("data/research/legtext")
    root.mkdir(parents=True)
    row = {"session": "47leg_1R", "series": "HB", "number": "2005", "bill": "HB2005", "kind": "gap",
           "confidence": "missing-bill", "rank": "1", "after": "", "name": "hb2005p.htm",
           "url": "https://www.azleg.gov/legtext/47leg/1r/bills/hb2005p.htm", "evidence": ""}  # fmt: skip
    M.write_tsv([row], root / M.QUEUE)
    sp = M.LegtextMissingBillsSpider(root=str(root), tsv=str(root / M.QUEUE))
    (req,) = _start(sp).values()
    list(sp.got(_response(req, 200, body), **req.cb_kwargs))
    assert bill_texts.main([str(root), "--no-text"]) == 0
    (v,) = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert v["bill"] == "HB2005" and v["version"] == "p" and v["session_folder"] == "47leg_1R"
    assert v["url"] == "https://www.azleg.gov/legtext/47leg/1r/bills/hb2005p.htm"
    versions = Path("versions.jsonl")
    versions.write_text(json.dumps(v) + "\n")
    slug = "47th-legislature-1st-regular-session"
    (Path("ars") / "2005" / slug).mkdir(parents=True)
    assert bill_texts.write_sessions(versions, Path("ars")) == {slug: 1}
