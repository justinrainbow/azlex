# Arizona Memory's AG-opinion OCR against azag.gov's copies, 2026-11-28

The same opinion appears in both sources for 1991 onward:
- **azag.gov:** the PDF's text layer, or Tesseract where the PDF had none (90 PDFs).
- **Arizona Memory node 41:** scans read by the Framework's Tesseract (batches 28b and 28c).

The two were matched by number (Arizona Memory's "Opinion 24-013" is azag.gov's I24-013). Each pair's words were then compared in order (difflib on lower-cased words), along with the A.R.S. sections each text cites.

## Result

- **Pairs compared:** 314 of the 326 numbers in both. The rest lacked a usable text on one side.
- **Word agreement:** median 0.984; 90% of pairs agree on at least 0.949 of their words; 7 pairs fall under 0.8.
- **A.R.S. cites:** of the sections azag.gov's text cites, the Arizona Memory reading finds a median of 100% (mean 98.4%, 275 pairs with cites).
- **By year:** the median is 0.98-0.99 in every year except 2002 and 2003 (0.89 each), years with fewer and fainter scans.

## The worst pairs are different documents, not misreadings

The four lowest pairs are I24-013 (0.18), I22-004 (0.22), I24-004 (0.33) and I24-010 (0.40). Each starts with the same heading in both sources, but the lengths differ widely: Arizona Memory's I24-013 holds 36,072 characters against azag.gov's 3,423, and I24-004 66,441 against 10,996. Arizona Memory's item likely includes the request letter or attachments, or azag.gov's PDF holds only the opinion's first part. I22-004 is marked "withdrawn" in Arizona Memory's title.

A low ratio here measures the two documents' content, not OCR quality. Before scoring, an import should align the opinion's own text (from the heading to the signature).

## What it says about the older scans

For typed opinions of the 1990s on, Tesseract's reading agrees with a clean copy on about 98% of words, and finds nearly every A.R.S. cite. That matches the Framework's mean word confidence there (88-93).

The 1933-55 carbon copies score far lower (mean 70-79; 41% of 1944-47 pages under 70), and they have no second copy to check against. Their 2,735 pages under confidence 70 are queued for the two vision readers on the GPU worker (item 8 of its queue). A reading enters the data only where both readers agree.
