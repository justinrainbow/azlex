import pymupdf

from azlex_tools.journals import journal_members as jm


def _pdf(path, pages):
    doc = pymupdf.open()
    for lines in pages:
        page = doc.new_page(width=612, height=792)
        for x, y, text in lines:
            page.insert_text((x, y), text, fontsize=9)
    doc.save(path)
    return path


def test_both_journals_rosters_agree_and_an_appointed_member_takes_the_seat(tmp_path):
    # the House journal's table (2025): district and counties stand for the lines under them, an appointed member is
    # starred under the one who left, and the note may stand on the next page
    house = _pdf(
        tmp_path / "house.pdf",
        [
            [
                (100, 20, "MEMBERS OF THE SENATE OF THE FIFTY-SEVENTH LEGISLATURE"),
                (113, 40, "District"),
                (176, 40, "County"),
                (239, 40, "Member"),
                (374, 40, "Party"),
                (427, 40, "Home"),
                (113, 52, "9"),
                (177, 52, "Maricopa"),
                (240, 52, "Eva Burch"),
                (374, 52, "D"),
                (428, 52, "Mesa"),
                (240, 64, "Kiana Sears*"),
                (113, 76, "16"),
                (177, 76, "Maricopa,"),
                (240, 76, 'Thomas "T.J." Shope'),
                (374, 76, "R"),
                (428, 76, "Coolidge"),
                (177, 88, "Pinal"),
                (303, 760, "vi"),
            ],
            [
                (113, 40, "District"),
                (176, 40, "County"),
                (239, 40, "Member"),
                (374, 40, "Party"),
                (427, 40, "Home"),
                (113, 52, "5"),
                (177, 52, "Maricopa"),
                (240, 52, "Sarah Liguori"),
                (374, 52, "D"),
                (428, 52, "Phoenix"),
                (60, 200, "*Kiana Sears was appointed on March 26, 2025, to fill the vacancy left by the"),
                (60, 212, "resignation of Senator Eva Burch on March 14, 2025."),
            ],
        ],
    )
    senate = _pdf(
        tmp_path / "senate.pdf",
        [
            [
                (100, 20, "MEMBERS OF THE SENATE"),
                (96, 40, "DISTRICT"),
                (158, 40, "SENATOR"),
                (355, 40, "PARTY"),
                (434, 40, "HOME"),
                (116, 52, "5"),
                (158, 52, "LIGOURI, Sarah"),
                (368, 52, "D"),
                (433, 52, "Phoenix"),
                (116, 64, "9"),
                (158, 64, "SEARS, Kiana*"),
                (368, 64, "D"),
                (433, 64, "Mesa"),
                (116, 76, "16"),
                (158, 76, "SHOPE, T.J."),
                (368, 76, "R"),
                (433, 76, "Coolidge"),
            ]
        ],
    )
    h, s = jm.roster(house), jm.roster(senate)
    kept, counts = jm.agreed(h, s)
    got = {(m["name"], m["district"], m["party"], ", ".join(m["counties"])): bool(m["note"]) for m in kept}
    assert got == {
        ("Eva Burch", 9, "D", "Maricopa"): True,
        ("Kiana Sears", 9, "D", "Maricopa"): True,
        ('Thomas "T.J." Shope', 16, "R", "Maricopa, Pinal"): False,
        ("Sarah Liguori", 5, "D", "Maricopa"): False,
    }
    assert counts == {"both": 3, "left_the_seat": 1, "house_journal_only": 0, "senate_journal_only": 0}


def test_a_member_who_left_during_the_session_is_added_and_one_who_left_before_is_not():
    import datetime as dt

    row = lambda name, district, note=None: {
        "chamber": "house",
        "name": name,
        "party": "R",
        "district": district,
        "counties": ["Yuma"],
        "home": None,
        "page": 9,
        "note": note,
    }
    shooter = row(
        "Don Shooter (expelled 2/1/2018)", 13, "Don Shooter was expelled on February 1, 2018. Timothy M. Dunn was appointed"
    )
    montenegro = row("Steve Montenegro (resigned Dec. 15, 2017)", 13)
    pratt = row("Frank Pratt", 8, "*Frank Pratt passed away September 21, 2021 and Neal Carter was appointed")
    carter = row("Neal Carter", 8, "*Frank Pratt passed away September 21, 2021 and Neal Carter was appointed")
    assert jm.left_on(shooter) == dt.date(2018, 2, 1) and jm.left_on(montenegro) == dt.date(2017, 12, 15)
    assert jm.left_on(pratt) == dt.date(2021, 9, 21) and jm.left_on(carter) is None  # the note is about Pratt
    dunn = row("Timothy M. Dunn", 13)  # in the volume's roster already
    got = jm.departed([shooter, montenegro, dunn], [dunn], dt.date(2018, 1, 8))
    assert [(m["name"], m["note"].split(";")[0]) for m in got] == [("Don Shooter", "expelled 2/1/2018")]


def test_the_leadership_page_gives_each_leader_a_role(tmp_path):
    lines = [
        "HOUSE LEADERSHIP",
        "Speaker",
        "STEVE B. MONTENEGRO",
        "Parliamentarian",
        "VACANT",
        "SENATE LEADERSHIP",
        "Majority Leader",
        "*JANAE SHAMP",
        "Majority Leader (Effective June 27, 2025)",
        "JOHN KAVANAGH",
        "*   Janae Shamp was replaced by John Kavanagh on June 27, 2025.",
    ]
    pdf = _pdf(tmp_path / "house.pdf", [[(60, 40 + 12 * i, t) for i, t in enumerate(lines)]])
    roles = jm.leadership(pdf)
    assert [(c, r.split(" (")[0], n) for c, r, n in roles] == [
        ("house", "Speaker", "STEVE B. MONTENEGRO"),
        ("senate", "Majority Leader", "JANAE SHAMP"),
        ("senate", "Majority Leader", "JOHN KAVANAGH"),
    ]
    assert "replaced by John Kavanagh" in roles[1][1] and "Effective June 27" in roles[2][1]
    members = [
        {"chamber": "house", "name": "Steve B. Montenegro"},
        {"chamber": "senate", "name": "Janae Shamp"},
        {"chamber": "senate", "name": "John Kavanagh"},
    ]
    assert jm.with_roles(members, roles) == 3 and members[0]["role"] == "Speaker"


def test_the_leadership_page_two_whips_a_suffix_and_each_chambers_footnotes(tmp_path):
    lines = [
        "HOUSE LEADERSHIP",
        "Speaker",
        "DAVID M. GOWAN, Sr.",
        "Minority Leader",
        "ANDRÉS CANO*",
        "*  Andrés Cano stepped down on June 14, 2023",
        "SENATE LEADERSHIP",
        "Minority Whips",
        "LUPE CONTRERAS",
        "MARTIN QUEZADA",
        "Minority Leader",
        "RAQUEL TERÁN*",
        "*   Raquel Terán stepped down on March 2, 2023",
    ]
    pdf = _pdf(tmp_path / "house.pdf", [[(60, 40 + 12 * i, t) for i, t in enumerate(lines)]])
    page, roles = jm.leadership_page(pdf)
    assert page == 1 and roles == [
        ("house", "Speaker", "DAVID M. GOWAN, Sr."),
        ("house", "Minority Leader (Andrés Cano stepped down on June 14, 2023.)", "ANDRÉS CANO"),
        ("senate", "Minority Whip", "LUPE CONTRERAS"),
        ("senate", "Minority Whip", "MARTIN QUEZADA"),
        ("senate", "Minority Leader (Raquel Terán stepped down on March 2, 2023.)", "RAQUEL TERÁN"),
    ]
    sdir = tmp_path / "56th-legislature-1st-regular-session"
    sdir.mkdir()
    (sdir / jm.LEADERSHIP_NAME).write_text(jm.render_leadership(sdir, 2023, page, roles))
    assert jm.load_leadership(sdir / jm.LEADERSHIP_NAME) == roles
    members = [
        {"chamber": "house", "name": "GOWAN, David M"},
        {"chamber": "senate", "name": "Lupe Contreras"},
        {"chamber": "senate", "name": "Martin Quezada"},
        {"chamber": "house", "name": "Lupe Contreras"},  # the other chamber's: not the senate's whip
    ]
    assert jm.roles_for(members, roles) == {0: "Speaker", 1: "Minority Whip", 2: "Minority Whip"}


def test_a_journal_role_with_its_note_is_the_volumes_role():
    assert jm.offices("Minority Leader (Raquel Terán stepped down on March 2, 2023.)") == jm.offices("Minority Leader")
    assert jm.offices("Minority Leader (Effective 3/2/2023); Assistant Minority Leader") == [
        "Assistant Minority Leader",
        "Minority Leader",
    ]
    assert jm.offices("Minority Whip") != jm.offices("Democratic Whip")
