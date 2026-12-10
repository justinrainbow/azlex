"""The MCP layer over the store: tool registry and schemas, the result envelope, argument validation,
error reporting and the coverage resource, driven through the SDK's in-process client.

The store's own behaviour is covered in test_index_store.py; these tests only check what the protocol
adds or could lose on the way to an agent."""

import asyncio
import json

import pytest
from mcp.client.client import Client

from azlex_mcp import server

TOOLS = {
    "get_section",
    "get_section_history",
    "get_act",
    "search",
    "diff_section",
    "get_citations",
    "get_election_results",
    "get_bill_versions",
    "get_bills",
    "get_bill_file",
    "get_district",
    "get_voter_protected",
    "get_opinions",
    "get_pamphlet",
    "get_scheduled_repeals",
    "get_appropriations",
    "get_executive_budget",
    "get_candidate_filings",
    "get_amendments",
    "get_fiscal_notes",
    "get_bill_summaries",
    "coverage",
    "get_legislature",
    "find_person",
    "get_person",
    "get_title",
    "get_governor_message",
    "get_vetoes",
    "get_ballot_measures",
    "get_committees",
    "get_committee_votes",
    "get_floor_votes",
    "get_sponsors",
    "get_officeholders",
}


@pytest.fixture(scope="module")
def configured(synthetic_index):
    dbp, _ = synthetic_index
    server.configure(dbp)
    yield dbp
    server.configure(None)


def _run(coro_fn):
    async def go():
        async with Client(server.mcp) as c:
            return await coro_fn(c)

    return asyncio.run(go())


def call(name: str, **args):
    """Call one tool; returns (is_error, payload) where payload is the decoded envelope or the error text."""
    res = _run(lambda c: c.call_tool(name, args))
    text = res.content[0].text
    if res.is_error:
        return True, text
    return False, (res.structured_content or json.loads(text))


def envelope(name: str, **args) -> dict:
    is_error, data = call(name, **args)
    assert not is_error, data
    assert set(data) == {"result", "coverage", "caveats"}, f"{name} did not return the result/coverage/caveats envelope"
    assert all({"code", "text"} <= set(c) for c in data["caveats"])
    return data


def test_tool_registry_and_schemas(configured):
    tools = {t.name: t for t in _run(lambda c: c.list_tools()).tools}
    assert set(tools) == TOOLS
    for t in tools.values():
        assert t.description and t.description.strip(), f"{t.name} has no description"
    gs = tools["get_section"].input_schema
    assert gs["required"] == ["section"]
    # optional arguments are nullable with a null default, so an agent may omit them or pass null
    assert gs["properties"]["as_of"]["anyOf"] == [{"type": "string"}, {"type": "integer"}, {"type": "null"}]
    assert gs["properties"]["as_of"]["default"] is None
    assert gs["properties"]["max_chars"]["default"] == 60_000
    # a year or session with a chapter or bill, or an act_id alone: neither is required on its own
    assert tools["get_act"].input_schema.get("required", []) == []
    assert "act_id" in tools["get_act"].input_schema["properties"]
    assert set(tools["diff_section"].input_schema["required"]) == {"section", "year_a", "year_b"}
    assert tools["coverage"].input_schema.get("required", []) == []
    assert server.mcp.instructions and "caveats" in server.mcp.instructions


def test_get_section_envelope_and_caveats(configured):
    d = envelope("get_section", section="A.R.S. § 13-4517", as_of="2003", max_chars=50)
    assert d["result"]["compilation_year"] == 2003
    assert {c["code"] for c in d["caveats"]} >= {"partial_title", "truncated"}
    assert d["coverage"]["title_completeness"]["2003"] == {"archived": 601, "listed": 848}
    # the per-call coverage block summarises the indexed sessions instead of listing them (the coverage tool has the roster)
    assert d["coverage"]["acts_indexed"] == {"sessions": 1, "year_from": 2023, "year_to": 2023}
    assert "acts_indexed_sessions" not in d["coverage"] and isinstance(d["coverage"]["sessions_without_acts"], list)
    # null for an optional argument behaves like omitting it
    d = envelope("get_section", section="13-4517", as_of=None, version=None)
    assert d["result"]["compilation_year"] == 2025 and len(d["result"]["versions"]) == 2
    # a miss is an answer with a caveat, not a protocol error
    d = envelope("get_section", section="not a section")
    assert d["result"] is None and d["caveats"][0]["code"] == "not_found"
    d = envelope("get_section", section="13-4517", as_of="1999")
    assert d["result"] is None and d["caveats"][0]["code"] == "no_snapshot"


def test_history_act_search_diff_citations_coverage(configured):
    h = envelope("get_section_history", section="13-4517")
    assert [s["compilation_year"] for s in h["result"]["snapshots"]] == [2003, 2025, 2025]
    assert set(h["result"]["snapshots"][0]) == {
        "compilation_year",
        "version",
        "heading",
        "chars",
        "source",
        "wayback_timestamp",
        "creation_date",
        "path",
    }
    assert {e["action"] for e in h["result"]["events"]} == {"amend", "repeal"}
    assert h["coverage"]["acts_indexed"]["sessions"] == 1 and "acts_indexed_sessions" not in h["coverage"]

    a = envelope("get_act", year_or_slug="2023", chapter="130")
    assert a["result"]["bill"] == "HB2689" and a["result"]["text"] is None
    assert a["result"]["subject"] == "MULTIPLE, DEFECTIVE AND CONFLICTING LEGISLATIVE DISPOSITIONS OF STATUTORY TEXT"
    assert all(e["subject"] for e in h["result"]["events"] if e["chapter"] == "130")
    assert set(a["coverage"]) == {"session", "acts_indexed"}
    a = envelope("get_act", year_or_slug="2023", bill="H.B. 2689", include_text=True, max_chars=100, offset=50)
    assert len(a["result"]["text"]) == 100 and "truncated" in {c["code"] for c in a["caveats"]}
    listing = envelope("get_act", year_or_slug="2023")["result"]
    assert listing["count"] == 4 and {x["subject"] for x in listing["acts"]} >= {"THE DEPARTMENT OF VETERANS’ SERVICES"}
    assert envelope("get_act", year_or_slug="2023", chapter="999")["caveats"][0]["code"] == "not_found"

    s = envelope("search", query="incompetent defendants", kind="acts", year_from=2020, year_to=2024, limit=5)
    assert s["result"]["acts"][0]["chapter"] == "130" and s["result"]["acts"][0]["subject"].startswith("MULTIPLE, DEFECTIVE")
    assert envelope("search", query='"unbalanced')["caveats"][0]["code"] == "not_found"

    d = envelope("diff_section", section="13-4517", year_a=2003, year_b=2025)
    assert "-A. Old text." in d["result"]["diff"] and "+A. New text." in d["result"]["diff"]

    c = envelope("get_citations", section="13-4517", kind="acts", limit=10)
    assert {x["chapter"] for x in c["result"]["acts"]} >= {"130", "200"}
    assert "subject" in c["result"]["acts"][0]
    assert set(c["coverage"]) == {"acts_indexed", "sessions_without_acts", "snapshot_years"}

    cov = envelope("coverage")
    assert [x["year"] for x in cov["result"]["compilations"]] == [2003, 2025]


def test_invalid_arguments_are_tool_errors(configured):
    is_error, text = call("get_section", section="13-4517", max_chars="lots")
    assert is_error and "max_chars" in text
    is_error, text = call("get_section")  # missing the required argument
    assert is_error and "section" in text
    is_error, text = call("diff_section", section="13-4517", year_a="2003", year_b=2025)
    assert not is_error, text  # pydantic coerces a numeric string, which is what agents often send


def test_coverage_resource(configured):
    listed = _run(lambda c: c.list_resources()).resources
    assert [str(r.uri) for r in listed] == ["azlex://coverage"]
    rr = _run(lambda c: c.read_resource("azlex://coverage")).contents[0]
    assert rr.mime_type == "application/json"
    data = json.loads(rr.text)
    assert set(data) == {"result", "coverage", "caveats"}
    assert [x["year"] for x in data["result"]["compilations"]] == [2003, 2025]


def test_missing_index_is_reported_to_the_client(tmp_path, synthetic_index):
    server.configure(tmp_path / "nope.sqlite")
    try:
        is_error, text = call("coverage")
        assert is_error and "index not found" in text and "nope.sqlite" in text
        # the remedies, the plain command first: a wheel install has no scripts/build_dist.sh
        assert text.index("`azlex-mcp fetch-data`") < text.index("uvx") < text.index("AZLEX_DB") < text.index("build_dist.sh")
        assert "--db" in text and "in a checkout" in text
        assert server.main(["--db", str(tmp_path / "nope.sqlite")]) == 1
    finally:
        server.configure(None)


def test_configure_accepts_an_open_connection(synthetic_index):
    from azlex_mcp import store

    dbp, _ = synthetic_index
    server.configure(con=store.open_db(dbp))
    try:
        assert envelope("coverage")["result"]["compilations"]
    finally:
        server.configure(None)


def test_env_var_selects_the_index(monkeypatch, synthetic_index):
    dbp, _ = synthetic_index
    monkeypatch.setenv("AZLEX_DB", str(dbp))
    server.configure(None)
    try:
        assert envelope("get_section", section="13-4517")["result"]["compilation_year"] == 2025
    finally:
        server.configure(None)


def test_people_tools(configured):
    server.configure(configured)  # tests above point the server elsewhere
    leg = envelope("get_legislature", year_or_slug="2023", district=13)
    assert [m["name"] for m in leg["result"]["sessions"][0]["members"]] == ["Liz Harris", "Julie Willoughby"]
    res = _run(lambda c: c.call_tool("find_person", {"name": "willoughby"}))  # `name` is also envelope()'s own
    assert not res.is_error
    data = res.structured_content or json.loads(res.content[0].text)
    assert data["result"]["members"][0]["note"] == "Appointed 5/5/23"
    assert envelope("get_governor_message", year_or_slug="2023")["result"]["governor"] == "KATIE HOBBS"


def test_the_server_runs_without_the_pipelines_packages():
    """`uvx azlex-mcp` installs the server's dependencies only: no Scrapy, parsel or PyMuPDF (the CI's package job)."""
    import subprocess
    import sys

    code = "import sys\nfor m in ('pymupdf', 'fitz', 'parsel', 'scrapy'): sys.modules[m] = None\nimport azlex_mcp.server\n"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-2000:]


def test_bill_versions_by_bill_and_by_section(configured):
    server.configure(configured)
    d = envelope("get_bill_versions", bill="H.B. 2689", year_or_slug=2023)
    vs = d["result"]["versions"]
    assert [v["version"] for v in vs] == ["p", "h"] and vs[1]["sections_cited"] == ["13-4517", "36-2921"]
    assert vs[0]["act_id"] and vs[0]["act_chapter"] == "130"
    assert vs[1]["title"] is None and {v["bill_title"] for v in vs} == {"legislative dispositions"}
    assert d["coverage"]["bill_versions_by_session"] == {"56th-legislature-1st-regular-session": 3}
    assert "captured_only" in {c["code"] for c in d["caveats"]}
    # the bills that proposed changing a section, the unenacted one included
    d = envelope("get_bill_versions", section="A.R.S. § 13-4517")
    assert {(v["bill"], v["act_id"] is None) for v in d["result"]["versions"]} == {("HB2689", False), ("SB1999", True)}
    # a session not collected is said to be so, and the coverage lists the ones that are
    d = envelope("get_bill_versions", bill="HB2689", year_or_slug=2001)
    assert d["result"] is None and d["caveats"][0]["text"].startswith("No versions of 2001 are collected yet")
    assert d["coverage"]["bill_versions_by_session"]


def test_a_sessions_bills_one_row_each_with_outcome(configured):
    server.configure(configured)
    d = envelope("get_bills", year_or_slug=2023)
    bills = {b["bill"]: b for b in d["result"]["bills"]}
    assert d["result"]["total"] == len(bills)
    hb = bills["HB2689"]
    assert hb["has_versions"] and hb["outcome"] == "enacted" and hb["chapter"] == "130" and hb["act_id"]
    assert hb["title"] == "legislative dispositions" and hb["chamber"] == "house"
    assert bills["SB1999"]["outcome"] is None and bills["SB1999"]["has_versions"]
    assert bills["HB2162"]["outcome"] == "vetoed"
    order = [b["bill"] for b in d["result"]["bills"]]
    assert order.index("HB2689") < order.index("SB1999")
    page = envelope("get_bills", year_or_slug=2023, limit=1, offset=1)
    assert page["result"]["bills"] == [d["result"]["bills"][1]] and "truncated" in {c["code"] for c in page["caveats"]}


def test_coverage_rows_carry_each_sessions_seats_by_party(configured):
    server.configure(configured)
    rows = envelope("coverage", session="2023")["result"]["sessions"]["rows"]
    seats = {r["slug"]: r.get("seats") for r in rows}
    # Liz Harris (expelled) is not counted beside Julie Willoughby, appointed to her seat
    assert seats["56th-legislature-1st-regular-session"] == {"senate": {"R": 1}, "house": {"D": 1, "R": 2}}


def test_a_district_has_the_commissions_figures_its_counties_and_its_outline_on_request(configured):
    server.configure(configured)
    d = envelope("get_district", district=4)
    r = d["result"]
    assert (
        r["district"] == 4
        and r["population"] == 244298
        and r["figures"]["recounted_on_2022_lines"]["competitiveness_dem_pct"] == 51.2
    )
    assert r["counties"] == {"Maricopa": 243613} and "geometry" not in r
    assert d["coverage"]["map"] == "irc-2022" and "district_figures" in {c["code"] for c in d["caveats"]}
    assert envelope("get_district", district=4, geometry=True)["result"]["geometry"]["type"] == "Polygon"
    # a year no map held covers, and a district the map lacks, are said to be so
    assert envelope("get_district", district=4, year=2001)["result"] is None
    assert envelope("get_district", district=31)["result"] is None


def test_an_earlier_map_has_its_outline_and_counties_but_no_commission_figures(configured):
    server.configure(configured)
    d = envelope("get_district", district=4, year=2016)
    assert d["coverage"]["map"] == "tiger-2012" and d["coverage"]["elections"] == "2012-2020"
    assert d["result"]["counties"] == {"Yuma": 115399, "Maricopa": 80394}
    assert "2020 counts inside the old lines" in d["caveats"][0]["text"]


def test_a_year_gives_the_map_its_sitting_legislature_was_elected_under(configured):
    server.configure(configured)
    # 2021 and 2022: the 55th, elected in 2020 on the 2011 map; the 2022 election used the commission's new map
    for year in (2021, 2022):
        d = envelope("get_district", district=4, year=year)
        assert d["coverage"]["map"] == "tiger-2012" and d["coverage"]["election"] == 2020
    d = envelope("get_district", district=4, election_year=2022)
    assert d["coverage"]["map"] == "irc-2022" and d["coverage"]["election"] == 2022
    assert envelope("get_district", district=4, year=2023)["coverage"]["map"] == "irc-2022"
    # 2012: the 50th, elected in 2010 on a map not held here
    assert envelope("get_district", district=4, year=2012)["result"] is None


def test_coverage_is_kept_per_database_file_and_each_caller_gets_a_copy(configured):
    from azlex_mcp import store

    server.configure(configured)
    a = envelope("coverage", detail=True)
    a["result"]["changed_by_a_caller"] = True
    b = envelope("coverage", detail=True)
    assert "changed_by_a_caller" not in b["result"] and b["result"] == envelope("coverage", detail=True)["result"]
    assert any(k[3] is True for k in store._COVERAGE_CACHE)


def test_a_sessions_recesses_only_on_request(configured, tmp_path):
    # 1927's regular session recessed for long stretches (decided 2026-11-15): kept apart, asked for
    import shutil
    import sqlite3

    from azlex_mcp import store

    db = tmp_path / "copy.sqlite"
    shutil.copy(configured, db)
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE IF NOT EXISTS session_recesses (session_slug TEXT, began TEXT, ended TEXT, note TEXT)")
    con.execute(
        "INSERT INTO session_recesses VALUES ('56th-legislature-1st-regular-session', '2023-03-01', '2023-03-08', 'a test')"
    )
    con.commit()
    plain = store.coverage(con, session="2023")["result"]["sessions"]["rows"]
    assert all("recesses" not in r for r in plain)
    rows = {r["slug"]: r for r in store.coverage(con, session="2023", recesses=True)["result"]["sessions"]["rows"]}
    assert rows["56th-legislature-1st-regular-session"]["recesses"] == [
        {"began": "2023-03-01", "ended": "2023-03-08", "note": "a test"}
    ]


def test_the_server_opens_an_index_file_replaced_under_it(synthetic_index, tmp_path, monkeypatch):
    import os
    import shutil
    import sqlite3

    from azlex_mcp import server

    dbp, _ = synthetic_index
    path = tmp_path / "azlex.sqlite"
    shutil.copyfile(dbp, path)
    monkeypatch.setattr(server, "_DB", path)
    monkeypatch.setattr(server, "_CON", None)
    monkeypatch.setattr(server, "_CON_KEY", None)  # restored after, so no later test sees this file's key
    first = server._con()
    assert server._con() is first  # the same file: the same connection
    new = tmp_path / "new.sqlite"
    shutil.copyfile(dbp, new)
    sqlite3.connect(new).execute("CREATE TABLE marker (x)").connection.commit()
    os.replace(new, path)  # as fetch-data puts a release in place
    second = server._con()
    assert second is not first
    assert second.execute("SELECT name FROM sqlite_master WHERE name = 'marker'").fetchone()


def test_requests_on_other_threads_survive_a_replaced_index(synthetic_index, tmp_path, monkeypatch):
    import os
    import shutil
    import threading

    from azlex_mcp import server

    dbp, _ = synthetic_index
    path = tmp_path / "azlex.sqlite"
    shutil.copyfile(dbp, path)
    monkeypatch.setattr(server, "_DB", path)
    monkeypatch.setattr(server, "_CON", None)
    monkeypatch.setattr(server, "_CON_KEY", None)
    errors: list = []
    stop = threading.Event()

    def worker():
        while not stop.is_set():
            try:
                con = server._con()
                con.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()
            except Exception as e:  # noqa: BLE001 (any error is the failure this test looks for)
                errors.append(repr(e))

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for i in range(5):  # fetch-data's os.replace, five times over
        new = tmp_path / f"new{i}.sqlite"
        shutil.copyfile(dbp, new)
        os.replace(new, path)
    stop.set()
    for t in threads:
        t.join()
    assert not errors, errors[:3]
    # the caches key each connection by the file it opened, inode included: the old and new never share a key
    from azlex_mcp import store

    key = store._file_key(server._con())
    assert key is not None and key[2] == path.stat().st_ino


def test_a_directory_as_the_index_is_a_tool_error(tmp_path, monkeypatch):
    import pytest
    from mcp.server.mcpserver.exceptions import ToolError

    from azlex_mcp import server

    monkeypatch.setattr(server, "_DB", tmp_path)  # a directory
    monkeypatch.setattr(server, "_CON", None)
    monkeypatch.setattr(server, "_CON_KEY", None)
    with pytest.raises(ToolError):
        server._con()


# sections of the synthetic index with a history to read, and one without, called over and over at once
_PARALLEL = [
    ("get_section_history", {"section": "13-4517"}),
    ("get_section", {"section": "13-4517"}),
    ("get_section_history", {"section": "1-215"}),
    ("get_act", {"act_id": 1}),
] * 8
# and over stdio searches among them: a search beside other calls deadlocked 0.1.0 (a worker inside SQLite's
# word_start callback waiting for the GIL, another holding it and waiting for the connection), which in-process would
# leave the test's own worker threads stuck, so only the subprocess, which can be killed, is given them
_PARALLEL_STDIO = [
    ("get_section_history", {"section": "13-4517"}),
    ("search", {"query": "dangerous"}),
    ("get_section", {"section": "13-4517"}),
    ("get_scheduled_repeals", {}),
    ("search", {"query": "offenders"}),
    ("get_section_history", {"section": "1-215"}),
    ("search", {"query": "dangerous", "kind": "acts"}),
    ("get_act", {"act_id": 1}),
] * 4
_ANSWER_WITHIN = 60  # seconds: a server that stops answering fails the test, not hangs it


def test_calls_sent_at_once_all_answer_as_one_at_a_time(configured):
    """The SDK runs each tool on a worker thread over the one connection: 32 calls at once answer, each as alone."""

    async def at_once(c):
        return await asyncio.gather(*(c.call_tool(n, a) for n, a in _PARALLEL))

    async def one_by_one(c):
        return [await c.call_tool(n, a) for n, a in _PARALLEL]

    together, alone = _run(at_once), _run(one_by_one)
    assert [r.is_error for r in together] == [False] * len(_PARALLEL), [r.content[0].text for r in together if r.is_error][:2]
    assert [r.content[0].text for r in together] == [r.content[0].text for r in alone]


def test_calls_sent_at_once_over_stdio_all_answer(synthetic_index, tmp_path):
    """The server as a client starts it, over stdio: 32 requests, searches among them, written before any answer is
    read; each must answer within _ANSWER_WITHIN seconds, and as it does alone."""
    import queue
    import subprocess
    import sys
    import threading
    import time

    dbp, _ = synthetic_index
    err = (tmp_path / "stderr").open("w")  # read only at the end: a pipe the test did not drain could fill and stall the server
    p = subprocess.Popen(
        [sys.executable, "-m", "azlex_mcp.server", "--db", str(dbp)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=err,
        text=True,
    )
    assert p.stdin is not None and p.stdout is not None
    stdin, stdout = p.stdin, p.stdout
    lines: queue.Queue[str] = queue.Queue()

    def read() -> None:
        for line in stdout:
            lines.put(line)
        lines.put("")

    threading.Thread(target=read, daemon=True).start()

    def send(msg: dict) -> None:
        stdin.write(json.dumps({"jsonrpc": "2.0", **msg}) + "\n")
        stdin.flush()

    def answers(ids: set) -> dict:
        got, end = {}, time.monotonic() + _ANSWER_WITHIN
        while set(got) < ids:
            try:
                line = lines.get(timeout=max(0.0, end - time.monotonic()))
            except queue.Empty:
                raise AssertionError(f"no answer to {len(ids - set(got))} of {len(ids)} calls in {_ANSWER_WITHIN} s") from None
            assert line, (tmp_path / "stderr").read_text()[-2000:]
            msg = json.loads(line)
            if msg.get("id") in ids:
                got[msg["id"]] = msg
        return got

    calls = {i + 1: c for i, c in enumerate(_PARALLEL_STDIO)}
    try:
        send(
            {
                "id": 0,
                "method": "initialize",
                "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}},
            }
        )
        answers({0})
        send({"method": "notifications/initialized"})
        for i, (name, args) in calls.items():
            send({"id": i, "method": "tools/call", "params": {"name": name, "arguments": args}})
        together = answers(set(calls))
        alone = {}
        for i, (name, args) in calls.items():
            send({"id": 100 + i, "method": "tools/call", "params": {"name": name, "arguments": args}})
            alone[i] = answers({100 + i})[100 + i]
    finally:
        stdin.close()
        try:
            p.wait(timeout=30)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
        err.close()
    assert [bool(together[i]["result"].get("isError")) for i in calls] == [False] * len(calls)
    assert [together[i]["result"] for i in calls] == [alone[i]["result"] for i in calls]


def _private_keys(o, path="") -> list[str]:
    """Every dict key beginning with "_" anywhere in ``o``, with its path."""
    if isinstance(o, dict):
        return [
            p for k, v in o.items() for p in ([f"{path}/{k}"] if str(k).startswith("_") else []) + _private_keys(v, f"{path}/{k}")
        ]
    if isinstance(o, list):
        return [p for i, v in enumerate(o) for p in _private_keys(v, f"{path}[{i}]")]
    return []


def test_no_tool_answers_with_a_working_key(configured):
    """A key beginning with "_" is a mark the store keeps while it builds an answer ("_continued_by" once leaked into an
    earlier section's events): no tool's answer carries one, whatever the tool."""
    year = {"year_or_slug": "2023"}
    calls = {
        "get_section": [{"section": "13-4517"}, {"section": "13-4517", "as_of": "1999"}],
        "get_section_history": [{"section": "13-4517"}],
        "get_act": [{"year_or_slug": "2023", "chapter": "130"}, year],
        "search": [{"query": "incompetent defendants"}],
        "diff_section": [{"section": "13-4517", "year_a": 2003, "year_b": 2025}],
        "get_citations": [{"section": "13-4517"}],
        "get_election_results": [{"year": 2022}],
        "get_bill_versions": [{"bill": "H.B. 2689", "year_or_slug": 2023}],
        "get_bills": [year],
        "get_bill_file": [{"bill": "H.B. 2689", "year_or_slug": 2023}],
        "get_district": [{"district": 4}],
        "get_voter_protected": [{}],
        "get_opinions": [{}],
        "get_pamphlet": [{"year": 2022}],
        "get_scheduled_repeals": [{}],
        "get_appropriations": [{}],
        "get_executive_budget": [{}],
        "get_candidate_filings": [{}],
        "get_amendments": [{}],
        "get_fiscal_notes": [{}],
        "get_bill_summaries": [{}],
        "coverage": [{}, {"detail": True}],
        "get_legislature": [{"year_or_slug": "2023", "district": 13}],
        "find_person": [{"name": "fann"}],
        "get_person": [{"person_id": "x"}],
        "get_title": [{"title": 13}],
        "get_governor_message": [year],
        "get_vetoes": [year],
        "get_ballot_measures": [{}],
        "get_committees": [year],
        "get_committee_votes": [year],
        "get_floor_votes": [year],
        "get_sponsors": [year],
        "get_officeholders": [{"office": "Governor"}],
    }
    assert set(calls) == TOOLS
    answered = 0
    for name, arg_sets in calls.items():
        for args in arg_sets:
            res = _run(lambda c, n=name, a=args: c.call_tool(n, a))
            if res.is_error:
                continue  # an argument this index cannot answer: nothing to walk
            data = res.structured_content or json.loads(res.content[0].text)
            answered += 1
            assert not _private_keys(data), (name, args, _private_keys(data)[:5])
    assert answered >= len(TOOLS)
