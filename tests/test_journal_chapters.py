from azlex_tools.journals import journal_chapters as jc


def _page(lines):
    return "\n".join(lines)


def test_each_era_s_entry_ends_in_its_chapter():
    """Lines as the Tesseract cache reads them: 1969 House (38713 p. 822), 1985 House (38767), 1978 House (38699)."""
    pages = [
        (
            822,
            _page(
                [
                    "820 INDEX TO HOUSE JOURNAL",
                    "4-12 Governor approved 747",
                    "Chapter 3.",
                    "HOUSE BILL 19, by Committee on Judiciary, Suffrage & Elec-",
                    "tions, repealing conflicting section of law in reference to",
                    "4-12 Governor approved 747",
                    "Chapter 112.",
                    "HOUSE BILL 20, by Committee on Judiciary, Suffrage & Elec-",
                    "1-15 First Reading 45",
                    "Held in committees.",
                    "HOUSE BILL 231, co-sponsored by Members Bailey of District 7,",
                    "Chapter 125.",
                ]
            ),
        )
    ]
    assert [(r["bill"], r["chapter"]) for r in jc.readings(pages, 1969, "house")] == [("HB19", 112), ("HB231", 125)]
    pages = [
        (
            931,
            _page(
                [
                    "HISTORY OF HOUSE BILLS",
                    "HOUSE",
                    "BILL 2007, by Representative Evans -- property disposal",
                    "Governor signed",
                    "CHAPTER 57",
                    "BILL 2008, by Representatives McConnell, Kelley --",
                    "government education use tax exemption, HB 2223, Ch 248",
                    "Governor signed . . . . .",
                    "CHAPTER 363",
                    "BILL 2009, by Representative Baker -- certificate of need",
                    "Held in Committees",
                ]
            ),
        )
    ]
    assert [(r["bill"], r["chapter"]) for r in jc.readings(pages, 1985, "house")] == [("HB2007", 57), ("HB2008", 363)]
    pages = [(1080, _page(["INDEX TO HOUSE JOURNAL 1083", "HOUSE BILL 2061, by majority", "Governor signed .... 865",
                           "CHAPTER 136 — effective 10/1/78"]))]  # fmt: skip
    assert [(r["bill"], r["chapter"]) for r in jc.readings(pages, 1978, "house")] == [("HB2061", 136)]


def test_the_journal_s_own_days_are_not_its_history():
    """Before the history's heading a bill's head and a chapter are the day's business, not an entry."""
    pages = [(10, _page(["HOUSE BILL 19, by Mr. Barr", "Chapter 3."])), (900, _page(["HISTORY OF HOUSE BILLS"]))]
    assert jc.readings(pages, 1969, "house") == []


def test_a_bill_s_chamber_before_1971_is_the_section_s():
    pages = [(5, _page(["INDEX TO SENATE JOURNAL", "SENATE BILL 12, by Mr. Giss", "Chapter 40.",
                        "HISTORY OF HOUSE BILLS", "BILL 7, by Mr. Barr", "Chapter 41."]))]  # fmt: skip
    assert [(r["bill"], r["chapter"]) for r in jc.readings(pages, 1965, "senate")] == [("SB12", 40), ("HB7", 41)]


def test_session_slug_from_the_manifest_title():
    assert jc.session_slug(1985, "1985, HJ Thirty-Seventh Leg, 1st RS") == "37th-legislature-1st-regular-session"
    assert jc.session_slug(1991, "1991, SJ Fortieth Leg, 3rd SS") == "40th-legislature-3rd-special-session"
    assert jc.session_slug(1957, "1957, HJ Twenty-Third Leg") is None


def test_the_journals_bill_is_the_one_they_agree_on(tmp_path):
    chapters = {
        1: [{"bill": "SB1033", "journal": "house", "node": "38767", "page": 1073},
            {"bill": "SB1032", "journal": "senate", "node": "45296", "page": 910}],
        4: [{"bill": "SB1028", "journal": "house", "node": "38767", "page": 1072},
            {"bill": "SB1028", "journal": "senate", "node": "45296", "page": 909}],
    }  # fmt: skip
    path = tmp_path / jc.OUT_NAME
    path.write_text(jc.render("37th-legislature-1st-regular-session", 1985, chapters, []))
    assert jc.load_session(path) == {1: None, 4: "SB1028"}


def test_the_journals_and_one_other_reading_overrule_the_volume_s_bill():
    # Laws 1975, ch. 71: the table of acts and both journals SB 1395; the heading (and its re-read) SB 1335
    assert jc.vote("SB1395", "SB1335", "SB1395", "SB1335", None) == ("SB1395", "journals+table")
    # Laws 1986, ch. 243: the heading's "HB 1041", the table and both journals SB 1041
    assert jc.vote("SB1041", "HB1041", "SB1041", "HB1041", None) == ("SB1041", "journals+table")
    # Laws 1989, ch. 212: the heading SB 1101, the Chapter-Bill table and both journals SB 1011
    assert jc.vote("SB1011", "SB1101", "SB1011", "SB1101", None) == ("SB1011", "journals+table")
    # the VLM, where it replaced the heading, and the journals agree: nothing to change
    assert jc.vote("SB1103", "SB1103", "SB1108", "SB1108", "SB1103") is None
    # the heading the table or VLM overruled, and the journals with it: the heading's
    assert jc.vote("HB2337", "HB2387", None, "HB2337", None) == ("HB2337", "journals+heading")
    assert jc.vote("HB2337", None, None, None, "HB2337") == ("HB2337", "journals+vlm")


def test_the_heading_s_number_read_again_counts_with_the_heading_s_letters():
    # Laws 1980, ch. 185: the heading HOUSE BILL 2348, its number read again 2343, the House journal HB 2343
    assert jc.vote("HB2343", "HB2348", "SB1124", "HB2348", None, "2343") == ("HB2343", "journals+reread")
    # the re-read reads no chamber: "1041" under the heading's HB is HB1041, not the journals' SB1041
    assert jc.vote("SB1041", "HB1041", None, "HB1041", None, "1041") is None
    # no heading, no letters: the re-read alone names no bill
    assert jc.vote("HB2343", None, None, None, None, "2343") is None


def test_the_journals_alone_or_split_overrule_nothing():
    assert jc.vote("HB2291", "HB2290", "HB2290", "HB2290", None) is None  # alone (1984 ch. 301, a page-top misreading)
    assert jc.vote(None, "SB1032", "SB1032", "SB1032", None) is None  # the journals split (load_session gives None)


def test_a_chapter_set_under_the_entry_above_is_put_right():
    """The House journal's 1971 index (p. 1257): "HOUSE BILL 335, ... Capital Outlay Stabilization Fund established. /
    Chapter 130." HB 335 was vetoed; chapter 130 is HB 337 (the act's heading, HB 337's bill file)."""
    from azlex_tools.journals import journal_chapters as jc

    slug = "30th-legislature-1st-regular-session"
    chapters = {
        130: [
            {"bill": "HB335", "journal": "house", "node": "38768", "page": 1257},
            {"bill": "HB337", "journal": "senate", "node": "45475", "page": 1261},
        ]
    }
    jc.corrected(slug, chapters)
    row = jc.render(slug, 1971, chapters, []).splitlines()[-1]
    assert row.startswith("| 130 | HB337 | HB337 (house 38768 p1257, read HB335, the entry above, corrected by")
