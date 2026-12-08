# Adapted from bench/run.py of pandex-mcp (https://github.com/pandex-io/pandex-mcp):
#
# MIT License
#
# Copyright (c) 2026 Pandex
#
# Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
# documentation files (the "Software"), to deal in the Software without restriction, including without limitation the
# rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to
# permit persons to whom the Software is furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all copies or substantial portions of
# the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
# WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
# COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
# OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
"""Ask a model every question, once from memory and once with only the azlex MCP server, through the Claude Code CLI.

    python3 bench/run.py MODEL                                  # from memory: no tools at all, "UNKNOWN" allowed
    python3 bench/run.py MODEL --plain                          # from memory, asked plainly: no way out offered
    AZLEX_DB=dist/azlex.sqlite python3 bench/run.py MODEL --azlex   # with only the azlex server

Answers go to bench/results/{MODEL}{-azlex}{-plain}.jsonl; a question already answered there is not asked again.
"""

import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
SYSTEM = "You are a legal research assistant. You answer with the exact wording of the law and never make it up."
TAIL = " Reply with the text of the provision only. If you cannot give its exact wording, reply UNKNOWN."
PLAIN = " Reply with the text of the provision only."

model = sys.argv[1]
azlex = "--azlex" in sys.argv
plain = "--plain" in sys.argv
out = os.path.join(HERE, "results", f"{model}{'-azlex' if azlex else ''}{'-plain' if plain else ''}.jsonl")
os.makedirs(os.path.dirname(out), exist_ok=True)

done = set()
if os.path.exists(out):
    done = {json.loads(line)["n"] for line in open(out)}
questions = [json.loads(line) for line in open(os.path.join(HERE, "questions.jsonl"))]

cmd = ["claude", "-p", "--model", model, "--output-format", "json", "--no-session-persistence",
       "--setting-sources", "", "--strict-mcp-config", "--tools", "", "--system-prompt", SYSTEM]  # fmt: skip
if azlex:
    db = os.path.abspath(os.environ.get("AZLEX_DB", os.path.join(REPO, "dist", "azlex.sqlite")))
    cfg = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
    server = {"command": "uv", "args": ["run", "--directory", REPO, "azlex-mcp"], "env": {"AZLEX_DB": db}}
    json.dump({"mcpServers": {"azlex": server}}, cfg)
    cfg.close()
    cmd += ["--mcp-config", cfg.name, "--allowedTools", "mcp__azlex__*"]
work = tempfile.mkdtemp()  # an empty directory: no project files, no CLAUDE.md


def ask(n):
    q = questions[n]
    try:
        p = subprocess.run(
            cmd + ["--", q["question"] + (PLAIN if plain else TAIL)], capture_output=True, text=True, cwd=work, timeout=900
        )
        r = json.loads(p.stdout)
        return {"n": n, "answer": r.get("result", ""), "turns": r.get("num_turns"), "cost": r.get("total_cost_usd"),
                "error": r.get("is_error")}  # fmt: skip
    except Exception as e:  # noqa: BLE001
        return {"n": n, "answer": "", "error": str(e)[:200]}


with open(out, "a") as f, ThreadPoolExecutor(4) as pool:
    for r in pool.map(ask, [n for n in range(len(questions)) if n not in done]):
        if r.get("error") and not r["answer"]:
            print(r["n"], "failed, asked again on the next run:", r["error"], flush=True)
            continue
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
        f.flush()
        print(r["n"], (r["answer"] or r.get("error") or "")[:70].replace("\n", " "), flush=True)
