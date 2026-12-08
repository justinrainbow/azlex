"""Searching everything, where other records hold every word but no section does, says so."""

import sqlite3

from azlex_mcp import store


def _con():
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    return con


def test_no_section_holding_every_word_is_said_when_an_act_does(monkeypatch):
    act = {"act_id": 1, "year": 2011, "chapter": "75"}
    monkeypatch.setattr(store, "_search_all", lambda *a: {"sections": [], "acts": [act], "messages": [], "bills": []})
    r = store.search(_con(), "school voucher empowerment scholarship accounts")
    (c,) = [c for c in r["caveats"] if c.get("sections")]
    assert c["code"] == "not_found" and c["text"].startswith("No statute section holds all of these words")


def test_nothing_is_said_where_a_section_matches_or_one_kind_is_asked(monkeypatch):
    hit = {"section": "15-2402", "compilation_year": 2026, "heading": "h", "snippet": "", "rank": -1}
    monkeypatch.setattr(store, "_search_all", lambda *a: {"sections": [hit], "acts": [], "messages": [], "bills": []})
    assert not [c for c in store.search(_con(), "empowerment scholarship")["caveats"] if c.get("sections")]
    monkeypatch.setattr(store, "_search_all", lambda *a: {"sections": [], "acts": [{"act_id": 1}], "messages": [], "bills": []})
    assert not [c for c in store.search(_con(), "school voucher", "acts")["caveats"] if c.get("sections")]
