"""An effective date the act gives by counting from another day is computed: months after the act's own date, the first
Sunday after the referendum's ninety days, the first of the month after the date the act would otherwise take effect.
A tax act's "taxable periods beginning the first day of the month following the general effective date" is the day the
act applies from, not its effective date. The clauses are the acts' own words."""

import datetime as dt

from azlex_tools.session_laws import acts

AMEND = "Sec. {n}. Section {s}, Arizona Revised Statutes, is amended to read:\n\n{s}. Text"


def _parse(path: str, clause: str, amended: list[tuple[str, str]], general: dt.date, number: str = "99"):
    units = [acts.Unit(number=n, kind="", text=AMEND.format(n=n, s=s), path=path) for n, s in amended]
    units.append(acts.Unit(number=number, kind="", text=f"Sec. {number}. Effective date\n\n{clause}", path=path))
    changes = [acts.Change(n, "amend", section=s) for n, s in amended]
    eff = acts.parse_effective([acts.classify_unit(u) for u in units], general, None, changes)
    rows = {c.section: (c.eff_kind, c.eff_date, acts._RELATIVE_NOTE in (c.basis or "")) for c in changes}
    return eff, rows


def _path(year: int, slug: str, chapter: str) -> str:
    return f"ars/{year}/{slug}/session-laws/sections/chapter-{chapter}/section-1.md"


def test_six_months_after_the_acts_effective_date():
    # Laws 2025, ch. 66, sec. 15: the general effective date is September 26, 2025
    eff, rows = _parse(
        _path(2025, "57th-legislature-1st-regular-session", "66"),
        "Section 36-2069, Arizona Revised Statutes, as added by this act, is effective six months after the effective "
        "date of this act.",
        [("11", "36-2069"), ("12", "36-2070")],
        dt.date(2025, 9, 26),
        number="15",
    )
    assert (eff.kind, eff.date) == ("general", dt.date(2025, 9, 26))
    assert rows["36-2069"] == ("stated", dt.date(2026, 3, 26), True)
    assert rows["36-2070"] == (None, None, False)


def test_the_first_sunday_following_ninety_days_after_the_close_of_the_session():
    # Laws 1971, ch. 172, sec. 30: the session adjourned May 14, 1971; ninety days after is Thursday, August 12
    eff, _ = _parse(
        _path(1971, "30th-legislature-1st-regular-session", "172"),
        "The provisions of this act shall become effective on the first Sunday following ninety days after the close of "
        "the thirtieth legislature, first regular session.",
        [("1", "20-1001")],
        dt.date(1971, 8, 13),
        number="30",
    )
    assert (eff.kind, eff.date, eff.uncertain) == ("stated", dt.date(1971, 8, 15), False)


def test_the_first_sunday_next_following_the_expiration_of_ninety_days_after_sine_die():
    # Laws 1974, ch. 155, sec. 7: the session adjourned May 10, 1974; ninety days after is Thursday, August 8
    eff, _ = _parse(
        _path(1974, "31st-legislature-2nd-regular-session", "155"),
        "The provisions of this act shall become effective on the first Sunday next following the expiration of a period "
        "of ninety days after the adjournment sine die of the thirty-first legislature, second regular session.",
        [("1", "36-2201")],
        dt.date(1974, 8, 9),
        number="7",
    )
    assert (eff.kind, eff.date) == ("stated", dt.date(1974, 8, 11))


def test_another_sessions_ninety_days_are_not_counted():
    eff, _ = _parse(
        _path(1974, "31st-legislature-2nd-regular-session", "155"),
        "The provisions of this act shall become effective on the first Sunday following ninety days after the close of "
        "the thirtieth legislature, first regular session.",
        [("1", "36-2201")],
        dt.date(1974, 8, 9),
    )
    assert (eff.kind, eff.date) == ("stated", None)


def test_the_first_of_the_month_following_the_date_it_would_otherwise_become_effective():
    # Laws 1974, ch. 139, sec. 26: the general effective date is August 9, 1974
    eff, _ = _parse(
        _path(1974, "31st-legislature-2nd-regular-session", "139"),
        "The provisions of this act shall become effective the first of the month following the date it would otherwise "
        "become effective by operation of law.",
        [("1", "43-1001")],
        dt.date(1974, 8, 9),
        number="26",
    )
    assert (eff.kind, eff.date) == ("stated", dt.date(1974, 9, 1))


def test_sections_effective_the_first_day_of_the_first_calendar_month_after_they_would_otherwise_have_become_effective():
    # Laws 1981, 2nd S.S., ch. 2, sec. 39: the general effective date is October 24, 1981
    eff, rows = _parse(
        _path(1981, "35th-legislature-2nd-special-session", "2"),
        "A. Except as otherwise provided in this section this act is effective as provided by law. B. Sections 8, 22 and "
        "25 of this act are effective on the first day of the first calendar month after they would otherwise have "
        "become effective as provided by law. C. Sections 7, 17, 20, 26 and 27 of this act are effective on July 1, "
        "1982. F. Section 28-1591, Arizona Revised Statutes, as amended by § 23 of this act is effective on the "
        "first day of the first calendar month after it would otherwise have become effective as provided by law.",
        [("7", "28-301"), ("8", "28-302.02"), ("22", "28-1555"), ("23", "28-1591"), ("25", "28-1598"), ("30", "28-1599")],
        dt.date(1981, 10, 24),
        number="39",
    )
    assert (eff.kind, eff.date) == ("general", dt.date(1981, 10, 24))
    for s in ("28-302.02", "28-1555", "28-1591", "28-1598"):
        assert rows[s] == ("stated", dt.date(1981, 11, 1), True), s
    assert rows["28-301"][:2] == ("stated", dt.date(1982, 7, 1))
    assert rows["28-1599"] == (None, None, False)


def test_taxable_periods_from_the_month_after_the_general_date_are_applies_from():
    # Laws 2016, ch. 359, sec. 4: the act takes effect on the general date, August 6, 2016
    eff, rows = _parse(
        _path(2016, "52nd-legislature-2nd-regular-session", "359"),
        "This act applies to taxable periods beginning the first day of the month following the general effective date.",
        [("1", "43-1022")],
        dt.date(2016, 8, 6),
        number="4",
    )
    assert (eff.kind, eff.date, eff.applies_from) == ("general", dt.date(2016, 8, 6), dt.date(2016, 9, 1))
    assert rows["43-1022"] == (None, None, False)


def test_months_later_keeps_the_day_or_takes_the_months_last():
    assert acts._months_later(dt.date(2025, 9, 26), 6) == dt.date(2026, 3, 26)
    assert acts._months_later(dt.date(2025, 8, 31), 6) == dt.date(2026, 2, 28)
    assert acts._months_later(dt.date(2025, 12, 15), 1) == dt.date(2026, 1, 15)
