# Building the data

This is the operator's guide to the pipeline that builds the azlex archive
and index. To use the MCP server with published data, see the
[README](../README.md).

The pipeline archives the Arizona Revised Statutes (ARS), and the historical Arizona
codes that preceded them, as one Markdown file per section under

```
ars/<year>/<session>/title-<N>/chapter-<N>/article-<N>/<section>.md
```

Three sources feed the archive; each is independent and resumable. The parsers
also write into the archive from about twenty further inputs under
`data/research/` (journals, bill pages, canvasses, financial reports, OCR caches),
which are not in the repository: some are crawled, some downloaded by hand in a
browser, some read on a GPU machine. The index build then reads the archive and
six inputs beside it (sessions, district figures, candidate filings, the State
Library's legislators, vision-model readings, reviewed corrections), and names
each of those six it lacks (`azlex_tools.index.missing_inputs`). A clean
checkout runs the tests but cannot rebuild the release without them.

The district figures (`data/districts/districts.jsonl`) are not in the
repository either: the Independent Redistricting Commission states no licence
for its figures. Fetch the maps (`scripts/spiders/irc_districts.py` and
`scripts/spiders/census_tiger_districts.py` into `data/research/districts/`),
then `uv run python -m azlex_tools.elections.districts` writes the file.

| Source | What it gives | How it is fetched |
|---|---|---|
| azleg.gov | The current compilation (one per year; the site keeps no history) | Scrapy spider `ars_live`, 1 request every 120 s as its robots.txt asks |
| Wayback Machine | HTML snapshots of earlier compilations, 1997–present, coverage varies by year | Scrapy spider `ars_wayback`, driven by the CDX index |
| Arizona Memory Project | Scanned PDFs: Session Laws 1912–present and the 1887/1901/1913/1928/1939 codes | Downloaded in your own browser; `azlex-ingest` converts the PDFs |

## Setup

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh    # once (or: brew install uv)
uv sync                    # creates .venv with Scrapy, PyMuPDF, pytest
uv run pytest              # parser/render tests over saved fixtures
```

The crawlers' User-Agent carries the project's contact address (`AZLEX_CONTACT` in `azlex/settings.py`); a fork sets
its own before a crawl.

## 1. Current compilation (azleg.gov)

Smoke test on one title, faster than the production delay:

```bash
uv run scrapy crawl ars_live -a titles=1 -s CLOSESPIDER_ITEMCOUNT=5 -s JOBDIR=state/smoke
uv run azlex-render
```

Production run (25,157 sections at 120 s ≈ 35 days). It can be stopped
with Ctrl-C and restarted with the same command; the scheduler state lives
in `JOBDIR` and every response is kept in the HTTP cache, so nothing is
fetched twice:

```bash
nohup uv run scrapy crawl ars_live -s JOBDIR=state/ars_live > ars_live.log 2>&1 &
uv run azlex-render        # any time, builds/refreshes ars/ from the feeds
```

Progress: `grep -c '"kind": "section"' data/feeds/ars_live.jsonl`, or the
Scrapy stats block in the log (`azlex/sections_listed`, `item_scraped_count`).

`azlex-render` only adds and updates files; it never deletes. If a crawl
was wrong and re-run, remove the affected `ars/<year>` directory (and the
spider's feed under `data/feeds/`) before rendering again. The HTTP cache
can stay: it is keyed by URL and only saves requests.

Alternate texts of one section (listed by azleg.gov as e.g. "13-1204; Version 2")
are kept as separate files, `13-1204.md` and `13-1204.v2.md`, with
`version` in the front matter.

## 2. Earlier compilations (Wayback Machine)

```bash
uv run scrapy crawl ars_wayback -a titles=1 -a years=2003-2004      # smoke
nohup uv run scrapy crawl ars_wayback -s JOBDIR=state/ars_wayback > ars_wayback.log 2>&1 &
uv run azlex-render
```

Captures are bucketed into compilation years: azleg.gov republishes each
September, so a capture before October is treated as the previous
session's compilation. For each (section, year) the capture nearest
1 January of the following year is used, and on modern pages the
`Creation Date` comment overrides the bucket (`year_heuristic` says which
rule applied). Each file records the exact capture timestamp
(`wayback_timestamp`) so it can be re-bucketed later. Per-year coverage is
whatever the archive holds: near complete for 1999–2003 and 2024 (2026 is being
crawled), partial elsewhere (from about 160 to 9,800 sections a year). Word-only captures (2007–2009) are skipped.

Workload: one CDX query per title per historical host, then one fetch per
distinct (section, year) capture. Title 1 has about 470 such captures
across 1996–2025; larger titles run into the low tens of thousands, all at
one request every 3 seconds against web.archive.org.

## 3. Historical codes and session laws (Arizona Memory Project)

`azmemory.azlibrary.gov` is behind a Cloudflare challenge and its
robots.txt disallows automated downloads, so nothing in this repo requests
it. Instead:

1. `data/azmemory/manifest.json` already lists the 279 Session Laws volumes
   (collected from `nodes/view/64` on 2026-10-16). To add the codification
   volumes, search the site in Chrome for "Revised Code of Arizona 1928",
   "Arizona Code 1939", "revised statutes of Arizona 1913", "Revised
   statutes of Arizona 1887", then paste `azlex_tools/ocr/azmemory_collect.js`
   into the DevTools console on each results page and merge the JSON it
   copies into the manifest.
2. Download each volume with the site's **Download** button and save it as
   `data/azmemory/pdf/<node_id>.pdf`.
3. Convert:

   ```bash
   uv run azlex-ingest data/azmemory/pdf --classify-only   # preview the target folders
   uv run azlex-ingest data/azmemory/pdf                   # embedded text layer only
   uv run azlex-ingest data/azmemory/pdf --ocr missing     # + local Tesseract on pages with no text layer
   uv run azlex-ingest data/azmemory/pdf --ocr all --only 277546,277547   # re-OCR whole volumes
   ```

`--ocr` needs a `tesseract` binary on `PATH` (Homebrew: `brew install
tesseract`). Pages are rendered at 300 dpi (`--dpi`), recognised with
`--lang eng --psm 3`, and the result is cached under
`data/azmemory/ocr/<node_id>/` so re-rendering the Markdown never repeats
the OCR; any cached page is reused in either `--ocr` mode. About 7 CPU
seconds per page; `--workers` defaults to the core count minus two. Ctrl-C is safe at any point: pages being
recognised are finished and cached, queued ones are dropped, and the same
command resumes from the cache. The
2020–2024 volumes ship with a defective embedded text layer and must be
re-OCR'd (`--ocr all`); for older volumes Tesseract is a modest improvement
over the embedded layer.

The OCR cache is portable: `data/azmemory/ocr/<node_id>/pNNNN.{txt,json}` is
all that another machine needs to produce. To split the work, give the
second machine the repository, the PDFs and the same Tesseract (5.3.x with
the `tessdata_fast` English model, which is what Homebrew and Ubuntu 24.04
ship) and run it with `--reverse`, so it works from the highest node id down
while the first machine works up; copy its cache directories back as they
finish (`rsync -a` into `data/azmemory/ocr/`) and whichever machine reaches
a volume second finds the pages cached and skips them. Keep the PDFs and the
cache on the WSL ext4 filesystem rather than `/mnt/c`, and use `--out` with a
scratch directory there, since the ingest also writes page files.

A second pass with Tesseract's larger `tessdata_best` English model fixes
most of the systematic garbles the fast model leaves ("anended", "jis
amended", 3 read as 8) at about 2.8 times the CPU. Download it once into a
directory the ingest can point at, together with Tesseract's config files:

```
mkdir -p data/tessdata
curl -L -o data/tessdata/eng.traineddata https://github.com/tesseract-ocr/tessdata_best/raw/main/eng.traineddata
cp -R "$(dirname "$(dirname "$(which tesseract)")")"/share/tessdata/configs data/tessdata/   # macOS/Homebrew
# Ubuntu: cp -R /usr/share/tesseract-ocr/5/tessdata/configs data/tessdata/
echo best > data/tessdata/MODEL
uv run azlex-ingest data/azmemory/pdf --ocr low-confidence --conf-below 93 --tessdata-dir data/tessdata
```

`--ocr low-confidence` reads again only the cached pages whose mean word
confidence is under `--conf-below` (and that the given model has not read
yet); `--ocr all --tessdata-dir data/tessdata` redoes everything. The
previous reading of a replaced page is kept once as `pNNNN.prev.*`, the new
word-level TSV as `pNNNN.tsv.gz`, and each page's `ocr_source` names the
model (`eng best` or `eng fast`).

From the 1978 volumes on the session laws are printed in bill form: new
language in capitals, deleted language struck through ("deletions by
strikeout" in the page footer). Tesseract reads struck words as garbage
("Inspeeters—shall—prevent") that would otherwise land in the section text,
so for those volumes (`--strikeouts auto`, the default; `on`/`off` force it)
the ingest finds the struck words on the page image, using the line geometry
in Tesseract's hOCR output, and leaves them out of `pNNNN.txt`; what was
dropped is kept as `pNNNN.struck.txt` and the sidecar records `strikeouts`
and `struck_words`. Pages cached before the pass existed get it from
`--ocr strikeouts`, which reads each such page again with the model that
read it (`--tessdata-dir data/tessdata` for the `best` pages); `--ocr all
--tessdata-dir data/tessdata` also redoes them, while a plain `--ocr all`
keeps every cached page. See
`azlex_tools/ocr/strikeout.py` for the test, and `scripts/ocr/strikeout_probe.py
20911:553` to see what it would drop from a page before trusting a re-OCR.

Each volume gets `pages/pNNNN.md` (one file per PDF page: the raw text of
the embedded layer or of the Tesseract pass, with `ocr_source` and, for
Tesseract pages, a mean word `ocr_confidence`) and `sections/…`, a heuristic
split by the volume's own numbering, marked `heuristic: true`. For the split
the page text is cleaned first (`azlex_tools/ocr/textclean.py`): running heads
and page numbers are stripped, hard-wrapped lines are re-flowed into
paragraphs, end-of-line hyphenation is repaired using the system word list,
and table-of-contents dot leaders are collapsed. Session-law layout:

```
sections/chapter-12/chapter.md              # the act's heading and preamble (the whole act when it has no sections)
sections/chapter-12/section-1.md
sections/chapter-12/section-2-p0092.md      # a second "Sec. 2" in the same chapter: page suffix, both kept
sections/chapter-36/subchapter-xix/…        # roman (or small arabic) chapters inside an act that re-enacts a code
sections/chapter-64/article-5/section-1.md  # code-style acts restart section numbering under each ARTICLE
sections/hcr-2001/section-1.md              # memorials and resolutions after the acts (HCR, SCR, HM, SM, HJM …)
sections/ballot-300-301/chapter.md          # initiative and referendum measures, by official ballot number
```

Session-law chapters are numbered sequentially, so a heading far out of
sequence is treated as text (a wrapped cross-reference or an ARS chapter the
act inserts), and one within edit distance one of the expected number is
repaired (`chapter_raw` keeps the heading as OCR read it). Sections are
sequence-checked the same way: a `Sec. n` that continues the act's numbering
starts a file; one that restarts or jumps is the heading of a statute quoted
inside the act ("… is amended to read: Sec. 1. …"), a citation ("Sec. 3,
Chapter 49, S. L. 1921") or OCR damage, and stays in the current file,
unless the next heading continues from it, in which case both are real and
the first is split out after the fact. A restart right after an enacting
clause means the OCR lost a `CHAPTER n` line; the chapter is numbered from
the sequence and marked `chapter_inferred: true` (`article_inferred` is the
same for articles). The `-pNNNN` duplicates that remain are mostly
multi-section statutes quoted in full inside an act. Session laws are
the acts as passed, not a compilation. Multi-volume sessions keep their
volume number and chapter range in the folder name
(`session-laws-volume-2-chapters-136-to-end`); the two pairs of duplicate
catalog entries (1933 and 1944) get the node id appended instead.

## Output format

```markdown
---
section: "13-1101"
title: 13
title_name: "Criminal Code"
chapter: "11"
chapter_name: "Homicide"
article: "1"
article_name: "General Provisions"
compilation_year: 2026
session: "57th Legislature, 2nd Regular Session"
source: "live"
source_url: "https://www.azleg.gov/ars/13/01101.htm"
wayback_timestamp: null
structure_source: "live"
fetched_at: "2026-10-17T03:12:44Z"
sha256: "…"
---

# 13-1101. Definitions

In this chapter, unless the context otherwise requires:

1. "Adequate provocation" means …
```

One source paragraph becomes one Markdown paragraph; the statute's own
"A. / 1. / (a)" enumeration is kept verbatim so diffs between years stay
faithful. Every title directory has a `README.md` index and every
compilation has a title table with archived-vs-listed counts.

## Layout

```
azlex/            Scrapy project: settings, items, pipelines, parsers/, spiders/
azlex_tools/      grouped by source (ADR 0015); at the top: index (Markdown → SQLite), render (feeds →
                  Markdown), release, status, sessions_data, frontmatter, textkeys, safepath
  ocr/            azmemory_ingest (PDF → Markdown), the OCR cache, textclean
  session_laws/   acts (act parser), act tables, summaries, Council's files
  journals/       the Senate and House journals and the Arizona Memory journals: floor votes, rosters,
                  sponsors, committee minutes
  bill_status/    azleg.gov's bill pages: status, versions, amendments, fiscal notes, fact sheets
  people/         rosters, persons, committees, parties, the State Library's legislators
  elections/      canvasses, ballot measures, candidate filings, district maps
  governor/       the governor's messages, vetoes and veto letters
  finance/        appropriations (AFR) and the Executive Budget
azlex_mcp/        MCP server (server.py) and its query layer (store.py)
skills/           agent skill describing how to use the server honestly
web/              the browser app (a Node MCP client; ADR 0012)
bench/            the question benchmark: questions, runner and scorer
scripts/ (spiders/, vlm/, release-day scripts, and helper folders)
docs/adr/         architecture decision records
data/sessions.yaml  hand-curated session dates (convened, sine die, general effective date)
tests/            pytest suite with saved HTML fixtures and real act fixtures
data/feeds/       append-only JSONL item feeds (gitignored)
data/raw/         Scrapy HTTP cache = permanent raw-bytes archive (gitignored)
state/            JOBDIR per spider for pause/resume (gitignored)
ars/              the archive (source of truth)
dist/             built SQLite index and manifest (gitignored)
```

## 4. Index and MCP server

The Markdown tree is the source of truth; `uv run azlex-index` rebuilds
`dist/azlex.sqlite` from it in about twenty minutes (ADR 0005). The index
holds every compiled section version (body zlib-compressed), per-year and
per-title completeness from the compilation READMEs, the sessions table,
every session-law act with its bill number, signature date and effective
date, the ARS sections each act amends, adds, repeals or renumbers
(`azlex_tools/session_laws/acts.py`, with a parser-recall figure per session), and FTS5
tables over the newest text of each section and over act units from 1997
on. The build prints its counts, the sessions with recall under 90% and
the file size.

`uv run azlex-mcp --db dist/azlex.sqlite` serves it over stdio (ADR 0008);
`.mcp.json.example` shows the Claude Code configuration. The tools are
listed in the [README](../README.md#tools). Every result is
`{result, coverage, caveats}`; the caveat codes are fixed and explained in
`skills/azlex-statutes/references/caveats.md`. The agent skill in
`skills/azlex-statutes/` tells an agent when to use the tools and how to
cite and hedge (ADR 0003, ADR 0009). `scripts/build_dist.sh` produces the
release artifact (`dist/azlex.sqlite` and `dist/MANIFEST.json`; the manifest's `git_sha` and `git_dirty` speak of
the code, and its `inputs` give the sha256 of the four inputs read from outside git: the districts, the candidate
filings, the State Library's legislators and the reviewed corrections. The largest inputs, the Markdown archive
`ars/`, the OCR cache and `data/research/`, are read but neither hashed nor checked: two builds from the same commit
may differ there), and
`scripts/stage_release.sh <tag> [build folder]` collects the files a release of the data
repository ships from a named build (default `dist/`; ADR 0006; see `.claude/skills/azlex-release` and
`docs/release-checklist.md`), its skill zip written by `scripts/skill_zip.py`.

Two kinds of agent material live here (ADR 0011). Pipeline agents in
`.claude/agents/` (`split-reviewer`, `split-fixer`, `act-parser-triage`,
`crawl-monitor`) and pipeline skills in `.claude/skills/`
(`azlex-resplit-rebuild`, `azlex-ocr-experiment`, `azlex-new-session`,
`azlex-release`, `azlex-council-sources`, `azlex-sources`, `azlex-vlm-reread`,
`gpu-vlm-runner`) are for working on this codebase: they encode the probe,
diagnose, patch, re-split and regression-check loop and the operational
runbooks, with `scripts/diagnostics/probe_split.py`, `scripts/diagnostics/gap_diag.py` and
`scripts/ocr/ocr_experiment.py` as their tools. The four added skills:
`azlex-council-sources` refreshes and checks Legislative Council's reference
files on azleg.gov and the act-parser reconciliation built on them;
`azlex-sources` holds the access rules for every host and data source;
`azlex-vlm-reread` sends hard session-law pages to the GPU worker for second
readings by vision models, used only where two readers agree; and
`gpu-vlm-runner` is the worker's side of that, running a re-read job on the
page list it is sent. The consumer skill in
`skills/azlex-statutes/` is for agents answering questions from the data;
its source keeps a coverage template, and each release renders a filled-in
copy to `dist/skill/` that travels with the artifact.

Effective dates (ADR 0007): the session's general effective date comes from
`data/sessions.yaml` (printed in the volume, else sine die plus 91 days);
an `Emergency` section makes an act effective on the governor's signature;
`Effective date`, `Delayed repeal`, `Retroactivity` and `Conditional
enactment` sections scoped to named act sections become per-change
overrides; conditional and unparsed clauses are marked `uncertain`.

## Caveats

- The online ARS is maintained for legislative drafting; the official
  version is published by Thomson Reuters (azleg.gov disclaimer).
- Wayback coverage gaps are real gaps; the per-title README marks sections
  that were listed but not archived.
- OCR quality in the scanned volumes is moderate; the page files are the
  source of truth and the section split is best effort. A chapter whose
  heading is not printed (1912 chapter 1) or not recognised ends up in the
  previous chapter or at the `sections/` root.
