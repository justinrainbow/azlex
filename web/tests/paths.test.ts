import { describe, expect, it } from "vitest";
import { shownPath, shownPaths } from "../server/paths.ts";

const home = "/Users/someone";
const root = "/Users/someone/work/azlex";

describe("shownPath", () => {
  it("is relative to the data checkout inside it", () => {
    expect(shownPath(`${root}/dist/azlex.sqlite`, root, home)).toBe("dist/azlex.sqlite");
  });
  it("falls back to ~ for the checkout itself and elsewhere in home", () => {
    expect(shownPath(root, root, home)).toBe("~/work/azlex");
    expect(shownPath(`${home}/other/x.sqlite`, root, home)).toBe("~/other/x.sqlite");
  });
  it("leaves paths outside home alone", () => {
    expect(shownPath("/tmp/x.sqlite", root, home)).toBe("/tmp/x.sqlite");
  });
});

describe("shownPaths", () => {
  it("rewrites paths anywhere in a JSON value, including inside a message", () => {
    const v = {
      root,
      logs: [{ path: `${root}/ars_live.log` }],
      error: `index not found at ${root}/dist/azlex.sqlite`,
      n: 3,
    };
    expect(shownPaths(v, root, home)).toEqual({
      root: "~/work/azlex",
      logs: [{ path: "ars_live.log" }],
      error: "index not found at dist/azlex.sqlite",
      n: 3,
    });
  });
  it("does not touch a path that only shares the checkout's prefix", () => {
    expect(shownPaths(`${root}-old/x`, root, home)).toBe("~/work/azlex-old/x");
  });
});

describe("shownPaths' edges", () => {
  it("does not take a sibling of home for home", () => {
    expect(shownPaths(`see ${home}else/x.txt`, root, home)).toBe(`see ${home}else/x.txt`);
  });
  it("matches a root reached through a symlink by its resolved path", async () => {
    const { mkdtempSync, mkdirSync, realpathSync, rmSync, symlinkSync } = await import("node:fs");
    const { tmpdir } = await import("node:os");
    const { join } = await import("node:path");
    const base = realpathSync(mkdtempSync(join(tmpdir(), "paths-")));
    mkdirSync(join(base, "real", "repo"), { recursive: true });
    symlinkSync(join(base, "real"), join(base, "link"));
    const linkedRoot = join(base, "link", "repo");
    try {
      expect(shownPaths(`at ${join(base, "real", "repo", "dist", "a.sqlite")}`, linkedRoot, "/nowhere")).toBe(
        "at dist/a.sqlite",
      );
    } finally {
      rmSync(base, { recursive: true, force: true });
    }
  });
});
