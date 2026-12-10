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


# A stand-in's seat on any dates, read against the journal's rosters, index and lasting appointments
# (committees.drop_stand_ins with journal_committees.senate_record)


def _record(opening=(), closing=(), appointed=(), ethics_read=True):
    return {"opening": list(opening), "closing": list(closing), "appointed": list(appointed), "ethics_read": ethics_read}


_ETHICS_2021 = [(n, "Senate Ethics") for n in ("Sine Kerr", "Kirsten Engel", "Tyler Pace", "Warren Petersen", "Victoria Steele")]


def test_ethics_stand_ins_are_no_seats():
    from azlex_tools.people.committees import drop_ended_before

    # 2021 Senate journal, pp. 100 and 424; the opening Ethics list, p. 20; the index prints each as "Senate Ethics
    # Committee (temporarily appointed ...)"
    ins = stand_ins(
        [
            (
                "2021-02-02",
                "The President announced that Senator Leach was appointed to the Committee on Ethics to temporarily "
                "replace Senator Petersen",
            ),
            (
                "2021-05-11",
                "The President appointed Senator Rios to temporarily replace Senator Steele to the Committee on Ethics",
            ),
        ]
    )
    assert [(s["name"], s["committee"].split()[0]) for s in ins] == [("Leach", "ethics"), ("Rios", "ethics")]
    rows = [
        _seat("Rebecca Rios", "Senate Ethics", "member"),
        _seat("Vince Leach", "Senate Ethics", "member"),
        _seat("Sine Kerr", "Senate Ethics", "member"),
        _seat("Vince Leach", "Appropriations", "vice chair"),
    ]
    record = _record(opening=_ETHICS_2021 + [("Vince Leach", "Appropriations")], closing=_ETHICS_2021)
    assert drop_stand_ins(rows, ins, record) == 2
    assert [(r["name"], r["committee"]) for r in rows] == [("Sine Kerr", "Senate Ethics"), ("Vince Leach", "Appropriations")]
    # the 2022 member pages' "member until 2022-01-09" ends before 2022 convened, and finds no 2021 seat to date
    later = [_seat("Rebecca Rios", "Senate Ethics", "member until 2022-01-09")]
    assert drop_ended_before(later, "2022-01-10", rows) == 1
    assert [r["role"] for r in rows] == ["member", "vice chair"]


def test_without_the_record_an_undated_ethics_stand_in_stays():
    ins = stand_ins(
        [("2021-05-11", "The President appointed Senator Rios to temporarily replace Senator Steele to the Committee on Ethics")]
    )
    rows = [_seat("Rebecca Rios", "Senate Ethics", "member")]
    assert drop_stand_ins(rows, ins) == 0
    # nor where the index does not list the Ethics Committee at all
    assert drop_stand_ins(rows, ins, _record(opening=_ETHICS_2021, ethics_read=False)) == 0


def test_a_lasting_appointment_after_a_stand_in_stays():
    from azlex_tools.journals.journal_committees import appointments

    # 2022 Senate journal: Senator Gonzales stood in for Senator Mendez on Government from January 18 (p. 38), then
    # took his seat (p. 115)
    sentences = [
        (
            "2022-01-18",
            "The President announced the following appointments to temporarily replace Senator Mendez until January 28, "
            "2022: Senator Gonzales to the Committee on Government, Senator Steele to the Committee on Finance and "
            "Senator Marsh to the Committee on Natural Resources, Energy and Water",
        ),
        (
            "2022-02-10",
            "The President announced the following appointments to replace Senator Mendez: Senator Gonzales to the "
            "Committee on Government, Senator Steele to the Committee on Finance and Senator Marsh to the Committee on "
            "Natural Resources, Energy and Water",
        ),
    ]
    ins, lasting = stand_ins(sentences), appointments(sentences)
    assert [(a["name"], a["committee"].split()[0], a["replaced"]) for a in lasting] == [
        ("Gonzales", "government", "Mendez"),
        ("Steele", "finance", "Mendez"),
        ("Marsh", "natural", "Mendez"),
    ]
    rows = [_seat("Sally Ann Gonzales", "Government", "member")]
    record = _record(opening=[("Juan Mendez", "Government")], closing=[("Juan Mendez", "Government")], appointed=lasting)
    assert drop_stand_ins(rows, ins, record) == 0 and len(rows) == 1


def test_the_index_at_the_close_keeps_a_seat():
    # 2019: "President Fann temporarily appointed Senator Gray to the Committee on Appropriations" (p. 359); the index of
    # senators lists Appropriations among his standing committees
    ins = stand_ins([("2019-05-20", "President Fann temporarily appointed Senator Gray to the Committee on Appropriations")])
    rows = [_seat("Rick Gray", "Appropriations", "member")]
    record = _record(opening=[("David Gowan", "Appropriations")], closing=[("Rick Gray", "Appropriations")])
    assert drop_stand_ins(rows, ins, record) == 0


def test_a_committee_the_journal_does_not_list_is_not_read():
    ins = stand_ins(
        [("2023-06-08", "Senator Wadsack was appointed to the Committee on Water to temporarily replace Senator Shope")]
    )
    rows = [_seat("Justine Wadsack", "Water", "member")]
    assert drop_stand_ins(rows, ins, _record(opening=[("Sine Kerr", "Finance")])) == 0


def test_appointments_pair_each_appointee_with_the_senator_replaced():
    from azlex_tools.journals.journal_committees import appointments

    # 2022 Senate journal, p. 393
    s = "The President appointed Senator Gray to replace Senator Pace and Senator Quezada to replace Senator Stahl Hamilton to the Committee on Ethics"
    assert [(a["name"], a["replaced"]) for a in appointments([("2022-05-23", s)])] == [
        ("Gray", "Pace"),
        ("Quezada", "Stahl Hamilton"),
    ]
    assert (
        appointments(
            [("2022-01-25", "Senator Gray was appointed to the Committee on Finance to temporarily replace Senator Mesnard")]
        )
        == []
    )


def test_committee_key_leaves_the_chamber_off():
    from azlex_tools.journals.journal_committees import committee_key

    assert committee_key("Senate Ethics") == committee_key("Ethics") == "ethics"


def test_the_opening_ethics_list():
    from azlex_tools.journals.journal_committees import senate_ethics_roster

    lines = [
        ("2021-01-11", "Senator Rebecca Rios"),
        ("2021-01-11", "SENATE ETHICS COMMITTEE:"),
        ("2021-01-11", "Senator Sine Kerr, Chairman"),
        ("2021-01-11", "Senator Kirsten Engel"),
        ("2021-01-11", "Senator Tyler Pace"),
        ("2021-01-11", "INTRODUCTION, FIRST READING AND REFERENCE OF BILLS"),
    ]
    assert senate_ethics_roster(lines) == ["Sine Kerr", "Kirsten Engel", "Tyler Pace"]


def test_the_index_marks_a_temporary_ethics_appointment():
    from azlex_tools.journals.journal_committees import index_ethics

    text = (
        "KERR, SINE (R) District 13\nCommittee Appointments\nStatutory Committees: Senate Ethics Committee, Chairman; "
        "Joint Committee on Capital Review\nPersonal Privilege: Read proclamation\n"
        "LEACH, VINCE (R) District 11\nCommittee Appointments\nStatutory Committees: Joint Committee on Capital Review; "
        "Senate Ethics Committee (temporarily appointed February 2, 2021)\nApproval granted by the President\n"
        "PACE, TYLER (R) District 25\nStatutory Committees: Legislative Council\n"
    )
    assert index_ethics(text) == {"Sine Kerr": True, "Vince Leach": False}


def _mesnard_2022():
    from azlex_tools.journals.journal_committees import appointments

    # 2022 Senate journal, pp. 47, 52, 81 and 198
    sentences = [
        (
            "2022-01-24",
            "The President announced that Senator Rogers was appointed to the Committee on Government to temporarily replace Senator Mesnard",
        ),
        (
            "2022-01-25",
            "The President announced that Senator Gray was appointed to the Committee on Finance to temporarily replace Senator Mesnard",
        ),
        (
            "2022-01-31",
            "The President announced that Senator Mesnard was appointed to the Committee on Finance to replace Senator Gray",
        ),
        ("2022-03-01", "The President appointed Senator Mesnard to the Committee on Government to replace Senator Petersen"),
    ]
    return stand_ins(sentences), appointments(sentences)


def test_the_opening_roster_undates_a_restored_seat():
    from azlex_tools.people.committees import undate_restored

    ins, lasting = _mesnard_2022()
    rows = [
        _seat("J.D. Mesnard", "Finance", "member from 2022-01-31"),
        _seat("J.D. Mesnard", "Government", "member from 2022-03-01"),
    ]
    record = _record(opening=[("J.D. Mesnard", "Finance"), ("J.D. Mesnard", "Government")], appointed=lasting)
    assert undate_restored(rows, ins, record) == 2
    assert [r["role"] for r in rows] == ["member", "member"]


def test_off_the_roster_only_an_appointment_replacing_the_stand_in_undates():
    from azlex_tools.people.committees import undate_restored

    ins, lasting = _mesnard_2022()
    rows = [
        _seat("J.D. Mesnard", "Finance", "member from 2022-01-31"),
        _seat("J.D. Mesnard", "Government", "member from 2022-03-01"),
    ]
    # as if the roster had not listed him: Finance's appointment replaces his stand-in, Government's replaces Senator Petersen
    assert undate_restored(rows, ins, _record(appointed=lasting)) == 1
    assert [r["role"] for r in rows] == ["member", "member from 2022-03-01"]


def test_a_surname_two_senators_share_is_not_matched_alone():
    """Senators David and Eddie Farnsworth sat together in 2019-2020: "Senator Farnsworth" in a stand-in sentence (here
    one in the journal's form) could be either, so neither's seat is dropped by surname."""
    from azlex_tools.people.committees import _shared_surnames

    ins = stand_ins(
        [
            (
                "2019-03-12",
                "The President appointed Senator Farnsworth to temporarily replace Senator Bowie to the Committee on Judiciary",
            )
        ]
    )
    record = _record(opening=[("Andrea Dalessandro", "Judiciary")], closing=[("Andrea Dalessandro", "Judiciary")])
    both = [_seat("David C. Farnsworth", "Judiciary", "member"), _seat("Eddie Farnsworth", "Government", "member")]
    assert drop_stand_ins(both, ins, record) == 0
    # the other is known from the session's roster though he holds no seat here
    one = [_seat("David C. Farnsworth", "Judiciary", "member")]
    assert drop_stand_ins(one, ins, record, ["FARNSWORTH, David C", "FARNSWORTH, Eddie"]) == 0
    # with one Farnsworth in the session the rule applies
    assert drop_stand_ins(one, ins, record, ["FARNSWORTH, David C"]) == 1
    # one senator's two spellings are one senator; a surname with no given name tells no one apart
    assert _shared_surnames(["FARNSWORTH, Eddie", "Eddie Farnsworth", "Harper", "Jack W. Harper"]) == set()
    assert _shared_surnames(["Gray, Linda", "Gray, Chuck"]) == {"gray"}


def test_a_dated_seat_is_not_dropped_for_a_stand_in_named_by_a_surname_two_senators_share():
    # 2019-2020: "Senator Farnsworth" stands in on Judiciary; with David and Eddie Farnsworth both seated, the one-word
    # name says neither, so David's dated seat stays; his full name, or one Farnsworth in the session, drops it
    ins = _one(
        "2020-02-11",
        "The President appointed Senator Farnsworth to temporarily replace Senator Bowie to the Committee on Judiciary",
    )
    seat = lambda: [_seat("David C. Farnsworth", "Judiciary", "member until 2020-02-12")]
    senators = ["David C. Farnsworth", "Eddie Farnsworth"]
    rows = seat()
    assert drop_stand_ins(rows, ins, senators=senators) == 0 and len(rows) == 1
    assert drop_stand_ins(seat(), ins) == 1
    named = [{**s, "name": "David Farnsworth"} for s in ins]
    assert drop_stand_ins(seat(), named, senators=senators) == 1
