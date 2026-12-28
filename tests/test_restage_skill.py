import hashlib
import importlib.util
import json
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _mod():
    spec = importlib.util.spec_from_file_location("restage_skill", ROOT / "scripts" / "restage_skill.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BUILT = "<!-- coverage:start -->\nBuilt 2026-12-08 from commit `11af0119`.\n<!-- coverage:end -->"


def _release(tmp_path: Path) -> tuple[Path, Path]:
    rel, skill = tmp_path / "release", tmp_path / "skill"
    rel.mkdir()
    (rel / "azlex.sqlite").write_bytes(b"the index")
    sha = hashlib.sha256(b"the index").hexdigest()
    manifest = {"artifact": "azlex.sqlite", "sha256": sha, "stats": {"built_at": "2026-12-08T09:00:00+00:00"}}
    (rel / "MANIFEST.json").write_text(json.dumps(manifest))
    with zipfile.ZipFile(rel / "azlex-statutes-skill.zip", "w") as z:
        z.writestr("azlex-statutes/SKILL.md", f"old wording\n{BUILT}\n")
        z.writestr("azlex-statutes/references/caveats.md", "old caveats\n")
    (skill / "references").mkdir(parents=True)
    (skill / "SKILL.md").write_text("new wording\n<!-- coverage:start -->\ntemplate\n<!-- coverage:end -->\n")
    (skill / "references" / "caveats.md").write_text("new caveats\n")
    (skill / ".DS_Store").write_bytes(b"x")
    return rel, skill


def test_the_skill_zip_takes_the_new_source_and_keeps_the_built_coverage_block(tmp_path, capsys):
    rel, skill = _release(tmp_path)
    before = {p: p.read_bytes() for p in (rel / "azlex.sqlite", rel / "MANIFEST.json")}
    assert _mod().main([str(rel), "--skill", str(skill)]) == 0
    z = zipfile.ZipFile(rel / "azlex-statutes-skill.zip")
    # the shipped rule (scripts/skill_zip.py): files only, no folder entries, 0644, dated by the build's day
    assert z.namelist() == ["azlex-statutes/SKILL.md", "azlex-statutes/references/caveats.md"]
    assert {i.external_attr >> 16 for i in z.infolist()} == {0o100644}
    assert {i.date_time for i in z.infolist()} == {(2026, 12, 8, 0, 0, 0)}
    assert z.read("azlex-statutes/SKILL.md").decode() == f"new wording\n{BUILT}\n"
    assert z.read("azlex-statutes/references/caveats.md") == b"new caveats\n"
    assert {p: p.read_bytes() for p in before} == before
    assert sorted(p.name for p in rel.iterdir()) == ["MANIFEST.json", "azlex-statutes-skill.zip", "azlex.sqlite"]
    assert "unchanged" in capsys.readouterr().out


def test_an_index_that_does_not_match_its_manifest_is_refused_and_nothing_changes(tmp_path):
    rel, skill = _release(tmp_path)
    (rel / "azlex.sqlite").write_bytes(b"another build")
    old = (rel / "azlex-statutes-skill.zip").read_bytes()
    with pytest.raises(SystemExit, match="MANIFEST.json records"):
        _mod().main([str(rel), "--skill", str(skill)])
    assert (rel / "azlex-statutes-skill.zip").read_bytes() == old


def test_a_change_to_the_index_while_restaging_puts_the_old_zip_back(tmp_path, monkeypatch):
    rel, skill = _release(tmp_path)
    mod, old = _mod(), (rel / "azlex-statutes-skill.zip").read_bytes()
    real = mod.build_zip

    def build_and_touch(*args):
        real(*args)
        (rel / "MANIFEST.json").write_text("{}")

    monkeypatch.setattr(mod, "build_zip", build_and_touch)
    with pytest.raises(SystemExit, match="MANIFEST.json changed"):
        mod.main([str(rel), "--skill", str(skill)])
    assert (rel / "azlex-statutes-skill.zip").read_bytes() == old


def test_restaging_the_same_source_over_the_same_build_gives_the_same_bytes(tmp_path):
    rel, skill = _release(tmp_path)
    mod = _mod()
    assert mod.main([str(rel), "--skill", str(skill)]) == 0
    first = (rel / "azlex-statutes-skill.zip").read_bytes()
    (skill / "references" / "caveats.md").touch()  # a newer file time changes nothing
    assert mod.main([str(rel), "--skill", str(skill)]) == 0
    assert (rel / "azlex-statutes-skill.zip").read_bytes() == first
