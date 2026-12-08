from azlex_tools.bill_status import bill_status_summaries as b


def test_the_title_and_never_the_committee():
    house = "__X__ For Committee on ++ COMMERCE ++\nAbstract for HB 2001\n(unordered goods; negative checkoff prohibition)\n"
    assert b.title_of(house) == "unordered goods; negative checkoff prohibition"
    # a marked phrase with no bill's heading is not taken as the title
    assert b.title_of("__X__ For Committee on ++ APPROPRIATIONS ++\n++ Arizona Blue Book ++\nHB 2001 provides") is None
    assert b.title_of("FACT SHEET FOR S.B. 1001\n++ summoning jurors: judicial\ndistricts Purpose ++") == (
        "summoning jurors: judicial districts"
    )


def test_the_senate_s_title_follows_the_bill_s_heading_not_the_committee_cell_or_a_label():
    """Real heads, 1997-2006 (s.2575.fin.htm, s.2268c.fin.htm, s.1004fs.doc.htm, s.1209hea_caucus&floor.doc.htm)."""
    t = b.title_of
    assert t("Assigned to ++ GES & FIN ++FOR COMMITTEE\nARIZONA STATE SENATE\nPhoenix, Arizona\nFACT SHEET FOR H.B. 2575\n"
             "++ theme parks; infrastructure revenue sources Purpose ++\nEstablishes") == "theme parks; infrastructure revenue sources"  # fmt: skip
    assert t("Assigned to ++ FIN ++FOR COMMITTEE\n++ CORRECTED ++\nFACT SHEET FOR H.B. 2268\n"
             "++ child care; unemployed parent credit Purpose ++\nCreates") == "child care; unemployed parent credit"  # fmt: skip
    assert t("Assigned to ++ FIN ++FOR COMMITTEE\nFACT SHEET FOR S.B. 1059\n++ county in lieu sales tax\n Purpose:\n++ Subject"
             ) == "county in lieu sales tax"  # fmt: skip
    assert t("Assigned to FS FOR\nCOMMITTEE\nFACT SHEET FOR S.B. 1004\n FOR\nCOMMITTEE\n++ adult adoption ++\nPurpose") == (
        "adult adoption"
    )
    assert t("FACT SHEET FOR S.B. 1209\n++ REVISED ++\nAHCCCS; healthcare group\n++ Purpose ++") == "AHCCCS; healthcare group"
    assert t("REVISED\nFACT SHEET FOR 1353\n++covered loans ++\nPurpose") == "covered loans"
    assert t("FACT SHEET FOR H.B. 2001/S.B. 1002\n++ omnibus budget reconciliation; public finances Purpose ++") == (
        "omnibus budget reconciliation; public finances"
    )
    assert t("FACT SHEET FOR S.B. 1120\n++\ntechnical correction; food control\n(NOW: education; financing) Purpose ++") == (
        "technical correction; food control"
    )


def test_a_senate_memo_s_title_is_the_one_its_subject_prints():
    t = b.title_of
    assert t("DATE: March 2, 1998\nRe: ++ Strike Everything Amendment to S.B. 1193 (school resources; technical correction) "
             "Purpose\n++\nCreates") == "school resources; technical correction"  # fmt: skip
    assert t("SUBJECT: ++H.B. 2321 - JPs; qualifications; training\n++\nPurpose") == "JPs; qualifications; training"
    assert t("SUBJECT: ++Strike everything\namendment to S.B. 1440 collective bargaining; ++\n ++public safety\nemployees \n ++"
             "\nPurpose") == "collective bargaining; public safety employees"  # fmt: skip
    assert t("SUBJECT: ++Strike Everything Amendment to S.B. 1409, relating to full-day\nkindergarten; expansion______") == (
        "full-day kindergarten; expansion"
    )
    # a subject with no title: none, never the subject's words
    assert t("DATE: March 5, 2003\nSUBJECT: ++Strike Everything\nAmendment to S.B. 1291 \n++\n \n++Purpose++\nCreates") is None
    assert t("Re: ++ Strike-everything Amendment to S.B. 1177 Adopted by the Senate Finance Committee Purpose ++") is None
    # "subject" in the text is not a memo's subject line
    assert t("specifies that the members are\nsubject to the county travel policy (H.B. 2602).") is None


def test_the_house_s_title_lies_between_the_bill_s_heading_and_its_sponsors():
    t = b.title_of
    assert t("_X___ For Committee on ++ APPROPRIATIONS ++\n_____ For Caucus and COW\n___\nBill Summary for HB 2098\n"
             "military airports; baseline study\nSponsors: McGrath, Burns") == "military airports; baseline study"  # fmt: skip
    assert t("BILL SUMMARY FOR HB 2485\nuniversities; eminent scholars fund\nIntroduced by: Gardner") == (
        "universities; eminent scholars fund"
    )
    assert t("Summary for House Bill 2084\nshort title: appropriation; peace officers' training\nSponsors: Smith") == (
        "appropriation; peace officers' training"
    )
    assert t("Abstract for HB 2254\n(\nbrownfields; redevelopment incentives\n)\nNOW: emission inspections\nSponsors: Allen") == (
        "brownfields; redevelopment incentives"
    )
    assert (
        t("Bill Summary for SB 1103\nhealth insurance; state employees\nSB 1103 modifies") == "health insurance; state employees"
    )
    assert t("Abstract for HB 2528\n(short title\nSponsors: Nichols") is None
    assert t("House of Representatives\nSB\n1436\nstate budget cycles\nSponsors: Senators Solomon; Valadez\nDPA\n"
             "++Current Status ++\nSB 1436 was amended") == "state budget cycles"  # fmt: skip
    assert t(
        "House of Representatives\nHB\n2584\nstate construction projects;\nbonds; insurance.\nSponsors: Representatives"
    ) == ("state construction projects; bonds; insurance")
    assert t("++ CORRECTED ++\nHouse of Representatives\nHB\n2658\n~~ surplus lines insurance;\ntechnical correction ~~\n"
             "(now: tobacco products; unsolicited delivery)\nSponsors: Groscost") == "surplus lines insurance; technical correction"  # fmt: skip
    assert t("House of Representatives\nSB\n1145\n(now: vital records\nelectronic sytems fund)\nSponsors: Senator Gerard") == (
        "vital records electronic sytems fund"
    )
    assert t("House of\nRepresentatives\nSB 1239\ntaxation; data processing equipment fund\nSponsor: Senator Martin") == (
        "taxation; data processing equipment fund"
    )
    assert t("House of Representatives\nREVISED REVISED REVISED\nSB\n1486\n~~ capital indigent defense;\nappropriations ~~\n"
             "Sponsors: Senators Richardson") == "capital indigent defense; appropriations"  # fmt: skip
    assert t("House of Representatives\nHB\n2001\nFourth Special Session\nIndian gaming; revenue sharing\nSponsors: May") == (
        "Indian gaming; revenue sharing"
    )


def test_a_file_name_s_stage_and_date():
    assert b._stage(".com") == ("com", None)
    assert b._stage("_04-09-05_astransmittedtogovernor") == ("astransmittedtogovernor", "2005-04-09")


def test_the_list_only_call_returns_no_bytes():
    import json
    import sqlite3
    import zlib

    from azlex_mcp import store
    from azlex_tools import index

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute(next(x for x in index.SCHEMA.split(";") if "CREATE TABLE bill_summaries" in x))
    con.execute("INSERT INTO bill_summaries (session_slug, year, bill, chamber, stage, body_z, chars) VALUES"
                " ('45th-legislature-1st-regular-session', 2001, 'SB1001', 'senate', 'jud', ?, 4)", (zlib.compress(b"text"),))  # fmt: skip
    r = store.get_bill_summaries(con, "SB1001", 2001, text=False)
    json.dumps(r)  # no bytes left in a row
    assert "text" not in r["result"][0] and "body_z" not in r["result"][0]


def test_a_senate_sheet_s_measure_from_its_name():
    """The Senate's sheets name a measure by its number and print the type after it; real names, 1997-2001."""
    m = b.measure_of
    assert m("2001", ".hjr") == ("HJR2001", "")
    assert m("2006", ".hcm") == ("HCM2006", "")
    assert m("2002", "hcm.ges") == ("HCM2002", ".ges")
    assert m("2002", "hcr.fin") == ("HCR2002", ".fin")
    assert m("2007", "_hcm_jud") == ("HCM2007", "_jud")
    assert m("2001", "hcmed") == ("HCM2001", "ed")
    assert m("2010", "hcrfin") == ("HCR2010", "fin")
    assert m("2007", "hcmc.ed") == ("HCM2007", "c.ed")
    assert m("2006", "hcmr.jud") == ("HCM2006", "r.jud")
    assert m("1001", "sm-c.gr") == ("SM1001", "-c.gr")
    assert m("1001", "sr_strikermemo") == ("SR1001", "_strikermemo")
    assert m("1004", "scr ges corrected") == ("SCR1004", " ges corrected")
    assert m("1001", "scmnrae_revised") == ("SCM1001", "nrae_revised")
    assert m("1014", "fr.scr") == ("SCR1014", "fr")
    # no type: the chamber's bill, never a committee or a revision read as one
    assert m("2001", "ed") == ("HB2001", "ed")
    assert m("2002", "r.ed") == ("HB2002", "r.ed")
    assert m("2002", "hea_revised") == ("HB2002", "hea_revised")
    assert m("2002", "health") == ("HB2002", "health")
    assert m("1001", "str.ed") == ("SB1001", "str.ed")
    assert m("1001", "ss1.app") == ("SB1001", "ss1.app")
    assert m("1001", "jud") == ("SB1001", "jud")


def test_a_senate_sheet_s_measure_from_its_head():
    head = "STRIKE EVERYTHING MEMORANDUM H.C.M. 2003 Page A RIZONA S TATE S ENATE RESEARCH STAFF"
    assert b.measure_of("2003", "str.ges", head) == ("HCM2003", "str.ges")
    slip = "Assigned to HEA & APPROP AS PASSED BY THE SENATE ARIZONA STATE SENATE FACT SHEET FOR S.B. 2585 ++ AHCCCS"
    assert b.measure_of("2585", "hea_aspassedbysenate", slip) == ("HB2585", "hea_aspassedbysenate")
    assert b.measure_of("1013", "str.ed", "Re: ++ Strike-everything amendment to S.C.R. 1013") == ("SCR1013", "str.ed")


def test_read_session_labels_the_measure_and_drops_the_type_from_the_stage(tmp_path):
    d = tmp_path / "44leg_1R" / "summary"
    d.mkdir(parents=True)
    body = "<p>Assigned to ++ FIN ++ FOR COMMITTEE ARIZONA STATE SENATE FACT SHEET FOR H.C.R. 2002 ++ residential property tax; valuation limitation Purpose ++</p>"  # fmt: skip
    (d / "s.2002hcr.fin.htm").write_text(body)
    (d / "s.2002hea.htm").write_text(body.replace("H.C.R.", "H.B.").replace("FIN", "HEA"))
    (d / "h.hb 2610_1-25-00_natural_resources.doc.htm").write_text(body.replace("H.C.R. 2002", "H.B. 2610"))
    rows = {r["file"]: r for r in b.read_session(d.parent, {})}
    assert (rows["s.2002hcr.fin.htm"]["bill"], rows["s.2002hcr.fin.htm"]["stage"]) == ("HCR2002", "fin")
    assert (rows["s.2002hea.htm"]["bill"], rows["s.2002hea.htm"]["stage"]) == ("HB2002", "hea")
    assert rows["h.hb 2610_1-25-00_natural_resources.doc.htm"]["bill"] == "HB2610"
