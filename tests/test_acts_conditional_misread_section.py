"""A conditional enactment naming one of the act's statutes holds that statute's change alone, not the whole act, where
the scan misreads the clause: a statute number with a digit too many ("35-4650" for the 35-460 the act amends, Laws 1986,
ch. 415 sec. 30), or OCR debris holding an underscore before the reason the clause gives ("_ .Because ...", Laws 1997,
ch. 125 sec. 7). The clauses are the acts' own words, as the index holds them."""

import datetime as dt

from azlex_tools.session_laws import acts


def _parse(
    clause_unit: tuple[str, str], changes: list[tuple[str, str, str]], general: dt.date
) -> tuple[acts.ActEffective, list[acts.Change]]:
    units = [
        acts.Unit(number=n, kind="", text=f"Sec. {n}. Section {s}, Arizona Revised Statutes, is {a}ed to read:")
        for n, a, s in changes
    ]
    units.append(acts.Unit(number=clause_unit[0], kind="conditional", text=clause_unit[1]))
    rows = [acts.Change(n, a, section=s) for n, a, s in changes]
    eff = acts.parse_effective([u if u.kind else acts.classify_unit(u) for u in units], general, None, rows)
    return eff, rows


def test_1986_ch_415_a_misread_statute_number_holds_its_change_alone():
    clause = (
        "Sec. 30. Conditional enactment\n\nSection 35-4650, Arizona Revised Statutes, as amended by this act, becomes"
        " effective from and after December 31, 1986 if federal legislation regulating the exemption fran federal income"
        " tax of interest paid on state or political subdivision bonds is not enacted as of January 1, 1987."
    )
    eff, (thirteen, sixteen) = _parse(
        ("30", clause), [("13", "amend", "35-460"), ("16", "repeal", "38-781.11")], dt.date(1986, 8, 13)
    )
    assert (eff.kind, eff.date) == ("general", dt.date(1986, 8, 13))
    assert thirteen.eff_kind == "conditional"
    assert sixteen.eff_kind is None  # the act's general date


def test_1997_ch_125_a_reason_after_ocr_debris_still_names_the_sections():
    clause = (
        "Sec. 7. Conditional enactment\n\n_ .Because this act amends sections of the Arizona Revised Statutes as amended"
        " by Senate Bill 1009 (title 28 rewrite; conforming legislation), sections 28-4079 and 28-4148, Arizona Revised"
        " Statutes, as amended by this act, are effective from and after September 30, 1997 only if Senate Bill 1009,"
        " forty-third legislature, first regular session, relating to transportation, is enacted into law."
    )
    eff, (one, five, six) = _parse(
        ("7", clause), [("1", "amend", "20-259.01"), ("5", "amend", "28-4079"), ("6", "amend", "28-4148")], dt.date(1997, 7, 21)
    )
    assert (eff.kind, eff.date) == ("general", dt.date(1997, 7, 21))
    assert one.eff_kind is None
    assert (five.eff_kind, six.eff_kind) == ("conditional", "conditional")


def test_a_number_two_changes_could_be_misread_from_is_left_alone():
    # "35-4650" could be 35-460 or 35-465: no guess, the clause stays the act's as before
    assert (
        acts._misread_change(
            "35-4650", [acts.Change("1", "amend", section="35-460"), acts.Change("2", "amend", section="35-465")]
        )
        is None
    )


def test_a_dropped_character_must_be_a_digit():
    # "35-46.0" less its point is 35-460, but a point is no digit the scan added
    assert acts._misread_change("35-46.0", [acts.Change("1", "amend", section="35-460")]) is None


def test_no_misread_is_read_where_the_clause_names_one_of_the_acts_changes():
    # 13-3822 less a digit is 13-822, a real statute beside it: where the clause names a change of the act (35-460),
    # the other number it names is no misread, and 13-822's change keeps the act's date
    clause = (
        "Sec. 30. Conditional enactment\n\nSections 35-460 and 13-3822, Arizona Revised Statutes, as amended by this act,"
        " become effective from and after December 31, 1986 if federal legislation regulating the exemption from federal"
        " income tax of interest paid on state or political subdivision bonds is not enacted as of January 1, 1987."
    )
    eff, (thirteen, two) = _parse(("30", clause), [("13", "amend", "35-460"), ("2", "amend", "13-822")], dt.date(1986, 8, 13))
    assert eff.kind == "general"
    assert thirteen.eff_kind == "conditional"
    assert two.eff_kind is None


def test_1997_ch_125_the_clause_is_quoted_through_its_sentence_end():
    # a blind read found the quote cut at 300 characters, mid-word: "... only if Senate Bill 1009, for"
    clause = (
        "Sec. 7. Conditional enactment\n\n_ .Because this act amends sections of the Arizona Revised Statutes as amended"
        " by Senate Bill 1009 (title 28 rewrite; conforming legislation), sections 28-4079 and 28-4148, Arizona Revised"
        " Statutes, as amended by this act, are effective from and after September 30, 1997 only if Senate Bill 1009,"
        " forty-third legislature, first regular session, relating to transportation, is enacted into law."
    )
    _, rows = _parse(
        ("7", clause), [("5", "amend", "28-4079"), ("6", "amend", "28-4148"), ("2", "amend", "20-1631")], dt.date(1997, 7, 21)
    )
    held = [r for r in rows if r.eff_kind == "conditional"]
    assert [r.section for r in held] == ["28-4079", "28-4148"]
    for r in held:
        assert r.eff_clause is not None
        assert r.eff_clause.endswith("relating to transportation, is enacted into law.")
        assert r.eff_clause.startswith("_ .Because this act amends")
