# The State Library's pages imported as data files: summary, 2026-11-26

`azlex_tools.people.azlibrary_import` reads the 1,717 legislator pages saved 2026-11-25. A human reviewer saved them
in a browser; no code fetched the site, and the pages were read as text only. It writes three things:

1. `data/member_changes/azlibrary.tsv`: mid-term changes from the 42nd Legislature on, where member_changes had none.
2. `data/review/azlibrary_member_changes_2026-11-26.md` and `.tsv`: the pages against the existing member_changes rows
   (journals, Richards) to 1994, as a review list. Nothing is applied.
3. `data/special_sessions/azlibrary.tsv` and `data/review/azlibrary_special_sessions_2026-11-26.md`: who sat in each
   special session, by the pages.

The library ranks below the period sources (ADR 0004). `member_changes.combine` now takes the journal, then Richards,
then the library (`SOURCE_RANK`). Where they meet, the difference is kept in `disagree` and nothing is overwritten.
The importer touches neither the index nor `get_legislature`. Facts only: no biography prose; a page's journal
citation is kept as the page prints it.

## Counts

- Pages read: 1,717. Seat changes their service notes record, merged by side: 40 from the 42nd Legislature on, and
  the rest before.
- **1. Changes from 1995 on:** 40 rows, 43rd-54th Legislatures (1997-2019).
  - 19 are recorded by both the leaver's page and the successor's page, and 21 by one page.
  - None conflict between the two pages.
  - The 42nd Legislature (1995-96) has none on the pages.
- **2. Review list:** 161 findings to the 41st Legislature.
  - widow mix-up 2; left differs 3; successor differs 2; name 4;
  - missing 14; under another legislature 2; chamber 2;
  - left missing 12; successor missing 8;
  - left_date differs 8; seated_date differs 10; appointed_date differs 1;
  - left_date missing 62; seated_date missing 30; appointed_date missing 1.
- **3. Special sessions:** 3,148 member rows in 135 special sessions.
  - Only 40 special sessions, the 1st through 19th Legislatures (1912-1950), have pages for at least 80% of the
    regular members. From 1951 on, the pages list special sessions for a handful of members only (1-15%), so they
    cannot give those rosters.
  - 115 rows sat in a special but in no regular session of that legislature and chamber. For 91 of them, the
    member's page records the seat change; 24 have no change note.

## The 15 most important findings

1. **40 mid-term changes from 1997 to 2019 enter member_changes** for the first time, all from the library. They
   include:
   - Paton → Antenori, Senate, Paton resigned 2/22/2010;
   - Antenori → Vogt, House, resigned 3/4/2010, Vogt sworn 3/16/2010;
   - Bundgaard → Burges, resigned 1/6/2012;
   - Sinema → Lujan, sworn 1/12/2012;
   - Gardner → Updike, resigned 6/2/2000;
   - Jack Jackson, Jr. → Carlyle Begay, resigned 7/12/2013;
   - Jorge Luis Garcia → Maria Garcia, died 10/15/2010;
   - Patterson → Fontana, resigned 4/11/2012;
   - Shooter, expelled, → Timothy Dunn (53rd);
   - Stringer, resigned 3/27/2019.
2. **Seidel replaced McConnell, 37th Legislature (1986).** McConnell died 7/21/1986 and Seidel was appointed
   8/1/1986 (pages 929 and 1256, citing the House Journal, 1986, pp. iii, 830). The existing row pairs Seidel with
   McElhaney (died 1985-12-07). The pages give McElhaney's successor as Herb Guenther, appointed 12/10/1985 (566,
   940). The existing row has joined two changes into one.
3. **Widow mix-up, 10th Legislature (1931).** Maurice "Maury" Francis, Jr. died 2/15/1931, and Mary F. Francis was
   appointed to his seat (pages 470 and 471). The journal's row has "Mrs. Mary Francis" dying, with no successor;
   Richards has M. J. Francis → Mary Francis.
4. **Widow mix-up, 19th Legislature (1949).** William George Rosenbaum died 1/12/1949 and his wife succeeded him
   (1214). The existing row has "Mrs. W. G. Rosenbaum" leaving.
5. **Tom Smith replaced Jim Meredith, 40th Legislature (1991).** Meredith left 3/13/1991 (pages 966 and 1291). The
   existing row has no one leaving. Nine more 40th-Legislature rows lack the leaver that the pages name:
   - Nagel → Baird;
   - Hartdegen → Hooper;
   - Kenney → Keegan;
   - Wilcox → Lopez;
   - Walker → Ruiz (Senate);
   - Higuera → Soltero (Senate);
   - Wessel → Eberhart (41st).
6. **Gleason, 16th Legislature (1944):** the page names Caley's successor Roger Irving Gleason (520, oath
   2/18/1944). The journal and Richards print "Robert I. Gleason".
7. **Pomeroy, 13th Legislature:** the existing row's leaver is "Frank T. Poms". The page names Franklin Thomas
   Pomeroy, resigned Sept. 1937 (1135), and Minotto taking the oath 9/23/1938 (990). The existing row seats Minotto
   1938-09-15.
8. **Jennings, 10th Legislature (1931):** John Fisher Jennings died 5/17/1931, and his son Charles Edward Jennings
   took the oath 12/28/1931 (719, 722). The existing row has Renz L. Jennings → Rose F. Godfrey. Godfrey's own page
   records a seat change in that session too, so the existing row may join two seats.
9. **Josephine Bailey, 22nd Legislature:** the page has her appointed December 1954 to replace Neilson Brown, who had
   been elected to the Senate (66). The existing row names Robert R. Hathaway as the one she replaced.
10. **14 changes before 1997 that member_changes lacks** (none under the legislature before or after). They include:
    - Wallace Larson → Augusta Larson (1954);
    - Dave Jenks → Al Faron (1967);
    - Tom Goodwin → Joseph Hershberger (1972);
    - A. C. Stanton → William Carl Gale (Senate);
    - Nelson Brayton → Harold Copp;
    - James E. Babbitt died 11/12/1944 after re-election, and his brother John G. Babbitt took the oath 1/8/1945
      (Senate; pages 61 and 62, two legislatures, so two rows).
11. **Under another legislature:** Dr. C. C. Creighton died on election day 1962. The page records Sechrist's
    appointment under the 26th Legislature, while the existing row seats Sechrist in the 27th with no one leaving.
12. **Dates:**
    - The pages add 62 leave dates and 30 seating dates the existing rows lack.
    - They differ on 8 leave dates and 10 seating dates. Most are a day or two apart; the largest is McConnell's
      (finding 2).
13. **Chamber:** the pages put Peter R. Riley (12th) and James W. Ewing (21st) in the House where the existing rows
    have the Senate.
14. **Special sessions to 1950:** the pages seat each of the 40 well-covered special sessions in full. The index has
    its own roster for 5 of them (12th 1st; 18th 1st, 3rd and 7th; 19th 1st); the other 35 borrow the regular
    roster. The library's rosters differ from the borrowed one mainly by members who joined or left between the
    regular and the special sessions. 91 such moves are recorded on the pages. 24 aren't explained by a page note:
    - Barney Mead sits in the Senate in all seven 18th-Legislature specials and in no 18th regular session.
    - Andrew Bettwy is listed in both chambers in the 8th's 5th and 6th specials.
    - Kimberly Yee (49th, 9th special) and Chuck Gray (47th, 1st special) are the later cases.
15. **The shared note parser now reads the later pages' wording.** It applies to `azlibrary_page.page_changes`,
    which the checker uses too. It now handles:
    - "replaced Sen. X who resigned";
    - "Appointed …" with a capital;
    - "took oath of office" without "the";
    - dates after "resigned House seat";
    - two-digit years ("3/27/19");
    - "Representative" and "Senator" written out;
    - "elected Assistant Minority Leader to replace …", which is a leadership change, not a seat change;
    - the replaced member's own date ("… who died 7/21/1986").

    Before these fixes Antenori was read as resigning from the Senate, and Milton Lines as resigning. The checker's
    report (azlibrary_pages_2026-11-25) was not regenerated: that needs `dist/azlex.sqlite` with member_changes.

## To note

- The index's `index_member_changes` matches members only up to 1997 (`WHERE year <= 1997`). The 40 later rows load
  with their names but no member ids or roster notes until that limit is lifted. It is a one-line change, left for
  review because it changes the index.
- `data/special_sessions/azlibrary.tsv` is evidence only: `get_legislature` is unchanged.
