// Paths as the pages show them: relative to the data checkout (the repository root a reader knows), else to the
// home directory, so the browser never receives /Users/<name>/….
import { realpathSync } from "node:fs";
import { homedir } from "node:os";
import { isAbsolute, relative, sep } from "node:path";

export function shownPath(p: string, root: string, home = homedir()): string {
  if (!isAbsolute(p)) return p;
  const under = (dir: string) => p === dir || p.startsWith(dir + sep);
  if (p !== root && under(root)) return relative(root, p);
  if (under(home)) return p === home ? "~" : `~${sep}${relative(home, p)}`;
  return p;
}

/** Text as a regular expression matches it literally. */
const esc = (d: string) => d.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** A directory as the system resolves it (macOS's /var is /private/var), where that differs; else none. */
function resolved(dir: string): string | null {
  try {
    const real = realpathSync(dir);
    return real !== dir ? real : null;
  } catch {
    return null;
  }
}

/** The pattern and the symlink aliases for a root and a home, built once per pair: every answer is rewritten. */
const matchers = new Map<string, { prefix: RegExp; aliases: Map<string, string> }>();

function matcher(root: string, home: string) {
  const key = `${root}\0${home}`;
  const known = matchers.get(key);
  if (known) return known;
  const logical = [root, home].filter((d) => d && d !== sep);
  // the resolved form of each root, read back to the root as given
  const aliases = new Map(logical.flatMap((d) => (resolved(d) ? [[resolved(d) as string, d] as const] : [])));
  const all = [...logical, ...aliases.keys()].toSorted((a, b) => b.length - a.length);
  const prefix = new RegExp(
    `(${all.map(esc).join("|")})(?=${esc(sep)}|[\\s"'),;:]|$)(?:${esc(sep)}[^\\s"'),;:]*)?`,
    "g",
  );
  const made = { prefix, aliases };
  matchers.set(key, made);
  return made;
}

/** Every absolute path in a JSON value (a string, or one inside a longer message) rewritten by shownPath. A root is
 * matched whole (its next character a separator or the path's end), so a sibling of the home folder is not taken for
 * it, and a root reached through a symlink is matched by its resolved path too. */
export function shownPaths<T>(value: T, root: string, home = homedir()): T {
  const { prefix, aliases } = matcher(root, home);
  const walk = (v: unknown): unknown =>
    typeof v === "string"
      ? v.replace(prefix, (m, base: string) =>
          shownPath(aliases.has(base) ? (aliases.get(base) as string) + m.slice(base.length) : m, root, home),
        )
      : Array.isArray(v)
        ? v.map(walk)
        : v && typeof v === "object"
          ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, walk(x)]))
          : v;
  return walk(value) as T;
}
