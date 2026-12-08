"""Bill-file facts a human reviewer settled (data/review/bill_file_facts.tsv)."""

from pathlib import Path

import pytest

from azlex_tools import index
from azlex_tools.bill_files import reviewed

S86, S88, S80 = (
    "37th-legislature-2nd-regular-session",
    "38th-legislature-2nd-regular-session",
    "34th-legislature-2nd-regular-session",
)
SRC = "senate file 270553 p. 1, Senate history report (Tesseract)"
B2_SPONSORS = ["BARR", "MEREDITH", "BAKER", "HAMILTON", "GUTIERREZ", "AKUNASEK", "USDANE"]


def _member(mid: int, name: str, district: int) -> dict:
    return {"id": mid, "surname_key": name.split()[-1], "name_key": name, "district": district, "from": None}


# 1986's 37th Legislature, 2nd Regular Session, as the members table gives the names B2 prints
ROSTERS_1986 = {
    "house": [
        _member(6824, "bart baker", 9),
        _member(6825, "burton barr", 18),
        _member(6841, "art hamilton", 22),
        _member(6864, "jim meredith", 26),
    ],
    "senate": [
        _member(6798, "alfredo gutierrez", 23),
        _member(6799, "jaime p gutierrez", 11),
        _member(6806, "carl j kunasek", 21),
        _member(6820, "robert usdane", 28),
    ],
}


def test_b2_s_sponsors_link_as_any_file_s_do_and_the_two_senate_gutierrezes_are_not_guessed():
    got = []
    for i, n in enumerate(B2_SPONSORS, 1):
        s = {"name": n, "role": "sponsor", "position": i}
        mid, chamber, _ = index._bill_file_sponsor_member(s, "house", ROSTERS_1986, {}, 1986)
        got.append((n, mid, chamber if mid else None))
    assert got == [
        ("BARR", 6825, "house"),
        ("MEREDITH", 6864, "house"),
        ("BAKER", 6824, "house"),
        ("HAMILTON", 6841, "house"),
        ("GUTIERREZ", None, None),  # Alfredo and Jaime P. both sit in the Senate; the list prints no initial
        ("AKUNASEK", 6806, "senate"),  # Carl J. Kunasek: a letter run onto the front of the surname
        ("USDANE", 6820, "senate"),
    ]


def _sessions() -> dict[str, list[dict]]:
    """1988 HB2511's one file is the 1986 bill's Senate history report (B2); 1986 HB2511's House file reads nothing."""
    return {
        S88: [
            {
                "bill": "HB2511",
                "files": [{"node_id": "270553", "collection": "senate"}],
                "facts": {
                    "outcome": {
                        "value": "signed",
                        "confidence": "high",
                        "source": SRC + " + glm+deepseek",
                        "printed": "[05/21/86]",
                    },
                    "chapter": {"value": "392", "confidence": "medium", "source": SRC},
                },
                "sponsors": [{"name": "BARR", "role": "sponsor", "position": 1, "confidence": "medium", "source": SRC}],
                "events": [{"chamber": "senate", "event": "first reading", "source": SRC}],
                "notes": [],
            },
            {
                "bill": "HB2512",
                "files": [{"node_id": "270554", "collection": "senate"}],
                "facts": {},
                "sponsors": [],
                "events": [],
                "notes": [],
            },
        ],
        S86: [
            {
                "bill": "HB2511",
                "files": [{"node_id": "259371", "collection": "house"}],
                "facts": {"outcome": {"value": "unknown", "confidence": "low", "source": "no form read gives the outcome"}},
                "sponsors": [],
                "events": [],
                "notes": [],
            }
        ],
        S80: [
            {
                "bill": "HB2343",
                "files": [{"node_id": "282719", "collection": "house"}],
                "facts": {"outcome": {"value": "signed", "confidence": "high", "source": "house file 282719 p. 1, cover memo"}},
                "sponsors": [],
                "events": [],
                "notes": [],
            }
        ],
    }


def test_the_reviewed_rows_move_b2_s_file_to_1986_and_fill_b1_s_chapter():
    sessions = _sessions()
    rows = [r for r in reviewed.load() if r["bill"] in ("HB2343", "HB2511")]  # the rows this fixture's bills have
    counts = reviewed.apply(rows, sessions)
    assert counts == {"facts": 4, "sponsor_lists": 1, "files_moved": 1, "bills_dropped": 1, "not_found": 0}
    assert [b["bill"] for b in sessions[S88]] == ["HB2512"]  # 1988 HB2511 had no other file
    b86 = sessions[S86][0]
    assert [f["node_id"] for f in b86["files"]] == ["259371", "270553"]
    assert {k: v["value"] for k, v in b86["facts"].items()} == {"outcome": "signed", "chapter": "398", "signed": "1986-05-21"}
    assert b86["facts"]["chapter"]["confidence"] == "high" and "a human reviewer" in b86["facts"]["chapter"]["source"]
    assert b86["facts"]["outcome"]["printed"] == "[05/21/86]"
    # the reviewer's list replaces the machine's (whose fifth was "CGCUTIERREZAKLINASEK"), in the printed order
    assert [s["name"] for s in b86["sponsors"]] == B2_SPONSORS and len(b86["events"]) == 1
    assert b86["sponsors_reviewed"] and [s["position"] for s in b86["sponsors"]] == list(range(1, 8))
    assert all(s["confidence"] == "high" and s["source"].startswith("a human reviewer") for s in b86["sponsors"])
    assert index._bill_file_act_check(b86, (11510, "398", "1986-05-21", "act"), None, False) == ("agrees", None)
    b80 = sessions[S80][0]
    assert b80["facts"]["chapter"]["value"] == "185"
    assert index._bill_file_act_check(b80, (9044, "185", "1980-04-23", "act"), None, False) == ("agrees", None)


def test_a_file_shared_with_another_keeps_its_bill_and_its_joint_facts():
    joint = "house file 1 p. 1 (Tesseract) and senate file 2 p. 1 (Tesseract)"
    sessions = {
        "a": [
            {
                "bill": "SB1",
                "files": [{"node_id": "1", "collection": "house"}, {"node_id": "2", "collection": "senate"}],
                "facts": {"chapter": {"value": "5", "confidence": "high", "source": joint}},
                "sponsors": [],
                "events": [],
                "notes": [],
            }
        ],
        "b": [],
    }
    rows = [{"session": "a", "bill": "SB1", "field": "file", "value": "2 b SB1", "read_by": "r", "evidence": ""}]
    assert reviewed.apply(rows, sessions)["files_moved"] == 1
    assert sessions["a"][0]["facts"]["chapter"]["value"] == "5"  # read from both files: not moved
    assert [f["node_id"] for f in sessions["b"][0]["files"]] == ["2"]


def test_a_bad_row_is_refused(tmp_path: Path):
    p = tmp_path / "f.tsv"
    p.write_text("session\tbill\tfield\tvalue\tread_by\tevidence\ns\tHB1\ttitle\tx\tr\te\n", encoding="utf-8")
    with pytest.raises(ValueError):
        reviewed.load(p)
    p.write_text("session\tbill\tfield\tvalue\tread_by\tevidence\ns\tHB1\tfile\t270553\tr\te\n", encoding="utf-8")
    with pytest.raises(ValueError):
        reviewed.load(p)


def test_a_veto_overridden_is_an_enacted_outcome_that_agrees_with_its_act():
    from azlex_tools import index

    b = {"bill": "SB1012", "facts": {"outcome": {"value": "veto overridden"}, "chapter": {"value": None}}}
    code, note = index._bill_file_act_check(b, (1, "38", None, "act"), None, vetoed=True)
    assert code == "agrees" and note is not None and "chapter 38" in note
