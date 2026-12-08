# ADR 0012: A browser app in `web/`, in Node, that reaches the index only through the MCP server

- Status: accepted (amends ADR 0008)
- Date: 2026-10-27

## Context

The index's status (what each compilation and session holds, when it was
built, what it was built from) is visible only through the `coverage` tool or
by querying SQLite by hand. Questions about a statute, act or person go
through an agent. A browser view of both is wanted, for the developer and for
a non-developer reader of the data.

ADR 0008 kept index access in one language: `azlex_mcp/store.py` holds all the
query logic, and every tool returns the `result`/`coverage`/`caveats`
envelope. A web app that read SQLite itself would duplicate that logic and
drift from it. A separate repository was considered. But the app's API is the
tool contracts, so a change to a tool and the screens that use it should land
in one commit. A shared read-only pipeline-status command
(`azlex-status --json`) will also serve both the app and the crawl-monitor
agent.

## Decision

- The app lives in `web/`. It is a Node 24 / TypeScript package: a Hono server
  and a Vite + React frontend.
- The server is an MCP client. It spawns `uv run azlex-mcp --db <index>` over
  stdio and passes an allow-listed set of tool calls through unchanged. It
  never opens the SQLite index, which stays read-only in the Python child
  (`store.open_db`, `?mode=ro`).
- The app's only other inputs are `dist/MANIFEST.json` and, later,
  `azlex-status --json`. Both are read-only.
- When the manifest's `sha256` changes, the server respawns the child. The
  build replaces the index with `os.replace`, so an open connection keeps
  reading the old file until then.
- The server binds to 127.0.0.1 and makes no outbound requests (ADR 0004).
  Source URLs are plain links.
- Every result view shows the envelope's `coverage` and `caveats` (ADR 0003).

## Consequences

- The repository has a second toolchain, confined to `web/`. The Python
  wheel lists its packages explicitly, so `web/` never enters it, and
  `web/node_modules/` and `web/dist/` are ignored.
- A change to a tool's shape breaks the app in the same CI run. A Node job
  runs when `web/` or `azlex_mcp/` changes.
- The app needs `uv` and a built or fetched index, exactly like the server.
- Moving to the server's HTTP transport later (ADR 0008's hosting phase)
  changes only `web/server/mcp.ts`.
