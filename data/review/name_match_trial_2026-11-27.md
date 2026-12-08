# The session-scoped name matcher: a trial, 2026-11-27

Written by `scripts/review/name_match_trial.py`: `azlex_tools.people.name_match` (each roster entry against the legislators whose State Library page lists that legislature and chamber) set beside the list matcher the build uses (`azlex_tools.people.azlibrary.match`, the names report of 2026-11-25), on `bench_mc.sqlite` (read only). No data changed. The pages are the 1,717 saved 2026-11-25; the list is data/azlibrary/legislators_list_2026-11-25.tsv.

Thresholds: near 0.82, margin 0.12, elimination 0.55; OCR confusions cost 0.3.

## Counts

- roster entries (legislature, chamber, printed name): 5011; with no candidate (no page lists that legislature and chamber): 0
- matched by level: exact 3987, normalized 932, married 2, mrs 7, near 61, elimination 1, exact, outside service 6, normalized, outside service 1, unmatched 14
- persons the list matcher ties one to one: 1558
  - the session matcher agrees: 1553 (99.7%)
  - ties none of the person's entries: 0
  - ties another id: 2
  - ties the person's entries to two or more ids: 3
- persons matching no list name: 92
  - the session matcher ties: 82; to an id the names report proposes: 58; where the report proposes none: 21; to another than the report proposes: 3
  - left unmatched: 10
- possible splits: 40; it would join (every person to the list name's id): 39

## Disagreements with the one-to-one persons

| person | spellings | list matcher | session matcher | levels |
|---|---|---|---|---|
| hershberger-pete-31-house (1973-1984) | Hershberger, Pete; Pete Hershberger | Hershberger, IV, J. Peter "Pete" (638) | Hershberger, III, Joseph Peter (639) | normalized |
| hershberger-j-peter-45-house (2001-2008) | Hershberger, J. Peter | Hershberger, III, Joseph Peter (639) | Hershberger, IV, J. Peter "Pete" (638) | normalized |
| francis-m-j-8-house (1927-1933) | *M. J. Francis; M. J. Francis; Mary Francis (Mrs.); Mrs. Mary Francis | Francis, Mary F. (470) | two ids: Francis, Mary F. (470), Francois/Francis, Jr., Maurice “Maury” Jerome (471) | |
| nelson-w-l-8-house (1927-1936) | Aaron Nelson; Aaron W. Nelson; W. L. Nelson | Nelson, Aaron William (1029) | two ids: Nelson, Aaron William (1029), Nelson, William Louis (1032) | |
| hungerford-bob-30-house (1971-1988) | Bob Hungerford; Hungerford, Bob; Hungerford, Robert L., Sr | Hungerford, Sr., Robert Leon (689) | two ids: Hungerford, Sr., Robert Leon (689), Hungerford, Jr., Robert "Bob" Leon (690) | |

## One-to-one persons it leaves unmatched


## The unmatched persons it ties

| person | spellings | session matcher | level | the names report's proposal |
|---|---|---|---|---|
| cunniiff-m-g-1-senate (1912-1912) | M. G. Cunniiff | Cunniff, Michael James Glen (320) | near | near list name: Cunniff, Michael James Glen (320) (agrees) |
| roberts-c-w-1-senate (1912-1912) | C. W. Roberts | Roberts, Charles Marion (1201) | near | near list name: Rogers, Chester Earl (1208), Rogers, Spencer Chase (1210), Rogers, Wendy (1701) (differs) |
| berry-rachael-2-house (1915-1915) | Rachael Berry | Berry, Rachel Emma (112) | near | near list name: Berry, Rachel Emma (112) (agrees) |
| newberry-john-e-2-house (1915-1915) | John E. Newberry | Newbury, John Eckford (1033) | near | near list name: Dewberry, Jr., James “Jim” H. (354), Newbury, John Eckford (1033) (agrees) |
| munds-francis-w-2-senate (1915-1915) | Francis W. Munds | Munds, Frances Willard (1018) | near | near list name: Munds, Frances Willard (1018) (agrees) |
| waters-charles-t-4-house (1919-1919) | Chas. T. Waters | Waters, Charles Richard (1432) | near | near list name: Waters, Charles Richard (1432) (agrees) |
| westover-j-h-4-house (1919-1919) | Mrs. J. H. Westover | Westover, Anna Rebecca (1454) | mrs | wife: Westover, Anna Rebecca (1454), Westover, John Lycurgus (1455) (agrees) |
| moore-robert-il-6-senate (1923-1923) | Robert IL. Moore | Moore, Robert E. Lee (1003) | exact | near list name: Moore, Robert E. Lee (1003) (agrees) |
| hayhurst-pat-6-senate (1923-1923) | Pat Hayhurst | Hayhurst, Harold “Hal” La Mar (612) | exact | no candidate: - (no proposal) |
| mecbrayer-w-d-7-house (1925-1925) | W. D. MecBrayer | McBrayer, William David (919) | near | near list name: McBrayer, William David (919) (agrees) |
| moore-robert-l-7-senate (1925-1939) | Robert L. Moore | Moore, Robert E. Lee (1003) | exact | near list name: Moore, Robert E. Lee (1003) (agrees) |
| embach-harry-b-7-house (1925-1925) | Harry B. Embach | Embach, Harold Bertram (406) | exact | no candidate: - (no proposal) |
| ivy-vernetie-o-8-house (1927-1927) | Vernetie O. Ivy | Ivy, Vernettie Oscar (704) | near | near list name: Ivy, Vernettie Oscar (704) (agrees) |
| studley-charles-f-8-house (1927-1927) | Chas. F. Studley, Jr | Studley, Jr., Charles Henry (1340) | near | near list name: Studley, Jr., Charles Henry (1340) (agrees) |
| donnelly-thomas-j-8-senate (1927-1927) | Thomas J. Donnelly | Donnelly, Thomas William (360) | near | near list name: Donnelly, Thomas William (360) (agrees) |
| mcquillan-c-g-8-house (1927-1927) | C. G. McQuillan | McQuillan, Charles John (959) | near | no candidate: - (no proposal) |
| christy-william-d-9-house (1929-1929) | William D. Christy | Christy, William G. (260) | near | near list name: Christy, William G. (260) (agrees) |
| kelly-roy-f-9-house (1929-1929) | Roy F. Kelly | Kelley, Roy Flewen (769) | near | near list name: Kelley, Roy Flewen (769) (agrees) |
| martensen-merton-9-senate (1929-1929) | Merton Martensen | Martenson, Merton (901) | near | near list name: Martenson, Merton (901) (agrees) |
| benham-w-l-9-house (1929-1929) | W. L. Benham | Benham, Frost "Frosty" Leland (104) | elimination | no candidate: - (no proposal) |
| henderson-w-g-9-house (1929-1929) | W. G. Henderson | Henderson, William Clark (627) | normalized | near list name: Herndon, Charles Wilson (633) (differs) |
| whiting-e-j-9-senate (1929-1929) | E. J. Whiting | Whiting, Edwin Isaacson (1463) | near | no candidate: - (no proposal) |
| adam-d-a-10-house (1931-1931) | D. A. Adam | Adams, David Anderson (10) | near | near list name: Adams, David Anderson (10), Adams, Kirk David (12) (agrees) |
| bevan-j-e-10-house (1931-1933) | Mrs. J. E. Bevan | Bevan, Jessie Gray (116) | mrs | wife: Bevan, Jessie Gray (116) (agrees) |
| suber-kenneth-k-10-house (1931-1931) | Kenneth K. Suber | Surber, Kenneth Keith (1349) | near | near list name: Surber, Kenneth Keith (1349) (agrees) |
| kelley-w-b-10-senate (1931-1931) | W. B. Kelley | Kelly, William Beatty (770) | near | near list name: Kelly, William Beatty (770) (agrees) |
| caveness-h-c-10-house (1931-1931) | Mrs. H. C. Caveness | Cavness, Ann Blanche E. (242) | mrs | no candidate: - (no proposal) |
| witt-ow-t-10-house (1931-1931) | OW. T. Witt | Witt, William Thomas (1495) | normalized | no candidate: - (no proposal) |
| udall-jesse-j-11-house (1933-1933) | Jesse J. Udall | Udall, Jesse Addison (1389) | near | near list name: Udall, Jesse Addison (1389) (agrees) |
| combs-j-w-11-house (1933-1933) | J. W. Combs | Combs, James Milton (277) | near | no candidate: - (no proposal) |
| haldiman-pres-12-senate (1935-1935) | Joe C. Haldiman, Pres | Haldiman, Sr., Joseph "Joe" Charles (575) | exact | parser misread: Haldiman, Sr., Joseph "Joe" Charles (575), Haldiman, Jr., Joseph "Joe" Charles (576) (agrees) |
| porter-dbridgie-m-12-house (1936-1937) | DBridgie M. Porter; DBridgie M. Porter (Mrs.) | Porter, Bridget “Bridgie” Maher (1138) | near | wife: Porter, Bridget “Bridgie” Maher (1138), Porter, William Sanford (1139) (agrees) |
| shelton-feli-c-12-house (1936-1936) | FEli C. Shelton | Shelton, Jr., Eli C. (1263) | near | no candidate: - (no proposal) |
| struckmeyer-fritzi-13-house (1937-1937) | Fritzi Struckmeyer | Struckmeyer, Esther Louise (1338) | exact | no candidate: - (no proposal) |
| penmy-d-m-16-house (1943-1943) | D. M. Penmy | Penny, Sr., Dorrance Markham (1104) | near | near list name: Penny, Sr., Dorrance Markham (1104) (agrees) |
| a-c-stanton-16-senate (1943-1943) | A, C, Stanton | Stanton, Alfred Clarence (1309) | normalized | parser misread: Stanton, Alfred Clarence (1309) (agrees) |
| autremont-h-h-d-16-senate (1943-1943) | H. H. d’ Autremont | d'Autremont, Hubert Hart (333) | near | near list name: d'Autremont, Hubert Hart (333) (agrees) |
| farmer-hugh-b-18-senate (1948-1948) | Hugh B. Farmer | Farmer, Hugo Benjamin (430) | near | near list name: Farmer, Hugo Benjamin (430) (agrees) |
| rosenbaum-w-g-19-house (1949-1950) | Mrs. W. G. Rosenbaum | Rosenbaum, Edwynne Cutler "Polly" (1213) | mrs | wife: Rosenbaum, Edwynne Cutler "Polly" (1213), Rosenbaum, William George (1214) (agrees) |
| kuteh-lee-20-house (1952-1952) | Lee Kuteh | Kutch, William Lee (819) | near | near list name: Kutch, William Lee (819) (agrees) |
| haber-clara-s-21-house (1953-1953) | Clara S. Haber] | Haberl, Clara S. (573) | near | near list name: Haberl, Clara S. (573) (agrees) |
| allen-rlijah-21-house (1953-1953) | *Rlijah Allen | Allen, Elijah (25) | near | no candidate: - (no proposal) |
| augusta-t-larson-22-house (1955-1955) | Augusta, T. Larson | Larson, Augusta Treat (828) | exact | parser misread: Larson, Augusta Treat (828) (agrees) |
| larsen-augusta-t-22-house (1955-1955) | Augusta T. Larsen | Larson, Augusta Treat (828) | near | near list name: Larson, Augusta Treat (828) (agrees) |
| lentz-malcom-l-22-house (1955-1955) | Malcom L. Lentz | Lentz, Malcolm Louis (839) | near | near list name: Lentz, Malcolm Louis (839) (agrees) |
| thode-e-b-22-house (1955-1956) | Mrs. E. B. Thode | Thode, Edna Blodwen "Blodie" (1361) | mrs | wife: Thode, Edna Blodwen "Blodie" (1361) (agrees) |
| simms-marshall-il-22-senate (1955-1955) | Marshall IL. Simms | Simms, Marshall Lee (1270) | exact | near list name: Simms, Marshall Lee (1270) (agrees) |
| bailey-weldon-22-house (1955-1955) | Mrs. Weldon Bailey | Bailey, Clara Josephine (66) | exact | near list name: Barkley, Wilbur Benton (81) (differs) |
| humt-ruth-i-22-house (1956-1956) | Ruth I. Humt | Hunt, Ruth Irene (694) | near | near list name: Hunt, Ruth Irene (694) (agrees) |
| simmer-clay-22-senate (1956-1956) | Clay Simmer | Simer, Clay Burdette (1269) | near | near list name: Simer, Clay Burdette (1269) (agrees) |
| carsen-william-m-23-house (1957-1957) | William M. Carsen | Carson, William M. (237) | near | near list name: Carson, William M. (237) (agrees) |
| earl-marie-s-23-house (1957-1960) | Marie S. Earl; Marie S. Earl (Mrs.) | Earl, Marie L. Skousen (384) | exact | near list name: Earl, Marie L. Skousen (384) (agrees) |
| hathaway-robert-h-23-house (1957-1958) | Robert H. Hathaway | Hathaway, Robert Richard (603) | near | near list name: Hathaway, Robert Richard (603) (agrees) |
| retzloff-lillhan-23-house (1957-1957) | Lillhan Retzloff | Retzloff, Lillian E. (1169) | near | near list name: Retzloff, Lillian E. (1169) (agrees) |
| seaburg-eaner-t-23-house (1957-1957) | Eaner T. Seaburg | Seaberg, Eaner T. (1250) | near | near list name: Seaberg, Eaner T. (1250) (agrees) |
| hutchinson-etta-mae-25-house (1961-1961) | Etta Mae Hutchinson | Hutcheson, Etta Mae (697) | near | near list name: Hutcheson, Etta Mae (697) (agrees) |
| ccccrinrceereeercereceeeceeeeenees-arnold-elias-25-house (1961-1961) | Arnold Elias (D) ccccrinrceereeercereceeeceeeeenees | Elias, Arnold (393) | exact | not a name: - (no proposal) |
| franz-al-26-house (1963-1963) | Al Franz | Frantz, Jr., Albert Edward (476) | near | near list name: Frantz, Jr., Albert Edward (476) (agrees) |
| haugh-joon-h-26-house (1963-1963) | Joon H. Haugh | Haugh, John Harms (606) | near | near list name: Haugh, John Harms (606) (agrees) |
| hoey-jim-26-house (1964-1964) | Jim HOEY | Holley, James “Jim” Franklin (655) | near | near list name: Holley, James “Jim” Franklin (655) (agrees) |
| beham-thomas-g-27-house (1965-1966) | Thomas G. Beham | Beaham, II, Thomas Graham (98) | near | near list name: Beaham, II, Thomas Graham (98) (agrees) |
| thode-e-b-27-senate (1965-1966) | Mrs. E. B. Thode | Thode, Edna Blodwen "Blodie" (1361) | mrs | wife: Thode, Edna Blodwen "Blodie" (1361) (agrees) |
| simms-dm-l-27-senate (1965-1965) | DM. L. Simms | Simms, Marshall Lee (1270) | normalized | no candidate: - (no proposal) |
| roeder-jehn-d-28-house (1967-1967) | Jehn D. Roeder | Roeder, John David (1206) | near | near list name: Roeder, John David (1206) (agrees) |
| alexander-c-ntt-28-house (1967-1967) | C-ntt Alexander | Alexander, John Scott (22) | near | no candidate: - (no proposal) |
| alexander-rott-28-house (1967-1967) | “rott Alexander | Alexander, John Scott (22) | near | no candidate: - (no proposal) |
| c-sawyer-30-house (1972-1972) | Ed C, Sawyer | Sawyer, Edgar "Ed" C. (1235) | normalized | no candidate: - (no proposal) |
| ulm-john-scott-31-senate (1973-1974) | John (C.) Scott Ulm | Ulm, John C. Scott (1392) | exact | near list name: Ulm, John C. Scott (1392) (agrees) |
| macy-e-h-lew-35-house (1981-1982) | Macy, E. H. Lew | Macy, Elizabeth "Betty" Lew (882) | normalized | no candidate: - (no proposal) |
| denney-bob-36-house (1984-1984) | Denney, Bob | Denny, Robert "Bob" Marion (348) | near | near list name: Denny, Robert "Bob" Marion (348) (agrees) |
| hill-jeffery-j-36-senate (1984-1984) | Hill, Jeffery J | Hill, Jeffrey John (646) | near | near list name: Hill, Jeffrey John (646), Hull, Jane Dee (686) (agrees) |
| stephens-allen-j-37-senate (1985-1985) | Stephens, Allen J | Stephens, Alan J. (1319) | near | no candidate: - (no proposal) |
| palmer-micheal-d-39-house (1990-1990) | Palmer, Micheal D | Palmer, Michael "Mike" D. (1077) | near | near list name: Palmer, Michael "Mike" D. (1077), Plummer, Mack Carter (1133) (agrees) |
| graham-lisa-40-house (1991-1994) | Graham, Lisa | Keegan, Lisa Graham (546) | married | no candidate: - (no proposal) |
| peterson-david-42-senate (1995-1995) | Peterson, David | Petersen, David A. (1112) | near | near list name: Patterson, Daniel Ryan (1084), Patterson, Sr., Don Robert (1085), Petersen, David A. (1112) (agrees) |
| connor-pat-43-senate (1997-1997) | Connor, Pat | Conner, Earl Patrick "Pat" (279) | near | near list name: Conner, Earl Patrick "Pat" (279) (agrees) |
| gleason-mike-43-house (1997-2001) | Gleason, Mike | Gleason, Lowell S. (519) | exact | no candidate: - (no proposal) |
| lujan-davis-47-house (2005-2005) | Lujan, Davis | Lujan, David M. (870) | near | near list name: Lujan, David M. (870) (agrees) |
| paton-jonathan-47-house (2005-2009) | Paton, Jonathan | Paton, Jonathon L. (1083) | near | near list name: Paton, Jonathon L. (1083) (agrees) |
| waters-rac-j-49-house (2010-2010) | Waters, Rac J | Waters, Rae (1433) | near | no candidate: - (no proposal) |
| reagan-michelle-51-senate (2013-2013) | Michelle Reagan | Reagan, Michele (1162) | near | near list name: Reagan, Michele (1162) (agrees) |
| peten-gerae-53-house (2017-2019) | Gerae Peten | Peten, Geraldine (1677) | exact | near list name: Peten, Geraldine (1677) (agrees) |

## The unmatched persons it leaves unmatched

- rosok-lt-a-18-house (1948-1948): LT A ROSOK; no match; the report: no candidate
- riehards-co-j-morris-25-senate (1961-1961): Co J. Morris Riehards; no match; the report: no candidate
- burson-bhrier-t-26-house (1963-1963): Bhrier T. Burson; no match; the report: no candidate
- rhodes-appointed-to-replace-b-c-27-senate (1965-1965): Appointed to replace B. C. Rhodes; not a name; the report: not a name
- nhi-majority-tl-sein-45-house (2001-2001): Majority TL SEIN NHI 07.8; not a name; the report: not a name
- pockets-45-house (2001-2001): Pockets, = 0; no match; the report: not a name
- lucking-charles-56-house (2024-2024): LUCKING, Charles; no match; the report: no candidate
- nardozzi-deborah-56-house (2024-2024): NARDOZZI, Deborah; no match; the report: no candidate
- smith-austin-56-house (2023-2024): Austin Smith; SMITH, Austin; no match; the report: no candidate
- reim-cody-57-house (2026-2026): Cody Reim; no match; the report: no candidate

## Possible splits

- Adams White, Ruth N. (14): joined: adams-ruth-21-house (1953-1953) -> Adams White, Ruth N. (14); white-ruth-21-house (1953-1958) -> Adams White, Ruth N. (14); adams-ruth-27-house (1965-1972) -> Adams White, Ruth N. (14)
- Bourdon, William Ralph (142): joined: bourdon-william-13-house (1937-1939) -> Bourdon, William Ralph (142); bourdon-william-r-22-senate (1955-1958) -> Bourdon, William Ralph (142)
- Brooke, Hilliard Thornton (166): joined: brooke-hilliard-t-7-house (1925-1927) -> Brooke, Hilliard Thornton (166); brooke-hilliard-t-24-senate (1959-1964) -> Brooke, Hilliard Thornton (166)
- Brown, Keith Spalding (174): joined: brown-keith-s-22-house (1955-1956) -> Brown, Keith Spalding (174); brown-keith-s-22-house-tucson (1955-1955) -> Brown, Keith Spalding (174); brown-keith-23-house (1957-1958) -> Brown, Keith Spalding (174)
- Bundgaard, Scott (181): joined: bundgaard-scott-42-house (1995-2002) -> Bundgaard, Scott (181); bundgaard-scott-50-senate (2011-2011) -> Bundgaard, Scott (181)
- Burges, Judy M. (183): joined: burges-judy-m-47-house (2005-2022) -> Burges, Judy M. (183); burges-judy-50-senate (2012-2012) -> Burges, Judy M. (183)
- Carlson West, Donna Jean (224): joined: carlson-donna-j-32-house (1976-1980) -> Carlson West, Donna Jean (224); west-donna-35-house (1981-1982) -> Carlson West, Donna Jean (224)
- Corbett, Hiram "Hi" Stevens (292): joined: corbett-deceased-h-s-21-senate (1953-1953) -> Corbett, Hiram "Hi" Stevens (292); corbett-h-s-21-senate (1954-1964) -> Corbett, Hiram "Hi" Stevens (292)
- Craig, William Eugene (305): joined: craig-w-e-18-house (1947-1952) -> Craig, William Eugene (305); craig-bill-19-house (1949-1949) -> Craig, William Eugene (305)
- Curry, Jr., Michael Edward (325): joined: curry-m-e-12-house (1935-1935) -> Curry, Jr., Michael Edward (325); curry-m-e-12-house-tempe (1936-1941) -> Curry, Jr., Michael Edward (325)
- DeLong, William “Bill” J. (347): joined: delong-william-j-35-house (1981-1985) -> DeLong, William “Bill” J. (347); long-william-j-35-house (1982-1990) -> DeLong, William “Bill” J. (347)
- Devine, John Centennial (353): joined: devine-john-c-3-senate (1917-1917) -> Devine, John Centennial (353); devine-john-4-senate (1919-1919) -> Devine, John Centennial (353)
- Eliot, Geraldine "Gerry" F. (394): joined: eliot-geraldine-f-23-house (1957-1958) -> Eliot, Geraldine "Gerry" F. (394); eliot-gerry-24-house (1959-1964) -> Eliot, Geraldine "Gerry" F. (394)
- Everall, Jr., Homer Gerard “Jerry” (418): joined: everall-jerry-34-house (1979-1980) -> Everall, Jr., Homer Gerard “Jerry” (418); everall-h-gerard-35-house (1981-1984) -> Everall, Jr., Homer Gerard “Jerry” (418)
- Farnsworth, David C. (431): joined: farnsworth-david-42-house (1995-1996) -> Farnsworth, David C. (431); farnsworth-david-c-51-senate (2013-2026) -> Farnsworth, David C. (431)
- Finch, Robert Leslie (445): joined: finch-robert-l-7-house (1925-1927) -> Finch, Robert Leslie (445); finch-r-l-9-house (1929-1929) -> Finch, Robert Leslie (445)
- Gibbings, Frank Thomas "Tom" (505): joined: gibbings-f-t-28-senate (1967-1970) -> Gibbings, Frank Thomas "Tom" (505); gibbings-f-t-30-house (1971-1972) -> Gibbings, Frank Thomas "Tom" (505)
- Goetze, Ray A. (524): joined: goetze-ray-a-26-house-sun-city (1963-1972) -> Goetze, Ray A. (524); goetze-ray-a-26-house (1963-1965) -> Goetze, Ray A. (524)
- Gonzales, Sally Ann (530): joined: gonzales-sally-ann-43-house (1997-2000) -> Gonzales, Sally Ann (530); gonzales-sally-ann-trujillo-50-house (2011-2026) -> Gonzales, Sally Ann (530)
- Griffin, Gail (561): joined: griffin-gail-43-house (1997-2000) -> Griffin, Gail (561); griffin-gail-50-senate (2011-2026) -> Griffin, Gail (561)
- Harrison, James A. (597): joined: harrison-james-a-1-senate (1912-1912) -> Harrison, James A. (597); harrison-j-a-11-senate (1933-1941) -> Harrison, James A. (597)
- Horne, Charles A. "Bert" (663): joined: horne-charles-a-20-house (1951-1954) -> Horne, Charles A. "Bert" (663); horne-charles-r-27-house (1965-1966) -> Horne, Charles A. "Bert" (663)
- Jenks, Davidson "Dave" (718): joined: jenks-davidson-26-house (1963-1964) -> Jenks, Davidson "Dave" (718); jenks-dave-27-house (1965-1966) -> Jenks, Davidson "Dave" (718)
- Landrum Taylor, Leah (823): joined: landrum-leah-44-house (1999-2001) -> Landrum Taylor, Leah (823); landrum-taylor-leah-n-45-house (2002-2002) -> Landrum Taylor, Leah (823); taylor-leah-46-house (2003-2014) -> Landrum Taylor, Leah (823)
- Laybe, Suzanne "Sue" C. (832): joined: laybe-suzanne-c-39-house (1989-1990) -> Laybe, Suzanne "Sue" C. (832); laybe-sue-40-house (1991-1991) -> Laybe, Suzanne "Sue" C. (832)
- McCune Davis, Diane Deborah "Debbie" (934): joined: mccune-debbie-34-house (1979-1989) -> McCune Davis, Diane Deborah "Debbie" (934); mccune-davis-debbie-39-house (1990-1994) -> McCune Davis, Diane Deborah "Debbie" (934); davis-debbie-46-house (2003-2016) -> McCune Davis, Diane Deborah "Debbie" (934)
- McGibbon, William "Bill" A. (943): joined: mcgibbon-w-a-41-house (1993-1996) -> McGibbon, William "Bill" A. (943); mcgibbon-bill-43-house (1997-2000) -> McGibbon, William "Bill" A. (943)
- McLaughlin, John William (953): joined: mclaughlin-john-27-senate (1965-1966) -> McLaughlin, John William (953); mclaughlin-john-w-30-senate (1971-1972) -> McLaughlin, John William (953)
- Plummer, Mack Carter (1133): joined: plummer-m-c-27-house (1965-1965) -> Plummer, Mack Carter (1133); plummer-m-c-27-house-phoenix (1965-1966) -> Plummer, Mack Carter (1133)
- Porter, William Sanford (1139): joined: porter-deceased-william-s-21-house (1953-1953) -> Porter, William Sanford (1139); porter-william-s-21-house (1953-1970) -> Porter, William Sanford (1139)
- Rhodes, Billie “Bill” Clarenton (1170): joined: rhodes-b-c-27-senate (1965-1965) -> Rhodes, Billie “Bill” Clarenton (1170); rhodes-b-c-27-senate-goody (1965-1965) -> Rhodes, Billie “Bill” Clarenton (1170)
- Rosenbaum, Edwynne Cutler "Polly" (1213): joined: rosenbaum-edwynne-c-20-house (1951-1994) -> Rosenbaum, Edwynne Cutler "Polly" (1213); rosenbaum-edwynne-o-20-house (1951-1952) -> Rosenbaum, Edwynne Cutler "Polly" (1213)
- Sawyer, Edgar "Ed" C. (1235): joined: sawyer-ed-28-house (1967-1970) -> Sawyer, Edgar "Ed" C. (1235); sawyer-ed-c-30-house (1971-1986) -> Sawyer, Edgar "Ed" C. (1235)
- Skinner, Francis "Frank" Marion (1276): joined: skinner-frank-s-7-house (1925-1925) -> Skinner, Francis "Frank" Marion (1276); skinner-frank-12-house (1935-1937) -> Skinner, Francis "Frank" Marion (1276)
- Stahl Hamilton, Stephanie (1711): joined: hamilton-stephanie-stahl-55-house (2021-2026) -> Stahl Hamilton, Stephanie (1711); stahl-hamilton-stephanie-56-house (2023-2023) -> Stahl Hamilton, Stephanie (1711)
- Sullivan, Leo (1347): joined: sullivan-leo-27-house (1965-1965) -> Sullivan, Leo (1347); sullivan-leo-27-house-etome (1965-1966) -> Sullivan, Leo (1347)
- Sutter, Frederick "Fred" Arthur (1351): joined: sutter-fred-3-senate (1917-1917) -> Sutter, Frederick "Fred" Arthur (1351); sutter-fred-8-senate (1927-1931) -> Sutter, Frederick "Fred" Arthur (1351)
- Ugenti, Michelle (1559): joined: ugenti-michelle-50-house (2011-2015) -> Ugenti, Michelle (1559); ugenti-rita-michelle-52-house (2016-2022) -> Ugenti, Michelle (1559)
- Wheeler, Bruce (1457): joined: wheeler-bruce-32-house (1976-1976) -> Wheeler, Bruce (1457); wheeler-bruce-50-house (2011-2016) -> Wheeler, Bruce (1457)
- Wimberly, Harry (1490): not joined: wimberly-h-a-14-senate (1939-1939) -> Wimberley, Henry Alexander (1489); wimberly-harry-18-house (1947-1950) -> Wimberly, Harry (1490)

## Near and elimination matches accepted (the confusion list)

Every match at the near, elimination, married, mrs and outside-service levels, and every match made on a cleaned reading of the printed name (the note), for a human to judge.

| legislature, chamber | printed | library | level | score | runner-up | note |
|---|---|---|---|---:|---|---|
| 1 house | DAN'L P. JONES | Jones, Daniel Philemon (743) | near | 0.90 | 0.46 Moore, Atlantic “Lank” Abraham (999) |  |
| 1 senate | M. G. Cunniiff | Cunniff, Michael James Glen (320) | near | 0.97 | 0.31 Lovin, Henry (865) |  |
| 1 senate | C. W. Roberts | Roberts, Charles Marion (1201) | near | 1.00 | 0.40 Wood, Chalmers Barbour (1497) |  |
| 2 house | Rachael Berry | Berry, Rachel Emma (112) | near | 0.96 | 0.44 Merrill, Sr., John Smith (968) |  |
| 2 house | John E. Newberry | Newbury, John Eckford (1033) | near | 0.89 | 0.62 Leeper, J. E. (836) |  |
| 2 senate | Francis W. Munds | Munds, Frances Willard (1018) | near | 1.00 | 0.31 Karns, Harry John (761) |  |
| 4 house | A. C. Petterson | Peterson, Andrew Christian (1115) | near | 0.98 | 0.54 Westover, Anna Rebecca (1454) |  |
| 4 house | Chas. T. Waters | Waters, Charles Richard (1432) | near | 1.00 | 0.57 Francis, Charles Temothy (468) |  |
| 4 house | Mrs. J. H. Westover | Westover, Anna Rebecca (1454) | mrs | 1.00 | 0.54 Wylie, John Buckannan/Buchanan (1509) |  |
| 6 senate | Robert IL. Moore | Moore, Robert E. Lee (1003) | exact | 1.00 | 0.37 St. Charles, Kean (1307) | read as robert l moore |
| 7 house | W. D. MecBrayer | McBrayer, William David (919) | near | 0.92 | 0.51 Wisener, William (1494) |  |
| 8 house | Vernetie O. Ivy | Ivy, Vernettie Oscar (704) | near | 0.99 | 0.35 Ludden, Homer Charles (867) |  |
| 8 house | C. G. McQuillan | McQuillan, Charles John (959) | near | 1.00 | 0.60 Newton, Charles Emmett (1035) |  |
| 8 house | Chas. F. Studley, Jr | Studley, Jr., Charles Henry (1340) | near | 1.00 | 0.51 McQuillan, Charles John (959) |  |
| 8 senate | Thomas J. Donnelly | Donnelly, Thomas William (360) | near | 1.00 | 0.54 Wills, Thomas "Tom" Nelson (1482) |  |
| 9 house | W. L. Benham | Benham, Frost "Frosty" Leland (104) | elimination | 0.70 | 0.67  | the one entry and candidate left |
| 9 house | William D. Christy | Christy, William G. (260) | near | 1.00 | 0.57 Harris, Virginia June (596) |  |
| 9 house | Roy F. Kelly | Kelley, Roy Flewen (769) | near | 0.88 | 0.47 Vallance, Robert Burns (1401) |  |
| 9 senate | Merton Martensen | Martenson, Merton (901) | near | 0.92 | 0.46 Peterson, Jedediah "Jed" Grant (1116) |  |
| 9 senate | E. J. Whiting | Whiting, Edwin Isaacson (1463) | near | 1.00 | 0.44 Slipher, Earl Carl (1278) |  |
| 10 house | D. A. Adam | Adams, David Anderson (10) | near | 0.86 | 0.47 Van Petten, Donald Robinson (1404) |  |
| 10 house | Mrs. J. E. Bevan | Bevan, Jessie Gray (116) | mrs | 1.00 | 0.58 Doan, John (357) |  |
| 10 house | Mrs. H. C. Caveness | Cavness, Ann Blanche E. (242) | mrs | 0.91 | 0.62 Marine, Rufus Howard (893) |  |
| 10 house | Kenneth K. Suber | Surber, Kenneth Keith (1349) | near | 0.88 | 0.42 Sayers, James Bruce (1237) |  |
| 10 house | OW. T. Witt | Witt, William Thomas (1495) | normalized | 1.00 | 0.37 Walters, Sr., Lon Edwin (1426) | read as w t witt |
| 10 senate | W. B. Kelley | Kelly, William Beatty (770) | near | 0.88 | 0.60 Midgley, Wilmot Whitworth (977) |  |
| 11 house | Mrs. J. E. Bevan | Bevan, Jessie Gray (116) | mrs | 1.00 | 0.78 Heron, James Robert (635) |  |
| 11 house | J. W. Combs | Combs, James Milton (277) | near | 1.00 | 0.54 Babbitt, James Edward (61) |  |
| 11 house | Jesse J. Udall | Udall, Jesse Addison (1389) | near | 1.00 | 0.52 Randall, Walter John (1158) |  |
| 12 house | DBridgie M. Porter | Porter, Bridget “Bridgie” Maher (1138) | near | 0.96 | 0.47 Palmer, William Riley (1078) |  |
| 12 house | FEli C. Shelton | Shelton, Jr., Eli C. (1263) | near | 0.93 | 0.43 Sullivan, Harry James (1345) |  |
| 12 senate | Joe C. Haldiman, Pres | Haldiman, Sr., Joseph "Joe" Charles (575) | exact | 1.00 | 0.53 Harrison, James A. (597) | read as joe c haldiman |
| 13 house | DBridgie M. Porter (Mrs.) | Porter, Bridget “Bridgie” Maher (1138) | near | 0.96 | 0.47 Farley, Gordon (427) |  |
| 14 senate | H. A. (Pete) Wimberly | Wimberley, Henry Alexander (1489) | near | 0.92 | 0.47 Baker, Hosea Henry (73) |  |
| 16 house | D. M. Penmy | Penny, Sr., Dorrance Markham (1104) | near | 0.86 | 0.38 Berky, Adolph (110) |  |
| 16 senate | A, C, Stanton | Stanton, Alfred Clarence (1309) | normalized | 1.00 | 0.44 Minotto, James (990) | read as a c stanton |
| 16 senate | H. H. d’ Autremont | d'Autremont, Hubert Hart (333) | near | 0.93 | 0.43 Baker, Hosea Henry (73) |  |
| 17 house | Al Linsey | Lindsey, Alvin “Al” (851) | near | 0.90 | 0.67 Lines, Kalvert “Kal” W. (853) |  |
| 18 senate | Hugh B. Farmer | Farmer, Hugo Benjamin (430) | near | 0.93 | 0.39 Favour, Alpheus Lambert (440) |  |
| 19 house | Mrs. W. G. Rosenbaum | Rosenbaum, Edwynne Cutler "Polly" (1213) | mrs | 1.00 | 1.00 Rosenbaum, William George (1214) |  |
| 20 house | Lee Kuteh | Kutch, William Lee (819) | near | 0.96 | 0.50 Burch, Lewis Richard (182) |  |
| 21 house | *Rlijah Allen | Allen, Elijah (25) | near | 0.95 | 0.61 Wilson, Robert "Bob" Eugene (1486) |  |
| 21 house | Clara S. Haber] | Haberl, Clara S. (573) | near | 0.88 | 0.49 Schaffer, Enos P. (1238) |  |
| 21 house | Deceased; William S. Porter | Porter, William Sanford (1139) | exact | 1.00 | 0.47 Martin, Dick Wallace (904) | read as william s porter |
| 22 house | Augusta, T. Larson | Larson, Augusta Treat (828) | exact | 1.00 | 0.40 Fridena, Thomas Daniel (483) | read as augusta t larson |
| 22 house | Ruth I. Humt | Hunt, Ruth Irene (694) | near | 0.82 | 0.44 Adams White, Ruth N. (14) |  |
| 22 house | Augusta T. Larsen | Larson, Augusta Treat (828) | near | 0.88 | 0.46 Warner, Hal Fred (1431) |  |
| 22 house | Malcom L. Lentz | Lentz, Malcolm Louis (839) | near | 0.96 | 0.43 Lines, Milton (854) |  |
| 22 house | Mrs. E. B. Thode | Thode, Edna Blodwen "Blodie" (1361) | mrs | 1.00 | 0.60 Schaffer, Enos P. (1238) |  |
| 22 senate | Hiram S. (Hi) Corbet; Hiram S. (Hi) Corbett | Corbett, Hiram "Hi" Stevens (292) | exact | 1.00 | 0.44 Orme, Sr., Charles Henry (1062) | read as hiram s corbett |
| 22 senate | Clay Simmer | Simer, Clay Burdette (1269) | near | 0.96 | 0.53 Smith, Charles Burton "Bert" (1280) |  |
| 22 senate | Marshall IL. Simms | Simms, Marshall Lee (1270) | exact | 1.00 | 0.52 Giss, Harold C. (517) | read as marshall l simms |
| 23 house | William M. Carsen | Carson, William M. (237) | near | 0.88 | 0.62 Harkness, Sr., William J. (593) |  |
| 23 house | Robert H. Hathaway | Hathaway, Robert Richard (603) | near | 1.00 | 0.54 Wallace, Robert "Bob" H. (1424) |  |
| 23 house | Lillhan Retzloff | Retzloff, Lillian E. (1169) | near | 0.97 | 0.55 Eliot, Geraldine "Gerry" F. (394) |  |
| 23 house | Eaner T. Seaburg | Seaberg, Eaner T. (1250) | near | 0.90 | 0.53 Rosenbaum, Edwynne Cutler "Polly" (1213) |  |
| 25 house | Arnold Elias (D) ccccrinrceereeercereceeeceeeeenees | Elias, Arnold (393) | exact | 1.00 | 0.45 Scudder, Harold John (1249) | read as arnold elias |
| 25 house | Etta Mae Hutchinson | Hutcheson, Etta Mae (697) | near | 0.86 | 0.48 Burson, Elmer Theodore (194) |  |
| 26 house | Al Franz | Frantz, Jr., Albert Edward (476) | near | 0.88 | 0.37 Slane, Charles L. (1277) |  |
| 26 house | Joon H. Haugh | Haugh, John Harms (606) | near | 0.93 | 0.52 Pugh, Sanford Earl (1152) |  |
| 26 house | Jim HOEY | Holley, James “Jim” Franklin (655) | near | 0.85 | 0.67 Shelley, James "Jim" E. (1262) |  |
| 27 house | Thomas G. Beham | Beaham, II, Thomas Graham (98) | near | 0.88 | 0.45 Elliott, James "Jim" Alton (396) |  |
| 27 senate | Walter Pulispher; Walter Pulsipher | Pulsipher, Daniel Walter (1153) | exact | 1.00 | 0.41 Sullivan, William "Bill" Aloysius (1348) | read as walter pulsipher |
| 27 senate | DM. L. Simms | Simms, Marshall Lee (1270) | normalized | 1.00 | 0.38 Giss, Harold C. (517) | read as m l simms |
| 27 senate | Mrs. E. B. Thode | Thode, Edna Blodwen "Blodie" (1361) | mrs | 1.00 | 0.47 Kennedy, Edward I. (772) |  |
| 28 house | “rott Alexander | Alexander, John Scott (22) | near | 0.88 | 0.44 Stone, Col. David Bonesteel (1330) |  |
| 28 house | C-ntt Alexander | Alexander, John Scott (22) | near | 0.82 | 0.41 Stone, Col. David Bonesteel (1330) |  |
| 28 house | Tony Carillo; Tony Carrillo | Carrillo, Tony S. (232) | exact | 1.00 | 0.67 Abril, Sr., Anthony "Tony" Rodriquez (6) | read as tony carrillo |
| 28 house | Polly Getswiller; Polly Getzwiller | Getzwiller, Polly (504) | exact | 1.00 | 0.49 Simer, Clay Burdette (1269) | read as polly getzwiller |
| 28 house | Jehn D. Roeder | Roeder, John David (1206) | near | 0.93 | 0.59 Gardner, M. Gladys (496) |  |
| 29 house | John B. Conlan | Conlan, John Bertrand (278) | exact, outside service | 1.00 | 0.00  | the page lists the 29th, not this session |
| 30 house | Ed C, Sawyer | Sawyer, Edgar "Ed" C. (1235) | normalized | 1.00 | 0.34 McConnell, Jr., Sam Adam (929) | read as ed c sawyer |
| 30 house | F. T. “Limie” Gibbings | Gibbings, Frank Thomas "Tom" (505) | normalized, outside service | 1.00 | 0.00  | the page lists the 30th, not this session |
| 31 senate | Alfredo Guteirrez; Alfredo Gutierrez | Gutierrez, Alfredo (570) | exact | 1.00 | 0.62 Gutierrez, Jaime P. (571) | read as alfredo gutierrez |
| 35 house | Harelson, Juanita | Harelson, Juanita Law (592) | exact, outside service | 1.00 | 0.00  | the page lists the 35th, not this session |
| 36 house | Barlett, David C; Bartlett, David C | Bartlett, David Carson (93) | exact | 1.00 | 0.58 Hanley, Benjamin W. (586) | read as david c bartlett |
| 36 house | Denney, Bob | Denny, Robert "Bob" Marion (348) | near | 0.88 | 0.68 Kenney, Donald "Don" J. (777) |  |
| 36 senate | Hill, Jeffery J | Hill, Jeffrey John (646) | near | 0.91 | 0.33 Rios, Peter "Pete" D. (1198) |  |
| 37 senate | Stephens, Allen J | Stephens, Alan J. (1319) | near | 0.92 | 0.50 Steiner, Jacqueline "Jacque" Yelland (1318) |  |
| 39 house | Palmer, Micheal D | Palmer, Michael "Mike" D. (1077) | near | 0.91 | 0.45 Laybe, Suzanne "Sue" C. (832) |  |
| 40 house | Graham, Lisa | Keegan, Lisa Graham (546) | married | 0.70 | 0.35 Gerard, Susan "Sue" (502) |  |
| 41 house | Graham, Lisa | Keegan, Lisa Graham (546) | married | 0.70 | 0.35 Gerard, Susan "Sue" (502) |  |
| 42 senate | Peterson, David | Petersen, David A. (1112) | near | 0.91 | 0.64 Patterson, M.D., Dr. Thomas "Tom" C. (1088) |  |
| 43 senate | Connor, Pat | Conner, Earl Patrick "Pat" (279) | near | 0.88 | 0.41 Bundgaard, Scott (181) |  |
| 47 house | Lujan, Davis | Lujan, David M. (870) | near | 0.94 | 0.50 Quelland, Douglas "Doug" Rae (1155) |  |
| 47 house | Paton, Jonathan | Paton, Jonathon L. (1083) | near | 0.99 | 0.49 Allen, John M. (27) |  |
| 48 house | Paton, Jonathan | Paton, Jonathon L. (1083) | near | 0.99 | 0.47 Mason, Lucille "Lucy" Lorraine (908) |  |
| 49 house | Leski, Debbie; Lesko, Debbie | Lesko, Debbie (840) | exact | 1.00 | 0.47 Ableser, Edward "Ed" Zachary (4) | read as debbie lesko |
| 49 house | Waters, Rac J | Waters, Rae (1433) | near | 0.97 | 0.65 Weiers, James "Jim" Patrick (1445) |  |
| 49 senate | Paton, Jonathan | Paton, Jonathon L. (1083) | near | 0.99 | 0.48 Allen, Carolyn Sue (24) |  |
| 51 senate | Michelle Reagan | Reagan, Michele (1162) | near | 0.99 | 0.46 Begay, Carlyle W. (1616) |  |
| 53 house | EPSTEIN, Mitzi; Mitzi Epstein | Epstein, Denise (1656) | exact | 1.00 | 0.46 Peten, Geraldine (1677) | read as denise epstein |
| 53 senate | GRAY, Rick | Gray, Rick (1550) | exact, outside service | 1.00 | 0.00  | the page lists the 52th, not this session |
| 54 house | EPSTEIN, Mitzi; Mitzi Epstein | Epstein, Denise (1656) | exact | 1.00 | 0.46 Peten, Geraldine (1677) | read as denise epstein |
| 55 house | EPSTEIN, Mitzi; Mitzi Epstein | Epstein, Denise (1656) | exact | 1.00 | 0.38 Carter, Neal (1717) | read as denise epstein |
| 55 house | MATHIS, Christopher | Mathis, Chris (1740) | exact, outside service | 1.00 | 0.00  | the page lists the 56th, not this session |
| 56 house | MEYER, Eric | Meyer, M.D., Eric (972) | exact, outside service | 1.00 | 0.00  | the page lists the 52th, not this session |
| 57 house | Sylvia Allen | Allen, Sylvia Tenney (29) | exact, outside service | 1.00 | 0.00  | the page lists the 54th, not this session |
| 57 house | Patty Contreras | Contreras, Patricia (1729) | exact | 1.00 | 0.74 Contreras, Lupe Chavira (1608) | read as patricia contreras |
## Notes (written by hand, 2026-11-27; a regenerated report leaves this section out)

**The index used.** The bench copy (built 2026-11-22), with member_changes added from data/member_changes, read only.
The Wayback captures aren't on this machine, so the list matcher ties 1,558 persons one to one here, not the 1,582
of the names report. Its 92 unmatched persons are the same.

**The five disagreements with the one-to-one persons are the list matcher's errors, or folded persons.** Each was
checked against the pages' service:
- The Hershbergers: Joseph Peter III (639) served the 30th-36th Legislatures, and J. Peter "Pete" IV (638) the
  45th-48th. The list matcher gives the 1973-84 person IV and the 2001-08 person III. The session matcher has them
  right.
- Folded persons, each two library legislators in one person:
  - francis-m-j-8-house: Maurice "Maury" Francis, Jr. (471, 8th-10th) and his widow Mary F. Francis (470, 10th-11th);
  - nelson-w-l-8-house: William Louis (1032, 8th-9th) and Aaron William (1029, 12th);
  - hungerford-bob-30-house: Robert "Bob" Leon, Jr. (690, 30th-32nd) and Robert Leon, Sr. (689, 34th-38th).

  The session matcher ties each roster entry to the right one. The person should be split.

None of the 1,558 is a session-matcher error, as far as these checks reach.

**The three ties that differ from a names-report proposal.** The proposal was the near list name; the session
matcher's tie is the legislator in that session:
- "C. W. Roberts" (1st Senate) → Charles Marion Roberts, not a Rogers;
- "W. G. Henderson" (9th House) → William Clark Henderson, not Herndon;
- "Mrs. Weldon Bailey" → Clara Josephine Bailey, not Wilbur Barkley. A human reviewer has already confirmed this one.

**Checked against the roster page images** (12 of the confusion list):

| roster line | verdict |
|---|---|
| "Robert IL. Moore", 6th Senate (20986 p. 10) | printed "Robert L. Moore"; right |
| "Lee Kuteh", 20th House (20939 p. 8) | printed "Lee Kutch"; right |
| "Jim HOEY", 26th House (20938 p. 21) | printed "Jim Holley"; right |
| "Hugh B. Farmer", 18th Senate (252896 p. 7) | printed so; Hugo Benjamin Farmer, right |
| "D. A. Adam", 10th House (20970 p. 48) | printed so, Dragoon; David Anderson Adams, right |
| "C. G. McQuillan", 8th House (20975 p. 10) | printed "C. G."; the library's Charles John: the only McQuillan of the session |
| "J. W. Combs", 11th House (20987 p. 6) | printed "J. W."; the library's James Milton |
| "Jesse J. Udall", 11th House (20987 p. 5) | printed "Jesse J."; the library's Jesse Addison |
| "C. W. Roberts", 1st Senate (journal 38743 p. 13) | printed "C. W."; the library's Charles Marion |
| "W. L. Benham", 9th House (20965 p. 22) | printed "W. L. Benham (Rep.) Jerome"; the library's Frost Leland: by elimination |

In 5 of the 10 the OCR misread the name and the match is right. In the other 5 the volume prints a middle initial
(or first initial) that differs from the library's name. Each is the only legislator of that surname in the session
and county, so the match ties the right seat, but the printed initial and the library disagree. Those rows want a
human's eye, not a correction. The near level should be read as "the same seat", and the printed name kept, as it is.

**Thresholds.** A sweep on the near threshold and margin:

| near | margin | near matches | one-to-one agree | unmatched tied | noise matched |
|---|---|---:|---:|---:|---|
| 0.76 | 0.08 | 65 | 1553 | 85 | the "Appointed to replace B. C. Rhodes" note, "Bhrier T. Burson" |
| 0.80 | 0.12 | 64 | 1553 | 84 | the same two |
| 0.82 | 0.08-0.16 | 62 | 1553 | 83 | none (with the not-a-name guard) |
| 0.86 | 0.12 | 59 | 1553 | 80 | none |
| 0.90 | 0.12 | 44 | 1553 | 65 | none |

Recommended settings:
- near 0.82 and margin 0.12. The margin makes no difference between 0.08 and 0.16; the near threshold carries it.
- elimination 0.55: it is used once.
- the not-a-name guard: a line that starts with "Appointed", "replac…", "vacan…", "Majority", "Minority",
  "District" or "County".
- the outside-service fallback (exact or normalized only, unique, a page listing a session within 6 legislatures):
  7 matches here, all checked by name.

Nothing is forced. The 14 entries left unmatched are:
- noise (3): the Rhodes note, the "Majority" heading, "Pockets";
- an exact name with two candidates that the county doesn't separate (2): Roy F. Kelley, 11th House; Glenn Davis, 36th
  House;
- OCR too damaged for the near level (4), each 0.70-0.80 against the right name: "M. J. Austin", "LT A ROSOK",
  "Co J. Morris Riehards", "Bhrier T. Burson";
- legislators not on the 11-25 list (4): Lucking, Nardozzi, Austin Smith, Reim;
- "LIGOURI, Sarah" (56th House). Her page lists only the 57th, and the fallback takes exact or normalized names only,
  so the letter swap keeps her out. Letting the fallback take a near name, under the same threshold and margin, would
  catch her. Not done here.

**Plugging in later (not in this trial).**
- `journal_votes`: a vote's name list is surnames, sometimes with an initial ("Brown (J.)"). The candidates are that
  session's roster, once matched to library ids: 30 or 60 names. Match a surname exactly, then near (`ocr_similarity`,
  the same margin), the initial deciding between namesakes. Elimination fits a tally that must account for every
  member.
- `sponsors`: the bill's session and chamber give the candidates the same way. "Introduced by" lists add committees
  ("Committee on Appropriations"), which the not-a-name guard should cover.

The matcher takes any (legislature, chamber, printed name) entry, so both need only an adapter building those
entries.
