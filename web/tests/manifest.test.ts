// The synthetic MANIFEST.json the tests read has the keys scripts/build_dist.sh writes: a key the release build adds
// (its "inputs", say) must reach the test index too, or the pages are tested against a shape no build has.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { describe, expect, inject, it } from "vitest";
import { repoRoot } from "./setup.ts";

describe("the synthetic manifest", () => {
  it("has every key build_dist.sh writes, and the build's stats", () => {
    const script = readFileSync(join(repoRoot, "scripts", "build_dist.sh"), "utf8");
    const block = /manifest = \{([\s\S]*?)\}\nout = /.exec(script)?.[1] ?? "";
    const keys = [...block.matchAll(/"(\w+)":/g)].map((m) => m[1]);
    expect(keys.length).toBeGreaterThan(5);
    const manifest = JSON.parse(readFileSync(join(dirname(inject("db")), "MANIFEST.json"), "utf8"));
    for (const k of keys) expect(Object.keys(manifest), `missing ${k}`).toContain(k);
    expect(Object.keys(manifest.stats).length).toBeGreaterThan(10);
  });
});
