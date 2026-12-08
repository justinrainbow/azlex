"""The 2027 session's bills from azleg.gov: the spider's probe plan, and a fetched bill's way into get_bills('2027')."""

import importlib.util
import json
import sqlite3
from pathlib import Path

from azlex_mcp import store
from azlex_tools import index
from azlex_tools.bill_status import bill_texts

_spec = importlib.util.spec_from_file_location("session_bills_live", Path("scripts/spiders/session_bills_live.py"))
assert _spec and _spec.loader
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)

SLUG = "58th-legislature-1st-regular-session"


def _record(root: Path, name: str, body: str) -> None:
    """A file as the spider saves and records it."""
    out = root / "files" / "58leg_1R" / "bills" / name
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(body)
    rec = {"file": str(out), "url": f"https://www.azleg.gov/legtext/58leg/1R/bills/{name}", "wayback_url": None,
           "timestamp": "20261128120000", "session_folder": "58leg_1R", "folder": "bills", "type": "html",
           "sha256": "0", "source": "azleg.gov"}  # fmt: skip
    with (root / "legtext.jsonl").open("a") as fh:
        fh.write(json.dumps(rec) + "\n")


def test_numbers_and_the_versions_that_follow():
    assert S.doc_url("58leg/1R", "HB", 2001, "p") == "https://www.azleg.gov/legtext/58leg/1R/bills/HB2001P.htm"
    assert [S.first_number("HCR"), S.first_number("SM")] == [2001, 1001]
    assert S.next_number("HB", 2999) == 4001 and S.next_number("HB", 2005) == 2006  # 57leg/2R's jump
    assert [S.later_versions(s) for s in ("HB", "SCR", "HR", "SR")] == ["hsc", "shc", "h", "s"]


def test_held_versions_rechecks_oldest_first(tmp_path):
    _record(tmp_path, "HB2001P.htm", "<p>x</p>")
    _record(tmp_path, "HB2003P.htm", "<p>x</p>")
    _record(tmp_path, "HB2003H.htm", "<p>x</p>")
    _record(tmp_path, "SB1001P.htm", "<p>x</p>")
    with (tmp_path / "legtext.jsonl").open("a") as fh:  # another session's file is not this one's
        fh.write(json.dumps({"file": "f", "url": "u/HB2009P.htm", "session_folder": "57leg_2R", "folder": "bills"}) + "\n")
    held = S.held_versions(tmp_path / "legtext.jsonl", "58leg_1R")
    assert held == {("HB", 2001): {"p"}, ("HB", 2003): {"p", "h"}, ("SB", 1001): {"p"}}
    u = lambda name: f"https://www.azleg.gov/legtext/58leg/1R/bills/{name}"  # noqa: E731
    checked = {u("HB2002P.htm"): "20261127000000", u("HB2001H.htm"): "20261126000000"}
    got = S.rechecks("58leg/1R", held, checked)
    # never checked first (HB2003's Senate version, SB1001's), then the oldest: HB2001H, then the missing HB2002
    assert got == [u("HB2003S.htm"), u("SB1001S.htm"), u("HB2001H.htm"), u("HB2002P.htm")]


def test_a_fetched_2027_bill_is_listed_by_get_bills(tmp_path):
    legtext = tmp_path / "legtext"
    _record(
        legtext,
        "HB2001P.htm",
        "<html><body><p>REFERENCE TITLE: schools; tests</p><p>AN ACT AMENDING SECTION 15-741, ARIZONA REVISED STATUTES;"
        " RELATING TO SCHOOLS.</p><p>Be it enacted by the Legislature of the State of Arizona:</p></body></html>",
    )
    # bill_texts reads its log's records by the file's path; the spider's are relative to the working directory, the
    # fixture's absolute: the same lookup
    versions = tmp_path / "versions.jsonl"
    import contextlib
    import io

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        bill_texts.main([str(legtext), "--no-text"])
    versions.write_text(buf.getvalue())
    ars = tmp_path / "ars"
    ars.mkdir()  # no 2027 folder yet: the session's entry in data/sessions.yaml makes it
    assert bill_texts.write_sessions(versions, ars) == {SLUG: 1}
    assert (ars / "2027" / SLUG / bill_texts.OUT_NAME).exists()

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    assert index.index_bill_versions(con, ars, lambda *a: None)["versions"] == 1
    got = store.get_bills(con, "2027")
    assert [(r["session_slug"], r["bill"], r["title"], r["has_versions"]) for r in got["result"]["bills"]] == [
        (SLUG, "HB2001", "schools; tests", True)
    ]
    (v,) = con.execute("SELECT url, wayback_url FROM bill_versions").fetchall()
    assert v["url"] == "https://www.azleg.gov/legtext/58leg/1R/bills/HB2001P.htm" and v["wayback_url"] is None
