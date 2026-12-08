def test_an_officers_line_ends_its_clause_and_a_title_without_its_comma():
    from azlex_tools.journals import journal_committees as J

    text = "APPROPRIATIONS\nCobb, Chair; Kavanagh, Vice Chair\nEspinoza, Fernandez\nRULES\nLivingston Chair; Leach, Vice Chair\nBowers"
    got = [(r["committee"], r["role"], r["name"]) for r in J.parse(text)]
    assert got == [
        ("Appropriations", "chair", "Cobb"),
        ("Appropriations", "vice chair", "Kavanagh"),
        ("Appropriations", "member", "Espinoza"),  # not "Vice Chair Espinoza" (House, 2019)
        ("Appropriations", "member", "Fernandez"),
        ("Rules", "chair", "Livingston"),  # "Livingston Chair" (House, 2018)
        ("Rules", "vice chair", "Leach"),
        ("Rules", "member", "Bowers"),
    ]


def test_a_surname_matches_the_members_surname_not_a_given_name():
    from azlex_tools.journals.journal_committees import full_names

    members = ["ALLEN, John", "JOHN, Drew", "HERNANDEZ, Alma", "HERNANDEZ, Daniel"]
    rows = [{"committee": "x", "role": "member", "name": n} for n in ("John", "Allen", "A. Hernandez")]
    assert [r["name"] for r in full_names(rows, members)] == ["JOHN, Drew", "ALLEN, John", "HERNANDEZ, Alma"]


def test_a_joint_committees_chairman_of_a_year():
    from azlex_tools.journals import journal_committees as J

    text = "JOINT LEGISLATIVE AUDIT COMMITTEE\nSenator Ron Gould, Chairman 2011; Senator Andy Biggs, Vice-chairman 2011"
    assert [(r["role"], r["name"]) for r in J.parse(text)] == [
        ("chair", "Senator Ron Gould"),
        ("vice chair", "Senator Andy Biggs"),
    ]


_HOUSE_2018 = """DUNN, TIMOTHY M.  (R) District 13 (appointed to office 2/13/2018 to fill 
vacancy) 
 
Member of Committees on Energy, Environment and Natural 
Resources; Land, Agriculture and Rural Affairs; Transportation and 
Infrastructure (appointed to committees 2/19/18) 
personal privilege 
introduced Eileen Dunn, 2/13 
460 INDEX TO HOUSE JOURNAL 
SHOOTER, DON  (R) District 13 (Expelled 2/1/2018 by HR 2003) 
 
Member of Committees on Appropriations, Chair; Education 
(removed upon expulsion 2/1/18)) 
 
Bills, memorials and resolutions introduced: 
ALLEN, JOHN M.  (R) District 15 
 
Member of Committees on Banking and Insurance, Chair (appointed 
Chair 2/19/18); Appropriations; (temporarily appointed 4/30/18 thru 
5/4/2018); Education; temporarily appointed for the day of 2/5/2018; Rules 
 
Adult Offender Supervision; Joint Legislative Audit Committee, 
"""


def test_the_house_index_dates_a_members_seats_from_appointment_and_to_expulsion():
    from azlex_tools.journals.journal_committees import house_index_seats

    seats = {(r["name"], r["committee"]): r["role"] for r in house_index_seats(_HOUSE_2018, 2018)}
    assert seats[("Timothy M. Dunn", "Energy, Environment and Natural Resources")] == "member from 2018-02-19"
    assert seats[("Timothy M. Dunn", "Transportation and Infrastructure")] == "member from 2018-02-19"
    assert seats[("Don Shooter", "Appropriations")] == "chair until 2018-02-01"
    assert seats[("Don Shooter", "Education")] == "member until 2018-02-01"
    assert seats[("John M. Allen", "Banking and Insurance")] == "chair from 2018-02-19"
    assert seats[("John M. Allen", "Rules")] == "member"
    # a stand-in's note is no seat, and the other committees after the blank line are not standing seats
    assert not any("temporar" in c.lower() or "Joint" in c for _, c in seats)
    assert len([n for n, _ in seats if n == "John M. Allen"]) == 4


def test_the_house_index_names_the_ethics_committees_members():
    from azlex_tools.journals.journal_committees import house_index_seats

    text = _HOUSE_2018.replace("Adult Offender Supervision;", "Adult Offender Supervision; House Ethics Committee, Chair;")
    seats = {(r["name"], r["committee"]): r["role"] for r in house_index_seats(text, 2018)}
    assert seats[("John M. Allen", "House Ethics Committee")] == "chair"
    assert ("Timothy M. Dunn", "House Ethics Committee") not in seats


def test_a_temporary_assignments_removal_does_not_end_the_members_other_seats():
    from azlex_tools.journals.journal_committees import house_index_seats

    text = """DeGrazia, DOMINGO  (D) District 10 
 
Member of Committees on Judiciary; Land, Agriculture & Rural Affairs; 
Rules; (temporarily assigned to Land, Agriculture & Rural Affairs 2/1/21 and 
removed 2/15/21); (temporarily replaced Longdon for meeting on Military Affairs & Public Safety 2/19/21) 
 
House Ethics Committee
"""
    seats = {r["committee"]: r["role"] for r in house_index_seats(text, 2021)}
    assert seats == {
        "Judiciary": "member",
        "Land, Agriculture & Rural Affairs": "member",
        "Rules": "member",
        "House Ethics Committee": "member",
    }


def test_a_predecessors_resignation_is_not_the_appointees_and_an_appointment_dates_every_seat():
    from azlex_tools.journals.journal_committees import house_index_seats

    text = """Blackwater-Nygren, JASMINE  (D) District 7 (appointed to replace 
Member Teller who resigned 1/29 to fill appointment in President Biden's 
administration. Sworn in on 2/10/21 and assigned to committees 2/15/21) 
 
Member of Committees on Land, Agriculture & Rural Affairs; 
Transportation 
House Land, Agriculture & Rural Affairs  
Bills, memorials and resolutions introduced: 
HODGE, JEVIN D. (D) District 8 
Member of Committees on Education; Government; Transportation & 
Infrastructure (Appointed 1/31/24 to fill the vacancy in Legislative District 8 
from the resignation of Member Athena Salman) (Resigned 3/19/24) 
 
Bills, memorials and resolutions introduced: 
"""
    seats = {(r["name"], r["committee"]): r["role"] for r in house_index_seats(text, 2021)}
    assert seats[("Jasmine Blackwater-Nygren", "Land, Agriculture & Rural Affairs")] == "member from 2021-02-15"
    seats = {(r["name"], r["committee"]): r["role"] for r in house_index_seats(text, 2024)}
    assert seats[("Jevin D. Hodge", "Education")] == "member from 2024-01-31 until 2024-03-19"
    assert seats[("Jevin D. Hodge", "Transportation & Infrastructure")] == "member from 2024-01-31 until 2024-03-19"
