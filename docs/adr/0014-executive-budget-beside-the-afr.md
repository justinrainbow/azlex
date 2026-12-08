# ADR 0014: The Executive Budget's agency tables beside the AFR: the Governor's recommendation, and actuals for the AFR's missing years

- Status: accepted (decided 2026-11-08: fill the AFR's missing years from OSPB's actuals; a separate tool)
- Date: 2026-11-08

## Context

ADR 0013 made GAO's Annual Financial Report (AFR) the money data. Its Wayback captures leave four fiscal years out:
FY2020, FY2022 and FY2024, whose captures are cut at 1 MiB, and FY2025, which has none.

The Governor's Office of Strategic Planning and Budgeting (OSPB) publishes an Executive Budget each January. Its
agency detail book gives every agency's appropriated funds in tables, in thousands of dollars:
- by program;
- by expenditure object (personal services, travel, transfers out);
- by appropriated fund (General Fund, each other fund);
- by special line item.

Each table has four columns:
- the actual spending of two years before the book's fiscal year (the FY 2026 book prints FY 2024 Actual);
- the current appropriation or expenditure plan;
- the Governor's change;
- the recommended budget.

OSPB's site is behind Cloudflare; its Wayback captures were approved on 2026-11-08 (ADR 0004). They hold
the agency detail books for FY2002-FY2027. The FY 2022 book's capture is cut short; a second copy on the new site
("FY 2022 State Agency Details") is captured whole.

The reader `azlex_tools.finance.exec_budget` writes `ars/finance/exec-fy<YYYY>.md`. Its check is the book's own: an agency's
appropriated-fund totals agree across its tables. The FY2017-FY2027 books all read, each with 0 to 4 totals
differing. The AFR's four missing years are each the actual column of a book read:
- FY2020 in the FY 2022 book (the whole new-site copy);
- FY2022 in the FY 2024 book;
- FY2024 in the FY 2026 book;
- FY2025 in the FY 2027 book.

The FY2002-FY2016 layouts are not yet read cleanly.

Measured on 2026-11-08: the FY 2025 book's "FY 2023 Actual" General Fund amount for an agency was set beside the
AFR's FY2023 General Fund expended for the same agency. 48 agencies were matched by name. 16 agree within $1,000.
Most others differ by under 5%; the Department of Education, for example, by 0.01%. Five are off by much more:
Commerce Authority, Arizona State University, Board of Regents, Department of Administration, and the Board of
Education (whose name matched the Department of Education's AFR lines).

OSPB's actual is an agency's spending in the fiscal year from its appropriated funds, at agency, program and fund
level. The AFR's expended is per appropriation line and budget year, with carried-forward authority and
adjustments. They are not the same figure.

## Decision

1. **The Executive Budget is a second, separate money source**, not merged into the AFR's lines:
   - an `executive_budget` table: book year, agency, table, row name, each column as printed (label and value, in
     thousands), page, source;
   - a tool, or `get_appropriations` gaining `executive=True`, that returns an agency's rows for a fiscal year:
     the recommendation, the appropriation and the actual, each labelled with its book.

2. **The AFR's missing years are answered from OSPB's actuals, labelled as such.** For FY2020, FY2022, FY2024 and
   FY2025, `coverage` and the caveats say that the year's spending is OSPB's agency-level actual (from the books two
   years on), not the AFR's appropriation lines, and in thousands.

   An AFR year and an OSPB actual are never added together. Neither is ever presented as the other.

3. **The recommendation is shown beside what was enacted and spent.** For each agency and fiscal year, three things
   are kept side by side, each with its own source; none is computed from another:
   - the Governor's recommendation (that year's book);
   - the enacted appropriation (the act, through the AFR's general appropriations, or the next book's
     "Appropriation" column);
   - what was spent (the AFR, or OSPB's actual).

4. Agencies are matched across books and to the AFR by name with a reviewed alias list, not by fuzzy match alone:
   the Board of Education is not the Department of Education.

## Consequences

- Someone tracking legislation can see, for an agency in any fiscal year from FY2002 to FY2027:
  - what the Governor asked for;
  - what was appropriated;
  - what was spent, from FY2020 on even where the AFR is missing.
- The figures are in thousands and per agency, program and fund, coarser than the AFR's lines; the caveats say so.
- The older books' layouts (FY2002-FY2017) need more reader work before their recommendations are loaded; each year
  is loaded only once its totals check.
- New tables and a tool mean a full build and a release note. The data uses the same CC0 terms as the rest.

## Decided (2026-11-08)

- The AFR's missing years (FY2020, FY2022, FY2024, FY2025) are answered with OSPB's actuals, labelled as OSPB's;
  actuals are preferred to recommendations anyway.
- A separate tool, `get_executive_budget(agency=, fiscal_year=, table=, kind=)`, since its rows (agency, program,
  fund; thousands; no act links) are not the AFR's lines. `get_appropriations` names it in its caveat for a missing
  year; `coverage` lists both sources.
