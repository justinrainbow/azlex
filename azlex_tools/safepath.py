"""Paths built from names a listing or a page gives (a Wayback CDX line, a link): kept inside their folder.

A name is decoded from its URL (``%2e%2e%2f`` is ``../``), so a crafted or garbled one could reach outside the
output folder; every spider that writes such a file checks the path here first.
"""

from __future__ import annotations

from pathlib import Path


def inside(root: Path | str, path: Path | str) -> Path:
    """``path``, when it resolves inside ``root`` and names no ``..`` part; else ValueError (the file is not
    written)."""
    root, path = Path(root), Path(path)
    if ".." in path.parts or "\\" in str(path) or "\0" in str(path):
        raise ValueError(f"unsafe file name: {path}")
    if not path.resolve().is_relative_to(root.resolve()) or path.resolve() == root.resolve():
        raise ValueError(f"{path} is outside {root}")
    return path
