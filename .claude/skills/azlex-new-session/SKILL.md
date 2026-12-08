---
name: azlex-new-session
description: Yearly maintenance path when a new Arizona Session Laws volume is published or a legislative session ends. Use when asked to add a session, ingest a new volume, update sessions.yaml, or refresh the compilation for the sections a session touched.
---

# Adding a session

A session ends months before its Session Laws volume is printed and scanned. Until then its acts, veto
letters and the like come from azleg.gov and other sources ("Before the volume", below); once the volume
is on the Arizona Memory Project, steps 1-5 ingest it and the volume's reading takes over.

## Before the volume (2025 and 2026 were done this way)

Host rules are in the `azlex-sources` skill: azleg.gov at 120 s and one crawler at a time, Wayback at
3 s. Check a session's chapters against a checklist, not by guessing: the Open States extract in
`data/research/openstates/chapters/<legislature>-<n>-regular.tsv` (bill, chapter, action, date).

1. **Session row.** Add it to `data/sessions.yaml` (`convened`, `sine_die`, `volumes: []`) with a
   `source_note` saying how many chapters are held ("acts from azleg.gov chaptered versions, 227 of 265
   chapters held so far"); update the count as fetches land.
2. **Acts.** `scripts/spiders/chaptered_laws.py` takes each chapter's latest Wayback capture, HTML or
   PDF (the PDFs are born-digital; `azlex_tools.session_laws.legtext.pdf_to_html` reads them), then the rest live:
   ```
   uv run scrapy runspider scripts/spiders/chaptered_laws.py -a session=57leg/1R \
       -a checklist=data/research/openstates/chapters/57th-1st-regular.tsv -O data/research/legtext/57leg-1R.wayback.jsonl
   uv run scrapy runspider scripts/spiders/chaptered_laws.py -a session=57leg/1R -a source=live \
       -a checklist=... -a skip=data/research/legtext/57leg-1R.wayback.jsonl -o data/research/legtext/57leg-1R.live.jsonl
   uv run python -m azlex_tools.session_laws.legtext data/research/legtext/57leg-1R.*.jsonl --year 2025 \
       --session 57th-legislature-1st-regular-session
   ```
   The acts land in `session-laws-chaptered-azleg/` and carry the `chaptered_version` caveat.
3. **Veto letters.** Same pattern with `scripts/spiders/veto_letters.py` (rows with action `V`); the
   letters are scans, so `uv run python -m azlex_tools.governor.govlettr --session <dir> <feeds>` reads them
   with Tesseract into `vetoes-azleg.md`, and `uv run python -m azlex_tools.governor.vetoes --year <year>` copies
   it to `vetoes.md` while no volume prints letters. A letter's bill is the one its file is named for
   (azleg.gov posts one letter under each bill it vetoes).
4. **Ballot measures** (a session after a general election): the Secretary of State's canvass PDF
   (apps.azsos.gov) through `azlex_tools.elections.sos_canvass`, then `azlex_tools.elections.council_elections` on
   Council's newest election results memo; see `azlex-council-sources`.
5. **Committees.** `scripts/spiders/journals.py` (the chambers' journals), then
   `uv run python -m azlex_tools.people.committees --member-pages <feeds> --journals data/research/journals`.
6. **Statutes.** Refetch the sections the session's acts touch (step 4 below) once the session's
   general effective date has passed, so the compilation shows the new text.
7. Rebuild (`scripts/build_dist.sh`), check `coverage(session=…)`, commit.

When the volume arrives, the chaptered tree stays: the index reads every `session-laws*` directory, so
check `get_act` for a chapter of the session afterwards and remove `session-laws-chaptered-azleg/` once
the volume's acts read as well.

## 1. The volume

- The Arizona Memory Project is behind a Cloudflare challenge and its
  robots file disallows automated downloads (ADR 0004). The PDF is
  downloaded in a human reviewer's own browser from
  `https://azmemory.azlibrary.gov/nodes/view/<node_id>` and saved as
  `data/azmemory/pdf/<node_id>.pdf`. Scrapy, curl and the browser tools
  never fetch it.
- Add the volume's catalog title to `data/azmemory/manifest.json`
  (`azlex_tools/ocr/azmemory_collect.js` collects titles from the collection
  page); `azlex-ingest --classify-only` shows how it will be classified and
  which `ars/<year>/<session>/<volume>` directory it gets.

## 2. The session record

Add a row to `data/sessions.yaml` from the volume's front page: `slug`
(the directory name), `year`, `legislature`, `session`, `convened`,
`sine_die`, `general_effective_date_printed` when the volume prints
"General effective date for nonemergency legislation", and the volume node
ids. The loader (`azlex_tools/sessions_data.py`) computes sine die plus 91
days when nothing is printed and validates the legislature number against
the year. `uv run pytest -q tests/test_sessions_data.py` checks the file.

## 3. Ingest, split, probe

```
uv run azlex-ingest data/azmemory/pdf --ocr all --only <node_id>
uv run python scripts/diagnostics/probe_split.py -v <node_id>
uv run python scripts/diagnostics/gap_diag.py <node_id>
```

`--ocr all` is right for a new volume: recent volumes' embedded text layers
are defective. Expect about 1 page/s on the Mac. Then hand the probe to the
`split-reviewer` agent if gaps or duplicates appear.

## 4. Refresh the compilation for the sections touched

Rather than a five-week full recrawl of azleg.gov, refetch only the
sections this session changed (ADR 0004):

```
scripts/build_dist.sh
sqlite3 dist/azlex.sqlite "SELECT DISTINCT section FROM act_sections s JOIN acts a ON a.id=s.act_id WHERE a.session_slug='<slug>' AND s.section IS NOT NULL AND s.action IN ('amend','add','renumber')" > dist/touched.txt
```

Feed that list to the live spider, which takes a section list with `-a only=`
(the title listings are still fetched; everything else is skipped), at the
120 second delay and only while no other crawler is on azleg.gov:

```
uv run scrapy crawl ars_live -a only=dist/touched.txt -s JOBDIR=state/ars_live_<slug> \
    -s HTTPCACHE_ENABLED=False -s LOG_FILE=data/research/ars_refresh/<slug>.log -s LOG_LEVEL=INFO
```

Watch the log for `OSError: [Errno 22]` from queuelib: the disk queue broke once (2026-10-26) and the
crawl crawled to a halt. Stop it with one Ctrl-C (or `kill -INT`), list the sections the feed
(`data/feeds/ars_live.jsonl`, field `section`) does not yet hold, and restart on those with a new
`JOBDIR`. Then `uv run azlex-render` and `scripts/build_dist.sh` again. A full crawl every few years remains the
check that nothing was missed.

## 5. Record

Update the coverage statement (the release copies it into the published
skill), mention the session in the README's coverage note if it changes the
horizon, and commit with the probe numbers in the message.
