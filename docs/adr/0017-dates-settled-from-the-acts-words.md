# ADR 0017: Effective dates no rule reads are settled row by row from the acts' words, as machine readings, in a review file

- Status: accepted
- Date: 2026-12-13

## Context

The date rules (ADR 0007) read an act's own dating sections. Some dates turn on words no rule reads yet: a later act
repeals the version a change made before its day, or repeals or amends the act section that dated it, or the amended
clause gives a day no rule picks up. A release that moves many served days needs those found and fixed before it
ships, and a new rule for each shape is not always possible in time. Reading the words for each such change is. But a
reading is only as good as its reader, and these were read by machine, not by a person.

## Decision

- `data/review/date_settlements.tsv` holds one row per change settled this way: the act, the act section, the A.R.S.
  section (`*` for every section the act section changes by that action) and the action, then the settlement, the
  repealing act where there is one, the act's words the row rests on, quoted (`...` marks words left out), and who
  settled it. The settlements are `never in force` (with the repealing act), `date D kind` (optionally `uncertain`,
  and `not retroactive` to drop an applies-from day), `uncertain` and `note`.
- A row is allowed only where the date the rules give is wrong or unsettled by the act's own words, and only for a
  change this release moves (its served day or applies-from day differs from the last release's). Every row today is a
  machine reading: its `settled_by` says "read by machine, not checked by a person", and the loader refuses a row
  that does not say it is a machine reading. A row is no finding a person made, and the release notes and ACCURACY.md
  say so.
- The file is applied last of the dating steps (`index.build`: after the reviewed rows, Council's event days, the
  conditions on other bills, the amended dating sections and the part-section clauses), so a row overrides what the
  rules give, except on a change a person reviewed against the page (`data/review/reviewed.md`), which keeps the
  person's reading. A row's note goes on the change's basis, and the history serves it.
- The loader refuses a row out of form, a date that is no day, a kind the index does not use, and two rows on one
  change. It applies but reports (build log, manifest `validation.date_settlements`) a row that matches nothing, a row
  on a reviewed change, and a row whose day the rules already give. A test on the built index fails on the first two.
- `data/review/date_settlements_held.tsv`, in the same form, holds machine readings of dates the last release served
  and this one serves the same, believed wrong. It is not applied: a release does not change a served date it does not
  otherwise touch on a machine reading alone. It is kept so the next release's rules can be checked against it, and so
  the test of served dates can name its rows as known.
- A person confirms a row by checking the quoted words against the page and changing `settled_by` to say who checked
  it (a role, not a name); overturns one by deleting it, or by writing the row they read. A row leaves either file when
  a rule gives the same date (the build reports it as `already`), or when the change is read by a person into
  `reviewed.md`. A held row moves into the applied file only with a release that moves its date anyway, or on a
  person's check.

## Consequences

- Some served dates come from rows, not rules: 99 rows in 0.3.0, reaching 199 change rows (122 never in
  force, 46 dated, 5 marked uncertain, 26 noted). ACCURACY.md gives the file's count on every build, the manifest
  the change rows.
- The rows are a debt: each is a shape a rule should read. The held file is the next release's test set.
- A wrong row is served until someone finds it, as a wrong rule's output is; it differs in that the words it rests on
  are quoted beside it.
