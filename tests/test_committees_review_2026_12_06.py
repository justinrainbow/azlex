"""Committee rosters: one spelling a committee, no later legislature's officer (review of v2026.12.06p)."""

from azlex_tools.people import committees as C


def _seat(committee, role, name, captured=None, chamber="house"):
    return {"chamber": chamber, "committee": committee, "role": role, "name": name, "captured": captured}


def test_a_committee_spelled_two_ways_is_one_roster():
    # 2009 House journal p. 33 "Ways & Means": Murphy, Chair; Lesko, Vice Chair; the member pages "Ways and Means"
    rows = [
        _seat("Ways & Means", "chair", "Murphy"),
        _seat("Ways and Means", "vice chair", "Debbie Lesko", "2016-07-06"),
        _seat("Ways and Means", "member", "Jack Harper", "2016-07-06"),
        _seat("Standing Committees Agriculture, Water and Lands", "member", "Shope"),
        _seat("Agriculture, Water and Lands", "chair", "Pratt"),
        _seat("Ways & Means", "chair", "Yarbrough", chamber="senate"),
    ]
    assert C.unify_committee_names(rows) == 2
    assert {r["committee"] for r in rows if r["chamber"] == "house"} == {"Ways and Means", "Agriculture, Water and Lands"}
    assert rows[-1]["committee"] == "Ways & Means"  # the other chamber's committee keeps its own spelling


def test_a_page_captured_after_the_term_gives_no_officer_of_the_next_legislature():
    slug = "56th-legislature-1st-regular-session"
    rows = [
        _seat("Health & Human Services", "chair", "Steve Montenegro"),  # the 2023 journal
        _seat("Health & Human Services", "chair", "Selina Bliss", "2026-05-31"),  # her seat in the 57th
        _seat("Health & Human Services", "member", "Selina Bliss", "2026-05-31"),
        _seat("Natural Resources", "chair", "Jake Flake"),
        _seat("Natural Resources", "chair", "Robert Blendu", "2025-09-22"),  # a successor in the term: not the 57th's chair
        _seat("House Ethics Committee", "chair", "Joseph Chaplik", "2025-08-12"),  # no record of the term: kept
        _seat("Commerce", "chair", "Justin Wilmeth"),
        _seat("Commerce", "chair", "Justin Wilmeth", "2025-08-12"),  # the same member: kept, one person
    ]
    later = [
        _seat("Health and Human Services", "chair", "Selina Bliss", "2026-05-31"),
        _seat("House Ethics Committee", "chair", "Lupe Diaz", "2026-05-31"),
    ]
    assert C.drop_late_officers(rows, slug, later) == 1
    assert ("Health & Human Services", "chair", "Selina Bliss") not in {(r["committee"], r["role"], r["name"]) for r in rows}
    assert len(rows) == 7
