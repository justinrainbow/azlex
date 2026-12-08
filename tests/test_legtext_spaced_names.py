"""Amendments whose names hold spaces: the stubs the CDX listings cut at a space, their candidate names, and the
azleg.gov fetch (against made-up responses: no network)."""

import asyncio
import hashlib
import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest
from scrapy.http import Request, Response

_spec = importlib.util.spec_from_file_location("legtext_spaced_names", Path("scripts/spiders/legtext_spaced_names.py"))
assert _spec and _spec.loader
L = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(L)

SLUG = "56th-legislature-1st-regular-session"
PDF = b"%PDF-1.7\n1 0 obj\n"


def _fixture(tmp: Path) -> tuple[Path, Path, Path]:
    root, live, db = tmp / "legtext", tmp / "legtext_live", tmp / "azlex.sqlite"
    (root / "cdx").mkdir(parents=True)
    w = "https://www.azleg.gov/legtext/56leg/1R"
    (root / "cdx" / "56leg.txt").write_text(
        "\n".join(
            [
                f"20250508000000 {w}/adopted/H.2218NATURAL text/html 404 X 1",
                f"20250508000000 {w}/adopted/H.1068MILITARY text/html 404 X 1",
                "20250508000000 https://www.azleg.gov/legtext/56leg/1r/adopted/h.1068military text/html 404 X 1",
                f"20250508000000 {w}/proposed/H.2101COOK text/html 404 X 1",
                f"20250508000000 {w}/adopted/H.2891FloorKAVANAGH_Merg text/html 404 X 1",
                f"20250508000000 {w}/adopted/H.2445HEALTH text/html 404 X 1",
                f"20250508000000 {w}/adopted/H.1021GOVERNMENT.DOCX.htm text/html 200 X 1",
            ]
        )
        + "\n"
    )
    for folder, name in (
        ("adopted", "h.1068military affairs  public safety.pdf"),  # held: captured under its %20 address
        ("adopted", "H.1095MUNICIPAL OVERSIGHT  ELECTIONS.DOCX.htm"),
        ("adopted", "H.1053NATURAL RESOURCES ENERGY  WATER.DOCX.htm"),
        ("adopted", "H.1140HEALTH  HUMAN SERVICES.pdf"),
        ("proposed", "H.1168COOK SE.DOCX.htm"),
    ):
        p = root / "files" / "56leg_1R" / folder / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("<html><p>x</p></html>")
    live.mkdir()
    (live / "urls_56leg_1R.txt").write_text(
        f"{w}/adopted/H.2445HEALTH  HUMAN SERVICES.DOCX.htm\n{w}/adopted/H.2001JUDICIARY.DOCX.htm\n"
        f"{w}/proposed/H.2600GRIFFIN SE.DOCX.htm\n"
    )
    con = sqlite3.connect(db)
    con.execute("create table bill_amendments (session_slug, year, bill, chamber, committee, committee_name, file, status)")
    for committee, name in (
        ("NATURAL RESOURCES ENERGY  WATER", "Natural Resources, Energy & Water"),
        ("MILITARY AFFAIRS  PUBLIC SAFETY", "Military Affairs & Public Safety"),
        ("HEALTH  HUMAN SERVICES", "Health & Human Services"),
        ("DE LOS SANTOS", None),  # a member's draft: no committee name, never a committee
    ):
        con.execute("insert into bill_amendments values (?, 2023, 'HB1', 'house', ?, ?, '', 'adopted')", (SLUG, committee, name))
    con.commit()
    con.close()
    return root, live, db


def test_stubs_get_the_sessions_committee_or_are_held_or_unguessable(tmp_path):
    root, live, db = _fixture(tmp_path)
    rows = L.build(root, live, db)
    by = {}
    for r in rows:
        by.setdefault(r["stub"] or r["name"], []).append(r)
    nat = by["H.2218NATURAL"]
    assert [r["name"] for r in nat] == [
        "H.2218NATURAL RESOURCES ENERGY  WATER.DOCX.htm",
        "H.2218NATURAL RESOURCES ENERGY  WATER.pdf",
    ]
    assert nat[0]["confidence"] == "high" and nat[0]["rank"] == "1"
    assert nat[0]["url"].endswith("/56leg/1R/adopted/H.2218NATURAL%20RESOURCES%20ENERGY%20%20WATER.DOCX.htm")
    # one stub for both cases; the %20 capture on disk means it is held, no request
    assert [r["status"] for r in by["H.1068MILITARY"]] == ["held"] and "h.1068military" not in by
    # a surname, its tail unknown: three guesses, asked only on request
    cook = by["H.2101COOK"]
    assert [(r["name"], r["confidence"], r["rank"]) for r in cook] == [
        ("H.2101COOK SE.DOCX.htm", "se-guess", "1"),
        ("H.2101COOK SE.pdf", "se-guess", "2"),
        ("H.2101COOK.DOCX.htm", "se-guess", "3"),
    ]
    assert cook[0]["url"].endswith("/56leg/1R/proposed/H.2101COOK%20SE.DOCX.htm")
    assert by["H.2891FloorKAVANAGH_Merg"][0]["status"] == "not_space_cut"
    # the validator's own address beats a guess; its other spaced addresses come in too, unspaced ones do not
    assert [(r["name"], r["confidence"]) for r in by["H.2445HEALTH"]] == [("H.2445HEALTH  HUMAN SERVICES.DOCX.htm", "exact")]
    assert by["H.2600GRIFFIN SE.DOCX.htm"][0]["kind"] == "validator_only"
    assert "H.2001JUDICIARY.DOCX.htm" not in by
    s = L.summary(rows)
    assert s["requests_all"] == {"expected": 3, "worst": 4, "hours_expected": 0.1, "hours_worst": 0.1}

    out = tmp_path / "c.tsv"
    L.write_tsv(rows, out)
    groups = L.read_tsv(out, {"exact", "high", "medium"})
    assert sorted(len(g) for g in groups) == [1, 1, 2]


def _response(req: Request, status: int, body: bytes = b"", url: str | None = None) -> Response:
    return Response(url or req.url, status=status, body=body, request=req)


def test_the_fetch_stops_at_the_first_hit_and_records_it(tmp_path):
    root, live, db = _fixture(tmp_path)
    L.write_tsv(L.build(root, live, db), root / "spaced_candidates.tsv")
    sp = L.LegtextSpacedNamesSpider(root=str(root))
    assert sp.custom_settings["DOWNLOAD_DELAY"] == 120 and sp.custom_settings["ROBOTSTXT_OBEY"] is True
    assert "USER_AGENT" not in sp.custom_settings  # the project's

    async def first():
        return [r async for r in sp.start()]

    reqs = {r.cb_kwargs["gkey"]: r for r in asyncio.run(first())}
    nat = reqs["56leg_1R/adopted/H.2218NATURAL"]
    assert "%20%20" in nat.url and " " not in nat.url
    assert nat.meta["dont_redirect"] and 404 in nat.meta["handle_httpstatus_list"]

    # a 404: the second candidate is asked
    nxt = list(sp.got(_response(nat, 404), **nat.cb_kwargs))
    assert len(nxt) == 1 and nxt[0].url.endswith("WATER.pdf")
    # an HTML page served for a PDF (an error page): not the file, nothing more to ask
    assert list(sp.got(_response(nxt[0], 200, b"<html><title>Error</title>"), **nxt[0].cb_kwargs)) == []
    assert not (root / "files" / "56leg_1R" / "adopted" / "H.2218NATURAL RESOURCES ENERGY  WATER.pdf").exists()

    # the validator's address answers with the file: saved under its own name, and no second request
    hh = reqs["56leg_1R/adopted/H.2445HEALTH"]
    body = b"<html><body><p>HEALTH &amp; HUMAN SERVICES amendment</p></body></html>"
    got = list(sp.got(_response(hh, 200, body), **hh.cb_kwargs))
    out = root / "files" / "56leg_1R" / "adopted" / "H.2445HEALTH  HUMAN SERVICES.DOCX.htm"
    assert out.read_bytes() == body
    assert [g for g in got if isinstance(g, Request)] == []
    sha = hashlib.sha256(body).hexdigest()
    rec = json.loads((root / "legtext.jsonl").read_text().splitlines()[-1])
    assert rec["source"] == "azleg.gov" and rec["sha256"] == sha and rec["folder"] == "adopted" and rec["type"] == "html"
    log = [json.loads(x) for x in (root / "spaced_names.jsonl").read_text().splitlines()]
    assert [(x["status"], x["hit"]) for x in log] == [(404, False), (200, False), (200, True)]
    assert log[-1]["sha256"] == sha and log[-1]["url"] == hh.url

    # a redirect is not the file either
    g = reqs["56leg_1R/proposed/H.2600GRIFFIN SE.DOCX.htm"]
    assert list(sp.got(_response(g, 302), **g.cb_kwargs)) == []

    # a second run asks nothing already answered or found
    sp2 = L.LegtextSpacedNamesSpider(root=str(root))

    async def again():
        return [r async for r in sp2.start()]

    assert asyncio.run(again()) == []


def test_a_pdf_hit_is_a_pdf(tmp_path):
    assert L.body_kind(PDF) == "pdf"
    assert L.body_kind(b"<html><head><title>404 - File or directory not found.</title>") is None
    assert L.body_kind(b"<html><body><p>Amendment</p>") == "html"


def test_a_refusal_is_asked_again_and_a_file_held_since_is_not(tmp_path):
    root, live, db = _fixture(tmp_path)
    L.write_tsv(L.build(root, live, db), root / "spaced_candidates.tsv")
    sp = L.LegtextSpacedNamesSpider(root=str(root))

    async def start(s):
        return {r.cb_kwargs["gkey"]: r for r in [r async for r in s.start()]}

    reqs = asyncio.run(start(sp))
    nat = reqs["56leg_1R/adopted/H.2218NATURAL"]
    with pytest.raises(L.CloseSpider):  # a 429 stops the run
        list(sp.got(_response(nat, 429), **nat.cb_kwargs))
    # another spider fetched the validator's address meanwhile
    g = reqs["56leg_1R/proposed/H.2600GRIFFIN SE.DOCX.htm"]
    with (root / "legtext.jsonl").open("a") as fh:
        fh.write(json.dumps({"file": "x", "url": g.url.replace("%20", " "), "folder": "proposed"}) + "\n")
    again = asyncio.run(start(L.LegtextSpacedNamesSpider(root=str(root))))
    assert again["56leg_1R/adopted/H.2218NATURAL"].url == nat.url  # the refused candidate, asked again
    assert "56leg_1R/proposed/H.2600GRIFFIN SE.DOCX.htm" not in again


def test_a_session_that_also_writes_the_ampersand_gets_it_second(tmp_path):
    root, live, db = _fixture(tmp_path)
    p = root / "files" / "56leg_1R" / "adopted" / "H.2042NATURAL RESOURCES ENERGY & WATER.DOCX.htm"
    p.write_text("<p>x</p>")
    nat = [r for r in L.build(root, live, db) if r["stub"] == "H.2218NATURAL"]
    assert [r["name"] for r in nat] == [
        "H.2218NATURAL RESOURCES ENERGY  WATER.DOCX.htm",
        "H.2218NATURAL RESOURCES ENERGY & WATER.DOCX.htm",
    ]
    assert nat[1]["url"].endswith("ENERGY%20%26%20WATER.DOCX.htm")


def test_se_guesses_are_asked_only_when_named_and_stop_at_the_first_hit(tmp_path):
    root, live, db = _fixture(tmp_path)
    rows = L.build(root, live, db)
    assert L.summary(rows)["requests_se_guess"] == {"expected": 1, "worst": 3, "hours_expected": 0.0, "hours_worst": 0.1}
    L.write_tsv(rows, root / "spaced_candidates.tsv")

    async def start(s):
        return {r.cb_kwargs["gkey"]: r for r in [r async for r in s.start()]}

    assert "56leg_1R/proposed/H.2101COOK" not in asyncio.run(start(L.LegtextSpacedNamesSpider(root=str(root))))
    sp = L.LegtextSpacedNamesSpider(root=str(root), confidence="se-guess")
    reqs = asyncio.run(start(sp))
    assert list(reqs) == ["56leg_1R/proposed/H.2101COOK"]
    first = reqs["56leg_1R/proposed/H.2101COOK"]
    [second] = list(sp.got(_response(first, 404), **first.cb_kwargs))
    assert second.url.endswith("H.2101COOK%20SE.pdf")
    got = list(sp.got(_response(second, 200, PDF), **second.cb_kwargs))
    assert [g for g in got if isinstance(g, Request)] == []  # the third is never asked
    assert (root / "files" / "56leg_1R" / "proposed" / "H.2101COOK SE.pdf").read_bytes() == PDF
    assert asyncio.run(start(L.LegtextSpacedNamesSpider(root=str(root), confidence="se-guess"))) == {}


def _pdf(root: Path, session: str, folder: str, name: str) -> None:
    p = root / "files" / session / folder / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(PDF)


def test_twins_of_pdf_only_amendments_and_a_spread_pilot(tmp_path):
    root, live, db = _fixture(tmp_path)
    for session, folder, name in (
        ("53leg_1R", "adopted", "H.1212APPROPRIATIONS.pdf"),
        ("53leg_1R", "adopted", "S.1001ED.pdf"),
        ("54leg_2R", "proposed", "h.2581allen j.pdf"),
        ("55leg_2R", "adopted", "S.2274FLOORHOFFMAN2.pdf"),  # a Senate floor amendment: posted as HTML too
        ("55leg_2R", "adopted", "H.2282FloorLIEBERMAN3.pdf"),  # a House floor amendment: PDF alone
        ("55leg_2R", "adopted", "H.2893FloorKAVANAGH_Merged.pdf"),
        ("56leg_2R", "adopted", "H.2599COMMERCE.pdf"),
        ("56leg_2R", "adopted", "H.2600COMMERCE.pdf"),
        ("57leg_1R", "adopted", "H.1013JUDICIARY.PDF"),  # 2025-26: no HTML posted
    ):
        _pdf(root, session, folder, name)
    (root / "files" / "56leg_2R" / "adopted" / "H.2600COMMERCE.DOCX.htm").write_text("<p>x</p>")  # both held
    rows = [r for r in L.build(root, live, db) if r["confidence"] == "twin"]
    names = {(r["session"], r["name"]) for r in rows}
    assert ("53leg_1R", "H.1212APPROPRIATIONS.DOCX.htm") in names
    assert ("54leg_2R", "h.2581allen j.docx.htm") in names
    assert ("55leg_2R", "S.2274FLOORHOFFMAN2.DOCX.htm") in names
    assert ("56leg_1R", "H.1140HEALTH  HUMAN SERVICES.DOCX.htm") in names
    assert not {n for _, n in names if "LIEBERMAN" in n or "Merged" in n or "2600" in n or "1013" in n}
    r = next(r for r in rows if r["name"] == "h.2581allen j.docx.htm")
    assert r["url"].endswith("/54leg/2R/proposed/h.2581allen%20j.docx.htm") and r["evidence"].endswith("allen j.pdf")
    L.write_tsv(L.build(root, live, db), root / "spaced_candidates.tsv")

    async def start(s):
        return [r async for r in s.start()]

    default = asyncio.run(start(L.LegtextSpacedNamesSpider(root=str(root))))
    assert default and not [q for q in default if q.cb_kwargs["todo"][0]["confidence"] == "twin"]  # asked only when named
    sp = L.LegtextSpacedNamesSpider(root=str(root), confidence="twin", limit="4")
    reqs = asyncio.run(start(sp))
    assert len(reqs) == 4 and sp.sent == 4
    buckets = [q.cb_kwargs["todo"][0]["session"] + "/" + q.cb_kwargs["todo"][0]["folder"] for q in reqs]
    assert len(set(buckets)) == 4  # one from each session and folder before a second from any

    # a hit saved under its own name, recorded for the reader, and joined to its PDF by merge_twins
    q = next(q for q in reqs if "H.1212" in q.url)
    html = b"<html><head><title>SB1212 - 531R - H-Appropriations - Strike Everything-Adopted</title></head><body><p>x</p></body></html>"
    list(sp.got(_response(q, 200, html), **q.cb_kwargs))
    out = root / "files" / "53leg_1R" / "adopted" / "H.1212APPROPRIATIONS.DOCX.htm"
    assert out.read_bytes() == html
    rec = json.loads((root / "legtext.jsonl").read_text().splitlines()[-1])
    assert rec["source"] == "azleg.gov" and rec["file"] == str(out) and rec["type"] == "html"
    again = asyncio.run(start(L.LegtextSpacedNamesSpider(root=str(root), confidence="twin")))
    assert not [x for x in again if "H.1212" in x.url]  # its HTML is held now

    from azlex_tools.bill_status import bill_status_amendments as B

    pair = [{"status": "adopted", "file": out.name, "text": "x" * 100, "strike_everything": True, "cites": [],
             "chamber": "house", "committee": "APPROPRIATIONS", "floor_sponsor": None},
            {"status": "adopted", "file": "H.1212APPROPRIATIONS.pdf", "text": "y" * 120, "strike_everything": False,
             "cites": ["1-101"], "chamber": "house", "committee": "APPROPRIATIONS", "floor_sponsor": None}]  # fmt: skip
    [one] = B.merge_twins(pair)
    assert one["file"] == out.name and one["strike_everything"] is True and one["twin_file"] == "H.1212APPROPRIATIONS.pdf"


def _mc_fixture(tmp: Path) -> tuple[Path, Path, Path]:
    """2024: SB1162's House Commerce draft held, its adopted file not (round 91); 2025: PDF only."""
    root, live, db = _fixture(tmp)
    s2 = "56th-legislature-2nd-regular-session"
    s3 = "57th-legislature-1st-regular-session"
    for session, folder, name in (
        ("56leg_2R", "proposed", "H.1162GRESS.pdf"),
        ("56leg_2R", "adopted", "H.1034COMMERCE.DOCX.htm"),
        ("56leg_2R", "adopted", "H.1053COMMERCE.DOCX.htm"),
        ("56leg_2R", "adopted", "H.1053COMMERCE.pdf"),
        ("56leg_2R", "adopted", "H.2042WAYS & MEANS.DOCX.htm"),  # held under the "&" spelling
        ("56leg_2R", "adopted", "S.2721FICO.DOCX.htm"),
        ("57leg_1R", "adopted", "H.1013JUDICIARY.PDF"),
        ("57leg_1R", "adopted", "H.1014JUDICIARY.PDF"),
    ):
        _pdf(root, session, folder, name)
    con = sqlite3.connect(db)
    con.execute("create table committee_votes (session_slug, year, chamber, committee, bill, recommendation, outcome, date)")
    con.executemany(
        "insert into bill_amendments values (?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (s2, 2024, "SB1162", "house", "COMMERCE", "Commerce", "H.1162GRESS.pdf", "proposed"),
            (s2, 2024, "SB1034", "house", "COMMERCE", "Commerce", "H.1034COMMERCE.DOCX.htm", "adopted"),
            (s2, 2024, "SB1053", "house", "COMMERCE", "Commerce", "H.1053COMMERCE.DOCX.htm", "adopted"),
            (s2, 2024, "SB1053", "house", "COMMERCE", "Commerce", "H.1053COMMERCE.pdf", "adopted"),
            (s2, 2024, "HB2721", "senate", "FICO", "Finance and Commerce", "S.2721FICO.DOCX.htm", "adopted"),
            # a draft the minutes say went out unamended
            (s2, 2024, "SB1200", "house", "COMMERCE", "Commerce", "H.1200SMITH.pdf", "proposed"),
            # a draft whose adopted file is held under another spelling ("&")
            (s2, 2024, "HB2042", "house", "WAYS  MEANS", "Ways & Means", "H.2042JONES.pdf", "proposed"),
            # a draft whose adopted file the index names (any spelling)
            (s2, 2024, "HB2721", "senate", "FICO", "Finance and Commerce", "S.27210306.DOCX.htm", "proposed"),
            (s3, 2025, "HB1013", "house", "JUDICIARY", "Judiciary", "H.1013JUDICIARY.PDF", "adopted"),
            (s3, 2025, "HB1014", "house", "JUDICIARY", "Judiciary", "H.1014JUDICIARY.PDF", "adopted"),
        ],
    )
    con.executemany(
        "insert into committee_votes values (?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (s2, 2024, "house", "Commerce", "SB1162", "DPA/SE", "carried", "2024-03-19"),
            (s2, 2024, "house", "Commerce", "SB1200", "DP", "carried", "2024-03-19"),
            # no draft held, the minutes say amended; the Senate committee's name in full, its code from the files
            (s2, 2024, "senate", "Finance And Commerce", "HB2900", "DPA", "carried", "2024-02-20"),
            # 2025, an OCR slip in the committee's name
            (s3, 2025, "house", "Judicairy", "SB1300", "DPA", "carried", "2025-03-17"),
            (s3, 2025, "house", "Judiciary", "SB1301", "DPA", "failed", "2025-03-17"),
            (s3, 2025, "house", "Rules", "SB1302", "DPA", "carried", "2025-03-24"),  # Rules: another's minutes
        ],
    )
    con.commit()
    con.close()
    return root, live, db


def test_missing_committee_files_from_drafts_and_minutes(tmp_path):
    root, live, db = _mc_fixture(tmp_path)
    rows = [r for r in L.build(root, live, db) if r["confidence"] == "missing-committee"]
    got = [(r["session"], r["name"], r["rank"]) for r in rows]
    assert got == [
        ("56leg_2R", "H.1162COMMERCE.DOCX.htm", "1"),
        ("56leg_2R", "H.1162COMMERCE.pdf", "2"),
        ("56leg_2R", "S.2900FICO.DOCX.htm", "1"),
        ("56leg_2R", "S.2900FICO.pdf", "2"),
        ("57leg_1R", "H.1300JUDICIARY.PDF", "1"),  # 2025-26: PDF alone, as the session spells it
    ]
    first = rows[0]
    assert first["kind"] == "missing_committee" and first["folder"] == "adopted" and first["bill"] == "H.1162"
    assert first["url"] == "https://www.azleg.gov/legtext/56leg/2R/adopted/H.1162COMMERCE.DOCX.htm"
    assert first["evidence"] == "minutes: DPA/SE carried 2024-03-19; proposed draft held: H.1162GRESS.pdf"
    assert rows[2]["evidence"] == "minutes: DPA carried 2024-02-20"
    s = L.summary(L.build(root, live, db))
    assert s["missing_committee"] == {"56leg_2R minutes": 2, "57leg_1R minutes": 1}
    assert s["requests_missing_committee"] == {"expected": 3, "worst": 5, "hours_expected": 0.1, "hours_worst": 0.2}
    assert s["requests_all"]["worst"] == 4  # the stubs' requests, the missing files apart


def test_missing_committee_fetch_is_one_group_per_file(tmp_path):
    root, live, db = _mc_fixture(tmp_path)
    L.write_tsv(L.build(root, live, db), root / "spaced_candidates.tsv")

    async def start(s):
        return {r.cb_kwargs["gkey"]: r for r in [r async for r in s.start()]}

    default = asyncio.run(start(L.LegtextSpacedNamesSpider(root=str(root))))
    assert not [k for k in default if "COMMERCE" in k or "FICO" in k]  # asked only when named
    sp = L.LegtextSpacedNamesSpider(root=str(root), confidence="missing-committee")
    reqs = asyncio.run(start(sp))
    assert sorted(reqs) == ["56leg_2R/adopted/H.1162COMMERCE", "56leg_2R/adopted/S.2900FICO", "57leg_1R/adopted/H.1300JUDICIARY"]
    q = reqs["56leg_2R/adopted/H.1162COMMERCE"]
    assert [r["name"] for r in q.cb_kwargs["todo"]] == ["H.1162COMMERCE.DOCX.htm", "H.1162COMMERCE.pdf"]
    html = b"<html><head><title>SB1162 - 562R - H-Commerce - Strike Everything-Adopted</title></head><body><p>x</p></body></html>"
    got = list(sp.got(_response(q, 200, html), **q.cb_kwargs))
    assert [g for g in got if isinstance(g, Request)] == []  # the .pdf is never asked
    assert (root / "files" / "56leg_2R" / "adopted" / "H.1162COMMERCE.DOCX.htm").read_bytes() == html
    f = reqs["56leg_2R/adopted/S.2900FICO"]
    [nxt] = list(sp.got(_response(f, 404), **f.cb_kwargs))
    assert nxt.url.endswith("S.2900FICO.pdf")
    assert list(sp.got(_response(nxt, 404), **nxt.cb_kwargs)) == []
    again = asyncio.run(start(L.LegtextSpacedNamesSpider(root=str(root), confidence="missing-committee")))
    assert sorted(again) == ["57leg_1R/adopted/H.1300JUDICIARY"]  # held now, or every format answered
