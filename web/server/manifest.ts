// The build's identity, from dist/MANIFEST.json and a stat of the index.
// build_dist.sh writes the manifest after the index is swapped in, so a new sha256 means a new build.
import { readFile, stat } from "node:fs/promises";
import { dirname, join } from "node:path";

import { type Build, buildKey } from "../src/build.ts";

export { type Build, buildKey };

export async function readBuild(db: string): Promise<Build> {
  const path = join(dirname(db), "MANIFEST.json");
  const build: Build = {
    built_at: null,
    git_sha: null,
    git_dirty: null,
    sha256: null,
    bytes: null,
    license: null,
    index_path: db,
    index_mtime: null,
    manifest: null,
  };
  try {
    build.index_mtime = (await stat(db)).mtime.toISOString();
  } catch {
    build.error = `index not found at ${db}`;
  }
  try {
    const m = JSON.parse(await readFile(path, "utf8")) as Record<string, any>;
    Object.assign(build, {
      manifest: m,
      sha256: m.sha256 ?? null,
      bytes: m.bytes ?? null,
      git_sha: m.git_sha ?? null,
      git_dirty: typeof m.git_dirty === "boolean" ? m.git_dirty : null,
      license: m.license ?? null,
      built_at: m.stats?.built_at ?? null,
    });
  } catch {
    build.error ??= `no manifest at ${path}`;
  }
  return build;
}

/** Calls `onChange` when the build's identity changes, checking every `ms`. */
export function watchBuild(db: string, onChange: (b: Build) => void, ms = 30_000): () => void {
  let last: string | null | undefined;
  const tick = async () => {
    const b = await readBuild(db);
    const key = buildKey(b);
    if (last !== undefined && key !== last) onChange(b);
    last = key;
  };
  void tick();
  const t = setInterval(tick, ms);
  t.unref();
  return () => clearInterval(t);
}
