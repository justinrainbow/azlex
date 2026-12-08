from azlex_tools.session_laws import journal_bills as jb

MESSAGES = [
    (
        421,
        '"Gentlemen: I have the honor to inform you that I have this day approved and signed Senate Bill No. 15, '
        'entitled: "An Act to Provide for the Revision and Compilation of the Laws of the State of Arizona, and the '
        'Appointment of a Code Commissioner." "Respectfully, "GEO. W. P. HUNT, "Governor of Arizona."',
    ),
    (
        504,
        '"Gentlemen: I have the honor to inform you that I have this day approved and signed Senate Bill No. 4, '
        'entitled: "An Act to amend Paragraphs 1478 ( Sec. 269) and 1479 ( Sec. 270) of Chapter XVIII, Title XVII, '
        'relating to new trials and arrest of judgment." "Respectfully, "GEO. W. P. HUNT,',
    ),
    (
        1182,
        "I have this day approved and signed House Bill No. 60, entitled: ''An Act Amending Paragraph 265, Section 265, "
        "of Chapter XX, Title I, Revised Statutes of Arizona, 1901, relating to the resignations and vacancies in "
        'office." Respectful! y, "GEO. vV. P. HUNT,',
    ),
    (
        721,
        "I have this day approved and signed Senate Bill No. 48, entitled 'An Act to amend Paragraph 3627, ( Sec. 46) "
        "of Chapter IV of Title LVI, Revised Statutes of Arizona, 1901, relating to Mines.' \"Respectfully,",
    ),
    (
        1284,
        "I have this day approved and signed Senate Bill No. 43, entitled 'An Act to Amend Paragraph 3627 ( Sec. 46) "
        "of Chapter IV, of Title LVI, Revised Statutes of Arizona, 1901, relating to Mines.' \"Respectfully,",
    ),
]


def test_the_bills_the_governors_messages_say_he_approved():
    got = jb.approvals(MESSAGES + [(1190, MESSAGES[0][1])])  # the same message in the other chamber's journal
    assert [(b["chamber"], b["kind"], b["number"], b["page"]) for b in got] == [
        ("S", "B", 15, 421),
        ("S", "B", 4, 504),
        ("H", "B", 60, 1182),
        ("S", "B", 48, 721),
        ("S", "B", 43, 1284),
    ]
    assert got[0]["title"].startswith("An Act to Provide for the Revision and Compilation")


def test_an_act_takes_the_bill_whose_title_is_unmistakably_its_and_the_index_can_veto_a_number():
    titles = {
        "12": "Entitled, An Act to Provide for the Revision and Compilation of the Laws of the State of Arizona, and the "
        "Appointment of a Code Commissioner.",
        "21": "ENTITLED, An Act to Amend Paragraphs 1478 (Sec. 269} and 1479 (Sec. 270) of Chapter XVIII, Title XVII, "
        "Relating to New Trials and Arrest of Judgment.",
        "25": "Entitled, An Act Amending Paragraph 265, Section 265 of Chapter XX, Title I, Revised Statutes of Arizona, "
        "1901, Relating to the Resignations and Vacancies in Office.",
        "40": "To Amend Paragraph 3627, (Sec. 46) of Chapter IV of Title LVI, Revised Statutes of Arizona, 1901, Relating "
        "to Mines.",
    }
    index = {("S", 4): "An Act to establish a military code for the State of Arizona", ("H", 60): "An Act to amend Par. 265"}
    got = jb.match(jb.approvals(MESSAGES), titles, index)
    # 21: the index's Senate Bill 4 is another bill; 40: two approved bills fit it alike
    assert {c: jb.bill_name(b) for c, b in got.items()} == {"12": "SB15", "25": "HB60"}


def test_a_number_stands_only_where_both_readings_give_it_before_the_same_title():
    b = jb.approvals(MESSAGES[:1])[0]
    same = MESSAGES[0][1]
    misread = same.replace("Senate Bill No. 15", "Senate Bill No. 16")
    assert jb.confirmed(b, [same, same])
    assert not jb.confirmed(b, [same, misread])
    assert not jb.confirmed(b, [same, None])  # a page not yet read by both


def test_the_text_layers_misreadings_of_the_message_and_its_number():
    got = jb.approvals(
        [
            (
                253,
                "I have the honor to inform you that 1 have this clay approved and signed Senate Bill No. 38, entitled: "
                "'An Act to provide for the appointment of a Commission to select a site.' \"Respectfully,",
            ),
            (
                399,
                'I have ap- proved and signed Senate Bill No. 144, entitled: "An Act to Repeal Chapter XX of the Session '
                'Laws of the Twenty-fourth Legislative Assembly." "Respectfully,',
            ),
            (
                973,
                "I have this day approved and signed Senate Bill No. 3,8, entitled: 'An Act to provide for the "
                "appointment of a Commission to select a site.' \"Respectfully,",
            ),
        ]
    )
    assert [(jb.bill_name(b), [p for _, p in b["copies"]]) for b in got] == [("SB38", [253, 973]), ("SB144", [399])]


def test_a_number_the_bills_introduction_gives_another_subject_is_no_rival():
    message = (
        "I have this day approved and signed House Bill No. {n}, entitled: 'An Act to amend Chapter 18 of the Session "
        "Laws of the Twenty-fifth Legislative Assembly, entitled: An Act regulating the hours of labor of hoisting "
        "engineers.' \"Respectfully,"
    )
    bills = jb.approvals([(527, message.format(n=57)), (1182, message.format(n=67))])
    intro = jb.introduced_titles(
        [
            (
                843,
                "House Bill No. 57, by Saxon; entitled: An Act to Provide for the Investigation of the water resources of "
                "the State of Arizona. First reading of the Bill by title.",
            )
        ]
    )
    titles = {
        "26": "To Amend Chapter 18 of the Session Laws of the Twenty-Fifth Legislative Assembly, Entitled An Act "
        "Regulating the Hours of Labor of Hoisting Engineers"
    }
    assert jb.match(bills, titles, {}) == {}  # two messages fit alike
    assert {c: jb.bill_name(b) for c, b in jb.match(bills, titles, intro).items()} == {"26": "HB67"}


def test_a_title_whose_closing_respectfully_is_misread_does_not_run_into_the_next_message():
    page = (
        "I have this day approved and signed Senate Bill No. 23, entitled: 'An Act concerning the manner of procedure "
        'in the trial for certain felonies." "~espectfully, "GEO. W. P. HUNT, "Governor of Arizona." "To the '
        'Senate and House of Representatives: "Gentlemen: I have the honor to inform you that I have this day '
        "approved and signed House Bill No. 70, entitled: 'An Act to provide for the organization of drainage "
        "districts.' \"Respectfully,"
    )
    assert [jb.bill_name(b) for b in jb.approvals([(719, page)])] == ["SB23", "HB70"]


def test_the_running_head_of_a_page_the_title_runs_over_is_not_part_of_it():
    page = (
        "I have this day approved and signed Senate Bill No. 102, entitled: 'An Act to Provide for the Assessment of "
        "Taxes on the Property of Railroad Corporations; and Prescribing the Duties of the State Board of Equalization "
        "in Re-  75,2 LEGISLATIVE, JOURNALS [Regular Session lation to Said Assessment.' \"Respectfully,"
    )
    assert "JOURNALS" not in jb.approvals([(749, page)])[0]["title"]


def test_a_bill_number_the_text_layer_reads_with_letters():
    # "Senate Bill No. 6o" (1912 special session journal): the pattern is case-blind, so every case is mapped
    assert [jb._number(s) for s in ("6o", "6O", "1l", "I4", "2,1")] == [60, 60, 11, 14, 21]


def test_a_number_resting_on_one_message_and_its_title_alone_is_listed(tmp_path):
    sdir = tmp_path / "1912" / "1st-legislature-special-session"
    one = {"chamber": "S", "kind": "B", "number": 7, "page": 40, "copies": [("An Act ...", 40)]}
    two = {"chamber": "H", "kind": "B", "number": 9, "page": 41, "copies": [("An Act ...", 41), ("An Act ...", 500)]}
    listed = {"chamber": "S", "kind": "B", "number": 8, "page": 42, "copies": [("An Act ...", 42)]}
    out = jb.render(sdir, {"node_id": "1", "title": "t", "source_url": "u"}, {"2": one, "3": two, "4": listed}, 3, {("S", 8)})
    assert out.rstrip().endswith("would not be caught: chapter 2 (SB7).")
    sdir.mkdir(parents=True)
    (sdir / jb.OUT_NAME).write_text(out)
    assert jb.load(sdir) == {"2": "SB7", "3": "HB9", "4": "SB8"}
