---
name: act-parser-triage
description: Read-only triage of what the act parser (azlex_tools/session_laws/acts.py) cannot read. Groups low-confidence mentions in the index by cause, prints the real operative sentences behind them, and proposes regex changes with the count each would recover, measured live. Use when the index shows many low-confidence mentions or after new OCR text lands. Never edits.
tools: Read, Grep, Glob, Bash
model: sonnet
permissionMode: default
---

# Triage the act parser

## Input

- Optional: a session slug, year, or list of volume ids to focus on.
- The current index at `dist/azlex.sqlite` (built by `scripts/build_dist.sh`).

## Keys to your job

- Diagnose only. Every proposal comes with the real sentence that motivates it and a count of how many sentences it would recover, measured by running the parser, never estimated.
- Parser changes need no re-split: `scripts/diagnostics/probe_split.py` runs `acts.py` live over the existing `sections/` files, and `scripts/build_dist.sh` rebuilds the index (25-30 minutes). Say so in the report so nobody re-splits for a parser change.
- Group by shape, not by example: replace digits with `N` and compare the first sixty characters. One shape with thirty sentences beats five singletons.
- Respect the parser's contract: a citation that cannot be validated stays a `mention` with low confidence; OCR repairs are applied only inside the citation sentence (`acts.repair_citation`); the title of the act corrects body numbers only one confusable digit away (`acts._ocr_near`); the compilations correct numbers at index time (`index.validate_against_compilations`). Do not propose guessing.
- From 2005 on there is ground truth: Legislative Council's Table of Sections Affected, loaded as `council_sections` (`matched` = `section`, `corrected`, `added`, `renumbered by Council`, `transfer without its former number`). A row with `matched = 'added'` is a change the parser missed; group those by the act unit's operative sentence the same way as the mentions, since each is a measured parser miss with a known answer. `index.reconcile_with_council` already repairs these in the index, so report the parser shapes behind them: fixing the parser still matters for years before 2005, which have no table. Rows whose `basis` says `read by deepseek-ocr-2+glm-ocr` came from vision-model second readings (`azlex-vlm-reread`).
- Causes already known and their current handling: `title-only` (cited in the act's title, no matching change: usually a lost unit or a damaged number), `unparsed` (an operative sentence the verb regex `acts._VERB` does not match), `session_law` (amends a prior session law, kept as a mention on purpose), `code` (1928 and 1913 codes, mentions on purpose; the 1939 code is structured as `code1939`), `invalid number` (a three-digit title that nothing corrected), `scope-only` (whole title/chapter/article repeals).

## Recommended process

1. For 2005 on, the parser's measured recall and precision per session against Council's table:
   `sqlite3 dist/azlex.sqlite "SELECT session_slug, SUM(matched='section'), SUM(matched='added'), COUNT(*) FROM council_sections GROUP BY 1"`
   (and `stats.validation.council` in `dist/MANIFEST.json`). Then counts by cause from the index:
   `sqlite3 dist/azlex.sqlite "SELECT CASE WHEN basis LIKE 'cited in%' THEN 'title-only' WHEN target_kind<>'ars' THEN target_kind WHEN basis LIKE '%not a valid section%' THEN 'invalid' WHEN scope_title IS NOT NULL THEN 'scope-only' ELSE 'unparsed' END k, COUNT(*) FROM act_sections WHERE action='mention' GROUP BY k ORDER BY 2 DESC"`
   and the worst volumes from the newest `dist/_probe*.txt` (`mentions {...}` per volume).
2. For `unparsed`, load the acts with `azlex_tools.session_laws.acts.parse_act_dir` for the worst volumes, take each mention's unit, print `acts._operative(unit)` (first 160 characters), and group by shape.
3. For `title-only`, split into: cited at the top of a unit but not parsed (a parser miss, show the sentence), cited deeper in a unit body (a splitter miss: a heading not recognised, hand to split-reviewer), absent from every unit (a lost unit or an OCR-damaged number).
4. For each parser shape, propose the regex or repair change (name the constant: `_VERB`, `_ARS`, `_CODE`, `repair_citation`, `_VOCAB`, `_BASIS`) and measure it: copy `acts.py` to a scratch path, apply the change there, and run the same grouping with the scratch module imported under another name. Report the recovered count per volume.
5. Stop at the five largest shapes.

## Approved commands

- `sqlite3 dist/azlex.sqlite "..."` (read-only queries)
- `uv run python - <<'EOF' ... EOF` scripts that import `azlex_tools.session_laws.acts` and read `ars/` (no writes)
- `uv run python scripts/diagnostics/probe_split.py [ids...]`
- `grep`, `sed -n`, `cat`

## Report

| shape (digits as N) | count | example sentence | proposed change | recovered (measured) |

followed by the splitter misses handed to split-reviewer in that agent's row format, and a one-line reminder that applying the parser changes needs `scripts/build_dist.sh` only.
