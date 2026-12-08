---
name: azlex-resplit-rebuild
description: Runbook for regenerating the session-law section trees from the OCR cache and rebuilding the SQLite release artifact. Use after a splitter rule change ("re-split", "rebuild the index", "rebuild the artifact", "run the probe"), after new OCR lands, or when asked to refresh dist/.
---

# Re-split and rebuild

The Markdown tree under `ars/` is the source of truth and the SQLite index
is rebuilt from it (ADR 0005). Session-law `sections/` trees are derived
from the OCR cache in `data/azmemory/ocr/` and must be regenerated whenever
`azlex_tools/ocr/azmemory_ingest.py` or `azlex_tools/ocr/textclean.py` changes.

## Which form you need

| change | what to run |
|---|---|
| `azlex_tools/session_laws/acts.py` or `azlex_tools/index.py` only | `scripts/build_dist.sh` (about 20 minutes with the default `--workers`; `phase_seconds` in the stats says where the time went). No re-split: the index runs the parser over the existing `sections/` files. |
| splitter or textclean rule | re-split the affected volumes (or all), probe, then `scripts/build_dist.sh` |
| new or re-OCR'd volume | `azlex-ingest ... --only <ids>` for those volumes, probe, rebuild |
| compilation feeds changed (crawls) | `uv run azlex-render`, then `scripts/build_dist.sh` |
| a session file's source changed | regenerate that file (table below), then `scripts/build_dist.sh` |

## Session files made from other sources

The build only reads `ars/`. These files are written by their own commands and must be regenerated
when their inputs change. Each writes its file whole, so back up the files first (copy them to the
scratchpad) and diff after, as these steps rewrite rather than append:

| file | command |
|---|---|
| `table-of-acts.md` (about 1972-1980) | `python -m azlex_tools.session_laws.act_tables --year-from 1970 --year-to 1985` (reads the front-matter table again with `tesseract --psm 6`, cached as `pNNNN.psm6.txt`) |
| `members.md` of the 1912-1921 legislatures (`source: journal`) | `python -m azlex_tools.journals.journal_rosters` (the journals in `data/research/journals_early/pdf/` and their vision readings; never overwrites a Session Laws roster) |
| `session-laws-chaptered-azleg/` | `python -m azlex_tools.session_laws.legtext <feeds> --year Y --session <slug>` |
| `vetoes-azleg.md`, `vetoes.md` | `python -m azlex_tools.governor.govlettr --session <dir> <feeds>`; `python -m azlex_tools.governor.vetoes --year Y` |
| `ballot-measures-canvass.md` | `python -m azlex_tools.elections.sos_canvass <pdf> --election ... --url ... --session <dir>` |
| `ballot-measures-council.md` | `python -m azlex_tools.elections.council_elections <memo pdf> --root ars --url ...` |
| `ballot-measures.md` | `python -m azlex_tools.elections.elections` (the volume's reading, then the canvass, then Council's memo) |
| `sections-affected.md` | `python -m azlex_tools.session_laws.tosa data/research/council/memos.wayback.jsonl --root ars` |
| `ars/voter-protected.md` | `python -m azlex_tools.session_laws.prop105 <book pdf> --root ars --url ...` |
| `committees.md` (2005-2026) | `python -m azlex_tools.people.committees --member-pages data/research/wayback/member_committees.jsonl data/research/commoncrawl/member_committees.jsonl --journals data/research/journals --joint data/research/joint_committees` (the JLBC's and JCCR's members; leave `--joint` out and their seats are dropped) |
| `committee-votes.md` | `python -m azlex_tools.journals.committee_minutes data/research/committee_minutes` (reads the minutes into `committee_votes.jsonl`), then the same with `--write ars`; needs the minutes PDFs under `data/research/committee_minutes/pdf` and each session's `committees.md` for committee names. `scripts/build_dist.sh` does not regenerate it: a reader change is lost at the next build unless this is run first |

The committees command reads a session's existing `committees.md` as its starting point where member
pages do not reach (2007-2016), so a second run on its own output compounds a mistake: run it from
restored backups when its rules change, and check that no session lost seats.

## Iterating on elections, districts or bill versions (minutes, not an hour)

These parts write only their own tables, so a built index can take a new copy of just them:

```
uv run python -m azlex_tools.elections.canvass_results --mend data/research/sos/canvass_results.jsonl --out /tmp/.../mended.jsonl  # ~2 min
# diff against the installed canvass_results_mended.jsonl (lost / lost checked rows), back up, install, then
uv run python -m azlex_tools.elections.canvass_results --write data/research/sos/canvass_results_mended.jsonl
uv run azlex-index --refresh elections            # also: districts, bill_versions; ~20 s, most of it copying the db
# bill versions: re-read the Wayback bill texts (a parse cache in data/research/legtext/parse_cache.jsonl: ~15 s
# with nothing new, ~12 min from cold), check no (session, bill, version) is dropped, install, write, refresh
uv run python -m azlex_tools.bill_status.bill_texts data/research/legtext --no-text > /tmp/.../versions.jsonl
uv run pytest -q -m "not slow"                    # ~45 s; the Tesseract tests (-m slow, ~4 min) before a commit
```

`meta.refreshed` records each refresh. A release, or any change to acts, compilations, rosters, ballot measures or the
people phase's other tables, is still a full `scripts/build_dist.sh` (~38 min: acts 23, compilations 8, validation 5).

## Full cycle (about an hour on the Mac)

```
find ars -type d -name sections -path '*session-laws*' -exec rm -rf {} +
uv run azlex-ingest data/azmemory/pdf --ocr missing > dist/_resplit_$(date +%Y%m%d%H%M).log 2>&1
uv run python scripts/diagnostics/probe_split.py > dist/_probe_$(date +%Y%m%d%H%M).txt 2>&1
scripts/build_dist.sh
```

Run it in the background with `nohup bash -c '...' &` or as a background
task; the re-split alone takes about 55 minutes (279 volumes), the probe
about 8, the build 25-30.

## One volume

```
rm -rf ars/<year>/<session>/<volume>/sections
uv run azlex-ingest data/azmemory/pdf --ocr missing --only <node_id>
uv run python scripts/diagnostics/probe_split.py -v <node_id>
```

`scripts/ocr/cached_volumes.py --not-split` lists volumes whose cache is
complete but that have no `sections/` tree (after a full re-split only the
front-matter-only special-session pamphlets remain, and their README says so).
`scripts/ocr/cached_volumes.py --stale` lists volumes whose cache holds a page
re-read after their tree was written, which is the set to re-split after a
best-model re-OCR lands; `--dirs` prints directories instead of ids:

```
for d in $(uv run python scripts/ocr/cached_volumes.py --stale --dirs); do rm -rf "ars/$d/sections"; done
uv run azlex-ingest data/azmemory/pdf --ocr missing --only $(uv run python scripts/ocr/cached_volumes.py --stale | tr ' ' ',')
```

(Run the `--only` list before the `rm`, or save it: a volume with no tree is
stale by definition, so the order above also works.)

## Strikeout pass (1978 on)

Volumes from 1978 on print deleted language struck through. The ingest
drops struck words from `pNNNN.txt` (kept in `pNNNN.struck.txt`; the sidecar
records `strikeouts: <VERSION>` and `struck_words`). Pages cached before the
pass, or with an older `VERSION` of `azlex_tools/ocr/strikeout.py`, get it from

```
uv run azlex-ingest data/azmemory/pdf --ocr strikeouts --tessdata-dir data/tessdata [--only ...]
```

which re-reads each such page with the model that first read it (run it on
the WSL box; about 11 h for every volume from 1978 on). A plain `--ocr missing` re-split never re-reads
cached pages. Check the detector on a page before trusting a run with
`uv run python scripts/ocr/strikeout_probe.py <node>:<page>`; the must-not-flag
regression pages are listed in the azlex-ocr-experiment skill.

## Gotchas learned the hard way

- The ingest never deletes stale section files. Forgetting the `rm -rf`
  leaves yesterday's files next to today's and the probe lies.
- `--ocr missing` reads the cache and runs OCR only for pages with no cache
  entry; on a complete cache it runs no OCR at all. `--ocr all` would redo
  everything (days).
- The user's shell is zsh: `for n in $VAR` does not word-split. Use
  `$(cat file)` or an array, or pass a comma-separated list to `--only`.
- Compare the new probe's `TOTAL` line and per-volume `found`/`gaps`/`dups`
  with the previous probe before declaring success. A rule that fixes one
  volume and shifts another by one chapter is a regression. The
  `split-reviewer` agent does this diff.
- `scripts/build_dist.sh` writes `dist/azlex.sqlite`, `dist/MANIFEST.json`
  and the published consumer skill under `dist/skill/`; its validation
  step corrects cited section numbers against the compilations and reports
  `checked / corrected / unknown` in the manifest.
- Committing: commits are signed. If signing fails, ask the user to fix it
  and retry; do not switch to unsigned commits yourself. If the user has
  turned signing off, commit as configured and say the commit is unsigned.
- Another Claude session may be working in this checkout. Long runs that
  delete and rewrite `sections/` should be announced; use a worktree for
  code changes when told to.
