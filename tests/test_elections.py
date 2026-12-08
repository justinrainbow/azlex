def test_council_measures_of_one_year_and_number_are_both_kept_and_no_twin_doubles_an_unknown_election():
    from azlex_tools.elections.elections import fill_from_council

    memo = [{"number": 100, "election": "1950", "yes": 61196, "no": 91067, "votes_from": "memo"},
            {"number": 100, "election": "1950", "yes": 57201, "no": 58001, "votes_from": "memo"}]  # fmt: skip
    assert [m["yes"] for m in fill_from_council([], memo)] == [61196, 57201]  # 1950's two elections each had a 100
    found = [{"number": 101, "election": None, "yes": 5, "no": 3, "passed": True}]
    out = fill_from_council(found, [{"number": 101, "election": "1988", "yes": 5, "no": 3, "votes_from": "memo"}])
    assert len(out) == 1  # the volume's measure, its election unread, is the memo's: not added again


def test_one_of_a_same_numbered_pair_matches_the_memo_measure_with_its_votes():
    from azlex_tools.elections.elections import fill_from_council

    memo = [{"number": 100, "election": "1950", "yes": 61196, "no": 91067, "votes_from": "memo"},
            {"number": 100, "election": "1950", "yes": 57201, "no": 58001, "votes_from": "memo"}]  # fmt: skip
    found = [{"number": 100, "election": "1950 General", "yes": 57201, "no": 58001, "passed": False}]  # the second only
    out = fill_from_council(found, memo)
    assert sorted((m["yes"], m["no"]) for m in out) == [(57201, 58001), (61196, 91067)]  # both kept, none doubled


def test_a_measure_with_one_side_read_matches_the_memo_row_that_side_fits():
    from azlex_tools.elections.elections import fill_from_council

    memo = [{"number": 100, "election": "1950", "yes": 57201, "no": 58001, "votes_from": "memo"},
            {"number": 100, "election": "1950", "yes": 61196, "no": 91067, "votes_from": "memo"}]  # fmt: skip
    found = [{"number": 100, "election": "1950 General", "yes": 61196, "no": None, "passed": None}]  # yes read only
    out = fill_from_council(found, memo)
    assert sorted((m["yes"], m["no"]) for m in out) == [(57201, 58001), (61196, 91067)]  # paired by yes, none doubled


def test_a_memo_measure_matches_the_volumes_of_its_own_election_not_another_of_the_year():
    from azlex_tools.elections.elections import fill_from_council

    # 1980: Prop. 103 on the general (the volume's row) and on the June special (the memo's starred row)
    memo = [{"number": 103, "election": "1980 Special", "yes": 176185, "no": 67424, "votes_from": "memo",
             "description": "Property tax exemptions; permitting increase by legislation"},
            {"number": 103, "election": "1980", "yes": 318144, "no": 451676, "votes_from": "memo",
             "description": "Tax exemption; privately owned airports"}]  # fmt: skip
    found = [{"number": 103, "election": "1980 General", "yes": 318144, "no": 451676, "passed": False,
              "description": "Be it resolved"}]  # fmt: skip
    out = fill_from_council(found, memo)
    assert [(m["election"], m["yes"]) for m in out] == [("1980 General", 318144), ("1980 Special", 176185)]


def test_the_memo_filling_held_back_votes_drops_the_misread_note():
    from azlex_tools.elections.elections import fill_from_council

    found = [{"number": 300, "election": "1980 General", "yes": None, "no": None, "passed": None,
              "description": "[votes not shown: read the same as Proposition 800's, one number misread] Salaries"}]  # fmt: skip
    memo = [{"number": 300, "election": "1980", "yes": 434162, "no": 354421, "votes_from": "memo"}]
    (m,) = fill_from_council(found, memo)
    assert (m["yes"], m["description"]) == (434162, "Salaries")
