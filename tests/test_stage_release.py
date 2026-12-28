"""scripts/stage_release.sh stages from a named build folder, and its skill zip follows scripts/skill_zip.py's rule."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
BLOCK = "<!-- coverage:start -->\nBuilt 2026-12-10 from commit `44f7d2a0`.\n<!-- coverage:end -->"

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


def _build(folder: Path, *, failing: int = 0) -> Path:
    """A build folder as scripts/build_dist.sh --db <folder>/azlex.sqlite writes it."""
    (folder / "skill" / "azlex-statutes" / "references").mkdir(parents=True)
    (folder / "azlex.sqlite").write_bytes(b"the index")
    manifest = {
        "artifact": "azlex.sqlite",
        "sha256": hashlib.sha256(b"the index").hexdigest(),
        "bytes": 9,
        "stats": {"built_at": "2026-12-10T10:24:56+00:00"},
        "verification": {
            "facts": {"rows": 3, "pass": 3 - failing, "fail": failing, "unresolved": 0, "invalid": 0, "failed_ids": []},
            "invariants": {"over_threshold": []},
        },
    }
    (folder / "MANIFEST.json").write_text(json.dumps(manifest))
    (folder / "verify_invariants.json").write_text(json.dumps({"rules": []}))
    (folder / "skill" / "azlex-statutes" / "SKILL.md").write_text(f"the skill\n{BLOCK}\n")
    (folder / "skill" / "azlex-statutes" / "references" / "caveats.md").write_text("caveats\n")
    return folder


def _stage(tag: str, build: Path | None, out: Path) -> subprocess.CompletedProcess:
    env = {**os.environ, "AZLEX_STAGE_PYTHON": sys.executable, "AZLEX_RELEASE_DIR": str(out)}
    env.pop("AZLEX_STAGE_UNVERIFIED", None)
    args = ["bash", str(ROOT / "scripts" / "stage_release.sh"), tag] + ([str(build)] if build else [])
    return subprocess.run(args, env=env, capture_output=True, text=True, cwd=ROOT)


def test_a_named_build_folder_is_staged_with_the_shipped_zip_rule(tmp_path):
    build, out = _build(tmp_path / "final-x"), tmp_path / "release"
    r = _stage("v2026.12.10", build, out)
    assert r.returncode == 0, r.stderr + r.stdout
    assert f"from {build}" in r.stdout
    staged = out / "v2026.12.10"
    assert sorted(p.name for p in staged.iterdir()) == ["MANIFEST.json", "azlex-statutes-skill.zip", "azlex.sqlite"]
    assert (staged / "azlex.sqlite").stat().st_ino == (build / "azlex.sqlite").stat().st_ino  # a hard link, not a copy
    z = zipfile.ZipFile(staged / "azlex-statutes-skill.zip")
    assert z.namelist() == ["azlex-statutes/SKILL.md", "azlex-statutes/references/caveats.md"]
    assert {i.date_time for i in z.infolist()} == {(2026, 12, 10, 0, 0, 0)}
    assert {i.external_attr >> 16 for i in z.infolist()} == {0o100644}
    assert BLOCK in z.read("azlex-statutes/SKILL.md").decode()


def test_staging_twice_gives_the_same_zip(tmp_path):
    build, out = _build(tmp_path / "final-x"), tmp_path / "release"
    assert _stage("v2026.12.10", build, out).returncode == 0
    first = (out / "v2026.12.10" / "azlex-statutes-skill.zip").read_bytes()
    (build / "skill" / "azlex-statutes" / "SKILL.md").touch()
    assert _stage("v2026.12.10", build, out).returncode == 0
    assert (out / "v2026.12.10" / "azlex-statutes-skill.zip").read_bytes() == first


def test_a_build_whose_facts_fail_is_not_staged(tmp_path):
    build, out = _build(tmp_path / "final-x", failing=1), tmp_path / "release"
    r = _stage("v2026.12.10", build, out)
    assert r.returncode != 0 and "facts fail" in r.stderr + r.stdout
    assert not (out / "v2026.12.10").exists()


def test_a_missing_build_folder_names_itself(tmp_path):
    r = _stage("v2026.12.10", tmp_path / "nowhere", tmp_path / "release")
    assert r.returncode == 1 and "nowhere/azlex.sqlite" in r.stderr
