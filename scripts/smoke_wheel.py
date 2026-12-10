"""Release-day check of the package as a user installs it: build the wheel, install it into a fresh virtual environment
without the ``pipeline`` extra, and call every MCP tool once against a built index, over stdio through the installed
``azlex-mcp`` as a client does. Fails if a tool answers with an error, with an argument it does not take or without
the envelope, if the server imports a pipeline-only package (pymupdf, scrapy), if a tool the server lists has no
call here, or if the server leaves a warning at exit. Every tool that needs no argument is also called with none. Then sends calls to the installed azlex-mcp over stdio all at
once, as a client running tools in parallel does, and fails unless each answers as it does alone.

    uv run python scripts/smoke_wheel.py [--db dist/azlex.sqlite] [--python 3.11]
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# one ordinary call per tool; a tool the server adds must be added here (the check fails until it is)
CALLS = {
    "get_section": {"section": "13-1102"},
    "get_section_history": {"section": "13-1102"},
    "get_act": {"year_or_slug": 2025, "chapter": "1"},
    "search": {"query": "sales tax"},
    "diff_section": {"section": "13-1102", "year_a": 2020, "year_b": 2026},
    "get_citations": {"section": "13-1102"},
    "get_legislature": {"year_or_slug": 1973},
    "find_person": {"name": "Rhodes"},
    "get_person": None,  # takes a person id: called with the first one find_person gives
    "get_governor_message": {"year_or_slug": 2009},
    "get_committees": {"year_or_slug": 2025},
    "get_committee_votes": {"year_or_slug": 2025},
    "get_floor_votes": {"year_or_slug": 1962, "bill": "SB71"},
    "get_sponsors": {"year_or_slug": 2025},
    "get_officeholders": {"office": "Governor"},
    "get_vetoes": {"year_or_slug": 1997},
    "get_ballot_measures": {"year_or_slug": 2024},
    "get_election_results": {"year": 2026},
    "get_appropriations": {"fiscal_year": 2010},
    "get_executive_budget": {"fiscal_year": 2020},
    "get_candidate_filings": {"year": 2026},
    "get_fiscal_notes": {"year_or_slug": 2019},
    "get_amendments": {"year_or_slug": 2019, "bill": "HB2001"},
    "get_bill_summaries": {"year_or_slug": 2019, "bill": "HB2001"},
    "get_district": {"district": 13},
    "get_voter_protected": {"measure_year": 2020, "measure_number": 207},
    "get_bills": {"year_or_slug": 2019, "limit": 5},
    "get_bill_file": {"bill": "SB1271", "year_or_slug": 1996},
    "get_opinions": {"section": "38-431.01", "limit": 5},
    "get_scheduled_repeals": {"date_from": "2027", "date_to": "2028", "limit": 20},
    "get_pamphlet": {"year": 2024, "number": 311},
    "get_bill_versions": {"year_or_slug": 2019, "bill": "HB2001"},
    "get_title": {"title": 13},
    "coverage": {},
}

PROBE = r"""
import json, os, subprocess, sys, time
calls = json.loads(sys.argv[1])
# the server's module alone must not pull in the pipeline: imported here, in the installed environment
import azlex_mcp.server  # noqa: F401
heavy = [m for m in ("pymupdf", "fitz", "scrapy") if m in sys.modules]
if heavy:
    print("FAIL the server imports pipeline-only packages:", heavy); sys.exit(1)
# then every tool through the installed command, over stdio, as an MCP client calls it: the arguments are validated
# as a client's are, and the server runs with warnings on, so one left at exit (an unclosed index) is seen
exe = os.path.join(os.path.dirname(sys.executable), "azlex-mcp")
p = subprocess.Popen([sys.executable, "-W", "default", exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                     stderr=subprocess.PIPE, text=True)
n = 0
def rpc(method, params, notify=False):
    global n
    msg = {"jsonrpc": "2.0", "method": method, "params": params}
    if not notify:
        n += 1; msg["id"] = n
    p.stdin.write(json.dumps(msg) + "\n"); p.stdin.flush()
    while not notify:
        line = p.stdout.readline()
        if not line:
            print("FAIL the server closed:", p.stderr.read()[-1000:]); sys.exit(1)
        r = json.loads(line)
        if r.get("id") == n:
            return r
init = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "smoke_wheel", "version": "0"}})
rpc("notifications/initialized", {}, notify=True)
listed = rpc("tools/list", {})["result"]["tools"]
tools = {t["name"] for t in listed}
# a tool that needs no argument is called with none too, as a client first calls it: get_ballot_measures() stopped on
# an index that holds a page entry as a bare number, where its one call here (year_or_slug=2024) never reached it
bare = sorted(t["name"] for t in listed if not (t.get("inputSchema") or {}).get("required"))
bad = 0
missing = sorted(tools - set(calls))
if missing:
    print("FAIL no call in scripts/smoke_wheel.py for:", missing); bad += len(missing)
person = None
for name, kw in calls.items():
    if name not in tools:
        print("FAIL no tool", name); bad += 1; continue
    if kw is None:
        kw = {"person_id": person}
    t = time.time()
    r = rpc("tools/call", {"name": name, "arguments": kw})
    res = r.get("result") or {}
    text = "".join(c.get("text", "") for c in res.get("content", []))
    if "error" in r or res.get("isError"):
        bad += 1
        print(f"FAIL {name:24} {(r.get('error') or {}).get('message') or text[:300]}")
        continue
    env = json.loads(text)
    ignored = [c["text"] for c in env.get("caveats", []) if c.get("code") == "argument_ignored"]
    if sorted(env) != ["caveats", "coverage", "result"] or ignored:
        bad += 1
        print(f"FAIL {name:24} {ignored[0] if ignored else 'not the envelope: ' + str(sorted(env))}")
        continue
    if name == "find_person":
        person = next((q.get("person_id") for q in (env.get("result") or {}).get("members", []) if q.get("person_id")), None)
    print(f"ok   {name:24} {time.time() - t:5.2f}s {len(text):>9} bytes")
for name in bare:
    t = time.time()
    r = rpc("tools/call", {"name": name, "arguments": {}})
    res = r.get("result") or {}
    text = "".join(c.get("text", "") for c in res.get("content", []))
    if "error" in r or res.get("isError"):
        bad += 1
        print(f"FAIL {name + '()':24} {(r.get('error') or {}).get('message') or text[:300]}")
        continue
    print(f"ok   {name + '()':24} {time.time() - t:5.2f}s {len(text):>9} bytes")
p.stdin.close()
err = p.stderr.read()
p.wait(timeout=60)
print(f"{len(calls) + len(bare) - bad} of {len(calls) + len(bare)} calls answered ({len(bare)} with no arguments)")
if "Warning" in err or "Traceback" in err:
    bad += 1
    print("FAIL the server's stderr at exit:", err[-600:])
sys.exit(1 if bad else 0)
"""


# sent all at once over stdio, then one at a time: each must answer, and the same both ways. A search beside other
# calls deadlocked 0.1.0 (a worker in SQLite's word_start callback waiting for the GIL, another holding it and waiting
# for the connection), so searches and heavy calls are among them, and an answer not come in ANSWER_WITHIN seconds fails
PARALLEL = [
    ("get_section_history", {"section": "13-1102"}),
    ("search", {"query": "sales tax"}),
    ("get_section_history", {"section": "15-1223"}),
    ("get_scheduled_repeals", {}),
    ("get_section", {"section": "13-1102"}),
    ("search", {"query": "dangerous"}),
    ("get_section_history", {"section": "13-604"}),
    ("get_act", {"year_or_slug": 2025, "chapter": "1"}),
] * 4
ANSWER_WITHIN = 60


def _stop(p: subprocess.Popen) -> bool:
    """Close ``p``'s stdin and wait for it to go; True if it went by itself within 30 s, else it is killed."""
    try:
        if p.stdin is not None:
            p.stdin.close()
    except OSError:  # the server is gone already
        pass
    try:
        p.wait(timeout=30)
        return True
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()
        return False


def parallel_calls(server: Path, env: dict, tmp: str) -> int:
    """PARALLEL through ``server`` (the installed azlex-mcp) over stdio: 0 when every call answered, in time, alike both
    ways."""
    import json
    import queue
    import threading
    import time

    with open(Path(tmp, "stderr"), "w+") as err:  # a pipe nobody reads fills with a server's tracebacks and stalls it
        p = subprocess.Popen([str(server)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, text=True, env=env)
        assert p.stdin is not None and p.stdout is not None
        stdin, stdout = p.stdin, p.stdout
        lines: queue.Queue[str] = queue.Queue()  # read on a thread, so a server that stops answering is waited for in time

        def read() -> None:
            for line in stdout:
                lines.put(line)
            lines.put("")

        threading.Thread(target=read, daemon=True).start()

        def send(msg: dict) -> None:
            stdin.write(json.dumps({"jsonrpc": "2.0", **msg}) + "\n")
            stdin.flush()

        def answers(ids: set) -> dict:
            got, end = {}, time.monotonic() + ANSWER_WITHIN
            while set(got) < ids:
                try:
                    line = lines.get(timeout=max(0.0, end - time.monotonic()))
                except queue.Empty:
                    raise TimeoutError(
                        f"no answer to {len(ids - set(got))} of {len(ids)} calls within {ANSWER_WITHIN} s: the server "
                        "stopped answering"
                    ) from None
                if not line:
                    err.seek(0)
                    raise RuntimeError("the server closed stdout: " + err.read()[-1500:])
                msg = json.loads(line)
                if msg.get("id") in ids:
                    got[msg["id"]] = msg
            return got

        calls = {i + 1: c for i, c in enumerate(PARALLEL)}
        together: dict = {}
        alone: dict = {}
        problem = None
        try:
            send(
                {
                    "id": 0,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-06-18",
                        "capabilities": {},
                        "clientInfo": {"name": "smoke_wheel", "version": "0"},
                    },
                }
            )
            answers({0})
            send({"method": "notifications/initialized"})
            for i, (name, args) in calls.items():
                send({"id": i, "method": "tools/call", "params": {"name": name, "arguments": args}})
            together = answers(set(calls))
            for i, (name, args) in calls.items():
                send({"id": 100 + i, "method": "tools/call", "params": {"name": name, "arguments": args}})
                alone[i] = answers({100 + i})[100 + i]
        except (TimeoutError, RuntimeError) as e:
            problem = str(e)
        finally:
            exited = _stop(p)
    if problem:
        print(f"FAIL {len(calls)} calls sent at once over stdio: {problem}")
        return 1
    if not exited:
        print("FAIL the server did not exit within 30 s of its stdin closing")
        return 1
    failed = [i for i in calls if "error" in together[i] or together[i]["result"].get("isError")]
    differ = [i for i in calls if i not in failed and together[i]["result"] != alone[i]["result"]]
    for i in failed[:3]:
        print(f"FAIL {calls[i][0]} sent with {len(calls) - 1} others: {json.dumps(together[i])[:200]}")
    for i in differ[:3]:
        print(f"FAIL {calls[i][0]} {calls[i][1]} answered differently sent with others than alone")
    print(f"{len(calls) - len(failed) - len(differ)} of {len(calls)} calls sent at once over stdio answered as alone")
    return 1 if failed or differ else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--db", type=Path, default=ROOT / "dist" / "azlex.sqlite")
    # the Python of the fresh environment: requires-python is >=3.11, so run it on 3.11 as well as the default
    ap.add_argument("--python", default="3.13", help="Python version for the fresh environment (default 3.13)")
    args = ap.parse_args(argv)
    if not args.db.exists():
        print(f"no index at {args.db}: build it first (scripts/build_dist.sh)", file=sys.stderr)
        return 2
    import json
    import os

    with tempfile.TemporaryDirectory() as tmp:
        out, env = Path(tmp, "wheel"), Path(tmp, "env")
        subprocess.run(["uv", "build", "--wheel", "-o", str(out)], cwd=ROOT, check=True, capture_output=True)
        wheel = next(out.glob("*.whl"))
        subprocess.run(["uv", "venv", "-q", str(env), "--python", args.python], check=True)
        subprocess.run(["uv", "pip", "install", "-q", str(wheel)], check=True, env={**os.environ, "VIRTUAL_ENV": str(env)})
        print(f"installed {wheel.name} without the pipeline extra, Python {args.python}")
        run = subprocess.run(
            [str(env / "bin" / "python"), "-c", PROBE, json.dumps(CALLS)],
            env={**os.environ, "AZLEX_DB": str(args.db.resolve())},
            cwd=tmp,
        )
        stdio = parallel_calls(env / "bin" / "azlex-mcp", {**os.environ, "AZLEX_DB": str(args.db.resolve())}, tmp)
        return run.returncode or stdio


if __name__ == "__main__":
    raise SystemExit(main())
