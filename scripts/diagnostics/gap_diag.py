"""Show the page text around a split volume's defects.

    uv run python scripts/diagnostics/gap_diag.py <volume_dir|node_id> [--gaps 13,23] [--dups] [--context N]

Without ``--gaps`` the missing chapter numbers are computed from the
``sections/`` tree. For each gap the heading-like lines on the pages
between the neighbouring chapters are printed, so the cause (a new OCR
spelling, a lost heading, an out-of-order print) can be read off. With
``--dups`` each duplicate cluster (page-suffixed section files) is listed
with the capitalised lines at the top of the page where the numbering
restarts, which shows the heading the splitter did not recognise.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import cast

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from azlex_tools import frontmatter  # noqa: E402
from azlex_tools.ocr.azmemory_ingest import classify_all, load_manifest  # noqa: E402

HEADING_LIKE = re.compile(r"C\s?H\s?A\s?[PF]|CHAPTER|^\s*[A-Z]{5,8}\b.{0,8}$")
NOT_HEADING = re.compile(r"ARIZONA REVISED|, ARTICLE|LAWS \d{4}|CHAPTER \d+,|OF THIS CHAPTER")
CAPS_LINE = re.compile(r"^[A-Z][A-Z .,;:0-9()\-]{8,}$")


def volume_dir(arg: str) -> Path:
    p = Path(arg)
    if p.exists():
        return p
    vols = classify_all(load_manifest(Path("data/azmemory/manifest.json")))
    return Path("ars") / vols[arg].rel_dir


def chapter_pages(vol: Path) -> dict[int, int]:
    out = {}
    for cdir in (vol / "sections").glob("chapter-*"):
        n = cdir.name.split("-")[1]
        if n.isdigit() and (cdir / "chapter.md").exists():
            out[int(n)] = (frontmatter.read(cdir / "chapter.md")[0].get("pages") or [0])[0]
    return out


def gaps_of(first_page: dict[int, int]) -> list[int]:
    if not first_page:
        return []
    lo, hi = min(first_page), max(first_page)
    return sorted(set(range(lo, hi + 1)) - set(first_page))


def page_lines(vol: Path, page: int) -> list[str]:
    p = vol / "pages" / f"p{page:04d}.md"
    return frontmatter.read(p)[1].splitlines() if p.exists() else []


def gap_report(vol: Path, gaps: list[int], context: int = 0) -> list[tuple[int, int, int, list[str]]]:
    """[(gap, first_page, last_page, hits)] with heading-like lines as 'pNNN:text'."""
    first_page = chapter_pages(vol)
    rows = []
    for g in gaps:
        lo = first_page.get(g - 1) or first_page.get(g - 2) or 0
        hi = first_page.get(g + 1) or first_page.get(g + 2) or lo + 3
        hits = []
        for pg in range(max(1, lo - context), hi + 1 + context):
            for line in page_lines(vol, pg):
                if HEADING_LIKE.search(line) and not NOT_HEADING.search(line):
                    hits.append(f"p{pg}:{line.strip()[:60]}")
        rows.append((g, lo, hi, hits))
    return rows


def dup_report(vol: Path, caps_lines: int = 5) -> list[tuple[str, int, list[str]]]:
    """[(unit_dir, restart_page, caps lines at the top of that page)] for page-suffixed section files."""
    clusters: dict[str, list[int]] = defaultdict(list)
    for f in (vol / "sections").rglob("section-*-p[0-9][0-9][0-9][0-9]*.md"):
        clusters[str(f.parent.relative_to(vol / "sections"))].append(
            int(cast("re.Match[str]", re.search(r"-p(\d{4})", f.name)).group(1))
        )
    out = []
    for unit, pages in sorted(clusters.items(), key=lambda kv: -len(kv[1])):
        for pg in sorted(set(pages))[:3]:
            caps = [l.strip()[:80] for l in page_lines(vol, pg) if CAPS_LINE.match(l.strip())][:caps_lines]
            out.append((unit, pg, caps))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("volume", help="volume directory under ars/ or a manifest node id")
    ap.add_argument("--gaps", help="comma-separated chapter numbers (default: computed from sections/)")
    ap.add_argument("--dups", action="store_true", help="report duplicate clusters instead of gaps")
    ap.add_argument("--context", type=int, default=0, help="extra pages either side of each gap")
    args = ap.parse_args(argv)
    vol = volume_dir(args.volume)
    if not (vol / "sections").exists():
        print(f"{vol}: no sections/ tree (not split yet)", file=sys.stderr)
        return 1
    if args.dups:
        rows = dup_report(vol)
        print(f"== {vol} duplicate clusters: {len({u for u, _, _ in rows})}")
        for unit, pg, caps in rows:
            print(f"  {unit} restarts at p{pg}: {caps}")
        return 0
    gaps = [int(x) for x in args.gaps.split(",")] if args.gaps else gaps_of(chapter_pages(vol))
    print(f"== {vol} chapters {len(chapter_pages(vol))} gaps {gaps}")
    for g, lo, hi, hits in gap_report(vol, gaps, args.context):
        print(f"  gap {g} (p{lo}-{hi}): {hits[:8]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
