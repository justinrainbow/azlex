"""The docs say what the code and data do: caveat codes documented, every tool in
the README, and each coverage range a tool states matched against the built index (when dist/ holds one)."""

import asyncio
import re
import sqlite3
from pathlib import Path

import pytest

from azlex_mcp import server, store

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "dist" / "azlex.sqlite"


def test_every_caveat_code_is_documented():
    text = (ROOT / "skills/azlex-statutes/references/caveats.md").read_text()
    documented = set(re.findall(r"^\| `([a-z_]+)` \|", text, re.M))
    assert documented == set(store.CAVEAT_CODES)


def test_the_readme_lists_every_tool():
    listed = set(re.findall(r"^\| `([a-z_]+)` \|", (ROOT / "README.md").read_text(), re.M))
    tools = {t.name for t in asyncio.run(server.mcp.list_tools())}
    assert tools <= listed, sorted(tools - listed)


# (where the range is stated, the words, the first year the index holds)
_RANGES = [
    ("server", "get_legislature", "Rosters cover 1912 on", "SELECT MIN(year) FROM members"),
    ("server", "get_floor_votes", "scans for 1947-1996", "SELECT MIN(year) FROM floor_votes"),
    ("server", "get_governor_message", "1912 on", "SELECT MIN(year) FROM governor_messages"),
    ("server", "get_bill_summaries", "(1997-2006", "SELECT MIN(year) FROM bill_summaries"),
    ("server", "get_fiscal_notes", "(1997 on", "SELECT MIN(year) FROM fiscal_notes"),
    ("skill", "get_act", "(Summary of Legislation, 1973 on",
     "SELECT MIN(s.year) FROM act_summaries x JOIN acts a ON a.id = x.act_id JOIN sessions s ON s.slug = a.session_slug"),
    ("skill", "get_vetoes", "summary of the vetoed bill (1977 on)",
     "SELECT MIN(s.year) FROM veto_summaries v JOIN sessions s ON s.slug = v.session_slug"),
]  # fmt: skip


def _described(where: str, tool: str) -> str:
    if where == "server":
        return " ".join((getattr(server, tool).__doc__ or "").split())
    return next(l for l in (ROOT / "skills/azlex-statutes/SKILL.md").read_text().splitlines() if f"`{tool}(" in l)


@pytest.mark.parametrize(("where", "tool", "words", "sql"), _RANGES)
def test_a_stated_range_is_still_stated(where, tool, words, sql):
    # runs everywhere (CI has no dist/): the words the range check below relies on are still in the description
    assert words in " ".join(_described(where, tool).split()), f"{tool}: the description no longer says {words!r}"


@pytest.mark.skipif(not DB.exists(), reason="no built index in dist/")
@pytest.mark.parametrize(("where", "tool", "words", "sql"), _RANGES)
def test_a_stated_range_starts_where_the_data_does(where, tool, words, sql):
    from contextlib import closing

    with closing(sqlite3.connect(DB.resolve().as_uri() + "?mode=ro", uri=True)) as con:
        first = con.execute(sql).fetchone()[0]
    assert str(first) in words, f"{tool} says {words!r}; the index starts in {first}"


def test_the_skill_s_tool_signatures_name_every_parameter():
    import inspect
    import re
    from pathlib import Path

    from azlex_mcp import server

    skill = Path("skills/azlex-statutes/SKILL.md").read_text()
    tools = {n: f for n, f in vars(server).items() if callable(f) and getattr(f, "__module__", "") == "azlex_mcp.server"}
    for name, f in tools.items():
        if not (m := re.search(rf"`{name}\(([^)]*)\)`", skill)):
            continue
        listed = [p.strip() for p in m.group(1).split(",") if p.strip()]
        want = [k + ("?" if v.default is not inspect.Parameter.empty else "") for k, v in inspect.signature(f).parameters.items()]
        assert listed == want, name
