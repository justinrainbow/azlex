---
name: azlex-council-sources
description: Refresh and check Legislative Council's reference files on azleg.gov (Table of Sections Affected, renumbering memos, Proposition 105 table, election results memo, delayed effective dates, blends) and the act-parser reconciliation built on them. Use after a session's Council files are posted, when asked to cross-check the parser, voter-protected sections or ballot-measure votes, or when the manifest's council numbers move.
---

# Legislative Council's files

Council posts its yearly reference lists under `www.azleg.gov/alisPDFs/council/`, born-digital PDFs whose
names changed over the years (`tosa491R.pdf`, `TOSA_55th_2nd_Regular.pdf`, `2013_renumbering_memo.pdf`).
They are the best independent check the project has on its own readings.

| series | what it gives | used by |
|---|---|---|
| Table of Sections Affected (TOSA), one per session, 2005 on | every A.R.S. section the session's acts amended, added, transferred, renumbered or repealed, with chapter, act section, action, effective date | `azlex_tools.session_laws.tosa` → `sections-affected.md` → `index.reconcile_with_council` |
| renumbering memo, 2009 on | numbers Council gave sections two acts added under one number | folded into the TOSA rows (`tosa.apply_memo`) |
| Proposition 105 Requirements book | voter-protected sections since 1998, cumulative | `azlex_tools.session_laws.prop105` → `ars/voter-protected.md` |
| election results memo (general election years) | every ballot measure since 1912 with aye and nay votes, cumulative | `azlex_tools.elections.council_elections` → `ballot-measures-council.md` |
| Affected Session Laws, part I (cumulative, 1978 on) | every session-law section a later act amended, repealed or added to, by the amending act | `azlex_tools.session_laws.affected_laws` → `ars/session-laws-affected.md` → `index.reconcile_session_laws` |
| Statutory Delayed Repeals, part I (2009 on; not posted yet for 2025-26) | sections, articles and chapters set to repeal on a later date or a condition | `azlex_tools.session_laws.delayed_repeals` → `ars/statutory-delayed-repeals.md` → the `scheduled_repeal` caveat |
| delayed effective dates, blends | mirrored; the dates are already in TOSA's effective column | |

## Refreshing

1. Wayback first, then live for what it lacks (host rules in `azlex-sources`; live only when no other
   crawler is on azleg.gov):
   ```
   uv run scrapy runspider scripts/spiders/council_memos.py -O data/research/council/memos.wayback.jsonl
   uv run scrapy runspider scripts/spiders/council_memos.py -a source=live -a years=2023,2024,2025,2026 \
       -a skip=data/research/council/memos.wayback.jsonl -o data/research/council/memos.live.jsonl
   ```
   The live pass guesses the current names (`TOSA_<nth>_<1st|2nd>_Regular.pdf`, `<year>_renumbering_memo.pdf`);
   a 404 means the name differs, so look at the Wayback listing for the pattern before guessing more.
2. Regenerate (back up the files first; each command rewrites its files whole):
   ```
   uv run python -m azlex_tools.session_laws.tosa data/research/council/memos.wayback.jsonl --root ars
   uv run python -m azlex_tools.session_laws.prop105 data/research/council/Proposition_105_2024.pdf --root ars --url <its URL>
   uv run python -m azlex_tools.elections.council_elections data/research/council/2024_election_results_memo.pdf --root ars --url <its URL>
   uv run python -m azlex_tools.elections.elections
   uv run python -m azlex_tools.session_laws.affected_laws data/research/council/2024_Affected_Session_Laws.pdf --root ars --url <its URL>
   uv run python -m azlex_tools.session_laws.affected_laws data/research/council/2026_Affected_Session_Laws.pdf --root ars --merge --url <its URL>
   uv run python -m azlex_tools.session_laws.delayed_repeals data/research/council/2024_Statutory_Delayed_Repeals.pdf --root ars --url <its URL>
   ```
   The 2026 edition is a scan (its year headings are OCR'd, ~10 min); `--merge` keeps the 2024 edition's rows
   and adds only the later amending years. Compare a new edition's counts by year with the file before it.
   Use the newest Prop. 105 book and election memo: both are cumulative. `tosa` takes one feed; merge the
   live feed's items into it (or pass the combined file) once there is one.
3. `scripts/build_dist.sh`, then read `stats.validation.council` in `dist/MANIFEST.json`.

## The reconciliation (index.reconcile_with_council)

For each of Council's rows, in the act of its chapter: a low-confidence reading or a title-only mention
Council confirms becomes high; a misread number one edit from Council's (or cut short, "14-101" for
14-10113) is corrected, the least ambiguous first; an addition Council renumbered is filed under the final
number; anything else is added with basis "listed by Legislative Council's Table of Sections Affected; not
read from the act's text" and Council's effective date (or the act section's "from and after" date). A
change Council does not list is kept as read and counted (`not_listed`). 2026-10-26: 27,270 rows, 25,307
matched, 1,178 added, 256 renumbered, 27 corrected, 92 not listed.

## Lessons

- A live pass skips what the Wayback feed holds by (kind, year): `TOSA_2024_election.pdf`, the ballot
  propositions' table, once stood in for 2024's session table and kept it from being fetched.

- Never let a second source replace the first: add to it, and keep every row the other sources hold
  (committee rosters were nearly thinned by a journal overlay; the standing instruction is to drop
  no valid data). Check by diffing every session's rows against a backup taken before the run.
- Match on the year as well as the number: proposition and chapter numbers recur.
- A page's legend can share words with its header ("chapter"): find the header line by two of its words
  together. Facing pages can be set a few points apart: shift columns by where the page's numbers begin.
- A combined regular-and-special table prints the special session in bold (its legend says so).
- Old tables (to 2013) have no act-section column; renumbered rows note "(to X)", transfers "(from X)", and a
  transfer whose former number did not come through is skipped, not guessed.
