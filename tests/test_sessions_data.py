import datetime as dt

from azlex_tools import sessions_data


def test_sessions_load_and_general_effective_dates():
    sessions = sessions_data.load()
    s = sessions["56th-legislature-1st-regular-session"]
    assert s.sine_die == dt.date(2023, 7, 31)
    assert (s.general_effective_date, s.general_effective_date_source) == (dt.date(2023, 10, 30), "printed")
    # printed date agrees with the 91-day rule
    assert s.sine_die is not None
    assert s.sine_die + dt.timedelta(days=91) == s.general_effective_date
    r = sessions["43rd-legislature-1st-regular-session"]
    assert (r.general_effective_date, r.general_effective_date_source) == (dt.date(1997, 7, 21), "computed")
    assert r.volumes == ("20950", "20947", "20948")
    # a special session of the previous legislature in an even year is allowed
    assert sessions["47th-legislature-1st-special-session"].year == 2006
    assert sessions_data.by_volume(sessions)["293252"] is s
    assert sessions_data.regular_session_for_year(sessions, 2023) is s
    assert sessions_data.regular_session_for_year(sessions, 1914) is None
    # the 1st Legislature first met in 1912, at statehood (the year rule gives 0)
    first = sessions_data.regular_session_for_year(sessions, 1912)
    assert first is not None and first.slug == "1st-legislature-regular-session"
    assert all(x.convened <= x.sine_die for x in sessions.values() if x.sine_die)


def test_a_special_session_from_1989_on_takes_councils_date_or_none():
    sessions = sessions_data.load()
    got = lambda slug: (sessions[slug].general_effective_date, sessions[slug].general_effective_date_source)
    # every measure effective on signing: Council gives the signing day, not sine die + 91
    assert got("44th-legislature-7th-special-session") == (dt.date(2000, 12, 14), "council")
    # Council as printed where it disagrees with the volumes, unless corrected by a ruling: the 1993 sixth special
    # session takes the ninety-first day after its sine die, the reason joining its source note
    s = sessions["41st-legislature-6th-special-session"]
    assert got(s.slug) == (dt.date(1994, 2, 10), "computed")
    assert s.council_effective_date == dt.date(1994, 12, 10)
    assert s.source_note and s.source_note.endswith(
        "; General effective date February 10, 1994, the ninety-first day after the session adjourned on November 11,"
        " 1993; Legislative Council's General Effective Dates page prints 12-10-1994, a date every other 1993-94"
        " special session's arithmetic contradicts."
    )
    assert got("50th-legislature-2nd-special-session") == (dt.date(2011, 5, 17), "council")
    # no date on Council's page ("No Legislation"): none
    assert got("44th-legislature-3rd-special-session") == (None, "none")
    # a regular session is unchanged
    assert got("43rd-legislature-1st-regular-session") == (dt.date(1997, 7, 21), "computed")


def test_each_date_says_how_it_is_known():
    sessions = sessions_data.load()
    s = sessions["57th-legislature-2nd-regular-session"]
    assert (s.convened_source, s.sine_die_source) == ("unverified", "news")
    assert sessions["57th-legislature-1st-regular-session"].sine_die_source == "unverified"
    assert sessions["56th-legislature-1st-regular-session"].sine_die_source == "volume"


def test_a_sessions_recesses_load_in_order_and_inside_the_session(tmp_path):
    import pytest

    row = ("sessions:\n  - {slug: 8th-legislature-1st-regular-session, year: 1927, legislature: 8, session: 1st Regular Session,"
           " convened: 1927-01-10, sine_die: 1927-12-31, volumes: ['20975'], recesses: [{from: 1927-04-18, to: 1927-05-01},"
           " {from: 1927-03-13, to: 1927-03-18, note: as printed}]}\n")  # fmt: skip
    p = tmp_path / "s.yaml"
    p.write_text(row)
    s = sessions_data.load(p)["8th-legislature-1st-regular-session"]
    assert s.recesses == (
        (dt.date(1927, 3, 13), dt.date(1927, 3, 18), "as printed"),
        (dt.date(1927, 4, 18), dt.date(1927, 5, 1), None),
    )
    p.write_text(row.replace("to: 1927-05-01", "to: 1928-05-01"))
    with pytest.raises(ValueError, match="recess"):
        sessions_data.load(p)


def test_1959_regular_session_adjourned_march_21_as_both_journals_say():
    # Senate journal (Arizona Memory 45513) p. 643: "at 2:46 p.m., Saturday, March 21, 1959, the Senate ... adjourned
    # sine die"; House journal (38729) title page: "SESSION ADJOURNED SINE DIE — 2:43 P.M. MARCH 21, 1959". The volume
    # prints March 31, which the journals contradict.
    from azlex_tools.session_laws.signed_dates import governor_deadline

    s = sessions_data.load()["24th-legislature-1st-regular-session"]
    assert (s.sine_die, s.sine_die_source) == (dt.date(1959, 3, 21), "journal")
    assert s.general_effective_date == dt.date(1959, 6, 20)
    # the House journal supplement (p. 704): "On April 2, 1959, the Governor approved the following: HOUSE BILL NO. 311"
    # is the last day he could act, ten days after March 21, Sundays excepted
    assert s.sine_die is not None and governor_deadline(s.sine_die) == dt.date(1959, 4, 2)
    assert s.source_note and "MARCH 31, 1959" in s.source_note  # the volume's printed date kept in the note


def test_1945_regular_session_adjourned_march_10_as_both_journals_and_the_authentication_say():
    # House journal (38773) title page: "SESSION ADJOURNED SINE DIE—11:29 P. M. MARCH 10, 1945"; Senate (45356): "SESSION
    # ADJOURNED SINE DIE, SATURDAY, MARCH 10, 1945"; the volume's authentication: "adjourned sine die on the 10th day of
    # March, 1945" (its title page prints March 9)
    from azlex_tools.session_laws.signed_dates import uncertain_note

    s = sessions_data.load()["17th-legislature-1st-regular-session"]
    assert (s.sine_die, s.sine_die_source) == (dt.date(1945, 3, 10), "journal")
    assert s.general_effective_date == dt.date(1945, 6, 9)
    # Laws 1945, ch. 103, approved March 22, 1945: the tenth day after March 10, Sundays excepted, so no deadline note
    assert uncertain_note(dt.date(1945, 3, 22), None, s.sine_die) is None


def test_council_notes_are_whole():
    # Council's page, saved: "Forty-fourth Legislature - Fifth Special Session (HB#2003-- 06/30/2000 SB#1007---Ballot
    # Proposition 11/27/2000)"; the note had been cut after HB2003's date
    s = sessions_data.load()["44th-legislature-5th-special-session"]
    assert s.council_note == "(HB#2003-- 06/30/2000 SB#1007---Ballot Proposition 11/27/2000)"
    assert all(n.count("(") == n.count(")") for x in sessions_data.load().values() if (n := x.council_note))


def test_convened_dates_as_the_title_pages_and_journals_print_them():
    sessions = sessions_data.load()
    got = lambda slug: (sessions[slug].convened, sessions[slug].convened_source)
    # 1986: title page "Convened—January 13, 1986"; Senate journal "Monday, January 13, 1986, 12:00 Noon"
    assert got("37th-legislature-2nd-regular-session") == (dt.date(1986, 1, 13), "volume")
    # 1923: House journal "SESSION CONVENED—JANUARY EIGHTH", Senate "SESSION OPENED—JANUARY EIGHTH"
    assert got("6th-legislature-regular-session") == (dt.date(1923, 1, 8), "journal")
    # 1967 3rd special: title page "Convened November 27, 1967 at 10:00 A.M."; the Governor's proclamation was of the 17th
    assert got("28th-legislature-3rd-special-session") == (dt.date(1967, 11, 27), "journal")
    # the 2nd special session it followed adjourned on November 17
    assert sessions["28th-legislature-2nd-special-session"].last_day < sessions["28th-legislature-3rd-special-session"].convened


def test_a_session_not_adjourned_has_no_sine_die_and_no_general_effective_date():
    sessions = sessions_data.load()
    s = sessions["58th-legislature-1st-regular-session"]  # 2027: not yet held, or under way
    assert s.sine_die is None and not s.adjourned
    assert (s.general_effective_date, s.general_effective_date_source) == (None, "none")
    assert s.convened == dt.date(2027, 1, 11) and s.convened_source == "unverified"
    assert s.source_note and "no sine die" in s.source_note
    assert s.met == "from 2027-01-11, not adjourned"
    assert s.last_day > dt.date(2027, 7, 15)  # a day after the old placeholder (2027-06-30) is inside it
    # 2025's sine die is unverified too, but Council's date (09-26-2025) agrees with the 91st day: kept
    r = sessions["57th-legislature-1st-regular-session"]
    assert (r.general_effective_date, r.general_effective_date_source) == (dt.date(2025, 9, 26), "computed")
    assert r.met == "2025-01-13 to 2025-06-27"


def test_sessions_adjourned_after_midnight_keep_the_volumes_date_with_a_note():
    # the 1929 Senate journal, p. 510: "Friday, March 15, 1929, legislative day of Thursday, March 14, 1929"
    sessions = sessions_data.load()
    for slug, sine_die, general in (
        ("5th-legislature-regular-session", dt.date(1921, 3, 10), dt.date(1921, 6, 9)),
        ("7th-legislature-regular-session", dt.date(1925, 3, 14), dt.date(1925, 6, 13)),
        ("9th-legislature-1st-regular-session", dt.date(1929, 3, 14), dt.date(1929, 6, 13)),
    ):
        s = sessions[slug]
        assert (s.sine_die, s.general_effective_date, s.sine_die_source) == (sine_die, general, "volume")
        note = s.source_note or ""
        assert note.startswith("read from the volume") and "may be one day later" in note
        assert f"{general + dt.timedelta(days=1):%B} {(general + dt.timedelta(days=1)).day}" in note


def test_special_sessions_that_enacted_nothing_dated_from_their_journals():
    sessions = sessions_data.load()
    want = {
        # House journal 251934: "the Capitol on September 1, 1981 at 11:00 a.m." ... "At 11:54 a.m., Thursday, September 3"
        "35th-legislature-3rd-special-session": (dt.date(1981, 9, 1), dt.date(1981, 9, 3), "252969"),
        # House journal 251945: "CONVENED TUESDAY, DECEMBER 1, 1981 ... ADJOURNED SINE DIE WEDNESDAY, MAY 19, 1982"
        "35th-legislature-5th-special-session": (dt.date(1981, 12, 1), dt.date(1982, 5, 19), "252970"),
        # Senate journal 252095: "CONVENED MONDAY, FEBRUARY 17, 1992 ... ADJOURNED SINE DIE THURSDAY, MAY 7, 1992"
        "40th-legislature-6th-special-session": (dt.date(1992, 2, 17), dt.date(1992, 5, 7), "252983"),
    }
    for slug, (convened, sine_die, volume) in want.items():
        s = sessions[slug]
        assert (s.convened, s.sine_die, s.volumes) == (convened, sine_die, (volume,))
        assert (s.convened_source, s.sine_die_source) == ("journal", "journal")
        assert (s.source_note or "").startswith("no legislation enacted")
    assert sessions["40th-legislature-6th-special-session"].council_note == "No Legislation"


_ROW = (
    "sessions:\n  - {slug: 58th-legislature-1st-regular-session, year: 2027, legislature: 58, session: 1st Regular"
    " Session, convened: 2027-01-11%s, volumes: []}\n"
)


def test_an_open_session_is_open_ended_and_a_closed_one_still_checked(tmp_path):
    import pytest

    p = tmp_path / "s.yaml"
    # no sine die: loads, and a recess late in the year is inside it
    p.write_text(_ROW % ", recesses: [{from: 2027-07-01, to: 2027-07-20}]")
    s = sessions_data.load(p, today=dt.date(2027, 8, 1))["58th-legislature-1st-regular-session"]
    assert s.sine_die is None and s.recesses[0][1] == dt.date(2027, 7, 20)
    # a recess before it convened is still refused
    p.write_text(_ROW % ", recesses: [{from: 2026-12-01, to: 2026-12-20}]")
    with pytest.raises(ValueError, match="recess"):
        sessions_data.load(p, today=dt.date(2027, 8, 1))
    # an adjourned session that convened after its sine die is still refused
    p.write_text(_ROW % ", sine_die: 2027-01-05")
    with pytest.raises(ValueError, match="convened after sine die"):
        sessions_data.load(p, today=dt.date(2027, 8, 1))


def test_a_sine_die_not_yet_come_is_refused_unless_scheduled(tmp_path):
    import pytest

    p = tmp_path / "s.yaml"
    p.write_text(_ROW % ", sine_die: 2027-06-30")
    with pytest.raises(ValueError, match="has not come"):
        sessions_data.load(p, today=dt.date(2027, 3, 1))
    assert sessions_data.load(p, today=dt.date(2027, 7, 1))["58th-legislature-1st-regular-session"].adjourned
    # a set day to adjourn, marked so: kept, with no general effective date from it
    p.write_text(_ROW % ", sine_die: 2027-06-30, sine_die_source: scheduled")
    s = sessions_data.load(p, today=dt.date(2027, 3, 1))["58th-legislature-1st-regular-session"]
    assert s.sine_die == dt.date(2027, 6, 30) and s.general_effective_date is None


def test_no_session_in_the_yaml_has_a_sine_die_after_today_unless_scheduled():
    # the guard against a placeholder's return (2027's 2027-06-30 until 2026-12-12): checked on each load, so a build
    # in 2028 with a 2028 session's invented day fails, as this does
    import yaml

    today = dt.date.today()
    rows = yaml.safe_load(sessions_data.DEFAULT_PATH.read_text(encoding="utf-8"))["sessions"]
    late = [r["slug"] for r in rows if r.get("sine_die") and r["sine_die"] > today and r.get("sine_die_source") != "scheduled"]
    assert late == []
    sessions_data.load(today=today)
