"""Today's behaviour of the whole-title repeal readers in ``azlex_mcp.store`` (``_whole_title_repeal``,
``_in_excepted_part``), pinned on constructed act titles and section numbers. Several of these document known limits,
not what the law says: a change that fixes one should change its test on purpose. Pure functions, no index needed."""

from azlex_mcp import store


def _title(text: str) -> dict:
    return {"action": "repeal", "title_text": text}


def test_the_exception_the_act_title_states_is_read():
    t = "AN ACT relating to education; repealing title 15, Arizona Revised Statutes, except chapter 9, article 4; adding"
    assert store._whole_title_repeal(_title(t), "15") == ("9", "4")
    assert store._whole_title_repeal(_title("AN ACT REPEALING TITLE 16, ARIZONA REVISED STATUTES, EXCEPT CHAPTER 11"), "16") == (
        "11",
        None,
    )
    # not a repeal row, or another title: nothing
    assert store._whole_title_repeal({"action": "renumber", "title_text": t}, "15") is None
    assert store._whole_title_repeal(_title(t), "16") is None


def test_known_limits_of_the_title_reading():
    # KNOWN LIMIT: a plural exception is not read, so the whole title is taken as repealed (an over-reach)
    t = "AN ACT repealing title 15, Arizona Revised Statutes, except chapters 9 and 10; adding a new title 15"
    assert store._whole_title_repeal(_title(t), "15") == (None, None)
    # KNOWN LIMIT: only the first "repealing title N" of the act's title is tried
    t = "AN ACT repealing title 9, Arizona Revised Statutes; repealing title 15, Arizona Revised Statutes; adding"
    assert store._whole_title_repeal(_title(t), "15") is None
    # KNOWN LIMIT: a second exception is dropped (only chapter 11 is excepted)
    t = "AN ACT repealing title 16, Arizona Revised Statutes, except chapter 11 and article 2 of chapter 3"
    assert store._whole_title_repeal(_title(t), "16") == ("11", None)
    # KNOWN LIMIT: an OCR space before the comma ("titie 16 , Arizona") is not read ("titie" alone is)
    assert store._whole_title_repeal(_title("AN ACT repealing titie 16 , Arizona Revised Statutes"), "16") is None
    assert store._whole_title_repeal(_title("AN ACT repealing titie 16, Arizona Revised Statutes"), "16") == (None, None)


def test_the_excepted_chapter_is_read_from_the_hundreds():
    assert store._in_excepted_part("15-931", "9", None)
    assert store._in_excepted_part("15-931.01", "9", None)
    assert store._in_excepted_part("15-1001", "10", None)
    assert store._in_excepted_part("16-1101", "11", None)
    assert not store._in_excepted_part("15-1001", "9", None)
    assert not store._in_excepted_part("15-931", None, None)  # no exception


def test_known_limits_of_the_hundreds_rule():
    # KNOWN LIMIT: an excepted article is taken as its whole chapter (1981 ch. 1 excepted chapter 9, article 4 only;
    # an old 15-9xx section of another article is spared too)
    assert store._in_excepted_part("15-901", "9", "4")
    # KNOWN LIMIT: a letter-suffixed number or one of under three digits is never excepted
    assert not store._in_excepted_part("15-931A", "9", None)
    assert not store._in_excepted_part("15-91", "9", None)
    # KNOWN LIMIT: a chapter that ran past its hundred is not followed (an old 15-1001 in chapter 9 would not be spared)
    assert not store._in_excepted_part("15-1001", "9", None)
