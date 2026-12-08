# The index's legislators against the State Library's list, 2026-11-25

The persons table in dist/azlex.sqlite (built from the rosters) against the State Library's list of legislators (1717 names, data/azlibrary/legislators_list_2026-11-25.tsv, the maintainer's own export of 2026-11-25). The list is of elected legislators, names only. Read by scripts/review/azlibrary_names.py; no data changed: the fixes below are proposals for a human reviewer.

## After release

Approved 2026-11-25 to wait until after the release (about 11/27): joining the possible splits below into one
person each, and the reviewed.py spelling corrections the misreadings propose (each after reading the page).
Done for the release: the degree fix for the captures, and persons.library_id for the persons matched one to
one (the ambiguous matches and the possible splits get none yet).

## Checked by a human reviewer

- Paton (library id 1083): the index's "Jonathan Paton" is right. The library's own page for 1083 heads it "Jonathon L. Paton", but its biography, quoted from the Legislature's member page, spells "Jonathan Paton" and "JONATHAN L. PATON" throughout. The library's heading is the misprint. Keep the index's spelling; join by library id only. (The page, saved by the user 2026-11-25, also records his resignation from the Senate on Feb. 22, 2010, and Frank Antenori's appointment to the seat on March 2, 2010; the index has no member changes after 1996.)
- Austin, Henry (library id 54): the index knows him only as a member change, with no person record. Sidney Kartus was expelled from the House on Oct. 1, 1948, and "Henry A. Austin" was seated for Maricopa on Oct. 7, 1948, in the 18th Legislature's 7th special session (member_changes, source "both"; the library page cites House Journal pp. 109, 138). He is missing from persons because a successor with no roster entry gets no person row. 68 of the 124 successors in member_changes have no roster entry. After the release, make each one a person, linked by library id where the list has one.
- Bailey, Clara Josephine (library id 66): she is the person "Mrs. Weldon Bailey" (bailey-weldon-22-house, 1955). Name the person by her own name after the release. Her library page, citing House Journal 22nd Leg. 1st Special Session pp. [3]-4, also shows the 1955 Santa Cruz House seat recorded wrong:
  - In Nov. 1954 Neilson Brown was elected to the Senate, and Robert R. Hathaway to Brown's House seat, though Hathaway was under 25. Brown resigned; in Dec. 1954 the Board of Supervisors appointed Bailey.
  - Bailey served the 1st regular session. She resigned Oct. 24, 1955, and Hathaway was seated.
  - In the index, Brown's resignation has no successor. The Richards row "Robert R. Hathaway, other, successor Josephine Bailey, 1955-01-10" should be Brown to Bailey. Hathaway is on the 1st regular session's roster though not yet seated.
  - hathaway-robert-r-22-house (1955-66) and hathaway-robert-h-23-house (1957-58) look like one person.
- Ulm, John C. Scott (library id 1392): the index's service agrees: Senate, District 9, 31st Legislature 1st and 2nd regular sessions. The roster prints "John (C.) Scott Ulm"; the parser drops the parenthesized initial (key ulm-john-scott-31-senate), so the name rules miss him. After the release: read a parenthesized initial as a middle initial, and give the person library id 1392.
- Rosenbaum, Edwynne Cutler "Polly" (library id 1213). Her page cites House Journal 19th Leg. 1949, pp. 36-71: Rep. William George Rosenbaum died Jan. 12, 1949, and his wife took the oath for Gila District 3 on Jan. 17, 1949.
  - member_changes (19th 1st regular, source both) names the one who died as "Mrs. W. G. Rosenbaum". It should be W. G. (William George) Rosenbaum, the husband, whose roster name the row took from her.
  - She is split across three persons: rosenbaum-w-g-19-house (1949-50, "Mrs. W. G. Rosenbaum"), rosenbaum-edwynne-c-20-house (1951-94) and rosenbaum-edwynne-o-20-house (1951-52, OCR "O" for C). They should be one person, 1949-1994, library id 1213. Her husband, rosenbaum-william-g-8-house (1927-48), is a separate person, correctly.
  - The same mistake is in the 10th Legislature (1931): "Mrs. Mary Francis, died", succeeded by Mary Francis. It is probably her husband who died. The rule to fix: where the departing name is "Mrs. ..." and the successor has the same surname, the departing name was taken from the widow's roster entry; name the husband instead.
- Farnsworth, David C. (library id 431): one person in the library (House District 4, Snowflake, 1995-96; Senate, Mesa, 2013-2026), two in the index: farnsworth-david-42-house and farnsworth-david-c-51-senate. The split is confirmed: join them after the release. Chambers, districts (4, 16, 10) and home towns agree session by session. The library gives District 17 for the 52nd 1st regular session only (16 everywhere else, including that year's special session); the index's 16 is likely right.
- Westover, Anna Rebecca (library id 1454): the person "Mrs. J. H. Westover" (westover-j-h-4-house, Yuma, 4th Legislature 1919) is she; the library lists the same service (regular and 1st special sessions). After the release: her own name, library id 1454. John L. Westover (Navajo, 1943-46; library id 1455) is a different person, correctly kept apart.

## Numbers

- persons in the index: 1795
- matched by library id (a Wayback capture's service joins the entries, and the list carries the id): 221
- matched exactly by name (surname and given names as the list prints them): 1139
- matched after normalization (initials, abbreviations, nicknames, punctuation, suffixes ignored): 343
- of the matched, one to one (the person can carry the library id): 1582
  - by the capture's id 221, by name 1361
- matched but ambiguous (two list names, or a list name two persons share equally): 121
- persons matching no list name: 92
  - (a) likely misreadings: 52
    - (a1) beside a near list name no person matches: 13
    - (a2) beside a near list name another person matches (likely one legislator split, one spelling misread): 39
  - (b) appointees, who may never have been elected: 1 (those beside a near list name are counted under (a) too)
  - (c) no candidate by the name rules: 40
    - (c1) a roster row the parser misreads (a comma for a period, an office), with an evident list name: 3
    - (c2) not a name (a heading or OCR noise read as a member): 4
    - (c3) a wife under her husband's name (Mrs. and his initials), a list name of the surname: 6
    - (c4) no candidate: 27
- list names matching no person: 70
- list names matching two or more persons: 140
  - possible splits (the only compatible list name of each of its persons): 39, 82 persons
  - weak possible splits (initials only, over 10 years apart): 11
  - namesakes: 90
- persons who could carry a library id once the possible splits (not the weak ones) are joined: 1653
- Wayback captures with service: 235; their ids on the list: 235; the capture's name agreeing with the list's for the same id: 235; captures joining one person: 221

Levels: exact = the same surname (letters only) and given names a roster prints as the list does (in full, the
first name with middle initials, the first name alone, or the nickname). normalized = the same surname and names
compatible by the persons table's own rules (persons.names_ok: initials, Wm., nicknames). near = the same surname
with a first name a letter or two off, or a surname close to the list's (same first letter or ending, a ratio of
0.75 or more) with compatible given names or the same first initial.

## Top 20 likely misreadings

From (a1) and (a2) together: the surname close (a ratio of 0.8 or more), the middle initials not clashing, not a
parse artifact; a list name no other person matches, or one held by a person beside them in years and chamber,
ranks higher. Read the page first (see (a) for the proposal).

| # | person (years) | index spelling(s) | list name (library id) | the list name's other person | roster source |
|---|---|---|---|---|---|
| 1 | martensen-merton-9-senate (1929) | Merton Martensen | Martenson, Merton (901) | none | 9th-legislature-1st-regular-session senate, node 20965 p. 18 |
| 2 | haber-clara-s-21-house (1953) | Clara S. Haber] | Haberl, Clara S. (573) | haberl-clara-s-21-house (1953-1954) | 21st-legislature-1st-regular-session house, node 252936 p. 17 |
| 3 | hutchinson-etta-mae-25-house (1961) | Etta Mae Hutchinson | Hutcheson, Etta Mae (697) | hutcheson-etta-mae-21-house (1953-1972) | 25th-legislature-1st-special-session house, node 252944 p. 11 |
| 4 | seaburg-eaner-t-23-house (1957) | Eaner T. Seaburg | Seaberg, Eaner T. (1250) | seaberg-eaner-t-23-house (1958) | 23rd-legislature-1st-regular-session house, node 20930 p. 27 |
| 5 | suber-kenneth-k-10-house (1931) | Kenneth K. Suber | Surber, Kenneth Keith (1349) | surber-kenneth-k-11-house (1933) | 10th-legislature-1st-regular-session house, node 20970 p. 50 |
| 6 | carsen-william-m-23-house (1957) | William M. Carsen | Carson, William M. (237) | carson-william-m-23-house (1958-1962) | 23rd-legislature-1st-regular-session house, node 20930 p. 27 |
| 7 | beham-thomas-g-27-house (1965-1966) | Thomas G. Beham | Beaham, II, Thomas Graham (98) | beaham-thomas-g-27-house (1965) | 27th-legislature-4th-special-session house, node 20929 p. 12; 27th-legislature-2nd-regular-session house, node 252950 p. 24 |
| 8 | peterson-david-42-senate (1995) | Peterson, David | Petersen, David A. (1112) | petersen-david-42-senate (1996-2002) | 42nd-legislature-1st-regular-session senate, node 20959 p. 7 |
| 9 | kelly-roy-f-9-house (1929) | Roy F. Kelly | Kelley, Roy Flewen (769) | kelley-roy-f-10-house (1931-1933) | 9th-legislature-1st-regular-session house, node 20965 p. 21 |
| 10 | larsen-augusta-t-22-house (1955) | Augusta T. Larsen | Larson, Augusta Treat (828) | larson-augusta-t-22-house (1955-1962) | 22nd-legislature-1st-regular-session house, node 20932 p. 20 |
| 11 | simmer-clay-22-senate (1956) | Clay Simmer | Simer, Clay Burdette (1269) | simer-clay-b-17-house (1945-1966) | 22nd-legislature-2nd-regular-session senate, node 252942 p. 18 |
| 12 | newberry-john-e-2-house (1915) | John E. Newberry | Newbury, John Eckford (1033) | none | 2nd-legislature-1st-regular-session house, node 167306 p. 4 |
| 13 | reagan-michelle-51-senate (2013) | Michelle Reagan | Reagan, Michele (1162) | reagan-michele-46-house (2003-2014) | 51st-legislature-1st-regular-session senate, node 21022 p. 12 |
| 14 | palmer-micheal-d-39-house (1990) | Palmer, Micheal D | Palmer, Michael "Mike" D. (1077) | palmer-michael-d-39-house (1989-1992) | 39th-legislature-2nd-regular-session house, node 20914 p. 10 |
| 15 | ivy-vernetie-o-8-house (1927) | Vernetie O. Ivy | Ivy, Vernettie Oscar (704) | ivy-vernettie-o-6-house (1923-1929) | 8th-legislature-1st-regular-session house, node 20975 p. 10 |
| 16 | lentz-malcom-l-22-house (1955) | Malcom L. Lentz | Lentz, Malcolm Louis (839) | lentz-malcolm-l-22-house (1955-1958) | 22nd-legislature-1st-regular-session house, node 20932 p. 19 |
| 17 | hill-jeffery-j-36-senate (1984) | Hill, Jeffery J | Hill, Jeffrey John (646) | hill-jeffrey-j-34-senate (1979-1990) | 36th-legislature-2nd-regular-session senate, node 20920 p. 7 |
| 18 | paton-jonathan-47-house (2005-2009) | Paton, Jonathan | Paton, Jonathon L. (1083) | none | 47th-legislature-1st-regular-session house, node 20995 p. 10; 47th-legislature-2nd-regular-session house, node 21008 p. 10 |
| 19 | peten-gerae-53-house (2017-2019) | Gerae Peten | Peten, Geraldine (1677) | peten-geraldine-53-house (2018-2020) | 53rd-legislature-1st-regular-session house, node 21034 p. 7; 54th-legislature-1st-regular-session house, node 21036 p. 8 |
| 20 | retzloff-lillhan-23-house (1957) | Lillhan Retzloff | Retzloff, Lillian E. (1169) | retzloff-lillian-22-house (1955-1958) | 23rd-legislature-1st-regular-session house, node 20930 p. 26 |

## Library ids from the Wayback captures

Five captures print a degree after the name, which persons.parse_name took for the given names ("John F. Wettaw,
Ph.D." as "ph", "d"), so the captures joined no roster entry. Fixed 2026-11-25 (approved for the release):
azlibrary._entry leaves the degrees (M.D., D.D.S., Ph.D.) and "Dr." off first. Each now joins its roster entries (the persons they are):

- 1456: capture "John F. Wettaw, Ph.D.", list "Wettaw, Ph.D., John F.", persons its roster entries are: 1
- 1253: capture "Dr. Charles William Sechrist, M.D.", list "Sechrist, M.D., Dr. Charles William", persons its roster entries are: 1
- 309: capture "Dr. Carroll Clark Creighton, M.D.", list "Creighton, M.D., Dr. Carroll Clark", persons its roster entries are: 0 (no roster row of the name: not in the index)
- 163: capture "Benjamin Edward Briscoe, M.D.", list "Briscoe, M.D., Benjamin Edward", persons its roster entries are: 1
- 143: capture "Frank William Boville, D.D.S.", list "Boville, D.D.S., Frank William", persons its roster entries are: 1

The other 14 captures with service join no single person (their service names no roster entry, or
entries another capture claims too); whether the name match gave the id a person anyway:

- 1527: "Micheal/Michael Mike F. Murphy" (the capture: legislatures 6-8, house), persons its roster entries are: 0; by name: none
- 1338: "Esther Louise Struckmeyer" (the capture: legislatures 13-13, house), persons its roster entries are: 0; by name: none
- 1256: "Verne Daniel Seidel, Jr." (the capture: legislatures 37-37, house), persons its roster entries are: 0; by name: none
- 1083: "Jonathon L. Paton" (the capture: legislatures 47-49, house/senate), persons its roster entries are: 0; by name: none
- 1018: "Frances Willard Munds" (the capture: legislatures 2-2, senate), persons its roster entries are: 0; by name: none
- 627: "William Clark Henderson" (the capture: legislatures 9-9, house), persons its roster entries are: 0; by name: none
- 527: "Morris Goldwater" (the capture: legislatures 2-2, senate), persons its roster entries are: 0; by name: none
- 514: "Samuel Buckley Gilliland" (the capture: legislatures 5-5, house), persons its roster entries are: 0; by name: none
- 320: "Michael James Glen Cunniff" (the capture: legislatures 1-1, senate), persons its roster entries are: 0; by name: none
- 309: "Dr. Carroll Clark Creighton, M.D." (the capture: legislatures 26-26, house), persons its roster entries are: 0; by name: none
- 116: "Jessie Gray Bevan" (the capture: legislatures 10-11, house), persons its roster entries are: 0; by name: none
- 112: "Rachel Emma Berry" (the capture: legislatures 2-2, house), persons its roster entries are: 0; by name: none
- 66: "Clara Josephine Bailey" (the capture: legislatures 22-22, house), persons its roster entries are: 0; by name: none
- 10: "David Anderson Adams" (the capture: legislatures 10-10, house), persons its roster entries are: 0; by name: none

The capture file holds 241 pages of 235 legislators (some legislators captured twice); every legislator's name was checked above, 0 left out.

## (a) Likely misreadings

A person matching no list name, beside a list name close to theirs. Most likely first. Each shows the index's
spellings, the person's years, the roster behind the spelling (session, chamber, Arizona Memory node and PDF
page), and the list's name. A near name is a candidate, not proof. The proposal for each: read the page. If it
prints the list's spelling, the OCR misread it: add a reviewed.py correction of the row. If it prints the
index's spelling (a period roster's own spelling, "Francis W. Munds" for Frances Willard; or the list's error),
leave the row alone and join the person to the list by its library id. Rows tagged "parse" are the parser's
misreading of a row printed correctly (a parenthesis dropped), a code fix rather than a correction.

### (a1) The list name matches no other person

| # | person (years) | index spelling(s) | list name (library id) | roster source |
|---|---|---|---|---|
| 1 | ulm-john-scott-31-senate (1973-1974) (parse) | John (C.) Scott Ulm | Ulm, John C. Scott (1392) | 31st-legislature-1st-regular-session senate, node 20917 p. 27; 31st-legislature-2nd-regular-session senate, node 20919 p. 28 |
| 2 | christy-william-d-9-house (1929) | William D. Christy | Christy, William G. (260) | 9th-legislature-1st-regular-session house, node 20965 p. 21 |
| 3 | martensen-merton-9-senate (1929) | Merton Martensen | Martenson, Merton (901) | 9th-legislature-1st-regular-session senate, node 20965 p. 18 |
| 4 | moore-robert-l-7-senate (1925-1939) | Robert L. Moore | Moore, Robert E. Lee (1003) | 7th-legislature-regular-session senate, node 20931 p. 7; 13th-legislature-1st-regular-session senate, node 20966 p. 29 |
| 5 | moore-robert-il-6-senate (1923) | Robert IL. Moore | Moore, Robert E. Lee (1003) | 6th-legislature-regular-session senate, node 20986 p. 10 |
| 6 | studley-charles-f-8-house (1927) | Chas. F. Studley, Jr | Studley, Jr., Charles Henry (1340) | 8th-legislature-1st-regular-session house, node 20975 p. 11 |
| 7 | earl-marie-s-23-house (1957-1960) (parse) | Marie S. Earl; Marie S. Earl (Mrs.) | Earl, Marie L. Skousen (384) | 23rd-legislature-1st-regular-session house, node 20930 p. 25; 23rd-legislature-1st-special-session house, node 20989 p. 9 |
| 8 | newberry-john-e-2-house (1915) | John E. Newberry | Newbury, John Eckford (1033) | 2nd-legislature-1st-regular-session house, node 167306 p. 4 |
| 9 | paton-jonathan-47-house (2005-2009) | Paton, Jonathan | Paton, Jonathon L. (1083) | 47th-legislature-1st-regular-session house, node 20995 p. 10; 47th-legislature-2nd-regular-session house, node 21008 p. 10 |
| 10 | berry-rachael-2-house (1915) | Rachael Berry | Berry, Rachel Emma (112) | 2nd-legislature-1st-regular-session house, node 167306 p. 4 |
| 11 | munds-francis-w-2-senate (1915) | Francis W. Munds | Munds, Frances Willard (1018) | 2nd-legislature-1st-regular-session senate, node 167306 p. 3 |
| 12 | cunniiff-m-g-1-senate (1912) | M. G. Cunniiff | Cunniff, Michael James Glen (320) | 1st-legislature-regular-session senate, node 38743 p. 13 |
| 13 | adam-d-a-10-house (1931) | D. A. Adam | Adams, David Anderson (10) | 10th-legislature-1st-regular-session house, node 20970 p. 48 |

### (a2) The list name matches another person

The near list name is already another person's: where the years are apart or the seat is the same, likely one
legislator the index holds as two persons, one of them under a misread spelling (a split to join as well as a
spelling to correct).

| # | person (years) | index spelling(s) | list name (library id): the person it matches | roster source |
|---|---|---|---|---|
| 1 | simms-marshall-il-22-senate (1955) | Marshall IL. Simms | Simms, Marshall Lee (1270): simms-m-l-19-house (1949-1966) | 22nd-legislature-2nd-special-session senate, node 252940 p. 7 |
| 2 | haber-clara-s-21-house (1953) | Clara S. Haber] | Haberl, Clara S. (573): haberl-clara-s-21-house (1953-1954) | 21st-legislature-1st-regular-session house, node 252936 p. 17 |
| 3 | hathaway-robert-h-23-house (1957-1958) | Robert H. Hathaway | Hathaway, Robert Richard (603): hathaway-robert-r-22-house (1955-1966) | 23rd-legislature-1st-regular-session house, node 20930 p. 28; 23rd-legislature-1st-special-session house, node 20989 p. 12 |
| 4 | hutchinson-etta-mae-25-house (1961) | Etta Mae Hutchinson | Hutcheson, Etta Mae (697): hutcheson-etta-mae-21-house (1953-1972) | 25th-legislature-1st-special-session house, node 252944 p. 11 |
| 5 | waters-charles-t-4-house (1919) | Chas. T. Waters | Waters, Charles Richard (1432): waters-charles-8-senate (1927) | 4th-legislature-regular-session house, node 38753 p. 836 |
| 6 | seaburg-eaner-t-23-house (1957) | Eaner T. Seaburg | Seaberg, Eaner T. (1250): seaberg-eaner-t-23-house (1958) | 23rd-legislature-1st-regular-session house, node 20930 p. 27 |
| 7 | donnelly-thomas-j-8-senate (1927) | Thomas J. Donnelly | Donnelly, Thomas William (360): donnelly-t-w-7-senate (1925-1931) | 8th-legislature-1st-regular-session senate, node 20975 p. 7 |
| 8 | suber-kenneth-k-10-house (1931) | Kenneth K. Suber | Surber, Kenneth Keith (1349): surber-kenneth-k-11-house (1933) | 10th-legislature-1st-regular-session house, node 20970 p. 50 |
| 9 | carsen-william-m-23-house (1957) | William M. Carsen | Carson, William M. (237): carson-william-m-23-house (1958-1962) | 23rd-legislature-1st-regular-session house, node 20930 p. 27 |
| 10 | udall-jesse-j-11-house (1933) | Jesse J. Udall | Udall, Jesse Addison (1389): udall-jesse-a-10-house (1931) | 11th-legislature-1st-regular-session house, node 20987 p. 5 |
| 11 | beham-thomas-g-27-house (1965-1966) | Thomas G. Beham | Beaham, II, Thomas Graham (98): beaham-thomas-g-27-house (1965) | 27th-legislature-4th-special-session house, node 20929 p. 12; 27th-legislature-2nd-regular-session house, node 252950 p. 24 |
| 12 | kelly-roy-f-9-house (1929) | Roy F. Kelly | Kelley, Roy Flewen (769): kelley-roy-f-10-house (1931-1933) | 9th-legislature-1st-regular-session house, node 20965 p. 21 |
| 13 | larsen-augusta-t-22-house (1955) | Augusta T. Larsen | Larson, Augusta Treat (828): larson-augusta-t-22-house (1955-1962) | 22nd-legislature-1st-regular-session house, node 20932 p. 20 |
| 14 | simmer-clay-22-senate (1956) | Clay Simmer | Simer, Clay Burdette (1269): simer-clay-b-17-house (1945-1966) | 22nd-legislature-2nd-regular-session senate, node 252942 p. 18 |
| 15 | humt-ruth-i-22-house (1956) | Ruth I. Humt | Hunt, Ruth Irene (694): hunt-ruth-i-22-house (1955) | 22nd-legislature-2nd-regular-session house, node 252942 p. 20 |
| 16 | reagan-michelle-51-senate (2013) | Michelle Reagan | Reagan, Michele (1162): reagan-michele-46-house (2003-2014) | 51st-legislature-1st-regular-session senate, node 21022 p. 12 |
| 17 | ivy-vernetie-o-8-house (1927) | Vernetie O. Ivy | Ivy, Vernettie Oscar (704): ivy-vernettie-o-6-house (1923-1929) | 8th-legislature-1st-regular-session house, node 20975 p. 10 |
| 18 | lentz-malcom-l-22-house (1955) | Malcom L. Lentz | Lentz, Malcolm Louis (839): lentz-malcolm-l-22-house (1955-1958) | 22nd-legislature-1st-regular-session house, node 20932 p. 19 |
| 19 | peten-gerae-53-house (2017-2019) (appointed) | Gerae Peten | Peten, Geraldine (1677): peten-geraldine-53-house (2018-2020) | 53rd-legislature-1st-regular-session house, node 21034 p. 7; 54th-legislature-1st-regular-session house, node 21036 p. 8 |
| 20 | retzloff-lillhan-23-house (1957) | Lillhan Retzloff | Retzloff, Lillian E. (1169): retzloff-lillian-22-house (1955-1958) | 23rd-legislature-1st-regular-session house, node 20930 p. 26 |
| 21 | haugh-joon-h-26-house (1963) | Joon H. Haugh | Haugh, John Harms (606): haugh-john-h-21-house (1953-1970) | 26th-legislature-1st-special-session house, node 252945 p. 12 |
| 22 | roeder-jehn-d-28-house (1967) | Jehn D. Roeder | Roeder, John David (1206): roeder-john-d-28-house (1967-1976) | 28th-legislature-3rd-special-session house, node 20962 p. 12 |
| 23 | lujan-davis-47-house (2005) | Lujan, Davis | Lujan, David M. (870): lujan-david-m-47-house (2006-2012) | 47th-legislature-1st-regular-session house, node 20995 p. 10 |
| 24 | farmer-hugh-b-18-senate (1948) | Hugh B. Farmer | Farmer, Hugo Benjamin (430): farmer-hugo-9-senate (1929-1948) | 18th-legislature-3rd-special-session senate, node 252896 p. 7 |
| 25 | autremont-h-h-d-16-senate (1943) | H. H. d’ Autremont | d'Autremont, Hubert Hart (333): d-autremont-h-h-15-senate (1941-1947) | 16th-legislature-1st-regular-session senate, node 252888 p. 4 |
| 26 | mecbrayer-w-d-7-house (1925) | W. D. MecBrayer | McBrayer, William David (919): mcbrayer-w-d-8-house (1927) | 7th-legislature-regular-session house, node 20931 p. 9 |
| 27 | kelley-w-b-10-senate (1931) | W. B. Kelley | Kelly, William Beatty (770): kelly-w-b-11-senate (1933-1937) | 10th-legislature-1st-regular-session senate, node 20970 p. 47 |
| 28 | franz-al-26-house (1963) | Al Franz | Frantz, Jr., Albert Edward (476): frantz-al-26-house (1963-1966) | 26th-legislature-1st-regular-session house, node 252946 p. 22 |
| 29 | denney-bob-36-house (1984) | Denney, Bob | Denny, Robert "Bob" Marion (348): denny-bob-34-house (1979-1992) | 36th-legislature-2nd-regular-session house, node 20920 p. 8 |
| 30 | connor-pat-43-senate (1997) | Connor, Pat | Conner, Earl Patrick "Pat" (279): conner-pat-41-house (1993-1998) | 43rd-legislature-1st-regular-session senate, node 20950 p. 7 |
| 31 | kuteh-lee-20-house (1952) | Lee Kuteh | Kutch, William Lee (819): kutch-lee-20-house (1951-1952) | 20th-legislature-2nd-special-session house, node 20939 p. 8 |
| 32 | bailey-weldon-22-house (1955) | Mrs. Weldon Bailey | Barkley, Wilbur Benton (81): barkley-w-b-20-house (1951-1964) | 22nd-legislature-1st-regular-session house, node 20932 p. 21 |
| 33 | penmy-d-m-16-house (1943) | D. M. Penmy | Penny, Sr., Dorrance Markham (1104): penny-d-m-10-house (1931-1945) | 16th-legislature-1st-regular-session house, node 252888 p. 7 |
| 34 | hoey-jim-26-house (1964) | Jim HOEY | Holley, James “Jim” Franklin (655): holley-jim-26-house (1963-1970) | 26th-legislature-2nd-regular-session house, node 20938 p. 21 |
| 35 | henderson-w-g-9-house (1929) | W. G. Henderson | Herndon, Charles Wilson (633): herndon-c-w-4-senate (1919) | 9th-legislature-1st-regular-session house, node 20965 p. 21 |
| 36 | peterson-david-42-senate (1995) | Peterson, David | Patterson, Daniel Ryan (1084): patterson-daniel-49-house (2009-2011); Patterson, Sr., Don Robert (1085): patterson-don-r-12-house (1935-1936); Petersen, David A. (1112): petersen-david-42-senate (1996-2002) | 42nd-legislature-1st-regular-session senate, node 20959 p. 7 |
| 37 | palmer-micheal-d-39-house (1990) | Palmer, Micheal D | Palmer, Michael "Mike" D. (1077): palmer-michael-d-39-house (1989-1992); Plummer, Mack Carter (1133): plummer-m-c-27-house (1965), plummer-m-c-27-house-phoenix (1965-1966) | 39th-legislature-2nd-regular-session house, node 20914 p. 10 |
| 38 | hill-jeffery-j-36-senate (1984) | Hill, Jeffery J | Hill, Jeffrey John (646): hill-jeffrey-j-34-senate (1979-1990); Hull, Jane Dee (686): hull-jane-d-34-house (1979-1993) | 36th-legislature-2nd-regular-session senate, node 20920 p. 7 |
| 39 | roberts-c-w-1-senate (1912) | C. W. Roberts | Rogers, Chester Earl (1208): rogers-c-earl-6-house (1923), rogers-s-c-8-house (1927); Rogers, Spencer Chase (1210): rogers-c-earl-6-house (1923), rogers-s-c-8-house (1927); Rogers, Wendy (1701): rogers-wendy-55-senate (2021-2026) | 1st-legislature-regular-session senate, node 38743 p. 13 |

## (b) Appointees

Persons matching no list name who were appointed to a vacancy (a roster note, or the successor in
data/member_changes/*.tsv): the library lists elected legislators, so it may leave them out.
Of the 72 appointed persons in the index, 71 match a list name.

- peten-gerae-53-house (2017-2019): Gerae Peten. roster note: appointed August 16. Roster: 53rd-legislature-1st-regular-session house, node 21034 p. 7; 54th-legislature-1st-regular-session house, node 21036 p. 8

## (c) No candidate by the name rules

### (c1) A row the parser misreads, with an evident list name

Read again with its commas as periods or an office left off, the row matches a list name: a code fix in
persons.parse_name (or a reviewed.py correction of the row), not a misread name.

- haldiman-pres-12-senate (1935): Joe C. Haldiman, Pres. Roster: 12th-legislature-1st-regular-session senate, node 20956 p. 4. List: Haldiman, Jr., Joseph "Joe" Charles (576); Haldiman, Sr., Joseph "Joe" Charles (575).
- a-c-stanton-16-senate (1943): A, C, Stanton. Roster: 16th-legislature-1st-regular-session senate, node 252888 p. 4. List: Stanton, Alfred Clarence (1309).
- augusta-t-larson-22-house (1955): Augusta, T. Larson. Roster: 22nd-legislature-2nd-special-session house, node 252940 p. 11. List: Larson, Augusta Treat (828).

### (c2) Not a name

A heading, a note or OCR noise the roster reader took for a member: rows to drop on review.

- ccccrinrceereeercereceeeceeeeenees-arnold-elias-25-house (1961): Arnold Elias (D) ccccrinrceereeercereceeeceeeeenees. Roster: 25th-legislature-1st-special-session house, node 252944 p. 11.
- rhodes-appointed-to-replace-b-c-27-senate (1965): Appointed to replace B. C. Rhodes. Roster: 27th-legislature-3rd-special-session senate, node 252949 p. 9.
- nhi-majority-tl-sein-45-house (2001): Majority TL SEIN NHI 07.8. Roster: 45th-legislature-1st-regular-session house, node 21009 p. 9.
- pockets-45-house (2001): Pockets, = 0. Roster: 45th-legislature-1st-regular-session house, node 21009 p. 10.

### (c3) A wife under her husband's name

"Mrs." with her husband's initials (or name), which the persons rules keep apart from his name; the list's
legislators of that surname, one of them likely her (by her own name, the list's form).

- westover-j-h-4-house (1919): Mrs. J. H. Westover. Roster: 4th-legislature-regular-session house, node 38753 p. 836. List: Westover, Anna Rebecca (1454); Westover, John Lycurgus (1455).
- bevan-j-e-10-house (1931-1933): Mrs. J. E. Bevan. Roster: 10th-legislature-1st-regular-session house, node 20970 p. 48; 11th-legislature-1st-regular-session house, node 20987 p. 5. List: Bevan, Jessie Gray (116).
- porter-dbridgie-m-12-house (1936-1937): DBridgie M. Porter; DBridgie M. Porter (Mrs.). Roster: 12th-legislature-1st-special-session house, node 20982 p. 17; 13th-legislature-1st-regular-session house, node 20966 p. 30. List: Porter, Bridget “Bridgie” Maher (1138); Porter, William Sanford (1139).
- rosenbaum-w-g-19-house (1949-1950): Mrs. W. G. Rosenbaum. Roster: 19th-legislature-1st-regular-session house, node 252893 p. 7; 19th-legislature-1st-special-session house, node 20946 p. 7. List: Rosenbaum, Edwynne Cutler "Polly" (1213); Rosenbaum, William George (1214).
- thode-e-b-22-house (1955-1956): Mrs. E. B. Thode. Roster: 22nd-legislature-1st-regular-session house, node 20932 p. 21; 22nd-legislature-1st-special-session house, node 252941 p. 11. List: Thode, Edna Blodwen "Blodie" (1361).
- thode-e-b-27-senate (1965-1966): Mrs. E. B. Thode. Roster: 27th-legislature-1st-regular-session senate, node 20942 p. 19; 27th-legislature-1st-special-session senate, node 252947 p. 9. List: Thode, Edna Blodwen "Blodie" (1361).

### (c4) No candidate

A name the OCR damaged beyond the near rule, a member the list lacks (the latest sessions; an appointee no note
records after 1996, when member_changes ends), or a list name under another surname (a married name).

- hayhurst-pat-6-senate (1923): Pat Hayhurst. Roster: 6th-legislature-regular-session senate, node 20986 p. 10. List: Hayhurst, Harold “Hal” La Mar (612).
- embach-harry-b-7-house (1925): Harry B. Embach. Roster: 7th-legislature-regular-session house, node 20931 p. 9. List: Embach, Harold Bertram (406).
- mcquillan-c-g-8-house (1927): C. G. McQuillan. Roster: 8th-legislature-1st-regular-session house, node 20975 p. 10.
- benham-w-l-9-house (1929): W. L. Benham. Roster: 9th-legislature-1st-regular-session house, node 20965 p. 22.
- whiting-e-j-9-senate (1929): E. J. Whiting. Roster: 9th-legislature-1st-regular-session senate, node 20965 p. 18.
- caveness-h-c-10-house (1931): Mrs. H. C. Caveness. Roster: 10th-legislature-1st-regular-session house, node 20970 p. 49.
- witt-ow-t-10-house (1931): OW. T. Witt. Roster: 10th-legislature-1st-regular-session house, node 20970 p. 49.
- combs-j-w-11-house (1933): J. W. Combs. Roster: 11th-legislature-1st-regular-session house, node 20987 p. 6.
- shelton-feli-c-12-house (1936): FEli C. Shelton. Roster: 12th-legislature-1st-special-session house, node 20982 p. 18.
- struckmeyer-fritzi-13-house (1937): Fritzi Struckmeyer. Roster: 13th-legislature-1st-regular-session house, node 20966 p. 30. List: Struckmeyer, Esther Louise (1338).
- rosok-lt-a-18-house (1948): LT A ROSOK. Roster: 18th-legislature-7th-special-session house, node 20940 p. 8.
- allen-rlijah-21-house (1953): Rlijah Allen. Roster: 21st-legislature-1st-regular-session house, node 252936 p. 17.
- riehards-co-j-morris-25-senate (1961): Co J. Morris Riehards. Roster: 25th-legislature-1st-special-session senate, node 252944 p. 7.
- burson-bhrier-t-26-house (1963): Bhrier T. Burson. Roster: 26th-legislature-1st-special-session house, node 252945 p. 10.
- simms-dm-l-27-senate (1965): DM. L. Simms. Roster: 27th-legislature-4th-special-session senate, node 20929 p. 7.
- alexander-c-ntt-28-house (1967): C-ntt Alexander. Roster: 28th-legislature-3rd-special-session house, node 20962 p. 11.
- alexander-rott-28-house (1967): “rott Alexander. Roster: 28th-legislature-2nd-special-session house, node 252953 p. 9.
- c-sawyer-30-house (1972): Ed C, Sawyer. Roster: 30th-legislature-2nd-regular-session house, node 252956 p. 22.
- macy-e-h-lew-35-house (1981-1982): Macy, E. H. Lew. Roster: 35th-legislature-1st-regular-session house, node 20925 p. 8; 35th-legislature-2nd-regular-session house, node 20935 p. 7. List: Macy, Elizabeth "Betty" Lew (882).
- stephens-allen-j-37-senate (1985): Stephens, Allen J. Roster: 37th-legislature-1st-regular-session senate, node 20907 p. 7.
- graham-lisa-40-house (1991-1994): Graham, Lisa. Roster: 40th-legislature-1st-regular-session house, node 20921 p. 7; 40th-legislature-1st-special-session house, node 252979 p. 8. List: Keegan, Lisa Graham (546).
- gleason-mike-43-house (1997-2001): Gleason, Mike. Roster: 43rd-legislature-1st-regular-session house, node 20950 p. 8; 43rd-legislature-2nd-regular-session house, node 21002 p. 9. List: Gleason, Roger Irving (520).
- waters-rac-j-49-house (2010): Waters, Rac J. Roster: 49th-legislature-2nd-regular-session house, node 21013 p. 10.
- smith-austin-56-house (2023-2024): Austin Smith; SMITH, Austin. Roster: 56th-legislature-1st-regular-session house, node 293252 p. 8; 56th-legislature-2nd-regular-session house, node 338597 p. 8.
- lucking-charles-56-house (2024): LUCKING, Charles. Roster: 56th-legislature-2nd-regular-session house, node 338597 p. 7.
- nardozzi-deborah-56-house (2024): NARDOZZI, Deborah. Roster: 56th-legislature-2nd-regular-session house, node 338597 p. 7.
- reim-cody-57-house (2026): Cody Reim. Roster: 57th-legislature-2nd-regular-session house, roster capture.

## List names matching no person

Legislators the index lacks (a roster not read, a session missing), or holds under a spelling the rules don't
join; a near person from (a) is named where there is one.

- Adams, David Anderson (10) (near: adam-d-a-10-house)
- Austin, Henry (54)
- Bailey, Clara Josephine (66)
- Berky, Adolph (110)
- Berry, Rachel Emma (112) (near: berry-rachael-2-house)
- Bevan, Jessie Gray (116)
- Byers, Edward R. (202)
- Caine, Bernard Thomas (204)
- Cavness, Ann Blanche E. (242)
- Christy, William G. (260) (near: christy-william-d-9-house)
- Creighton, M.D., Dr. Carroll Clark (309)
- Cunniff, Michael James Glen (320) (near: cunniiff-m-g-1-senate)
- Curtis, Jr., Joseph Nahum (327)
- DeSouza, James Edward (352)
- Earl, Marie L. Skousen (384) (near: earl-marie-s-23-house)
- Embach, Harold Bertram (406)
- Flood, Elliott Jameson (456)
- Fuchs, Joe (1584)
- Garcia, Maria (1581)
- Gilliland, Samuel Buckley (514)
- Giragi, Louis Joseph (516)
- Gleason, Roger Irving (520)
- Godfrey, Rose Florence (523)
- Goldwater, Morris (527)
- Grijalva, Raúl Manuel (1783)
- Hayhurst, Harold “Hal” La Mar (612)
- Hays, Lyman Henry (616)
- Henderson, William Clark (627)
- Herrell, Lewis R. (636)
- Hochderffer, George Franz (653)
- Keegan, Lisa Graham (546)
- Kelley, Mary Elizabeth (768)
- Kiernan, Edward "Eddie" Powell (781)
- Leeper, J. E. (836)
- Ludwig, Jr., Oswald Cross (868)
- Macy, Elizabeth "Betty" Lew (882)
- Marks, Freeda (897)
- Martenson, Merton (901) (near: martensen-merton-9-senate)
- Martin, Andrew Phillip (902)
- McCoy, Arnold Clifford (931)
- McDonald, Luther Ross (938)
- McFate, Yale (942)
- Moore, Robert E. Lee (1003) (near: moore-robert-l-7-senate; moore-robert-il-6-senate)
- Morgan, Jr., Thomas Bruce (1562)
- Morrison, John Robert (1012)
- Munds, Frances Willard (1018) (near: munds-francis-w-2-senate)
- Murphy, Micheal/Michael Mike F. (1527)
- Newbury, John Eckford (1033) (near: newberry-john-e-2-house)
- Norris, Noemi Rodriguez (1040)
- Olney, Clanton Claborn (1054)
- Orthel, Otto Ferdinand (1066)
- Osborn, Jr., Neri (1068)
- Pannell, Guy Bennett (1080)
- Paton, Jonathon L. (1083) (near: paton-jonathan-47-house)
- Quigley, John Alma (1156)
- Riggs, Don Frederick (1189)
- Rios, Jr., Antonio “Tony” E. (1197)
- Roesner, Harold Carl (1207)
- Ronquillo, Rosalio S. (1211)
- Seidel, Jr., Verne Daniel (1256)
- Sprague, Harriet W. (1304)
- Stanford, William E. (1308)
- Stone, Warren B. (1333)
- Struckmeyer, Esther Louise (1338)
- Studley, Jr., Charles Henry (1340) (near: studley-charles-f-8-house)
- Thrope, Bob (1638)
- Ulm, John C. Scott (1392) (near: ulm-john-scott-31-senate)
- Waughtal, Charles (1436)
- Wedel, William Howard (1443)
- Westover, Anna Rebecca (1454)

## List names matching two or more persons

A possible split is a list name that is the only list name compatible with each of its persons: one legislator
the index holds as two or more persons (years that overlap are marked: a second roster spelling or a misread
home in the same years). Otherwise namesakes: one of the persons is as compatible with another list name
(initials shared by several legislators, a father and son), so the list alone can't join them.

### Possible splits (39)

- Adams White, Ruth N. (14): adams-ruth-21-house (1953, exact); white-ruth-21-house (1953-1958, exact, id); adams-ruth-27-house (1965-1972, exact) [years overlap]
- Bourdon, William Ralph (142): bourdon-william-13-house (1937-1939, exact); bourdon-william-r-22-senate (1955-1958, exact)
- Brooke, Hilliard Thornton (166): brooke-hilliard-t-7-house (1925-1927, exact); brooke-hilliard-t-24-senate (1959-1964, exact)
- Brown, Keith Spalding (174): brown-keith-s-22-house-tucson (1955, exact); brown-keith-s-22-house (1955-1956, exact); brown-keith-23-house (1957-1958, exact) [years overlap]
- Bundgaard, Scott (181): bundgaard-scott-42-house (1995-2002, exact); bundgaard-scott-50-senate (2011, exact)
- Burges, Judy M. (183): burges-judy-m-47-house (2005-2022, exact); burges-judy-50-senate (2012, exact) [years overlap]
- Carlson West, Donna Jean (224): carlson-donna-j-32-house (1976-1980, exact); west-donna-35-house (1981-1982, exact, id)
- Corbett, Hiram "Hi" Stevens (292): corbett-h-s-21-senate (1953, normalized); corbett-h-s-21-senate-tucson (1954-1964, exact, id)
- Craig, William Eugene (305): craig-w-e-18-house (1947-1952, normalized); craig-bill-19-house (1949, normalized) [years overlap]
- Curry, Jr., Michael Edward (325): curry-m-e-12-house (1935, normalized); curry-m-e-12-house-tempe (1936-1941, normalized)
- DeLong, William “Bill” J. (347): delong-william-j-35-house (1981-1985, exact); long-william-j-35-house (1982-1990, exact) [years overlap]
- Devine, John Centennial (353): devine-john-c-3-senate (1917, exact); devine-john-4-senate (1919, exact)
- Eliot, Geraldine "Gerry" F. (394): eliot-geraldine-f-23-house (1957-1958, exact); eliot-gerry-24-house (1959-1964, exact)
- Everall, Jr., Homer Gerard “Jerry” (418): everall-jerry-34-house (1979-1980, exact, id); everall-h-gerard-35-house (1981-1984, normalized)
- Farnsworth, David C. (431): farnsworth-david-42-house (1995-1996, exact); farnsworth-david-c-51-senate (2013-2026, exact)
- Finch, Robert Leslie (445): finch-robert-l-7-house (1925-1927, exact, id); finch-r-l-9-house (1929, normalized)
- Gibbings, Frank Thomas "Tom" (505): gibbings-f-t-28-senate (1967-1970, normalized); gibbings-f-t-30-house (1971-1972, normalized)
- Goetze, Ray A. (524): goetze-ray-a-26-house (1963-1965, exact); goetze-ray-a-26-house-sun-city (1963-1972, exact) [years overlap]
- Gonzales, Sally Ann (530): gonzales-sally-ann-43-house (1997-2000, exact); gonzales-sally-ann-trujillo-50-house (2011-2026, exact)
- Griffin, Gail (561): griffin-gail-43-house (1997-2000, exact); griffin-gail-50-senate (2011-2026, exact)
- Harrison, James A. (597): harrison-james-a-1-senate (1912, exact); harrison-j-a-11-senate (1933-1941, exact)
- Horne, Charles A. "Bert" (663): horne-charles-a-20-house (1951-1954, exact); horne-charles-r-27-house (1965-1966, exact)
- Jenks, Davidson "Dave" (718): jenks-davidson-26-house (1963-1964, exact); jenks-dave-27-house (1965-1966, exact)
- Landrum Taylor, Leah (823): landrum-leah-44-house (1999-2001, exact); landrum-taylor-leah-n-45-house (2002, normalized); taylor-leah-46-house (2003-2014, exact, id)
- Laybe, Suzanne "Sue" C. (832): laybe-suzanne-c-39-house (1989-1990, exact); laybe-sue-40-house (1991, exact)
- McCune Davis, Diane Deborah "Debbie" (934): mccune-debbie-34-house (1979-1989, exact); mccune-davis-debbie-39-house (1990-1994, exact); davis-debbie-46-house (2003-2016, exact)
- McGibbon, William "Bill" A. (943): mcgibbon-w-a-41-house (1993-1996, normalized); mcgibbon-bill-43-house (1997-2000, exact, id)
- McLaughlin, John William (953): mclaughlin-john-27-senate (1965-1966, exact); mclaughlin-john-w-30-senate (1971-1972, exact)
- Plummer, Mack Carter (1133): plummer-m-c-27-house (1965, normalized); plummer-m-c-27-house-phoenix (1965-1966, normalized) [years overlap]
- Rhodes, Billie “Bill” Clarenton (1170): rhodes-b-c-27-senate (1965, normalized); rhodes-b-c-27-senate-goody (1965, normalized) [years overlap]
- Rosenbaum, Edwynne Cutler "Polly" (1213): rosenbaum-edwynne-c-20-house (1951-1994, exact, id); rosenbaum-edwynne-o-20-house (1951-1952, normalized) [years overlap]
- Sawyer, Edgar "Ed" C. (1235): sawyer-ed-28-house (1967-1970, normalized); sawyer-ed-c-30-house (1971-1986, normalized)
- Skinner, Francis "Frank" Marion (1276): skinner-frank-s-7-house (1925, normalized); skinner-frank-12-house (1935-1937, exact, id)
- Stahl Hamilton, Stephanie (1711): hamilton-stephanie-stahl-55-house (2021-2026, exact); stahl-hamilton-stephanie-56-house (2023, exact) [years overlap]
- Sullivan, Leo (1347): sullivan-leo-27-house-etome (1965-1966, exact); sullivan-leo-27-house (1965, exact) [years overlap]
- Sutter, Frederick "Fred" Arthur (1351): sutter-fred-3-senate (1917, exact); sutter-fred-8-senate (1927-1931, exact)
- Ugenti, Michelle (1559): ugenti-michelle-50-house (2011-2015, exact); ugenti-rita-michelle-52-house (2016-2022, exact)
- Wheeler, Bruce (1457): wheeler-bruce-32-house (1976, exact); wheeler-bruce-50-house (2011-2016, exact)
- Wimberly, Harry (1490): wimberly-h-a-14-senate (1939, normalized); wimberly-harry-18-house (1947-1950, exact, id)

### Weak possible splits (11)

- Austin, Joseph Carl (55): austin-m-j-6-house (1923, normalized); austin-carl-22-house (1955-1962, normalized) [weak: a name compatible only by initials, more than 10 years apart]
- Carreon, Conrad James “Jimmy” (230): carreon-c-j-14-house (1939, normalized); carreon-c-j-15-house (1941, normalized); carreon-conrad-james-22-house (1955-1962, exact, id) [weak: a name compatible only by initials, more than 10 years apart]
- Combs, James Milton (277): combs-j-m-9-house (1929, normalized); combs-j-m-18-house (1947-1950, normalized) [weak: a name compatible only by initials, more than 10 years apart]
- Cureton, Thomas Henry (322): cureton-t-h-3-house (1917, normalized); cureton-t-h-10-house (1931, normalized) [weak: a name compatible only by initials, more than 10 years apart]
- Hendrix, Michael Laurin (628): hendrix-laurin-m-49-house (2009-2010, normalized); hendrix-laurin-56-house (2023-2026, normalized) [weak: a name compatible only by initials, more than 10 years apart]
- Keefe, Paul Conaty (765): keefe-p-c-5-house (1921, normalized); keefe-paul-c-12-senate (1935-1945, exact, id) [weak: a name compatible only by initials, more than 10 years apart]
- Martin, Jerome "Jerry" Patrick (905): martin-a-j-2-senate (1915, normalized); martin-jerome-p-16-house (1943, exact, id) [weak: a name compatible only by initials, more than 10 years apart]
- Murphy, Frank Gleason (1019): murphy-m-f-6-house (1923-1927, normalized); murphy-frank-g-23-senate (1957-1960, exact, id) [weak: a name compatible only by initials, more than 10 years apart]
- Riggs, Sr., Lyle Alton "Pat" (1191): riggs-l-alton-10-house (1931-1936, normalized); riggs-l-alton-25-house (1961-1962, normalized) [weak: a name compatible only by initials, more than 10 years apart]
- Whiting, Charles Bryant (1462): whiting-bryant-12-senate (1935-1936, normalized); whiting-bryant-21-senate (1953-1954, normalized) [weak: a name compatible only by initials, more than 10 years apart]
- Wiltbank, William Ellis "Pacer" (1488): wiltbank-w-e-3-house (1917, normalized); wiltbank-w-e-13-senate (1937, normalized) [weak: a name compatible only by initials, more than 10 years apart]

### Namesakes (90)

- Bailey, M. R. (67): bailey-m-r-15-house (1941, normalized, id); bailey-richard-e-28-house (1967-1968, normalized)
- Bailey, Richard "Rick" Everett (68): bailey-m-r-15-house (1941, normalized); bailey-richard-e-28-house (1967-1968, exact, id)
- Baker, Barton “Bart” O. (70): baker-b-f-2-house (1915, normalized); baker-bart-34-house (1979-1990, exact, id)
- Brown, Jack Albert (172): brown-jack-a-26-house (1963-1974, exact); brown-m-j-26-house (1963-1966, normalized); brown-m-j-26-house-pot (1963, normalized); brown-m-j-27-house (1965, normalized); brown-m-j-27-house-ot (1965, normalized); brown-m-j-27-house-peo (1965, normalized); brown-jack-a-38-house (1987-2010, exact)
- Brown, John Frederick "Fred" (173): brown-j-f-1-senate (1912, normalized); brown-m-j-26-house (1963-1966, normalized); brown-m-j-26-house-pot (1963, normalized); brown-m-j-27-house (1965, normalized); brown-m-j-27-house-ot (1965, normalized); brown-m-j-27-house-peo (1965, normalized)
- Brown, Moscoe J. "Buck" (175): brown-j-f-1-senate (1912, normalized); brown-m-j-26-house (1963-1966, normalized); brown-m-j-26-house-pot (1963, normalized); brown-m-j-27-house (1965, normalized); brown-m-j-27-house-ot (1965, normalized); brown-m-j-27-house-peo (1965, normalized)
- Burns, Jennifer (191): burns-w-j-6-house (1923, normalized); burns-jennifer-46-house (2003-2008, exact, id)
- Campbell, David H. (216): campbell-hugh-e-2-senate (1915-1923, normalized); campbell-david-h-22-house (1955-1960, exact, id)
- Campbell, Jr., Cloves C. (215): campbell-cloves-c-26-house (1963-1972, exact); campbell-cloves-48-house (2007-2010, exact, id)
- Campbell, Sr., Cloves C. (214): campbell-cloves-c-26-house (1963-1972, exact, id); campbell-cloves-48-house (2007-2010, exact)
- Carr, Jr., William “Bill” Bradford (229): carr-w-b-8-house (1927, normalized); carr-william-b-22-house (1955-1956, exact, id)
- Carr, Sr., William Bradford (228): carr-w-b-8-house (1927, normalized, id); carr-william-b-22-house (1955-1956, exact)
- Cook, Earle Wayne (282): cook-earle-w-18-senate (1947-1966, exact, id); cook-w-l-19-house (1949-1970, normalized)
- Cook, W L (284): cook-william-l-2-house (1915-1917, normalized); cook-earle-w-18-senate (1947-1966, normalized); cook-w-l-19-house (1949-1970, normalized, id)
- Cook, William Lowry (285): cook-william-l-2-house (1915-1917, exact, id); cook-w-l-19-house (1949-1970, normalized)
- Davis, M.D., Charles Howard (337): davis-h-a-1-senate (1912-1925, normalized); davis-c-howard-3-house (1917, normalized, id)
- Davis, Vernon Glenn (341): davis-vernon-g-11-house (1933-1937, exact, id); davis-glenn-35-house (1981-1984, normalized)
- Dougherty, John "Jack" Edson (361): dougherty-john-p-11-senate (1933, normalized); dougherty-john-e-40-senate (1991-1992, exact, id)
- Ellsworth, Edmund "Ed" William (401): ellsworth-ed-19-house (1949-1958, normalized, id); ellsworth-delos-27-house (1965-1973, normalized)
- Farrell, Richard J. (437): farrell-richard-2-house (1915, exact, id); farrell-j-a-5-house (1921, normalized)
- Gardner, M. Gladys (496): gardner-gladys-27-house (1965-1974, normalized, id); gardner-gladys-27-house-ptescote (1965, normalized); gardner-michael-42-house (1995-2000, normalized)
- Gardner, Wayne L. (499): gardner-c-w-12-house (1935-1936, normalized); gardner-wayne-l-44-house (1999, exact, id)
- Haldiman, Jr., Joseph "Joe" Charles (576): haldiman-joe-c-10-senate (1931-1941, exact); haldiman-joe-22-senate (1955-1962, exact)
- Haldiman, Sr., Joseph "Joe" Charles (575): haldiman-joe-c-10-senate (1931-1941, exact); haldiman-joe-22-senate (1955-1962, exact)
- Hays, Jack Devine Harrington (614): hays-jack-21-house (1953, exact, id); hays-john-u-32-house (1976-1990, normalized)
- Hays, John Upton (615): hays-jack-21-house (1953, normalized); hays-john-u-32-house (1976-1990, exact, id)
- Hershberger, III, Joseph Peter (639): hershberger-pete-31-house (1973-1984, normalized, id); hershberger-j-peter-45-house (2001-2008, normalized)
- Hershberger, IV, J. Peter "Pete" (638): hershberger-pete-31-house (1973-1984, exact); hershberger-j-peter-45-house (2001-2008, normalized, id)
- Hughes, John T. (684): hughes-john-t-1-senate (1912, exact, id); hughes-t-a-3-house (1917-1919, normalized)
- Jackson, Jr., Jack C. (706): jackson-jack-c-37-house (1985-2003, exact); jackson-jack-c-46-house (2003-2013, exact, id)
- Jackson, Sr., Jack C. (707): jackson-jack-c-37-house (1985-2003, exact, id); jackson-jack-c-46-house (2003-2013, exact)
- Jennings, Lorenzo “Renz” Lewis (723): jennings-renz-l-10-house (1931, exact, id); jennings-renz-d-29-house (1969-1982, normalized)
- Johnson, Charles “Charlie” Adkins (729): johnson-a-w-10-house (1931, normalized); johnson-e-c-20-house (1951-1954, normalized); johnson-charles-a-26-house (1963-1970, exact, id)
- Johnson, Christopher "Chris" T. (730): johnson-e-c-20-house (1951-1954, normalized); johnson-chris-t-27-house (1965-1970, exact, id)
- Johnson, George Albert (733): johnson-a-w-10-house (1931, normalized); johnson-george-a-11-house (1933-1936, exact, id)
- Johnson, J. Richard "Dick" (735): johnson-e-c-20-house (1951-1954, normalized); johnson-j-r-23-house (1957-1958, normalized, id)
- Johnson, Radcliffe Conner (731): johnson-conner-10-house (1931-1933, normalized, id); johnson-j-r-23-house (1957-1958, normalized)
- Jones, Russell "Russ" Lloyd (746): jones-r-t-10-senate (1931-1937, normalized); jones-russell-l-47-house (2005-2012, exact, id)
- Jones, Terral “Terry” Lee (747): jones-r-t-10-senate (1931-1937, normalized); jones-terry-29-senate (1969-1970, exact, id)
- Jones, Thornton (739): jones-r-t-10-senate (1931-1937, normalized); jones-thornton-18-house (1947, exact, id)
- Kimball, Richard Frederick (787): kimball-f-e-a-4-house (1919-1929, normalized); kimball-richard-34-senate (1979-1982, exact, id)
- Kimball, William F. (789): kimball-f-e-a-4-house (1919-1929, normalized); kimball-william-15-senate (1941-1954, exact, id)
- Lewis, Herbert Jacob "Duffy" (842): lewis-j-tom-1-house (1912-1931, normalized); lewis-h-j-15-house (1941-1958, normalized, id)
- Lewis, James Thomas (843): lewis-j-tom-1-house (1912-1931, normalized, id); lewis-h-j-15-house (1941-1958, normalized)
- Lewis, Jerry (1583): lewis-j-tom-1-house (1912-1931, normalized); lewis-h-j-15-house (1941-1958, normalized); lewis-jerry-50-senate (2011-2012, exact, id)
- Lewis, John Thomas (844): lewis-j-tom-1-house (1912-1931, normalized); lewis-h-j-15-house (1941-1958, normalized)
- Lewis, Jr., Orme (846): lewis-orme-9-house (1929, exact); lewis-orme-28-senate (1967-1969, exact)
- Lewis, Sr., Orme (845): lewis-orme-9-house (1929, exact); lewis-orme-28-senate (1967-1969, exact)
- Martin, Raymond Roy (907): martin-roy-15-house (1941, normalized, id); martin-ray-16-house (1943-1966, normalized)
- Moore, Louise Amanda (1002): moore-a-a-1-house (1912, normalized); moore-louise-a-15-house (1941, exact, id)
- Morgan, Albert "Al" Jay (1006): morgan-al-j-7-house (1925-1929, normalized, id); morgan-j-m-7-house (1925-1927, normalized)
- Nelson, Gustaf "Gus" William (1030): nelson-g-w-8-senate (1927-1936, normalized); nelson-w-l-8-house (1927-1936, normalized)
- Nelson, William Louis (1032): nelson-g-w-8-senate (1927-1936, normalized); nelson-w-l-8-house (1927-1936, normalized)
- Palmer, Leroy "Roy" Arthur (1076): palmer-w-r-11-house (1933-1948, normalized); palmer-roy-30-senate (1971-1972, exact, id)
- Phillips, James Boyd (1120): phillips-j-j-10-house (1931-1933, normalized); phillips-james-b-21-house (1953-1956, exact, id); phillips-jim-32-house (1976-1978, normalized)
- Phillips, Jim (1121): phillips-j-c-4-house (1919-1923, normalized); phillips-j-j-10-house (1931-1933, normalized); phillips-james-b-21-house (1953-1956, normalized); phillips-jim-32-house (1976-1978, exact, id)
- Phillips, John Clayton (1122): phillips-j-c-4-house (1919-1923, normalized); phillips-j-j-10-house (1931-1933, normalized)
- Pomeroy, Franklin "Frank" Thomas (1135): pomeroy-f-t-7-house (1925-1937, exact, id); pomeroy-j-f-9-house (1929, normalized)
- Pomeroy, Joseph Franklin (1136): pomeroy-f-t-7-house (1925-1937, normalized); pomeroy-j-f-9-house (1929, normalized, id)
- Pratt, Franklin "Frank" MacArthur (1142): pratt-m-g-11-house (1933-1936, normalized); pratt-franklin-m-49-house (2009-2021, exact, id)
- Rogers, Chester Earl (1208): rogers-c-earl-6-house (1923, normalized); rogers-s-c-8-house (1927, normalized)
- Rogers, Spencer Chase (1210): rogers-c-earl-6-house (1923, normalized); rogers-s-c-8-house (1927, normalized)
- Scott, James (1248): scott-james-5-senate (1921, exact); scott-james-boyce-18-house (1947-1948, normalized)
- Scott, James Boyce (1247): scott-james-5-senate (1921, exact); scott-james-boyce-18-house (1947-1948, exact)
- Smith, Claude (1281): smith-claude-7-senate (1925, exact, id); smith-c-b-22-senate (1955-1966, normalized)
- Smith, Frederick "Fred" Stephen (1284): smith-frederick-s-22-house (1955-1970, exact, id); smith-steve-50-senate (2011-2018, normalized)
- Smith, Harold Watson (1285): smith-a-h-9-house (1929-1931, normalized); smith-j-h-10-senate (1931-1943, normalized); smith-harold-w-27-house (1965-1966, exact, id)
- Smith, James "Jim" Martin (1286): smith-j-m-6-house (1923-1925, normalized); smith-j-h-10-senate (1931-1943, normalized); smith-jim-21-senate (1953-1960, exact, id)
- Smith, Jr., John Calvin (1287): smith-john-c-20-house (1951-1958, exact, id); smith-c-b-22-senate (1955-1966, normalized)
- Smith, Marvin E. (1290): smith-j-m-6-house (1923-1925, normalized); smith-marvin-e-14-house (1939-1948, exact, id)
- Smith, Thomas "Tom" Cleary (1291): smith-c-b-22-senate (1955-1966, normalized); smith-tom-40-house (1991-2002, exact, id)
- Stump, Christopher Robert “Bob” (1341): stump-bob-24-house (1959-1976, exact); stump-bob-46-house (2003-2008, exact)
- Stump, Robert “Bob” Lee (1343): stump-bob-24-house (1959-1976, exact); stump-bob-46-house (2003-2008, exact)
- Sullivan, Harry James (1345): sullivan-j-w-3-house (1917, normalized); sullivan-harry-j-12-house (1935-1937, exact, id)
- Sullivan, Jerry W. (1346): sullivan-j-w-3-house (1917, normalized); sullivan-w-j-4-house (1919, normalized)
- Sullivan, William "Bill" Aloysius (1348): sullivan-j-w-3-house (1917, normalized); sullivan-william-a-19-senate (1949-1966, exact, id)
- Thompson, Charles Thomas (1364): thompson-t-p-4-senate (1919, normalized); thompson-c-t-12-house (1935-1941, normalized, id)
- Thompson, Thomas Phegley (1367): thompson-t-p-4-senate (1919, normalized, id); thompson-c-t-12-house (1935-1941, normalized)
- Vyne, Ray Nicholas (1418): vyne-nicholas-a-4-house (1919, normalized); vyne-ray-22-senate (1955-1956, exact, id)
- Wilkinson, Bert T. (1470): wilkinson-h-b-3-senate (1917-1921, normalized); wilkinson-b-t-20-house (1951-1952, normalized)
- Wilkinson, Henry Bannister (1471): wilkinson-h-b-3-senate (1917-1921, normalized); wilkinson-b-t-20-house (1951-1952, normalized)
- Williams, Lawrence Samuel (1474): williams-s-o-8-house (1927-1937, normalized); williams-l-s-11-house (1933-1937, normalized, id)
- Williams, Robert "Bob" Willoughby (1475): williams-w-j-11-house (1933, normalized); williams-robert-w-39-house (1989-1992, exact, id)
- Williams, Samuel Orvil (1477): williams-s-o-8-house (1927-1937, normalized, id); williams-l-s-11-house (1933-1937, normalized)
- Willis, Julliette (1481): willis-j-h-1-senate (1912, normalized); willis-julliette-c-20-house (1951-1958, normalized, id)
- Wilson, Robert "Bob" Eugene (1486): wilson-l-b-13-house (1937-1939, normalized); wilson-robert-e-20-house (1951-1958, exact, id)
- Wood, Homer R. (1498): wood-h-r-1-senate (1912, normalized); wood-r-k-13-house (1937-1939, normalized)
- Wood, Reuben Kinsley (1500): wood-h-r-1-senate (1912, normalized); wood-r-k-13-house (1937-1939, normalized)
- Young, J. Warren (1512): young-j-warren-4-senate (1919, normalized, id); young-jim-26-house (1963-1966, normalized)
- Young, James "Jim" Francis Edward (1513): young-j-warren-4-senate (1919, normalized); young-jim-26-house (1963-1966, exact, id)

