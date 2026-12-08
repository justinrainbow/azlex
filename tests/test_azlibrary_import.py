"""The State Library's pages turned into data files (``azlex_tools.people.azlibrary_import``), from real pages cut to
their heading and service table: Paton (1083), Antenori (41), Vogt (1537), Lujan (870), Seidel (1256), Ableser (4),
Sherwood (1602), Plumlee (1640) and William George Rosenbaum (1214)."""

from pathlib import Path

from azlex_tools.journals import member_changes as MC
from azlex_tools.people import azlibrary_import as I
from azlex_tools.people import azlibrary_page as Z

FIX = Path(__file__).parent / "fixtures" / "azlibrary_pages"


def pages(*ids: int) -> dict[int, Z.Page]:
    return {i: Z.parse((FIX / f"{i}.html").read_text(encoding="utf-8")) for i in ids}


def changes(*ids: int) -> list[dict]:
    return I.merge_changes(I.page_change_rows(pages(*ids), I.Slugs()))


def find(rows: list[dict], left: str) -> dict:
    return next(r for r in rows if left in r["left"])


def test_a_change_after_1996_from_both_sides_pages():
    rows = changes(1083, 41, 1537)
    paton = I.change_record(find(rows, "Paton"))
    assert (paton["session_slug"], paton["chamber"], paton["successor"], paton["left_date"]) == (
        "49th-legislature-2nd-regular-session", "senate", "Frank Antenori", "2010-02-22"
    )  # fmt: skip
    assert (paton["node_id"], paton["certainty"]) == ("Person/41; Person/1083", "both pages")
    vogt = I.change_record(find(rows, "Antenori"))
    assert (vogt["chamber"], vogt["left_date"], vogt["seated_date"], vogt["where"]) == (
        "house", "2010-03-04", "2010-03-16", "District 30"
    )  # fmt: skip
    assert vogt["successor"].endswith("Vogt") and vogt["how"] == "resigned"


def test_one_page_alone_and_a_chain_of_seats():
    lujan = I.change_record(find(changes(870), "Sinema"))
    assert (lujan["successor"], lujan["seated_date"], lujan["certainty"]) == ("David M. Lujan", "2012-01-12", "one page")
    rows = changes(4, 1602, 1640)
    senate = I.change_record(find(rows, "Ableser"))
    assert (senate["chamber"], senate["successor"], senate["left_date"]) == ("senate", "Andrew Sherwood", "2015-09-30")
    house = I.change_record(find(rows, "Sherwood"))
    assert (house["chamber"], house["successor"]) == ("house", "Celeste Plumlee")


def test_the_review_list_against_the_period_sources():
    existing = I.existing_changes()
    found = I.review(changes(1256, 1214), existing)
    kinds = {(f["kind"], f["left"]) for f in found}
    # Seidel replaced McConnell (died 1986-07-21); the existing row says McElhaney (died 1985-12-07)
    assert ("left differs", "Sam McConnell") in kinds and ("left_date differs", "Sam McConnell") in kinds
    # Rosenbaum died and his wife succeeded him: the journals' row that had "Mrs. W. G. Rosenbaum" leaving is gone
    # (a sentence of a wife is no seat's, 2026-12-05), Richards' History holding the change, so no mix-up is left
    assert not any(k == "widow mix-up" and "Rosenbaum" in left for k, left in kinds)


def test_names_compared_as_two_sources_print_them():
    assert I.plain("Dr. Charles William Sechrist, M.D.") == "Charles William Sechrist"
    assert I.plain("Maurice “Maury” Jerome Francois/Francis, Jr.") == "Maurice Jerome Francis"
    assert I.plain("Dunn, Clare") == "Clare Dunn" and I.plain("K.W. Lines") == "K. W. Lines"
    assert I._fuller_form("Mary Elizabeth Kelley", "Elizabeth Kelley") and I._fuller_form("K.W. Lines", "Kalvert W. Lines")
    assert I._given_conflict("Roger Irving Gleason", "Robert I. Gleason")
    assert not I._given_conflict('Frederick "Fred" Wellington Perkins', "Fred W. Perkins")
    assert not I._given_conflict('Lawrence "Larry" Aloysius Woods', "Larry Woods")
    assert not I._given_conflict("William Wesley Spaid", "Wm. Spaid") and not I._given_conflict("Philip Isley", "Phillip Isley")
    assert I._near_surname("Frank T. Poms", "Franklin Thomas Pomeroy") and I._near_surname("Bernard T. Cain", "Bernard T. Caine")


def test_the_period_sources_rank_above_the_library():
    rows = [
        {"source": "azlibrary", "session_slug": "37th-legislature-2nd-regular-session", "chamber": "house",
         "left": "Sam McConnell", "successor": "Verne D. Seidel", "how": "died", "left_date": "1986-07-21",
         "seated_date": "", "county": "", "appointed_date": "1986-08-01"},
        {"source": "richards", "session_slug": "37th-legislature-2nd-regular-session", "chamber": "house",
         "left": "Frank McElhaney", "successor": "Verne D. Seidel, Jr.", "how": "died", "left_date": "1985-12-07",
         "seated_date": "", "county": "", "appointed_date": ""},
    ]  # fmt: skip
    (c,) = MC.combine(rows)
    assert (c["left"], c["left_date"], c["sources"]) == ("Frank McElhaney", "1985-12-07", ["richards", "azlibrary"])
    assert ("left", "Sam McConnell", "azlibrary") in c["disagree"]


def test_special_session_members_and_who_sat_only_there():
    rows, summary = I.special_rosters(pages(4, 1602, 1640, 41), I.Slugs())
    assert all(r["in_regular"] in ("yes", "no") for r in rows)
    for s in summary.values():
        assert set(s["unexplained"]) <= set(s["special_only"])
