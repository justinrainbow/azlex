import pymupdf

from azlex_tools.journals import journal_sponsors as J


def _index_pdf(tmp_path):
    """An index of senators page: the star of a prime sponsorship is a glyph of its own at the margin."""
    lines = [
        (None, "INDEX OF SENATORS"),
        (None, "426"),
        (None, "ALLEN, SYLVIA (R) District 6"),
        (None, "Bills, Memorials and Resolutions introduced:"),
        (None, "appropriation; best land management practices (SB 1477)"),
        ("*", "appropriation; commission for postsecondary education - now:"),
        (None, "    TPT; over the top (SB 1019, CH 189)"),
        ("*", "legislators; mileage rate; distance (SB 1558 - VETOED)"),
        (None, "occupational licensing; reciprocity (HB 2569, CH 55)"),
        (None, "Prime Sponsored Bills = 2"),
        (None, "Co-Sponsored Bills = 2"),
        (None, "Total Bills = 4"),
        (None, "Committee Appointments:"),
        (None, "Standing Committees:"),
        (None, "Education, Chairman; Health and Human Services"),
        (None, "ALSTON, LELA (D) District 24"),
        (None, "President Pro Tempore"),
        (None, "Bills, Memorials and Resolutions introduced:"),
        ("*", "abortion; objection; pharmacists; repeal (SB 1455)"),
        (None, "Prime Sponsored Bills = 2"),
        (None, "Total Bills = 1"),
    ]
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    for i, (star, text) in enumerate(lines):
        y = 60 + 14 * i
        if star:
            page.insert_text((90, y), star, fontsize=9)
        page.insert_text((108, y), text, fontsize=9)
    pdf = tmp_path / "senate-2019.pdf"
    doc.save(pdf)
    return pdf


def test_a_senators_measures_from_the_index_of_senators(tmp_path):
    allen, alston = J.parse(_index_pdf(tmp_path))
    assert (allen["name"], allen["party"], allen["district"]) == ("ALLEN, SYLVIA", "R", 6)
    got = [(i["measure"], i["prime"], i["chapter"], i["vetoed"]) for i in allen["items"]]
    assert got == [
        ("SB1477", False, None, False),
        ("SB1019", True, 189, False),
        ("SB1558", True, None, True),
        ("HB2569", False, 55, False),
    ]
    assert allen["items"][1]["title"] == "appropriation; commission for postsecondary education - now: TPT; over the top"
    assert allen["checks"] == []
    # the line after the heading is the senator's office, not an item; the totals disagree with the items
    assert [i["measure"] for i in alston["items"]] == ["SB1455"] and alston["items"][0]["prime"]
    assert alston["checks"] == ["prime: 2 printed, 1 starred"]


def test_sponsors_render_and_load(tmp_path):
    senators = J.parse(_index_pdf(tmp_path))
    path = tmp_path / J.OUT_NAME
    path.write_text(J.render("54th-legislature-1st-regular-session", 2019, senators, {"url": "u", "sha256": "s"}))
    fm, back = J.load_session(path)
    assert fm["senators"] == 2 and fm["items"] == 5 and fm["checks_failed"] == 1
    assert [s["items"] for s in back] == [s["items"] for s in senators]
    assert back[1]["checks"] == senators[1]["checks"] and back[0]["district"] == 6
