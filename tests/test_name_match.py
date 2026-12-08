"""The session-scoped name matcher (``azlex_tools.people.name_match``), from real roster lines and the State Library's
list (data/azlibrary/legislators_list_2026-11-25.tsv); each legislator's service as its page gives it, reduced to the
sessions the test needs."""

import sqlite3

from azlex_tools.people import azlibrary as A
from azlex_tools.people import azlibrary_page as Z
from azlex_tools.people import name_match as N
from azlex_tools.people import persons as P

LIST = {r["library_id"]: r for r in A.read_export()}


def page(lid: int, service: list[tuple[int, str, str]], female: bool = False, aka: tuple[str, ...] = ()) -> Z.Page:
    """A page reduced to its gender, other names and the service rows (legislature, chamber, county)."""
    rows = [
        Z.Service(raw={"chamber": ch.title(), "county": county}, legislature=leg, session="regular", number=1)
        for leg, ch, county in service
    ]
    return Z.Page(name=LIST[lid]["raw"], info={"Gender": "Female" if female else "Male"}, other_names=list(aka), service=rows)


def gaz(pages: dict[int, Z.Page]) -> dict[int, N.Legislator]:
    return N.gazetteer([LIST[i] for i in pages], pages)


def _ord(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def entries(*members: tuple[str, int, str, str]) -> list[dict]:
    """Roster entries (``persons.load``) from (printed name, legislature, chamber, county)."""
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE members (id INTEGER, session_slug TEXT, chamber TEXT, name TEXT, district INTEGER, "
                "counties TEXT, home TEXT)")  # fmt: skip
    for i, (name, leg, ch, county) in enumerate(members):
        con.execute(
            "INSERT INTO members VALUES (?, ?, ?, ?, NULL, ?, NULL)",
            (i, f"{_ord(leg)}-legislature-1st-regular-session", ch, name, county),
        )
    return P.load(con)


def one(name: str, leg: int, ch: str, county: str, pages: dict[int, Z.Page]) -> N.Match:
    (m,) = N.match_all(entries((name, leg, ch, county)), gaz(pages))
    return m


def test_the_ocr_distance():
    assert N.ocr_similarity("comell", "cornell") > 0.95  # rn read as m
    assert N.ocr_similarity("berb", "herb") > 0.9 and N.ocr_similarity("millcr", "miller") > 0.9  # h/b, e/c
    assert N.ocr_similarity("pockets", "peck") < 0.5


def test_exact_normalized_and_near_within_the_session():
    pages = {1003: page(1003, [(6, "senate", "Navajo")]), 1201: page(1201, [(1, "senate", "Cochise")])}
    # 6th Legislature Senate, "Robert IL. Moore": the OCR's "IL." for L. (Robert E. Lee Moore, the volume's p. 10)
    m = one("Robert IL. Moore", 6, "senate", "Navajo", pages)
    assert (m.library_id, m.level) == (1003, "near") and m.score - m.runner_up >= N.MARGIN
    # 36th Legislature House, "Denney, Bob": Robert "Bob" Marion Denny, by the nickname and the surname a letter off
    m = one("Denney, Bob", 36, "house", "Pima", {348: page(348, [(36, "house", "Pima")]), **pages})
    assert (m.library_id, m.level) == (348, "near")


def test_service_decides_between_namesakes():
    # the Hershbergers: Joseph Peter III in the House 1971-84, J. Peter "Pete" IV 2001-08; the list matcher had them
    # the other way round
    pages = {639: page(639, [(31, "house", "Pima")]), 638: page(638, [(45, "house", "Pima")])}
    assert one("Hershberger, Pete", 31, "house", "Pima", pages).library_id == 639
    assert one("Hershberger, J. Peter", 45, "house", "Pima", pages).library_id == 638


def test_a_wife_under_her_husbands_initials_and_a_married_name():
    # 10th Legislature House, "Mrs. H. C. Caveness": Ann Blanche E. Cavness, the woman of the surname that session
    pages = {242: page(242, [(10, "house", "Maricopa")], female=True)}
    m = one("Mrs. H. C. Caveness", 10, "house", "Maricopa", pages)
    assert (m.library_id, m.level) == (242, "mrs")
    # 40th Legislature House, "Graham, Lisa": Lisa Graham Keegan, by her name before marriage
    pages = {546: page(546, [(40, "house", "Maricopa")], female=True), 766: page(766, [(40, "house", "Maricopa")])}
    m = one("Graham, Lisa", 40, "house", "Maricopa", pages)
    assert (m.library_id, m.level) == (546, "married")


def test_a_garbled_line_read_again_and_noise_left_alone():
    # 16th Legislature Senate, "A, C, Stanton": the commas for periods
    pages = {1309: page(1309, [(16, "senate", "Greenlee")])}
    m = one("A, C, Stanton", 16, "senate", "Greenlee", pages)
    assert m.library_id == 1309 and m.note.startswith("read as")
    # 21st Legislature House, "Deceased; William S. Porter": the note before the name
    m = one("Deceased; William S. Porter", 21, "house", "Maricopa", {1139: page(1139, [(21, "house", "Maricopa")])})
    assert m.library_id == 1139
    # 27th Legislature Senate, a note read as a member; 45th House, OCR noise: never matched
    pages = {1170: page(1170, [(27, "senate", "Cochise")])}
    assert one("Appointed to replace B. C. Rhodes", 27, "senate", "Cochise", pages).note == "not a name"
    assert one("Pockets, = 0", 45, "house", "Maricopa", {1105: page(1105, [(45, "house", "Maricopa")])}).library_id is None


def test_elimination_and_a_page_that_leaves_the_session_out():
    # 9th Legislature House, Yavapai: "W. L. Benham" as printed, the one entry and the one candidate left
    ents = entries(("W. L. Benham", 9, "house", "Yavapai"), ("R. L. Finch", 9, "house", "Yavapai"))
    g = gaz({104: page(104, [(9, "house", "Yavapai")]), 445: page(445, [(9, "house", "Yavapai")])})
    got = {next(iter(e["names"])): m for e, m in zip(ents, N.match_all(ents, g))}
    assert got["R. L. Finch"].library_id == 445
    assert (got["W. L. Benham"].library_id, got["W. L. Benham"].level) == (104, "elimination")
    # 56th Legislature House: Sarah Liguori's page lists only the 57th; a roster name that fits her exactly is taken
    # outside the page's service (the roster's own "LIGOURI", a letter swap, is near and stays unmatched: the fallback
    # takes exact and normalized names only)
    m = one("Liguori, Sarah", 56, "house", "Maricopa", {1719: page(1719, [(57, "house", "Maricopa")])})
    assert (m.library_id, m.level) == (1719, "exact, outside service")
