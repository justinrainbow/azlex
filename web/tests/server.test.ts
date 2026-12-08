// The server's pure parts: arguments, statuses, envelopes, the env's hosts. No index or azlex-mcp is needed, so
// these run without uv (the "unit" project); tests/api.test.ts calls the real tools.
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { allowedHostsFrom } from "../server/hosts.ts";
import { errorStatus, toArgs } from "../server/index.ts";
import { ToolError, ToolFailed, envelopeOf, indexUnreadable, toolErrorOf } from "../server/mcp.ts";

describe("toArgs", () => {
  it("types numeric parameters and booleans, keeps section numbers and dates as text", () => {
    expect(toArgs({ section: "13-4517", as_of: "2010", limit: "5", detail: "true", chapter: "130" })).toEqual({
      section: "13-4517",
      as_of: 2010,
      limit: 5,
      detail: true,
      chapter: "130",
    });
    expect(toArgs({ as_of: "2010-07-01" })).toEqual({ as_of: "2010-07-01" });
    // get_section's compilation_year (main 8898cb0) is an int: "2003" goes through as a number
    expect(toArgs({ section: "16-513", compilation_year: "2003" })).toEqual({
      section: "16-513",
      compilation_year: 2003,
    });
  });
});

describe("indexUnreadable", () => {
  it("tells the index file failing from a question the tool could not answer", () => {
    expect(indexUnreadable("Error executing tool get_act: database is locked")).toBe(true);
    expect(indexUnreadable("Error executing tool search: database disk image is malformed")).toBe(true);
    expect(indexUnreadable("Error executing tool get_act: disk I/O error")).toBe(true);
    expect(indexUnreadable("unknown tool: get_nothing")).toBe(false);
    expect(indexUnreadable('Error executing tool get_act: near "x": syntax error')).toBe(false);
  });
});

describe("allowedHostsFrom", () => {
  it("reads ALLOWED_HOSTS from the environment, comma-separated", () => {
    expect(allowedHostsFrom("/nonexistent", "development", { ALLOWED_HOSTS: "a.example, B.example" })).toEqual([
      "a.example",
      "b.example",
    ]);
    expect(allowedHostsFrom("/nonexistent", "development", {})).toEqual([]);
  });
  it("reads the env files as Vite does: comments, export, the later file winning, the mode's own", () => {
    const dir = mkdtempSync(join(tmpdir(), "azlex-env-"));
    try {
      writeFileSync(join(dir, ".env"), "export ALLOWED_HOSTS=first.example # the base\n");
      expect(allowedHostsFrom(dir, "development", {})).toEqual(["first.example"]);
      writeFileSync(join(dir, ".env.local"), "ALLOWED_HOSTS=local.example\n");
      expect(allowedHostsFrom(dir, "development", {})).toEqual(["local.example"]);
      writeFileSync(join(dir, ".env.development.local"), "ALLOWED_HOSTS=dev.example\n");
      expect(allowedHostsFrom(dir, "development", {})).toEqual(["dev.example"]);
      expect(allowedHostsFrom(dir, "production", {})).toEqual(["local.example"]);
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });
});

describe("what reaches a tool, and what comes back", () => {
  it("brings a limit or a text size past its cap down to it", () => {
    expect(toArgs({ limit: "1000000", max_chars: "99999999" })).toEqual({ limit: 3000, max_chars: 2_000_000 });
    expect(toArgs({ limit: "20" })).toEqual({ limit: 20 });
  });
  it("unwraps FastMCP's {result: envelope}, and refuses an answer that is no envelope", () => {
    const env = { result: { a: 1 }, coverage: {}, caveats: [{ code: "ocr_text", text: "x" }] };
    expect(envelopeOf(env)).toBe(env);
    expect(envelopeOf({ result: env })).toBe(env);
    expect(() => envelopeOf({ rows: [] })).toThrow(ToolFailed);
  });
  it("takes a tool's error that says something for a refused question, and a bare one for its failure", () => {
    expect(errorStatus(toolErrorOf("Error executing tool get_section: invalid date 'June 2003'", "get_section"))).toBe(
      400,
    );
    expect(errorStatus(toolErrorOf("Error executing tool get_act", "get_act"))).toBe(502);
    expect(errorStatus(toolErrorOf("", "get_act"))).toBe(502);
    expect(errorStatus(toolErrorOf("Error executing tool get_act: database is locked", "get_act"))).toBe(503);
  });
  it("gives a tool's own failure 502 and a refused question 400", () => {
    expect(errorStatus(new ToolFailed("Error executing tool get_act: KeyError 'x'"))).toBe(502);
    expect(errorStatus(new ToolError("unknown tool: x"))).toBe(400);
  });
  it("keeps the word true or false as text where the parameter is not a bool", () => {
    expect(toArgs({ query: "false", detail: "true" })).toEqual({ query: "false", detail: true });
  });
});
