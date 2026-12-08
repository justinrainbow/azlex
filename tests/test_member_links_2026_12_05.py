"""Names linked to the wrong member: a senator the 2007 index heads with a district read in letters, a bare surname on
the bill status lists that print the bill's chamber's namesake with an initial, and a floor-vote name given to a member
not seated on the day (rows from the journals and the index)."""

from azlex_tools import index
from azlex_tools.journals import journal_committees as jc
from azlex_tools.journals import journal_votes as J


def _member(mid: int, name: str, district: int = 1, note: str | None = None) -> dict:
    sk, nk = index.name_keys(name)
    seated, until = J.tenure(note)
    return {"id": mid, "surname_key": sk, "name_key": nk, "district": district, "counties": None, "name": name,
            "from": None, "seated": seated, "until": until}  # fmt: skip


def test_the_2007_senate_index_heads_a_district_read_in_letters():
    for line, district in (
        ("GRAY, LINDA (R) District IO", 10),
        ("O'HALLERAN, TOM (R) District I", 1),
        ("GRAY, CHUCK (R) District 19", 19),
    ):
        m = jc._SENATOR.match(line)
        assert m and jc.district_number(m.group(4)) == district
    assert not jc._SENATOR.match("Bills, Memorials and Resolutions introduced:")


def test_a_bare_surname_beside_the_initialled_one_is_the_other_chambers_member():
    # 1999 SB1291's overview: "Rios" among the primes, "Rios P" among the co-sponsors (Senator Pete Rios)
    rosters = {
        "senate": [_member(8347, "Rios, Peter"), _member(1, "Soltero, Victor")],
        "house": [_member(8405, "Rios, Rebecca"), _member(2, "Loredo, Leah")],
    }
    rows = [
        {"measure": "SB1291", "name": "Rios", "chamber": "senate", "role": "prime", "source": "status overview"},
        {"measure": "SB1291", "name": "Rios P", "chamber": "senate", "role": "cosponsor", "source": "status overview"},
    ]
    ini = index._initialled(rows)
    assert index._status_sponsor(rows[0], rosters, {}, 1999, ini) == (8405, "house")
    assert index._status_sponsor(rows[1], rosters, {}, 1999, ini) == (8347, "senate")
    # without the initialled form in the session's lists, the bill's chamber's member as before
    assert index._status_sponsor(rows[0], rosters, {}, 1999, {}) == (8347, "senate")


def test_a_floor_vote_name_never_goes_to_a_member_not_seated_that_day():
    house = [
        _member(9371, "Kavanagh, John", 8),
        _member(9403, "Yee, Kimberly", 10, "appointed to succeed Doug Quelland (resigned); seated 2010-08-04"),
        _member(3, "Crump, Samuel T., Sr", 6),
    ]
    assert J.tenure("appointed to succeed Doug Quelland (resigned); seated 2010-08-04") == ("2010-08-04", None)
    assert J.tenure("resigned 2002-05-24; succeeded by Noemi Rodriguez Norris") == (None, "2002-05-24")
    assert J.tenure("died 1965-07-05; succeeded by Harold L. Huffer, seated 1965-09-13") == (None, "1965-07-05")
    # 2010 House, March 11 (vote 60576): "1(avanagh" is Kavanagh, never Yee (seated in August)
    assert index._floor_vote_member_ids(["1(avanagh", "Crump"], house, [], "2010-03-11", False) == [9371, 3]
    assert J.resolve("1(avanagh", house) == 9371
    # marks with no letters fit any short surname: none
    assert J.resolve("1(", house) is None
    # 2002's fifth special session, July 31: "Noemi Norris" is not Debora Norris, who resigned May 24
    norris = [_member(8668, "Norris, Debora", 11, "resigned 2002-05-24; succeeded by Noemi Rodriguez Norris")]
    assert index._floor_vote_member_ids(["Noemi Norris"], norris, [], "2002-07-31", False) == [None]
    assert index._floor_vote_member_ids(["Norris"], norris, [], "2002-03-01", False) == [8668]


def test_a_note_that_runs_two_members_records_together_dates_neither():
    note = (
        "died 1959-06-03; succeeded by Thelma Bollinger, seated 1960-01-11; appointed to succeed Mrs. Thelma Bollinger"
        " (died); seated 1960-01-11"
    )
    assert J.tenure(note) == (None, None)
    note = "appointed to succeed Mrs. Weldon Bailey (resigned); seated 1955-10-24; not seated"
    assert J.tenure(note) == (None, None)
    assert J.tenure("appointed to succeed Doug Quelland (seat vacated); seated 2010-08-04") == (None, None)
