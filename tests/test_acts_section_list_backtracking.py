"""A long list of section numbers that "of this act" does not follow must fail to match at once. The list pattern
repeated a group that held ``\\d+``, so a run of N multi-digit numbers could be split 2**k ways each and the match
backtracked exponentially: 10 numbers took 0.4 s, 14 more than 20 s. Laws 1980, second special session, chapter 8,
section 101, as amended by Laws 1980, chapter 218, section 12, lists about 110 sections with "§§" and an OCR break
("T1"), and parse_effective reads "§§" lists as "Sections" when nothing else names them."""

import datetime as dt
import signal
import time

import pytest

from azlex_tools.session_laws import acts


class _TooSlow(Exception):
    pass


def _alarm(*_):
    raise _TooSlow


@pytest.fixture
def two_seconds():
    old = signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(2)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)


def test_fourteen_numbers_without_of_this_act(two_seconds):
    text = "Sections " + ", ".join(str(100 + i) for i in range(14)) + " shall not become effective"
    start = time.monotonic()
    assert list(acts._OF_THIS_ACT.finditer(text)) == []
    assert time.monotonic() - start < 0.5


def test_a_long_section_sign_list_with_an_ocr_break(two_seconds):
    # the shape of 1980 2nd s.s. ch. 8 sec. 101 as amended: "§§ 1, 2, ..., 70, T1, 73, ..." with no "of this act" after
    nums = [str(n) for n in range(1, 71)] + ["T1"] + [str(n) for n in range(73, 111)]
    text = (
        "Sec. 101. Conditional enactment; effective date\n\nA. The provisions of §§ "
        + ", ".join(nums)
        + " shall not become effective unless the provisions of H.B. 2013 are passed."
    )
    unit = acts.Unit(number="101", kind="conditional", heading="Conditional enactment", text=text)
    changes = [acts.Change(str(n), "amend", section=f"43-{1000 + n}") for n in range(1, 111)]
    acts.parse_effective([unit], dt.date(1980, 7, 3), None, changes)


def test_the_list_still_reads_when_of_this_act_follows(two_seconds):
    text = "Sections 1, 2, 3 and 10 through 12 of this act are effective from and after June 30, 1999."
    assert acts._act_section_numbers(text) == ["1", "2", "3", "10", "11", "12"]
