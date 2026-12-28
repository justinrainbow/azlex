"""The review server's page for the two machine readers' disagreements (scripts/review/audit_pages.py)."""

import http.client
import importlib.util
import json
import re
import sqlite3
import sys
import threading
import urllib.parse
import zlib
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def _load(name):
    (path,) = SCRIPTS.glob(f"*/{name}.py")
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _entry(eid, length, first_is, **kw):
    d = {
        "id": eid, "kind": "fact", "key": "event", "item": "A900", "n": 1, "part": "A",
        "stratum": "1977-1996, in the 2026 compilation",
        "answer": "Laws 1990, ch. 5, sec. 2: repeal, effective 1990-09-15",
        "a": {"verdict": "agrees", "warned": None, "note": "note alpha"},
        "b": {"verdict": "wrong", "warned": True, "note": "note beta"},
        "units": [], "unit_info": {}, "length": length, "first_is": first_is,
    }  # fmt: skip
    d.update(kw)
    return d


PACKET = """# A900: section 9-101

- Human subsample: no

Read the act text and the compilation text below and write your own reading first: the events (act, act section,
number was reused. Only then open `answers/A900.json`, the index's answer, and judge each fact.

## Compilations (1997-2026)

- 1998-1998 (1 compilations): title 9, chapter 1, article 1: Fees
  > # 9-101. Fees  A. Text ...

## Act units whose text holds the number (2)

### Laws 1991, ch. 7, sec. 3 (unit 90011; page 4)
Why listed: its text holds the number

- Laws 1991, 40th-legislature-1st-regular-session, chapter 7 (HB2001)
- volume node 20970, pages 3-9; source https://azmemory.azlibrary.gov/nodes/view/20970
- session: convened 1991-01-14, sine die 1991-06-29, general effective date 1991-09-21

```
Sec. 3. Section 9-101, Arizona Revised Statutes, is repealed. <packet passage>
```

### Laws 2025, ch. 37, sec. 1 (unit 90012; page None)
Why listed: its text holds the number

- Laws 2025, 57th-legislature-1st-regular-session, chapter 37 (SB1104)
- volume node None, pages None-None; source https://example.org/laws/0037.pdf

```
Sec. 1. Section 9-101 is amended. <azleg text>
```
"""


def _fixture(root: Path) -> None:
    entries = [
        _entry("cccccc000003", 300, "A"),
        _entry(
            "aaaaaa000001",
            50,
            "B",
            kind="missing",
            key="missing",
            item="B901",
            answer="(not shown in the answer)",
            a={"verdict": "not listed as missing", "warned": None, "note": 'nothing <b>more</b> & "quoted"'},
            b={
                "verdict": "missing",
                "warned": False,
                "act": "Laws 1991, ch. 7, sec. 3",
                "change": "repeal of 9-101 <script>",
                "note": "it says 'is repealed'",
            },
            units=[11],
            unit_info={"11": {"page": 4, "chars": 60, "path": "1991/x/section-3.md"}},
        ),  # fmt: skip
        _entry("bbbbbb000002", 120, "A"),
    ]
    (root / "disagreements.jsonl").write_text("".join(json.dumps(e) + "\n" for e in entries))
    with sqlite3.connect(root / "index.sqlite") as con:
        con.executescript(
            "CREATE TABLE acts (id INTEGER PRIMARY KEY, node_id TEXT, session_slug TEXT, chapter TEXT, kind TEXT,"
            " page_last INTEGER, source_url TEXT);"
            "CREATE TABLE act_units (id INTEGER PRIMARY KEY, act_id INTEGER, path TEXT, page_first INTEGER,"
            " chars INTEGER, body_z BLOB, number TEXT);"
            "CREATE TABLE section_versions (section TEXT, compilation_year INTEGER, source_url TEXT);"
        )
        con.execute("INSERT INTO acts VALUES (1, '20970', '40th-legislature-1st-regular-session', '7', 'act', 9, NULL)")
        con.execute(
            "INSERT INTO acts VALUES (2, NULL, '57th-legislature-1st-regular-session', '37', 'act', NULL,"
            " 'https://example.org/laws/0037.pdf')"
        )
        body = zlib.compress(b"Sec. 3. Section 9-101, Arizona Revised Statutes, is repealed. <whole unit>")
        con.execute("INSERT INTO act_units VALUES (11, 1, '1991/x/section-3.md', 4, 60, ?, '3')", (body,))
        con.execute(
            "INSERT INTO act_units VALUES (12, 1, '1991/x/section-4.md', 7, 20, ?, '4')", (zlib.compress(b"Sec. 4. Next."),)
        )
        con.execute("INSERT INTO act_units VALUES (13, 2, '2025/y/section-1.md', NULL, 20, ?, '1')", (zlib.compress(b"Sec. 1."),))
        con.execute("INSERT INTO section_versions VALUES ('9-101', 1998, 'http://web.archive.org/web/1999/ars/9/101.htm')")
    con.close()
    # the item's packet file, as both readers had it (the form of packet/items/<item>.md)
    items = root / "packet" / "items"
    items.mkdir(parents=True)
    (items / "A900.md").write_text(PACKET)


@pytest.fixture
def served(tmp_path, monkeypatch):
    rs = _load("review_server")
    ap = sys.modules["audit_pages"]
    _fixture(tmp_path)
    monkeypatch.setattr(ap, "AUDIT", tmp_path)
    monkeypatch.delenv("AZLEX_AUDIT_DISAGREEMENTS", raising=False)
    monkeypatch.setenv("AZLEX_DB", str(tmp_path / "index.sqlite"))
    for k, v in {"QUEUE": tmp_path / "none.md", "DATES": tmp_path / "none2.md", "NAMES": tmp_path / "n.tsv",
                 "BILLS": tmp_path / "b.tsv", "OPINIONS": tmp_path / "o.tsv"}.items():  # fmt: skip
        monkeypatch.setattr(rs, k, v)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), rs.Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    here = {"Host": f"127.0.0.1:{port}", "Content-Type": "application/x-www-form-urlencoded"}

    def ask(method, path, form=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request(method, path, body=urllib.parse.urlencode(form or {}), headers=here)
        r = c.getresponse()
        return r.status, r.read().decode(), r.getheader("Location")

    try:
        yield ask, ap, tmp_path, rs.TOKEN
    finally:
        srv.shutdown()


def _no_side_labels(body: str) -> None:
    assert not re.search(r"(?i)\b(reader|side)[ _-]?[ab]\b", body)
    assert not re.search(r"(?i)\b[ab][ _-]?(reader|side)\b", body)
    assert not re.search(r">\s*[AB]\s*<", body)  # a bare letter as a label or a cell
    assert not re.search(r"(?i)(name|value|id|class|for)=['\"][ab]['\"]", body)  # nor a field, a value or a hook
    assert "first_is" not in body


def test_the_list_is_shortest_first_and_counts_only_saved_picks(served):
    ask, ap, root, token = served
    status, body, _ = ask("GET", "/audit/disagreements")
    assert status == 200 and "0 of 3 picked" in body
    assert body.index("aaaaaa000001") < body.index("bbbbbb000002") < body.index("cccccc000003")
    assert "3 entries the two machine readers judged differently" in ask("GET", "/audit")[1]
    assert ask("POST", "/audit/disagreements/bbbbbb000002", {"token": token, "pick": "index"})[0] == 303
    (root / "verdicts-human" / "disagreements" / "stray.json").write_text("{}")  # not an entry: not counted
    assert "1 of 3 picked" in ask("GET", "/audit/disagreements")[1]
    # a refused save (no pick) credits nothing
    assert ask("POST", "/audit/disagreements/cccccc000003", {"token": token, "note": "hm"})[0] == 400
    assert "1 of 3 picked" in ask("GET", "/audit/disagreements")[1]


@pytest.mark.parametrize(
    ("eid", "choice", "side"),
    [
        ("aaaaaa000001", "first", "B"),  # first_is B: the first reader is side B
        ("aaaaaa000001", "second", "A"),
        ("bbbbbb000002", "first", "A"),  # first_is A
        ("bbbbbb000002", "second", "B"),
        ("bbbbbb000002", "neither", "neither"),
        ("bbbbbb000002", "cannot_tell", "cannot_tell"),
    ],
)
def test_a_pick_is_stored_as_the_side_behind_it(served, eid, choice, side):
    ask, ap, root, token = served
    status, _, to = ask("POST", f"/audit/disagreements/{eid}", {"token": token, "pick": choice, "note": "ok"})
    assert status == 303 and to.startswith("/audit/disagreements")
    rec = json.loads((root / "verdicts-human" / "disagreements" / f"{eid}.json").read_text())
    assert rec["pick"] == side and rec["id"] == eid and rec["note"] == "ok"
    assert rec["item"] == ap.disagreement(eid)["item"] and rec["kind"] == ap.disagreement(eid)["kind"]
    assert rec["saved"].endswith("+00:00") and rec["read_by"] == "a human reviewer"
    # the page shows the saved pick as the person made it, by first or second, never by side
    body = ask("GET", f"/audit/disagreements/{eid}")[1]
    assert f"Picked (saved, not replaced):</b> {ap.PICKS[choice].replace(chr(39), '&#x27;')}" in body
    _no_side_labels(body)


def test_the_readers_are_shown_first_and_second_by_first_is_never_by_side(served):
    ask, _, _, _ = served
    status, body, _ = ask("GET", "/audit/disagreements/aaaaaa000001")  # first_is B
    assert status == 200 and body.index("First reader") < body.index("Second reader")
    assert body.index("First reader") < body.index("repeal of 9-101") < body.index("Second reader")
    assert body.index("Second reader") < body.index("not listed as missing")
    assert "B901" in body and "missing" in body and "(not shown in the answer)" in body
    assert "Laws 1991, ch. 7, sec. 3" in body and "<th>warned</th><td>no</td>" in body
    assert "<th>warned</th><td>not given</td>" in body
    for v in ("first", "second", "neither", "index", "cannot_tell"):
        assert f"name='pick' value='{v}'" in body
    for label in ("First reader is right", "Second reader is right", "Neither: both wrong", "Cannot tell from the text"):
        assert label in body
    assert "The index&#x27;s answer is right" in body
    _no_side_labels(body)
    body = ask("GET", "/audit/disagreements/bbbbbb000002")[1]  # first_is A
    assert body.index("First reader") < body.index("note alpha") < body.index("Second reader") < body.index("note beta")
    assert "1977-1996, in the 2026 compilation" in body and "effective 1990-09-15" in body
    _no_side_labels(body)
    _no_side_labels(ask("GET", "/audit/disagreements")[1])


def test_the_whole_unit_text_is_shown_from_the_index(served):
    ask, _, _, _ = served
    body = ask("GET", "/audit/disagreements/aaaaaa000001")[1]
    assert "is repealed. &lt;whole unit&gt;" in body and 'href="/img/20970/4.png"' in body
    assert "/audit/disagreements/aaaaaa000001/unit/11" in body
    status, alone, _ = ask("GET", "/audit/disagreements/aaaaaa000001/unit/11")
    assert status == 200 and "&lt;whole unit&gt;" in alone
    assert ask("GET", "/audit/disagreements/bbbbbb000002/unit/11")[0] == 404  # not this entry's unit
    assert ask("GET", "/audit/disagreements/ffffff000009")[0] == 404


def test_the_notes_are_escaped(served):
    ask, _, root, token = served
    body = ask("GET", "/audit/disagreements/aaaaaa000001")[1]
    assert "nothing &lt;b&gt;more&lt;/b&gt; &amp; &quot;quoted&quot;" in body and "<b>more</b>" not in body
    assert "repeal of 9-101 &lt;script&gt;" in body and "<script>" not in body
    assert "it says &#x27;is repealed&#x27;" in body
    hostile = "</pre><script>alert(1)</script>"
    assert ask("POST", "/audit/disagreements/aaaaaa000001", {"token": token, "pick": "first", "note": hostile})[0] == 303
    body = ask("GET", "/audit/disagreements/aaaaaa000001")[1]
    assert "&lt;/pre&gt;&lt;script&gt;alert(1)&lt;/script&gt;" in body and "<script>" not in body


def test_a_pick_is_saved_once_and_never_replaced(served):
    ask, _, root, token = served
    f = root / "verdicts-human" / "disagreements" / "cccccc000003.json"
    assert ask("POST", "/audit/disagreements/cccccc000003", {"pick": "first"})[0] == 403  # no token
    assert not f.exists()
    status, _, to = ask("POST", "/audit/disagreements/cccccc000003", {"token": token, "pick": "first"})
    assert status == 303 and to == "/audit/disagreements/aaaaaa000001"  # on to the next unpicked, shortest first
    first = f.read_text()
    status, body, _ = ask("POST", "/audit/disagreements/cccccc000003", {"token": token, "pick": "second"})
    assert status == 409 and "already saved" in body and "not replaced" in body
    assert f.read_text() == first and json.loads(first)["pick"] == "A"
    page = ask("GET", "/audit/disagreements/cccccc000003")[1]
    assert "Save my pick" not in page and "First reader is right" in page


def test_the_file_is_found_by_its_setting(served, monkeypatch):
    ask, ap, root, _ = served
    other = root / "elsewhere.jsonl"
    other.write_text(json.dumps(_entry("dddddd000004", 5, "A")) + "\n")
    monkeypatch.setenv("AZLEX_AUDIT_DISAGREEMENTS", str(other))
    assert ap.disagreements_file() == other
    assert "0 of 1 picked" in ask("GET", "/audit/disagreements")[1]


def _human(root: Path, monkeypatch, ap) -> None:
    """Two items of the human subsample: A910 required, A911 optional; an entry on each, among the shortest."""
    human = root / "packet" / "human"
    human.mkdir(parents=True)
    for name in ("A910", "A911"):
        (human / f"{name}.json").write_text(json.dumps({"item": name, "kind": "A", "title": f"section {name}"}))
    monkeypatch.setattr(ap, "OPTIONAL", frozenset({"A911"}))
    held = _entry("eeeeee000005", 10, "A", item="A910", answer="the answer of the held item")
    opt = _entry("ffffff000006", 20, "B", item="A911", answer="the answer of the optional item")
    with (root / "disagreements.jsonl").open("a") as f:
        f.write(json.dumps(held) + "\n" + json.dumps(opt) + "\n")


def _judged(root: Path, name: str) -> None:
    """The item's verdicts saved, as the two-step flow leaves them."""
    f = root / "verdicts-human" / f"{name}.md"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(f"---\nitem: {name}\nstage: verdicts\nread_by: a human reviewer\n---\n\n# {name}\n")


def test_an_entry_on_a_required_item_waits_for_the_items_own_read(served, monkeypatch):
    ask, ap, root, token = served
    _human(root, monkeypatch, ap)
    body = ask("GET", "/audit/disagreements")[1]
    # left off the list, counted, nothing of it shown
    assert "1 more are held back" in body and "A910" not in body and "the held item" not in body
    assert "0 of 4 picked" in body and "1 more held back" in ask("GET", "/audit")[1]
    status, page, _ = ask("GET", "/audit/disagreements/eeeeee000005")
    assert status == 403 and "Read this item first" in page and "href='/audit/A910'" in page
    assert "the held item" not in page and "note alpha" not in page
    assert ask("GET", "/audit/disagreements/eeeeee000005/open")[0] == 403
    assert ask("POST", "/audit/disagreements/eeeeee000005", {"token": token, "pick": "first"})[0] == 409
    assert not (root / "verdicts-human" / "disagreements" / "eeeeee000005.json").exists()
    # the next entry after a pick is never a held one
    assert ask("POST", "/audit/disagreements/cccccc000003", {"token": token, "pick": "index"})[2] == (
        "/audit/disagreements/aaaaaa000001"
    )
    # released once the item's verdicts are saved
    _judged(root, "A910")
    body = ask("GET", "/audit/disagreements")[1]
    assert "held back" not in body and body.index("eeeeee000005") < body.index("aaaaaa000001")
    assert "the held item" in body
    status, page, _ = ask("GET", "/audit/disagreements/eeeeee000005")
    assert status == 200 and "Save my pick" in page and "note alpha" in page
    assert ask("POST", "/audit/disagreements/eeeeee000005", {"token": token, "pick": "first"})[0] == 303
    rec = json.loads((root / "verdicts-human" / "disagreements" / "eeeeee000005.json").read_text())
    assert rec["pick"] == "A" and "item_read_blind_first" not in rec


def test_an_entry_on_an_optional_item_is_listed_last_and_opened_only_when_confirmed(served, monkeypatch):
    ask, ap, root, token = served
    _human(root, monkeypatch, ap)
    body = ask("GET", "/audit/disagreements")[1]
    assert "On optional items not yet judged: 1" in body and "ends the chance of a blind read" in body
    assert body.index("cccccc000003") < body.index("Optional items".lower()) < body.index("ffffff000006")
    assert "the optional item" not in body  # its answer is not on the list
    status, page, _ = ask("GET", "/audit/disagreements/ffffff000006")
    assert status == 200 and "href='/audit/disagreements/ffffff000006/open'" in page
    assert "the optional item" not in page and "note alpha" not in page and "Save my pick" not in page
    assert "<script" not in page and "confirm(" not in page  # a link, not a dialog
    status, page, _ = ask("GET", "/audit/disagreements/ffffff000006/open")
    assert status == 200 and "the optional item" in page and "Save my pick" in page
    _no_side_labels(page)
    assert ask("POST", "/audit/disagreements/ffffff000006", {"token": token, "pick": "first"})[0] == 303
    rec = json.loads((root / "verdicts-human" / "disagreements" / "ffffff000006.json").read_text())
    assert rec["pick"] == "B" and rec["item_read_blind_first"] is False
    assert "1 of 4 picked" in ask("GET", "/audit/disagreements")[1]


def test_an_entry_on_an_optional_item_is_ordinary_once_the_item_is_judged(served, monkeypatch):
    ask, ap, root, token = served
    _human(root, monkeypatch, ap)
    _judged(root, "A911")
    body = ask("GET", "/audit/disagreements")[1]
    assert "optional items not yet judged" not in body and "the optional item" in body
    assert body.index("ffffff000006") < body.index("aaaaaa000001")  # in its place, shortest first
    status, page, _ = ask("GET", "/audit/disagreements/ffffff000006")
    assert status == 200 and "Save my pick" in page and "/open'" not in page
    assert ask("POST", "/audit/disagreements/ffffff000006", {"token": token, "pick": "second"})[0] == 303
    rec = json.loads((root / "verdicts-human" / "disagreements" / "ffffff000006.json").read_text())
    assert rec["pick"] == "A" and "item_read_blind_first" not in rec


def test_an_entry_without_a_unit_shows_its_items_evidence_folded_with_the_first_open(served):
    ask, _, _, _ = served
    status, body, _ = ask("GET", "/audit/disagreements/cccccc000003")  # item A900, no unit on the entry
    assert status == 200 and "No act unit was given for this entry." in body
    assert "The evidence the readers had" in body and "(2 act units)" in body
    assert "&lt;packet passage&gt;" in body and "&lt;azleg text&gt;" in body
    assert body.count("<details class='unit' open>") == 1
    assert body.index("<details class='unit' open><summary><b>Laws 1991, ch. 7, sec. 3") < body.index("Laws 2025, ch. 37")
    # the compilation years link their snapshots; no image for them
    assert "href='http://web.archive.org/web/1999/ars/9/101.htm'" in body
    # what told a reader how to proceed (it names the answers file) and the subsample line are left out
    assert "answers/" not in body and "Human subsample" not in body
    # the unit alone comes from the index by its citation, not the packet's id (ids change between builds)
    status, alone, _ = ask("GET", "/audit/disagreements/cccccc000003/unit/90011")
    assert status == 200 and "&lt;whole unit&gt;" in alone
    assert ask("GET", "/audit/disagreements/cccccc000003/unit/90099")[0] == 404


def test_an_entry_with_units_opens_its_own_and_shows_the_item_evidence_too(served, monkeypatch):
    ask, ap, root, _ = served
    lines = [json.loads(x) for x in (root / "disagreements.jsonl").read_text().splitlines()]
    for d in lines:
        if d["id"] == "aaaaaa000001":
            d["item"], d["units"] = "A900", [90011]
    (root / "disagreements.jsonl").write_text("".join(json.dumps(d) + "\n" for d in lines))
    body = ask("GET", "/audit/disagreements/aaaaaa000001")[1]
    assert "<details class='unit' open><summary><b>Laws 1991, ch. 7, sec. 3" in body


def test_the_scan_frames_and_links_point_at_pages_the_server_has(served, tmp_path, monkeypatch):
    import gzip

    import pymupdf

    ask, ap, root, _ = served
    rs = sys.modules["review_server"]
    pdf = tmp_path / "pdf"
    pdf.mkdir()
    doc = pymupdf.open()
    for _ in range(9):
        doc.new_page()
    doc.save(pdf / "20970.pdf")
    monkeypatch.setattr(rs, "PDF", pdf)
    monkeypatch.setattr(rs, "CACHE", tmp_path / "cache")
    ocr = tmp_path / "ocr" / "20970"
    ocr.mkdir(parents=True)
    with gzip.open(ocr / "p0005.hocr.gz", "wt") as f:
        f.write("<span class='ocrx_word'>9-</span> <span>101.</span> Fees")
    monkeypatch.setattr(ap, "OCR", tmp_path / "ocr")
    ap.pages_holding.cache_clear()
    body = ask("GET", "/audit/disagreements/cccccc000003")[1]
    # the unit runs from its first page to the page the act's next unit opens on, and opens where its OCR holds the number
    assert "<iframe name='scan-90011' src='/img/20970/5.png' loading='lazy'" in body
    assert "Volume 20970, pages 4-7" in body
    pages = sorted({int(p) for p in re.findall(r"/img/20970/(\d+)\.png", body)})
    assert pages == [4, 5, 6, 7]
    for p in pages:  # what /img/<node>/<page>.png serves
        assert (png := rs.image("20970", p)) and png.startswith(b"\x89PNG")
    assert rs.image("20970", 10) is None  # past the volume's end: the page links stop at the unit's last page
    assert "<script" not in body


def test_an_azleg_act_links_its_source_and_has_no_scan(served):
    ask, _, _, _ = served
    body = ask("GET", "/audit/disagreements/cccccc000003")[1]
    i = body.index("Laws 2025, ch. 37, sec. 1")
    part = body[i : body.index("</details>", i)]
    assert "No scan: this act's text is azleg.gov's chaptered text." in part
    assert "href='https://example.org/laws/0037.pdf'" in part
    assert "<img" not in part and "<iframe" not in part and "/img/" not in part


def test_the_evidence_adds_no_side_label_and_no_script(served):
    ask, _, _, _ = served
    for eid in ("aaaaaa000001", "bbbbbb000002", "cccccc000003"):
        body = ask("GET", f"/audit/disagreements/{eid}")[1]
        _no_side_labels(body)
        assert "<script" not in body
