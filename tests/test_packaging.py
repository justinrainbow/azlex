"""The package's build configuration (pyproject.toml), read without building: the sdist's only-include list holds the
packages the wheel ships and the files the package metadata names, so a new top-level package cannot reach the wheel
and be left out of the sdist (or the reverse)."""

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
TARGETS = CONFIG["tool"]["hatch"]["build"]["targets"]


def test_the_sdist_holds_the_wheels_packages_and_the_metadata_files():
    wheel = TARGETS["wheel"]["packages"]
    sdist = TARGETS["sdist"]["only-include"]
    project = CONFIG["project"]
    files = [project["readme"], *project["license-files"], "LICENSES", "CHANGELOG.md", "pyproject.toml"]
    assert sorted(wheel) == ["azlex", "azlex_mcp", "azlex_tools"]
    for f in files:
        assert f in sdist, f
    # the rest of the list is the wheel's packages, no more and no fewer: no data, tests, web app or scripts
    assert sorted(p for p in sdist if p not in files) == sorted(wheel)
    assert len(sdist) == len(set(sdist))
    for p in sdist:
        assert (ROOT / p).exists(), p
