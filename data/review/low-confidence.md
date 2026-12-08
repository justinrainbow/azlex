# Low-confidence statute changes to check (2026-11-09)

Each row is one change the act parser read with low confidence: the act, its section, what it does, the A.R.S. (or older code) number as read, and why the parser doubts it. Open the volume at the page and write what the page says in the last column. Best is the sentence as printed, as in row 2 ("Section 41-3023.11, Arizona Revised Statutes, is repealed."): it gives the action and the full section number, and anything else the page shows. At least give the section number; 'not a change' where the page shows none.
Answered rows move to `reviewed.md` once checked (`scripts/review_move.py`) (numbers kept), as do rows Legislative Council's table already settles. Rows 1956 on come first (the A.R.S. era). `hint`: which of two readings exists in the statutes the index holds, and what the two vision models (GLM-OCR, DeepSeek-OCR-2) read for the section: a guide to the spot, not an answer; check it against the page before writing it in the last column (a hint marked "may be another act" does not match our OCR of this act).

| # | year | chapter (session if special) | act sec. | action | section as read | why in doubt | hint | volume page | page says |
|---:|---:|---:|---:|---|---|---|---|---|---|
