# ADR 0002: Deliver in three phases, with an early release in the first week

- Status: accepted
- Date: 2026-10-17

## Context

Processing the sources is slow: the current compilation crawl takes about
five weeks at the crawl delay we honour, and re-OCR of 139,000 scanned pages
takes more than a day across two machines. Waiting for everything before
shipping anything would delay feedback by months. The legislature's next
regular session convenes in January 2027.

## Decision

Phase one (first week): the current ARS compilation as far as it has
crawled, the 1997 to 2004 and 2025 Wayback snapshots, every session law as
acts, a section-to-act index for the 1997 to 2025 acts with effective dates,
and a local MCP server with tools to get a section as of a date, trace a
section's history with the acts behind each change, get an act, search text
and diff two versions, plus an agent skill. Honest coverage statements are
part of the deliverable.

Phase two: bills (all introduced bills, not only those enacted), bill
versions and amendments, committee and floor votes, sponsors, agendas and
minutes, fact sheets and fiscal notes, governor actions and veto letters,
hearing video links, and legislators as first-class entities with party,
district and voting record. Derived features such as matching a bill against
earlier sessions ("tried before").

Phase three: daily monitoring of the live session, ready before January
2027, extensible to shorter intervals and tracking lists later.

Explicit non-goals for phase one: bills, votes, legislators, monitoring,
hosting, semantic search, attribution before 1997, transcription of hearing
video.

## Consequences

- The first release ships with partial compilation coverage and says so in
  its coverage table and skill.
- Later phases add tables and tools without changing the phase-one data
  model: bills and votes attach to acts, legislators attach to votes.
- Scope creep is checked against this list; new ideas go to the phase they
  belong to.

## Update, 2026-11-01

The maintainer approved starting three phase-two pieces from the chamber journals already fetched: floor votes
(roll calls, Senate 2007-2025 and House 2014-2025), sponsors from the Senate journal's index of senators, and the
House Speaker's lasting committee changes as dated seats. They add tables and leave the phase-one model as it is.

## Update, 2026-11-05

The maintainer added the state's financial reports from the ADOA General Accounting Office (GAO) to phase three as
candidate sources.

- **The Annual Financial Report (AFR) is the money source.** It is required by December 1 each year under A.R.S.
  § 35-131(E), on the state's legal budgetary basis. Its appropriation-to-actual statements give one row per
  appropriation for every fund type: agency, budget fiscal year, appropriation code, amounts carried in, newly
  appropriated, adjusted, spent, lapsed and carried forward.
- **The checked lines match the session laws to the dollar.** For FY2023, the Legislature's and Housing's lines match
  the general appropriations act (Laws 2022, ch. 313, §§ 49 and 55). A capital outlay line matches the capital outlay
  act (Laws 2022, ch. 309, § 2). The join is from each appropriating act to its own column. Supplementals and most
  agencies are not yet tested.
- **The Annual Comprehensive Financial Report (ACFR) is context only.** It is on a GAAP basis and published later;
  FY2024's came on 2026-04-23, and the ACFR reconciles to the AFR under § 35-131(G). Its budget schedule folds
  carried-forward authority into its "original budget", so it doesn't tie to the acts. Its officials lists,
  tax-rate history and citations are cross-checks.
- **Timing:** the FY2026 AFR is due 2026-12-01, before the 2027 session, so a check each December would catch it.
- **Pending decisions:**
  - Money as a data type needs its own ADR before any table is built.
  - gao.az.gov is behind a Cloudflare challenge. Its Wayback captures (AFRs FY2002-FY2024, the FY2024 one truncated;
    ACFRs FY1999-FY2023) await approval as a source.
  - The OpenGov transparency portal (OpenBooks), with transaction downloads for FY2016-FY2025, is parked as a
    separate question: it cannot be joined to acts.

The research notes are kept with the local data, not in this repository: `data/research/acfr/README.md` for the
FY2024 ACFR, and `data/research/acfr/gao-survey.md` for the survey and the checks. The FY2025 AFR is referenced
there, not fetched: <https://gao.az.gov/sites/default/files/2025-12/AFR25%20COMBINED%20with%20Transmittal%20Letter.pdf>.
