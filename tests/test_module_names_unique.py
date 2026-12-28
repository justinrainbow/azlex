"""A module-level name is bound once: two branches that each add a pattern of the same name to a module (acts.py's
running-head patterns, 2026-12-11) merge cleanly, and the later one silently replaces the earlier for every user."""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
MODULES = sorted(p for d in ("azlex_tools", "azlex_mcp") for p in (ROOT / d).rglob("*.py"))


def _bound(node: ast.stmt) -> list[str]:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [node.name]
    if isinstance(node, ast.Assign):
        return [t.id for t in node.targets if isinstance(t, ast.Name)]
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
        return [node.target.id]
    return []


def _refines(node: ast.stmt, name: str) -> bool:
    """A rebinding built from the name's own value ("COUNTIES = [c for c in COUNTIES ...]") is a refinement, not a clash."""
    value = getattr(node, "value", None)
    return value is not None and any(isinstance(n, ast.Name) and n.id == name for n in ast.walk(value))


@pytest.mark.parametrize("path", MODULES, ids=lambda p: str(p.relative_to(ROOT)))
def test_a_module_level_name_is_bound_once(path: Path):
    seen: dict[str, int] = {}
    clashes = []
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        for name in _bound(node):
            if name in seen and not _refines(node, name):
                clashes.append(f"{name}: lines {seen[name]} and {node.lineno}")
            seen.setdefault(name, node.lineno)
    assert not clashes, clashes
