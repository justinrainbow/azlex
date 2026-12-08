"""scripts/build_dist.sh stops before building when the downloads and their OCR are not set (no drive name default)."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "build_dist.sh"


def test_the_build_script_names_no_drive():
    text = SCRIPT.read_text(encoding="utf-8")
    assert "/Volumes/" not in text and "${AZLEX_DRIVE:-}" in text  # no default folder


@pytest.mark.skipif(not shutil.which("uv") or not shutil.which("bash"), reason="needs uv and bash")
def test_a_build_without_the_downloads_stops_with_a_plain_message(tmp_path):
    env = {k: v for k, v in os.environ.items() if k not in ("AZLEX_DOWNLOADS", "AZLEX_OCR", "AZLEX_DRIVE")}
    env["AZLEX_DRIVE"] = str(tmp_path / "no-such-folder")
    r = subprocess.run(
        ["bash", str(SCRIPT), "--db", str(tmp_path / "t.sqlite")], env=env, capture_output=True, text=True, timeout=300
    )
    assert r.returncode == 2
    assert "stopped: AZLEX_DOWNLOADS AZLEX_OCR not set to a folder" in r.stderr
    assert not (tmp_path / "t.sqlite").exists()
