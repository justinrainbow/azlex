import sqlite3
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "ocr"))
import wayback_score as ws  # noqa: E402

STATUTE = (
    "28-4842. Unclaimed vehicle; transfer of ownership\n\nA. If a vehicle remains unclaimed at the expiration "
    "of the dates prescribed in section 28-4841, the director shall make an inquiry to determine if the vehicle "
    "is a stolen vehicle."
)


def _db(tmp_path, act: str, capture: str) -> str:
    path = tmp_path / "x.sqlite"
    con = sqlite3.connect(path)
    con.executescript("""
        CREATE TABLE acts (id INTEGER PRIMARY KEY, path TEXT);
        CREATE TABLE act_units (id INTEGER PRIMARY KEY, act_id INTEGER, number TEXT, path TEXT, body_z BLOB);
        CREATE TABLE section_versions (id INTEGER PRIMARY KEY, section TEXT, compilation_year INTEGER, version INTEGER,
                                       wayback_timestamp TEXT, body_z BLOB);""")
    con.execute("INSERT INTO acts VALUES (1, '2017/53rd/session-laws-volume-1/sections/chapter-1')")
    con.execute("INSERT INTO act_units VALUES (1, 1, '8', 'x', ?)", (zlib.compress(act.encode()),))
    con.execute(
        "INSERT INTO section_versions VALUES (1, '28-4842', 2018, 1, '20180301000000', ?)", (zlib.compress(capture.encode()),)
    )
    con.commit()
    con.close()
    return str(path)


def _score(db):
    return ws.score((db, "28-4842", 2017, "53rd", 1, "8", "2017-08-09", 1))


def test_kept_text_is_scored_against_the_capture_with_the_tail_cut(tmp_path):
    act = (
        "Sec. 8. Section 28-4842, Arizona Revised Statutes, is amended to read:\n\n28-4842. Unclaimed vehicle; "
        "transfer of ownership\n\nA. Ifa vehicle remains unclaimed at the expiration of the ~~time~~ dates prescribed "
        "in section 28-4841, the director shall make an inquiry to determine if the vehicle is a stolen vehicle.\n\n"
        "Approved by the Governor May 2, 2017.\nFIRST REGULAR SESSION 2017 Ch. 323"
    )
    r = _score(_db(tmp_path, act, STATUTE))
    assert r is not None
    assert r["tail"] and r["recall"] > 0.9 and r["precision"] > 0.9 and r["precision"] < 1  # "Ifa" for "If a"


def test_a_capture_holding_the_struck_wording_is_stale(tmp_path):
    act = (
        "Sec. 8. Section 28-4842, Arizona Revised Statutes, is amended to read:\n\n28-4842. Unclaimed vehicle; "
        "transfer of ownership\n\nA. If a vehicle remains ~~on national forest or state trust land for ten days~~ "
        "unclaimed, the director shall make an inquiry."
    )
    capture = (
        "28-4842. Unclaimed vehicle; transfer of ownership\n\nA. If a vehicle remains on national forest or state "
        "trust land for ten days, the director shall make an inquiry."
    )
    assert _score(_db(tmp_path, act, capture)) == {"stale": True}


def test_a_heading_naming_another_section_is_a_parser_mismatch(tmp_path):
    act = "Sec. 8. Section 28-4842, Arizona Revised Statutes, is amended to read:\n\n28-4482. Something else\n\nA. Text."
    r = _score(_db(tmp_path, act, STATUTE))
    assert r is not None
    assert r["mismatch"] and r["heading"] == "28-4482"
