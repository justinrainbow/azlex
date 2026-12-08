# Member changes: two journals that give different days, 2026-12-04

The 2007-2025 journals' roster footnotes (`data/member_changes/azleg_journals.tsv`) give two resignation days that
differ by one day between the House's journal and the Senate's. The index keeps the first row read, the House
journal's (the member's own chamber), and the note now names both journals. The House footnote may give the day the
resignation took effect and the Senate's the day it was received, or one may be a misprint. A human reviewer should
settle each against another record (the Speaker's announcement in the House journal's body, the Secretary of State's
filing, the member's letter). A settled day goes in `data/member_changes/reviewed/corrections.tsv`.

| change | 2014 / 2022 House journal (kept) | 2014 / 2021 Senate journal | the note now reads |
|---|---|---|---|
| Ruben Gallego, House District 27, 51st Legislature | footnote, house-2014 p. 8: "Ruben Gallego resigned on March 13, 2014, and Norma A. Munoz was appointed on March 24" | footnote, senate-2014 p. 7: "Sworn in March 24, 2014 to replace Representative Ruben Gallego who resigned on March 14, 2014." | resigned 2014-03-13; succeeded by Norma A. Munoz, seated 2014-03-24 (the 2014 House journal; the 2014 Senate journal gives 2014-03-14) |
| Diego Rodriguez, House District 27, 55th Legislature | footnote, house-2022 p. 10: "Diego Rodriguez resigned on November 11, 2021 and Marcelino Quiñonez was ..." | footnote, senate-2021 p. 6: "Sworn in December 16, 2021 to replace Diego Rodriguez who resigned November 12, 2021." | resigned 2021-11-11; succeeded by Marcelino Quiñonez, seated 2021-12-16 (the 2022 House journal; the 2021 Senate journal gives 2021-11-12) |

## Settled by the rosters (no review needed)

The 2022 House journal's footnote (p. 10) prints "Aaron Liberman". The 2021 Senate journal's (p. 6) prints "Aaron
Lieberman", as do the 54th and 55th Legislatures' rosters and the 2021-2022 roll calls. The change now
takes Lieberman, the rosters' spelling (`member_changes.roster_spelling`), and the 2022 House journal's spelling is
kept in `disagree`.
