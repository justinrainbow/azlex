"""A condition clause naming act sections by "§ N of this act" holds only those sections; the rest of the act keeps the
date it would have had without the clause. A condition on the whole act still holds the act. The units are the acts'
own words, cut to what the tests use."""

import datetime as dt

from azlex_tools.session_laws import acts


def _parse(texts: list[str], general: dt.date) -> tuple[acts.ActEffective, list[acts.Change]]:
    units = [acts.classify_unit(acts.Unit(number=t.split()[1].rstrip(".,"), kind="", text=t)) for t in texts]
    changes = [c for u in units for c in acts.parse_unit_changes(u)]
    return acts.parse_effective(units, general, None, changes), changes


def _dates(changes: list[acts.Change]) -> dict[str, tuple]:
    return {f"{c.act_section} {c.action} {c.section}": (c.eff_kind, c.eff_date) for c in changes if c.section}


def test_one_named_section_waits_and_the_act_keeps_its_stated_date():
    # Laws 1978, ch. 213 (the Title 43 recodification), secs. 3, 10, 14 and 15
    eff, changes = _parse(
        [
            "Sec. 3. Section 5-401, Arizona Revised Statutes, is amended to read:\n\n§ 5-401. Definitions\n\nText",
            "Sec. 10. Section 42-271, Arizona Revised Statutes, is amended to read:\n\n"
            "§ 42-271. Property subject to taxation; exceptions\n\nText",
            "Sec. 14. Effective date\n\nThe provisions of this act shall become effective from and after December 31, 1978.",
            "Sec. 15. Conditional enactment\n\nThe provisions of § 10 of this act shall not become effective unless the "
            "Constitution of Arizona is amended by vote of the people at the next general election or at the next special "
            "election called for such purpose to raise the total assessed valuation limitation for widows and veterans "
            "qualifying for property tax exemption and to authorize a property tax exemption for widowers.",
        ],
        dt.date(1978, 9, 3),
    )
    assert (eff.kind, eff.date) == ("stated", dt.date(1979, 1, 1))
    assert _dates(changes) == {"3 amend 5-401": (None, None), "10 amend 42-271": ("conditional", None)}


def test_three_named_sections_wait_beside_a_delayed_one():
    # Laws 1980, ch. 246, secs. 26-29, 34, 39 and 42
    eff, changes = _parse(
        [
            "Sec. 26. Section 23-1022, Arizona Revised Statutes, is amended to read:\n\n"
            "§ 23-1022. Compensation as exclusive remedy; exceptions\n\nText",
            "Sec. 27. Repeal\n\nSection 23-1022, Arizona Revised Statutes, as amended by section 26 of this act, is repealed.",
            "Sec. 28. Title 23, chapter 6, article 7, Arizona Revised Statutes, is amended by adding section 23-1022, to "
            "read:\n\n§ 23-1022. Compensation as exclusive remedy; exceptions\n\nText",
            "Sec. 29. Section 23-1024, Arizona Revised Statutes, is amended to read:\n\n"
            "§ 23-1024. Choice of remedy as waiver of alternate remedy\n\nText",
            "Sec. 34. Section 23-1061, Arizona Revised Statutes, is amended to read:\n\n"
            "§ 23-1061. Notice of accident; form of notice; claim for compensation\n\nText",
            "Sec. 39. Conditional enactment\n\nThe provisions of §§ 27, 28 and 29 of this act shall not be effective unless "
            "the legislature refers to and obtains approval by the people at the next regular general election, or at a "
            "special election called for that purpose, of a proposed amendment of article XVIII, § 8, Constitution of "
            "Arizona.",
            "Sec. 42. Delayed effective date\n\nSection 34 of this act shall become effective from and after December 31, 1980.",
        ],
        dt.date(1980, 7, 31),
    )
    assert (eff.kind, eff.date) == ("general", dt.date(1980, 7, 31))
    assert _dates(changes) == {
        "26 amend 23-1022": (None, None),
        "27 repeal 23-1022": ("conditional", None),
        "28 add 23-1022": ("conditional", None),
        "29 amend 23-1024": ("conditional", None),
        "34 amend 23-1061": ("stated", dt.date(1981, 1, 1)),
    }


def test_a_dated_if_and_only_if_condition_holds_its_section():
    # Laws 1980, ch. 240, secs. 2, 15 and 26
    eff, changes = _parse(
        [
            "Sec. 2. Section 9-467, Arizona Revised Statutes, is amended to read:\n\n"
            "§ 9-467. Building permits; distribution of copies\n\nText",
            "Sec. 15. Section 42-1321, Arizona Revised Statutes, as amended by Laws 1979, chapter 63, section 1 and chapter "
            "200, section 4, is amended to read:\n\n§ 42-1321. Exemptions\n\nText",
            "Sec. 26. Conditional enactment\n\nThe provisions of § 15 of this act shall become effective on July 1, 1982 if "
            "and only if the Constitution of Arizona is amended by vote of the people at the next regular general election, "
            "or at a special election called for that purpose, to remove the power of the corporation commission to "
            "regulate motor carriers.",
        ],
        dt.date(1980, 7, 31),
    )
    assert (eff.kind, eff.date) == ("general", dt.date(1980, 7, 31))
    assert _dates(changes) == {"2 amend 9-467": (None, None), "15 amend 42-1321": ("conditional", None)}


def test_a_condition_on_the_whole_act_still_holds_it():
    # Laws 1979, ch. 209 (the Title 16 recodification), sec. 25: preclearance under the Voting Rights Act
    eff, changes = _parse(
        [
            "Sec. 5. Section 16-101, Arizona Revised Statutes, is amended to read:\n\n"
            "§ 16-101. Qualifications of registrant\n\nText",
            "Sec. 25. Conditional enactment\n\nA. The provisions of this act shall become effective on January 1, next "
            "following successful compliance with the preclearance or declaratory judgment provisions of the Federal Voting "
            "Rights Act, 42 U.S.C. 1973c. B. Notwithstanding the provisions of subsection A, if any political subdivision is "
            "scheduled or required to hold any election during the period between January 1 and May 31 next following "
            "compliance with the preclearance or declaratory judgment provisions of the Federal Voting Rights Act, 42 U.S.C. "
            "1973c, then as to those political subdivisions the act shall not become effective until June 1, next following "
            "such period.",
        ],
        dt.date(1979, 7, 21),
    )
    assert (eff.kind, eff.date) == ("conditional", None)
    assert _dates(changes) == {"5 amend 16-101": (None, None)}


def test_a_statute_named_as_added_by_a_section_waits_alone():
    # Laws 1980, ch. 38, secs. 2 and 5: sec. 2 adds a chapter; the condition names one statute of it
    eff, changes = _parse(
        [
            "Sec. 2. Title 37, Arizona Revised Statutes, is amended by adding chapter 9, to read:\n\n"
            "CHAPTER 9. SOLAR ENERGY\n\n§ 37-901. Definitions\n\nText\n\n§ 37-909. Illumination\n\nText",
            "Sec. 5. Conditional enactment\n\nArizona Revised Statutes § 37-909, as added by § 2 of this act becomes "
            "effective only after a final judicial adjudication determines that this act is constitutional.",
        ],
        dt.date(1980, 7, 31),
    )
    assert (eff.kind, eff.date) == ("general", dt.date(1980, 7, 31))
    dates = _dates(changes)
    assert dates["2 add 37-909"] == ("conditional", None)
    assert dates["2 add 37-901"] == (None, None)


def test_sections_named_without_the_mark_keep_the_older_reading():
    # Laws 1980, 2nd s.s., ch. 8, sec. 101, cut down: A names the conditional sections as "sections N"; E's "§§" list
    # is dated as provided by law, not held by the condition
    _, changes = _parse(
        [
            "Sec. 1. Section 9-244, Arizona Revised Statutes, is amended to read:\n\n§ 9-244. Text\n\nText",
            "Sec. 20. Section 35-196.02, Arizona Revised Statutes, is amended to read:\n\n§ 35-196.02. Text\n\nText",
            "Sec. 101. Conditional enactment; effective date; retroactivity\n\nA. The provisions of sections 1, 2 and 3 of "
            "this act shall not become effective unless the provisions of S.C.R. 1001, thirty-fourth legislature, second "
            "special session, amending article IX, Constitution of Arizona, are approved by the people at a special "
            "election called for such purpose. E. The provisions of §§ 8, 20 and 21 of this act shall become effective as "
            "provided by law.",
        ],
        dt.date(1980, 7, 3),
    )
    dates = _dates(changes)
    assert dates["1 amend 9-244"] == ("conditional", None)
    assert dates["20 amend 35-196.02"] == (None, None)
