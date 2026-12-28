"""Every tool called as a client first calls it, with no arguments, against a built index; with ``--each-year``, every
tool that takes a year or a session alone, for every year and every session the index holds. A gate before a
candidate is called final, and for the published code over a new index.

    uv run python scripts/verify/sweep_no_args.py --db <build>/azlex.sqlite [--each-year] [--out <file.jsonl>]
    uv run python scripts/verify/sweep_no_args.py --db <build>/azlex.sqlite --each-year --server "uvx azlex-mcp==0.2.0"

``--server`` is the command that starts the server over stdio (``--db`` is added): by default this checkout's code
under this Python. Give the published package's command to check that users who keep it and fetch the new index
are not broken.

A tool with required arguments must answer a validation error or its own message; any other tool must answer in the
envelope. Exits 1 on any exception, a non-envelope answer, a protocol error or a server that leaves a traceback on
stderr, and lists each. Reads the index only.
"""

from __future__ import annotations

import argparse
import datetime
import json
import sqlite3
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mcp_stdio import FINDINGS, Server  # noqa: E402

DEFAULT_SERVER = [sys.executable, "-m", "azlex_mcp.server"]
YEAR_ARGS = ("year_or_slug", "year")


def jobs(tools: list[dict], db: str, each_year: bool) -> list[tuple[str, dict]]:
    out = [(t["name"], {}) for t in sorted(tools, key=lambda t: t["name"])]
    if not each_year:
        return out
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    slugs = [s for (s,) in con.execute("SELECT slug FROM sessions ORDER BY slug")]
    years = list(range(1912, datetime.date.today().year + 2))
    for t in sorted(tools, key=lambda t: t["name"]):
        schema = t.get("inputSchema") or {}
        props, required = schema.get("properties") or {}, set(schema.get("required") or [])
        arg = next((a for a in YEAR_ARGS if a in props), None)
        if arg is None or required - {arg}:
            continue
        out += [(t["name"], {arg: y}) for y in years]
        if arg == "year_or_slug":
            out += [(t["name"], {arg: s}) for s in slugs]
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--db", required=True, help="the built index")
    ap.add_argument("--server", default=None, help="the command that starts the server (default: this checkout's)")
    ap.add_argument("--each-year", action="store_true", help="also every year and session, for the tools taking one")
    ap.add_argument("--processes", type=int, default=4, help="servers run at once (default 4)")
    ap.add_argument("--out", type=Path, default=None, help="every call's row, as JSON lines")
    a = ap.parse_args(argv)
    cmd = a.server or DEFAULT_SERVER
    first = Server(cmd, a.db)
    tools = first.tools()
    required = {t["name"] for t in tools if (t.get("inputSchema") or {}).get("required")}
    todo = jobs(tools, a.db, a.each_year)
    servers = [first] + [Server(cmd, a.db) for _ in range(max(1, a.processes) - 1)]
    chunks = [todo[i :: len(servers)] for i in range(len(servers))]

    def run(k: int) -> list[dict]:
        rows = []
        for name, args in chunks[k]:
            kind, text, dt = servers[k].call(name, args)
            if not args and name in required and kind == "answer":
                kind = "NOT_REFUSED"  # a tool that needs an argument answered without one: report, not a failure
            rows.append({"tool": name, "args": args, "kind": kind, "dt": round(dt, 4), "text": text[:600]})
        return rows

    with ThreadPoolExecutor(len(servers)) as ex:
        rows = [r for part in ex.map(run, range(len(servers))) for r in part]
    errs = [s.close() for s in servers]
    if a.out:
        with open(a.out, "w") as f:
            for r in rows:
                f.write(json.dumps(r, default=str) + "\n")
    bare = [r for r in rows if not r["args"]]
    kinds = Counter(r["kind"] for r in rows)
    print(f"{len(tools)} tools; {len(rows)} calls ({len(bare)} with no arguments): {dict(sorted(kinds.items()))}")
    for r in bare:
        flag = "FAIL" if r["kind"] in FINDINGS else "ok  "
        print(f"{flag} {r['tool'] + '()':28} {r['kind']:12} {r['dt']:6.2f}s")
    bad = [r for r in rows if r["kind"] in FINDINGS]
    for r in bad[:40]:
        print(f"FAIL {r['tool']} {json.dumps(r['args'])}: {r['kind']} {r['text'][:300]}")
    tb = [e for e in errs if "Traceback" in e]
    for e in tb:
        print("FAIL the server left a traceback on stderr:", e[-1500:])
    slow = sorted(rows, key=lambda r: -r["dt"])[:5]
    print("slowest:", ", ".join(f"{r['tool']}{json.dumps(r['args'])} {r['dt']:.2f}s" for r in slow))
    print(f"{len(bad)} findings" + (f", {len(tb)} server tracebacks" if tb else ""))
    return 1 if bad or tb else 0


if __name__ == "__main__":
    sys.exit(main())
