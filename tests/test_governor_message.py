from azlex_tools import frontmatter
from azlex_tools.governor import governor_message as gm


def _volume(tmp_path, bodies):
    vol = tmp_path / "1978" / "33rd-legislature-2nd-regular-session" / "session-laws"
    (vol / "pages").mkdir(parents=True)
    for n, body in enumerate(bodies, 1):
        (vol / "pages" / f"p{n:04d}.md").write_text(frontmatter.dump({"node_id": "20929", "page": n}) + "\n" + body)
    return vol


def test_a_message_runs_from_its_heading_to_the_acts(tmp_path):
    """Laws 1978, abridged: the message's running head repeats its heading, and the acts open with their own."""
    vol = _volume(
        tmp_path,
        [
            "TABLE OF CONTENTS\nOpening Message of Governor Wesley Bolin ....... XXXV\n",
            "Opening Message\nof\nGOVERNOR WESLEY BOLIN\nState of Arizona\nJanuary 9, 1978\n\nMr. President, Mr. Speaker...\n",
            "OPENING MESSAGE\nin revenue in mining, overall state tax revenues are\n",
            "OPENING MESSAGE\nCONCLUSION\nIn conclusion, I emphasize strongly my willingness\n\nWESLEY BOLIN\nGovernor\n",
            "1978\nARIZONA\nSESSION LAWS\n",
            "Ch. 4 33rd LEGISLATURE\nappropriated for the fiscal year\n",
        ],
    )
    msgs = gm.messages(vol)
    assert [[p.stem for p in m] for m in msgs] == [["p0002", "p0003", "p0004"]]
    assert gm.describe(msgs[0]) == {
        "title": "Opening Message",
        "governor": "WESLEY BOLIN",
        "date": "January 9 1978",
        "session_named": None,
    }
    assert gm.signature(msgs[0]) == "WESLEY BOLIN"


def test_a_budget_message_is_a_message_of_its_own(tmp_path):
    vol = _volume(
        tmp_path,
        [
            "GOVERNOR'S MESSAGE\nMr. President, Mr. Speaker\n",
            "the past eight weeks have been filled with problems\n",
            "GOVERNOR'S BUDGET MESSAGE\nMr. President, Mr. Speaker, Ladies and Gentlemen\n",
            "ACTS\n",
        ],
    )
    assert [[p.stem for p in m] for m in gm.messages(vol)] == [["p0001", "p0002"], ["p0003"]]


def test_running_heads_and_page_numbers_are_taken_off():
    assert (
        gm._clean("LAWS OF ARIZONA xxi\nI do not favor legislation\nwhich will\n27\n") == "I do not favor legislation\nwhich will"
    )


# ---- a message the Arizona Memory Project holds on its own (azlex_tools.governor.message_pdf) ----

from azlex_tools.governor import message_pdf as mp  # noqa: E402


def test_the_title_names_the_session(tmp_path):
    assert mp.title_session("1915 SOTS Msg to the Second Leg, First SS") == (2, "special", 1)
    assert mp.title_session("1952 SOTS Opening Msg to the Twentieth Leg, Second RS") == (20, "regular", 2)
    assert mp.title_session("1934 SOTS Msg to the Eleventh Leg, SS") == (11, "special", None)
    assert mp.title_session("1912 SOTS Msg to the First Leg") == (1, None, None)
    for d in ("1st-legislature-regular-session", "1st-legislature-special-session"):
        (tmp_path / "1912" / d).mkdir(parents=True)
    (tmp_path / "1934" / "11th-legislature-3rd-special-session").mkdir(parents=True)
    assert mp.place_by_title("1912 SOTS Msg to the First Leg", 1912, tmp_path)[0] == "1st-legislature-regular-session"
    assert mp.place_by_title("1934 SOTS Msg to the Eleventh Leg, SS", 1934, tmp_path)[0] == (
        "11th-legislature-3rd-special-session"
    )
    assert mp.place_by_title("1913 SOTS Msg to the First Leg, Third Session", 1913, tmp_path)[0] is None


# Laws 1912's message as its pamphlet prints it, abridged: a title page, then pages under a running head that OCR
# reads a little differently from page to page
PAMPHLET = [
    "MESSAGE\nOF\nGeo. W. P. Hunt\nGOVERNOR OF ARIZONA\nTO THE\nFIRST LEGISLATURE\nOF THE\nSTATE OF ARIZONA\nMARCH 18. 1912\n",
    "Message of Gov. Geo. W. P. Hunt\n\nGentlemen of the Senate and House of Representatives of the\n"
    "First Legislature of the State of Arizona:\n\n" + "Grateful to Almighty God for the political liberty\n" * 40,
    "4\nGOVERNOR HUNT'S MESSAGE.\ncannot pass without a tribute to the unfaltering courage\n",
    "GOVERNOR HUNT'S MESSAGE. 5\nIt gave strength to millions of faltering feet\n",
    "6\n(}OVERNOR HUNT'S MESSAGE.\nand determination. I have entire confidence\n",
    "38\nGOVERNOR HUNT'S MESSAGE\nglory and gain of our beloved Arizona.\n\nRespectfully,\n\nGEO. W. P. HUNT,\nGovernor.\n"
    "\nPRINTED BY THE STATE PRESS\n",
]


def test_a_pamphlet_runs_from_its_title_page_to_the_signature():
    heads = mp.running_heads(PAMPHLET)
    assert "governorhuntsmessage" in heads
    assert mp.clean_page(PAMPHLET[4], heads) == ["and determination. I have entire confidence"]
    pages, signed, left, before = mp.cut(PAMPHLET, mp.Place(), heads)
    assert [n for n, _ in pages] == [1, 2, 3, 4, 5, 6]
    assert signed == "GEO. W. P. HUNT"  # the title page's name above "GOVERNOR OF ARIZONA" does not end it
    assert pages[-1][1][-1] == "Governor." and left == 1
    assert mp.describe([ls for _, ls in pages], before, 1912) == {
        "title": "MESSAGE",
        "governor": "Geo. W. P. Hunt",
        "governor_from": "heading",
        "date": "March 18 1912",
        "read_as": None,
    }


def test_a_journal_prints_the_message_between_its_own_lines():
    """Senate Journal 1919, abridged: the joint session, the message, the journal going on."""
    journal = [
        "JOURNAL OF THE SENATE\nJOINT SESSION OF THE SENATE AND THE HOUSE OF\nREPRESENTATIVES, JANUARY 15, 1919\n"
        "The Governor was introduced by the President, and\nread his message to the Legislature, as follows:\n"
        "MESSAGE OF THE GOVERNOR\nMembers of the Senate and House of Representatives\n"
        + "of the Fourth Legislature of the State of Arizona:\n"
        * 41,
        "JOURNAL OF THE SENATE\nbe able to bring to a full fruition the accomplishment of the great pos-\n"
        "sibilties confronting us.\n(Signed) THOMAS £. CAMPBELL,\nGovernor of Arizona.\n"
        "The President presented the Governor with a gavel\n",
        "JOURNAL OF THE SENATE\nThe Senate stood at recess\n",
    ]
    heads = mp.running_heads(journal)
    place = mp.Place(start=r"^MESSAGE OF THE GOVERNOR\W*$")
    pages, signed, left, before = mp.cut(journal, place, heads)
    assert pages[0][1][0] == "MESSAGE OF THE GOVERNOR" and pages[-1][1][-1] == "Governor of Arizona."
    assert signed == "THOMAS £. CAMPBELL" and left == 2
    assert mp.describe([ls for _, ls in pages], before, 1919)["date"] == "January 15 1919"


def test_a_journal_without_a_signature_ends_where_it_goes_on():
    page = (
        "The Governor addressed the joint session extemporaneously, as\nfollows: —\n"
        "Mr. President, Mr. Speaker, and Members of the Seventeenth\nLegislature:\n"
        + "You, the elected representatives of the people of Arizona\n" * 40
        + "says, “Where there is no vision, the people perish.”\nA rising vote of thanks was accorded the Governor.\n"
    )
    pages, signed, left, _ = mp.cut([page], mp.Place(start=r"^Mr\. President"), set())
    assert signed is None and left == 1 and pages[0][1][-1].endswith("perish.”")


def test_a_picture_and_a_rule_are_not_text():
    assert mp.is_noise("On ————E—E——EE") and not mp.is_noise("June 30, 1914 $ 927,168.17")
    assert not mp.is_noise("STOCK FARM SCENE IN SOUTHERN ARIZONA")
    assert mp.PAGE_NO.match("Page Twenty-three") and mp.PAGE_NO.match("-13-") and not mp.PAGE_NO.match("MESSAGE")


def _msg(**kw):
    row = {
        "node_id": "129755",
        "title": "1912 SOTS Msg to the First Leg",
        "url": "https://azmemory.azlibrary.gov/nodes/view/129755",
    }
    return mp.Message(
        "129755", row, "1st-legislature-regular-session", [(1, "MESSAGE"), (3, "Gentlemen of the Senate")], "tesseract", **kw
    )


def test_the_file_says_where_it_comes_from_and_the_volume_reader_keeps_it(tmp_path):
    sdir = tmp_path / "1912" / "1st-legislature-regular-session"
    (sdir / "session-laws" / "pages").mkdir(parents=True)
    (sdir / "session-laws" / "pages" / "p0001.md").write_text(frontmatter.dump({"page": 1}) + "\nCHAPTER 1\n")
    m = _msg(title="MESSAGE", governor="GEO. W. P. HUNT", governor_from="signature", date="March 18 1912")
    out = sdir / gm.OUT_NAME
    out.write_text(mp.render(sdir.name, 1912, [m]), encoding="utf-8")
    fm, body = frontmatter.read(out)
    assert fm["source"] == mp.SOURCE and fm["source_nodes"] == ["129755"] and fm["source_pages"] == ["129755 p1", "129755 p3"]
    assert fm["source_urls"] == ["https://azmemory.azlibrary.gov/nodes/view/129755"] and fm["governor"] == "GEO. W. P. HUNT"
    text = body.partition("\n\n")[2]  # what index.py loads: the body after its note
    assert text.startswith("<!-- 129755 p1 -->") and "Gentlemen of the Senate" in text
    assert mp.written_here(out)
    gm.main(["--root", str(tmp_path)])  # finds no message in the volume: a file of its own would be removed
    assert out.exists()
    out.write_text(frontmatter.dump({"kind": "governor-message"}) + "\nstale\n", encoding="utf-8")
    gm.main(["--root", str(tmp_path)])
    assert not out.exists()


def test_a_message_from_its_own_item_is_cited_by_that_item(tmp_path):
    """index.py registers the item; get_governor_message cites it and says where the text comes from."""
    import sqlite3

    from azlex_mcp import store
    from azlex_tools import index

    m = _msg(title="MESSAGE", governor="GEO. W. P. HUNT", governor_from="signature", date="March 18 1912")
    sdir = tmp_path / "1912" / "1st-legislature-regular-session"
    sdir.mkdir(parents=True)
    (sdir / gm.OUT_NAME).write_text(mp.render(sdir.name, 1912, [m]), encoding="utf-8")
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    index.index_people(con, tmp_path, lambda *_: None)
    got = store.get_governor_message(con, "1st-legislature-regular-session")
    assert got["result"]["date"] == "March 18 1912" and got["result"]["day"] == "1912-03-18"  # printed and ISO
    assert got["result"]["source_pages"] == ["129755 p1", "129755 p3"]
    assert got["result"]["citations"] == [
        "Governor of Arizona, 1912 SOTS Msg to the First Leg, PDF pp. 1, 3. Arizona Memory Project, "
        "https://azmemory.azlibrary.gov/nodes/view/129755"
    ]
    (ocr_caveat,) = [c for c in got["caveats"] if c["code"] == "ocr_text"]
    assert "Arizona Memory Project" in ocr_caveat["text"] and "Session Laws" not in ocr_caveat["text"]


def test_a_stub_from_the_volume_gives_way(tmp_path):
    sdir = tmp_path / "1968" / "28th-legislature-2nd-regular-session"
    sdir.mkdir(parents=True)
    stub = sdir / gm.OUT_NAME
    stub.write_text(
        frontmatter.dump({"kind": "governor-message", "source_pages": ["session-laws/p0083"]})
        + "\nThe note.\n\n<!-- session-laws/p0083 -->\n\nGOVERNOR'S\n",
        encoding="utf-8",
    )
    assert mp.stub_chars(stub) == 39 and not mp.has_volume_message(tmp_path, sdir.name)
    stub.write_text(stub.read_text() + "x" * mp.REPLACE_STUB_UNDER, encoding="utf-8")
    assert mp.stub_chars(stub) is None and mp.has_volume_message(tmp_path, sdir.name)


def test_a_message_without_a_governor_takes_the_sessions_one_signer():
    import sqlite3

    from azlex_tools import index

    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE governor_messages (session_slug, governor, governor_from)")
    con.execute("CREATE TABLE governor_signatures (session_slug, name)")
    con.executemany("INSERT INTO governor_messages VALUES (?, NULL, NULL)", [("a",), ("b",)])
    con.executemany(
        "INSERT INTO governor_signatures VALUES (?, ?)",
        [("a", "SIDNEY P. OSBORN"), ("a", "Sidney P. Osborn"), ("b", "SIDNEY P. OSBORN"), ("b", "DAN E. GARVEY")],
    )
    assert index.fill_message_governors(con, lambda *_: None) == 1
    assert con.execute("SELECT governor, governor_from FROM governor_messages WHERE session_slug = 'a'").fetchone() == (
        "SIDNEY P. OSBORN",
        "session_signatures",
    )
    assert con.execute("SELECT governor FROM governor_messages WHERE session_slug = 'b'").fetchone() == (None,)


def test_an_item_joins_the_volume_s_messages_first(tmp_path):
    """2009: the opening address from its own item, then the address the Session Laws print (message_pdf.MERGE)."""
    import sqlite3

    from azlex_mcp import store
    from azlex_tools import index

    vol = _volume(tmp_path, ["GOVERNOR'S BUDGET MESSAGE\nMr. President, Mr. Speaker\nthe budget\n", "ACTS\n"])
    sdir = vol.parent
    kept = mp.volume_messages(sdir)
    assert [[p.stem for p in m] for m in kept] == [["p0001"]]
    m = _msg(title="MESSAGE", governor="GEO. W. P. HUNT", governor_from="heading", date="January 9 1978")
    out = sdir / gm.OUT_NAME
    out.write_text(mp.render(sdir.name, 1978, [m], kept=kept), encoding="utf-8")
    fm, body = frontmatter.read(out)
    assert fm["messages"] == 2 and fm["title"] == "MESSAGE" and fm["governor"] == "GEO. W. P. HUNT"
    assert fm["source_pages"] == ["129755 p1", "129755 p3", "session-laws/p0001"]
    assert body.index("## MESSAGE") < body.index("## GOVERNOR'S BUDGET MESSAGE") and "the budget" in body
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    index.index_people(con, tmp_path, lambda *_: None)
    got = store.get_governor_message(con, sdir.name)
    assert got["result"]["citations"][0].startswith("Governor of Arizona, 1912 SOTS Msg to the First Leg, PDF pp. 1, 3.")
    (ocr_caveat,) = [c for c in got["caveats"] if c["code"] == "ocr_text"]
    assert "printed Session Laws" in ocr_caveat["text"] and "<!-- item pN --> or <!-- volume/pNNNN -->" in ocr_caveat["text"]


def test_a_memorial_naming_the_state_of_the_state_of_arizona_is_no_message(tmp_path):
    """Laws 1981, 1st Special Session: a memorial's last lines, "That the Secretary of the State of the State of
    Arizona transmit a copy of this Memorial", head a page; a "State of the State" address still is one."""
    vol = _volume(
        tmp_path,
        [
            "MEMORIALS AND RESOLUTIONS\n\n4. That the Secretary of the State of the State of Arizona transmit a copy of this\n"
            "Memorial to the Secretary of the Interior of the United States.\n",
            "STATE OF THE STATE\nGOVERNOR FIFE SYMINGTON\nPhoenix, Arizona—January 10, 1994\n\nSpeaker Killian, President "
            "Greene, Members...\n",
        ],
    )
    assert [[p.stem for p in m] for m in gm.messages(vol)] == [["p0002"]]


def test_a_volume_reprinting_another_sessions_message_is_not_indexed_again(tmp_path):
    """Laws 1995 prints the January 10, 1994 State of the State to the 41st Legislature, 2nd Regular Session, which
    the 1994 volume prints too: get_governor_message(1995) gave the 1994 address as 1995's."""
    import sqlite3

    from azlex_mcp import store
    from azlex_tools import index

    def write(year, slug, named):
        d = tmp_path / str(year) / slug
        d.mkdir(parents=True)
        fm = {"kind": "governor-message", "session": slug, "year": year, "title": "STATE OF THE STATE"}
        fm |= {"governor": "FIFE SYMINGTON", "governor_from": "heading", "date": "January 10 1994", "messages": 1}
        fm |= {"session_named": named, "source_pages": ["session-laws/p0027"]}
        (d / gm.OUT_NAME).write_text(frontmatter.dump(fm) + "\nThe note.\n\nSpeaker Killian, President Greene ...\n")

    write(1994, "41st-legislature-2nd-regular-session", None)
    write(1995, "42nd-legislature-1st-regular-session", "41st-legislature-2nd-regular-session")
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    index.index_people(con, tmp_path, lambda *_: None)
    assert [r[0] for r in con.execute("SELECT session_slug FROM governor_messages")] == ["41st-legislature-2nd-regular-session"]
    assert store.get_governor_message(con, "1995")["result"] is None
    assert store.get_governor_message(con, "1994")["result"]["date"] == "January 10 1994"


def test_the_opening_message_under_message_of_name_governor_before_a_supplemental_one(tmp_path):
    """Laws 1961, abridged: a title page "GOVERNOR’S / MESSAGE" (curly apostrophe, p. 57), the opening message under
    "MESSAGE / of / PAUL FANNIN / Governor of Arizona ... January 9, 1961" (pp. 59-74), then "SUPPLEMENTAL MESSAGE ...
    JANUARY 25, 1961" (p. 75): only the supplemental message was read. Laws 1957 likewise ("MESSAGE / of / ERNEST W.
    McFARLAND", p. 51, before the "BUDGET MESSAGE")."""
    vol = _volume(
        tmp_path,
        [
            "GOVERNOR’S\nMESSAGE\n",
            "MESSAGE\nof\n\nPAUL FANNIN\nGovernor of Arizona\n\nto\nThe First Regular Session\nof the\n"
            "Twenty-fifth Legislature\nJanuary 9, 1961\n",
            "Our fundamental philosophy of government recognizes that\nAmerica’s freedom and America’s progress\n",
            "7 SUPPLEMENTAL MESSAGE\nTO THE 25TH ARIZONA LEGISLATURE\nFIRST REGULAR SESSION\nJANUARY 25, 1961\n\n"
            "Mister President, Mister Speaker, members of the Arizona\n",
            "ACTS\n",
        ],
    )
    msgs = gm.messages(vol)
    assert [[p.stem for p in m] for m in msgs] == [["p0001", "p0002", "p0003"], ["p0004"]]
    assert gm.describe(msgs[0]) == {
        "title": "GOVERNOR’S MESSAGE",
        "governor": "PAUL FANNIN",
        "date": "January 9 1961",
        "session_named": None,
    }


def test_a_file_message_pdf_wrote_stays_when_the_volume_is_read_better(tmp_path):
    """Laws 1935 prints "Governor’s Message" with no date; the Arizona Memory item that message_pdf read gives January
    14, 1935. A volume reader that now finds the message leaves message_pdf's file as it is."""
    sdir = tmp_path / "1935" / "12th-legislature-1st-regular-session"
    (sdir / "session-laws" / "pages").mkdir(parents=True)
    (sdir / "session-laws" / "pages" / "p0011.md").write_text(
        frontmatter.dump({"page": 11}) + "\nGovernor’s Message\nTO THE TWELFTH LEGISLATURE\n" + "I know you have" * 40 + "\n"
    )
    assert gm.messages(sdir / "session-laws")
    out = sdir / gm.OUT_NAME
    out.write_text(mp.render(sdir.name, 1935, [_msg(title="MESSAGE", date="January 14 1935")]), encoding="utf-8")
    before = out.read_text()
    gm.main(["--root", str(tmp_path)])
    assert out.read_text() == before


def test_a_special_sessions_message_runs_past_its_title_page(tmp_path):
    """Laws 1967 1st SS, abridged: the title page "GOVERNOR'S / MESSAGE TO THE / JOINT SESSION ..." (p. 13), a blank
    page, then the message under "PRESENTED TO THE LEGISLATURE / BY / GOVERNOR JACK WILLIAMS / MAY 31, 1967" (p. 15),
    whose "LEGISLATURE" line was taken for an act's running head: the message was its title page alone. Laws 1963 2nd
    SS: the Senate's roster ("County / Apache / Cochise") follows the message."""
    vol = _volume(
        tmp_path,
        [
            "GOVERNOR'S\nMESSAGE TO THE\nJOINT SESSION\nOF THE\nTWENTY-EIGHTH\nLEGISLATURE\nFIRST SPECIAL\nSESSION\n",
            "*(no text recognised on this page)*\n",
            "LAWS OF ARIZONA 767\nPRESENTED TO THE LEGISLATURE\nBY\nGOVERNOR JACK WILLIAMS\nMAY 31, 1967\n\n"
            "Mr. President, Mr. Speaker, Ladies and Gentlemen of the\nHouse and Senate, the Press and guests.\n",
            "a pleasant and profitable session, I take my leave of you.\nThank you.\n",
            "County\nApache\nCochise\n",
            "Ch. 4 28th LEGISLATURE\nappropriated for the fiscal year\n",
        ],
    )
    msgs = gm.messages(vol)
    assert [[p.stem for p in m] for m in msgs] == [["p0001", "p0003", "p0004"]]
    d = gm.describe(msgs[0])
    assert (d["governor"], d["date"]) == ("JACK WILLIAMS", "MAY 31 1967")
    assert gm.DATE.search("SPECIAL SESSION / NOVEMBER, 27, 1967")


def test_a_message_page_list_with_an_entry_that_is_not_text_is_still_cited(tmp_path):
    """A page entry that is not a string (1970's Proposition 102's pages were once bare numbers) is left out of the
    message's items and citations, as _page_citations leaves it out, rather than stopping the tool."""
    import json
    import sqlite3

    from azlex_mcp import store
    from azlex_tools import index

    m = _msg(title="MESSAGE", governor="GEO. W. P. HUNT", governor_from="signature", date="March 18 1912")
    sdir = tmp_path / "1912" / "1st-legislature-regular-session"
    sdir.mkdir(parents=True)
    (sdir / gm.OUT_NAME).write_text(mp.render(sdir.name, 1912, [m]), encoding="utf-8")
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    index.index_people(con, tmp_path, lambda *_: None)
    con.execute("UPDATE governor_messages SET source_pages = ?", (json.dumps([1040, "129755 p1", None, "129755 p3"]),))
    assert set(store._message_items(con, [1040, "129755 p1", None])) == {"129755"}
    got = store.get_governor_message(con, "1st-legislature-regular-session")
    assert got["result"]["citations"] == [
        "Governor of Arizona, 1912 SOTS Msg to the First Leg, PDF pp. 1, 3. Arizona Memory Project, "
        "https://azmemory.azlibrary.gov/nodes/view/129755"
    ]
    con.execute("DELETE FROM message_items")  # read from the Session Laws: the other path
    got = store.get_governor_message(con, "1st-legislature-regular-session")
    assert "citations" in got["result"]


def test_a_signature_page_list_with_an_entry_that_is_not_text_still_names_the_governor():
    import sqlite3

    from azlex_mcp import store
    from azlex_tools import index

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    con.execute(
        "INSERT INTO governor_signatures (year, session_slug, name, pages, proclaims) VALUES"
        " (1937, 's', 'R. C. Stanford', '[1040, \"session-laws/p0012\"]', 1)"
    )
    name, how, note = store._governor_from_signatures(con, "s", [])
    assert (name, how) == ("R. C. Stanford", "signatures") and note and "(session-laws/p0012)" in note
