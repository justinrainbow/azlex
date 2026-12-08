"""NOT USED ON the GPU worker: needs 15.1 GiB reserved on a 12 GiB card (620 s a page); kept for a bigger GPU.
DeepSeek-OCR-2 second reader on the results pages, WSL half of the second OCR worker's run, identical settings: model.infer
(trust_remote_code at the pinned revision), prompt '<image>\n<|grounding|>Convert the document to markdown. ',
base_size=1024, image_size=768, crop_mode=True, eval_mode=True; infer()'s own greedy decoding (temperature 0,
max_new_tokens 8192, no_repeat_ngram_size 35). Per-page cap: generate(max_time=300), partial output kept and flagged
time_cap; max_tokens when 8192 new tokens were produced. Resumable: pages with a .txt already in OUT or listed in
DONE are skipped. Rsyncs OUT to DS_DEST every SYNC pages.

usage: python run_deepseek_hf.py RENDER_DIR PAGES_TSV(header-less) DONE_TXT OUT_DIR [LIMIT]
"""

import os
import platform
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import torch
import transformers
from PIL import Image
from transformers import AutoModel, AutoTokenizer

RENDERS, PAGES, DONE, OUT = sys.argv[1:5]
LIMIT = int(sys.argv[5]) if len(sys.argv) > 5 else None
R, REV = "deepseek-ai/DeepSeek-OCR-2", "aaa02f3811945a91062062994c5c4a3f4c0af2b0"
PROMPT = "<image>\n<|grounding|>Convert the document to markdown. "
CAP, SYNC = 300, 100
DEST = os.environ.get("DS_DEST", "")
PRIORITY = [n for n in os.environ.get("DS_PRIORITY", "").split(",") if n]

out = Path(OUT)
out.mkdir(parents=True, exist_ok=True)
scratch = out.parent / "_infer_ds"
scratch.mkdir(exist_ok=True)
done = set(Path(DONE).read_text().split())
rows = [l.rstrip("\n").split("\t") for l in open(PAGES) if l.strip()]
if os.environ.get("DS_REVERSE"):
    rows.reverse()  # default: file order
rows.sort(key=lambda r: PRIORITY.index(r[1]) if r[1] in PRIORITY else len(PRIORITY))
todo = [r for r in rows if f"{r[1]}_p{int(r[2]):04d}" not in done and not (out / f"{r[1]}_p{int(r[2]):04d}.txt").exists()]
todo = todo[:LIMIT]
print(f"{len(rows)} rows, {len(todo)} to do", flush=True)

t0 = time.perf_counter()
tok = AutoTokenizer.from_pretrained(R, revision=REV, trust_remote_code=True)
model = AutoModel.from_pretrained(R, revision=REV, trust_remote_code=True, use_safetensors=True, _attn_implementation="eager")
model = model.eval().cuda().to(torch.bfloat16)
load_s = time.perf_counter() - t0
print(f"loaded {torch.cuda.memory_allocated() / 2**30:.2f} GiB in {load_s:.1f}s", flush=True)

last = {}
_generate = model.generate


def capped_generate(*a, **kw):
    kw["max_time"] = CAP
    ids = _generate(*a, **kw)
    last["new"] = ids.shape[1] - a[0].shape[1]
    last["eos"] = int(ids[0, -1]) == tok.eos_token_id
    return ids


model.generate = capped_generate


def write_run(status, n_done):
    (out / "RUN.txt").write_text(
        "\n".join(
            [
                f"status: {status}",
                f"updated: {datetime.now().isoformat(timespec='seconds')}",
                f"pages done: {n_done} ({os.environ.get('DS_ROWS_DESC', 'page list in file order')})",
                f"host: {platform.node()} (WSL2, {platform.platform()})",
                f"python: {platform.python_version()}",
                f"torch: {torch.__version__}",
                f"cuda: {torch.version.cuda}",
                f"transformers: {transformers.__version__}",
                f"device: {torch.cuda.get_device_name(0)} ({torch.cuda.get_device_properties(0).total_memory / 2**30:.2f} GiB)",
                f"model: {R} @ {REV}",
                "dtype: bfloat16 (model cast to bf16; infer() runs under torch.autocast bf16)",
                "attention: _attn_implementation='eager' for the DeepseekV2 decoder; vision encoder default (sdpa)",
                f"prompt: {PROMPT!r}",
                "infer args: base_size=1024, image_size=768, crop_mode=True, eval_mode=True",
                "decoding (the model's infer()): {'temperature': 0.0, 'max_new_tokens': 8192, 'no_repeat_ngram_size': 35} -> greedy",
                "render: 300 dpi grayscale, whole page, doc[page-1].get_pixmap(dpi=300, colorspace=pymupdf.csGRAY) (byte-identical check on 20977 p654)",
                f"per-page cap: generate(max_time={CAP}) (flag time_cap); flag max_tokens = hit 8192; partial output kept in both cases",
                f"model load seconds: {load_s:.1f}",
                f"peak GPU memory allocated: {torch.cuda.max_memory_allocated() / 2**30:.2f} GiB",
                f"peak GPU memory reserved: {torch.cuda.max_memory_reserved() / 2**30:.2f} GiB",
                "",
            ]
        )
    )


def sync():
    if not DEST:
        return
    r = subprocess.run(["rsync", "-a", "-e", "ssh -4 -o BatchMode=yes", f"{out}/", DEST], capture_output=True, text=True)
    print(f"sync rc {r.returncode} {r.stderr.strip()[:200]}", flush=True)


tp = out / "timing.tsv"
new_file = not tp.exists()
tim = open(tp, "a")
if new_file:
    tim.write("node\tpage\tsession\tyear\tseconds\tnew_tokens\twidth\theight\tflags\tnote\n")
n = 0
status = "RUNNING"
for kind, node, page, sess, year in todo:
    name = f"{node}_p{int(page):04d}"
    png = Path(RENDERS) / f"{name}.png"
    w, h = Image.open(png).size
    last.clear()
    t = time.perf_counter()
    note = ""
    txt = ""
    try:
        with torch.inference_mode():
            txt = model.infer(
                tok,
                prompt=PROMPT,
                image_file=str(png),
                output_path=str(scratch),
                base_size=1024,
                image_size=768,
                crop_mode=True,
                save_results=False,
                eval_mode=True,
            )
        torch.cuda.synchronize()
    except torch.OutOfMemoryError:
        note = "FAILED OOM"
    except Exception as e:
        note = f"FAILED {type(e).__name__}: {str(e)[:150]}"
    sec = time.perf_counter() - t
    flags = []
    if last.get("new", 0) >= 8192:
        flags.append("max_tokens")
    elif last and not last.get("eos") and sec >= CAP - 1:
        flags.append("time_cap")
    if note.startswith("FAILED OOM"):
        tim.write(f"{node}\t{page}\t{sess}\t{year}\t{sec:.1f}\t\t{w}\t{h}\t\t{note}\n")
        tim.flush()
        print(f"{name}: OOM after {sec:.1f}s; stopping", flush=True)
        status = "STOPPED (OOM)"
        break
    (out / f"{name}.txt").write_text(txt or "")
    tim.write(f"{node}\t{page}\t{sess}\t{year}\t{sec:.1f}\t{last.get('new', '')}\t{w}\t{h}\t{','.join(flags)}\t{note}\n")
    tim.flush()
    n += 1
    print(
        f"{name}: {sec:.1f}s {last.get('new')} tok {','.join(flags)} {note} peak {torch.cuda.max_memory_allocated() / 2**30:.2f} GiB",
        flush=True,
    )
    torch.cuda.empty_cache()
    if n % SYNC == 0:
        write_run(status, n)
        sync()
else:
    status = "DONE" if LIMIT is None else f"TEST ({n} pages)"
write_run(status, n)
if LIMIT is None or status.startswith("STOPPED"):
    sync()
print(status, flush=True)
