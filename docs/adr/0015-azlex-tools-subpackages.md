# ADR 0015: azlex_tools grouped into subpackages by source

- Status: accepted (the user's choice of layout, 2026-11-22)
- Date: 2026-11-22

## Context

`azlex_tools` had grown to 78 flat modules: the readers of each source (session laws, journals, azleg.gov's bill
status pages, the Secretary of State, the governor's papers, the financial reports), the OCR and text helpers, and
the index build. A reader looking for "where votes come from" had to know the module names already. Before the first
public release the package should show its own structure.

## Decision

Group the modules by the source or subject they read, and keep the build and the shared helpers at the top:

| package | holds |
|---|---|
| `azlex_tools/` (top) | `index`, `render`, `release`, `status`, and the helpers every part uses: `frontmatter`, `safepath`, `sessions_data`, `textkeys` |
| `ocr/` | page OCR and its corrections: `ocr`, `ocrfix`, `textclean`, `strikeout`, `underline`, `deletions`, `vlm`, `azmemory_ingest` (with their data files) |
| `session_laws/` | the acts and what reads them against each other: `acts`, `act_tables`, `bill_tables`, `chaptered_witness`, `legtext`, `affected_laws`, `delayed_repeals`, `tosa`, `prop105`, `reviewed`, `governor_signatures`, `journal_bills`, `summaries`, `sos_filings` |
| `journals/` | the House and Senate journals: `journal_votes`, `journal_tallies`, `journal_chapters`, `journal_committees`, `journal_members`, `journal_rosters`, `journal_sponsors`, `bill_histories`, `emergency`, `committee_minutes` |
| `bill_status/` | azleg.gov's bill status pages and bill texts: `bill_status_*`, `bill_texts` |
| `people/` | members, officials and persons: `rosters`, `member_roster`, `officials`, `persons`, `places`, `parties`, `azlibrary`, `committees`, `joint_committees` |
| `elections/` | canvasses, results and districts: `canvass_results`, `county_canvass`, `county_detail`, `council_elections`, `elections`, `maricopa_canvass`, `sos_candidates`, `sos_canvass`, `sos_results96`, `sos_results_export`, `unofficial_results`, `civicapi_results`, `districts` |
| `governor/` | the governor's messages, letters and vetoes: `governor_message`, `message_pdf`, `govlettr`, `vetoes` |
| `finance/` | the financial reports: `afr`, `appropriations`, `exec_budget`, `agency_reorgs` |

A module's command is `python -m azlex_tools.<package>.<module>`. The entry points in `pyproject.toml` name the new
paths. `azlex_mcp` (the server) is unchanged.

## Consequences

- The move was one commit (`e877a18b`) with `git mv`, so `git log --follow` keeps each module's history. An index
  rebuilt from it matched the one built just before, table by table (only the build's timestamp differed).
- Old dotted paths (`azlex_tools.journal_votes`) no longer import. The CHANGELOG and ADRs were rewritten to the new
  paths, so they read as the code is now, not as it was.
- A new module goes in the package of the source it reads; one that reads several goes with the data it writes. A
  helper shared by several packages goes at the top.
