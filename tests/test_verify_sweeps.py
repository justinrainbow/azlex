"""The release sweeps (scripts/verify/sweep_no_args.py, sweep_exceptions.py) over the synthetic index, through the
server over stdio, and the review-row gate (scripts/verify/reviewed_not_found.py)."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERIFY = ROOT / "scripts" / "verify"


def _mod(name: str):
    sys.path.insert(0, str(VERIFY))
    try:
        spec = importlib.util.spec_from_file_location(name, VERIFY / f"{name}.py")
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        sys.path.remove(str(VERIFY))


def test_every_tool_with_no_arguments_and_each_year_over_stdio(synthetic_index, tmp_path, capsys):
    dbp, _ = synthetic_index
    out = tmp_path / "rows.jsonl"
    assert _mod("sweep_no_args").main(["--db", str(dbp), "--each-year", "--processes", "2", "--out", str(out)]) == 0
    rows = [json.loads(x) for x in out.read_text().splitlines()]
    bare = [r for r in rows if not r["args"]]
    assert len(bare) > 30 and {r["kind"] for r in bare} <= {"answer", "validation"}
    assert any(r["args"] for r in rows)  # the years and sessions
    assert "0 findings" in capsys.readouterr().out


def test_the_exception_sweep_runs_its_groups_and_the_wrong_kinds(synthetic_index, tmp_path, capsys):
    dbp, _ = synthetic_index
    out = tmp_path / "rows.jsonl"
    rc = _mod("sweep_exceptions").main(["--db", str(dbp), "--scale", "0.05", "--processes", "2", "--out", str(out)])
    text = capsys.readouterr().out
    assert rc == 0, text[-3000:]
    groups = {json.loads(x)["g"] for x in out.read_text().splitlines()}
    assert {"kinds", "search", "session"} <= groups
    assert "0 findings" in text


def test_a_tool_failing_inside_is_a_finding_and_a_schema_failure_is_not():
    stdio = _mod("mcp_stdio")

    class Fake(stdio.Server):
        def __init__(self, text: str, is_error: bool):  # no process: the classification only
            self.reply = {"result": {"isError": is_error, "content": [{"type": "text", "text": text}]}}

        def rpc(self, method, params):
            return self.reply

    def kind(text: str, is_error: bool = True) -> str:
        return Fake(text, is_error).call("t", {})[0]

    assert kind("Error executing tool get_vetoes: 1 validation error for get_vetoesArguments\nyear_or_slug") == "validation"
    assert kind("Error executing tool get_ballot_measures: 'int' object has no attribute 'split'") == "EXCEPTION"
    assert kind("No section 99-999 in the index.") == "refused"
    assert kind('{"result": 1, "caveats": [], "coverage": {}}', False) == "answer"
    assert kind('{"result": 1}', False) == "NOT_ENVELOPE"


def _meta_db(path: Path, not_found: list[int]) -> str:
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    reviewed = {"reviewed": {"rows": 10, "not_found": not_found, "not_found_unsettled": []}}
    con.execute("INSERT INTO meta VALUES ('build', ?)", (json.dumps(reviewed),))
    con.commit()
    return str(path)


def test_a_review_row_newly_not_found_fails_the_gate(tmp_path, capsys):
    gate = _mod("reviewed_not_found")
    old = _meta_db(tmp_path / "old.sqlite", [17, 18])
    assert gate.main([_meta_db(tmp_path / "same.sqlite", [18, 17]), old]) == 0
    assert gate.main([_meta_db(tmp_path / "fewer.sqlite", [17]), old]) == 0
    assert "found again: [18]" in capsys.readouterr().out
    assert gate.main([_meta_db(tmp_path / "more.sqlite", [17, 18, 483]), old]) == 1
    assert "newly not found: [483]" in capsys.readouterr().out
