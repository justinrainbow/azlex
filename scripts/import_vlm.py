"""Copy a vision-language model run's page readings into the reading cache (``azlex_tools.ocr.vlm``).

    uv run python scripts/import_vlm.py <run_dir> --reader glm-ocr --model zai-org/GLM-OCR \
        --revision 2e85a62840ccac27daa451df36c736c4636b8628 --render "300 dpi grayscale, whole page" [--note ...]

The run directory holds one ``<node>_p<NNNN>[_<part>].txt`` per page image (the node a volume's id, or a journal's
name, "senate-journal-2007"). Each becomes
``data/azmemory/vlm/<node>/p<NNNN>[_<part>].<reader>.md`` with the reader, model, revision and render in its front
matter; a reading already there is replaced.
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path

from azlex_tools import frontmatter
from azlex_tools.ocr.vlm import VLM_ROOT

# a volume's node id, a chamber's journal ("senate-journal-2007_p0121.txt") or a canvass's file stem
# ("2024__ge__canvass__20241105_GeneralCanvass_Signed_p0011.txt"): the name up to its last "_pNNNN"; a half's part
# after the page ("_p0003_L") or before it ("_L_p0003")
_RUN_NAME = re.compile(r"^(.+)_p(\d{4})(?:_([A-Za-z]+))?\.txt$")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("run_dir", type=Path)
    ap.add_argument("--reader", required=True, help='short name used in file names, e.g. "glm-ocr", "claude-fable"')
    ap.add_argument("--model", required=True)
    ap.add_argument("--revision", default=None)
    ap.add_argument("--render", required=True)
    ap.add_argument("--note", default=None)
    ap.add_argument("--root", type=Path, default=VLM_ROOT)
    args = ap.parse_args(argv)
    if not re.fullmatch(r"[a-z0-9.-]+", args.reader):
        ap.error("--reader: lower-case letters, digits, '.' and '-' only")
    n = 0
    for f in sorted(args.run_dir.glob("*.txt")):
        m = _RUN_NAME.match(f.name)
        if not m:
            continue
        node, page, part = m.group(1), m.group(2), m.group(3)
        if part is None and (half := re.fullmatch(r"(.+)_([LRTB])", node)):
            # a half named before its page ("files__hist__canvass1974ge_L_p0003.txt", DeepSeek's halves runs)
            node, part = half.group(1), half.group(2)
        fields = {
            "reader": args.reader,
            "model": args.model,
            "revision": args.revision,
            "render": args.render,
            "image": f.name[:-4] + ".png",
            "imported": dt.date.today().isoformat(),
        }
        if args.note:
            fields["note"] = args.note
        out = args.root / node / f"p{page}{'_' + part if part else ''}.{args.reader}.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        frontmatter.write_if_changed(out, frontmatter.dump(fields) + "\n" + f.read_text(encoding="utf-8", errors="replace"))
        n += 1
    print(f"{n} readings imported from {args.run_dir} as {args.reader}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
