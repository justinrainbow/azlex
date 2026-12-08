"""Print the node ids of volumes whose OCR cache covers every page.

    uv run python scripts/ocr/cached_volumes.py [--not-split | --stale] [--dirs]

With ``--not-split`` only volumes that have no ``sections/`` tree yet are
listed, which is the set a re-split should process after new cache arrives.
With ``--stale`` only volumes whose cache holds a page re-read after the
``sections/`` tree was written are listed (the volumes a best-model re-OCR
has touched since the last split); a volume with no tree counts as stale.
``--dirs`` prints each volume's directory under ``ars/`` instead of its id.
"""

from __future__ import annotations

import glob
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from azlex_tools.ocr.azmemory_ingest import classify_all, load_manifest  # noqa: E402


def split_trees(nid: str, vol_dir: Path) -> list[Path]:
    """The volume's ``sections/`` tree plus those of further numbering runs, which sit
    under sibling session directories with the same volume directory name."""
    out = [vol_dir / "sections"] if (vol_dir / "sections").exists() else []
    readme = vol_dir / "README.md"
    runs = re.search(r"^session_runs: \"(.*)\"$", readme.read_text(), re.M) if readme.exists() else None
    slugs = set(re.findall(r"'[^']*': '([^']+)'", runs.group(1))) if runs else set()
    candidates = set(vol_dir.parent.parent.glob(f"*/{vol_dir.name}/sections"))
    for slug in slugs:  # a run may belong to another year (a mis-catalogued volume): look across the tree
        candidates |= set(Path("ars").glob(f"*/{slug}/{vol_dir.name}/sections"))
    for d in sorted(candidates):
        if d == vol_dir / "sections":
            continue
        run_readme = d.parent / "README.md"
        owned = run_readme.exists() and f'node_id: "{nid}"' in run_readme.read_text()
        if owned or d.parent.parent.name in slugs:  # a run directory may be shared with another volume of the same session
            out.append(d)
    return out


def is_stale(nid: str, sections: Path) -> bool:
    """True when a cached page was (re)written after the split tree was."""
    trees = split_trees(nid, sections.parent)
    if not trees:
        return True
    split_at = max(t.stat().st_mtime for t in trees)
    newest = max(
        (
            os.stat(f).st_mtime
            for f in glob.glob(f"data/azmemory/ocr/{nid}/p[0-9]*.json")
            if re.fullmatch(r"p\d+\.json", Path(f).name)
        ),
        default=0.0,
    )
    return newest > split_at


def main(argv: list[str]) -> int:
    only_unsplit = "--not-split" in argv
    only_stale = "--stale" in argv
    as_dirs = "--dirs" in argv
    vols = classify_all(load_manifest(Path("data/azmemory/manifest.json")))
    out = []
    for nid, v in sorted(vols.items(), key=lambda kv: (kv[1].year or 0, kv[0])):
        d = Path("ars") / v.rel_dir
        pages = len(glob.glob(str(d / "pages" / "p*.md")))
        # pages only: not p0001.prev.json, .block.json or .table.json, earlier or partial readings
        cached = sum(1 for f in glob.glob(f"data/azmemory/ocr/{nid}/p*.json") if re.fullmatch(r"p\d+\.json", Path(f).name))
        if not pages or cached < pages:
            continue
        if only_unsplit and split_trees(nid, d):
            continue
        if only_stale and not is_stale(nid, d / "sections"):
            continue
        out.append(str(v.rel_dir) if as_dirs else nid)
    print(" ".join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
