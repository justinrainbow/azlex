# Bill files: vision sample s1 (2026-11-25)

There are 215 pages from 195 Arizona Memory bill files (collection 73):
- 20 of each page kind the reader queues for vision in 1971-75;
- 74 pages from eleven years between 1976 and 1996, taken by the reader's page kinds, since its vision rules queue nothing after 1975.

The page lists are data/research/vlm_full/bill_files_sample_s1.tsv and bill_files_sample_s1_strata.tsv (year, kind). Both readers ran on the GPU worker with the usual settings (300 dpi grayscale, whole page): GLM-OCR 215/215 at 4.6 s a page, DeepSeek-OCR-2 215 at 4.4 s a page.

## Agreement between the two readers, by kind (median word F1 / number-and-date F1)

| kind | words | numbers | verdict |
|---|---:|---:|---|
| 1976+ conference report | .95 | 1.00 | typed; the OCR already reads it |
| 1976+ veto | .97 | .93 | typed |
| 1976+ bill first page | .91 | .91 | typed |
| conference report (1971-75) | .96 | .86 | typed |
| floor amendment (1971-75) | .94 | .86 | typed |
| typed reprint (margin note) | .95 | .74 | usable where both agree |
| 1976+ floor amendment | .93 | .78 | mostly typed |
| floor amendment sheet | .87 | .65 | numbers and page/line references agree; handwritten dates unreliable from either reader |
| jacket status form | .90 | .65 | reliable where both readers have text; GLM drops half (below) |
| text layer unreadable | .86 | .52 | mixed |
| 1976+ other | .80 | .51 | unknown forms; look before any batch |
| House record (handwritten) | .82 | .48 | two readers plus the index, as in 1971; about a third of pages fail agreement |

## Reader failures behind the low number scores

- **GLM crops a block as an image** ("![Image 0-0](imgs/cropped_page0_idx0.jpg)") with no text, on 43 pages: jacket status form 10/20, House record 7/20, 1976+ other 6/20, 1976+ floor amendment 5/19. On the 1971-75 forms the lost block is the typed header and all the handwriting.
- **DeepSeek counting loops**: 6 pages hit max_tokens, and 22 more have a run of 20 or more consecutive integers past 60. The real text usually follows the run, so strip the run and keep the page.
- **Floor amendment sheet dates**: GLM tends to read the year without the day. DeepSeek adds a leading "7" or invents a year, e.g. 306585 p10 "7 4 1977", 306665 p8 "7 11 1924", 303380 p6 "7 3/8 1922", where the page is 1971-72. Take these dates from the journals.
- **House record**: many pages agree date for date (301229, 305812, 301391, 299685, 304987). Some don't (299411, 300657, 299450); on those, DeepSeek invents modern years such as "2/24/2023" and its days drift.

## Work this calls for

1. Test GLM with no image cropping on the 43 pages, before any large batch. Sent to the GPU worker 2026-11-25.
2. Then run the jacket status forms (739 pages) and the House records (1,838, batch b2) with the fixed GLM setting.
3. Reader changes:
   - strip DeepSeek's counting runs;
   - keep floor amendment sheets' numbers and references, not their dates;
   - add vision rules for 1976+ forms once their "other" pages are looked at.
4. Skip the vision readers for the typed kinds: the OCR suffices.

## The crop test (43 pages), and the decision

- **What was tested:** GLM-OCR SDK 0.1.5 can't turn its layout step off; "pipeline.enable_layout" is in the help text only. Two variants were tested on the GPU worker:
  - **nocrop**: map "chart" and "image" from skip to text in pipeline.layout.label_task_mapping, and rebuild the .txt from the .json, because the SDK's markdown builder drops regions labelled image;
  - **whole page**: the full render sent to the same server, with the SDK's prompt and generation settings and no layout step.
- **Results on the 43 pages:**
  - Mean word F1 against DeepSeek went from .78 to .84 (nocrop) and .87 (whole page); number F1 from .56 to .62 and .65.
  - Nocrop recovers the 1971-75 jackets' typed status box; whole page recovers the typed header above the form, which the layout never detects.
- **On 40 House records from b1, layout against whole page:**
  - header found 26 to 38 of 40;
  - handwritten dates read 115 to 180;
  - median number F1 against DeepSeek .31 to .60;
  - 4.6 s a page instead of 10.3.
- **Decided 2026-11-25:**
  - House records (b1 redone, b2) with whole-page GLM.
  - Jacket status forms (j1, 740 pages) with both nocrop and whole page.
  - DeepSeek as before.
- **The 1976+ cover pages carry the bill's outcome**, which the 1976+ vision rules should read. Examples: 282524 p1 "1980 HOUSE BILL 2148 - HELD IN COMMITTEES"; 282617 p1 "... SIGNED BY GOVERNOR CHAPTER 181 FINAL VERSION - SENATE ENGROSSED HOUSE BILL".
