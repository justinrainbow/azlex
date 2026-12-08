from azlex_tools.journals import committee_minutes as C

HOUSE = (
    "COMMITTEE ON EDUCATION January 14, 2009 ARIZONA HOUSE OF REPRESENTATIVES Forty-ninth Legislature – Second "
    "Regular Session COMMITTEE ON EDUCATION Minutes of Special Meeting Thursday, January 14, 2010 House Hearing Room 3 "
    "Members Absent Mr. Hendrix Committee Action HB2078 – DP (8-0-0-2) STAFF INTRODUCTIONS ... Question was called on "
    "the motion that HB2078 do pass. The motion carried by a roll call vote of 8-0-0-2 (Attachment 4). Chairman "
    "Crandall announced that the Committee will not meet next week."
)
SENATE = (
    "ARIZONA STATE SENATE 48TH LEGISLATURE FIRST REGULAR SESSION MINUTES OF COMMITTEE ON JUDICIARY Committee Members "
    "Pr Ab Ex Bill Number Disposition Senator Cheuvront X SB 1020 DPA Senator Hale X SB 1039 DP Senator Johnson X "
    "SB 1040 Held DATE: January 8, 2007 TIME: 1:30 p.m. "
    "SB 1020 – serious offenses; consecutive sentencing – DO PASS AMENDED Ryan DeMenna explained SB 1020. Senator "
    "Gould moved SB 1020 be returned with an AS AMENDED, DO PASS recommendation. The motion CARRIED with a roll call "
    "vote of 6-1-0 (Attachment 1). "
    "SB 1039 – commission; continuation – DO PASS Ryan DeMenna explained SB 1039. Senator Gould moved SB 1020 be "
    "returned with a DO PASS recommendation. The motion CARRIED with a roll call vote of 6-1-0 (Attachment 2)."
)


def test_a_house_meeting_its_table_and_roll_call():
    assert C.meeting(HOUSE) == {"chamber": "house", "committee": "Education", "date": "2010-01-14"}  # not the header's
    assert C.dispositions(HOUSE) == {"HB2078": "DP (8-0-0-2)"}
    (v,) = C.votes(HOUSE)
    assert (v["bill"], v["recommendation"], v["outcome"], v["counts"]) == ("HB2078", "DP", "carried", [8, 0, 0, 2])
    assert v["motion"] == "Question was called on the motion that HB2078 do pass."


def test_a_senate_meeting_and_a_motion_naming_the_wrong_bill():
    assert C.meeting(SENATE) == {"chamber": "senate", "committee": "Judiciary", "date": "2007-01-08"}
    assert C.dispositions(SENATE) == {"SB1020": "DPA", "SB1039": "DP", "SB1040": "Held"}
    first, second = C.votes(SENATE)
    assert (first["bill"], first["recommendation"], first["mover"], first["counts"]) == ("SB1020", "DPA", "Gould", [6, 1, 0])
    assert second["bill"] == "SB1039" and second["notes"] == ["the motion names SB1020"]  # the heading's bill


def test_a_confirmation_vote_names_the_nominee_and_office():
    text = (
        "ARIZONA STATE SENATE MINUTES OF COMMITTEE ON EDUCATION DATE: January 26, 2004 Senator Mead moved the Committee "
        "on Education recommend to the full Senate the CONFIRMATION of Wesley James McCalley as a Member of the Arizona "
        "Board of Regents. The motion CARRIED with a roll call vote of 7-0-0 (Attachment 1)."
    )
    (v,) = C.votes(text)
    assert (v["bill"], v["recommendation"], v["nominee"], v["office"]) == (
        None,
        "confirm",
        "Wesley James McCalley",
        "Member of the Arizona Board of Regents",
    )


def test_a_sessions_committee_votes_round_trip(tmp_path):
    import json

    folder, root = tmp_path / "minutes", tmp_path / "ars"
    (root / "2010" / "49th-legislature-2nd-regular-session").mkdir(parents=True)
    folder.mkdir()
    rec = {
        "pdf": str(folder / "pdf" / "49leg_2r" / "house" / "011410 ED.PDF"),
        "url": "http://www.azleg.gov/legtext/49leg/2R/comm_min/House/011410%20ED.PDF",
        "wayback_url": "https://web.archive.org/web/20101203103925id_/x",
        **C.meeting(HOUSE),
        "votes": C.votes(HOUSE),
    }
    (folder / "committee_votes.jsonl").write_text(json.dumps(rec) + "\n")
    assert C.write_sessions(folder, root) == {"49th-legislature-2nd-regular-session": 1}
    fm, rows = C.load_session(root / "2010" / "49th-legislature-2nd-regular-session" / C.OUT_NAME)
    assert fm["votes"] == 1 and rows[0]["bill"] == "HB2078" and (rows[0]["ayes"], rows[0]["counts"]) == (8, "8-0-0-2")
    assert rows[0]["motion"] == "Question was called on the motion that HB2078 do pass."


def test_the_house_table_with_two_word_and_countless_dispositions_checks_the_votes():
    text = (
        "ARIZONA HOUSE OF REPRESENTATIVES COMMITTEE ON COMMERCE Minutes of Meeting Wednesday, February 20, 2013 "
        "Committee Action HB2027 – HELD HB2269 – DPA S/E (6-3-0-0) HB2176 – DPA (8-1-0-0) CONSIDERATION OF BILLS "
        "Vice-Chairman Shope moved that HB2176 do pass. The motion carried by a roll call vote of 8-0-0-1 (Attachment 2)."
    )
    assert C.dispositions(text) == {"HB2027": "HELD", "HB2269": "DPA S/E (6-3-0-0)", "HB2176": "DPA (8-1-0-0)"}
    (v,) = C.from_text(text)["votes"]
    assert v["notes"] == ["the disposition table prints DPA (8-1-0-0)"]


def test_a_meeting_printed_a_year_off_takes_its_files_date():
    from azlex_tools.journals.committee_minutes import file_date

    url = "http://www.azleg.gov/legtext/49leg/2R/comm_min/House/021510%20ED.PDF"
    assert file_date(url, "2009-02-15", 2010) == "2010-02-15"
    assert file_date("http://www.azleg.gov/legtext/50leg/1R/comm_min/House/012011%20JUD.PDF", "1011-01-20", 2011) == "2011-01-20"
    assert file_date(url, "2010-02-15", 2010) == "2010-02-15"
    # another day than the file's is the minutes' own, and a name without a date changes nothing
    assert file_date(url, "2009-03-01", 2010) == "2009-03-01"
    assert file_date("http://www.azleg.gov/legtext/49leg/2R/comm_min/House/ED.PDF", "2009-02-15", 2010) == "2009-02-15"


def test_a_motion_disposed_of_by_voice_before_the_roll_call_is_not_the_roll_calls():
    text = (
        "Senator Binder moved SB 1016 be returned with a DO PASS recommendation. Senator Harper moved to suspend the "
        "deadline rules for amendments. The motion FAILED with a voice vote. The motion CARRIED with a roll call vote "
        "of 8-0-0. (Attachment 1) Committee on Health January 16, 2003 6 Senator Lopez moved his amendment dated "
        "2/25/97 at 7:59 a.m. be adopted. The motion FAILED by a voice vote. The motion to return S.B. 1302 with a DO "
        "PASS recommendation CARRIED by a roll call vote of 7-6-1."
    )
    a, b = C.votes(text)
    assert (a["bill"], a["recommendation"], a["outcome"], a["counts"]) == ("SB1016", "DP", "carried", [8, 0, 0])
    assert a["mover"] == "Binder" and "suspend" not in a["motion"]
    assert (b["bill"], b["recommendation"], b["outcome"]) == ("SB1302", "DP", "carried")
    assert "Committee on Health" not in a["motion"] + b["motion"]


def test_a_dotted_bill_number_and_a_nominee_to_serve_on_a_board():
    text = (
        "HB 2467 – courts; fees – DO PASS Senator Rios moved H.B. 2345 be returned with a DO PASS recommendation. The "
        "motion CARRIED by a roll call vote of 4-3-1. Senator Bee moved that the Judiciary Committee recommend to the "
        "full Senate the CONFIRMATION of Tracey Paz Gotsis to serve on the Arizona State Lottery Commission. The motion "
        "CARRIED by a roll call vote of 6-0-2. Senator Smith moved that the Committee on Judiciary recommend to the "
        "full Senate the confirmation of Henry William Varga to the Commission on Appellate Court Appointments. The "
        "motion CARRIED by a roll call vote of 7-0-1. Senator Blendu moved SB 1483 be returned with a DO PASS "
        "recommendation. The motion FAILED with a roll call vote of 7-0-0."
    )
    a, b, c, d = C.votes(text)
    assert a["bill"] == "HB2345"
    assert (b["bill"], b["nominee"], b["office"]) == (None, "Tracey Paz Gotsis", "Arizona State Lottery Commission")
    assert (c["nominee"], c["office"]) == ("Henry William Varga", "Commission on Appellate Court Appointments")
    assert d["outcome"] == "failed" and "the minutes print the motion FAILED by 7-0-0" in d["notes"]


def test_a_scanned_house_reports_committee_action_table():
    from azlex_tools.journals import committee_minutes as cm

    text = (
        "ARIZONA HOUSE OF REPRESENTATIVES\nCOMMITTEE ON NATURAL RESOURCES, ENERGY & WATER\nReport of Regular Meeting\n"
        "Tuesday, February 4, 2025\nCommittee Action\nBill Action Vote Attachments\nHB2679 ~=DP 7-2-1-0 8,9\n"
        "HCR2022 DP 6-4-0-0 14,15\nHB2001 DPA S/E 5-5-0-0 3\n"
    )
    r = cm.from_text(text)
    assert (r["chamber"], r["committee"], r["date"]) == ("house", "Natural Resources, Energy & Water", "2025-02-04")
    got = [(v["bill"], v["recommendation"], v["counts"], v["outcome"]) for v in r["votes"]]
    assert got == [
        ("HB2679", "DP", [7, 2, 1, 0], "carried"),
        ("HCR2022", "DP", [6, 4, 0, 0], "carried"),
        ("HB2001", "DPA/SE", [5, 5, 0, 0], "failed"),
    ]


def test_a_house_rules_consent_block_gives_each_bill_the_vote():
    from azlex_tools.journals import committee_minutes as cm

    text = (
        "Committee Action\nBill Action Vote Attachments\nHB2128 C&P as amended 9-0-0-0 1,2\n"
        "HB2001, HB2013, HB2034, 9-0-0-0 5\nHB2062, HB2516 and\nHCR2017 — C&P\n"
    )
    got = [(v["bill"], v["recommendation"], v["counts"]) for v in cm.table_votes(text)]
    assert got == [("HB2128", "C&P", [9, 0, 0, 0])] + [
        (b, "C&P", [9, 0, 0, 0]) for b in ("HB2001", "HB2013", "HB2034", "HB2062", "HB2516", "HCR2017")
    ]


def test_a_rules_motion_s_recommendation_is_c_and_p():
    # 2010 House Rules, SB1274 (the validator, 2026-11-15)
    from azlex_tools.journals.committee_minutes import recommendation

    assert recommendation("Question was called on the motion SB1274 is constitutional and in proper form.") == "C&P"
    # "as amended": the site's AMEND C&P (the validator, 2026-11-18: 2010 HB2019, HB2188, HB2309, HB2210; 2009 HB2007)
    assert (
        recommendation("Vice-Chairman Yarbrough moved that SB1409 as amended is constitutional and in proper form.")
        == "AMEND C&P"
    )
    assert recommendation("moved that SB1001 do pass") == "DP"


def test_a_committee_whose_name_holds_digits_is_read():
    from azlex_tools.journals import committee_minutes as cm

    assert cm.meeting("ARIZONA STATE SENATE COMMITTEE ON K-12 EDUCATION DATE: March 30, 2005")["committee"] == "K-12 Education"
    assert cm.meeting("SENATE COMMITTEE ON EDUCATION K-12 Minutes of Meeting")["committee"] == "Education K-12"
    assert cm.committee_from_name("10-27-11 ETHICS MINUTES.PDF") == "Ethics"
    assert cm.committee_from_name("030716 RULES.PDF") == "Rules"


def test_a_file_s_committee_code_is_not_taken_for_a_name():
    from azlex_tools.journals import committee_minutes as cm

    assert cm.committee_from_name("020208 JUD.PDF") is None and cm.committee_from_name("031107 APPROPS.PDF") is None
    assert cm.committee_from_name("020208 JUDICIARY.PDF") == "Judiciary"
    assert cm.committee_from_name("10-27-11 ETHICS MINUTES.PDF") == "Ethics"
    assert cm.committee_from_name("012011 COMMITTEE ON RULES.PDF") == "Rules"


def test_a_motion_the_minutes_print_carried_without_a_majority_failed():
    from azlex_tools.journals import committee_minutes as cm

    text = ("SB 1033 – constables; aggravated assault – FAILED Senator Jarrett moved SB 1033 be returned with a DO PASS "
            "recommendation. The motion CARRIED with a roll call vote of 1-8-0. (Attachment 5)")  # fmt: skip
    (v,) = cm.votes(text)
    assert v["outcome"] == "failed" and any("CARRIED by 1-8-0" in n for n in v["notes"])


def test_the_senate_disposition_table_after_the_attendance_gives_dpa_se():
    from azlex_tools.journals import committee_minutes as cm

    text = ("ATTENDANCE BILLS Committee Members Pr Ab Ex Bill Number Disposition Senator Ables X HB 2114 DPA/SE "
            "Senator Meza X HB 2584 HELD EXECUTIVE NOMINATIONS CONSIDERATION OF BILLS HB 2114 – independent business "
            "status – DO PASS AMENDED/STRIKE EVERYTHING Senator Yarbrough moved HB 2114 be returned with an AS AMENDED, "
            "DO PASS recommendation. The motion CARRIED with a roll call vote of 5-2-2 (Attachment 3).")  # fmt: skip
    got = cm.from_text(text)
    assert got["dispositions"] == {"HB2114": "DPA/SE", "HB2584": "HELD"}
    assert [(v["bill"], v["recommendation"]) for v in got["votes"]] == [("HB2114", "DPA/SE")]


def test_one_roll_call_on_a_list_of_bills_is_each_bill_s_vote():
    from azlex_tools.journals import committee_minutes as cm

    text = ("Vice-Chairman Gray moved that HB2004, HB2016, HB2107 and HM2001 are constitutional and in proper form. "
            "The motion carried by a roll call vote of 6-0-0-3 (Attachment 3).")  # fmt: skip
    got = cm.votes(text)
    assert [v["bill"] for v in got] == ["HB2004", "HB2016", "HB2107", "HM2001"]
    assert all(v["counts"] == [6, 0, 0, 3] for v in got)


def test_the_house_table_s_dpa_s_e_gives_dpa_se():
    from azlex_tools.journals import committee_minutes as cm

    text = ("Committee Action HB2272 – DPA S/E (7-0-0-1) CONSIDERATION OF BILLS Vice-Chairman Gray moved that HB2272 as "
            "amended do pass. The motion carried by a roll call vote of 7-0-0-1 (Attachment 2).")  # fmt: skip
    assert [v["recommendation"] for v in cm.from_text(text)["votes"]] == ["DPA/SE"]


def test_a_word_glued_to_a_file_s_committee_name_is_dropped():
    from azlex_tools.journals.committee_minutes import committee_from_name as f

    assert f("012013 HEALTHMIN.PDF") == "Health" and f("020113 FINANCE MIN.PDF") == "Finance"
    assert f("021511 FMPRCORRECTED.PDF") is None and f("020409 JUD MIN.PDF") is None  # a code: unset


def test_file_name_stubs_and_a_longer_name_s_last_word():
    from azlex_tools.journals.committee_minutes import committee_from_name as f

    assert f("012013 HEALTHSP.PDF") == "Health" and f("020114 EDUCATION SPECIAL.PDF") == "Education"
    assert f("021209 JT APPROPS.PDF") is None and f("031212 PSMRA SPECIAL.PDF") is None  # codes: unset
    assert f("020113 GOVERNMENT ADMIN.PDF") == "Government Admin"  # "MIN" inside the word is the name's own
    assert f("021511 UMCORRECTED.PDF") is None


def test_a_motion_starts_at_its_own_words_after_an_unpunctuated_list():
    from azlex_tools.journals import committee_minutes as cm

    text = (
        "COMMITTEE ON PUBLIC EMPLOYEES Minutes of Meeting Tuesday, January 20, 2009\n"
        "HB2007 - pensions\nVice-Chairman Burges recognized people who were neutral on HB2007, who did not speak: "
        "James Hacking, Public Safety Personnel Retirement System John Kaites, Public Safety Personnel Retirement System "
        "Question was called on the motion that HB2007 do pass. The motion carried by a roll call vote of 6-0-0-2 "
        "(Attachment 1).\n"
    )
    v = cm.votes(text)[0]
    assert v["motion"].startswith("Question was called") and v["recommendation"] == "DP" and v["bill"] == "HB2007"


def test_strike_everything_and_amended_rules_labels_follow_the_site():
    from azlex_tools.journals import committee_minutes as cm

    senate = (
        "COMMITTEE ON K-12 EDUCATION Minutes of Meeting Wednesday, February 16, 2005\n"
        "SB 1069 – AIMS test; graduation requirement – DO PASS Mr. Gold explained SB 1069 and the Johnson six-page "
        "strike-everything amendment dated 2/14/05. Senator Verschoor moved SB 1069 be returned with a DO PASS "
        "recommendation. The motion CARRIED with a roll call vote of 5-3-0 (Attachment 3).\n"
    )
    assert cm.votes(senate)[0]["recommendation"] == "DP"  # explained, not adopted: the heading says DO PASS
    house = (
        "COMMITTEE ON EDUCATION Minutes of Meeting Monday, March 2, 2009\n"
        "HB2122 – school districts; override elections – DO PASS AMENDED Vice-Chairman Goodale moved that the Crandall "
        "25-page strike-everything amendment to HB2122 dated 2/24/09 be adopted. "
        + "Testimony followed. "
        * 300
        + "Vice-Chairman Goodale moved that HB2122 as amended do pass. The motion carried by a roll call vote of "
        "10-0-0-0 (Attachment 11).\n"
    )
    assert cm.votes(house)[0]["recommendation"] == "DPA/SE"  # the House heading prints only DO PASS AMENDED
    assert cm.recommendation("McComish moved that HB2007 as amended is constitutional and in proper form.") == "AMEND C&P"
    assert cm.recommendation("Question was called on the motion that HB2142 is constitutional and in proper form.") == "C&P"


def test_a_five_digit_bill_misprint_is_the_minutes_own_bill():
    from azlex_tools.journals import committee_minutes as cm

    text = (
        "COMMITTEE ON JUDICIARY Minutes of Meeting Tuesday, April 3, 2001\n"
        "HB 2268 DPA HB 2284 DP\n"
        "HB 2268 – restitution – DO PASS AMENDED Senator Bee moved HB 2268 be returned with a DO PASS recommendation. "
        "The motion CARRIED with a roll call vote of 6-3-2 (Attachment 4).\n"
        "HB 2284 -juvenile restitution program – DO PASS Mr. Goodman replied that any juvenile could take part. "
        "Senator Bee moved H.B. 22284 be returned with a DO PASS recommendation. The motion CARRIED with a roll call vote "
        "of 5-0-3 (Attachment 6).\n"
    )
    assert [v["bill"] for v in cm.votes(text)] == ["HB2268", "HB2284"]


def test_a_report_in_parts_names_its_committee_once():
    from azlex_tools.journals import committee_minutes as cm

    assert cm.committee_from_name("031716 AGRICULTURE  WATER AND LANDS PART 2.PDF") == "Agriculture  Water And Lands"


def test_a_committee_action_table_read_column_by_column():
    from azlex_tools.journals import committee_minutes as cm

    text = (
        "Committee Action Bill Action HB2067 DP HB2074 DPA HB2022 DPA HB2029 HELD Vote 12-0-0-0 8-4-0-0 7-5-0-0 "
        "Attachments Attachment 13 Attachment 16"
    )
    assert [(v["bill"], v["recommendation"], v["counts"]) for v in cm.table_votes(text)] == [
        ("HB2067", "DP", [12, 0, 0, 0]),
        ("HB2074", "DPA", [8, 4, 0, 0]),
        ("HB2022", "DPA", [7, 5, 0, 0]),
    ]
    assert cm.table_votes("Committee Action Bill Action HB2067 DP HB2074 DPA Vote 12-0-0-0 Attachments") == []  # 2 vs 1


def test_the_file_gives_the_chamber_and_the_day_only_where_the_minutes_give_none(tmp_path):
    from azlex_tools.journals import committee_minutes as cm

    pdf = tmp_path / "57leg_1r" / "house" / "01142025 COMMITTEE ON EDUCATION.pdf"
    got = cm._from_file({"chamber": None, "date": None, "votes": [{"notes": []}]}, pdf)
    # no legible day in the minutes: the file's name's, noted
    assert (got["chamber"], got["date"], got["name_date"]) == ("house", "2025-01-14", "2025-01-14")
    assert got["votes"][0]["notes"] == ["the minutes' meeting day is not legible; the day is the file's name's, 2025-01-14"]
    assert cm._from_file({"chamber": "senate", "date": "2010-01-14"}, pdf)["date"] == "2010-01-14"  # the text's kept
    # the folder's chamber over the text's (2005 Senate Appropriations' minutes name the House in passing)
    senate = tmp_path / "47leg_1r" / "senate" / "022205 APP.PDF"
    assert cm._from_file({"chamber": "house", "date": "2005-02-22"}, senate)["chamber"] == "senate"
    assert cm._from_file({"chamber": "house", "date": "2005-02-22"}, tmp_path / "x" / "022205 APP.PDF")["chamber"] == "house"


def test_counts_without_the_words_roll_call_vote_of():
    from azlex_tools.journals import committee_minutes as cm

    # 2003 Senate Education, HB2008 reconsidered: "The motion CARRIED with a 5-3-1." (no "roll call vote of")
    text = (
        "HB 2008 – commission for postsecondary education; membership – DO PASS\n\n"
        "Senator Mead moved the Committee RECONSIDER the action whereby it failed to pass HB 2008.  The motion CARRIED.\n\n"
        "Senator Mead moved HB 2008 be returned with a DO PASS recommendation.\n\n"
        "The motion CARRIED with a 5-3-1.  (Attachment 18)\n"
    )
    (v,) = [v for v in cm.from_text(text)["votes"] if v["bill"] == "HB2008"]
    assert (v["recommendation"], v["outcome"], v["counts"]) == ("DP", "carried", [5, 3, 1])
    # another committee's vote, reported in testimony, is no roll call of this one's
    told = "She noted that this legislation was heard in the Judiciary Committee, and it passed with a 6-0-2 vote.\n"
    assert cm.from_text(text + told)["votes"] == cm.from_text(text)["votes"]


def test_an_amendment_spoken_of_after_the_do_pass_motion_is_not_its():
    # 2000 Senate Appropriations, SB1176 (the table's DP); 2003 Commerce, HB2403; 2019 Finance, HB2445 (the table's DPA)
    assert (
        C.recommendation(
            "Senator Cirillo moved SB 1176 be returned with a DO PASS recommendation. Senator Lopez affirmed that he would "
            "not be offering his amendment. The motion CARRIED with a roll call vote of 9-0-1"
        )
        == "DP"
    )
    assert (
        C.recommendation(
            "Senator Blendu moved HB 2403 be returned with a DO PASS recommendation. Senator Leff announced that the Martin "
            "amendment dated 3/18/03 at 4:57 p.m. will not be offered."
        )
        == "DP"
    )
    assert (
        C.recommendation(
            "Senator Cirillo moved HB 2011, HB 2049, HB 2123, HB 2128, and HB 2158 be returned with a DO PASS "
            "recommendation. Senator Rios said he would offer an amendment to HB 2049 on the Floor."
        )
        == "DP"
    )
    assert (
        C.recommendation(
            "Senator Livingston moved that the Committee return HB 2445 with a DO PASS recommendation. Senator Livingston "
            "recommended that the 8-line Mesnard amendment (Attachment E) be ADOPTED."
        )
        == "DPA"
    )
    assert C.recommendation("Senator Driggs moved HB 2721 be returned with an AS AMENDED. DO PASS recommendation.") == "DPA"


def test_the_clerks_misspellings_of_amended_are_amended():
    for spelt in ("AS AMEDED", "AS AMENED", "AS AMMENDED"):
        assert C.recommendation(f"Senator Bee moved SB 1390 be returned with an {spelt}, DO PASS recommendation.") == "DPA"
    assert C.recommendation("Senator Leach moved that SB 1037 AS AMEMDED be returned with a DO PASS recommendation.") == "DPA"


def test_the_disposition_table_settles_dp_against_dpa():
    # 2010 House Education: heading "DO PASS AMENDED", motion "do pass", table "DPA (8-1-1-0)"
    house = (
        "ARIZONA HOUSE OF REPRESENTATIVES COMMITTEE ON EDUCATION Minutes of Meeting Monday, February 8, 2010 "
        "Committee Action HB2613 – DPA (8-1-1-0) CONSIDERATION OF BILLS HB2613 – schools; reporting – DO PASS AMENDED "
        "Ms. Smith explained the amendment. Question was called on the motion that HB2613 do pass. The motion carried by "
        "a roll call vote of 8-1-1-0 (Attachment 3)."
    )
    (v,) = C.from_text(house)["votes"]
    assert v["recommendation"] == "DPA"
    # 2003 Senate Judiciary: the table's DP over an amendment spoken of after the motion; 2008 Senate NRRA: its DP over
    # "AS AMENDED"
    senate = (
        "ARIZONA STATE SENATE MINUTES OF COMMITTEE ON JUDICIARY Bill Number Disposition SB 1145 DP SB 1150 DP DATE: "
        "February 26, 2003 SB 1145 – courts; fees – DO PASS Senator Verschoor moved SB 1145 be returned with a DO PASS "
        "recommendation. Senator Miranda explained his 15-line amendment. The motion CARRIED with a roll call vote of "
        "7-0-1 (Attachment F). SB 1150 – fines – DO PASS Senator Blendu moved SB 1150 be returned with an AS AMENDED, "
        "DO PASS recommendation. The motion CARRIED with a roll call vote of 6-2-0 (Attachment G)."
    )
    first, second = C.from_text(senate)["votes"]
    assert (first["recommendation"], second["recommendation"]) == ("DP", "DP")
    assert second["notes"][-1].startswith("the motion reads DPA")


def test_a_heading_s_do_pass_amended_over_a_plain_do_pass_motion_without_a_table():
    # 2005 Senate Government, SB1413
    text = (
        "ARIZONA STATE SENATE MINUTES OF COMMITTEE ON GOVERNMENT DATE: February 17, 2005 SB 1413 – public records; "
        "exemption – DO PASS AMENDED Senator Gray moved the 3-line amendment be adopted. The motion CARRIED by a voice "
        "vote. Senator Gray moved SB 1413 be returned with a DO PASS recommendation. The motion CARRIED with a roll call "
        "vote of 5-2-0 (Attachment 2)."
    )
    (v,) = C.from_text(text)["votes"]
    assert v["recommendation"] == "DPA"


_SEN = "ARIZONA STATE SENATE MINUTES OF COMMITTEE ON {} Bill Number Disposition {} DATE: {} "


def test_a_bill_number_of_the_other_chamber_s_range_is_the_one_the_minutes_name():
    # 2001 Senate Appropriations: "HB 1581" under SB 1581's heading; House bills are numbered from 2000
    text = _SEN.format("APPROPRIATIONS", "SB 1581 DP", "April 11, 2001") + (
        "SB 1581 – state employees; health insurance – DO PASS Senator Bee moved HB 1581 be returned with a DO PASS "
        "recommendation. The motion CARRIED with a roll call vote of 12-0-0 (Attachment 3)."
    )
    (v,) = C.votes(text)
    assert v["bill"] == "SB1581" and v["notes"][0] == "the minutes print HB1581, no House bill's number"
    assert C.renumbered("HB1069", {"HB1069"}) == (None, "the minutes print HB1069, no House bill's number; left unset")
    assert C.renumbered("HB2069", set()) == ("HB2069", None)


def test_a_motion_naming_a_bill_voted_on_later_under_another_s_heading_is_the_heading_s():
    # 2022 Senate NREW: "moved HB 2406" under HB2129's heading, HB2406's own vote after it
    text = _SEN.format("NATURAL RESOURCES, ENERGY AND WATER", "HB 2129 DP HB 2406 DP", "March 9, 2022") + (
        "HB 2129 – groundwater; rules – DO PASS Senator Shope moved HB 2406 receive a DO PASS recommendation. The motion "
        "CARRIED with a roll call vote of 9-0-0 (Attachment 5). HB 2406 – water; augmentation – DO PASS Senator Shope "
        "moved HB 2406 receive a DO PASS recommendation. The motion CARRIED with a roll call vote of 9-0-0 (Attachment 6)."
    )
    first, second = C.votes(text)
    assert (first["bill"], second["bill"]) == ("HB2129", "HB2406")
    assert first["notes"] == ["the motion names HB2406"]


def test_one_motion_read_twice_is_one_vote_and_a_held_bill_takes_no_vote():
    # 2005 Senate Judiciary: SB1160's 7-1-0 read twice, the copy once moved to SB1151, which the table says HELD
    text = _SEN.format("JUDICIARY", "SB 1151 HELD SB 1160 DPA", "February 7, 2005") + (
        "SB 1160 – courts; jurors – DO PASS AMENDED Senator Martin moved that SB 1160 be returned with an AS AMENDED, "
        "DO PASS recommendation. SB 1151 – crimes; sentencing – HELD The motion CARRIED with a roll call vote of 7-1-0 "
        "(Attachment 4). The motion CARRIED with a roll call vote of 7-1-0."
    )
    (v,) = C.votes(text)
    assert v["bill"] == "SB1160" and v["counts"] == [7, 1, 0]
    # 2003 House Universities and Military: a motion on reconsideration names its own bill
    house = (
        "ARIZONA HOUSE OF REPRESENTATIVES COMMITTEE ON UNIVERSITIES Committee Action HB2385 – DP HB2465 – HELD "
        "CONSIDERATION OF BILLS HB2385 – tuition – DO PASS Vice-Chairman Mason moved that HB 2385 do pass. The motion "
        "carried by a roll call vote of 9-0-0-0 (Attachment 2). HB2465 – regents – HELD Vice-Chairman Mason moved that "
        "HB 2385 on reconsideration do pass. The motion carried by a roll call vote of 8-1-0-0 (Attachment 3)."
    )
    assert [v["bill"] for v in C.votes(house)] == ["HB2385", "HB2385"]


def test_a_roll_call_on_a_request_for_unanimous_consent_recommends_nothing():
    # 2012 Senate Natural Resources and Transportation
    text = _SEN.format("NATURAL RESOURCES AND TRANSPORTATION", "SB 1519 DP", "February 13, 2012") + (
        "SB 1519 – certificate of title – DO PASS Senator Allen moved SB 1519 be returned with a DO PASS recommendation. "
        "The motion CARRIED with a roll call vote of 6-0-0 (Attachment 7). SB 1313 – vehicles; towing – UNANIMOUS CONSENT "
        "NOT OBTAINED Senator Allen asked for unanimous consent to hear SB 1313. The request for unanimous consent FAILED "
        "by a roll call vote of 4-2-0 (Attachment 8)."
    )
    _, v = C.votes(text)
    assert (v["bill"], v["recommendation"]) == ("SB1313", None)


def test_a_motion_naming_a_bill_off_the_table_under_a_listed_bill_s_heading_is_the_heading_s():
    # 2002 Senate Judiciary: "HB 2195" under HB 2595's heading; the table lists HB2595, not HB2195
    text = _SEN.format("JUDICIARY", "HB 2192 DP HB 2595 DP", "April 16, 2002") + (
        "HB 2192 – courts – DO PASS Senator Bee moved HB 2192 be returned with a DO PASS recommendation. The motion "
        "CARRIED with a roll call vote of 7-0-1 (Attachment 1). HB 2595 – juries – DO PASS Senator Bee moved HB 2195 be "
        "returned with a DO PASS recommendation. The motion CARRIED with a roll call vote of 7-0-1 (Attachment 2)."
    )
    assert [v["bill"] for v in C.votes(text)] == ["HB2192", "HB2595"]


_ROSTER_2023 = """---
kind: "committees"
---

## House

| committee | role | name | captured |
|---|---|---|---|
| Appropriations | chair | David Livingston |  |
| Health & Human Services | chair | Steve Montenegro |  |
| Natural Resources, Energy & Water | chair | Gail Griffin |  |
| Appropriations Subcommittee on Budgetary Funding Formulas | chair | Matt Gress |  |
| Rules | chair | Travis Grantham |  |
| Ways & Means | chair | Justin Heap |  |
"""


def test_a_committee_s_name_is_the_session_roster_s_where_one_matches_clearly(tmp_path):
    root = tmp_path / "ars"
    d = root / "2023" / "56th-legislature-1st-regular-session"
    d.mkdir(parents=True)
    (d / "committees.md").write_text(_ROSTER_2023)
    roster = C.session_roster(root, "56th-legislature-1st-regular-session", 2023)
    assert C.roster_committee(["Ways And Means"], "house", roster) == "Ways & Means"
    assert C.roster_committee(["Committee On Finance"], "senate", roster) is None  # the chamber's names only
    assert C.roster_committee(["Approriations"], "house", roster) == "Appropriations"  # a file name's misspelling
    assert C.roster_committee(["Natural Rescources Energy And Water"], "house", roster) == "Natural Resources, Energy & Water"
    assert C.roster_committee(["Heath And Human Services"], "house", roster) == "Health & Human Services"
    assert C.roster_committee(["Rules Received Chief Clerks Office"], "house", roster) == "Rules"  # OCR of a stamp
    assert C.roster_committee(["Appropriations Subcommittee On Capital"], "house", roster) is None  # not Appropriations
    # the heading first ("022123 COMMITTEE ON RULES.pdf" is Appropriations' report), the file's name after it
    assert C.roster_committee(["Appropriations", "Rules"], "house", roster) == "Appropriations"
    assert C.roster_committee(["Educati On X", "Ways And Means"], "house", roster) == "Ways & Means"


def test_a_report_filed_twice_under_two_committees_names_is_one_committee_s_votes_once(tmp_path):
    import json

    folder, root = tmp_path / "minutes", tmp_path / "ars"
    d = root / "2023" / "56th-legislature-1st-regular-session"
    d.mkdir(parents=True)
    (d / "committees.md").write_text(_ROSTER_2023)
    folder.mkdir()
    vote = {"bill": "HB2538", "motion": "Committee Action table: HB2538 DP 9-5-1-0", "recommendation": "DP",
            "outcome": "carried", "counts": [9, 5, 1, 0], "ayes": 9, "nays": 5, "notes": []}  # fmt: skip
    recs = [
        {"pdf": f"data/pdf/56leg_1r/house/{name}", "url": f"https://www.azleg.gov/x/{name}", "chamber": "house",
         "date": "2023-02-20", "committee": head, **({"committee_file": file} if file else {}), "votes": [vote]}
        for name, head, file in [
            ("022023 COMMITTEE ON APPROPRIATIONS.pdf", "Appropriations", None),
            ("022123 COMMITTEE ON RULES.pdf", "Appropriations", "Rules"),
            ("022723 COMMITTEE ON APPRORIATIONS.pdf", "Approriations", None),
        ]
    ]  # fmt: skip
    recs[2]["date"] = "2023-02-27"
    (folder / "committee_votes.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs))
    C.write_sessions(folder, root)
    _, rows = C.load_session(d / C.OUT_NAME)
    assert [(r["date"], r["committee"], r["url"][-12:]) for r in rows] == [
        ("2023-02-20", "Appropriations", "PRIATIONS.pdf"[-12:]),
        ("2023-02-27", "Appropriations", "RIATIONS.pdf"),
    ]


def test_a_scanned_report_s_heading_names_its_committee_not_its_file_name(tmp_path, monkeypatch):
    import pymupdf

    # "022123 COMMITTEE ON RULES.pdf": Appropriations' report of February 20, 2023
    pdf = tmp_path / "56leg_1r" / "house" / "022123 COMMITTEE ON RULES.pdf"
    monkeypatch.setattr(C, "OCR_DIR", tmp_path / "ocr")
    C.ocr_path(pdf).parent.mkdir(parents=True)
    C.ocr_path(pdf).write_text(
        "ARIZONA HOUSE OF REPRESENTATIVES\nFifty-sixth Legislature - First Regular Session\nCOMMITTEE ON APPROPRIATIONS\n"
        "Report of Regular Meeting\nMonday, February 20, 2023\nCommittee Action\nBill Action Vote Attachments\n"
        "HB2538 DP 9-5-1-0 3,4\n"
    )
    monkeypatch.setattr(pymupdf, "open", lambda _p: [])
    got = C.from_pdf(pdf)
    assert (got["committee"], got["committee_file"], got["date"]) == ("Appropriations", "Rules", "2023-02-20")


def test_a_scanned_report_s_meeting_day_from_its_own_or_the_agenda_s_line_never_a_received_date():
    # 2025 House NREW: OCR garbles the report's day line; the agenda's "DATE Tuesday, February 11, 2025" is legible;
    # the first legible date (February 13, the day it was received) is not the meeting's
    ocr = (
        "ARIZONA HOUSE OF REPRESENTATIVES COMMITTEE ON NATURAL RESOURCES, ENERGY & WATER Report of Regular Meeting ; "
        "Tuesday ae 11, 2025 Committee Action HB2087 DPA 6-4-0-0 6,7,8 February 13, 2025 February 11, 2025 DATE "
        "Tuesday, February 11, 2025 ROOM HHR3 TIME 2:00 P.M."
    )
    assert C.from_text(ocr, ocr=True)["date"] == "2025-02-11"
    assert C.meeting("Report of Regular Meeting | Thursday, January 22, 2015 | House Hearing Room 1")["date"] == "2015-01-22"
    # 2023 House Government: "February |, 2023" on both lines; the received date (February 2) is not taken
    garbled = (
        "Report of Regular Meeting Wednesday, February |, 2023 MINUTES RECEIVED February 2, 2023 DATE Wednesday, February |, 2023"
    )
    assert C.from_text(garbled, ocr=True)["date"] is None
    assert C.from_text(garbled)["date"] == "2023-02-02"  # a text layer's first date, as before


def test_a_numbered_copy_beside_a_file_replaces_its_votes(tmp_path):
    import json

    # 2023 Senate NREW: "03302023 NREW (004).pdf", the same table, HB2022 7-0-0 where the first file prints 4-2-1
    folder, root = tmp_path / "minutes", tmp_path / "ars"
    d = root / "2023" / "56th-legislature-1st-regular-session"
    d.mkdir(parents=True)
    folder.mkdir()

    def rec(name, counts):
        vote = {"bill": "HB2022", "motion": "Senator Shope moved HB 2022 receive a DO PASS recommendation.",
                "recommendation": "DP", "outcome": "carried", "counts": counts, "ayes": counts[0], "nays": counts[1],
                "notes": []}  # fmt: skip
        return {"pdf": f"data/pdf/56leg_1r/senate/{name}", "url": f"https://www.azleg.gov/x/{name}", "chamber": "senate",
                "date": "2023-03-30", "committee": "Natural Resources, Energy And Water",
                "dispositions": {"HB2022": "DP"}, "votes": [vote]}  # fmt: skip

    recs = [rec("03302023 NREW.pdf", [4, 2, 1]), rec("03302023 NREW (004).pdf", [7, 0, 0])]
    (folder / "committee_votes.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs))
    C.write_sessions(folder, root)
    _, rows = C.load_session(d / C.OUT_NAME)
    assert [(r["counts"], r["notes"]) for r in rows] == [
        ("7-0-0", "from a corrected copy of 03302023 NREW.pdf, whose votes it replaces")
    ]


def test_a_day_printed_in_figures_under_the_date_label():
    from azlex_tools.journals import committee_minutes as cm

    # 49th 2nd R. (2010) Senate Veterans and Military Affairs, 011310 VMA.PDF's text layer
    text = "ARIZONA STATE SENATE 49TH LEGISLATURE MINUTES OF COMMITTEE ON VETERANS AND MILITARY AFFAIRS DATE: 01/13/2010 TIME: 1:30 P.M."
    assert cm.meeting(text)["date"] == "2010-01-13"
    assert cm.meeting("DATE: 13/45/2010")["date"] is None


# 2026 joint meeting of Senate Appropriations, Transportation and Technology and House Appropriations, April 28
# ("04282026 JOINT SENATE ATT AND HOUSE APPROP.pdf"): each chamber's members voted on its own bills, the list printed
# as "Senate Bills 1831, 1832, ... and 1846"
JOINT_2026 = (
    "ARIZONA STATE LEGISLATURE 57th LEGISLATURE SECOND REGULAR SESSION MINUTES OF SPECIAL JOINT MEETING SENATE "
    "COMMITTEE ON APPROPRIATIONS, TRANSPORTATION AND TECHNOLOGY AND HOUSE COMMITTEE ON APPROPRIATIONS DATE: April 28, "
    "2026 TIME: 10:00 A.M. CONSIDERATION OF BILLS "
    "SB 1846 – 2026-2027; transportation – DO PASS HB 4153 – 2026-2027; transportation. – DO PASS Luca Moldovan, House "
    "Transportation & Infrastructure Committee Research Analyst, explained SB 1846 and HB 4153. Representative "
    "Livingston offered comments. Senator Kavanagh moved that Senate Bills 1831, 1832, 1833, 1834, 1835, 1836, 1837, "
    "1838, 1839, 1840, 1841, 1842, 1843, 1844, 1845 and 1846 be grouped together and considered in a single mass "
    "recommendation motion. The motion CARRIED by voice vote. Representative Gress moved that House Bills 4138, 4139, "
    "4140, 4141, 4142, 4143, 4144, 4145, 4146, 4147, 4148, 4149, 4150, 4151, 4152 and 4153 be grouped together and "
    "considered in a single mass recommendation motion. The motion CARRIED by voice vote. Senator Kavanagh moved "
    "Senate Bills 1831, 1832, 1833, 1834, 1835, 1836, 1837, 1838, 1839, 1840, 1841, 1842, 1843, 1844, 1845 and 1846 "
    "with a DO PASS recommendation. The motion CARRIED with a roll call vote of 6-4-0 (Attachment 1). Senators "
    "Alston, Epstein, Kuby, Leach, Finchem and Kavanagh explained their votes. Representative Gress moved House Bills "
    "4138, 4139, 4140, 4141, 4142, 4143, 4144, 4145, 4146, 4147, 4148, 4149, 4150, 4151, 4152 and 4153 with a DO PASS "
    "recommendation. The motion CARRIED with a roll call vote of 11-7-0-0 (Attachment 2). Representatives Austin, "
    "Blattman, Diaz explained their votes."
)


def test_a_joint_meetings_roll_calls_on_bill_lists_go_on_each_bill_and_the_movers_chamber():
    got = C.from_text(JOINT_2026)["votes"]
    senate = [v for v in got if v["counts"] == [6, 4, 0]]
    house = [v for v in got if v["counts"] == [11, 7, 0, 0]]
    assert [v["bill"] for v in senate] == [f"SB{n}" for n in range(1831, 1847)]
    assert [v["bill"] for v in house] == [f"HB{n}" for n in range(4138, 4154)]
    assert {v["chamber"] for v in senate} == {"senate"} and {v["chamber"] for v in house} == {"house"}
    assert {v["recommendation"] for v in got} == {"DP"} and len(got) == 32


def test_a_house_vote_in_a_joint_meeting_is_the_houses():
    # 2026-01-14 joint meeting of Senate Finance and House Ways & Means: HB 2153's vote was the House members'
    text = (
        "MINUTES OF SPECIAL JOINT MEETING OF THE SENATE COMMITTEE ON FINANCE AND HOUSE COMMITTEE ON WAYS & MEANS DATE: "
        "January 14, 2026 HB 2153 – property tax; exemption – DO PASS Representative Kupper moved HB 2153 be returned "
        "with a DO PASS recommendation. The motion CARRIED with a roll call vote of 5-4-0 (Attachment 3)."
    )
    (v,) = C.from_text(text)["votes"]
    assert (v["bill"], v["chamber"]) == ("HB2153", "house")
    # not a joint meeting: no chamber of the vote's own (the file's folder decides)
    plain = text.replace("SPECIAL JOINT MEETING OF THE SENATE COMMITTEE ON FINANCE AND HOUSE ", "")
    assert "chamber" not in C.from_text(plain)["votes"][0]


def test_a_motion_on_the_following_bills_is_each_bills_vote():
    # 2000 Senate Appropriations, February 9 ("0209APPROP.PDF"): one roll call on the bills read after the motion
    text = (
        "ARIZONA STATE SENATE MINUTES OF COMMITTEE ON APPROPRIATIONS DATE: February 9, 2000 Senator Cirillo moved the "
        "following bills be returned with a DO PASS recommendation. Bills were read with their short titles: SB 1016 - "
        "appropriation; World War II memorial.. - DO PASS SB 1035 - appropriation; resin bush eradication. - DO PAS "
        "SB 1079 - appropriation; NAU science building - DO PASS SB 1363 - shooting range and firearm safety - DO PASS "
        "The motion CARRIED with a roll call vote of 14-0-0 (Attachment D)."
    )
    got = C.votes(text)
    assert [v["bill"] for v in got] == ["SB1016", "SB1035", "SB1079", "SB1363"]
    assert {tuple(v["counts"]) for v in got} == {(14, 0, 0)}


def test_a_joint_meetings_house_vote_is_written_as_the_houses(tmp_path):
    import json

    folder, root = tmp_path / "minutes", tmp_path / "ars"
    (root / "2026" / "57th-legislature-2nd-regular-session").mkdir(parents=True)
    folder.mkdir()
    got = C.from_text(JOINT_2026)
    rec = {
        "pdf": str(folder / "pdf" / "57leg_2r" / "senate" / "04282026 JOINT SENATE ATT AND HOUSE APPROP.pdf"),
        "url": "u", "wayback_url": None, **{k: got[k] for k in ("committee", "date")}, "chamber": "senate",
        "votes": got["votes"],
    }  # fmt: skip
    (folder / "committee_votes.jsonl").write_text(json.dumps(rec) + "\n")
    C.write_sessions(folder, root)
    _, rows = C.load_session(root / "2026" / "57th-legislature-2nd-regular-session" / C.OUT_NAME)
    assert {(r["bill"][:2], r["chamber"]) for r in rows} == {("SB", "senate"), ("HB", "house")}


def test_a_call_for_the_vote_on_a_bill_names_the_votes_bill():
    # 2026 Senate Natural Resources, March 24 ("03242026 NR.pdf"): HB 2055's vote on reconsideration, not HB 2755's
    text = (
        "ARIZONA STATE SENATE MINUTES OF COMMITTEE ON NATURAL RESOURCES DATE: March 24, 2026 HB 2755 – state land use; "
        "highest; best – DO PASS AMENDED Sandy Bahr, Director, Sierra Club Grand Canyon Chapter, testified in opposition "
        "to HB 2755. Senator Dunn moved that HB 2755 receive a DO PASS recommendation. Senator Dunn moved the 18-page "
        "Dunn amendment to HB 2755 dated 03/23/2026 at 3:47 p.m. (Attachment G) be ADOPTED. The motion CARRIED by voice "
        "vote. Senator Dunn moved that HB 2755 as AMENDED receive a DO PASS recommendation. The motion CARRIED with a "
        "roll call vote of 5-3-0 (Attachment 16). Senators Sundareshan and Dunn explained their votes. HB 2055 – "
        "brackish groundwater; recovery program – DO PASS Senator Shope moved the Committee RECONSIDER the action "
        "whereby it failed to pass HB 2055. The motion CARRIED by voice vote. Senator Shope called for the vote on "
        "HB 2055 with a DO PASS reccomendation. The motion CARRIED with a roll call vote of 5-3-0 (Attachment 17). "
        "HB 2150 – continuation; state land department – DO PASS"
    )
    a, b = C.votes(text)
    assert (a["bill"], a["recommendation"]) == ("HB2755", "DPA")
    assert (b["bill"], b["recommendation"], b["counts"]) == ("HB2055", "DP", [5, 3, 0])
    assert b["motion"] == "Senator Shope called for the vote on HB 2055 with a DO PASS reccomendation."
    # a call naming the open motion's own bill changes nothing
    same = "Senator Kerr moved SB 1146 be returned with a DO PASS recommendation. Senator Kerr called for the vote on SB 1146. The motion CARRIED with a roll call vote of 9-0-0."
    (v,) = C.votes(same)
    assert v["motion"].startswith("Senator Kerr moved SB 1146")


def test_a_call_for_the_vote_to_adopt_an_amendment_makes_the_roll_call_the_amendments():
    """2015 Senate FMFR, SCM 1005: the 3-4 roll call is the Ableser amendment's (failed), not the do-pass moved before
    it; the do-pass carried 4-3 on its own call."""
    text = (
        "CONSIDERATION OF BILLS \n \nSCM 1005 – proposing regulation freedom amendment; Congress – DO PASS  \n \n"
        "Senator Farnsworth moved SCM 1005 be returned with a DO PASS \nrecommendation. \n \n"
        "Senator Ableser moved the 6-line Ableser amendment dated 01/26/15 at 3:08 p.m. \n(Attachment C) be ADOPTED.  \n \n"
        "The Committee discussed the Ableser amendment. \n \n"
        "Senator Burges called for a vote on the motion to adopt the Ableser amendment. \n"
        "The motion FAILED by voice vote. A roll call vote was requested. The motion \n"
        "FAILED with a roll call vote of 3-4-0 (Attachment 1). \n \n"
        "Senators Barto, Farnsworth and Burges explained their votes. \n \n"
        "Senator Burges called for a vote on the motion to return SCM 1005 with a DO PASS recommendation. "
        "The motion CARRIED with a roll call vote of 4-3-0 (Attachment 2). \n"
    )
    first, second = C.votes(text)
    assert first["bill"] == "SCM1005" and first["counts"] == [3, 4, 0] and first["outcome"] == "failed"
    assert first["recommendation"] is None and first["mover"] == "Ableser"
    assert "Ableser amendment" in first["motion"] and "DO PASS" not in first["motion"]
    assert second["recommendation"] == "DP" and second["counts"] == [4, 3, 0] and second["outcome"] == "carried"
