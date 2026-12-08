"""Rename the project across the tracked tree (one use: the 2026-12 rename; delete after the release).

Every tracked text file's content and every tracked path are rewritten, old name to new, keeping case, except where
the old word names the Legislature's own website or a file that means "from that site". Run from the repository
root on a clean tree; it stages nothing but the moves (``git mv``), so ``git diff`` shows the content changes.

    python3 scripts/dev/rename_project.py            # rewrite
    python3 scripts/dev/rename_project.py --check    # list what is left and what was kept, change nothing
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

OLD = "azl" + "eg"  # written in parts so this file survives its own run
NEW = "azl" + "ex"

# kept: the old word as (part of) the Legislature's hosts, its site's own paths and ids, and our names for sources
# and folders that mean "from the Legislature's site"
KEEP = re.compile(
    "|".join(
        [
            OLD + r"\\?\.\(?(?:\?:)?(?:gov|state|granicus|go?(?![a-z_]))",  # hosts, escaped in a regex or cut short in a test
            OLD + r"\[\.\]",
            OLD + r"(?:wp|internships|_gov)",
            r"email" + OLD,
            r"themes/" + OLD,
            OLD + r"[-.]css",
            r"(?:chaptered|vetoes|jlbc|jccr)-" + OLD,
            OLD + r"_journals",  # the journals azleg.gov posts (a source file's name); the variable in capitals is ours
            OLD + r"-(?:downloads|offload)",  # folders on the external drive
        ]
    ),
    re.I,
)
KEEP_CASED = re.compile(OLD.upper() + "_JOURNALS")  # ours: renamed although the lower-case form is kept

# whole files left alone: saved pages of the Legislature's site and other real fixtures
SKIP = ("tests/fixtures/",)

SPECIAL = [  # exact strings first
    ("io.github.justinrainbow/" + OLD, "ai." + NEW + "/" + NEW),
]


def _swap(m: re.Match[str]) -> str:
    w = m.group(0)
    return NEW.upper() if w.isupper() else NEW.capitalize() if w[0].isupper() else NEW


def rename(text: str) -> str:
    for a, b in SPECIAL:
        text = text.replace(a, b)
    out, pos = [], 0
    word = re.compile(OLD, re.I)
    kept = [m.span() for m in KEEP.finditer(text) if not KEEP_CASED.match(text, m.start())]
    for m in word.finditer(text):
        if any(a <= m.start() < b for a, b in kept):
            continue
        out.append(text[pos : m.start()])
        out.append(_swap(m))
        pos = m.end()
    out.append(text[pos:])
    return "".join(out)


def tracked() -> list[str]:
    return subprocess.run(["git", "ls-files", "-z"], capture_output=True, text=True, check=True).stdout.split("\0")[:-1]


def main() -> int:
    check = "--check" in sys.argv
    me = "scripts/dev/rename_project.py"
    left: list[str] = []
    changed = moved = 0
    for name in tracked():
        path = Path(name)
        if name == me or not path.is_file() or path.is_symlink():
            continue
        skip = name.startswith(SKIP)
        if not skip:
            raw = path.read_bytes()
            if b"\0" not in raw[:8192]:
                try:
                    text = raw.decode("utf-8")
                except UnicodeDecodeError:
                    text = None
                if text is not None and re.search(OLD, text, re.I):
                    new = rename(text)
                    if check:
                        left += [f"{name}: {line.strip()[:160]}" for line in new.splitlines() if re.search(OLD, line, re.I)]
                    elif new != text:
                        path.write_bytes(new.encode("utf-8"))
                        changed += 1
        target = rename(name)
        if target != name and not skip:
            if check:
                left.append(f"path: {name} -> {target}")
            else:
                Path(target).parent.mkdir(parents=True, exist_ok=True)
                subprocess.run(["git", "mv", name, target], check=True)
                moved += 1
    if check:
        print("\n".join(left))
    else:
        print(f"{changed} files rewritten, {moved} paths moved")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
