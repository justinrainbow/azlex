"""Build the Markdown tree under ars/ from the Scrapy JSONL feeds.

    uv run azlex-render [--feeds data/feeds] [--out ars] [--year 2026 ...]

Deterministic and idempotent: run it at any time during a crawl. Each
section is placed using the title listing of its own compilation year; if
that year has no listing (or the section is not in it) the nearest later
listing is tried, then earlier ones, and the choice is recorded as
`structure_source`. Sections no listing knows go under title-N/_unplaced/.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import cast

from azlex.sessions import compilation_year_from_capture, session_label, session_slug
from azlex_tools import frontmatter
from azlex_tools.frontmatter import write_if_changed

SOURCE_RANK: dict[str | None, int] = {"live": 2, "wayback": 1}


def load_items(feeds_dir: Path):
    for path in sorted(feeds_dir.glob("*.jsonl")):
        with path.open(encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    yield json.loads(line)


def settled_year(item: dict) -> int | None:
    """The compilation a section capture belongs to. The Wayback spider lets a page's creation date overrule the
    capture date, which settles captures taken around the September republication; but the date is when the
    page's text last changed, and a section unchanged since the 1980s carries one from then (15-711, captured
    2002-2004, "created" 1986-1988). Further than a year from the capture's own compilation it is no evidence,
    and the capture date stands."""
    year = item.get("compilation_year")
    ts = item.get("wayback_timestamp") or ""
    if item.get("year_heuristic") == "creation_date" and year is not None and len(ts) >= 6:
        by_capture = compilation_year_from_capture(ts)
        if abs(by_capture - year) > 1:
            return by_capture
    return year


def _rank(item: dict) -> tuple:
    return (SOURCE_RANK.get(item.get("source"), 0), item.get("wayback_timestamp") or "", item.get("fetched_at") or "")


def build_structures(indexes: dict) -> dict:
    """(year, title) -> {section_number: (chapter, article)}."""
    out: dict = {}
    for key, item in indexes.items():
        lookup: dict = {}
        for ch in item["chapters"]:
            for art in ch["articles"]:
                for sec in art["sections"]:
                    lookup.setdefault(sec["number"], (ch, art))
        out[key] = lookup
    return out


def place(structures: dict, indexes: dict, year: int, title: int, number: str):
    years = sorted({y for (y, t) in structures if t == title})
    order = [year] + [y for y in years if y > year] + [y for y in reversed(years) if y < year]
    for y in order:
        lookup = structures.get((y, title))
        if lookup and number in lookup:
            idx = indexes[(y, title)]
            src = "live" if idx["source"] == "live" else f"wayback:{idx.get('wayback_timestamp')}"
            if y != year:
                src += f" (year {y})"
            return lookup[number][0], lookup[number][1], src
    return None, None, None


def section_filename(number: str, version: int | None = None) -> str:
    safe = re.sub(r"[^0-9A-Za-z.\-]+", "-", number)
    return f"{safe}.v{version}.md" if version and version > 1 else f"{safe}.md"


def section_path(out: Path, year: int, slug: str, title: int, chapter, article, number: str, version: int | None) -> Path:
    base = out / str(year) / slug / f"title-{title}"
    if chapter is None:
        return base / "_unplaced" / section_filename(number, version)
    base = base / f"chapter-{chapter['number'] or 'x'}"
    if article and article.get("number"):
        base = base / f"article-{article['number']}"
    return base / section_filename(number, version)


def render_section(item: dict, title_name, chapter, article, structure_source) -> str:
    fm = {
        "section": item["section"],
        "version": item.get("version"),
        "title": item["title"],
        "title_name": title_name,
        "chapter": chapter["number"] if chapter else None,
        "chapter_name": chapter["name"] if chapter else None,
        "article": (article or {}).get("number") or None,
        "article_name": (article or {}).get("name") if article else None,
        "heading": item.get("heading"),
        "compilation_year": item.get("compilation_year"),
        "session": item.get("session"),
        "source": item["source"],
        "source_url": item["source_url"],
        "original_url": item.get("original_url"),
        "wayback_timestamp": item.get("wayback_timestamp"),
        "year_heuristic": item.get("year_heuristic"),
        "creation_date": item.get("creation_date"),
        "structure_source": structure_source,
        "fetched_at": item.get("fetched_at"),
        "sha256": item.get("sha256"),
    }
    heading = item.get("heading") or ""
    version = f" (Version {item['version']})" if item.get("version") else ""
    body = "\n\n".join(item["paragraphs"])
    return frontmatter.dump(fm) + f"\n# {item['section']}. {heading}{version}\n\n{body}\n"


def title_readme(idx: dict, placed: dict, title_dir: Path) -> str:
    lines = [f"# Title {idx['title']} - {idx.get('title_name') or ''}".rstrip(), ""]
    lines.append(
        f"Compilation: {idx.get('session') or idx.get('compilation_year')}. Structure from {idx['source']}"
        + (f" capture {idx['wayback_timestamp']}" if idx.get("wayback_timestamp") else "")
        + "."
    )
    lines.append("")
    for ch in idx["chapters"]:
        lines.append(f"## Chapter {ch['number']} - {ch.get('name') or ''}".rstrip())
        lines.append("")
        for art in ch["articles"]:
            if art.get("number"):
                lines.append(f"### Article {art['number']} - {art.get('name') or ''}".rstrip())
                lines.append("")
            lines.append("| Section | Heading |")
            lines.append("|---|---|")
            for sec in art["sections"]:
                rel = placed.get((sec["number"], sec.get("version")))
                shown = sec["number"] + (f"; Version {sec['version']}" if sec.get("version") else "")
                label = f"[{shown}]({rel.as_posix()})" if rel else f"{shown} *(not archived)*"
                lines.append(f"| {label} | {sec.get('heading') or ''} |")
            lines.append("")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--feeds", default="data/feeds", type=Path)
    ap.add_argument("--out", default="ars", type=Path)
    ap.add_argument("--year", type=int, action="append", help="only render these compilation years")
    ap.add_argument("--source", choices=["live", "wayback"], help="only render sections from this source")
    args = ap.parse_args(argv)

    indexes: dict = {}
    sections: dict = {}
    for item in load_items(args.feeds):
        year = settled_year(item) if item.get("kind") == "section" else item.get("compilation_year")
        if year != item.get("compilation_year"):
            item = {**item, "compilation_year": year, "session": session_label(cast(int, year)), "year_heuristic": "capture_date"}
        if year is None or (args.year and year not in args.year):
            continue
        if item.get("kind") == "index":
            key = (year, item["title"])
            if key not in indexes or _rank(item) > _rank(indexes[key]):
                indexes[key] = item
        elif item.get("kind") == "section":
            if args.source and item["source"] != args.source:
                continue
            if not item.get("section"):
                continue
            key = (year, item["title"], item["section"], item.get("version"))
            if key not in sections or _rank(item) > _rank(sections[key]):
                sections[key] = item

    structures = build_structures(indexes)
    sessions: dict[int, str] = {}
    for (year, _), idx in indexes.items():
        if idx.get("session"):
            sessions.setdefault(year, idx["session"])

    written = unchanged = unplaced = 0
    placed: dict = defaultdict(dict)  # (year, title) -> {number: relpath from title dir}
    counts: dict = defaultdict(lambda: defaultdict(int))  # year -> title -> n
    for (year, title, number, version), item in sorted(
        sections.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2], kv[0][3] or 0)
    ):
        session = sessions.get(year) or item.get("session") or session_label(year)
        slug = session_slug(session)
        chapter, article, structure_source = place(structures, indexes, year, title, number)
        idx = indexes.get((year, title))
        title_name = (idx or {}).get("title_name")
        if title_name is None:
            for (y, t), i in indexes.items():
                if t == title and i.get("title_name"):
                    title_name = i["title_name"]
                    break
        path = section_path(args.out, year, slug, title, chapter, article, number, version)
        if chapter is None:
            unplaced += 1
        if write_if_changed(path, render_section(item, title_name, chapter, article, structure_source)):
            written += 1
        else:
            unchanged += 1
        title_dir = args.out / str(year) / slug / f"title-{title}"
        placed[(year, title)][(number, version)] = path.relative_to(title_dir)
        counts[year][title] += 1

    for (year, title), idx in sorted(indexes.items()):
        session = sessions.get(year) or session_label(year)
        title_dir = args.out / str(year) / session_slug(session) / f"title-{title}"
        if counts[year][title] == 0:
            continue
        write_if_changed(title_dir / "README.md", title_readme(idx, placed[(year, title)], title_dir))

    for year, per_title in sorted(counts.items()):
        session = sessions.get(year) or session_label(year)
        comp_dir = args.out / str(year) / session_slug(session)
        lines = [
            f"# Arizona Revised Statutes - {session}",
            "",
            f"Compilation year {year}.",
            "",
            "| Title | Name | Sections archived | Sections listed |",
            "|---|---|---|---|",
        ]
        for title in sorted(per_title):
            idx = indexes.get((year, title))
            listed = sum(len(a["sections"]) for c in idx["chapters"] for a in c["articles"]) if idx else None
            name = (idx or {}).get("title_name") or ""
            lines.append(
                f"| [{title}](title-{title}/README.md) | {name} | {per_title[title]} | {listed if listed is not None else 'n/a'} |"
            )
        write_if_changed(comp_dir / "README.md", "\n".join(lines) + "\n")

    print(
        f"sections: {len(sections)} rendered ({written} written, {unchanged} unchanged, {unplaced} unplaced); "
        f"indexes: {len(indexes)}; compilation years: {sorted(counts)}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
