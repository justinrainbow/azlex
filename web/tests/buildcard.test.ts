// The index file's own time is no evidence of a change: azlex-mcp fetch-data, a copy or a move gives it the time it
// arrived, so a fetched index must not read as changed since its build. Only a refresh its metadata records does.
import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { BuildDetails, refreshedSinceBuild } from "../src/routes/Dashboard.tsx";
import type { Build } from "../src/build.ts";

const fetched: Build = {
  built_at: "2026-12-08T08:07:00Z",
  git_sha: "11af0119",
  git_dirty: false,
  sha256: "01a2d333".padEnd(64, "0"),
  bytes: 1,
  license: "CC0-1.0",
  index_path: "dist/azlex.sqlite",
  // downloaded a day after the build
  index_mtime: "2026-12-09T15:00:00Z",
  manifest: null,
};

const html = (b: Build, refreshed?: Parameters<typeof BuildDetails>[0]["refreshed"]) =>
  renderToStaticMarkup(createElement(MemoryRouter, null, createElement(BuildDetails, { b, refreshed })));

describe("the build card's index file", () => {
  it("says nothing changed for an index whose file is newer than its build but records no refresh", () => {
    for (const refreshed of [undefined, []]) {
      const out = html(fetched, refreshed);
      expect(out).toContain("dist/azlex.sqlite");
      expect(out).not.toMatch(/since the build|changed|refreshed|updated/i);
    }
    expect(refreshedSinceBuild([])).toBe(false);
  });

  it("names a refresh the build's metadata records", () => {
    const out = html(fetched, [{ at: "2026-12-09T14:00:00Z", parts: ["election_results"] } as never]);
    expect(out).toMatch(/Since the build, .* was refreshed/);
  });
});
