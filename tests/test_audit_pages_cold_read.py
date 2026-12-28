"""The audit pages after a cold read of the practice items: each fact states the index's whole claim (a repeal of one
version, a retroactive mark with no day, the year a number was used again), states only the claim (how to judge it is
in the guide), the texts come before the form at both steps, the verdicts are shown back as saved, and no file path."""

import json
import re
import sys

from tests.test_audit_pages import _load, _packet, _practice, _serve


def _token(body: str) -> str:
    assert (m := re.search(r"name='token' value='([^']+)'", body))
    return m.group(1)


def _facts():
    _load("review_server")
    return sys.modules["audit_pages"]


def test_a_repeal_of_one_version_says_so_and_a_retroactive_mark_with_no_day_is_stated():
    ap = _facts()
    a = {"item": "A009", "kind": "A", "units": []}
    one = {"year": 2022, "chapter": "386", "act_section": "1", "action": "repeal", "effective": "2022-09-24",
           "applies_from": "2021-01-01", "effective_kind": "retroactive",
           "version_only": {"version": "as amended by Laws 2021, chapter 403, section 16"}}  # fmt: skip
    nod = {"year": 2021, "chapter": "322", "act_section": "1", "action": "add", "effective": "2021-09-29",
           "effective_kind": "retroactive"}  # fmt: skip
    assert ap.facts(a, {"result": {"events": [one]}})[0] == (
        "The index says Laws 2022, ch. 386, sec. 1 repealed this section, only the version as amended by Laws 2021, "
        "chapter 403, section 16, in force 2022-09-24, applying back to 2021-01-01 (retroactive)."
    )
    assert ap.facts(a, {"result": {"events": [nod]}})[0] == (
        "The index says Laws 2021, ch. 322, sec. 1 added this section, in force 2021-09-29, and marks it retroactive, "
        "with no day it reaches back to."
    )


def test_an_earlier_section_under_the_number_is_dated_by_the_year_the_number_was_used_again():
    ap = _facts()
    a = {"item": "A009", "kind": "A", "units": []}
    r = {"events": [{"year": 1996, "chapter": "66", "act_section": "1", "action": "add", "effective": "1996-07-20"}],
         "reused_number_eras": [{"until": 1996, "events": [
             {"year": 1994, "chapter": "287", "act_section": "3", "action": "repeal", "effective": "1994-07-17"}]}]}  # fmt: skip
    fs = ap.facts(a, {"result": r})
    assert fs[1].startswith("Of the earlier section under this number (before the number was used again in 1996): ")
    assert fs[-1] == (
        "The index says the number was used for more than one section: the facts marked as of the earlier section "
        "belong to a section before the number was used again in 1996, the others to the section that holds the number "
        "since."
    )
    assert not any("ended in" in f or "until" in f for f in fs)


def test_a_fact_states_the_claim_only_and_the_guide_says_how_to_judge():
    ap = _facts()
    assert "Agree" not in ap.NO_ROW and "agree" not in ap.NO_ROW
    for f in ap.facts({"item": "B009", "kind": "B", "units": []}, {"act_section_rows": [{"section": "9-1", "action": "amend"}]}):
        assert "agree" not in f.lower() and "wrong" not in f.lower()
    for words in ("What you judge.", "a marking the text shows", "Anything else it leaves out (a retroactive reach",
                  "nothing else on the page settles",
                  "A retroactive clause does not move", "The compilations.", "governs it, even in an emergency act"):  # fmt: skip
        assert words in ap.HELP


def test_the_texts_come_before_the_form_at_both_steps_and_no_file_path_is_shown(tmp_path, monkeypatch):
    _packet(tmp_path)
    srv, ap, ask = _serve(tmp_path, monkeypatch)
    try:
        body = ask("GET", "/audit/A001")[1]
        assert body.index("<h2>The act text</h2>") < body.index("An example") < body.index("Save my reading")
        assert "this act section's whole text" in body and "Shown because its text holds the number." in body
        assert "verdicts-human" not in body
        assert str(tmp_path) not in body
        # before the reading, no claim of this item's answer: only the folded example's, on an act outside the sample
        assert "The index says" not in body.replace(ap.EXAMPLE, "")
        token = _token(body)
        assert ask("POST", "/audit/A001/reading", {"token": token, "events": "1990 ch. 5 sec. 2 repeals it"})[0] == 303
        body = ask("GET", "/audit/A001")[1]
        assert (
            body.index("<h2>The act text</h2>") < body.index("Your reading (saved)") < body.index("<h2>The index's answer</h2>")
        )
        assert "verdicts-human" not in body
        assert str(tmp_path) not in body
        assert "credited" not in body
        assert "The data behind the facts above" in body
    finally:
        srv.shutdown()


def test_the_verdicts_are_shown_back_as_saved_word_for_word(tmp_path, monkeypatch):
    _packet(tmp_path)
    _practice(tmp_path)
    srv, ap, ask = _serve(tmp_path, monkeypatch)
    try:
        token = _token(ask("GET", "/audit/practice/P01")[1])
        assert ask("POST", "/audit/practice/P01/reading", {"token": token, "changes": "none: emergency"})[0] == 303
        form = {"token": token, "v0": "agrees", "n0": "sec. 9 is the emergency clause", "missing": "none I saw",
                "note": "the whole text was the same"}  # fmt: skip
        assert ask("POST", "/audit/practice/P01/verdict", form)[0] == 303
        body = ask("GET", "/audit/practice/P01")[1]
        shown = body[body.index("Your verdicts (saved") :]
        for words in ("agrees", "sec. 9 is the emergency clause", "none I saw", "the whole text was the same"):
            assert words in shown
        # the model answer's "yours" column is the verdict and the note, as saved
        assert "<td>agrees: sec. 9 is the emergency clause</td>" in body
        saved = (tmp_path / "verdicts-practice" / "P01.md").read_text()
        assert "| agrees |  | sec. 9 is the emergency clause |" in saved and "none I saw" in saved
        front = ask("GET", "/audit/practice")[1]
        assert "verdicts-practice" not in front and "shortest first" in front
        # a real item's saved verdicts are shown back too, and the form is gone
        token = _token(ask("GET", "/audit/A001")[1])
        ask("POST", "/audit/A001/reading", {"token": token, "events": "x"})
        ask("POST", "/audit/A001/verdict", {"token": token, "v0": "wrong", "n0": "the day is 1990-09-16"})
        body = ask("GET", "/audit/A001")[1]
        assert "Your verdicts (saved" in body and "the day is 1990-09-16" in body and "Save my verdicts" not in body
        assert "The model answer" not in body
    finally:
        srv.shutdown()


def test_the_example_is_left_off_the_practice_item_it_is_drawn_from(tmp_path, monkeypatch):
    _packet(tmp_path)
    _practice(tmp_path)
    items = tmp_path / "practice" / "items"
    d = json.loads((items / "P01.json").read_text())
    (items / "P02.json").write_text(json.dumps({**d, "item": "P02", "title": "section 12-907"}))
    (tmp_path / "practice" / "answers" / "P02.json").write_text(json.dumps({"act_section_rows": []}))
    srv, ap, ask = _serve(tmp_path, monkeypatch)
    try:
        assert "An example" in ask("GET", "/audit/practice/P01")[1]
        assert "An example" not in ask("GET", "/audit/practice/P02")[1]
        assert "An example" in ask("GET", "/audit/A001")[1]
    finally:
        srv.shutdown()


def test_a_unit_lists_the_acts_sections_folded_by_their_opening_lines(tmp_path, monkeypatch):
    _packet(tmp_path)
    f = tmp_path / "packet" / "human" / "A001.json"
    d = json.loads(f.read_text())
    d["units"][0]["sections"] = ["sec. 1: Section 1. Section 9-101 is amended", "sec. 2: Sec. 2. Effective date <b>"]
    f.write_text(json.dumps(d))
    srv, ap, ask = _serve(tmp_path, monkeypatch)
    try:
        body = ask("GET", "/audit/A001")[1]
        assert "<details><summary class='why'>The act's sections (2), by the opening line of each</summary>" in body
        assert "sec. 2: Sec. 2. Effective date &lt;b&gt;" in body
        # a unit without the list (an older packet) shows none
        d["units"][0].pop("sections")
        f.write_text(json.dumps(d))
        assert "The act's sections" not in ask("GET", "/audit/A001")[1]
    finally:
        srv.shutdown()


def test_a_wrong_fact_about_a_change_saves_which_part_and_shows_it_back(tmp_path, monkeypatch):
    _packet(tmp_path)
    srv, ap, ask = _serve(tmp_path, monkeypatch)
    try:
        token = _token(ask("GET", "/audit/A001")[1])
        assert ask("POST", "/audit/A001/reading", {"token": token, "events": "1990 ch. 5 sec. 2 repeals it"})[0] == 303
        body = ask("GET", "/audit/A001")[1]
        fs = ap.facts(ap.item("A001"), ap.index_answer("A001"))
        events = [i for i, f in enumerate(fs) if ap.has_parts(f)]
        others = [i for i, f in enumerate(fs) if not ap.has_parts(f)]
        assert events and others  # the sample item has both kinds
        for i in events:
            assert all(f"name='p{i}' value='{p}'" in body for p in ap.PARTS)
        for i in others:
            assert f"name='p{i}'" not in body  # the end state, the predecessor, a listed repeal: one verdict
        e, o = events[0], others[0]
        form = {"token": token, f"v{e}": "wrong", f"p{e}": ["the marking", "the day"], f"n{e}": "a | pipe",
                f"v{o}": "agrees", f"p{o}": ["the day"]}  # fmt: skip
        assert ask("POST", "/audit/A001/verdict", form)[0] == 303
        saved = (tmp_path / "verdicts-human" / "A001.md").read_text()
        assert "| # | fact | verdict | part | note |" in saved
        rows = {r["n"]: r for r in ap.verdict_rows(saved)}
        # the parts in their fixed order, the note as typed (a pipe kept out of the table), none on another kind of fact
        assert (rows[str(e + 1)]["verdict"], rows[str(e + 1)]["part"], rows[str(e + 1)]["note"]) == (
            "wrong",
            "the day; the marking",
            "a / pipe",
        )
        assert (rows[str(o + 1)]["verdict"], rows[str(o + 1)]["part"]) == ("agrees", "")
        assert len(rows) == len(fs)
        body = ask("GET", "/audit/A001")[1]
        shown = body[body.index("Your verdicts (saved") :]
        assert "| wrong | the day; the marking | a / pipe |" in shown
    finally:
        srv.shutdown()


def test_a_part_ticked_on_a_fact_not_marked_wrong_is_saved_as_ticked(tmp_path, monkeypatch):
    _packet(tmp_path)
    srv, ap, ask = _serve(tmp_path, monkeypatch)
    try:
        token = _token(ask("GET", "/audit/A001")[1])
        ask("POST", "/audit/A001/reading", {"token": token, "events": "x"})
        fs = ap.facts(ap.item("A001"), ap.index_answer("A001"))
        e = next(i for i, f in enumerate(fs) if ap.has_parts(f))
        ask("POST", "/audit/A001/verdict", {"token": token, f"v{e}": "cannot tell", f"p{e}": "the day"})
        row = ap.verdict_rows((tmp_path / "verdicts-human" / "A001.md").read_text())[e]
        assert (row["verdict"], row["part"]) == ("cannot tell", "the day")
    finally:
        srv.shutdown()


def test_a_page_saved_before_parts_were_asked_still_reads(tmp_path, monkeypatch):
    """The two trial pages were saved with four columns: they load, show back and score as before, with no part."""
    _packet(tmp_path)
    old = (
        "---\nitem: A001\nstage: verdicts\nreading_saved: 2026-12-12T17:18:14\nverdicts_saved: 2026-12-12T17:19:00\n"
        "checked: [1]\nread_by: a human reviewer\n---\n\n# A001: section 9-101\n\n## The reader's own reading\n\n"
        "**Changes.**\n\n    my reading\n\n## The verdicts\n\nEach fact of the index's answer, as a human reviewer "
        "judged it after saving the reading above. A fact marked not checked is not credited.\n\n"
        "| # | fact | verdict | note |\n|---|---|---|---|\n| 1 | The end state | cannot tell |  |\n"
        "| 2 | Another | wrong | the day |\n\n**Changes the index lacks.**\n\nnone given\n"
    )
    (tmp_path / "verdicts-human").mkdir()
    (tmp_path / "verdicts-human" / "A001.md").write_text(old)
    srv, ap, ask = _serve(tmp_path, monkeypatch)
    try:
        s = ap.saved("A001")
        assert s["stage"] == "verdicts" and s["reading"] == "**Changes.**\n\nmy reading"
        assert [(r["n"], r["verdict"], r["part"], r["note"]) for r in ap.verdict_rows(s["text"])] == [
            ("1", "cannot tell", "", ""),
            ("2", "wrong", "", "the day"),
        ]
        assert ap._saved_rows(s) == [("1", "cannot tell", ""), ("2", "wrong", "the day")]
        body = ask("GET", "/audit/A001")[1]
        assert "| 2 | Another | wrong | the day |" in body and "Save my verdicts" not in body
    finally:
        srv.shutdown()
