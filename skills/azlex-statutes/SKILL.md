---
name: azlex-statutes
description: Arizona legislature data through the azlex MCP server. Arizona Revised Statutes text as of a year, how a section changed and which session law (act, bill) changed it; acts, bills, versions, amendments, sponsors, fiscal notes and summaries; floor and committee votes; vetoes and governor's messages; legislators, officials and committees; districts, election results, candidates and ballot measures; appropriations and executive budgets. Use for any question about Arizona statutes, A.R.S. sections, session laws ("Laws YEAR, chapter N"), Arizona bills, legislative votes, legislators, elections or state budgets.
---

# Arizona statutes and session laws (azlex)

The `azlex` MCP server indexes an archive of the Arizona Revised Statutes
(ARS) as compiled in different years, joined with the Session Laws, the acts
the legislature passed. It answers "what did 13-3601 say in 2003", "what
changed it since", "what is in Laws 2023, chapter 130", and "where does the
phrase X appear". Beside the statutes it holds the bills and their sponsors, versions, amendments, fiscal notes and
summaries; the floor and committee roll calls; the governor's vetoes and messages; the legislators, officials and
committees of each session; the districts, election results, candidate filings and ballot measures; and the
appropriations and executive budgets: "who represented district 13 in 2023", "how did X vote on HB2162", "who
sponsored SB1070", "what did the governor ask for in 1987", "how did Prop 207 do". Call `coverage` for which years
each part holds: the votes, for one, come from the journals and minutes the archive could read.

It needs the azlex MCP server: the `azlex` Claude Code plugin bundles both,
or add it with `claude mcp add azlex -- uvx azlex-mcp` and download the
index once with `uvx azlex-mcp fetch-data`. If every tool answers "index
not found", the index has not been downloaded yet; tell the user that
command.

## Tools

| tool | use it for |
|---|---|
| `get_section(section, as_of?, version?, max_chars?, compilation_year?)` | the text of a section from the newest snapshot at or before a year or date, or one compilation exactly (`compilation_year`, not_found when it does not hold the section); `voter_protected` when the voters enacted or amended it |
| `get_section_history(section, year_from?, year_to?, counts_only?, include_opinions?)` | every snapshot of a section and every indexed act that amended, added, repealed or renumbered it; a section of a code before the A.R.S. by its label ("RC1928 2158", "RS1913 Civil 2498", "RS1901 Penal 944", "AC1939 38-502"): its acts only (`older_code`); `include_opinions=true` adds `opinions`, the Attorney General's opinions whose text cites it (one dated before the act that put today's section there is marked `cites_earlier_section`); a reused number's earlier sections are under `reused_number_eras` (see `number_reused`); `repealed_but_compiled` where the last change is a repeal that later compilations outlive: the section was enacted again or the repeal put off, so don't call it repealed |
| `get_title(title, year?)` | a title's table of contents as one compilation holds it: chapters and articles with their names, each section's number and heading; the newest compilation that holds nearly all of the title, or the newest at or before `year`; `partial_title` when sections are missing |
| `get_act(year_or_slug?, chapter?, bill?, include_text?, act_section?, max_chars?, offset?, lists?, act_id?)` | one act by year plus chapter or bill, or by the `act_id` other tools' rows carry; its title and `subject` (the "relating to" clause), dates, changes, unit index, and its OCR text on request; `summaries`, the House's and the Senate's staff summary of the act (Summary of Legislation, 1973 on; before 1979 the Senate's alone, but for a few), staff's words and not the act's |
| `search(query, kind?, year_from?, year_to?, limit?, offset?)` | full-text search over the newest section texts, act units from 1997 on, the governor's messages (`kind="messages"`), and bills by their short titles, passed or not (`kind="bills"`, 1997 on, newest first, with the act a bill became); when no text holds every word it returns the texts holding any of them, with a `matched: "any term"` caveat |
| `diff_section(section, year_a, year_b, version_a?, version_b?, max_chars?)` | unified diff of a section between two snapshot years |
| `get_citations(section, kind?, limit?, year_from?, year_to?, changes_only?, counts_only?)` | every act unit and compiled section that refers to a section, in any citation form, with `changes_it` marking the acts that actually change it |
| `get_legislature(year_or_slug, chamber?, district?, party?, include_officials?)` | the members of the Senate and House, the elected state officials and the governor of a session, as the Session Laws list them; `name` and `home` are normalized ("Steve Gallardo", "Tucson"), with the OCR'd forms in `name_printed` and `home_printed` |
| `find_person(name, limit?, near?)` | every session a legislator or state official is listed in, matched on any order of their name; `persons` groups the rows by person; `near=true`: where nothing matches, `near` lists people whose surname the name contains or is one letter from, each with the reason; where something matches, `also_near` lists those whose surname is one letter from a word of the name |
| `get_person(person_id, include_committees?, include_citations?)` | one legislator's career across legislatures and chambers, with the committee seats and state offices tied to them by name; the links are inferred (`inferred_link`); `include_committees=false` and `include_citations=false` leave out the seats and the page citations |
| `get_governor_message(year_or_slug, max_chars?, offset?)` | the governor's opening message ("State of the State") and special-session messages, 1912 on |
| `get_vetoes(year_or_slug, bill?, include_text?, include_summaries?, counts_only?)` | the governor's veto letters (1939 on) and the vetoed bills printed until 1971; for a session whose volume is not printed yet (2025, 2026), the letters azleg.gov posts, cited by their URL; `get_act` for a vetoed bill says it was vetoed only where the index holds the veto letter (1939 on); before 1939, and for a session whose volume prints no letter (1965), it answers that it holds no act, and `get_vetoes` says which years the letters cover; `summaries`, each chamber's staff summary of the vetoed bill (1977 on) |
| `get_officeholders(office, year_from?, year_to?)` | everyone who held a statewide office, in order, with the sessions each is seen in; for the governor a `partial_term` flag (inferred) on mid-term successors; a Corporation Commissioner or Supreme Court justice under every title held (chairman, chief and vice chief justice), with `roles` by year |
| `get_committees(year_or_slug?, committee?, name?, names_only?, year_from?, year_to?, person_id?, role?)` | committee assignments (opt-in: `year_from`/`year_to` bound the years, `person_id` keeps one person's seats across sessions, `role` "chair", "vice chair" or "member") (chairs, vice chairs, members): the Senate and House journals' printed rosters (Senate 2007 on, House 2009 and 2015-2025) together with archived member and committee pages, each seat dated by the capture it comes from; the Senate journal's index of senators (2007 on) fills in the seats of a senator the others miss, as the session closed; a role such as `member until 2024-03-20` is a seat left during the session, `chair from 2025-02-27` one given during it (the House's dated seats, 2014 on, from the Speaker's lasting changes the House journal announces); the file's `source` names every source used; `names_only` lists the committees (name, chamber, seat count) to ask for one by name, since a year's whole roster is large; `sources` gives each session's source once |
| `get_committee_votes(year_or_slug?, bill?, committee?, limit?)` | committee roll calls from the chambers' committee minutes and azleg.gov's bill pages (1997-2026): each vote's committee, date (the meeting's), motion, recommendation (what the motion proposed: DP, DPA, DPA/SE, DNP, C&P, AMEND C&P; `confirm` for a governor's nominee; with outcome "failed" the committee voted it down), outcome, counts and mover, with `act_id` where the bill was enacted; the minutes give the counts only, while a roll call from azleg.gov's bill-status pages lists each member's vote (`votes`; the years are in `coverage.member_votes_years`), and a meeting the Wayback Machine did not capture is missing |
| `get_floor_votes(year_or_slug?, bill?, name?, motion?, person_id?, outcome?, limit?, offset?, with_majority?, order?, question?, by_party?, compact?)` | floor roll calls from the chambers' journals (Senate 2007-2025, House 2009 and 2014-2025), the Arizona Memory Project's journal scans for 1947-1996 (a journal kept where under 15 percent of its roll calls fail its checks) and 2003-2013, and azleg.gov's bill status roll calls and overviews (1997-2002, some counts only, no names; none from committee) for a year, a range ("2019-2024") or a session: every vote on one `bill` with the names on each side (`person_id` where linked), one member's votes (`member_vote`, `with_majority`: on the side the `outcome` went to, so ayes that fell short of a majority lost), one person's across every term (`person_id`), or a session's list paged by `limit`/`offset` (`total`); each vote's `motion`, date, journal page, tallies, `outcome` and `outcome_basis` (`stated` by the vote's own line, `journal` by the sentence before it, `count` from the tally: a majority of the members); `emergency` true where the vote carried the emergency clause (the journal's "(Emergency)"; 2003-2008 from the act), false otherwise and for a vote "Without Emergency" (the bill passed without the clause; the note keeps the words); no date where the journal gives none (the 1975-1989 Senate's back-matter list of bills failed in Committee of the Whole); `checks` when the printed counts and names disagree (2007 and 2009 OCR; the House's 2021 journal, whose print lists fewer names than its counts); names are as printed, `member_id` where one roster member fits; `question` says what the roll call decided (measure, amendment, procedure, nomination; with `amendment_by`, the floor amendment's author, else its mover) and filters the list; `history_check` (1962-1996) says whether the journal's history of bills prints the same tally; `by_party=True` adds each named vote's `by_party` (each party's yes, no and not_voting by the roster's party that session, unlinked names under "unknown"; a vote that names no members gets none) and, on a member's or person's lookup, `with_party` per vote and `counts.with_party` (with, against, ties, party_unknown: their yes or no against most of their own party's yes and no votes, themselves included); `compact=True` drops each vote's title and context from a member's or person's lookup |
| `get_sponsors(year_or_slug?, bill?, name?, person_id?, limit?, offset?, bill_files?)` | a bill's sponsors in both chambers (prime sponsors, then co-sponsors, each with its `chamber` and `source`) from the journals' histories of bills: every Senate bill 2007-2025, every House bill 2015-2025, and House bills sent to the Senate from 2007; else the Senate journal's index of senators (Senate sponsors only); for 1997-2006, azleg.gov's bill status overviews and introduced bill texts; or a member's measures, or one person's across every term (`person_id`); a House bill of 2007-2014 that never reached the Senate has no sponsors; an index senator's `checks` when its printed totals disagree (2007). `bill_files=True` adds `bill_file_sponsors`: the sponsors Arizona Memory's bill files print for 1969-1996, as printed, each with its `confidence` |
| `get_election_results(year?, office?, district?, candidate?, election?, person_id?, offset?, election_exact?, year_from?, year_to?, office_group?, include_coverage?)` | every race's candidates and votes (total and by county) from the Secretary of State's official statewide canvasses (generals from 1974, primaries from 1992); a legislature's members were elected at the general election before it first met (the 56th Legislature, 2023-2024, at the 2022 general), so a session in an even year was elected two years before it, and a member appointed to a vacancy was not elected at all; `checked` is true where the counties sum to the total (a scan's OCR otherwise: quote an unchecked figure only after checking the page); a sum bears out the digits, not the columns, so a county split with `read` 'ocr' rests on one reading of a scan (rely on the total); `read` naming two readers was read alike by both, except a row with `read_note`: settled by a looser check (1974-1996 scans, and some 2012-2024 PDF pages), its total stands but a county's figure may be a digit off or under the wrong county, so check the scan before quoting a county; a legislative candidate carries the roster `member_id` for `get_person`; an election not yet canvassed is the Secretary of State's unofficial count so far (rows with `status` "unofficial" and `as_of`, no winner marked, no county figures): always say it is unofficial and as of when; `include_coverage=false` keeps the coverage of the rows' own elections only |
| `get_district(district?, kind?, year?, geometry?, election_year?, include_figures?, place?, include_places?)` | a legislative (or `kind="congressional"`) district of the map in force in `year` (2022–2030 from the commission; the Census Bureau's outlines for 2012–2020 and 2004–2010, Congress 2002–2010, without commission figures): the Independent Redistricting Commission's figures (population and deviation, competitiveness, demographics, voting-age population; its competitiveness and the 2016–2020 statewide races recounted on the 2022 lines, under `recounted_on_2022_lines`, not that district's results at the time), the counties it covers with each one's population inside it, and its members in the newest session; `geometry=True` adds the GeoJSON outline. The figures are the commission's, the counties approximate (`district_figures`); `include_figures=false` leaves out an earlier map's all-null figures; `place` ("Flagstaff": a city, town or CDP) gives the districts holding it, each with the place's population inside it, `share_pct` and the members; `include_places=True` lists each district's `places` with the population of each inside it. Places count the 2020 census block groups by centre point, so a split is approximate |
| `get_voter_protected(measure_year?, measure_number?, section?, amended_since?, limit?)` | the sections Legislative Council's Proposition 105 table lists as voter-protected, each with its measure (`election`, `proposition`, `kind` initiative or referendum, `subject`, `fund`) and `later_action`: the acts or later measures that changed it since, each with its citation, what it did and `act_id`; by measure (`measure_year`, `measure_number`) or `section`; `amended_since` (a year) keeps the later actions from that year on. Council's list as of its date (`voter_protected`); an amendment may have changed parts the voters did not enact, so needed no three-fourths vote |
| `get_appropriations(agency?, fiscal_year?, year?, chapter?, name?, code?, linked_only?, limit?, session?, act_id?, agency_key?, by_year?, offset?)` | the lines of GAO's Annual Financial Report (FY2002–2025; Legal Budgetary Basis): each appropriation's carry-in, general and capital outlay appropriations, supplementals, net, expenditures, lapsed and carry-out, as printed, and in `acts` the act section that made it where one prints its amount and names its agency (`budgetary_basis`, `appropriation_link`, `missing_years`) |
| `get_executive_budget(agency?, fiscal_year?, table?, kind?, name?, limit?, agency_key?, offset?)` | the Governor's Executive Budget agency tables (OSPB's agency detail books, FY2008–2027 with gaps), in thousands: each program, appropriated fund, expenditure object or special line with the `recommendation`, the `appropriation` and the `actual`, each with the book it came from (`from`). (`budgetary_basis`). A word in `agency` that matches several agencies raises `ambiguous` with their keys. An agency-year whose agency split off, merged or was renamed carries `reorganisation` (kind, act, note): DES/Child Safety FY2015, Radiation Regulatory Agency into Health Services FY2018 |
| `get_candidate_filings(year?, election?, office?, district?, party?, kind?, person_id?, limit?, office_group?)` | who filed to run, wrote in or withdrew, by race (the Secretary of State's candidate lists, 1998–2026, none for 2016): office, party, candidate, kind, status and dates, and the person where linked. A list is a snapshot before the vote; who won is `get_election_results`. A `district` alone matches legislative and congressional districts of that number; `office_group` ("legislature", "congress") keeps one map |
| `get_amendments(bill?, year_or_slug?, chamber?, strike_everything?, section?, text?, max_chars?, limit?, newest_first?, offset?, status?, changes_only?)` | the amendments azleg.gov posted for a bill (1997 on), adopted or proposed (`status`): chamber, committee or floor sponsor, strike-everything or not, the A.R.S. sections named, the act it became, the text; adopted is not enacted; `changes_only` keeps the sections the amendment's text says it amends, adds or repeals |
| `get_fiscal_notes(bill?, year_or_slug?, text?, max_chars?, limit?)` | the Joint Legislative Budget Committee's fiscal notes for a bill (1997 on): title, sponsor, the stage costed (`status`), the author, whether revised, the act, the text with the estimated impact; JLBC's estimate, not the bill or an appropriation |
| `get_bill_summaries(bill?, year_or_slug?, chamber?, text?, max_chars?, limit?)` | the legislative staff's fact sheets of a bill (1997–2006, as azleg.gov posted them), one for each stage it reached in each chamber, with its date, the bill's title where the sheet prints one (else null), act and text: staff's words, not the bill's |
| `get_bills(year_or_slug, limit?, offset?, outcome?, sponsor?, counts_only?, flag?, bill_files?)` | every bill, resolution and memorial of a session or year, one row each (House then Senate): reference title (a strike-everything amendment's new subject after it, "(now: ...)"), prime sponsor (`person_id`), `outcome` (`enacted` with `act_id`/`chapter`, `filed` for a resolution, `vetoed` whole, else null: none known), `line_item_veto` (`outcome="vetoed"` leaves out line-item vetoes, which `get_vetoes` lists: 2005 has 61 letters, 58 of them bills vetoed whole), and `has_versions`/`has_floor_votes`/`has_fiscal_note`. Lists what the index's sources name (`captured_only`); `flag` "emergency_disputed" or "without_signature" keeps the measures whose act is so flagged, with `without_signature` and `signed_date`. `bill_files=True` (1969-1996) adds each row's `bill_file` (the file's title, sponsors, outcome as read, chapter, signed date, each with its confidence, and `act_check`), a row for each measure only a file names, and coverage by year |
| `get_bill_file(bill, year_or_slug)` | one measure's bill file of 1969-1996 (Arizona Memory's Legislative Bill Files): title, sponsors as printed (prime first), outcome (signed, law without signature, vetoed, filed, failed, held, unknown) with chapter and signed date, and its events (readings, referred, committee reports with code, action and vote, floor votes with tallies, transmitted, the Governor's action), each with `confidence` (high: two readings agree; medium: one OCR reading that passed its test; low) and `source`; `act_check` against the session law, `floor_vote_check` against the journal's roll call. Relay both checks and the confidence |
| `get_bill_versions(bill?, year_or_slug?, section?, limit?)` | a bill's versions as azleg.gov posted them (introduced p, House h, Senate s, conference c engrossed), from Wayback captures: reference title, act head and the A.R.S. sections it names, and `act_id` where it was enacted; by `section`, the bills that proposed changing it, enacted or not (a strike-everything amendment shows as a new act head under the old title). Captured versions only (`captured_only`) |
| `get_opinions(number?, section?, year_from?, year_to?, query?, limit?, include_text?, max_chars?)` | the Attorney General's opinions, one row each: azag.gov's (1998 on, with the requests its latest crawled list shows pending) and the Arizona Memory Project's scans (dated from 1894, read by OCR, `confidence` its mean); by number ("I24-013"; no "I" before 1980: "62-1-L"; a request "R24-020"), by an A.R.S. section its text cites (`cites`; before 1956 the 1939 Code's, `code1939_cites`, asked for as "AC1939 38-502"; a cite dated before the act that put today's section under the number, by an add, a renumbering or its title's replacement, is kept but marked: `cites_earlier_section` says in words it cites an earlier section that had this number, `cites_of_earlier_sections` lists such numbers), by years or by words; `status` issued, withdrawn or pending; `also_at` the links of other Arizona Memory items holding the same letter (a second scan, folded into this row); the text with `include_text`, both sources', cut at `max_chars`, and `query` searches every opinion's text (`rights` is the source's own label, Arizona Memory's "in copyright"; `rights_basis` why the text is given: public domain under the government edicts doctrine); machine-read text has an `ocr_text` caveat with its confidence and the pages read under 70: check the scan before quoting. Advice, not law: a cite is a mention, not a holding (`opinion_advisory`) |
| `get_scheduled_repeals(date_from?, date_to?, title?, limit?)` | the sections set to be repealed, by date, from Legislative Council's Statutory Delayed Repeals (every section of a chapter or article it lists too), and those whose newest text prints "(Rpld. 1/1/27)" or "(Conditionally Rpld.)" under the heading with no Council row (`source` "printed in the heading", read from that `compilation_year`); `changed_since` and `undone_by` name later acts that may have moved or undone a date; Council's list is as of its edition |
| `get_ballot_measures(year_or_slug?, number?, include_pamphlet?, max_chars?)` | ballot propositions with their statewide yes and no votes, from the canvass a session's volume prints (the election before it; a year matches the election's year too, `matched_on` says which), gaps filled from the Secretary of State's official canvass and Legislative Council's election results memo (`votes_source` says which); `act` is the measure's own text and changes (`get_act(..., chapter="PROP-N")`), `referred_by` the resolution that put it on the ballot; a measure of an election not yet canvassed has the unofficial count so far (`status` "unofficial", `as_of`, `passed` null): never say it passed or failed; `include_pamphlet` adds each measure's `pamphlet` block from the publicity pamphlet (titles, Council's analysis summary, arguments for and against counted, pages of each part, link; `sections_from_pamphlet` where the act lists no changes) and the measure's own text (`text`, cut at `max_chars`: the law put to the voters); the analysis and arguments are held back (`text_not_released`) |
| `get_pamphlet(year, number?, part?, max_chars?, language?)` | the Secretary of State's initiative and referendum publicity pamphlets of an election ("2006", "1950 Special"; English 1912-2024, Spanish 1980 on with `language="es"`): without `number` each pamphlet and the measures it presents; with it the measure's official and descriptive titles, the parts with their pages (`part`: official_title, descriptive_title, text, analysis, fiscal_impact, council_arguments_for, council_arguments_against, arguments_for, arguments_against, ballot_format, or sections), the A.R.S. sections its printed text adds, amends or repeals (`sections`, from the pamphlet, not the Session Laws) and its ballot measure and act. Arizona Memory labels the scans in copyright, but the measure's own text is the law put to the voters: the English pamphlet's text part and its sections' text are given (`text_released_parts` ["text"]); the analysis, fiscal impact, arguments, ballot format and Spanish pamphlets are facts and a link only (`text_not_released`); a count of arguments can be low (`parser_recall`) |
| `coverage(detail?, year?, session?, recesses?, timeline?, summary?)` | what the index actually holds: a summary per compilation year and of the sessions (exceptions listed), with `spans` (each part's first and last year and its gaps) and `build` (the build's headline counts); `detail=true` gives everything; `year` adds that year's per-title counts, `session` full session rows; `summary=false` with `session` gives those rows alone; `recesses=true` adds a full row's long recesses (1927's regular session), an empty list where none is recorded (not known to be none); `timeline=true` with `session` adds each date's floor roll calls by chamber, vetoes and acts signed, and which of the three the session holds at all |

Wherever an act appears (an event, a search hit, a citation) it carries `subject`,
the short subject from its title; use it to name the act in prose.

Section numbers may be given as `13-3601`, `13-3601.01` or `A.R.S. § 13-3601`.
Bills as `HB2689`, `H.B. 2689` or `House Bill 2689`. Session slugs look like
`56th-legislature-1st-regular-session`.

## How to read a result

Every result is `{result, coverage, caveats}`. Read `caveats` before
`result` and relay them; the codes are fixed and explained in
[references/caveats.md](references/caveats.md). The rules that matter most:

1. **A snapshot is evidence for its own year only.** `coverage.chosen_compilation_year`
   and `coverage.capture` say which compilation and capture the text came
   from. If `snapshot_gap` is present, give the snapshot's year and list the
   acts the caveat names: with acts (or `sessions` or `parser_recall`), the
   text as of the requested date is not known; with neither, it is probably
   unchanged but unconfirmed. Never present an older snapshot as the law of a
   later date.
2. **Partial coverage is normal.** How much of the statutes a compilation
   year holds varies widely: some years have most titles nearly whole, others
   only a few hundred sections. Call `coverage(year=…)` rather than assume. A missing section is not a repealed
   section unless `get_section_history` shows a repeal. Use
   `coverage.title_completeness` and say "not captured" when that is what
   the data shows.
3. **Effective dates can be uncertain.** When an event's `uncertain` (an act's
   `effective_uncertain`, a change row's `eff_uncertain`) is set, quote the clause from the
   event or act instead of a date. Read `effective_kind` before `effective`: "conditional"
   means the change waits on its condition (an election, another bill). Where such an event
   has an `effective`, it is the earliest it could take effect: say "not before <date>, and
   only if <the clause's condition>", never "effective <date>". Where `effective` is null,
   quote the clause and say the index cannot date the change. `condition_met` says how a
   condition was met (a date shown with it is firm; where none is shown, the condition was
   met but the index has no date); `condition_failed` marks a change that never took effect.
   An event with `effective_kind` "rejected" is a change the voters rejected (a referred act
   or a ballot measure, initiatives included): it never took effect, and the
   `referendum_rejected` caveat names it.
   A session that has not adjourned has no general effective date yet (`sine_die_note` on its
   session row). Asked when an act or bill of that session takes effect, say: on the general
   effective date, the 91st day after the session adjourns, unless the act has an emergency clause
   (in force when the Governor signs it, or when it otherwise becomes law) or states its own date;
   the session has not adjourned, so that day is not known yet. Never give a day from an earlier
   session's calendar.
4. **Act text is OCR.** Quote it sparingly, cite the chapter and page, and
   check digits in dollar amounts and section numbers against the page files
   when they matter.
5. **Several versions in one year** (`multiple_versions`) are usually a text
   with a delayed effective date alongside the current one; report both or
   pick with `version=` and say why.
6. **Some changes come from Legislative Council, not the act's OCR.** From
   2005 on the index checks each act against Council's Table of Sections
   Affected. An event whose `basis` says "listed by Legislative Council's
   Table of Sections Affected; not read from the act's text" is one the act
   makes (often a whole chapter repealed or transferred) that the parser
   could not spell out; there is no act text for that section to quote, so
   cite the act and say the listing is Council's. "Legislative Council
   renumbered it" means two acts added one number and Council gave this
   act's section the number it now has.
7. **Voter-protected sections** (`voter_protected`): the legislature may
   amend them only to further the measure's purposes and by three-fourths of
   each house, and may not repeal them. Say so when a user asks about
   changing such a section.
8. **Scheduled repeals** (`scheduled_repeal`): the section sunsets on the
   date given unless a later act moves it. Name the date and the repealing
   act, and mention any act listed under `changed_since`. A
   `conditional_enactment` section is printed but in effect only once its
   condition is met. `get_scheduled_repeals` lists every scheduled repeal by date.
9. **Attorney General opinions** (`opinion_advisory`): advice to the official
   who asked, not law. Name the opinion, its date and the Attorney General,
   say when it is withdrawn, and read the text before saying what it
   concluded: a cite found in it is a mention. Older scans read poorly
   (`ocr_text`, a `confidence` under 80): quote them only after checking the
   scan.

## Coverage of this copy

<!-- coverage:start -->
This is the source copy of the skill; the figures are filled in when a
release is built (`scripts/build_dist.sh`), and the copy published next to
the data carries them. Until then, call the `coverage()` tool.
<!-- coverage:end -->

## Reading the archive without the server

Agents that have the Markdown tree but no server can read the files
directly. The rules above still apply: a file is evidence for its own
capture only.

- Compiled statutes: `ars/<year>/<legislature-session>/title-N/chapter-N/[article-N/]<section>.md`,
  one file per section as compiled in that year; `<section>.v2.md` is an
  alternate text (usually with a delayed effective date). Front matter:
  `compilation_year`, `source` (`live` or `wayback`), `wayback_timestamp`
  or `fetched_at` (the evidence date), `creation_date`, `version`,
  `structure_source`. Each title has a `README.md` listing every section
  the compilation knew, including ones not archived, and each year's
  `README.md` gives archived-versus-listed counts per title: read those
  before treating a missing file as a missing law.
- Session laws: `ars/<year>/<session>/session-laws*/pages/pNNNN.md` is the
  raw OCR of each printed page (`ocr_source`, `ocr_confidence`); the
  faithful record. From 1978 on the acts print in bill form: added words in
  CAPITALS (underlined instead in 1978–82 and 1990–95), deleted words struck
  through. Where the struck words were found
  (`deletions: marked`, `struck_words: N` on the page), page and section
  files show them in place as `~~deleted words~~`. That is rough OCR of
  what the bill removed, not law: leave it out when quoting the act's text.
  `sections/chapter-N/chapter.md` holds an act's heading
  and preamble and `section-N.md` its sections, split by a heuristic
  (`heuristic: true`); from 1995 on the section files carry learned OCR
  word corrections ("attomey" to "attorney", `ocr_fixed: N` counts them)
  that the page files, the raw reading, do not; `chapter_inferred`, `chapter_raw`, `section_raw`,
  `article_inferred` mark places where the heading was reconstructed (a
  repaired number is written into the heading line; the print is kept in
  the `_raw` field), and a `-pNNNN` suffix marks a duplicate number kept
  rather than resolved.
  From 1981 on, `ars/<year>/<session>/chapter-bill-table.md` holds the
  Chapter–Bill and Bill–Chapter tables the volume prints, read again from
  the page images, beside each act heading's bill number. Where both
  tables, or one table and the heading read again, agree against the
  heading (a 3 read as 8 is common), the index takes the table's number;
  an act's `bill_source` says which (`heading`, `tables`,
  `table+reread`, or `table` where the scan lost the heading) and
  `bill_raw` keeps the heading as read. Before 1981 the table of acts
  is the one printed table. From 1962 to 1996,
  `journal-bill-chapters.md` gives the bill each chapter's entry in the
  House and Senate journals' histories of bills names: where the
  journals agree with each other and with one other reading against the
  number chosen, theirs is taken (`journals+table`, `journals+heading`,
  `journals+vlm`).
  Beside it, `members.md` lists the session's legislators as the volume prints them (name, party,
  district, counties, home, a note where one resigned or was appointed, and the `role` of a
  presiding officer, leader or whip, with the chambers' staff under "Officers"; 1975's roster from the
  journals (the volume prints none), no districts before 1967; for a session whose volume is not printed yet, the roster at the front of its House and Senate journals, or before they are posted azleg.gov's member roster as the Wayback Machine captured it (2026, caveat `roster_as_captured`), and `members-departed.md` the members who left during a session that its volume, printed after, no longer lists, from the journals' notes; `leadership.md` the leaders on the House journal's leadership page, 2014 on, filling roles the roster lacks with notes on who stepped down and when), `officials.md` the elected state officials and members of
  Congress, `governor-message.md` the governor's message, `vetoes.md` the veto letters and vetoed
  bills, and `ballot-measures.md` the measures and votes of the election before the session, all
  from the pages' OCR (`ballot-measures-canvass.md` and `ballot-measures-council.md` beside it hold the
  Secretary of State's canvass and Legislative Council's memo, which fill its gaps); `committees.md` holds
  committee rosters from outside the volumes: the Senate journal's printed roster (2007 on) and the
  House's (2009 and 2015-2025), azleg.gov's committee pages as the Wayback Machine captured them, from 2017 the
  members' pages (2025-2026 too), each seat dated by its capture where it has one, and the Senate journal's
  index of senators for the seats the others lack (senators appointed during a session); `get_committees` names
  the members it holds no seat for (`members_without_seats`), and in a second regular session gives a member
  with no captured page or printed roster their first session's seats, marked `carried_from`; the House's seats
  are dated by the Speaker's lasting changes its journal announces (2014 on). `floor-votes.md` holds the floor
  roll calls the Senate (2007 on) and House (2014 on) journals print, names as printed, `bill-sponsors.md` each
  measure's sponsors from the journals' histories of bills, and `sponsors.md` each senator's measures from the
  Senate journal's index of senators, prime sponsor or co-sponsor. `sections-affected.md` (2005 on) is Legislative
  Council's Table of Sections Affected for the session, and `ars/voter-protected.md` Council's
  Proposition 105 table of voter-protected sections. For a session whose volume is not printed yet,
  `session-laws-chaptered-azleg/` holds the acts as azleg.gov's chaptered versions give them (or Wayback
  captures of them, HTML or PDF) and `vetoes-azleg.md` the veto letters azleg.gov posts, read with
  Tesseract. A unit marked `vetoed: true` is a bill the governor vetoed, printed in full
  (1939-1971): not law. The veto letters, subject index and election results are back matter
  (`back_matter` in the volume README) and belong to no act. Names are as read: check a
  spelling against the page before relying on it.
  A volume README's `duplicate_pages` lists pages scanned twice and left
  out of the split. When one printed volume binds a further session, that
  session's acts sit under their own session directory (`numbering_run: 2`
  on each unit, `session_runs` in the volume README); a slug ending in
  `-run-N` means the pages did not name the session.
  Resolutions and memorials live under `hcr-2001/`, `scr-1001/`, `hm-3/`;
  ballot measures under `ballot-…/`, `measure-N/` and `prop-NNN/`; acts
  printed without a chapter number under `hb-N/` and `sb-N/`.
- To find which acts touched a section without the index, grep the
  `sections/` trees for the section number followed by "Arizona Revised
  Statutes, is amended", "is repealed" or "is amended by adding section";
  expect OCR variants of those words.

## Citing

See [references/citing.md](references/citing.md). Short form: statute text
as `A.R.S. § 13-3601 (2003 compilation, captured 2003-10-13)`, acts as
`Laws 2023, ch. 130, § 24 (H.B. 2689)`, always with the source: each result
carries a ready-made `citation` (`capture.citation` on statute text,
`citations` on vetoes, messages, ballot measures and rosters).

## Worked example: trace a section

1. `get_section_history("13-3601")` → snapshot years and events. Note the
   sessions in `coverage.sessions_without_acts`: changes made there are
   invisible to the index.
2. For each event that matters, `get_act(event.year, chapter=event.chapter)`
   → bill, signature date, effective date, the act's other changes. Add
   `act_section=event.act_section` to read the operative text.
3. `diff_section("13-3601", 2003, 2025)` to show what the accumulated changes
   did to the text, if both snapshots exist; otherwise `get_section` for each
   year that does.
4. Write up with dates from the events, hedged where `uncertain`, and with
   an explicit statement of the years no snapshot covers.
