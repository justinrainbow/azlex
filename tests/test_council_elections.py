def _memo(tmp_path, text: str):
    import pymupdf

    pdf = tmp_path / "memo.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=2400, height=1400)
    page.insert_text((36, 72), text, fontsize=8, fontname="china-s")  # a font with the memo's "–"
    doc.save(pdf)
    return pdf


def test_a_starred_measure_is_on_a_special_election(tmp_path):
    from azlex_tools.elections import council_elections

    pdf = _memo(
        tmp_path,
        "1950\n"
        "Liability of bank stockholders (Prop. 100-101) X 61,196 91,067\n"
        "Legislature; membership* (Prop. 100-101) X 57,201 58,001",
    )
    got = [(m["number"], m["description"], m["special"]) for m in council_elections.measures(pdf)]
    assert got == [(100, "Liability of bank stockholders", False), (100, "Legislature; membership", True)]


def test_a_subject_wrapped_onto_its_number_alone_or_after_continued_keeps_its_votes(tmp_path):
    """The memo's lines (2024 memo, pages 8-9 and 20): the votes beside a subject's first line and the number alone on
    the next, or on the next page after "(continued)"; a star before the X; a subject starting "1%"."""
    from azlex_tools.elections import council_elections

    pdf = _memo(
        tmp_path,
        "1980\n"
        "Property tax exemptions; veterans and widows * X 185,454 60,574\n"
        "(Prop. 100)\n"
        "1% property tax limitation* (Prop. 106)\n"
        "X\n"
        "211,433\n"
        "36,495\n"
        "Expenditure limitations for counties, cities X 206,817 40,595\n"
        "(continued)\n"
        "and towns* (Prop. 108)\n"  # the memo's "∗", which the test font lacks
        "1968\n"
        "Exempt household goods from personal property tax X 319,595 80,088\n"
        "(Prop. 102)\n"
        "9 Year Subject Adopted Defeated Aye Nay\n"
        "1968\n"
        "Mobile homes taxed ad valorem property tax X 293,813 106,660\n"
        "(continued)\n"
        "(Prop. 103)\n"
        "Executive dept.; 4-yr. terms (Prop. 104)\n"
        "X\n"
        "266,035\n"
        "129,991\n"
        "1966\n"
        "Watercraft (boats) license tax (Prop. 100)\n"
        "X\n"
        "118,044\n"
        "75,978",
    )
    got = [(m["year"], m["number"], m["description"], m["yes"], m["special"]) for m in council_elections.measures(pdf)]
    assert got == [
        (1980, 100, "Property tax exemptions; veterans and widows", 185454, True),
        (1980, 106, "1% property tax limitation", 211433, True),
        (1980, 108, "Expenditure limitations for counties, cities and towns", 206817, True),
        (1968, 102, "Exempt household goods from personal property tax", 319595, False),
        (1968, 103, "Mobile homes taxed ad valorem property tax", 293813, False),
        (1968, 104, "Executive dept.; 4-yr. terms", 266035, False),
        (1966, 100, "Watercraft (boats) license tax", 118044, False),
    ]


def test_a_measure_kept_off_the_ballot_keeps_its_note_and_the_next_subject_is_its_own(tmp_path):
    """1952's lines as the memo sets them: the note in the votes' column, beside the number or below it set far in;
    "Labor organizations" is Prop. 312's subject, not the end of Prop. 310's note."""
    from azlex_tools.elections import council_elections

    pdf = _memo(
        tmp_path,
        "1952\n"
        "Excise taxation; production (Prop. 308-309)                              Not on ballot \n"
        "\n"
        "Public employees' retirement (Prop. 310-311) \n"
        "\n"
        "                Not on ballot – See Adams v. Bolin, 74 Ariz. 2 \n"
        "\n"
        "Labor organizations (Prop. 312-313) \n"
        "X \n"
        "115,389 \n"
        "67,036 \n"
        "1950\n"
        "Workmen's compensation (Prop. 310-311)                               Ruled off ballot \n"
        "(continued) \n"
        "Social security and public welfare (Prop. 312-313) \n"
        "X \n"
        "65,091 \n"
        "94,516 \n"
        "1970\n"
        "Home solicitations (Prop. 300)                                                   Not on ballot – petitions"
        " not in order, withdrawn \n"
        " \n"
        "                                                                                                    from ballot"
        " by order of Superior Court. \n"
        "1968\n"
        "Legislature; apportionment (Prop. 300) \n"
        "X \n"
        "210,262 \n"
        "148,424 ",
    )
    got = [(m["year"], m["number"], m["description"], m["yes"], m["note"]) for m in council_elections.measures(pdf)]
    assert got == [
        (1952, 308, "Excise taxation; production", None, "Not on ballot"),
        (1952, 310, "Public employees' retirement", None, "Not on ballot – See Adams v. Bolin, 74 Ariz. 2"),
        (1952, 312, "Labor organizations", 115389, None),
        (1950, 310, "Workmen's compensation", None, "Ruled off ballot"),
        (1950, 312, "Social security and public welfare", 65091, None),
        (1970, 300, "Home solicitations", None,
         "Not on ballot – petitions not in order, withdrawn from ballot by order of Superior Court."),
        (1968, 300, "Legislature; apportionment", 210262, None),
    ]  # fmt: skip


def test_the_memo_file_keeps_a_special_elections_kind_and_a_kept_off_measures_note(tmp_path):
    from azlex_tools import frontmatter
    from azlex_tools.elections import council_elections, elections

    session = tmp_path / "ars" / "1951" / "20th-legislature-1st-regular-session"
    session.mkdir(parents=True)
    early = tmp_path / "ars" / "1925" / "7th-legislature-regular-session"  # before 1927, no ordinal for the session
    early.mkdir(parents=True)
    pdf = _memo(
        tmp_path,
        "CONSTITUTIONAL AMENDMENTS Referred by the Legislature\n"
        "1950\n"
        "Sessions of the legislature* (Prop. 102-103) X 63,514 50,918\n"
        "Initiated by Petition\n"
        "1950\n"
        "Maintenance of schools (Prop. 102-103) X 65,263 100,286\n"
        "1924\n"
        "Hassayampa-Colorado River highway bonds X 13,656 40,372\n"
        "(Prop. 102-103)\n"
        "INITIATIVE MEASURES\n"
        "1950\n"
        "Workmen's compensation (Prop. 310-311)                               Ruled off ballot \n",
    )
    assert council_elections.main([str(pdf), "--root", str(tmp_path / "ars"), "--url", "u"]) == 0
    path = session / council_elections.OUT_NAME
    fm = frontmatter.read(path)[0]
    import json

    assert json.loads(fm["measure_kinds"]) == {
        "102": "constitutional amendment, initiated by petition",
        "102 Special": "constitutional amendment, referred by the Legislature",
        "310": "initiative",
    }
    assert json.loads(fm["measure_notes"]) == {"310": "Ruled off ballot"}
    rows = {(r["number"], r["election"]): r for r in elections.load_session(path)}
    assert rows[(310, "1950")]["yes"] is None and rows[(310, "1950")]["passed"] is None
    assert [r["number"] for r in elections.load_session(early / council_elections.OUT_NAME)] == [102]


def test_a_number_printed_without_its_period_is_read():
    """The 2024 memo's 1920 initiative "Prosecution by info. preliminary exam (Prop 302-303)", printed without the
    period every other entry has: 1920's Prop 302 had been missing."""
    from azlex_tools.elections import council_elections

    text = council_elections._mark_lines(
        "1924\nPrimary election; 51% election (Prop. 300-301)\n \nX\n13,166\n34,360\n \n"
        "1920\nProsecution by info. preliminary exam (Prop 302-303)\n \nX\n12,268\n23,622\n"
    )
    got = [(m[1] or m[0], m[2], m[3], m[4]) for m in council_elections._ENTRY.findall(council_elections.unwrap(text))]
    assert ("Prosecution by info. preliminary exam", "302", "12,268", "23,622") in [(d.strip(), n, y, no) for d, n, y, no in got]
