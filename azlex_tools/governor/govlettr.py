"""The governor's veto letters on azleg.gov, for a session whose Session Laws volume is not printed yet.

``scripts/spiders/veto_letters.py`` saves each letter (``www.azleg.gov/govlettr/57leg/1R/HB2004.pdf``, one per
vetoed bill) and its feed records where. The PDFs are scans with no text layer, so each page is read with
Tesseract and the letter is described as the volumes' letters are (``azlex_tools.governor.vetoes.describe``). The bill is
the one the file is named for; a letter whose own reading names another bill, or none, is reported.

    uv run python -m azlex_tools.governor.govlettr --session ars/2025/57th-legislature-1st-regular-session \\
        data/research/govlettr/57leg-1R.wayback.jsonl data/research/govlettr/57leg-1R.jsonl

Written as ``vetoes-azleg.md`` in the session's directory; ``azlex_tools.governor.vetoes`` uses it for ``vetoes.md``
while the session has no printed letters.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from collections.abc import Iterable
from pathlib import Path
from typing import cast

import pymupdf

from azlex_tools.governor import vetoes

OUT_NAME = "vetoes-azleg.md"
NOTE = (
    "The governor's veto letters as azleg.gov posts them (one scanned PDF per bill), read with Tesseract "
    "(`azlex_tools.governor.govlettr`) before the session's Session Laws volume prints them. A letter's bill is the one "
    "its file is named for. A vetoed bill is not law unless the legislature passed it over the veto."
)


def read_pdf(path: Path, dpi: int = 300) -> list[str]:
    """Each page's text: its text layer where it has one, else Tesseract's reading of the page image."""
    doc = pymupdf.open(path)
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        for i, page in enumerate(cast(Iterable[pymupdf.Page], doc)):
            text = cast(str, page.get_text())
            if len(text.strip()) < 100:
                png = Path(tmp) / f"p{i}.png"
                page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY).save(png)
                text = subprocess.run(["tesseract", str(png), "-"], capture_output=True, text=True).stdout
            out.append(text)
    return out


def letter(item: dict, pages: list[str]) -> tuple[dict, str | None]:
    """The letter as ``vetoes.describe`` reads it, with the file's bill; and a note when its reading disagrees."""
    ref = item.get("wayback_url") or item["url"]
    lines = [(ref, l.rstrip()) for text in pages for l in text.splitlines() if l.strip()]
    d = vetoes.describe(lines)
    read = d["bills"]
    d["bills"], d["pages"] = [item["bill"]], [ref]
    note = None
    if item["bill"] not in read:
        note = f"{item['bill']}: the letter reads {', '.join(read) or 'no bill'}"
    elif len(read) > 1:
        note = f"{item['bill']}: the letter also names {', '.join(b for b in read if b != item['bill'])}"
    return d, note


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("feeds", nargs="+", type=Path, help="the spider's feeds; a later feed's letter replaces an earlier one's")
    ap.add_argument("--session", type=Path, required=True)
    args = ap.parse_args(argv)
    items: dict[str, dict] = {}
    for feed in args.feeds:
        if feed.exists():
            for line in feed.read_text().splitlines():
                if line.strip():
                    item = json.loads(line)
                    items[item["bill"]] = item
    found, notes = [], []
    for bill in sorted(items):
        d, note = letter(items[bill], read_pdf(Path(items[bill]["pdf"])))
        found.append(d)
        if note:
            notes.append(note)
    found.sort(key=lambda d: (vetoes.sort_date(d["date"]), d["bills"]))
    text = vetoes.render(args.session, found, []).replace(vetoes.NOTE, NOTE)
    (args.session / OUT_NAME).write_text(text, encoding="utf-8")
    print(
        f"{len(found)} letters, {sum(d['line_item'] for d in found)} line item, {sum(not d['date'] for d in found)} undated",
        file=sys.stderr,
    )
    for n in notes:
        print(f"  {n}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
