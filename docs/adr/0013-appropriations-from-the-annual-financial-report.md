# ADR 0013: Appropriations and their spending, from GAO's Annual Financial Report, linked to the acts that made them

- Status: accepted (decided 2026-11-08: files in `ars/finance/`; every line shown, each with its link where it has one)
- Date: 2026-11-08

## Context

Phase three adds money (ADR 0002, update of 2026-11-05). A reader of the index (someone who tracks legislation, first of all) wants what the
Legislature appropriated, what an agency then spent, what lapsed and what carried over, beside the acts that made
the appropriations.

The state publishes two financial reports each year (A.R.S. § 35-131, explained in GAO's SAAM 1015):
- The **ACFR** (CAFR before FY2021) is on GAAP, audited, and published 10-22 months after the year. Its "original
  budget" includes carried-forward authority, so it does not tie to the acts.
- The **AFR**, the Annual Financial Report, is on Arizona's Legal Budgetary Basis and due by December 1. Its
  Statements of Expenditures - Appropriation (Budget) to Actual give one row per appropriation, keyed by agency
  code (`AGY`), budget fiscal year (`BFY`) and appropriation code (`APCAT`), with the appropriation's name. Its
  columns are: July 1 continuing authority (carry-in), general appropriations, capital outlay appropriations,
  supplementals, reversions and adjustments, net appropriations, expenditures, lapsed authority, and June 30
  continuing authority (carry-out). The statements cover the General Fund, Capital Outlay and Other Funds.

A survey on 2026-11-05 found the FY2023 AFR's general appropriations equal to the general appropriations act on
every line checked: Laws 2022, ch. 313 §§ 49 and 55 (the House, Legislative Council, JLBC, the Ombudsman and two
Housing lines). Its capital outlay column matched ch. 309 § 2. Supplementals, large agencies' line items and
non-General Fund appropriations were not tested.

Sources (ADR 0004, decided 2026-11-08):
- GAO's Wayback captures: AFR FY2002-FY2024 and ACFR FY1999-FY2023, fetched by `scripts/spiders/gao_wayback.py`
  into `data/research/gao/`.
- The FY2025 AFR is not captured, and FY2024's capture is cut at 1 MiB. Each is added only if a human reviewer downloads
  it.
- OpenGov's portal is a later, separate decision.
- Licence: the same CC0 terms as the rest of the data.

## Decision

1. **The AFR's appropriation lines are the money data. The ACFR is reference only:** fetched and kept, not
   parsed into tables.

2. **Files first (ADR 0005).** Each fiscal year's AFR is read into `ars/finance/afr-fy<YYYY>.md`. That is one table
   of its appropriation lines, each with the statement, the AFR's own codes and names, the columns as printed,
   and the page. The front matter gives the source URL, the Wayback capture and the sha256. The reader
   (`azlex_tools.finance.afr`) keeps the figures exactly as printed, and its checks are the report's own:
   - each line's net appropriation is general plus capital plus supplementals;
   - available authority, less expenditures, less lapsed, is the carry-out;
   - each statement's agency subtotals add up.

   A line whose figures fail those checks is kept and marked, never adjusted.

3. **Index tables** (`azlex_tools.index`, a part refreshable on its own like elections):
   - `appropriations`: one row per AFR line.
     - Keys: fiscal year, statement (general fund, capital outlay or other funds), agency code and name, budget
       fiscal year, appropriation code and name.
     - Figures: carry-in, general, capital, supplemental/adjustments, net, expended, lapsed, carry-out.
     - Provenance: checked, page and source.
   - `appropriation_acts`: an appropriation line linked to the act and section that made it. The link holds only
     where the act section names the agency and prints the line's amount for that fiscal year:
     - the general appropriations act for general appropriations;
     - the capital outlay act for capital;
     - a later session's amendment for a supplemental.

     Each link records how it was made ("amount and agency in the section") and how confident it is. A line with
     no such section stays unlinked rather than guessed. This rules out joining by name alone.

4. **Tools** (`azlex_mcp`, the usual result/coverage/caveats envelope):
   - `get_appropriations(agency=, fiscal_year=, act=, code=)`: lines with their figures and linked acts.
   - `get_act` gains each appropriation the act made, with what was spent and what lapsed.
   - `coverage` gains the fiscal years read.
   - Caveats say that the AFR is budgetary basis, not GAAP, that non-appropriated funds are outside it, and which
     years are missing or truncated.

5. **First slice:** FY2023's General Fund and Capital Outlay statements, then their links to Laws 2022 ch. 313
   and ch. 309. These are the lines already checked by hand. Then Other Funds, the other years, and the
   supplementals, each measured: lines read, lines that check, lines linked.

## Consequences

- An appropriation can be followed from the act's section to the dollars spent and lapsed. That is the question
  the ACFR cannot answer.
- The AFR's line items are coarser in places than the act (a lump sum against several act lines), or finer (one act
  line split across codes). Those lines stay unlinked or link one to many, said so in the link's basis. The
  first slice measures how often this happens before the linking rule is widened.
- Older AFRs (FY2002-FY2010) may lay out differently. Each year's reader checks catch a year read wrong; a year
  that does not check is left out and listed in coverage, not loaded.
- New tables and a tool mean a full build and a release note. The money data goes out under the same CC0 terms.

## Decided (2026-11-08)

- The files live in `ars/finance/`.
- Every AFR line is shown, each with its link to an act where one is made; an unlinked line is shown as such.
