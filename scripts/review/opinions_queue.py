"""Write the review server's queue of Attorney General opinion pages to read against the scan
(``data/review/opinions-queue.tsv``): every page of an Arizona Memory node 41 item that Tesseract read with a mean word
confidence under 70 (``ag_opinions.LOW_PAGE``; mostly the 1937-55 carbon copies), one line a page. The pages of
opinions that cite a statute (an A.R.S. section, or before 1956 the 1939 Code's) come first, then the lowest
confidence. A human reviewer corrects each page in the review server (``/opinion/<node>/<page>``); the reading is
saved to ``data/review/opinions/<node>/p<NNNN>.md`` and replaces that page's OCR when the index is built.

    uv run python scripts/review/opinions_queue.py      # AZLEX_DOWNLOADS and AZLEX_OCR set (see build_dist.sh)
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from azlex_tools import ag_opinions as ao
from azlex_tools import downloads

OUT = Path("data/review/opinions-queue.tsv")
COLUMNS = ("node", "page", "confidence", "number", "year", "pages", "cites")


def low_pages(folder: Path) -> list[tuple[int, float]]:
    """An item's pages read under ``LOW_PAGE``: (page, confidence)."""
    out = []
    for j in sorted(folder.glob("p[0-9]*.json")):
        try:
            conf = json.loads(j.read_text()).get("confidence")
        except (OSError, ValueError):
            continue
        if conf is not None and float(conf) < ao.LOW_PAGE and j.with_suffix(".txt").is_file():
            out.append((int(j.stem[1:]), float(conf)))
    return out


def rows(manifest: Path, ocr: Path) -> list[dict]:
    """The queue's lines, in its order."""
    out = []
    for r in ao.read_manifest(manifest):
        folder = ocr / r["node_id"]
        if not folder.is_dir() or not (low := low_pages(folder)):
            continue
        (item,) = ao.load_amp([r], ocr, log=lambda *a: None)
        cites = [s if code == "ars" else f"AC1939 {s}" for s, code, _ in ao.cites(item)]
        label = item.get("number_printed") or item.get("number") or item.get("title") or ""
        for page, conf in low:
            out.append({"node": r["node_id"], "page": page, "confidence": conf, "number": label,
                        "year": item.get("year") or "", "pages": item.get("pages") or "", "cites": ", ".join(cites)})  # fmt: skip
    out.sort(key=lambda x: (not x["cites"], x["confidence"], int(x["node"]), x["page"]))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    manifest, ocr = ao.manifest(), downloads.ocr()
    if not manifest or not manifest.is_file() or not ocr or not ocr.is_dir():
        print("set AZLEX_DOWNLOADS (node 41's manifest) and AZLEX_OCR (its Tesseract pages)", file=sys.stderr)
        return 2
    got = rows(manifest, ocr)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="", encoding="utf-8") as fh:
        fh.write(f"# {len(got)} opinion pages read under {ao.LOW_PAGE}: statute-citing opinions first, then lowest confidence\n")
        w = csv.DictWriter(fh, COLUMNS, delimiter="\t", lineterminator="\n", quoting=csv.QUOTE_NONE, escapechar="\\")
        w.writeheader()
        w.writerows(got)
    print(f"{args.out}: {len(got)} pages, {sum(bool(x['cites']) for x in got)} of them citing a statute")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
