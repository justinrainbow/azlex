"""Vision-model readings of hard pages (azlex_tools.ocr.vlm): ballot votes taken only where two readers agree, and
roster members merged with the page OCR's, from the 2026-10-24 pilot's own lines."""

from pathlib import Path

from azlex_tools import frontmatter
from azlex_tools.elections import elections
from azlex_tools.ocr import vlm
from azlex_tools.people import rosters


def _reading(root: Path, node: str, name: str, reader: str, text: str) -> None:
    p = root / node / f"{name}.{reader}.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(frontmatter.dump({"reader": reader, "model": "m", "revision": "r", "render": "300 dpi"}) + "\n" + text)


def test_plain_gives_html_table_rows_as_lines():
    t = vlm.plain("## X\n<table><tr><td>YES</td><td>1,250,320</td></tr><tr><td>NO</td><td>1</td></tr></table>")
    assert t.splitlines()[0] == "X" and "YES | 1,250,320 | " in t and "NO | 1 | " in t


def test_each_label_takes_its_own_figure_and_a_heading_may_say_no():
    """2022 p1512: "YES | 1,250,320 | | No | 1,189,872" is a pair each; 1976: "Proposition 100 SCR 1020 ... S.C.R.
    No. 6 ..." is a heading, not a NO row."""
    assert elections.labelled_figures("PROPOSITION 308\nYES | 1,250,320 | | No | 1,189,872") == [
        (308, "yes", 1250320),
        (308, "no", 1189872),
    ]
    assert elections.labelled_figures(
        "Proposition 100 SCR 1020 ... as proposed by laws of 1968, S.C.R. No. 6, and |\n"
        "YES | 2,263 | 5,757 | 228,928 |\nNO | 2,185 | 8,652 | 232,276 |"
    ) == [(100, "yes", 228928), (100, "no", 232276)]


def test_halves_pair_rows_in_order_or_on_the_overlapping_column():
    left = "1031\nProposition 100 SCR 1020\nYES | 2,263 | 132,580\nNO | 2,185 | 128,437"  # "1031": a page number
    right = "132,580 | 3,269 | 228,928\n128,437 | 4,473 | 232,276"
    assert elections.halves_figures(left, right) == [(100, "yes", 228928), (100, "no", 232276)]
    extra = "MARICOPA | MOHAVE\n" + "99,999 | 1 | 2 | 3\n" + right  # a header row of figures on the right only
    assert elections.halves_figures(left, extra) == [(100, "yes", 228928), (100, "no", 232276)]


def test_votes_need_two_readers_agreeing_on_every_page(tmp_path):
    whole = "PROPOSITION 308\nYES | 14,491 | 1,250,320 |\nNO | 10,843 | 1,189,877 |"
    _reading(tmp_path, "293252", "p1524", "glm-ocr", whole)
    _reading(tmp_path, "293252", "p1524", "claude-fable", whole)
    got = elections.vlm_votes({308}, [("293252", 1524)], root=tmp_path)
    assert got == {(308, "yes"): (1250320, "claude-fable+glm-ocr"), (308, "no"): (1189877, "claude-fable+glm-ocr")}
    # the results box printing (or reading) 1,189,872 on another page: the readers no longer agree, so no figure
    _reading(tmp_path, "293252", "p1512", "glm-ocr", "PROPOSITION 308\nYES | 1,250,320 | | No | 1,189,872")
    got = elections.vlm_votes({308}, [("293252", 1524), ("293252", 1512)], root=tmp_path)
    assert (308, "no") not in got and got[(308, "yes")][0] == 1250320
    # one reader alone is never enough
    assert elections.vlm_votes({308}, [("293252", 1524)], root=tmp_path / "none") == {}


def test_a_roster_reading_is_normalised_and_merged_member_by_member():
    """2014: the district first; 2010: a line whose party mark was lost; 2014: an appointee, starred, below the member
    replaced, and the star is no part of the name."""
    text = vlm.plain(
        "MEMBERS OF THE SENATE\n2 Linda Lopez (D) Tucson\nAndrea Dalessandro* (D) Sahuarita\n"
        "6 Chester Crandell (R) Heber\n7 Carlyle Begay (D) Ganado\n8 Barbara McGuire (D) Kearny\n"
        "9 Steve Farley (D) Tucson\nMEMBERS OF THE HOUSE OF REPRESENTATIVES\nCourt, Steve (Mesa 18\nAsh, Cecil (R) Mesa 18"
    )
    seen = rosters.parse_pages([(7, rosters.vlm_page_text(text))], [])
    ocr = [
        {"chamber": "house", "name": "Court, Steve", "party": "R", "district": 19, "counties": [], "home": "Mesa", "page": 7},
        {
            "chamber": "senate",
            "name": "6.cevveceeenne. Chester Crandell",
            "party": "R",
            "district": None,
            "counties": [],
            "home": "Heber",
            "page": 7,
        },
        {"chamber": "senate", "name": "Idein, Lori", "party": "R", "district": 6, "counties": [], "home": "X", "page": 7},
    ]
    merged, stats = rosters.merge_vlm(ocr, seen, 2014, rosters.starred(text))
    by = {m["name"]: m for m in merged}
    assert (by["Court, Steve"]["party"], by["Court, Steve"]["district"]) == (
        "R",
        18,
    )  # party from the OCR, district from the model
    assert by["Chester Crandell"]["district"] == 6 and by["Andrea Dalessandro"]["district"] == 2
    assert stats["matched"] == 2 and stats["vlm_only"] == 6
    assert "Idein, Lori" in by  # no member of the reading it could be a misread of: kept


def test_no_district_is_inherited_in_an_alphabetical_list_and_short_surnames_match_whole_words():
    """2011's House is listed alphabetically: a member whose number the reading lost does not take the one above;
    2014: "orr" is not in "Borrelli"; a member the reading lost is kept, not dropped as a misread."""
    text = vlm.plain(
        "MEMBERS OF THE HOUSE OF REPRESENTATIVES\nAlston, Lela (D) Phoenix 15\nArredondo, Ben* (D) Tempe\n"
        "Ash, Cecil (R) Mesa 18\nBarton, Brenda (R) Safford 5\nCampbell, Chad (D) Phoenix 14\n"
        "Carter, Heather (R) Cave Creek 7\nOrr, Ethan (R) Tucson 9"
    )
    seen = rosters.parse_pages([(8, rosters.vlm_page_text(text))], [])
    ocr = [
        {"chamber": "house", "name": "Arredondo, Ben", "party": "D", "district": 17, "counties": [], "home": "Tempe", "page": 8},
        {"chamber": "house", "name": "5c Sonny Borrelli", "party": "R", "district": 5, "counties": [], "home": "X", "page": 8},
    ]
    merged, stats = rosters.merge_vlm(ocr, seen, 2011, rosters.starred(text))
    by = {m["name"]: m for m in merged}
    assert by["Arredondo, Ben"]["district"] == 17  # not Alston's 15: the list is not in district order
    assert "5c Sonny Borrelli" in by and by["Orr, Ethan"]["district"] == 9  # not matched to each other; Borrelli kept


def test_a_page_ocr_figure_is_corrected_only_when_readers_agree_and_the_counties_add_up():
    """2022's Prop 130: 1,476,583 as OCR'd; 1,478,583 in both readings, and the counties add up to it."""
    row = (
        "PROPOSITION 130\nYES | 15,721 | 28,638 | 35,107 | 12,996 | 6,052 | 1,302 | 3,206 | 883,519 | 45,385 | 24,797 |"
        " 228,971 | 84,257 | 7,363 | 74,592 | 26,677 | 1,478,583 |"
    )
    assert (130, "yes", 1478583) in elections.summed_rows(row)
    assert elections.summed_rows(row.replace("883,519", "883,510")) == set()  # a cell misread: no longer whole


def test_a_county_figure_prose_or_another_race_is_never_a_measure_s_total():
    """The review's cases: a right half whose crop lost the TOTAL column; a garbled total; a year in prose; a judge's
    retention rows after a measure whose own rows were not read."""
    left = "PROPOSITION 310\nYES | 14,788 | 22,088\nNO | 10,024 | 18,433"
    no_total = "22,088 | 32,984 | 18,143\n18,433 | 30,120 | 25,134"  # Yuma's figures last: no column larger than the rest
    assert elections.halves_figures(left, no_total) == []
    assert elections.labelled_figures("PROPOSITION 310\nYES | 14,788 | 22,088 | 1,l44,495 |") == []  # garbled total: unread
    assert (
        elections.labelled_figures(
            "PROPOSITION 308\nThe votes for and against it in November 2022 were canvassed in December 2022."
        )
        == []
    )
    assert (
        elections.labelled_figures(
            "PROPOSITION 310\nYES | [?] | [?] |\nJUDGE OF THE SUPERIOR COURT\nShall X be retained?\nYES | 52,939 | 1,401,220 |"
        )
        == []
    )


def test_halves_of_equal_length_are_still_paired_on_their_shared_column():
    """A left half with an extra row of figures at the top and a right half with an extra summary row at the bottom:
    zipped in order every value would shift by a row."""
    left = "TOTALS | 4,000 | 9,999\nProposition 100\nYES | 2,263 | 132,380 | 3,269\nNO | 2,185 | 128,437 | 4,473"
    right = "32,380 | 3,269 | 228,928\n28,437 | 4,473 | 232,276\n470,000 | 1 | 2 | 470,003"
    assert elections.halves_figures(left, right) == [(100, "yes", 228928), (100, "no", 232276)]


def test_the_results_page_heading_counts_so_a_conflict_leaves_the_figure_out(tmp_path):
    """2022: p1512 is headed "ELECTION RESULTS ON PROPOSITION 308" and prints No 1,189,872; the canvass p1524 has
    1,189,877. The readers disagree across pages, so No is not filled."""
    canvass = "PROPOSITION 308\nYES | 14,491 | 1,250,320 |\nNO | 10,843 | 1,189,877 |"
    box = "ELECTION RESULTS ON PROPOSITION 308\nYes | 1,250,320 | | No | 1,189,872"
    for reader in ("glm-ocr", "claude-fable"):
        _reading(tmp_path, "293252", "p1524", reader, canvass)
        _reading(tmp_path, "293252", "p1512", reader, box)
    got = elections.vlm_votes({308}, [("293252", 1524), ("293252", 1512)], root=tmp_path)
    assert got.get((308, "yes"), (None,))[0] == 1250320 and (308, "no") not in got


def test_a_roster_reading_s_run_together_cells_lost_marks_and_county_rows_are_not_members():
    """2016: "1. Steve Pierce (R)"; 2018: "10 CLODFELTER, Todd Tucson", the party mark lost, so the member below is in
    10, not 9; 2019-2021: a table cell holding both of a district's members; 2021: "Pinal" read as a member, which must
    not make a real member look like a misread."""
    text = vlm.plain(
        "MEMBERS OF THE HOUSE OF REPRESENTATIVES\n1. Steve Pierce (R) Prescott\n"
        "9 FRIESE, Randall D Tucson\nPOWERS HANNLEY, Pamela D Tucson\n10 CLODFELTER, Todd Tucson\n"
        "ENGEL, Kirsten D Tucson\n17 Jennifer PawlikJeff Weninger D Chandler\n"
        "27 Reginald Bolding, Jr.Diego D Laveen\n16 Pinal R Mesa"
    )
    seen = rosters.parse_pages([(7, rosters.vlm_page_text(text))], [])
    by = {v["name"]: v for v in seen}
    assert by["Steve Pierce"]["district"] == 1
    assert (by["CLODFELTER, Todd"]["party"], by["CLODFELTER, Todd"]["district"]) == (None, 10)
    assert by["ENGEL, Kirsten"]["district"] == 10
    ocr = [
        {"chamber": "house", "name": n, "party": p, "district": d, "counties": [], "home": "X", "page": 7}
        for n, p, d in [
            ("Jennifer Pawlik", "D", 17),
            ("Jeff Weninger", "R", 17),
            ("Reginald Bolding, Jr", "D", 27),
            ("Diego Espinoza", "D", 19),
            ("CLODFELTER, Todd", "R", 10),
        ]
    ]
    merged, stats = rosters.merge_vlm(ocr, seen, 2019)
    names = {m["name"]: m for m in merged}
    assert names["Jeff Weninger"]["party"] == "R" and "Jennifer Pawlik" in names
    assert "Reginald Bolding, Jr" in names and "Diego Espinoza" in names and "Pinal" not in names
    assert stats["run_together"] == 2 and stats["vlm_only_ignored"] == 1


def test_a_reading_s_district_gives_way_where_it_would_overfill_a_district():
    """A member both readings hold, the reading's district would put three in a House district the page OCR's does not."""
    seen = [
        {"chamber": "house", "name": n, "party": "R", "district": d, "counties": [], "home": "X", "page": 7}
        for n, d in [("Vince Leach", 9), ("Randall Friese", 9), ("Pamela Powers Hannley", 9)]
    ]
    ocr = [dict(v, district=11 if v["name"] == "Vince Leach" else 9) for v in seen]
    merged, stats = rosters.merge_vlm(ocr, seen, 2018)
    assert {m["name"]: m["district"] for m in merged}["Vince Leach"] == 11 and stats["district_from_ocr"] == 1


def test_a_correction_rests_on_the_county_sum_where_the_book_prints_the_figure_twice(tmp_path):
    """2022's Prop 130: 1,478,583 in the proclamation and the canvass (whose counties add up to it), 1,478,503 in the
    measure's own results box; the page OCR's 1,476,583 is corrected and the misprint noted."""
    row = (
        "PROPOSITION 130\nYES | 15,721 | 28,638 | 35,107 | 12,996 | 6,052 | 1,302 | 3,206 | 883,519 | 45,385 | 24,797 |"
        " 228,971 | 84,257 | 7,363 | 74,592 | 26,677 | 1,478,583 |"
    )
    box = "ELECTION RESULTS ON PROPOSITION 130\n| Yes | 1,478,503 | | No | 840,299 |"
    for reader in ("glm-ocr", "deepseek-ocr-2"):
        _reading(tmp_path, "293252", "p1524", reader, row)
        _reading(tmp_path, "293252", "p1481", reader, box)
    summed: set = set()
    seen = elections.reader_figures({130}, [("293252", 1481), ("293252", 1524)], root=tmp_path, summed=summed)
    assert seen[(130, "yes")] == {"glm-ocr": {1478583, 1478503}, "deepseek-ocr-2": {1478583, 1478503}}
    assert {f for n, s, f in summed if (n, s) == (130, "yes")} == {1478583}
    # no single figure from every page: a figure filled from the readers alone is the counties' sum
    assert elections.vlm_votes({130}, [("293252", 1481), ("293252", 1524)], root=tmp_path)[(130, "yes")] == (
        1478583,
        "deepseek-ocr-2+glm-ocr",
    )


def test_readers_that_differ_fill_a_side_only_with_the_counties_sum_two_of_them_read(tmp_path):
    """1976's Prop 106 yes: 225,488 in two readings, whose counties add up to it, and 225,498 in a third."""
    good = "Proposition 106 SCR 1012\nYES | 1,950 | 138,545 | 84,993 | 225,488 |"
    bad = "Proposition 106 SCR 1012\nYES | 1,950 | 135,545 | 84,993 | 225,498 |"
    _reading(tmp_path, "252959", "p0050", "glm-ocr", good)
    _reading(tmp_path, "252959", "p0050", "claude-fable", good)
    _reading(tmp_path, "252959", "p0050", "deepseek-ocr-2", bad)
    assert elections.vlm_votes({106}, [("252959", 50)], root=tmp_path)[(106, "yes")] == (225488, "claude-fable+glm-ocr")
    # one reader alone giving the sum is not enough
    _reading(tmp_path, "252959", "p0050", "claude-fable", bad)
    assert (106, "yes") not in elections.vlm_votes({106}, [("252959", 50)], root=tmp_path)


def test_an_over_full_chamber_loses_misreads_but_not_members_whose_first_name_looks_like_a_surname():
    """2001: "OHallerar, +; KL" (11) beside O'Halleran (1) is a misread; 2019: Robert Meza is not "Bret Roberts",
    2017: Ben Toma is not "Thomas R. Shope, Jr"."""

    def row(n, d, page=7):
        return {"chamber": "senate", "name": n, "party": "R", "district": d, "counties": [], "home": "X", "page": page}

    seen = [row(f"Member{chr(65 + i // 26)}{chr(65 + i % 26)} Number", i + 1) for i in range(27)]
    seen += [row("O'Halleran, Tom", 28), row("Bret Roberts", 29), row("Thomas R. Shope, Jr", 30)]
    ocr = [dict(v) for v in seen] + [row("OHallerar, +; KL", 11), row("Robert Meza", 30), row("Ben Toma", 22)]
    merged, stats = rosters.merge_vlm(ocr, seen, 2001)
    names = {m["name"] for m in merged}
    assert "OHallerar, +; KL" not in names and {"Robert Meza", "Ben Toma"} <= names


def test_a_reading_s_math_marks_read_as_print():
    """2000: "Updike, Galen ($R$)$^1$", an appointee with a footnote; "$^{*}$" a footnote star; "*Ruiz" (1991)."""
    text = rosters.vlm_page_text("Updike, Galen ($R$)$^1$ Mesa 29")
    row = rosters.parse_line(text)
    assert row is not None and row["party"] == "R" and row["district"] == 29
    assert rosters.starred("Andrea Dalessandro$^{*}$ (D) Sahuarita") == {"dalessandro"}
    seen = [{"chamber": "house", "name": "*Ruiz, Armando", "party": "D", "district": 23, "counties": [], "home": "X", "page": 7}]
    merged, _ = rosters.merge_vlm([], seen, 1991)
    assert merged[0]["name"] == "Ruiz, Armando"


def test_a_cell_holding_a_district_s_two_members_is_split_and_mixed_case_surnames_are_not_counties():
    """2020's House: "13 | DUNN, Timothy M. OSBORNE, Joanne | R | Yuma |" with "R | Goodyear |" below; "DeGRAZIA,"
    is a surname, not a misread Graham; "16 FARNSWORTH, David C. Mesa" lost its party mark."""
    text = (
        "13 | DUNN, Timothy M. OSBORNE, Joanne | R | Yuma |\nR | Goodyear |\n"
        "14 | FRIESE, Randall POWERS HANNLEY, Pamela | D | Tucson |\n\nD | Tucson |"
    )
    lines = rosters.vlm_page_text(text).splitlines()
    assert lines == [
        "13 DUNN, Timothy M. R Yuma",
        "OSBORNE, Joanne R Goodyear",
        "14 FRIESE, Randall D Tucson",
        "POWERS HANNLEY, Pamela D Tucson",
    ]
    got = rosters.parse_pages([(9, "HOUSE OF REPRESENTATIVES\n" + "\n".join(lines))], [])
    assert [(m["name"], m["district"], m["home"]) for m in got] == [
        ("DUNN, Timothy M", 13, "Yuma"),
        ("OSBORNE, Joanne", 13, "Goodyear"),
        ("FRIESE, Randall", 14, "Tucson"),
        ("POWERS HANNLEY, Pamela", 14, "Tucson"),
    ]
    row = rosters.parse_line(rosters._fix_counties("10 DeGRAZIA, Domingo D Tucson"))
    assert row is not None and row["name"] == "DeGRAZIA, Domingo"
    row = rosters.parse_line(rosters.vlm_page_text("16 FARNSWORTH, David C. Mesa"))
    assert row is not None and row["district"] == 16


def test_a_starred_member_takes_the_footnote_with_as_many_stars_unless_the_count_is_in_doubt():
    """2018: "13 KERR, Sine* R Buckeye" and "*Sworn in January 8, 2018 to replace Steve Montenegro ..."; two Grays
    (2006) told apart by given name; 2024's reading gives two footnotes "****", so neither is used."""
    page = (
        "13 KERR, Sine* R Buckeye\n21 GRAY, Rick** R Sun City\n19 Gray, Chuck R Mesa\n"
        "*Sworn in January 8, 2018 to replace Steve Montenegro who resigned December 15, 2017.\n"
        "**Sworn in January 19, 2018 to replace Debbie Lesko who resigned January 8, 2018."
    )
    members = [{"name": n, "page": 6} for n in ("KERR, Sine", "GRAY, Rick", "Gray, Linda")]
    rosters.footnote_notes(members, [(6, page)])
    assert [m.get("note", "")[:20] for m in members] == ["Sworn in January 8, ", "Sworn in January 19,", ""]
    doubtful = (
        "NARDOZZI, Deborah**** D Scottsdale\n****Sworn in February 4, 2024 to replace Representative Jevin Hodge.\n"
        "****Representative Jevin Hodge was sworn in February 2, 2024 to fill a vacancy."
    )
    members = [{"name": "NARDOZZI, Deborah", "page": 7}]
    rosters.footnote_notes(members, [(7, doubtful)])
    assert "note" not in members[0]
    # the replaced member is not given the note of the one who replaced them (2014's Crandells)
    members = [{"name": "Chester Crandell", "page": 7}, {"name": "Alice Crandell", "page": 7}]
    rosters.footnote_notes(
        members,
        [
            (
                7,
                "Chester Crandell (R) Heber\nAlice Crandell* (R) Heber\n"
                "*Sworn in September 24, 2014 to replace Senator Chester Crandell who died.",
            )
        ],
    )
    assert "note" not in members[0] and members[1]["note"].startswith("Sworn in September 24")
    assert rosters._clean('SHOPE, Thomas "T.J."') == 'SHOPE, Thomas "T.J."'


def test_a_reading_s_two_members_run_together_are_split_where_lowercase_meets_a_capital():
    """2019: "13 | Maricopa, Yavapai, Yuma | Timothy DunnJoanne Osborne | R | YumaGoodyear |" then "R |  |";
    "Domingo DeGrazia" is one name."""
    lines = rosters._split_pairs(
        [
            "13 | Maricopa, Yavapai, Yuma | Timothy DunnJoanne Osborne | R | YumaGoodyear | ",
            "R |  | ",
            "10 | Pima | Domingo DeGraziaKirsten Engel | D | TucsonTucson | ",
            "D | ",
        ]
    )
    assert lines == [
        "13 | Maricopa, Yavapai, Yuma | Timothy Dunn | R | Yuma |",
        "Joanne Osborne | R | Goodyear |",
        "10 | Pima | Domingo DeGrazia | D | Tucson |",
        "Kirsten Engel | D | Tucson |",
    ]


def test_both_parties_in_one_cell_and_a_misread_party_cell():
    """2021: "14 | Cochise,Graham,Greenlee,Pima | Gail GriffinBecky Nutt | RR | HerefordClifton |", no row below;
    "DRDR" for two Democrats is misread, so the page OCR's party stands."""
    lines = rosters._split_pairs(
        [
            "14 | Cochise,Graham,Greenlee,Pima | Gail GriffinBecky Nutt | RR | HerefordClifton | ",
            "15 | Maricopa | Robert MezaRaquel Terán | DRDR | PhoenixPhoenix | ",
        ]
    )
    assert lines == [
        "14 | Cochise,Graham,Greenlee,Pima | Gail Griffin | R | Hereford |",
        "Becky Nutt | R | Clifton |",
        "15 | Maricopa | Robert Meza | ? | Phoenix |",
        "Raquel Terán | ? | Phoenix |",
    ]
    got = rosters.parse_pages([(9, "HOUSE OF REPRESENTATIVES\n" + rosters.vlm_page_text("\n".join(lines)))], [])
    assert [(m["name"], m["district"], m["party"]) for m in got][-2:] == [("Robert Meza", 15, None), ("Raquel Terán", 15, None)]


def test_a_page_ocr_only_row_in_a_full_district_of_a_full_chamber_is_a_misread_not_a_member():
    """2001, 2003: "oor Tim" for Weiers, "HUFFNAD, SLEVE" beside Gullett and Tully though Huffman sits in 26."""
    names = [
        f"{s}, Member"
        for s in (
            "Adams Abbott Baker Barnes Carter Cole Davis Dunn Evans Ellis Fox Frank Gray Grant Hale"
            " Hill Irwin Ives Jones Judd Keller Kent Lane Lowe Mason Moore Nash Noble Owens Olsen Price Poole Quinn Quill"
            " Reyes Rowe Stone Shaw Tate Todd Upton Usher Vance Vail Wade Webb Xu Xiong Young York Zane Zeller Abel Bray"
            " Cobb Dale Eddy Ford Glenn Hart"
        ).split()
    ]
    names[50:52] = ["Huffman, Steve", "Weiers, Jim"]
    seen = [
        {"chamber": "house", "name": n, "party": "R", "district": i // 2 + 1, "counties": [], "home": "X", "page": 9}
        for i, n in enumerate(names)
    ]
    ocr = [dict(v) for v in seen] + [
        {"chamber": "house", "name": "HUFFNAD, SLEVE", "party": "R", "district": 11, "counties": [], "home": "X", "page": 10},
        {"chamber": "house", "name": "oor Tim", "party": "R", "district": 16, "counties": [], "home": "X", "page": 10},
    ]
    merged, stats = rosters.merge_vlm(ocr, seen, 2003)
    got = {m["name"] for m in merged}
    assert len(merged) == 60 and "HUFFNAD, SLEVE" not in got and "oor Tim" not in got and "Huffman, Steve" in got


def test_internal_reader_names_are_published_by_role():
    from azlex_tools.ocr import vlm

    assert vlm.public_label("claude-fresh+claude-fresh-sonnet-near") == "vision-model-1+vision-model-2-near"
    assert vlm.public_label("claude-fable+glm-ocr") == "vision-model-3+glm-ocr"
    assert vlm.public_label("glm-ocr") == "glm-ocr" and vlm.public_label(None) is None


def test_an_unknown_internal_reader_name_fails_rather_than_publish():
    import pytest

    from azlex_tools.ocr import vlm

    assert vlm.public_label("CLAUDE-FRESH+glm-ocr") == "vision-model-1+glm-ocr"
    for bad in ("claude-sonnet-1", "claude-fresh2"):  # a catch-all had folded these into another reader's role
        with pytest.raises(ValueError):
            vlm.public_label(bad)


def test_a_county_cell_wrapped_below_its_members_and_over_the_page_break():
    """2013 on, a district's county cell wraps below its rows. 2017 House (Session Laws p. 7): "4 Maricopa, Charlene
    Fernandez D Yuma", "Pima, Jesus Rubalcava D Yuma", the notes, then "Pinal," and "Yuma": every member of the
    district has all four. 2019 Senate (pp. 10-11): "13 Maricopa, Sine Kerr R Buckeye", "Yavapai," and, atop the next
    page under its column heads, "Yuma". The vision reading cut both cells ("Maricopa, Pima,"; "13 Maricopa, Sine Kerr
    R Buckeye Yavanai"): where its cell ends on a comma and holds only some of the page OCR's counties, the page
    OCR's stand. A cell printed whole ("3 Pima Olivia Cajero Bedford", 2013) keeps the reading's."""
    house = "\n".join(
        [
            "MEMBERS OF THE HOUSE OF REPRESENTATIVES",
            "District County Member Party Home City",
            "3 Pima Sally Ann Gonzales D Tucson",
            "Macario Saldate D Tucson",
            "4 Maricopa, Charlene Fernandez D Yuma",
            "Pima, Jesus Rubalcava D Yuma",
            "(resigned July 28,2017)",
            "Pinal,",
            "Yuma",
            "5 La Paz, Regina Cobb R Kingman",
            "Mohave Paul Mosley R Lake Havasu City",
        ]
    )
    senate = [
        "MEMBERS OF THE SENATE",
        "District County Member Party Home City",
        "12 Maricopa, Eddie Farnsworth R Gilbert",
        "Pinal",
        "13 Maricopa, Sine Kerr R Buckeye",
        "Yavapai,",
    ]
    next_page = ["District County Member Party Home City", "Yuma", "14 Cochise, David Gowan R Sierra Vista", "Pima"]
    got = rosters.parse_pages([(7, house), (10, "\n".join(senate)), (11, "\n".join(next_page))])
    counties = {m["name"]: ", ".join(m["counties"]) for m in got}
    assert counties["Charlene Fernandez"] == counties["Jesus Rubalcava"] == "Maricopa, Pima, Pinal, Yuma"
    assert counties["Macario Saldate"] == "Pima" and counties["Paul Mosley"] == "La Paz, Mohave"
    assert counties["Sine Kerr"] == "Maricopa, Yavapai, Yuma" and counties["David Gowan"] == "Cochise, Pima"
    seen = rosters.parse_pages(
        [(10, "MEMBERS OF THE SENATE\n13 Maricopa, Sine Kerr R Buckeye Yavanai\n14 Cochise, David Gowan R Sierra Vista")]
    )
    merged, _ = rosters.merge_vlm([m for m in got if m["chamber"] == "senate"], seen, 2019)
    assert {m["name"]: ", ".join(m["counties"]) for m in merged}["Sine Kerr"] == "Maricopa, Yavapai, Yuma"
    whole = rosters.parse_pages([(11, "MEMBERS OF THE SENATE\n3 Pima Olivia Cajero Bedford D Tucson")])
    ocr = [dict(whole[0], counties=["Pima", "Pinal", "Yuma"])]  # run-on lines the page OCR gave the wrong row (2013)
    merged, _ = rosters.merge_vlm(ocr, whole, 2013)
    assert merged[0]["counties"] == ["Pima"]
