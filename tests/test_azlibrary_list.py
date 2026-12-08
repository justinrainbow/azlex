"""The State Library's exported list of legislators (``azlex_tools.people.azlibrary``) and the name check behind
``scripts/review/azlibrary_names.py``. Names are the export's own lines."""

import sys
from pathlib import Path

from azlex_tools.people import azlibrary as A
from azlex_tools.people import persons as P

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "review"))

from azlibrary_names import junk, reparsed  # noqa: E402

level, resolve, surname_keys = A.level, A.resolve, A.surname_keys


def test_an_export_line_is_surname_suffix_given_and_nickname():
    assert A.parse_export_name('Abril, Sr., Anthony "Tony" Rodriquez') == {
        "surname": "Abril",
        "suffix": "Sr.",
        "given": "Anthony Rodriquez",
        "nickname": "Tony",
        "raw": 'Abril, Sr., Anthony "Tony" Rodriquez',
    }
    curly = A.parse_export_name("Ackerman, II, Leopold “Lee”")
    assert (curly["surname"], curly["suffix"], curly["given"], curly["nickname"]) == ("Ackerman", "II", "Leopold", "Lee")
    double = A.parse_export_name("Adams White, Ruth N.")
    assert (double["surname"], double["suffix"], double["given"]) == ("Adams White", "", "Ruth N.")


def test_degrees_and_titles_are_not_given_names():
    patton = A.parse_export_name("Patton, Jr. M.D., Dr. Oliver Beirne")
    assert (patton["suffix"], patton["given"]) == ("Jr. M.D.", "Oliver Beirne")
    dunn = A.parse_export_name("Dunn, CSJ, Sister Clare")
    assert (dunn["suffix"], dunn["given"]) == ("CSJ", "Clare")
    assert A.parse_export_name("Brooks, Sr., Rev. Dr. George Benjamin")["given"] == "George Benjamin"


def test_each_spelling_the_library_offers_is_an_entry():
    surs = {e["sur"] for e in A.export_entries(A.parse_export_name("Malony/Maloney, Thomas"))}
    assert surs == {"malony", "maloney"}
    givens = {e["given"] for e in A.export_entries(A.parse_export_name("Murphy, Micheal/Michael Mike F."))}
    assert givens == {("micheal", "mike", "f"), ("michael", "mike", "f")}
    # a double surname: the whole, and each part ("Ruth Adams White" in one roster, "Ruth Adams" in another)
    keys = {e["sur_key"] for e in A.export_entries(A.parse_export_name("Adams White, Ruth N."))}
    assert keys == {"adamswhite", "adams", "white"}


def _ent(name):
    sur, given = P.parse_name(name) or ("", ())
    return {
        "sur": sur,
        "given": given,
        "forms": {given},
        "names": {name},
        "nicks": set(P.nicknames(name)),
        "bracketed": P.bracketed(name),
        "suffix": set(),
        "mrs": "Mrs" in name,
    }


def _lib(raw):
    return A.export_entries(A.parse_export_name(raw))[0]


def test_levels_exact_normalized_and_near():
    assert level(_ent("Norman H. Abell"), _lib("Abell, Norman Harlow Blackstock")) == 0
    assert level(_ent("Tony Abril"), _lib('Abril, Sr., Anthony "Tony" Rodriquez')) == 0
    assert level(_ent("J. M. Ball"), _lib("Ball, John Milton")) == 1
    assert level(_ent("Roy F. Kelly"), _lib("Kelley, Roy Flewen")) == 2  # a surname a letter off
    assert level(_ent("Lillhan Retzloff"), _lib("Retzloff, Lillian E.")) == 2  # a first name a letter off
    assert level(_ent("C. W. Roberts"), _lib("Abell, Norman Harlow Blackstock")) is None


def test_a_surname_in_two_words_is_compared_whole():
    assert "deconcini" in surname_keys(_ent("Evo J. De Concini"))
    assert level(_ent("Evo J. De Concini"), _lib("DeConcini, Evo J.")) == 0
    assert level(_ent("De Long, William J"), _lib("DeLong, William J.")) == 0


def test_a_library_id_goes_only_to_a_one_to_one_match():
    # person 1 matches list name 10 alone; persons 2 and 3 share list name 20 equally; person 4 is fixed by a capture
    cands = {1: {10: 0}, 2: {20: 1}, 3: {20: 1}, 4: {30: 1, 40: 1}, 5: {30: 1}}
    got = resolve(cands, {4: 40}, {}, {})
    assert got == {1: 10, 4: 40, 5: 30}
    # a Jr. takes the Jr. list name over his father's
    assert resolve({1: {50: 0, 51: 0}}, {}, {1: {"jr"}}, {50: {"sr"}, 51: {"jr"}}) == {1: 51}


def test_a_row_with_commas_for_periods_or_an_office_is_read_again():
    by_key = {}
    for lid, raw in ((1309, "Stanton, Alfred Clarence"), (576, 'Haldiman, Jr., Joseph "Joe" Charles')):
        for le in A.export_entries(A.parse_export_name(raw)):
            by_key.setdefault(le["sur_key"], []).append((lid, le))
    assert reparsed("A, C, Stanton", by_key) == {1309}
    assert reparsed("Joe C. Haldiman, Pres.", by_key) == {576}
    assert reparsed("Joe C. Haldiman", by_key) == set()  # read as it is already
    assert junk("Majority TL SEIN NHI 07.8") and junk("Appointed to replace B. C. Rhodes") and not junk("Lee Kuteh")


def test_a_hyphenated_surname_is_compared_by_its_parts():
    assert level(_ent("Michelle Ugenti-Rita"), _lib("Ugenti, Michelle")) == 0


def test_a_degree_or_dr_is_not_the_given_names():
    # the five Wayback captures whose degree persons.parse_name read as the given names ("ph", "d")
    for name, sur, given in (
        ("John F. Wettaw, Ph.D.", "wettaw", ("john", "f")),
        ("Dr. Charles William Sechrist, M.D.", "sechrist", ("charles", "william")),
        ("Dr. Carroll Clark Creighton, M.D.", "creighton", ("carroll", "clark")),
        ("Benjamin Edward Briscoe, M.D.", "briscoe", ("benjamin", "edward")),
        ("Frank William Boville, D.D.S.", "boville", ("frank", "william")),
    ):
        e = A._entry({"names": [name]})
        assert e is not None and (e["sur"], e["given"]) == (sur, given)
    assert A.strip_degrees("Wettaw, PhD, John F") == "Wettaw , John F"
    assert A.strip_degrees("Robert M. D. Smith") == "Robert M. D. Smith"  # initials, not a degree


def test_a_capture_with_a_degree_joins_its_roster_entries():
    ents = [
        {**_ent("John F. Wettaw"), "leg": 31, "chamber": "house", "counties": {"coconino"}},
        {**_ent("John F. Wettaw"), "leg": 32, "chamber": "house", "counties": {"coconino"}},
    ]
    cap = {"id": 1456, "names": ["John F. Wettaw, Ph.D."], "service": [(31, "house", "coconino"), (32, "house", "coconino")]}
    assert A.claimed(ents, [cap]) == {1456: [0, 1]}
