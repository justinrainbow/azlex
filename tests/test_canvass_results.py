from azlex_tools.elections import canvass_results as C


def _row(y, cells, x0=180, step=38):
    """Words of one table row: text cells at the left, figures from x0 a column apart."""
    out, x = [], 30
    for t in cells[0].split():
        out.append((x, y, x + 20, y + 8, t))
        x += 24
    for i, t in enumerate(cells[1:]):
        if t is not None:
            cx = x0 + i * step
            out.append((cx - 10, y, cx + 10, y + 8, t))
    return out


HEAD_ORDER = ["TOTAL", *C.COUNTIES]  # 1998-2014: the TOTAL first


def _page(rows):
    words = []
    for i, c in enumerate(HEAD_ORDER):
        cx = 180 + i * 38
        words.append(
            (
                cx - 10,
                60,
                cx + 10,
                68,
                "".join(chr(ord(ch) - 29) if 62 <= ord(ch) <= 122 else ch for ch in c) if c != "La Paz" else "/D3D]",
            )
        )
    y = 80
    for r in rows:
        words += _row(y, r)
        y += 14
    return words


def test_a_candidate_marked_with_a_long_label_is_read():
    # the lines as the 2002, 2006 and 2010 general canvasses' text layers print them; each was dropped before
    assert C._labelled("(KYRSTEN SINEMA) Kyrsten Sinema") == {"party": "IND", "name": "Kyrsten Sinema", "win": False}
    assert C._labelled("(INDEPENDENT) Dave Ewoldt")["party"] == "IND"  # pyright: ignore[reportOptionalSubscript]
    assert C._labelled('(INDEPENDENT "NONPARTISAN") Harley Meyer---') == {"party": "IND", "name": "Harley Meyer", "win": False}
    assert C._labelled("(REFORM PARTY) Stanley Lenihan")["party"] == "REFORM PARTY"  # pyright: ignore[reportOptionalSubscript]
    naumoff = C._labelled("(Write-In) Selena A. Naumoff (Write-In)")
    assert naumoff["party"] is None and C.write_in_of(naumoff["name"]) == ("Selena A. Naumoff", True)  # pyright: ignore[reportOptionalSubscript]
    assert C._labelled("(Total Eligible Registration) 1,234") is None and C._labelled("(Some Label) Jo Doe") is None
    maricopa = C.COUNTIES.index("Maricopa")
    fig = lambda total, m: [total] + [m if i == maricopa else "---" for i in range(15)]  # noqa: E731
    rows = [["STATE SENATOR - DISTRICT NO.", "28"], ["(INDEPENDENT) Dave Ewoldt", *fig("1,645", "1,645")],
            ["(Write-In) Ray J. Caplette", *fig("7", "7")]]  # fmt: skip
    got = [r for r in C.parse_page(_page(rows)) if r["kind"] == "candidate"]
    assert [(r["party"], r["name"], r["figures"]["TOTAL"]) for r in got] == [
        ("IND", "Dave Ewoldt", 1645),
        (None, "Ray J. Caplette (Write-In)", 7),  # the label's write-in mark kept for write_in_of
    ]
    # a long label pushes the name's last word past the counties' edge (2010 LD27): it is the name's, not dropped
    words = _page([["STATE REPRESENTATIVE - DISTRICT NO.", "27"]])
    cx = 180 + (1 + maricopa) * 38
    words += [(30, 108, 70, 116, "(VOTE"), (74, 108, 120, 116, "INDEPENDENT"), (124, 108, 140, 116, "VOTE)"),
              (144, 108, 160, 116, "Gene"), (164, 108, 200, 116, "Chewning"), (cx - 10, 108, cx + 10, 116, "4,526")]  # fmt: skip
    [gene] = [r for r in C.parse_page(words) if r["kind"] == "candidate"]
    assert (gene["party"], gene["name"]) == ("IND", "Gene Chewning")


def test_a_shifted_heading_reads_back():
    assert C.unshift("727$/") == "TOTAL" and C.unshift("0DULFRSD") == "Maricopa"


def test_a_race_and_its_candidates_are_read_by_column_and_checked():
    maricopa = C.COUNTIES.index("Maricopa")
    yuma = C.COUNTIES.index("Yuma")
    fig = lambda total, m, y: [total] + [m if i == maricopa else y if i == yuma else "---" for i in range(15)]
    rows = [
        ["STATE SENATOR - DISTRICT NO.", "5"],
        ["(DEM) Herb Guenther *", *fig("12,500", "1,750", "10,750")],
        ["(REP) Larry Nelson", *fig("10,503", "1,483", "9,000")],
        ["(IND) Jo Doe (Write-In)", *fig("7", "5", "1")],
        ["* Elected"],
    ]
    got = [r for r in C.parse_page(_page(rows)) if r["kind"] != "line"]
    assert got[0] == {"kind": "race", "race": "STATE SENATOR - DISTRICT NO. 5", "closed": True}
    herb = got[1]
    assert (herb["party"], herb["name"], herb["winner"]) == ("DEM", "Herb Guenther", True)
    assert herb["figures"]["TOTAL"] == 12500 and herb["figures"]["Maricopa"] == 1750 and herb["figures"]["Yuma"] == 10750
    assert C._check(herb["figures"]) is None
    assert C._check(got[3]["figures"]) == "counties sum to 6, TOTAL 7"  # a misread figure is flagged, not kept as checked
    assert len(got) == 4  # the footnote is no race


def test_a_figure_split_at_its_comma_is_one():
    line = [(10, 0, 20, 8, "31"), (21, 0, 40, 8, ",695"), (60, 0, 80, 8, "6,701")]
    assert [w[4] for w in C._join_split(line)] == ["31,695", "6,701"]


def test_the_1974_1980_house_headings_name_the_house_and_their_rows_are_kept():
    # the headings as the readings of the scans give them: canvass1974ge p1, 1976ge p2, 1978ge p1, 1980ge p3 (no "in
    # Congress"); each was "U.S. Representative," before, no office, so every row under it was dropped
    for heading, n in (
        ("U. S. REPRESENTATIVE, DIST. NO. 1", 1),
        ("U.S. REPRESENTATIVE, DIST. NO. 2", 2),
        ("U.S. REPRESENTATIVE, Dist. 1", 1),
        ("U.S. REPRESENTATIVE, DIST. 4", 4),
        ("UNITED STATES REPRESENTATIVE, DISTRICT 2", 2),
    ):
        assert C.office_of(heading) == ("U.S. Representative in Congress", n), heading
    assert C.office_of("UNITED STATES REPRESENTATIVE IN CONGRESS, District 5") == ("U.S. Representative in Congress", 5)
    assert C.office_of("STATE REPRESENTATIVE - DISTRICT NO. 5") == ("State Representative", 5)
    rhodes = {"file": "data/research/sos/canvass/1974/files__hist__canvass1974ge.pdf", "page": 1, "name": "John J. Rhodes",
              "race": "U. S. REPRESENTATIVE, DIST. NO. 1", "read": "claude-fresh+glm-ocr", "votes": 63847}  # fmt: skip
    kept, dropped = C.placed_only([rhodes])
    assert kept == [rhodes] and dropped == 0


def test_offices_and_elections_are_named():
    assert C.office_of("STATE SENATOR - DISTRICT NO. 5") == ("State Senator", 5)
    assert C.office_of("U.S. REPRESENTATIVE IN CONGRESS - DISTRICT NO. 7") == ("U.S. Representative in Congress", 7)
    assert C.office_of("Governor") == ("Governor", None)
    assert C.office_of("State Senate - District No. 18") == ("State Senator", 18)
    assert C.office_of("(LBT) U.S. Representative in Congress - District No. 3") == ("U.S. Representative in Congress", 3)
    assert (
        C.office_of("Democratic (DEM) 47.27 92.38 PRESIDENT OF THE UNITED STATES Democratic")[0]
        == "President of the United States"
    )
    assert C.election_of("2018__2018_0910_signed_statewide_canvass.pdf", 2018) == "2018 Primary"
    assert C.election_of("2018__2018_1203_signed_official_statewide_canvass.pdf", 2018) == "2018 General"
    assert C.election_of("2025-SE-Primary-Canvass-0731.pdf", 2025) == "2025 Special Primary"


def test_an_election_whose_session_has_not_begun_is_kept_beside_its_own_year(tmp_path):
    import json

    root = tmp_path / "ars"
    (root / "2025" / "57th-legislature-1st-regular-session").mkdir(parents=True)
    (root / "2026" / "57th-legislature-2nd-regular-session").mkdir(parents=True)
    row = {"race": "STATE SENATOR - DISTRICT NO. 5", "party": "DEM", "name": "A B", "write_in": False, "winner": True,
           "votes": 10, "counties": {"Pima": 10}, "page": 1, "checks": None, "read": "text", "url": "u"}  # fmt: skip
    results = tmp_path / "r.jsonl"
    results.write_text(
        "\n".join(
            json.dumps({"file": f, **row})
            for f in ("2024_Primary_Canvass.pdf", "20260806_Primary_Canvass.pdf", "1990_General.pdf")
        )  # fmt: skip
    )
    counts = C.write_sessions(results, root)
    assert counts == {"57th-legislature-1st-regular-session": 1, "57th-legislature-2nd-regular-session": 1, "skipped 1990": 1}
    _, rows = C.load_session(root / "2026" / "57th-legislature-2nd-regular-session" / C.OUT_NAME)
    assert rows[0]["election"] == "2026 Primary" and rows[0]["district"] == 5 and rows[0]["checked"]


def test_a_readers_table_is_read_by_its_header_with_blank_counties():
    text = "\n".join(
        [
            " | " + " | ".join([*C.COUNTIES, "TOTAL"]) + " | ",
            "State Senator - District No.12 | ",
            '(DEM) Denise "Mitzi" Epstein* | ' + " | ".join(["-"] * 7 + ["70,499"] + ["-"] * 7) + " | 70,499 | ",
            "(REP) Cara Vicini | " + " | ".join(["-"] * 7 + ["50,796"] + ["-"] * 7) + " | 50,797 | ",
        ]
    )
    a, b = C.reading_rows(text)
    assert (a["race"], a["party"], a["name"], a["winner"]) == (
        "State Senator - District No.12",
        "DEM",
        'Denise "Mitzi" Epstein',
        True,
    )
    assert a["figures"]["Maricopa"] == 70499 and a["figures"]["TOTAL"] == 70499 and a["figures"]["Pima"] is None
    assert C._check(a["figures"]) is None and C._check(b["figures"]) == "counties sum to 50,796, TOTAL 50,797"


def test_two_readers_alike_mend_an_ocr_row():
    ocr = [{"race": "R", "party": "DEM", "name": "Ann Lee", "write_in": False, "winner": True, "votes": None,
            "counties": {"Pima": 5}, "page": 3, "read": "ocr", "checks": "no TOTAL"}]  # fmt: skip
    got = {"party": "DEM", "name": "Ann Lee", "race": "R", "winner": True, "write_in": False,
           "figures": {"Pima": 7, "Yuma": 3, "TOTAL": 10}}  # fmt: skip
    rows, n = C.mend(ocr, {"glm-ocr": [got], "deepseek-ocr-2": [dict(got)]}, 3)
    assert n == 1 and rows[0]["votes"] == 10 and rows[0]["checks"] is None and rows[0]["read"] == "deepseek-ocr-2+glm-ocr"
    other = {**got, "figures": {"Pima": 6, "Yuma": 4, "TOTAL": 10}}  # the readers disagree: the OCR's row stays
    rows, n = C.mend(ocr, {"glm-ocr": [got], "deepseek-ocr-2": [other]}, 3)
    assert n == 0 and rows[0]["checks"] == "no TOTAL"


def test_a_winners_asterisk_the_ocr_lost_is_kept_where_two_models_print_it():
    ocr = [{"race": "R", "party": "REP", "name": "Andy Biggs", "write_in": False, "winner": False, "votes": 10,
            "counties": {"Pima": 7, "Yuma": 3}, "page": 3, "read": "ocr", "checks": None}]  # fmt: skip
    got = {"party": "REP", "name": "Andy Biggs", "race": "R", "winner": True, "write_in": False,
           "figures": {"Pima": 7, "Yuma": 3, "TOTAL": 10}}  # fmt: skip
    rows, _ = C.mend(ocr, {"glm-ocr": [got], "deepseek-ocr-2": [dict(got)]}, 3)
    assert rows[0]["winner"] is True and rows[0]["read"] == "ocr"
    # one model alone (its second prompt is the same model), or a reader without the mark: the OCR's reading stays
    rows, _ = C.mend(ocr, {"deepseek-ocr-2": [got], "deepseek-ocr-2-free": [dict(got)]}, 3)
    assert rows[0]["winner"] is False
    rows, _ = C.mend(ocr, {"glm-ocr": [got], "deepseek-ocr-2": [{**got, "winner": False}]}, 3)
    assert rows[0]["winner"] is False
    # the OCR's own mark is never taken off
    rows, _ = C.mend([{**ocr[0], "winner": True}], {"glm-ocr": [{**got, "winner": False}]}, 3)
    assert rows[0]["winner"] is True


def test_a_candidates_line_run_into_the_heading_and_a_piece_of_a_two_line_name():
    ocr = [
        {"race": "(REP) Bradley D. Bettencourt a", "party": "REP", "name": "Sage Stroh", "write_in": True, "winner": False,
         "votes": None, "counties": {"Coconino": 25}, "page": 8, "read": "ocr", "checks": "no TOTAL"},
        {"race": "State Representative District No. 10", "party": "DEM", "name": '"Robbie"', "write_in": False,
         "winner": False, "votes": None, "counties": {"Apache": 23}, "page": 8, "read": "ocr", "checks": "no TOTAL"},
    ]  # fmt: skip
    got = [
        {"party": "REP", "name": "Sage Stroh", "race": "State Representative - District No. 9", "winner": False,
         "write_in": True, "figures": {"Maricopa": 251, "TOTAL": 251}},
        {"party": "DEM", "name": 'Robert "Robbie" Hernandez McDonald Jr.', "race": "State Representative - District No. 10",
         "winner": False, "write_in": True, "figures": {"Maricopa": 26, "Pinal": 6, "TOTAL": 32}},
    ]  # fmt: skip
    rows, _ = C.mend(ocr, {"glm-ocr": got, "deepseek-ocr-2": [dict(g) for g in got]}, 8)
    assert [(r["race"], r["name"], r["votes"]) for r in rows] == [
        ("State Representative - District No. 9", "Sage Stroh", 251),
        ("State Representative - District No. 10", 'Robert "Robbie" Hernandez McDonald Jr.', 32),
    ]
    # the readers without the whole name: the OCR's piece stays for a person to see
    rows, _ = C.mend(ocr[1:], {"glm-ocr": got[:1], "deepseek-ocr-2": [dict(got[0])]}, 8)
    assert [r["name"] for r in rows if r["party"] == "DEM"] == ['"Robbie"']


def test_write_in_marks_and_their_ocr_variants_come_off_the_name():
    assert C.write_in_of("Steven Watts (Write-In}") == ("Steven Watts", True)
    assert C.write_in_of("Luis Acle {Write-in}") == ("Luis Acle", True)
    assert C.write_in_of("William Josué Pounds IV (Write-") == ("William Josué Pounds IV", True)
    assert C.write_in_of("Zachary Schul (Write-Iin)") == ("Zachary Schul", True)
    assert C.write_in_of("Kari  Lake") == ("Kari Lake", False)


def test_the_feed_is_mended_page_by_page_from_both_readers_files(tmp_path):
    head = " | " + " | ".join([*C.COUNTIES, "TOTAL"]) + " | "
    figs = ["-"] * 7 + ["70,499"] + ["-"] * 7 + ["70,499"]
    body = "\n".join(
        [
            head,
            "(DEM) Ann Lee* | " + " | ".join(figs) + " | ",
            "(REP) Bo Ray | " + " | ".join(["-"] * 7 + ["9"] + ["-"] * 7 + ["9"]) + " | ",
        ]
    )
    d = tmp_path / "2024__x"
    d.mkdir()
    for reader in ("glm-ocr", "deepseek-ocr-2"):
        (d / f"p0002.{reader}.md").write_text(f"---\nreader: {reader}\n---\n{body}\n")
    rows = [
        {"file": "c/2024/2024__x.pdf", "url": "u", "race": "STATE SENATOR DISTRICT NO. 2", "party": "DEM", "name": "Ann Lee",
         "write_in": False, "winner": True, "votes": None, "counties": {}, "page": 2, "read": "ocr", "checks": "no TOTAL"},
        {"file": "c/2024/2024__x.pdf", "url": "u", "race": "GOVERNOR", "party": "REP", "name": "Cy Do (Write-",
         "write_in": False, "winner": False, "votes": 4, "counties": {"Pima": 4}, "page": 1, "read": "text", "checks": None},
    ]  # fmt: skip
    out, stats = C.mend_feed(rows, root=tmp_path)
    assert stats == {"pages": 1, "settled": 2}
    assert [(r["page"], r["name"], r["votes"]) for r in out] == [(1, "Cy Do", 4), (2, "Ann Lee", 70499), (2, "Bo Ray", 9)]
    assert out[0]["write_in"] and out[2]["race"] == "GOVERNOR" and out[2]["file"] == "c/2024/2024__x.pdf"
    assert out[1]["read"] == "deepseek-ocr-2+glm-ocr"


def test_a_name_the_ocr_misread_is_settled_in_place_not_listed_twice():
    ocr = [{"race": "R", "party": "REP", "name": "Mlchele Reagau", "write_in": False, "winner": True, "votes": None,
            "counties": {}, "page": 3, "read": "ocr", "checks": "no TOTAL"},
           {"race": "R", "party": "DEM", "name": "Jo Smlth-Ortiz", "write_in": False, "winner": False, "votes": 9,
            "counties": {"Pima": 9}, "page": 3, "read": "ocr", "checks": None}]  # fmt: skip
    got = [{"party": "REP", "name": "Michele Reagan", "race": "R", "winner": True, "write_in": False,
            "figures": {"Maricopa": 82278, "TOTAL": 82278}},
           {"party": "DEM", "name": "Joanna Ortiz", "race": "R", "winner": False, "write_in": False,
            "figures": {"Pima": 9, "TOTAL": 9}}]  # fmt: skip
    rows, n = C.mend(ocr, {"glm-ocr": got, "deepseek-ocr-2": [dict(g) for g in got]}, 3)
    assert n == 1 and len(rows) == 2
    assert (rows[0]["name"], rows[0]["votes"], rows[0]["checks"]) == ("Michele Reagan", 82278, None)
    assert rows[1]["name"] == "Jo Smlth-Ortiz"  # checked already, and the same surname: neither replaced nor doubled


def test_one_reader_the_ocr_bears_out_settles_a_row_the_readers_do_not_agree_on():
    row = {"race": "R", "party": "DEM", "name": "Ann Lee", "write_in": False, "winner": False, "votes": None,
           "counties": {"Gila": 3532, "Pinal": 21494}, "page": 6, "read": "ocr", "checks": "no TOTAL"}  # fmt: skip
    glm = {"party": "DEM", "name": "Ann Lee", "race": "R", "winner": False, "write_in": False,
           "figures": {"Gila": 3532, "Pinal": 21494, "TOTAL": 25026}}  # fmt: skip
    rows, n = C.mend([row], {"glm-ocr": [glm], "deepseek-ocr-2": []}, 6)
    assert n == 1 and rows[0]["votes"] == 25026 and rows[0]["read"] == "glm-ocr+tesseract" and rows[0]["checks"] is None
    # the OCR puts a figure in a county the reader leaves blank: the column is in doubt, the row stays as read
    shifted = {**row, "counties": {"Graham": 3532, "Pinal": 21494}}
    rows, n = C.mend([shifted], {"glm-ocr": [glm]}, 6)
    assert n == 0 and rows[0]["checks"] == "no TOTAL"
    # a total the reader's sum makes but the OCR reads otherwise (a digit misread in both the cell and the total)
    rows, n = C.mend([{**row, "votes": 42500, "counties": {"Gila": 3532}}], {"glm-ocr": [glm]}, 6)
    assert n == 0


def test_two_readers_alike_outweigh_an_ocr_row_whose_own_figures_sum():
    ocr = [{"race": "R", "party": "REP", "name": "Kathleen Winn", "write_in": False, "winner": False, "votes": 6780,
            "counties": {"Coconino": 5528, "Graham": 1252}, "page": 2, "read": "ocr", "checks": None}]  # fmt: skip
    got = {"party": "REP", "name": "Kathleen Winn", "race": "R", "winner": False, "write_in": False,
           "figures": {"Cochise": 5528, "Graham": 1252, "TOTAL": 6780}}  # fmt: skip
    rows, n = C.mend(ocr, {"glm-ocr": [got], "deepseek-ocr-2": [dict(got)]}, 2)
    assert n == 1 and rows[0]["counties"] == {"Cochise": 5528, "Graham": 1252}
    rows, n = C.mend([{**ocr[0], "counties": {"Cochise": 5528, "Graham": 1252}}], {"glm-ocr": [got], "deepseek-ocr-2": [got]}, 2)
    assert n == 0  # the same figures: nothing to settle


def test_a_reader_whose_cells_drift_bears_out_the_digits_and_a_peer_the_columns():
    row = lambda name, figs: {"party": "REP", "name": name, "race": "LD 9", "winner": False, "write_in": False, "figures": figs}
    glm = [row("Kylie Barber", {"Maricopa": 35895, "TOTAL": 35895}), row("Mary Ann Mendoza", {"Maricopa": 35553, "TOTAL": 35553})]
    free = [row("Kylie Barber", {"Mohave": 35895, "TOTAL": 35895}), row("Mary Ann Mendoza", {"Mohave": 35553, "TOTAL": 35553})]
    ocr = [{"race": "LD 9", "party": "REP", "name": "Kylie Barber", "write_in": False, "winner": False, "votes": None,
            "counties": {"Maricopa": 35395}, "page": 11, "read": "ocr", "checks": "no TOTAL"}]  # fmt: skip
    rows, n = C.mend(ocr, {"glm-ocr": glm, "deepseek-ocr-2-free": free}, 11)
    assert n == 2 and rows[0]["counties"] == {"Maricopa": 35895} and rows[0]["read"] == "glm-ocr+deepseek-ocr-2-free"
    assert rows[1]["name"] == "Mary Ann Mendoza" and rows[1]["counties"] == {"Maricopa": 35553}  # the OCR missed her
    # alone in its race, with no OCR row to place it: its columns rest on one reader, so it is not added
    rows, n = C.mend([], {"glm-ocr": glm[:1], "deepseek-ocr-2-free": free[:1]}, 11)
    assert n == 0 and rows == []
    # a checked OCR row is not outweighed by a digits-only witness
    checked = {**ocr[0], "votes": 35395, "counties": {"Maricopa": 35395}, "checks": None}
    rows, n = C.mend([checked], {"glm-ocr": glm, "deepseek-ocr-2-free": free}, 11)
    assert rows[0]["votes"] == 35395


def test_the_same_model_under_another_prompt_is_no_second_reader():
    r = {"party": "REP", "name": "Ann Lee", "race": "LD 9", "winner": False, "write_in": False,
         "figures": {"Maricopa": 9, "TOTAL": 9}}  # fmt: skip
    peer = {**r, "name": "Bo Ray", "figures": {"Maricopa": 4, "TOTAL": 4}}
    rows, n = C.mend([], {"deepseek-ocr-2": [r, peer], "deepseek-ocr-2-free": [r, peer]}, 1)
    assert n == 0


def test_a_page_read_in_halves_is_joined_row_by_row():
    left = "\n".join([
        "STATE OF ARIZONA OFF", "Apache Cochise Coconino", "STATE REPRESENTATIVE - DISTRICT NO. 24 | ",
        "(DEM) Lela Alston * | --- | --- | --- | --- | --- | --- | ", "(REP) Brian Kaufman | --- | --- | --- | --- | --- | --- | ",
    ])  # fmt: skip
    right = "\n".join([
        "nlee | La Paz | Maricopa | Mohave | Navajo | Pima | Pinal | Santa Cruz | Yavapai | Yuma | TOTAL | ",
        "--- | --- | 34,018 | --- | --- | --- | --- | --- | --- | --- | 34,018 | ",
        "--- | --- | 19,491 | --- | --- | --- | --- | --- | --- | --- | 19,491 | ",
    ])  # fmt: skip
    a, b = C.halves_rows(left, right)
    assert (a["race"], a["name"], a["winner"], a["figures"]["Maricopa"], a["figures"]["TOTAL"]) == (
        "STATE REPRESENTATIVE - DISTRICT NO. 24", "Lela Alston", True, 34018, 34018)  # fmt: skip
    assert C._check(b["figures"]) is None and b["figures"]["Apache"] is None
    # a candidate the left half lost: the rows are out of step, so the halves give nothing
    assert C.halves_rows(left.rsplit("\n", 1)[0], right) == []


def test_the_shared_columns_figure_cut_at_the_crop_is_read_whole():
    left = "STATE SENATOR - DISTRICT NO. 14 | \n(REP) Gail Griffin * | --- | 26,006 | --- | --- | 6,698 | 1,394 | "
    right = "nlee | La Paz | Maricopa | Mohave | Navajo | Pima | Pinal | Santa Cruz | Yavapai | Yuma | TOTAL | \n394 | --- | --- | --- | --- | 12,699 | --- | --- | --- | --- | 46,797 | "
    (g,) = C.halves_rows(left, right)
    assert g["figures"]["Greenlee"] == 1394 and C._check(g["figures"]) is None


def test_a_shared_column_comes_from_the_half_that_does_not_cut_it():
    left = "U.S. REPRESENTATIVE IN CONGRESS - DISTRICT NO. 4 | \n(REP) Hildy Angius * | - | - | - | - | - | - | 5,1 | "
    right = "nlee | La Paz | Maricopa | Mohave | Navajo | Pima | Pinal | Santa Cruz | Yavapai | Yuma | TOTAL | \n- | 5,279 | 3,632 | 82,125 | - | - | - | - | 1,177 | - | 92,213 | "
    (g,) = C.halves_rows(left, right)
    assert g["figures"]["La Paz"] == 5279 and C._check(g["figures"]) is None


def test_a_recalls_candidates_have_no_party_and_a_measures_yes_is_no_candidate():
    head = " | " + " | ".join([*C.COUNTIES, "TOTAL"]) + " |  | "
    cell = lambda n: " | ".join(["-"] * 7 + [n] + ["-"] * 7 + [n]) + " |  | "
    text = "\n".join([head, "Total Ballots Cast | " + cell("23,296"), "State Senate - District No. 18 | ",
                      "Jerry Lewis * | " + cell("12,812"), "Russell Pearce | " + cell("10,121"),
                      "PROPOSITION 204 | ", "YES | " + cell("768,422")])  # fmt: skip
    rows = C.reading_rows(text)
    assert [(r["party"], r["name"], r["winner"], r["figures"]["TOTAL"]) for r in rows] == [
        (None, "Jerry Lewis", True, 12812), (None, "Russell Pearce", False, 10121)]  # fmt: skip


def test_the_turnout_block_is_no_race_and_a_long_headings_number_is_its_own():
    maricopa = C.COUNTIES.index("Maricopa")
    fig = lambda total, m: [total] + [m if i == maricopa else "---" for i in range(15)]
    # the heading runs across the county columns, so its words are not all left of them
    heading = [
        (30 + 24 * i, 0, 50 + 24 * i, 8, w) for i, w in enumerate("U.S. REPRESENTATIVE IN CONGRESS - DISTRICT NO.".split())
    ]
    rows = [["PERCENT TURNOUT"], ["Total Voter Turnout Percent", "25.25", "35.89"], ["PRECINCTS", "2,082", "45"]]
    words = _page(rows)
    y = 80 + 14 * len(rows)
    words += [(x0, y, x1, y + 8, t) for x0, _, x1, _, t in heading] + [(222, y, 230, y + 8, "1")]
    words += _row(y + 14, ["(DEM) George Cordova *", *fig("11,689", "11,689")])
    got = [r for r in C.parse_page(words) if r["kind"] != "line"]
    assert got[0]["race"] == "U.S. REPRESENTATIVE IN CONGRESS - DISTRICT NO. 1" and got[1]["name"] == "George Cordova"


def test_a_checked_ocr_row_a_reader_puts_under_another_county_is_unchecked():
    ocr = [{"race": "STATE SENATOR - DISTRICT NO. 8", "party": "DEM", "name": "Barbara McGuire", "write_in": False,
            "winner": True, "votes": 25026, "counties": {"Graham": 3532, "Pinal": 21494}, "page": 6, "read": "ocr",
            "checks": None}]  # fmt: skip
    glm = {"party": "DEM", "name": "Barbara McGuire", "race": "STATE SENATOR - DISTRICT NO. 8", "winner": True,
           "write_in": False, "figures": {"Gila": 3532, "Pinal": 21494, "TOTAL": 25026}}  # fmt: skip
    rows, n = C.mend(ocr, {"glm-ocr": [glm]}, 6)
    assert rows[0]["checks"] == "glm-ocr puts 3,532 under Gila, the OCR under Graham" and rows[0]["counties"]["Graham"] == 3532


def test_office_noise_after_the_name_dropped_a_term_kept():
    assert C.office_of("State Senator E - District No. 23") == ("State Senator", 23)
    assert C.office_of("State Representative District No, 26") == ("State Representative", 26)
    assert C.office_of("U.s, Representative in Congress - District No. 5") == ("U.S. Representative in Congress", 5)
    assert C.office_of("Representative in Congress - District No. 2") == ("U.S. Representative in Congress", 2)
    assert C.office_of("STATE REPRESENTATIVE {REP) Eddie Farnsworth ee - DISTRICT NO. 12") == ("State Representative", 12)
    assert C.office_of("U.S. Representative in Congress District No.") == ("U.S. Representative in Congress", None)
    assert C.office_of("U.S. Senator (Term Expires Jan. 2023)") == ("U.S. Senator (Term Expires Jan. 2023)", None)


def test_reading_race_in_the_header_cell_and_grounding_label_dropped():
    from azlex_tools.ocr import vlm

    text = vlm.plain(
        "<|ref|>table<|/ref|><|det|>[[15, 78, 976, 892]]<|/det|>\n"
        f"<table><tr><td>Governor</td><td>{'</td><td>'.join(C.COUNTIES)}</td><td>TOTAL</td></tr>"
        f"<tr><td>(REP) Doug Ducey*</td>{'<td>1</td>' * 15}<td>15</td></tr></table>"
    )
    (row,) = C.reading_rows(text)
    assert row["race"] == "Governor" and row["name"] == "Doug Ducey"


def test_a_party_less_office_line_after_a_district_race_is_a_heading():
    hdr = " | " + " | ".join(C.COUNTIES) + " | TOTAL | "
    row = lambda n: f"(REP) {n} | " + " | ".join(["1"] * 15) + " | 15 | "
    text = "\n".join([hdr, "U.S. Representative in Congress - District No.9 | ", row("Paul Gosar"), "Governor | ",
                      row("Andy Biggs")])  # fmt: skip
    assert [r["race"] for r in C.reading_rows(text)] == ["U.S. Representative in Congress - District No.9", "Governor"]


def test_a_digits_only_reading_keeps_every_figure_of_a_row():
    hdr = "| State | " + " | ".join(c for c in C.COUNTIES if c != "Pinal") + " | TOTAL |"
    text = hdr + "\n| **Governor** |\n| (REP) Andy Biggs * | " + " | ".join(str(i) for i in range(1, 16)) + "| 120|"
    (row,) = C.reading_rows(text)
    assert row["race"] == "Governor" and row["every"] == [*range(1, 16), 120]


def _detail_line(contest, cand, precinct, votes, party="REP"):
    """One line of a county's fixed-width results file."""
    head = f"0302001{precinct:04d}{votes:06d}".ljust(101, "0")
    return f"{head}{party:<3}{'':7}{contest:<56}{cand:<38}{precinct:03d} Somewhere".ljust(260)


def test_the_counties_own_files_settle_a_scanned_row(tmp_path):
    d = tmp_path / "2018" / "general_county"
    d.mkdir(parents=True)
    for i, county in enumerate(C.COUNTIES):
        name = county.lower().replace(" ", "_")
        lines = [
            _detail_line("State Senator Dist. 14" if i % 2 else "State Senator District 14", "ALVAREZ, JAIME", 1, 10 + i),
            _detail_line("State Senator Dist 14", "ALVAREZ, JAIME", 2, 5),
            _detail_line("State Senator Dist 14", "OVER VOTES", 1, 3, party=""),
        ]
        (d / f"2018_{6800 + i}_{name}_detail.txt").write_text("\r\n".join(lines) + "\r\n")
    own = {c: 15 + i for i, c in enumerate(C.COUNTIES)}
    base = {
        "file": "data/research/sos/canvass/2018/2018__x_statewide_canvass.pdf",
        "race": "State Senator District No. 14",
        "party": "DEM",
        "write_in": False,
        "read": "ocr",
    }
    rows = [
        {**base, "name": "Jaime Alvarez", "votes": sum(own.values()), "counties": {"Cochise": 1}, "checks": "counties sum to 1"},
        {**base, "name": "Jaime Alvarez", "votes": 7, "counties": {"Cochise": 1}, "checks": "counties sum to 1"},
        {**base, "name": "Jaime Alvarez", "votes": None, "counties": own, "checks": "no TOTAL"},
        {**base, "name": "Someone Else", "votes": 5, "counties": {}, "checks": "no TOTAL"},
    ]
    # a district race with no checked candidate: only a TOTAL as read vouches for the files' coverage of it
    out, n = C.with_county_detail(rows, root=tmp_path)
    assert n == 1 and out[0]["checks"] is None and out[2] == rows[2]
    peer = {**base, "name": "Peer Checked", "votes": 3, "counties": {"Cochise": 3}, "checks": None}
    rows.append(peer)
    out, n = C.with_county_detail(rows, root=tmp_path)
    assert n == 2
    assert out[0]["counties"] == own and out[0]["checks"] is None and out[0]["read"] == "ocr+county-files"
    assert out[1] == rows[1] and out[3] == rows[3]  # a TOTAL that disagrees, a name the files lack: as read
    assert out[2]["votes"] == sum(own.values()) and out[2]["checks"] is None
    # one county's file missing: nothing is settled
    next(d.glob("*_yuma_*")).unlink()
    assert C.with_county_detail(rows, root=tmp_path)[1] == 0


def test_a_row_under_a_lost_heading_is_moved_to_its_district(tmp_path):
    d = tmp_path / "2018" / "general_county"
    d.mkdir(parents=True)
    for i, county in enumerate(C.COUNTIES):
        lines = [
            _detail_line("State Rep Dist. 15", "BARTO, NANCY", 1, 7),
            _detail_line("State Rep Dist. 16", "TOWNSEND, KELLY", 1, 10),
        ]
        (d / f"2018_{6800 + i}_{county.lower().replace(' ', '_')}_detail.txt").write_text("\r\n".join(lines) + "\r\n")
    base = {
        "file": "data/research/sos/canvass/2018/2018__x_statewide_canvass.pdf",
        "race": "State Representative District No. 15",
        "party": "REP",
        "write_in": False,
        "read": "ocr",
    }
    rows = [
        {**base, "name": "Nancy Barto", "votes": 105, "counties": {"Cochise": 7}, "checks": None},
        {**base, "name": "Kelly Townsend", "votes": 643, "counties": {"Cochise": 1}, "checks": "no TOTAL"},
        {**base, "name": "Kelly Townsend", "votes": 150, "counties": {"Cochise": 1}, "checks": "counties sum to 1"},
    ]
    out, n = C.with_county_detail(rows, root=tmp_path)
    assert out[0] == rows[0] and n == 1
    assert C.office_of(out[1]["race"]) == ("State Representative", 16) and out[1]["votes"] == 643
    assert out[1]["checks"] == "no TOTAL; district 16 by the counties' own results"
    assert C.office_of(out[2]["race"]) == ("State Representative", 16) and out[2]["checks"] is None


def test_figures_one_ocr_slip_off_or_columns_unread_are_settled_by_the_files(tmp_path):
    assert C._one_slip(34756, 31756) and C._one_slip(4704, 4794) and C._one_slip(3534, 353)
    assert not C._one_slip(96170, 35170) and not C._one_slip(5, 5)
    d = tmp_path / "2018" / "general_county"
    d.mkdir(parents=True)
    for i, county in enumerate(C.COUNTIES):
        line = _detail_line("Attorney General", "BRNOVICH, MARK", 1, 100 + i)
        (d / f"2018_{6800 + i}_{county.lower().replace(' ', '_')}_detail.txt").write_text(line + "\r\n")
    own = {c: 100 + i for i, c in enumerate(C.COUNTIES)}
    base = {
        "file": "data/research/sos/canvass/2018/2018__x_statewide_canvass.pdf",
        "race": "Attorney General",
        "party": "REP",
        "name": "Mark Brnovich",
        "write_in": False,
        "read": "ocr",
        "votes": None,
    }
    two_unread = {c: v for c, v in list(own.items())[2:]}
    slipped = {**two_unread, "Yuma": 1144}  # Yuma's 114 with a digit added
    too_far = {**two_unread, "Yuma": 999}
    rows = [
        {**base, "counties": two_unread, "checks": "two figures under one column heading"},
        {**base, "counties": slipped, "checks": "no TOTAL"},
        {**base, "counties": too_far, "checks": "no TOTAL"},
    ]
    out, n = C.with_county_detail(rows, root=tmp_path)
    assert n == 2 and out[0]["counties"] == own and out[1]["counties"] == own and out[2] == rows[2]


def test_figures_read_under_the_wrong_county_columns_are_matched_by_value(tmp_path):
    d = tmp_path / "2018" / "general_county"
    d.mkdir(parents=True)
    for i, county in enumerate(C.COUNTIES):
        lines = []
        if county in ("Pima", "Santa Cruz"):
            lines.append(_detail_line("State Representative Dist. 2", "SIZER, ANTHONY", 1, 18346 if county == "Pima" else 3197))
            lines.append(_detail_line("State Senator Dist. 2", "DALESSANDRO, ANDREA", 1, 20000 + i, "DEM"))
        lines.append(_detail_line("Governor", "DUCEY, DOUG", 1, 50 + i))
        (d / f"2018_{6800 + i}_{county.lower().replace(' ', '_')}_detail.txt").write_text("\r\n".join(lines) + "\r\n")
    file = "data/research/sos/canvass/2018/2018__x_statewide_canvass.pdf"
    base = {"file": file, "write_in": False, "read": "ocr", "votes": None, "checks": "no TOTAL"}
    # the senate race's checked candidate prints the district's counties; the house race has none checked
    peer = {**base, "race": "State Senator - District No. 2", "party": "DEM", "name": "Andrea Dalessandro",
            "counties": {"Pima": 20000 + C.COUNTIES.index("Pima"), "Santa Cruz": 20000 + C.COUNTIES.index("Santa Cruz")},
            "checks": None}  # fmt: skip
    house = {**base, "race": "State Representative - District No. 2", "party": "REP", "name": "Anthony Sizer"}
    rows = [
        peer,
        {**house, "counties": {"Maricopa": 6, "Pima": 18346, "Yavapai": 3197}},  # Santa Cruz's figure under Yavapai
        {**house, "counties": {"Maricopa": 600, "Pima": 18346, "Yavapai": 3197}},  # 600 is no stray
    ]
    out, n = C.with_county_detail(rows, root=tmp_path)
    assert n == 1 and out[1]["counties"] == {"Pima": 18346, "Santa Cruz": 3197} and out[1]["votes"] == 21543
    assert out[2] == rows[2]


def test_a_checked_row_under_the_page_befores_race_is_moved_and_its_ocr_twin_gives_way(tmp_path):
    d = tmp_path / "2018" / "general_county"
    d.mkdir(parents=True)
    for i, county in enumerate(C.COUNTIES):
        lines = [_detail_line("Governor", "DUCEY, DOUG", 1, 50 + i)]
        if county == "Pinal":
            lines.append(_detail_line("State Representative Dist. 8", "COOK, DAVID", 1, 25364))
        if county in ("Cochise", "Pima"):
            lines.append(_detail_line("State Representative Dist. 14", "RENNE-LEON, SHELLEY", 1, 100 + i, "DEM"))
        (d / f"2018_{6800 + i}_{county.lower().replace(' ', '_')}_detail.txt").write_text("\r\n".join(lines) + "\r\n")
    own = {"Cochise": 100 + C.COUNTIES.index("Cochise"), "Pima": 100 + C.COUNTIES.index("Pima")}
    file = "data/research/sos/canvass/2018/2018__x_statewide_canvass.pdf"
    base = {"file": file, "party": "DEM", "write_in": False, "page": 8, "votes": sum(own.values())}
    rows = [
        {**base, "race": "State Representative - District No. 14", "name": "Shelley", "counties": {"Cochise": 9}, "read": "ocr",
         "checks": "counties sum to 9"},
        {**base, "race": "State Representative - District No. 8", "name": "Shelley Renne-Leon", "counties": own,
         "read": "glm-ocr+deepseek-ocr-2", "checks": None},
    ]  # fmt: skip
    out, n = C.misplaced(rows, root=tmp_path)
    assert n == 1 and len(out) == 1
    assert out[0]["name"] == "Shelley Renne-Leon" and out[0]["race"] == "State Representative - District No. 14"


def test_a_figure_under_the_column_beside_a_county_the_map_gives_the_district_is_moved(tmp_path):
    import json

    maps = tmp_path / "districts.jsonl"
    rows_of_map = [
        {"first_year": 2022, "last_year": 2030, "kind": "congressional", "district": 7,
         "counties": {"Pima": 469592, "Yuma": 125372, "Maricopa": 118914, "Santa Cruz": 47669, "Cochise": 24935, "Pinal": 11866}},
        {"first_year": 2022, "last_year": 2030, "kind": "legislative", "district": 30,
         "counties": {"Mohave": 210310, "La Paz": 16557, "Maricopa": 9009}},
    ]  # fmt: skip
    maps.write_text("\n".join(json.dumps(r) for r in rows_of_map) + "\n")
    file = "data/research/sos/canvass/2025/2025-SE-Primary-Canvass-0731.pdf"
    cd7 = {"file": file, "race": "U.S. Representative in Congress - District No. 7", "party": "DEM", "name": "Deja Foxx",
           "read": "ocr", "checks": None,
           "counties": {"Cochise": 646, "Maricopa": 1122, "Pima": 10880, "Pinal": 31, "Yavapai": 696, "Yuma": 703}}  # fmt: skip
    # LD30's Yavapai sliver holds no block group's centre: a county of the map missing, never
    ld30 = {"file": file.replace("2025-SE-Primary-Canvass-0731", "2024_Primary"), "race": "State Senator - District No. 30",
            "party": "REP", "name": "Hildy Angius", "read": "ocr", "checks": None,
            "counties": {"La Paz": 909, "Maricopa": 796, "Mohave": 17795, "Yavapai": 374}}  # fmt: skip
    out, n = C.with_district_map([cd7, ld30], path=maps)
    assert n == 1 and out[0]["counties"]["Santa Cruz"] == 696 and "Yavapai" not in out[0]["counties"]
    assert out[1] == ld30


def test_a_heading_ending_in_a_date_is_a_race_not_a_row_of_its_year():
    maricopa = C.COUNTIES.index("Maricopa")
    fig = lambda total, m: [total] + [m if i == maricopa else "---" for i in range(15)]
    rows = [
        ["STATE REPRESENTATIVE - DISTRICT NO.", "30"],
        ["(REP) Eddie Farnsworth *", *fig("45,473", "45,473")],
    ]
    words = _page(rows)
    y = 80 + 14 * len(rows)
    # "2005" (and the "3,") fall among the county columns, as in the 2000 general's text layer
    heading = "CORPORATION COMMISSIONER - TERM EXPIRING JANUARY".split()
    words += [(30 + 24 * i, y, 50 + 24 * i, y + 8, w) for i, w in enumerate(heading)]
    words += [(200, y, 206, y + 8, "3,"), (222, y, 240, y + 8, "2005")]
    words += _row(y + 14, ["(REP) Bill Mundell *", *fig("703,221", "441,757")])
    got = [r for r in C.parse_page(words) if r["kind"] != "line"]
    assert [r.get("race") or r["name"] for r in got] == [
        "STATE REPRESENTATIVE - DISTRICT NO. 30",
        "Eddie Farnsworth",
        "CORPORATION COMMISSIONER - TERM EXPIRING JANUARY 3, 2005",
        "Bill Mundell",
    ]


def test_a_heading_with_a_stray_comma_after_its_no_keeps_its_district():
    assert C.office_of("STATE SENATOR - DISTRICT NO., 14") == ("State Senator", 14)


def test_a_reader_giving_the_ocrs_own_columns_outweighs_one_whose_columns_drift():
    key = lambda r: (r["party"], r["name"])
    row = {"party": "DEM", "name": "Kristin Clark", "votes": 356, "counties": {"Maricopa": 356}}
    drift = {"party": "DEM", "name": "Kristin Clark", "figures": {"La Paz": 356, "TOTAL": 356}}
    alike = {"party": "DEM", "name": "Kristin Clark", "figures": {"Maricopa": 356, "TOTAL": 356}}
    assert C._placed_elsewhere(row, {"deepseek-ocr-2-halves": [drift]}, key)
    assert C._placed_elsewhere(row, {"deepseek-ocr-2-halves": [drift], "glm-ocr": [alike]}, key) is None


def test_two_readers_under_another_district_than_the_ocrs_give_the_row_theirs():
    ocr = {"race": "STATE REPRESENTATIVE - DISTRICT NO. 6"}
    agreed = {"race": "STATE REPRESENTATIVE-DISTRICT NO.7", "_race_agreed": True}
    assert C._race_from(ocr, agreed) == {"race": "STATE REPRESENTATIVE-DISTRICT NO.7"}
    assert C._race_from(ocr, {**agreed, "_race_agreed": False}) == {}
    assert C._race_from(ocr, {**agreed, "race": "STATE SENATOR - DISTRICT NO. 7"}) == {}


def test_one_readers_row_in_a_district_wholly_in_a_county_is_added_by_its_canvass(tmp_path, monkeypatch):
    file = "data/research/sos/canvass/2012/2012__General__Canvass2012GE.pdf"
    node = tmp_path / "2012__General__Canvass2012GE"
    node.mkdir()
    maricopa = lambda v: " | ".join(["-"] * 7 + [v] + ["-"] * 7)
    (node / "p0013.glm-ocr.md").write_text(
        "\n".join(
            [
                " | " + " | ".join([*C.COUNTIES, "TOTAL"]) + " | ",
                "STATE REPRESENTATIVE - DISTRICT NO. 27 | ",
                "(DEM) Ruben Gallego * | " + maricopa("27,522") + " | 27,522 | ",
                "(REP) Daniel Coleman | " + maricopa("10,088") + " | 10,088 | ",
                "STATE REPRESENTATIVE - DISTRICT NO. 28 | ",
                "(DEM) Eric Meyer * | " + maricopa("43,081") + " | 43,081 | ",
            ]
        )
    )
    base = {"file": file, "write_in": False, "winner": False, "page": 13, "read": "ocr"}
    rows = [
        {**base, "race": "STATE REPRESENTATIVE - DISTRICT NO. 27", "party": "DEM", "name": "Ruben Gailege", "votes": 522,
         "counties": {"Maricopa": 27522}, "checks": "two figures under one column heading"},
        {**base, "race": "STATE REPRESENTATIVE - DISTRICT NO. 27", "party": "DEM", "name": "Eric Meyer", "votes": 43081,
         "counties": {}, "checks": "counties sum to 0, TOTAL 43,081"},
    ]  # fmt: skip
    totals = {(None, "State Representative", 27): {"GALLEGO": 27522, "COLEMAN": 10088},
              (None, "State Representative", 28): {"MEYER": 43081}}  # fmt: skip
    monkeypatch.setattr(C, "_map_shares", lambda: lambda year, race: {"Maricopa": 1000})
    out, n = C.added_by_county(rows, root=tmp_path, sources=[("Maricopa", {"2012 General"}, lambda e: totals, "maricopa")])
    got = {(C.office_of(r["race"]), r["name"]): (r["votes"], r["read"]) for r in out}
    assert got == {
        (("State Representative", 27), "Ruben Gallego"): (27522, "glm-ocr+maricopa"),  # the misread row settled
        (("State Representative", 28), "Eric Meyer"): (43081, "glm-ocr+maricopa"),  # moved to its district
        (("State Representative", 27), "Daniel Coleman"): (10088, "glm-ocr+maricopa"),  # added
    }
    assert n == 3
    # a district the map gives another county is left to the two-reader rule
    monkeypatch.setattr(C, "_map_shares", lambda: lambda year, race: {"Maricopa": 600, "Yuma": 400})
    out, n = C.added_by_county(
        [dict(r) for r in rows], root=tmp_path, sources=[("Maricopa", {"2012 General"}, lambda e: totals, "maricopa")]
    )
    assert n == 0


def test_a_misread_row_is_moved_by_its_counties_and_the_countys_spelling_of_the_surname_is_taken(tmp_path, monkeypatch):
    file = "data/research/sos/canvass/2012/2012__General__Canvass2012GE.pdf"
    node = tmp_path / "2012__General__Canvass2012GE"
    node.mkdir()
    (node / "p0013.glm-ocr.md").write_text(
        "\n".join(
            [
                " | " + " | ".join([*C.COUNTIES, "TOTAL"]) + " | ",
                "STATE REPRESENTATIVE - DISTRICT NO. 28 | ",
                "(LBT) Jim Iannuzo | " + " | ".join(["-"] * 7 + ["10,589"] + ["-"] * 7) + " | 10,589 | ",
            ]
        )
    )
    rows = [
        {"file": file, "race": "STATE REPRESENTATIVE DISTRICT NO. 27", "party": "LBT", "name": "Jim fannuzo",
         "write_in": False, "winner": False, "votes": 49589, "counties": {"Maricopa": 10589}, "page": 13, "read": "ocr",
         "checks": "counties sum to 10,589, TOTAL 49,589"},
    ]  # fmt: skip
    totals = {(None, "State Representative", 28): {"IANUZZO": 10589}}
    monkeypatch.setattr(C, "_map_shares", lambda: lambda year, race: {"Maricopa": 1000})
    out, n = C.added_by_county(rows, root=tmp_path, sources=[("Maricopa", {"2012 General"}, lambda e: totals, "maricopa")])
    assert n == 1 and len(out) == 1
    assert (C.office_of(out[0]["race"]), out[0]["name"], out[0]["votes"], out[0]["checks"]) == (
        ("State Representative", 28), "Jim Iannuzo", 10589, None)  # fmt: skip


def test_a_primary_row_under_the_wrong_district_moves_to_the_generals_where_the_map_fits(monkeypatch):
    maps = {("State Senator", 21): {"Pima": 100, "Cochise": 10, "Santa Cruz": 30}, ("State Senator", 24): {"Maricopa": 200}}
    monkeypatch.setattr(C, "_map_shares", lambda: lambda year, race: maps.get(race))
    p = "data/research/sos/canvass/2024/2024_Primary_Election_Official_Canvass_0815b.pdf"
    g = "data/research/sos/canvass/2024/2024__ge__canvass__20241105_GeneralCanvass_Signed.pdf"
    rows = [
        {"file": g, "race": "State Senator District No. 21", "party": "DEM", "name": "Rosanna Gabaldon", "counties": {"Pima": 47655}},
        {"file": p, "race": "State Senator District No. 24", "party": "DEM", "name": "Rosanna Gabaldén",
         "counties": {"Cochise": 1485, "Pima": 12504, "Santa Cruz": 4573}},
        {"file": p, "race": "State Senator District No. 24", "party": "DEM", "name": "Lela Alston", "counties": {"Maricopa": 9000}},
    ]  # fmt: skip
    out, n = C.moved_by_general(rows)
    assert n == 1 and C.office_of(out[1]["race"]) == ("State Senator", 21)
    assert C.office_of(out[2]["race"]) == ("State Senator", 24)  # its counties fit where it is


def test_a_misread_party_code_is_the_one_known_code_a_letter_off():
    assert (C._party("BEM"), C._party("GEM"), C._party("DEN"), C._party("REP")) == ("DEM", "DEM", "DEM", "REP")
    assert C._party("XYZ") == "XYZ"


def test_a_reading_with_no_header_row_reads_a_full_row_in_the_canvass_order():
    row = (
        "(REP) Jonathan Paton * | "
        + " | ".join(["1,268", "—", "3,713", "771", "2,079", "285", "—", "1", "9", "4,361", "8,515", "6,614", "—", "1,028", "—"])
        + " | 28,644 |"
    )
    (r,) = C.reading_rows("U.S. REPRESENTATIVE IN CONGRESS - DISTRICT NO. 1 |\n" + row)
    assert r["figures"]["Apache"] == 1268 and r["figures"]["Yavapai"] == 1028 and r["figures"]["TOTAL"] == 28644
    assert C._check(r["figures"]) is None


def test_halves_with_cjk_dashes_and_numbered_rows_on_the_right_are_read():
    left = "\n".join(
        [
            " | ".join(["", "Apache", "Cochise", "Coconino", "Gila", "Graham", "Greenlee", "La Paz"]),
            "U.S. REPRESENTATIVE IN CONGRESS - DISTRICT NO. 2",
            "(DEM) Ron Barber* | 一 | 6,865 | 一 | 一 | 一 | 一 | 一 | ",
            "(DEM) Matt Heinz | 一 | 1,552 | 一 | 一 | 一 | 一 | 一 | ",
            "(DEM) Charlie Manolakis | 一 | 1 | 一 | 一 | 一 | 一 | 一 | ",
        ]
    )
    right = "\n".join(
        [
            " | La Paz | Maricopa | Mohave | Navajo | Pima | Pinal | Santa Cruz | Yavapai | Yuma | TOTAL | ",
            "1 | — | — | — | — | 44,341 | — | — | — | — | 51,206 | ",
            "2 | — | — | — | — | 9,661 | — | — | — | — | 11,213 | ",
            "3 | — | — | — | — | 3 | — | — | — | — | 4 | ",
        ]
    )
    rows = C.halves_rows(left, right)
    assert [(r["name"], r["figures"]["Cochise"], r["figures"]["Pima"], r["figures"]["TOTAL"]) for r in rows] == [
        ("Ron Barber", 6865, 44341, 51206), ("Matt Heinz", 1552, 9661, 11213), ("Charlie Manolakis", 1, 3, 4)]  # fmt: skip


def test_two_readers_alike_to_the_digits_but_columns_apart_take_the_one_the_map_holds():
    row = lambda col: {"race": "STATE SENATOR - DISTRICT NO. 5", "party": "REP", "name": "Kelli Ward", "winner": True,
                       "write_in": False, "figures": {**{c: None for c in C.COUNTIES}, col: 828, "Mohave": 9097, "TOTAL": 9925}}  # fmt: skip
    readings = {"glm-ocr": [row("La Paz")], "deepseek-ocr-2-halves": [row("Greenlee")]}
    fit = lambda race, cols: all(c in {"La Paz", "Mohave"} for c in cols)
    out, n = C.mend([], readings, 4, fit=fit)
    assert n == 1 and out[0]["counties"] == {"La Paz": 828, "Mohave": 9097}


def test_a_write_in_mark_with_a_letter_doubled_by_the_ocr_comes_off():
    assert C.write_in_of("Kim Allen (Wrrite-in)") == ("Kim Allen", True)


def test_a_one_seat_race_with_two_of_a_party_gives_the_one_outside_its_map_to_the_district_that_holds_it():
    from azlex_tools.elections.canvass_results import moved_by_map

    f = "data/research/sos/canvass/2012/2012__General__Canvass2012GE.pdf"
    maps = {1: {"Apache": 1, "Navajo": 1, "Pinal": 1}, 4: {"Mohave": 1, "Yuma": 1, "Pinal": 1}, 9: {"Maricopa": 1}}
    shares = lambda year, race: maps.get(race[1]) if race[0] == "U.S. Representative in Congress" else None  # noqa: E731
    row = lambda name, party, counties: {  # noqa: E731
        "file": f, "race": "U.S. REPRESENTATIVE IN CONGRESS - DISTRICT NO. 4", "party": party, "name": name,
        "counties": counties,
    }  # fmt: skip
    rows = [
        row("Ann Kirkpatrick", "DEM", {"Apache": 10, "Navajo": 5}),
        row("Jonathan Paton", "REP", {"Apache": 8, "Pinal": 4}),
        row("Johnnie Robinson", "DEM", {"Mohave": 3, "Yuma": 2}),
        row("Paul Gosar", "REP", {"Mohave": 9}),
    ]
    got, n = moved_by_map(rows, shares=shares)
    assert n == 2
    assert [r["race"][-1] for r in got] == ["1", "1", "4", "4"]


def test_a_1974_1990_district_table_its_party_letters_and_misread_county_headers():
    from azlex_tools.elections.canvass_results import reading_rows

    text = "\n".join([
        "District No.6 | Maricopa | PIMA | FINAL | Total |",
        "State Senator |  |  |  |  |",
        "(D) | Polly Getzwiller | 4,755 | 1,245 | 3,992 | 9,992 |",
        "(R) | James W. Alverson | 3,576 | 426 | 2,587 | 6,589 |",
        "State Representative |  |  |  |  |",
        "(D) | Henry Evans | 4,576 | 842 | 2,374 | 7,792 |",
        "DISTRICT 7",
        "STATE REPRESENTATIVE",
        "(L) | Dorothy L. Zarbin | 833 | 113 | 453 | 1,399 |",
    ])  # fmt: skip
    got = reading_rows(text)
    assert [(r["race"], r["party"], r["name"]) for r in got] == [
        ("State Senator - District No. 6", "DEM", "Polly Getzwiller"),
        ("State Senator - District No. 6", "REP", "James W. Alverson"),
        ("State Representative - District No. 6", "DEM", "Henry Evans"),  # a heading in a row of empty cells
        ("STATE REPRESENTATIVE - District No. 7", "LBT", "Dorothy L. Zarbin"),
    ]
    assert got[0]["figures"] == {"Maricopa": 4755, "Pima": 1245, "Pinal": 3992, "TOTAL": 9992}


def test_a_stray_mark_or_a_brace_does_not_hide_a_candidate():
    from azlex_tools.elections.canvass_results import _CANDIDATE

    m = _CANDIDATE.match("(REP} SONNY BORRELLI *")
    assert m is not None and m["name"] == "SONNY BORRELLI"
    m = _CANDIDATE.match("· (REP) DEBBIE LESKO*")
    assert m is not None and m["party"] == "REP"


def test_one_county_districts_with_a_total_column_alone_or_none():
    from azlex_tools.elections.canvass_results import reading_rows

    text = "\n".join([
        "| Dist. No. 13 | Total |",
        "| State Senator (Pima) |",
        "| (D) Morris Farr | 9,740 |",
        "| STATE SENATOR, District 14 (Pima) | Total |",
        "| (R) Kolbe, Jim | 19,934 |",
        "| District No. 10 (Pima) | Total |",
        "| State Representative |",
        "| (D) Carmen Cajero | 8,840 |",
        "| DISTRICT 13 | PIMA |",
        "| STATE RERPRESENTATIVE |",
        "| (D) Eleanor D. Schorr | 27,805 |",
    ])  # fmt: skip
    got = [(r["race"], r["name"], r["figures"]) for r in reading_rows(text)]
    assert got == [
        ("State Senator - District No. 13", "Morris Farr", {"Pima": 9740, "TOTAL": 9740}),
        ("STATE SENATOR - District No. 14", "Kolbe, Jim", {"Pima": 19934, "TOTAL": 19934}),
        ("State Representative - District No. 10", "Carmen Cajero", {"Pima": 8840, "TOTAL": 8840}),
        ("STATE REPRESENTATIVE - District No. 13", "Eleanor D. Schorr", {"Pima": 27805, "TOTAL": 27805}),
    ]


def test_a_candidates_name_is_cleaned_of_its_reading_debris():
    from azlex_tools.elections.canvass_results import clean_name

    assert clean_name("Gail Grif f in", "text") == "Gail Griffin"
    assert clean_name("Gabrielle Gif f ords", "text") == "Gabrielle Giffords"
    assert clean_name("Ruben de la Cruz", "text") == "Ruben de la Cruz"
    assert clean_name("Debbie Lesko oe", "glm-ocr+deepseek-ocr-2") == "Debbie Lesko"
    assert clean_name("Juan de Ramos", "ocr") == "Juan de Ramos"


def test_a_general_candidate_the_scan_lacks_comes_from_the_county_files(tmp_path, monkeypatch):
    from azlex_tools.elections import canvass_results as cr
    from azlex_tools.elections import county_detail

    monkeypatch.setattr(county_detail, "counties", lambda year, kind, root: set(cr.COUNTIES))
    monkeypatch.setattr(
        county_detail,
        "totals",
        lambda year, kind, root: {("State Representative", 3): {"CANO": {"Pima": 31482}, "HERNANDEZ": {"Pima": 34577}}},
    )
    g = "data/research/sos/canvass/2018/2018__2018_1203_signed_official_statewide_canvass.pdf"
    p = "data/research/sos/canvass/2018/2018__2018_0910_signed_statewide_canvass.pdf"
    rows = [
        {"file": g, "race": "STATE REPRESENTATIVE - DISTRICT NO. 3", "party": "DEM", "name": "Andres Cano", "votes": 31482},
        {"file": p, "race": "STATE REPRESENTATIVE - DISTRICT NO. 3", "party": "DEM", "name": "Alma Hernandez", "votes": 9951},
    ]
    got, n = cr.added_from_county_files(rows, root=tmp_path)
    assert n == 1 and (got[-1]["name"], got[-1]["votes"], got[-1]["read"]) == ("Alma Hernandez", 34577, "county-files")
    # the scan holding her, misplaced in another district with that figure: that row, not a second candidate
    misplaced = rows + [{"file": g, "race": "STATE REPRESENTATIVE - DISTRICT NO. 4", "party": "DEM", "name": "Alma Hernandez",
                         "votes": 34577}]  # fmt: skip
    assert cr.added_from_county_files(misplaced, root=tmp_path)[1] == 0


def test_glm_s_side_by_side_district_tables_are_cut_apart():
    from azlex_tools.elections import canvass_results as cr

    html = (
        "<table><tr><th>Dist. No. 5 (Pima)</th><th>Total</th><th colspan='2'>Dist. No. 6</th><th>Maricopa</th>"
        "<th>Pinal</th><th>Total</th></tr><tr><td>State Senator<br>(D) Jones Osborn</td><td>10,046</td>"
        "<td colspan='2'>State Senator<br>(D) Rob Stump</td><td>4,123</td><td>3,822</td><td>7,945</td></tr></table>"
    )
    table = cr.side_by_side(html)
    assert table is not None
    rows = cr.reading_rows(table)
    assert [(r["race"], r["name"], r["figures"].get("TOTAL")) for r in rows] == [
        ("State Senator - District No. 5", "Jones Osborn", 10046),
        ("State Senator - District No. 6", "Rob Stump", 7945),
    ]
    assert cr.side_by_side("no table") is None


def test_a_one_county_tables_county_the_readers_read_apart_is_left_unsaid():
    from azlex_tools.elections import canvass_results as cr

    row = lambda county, reader: {"race": "State Senator - District No. 5", "party": "DEM", "name": "Jones Osborn",
                                  "winner": False, "write_in": False, "figures": {county: 10046, "TOTAL": 10046}}  # fmt: skip
    out, n = cr.mend([], {"claude-fresh": [row("Yuma", 1)], "glm-ocr": [row("Pima", 2)]}, 4)
    assert n == 1 and out[0]["votes"] == 10046 and out[0]["counties"] == {}


def test_a_last_first_name_s_surname_is_before_the_comma():
    from azlex_tools.elections import canvass_results as cr

    assert cr._surname("Hubbard, Arthur J., Sr.") == "hubbard"
    assert cr._surname("Felix, Frank J.") == "felix"
    assert cr._surname("Arthur J. Hubbard, Sr.") == "hubbard"  # a suffix after the comma
    assert cr._surname("Tom Wheeler") == "wheeler"


def test_a_county_one_reader_names_against_a_total_only_reading_is_kept():
    from azlex_tools.elections import canvass_results as cr

    row = lambda figures: {"race": "State Representative - District No. 25", "party": "DEM", "name": "Louis Rhodes",
                           "winner": False, "write_in": False, "figures": figures}  # fmt: skip
    out, n = cr.mend([], {"claude-fresh": [row({"Maricopa": 7785, "TOTAL": 7785})],
                          "claude-fresh-sonnet": [row({"TOTAL": 7785})]}, 7)  # fmt: skip
    assert n == 1 and out[0]["votes"] == 7785 and out[0]["counties"] == {"Maricopa": 7785}


def test_an_accented_surname_keeps_its_letter():
    from azlex_tools.elections import canvass_results as cr
    from azlex_tools.textkeys import unaccent

    assert unaccent("Rosanna Gabaldón") == "Rosanna Gabaldon" and unaccent("O’Halleran") == "O’Halleran"
    assert cr._surname("Michele Peña") == cr._surname("Michele Pena") == "pena"
    assert cr._surname('Peña, Manuel "Lito"') == "pena"


def test_a_total_the_counties_settle():
    from azlex_tools.elections import canvass_results as cr

    shares = lambda year, race: {"Maricopa": 1} if race == ("State Representative", 24) else None  # noqa: E731
    rows = [
        {"file": "x/canvass/2018/a.pdf", "race": "State Representative District No. 24", "name": "Amish Shah", "votes": None,
         "counties": {"Maricopa": 30563}},  # wholly in Maricopa, no TOTAL read: its figure is the total
        {"file": "x/canvass/2016/b.pdf", "race": "State Representative District No. 11", "name": "Corin Hammond",
         "votes": 135213, "counties": {"Pima": 9205, "Pinal": 4008}},  # one digit too many
        {"file": "x/canvass/2016/b.pdf", "race": "State Representative District No. 11", "name": "Alex Martinez",
         "votes": 13075, "counties": {"Pima": 9275, "Pinal": 4000}},  # one digit apart: either may be the misread, kept
    ]  # fmt: skip
    got, n = cr.single_county_totals(rows, shares)
    assert n == 2 and [r["votes"] for r in got] == [30563, 13213, 13075]


def _mend_rows():
    from azlex_tools.elections import canvass_results as cr

    race = "State Representative - District No. 14"
    read = lambda figures: {"race": race, "party": "DEM", "name": "Shelley Renne-Leon", "winner": False,
                            "write_in": False, "figures": figures}  # fmt: skip
    ocr = lambda counties, votes: {"race": race, "party": "DEM", "name": "Shelley", "winner": False, "write_in": False,
                                   "page": 3, "votes": votes, "counties": counties, "checks": ["counties sum short"],
                                   "read": "ocr"}  # fmt: skip
    return cr, read, ocr


def test_a_name_piece_with_a_figure_of_the_settled_row_is_dropped():
    cr, read, ocr = _mend_rows()
    both = {"Pima": 25651, "Greenlee": 0, "TOTAL": 25651}
    out, _ = cr.mend([ocr({"Pima": 25651}, 25000)], {"claude-fresh": [read(both)], "glm-ocr": [read(both)]}, 3)
    assert [r["name"] for r in out] == ["Shelley Renne-Leon"]


def test_a_shared_zero_does_not_make_a_name_piece_the_settled_row():
    cr, read, ocr = _mend_rows()
    both = {"Pima": 25651, "Greenlee": 0, "TOTAL": 25651}
    out, _ = cr.mend([ocr({"Pima": 5, "Greenlee": 0}, 5)], {"claude-fresh": [read(both)], "glm-ocr": [read(both)]}, 3)
    assert sorted(r["name"] for r in out) == ["Shelley", "Shelley Renne-Leon"]


def test_the_ocr_s_unchecked_surname_row_takes_the_readers_figures():
    from azlex_tools.elections import canvass_results as cr

    race = "State Representative - District No. 11"
    read = {"race": race, "party": "REP", "name": "Hollace Lyon", "winner": False, "write_in": False,
            "figures": {"Pima": 97992, "TOTAL": 97992}}  # fmt: skip
    ocr = {"race": race, "party": "REP", "name": "Lyon", "winner": False, "write_in": False, "page": 2,
           "votes": 97992, "counties": {"Pima": 108002}, "checks": ["counties sum to 108,002"], "read": "ocr"}  # fmt: skip
    out, n = cr.mend([ocr], {"claude-fresh": [read], "glm-ocr": [read]}, 2)
    assert n == 1 and len(out) == 1 and out[0]["name"] == "Hollace Lyon" and out[0]["counties"] == {"Pima": 97992}


def test_footnote_marks_before_a_name_are_taken_off():
    from azlex_tools.elections import canvass_results as cr

    assert cr.clean_name("* Ruth Nebbia", None) == "Ruth Nebbia"
    assert cr.clean_name("*Dick Singer", "claude-fresh") == "Dick Singer"


def test_one_county_districts_total_stands_where_two_readers_agreed_on_it():
    from azlex_tools.elections import canvass_results as cr

    shares = lambda year, race: {"Maricopa": 1.0}
    row = {"file": "data/research/sos/canvass/2018/x.pdf", "race": "State Representative - District No. 24", "name": "A",
           "votes": 30563, "counties": {"Maricopa": 3}, "checks": None}  # fmt: skip
    (agreed,), n = cr.single_county_totals([{**row, "read": "vision-model-1+glm-ocr"}], shares)
    assert n == 0 and agreed["votes"] == 30563 and "two readers" in agreed["checks"]


def test_a_lone_county_figure_never_replaces_a_total_read():
    """2018 general, HD24 (wholly in Maricopa): the OCR read Amish Shah's TOTAL 3 and Maricopa 30,563, the readers 39,363
    for both. One OCR reading of the county is no better than one of the TOTAL: neither is put in the other's place."""
    from azlex_tools.elections import canvass_results as cr

    shares = lambda year, race: {"Maricopa": 1.0}
    row = {"file": "data/research/sos/canvass/2018/x.pdf", "race": "State Representative - District No. 24",
           "name": "Amish Shah", "votes": 3, "counties": {"Maricopa": 30563}, "checks": "counties sum to 30,563, TOTAL 3",
           "read": "ocr"}  # fmt: skip
    (got,), n = cr.single_county_totals([row], shares)
    assert n == 0 and got["votes"] == 3 and "Maricopa's figure, the whole district, read 30563" in got["checks"]
    (got,), n = cr.single_county_totals([{**row, "votes": None, "checks": "no TOTAL"}], shares)
    assert n == 1 and got["votes"] == 30563 and "no TOTAL read" in got["checks"]


def test_a_total_rests_on_two_readings_only_where_two_readers_or_the_text_layer_gave_it():
    from azlex_tools.elections.canvass_results import _total_agreed

    assert _total_agreed("text") and _total_agreed("claude-fresh+deepseek-ocr-2-near")
    assert not _total_agreed("ocr+maricopa") and not _total_agreed("glm-ocr+tesseract") and not _total_agreed("ocr")


def test_a_tilted_scan_is_set_level_so_a_rows_figures_stay_on_its_line():
    # the 2026 general's pages lean about half a degree: the TOTAL stands some 4 points above the row's name
    maricopa = C.COUNTIES.index("Maricopa")
    rows = [
        ["U.S. REPRESENTATIVE IN CONGRESS - DISTRICT NO. 8"],
        ["(REP) Abraham Hamadeh *", "147,023", *["147,023" if i == maricopa else "---" for i in range(15)]],
        ["(DEM) Bernadette Greene-Placentia", "140,203", *["140,203" if i == maricopa else "---" for i in range(15)]],
    ]
    level = _page(rows)
    tilt = lambda w: (w[0], w[1] - 0.008 * w[0], w[2], w[3] - 0.008 * w[0], w[4])
    tilted = [tilt(w) for w in level]
    # the right-hand columns part from the name's line, so no row is whole
    assert all(C._check(r["figures"]) for r in C.parse_page(tilted) if r["kind"] == "candidate")
    got = [r for r in C.parse_page(C.deskewed(tilted)) if r["kind"] == "candidate"]
    assert [(r["name"], r["figures"]["TOTAL"], C._check(r["figures"])) for r in got] == [
        ("Abraham Hamadeh", 147023, None), ("Bernadette Greene-Placentia", 140203, None)]  # fmt: skip
    assert C.deskewed(level) is level  # a level page is left as it is


# --- the 1974-1996 scans no OCR read ------------------------------------------------------------------------------

_GLM_1990 = "\n".join(
    " | ".join(cells) + " | "
    for cells in (
        ["", "APACHE", "COCHISE", "COCOMINGO", "GILA", "GRAMAM", "GREENLEE", "LA PAZ", "MARICOPA", "MONAVE", "MAVAJO",
         "PIMA", "FINAL", "SANTA CRUZ", "TAVAPAI", "TURA", "TOTAL"],
        ["GOVERNOR**"],
        ["(D)", "Terry Goddard", "9,485", "12,685", "17,050", "7,893", "3,699", "1,836", "1,622", "282,409", "13,131",
         "9,867", "112,572", "16,562", "3,801", "17,567", "9,512", "519,691"],
        ["STATE TREASURER"],
        ["(D)", "Johnathan Hill", "8,640", "11,171", "12,439", "7,778", "3,600", "1,822", "1,626", "239,733", "11,296",
         "9,193", "88,433", "15,043", "3,117", "15,758", "7,821", "437,470"],
        ["(C)", "Bob Miller", "3,551", "9,808", "10,613", "5,371", "2,892", "816", "1,417", "291,575", "12,333", "6,800",
         "78,000", "10,925", "1,956", "20,082", "6,360", "462,499"],
    )
)  # fmt: skip


def test_a_header_cell_no_word_names_takes_the_county_its_place_gives():
    """GLM-OCR's 1990 page 2: "COCOMINGO" and "TURA" read as no county, so every row's figures fell a column short and
    none summed. Between Cochise and Gila is Coconino, between Yavapai and TOTAL Yuma."""
    goddard, _, miller = C.reading_rows(_GLM_1990)
    assert goddard["figures"]["Coconino"] == 17050 and goddard["figures"]["Yuma"] == 9512
    assert C._check(goddard["figures"]) is None and goddard["party"] == "DEM"
    # a party letter no 1974-1990 canvass prints (GLM-OCR's "(C)" under a highlighter): no party
    assert miller["party"] is None
    # a header spaced out without cells (DeepSeek's Free OCR) is not filled by place: its columns drift
    spaced = "APACHE COCHISE COCOMINGO GILA GRAHAM GREENLEE LAPAZ MARICOPA MOHAVE NAVAJO PIMA PINAL SANTACRUZ YAVAPAI TURA TOTAL"
    row = "(D) Terry Goddard " + " ".join(["1"] * 14) + " 14"
    (got,) = C.reading_rows(spaced + "\n" + row)
    assert "Coconino" not in got["figures"]


def _scan_row(name, party, figures, race="GOVERNOR"):
    return {"race": race, "party": party, "name": name, "winner": False, "write_in": False, "figures": figures}


def test_a_name_under_a_highlighter_never_enters_and_the_fresh_reading_spells_it():
    """1990 page 2: the fresh Claude reading gives "?" where a name is marked over; GLM-OCR gives a name there
    (Johnathan Hill), which never enters. Where both read the row, the fresh reading spells it (Staton, not State)
    and a party neither reader could give stays none (Rottas: "(?)" and GLM-OCR's "(C)")."""
    f = {"Maricopa": 226984, "Pima": 199742, "TOTAL": 426726}
    t = {"Maricopa": 239733, "Pima": 197737, "TOTAL": 437470}
    r = {"Maricopa": 268969, "Pima": 149392, "TOTAL": 418361}
    claude = [_scan_row("Georgia Staton", None, f, "ATTORNEY GENERAL"), _scan_row("?", "DEM", t, "STATE TREASURER"),
              _scan_row("Ray Rottas", None, r, "SECRETARY OF STATE")]  # fmt: skip
    glm = [_scan_row("Georgia State", "DEM", f, "ATTORNEY GENERAL"), _scan_row("Johnathan Hill", "DEM", t, "STATE TREASURER"),
           _scan_row("Ray Rettas", None, r, "SECRETARY OF STATE")]  # fmt: skip
    rows, _ = C.mend([], {"claude-fresh": claude, "glm-ocr": glm}, 2)
    assert sorted((x["name"], x["party"], x["votes"]) for x in rows) == [
        ("Georgia Staton", "DEM", 426726), ("Ray Rottas", None, 418361)]  # fmt: skip


def test_a_summing_reading_and_a_slip_of_another_model_settle_a_row_two_summing_readings_do_not():
    """1974's Governor: the fresh reading's Castro sums; GLM-OCR's has the same TOTAL and one county a figure off,
    so its own counties do not sum. 1988's SD4: the two Claude readings of Hardt both sum, apart in two counties:
    neither is taken."""
    castro = {"Maricopa": 140100, "Pima": 98275, "Yuma": 40000, "TOTAL": 278375}
    slip = {**castro, "Pima": 98375}
    rows, _ = C.mend([], {"claude-fresh": [_scan_row("Raul H. Castro", "DEM", castro)],
                          "glm-ocr": [_scan_row("Paul H. Castro", "DEM", slip)]}, 2)  # fmt: skip
    assert [(x["name"], x["votes"], x["read"]) for x in rows] == [("Raul H. Castro", 278375, "claude-fresh+glm-ocr-slip")]
    a = {"Apache": 2290, "Graham": 328, "Gila": 15388, "TOTAL": 18006}
    b = {"Apache": 2298, "Graham": 320, "Gila": 15388, "TOTAL": 18006}
    rows, _ = C.mend([], {"claude-fresh": [_scan_row("Bill Hardt", "DEM", a, "SD4")],
                          "claude-fresh-sonnet": [_scan_row("Bill Hardt", "DEM", b, "SD4")]}, 4)  # fmt: skip
    assert rows == []
    # a third model's text with one reading's differing cells and none of the other's settles it (GLM-OCR: 2,290, 328)
    glm = C.loose_rows('(D) A. V. "Bill" Hardt | 328 | 1,123 | 2,290 | 4,232 | 10,006')
    rows, _ = C.mend([], {"claude-fresh": [_scan_row("Bill Hardt", "DEM", a, "SD4")],
                          "claude-fresh-sonnet": [_scan_row("Bill Hardt", "DEM", b, "SD4")], "glm-ocr-loose": glm}, 4)  # fmt: skip
    assert [(x["counties"]["Apache"], x["read"]) for x in rows] == [(2290, "claude-fresh+claude-fresh-sonnet-slip-witnessed")]
    both = C.loose_rows('(D) A. V. "Bill" Hardt | 328 | 320 | 2,290')  # a witness with both readings' figures: none
    rows, _ = C.mend([], {"claude-fresh": [_scan_row("Bill Hardt", "DEM", a, "SD4")],
                          "claude-fresh-sonnet": [_scan_row("Bill Hardt", "DEM", b, "SD4")], "glm-ocr-loose": both}, 4)  # fmt: skip
    assert rows == []


def test_a_half_read_alone_gives_a_district_table_the_whole_page_lost():
    """1976's SD20: both Claude readings leave Alston's Total unread ("?"); GLM-OCR's right half has the district's
    small table, 10,045, and DeepSeek's Free OCR of the half has "(D) Alston, Lela 10,045" on a line."""
    half = "STATE SENATOR, District 20 (Maricopa) | Total | \n(D) | Alston, Lola | 10,045 | \n(R) | Adams, Howard | 8,954 | "
    glm_r = C.reading_rows(half)
    assert [(r["name"], r["figures"]) for r in glm_r] == [
        ("Alston, Lola", {"Maricopa": 10045, "TOTAL": 10045}), ("Adams, Howard", {"Maricopa": 8954, "TOTAL": 8954})]  # fmt: skip
    readings = {
        "glm-ocr-half-R": glm_r,
        "deepseek-ocr-2-free-halves-loose": C.loose_rows("(D) Alston, Lela 10,045\n(R) Adams, Howard 8,954"),
        "claude-fresh-sonnet-loose": C.loose_rows("(D) Alston, Lela | 10,0?5 |"),
    }
    rows, _ = C.mend([], readings, 6, fit=lambda race, cols: True)
    assert ("Alston, Lela", 10045, "glm-ocr-half-R+deepseek-ocr-2-free-halves-loose") in [
        (x["name"], x["votes"], x["read"]) for x in rows]  # fmt: skip
    assert C._model("glm-ocr-half-R") == "glm-ocr" and C._model("deepseek-ocr-2-free-halves-loose") == "deepseek-ocr-2"


def test_a_name_and_figures_anywhere_in_a_readings_text_bear_out_a_row():
    """DeepSeek runs a district's candidates into one table row; GLM-OCR sets a name and its figure on a line."""
    text = '(B) Peter Rios | 641 | 6,170 | 11,228 | 722 | 18,761 | (B) Jesus "Chay" Higuera | 14,646 |\n(D) Lola Alston 16,405'
    got = [(r["name"], r["every"]) for r in C.loose_rows(text)]
    assert got == [("Peter Rios", [641, 722, 6170, 11228, 18761]), ('Jesus "Chay" Higuera', [14646]),
                   ("Lola Alston", [16405])]  # fmt: skip
    # the fresh reading's Rios sums, the sonnet reading's is a slip off in Pima and the TOTAL (and sums too): DeepSeek's
    # text bears out the fresh one
    fresh = {"Gila": 641, "Pima": 6170, "Pinal": 11228, "Santa Cruz": 722, "TOTAL": 18761}
    sonnet = {**fresh, "Pima": 4170, "TOTAL": 16761}
    peer = {"Gila": 600, "Pima": 5000, "Pinal": 9000, "Santa Cruz": 500, "TOTAL": 15100}
    race = "STATE SENATOR - District No. 7"
    readings = {
        "claude-fresh": [_scan_row("Peter Rios", "DEM", fresh, race), _scan_row("Ann Other", "REP", peer, race)],
        "claude-fresh-sonnet": [_scan_row("Peter Rios", "DEM", sonnet, race), _scan_row("Ann Other", "REP", peer, race)],
        "deepseek-ocr-2-loose": C.loose_rows(text),
    }
    rows, _ = C.mend([], readings, 5)
    assert [(x["name"], x["votes"]) for x in rows if x["name"] == "Peter Rios"] == [("Peter Rios", 18761)]


def test_a_garbled_general_name_is_named_as_the_primary_prints_it():
    """2016's SD16: the general's text layer reads "scan PRIOR"; the primary's Democrat of that surname is SCOTT PRIOR."""
    ge = "data/research/sos/canvass/2016/2016__General__Official Signed State Canvass.pdf"
    pe = "data/research/sos/canvass/2016/2016__Primary__canvass2016primary.pdf"
    rows = [
        {"file": ge, "race": "State Senator - District No. 16", "party": "DEM", "name": "scan PRIOR", "votes": 30180},
        {"file": ge, "race": "State Senator - District No. 15", "party": "DEM", "name": "Kim Doe", "votes": 10},
        {"file": pe, "race": "State Senator District No. 16", "party": "DEM", "name": "SCOTT PRIOR", "votes": 7675},
        {"file": pe, "race": "State Senator District No. 15", "party": "DEM", "name": "KIM DOE", "votes": 5},
    ]
    got, n = C.named_by_primary(rows)
    assert n == 1 and got[0]["name"] == "SCOTT PRIOR" and got[1]["name"] == "Kim Doe"


def test_the_end_of_a_long_name_under_its_row_is_the_names():
    """2016's SD16 in the text layer: "(REP) DAVID CHRISTIAN" over "FARNSWORTH*", the winner's asterisk after it."""
    maricopa, pinal = C.COUNTIES.index("Maricopa"), C.COUNTIES.index("Pinal")
    figs = ["56,096"] + ["35,102" if i == maricopa else "20,994" if i == pinal else "---" for i in range(15)]
    rows = [
        ["State Senator - District No. 16"],
        ["(REP) DAVID CHRISTIAN", *figs],
        ["FARNSWORTH *"],  # the text layer sets the asterisk apart
        ["State Senator - District No. 17"],
    ]
    got = [r for r in C.parse_page(_page(rows)) if r["kind"] != "line"]
    assert [(r["name"], r["winner"]) for r in got if r["kind"] == "candidate"] == [("DAVID CHRISTIAN FARNSWORTH", True)]
    assert [r["race"] for r in got if r["kind"] == "race"] == [
        "State Senator - District No. 16",
        "State Senator - District No. 17",
    ]


def test_the_copy_beside_the_elections_own_year_goes_once_the_chosen_session_has_a_folder(tmp_path):
    """The 2026 canvass was written beside the 57th Legislature's 2nd regular session (Nov 25), then beside the 58th's
    1st (Dec 2) once its folder existed: the first copy must go, or every 2026 row is read twice."""
    import json

    root = tmp_path / "ars"
    old = root / "2026" / "57th-legislature-2nd-regular-session"
    old.mkdir(parents=True)
    row = {"race": "STATE REPRESENTATIVE - DISTRICT NO. 3", "party": "REP", "name": "Cody Reim", "write_in": False,
           "winner": True, "votes": 72895, "counties": {"Maricopa": 72895}, "page": 1, "checks": None, "read": "ocr"}  # fmt: skip
    results = tmp_path / "r.jsonl"
    results.write_text(json.dumps({"file": "2026_General_Canvass.pdf", **row}))
    assert C.write_sessions(results, root) == {"57th-legislature-2nd-regular-session": 1}
    assert (old / C.OUT_NAME).is_file()
    (root / "2027" / "58th-legislature-1st-regular-session").mkdir(parents=True)
    counts = C.write_sessions(results, root)
    assert counts == {"58th-legislature-1st-regular-session": 1, "removed 2026/57th-legislature-2nd-regular-session": 1}
    assert not (old / C.OUT_NAME).exists()


def test_a_district_cell_with_a_stop_after_district_names_its_district():
    """1978 general, page 6: both Claude readings print "| District. No. 29 | Total |"; its candidates were stored
    under the table before it (LD26)."""
    text = "\n".join([
        "| Dist. No. 26 | Total |", "| State Senator (Maricopa) |", "| (R) Rod McMullin | 11,933 |",
        "| District. No. 29 | Total |", "| State Senator (Maricopa) |", "| (D) George E. Claseman | 3,537 |",
        "| (R) Jack J. Taylor | 12,109 |", "| State Representative |", "| (R) Donna J. Carlson | 12,642 |",
    ])  # fmt: skip
    got = [(r["name"], C.office_of(r["race"])) for r in C.reading_rows(text)]
    assert got == [
        ("Rod McMullin", ("State Senator", 26)),
        ("George E. Claseman", ("State Senator", 29)),
        ("Jack J. Taylor", ("State Senator", 29)),
        ("Donna J. Carlson", ("State Representative", 29)),
    ]
    assert (m := C._DISTRICT_CELL.match("District No, 13")) is not None and m[1] == "13"


def test_a_new_district_table_ends_the_race_before_it_and_its_unheaded_row_is_the_senators():
    """1974 general, page 3: LD4's table follows LD2's House race with its "State Senator" line unread; Hardt (LD4's
    Senator) was stored as an LD2 Representative. Rows before the House heading, one a party, are the Senator's; an
    unheaded block that does not settle so is dropped."""
    head = "| Dist. No. 4 | Apache | Navajo | Greenlee | Graham | Gila | Pinal | Total |"
    before = ["| Dist. No. 2 | Pima | Santa Cruz | Total |", "| State Representatives |", "| (R) John Wettaw | 1 | 2 | 3 |"]
    text = "\n".join([
        *before, head, '| (D) A.V. "Bill" Hardt | 852 | 2,897 | 2,448 | 88 | 5,769 | 1,393 | 13,447 |',
        "| State Representatives |", "| (D) Edward G. (Bunch) Guerrero | 619 | 2,286 | 2,146 | 80 | 4,759 | 1,209 | 11,099 |",
    ])  # fmt: skip
    got = [(r["name"], C.office_of(r["race"])) for r in C.reading_rows(text)]
    assert got == [
        ("John Wettaw", ("State Representative", 2)),
        ('A.V. "Bill" Hardt', ("State Senator", 4)),
        ("Edward G. (Bunch) Guerrero", ("State Representative", 4)),
    ]
    two = "\n".join([*before, head, "| (D) A | 1 | 1 | 1 | 1 | 1 | 1 | 6 |", "| (D) B | 1 | 1 | 1 | 1 | 1 | 1 | 6 |",
                     "| State Representatives |"])  # fmt: skip
    assert [r["name"] for r in C.reading_rows(two)] == ["John Wettaw"]  # two of a party: not settled, not read


def test_a_whole_table_shifted_a_column_is_not_borne_out_by_its_own_peers_against_the_map():
    """2016 primary, page 7, LD5 (La Paz and Mohave): GLM-OCR's rows carry a dash too many ("(REP)JENNIFER JONES|-|-|
    -|-|-|-|-|640|-|7,176|..."), Jones's and Cobb's figures under Maricopa and Navajo. The digits-only reading bore out
    the figures and each shifted row bore out the other's columns; the district's map must hold them."""
    race = "STATE REPRESENTATIVE - DISTRICT NO. 5"
    blank = dict.fromkeys(C.COUNTIES)

    def row(name, figs, exact=False):
        return {"party": "REP", "name": name, "race": race, "winner": False, "write_in": False,
                "figures": {**blank, **figs}, "exact": exact}  # fmt: skip

    glm = [row("JENNIFER JONES", {"Maricopa": 640, "Navajo": 7176, "TOTAL": 7816}),
           row("REGINA COBB", {"Maricopa": 737, "Navajo": 10735, "TOTAL": 11472})]  # fmt: skip
    free = [row("JENNIFER JONES", {"Mohave": 640, "Navajo": 7176, "TOTAL": 7816}),
            row("REGINA COBB", {"Mohave": 737, "Navajo": 10735, "TOTAL": 11472})]  # fmt: skip
    ocr = [{"race": race, "party": "REP", "name": "JENNIFER JONES", "write_in": False, "winner": False, "votes": 7816,
            "counties": {"La Paz": 64, "Mohave": 7176}, "page": 7, "read": "ocr", "checks": "counties sum to 7,240"}]  # fmt: skip
    fit = lambda r, cols: all(c in ("La Paz", "Mohave") for c in cols)  # noqa: E731
    rows, n = C.mend(ocr, {"glm-ocr": glm, "deepseek-ocr-2-free": free}, 7, fit=fit)
    assert n == 0 and rows[0]["counties"] == {"La Paz": 64, "Mohave": 7176} and rows[0]["checks"]
    # with no map, the shifted reader's own peers are no witness either; a row with a cell for every column is
    rows, n = C.mend(ocr, {"glm-ocr": glm, "deepseek-ocr-2-free": free}, 7, fit=lambda r, cols: None)
    assert n == 0
    whole = [row(g["name"], {k: v for k, v in g["figures"].items() if v is not None}, exact=True) for g in glm]
    rows, n = C.mend(ocr, {"glm-ocr": whole, "deepseek-ocr-2-free": free}, 7, fit=lambda r, cols: None)
    assert n == 2 and rows[0]["counties"] == {"Maricopa": 640, "Navajo": 7176}  # Cobb added beside


def test_a_candidate_read_twice_in_a_race_is_one_row():
    """2012 general: Paul Newman as the OCR read him (party "BEN", unchecked) beside the readers' checked DEM row; 2012
    primary SD17: Bill Gates, the OCR's "DEN" and the reader's DEM, both 7,523; 1988 SD11: "Jaime P. Gutierrez" and the
    loose reading's "Jaime P. Baliorrez", both 24,930. Two candidates of one race with the same figures but names
    apart, or the same name of two parties, stay."""
    f = "data/research/sos/canvass/2012/2012__General__Canvass2012GE.pdf"

    def row(race, party, name, votes, counties, read, checks=None):
        return {"file": f, "race": race, "party": party, "name": name, "votes": votes, "counties": counties,
                "read": read, "checks": checks, "winner": False}  # fmt: skip

    cc = "CORPORATION COMMISSIONER"
    rows = [
        row(cc, "BEN", "Paul Newman", None, {"Pima": 472924}, "ocr", "no TOTAL"),
        row(cc, "DEM", "Paul Newman", 868726, {"Pima": 172924}, "glm-ocr+deepseek-ocr-2"),
        row("STATE SENATOR DISTRICT NO. 17", "DEN", "Bill Gates", 7523, {"Maricopa": 7523}, "ocr"),
        row("STATE SENATOR - DISTRICT NO. 17", "DEM", "Bill Gates", 7523, {"Maricopa": 7523}, "glm-ocr+maricopa"),
        row("STATE SENATOR - District No. 11", "DEM", "Jaime P. Gutierrez", 24930, {"Pima": 24930}, "claude-fresh+claude-fresh-sonnet"),
        row("STATE SENATOR - District No. 11", None, "Jaime P. Baliorrez", 24930, {"Pima": 24930}, "glm-ocr+deepseek-ocr-2-loose"),
        row("STATE SENATOR - District No. 12", "DEM", "Ann Smith", 5000, {"Pima": 5000}, "ocr"),
        row("STATE SENATOR - District No. 12", "REP", "Bob Jones", 5000, {"Pima": 5000}, "ocr"),
        row("STATE SENATOR - District No. 13", "DEM", "Ann Smith", 5000, {"Pima": 5000}, "ocr"),
        row("STATE SENATOR - District No. 13", "REP", "Ann Smith", 4000, {"Pima": 4000}, "ocr"),
    ]  # fmt: skip
    got, n = C.deduped(rows)
    assert n == 3
    assert [(r["party"], r["name"], r["read"]) for r in got[:3]] == [
        ("DEM", "Paul Newman", "glm-ocr+deepseek-ocr-2"),
        ("DEM", "Bill Gates", "glm-ocr+maricopa"),
        ("DEM", "Jaime P. Gutierrez", "claude-fresh+claude-fresh-sonnet"),
    ]
    assert len(got) == 7


def test_a_stop_run_into_the_surname_is_a_space():
    """1996 primary CD5: the scan's "JOHN C.ZAJAC" and the results pages' "John C. Zajac" are one surname."""
    assert C._surname("JOHN C.ZAJAC") == C._surname("John C. Zajac") == "zajac"


def test_claude_readings_giving_a_candidate_two_parties_leave_no_mix_and_the_row_unchecked():
    """1988 general, page 5, HD12: "(N) Wynonia Brewington Burke" (one Claude reading), "(R) Hymonia Brewington Burke"
    (the other), "(R) Myronia Brewington Durke" (GLM-OCR), all 1,076. The second and GLM-OCR settled the figures and
    GLM-OCR's name and the R stood. Page 2 prints the New Alliance ticket's "Wynonia Brewington Burke": that reading's
    name and party, the row unchecked; with no page to bear either out, the name stays and the party is left unsaid."""
    race = "STATE REPRESENTATIVE - District No. 12"

    def row(party, name):
        return {"race": race, "party": party, "name": name, "winner": False, "write_in": False,
                "figures": {"Pima": 1076, "TOTAL": 1076}}  # fmt: skip

    readings = {
        "claude-fresh": [row("N", "Wynonia Brewington Burke")],
        "claude-fresh-sonnet": [row("REP", "Hymonia Brewington Burke")],
        "glm-ocr": [row("REP", "Myronia Brewington Durke")],
    }
    page2 = "lenorabfulanipresidentwynoniabrewingtonburkevicepresident"
    rows, _ = C.mend([], readings, 5, printed=lambda letters: letters in page2)
    assert [(r["party"], r["name"], r["votes"]) for r in rows] == [("N", "Wynonia Brewington Burke", 1076)]
    assert rows[0]["checks"].startswith("the readers give the party apart (vision-model-1 (N) Wynonia")
    rows, _ = C.mend([], readings, 5, printed=lambda letters: False)
    assert rows[0]["party"] is None and rows[0]["checks"] and "Brewington" in rows[0]["name"]


def test_two_candidates_of_one_party_and_surname_in_a_race_are_both_kept():
    """1992 general, House 17: the canvass prints "(R) Brenda Burns | 34,071" and "(R) Robert "Bob" Burns | 28,135"
    (two readers alike). Another first name and other figures: two people, not one read twice."""
    text = "\n".join([
        "| DISTRICT 17 | MARICOPA |",
        "| STATE SENATOR |",
        '| (R) Patricia "Pat" Wright | 35,150 |',
        "| (L) Kathy L. Harrer | 9,552 |",
        "| STATE REPRESENTATIVE |",
        "| (R) Brenda Burns | 34,071 |",
        '| (R) Robert "Bob" Burns | 28,135 |',
    ])  # fmt: skip
    out, _ = C.mend([], {"claude-fresh": C.reading_rows(text), "glm-ocr": C.reading_rows(text)}, 6)
    burns = sorted((r["name"], r["votes"]) for r in out if "Burns" in r["name"])
    assert burns == [("Brenda Burns", 34071), ('Robert "Bob" Burns', 28135)]


def test_a_row_whose_name_and_party_no_reader_made_out_is_not_added():
    """1990 general, page 2: both Claude readings give the Superintendent's row as "(?) ?" and the Mine Inspector's as
    "(?) ? K. Martin", every county alike and summing (570,070 and 709,490); the names and marks are under a highlighter.
    The figures settle, but a candidate the index cannot name is not added. A row with its party and a given name read
    (1988's "(D) Laura ?") is kept, the "?" with it."""
    text = "\n".join([
        "| SUPERINTENDENT OF PUBLIC INSTRUCTION |",
        "| (?) ? | 313,738 | 256,332 | 570,070 |",
        "| (R) Bob Miller | 291,575 | 170,924 | 462,499 |",
        "| STATE MINE INSPECTOR |",
        "| (?) ? K. Martin | 392,092 | 317,398 | 709,490 |",
        "| STATE REPRESENTATIVE |",
        "| (D) Laura ? | 15,029 | — | 15,029 |",
    ])  # fmt: skip
    head = "| | MARICOPA | PIMA | TOTAL |\n"
    rows, _ = C.mend([], {"claude-fresh": C.reading_rows(head + text), "claude-fresh-sonnet": C.reading_rows(head + text)}, 2)
    assert [(r["name"], r["votes"]) for r in rows] == [("Bob Miller", 462499), ("Laura ?", 15029)]


def test_a_name_unlike_the_ocr_s_but_with_its_figures_is_still_not_added_beside_it():
    """The same surname and the same figures in the race: one candidate whose given name the OCR garbled."""
    ocr = [{"race": "R", "party": "REP", "name": "Xqzv Burns", "write_in": False, "winner": True, "votes": 34071,
            "counties": {"Maricopa": 34071}, "page": 6, "read": "ocr", "checks": None}]  # fmt: skip
    got = [{"party": "REP", "name": "Brenda Burns", "race": "R", "winner": True, "write_in": False,
            "figures": {"Maricopa": 34071, "TOTAL": 34071}}]  # fmt: skip
    rows, _ = C.mend(ocr, {"glm-ocr": got, "deepseek-ocr-2": [dict(g) for g in got]}, 6)
    assert [r["name"] for r in rows] == ["Xqzv Burns"]


# 2012's CD8 special primary, GLM-OCR's halves of page 1 (the registration and ballots-cast block above the race)
_SPECIAL_L = """ | Apache | Cochise | Coconino | Gila | Graham | Greenlee | La Paz |
REGISTRATION |
Americans Elect(AEL) | 0 | 5 | 0 | 0 | 0 | 0 | 0 |
Democratic(DEM) | 0 | 22,524 | 0 | 0 | 0 | 0 | 0 |
Green(GRN) | 0 | 137 | 0 | 0 | 0 | 0 | 0 |
Libertarian(LBT) | 0 | 336 | 0 | 0 | 0 | 0 | 0 |
Republican(REP) | 0 | 29,574 | 0 | 0 | 0 | 0 | 0 |
Others | 0 | 26,578 | 0 | 0 | 0 | 0 | 0 |
Total Eligible Registration | 0 | 79,154 | 0 | 0 | 0 | 0 | 0 |
BALLOTS CAST |
Americans Elect(AEL) | 0 | 10 | 0 | 0 | 0 | 0 | 0 |
Democratic(DEM) | 0 | 5,083 | 0 | 0 | 0 | 0 | 0 |
Green(GRN) | 0 | 18 | 0 | 0 | 0 | 0 | 0 |
Libertarian(LBT) | 0 | 22 | 0 | 0 | 0 | 0 | 0 |
Republican(REP) | 0 | 11,295 | 0 | 0 | 0 | 0 | 0 |
Total Ballots Cast | 0 | 16,428 | 0 | 0 | 0 | 0 | 0 |
PERCENT TURNOUT |
Total Voter Turnout Percent | 0 | 20.75 | 0 | 0 | 0 | 0 | 0 |
PRECINCTS | 0 | 64 | 0 | 0 | 0 | 0 | 0 |
U.S.REPRESENTATIVE IN CONGRESS-DISTRICT NO.8 |
(DEM) Ron Barber* | - | 4,915 | - | - | - | - | - |
(GRN) Richard Grayson (Write-In) | - | 1 | - | - | - | - | - |
(GRN) Charlie Manolakis* | - | 13 | - | - | - | - | - |
(REP) Frank Antenori | - | 2,483 | - | - | - | - | - |
(REP) Jesse Kelly* | - | 4,779 | - | - | - | - | - |
(REP) Martha McSally | - | 3,132 | - | - | - | - | - |
(REP) Dave Sitton | - | 843 | - | - | - | - | - |
"""
_SPECIAL_R = """Tree | La Paz | Maricopa | Mohave | Navajo | Pima | Pinal | Santa Cruz | Yavapai | Yuma | TOTAL |
0 | 0 | 0 | 0 | 0 | 23 | 0 | 0 | 0 | 0 | 28 |
0 | 0 | 0 | 0 | 0 | 105,204 | 1,820 | 1,269 | 0 | 0 | 130,817 |
0 | 0 | 0 | 0 | 0 | 662 | 1 | 10 | 0 | 0 | 810 |
0 | 0 | 0 | 0 | 0 | 2,152 | 10 | 30 | 0 | 0 | 2,528 |
0 | 0 | 0 | 0 | 0 | 121,722 | 3,839 | 1,184 | 0 | 0 | 156,319 |
0 | 0 | 0 | 0 | 0 | 94,321 | 2,337 | 956 | 0 | 0 | 124,192 |
0 | 0 | 0 | 0 | 0 | 324,084 | 8,007 | 3,449 | 0 | 0 | 414,694 |
0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 11 |
0 | 0 | 0 | 0 | 0 | 38,482 | 1,075 | 422 | 0 | 0 | 45,062 |
0 | 0 | 0 | 0 | 0 | 117 | 0 | 2 | 0 | 0 | 137 |
0 | 0 | 0 | 0 | 0 | 126 | 0 | 3 | 0 | 0 | 151 |
0 | 0 | 0 | 0 | 0 | 63,072 | 2,718 | 636 | 0 | 0 | 77,721 |
0 | 0 | 0 | 0 | 0 | 101,798 | 3,793 | 1,063 | 0 | 0 | 123,082 |
0 | 0 | 0 | 0 | 0 | 31.41 | 47.37 | 30.82 | 0 | 0 | 29.68 |
0 | 0 | 0 | 0 | 0 | 281 | 2 | 5 | 0 | 0 | 352 |
— | — | — | — | — | 37,786 | 1,068 | 416 | — | — | 44,185 |
— | — | — | — | — | 1 | 0 | 0 | — | — | 2 |
— | — | — | — | — | 101 | 0 | 2 | — | — | 116 |
— | — | — | — | — | 14,415 | 412 | 187 | — | — | 17,497 |
— | — | — | — | — | 21,065 | 1,051 | 206 | — | — | 27,101 |
— | — | — | — | — | 15,194 | 943 | 144 | — | — | 19,413 |
— | — | — | — | — | 12,054 | 303 | 99 | — | — | 13,299 |
"""


def test_halves_with_a_registration_block_above_the_race_pair_the_candidates_with_the_right_s_last_rows():
    rows = {r["name"]: r["figures"] for r in C.halves_rows(_SPECIAL_L, _SPECIAL_R)}
    assert {k: v for k, v in rows["Martha McSally"].items() if v is not None} == {
        "Cochise": 3132, "Pima": 15194, "Pinal": 943, "Santa Cruz": 144, "TOTAL": 19413}  # fmt: skip
    assert rows["Ron Barber"]["TOTAL"] == 44185 and rows["Dave Sitton"]["TOTAL"] == 13299
    assert all(C._check(f) is None for f in rows.values())


def test_halves_whose_rows_do_not_sum_once_paired_by_the_tail_are_not_read():
    # a candidate's row the right half lost: paired from the tail, a row no longer sums with its left figure
    right = _SPECIAL_R.replace("— | — | — | — | — | 101 | 0 | 2 | — | — | 116 |\n", "")
    right = right.replace(
        "0 | 0 | 0 | 0 | 0 | 281 | 2 | 5 | 0 | 0 | 352 |\n",
        "0 | 0 | 0 | 0 | 0 | 281 | 2 | 5 | 0 | 0 | 352 |\n0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 1 |\n",
    )
    assert C.halves_rows(_SPECIAL_L, right) == []


def test_a_row_a_cell_short_is_a_digit_witness_that_settles_the_ocr_s_unchecked_row():
    """2012's CD8 special general: Tesseract read Barber's TOTAL 411,204 and his Pima figure under Santa Cruz; GLM-OCR
    reads 11,946 + 95,712 + 2,485 + 1,061 = 111,204; DeepSeek-OCR-2 reads the same digits in order, a "--" short."""
    head = " | Apache | Cochise | Coconino | Gila | Graham | Greenlee | La Paz | Maricopa | Mohave | Navajo | Pima | Pinal | Santa Cruz | Yavapai | Yuma | TOTAL |"
    race = "U.S. REPRESENTATIVE IN CONGRESS - DISTRICT NO. 8"
    glm = "\n".join([head, race + " |",
                     "(DEM) Ron Barber* | - | 11,946 | - | - | - | - | - | - | - | - | 95,712 | 2,485 | 1,061 | - | - | 111,204 |",
                     "(REP) Jesse Kelly | - | 13,940 | - | - | - | - | - | - | - | - | 78,697 | 3,055 | 773 | - | - | 96,465 |"])  # fmt: skip
    ds = "\n".join([head, race,
                    "(DEM) Ron Barber* | -- | 11,946 | -- | -- | -- | -- | -- | -- | -- | 95,712 | 2,485 | 1,061 | -- | -- | 111,204 |",
                    "(REP) Jesse Kelly | -- | 13,940 | -- | -- | -- | -- | -- | -- | -- | 78,697 | 3,055 | 773 | -- | -- | 96,465 |"])  # fmt: skip
    short: list[dict] = []
    assert C.reading_rows(ds, short=short) == []
    assert short[0]["name"] == "Ron Barber" and short[0]["every"] == [1061, 2485, 11946, 95712, 111204]
    ocr = [{"race": race, "party": "DEM", "name": "Ron Barber", "write_in": False, "winner": True, "votes": 411204,
            "counties": {"Cochise": 11946, "Pima": 2485, "Santa Cruz": 4061}, "page": 1, "read": "ocr",
            "checks": "two figures under one column heading"}]  # fmt: skip
    readings = {"glm-ocr": C.reading_rows(glm), "deepseek-ocr-2-short-loose": short}
    out, n = C.mend(ocr, readings, 1, fit=lambda race, cols: cols <= {"Cochise", "Pima", "Pinal", "Santa Cruz"})
    assert n == 1 and (out[0]["votes"], out[0]["checks"]) == (111204, None)
    assert out[0]["counties"] == {"Cochise": 11946, "Pima": 95712, "Pinal": 2485, "Santa Cruz": 1061}
    # a checked OCR row is never outweighed by one reader and a short row
    checked = [
        {
            **ocr[0],
            "votes": 111204,
            "counties": {"Cochise": 11946, "Pima": 95712, "Pinal": 2485, "Santa Cruz": 1061},
            "checks": None,
        }
    ]
    out, n = C.mend(checked, readings, 1, fit=lambda race, cols: True)
    assert n == 0


def test_a_race_heading_run_into_the_first_candidate_s_row_is_the_heading_then_the_row():
    """2024 primary, SD22 (DeepSeek-OCR-2's Free OCR): Steve Robinson's 5,243, where Tesseract read 248."""
    head = "| | Apache | Cochise | Coconino | Gila | Graham | Greenlee | La Paz | Maricopa | Mohave | Navajo | Pima | Pinal | Santa Cruz | Yavapai | Yuma | TOTAL |"
    line = "| State Senator - District No. 22 | (REP) Steve Robinson *    | —    | —    | —   | —    | —    | —    | —    | —    | —    | —    | 5,243  | —    | —    | —    | —    | 5,243 |"
    (row,) = C.reading_rows(head + "\n" + line)
    assert row["race"] == "State Senator - District No. 22" and row["name"] == "Steve Robinson" and row["winner"]
    assert sorted(v for v in row["figures"].values() if v) == [5243, 5243]


def test_a_reader_s_tex_after_a_name_is_no_part_of_it():
    assert C.write_in_of("Karen Fann$\\cdot$") == ("Karen Fann", False)


def test_names_lose_the_marks_and_misread_stops_the_print_does_not_mean():
    # 1996 results pages: "* Withdrew from race after ballots were printed"; a nickname between asterisks
    assert C.clean_name("Mcfadden*", "results96") == "Mcfadden (Withdrew)"
    assert C.clean_name("Hancock, D.*", "results96") == "Hancock, D. (Withdrew)"
    assert C.clean_name("Alexander *Big Al* Schneider", "results96") == 'Alexander "Big Al" Schneider'
    # 2000 and 2014 primaries' text layer: the mark before the printed note
    assert C.clean_name("Geoffrey Weber * (Withdrew)", "text") == "Geoffrey Weber (Withdrew)"
    assert C.clean_name("Chester Crandell ** (Deceased)", "text") == "Chester Crandell (Deceased)"
    # a comma read for an initial's stop (2018 Governor, 2012)
    assert C.clean_name("Cary D, Dolego", "vision-model-1+glm-ocr") == "Cary D. Dolego"
    assert C.clean_name("Jack C, Jackson, Jr.", "vision-model-1+glm-ocr") == "Jack C. Jackson, Jr."
    assert C.clean_name("Field, Bob", "vision-model-1+glm-ocr") == "Field, Bob"


def test_the_ocr_s_surname_alone_takes_the_readers_name_where_the_figures_are_theirs():
    """2024 general CD3: Tesseract read "(DEM) Ansari", 143,336; GLM-OCR and DeepSeek-OCR-2 read "(DEM) Yassamin
    Ansari *", 143,336 under Maricopa and TOTAL."""
    race = "U.S. Representative in Congress District No. 3"
    ocr = [{"race": race, "party": "DEM", "name": "Ansari", "write_in": False, "winner": False, "votes": 143336,
            "counties": {"Maricopa": 143336}, "page": 6, "read": "ocr", "checks": None}]  # fmt: skip
    got = [{"party": "DEM", "name": "Yassamin Ansari", "race": race, "winner": True, "write_in": False,
            "figures": {"Maricopa": 143336, "TOTAL": 143336}}]  # fmt: skip
    rows, _ = C.mend(ocr, {"glm-ocr": got, "deepseek-ocr-2": [dict(g) for g in got]}, 6)
    assert [(r["name"], r["votes"], r["winner"]) for r in rows] == [("Yassamin Ansari", 143336, True)]
    # other figures: not taken
    rows, _ = C.mend([{**ocr[0], "votes": 5, "counties": {"Maricopa": 5}}], {"glm-ocr": got, "deepseek-ocr-2": got}, 6)
    assert [r["name"] for r in rows] == ["Ansari"]


def test_two_labels_together_and_a_partys_name():
    # 2010 general, page 6 (State Senator, district 28), as its text layer prints the line: dropped before
    assert C._labelled("(NONPARTISAN & INDEPENDENT) Ted Downing") == {"party": "IND", "name": "Ted Downing", "win": False}
    # a party whose name holds "independent" is a party, not an independent (constructed: no canvass prints one)
    assert C._labelled("(INDEPENDENT AMERICAN PARTY) Jane Roe")["party"] == "INDEPENDENT AMERICAN PARTY"  # pyright: ignore[reportOptionalSubscript]
    assert C._labelled("(REFORM PARTY) Stanley Lenihan")["party"] == "REFORM PARTY"  # pyright: ignore[reportOptionalSubscript]


def test_a_misprinted_code_is_the_pages_code_one_letter_away():
    assert C._slipped("REf'", {"DEM", "REP", "GRN"}) == "REP"  # 2016 general, page 11: "(REf') PAUL BABEU"
    assert C._slipped("REf'", {"DEM", "GRN"}) is None  # no code on the page it is one letter from
    assert C._slipped("REf'", {"REP", "RES"}) is None  # two a letter away: not guessed
    assert C._slipped("Dxx", {"DEM"}) is None  # two letters off
    maricopa = C.COUNTIES.index("Maricopa")
    fig = lambda total: [total] + [total if i == maricopa else "---" for i in range(15)]  # noqa: E731
    rows = [["U.S. REPRESENTATIVE IN CONGRESS - DISTRICT NO.", "1"], ["(DEM) TOM O'HALLERAN *", *fig("142,219")],
            ["(REf') PAUL BABEU", *fig("121,745")], ["(GRN) RAY PARRISH", *fig("16,746")],
            ["U.S. REPRESENTATIVE IN CONGRESS - DISTRICT NO.", "2"], ["(REP) MARTHA McSALLY *", *fig("179,806")]]  # fmt: skip
    text_layer = [(r["party"], r["name"]) for r in C.parse_page(_page(rows), slips=True) if r["kind"] == "candidate"]
    # the page's other races print REP (CD2 here, as on the real page)
    assert text_layer[:3] == [("DEM", "TOM O'HALLERAN"), ("REP", "PAUL BABEU"), ("GRN", "RAY PARRISH")]
    # an OCR'd page is not read so: the line stays a line
    assert ("REP", "PAUL BABEU") not in [(r["party"], r["name"]) for r in C.parse_page(_page(rows)) if r["kind"] == "candidate"]
    # and a slip with no code one letter away on the page is no candidate
    rows[1] = ["(DEM) TOM O'HALLERAN *", *fig("142,219")]
    rows[3] = ["(DEM) RAY PARRISH", *fig("16,746")]
    rows[5] = ["(DEM) MARTHA McSALLY", *fig("179,806")]
    assert "PAUL BABEU" not in [r.get("name") for r in C.parse_page(_page(rows), slips=True)]


def test_the_vote_by_congressional_district_of_a_preference_election_is_not_a_race(tmp_path):
    import json

    root = tmp_path / "ars"
    (root / "1997" / "43rd-legislature-1st-regular-session").mkdir(parents=True)
    row = {"party": "REP", "name": "DOLE, BOB", "write_in": False, "winner": False, "counties": {"Pima": 10},
           "checks": None, "read": "text", "url": "u"}  # fmt: skip
    results = tmp_path / "r.jsonl"
    results.write_text(
        json.dumps({"file": "files/hist/1996ppecanvass.pdf", "race": "PRESIDENT OF THE UNITED STATES", "votes": 30, "page": 2, **row}) + "\n"
        + json.dumps({"file": "files/hist/1996ppecanvass.pdf", "race": "DISTRICT 3", "votes": 10, "page": 3, **row})
    )  # fmt: skip
    C.write_sessions(results, root)
    _, rows = C.load_session(root / "1997" / "43rd-legislature-1st-regular-session" / C.OUT_NAME)
    assert [(r["office"], r["district"], r["votes"]) for r in rows] == [("President of the United States", None, 30)]


_1982_GOVERNOR = """| | Apache | Cochise | Coconino | Gila | Graham | Greenlee | Maricopa | Mohave | Navajo | Pima | Pinal | Santa Cruz | Yavapai | Yuma | TOTAL |
| GOVERNOR |
| (R) Dave Duncan (Write-in) | — | — | 4 | — | — | — | 18 | — | 5 | — | — | — | 1 | — | 28 |
(I) Frank Henry Beversdorf, Sr.
(Write-in) |  |  |  |  |  |  | 1 |  | 1 |  |  |  |  |  | 2 |
$\\cdot$ Sandy Greeneltch (Write-in) |  |  | 2 |  |  |  | 4 |  | 1 | 2 | 1 |  | 1 | 2 | 13 |
| (Write-in) Harold Bates | — | — | — | — | — | — | 4 | — | — | — | — | — | — | — | 4 |
| SECRETARY OF STATE |"""


def test_a_write_in_without_a_party_and_one_broken_over_two_lines_are_candidates_in_a_partisan_race():
    # the 1974 and 1982 general canvasses' Governor's race: write-ins the canvass prints with no party's mark ("(Write-in)
    # Harold Bates", "* Sandy Greeneltch (Write-in)") were skipped as no candidate's row, and GLM-OCR's cell broken
    # after "Sr." left Beversdorf's figures on a row of their own
    got = [(r["party"], r["name"], r["write_in"], r["figures"]["TOTAL"]) for r in C.reading_rows(_1982_GOVERNOR)]
    assert got == [
        ("REP", "Dave Duncan", True, 28),
        ("I", "Frank Henry Beversdorf, Sr.", True, 2),
        (None, "Sandy Greeneltch", True, 13),
        (None, "Harold Bates", True, 4),
    ]
    assert all(r["race"] == "GOVERNOR" for r in C.reading_rows(_1982_GOVERNOR))


def test_a_party_less_row_without_a_write_in_mark_is_still_no_candidate_in_a_partisan_race():
    text = _1982_GOVERNOR.replace("$\\cdot$ Sandy Greeneltch (Write-in)", "Sandy Greeneltch")
    assert "Sandy Greeneltch" not in [r["name"] for r in C.reading_rows(text)]


def test_a_half_page_reading_admits_no_write_in_without_a_party_mark():
    # DeepSeek-OCR-2's right half of the 1994 primary's p. 5: the half's edge cut "(R) D" from Farnsworth's name
    half = """| | Apache | Gila | Graham | Greenlee | Maricopa | Navajo | Pinal | TOTAL |
| STATE REPRESENTATIVE |
AVID C. FARNSWORTH (Write-in) | 7 | 4 | 6 | 0 | 0 | 565 | 0 | 582 | """
    assert [r["name"] for r in C.reading_rows(half)] == ["AVID C. FARNSWORTH"]
    assert C.reading_rows(half, unmarked_write_ins=False) == []


def test_a_write_in_under_a_heading_that_names_its_party_carries_that_party():
    # 1980 general, p. 2: the presidential electors' race heading names the party; the row prints none
    text = """| | Apache | Cochise | Coconino | Gila | Graham | Greenlee | Maricopa | Mohave | Navajo | Pima | Pinal | Santa Cruz | Yavapai | Yuma | TOTAL |
| PRESIDENT OF THE UNITED STATES (Barry Commoner, President, LaDonna Harris, Vice President) Citizens Party - Presidential Electors |
| Barry Commoner (WRITE-IN) | 8 | 7 | 51 | — | 2 | — | 295 | 3 | — | 148 | 11 | — | 23 | 3 | 551 |
| PRESIDENT OF THE UNITED STATES (Deirdre Griswold, President) Workers World Party - Presidential Electors |
| Deirdre Griswold (WRITE-IN) | — | — | — | — | — | — | 2 | — | — | — | — | — | — | — | 2 |"""
    got = [(r["name"], r["party"], r["write_in"], r["figures"]["TOTAL"]) for r in C.reading_rows(text)]
    assert got == [("Barry Commoner", "Citizens", True, 551), ("Deirdre Griswold", "Workers World", True, 2)]


def test_a_heading_that_names_two_parties_gives_a_write_in_none():
    assert C._heading_party("PRESIDENT (Gus Hall, President) Communist Party - Presidential Electors") == "Communist"
    assert C._heading_party("PRESIDENT (A, President) Workers World Party - Presidential Electors") == "Workers World"
    assert C._heading_party("U.S. SENATOR (Jones) Republican Party and Democratic Party") is None
    assert C._heading_party("U.S. SENATOR Libertarian Party, Republican Party") is None
    assert C._heading_party("U.S. SENATOR") is None
