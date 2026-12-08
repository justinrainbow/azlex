"""Member changes joined across sources (``member_changes.combine``, ``note_words``, ``roster_spelling``), on the rows
of ``data/member_changes`` as they stand: two changes of one surname kept apart, and two journals of one source told
apart in a note (review of 2026-12-04, item 8)."""

import csv

from azlex_tools.journals import member_changes as mc


def _rows(source: str, text: str) -> list[dict]:
    """A source file's rows (its header and lines, tab-separated), each with its source, as ``member_changes.load``."""
    lines = [x.strip("\n").replace("|", "\t") for x in text.strip().splitlines()]
    return [{k: (v or "").strip() for k, v in r.items()} | {"source": source} for r in csv.DictReader(lines, delimiter="\t")]


RICHARDS = "session_slug|chamber|county|left|how|left_date|successor|seated_date|node_id|pages|certainty"
AZLEX_JOURNALS = (
    "session_slug|chamber|county|where|left|how|left_date|successor|appointed_date|seated_date|node_id|pages|certainty"
)
JOURNALS = "session_slug|chamber|county|where|left|how|left_date|successor|appointed_date|seated_date|node_id|pages|certainty"


def test_two_changes_of_one_surname_stay_two():
    """richards.tsv lines 17-18: Richards' History, the 10th Legislature's 1st special session (pp. 85, 91-92): Renz L.
    Jennings resigned and Rose F. Godfrey was appointed; J. F. Jennings died and Charles Jennings was appointed. One
    surname, two changes: joined, the second was lost and the first's note said Richards gives Charles Jennings."""
    rows = _rows(
        "richards",
        f"""{RICHARDS}
10th-legislature-1st-special-session|house|Maricopa|Renz L. Jennings|resigned||Rose F. Godfrey||40805|85; 91-92|narrative
10th-legislature-1st-special-session|house|Maricopa|J. F. Jennings|died||Charles Jennings||40805|85; 92|narrative""",
    )
    got = mc.combine(rows)
    assert sorted((c["left"], c["how"], c["successor"], c["disagree"]) for c in got) == [
        ("J. F. Jennings", "died", "Charles Jennings", []),
        ("Renz L. Jennings", "resigned", "Rose F. Godfrey", []),
    ]
    assert sorted(mc.note_words(c, "left") for c in got) == [
        "died; succeeded by Charles Jennings",
        "resigned; succeeded by Rose F. Godfrey",
    ]


def test_a_widow_printed_as_the_leaver_still_joins_the_history():
    """journals.tsv line 61 and richards.tsv line 80 (1949 House): the journal's "Mrs. W. G. Rosenbaum" with no
    successor read is still the History's change, so the reviewed correction finds one change to set."""
    rows = _rows(
        "journal",
        f"""{JOURNALS}
19th-legislature-1st-regular-session|house|Gila|Gila|Mrs. W. G. Rosenbaum|died|||||38726|42|uncertain: no successor read""",
    ) + _rows(
        "richards",
        f"""{RICHARDS}
19th-legislature-1st-regular-session|house|Gila|W. G. Rosenbaum|died|1949-01-12|Edwynne C. (Polly) Rosenbaum|1949-01-17|40833|45-49|narrative""",
    )
    (c,) = mc.combine(rows)
    assert c["successor"] == "Edwynne C. (Polly) Rosenbaum"


SAME_SOURCE = f"""{AZLEX_JOURNALS}
51st-legislature-2nd-regular-session|house||District 27|Ruben Gallego|resigned|2014-03-13|Norma A. Munoz|2014-03-24||house-2014|8|journal
55th-legislature-2nd-regular-session|house||District 27|Diego Rodriguez|resigned|2021-11-11|Marcelino Quiñonez|2021-12-15|2021-12-16|house-2022|10|journal
55th-legislature-2nd-regular-session|house||District 28|Aaron Liberman|resigned|2021-09-20|Sarah Liguori|2021-10-18|2021-10-26|house-2022|10|journal
51st-legislature-2nd-regular-session|house|||Ruben Gallego|resigned|2014-03-14|Norma A. Muñoz||2014-03-24|senate-2014|7|journal
55th-legislature-1st-regular-session|house|||Diego Rodriguez|resigned|2021-11-12|Marcelino Quinonez||2021-12-16|senate-2021|6|journal
55th-legislature-1st-regular-session|house|||Aaron Lieberman|resigned|2021-09-20|Sarah Liguori||2021-10-26|senate-2021|6|journal"""


def _by_left(changes: list[dict]) -> dict[str, dict]:
    return {c["left"]: c for c in changes}


def test_two_journals_of_one_source_are_named():
    """azleg_journals.tsv lines 5, 23, 24 (the House journals' roster footnotes) and 56, 64, 65 (the Senate's): the
    2014 House journal prints Gallego's resignation on March 13, the 2014 Senate journal on March 14; the 2022 House
    journal Rodriguez's on November 11, the 2021 Senate journal on November 12. A note named both "the journal"."""
    got = _by_left(mc.combine(_rows("azleg_journals", SAME_SOURCE)))
    assert mc.note_words(got["Ruben Gallego"], "left") == (
        "resigned 2014-03-13; succeeded by Norma A. Munoz, seated 2014-03-24"
        " (the 2014 House journal; the 2014 Senate journal gives 2014-03-14)"
    )
    assert mc.note_words(got["Diego Rodriguez"], "left") == (
        "resigned 2021-11-11; succeeded by Marcelino Quiñonez, seated 2021-12-16"
        " (the 2022 House journal; the 2021 Senate journal gives 2021-11-12)"
    )


def test_the_name_as_the_roster_spells_it():
    """The 2022 House journal's footnote (p. 10) prints "Aaron Liberman"; the 2021 Senate journal's (p. 6), the 54th and
    55th Legislatures' rosters ("Aaron Lieberman", "LIEBERMAN, Aaron") and the roll calls print Lieberman. The note
    had read "appointed to succeed Aaron Liberman (resigned) ... (the journal; the journal gives Aaron Lieberman)"."""
    c = _by_left(mc.combine(_rows("azleg_journals", SAME_SOURCE)))["Aaron Liberman"]
    assert mc.note_words(c, "successor") == (
        "appointed to succeed Aaron Liberman (resigned); seated 2021-10-26"
        " (the 2022 House journal; the 2021 Senate journal gives Aaron Lieberman)"
    )
    for roster_name in ("Aaron Lieberman", "LIEBERMAN, Aaron"):
        fixed = mc.roster_spelling(c, "left", roster_name)
        assert fixed["left"] == "Aaron Lieberman"
        assert fixed["disagree"] == [("left", "Aaron Liberman", "azleg_journals")]
        assert mc.note_words(fixed, "successor") == (
            "appointed to succeed Aaron Lieberman (resigned); seated 2021-10-26"
            " (the 2021 Senate journal; the 2022 House journal gives Aaron Liberman)"
        )
    # a roster that prints neither spelling, or the kept one, leaves the change as it is
    assert mc.roster_spelling(c, "left", "Aaron Liberman") is c
    assert mc.roster_spelling(c, "left", "Sarah Liguori") is c


def test_a_change_of_how_other_says_seat_vacated_for_one_who_sat_and_not_seated_for_one_who_never_did():
    """``how`` "other" read "not seated or left the seat" for all four such changes. Quelland sat from 2009 and was
    removed (2010); Carreon's seat was declared vacated (1940); Hathaway (1955, under 25) and Myers (1961, never
    qualified) never sat. ``sat`` (the index: a left date or a roster row of an earlier session) decides."""
    quelland = {"how": "other", "left_date": "2010-05-27", "successor": "Kimberly Yee", "seated_date": "2010-08-04",
                "left": "Doug Quelland", "disagree": [], "sources": ["azleg_journals"], "sat": True}  # fmt: skip
    assert mc.note_words(quelland, "left") == "seat vacated 2010-05-27; succeeded by Kimberly Yee, seated 2010-08-04"
    assert mc.note_words(quelland, "successor") == "appointed to succeed Doug Quelland (seat vacated); seated 2010-08-04"
    myers = dict(quelland, left="Robert L. Myers", left_date="", successor="Derek Van Dyke", seated_date="1961-01-24", sat=False)
    assert mc.note_words(myers, "successor") == "appointed to succeed Robert L. Myers (not seated); seated 1961-01-24"
    assert mc.note_words(dict(myers, sat=None), "left") == "not seated; succeeded by Derek Van Dyke, seated 1961-01-24"
