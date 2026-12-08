from azlex_tools.elections import civicapi_results as c


def test_civicapis_votes_go_under_the_secretary_of_states_names():
    # 2026 CD1: civicAPI's "Jay Feely" is the ballot's Thomas "Jay" Feely IV; the SoS write-in tallies stay
    sos = [
        {"name": "Amish Shah", "party": "DEM", "votes": 185000, "write_in": 0},
        {"name": 'Thomas "Jay" Feely IV', "party": "REP", "votes": 161000, "write_in": 0},
        {"name": "Unofficial Write-in", "party": None, "votes": 12, "write_in": 1},
    ]
    civic = [{"name": "Amish Shah", "votes": 185813}, {"name": "Jay Feely", "votes": 161118}]
    got = c._matched(sos, civic)
    assert got is not None
    assert [(o["name"], o["votes"]) for o in got] == [
        ("Amish Shah", 185813),
        ('Thomas "Jay" Feely IV', 161118),
        ("Unofficial Write-in", 12),
    ]
    # accents and the governor's ticket
    accented = c._matched([{"name": "Rosanna Gabaldón", "votes": 1}], [{"name": "Rosanna Gabaldon", "votes": 5}])
    assert accented is not None and accented[0]["votes"] == 5
    assert c._matched([{"name": "Katie Hobbs (DEM) / John Giles (PND)", "votes": 1}], [{"name": "Katie Hobbs", "votes": 9}])
    # a candidate either side lacks: the race keeps the SoS count
    assert c._matched(sos[:2], civic[:1]) is None


def test_a_civicapi_race_as_a_contest():
    race = {"type": "State Senate", "district": "AZ-SD-005", "election_scope": "Local", "last_updated": "2026-11-15T19:52:26Z",
            "candidates": [{"name": "Christine Marsh", "party": "Democratic", "votes": 61086},
                           {"name": "Write-in", "party": "Nonpartisan", "votes": 9}],
            "region_results": {"maricopa": {"name": "Maricopa", "candidates": [{"name": "Christine Marsh", "votes": 61086}]}}}  # fmt: skip
    got = c.contest_of(race, "https://civicapi.org/api/v2/race/149230")
    assert got is not None
    assert got["name"] == "State Senator - District No. 5" and got["read"] == "civicAPI"
    assert [(o["name"], o["party"], o["votes"], o["counties"]) for o in got["options"]] == [
        ("Christine Marsh", "DEM", 61086, {"Maricopa": 61086})
    ]
    # a county race and a race with no count are left out
    assert (
        c.contest_of({"type": "Education", "election_scope": "Local", "candidates": [{"name": "A B", "votes": 3}]}, "u") is None
    )
    assert (
        c.contest_of({"type": "Treasurer", "election_scope": "Statewide", "candidates": [{"name": "A B", "votes": 0}]}, "u")
        is None
    )
