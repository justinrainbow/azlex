# azlex web: plan

> **Historical.** This is the plan as decided on 2026-10-27, kept for its reasons. The app has moved on since: about
> 30 tools, not 14; `@modelcontextprotocol/client`; charts drawn by hand in SVG and HTML, not a chart library; five
> kinds of search; `/acts/:session/:chapter`; no members route; coverage in a closed disclosure, not a strip; no
> component tests (vitest runs in node, the browser tests in Playwright). The code, `DESIGN.md` and `README.md` are
> current where they differ from it.

A local, browser-based view of the azlex index. It answers two questions: what
the index holds right now and how far the pipeline has got, and what the index
says about a given statute, act, bill, person or session.

Status: decisions made 2026-10-27 (section 8). The app lives in `web/` of the
azlex repository (ADR 0012). Milestones 1-5 (phases 1-3) are built.

## 1. The decision: how the app reaches the index

The index is `dist/azlex.sqlite`. It is about 1 GB and is rebuilt several
times a day. All the query logic lives in `azlex_mcp/store.py` (about 1,500
lines): resolving `as_of` dates, version selection, snippets, caveats. Every
tool returns the same envelope, `{result, coverage, caveats}`. ADR 0008 kept
index access in one language on purpose, so the app does not re-implement
any of it.

| Option                        | How                                                                                                                                                                                      | Verdict                                                                                                               |
| ----------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------- |
| **A. Node as an MCP client**  | A Node server uses `@modelcontextprotocol/sdk` to spawn `uv run azlex-mcp --db …` over stdio and calls the 14 tools. The browser talks to the Node server over a small JSON API.         | **Chosen.** Needs no change to the Python code, reuses the envelope exactly, and stays correct as `store.py` changes. |
| B. MCP over HTTP              | Run `azlex-mcp` with the SDK's `streamable-http` transport (supported by `MCPServer.run`; it needs a `--transport` flag added to `main()`) and let Node, or the browser itself, call it. | Later: this is the "hosted later" path in ADR 0008.                                                                   |
| C. Thin Python HTTP layer     | A FastAPI/Starlette app over `store.*`, with a static frontend.                                                                                                                          | Not chosen: it duplicates what MCP already gives.                                                                     |
| D. Node reads SQLite directly | `better-sqlite3` against the index.                                                                                                                                                      | **Rejected.** It would duplicate `store.py` and drift from it.                                                        |

Option A in practice:

- `server/mcp.ts` keeps one long-lived `Client` with a `StdioClientTransport`
  (command `uv`, args `run --directory <repo root> azlex-mcp --db <AZLEX_DB>`).
  `callTool(name, args)` parses the tool's JSON text content back into the
  envelope.
- **Rebuild handling.** `azlex_tools/index.py` builds into `azlex.sqlite.tmp`
  and then calls `os.replace` onto the real path, so the app never sees a
  half-written file. The child's open connection, though, keeps reading the
  old inode until the child is restarted. `scripts/build_dist.sh` writes
  `MANIFEST.json` after the database, so the server watches the manifest's
  `sha256`, checking at most every 30 s. When it changes, the server respawns
  the MCP child and tags responses with the new `built_at`.
- Calls are serialized through one child. That's fine for one user; add a small
  pool only if it ever matters.

## 2. Stack

- **Node 24**, TypeScript, ESM.
- **Server:** Hono on `@hono/node-server`. It's small, typed, and has easy
  static serving.
- **Frontend:** Vite + React + TanStack Query (for caching and refetch on
  rebuild) + React Router. Use plain CSS with tokens. No heavy UI kit.
- **Charts:** Observable Plot or uPlot, used for the coverage heat-map and the
  pipeline progress bars.
- **Diffs:** `diff_section` already returns the diff, so it just needs
  rendering.
- `npm run dev` runs Vite and the API together. `npm start` serves the built
  frontend from the same Hono process.

Config comes from the environment. `AZLEX_DB` defaults to
`../dist/azlex.sqlite` (the repository's `dist/`). In a worktree, which has no
`dist/`, set it to the main checkout's copy. `PORT` defaults to 5180. The
repository root is `web/..`.

## 3. Ground rules

1. **Show coverage and caveats on every result, never tucked away.** Each
   result view gets a caveat banner and a coverage strip. `snapshot_gap` and
   similar caveats render as warnings next to the text they qualify. This is
   the server's own instruction ("always relay coverage and caveats") and
   ADR 0003's "honest uncertainty". A snapshot year is evidence for that year
   only, and the UI must say so wherever it shows a year's text.
2. **Read-only, everywhere.** The app never writes to the index, the archive,
   feeds or logs. It never starts, stops or restarts a spider, an OCR run or a
   build. At most it shows the command a person would run.
3. **No outbound fetches.** The app does not contact azleg.gov, the Wayback
   Machine, Arizona Memory or anything else (ADR 0004). Source URLs in results
   are plain links the user can click.
4. **Localhost only.** Bind to `127.0.0.1`. Authentication and hosting are out
   of scope until ADR 0008's hosting phase.
5. **Point at the index, never copy it.** Use `AZLEX_DB` and expect the file
   to be replaced underneath the app. The read-only open already happens in
   the MCP child: `store.open_db` connects with `?mode=ro`. The app itself
   never opens SQLite.

## 4. Phases and screens

### Phase 1: index status (from the `coverage` tool and `MANIFEST.json`)

**Dashboard** (`/`)

- Build card: `built_at`, `git_sha`, artifact `sha256` and size (from
  `MANIFEST.json`), plus a "rebuilt N minutes ago" indicator that refreshes
  when the server detects a new build.
- Counts: sections, section versions, acts, act sections, cites, members,
  officials, governor messages, vetoes, ballot measures and committees (from
  `result.build` in `coverage`).
- Validation and summary stats: `validation` (checked, corrected, unknown,
  council matched/added/renumbered) and `summaries` (entries, attached,
  vetoed), shown as small labelled numbers rather than charts.

**Compilations** (`/compilations`)

- One row per compilation year: sources (wayback/live), `section_files`,
  `archived` vs `listed`, titles. Show a ratio bar where `listed` is known.
- Heat-map of compilation year × title for archived/listed, from
  `coverage(year=…)` for each year (cached). Clicking a cell opens that
  title's sections for that year.

**Sessions** (`/sessions`)

- 244 sessions, 1912 to 2026: acts indexed, parser recall, the general
  effective date and its source, and the source note. The exceptions list
  (recall under 1, no acts, OCR-read dates) appears first as a callout. Filter
  by legislature, year range and "exceptions only".
- Session detail comes from `coverage(session=slug)` and links to
  `get_legislature`, `get_committees`, `get_vetoes` and
  `get_governor_message` for that session.

**Sources** (`/sources`)

- Renders `MANIFEST.json` `sources` (publisher, what each provides,
  `cite_as`, rights) and `second_readings` (models and image counts).

### Phase 2: query

| Screen                                    | Tools                                                 | Notes                                                                                                                               |
| ----------------------------------------- | ----------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------- |
| Search (`/search?q=`)                     | `search` (kind, year range, limit)                    | Tabs for sections, acts and messages. Snippets keep the `[match]` highlights.                                                       |
| Section (`/ars/:section`)                 | `get_section`, `get_section_history`, `get_citations` | Shows the text as of a date picker or a chosen version. A timeline of versions × the acts that changed them. Citations in and out.  |
| Section diff (`/ars/:section/diff?a=&b=`) | `diff_section`                                        | Picks two years or versions from the history timeline.                                                                              |
| Act (`/acts/:year/:chapter` or `?bill=`)  | `get_act`                                             | The sections it touched, linking to section pages, plus its staff summaries. Full text only when requested (`include_text`), paged. |
| People (`/people?name=`)                  | `find_person`, `get_officeholders`                    | Service history across sessions.                                                                                                    |
| Legislature (`/sessions/:slug/members`)   | `get_legislature`, `get_committees`                   | Filter by chamber, district and party.                                                                                              |
| Vetoes and messages                       | `get_vetoes`, `get_governor_message`                  | Messages are paged with `offset`/`max_chars`.                                                                                       |
| Ballot measures                           | `get_ballot_measures`                                 | By year or number.                                                                                                                  |

Large texts follow the server's paging (`max_chars`, `offset`) and are never
fetched whole by default.

### Phase 3: pipeline status (read-only)

This shows what the `crawl-monitor` agent reports, as a live page. Reuse its
rules instead of re-deriving them: `.claude/agents/crawl-monitor.md` lists
every file, the totals, and the gotchas (feeds lag the log, `pgrep` counts
two processes per spider, disk-queue `Errno 22` failures, the 720 pages a day
pace).

- **Live crawl:** process up or down, the last log line, distinct sections
  out of 25,157, titles complete, a projected finish date.
- **Wayback crawl:** pages, rate, retries, titles covered.
- **OCR cache:** volumes complete out of 279, pages out of 139,149, volumes
  not yet split, newest arrival.
- **Builds:** the latest `dist/_build_*.log` and `dist/_probe_*.txt`, and the
  gap and duplicate counts over time from the probes, as a chart.

Implementation (decided): a shared, read-only `azlex-status --json` command
in the Python package. It runs only the agent's approved checks (`pgrep`,
`tail`, reading the JSONL feeds, `scripts/ocr/cached_volumes.py`). This app and
the crawl-monitor agent both call it, so the logic lives in one place. The
app caches its output for about 60 s, because feed scans are not free.

### Phase 4 (optional)

- Moving to option B (HTTP transport) by adding a `--transport` flag to
  `azlex-mcp`.
- An "ask" box that hands a question to Claude with the azlex MCP attached.
  This is a separate decision with its own cost and privacy questions.

## 5. Layout

```
web/                      # in the azlex repository
  PLAN.md
  package.json            # one package: Vite frontend + Hono server
  server/
    index.ts              # Hono app, /api routes, static serving
    mcp.ts                # MCP client, respawn-on-rebuild, callTool
    manifest.ts           # reads dist/MANIFEST.json, stat of the index
    pipeline.ts           # phase 3, calls azlex-status --json
  src/
    routes/…              # Dashboard, Compilations, Sessions, Search, Section, Act, …
    components/Envelope.tsx   # renders caveats + coverage for any result
  tests/
```

API shape: `GET /api/tool/:name?…` passes through to an allow-listed set of
the 14 tools and returns the envelope unchanged, plus `GET /api/build`
(manifest + stat) and `GET /api/pipeline`. Pass-through keeps the server thin.
The tool contracts are the API.

## 6. Testing

- Server: run `mcp.ts` against a small fixture index, built in test setup by
  `build_synthetic_index(root, db)` from the repository's `tests/conftest.py`.
  Also test respawning when the manifest changes.
- Frontend: component tests for `Envelope` (every caveat type renders), plus
  a Playwright smoke test that loads the dashboard, runs a search and opens a
  section.
- Contract check: a test that calls each tool once and validates that the
  envelope keys exist, so a change to a tool shows up here at once.
- CI: a separate Node job that runs only when `web/` or `azlex_mcp/`
  changes.

## 7. Milestones

1. Scaffold, MCP client and `/api/build`, with a dashboard showing the build
   card and counts.
2. The Compilations, Sessions and Sources screens (the end of phase 1).
3. Search and the Section page with history and the diff.
4. The Act, People, Legislature, Vetoes and Ballot measures screens.
5. `azlex-status --json`, then the pipeline status screen.

## 8. Decisions (2026-10-27)

1. **Status scope:** index coverage first (phase 1). Pipeline status is
   phase 3.
2. **Pipeline status logic:** a shared `azlex-status --json` in the Python
   package, called by this app and by the crawl-monitor agent.
3. **Transport:** stdio first (option A). HTTP comes later.
4. **Repository:** `web/` inside azlex. Tool-contract changes and the screens
   that use them land in one commit, and the tests reuse the synthetic index.
   See ADR 0012.
5. **Audience:** the query screens should make sense to a non-developer policy
   reader: plain-language caveats, with citations in the manifest's `cite_as`
   formats.
