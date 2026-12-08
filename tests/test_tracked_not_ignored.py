"""Every tracked file must also be one the ignore rules let in.

The code is published as a fresh repository from `git archive HEAD` and `git add -A` (docs/release-checklist.md).
`git add -A` skips an ignored file even when this repository tracks it, so such a file would be missing from the
published code: data/districts/school_districts.tsv was, until 2026-12-07, and its tests failed in a clone.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_no_tracked_file_is_ignored():
    if shutil.which("git") is None or not (ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    out = subprocess.run(
        ["git", "ls-files", "--cached", "--ignored", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    assert out == [], f"tracked but ignored, so missing from a fresh `git add -A` of an export: {out}"
