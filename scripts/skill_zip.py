"""The consumer skill's zip as a data release ships it: one rule for staging and restaging.

    uv run python scripts/skill_zip.py <skill folder> <built SKILL.md> <MANIFEST.json> <out.zip>

The zip holds the skill folder's files under ``azlex-statutes/`` and nothing else:
- files only, with no folder entries (as the v2026.12.08 and v2026.12.10 zips);
- each file's mode 0644, deflated, in sorted path order;
- every entry dated midnight of the build's day (``stats.built_at`` in MANIFEST.json), so the same skill and the same build
  give the same bytes;
- SKILL.md carrying the coverage block (``<!-- coverage:start -->`` to ``<!-- coverage:end -->``) of the built SKILL.md:
  the figures and the "Built ... from commit ..." line describe the index's build.

Unzip and Claude's skill loader read a zip with or without folder entries alike. Leaving them out makes the zip
reproducible, and both ``stage_release.sh`` and ``restage_skill.py`` write it through ``write_skill_zip``.
"""

from __future__ import annotations

import json
import re
import sys
import zipfile
from pathlib import Path

FOLDER = "azlex-statutes"
BLOCK = re.compile(r"<!-- coverage:start -->.*?<!-- coverage:end -->", re.S)
SKIP = {".DS_Store"}


def coverage_block(built_skill_md: str) -> str:
    """The coverage block of a built SKILL.md."""
    m = BLOCK.search(built_skill_md)
    if not m:
        raise SystemExit("the built SKILL.md has no coverage block")
    return m.group(0)


def build_day(manifest: dict) -> tuple[int, int, int, int, int, int]:
    """Midnight of the build's day, from MANIFEST.json's ``stats.built_at`` (``2026-12-10T10:24:56+00:00``)."""
    built = str((manifest.get("stats") or {}).get("built_at") or "")
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", built)
    if not m:
        raise SystemExit(f"MANIFEST.json's built_at {built!r} is not a date")
    return (int(m[1]), int(m[2]), int(m[3]), 0, 0, 0)


def write_skill_zip(skill: Path, block: str, when: tuple[int, int, int, int, int, int], out: Path) -> None:
    """Write ``out``: ``skill``'s files under ``azlex-statutes/``, SKILL.md with ``block`` as its coverage block."""
    text, n = BLOCK.subn(lambda _: block, (skill / "SKILL.md").read_text())
    if n != 1:
        raise SystemExit(f"{skill}/SKILL.md: want exactly one coverage block, found {n}")
    files = sorted(p for p in skill.rglob("*") if p.is_file() and p.name not in SKIP)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files:
            name = f"{FOLDER}/{p.relative_to(skill).as_posix()}"
            info = zipfile.ZipInfo(name, date_time=when)
            info.external_attr = 0o100644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, text.encode() if name == f"{FOLDER}/SKILL.md" else p.read_bytes())


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 4:
        raise SystemExit("usage: skill_zip.py <skill folder> <built SKILL.md> <MANIFEST.json> <out.zip>")
    skill, built, manifest, out = map(Path, args)
    write_skill_zip(skill, coverage_block(built.read_text()), build_day(json.loads(manifest.read_text())), out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
