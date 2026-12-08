import re
from typing import cast

import pytest

from azlex_tools.people import rosters as ro


def _line(line: str) -> dict:
    """``ro.parse_line``, which must read the line as a member."""
    r = ro.parse_line(line)
    assert r is not None, line
    return r


@pytest.mark.parametrize(
    "line, want",
    [
        # Laws 2009, House: name, party, a leader read as letters, home, district
        (
            "Ableser, Eddie (D).c.cocovrriiiiierriieeeeecerrnenneennenenerees TEMPE wiiiiiiiiniieriieennresereneseensessecenennisenenneennens 17",
            ("Ableser, Eddie", "D", 17, "TEMPE"),
        ),
        ("Ash, Cecil PL (R) curios MESA teeters 1 8 :", ("Ash, Cecil PL", "R", 18, "MESA")),
        ("Boone, Tom (RR)... PEOFIA eee 4", ("Boone, Tom", "R", 4, "PEOFIA")),
        # 2013 on, a table row: district, counties, name, party, home
        ("1 Maricopa, Karen Fann R Prescott", ("Karen Fann", "R", 1, "Prescott")),
    ],
)
def test_a_roster_line_gives_name_party_district_and_home(line, want):
    r = _line(line)
    assert (r["name"], r["party"], r["district"], r["home"]) == want


@pytest.mark.parametrize(
    "line, want",
    [
        ("8 oi, Frank Pratt R Casa Grande", "8 Frank Pratt R Casa Grande"),
        ("11 Fina, Adam Kwasman R Oro Valley", "11 Pinal, Adam Kwasman R Oro Valley"),
        ("5 LaPaz, : :", "5 La Paz, : :"),
        ("Sraham, *Carlyle W. Begay D Ganado", "Graham, *Carlyle W. Begay D Ganado"),
        ("23 PENA, Michele R Yuma", "23 PENA, Michele R Yuma"),  # a surname in capitals, not a misread Pima
        ("Maria Syms R Paradise Valley", "Maria Syms R Paradise Valley"),
    ],
)
def test_misread_counties_at_the_start_of_a_table_line_are_put_right(line, want):
    assert ro._fix_counties(line) == want


def test_a_table_page_gives_both_members_of_each_district_with_notes():
    """Laws 2017, the House table, abridged (district 3 left out, so 4 follows 2): the second member of a district has no district number, a
    member's counties run on below, and a resignation and an appointment are noted under the member."""
    text = "\n".join(
        [
            "MEMBERS OF THE HOUSE OF REPRESENTATIVES",
            "District County Member Party Home City",
            "| Maricopa, Noel Campbell R Prescott",
            "Yavapai David Stringer R Prescott",
            "2 Pima Rosanna Gabaldén D Green Valley",
            "Santa Cruz Daniel Hernandez D Tucson",
            "4 Maricopa, Charlene Fernandez D Yuma",
            "Pima, Jesus Rubalcava D Yuma",
            "(resigned July 28,2017)",
            "Gerae Peten** D Goodyear",
            "(appointed August 16,",
            "Pinal,",
            "Yuma",
            "5 La Paz, : :",
            "Mohave Regina Cobb R Kingman",
            "25 Maricopa Michael Carbone R Buckeye",  # 6 read as 25, put back in turn by the next row's 7
            "7 Apache, Wenona Benally D Window Rock",
            'Timothy "Tim" Dunn R Yuma',
        ]
    )
    got = [(m["name"], m["district"], m.get("note")) for m in ro.parse_pages([(7, text)])]
    assert got == [
        ("Noel Campbell", 1, None),
        ("David Stringer", 1, None),
        ("Rosanna Gabaldén", 2, None),
        ("Daniel Hernandez", 2, None),
        ("Charlene Fernandez", 4, None),
        ("Jesus Rubalcava", 4, "resigned July 28,2017"),
        ("Gerae Peten", 4, "appointed August 16"),
        ("Regina Cobb", 5, None),
        ("Michael Carbone", 6, None),
        ("Wenona Benally", 7, None),
        ('Timothy "Tim" Dunn', 7, None),
    ]
    by = {m["name"]: m for m in ro.parse_pages([(7, text)])}
    assert by["Charlene Fernandez"]["counties"] == ["Maricopa", "Pima", "Pinal", "Yuma"]
    assert by["Rosanna Gabaldén"]["counties"] == ["Pima", "Santa Cruz"]


def test_an_initial_read_as_a_bracket_is_no_party():
    """Laws 2022's Senate table: "17 MESNARD, |]. D R Chandler" is J. D. Mesnard, Republican."""
    got = _line("17 MESNARD, |]. D R Chandler")
    assert (got["name"], got["party"], got["district"], got["home"]) == ("MESNARD, J. D", "R", 17, "Chandler")


def test_a_district_s_second_member_with_a_speck_an_accent_or_a_colon():
    """Laws 2015's House table: "P Karen Fann" (a speck read as P), "Rosanna Gabaldén" (no district, an accent the
    pattern did not allow), "Paul Boyer R : Phoenix"; Laws 2017: "César Chavez"."""
    text = "\n".join(
        [
            "MEMBERS OF THE HOUSE OF REPRESENTATIVES",
            "1 Maricopa, Noel Campbell R Prescott",
            "P Karen Fann R Prescott",
            "2 Yuma, Cruz John Ackerley R Sahuarita",
            "Rosanna Gabaldén D Green Valley",
            "20 Maricopa Paul Boyer R : Phoenix",
            "Anthony Kem R Glendale",
            "21 Maricopa Richard C. Andrade D Glendale",
            "César Chavez D Phoenix",
        ]
    )
    got = [(m["name"], m["district"], m["home"]) for m in ro.parse_pages([(8, text)])]
    assert got == [
        ("Noel Campbell", 1, "Prescott"),
        ("Karen Fann", 1, "Prescott"),
        ("Cruz John Ackerley", 2, "Sahuarita"),
        ("Rosanna Gabaldén", 2, "Green Valley"),
        ("Paul Boyer", 20, "Phoenix"),
        ("Anthony Kem", 20, "Glendale"),
        ("Richard C. Andrade", 21, "Glendale"),
        ("César Chavez", 21, "Phoenix"),
    ]


@pytest.mark.parametrize(
    "reads, shapes, want",
    [
        ([[[100, "11"]], [[100, "1"]], [[100, "1"]]], "11", 11),  # Laws 2009, Leff: the bare 1s dropped
        ([[[100, "1"]], [[100, "1"]], []], "11", 11),  # Meyer: every reading "1", two strokes
        ([[], [], []], "1", 1),  # Tobin: not read at all
        ([[[100, "9"]], [[100, "29"]], []], "?", 9),  # Burns: a tie goes to the first reading
        ([[[100, "2"]], [], []], "?1", 21),
        ([[[100, "25"]], [[100, "25"]], [[100, "23"]]], "??", 25),
        ([[[140, "25"]], [], []], "??", None),  # the next line's number is not this line's
        ([[[100, "9"]], [[100, "29"]], [[100, "29"]]], "?", 9),  # Laws 2011, Murphy: a leader's dot read as 2
    ],
)
def test_the_district_column_is_voted_and_its_1s_counted(reads, shapes, want):
    assert ro._vote({"reads": reads, "cells": [[100, shapes]]}, 82, 118) == want


def test_the_members_file_round_trips(tmp_path):
    session = tmp_path / "2017" / "53rd-legislature-1st-regular-session"
    session.mkdir(parents=True)
    members = [
        {
            "chamber": "senate",
            "name": "Karen Fann",
            "party": "R",
            "district": 1,
            "counties": ["Maricopa", "Yavapai"],
            "home": "Prescott",
            "page": 10,
        },
        {
            "chamber": "house",
            "name": "Jesus Rubalcava",
            "party": "D",
            "district": 4,
            "counties": ["Pima", "Pima"],
            "home": "Yuma",
            "page": 7,
            "note": "resigned July 28, 2017",
        },
    ]
    path = session / ro.OUT_NAME
    members[0]["role"] = "Majority Leader"
    path.write_text(
        ro.render_session(
            session,
            members,
            ["21034 p7", "21034 p10"],
            [{"chamber": "house", "role": "Chief Clerk", "name": "JIM DRAKE", "page": 7}],
        )
    )
    assert [(o["role"], o["name"]) for o in ro.load_officers(path)] == [("Chief Clerk", "JIM DRAKE")]
    assert ro.load_session(path)[0]["role"] == "Majority Leader"
    got = ro.load_session(path)
    assert [(m["chamber"], m["name"], m["district"], m["counties"], m["note"]) for m in got] == [
        ("senate", "Karen Fann", 1, ["Maricopa", "Yavapai"], None),
        ("house", "Jesus Rubalcava", 4, ["Pima"], "resigned July 28, 2017"),
    ]


@pytest.mark.parametrize(
    "line, want",
    [
        ("Majority Leader... acer ANDY BIGGS", ("Majority Leader", "ANDY BIGGS")),  # Laws 2012
        ("President ....o.ooveciieeicce (elected January 9, 2012) ........ STEVE PIERCE", ("President", "STEVE PIERCE")),
        ("PIESIAENT .......oooiii siesta eensin sense eneeeeeen WaTTED Petersen", ("President", "WaTTED Petersen")),  # 2024
        ("SPRAKEY ..c.cvcsivrmimmmsesmirs meets isa TT SSR etwas Ben TOME", ("Speaker", "Ben TOME")),
        (
            "Speaker Pro TemMpOre..........oo..cooiiiieviiiiciinesriieinien. Travis W. Grantham",
            ("Speaker Pro Tempore", "Travis W. Grantham"),
        ),
        ("JAVAN D. MESNARD Speaker of the House", ("Speaker", "JAVAN D. MESNARD")),  # 2017, name first
        ("BOB ROBLES Sergeantat Arms", ("Sergeant at Arms", "BOB ROBLES")),
        ("Karen Fann R Prescott", None),
        ("Ableser, Eddie (D)....TEMPE 17", None),
        ("SENATORS PARTY HOME CITY", None),
    ],
)
def test_leadership_lines(line, want):
    assert ro.leadership_line(line) == want


def test_officers_are_given_to_members_or_listed_apart():
    members = [
        {"chamber": "senate", "name": "Landrum Taylor, Leah"},
        {"chamber": "house", "name": "Thomas R. Shope, Jr"},
        {"chamber": "house", "name": "DE LOS SANTOS, Oscar"},
    ]
    leaders = [
        {"chamber": "senate", "role": "Assistant Democratic Leader", "name": "LEAH LANDRUM TAYLOR", "page": 7},
        {"chamber": "house", "role": "Speaker Pro Tempore", "name": "THOMAS R. SHOPE, Jr.", "page": 6},
        {"chamber": "house", "role": "Assistant Democratic Leader", "name": "Los Santos", "page": 5},
        {"chamber": "house", "role": "Chief Clerk", "name": "JIM DRAKE", "page": 7},
        {"chamber": "senate", "role": "Parliamentarian", "name": "VACANT", "page": 6},
    ]
    others = ro.assign_roles(members, leaders)
    assert [m.get("role") for m in members] == [
        "Assistant Democratic Leader",
        "Speaker Pro Tempore",
        "Assistant Democratic Leader",
    ]
    assert [(o["role"], o["name"]) for o in others] == [("Chief Clerk", "JIM DRAKE")]


def _page(lines):
    """Lines as read_page gives them: [top, bottom, text, last word left, last word right]."""
    return {"lines": [[i * 30, i * 30 + 20, text, left, left + 50] for i, (text, left) in enumerate(lines)], "districts": {}}


def test_the_district_lists_of_1967_to_1974():
    """Laws 1967 (name then party, two columns, a member alone on a line placed by its column; the lettered
    subdistricts of Maricopa in one column under their labels) and Laws 1973 (party then name)."""
    p1967 = _page(
        [
            ("DISTRICT NO. 1—MOHAVE & YAVAPAI COUNTIES", 1114),
            ("Senator Representatives", 847),
            ("Boyd Tenney (R) Gladys Gardner (R)", 1140),
            ("Groom Creek Route 640 Schemmer Drive", 1116),
            ("W. D. (Bill) Lyman (R)", 1212),
            ("1713 Far View Lane", 1112),
            ("8-D", 500),
            ("Senator", 500),
            ("David B. Kret (R)", 600),
            ("Representatives", 500),
            ("*Isabel Burgess (R)", 600),
        ]
    )
    p1973 = _page(
        [
            ("DISTRICT NO. 2", 900),
            ("MOHAVE, YAVAPAI, COCONINO, GILA,", 900),
            ("MARICOPA & NAVAJO COUNTIES", 900),
            ("Senator Representatives", 850),
            ("(D) Tony Gabaldon (R) Sam A. McConnell, Jr.", 1200),
            ("(R) John Wettaw", 1150),
        ]
    )
    got = [
        (m["chamber"], m["name"], m["party"], m["district"], m.get("note"))
        for m in ro.parse_district_pages([(21, p1967), (25, p1973)])
    ]
    assert got == [
        ("senate", "Boyd Tenney", "R", 1, None),
        ("house", "Gladys Gardner", "R", 1, None),
        ("house", "W. D. (Bill) Lyman", "R", 1, None),
        ("senate", "David B. Kret", "R", 8, "subdistrict 8-D"),
        ("house", "Isabel Burgess", "R", 8, "subdistrict 8-D"),
        ("senate", "Tony Gabaldon", "D", 2, None),
        ("house", "Sam A. McConnell, Jr", "R", 2, None),
        ("house", "John Wettaw", "R", 2, None),
    ]


def test_house_members_under_county_headings_1931_to_1966():
    """The House listed by county, each member with a place in the county's list that is no district (1939)."""
    page = "\n".join(
        [
            "MEMBERS OF THE HOUSE",
            "DISTRICT NAME AND PARTY POST OFFICE",
            "APACHE COUNTY",
            "1 G. Oscar Hamblin (D) _____________Alpine",
            "COCONINO COUNTY :",
            "1 Clyde M. Stauffer (D) ___.______Flagstaft",
            "1.17 Conner Johnson (D) _____ Phoenix",
        ]
    )
    got = [(m["name"], m["counties"], m["district"]) for m in ro.parse_pages([(5, page)])]
    assert got == [
        ("G. Oscar Hamblin", ["Apache"], None),
        ("Clyde M. Stauffer", ["Coconino"], None),
        ("Conner Johnson", ["Coconino"], None),
    ]


def test_county_before_the_whole_name_1923_to_1931():
    assert _line("Apache, Fred T. Colter (D) ...... St. Johns")["counties"] == ["Apache"]
    assert _line("Apache, Fred T. Colter (D) ...... St. Johns")["name"] == "Fred T. Colter"
    assert _line("Graham, Lisa (R) ...... Phoenix ...... 26")["name"] == "Graham, Lisa"  # a surname


def test_a_session_without_districts_takes_them_from_its_sibling():
    """2014: dot leaders read as words around the name, and no district read; 2013 knows the districts."""
    sib = [
        {"chamber": "senate", "name": n, "district": d, "counties": c}
        for n, d, c in [
            ("Steve Pierce", 1, ["Yavapai"]),
            ("Linda Lopez", 2, ["Pima"]),
            ("Carlyle W. Begay", 7, ["Apache"]),
            ("Barbara McGuire", 8, ["Pinal"]),
        ]
    ]
    got = [
        {"chamber": "senate", "name": n, "district": None, "counties": []}
        for n in [
            "licen Steve Pierce conic",
            "2c Linda Lopez.",
            "Andrea Dalessandro*",
            "3... Olivia Cajero Bedford",
            "Lynne Pancrazi",
            "Svrininen Kelli Ward",
            "6.cevveceeenne. Chester Crandell",
            "Carlyle Begay",
            "8. Barbara McGuire.eecccceicccn",
        ]
    ]
    assert ro.align_to_sibling(got, sib) == 4
    assert [(m["name"], m["district"]) for m in got] == [
        ("Steve Pierce", 1),
        ("Linda Lopez", 2),
        ("Andrea Dalessandro", 2),
        ("Olivia Cajero Bedford", 3),
        ("Lynne Pancrazi", 4),
        ("Svrininen Kelli Ward", 5),
        ("Chester Crandell", 6),
        ("Carlyle Begay", 7),
        ("Barbara McGuire", 8),
    ]  # a capitalised leader word ("Svrininen") stays where no sibling name matches


def test_a_district_line_with_stray_capitals_still_opens_the_district():
    """2015: "14 Cochise. GH" read with two stray letters, so Gail Griffin was taken for district 13's."""
    page = "\n".join(
        [
            "MEMBERS OF THE SENATE",
            "DISTRICT COUNTY SENATOR PARTY HOME CITY",
            "13 Maricopa. Don Shooter R Yuma",
            "Yavapai.",
            "Yuma",
            "14 Cochise. GH",
            "Graham. Gail Griffin R Hereford",
            "Greenlee.",
            "Pima",
        ]
    )
    got = [(m["name"], m["district"], m["counties"]) for m in ro.parse_pages([(11, page)])]
    assert got[-1] == ("Gail Griffin", 14, ["Cochise", "Graham", "Greenlee", "Pima"])


def test_the_pages_own_reading_fills_a_short_chamber_and_an_overfull_district():
    """Laws 2007: the block re-read loses "Allen, Carolyn S." (her party mark garbled) and reads "11" down the column;
    the page's own OCR has her, with the districts."""
    block = ro.parse_pages(
        [
            (
                7,
                "MEMBERS OF THE SENATE\nAboud, Paula (D)....Tucson....28\nBee, Timothy S. (R)....Tucson....11\n"
                "Blendu, Robert (R)....Litchfield Park....11\n",
            )
        ],
        [],
    )
    plain = ro.parse_pages(
        [
            (
                7,
                "MEMBERS OF THE SENATE\nAboud, Paula (D)....Tucson....28\nAllen, Carolyn S. (R)....Phoenix....8\n"
                "Bee, Timothy S. (R)....Tucson....30\nBlendu, Robert (R)....Litchfield Park....12\n",
            )
        ],
        [],
    )
    ro.merge_page_reading(block, plain, 2007)
    assert [(m["name"], m["district"]) for m in block] == [
        ("Aboud, Paula", 28),
        ("Allen, Carolyn S", 8),
        ("Bee, Timothy S", 30),
        ("Blendu, Robert", 12),
    ]
    before = ro.parse_pages([(7, "MEMBERS OF THE SENATE\nBee, Timothy S. (R)....Tucson....11\n")], [])
    ro.merge_page_reading(before, plain, 1965)  # before 1967 the seats are not thirty districts'
    assert len(before) == 1


def test_the_legislature_a_roster_heading_names():
    from azlex_tools.people.rosters import heading_legislature

    assert heading_legislature("MEMBERS OF THE SENATE\nTWENTIETH LEGISLATURE OF ARIZONA\n1951") == 20
    assert heading_legislature("OFFICERS AND MEMBERS OF THE THIRTY-SEVENTH LEGISLATURE\nSenators") == 37
    assert heading_legislature("MEMBERS OF THE HOUSE\nNineteenth Legislature") == 19
    assert heading_legislature("MEMBERS OF THE SENATE\nCounty Name and Party Address") is None


def test_a_combined_volumes_second_run_reads_the_first_runs_pages(tmp_path):
    from azlex_tools import frontmatter
    from azlex_tools.people.rosters import roster_pages

    first = tmp_path / "1950" / "19th-legislature-special" / "session-laws"
    (first / "pages").mkdir(parents=True)
    (first / "pages" / "p0016.md").write_text(
        frontmatter.dump({"node_id": "252932", "page": 16}) + "MEMBERS OF THE SENATE\nTWENTIETH LEGISLATURE OF ARIZONA 1951\n"
    )
    (first / "pages" / "p0021.md").write_text(frontmatter.dump({"node_id": "252932", "page": 21}) + "AUTHENTICATION\n")
    second = tmp_path / "1951" / "20th-legislature-1st-regular-session" / "session-laws"
    second.mkdir(parents=True)
    (second / "README.md").write_text(
        frontmatter.dump({"pages_dir": "../../../1950/19th-legislature-special/session-laws/pages"})
    )
    assert roster_pages(second, legislature=20) == [("252932", 16)]
    assert roster_pages(first, legislature=19) == []  # the later Legislature's roster is not the 19th's


def test_a_county_printed_before_its_senators_name_is_the_county():
    text = (
        "SENATE\n"
        "Apache Milford Hall (D) ....... Eagar\n"  # 1953-1966: beside the county's first senator only
        "Walter Pulsipher (D) ..... St Johns\n"
        "| . Cochise—Ralph Cowan (D) ..... McNeal\n"  # the OCR's marks before the county (1948)
        "Graham, Lisa (R) ....... Phoenix 25\n"  # a surname, not a county
    )
    assert [(r["name"], r["counties"]) for r in ro.parse_pages([(9, text)])] == [
        ("Milford Hall", ["Apache"]),
        ("Walter Pulsipher", ["Apache"]),
        ("Ralph Cowan", ["Cochise"]),
        ("Graham, Lisa", []),
    ]


def test_a_county_alone_in_capitals_heads_its_members_and_their_list_numbers_go():
    page = (
        "HOUSE OF REPRESENTATIVES\nMEMBERS OF THE HOUSE\nAPACHE\n1 Don R. Patterson (D) .......... St. Johns\n"
        "PIMA\n5 D.M.Penny (D) .............. Tucson\n"
    )
    got = [(m["name"], m["counties"]) for m in ro.parse_pages([(6, page)])]
    assert got == [("Don R. Patterson", ["Apache"]), ("D.M.Penny", ["Pima"])]


def test_a_senate_county_beside_a_name_with_a_suffix_or_read_apart():
    page = (
        "MEMBERS OF THE SENATE\nMaricopa Joe Haldiman, Jr. (D) ...... Phoenix\n*Walter J. Thalheimer (D) ...... Phoenix\n"
        "Santa, Cruz Neilson Brown (D) ...... Nogales\nC B. (Bert) Smith (D) ...... Nogales\n"
    )
    got = [(m["name"], m["counties"]) for m in ro.parse_pages([(7, page)])]
    assert [c for _, c in got] == [["Maricopa"], ["Maricopa"], ["Santa Cruz"], ["Santa Cruz"]]
    assert got[0][0].startswith("Joe Haldiman") and got[2][0] == "Neilson Brown"


def test_a_district_headings_counties_wrapped_over_two_lines():
    """1973 Session Laws p. 25: "DISTRICT NO. 2 / MOHAVE, YAVAPAI, COCONINO, GILA, / MARICOPA & NAVAJO COUNTIES" and
    "DISTRICT NO. 4 / APACHE, NAVAJO, GREENLEE, GRAHAM, / GILA & PINAL COUNTIES": every county of the heading, not
    only the line with COUNTIES; a heading on one line (district 3) as before."""
    page = _page(
        [
            ("DISTRICT NO. 2", 700),
            ("MOHAVE, YAVAPAI, COCONINO, GILA,", 900),
            ("MARICOPA & NAVAJO COUNTIES", 880),
            ("Senator Representatives", 847),
            ("(D) Tony Gabaldon (R) Sam A. McConnell, Jr.", 1140),
            ("DISTRICT NO. 3", 700),
            ("NAVAJO, APACHE & COCONINO COUNTIES", 900),
            ("Senator Representatives", 847),
            ("(R) Bill Jones (D) Jack A. Brown", 1140),
            ("DISTRICT NO. 4", 700),
            ("APACHE, NAVAJO, GREENLEE, GRAHAM,", 900),
            ("GILA & PINAL COUNTIES", 880),
            ("Senator Representatives", 847),
            ("(D) A.V. \u201cBill\u201d Hardt (D) E.C. \u201cPolly\u201d Rosenbaum", 1140),
        ]
    )
    got = {(m["district"], ", ".join(m["counties"])) for m in ro.parse_district_pages([(25, page)])}
    assert got == {
        (2, "Coconino, Gila, Maricopa, Mohave, Navajo, Yavapai"),
        (3, "Apache, Coconino, Navajo"),
        (4, "Apache, Gila, Graham, Greenlee, Navajo, Pinal"),
    }


def test_subdistrict_labels_past_m_and_their_misread_letters():
    """Maricopa's subdistricts run to 8-O (1967 Session Laws pp. 24-25: "8-I Senator Chet Goldberg, Jr.", "8-N Senator
    Bob Stump", "8-O Senator Dan Halacy"); the page OCR reads 8-I as "8-1" and 8-O as "8-0", leaves a speck after a
    label ("8-D i", 1967 1st special session p. 10) and reads 7-F as "1-F pl" (1968 4th special session p. 9)."""
    page = _page(
        [
            ("DISTRICT NO. 7 — PIMA COUNTY", 1100),
            ("7-E", 204),
            ("Senator Representatives", 823),
            ("Kenneth C. Cardella (R) Albert C. Williams (R)", 1151),
            ("1-F pl", 1382),
            ("Senator Representatives", 825),
            ("William C. Jacquin (R) W. A. \u201cTony\u201d Buehl (R)", 1179),
            ("DISTRICT NO. 8—MARICOPA COUNTY", 1255),
            ("8-C", 185),
            ("Senator Representatives", 833),
            ("John B. Conlan (R) Sam Flake (R)", 1040),
            ("8-D i", 190),
            ("Senator Representatives", 833),
            ("David B. Kret (R) Frank Kelley (R)", 1040),
            ("8-H", 190),
            ("Senator Representatives", 833),
            ("Orme Lewis, Jr. (R) Jay Stuckey (R)", 1040),
            ("8-1", 190),
            ("Senator Representatives", 833),
            ("Chet Goldberg, Jr. (R) Ruth Peck (R)", 1040),
            (". 8-M", 190),
            ("Senator Representatives", 833),
            ("William T. \u201cBill\u201d Crowley (R) Bess B. Stinson (R)", 1040),
            ("8-N", 190),
            ("Senator Representatives", 833),
            ("Bob Stump (D) Art Coppinger (D)", 1040),
            ("8-0", 190),
            ("Senator Representatives", 833),
            ("Dan Halacy (R) Al Kluender (R)", 1040),
        ]
    )
    got = [(m["chamber"], m["name"].split()[-1], m["district"], m.get("note")) for m in ro.parse_district_pages([(24, page)])]
    assert [(c, n, d, note) for c, n, d, note in got if c == "senate"] == [
        ("senate", "Cardella", 7, "subdistrict 7-E"),
        ("senate", "Jacquin", 7, "subdistrict 7-F"),
        ("senate", "Conlan", 8, "subdistrict 8-C"),
        ("senate", "Kret", 8, "subdistrict 8-D"),
        ("senate", "Jr", 8, "subdistrict 8-H"),
        ("senate", "Jr", 8, "subdistrict 8-I"),
        ("senate", "Crowley", 8, "subdistrict 8-M"),
        ("senate", "Stump", 8, "subdistrict 8-N"),
        ("senate", "Halacy", 8, "subdistrict 8-O"),
    ]
    assert ("house", "Kluender", 8, "subdistrict 8-O") in got and ("house", "Buehl", 7, "subdistrict 7-F") in got


def test_a_district_heading_behind_stray_marks_and_a_subdistrict_label_without_its_number():
    page = _page(
        [
            ("DISTRICT NO. 7 — PIMA COUNTY", 1100),
            ("7-F", 238),
            ("Senator", 500),
            ("William C. Jacquin (R)", 600),
            ("3 DISTRICT NO. 8 — MARICOPA COUNTY", 1255),  # 1968; "Bea DISTRICT", "NO. §" in other years
            ("-A", 303),
            ("Senator", 500),
            ("Marshall Humphrey (R)", 600),
        ]
    )
    got = [(m["name"], m["district"], m["counties"], m.get("note")) for m in ro.parse_district_pages([(25, page)])]
    assert got == [
        ("William C. Jacquin", 7, ["Pima"], "subdistrict 7-F"),
        ("Marshall Humphrey", 8, ["Maricopa"], "subdistrict 8-A"),
    ]
    assert [
        cast(re.Match[str], ro.DISTRICT_HEAD.match(x)).group(1)
        for x in ("Bea DISTRICT NO. 8 — MARICOPA", "DISTRICT NO. §—MARICOPA")
    ] == [
        "8",
        "§",
    ]


def test_a_name_both_readings_give_alike_replaces_the_page_ocrs_and_nothing_else():
    def row(name, county, chamber="house"):
        return {"name": name, "chamber": chamber, "counties": [county], "district": None, "party": None, "home": None}

    members = [
        row("Dzn Angius", "Cochise", "senate"),
        row("L. 8S. Williams", "Coconino"),
        row("8.0. Williams", "Graham"),
        row("R. T. (Bob) Jones", "Pinal", "senate"),
        row("W.L. “Tay” Cook", "Cochise"),
        row("Fred F. Udine", "Coconino", "senate"),
        row("Jo J. Glancy", "Maricopa"),
        row("Justo A. Chavez", "Pima"),
    ]
    glm = [
        row("Dan Angius", "Cochise", "senate"),
        row("L. S. Williams", "Coconino"),
        row("R. T. Bob) Jones", "Pinal", "senate"),
        row('W. L. "Tay" Cook', "Cochise"),
        row("Fred Dove", "Cochise", "senate"),
        row("J: J. Glancy", "Maricopa"),
        row("Justo A. Chávez", "Pima"),
    ]
    ds = [
        row("Dan  Angius", "Cochise", "senate"),
        row("L. S. Williams", "Coconino"),
        row("R. T. Bob) Jones", "Pinal", "senate"),
        row('W. L. "Tay" Cook', "Cochise"),
        row("Fred F. Udine", "Coconino", "senate"),
        row("Someone Else", "Yuma"),
        row("J: J. Glancy", "Maricopa"),
        row("Justo A. Chávez", "Pima"),
    ]
    assert ro.agreed_names(members, [glm, ds]) == {"names_agreed": 3, "homes_agreed": 0, "counties_agreed": 0}
    assert [m["name"] for m in members] == [
        "Dan Angius",
        "L. S. Williams",
        "8.0. Williams",  # not the Coconino member's reading
        "R. T. (Bob) Jones",  # both lost the bracket
        "W. L. “Tay” Cook",
        "Fred F. Udine",  # the readers disagree
        "Jo J. Glancy",
        "Justo A. Chavez",
    ]
    assert len(members) == 8


def test_a_reading_without_the_chamber_title_takes_the_page_ocrs():
    ocr = {"lines": [[0, 1, "MEMBERS OF THE HOUSE NINETEENTH LEGISLATURE OF ARIZONA"], [1, 2, "1949"]], "districts": {}}
    text = ro.titled("1949\n\nAPACHE COUNTY\n\nGeo. E. Crosby (D) Greer", ocr)
    assert text.startswith("MEMBERS OF THE HOUSE")
    assert [m["chamber"] for m in ro.parse_pages([(7, text)])] == ["house"]
    assert ro.titled(text, "MEMBERS OF THE SENATE") == text  # its own title is kept


def test_a_reading_of_a_district_list_gives_each_members_town_and_both_must_agree():
    def page(text):
        return [(27, {"lines": [[0, 0, line, 0, 0] for line in text.splitlines()]})]

    glm = page(
        'DISTRICT NO.4 GILA COUNTY\nSenator\n(D) A. V. "Bill" Hardt 1089 E.Oak Globe, Arizona 85501\n'
        "Representatives (D) Edward G. (Bunch) Guerrero Box 521 Globe, Arizona 85501\n"
        "(D) Frank C. McElhaney Rt.1 Box 101 E Wellton, Arizona 85356"
    )
    ds = page(
        'DISTRICT NO. 4\nGILA COUNTY\nSenator\n(D) A. V. "Bill" Hardt\n1089 E. Oak\nGlobe, Arizona 85501\n'
        "Representatives\n(D) Edward G. (Bunch) Guerrero\nBox 521\nGlobe, Arizona 85501\n"
        "(D) Frank C. McElhaney\nRt. 1 Box 101 E\nWellton, Arizona 85356"
    )
    read = [ro.parse_district_pages(glm, homes=True), ro.parse_district_pages(ds, homes=True)]
    assert [(m["name"], m["chamber"], m["home"]) for m in read[1]] == [
        ('A. V. "Bill" Hardt', "senate", "Globe"),
        ("Edward G. (Bunch) Guerrero", "house", "Globe"),
        ("Frank C. McElhaney", "house", "Wellton"),
    ]
    members = [
        {"name": n, "chamber": c, "counties": ["Gila"], "district": 4, "home": None}
        for n, c in [("A. V. “Bill” Hardt", "senate"), ("Edward G. (Bunch) Guerrero", "house"), ("Frank C. McElhaney", "house")]
    ]
    assert ro.agreed_names(members, read)["homes_agreed"] == 3
    assert [m["home"] for m in members] == ["Globe", "Globe", "Wellton"]
    assert ro._city("Groom Creek Route Prescott, Arizona") == "Prescott"
    assert ro._city("Box 127 Casa Grande, Arizona 85222") == "Casa Grande"
    assert ro._city("Box 98 St. Johns, Arizona") == "St Johns"
    assert ro._city("120 Main St. Phoenix, Arizona") == "Phoenix"
    assert ro._city("6601 N.36th St. Phoenix, Arizona") == "Phoenix"
    assert ro._city("Calle Mecedora Tucson, Arizona") == "Tucson"
    assert ro._city("208 West Dale Flagstaff, Arizona 86001") == "Flagstaff"
    assert ro._city("1622 W. Clarendon Phoenix, Arizona 85015") == "Phoenix"
    assert ro._city("Box 220 St.Johns, Arizona 85936") == "St Johns"
    assert ro._city("2420 N.73rd St. Scottsdale; Arizona 85257") == "Scottsdale"
    assert ro._city("1756 El Camino Tempe, Arizona 85281") == "Tempe"


def test_two_members_run_together_on_one_ocr_line_are_split_where_every_reading_lists_them_apart():
    members = [
        {
            "chamber": "house",
            "name": "Sandra D. O'Connor Ruth Adams",
            "party": "R",
            "district": 20,
            "counties": ["Maricopa"],
            "home": None,
            "page": 24,
        },
        {
            "chamber": "house",
            "name": "Richard Burgess",
            "party": "R",
            "district": 20,
            "counties": ["Maricopa"],
            "home": None,
            "page": 24,
        },
    ]
    glm = (
        "DISTRICT NO.20—MARICOPA COUNTY\n\nSenator:\n\nRepresentatives:\n\n"
        "Sandra D. O'Connor 3651 E.Denton Lane Paradise Valley, Arizona 85253\n\nRuth Adams (R)\n\n3315 East Weldon Ave.\n\n"
        "Richard Burgess (R) 6601 N.36th St. Phoenix, Arizona"
    )
    ds = (
        "DISTRICT NO. 20—MARICOPA COUNTY\nSenator:\nSandra D. O'Connor\n3651 E. Denton Lane\n"
        "Paradise Valley, Arizona 85253\nRepresentatives:\nRuth Adams (R)\n3315 East Weldon Ave.\nRichard Burgess (R)"
    )
    assert ro.split_run_together(members, [glm, ds]) == 1
    assert [(m["chamber"], m["name"], m["party"]) for m in members] == [
        ("senate", "Sandra D. O'Connor", None),  # no party mark as printed
        ("house", "Ruth Adams", "R"),
        ("house", "Richard Burgess", "R"),
    ]
    assert ro.split_run_together(members, [glm, "Ruth Adams (R)"]) == 0  # one reading alone is not enough


def test_a_district_lists_reading_is_matched_within_the_district_whatever_its_column_label():
    def row(name, chamber, home=None):
        return {"name": name, "chamber": chamber, "counties": ["Maricopa"], "district": 20, "home": home}

    members = [row("Sandra D. O'Connor", "senate"), row("Ruth Adams", "house")]
    read = [
        row("Sandra D. O'Connor", "house", "Paradise Valley"),
        row("Ruth Adams", "house", "Phoenix"),
    ]  # "Senator: Representatives:"
    assert ro.agreed_names(members, [read, read], by_district=True)["homes_agreed"] == 2
    assert [(m["chamber"], m["home"]) for m in members] == [("senate", "Paradise Valley"), ("house", "Phoenix")]


def test_a_replacement_footnote_run_on_into_the_next_columns_member_is_the_senators_note():
    lines = ["DISTRICT NO. 8—MARICOPA COUNTY", "8-E", "Isabel Burgess (R)", "*Replacing John C. Pritzlaif Ruth Adams (R)"]
    rows = ro.parse_district_pages([(25, {"lines": [[0, 0, line, 0, 0] for line in lines]})])
    assert [(m["name"], m.get("note")) for m in rows] == [
        ("Isabel Burgess", "subdistrict 8-E; replacing John C. Pritzlaif"),
        ("Ruth Adams", "subdistrict 8-E"),
    ]


def test_a_county_heading_with_specks_read_as_letters_beside_it():
    for line, county in [
        ("co MARICOPA COUNTY =", "MARICOPA"),
        ("APACHE COUNTY Co", "APACHE"),
        ("SANTA CRUZ COUNTY", "SANTA CRUZ"),
    ]:
        m = ro.COUNTY_HEAD.match(line)
        assert m is not None, line
        assert m.group("county") == county
    assert not ro.COUNTY_HEAD.match("MARICOPA COUNTY Jack A. Brown (D)")


def test_a_doubled_party_letter_without_its_opening_bracket():
    r = _line("1. Marshall Humphrey RR) oeoeeeeoeeeeereereeereeernennnnn.Chandler")
    assert (r["name"], r["party"], r["home"]) == ("1. Marshall Humphrey", "R", "Chandler")


def test_a_d_read_with_its_serif_as_1d_keeps_the_member():
    # Laws 2001, Senate (21009 p7): the block OCR and the glm-ocr reading both print "(1D)"; she was dropped
    r = _line("Solomon, Ruth (1D) oor TUCSON Loins 14")
    assert (r["name"], r["party"], r["district"]) == ("Solomon, Ruth", "D", 14)
    r = _line("Solomon, Ruth (1D) Tucson 14")
    assert (r["name"], r["party"], r["district"], r["home"]) == ("Solomon, Ruth", "D", 14, "Tucson")


def test_a_readings_county_comma_name_and_party_word_keep_the_party():
    text = ro.vlm_page_text(
        "MEMBERS OF THE SENATE\n\nApache, E. J. Whiting (Rep.)...St. Johns\n\nCochise, Fred Sutter (Dem.)...Bisbee"
    )
    rows = ro.parse_pages([(18, text)])
    assert [(m["name"], m["party"], m["counties"], m["home"]) for m in rows] == [
        ("E. J. Whiting", "R", ["Apache"], "St Johns"),
        ("Fred Sutter", "D", ["Cochise"], "Bisbee"),
    ]


def test_yumas_northern_and_southern_districts_are_a_note_not_part_of_the_name():
    text = "MEMBERS OF THE SENATE\nYUMA COUNTY\nNorthern. Clara Osborne Botzum (D)...Parker\nSouthern. N. S. McCallum (D)...Yuma"
    rows = ro.parse_pages([(7, text)])
    assert [(m["name"], m["counties"], m.get("note")) for m in rows] == [
        ("Clara Osborne Botzum", ["Yuma"], "Northern district"),
        ("N. S. McCallum", ["Yuma"], "Southern district"),
    ]


def test_1923s_house_list_county_name_and_a_party_letter_after_the_leaders():
    rows = [
        _line(line)
        for line in [
            "Apache County, John H., Udall... R.",
            "Cochise County, Howard Barkell _..._..__... ..._.__.........._._R.",
            "Gila County, Rosa McKay .............ieeeeeee D.",
            "*Coconino, Hugh E. Campbell (Dem.). ..............._ Flagstaff",
        ]
    ]
    assert [(r["name"], r["party"], r["counties"]) for r in rows] == [
        ("John H. Udall", "R", ["Apache"]),
        ("Howard Barkell", "R", ["Cochise"]),
        ("Rosa McKay", "D", ["Gila"]),
        ("Hugh E. Campbell", "D", ["Coconino"]),
    ]


def test_a_roster_heading_with_its_m_misread_still_starts_the_roster():
    assert ro.START.search("MENIBERS OF THE SENATE\nTWENTY-THIRD LEGISLATURE")


def test_a_party_word_that_lost_its_opening_bracket():
    rows = [
        _line(line) for line in ["Cochise, Fred Sutter Dem.) ooo Bisbee", "Cochise, J. B. Wylie Mem.) ......... ooo. Douglas -"]
    ]
    assert [(r["name"], r["party"], r["counties"], r["home"]) for r in rows] == [
        ("Fred Sutter", "D", ["Cochise"], "Bisbee"),
        ("J. B. Wylie", "D", ["Cochise"], "Douglas"),
    ]


def test_a_readings_member_printed_without_a_party_keeps_the_town_and_district():
    rows = [_line(ro.vlm_page_text(line)) for line in ["Gorman, Pamela Anthem 6", "Groe, Trish Lake Havasu City 3"]]
    assert [(r["name"], r["party"], r["home"], r["district"]) for r in rows] == [
        ("Gorman, Pamela", None, "Anthem", 6),
        ("Groe, Trish", None, "Lake Havasu City", 3),
    ]


def test_a_party_mark_read_as_letters_glued_to_the_name():
    r = _line("Giordano, Gary RY ....._._..____ Phoenix _.______________________ 24")
    assert (r["name"], r["party"], r["district"]) == ("Giordano, Gary", "R", 24)


def test_a_party_mark_both_the_page_ocr_and_the_reading_lost_is_the_other_readers():
    members = [
        {"name": "Rios, Rebecca", "chamber": "senate", "district": 23, "party": None, "note": None},
        {"name": "Gorman, Pamela", "chamber": "senate", "district": 6, "party": None, "note": None},
        {"name": "Soltero, Victor", "chamber": "senate", "district": 28, "party": None, "note": None},
    ]
    page = (
        "MEMBERS OF THE SENATE\nRios, Rebecca (D).....Apache Junction.....23\nGorman, Pamela.....Anthem.....6\n"
        "Soltero, Victor (D).....Tucson.....29"
    )
    rows = ro.parse_pages([(7, page)], [])
    assert ro.other_parties(members, rows) == 1
    assert [(m["party"], m["note"]) for m in members] == [
        ("D", "party from deepseek-ocr-2's reading"),
        (None, None),
        (None, None),  # another district: not this member's row
    ]


def test_a_home_both_readings_give_for_the_name_fills_it_wherever_they_seat_the_member():
    def row(name, chamber, district, home=None):
        return {"name": name, "chamber": chamber, "district": district, "counties": ["Maricopa"], "party": "R", "home": home}

    members = [row("David B. Kret", "senate", 8), row("Frank Kelley", "house", 8), row("Ruth Adams", "house", 8)]
    glm = [
        row("David B. Kret", "senate", 8, "Scottsdale"),
        row("Frank Kelley", "senate", 8, "Phoenix"),
        row("Ruth Adams", "senate", 8, "Phoenix"),
    ]
    ds = [
        row("David B. Kret", "senate", 8, "Scottsdale"),
        row("Frank Kelley", "house", 7, "Phoenix"),
        row("Ruth Adams", "house", 8, "Tempe"),
    ]
    ro.agreed_names(members, [glm, ds], by_district=True)
    assert [m["home"] for m in members] == ["Scottsdale", "Phoenix", None]


def test_a_senators_name_printed_on_two_lines_and_run_into_the_representative_is_rejoined():
    def row(name, chamber):
        return {"name": name, "chamber": chamber, "party": "R", "district": 8, "note": "subdistrict 8-L", "page": 11}

    members = [
        row("Christopher T. “Chris” Rex J. Farley", "house"),
        row("Johnson", "house"),
        row("Joseph Shaughnessy, Jr", "house"),
    ]
    glm = 'Senator Christopher T. "Chris" Johnson (R)\nRex J. Farley (R)\nJoseph Shaughnessy, Jr. (R)'
    assert ro.rejoin_wrapped(members, [glm]) == 1
    assert [(m["name"], m["chamber"]) for m in members] == [
        ("Rex J. Farley", "house"),
        ("Christopher T. “Chris” Johnson", "senate"),
        ("Joseph Shaughnessy, Jr", "house"),
    ]


def test_a_county_run_into_a_members_name_is_dropped():
    from azlex_tools.people.rosters import without_county

    assert without_county("Mariçopa Jennifer Pawlik") == "Jennifer Pawlik"  # 2019's House, district 17
    assert without_county("Pima Smith") == "Pima Smith" and without_county("Graham, Jos. H. Lines") == "Jos. H. Lines"
    assert without_county("Graham Kevin Smith") == "Graham Kevin Smith"  # a given name
    assert without_county("Lela Alston") == "Lela Alston"


def test_a_districts_second_member_on_the_next_page_run_into_the_tables_head():
    from azlex_tools.people import rosters as R

    p8 = "<table><tr><td>13</td><td>Maricopa,</td><td>Timothy DunnJoanne Osborne</td><td>R</td><td>Yuma</td></tr></table>"
    p9 = (
        "<table><tr><td>District</td><td>CountyYavapai,Yuma</td><td>MemberJoanne Osborne</td><td>PartyR</td>"
        "<td>Home CityGoodyear</td></tr><tr><td>14</td><td>Cochise,Graham</td><td>Gail GriffinBecky Nutt</td>"
        "<td>RR</td><td>HerefordClifton</td></tr></table>"
    )
    from azlex_tools.ocr import vlm

    pages: list[tuple[int, dict | str]] = [
        (8, "REPRESENTATIVES\n" + R.vlm_page_text(vlm.plain(p8))),
        (9, R.vlm_page_text(vlm.plain(p9))),
    ]
    got = [(m["name"], m["district"]) for m in R.parse_pages(pages)]
    assert ("Joanne Osborne", 13) in got and ("Gail Griffin", 14) in got


def test_a_roster_names_ocr_line_number_is_taken_off():
    from azlex_tools.people.rosters import roster_name

    assert roster_name("33: Champe Raftery") == "Champe Raftery"
    assert roster_name("37: 'Davidson (Dave) Jenks") == "Davidson (Dave) Jenks"
    assert roster_name("8.0. Williams") == "O. Williams"  # an initial read as a zero
    assert roster_name("28. RuthPeck") == "Ruth Peck"  # run together after the number
    assert roster_name("5. McKay") == "McKay" and roster_name("12. DeConcini") == "DeConcini"
    assert roster_name("Champe Raftery") == "Champe Raftery"


def test_a_comma_roster_reads_a_name_printed_without_its_comma_surname_first(tmp_path):
    from azlex_tools.people.rosters import load_session

    rows = [f"| Name{i}, Given | R | {i} |  | Phoenix | 7 |  |  |" for i in range(1, 11)]
    rows.append("| Lesko Debbie | R | 9 |  | Glendale | 7 |  |  |")
    p = tmp_path / "members.md"
    p.write_text("## House\n\n| name | party | district | counties | home | page | note | role |\n|---|---|---|---|---|---|---|---|\n"
                 + "\n".join(rows) + "\n")  # fmt: skip
    got = [r["name"] for r in load_session(p)]
    assert got[-1] == "Lesko, Debbie"


def test_a_leadership_line_naming_two_members_gives_each_the_office():
    from azlex_tools.people import rosters

    members = [
        {"chamber": "senate", "name": 'Denise "Mitzi" Epstein'},
        {"chamber": "senate", "name": "Juan Mendez"},
        {"chamber": "senate", "name": "Lupe Contreras"},
    ]
    leaders = [
        # a successor on one line, its "(Effective March 2, 2023)" taken out
        {
            "chamber": "senate",
            "role": "Assistant Minority Leader",
            "name": 'DENISE "MITZI" EPSTEIN JUAN MENDEZ',
            "effective": "March 2, 2023",
        },  # fmt: skip
        {"chamber": "senate", "role": "Parliamentarian", "name": "RES AT ARR A VACANT"},  # the dots read as letters
    ]
    assert rosters.assign_roles(members, leaders) == []
    assert [m.get("role") for m in members] == [
        "Assistant Minority Leader",
        "Assistant Minority Leader (Effective March 2, 2023)",  # the successor, from the date the line prints
        None,
    ]
    # co-holders printed with no date both hold the office as printed
    pair = [{"chamber": "senate", "name": "Lupe Contreras"}, {"chamber": "senate", "name": "Martin Quezada"}]
    rosters.assign_roles(pair, [{"chamber": "senate", "role": "Minority Whip", "name": "LUPE CONTRERAS MARTIN QUEZADA"}])
    assert [m["role"] for m in pair] == ["Minority Whip", "Minority Whip"]


def test_a_successor_on_its_own_line_takes_the_office_above_from_its_date():
    from azlex_tools.people import rosters

    leaders: list[dict] = []
    page = 'SENATE LEADERSHIP\nMinority Leader ........ *RAQUEL TERÁN\n(Effective March 2, 2023) DENISE "MITZI" EPSTEIN\n'
    rosters.parse_pages([(6, page)], leaders)
    assert [(x["role"], x["name"], x.get("effective")) for x in leaders][-1] == (
        "Minority Leader",
        'DENISE "MITZI" EPSTEIN',
        "March 2, 2023",
    )


def test_elected_and_resigned_handovers_on_one_line():
    from azlex_tools.people import rosters

    leaders: list[dict] = []
    page = (
        "HOUSE LEADERSHIP\n"
        "Speaker...(resigned April 28, 2011) ... KIRK D. ADAMS (elected April 28, 2011) ... ANDREW M. TOBIN\n"
        "Majority Leader... ANDREW M. TOBIN (elected April 28, 2011) ... STEVE COURT\n"
        "Majority Whip...DEBBIE LESKO\n"
    )
    rosters.parse_pages([(9, page)], leaders)
    members = [{"chamber": "house", "name": n} for n in ("Adams, Kirk D", "Tobin,Andrew M", "Court, Steve", "Lesko Debbie")]
    rosters.assign_roles(members, leaders)
    assert [m.get("role") for m in members] == [
        "Speaker",
        "Speaker (Effective April 28, 2011); Majority Leader",  # in the page's order
        "Majority Leader (Effective April 28, 2011)",
        "Majority Whip",
    ]


def test_the_address_lines_under_a_line_of_names_give_each_member_its_town():
    """Laws 1973, p. 32: the senator's and the representative's towns on one line under their names, then a
    member alone with his own; a street word before a town is not part of it."""
    page = _page(
        [
            ("DISTRICT NO. 29", 400),
            ("MARICOPA COUNTY", 400),
            ("Senator Representative", 700),
            ("(R) D. Delos Ellsworth (R) Jim Cooper", 900),
            ("1846 E. Glencove 951 S. Lazona Drive", 900),
            ("Mesa, Arizona 85203 Mesa, Arizona 85204", 900),
            ("(R) Jack J. Taylor", 900),
            ("4011 E. Montebello Phoenix, Arizona 85018", 900),
        ]
    )
    members = ro.parse_district_pages([(32, page)])
    for m in members:
        m["home"] = m["home"] or m.pop("_town", None)
    assert [(m["chamber"], m["name"], m["home"]) for m in members] == [
        ("senate", "D. Delos Ellsworth", "Mesa"),
        ("house", "Jim Cooper", "Mesa"),
        ("house", "Jack J. Taylor", "Phoenix"),
    ]


def test_a_county_heading_with_a_speck_beside_it_still_heads_its_members():
    """House rosters' county headings read with a stop or comma after the county, a digit before or after it
    (1956 22nd 2R p. 21, 1957 p. 24, 1963 1st SS p. 11, 1964 p. 20, 1965 2nd SS pp. 8, 12), and a Senate county
    printed "Santa-Cruz" beside its first senator (1964 p. 19): each member under the right county."""
    page = "\n".join(
        [
            "MEMBERS OF THE HOUSE OF REPRESENTATIVES",
            "MARICOPA COUNTY",
            "37. T. C. (Doc) Rhodes (ID ).eoeeereeeeeeieeeeeeeeee..__Avondale",
            "MOHAVE. COUNTY",
            "Guy Rutherford (D) ian... Kingman",
            "GREENLEE. COUNTY",
            "1. Tom W. Berry (D) .ooeeeiieiiiieiieeieeeeeenee.... Clifton",
            "Sa NAVAJO, COUNTY",
            "1. Frank L. Crosby (D)...ooooooooio..__ Pinetop",
            '"7 "GRAHAM COUNTY',
            "Gordon L. Hoopes (D)ceeeeeeeeeeeeeeceeeeeeeeeeeeeeeeed@fford",
            "GRAHAM COUNTY 1",
            "1. Gordon L. Hoopes (D) were Saf ford",
            "7 YAVAPAI COUNTY",
            "1. Gladys Gardner (R) ooo PTESCOtE",
        ]
    )
    got = [(m["name"], m["counties"]) for m in ro.parse_pages([(21, page)])]
    assert got == [
        ("T. C. (Doc) Rhodes", ["Maricopa"]),
        ("Guy Rutherford", ["Mohave"]),
        ("Tom W. Berry", ["Greenlee"]),
        ("Frank L. Crosby", ["Navajo"]),
        ("Gordon L. Hoopes", ["Graham"]),
        ("Gordon L. Hoopes", ["Graham"]),
        ("Gladys Gardner", ["Yavapai"]),
    ]
    senate = "\n".join(
        [
            "MEMBERS OF THE SENATE",
            ": Pinal Ben Arnold (D).coeceoeeeceeceeceecececneeenceenneo.. Coolidge",
            "Santa-Cruz R. G. Michelena (D)....coceeceeeeeecceceee.....NOgales",
            "’ C. B. (Bert) Smith (D)..ccccecvcerreeeciccnnenen.. Nogales",
        ]
    )
    got = [(m["name"], m["counties"]) for m in ro.parse_pages([(19, senate)])]
    assert got[1:] == [("R. G. Michelena", ["Santa Cruz"]), ("C. B. (Bert) Smith", ["Santa Cruz"])]


def test_a_name_wrapped_with_its_nickname_on_the_second_line_is_one_name():
    """1993 House roster (20976 p. 9, as the 1994 and 1995 volumes reprint it): "Hershberger, Winifred" over
    "“Freddy” (R) ---- Oro Valley ---- 12"."""
    page = "\n".join(
        [
            "Representatives Home City District",
            "Hart, Joe (R) -----—----=m-mmmmeeeemmeen KINGMAN --enmmmmmmmom memo meee 2",
            "Hershberger, Winifred",
            "“Freddy” (R) -------=--=remmmemeeeee Oro Valley ------------emeeeemmmomeeeeneee 12",
            "Horton, Herschella (D) ---—------ TUESON --=----mmmmomemmmmomemee eee 14",
        ]
    )
    got = [(m["name"], m["party"], m["district"], m["home"]) for m in ro.parse_pages([(9, page)])]
    assert got[1] == ("Hershberger, Winifred “Freddy”", "R", 12, "Oro Valley")
    assert [g[0] for g in got] == ["Hart, Joe", "Hershberger, Winifred “Freddy”", "Horton, Herschella"]


def test_a_seat_numbered_line_is_no_table_row():
    """County-list lines with the seat's number before the name (1956 22nd 2R p. 19, 1963 2nd SS p. 15, 1961 1st SS
    p. 11) were read as 2013-on table rows: the name "E", the initial L or a speck taken for the party, the number for
    a district."""
    for line, name, party in (
        ("1. E. L Tidwell (D) i... Safford", "1. E. L Tidwell", "D"),  # the seat number goes under a county heading
        ("5. Jim Holley (R) oon L EIDE", "5. Jim Holley", "R"),
        ("2. Arnold Elias (D)..ccccrinrceereeercereceeeceeeeenees L UCSONL", "2. Arnold Elias", "D"),
    ):
        r = _line(line)
        assert (r["name"], r["party"]) == (name, party) and not r.get("table"), line
    page = "MEMBERS OF THE HOUSE OF REPRESENTATIVES\nGRAHAM COUNTY\n1. E. L Tidwell (D) i... Safford\nBox 108"
    assert [(m["name"], m["party"], m["district"], m["counties"], m["home"]) for m in ro.parse_pages([(19, page)])] == [
        ("E. L Tidwell", "D", None, ["Graham"], "Safford")
    ]
    # a 2015 table row is still one
    assert _line("1 Maricopa, Yavapai Karen Fann R Prescott")["table"]


def test_a_district_the_roster_misprints_is_put_right_and_noted():
    # 1997 (20950 p. 8) prints "Gonzales, Sally Ann (D) ... Tucson ... 16": every reading gives 16, the page image too
    d, note = ro.district_misprint("43rd-legislature-1st-regular-session", "house", "Gonzales, Sally Ann", 16)
    assert d == 10 and note and "misprints district 16" in note
    d, note = ro.district_misprint("47th-legislature-1st-regular-session", "house", "Allen, John M", 7)
    assert d == 11 and note and "20995 p. 9" in note
    # only the misprinted number: a row read otherwise, or another member, is left as read
    assert ro.district_misprint("43rd-legislature-1st-regular-session", "house", "Gonzales, Sally Ann", 10) == (10, None)
    assert ro.district_misprint("43rd-legislature-1st-regular-session", "house", "Gray, Linda", 16) == (16, None)


def test_a_numbered_county_line_with_a_garbled_party_mark_is_a_member_of_unknown_party():
    """1964's House (Maricopa County) lost Ruth Peck and Derek Van Dyke, 1937's J. Irvin Burk, to party marks no form
    of ``PARTY`` reads: on a county list's numbered line the member is kept, the party None, the town where it reads as
    one. A nickname in brackets is the name's, and a line with no mark at all is not read this way."""
    assert ro.parse_line("28. Ruth Peck (RB). deen PROENIX") is None  # outside a county's list
    got = ro.parse_line("28. Ruth Peck (RB). deen PROENIX", garbled=True)
    assert got is not None and (got["name"], got["party"], got["home"]) == ("Ruth Peck", None, None)
    got = ro.parse_line("20. Derek Van Dyke [053 TO =) Tet", garbled=True)
    assert got is not None and (got["name"], got["party"]) == ("Derek Van Dyke", None)
    got = ro.parse_line("6 J. Irvin Burk (DP)... Phoenix", garbled=True)
    assert got is not None and (got["name"], got["party"], got["home"]) == ("J. Irvin Burk", None, "Phoenix")
    got = ro.parse_line("1. M. G. (Pop) Miniken (OD) .......ccoivecceeeiceee...Yuma", garbled=True)
    assert got is not None and got["name"] == "M. G. (Pop) Miniken"
    assert ro.parse_line("20. Wm. F. (Pat) Vipperman, Jr....................... Phoenix", garbled=True) is None
    assert ro.parse_line("5. John W. McInnes Roo Tucson", garbled=True) is None
    assert ro.parse_line("1. Permanent Common School Fund, $499,691.00;", garbled=True) is None
    # a mark the regular forms read is read as before
    assert _line("29. Al Franz (D)... Phoenix")["party"] == "D"


def test_a_1923_county_row_with_a_garbled_party_mark_is_a_member_of_unknown_party():
    """1923: "Greenlee, H. A. Elliott (Denv.)" (the Senate) and the House's "Maricopa County, Robert L. Finch RR." and
    "Maricopa County, O. C. Ludwig ........ Du" were lost; a single name ("Graham, Lisa") is no such row."""
    got = ro.parse_line("Greenlee, H. A. Elliott (Denv.) ........._.._......_____. Clifton")
    assert got is not None and (got["name"], got["party"], got["counties"], got["home"]) == (
        "H. A. Elliott",
        None,
        ["Greenlee"],
        "Clifton",
    )
    for line, name in [
        ("Maricopa County, Robert L. Finch RR.", "Robert L. Finch"),
        ("Maricopa County, O. C. Ludwig ...........o.ooocooooooeee....... Du", "O. C. Ludwig"),
        ("Maricopa County, Freeda Marks KR.", "Freeda Marks"),
    ]:
        got = ro.parse_line(line)
        assert got is not None and (got["name"], got["party"], got["counties"]) == (name, None, ["Maricopa"]), line
    assert ro.parse_line("Graham, Lisa (Rx) ..... Phoenix") is None
    assert _line("Maricopa County, John H. Udall... R.")["party"] == "R"


def test_parse_pages_keeps_a_county_list_member_whose_mark_is_garbled():
    """1964, Maricopa County's list: Ruth Peck between two members read whole."""
    page = "HOUSE OF REPRESENTATIVES\nMARICOPA COUNTY\n27. Del Rogers (D)... Phoenix\n28. Ruth Peck (RB). deen PROENIX\n29. Al Franz (D)... Phoenix"
    got = ro.parse_pages([(22, page)], [])
    assert [(m["name"], m["party"], m["counties"]) for m in got] == [
        ("Del Rogers", "D", ["Maricopa"]),
        ("Ruth Peck", None, ["Maricopa"]),
        ("Al Franz", "D", ["Maricopa"]),
    ]


def test_a_garbled_party_is_the_one_both_vision_readings_give():
    """The party of a member whose mark the page OCR garbled is set only where both readings give the same one."""
    m = lambda name, party=None: {"chamber": "house", "name": name, "party": party, "counties": ["Maricopa"],  # noqa: E731
                                  "home": None, "district": None}  # fmt: skip
    members = [{**m("Ruth Peck"), "party_garbled": True}, {**m("Jim Young"), "party_garbled": True}, m("Del Rogers", "D")]
    glm = [m("Ruth Peck", "R"), m("Jim Young", "D"), m("Del Rogers", "D")]
    ds = [m("Ruth Peck", "R"), m("Jim Young", "R"), m("Del Rogers", "D")]
    got = ro.agreed_names(members, [glm, ds])
    assert [x["party"] for x in members] == ["R", None, "D"] and got["parties_agreed"] == 1
