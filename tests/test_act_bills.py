"""Acts' bills settled against another record (data/review/act_bills.tsv), and how the bill files' check reads them."""

from pathlib import Path

import pytest

from azlex_tools import index
from azlex_tools.session_laws import act_bills

S1980 = "34th-legislature-2nd-regular-session"


def test_the_reviewed_1980_chapter_185_row():
    """A human reviewer read HB2343's cover memo: SIGNED BY GOVERNOR, CHAPTER 185 (the heading's OCR: 2348)."""
    row = act_bills.load()[(S1980, "185")]
    assert (row["bill_as_read"], row["bill"], row["basis"], row["read_by"]) == ("HB2348", "HB2343", "human", "a human reviewer")
    assert "282719 p. 1" in row["evidence"]


def test_apply_only_while_the_index_reads_the_bill_it_corrects():
    rows = act_bills.load()
    assert act_bills.apply(rows, S1980, "185", "HB2348", "heading") == ("HB2343", "a human reviewer", "applied")
    # a parser fix that already reads HB2343 keeps its own source; a reading the row does not know is left alone
    assert act_bills.apply(rows, S1980, "185", "HB2343", "journals+table") == ("HB2343", "journals+table", "already")
    assert act_bills.apply(rows, S1980, "185", "HB2346", "heading") == ("HB2346", "heading", "stale")
    assert act_bills.apply(rows, S1980, "184", "HB2001", "heading") == ("HB2001", "heading", None)


def test_a_row_without_a_bill_fills_an_act_with_none(tmp_path: Path):
    p = tmp_path / "act_bills.tsv"
    p.write_text(
        "# comment\nsession\tchapter\tbill_as_read\tbill\tbasis\tread_by\tevidence\n"
        "s\t220\t\tHB2338\tmachine\tthe bill file's two readings\tfiles 75035, 75519\n",
        encoding="utf-8",
    )
    rows = act_bills.load(p)
    assert act_bills.apply(rows, "s", "220", None, None) == ("HB2338", "the bill file's two readings", "applied")


def test_a_bad_basis_or_a_twice_listed_act_is_refused(tmp_path: Path):
    head = "session\tchapter\tbill_as_read\tbill\tbasis\tread_by\tevidence\n"
    p = tmp_path / "a.tsv"
    p.write_text(head + "s\t1\tHB1\tHB2\tguess\tx\ty\n", encoding="utf-8")
    with pytest.raises(ValueError):
        act_bills.load(p)
    p.write_text(head + "s\t1\tHB1\tHB2\thuman\tx\ty\n" + "s\t1\tHB1\tHB3\thuman\tx\ty\n", encoding="utf-8")
    with pytest.raises(ValueError):
        act_bills.load(p)


def _file(bill: str, outcome: str, chapter=None) -> dict:
    return {"bill": bill, "facts": {"outcome": {"value": outcome}, "chapter": {"value": chapter}}}


def test_the_bill_files_check_once_chapter_185_is_hb2343():
    """HB2343's file (signed, no chapter read) now has its act; HB2348's (held) has none, so neither is flagged."""
    act = (9044, "185", "1980-04-23", "act")
    assert index._bill_file_act_check(_file("HB2343", "signed"), act, None, False) == (
        "agrees",
        "acts: chapter 185 (no chapter read in the file)",
    )
    assert index._bill_file_act_check(_file("HB2348", "held"), None, None, False) == (None, None)
    # before: the act under HB2348
    assert index._bill_file_act_check(_file("HB2348", "held"), act, None, False)[0] == "act exists"
    assert index._bill_file_act_check(_file("HB2343", "signed"), None, None, False)[0] == "no act"
