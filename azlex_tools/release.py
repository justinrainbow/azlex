"""The release manifest's licence fields, from what the built index holds."""

from __future__ import annotations

import sqlite3

CIVICAPI_REF = "LicenseRef-civicAPI"
CIVICAPI_TERMS = "LICENSES/LicenseRef-civicAPI.txt"


def license_fields(con: sqlite3.Connection) -> dict:
    """``license`` (an SPDX expression), and where civicAPI's rows are held, ``license_note`` and ``license_refs``
    naming the terms file the release ships; CC0 alone, with no note, otherwise."""
    try:
        civic = con.execute("SELECT 1 FROM election_results WHERE read = 'civicAPI' LIMIT 1").fetchone() is not None
    except sqlite3.OperationalError:  # an index without election results
        civic = False
    if not civic:
        return {"license": "CC0-1.0"}
    return {
        "license": f"CC0-1.0 AND {CIVICAPI_REF}",
        "license_note": 'CC0 1.0, except the election_results rows read "civicAPI": free to use, attribution to civicAPI '
        "(civicapi.org) required (see sources)",
        "license_refs": {CIVICAPI_REF: CIVICAPI_TERMS},
    }
