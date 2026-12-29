# Release notes

## v2026.12.29

Served by azlex-mcp 0.3.0, which this release comes with; azlex-mcp 0.2.0 opens it without error but does not know its
new caveats. What changed since v2026.12.10 is listed in the azlex CHANGELOG under 0.3.0. The limits of v2026.12.10
below still hold except where that list says otherwise; their counts were made on v2026.12.10 and were not counted
again. Known doubts and limits new to this release, one item each:

- 13-4434's addition by Laws 1991, ch. 229 is served as December 4, 1991, as a stated day with no warning. Two machine
  readers agree on the day, but no clause of the act states it: an emergency act of December 1991 took the section out
  of every delayed date. Treat the day as likely, not as printed.
- 38 changes in three acts show the right day beside dating words that are out of date: the clause quoted is the
  wording as it stood before a later act amended it (Laws 1991, ch. 229 on 13-4434 and 13-4437 among them). The day
  served is the one the amendment gives; do not read the quoted clause as its source.
- Laws 1986, ch. 390, sec. 25 is shown repealing 45-801. The page prints 48-801, which the index also holds; the
  45-801 row is a misreading that no review row removes yet. Other repeal and add lists may hold the same kind of
  one-digit misreading beside the right number; only renumbering lists have been checked for it.
- One review row is reported as not applied and is right as it stands: row 1628 confirms what the index already reads
  (Laws 1986, ch. 281, sec. 2, 9-1262 as 35-822).
- The slowest calls take seconds, not moments: `coverage` up to about 7 seconds and `get_scheduled_repeals` about 3,
  measured on a warm index; the first calls after the index is fetched are slower.
- The floor votes before 1997 are as in v2026.12.10: 869 of 42,402 roll calls are flagged as not adding up (see
  `floor-votes-before-1997.md`). A rule to correct them from second readings is held for the next release.

## v2026.12.10

Known limits of the data in v2026.12.10, one item each. The limits of v2026.12.08 below were written for that
release; the changes in v2026.12.10, listed in the azlex CHANGELOG, correct some of the cases they name.

- The 2026 session has no floor votes: the House and Senate had not posted its journals, from which the votes are
  read. Its amendments are held in part: those whose pages were captured from azleg.gov, adopted and proposed; the
  rest azleg.gov posts only through its bill status application, which the index does not draw on.
- Bill texts are those fetched from the Legislature's site through December 7, 2026; those fetched after it are in
  the next release. Committee minutes and the Secretary of State's canvass inputs are also as of December 7, 2026.
  The session laws and the copy of the compiled statutes were last brought up to date on December 9, 2026; the
  newest statute text in that copy was fetched on November 28, 2026. These are the dates of the copies, not of the
  law they hold.
- A change by a ballot measure the voters rejected is said to have never taken effect, but it can still begin a
  section's history or one of its eras. In 108 histories the first add of the section (105) or of an era (3) is a
  rejected measure's, and 14 era notes name the measure as the act that added the section again. 11-1601's note says
  2000's Proposition 202 added it again; the voters rejected that measure, and Laws 2011, ch. 312 added the section.
  For 64 numbers no compilation holds, every add the index holds is a rejected measure's, so the history shows a
  section the law never had.
- 163 repeals of a whole title, chapter or article, in 156 histories, are shown on sections a later compilation still
  holds, with nothing on the event to say the section was not repealed then; 19 of those histories carry the
  `repealed_but_compiled` caveat and the rest only the general ones. Such a repeal is shown on each section placed in
  its scope. Where the act set it for a later date and a later act cancelled or moved it, or its scope was read too
  broadly, the section stayed. A later compilation holding the section is the evidence it was not repealed then: trust
  the compiled text for its year, and read the later act. For example, 32-502 shows a repeal with title 32, chapter 5
  by Laws 1984, ch. 280, sec. 2, dated 1984-08-03, and the 1998 compilation holds the section. The 163 are the
  unmarked part of 698 such repeals in 668 histories (dated before a compilation that holds the section, with no add
  or renumbering between): 467 are marked on the event as never having taken effect, 46 are a rejected measure's and
  22 carry the date a later act moved them to.

## v2026.12.08

Known limits of the data in the first release (v2026.12.08), one item each.

- 1,127 winners of legislative general elections are marked from the session rosters rather than from a winner's
  mark in the canvass as read: 1,041 in 1974-1996, whose canvass scans print no winner mark, and 86 in 2016-2024,
  where the reading of a scanned page lost the printed asterisk; every one is also among the top vote-getters of its
  race (one for the Senate, two for the House), and in all but two (1988) every figure of the race checks against
  its county sum.
- Committee rosters can be shorter than the committees that met: the House's of 2011-2013 lack a member of most
  committees (2011's Rules has 8 names where its minutes count 9 on every vote), and the 2026 Senate's hold only the
  members whose pages were captured (Federalism has 3 names), so a committee vote's counts can exceed the roster;
  the minutes' counts stand.
- Committees of reference, joint, ad hoc and study committees are held for a session only from member pages captured
  while that session was current, because the pages list them without a session; the 56th Legislature's 2023 session
  has none of its committees of reference, and `get_committees` says so when asked for one.
- Of the 34 section repeals that acts of 2015-2018 made conditional, 31 appear in neither Legislative Council's list
  of delayed repeals nor the compiled text of the section, and the index lists 27 of those nowhere as scheduled
  (among them sections of Title 38, chapter 8 and 32-1668; it lists the other four, 32-3242 to 32-3245); their
  conditions may already have been met.
- The index holds no Senate President, House Speaker or both for 11 regular sessions: both in 1915, 1919 and 1943;
  the Speaker in 1917; the Senate President in 1921, 1925, 1927, 1929, 1939, 1941 and 1945. For 1915 the cause is
  the reading, not the source: the journal its roster is read from names both on the Senate roster's page (President
  W. P. Sims, Speaker Wm. E. Brooks), and the officers were not taken from it.
- A member's party can be blank where the printed roster gives one: in a sample of 92 members of six sessions
  (1915-2015), one, 1955 House, Maricopa County, Ruth I. Hunt, printed "(D)"; the other 91 agree in name, party and
  county or district.
- `diff_section` compares two captured copies of a section, not the acts between them: copies captured years apart
  show every change made in between, and a copy captured before an amending act took effect does not show that
  act's change whatever year it is filed under; a section's history lists the acts themselves.
- Legislative Council's Proposition 105 table for 2024 lists the article Proposition 311 added as Title 38,
  chapter 38, article 4, where the measure and the compiled statutes put it and its sections 38-1171 to 38-1173 in
  chapter 8; the index shows the table's entry as printed.
- The history of 41-1518 shows no act adding it: today's section ("Capital investment incentives") is almost
  surely one of the two sections Laws 2005, chapters 316 and 317 each added as 41-1517, one of them later
  renumbered, but no source the index holds says which, so the history runs from the 2002 repeal of an earlier
  41-1518 to a 2011 amendment.
- Where a number was repealed or renumbered away and later added again, a section's history sets the earlier section
  that held the number apart from the new one. The same holds where a whole title was repealed and enacted anew (Title
  43 in 1978, Title 16 in 1979, Title 15 in 1981, Title 28 in 1995), unless the headings show the number carried over
  (16-101, 28-101 and 28-965 stay one history; 15-817 is split). A chapter or article that one act repealed and
  re-enacted is held as one continuous section (though its events can end with the repeal; see below). Where an act of
  the same year amended the new section "as added by" the act that enacted it, and took effect first, the amendment is
  shown with the new section (15-1071, amended in 1997 before the 1997 act that added it took effect); 16-127 and
  42-1342 are numbers reused after an ordinary repeal. The history of 1,708 sections sets an earlier section of the
  same number apart. For 882 of them at least one split rests on the order of events alone, with no heading to confirm
  it, and the history says so (most in Title 28, 150, and Title 36, 94): whether the number carried over cannot be
  told from the index.
- Where one act repealed a version of a section and enacted a section of that number, the history can say the
  repealed version's section continued even where the act enacted a different section (13-604 in 2008, 42-136 in
  1985); the history's earlier-section entries, which follow the headings, are right.
- A conditional-enactment clause naming act sections ("§ 10 of this act", "§§ 27, 28 and 29") holds only those
  sections in 11 acts of 1978-1982; the rest of each act takes its own date (1978 ch. 213's other sections from and
  after December 31, 1978, as its sec. 14 states). In seven other acts, a condition stated for named sections is shown
  on every section the act changes: 1986 ch. 415, 1997 ch. 125, 1997 ch. 221, 2002 ch. 267, 2018 ch. 338, 2019 ch. 234
  and 2026 ch. 209.
- Where two acts change a section on one effective date, the history orders them by chapter number read as text
  (ch. 374 before ch. 76), not by number, so about 35 histories end on the earlier-numbered act's change rather than
  the later one's. Among them: 1990 ch. 374's renumbering of Title 24 (24-104, 24-201, 24-267, 24-268, 24-291,
  24-312, 24-411, 24-551, 24-552 and 24-801 to 24-805, renumbered away, whose histories end on an amendment by 1990
  ch. 76, 79 or 95), and 11-361 to 11-363, whose article 1998 ch. 69 repealed and ch. 303 re-enacted on the same day:
  the history reads add, then repeal. These are the two-act case; where one act repeals and enacts a section on the
  same date, see the entry on same-date repeal and enactment below (11-361 to 11-363 are not among its 161).
- For 429 sections, the history shows only amendments before the act that added the section, with no repeal,
  renumbering or earlier add between them. Either the adding act amended the section and was read as adding it, or
  an act the index lacks repealed the earlier section. For example: 6-251 (amended 1963, added 2025), 46-171 (amended
  1957-1982, added 2007) and 11-821 (amended 1970-2007, added 2010). In 90 more, a section was renumbered to the
  number before the act that added it, again with no repeal between (41-151.03: renumbered from 41-1333 in 2011,
  added 2021; 8-303: renumbered from 8-223 and added, both in 1997).
- Ten acts of 1912-1933 (1912 ch. 5, 10, 16 and 27; 1917 ch. 62 and 71; 1925 ch. 82; 1927 ch. 41 and 110; 1933
  ch. 88) keep their general or emergency effective date though each one's own reprint says the voters approved it
  and gives the date of the proclamation; whether the referendum held the act back until then is a legal question
  the index does not decide.
- The footnotes of the general appropriation acts (the conditions printed under an agency's table) are not read,
  so an appropriation's conditions are not in the index.
- Where a later act amends an earlier act's effective-date section, the new date is carried onto the earlier act's
  changes only in the one case where the later act restated the change itself (Laws 1997, ch. 220, sec. 59 on
  8-351, restated by Laws 1997, 2nd special session, ch. 4, sec. 44, effective July 1, 1998); the other such
  amendments (81, to 55 earlier acts) leave those changes at the date as enacted.
- 20 changes in 7 acts have no effective date though their act states when they take effect, because the act ties
  it to an event the index cannot date: the receipt of federal monies or of a sum into a fund (1981 ch. 1, secs. 2, 4,
  8, 9 and 10; 2004 ch. 273, sec. 1); a program's initial implementation date (1988 ch. 302, secs. 27 and 56); the last
  day for filing a campaign finance report before the 2016 general election (2016 ch. 346, three changes, and ch. 347,
  seven); the property taxes of a year (1973 ch. 182, sec. 15); and six months after the act's own effective date
  (2025 ch. 66, sec. 11). 15 changes in 6 acts have a date counted from the session's general effective date, and the
  index says so beside each (2014 ch. 7, 2015 ch. 6, 2016 chs. 171 and 232, 2018 chs. 287 and 338); 2018 ch. 287's, August
  4, 2019, is the date Legislative Council's Table of Sections Affected gives the act's Title 3 sections.
- 2 retroactive changes have no date because their clause counts it from an event: "ninety days before the date of
  the 2016 primary election" (2016 ch. 346, sec. 2) and "six months before the effective date of this act" (2025 ch.
  78, sec. 1); 11 more have none because their clause gives no date at all: they apply to a class of cases (pending
  assessment protests, deposits held, receiverships, special assessment proceedings) or to a tax year (1976 ch. 161;
  1988 chs. 276 and 327; 1990 ch. 66; 1994 ch. 293; 1997 ch. 286; 2016 chs. 260 and 373). The 11 whose retroactivity date the scan garbled ("LAly 1, 1988", "September 30, 19938", "July ,
  1997") carry the date the clause gives: 1988 ch. 6, secs. 2-4; 1993 ch. 77, sec. 8; 1997 ch. 59, secs. 2 and 3;
  1997 ch. 280, sec. 15; 2000 ch. 302, secs. 1 and 2; 2018 ch. 270, secs. 6 and 7. A change marked retroactive only
  by Legislative Council's Table of Sections Affected (434 of them, nearly all in acts taking effect on the general date)
  has no date: the table gives none.
- In 106 of the 19,536 Executive Budget table columns that print an Agency Total, the lines as read add up to less or
  more than that total (a line wrapped onto the next one and lost, or two lines read as one); `get_executive_budget`
  says so with both figures, and the Agency Total row is as printed.
- A ballot measure is filed under the session whose Session Laws volume prints its election, so the 2024 general's
  measures carry the year 2025 and the 57th Legislature's 1st Regular Session beside their election, "2024 General".
- Where an act amends a statute in two versions, each version's row takes the effective date Legislative Council's
  Table of Sections Affected gives that version, where its note names the version amended: 234 of 265 such pairs. Of
  the other 31, most need nothing: the index already agrees with Council, or the version is a sunset held for a whole
  chapter or article (below). Four amendments still carry the delayed date of their other version where they should
  show the session's general effective date: 2012 ch. 296, sec. 1 (41-791,
  shown as January 1, 2013); 2012 ch. 3, sec. 46 (43-1074.01) and sec. 53 (43-1168), shown as January 1, 2018; and
  2014 ch. 54, sec. 5 (42-5159), shown as January 1, 2015. Two more act sections carry a date that is not their own.
  2010 ch. 117, sec. 19, the delayed repeal of 15-1474, is shown as retroactive to July 1, 2009: its own date, July 1,
  2019, is split across two lines in the scan's text, so the act's retroactivity clause was applied to it. And the
  sections of 2012 ch. 343, sec. 22, subsection B (20-224.03, 41-1525, 43-1074 and 43-1161) show January 1, 2013, a
  date from which they apply, as their effective date, where Council gives the general effective date.
- A sunset written as the repeal of a whole chapter or article is held as one row for that chapter or article, and
  each section's history also shows the repeal, from Council's table or the act: for example 2006 ch. 358 (15-817 to
  15-817.07), 2008 ch. 1 (35-391 to 35-397), 2022 ch. 330 (36-1801 to 36-1807) and 2026 ch. 111 (30-301).
  `get_section`'s note on a scheduled repeal comes from Council's list of delayed repeals, which was published before
  the 2026 session's acts. So the sunsets in 2026 acts are in each section's history but not in that note: 2026 ch. 12
  (13-4521.01, 2032), ch. 109 (13-604.01, 2028), ch. 111 (40-207 and title 30, chapter 2, 2034) and ch. 141 (28-7282,
  2035). `get_scheduled_repeals` lists them.
- Write-in candidates can be missing from the general-election canvasses read from scans, and a name the canvass
  prints over two lines can be cut at the line break. In a sample of 35 races (Governor, and legislative districts 5
  and 20, in the generals of 1974, 1982, 1990, 1998, 2006, 2014 and 2022), the canvasses print 121 candidate rows:
  115 agree; 4 write-ins are missing (1974 Governor, 149 and 4 votes; 1982 Governor, 2 and 13); 2 names are cut at
  the line break with the write-in mark lost (2022 Governor, "Mikaela "Mikki" Shonnie Lutes-" for Lutes-Burton and
  "RayShawn "Shawn" D'Anthony" for D'Anthony Merrill). Votes and parties are right in all 117 rows present. A race's
  listed votes can fall short of the canvass by its unread write-ins: by 153 votes in the 1974 Governor's race, by 15
  in 1982's. Winners before 1998 are marked as the first item of these notes says; the sample's agree.
- 533 races in 13 elections from 2004 to 2026 have candidates read from a scanned canvass by OCR alone (1,454
  candidates). The OCR can lose a candidate's whole line, and nothing on the page shows it: in the 2018 primary it
  lost three of State Senator district 14's five candidates, the winner among them (two vision-model readings of the
  page restore them in this release). The tools name these races and say that candidates may be missing from them.
- Some candidates the canvasses print are left out because no two readers of the scan agree on them:
  - 1974 general, U.S. Representative district 4 (John B. Conlan and Byron T. "Bud" Brown): the tools say the
    district has no rows.
  - 1974 general, State Treasurer Herbert J. Vogt: the tools name him beside Bart Fleming's row.
  - 1990 general, the winners for Superintendent of Public Instruction (C. Diane Bishop) and State Mine Inspector
    (Douglas K. Martin), per the 1991 officials list, whose names are under a highlighter mark on the scan: the
    Superintendent race shows only Bob Miller, the loser, so it shows no winner, and its note names her. The State
    Mine Inspector and State Treasurer races, under the same marks, have no rows; the Superintendent's note says so.
  - 1988 general, State Representative district 24's Chris Herstam, one of the district's two winners (the readers
    disagree on his total). The tools do not say his row is missing. His Democratic opponent is shown as the readers
    made out the name, "Laura ?".
- 132 acts of 1993-2025 took effect on the Governor's signature because their effective clause is the two-thirds vote
  Ariz. Const. art. IX, sec. 22 (Proposition 108) requires of a measure raising state revenue, not an emergency
  clause. The index still files them with the emergency measures, since they took effect the same way and their dates
  are right, but none as enacted prints an emergency clause (a bill's earlier version may have: 2000 HB2013's first
  House vote was taken with one and keeps that mark). The act and each change it made to a section say so, naming the
  two-thirds requirement; the 24 roll calls of 2003-2008 that were marked as emergency votes only because the act was
  filed as an emergency measure no longer are (2003 SB1103, 2004 HB2044 among them). An act that prints the requirement
  in a section of its own beside a stated date is not marked.
- Floor votes: in a sample of 51 third-reading and final-passage roll calls of 1965, 1985, 2015 and 2025 compared
  with the printed journals, every date, chamber, tally and outcome agrees. Of their 2,328 member votes, one name the
  OCR damaged ("Tilarelson" for Harelson, 1985 Senate) is not linked to its member, so that vote is in the tally but
  missing from a lookup by member or person. A damaged name can be left unlinked in any journal read from a scan,
  not only 2007's, as the tools' coverage note says. 13 roll calls of 2005 in the sample could not be compared: the
  journal is held only as the text layer the index reads. A journal's "passed ... without enacting the emergency" is
  not kept as a mark on the vote (1965 HB 150; no act depends on it).
- Known wrong, left for a later release: three acts are marked as emergency measures that are not. 1943 ch. 86 took
  the mark from a section headed "Emergency expending" (a contingency power, not an emergency clause): it took effect
  on the general date, June 13, 1943, not on March 23, 1943 as the index says. 1951 ch. 41 took it the same way, from
  a section headed "Emergency purchases" (it is one of the four referred acts of 1951 below). 1936 House Concurrent
  Resolution 4 holds the volume's contents pages, split under the resolution, and took the mark from a contents line.
- Four acts of 1951 (chs. 13, 20, 28 and 41: the departments of public health and welfare, the post auditor, the
  department of law and the department of finance) each print "Petition for referendum filed on June 12, 1951" under
  them, and the index shows them on their 1951 dates. The 1952 ballot carried Propositions 302, 304 and 306 on the
  same subjects, all approved. Whether and when each act took effect is a legal question the index does not decide,
  and no human reviewer has matched act to proposition.
- The 1996 presidential preference canvass also prints the Republican vote by congressional district (its page 3);
  only the statewide figures are held.
- Two 2006 general candidates in legislative district 24 (Stanley Lenihan for State Senator, Rodney Martin for State
  Representative) carry their party as the canvass prints it, "REFORM PARTY" (the 2006 canvass prints no code for
  it), and the party code RPA, which the Secretary of State's canvasses for 1996 to 2000 give the Reform Party (the
  2000 primary's key prints "Reform (RPA)").
- Changes can be missing from acts before 1991 where the act lists many sections in one sentence, or where the OCR
  lost a section's number. In a fixed sample of 38 acts (chapters 37 and 150 of every fifth year's regular session,
  1915-2025), 22 of the 330 changes the printed text makes were missing, all in acts before 1991: 18 in one repeal
  list of 1925 (ch. 37, of which the index holds the first five), three sections of a 1990 chapter whose numbers the
  OCR lost (ch. 37: 44-403, 44-404 and 44-406, whose histories show no event), and one 1945 repeal written into a
  sentence (ch. 37: section 70-224 of the 1939 Code). None was missing in the 14 acts from 1995 on.
  A second sample (chapters 12 and 75 of every fifth year's regular session, 1917-2022, 38 acts) found 99 changes
  in the printed text: 94 agree, 4 carry a section number the OCR misread (1947 ch. 75 amends 56-1003 and adds
  56-1003a to 56-1003c of the 1939 Code, held as 56-1008 and 56-1008a to 56-1008c), 1 is missing (1937 ch. 75 adds
  section 864a to the Revised Code of 1928, printed "&64a"), and one is listed twice (1977 ch. 12, 41-1629).
- Acts that became law without the Governor's signature carry no approval date (212 acts; `without_signature` says
  how they became law, and the act's text prints the day), and a measure the Legislature filed for the ballot carries
  no filing date (1915 ch. 70, "Filed March 16, 1915").
- An act's title can lack letters the OCR lost: 1975 ch. 37's title begins "NG TO BANKS; ...", its first letters lost.
- Known wrong: the 1912 regular session printed 96 chapters. What the index calls chapter 97 is the volume's joint
  resolutions, concurrent resolution and memorials, which follow chapter 96; it is not an act. The 1912 resolutions
  and memorials are otherwise not indexed: no resolution rows exist for 1912, and the first three joint resolutions
  are held in chapter 96's last section.
- A measure printed in a later session's volume carries the bill number of the session that referred it: 1937's
  Ballot Nos. 300-301 is House Bill No. 194 of the 1935 session, vetoed by the Governor and rejected by the voters in
  1936, and the 1935 volume prints the Governor's veto of that bill, which the index does not hold as a veto letter
  (letters are indexed from 1939 on).
- Veto letters are indexed from 1939 on, even where an earlier volume prints one. The 1935 volume prints Governor
  Moeur's veto of House Bill No. 194 (workmen's compensation insurance), dated March 30, 1935, on its p. 497, and
  the bill's text on pp. 498-535, and no tool shows the bill as vetoed: `get_vetoes` for 1935 answers that letters
  are indexed from 1939 on, and `get_act` and `get_bills` have no House Bill 194 for 1935. The bill returns as
  1937's Ballot Nos. 300-301 (the entry above).
- Vetoes are those the Session Laws print, and the 1965 volume prints no veto letter: `get_vetoes` finds none for 1965,
  and `get_bills` gives House Bill 128 no outcome. The journals print one veto that session: House Bill 128
  (employment security), returned with the Governor's disapproval on April 15, 1965 (House journal p. 581, Senate
  journal p. 622). Senate Bill 264, which the Governor did not sign, became law without the Governor's signature as chapter 101.
- Known wrong, left for a later release: seven printed pages the split took for second scans of the page before them
  are distinct pages and are left out of the split. On each, an act amends a section a second time, or a proclamation
  repeats the one before, so the page opens like the one before it. The other 17 dropped pages were each read and are
  rescans. The seven, and what a reader meets:
  - 2016 vol. 2 p. 2969: ch. 372 sec. 21's heading. The change to 35-903 is held without its section number, at the
    right date (effective January 1, 2017). Sec. 20's text lacks the page, and sec. 21's text is not held.
  - 2007 vol. 2 p. 793: ch. 219 sec. 3's heading. The change to 28-3319 is held without its section number. Sec. 2's
    text (28-1382) lacks the page and runs on into sec. 3's text.
  - 2003 vol. 1 p. 507: ch. 132 sec. 2, which amends 38-738 a second time, effective from and after June 30, 2004.
    The index holds one change to 38-738 for the act, effective September 18, 2003 (sec. 1's general date) but
    numbered sec. 2. `get_section_history` for 38-738 shows that one event and lacks the change of July 1, 2004.
  - 2008 vol. 1 p. 310: the end of ch. 77 and the start of ch. 78. Sec. 3 of ch. 77 makes 41-2124.01 "as amended by
    Laws 2007, chapter 292, section 13 and this act" (sec. 2) conditional. The index marks sec. 1's version
    conditional (from Council's table) and sec. 2's not. Ch. 78 (Senate Bill 1100) has no title; its approval date
    and its one section (25-403.03) are held.
  - 2011 vol. 1 p. 547: ch. 83 sec. 4's text (5-559) and the start of sec. 5 (12-284.03). Both changes are held,
    with their numbers and dates, from the act's title and Council's table. Sec. 4's text is not held, and the rest
    of sec. 5's text is held as the end of sec. 3.
  - 1996 7th special session p. 2198: the end of ch. 6 sec. 5 (5-522) and the start of sec. 6 (9-500.04). Both
    changes are held, sec. 6 from a reviewed row. Sec. 5's text lacks the page, and sec. 6's text is held as the end
    of sec. 5.
  - 2010 8th special session p. 2821: the Governor's proclamation amending the call of the session, not read.
- Known wrong, left for a later release: where one act repeals a section and enacts a section of the same number on
  the same date (a chapter or article repealed and enacted anew, or a number Council's Table of Sections Affected
  lists as both repealed and added), `get_section_history` can end with the repeal though the section is in force.
  (Where two acts do it on one date, see the entry on two acts changing a section on one effective date above.)
  `get_section` serves the current text correctly, and `get_section_history` says so with the caveat
  `repealed_but_compiled` wherever the history's last change is a repeal and the compilations of a year after the
  repeal took effect hold the section (not where a later compilation holding nearly all of the title lacks it, nor
  for a repeal on a condition not met, by an act that never took effect or by a measure the voters rejected, nor for
  the repeal of one version). It is raised for 246 sections, all held by the 2026 compilation:
  - Nine sections' histories end in a repeal with no enactment after it, though the compilations still hold them:
    15-751, 15-752, 15-753 and 15-754 (2000 Proposition 203 repealed and enacted anew title 15, chapter 7, article
    3.1; only the article is held, not its sections), 13-3307 (1987 ch. 71), 41-1491.02 (1991 ch. 181), 47-10101
    (1999 ch. 203), 10-11806 (2008 ch. 30) and 36-681 (2022 ch. 263).
  - 161 sections in 31 acts list the act's enactment of the section before its repeal on the same date, so the
    repeal reads as the last event; 153 of these repeals come from Council's table. The large ones are 2006 ch. 53
    (title 47, chapter 1: 52 sections, 47-1101 among them), 2005 ch. 248 and 2022 ch. 236 (15 each) and 2026 ch. 237
    (11). The caveat is raised for 116 of them. The other 45 (2005 ch. 248's and 2026 ch. 237's among them) end in a
    repeal Council's table lists as conditional, with no condition met, which the caveat leaves out; each carries
    `effective_uncertain`.
  - 121 more: 94 are repeals of a whole chapter or article, placed by where a later compilation puts the section,
    mostly by acts of 1988-1990 that repealed and enacted a chapter anew (1988 ch. 239, 1990 ch. 218, 1990 ch. 374), and
    27 repeal the section itself. 17 of the 121 are delayed repeals, some of which a later act put off: 2016 ch. 372's
    repeal of 41-1512 (2024) and 1988 ch. 305's of 15-1639 (2000) are followed by compilations that hold the section.
  - The four sections of the 161 that no compilation holds (35-325.03, 42-235.03, 42-271.04 and 44-3129) do not raise
    it.
- Known wrong, left for a later release: a delayed repeal that a later session law moved keeps the date first
  enacted. 31-291's history ends with 2021 ch. 403's repeal of title 31, chapter 2, article 7, effective July 1, 2026,
  though 2025 ch. 229, sec. 3 amended that act's delayed-repeal section to read June 30, 2029, and the 2026
  compilation still holds the section; no caveat says so, because the only compilation after the old date is of the
  same year. Later acts amended 184 delayed-repeal sections of 119 earlier acts (as with effective-date sections,
  above, the new date is not read), so another history can end in a repeal that was put off or cancelled; check the
  repealing act's delayed-repeal section for amendments.
- Known wrong, left for a later release: 2022 Proposition 211 added sections 16-971 to 16-979; the index holds 8 of
  the 9, and 16-972 has no event in `get_section_history`. Legislative Council's Proposition 105 table lists it as
  added by the measure, and `get_voter_protected` lists it.
- 1972 Proposition 200 (preemption of income and luxury taxes by the state, approved) is not linked to its text:
  `get_ballot_measures` gives it no act. The 1973 volume holds it as two measures linked to no election (the
  proclamation, MEASURE-1, and the text, MEASURE-2, with its five changes).
- Ballot measures: in a sample of the general elections of 1950, 1972, 1988, 2000, 2012 and 2022 and the 1950 special
  election, all 76 measures agree: the 71 voted on (65 at the six general elections, 6 at the 1950 special election)
  on number, title, yes and no votes and outcome, and the 5 not on the ballot are marked as such. The 1950 figures
  were checked only against Legislative Council's election results memo, the index's own source; no canvass for 1950
  was at hand.
- Attorney General opinions: in a sample of 30 opinions of 1960, 1976, 1989, 2001, 2012 and 2024 compared with their
  scans and PDFs, every number and every opening paragraph agrees. Two have no date: 60-33-L, whose year is broken on
  every page ("February 10, 19?0"), and I89-023, whose letter is dated March 10, 1988 though numbered in 1989's
  series. A section is listed among an opinion's cites only where "A.R.S." or "§" comes before its number: "Section
  30-505 A.R.S." and "Sections 42-1309 and 42-1310, Arizona Revised Statutes" are not read (60-43 lists none of the
  six sections it cites), and about 420 of the 5,717 opinions of 1956 on that have text mention a section written so
  that is not listed (14 of 15 such mentions checked were A.R.S. sections), so a search by section misses them. A
  number the OCR misread can be listed for the one printed: 5 of the 30 list a section the opinion does not cite
  (I89-033 lists 15-896 for the printed 15-996, 76-63 lists 13-7120 for "13-712(11)"). The request number a scan
  prints ("R88-095") is not read: `request_number` is empty for all but 54 of Arizona Memory's 11,789 opinions.
  I24-013's appendix (18 scanned pages of the Administrative Register) is not in its text: azag.gov's PDF has no text
  for those pages, and the index keeps that copy's text, not Arizona Memory's reading of the whole.
- Sponsors: in a sample of HB 2100, HB 2300, SB 1100 and SB 1300 of the regular sessions of 2003, 2013 and 2023, all
  77 sponsor rows agree with the introduced texts (2003) and the journals' histories of bills (2013, 2023) on name,
  role and chamber, and each of the 76 linked rows links a member of that chamber in that session. Robert Cannell was a
  Representative when 2003's SB 1100 was introduced and was seated in the Senate on January 27, 2003; the index holds
  no House term for him in the 46th Legislature, so his 28 House rows of 2003 have no member link. 2013's HB 2100 and
  HB 2300 have no sponsors, as the tools say of a House bill of 2007-2014 that never reached the Senate, though the
  Senate journal's list of House bills not received names their prime sponsors. 1993's four come from the bill files
  (`bill_files=True`): of the 12 sponsors their history reports print, 5 are held as printed, one prime sponsor is
  held without a role, and HB 2300's six co-sponsors, printed in a third column, are missing; and SB 1100 has a
  sponsor "DEMONSTRATION PROJECTS", the end of its title. About 460 bill-file sponsor rows of 1969-1996 are words of
  the bill's title, none of them linked to a member.
- Committee votes and seats: in a sample of HB 2050, HB 2250, SB 1050 and SB 1250 of the regular sessions of 2000,
  2008, 2016 and 2024, all 26 committee actions the index holds agree with the minutes, bill status pages and journals
  on committee, date, outcome and counts, and 2000's 59 member votes agree name by name. Two lack the recommendation
  printed. On 2016's HB 2250 in Senate Appropriations (March 1) the motion given is an amendment's ("moved the 13-line
  Farley amendment ... be ADOPTED"), with outcome carried 8-0-0, but the minutes say the amendment failed 3-5 on a
  division and the 8-0-0 roll call was on do pass. Of the 60 Senate votes whose motion is an amendment's and that have
  no recommendation, all checked against their minutes, 43 are the amendment's own roll call and 17 show the bill's
  vote under the amendment's motion (the amendment withdrawn, or failed by voice or division). The 2000 Senate Appropriations vote of March 10 on HB
  2050 is one roll call on 13 bills; its note puts it under HB 2620's heading, though it follows the whole block of
  13. Missing although the minutes are held: three House Rules votes on these bills (2016-02-08, 2024-01-22,
  2024-02-05). Seats: azleg.gov member pages print a member's one-day stand-in seat as "( until 03-13-2024 )", and the
  index keeps it as a seat held until that day, so `get_committees` lists such a senator among the members ("member
  until 2024-03-13"): 2024's Senate Health and Human Services lists Anna Hernandez, who sat on it for March 12 only,
  in Senator Gonzales's place. Of the Senate's dated "member until" seats, at least 35 of 40 in 2024 and 14 of 32 in
  2023 are such stand-ins, matched to the Senate journal's announcement for that day. Stand-ins the member pages do
  not show are not held at all (Representative Gutierrez for Representative Shah in House Health & Human Services on
  January 29, 2024).
- Appropriations: in a sample of 57 lines of the GAO's Annual Financial Reports for FY2005, FY2015 and FY2024 (the
  first 10 lines of the first A, C and E agency), the 43 of FY2005 and FY2015 agree with the printed report on all
  eight figures, and the 18 lines linked to an act section are all printed there, under that agency's or division's
  heading. Community colleges' aid lines (equalization, operating state aid, STEM and workforce), which the report
  files under the Department of Administration, are linked for most years through FY2008 (26 of 27 in FY2005) and
  rarely from FY2011 on (1 of 39 in FY2024), although the general appropriation act prints each amount beside the
  county's name under "ARIZONA COMMUNITY COLLEGES": unlinked does not mean no act.
- Scheduled repeals: `get_scheduled_repeals` lists 101 dated repeals (and 111 conditional ones without a date). Every
  one was checked: the 89 that name a session law against that section's text and every later act that amended or
  repealed it (including the 2026 chaptered acts' text, below); the 5 from 2024 Propositions 311 and 312 and 36-2203
  (a date in the statute's own subsection C) for later amendments, none of which moved them; the 6 read from a 2026
  compilation heading as printed. 92 give the date that is the law, 4 of them the date a later act moved it to
  (36-1801 and 36-1802, Laws 2025 ch. 239 sec. 8; 36-595.03, ch. 241 sec. 13; 31-291, ch. 229 sec. 3). 9 of the 101 do
  not. Moved by a 2026 act, the tool's date first, then the date that is the law: 41-608.04 and 43-1086, January 1,
  2027, now January 1, 2032 (repealed from and after December 31, 2031: Laws 2026 ch. 134 sec. 9); 45-118, April 1,
  2027, now April 1, 2031 (ch. 131 sec. 3); 45-615.01, April 1, 2028, now April 1, 2033 (ch. 131 sec. 4); 42-1009,
  January 1, 2030, now January 1, 2032 (ch. 137 sec. 3). Cancelled, the setting provision itself repealed: 38-672 and
  38-673, January 1, 2027 (Laws 2026 ch. 18 sec. 2); 26-107, July 1, 2028 (Laws 2025 ch. 238 sec. 9); 38-961 and the
  rest of title 38, chapter 6, article 1, October 1, 2025 (Laws 2025 ch. 208 sec. 2). Each of the nine rows names the
  later act (`changed_since`; `undone_by` for a cancellation), but its `date` is Legislative Council's and a cancelled
  repeal stays in its year's list. On the section itself, `get_section` and `get_section_history` carry the same entry
  and a caveat. For the five moved, the caveat gives the date as the list's, not as fact: "Legislative Council's list
  gives 41-608.04 as repealed effective 2027-01-01 by L08, Ch. 243, sec. 6, as amended by L12, Ch. 281, sec. 2 & L18,
  Ch. 199, sec. 3 (Military family relief fund), but since that list Laws 2026, ch. 134 changed the session-law
  section that sets it, so that date may no longer hold; the 2026 compilation's heading prints (Rpld. 1/1/32). ...
  check the act." That heading note, quoted in the caveat and printed in the served 2026 text, gives the date that is
  the law for four of the five ("(Rpld. 1/1/32)" for 41-608.04, 43-1086 and 42-1009; "(Rpld. 4/1/31)" for 45-118).
  45-615.01's heading prints none, so its caveat ends at "may no longer hold" and its new date, April 1, 2033, appears
  nowhere in the tools' output. For a cancelled repeal the caveat says "was set to be repealed ... but Laws 2026, ch.
  18 repealed that provision"; the four cancelled print no heading note, as is right. `get_section` gives a scheduled
  repeal only for the section Council's list names: for the other sections of a chapter or article it lists and for
  the sections dated only by their own heading, it shows none: 116 of the 212 rows of `get_scheduled_repeals`, 29 of
  them dated (23 in a chapter or article: 36-1802 to 36-1807, 41-2102 to 41-2106, 36-2999.52 to 36-2999.57, 31-282 to
  31-285, 36-198.01 and 46-342; 6 dated by their heading, which the served text prints). `get_scheduled_repeals` lists
  them all; none of the nine above is among them. In title 41 every section whose 2026 text prints a repeal dated
  2027-2030 (10) is in the tool's list.
- 2026 acts that amend an earlier session law: for 15 of the 25 such sections in the 2026 chaptered acts the index
  holds only the line "... is amended to read:"; the amended section's text was split into the act's own section of
  the same number (Laws 2026 ch. 134's section 6 ends with the 2008 act's "Sec. 6. Delayed repeal" as amended), so
  `get_act` on the amending section shows no new text and the act's own section shows text that is not its own. The
  misplaced text gives only low-confidence mentions (2026 ch. 134 sec. 6 on 41-608.04 and 43-1086, ch. 131 sec. 2 on
  45-118, ch. 137 sec. 3 on 42-1009), no change in any section's history; this is also why the new repeal dates above
  were not read.
- Amendments and versions: in a sample of HB 2150, HB 2450, SB 1150 and SB 1450 of the regular sessions of 2005, 2015
  and 2025, the 19 amendments `get_amendments` lists agree with the journals and the amendment files on chamber,
  stage, committee and status, and the two floor amendments' sponsors agree; no amendment the journals or files show
  is missing. The rows carry no date, and committee amendments no author, though the files name one; an amendment that
  failed in committee is "proposed" (2005 HB 2450, Senate Judiciary, Harper's five-line amendment, failed 2-6-0). An
  amendment's `cites` can hold the drafter's telephone number printed as "Phone Number 6-4543" read as A.R.S. 6-4543:
  107 rows of 2015-2025, so a search by such a section finds them. All 22 versions `get_bill_versions` lists for these
  bills are the versions named, and the enacted bills link their acts; 2025's SB 1150 Senate engrossed version, which
  the Senate passed amended, is not held. The 2005 versions came from azleg.gov directly, not the Wayback Machine as
  the tool's caveat says; a version's title can omit the "(now: ...)" line its PDF prints (2025 SB 1150's House
  engrossed), and `get_bills` the "(now: ...)" title the journals print (2005 HB 2450, "concealed weapons
  certification").
