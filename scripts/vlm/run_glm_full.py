"""GLM-OCR full run: zai-org/GLM-OCR (rev 2e85a62840, bf16) via the official glmocr SDK, self-hosted (PP-DocLayoutV3
layout on CPU + vLLM on 127.0.0.1:8080), MaaS disabled. Pages from pages.tsv, roster pages first, rendered locally at
300 dpi grayscale (doc[page-1].get_pixmap(dpi=300, colorspace=pymupdf.csGRAY)). Resumable: pages with a .txt are skipped.
Every SYNC_EVERY newly finished pages the out dir is rsynced to RSYNC_DEST. Exits 3 after 3 consecutive failures.

usage: python run_glm_full.py PDF_DIR PAGES_TSV RENDER_DIR OUT_DIR CONFIG RSYNC_DEST  ("" = no sync)
"""

import csv
import json
import subprocess
import sys
import time
from pathlib import Path

import pymupdf
from glmocr import GlmOcr

PDF, PAGES, RENDERS, OUT, CONFIG, DEST = sys.argv[1:7]
SYNC_EVERY = 300
out = Path(OUT)
out.mkdir(parents=True, exist_ok=True)
rdir = Path(RENDERS)
rdir.mkdir(parents=True, exist_ok=True)
rows = list(csv.DictReader(open(PAGES), delimiter="\t"))
rows.sort(key=lambda r: 0 if r["kind"] == "roster" else 1)  # stable: roster pages first, then results, in file order
new_tim = not (out / "timing.tsv").exists()
tim = open(out / "timing.tsv", "a")
if new_tim:
    tim.write("image\tkind\tyear\tseconds\tchars\tregions\twidth\theight\tnote\n")
    tim.flush()


def sync():
    if not DEST:
        return
    r = subprocess.run(
        ["rsync", "-a", "-e", "ssh -4 -o BatchMode=yes -o ConnectTimeout=20", f"{out}/", DEST], capture_output=True, text=True
    )
    print(f"SYNC rc={r.returncode} {r.stderr.strip()[:200]}", flush=True)


done_new, fails, docs = 0, 0, {}
with GlmOcr(config_path=CONFIG) as parser:
    for i, r in enumerate(rows, 1):
        node, page = r["node"], int(r["page"])
        name = f"{node}_p{page:04d}"
        if (out / f"{name}.txt").exists():
            continue
        png = rdir / f"{name}.png"
        if not png.exists():
            if node not in docs:
                docs.clear()
                docs[node] = pymupdf.open(f"{PDF}/{node}.pdf")
            docs[node][page - 1].get_pixmap(dpi=300, colorspace=pymupdf.csGRAY).save(png)
        pm = pymupdf.Pixmap(str(png))
        w, h = pm.width, pm.height
        t = time.perf_counter()
        note = ""
        md = ""
        nreg = ""
        try:
            res = parser.parse(str(png))
            md = getattr(res, "markdown_result", None) or getattr(res, "markdown", None) or ""
            js = getattr(res, "json_result", None)
            nreg = (
                sum(len(p) for p in js)
                if isinstance(js, list) and js and isinstance(js[0], list)
                else (len(js) if isinstance(js, list) else "")
            )
            (out / f"{name}.json").write_text(json.dumps(js, ensure_ascii=False, indent=1, default=str))
            (out / f"{name}.txt").write_text(md)
            fails = 0
        except Exception as e:
            note = f"FAILED {type(e).__name__}: {str(e)[:150]}"
            fails += 1
        sec = time.perf_counter() - t
        tim.write(f"{name}\t{r['kind']}\t{r.get('year', '')}\t{sec:.1f}\t{len(md)}\t{nreg}\t{w}\t{h}\t{note}\n")
        tim.flush()
        print(f"[{i}/{len(rows)}] {name}: {sec:.1f}s {len(md)} chars {nreg} regions {note}", flush=True)
        if note:
            if fails >= 3:
                print("STOP: 3 consecutive failures", flush=True)
                sync()
                sys.exit(3)
            continue
        done_new += 1
        if done_new % SYNC_EVERY == 0:
            sync()
sync()
print("ALL DONE", flush=True)
