import sqlite3
from pathlib import Path

from azlex_tools import release

ROOT = Path(__file__).resolve().parent.parent


def _con(read):
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE election_results (read TEXT)")
    if read:
        con.execute("INSERT INTO election_results VALUES (?)", (read,))
    return con


def test_cc0_alone_without_civicapi_rows():
    assert release.license_fields(_con("ocr")) == {"license": "CC0-1.0"}
    assert release.license_fields(sqlite3.connect(":memory:")) == {"license": "CC0-1.0"}


def test_civicapi_rows_name_their_terms_and_the_terms_file_exists():
    got = release.license_fields(_con("civicAPI"))
    assert got["license"] == "CC0-1.0 AND LicenseRef-civicAPI" and "civicAPI" in got["license_note"]
    terms = ROOT / got["license_refs"]["LicenseRef-civicAPI"]
    assert terms.is_file() and "civicapi.org" in terms.read_text()
