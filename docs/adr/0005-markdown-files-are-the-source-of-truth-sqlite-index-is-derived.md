# ADR 0005: Markdown files are the source of truth; the SQLite index is derived and disposable

- Status: accepted
- Date: 2026-10-17

## Context

The archive is a tree of about 190,000 Markdown files with YAML front
matter: one per compiled section per year, one per PDF page, one per act
unit. Files are easy to inspect, diff, version and regenerate, but the join
needs indexes, full-text search and cross-references that files cannot give
quickly.

## Decision

The `ars/` tree stays the single source of truth and the only thing the
ingest and render steps write. A SQLite database is built from the tree by
`azlex-index`, from scratch on every run, and is never edited by hand or by
the server. It holds section versions, coverage, sessions, acts, change
events and FTS5 indexes (full text over the newest version of each section
and over act units from 1997 on). The MCP server reads only the database.

## Consequences

- Any rule change is applied by re-running the ingest and the index; nothing
  needs migrating.
- Database size is watched: FTS is limited to what the join needs, bodies are
  stored once, and the size is printed after each build. If it outgrows a
  single file, the storage is revisited.
- Bugs in the index are fixed in the builder, never patched in the data.
