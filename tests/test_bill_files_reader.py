"""The bill-file reader on real lines of the 1969 Senate files (Arizona Memory collection 73), as the PDFs' old text
layer reads them."""

import datetime as dt
from pathlib import Path

import pytest

from azlex_tools import sessions_data
from azlex_tools.bill_files import reader

SESSION = sessions_data.Session(
    slug="29th-legislature-1st-regular-session",
    year=1969,
    legislature=29,
    session="1st Regular Session",
    convened=dt.date(1969, 1, 13),
    sine_die=dt.date(1969, 4, 11),
    general_effective_date=None,
    general_effective_date_source="none",
    volumes=(),
)

# H.B. 18's jacket (node 308416, p. 1): the form's labels fall between AN ACT and the title in the OCR's order
HB18_JACKET = """STATE OF ARIZONA
29th LEGISLATURE
1st A EGULAR SESSION
HOUSE
H. B. 18
INTRODUCED
JAN. 16, 1969
Rt.'ferrf'd lo
Rules
-
Commlll<'t' of Whole
3rd Reading -
Aye
S!'natl' Action
St>nt 10 Governor
Introduced b) Mr. Kelley of District 8-D
AN ACT
Dale
Reported Out
--
0
Absent
Action
RELATING to Professions and Occupations, and Repealing Section 32-1206,
Arizona Revised Statutes, as Amended By Laws 1962, Chapter 79, Section
1.
I .
Be it enacted by the Legislature of the State of Arizona:
"""

# H.B. 221's jacket (node 308532, p. 1): a 1968 bill filed among 1969's
HB221_JACKET = """L
STATE OF ARIZONA
211TH LEGISLATU RE
2ND REGULAR SESSION
HOUSE
H. B. 221
INTRODUCED
FEB I , 1968
Hrft·rn~I to
Hula
Du le
RtpolV!d Ou l
Cununlth e<1C Who!.._ ________
3rd lteadrnr -
Sent lo Govrmor _____ ~ctlon__
AN ACT Relating to Education; Prescribing Limitation on Computation
of financi1I Auist1nce to School Districts, and Amending ~ 15-1223,
Ari1on1 Revised St1tutes.
1
Be it en1cted by the Legislature of the State of Arizona:
"""

# S.B. 228 (node 308802, p. 1): introduced late, typed; its head is its jacket
SB228_TYPED = """l.J
State of Arizona
Senate
1\\lenty-ninth Legislature
First Regular Session
S. B. 228
Introduced by CollDlttee on Rules
AN ACT
MAKING AN APPROPRIATION TO THE DEPARTMENT OF INSURANCE.
l
Be it enacted by the Legislature of the State of Arizona:
"""

# H.B. 173 (node 308507, p. 6), H.B. 1 (308408, pp. 2, 9), S.B. 2 (308578, p. 2), H.B. 244 (308542, p. 2)
HOUSE_AMENDMENT = """f
r
A O O P T E D
HOUSE OF REPRESENTATIVES
HOUSE AMENDMENTS TOH. 8. 173
{Reference to printed bill)
Page 3, strike lines 17 through 21.
"""
SENATE_ADOPTED = """Twenty-ninth Legislature
First Regular Session
A-D-0-P-T-E-D
SENATE AMENDMENT TO H.B. 1
(Reference is to House engrossed bill)
Strike all after the enacting clause and insert:
"Section l. Legislative intent
2/20/69
"""
SENATE_COMMITTEE = """Twenty-ninth Legislature
First Regular £ess1on
JUDICIARY
SENATE AMENDMENT TO S.B. 2
(Reference is to printed till)
Strike all after the enacting clause and insert:
"""
SENATE_GARBLED = """'
L
1wenty-nint h Legislature
First Regul ar Session
APt RC.PRIATICNS
S NATI: M .:.NLJ,,2.NT Tv H.B. 244
(Reference is to House engrossed bill)
l
Pagel, line 5, after "services" strike the period
"""
CONFERENCE_AMENDMENT = """r
r
CO~ffr.RE CF. CQ,IMlITEE AME~"DHEITTS TO II. 8. 1
(Reference to Senate Engrossed Bill)
Page 1, line 5, ~trike "to first sracie or ldndPrgartcn age
"""
# S.B. 98 (node 308673, p. 64): a later page of a Senate amendment, line-numbered like a bill
CONTINUED = """r
/D
L
L
Senate amt. .. Jment to S1B1 98 (continueuJ
1
deputies being present and acting in ita execution.
2
3
4
5
6
"""
# H.B. 17 (node 308415, p. 9)
CONFERENCE_REPORT = """Mr. President:
Mr. Speaker:
TWENTY-NINrH LF.GISLATURE
FIRST RF.GUI.AR SESSION
March 5, 1969
Your Simple Joint Conference COU1Dittee on House
Bill 17, permitting employees of the public schools
"""
# H.B. 19 (node 308417, p. 4)
TYPED_REPRINT = """State of Arizona
Hou1e of Repre1entativ••
Twenty-ninth 1Agi1lature
Fir1t Regular Se11ion
HOUSE BILL 19
AN ACT
RELATING TO MILITARY AFFAIRS, REPEALING SECTION 26•102, AJllZOIIA
"""
# S.B. 3 (node 308579, p. 12)
FLOOR_SHEET = """L
l., I ,/
,,,1 I 118[£
ARIZONA STATE SENATE
F[B 0
FLOOR AMENDMENT IHEET
oo PAss
I move lhe followma am('ndmtnt lo
"""
# H.B. 22 (node 308420, p. 2): the printed bill's later page
PRINTED_PAGE = """H. 8. 22
I I.
conneded with ,1gncullurc
I he chairman ol the commis,ion of ug11cullurc and horticulture
"""


def page(text: str, n: int = 1) -> reader.Page:
    return reader.classify(n, text, "pdf")


def test_title_gives_bill_chamber_and_session():
    info = reader.parse_title("1969 29th Legislature, 1st Regular Session-Senate, House Bill 0001")
    assert (info["bill"], info["chamber"], info["collection"], info["legislature"]) == ("HB1", "house", "senate", 29)
    info = reader.parse_title("1969 29th Legislature, 1st Regular Session-Senate, Senate Concurrent Resolution 0008")
    assert info["bill"] == "SCR8" and info["chamber"] == "senate"
    assert reader.parse_title("1969 29th Legislature, 1st Regular Session-Senate, House Joint Memorial 0002")["bill"] == "HJM2"


def test_measure_reads_the_ocr_forms():
    assert reader.measure("H", "8", "1") == "HB1"
    assert reader.measure("II", "8", "1") == "HB1"
    assert reader.measure("S", "C.R", "2") == "SCR2"


def test_jacket_facts_are_tested():
    p = page(HB18_JACKET)
    assert p.kind == "jacket" and p.start
    roster = {"house": [{"name": "Frank Kelley", "surname": "kelley", "district": "8"}]}
    j = reader.jacket_facts(p, "HB18", "house", SESSION, roster)
    assert j["chamber"] == {"value": "house", "status": "clean", "read": "HOUSE"}
    assert j["bill"]["value"] == "HB18" and j["bill"]["status"] == "clean"
    assert j["introduced"]["value"] == "1969-01-16" and j["introduced"]["status"] == "clean"
    assert j["session"]["status"] == "clean"
    assert j["sponsors"]["names"] == [{"read": "Kelley", "member": "Frank Kelley", "district": "8", "status": "clean"}]
    assert j["title"]["value"].startswith("RELATING to Professions and Occupations, and Repealing Section 32-1206")


def test_a_jacket_of_another_session_is_uncertain():
    p = page(HB221_JACKET)
    assert p.kind == "jacket"
    j = reader.jacket_facts(p, "HB221", "house", SESSION, {})
    assert j["session"]["status"] == "uncertain" and j["session"]["value"]["session"] == 2
    assert j["introduced"]["status"] == "uncertain"  # "FEB I , 1968" does not read as a date
    assert j["title"]["value"].startswith("Relating to Education; Prescribing Limitation")


def test_a_typed_introduced_bill_is_its_own_jacket():
    p = page(SB228_TYPED)
    assert p.kind == "jacket" and p.attrs["form"] == "typed"
    j = reader.jacket_facts(p, "SB228", "senate", SESSION, {})
    assert j["chamber"]["value"] == "senate" and j["bill"]["value"] == "SB228"
    assert j["sponsors"]["committee"] == "Rules" and j["sponsors"]["status"] == "uncertain"  # "CollDlttee on"


def test_amendment_headings():
    h = page(HOUSE_AMENDMENT)
    assert h.kind == "amendment" and h.start
    assert (h.attrs["chamber"], h.attrs["adopted"], h.attrs["target"], h.attrs["reference"]) == (
        "house",
        True,
        "HB173",
        "printed bill",
    )
    s = page(SENATE_ADOPTED)
    assert (s.attrs["chamber"], s.attrs["adopted"], s.attrs["target"]) == ("senate", True, "HB1")
    assert s.attrs["reference"] == "House engrossed bill"
    c = page(SENATE_COMMITTEE)
    assert (c.attrs["chamber"], c.attrs["whose"], c.attrs["adopted"], c.attrs["target"]) == ("senate", "JUDICIARY", False, "SB2")
    g = page(SENATE_GARBLED)
    assert (g.kind, g.attrs["chamber"], g.attrs["chamber_basis"], g.attrs["target"]) == ("amendment", "senate", "layout", "HB244")
    f = page(CONFERENCE_AMENDMENT)
    assert (f.attrs["chamber"], f.attrs["target"], f.attrs["reference"]) == ("conference", "HB1", "Senate Engrossed Bill")


def test_a_continued_amendment_page_does_not_start_a_document():
    p = page(CONTINUED)
    assert p.kind == "amendment" and not p.start and p.attrs["continued"]


def test_other_kinds():
    r = page(CONFERENCE_REPORT)
    assert r.kind == "conference_report" and r.attrs["date"] == "1969-03-05"
    assert r.attrs["committee"] == "Simple Joint Conference Committee"
    t = page(TYPED_REPRINT)
    assert t.kind == "bill_text" and t.start and t.attrs["version"] is None
    assert page(FLOOR_SHEET).kind == "floor_amendment"
    b = page(PRINTED_PAGE)
    assert b.kind == "bill_text" and not b.start and b.attrs["form"] == "printed"


def test_grouping():
    pages = [page(HB18_JACKET, 1), page(PRINTED_PAGE, 2), page(SENATE_ADOPTED, 3), page(CONTINUED, 4), page(TYPED_REPRINT, 5)]
    docs = reader.group(pages)
    assert [(d.kind, d.page_numbers) for d in docs] == [("bill", [1, 2]), ("amendment", [3, 4]), ("bill", [5])]
    assert docs[0].attrs["version"] == "introduced" and docs[2].attrs["version"] is None


def test_amended_title_and_typed_date():
    doc = reader.Document(
        "amendment", [page(SENATE_ADOPTED + "Amend title to read:\nAN ACT relating to education, providing a special course\n\n")]
    )
    assert reader.typed_date(doc) == "1969-02-20"
    assert reader.amend_title(doc) == "AN ACT relating to education, providing a special course"


def test_roster_and_sponsor_names(tmp_path: Path):
    md = tmp_path / "members.md"
    md.write_text(
        "## Senate\n\n| name | party | district | counties | home | page | note | role |\n|---|---|---:|---|---|---:|---|---|\n"
        "| Isabel Burgess | R | 8 | Maricopa | Phoenix | 25 |  |  |\n| James F. Holley | R | 8 | Maricopa | Tempe | 25 |  |  |\n"
        "| David B. Kret | R | 8 | Maricopa | Scottsdale | 25 |  |  |\n",
        encoding="utf-8",
    )
    roster = reader.load_roster(md)
    got = reader.sponsors(["Introduced by Senators Burgess, Holley, Kret", "AN ACT"], roster["senate"])
    assert got["status"] == "clean" and [n["member"] for n in got["names"]] == [
        "Isabel Burgess",
        "James F. Holley",
        "David B. Kret",
    ]
    got = reader.sponsors(["Introduced by Senators Burgess & Holsclaw", "AN ACT"], roster["senate"])
    assert got["status"] == "uncertain" and got["names"][1]["status"] == "uncertain"


def test_quality_marks_noise():
    assert reader.quality("l •1 Ml&MWiM. ta -ttiat N le~ ..... ~7 title 26, ... tl•") < 0.3
    assert reader.quality("The department shall fix and determine the compensation of the employees") > 0.6


def test_fresh_reading_preferred_page_by_page(tmp_path: Path):
    import pymupdf

    pdf = tmp_path / "308408.pdf"
    doc = pymupdf.open()
    for text in ("old layer one", "old layer two"):
        doc.new_page().insert_text((72, 72), text)
    doc.save(pdf)
    ocr = tmp_path / "bill_files_ocr" / "ocr" / "308408"
    ocr.mkdir(parents=True)
    (ocr / "p0002.txt").write_text("fresh two", encoding="utf-8")
    got = reader.page_texts(pdf, "308408", tmp_path / "bill_files_ocr")
    assert got[0][1] == "pdf" and "old layer one" in got[0][0]
    assert got[1] == ("fresh two", "ocr")
    assert reader.ocr_root(tmp_path / "bill_files_ocr") == tmp_path / "bill_files_ocr" / "ocr"


# H.B. 1's jacket (node 308408, p. 1) as a fresh 300 dpi Tesseract reading gives it: the form's columns read across, the
# sponsors' first lines above a bare "Introduced by", and a mark taken for "|"
HB1_FRESH = """STATE OF ARIZONA
29th LE
LEGISLATURE Referred to Date Reported Out
Ist REGULAR SESSION }
Rules
HOUSE
H.B. 1 Committee of Whole
Grd Reading Aye No Absent
INTRODUCED Senate Action
JAN. 14, 1969
Action
Sent to Governor
Members Akers. Abril, Bart Barrow. Bloom, Jones, Kelley
District 2: Brown
Introduced by
Koory, Lewis, Peck
District 8; Gardner of District 1, Fenn Pacheco, Sawyer ol
AN ACT
RELATING to Education; Authorizing a School District to Provide for
Bilingual Instruction Under Certain Circumstances, and Amending Section
15-202, Arizona Revised Statutes.
| Be it enacted by the Legislature of the State of Arizona:
"""
# H.B. 18's jacket (node 308416) in the fresh reading: the title read before AN ACT
HB18_FRESH = """STATE OF ARIZONA
29th LEGISLATURE
Ist REGULAR SESSION
HOUSE
H. B. 18
INTRODUCED
JAN. 15, 1969
Referred to Date
Introduced by Mr, Kelley of District 8-D
RELATING to Professions and Occupations, and Repealing Section 32-1206,
Arizona Revised Statutes, as Amended By Laws 1962, Chapter 79, Section
1.
l.
AN ACT
Be it enacted by the Legislature of the State of Arizona:
"""

HOUSE_8 = [
    {"name": n, "surname": n.split()[-1].lower(), "district": d}
    for n, d in (
        ("Bill Akers", "8"),
        ("Ethel Abril", "8"),
        ("Frank Kelley", "8"),
        ("Fred Koory", "8"),
        ("Gladys Gardner", "1"),
        ("Bill Lewis", "8"),
        ("Richard Fenn", "2"),
        ("Richard Pacheco", "2"),
        ("Ed Sawyer", "2"),
    )
]


def test_fresh_jacket():
    p = page(HB1_FRESH)
    assert p.kind == "jacket"
    j = reader.jacket_facts(p, "HB1", "house", SESSION, {"house": HOUSE_8})
    assert (j["bill"]["value"], j["bill"]["status"], j["chamber"]["value"]) == ("HB1", "clean", "house")
    assert j["introduced"]["value"] == "1969-01-14" and j["session"]["status"] == "clean"
    members = {n.get("member") for n in j["sponsors"]["names"] if n["status"] == "clean"}
    # the names above "Introduced by" are kept; "Fenn Pacheco" (a comma lost) is two members; "Gardner of District 1"
    # matches in its district; "Sawyer ol" is Sawyer
    assert {"Bill Akers", "Fred Koory", "Richard Fenn", "Richard Pacheco", "Gladys Gardner", "Ed Sawyer"} <= members
    assert j["title"]["value"].startswith("RELATING to Education; Authorizing a School District")
    t = reader.jacket_facts(page(HB18_FRESH), "HB18", "house", SESSION, {"house": HOUSE_8})
    assert t["title"]["value"].startswith("RELATING to Professions and Occupations")
    assert t["sponsors"]["names"] == [{"read": "Kelley", "member": "Frank Kelley", "district": "8", "status": "clean"}]


def test_a_date_out_of_order_is_demoted():
    def item(bill: str, date: str) -> reader.Item:
        j = {"introduced": reader.fact(date, "clean"), "session": reader.fact({}, "clean")}
        info = {"bill": bill}
        return reader.Item("0", "", info, SESSION, [], [], j, [])

    # H.B. 18's printed "JAN. 15, 1969" read as the 16th by the old text layer, between bills of the 15th
    items = [item("HB17", "1969-01-15"), item("HB18", "1969-01-16"), item("HB19", "1969-01-15"), item("HB20", "1969-01-15")]
    assert reader.date_order(items) == 1
    got = [i.jacket["introduced"]["status"] for i in items if i.jacket]
    assert got == ["clean", "uncertain", "clean", "clean"]
    assert reader.longest_rising([3, 1, 2, 2, 5]) == {1, 2, 3, 4}


def test_a_substitute_bill_files_under_its_number():
    info = reader.parse_title("1970 29th Legislature, 2nd Regular Session-Senate, Senate Substitute Bill 0068")
    assert (info["bill"], info["substitute"], info["chamber"]) == ("SB68", True, "senate")
    assert (
        reader.parse_title("1970 29th Legislature, 2nd Regular Session-Senate, House Concurrent Resolution 0002 ")["bill"]
        == "HCR2"
    )


def test_capitals_are_words():
    # S.B. 7's new matter (node 308430, p. 4, the fresh reading), all in capitals
    text = "SECTION, PERSONS ENGAGED IN THE BUSINESS OF, OR CONTINUING IN THE\nBUSINESS OF, COIN-OPERATED WASHING DRYING"
    assert reader.quality(text) > 0.5
    assert reader.quality("\\l ,, \\k\\ll11 ,1ml lhl' t 11111:.I Slillc, < ,0Hrn1nc11I IIIAI llll") < 0.3


def test_sponsor_lines_from_the_fresh_reading():
    # H.B. 213 (node 308529, p. 1, the fresh reading): "Introduced by" lost to the form's rule
    got = reader.sponsors(["ntrod t v Majority of Committee on Com erce and Industry", "AN ACT"], [])
    assert got["committee"] == "Com erce and Industry" and got["majority"]
    # S.B. 21 (node 308597, p. 1): the line runs into AN ACT
    roster = [
        {"name": "Bob Stump", "surname": "stump", "district": "8"},
        {"name": "James F. Holley", "surname": "holley", "district": "8"},
    ]
    got = reader.sponsors(["Introduced by Senators Stump, Holley. ._ AN ACT “"], roster)
    assert got["status"] == "clean" and [n["member"] for n in got["names"]] == ["Bob Stump", "James F. Holley"]


# H.B. 301 of 1971 in the House's collection (node 306884, p. 1): the House's own record of the bill, its entries by hand
HB301_HOUSE_RECORD = """Member, McConnell, Huffer of '-;- ~dner of l; Flake of 3;
HOUM Bill
301
Introduced by s'awyer of 8; Pacheco, ~an of 9; Cljero, W~lker of 10; D~w-
FlratRea~ 2-16-71
making unlawful
Second Rea~ 2-17-71
exemptiona
ReferNd to Committees on
Rule1----------------------------
Judiciary, Suffrage & Election•-
Date reported
Recommendatlona
ChapterNo. /~
"""
SESSION_1971 = sessions_data.Session(
    slug="30th-legislature-1st-regular-session",
    year=1971,
    legislature=30,
    session="1st Regular Session",
    convened=dt.date(1971, 1, 11),
    sine_die=dt.date(1971, 5, 14),
    general_effective_date=None,
    general_effective_date_source="none",
    volumes=(),
)


def test_the_house_record_is_a_jacket():
    p = page(HB301_HOUSE_RECORD)
    assert p.kind == "jacket" and p.attrs["form"] == "house record"
    j = reader.jacket_facts(p, "HB301", "house", SESSION_1971, {})
    assert (j["bill"]["value"], j["bill"]["status"], j["chamber"]["value"]) == ("HB301", "clean", "house")
    assert j["first_reading"]["value"] == "1971-02-16" and j["second_reading"]["value"] == "1971-02-17"


def test_two_collections_merge_their_jackets():
    house = {"bill": reader.fact("HB124", "clean"), "introduced": reader.fact("1971-02-09", "clean"), "sponsors": {}}
    senate = {"bill": reader.fact("HB124", "uncertain"), "introduced": reader.fact("1971-02-08", "clean"), "sponsors": {}}
    j = reader.merge_files([("house", house), ("senate", senate)])
    assert j is not None
    assert j["bill"]["status"] == "clean" and j["bill"]["files"] == 2
    assert j["introduced"]["status"] == "uncertain" and "house 1971-02-09; senate 1971-02-08" in j["introduced"]["note"]


def test_a_session_running_into_the_next_year_and_an_item_that_is_no_bill():
    info = reader.parse_title("1973-1974 31st Legislature, 1st Special Session-House, House Bill 2001")
    assert (info["year"], info["year_end"], info["legislature"], info["bill"]) == (1973, 1974, 31, "HB2001")
    with pytest.raises(reader.NotABill):
        reader.parse_title("1973 31st Legislature, 1st Regular Session-House Calendars")


def test_the_catalogs_typos_in_measure_names():
    t = "1966 27th Legislature, 2nd Special Session-House, Senate Conurrent Resolution 1"
    assert reader.parse_title(t)["bill"] == reader.normalize_bill("Senate Concurrent Resolution 1")
    assert reader.parse_title("1976 32nd Legislature, 2nd Regular Session-House, Senate Resolution _2")["bill"] == (
        reader.normalize_bill("Senate Resolution 2")
    )
    assert reader.parse_title("1977 33rd Legislature, 1st Regular Session-Senate, Senate Memorial1002")["bill"] == (
        reader.normalize_bill("Senate Memorial 1002")
    )


def test_a_session_by_the_year_it_convened_or_by_name_alone():
    sessions = sessions_data.load()
    info = reader.parse_title("1979 34th Legislature, 2nd Special Session-House, House Bill 2001")
    assert reader.session_for(info, sessions).slug == "34th-legislature-2nd-special-session"
    info = reader.parse_title("1986 37th Legislature, 1st Regular Session-Senate, Senate Bill 1001")
    assert reader.session_for(info, sessions).slug == "37th-legislature-1st-regular-session"
    with pytest.raises(reader.NoSession):
        # a session sessions.yaml does not hold (the 35th Legislature had seven special sessions)
        reader.session_for(reader.parse_title("1981 35th Legislature, 8th Special Session-House, House Bill 2001"), sessions)
