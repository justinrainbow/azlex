from azlex_tools.bill_status import bill_status_sponsors as s


def test_an_overview_s_sponsors_and_roles():
    text = "BILL STATUS OVERVIEW\nHB2541\nSPONSORS:\nGERARD\nP\nMCGRATH\nC\nO'HALLERAN\nC\nTITLE:\nsomething\n"
    assert s.from_overview(text) == [
        {"name": "Gerard", "role": "prime"},
        {"name": "McGrath", "role": "cosponsor"},
        {"name": "O'Halleran", "role": "cosponsor"},
    ]


def test_an_introduced_bill_s_names_by_chamber():
    text = "¦ HB 2015 ¦\n¦ Introduced by ¦\n¦ Senator Bee; Representatives Hubbs, Konopnicki ¦\n-------------\nAN ACT\n"
    got = s.from_introduced(text, "hb2015")
    assert [(g["name"], g["chamber"], g["role"]) for g in got] == [
        ("Bee", "senate", "prime"), ("Hubbs", "house", "prime"), ("Konopnicki", "house", "prime")]  # fmt: skip


def test_a_house_sponsor_of_a_senate_bill_is_found_on_the_house_roster():
    from azlex_tools import index

    def m(i, surname, given):
        return {"id": i, "surname_key": surname, "name_key": f"{given} {surname}", "district": "1", "from": None}

    rosters = {"senate": [m(1, "burns", "brenda"), m(2, "kaites", "tom")],
               "house": [m(3, "allen", "carolyn"), m(4, "burns", "bob")]}  # fmt: skip
    row = {"name": "Allen", "chamber": "senate", "source": "status overview"}
    assert index._status_sponsor(row, rosters, {}, 1997) == (3, "house")
    # the bill's own chamber first: a surname both rosters hold stays the senator
    assert index._status_sponsor({**row, "name": "Burns B"}, rosters, {}, 1997) == (1, "senate")
    assert index._status_sponsor({**row, "name": "Kaites"}, rosters, {}, 1997) == (2, "senate")
    # an introduced bill names each chamber itself: no second roster
    assert index._status_sponsor({**row, "source": "introduced text"}, rosters, {}, 1997) == (None, "senate")


def test_an_introduced_bills_primes_are_the_names_before_the_colon():
    from azlex_tools.bill_status import bill_status_sponsors as S

    text = (
        "Introduced by Senators Guenther, Arzberger; Representatives Carruthers, Weiers: Senators Aguirre, Bee; "
        "Representatives Anderson, Weason (with permission of Rules) A CONCURRENT RESOLUTION"
    )
    got = [(r["name"], r["chamber"], r["role"]) for r in S.from_introduced(text, "SJR1001")]
    assert got == [
        ("Guenther", "senate", "prime"), ("Arzberger", "senate", "prime"), ("Carruthers", "house", "prime"),
        ("Weiers", "house", "prime"), ("Aguirre", "senate", "cosponsor"), ("Bee", "senate", "cosponsor"),
        ("Anderson", "house", "cosponsor"), ("Weason", "house", "cosponsor"),
    ]  # fmt: skip


def test_an_introduced_bill_posted_only_as_pdf_gives_its_sponsors(tmp_path):
    import pymupdf

    bills = tmp_path / "47leg_2R" / "bills"
    bills.mkdir(parents=True)
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "HB 2824\nIntroduced by\nRepresentatives Farnsworth, Gorman\nAN ACT")
    doc.save(bills / "hb2824p.pdf")
    got = s.read_session(tmp_path / "47leg_2R", {})
    assert [(g["measure"], g["name"], g["role"]) for g in got] == [
        ("HB2824", "Farnsworth", "prime"),
        ("HB2824", "Gorman", "prime"),
    ]


def test_2026s_introduced_bills_are_read_where_no_journal_is_posted(tmp_path, capsys):
    root = tmp_path / "ars"
    (root / "2026" / "57th-legislature-2nd-regular-session").mkdir(parents=True)
    files = tmp_path / "files"
    for folder in ("57leg_2R", "57leg_1R"):
        (files / folder / "bills").mkdir(parents=True)
        (files / folder / "bills" / "HB2002P.htm").write_text(
            "<p>HB 2002</p><p>Introduced by Representative Powell</p><p>AN ACT</p>", encoding="utf-8"
        )
    s.main([str(files), "--root", str(root)])
    out = capsys.readouterr().out
    assert "57leg_2R" in out and "57leg_1R" not in out  # 2025's sponsors come from its journals' histories
