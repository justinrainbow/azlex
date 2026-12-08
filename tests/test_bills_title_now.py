"""A strike-everything amendment's new subject reaches get_bills' title from the sponsor list."""

import re
import sqlite3

from azlex_mcp import store
from azlex_tools import index


def test_the_new_subject_is_appended_to_the_version_title():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    for stmt in index.SCHEMA.split(";"):
        if re.search(r"CREATE TABLE (?:bill_versions|sponsors|acts|act_summaries|vetoes|floor_votes|fiscal_notes)\b", stmt):
            con.execute(stmt)
    slug = "57th-legislature-1st-regular-session"
    con.execute("INSERT INTO bill_versions (session_slug, year, bill, version, title) VALUES (?, 2025, 'HB2100', 'p',"
                " 'made in Arizona special plates')", (slug,))  # fmt: skip
    con.execute("INSERT INTO sponsors (session_slug, year, measure, role, name, title, chamber) VALUES (?, 2025, 'HB2100',"
                " 'prime', 'Martinez', 'made in Arizona speclal plates (now: watercraft; proof of insurance)', 'house')",
                (slug,))  # fmt: skip
    (b,) = store.get_bills(con, slug)["result"]["bills"]
    assert b["title"] == "made in Arizona special plates (now: watercraft; proof of insurance)"  # the version's words
    assert b["title_source"] == "bill_versions" and b["title_now_source"] == "sponsors"
