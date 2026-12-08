# Acts' bills against the bill files, 1969-1996 (2026-11-30)

A human reviewer read the 1980 House cover memo of HB2343 (house file 282719 p. 1, `data/review/bill-files/B1.md`):
"HOUSE BILL 2343 - SIGNED BY GOVERNOR, CHAPTER 185". The index had Laws 1980, ch. 185 as HB2348, a heading misread (3
read as 8), while HB2348's own file (282724 p. 1) says HELD IN COMMITTEES. The correction is in
`data/review/act_bills.tsv` (basis human, read by a human reviewer), applied by the index to the act's bill.

## The search

Every bill file of 1969-1996 in the index (`bill_files`, dist built 2026-11-30 08:42) was set against the acts:

- the file says signed or law without signature and the index has no act of its bill (`act_check` "no act" or
  "another bill's chapter"),
- the act of the chapter the file prints carries another bill,
- the two bills are one digit apart (any digit; 3/8, 1/7, 5/6 and 0/8 noted as the common OCR confusions),
- and the other bill's own file says held, failed, vetoed or filed.

A file that prints no chapter was also tried against every act of the session whose bill is one digit off.

**The full pattern is found once: 1980 ch. 185 (above), the case the reviewer settled.** No other pair meets all four
conditions, so nothing was corrected on the bill files' two readings alone (basis machine).

Three near cases missed one condition each. They were queued in the review server's bill-files queue (B3 to B5), and
a human reviewer read each act's heading page. All three are now rows of `data/review/act_bills.tsv` (basis human):

| item | act | index read | the heading prints (a human reviewer) | the file and other readings | what missed |
|---|---|---|---|---|---|
| B3 | Laws 1979, ch. 132 (act 8720, node 20937 p. 440) | SB1813 (heading OCR "SENATE BILL 1813") | Senate Bill 1313 | SB1313's House cover memo (296117 p. 1, Tesseract, medium): SIGNED BY GOVERNOR, chapter 132; the Senate journal's history of bills (45547 p. 936): ch. 132 SB1313; no 1979 Senate bill file runs past SB1342; 3/8 | the file's chapter is one reading (medium), and SB1813 has no file to say held |
| B4 | Laws 1993, ch. 219 (act 14172, node 20977 p. 269) | HB2308 (heading OCR "H.B. 2308") | H.B. 2303 | HB2303's House history report (75000 pp. 2-3) and Senate history report (75505 pp. 1-2): SIGNED 04/21/93, chapter 219 (high); both journals (house 38700 p. 644, senate 45267 p. 776) and both chambers' summaries (House p. 93, Senate p. 76): ch. 219 HB2303; 3/8 | HB2308's own file (75005) shows no outcome (not held, failed, vetoed or filed) |
| B5 | Laws 1993, ch. 220 (act 14173, node 20977 p. 278) | no bill (the heading OCR read none) | H.B. 2338 | HB2338's House history report (75035 p. 2) and Senate history report (75519 p. 1): SIGNED 04/21/93, chapter 220 (high); both journals (house 38700 p. 652, senate 45267 p. 780) and both chambers' summaries (House p. 219, Senate p. 95): ch. 220 HB2338 | not a pair: the act had no bill to correct, only one to fill |

Pairs tried and left out, because the other bill's own act is confirmed elsewhere: 1993 SB1273 (signed, no chapter
read) against SB1278 (ch. 112: both printed tables, both journals) and SB1277 (ch. 176: printed table, both journals).

## The heading read again

For 1980 ch. 185, `chapter-bill-table.md` holds the heading read again from its image (`reread` 2343), and the
journals' histories of bills give HB2343: two readings against the heading, which the journals' vote did not weigh.
`journal_chapters.vote` now takes the re-read (digits only, so it counts under the heading's chamber letters), but the
index does not pass it yet. Over 1969-1996 it would decide one act, 1980 ch. 185, as HB2343: the bill the reviewer
settled.

1986 ch. 243 and ch. 343 also have a re-read beside journals that differ from the table's `bill` column, but there the
chamber letter differs (HB1041 / SB1041, SB2168 / HB2168), which a digit re-read cannot speak to. The index already
gives them the journals' bills (SB1041 and HB2168, `journals+table`: both printed tables and the journals). The
session's `chapter-bill-table.md` was written by version 2 of `bill_tables`, before its rule for a misread chamber
letter; written again it would give the same bills.

## Bill files moved between sessions

A human reviewer read 1988 HB2511's Senate file (270553 p. 1, `data/review/bill-files/B2.md`). It is the 1986 Senate
history report of HB2511 ("HB25112RS", 03/86 to 05/86): signed 05/21/86, chapter 398. Laws 1986, ch. 398 is HB2511 in
the index. `data/review/bill_file_facts.tsv` moves the file to 1986 HB2511 (outcome signed, chapter 398, signed
1986-05-21), and 1988 HB2511, which has no other file, is dropped. The other 1988 files were checked for 1986 pages:
SB1134 ("SIGNED 07/06/86") and SB1153 ("SIGNED 06/29/86") print chapters 276 and 253, which are 1988 acts signed
1988-07-06 and 1988-06-29, so their 86 is a misread 88. No other 1988 file has a 1986 date.
