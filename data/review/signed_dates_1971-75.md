# Signed dates 1971-75: the House records against the index (task #28)

The bill-files check (`data/review/bill_files_197[1-5].md`, "Where both readers agree and the index differs") lists
16 bills where both vision readers give the same date for the Governor's action on the House record, in the
parentheses of "Governor's Action 4/19 Signed (4/16)", and `acts.signed_date` differs. Checked 2026-11-26 on the
page images, both sides: the session-law volume's approval and filing lines (Arizona Memory PDFs, read on the page
at 200 dpi) and the House record's Governor's line (the renders the readers read, read by eye).

## Verdict

The index is right in all 16. Each act's printed approval date is `acts.signed_date`, and each act's filing date
agrees with it: filed the same day, or the day after for the April 6, 1971 group. Nothing in the index changes.

The House records differ for two reasons, 8 bills each:

- **The readers misread the hand (8).** In 3 bills the written date is "(4/6)" with an upright slash, and both
  readers read it "(4/16)". In 3 more it is "(3/20)", read "(3/30)". In those 6 the misread date also falls after the
  date the House was told, which cannot happen. The other 2 are "(5/4)" read "(5/14)" and "(5/7)" read "(5/1)".
- **The clerk wrote a different day (8).** The record clearly reads "(4/15)" where the volume prints April 16, filed
  April 16 (6 bills), or "(4/7)" where the volume prints April 6, filed April 7 (2 bills). In the second group the
  clerk's day is the filing day. These are the record's own dates, not reading errors. The volume, printed from the
  enrolled act, stands.

| bill | year | House record (node, p.) | written on the record | readers | volume (node, PDF p.) | printed approval | filed | cause |
|---|---|---|---|---|---|---|---|---|
| HB20 | 1971 | 306603 p. 1 | 4/7 Signed (4/6) | 4/16 | 20971 pp. 134-136 | April 6, 1971 | April 7 | misread |
| HB212 | 1971 | 306795 p. 1 | 4/7 Signed (4/6) | 4/16 | 20971 pp. 123-124 | April 6, 1971 | April 7 | misread |
| HB320 | 1971 | 306903 p. 1 | 4/7 Signed (4/6) | 4/16 | 20971 p. 124 | April 6, 1971 | April 7 | misread |
| HB94 | 1971 | 306677 p. 1 | 4/8 Signed (4/7) | 4/7 | 20971 p. 139 | April 6, 1971 | April 7 | the clerk's day |
| HB176 | 1971 | 306759 p. 1 | 4/8 Signed (4/7) | 4/7 | 20971 pp. 138-139 | April 6, 1971 | April 7 | the clerk's day |
| SB98 | 1971 | 307046 p. 1 | 4/19 Signed (4/15) | 4/15 | 20971 pp. 268-279 | April 16, 1971 | April 16 | the clerk's day |
| HB22 | 1971 | 306605 p. 1 | 4/19 Signed (4/15) | 4/15 | 20971 pp. 280-281 | April 16, 1971 | April 16 | the clerk's day |
| HB82 | 1971 | 306665 p. 1 | 4/19 Signed (4/15) | 4/15 | 20971 p. 283 | April 16, 1971 | April 16 | the clerk's day |
| HB178 | 1971 | 306761 p. 1 | 4/19 Signed (4/15) | 4/15 | 20971 p. 284 | April 16, 1971 | April 16 | the clerk's day |
| HB319 | 1971 | 306902 p. 1 | 4/19 Signed (4/15) | 4/15 | 20971 p. 285 | April 16, 1971 | April 16 | the clerk's day |
| HB322 | 1971 | 306905 p. 1 | 4/19 Signed (4/15) | 4/15 | 20971 pp. 285-286 | April 16, 1971 | April 16 | the clerk's day |
| SB1256 | 1972 | 303809 p. 1 | 5/4 Signed (5/4) | 5/14 | 252956 pp. 574-575 | May 4, 1972 | May 4 | misread |
| HB2039 | 1973 | 304986 p. 1 | 3/20 Signed (3/20) | 3/30 | 20917 p. 251 | March 20, 1973 | March 20 | misread |
| HB2137 | 1973 | 305084 p. 1 | 3/20 Signed (3/20) | 3/30 | 20917 p. 252 | March 20, 1973 | March 20 | misread |
| HB2180 | 1973 | 305127 p. 1 | 3/20 Signed (3/20) | 3/30 | 20917 p. 253 | March 20, 1973 | March 20 | misread |
| SB1281 | 1974 | 301126 p. 1 | 5/7 Signed (5/7) | 5/1 | 20919 pp. 395-396 | May 7, 1974 | May 7 | misread |

Every chapter is the one the record gives: 31, 22, 23, 36, 35, 67, 68, 69, 70, 71, 72, 106, 12, 13, 15 and 99. In
every printed line checked on the image, the session laws' OCR reads the date as printed.

## The fix: in the reader, not the index

`azlex_tools/bill_files/house_record.py` (`settle_record`): where both readers agree on the day of action and it
differs from `acts.signed_date`, the record's date is now `uncertain`. The agreed value is kept as `agreed`, with
`index_differs` and both readings quoted, so the check still lists the bill. Before this change it was `clean`, and a
misread the two readers shared could stand against the printed volume. Where the readers meet the index, or the
index has no date, nothing changes. `check.py` prints the agreed value in its "index differs" table, and its notes
say the volume's date stands.

Two other rules were tried on all 2,160 House records of 1969-75 and rejected:

- **Drop a reader's day of action when it falls after that reader's own date the House was told.** This would have
  removed 50 readings, 36 of them clean values the index agrees with. The told date is misread as often as the
  signed one ("3/5" for 5/5, "41" for 4/7).
- **The same test applied to the settled value (after every told reading).** This flagged 11, 8 of them where the
  index agrees.

A parser rule for the volume is not called for. The session laws' OCR reads all 16 approval lines correctly, so no
digit is lost between "1" and "6".

## Rerun

The bill-files outputs and `data/review/bill_files_197[1-5].md` were not regenerated: that needs
`dist/azlex.sqlite`, which is on the Mac. After `azlex_tools.bill_files.reader` and `check` run for 1971-75:
- the 16 rows stay in "Where both readers agree and the index differs";
- `governor_signed` moves 16 from "both readers" to "uncertain";
- "a signed date the index lacks" does not change.
