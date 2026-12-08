// The repository's synthetic index (tests/conftest.py build_synthetic_index) in a temporary directory, with a
// MANIFEST.json beside it in the shape a release build writes. Shared by the vitest setup and the browser tests.
import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readdirSync, rmSync, statSync, symlinkSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";

export const repoRoot = resolve(import.meta.dirname, "..", "..");

/** What building the synthetic index needs, said when it fails (the error vitest shows is otherwise unreadable). */
const NEEDS =
  "Building the synthetic index needs uv on the PATH and this repository's Python environment (uv sync), since the " +
  "tests call the real azlex-mcp";

/** Removes earlier runs' folders that were left behind (a test server killed before its cleanup ran): those over six
 * hours old, so a run going on beside this one keeps its own. */
function sweep() {
  const before = Date.now() - 6 * 3600_000;
  for (const name of readdirSync(tmpdir())) {
    if (!name.startsWith("azlex-web-")) continue;
    const path = join(tmpdir(), name);
    try {
      if (statSync(path).mtimeMs < before) rmSync(path, { recursive: true, force: true });
    } catch {
      // gone already, or not ours to remove
    }
  }
}

/** Says why on stderr first, then throws: vitest's global setup hides a thrown message behind its own error. */
function fail(message: string): never {
  process.stderr.write(`\n${message}\n\n`);
  throw new Error(message);
}

export function buildSyntheticIndex(): { dir: string; db: string } {
  // what the build needs, checked first and said in a plain Error: an error from inside the run reaches vitest's
  // source-map step, which hides it ("code.charCodeAt is not a function")
  if (spawnSync("uv", ["--version"]).status !== 0) fail(`${NEEDS}; uv was not found on the PATH.`);
  if (!existsSync(join(repoRoot, "tests", "conftest.py"))) fail(`${NEEDS}; the repository is not at ${repoRoot}.`);
  sweep();
  const dir = mkdtempSync(join(tmpdir(), "azlex-web-"));
  const db = join(dir, "dist", "azlex.sqlite");
  // the build runs in a folder holding only the tracked inputs it reads by relative path (the sessions, the reviewed
  // corrections), so a checkout with the inputs kept outside git (filings, the State Library, the vision readings,
  // the districts) builds the same index as CI
  const cwd = join(dir, "cwd");
  mkdirSync(join(cwd, "data"), { recursive: true });
  for (const tracked of ["data/sessions.yaml", "data/review", "data/member_changes"])
    if (existsSync(join(repoRoot, tracked))) symlinkSync(join(repoRoot, tracked), join(cwd, tracked));
  const result = spawnSync(
    "uv",
    [
      "run",
      "--quiet",
      "--project",
      repoRoot,
      "python",
      "-c",
      `
import json, sqlite3, sys; from pathlib import Path
sys.path.insert(0, str(Path(sys.argv[3]) / "tests"))
from conftest import build_synthetic_index
from azlex_mcp.citations import SOURCES
from azlex_tools import release
from azlex_tools.index import missing_inputs
db = Path(sys.argv[2]); db.parent.mkdir(parents=True)
stats = build_synthetic_index(Path(sys.argv[1]), db) or {}
# MANIFEST.json in the shape scripts/build_dist.sh writes (tests/manifest.test.ts holds the two to the same keys),
# from the synthetic index: the hash, size and commit are placeholders, the rest read as the build reads it
con = sqlite3.connect(db)
compilations = [dict(zip(("year", "section_files", "titles"), r)) for r in con.execute(
    "SELECT year, section_files, titles FROM compilations ORDER BY year")]
sessions = [dict(zip(("slug", "acts_indexed", "recall"), r)) for r in con.execute(
    "SELECT s.slug, s.acts_indexed, (SELECT ROUND(1.0*SUM(units_classified)/NULLIF(SUM(units_total),0),3) FROM acts a"
    " WHERE a.session_slug=s.slug) FROM sessions s WHERE s.acts_indexed > 0 ORDER BY s.year, s.slug")]
missing = missing_inputs(Path("data/sessions.yaml"))
manifest = {"artifact": "azlex.sqlite", "sha256": "a" * 64, "bytes": 1, "git_sha": "test", "git_dirty": False,
            "inputs": {m.split(" (")[0]: {"path": m.split(" (")[1].rstrip(")"), "missing": True} for m in missing},
            **release.license_fields(con), "sources": SOURCES,
            "second_readings": {"pages": [], "ballot_measures_with_votes_from_them": 0},
            "state_library_legislators": {"legislators": 0, "member_rows_linked": 0},
            "stats": {**stats, "built_at": "2026-10-27T00:00:00+00:00"}, "compilations": compilations,
            "sessions_with_acts": sessions}
json.dump(manifest, open(db.parent / "MANIFEST.json", "w"), indent=1, default=str)
`,
      join(dir, "ars"),
      db,
      repoRoot,
    ],
    { cwd, stdio: ["ignore", "inherit", "inherit"] },
  );
  if (result.status !== 0) {
    // a failed build leaves no temporary folder behind
    rmSync(dir, { recursive: true, force: true });
    fail(`${NEEDS}. The build exited with ${result.status ?? result.signal}; its output is above.`);
  }
  return { dir, db };
}
