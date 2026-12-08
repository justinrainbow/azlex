"""Build robustness: one build or refresh at a time, missing inputs said, the reviewed
corrections written to a copy renamed over the index."""

import sqlite3

import pytest

from azlex_tools import index
from azlex_tools.session_laws import reviewed


def test_a_second_build_or_refresh_of_one_index_is_refused(tmp_path):
    db = tmp_path / "azlex.sqlite"
    held = index._lock(db)
    with pytest.raises(SystemExit, match="another build or refresh"):
        index._lock(db)
    held.close()
    index._lock(db).close()  # free again


def test_missing_inputs_are_said(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    missing = index.missing_inputs(tmp_path / "sessions.yaml")
    assert any(m.startswith("sessions") for m in missing) and any(m.startswith("districts") for m in missing)
    assert "input missing" in capsys.readouterr().err


def test_reviewed_corrections_leave_a_hard_linked_copy_alone(tmp_path, monkeypatch):
    db = tmp_path / "azlex.sqlite"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE t (x)")
    con.commit()
    con.close()
    staged = tmp_path / "staged.sqlite"
    staged.hardlink_to(db)
    before = staged.read_bytes()

    def apply(con, path):
        con.execute("INSERT INTO t VALUES (1)")

    monkeypatch.setattr(reviewed, "apply", apply)
    reviewed.main([str(db), "--dry-run"])
    assert sqlite3.connect(db).execute("SELECT COUNT(*) FROM t").fetchone()[0] == 0
    reviewed.main([str(db)])
    assert sqlite3.connect(db).execute("SELECT COUNT(*) FROM t").fetchone()[0] == 1
    assert staged.read_bytes() == before  # the staged release keeps its bytes
