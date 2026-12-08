"""The SQL blocks in the data release's README run on the built index and return rows (when dist/ holds one)."""

import re
import sqlite3
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "docs" / "data-release" / "README.md"
DB = ROOT / "dist" / "azlex.sqlite"
BLOCKS = re.findall(r"```sql\n(.*?)```", README.read_text(), re.S)


def test_readme_has_sql_blocks():
    assert len(BLOCKS) >= 3


@pytest.mark.skipif(not DB.exists(), reason="no built index in dist/")
@pytest.mark.parametrize("sql", BLOCKS, ids=[f"block{i + 1}" for i in range(len(BLOCKS))])
def test_readme_sql_returns_rows(sql):
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    try:
        assert con.execute(sql).fetchall(), sql
    finally:
        con.close()
