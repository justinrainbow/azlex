"""A house form's "Introduced by ... of District 5": the district word the OCR left behind is not a sponsor. The names
are 1975 HB 2001's as the house form reads them (32nd Legislature, 1st Regular Session)."""

from azlex_tools.bill_files import forms


def _names(*names):
    return [{"name": n, "role": "sponsor", "position": i + 1} for i, n in enumerate(names)]


def test_district_words_are_dropped_and_cut_from_names():
    got = forms.clean_sponsors(_names("Dist", "Lindman of Dist", "West of Dist", "Rockwell"))
    assert [(n["name"], n["position"]) for n in got] == [("Lindman", 1), ("West", 2), ("Rockwell", 3)]


def test_the_ocr_forms_of_the_district_word():
    got = forms.clean_sponsors(
        _names("District by request", "Mr. Burgess of District by request", "Mr. Adams ofDistrict", "Richey gf Dist",
               "Stone of Distrct", "Flake Dist", "of Dist")
    )  # fmt: skip
    assert [n["name"] for n in got] == ["Mr. Burgess", "Mr. Adams", "Richey", "Stone", "Flake"]


def test_a_word_that_only_begins_with_dist_stays():
    assert [n["name"] for n in forms.clean_sponsors(_names("DISTRIBUTION", "Lindman"))] == ["DISTRIBUTION", "Lindman"]


def test_two_sponsors_read_as_one_word_are_parted_by_the_sessions_surnames():
    """1985's HB2094: "GUTIERREZAKUNASEK", the report's "GUTIERREZ A" (Alfredo, beside Jaime) and KUNASEK on one line;
    1983's "GETZWILLERHARDT"; "GUTIERREZIKUNASEK", the initial misread, still parts Kunasek off. "CGCUTIERREZAKLINASEK"
    parts no way the roster gives, and a member's own surname is never parted."""
    surnames = frozenset({"gutierrez", "kunasek", "getzwiller", "hardt", "barr", "hill"})
    got = forms.clean_sponsors(_names("BARR", "GUTIERREZAKUNASEK", "GETZWILLERHARDT", "HILL"), surnames)
    assert [(n["name"], n["position"], n.get("fused")) for n in got] == [
        ("BARR", 1, None), ("GUTIERREZ A", 2, "GUTIERREZAKUNASEK"), ("KUNASEK", 3, "GUTIERREZAKUNASEK"),
        ("GETZWILLER", 4, "GETZWILLERHARDT"), ("HARDT", 5, "GETZWILLERHARDT"), ("HILL", 6, None),
    ]  # fmt: skip
    assert forms.split_fused("GUTIERREZIKUNASEK", surnames) == ["GUTIERREZ I", "KUNASEK"]
    assert forms.split_fused("CGCUTIERREZAKLINASEK", surnames) is None
    assert forms.split_fused("KUNASEK", surnames) is None and forms.split_fused("Gutierrezkunasek", surnames) is None
    assert [n["name"] for n in forms.clean_sponsors(_names("GUTIERREZAKUNASEK"))] == ["GUTIERREZAKUNASEK"]  # no roster


def test_the_house_form_reader_cuts_them():
    assert [n["name"] for n in forms._plain_names("Lindman of Dist. 5, West of Dist. 7, Rockwell")] == [
        "Lindman", "West", "Rockwell"
    ]  # fmt: skip
