# ADR 0004: Sources and how we access them

- Status: accepted
- Date: 2026-10-17

## Context

The sources are the legislature's statute site (www.azleg.gov), its
legislative information system (apps.azleg.gov, "LOLA", with a JSON API that
third parties use), the Wayback Machine for earlier compilations, the
Arizona Memory Project for scanned session laws and historical codes, and
aggregators (Open States, LegiScan) with bill data from about 2009. The
statute site's robots file asks for a 120 second crawl delay, which makes a
full compilation crawl take five weeks. The Memory Project sits behind a
Cloudflare challenge and disallows automated downloads.

## Decision

- www.azleg.gov: obey robots.txt including the 120 second delay; crawl with
  Scrapy, resumable, with every response kept in the HTTP cache so nothing is
  requested twice. After the first full crawl, yearly recompilation refetches
  only the sections touched by that session's acts (derived from the index),
  with a full crawl every few years as a check. Our User-Agent carries the
  project's contact address (bot@azlex.ai, from 2026-12-07), never a personal one.
- azmemory.azlibrary.gov: never requested by code. PDFs are downloaded in the
  user's own browser and ingested locally.
- Wayback Machine: HTML captures (PDF too since 2026-10-26; CSV, plain text, Word, Excel, WordPerfect and Lotus files since 2026-11-07), CDX for discovery, one
  request every 3 seconds (one a second until 2026-10-26); a 429 is not retried.
- apps.azleg.gov API: allowed for phase two after a read-only check of its
  robots file and terms. We will ask the legislature's IT for sanctioned or
  bulk access; sanctioned access would replace the slow compilation crawl.
- Open States and LegiScan: acceptable as seeds for bill data, provided every
  record keeps a pointer to its primary source on the legislature's site.
- Everything fetched is recorded with its URL, timestamp and hash; OCR text
  records the engine, settings and confidence.

## Consequences

- Phase one has no bill data and its compilation coverage grows slowly; this
  is accepted (ADR 0002).
- A sanctioned-access request is an open action item; its outcome may change
  the crawling design but not the data model.
- Mixed provenance is normal and is surfaced, not hidden (ADR 0003).

## Update 2026-10-25

- Chaptered laws (www.azleg.gov/legtext/<NN>leg/<session>/laws/<NNNN>.htm) are
  the text of a session's acts until its Session Laws volume is scanned. They
  are fetched from the Wayback Machine first, then from azleg.gov at the same
  120 second delay, never while another crawler is on azleg.gov.
- An Open States extract (chapter, bill, governor's action and date, 2017-2026)
  is used as a checklist of the chapters to fetch, and to cross-check the
  OCR'd volumes. It is not imported into the index.
- Common Crawl is not used. Both index.commoncrawl.org and
  data.commoncrawl.org have robots.txt files that disallow automated access,
  apart from a few root files. It holds azleg.gov member pages the Wayback
  Machine lacks (the Senate's for 2023-24), so this was decided by hand.

## Update 2026-10-26

- Wayback Machine PDF captures are allowed (decided 2026-10-26).
  The first use is for chaptered laws Wayback holds only as PDF
  (`laws/<NNNN>.pdf`). They are born-digital: `azlex_tools.session_laws.legtext.pdf_to_html`
  reads their text, capitals and strike rules into the same form as the HTML
  page. On the 43 chapters Wayback holds both ways, both readings agree on
  every unit. Wayback requests are now one every 3 seconds, after a faster
  burst got the client blocked for a while.
- The governor's veto letters (`govlettr/<NN>leg/<session>/<BILL>.pdf`) are
  scanned PDFs. They come from Wayback first, then from azleg.gov, and are
  read with Tesseract (`azlex_tools.governor.govlettr`).
- apps.azsos.gov (Secretary of State): its robots.txt allows `/election/` with
  a 5 second crawl delay. Used for the official canvass PDFs
  (`azlex_tools.elections.sos_canvass`).
- Common Crawl, one time (decided 2026-10-26): Wayback holds no
  captures of the 2023-24 Senate committee pages, and Common Crawl does. Both
  of its hosts' robots.txt files disallow automated access, so this is an
  explicit exception, limited to those azleg.gov pages: one index query per
  crawl, one WARC record range request at a time, 3 seconds apart, with no
  other use. The records are kept with their WARC file name and offset so a
  reading can be traced.
  The fetch was done on 2026-10-26: 28 senators' 2024 pages (8 of them used
  once Wayback's session-less captures were read). Its script turns
  robots.txt off, so it is kept outside the repository (as decided)
  and must not be re-run.

## Update 2026-10-30

- The Arizona State Library's "Arizona State Legislators: Then & Now"
  database (`apps.azlibrary.gov/officials`): the live site answers with a
  Cloudflare challenge, so it is not fetched by code. Its Wayback Machine
  captures are (decided 2026-10-30), at Wayback's pace (one
  request every 3 seconds, HTML only). Its legislators are evidence for
  linking a legislator's roster entries in the persons table (decided
  the same day): `azlex_tools.people.azlibrary` reads the captured pages
  (`data/azlibrary/`, a build input outside git), and a link it makes names
  the library's legislator and capture. 241 of about 1,700 legislators are
  captured.
- Update 2026-11-25: the State Library's legislator pages are an official
  source, by the maintainer's decision. They are no longer a checklist only:
  their facts may enter the index, each cited by the library's page
  (`https://apps.azlibrary.gov/officials/Legislators/Person/<id>`). Those facts
  are service by session (chamber, party, district, county, home), mid-term
  changes with their dates, and names and other names.
  - **Access is unchanged:** the live site still answers code with a Cloudflare
    challenge, so pages are saved in a human reviewer's own browser, one file
    per library id (all 1,717 saved 2026-11-25, kept outside git), or taken
    from Wayback captures.
  - **Rank among the sources:** where the library and the period rosters or
    journals disagree, the period source is kept and the difference is recorded.
    The library is a later compilation, and it has its own slips (Paton's
    heading, Grijalva's U.S. House terms listed as legislative service).
- apps.azleg.gov stays out of reach (robots `Disallow: /`): its committee
  rosters back to 1991 need sanctioned access from the Legislature (which may be asked
  for), or an export from a human reviewer's own browser.

## Update 2026-10-31

- azleg.gov's member roster (`www.azleg.gov/MemberRoster/?body=H`, `?body=S`)
  as the Wayback Machine captured it, at Wayback's pace (one request every 3
  seconds, HTML only; `scripts/spiders/member_roster_wayback.py`). It is the
  roster of a session with no Session Laws volume and no journals posted yet
  (`azlex_tools.people.member_roster`, 2026 first), cited by capture. A capture keeps
  the session its list has selected, which is not always the current one, so
  each row's session is its member link's. The journals' roster replaces it
  once they are posted.

## Update 2026-11-04

- Phase two (decided 2026-11-04): bills' texts by version, fact
  sheets and summaries, JLBC fiscal notes and floor and committee amendments
  from `www.azleg.gov/legtext/<NN>leg/<session>/{bills,summary,fiscal,adopted,proposed}/`,
  as the Wayback Machine captured them, at Wayback's pace (one request every 3
  seconds; HTML over PDF (.doc allowed since 2026-11-07); `scripts/spiders/legtext_wayback.py`, CDX
  listings one prefix query per legislature in `data/research/legtext/cdx/`).
  Coverage is the Archive's: nearly every bill in 2007-08, 2015-16 and 2023-24,
  about 40% in 2019-20, a few files before 2007. Gaps could later be filled from
  azleg.gov itself at its 120 s delay, behind the running crawl.

## Update 2026-11-05

- The counties' own results files the Secretary of State posts beside a
  scanned statewide canvass (`apps.azsos.gov/election/2018/general_county/
  2018_<id>_<county>_detail.txt`, all fifteen counties, the 2018 general),
  fetched from apps.azsos.gov at its 5 s (`scripts/spiders/sos_county_detail.py`,
  named by the CDX listing). Four layouts (most counties' fixed-width file,
  Maricopa's tab-separated, Coconino's by way of voting, Yavapai's Unisyn
  export; `azlex_tools.elections.county_detail`). They agree with every checked 2018
  canvass row they cover, and settle an unchecked one only where its TOTAL as
  read is their sum, or its every figure as read is theirs and they cover the
  race (`canvass_results.with_county_detail`).
- Maricopa County's own official canvasses (the Board of Supervisors' summary
  reports, 2016-2024 primaries and generals). elections.maricopa.gov and
  recorder.maricopa.gov sit behind a Cloudflare challenge and are never fetched
  by code; their Wayback captures are allowed (decided 2026-11-05), at Wayback's 3 s or slower
  (`scripts/spiders/maricopa_canvass_wayback.py` into
  `data/research/maricopa/`, named by a CDX listing of
  `elections.maricopa.gov/asset/`). Read from their text layers
  (`azlex_tools.elections.maricopa_canvass`, two layouts); they agree with every checked
  row's Maricopa figure they cover, and settle an unchecked one in a district
  wholly inside the county, or put the county's figure in its column where the
  other counties as read and it make the TOTAL as read
  (`canvass_results.with_maricopa`).
- results.arizona.vote (the Secretary of State's election-night site, which
  opens the vendor's page, `app.enhancedvoting.com/results/public/Arizona/
  elections/<election>`) is behind a Cloudflare challenge and is never fetched
  by code. For an election not yet canvassed it was allowed to read its unofficial
  count to be read in their own Chrome (2026-11-12): the 2026 general's
  federal, statewide and legislative races and its eight ballot measures, as of
  2026-11-12 09:06 Arizona time, saved as one reading
  (`data/research/sos_unofficial/2026_general_20261112.json`) and written
  beside the session by `azlex_tools.elections.unofficial_results`. The rows are held as
  unofficial (`status`, `as_of`), mark no winner and no measure's result, are
  evidence for nothing else in the index, and are dropped once the election's
  official canvass (due the third Monday after the election, A.R.S. 16-648:
  2026-11-23) is read. The judicial retention questions are not taken (the
  index holds none from any canvass).
- The counties' own official canvasses the Secretary of State posts beside the
  statewide one (`apps.azsos.gov/election/2024/{pe,ge}/canvass/`, all fifteen
  counties, the 2024 primary and general; 2022's are posted too), fetched at
  its 5 s (`scripts/spiders/sos_county_canvass.py`, the URLs listed in
  `data/research/sos/county_canvass_urls.txt` from the SOS election-information
  page and the CDX listing). Each county's own layout, four of them scans
  without a text layer; only Pima's is read so far
  (`azlex_tools.elections.county_canvass`), and settles unchecked rows the way
  Maricopa's does (`canvass_results.with_county_canvass`). pima.gov itself is
  behind a Cloudflare challenge and is not fetched.
- The state's financial reports from the General Accounting Office (ADOA GAO): the
  Annual Financial Report (AFR, Legal Budgetary Basis, FY2002-FY2024) and the
  Annual Comprehensive Financial Report (ACFR/CAFR, FY1999-FY2023). gao.az.gov
  sits behind a Cloudflare challenge and is never fetched by code; its Wayback
  captures are allowed (decided 2026-11-08), at Wayback's 3 s or
  slower (`scripts/spiders/gao_wayback.py` into `data/research/gao/`, named by a
  CDX listing of `gao.az.gov/sites/default/files/`). A report Wayback lacks or
  holds truncated (the FY2025 AFR; FY2024's, cut at 1 MiB) is a human reviewer's own
  download if added. On 2026-11-09 these were asked to be fetched through
  Claude in Chrome in their own browser: the GAO page loaded without a challenge
  and FY2020's AFR was saved (Chrome then held back further script-started
  downloads from the site; the rest are a human reviewer's clicks). Its source is logged
  in `data/research/gao/files.jsonl` as fetched from a human reviewer's browser. A
  challenge that asks for interaction is never answered by the tools. The AFR's appropriation lines are the money data (ADR
  0013); the ACFR is reference. OpenGov's OpenBooks portal is a later, separate
  decision; its CKAN bulk downloads (robots.txt disallows `/api/`) are not used.
- The Governor's Office of Strategic Planning and Budgeting's budget documents: the
  Executive Budget books (summary, agency detail or State Agency Budgets, appendix),
  the State Funds and Federal Funds reports, agencies' budget reports and the Master
  List of programs (FY1997-FY2027), under azospb.gov's `documents/<year>/` and
  ospb.az.gov's `sites/default/files/`. ospb.az.gov is behind a Cloudflare challenge
  and is never fetched by code; its Wayback captures are allowed (decided
  2026-11-08), at 10 s while another crawl uses Wayback
  (`scripts/spiders/ospb_wayback.py` into `data/research/ospb/`, named by CDX
  listings in `data/research/ospb/cdx/`). Same CC0 terms.
- The Secretary of State's election information pages
  (`apps.azsos.gov/election/<year>/<election>/electioninformation.htm`, 1998 on) and
  the candidate files they link: `candidates.csv`, the partisan, independent, write-in
  and withdrawn or removed candidates, judges up for retention, the ballot measures'
  pages (a pointer given by hand, 2026-11-08). Live at robots.txt's 5 s, a file no longer
  served from its latest Wayback capture (`scripts/spiders/sos_election_info.py` into
  `data/research/sos/info/`).
- azsos.gov (the Secretary of State's main site, 2018 on) is behind a Cloudflare challenge and is never fetched by
  code; its Wayback captures are allowed (decided 2026-11-09), at 10 s: the candidate lists posted as
  PDFs (2024 candidates filed, write-in and withdrawn candidates, 2026 nominations filed;
  `scripts/spiders/azsos_candidates_wayback.py` into `data/research/sos/azsos/`). Wayback holds none for 2018-2022.
- apps.arizona.vote/electioninfo (the Secretary of State's election information pages, 2018-2022: each election's
  candidates by contest, write-ins and withdrawals marked) is behind a Cloudflare challenge for code. The maintainer found
  its pages through azsos.gov's sitemap (the yearly "election information" pages link them) and asked for them to be
  read in their own Chrome (2026-11-09): nine election pages read there and saved as one table,
  `data/research/sos/azsos/arizona-vote-candidates-2018-2022.tsv` (`azlex_tools.elections.sos_candidates.from_arizona_vote`).
  Not fetched by code.
- The Arizona Independent Redistricting Commission's approved 2022-2030
  legislative and congressional maps, from the ArcGIS feature services behind
  its district lookups on irc-az.maps.arcgis.com (no robots.txt, no challenge;
  3 s; `scripts/spiders/irc_districts.py` into `data/research/districts/`),
  with the 2020 census block groups from Esri's Living Atlas layer the same
  maps use, to work out each district's counties
  (`azlex_tools.elections.districts`, written to `data/districts/districts.jsonl` for
  the index; `get_district`). The figures are the commission's analysis and
  are attributed to it; no licence is stated, so each row keeps the source.
- The Census Bureau's TIGER/Line shapefiles of Arizona's earlier districts
  (www2.census.gov, public domain; robots.txt has no rule for other crawlers;
  5 s; `scripts/spiders/census_tiger_districts.py` into
  `data/research/districts/tiger/`): the 2016 files for the maps drawn in
  2011 (elections 2012-2020), the 2010 files for those of 2002 (congressional
  from 2002; legislative from 2004, as the 2002 election used a federal
  court's interim plan). Outlines only, read without a geometry library
  (`azlex_tools.elections.districts.tiger_districts`); counties from the 2020 block
  groups. tigerweb.geo.census.gov rejects requests for its robots.txt and is
  not used.

## Update 2026-11-14

- Later Wayback captures of the bills' status overviews
  (`scripts/spiders/legtext_overview_wayback.py`, into
  `data/research/legtext/files/<NN>leg_<S>/bills_late/`): the CDX listings'
  `collapse=urlkey` kept each overview's first capture, often from before any
  vote, which left most 2001-2002 roll calls undated. Approved
  ("wayback downloads are ok").
- Committee minutes PDFs from www.azleg.gov itself
  (`legtext/<NN>leg/<S>/comm_min/<chamber>/*.pdf`,
  `scripts/spiders/committee_minutes_live.py`), for 2017 on, which the
  Wayback Machine barely captured. robots.txt allows `/legtext/`; the folders
  serve no listing and the sitemap names no minutes, so the addresses are
  collected by the validator from apps.azleg.gov's bill
  overviews in a human reviewer's own browser (decided 2026-11-14);
  only the PDFs are fetched by code, one request every 240 s while the ARS
  crawl runs (an extra request every 3-5 minutes is allowed beside
  it). apps.azleg.gov itself is still never fetched by code.

## Update 2026-11-15

- **civicAPI (civicapi.org)** is a new source of election results (the
  user's decision, 2026-11-15). robots.txt allows all and names no delay;
  no key. Its terms: free for personal, non-commercial and commercial use,
  "Attribution is required for non-personal projects - please either link to
  civicapi.org or list our name somewhere." It does not say where its counts
  come from. `scripts/spiders/civicapi_races.py` fetches an election's
  Arizona races (`api/v2/race/search`, `api/v2/race/<id>`) at one request
  every 3 s into `data/research/civicapi/<election day>/`.
  `azlex_tools.elections.civicapi_results` merges a race into the Secretary of State's
  unofficial reading only where civicAPI counted it later, keeping the
  ballot's names from the SoS; the canvass replaces both. Rows taken from it
  say `read` "civicAPI" with their own `as_of` and race URL, answers holding
  them carry the `attribution_required` caveat, and the README and
  `citations.SOURCES` name it. Those rows are outside the release's CC0
  dedication (the choice was "store, marked"). For earlier elections
  civicAPI is a check of the canvasses read from print, not imported.

## Update 2026-11-16

- The Secretary of State's Legislative Filings (every act as filed, 1996 on: bill, chapter, dates approved and filed,
  subject, effective date, chaptered PDF), one table per session at
  apps.azsos.gov/apps/publicservices/LegislativeFilings/BillSearch.aspx?sid=N. That host's robots.txt disallows
  `/apps/`, so code does not fetch them: the 62 session pages were saved from the maintainer's own browser, with
  their approval, into `data/research/sos/legislative_filings/pages/` (azsos.gov's index page, which robots.txt allows,
  gave the session list); the browser opened no PDF. `azlex_tools.session_laws.sos_filings` reads the pages; the table is a check on
  the acts the index holds, not an import, until the maintainer decides otherwise. Wayback's captures, when the
  Internet Archive answers, are the preferred copy.
- Their filed chapter PDFs come from the Wayback Machine only (8,397 captured of the about 9,300 filings), at 3 s
  (`scripts/spiders/sos_filings_wayback.py`, the maintainer's decision 2026-11-16), into
  `data/research/sos/legislative_filings/pdf/`; the live PDFs, under the disallowed `/apps/`, are not fetched.

## Update 2026-11-20

- **The Secretary of State's results export** replaces civicAPI for a recent election's unofficial count (the
  user's decision, 2026-11-20). The SoS results site links a JSON export of its count, hosted by its results vendor:
  `app.enhancedvoting.com/cdn/results/Arizona/export-<election>.json` (about 73 MB for the 2026 general; statewide and
  county results, no precinct figures). The host has no robots.txt (404) and no challenge in front of the file;
  results.arizona.vote itself stays off-limits (Cloudflare). `scripts/spiders/sos_results_export.py` fetches the
  file once per run (5 s delay, one request) into `data/research/sos_unofficial/` with `exports.jsonl` (url, fetched,
  last_modified, created, sha256); `azlex_tools.elections.sos_results_export` turns it into the reading
  `azlex_tools.elections.unofficial_results` writes (`read` "results export"). As the SoS's own count it is a public record,
  CC0 in the release like the canvasses: civicAPI's rows, their `attribution_required` caveat and the release's
  LicenseRef go. civicAPI stays a check of the canvasses read from print, not imported.

## Update 2026-11-28

- **Attorney General opinions (www.azag.gov/opinions)** are a new source: opinions that find a statute
  unconstitutional, preempted or superseded, or interpret it, for a later check of statutes that may be unenforceable
  or changed outside the legislative process. The documents and their metadata are gathered now; the reading comes
  later. robots.txt (checked 2026-11-28) is Drupal's default: it disallows only `/admin/`, `/search/`, `/user/...`,
  `/node/add/`, `/comment/reply/`, `/media/oembed` and `/core/`, `/profiles/` files, and names no Crawl-delay; it allows
  `/opinions` and `/sites/default/files/`. The site is behind Cloudflare, but the index and opinion pages answered
  code with a normal 200 page (Cloudflare's passive script only, no challenge). Its footer's terms link
  (az.gov/policy/term-use-agreement, "Content disclaimer") is itself behind a Cloudflare challenge and was not
  fetched again; its 2015 Wayback capture is the state portal's IT policy, with nothing on automated access or reuse.
  No other terms were found; whether the opinions' text may be redistributed is undecided (the metadata are facts).
- `scripts/spiders/azag_opinions_wayback.py` reads the Wayback captures first, at 3 s: one CDX query per folder
  (`azag.gov/opinions`; `azag.gov/sites/default/files/` with an `original` filter on the opinion number), each URL's
  newest 200 capture, a PDF given by several URLs fetched once. The captures hold 317 opinion numbers, I99-001 to
  I26-002, in three layouts (the old site's `/opinions/2005.html` and `/opinions/2005/I05-001.pdf`, 1999-2012; Drupal
  7's `sites/default/files/sites/all/docs/Opinions/`; Drupal 8 on, `/opinions/i25-001-r24-020` and
  `sites/default/files/2025-02/I25-001.pdf`). The AG's earlier hosts (ag.state.az.us, attorney_general.state.az.us;
  1998-2005) are read only with `-a old_domains=1`.
- `scripts/spiders/azag_opinions_live.py` reads the live index (2011 on, `?page=N`), each opinion page and its PDF at
  10 s (no Crawl-delay named), robots.txt obeyed; a challenge (403/503 with Cloudflare's interstitial) or a 429 stops
  it at once, never retried or worked around.
- Both write files under `data/research/azag_opinions/` (`wayback/`, `live/`) and one record per file to
  `data/research/azag_opinions/opinions.jsonl` (kind, opinion number, request number, date, title, the A.R.S. sections
  cited, url, wayback_url, timestamp, file, sha256). HTML and PDF only: the listings name no Word or WordPerfect files.
- The live site lists 2011 on and sends readers to Arizona Memory for earlier opinions: node 41 (12,370 historical
  AG opinions) covers the years before the Wayback captures' 1999. Arizona Memory has Cloudflare and a robots
  disallow, so those are downloaded in a human reviewer's own browser only, as the rest of Arizona Memory.
- The 2027 session's bills from www.azleg.gov as they are filed (58th Legislature, 1st Regular Session;
  `scripts/spiders/session_bills_live.py`, run daily by `scripts/monitor_2027.sh`). robots.txt allows `/legtext/`;
  one request every 120 s beside committee_minutes_live.py (two azleg.gov crawls at once are allowed, 2026-11-25).
  No listing is served, so the introduced versions are probed by number (`HB2001P.htm` up, each series stopping
  after 25 misses beyond its highest found), and a held bill's next engrossed version is re-asked within a daily cap.
  Files and records as committee_minutes_live.py's bill versions (`legtext.jsonl`, `source` "azleg.gov").

## Update 2026-11-29

- **The opinions' text, decided by the user on 2026-11-29:** azag.gov's text is included in the release (no terms of
  use were found; its redistribution had been left undecided above). Arizona Memory's AG opinions (node 41) are
  labelled "IN COPYRIGHT- AZGOVDOC": their text is held back. The index keeps their facts (number, date, Attorney
  General, title, pages, OCR confidence, the A.R.S. sections cited, the item's link and a citation), stores no text,
  and puts only their titles in the opinions' search index (`text_from` "not released: in copyright"). A local build may keep
  the text with `AZLEX_OPINION_TEXT=all`; a release never sets it. (Replaced on 2026-11-30, below: every opinion's
  text ships.)
- **Publicity pamphlets (Arizona Memory node 255744), added 2026-11-29:** the Secretary of State's initiative and
  referendum publicity pamphlets, 1912-2024: 78 English and 26 Spanish (the "Folletos de Publicidad" subcollection),
  downloaded in a human reviewer's own browser like every Arizona Memory item, listed in
  `manifest_node255744.tsv` in the downloads folder (`AZLEX_DOWNLOADS`) and read by Tesseract page by page into
  `AZLEX_OCR`. Each page's text is a vision model's reading where the GPU worker has one, else the PDF's text layer
  or Tesseract's, whichever reads more like words (`azlex_tools.elections.pamphlets`). All 104 rows are labelled
  "IN COPYRIGHT- AZGOVDOC", so the opinions' rule applies: the index keeps the facts (election, proposition numbers,
  official and descriptive titles, the pages of each part, the number of arguments for and against, the A.R.S.
  sections a measure's printed text adds, amends or repeals, the link) and stores no text, unless a local build sets
  `AZLEX_PAMPHLET_TEXT=all`; a release never sets it. A row labelled "No Copyright" would keep its text. Whether
  a measure's own text, which is the law the voters enacted, may ship though the scan is labelled in copyright is
  left to the user (decided below).
- **The pamphlets' measure text, decided by the user on 2026-11-29:** a measure's own text ships in the release
  though Arizona Memory labels every pamphlet "IN COPYRIGHT- AZGOVDOC": it is the law put to the voters (enacted
  where the measure passed), not the Secretary of State's writing. The index stores the English printing's text part
  (`pm.ENACTED_PARTS`, `pamphlet_parts.released_as` "enacted text") and the text of each A.R.S. section that text
  prints (`pamphlet_measure_sections.body_z`). The commentary stays held back: Legislative Council's analysis (and
  its summary), the fiscal impact statement, the arguments for and against (Council's and the public's) and the
  ballot format keep facts only, and so does every Spanish pamphlet, whose measure text is the Secretary of State's
  translation, not the law. `AZLEX_PAMPHLET_TEXT=all` still keeps all of it for a local build only.
- **The chambers' Summary of Legislation books from Arizona Memory, added 2026-11-29:** the books of 1973-2003
  come from Arizona Memory (its manifest, `summaries.py --amp`); from 2004 on azleg.gov's `SummaryComplete.pdf`
  (live or Wayback) is used. Where azleg.gov's copy cannot be read, Arizona Memory's copy of the same book takes
  its place, listed in the tracked feed `data/summaries/summaries.azmemory.jsonl` and downloaded in a human
  reviewer's own browser like every Arizona Memory item. The first is the House's 2021 book (node 257326): azleg.gov's
  copy has a text layer spaced letter by letter (its bills agree with the acts' 0.816 of the time, below the 0.95
  bar), the library's reads clean (0.998). The library labels it "NO COPYRIGHT - UNITED STATES", so its text ships
  like azleg.gov's. The same agreement bar applies to every book, whatever its source.
  Arizona Memory's nodes 193634 and 193632 have the House's 2013 and 2015 books swapped: 193634, titled 2013,
  holds the 2015 book (its title page reads 2015), and 193632, titled 2015, holds 2013's; the index uses azleg.gov's copies of both years, so no data depends on them.

## Update 2026-11-30

- **The Attorney General's opinions ship in full, decided by the user on 2026-11-30.** An Arizona Attorney General
  opinion is an official's legal opinion, written in the course of the office's duties: under the government edicts
  doctrine (*Georgia v. Public.Resource.Org, Inc.*, 590 U.S. 255 (2020)) it is public domain, as the Governor's
  State of the State addresses are. This replaces the facts-only rule of 2026-11-29 for Arizona Memory's opinions
  (node 41): the index stores every opinion's text, the items labelled "IN COPYRIGHT- AZGOVDOC" included, and
  searches it. `rights` stays the source's own label, a fact; `rights_basis` says why the text ships all the same
  ("public domain: government edicts doctrine (an official's legal opinion), per the maintainer's reading").
  `text_from` is how the text was read (`ocr` for Tesseract, `pdf text layer`, `page` for azag.gov's HTML).
  Machine-read text keeps its OCR caveat with the confidence, and the pages read under 70 are named.
  `AZLEX_OPINION_TEXT` is gone: there is nothing left for it to hold back.
- **Pamphlets are unchanged:** a measure's own text ships (2026-11-29); Legislative Council's analysis, the fiscal
  impact statement, the arguments, the ballot format and the Spanish pamphlets stay facts only.
