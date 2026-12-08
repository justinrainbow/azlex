import json
import sqlite3

from azlex_tools import index


def test_refresh_rebuilds_only_the_parts_named_and_records_it(tmp_path, monkeypatch):
    db = tmp_path / "azlex.sqlite"
    con = sqlite3.connect(db)
    con.executescript(index.SCHEMA)
    con.execute("INSERT INTO election_results (session_slug, year, election, election_year, office, candidate)"
                " VALUES ('s', 2025, '2024 General', 2024, 'Governor', 'Old')")  # fmt: skip
    con.execute("INSERT INTO districts (map, kind, district) VALUES ('m', 'legislative', 1)")
    con.commit()
    con.close()

    def step(con, root, log):
        con.execute("INSERT INTO election_results (session_slug, year, election, election_year, office, candidate)"
                    " VALUES ('s', 2025, '2024 General', 2024, 'Governor', 'New')")  # fmt: skip
        return {"candidates": 1}

    monkeypatch.setitem(index.REFRESHABLE, "elections", (("election_results",), step))
    got = index.refresh(db, ["elections"], tmp_path, log=lambda *a: None)
    assert got["elections"] == {"candidates": 1}
    con = sqlite3.connect(db)
    assert [r[0] for r in con.execute("SELECT candidate FROM election_results")] == ["New"]
    assert con.execute("SELECT COUNT(*) FROM districts").fetchone()[0] == 1  # left as built
    assert json.loads(con.execute("SELECT value FROM meta WHERE key = 'refreshed'").fetchone()[0])[0]["parts"] == ["elections"]
    assert not (tmp_path / "azlex.sqlite.tmp").exists()
