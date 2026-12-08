"""A chamber's title within an introduced bill's list of sponsors starts that chamber's names (47th Legislature's
introduced bills, as azleg.gov printed them)."""

from azlex_tools import index
from azlex_tools.bill_status import bill_status_sponsors as s


def _got(by: str, bill: str) -> list[tuple[str, str, str]]:
    return [(r["name"], r["chamber"], r["role"]) for r in s.from_introduced(f"Introduced by {by} AN ACT", bill)]


def test_a_senator_after_representatives_before_the_colon():
    # 2005 HB2506
    got = _got(
        "Representatives Cajero Bedford, Lopez L, Miranda B, Senator Miranda: Representatives Aguirre A, Alvarez, "
        "Anderson, Boone, Bradley, Brown, Downing, Gallardo, Paton, Prezelski, Stump, Tom, Senators Garcia, Gray",
        "HB2506",
    )
    assert got[:4] == [("Cajero Bedford", "house", "prime"), ("Lopez L", "house", "prime"), ("Miranda B", "house", "prime"),
                       ("Miranda", "senate", "prime")]  # fmt: skip
    assert got[4] == ("Aguirre A", "house", "cosponsor")
    assert got[-2:] == [("Garcia", "senate", "cosponsor"), ("Gray", "senate", "cosponsor")]
    assert not any(n.startswith(("Senator", "Representative")) for n, _, _ in got)


def test_senators_after_representatives_on_both_sides_of_the_colon():
    # 2006 HB2772
    got = _got(
        "Representatives Yarbrough, Barnes, Quelland, Rosati, Senators Aguirre, Martin: Representatives Aguirre A, "
        "Allen J, Anderson, Biggs, Boone, Burges, Downing, Gorman, Gray C, Groe, Jones, McComish, McLain, Meza, "
        "Miranda B, Murphy, Nichols, Paton, Robson, Stump, Tully, Senators Bennett, Blendu, Burns, Flake, Harper, "
        "Huppenthal, Johnson, Verschoor",
        "HB2772",
    )
    assert got[:6] == [("Yarbrough", "house", "prime"), ("Barnes", "house", "prime"), ("Quelland", "house", "prime"),
                       ("Rosati", "house", "prime"), ("Aguirre", "senate", "prime"), ("Martin", "senate", "prime")]  # fmt: skip
    assert got[6] == ("Aguirre A", "house", "cosponsor")
    assert ("Miranda B", "house", "cosponsor") in got
    assert [g for g in got if g[1] == "senate" and g[2] == "cosponsor"] == [
        (n, "senate", "cosponsor")
        for n in ("Bennett", "Blendu", "Burns", "Flake", "Harper", "Huppenthal", "Johnson", "Verschoor")
    ]


def test_a_lone_senator_and_senators_after_the_colon():
    # 2006 HB2631
    got = _got(
        "Representatives Downing, Garcia M, Kirkpatrick, Landrum Taylor, Miranda B, Senator Garcia: Representatives "
        "Aguirre A, Alvarez, Burton Cahill, Lopes, Lopez L, Lujan, Prezelski, Rios P, Tom, Senators Brotherton, Hale, "
        "Miranda, Rios",
        "HB2631",
    )
    assert ("Garcia", "senate", "prime") in got and ("Garcia M", "house", "prime") in got
    assert got[-4:] == [(n, "senate", "cosponsor") for n in ("Brotherton", "Hale", "Miranda", "Rios")]
    assert ("Rios P", "house", "cosponsor") in got


def test_and_senator_still_switches():
    got = _got("Representatives Hubbs, Konopnicki and Senator Bee", "HB2015")
    assert got == [("Hubbs", "house", "prime"), ("Konopnicki", "house", "prime"), ("Bee", "senate", "prime")]


def _m(i, surname, given):
    return {"id": i, "surname_key": surname, "name_key": f"{given} {surname}", "district": "1", "from": None}


def test_a_written_row_with_its_title_takes_that_chamber():
    # rows written before the fix: "Senators Aguirre" under the House (2006 HB2772)
    rosters = {"senate": [_m(1, "aguirre", "linda"), _m(2, "miranda", "richard")],
               "house": [_m(3, "aguirre", "amanda"), _m(4, "miranda", "ben")]}  # fmt: skip
    row = {"name": "Senators Aguirre", "chamber": "house", "source": "introduced text"}
    assert index._status_sponsor(row, rosters, {}, 2006) == (1, "senate")
    assert index._status_sponsor({**row, "name": "Senator Miranda"}, rosters, {}, 2006) == (2, "senate")
    assert index._status_sponsor({**row, "name": "Miranda B"}, rosters, {}, 2006) == (4, "house")
    # a senator of no sitting senator's surname is not the House member of it
    rosters["senate"] = [_m(1, "aguirre", "linda")]
    assert index._status_sponsor({**row, "name": "Senator Miranda"}, rosters, {}, 2006) == (None, "senate")
    # nor a prior session's House row: the year before's senators only
    earlier = {"house": [_m(5, "giffords", "gabrielle")], "senate": []}
    assert index._status_sponsor({**row, "name": "Senators Giffords"}, rosters, earlier, 2003) == (None, "senate")
    # and a representative printed with the title under a Senate bill
    srow = {"name": "Representative Miranda", "chamber": "senate", "source": "introduced text"}
    rosters["house"] = [_m(4, "miranda", "ben")]
    assert index._status_sponsor(srow, rosters, {}, 2006) == (4, "house")
