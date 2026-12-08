"""A section page whose number the parser split takes the whole number its own address gives: 13-201 of 1999 was
filed as "13-20113" with the heading "-201. Requirements for criminal liability", and 49-191.02 of 2000 as a third
version of 49-191 with the heading "-02. Eligibility and application requirements"."""

from azlex_tools.index import _split_number_repaired

WB = "http://web.archive.org/web/19991128185506id_/http://www.azleg.state.az.us:80/ars"


def test_the_titles_digits_run_onto_the_number():
    fields = {"section": "13-20113", "heading": "-201. Requirements for criminal liability", "version": None,
              "original_url": "http://www.azleg.state.az.us:80/ars/13/201.htm", "source_url": f"{WB}/13/201.htm"}  # fmt: skip
    body = "# 13-20113. -201. Requirements for criminal liability\n\nThe minimum requirement for criminal liability ..."
    f, b = _split_number_repaired(fields, body)
    assert (f["section"], f["heading"], f["version"]) == ("13-201", "Requirements for criminal liability", 1)
    assert b.splitlines()[0] == "# 13-201. Requirements for criminal liability"
    assert b.endswith("criminal liability ...")
    assert fields["section"] == "13-20113"  # the file's own fields are not changed


def test_a_lost_decimal_part():
    fields = {"section": "49-191", "heading": "-02. Eligibility and application requirements", "version": 3,
              "source_url": "http://web.archive.org/web/20010204183000id_/http://www.azleg.state.az.us:80/ars/49/00191-02.htm"}  # fmt: skip
    f, _ = _split_number_repaired(fields, "# 49-191. -02. Eligibility and application requirements\n\nA. ...")
    assert (f["section"], f["heading"], f["version"]) == ("49-191.02", "Eligibility and application requirements", 1)


def test_nothing_changes_without_the_address_bearing_it_out():
    body = "# 13-20113. -201. Requirements\n\nText"
    # another page's address
    fields = {"section": "13-20113", "heading": "-201. Requirements", "source_url": f"{WB}/13/202.htm"}
    assert _split_number_repaired(fields, body) == (fields, body)
    # no address at all
    fields = {"section": "13-20113", "heading": "-201. Requirements"}
    assert _split_number_repaired(fields, body) == (fields, body)
    # an ordinary heading
    fields = {"section": "13-201", "heading": "Requirements for criminal liability", "source_url": f"{WB}/13/201.htm"}
    assert _split_number_repaired(fields, "# 13-201. Requirements") == (fields, "# 13-201. Requirements")
    # a heading that begins with a dash but is not the rest of the number
    fields = {"section": "13-201", "heading": "-201. Requirements", "source_url": f"{WB}/13/201.htm"}
    assert _split_number_repaired(fields, body)[0] is fields
