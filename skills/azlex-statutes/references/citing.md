# Citing from azlex results

Cite what the result actually is: a capture of a compilation, or an act as
printed in the Session Laws. Carry the `source_url` through.

## Ready-made citations

Results carry a full citation to their source; give it, or its URL, with
the answer:

- statute text: `versions[].capture.citation` (the azleg.gov page, or the
  Wayback capture of it, with its date);
- an act: `citation` from `get_act` (its legal citation, then the Session
  Laws volume, PDF pages and Arizona Memory item);
- vetoes, governor's messages, ballot measures and rosters: `citations`, one
  per volume with the pages.

The short forms below are for prose; the ready-made citation is the
reference. `coverage()` lists the main collections under `sources`.
Older index files may lack these fields: build the reference from
`source_url` and the pages instead.

## Statute text

`A.R.S. § 13-3601 (2003 compilation, Wayback capture 2003-10-13), <source_url>`

- The year is `coverage.chosen_compilation_year`, the capture is
  `coverage.capture.wayback_timestamp` (or `fetched_at` for `source: live`).
- Quote subsections by their own labels ("subsection A, paragraph 2").
- If `multiple_versions` applied, add "version 2".
- Never write "as of <date>" for a date later than the capture unless no
  `snapshot_gap` caveat was returned.

## Acts

`Laws 2023, ch. 130, § 24 (H.B. 2689), approved May 11, 2023, effective Jan. 1, 2024 (from and after Dec. 31, 2023; for §§ 4, 5, 13, 14, 19, 20), <source_url>`

- `subject` is the title's "relating to" clause; in prose, "Laws 2023, ch. 130, relating to <subject>".
- `chapter` and `bill` come from `get_act`; `signed_date` is the governor's
  approval; `effective_date` is the act's default, and a change's own
  `eff_date` overrides it for that section.
- `applies_from` is a retroactive date ("retroactive to December 31, 1982"): on the act for the
  whole act, on a change (and its history event) for that section. The change still took effect
  on its `effective` date; write "effective <date>, retroactive to <applies_from>".
- `without_signature` = 1: the bill became law without the governor's signature (Ariz. Const. art. 5,
  sec. 7). It has no `signed_date`; write "became law without signature" in place of "approved".
- A special-session act names its session: `Laws 1990, 3rd S.S., ch. 7`. Regular and special
  sessions each number from chapter 1, so `get_act(1990, chapter=7)` raises `ambiguous`.
- For resolutions and memorials use the unit id: `S.C.R. 1001 (2023)`;
  for ballot measures the proposition or ballot numbers in `chapter`.
- Give the PDF page range (`page_first`–`page_last`) when quoting OCR text.
- `~~…~~` in act text is wording the bill struck (`struck_text`). Quote
  only what is outside the tildes as the act's text. To say what was
  deleted, describe it ("struck 'thirty days'") and point to the page or
  the earlier snapshot.
- `++…++` in act text is wording the bill added (`added_text`, underline
  years 1978–82 and 1990–95). It is part of the act: quote it without the
  pluses; say "added" only as "marked as added", and check the page.

## Uncertainty language

- No snapshot for the year asked: "The archive has no text of § X for 2012;
  the nearest earlier snapshot is 2010 and these acts changed it afterwards: …"
- Conditional or unparsed effective date: "Effective date depends on a
  condition: '<clause>'."
- Sessions without acts indexed: "Changes made in <sessions> are not yet in
  the index."
- Low-confidence mention: "The act's title cites § X but the operative
  section was not identified; see the act text."
