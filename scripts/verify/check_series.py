"""Run the CI workflows' steps at every commit of a pull-request series, each in a clean checkout with its own real
virtual environment, and print one table. A series is releasable only when every cell passes.

    uv run python scripts/verify/check_series.py <base> <tip> [--web] [--package] [--report <scratch>/series.json]
    e.g. uv run python scripts/verify/check_series.py public/main <tip of the series> --package

The commits are ``<base>..<tip>`` along the first parent, oldest first. At each one, in a temporary detached worktree
(removed after, unless ``--keep``):
- ``uv sync --locked --python 3.13`` into the worktree's own ``.venv``; the import check, that ``azlex_mcp`` loads from
  the worktree and not from another checkout;
- ``ruff check .`` and ``ruff format --check .``;
- ``pytest -q`` on 3.13, then ``uv sync --locked --python 3.11`` into ``.venv-3.11`` and ``pytest -q`` there;
- ``basedpyright`` on the whole tree, as CI's typecheck job. pyproject.toml points it at ``.venv``; without one it
  checks nothing and still says "0 errors", so the step fails on any line saying something was not found;
- with ``--package``: ``uv build``, the wheel's ``azlex-mcp --help`` and ``fetch-data --help``, and the versions of
  pyproject.toml, server.json and plugin.json agreeing (CI's package job, offline: the schema download is left out);
- with ``--web``: the web job (``npm ci``, lint, format check, typecheck, ``npm test``, build, ``playwright install
  chromium`` and ``npm run e2e``), where Node is allowed.

``UV_PYTHON_DOWNLOADS`` is set to ``never``: the Pythons must be installed already. Exits 1 if any step fails.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent

VERSIONS = r"""
import json, tomllib
s = json.load(open("server.json"))
v = {s["version"], s["packages"][0]["version"], json.load(open(".claude-plugin/plugin.json"))["version"],
     tomllib.load(open("pyproject.toml", "rb"))["project"]["version"]}
assert len(v) == 1, v
print("manifests ok, version", v.pop())
"""


def sh(cmd: list[str] | str, cwd: Path, env: dict, timeout: int = 3600) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, cwd=cwd, env=env, shell=isinstance(cmd, str), capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout} s"
    return p.returncode, (p.stdout + p.stderr)


def summary(name: str, out: str) -> str:
    """The line worth keeping from a step's output."""
    pats = {
        "pytest": r"^\d+ passed.*$|^.*\d+ failed.*$|^\d+ errors?.*$",
        "basedpyright": r"^\d+ errors?, \d+ warnings?, \d+ notes?$",
        "ruff": r"^All checks passed!$|^Found \d+ errors?.*$",
        "format": r"^\d+ files? (already formatted|would be reformatted).*$",
        "where": r"azlex_mcp.*$",
        "manifests": r"^manifests ok.*$",
        "vitest": r"Tests\s+\d+ passed.*$|Tests .*failed.*$",
        "e2e": r"^\s*\d+ passed.*$|^\s*\d+ failed.*$",
    }
    for key, pat in pats.items():
        if key in name:
            hits = re.findall(pat, out, re.M)
            if hits:
                return hits[-1].strip()
    lines = [x for x in out.strip().splitlines() if x.strip()]
    return lines[-1][:120] if lines else ""


def steps(args: argparse.Namespace, wt: Path) -> list[tuple[str, list[str] | str, dict]]:
    """(name, command, extra environment) in order."""
    v311 = {"UV_PROJECT_ENVIRONMENT": ".venv-3.11"}
    out: list[tuple[str, list[str] | str, dict]] = [
        ("sync 3.13", ["uv", "sync", "--locked", "--python", "3.13", "-q"], {}),
        ("where", ["uv", "run", "--no-sync", "python", "-c", "import azlex_mcp; print(azlex_mcp.__file__)"], {}),
        ("ruff", ["uv", "run", "--no-sync", "ruff", "check", "."], {}),
        ("format", ["uv", "run", "--no-sync", "ruff", "format", "--check", "."], {}),
        ("pytest 3.13", ["uv", "run", "--no-sync", "pytest", "-q", "-p", "no:cacheprovider"], {}),
        ("sync 3.11", ["uv", "sync", "--locked", "--python", "3.11", "-q"], v311),
        ("pytest 3.11", ["uv", "run", "--no-sync", "pytest", "-q", "-p", "no:cacheprovider"], v311),
        ("basedpyright", ["uv", "run", "--no-sync", "basedpyright"], {}),
    ]
    if args.package:
        out += [
            ("build", ["uv", "build", "-q"], {}),
            ("wheel --help", "uvx --from dist/*.whl azlex-mcp --help", {}),
            ("wheel fetch-data --help", "uvx --from dist/*.whl azlex-mcp fetch-data --help", {}),
            ("manifests", ["uv", "run", "--no-sync", "python", "-c", VERSIONS], {}),
        ]
    if args.web:
        out += [
            (f"web {n}", f"cd web && {c}", {})
            for n, c in [
                ("npm ci", "npm ci"),
                ("lint", "npm run lint"),
                ("format", "npm run format:check"),
                ("typecheck", "npm run typecheck"),
                ("vitest", "npm test"),
                ("build", "npm run build"),
                ("playwright", "npx playwright install chromium"),
                ("e2e", "npm run e2e"),
            ]
        ]
    return out


def check(name: str, rc: int, out: str, wt: Path) -> tuple[bool, str]:
    """Whether a step passed, beyond its exit code."""
    if rc != 0:
        return False, f"rc {rc}"
    if name == "where" and str(wt.resolve()) not in str(Path(out.strip().splitlines()[-1]).resolve()):
        return False, "imports another checkout's azlex_mcp"
    if name == "basedpyright" and re.search(r"not found", out, re.I):
        return False, "a path was not found: no real .venv, so nothing was checked"
    if name.startswith("pytest") and not re.search(r"\d+ passed", out):
        return False, "no pass line"
    return True, "ok"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("base", help="the commit the series starts from (not checked itself)")
    ap.add_argument("tip", help="the series' last commit")
    ap.add_argument("--package", action="store_true", help="also CI's package job, offline")
    ap.add_argument("--web", action="store_true", help="also the web job (needs Node and npm)")
    ap.add_argument("--keep", action="store_true", help="keep each worktree (printed) instead of removing it")
    ap.add_argument("--report", type=Path, default=None, help="every step's result and output tail, as JSON")
    a = ap.parse_args(argv)
    commits = subprocess.run(
        ["git", "rev-list", "--reverse", "--first-parent", f"{a.base}..{a.tip}"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    if not commits:
        raise SystemExit(f"no commits in {a.base}..{a.tip}")
    env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT")}
    env["UV_PYTHON_DOWNLOADS"] = "never"
    report: list[dict] = []
    failed = False
    for c in commits:
        subject = subprocess.run(["git", "log", "-1", "--format=%h %s", c], cwd=ROOT, capture_output=True, text=True)
        title = subject.stdout.strip()
        wt = Path(tempfile.mkdtemp(prefix="series-")) / "tree"
        subprocess.run(["git", "worktree", "add", "-q", "--detach", str(wt), c], cwd=ROOT, check=True)
        print(f"== {title}", flush=True)
        row: dict = {"commit": c, "title": title, "steps": []}
        try:
            for name, cmd, extra in steps(a, wt):
                t = time.time()
                rc, out = sh(cmd, wt, {**env, **extra})
                ok, why = check(name, rc, out, wt)
                line = summary(name, out)
                row["steps"].append(
                    {"step": name, "ok": ok, "why": why, "line": line, "s": round(time.time() - t), "tail": out[-3000:]}
                )
                print(f"   {'ok  ' if ok else 'FAIL'} {name:24} {line[:90]}{'' if ok else '  (' + why + ')'}", flush=True)
                failed |= not ok
                if not ok and name.startswith("sync"):
                    break  # nothing after a failed sync means anything
        finally:
            if a.keep:
                print(f"   kept {wt}")
            else:
                subprocess.run(["git", "worktree", "remove", "--force", str(wt)], cwd=ROOT, check=False)
                shutil.rmtree(wt.parent, ignore_errors=True)
        report.append(row)
    names = [s["step"] for s in report[0]["steps"]] if report else []
    for r in report:
        names += [s["step"] for s in r["steps"] if s["step"] not in names]
    print()
    print("| commit | " + " | ".join(names) + " |")
    print("|---" * (len(names) + 1) + "|")
    for r in report:
        cells = {
            s["step"]: ("ok" if s["ok"] else "**FAIL**")
            + (f" {s['line']}" if s["step"].startswith(("pytest", "basedpyright")) else "")
            for s in r["steps"]
        }
        print(f"| {r['title'][:60]} | " + " | ".join(cells.get(n, "not run") for n in names) + " |")
    if a.report:
        a.report.write_text(json.dumps(report, indent=1))
    print(f"\n{len(commits)} commits: {'FAILED' if failed else 'every step passed'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
