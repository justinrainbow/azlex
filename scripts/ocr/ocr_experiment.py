"""Test an OCR setting honestly: run the pipeline's baseline and one or more
variants on the same pages and compare what matters for the archive.

    uv run python scripts/ocr/ocr_experiment.py [--pages 20908:45,20908:196 | --sample 20908=16,21038=8]
        [--variant words] [--variant psm6] [--variant dpi400] [--variant best] [--workers 8]

Pages are rendered exactly as ``azlex_tools.ocr.ocr`` renders them (PyMuPDF at
the given dpi) and run through the local ``tesseract``. ``--sample N=K``
picks K pages of volume N whose cached text contains known garbles. For
each variant the report gives garbled tokens, good phrases, section-number
tokens and mean word confidence, then line-level differences, because a
single page proves nothing.

Variants: ``words`` (user-words and user-patterns from ``data/tesseract/``),
``words_nodawg`` (the same without the system dictionary), ``psm6``,
``psm4``, ``dpi400``, ``best`` (needs ``eng.traineddata`` from
tessdata_best installed as language ``eng_best``).
"""

from __future__ import annotations

import argparse
import random
import re
import subprocess
import sys
import tempfile
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from azlex_tools.ocr.ocr import mean_confidence  # noqa: E402

GARBLE = re.compile(
    r"\b(?:Anzona|Arnzona|Ravised|Rev1sed|amenaed|anended|amenced|Statutcs|Statutee|Sectlon|Secticn|1s amended|jis amended|ts amended)\b"
)
GOOD = re.compile(r"\b(?:Arizona Revised Statutes|is amended to read|is repealed|Be it enacted)\b")
SECNUM = re.compile(r"\b\d{1,2}-\d{1,5}(?:\.\d{1,3})?\b")
WORDS = Path("data/tesseract/azlex.user-words")
PATTERNS = Path("data/tesseract/azlex.user-patterns")
VARIANTS = {
    "base": [],
    "words": ["--user-words", str(WORDS), "--user-patterns", str(PATTERNS)],
    "words_nodawg": [
        "--user-words",
        str(WORDS),
        "--user-patterns",
        str(PATTERNS),
        "-c",
        "load_system_dawg=0",
        "-c",
        "load_freq_dawg=0",
    ],
    "psm6": ["--psm", "6"],
    "psm4": ["--psm", "4"],
    "dpi400": [],  # handled at render time
    "best": ["-l", "eng_best"],
}


def score(text: str, conf: float | None) -> dict:
    return {
        "garble": len(GARBLE.findall(text)),
        "good": len(GOOD.findall(text)),
        "secnum": len(SECNUM.findall(text)),
        "conf": conf or 0.0,
    }


def summarise(results: dict[tuple[str, int, str], tuple[str, float | None]]) -> dict[str, dict]:
    """Aggregate per-variant totals from {(node, page, variant): (text, conf)}."""
    agg: dict[str, dict] = {}
    for (_, _, variant), (text, conf) in results.items():
        a = agg.setdefault(variant, {"pages": 0, "garble": 0, "good": 0, "secnum": 0, "conf_sum": 0.0})
        s = score(text, conf)
        a["pages"] += 1
        for k in ("garble", "good", "secnum"):
            a[k] += s[k]
        a["conf_sum"] += s["conf"]
    for a in agg.values():
        a["mean_conf"] = round(a["conf_sum"] / a["pages"], 1) if a["pages"] else 0.0
    return agg


def sample_pages(node: str, k: int, seed: int = 1) -> list[tuple[str, int]]:
    rng = random.Random(seed)
    files = sorted(Path(f"data/azmemory/ocr/{node}").glob("*.txt"))
    bad = [p for p in files if GARBLE.search(p.read_text(errors="replace"))]
    pick = rng.sample(bad, min(k, len(bad))) if bad else rng.sample(files, min(k, len(files)))
    return [(node, int(p.stem[1:])) for p in pick]


def run_one(job: tuple[str, int, str]) -> tuple[str, int, str, str, float | None]:
    import pymupdf

    node, pno, variant = job
    dpi = 400 if variant == "dpi400" else 300
    doc = pymupdf.open(f"data/azmemory/pdf/{node}.pdf")
    png = doc[pno - 1].get_pixmap(dpi=dpi).tobytes("png")
    with tempfile.TemporaryDirectory() as td:
        img = Path(td, "page.png")
        img.write_bytes(png)
        base = Path(td, "out")
        cmd = ["tesseract", str(img), str(base)]
        extra = VARIANTS[variant]
        if "-l" not in extra:
            cmd += ["-l", "eng"]
        if "--psm" not in extra:
            cmd += ["--psm", "3"]
        cmd += extra + ["txt", "tsv"]
        subprocess.run(cmd, check=True, capture_output=True)
        text = base.with_suffix(".txt").read_text(errors="replace")
        conf = mean_confidence(base.with_suffix(".tsv").read_text(errors="replace"))
    return node, pno, variant, text, conf


def line_differences(results: dict, pages: list[tuple[str, int]], variant: str, limit: int = 14) -> list[str]:
    out = []
    for node, pno in pages:
        b = results.get((node, pno, "base"), ("", None))[0].splitlines()
        w = results.get((node, pno, variant), ("", None))[0].splitlines()
        for lb, lw in zip(b, w):
            if lb != lw and (GARBLE.search(lb) or SECNUM.search(lb) or SECNUM.search(lw)):
                out.append(f"{node} p{pno}\n    base    : {lb[:110]}\n    {variant:8s}: {lw[:110]}")
                if len(out) >= limit:
                    return out
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pages", help="explicit node:page list, e.g. 20908:45,21038:12")
    ap.add_argument("--sample", default="20908=12,21038=6,20958=6", help="node=count list of garbled pages to sample")
    ap.add_argument("--variant", action="append", default=[], choices=[v for v in VARIANTS if v != "base"])
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args(argv)
    variants = ["base"] + (args.variant or ["words"])
    if args.pages:
        pages = [(n, int(p)) for n, p in (x.split(":") for x in args.pages.split(","))]
    else:
        pages = []
        for spec in args.sample.split(","):
            node, k = spec.split("=")
            pages += sample_pages(node, int(k), args.seed)
    jobs = [(n, p, v) for n, p in pages for v in variants]
    results = {}
    with Pool(min(args.workers, len(jobs))) as pool:
        for node, pno, v, text, conf in pool.imap_unordered(run_one, jobs):
            results[(node, pno, v)] = (text, conf)
    for v, a in summarise(results).items():
        print(
            f"{v:13s} pages {a['pages']:3d} garbled {a['garble']:4d} good phrases {a['good']:4d} section numbers {a['secnum']:5d} mean conf {a['mean_conf']}"
        )
    for v in variants[1:]:
        print(f"--- line differences, base vs {v}")
        for d in line_differences(results, pages, v):
            print("  " + d)
    return 0


if __name__ == "__main__":
    sys.exit(main())
