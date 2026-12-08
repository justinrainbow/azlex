// The build's identity as both sides see it: the server reads it (server/manifest.ts) and the page watches it
// (api.ts useInvalidateOnRebuild). One type and one key, so the two never drift.

export type Build = {
  built_at: string | null;
  git_sha: string | null;
  /** tracked files differed from `git_sha` when the index was built; null in an older manifest */
  git_dirty: boolean | null;
  sha256: string | null;
  bytes: number | null;
  license: string | null;
  index_path: string;
  index_mtime: string | null;
  manifest: Record<string, any> | null;
  error?: string;
};

/** The build's identity: the manifest's sha256 and the index's mtime (an index patched in place keeps its manifest). */
export const buildKey = (b: Pick<Build, "sha256" | "index_mtime">) => `${b.sha256}:${b.index_mtime}`;
