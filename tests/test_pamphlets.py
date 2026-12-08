"""The publicity pamphlets (Arizona Memory node 255744): the pamphlet's facts from its manifest row, the measures and
parts read from the pages' headings, the sections a measure's printed text changes, the index's rows (the measure
text kept as the law put to the voters, the rest held back for an in-copyright scan) and the two tools, over excerpts
of the 1998 and 2024 pamphlets (tests/fixtures/pamphlets)."""

import sqlite3
from pathlib import Path

import pytest

from azlex_mcp import server, store
from azlex_tools import index
from azlex_tools.elections import pamphlets as pm

FIX = Path(__file__).parent / "fixtures" / "pamphlets"


def _pages(node: str) -> list[str]:
    return [p.read_text() for p in sorted((FIX / "ocr" / node).glob("p*.txt"))]


def test_a_manifest_row_gives_the_election_language_and_role():
    rows = {r["node_id"]: pm.pamphlet_facts(r) for r in pm.read_manifest(FIX / pm.MANIFEST)}
    assert (rows["328013"].year, rows["328013"].kind, rows["328013"].language, rows["328013"].role) == (
        2024, "general", "en", "pamphlet")  # fmt: skip
    assert rows["102836"].role == "large print"
    assert rows["321821"].role == "index"  # "1938-1950 ... index of Constitutional amendments"
    assert rows["102869"].role == "sample ballot" and rows["102869"].language == "es"
    assert rows["328016"].language == "es"  # the "Folletos de Publicidad" subcollection
    assert all(pm.in_copyright(p.rights) for p in rows.values())  # "IN COPYRIGHT- AZGOVDOC"
    assert not pm.in_copyright("No Copyright - United States")
    assert pm.election_label(1950, "special") == "1950 Special"


def test_the_measure_text_is_kept_and_the_commentary_held_back():
    held = "IN COPYRIGHT- AZGOVDOC"
    assert pm.release_reason(held, "text", "en") == "enacted text"
    assert pm.release_reason(held, "text", "es") is None  # a translation, not the law
    for part in ("analysis", "fiscal_impact", "council_arguments_for", "arguments_against", "ballot_format"):
        assert pm.release_reason(held, part, "en") is None
    assert pm.release_reason("No Copyright - United States", "analysis", "en") == "rights allow"
    assert pm.release_reason(held, "analysis", "en", release_all=True) == "local build"


def test_the_text_layer_unless_the_ocr_reads_clearly_better():
    assert pm.choose("PROPOSITION 311 OFFICIAL TITLE", "PR0P0S1T10N 3l1 0FF1C1AL T1TLE")[1] == "pdf text layer"
    assert pm.choose("g7 #k ;; 0x1 =qq lk2 %% @@ 9fj", "Be it enacted by the People of the State of Arizona")[1] == "ocr"
    assert pm.choose("", "Section 1. In title 16, chapter 6, add the following article:")[1] == "ocr"


def test_2024_prop_311_parts_and_pages():
    m = pm.measures(_pages("328013"))[311]  # "311 PROPOSITION" side tab, the text with no heading of its own
    ranges = {k: p.page_range for k, p in m.parts.items()}
    assert ranges == {"text": (1, 1), "analysis": (2, 2), "arguments_for": (3, 3), "arguments_against": (4, 4),
                      "ballot_format": (5, 5)}  # fmt: skip
    assert m.arguments("for") == 2  # two "Sponsored by Back the Blue" lines
    assert m.arguments("against") is None  # signed by a person, no sponsor line: not guessed
    # the titles the ballot format prints, kept there and read from it
    assert (m.official_title() or "").startswith("AMENDING TITLE 12, CHAPTER 1, ARTICLE 1, ARIZONA REVISED STATUTES")
    assert (m.descriptive_title() or "").startswith("REQUIRES THE STATE TO PAY $250,000")
    assert "OFFICIAL TITLE" not in "".join(m.parts.get("official_title", pm.Part()).lines)
    assert (pm.summary(m.parts["analysis"].text) or "").startswith("Proposition 311 would establish")


def test_1998_none_received_and_a_heading_printed_twice():
    ms = pm.measures(_pages("102838"))
    assert ms[100].arguments("for") == 1  # "ARGUMENT “FOR” PROPOSITION 100" then its own heading again
    assert ms[100].arguments("against") == 0  # "The Secretary of State did not receive arguments against ..."
    # Prop 200: the official title, then the text from its enacting clause
    assert ms[200].official_title() == "AN INITIATIVE MEASURE CITIZENS CLEAN ELECTIONS ACT N"
    assert ms[200].parts["text"].text.startswith("Be it enacted by the voters")


def test_sections_a_measure_s_printed_text_changes():
    got = {(c.section, c.action) for c in pm.section_changes(pm.measures(_pages("328013"))[311].parts["text"])}
    assert {("12-116.12", "add"), ("12-116.12", "repeal"), ("13-1204", "amend")} <= got
    # "In title 16, chapter 6, add the following article:" (1998 Prop 200): its headings are sections added
    added = pm.section_changes(pm.measures(_pages("102838"))[200].parts["text"])
    assert [(c.section, c.action, c.heading) for c in added] == [("16-940", "add", "FINDINGS AND DECLARATIONS")]


@pytest.fixture
def built(tmp_path, monkeypatch):
    monkeypatch.delenv(pm.TEXT_ENV, raising=False)
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.executemany(
        "INSERT INTO ballot_measures (session_slug, year, number, election, yes, no, passed, kind) VALUES (?,?,?,?,?,?,?,?)",
        [("57th-legislature-1st-regular-session", 2025, 311, "2024 General", 1, 0, 1, "referendum, referred by the Legislature"),
         ("44th-legislature-1st-regular-session", 1999, 200, "1998 General", 481963, 459373, 1, "initiative")],
    )  # fmt: skip
    con.execute(
        "INSERT INTO acts (id, session_slug, year, kind, chapter, path, title_text) VALUES (16466,"
        " '44th-legislature-1st-regular-session', 1999, 'measure', 'PROP-200', 'x/prop-200', 'CITIZENS CLEAN ELECTIONS ACT')"
    )
    stats = index.index_pamphlets(con, lambda *_: None, manifest=FIX / pm.MANIFEST, files=tmp_path / "none",
                                  ocr_root=FIX / "ocr", cache=tmp_path / "cache")  # fmt: skip
    return con, stats


def test_the_index_keeps_the_measure_text_and_holds_the_rest_back(built):
    con, stats = built
    assert stats["pamphlets"] == 6 and stats["commentary held back (in copyright)"] == 6
    m = con.execute("SELECT * FROM pamphlet_measures WHERE year = 2024 AND number = 311").fetchone()
    assert (m["ballot_measure_year"], m["is_primary"], m["arguments_for"]) == (2025, 1, 2)
    assert m["descriptive_title"].startswith("REQUIRES THE STATE") and m["analysis_summary"] is None
    p200 = con.execute("SELECT * FROM pamphlet_measures WHERE year = 1998 AND number = 200").fetchone()
    assert (p200["act_id"], p200["act_link"], p200["act_changes"]) == (16466, "as printed", 0)
    kept = {(r[0], r[1]) for r in con.execute("SELECT part, released_as FROM pamphlet_parts WHERE body_z IS NOT NULL")}
    assert kept == {("text", "enacted text")}
    assert con.execute("SELECT COUNT(*) FROM pamphlet_parts WHERE body_z IS NULL AND released_as IS NOT NULL").fetchone()[0] == 0
    secs = con.execute("SELECT COUNT(*), SUM(body_z IS NOT NULL) FROM pamphlet_measure_sections WHERE chars").fetchone()
    assert secs[0] > 0 and secs[0] == secs[1]  # each section read has its text, the measure's
    assert con.execute("SELECT source FROM pamphlet_measure_sections LIMIT 1").fetchone()[0] == "pamphlet"
    assert stats["sections with text"] == secs[1]
    assert {r[0] for r in con.execute("SELECT text_released FROM pamphlets WHERE language = 'en' AND role = 'pamphlet'")} == {1}


def test_a_local_build_may_keep_the_text(tmp_path, monkeypatch):
    monkeypatch.setenv(pm.TEXT_ENV, "all")
    con = sqlite3.connect(":memory:")
    con.executescript(index.SCHEMA)
    index.index_pamphlets(con, lambda *_: None, manifest=FIX / pm.MANIFEST, files=tmp_path / "none",
                          ocr_root=FIX / "ocr", cache=tmp_path / "cache")  # fmt: skip
    assert con.execute("SELECT COUNT(*) FROM pamphlet_parts WHERE part = 'analysis' AND body_z IS NOT NULL").fetchone()[0]
    assert {r[0] for r in con.execute("SELECT released_as FROM pamphlet_parts WHERE body_z IS NOT NULL")} == {"local build"}
    assert con.execute("SELECT analysis_summary FROM pamphlet_measures WHERE number = 311").fetchone()[0]


def test_get_ballot_measures_adds_the_pamphlet_only_when_asked(built):
    con, _ = built
    plain = store.get_ballot_measures(con, 2024, 311)
    assert "pamphlet" not in plain["result"]["measures"][0]
    got = store.get_ballot_measures(con, 2024, 311, include_pamphlet=True)
    block = got["result"]["measures"][0]["pamphlet"]
    assert block["node_id"] == "328013" and block["arguments_for"] == 2
    assert block["text_released"] is True and block["text_released_parts"] == ["text"]
    assert "SENATE CONCURRENT RESOLUTION 1006" in block["text"] and block["analysis_summary"] is None
    said = next(c["text"] for c in got["caveats"] if c["code"] == "text_not_released")
    assert said.startswith("The pamphlets' measure text is given because it is the law put to the voters.")
    assert "Legislative Council's analysis, the arguments for and against and the ballot format are held back" in said
    assert all("`" not in c["text"] for c in got["caveats"])  # caveats in words
    short = store.get_ballot_measures(con, 2024, 311, include_pamphlet=True, max_chars=200)
    block = short["result"]["measures"][0]["pamphlet"]
    assert len(block["text"]) <= 201 and block["text_truncated"] is True


def test_get_pamphlet_lists_an_election_and_gives_a_measure(built):
    con, _ = built
    listed = store.get_pamphlet(con, 2024)
    assert [m["number"] for m in listed["result"]["pamphlets"][0]["measures"]] == [311]
    one = store.get_pamphlet(con, "1998", 200)["result"]
    assert one["ballot_measure"]["passed"] is True and one["act"]["changes"] == 0
    assert [s["section"] for s in one["sections"]] == ["16-940"] and one["sections"][0]["text"]
    assert one["pamphlet"]["text_released_parts"] == ["text"]
    texts = {p["part"]: "text" in p for p in store.get_pamphlet(con, 2024, 311)["result"]["parts"]}
    assert texts == {"text": True, "analysis": False, "arguments_for": False, "arguments_against": False,
                     "ballot_format": False}  # fmt: skip
    only = store.get_pamphlet(con, 2024, 311, part="ballot_format")["result"]
    assert [p["part"] for p in only["parts"]] == ["ballot_format"] and "sections" not in only
    said = next(c["text"] for c in store.get_pamphlet(con, 2024, 311, part="ballot_format")["caveats"]
                if c["code"] == "text_not_released")  # fmt: skip
    assert "The ballot format is held back" in said
    assert not {c["code"] for c in store.get_pamphlet(con, 2024, 311, part="text")["caveats"]} & {"text_not_released"}
    assert store.get_pamphlet(con, 2024, 311, part="nonsense")["caveats"][0]["code"] == "not_found"
    assert store.get_pamphlet(con, "2024", 999)["result"] is None
    es = store.get_pamphlet(con, 2024, language="es")
    assert es["result"]["pamphlets"][0]["node_id"] == "328016"
    assert es["result"]["pamphlets"][0]["text_released_parts"] == []
    said = next(c["text"] for c in es["caveats"] if c["code"] == "text_not_released")
    assert said.startswith("The pamphlets' text is not given") and "translation, not the law" in said


def test_the_server_exposes_the_tool():
    import inspect

    assert list(inspect.signature(server.get_pamphlet).parameters) == ["year", "number", "part", "max_chars", "language"]
    sig = inspect.signature(server.get_ballot_measures).parameters
    assert sig["include_pamphlet"].default is False


def test_the_synthetic_index_has_the_pamphlets(synthetic_index):
    """tests/conftest.py's synthetic index (and so azlex-web's e2e tests) holds the six manifest rows, the 1998 and
    2024 excerpts' measures, and 2024's Prop 311 linked to its ballot measure, with the measure text kept and the
    other parts' text held back."""
    stats = synthetic_index[1]["pamphlets"]
    assert stats["pamphlets"] == 6 and stats["commentary held back (in copyright)"] == 6
    assert stats["measures"] == 3 and stats["measures linked to a ballot measure"] == 1
    con = store.open_db(synthetic_index[0])
    got = [tuple(r) for r in con.execute("SELECT year, number, ballot_measure_year FROM pamphlet_measures ORDER BY year, number")]
    assert got == [(1998, 100, None), (1998, 200, None), (2024, 311, 2025)]
    with_text = {r[0] for r in con.execute("SELECT part FROM pamphlet_parts WHERE body_z IS NOT NULL")}
    assert with_text == {"text"}  # the measure text, the others none
    block = store.get_ballot_measures(con, 2024, 311, include_pamphlet=True)["result"]["measures"][0]["pamphlet"]
    assert block["node_id"] == "328013" and block["arguments_for"] == 2 and block["text_released"] is True
    one = store.get_pamphlet(con, 2024, 311)["result"]
    assert [p["part"] for p in one["parts"]] == ["text", "analysis", "arguments_for", "arguments_against", "ballot_format"]
    assert [p["part"] for p in one["parts"] if "text" in p] == ["text"]
    assert one["ballot_measure"]["passed"] is True


def test_a_notice_beside_the_number_says_a_measure_was_not_on_the_ballot():
    # 2000's large print, p. 4 (node 339502); 2022's pamphlet, p. 134 (node 255614); not an argument or a sample ballot
    pages = [
        "Ballot Format \n147\nProposition 107 - (This proposition was removed from the ballot)\nPage 148 through 195"
        " were deleted from this pamphlet.\nProposition 201 (did not qualify for the ballot)\n",
        "Proposition 210 was removed from the General Election \nBallot by the Arizona Supreme Court and will not"
        " appear on \nthe November 8, 2022 ...\nNotice: Proposition 210 has been \nremoved from the 2022 General \n"
        "Election Ballot",
        "They worked hard to try to keep this initiative off the ballot.\nPROPOSITION 210 *LITIGATION PENDING*\nYES",
    ]
    assert pm.off_ballot(pages) == {
        107: ("This proposition was removed from the ballot", 1),
        201: ("Did not qualify for the ballot", 1),
        210: ("Removed from the General Election Ballot by the Arizona Supreme Court", 2),
    }


# 2010's guide (node 102844), its lines as read: each measure's text heads its page under "EFICIAL TITLE" (the large O
# misread) with no number; the number comes after, on its arguments' and ballot format's pages. "ANALYSIS BY
# LEGISLATIVE NCIL": the heading's last word lost.
_P2010 = {
    17: "Arizona Ballot Proposition Guide General Election ~ November 2, 2010\n\nEFICIAL TITLE\n\n"
        "HOUSE CONCURRENT RESOLUTION 2014\nA CONCURRENT RESOLUTION\n\n"
        "PROPOSING AN AMENDMENT TO THE CONSTITUTION OF ARIZONA; AMENDING ARTICLE XXVII, BY ADDING SECTION 2, CONSTITU-\n"
        "TION OF ARIZONA; RELATING TO HEALTH CARE SERVICES.\n\nTEXT OF PROPOSED AMENDMENT\n\n"
        "Be it resolved by the House of Representatives of the State of Arizona, the Senate concurring:\n"
        "1. Article XXVII, Constitution of Arizona, is proposed to be amended by adding section 2 as follows if approved by the voters and on\n"
        "ANALYSIS BY LEGISLATIVE NCIL\n\nProposition 106 would amend the Arizona Constitution to:\n",
    18: "ARGUMENTS “FOR” PROPOSITION 106\nGeneral Election ~ November 2, 2010 Arizona Ballot Proposition Guide\n"
        "ARGUMENTS “FOR” PROPOSITION 106\nTT This is very important............Think of this\n",
    32: "General Election ~ November 2, 2010\n\nBALLOT FORMAT FOR PROPOSITION 106\n\n32\n\nBALLOT FORMAT\n\n"
        "PROPOSITION 106\n\nPROPOSED AMENDMENT TO THE CONSTITUTION BY THE\nLEGISLATURE RELATING TO HEALTH CARE SERVICES\n"
        "[HCR 2014]\n\nA CONCURRENT RESOLUTION\n\nPROPOSING AN AMENDMENT TO THE CONSTITUTION OF\n"
        "ARIZONA; AMENDING ARTICLE XXVII, BY ADDING SECTION\n2, CONSTITUTION OF ARIZONA; RELATING TO HEALTH\n"
        "CARE SERVICES.\n\nDESCRIPTIVE TITLE\n\nPROHIBITS LAWS OR RULES THAT REQUIRE PARTICIPATION\n",
    33: "Arizona Ballot Proposition Guide General Election ~ November 2, 2010\n\nEFICIAL TITLE\n"
        "HOUSE CONCURRENT RESOLUTION 2019\n\nA CONCURRENT RESOLUTION\n\n"
        "PROPOSING AN AMENDMENT TO THE CONSTITUTION OF ARIZONA; AMENDING ARTICLE II, BY ADDING SECTION 36, CONSTITU-\n"
        "TION OF ARIZONA; RELATING TO PREFERENTIAL TREATMENT OR DISCRIMINATION PROHIBITION.\n\n"
        "TEXT OF PROPOSED AMENDMENT\n\n"
        "Be it resolved by the House of Representatives of the State of Arizona, the Senate concurring:\n"
        "ANALYSIS BY LEGISLATIVE NCIL\n\n"
        "Proposition 107 would amend the Arizona Constitution to ban affirmative action programs that give preferential treatment to or\n",
    34: "ARGUMENTS “FOR” PROPOSITION 107\nGeneral Election ~ November 2, 2010 Arizona Ballot Proposition Guide\n"
        "ARGUMENTS “FOR” PROPOSITION 107\nMy family came from El Salvador to the USA, legally, when\n",
    42: "General Election ~ November 2, 2010\n\nBALLOT FORMAT FOR PROPOSITION 107\n\n42\n\nBALLOT FORMAT\n\n"
        "PROPOSITION 107\n\nPROPOSED AMENDMENT TO THE CONSTITUTION BY THE\nLEGISLATURE RELATING TO PREFERENTIAL TREATMENT OR\n"
        "DISCRIMINATION PROHIBITION [HCR 2019]\n\nA CONCURRENT RESOLUTION\n\nPROPOSING AN AMENDMENT TO THE CONSTITUTION OF\n"
        "ARIZONA; AMENDING ARTICLE II, BY ADDING SECTION 36,\nCONSTITUTION OF ARIZONA; RELATING TO PREFERENTIAL\n"
        "TREATMENT OR DISCRIMINATION PROHIBITION.\n\nDESCRIPTIVE TITLE\n\nAMENDS THE ARIZONA CONSTITUTION\n",
}  # fmt: skip


def test_2010_a_text_under_no_number_is_the_next_measure_s():
    """2010 General (node 102844): Prop 106 carried 107's text, 107 109's, and so on, since a measure began only at
    its number. A text heading a page after a measure's ballot format is the next measure's, numbered by the next
    number printed; the analysis whose heading the scan cut short is not the text."""
    pages = [_P2010.get(i, "") for i in range(1, 43)]
    ms = pm.measures(pages)
    assert sorted(ms) == [106, 107]
    assert (ms[106].official_title() or "").startswith("HOUSE CONCURRENT RESOLUTION 2014")
    assert (ms[107].official_title() or "").startswith("HOUSE CONCURRENT RESOLUTION 2019")
    assert ms[106].parts["text"].page_range == (17, 17) and ms[107].parts["text"].page_range == (33, 33)
    assert "PREFERENTIAL" not in ms[106].parts["text"].text
    assert ms[107].parts["analysis"].text.startswith("Proposition 107 would")  # held back, not the text
    body, why = ms[107].text_release(others=(ms[106].ballot_title("official_title", head=True) or "",))
    assert body == "Be it resolved by the House of Representatives of the State of Arizona, the Senate concurring:"
    assert why == "its official title, as its ballot format prints it"  # "[HCR 2019]" and its title
    # by the act the index holds for the number: the resolution the title names
    by_act = ms[106].text_release(((("H", "CR", "2014"), None),))
    assert by_act[1] == "its official title, as its act in the index names it"
    assert ms[106].text_release(((("H", "CR", "2019"), None),)) == (None, "names a document other than its act's")


def test_a_measure_text_is_released_only_verified_and_without_commentary():
    """Only the measure's own law is released: begun under its number (or its title verified), commentary run into
    it cut where its heading was (1996-1998: "(In compliance with A.R.S. section 19-124)", Council's analysis under
    a heading the scan lost), held back whole where any is left or where it does not begin as a measure's text."""
    m = pm.Measure(101)
    t = m.part("text")
    t.after_number = True
    for line in ("Be it resolved by the House of Representatives of the State of Arizona, the Senate concurring:",
                 "1. Article IX, section 2, Constitution of Arizona, is proposed to be amended",
                 "(In compliance with A.R.S. section 19-124)",
                 "The Arizona Constitution provides that all property in this state is subject to taxation"):  # fmt: skip
        t.add(line, 12)
    body, why = m.text_release()
    assert body and body.endswith("is proposed to be amended") and why.endswith("(cut where the commentary begins)")
    # 1988 Prop 101's old text: the Chamber of Commerce's argument for Prop 100 (node 102833 p4)
    arg = pm.Measure(101)
    arg.part("text").after_number = True
    arg.part("text").add("The Arizona Chamber of Commerce believes this limitation is. obsolete. It is inconsistent", 4)
    arg.part("text").add("We urge you to vote yes on Proposition 100. . oo", 4)
    assert arg.text_release() == (None, "does not begin as a measure's text")
    # 1970 Prop 105: an argument with no heading of its own after the law
    late = pm.Measure(105)
    late.part("text").after_number = True
    late.part("text").add("THE PEOPLE OF THE STATE OF ARIZONA DO ENACT AS FOLLOWS:", 22)
    late.part("text").add("by sponsoring a sweepstakes. Vote no on Proposition 105. /s/ R. B. Frost", 23)
    assert late.text_release() == (None, "commentary in the text")
    unnumbered = pm.Measure(107, numbered_after=True)
    unnumbered.part("text").after_number = True
    unnumbered.part("text").add("Be it resolved by the House of Representatives", 33)
    assert unnumbered.text_release() == (None, "not verified as the measure's")


def test_a_held_measure_text_is_said_in_words():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute("INSERT INTO pamphlets (id, node_id, year, kind, language, role, text_released, measures)"
                " VALUES (1, '102844', 2010, 'general', 'en', 'pamphlet', 0, 1)")  # fmt: skip
    con.execute("INSERT INTO pamphlet_measures (id, pamphlet_id, node_id, year, kind, language, number, is_primary)"
                " VALUES (1, 1, '102844', 2010, 'general', 'en', 111, 1)")  # fmt: skip
    con.execute("INSERT INTO pamphlet_parts VALUES (1, 'text', 57, 57, 5242, NULL, ?)", (pm.HELD_UNVERIFIED,))
    got = store.get_pamphlet(con, 2010, 111)
    assert "text" not in got["result"]["parts"][0]
    said = [c["text"] for c in got["caveats"] if c["code"] == "text_not_released"]
    assert said and "could not verify that the text it read is the measure's own" in said[0]
    listed = [c["text"] for c in store.get_pamphlet(con, 2010)["caveats"] if c["code"] == "text_not_released"]
    assert any("could not verify" in x for x in listed)


def test_1988_a_page_heading_two_numbers_changes_measure_at_its_own_heading():
    """1988 (node 102833) p4 heads the page "Proposition 100 / Proposition 101" over the end of 100's arguments and
    its ballot format, then 101's "PROPOSITION 101 / OFFICIAL TITLE / HOUSE CONCURRENT RESOLUTION 2011". 101 took
    100's title (SCR 1006) and the Chamber of Commerce's argument for 100 as its text."""
    p3 = ("Proposition 100\n\nPROPOSITION 100\n\nOFFICIAL TITLE\n\nSENATE CONCURRENT RESOLUTION 1006\n\n"
          "A CONCURRENT RESOLUTION PROPOSING AN AMENDMENT TO THE GONSTITUTION OF\n"
          "ARIZONA RELATING TO THE EXECUTIVE DEPARTMENT; REPEALING THE LIMITATION ON\n\n"
          "ARGUMENT “FOR” PROPOSITION 100\n\nThe Arizona Chamber of Commerce supports Proposition 100.\n")  # fmt: skip
    p4 = ("Proposition 100\n\nProposition 101\n\n"
          "The Arizona Chamber of Commerce believes this limitation is. obsolete. It is inconsistent with the elective:\n"
          "We urge you to vote yes on Proposition 100. . oo\nDon K. Chambers\n\nBALLOT FORMAT\n\n"
          "PROPOSED AMENDMENT TO THE constiTuTION BY THE LEGISLATURE\n\nOFFICIAL TITLE\n\n"
          "SENATE CONCURRENT RESOLUTION 1006\nA CONCURRENT RESOLUTION PROPOSING AN AMENDMENT TO THE CON-\n"
          "STITUTION OF ARIZONA RELATING TO THE EXECUTIVE DEPARTMENT;\n\nDESCRIPTIVE TITLE\n\n"
          "AMENDING ARIZONA CONSTITUTION BY REPEALING THE PROHIBITION\n\n"
          "A “yes” vote shall have the effect of permitting a person fo hold the office of\n\n"
          "* PROPOSITION 101\n\nOFFICIAL TITLE | a ~\n’ HOUSE CONCURRENT RESOLUTION 2011\n\n"
          "A CONCURRENT RESOLUTION PROPOSING: AN AMENDMENT TO THE CONSTITUTION OF\n"
          "ARIZONA RELATING TO THE CORPORATION COMMISSION; REPEALING THE PROVISION\n\n"
          "TEXT OF PROPOSED AMENDMENT\n\n"
          "Be it resolved by the House of Representatives of the State of Arizona, the Senate concurring: ~\n")  # fmt: skip
    ms = pm.measures(["", "", p3, p4])
    assert "HOUSE CONCURRENT RESOLUTION 2011" in (ms[101].official_title() or "")
    assert ms[101].parts["text"].text.startswith("Be it resolved by the House")
    assert "Chamber of Commerce" not in ms[101].parts["text"].text
    assert ms[100].parts["ballot_format"].page_range == (4, 4)
    assert ms[101].text_release()[1] == "its number printed over it"


def test_1920_a_title_after_the_filing_line_is_the_next_measure_s():
    """1920 (node 102785): Prop 100's text, whose own "AN ACT" the scan lost, runs on into Prop 102's ("AN ACT IN
    RELATION TO THE ELECTION OF MEMBERS OF THE STATE TAX COMMISSION"); no title rather than 102's."""
    m = pm.Measure(100)
    for line in ("CHAPTER 786.", "(Sub-Senate Bill No.:128.) )", "“TO AMEND i Vv, SUBDIVIS NALQF ARTICLE IV oF THRE .",
                 "BE IT ENACTED BY THE PEOPLE OF THE ST ATE oF. ARIZONA: .", "Passed the House March 13, 1919.",
                 "Filed in the office of the Secretary of State, March 17, 1919.",
                 "ROPOSED AMENDMENT TO THE CONSTITUTION OF THE STATE", "© AN ACT IN RELATION TO THE ELECTION OF MEMBERS OF",
                 "“THE STATE TAX COMMISSION AND TO PROVIDE, FOR: THE SUB-."):  # fmt: skip
        m.part("text").add(line, 2)
    assert m.title() is None
    # a title naming the filing itself is kept (1922's Prop 300)
    rep = pm.Measure(300)
    rep.part("text").add("AN ACT TO REPEAL INITIATIVE MEASURE FILED IN THE OFFICE OF THE SECRETARY OF STATE JULY 6, 1916.", 7)
    assert (rep.title() or "").startswith("AN ACT TO REPEAL INITIATIVE MEASURE FILED IN THE OFFICE")


def test_a_contents_list_below_other_matter_or_headed_contenido_starts_no_measure():
    """2024's pamphlet prints its second contents page under the election dates, its heading below the first lines, and
    every proposition there began on it (Proposition 139 "pages 4-223", its arguments 130,000 characters of other
    measures'); 2012's Spanish guide heads its contents "Contenido" alone. A sentence's "contenido" is no heading."""
    calendar = "\n".join(
        ["NOVEMBER 5, 2024 * GENERAL ELECTION", "IMPORTANT", "2024 GENERAL", "ELECTION DATES", "OCTOBER", "NOVEMBER",
         "Ballots must be received", "by 7:00 p.m.", "TABLE OF CONTENTS", "PROPOSITION 135... 82",
         "Analysis by Legislative COUNCIL.........ccceruirieriirieiie 85",
         "Arguments “For” Proposition 135 ........ccocieiiiiiieiie 86",
         "Ballot Format for Proposition 135 .........ccceeriiiieriie 98", "PROPOSITION 136... 99",
         "Arguments “For” Proposition 136 ..........ccceecuerie 103"]
    )  # fmt: skip
    contenido = "Elección General ~ Noviembre 6 de 2012\n4\nGuía de la Elección General\nContenido\nProposición 135\n17"
    notice = "PROPOSITION 136\nOFFICIAL TITLE\nAVISO A LOS VOTANTES\nel contenido\nde la boleta, puede ser acompanada"
    pages = [calendar, contenido, "PROPOSITION 135\nOFFICIAL TITLE\nAN ACT relating to things", notice]
    got = pm.measures(pages)
    assert min(got[135].pages) == 3
    assert min(got[136].pages) == 4
