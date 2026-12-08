# ADR 0016: Verifying the index

- Status: accepted (the user asked for it 2026-12-02: "The initial release must be factual and accurate for it to be credible")
- Date: 2026-12-02

## Context

The index is read by machines from scans, OCR, crawled pages and other people's tables. Each reader has its own
checks. A human reviewer has settled hundreds of rows in `data/review/`, and the validator has compared bills with
the Legislature's own site. Up to now, none of this was held against each build. A fix could quietly come undone in
the next rebuild. Nothing said how often the index is wrong, either. Tests of the code check the readers on fixtures,
not the data a build produced.

The first public release (2026-12-08) has to be factual and accurate to be credible, and has to say how accurate it is.

## Decision

Five parts, all run against the built index (`dist/azlex.sqlite`), in `scripts/verify/`, with their data in
`data/verify/` (tracked).

### 1. The verified-facts register

`data/verify/facts.tsv`: one fact a row.

- **What a row says.** In `table`, the one row that `key` names has `expected` in `field`. `key` is a JSON object
  of natural-key columns, for example `{"year": 2006, "chamber": "house", "date": "2006-02-02", "measure": "HB2661"}`.
  It never uses a row id, because ids change between builds. The field `(row)` asks only that exactly one row
  matches (a name printed on a roster, an amendment adopted). The table `act_sections` is read joined to its act,
  so it is keyed by the act's session and chapter.
- **Evidence.** Each row cites its evidence: `source_url`, `source_page` and, optionally, `source_quote` (under 15
  words). `checked_by` says who checked it: `human-reviewer`, `validator-official-site`, `audit-web` or `journal`
  (the printed page itself: a journal, a session-law volume, a pamphlet).
- **Bookkeeping.** `checked_on` gives the date. `sample` gives where the row came from: `reviewed` (the review
  files), `targeted` (a single fact settled on its page), or `audit-<date>-<seed>` (a sampled audit). `stratum` is
  set where an audit drew its sample by stratum.
- **Seeding.** `scripts/verify/seed_facts.py` seeds the register from what the repository already records as checked
  against a cited page:
  - the human reviewer's rows in `data/review/reviewed.md`, `act_bills.tsv`, `bill_file_facts.tsv`,
    `name_slips.tsv` and `session-dates.md`;
  - single facts the journals settle (the validator's round 92 overrides, among others).
- **Independence.** Seeds take their expected values and citations from those records, never from the index they
  are checked against. A later reading of the same change in `reviewed.md` replaces an earlier one, as the index does.
- **What it leaves out.** It leaves out rows settled only by machine readers or by Legislative Council's table, and
  corrections that are not one field (sponsor lists, file moves).

### 2. The regression gate

`scripts/verify/check_facts.py` checks every register row against a build:

- **Resolving the key.** The key must name exactly one row. A key that names none, or more than one, is
  `unresolved`, a failure of its own kind: the fact can no longer be found, or the key no longer tells rows apart.
- **Comparing the field.** The field must hold the expected value, else the row is `fail`. Values are compared as
  text: NULL equals empty, and 51 equals "51".
- **Shape.** A row whose own shape is wrong is `invalid`: no source, a row id in its key, an unknown `checked_by`.
- **Exit and report.** It prints the counts and exits 1 on any fail, unresolved or invalid row. It writes a JSON
  report.

`scripts/build_dist.sh` runs it after every build, through `scripts/verify/verify_build.py`:

- It merges the counts and the register's sha256 into `MANIFEST.json` as `"verification"`. The artifact's own
  sha256 is unchanged, because the index is only read.
- It ends the build with exit 1 when a fact fails. The artifact and manifest are left in place to look at.

`scripts/stage_release.sh` refuses a build whose manifest records a failing fact or a consistency rule over its threshold (`--allow-invariants` for a dry run). `tests/test_verify.py` holds the
same check as a pytest test, marked `dist`, which is skipped where no index is built. `AZLEX_DB` points it at
another build.

### 3. The consistency rules

`scripts/verify/invariants.py` holds the rules.

- **What a rule is.** Each rule is a named SQL query that returns the rows breaking it, with a description and a
  threshold. The threshold is 0, unless the rows a rule finds now are explained. Then it is set to their count, and
  the explanation and its date are written beside it.
- **The rules.** They cover:
  - elections: county figures add up to the votes;
  - floor votes:
    - counts within the chamber's seats;
    - a passed override has two-thirds of the seats;
    - a passed roll call has more yes than no;
    - the date falls within the session;
  - acts:
    - signed on or after the session convened, and on or before the effective date;
    - chapters unique in a session;
    - a bill enacted once;
    - chapter gaps, outside a list of gaps each checked on the page;
  - amendments: a committee's or a floor sponsor's, not both;
  - people: one district for a person in a session and chamber, unless a member change explains it;
  - ballot measures: passed when yes > no;
  - summaries: bill types the session uses;
  - dates: real calendar days;
  - sessions: convened on or before sine die;
  - provenance: every row of a table that carries `source_url` has one (one rule for each such table).
- **Seats.** A chamber's seats come from the project's own count (`journal_votes.seats`), not from a constant
  written again here.
- **In the build.** Each build records every rule's count and threshold in `MANIFEST.json`. Rules over their
  threshold are listed. In the build they only report; holding them to their thresholds is a release criterion.

### 4. A sampled audit for each release, with published error rates

- **The sample.** Each release is audited on a sample of facts drawn at random, or by fixed bill numbers and pages,
  never from the index's own lists of what it holds. The sample can be stratified by table and era. The audit is
  named by its date and seed.
- **Verdicts.** Each fact gets one: agrees, index-wrong, ambiguous, unverifiable or index-missing. index-missing (added
  2026-12-02) is a row or a value the source has and the index lacks: a gap in coverage, not a wrong value.
- **Loading.** `scripts/verify/import_audit.py` loads the findings:
  - Agreeing facts join the register.
  - Wrong ones go to `data/verify/known_errors.tsv` until fixed. `--mark-fixed` then dates the fix and puts the fact
    in the register. The known error stays, so the audit's error count is durable.
  - Ambiguous and unverifiable facts go to `data/verify/audit_unsettled.tsv`. So do index-missing facts, with their
    verdict; their keys name the row as it would be keyed, so they resolve to no row until the gap is filled.
  - Each audit's findings file is kept in `data/verify/audits/`, and its design (random, targeted or fixed-number),
    sources and caveats in `data/verify/audit_samples.tsv`.
- **The accuracy page.** `scripts/verify/accuracy_report.py` writes `docs/data-release/ACCURACY.md` from those three
  files.
  - Each stratum gets n (agrees plus index-wrong), its errors, the rate and its Wilson 95% interval. Ambiguous and
    unverifiable facts are counted beside n.
  - An era is 1912-1966, 1967-1996 or 1997 on.
  - Missing facts are counted as completeness (held over looked for, with its own Wilson interval), apart from n and
    the error rate.
  - Each audit is labelled with its design and caveats. Only a random audit's rates speak for the index. A targeted
    or fixed-number audit's total is given as counts, not a rate, and it is not held to the 5% bar.
  - The page states its method, and says so when no audit has been loaded.

### 5. Evidence rules

- A fact counts as verified only when it is checked against a primary or reputable source, with the URL and the page
  cited. Primary sources include the session-law volume, the journals, the Secretary of State's canvass and
  publicity pamphlet, and azleg.gov. Reputable sources include Legislative Council's tables and the State Library.
- A model's memory never verifies anything.
- apps.azleg.gov, seen in the user's browser by the validator, is allowed as evidence for a fact (`checked_by`
  `validator-official-site`). It is never imported as data (ADR 0004).
- The register and the pages it produces use generic roles ("a human reviewer", "the validator") and hold no
  private details.

### Release criteria

A build may be released when all three hold:

1. Every register fact passes: no fail, unresolved or invalid row.
2. Every consistency rule is at or under its threshold.
3. Every table and era whose audited error rate has a Wilson upper bound over 5% gets a caveat in the tools' output,
   or is named in `ACCURACY.md` as needing one.

## Consequences

- A fix the human reviewer made can no longer come undone silently: the next build fails on it.
- A fact that a build no longer holds (because a source is not yet fetched, or a key changed shape) also fails the
  build, as `unresolved`. A missing fact is not a pass.
- Every new correction in `data/review/` should be re-seeded into the register (`seed_facts.py` adds new ids and never
  changes rows already there). Every validator finding that a page settles can be added as a `targeted` row with its
  citation.
- A rule's threshold is a promise about today's data. When a fix lowers a rule's count, the rule reports `under`,
  and the threshold should be lowered with it.
- The register is not a random sample, so it gives no error rate. Only the audits do. The accuracy page says this
  until an audit is loaded.
- First run, on the build of 2026-12-01 (`dbc16ee0`, uncommitted changes; 551 facts):
  - 550 facts pass; one is unresolved: 2024 SB1162's adopted House Commerce amendment. The file is held locally
    (fetched 2026-12-01, before that build), but that build's code did not index it; the next build shows
    whether the current code does.
  - Five consistency rules are over their threshold. They are open findings for the release, recorded in
    `docs/release-checklist.md`.
- First audits, loaded 2026-12-02 against the same build (`data/verify/audits/`):
  - two random (seed 1208): elections, ballot measures and acts (469 facts agree, 0 wrong); legislators (241 agree,
    1 wrong: a party letter; 3 missing roles or member changes);
  - one targeted (known facts): only the 4 items settled on a cited page are loaded, since the other agreements
    rested on a list written from memory. One is wrong (Governor Bolin's death, 8/78 for 3/78);
  - one fixed-number (the validator's round 94): it recorded its matches as counts, so only the items it named are
    loaded (4 agree, 5 missing).
