from azlex_tools.ocr import textclean as tc


def test_running_heads_all_eras():
    for head in [
        "76 LAWS OF ARIZONA",
        "LAWS OF ARIZONA 17",
        "CH-11",
        "Ch. 127",
        "Ch. 25, § 1",
        "37th LEGISLATURE",
        "FIRST REGULAR SESSION-1985",
        "xv",
        "508",
        "Ch. 31, § 6 §S5th LEGISLATURE",
        "§36 Additions are indicated by UPPER CASE; deletions by strikeout SECOND REGULAR SESSION -- 2020 Ch. 58, § 73",
    ]:
        assert tc.is_running_head(head), head
    for body in ["Sec. 4. The State Board", "CHAPTER 12", "AN ACT", "Be it enacted by the Legislature"]:
        assert not tc.is_running_head(body), body
    text = "76 LAWS OF ARIZONA\neach county, in making up\nthe tax list.\n77\n"
    assert tc.strip_running_heads(text) == "each county, in making up\nthe tax list."
    # never strips more than the allowed number of leading lines
    assert tc.strip_running_heads("1\n2\n3\n4\n5\nbody").startswith("5\nbody")


def test_dehyphenation():
    assert tc.join_hyphenated("United States Dis-", "trict Judges") == "United States District Judges"
    assert tc.join_hyphenated("of the Twenty-", "third Legislative") == "of the Twenty-third Legislative"
    assert tc.join_hyphenated("Territo-", "rial Board") == "Territorial Board"
    assert tc.join_hyphenated("so re-", "quested by") == "so requested by"


def test_reflow_paragraphs_and_markers():
    text = (
        "each county, in making up the tax list required by law, shall\n"
        "compute and carry out the rate aforesaid.\n\n"
        "Sec. 4. The State Board of Equalization herein provided\n"
        "for shall take the place of the Territo-\n"
        "rial Board.\n"
        "Sec. 5. Next one.\n"
    )
    out = tc.reflow(text)
    assert out.split("\n\n") == [
        "each county, in making up the tax list required by law, shall compute and carry out the rate aforesaid.",
        "Sec. 4. The State Board of Equalization herein provided for shall take the place of the Territorial Board.",
        "Sec. 5. Next one.",
    ]


def test_dot_leaders():
    assert tc.fix_dot_leaders("ing to Liens ................................ ,. ........ 296-97") == "ing to Liens … 296-97"
    assert (
        tc.fix_dot_leaders("Irrigation Districts oo. ctescssessseccnesccssesoescascesuessesvessses-ccovesseccsesseces 298-332")
        == "Irrigation Districts … 298-332"
    )
    assert tc.fix_dot_leaders("Sec. 4. The rate is 15%.") == "Sec. 4. The rate is 15%."


def test_1980s_footer_is_a_running_head():
    from azlex_tools.ocr import textclean

    assert textclean.is_running_head("Additions in text are indicated by CAPITALS; deletions by strikeouts 1 PRISONER CARE")


def test_session_heads_with_chapter_and_split_markup_footers():
    for head in [
        "FIRST REGULAR SESSION--1997 - Ch. 229, § 1",
        "SECOND REGULAR SESSION -- 2004 Ch. 113, § 12",
        "FIRST REGULAR SESSION—1995 Ch. 20",
        "SECOND REGULAR SESSION--1992 Ch. 5, §4",
        "FIRST REGULAR SESSION—1991 Ch. 7, Sec. 2",
        "SECOND REGULAR SESSION--1994 ; Ch. 9, § 101",
        "593 Changes or additions in text are indicated by CAPITALS;",
        "1204 Additions are indicated by underline; deletions by strikeout",
        "Changes or additions in text are indicated by underline",
        "deletions by strikeouts 417",
        "deletions by etrikeoute 88",
        "Additions are indicated by UPPERCASE; deletions by strikeout 312",
        'Ch. 207, § 2 53" LEGISLATURE',
        "Ch, 118, § 4 5ist LEGISLATURE",
        "Ch. 12,3 44th LEGISLATURE",
    ]:
        assert tc.is_running_head(head), head
    for body in [
        "FIRST REGULAR SESSION of the thirty-ninth legislature convened",
        "deletions by strikeout of the words",
        "Additions to the fund are indicated by the report",
        "Thirty-second Legislature",
    ]:
        assert not tc.is_running_head(body), body


def test_a_stripped_head_leaves_its_paragraph_break():
    # 2003 ch. 212, pages 858-859: the heading after the head must stay on a line of its own once pages join
    top = "FIRST REGULAR SESSION--2003 Ch. 212, § 13\n\n14-10103. Definitions\n\nIN THIS CHAPTER"
    assert tc.strip_running_heads(top).split("\n")[:2] == ["", "14-10103. Definitions"]
    bottom = "THE MANNER OF AN EXPRESS TRUST.\n\n822 Additions are indicated by UPPER CASE; deletions by strikeout\n"
    assert tc.strip_running_heads(bottom).split("\n")[-2:] == ["THE MANNER OF AN EXPRESS TRUST.", ""]
    # a head printed right above a continuing line leaves no break
    assert tc.strip_running_heads("Ch. 25, § 1\nthe tax list.") == "the tax list."


def test_the_dictionary_is_bundled_so_every_machine_dehyphenates_alike():
    from azlex_tools.ocr import textclean

    assert textclean.DICTIONARY.exists()
    words = textclean._dictionary()
    assert len(words) > 200_000 and {"statute", "legislature", "notwithstanding"} <= words
