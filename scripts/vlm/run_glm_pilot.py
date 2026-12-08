"""GLM-OCR pilot: zai-org/GLM-OCR (rev 2e85a62840, bf16) through the official glmocr SDK, self-hosted: PP-DocLayoutV3
layout on CPU + vLLM on 127.0.0.1:8080; MaaS cloud mode disabled. Runs every PNG in RENDER_DIR (whole pages and
_L/_R halves) as given; writes <image name>.txt (SDK markdown, tables as HTML) and .json (layout regions).

usage: python run_glm_pilot.py RENDER_DIR OUT_DIR CONFIG
"""

import json
import sys
import time
from pathlib import Path

from glmocr import GlmOcr
from PIL import Image

RENDERS, OUT, CONFIG = sys.argv[1:4]
out = Path(OUT)
out.mkdir(parents=True, exist_ok=True)
pngs = sorted(Path(RENDERS).glob("*.png"))
tim = open(out / "timing.tsv", "w")
tim.write("image\tseconds\tchars\tregions\twidth\theight\tnote\n")
with GlmOcr(config_path=CONFIG) as parser:
    for png in pngs:
        w, h = Image.open(png).size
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
            (out / f"{png.stem}.txt").write_text(md)
            (out / f"{png.stem}.json").write_text(json.dumps(js, ensure_ascii=False, indent=1, default=str))
        except Exception as e:
            note = f"FAILED {type(e).__name__}: {str(e)[:150]}"
        sec = time.perf_counter() - t
        tim.write(f"{png.stem}\t{sec:.1f}\t{len(md)}\t{nreg}\t{w}\t{h}\t{note}\n")
        tim.flush()
        print(f"{png.stem}: {sec:.1f}s {len(md)} chars {nreg} regions {note}", flush=True)
