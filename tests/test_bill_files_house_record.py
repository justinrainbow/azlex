"""The House's record of a 1971 bill, from the two vision readers' real readings of H.B. 301 (node 306884, p. 1) and
H.B. 129 (306712)."""

import datetime as dt

from azlex_tools.bill_files import house_record as h

WINDOW = (dt.date(1971, 1, 11), dt.date(1971, 5, 14))

GLM_HB301 = """House Bill 301 Introduced by Sawyer of 8; Pacheco, Ryan of 9; Cajero, Walker of 10; Dew-
First Reading 2-16-71 making unlawful Turley of 30

Second Reading 2-17-71 sexual materials, providing public display of certain explicit; exemptions

<table border="1"><tr><td>Referred to Committees on</td><td>Date reported</td><td>Recommendations</td></tr><tr><td>Rules</td><td>3/24</td><td>c.p.</td></tr><tr><td>Health &amp; Welfare</td><td>3/19</td><td>amend do pass</td></tr><tr><td>Judiciary, Suffrage &amp; Elections</td><td>3/15</td><td>do pass</td></tr></table>

Rules Report 3/24 Committee of Whole House 3/24 amend do pass

Enrolling & Engrossing Report 3/24

Third Reading 3/24 passed 55 Ayes 0 Nays 5 Not voting

Senate Action 517 passed amended 29 Ayes 0 Nays 1 Not voting 517 McCannell concur in Senate amend . Carried . Final Passage 57 days 0 nays 3 xv.

Governor's Action 5710 Signed ( 5710 )

Chapter No. 153"""

DEEPSEEK_HB301 = """<|ref|>text<|/ref|><|det|>[[220, 204, 860, 301]]<|/det|>
First Reading 2-16-71

Second Reading 2-17-71

Refered to Committees on

Date reported

Recommendations

Rules

3/24

C 4b

Health & Welfare

3/17

appendd paper

Judiciary, Suffrage & Elections

3/15

do paper

Rules Report 3/24

Committee of Whole House 3/24 amended do paper

Enrolling & Engrossing Report 3/24

Third Reading 3/24 passed 55 Ayes 0 Nays 5 Not voting

Senate Action 57 passed amended 29 Ayes 0 Nays 1 Not voting

Senate Action 57 passed amended 29 Ayes 0 Nays 1 Not voting

Senate Action 57 passed amended 29 Ayes 0 Nay

Senate Action 57 passed amended 29 Ayes 0 Nays 1 Not voting

Governor's Action 57/0 Signed (57a)

Chapter No. /53"""


def index(**acts) -> h.Index:
    votes = {
        ("HB301", "house", "third reading"): [
            {"date": "1971-03-24", "yes": 55, "no": 0, "not_voting": 5, "excused": None, "absent": None}
        ],
        ("HB301", "house", "final reading"): [
            {"date": "1971-05-07", "yes": 57, "no": 0, "not_voting": 3, "excused": None, "absent": None}
        ],
    }
    return h.Index({"HB301": {"chapter": "153", "signed_date": "1971-05-10", **acts}}, votes)


def test_a_slash_read_as_a_digit_or_dropped():
    d = h.date_candidates("5710", 1971, (WINDOW[0], WINDOW[1] + dt.timedelta(days=15)))
    assert d.candidates == (("1971-05-10", "slash read as 7"),)
    assert h.date_candidates("517", 1971, WINDOW).candidates == (("1971-05-07", "slash read as 1"),)  # 5/17 is after sine die
    assert h.date_candidates("3118", 1971, WINDOW).values == {"1971-03-18"}  # 306941's Health & Welfare, "3/18"
    assert h.date_candidates("57", 1971, WINDOW).candidates == (("1971-05-07", "slash dropped"),)
    assert h.date_candidates("2-16-71", 1971, WINDOW).candidates == (("1971-02-16", "as written"),)
    assert h.date_candidates("513", 1971, WINDOW).values == {"1971-05-03", "1971-05-13"}  # 5/3 or 5/13: settled elsewhere


def test_a_looping_reading_is_kept_once():
    body, looped = h.clean(DEEPSEEK_HB301)
    assert looped and body.count("Senate Action 57 passed amended") == 1


def test_the_settle_rules_on_hb301():
    g = h.parse(GLM_HB301, 1971, WINDOW)
    d = h.parse(DEEPSEEK_HB301, 1971, WINDOW)
    rec = h.settle_record(g, d, "HB301", index())
    # both readers alike
    assert rec["third_reading_tally"]["value"] == [55, 0, 5] and rec["third_reading_tally"]["source"] == "glm+deepseek"
    assert rec["first_reading"]["value"] == "1971-02-16"
    # "153" and "/53": the slash taken for the 1
    assert rec["chapter"]["value"] == 153 and rec["chapter"]["source"] == "glm+deepseek"
    # "517" and "57": both can be 5/7 only
    assert rec["senate_action"]["value"] == "1971-05-07" and rec["senate_action"]["source"] == "glm+deepseek"
    # GLM's "5710 Signed ( 5710 )": the day the House was told, uncertain (DeepSeek's "57/0" reads as no date); the
    # day he signed, in parentheses, against acts.signed_date
    assert rec["governor_date"]["status"] == "uncertain"
    gov = rec["governor_signed"]
    assert (gov["value"], gov["source"], gov["read_as"]) == ("1971-05-10", "glm+acts", ["slash read as 7"])
    # GLM alone reads the final passage ("57 days 0 nays 3 xv"): settled by the House's final reading
    assert rec["final_passage_tally"]["source"] == "glm+floor_votes"
    # Health & Welfare: GLM 3/19, DeepSeek 3/17: no index for a committee report, so uncertain, both quoted
    rows = {r["name"]: r for r in rec["committees"]["rows"]}
    assert rows["Health & Welfare"]["status"] == "uncertain"
    assert (rows["Health & Welfare"]["glm"]["date"], rows["Health & Welfare"]["deepseek"]["date"]) == ("3/19", "3/17")
    assert rows["Rules"]["date"] == "1971-03-24" and rows["Rules"]["status"] == "clean"


def test_an_index_that_differs_from_both_readers_is_flagged():
    g = h.parse(GLM_HB301, 1971, WINDOW)
    d = h.parse(DEEPSEEK_HB301, 1971, WINDOW)
    rec = h.settle_record(g, d, "HB301", index(chapter="135"))
    assert rec["chapter"]["value"] == 153 and rec["chapter"]["index_differs"] == "acts ['135']"


def test_one_reader_without_the_index_stays_uncertain():
    got = h.settle(
        "third_reading", {"glm": h.date_candidates("3/29", 1971, WINDOW), "deepseek": h.date_candidates("3/25", 1971, WINDOW)}
    )
    assert got["status"] == "uncertain" and got["readings"] == {"glm": "3/29", "deepseek": "3/25"}
    got = h.settle(
        "third_reading",
        {"glm": h.date_candidates("3/29", 1971, WINDOW), "deepseek": h.date_candidates("3/25", 1971, WINDOW)},
        ("floor_votes", {"1971-03-29"}),
    )
    assert (got["value"], got["source"]) == ("1971-03-29", "glm+floor_votes")  # H.B. 129 (306712)


def test_has_reading_only_for_the_pages_read(tmp_path):
    (tmp_path / "glm-ocr-b1").mkdir()
    (tmp_path / "glm-ocr-b1" / "306884_p0001.txt").write_text("Chapter No. 153", encoding="utf-8")
    assert h.has_reading(tmp_path, "306884", 1)
    assert not h.has_reading(tmp_path, "306884", 2)


def test_the_whole_page_reading_is_preferred(tmp_path):
    from azlex_tools.bill_files.house_record import _mode_rank

    paths = [tmp_path / d / "306884_p0001.txt" for d in ("glm-ocr-b1-wholepage", "glm-ocr-b1", "glm-ocr-b1-nocrop")]
    assert sorted(paths, key=_mode_rank)[-1].parent.name == "glm-ocr-b1-wholepage"
    assert sorted(paths[1:], key=_mode_rank)[-1].parent.name == "glm-ocr-b1-nocrop"


def test_deepseek_counting_loops_are_cut_and_the_text_after_kept():
    from azlex_tools.bill_files.house_record import strip_counting

    run = " ".join(f"{n}." for n in range(915, 999))
    text, cut = strip_counting(f"SCR 15 {run} Senate Concurrent Resolution 15")
    assert cut and "915" not in text and "Senate Concurrent Resolution 15" in text
    text, cut = strip_counting("/".join(str(n) for n in range(2649, 2700)) + "\nChapter 153")
    assert cut and text.strip() == "Chapter 153"
    text, cut = strip_counting(" ".join(f"3/{n}" for n in range(1597, 1640)) + " 3rd Reading 3/24")
    assert cut and "3rd Reading 3/24" in text
    # a form's real dates and short sequences are left alone
    text, cut = strip_counting("Introduced 2-16-71 1st Reading 2/16 2nd Reading 2/17 Rules 3/24 1 2 3")
    assert not cut and "2/17" in text


def test_counting_loops_inside_a_date_shape_are_cut():
    from azlex_tools.bill_files.house_record import strip_counting

    for loop in (
        " ".join(f"3/{n}" for n in range(1621, 1660)),
        " ".join(f"2/{n}/2022" for n in range(435, 470)),
        " ".join(f"5/7 {n}." for n in range(975, 1010)),
    ):
        text, cut = strip_counting(f"Rules 3/24 do pass {loop} Chapter 153")
        assert cut, loop[:20]
        assert "Rules 3/24 do pass" in text and "Chapter 153" in text and "/2022" not in text


def test_a_tally_over_the_chambers_seats_is_a_misread_even_where_both_readers_agree():
    from azlex_tools.bill_files.house_record import settle_tally

    vote = {"yes": 51, "no": 9, "not_voting": 0, "excused": 0, "absent": 0}
    out = settle_tally({"glm": (57, 9, 0), "deepseek": (57, 9, 0)}, [vote], 60)
    assert out["status"] == "uncertain" and "index_differs" not in out
    out = settle_tally({"glm": (51, 9, 0), "deepseek": (57, 9, 0)}, [vote], 60)
    assert out["status"] == "clean" and out["value"] == [51, 9, 0]


def test_two_readers_agreeing_on_a_bare_number_do_not_make_it_a_date():
    from azlex_tools.bill_files import house_record as hr

    window = (dt.date(1974, 1, 14), dt.date(1974, 5, 10))
    a = hr.date_candidates("28", 1974, window)
    out = hr.settle("third_reading", {"glm": a, "deepseek": a})
    assert out["status"] == "uncertain"
    b = hr.date_candidates("2/8", 1974, window)
    out = hr.settle("third_reading", {"glm": b, "deepseek": a})
    assert out["status"] == "clean" and str(out["value"]) == "1974-02-08"


def test_a_signed_date_both_readers_give_does_not_outweigh_the_volume():
    # H.B. 212, 1971 (node 306795): "4/7 Signed (4/6)", the slash upright; both readers read "(4/16)". The volume
    # prints "Approved by the Governor—April 6, 1971" (20971, p. 124), so the record's date stays uncertain.
    told = h.date_candidates("4/7", 1971, WINDOW)
    signed = h.date_candidates("4/16", 1971, WINDOW)
    g = {"governor_date": told, "governor_signed": signed}
    idx = h.Index({"HB212": {"chapter": "22", "signed_date": "1971-04-06"}}, {})
    gov = h.settle_record(g, dict(g), "HB212", idx)["governor_signed"]
    assert (gov["status"], gov["value"], gov["agreed"]) == ("uncertain", None, "1971-04-16")
    assert gov["index_differs"] == "acts ['1971-04-06']" and "source" not in gov
    # where the readers meet the index, the date stands as before
    idx = h.Index({"HB212": {"chapter": "22", "signed_date": "1971-04-16"}}, {})
    gov = h.settle_record(g, dict(g), "HB212", idx)["governor_signed"]
    assert (gov["status"], gov["value"], gov["source"]) == ("clean", "1971-04-16", "glm+deepseek")
