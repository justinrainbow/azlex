"""Quality probe over split session-law volumes: chapter gaps, duplicate
section files, resolution/measure units (``res``), act-parser recall and
unmatched title citations.

    uv run python scripts/diagnostics/probe_split.py [-v] [node_id|volume_dir ...]

With no arguments every volume that has a ``sections/`` tree is probed.
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from azlex_tools.ocr.azmemory_ingest import classify_all, load_manifest  # noqa: E402
from azlex_tools.session_laws import acts  # noqa: E402

ROOT = Path("ars")


def volume_dirs(args: list[str]) -> list[Path]:
    vols = classify_all(load_manifest(Path("data/azmemory/manifest.json")))
    if not args:
        return sorted(p.parent for p in ROOT.glob("*/*/session-laws*/sections"))
    out = []
    for a in args:
        out.append(ROOT / vols[a].rel_dir if a in vols else Path(a))
    return out


def probe(vol: Path, verbose: bool) -> dict:
    sec = vol / "sections"
    chapters = sorted(int(p.name.split("-")[1]) for p in sec.glob("chapter-*") if p.name.split("-")[1].isdigit())
    gaps = sorted(set(range(chapters[0], chapters[-1] + 1)) - set(chapters)) if chapters else []
    res = sum(
        1 for p in sec.iterdir() if p.is_dir() and not p.name.startswith("chapter-")
    )  # resolutions, memorials, measures, bills
    files = list(sec.rglob("section-*.md"))
    dups = [
        p
        for p in files
        if re.search(r"-p\d{4}(?:-\d+)?\.md$|-\d+\.md$", p.name) and not re.search(r"section-\d+[a-z]?\.md$", p.name)
    ]
    units = classified = 0
    low_mentions = Counter()
    for cdir in sec.glob("chapter-*"):
        a = acts.parse_act_dir(cdir)
        units += a.units_total
        classified += a.units_classified
        for c in a.changes:
            if c.action == "mention":
                low_mentions[
                    c.target_kind if c.target_kind != "ars" else ("title_only" if c.basis and "title" in c.basis else "unparsed")
                ] += 1
    ocr = Counter()
    for p in (vol / "pages").glob("p*.md"):
        with open(p, encoding="utf-8") as f:
            for line in f:
                if line.startswith("ocr_source:"):
                    ocr["tesseract" if "tesseract" in line else "embedded"] += 1
                    break
    r = {
        "vol": str(vol.relative_to(ROOT) if vol.is_relative_to(ROOT) else vol),
        "chapters": f"{chapters[0]}-{chapters[-1]}" if chapters else "-",
        "found": len(chapters),
        "gaps": len(gaps),
        "sections": len(files),
        "dups": len(dups),
        "res": res,
        "units": units,
        "recall": round(classified / units, 3) if units else None,
        "mentions": dict(low_mentions),
        "ocr": dict(ocr),
    }
    if verbose and gaps:
        r["gap_list"] = gaps[:30]
    return r


def main(argv: list[str]) -> int:
    verbose = "-v" in argv
    args = [part for a in argv if a != "-v" for part in a.split(",") if part]  # ids may be comma-joined
    tot = Counter()
    for vol in volume_dirs(args):
        r = probe(vol, verbose)
        tot.update(
            {
                "found": r["found"],
                "gaps": r["gaps"],
                "sections": r["sections"],
                "dups": r["dups"],
                "res": r["res"],
                "units": r["units"],
            }
        )
        print(
            f"{r['vol']}: ch {r['chapters']} found {r['found']} gaps {r['gaps']} sections {r['sections']} dups {r['dups']} res {r['res']} "
            f"units {r['units']} recall {r['recall']} mentions {r['mentions']} ocr {r['ocr']}"
            + (f" gap_list {r['gap_list']}" if "gap_list" in r else "")
        )
    print("TOTAL", dict(tot))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
