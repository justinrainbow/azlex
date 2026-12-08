# Governor's messages to check (2026-11-19)

Each row is a regular session where the message its Session Laws print (`ars/<year>/<session>/governor-message.md`, read by `azlex_tools.governor.governor_message`) and the copy the Arizona Memory Project holds as an item of its own (read by `azlex_tools.governor.message_pdf`, Tesseract OCR cached under `data/research/azmemory_downloads/ocr/<node>/`) share too few words to be one text. Nothing has been changed for these sessions. Open both, decide what the session's message should be, and write it in the last column. The choices are:

- `keep`: leave the Session Laws file as it is.
- `replace`: use the item in its place.
- `item first`: the item's message first, then the Session Laws' messages. This is how 2009 was settled.
- `other`: anything else, in words.

A decision is carried out in `message_pdf.MERGE`.

Words are counted the same way for both texts (letters only, lower case), and "shared" is the length of their longest common subsequence. The figures in the earlier report used the scans' hidden text layers. These use Tesseract's reading of the items, which is fuller; the two sets of figures agree to within 4 points.

| # | year | session | Session Laws file | Arizona Memory item | words (file / item) | shared (% of file / % of item) | what each seems to be | decision |
|---|---:|---|---|---|---|---|---|---|
| G1 | 1957 | 23rd-legislature-1st-regular-session | `ars/1957/23rd-legislature-1st-regular-session/governor-message.md`, session-laws pp. 60-64 | [129809](https://azmemory.azlibrary.gov/nodes/view/129809), 9 pp. | 1,955 / 3,869 | 62 (3% / 2%) | The file is the "BUDGET MESSAGE". The item is the Senate Journal of Monday, January 14, 1957, which prints "THE GOVERNOR'S MESSAGE", the opening address. Two different messages, so `item first` looks likely. | |
| G2 | 1981 | 35th-legislature-1st-regular-session | `ars/1981/35th-legislature-1st-regular-session/governor-message.md`, session-laws pp. 33-37, dated January 12 1981 | [129831](https://azmemory.azlibrary.gov/nodes/view/129831), 30 pp. | 1,651 / 6,460 | 179 (11% / 3%) | The file is the "Opening Message" as the volume prints it. The item is the printed booklet "Opening Message to the Thirty-fifth Arizona Legislature", with a table of contents and sections by subject (human resources, health and so on). It is four times longer and reads as the written program, not the speech. | |
| G3 | 1983 | 36th-legislature-1st-regular-session | `ars/1983/36th-legislature-1st-regular-session/governor-message.md`, session-laws pp. 31-36, dated January 10 1983 | [129833](https://azmemory.azlibrary.gov/nodes/view/129833), 21 pp. | 2,092 / 8,646 | 600 (29% / 7%) | The file is the "Opening Message". The item is the booklet "Opening Message to the 36th Legislature, First Regular Session", whose contents run from the Arizona economy to the 1982-83 and 1983-84 budgets. | |
| G4 | 1984 | 36th-legislature-2nd-regular-session | `ars/1984/36th-legislature-2nd-regular-session/governor-message.md`, session-laws pp. 39-44, dated January 9 1984; two messages ("STATE OF THE STATE", "OPENING MESSAGE") | [129834](https://azmemory.azlibrary.gov/nodes/view/129834), 23 pp. | 2,485 / 8,879 | 576 (23% / 6%) | The item is the "Opening Message" booklet, with a covering letter on the Office of the Governor's letterhead. | |
| G5 | 1985 | 37th-legislature-1st-regular-session | `ars/1985/37th-legislature-1st-regular-session/governor-message.md`, session-laws pp. 33-37, dated January 14 1985 | [129835](https://azmemory.azlibrary.gov/nodes/view/129835), 39 pp. | 1,817 / 12,867 | 302 (17% / 2%) | The item is the "Opening Message" booklet of January 14, 1985 (a lithograph on its cover, a covering letter), seven times longer. | |
| G6 | 1986 | 37th-legislature-2nd-regular-session | `ars/1986/37th-legislature-2nd-regular-session/governor-message.md`, session-laws pp. 35-43, dated January 13 1986 | [129836](https://azmemory.azlibrary.gov/nodes/view/129836), 51 pp. | 3,896 / 15,582 | 370 (9% / 2%) | The item is the booklet "State of the State, Governor Bruce Babbitt, January 1986" (a painting on its cover, a covering letter of January 13), four times longer. | |
