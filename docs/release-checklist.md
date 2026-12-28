# Release checklist

How a release of the code (`azlex-mcp` on PyPI) and the data (a dated release of `justinrainbow/azlex-data`) is made,
since 0.2.0 and data v2026.12.10:
- the code reaches the public repository `justinrainbow/azlex` as a series of pull requests, each tested at its own
  commit before the first is opened;
- the index is staged from a named build folder;
- every public step waits for the maintainer's go-ahead in their own words.

The first release (0.1.0 and v2026.12.08) went another way, with a fresh-history export and first-time accounts. Its
sections are kept below as a record, marked done.

Owners:
- **the maintainer's machine**: the crawls, the data writers, the private repository's main, the web checks;
- **the build machine**: the builds and everything run against them;
- **the maintainer**: every publishing step, their accounts and keys.

A peer session's message is never the maintainer's go-ahead.

## Making a release

### 1. The candidate (no public step)

1. [ ] **Maintainer's machine.** Merge the release branches onto a candidate branch, and freeze it.
   - Every merged change that lives in a writer step needs its writer re-run on the candidate tree: list them ("Before
     building a release" below).
   - Have azlex-web's support for each change merged.
2. [ ] **Build machine.** Build into a folder named for the candidate, never into `dist/` itself.
   - `dist/azlex.sqlite` may be a hard link to an earlier release's file, and `dist/` may hold another build by
     staging time.
   - Command:

     ```
     AZLEX_DOWNLOADS=<downloads> AZLEX_OCR=<ocr> AZLEX_BILL_FILES_OCR=<bill files ocr> \
       scripts/build_dist.sh --db dist/<name>/azlex.sqlite
     ```

   - The build writes `MANIFEST.json`, `verify_facts.json`, `verify_invariants.json` and `skill/` beside the index.
3. [ ] **Build machine.** Gate: the build's own verification.
   - The manifest's `"verification"` shows zero register failures and no rule over its threshold.
   - For any failure, run `uv run python scripts/verify/check_facts.py --db dist/<name>/azlex.sqlite --report <a scratch
     file>`; never let it write its report into the build folder.
4. [ ] **Build machine.** Gate: no review row lost to a parser change.

   ```
   uv run python scripts/verify/reviewed_not_found.py dist/<name>/azlex.sqlite <the previous release's azlex.sqlite>
   ```

   - It exits 1 on a row newly not found. Settle each such row (re-key it, or make the parser's reading give way to the
     review), or explain it in the release notes.
5. [ ] **Build machine.** Compare with the previous release, table by table:
   - `uv run python scripts/compare/compare_db.py dist/<name>/azlex.sqlite <previous>`;
   - Open States and LegiScan (`scripts/compare/check_openstates_chapters.py`, `scripts/compare/compare_legiscan.py`;
     "Before building a release" below).
   - Since the sections table is filled in sorted order, rowids are comparable between builds of the same inputs.
6. [ ] **Build machine.** Gates on the real index, before the candidate is called final. Each exits 1 on a finding.
   - **Every tool with no arguments, and for every year and session:**

     ```
     uv run python scripts/verify/sweep_no_args.py --db dist/<name>/azlex.sqlite --each-year
     ```

   - **The exception sweep:**

     ```
     uv run python scripts/verify/sweep_exceptions.py --db dist/<name>/azlex.sqlite --out <scratch>/sweep.jsonl
     ```

     Read its slow-call lines. A tool over a second for an ordinary call is fixed, or named in the release notes'
     known limits and on the after-release list.
   - **The wheel as a user installs it:**

     ```
     uv run python scripts/smoke_wheel.py --db dist/<name>/azlex.sqlite
     ```

     It runs every tool once and the calls sent at once.
   - **The published code over the new index:** users who keep the current version and fetch the new data must not
     be broken.

     ```
     uv run python scripts/verify/sweep_no_args.py --db dist/<name>/azlex.sqlite --each-year \
         --server "uvx azlex-mcp==<the version on PyPI>"
     uv run python scripts/verify/sweep_exceptions.py --db dist/<name>/azlex.sqlite --scale 0.1 \
         --server "uvx azlex-mcp==<the version on PyPI>"
     ```

     The sweeps catch exceptions, not answers that are wrong. Nothing checks the package against the data: the
     manifest has no version field, the server opens any index, and `fetch-data` checks only the sha256, the size
     and the artifact's name. So also read the new index's changes for what the published code does with them:
     - **A session with no sine die.** The published code up to 0.2.0 reads a null sine die as a session that has
       ended on the day it convened. A roster filled from a fuller roster of the same legislature keeps only the
       members seated by that day. A special session that borrows a roster applies none of the seat changes the
       sources leave undated. And the session row is served without `sine_die_note`. While the index holds no
       acts and no roster for that session, only the note is missing. A data release that adds acts or a roster
       for a session that has not adjourned must say in its notes which package version it requires.
     - **A new column or table.** The published code ignores what it does not select. Check that no value it
       does select changes meaning.
     - Write the answer in the data release's notes: which package versions serve it as intended, and what an
       older version misses.

7. [ ] **Build machine.** From the build, on a branch for the candidate (as step 7 of the first release, below):
   - the floor-votes table: `uv run python scripts/review/floor_votes_before_1997.py dist/<name>/azlex.sqlite`;
   - the README's figures: `uv run python scripts/check_readme_figures.py dist/<name>/azlex.sqlite`;
   - the release notes' counts, re-measured by "Measurement notes for the release notes";
   - the scan for private details (below), over the candidate tree.
8. [ ] **Build machine.** Name the candidate final, and record what was released:
   - the code commit;
   - the index's sha256 and size;
   - the manifest's sha256;
   - the build's commit (the manifest's `git_sha`).

   They go in the release-day runbook. Keep the build folder until the release is out.

### 2. The pull-request series (no public step)

1. [ ] **Build machine.** Cut the candidate into a series of commits on the public main, one theme each.
   - Each commit's message is its PR's title, with no session, machine or branch names and no trailers.
   - The series' last tree is the candidate's:

     ```
     git diff --quiet <series tip> <candidate> && echo "series tip == candidate"
     git log --format='%h %s%n%b' <public main>..<series tip> | grep -ci 'co-authored-by\|claude-session'   # expect 0
     ```

2. [ ] **Build machine.** Gate: every CI step at every commit of the series, each in a clean checkout with its own
   real `.venv`.

   ```
   uv run python scripts/verify/check_series.py <public main> <series tip> --package --report <scratch>/series.json
   ```

   - It runs ruff, the format check, pytest on 3.13 and 3.11, basedpyright on the whole tree, and the package job's
     build and entry points.
   - It fails if basedpyright reports a path not found: without a real `.venv` it checks nothing and still says "0
     errors".
   - It prints one table, for the runbook.
3. [ ] **Maintainer's machine.** Gate: the web job at every commit, with its browser step.

   ```
   uv run python scripts/verify/check_series.py <public main> <series tip> --web
   ```

   It runs lint, the format check, typecheck, vitest, the build, and Playwright's e2e at desktop and phone widths. The
   web job runs on every PR whose paths it watches, which includes the server code.
4. [ ] **Build machine.** The version commit, on the candidate, held until the maintainer names the version.
   - The version goes in `pyproject.toml`, `uv.lock` (by `uv lock`), `server.json` (twice) and
     `.claude-plugin/plugin.json`.
   - The CHANGELOG's `[Unreleased]` entries move under the new version and its date.
   - Run `check_series.py <series tip> <version commit> --package`: its manifests step must print the new version.
5. [ ] **Build machine.** The release-day runbook: the frozen values (step 1.8), each PR's branch name, title and body,
   the series table, and the release notes for the data release and for the package.

### 3. Release day (each step public once done; the maintainer's go-ahead first)

1. [ ] **Maintainer.** SSH to GitHub and `gh auth status` on the machine that publishes; the commit identity checked
   (`git config user.name; git config user.email`, the address they publish under).
   - The public main is what the series starts from: `git fetch public main && git rev-parse public/main`.
   - If it moved, stop: the series must be re-cut.
2. [ ] **The PRs, one at a time.** For each series commit `S`, with branch `B` and title `T`:

   ```
   git fetch public main
   C=$(git commit-tree "$S^{tree}" -p public/main -m "$T")
   git diff --stat public/main $C | tail -1                    # this PR's change and nothing else
   git push public $C:refs/heads/$B
   gh pr create --repo justinrainbow/azlex --base main --head $B --title "$T" --body-file <its body>
   gh pr checks <number> --repo justinrainbow/azlex --watch    # test (3.11), test (3.13), typecheck, package, web
   gh pr merge <number> --repo justinrainbow/azlex --squash --match-head-commit $C --delete-branch   # go-ahead
   git fetch public main && git diff --quiet public/main $S && echo "public main == $S"
   ```

   A failed check: read it (`gh run view <id> --log-failed`) and do not merge. Only a flaky network step (the package
   job's schema download) is re-run (`gh run rerun <id> --failed`); anything else is new information, since every step
   passed at this tree in step 2.
3. [ ] **The version PR,** the same way, once the maintainer has confirmed the version. The package job prints
   `manifests ok, version <version>`.
4. [ ] **The data release** (before the package, so its CHANGELOG names a release that exists).
   1. Stage from the named build folder:

      ```
      scripts/stage_release.sh v<YYYY.MM.DD> dist/<name>
      ```

      - It refuses a build with failing facts or a rule over threshold, and a manifest fetch-data would refuse.
      - It hard-links the index, copies the manifest and any licence file it names, and writes the skill zip by
        `scripts/skill_zip.py`'s rule: files only, mode 0644, every entry dated the build's day. The same build
        gives the same zip.
      - If the skill's wording changes after staging, restage only the zip:
        `uv run python scripts/restage_skill.py dist/release/v<YYYY.MM.DD>`.
   2. The data repository's documents, from the candidate: `README.md`, `LICENSE`, `ACCURACY.md`,
      `RELEASE_NOTES.md` and `floor-votes-before-1997.md`, committed together in its root.
   3. Create the release, then check it:

      ```
      gh release create v<YYYY.MM.DD> --repo justinrainbow/azlex-data --title v<YYYY.MM.DD> \
          --notes-file <its notes> dist/release/v<YYYY.MM.DD>/*
      gh release view v<YYYY.MM.DD> --repo justinrainbow/azlex-data --json tagName,isLatest,assets
      ```

      Expect `isLatest` true, and each asset's size equal to the staged file's.
   4. fetch-data from a clean folder, with the new version's wheel (built from the version commit):
      - `azlex-mcp fetch-data --dir <empty folder>`;
      - the sha256 of the fetched index;
      - no `.part` file left.
5. [ ] **The package.**
   1. Publish a GitHub release of `justinrainbow/azlex` tagged `v<version>` at the public main:

      ```
      gh release create v<version> --repo justinrainbow/azlex --target <public main> --title "azlex-mcp <version>" \
          --notes-file <its notes>
      ```

      `.github/workflows/publish.yml` builds, checks and uploads by trusted publishing. The `pypi` environment may wait
      for the maintainer's approval.
   2. A failed run before its publish step is re-run from its page. Never re-tag a version PyPI already has.
   3. Check:
      - the PyPI page exists, and its source holds `mcp-name: ai.azlex/azlex`;
      - `uvx azlex-mcp==<version> --help` runs from a clean shell;
      - step 4.4 again, with `uvx azlex-mcp==<version>`.
6. [ ] **The MCP Registry.** The same run publishes `server.json` there: `publish.yml`'s `registry` job starts when the
   PyPI job has finished, checks that `server.json` names the tag's version, waits until PyPI serves that version with
   the mcp-name line, signs in as azlex.ai and publishes. The `mcp-registry` environment may wait for the maintainer's
   approval. Check the listing:

   ```
   curl -s 'https://registry.modelcontextprotocol.io/v0.1/servers/ai.azlex%2Fazlex/versions/latest'
   ```

   It should show this version with `"status": "active"`. A failed job is re-run from the run's page with "Re-run
   failed jobs", not "Re-run all jobs": PyPI refuses files it already has, so the PyPI job cannot run twice. If the
   PyPI job itself failed after PyPI took one of the two files, a re-run fails the same way: upload the other from
   the run's `dist` artifact by hand (`uv publish --check-url https://pypi.org/simple/ dist/*`), or take a new
   version. A version
   the registry already holds unchanged passes; one it holds with different contents, or marked deprecated, fails,
   and the remedy is a new version, not a second publish of the same one. A release marked as a pre-release, or a
   version that is not a plain x.y.z, is not sent to the registry. By hand, if the job cannot be used, from a checkout of the tag with the key
   from the maintainer's password store:

   ```
   export MCP_PRIVATE_KEY=<64 hex characters>
   mcp-publisher login dns --domain azlex.ai && mcp-publisher publish
   unset MCP_PRIVATE_KEY
   ```

   The TXT record and the environment's secret are already in place ("Before publishing the package", step 8, for a
   first-time setup).
7. [ ] **Yank the previous version, if the maintainer decides to:**
   - pypi.org → azlex-mcp → Manage → Releases → the version → Options → Yank;
   - give a reason a user can act on, such as "Concurrent tool calls can fail or answer wrongly; use 0.2.0.";
   - there is no command-line way to do it.

   A yanked version still installs when pinned exactly.
8. [ ] **Right after:**
   - the person-key snapshot of the index released:
     `uv run python scripts/people/person_keys_snapshot.py --db dist/release/v<YYYY.MM.DD>/azlex.sqlite --version
     <version>`, committed on a branch;
   - the writers' outputs installed on the maintainer's machine's live tree, if the build used ones made elsewhere;
   - merged branches and worktrees cleaned up;
   - the runbook's after-release items moved to "After the release" below.

### Gates from the release of 2026-12-10

What went wrong or nearly did, and the gate that now catches it:

| what happened | the gate | command |
|---|---|---|
| basedpyright run without a `.venv` printed "0 errors" having checked nothing; the reruns were withdrawn | fail on "not found"; a real `.venv` in each checkout | `scripts/verify/check_series.py` |
| 0.1.0's `get_ballot_measures()` stopped on an index holding a page as a bare number; the one smoke call per tool, with arguments, never reached it | every tool with no arguments, and for every year and session, on the real index | `scripts/verify/sweep_no_args.py --each-year` |
| `get_bill_file` took 3 s for a bill of 1969-1996, and `get_act` 2 s for some acts, in 0.1.0 and the candidate alike | the exception sweep's slow-call list, read before the candidate is final | `scripts/verify/sweep_exceptions.py` |
| the new index had to be checked against the code users already had | the sweeps with `--server "uvx azlex-mcp==<published>"` | step 1.6 |
| `dist/` held other builds on both machines, so staging was done by hand | `stage_release.sh <tag> <build folder>` | step 3.4 |
| the staged and restaged skill zips had two rules (folder entries or none), and the shipped zips neither script's | one writer, files only, reproducible; it gives v2026.12.10's zip byte for byte | `scripts/skill_zip.py` |
| a trial build's parser change silently stopped 11 review rows applying; it failed the facts only because one register fact named a lost row | the not-found list against the previous release's | `scripts/verify/reviewed_not_found.py` |
| branches that merged with no conflict gave a build that failed its facts | a build and its gates for every candidate, not only the last | steps 1.2-1.6 |
| the browser tests ran on the maintainer's machine only | the web job at every commit | `check_series.py --web` |
| two builds of the same inputs gave the sections table different rowids | the table filled in sorted order | (the index) |
| writer steps merged but not re-run reach no index | the standing gate | "Before building a release" |

## The first release (0.1.0 and data v2026.12.08): done

Kept as the record of how the first release was made and decided: the fresh-history export, the first data release,
the accounts set up once. A later release follows "Making a release" above. The open questions and known limits under
"Decisions for the release of 2026-11-25", "Verification", "Measurement notes" and "After the release" still apply.

### Blockers

- [x] **Code licence.** MIT (2026-10-24): `LICENSE`, `pyproject.toml`,
      `.claude-plugin/plugin.json` and the README. The `pipeline` extra's
      PyMuPDF is AGPL-3.0; the README says so.
- [x] **Maintainer's step.** **Data terms** (done: v2026.12.08 published under them). Licence chosen: CC0 1.0 (2026-10-24), set in
      `scripts/build_dist.sh` and the README; the data repository's own
      `LICENSE` (the CC0 1.0 legal code, from creativecommons.org) and a
      README are drafted in `docs/data-release/`, its Arizona Memory credit
      left open (the maintainer's wording). **At the final build.** `docs/data-release/floor-votes-before-1997.md` (each pre-1997
      journal's flagged share, under the 15% bar set 2026-11-22, 20% the day before) goes
      to the data repository with the README; regenerate it from the final build:
      `uv run python scripts/review/floor_votes_before_1997.py dist/azlex.sqlite` prints its summary line and the
      table's rows, to replace those in the file (the prose above them is kept by hand). A dry run (2026-11-18): `stage_release.sh` staged the
      current build, `azlex-mcp fetch-data --from` a local server fetched it
      byte for byte, and the wheel's server answered from the fetched copy. Still to decide what the release may contain:
  - [x] the Arizona Memory Project's terms for text OCR'd from its scans (decided 2026-11-25: publish, with the credit in the data README and each citation; no letter first).
        Checked 2026-10-23: all 279 Session Laws volumes (1912–2024) carry
        the rights statement "No Copyright – United States" (NoC-US), the
        library's view that they are public domain in the US; it makes no
        claim for other countries ([azmemory-rights.tsv](azmemory-rights.tsv)).
        The site's permissions policy defers to each item's statement; its
        footer asks users to contact the project before reuse if unsure.
        Decide whether to write to them anyway, and how to credit the
        library.
  - [x] pre-1997 effective dates, the governor's message text and the
        House and Senate staff summaries (Summary of Legislation): approved
        for publication 2026-10-28;
  - [x] the Open States terms for the 2025–2026 committee rosters: settled, as the index no longer holds them
        (checked 2026-11-18: 2025 and 2026 come from the journals and azleg.gov's member pages; Open States
        is a check only);
  - [x] whether the Markdown archive (`ars/`) is published as well as the
        index (decided 2026-11-25: the index only for this release; the archive may follow).
- [x] **Source material in this repository and its history.** Making the
      repository public publishes every past commit as well as the current
      tree. Checked 2026-10-23:
  - [x] `tests/fixtures/` (tracked now; decided 2026-11-25: kept, the scans being the same No Copyright – United States volumes): 80 split session-law files
        (Laws 1954, 1989 and 2023, about 200 KB), 27 PNG crops of Arizona
        Memory scans with hOCR and page text (`strikeout/`, `underline/`),
        and azleg.gov and Wayback pages (`live/`, `wayback/`). These fall
        under the same data-terms decision as the index. If the scans
        can't be published, replace them with synthetic fixtures *and*
        rewrite history.
  - [x] `ars/` (removed in 828fc82, still in history from b84400c): settled by the decision of 2026-11-16 to publish
        the code as a new repository from one squashed commit ("Publish the code with a fresh history" below), so no
        past commit is published. 127
        compilation files for title 1 (2003, 2004 and 2026), azleg.gov
        statute text only. No session-law or Arizona Memory text was ever
        committed under `ars/`.
      Removing anything from history means `git filter-repo` (then a force
      push and fresh clones), or publishing a fresh repository with a
      squashed history.
- [x] **Maintainer's step.** **First data release** in `justinrainbow/azlex-data` (done: v2026.12.08):
      `scripts/build_dist.sh` (with `AZLEX_DOWNLOADS` and `AZLEX_OCR` set to the
      downloads folder and its OCR, or `AZLEX_DRIVE` to the folder holding both;
      unset, it stops, since a build without them has no Arizona Memory AG
      opinions), `scripts/stage_release.sh <tag>`, then
      `gh release create` (see `.claude/skills/azlex-release`). The release's
      assets are only what `stage_release.sh` stages (the index, `MANIFEST.json`,
      the skill zip and any licence file the manifest names). Before creating the
      release, copy `docs/data-release/README.md`, `LICENSE`, `ACCURACY.md`,
      `RELEASE_NOTES.md` and `floor-votes-before-1997.md` (regenerated from the final
      build, as above) into the data repository's root together, and commit them there:
      the README links the others by relative path, so all five go in the same folder. The
      repository must be public for `azlex-mcp fetch-data` to download from
      it without credentials.
- [x] **Maintainer's step.** **Publish the code with a fresh history** (done: `justinrainbow/azlex`; decided 2026-11-16: a new repository from one squashed
      commit, not a rewrite of this one, whose history still holds private details removed at HEAD):

      ```
      git archive HEAD | tar -x -C <new folder>
      cd <new folder> && git init && git add -A && git commit -m "azlex <version>"
      ```

      Before the first push, set the new repository's commit identity to the maintainer's chosen public address (a
      GitHub noreply address is the usual choice), not the machine's default, which can carry a host name, and
      check it on the export commit: `git log --format='%an <%ae> / %cn <%ce>'`. Commit metadata is not covered by
      the scan for private details (step 7), which reads files only; amend the commit if the identity is wrong.

      Tried 2026-11-18 on 37274d14 (950 files, 12 MB): `uv sync` and the fast suite pass in the fresh tree
      (1,202 passed; 6 skipped, the docs checks that need a built `dist/`, as in CI). The tree was scanned for
      household and machine details, e-mail addresses and session names; one session name was reworded
      (37274d14), and two web design notes name a session (`web/.impeccable/critique/`). Then create the
      public repository, push, and check the CI run.

### The release of 2026-12-08 (v2026.12.08)

Decided 2026-11-28: the first release waits about a week, to take in more features and a more complete index.
- A build of 2026-11-27 (e4e66e86, staged as `dist/release/v2026.11.27`) stays as the fallback.
- A new final build replaces it once these are merged:
  - [x] Legislators: in v2026.12.06ab.
    - the session-scoped name matcher's links and joins (`azlex_tools/people/name_match.py`);
    - the State Library's member changes: 22, for the 43rd to 50th Legislatures (1997-2012), beside 36 from the
      journals on azleg.gov for the 49th to 57th (2009-2026);
    - person key aliases: 127, and an old person address resolves to the person's present one.
  - [x] the publicity pamphlets' measure text (`get_pamphlet`, Arizona Memory node 255744, labelled in copyright):
        decided 2026-11-29, the measure's own text and its sections' text ship as the law put to the voters;
        Council's analysis, the fiscal impact, the arguments, the ballot format and the Spanish pamphlets stay facts
        only (ADR 0004).
  - [x] the Attorney General opinions' text (Arizona Memory node 41, labelled in copyright): decided 2026-11-30,
        every opinion's full text ships, public domain under the government edicts doctrine (Georgia v.
        Public.Resource.Org, 590 U.S. 255 (2020)); `rights` keeps the source's label, `rights_basis` says why (ADR 0004).
  - [x] Attorney General opinions (`get_opinions`, azag.gov and Arizona Memory, 1894-2026) and scheduled repeals by date
    (`get_scheduled_repeals`): in v2026.12.06ab (12,127 opinions, 1894-2026; the repeals tool answers with Council's
    2026 list, 195 sections, and the sections printed only in the acts).
  - [x] Bills 1969-1996 from the Arizona Memory bill files: sponsors, outcomes and histories, as far as the readings settle:
    in v2026.12.06ab (26,938 bills, 74,696 sponsor rows, 142,802 history events).
  - [x] The 2027 session's bills as filed (58th Legislature, 1st Regular Session), from a daily azleg.gov run: in
    v2026.12.06ab (10 bills as of that build).
- Then the final build, in this order. Owners: the maintainer's machine (the crawls, the data writers, main), the
  build machine (the build and everything run against it) and the maintainer (every publishing step).
  1. [x] **Maintainer's machine.** Swap in the last crawl's results, rerun the data writers that need it, have
         azlex-web's support for each change merged, and merge every release branch onto main.
  2. [x] **Build machine.** Fetch that main and build: `scripts/build_dist.sh` with `AZLEX_DOWNLOADS` and `AZLEX_OCR`
         set (the release step above). First `rm dist/azlex.sqlite`: it may be a hard link to the last staged
         release's file (`stage_release.sh` links them, and links them again at step 8), and a build writing to the
         dist name would change that release.
  3. [x] **Build machine.** Gates: the build's own verification (`MANIFEST.json` `"verification"`: zero register
         failures, every rule at or under its threshold; see Verification below), and for any failure
         `uv run python scripts/verify/check_facts.py --report <a scratch file>`.
  4. [x] **Build machine.** Compare with the previous build, table by table:
         `uv run python scripts/compare/compare_db.py dist/azlex.sqlite <previous build>`; then Open States and
         LegiScan (`scripts/compare/check_openstates_chapters.py`, `scripts/compare/compare_legiscan.py`; below).
  5. [x] **Build machine.** Smoke test: `uv run python scripts/smoke_wheel.py` ("34 of 34 tools answered").
  6. [x] **Build machine.** The audits' errors this build fixes, on a branch for the maintainer's machine to merge
         (the after-build-marks branch, made on the rehearsal build v2026.12.07aj: rebase it onto the final main, rerun
         the commands below against the final build, and merge it only once that build holds the same two rows):
         `uv run python scripts/verify/import_audit.py --mark-fixed mc-2026-12-census-203-how` (Quelland's how, now
         "other") and `--mark-fixed-absent mc-2026-12-census-69-row` (Sechrist's 1965 Senate row, fixed by its
         absence: never `--mark-fixed`, whose register fact would name no row and fail the gate); then
         `uv run python scripts/verify/check_facts.py --report <a scratch file>` (no failure) and
         `uv run python scripts/verify/accuracy_report.py`.
  7. [x] **Build machine.** From the build: the floor-votes table (`uv run python
         scripts/review/floor_votes_before_1997.py dist/azlex.sqlite`, as above), the README's figures and data release
         (`uv run python scripts/check_readme_figures.py dist/azlex.sqlite`, below) and the scan for private details
         (below), on the same branch. Then re-measure what no script checks, on the built index: the data README's
         count of election rows read by a looser check (152 on v2026.12.07am: `election_results.read` ending in
         `-slip`, `-slip-witnessed` or `-loose`; 138 of 1974-1996, 14 of 2012-2024), and each count the release notes
         give, by the rules under "Measurement notes for the release notes" below; correct any that moved.
  8. [x] **Build machine.** Stage: `scripts/stage_release.sh v2026.12.08`.
         If the skill's wording changes after staging (the index frozen), restage only its zip:
         `uv run python scripts/restage_skill.py dist/release/v2026.12.08`, from a checkout of the main that holds
         the change, never `stage_release.sh` (it stages the whole folder again from `dist/`). It keeps the staged
         zip's coverage block, refuses to run unless `azlex.sqlite` matches `MANIFEST.json`, puts the old zip back
         if either file's sum moves, and prints the zip's new sha256: copy the zip to every staged copy and check
         the sum there.
  9. [x] **Maintainer.** Once the package is on PyPI and the data release is public, in the code repository's README:
         drop the "Status: pre-release" note and the section "From a checkout, before the first release" (both say
         the package and the data are not out yet). The other pre-release framings go at the same time: the
         CHANGELOG's "[Unreleased]" heading and its "Not yet released publicly" sentence become the 0.1.0 entry with
         the release date, and `RELEASE_NOTES.md` loses its "(draft)" title and its "for the notes of the first
         release" opening when it is copied to the data repository.
         The data repository release (its README, `LICENSE`, `ACCURACY.md`, `RELEASE_NOTES.md` and
         `floor-votes-before-1997.md` committed first, all five in its root so the README's links resolve; `gh release create v2026.12.08 --repo justinrainbow/azlex-data
         dist/release/v2026.12.08/*`), the fresh-history export of the code (above), the version bump and the
         changelog's move (below), PyPI and the MCP Registry.

- [x] **Build machine, step 7** (done for v2026.12.08; for every release since, step 1.7 above). The scan for private details, over the tree to be published:

      ```
      git grep -n -I -E '/Users/|/home/[a-z]|/Volumes/|/var/folders/|/private/tmp/|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.(com|net|org|edu|io)\b' -- . ':!uv.lock'
      git grep -n -I -i -E -f <the private patterns file> -- . ':!uv.lock'
      ```

      The first line finds home-directory, drive and temporary-folder paths and e-mail addresses; expected hits are
      only the placeholders in `web/server/paths.ts` and `web/tests/paths.test.ts`, the drive-name check in
      `tests/test_build_dist_inputs.py` and this command itself. The second reads a patterns file kept outside git, one extended regular
      expression per line: the maintainer's and household names, the machines' host names, the network's
      addresses, and every session name the machines' sessions carry (as the session list shows them). Never
      commit that file or write its patterns into a tracked file; expected hits: none.

## Decisions for the release of 2026-11-25

The decisions were the first release's; the list under "Still open" is the standing list of open questions.

Decided 2026-11-18:
- Arizona Memory Project: a credit line, no letter before release.
- The index only; the Markdown archive (`ars/`) stays local.
- `tests/fixtures/` published as it is (the scans' rights statement is No Copyright – United States).
- The final build waits for the 2026 crawl to finish, whenever that is (decided 2026-11-22: about 11/28, after
  3,576 sections left at 120 s a page on 11/22 15:51; the gap re-fetch below follows the crawl). Earlier plan (2026-11-19): 2026-11-27, after it (at 120 s a page the
  crawl ends about the morning of 11/27). The 102 sections it skipped in titles it had passed (12, 20, 23, 25, 29, 38;
  `data/research/refresh_sections_2026-11-19.txt`) are re-fetched first, before the full crawl resumes.
  On 2026-11-21, 09:06-11:14, an empty queue file left from 2026-11-05 (`requests.queue/.../1`, priority 1) made every
  request the crawl queued fail ("struct.error: unpack requires a buffer of 4 bytes"): 65 requests were lost, marked
  seen. The file was removed and the crawl resumed at 11:44 (state backed up first). When the crawl ends, list the
  sections it should hold and has not got, and re-fetch them the same way as the 102 (`-a only=`), before the build.

- `web/.impeccable/` (the design tool's files) is not part of the release: untracked and ignored.

Still open (the maintainer's, as of 2026-11-18):
- The new public repository's name: azlex (decided 2026-12-07, with azlex-data and the azlex.ai domain).
- Making `azlex-data` public (not yet).
- Registering `azlex-mcp` and `azlex` on PyPI, an account step for the maintainer (`azlex-mcp`: a pending trusted
  publisher, 2026-12-07; `azlex`: skipped for the first release, decided 2026-12-07, see the maintainer's step 3).
- The first release's version: 0.1.0, as `pyproject.toml` already has it (decided 2026-12-07; no bump).
- The plugin icon (in progress; optional, the directory check warns without one).
- A delayed repeal in a lettered clause that repeals a session-law section ("D. Laws 1990, chapter 343, section 5 is
  repealed on ...", 1992 ch. 70 sec. 2 D-J) gets no date: the clause reader dates only A.R.S. repeals. Ten rows in 1992
  ch. 70; not counted elsewhere. Likewise 2018 ch. 225 sec. 11 A's eight sections, "as amended by this act, are
  repealed on August 1, 2023 unless ...", hold no rows at all.
- Section histories, events of one date from two sessions: a session goes by its acts' latest approval, so where
  approvals interleave (a special session's acts approved July 2 and July 12, the regular session's July 10) every
  event of the special session goes after the regular session's, the July 2 act's too. 312 acts have no approval date
  and take their session's last day (sine die), which puts them after every dated act of a session that ended earlier.
- Section histories: an amendment riding on an add of the same act sorts by chapter number only against other acts'
  events of its day (5-555).
- 1990 ch. 166 sec. 2 (restating Laws 1989 ch. 280 sec. 6): the page (20914 p. 581, read by glm-ocr and
  deepseek-ocr-2 alike) lists 49-371, 49-372, 49-373, 49-375 to 49-379, 49-380 and 49-381 as repealed on January 1,
  2000, on the section's conditions; our OCR reads 49-373 and 49-378 as "19-" and 49-379 as "49 379", so those three are
  not read. The list leaves out 49-374 (the revolving fund) on purpose, which 1989 ch. 280's own repeal of the whole
  article loses once that is read. Needs a conditional form for review rows.
- Restated session-law repeals held back from this release (`index._RESTATED_CHECKED` reads three acts): the other
  restating acts' rows, read again before they are let in. A second reading found: 1994 ch. 189 sec. 21's 4-244.04 and
  1990 ch. 166 sec. 2's seven sections never took effect (1998 ch. 259 sec. 22 and 1991 ch. 8 sec. 1 repealed the
  restated laws first; the later-repeal check now drops them); 2012 ch. 343 sec. 18's 43-1164.04 is dropped as a
  misreading of 43-1164.01 though it is a real section (the garbled strike removes "43-"), and 43-1083.03 in that
  sentence is not read; the drop rules take one character off as a misreading where a restatement swaps one real
  number for its neighbour, treat a restatement that widens (a section to its chapter, an article to its title) as
  held, ignore the article in the section-row branch, miss ranges in the cancel check and read only the last later
  restatement, and replace an earlier restatement without asking whether its repeal had already happened (the group
  key ignores the cited chapter). Narrow these to exact matches, read the 196 held rows' laws for a later repeal of
  the restated section (does main mark those never took effect?), and decide whether a law-repealed row is dropped or
  kept and marked never took effect naming the repealing act. The later-repeal check has edges no current row reaches: an undated row is
  dropped by any later repeal however late, right for a pending conditional row but not for one that took effect on
  the act's day (1978 ch. 201's 13-602 and 13-603) or whose event already happened (the 1968 rows), so a non-conditional
  undated row should be bounded by the act's date; a repeal of a whole law (no section; 65 such rows in the index) never
  matches; the repealing act's own delayed or conditional date is not read; a repeal the same day as the date is kept.
  About 25 rows dropped as already held also meet the check (1985 ch. 231 sec. 4 against 1987 ch. 216 sec. 9; 2007 ch. 73
  sec. 3 against 2014 ch. 229 sec. 47; 2012 chs. 241 and 281 against 2013 ch. 168 sec. 6): the laws' own delayed repeals,
  which may never have taken effect. Tests to add: the lower bound, the undated branch and the own-section branch. Nits: 1986 ch. 415's date is lost to the OCR's "fron";
  1990 ch. 61's 3-526 to 3-526.08 take the act's day though still compiled; "This act does not become effective unless
  section 42-5010 ... is repealed by the voters" would read as a conditional repeal, and "is repealed only as to new
  applicants" as a plain one.
- A change that waits on an event and has no date of its own (`eff_kind` conditional, `eff_date` empty) shows its act's
  general effective date as `effective`, marked `uncertain` (the events view takes the act's date where the change has
  none). On v2026.12.08 that is 904 rows, among them 1970 ch. 159's adds of 41-1901 to 41-1904 (shown 1970-08-11; the
  act waits on an amendment of the constitution) and 1978 ch. 212's of 41-561 and 41-562 (shown 1978-09-03). Decide once,
  with the question of stated against general dates, whether such a change shows no date instead: it touches the web.
- 1974's S.C.R. 1010 (school district debt limits) is linked to Proposition 105 of the 1974 general, the number the
  1976 1st special session's reprint read; Council's memo has it as Proposition 103 (256,131 yes, 209,021 no). The
  reprint row read no votes, so it was linked by number only. Its `referred_as` gives no votes.
- Reused-number eras: an era note names chapters compared as text, so 1993 ch. 160 can be named while ch. 65 is listed
  first. An expiry is not taken as a removal by the era rule.
- Reused-number eras, diagnostic (scripts/diagnostics/two_adds.py): on v2026.12.08, 1,835 pairs of adds of one number by
  different acts with no counted removal between them, in 1,545 sections: 662 of one year (a session's acts adding the
  same section), 103 one or two years apart, 1,070 three or more. The long gaps are mostly a removal the index does
  not hold (41-1625: added 1969, added again 2022; 38-931 to 38-934: 1968 and 2020; 32-2701 to 32-2707: 1976 and
  2026) or a chapter or article re-enacted whole (2008 ch. 247's title 14 rows, 86; 1993 ch. 108's UCC article 3, 59).
  36-437: 1994 ch. 115 adds it, 2013 ch. 202 adds it again.
- 1986 ch. 128 sec. 8 repeals title 28, chapter 7, article 8 (28-1256's article), but the index also gives that
  repeal to 28-2201 to 28-2204, which were in chapter 17 (1977 ch. 26's transfer). It is marked never took effect, so
  no history changes; find why the scope lands outside its article.

- Never-took-effect blocks a second reading could not settle (dates or struck text the index does not hold): 1993
  ch. 135 sec. 8 (Council-only; moved by 1995 ch. 14; 1997 ch. 85); 1989 ch. 121 sec. 4 (46-139; 1992 ch. 155, 1995
  ch. 193; 1998 ch. 276); 1985 ch. 211 sec. 3 (6-140; 1987 ch. 106; 1989 1st S.S. ch. 1); 1983 ch. 176 sec. 4 (8-533;
  1984 ch. 185; 1986 ch. 205); 2002 ch. 161 sec. 9 (Council-only; 2006 ch. 159); 1993 6th S.S. ch. 1 sec. 53 (struck
  by 1996 ch. 152) and 1999 ch. 262 sec. 2 (struck by 2003 ch. 173). Read each moved date, or the struck text, from
  the page.
- 3-109 is compiled in title 3, chapter 1, article 1 but the index holds no add of it, so 1990 ch. 374 sec. 448's
  repeal of the article (review row 1370) does not reach it; find when it was enacted.
## Before publishing the package

The first release's publishing steps. Those that recur (the version, the GitHub release that publishes to PyPI, the
page check, the registry) are steps 2.4 and 3.3-3.7 of "Making a release"; the accounts and the environment are
set up once.

- [x] **Maintainer's step.** The first release is 0.1.0, already the version everywhere (decided 2026-12-07): no
      bump. For a later release: (the maintainer names the version; a machine can then make the change) Bump the version
      in every place together: `pyproject.toml`, `uv.lock` (by `uv lock`), `server.json` (top-level `version` and
      `packages[0].version`), `.claude-plugin/plugin.json`. CI checks they agree; then run `uv lock` and commit
      `uv.lock` (every CI job starts with `uv sync --locked`, which fails on a stale lock). `web/package.json` stays
      at `0.0.0` on purpose: the browser app is private and not published. Move the `Unreleased` changelog entries
      under the new version.
- [x] **Maintainer's steps: publishing, in this order** (done for 0.1.0, except as marked) (after the version bump above; each needs the one before it).
  1. [x] **The two repositories** (done: both public and filled). Both created 2026-12-07, public and empty: what is left is to fill them. Create
         `justinrainbow/azlex` from the fresh-history export ("Publish the code with
         a fresh history" above; push, check the CI run) and `justinrainbow/azlex-data` (its five documents and the
         release, "First data release" above). `server.json`'s `repository` and the README's links name
         `justinrainbow/azlex`; `azlex-mcp fetch-data` downloads from `justinrainbow/azlex-data`, which must be
         public.
  2. [x] **PyPI: the trusted publisher.** A pending trusted publisher for `azlex-mcp` (2026-12-07): owner
         `justinrainbow`, repository `azlex`, workflow `publish.yml`, environment `pypi`. A pending publisher does not
         reserve the name: if someone else registers `azlex-mcp` before the first publish, PyPI invalidates it. The
         first publish creates the project (docs.pypi.org/trusted-publishers/creating-a-project-through-oidc).
  3. [x] **PyPI: the plain name: skipped.** Skipped for the first release (decided 2026-12-07): a pending publisher does not
         reserve a name, and nothing here uploads a package called `azlex`; claiming it needs a placeholder package
         and a workflow of its own (on the post-release list). `azlex` (claimed so nobody squats it) needs its own PyPI
         entry: the publisher above covers `azlex-mcp` only. Both names were unclaimed on 2026-12-07.
  4. [x] **The GitHub environment `pypi`** (done: 0.1.0 was published through it). In `justinrainbow/azlex`'s settings (Settings → Environments), create
         `pypi`, optionally with required reviewers so each publish waits for an approval. Protect `v*` tags if wanted
         (PyPI's security model advises it for tag-triggered publishing).
  5. [ ] **Optional, first release only: a dry run on TestPyPI** (whether it ran is not recorded here) before the first real release. It is the only way to see the token
         exchange and the upload work before the real name is used; skip it if a failed first release, re-run
         after a fix, is acceptable. TestPyPI is a separate site with its own account: add a pending publisher
         there for `azlex-mcp` (owner `justinrainbow`, repository `azlex`, workflow `publish-testpypi.yml`,
         environment `testpypi`) and create the `testpypi` environment. On a temporary branch only, copy
         `publish.yml` to `publish-testpypi.yml` with three changes: trigger `on: push: branches: [<the
         temporary branch>]` instead of the release, drop the tag check and the checkout's `ref` (the built
         files are checked against `pyproject.toml`'s version instead of the tag), and in the publish job use
         environment `testpypi` and `uv publish --trusted-publishing always --publish-url
         https://test.pypi.org/legacy/`. Check the branch's commit identity as for the export (above), then
         push the branch under the exact name the workflow listens for (`git push <remote> <local
         name>:testpypi-dry-run`; a push under any other name runs nothing), watch the run, check the project
         page on test.pypi.org (its description carries the `mcp-name` line), then delete the branch and the
         TestPyPI publisher. The copy is never merged; a version uploaded to TestPyPI cannot be uploaded there
         again, so the branch sets a dev version (0.1.0.dev1 in `pyproject.toml`, `uv.lock`, `server.json` and
         `plugin.json`; .dev2 for a second run) and its workflow refuses any other: 0.1.0 is kept for the real
         release. Decided 2026-12-07: the dry run is wanted.
  6. [x] **Publish to PyPI by publishing a GitHub release** (done for 0.1.0; every release: step 3.5) of `justinrainbow/azlex` tagged `v` and the version
         (`v0.1.0`; data releases keep their date tags in `azlex-data`). `.github/workflows/publish.yml` refuses a date
         tag or a tag that is not `pyproject.toml`'s version, builds with `uv build`, checks the files' version and the
         README's `mcp-name` marker in the wheel's description, runs the wheel's `azlex-mcp --help`, and uploads by
         trusted publishing: no token, no manual upload. A failed run is re-run from its page. The sdist holds only
         the three packages (`azlex`, `azlex_tools`, `azlex_mcp`), `README.md`, `LICENSE`, `LICENSES/`,
         `CHANGELOG.md` and `pyproject.toml` (`[tool.hatch.build.targets.sdist]`, about 2.1 MB); a wheel built from it
         is identical to the one built from the checkout, apart from `RECORD` (checked 2026-12-07 on a3210bd6).
  7. [ ] **Check the PyPI page** (every release: step 3.5). The registry checks the package against `server.json`: the published description
         must hold the README's `<!-- mcp-name: ai.azlex/azlex -->` line (the page's source, as the comment is hidden),
         before the next step.
  8. [ ] **The MCP Registry, under the azlex.ai domain** (whether 0.1.0 was published to it is not recorded here; every
         release: step 3.6). The TXT record is live at the apex of azlex.ai and the key
         is in the maintainer's password store (2026-12-07): what is left is `login dns` and `publish` below, after
         step 7. The name `ai.azlex/azlex` is a domain namespace: the
         registry accepts it from whoever proves control of azlex.ai (`mcp-publisher login github` only grants
         `io.github.<user>/*` names). With DNS:

         ```
         brew install mcp-publisher openssl@3
         OPENSSL=/opt/homebrew/opt/openssl@3/bin/openssl   # macOS's own openssl (LibreSSL) cannot make Ed25519 keys
         $OPENSSL genpkey -algorithm Ed25519 -out key.pem
         echo "v=MCPv1; k=ed25519; p=$($OPENSSL pkey -in key.pem -pubout -outform DER | tail -c 32 | base64)"
         # add that line as a TXT record at the apex of azlex.ai, and wait until `dig +short TXT azlex.ai` shows it
         export MCP_PRIVATE_KEY=$($OPENSSL pkey -in key.pem -noout -text | grep -A3 'priv:' | tail -n +2 | tr -d ' :\n')
         mcp-publisher login dns --domain azlex.ai
         mcp-publisher publish                             # from the checkout, reads server.json
         ```

         `MCP_PRIVATE_KEY` is the key's 64 hex characters (`--private-key-file` takes them from a file instead). The
         private key (`key.pem` and its hex) never goes in a repository or a tracked file: keep it in the maintainer's
         password store, and delete the working copy. The HTTP alternative serves the same `v=MCPv1; k=ed25519; p=…`
         line at `https://azlex.ai/.well-known/mcp-registry-auth`, then `mcp-publisher login http --domain azlex.ai`.
         Checked 2026-12-07 against mcp-publisher 1.8.23: the `dns` and `http` methods, `--domain`, `MCP_PRIVATE_KEY`
         as 64 hex characters, the record's form, and the key commands (OpenSSL 3.5). The well-known path and the
         PyPI description check are the registry's own rules: confirm them in its documentation
         (modelcontextprotocol/registry: authentication, package types) when publishing.
  9. [ ] **The GitHub environment `mcp-registry`**, so the release run can publish to the registry by itself
         (`publish.yml`, job `registry`). In `justinrainbow/azlex`'s settings (Settings → Environments):
         - create `mcp-registry`;
         - add an **environment secret** `MCP_PRIVATE_KEY` (not a repository secret: only a job that names the
           environment can read it) holding the key's 64 hex characters from step 8, and nothing else: no PEM
           lines, no spaces, no line break at the end;
         - under "Deployment branches and tags" choose "Selected branches and tags", add a rule, set its ref type
           to **Tag** (the default is Branch, which would block every release run) and its pattern to `v*`; give
           the `pypi` environment the same rule;
         - optionally add the maintainer as a required reviewer, so each publish waits for a click; leave "Prevent
           self-review" off, or the maintainer cannot approve their own release.

         Until the secret exists the job stops with a message naming this step, after PyPI has the release, and the
         by-hand commands of step 3.6 still work. The key is never pasted into a workflow file, an issue or a log;
         replacing it means a new key pair, a new TXT record and a new secret.
- [ ] **Maintainer's step.** Optionally add an icon (`.claude-plugin/icon.png`, square PNG,
      512–2048 px) before submitting the plugin to the directory, and run
      `claude plugin validate --profile directory --strict .` on a fresh
      clone.
      Run 2026-12-07 on a fresh clone of `890e8b64` (Claude Code 2.1.337):
      plain and `--profile directory` validation pass; `--strict` fails only
      on the missing icon (`ICON_MISSING`). The validator says the directory
      takes the icon only the first time the plugin is saved or submitted,
      so add it before the first submission if it is wanted at all.

## Verification (ADR 0016)

Every build runs the checks (`scripts/build_dist.sh` calls `scripts/verify/verify_build.py`). It records them in
`MANIFEST.json` as `"verification"`, with `dist/verify_facts.json` and `dist/verify_invariants.json` beside it.
`scripts/stage_release.sh` refuses a build whose register facts fail, or with a consistency rule over its threshold
(`--allow-invariants` stages it anyway for a dry run, naming each rule it lets through).

By hand:

```
uv run python scripts/verify/check_facts.py          # the register against dist/azlex.sqlite
uv run python scripts/verify/invariants.py           # the consistency rules, each count against its threshold
uv run python scripts/verify/seed_facts.py           # add facts newly settled in data/review/ (new ids only)
uv run python scripts/verify/import_audit.py <findings.tsv>   # an audit's verdicts into data/verify/
uv run python scripts/verify/accuracy_report.py      # docs/data-release/ACCURACY.md from the audits
uv run pytest -m dist tests/test_verify.py           # the same register check as a test (AZLEX_DB=<db> for another build)
```

Release criteria. A build ships only when all three hold:

- [ ] **At the final build.** **Zero register failures.** Every row of `data/verify/facts.tsv` passes: no `fail`, no `unresolved` (a fact
      the build no longer holds), no `invalid`.
- [ ] **At the final build.** **Every consistency rule at or under its threshold.** A rule over its threshold is either fixed in the data,
      or explained and its threshold set to the count, with the explanation and date beside it in
      `scripts/verify/invariants.py`. A rule under its threshold has its threshold lowered.
- [ ] **At the final build.** **Every table or era with a high error rate is caveated.** This applies wherever the audited rate's Wilson 95%
      upper bound is over 5%. The caveat goes in the tools' output, or the stratum is named in
      `docs/data-release/ACCURACY.md`.
      Then:
  - [ ] **At the final build.** Regenerate `ACCURACY.md` from the final audits and ship it with the data README.
  - [ ] **At the final build.** Load each audit's findings with `import_audit.py` first.

First run, against the build of 2026-12-01 (`dbc16ee0` with uncommitted changes), on 2026-12-02:

- **Register.** 551 facts: 550 pass, 1 unresolved. The unresolved one is 2024 SB1162's adopted House Commerce
  amendment, `H.1162COMMERCE.DOCX.htm`. The file is held locally (fetched
  2026-12-01 15:59, before that build), but the build did not index it; check that the next build does, or
  find why not.
- **Consistency rules.** Five are over their threshold of 0. They are open findings to triage before 12/08; none
  has been fixed or explained yet:
  - `floor_vote_outside_session`: 144 roll calls dated outside their session's convening and sine die, in 16
    sessions. The clusters (23 on 1947-03-29, 28 dated 1979 under the 1980 2nd special session (34th Legislature), 22 in the 1983 1st special,
    16 on 1992-07-02, 23 on 1993-04-18) suggest either a session's dates are wrong or the votes are filed under the
    wrong session.
  - `chapter_gaps`: 89 chapter numbers missing, all in the 1913 2nd and 3rd special sessions. These are beyond
    the printed jumps already listed (24-50, 55-58 and 60-69 of the 2nd special). Volume 20954 needs a check on the
    page, to tell printed numbering from acts the splitter missed.
  - `floor_vote_passed_with_fewer_yes`: 11 roll calls marked passed with yes ≤ no.
    - 8 are committee-of-the-whole roll calls whose "passed" is the journal's word. That is likely the bill's
      outcome after a failed amendment vote.
    - 3 are counts misread by OCR, already flagged in the row's checks.
  - `act_bill_unique`: 6 bills enacted as two chapters in one session (1925-1955: 1931 1st special SB8, 1937 2nd
    special HB7, 1952 HB12 as ch. 3 and 55, 1954 HB24, 1955 SB128, 1925 HB28). The volume's appendix copies of 1954
    SB1 and HB1 are excluded.
  - `calendar_dates`: 5 floor votes dated on days that do not exist (1963-03-35, 1965-04-35, 1979-03-36).
- **Explained, threshold set to the count:**
  - `floor_vote_over_seats` (81, 2026-12-05 after the named-ayes fix; 94 earlier that day, 89 on 12-02): every one is already flagged in the row's own checks.
  - every `provenance_*` rule is 0 since 2026-12-04: introduced-text sponsors and the 1997-2003 bill status votes
    (an overview's counts cite the overview page) now carry their URL.

Earlier run, against v2026.12.06o (`bf761638`, clean), on 2026-12-06: 1,267 facts, all pass, none unresolved; no
consistency rule over its threshold (`floor_vote_outside_session`, `chapter_gaps`, `act_bill_unique` and
`calendar_dates` are 0; `floor_vote_passed_with_fewer_yes` 3 of 3, `floor_vote_over_seats` 81 of 81 and
`district_seats` 1 of 1, at their thresholds). The findings of the first run above are settled.

Latest register run, the rehearsal build v2026.12.07aj (main 3886e259) on 2026-12-07: 3,114 facts, 3,114 pass, none
fail, none unresolved (the renamed 1938 member change, "Vernon G. Davis", resolves); every rule at or under its
threshold. With step 6's two marks: 3,115 of 3,115.

## Before building a release

- A standing gate before the final build: list every merged change that lives in a writer step (a step that writes
  files the build reads: committees, canvass results, vetoes, rosters, committee votes and the others in the rebuild
  runbook's table), and confirm each writer was re-run on the build tree. `scripts/build_dist.sh` re-runs none of them,
  so such a change is otherwise merged and released without reaching the index (the committees' stand-in rule and the
  canvass write-ins of 2026-12-09).

- Do not rerun the member-changes writer (`azlex_tools.journals.member_changes`) before the release: the build reads
  `data/member_changes/journals.tsv` as tracked, and a rerun brings back the 1960 Senate row's "Mrs. Thelma Bollinger
  died" (fixed by hand in the tracked file), which the index would show as a disagreement beside C. Clyde Bollinger.

- The 1911-1990 election returns (`azlex_tools.elections.historical_canvass`, read into the untracked
  data/research/sos/canvass_historical/) are held out of the build until a second reading checks them (the user, 2026-11-23):
  the index loads them only with `AZLEX_HISTORICAL_CANVASS=1`. Before loading them, also fix the store's pre-1966 district caveat
  ("0 of 30 Senate and 0 of 30 House districts": before 1966 each county elected its own members).

- After the final build: `uv run python scripts/check_readme_figures.py dist/azlex.sqlite` prints the figures the
  README's "Coverage and caveats" should carry for that build (counts, the data release's tag from built_at's UTC
  date, roster sessions, the latest compilation, canvass sums) and exits 1 while any is missing: put them in the
  README before publishing.

- After the final build: `uv run python scripts/smoke_wheel.py` builds the wheel, installs it in a fresh environment
  without the `pipeline` extra and calls every MCP tool once against `dist/azlex.sqlite`. The script counts the tools
  from `azlex_mcp/server.py` itself and prints "N of N tools answered" (29 on 2026-11-22; 34 on main on 2026-12-06).

- [x] **At the final build.** Rebuild from a clean split (checked 2026-12-07, below; rerun at the final build). Checked 2026-10-23: a clean re-split of
      every volume from the OCR cache at 692e033 on a second machine gave
      the same 154,695 section files byte for byte, so `azlex-ingest
      --ocr missing` plus `scripts/build_dist.sh` reproduce the release
      from the cache. A machine whose cache is behind (the strikeout pass
      at version 7, not 9) gives different text from 1995 on; check the
      cache's `strikeouts` versions before building there.
      The build reads two caches, not one: the OCR cache
      (`data/azmemory/ocr/`) and, from 2026-10-24, the vision-model
      readings of hard pages (`data/azmemory/vlm/`, `azlex_tools.ocr.vlm`),
      which the build cannot regenerate (a Claude reading is not
      reproducible). Copy both to a second machine before comparing;
      `MANIFEST.json` lists the readings used (`second_readings`). On
      2026-10-24 the Mac and the GPU worker agreed on every section file and
      every session-law count with the OCR cache alone.
      Checked again 2026-12-07, at `b2979ef4` (no splitter change since):
      `azlex-ingest data/azmemory/pdf --manifest data/azmemory/manifest.json
      --ocr missing` over all 281 volumes on a second machine (a copy of the
      Mac's OCR cache, so no page was re-OCR'd), compared byte for byte with
      the `ars/` synced from the Mac over 277 volumes: 154,860 of 154,864
      shared section files identical, none only in the Mac's tree, five
      files apart. Known and left as they are for the release (no volume is
      re-split the night before): the Mac's files for 1968 ch. 127 sec. 2,
      1976 ch. 133 sec. 6, 1977 ch. 142 sec. 128 and 1979 ch. 139 sec. 14
      carry one frontmatter line more (`section_raw`, equal to the section;
      the bodies are identical), and the re-split writes a `chapter.md` for
      1964 (26th Legislature, 2nd Regular Session) ch. 1 (inferred, page 83)
      that the Mac's tree lacks. The published tree trails the current
      splitter by those five files. What this shows: the splitter makes the
      same section files from the same OCR cache on another machine and OS.
      What it does not show: that the OCR or the vision-model readings can
      be regenerated; both caches were copies of the Mac's, and a Claude
      reading cannot be redone.
- [ ] **At the final build.** Compare against Open States (2017 on): chapters and their bills,
      vetoes, the session calendar. On 2026-10-23 the chapters agreed for
      2,395 of 2,395, the vetoes for every bill except a line-item veto
      and twelve budget bills a letter names only as "twelve other", and
      every sine die date.
      On 2026-12-07, against v2026.12.07af (`b2979ef4`), with
      `scripts/compare/check_openstates_chapters.py` and the extract in
      `data/research/openstates/chapters/`: two signed dates differ, and
      the printed act supports the index in both. 2021 ch. 152 (SB 1802):
      Open States 2021-03-29, the index 2021-03-26; the act prints
      "Approved by the Governor March 26, 2021" and "Filed ... March 29,
      2021", so Open States gives the filing. 2021 ch. 372 (SB 1486): Open
      States 2021-05-18, the index 2021-05-19; the act prints approval and
      filing on May 19, 2021. Nine chapters are in the index and not in the
      extract: the joint resolutions 2019 SJR 1001, 2021 HJR 2001, 2024 SJR
      1001 and HJR 2001, and 2018 1st special SB 1001, 2018 HB 2005, 2021
      HB 2053, 2022 HB 2862 and HB 2156 (each printed in its volume).
- [ ] **At the final build.** Compare against LegiScan (2010 on; `data/legiscan/`, not committed):
      chapters and their bills, signed dates, vetoes. On 2026-10-24, after
      the fixes it prompted, every chapter 2014-2024 and every enacted bill
      2010-2013 matched; 42 signed dates differ (about 37 where the act's
      approval line is on a page missing from the scan, 3 where LegiScan
      gives the filing date). Vetoes agree except 2012 HJR 2001 (a resolution),
      2016 SB 1443 (no letter printed) and the twelve 2023 budget bills.
      On 2026-12-07, against v2026.12.07af (`b2979ef4`), with
      `scripts/compare/compare_legiscan.py`: every chapter and every veto
      matches, except one chapter only the index holds (2010 7th special
      session ch. 1, HB 2001) and five joint resolutions only LegiScan
      lists as enacted (2012 HJR 2002, 2014 HJR 2001 and 2002, 2017 HJR
      2002 and SJR 1002), which are not chapters. Three signed dates
      differ, against 42 on 2026-10-24: 2023 ch. 171 (HB 2145), LegiScan
      2023-08-01, the index 2023-06-19, which the act prints for both its
      approval and its filing; 2012 ch. 1 (HB 2356), LegiScan 2012-02-17,
      the index 2012-02-16, the act printing approval on February 16 and
      filing on February 17, so LegiScan gives the filing; and 2022 ch. 387
      (HB 2156), LegiScan 2022-07-06, the index none: the act became law
      without the Governor's signature ("Presented to the Governor on June
      24, 2022 ... shall become a law in like manner as if he had signed
      it", filed July 6, 2022), which the index records as
      `without_signature`, and LegiScan's date is the filing.
      The export lacks the 2021 regular session.
      Rechecked 2026-11-18 (index from 68e8c2e5's data, built at e3af3b07): every chapter and every veto
      matches; 5 signed dates differ (2012 ch. 1, 2022 ch. 387 where LegiScan has none, 2023 ch. 171, 2026
      ch. 4 and 5); only 2010 7th special ch. 1 is missing from LegiScan; the five "bill missing" are joint
      resolutions.
- [x] Compare against Open States again (2026-11-18): every bill agrees; 4 signed dates differ (2021
      ch. 152 and 372, 2026 ch. 4 and 5); the rows Open States lacks are resolutions and five chapters.
      2026 ch. 4 and 5: azleg.gov's chaptered pages print "Approved by the Governor, March 13, 2026",
      LegiScan, Open States and the Secretary of State's table say March 12; no filed copy of either is
      on Wayback yet, so the printed date stands. apps.azleg.gov's Governor action for both is "03/12/2026
      Signed" (the validator, 2026-11-19), so four sources agree on March 12; ch. 5 is an emergency measure,
      whose effective date is the signing date. Decided 2026-11-19: March 12 for both (ch. 5's
      effective date with it), sourced to the four that agree.
- [x] Compare against the Secretary of State's Legislative Filings (1996 on; `azlex_tools.session_laws.sos_filings`,
      2026-11-18): 9,305 of 9,306 filings match an act; 11 bill numbers differ, each a misprint in the
      filings table where the filed copy was read (10 of 11); 96 approval dates differ. Of the 102 that
      differed before, the signed filed copies backed the index in 45 and the table in 6 (corrected in the
      index, c3c39a42); 51 have no filed copy. Two acts are not filed (1996 ch. 242, 2001 1st special
      ch. 2). All 8,397 filed chapter PDFs are held (8,384 from Wayback, 13 downloaded by hand).

## Optional

- `CITATION.cff`, once the author and licence are settled.
- A hosted (HTTP) server (ADR 0008).

## Measurement notes for the release notes

How a count in `docs/data-release/RELEASE_NOTES.md` was measured, so the next reader can measure it again.

- The conditional repeals of 2015-2018 (measured on v2026.12.07am, 2026-12-07): the distinct (act, section) rows of
  `act_sections` with `action = 'repeal'`, a section number, `COALESCE(eff_kind, acts.effective_kind) =
  'conditional'` and the act's year 2015-2018 (34). Of these, in Council's list: the section is a `delayed_repeals`
  `number` (2). In the compiled text: the latest `section_versions` text of the section holds "repeal" and one of
  "conditional", "contingent", "repealed on", "repealed from and after" (2). In neither: 31. Listed as scheduled: the
  section number appears in `get_scheduled_repeals(limit=5000)`'s result (27 of the 31 do not).
- Amendments of an earlier act's effective-date section (measured on v2026.12.07am): `_effective_date_amended_by`'s
  join run over every act's `effective_date` unit, without its date cut-off, counting distinct (earlier act, amending
  act) pairs: 81, to 55 earlier acts.
- Sections whose history sets an earlier section of the same number apart (measured on v2026.12.07am, over every
  section an act changes, 35,725): the section's history (`get_section_history`) has at least one entry under
  `reused_number_eras` (1,708 sections). Of these, the ones where at least one such era's `reuse_shown_by` is "event
  order only" (882), counted by title (Title 28: 150, Title 36: 94, Title 15: 65, Title 32: 63, Title 45: 57, ...).
  The eras by basis: printed headings 566, compiled-text headings 244, both 75, event order only 894.
- Sections with changes before the act that added them (measured on v2026.12.07am, the same sections): leaving out
  mentions, the history's events before its first add are all amendments, with no repeal, renumbering, transfer or
  add among them (429). The 90 more: the events before the first add include a renumbering into the number (63 where
  it is the first event, 27 where it falls between amendments), with no repeal, renumbering away or earlier add.
- Undated retroactive changes (measured on v2026.12.07am): `act_sections` with `eff_kind = 'retroactive'` and both
  `eff_date` and `applies_from` null: 434 whose clause is Council's tag, 13 others (2 counted from an event, 11 whose
  clause gives no date).
- Changes missing from acts (measured on v2026.12.07am, 2026-12-07): a fixed sample, not drawn from index rows, so
  that absences count: chapters 37 and 150 of the regular session of every fifth year from 1915 to 2025 (1920, 1930,
  1940 and 1950 have none), or the session's last chapter where it has no chapter 150 (1915: 70, 1925: 84, 1935: 107,
  1945: 103, 1955: 139, 1960: 137, 1965: 110, 2020: 90): 38 acts. Each act's `get_act` against its section files,
  section by section: every amend, add, repeal and renumbering the printed text makes, and none it does not (330
  changes, 22 missing). 1935's "chapter 108" was House Bill No. 194, vetoed: it was replaced by chapter 107.
- The second act sample (measured on v2026.12.07am, 2026-12-07, the same method): chapters 12 and 75 of the regular
  session of every fifth year from 1917 to 2022 (1922, 1932 and 1942 have none): 38 acts. Code changes only (A.R.S.,
  the 1939 Code, the Revised Code of 1928, the Revised Statutes of 1913); a session-law amendment is not counted. 99
  changes: 94 agree, 4 wrong, 1 missing, and 1 row listed twice. 1947 ch. 75's numbers were checked on the page image.
  Also inferred chapters numbered above their session's last printed chapter, over the whole index: 3 (1912 ch. 97,
  joint resolutions; 1931 ch. 113, real, printed "CHAPTER 1138."; 1935 ch. 108, the vetoed House Bill No. 194).

- The elections and rosters sample (measured on v2026.12.07am, 2026-12-07; selection fixed before any result was
  read). Elections: Governor, and the State Senate and State House races of legislative districts 5 and 20, every
  candidate printed, in the general elections of 1974, 1982, 1990, 1998, 2006, 2014 and 2022 (35 races), from
  `get_election_results` against the Secretary of State's official canvass of each (name, party, total, winner mark):
  121 candidate rows, 115 agree, 2 wrong, 4 missing, 0 extra; the 1998-2022 winner marks all agree, and 1974-1990
  print none. Rosters: the 1st regular session sitting in 1915, 1935 and 1955 (members for Maricopa and Mohave) and
  in 1975, 1995 and 2015 (districts 5 and 20), both chambers, and each session's President and Speaker, from
  `get_legislature` against the printed roster: 1915 journal 167306 pp. 3-4; 1935 volume 20956 pp. 4, 6-8; 1955
  volume 20932 pp. 16-20, with the presiding officers from journals 38727 p. 4 and 45505 p. 3; 1975 House journal
  38701 pp. 7-13; 1995 volume 20959 pp. 7-9; 2015 volume 20993 pp. 8-12 (PDF page numbers). 92 members, 91 agree, 1
  wrong (a party blank); 12 presiding officers, 10 agree, 2 missing (1915).

- The floor-vote sample (measured on v2026.12.07am, 2026-12-07; selection fixed before any result was read): in the
  regular sessions of 1925, 1945, 1965, 1985, 2005, 2015 and 2025, the third-reading and final-passage roll calls
  `get_floor_votes` holds for House Bills numbered ending in 50 and Senate Bills ending in 25 (1985, like 1997 on,
  numbers them HB 2xxx and SB 1xxx), the first five such bills per chamber per year that have one. Three roll calls
  the index files as "conference report" were added because the journal heads each FINAL PASSAGE (1985 HB 2450 and
  SB 1225 in the House, 2005 SB 1325 in the House): 64 selected. 1925 and 1945 hold none (no roll calls before 1947);
  2005's 13 were not compared (journals 38793 and 45534 are held only as their text layer, the index's own source).
  Sources (PDF page numbers as the index gives them): House and Senate journals 38720 and 45509 (1965), 38767 and
  45296 (1985), and the chambers' posted journals of 2015 and 2025; the 1965 and 1985 pages were compared with the
  library's text layer (a reading other than the index's) and every difference settled on the page image. 51 roll
  calls: date, chamber, tallies, outcome and emergency flag 51 agree (2015 HB 2250's House final passage, taken after
  midnight in the sitting headed April 2, is dated April 3 as the journal's text says); member votes 2,328: 2,327
  agree, 1 wrong (unlinked), 0 missing, 0 extra; 4 more linked to the right member with damaged printed text. No
  sampled roll call fails the index's checks. For every number skipped in the selection the journals' text shows no
  roll call the index lacks.

- The dropped-page check (2026-12-07, with the duplicate-page fix in): every page a volume's README lists in
  `duplicate_pages` (24 pages once the fix returns 21) was read beside the page before it, by printed page number (a
  line of its own, beside "LAWS OF ARIZONA", or at either end of the "Additions are indicated ..." footer) and by
  line-level match (difflib over the non-blank lines). 17 are rescans of the same printed page. All but one match at
  0.74 to 1.00; two need a note:
  - 1925 p. 600 (0.84) is a rescan, though its OCR reads "552" for p. 599's 556;
  - 2017 vol. 2 p. 805 matches at only 0.30 (its OCR is poor), but it prints page 2032 like p. 804.
  7 are distinct pages, each the next printed page, at line matches of 0.05 to 0.62. They are listed in the release
  notes with what the index lost on each, checked against the dropped page's text and the index's rows.

- Vetoes and ballot measures sample (2026-12-07, on the 2026-12-07 morning index, with the duplicate-page fix
  measured beside it). Vetoes: 1945, 1965, 1985, 2005, 2015 and 2023, compared on bill, date, full or item veto and
  override against the journals and the Session Laws in both directions. The sources list 238 vetoed bills (3, 1,
  10, 61, 20 and 143); the index held 221 and holds 237 once the fix returns 2005 vol. 2 pp. 779-794 (16 letters),
  each agreeing. The one still missing is 1965 House Bill 128, in the journals and not held (release notes). For
  2023 every bill was matched against the Senate journal's table, and dates were read for the bills ending in 0 or 5
  (33) and for every letter the journal dates (126). No item veto or override in 2015 or 2023. Ballot measures:
  general elections 1950, 1972, 1988, 2000, 2012 and 2022 and the 1950 special election, 76 of 76 agreeing: 1950
  general 15, 1950 special 6, 1972 11, 1988 8, 2000 16, 2012 9 and 2022 11 rows. 71 were voted on (65 at the general
  elections, 6 at the special) and agree on number, title, yes, no and outcome; 5 were not on the ballot and are
  marked as such (1950 Propositions 310 and 320, ruled off; 2000 Propositions 107 and 201; 2022 Proposition 210).
  - Sources: the Secretary of State's canvasses for 1988, 2000, 2012 and 2022 (1988 and 2012 are scans, read from
    the page images with Tesseract and by eye); the 1973 volume's printing of the 1972 canvass (vol. 2 pp.
    1063-1064). 1950 was checked only against Legislative Council's election results memo (2024 and 2016 editions),
    the index's own source: no canvass for 1950 was at hand and the 1951 volume prints no results.
  - 1988 Proposition 105, no: the canvass is cut off at Graham's column ("4," legible), and its total reads 463,046
    or 465,046. The other counties as read sum to 460,274, so a Graham figure beginning with 4 gives 465,046, the
    index's figure (463,046 would need about 2,772). Proposition 101's yes, read as 360,900 or 360,908, is 360,908
    by the sum of its counties.
  - Linked acts for the measures approved by statute: 2000 Propositions 200, 203, 204 and 301 and 2022 Propositions
    209, 211 and 308 checked against the canvass titles and `get_voter_protected`. The gaps are in the release notes
    (1972 Proposition 200, 2022 Proposition 211's 16-972, 2000 Proposition 203's sections).
- The same-date repeal and enactment counts (release notes), measured on the 2026-12-07 morning index with
  `get_section_history`:
  - The nine: acts that repeal a whole chapter or article (an `act_sections` row with action repeal, no section,
    and the title and chapter set) and add a chapter or article of the same title, chapter and article (158 such
    pairs); the sections a compilation later than the act's year places in that chapter or article; of those, the
    ones whose history ends with a repeal event of that act, for which the act records no add of the section, and
    which a compilation later than the act's year still holds.
  - The 161: acts with an `act_sections` add and a repeal of the same section (1,502 sections); of those, the 1,185
    where both events carry one effective date in the history; of those, the 165 where the add is listed before the
    repeal and the repeal is the last event; less 4 that no compilation holds (35-325.03, 44-3129, 42-271.04,
    42-235.03), leaving 161 a compilation of the act's year or later holds, in 31 acts. Among the first rule's
    sections (those a later compilation places in the chapter or article the act repealed and enacted anew), the
    same shape (the act's add and repeal on one date, the repeal last) gives 99 sections in 13 acts, every repeal from
    Council's table. Counted over every section of the repeal-and-enact acts, not only those in the chapter or
    article repealed, 113 of the 161 are in 14 of those acts.

- The independent fetch check (2026-12-08): a second machine (Linux, Python 3.13, the wheel from the final main)
  fetched v2026.12.08 by `fetch-data` from a `file://` folder and from a server on 127.0.0.1 (plain http refused
  without `--insecure`): every sha256 matched, a second run did nothing, the server found the index with no settings,
  and the 34 tools answered over stdio.

## After the release

- The text of two rejected referred measures holds three faults the act parser does not handle. They are moot while
  the measures stay rejected, since a rejected measure's sections carry no date; they matter if such text is ever
  read for another purpose:
  - 1984 S.C.R. 1001 sec. 20 (Proposition 302 of 1984): subsection B's date is cut off by a page break ("are repealed
    from and after December 31, The secretary of state ..."; the 1985 printing reads 1987). The parser gives B's
    articles A's date, December 31, 1990, and emits each of the two article rows twice.
  - The same section as printed with the 1985 volume (PROP-302): "and title 36. chapter 33, article 1" (a period for
    a comma) is not read, nor is subsection B, which follows an "ELECTION RESULTS" heading.
  - 2010 H.C.R. 2001 sec. 1 (Proposition 302 of 2010): "is repealed on June 1,2011", with no space after the comma, is
    not dated; the 2011 printing (PROP-302), with the space, is.
- On release day, write and commit the key snapshot of the index actually published:
  `uv run python scripts/people/person_keys_snapshot.py --db dist/release/<tag>/azlex.sqlite --version <version>`
  makes `data/person_keys/<version>.tsv`. A later build keeps or redirects every key in those files. (0.1.0.tsv came
  from the build of 2026-11-27, not the index published as v2026.12.08; that index's keys were written after the fact
  as 0.1.0.1.tsv.)
- Review rows 17 and 18 (1998 ch. 276 sec. 6, renumbering 8-251 and 8-252 to 8-345 and 8-346): mark them settled by
  the quoted act, Laws 1997, ch. 220, sec. 56, which the index holds with both renumberings. Sec. 6 amends that
  section, and the quoted section stays in the section amending it, so the rows' own act gives no renumbering and the
  build lists them among the reviewed rows not found and unsettled.
- A writer that rebuilds a session from its own earlier output miscounts its provenance line: the committees writer
  re-run on 2016 (2026-12-09) wrote "(2016, 3 seats dated)" where 7 are dated, since the dates already in the file are
  not counted again. Count from the rows, or run it from the files it first wrote from.
- Conditions the voters settled (from the read of 2026-12-09): nothing checks that the election came before the date
  the approval makes firm (the measures table holds no election date); a measure the voters rejected under Council's
  G or E keeps Council's date with no failed marking (no case today); 1997 ch. 220's effective-date section was
  amended by three later acts, yet its conditional events show a firm 1998-07-01 with no caveat, because the
  amended-effective-date flag reads only stated events; 111 older-code histories show unsure events with no caveat
  (another path); and tests for Council's E, a printed date, and a failed measure under G.
- Failed conditions (from the tests of 2026-12-09): a change whose condition is the voters' approval of a measure they
  rejected gets no `never_took_effect` caveat in the section history (the undating step that settles it runs after the
  caveats are built), where a failed bill condition gets one; the two `condition_failed` texts differ in form ("This
  change never took effect: House Bill ... became law as ..." and "the voters rejected Proposition ..."); and both
  failed events keep `uncertain` 1, which the caveats ignore but a client may read as unsettled. Changes tool output.
- Section histories, cancelled changes (from the read of the sort at a cancellation, 2026-12-09): a version
  repeal's continuation passes over a cancelled change, but not where the next act has both a real version repeal and
  a cancelled amendment; get_section's origin pointer takes the last add or renumbering in without passing over a
  cancelled one; a cancelled change of an earlier section under the number is listed in the current era (3-108's 1990
  ch. 374 sec. 448, cancelled in 1991, beside the section added in 1998).
- Profile the section tools after the release: against 0.1.0 on v2026.12.08, `get_section_history`'s mean call rose
  about 27% (18 to 23 ms) and `get_section`'s about 35% (11.5 to 15.5 ms); worst cases unchanged.
- A reviewer's date in an event's `clause`: a correction row that dates a change writes the clause as "from and after
  2001-12-31 (review row 1370)" (21 act_sections rows of 11 acts), which is not the act's sentence the field describes.
  Proposed: the clause is the row's own quote of the act where it gives one, else empty, and the row number stays in
  the basis; the build's carrying of a reviewed date from a measure to its resolution (index.py) finds such rows by
  "(review row" in the clause and would look in the basis instead. Changes tool output: decide before doing it.
- A question for the user: the basis of 1,396 rows names a review row ("review row N") and the vision models that read
  the page. That is the provenance as designed; say whether a client should see it in that form.
- 46-281 to 46-284: each ends on Laws 1973, ch. 157, sec. 77's repeal of one version, with the section shown going on;
  the compilations hold them, but no later act is indexed after 1973: a later repeal or renumbering is probably
  missing. And 32-2195.08, 41-2575 and 41-2993.04 end on a repeal that the latest compilation contradicts with no
  "(Rpld." mark (a stale page or a missed re-enactment).
- Section histories, filing a cancelled change in the earlier section's era (from the read of the era filing,
  2026-12-09): an event is removed from its segment by equality, not identity; a cancelled amendment enacted before
  the add is taken by the older rule for amendments and put at the era's end, not at its place; an event cancelled
  before two re-adds moves back one era only; an earlier era's removal by another act before the cancellation counts
  as the section begun; 32-1264, 32-1291, 32-2307 and 11-254.03's earlier eras now end on a cancelled repeal (the
  number was vacant at the cancellation); 28-1501.01's and 15-781.01's cancelled adds sit in a later segment with no
  live add. 28-1233 and 28-1234 gain a version note resting on Laws 1981, ch. 207's add, which never took effect (see
  28-1232 above).
- 28-1232: Laws 1982, ch. 286, sec. 3 repeals the section "as added by Laws 1981, chapter 207, section 2" before that
  add took effect (July 1, 1982) and sec. 4 adds it anew (May 1, 1982): the 1981 add never took effect. The history
  shows the 1981 add after the 1982 act's repeal and add; mark it never took effect.
- Section histories, a version repeal that never took effect (cancelled before its date): it still carries "the
  section continued (...)" in the version-only caveat, though it ended nothing (38-651's 1999 ch. 300 sec. 31 and ch.
  52 sec. 2). Leave the continuation clause off such a repeal.
- Section histories, cancelled scheduled repeals: Laws 1991, ch. 8 repeals the agencies' delayed repeals and restates
  each in a termination section of title 41, chapter 27, article 2 ("B. Title 37, chapters 1 and 2 are repealed on
  January 1, 1999", 41-2998.14). Read those termination sections as scheduled repeals of the units they name, so the
  never-took-effect caveat can point to the provision that carries the repeal on.
- Never-took-effect changes whose date or struck text is not read (a second reader could not tell, 2026-12-09): 1993
  ch. 135 sec. 8; 1989 ch. 121 sec. 4; 1985 ch. 211 sec. 3; 1983 ch. 176 sec. 4; 2002 ch. 161 sec. 9; 1993 6th S.S.
  ch. 1 sec. 53; 1999 ch. 262 sec. 2. Read their pages.
- Section histories, a postponed repeal-and-re-add: when a later act postpones an act's effective-date section, the
  act's adds take the new date too. Today only a delayed repeal's date moves, so an act that repeals sections and adds
  them anew would show the repeal after the add; 1989 ch. 294 sec. 4 (3-901 to 3-910, postponed by 1990 ch. 379 secs.
  1-3) keeps its date as enacted (`_REPEAL_DATE_KEPT`). Carrying the add's date lets both go, and the 1990 ch. 379
  restated reading back in.
- Acts, 1995 ch. 200 sec. 21 J-L (OCR): the retroactivity parts print "48-10xx" where the act amends 43-10xx, so
  43-1168 and 43-1170 have no retroactive date. Read the number against the act's own amended sections.
- Acts, a stated date before the act's general effective date: 96 act_sections rows in 15 acts (78 in 2016, as 2016
  ch. 232's "from and after June 30, 2016" with the act in force August 6) hold the earlier date, where Council gives
  G. Decide whether such a row takes the general date, and measure.
- Acts, version lists: a version is (year, chapter, section) without the session, so a special session's chapter 9
  and the regular session's chapter 9 of one year read as one version. No collision found on v2026.12.08.
- Ballot measures, 1947 (pre-existing): the volume prints 1946's Proposition 300 a second time under a chapter label
  the OCR reads as "BALLOT-800-301" (Ballot Nos. 300-301), which holds the proclamation and the one change read
  (66-301), while MEASURE-1, the act `get_ballot_measures` links, shows 0 changes. Fold the two or read the change
  into MEASURE-1.
- Ballot measures, 1957 (pre-existing): MEASURE-1 (premarital examinations, 1956's Proposition 200) holds no text in
  the index though the OCR prints it (the 1957 volume from p. 285).
- 1977 ch. 104 sec. 12 (pre-existing): the OCR reads the added article's 11-769 run as 11-768 (comma), 11-789.01,
  11-760.02, 11-761.02 and 11-765.04 beside 11-769.02, .03 and .05; the index holds the misread numbers as adds, and
  none of 11-769 or 11-769.01. A second reading of the pages (1977 vol., the act's section 12) would settle them.
- Added-chapter captions (pre-existing): a heading read with a comma under an article's caption ("ARTICLE 1. GENERAL
  PROVISIONS 12-2451, Duties of support") is taken without the numbering check the comma rule makes.
- 1970 Proposition 102 (an amendment adding article 5, section 13, the commission on salaries for elective state
  officers) is in the 1970 publicity pamphlet but not in the measures table: Council's election results memo, the
  source of the 1970 rows, lists 100, 101, 103, 104, 105 and 300. Look for its result in what the index holds (the
  1970 canvass pages, the Secretary of State's files, a journal's proclamation). Where a source gives it, add the
  measure's row, then a row of `data/review/conditions.md` for 1970 ch. 159, whose sections 41-1901 to 41-1904 wait on
  it.
- The 1980 conditions on removing the corporation commission's power to regulate motor carriers (1980 ch. 169 secs. 2
  and 3, ch. 240 sec. 15, "effective on July 1, 1982 if and only if"): 1980 Proposition 101 (S.C.R. 1015), which the
  voters approved, strikes "carrying persons or property for hire" from article XV, section 2 and names no motor
  carriers. Whether that meets the condition is a reading of law, put to a person; until then the index does not
  settle it.
- 36-342: the two delayed versions of the earlier section (2002 ch. 160 sec. 2 and 2003 ch. 188 sec. 18, from and
  after June 30, 2006) likely never took effect, since 2004 added the number again for a new section; the earlier
  era's history does not yet say so.
- Section histories, same-date order: 9 of the 348 histories whose last action it changes on v2026.12.08 no longer
  agree with the compilations, each from the index, not the order. 13-351 ends on 1977 ch. 142 sec. 123's amendment,
  which is 13-3851's (our OCR read 13-351): reviewed rows 1356 and 1357 correct it. 42-683, 42-177 and 42-235.03 were
  repealed with their articles and chapters (1995 ch. 294; 1997 ch. 150 sec. 9), 44-3129 with its chapter, article by
  article (1984 ch. 77 sec. 2), and 28-205 with Title 28 (1995 ch. 132 sec. 1): scope repeals the index holds but that
  reached only sections a compilation placed; placing a section by the act that added it reaches 42-683 and 42-235.03.
  35-325.03 and 32-2196.08 were removed later by an act not found; 10-832 is a reserved number ("Blank"). A caveat for
  a history that ends on an enactment of a section no complete compilation holds is its own change, measured after
  that placement.
- Act sample of 2026-12-07 (the measurement note above): the 22 changes it found missing are review rows 1344-1346
  (after 0.1.0), settled by the volumes' text layer and our OCR, not by a person; a person's reading of the three
  pages would make them "reviewed against the page". The
  four section numbers the OCR misread in 1935 House Bill No. 194 (1423, 1430, 1432, 1438 read as 1428, 1480, 1482,
  1488) need nothing once it is a vetoed bill. The general appropriation note's title pattern misses "RELATING TO
  APPROPRIATIONS FOR THE DIFFERENT DEPARTMENTS" and "... VARIOUS DEPARTMENTS" (50 acts, 1951-2009: the caveat only,
  no date changes). The day an act became law without the Governor's signature, as its text prints it (212 acts).
- Second act sample of 2026-12-07: 1937 ch. 75's add of Revised Code 1928 section 864a (a low mention today), 1977 ch. 12's
  duplicated 41-1629 row, and 1927 ch. 75's approval date (House Bill No. 82, the referendum measure: "Approved March
  15, 1927", whose sections sit in its MEASURE-1 unit). Titles that keep OCR noise: 1917 ch. 75 (its enacting clause),
  1927 ch. 12 ("XT", "19138"), 1977 ch. 12 and ch. 75 (margin line numbers). 1964 2R ch. 1's bill: the page prints
  Senate Bill No. 57, the index has none.
- 1980 general canvass, the presidential write-ins Barry Commoner (Citizens, 551), Gus Hall (Communist, 25) and Deirdre
  Griswold (Workers World, 2): one Claude reading of pp. 2-3 reads them, the party from the race heading, so none
  settles; a second reader of those pages (GLM-OCR or DeepSeek-OCR-2 rows with figures) would add them.
- Elections and rosters sample of 2026-12-07: the four missing write-ins for Governor (1974: "Wonderful Russ Shaw"
  149, Harold Bates 4; 1982: Frank Henry Beversdorf, Sr. (I) 2, Sandy Greeneltch 13, no party); the two 2022
  Governor write-ins cut at the line break, with their write-in marks (Mikaela "Mikki" Shonnie Lutes-Burton, LBT;
  RayShawn "Shawn" D'Anthony Merrill, IND); Ruth I. Hunt's party (1955 House, Maricopa, printed D); 1915's
  presiding officers from journal 167306's PDF page 3 (President W. P. Sims, Speaker Wm. E. Brooks).
- Floor-vote sample of 2026-12-07: link 1985 Senate "Tilarelson" (HB 2450 final reading, p. 646) to Harelson; read
  "without enacting the emergency" (1965) as passing without the emergency; strip the heading "FROM VOTING DUE TO
  PERSONAL FINANCIAL INTEREST N:" from the first excused name (1985 House HB 2350, both passages). The coverage note
  of `get_floor_votes` (`FLOOR_VOTE_GAPS` in the server) says a name can be unlinked for 2007's OCR only: say any
  journal read from a scan.
- Section histories: order a section's repeal before its enactment when one act does both on the same date
  (release notes: 161 sections in 31 acts), and give the nine whose history ends in a repeal their enactment (15-751
  to 15-754 of 2000 Proposition 203's article 3.1, 13-3307, 41-1491.02, 47-10101, 10-11806, 36-681). Re-measure by
  the rule in the measurement note.
- 2022 Proposition 211: the add of 16-972, which the index lacks.
- Link 1972 Proposition 200 to the 1973 volume's MEASURE-2 (and its proclamation, MEASURE-1).
- 1935 House Bill 194 (release notes): a veto row for its letter (1935 vol. p. 497, March 30, 1935) or an
  act-level caveat, so a tool shows the bill as vetoed before 1937's ballot.
- (After 0.1.0: `scripts/smoke_wheel.py` drives every tool over stdio through the installed `azlex-mcp`.)
- `scripts/smoke_wheel.py` calls the store's functions directly, so its `get_act` sample passes the chapter as an
  int, which MCP validation would refuse (chapter is a string): make the sample "1", or drive the tools over stdio.
- `fetch-data`'s progress writes a carriage-return update for every MB when stderr is not a terminal: write a line
  now and then instead, or nothing.
- Opinions (release notes): read the request number the scans print; take Arizona Memory's reading of pages
  azag.gov's PDF has no text for (I24-013's appendix).
- Opinions' word cites (release notes): a "Section NN-NNN" that names no code is read as the A.R.S.'s, though an opinion
  may quote a decision on the 1939 Code's section of that number (60-70-L's "section 12-844", 65-4's "Section 16-801 of
  the state statutes"); "of the Arizona Code" alone is read as the A.R.S. (56-46's 1939 Code "Section 54-102" is not
  read); a proposed section a bill names elsewhere in the opinion than beside the number is still read (74-10-L's
  36-2171 and 36-2173).
- Bill files' sponsors: the three-column sponsor block of the 1993-1996 history reports (1993 HB 2300 holds 3 of 9;
  at least 30 files of 1993); drop a sponsor that is words of the bill's title (about 460 rows of 1969-1996).
- Sponsors: a member's House term before an appointment to the Senate early in a session (Robert Cannell, 2003,
  28 rows); the prime sponsors the Senate journal's list of House bills not received names (2007-2014).
- Committee votes, regeneration (0.1.0 corrections): `scripts/build_dist.sh` reads each session's
  `committee-votes.md` as it is and does not regenerate it, so the committee-motions correction reaches a build only
  after `python -m azlex_tools.journals.committee_minutes data/research/committee_minutes` and the same with
  `--write ars` are run on the build machine (the resplit skill's table). Run them before the next data release.
- Committee votes, House Rules batch lists (release notes): the scanned Rules reports print a batch vote's bills over
  several lines of the Committee Action table ("HB2002, HB2008, ... HCR2036 - C&P 7-0-0-2"), and `table_votes` in
  `committee_minutes` reads one line at a time, so 2016-02-08's and 2024-01-22's batch votes are missing; 2024-02-05's
  table is on a page past the first two the OCR cache holds. Also give the names of 2000's printed codes (RNAA, FIR,
  GES).
- Committee seats, the dated seats left after the stand-ins (0.1.0 corrections): 121 of v2026.12.08's 179 dated "until"
  seats stay after the stand-ins, and 15 more go as seats ended before their session convened (2022's Senate: Engel,
  Navarrete, Peshlakai, Ugenti-Rita, Gray, and Rios and Leach on Ethics), leaving 106. In a fixed sample of 20 of the
  121 (every sixth), 15 are real departures the journals confirm (resignations, a death, an expulsion, the Speaker's
  removals) and 3 are among those 15. The four House seats ending on their session's first day stay (2016 Fernandez;
  2024 McGarr, De Los Santos, Stahl Hamilton). 2 are unsettled: Wadsack on Director Nominations until 2023-09-15 (the
  committee met after sine die; no journal announcement) and Epstein on Judiciary until 2023-05-25 (the day Senator
  Bravo stood in for her). Hold stand-ins, if at all, as dated stand-ins.
- Appropriations links (release notes): community colleges' aid lines, filed in the AFR under the Department of
  Administration, link only through the division before FY2009; match them to the "ARIZONA COMMUNITY COLLEGES"
  section (1 of 39 linked in FY2024). The FY2024 AFR on disk is cut off at 1 MiB, like the 41 other files listed in
  `data/research/gao/TRUNCATED-1MiB.txt`; the rendered `ars/finance/afr-fy2024.md` records the full file's sha256,
  and no full copy is on either build machine.
- Delayed repeals moved by a later session law (release notes): read the new date (or the cancellation) of an act's
  delayed-repeal section that a later act amended (184 amendments to 119 acts on v2026.12.08; 31-291, 2021 ch. 403
  sec. 15 by 2025 ch. 229 sec. 3, June 30, 2026 to 2029), as `_effective_date_amended_by` does for effective-date
  sections without reading the date.
- (Settled after 0.2.0: the staged and restaged skill zips follow one rule, `scripts/skill_zip.py`'s: files only, as
  v2026.12.08's restaged zip, b608c6b8…, and v2026.12.10's, 4dedef96…, which it reproduces byte for byte.)
- `get_act`'s not-found text for an act with more than 40 sections ends its list in " ...." (the ellipsis, then the
  sentence's full stop: 2016 ch. 372, section 21); end the list with the ellipsis alone, or say how many are left out.
- A repeat of the honest-history checks on v2026.12.08, after the repeal caveat and the measure wording: of the three
  cases asked again, two now warn from the tools' output alone. The third does not, 2022 Proposition 211 on the
  `get_act` route: the measure lists its changes to 16-971 and 16-973 to 16-979 and says
  nothing of 16-972, which it added (the release notes' Proposition 211 entry); `get_act` should say that a section
  the measure's span implies is not held, or the add should be found.
- Scheduled repeals (release notes): leave out, or mark in the list itself, a repeal a later act cancelled (4 of the
  101 dated rows: 38-672, 38-673, 26-107 and 38-961's article), which `undone_by` names but `date` still gives. Give
  the `scheduled_repeal` entry and caveat on `get_section` to every section of a chapter or article Council's list
  names, not only the one it numbers (23 dated sections, 36-1802 to 36-1807 among them), and to sections dated only by
  their own heading.
- Amendments: drop a cite read from "Phone Number 6-NNNN" (107 rows); record a committee amendment's author and the
  date, and "failed" where the minutes or journal say so; the bill-versions caveat to say a version can come from
  azleg.gov directly.
- Measures and the bills behind them: a measure row keeping the legislature and session that referred it; a link
  between a vetoed or referred bill and the measure that carried it (1935 House Bill No. 194, vetoed, then 1937's
  Ballot Nos. 300-301); a count of measures whose bill belongs to an earlier session (a first scan by the printed
  "... LEGISLATURE" line gave only false positives, "THIRTY-THIRD" read as "THIRD").
- Splitter, from the review of the vetoed-bill rule: an inferred number can collide with a later printed chapter (two
  units numbered alike; not new); an inferred chapter's bill line stays at the end of the unit before it; a bill
  passed over the veto whose CHAPTER line is lost entirely would be marked vetoed (the rule reads back from the
  title, never the closing "the Governor's veto notwithstanding"); the veto letter's phrase could be widened ("with
  my veto", "No, 194", "H. B. No."), each failing safe today.
- 1912's "chapter 97" (joint resolutions and memorials, not an act): a splitter rule that refuses the inferred
  chapter after a resolution's heading, tried before the release, removed the act but moved chapter 96's approval
  date to Joint Resolution V's (1912-05-02 for the printed May 30, 1912), because the refused text became chapter
  96's units. Fix both together: the resolutions as resolution units (or back matter), out of chapter 96, so its
  date and last page stay its own.
- Claim `azlex` on PyPI with a placeholder package (skipped for the first release: the maintainer's publishing step
  3): a minimal package of that name pointing to `azlex-mcp`, with its own trusted publisher and workflow.
- Elections (from a review of the canvass parser with constructed inputs; measured on v2026.12.07aj):
  - `office_of`'s U.S. normaliser misses "U S", "U, S." and "US" forms, and "DIST, NO" loses the district: no
    instance on v2026.12.07aj.
  - No range check on a district number (a congressional or legislative district past the map's count): no instance
    on v2026.12.07aj.
  - A "... PARTY" label is kept as printed, not reduced to its code (REFORM PARTY is the one on v2026.12.07aj, noted
    in the release notes).
  - A bracketed label `_labelled` refuses leaves a plain line, silently: log each one.
  - The mend guard keys on an empty party where it means a party unread (a write-in's party is empty for its own
    reason): no instance on v2026.12.07aj.
  - `_districts_lacking`: a race with a qualifier, and a non-integer district: no instance on v2026.12.07aj.
  - Race notes are static text: none follows a change to the rows it describes.
- `fetch-data` (after 0.1.0 it removes a killed download's `.part` files): fetch the `LicenseRef-*.txt` the manifest's licence names beside the index; check free space before downloading.
  (After 0.1.0: an unknown tool argument is said by an `argument_ignored` caveat, `get_section(..., date=...)`
  naming `as_of`; it was dropped silently.)
- Data release: a full data dictionary for direct readers of the index (69 tables on v2026.12.07aj, ten with
  comments in their CREATE text); the data README's "Reading the index directly" covers the essentials only.
- Parser, before the 2027 session's acts are parsed (the conditional clauses that name act sections by "§"; tests
  from these clauses when fixed; none occurs in an act today):
  (a) "Section 41-104 …, as amended by § 3 of this act, and § 1 of this act shall not become effective unless …"
  holds only § 3: the "as … by §" branch continues past the act-section numbers, so § 1 is dropped;
  (b) "The provisions of this act, except § 3 of this act, shall not …" holds only § 3, the reverse of the text;
  (c) "This act shall not become effective unless the voters approve § 3 of this act" holds § 3, not the act;
  (d) "Sections 1 and 2 of this act and § 3 of this act shall not …" holds §§ 1 and 2 and loses § 3.
- Store (after 0.1.0, `_title_repeal_reaches` orders its rows by year, effective date, act and act section): the numeric chapter tie-break (below); matching a title repeal
  to its act's add by act id, not year and chapter (no instance on v2026.12.07aj); the "as added by" pattern's
- Store: an ORDER BY in `_title_repeal_reaches` (its rows are read unordered and sorted by year only; two builds from
  one machine gave identical histories, so latent); matching a title repeal to its act's add by act id, not year and chapter (no instance on v2026.12.07aj); the "as added by" pattern's
  whitespace and special-session forms ("as added by Laws 1997, first special session, chapter 4"); the whole-title
  reading's limits, as `tests/test_whole_title_repeal_limits.py` pins them.
- Member changes: `journal_votes.tenure` skips a successor's own seated date when the note carries the
  predecessor's "(not seated)" or "(seat vacated)" (Yee's "appointed to succeed Doug Quelland (seat vacated); seated
  2010-08-04"), and matches the phrases anywhere in free text: anchor it to `note_words`' forms and measure the floor
  votes' members before and after. The `sat` flag cannot see a member who sat only in the change's own session, and
  reads a session with no convened date as not seated (count them). `note_words` binds `other` twice: rename one.

- Member notes: a member with two changes in one session gets their notes in the order the changes are indexed, not
  by date, so Robert R. Hathaway's 1955 rows read "appointed to succeed Mrs. Weldon Bailey (resigned); seated
  1955-10-24; not seated; succeeded by Josephine Bailey (Mrs. Weldon Bailey), seated 1955-01-10": the later change
  first, and "seated ...; not seated" reads as a contradiction. Order a member's change notes by date (the earlier
  change's seated or left date first), and check `journal_votes.tenure`, which reads these notes, before and after.

- Amendment committees (measured on v2026.12.07ak): `bill_amendments.committee` holds a value that is no committee
  code of its chamber and session where the amendment's file name carried something else. The index step already
  corrects the drafter's codes and blank committees of proposed drafts (923 rows, HB2430's h.2430kbm2 among them).
  What it keeps:
  - RAM, House Rules' file code, on 351 adopted House amendments, 1998-2012 (titled "H-Rules-Adopted").
  - TRANSIT on 13 adopted Senate amendments of 2017-18 (Transportation and Technology, TAT); their 13 proposed twins
    hold the full name "Transportation and Technology", as do 2004 Senate "Education" (2) and one 2005 Senate COM.
  - A member's name as the committee on 32 proposed drafts: BROPHY MCGEE (12, 2017-2020), TERÁN (2021), DE LOS
    SANTOS and QUIÑONEZ (2023), and 2004's NAME-CODE files (ALLEN-HEALTH, LEFF-COM, MEAD-GOV, BEE-APPROP and the
    like: 17). The member reader misses a name with a space or an accent, or one joined to a code by a hyphen.
  - A code with debris on 15 rows (11 adopted, 4 proposed): "GOV CORRECTED" and four others like it (2013), GOVOPCORRECTED, MG-GOVOP, GOVREF
    (2000), ED-CORRECTED (2003), JUD CORRECTED (2005), FIN STRIKER (2), K12 (2008), FINDOC (2010).
  - One drafter's code left: TB, 2003, proposed, Appropriations.
  - 2005 Senate K-12 Education split over K12 (17 adopted, 6 proposed), K-12 (5, 28), K (14 proposed) and K- (2).
  Fix in `bill_status_amendments.read_session`, for rows whose page title names a committee: the code the session's
  adopted rows of that chamber use for that committee (as `_header_code` does), keeping a member's name as the
  draft's author; `_header_code` to prefer the session's commonest code over a prefix (the K-12 split). Only
  `committee` and `committee_name` change; rerun every session's amendments writer and diff the index both ways.
- Wrong emergency labels and the 1951 referred acts (release notes, "known wrong"):
  - a reviewed table for acts' effective fields (none exists: `session_laws/reviewed.py` settles act_sections only),
    with an index step to apply it. First rows: 1943 ch. 86 general, 1943-06-13, with a note that its sec. 8
    "Emergency expending" is no emergency clause; 1951 ch. 41 proclamation on the 1952 canvass (as BALLOT-302-303 has
    it, uncertain), "petition for referendum filed June 12, 1951; approved at the 1952 election (Proposition 302)"
    once a human reviewer confirms the match; 1951 chs. 13, 28 and 20 the same way once matched (ch. 20, the post
    auditor, has no obvious proposition: read its outcome before writing a row); 1936 HCR-4 no effective kind, as
    other resolutions.
  - a human reviewer to read the 1952 publicity pamphlet (or canvass) and match the four 1951 acts to Propositions
    302, 304 and 306 (Council's memo calls them "referred by the Legislature", and 1952 SCR-10 shares 304).
  - `acts._VOCAB`'s "emergency" heading rule takes "Emergency <Uppercase word>" ("EMERGENCY EXPENDING.", "EMERGENCY
    PURCHASES.") for an emergency clause. A fix must keep right the 20 headings that are a running head inside a real
    clause ("EMERGENCY CH - 38 106 LAWS OF ARIZONA To preserve ...", 1961-1974), 1962 ch. 148 "EMERGENCY B", 1975
    ch. 148 "Emergency Os,", 1951 ch. 100 "EMERGENCY POWERS" (its sec. 25 is the clause) and 1953 ch. 89 (general:
    its clause failed).
  - the splitter put the 1936 (12th, 1st S.S.) volume's contents pages under hcr-4.
  - 1915 (2nd S.S.) ch. 5's stored clause begins "Clause:" (the heading's second word): cosmetic.
- Requirement-for-enactment acts, fix (a): give the 132 acts whose effective clause is art. IX, sec. 22's two-thirds
  requirement an `effective_kind` of their own instead of "emergency" (the 12/8 release added `enactment_requirement`
  beside it). A changed value of an existing field, so warn the web session first. Four code paths must learn the new
  value or change behaviour silently: an emergency act's date moving with a corrected signed date (`index.py` near the
  signed-date fixes, and `signed_dates.py`), the `emergency_override_three_fourths` invariant (the clause asks three-
  fourths over a veto too), the web's `effectiveKindWords` and the Act and Section routes, and section events'
  `COALESCE(s.eff_kind, a.effective_kind)` (1,466 events take the act's kind).
- (After 0.1.0: the server closes its index at exit; a connection dropped mid-run for a new fetch-data is left to
  the collector, as a request may still be reading it.)
- Bill versions: two of 2013's versions read from azleg.gov's .htm copies (HB2011 and HB2031, version s) take the
  label "Senate Engrossed" where the PDF printed "Senate Engrossed House Bill" (v2026.12.07aj against ak). Take the
  longer label where a version's two copies differ.
- The rename (2026-12-07): delete `scripts/dev/rename_project.py`; rename the build machines' checkout folders and
  the drive's `azleg-downloads` and `azleg-offload` folders if wanted (the build reads them through `AZLEX_DOWNLOADS`,
  `AZLEX_OCR` and `AZLEX_DRIVE`, whose folder names `build_dist.sh` also knows: change both together). The GPU
  worker's scripts now default to a checkout at `~/azlex` (`AZLEX_REPO`): set it, or rename the folder, before its
  next job.

- Acts: the parser reads a section cited inside an article an act adds as an add of that section (1981 ch. 320
  § 3, adding a nursing-care article that says "filed pursuant to §§ 36-436.02 and 36-436.03", gives 36-436.03 an
  add). One existing section found on v2026.12.07aj (36-436.03): a floor, not a census; its history shows the add
  as a stray event, not as the section's origin.

- Section histories and acts: a row held to a condition under a dated act gives the act's date as its `effective`
  (the store takes the row's date, else the act's), beside `effective_kind` "conditional", `uncertain` and the clause:
  42-271 under 1978 ch. 213 reads 1979-01-01. 893 rows on v2026.12.07aj (879 on v2026.12.07ai, and the 14 named
  sections of the 11 acts dated this release). Give such a row no date, and check what the site's pages print.

- Section histories, the recodification of Title 28: 1996 ch. 76 restates sections "as added by Laws 1995, chapter
  132, section 3" where the index holds no 1995 ch. 132 add (28-1143, 28-1144, 28-1147, 28-702.01, 28-899, 28-955),
  so the recodified comparison never runs for them. Treat such an add as the recodification's own, with a heading test
  that copes with reordered and extended words ("Mufflers; prevention of noise and air pollution; civil sanction" and
  "Mufflers; noise and air pollution prevention; emission control devices" are one section). Measure over every
  section, both directions, before branching.

- Numbers the compilations give other sections (216 numbers in 61 runs: 1995 ch. 291's 48-5242 to 48-5267, compiled
  as 48-5542 to 48-5567; 1984 ch. 251's 41-2642 to 41-2647, as 41-2632 to 41-2637). The index states the move for
  only a few: where a later act rewrites a cross-reference "~~28-2885~~ 28-1385" (1996 ch. 76) or "~~15-690~~
  15-1466" (1981 ch. 1). Read those struck-and-replaced pairs as evidence of a renumbering. Where nothing states one,
  say the section is compiled under the other number with the same heading, not that it was renumbered or misread.
  Measure over every run before branching.

- An invariant on the AG opinions' count by source (azag.gov, Arizona Memory): a build without the downloads and
  their OCR held no Arizona Memory opinions and nothing caught it; build_dist.sh now stops when they are unset, but
  the index itself should be checked.

- Member changes, the journal reader: a leaver named by surname alone ("the death of Senator Bollinger of Mohave
  County", 1960) is matched to the roster's member of that surname, and where the roster was printed after the death
  it names the successor in the seat (the Giss pattern: Harold C. Giss, died 1973, the 31st's roster lists Jones
  Osborn). Rule to size: a leaver who died cannot be a member who sits on a later legislature's roster (Thelma
  Bollinger is on the 25th's). Measure over all 1912-1996 rows with a both-direction diff, then drop the
  do-not-rerun line above.

When citing the quote-the-law benchmark (bench/): with azlex, Sonnet returned the text the index holds for all 119
sections, graded against that same text. That shows retrieval, not that the text is right. Say "returns the text
azlex holds, as captured from azleg.gov", and cite the Wayback spot-check in bench/README.md for agreement with an
independent copy.

Tool ideas from Pandex (pandex.io), a hosted MCP server for European legislation and case law (compared
2026-11-21; it covers no US law). Each one changes the tools' interface, so warn the web session first and keep
the current outputs as they are (new parameters or tools, off by default):

- **The text on a date in one call.** Pandex's `get_document` takes `at=YYYY-MM-DD` and returns "the text in force on
  this day", with the periods of each version. Ours: `get_section(section, at=...)`, from the section's history and
  the snapshots, with the same caveat where the text on that day isn't known (`snapshot_gap`).
- **What changed, as a feed.** Pandex's `get_changes` lists the changed articles with dates, for one law or a whole
  jurisdiction. Ours: `get_changes(session | date range | title)` from the act sections already indexed: section,
  action (amended, added, repealed, renumbered), act and chapter, effective date.
- **Stable addresses for parts of a section.** Pandex writes `id#element` for each part of a document. Ours: a
  subsection address such as `ARS 13-3401#A.2` that every tool accepts and returns, so a citation to a
  subsection survives from one release to the next.
- **A benchmark: can a model quote Arizona law from memory?** Pandex's MCP repository (github.com/pandex-io/pandex-mcp,
  MIT) has `bench/`: 120 articles drawn at random (80 from the most cited laws, 40 whose wording changed this year,
  each with its earlier wording). Each is asked of a model through `claude -p` with no tools, and with only the MCP
  server. Answers are scored by word overlap with the official text, in order: exact at 95% or more, close at 80-95%,
  old where a changed article is quoted as it was, wrong, or declined (a model judges only "wrong or declined"). Ours:
  ARS sections drawn the same way (the most amended, and the 2026 session's changes with the text before), asked
  with and without the azlex server, the same scale. It would measure what the tools add and catch regressions, and the
  "changed this year" half shows the point of version history. If any of their scripts is reused, keep its MIT notice.
