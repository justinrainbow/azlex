"""An event dated from its act's applies-from date, with no clause of its own, shows the act's own sentence."""

import sqlite3
import zlib

from azlex_mcp import store


def _con(units: list[tuple[str, str]], applies_from: str = "1978-01-01"):
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE acts (id INTEGER PRIMARY KEY, applies_from TEXT)")
    con.execute("CREATE TABLE act_units (id INTEGER PRIMARY KEY, act_id INTEGER, number TEXT, page_first INTEGER, body_z BLOB)")
    con.execute("INSERT INTO acts VALUES (1, ?)", (applies_from,))
    for number, body in units:
        con.execute(
            "INSERT INTO act_units (act_id, number, page_first, body_z) VALUES (1, ?, 137, ?)",
            (number, zlib.compress(body.encode())),
        )
    return con


def test_the_act_s_sentence_goes_beside_its_date():
    con = _con([
        ("1", "Sec. 1. Section 43-112.01 is added to read: ..."),
        ("2", "Sec. 2. Effective date\n\nThe provisions of this act shall become effective retroactive to from and after "
              "December 31, 1977.\n\nApproved by the Governor, May 18, 1978."),
    ])  # fmt: skip
    events = [{"act_id": 1, "applies_from": "1978-01-01", "clause": None, "effective_kind": "general"}]
    store._applies_from_source(con, events)
    assert events[0]["applies_from_clause"] == {
        "text": "The provisions of this act shall become effective retroactive to from and after December 31, 1977.",
        "act_section": "2",
        "page": 137,
    }
    assert events[0]["effective_kind"] == "general"


def test_a_heading_run_into_the_sentence_and_a_definition_naming_the_date():
    con = _con([
        ("1", "Sec. 1. Definitions\n\n4. \"Internal revenue code\" means the code in effect as of January 1, 1992, "
              "including provisions with their retroactive effective dates."),
        ("16", "Sec. 16. Retroactivity This act applies retroactively to taxable years beginning from and after "
               "December 31, 1991."),
    ], "1992-01-01")  # fmt: skip
    got = store._act_applies_clause(con, 1, "1992-01-01")
    assert got["act_section"] == "16"  # pyright: ignore[reportOptionalSubscript]
    assert got["text"].startswith("This act applies retroactively")  # pyright: ignore[reportOptionalSubscript]


def test_an_event_with_its_own_clause_or_another_date_is_left_alone():
    con = _con([("2", "Sec. 2. Retroactivity\n\nThis act applies retroactively to from and after December 31, 1977.")])
    events = [
        {"act_id": 1, "applies_from": "1978-01-01", "clause": "Sections 1 and 2 are effective from ..."},
        {"act_id": 1, "applies_from": "1977-07-01", "clause": None},
    ]
    store._applies_from_source(con, events)
    assert not any("applies_from_clause" in e for e in events)
