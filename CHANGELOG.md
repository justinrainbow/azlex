# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[Semantic Versioning](https://semver.org/). Data releases in
[azlex-data](https://github.com/justinrainbow/azlex-data) are tagged by
build date and listed there.

## [Unreleased]

### Corrections since 0.1.0

- Arguments a tool does not take: only ASCII digits are offered a number argument ("２０２０" was offered year_from,
  which then refused it), a year-like value is never offered act_id or person_id (id=2020 is more often a year than
  act 2020), and before or after offered year_to, year_from, date_to or date_from now says the argument includes the
  year or day given where the word does not. A whole number too large for the index (amended_since with 40 digits
  failed inside the query) is answered with a plain message naming the argument and the largest number it takes;
  a digit string past that limit is offered no argument that takes a number, and the smallest integer SQLite holds is
  accepted. `get_act` takes a chapter as a number (chapter=1) and, given an act_id with a year, chapter or bill that
  name another act, says it used the act id and not the others (caveat arguments_ignored).
- `get_committee_votes`: a Senate committee's roll call on a bill is given the motion it decided and that motion's
  recommendation where the minutes move an amendment after the bill's do-pass motion. The reader took the last motion
  moved before the roll call, so where the amendment was withdrawn ("Without objection, Senator Martin withdrew his
  proposed 4-page strike-everything amendment"), failed on a division or a count of hands, failed by its mover's name
  ("Senator Aboud's motion FAILED by voice vote"), or had its own roll call first, the bill's vote was filed under the
  amendment's motion with no recommendation. It now also reads the roll call's own words ("Senator Huppenthal's motion
  CARRIED", "The original Gould motion CARRIED", "called for a roll call vote on the motion to return HB 2250"), an
  amendment's own roll call asked for after its voice vote, and 2019's "Senator Livingston recommended that the
  Committee return ..." as a motion. Of the 28,736 roll calls read from minutes, 177 change and none is added or lost;
  no outcome, count, date or committee changes:
  - 32 gain a recommendation: 17 of the 60 votes v2026.12.08 filed under an amendment's motion without one (2016 HB
    2250, Senate Appropriations, March 1, now DP 8-0-0; the other 43 are the amendment's own roll call and keep it), 13
    of the 2000 Senate Appropriations roll call of March 10 on 13 bills, whose motion prints none, from the DP the
    minutes' table records for each, 2006 HB 2873 and 2019 SB 1469;
  - 2 amendments' own roll calls lose the bill's recommendation they had been given: 2019 HB 2013 (Water and
    Agriculture, March 7, the Mendez amendment, 3-4-0, which had DP and the bill's 7-0-0 the amendment's motion) and
    2021 HB 2035 (Health and Human Services, May 13, the Barto strike-everything amendment, 5-3-0);
  - 2 change bill: 2004 Senate Commerce's 5-4-0 of March 3 is SB 1226's, upon reconsideration, not SB 1370's, and the
    2011 House Appropriations roll call of March 31 on the Tovar amendment, 3-9-0-1, is SB 1616's (it had none);
  - 33 more take their own bill's motion and mover in place of another bill's or an amendment's, 29 of them 2019 Senate
    Finance, Commerce and Appropriations votes moved by "recommended" (12 lose the note "the motion names ..."); the
    other 108 lose words from the motion's text that belonged to the next motion ("Senator Harper" before "The motion
    CARRIED") or to a withdrawal.
- `get_committees`: a senator's one-day stand-in seat is no longer listed among a committee's members. azleg.gov
  member pages print it as "( until 03-13-2024 )" and the index kept it as a seat held until that day, so 2024's
  Senate Health and Human Services listed Anna Hernandez, who sat on it for March 12 only, in Senator Gonzales's
  place. The Senate journal's announcements of the President's appointments are now read for stand-ins ("temporarily
  appointed", "to temporarily replace Senator ...", "for today", or one named day: "appointed to the Committee on
  Appropriations for Thursday, June 13, 2024"; a list "until January 28, 2022"), and a member page's dated seat
  matching one, by senator, committee and its last day or the day after, is dropped, as the journals' own rosters
  leave stand-ins out. 58 of the 179 dated seats go, all the Senate's: 2019 1, 2020 1, 2022 2, 2023 19, 2024 35. A
  dated seat that ended before its session convened is dropped too: 15 of 2022's Senate seats, a 2021 seat a member
  page still printed (Senator Navarrete's "member until 2021-08-10", the day he resigned; Senators Engel, Peshlakai,
  Ugenti-Rita and Gray; Senators Rios and Leach on Ethics until 2022-01-09). A seat ending on the first day stays (the
  Speaker's changes that day). Where the 1st regular session's row of such a seat had no end date, it takes the dropped
  one's (Senator Peshlakai's three seats until 2021-12-22, Senator Gray's Appropriations seat until 2022-01-05, Senators
  Rios's and Leach's Ethics seats until 2022-01-09). A Senate seat dated from the day the senator was appointed back
  after a stand-in replaced them ("member from 2022-01-31" for Senator Mesnard on Finance, read from the Senate index's
  "appointed January 31, 2022" after Senator Gray stood in for him on January 25) is held from the session's start:
  2 of the 98 "member from" seats (Senator Mesnard's Finance and Government seats, both on the opening roster). No
  other seat changes; the House's dated seats are the Speaker's lasting changes and resignations and stay.
- Seven printed pages the split took for second scans of the page before them are read: each opens like the page
  before it (an act amending a section a second time, a proclamation repeating one), but prints the next page number
  and matches it line by line at 0.62 or less. A page's printed number is now read at either end of the footer ("572
  Additions are indicated by UPPER CASE; deletions by strikeout") on its last five lines, and a number alone only on
  its first or last line, not as a list number or a date's year. Over all 267 volumes only these seven pages change;
  the 17 other pages left out are rescans and stay out. What returns:
  - 2003 ch. 132 sec. 2, the second amendment of 38-738, effective from and after June 30, 2004: `get_section_history`
    for 38-738 gains that change, and sec. 1's takes the act's general date;
  - the section numbers of changes held without one: 2007 ch. 219 sec. 3 (28-3319), 2016 ch. 372 sec. 21 (35-903),
    2011 ch. 83 secs. 4 and 5 (5-559, 12-284.03), 1996 7th special ch. 6 sec. 6 (9-500.04), and their sections' text,
    which had run on into the section before;
  - 2008 ch. 77 sec. 3, which makes sec. 2's change to 41-2124.01 conditional, and ch. 77's approval date read from
    its page; ch. 78's title, and its chapter and bill read from its heading;
  - the act sections of 2003 ch. 132, 2007 ch. 219, 2008 chs. 77 and 78, 2011 ch. 83, 2016 ch. 372 and 1996 7th
    special ch. 6 hold 7 more units; four changes Council's table lists are read from the page rather than taken from
    the table.
- The 2026 chaptered acts that amend an earlier session law now hold the amended section's text in the amending
  section ("Sec. 9. Laws 2008, chapter 243, section 6 ... is amended to read:" and the section it quotes); the quoted
  section's own heading ("Sec. 6.") had opened a unit of that number, which replaced the act's own section 6 or added
  one it does not have. 25 sections of eight acts change (2025 ch. 244; 2026 chs. 126, 128, 130, 131, 134, 137, 209);
  2026 ch. 128 loses three sections it never had (22, 29, 33). With the amending sections read:
  - the five delayed repeals a 2026 act moved are superseded in `get_scheduled_repeals`, `get_section` and
    `get_section_history`, with the act's new date and the act in `date_source`: 41-608.04 and 43-1086 (January 1,
    2032), 45-118 (April 1, 2031), 45-615.01 (April 1, 2033), 42-1009 (January 1, 2032);
  - 2026 ch. 209 is a general act effective September 12, 2026, not a conditional one: the conditional enactment its
    sections showed is Laws 2021 ch. 27 sec. 9's, which the act amends;
  - the low-confidence mentions the misplaced text gave (41-608.04, 43-1086, 45-118 and 42-1009) are gone; eight
    changes that had no act section number have one (2025 ch. 244 sec. 1; 2026 ch. 128 secs. 8 and 9, ch. 131 sec. 2,
    ch. 134 sec. 6, ch. 137 sec. 3, ch. 209 secs. 3 and 9), among them ch. 137's amendment of Laws 2022 ch. 321 sec. 3
    that moves 42-1009's repeal.

## [0.1.1] - not yet released

The package only: the server and `fetch-data`. The index it reads is unchanged; the data corrections above come
with the next data release.

### Fixed

- Tool calls sent at once all answer, and answer right. The server ran each call on a worker thread over its one
  database connection, so calls sent at once failed with "Error executing tool" (`sqlite3.InterfaceError`), about one
  in twenty of those that answered was silently wrong (a section reported not found, two sections under one number
  merged, events missing or mismatched), and a search overlapping another call could stop the server answering at
  all. `get_section_history` sent at once over stdio to 0.1.0 as published, against v2026.12.08, in 85 runs of 8 or 32
  calls: 942 of 1,280 failed, and 17 of the 338 that answered (in 16 runs) differed from the same call made alone. 8
  or 32 calls with a search among them: no answer at all in 13 runs of 13, the search's SQL function waiting for
  Python while holding the connection, and another call holding Python while waiting for the connection. Calls made
  one at a time were always right. Calls now take turns on the connection: the same calls sent at once answer exactly
  as one at a time and take as long (a connection per thread was four times slower), and the searches did not stop
  the server in 30 runs. `scripts/smoke_wheel.py` sends 32 calls, searches among them, at once to the installed
  `azlex-mcp`, fails if any is unanswered after 60 seconds, and finds the tools from the server's own list.
- `fetch-data` removes the unfinished downloads (`.azlex.sqlite.*.part`, each up to the index's size) a killed run
  left in the data folder, saying how much it freed; one written in the last ten minutes is left, as another run may
  be writing it. A download writes each read as it arrives, so a slow one's file is never taken for a killed one's,
  and a file removed under a running download is said in a sentence.
- The server closes its index when it exits: Python 3.13 and later warned `ResourceWarning: unclosed database`.
- `get_section_history`: whether a whole title's repeal ended a section reads the section's earlier changes in a fixed
  order (year, effective date, act, act section), not in the order SQLite returns them, and a repeal of one version
  ("as amended by Laws ...") is not taken for the section already gone (15-102 keeps 1981 ch. 1's repeal of Title 15,
  after 1980's repeals of its 1979 ch. 185 version). No answer changes on v2026.12.08.
- An argument a tool does not take is said, not dropped silently. `get_act(year=2025, chapter="1")` answered "Give a
  year or session" as if no year were given, and `get_scheduled_repeals(before=...)` returned the whole list: each
  answer is the same as before, with an `argument_ignored` caveat naming the argument, the tool's own argument that
  may have been meant (`year_or_slug`, `date_to`), only one whose type takes the value given (a word is never sent to
  a yes-or-no or number argument; digits such as "2020" may go to a year), and the arguments the tool takes. A call that fails anyway
  (`get_section(citation=...)`, `section` missing) adds the same sentence to its error. `search`'s description gives a
  quoted phrase as an example.

### Release tooling

- `scripts/restage_skill.py` writes the skill zip's folder entries and file modes as `stage_release.sh` does;
  `scripts/smoke_wheel.py` calls every tool over stdio through the installed `azlex-mcp`, as a client does (its
  `get_person` call had been given no person), and fails on an error, an ignored argument or a warning at the
  server's exit.

## [0.1.0] - 2026-12-08

The first public release: the `azlex-mcp` package on PyPI and the data release v2026.12.08 in
[azlex-data](https://github.com/justinrainbow/azlex-data). Nothing was released before it. The sections below
record how the pre-release builds changed, newest first, by what a client sees; all of it is in 0.1.0.

### Since 2026-11-23, by what a client sees

- The `scheduled_repeal` caveat no longer states a date as fact where a later act changed the session-law section that
  sets it and no act read gives another date: it says the date is the one Legislative Council's list gives, that the
  later act changed the section so the date may no longer hold, and quotes the newest compilation's dated "(Rpld.
  ...)" heading note where there is one (5 sections on the 2026-12-08 index: 41-608.04, 43-1086, 45-118 and 42-1009
  with the note, 45-615.01 without). No other output changed: get_section, get_section_history and
  get_scheduled_repeals were compared before and after for every section.
- `get_section_history` raises the new caveat `repealed_but_compiled` where the history's last change is a repeal and
  compilations of a year after it took effect still hold the section (246 sections on the 2026-12-08 index, among them
  15-751 to 15-754 and the same-date repeal-and-enactment sections the release notes name). It names three causes: an
  enactment on the repeal's date listed before it, a later act that put a delayed repeal off or cancelled it (15-1639,
  41-1512), or an enactment missing from the history. Don't call such a section repealed. No other output of the tool
  changed: every section's history on that index was compared before and after.
- `get_act` with `act_section` the index does not hold now says "The index holds no section N of this act" (it said
  the act has none), and where N falls between sections it holds, that the section may be on a page the split left
  out or misread; for a measure or resolution it says instead that its units can carry the numbers of the sections it
  amends, so a number between them need not be missing (1976 SCR 1009 holds 3, 5 and 6).
- Acts whose effective clause is Ariz. Const. art. IX, sec. 22's two-thirds requirement (Proposition 108; 132, 1993-2025)
  carry `enactment_requirement`, on get_act's act and on the events of get_section, get_section_history and
  diff_section that show the act's kind as "emergency", with the caveat `enactment_requirement`: they took effect on
  signature, as `effective_kind` "emergency" says, but the act as enacted prints no emergency clause (a version of
  the bill before amendment may have carried one). The key is added only there; no
  other value changes. Their 2003-2008 roll calls no longer take an emergency mark from the act (24 votes).
- The project is renamed **azlex** (2026-12-07). The package and its command are `azlex-mcp` (`uvx azlex-mcp`,
  `azlex-mcp fetch-data`), the server's name `azlex`, the registry name `ai.azlex/azlex`, the plugin and marketplace
  `azlex` (`/plugin install azlex@azlex`), the skill `azlex-statutes` (`azlex-statutes-skill.zip`), the coverage
  resource `azlex://coverage`, the index file `azlex.sqlite`, and the data repository `justinrainbow/azlex-data`.
  Every `AZLEG_*` environment variable is now `AZLEX_*` (`AZLEX_DB`, `AZLEX_DATA_DIR`, …), with no fallback to the old
  names, and `fetch-data`'s default folder is the per-user data folder's `azlex` (on macOS `~/Library/Application
  Support/azlex`): an index fetched under the old name is not found there, so fetch again or point `AZLEX_DB` at it.
  The tools' names, their arguments and the rows they return did not change: a build from the renamed tree matched
  the build before it in every row of every table, differing only in the build time, the schema's comments that name
  a module, and the manifest's artifact name. Names that mean the Legislature's website (azleg.gov) keep them.
- Election results: two candidates a canvass's text layer prints are read (the 2016 general's Republican for U.S.
  Representative district 1, Paul Babeu, whose code the text layer misprints "(REf')": a misprinted code is read as
  the one code the page prints that it is a letter from; the 2010 general's Ted Downing, State Senator district 28,
  labelled "(NONPARTISAN & INDEPENDENT)"); a label naming a party is the party's even when it holds "independent";
  and the 1996 presidential preference canvass's vote by congressional district is no longer listed as 20 races of
  its own (one district's share of the statewide race).
- `fetch-data` takes a manifest of real size: it refused any over 64 KiB, and a release's is about 100 KB (the
  build's stats and a row per session), so the first fetch of a release would have failed. The cap is now 4 MiB, and
  `scripts/stage_release.sh` refuses to stage a manifest `fetch-data` would refuse. It says when the sha256 matched,
  says a running server picks up a new index only when there is one, names the folder it can't write to, and says
  when a manifest has no sha256.
- A conditional-enactment clause naming act sections as "§ N of this act" ("The provisions of § 10 of this act shall
  not become effective unless the Constitution of Arizona is amended ...", 1978 ch. 213; "§§ 27, 28 and 29", 1980 ch.
  246) holds only those sections; the rest of the act takes its own date, the stated one where the act states one
  (1978 ch. 213: from and after December 31, 1978) and otherwise the session's general effective date. Before, the
  whole act showed as waiting on the condition (11 acts, 1978-1982; in 1980 ch. 38 only 37-909, "as added by § 2 of
  this act", still waits). A condition on the whole act (1979 ch. 209's preclearance) still holds it.
- A delayed repeal keeps its own date when a retroactivity clause names its act section (2007 ch. 222, 2008 ch. 243,
  2012 ch. 66); a sentence naming sections and a date that dates nothing ("shall not be cited ... in effect before
  October 1, 2005", 2005 ch. 116; "Before October 1, 2005 ... each employer ... shall notify", 2005 ch. 311) leaves
  the sections on the act's date.
- A statute an act amends in two versions, the current one and one with a delayed date, gives each version Legislative
  Council's effective date for it, where Council lists the two apart: the version Council marks G takes the session's
  general effective date, the other its date. Each pair is matched positively (Council's act section, its note against
  the row's amending words, the action, or the one row amending the act's own earlier version), never by position;
  pairs that cannot be matched are left as they were and logged, and a reviewed row is never changed. Before, the
  delayed date sat on both rows, so the ordinary amendment showed as taking effect years late (2005 ch. 273, 2011 ch.
  281, 2008 ch. 290 and others).
- An effective date given by the act's own session's general effective date is computed from it, and the row's basis
  says so: "from and after the last day of the month of the general effective date of the fifty-second legislature,
  first regular session" (2015 ch. 6, 2014 ch. 7; "for taxable periods beginning ...", 2016 chs. 171 and 232, 2018
  ch. 338) is the first of the next month; "one year from and after the general effective date" (2018 ch. 287) is the
  day after its anniversary, as Legislative Council lists them. A "Notwithstanding subsection A ..." sentence with no
  date no longer wipes subsection A's date (2004 ch. 274: 15-2031 from and after June 30, 2005).
- Section histories of the titles repealed and enacted anew (1978 ch. 213, title 43; 1979 ch. 209, title 16; 1981
  ch. 1, title 15; 1995 ch. 132, titles 2, 18 and 28): an amendment to the old section is no longer joined to the new
  section of the same number. The act's repeal of the whole title, where its own title states it, parts the earlier
  section at the add, still subject to the heading check (the old section's last printed heading against the first
  snapshot after the add): this change moved the earlier section's acts under `reused_number_eras` for 212 sections
  (the release notes give the count over every section), and
  `reuse_shown_by` can say "printed and snapshot headings". An amendment "as added by" an add of its own year goes
  with the new section (15-1061, 15-1071 and 16-926 among 10 sections; an amendment of a later year does not). A repeal of one version of a section ("as
  added by Laws 1995, chapter 132") parts the history only where the headings show a new section, never on the order
  of events alone, so 15-802, 28-5709 and 49-480 are one history again. The old section's heading may come from an
  act in force before the recodification took effect: 28-965 ("Fuel tank caps" before 1995 ch. 132 and after) is one
  history. `get_section` is unchanged for all of them.
- The section page lists the earlier sections that held a number ("The earlier section numbered § 15-817"), each with
  its acts and how it is told apart, and its finding counts from the act that added the number again: 15-1061 reads
  "Added by Laws 1997, ch. 4 and amended by Laws 1997, ch. 266", not "Laws 1981, ch. 1 names it for repeal". A
  section repealed and enacted anew by one act on one day is not "named for repeal" (15-802: "Added by Laws 1993, ch.
  83 and amended by 12 acts since"). Caveats give their dates in words ("Sep 21, 2006").
- With no index where the server looks, every tool says "index not found at <path>." and how to get one: download it
  with `azlex-mcp fetch-data` (or `uvx azlex-mcp fetch-data`), or point `--db` or `AZLEX_DB` at an index you have; in
  a checkout, `scripts/build_dist.sh` builds one. An unreadable index says to download it again or check `--db` and
  `AZLEX_DB`. The web app's error page says the same.
- The skill's coverage section (`azlex-statutes-skill.zip`) no longer says a crawl may still be running: its figures
  are from the build the skill was published with, and `coverage()` gives those of the index you have.
- `get_section` for a section no snapshot holds, added and later repealed by one act, says so: "...was added by Laws
  2006, ch. 358, § 1, effective 2006-09-21; the same act repealed it from 2011-07-01" (47 sections).
- Election results from the canvasses' text layers (2000-2016) keep the candidates marked with a label longer than a
  party code: a write-in, an independent (now IND), one nominated under their own name, a party's name. 39 rows are
  added (16 in 2006, 18 in 2010), each summing to its total. The 1974-1980 canvasses' "U. S. REPRESENTATIVE, DIST. NO.
  1" races are the U.S. House: 34 rows two readers had settled are added. A row whose candidate no reader made out
  and whose party is unread too is left out (1990's "(?) ?").
- `get_election_results` names each district race of a general or primary that the index holds no candidates for
  (`coverage.districts_lacking`, `complete_covers`; the 1994 General holds U.S. House districts 1 and 4 only), and
  says of each race resting on OCR alone that candidates may be missing from it (2018 Primary, State Senator
  district 14: five printed, two held). 1974's State Treasurer race names Herbert J. Vogt beside Bart Fleming's row.
- The Reform Party printed in full ("(REFORM PARTY)", 2006) takes `party_code` RPA, the code the 1996-2000 canvasses
  give it (four rows; `party` stays as printed).
- Member changes: a resolution on a member's death is no longer read as a seat filled (a 1965 Senate row naming
  Charles W. Sechrist as a successor is gone; the change is the House's, Harold L. Huffer for Sechrist), and Doug
  Quelland's 2010 departure is `how` "other", removed from office, not "resigned" (a reviewed correction). The 1938
  change's leaver is "Vernon G. Davis", as the journal prints him, not "Vernon G. Davis (Speaker)".
- `docs/data-release/ACCURACY.md` adds the audits of December 7: legislators' names and seats, service histories and
  roles (215 member rows each, drawn with seed 1207), ballot measures (68 rows, 265 facts), election rows 1967-1996
  and from 1997, and every row of `member_changes` (487 facts, the two errors above). The register holds 3,115 facts.
- `diff_section` says when the newer copy was captured before an act changing the section took effect: "The 1999
  text of 28-3154 was captured on 1999-11-11, before Laws 1999, ch. 14 took effect (2000-01-01), so it does not show
  what that act changed, and this diff leaves it out." Only acts in force before the next year's general effective
  date count, and only where the newer year holds one copy.
- 30 compilation sections of 1999-2001 had the title's digits run onto their number ("13-20113", heading "-201.
  Requirements for criminal liability"; 49-191.02 held as a third version of 49-191). The index takes the number
  from the page's address where the heading's rest of the number confirms it, so `get_title(13, 1999)` lists 13-201
  and 13-302 and the 27 false numbers are gone. No act's events change.
- `get_appropriations(by_year=True)` keeps to `fiscal_year` (it returned every year's Executive Budget actual). An
  agency printed without its code in some years ("WATER RESOURCES", 2002-2005) is that agency's: an `agency_key`
  lookup takes those lines too, as the name search did, and `coverage.printed_under_another_key` names the second
  key (Water Resources, Court of Appeals, Rangers' Pension, Commission on Uniform State Laws).
- Committee seats with no committee ID (committees of reference, joint, ad hoc and study committees, councils and
  boards) are listed alike on every session's member page of a legislature, as the member holds them on the day of
  the capture. They are now taken only from a page captured while their session was current: 2025's captures of
  the 56th's pages had put a senator of 2024 on House committees of reference. 177 such seats leave 2023's roster
  and 163 leave 2024's; 2023 has no committee of reference left, and `get_committees` asked for one says why.
- `get_executive_budget`: the FY2019 and FY2021 books print the Department of Water Resources' pages twice, and the
  second copy (159 and 191 rows) is no longer held, so its lines no longer add up twice. A table whose lines, as
  read, add to less or more than the book's printed Agency Total says so with both figures ("the lines read add to
  10,169.5; the book's total for the agency is 15,794.7"): 106 of the 19,536 table columns with a total. The Agency
  Total row stays as printed.
- A section's history and `get_act` show the act's own sentence beside an `applies_from` date taken from the act
  (`applies_from_clause`: its text, act section and page), where the event shows no clause of its own: "The
  provisions of this act shall become effective retroactive to from and after December 31, 1977." for 1978 ch. 50.
  `effective_kind` is unchanged.
- `get_ballot_measures`: the 2024 and 2026 generals' measures, whose votes and wording come from the Secretary of
  State's canvass file, give `description_source` "ballot wording (Secretary of State's canvass)", not "printed
  results (OCR)".
- A retroactive date the OCR mangled ("LAly 1, 1988", "Fuly 1,;1997", "June 30," with the year lost) is read from the
  two vision-model readings of the Retroactivity clause's page, on the same terms as an effective date; a retroactive
  date more than a year after the session's general effective date is a misread year ("July 1, 1998" in a 1993 act)
  and is not taken, so the readings give it. "Except as provided in subsection B of this section, this act applies
  retroactively to ..." dates the act back (2021 ch. 413, 2004 ch. 278). A sentence under a Retroactivity heading that
  dates sections ahead ("Section 3 of this act is effective from and after September 30, 1987", 1987 ch. 352) is
  stated, not retroactive. A date "subject to" the section holding the act's condition is uncertain (1985 ch. 304).
- Two vision-model readers that agree on an effective clause correct one act section the OCR misread in its list, by
  one confusable digit: 1977 ch. 174's "sections 2, 3, 5 and 7" is 2, 3, 6 and 7 as the page prints, so sec. 6's
  changes take 1979-01-01 with secs. 2, 3 and 7, and sec. 5's take the act's date; the basis says so.
- A sentence dating the whole act back ("This act shall become effective retroactive from and after January 1, 1974")
  is the act's retroactivity whatever its heading: the act keeps its general effective date and `applies_from` takes the
  sentence's date, as under an "Effective date; retroactivity" heading already. 14 acts that read the sentence as their
  stated date (1974 chs. 63, 72, 165; 1975 ch. 90; 1977 ch. 18; 1978 chs. 50, 123; 1982 ch. 209; 1991 ch. 181; 1992
  chs. 29, 96, 221; 2006 ch. 262; 2010 ch. 292) now do so, and 1943 ch. 50, an emergency act "effective retroactively
  as of July 13, 1942", gains that `applies_from`. A retroactive sentence dated after the general date is left as read.
- An effective date the OCR mangled in an act's effective-date clause ("October 1, 976", "duly 1, 1977", "June 30,"
  with the year lost) is read from the two vision-model readings of the clause's page, where both readers give the same
  date and the OCR's clause agrees in what it still shows (the same sections named, the same month and day where
  legible); the clause becomes the readers' sentence and the row's basis says the date was read by the two. 1985 ch.
  313's "June 30," is 1987, not the session's year.
- A retroactivity sentence whose only date is a deadline it names ("applies retroactively to any districts for which
  the city or town council has not adopted a boundary map by January 1, 2016", 2016 ch. 9) gives the act no
  `applies_from`.
- A publicity pamphlet's measure text is released only where it is verified as the measure's own law: begun right
  under the measure's number, or under an official title naming the measure's act in the index. Commentary run into
  it under a heading the scan lost (Council's analysis, "(In compliance with A.R.S. section 19-124)", arguments, the
  pamphlet's index) is cut where it begins, and a text still carrying any is held back whole, said in a
  `text_not_released` caveat. 2010's guide, whose texts head their pages with no number, gave each measure the next
  one's text (Prop 106 carried 107's, 301 302's); each now has its own. A page headed by two numbers (1988's
  "Proposition 100 / Proposition 101") changes measure at the second one's own heading, so 1988's Prop 101 has its
  own title and text, not Prop 100's and an argument for it. 484 texts are released (511 before: 140 cut or
  corrected, 5 new, 32 held back); every one is listed in `data/review/pamphlet_enacted_text.tsv`.
- Acts' approval dates are read against the other records of the signing. The Session Laws' OCR reads a printed 3
  as 8 (Laws 1983, ch. 112: "April 18" over a filing on April 13, its bill files reporting 04/13). A day ending in
  8 is now the day ending in 3 where the act's own filing line or its bill file gives that day: 146 acts (86 by the
  filing line, 60 by the bill file; 44 of them 1992's last acts, "July 18" after the Governor's July 13 deadline),
  with 35 emergency measures' effective dates moving with them. `signed_date_printed` keeps the printed date and
  `signed_source` names the record. Nothing else is guessed: 34 acts whose printed approval falls after their filing
  or after the last day the Governor could act (ten days after adjournment, Sundays excepted) keep it, with the new
  `signed_note` and a `signed_uncertain` caveat in `get_act` saying why; their emergency dates are marked uncertain.
  Every changed act is listed in `data/review/acts_signed_dates_2026-12-06.tsv`.
- Words dating sections by number "as amended by this act" (or "as added by") date the act's amendments of them, not
  its repeal of the same numbers in another act section: 2001 ch. 22's delayed repeal of 41-1505, 41-1505.11, 41-1512
  and 41-1518 keeps its own date, from and after September 30, 2002, beside the list dating their amendments from
  December 31, 2001. Words naming the repeal ("... and repealed by this act", 2020 ch. 78) still date it.
- A list whose lead-in gives the date dates its items: "D. The following are effective on October 1, 1989: 1. Sections
  11-291 and 11-293 ... 2. ..." (1988 ch. 302), a lead-in in any lettered subsection (1999 ch. 262, 2001 chs. 22 and
  325) or naming no "sections" ("The following are effective from and after December 31, 2023:", 2022 ch. 352). A
  lead-in naming another act's condition (2006 ch. 114) or "the earlier of" a date and an event (1991 ch. 75, 2004
  ch. 273) makes its sections conditional. Each item was stated with no date before.
- A section "not effective until" an event, with the verb left out ("is not effective until thirty days after the
  date that final regulations ... are published", 1992 ch. 280, 1993 ch. 107, 1994 chs. 291 and 300; "until section
  45-596 ... is enacted into law", 2002 ch. 133), or "effective as prescribed in Laws 2002, chapter 133, section 15"
  (2006 ch. 56), is conditional too.
- An effective-date clause that makes the act or its sections wait on an event with no date is conditional, with no
  date and marked uncertain, not stated with no date: "shall not become effective until the constitution ... shall
  have been so amended" (1953 ch. 61), "as soon as the compact ... is adopted" (1970 ch. 17), "on the effective date
  of the agreement between the federal government and this state" (1964 ch. 30, whose other provisions take effect
  "on the effective date of this act", the general date), "as of the date on which the term of such officer
  commences" (1946 3rd s.s. ch. 7).
- An effective date written in words is read as the day it names: "the first day of July, 1937" (1937 ch. 27), "the
  first Monday in January, 1945" (1944 2nd S.S. chs. 30, 31), "the third Monday in January, 1980" (1979 ch. 159);
  "from and after the first day of January, 1956" (1955 ch. 107) is in force the day after, as with a date in
  figures. Each was stated with no date before.
- Whole-act effective-date clauses the parser missed are read: "The provisions of this act shall become effective on
  and after January 1, 1936" (1935 ch. 100), "Unless otherwise provided, this act is effective from and after ...",
  "Except as provided in section 5, ...", "... effective as provided by law, except sections 6 and 7 ...", a clause
  run into the act's last unit without its own section heading (2016 ch. 51), and an effective date set inside a code
  section the act adds (1954 ch. 7). 33 acts now take their stated date in place of the session's general date; 11
  whose clause makes the act wait on a condition ("and then only if", "and not until the Constitution ... is
  amended", "shall become operative when the commission finds") are conditional, with no date and marked uncertain;
  1947 ch. 77's stated date is unreadable ("June 380") and is marked uncertain. A clause headed "Effective date;
  retroactivity" that dates the act back gives its `applies_from` and leaves the general date (7 acts). 7 sections'
  own dates change (5 to the general date where an "except" clause dated only other sections; 2 of 2019 ch. 252 to
  conditional). Clause text no longer keeps heading words ("; effective date; retroactivity"). Every changed act and
  section is listed in `data/review/acts_effective_dates_2026-12-06.tsv`.
- Acts passed over the Governor's veto are no longer shown as signed. 22 acts print a veto and its override
  ("Disapproved by the Governor—March 17, 1949 ... the governor's veto, notwithstanding—March 18, 1949"); the new
  `over_veto`, `vetoed_date` and `overridden_date` columns hold them, `signed_date` is empty (10 had the veto's day
  as their approval), and `get_act` says it in words with an `over_veto` caveat ("passed over the Governor's veto on
  March 18, 1949; the Governor did not sign it"). An emergency act takes effect on the override (1912 ch. 2, 1943
  ch. 16, 1948 5th s.s. ch. 17, 1949 ch. 59).
- An approval day with a glyph run into it ("June 2&7", "July 1&") or cut short with no year read ("May 2 Ye AN"
  over a filing on May 12) is no longer read as its first digit. 5 acts' approval dates change (1975 ch. 35 and
  1976 1st s.s. ch. 1, emergency measures, with their effective dates), taken from the volume's table of acts or the
  bill file; 6 acts whose approval line could not be read take the bill file's day of the signing where it falls on
  or within ten days before the act's filing, `signed_source` saying so.
- A House or Senate vote concurring in the other chamber's amendments counts as that chamber's last vote passing the
  bill when the emergency clause's two-thirds is checked: Laws 1948, 5th s.s., ch. 34, whose House concurred 32-14 of
  its 58 seats, keeps its emergency date marked uncertain, `effective_note` saying the clause may have failed (as
  for other pre-1997 votes short of two-thirds). Laws 1993, 6th s.s., ch. 1 keeps Legislative Council's general
  effective date, December 10, 1994, marked uncertain: it is more than ninety days after the session adjourned and
  no other source confirms it; `get_act` now shows the note on a general-date act too.
- A senator the Senate journal's index of senators stars beside a House measure is no longer its prime sponsor: the
  star does not tell the role, and a House bill's prime sponsor is a representative the index does not name (2012
  HB 2400: the index stars Sen. Klein; the bill's prime sponsor was Rep. Stevens). The 909 such rows keep the
  senator with role `sponsor`; `get_bills` gives a bill's prime sponsor only from its own chamber's members, so 560
  House measures of 2007-2014 that only the index names now have no prime sponsor known. Listed in
  `data/review/senate_index_house_primes_2026-12-06.tsv`.
- Every build is verified (ADR 0016). The verified-facts register (`data/verify/facts.tsv`) holds 3,115 facts, each
  settled by a human reviewer or on its printed page, with the page cited. Each build is checked against them, and
  checked with consistency rules (`scripts/verify/`). `MANIFEST.json` gains `"verification"`: the facts' pass,
  fail and unresolved counts, and each rule's count against its threshold.
  - A build exits 1 when a fact fails, and `stage_release.sh` refuses to stage it.
  - Sampled audits load through `scripts/verify/import_audit.py`. Their error rates, with Wilson 95% intervals, go
    to `docs/data-release/ACCURACY.md`.
- `get_ballot_measures`: a measure numbered but kept off the ballot is listed where Council's election results memo
  or a publicity pamphlet says so (1950's Props. 310 and 320, 1952's 308 and 310, 1970's 300, 2000's 107 and 201,
  2022's 210), with no votes and `not_on_ballot`, the reason as printed; the key is present only on such rows, and
  the `parser_recall` caveat that said only measures that reached a vote are listed now says this. More of the memo
  is read (1916-1924, and measures whose subject wraps onto the next line: 1960 Prop. 100, 1962 102, 1966 100, 1968
  102 and 103, 1970 103, the 1980 special's 100-108), and each memo measure is matched by its election as well as
  its year and number, so 1950's and 1980's general and special measures of one number keep their own subject and
  kind. A volume's printing of a measure under a misread number (1980's "800", 1992's "166") points at the measure's
  row and shows in its `also_printed`.

- `get_election_results` says which 1974-1996 scanned rows were settled by a looser check than two readings laid out
  alike: a summing reading accepted where another model's differs in one or two counties by a digit (with a third
  reading's witness where both sum), or one reading's table borne out by another's text holding the same figures
  without their columns. Such a row has `read_note`, an `ocr_text` caveat counts them by kind (the total stands; a
  county's figure may be a digit off or under the wrong county), and `coverage.election_parts` gives
  `read_loosely` for an election that has any. Other rows and elections are unchanged.

- The Attorney General's opinions: `get_opinions` gives the full text of every opinion with `include_text`, the
  Arizona Memory Project's scans (1866 on) as well as azag.gov's, cut at `max_chars` as before, and `query` searches
  their text, not just their titles (decided 2026-11-30: an official's legal opinion is public domain under the
  government edicts doctrine, Georgia v. Public.Resource.Org, 590 U.S. 255 (2020)). Each row keeps `rights` (the
  source's own label) and adds `rights_basis`; the `text_not_released` caveat is gone for opinions; `text_from` is
  `ocr` for Arizona Memory's scans; the `ocr_text` caveat says the text was read by machine (Tesseract) with its
  confidence, and a second `ocr_text` caveat names the pages read with a confidence under 70 (`low_pages`). A page a
  human reviewer has read against the scan (the review server's opinion queue) replaces its OCR, its cites are read
  again from it, and a third `ocr_text` caveat lists such pages (`reviewed_pages`).
- The Secretary of State's initiative and referendum publicity pamphlets (Arizona Memory, 1912-2024, English and
  from 1980 Spanish): `get_pamphlet(year, number?, part?, max_chars?, language?)` lists an election's pamphlets and
  their measures, or gives one measure's titles, parts with their pages, the arguments for and against counted, and
  the A.R.S. sections its printed text changes (read from the pamphlet, filling the voter-protected measures whose
  Session Laws printing gave no sections); `get_ballot_measures(include_pamphlet=True)` adds each measure's pamphlet
  block. The scans are labelled in copyright, but a measure's own text is the law put to the voters, so it is given
  (decided 2026-11-29): the text part in `get_pamphlet` and as the block's `text` (cut at `max_chars`), and each
  printed section's `text`; `text_released` is true where any text is given and `text_released_parts` names the
  parts (`["text"]`). Council's analysis, the fiscal impact statement, the arguments and the ballot format are held
  back (facts and pages only, `text_not_released` naming them), and so is the whole of a Spanish pamphlet (a
  translation, not the law).
- Legislators tied to the State Library's records (its legislator pages, an official source since 2026-11-25):
  each roster entry is matched within its own session (`azlex_tools.people.name_match`), and a person is split where
  two legislators were held as one (a widow and her husband, a father and son) or joined where one legislator was
  held as two. `get_person`: more careers are whole, `library_id` set for nearly every person, `full_name` the
  library's form of the name beside the common printed `name` (a wife printed only under her husband's name takes her
  own), `find_person` matching either, and a key an earlier release published resolves to its person now, with
  `redirected_from` and a `redirected` caveat. A person's `name` is shown given name first ("Gerald F. \"Jerry\"
  Moore"), the roster's form kept as `name_printed` where it differs; the keys of the two builds before 0.1.0
  redirect too.
- Bill-file sponsors (1969-1996) without the district words a house form's "of District 5" left in the OCR ("Dist",
  "Lindman of Dist" Lindman).
- Mid-term member changes from 1997 to 2019, from the State Library's pages, linked to the members they name; four
  older ones corrected where a period source agrees or the fix is mechanical (the 1931 and 1949 widow mix-ups, the
  1985-86 McElhaney and McConnell seats, Pomeroy).
- The 2026 general election from the Secretary of State's official canvass (certified 2026-11-23), in place of the
  unofficial count: 217 candidates, every row's counties summing to its total, winners as the canvass marks them, and
  each measure's result.
- Measures referred to the voters, 1912-1932: the Secretary of State's note printed after the measure is read into
  `get_act` (`note_election`, `note_election_date`, `note_votes`, `note_proclaimed`, `note_page`). Its proclamation
  date is the effective date, as printed and not uncertain. A measure reprinted in a special session is tied to its
  act (`reprint_of`), and the 1918, 1925 and 1927 special elections' votes are in `get_ballot_measures`.
- A measure Legislative Council's memo marks as on a special election has the election "<year> Special" (38 measures,
  1922-2016). 1950's repeated numbers 100-106 are a special election and the general.
- `get_legislature` for 1975: the 32nd Legislature's 1st regular session, whose Session Laws volume prints no roster,
  takes its members from the House and Senate journals' rosters, each row saying so.
- Mid-term changes of members, 1912-1996, in `get_legislature` (`seat_changes`, a member's `partial_term`), from J.
  Morris Richards' History of the Arizona State Legislature and the journals. An appointed successor's party is the
  roster's, else the member's they replaced (`party_source`).
- `get_person`: `library_id`, the Arizona State Library's legislator id ("Arizona State Legislators: Then & Now"), for
  1,584 persons.
- `coverage`: `spans`, the years each part of the record covers, with named gap years.
- Emergency clauses in their 1912-1935 wording are read (405 acts more are emergency measures).
- The Table of Sections Affected for seven special sessions 2009-2011, and the 2000 and 2004 editions of Affected
  Session Laws.
- The 2026 compilation is 99.97% complete (25,151 of the 25,158 sections azleg.gov lists), from 78.6%.
- Laws 2025, ch. 233 (the budget's general appropriations act) is read as its 146 sections, as are the witness-list
  acts of 2012, 2014, 2017 and 2020; an appropriation is linked only within its fiscal year, a link left only because
  a rival was set aside is medium, and a fund-transfer section yields to any other (207 links fewer).
- Opt-in options for results too large for a client, each off by default: `get_bills` `outcome`, `sponsor` and
  `counts_only`; `get_vetoes` `include_summaries` and `counts_only`; `get_act` `lists`; `get_section_history`
  `year_from`, `year_to` and `counts_only`; `get_citations` `year_from`, `year_to`, `changes_only` and `counts_only`;
  `get_legislature` `include_officials`. `get_district`'s members carry `note` and `partial_term`.
- New cautions: a Wayback snapshot captured after the next session's laws changed it may hold the next year's text
  (1,105 snapshots, e.g. 13-3112 of 2010); a section a later complete compilation no longer lists was probably
  repealed or renumbered; `get_ballot_measures` lists only measures that reached a vote; a text search of years
  before 1997 says act text begins in 1997. Every caveat says field names in words.
- A Wayback snapshot filed under year Y whose text already carries the new wording of an act of Y+1 in effect by
  its capture (at least 60% of the act's new four-word runs) is refiled: 103 moved to Y+1, 33 dropped where Y+1 has
  its own (13-3112's 2010 capture is now the 2011 text). New caveat `refiled_snapshot`, `capture.refiled` and the
  history's `refiled_from`; 938 snapshots without that evidence keep the "was captured on" caution.
- A retroactive change keeps its act's own date as `effective` and the retroactive date as `applies_from` (2,383
  changes; events carry `applies_from` only where set, also from an act's own), so an as-of reading no longer has
  Laws 2001 ch. 314 in force in 1983. A "retroactive" date after the act's own date is a delayed one and stays.
- `get_section_history` puts a retroactive amendment at its act's own year; `get_citations` counts a renumbering into
  the section as changing it; a bill title term matches at the start of a word ("rental" no longer finds "parental").
- `get_officeholders`: an outgoing governor's proclamations printed in the next volume no longer split the
  successor's term (McFarland 1955, Hunt 1923), nor date a mid-term start (Pyle from 1951).
- `get_ballot_measures` keeps a 2026 measure's kind, read from the ballot's wording, now the official canvass has
  replaced the count (`kind_source`).

For contributors:
- The crawlers' User-Agent carries the project's contact address (a role address, in `azlex/settings.py`), in place
  of "contact-not-set".
- `.mcp.json` is no longer tracked (a local client configuration, now ignored; `.mcp.json.example` stays), and
  `.gitignore` ignores `data/districts/`'s contents rather than the folder, so a fresh `git add -A` of the tree keeps
  the tracked school districts file.
- `.github/workflows/publish.yml` publishes `azlex-mcp` to PyPI by trusted publishing when a GitHub release of a
  version tag (`v0.1.0`) is published, and refuses any other tag; CI checks that `server.json`'s name, the README's
  `mcp-name` and the package name agree.
- `scripts/smoke_wheel.py --python 3.11` runs the fresh environment on another Python (default 3.13; the package
  requires 3.11 or later).
- The source distribution holds only the package's source: the three packages, the README, the licence files, the
  changelog and `pyproject.toml` (about 2.1 MB, was the whole repository at 6.6 MB); the wheel built from it is the
  same. The README's links to the repository's own files are absolute, so they work on the PyPI page.

### Since 2026-11-19, by what a client sees

- Floor roll calls before 1997, from the Arizona Memory Project's House and Senate journals: 1947-1996, 247
  journals and about 42,400 roll calls. A journal is kept where fewer than 15% of its roll calls fail the journal's own
  checks (names against printed counts, counts against the chamber's seats). One chamber of each of seven small
  special sessions is left out. Each journal's share is in docs/data-release/floor-votes-before-1997.md.
- `history_check` on floor votes (1962-1996): whether the journal's history of bills prints the same tallies
  ("confirmed by the House journal's history of bills (p. 943)", or both tallies where they differ).
- Notes on pre-1997 votes: a seat vacant for part of a session, inferred from the totals (the 1952 House after Paul
  J. Riley's death); a tally's count taken from its names where the scan's figure is garbled ("count read"); a bill
  number corrected from the journal's closing line after the vote.
- Act bill numbers confirmed by the journals' histories of bills (`bill_source` "journals+table"), and
  `act_summaries.matched_by` ("chapter", "bill", "bill, confirmed") on the 1973-1981 staff summaries.
- 2026 unofficial results from the Secretary of State's own results export, in place of civicAPI: the release is
  CC0 throughout.
- `get_legislature`: officials carry `person_id`, and a Court of Appeals judge's division and department are in
  the note. An official filled from a journal's officers page carries `journal_page` ("38778 p3"), 1923-1996.
- Governor's messages from Arizona Memory's own message volumes, 1912-1982 (48 messages), beside the Session Laws'
  (the messages are now held from 1912, not 1929).
- Floor roll calls 2003-2013 from the Arizona Memory Project's journals (12,509 roll calls: both chambers 2003-2006,
  the House 2007-2008 and 2010-2013), read from the library's text layer; the 2003-2008 journals print no
  emergency mark, so `emergency` there comes from the act.
- Staff summaries 1973-2003 from the Arizona Memory Project's scans of the House's and the Senate's Summary of
  Legislation books, joining azleg.gov's 2004-2026 books in `get_act`'s `summaries` (1973-2026 in all).
- A roll call whose tally prints no NAYS line has 0 nays where the other counts fill the chamber (30 or 60
  seats); where they do not, the nays stay unread (null).
- Committee votes 2023-2025 (a few in 2019-2021 and 2026) read by OCR from the House's committee reports'
  Committee Action tables on azleg.gov: counts and outcomes only, no names; each row's note says it was read from
  a scanned page.
- `fetch-data` checks the manifest (artifact name, sha256 and size), caps a download at the manifest's size, times
  out after 60 s, refuses an https-to-http redirect, and takes a plain http `--from` only with `--insecure`.
- The server answers an unreadable, corrupt or non-azlex index with a clear tool error (and `azlex-mcp` exits 1
  with the message, not a traceback); an index replaced between calls is opened again; `search` says an unknown
  `kind` and `get_floor_votes` an unknown `order`, where they once returned nothing; the handshake names the
  package version.

For contributors:
- `azlex_tools` grouped into subpackages by source (ADR 0015): `python -m azlex_tools.<package>.<module>`.
- basedpyright reports no errors, and `.basedpyright/baseline.json` is empty.
- `bench/`: can a model quote Arizona law from memory? Sonnet declined 118 of 119 sections from memory and returned
  the indexed text for all 119 with the azlex server. That measures retrieval of the text azlex holds, as captured
  from azleg.gov.
- `scripts/smoke_wheel.py`: installs the wheel without the pipeline extra and calls every MCP tool once.

### Since build 91 (2026-11-14), by what a client sees

Tools and their answers:
- A SQLite error other than a missing table or column (a locked, corrupt or unreadable index) is a tool error, not
  an empty answer; a user's FTS syntax error is still a `not_found` caveat.
- `search`: a pasted citation ("A.R.S. § 13-3601(A)") answers with that section at once (`coverage.read_as`); a
  section cited among other words comes first; bill titles are searched through a trigram index (2-20x faster,
  same rows); a plain query's colon or parenthesis is text.
- `bill` takes one form in every tool ("House Bill No. 2001", "H.B. 2001", "hb2001").
- Limits are bounded and pushed into SQL (`get_floor_votes`, `find_person`, `get_sponsors`), `with_majority` is
  counted against the outcome, `coverage()` says `live_crawl_in_progress` only while the newest compilation is
  partial, and caches are kept per index file; the server opens the index again when the file is replaced (as
  `fetch-data` replaces it).
- Every list tool bounds `limit` the same way: none, zero or a negative is the tool's default, more than its cap is the
  cap. `get_sponsors` takes `limit` and `offset`, its `truncated` caveat giving `next_offset`.
- `search` (bills): a term of one or two letters narrows the longer terms' results as a whole word ("schools K"); a
  query of short terms alone is not run and says so; "%" and "_" in a term are literal.
- `party_code` beside the printed `party` in `get_candidate_filings`, `get_election_results` and `find_person`'s
  candidacies and filings: one code per party (REP, DEM, LBT, GRN, IND, NONE ...), null where none is known.
- A vote recorded "passed" with more noes than ayes counts by its count for the winning side.
- The vision readers are named by role in `read` and `votes_source` (vision-model-1, -2, -3).
- `get_sponsors` gives 500 rows unless `limit` asks for more (at most 3000).
- `get_election_results` takes opt-in `election_exact`, `year_from`, `year_to` and `office_group` ("legislature",
  "congress"); its caveats speak of the rows returned.
- `get_appropriations` and `get_executive_budget` take `offset`, their `truncated` caveat giving `next_offset`.
- `coverage()` gives `floor_votes.years`, each chamber's years with roll calls as runs, read from the index.
- `search`: a pasted citation of a section no compilation or act holds is `not_found` at once; one only an act holds
  (added, not yet compiled) lists the acts citing it with a `snapshot_gap` caveat; year bounds and `offset` apply to
  the citation shortcut, and every section cited among other words comes first.
- The release manifest records the build's inputs kept outside git (districts, filings, the State Library's
  legislators, reviewed corrections) by sha256 under `inputs`; `git_dirty` counts only the build's own inputs.
- The release names civicAPI's terms (`LicenseRef-civicAPI`, `LICENSES/`) where it holds civicAPI's rows.

Data corrected (served at the next build):
- Sponsors: a Senate journal head with no colon names every sponsor prime, 2007-2016 (364 rows); 1997-2003 overview
  sponsors linked to the member of the session and chamber whose surname they bear (533 links).
- Floor votes: House "final readings" of Senate bills with no conference are third readings (7) or dropped
  duplicates (2); a page of both chambers' votes is not one chamber's (1997 HB2207, 1998 HB2142); "misc" roll calls
  are floor votes, not committee votes (10); hidden overview votes restored (6); COW and motion votes carry the
  overview's action ("RET ON CAL") and their Wayback link (523).
- Committee votes: names with digits read ("K-12 Education", 206 roll calls); a file name's code no longer taken
  for a name.
- Ballot measures: a rejected measure takes no effective date and no failed-emergency caveat (106).
- Elections: a TOTAL its counties settle (3 rows); accented surnames kept; a misread TOTAL no longer passes as one
  county's figure.
- Persons: Bob Stump's 1982-2000 congressional races linked to the congressman; a person's most printed home kept.
- Amendments: conference committee amendments fetched and read (from 2001) with their links; resolutions'
  committee codes read (27 rows).
- Executive Budget FY2008-2013: lines printed side by side read as two rows (782 money entries); measures printed
  beside are no money. AFR: agency totals checked per agency (45 -> 42 real misses).
- Citations: a ")" is a misread 1 only in a citation (78 units change).

### Added
- Floor votes (phase two): the roll calls the Senate (2007-2025) and House
  (2014-2025) journals print, each with its motion, date, page, tallies and
  names (`azlex_tools.journals.journal_votes`; `floor_votes` and `floor_vote_members`
  tables), linked to the session's act and roster members, with the
  outcome's basis and checks of the printed counts; `get_floor_votes`.
- Sponsors (phase two): each senator's measures, prime sponsor or co-sponsor,
  from the Senate journal's index of senators, checked against its printed
  totals (`azlex_tools.journals.journal_sponsors`; `sponsors` table); `get_sponsors`. Both
  chambers' sponsors from the journals' histories of bills (Senate 2007-2025,
  House 2015-2025; `azlex_tools.journals.bill_histories`), the index only where no
  history holds the measure.
- House committee seats dated by the Speaker's lasting changes the House
  journal announces (2014 on); one-day stand-ins are left out.
- Persons: each legislature's members collapsed to one entry per person and
  linked across legislatures (`azlex_tools.people.persons`; `persons` and
  `person_members` tables) by compatible names (initials, "Wm.", nicknames,
  quoted ones), home, county, and district within a districting plan; a tie
  between two people, "Mrs." by a husband's initials, and "Jr." against "Sr."
  leave entries apart. `find_person` groups its rows by person and the new
  `get_person` gives a career with each link's evidence (`linked_by`) and an
  `inferred_link` caveat. Against Open States' people records (comparison only,
  2009 on) every pair of one person's entries is linked, and one pair it keeps
  as two people (its two records of one senator) is joined.
- The members of the 1st-5th Legislatures (1912-1922), whose Session Laws print
  no roster, from the rosters at the front of the House and Senate journals
  (`azlex_tools.journals.journal_rosters`): 271 members of the 1912, 1915, 1917, 1919
  and 1921 legislatures (the 1919 House's at p. 836, where the volume's House
  journal begins), each read by the two vision
  models and Tesseract and kept where two agree, cited by the journal's own
  Arizona Memory item (a new `journals` table). The legislatures' special
  sessions take them through `roster_from`.
- `get_legislature` lists each session's Session Laws volumes (`volumes`:
  title, Arizona Memory URL, page count), for the web session page. A session
  with no roster or officials list held (124, most of them special sessions) is returned
  for its volume with a `not_found` caveat, not left out, unless a chamber,
  district or party is asked for.
- A session with no printed roster (most special sessions) gets the same
  legislature's roster from the session before it, as `roster_from`, with a
  `roster_from_other_session` caveat: 114 sessions. The legislature is read
  from the slug, as many special sessions have no legislature or convening date
  in sessions.yaml. 15 remain without one: the 1st-5th Legislatures (1912-1922),
  whose rosters no volume printed (now read from their journals), and 2025-26.
- The vision-model runner (`scripts/vlm/run_batch.sh`) takes `PDF_DIR`, for pages
  of PDFs other than the Session Laws volumes (the legislative journals).
- The table of acts at the front of the 1972-1980 volumes (bill, chapter, short
  title, approval, filing and effective dates) is read again as one block of
  text, and gives an act its approval date where the act's own closing line
  was lost: about 120 acts, most of them 1975-77, whose approval line is in
  italics with a rule drawn through it. An entry is used only when it is whole
  (one approval line, filed 0-3 days after) and its bill is the act's. Where
  both give a date they agree on 1,389 acts; the 12 differences are left as the
  act reads them. The table also gives the bill of 14 acts whose heading has
  none or one no bill could have ("SB 3139", "HB 213"; Senate bills are
  numbered from 1001, House bills from 2001), where its approval date matches.
- azleg.gov's chaptered versions as a second reading of the scanned acts of
  1999-2002 (`azlex_tools.session_laws.chaptered_witness`, `legtext --witness`), from the
  Wayback Machine's captures under the legislature's earlier domain,
  azleg.state.az.us (1,345 acts). They only correct the index's reading of the
  printed act, which stays its source: 3 misread numbers corrected (1999 ch. 24,
  28-6303 -> 28-6503), 10 readings made firm, 26 changes added where the act's
  title or the scanned section also shows them (2000 ch. 135's added title 34,
  chapter 6). Sessions with Council's table are left to it. The chaptered-laws
  spider queries both domains; `legtext` reads both of the earlier domain's page
  formats.
- The same second reading for 1997-98 (603 acts; 1997's pages print no chapter,
  taken from the page's address). Its additions are mostly two acts whose added
  chapters the OCR lost most headings of: 1997 ch. 150 (title 42, 404 sections)
  and ch. 205 (title 10, chapters 24-40, 158). A section an act's title adds
  only as part of a chapter ("by adding chapter 24") is added only when a
  compilation holds it or the scan's own reading adds sections on both sides of
  it; 1997 ch. 8's 28-5870 is read again as printed (validation had taken it
  for 28-5810).
- `emergency_disputed` caveat (`get_act`, `get_section_history`): an act printed
  with an emergency clause that Legislative Council lists as general and whose
  staff summaries name no emergency may have taken the general effective date
  (27 acts 2005-2026, among them 2011 ch. 357 and 2016 ch. 372).
- Section histories show the transfer of a whole chapter or article ("Title 9,
  chapter 6 ... is transferred and renumbered for placement in title 48"):
  146 transfers.
- Effective dates read from more of the acts' own clauses (2026-10-28):
  ranges of the act's sections ("Sections 50 through 98 of this act"), lists
  ("The following sections are effective from and after June 30, 2028: 1. ..."),
  "Except as provided by ..., this act is effective", subjects citing earlier
  laws ("as amended by Laws 1999, chapter 26, section 17 and this act"), the
  amending sentence itself ("is amended effective from and after ..."), and
  retroactivity sentences naming A.R.S. sections. Section-level dates: stated
  5,967 -> 7,196, retroactive 3,021 -> 3,654. Against Council's dated entries
  (2005 on), disagreements fell from 168 to 65.
- Legislative Council's Table of Sections Affected for 2023, 2024, 2025 and
  2026 (708, 953, 786 and 923 rows), fetched from azleg.gov. The live pass had
  taken Council's 2024 ballot-proposition table (`TOSA_2024_election.pdf`) for
  that session's own, so it never asked for `TOSA_56th_2nd_Regular.pdf`.
- Council's Affected Session Laws now runs through 2026: 49 rows for acts of
  2025 and 2026 from the August 2026 edition. That edition is a scan whose
  text layer drops most year headings and garbles some rows ("Am.ended",
  "Ll 7" for L17), so the headings are read from the page image with
  Tesseract and its misreadings mended. For 1978-2024 the born-digital
  August 2024 edition is kept (`affected_laws --merge`): read alone, the scan
  gives 1,960 rows and files many under the wrong year.
- `get_section` and `get_section_history` warn of a scheduled repeal
  (`scheduled_repeal`): 67 sections, articles and chapters from Legislative
  Council's 2024 Statutory Delayed Repeals, which reads through 2023's acts.
  Each warning gives the date (or the condition) and the repealing act, and
  names any later act that amended the session-law section setting it,
  which may have moved the date. Until now, a sunset set by an act older
  than the section's newest snapshot was not mentioned at all.
- `get_act` gives each chamber's staff summary of the act (`summaries`), from
  the House's and the Senate's Summary of Legislation books, 2004-2026 (earlier years are added in a later entry): 12,213
  entries on 7,111 of the 7,148 acts since 2004. 37 books came from the
  Wayback Machine (one capture there is a House journal posted under the
  book's name, so the spider checks each capture and falls back to an older
  one) and 7 from azleg.gov. A book is kept only when at least 95% of its
  entries name the bill the index has for that chapter; 2009's Senate book
  and 2021's House book (a damaged text layer) are left out. Special-session
  entries go to their session. Staff's text was approved for release on 2026-10-28.
- `get_vetoes` gives each chamber's staff summary of a vetoed bill
  (`summaries`), from the same books ("HB 2121 (Vetoed): ...").
- Sections an act adds under a "§" heading ("§ 31-341. Definitions", the
  1978-95 volumes) are read: about 4,800 more additions, mostly sections of
  added articles, chapters and titles (1995's new title 28). Low-confidence
  A.R.S. rows fall from 2,347 to about 2,000. Of the new numbers no
  compilation holds, a sample of 12 were all headings the act prints
  (sections later repealed or renumbered); one OCR misread, 10-101f, gets in.
- A body number one edit from the number the act's title and the section's
  quoted heading both give ("Section 18-808 ... is amended to read: § 13-803.
  Restitution") is now taken at high confidence, not low; where two vision
  readings of the page agree on another change, theirs replaces it.
- An act before 1956 cites the 1939 Code, not the Arizona Revised Statutes
  (in effect January 1, 1956): its remaining `ars` rows, all low-confidence
  title mentions, are retyped `code1939`.
- An added chapter or article whose unit names a title the OCR misread
  ("Titile 32", 1980 ch. 249) takes its sections at high confidence when two
  or more of its headings share one title.
- 1967 ch. 58 prints its amendments without "Sec. N." labels or the code's
  name ("Section 3-709 is amended to read:"): the splitter now starts a unit at
  each such line in an act with no labels (numbers marked `section_inferred`),
  and the parser reads them as amendments, 11 of them. "Section 3-709" is no
  longer taken for unit 3. Four control volumes re-split byte-identical.
- A repeal listed under "the following are repealed" keeps the version it
  names ("Section 46-456, ..., as amended by Laws 2003, chapter 212, section
  14", 2004 ch. 148): 83 more repeals now say which version they repeal
  (708 since 1997 in all), and the `repealed` caveat says the section may
  continue in its other version. Reported from
  an elder-law question, where 46-456 looked repealed in 2004.
- A governor's message ends on the page it is signed ("Respectfully
  submitted, GEO. W. P. HUNT, Governor."), and that one-line signature names
  the governor: 1931's message had run on into the code and officials lists
  and had no governor; 1960's budget message is now its own.
- A title-only mention is dropped once two vision readings find the section in
  a unit (1962 ch. 116, 10-211).
- A unit that pairs its renumbers drops a renumber left without its new number
  (a misread range end: "13-1442 through 13-1484" for 1454, 1977 ch. 142).
- Two vision readings now also replace a unit whose only high change is a
  scope change beside low section changes (a misread "adding section
  138-1417" had been taken for an added chapter, 1993 ch. 33).
- A renumbering pair read from a unit now replaces that unit's low-confidence
  mention of the same section (1988 ch. 193: six stray mentions).
- `conditional_enactment`: 9 sections the compilation prints that take effect
  only once a condition is met (42-6105.01 on a 2025 election, 13-2910.08 on
  2006 Prop. 204's condition), from the same book's part III.
- The governor's veto letters for 2026 are complete: 151 letters, up from 41,
  and 175 for 2025, up from 171. No vetoed bill was lost.
- Transfers that Council lists under both numbers ("32-2301 (to 3-3601)" and
  "3-3601 (from 32-2301)") are applied once. The "to" half was counted as a
  transfer missing its old number (428 of them). Five "from" notes in other
  forms ("from 8-368") are now read, and a transfer listed only under its old
  number (41-151.24 to 41-1307, 2022 ch. 211) is applied from that row.
- 1927's 4th special session had 36 chapters where the volume prints 31: the
  contents page of chapter 2's code ("CHAPTER I." to "CHAPTER VII.") gave
  phantom chapters 3-7, and every later chapter was filed 5 too high. A roman
  chapter that continues the open act's run of roman sub-chapters now stays a
  sub-chapter. The 10 other volumes with roman chapter headings re-split
  unchanged.
- Rosters for 1951 (the 20th Legislature, in the combined 1950-51 volume) and
  1986 ("OFFICERS AND MEMBERS OF THE THIRTY-SEVENTH LEGISLATURE"), and for
  1987's three special sessions from the regular session's volume: 440 member
  rows, none lost elsewhere. The 1951 roster had been filed under the 19th
  Legislature's 1950 special sessions; a roster whose opening heading names
  another Legislature is now passed over, and a combined volume's second run
  reads the first run's pages.
- The 2026 session's acts are complete: all 264 chaptered laws, 214 of them
  fetched from azleg.gov once the Wayback pass was done. 24 pages whose
  section labels a floor amendment renumbered ("Section <strike>1.</strike>1.")
  are now read; `<strike>` is struck wording, like `span.O`.
- Changes to earlier session laws are read as links: "Laws 2000, chapter 404,
  section 12 is amended to read:" (and the older "Sec. 8, Chap. 48, Session
  Laws of 1929, be and the same is hereby amended") gives the target year,
  session, chapter and section in new `act_sections.target_*` columns, and
  the index finds the target act (`target_act_id`). Of 2,529 such changes,
  previously all low-confidence mentions, 2,405 now link to the act and
  section they change; the rest keep their reading at low confidence.
  `get_act` lists the later acts that amended an act (`amended_by`). No
  A.R.S. change row moved.
- Session-law changes checked against Legislative Council's Affected Session
  Laws (2024 edition, part I: 2,776 sections amended or repealed by acts of
  1978-2024). `azlex_tools/session_laws/affected_laws.py` writes
  `ars/session-laws-affected.md`; the index confirms the changes Council lists
  and adds the ones the act's text did not give, with a basis saying so.
  Session laws repealed in a delayed-repeal section's lettered subsections
  ("C. Laws 1997, chapter 300, section 66 ... is repealed from and after") are
  now read as well.
- Approval dates for acts whose closing line the OCR lost or garbled. The
  1975-79 volumes print "Approved by the Governor - May 26, 1977"; the parser
  now reads the dash form even when "Approved" is mangled, unless "Filed" or
  "Secretary" stands just before it (no existing date changed
  among 1,500 checked). For the rest, the vision-model readings of each act's
  last page (GLM-OCR and DeepSeek-OCR-2 on the GPU worker, 587 pages), cut to the
  act's own text between its heading and the next one's, give a date where
  both readers agree: 62 acts, 1912-1984. A new `signed_source`
  column in `acts` says where each date came from.
- 38 more approval dates where the 1975-77 closing line lost its first words
  ("Approve: the Governor — May 21, 1976", "e Governor — June 13, 1975"); no
  date changed among 11,821 acts from 1950-1999.
- 157 acts are now marked as having become law without the governor's
  signature, from the volumes' closing note "This bill having remained with
  the Governor ten days ... has become a law" (1915-2004) and "having not
  been returned to the Legislature within 5 days" (2006). Found by checking
  undated acts against azleg.gov's chaptered-law copies on the Wayback
  Machine.
- Ballot measures from Legislative Council's election results memo (2024),
  which lists every measure since 1912 with its aye and nay votes.
  `azlex_tools/elections/council_elections.py` writes each year's measures to the
  session whose volume prints them (`ballot-measures-council.md`), and
  `azlex_tools.elections.elections` applies them after the volume and the canvass. A
  figure no other source gives comes from the memo, as does one the
  volume's OCR read a single digit off. A larger difference is reported,
  not replaced, since the memo does not say which of a year's elections a
  measure was on. This adds 154 measures from 1912-1989, fills 1980 Prop.
  300's votes, and corrects 2018 Prop. 125's no vote (1,085,201 to
  1,055,201) and 1986 Prop. 300's.
- Voter-protected sections. `azlex_tools/session_laws/prop105.py` reads Legislative
  Council's Proposition 105 table (its December 2024 book) into
  `voter-protected.md`: 218 sections the voters enacted or amended since
  1998, each with its election, proposition, any fund it established, and
  later legislative action. `get_section` and `get_section_history` return
  them as `voter_protected`, with a `voter_protected` caveat. The caveat
  says the legislature may amend such a section only to further the
  measure's purposes, by three-fourths of each house, and may not repeal it.
- Legislative Council's Table of Sections Affected checks the act parser,
  for 2005-2022. Each table lists every section a session's acts changed.
  `scripts/spiders/council_memos.py` mirrors Council's
  `alisPDFs/council/` files from Wayback, and `azlex_tools/session_laws/tosa.py` reads
  the tables into each session's `sections-affected.md`. The index's
  `reconcile_with_council` step then compares them with the parser's rows.
  Against 26,850 rows:
  - 25,251 matched what the parser read.
  - 73 low-confidence readings and title-only mentions were confirmed.
  - 24 misread numbers were corrected.
  - 1,076 changes the parser could not enumerate were added. These are
    mostly whole chapters and articles repealed or transferred. Each is
    marked as Council's and not read from the act.
  - 416 changes Council does not list are kept as read.
  Council's effective column gives 4,609 changes a date they lacked, among
  them delayed effective dates and delayed repeals. An added change without
  one takes the act section's "from and after" date.
  Council's renumberings are applied too: when two acts added one number and
  Council renumbered one of them (its tables' "Renumbered as" notes from
  2013, its renumbering memos for 2009-2012), that act's addition is filed
  under the final number, and its basis keeps the number the act printed.
  The tables' first pages, where the legend shares the page with titles 1-3,
  are now read. Misread numbers are corrected least-ambiguous first, so two
  readings no longer block each other, and a number cut short ("14-101" for
  14-10113) also counts as a misreading.
- Committee rosters from the Senate journals (2007 on) and the House
  journals (2014 on). `scripts/spiders/journals.py` fetches them from the
  chambers' own sites. `azlex_tools/journals/journal_committees.py` reads each
  journal's printed roster: the first day's where the journal has one,
  otherwise the House's year-end list. The House prints surnames only; each
  resolves to the session's member when exactly one matches.
  `azlex_tools.people.committees --journals` adds the journal's seats to the
  member-page and committee-page seats and drops none of them. A seat only
  the pages show (a later appointment, a seat left mid-session) is kept, and
  a page's dated role ("member until 2024-03-20") stays on a seat the
  journal also lists. Every session from 2007 to 2024 gains seats and none
  loses one, for example 2018 (90 to 316), 2020 (258 to 516) and 2024 (728
  to 962). 2025 has a roster for the first time. The journals print no
  roster for the Senate in 2008, 2010, 2018 or 2020, or for the House in
  2014.
- MCP server (`azlex-mcp`, stdio) with 14 tools: section text as of a year
  or date, section history joined to the acts that changed it, diffs,
  citations, acts, full-text search, ballot measures, vetoes, governor's
  messages, legislators, committees, officeholders and coverage. Every
  result carries `coverage` and `caveats`.
- Citations: statute snapshots, acts, vetoes, governor's messages, ballot
  measures and rosters carry a ready-made citation to the azleg.gov page,
  Wayback capture or Session Laws volume and pages they came from; the
  `coverage` tool and `MANIFEST.json` list the sources.
- `azlex-mcp fetch-data`: downloads the index from the latest data release
  and checks it against the release manifest.
- The `azlex-statutes` agent skill, and a Claude Code plugin bundling it
  with the server.
- The pipeline: Scrapy crawlers for azleg.gov and the Wayback Machine, OCR
  ingest of the scanned Session Laws (1912 on), the session-law splitter
  and act parser, and the SQLite index build.
- `server.json` for the MCP Registry (not published).
- Acts of sessions whose Session Laws volume is not printed yet (2025, 2026)
  are read from their chaptered versions on azleg.gov
  (`scripts/spiders/chaptered_laws.py`, from the Wayback Machine or the
  site itself at its crawl delay; `azlex_tools/session_laws/legtext.py` writes them as a
  session-law tree). Such an act carries the new `chaptered_version` caveat
  and cites the page it came from. The 2026 session (57th Legislature, 2nd
  Regular) is in `data/sessions.yaml`. A chapter that Wayback holds only as a
  PDF is now read with `legtext.pdf_to_html`. That brings Wayback's coverage
  to 227 of 2025's 265 chapters and 50 of 2026's 264. On the 43 chapters
  Wayback holds both ways, the PDF and HTML readings agree on every unit.
- `get_act` returns `without_signature` for a bill that became law without
  the governor's signature, read from the act's closing note (2022 ch. 387;
  1979, 2006, 2007, 2009).
- Veto letters for 2025 and 2026, whose volumes aren't printed yet.
  `scripts/spiders/veto_letters.py` takes each from its Wayback Machine
  capture, or from azleg.gov when Wayback has none (`-a source=live`). The
  letters are scans, so `azlex_tools/governor/govlettr.py` reads them with
  Tesseract and writes `vetoes-azleg.md`. `azlex_tools.governor.vetoes` uses that
  file for `vetoes.md` until a volume prints the letters. A letter's bill is
  the one its file is named for: one letter often vetoes several bills, and
  azleg.gov posts a copy under each. `get_vetoes` cites the letter's URL.
  So far Wayback has supplied 170 of 2025's 174 letters and 41 of 2026's
  151.
- `azlex_tools/elections/sos_canvass.py` reads ballot-measure votes from the
  Secretary of State's official statewide canvass (a scanned PDF). A row's
  total is kept only when its county figures sum to it. The reading goes in
  `ballot-measures-canvass.md`, and `azlex_tools.elections.elections` fills the
  session's file from it. This adds the 2024 general election's 13
  propositions, whose volume isn't printed yet, and the May 2010 special
  election's Prop. 100, which no volume prints. For 2022 it adds Prop. 309
  and the missing figures of Props. 308 and 310; every figure the volume
  also gives agrees.
- `scripts/compare/check_openstates_chapters.py` compares the index's chapters,
  bills and approval dates with an Open States extract. For 2017-2024 every
  chapter's bill agrees. Where the approval dates differ, the printed volume
  was checked and kept.

### Changed
- The index build parses acts, and finds the citations in compilation sections and
  act units, in worker processes (`azlex-index --workers`, default the cores less
  two, at most 12), indexing them in the same order: the same index in 20 minutes
  instead of 43 on the Mac. Each step's seconds are logged and kept in the stats
  as `phase_seconds`.
- `get_act` for a chapter numbered between chapters the index holds for the
  session now says the act was enacted but its pages are missing from the
  scanned volume or were not read (Laws 1977, ch. 25 is on a blank page), not
  just that there is no such act.
- Coverage notes for three special sessions that enacted no acts (2006 1st,
  2010 9th, 2011 4th), as their volumes' order of acts shows.
- Committee rosters for 2017-2024 also read member pages captured without a
  session in the URL. Such a page shows the session current on its capture
  date, so it is placed by that date. If its committee IDs belong to another
  session, it moves there, or is left out when they point to several. The
  spider also reads the 2017 site's older path (`Senate/Senate-member/`).
  Senators per roster: 2017 18 (was 7), 2018 7 (2), 2019 29 (7), 2020 30
  (10), 2022 33 (23), 2023 32 (none), 2024 32 (none). House rosters grow the
  same way. For 2024, 8 senators' pages come from Common Crawl, under a
  one-time exception approved (ADR 0004); its script is kept out
  of git.
- The distribution is named `azlex-mcp`, so `uvx azlex-mcp` installs it.
- Citations name a special session ("Laws 1987, 3rd S.S., ch. 1") and cite
  resolutions by number ("S.C.R. 1033 (2011)"); scattered pages are cited
  as runs ("PDF pp. 5, 7-10"). A chapter number that two sessions of a
  year share raises the new `ambiguous` caveat.
- Member and official names are shown given name first in normal case
  ("Steve Gallardo" for "Gallardo, Steve"); the printed form is kept as
  `name_printed`. A home town is shown as the Arizona place it names
  ("Tucson" for an OCR'd "TUESON"), the printed form kept as `home_printed`.

- `get_vetoes` with one `bill` returns the letter's text by default.
- `get_ballot_measures` matches a year as the election's as well as the
  volume's (`matched_on`), and a canvass preamble read as a description is
  replaced by the measure's title (`description_source`).
- A chapter printed as a resolution ("CHAPTER 203 / HOUSE JOINT RESOLUTION
  2001") is indexed as that chapter with the resolution as its bill;
  `get_act(2021, chapter="HJR-2001")` finds it.

### Fixed
- Three more closing-note wordings: "... not having been filed with his
  objections, will become a law the 1st day of January, 1971" and "withoutthe
  Governor's signature" mark 3 acts as having become law without signature
  (Laws 1969, ch. 146; 1972, ch. 191; 1991, ch. 322), and "Approved by the
  Governor ~ May 26, 1977" with a tilde for the dash dates 2 acts (11 read, 9 of
  them agreeing with the table of acts).
- An approval line of 1912-1941 followed by a comma ("APPROVED JUNE 23, 1933,
  State of Arizona ...", where the next act's running head is run in) is read:
  26 more acts dated, 3 more agreeing with a date read elsewhere.
- An act filed "without the Governor's signature" (the closing note of 1934 and
  1989-1997: "This bill having remained with the Governor five days ... was
  filed in the Office of the Secretary of State, April 17, 1991, without the
  Governor's signature"), or that "became a law" after remaining with the
  Governor (1915-1927: "... it became a law this 7th day of March, A. D., 1919"),
  is marked as having become law without signature: 27 acts, among them Laws
  1989, ch. 212, that showed only a missing approval date.
- Effective dates in older wording are read: "The provisions of this act shall
  become effective on July 1, 1961" and a clause under a "Delayed effective
  date" heading give 238 acts (1950s-2000s) their stated date, not the general
  one; and "It is therefore declared to be an emergency measure", where the
  heading was misread ("Emergenc", Laws 1976, ch. 11) or the margin's line
  numbers run into it ("to be an 13 emergency measure"), makes 360 acts
  emergency measures. A clause marked as failing its vote ("Emergenc Not
  Enacted"; "Failed to pass the House with sufficient votes to enact the
  emergency clause", Laws 1961, ch. 5) is not one. Against the 1972-1980 table
  of acts, 50 of the 52 new emergency acts it lists agree.
- An act's approval date lost by the OCR is also read from the vision models'
  readings of the page before its last, when the next page's running head was
  split onto the act's last section (Laws 1976, ch. 11: the approval line is
  in italics with a diagonal rule through it, which Tesseract drops). On the
  act's first page this needs the act's own heading.
- Splitter: an act section whose label the OCR read in lower case ("sec. 10.")
  opens its own section when its number is the one due; 190 sections were
  inside the section before them (most 1912-1962; Laws 2000, ch. 135, sec. 10).
- Effective dates (2026-10-28): 132 Proposition 108 acts ("effective immediately
  on the signature of the governor") take effect on signing, not on the general
  date; 83 acts whose emergency clause is marked "[Emergency Not Enacted]", or
  whose "Emergency rules" heading was read as an emergency clause, take the
  general date; 7 acts whose emergency clause sits outside its own section
  take effect on signing; a conditional enactment naming A.R.S. sections
  conditions those sections, not the whole act (conditional acts 235 -> 151).
- A repeal or transfer of a whole title, chapter or article reaches a section
  only when the section existed then: Arizona often refilled a repealed number
  (title 32, chapter 5: repealed 1958, new sections 1984), and those later
  sections showed the old repeal. Scoped repeal events: 5,638 -> 1,461.
- The act parser reads 342 more A.R.S. changes the low-confidence triage found:
  sentences the splitter left inside another unit, compound repeals, misread
  scope titles, verbless amendments, captioned added articles; low-confidence
  A.R.S. rows 1,396 -> 1,053.
- 49 acts that had no title now have one. For 27, the heading has no "AN
  ACT" line, and the title is read from between the chapter and bill lines
  and the enacting clause; no other title or bill changed. For 22, the OCR
  lost the title, and it comes from the vision-model readings of the
  heading page (the GPU worker, 85 pages). Both readers must give a title under
  the act's own chapter heading, and the two must agree. `acts.title_source`
  records which.
- 15 more sessions before 1997 have their dates, read from vision-model
  readings of their title pages and Secretary of State certificates
  (the GPU worker: GLM-OCR and DeepSeek-OCR-2, 267 pages). A date counts where
  two readers agree on it and no other date has two. These include the 1917,
  1923, 1947, 1955 and 1987 regular sessions and ten special sessions.
  Seven sessions are still undated: their readings conflict or give no
  adjournment.
- 1912 (the 1st Legislature), from a check another session ran through the
  MCP server:
  - Both sessions now have their dates (`scripts/diagnostics/session_dates.py` reads
    the title-page wording "Session begun on the eighteenth day of March,
    A.D. 1912 ..."), and the loader accepts the 1st Legislature in 1912.
  - Act headings printed "AN. ACT" now read, and a title ends at the
    enacting clause as OCR prints it ("Be tt Enacted") or at a "WHEREAS,"
    preamble.
  - An act's bill is taken only from above its title. A bill the title
    names is one the act amends: 11 such bills (8 in 1912) are dropped,
    and no other bill changed.
  - `subject` ignores a "relating to" inside a repeal, and passes over a
    last clause that is only a tail ("and Making Appropriation Therefor",
    "with an Emergency Clause").
- A committee seat a member left during the session ("Appropriations ( until
  03-20-2024 )" on the member's page) is no longer a separate committee. The
  date moves to the role ("member until 2024-03-20"), so 2017-2022 rosters
  list each committee once. No seats changed.
- A ballot measure whose volume prints only the governor's proclamation now
  takes its title from the proclamation's summary ("PROPOSITION 306: Amends
  Sections 16-948 and 16-956, Arizona Revised Statutes; ..."). Its sections
  become title-only mentions, linked to the section history: 2018's Prop.
  306 and 2022's Prop. 308.
- An act that adds a whole title with no title in its subject ("Arizona
  Revised Statutes, is amended by adding title 47") now scopes the added
  sections to that title. As a result, 642 added sections from 1984 ch. 77
  (Title 47, the Uniform Commercial Code) and 1973 ch. 75 (Title 14,
  decedents' estates and trusts) are now high confidence; they were low.
- A code chapter or article that an act adds, which the splitter files in its
  own sub-directory, is now read with the act section that adds it. Each of
  its section headings is now an `add` (1997 ch. 150's new title 42, chapter
  3, and about 1,500 sections across 100 acts, 1973-2022).
- A code chapter cited across a line break ("... UNDER 18 UNITED STATES CODE /
  CHAPTER 44,") no longer opens a sub-chapter. Four citations were affected;
  in 2021 ch. 348 the act lost its later text and its approval date.
- A "CHAPTER" line whose number has no real digit ("CHAPTER oy", Laws 1975
  corrected edition, ch. 69) no longer opens a sub-chapter. In that act it
  had swallowed 38 pages; the volume now splits with no gaps.
- The fuzzy chapter-heading pattern no longer reads "CHARTERS." as a
  chapter (1993 H.C.R. 2007, a 1912 index line).
- The act parser reads more OCR-damaged citation sentences:
  - a damaged code name ("Arizona a Revised Statutes", "A.R.S.");
  - a number split by a space ("41-28 17"), checked against the title;
  - a hyphen read for a decimal point ("42-227-01");
  - "amended effective ... by adding";
  - renumbers into a decimal article ("article 2.1");
  - an added article whose first heading runs onto its caption line.
  From 1997 on, about 200 low-confidence rows are resolved and 358 changes
  added. About 25 wrong high-confidence changes are dropped, such as
  "amend 41-28" and phantom repeals from range punctuation.
- An act section heading with OCR debris before it ("_.See. 159. Section
  28-2269, Arizona Revised Statutes, ...") is split into its own unit. It
  must be the section that comes next in order and must name its statute.
  12 sections recovered in 8 volumes, 1985-2021.
- An act section whose citation sentence the OCR left unreadable takes its
  changes from the vision-model readings of its page (GLM-OCR and
  DeepSeek-OCR-2), but only when:
  - both readers give the same changes;
  - their passage matches the OCR's;
  - the verb and title number still legible in the OCR agree.
  Such a change carries `basis` "read by ...". 60 sections from 1997 on are
  recovered this way, three of them correcting a wrong number.
- When an act's body and title read different section numbers, and only the
  body's is in a compilation, the index takes the body's: 42-17106 rather
  than 42-7106 (Laws 1998, ch. 1), 41-2409 rather than 11-2409 (Laws 2022,
  ch. 311).
- Approval dates OCR'd as "May &, 2019" or "May I 1, 2023" are read. A day
  repaired this way is dropped if it would fall after the filing date.
- The session-law splitter: resolutions headed "No." in mixed case (1917-
  1967); quoted model statutes (2012-2016) and "Subdivision" headings (1927)
  no longer open sections; election-results pages (1985 on) keep each
  proposition's title and text together and leave canvass and tally pages
  out; proclamations that quote resolutions (1954-1973) no longer open them;
  a 1954 appendix is its own unit; governor's messages and referendum
  indexes are back matter; section headings the OCR damaged ("Sec. §.",
  "Sec. S.", "Section J.", "sec. 6.") are cut where they are the number due
  and name their statute. Duplicate chapter numbers 176 to 93; acts with no
  section read 62 to 38.
- The act parser reads "amended by enacting", OCR-damaged ", Arizona Revised
  Statutes," and section numbers ("41-]758", "12-70lc"), "the following
  sections are repealed:" lists, "renumbered, respectively, as" and junk
  before "to read": about 300 more section changes, most in 1960-1979.
- Vetoes: letters that only sign a bill or let it become law without
  signature are no longer counted as vetoes; every bill of a "vetoed the
  following bills" list is read; old "with my disapproval" letters are
  kept, and to 1971 the letters printed beside each vetoed bill are read
  (1939-1971 gain about 40 vetoes). 2017-2024 now agrees with Open States
  in all but a line-item veto (2022 HB 2862) and twelve budget bills a letter
  names only as "twelve other".
- Acts approved by the "Govemor" or "Govermor" (OCR), or on a damaged line, get
  their signed date, as do capitalised and ordinal dates before 1942
  ("APPROVED FEBRUARY 9TH, 1933"): about 770 more acts.
- Checked against LegiScan (2010-2024): signed dates with an "l" read as "!" ("Apri! 14, 2010") or a 1 as "]"
  ("May I], 2023") are read (about 30 more acts); an act whose heading the scan lost takes its bill from the
  volume's printed chapter tables (`bill_source` "table"); veto letters that "reluctantly vetoed" a bill or say
  "I'm vetoing" are read, and a veto letter quoting "page 8, lines 1 through 6" is no longer taken for a
  line-item veto (2011 SB 1041, 1201, 1316; 2016 HB 2524).
- Approval lines damaged in other ways are read: "…pproved", "Appro by" (1975-77), "Approved. by", "the. Governor",
  abbreviated and misread months ("Feb.", "Apri]", "J uly", "Mareh", "Mas"), "June'19", and a day with a digit too
  many ("March 138, 1947"), taken only where it falls just before the act's filing date.
- Rosters: a district's second member is read past a speck before the name ("P Karen Fann"), an accented name
  ("César Chávez", missing 2017-2022) and "R : Phoenix"; "MESNARD, |]. D R" is J. D. Mesnard, Republican, not a
  Democrat named "MESNARD,". The 2015 House is complete.
- A resolution or memorial asked for by number ("HCR 2004", "House Joint Resolution 2001") is found as itself, not as
  the bill of the same number (`get_act(bill="HCR 2004")` returned H.B. 2004); a veto letter naming a resolution is
  read (2012 HJR 2001).
- Ballot measures: a later election's heading ends the measures of the one before ("2016 GENERAL ELECTION RESULTS"
  after the May special: Prop 205's votes went to Prop 123); a canvass's totals column is read (Props 123 and 124,
  May 2016); a number read only from a county tally table is no measure. Regenerating every session's results now
  gives the reviewed files (2005, 2015, 2017 and 2019 had been restored by hand).
- Resolutions and memorials have their titles ("A CONCURRENT RESOLUTION APPROVING ...", 2,100 more). Linking a
  referred resolution to its proposition uses them: 2000's SCR 1001 (the Auditor General's appointment) is no longer
  2001's Prop 100, and 111 resolutions are linked (from 105), among them 2015's HCR 2001 to Prop 123 and the 2022
  general's Props 130 and 131.
- Second readings by vision models (`azlex_tools.ocr.vlm`, `data/azmemory/vlm/`, `scripts/import_vlm.py`), used only
  where checked. A ballot measure the page OCR gives no votes for takes the figures two independent readers agree on
  for that measure and side on every page (`votes_source`, with an `ocr_text` caveat): 1976's Props 100, 101, 104, 106
  (yes), 107, 108 and 300 and 2022's Props 128 and 310 (no); 2022's Prop 308 no stays empty, the book printing it
  1,189,877 and 1,189,872 and no reading's counties adding up to either. A roster's members are merged member by member with a reading of the
  pages, taking its names and districts and either reading's party (`second_reading` in `members.md`): 2010-2014,
  where the 2012 Senate districts were misread (Biggs 22, not 11) and the 2014 House lacked three members.
  Checked by an adversarial review: a reader's figure counts only as a clean total no smaller than the row's
  counties, under a measure heading the readers and the page OCR agree on (the same resolution, a number named
  once), with halves paired on their shared column and every filled side within the election's range; a page-OCR
  figure is corrected only where the readers agree and their county figures add up (2022's Prop 130). An appointee
  takes the district above only when starred in a list in district order; names lose their footnote stars.
  Scaled from the pilot to every hard page: GLM-OCR read all 1,901 (rosters from 1967 and every results page) and
  DeepSeek-OCR-2 (MIT) is the second reader of the results pages. Roster seat-count problems from 1967 fall from
  154 to 29, and 2010-2024 members found in LegiScan's rosters rise from 1,191 to 1,198 with no member lost. The
  merge now ignores a table cell holding a district's two members ("Jennifer PawlikJeff Weninger"), a county read as
  a member, and a reading's district that would overfill a district the page OCR's would not; a line whose party
  mark the reading lost ("10 CLODFELTER, Todd Tucson") still gives its district; a misread is dropped only on its
  own page and district, or where the chamber has more members than seats and it looks like a member the reading
  holds; a reading's math marks ("($R$)$^1$") read as print, and names lose leading stars. Checked against the page
  images for about 40 changes from 1967 to 2009: the new version matched the page in 36. A page-OCR ballot figure is corrected
  from the one figure a reading's county cells add up to, which two readers read, and any other figure the book
  prints for it is noted (2022's Prop 130, printed 1,478,503 in its results box; 2008's Prop 201 no, 1,655,410).
  DeepSeek-OCR-2 has now read all 1,646 results pages (the second OCR worker's run and, through vLLM, the GPU worker's), which
  corrects three 1992 figures (Prop 104 yes 732,030, Prop 105 no 590,818, Prop 200 no 889,722, so Prop 200 failed)
  and fills 1976's Prop 107. Where readers differ on a side the page OCR lacks, the counties' sum two of them read
  settles it (1976's Prop 106 yes, 225,488, against a third reading's 225,498).
- Section histories: a number repealed or renumbered away and later added again by another act starts a new section
  (`reused_number_eras`, the `number_reused` caveat): 41-1517's 2002 clean-fuels section, 2005 film credit and 2022
  motion-picture credit are told apart, and 36-2803's 1981 repeal no longer heads the medical-marijuana section's history.
  A repeal later amended, or a re-enactment under the same heading, stays one history; each era says what shows the
  reuse (snapshot headings, the headings the acts print, or only the order of events). An act with no effective date
  is placed in its own year.
- Session laws: a "CHAPTER 6." line ending a citation ("PURSUANT TO TITLE 41, / CHAPTER 6.") no longer opens a chapter
  (19 volumes, 1974-2022), so 2010's Prop 203 adds all of chapter 28.1 (36-2801 to 36-2819), with headings the reflow
  ran onto the paragraph above ("... THIS CHAPTER. 36-2803. Rulemaking", about 125 more adds). The act parser reads
  repeals of several chapters or articles ("Title 42, chapters 2 through 7 and 10", 1997 ch. 150), renumbering
  sentences it missed (a unit's second sentence, ranges, "renumbered from and after ... as": about 600 more
  renumberings), "as section 49-41]" as 49-411, and no longer takes a section number alone on its line for an added
  section (1997 ch. 257's "42-1241."). An act's subject loses the page's legend ("2154 Additions are indicated by UPPER
  CASE").
- Rosters: a vision-model reading's table cell holding a district's two members is split (2020: Joanne Osborne, House
  13, was missing); "DeGRAZIA," is a surname, not the county Graham; a reading's HTML entities are decoded ("Denise
  "Mitzi" Epstein"); "T.J." keeps its period. An office the page OCR garbled is taken from the reading's officer
  lines (2020's Fann and Bowers, 2024's Majority Whip Teresa Martinez, presiding officers 1988-2003), and a staff
  officer's name in the reading's spelling. A member starred in the list takes the footnote with as many stars as a
  note ("*Sworn in January 8, 2018 to replace Steve Montenegro ..."), matched by given name and surname, never for a
  count two footnotes or two members share: mid-term changes now show in 2006-2024. "Red-Mesa" is Red Mesa, not Mesa.
  2019's and 2021's readings, which run a district's two members together ("Timothy DunnJoanne Osborne", both parties
  in one cell in 2021), are split where a lowercase letter meets a capital, a misread party cell left to the page OCR; five names both readings got wrong are put right from the page image
  (McElhaney 1973, Harelson 1977, Terán and Chávez 2021, Pingerelli 2022), while the book's own misprints ("Leski",
  2009) are kept.
- Officials: the state, court and congressional officials are taken from a vision-model reading of the officials page
  where every page has one (63 of 76 sessions): "TT KATIE HOBBS", "Hmeotconnor" and "RRSUPRRON JANICE K. BREWER" read
  as Katie Hobbs, Jim O'Connor and Janice K. Brewer, and 2023 lists all 29 officials (from 21). The page OCR still
  gives a name's spacing the reading lost ("TOMO'HALLERAN"), a member the reading missed, and each justice and
  commissioner their body; "STATE OF ARIZONA" is no governor (1960-1972).
- `get_committees` for a session with no roster names the same legislature's session that has one (2025: the 57th
  Legislature's April 2026 snapshot), and the coverage text says what is held.
- Committees 2017-2024: azleg.gov's redesigned site shows a member's committees on the member's page, so the rosters
  are rebuilt from those pages as the Wayback Machine captured them (`scripts/spiders/member_committees_wayback.py`,
  `azlex_tools.people.committees --member-pages`): every regular session from 2017 to 2024, as whole as the captures (31
  senators' and 68 representatives' pages in 2021, 2 senators in 2018, no senators in 2023-2024); `source` says how
  many pages each rests on.
- Malformed inputs answer with a `not_found` caveat instead of an error (a
  partial date such as `as_of="2015-06"`); paging never loops on a zero or
  negative size; a very large act lists its first 200 units and changes
  (`act_section=` gives one unit's); years may be passed as numbers.
- A resolution a later volume reprints with the election results is no
  longer counted twice, and is linked to its proposition and vote
  (`referred_as`); a ballot measure links to its own text (`act`).
- Governors 1919-1970 are read from their signatures and proclamations
  (Phillips, Moeur, Stanford, Jones, Osborn and Garvey were missing); the
  volumes of 1912-1918 and 1929 name no governor.
- `fetch-data` downloads the manifest and the index from the same release,
  says when a download was cut short, and names the URL of an HTTP error.
- The index is built beside the old one and moved into place, so a running
  server never opens a half-written file; the server looks for `dist/` only
  in its own checkout.
