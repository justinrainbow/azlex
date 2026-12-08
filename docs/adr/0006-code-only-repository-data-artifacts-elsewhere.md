# ADR 0006: This repository holds code; data artifacts live elsewhere

- Status: accepted
- Date: 2026-10-17

## Context

The derived data is large (hundreds of MB of Markdown, a SQLite index of
comparable size) and changes every session. The scanned PDFs are 7 GB and
were fetched by hand through a Cloudflare wall. The sources are public
domain, so redistribution is lawful, but mixing data into the code
repository would make it unwieldy and blur licensing.

## Decision

This repository contains code, tests, documentation and small hand-curated
data (session dates). Generated data (`ars/`, feeds, caches, `dist/`) is
ignored by git. In the first release the artifacts are built locally into
`dist/` (the SQLite index and a manifest). Their public home, a data
repository or object storage with versioned releases, is decided once the
OCR and crawl have settled. The PDFs are not redistributed; the OCR cache
and Markdown may be.

## Consequences

- Users rebuild the data from the sources or download a released artifact;
  the README documents both.
- Licensing is simple: code under a permissive license, data marked public
  domain with source pointers in every file's front matter.
- The MCP server must be able to find a database by path or environment
  variable rather than assuming it is in the repo.

## Update (2026-10-23)

The data repository exists: `justinrainbow/azlex-data` (private for now).
Each data release is a GitHub release there whose assets are
`azlex.sqlite`, `MANIFEST.json` and the rendered skill, collected by
`scripts/stage_release.sh`; `azlex-mcp fetch-data` downloads the latest
release and checks the sha256 the manifest records. Whether the Markdown
archive is published there too is decided with the licensing.

The licensing consequence above no longer stands as written. Statute text
from azleg.gov is the State's, but the scans come from the Arizona Memory
Project, and some printed material (pre-1997 effective dates, message
text) is not yet cleared for publication. No licence is claimed for the
data, in the manifest or elsewhere, until that review is done
(`docs/release-checklist.md`).
