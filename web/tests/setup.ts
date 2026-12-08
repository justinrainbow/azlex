// Builds the repository's synthetic index once per test run.
import { rmSync } from "node:fs";
import type { TestProject } from "vitest/node";
import { buildSyntheticIndex } from "./synthetic.ts";

export { repoRoot } from "./synthetic.ts";

export default function setup(project: TestProject) {
  const { dir, db } = buildSyntheticIndex();
  project.provide("db", db);
  return () => rmSync(dir, { recursive: true, force: true });
}

declare module "vitest" {
  export interface ProvidedContext {
    db: string;
  }
}
