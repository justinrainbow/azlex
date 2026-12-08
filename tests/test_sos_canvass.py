from azlex_tools.elections import elections, sos_canvass

# 2024 general canvass, p. 15 (Proposition 133) as Tesseract read it: Graham's NO figure (7,757) read as "TIE"
YES = "13,163 23,968 20,475 13,232 6,290 1,204 3,172 777,495 48,469 21,381 167,789 86,774 7,231 64,513 31,484 1,286,640"
NO = "17,043 31,522 44,094 12,329 TIE 1,890 3,654 1,062,029 50,572 25,537 293,153 103,549 10,420 69,699 30,463 1,763,711"


def test_a_row_is_kept_only_when_its_counties_sum_to_its_total():
    assert sos_canvass.settle(sos_canvass.row_figures(YES)) == (1286640, "county sum")
    misread = YES.replace("7,231", "1,231")  # the 450 dpi reading of Santa Cruz
    assert sos_canvass.settle(sos_canvass.row_figures(misread)) == (None, None)


def test_one_unreadable_county_figure_leaves_the_total_standing():
    assert sos_canvass.settle(sos_canvass.row_figures(NO)) == (1763711, "county sum, one county figure unreadable")
    two_lost = NO.replace("1,890", "tole")
    assert sos_canvass.settle(sos_canvass.row_figures(two_lost)) == (None, None)


def test_parse_reads_each_proposition():
    page = (
        f"PROPOSITION 133\nPROPOSED AMENDMENT TO THE ARIZONA CONSTITUTION RELATING TO PRIMARY ELECTIONS\nYES {YES}\nNO * {NO}\n"
    )
    [m] = sos_canvass.parse([page])
    assert (m["number"], m["yes"], m["no"]) == (133, 1286640, 1763711)


def test_the_canvass_fills_gaps_and_never_replaces_the_volumes_figures():
    printed = [
        {
            "number": 308,
            "election": "2022 General",
            "yes": 1250320,
            "no": None,
            "passed": None,
            "votes_from": "page OCR",
            "description": "d",
            "pages": ["v/p1509"],
        }
    ]
    canvass = [
        {
            "number": 308,
            "election": "2022 General",
            "yes": 1250000,
            "no": 1189877,
            "passed": True,
            "votes_from": "Secretary of State canvass (county sum) u",
            "description": "c",
            "pages": [],
        },
        {
            "number": 309,
            "election": "2022 General",
            "yes": 1201181,
            "no": 1219669,
            "passed": False,
            "votes_from": "Secretary of State canvass (county sum) u",
            "description": "c",
            "pages": [],
        },
    ]
    got = elections.fill_from_canvass(printed, canvass)
    assert [(m["number"], m["yes"], m["no"], m["passed"]) for m in got] == [
        (308, 1250320, 1189877, True),
        (309, 1201181, 1219669, False),
    ]
    assert got[0]["votes_from"].startswith("page OCR; no from the Secretary of State canvass")


def test_a_text_layer_with_one_figure_per_line_and_the_total_first():
    # 2010 special election canvass (born-digital): the TOTAL column comes first
    yes = [750850, 6439, 14607, 16307, 7469, 4275, 1059, 1656, 449615, 13567, 9858, 144134, 28573, 4319, 35063, 13909]
    no = [416571, 2726, 9667, 6458, 4970, 1832, 455, 1345, 235195, 15596, 5504, 77645, 19827, 1616, 24865, 8870]
    page = (
        "RELATING TO TEMPORARY TRANSACTION PRIVILEGE AND USE TAXES.\nPROPOSITION 100\nYES *\n"
        + "\n".join(f"{n:,}" for n in yes)
        + "\nNO\n"
        + "\n".join(f"{n:,}" for n in no)
        + "\n"
    )
    [m] = sos_canvass.parse([page])
    assert (m["yes"], m["no"], m["checked"]) == (750850, 416571, {"yes": "county sum", "no": "county sum"})


def test_councils_memo_fills_gaps_fixes_a_one_digit_misreading_and_leaves_larger_differences():
    found = [
        {
            "number": 125,
            "election": "2018 General",
            "yes": 1130219,
            "no": 1085201,
            "passed": True,
            "votes_from": "page OCR",
            "description": "d",
            "pages": ["v/p1"],
        },
        {
            "number": 300,
            "election": "1980 General",
            "yes": None,
            "no": None,
            "passed": None,
            "votes_from": None,
            "description": "d",
            "pages": [],
        },
        {
            "number": 101,
            "election": "1980 General",
            "yes": 537240,
            "no": 252688,
            "passed": True,
            "votes_from": "page OCR",
            "description": "d",
            "pages": [],
        },
    ]
    memo = lambda n, y, yes, no: {
        "number": n,
        "election": y,
        "yes": yes,
        "no": no,
        "passed": yes > no,
        "votes_from": "Legislative Council's election results memo u",
        "description": "m",
        "pages": [],
    }
    council = [
        memo(125, "2018", 1130219, 1055201),
        memo(300, "1980", 434162, 354421),
        memo(101, "1980", 186258, 56566),
        memo(104, "1980", 1, 2),
    ]
    got = {m["number"]: m for m in elections.fill_from_council(found, council)}
    assert got[125]["no"] == 1055201 and "no read as 1,085,201" in got[125]["votes_from"]
    assert (got[300]["yes"], got[300]["no"], got[300]["passed"]) == (434162, 354421, True)
    assert got[101]["yes"] == 537240  # a larger difference: reported, not replaced
    assert got[104]["election"] == "1980"  # a measure no other source has


def test_a_measure_number_two_elections_share_is_matched_by_its_election_and_year():
    # a 2016 Special's Prop 100 is not the 2016 General's; a 1998 memo measure is not 2018's
    def m(n, election, yes=None, no=None, src="page OCR"):
        return {"number": n, "election": election, "yes": yes, "no": no, "passed": None, "votes_from": src,
                "description": "d", "pages": []}  # fmt: skip

    printed = [m(100, "2016 Special")]
    canvass = [m(100, "2016 General", 900, 800, "canvass"), m(100, "2016 Special", 300, 200, "canvass")]
    (got,) = elections.fill_from_canvass(printed, canvass)[:1]
    assert (got["election"], got["yes"], got["no"]) == ("2016 Special", 300, 200)
    found = [m(101, "2018 General", 10, 5)]
    council = [m(101, "1998", 7, 3, "memo")]
    got = elections.fill_from_council(found, council)
    assert sorted((x["election"], x["yes"]) for x in got) == [("1998", 7), ("2018 General", 10)]


def test_one_unreadable_county_settles_a_total_only_where_the_figure_left_for_it_is_plausible():
    from azlex_tools.elections.sos_canvass import settle

    assert settle([100] * 14 + [None] + [9999999]) == (None, None)  # Yuma left 9,998,599: no county that large
    assert settle([100] * 14 + [None] + [1480])[0] == 1480  # Yuma's 80, a county's figure
    big = [100] * 7 + [None] + [100] * 7
    # Maricopa's 5,000 left: the largest, under 85%, but with no other row to weigh it against a large county could
    # hold a misread TOTAL's gap, so it is not settled
    assert settle(big + [700 + 1400 + 5000]) == (None, None)
    assert settle(big + [1450]) == (None, None)  # 50 left for Maricopa: less than another county's figure


def test_the_unreadable_county_s_figure_is_its_share_of_the_other_row():
    no, yes = sos_canvass.row_figures(NO), sos_canvass.row_figures(YES)
    assert no is not None and yes is not None
    # Graham's NO left at 7,757, as its share of YES (6,290 of 1,286,640) puts it: the TOTAL stands
    assert sos_canvass.settle(no, yes) == (1763711, "county sum, one county figure unreadable")
    # a TOTAL misread by 500,000 leaves Graham 507,757: within the largest county's figure, far from its share
    assert no[-1] is not None
    misread = no[:-1] + [no[-1] + 500000]
    assert sos_canvass.settle(misread) == (2263711, "county sum, one county figure unreadable")  # as the old bound had it
    assert sos_canvass.settle(misread, yes) == (None, None)


def test_a_misread_total_is_not_settled_by_the_county_s_share():
    # Maricopa unreadable in YES, the NO row whole: the gap the TOTAL leaves must fit Maricopa's size against the
    # other counties, not a share of the (possibly misread) TOTAL itself
    from azlex_tools.elections.sos_canvass import settle

    counties = [3000, 9000, 12000, 4000, 2500, 600, 1500, 700000, 250000, 15000, 30000, 40000, 25000, 14000, 12000]
    no: list[int | None] = [*counties, sum(counties)]
    yes = [2800, 8000, 11000, 3900, 2400, 550, 1400, None, 260000, 14000, 28000, 38000, 24000, 13000, 11500]
    true = sum(x for x in yes if x) + 650000
    assert settle([*yes, true], no)[0] == true
    for misread in (true * 2, int(true * 1.4), true + 1000000):  # doubled, 40% high, a leading 1 read 2
        assert settle([*yes, misread], no) == (None, None)
