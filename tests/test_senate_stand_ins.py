"""The Senate President's one-day committee appointments (journal_committees.stand_ins) and the member-page seats they
explain (committees.drop_stand_ins): sentences as the Senate journals print them."""

from azlex_tools.journals.journal_committees import stand_ins
from azlex_tools.people.committees import drop_stand_ins


def _one(day, text):
    return stand_ins([(day, text)])


def test_for_today():
    s = "Senator Kerr was temporarily appointed to the Committee on Finance and Commerce for today, January 22, 2024"
    [r] = _one("2024-01-22", s)
    assert (r["name"], r["first"], r["last"]) == ("Kerr", "2024-01-22", "2024-01-22")
    assert r["committee"].startswith("finance and commerce")


def test_replaced_senator_is_not_the_stand_in():
    s = (
        "Senator Fernandez was appointed to the Committee on Education to temporarily replace Senator Marsh for "
        "Wednesday, March, 8, 2023"
    )
    assert [(r["name"], r["first"]) for r in _one("2023-03-07", s)] == [("Fernandez", "2023-03-08")]


def test_one_named_day_without_temporarily():
    # 2024 p. ...: no "temporarily", one day
    s = "Senator Borrelli was appointed to the Committee on Appropriations for Thursday, June 13, 2024"
    assert [(r["name"], r["last"]) for r in _one("2024-06-13", s)] == [("Borrelli", "2024-06-13")]


def test_list_until_a_day():
    s = (
        "The President announced the following appointments to temporarily replace Senator Mendez until January 28, "
        "2022: Senator Gonzales to the Committee on Government, Senator Steele to the Committee on Finance and Senator "
        "Marsh to the Committee on Natural Resources, Energy and Water"
    )
    rows = _one("2022-01-18", s)
    assert [(r["name"], r["committee"].split()[0], r["first"], r["last"]) for r in rows] == [
        ("Gonzales", "government", "2022-01-18", "2022-01-28"),
        ("Steele", "finance", "2022-01-18", "2022-01-28"),
        ("Marsh", "natural", "2022-01-18", "2022-01-28"),
    ]


def test_dates_before_the_appointment_are_not_its_days():
    # 2023: the House's messages, each dated, run into the appointment with no full stop between
    s = (
        "(June 12, 2023) House passed on Third Reading Senate Bill 1244 (43-17-0-0-0) amended BUSINESS ON THE "
        "PRESIDENT'S DESK APPOINTMENTS BY THE PRESIDENT The following appointments were made by the President and not "
        "read in formal session: Senator Borrelli was appointed to the Committee on Natural Resources, Energy and Water "
        "to replace Senator Shope for Monday, July 31, 2023"
    )
    assert [(r["name"], r["first"]) for r in _one("2023-07-31", s)] == [("Borrelli", "2023-07-31")]


def test_a_lasting_appointment_is_no_stand_in():
    s = "The President appointed Senator Gray to replace Senator Pace and Senator Quezada to replace Senator Stahl Hamilton to the Committee on Ethics"
    assert _one("2022-05-23", s) == []


def _seat(name, committee, role, chamber="senate"):
    return {"name": name, "committee": committee, "role": role, "chamber": chamber, "captured": "20241109"}


def test_drop_the_member_page_seat_of_a_stand_in():
    # 2024 Senate Health and Human Services: Anna Hernandez "( until 03-13-2024 )" on her member page, appointed in
    # Senator Gonzales's place for March 12
    ins = _one(
        "2024-03-12",
        "Senator Hernandez was appointed to the Committee on Health and Human Services to temporarily replace Senator "
        "Gonzales for Tuesday, March 12, 2024",
    )
    rows = [
        _seat("Anna Hernandez", "Health and Human Services", "member until 2024-03-13"),
        _seat("Sally Ann Gonzales", "Health and Human Services", "member"),
        _seat("Anna Hernandez", "Health and Human Services", "member until 2024-04-30"),  # not that day
        _seat("Anna Hernandez", "Government", "member until 2024-03-13"),  # not that committee
        _seat("Anna Hernandez", "Health & Human Services", "member until 2024-03-13", chamber="house"),
    ]
    assert drop_stand_ins(rows, ins) == 1
    assert [(r["committee"], r["role"]) for r in rows if r["name"] == "Anna Hernandez"] == [
        ("Health and Human Services", "member until 2024-04-30"),
        ("Government", "member until 2024-03-13"),
        ("Health & Human Services", "member until 2024-03-13"),
    ]


def test_an_undated_seat_stays():
    ins = _one(
        "2024-01-22",
        "Senator Kerr was temporarily appointed to the Committee on Finance and Commerce for today, January 22, 2024",
    )
    rows = [_seat("Sine Kerr", "Finance and Commerce", "member")]
    assert drop_stand_ins(rows, ins) == 0 and len(rows) == 1


def test_a_seat_ended_before_the_session_is_dropped():
    from azlex_tools.people.committees import drop_ended_before

    # 2022 (convened 2022-01-10): Senator Navarrete's seat, from a member page still printing it after his 2021 resignation
    rows = [
        _seat("Tony Navarrete", "Health and Human Services", "member until 2021-08-10"),
        _seat("Rebecca Rios", "Senate Ethics", "member until 2022-01-09"),
        _seat("Cory McGarr", "Judiciary", "member until 2022-01-10", chamber="house"),  # the first day: stays
        _seat("Sine Kerr", "Appropriations", "member"),
    ]
    assert drop_ended_before(rows, "2022-01-10") == 2
    assert [r["name"] for r in rows] == ["Cory McGarr", "Sine Kerr"]


def test_the_replaced_senator_is_read():
    [r] = _one(
        "2022-01-25",
        "The President announced that Senator Gray was appointed to the Committee on Finance to temporarily replace "
        "Senator Mesnard",
    )
    assert (r["name"], r["replaced"]) == ("Gray", "Mesnard")
    rows = _one(
        "2022-01-18",
        "The President announced the following appointments to temporarily replace Senator Mendez until January 28, "
        "2022: Senator Gonzales to the Committee on Government, Senator Steele to the Committee on Finance",
    )
    assert [(r["name"], r["replaced"]) for r in rows] == [("Gonzales", "Mendez"), ("Steele", "Mendez")]


def test_a_seat_restored_after_a_stand_in_is_held_from_the_start():
    from azlex_tools.people.committees import undate_restored

    # 2022: Gray stood in for Mesnard on Finance January 25; "Senator Mesnard was appointed to the Committee on
    # Finance to replace Senator Gray" (January 31) restored his seat, and the index's note "(appointed January 31,
    # 2022)" read as a seat from that day
    ins = _one(
        "2022-01-25",
        "Senator Gray was appointed to the Committee on Finance to temporarily replace Senator Mesnard",
    )
    rows = [
        _seat("J.D. Mesnard", "Finance", "member from 2022-01-31"),
        _seat("J.D. Mesnard", "Finance", "chair from 2022-01-31"),  # a chair's date stays
        _seat("J.D. Mesnard", "Government", "member from 2022-03-01"),  # no stand-in on Government
        _seat("Rick Gray", "Finance", "member from 2022-01-31"),  # the stand-in, not the one replaced
    ]
    assert undate_restored(rows, ins) == 1
    assert [r["role"] for r in rows] == ["member", "chair from 2022-01-31", "member from 2022-03-01", "member from 2022-01-31"]


def test_a_dropped_carried_seat_dates_the_1st_sessions_seat():
    from azlex_tools.people.committees import drop_ended_before

    earlier = [
        _seat("Jamescita Peshlakai", "Commerce", "member"),
        _seat("Tony Navarrete", "Commerce", "member until 2021-08-10"),  # dated already: kept as it is
        _seat("Rick Gray", "Appropriations", "member from 2021-05-24"),
    ]
    rows = [
        _seat("Rick Gray", "Appropriations", "member until 2022-01-05"),
        _seat("Jamescita Peshlakai", "Commerce", "member until 2021-12-22"),
        _seat("Tony Navarrete", "Commerce", "member until 2021-08-10"),
    ]
    assert drop_ended_before(rows, "2022-01-10", earlier) == 3 and rows == []
    assert [r["role"] for r in earlier] == [
        "member until 2021-12-22",
        "member until 2021-08-10",
        "member from 2021-05-24 until 2022-01-05",
    ]
