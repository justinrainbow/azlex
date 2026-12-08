"""Agencies split off, merged or renamed: a reviewed list (decided 2026-11-09), so that a year whose
figures jump because the agency itself changed says so. Each entry names the agency keys it touches
(``appropriations.agency_key``), the fiscal year the change shows in, and its evidence: the act that made it, checked
in the index's text, or (where no act is found) what the books print.

Nothing here alters a figure; the tools attach the entry to the rows of those agency-years.
"""

from __future__ import annotations

REORGS: list[dict] = [
    {
        "kind": "split",
        "keys": {"DEA": "from", "CHA": "to"},
        "fiscal_years": [2015],
        "effective": "2014-05-29",
        "act": "Laws 2014, 2nd Special Session, ch. 1",
        "note": "The Department of Child Safety was established from the Department of Economic Security's child "
        'protective services (Title 8 renamed "Child Safety"); from FY2015 those appropriations are Child '
        "Safety's, not DES's.",
    },
    {
        "kind": "merged",
        "keys": {"AEA": "from", "HSA": "to"},
        "fiscal_years": [2018],
        "effective": "2017-12-31",
        "act": "Laws 2017, ch. 313",
        "note": "The Radiation Regulatory Agency's duties, staff and monies were transferred to the Department of "
        "Health Services; FY2018 is the agency's last, partial year.",
    },
    {
        "kind": "renamed",
        "keys": {"DCA": "same"},
        "fiscal_years": [2020, 2021, 2022, 2023],
        "effective": None,
        "act": None,
        "note": 'The FY2022 and FY2023 Executive Budget books print the Department of Corrections as "Department of '
        'Corrections, Rehabilitation and Reentry"; no act renaming it was found. The same agency throughout.',
    },
]


def for_agency_year(key: str | None, fiscal_year: int | None) -> list[dict]:
    """The reorganisations an agency-year shows, each with the agency's part in it ("from", "to", "same")."""
    if not key or fiscal_year is None:
        return []
    return [
        {k: v for k, v in r.items() if k != "keys"} | {"role": r["keys"][key]}
        for r in REORGS
        if key in r["keys"] and int(fiscal_year) in r["fiscal_years"]
    ]
