"""Restage only the skill zip of a staged data release, from this checkout's skill source, leaving the index alone.

    uv run python scripts/restage_skill.py dist/release/<tag> [--skill skills/azlex-statutes]

Use it when the skill's wording changes after a release is staged (or published) and the index is frozen. The new
zip is this checkout's ``skills/azlex-statutes`` with the coverage block (``<!-- coverage:start -->`` to
``<!-- coverage:end -->``) of the staged zip's own SKILL.md: the figures and the "Built ... from commit ..." line
describe the index's build, which has not changed.

Do not use ``scripts/stage_release.sh`` for this: it deletes the release folder and stages it again from ``dist/``,
re-linking ``dist/azlex.sqlite`` and copying ``dist/MANIFEST.json``, which by then may be another build's (or gone),
and ``build_dist.sh`` would rebuild the index itself. This script touches only ``azlex-statutes-skill.zip``: it
refuses to start unless the folder's ``azlex.sqlite`` matches the sha256 its ``MANIFEST.json`` records, and refuses to
finish (restoring the old zip) if the sum of ``azlex.sqlite`` or ``MANIFEST.json`` changed while it ran. It prints the
new zip's sha256: the zip stores file times, so the sum is known only once the zip is made.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ZIP = "azlex-statutes-skill.zip"
FOLDER = "azlex-statutes"
BLOCK = re.compile(r"<!-- coverage:start -->.*?<!-- coverage:end -->", re.S)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_zip(staged_zip: Path, skill: Path, out: Path) -> None:
    """Write ``out``: ``skill``'s files under ``azlex-statutes/``, SKILL.md carrying the staged zip's coverage block."""
    old = zipfile.ZipFile(staged_zip).read(f"{FOLDER}/SKILL.md").decode()
    m = BLOCK.search(old)
    if not m:
        raise SystemExit(f"{staged_zip}: its SKILL.md has no coverage block")
    text = (skill / "SKILL.md").read_text()
    new, n = BLOCK.subn(lambda _: m.group(0), text)
    if n != 1:
        raise SystemExit(f"{skill}/SKILL.md: want exactly one coverage block, found {n}")
    # the layout stage_release.sh's `zip -r` writes: each folder's entry (azlex-statutes/, azlex-statutes/references/)
    # before what it holds, files 0644 and folders 0755, so a restaged zip lists what the staged one did
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:

        def add(folder: Path) -> None:
            rel = folder.relative_to(skill).as_posix()
            d = zipfile.ZipInfo(f"{FOLDER}/" if rel == "." else f"{FOLDER}/{rel}/")
            d.external_attr = (0o40755 << 16) | 0x10  # a directory, as zip -r marks it
            z.writestr(d, b"")
            for p in sorted(folder.iterdir()):
                if p.is_dir():
                    add(p)
            for p in sorted(folder.iterdir()):
                if p.is_file() and p.name != ".DS_Store":
                    name = f"{FOLDER}/{p.relative_to(skill).as_posix()}"
                    info = zipfile.ZipInfo.from_file(p, name)
                    info.external_attr = 0o100644 << 16
                    info.compress_type = zipfile.ZIP_DEFLATED
                    z.writestr(info, new.encode() if name == f"{FOLDER}/SKILL.md" else p.read_bytes())

        add(skill)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("release", type=Path, help="the staged release folder, e.g. dist/release/v2026.12.08")
    ap.add_argument("--skill", type=Path, default=ROOT / "skills" / FOLDER, help="the skill source folder")
    a = ap.parse_args(argv)
    rel, index, manifest, zpath = a.release, a.release / "azlex.sqlite", a.release / "MANIFEST.json", a.release / ZIP
    for p in (index, manifest, zpath):
        if not p.is_file():
            raise SystemExit(f"missing {p}")
    want = json.loads(manifest.read_text())["sha256"]
    before = {index: sha256(index), manifest: sha256(manifest)}
    if before[index] != want:
        raise SystemExit(f"{index} is {before[index][:12]}…, but MANIFEST.json records {want[:12]}…: not restaging")
    old_sum = sha256(zpath)
    with tempfile.TemporaryDirectory(dir=rel) as tmp:
        new_zip, backup = Path(tmp) / ZIP, Path(tmp) / f"{ZIP}.old"
        build_zip(zpath, a.skill, new_zip)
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
