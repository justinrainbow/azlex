"""The review server's pages for a sampled audit's human items (scripts/review/audit_pages.py)."""

import http.client
import importlib.util
import json
import re
import sys
import threading
import urllib.parse
from http.server import ThreadingHTTPServer
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def _load(name):
    (path,) = SCRIPTS.glob(f"*/{name}.py")
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _packet(root: Path) -> None:
    human, answers = root / "packet" / "human", root / "packet" / "answers"
    human.mkdir(parents=True)
    answers.mkdir(parents=True)
    unit = {
        "uid": 7, "cite": "Laws 1990, ch. 5, sec. 2", "why": "its text holds the number", "node": "20970", "page": 3,
        "act": ["session: sine die 1990-06-01"], "passage": "Sec. 2. Section 9-101, Arizona Revised Statutes, is repealed.",
        "full": "Sec. 2. Section 9-101, Arizona Revised Statutes, is repealed. (whole text)",
    }  # fmt: skip
    (human / "A001.json").write_text(json.dumps({
        "item": "A001", "kind": "A", "title": "section 9-101", "stratum": "1977-1996, not in the 2026 compilation",
        "minutes": 6, "guide": "read first", "units": [unit], "compilations": [],
    }))  # fmt: skip
    (human / "B001.json").write_text(json.dumps({
        "item": "B001", "kind": "B", "title": "Laws 1990, ch. 5, sec. 2", "stratum": "act sections, 1986-1995",
        "minutes": 3, "units": [unit],
    }))  # fmt: skip
    (answers / "A001.json").write_text(json.dumps({"result": {"events": [
        {"year": 1990, "chapter": "5", "act_section": "2", "action": "repeal", "effective": "1990-09-15"}],
        "reused_number_eras": [{"until": 1985, "note": "", "events": [
            {"year": 1970, "chapter": "9", "act_section": "4", "action": "add", "effective": "1970-06-01",
             "condition_failed": 1}]}],
        "predecessor": {"section": "9-100", "renumbered_by": "Laws 1986, ch. 3"},
        "scheduled_repeal": [{"kind": "repeal", "date": "2031-01-01", "act_citation": "L20, Ch. 4, sec. 9"}],
    }}))  # fmt: skip
    (answers / "B001.json").write_text(json.dumps({"act_section_rows": [
        {"section": "9-101", "action": "repeal", "confidence": "high"}]}))  # fmt: skip


def test_an_audit_item_shows_the_index_answer_only_after_the_readers_own_reading_and_credits_only_what_is_marked(
    tmp_path, monkeypatch
):
    rs = _load("review_server")
    ap = sys.modules["audit_pages"]
    _packet(tmp_path)
    monkeypatch.setattr(ap, "AUDIT", tmp_path)
    for k, v in {"QUEUE": tmp_path / "none.md", "DATES": tmp_path / "none2.md", "NAMES": tmp_path / "n.tsv",
                 "BILLS": tmp_path / "b.tsv", "OPINIONS": tmp_path / "o.tsv"}.items():  # fmt: skip
        monkeypatch.setattr(rs, k, v)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), rs.Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    here = {"Host": f"127.0.0.1:{port}", "Content-Type": "application/x-www-form-urlencoded"}

    def ask(method, path, form=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request(method, path, body=urllib.parse.urlencode(form or {}, doseq=True), headers=here)
        r = c.getresponse()
        return r.status, r.read().decode(), r.getheader("Location")

    try:
        status, body, _ = ask("GET", "/audit")
        # shortest first, with the set's time
        assert status == 200 and body.index("B001") < body.index("A001") and "2 left" in body and "9 minutes" in body
        # the optional items: listed after the read's own items, whose time comes first; not counted as left
        monkeypatch.setattr(ap, "OPTIONAL", frozenset({"A001"}))
        body = ask("GET", "/audit")[1]
        assert "about 0.1 hours (3 minutes)" in body and "Optional: 1 long items" in body and "1 left" in body
        assert body.index("(3 minutes)") < body.index("B001") < body.index("Optional") < body.index("A001")
        assert "optional</span>" in body and "1 of 1 left" in ask("GET", "/")[1]
        monkeypatch.setattr(ap, "OPTIONAL", frozenset())
        status, front, _ = ask("GET", "/")
        assert 'href="/audit"' in front
        status, body, _ = ask("GET", "/audit/A001")
        assert status == 200 and "is repealed" in body and "Save my reading" in body
        assert "1977-1996" not in body  # the stratum comes from the index's history: not shown
        assert "1990-09-15" not in body and "<h2>The index's answer</h2>" not in body  # not before the reading
        assert ask("GET", "/audit/A001/unit/7")[1].count("(whole text)") == 1
        # a verdict before the reading, and a reading without the page's token, are refused
        assert (m := re.search(r"name='token' value='([^']+)'", body))
        token = m.group(1)
        assert ask("POST", "/audit/A001/verdict", {"token": token, "v0": "agrees"})[0] == 409
        assert ask("POST", "/audit/A001/reading", {"events": "1990 ch. 5 sec. 2 repeals it"})[0] == 403
        status, _, to = ask("POST", "/audit/A001/reading", {"token": token, "events": "1990 ch. 5 sec. 2 repeals it"})
        assert status == 303 and to == "/audit/A001"
        saved = (tmp_path / "verdicts-human" / "A001.md").read_text()
        assert "stage: reading" in saved and "read_by: a human reviewer" in saved and "repeals it" in saved
        # the reading is kept as first saved
        assert ask("POST", "/audit/A001/reading", {"token": token, "events": "changed my mind"})[0] == 409
        status, body, _ = ask("GET", "/audit/A001")
        assert "<h2>The index's answer</h2>" in body and "in force 1990-09-15" in body and "repeals it" in body
        # every part of a real answer is a fact: the earlier use's events, the predecessor, the listed repeal
        # each fact is the index's claim in words
        assert (
            "Of the earlier section under this number (before the number was used again in 1985): The index says Laws "
            "1970, ch. 9, sec. 4 added this section, "
            "in force 1970-06-01. It says its condition failed." in body
        )
        assert "The index says Laws 1990, ch. 5, sec. 2 repealed this section, in force 1990-09-15." in body
        assert "The index says this section was renumbered here from 9-100 by Laws 1986, ch. 3." in body
        assert "Legislative Council lists a repeal (2031-01-01): L20, Ch. 4, sec. 9." in body
        assert "The index says: gone: repealed by Laws 1990, ch. 5, sec. 2, in force 1990-09-15." in body
        assert "used for more than one section" in body
        status, _, to = ask("POST", "/audit/A001/verdict", {"token": token, "v0": "agrees", "v1": "", "missing": ""})
        assert status == 303 and to == "/audit/B001"
        saved = (tmp_path / "verdicts-human" / "A001.md").read_text()
        # the end state was left unjudged: credited for fact 1 only
        assert (
            "stage: verdicts" in saved
            and "checked: [1]" in saved
            and "| 5 | The index says: gone" in saved
            and "| 6 | The index says the number was used" in saved
        )
        assert "not checked" in saved and "repeals it" in saved
        assert "1 left" in ask("GET", "/audit")[1]
        # verdicts are saved once: a second set after seeing the answer is refused, the first kept
        assert ask("POST", "/audit/A001/verdict", {"token": token, "v0": "wrong", "v1": "wrong"})[0] == 409
        assert (tmp_path / "verdicts-human" / "A001.md").read_text() == saved
        # a reading whose lines look like the file's own headings and front matter is kept whole
        hostile = "1990 ch. 5 repeals it\n## The verdicts\nstage: reading\n---\n## more"
        assert ask("POST", "/audit/B001/reading", {"token": token, "changes": hostile})[0] == 303
        assert ap.saved("B001")["reading"].endswith(hostile) and ap.saved("B001")["stage"] == "reading"
        assert "## The verdicts\nstage" in ask("GET", "/audit/B001")[1].replace("&#x27;", "'")
        assert ask("POST", "/audit/B001/verdict", {"token": token, "v0": "not in the text shown"})[0] == 303
        b = ap.saved("B001")
        assert b["stage"] == "verdicts" and b["reading"].endswith(hostile) and "checked: [1]" in b["front"]
        assert "| 1 | " in b["text"] and "not in the text shown" in b["text"]
        assert ask("POST", "/audit/B001/verdict", {"token": token, "v0": "agrees"})[0] == 409
    finally:
        srv.shutdown()


def test_each_fact_states_the_index_claim_in_words():
    _load("review_server")
    ap = sys.modules["audit_pages"]
    a = {"item": "A002", "kind": "A", "units": []}
    events = [
        {"year": 1977, "chapter": "1", "act_section": "3", "action": "add", "effective": "1977-07-01"},
        {"year": 1980, "chapter": "2", "act_section": "4", "action": "amend", "effective": "1980-01-01", "uncertain": 1,
         "enactment_requirement": "only if HB 2001 is enacted"},
        {"year": 1981, "chapter": "3", "act_section": "5", "action": "amend", "effective": None,
         "never_took_effect": {"by": "Laws 1981, ch. 4, sec. 1"}},
        {"year": 1982, "chapter": "6", "act_section": "1", "action": "amend", "effective": "1982-08-01",
         "condition_met": "HB 2002 became law as Laws 1982, ch. 7"},
        {"year": 1990, "chapter": "8", "act_section": "2", "action": "renumber", "new_number": "9-102", "effective": "1990-09-15"},
    ]  # fmt: skip
    back = {"year": 2022, "chapter": "386", "act_section": "2", "action": "amend", "effective": "2022-09-24",
            "applies_from": "2021-01-01"}  # fmt: skip
    cond = {"year": 2002, "chapter": "288", "act_section": "22", "action": "amend", "effective": "2003-01-01",
            "uncertain": 1, "effective_kind": "conditional",
            "effective_source": "the act's own effective-date clause, on a condition the index does not settle"}  # fmt: skip
    assert ap.facts(a, {"result": {"events": [cond]}})[0] == (
        "The index says Laws 2002, ch. 288, sec. 22 amended this section, in force 2003-01-01 (the day is uncertain). It "
        "marks the change as conditional, on a condition it does not settle."
    )
    assert ap.facts(a, {"result": {"events": [back]}})[0] == (
        "The index says Laws 2022, ch. 386, sec. 2 amended this section, in force 2022-09-24, applying back to 2021-01-01 "
        "(retroactive)."
    )
    fs = ap.facts(a, {"result": {"events": events}, "coverage": {"snapshot_years_for_section": [1998, 1999]}})
    assert fs[:5] == [
        "The index says Laws 1977, ch. 1, sec. 3 added this section, in force 1977-07-01.",
        "The index says Laws 1980, ch. 2, sec. 4 amended this section, in force 1980-01-01 (the day is uncertain). It "
        "marks the change as conditional.",
        "The index says Laws 1981, ch. 3, sec. 5 amended this section, with no day the index can give. It says this "
        "change never took effect (Laws 1981, ch. 4, sec. 1).",
        "The index says Laws 1982, ch. 6, sec. 1 amended this section, in force 1982-08-01. It says its condition was "
        "met: HB 2002 became law as Laws 1982, ch. 7.",
        "The index says Laws 1990, ch. 8, sec. 2 renumbered this section as 9-102, in force 1990-09-15.",
    ]
    assert fs[5] == (
        "The index says: gone: renumbered as 9-102 by Laws 1990, ch. 8, sec. 2, in force 1990-09-15. It lists 5 changes "
        "to this section (counting 2 it marks conditional or never in force), the last listed by Laws 1990, ch. 8, and "
        "holds its text in the compilations of 1998 and 1999."
    )
    # no change listed (A136's shape): in force, and the compilations that hold it
    assert ap.facts(a, {"result": {"events": []}, "coverage": {"snapshot_years_for_section": [1998, 2003, 2026]}}) == [
        "The index says: in force now. It lists no change to this section, and holds its text in the compilations of "
        "1998, 2003 and 2026."
    ]
    # a change that never took effect leaves the section in force
    gone = [{"year": 1999, "chapter": "1", "act_section": "1", "action": "repeal", "effective": "1999-08-06",
             "never_took_effect": {"by": "Laws 1999, ch. 2"}}]  # fmt: skip
    assert ap.facts(a, {"result": {"events": gone}})[-1].startswith("The index says: in force now.")
    # an act section's rows, and none (B039's shape)
    b = {"item": "B002", "kind": "B", "units": []}
    rows = [
        {"section": "9-101", "action": "amend", "confidence": "high"},
        {"section": "9-102", "action": "renumber", "new_number": "9-103", "confidence": "low"},
        {"section": None, "scope_title": "9", "scope_chapter": "2", "action": "add", "confidence": "high"},
    ]
    assert ap.facts(b, {"act_section_rows": rows}) == [
        "The index says this act section amends section 9-101 (the index rates its own reading: high confidence).",
        "The index says this act section renumbers section 9-102 as 9-103 (the index rates its own reading: low confidence).",
        "The index says this act section adds title 9 chapter 2 (the index rates its own reading: high confidence).",
    ]
    assert ap.facts(b, {"act_section_rows": []}) == [ap.NO_ROW]
    assert ap.NO_ROW.startswith("The index says this act section changes no section of the Arizona Revised Statutes")


def _serve(tmp_path, monkeypatch):
    rs = _load("review_server")
    ap = sys.modules["audit_pages"]
    monkeypatch.setattr(ap, "AUDIT", tmp_path)
    for k, v in {"QUEUE": tmp_path / "none.md", "DATES": tmp_path / "none2.md", "NAMES": tmp_path / "n.tsv",
                 "BILLS": tmp_path / "b.tsv", "OPINIONS": tmp_path / "o.tsv"}.items():  # fmt: skip
        monkeypatch.setattr(rs, k, v)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), rs.Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    here = {"Host": f"127.0.0.1:{port}", "Content-Type": "application/x-www-form-urlencoded"}

    def ask(method, path, form=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request(method, path, body=urllib.parse.urlencode(form or {}, doseq=True), headers=here)
        r = c.getresponse()
        return r.status, r.read().decode(), r.getheader("Location")

    return srv, ap, ask


def test_the_reading_prompts_for_an_item_with_no_act_text_and_for_an_act_section(tmp_path, monkeypatch):
    _packet(tmp_path)
    human = tmp_path / "packet" / "human"
    (human / "A002.json").write_text(json.dumps({"item": "A002", "kind": "A", "title": "section 12-1838", "minutes": 3,
        "units": [], "compilations": [{"years": "1998-2026", "place": "title 12", "heading": "Relief", "text": "x"}]}))  # fmt: skip
    (tmp_path / "packet" / "answers" / "A002.json").write_text(json.dumps({"result": {"events": []}}))
    srv, ap, ask = _serve(tmp_path, monkeypatch)
    try:
        body = ask("GET", "/audit/A002")[1]
        assert ap.READ_NO_UNIT in body and "The changes you find" not in body
        assert "The index says: in force now" not in body  # the claims wait for the reading
        body = ask("GET", "/audit/B001")[1]
        assert ap.READ_B in body and "if none, write none and say what the section is" in body
        assert "The index says this act section repeals" not in body
        assert "An item with no act text" in body and "An act section that changes nothing" in body  # the help block
        assert (tm := re.search(r"name='token' value='([^']+)'", body))
        token = tm.group(1)
        assert ask("POST", "/audit/A002/reading", {"token": token, "events": "1998-2026, unchanged"})[0] == 303
        assert "The index says: in force now. It lists no change to this section" in ask("GET", "/audit/A002")[1]
    finally:
        srv.shutdown()


def _practice(root: Path) -> None:
    items, answers, model = (root / "practice" / x for x in ("items", "answers", "model"))
    for f in (items, answers, model):
        f.mkdir(parents=True)
    (items / "P01.json").write_text(json.dumps({"item": "P01", "kind": "B", "title": "Laws 1958, ch. 1, sec. 9",
        "teaches": "an act section that changes nothing", "minutes": 2, "units": [{"uid": 3, "cite": "Laws 1958, ch. 1, sec. 9",
        "why": "the drawn act section", "passage": "Sec. 9. Emergency ...", "full": "Sec. 9. Emergency ... (whole)"}]}))  # fmt: skip
    (answers / "P01.json").write_text(json.dumps({"act_section_rows": []}))
    (model / "P01.json").write_text(json.dumps({"reading": "None: an emergency clause.", "lesson": "No row is right here.",
        "facts": [{"verdict": "agrees", "why": "an emergency clause changes no statute"}]}))  # fmt: skip


def test_practice_saves_apart_shows_a_model_answer_after_the_verdicts_and_clears_only_its_own_folder(tmp_path, monkeypatch):
    _packet(tmp_path)
    _practice(tmp_path)
    # a real item's model answer, if one were ever written, is not shown
    (tmp_path / "practice" / "model" / "B001.json").write_text(json.dumps({"lesson": "REAL-ITEM-LESSON"}))
    srv, ap, ask = _serve(tmp_path, monkeypatch)
    try:
        status, body, _ = ask("GET", "/audit/practice")
        assert status == 200 and "P01" in body and "an act section that changes nothing" in body
        assert "practice" in ask("GET", "/audit")[1]  # linked from the audit's front page
        assert (tm := re.search(r"name='token' value='([^']+)'", body))
        token = tm.group(1)
        body = ask("GET", "/audit/practice/P01")[1]
        assert "Save my reading" in body and "action='/audit/practice/P01/reading'" in body and "model answer" in body
        assert "No row is right here" not in body
        assert ask("POST", "/audit/practice/P01/verdict", {"token": token})[0] == 409
        assert ask("POST", "/audit/practice/P01/reading", {"changes": "none"})[0] == 403  # no token
        assert ask("POST", "/audit/practice/P01/reading", {"token": token, "changes": "none: emergency"})[0] == 303
        body = ask("GET", "/audit/practice/P01")[1]
        assert ap.NO_ROW in body and "No row is right here" not in body  # the model answer waits for the verdicts
        status, _, to = ask("POST", "/audit/practice/P01/verdict", {"token": token, "v0": "agrees"})
        assert status == 303 and to == "/audit/practice/P01"
        body = ask("GET", "/audit/practice/P01")[1]
        assert "The model answer" in body and "an emergency clause changes no statute" in body and "No row is right here" in body
        # nothing under the real verdicts; the real front page and counts unchanged
        assert not (tmp_path / "verdicts-human").exists()
        assert (tmp_path / "verdicts-practice" / "P01.md").exists()
        assert "practice: true" in (tmp_path / "verdicts-practice" / "P01.md").read_text()
        assert "2 left" in ask("GET", "/audit")[1]
        # a real item never shows a model answer, before or after its verdicts
        ask("POST", "/audit/B001/reading", {"token": token, "changes": "repeals 9-101"})
        ask("POST", "/audit/B001/verdict", {"token": token, "v0": "agrees"})
        assert "REAL-ITEM-LESSON" not in ask("GET", "/audit/B001")[1]
        assert "The model answer" not in ask("GET", "/audit/B001")[1]
        # a real item's id is not a practice item, nor a practice id a real item
        assert ask("GET", "/audit/practice/B001")[0] == 404 and ask("GET", "/audit/P01")[0] == 404
        assert ask("POST", "/audit/practice/B001/reading", {"token": token, "changes": "x"})[0] == 404
        # clear: only the practice answers go; a file of another name, a link out of the folder and the real verdicts stay
        keep = tmp_path / "verdicts-practice" / "notes.md"
        keep.write_text("mine")
        outside = tmp_path / "outside.md"
        outside.write_text("outside")
        (tmp_path / "verdicts-practice" / "P02.md").symlink_to(outside)
        real = (tmp_path / "verdicts-human" / "B001.md").read_text()
        assert ask("POST", "/audit/practice/clear", {})[0] == 403  # the token
        status, _, to = ask("POST", "/audit/practice/clear", {"token": token})
        assert status == 303 and to == "/audit/practice"
        assert not (tmp_path / "verdicts-practice" / "P01.md").exists()
        assert keep.read_text() == "mine" and outside.read_text() == "outside"
        assert (tmp_path / "verdicts-practice" / "P02.md").is_symlink()
        assert (tmp_path / "verdicts-human" / "B001.md").read_text() == real
        assert ask("POST", "/audit/practice/../B001/clear", {"token": token})[0] == 404
    finally:
        srv.shutdown()
