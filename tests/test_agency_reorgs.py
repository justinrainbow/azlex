from azlex_tools.finance import agency_reorgs


def test_an_agency_year_carries_its_reorganisation():
    (des,) = agency_reorgs.for_agency_year("DEA", 2015)
    assert (des["kind"], des["role"], des["act"]) == ("split", "from", "Laws 2014, 2nd Special Session, ch. 1")
    assert agency_reorgs.for_agency_year("CHA", 2015)[0]["role"] == "to"
    assert agency_reorgs.for_agency_year("DEA", 2016) == []
    assert agency_reorgs.for_agency_year(None, 2015) == []


def test_every_entry_has_its_evidence():
    for r in agency_reorgs.REORGS:
        assert r["note"] and r["fiscal_years"] and r["keys"]
        assert r["act"] or "no act" in r["note"]  # an act checked in the index, or said to be missing
