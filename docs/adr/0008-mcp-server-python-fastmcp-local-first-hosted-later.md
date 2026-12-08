# ADR 0008: The MCP server is Python with FastMCP in this repository, local-first, hosted later

- Status: accepted
- Date: 2026-10-17

## Context

The tooling is a Python project managed with uv. The first users run agents
locally (Claude Code and similar). Hosting for other people and agents is
wanted eventually but not needed for the first release. A TypeScript server
would be easier to publish to npm but would duplicate the index access code
in a second toolchain.

## Decision

The server lives in this repository as the `azlex_mcp` package, built on the
official Python MCP SDK's FastMCP, exposed as `uv run azlex-mcp` over stdio.
It reads the SQLite index found via `--db` or the `AZLEX_DB` environment
variable. Results share one envelope: `result`, `coverage`, `caveats` (ADR
0003). Large texts are returned on request and paged, never by default.
Hosting (HTTP transport, auth, a published database) is a later phase.

## Consequences

- One language, one test suite, one release.
- Installation for others is `uv run` plus a database file until hosting
  exists; the README carries an example `.mcp.json`.
- Tool contracts are designed so that moving to HTTP transport changes
  nothing in their shape.

## Update (2026-11-22)

The server is built on the official Python MCP SDK's `MCPServer` (`mcp.server.mcpserver`), the SDK's current name
for the FastMCP it began with; the decision (Python, in this repository, local-first) stands. The index is found in
this order: `--db`, `$AZLEX_DB`, `dist/azlex.sqlite` in a checkout that built it, then the copy `azlex-mcp
fetch-data` saved in the data folder (`$AZLEX_DATA_DIR` or the per-user one). Installation for others is `uvx
azlex-mcp` plus `uvx azlex-mcp fetch-data`, which downloads and checks the latest data release; `uv run` is the
way from a checkout, and until the package and the data release are published (ADR 0006) that is the only way.
Hosting is still a later phase.
