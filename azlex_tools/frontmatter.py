"""Minimal YAML front matter reader/writer (no PyYAML dependency).

Strings are emitted as JSON strings, which are valid YAML scalars, so
quoting and escaping are always safe. Lists are emitted in flow style.
Because every value is written that way, ``load`` can parse each value
with ``json.loads`` and needs no YAML parser.
"""

from __future__ import annotations

import json
from pathlib import Path


def _scalar(value) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_scalar(v) for v in value) + "]"
    return json.dumps(str(value), ensure_ascii=False)


def dump(fields: dict) -> str:
    lines = ["---"]
    for key, value in fields.items():
        lines.append(f"{key}: {_scalar(value)}")
    lines.append("---")
    return "\n".join(lines) + "\n"


def _value(raw: str):
    raw = raw.strip()
    if raw == "null":
        return None
    if raw in ("true", "false"):
        return raw == "true"
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw  # a hand-edited plain scalar


def load(text: str) -> tuple[dict, str]:
    """Split a file written by ``dump`` into (fields, body). A file without
    front matter yields ({}, text)."""
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 4)
    if end < 0:
        return {}, text
    fields: dict = {}
    for line in text[4:end].split("\n"):
        if not line.strip():
            continue
        key, _, raw = line.partition(":")
        fields[key.strip()] = _value(raw)
    body = text[end + 5 :]
    return fields, body[1:] if body.startswith("\n") else body


def read(path: Path) -> tuple[dict, str]:
    return load(Path(path).read_text(encoding="utf-8"))


def write_if_changed(path: Path, content: str) -> bool:
    """Write ``content`` to ``path`` unless the file already holds it."""
    path = Path(path)
    if path.exists() and path.read_text(encoding="utf-8") == content:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return True
