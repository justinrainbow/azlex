"""A Committee Action row whose fourth count OCR lost: the attachments after it are not a count."""

from azlex_tools.journals.committee_minutes import table_votes


def _one(line: str) -> dict:
    (v,) = table_votes(line, ocr=True)
    return v


def test_attachments_after_a_lost_count_are_not_the_absent_count():
    # 2025 House LARA, 02/03: the rows before end 21,22 and 23,24
    v = _one("HB2639 DP 5-2-0- 25,26")
    assert v["counts"] == [5, 2, 0]
    assert v["ayes"] == 5 and v["nays"] == 2 and v["outcome"] == "carried"
    assert "the fourth count (absent) is unread" in v["notes"]
    assert _one("SCR1027 DPA 4-2-0- 11,1213")["counts"] == [4, 2, 0]


def test_whole_rows_keep_four_counts():
    for line, counts in [
        ("HB2577 DP 5-2-0-2 23,24", [5, 2, 0, 2]),
        ("HB2100 DPA/SE 7-0-0-0 4,5,6", [7, 0, 0, 0]),
        ("HB2001 DP 10-0-0-0,4,5", [10, 0, 0, 0]),  # the attachments run on with no space: the count stands
        ("HB2679 DP 7-2-1- 0 8,9", [7, 2, 1, 0]),  # a space, but no attachment list after the figure
    ]:
        v = _one(line)
        assert v["counts"] == counts
        assert len(v["notes"]) == 1
