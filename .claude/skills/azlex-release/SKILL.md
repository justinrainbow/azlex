---
name: azlex-release
description: Cut a release of the azlex data artifact. Use when asked to build the release, refresh dist/, publish the index, or prepare the artifact and skill for the data repository.
---

# Cutting a release

A release is the folder `dist/` (ADR 0006): the SQLite index
`azlex.sqlite`, `MANIFEST.json`, and `skill/azlex-statutes/`, the consumer
skill with its coverage statement filled in from the manifest (ADR 0011).
The data repository (`justinrainbow/azlex-data`) publishes these as the
assets of a GitHub release; `azlex-mcp fetch-data` downloads them.

## Steps

1. Make sure the inputs are current: the session-law `sections/` trees
   reflect the current splitter, the compilations reflect the feeds
   (`uv run azlex-render` after a crawl), and the session files made from
   other sources are regenerated (the table in `azlex-resplit-rebuild`).
2. `scripts/build_dist.sh` (about 8 minutes on an M-series laptop). It rebuilds the index from
   `ars/`, validates cited section numbers against the compilations, writes
   the manifest and renders the skill copy.
3. Read `dist/MANIFEST.json`:
   - `stats.validation`: `eligible_titles`, `checked`, `corrected`,
     `unknown`. A jump in `unknown` means the compilations lost coverage or
     the parser started producing bad numbers.
   - `stats.validation.council`: Legislative Council's Table of Sections
     Affected against the parser (2005 on): `matched`, `promoted`,
     `corrected`, `added`, `renumbered_by_council`, `not_listed`. A rise in
     `added` or `not_listed` means the parser lost recall or the table
     reader misread a layout; compare with the last release.
   - `sessions_with_acts[].recall`: every session should be above 0.95.
   - `compilations`: years and section-file counts; compare with the last
     release.
   - `bytes`: watch the database size (ADR 0005).
4. Open `dist/skill/azlex-statutes/SKILL.md` and confirm the block between
   `<!-- coverage:start -->` and `<!-- coverage:end -->` holds real figures
   and the build date. The source skill in `skills/` keeps the template;
   never edit the copy.
5. Smoke the server against the new file:
   `uv run azlex-mcp --db dist/azlex.sqlite` from a client, or in process
   via `azlex_mcp.store` (`get_section("13-3601", "2003")`,
   `get_act("2023", chapter="130")`, `search("groundwater", "acts")`).
6. Commit with the numbers in the message, the way earlier releases did:
   the probe totals (chapters found, gaps, dups, units), validation counts
   and artifact size. Commits are not signed (signing is off in this
   repository); commit as configured.
7. Stage the release files from the build's own folder:
   `scripts/stage_release.sh <tag> dist/<name>` (tags look like
   `v2026.10.23`; the folder defaults to `dist/`, which may hold another
   build by then) refuses a build with a failing register fact or a
   consistency rule over its threshold (`--allow-invariants` for a dry run),
   then puts `azlex.sqlite`, `MANIFEST.json` and
   `azlex-statutes-skill.zip` (written by `scripts/skill_zip.py`: files
   only, reproducible) in `dist/release/<tag>/` and checks the checksum.
   Never upload `dist/` itself: it holds build logs and probes. Before this,
   the gates of `docs/release-checklist.md` ("Making a release", step 1.6:
   the sweeps under `scripts/verify/`).
8. Only with the user's explicit go-ahead, and only after the open items in
   `docs/release-checklist.md` are settled:
   `gh release create <tag> --repo justinrainbow/azlex-data dist/release/<tag>/*`.
   `azlex-mcp fetch-data` downloads the latest release of that repository.
   Never publish the PDFs.
