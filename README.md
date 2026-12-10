# azlex

<!-- mcp-name: ai.azlex/azlex -->

**Arizona statutes, and the laws that changed them.** azlex is an MCP server
and agent skill over an archive of the Arizona Revised Statutes (A.R.S.) as
compiled in different years. Each statute version is joined to the session
laws, bills, ballot measures and governor's actions behind it. Ask
what a section said in 2003, which act changed it since, whether the governor
vetoed a bill, and what the voters did, and get answers that cite their
evidence and say what they don't know.

## Quick start

You need [uv](https://docs.astral.sh/uv/). Download the index (about 1.9 GB)
once, then add the server to your client.

```bash
uvx azlex-mcp fetch-data                   # downloads and checks the latest data release
claude mcp add azlex -- uvx azlex-mcp      # Claude Code
```

Or, in place of the `claude mcp add` line, install the Claude Code plugin, which
bundles the server and the `azlex-statutes` skill (run `fetch-data` first either way):

```
/plugin marketplace add justinrainbow/azlex
/plugin install azlex@azlex
```

For Claude Desktop and other clients, add this to the MCP configuration
(for Claude Desktop that is `claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "azlex": { "command": "uvx", "args": ["azlex-mcp"] }
  }
}
```

The server looks for the index at `--db`, then `$AZLEX_DB`, then
`dist/azlex.sqlite` in a checkout that built it, then the copy `fetch-data`
saved (`$AZLEX_DATA_DIR`, or your per-user data folder).

## Try this first

- "What did A.R.S. 13-3601 say in 2003, and what has changed since?"
- "Which acts amended 42-3251.01, and what bills were they?"
- "Show me Laws 2023, chapter 130: what does it change, and when did it take effect?"
- "Did the governor veto HB2162 in 2017? What did the veto letter say?"
- "How did Proposition 207 do in 2020, and what statutes did it add?"
- "Who represented legislative district 13 in 2011?"

## Tools

| Tool | What it answers |
|---|---|
| `get_section` | A section's text as of a year or date, from the newest snapshot at or before it |
| `get_section_history` | Every snapshot of a section and every act that amended, added, repealed or renumbered it |
| `get_title` | A title's chapters, articles and sections, with their names, as one compilation holds them |
| `diff_section` | A diff of a section between two snapshot years |
| `get_citations` | Every act and section that refers to a section, marking the acts that change it |
| `get_act` | One session law by year and chapter or bill: title, dates, the sections it changes, its text |
| `search` | Full-text search over section text, acts (1997 on) and governor's messages |
| `get_election_results` | Candidates' votes in every race, by county, from the official statewide canvasses (generals from 1974, primaries from 1992) |
| `get_candidate_filings` | Who filed to run, wrote in or withdrew, by race, from the Secretary of State's candidate lists (1998–2026, none for 2016) |
| `get_district` | A legislative or congressional district of the 2022–2030 map (the redistricting commission's figures, its counties, its members), or of the earlier maps drawn in 2011 and 2002 (outlines, counties, members; no commission figures); or the districts holding a city or town |
| `get_voter_protected` | The statutes the voters protected (Legislative Council's Proposition 105 table), each with its measure and the later acts that changed it |
| `get_appropriations` | What was appropriated and spent, from GAO's Annual Financial Report (FY2002–2025), linked to the acts that made it |
| `get_amendments` | The amendments adopted or proposed in committee or on the floor (1997 on, as azleg.gov posted them), strike-everything amendments marked, by bill, session, section or status |
| `get_bill_summaries` | The legislative staff's fact sheets of a bill at each stage (1997–2006, as azleg.gov posted them) |
| `get_fiscal_notes` | The Joint Legislative Budget Committee's fiscal notes on bills (1997 on, as azleg.gov posted them) |
| `get_executive_budget` | The Governor's budget requests by agency, program and fund, beside what was appropriated and spent (OSPB's books, FY2008–2027) |
| `get_bills` | Every bill, resolution and memorial of a session, one row each: title, prime sponsor, outcome (enacted, filed, vetoed); opt-in, the 1969-1996 bill files' facts |
| `get_bill_file` | One measure's bill file of 1969-1996 (Arizona Memory): title, sponsors, outcome, chapter and its history of events, each fact with its confidence |
| `get_bill_versions` | Bills' versions (introduced, engrossed) as azleg.gov posted them, and the bills that proposed changing a section |
| `get_ballot_measures` | Ballot propositions with their votes and the statutes they enacted |
| `get_pamphlet` | The Secretary of State's initiative and referendum publicity pamphlets (1912-2024; Spanish 1980 on): a measure's titles, parts and their pages, arguments counted, and the sections its printed text changes, with the measure's text (the law put to the voters); the analysis and arguments are facts only, the scans being in copyright |
| `get_opinions` | The Attorney General's opinions (azag.gov, 1998 on; the Arizona Memory Project's scans, dated from 1894) by number, cited section, years or words |
| `get_scheduled_repeals` | Sections set to be repealed, by date: Legislative Council's delayed repeals and the repeals the compiled text prints under a heading |
| `get_vetoes` | The governor's veto letters (1939 on) and vetoed bills |
| `get_governor_message` | The governor's State of the State and special-session messages (1912 on) |
| `get_legislature` | The members, officers and statewide officials of a session |
| `get_committees` | Standing committees and their members for a session |
| `get_floor_votes` | Floor roll calls on a bill, or a member's votes (journals: Senate 2007 on, House 2009 and 2014 on, and the Arizona Memory journals 1947–1996 and 2003–2013; azleg.gov's bill status pages 1997–2002, some counts only) |
| `get_committee_votes` | Committee roll calls on a bill, from the committees' minutes and azleg.gov's bill status pages (1997 on), with each member's vote for 1997-2003 (counts only after) |
| `get_sponsors` | A bill's sponsors in both chambers, or a member's bills (1997 on; opt-in, the 1969-1996 bill files') |
| `find_person` | Every session a legislator or official appears in |
| `get_person` | One legislator's career across legislatures, with how each term was linked |
| `get_officeholders` | Everyone who held a statewide office, in order |
| `coverage` | What the index holds, by year, title and session (also the `azlex://coverage` resource) |

Every result is `{result, coverage, caveats}`.

## Coverage and caveats

Figures from the data release v2026.12.10; each release's `MANIFEST.json` and the `coverage` tool give the current
ones.

- **Session laws:** 23,078 acts and 2,778 resolutions and ballot measures in 238 sessions, 1912 to 2026, read by OCR from the
  printed volumes (2025 and 2026 from azleg.gov's chaptered laws until their volumes are scanned), with
  115,671 statute changes parsed from them, 99% read with high confidence and the rest marked low. Of the
  changes a later snapshot can check, 49,127 were checked and 20 corrected.
- **Statute text:** yearly snapshots from 1997, from azleg.gov and the Wayback Machine. Near-complete
  years: 1999-2003, 2024 and 2026 (the live site, 25,151 of its 25,158 listed sections). Every other year holds only the sections the Wayback
  Machine happened to capture (from about 160 to 9,800 a year), so a section missing from a snapshot was
  *not captured*, which doesn't mean it didn't exist; what changed it is still known from the session laws.
- **Legislature:** members of 123 sessions' rosters (1975's from the journals, the Session Laws printing none; 1974's lists districts 1-23
  only); floor roll calls 1947-2025 (1947-1996, a journal kept where under 15 percent of its roll calls fail
  its checks, and 2003-2013's in part from the Arizona Memory Project's journals; before
  1997 checked only against the journal's own counts); committee
  votes 1997-2026 from the committees' minutes (the Senate's every year; the House's 1997-2016 with gaps, 2019-2020
  and 2023-2026), counts only except each member's vote from azleg.gov's bill status pages, 1997-2003; bill versions, amendments and sponsors from 1997.
- **Elections:** official canvasses 1974-2026, the 2026 general from the Secretary of State's signed canvass
  (99.7% of candidate rows sum to their printed totals), candidate
  filings, ballot measures, and the district maps drawn in 2002, 2011 and 2022.
- **Budget:** appropriation lines FY2002-2025 and twenty Executive Budget books.
- **Caveats:** a result says when its answer is uncertain. For example,
  `snapshot_gap` means the text as of the date you asked for isn't known,
  `repealed` names the act that repealed a section, and `ocr_text` flags
  wording that came from OCR. See the
  [caveat reference](https://github.com/justinrainbow/azlex/blob/main/skills/azlex-statutes/references/caveats.md). The
  `azlex-statutes` skill tells an agent how to relay them.

## Using it safely

azlex is a research tool, **not legal advice and not an official source**.
The text on azleg.gov is maintained for legislative drafting, and the
official A.R.S. is published commercially. Session-law text comes from OCR
of scanned print, so check the cited page or the official text before
relying on a quotation, a number or a date. In particular, check that a
section is in force on the date that matters, and verify citations.

## Sources and how to cite

| Source | What it provides |
|---|---|
| [azleg.gov](https://www.azleg.gov/arstitle/) (Arizona State Legislature) | The current compilation, crawled at the rate its robots.txt asks |
| [Internet Archive Wayback Machine](https://web.archive.org/) | Earlier compilations, as azleg.gov pages it captured (captures from January 1998, the 1997 compilation on) |
| [Arizona Memory Project](https://azmemory.azlibrary.gov/nodes/view/64), digitized by the State of Arizona Research Library | Scanned Session Laws (1912 on): acts, vetoes, governor's messages, election results, rosters; the House and Senate journals, the Summary of Legislation books, the governors' message volumes, the bill files (1969-1996), the Secretary of State's publicity pamphlets and the Attorney General's opinions |
| [Arizona Attorney General](https://www.azag.gov/opinions) | The Attorney General's opinions, 1998 on |
| [Arizona State Legislators: Then & Now](https://apps.azlibrary.gov/officials) (Arizona State Library), its legislator list and pages as saved in a browser, and Wayback Machine captures | Legislators' library ids, names and service, joining a legislator's roster entries across years |
| [Arizona Senate](https://www.azsenate.gov/) and [House](https://www.azhouse.gov/) journals | Floor roll calls, sponsors (the histories of bills), committee rosters and changes |
| azleg.gov's bill pages (live and as the Wayback Machine captured them) | Bill status roll calls and overviews, amendments, fact sheets, fiscal notes, bill versions, committee minutes |
| [Arizona Secretary of State](https://apps.azsos.gov/election/) | Official statewide canvasses (1998 on from its election pages; 1974-1996 from the scanned canvasses it keeps under its historical files), candidate lists, ballot measure texts; the 2024-on canvasses as the Wayback Machine captured www.azsos.gov; a recent election's unofficial count until its canvass, from the results export its results site links (app.enhancedvoting.com) |
| Maricopa County Elections, as the Wayback Machine captured it | County results used to settle scanned canvass rows |
| Arizona General Accounting Office (GAO) | The Annual Financial Report's appropriation lines (FY2002 on) |
| Governor's Office of Strategic Planning and Budgeting (OSPB) | The Executive Budget books |
| [Arizona Independent Redistricting Commission](https://irc.az.gov/) | The 2022–2030 district map and its figures |
| [U.S. Census Bureau TIGER/Line](https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html) | Earlier legislative and congressional district maps (2002, 2011) |
| [Open States](https://open.pluralpolicy.com/data/) | A check of the rosters and committees (not in the data) |
| [civicAPI](https://civicapi.org/) | A check only: no civicAPI rows are in the release |

Each result carries its own citation: `capture.citation` on a statute
snapshot, `citation` on an act and `citations` on vetoes, messages, ballot
measures and rosters. Cite the source the answer came from, not azlex:

- *Act:* Laws 2023, ch. 130 (HB2689). Arizona Legislature, Session laws,
  State of Arizona, 2023, Fifty-Sixth Legislature, 1st Regular Session,
  PDF pp. 672-697. Arizona Memory Project,
  https://azmemory.azlibrary.gov/nodes/view/293252
- *Statute snapshot:* A.R.S. § 13-3601 (2003 compilation), Arizona State
  Legislature web page captured 2003-10-13 by the Internet Archive Wayback
  Machine, https://web.archive.org/web/20031013013138/http://www.azleg.state.az.us:80/ars/13/03601.htm

The `coverage` tool and each release's `MANIFEST.json` list the main collections
in the same form.

Data releases are published as GitHub releases of
[azlex-data](https://github.com/justinrainbow/azlex-data). Each one holds
the SQLite index, a `MANIFEST.json` with its sha256 and per-year coverage,
and the skill with its coverage statement filled in. The data is released
under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/): the
sources above are public domain in the US, and azlex's own additions (the
splitting, joins, OCR corrections and index) are dedicated to the public
domain too. Two are marked in copyright where they are scanned: of the publicity
pamphlets the index holds facts, links and the measures' own text only, not the
analysis or arguments; the Attorney General's opinions are held in full as an
official's legal opinions (public domain under the government edicts doctrine, per
the maintainer's reading), each row keeping the source's own label. Credit to the sources is appreciated. Scans of the Arizona Session Laws courtesy of the
Arizona Memory Project, Arizona State Library, Archives and Public Records.

## Building it yourself

Everything that builds the data lives here: Scrapy crawlers, the OCR
ingest of the scanned volumes, the session-law splitter and act parser,
and the SQLite index. See [docs/pipeline.md](https://github.com/justinrainbow/azlex/blob/main/docs/pipeline.md), and
[docs/adr/](https://github.com/justinrainbow/azlex/tree/main/docs/adr) for the design decisions.

```bash
uv sync && uv run pytest        # development checkout, tests over saved fixtures
scripts/build_dist.sh           # rebuild dist/azlex.sqlite from the Markdown archive
```

A clean checkout can run the tests but cannot rebuild the release by
itself. The index build reads the Markdown archive (`ars/`, not in the
repository) and six inputs beside it (`data/sessions.yaml`, the district
figures, the candidate filings, the State Library's legislators, the
vision-model readings and the reviewed corrections), and warns about each
of those it does not find; it also needs the maintainer's downloads and
their OCR (`AZLEX_DOWNLOADS`, `AZLEX_OCR`), without which it stops. The archive itself is written by the parsers
from about twenty inputs under `data/research/` (crawled pages and PDFs,
OCR caches, journals, canvasses, financial reports); some were downloaded
by hand in a browser (the Arizona Memory Project's scans, a few financial
reports) and some read by vision models on a GPU machine, so recreating
them takes those steps again.

[CONTRIBUTING.md](https://github.com/justinrainbow/azlex/blob/main/CONTRIBUTING.md) covers the workflow and the crawling rules.

## License

The code is [MIT](https://github.com/justinrainbow/azlex/blob/main/LICENSE). The data releases are
[CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/).

The `pipeline` extra installs [PyMuPDF](https://pymupdf.readthedocs.io/),
which is licensed under the AGPL-3.0 (or commercially by Artifex). The MCP
server doesn't use it, but if you redistribute the pipeline together with
PyMuPDF, the AGPL's terms apply to that combination.
