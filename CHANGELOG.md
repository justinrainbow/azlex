# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[Semantic Versioning](https://semver.org/). Data releases in
[azlex-data](https://github.com/justinrainbow/azlex-data) are tagged by
build date and listed there.

## [0.3.0]

Comes with the data release after v2026.12.10, with the server changes it needs. Against v2026.12.10's index, counting
change rows by act, act section, action, section and new number: 2,411 rows gained in 478 acts, 289 removed in 90 acts,
and 1,789 rows whose own day, kind, applies-from day or uncertainty differs. Rows that only gain the chapter or article
they sit in are not counted. No human reviewer has checked these figures; rows marked "read by machines" were read by
two vision models that agree, and dates "settled by reading the act's words" were read by machine from the index's
texts (`data/review/date_settlements.tsv`, ADR 0017).

Those figures were counted on the build before the last. The released index differs from it in three places, all from
review rows: Laws 1986, ch. 281, sec. 2 renumbers 9-1262, not 9-1252, as 35-822 (a human reviewer read the page a
second time, row 1628, which withdraws row 724's reading), and two stray low-confidence mentions of numbers no section
has are gone (86-540 in Laws 1990, ch. 363, sec. 10 and 68-1203 in Laws 1986, ch. 390, sec. 25; rows 1580 and 1589,
which the build had not applied).

### The server

- Three new caveat codes:
  - `date_settled`: in `get_section_history`, a change whose date a row of `data/review/date_settlements.tsv` gives or
    notes, in the row's own words: the act's words the date rests on and who read them. A row that leaves the date
    unsure comes as `effective_uncertain` in the same form, and the general "no firm effective date" caveat is left out
    where every unsure change has its own. A change served as never taken effect no longer also carries the caveat that
    a later act moved its date, and neither does a change whose day a later act gives by name (Laws 1995, ch. 1, sec.
    11 on 15-824 and 15-825); changes that waited on one failed condition are named in one sentence; a scheduled
    repeal names its act as "Laws 2019, ch. 1, sec. 8", not as Council's list abbreviates it. A repeal a review row of
    this release repairs keeps the version its sentence names (28-304: "as amended by Laws 1978, chapter 56, section
    2"), so it is not served as the end of the whole section, unless the row stands for more than one item of a list
    (row 1453: 43-128.02's two 1978 versions) or the index holds no change by the act the version names (row 1471:
    43-123.47 as added by Laws 1978, ch. 198, whose add the index does not hold), where it ends the section; Laws 1974, ch. 185's repeal of title 36, chapter 5 does not
    reach five sections it newly reached in this release and that no act in the index brings onto those numbers again
    (36-506, 36-507, 36-509, 36-510, 36-525); a caveat is given once. 44-293.01, which a review row adds by an emergency
    act of a session filed under the next year, goes at that act's own day (added December 14, 1979 and repealed April
    23, 1980, not the other way); an act that takes a section out of a number and brings one into it, and dates the move
    in earlier, keeps the number going (Laws 2016, ch. 232 on 3-3498; Laws 1978, ch. 198 on 36-564), the two days as the
    act prints them, with a note in words that the old and new sections overlap until the later one; an article repeal in
    a measure the voters rejected does not reach a section placed in that article only by a later compilation (1985's
    Proposition 302 on 36-3311 and 36-3312).
  - `retroactive_in_part`: a change dated retroactively by a clause that names only part of the section (a subsection
    or paragraph). The day stays on the change, and the caveat quotes the clause and says which part it reaches; where
    the act dates several parts with several days, it lists each part with its day and says which day the change
    carries (`get_section_history`). 93 changes carry the note. Where our OCR misreads the clause and both vision readers print it, the caveat
    quotes their reading and says so (Laws 1990, ch. 239, secs. 2-5).
  - `amended_late`: the act's day is the day a later act moved it to, though that act itself took effect only on the
    new day (Laws 1995, chs. 132 and 147, moved by Laws 1996, ch. 76 from 1997-01-01 to 1997-10-01). Given by
    `get_act` for the act and by `get_section_history` for every section the acts touch.
  - In a section history each names its act in `act` (`year`, `chapter` and `session_slug`, and for
    `retroactive_in_part` the `act_section`), so a special session's act is told from the regular session's chapter
    of the same number.
- `sine_die_note`: a session that has convened and not adjourned has no `sine_die` and no `general_effective_date`,
  and says so in `sine_die_note` ("The session has not adjourned; no sine die or general effective date yet."), in
  `coverage`'s session rows, `get_legislature`'s session and `get_act`'s `coverage.session`. The 2027 session carried
  an invented sine die, 2027-06-30; it now has none until it adjourns.
- A chapter's or article's delayed repeal that a later act cancelled, or repealed before its day, carries
  `never_took_effect` and its caveat, as a section's own delayed repeal does (on v2026.12.08's index, 312 events
  gain the mark and 344 histories change).
- `get_act` and the section histories answer an act with a long applicability clause quickly (the slowest `get_act`,
  Laws 2020, ch. 37, from 2.1 s to 0.04 s), and the bill-file tools count their coverage in one pass (about 3 s to
  0.04 s for `get_bill_file`). Answers are unchanged.

### Effective dates

- **A day a later act moved.** Laws 1995, ch. 132 (the title 28 recodification, 1,414 rows) and Laws 1995, ch. 147
  (23 rows) take effect 1997-10-01: Laws 1996, ch. 76, secs. 306 and 307 moved their day from 1997-01-01. Such a move
  comes late (the moving act took effect on the new day), and this release serves it for these two provisions only,
  with the `amended_late` caveat; every other late move is held and listed in the build's validation. A later act
  that amends an earlier act's dating provision now moves the rows that provision dates, its amendments applied in
  order; a moved row's basis names the amendment ("as amended by Laws 2001, ch. 185, sec. 2, the last of 7
  amendments").
- **Repeals and retroactive days.** 31 repeal rows in 15 acts no longer carry a retroactive day their act's clause
  gives only to the sections "as amended by this act" or "as added by this act"; each takes the act's own day (for
  example Laws 1987, ch. 357, sec. 10's repeal of 32-1122: 1987-08-18, general).
- **Dating clauses read in more forms:** sections named with "§" or "§§", a "1" the scan reads as "|", "The remainder
  of this act", "except sections 2 and 8 thereof", lists that name "sections" again, statutes "as renumbered and
  amended by this act", "Sections 1 to 9, inclusive", a clause under any retroactivity heading, and a date broken
  over a paragraph. "After December 31, 1994" alone means the day after, as "from and after" does. A tax year
  "beginning after" a day keeps that day as printed. A transfer dated "from and after" in its own sentence takes that
  day (four renumber rows of 1998 move to 1999-01-01).
- **Conditions on other bills.** An act, or the statutes its clause names, that waits on another bill of the same
  session is dated where that bill became law, with a note naming it ("condition met: H.B. 2255 became law as Laws
  1997, ch. 222 ..."); the history serves `condition_met` and `effective_source` for such a change. A conditional
  clause naming some statutes makes only those wait, and a lettered clause settles part by part. Laws 1998, ch. 289,
  sec. 13 (13-3601) is in force 1998-08-21; Laws 2021, ch. 265, sec. 1 (36-2939) never took effect, as House Bill
  2521 became law (Laws 2021, ch. 86). A clause that waits on something besides the bill (a site selection, an
  approval, an appropriation, a vote) is not settled by the bill alone: Laws 1988, ch. 312, sec. 18 (42-1409) stays
  conditional with no day.
- **A statute number the scan misread in a conditional clause** no longer makes the whole act conditional where
  exactly one of the act's changes matches the number less one digit: Laws 1986, ch. 415 (24 rows) and Laws 1997,
  ch. 125 (6 rows) take their general dates, and only the sections the clause names wait.
- **Clauses read by two vision readers.** A dating clause our OCR misreads is read, for its dates only, as both vision
  readers print it, where the two readings agree, the OCR's sentence matches it closely and only section numbers
  differ (`data/review/clause_readings.tsv`). A row so dated says so at the end of its basis: "clause read by
  machines, not checked by a person: both vision readers print '...' (p. N) where our OCR reads '...'". The act's
  text as served stays the OCR's, and a reviewer's row is never moved.
- An act section "retroactive" to a day after its act took effect takes that day as a plain later date, with no
  applies-from day; the acts already served so are kept and listed for a reading. A change Council's table adds
  takes the act's clause date where the act already gives that date to the same statute; a change dated by an event
  with no calendar day takes the day Council's table gives.
- The 2026 acts are read again from regenerated text: Laws 2026, ch. 209 takes the general effective date,
  2026-09-12, and five scheduled repeals carry the days the 2026 acts set (45-118 in 2031; 41-608.04, 43-1086 and
  42-1009 in 2032; 45-615.01 in 2033).
- **The 1993 sixth special session's general effective date is February 10, 1994**, the ninety-first day after it
  adjourned on November 11, 1993, in place of the December 10, 1994 that Legislative Council's General Effective
  Dates page prints and that the last release served marked uncertain (`data/sessions.yaml`,
  `council_date_corrected`; the session's source note gives the reason). Every other 1993-94 special session in
  that table has the ninety-first day. Laws 1993, 6th s.s., ch. 1's changes take February 10, 1994; its secs. 2, 9 and
  10, which waited on H.B. 2003 (ch. 3, in force that day), take their own July 1, 1994 (sec. 53 A), the later day, by
  three date settlement rows; its amendment of 49-542 and its add of 49-542.03 take January 1, 1995 (sec. 53 B and
  C), by two more; ch. 3's two take February 10, 1994. The acts are no longer marked uncertain.
- **Doubts the last release showed are kept, and changes this release would have served sure are dated by their
  acts' words** (13 more date settlement rows, reaching 19 changes). Where this release's rules stopped a whole act
  waiting, some of its changes lost an uncertain mark though a later act repealed their version, or the clause that
  dated them, before their day: 46-441 (Laws 1997, ch. 219, sec. 55), 49-455 and 49-480 (Laws 1992, ch. 299, secs. 32
  and 37), 13-603 and 31-417 (the 1983-84 first special session's ch. 11, secs. 3 and 5) and that act's delayed repeal
  of 12-291 to 12-297 (sec. 10, itself repealed by Laws 1987, ch. 307, sec. 62) are served uncertain as before, each
  with the words the doubt rests on. Laws 1991, chs. 254 and 318's amendments of 5-113 and Laws 1998, ch. 270, sec.
  14's of 41-1750 never took effect (each version repealed before its day); 38-912 and 38-921 (Laws 1968, ch. 200,
  sec. 1) take July 1, 1968, uncertain (sec. 10 B gives January 1, 1969 for the state service); 13-4518 (Laws 1995,
  ch. 250, sec. 4) is uncertain as the act's other changes on the same clause are; 28-6991 (Laws 2019, ch. 211, sec.
  6) waits on Laws 2018, ch. 298's condition, with no day. A settlement row can now leave a change conditional with
  no day, and a row for every section of an act section reaches its repeal of an article.
- **A day stated in the operative sentence is kept where the act's condition is met** (2 more date settlement rows).
  Laws 1966, ch. 95, sec. 14's repeal of title 41, chapter 3, article 5.1 (41-571 to 41-585) takes July 1, 1967, and
  Laws 2000, ch. 375, sec. 3's amendment of 41-2306 takes July 1, 2001, the days their own words give; each was served
  on the day its act's condition on another bill was met, and each still shows that condition met. A dated row for
  every section of an act section now reaches its repeal of an article too.
- **A repeal whose day the words do not settle is marked uncertain** (1 more date settlement row), the day kept: Laws
  1986, ch. 415, sec. 22's repeal of 41-1651 as Laws 1986, ch. 211 amended it (sec. 28 A dates only the section as this
  act amends it, from and after October 31, 1986; the repeal of the other version may take the general day).

### Session laws: what an act changes

- **Added sections read where the OCR damaged them:** headings after a line number, an article caption or a page
  header; headings with a doubled period, a dash or a stray mark; headings printed without their period; a range whose
  end was misread, read from the unit's own headings; and units cut inside an added title at a quoted compact's
  "Section N.", folded back into the act section that adds it (1,280 adds gained, 1,273 of them in Laws 1981, ch. 1
  and Laws 1995, ch. 132).
- **Chapters and articles.** A lead-in that adds an article or chapter with its sections gives them that scope and an
  add row; a list of articles or chapters a sentence repeals or moves gives one row each; a numbered repeal list reads
  its chapters, articles and session laws, and a dated lead-in dates every item; a garbled "articie" or a chapter
  number printed with "I" or "l" is read.
- **Renumbering sentences** in three more word orders, and past a long unit's 6,000th character.
- **Review rows 1371-1514**, most settled by two vision readers that agree on the page: section numbers misread in
  adds, repeals and renumbering lists (Laws 1990, ch. 374's title 3 sections read as title 38, among others), printed
  renumbering tables, and trailing-letter misreads. A section number ending in a letter is read at low confidence. A
  review row now raises only its own act section's rows and writes its basis only there.
- **Review row 1552**, settled by three readers that agree on the page: Laws 1986, ch. 330, sec. 54 repeals the headings
  of title 32, chapter 10.1, articles 1 and 2, not the articles (the act's own sections transfer the articles' sections
  to title 41, chapter 16, or repeal them). The two article repeals read from it are dropped, so 22 sections are not
  served a repeal on 1986-08-13.

### Section histories

- A whole title's repeal ends an old section nothing later changes, and does not reach a section already repealed
  or renumbered away; a repeal that never took effect is no end.
- A chapter's repeal or transfer does not reach a number whose section had already ended, unless the act section
  names it; a chapter's transfer gives a section's new number where the compilations' headings settle it, and carries
  the sections another act added to it that day.
- A conditional change a law repealed before its condition could be met never took effect (Laws 1979, ch. 203; 1987,
  2nd S.S., ch. 4; 1995, ch. 147, sec. 22; 2015, ch. 13, secs. 1 and 2). An add whose act section a later law
  repealed ends with that repeal, marked uncertain: the law names the session-law section, not the statute section
  (20-1725, by Laws 1990, ch. 57, sec. 6). A session law's repeal in force the day a change was to take effect, or made
  retroactive to it, comes before the change.
- A section renumbered into a number after its title's recodification keeps the section the recodification ended as
  an earlier use of the number. An amendment of the section an act brings into a number follows the add or
  renumbering. A repeal of "the version as amended by section N of this act", the day another version begins, is a
  version repeal.

### Checks

- A new invariant: no change is made conditional through a misread number that some source (an act row or a
  compilation) holds as a statute. The build checks 44 invariants.
- `scripts/verify/check_series.py` runs CI's steps at every commit of a pull-request series; `sweep_no_args.py`,
  `sweep_exceptions.py` and `reviewed_not_found.py` sweep the tools over a real index and check that no review row is
  newly lost. The release checklist describes a release made by a tested pull-request series.

- Publishing a GitHub release now also publishes `server.json` to the MCP Registry: `publish.yml` gains a `registry`
  job that runs after PyPI has the files, with the azlex.ai key held as a secret of the `mcp-registry` environment.

## [0.2.0] - 2026-12-10

Comes with the data release v2026.12.10: the corrections are in the index it reads, the fixes in the server
and `fetch-data`.

### The package: the server, its tools' arguments and `fetch-data`

- A page a measure, veto or proclamation cites that is not text is left out of its citation rather than stopping the
  tool. The build refuses a page in `data/review/ballot_measures_added.tsv` that is not "<volume folder>/pNNNN",
  naming the row, and the invariants check that every entry of the index's page lists is text. The tests call every
  tool with no arguments, and `scripts/smoke_wheel.py` calls each tool that needs none that way too.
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
- An argument a tool does not take is said, not dropped silently. `get_act(year=2025, chapter="1")` answered "Give a
  year or session" as if no year were given, and `get_scheduled_repeals(before=...)` returned the whole list: each
  answer is the same as before, with an `argument_ignored` caveat naming the argument, the tool's own argument that
  may have been meant (`year_or_slug`, `date_to`), only one whose type takes the value given (a word is never sent to
  a yes-or-no or number argument; digits such as "2020" may go to a year), and the arguments the tool takes. A call that fails anyway
  (`get_section(citation=...)`, `section` missing) adds the same sentence to its error. `search`'s description gives a
  quoted phrase as an example.
- Arguments a tool does not take: only ASCII digits are offered a number argument ("２０２０" was offered year_from,
  which then refused it), a year-like value is never offered act_id or person_id (id=2020 is more often a year than
  act 2020), and before or after offered year_to, year_from, date_to or date_from now says the argument includes the
  year or day given where the word does not. A whole number too large for the index (amended_since with 40 digits
  failed inside the query) is answered with a plain message naming the argument and the largest number it takes;
  a digit string past that limit is offered no argument that takes a number, and the smallest integer SQLite holds is
  accepted. `get_act` takes a chapter as a number (chapter=1) and, given an act_id with a year, chapter or bill that
  name another act, says it used the act id and not the others (the argument_ignored caveat, its `ignored` naming them).
- `get_act`'s answer for a section an act lacks ends a list of more than 40 sections "and N more." rather than
  " ....", and calls a resolution or measure "this resolution" or "this measure".
- `fetch-data` removes the unfinished downloads (`.azlex.sqlite.*.part`, each up to the index's size) a killed run
  left in the data folder, saying how much it freed; one written in the last ten minutes is left, as another run may
  be writing it. A download writes each read as it arrives, so a slow one's file is never taken for a killed one's,
  and a file removed under a running download is said in a sentence.
- `fetch-data` writes its per-megabyte progress only to a terminal; piped to a log it writes the two closing lines.
- The server closes its index when it exits: Python 3.13 and later warned `ResourceWarning: unclosed database`.
- `scripts/restage_skill.py` writes the skill zip's folder entries and file modes as `stage_release.sh` does;
  `scripts/smoke_wheel.py` calls every tool over stdio through the installed `azlex-mcp`, as a client does (its
  `get_person` call had been given no person), and fails on an error, an ignored argument or a warning at the
  server's exit.
- `scripts/smoke_wheel.py` passes `get_act`'s chapter as a string.

### Session laws: what an act changes, and from when

- 22 changes a fixed sample of acts found missing are read (chapters 37 and 150 of every fifth year's regular
  session, 1915-2025, checked section by section against the printed text: 330 changes, 22 missing): 1990 ch. 37's
  adds of 44-403, 44-404 and 44-406 (the Uniform Trade Secrets Act's damages, attorney fees and statute of
  limitations, whose numbers our OCR lost), 1945 ch. 37's repeal of 70-224 of the 1939 Code from July 1, 1945 (held
  only as a mention in the act's title), and 1925 ch. 37's repeals of Civil Code paragraphs 4409-4415, 4417-4423 and
  4425-4428 (Revised Statutes of 1913), beside the 4404-4408 it held. Each is settled by the volume's text layer
  (with our OCR, for 1945 and 1925) and says so: read by machines, not checked by a person. And 1977 ch. 142's
  sec. 111, which our OCR numbers "Sec. 113" a second time, no longer reads as an amendment of 13-1206 under sec. 113
  besides its transfer to 13-3806 (the text layer and two vision readings print "Sec. 111."): 13-1206's history no
  longer shows the old section amended after it moved. 1947 ch. 75's secs. 1-4 amend 56-1003 and add 56-1003a,
  56-1003b and 56-1003c of the 1939 Code, which our OCR read as 56-1008, 56-1008a and so on (the text layer and two
  vision readings agree), and the title's misread mention of "56-10038c" is gone. 1945 ch. 37's repeal is served
  "on and after 1945-07-01", as the page words it: a review row can now date a change that way. 1977 ch. 104's sec. 12
  adds article 1.3 of title 11, sections 11-769 to 11-769.05: our OCR read three of its headings as "11-768,",
  11-789.01 and 11-765.04, so 11-769 was missing and 11-769.01 and 11-769.04 were held under those numbers (two vision
  readings agree on each, and the text layer on 11-769.04). 1977 ch. 142 sec. 123 renumbers 13-1311 as 13-3851, as its
  title and heading print (our OCR read 13-3351 in the body), and amends 13-3851: 13-351's history no longer ends on
  an amendment after sec. 11's repeal. A change settled by machines no longer says "read by machines" twice in its
  basis (609 review rows). Four sections added under numbers our OCR misread now carry the numbers the page prints:
  16-221 and 16-501 in 1979 ch. 209's new title 16 (read as 16-22t and 16-50f), 13-4305 in 1986 ch. 256 (read as
  13-4205, between 13-4304 and 13-4306) and 43-1151 in 1978 ch. 213's new title 43 (read as 43-1451, before
  43-1152). Two vision readings agree on each, and the text layer on the first three. 1986 ch. 128 sec. 8's delayed
  repeal (from and after December 31, 1988) is of title 28, chapter 7, article 8, as the page prints it; our OCR read
  "articie 8", and the repeal reached the whole chapter. The text layer and both vision readings agree. 1986 ch. 284
  sec. 2's delayed repeal (from and after June 30, 1991) is of 38-856, the section the act adds; our OCR read "38-3".
  Both vision readings agree; the text layer reads "38-85 ,".
  Four more delayed repeals name the sections their acts add, as the text layer and both vision readings give them:
  1988 ch. 294 sec. 8, 4-244.04 (our OCR "4-244 04"); 1990 ch. 375 sec. 19, 13-813 (our OCR "18-813") and 41-2411
  from and after December 31, 1993 (our OCR "1998"); 1991 ch. 175 sec. 6, 38-781.43 and 38-843.01 (our OCR
  "38-781.48" and "88-843.01"), repealed on December 31, 1992 as the page says, not the day the act added them. A
  review row reads a repeal the page dates "on" a day ("repeal 38-781.43 on 1992-12-31") as in force that day. Review
  row 1369: 1988 ch. 239 sec. 4 repeals title 37, chapters 1 and 2 on January 1, 1999 (our OCR: "Janvary"), read by
  both vision models; a date a review row gives is no longer marked uncertain.
- Acts: an added chapter's or article's section heading that the OCR read with a comma for its period ("16-972, Campaign
  media spending; ...", 2022 Proposition 211) is an add, beside the headings read the usual way and of the same title,
  on its own line, in mixed case and in their numbering: after the heading before it and before the one after it, and,
  ahead of a decimal run, the run's base. "16-973, Arizona Revised Statutes" and "36-102, Laws 1990" are citations; 1977
  ch. 104's "11-768, Weter dnprovement district defined" ahead of 11-769.01 to 11-769.03 is 11-769 misread, and as 8 is
  no OCR slip for 9 it is no add at all (11-768 is 1976 ch. 161's section). Such an add keeps its number: it is no OCR
  slip for a number the act's title cites (1977 ch. 142's 13-2911 is not the title's 13-291), and its heading confirms a
  number no compilation holds (2021 ch. 187's 41-151.24 is not 41-151.21). A heading the caption under an article's
  title already read with a comma (1977 ch. 40's 12-2451 and 12 others) keeps the caption's reading and basis. 2022
  Proposition 211 now adds all nine of 16-971 to 16-979 (`get_section_history` for 16-972 had no event). Measured by
  parsing every act of the v2026.12.08 tree before and after: 76 of 32,125 acts gain 108 adds (1974-2023) and lose
  nothing; 90 of the sections are in a compilation, 14 more have other acts' events, and 4 only this act's (1974 ch.
  133's 3-394, 1975 ch. 69's 10-149, 1985 ch. 331's 6-918, 1988 ch. 315's 36-3424), each a heading in its chapter's
  sequence. An index built from the tree adds 77 act_sections rows; 31 rows that only Legislative Council's table (25)
  or azleg.gov's chaptered version (6) gave are now read from the act's text as well, and 2012 ch. 213's listed repeal
  of 36-2999.54 is now its article's repeal, as for the article's other sections. Verification passes in full.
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
- Where an act amends two or more versions of a statute (the one in force and one a delayed or conditional date holds
  back) and a conditional clause names one of them ("Section 41-2124.01, ..., as amended by Laws 2007, chapter 292,
  section 13 and this act, does not become effective unless ..."), only the act section amending that version waits on
  the condition; the act's other changes to the statute take their own date. Where Legislative Council's table gives a
  value for a version without naming the act section, the value goes on the row that amends that version, not on the
  first row of the statute. 38 rows of 34 acts (2005-2025) change, each read against the act and Council's table:
  - conditional to the act's own date, on the version the clause does not name: 2005 chs. 104 (41-2124) and 325
    (13-703.01); 2006 chs. 56 (45-596), 264 and 308 (38-881), 299 (sec. 19's repeal of 41-2123); 2007 chs. 87 (38-881)
    and 209 (45-596); 2008 chs. 38 (42-3202.03), 77 (41-2124.01), 144 and 185 (38-881); 2009 chs. 35 and 83 (38-881);
    2010 ch. 200 sec. 53 (38-881, emergency); 2011 ch. 163 sec. 1, 2019 ch. 141 sec. 1 and 2025 ch. 122 sec. 1
    (49-542); 2012 ch. 207 sec. 3 (13-752); 2018 chs. 42 (38-885.01) and 260 (28-2294); 2021 chs. 417 (42-5061,
    42-6004) and 443, 2022 chs. 43 and 321 (42-5061), 2022 ch. 43 sec. 4 (42-6004);
  - conditional to a date from the act's own section: 2019 chs. 89 and 120 sec. 2 (28-101), effective September 1,
    2020; 2021 ch. 266 sec. 3 and ch. 412 sec. 7 (42-5061) and 2022 ch. 321 sec. 12 (42-6004), retroactive;
  - a Council date moved off the wrong row, which takes its act's date: 2007 ch. 253 sec. 3 (38-857, emergency, not
    July 1, 2008), 2010 ch. 142 sec. 1 (the repeal of the old 15-248.01; sec. 3's repeal of the new one keeps July 1,
    2016), 2010 ch. 332 sec. 9 (15-342; sec. 10 keeps July 1, 2013), 2012 ch. 156 sec. 1 (23-1026; sec. 2 keeps
    January 1, 2013);
  - newly conditional, the version Council marks C: 2008 ch. 301 sec. 40 (13-752) and 2010 ch. 200 sec. 54 (38-881).
  - a version in a year's list of chapters ("as amended by Laws 2018, chapter 9, section 1, chapter 163, section 1,
    ..."), each item read, not the first only, so the act section whose amending sentence cites the whole list waits
    and the one amending another version takes the act's date (11 rows): 2018 ch. 104 sec. 8 (42-2003); 2019 chs. 157
    sec. 6, 161, 162 and 261 sec. 5 (28-6991), 163 sec. 23 and 189 sec. 3 (42-6004), 273 sec. 7 and 288 sec. 1
    (42-5061). Council lists the conditional rows of 2018 ch. 104 and 2019 chs. 163 and 189 and none of the others.
    2019 chs. 89 and 120 sec. 1 (28-101) leave "conditional" for the act's general date, as Council gives it;
  - a delayed or retroactive date naming one version of a statute the act amends twice dates only the act section
    amending that version, as a conditional clause does ("Section 28-101, ..., as amended by Laws 2018, chapter 306,
    section 2 and this act, is effective from and after August 31, 2020", 2019 ch. 89 sec. 7). 31 rows of 21 acts change
    their date (1989-2024), each read against the act and Council's table: the other version's row takes the act's
    general date (1989 chs. 80, 234, 264, 282; 1999 ch. 175 and 2000 ch. 193, 12-116; 2000 ch. 193, 42-1201 and 49-203;
    2003 ch. 155, 48-3713, sec. 12 and sec. 14's repeal of another version; 2003 ch. 265; 2013 ch. 2; 2016 chs. 241 and
    371, Council G; 2019 chs. 89 and 120 sec. 1, Council G) or, for a retroactive clause, keeps the act's date (1995 ch.
    200 secs. 3 and 8, 1999 ch. 270 sec. 2, 2006 ch. 331 sec. 4, 2024 ch. 235 sec. 1, Council G); 2010 ch. 312 secs. 4
    and 8 take subsection B's "taxable years beginning from and after December 31, 2017" for the version it names, not
    subsection A's retroactive date; 2014 chs. 54 and 263 take Council's "G (RET)" for the rows it lists that way, not
    the other version's January 1, 2015. Four more keep their dates, now from the act's own clause rather than Council's
    table (2012 ch. 296, 2014 ch. 7, 2011 2nd special ch. 1 secs. 96 and 113).
  - a dating part naming sections "as renumbered and amended by this act" is read (2016 ch. 232 sec. 59 D): secs. 25-29
    (3-3491 to 3-3498) take its "from and after June 30, 2016", sec. 25 beside part F's date for the repeal of the 2015
    version (Council gives G for all, the date being before the act's general one: release checklist).
- Effective dates the acts give by counting from another day are computed, with the row's basis saying so: "the
  first Sunday following ninety days after the close" of the session (Laws 1971, ch. 172, 44 rows, August 15, 1971;
  1974 ch. 155, 6 rows, August 11, 1974), "the first of the month following the date it would otherwise become
  effective" (1974 ch. 139, 27 rows, September 1, 1974; 1981 2nd S.S. ch. 2 secs. 8, 22, 23 and 25, November 1, 1981,
  which were given the general date October 24, 1981), and "six months after the effective date of this act" (2025
  ch. 66, 36-2069, March 26, 2026, as Council's table gives it). 2016 chs. 359 and 368, "applies to taxable periods
  beginning the first day of the month following the general effective date", take the general date, August 6, 2016
  (Council's "G"), and apply from September 1, 2016; they had no date. No other act's or row's date changes.
- Session-law parser: a conditional-enactment clause is read by what its subject names, in either form ("section 3
  of this act" or "§ 3 of this act"). "This act shall not become effective unless the voters approve § 3 of this act"
  makes the act wait, not § 3. "The provisions of this act, except § 3 of this act, shall not ..." makes the act wait
  and gives § 3 the general date. "Section 41-104 ..., as amended by § 3 of this act, and § 1 of this act shall not
  ..." holds § 1 as well as 41-104. "Sections 1 and 2 of this act and § 3 of this act shall not ..." holds all three.
  Parsing every act before and after changes two:
  - Laws 1970, ch. 159 is conditional as a whole. Before, its four sections were conditional and the act was dated
    August 11, 1970.
  - Laws 1972, ch. 87 now waits as a whole on the amendment abolishing the Corporation Commission, with sec. 116
    excepted. Before, only sec. 116 waited and the act was dated August 13, 1972.
- `get_section_history`: a change made on a condition with no date of its own is no longer shown with its act's general
  date as if certain. 2026 ch. 237 sec. 5 repeals 36-2979 to 36-2979.10 three years after a federal approval, and was
  shown as repealed on September 12, 2026. Such a change now has no effective date, its condition in `clause`, unless
  something dates it, named in `effective_source`: a date the act's clause prints with the condition, unless the
  sentence excepts the section ("effective from and after June 30, 1998 only if House Bill 2255 ... becomes law": July
  1, 1998, the condition met where the bill became law, else unsettled); a bill of the act's own session that the
  condition waits on and that became law ("does not become effective unless House Bill 2035 ... becomes law": Laws 2021,
  ch. 415), from the later of the two acts' dates; or Legislative Council's Table of Sections Affected for that act
  section ("G": the general date; "E": the date the act was signed; a date it prints). A change whose condition is that
  such a bill does not become law, where it did, says in `condition_failed` and the `never_took_effect` caveat that it
  never took effect (2021 ch. 265 sec. 1's version of 36-2939: House Bill 2521 became law as Laws 2021, ch. 86).
  Council's "(Condition met)" and the voters' approval of the measure the condition waits on are said in
  `condition_met`, with no date. On v2026.12.08, of the 845 such events (602 histories) that were shown with the general
  date: 646 have none now (21 with the condition met, 3 of them waiting on a bill whose own act is undated, 1 failed); 132 take the date their clause prints (58 with the
  condition met, 74 on a condition the index does not settle, such as 1980 chs. 169 and 240's on a constitutional
  amendment); 33 the date of the bill they wait on; 32 keep the general date as Council lists it, and 2 take Council's
  printed date. Each history keeps its order and eras; 36-2939 gains the caveat.
- `get_section_history`: a change Council's table dates ("G", "E" or a printed date) whose condition is the voters'
  approval of a measure they approved now says so in `condition_met`, and its date is firm, as `get_section` already
  said. Laws 2016, ch. 2 waited on Proposition 124 (2016 Special): its changes to 38-844.05, 38-856 to 38-856.05,
  38-865.01 and 38-868 were shown with Council's date and no condition met. The caveat that some events have no firm
  effective date is now given only where an event shown (in the history, an earlier section under the number or an
  era) is still unsure after the dates are settled. Over all sections of the candidate's build it goes from 65
  histories: 8 of those nine (38-856 keeps it for its own undated 1989 change); 56 whose bill condition was met (Laws
  1997, ch. 220's changes waiting on House Bill 2255 among them), 4 of which keep that caveat code for an amended
  effective-date section; and 35-319, whose repeal by Laws 2017, ch. 76 takes the branch Proposition 123's approval
  chose.
- `get_section_history`: a change whose act waited on an amendment to the Constitution of Arizona is settled by the
  measure's result where a row of `data/review/conditions.md` names the measure. The row gives the act's clause, the
  measure, the pamphlet's text of it and the vote. Such a change the voters' rejection voided carries
  `condition_failed`, has no effective date, and is named in a `never_took_effect` caveat. It neither ends nor begins
  a reused-number era, nor gives the earlier section's heading; `get_section` no longer says it added the section.
  Two rows: Laws 1972, ch. 87 waited on 1972 Proposition 105 (House Concurrent Resolution 2003, abolishing the
  Corporation Commission), which the voters rejected (the memo's figures, as the 1973 volume's proclamation and canvass
  print them). Laws 1970, ch. 159 waited on 1970 Proposition 102 (House Concurrent Resolution 14, a commission on
  compensation for elective state officers), which the voters approved: 41-1901 to 41-1904 carry `condition_met`
  and take as their effective date November 27, 1970, the day the Governor proclaimed the amendment approved (PDF p.
  1049), the act's clause making it effective when the Constitution is amended; the history says it is the day the
  condition was met, not a date the act prints, and `get_act` says so under a new caveat code, `condition_settled`. A row's last column, `in force`, gives such a day; the
  session's general effective date is taken where it is later. On
  ch. 87's 127 sections, 123 histories now say its changes never took effect (the other 4 are 1970 ch. 159's). 11 list their events in another order. 40-110's
  era now ends at 1983 ch. 308's enactment, not at the void 1972 one. 40-104's era of 2025 is now shown by event order
  only, the void act's heading no longer counted. Before, 40-101 to 40-111 and the rest showed title 40, chapter 1
  repealed and enacted anew in 1972.

### Section histories: order, and where one section under a number ends

- `get_section_history`: events of one date are ordered by what they do, not by chapter as text. Ties were broken by
  chapter as text ("10" before "9") and then by the index's row order, so an act that repeals one version of a section
  and amends another, or repeals it and enacts it anew, often ended the history on the repeal (the
  "repealed_but_compiled" caveat on sections the compilations still hold). Now, of one date and session: a repeal of the
  whole title, chapter or article by an act that does nothing else to the section first; then the acts that amend it
  without removing it, among them one that repeals one version and amends another (2026 ch. 184 of 48-261); then the
  acts that only add it or only remove it, by chapter, the order of enactment (41-3027.02: 2022 ch. 21 repeals, ch. 366
  adds another; 22-248: 2021 ch. 401 repeals ch. 172's add; 38-956: 2014 ch. 215's amendment does not outlast ch. 44's
  repeal); then the acts that remove it and also amend or enact it. Within an act: a mention or a repeal of one version
  first, then its amendments and removals of the section in its own section order, then an add, then a removal "as added
  by this act" (or a renumbering away "as amended by this act" of what the act renumbered in: 1997 ch. 220 of 8-230.01).
  Another act's amendment of a section "as added by" an act comes after that add, on the add's date where its own is
  earlier (1997 ch. 266, effective July 1, of 15-1071 "as added by Laws 1997, chapter 4", effective July 21), as does
  another act's amendment of the date of a section's only add with nothing before it (2016 ch. 346 of 16-926); such an
  amendment keeps its own date and names in `takes_effect_with` the add it takes effect with (`act`, `act_section`,
  `action`, `effective`; 32 histories). The reused-number eras are found as before, and none is gained or lost; an act's
  removal of the earlier section that the new order would read at the head of the next era stays at the end of the era
  before (36-682: 2022 ch. 263 sec. 1 repeals, sec. 2 adds), so on 9 sections an era's last event differs from 0.1.0's. A version repeal's note on what shows the section went on names an
  act's amendment over its repeal of another version, and a later act's amendment over a nearer act's version repeal; an
  act that adds the section without amending it begins it again and shows nothing (nor does its own later repeal of
  the section it adds: 13-604.01, 2026 ch. 109); another act's add of that day is
  looked past; and another act's amendment of that day read before the repeal shows it where nothing later does
  ("amended it the same day"). get_section names both acts that added a number the same day (42-1495: 1986 chs. 38 and
  251). On v2026.12.08, 1,630 of 37,078 histories change: 1,621 in event order, and in 9 an earlier section's removal
  moves from the current section's events to the era before. The last action changes in 348, 305 of them now agreeing
  with the compilations (a section held by the latest ends on an enactment or amendment, one held by none on a removal)
  and 9 no longer (release checklist); 117 more end on the same action by another act. "repealed_but_compiled" leaves
  121 sections and reaches none; the version-repeal notes of 215 sections change, each reviewed with its reason. A note
  no longer names as evidence the change whose version the repeal removes (51 of 0.1.0's did: 42-177 named 1994 ch. 323
  sec. 25, which 1995 ch. 249 sec. 19 repealed; it now names that act's own amendment of the other version, sec. 18); an
  act that repeals the section by number before enacting a new one shows the section stood until then ("repealed it":
  1990 ch. 339 of 32-1432); and the repeal's own amendment of another version shows it where nothing later and no
  compilation does ("the same act amended another version of it"). The note on a version repeal in an earlier section
  under a reused number is said of that section ("Of the earlier section under this number (before 2017), ...", 44
  sections, 13-604 and 42-136 among them), not of the section in force. Such a note takes what shows the section went
  on only from that section's own era, no later than its last year; where the era holds nothing, there is no note,
  the number's re-enactment ending it (20-1001, 20-1002 and 28-1150; 42-136's Laws 1987, ch. 181 and 13-604's Laws
  2021, ch. 192 amend the sections added again). An amendment enacted before the act that added
  the number again amends the earlier section, though its version took effect later (36-342: 2002 ch. 160 sec. 2 and
  2003 ch. 188 sec. 18, in force 2006-07-01, were listed after 2004 ch. 117's add).
- Section histories: events in force the same day from two sessions of one year (a special session sitting beside
  the regular one) go by the sessions' approval dates, the session whose acts were approved last coming last; each
  session's own events keep their order. The session's name put them in order, so 1990's 2nd Regular Session came
  before its 3rd Special Session whatever the dates (42-1482: 1990 3rd S.S. ch. 3, approved July 2, and 1990 ch.
  408, approved July 10, both amend it from September 27, 1990). An act with no approval date counts its session's
  last day. The reused-number eras read the same order.
- `get_section_history`: whether a whole title's repeal ended a section reads the section's earlier changes in a fixed
  order (year, effective date, act, act section), not in the order SQLite returns them, and a repeal of one version
  ("as amended by Laws ...") is not taken for the section already gone (15-102 keeps 1981 ch. 1's repeal of Title 15,
  after 1980's repeals of its 1979 ch. 185 version). No answer changes on v2026.12.08.
- Section histories: a number cited only in an act's title between its removal and its next add no longer hides the
  removal, so the add begins a new section's era as it would without the mention (42-1491, 42-1322.01, 43-1025,
  43-1029 and 43-1030, each cited in 1991 Proposition 303's title after the 1990 acts that removed them). A mention in
  an act's body, which may be a change the parser could not read, still does.
- Section histories: a change that never took effect, or a referred act's change the voters rejected, is not taken for
  the last thing done to a number before it is added again. 36-437 no longer shows an earlier section made only of 1984
  H.C.R. 2001's rejected add and repeal; 41-1401's 2026 rewrite by one act is no longer a new section (1988 ch. 5's
  repeal never took effect); 41-1516's earlier section ends with its 2002 renumbering, not 2001 ch. 371's repeal; 43-1075
  gains the section 1984 ch. 195 repealed and 1990 ch. 296 added again. 41-196 now shows no earlier section: its only
  removal in the index, 1968 ch. 209's repeal, never took effect.
- Section histories: a section renumbered to a number before its title was recodified is ended by the recodification,
  not by a later renumbering. 28-2201 to 28-2204 held the federal highway aid agreement sections 1977 ch. 26 moved there
  from 26-401 to 26-404; 1995 ch. 132 repealed title 28 and enacted the new one, and 1996 ch. 76's table renumbered its
  fleet registration sections in. Each now shows that earlier section until 1995 (before, its split rested only on 1986
  ch. 128's repeal, which never took effect). Over the 246 sections a title recodification adds that have acts before
  it or a renumbering into the number, these four are the only histories that change.
- `get_section_history`: a reused-number era begins only where the evidence shows a new section. A removal and an add by
  two acts of one day part the number only where the headings differ (1990 chs. 76 and 374 of 24-299 and 24-553 no
  longer do), and an act's swap of one of its own versions for another is no end (5-382). Headings are compared by their
  words, so a reworded heading is the same section (32-721) and another subject is not (36-682 and 41-3027.02 keep their
  boundary, now shown by the printed and compiled headings). A ballot measure takes its own date, not its volume's year
  (1996's Proposition 200 enacts 13-901.01 after 1988 ch. 311's section was renumbered away, as a new era; 1990's enacts
  41-503 after the 1968 section's repeal). On v2026.12.08, 56 histories change, 48 in order only; 3 eras are gained, 6
  lost and 3 moved (15-978's lost one was 2002 Proposition 202's second 15-978, which 2003 ch. 176 renumbered away).
  One act that repeals a section alone by number and adds it again, under a heading sharing a word of the old one's
  subject, rewrites it: no era opens. A section counts as alone where the act repeals and adds no neighbour (one of
  the same title, chapter and article) and no chapter or article of the title. The repeal must be printed before the
  add, must not be the act's own later repeal of the section it adds, and must find the section standing: no earlier
  repeal still in force. This rule removes three more of 0.1.0's eras:
  - 28-702.01's era of 1987: 1987 ch. 68 secs. 1 and 2. Its sec. 4 repeals 1986 ch. 331 sec. 2, the conditional repeal
    that would otherwise have ended the section first.
  - 32-727 (1992 ch. 206 secs. 1 and 2).
  - 41-764 (1978 ch. 96 secs. 1 and 2).
  12-115 keeps its era of 2003. 1997 ch. 79 sec. 6 repealed the 1989 section from 1998. 2003 ch. 200 adds a new one by
  sec. 1, and its sec. 13 is that act's own later repeal of the new section, not a rewrite.
  A run of sections enacted anew keeps its eras (1982 ch. 229's 15-1601, 2005 ch. 143's 45-2631), and so does a new
  heading sharing no subject word with the old one.
- `get_section_history`: a repeal of a whole chapter or article now reaches a section no compilation holds, placed where
  the act that added it says it goes ("Title 42, chapter 3, article 5, Arizona Revised Statutes, is amended by adding
  sections 42-681, 42-682, 42-683 ..."; "... by adding a new section"; "... by adding article 5.1"; "... by adding
  chapter 14"). Such a repeal reached only sections a compilation placed, so a section repealed with its article before
  1997 read as never removed (42-683, added by 1985 ch. 264 and repealed with its article by 1995 ch. 294 sec. 8). The
  placement holds until the section's first removal after that add, and lapses where a later session enacted the chapter
  or article anew or the whole title was repealed in between (1995 ch. 132's title 28, whose new chapters 1996 ch. 76
  repealed "as added by Laws 1995, chapter 132"), and where the section went on, amended after the repeal with no add
  between (28-1251). A delayed repeal of such a section is shown at its own date (36-3425: 1990 ch. 41 repeals title 36,
  chapter 34 on January 1, 1996). A repeal of only a chapter's or article's heading reaches no section (1994 ch. 189
  sec. 2; 2012 ch. 17 sec. 13, "The article heading of title 27, chapter 1, article 4 ... is repealed", which ended
  27-151 to 27-155 in 0.1.0). The adding act's lead-in may name the act that added the chapter ("Title 28, chapter 13 ...,
  as added by Laws 1995, chapter 132, section 3, is amended by adding article 2": 28-5131 to 28-5140, repealed with the
  article by 1998 ch. 200). Where the lead-in adds a chapter or a run of articles ("... by adding chapter 14"; "... by
  adding articles 3 through 5"), each section is placed by the ARTICLE and CHAPTER headings the unit prints before its
  own heading (1967 ch. 3 sec. 5: 44-2201 under "ARTICLE 1. GENERAL PROVISIONS", repealed with that article by 1984 ch.
  77). A heading pattern a cross-reference makes is not a heading ("PURSUANT TO TITLE 41, CHAPTER 6, ARTICLE 1. THE
  HEARING", "UNDER CHAPTER 3 OF THIS TITLE"), nor is a section number in a list "sections" begins its heading ("AS
  PROVIDED IN SECTIONS 44-2212 AND 44-2315. Whether"); an article heading above both its neighbours, they in order, or
  of 20 or more above every article the compilations hold in the chapter, is a misreading and places nothing ("ARTICLE
  8" between 2 and 4 in 1992 ch. 113 sec. 2; "ARTICLE 38" for 3 in 1990 ch. 328 sec. 6). `scripts/diagnostics/
  check_heading_order.py` checks that within each such unit the placed article never goes backward (0 of 524 units;
  31 before these rules). On v2026.12.08, 1,211 histories change: the last action changes in 1,137, 1,121 of them now
  agreeing with the compilations and none no longer; 13 end on the same action by another act. 28 sections gain a
  reused-number era (a section added again after its article's repeal; 26 of them print another heading); 9 multiple-
  versions notes change.
- `get_section_history`: a change a later act cancelled before its date is placed on the day the cancellation took
  effect, not at the date it never reached, so it no longer ends a history after the section's real repeal (49-373: Laws
  1989, ch. 280, sec. 6's repeal from 2000, cancelled by Laws 1991, ch. 8, now comes before Laws 1998, ch. 72's repeal).
  It is never placed before its own act's other changes to the section, nor before the add or renumbering in that made
  the section (42-5029: Laws 1998, 3rd S.S., ch. 1, sec. 52, cancelled July 9, 1998, stays after Laws 1997, ch. 150's
  renumbering in of January 1, 1999) where the section had not begun by the cancellation; one cancelled after the
  section began stays at its cancellation day whatever is added later (49-442), and one cancelled before its act's own
  year stays where it was. A change cancelled before the number was added again, by an act before the one that adds it,
  is listed with the earlier section that held the number (3-108: Laws 1990, ch. 374, sec. 448's repeal from 2002,
  cancelled in 1991, is with the section added in 1989, not the one added in 1998). A version repeal's note on what
  shows the section went on passes over a cancelled change. The `never_took_effect` caveat gives its dates in words, and
  says of a cancelled repeal or expiry that it did not take effect under that provision and that a cancelled repeal can
  be enacted again elsewhere, which the history does not follow. On v2026.12.08, 125 histories list their events in
  another order and none gains or loses an era; 18 no longer end on a cancelled change and none newly does; 8
  version-repeal notes name another change as the section going on.

### Delayed and scheduled repeals

- Delayed repeals dated "on" a day, "effective" a day or "effective from and after" a day ("Sections 38-781.43,
  38-810.01, 38-843.01 and 38-891.01 ..., as added by this act, are repealed on December 31, 1992", 1991 ch. 175 sec. 6;
  "is repealed effective August 1, 1993", 1993 ch. 176 sec. 1; "is repealed effective from and after December 31,
  1978", 1974 ch. 150 sec. 7) take that day, or the day after for "from and after". The parser read only "from and
  after" a day, so these repeals took their act's own date, often years early: the sections 1991 ch. 175 adds were
  shown repealed the day they were added. A dated repeal on a condition ("If the wastewater management authority ...
  has no outstanding ... obligations, title 49, chapter 2, article 11 ... is repealed on January 1, 2000", 1989 ch. 280
  sec. 6; "... is repealed on August 1, 2023 unless the United States environmental protection agency approves ...",
  2018 ch. 225 sec. 11) is conditional, keeping its date. An act's own dated repeal keeps its date where another
  section dates the act's sections by number (1989 ch. 266 sec. 26's January 1, 2001, not sec. 27's July 1, 1990). Two
  dated repeals in one sentence each take their own day. A repeal "on the effective date of this act", "on or before"
  or "on either" a day takes no day of its own. Against 0.1.0's parse: 170 repeal rows in 98 act sections of 82 acts:
  164 gain a date (2 of them conditional), 4 dates move from wrong to right, and 2 misread dates ("Janvary 1, 1999",
  1988 ch. 239 sec. 4) are stated, undated and uncertain until a review row reads them.
- Session-law parser: a delayed repeal on one of two dated conditions ("is repealed: 1. From and after August 6, 2016,
  if the amendments ... are not approved by a vote of the people at the special election conducted on May 17, 2016.
  2. From and after June 30, 2025, if [they] are approved") is read as conditional and is no longer given the act's
  retroactive date. Parsing every act before and after changes one row: 2017 ch. 76 sec. 19 of 35-319, which had read
  as repealed from August 6, 2016. A retroactivity clause still dates a delayed-repeal unit that has no date or
  condition of its own (2010 ch. 117 sec. 19 of 15-1474).
- `get_section_history`: where the constitutional amendments such a condition names had the same outcome, the branch
  that outcome settles gives the date, with the vote as `condition_met`. The amendments are those of the election
  whose publicity-pamphlet titles amend an article the clause names; where the index has no titles, every amendment of
  the election. 35-319 is repealed on July 1, 2025: its clause names article X, section 7 and article XI, which the
  voters' approval of Proposition 123 at the May 2016 special election amended (124 amends article XXIX).
  Legislative Council's Table of Sections Affected has no row for this repeal to date it.
- `get_section_history`: a delayed repeal whose session-law section a later act amended before the date reads the new
  date from that act's text (31-291: Laws 2021, ch. 403, sec. 15's July 1, 2026, which Laws 2025, ch. 229, sec. 3 made
  "from and after June 30, 2029"), in `effective`, with the date first enacted in `effective_as_enacted` and the act in
  `amended_by` and `effective_as_amended`. Where the amending text states no date that is read, the repeal has no date,
  is `uncertain`, and keeps the date before in `effective_last_read`; a caveat says so. One that a later act repealed,
  or struck from the section by amendment, before its date (in force at the time, as moved) never took effect (38-961:
  moved to October 1, 2025, repealed by Laws 2025, ch. 208 in effect September 26; 20-1381: struck by Laws 2003, ch.
  55). A repeal of one version of the session-law section that a later act amends again cancels nothing (41-608.04's
  2008 ch. 243 sec. 6), and an amendment in effect after the date had passed moves nothing. The reader keeps the year
  the print struck where the OCR kept it beside the new one ("September 30, 2044 2017", "December 31, 3888 1993",
  "1995 ++1997", "2063 JULY 1, 2004"), reads "38 651" and "30- 723" as section numbers, and reads "repealed FOR TAXABLE
  YEARS BEGINNING from and after", a struck month left alone ("~~June~~ 30-2023 DECEMBER 31, 2022") and a new date
  marked as added beside an unmarked struck one ("June30 ++December 31,++ 1990"), and keeps a number's title the OCR
  marked struck with the word before it ("~~and 43-~~ 1083.03", 2012 ch. 343 sec. 18). Where the amending section's
  unit holds only its lead-in, the restated section is read from the unit the splitter filed it under, headed as a
  repeal and with struck words (41-608.04: Laws 2026, ch. 134's "December 31, ~~2026~~ 2031"; 42-1009, 45-118). A date comes only from the sentence
  that names the section or the unit holding it: Laws 2001, ch. 114, sec. 6 struck 28-8528's sentence and kept 30-723's
  December 31, 2003, so 28-8528's repeal was struck, not moved (its struck number, "28 $528", is read by its title and
  last digits). Two dates for the section in one text, each on a condition, are not read; and where such an amendment
  came in force within a year after the date had passed (46-341's article: Laws 2003, ch. 223's July 1, 2004, then
  Laws 2004, ch. 185 in force August 25, 2004, June 30, 2005 or 2006 on whether Congress reauthorized welfare reform)
  the caveat names both acts and says whether the repeal took effect is not settled. A repeal cancelled before its
  date and repealed again by an act in force after it is not settled either (36-448.07: Laws 1993, ch. 208, sec. 3
  and Laws 1994, ch. 189, sec. 23 both repeal Laws 1990, ch. 292, sec. 16). A delayed repeal that a later amendment
  names under the number a renumbering gave the section went with it (Laws 2022, ch. 377, sec. 2: "Section ~~38-962~~
  38-672"), and leaves the old number's history, which ends at the renumbering, with a caveat. A repeal "as added by
  this act" of a section the act does not add is left out of that section's history with a caveat naming the
  sections the act adds (14-1101: Laws 2011, ch. 285 prints 14-1101 and adds only 14-1110; 2014 ch. 17 prints 15-216 where it adds 15-217;
  38-3, 4-244, 18-813 and 38-781.48 are misread numbers that reviewed rows correct; 31-403 is unclear). The act's own
  words decide which sections the sentence calls "as added by this act": a section it names "as amended by this act"
  beside one it adds is not caught ("sections 42-14151 and 42-14153 ..., as amended by this act and section 42-14155
  ..., as added by this act are repealed", 2000 ch. 384 sec. 8). A repeal moved
  to "the date of the sine die adjournment" of a session is given the day after that adjournment as the index holds it
  (15-103: 2008-06-28, by Laws 2007, ch. 234; the move was itself repealed before it).
  Where the OCR misread the restated section, the words two vision readers print alike for it, struck words marked as
  the print shows them, are read in its place (`data/review/restated_readings.tsv`, loaded into `restated_readings`):
  13-3423 to 2028-07-01 (Laws 2023, ch. 26: "Section | 3-3423"), 43-1083.01 and 43-1164.01 to 2021-01-01 (Laws 2016, ch. 372, sec. 67, which strikes 41-1512,
  43-1083.03 and 43-1164.04 for its sec. 68), and 48-5901, whose repeal with its chapter Laws 2004, ch. 321, sec. 6
  struck whole, so it never took effect (a struck repeal of a chapter of the section's title, none kept, strikes a
  repeal of the section's chapter), 41-3028.11 to 2023-01-01 (Laws 2022, ch. 314, sec. 10), and 41-2135's, which Laws
  2016, ch. 232, sec. 57 restates as a repeal of 3-3515, the number the section was renumbered to, goes with it.
  `get_section` gives a moved repeal the date the history gives (15-2021: 2005-07-01, not 2004-07-01).
  On v2026.12.08, of the delayed repeals a later act changed before their date: 35 move, each date checked to occur in
  the sentence naming the section or its unit (the 26 with a whole-title compilation after them agree with it; 49-360,
  moved to 2021-01-01, was added again by Laws 2021, ch. 69, and 3-901, 3-904, 3-905 and 3-910 by the repealing act),
  19 have a date not read, and 152 never took effect (8 struck). 260 histories
  change: 107 in their events (49 in their last action: a moved, cancelled or undated repeal, a renumbering the repeal
  went with, or a misprinted number's repeal left out), and 153 in their caveats only (119 of them the scheduled-repeal
  caveat for a section of a chapter or article Council's list names); "repealed_but_compiled" leaves 10 (13-3423, 20-1381, 36-2999.52 and four more of its
  article, 38-961, 41-1512, 48-5901) and reaches none.
- Section histories: a repeal an act states by restating an earlier session-law section ("Laws 1968, chapter 209,
  section 10 is amended to read: ... C. Sections 28-231 to 28-234, ... and 41-196 ... are repealed effective at such time
  as the governor by executive order declares that the department of public safety shall become operative ...") is
  read. Where the restated law already held the repeal (of the section, of a chapter or article holding it, of a number
  read one character off, or of the number a renumbering gave the section), it is that law's, and the later act moves
  its date as before. Only a repeal the law did not hold is the restating act's own. One a later restatement in force
  before its date no longer names is dropped, as is one whose number another act removed and gave a new section before
  its date. A repeal waiting on an event is conditional and undated, with the clause quoted; a heading ("Delayed
  conditional repeal") or a condition before the subject ("If the wastewater management authority ...") makes it so.
  One whose restated law, or the restating act's own section, a later act repealed before the date is dropped: it
  never took effect. For now only the three restating acts below are read, the ones a second reading of every row
  confirmed; the others' restated repeals wait for the next release. On v2026.12.08, 225 restated repeals are read, 21
  of them in these acts; 7 were already held and 14 are new:
  - 1968, 4th S.S., ch. 3: 28-231 to 28-234, 28-251 to 28-256 and 41-196. 41-196's narcotics division section now ends
    before 1978 ch. 204 adds "Witness protection" (a number reused).
  - 1978 ch. 201: 13-602 and 13-603 of the old criminal code.
  - 2006 ch. 387: 20-224.03, from and after June 30, 2011, before 2011 ch. 1 adds it again (a number reused).
- Section histories: Laws 1990, ch. 374, sec. 448 repeals title 3, chapter 1, article 1 (the Arizona department of
  agriculture) on January 1, 2002, as the page prints it and both vision readers read it; the OCR read title 8, so the
  index gave the repeal to 33 sections of the juvenile code (8-101 to 8-132), dated the act's general effective date.
  It is now title 3's: 3-101 to 3-108 show the repeal on 2002-01-01, which Laws 1991, ch. 298, sec. 46 repealed
  before it took effect, and the title 8 sections no longer show it.
- Scheduled repeals reach every section they cover. Legislative Council's delayed-repeals list numbers a chapter's or
  article's repeal under one of its sections (Title 36, Ch. 16 under 36-1801), and `get_section` and
  `get_section_history` gave it only for that one, though `get_scheduled_repeals` listed them all. They now give it
  for each section of the chapter or article, by the list's own rule, saying that the unit's repeal covers it ("Title
  36, Ch. 16, which holds 36-1803, ..."): against v2026.12.08, 99 sections gain the caveat (23 dated, 76
  conditional), and with the 21 sections Council lists the units under, 120 carry it (32 dated, 88 conditional).
  Among them are 36-1802 to 36-1807, 41-2102 to 41-2106, 36-2999.52 to 36-2999.57, 31-282 to 31-285, title 5
  chapter 9 and title 48 chapter 36. Where a later act's text states Council's own date (Laws 2025 ch. 239 sec. 8
  keeps 36-1803 to 36-1807 at after December 31, 2026), the caveat says the act states the same date, not that the
  date may no longer hold.
- The 17 sections whose repeal only their own heading prints, with no row in Council's list ("(Rpld. 10/1/28)",
  "(Conditionally Rpld.)"), get the same caveat from the section tools, with the printed note and date
  `get_scheduled_repeals` gives them. It names the act that sets the repeal where exactly one indexed repeal of the
  section gives that date (13-604.01, Laws 2026 ch. 109 sec. 2; 36-2979 to 36-2979.10, Laws 2026 ch. 237 sec. 5), and
  otherwise says to find the act before relying on the date (45-615, 30-301).
- `get_scheduled_repeals`: a repeal Council's list gives that a later act repealed before its date is left out, and
  named in a caveat and in `coverage.cancelled_left_out` (`citation`, `date`, `undone_by`): 26-107, 38-672, 38-673 and
  title 38, chapter 6, article 1.
- Section histories: a history whose last change is a repeal on a condition the index does not settle, of a section
  the latest compilation still holds, says so in words (an `effective_uncertain` caveat naming the act): that the
  index does not know whether the condition was met, so it cannot say the section was repealed; the compilations after
  the repeal that still hold the section; and the condition as the act prints it, or that Legislative Council's table
  lists the repeal as conditional where the history holds no words of the condition. A date shown is said to be the
  act's only where it is the act's own; a date the condition's clause gives is given as the repeal's. 52 sections gain
  it: 2002 ch. 288's 5-810, 5-813 and 5-832 to 5-834, on the tourism and sports authority's election; 2004 ch. 273's
  49-1032 to 49-1035; 2009 ch. 161's 32-2091.01 and 32-2091.10 to 32-2091.13; 2010 ch. 117's 37 sections of title 5,
  chapter 9; 2014 ch. 263's 42-6056. A section the latest compilation lacks is given no such caveat: its condition may
  have been met. A conditional repeal of a chapter or article with no date of its own is shown undated, as one of a
  section already was: 14 events no longer take their act's date, among them 2004 ch. 273 sec. 7's repeal of title 49,
  chapter 6, articles 2 and 3, which waits on a fund's receiving sixty million dollars (not August 25, 2004), and 1980
  2nd S.S. ch. 8 sec. 71's of 42-511 and 42-671.

### People, votes and elections

- `get_floor_votes` and a member's votes: 4,355 names of floor roll calls the index left unlinked are linked to their
  member, none moved or unlinked. An ñ the OCR read as "fi", "ti", "ri", "ii" or "f" before a vowel is read as the
  roster's n, where that spells one roster surname: 3,015 of Peña's names ("Pefia", "Petia", "Peria", "Peiia",
  "Pefa"; 1987-1996 Senate). And on a roll call whose checks pass and which names as many as are seated that day, the
  one name left unread is the one member it leaves unnamed, where the two surnames are alike: 1,340 names, 177 of them
  Peña's ("Pea", "Pela", "Pera"), and 1985 Senate's "Tilarelson" for Harelson on HB 2450's final reading, "Grae" for
  Groe, "Wanng" for Waring, "Dumn" for Dunn.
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
- `get_committees`: a senator's stand-in seat is no longer listed among a committee's members. azleg.gov member pages
  print it as "( until 03-13-2024 )" and the index kept it as a seat held until that day, so 2024's Senate Health and
  Human Services listed Anna Hernandez, who sat on it for March 12 only, in Senator Gonzales's place. The Senate
  journal's announcements of the President's appointments are now read for stand-ins ("temporarily appointed", "to
  temporarily replace Senator ...", "for today", or one named day: "appointed to the Committee on Appropriations for
  Thursday, June 13, 2024"; a list "until January 28, 2022"), and a member page's dated seat matching one, by senator,
  committee and its last day or the day after, is dropped, as the journals' own rosters leave stand-ins out. 58 of the
  179 dated seats go, all the Senate's: 2019 1, 2020 1, 2022 2, 2023 19, 2024 35. A member page's seat of a senator
  the journal seats on that committee only as a stand-in goes too, whatever its dates: one on no roster printed at the
  session's start, not in the Index of Senators at its close, and given no lasting appointment to it. 10 more Senate
  seats go: Senator Borrelli on Judiciary in 2017 ("temporarily appointed ... on Thursday, February 16, 2017", page
  144), Senators Rios and Leach on Ethics in 2021 (each "appointed to the Committee on Ethics to temporarily replace"
  a member, pages 424 and 100, which the index prints as "temporarily appointed"), Senator Rogers on Government in
  2022 (page 47), and in 2023 Senator Terán on Commerce, Education and Transportation and Technology (pages 185, 354
  and 152), Senator Wadsack on Director Nominations (page 496), Senator Bravo on Judiciary (page 496) and Senator
  Borrelli on Natural Resources, Energy and Water (page 551). A seat on an opening roster is never dropped, and one
  the index lists stays (Senator Gray's 2019 Appropriations seat, "temporarily appointed" on May 20 but listed at the
  close). The Senate's Ethics Committee is now matched by its name without "Senate", as the journal prints it
  ("Committee on Ethics"). A dated seat that ended before its session convened is dropped too: 15 of 2022's Senate
  seats, a 2021 seat a member page still printed (Senator Navarrete's "member until 2021-08-10", the day he resigned;
  Senators Engel, Peshlakai, Ugenti-Rita and Gray; Senators Rios and Leach on Ethics until 2022-01-09). A seat ending
  on the first day stays (the Speaker's changes that day). Where the 1st regular session's row of such a seat had no
  end date, it takes the dropped one's (Senator Peshlakai's three seats until 2021-12-22, the day of her resignation
  letter; Senator Gray's Appropriations seat until 2022-01-05). A Senate seat dated from the day the senator was
  appointed back after a stand-in replaced them ("member from 2022-01-31" for Senator Mesnard on Finance, read from
  the Senate index's "appointed January 31, 2022" after Senator Gray stood in for him on January 25) is held from the
  session's start where the senator is on the committee's opening roster or that day's appointment replaces the
  stand-in: 2 of the 24 Senate "member from" seats (Senator Mesnard's Finance and Government seats, both on the
  opening roster). No other seat changes; the House's dated seats are the Speaker's lasting changes and resignations
  and stay.
- `get_election_results`: write-ins the 1974 and 1982 general canvasses print with no party's mark are read. The
  reader took a row with no party for a candidate only in a nonpartisan race, so "(Write-in) Harold Bates" and
  "* Sandy Greeneltch (Write-in)" were skipped; it now takes a row with a write-in mark, a name of two words or more
  and a figure in any race. A write-in every Claude reading gives no party keeps none (DeepSeek-OCR-2's stray "(R)"
  above Harold Bates had made him a Republican), and a candidate's cell a reader broke over two lines, its write-in
  mark on the second with the figures (GLM-OCR's "Frank Henry Beversdorf, Sr."), is one row again. Seven candidates
  are added: for Governor, Wonderful Russ Shaw (149) and Harold Bates (4) in 1974, Frank Henry Beversdorf, Sr. (I, 2)
  and Sandy Greeneltch (13) in 1982; Thane Read (18, 1974, Congress District 1), James H. Waterhouse (6, 1974, Senate
  District 24) and David Foster (6, 1982, Senate District 12).
- `get_vetoes`: 1935's veto of House Bill 194 (workmen's compensation insurance; Governor Moeur, March 30, 1935;
  printed p. 497, PDF p. 557) is indexed. The veto reader reads a volume's veto blocks, and the 1935 volume has none:
  it prints the letter on the page in front of the vetoed bill. A volume with a vetoed bill and no veto block is now
  read on the page in front of the first; Governor Moeur is added to the signers. On v2026.12.08's tree, only 1935's
  `vetoes.md` changes (1951's two vetoed bills have no page files); an index built from it adds that one letter row
  and nothing else. get_vetoes' answer for 1936-1938 still says letters are indexed from 1939. `vetoes.md` is written
  by `python -m azlex_tools.governor.vetoes`, not by `scripts/build_dist.sh`: run it for 1935 on the build machine.

### Ballot measures and referrals

- A change by a ballot measure the voters rejected (an initiative, or another measure the volume prints, chapter
  "PROP-202") is marked with the `referendum_rejected` caveat, as a referred act's is. The events carried
  `effective_kind` "rejected" and no date, but no caveat said so: 2000's Proposition 202, rejected 436,345 to
  1,027,674, showed as adding 11-1601, and 1982's Proposition 203 as repealing 37-901 and other sections of its chapter,
  sections the 2026 compilation holds. `get_section_history` now names each such measure and its election, once,
  beside any referred act's; a measure that is the volume's printing of a referred act already named (1998's
  Proposition 301, which the 1999 volume prints as MEASURE-1) is not named again. `get_act` on the measure gives the caveat with the vote.
  Events, their order and the eras are unchanged. On v2026.12.10, of 37,105 histories, 184 gain the caveat and 2
  gain a second measure in their referred act's caveat (28-301.01, 42-5155), and all 155 rejected measures gain it in
  `get_act`; nothing else changes.

- Ballot measures: 1970 Proposition 102, which Council's election results memo does not list, is added from the 1971
  session laws (the Governor's proclamation, PDF p. 1040; the official canvass, p. 1067, its county figures summing to
  211,592 yes and 120,016 no) by a row of `data/review/ballot_measures_added.tsv`; such a row is added only where the
  index has none for its session, number and election. Its citation names the 1971 volume's pages 1040, 1049 (the
  resolution's note) and 1067.
- `get_ballot_measures`: a measure the volume prints without its number ("MEASURE-2") is linked to its text by its
  title. 1972 Proposition 200 (preemption of income and luxury taxes) had no `act`: the 1973 volume prints it as
  MEASURE-1, the proclamation, and MEASURE-2, the text. Now a measure with no PROP-N act in its volume takes the
  volume's unnumbered measure whose title holds every word of the ballot description (three at least), and of several
  the one that changes a section, not the proclamation quoting its title; an act two measures would take is neither's.
  Every word of the description must be in the title, so near-identical descriptions do not cross: 1952's Proposition
  310, "Public employees' retirement", takes 1953's MEASURE-1 ("to activate the public employees' retirement act of
  1948"), and Proposition 300, "Public employees' retirement fund; repeal", does not, its title lacking "fund" and
  "repeal". On v2026.12.08, 7 of 493 measures gain their text, nothing else changes: 1972 Proposition 200 (MEASURE-2,
  five changes), 1946 Proposition 300, 1948 Propositions 302 and 308, 1952 Propositions 308 and 310, and 1956
  Proposition 200, each read against its title.
- `get_ballot_measures`: a contest's `also_printed` lists every volume that prints it again, whatever the filter. It
  listed only the printings the filter also matched, so asking for 1976 gave the 1976 general's measures no
  `also_printed`, while asking for 1978 showed the 1978 special session's reprint of them. A reprint read with no election
  (28 rows, in the 1976, 1978, 1979 and 1980 special sessions' volumes) takes the election of the contest it is a
  printing of. A printing under a misread number gives that `number` in its `also_printed` entry, with "number" among
  its `misread` fields. Asking for the misread number (800 for 1980's Proposition 300, 166 for 1992's Proposition 100)
  answers with the contest and a `note` saying so. Of 1,214 calls (every year, session, number, and year with
  number), 80 answers change: 158 measures gain or change `also_printed`, 14 answers gain the `ocr_text` caveat a
  misread reprint carries, and 6 gain the note. The reprints' election also reaches `get_act` (18 outputs, 8 acts):
  - 1973's S.C.R. 1020 and 1022 and 1974's S.C.R. 1010 and 1012: `referred_as.election` goes from null to "1974". Their
    measure link joins the 1976 1st special session's reprints, of the 1974 general. (S.C.R. 1010 is linked as
    Proposition 105, the number the reprint read; the memo lists the school district debt limits as 1974's Proposition
    103. That link is older than this change, and is on the release checklist.)
  - 1978 2nd special session, Proposition 200 (a reprint of the 1976 general's): its citation reads "Proposition 200
    (1976)", not "(Laws 1978)".
  - `get_act(1978, "PROP-100")`, "PROP-101" and "PROP-300": not found before, now redirected to the 1979 1st special
    session's printing of the 1978 general's measures (H.C.R. 2024, the school district debt limits; S.C.R. 1002, the
    state appropriations limit; the legislative salaries recommendation).
- Section histories of the codes before the A.R.S.: a change by an act or resolution referred to the voters carries
  its referral, and one the voters rejected is marked with the `referendum_rejected` caveat, as in A.R.S. histories.
  1944 (2nd S.S.) S.C.R. 7's amendment of section 70-205 of the 1939 Code, rejected as Proposition 300, had shown as a
  plain amendment. It is the one change by a referred act in the index's older-code histories.
- `get_section_history` and `get_act`: a rejected referral's caveat names the election in words. "2010 General" reads
  "rejected at the 2010 General election", where it read "rejected at the 2010 General"; a measure the table dates by
  year alone reads "rejected in 1976" (Laws 1976, ch. 167, Proposition 300), where it read "rejected at the 1976".

### The Attorney General's opinions

- The Attorney General's opinions: from 1956 on, a section cited by the word alone ("Section 30-505 A.R.S.", "Sections
  42-1309 and 42-1310, Arizona Revised Statutes", "A,R.S. Section 15-442", "Sec. 15-1471", "Sec- tion 10-211") is one of
  the opinion's cites where the index holds the section. A citation that names the 1939 Code after its number ("of the
  1939 Arizona Code", "ACA, 1939", "Arizona Code 1939", "(now A.R.S. § 35-152)", past a subsection or "subdiv. 22") is
  the 1939 Code's, as is "the former Section 12-711, 1952 Code Supplement", a bare mention of a number the opinion
  gives that code elsewhere, and a bare number beside such numbers (56-39's 9-102, between 9-101 and 9-103); one that
  names another
  state's code, or a title 1 to 9 number in an opinion that names the Uniform Commercial Code, is left out, and so is a
  section a bill proposes ("Section 23-421 of House Bill 2154", "proposed Section 15-1213", "of the proposed act", and a
  bare number beside such a section: 74-10-L's 36-2171 and 36-2173). A decimal section split by
  OCR ("Section 41-511. 26") is read whole. The reader read a section only after "§" or "A.R.S."; 463 opinions gain
  674 A.R.S. cites and 98 of the 1939 Code, and 6 A.R.S. cites only azag.gov's records gave are now also found in the
  text. Before 1956 a section is still read by the "§" alone. Limits: "Section
  NN-NNN" with no code named is the A.R.S.'s, though an opinion of any year may quote a decision on the 1939 Code's
  section of that number (60-70-L, 65-4), and "of the Arizona Code" alone is taken for the A.R.S. (56-46's "Section
  54-102 of the Arizona Code, as amended in 1953" is the 1939 Code's and is not read).

### The web reader

- A section's history reads newest first within a year too, each year's events turned over rather than sorted again, and
  its summary sentence ends on the last whole repeal or renumbering away ("Laws 2008, ch. 273 renumbers it as 19-113"),
  or, for a repeal on a condition nothing settles, "names it for repeal on a condition not known to be met". A repeal a
  later act cancelled before its date does not end the summary, nor an earlier section under the number. Amendments
  listed before the add that begins the section are counted as the number's earlier text, not as amendments since the
  add (3-101).
- History rows say what became of a delayed repeal: moved to a new date (only where the new date is read; otherwise
  "with a date not read"), cancelled before its date ("Set for Jan 1, 2014; Laws 2013, ch. 168 (SB1417) repealed it
  first"), and a cancelled one no longer shows a retroactive date. A conditional change with a date reads "on a
  condition", with what gives the date; a condition met or failed is named.
- Caveats in words: `condition_settled` ("In force once its condition was met") and get_act's `argument_ignored` for an
  act asked for by its number in the index beside a year and chapter naming another act.
- Ballot measures: an election the index gives only as a year reads "in 1974", a named one "at the 1990 General
  election"; a page asked for by a misread proposition number goes to the real measure's page and says so, and the "Also
  printed" line names the misread printing.
- A date a reviewer gave in place of the act's words ("from and after 2001-12-31 (review row 1370)") is not quoted as
  the act's sentence, and a note's trailing review row number is left out.
- The link for a probable misreading of a section number is gone with the caveat form that gave it.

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
