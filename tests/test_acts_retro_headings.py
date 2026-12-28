"""A whole-act retroactivity sentence is read under every heading its unit opens with, not "Retroactivity" alone
(1984 ch. 339 sec. 14 "Retroactive effect", 1995 ch. 189 sec. 8 "Retroactive effective date", 1994 ch. 256 sec. 8
"Retroactive application", 1985 ch. 334 sec. 18 the OCR's "Retroactivit")."""

import datetime as dt

import pytest

from azlex_tools.session_laws import acts


@pytest.mark.parametrize(
    "heading", ["Retroactivity", "Retroactive effect", "Retroactive effective date", "Retroactive application", "Retroactivit"]
)
def test_this_act_is_effective_retroactively_under_any_retroactivity_heading(heading):
    unit = acts.Unit(
        number="14",
        kind="retroactivity",
        heading=heading,
        text=f"Sec. 14. {heading}\n\nThis act is effective retroactively to July 1, 1984.\n\nApproved by the Governor, May 2, 1984.",
    )
    change = acts.Change("1", "amend", section="42-1")
    eff = acts.parse_effective([unit], dt.date(1984, 8, 3), dt.date(1984, 5, 2), [change])
    assert (eff.kind, eff.date, eff.applies_from) == ("general", dt.date(1984, 8, 3), dt.date(1984, 7, 1))
