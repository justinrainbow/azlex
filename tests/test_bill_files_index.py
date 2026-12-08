"""The bill files' facts from the forms to the tools: a session file written from S.B. 1271's 1996 history report
(node 81754) and H.B. 2001's (80318), read back, indexed beside an act, and answered by get_bills, get_bill_file and
get_sponsors only when asked (bill_files=True)."""

import json
import sqlite3

from azlex_mcp import store
from azlex_tools import index, sessions_data
from azlex_tools.bill_files import facts
from azlex_tools.bill_files import forms as F
from tests.test_bill_files_forms import HB2001, SB1271

SLUG = "42nd-legislature-2nd-regular-session"


def _file(node, collection, bill, rows):
    form = F.history_report(rows, (1996, 1997))
    form["pages"] = [1]
    return {"node_id": node, "collection": collection, "bill": bill, "pages": 3, "forms": [form]}


def _session_file(tmp_path):
    session = sessions_data.load()[SLUG]
    bills = [
        facts.settle_bill(SLUG, 1996, "HB2001", [_file("80318", "house", "HB2001", HB2001)], session, None),
        facts.settle_bill(SLUG, 1996, "SB1271", [_file("81754", "senate", "SB1271", SB1271)], session, None),
    ]
    path = tmp_path / "1996" / SLUG / facts.OUT_NAME
    path.parent.mkdir(parents=True)
    path.write_text(facts.render(session, bills, {"files": 2}), encoding="utf-8")
    return path, bills


def test_the_settled_facts(tmp_path):
    _, bills = _session_file(tmp_path)
    hb, sb = bills
    assert hb["outcome"]["value"] == "held" and hb["outcome"]["confidence"] == "medium"
    assert sb["outcome"]["value"] == "signed" and sb["chapter"]["value"] == 190 and sb["signed"]["value"] == "1996-04-16"
    third = [e for e in sb["events"] if e["event"] == "third reading"]
    assert [(e["chamber"], e["counts"], e["counts_check"]) for e in third] == [
        ("senate", [27, 3, 0, 0], "seats"),
        ("house", [57, 2, 1, 0], "seats"),
    ]


COVER = "House of Representatives\nmemo\n1979\nSENATE BILL 1199 - SIGNED BY GOVERNOR\nCHAPTER 168 - LAWS OF 1979\n"


def test_a_page_only_the_vision_readers_read(tmp_path):
    # Tesseract left 296003's cover blank; both readers read it alike: the outcome and chapter are high, and a fact
    # one reader alone gives would be low
    from azlex_tools.bill_files import pages

    ocr = tmp_path / "ocr"
    (ocr / "296003").mkdir(parents=True)
    (ocr / "296003" / "p0001.txt").write_text("\n", encoding="utf-8")
    vlm = tmp_path / "vlm"
    for d in ("glm-ocr-c1-wholepage", "deepseek-ocr-2-c1"):
        (vlm / d).mkdir(parents=True)
        (vlm / d / "296003_p0001.txt").write_text(COVER, encoding="utf-8")
    vision = pages.vision_index(vlm)
    assert set(vision[("296003", 1)]) == {"glm", "deepseek"}
    session = sessions_data.load()["34th-legislature-1st-regular-session"]
    row = {"node_id": "296003", "title": "1979 34th Legislature, 1st Regular Session-House, Senate Bill 1199"}
    f = facts.read_file(row, session, ocr, vision)
    assert [x["form"] for x in f["forms"]] == ["cover memo"] and f["forms"][0]["reading"] == "vision"
    b = facts.settle_bill(session.slug, 1979, "SB1199", [f], session, None)
    assert b["outcome"]["value"] == "signed" and b["outcome"]["confidence"] == "high"
    assert b["chapter"]["value"] == 168 and b["chapter"]["confidence"] == "high"
    assert "GLM-OCR" in b["outcome"]["source"]
    assert facts.read_file(row, session, ocr, None)["forms"] == []


def test_the_session_file_reads_back(tmp_path):
    path, bills = _session_file(tmp_path)
    fm, got = facts.load_session(path)
    assert fm["kind"] == "bill-files" and fm["bills"] == 2
    sb = next(b for b in got if b["bill"] == "SB1271")
    assert sb["facts"]["chapter"]["value"] == "190" and sb["facts"]["outcome"]["printed"] == "ACTION: SIGNED 04/16/96"
    assert [(s["name"], s["role"]) for s in sb["sponsors"]][:2] == [("BURNSB", "prime"), ("BREWER", "cosponsor")]
    assert len(sb["events"]) == len(bills[1]["events"])
    assert sb["files"] == [{"node_id": "81754", "collection": "senate"}]


def _db(tmp_path, chapter="190"):
    path, _ = _session_file(tmp_path)
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO acts (session_slug, year, kind, chapter, bill, path, signed_date) VALUES (?, 1996, 'act', ?, 'SB1271',"
        " 'x', '1996-04-16')",
        (SLUG, chapter),
    )
    con.execute(
        "INSERT INTO floor_votes (session_slug, year, chamber, date, measure, motion, yes, no, not_voting, excused, absent)"
        " VALUES (?, 1996, 'house', '1996-03-28', 'SB1271', 'third reading', 57, 2, 1, 0, 0)",
        (SLUG,),
    )
    got = index.index_bill_files(con, tmp_path, lambda *a: None)
    return con, got


def test_the_index_checks_the_act_and_the_journal(tmp_path):
    con, got = _db(tmp_path)
    assert got["bills"] == 2
    row = con.execute("SELECT act_check, signed_check, act_id FROM bill_files WHERE bill = 'SB1271'").fetchone()
    assert tuple(row) == ("agrees", "agrees", 1)
    check = con.execute(
        "SELECT floor_vote_check FROM bill_file_events WHERE bill = 'SB1271' AND chamber = 'house' AND event = 'third reading'"
    ).fetchone()[0]
    assert check == "agrees"
    con2, _ = _db(tmp_path / "b", chapter="191")
    row = con2.execute("SELECT act_check, act_note FROM bill_files WHERE bill = 'SB1271'").fetchone()
    assert row[0] == "chapter differs" and "acts has chapter 191" in row[1]


def test_the_tools_add_the_files_only_when_asked(tmp_path):
    con, _ = _db(tmp_path)
    plain = store.get_bills(con, 1996)
    assert all("bill_file" not in r for r in plain["result"]["bills"])
    assert [r["bill"] for r in plain["result"]["bills"]] == ["SB1271"]
    asked = store.get_bills(con, 1996, bill_files=True)
    rows = {r["bill"]: r for r in asked["result"]["bills"]}
    assert set(rows) == {"HB2001", "SB1271"}
    assert rows["HB2001"]["bill_file"]["outcome"] == "held" and rows["HB2001"]["title_source"] == "bill_files"
    assert rows["SB1271"]["outcome"] == "enacted" and rows["SB1271"]["bill_file"]["act_check"] == "agrees"
    assert asked["coverage"]["bill_files_by_year"][1996]["measures"] == 2
    assert any("Arizona Memory" in c["text"] for c in asked["caveats"])
    one = store.get_bill_file(con, "SB 1271", 1996)
    f = one["result"]["bill_files"][0]
    assert f["chapter"] == 190 and f["sponsors"][0]["name"] == "BURNSB"
    assert any(e["event"] == "governor" and e["action"] == "signed" for e in f["events"])
    assert f["files"][0]["source_url"].endswith("/81754")
    assert store.get_sponsors(con, 1996, bill="SB1271")["result"] is None
    sp = store.get_sponsors(con, 1996, bill="SB1271", bill_files=True)
    assert sp["result"]["sponsors"] == [] and sp["result"]["bill_file_sponsors"][0]["printed"] == "BURNSB"
    json.dumps(asked)


def test_a_letter_run_onto_the_front_of_a_surname_is_dropped_only_for_the_one_member_it_leaves():
    """1986 HB2511's report prints "AKUNASEK" under "GUTIERREZ" (Carl J. Kunasek, Senate); "DRIDGE" is tried only
    after the printed name resolves to no one, and a surname two members share is not guessed."""
    senate = [
        {"surname_key": "kunasek", "name_key": "carl j kunasek"},
        {"surname_key": "gutierrez", "name_key": "alfredo gutierrez"},
        {"surname_key": "gutierrez", "name_key": "jaime p gutierrez"},
    ]
    assert index._front_letter_surname("AKUNASEK", senate) == "Kunasek"
    assert index._front_letter_surname("KUNASEK", senate) is None  # a member's surname as printed
    assert index._front_letter_surname("JGUTIERREZ", senate) is None  # two Gutierrezes
    assert index._front_letter_surname("A KUNASEK", senate) is None and index._front_letter_surname("Akunasek", senate) is None


def test_a_file_count_the_journal_contradicts_is_marked_low_unless_the_journals_is_in_doubt(tmp_path):
    # as 1987 House HB2012: the file's "56-4-0" against the journal's 56-0-4 that day
    con, _ = _db(tmp_path)
    con.execute("UPDATE floor_votes SET yes = 56, no = 0, not_voting = 4")
    con.execute(
        "UPDATE bill_file_events SET counts = '56-4-0', counts_confidence = 'medium',"
        " floor_vote_check = 'differs: the journal 56-0-4' WHERE chamber = 'house' AND event = 'third reading'"
    )
    one = store.get_bill_file(con, "SB 1271", 1996)
    (e,) = [e for e in one["result"]["bill_files"][0]["events"] if e["chamber"] == "house" and e["event"] == "third reading"]
    assert e["counts_confidence"] == "low"
    assert any("The journal's count is the record" in c["text"] for c in one["caveats"])
    # as 1989 House SB1312, the journal's "137" ayes over 37 names: the file's confidence stands
    con.execute("""UPDATE floor_votes SET checks = '["yes: 137 printed, 37 named"]'""")
    one = store.get_bill_file(con, "SB 1271", 1996)
    (e,) = [e for e in one["result"]["bill_files"][0]["events"] if e["chamber"] == "house" and e["event"] == "third reading"]
    assert e["counts_confidence"] == "medium"
