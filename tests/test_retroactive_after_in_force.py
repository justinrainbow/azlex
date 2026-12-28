"""An act said to apply retroactively from a day after its own first day in force keeps no applies_from, and is listed
(1981 ch. 6, as printed)."""

import sqlite3
import zlib

from azlex_tools import index


def _db() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    rows = [
        (1, 1981, "6", "emergency", "1981-02-12", "1981-02-16",
         "Sec. 2. Retroactive application The provisions of this act shall apply retroactively from and after February 15, 1981."),
        (2, 2016, "359", "general", "2016-08-06", "2016-09-01",
         "Sec. 4. Effective date This act applies to taxable periods beginning the first day of the month following the"
         " general effective date."),
        (3, 1983, "186", "general", "1983-07-27", "1983-07-01",
         "Sec. 2. Retroactive effective date This act is effective retroactively to July 1, 1983."),
        (4, 2008, "233", "emergency", "2008-05-23", "2008-06-30",
         "Sec. 2. Retroactivity This act is effective retroactively to June 30, 2008."),
    ]  # fmt: skip
    for aid, year, chapter, kind, start, reach, text in rows:
        slug = "48th-legislature-2nd-regular-session" if year == 2008 else "s"
        con.execute(
            "INSERT INTO acts (id, session_slug, year, kind, path, chapter, effective_kind, effective_date, applies_from)"
            " VALUES (?, ?, ?, 'act', ?, ?, ?, ?, ?)",
            (aid, slug, year, f"a{aid}", chapter, kind, start, reach),
        )
        con.execute(
            "INSERT INTO act_units (act_id, number, kind, body_z) VALUES (?, '2', 'retroactivity', ?)",
            (aid, zlib.compress(text.encode())),
        )
    return con


def test_a_retroactive_day_after_the_first_day_in_force_is_dropped_and_listed():
    con = _db()
    listed = index.retroactive_after_in_force(con, lambda *_: None)
    got = dict(con.execute("SELECT chapter, applies_from FROM acts"))
    assert got == {"6": None, "359": "2016-09-01", "186": "1983-07-01", "233": "2008-06-30"}
    assert len(listed) == 2
    assert listed[0].startswith(
        "Laws 1981, ch. 6 (s): in force 1981-02-12, retroactive to 1981-02-16 as printed (applies_from dropped)"
    )
    assert "(kept as served, held for a reading of the act)" in listed[1]


def test_an_act_section_retroactive_to_a_day_after_its_act_took_effect_is_a_plain_later_date():
    # 2001 1st S.S. ch. 1 sec. 13 B: in force September 28, 2001; "Sections 1 through 6 and section 12 of this act are
    # effective retroactively to from and after September 30, 2001"; a held act keeps its kind and is listed
    con = _db()
    clause = "Sections 1 through 6 and section 12 of this act are effective retroactively to from and after September 30, 2001."
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, path, chapter, effective_kind, effective_date)"
        " VALUES (5, '45th-legislature-1st-special-session', 2001, 'act', 'a5', '1', 'emergency', '2001-09-28'),"
        " (6, '45th-legislature-1st-regular-session', 2001, 'act', 'a6', '321', 'emergency', '2001-05-04')"
    )
    for sid, aid, unit in ((10, 5, "2"), (11, 5, "3"), (12, 6, "7")):
        con.execute(
            "INSERT INTO act_sections (id, act_id, act_section, action, section, target_kind, eff_kind, eff_date, eff_clause)"
            " VALUES (?, ?, ?, 'amend', '36-2928', 'ars', 'retroactive', ?, ?)",
            (sid, aid, unit, "2001-10-01" if aid == 5 else "2001-07-01", clause),
        )
    listed = index.retroactive_after_in_force(con, lambda *_: None)
    got = con.execute("SELECT id, eff_kind, eff_date, applies_from FROM act_sections ORDER BY id").fetchall()
    assert got == [
        (10, "stated", "2001-10-01", None),
        (11, "stated", "2001-10-01", None),
        (12, "retroactive", "2001-07-01", None),
    ]
    assert any(x.startswith("Laws 2001, ch. 1 (45th-legislature-1st-special-session) sec. 2, 3: act in force 2001-09-28,"
                            " retroactive to 2001-10-01 as printed (kind stated)") for x in listed)  # fmt: skip
    assert any("ch. 321" in x and "(kept as served, held for a reading of the act)" in x for x in listed)
