"""PP-OCRv5 (PaddleOCR 3.x, CPU) over the VLM sample's whole-page renders: text lines in reading order, a line per
detected row (boxes on one baseline joined with ' | '), to out/pp-ocrv5/."""

import sys
import time
from pathlib import Path

from paddleocr import PaddleOCR

pages, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
ocr = PaddleOCR(
    lang="en",
    use_doc_orientation_classify=False,
    use_doc_unwarping=False,
    use_textline_orientation=False,
    text_detection_model_name="PP-OCRv5_server_det",
    text_recognition_model_name="PP-OCRv5_server_rec",
    enable_mkldnn=True,
)  # pin v5 (paddleocr 3.7.0 defaults to PP-OCRv6_medium); paddlepaddle 3.2.2 with oneDNN
timing = ["file\tseconds"]
for png in sorted(pages.glob("*.png")):
    t0 = time.time()
    res = ocr.predict(str(png))[0]
    boxes = [
        (b[:, 1].mean(), b[:, 0].min(), b[:, 1].max() - b[:, 1].min(), t) for b, t in zip(res["rec_polys"], res["rec_texts"])
    ]
    boxes.sort()
    rows, cur = [], []
    for y, x, h, t in boxes:  # boxes whose centres lie within half a line height are one row
        if cur and abs(y - cur[-1][0]) > max(8, 0.5 * h):
            rows.append(cur)
            cur = []
        cur.append((y, x, h, t))
    if cur:
        rows.append(cur)
    text = "\n".join(" | ".join(t for _, _, _, t in sorted(r, key=lambda b: b[1])) for r in rows)
    (out / f"{png.stem}.txt").write_text(text + "\n")
    timing.append(f"{png.stem}\t{time.time() - t0:.1f}")
    print(png.stem, f"{time.time() - t0:.1f}s", flush=True)
(out / "timing.tsv").write_text("\n".join(timing) + "\n")
