"""Review of 2026-12-06: an Arizona Memory letter's date is its own (never one it refers to under OCR's misreadings of
"letter"), the Attorney General is the one its letterhead or signature names, two scans of one letter are one row, and
a cite is the section the text names. Each case is the real opinion's text (Arizona Memory's OCR), copied as read."""

import pytest

from azlex_tools import ag_opinions as ao


@pytest.mark.parametrize(
    ("number", "year", "text"),
    [
        # 45-54 (node 58530): the request's date; its other scan (node 68637) prints "April 25, 1945" at its head
        (
            "45-54",
            1945,
            "Prescott, Arlzona he, Perey i, Ling : LAW LIBRARY, Dear kr. Linge We have your lettsr of "
            "April 16, 1945, asking our. opinion on the following questions",
        ),
        ("39-214", 1939, "ATTORNEY GENER I have bofore mo your Touser of June 27, 1939 requcstln: an opinion iron this"),
        ("39-216", 1939, "Goentlement 1 have before me your lotter of June 28, 1939 requesting an opinion from thls"),
        ("42-92", 1942, "Doar lire lcDougall: | RTA : We have your letier of August 14, 1942 wherein you ask"),
        ("44-100B", 1944, "Contlem2n: This 1s to ecknowledse receint of your lotidr dated October 10, 1944, roquestling"),
        ("45-106", 1945, "ARIZORA ATTORNEY GENERAL 70 havo Jour leticr of July 31, 1945, In whlch you ctntlos"),
        ("46-54", 1946, 'ARIZONA ATTORNEY GENERAL ~-Dagy- Neo Moerys Vio "have your lotioyr of April 22, 1946, in which'),
        ("46-122", 1946, "Tear Ur. Rozers: mm your lebiher of September 20, 1946, you request oue opinion"),
        ("47-18", 1947, "Dear irs. ¥rohmlllers dn a lelbter of December 19, 1946, vou nrosenbt Lo"),
        ("48-33", 1948, "DAVIONA ATTORNEY GENERAL We have your 4nquiry of January 28, 1948, submitting three questions"),
        ("51-90", 1951, "My dear Examiner: This 18 in reply to your query of February 26, 1951. We feel it advisable"),
        ("59-43-L", 1959, "Dear 8ir: This is in reference {Lo our conferencs of March 30, 1959, relating to ths problem"),
        ("45-40A", 1945, "Phoenix, Arlzona Dear lr. Dougherty: On February 19, 1945 you addressed to us the following"),
        ("52-166", 1952, "Dear Mr, McCarthy: on May 10, 1952, you addressed this office with the fol"),
    ],
    ids=lambda v: v if isinstance(v, str) and len(v) < 10 else "",
)
def test_a_date_the_letter_refers_to_under_ocr_s_misreadings_is_not_its_own(number, year, text):
    assert ao.letter_date(text, year) is None, number


def test_a_letterhead_date_and_a_later_page_s_header_still_stand():
    # 51-90: the letterhead's "Mareh 19" unread; the second page's header gives March 19, not the query's date
    filler = "x " * 450
    i51_90 = (
        "LAW LIBRAR ~ Mareh 19, 1951 0p. No. 51-90 State Examiner ~ 810 Capitol Annex Phoenix, Arizona Honorable D. T. "
        "Benchoff N TA My dear Examiner: This 18 in reply to your query of February 26, 1951. We feel it advisable "
        f"{filler} 1 Gr ION ATTORNEY GENERAL 51-90 Honorable D. T. Benchoff March 19, 1951 State Examiner Page tvo RN y"
    )
    assert ao.letter_date(i51_90, 1951) == "1951-03-19"
    # 45-54's other scan: its letterhead's date
    assert ao.letter_date("g Sl April 25, 1945. en LA al County Attorney's Office Yavapal County Prescott, Dear kre. "
                          "Arizona | | en BRIDE RNA Linge wry We have your lettsr of April 16, 1945, asking", 1945) == "1945-04-25"  # fmt: skip


def test_a_page_header_beside_the_request_s_own_date_is_not_the_letter_s():
    # I82-086: "your letter dated March 3, 1982", and the enclosed request's header prints that day as "March 3 1982"
    filler = "x " * 450
    i82_086 = (
        "Feriaph) Attorney General STATE CAPITOL Phoenix, Arizona 85007, Robert BR. Torhin Ms. Suzanne Laursen Re: "
        "182-086 (R82-031) Dear Ms, Laursen: This is in response to your letter dated March 3, 1982, to the "
        f"Superintendent {filler} McBeth v. Rose, 111 Ariz. 399, v Roby Dick - March 3 1982 R82- 031 Page Two 531 P.2d"
    )
    assert ao.letter_date(i82_086, 1982) is None


def test_the_letterhead_s_date_as_ocr_prints_it_wins_over_a_body_date():
    # 57-142: the letterhead's "ovember 27, 1957" lost its N; not the conviction's "March 25, 1957" in the question
    i57_142 = (
        "Cl I DANIELS Bond Lewis wh ovember 27, 1957 Seimion No. 57- ~1ho REQUESTED BY: Arizona LTR Hy OPINION BY: ROBERT "
        "MORRISON, QUESTION: A doctor was indicted for of 26 U.S.C.A. 8 145(b), income evasion, He was found guilty of "
        "five counts of such offense by a jury, and was adjudged guilty and sentenced to four (4) months imprisonment and "
        "a fine of Five Thousand Dollars ($5,000), March 25, 1957. By reason of such conviction"
    )
    assert ao.letter_date(i57_142, 1957) == "1957-11-27"
    # 43-187: "November 26,1943", no space after the comma; not the body's "July 1, 1943"
    i43_187 = (
        "Gentlemen: ET SEE BE ee So : Fa November 26,1943 oo “Arizona Teachers! Retirement System : ) AWN Ll RRARY We "
        "have your letter of November 22, 1943, advising of an administrative interpretation (service © Aafver July 1, "
        "1943) end claiming"
    )
    assert ao.letter_date(i43_187, 1943) == "1943-11-26"
    assert ao.letter_date("Dffice of the Attorney General Phoenix, Arizona, December 6th, 1897. Loan Commissi", None) == (
        "1897-12-06"
    )


@pytest.mark.parametrize(
    ("number", "year", "text"),
    [
        # a formal opinion's question and conclusion are its body
        (
            "59-102",
            1959,
            "LESLIE C. HARDY - LAW LIBRARY Jig BTIOMNEY GENERAL me: poe, Hon. E, L. Tidwell House of "
            "Representatives OPINION BY: WADE CHURCH, The Attorney General QUESTION: Was the proposed Senate Bill No. 94, "
            "introduced January 28, 1959, constitutional? CONCLUSION: Yes.",
        ),
        (
            "62-66-L",
            1962,
            "Letter Opinion No, 62-66-L R281 REQUESTED BY: BRUCE PARKINSON, Secretary Employment Security "
            "Commission of Arizona OPINION BY: ROBERT W, PICKRELL, The Attorney General QUESTION: What is the earliest date "
            "on which salary changes become effective? CONCLUSION: January 7, 1963. r= -{ FAN",
        ),
        (
            "72-27",
            1972,
            "GARY K. NELSON, THE ATTORNEY aoe,” LAW LIBRARY oeeaver 30, 1572 ARITONA ATTORNEY GENERAL "
            "DEPARTMENT OF LAW OPINION NO. 72-27 (R-81) REQUESTED BY: QUESTIONS: ERIK V. THORNE Director Division of "
            "Building Codes 1. Are mobile homes installed prior to the effective date of Chapter 143, Laws of 1972 (May 19, "
            "1972), required",
        ),
        (
            "71-37",
            1971,
            "DEPARTMENT OF LAW OPINION NO. 71-37 (R-86) REQUESTED BY: WILLIAM N. PRICE State Highway Engineer "
            "ANSWER: No. Chapter 51 of the Laws of 1971 (House Bill 10) was signed into law by the Governor on April 12, "
            "1971, The bill is entitled",
        ),
        ("38-3", 1938, "ention Ir. Tilliems: This will acknowledse receipt of your letter of ‘December 30,1937, in waich you"),
        ("59-87-L", 1959, "plied by public service corporations Dear Sirs: In answer to yours of March 30, 1959 this 1s to adv"),
    ],
    ids=lambda v: v if isinstance(v, str) and len(v) < 10 else "",
)
def test_a_body_date_is_never_the_opinion_s(number, year, text):
    assert ao.letter_date(text, year) is None, number


def test_a_head_date_after_ocr_s_column_of_labels_or_a_stray_parenthesis_stands():
    labels = "LAW LIBRARY REQUESTED BY: OPINION BY: QUESTION: CONCLUSION: April 25, 1956 Opinion No. 56-89 State Auditor"
    assert ao.letter_date(labels, 1956) == "1956-04-25"
    i63_25 = (
        "REQUESTED IY: OPINION BY: QUESTIONS: 1. ANSWERS: 1. Broadly speaking, likeness to a tax. ( § 3 p.565). hs ing "
        "an assess tution), orinion No, 63-25-1L R-119 January 25, 1963 BRUCE PARKINSON, Secretary"
    )
    assert ao.letter_date(i63_25, 1963) == "1963-01-25"
    assert ao.letter_date("UMERT - Concurred A.E. LARSON - Concurred CLARK KENNEDY - Concurred ( May 16, 1961 Opinion", 1961) == (
        "1961-05-16"
    )


TERMS = [(1923, 1928, "John W. Murphy"), (1928, 1933, "K. Berry Peterson"), (1933, 1935, "Arthur T. LaPrade"),
         (1975, 1978, "Bruce E. Babbitt"), (1978, 1979, "John A. LaSota, Jr.")]  # fmt: skip
MURPHY = "Arizona Attorney General Opinions > Attorney General Opinions, 1923-1928, John W. Murphy"


def _murphy_item(node: str, text: str) -> dict:
    lo, hi, ag = ao.collection(MURPHY)
    date = ao.letter_date(text, None, lo, hi)
    return {"number": None, "year": int(date[:4]) if date else None, "date": date, "variant": None, "status": "issued",
            "source": "Arizona Memory", "node_id": node, "url": ao.AMP_URL.format(node), "years_from": lo,
            "years_to": hi, "attorney_general": ag, "text": text, "confidence": 80}  # fmt: skip


def test_k_berry_peterson_s_letters_filed_in_john_w_murphy_s_collection_are_his():
    # node 56320: undated in Murphy's years (1922-1929); its letterhead names Peterson and its date is in his
    i536 = (
        "\\ . #35 g * - K.BERRY PETERSON ATTORNEY GENERAL OFFICE OF Attorney General STATE CAPITOL Phaenix, Arizona rd July "
        "6, 1932 Greenlee County Taxpayers Ass'n, Duncan, Arizona Gentlemen: In reply to your letter of the 26th ult."
    )
    # node 56192: the signature's "K. Berry Peterson (Signed) ATTORNEY OENERAL"
    i680 = (
        "‘Go oPY ATTORNEY OENERAL State Capitol Phoenix, Arizona. April 28, 1931. State liighway Department 17¢h & Jackson "
        "5%. Phoenix, Ariaona. Very truly yours, K. Berry Peterson (Signed) ATTORNEY OENERAL By Charles L. Strouss "
        "(Signed) ASSISTANT ATTORNEY GENERAL"
    )
    # node 56170: dated January 21, 1929, after Peterson took office; a letter of the first days of January is Murphy's
    i515 = "January 21, 1929 Arizona State Highway Commission, Phoenix, Arizona. Gentlemen: Re: Alma V. Tate claim."
    early = "January 4, 1929 Arizona State Highway Commission, Phoenix, Arizona. Gentlemen:"
    rows, _ = ao.merge([], [_murphy_item("56320", i536), _murphy_item("56192", i680), _murphy_item("56170", i515),
                            _murphy_item("1", early)], TERMS)  # fmt: skip
    assert [(r["date"], r["attorney_general"]) for r in rows] == [
        ("1932-07-06", "K. Berry Peterson"), ("1931-04-28", "K. Berry Peterson"), ("1929-01-21", "K. Berry Peterson"),
        ("1929-01-04", "John W. Murphy"),
    ]  # fmt: skip


def test_a_predecessor_s_stationery_or_a_quoted_attorney_general_does_not_relabel_a_letter():
    # 78-36: John A. LaSota's letter of March 6, 1978 on "BRUCE E. BABBITT ATTORNEY GENERAL" stationery
    assert ao.named_ag(TERMS, "Phoenix, Arizona 85007 BRUCE E. BABBITT ATTORNEY GENERAL The Honorable") == (
        1975,
        1978,
        "Bruce E. Babbitt",
    )
    lasota = "Arizona Attorney General Opinions > Attorney General Opinions, 1978-1979, John A. LaSota, Jr."
    lo, hi, ag = ao.collection(lasota)
    text = "STATE CAPITOL Phoenix, Arizona 85007 BRUCE E. BABBITT ATTORNEY GENERAL March 6, 1978 The Honorable"
    item = {"number": "78-36", "year": 1978, "date": ao.letter_date(text, 1978), "variant": None, "status": "issued",
            "source": "Arizona Memory", "node_id": "1", "url": "u", "years_from": lo, "years_to": hi,
            "attorney_general": ag, "text": text}  # fmt: skip
    rows, _ = ao.merge([], [item], TERMS)
    assert rows[0]["attorney_general"] == "John A. LaSota, Jr."
    # 33-189: Peterson's letterhead on a letter of LaPrade's year ("Mey 23, 1033" unread): undated, it stays LaPrade's
    laprade = "Arizona Attorney General Opinions > Attorney General Opinions, 1933-1935, Arthur T. LaPrade"
    lo, hi, ag = ao.collection(laprade)
    text = "K BERRY PETERSON ATTORNEY GENERAL OFFICE OF Attorney General Phaenix, Arizona Mey 23, 1033 Dear Sir:"
    item = {**item, "number": "33-189", "year": 1933, "date": None, "years_from": lo, "years_to": hi,
            "attorney_general": ag, "text": text}  # fmt: skip
    rows, _ = ao.merge([], [item], TERMS)
    assert (rows[0]["date"], rows[0]["attorney_general"]) == (None, "Arthur T. LaPrade")


# 46-155's two scans (nodes 58677 and 68956), as read: one letter, a fifth of its 4-grams shared
_46_155_A = (
    "LVN FIRS : Lv g HE Fhoon hiatal vrs LC= bors (SX RF ARIAT] EPI oes ; JPALCH LS LO coat ard to 3 vice, br woopinion "
    "that enoticr corrceet notice of redeinpiion crvined covering those bonds incorrectly cdverticed in the fi place, "
    "excont for such bonds ag have been presented for £5 Fa ry Asm tho stato. . Co Very truly yours, JOH Lie SULLIVAN : "
    "Attorney Genoral 3 WILOIAL Po jAlONSY, Jr., Agslstant Attorney Cencral (OR & EY) II -a 46-155"
)
_46_155_B = (
    "» opinion clon me ic Tor three 1d nl 1 nwi- GO re= fr Node NC OLOYY Lu LOL Dondlinld or Srerin, tholi bunds Io "
    "Geapblon poe Lo oplven Craiora, ib anotb ci of redeinption should Le aovertined Covering those i 20 Pe advertined "
    "In the first pleco, excont for such bonds ag have been presented for redemption to the stoioe ol : JOH Tie "
    "SULLIVAT] : Attorney Genoral WILLIAL Po islloueY, Jr., Agslstont Attorney Cencral Will=a ' 46-155"
)


def _copy(node, number, date, how, text, conf, ag="John L. Sullivan"):
    return {"number": number, "date": date, "date_how": how, "year": int(date[:4]) if date else 1946, "variant": None,
            "source": "Arizona Memory", "node_id": node, "url": ao.AMP_URL.format(node), "text": text,
            "confidence": conf, "attorney_general": ag}  # fmt: skip


def test_two_poorly_read_scans_of_one_letter_are_one_row_of_one_attorney_general():
    assert not ao.same_letter(_46_155_A, _46_155_B) and ao.same_number_copy(_46_155_A, _46_155_B)
    rows, folded = ao.fold_copies([_copy("58677", "46-155", None, None, _46_155_A, 46.6),
                                   _copy("68956", "46-155", None, None, _46_155_B, 39.8)])  # fmt: skip
    assert folded == 1 and rows[0]["node_id"] == "58677" and rows[0]["also_at"] == [ao.AMP_URL.format("68956")]
    # not two items labelled with different Attorneys General
    rows, folded = ao.fold_copies([_copy("58677", "46-155", None, None, _46_155_A, 46.6),
                                   _copy("1", "46-155", None, None, _46_155_B, 39.8, "Joe Conway")])  # fmt: skip
    assert folded == 0


def test_two_scans_dated_apart_take_the_date_both_print_else_the_letterhead_s():
    # 45-49: the letterheads read "March 20, 1945" and "March 29, 1946" (set aside); both second pages "March 28, 1945"
    tail = " offendsr, thon it will ba a 45-49 Mr. Leroy Kitts March 28, 1945 Page 2 re"
    a = _copy("58527", "45-49", "1945-03-20", "letterhead", "March 20, 1945 ¥r. Leroy Kltta" + tail, 53.3)
    b = _copy("68630", "45-49", "1945-03-28", "page header", "March 29, 1946 ¥r., Leroy Kitts" + tail, 54.2)
    assert ao._fold_date(b, a) == "1945-03-28"
    # 53-4: node 66270's page header "January 14, 1953"; node 324359's letterhead "January 15, 1953" and its opinion's
    # head "January 14, 1953 Op » No ."
    a = _copy("66270", "53-4", "1953-01-14", "page header", "Commissioner, January 14, 1953 Departmen", 75.2)
    b = _copy("324359", "53-4", "1953-01-15", "letterhead",
              "Phaenix, Arizona January 15, 1953 Mr. Prebl ... Arizona January 14, 1953 Op » No .", 89.2)  # fmt: skip
    assert ao._fold_date(b, a) == "1953-01-14"
    # neither printed by both: a letterhead's over a later page's header, whichever is the better read
    a = _copy("1", "47-32", "1947-02-13", "letterhead", "February 13, 1947 Ax nex bulldin", 60)
    b = _copy("2", "47-32", "1947-02-14", "page header", "x Page 2 February 14, 1947", 70)
    assert ao._fold_date(b, a) == "1947-02-13"


@pytest.mark.parametrize(
    ("number", "text", "sections"),
    [
        # a footnote's number after a section, before its slash, is not the section's last digit
        ("I81-013", "subsection G of A.R.S. § 38-2311/ but only", ["38-231"]),
        ("I82-082", "llege district, A.R.S. § 15-14052/ requires", ["15-1405"]),
        ("I89-011", "ificate as provided in § 44-31461/ naming a", ["44-3146"]),
        ("I89-063", "hed pursuant to A.R.S. § 28-25021/is subject", ["28-2502"]),
        ("79-226", "strictures of A.R.S. §§ 42-13071/ and 43-1452/ prohibite", ["42-1307", "43-145"]),
        ("79-226", "rther held that A.R.S. § 41-1279.043/ did not a", ["41-1279.04"]),
        # a section with no footnote stands
        ("I89-021", "pursuant to A.R.S. § 41-1131 and the s", ["41-1131"]),
    ],
)
def test_a_footnote_s_number_before_its_slash_is_not_part_of_the_section(number, text, sections):
    assert ao.ars_sections(text) == sections, number


@pytest.mark.parametrize(
    ("number", "year", "text", "section"),
    [
        ("67-19", 1967, "dated March 18, 1951, § 12-827 of the Arizona Code of 1939 was construed.", "12-827"),
        (
            "76-199",
            1976,
            "§ 5201 of the Arizona Penal Code of 1928 and as § 44-1706 of the Arizona Penal Code of 1939.",
            "44-1706",
        ),
        ("79-138", 1979, 'Thereof," Laws of 1937, ch. 11, §§ 1-4; S§§ 11-308 ~- - 11-311, A.C.A. 1939. [The', "11-308"),
        ("I80-152", 1980, "3/¢ 2677, R.C. (1928); § 10-621.C (1939), comb'd. Mr. Q. Dale Hatch", "10-621"),
        ("77-62", 1977, "codified in subsection (b) of § 70-107 of the Arizona Code of 1939. In the", "70-107"),
    ],
    ids=lambda v: v if isinstance(v, str) and len(v) < 10 else "",
)
def test_a_section_the_1939_code_is_named_after_is_the_code_s(number, year, text, section):
    assert _codes(number, year, text)[section] == "code1939"


def _codes(number: str, year: int, text: str) -> dict[str, str]:
    return {s: code for s, code, _ in ao.cites({"number": number, "year": year, "text": text})}


def test_an_a_r_s_section_after_another_code_s_year_stays_the_a_r_s_s():
    # 76-199: "§ 5201 of the Arizona Penal Code of 1928" is not the 1939 Code's; an A.R.S. cite after "(1928)" stays
    assert _codes("76-199", 1976, "A.R.S. § 13-1623 (1928) and § 31-227")["31-227"] == "ars"


def test_the_request_number_the_opinion_prints_beside_its_own_wins_over_the_records():
    i99_008 = "2/26/99 Arizona State Treasurer No. I99-008 (R99-007) Question Presented"
    assert ao.printed_request(i99_008, "I99-008") == "R99-007"
    assert ao.printed_request("05.html February 26, 1999 No. I99-005(R98-012) Question Presented", "I99-005") == "R98-012"
    # Arizona Memory's OCR of I97-002 reads its "I" as "["
    i97_002 = "reet Mesa, AZ 85201-6654 Re: [97-002 (R96-051) Dear Janis: Pursuan"
    assert ao.printed_request(i97_002, "I97-002") == "R96-051"
    assert ao.printed_request("Re: I97-003 (R96-051)", "I97-002") is None  # another opinion's
    page = {"number": "I99-008", "request_number": "R00-007", "date": "1999-03-11", "year": 1999, "text": i99_008,
            "source": "azag.gov", "attorney_general": "Janet Napolitano", "title": "x", "status": "issued"}  # fmt: skip
    rows, _ = ao.merge([page], [], [(1999, 2003, "Janet Napolitano")])
    assert rows[0]["request_number"] == "R99-007"


def test_a_section_in_the_year_s_list_of_requests_after_the_opinion_is_not_its_cite():
    # 57-144: the scan carries the office's "RESEARCH FOR 1957" list after the opinion's signature
    i57_144 = (
        "actually contracts of insurance within the meaning of our insurance laws The Attorney General . 5T-144 TT/ml\n\n"
        "RESEARCH FOR 1957 | | A\n\nR- 1 Inre- 1. What action can be taken against a contractor who advertises\n"
        "| R-6  Inre - Do the general provisions of A. R.S. § 37-288, relative to the extens-"
    )
    assert _codes("57-144", 1957, "A.R.S. § 20-1001 defines insurance. " + i57_144) == {"20-1001": "ars"}
    # 56-156: its opinion's own cite stands
    i56_156 = (
        "allowance of garnishee's costs and attorney's fee.\"\n\nA.R.S. § 12-1587:\n\n“A. In all ... HARMON S. PUCKETT "
        "Assistant Attorney General | RESEARCH 1956\nMay either a Minlster ... R-58 In re - May a school district ... "
        "licensed by the provisions of A.R.S. §32-1301, et seq."
    )
    assert _codes("56-156", 1956, i56_156) == {"12-1587": "ars"}
    # "research" in an opinion's own words is no list
    assert _codes("I80-001", 1980, "research for 1980 shows A.R.S. § 15-101 applies") == {"15-101": "ars"}


def test_a_newspaper_issue_with_no_opinion_is_left_out_and_one_reprinting_an_opinion_stays():
    def row(node, title, collection):
        return {"node_id": node, "title": title, "rights_info": "",
                "collection_path": f"Arizona Attorney General Opinions > Attorney General Opinions, {collection}"}  # fmt: skip

    logged: list[str] = []
    items = list(ao.load_amp([row("116236", "Arizona Silver Belt, 1897-02-18", "1896-1897, John F. Wilson"),
                              row("289676", "Jerome News, 1912-02-03", "1910-1912, John B. Wright")],
                             None, logged.append))  # fmt: skip
    assert [i["node_id"] for i in items] == ["289676"]
    assert logged == ["opinions: 1 node 41 items left out as no opinion (116236)"]


def test_a_highway_counsels_letter_says_it_is_not_the_attorney_generals():
    # node 56174: "Yours truly, H. A. ELLIOTT, SPECIAL COUNSEL ARIZONA HIGHWAY DEPARTMENT" (May 17th, 1929), filed in
    # the Attorney General's collection; node 56172 is K. Berry Peterson's own letter
    from azlex_mcp import store

    letter = {"node_id": "56174", "number": None, "title": "Highway letter", "year": 1929}
    own = {"node_id": "56172", "number": None, "title": "Peterson letter", "year": 1929}
    said = [c for c in store._opinion_caveats([letter, own]) if c.get("highway_counsel")]
    assert said[0]["highway_counsel"] == ["56174"]
    assert said[0]["text"].startswith("This letter was written by H. A. Elliott, special counsel to the Highway Department")
    assert not [c for c in store._opinion_caveats([own]) if c.get("highway_counsel")]
