// The API against a real azlex-mcp child on the synthetic index: the envelope must arrive unchanged.
import { copyFileSync, mkdtempSync, rmSync, utimesSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { afterAll, describe, expect, inject, it, onTestFinished } from "vitest";

import { BOOLEAN, NUMERIC, STRING_TOO, createApp } from "../server/index.ts";
import { readBuild, watchBuild } from "../server/manifest.ts";
import type { Envelope } from "../src/api.ts";
import type { Build } from "../src/build.ts";
import type { TitleNameRuns } from "../src/titleNames.ts";
import { AzlexMcp, TOOLS } from "../server/mcp.ts";
import { Pipeline } from "../server/pipeline.ts";
import { repoRoot } from "./setup.ts";

const db = inject("db");
const mcp = new AzlexMcp(repoRoot, db);
const app = createApp(mcp, db);
afterAll(() => mcp.close());

/** What a route answers: a tool's envelope, or the build, the titles, or an error. */
type ApiBody = Envelope & Partial<Build> & { error?: string };
/** A bill as search's bills kind lists it, in the fields these tests read. */
type BillHit = { bill: string; session_slug: string; chapter: string | null };

const get = async <T = ApiBody>(path: string) => {
  const res = await app.request(path);
  return { status: res.status, body: (await res.json()) as T };
};

describe("tool pass-through", () => {
  it("returns the coverage envelope", async () => {
    const { status, body } = await get("/api/tool/coverage");
    expect(status).toBe(200);
    expect(Object.keys(body).toSorted()).toEqual(["caveats", "coverage", "result"]);
    expect(body.result.build.sections).toBeGreaterThan(0);
  }, 60_000);

  it("keeps caveats on a section asked for as of a year between snapshots", async () => {
    const { body } = await get("/api/tool/get_section?section=13-4517&as_of=2010");
    expect(body.result.section).toBe("13-4517");
    expect(Array.isArray(body.caveats)).toBe(true);
    expect(body.coverage.chosen_compilation_year).toBeTypeOf("number");
  }, 60_000);

  it.each([
    ["search", "query=domestic&kind=all", ["sections", "acts", "messages"]],
    ["get_section_history", "section=13-4517", ["section", "snapshots", "events"]],
    ["get_citations", "section=13-4517", ["section", "acts", "sections"]],
  ])(
    "%s returns the envelope with the fields the screens read",
    async (tool, qs, keys) => {
      const { status, body } = await get(`/api/tool/${tool}?${qs}`);
      expect(status).toBe(200);
      expect(Object.keys(body).toSorted()).toEqual(["caveats", "coverage", "result"]);
      for (const k of keys) expect(body.result).toHaveProperty(k);
    },
    60_000,
  );

  it.each([
    ["get_act", "year_or_slug=2023&chapter=130"],
    ["get_act", "year_or_slug=2023&offset=1"],
    ["get_legislature", "year_or_slug=2023"],
    ["find_person", "name=Smith"],
    ["get_person", "person_id=bennett-ken-56-senate"],
    ["get_title", "title=13"],
    ["get_officeholders", "office=Governor"],
    ["get_vetoes", "year_or_slug=2023"],
    ["get_committees", "year_or_slug=2023"],
    ["get_governor_message", "year_or_slug=2023&max_chars=200"],
    ["get_ballot_measures", "year_or_slug=2023"],
  ])(
    "%s?%s answers with the envelope",
    async (tool, qs) => {
      const { status, body } = await get(`/api/tool/${tool}?${qs}`);
      expect(status).toBe(200);
      expect(Object.keys(body).toSorted()).toEqual(["caveats", "coverage", "result"]);
    },
    60_000,
  );

  it("diffs two snapshot years", async () => {
    const hist = await get("/api/tool/get_section_history?section=13-4517");
    const years = [
      ...new Set((hist.body.result.snapshots as { compilation_year: number }[]).map((s) => s.compilation_year)),
    ] as number[];
    expect(years.length).toBeGreaterThan(1);
    const { body } = await get(`/api/tool/diff_section?section=13-4517&year_a=${years[0]}&year_b=${years.at(-1)}`);
    expect(body.result).toHaveProperty("identical");
    expect(typeof body.result.diff).toBe("string");
  }, 60_000);

  it("refuses tools that are not azlex-mcp's", async () => {
    const { status, body } = await get("/api/tool/rm_rf");
    expect(status).toBe(400);
    expect(body.error).toMatch(/unknown tool/);
  });

  it("answers again after the child is respawned", async () => {
    await mcp.respawn();
    const { status } = await get("/api/tool/coverage");
    expect(status).toBe(200);
  }, 60_000);
});

describe("pipeline", () => {
  it("says so when no data checkout is configured", async () => {
    const { body } = await get("/api/pipeline");
    expect(body).toEqual({ available: false, reason: "not configured" });
  });

  it("runs azlex-status against a checkout, which may hold no pipeline at all", async () => {
    const empty = mkdtempSync(join(tmpdir(), "azlex-root-"));
    const withPipeline = createApp(mcp, db, new Pipeline(repoRoot, empty));
    const body = (await (await withPipeline.request("/api/pipeline")).json()) as {
      available: boolean;
      status: { ocr: unknown; crawls: Record<string, unknown> };
    };
    expect(body.available).toBe(true);
    expect(body.status.ocr).toBeNull();
    expect(Object.keys(body.status.crawls).toSorted()).toEqual(["ars_live", "ars_refresh", "ars_wayback"]);
  }, 120_000);
});

// the watch tests change the manifest and the index's time, so they work on a copy of both: the synthetic index is
// shared with every test file (manifest.test.ts reads its MANIFEST.json), and they may run in any order
const copied = () => {
  const dir = mkdtempSync(join(tmpdir(), "azlex-build-"));
  onTestFinished(() => rmSync(dir, { recursive: true, force: true }));
  const copy = join(dir, "azlex.sqlite");
  copyFileSync(db, copy);
  copyFileSync(join(dirname(db), "MANIFEST.json"), join(dir, "MANIFEST.json"));
  return copy;
};

describe("build", () => {
  it("reads the manifest beside the index", async () => {
    const b = await readBuild(db);
    expect(b.git_sha).toBe("test");
    expect(b.git_dirty).toBe(false);
    expect(b.built_at).toBe("2026-10-27T00:00:00+00:00");
    expect(b.error).toBeUndefined();
  });

  it("notices a new manifest sha", async () => {
    const seen: string[] = [];
    const copy = copied();
    const stop = watchBuild(copy, (b) => seen.push(b.sha256!), 50);
    await new Promise((r) => setTimeout(r, 120));
    const path = join(dirname(copy), "MANIFEST.json");
    writeFileSync(path, JSON.stringify({ sha256: "b".repeat(64), stats: {} }));
    await new Promise((r) => setTimeout(r, 200));
    stop();
    expect(seen).toEqual(["b".repeat(64)]);
  });

  it("notices an index patched in place under the same manifest", async () => {
    const seen: string[] = [];
    const copy = copied();
    const stop = watchBuild(copy, (b) => seen.push(b.index_mtime!), 50);
    await new Promise((r) => setTimeout(r, 120));
    const later = new Date(Date.now() + 60_000);
    utimesSync(copy, later, later);
    await new Promise((r) => setTimeout(r, 200));
    stop();
    expect(seen).toHaveLength(1);
  });
});

describe("title names", () => {
  it("gives each title's name once, from the compilations' indexes, and the same answer again from its cache", async () => {
    const a = await get<TitleNameRuns>("/api/titles");
    expect(a.status).toBe(200);
    expect(Object.keys(a.body).length).toBeGreaterThan(0);
    for (const [title, runs] of Object.entries(a.body)) {
      expect(title).toMatch(/^\d+$/);
      expect(runs.length).toBeGreaterThan(0);
      for (const r of runs) {
        expect(r.from).toBeTypeOf("number");
        expect(r.name).toBeTypeOf("string");
      }
    }
    const b = await get("/api/titles");
    expect(b.body).toEqual(a.body);
  }, 60_000);
});

describe("bills in search", () => {
  it("finds a bill by its short title's words, passed or not, and says what it became", async () => {
    const { status, body } = await get("/api/tool/search?query=never%20enacted&kind=bills");
    expect(status).toBe(200);
    const bills = body.result.bills as BillHit[];
    expect(bills.map((b) => b.bill)).toContain("SB1999");
    const b = bills.find((x) => x.bill === "SB1999")!;
    expect(b.session_slug).toBe("56th-legislature-1st-regular-session");
    expect(b.chapter).toBeNull();
    const enacted = await get("/api/tool/search?query=victims&kind=bills");
    const sb = (enacted.body.result.bills as BillHit[]).find((x) => x.bill === "SB1454");
    expect(sb?.chapter).toBe("199");
  }, 60_000);
});

describe("the hosts the API answers", () => {
  const guarded = createApp(mcp, db, undefined, undefined, ["tunnel.example.dev"]);
  const status = async (host: string, init: RequestInit = {}) =>
    (await guarded.request("/api/tools", { ...init, headers: { host, ...(init.headers as object) } })).status;
  it("answers this machine, an address on the network and the tunnel named in ALLOWED_HOSTS", async () => {
    expect(await status("localhost:5173")).toBe(200);
    expect(await status("127.0.0.1:5180")).toBe(200);
    expect(await status("[::1]:5180")).toBe(200);
    expect(await status("192.0.2.10:5173")).toBe(200);
    expect(await status("tunnel.example.dev")).toBe(200);
  });
  it("refuses a foreign host before any route, as a rebound domain would arrive", async () => {
    expect(await status("evil.example")).toBe(403);
    expect(await status("tunnel.example.dev.evil.example")).toBe(403);
  });
  it("refuses a change asked from a foreign origin", async () => {
    expect(await status("localhost:5173", { method: "POST", headers: { origin: "https://evil.example" } })).toBe(403);
    expect(await status("localhost:5173", { method: "POST" })).toBe(403);
    // an allowed origin passes the guard and reaches the routes, which take no POST
    expect(await status("localhost:5173", { method: "POST", headers: { origin: "http://localhost:5173" } })).toBe(404);
  });
});

describe("a call after a rebuild", () => {
  it("is answered by a child started on the new build, not the one still reading the old file", async () => {
    let key = "build-a";
    const own = new AzlexMcp(repoRoot, db, async () => key);
    try {
      await own.call("coverage", {});
      await own.call("coverage", {});
      expect(own.starts).toBe(1);
      // the manifest and index change; the watcher has not yet noticed
      key = "build-b";
      await own.call("coverage", {});
      expect(own.starts).toBe(2);
      await own.call("coverage", {});
      expect(own.starts).toBe(2);
    } finally {
      await own.close();
    }
  }, 60_000);
});

describe("what reaches a tool, and what comes back", () => {
  it("keeps a tool's caveats through the server", async () => {
    const { status, body } = await get("/api/tool/get_floor_votes?year_or_slug=56th-legislature-1st-regular-session");
    expect(status).toBe(200);
    expect(Array.isArray(body.caveats)).toBe(true);
    expect(body.caveats.length).toBeGreaterThan(0);
    expect(body.result).toBeTruthy();
  });
  it("restarts the index's reader when a call times out, so the calls behind it are answered", async () => {
    const own = new AzlexMcp(repoRoot, db, async () => "one-build", 1);
    try {
      await expect(own.call("coverage", { detail: true })).rejects.toThrow(/took longer than/);
      expect(own.starts).toBe(1);
      // the next call, given time, is answered by a fresh reader
      own.timeoutMs = 60_000;
      const env = await own.call("coverage", {});
      expect(Array.isArray(env.caveats)).toBe(true);
      expect(own.starts).toBe(2);
    } finally {
      await own.close();
    }
  }, 60_000);
});

/** A parameter schema's JSON types, its own or its anyOf's. */
type ParamSchema = { type?: string; anyOf?: { type?: string }[] } | undefined;
const types = (p: unknown): string[] =>
  [(p as ParamSchema)?.type, ...((p as ParamSchema)?.anyOf ?? []).map((x) => x.type)].filter((t): t is string => !!t);

describe("the hand-kept lists against the tools' own schemas", () => {
  it("allows only tools the server serves, and types every int and bool parameter", async () => {
    const tools = await mcp.listTools();
    const names = new Set(tools.map((t) => t.name));
    for (const t of TOOLS) expect(names, `allowed but not served: ${t}`).toContain(t);
    const missing: string[] = [];
    for (const t of tools.filter((x) => TOOLS.has(x.name))) {
      for (const [k, p] of Object.entries(
        (t.inputSchema as { properties?: Record<string, unknown> }).properties ?? {},
      )) {
        const ts = types(p);
        const passedAsString = ts.includes("string") && STRING_TOO.has(`${t.name}.${k}`);
        if (ts.includes("integer") && !NUMERIC.has(k) && !passedAsString) missing.push(`${t.name}.${k}: integer`);
        if (ts.includes("boolean") && !BOOLEAN.has(k)) missing.push(`${t.name}.${k}: boolean`);
      }
    }
    expect(missing).toEqual([]);
  });
});

describe("routes and headers", () => {
  it("answers a misspelled API path with a JSON 404", async () => {
    const { status, body } = await get("/api/tooool/get_section");
    expect(status).toBe(404);
    expect(body.error).toMatch(/no such API path/);
  });
  it("sends the security headers", async () => {
    const res = await app.request("/api/tools");
    expect(res.headers.get("x-content-type-options")).toBe("nosniff");
    expect(res.headers.get("content-security-policy")).toContain("frame-ancestors 'none'");
    expect(res.headers.get("referrer-policy")).toBe("same-origin");
  });
});

describe("refusals and failures (the server's side, not the question's)", () => {
  const guarded = createApp(mcp, db, undefined, undefined, []);
  it("refuses a request another site's page sent, and its 403 carries the security headers", async () => {
    const cross = await guarded.request("/api/tools", {
      headers: { host: "localhost:5173", "sec-fetch-site": "cross-site" },
    });
    expect(cross.status).toBe(403);
    expect(cross.headers.get("x-content-type-options")).toBe("nosniff");
    const sameSite = await guarded.request("/api/tools", {
      headers: { host: "localhost:5173", "sec-fetch-site": "same-site" },
    });
    expect(sameSite.status).toBe(403);
    const same = await guarded.request("/api/tools", {
      headers: { host: "localhost:5173", "sec-fetch-site": "same-origin" },
    });
    expect(same.status).toBe(200);
    // a link from another site to a page is a navigation: not refused (no page here, so the routes' 404)
    const page = await guarded.request("/sessions", {
      headers: { host: "localhost:5173", "sec-fetch-site": "cross-site", "sec-fetch-mode": "navigate" },
    });
    expect(page.status).toBe(404);
  });
  it("skips a call whose request was abandoned before its turn", async () => {
    const gone = new AbortController();
    gone.abort();
    await expect(mcp.call("coverage", {}, gone.signal)).rejects.toThrow(/abandoned/);
  });
});
