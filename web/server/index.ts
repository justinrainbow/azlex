// azlex web: a local JSON API over azlex-mcp, plus the built frontend (ADR 0012).
//   GET /api/build             the build's identity (manifest + stat of the index)
//   GET /api/tool/:name?args   one azlex-mcp tool call; the envelope is returned unchanged
//   GET /api/titles            each title's name by number as runs of compilation years, read once per build from coverage
//   GET /api/pipeline          azlex-status --json for the data checkout (read-only; cached about a minute)
//   GET /api/tools             the tools the API allows (for a reader of the API; the pages do not call it)
// Any other /api/ path is a 404 in JSON, never the app's page.
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { serve } from "@hono/node-server";
import { serveStatic } from "@hono/node-server/serve-static";
import { Hono } from "hono";
import { hostGuard, liveAllowedHosts } from "./hosts.ts";
import { buildKey, readBuild, watchBuild } from "./manifest.ts";
import { Abandoned, AzlexMcp, Busy, IndexUnreadable, TOOLS, ToolError, ToolTimeout } from "./mcp.ts";
import { shownPaths } from "./paths.ts";
import { Pipeline } from "./pipeline.ts";
import { type TitleNameRuns, type TitleRow, titleNameRuns } from "../src/titleNames.ts";

const here = fileURLToPath(new URL(".", import.meta.url));
const repoRoot = resolve(here, "..", "..");
const db = resolve(process.env.AZLEX_DB ?? resolve(repoRoot, "dist", "azlex.sqlite"));
const port = Number(process.env.PORT ?? 5180);
// the checkout holding the logs, data/, ars/ and dist/: by default the one whose dist/ holds the index
const dataRoot = resolve(process.env.AZLEX_ROOT ?? dirname(dirname(db)));

// tool parameters typed int (or str | int, where a bare number means a year) in azlex_mcp/server.py; a test checks
// both lists against the tools' own schemas (tests/api.test.ts)
export const NUMERIC = new Set([
  "as_of",
  "version",
  "max_chars",
  "year_from",
  "year_to",
  "limit",
  "year_a",
  "year_b",
  "version_a",
  "version_b",
  "district",
  "offset",
  "year",
  "number",
  "year_or_slug",
  "title",
  "compilation_year",
  "fiscal_year",
  "act_id",
  "election_year",
  "measure_year",
  "measure_number",
  "amended_since",
]);
// tool parameters typed str | int that the web passes as the string the address holds: get_act's chapter ("130",
// "PROP-207") takes a number too since 2026-12-09, and get_appropriations' chapter is a string only, so "chapter"
// is not in NUMERIC (tests/api.test.ts allows these)
export const STRING_TOO = new Set(["get_act.chapter"]);
// tool parameters typed bool: only these turn "true"/"false" into a boolean, so a search for the word "false" is text
export const BOOLEAN = new Set([
  "include_places",
  "compact",
  "by_party",
  "bill_files",
  "by_year",
  "changes_only",
  "counts_only",
  "detail",
  "election_exact",
  "geometry",
  "include_citations",
  "include_committees",
  "include_coverage",
  "include_figures",
  "include_opinions",
  "include_officials",
  "include_pamphlet",
  "include_summaries",
  "include_text",
  "linked_only",
  "lists",
  "names_only",
  "near",
  "newest_first",
  "recesses",
  "strike_everything",
  "summary",
  "text",
  "timeline",
  "with_majority",
]);

// the most a request may ask of a tool: the store's largest limit, and more characters than
// any statute or act section holds (the page asks for a long statute whole)
const CAPS: Record<string, number> = { limit: 3000, max_chars: 2_000_000 };

/** Headers on every answer: no sniffed types, no framing by another site, no address sent on to another site. */
export const SECURITY_HEADERS = {
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "same-origin",
  "Content-Security-Policy": "frame-ancestors 'none'",
};

/** The HTTP status for a failed call, the same for every route: the index unreadable or missing, or too many calls
 * waiting, is the server's trouble now (503); a call that ran too long 504; a question the tool refused 400; the tool
 * or the child failing 502. */
export function errorStatus(e: unknown) {
  if (e instanceof IndexUnreadable || e instanceof Busy || e instanceof Abandoned) return 503;
  if (e instanceof ToolTimeout) return 504;
  if (e instanceof ToolError) return 400;
  return 502;
}

/** Query-string values to tool arguments: the numeric parameters and booleans typed, the rest as text; a limit or a
 * text size past its cap is brought down to it. */
export function toArgs(query: Record<string, string>): Record<string, unknown> {
  const args: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(query)) {
    if (BOOLEAN.has(k) && (v === "true" || v === "false")) args[k] = v === "true";
    else if (NUMERIC.has(k) && /^-?\d+$/.test(v)) args[k] = k in CAPS ? Math.min(Number(v), CAPS[k]) : Number(v);
    else args[k] = v;
  }
  return args;
}

// `root` is the data checkout: paths in /api/build and /api/pipeline are shown relative to it, or to ~
export function createApp(
  mcp: AzlexMcp,
  dbPath: string,
  pipeline?: Pipeline,
  root = dirname(dirname(dbPath)),
  hosts: string[] | (() => string[]) = liveAllowedHosts(
    resolve(here, ".."),
    process.env.NODE_ENV === "production" ? "production" : "development",
  ),
) {
  const app = new Hono();
  // no other site may frame the app, sniff a type or receive the page's address (a tunnel publishes it); first, so
  // the guard's own refusals carry them too
  app.use("*", async (c, next) => {
    await next();
    for (const [k, v] of Object.entries(SECURITY_HEADERS)) c.header(k, v);
  });
  // this machine, an address or a named tunnel only: no rebound domain reaches the tools (hosts.ts)
  app.use("*", hostGuard(hosts));
  /** An error's message with the home folder and the checkout's paths shortened, as /api/build shows them. */
  const errorBody = (e: unknown) => shownPaths({ error: e instanceof Error ? e.message : String(e) }, root);
  app.get("/api/pipeline", async (c) =>
    c.json(shownPaths(pipeline ? await pipeline.get() : { available: false, reason: "not configured" }, root)),
  );
  app.get("/api/build", async (c) => c.json(shownPaths(await readBuild(dbPath), root)));
  app.get("/api/tools", (c) => c.json([...TOOLS]));
  // each title's name by compilation year ("8": [{from: 1997, name: "Children"}, {from: 2013, name: "Child Safety"}]),
  // read once per build from coverage's full detail (a quarter of a megabyte the pages should not fetch for one
  // crumb); the cache turns over with the index's identity
  let titles: { key: string; names: Promise<TitleNameRuns> } | null = null;
  app.get("/api/titles", async (c) => {
    const b = await readBuild(dbPath);
    const key = buildKey(b);
    if (titles?.key !== key) {
      const names = mcp.call("coverage", { detail: true }).then((env) => {
        const comps = (env.result as { compilations?: { year?: number; titles_detail?: TitleRow[] }[] })?.compilations;
        return titleNameRuns(comps ?? []);
      });
      titles = { key, names };
      names.catch(() => {
        if (titles?.names === names) titles = null;
      });
    }
    try {
      return c.json(await titles.names);
    } catch (e) {
      return c.json(errorBody(e), errorStatus(e));
    }
  });
  app.get("/api/tool/:name", async (c) => {
    try {
      // an answer can name a file of the checkout (coverage's compilation folders): shown as /api/build shows paths
      // the request's own signal: a call the reader abandoned before its turn is skipped, not run for no one
      return c.json(shownPaths(await mcp.call(c.req.param("name"), toArgs(c.req.query()), c.req.raw.signal), root));
    } catch (e) {
      return c.json(errorBody(e), errorStatus(e));
    }
  });
  // a misspelled API path is a JSON 404, not the app's page with a 200
  app.all("/api/*", (c) => c.json({ error: `no such API path: ${c.req.path}` }, 404));
  return app;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const mcp = new AzlexMcp(repoRoot, db);
  const app = createApp(mcp, db, new Pipeline(repoRoot, dataRoot), dataRoot);
  if (process.env.NODE_ENV === "production") {
    app.use("/*", serveStatic({ root: resolve(here, "..", "dist") }));
    app.get("*", serveStatic({ path: resolve(here, "..", "dist", "index.html") }));
  }
  // the coverage detail (the Compilations heat map, Index status) takes seconds the first time a child reads a
  // database and is cached after (azlex_mcp, 1b8d5ab): read it once at start and after each new build, so no
  // reader waits on it
  const warm = () =>
    void mcp.call("coverage", { detail: true }).catch((e) => console.error(`coverage warm-up failed: ${e}`));
  warm();
  // a new build: the next call finds the build key changed and restarts the child itself (mcp.ts), so the watcher
  // only warms it, rather than restarting it a second time
  watchBuild(db, (b) => {
    console.log(`new build ${b.sha256?.slice(0, 12)} (${b.built_at}); warming azlex-mcp on it`);
    warm();
  });
  serve({ fetch: app.fetch, hostname: "127.0.0.1", port }, (info) => {
    console.log(`azlex web API on http://127.0.0.1:${info.port}  (index: ${db}; pipeline: ${dataRoot})`);
  });
  const stop = () => void mcp.close().finally(() => process.exit(0));
  process.on("SIGINT", stop);
  process.on("SIGTERM", stop);
}
