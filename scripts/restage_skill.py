"""Restage only the skill zip of a staged data release, from this checkout's skill source, leaving the index alone.

    uv run python scripts/restage_skill.py dist/release/<tag> [--skill skills/azlex-statutes]

Use it when the skill's wording changes after a release is staged (or published) and the index is frozen. The new
zip is this checkout's ``skills/azlex-statutes`` with the coverage block (``<!-- coverage:start -->`` to
``<!-- coverage:end -->``) of the staged zip's own SKILL.md: the figures and the "Built ... from commit ..." line
describe the index's build, which has not changed.

Do not use ``scripts/stage_release.sh`` for this: it deletes the release folder and stages it again from a build
folder, re-linking its ``azlex.sqlite`` and copying its ``MANIFEST.json``, which by then may be another build's (or
gone), and ``build_dist.sh`` would rebuild the index itself. This script touches only ``azlex-statutes-skill.zip``: it
refuses to start unless the folder's ``azlex.sqlite`` matches the sha256 its ``MANIFEST.json`` records, and refuses to
finish (restoring the old zip) if the sum of ``azlex.sqlite`` or ``MANIFEST.json`` changed while it ran. It prints the
new zip's sha256. The zip follows ``scripts/skill_zip.py``'s rule (files only, 0644, dated by the build's day), so
the same skill source restaged over the same build gives the same bytes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import skill_zip  # noqa: E402  (scripts/skill_zip.py: the one rule for the zip, shared with stage_release.sh)

ZIP = "azlex-statutes-skill.zip"
FOLDER = skill_zip.FOLDER
BLOCK = skill_zip.BLOCK


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_zip(staged_zip: Path, skill: Path, manifest: dict, out: Path) -> None:
    """Write ``out`` by the shipped zip's rule (``scripts/skill_zip.py``): ``skill``'s files under ``azlex-statutes/``,
    SKILL.md carrying the staged zip's coverage block, dated by the build's day."""
    old = zipfile.ZipFile(staged_zip).read(f"{FOLDER}/SKILL.md").decode()
    if not BLOCK.search(old):
        raise SystemExit(f"{staged_zip}: its SKILL.md has no coverage block")
    skill_zip.write_skill_zip(skill, skill_zip.coverage_block(old), skill_zip.build_day(manifest), out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("release", type=Path, help="the staged release folder, e.g. dist/release/v2026.12.08")
    ap.add_argument("--skill", type=Path, default=ROOT / "skills" / FOLDER, help="the skill source folder")
    a = ap.parse_args(argv)
    rel, index, manifest, zpath = a.release, a.release / "azlex.sqlite", a.release / "MANIFEST.json", a.release / ZIP
    for p in (index, manifest, zpath):
        if not p.is_file():
            raise SystemExit(f"missing {p}")
    meta = json.loads(manifest.read_text())
    want = meta["sha256"]
    before = {index: sha256(index), manifest: sha256(manifest)}
    if before[index] != want:
        raise SystemExit(f"{index} is {before[index][:12]}…, but MANIFEST.json records {want[:12]}…: not restaging")
    old_sum = sha256(zpath)
    with tempfile.TemporaryDirectory(dir=rel) as tmp:
        new_zip, backup = Path(tmp) / ZIP, Path(tmp) / f"{ZIP}.old"
        build_zip(zpath, a.skill, meta, new_zip)
        shutil.copy2(zpath, backup)
        new_zip.replace(zpath)
        after = {p: sha256(p) for p in before}
        if after != before:
            backup.replace(zpath)
            changed = ", ".join(p.name for p in before if after[p] != before[p])
            raise SystemExit(f"{changed} changed while restaging: the old zip is put back")
    print(f"{index.name} {before[index][:12]}… and {manifest.name} {before[manifest][:12]}… unchanged")
    print(f"{ZIP}: {old_sum[:12]}… -> {sha256(zpath)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
