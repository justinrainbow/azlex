"""A conditional enactment whose subject names statutes leaves the act its date and makes only those rows wait, also
behind a "Because ..." reason (1997 ch. 221 sec. 244, 1997 ch. 219 sec. 61) and where the scan read a closing "1" as
"]" (2019 ch. 234 sec. 9). The acts' own words, cut."""

import datetime as dt

import pytest

from azlex_tools.session_laws import acts

GENERAL = dt.date(1997, 7, 21)
SIGNED = dt.date(1997, 4, 28)


def _read(text: str, sections: list[str]) -> tuple[acts.ActEffective, list[acts.Change]]:
    unit = acts.Unit(
        number="244", kind="conditional", heading="Conditional enactment", text=f"Sec. 244. Conditional enactment\n\n{text}"
    )
    changes = [acts.Change(str(i), "amend", section=s) for i, s in enumerate(sections, 1)]
    return acts.parse_effective([unit], GENERAL, SIGNED, changes), changes


@pytest.mark.parametrize(
    "text, waiting",
    [
        (
            "Because certain sections of this act amend sections of the Arizona Revised Statutes as amended or added by"
            " Senate Bill 1009 (title 28 rewrite; conforming legislation), sections 28-4491 and 28-8244, Arizona Revised"
            " Statutes, as amended by this act, are effective from and after September 30, 1997 only if Senate Bill 1009,"
            " forty-third legislature, first regular session, relating to transportation, is enacted into law.",
            {"28-4491", "28-8244"},
        ),
        (
            "Because this act amends section 28-3153, as amended by Senate Bill 1009 (title 28 rewrite; conforming"
            " legislation), section 28-3153, Arizona Revised Statutes, as amended by this act, does not become effective"
            " unless Senate Bill 1009, forty-third legislature, first regular session, relating to transportation, is"
            " enacted into law.",
            {"28-3153"},
        ),
        (
            "Section 28-699], Arizona Revised Statutes, as amended by this act, becomes effective on the date prescribed by"
            " Laws 2018, chapter 298, section 12 but only on the occurrence of the condition prescribed by Laws 2018,"
            " chapter 298, section 12.",
            {"28-6991"},
        ),
    ],
)
def test_a_condition_on_named_statutes_makes_only_their_rows_wait(text, waiting):
    eff, changes = _read(text, ["28-4491", "28-8244", "28-3153", "28-6991", "6-135"])
    assert eff.kind != "conditional"
    assert {c.section for c in changes if c.eff_kind == "conditional"} == waiting


def test_a_whole_act_condition_behind_a_reason_still_makes_the_act_wait():
    # 1997 ch. 87 sec. 31: the subject after the reason is "this act"
    eff, changes = _read(
        "Because certain sections of this act amend sections of the Arizona Revised Statutes as amended or added by"
        " Senate Bill 1009 (title 28 rewrite; conforming legislation), this act is effective from and after December 31,"
        " 1997 only if Senate Bill 1009, forty-third legislature, first regular session, relating to transportation, is"
        " enacted into law.",
        ["28-4491", "6-135"],
    )
    assert eff.kind == "conditional"
