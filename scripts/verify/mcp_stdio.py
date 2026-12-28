"""A small MCP client over stdio for the release sweeps: starts a server command, lists its tools, calls them, and sorts
each answer into one kind. Used by sweep_no_args.py and sweep_exceptions.py.

The kinds:
- ``answer``: a result in the envelope (``result``, ``caveats``, ``coverage``);
- ``refused``: the tool's own message (a ToolError: not found, an argument it cannot use);
- ``validation``: the arguments failed the tool's schema;
- ``EXCEPTION``: anything else raised inside the tool, which the server reports as "Error executing tool";
- ``NOT_ENVELOPE``: an answer that is not the envelope;
- ``PROTOCOL``: a JSON-RPC error, a timeout, or the server gone.
The upper-case kinds are findings.
"""

from __future__ import annotations

import json
import queue
import re
import shlex
import subprocess
import threading
import time

FINDINGS = {"EXCEPTION", "NOT_ENVELOPE", "PROTOCOL"}


class Server:
    """One server process: ``cmd`` (a string, split as a shell would, or a list) with ``--db <db>`` added."""

    def __init__(self, cmd: str | list[str], db: str, *, timeout: float = 120.0):
        argv = shlex.split(cmd) if isinstance(cmd, str) else list(cmd)
        self.timeout = timeout
        self.p = subprocess.Popen(
            [*argv, "--db", db],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        self.lines: queue.Queue[str | None] = queue.Queue()
        self.err: list[str] = []
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._read_err, daemon=True).start()
        self.n = 0
        self.rpc(
            "initialize",
            {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "azlex-sweep", "version": "0"}},
        )
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})

    def _read(self) -> None:
        assert self.p.stdout is not None
        for line in self.p.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def _read_err(self) -> None:
        assert self.p.stderr is not None
        for line in self.p.stderr:
            self.err.append(line)

    def send(self, msg: dict) -> None:
        assert self.p.stdin is not None
        self.p.stdin.write(json.dumps(msg) + "\n")
        self.p.stdin.flush()

    def rpc(self, method: str, params: dict) -> dict:
        self.n += 1
        self.send({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params})
        deadline = time.monotonic() + self.timeout
        while True:
            try:
                line = self.lines.get(timeout=max(0.1, deadline - time.monotonic()))
            except queue.Empty:
                raise TimeoutError(f"{method}: no answer in {self.timeout:.0f} s") from None
            if line is None:
                raise ConnectionError(f"the server closed: {''.join(self.err)[-1000:]}")
            r = json.loads(line)
            if r.get("id") == self.n:
                return r

    def tools(self) -> list[dict]:
        return self.rpc("tools/list", {})["result"]["tools"]

    def call(self, name: str, args: dict) -> tuple[str, str, float]:
        """(kind, text, seconds) of one call."""
        t = time.perf_counter()
        try:
            r = self.rpc("tools/call", {"name": name, "arguments": args})
        except (TimeoutError, ConnectionError) as e:
            return "PROTOCOL", str(e), time.perf_counter() - t
        dt = time.perf_counter() - t
        if "error" in r:
            return "PROTOCOL", json.dumps(r["error"])[:600], dt
        res = r.get("result") or {}
        text = "".join(c.get("text", "") for c in res.get("content", []))
        if res.get("isError"):
            # the SDK reports a schema failure as "Error executing tool X: 1 validation error for XArguments": that is
            # the arguments, not the tool
            if re.search(r"\d+ validation errors? for \w*Arguments\b", text) or text.lower().startswith("input validation error"):
                return "validation", text, dt
            if text.startswith("Error executing tool"):
                return "EXCEPTION", text, dt
            return "refused", text, dt
        try:
            env = json.loads(text)
        except ValueError:
            return "NOT_ENVELOPE", text[:600], dt
        if not isinstance(env, dict) or sorted(env) != ["caveats", "coverage", "result"]:
            return "NOT_ENVELOPE", text[:600], dt
        return "answer", "", dt

    def close(self) -> str:
        """Stop the server; its stderr."""
        try:
            if self.p.stdin:
                self.p.stdin.close()
            self.p.wait(timeout=60)
        except subprocess.TimeoutExpired:
            self.p.kill()
        return "".join(self.err)
