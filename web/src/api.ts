// Calls to the local API; every tool result is the azlex envelope, unchanged.
import { type Build, buildKey } from "./build.ts";
import { type TitleNameRuns, titleNameIn } from "./titleNames.ts";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";

export type Caveat = { code: string; text: string; [k: string]: unknown };
export type Envelope<R = any> = { result: R; coverage: Record<string, unknown>; caveats: Caveat[] };

export type { Build } from "./build.ts";

/** A failed request, with what kind of failure it was: `status` 0 where the app's server did not answer at all. */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function getJson<T>(url: string, signal?: AbortSignal): Promise<T> {
  let res: Response;
  try {
    // the query's signal: a call the page no longer wants is abandoned, and the server skips it if still queued
    res = await fetch(url, { signal });
  } catch (e) {
    throw new ApiError(e instanceof Error ? e.message : String(e), 0);
  }
  // a proxy's error page is HTML, not the server's JSON
  const body = await res.json().catch(() => null);
  if (!res.ok || body == null) throw new ApiError(body?.error ?? `${res.status} ${res.statusText}`, res.status || 0);
  return body as T;
}

/** A title's name in a compilation year ((36, 2024) → "Public Health and Safety"; without a year, its newest), from
 * /api/titles; null until it answers, so a crumb or a result line can read without it. Keyed under "tool" so a new
 * build refreshes it with the rest. */
export function useTitleNames(): (title: number | string, year?: number | string | null) => string | null {
  const q = useQuery({
    queryKey: ["tool", "titles"],
    queryFn: () => getJson<TitleNameRuns>("/api/titles"),
    staleTime: Infinity,
  });
  const runs = q.data ?? {};
  return (title, year) => titleNameIn(runs, title, year);
}

export function useBuild() {
  return useQuery({ queryKey: ["build"], queryFn: () => getJson<Build>("/api/build"), refetchInterval: 30_000 });
}

export function useTool<R = any>(
  name: string,
  args: Record<string, string | number | boolean | undefined> = {},
  /** enabled: false waits (for an argument another call gives); keep: the last answer stays shown while the next
   * comes (a further part of a text), so the reader does not lose their place to a skeleton; paged: a list the tool
   * returns a page at a time is read to its end (each page's "truncated" note names the next offset), so a total
   * over it is the whole list's */
  opts: { enabled?: boolean; keep?: boolean; paged?: boolean } = {},
) {
  const qs = new URLSearchParams(
    Object.entries(args)
      .filter(([, v]) => v !== undefined)
      .map(([k, v]) => [k, String(v)]),
  ).toString();
  return useQuery({
    queryKey: ["tool", name, qs, opts.paged ? "all" : ""],
    queryFn: ({ signal }) =>
      opts.paged
        ? (allPages(name, args, signal) as Promise<Envelope<R>>)
        : getJson<Envelope<R>>(`/api/tool/${name}${qs ? `?${qs}` : ""}`, signal),
    staleTime: Infinity, // the index only changes with a new build, which invalidates everything
    enabled: opts.enabled ?? true,
    placeholderData: opts.keep ? keepPreviousData : undefined,
  });
}

/** Every page of a list tool's answer (get_appropriations, get_executive_budget), joined: the result rows of each
 * page in order, the first page's notes less the "truncated" ones (the list is whole). At most 20 pages, past which
 * the last page's "truncated" note stays, so a cut is still said. */
export async function allPages(
  name: string,
  args: Record<string, string | number | boolean | undefined>,
  signal?: AbortSignal,
): Promise<Envelope<unknown[]>> {
  let offset = 0;
  let first: Envelope<unknown[]> | null = null;
  const rows: unknown[] = [];
  for (let page = 0; page < 20; page++) {
    const qs = new URLSearchParams(
      Object.entries({ ...args, offset: offset || undefined })
        .filter(([, v]) => v !== undefined)
        .map(([k, v]) => [k, String(v)]),
    ).toString();
    const env = await getJson<Envelope<unknown[]>>(`/api/tool/${name}?${qs}`, signal);
    first ??= env;
    const got = Array.isArray(env.result) ? env.result : [];
    rows.push(...got);
    const cut = env.caveats?.find((c) => c.code === "truncated");
    const next = typeof cut?.next_offset === "number" ? cut.next_offset : null;
    if (!cut || next == null || !got.length) {
      const caveats = (first.caveats ?? []).filter((c) => c.code !== "truncated");
      return { ...first, result: rows, caveats: cut ? [...caveats, cut] : caveats };
    }
    offset = next;
  }
  return { ...(first as Envelope<unknown[]>), result: rows };
}

/** Refetches every tool result when a new build of the index appears. */
export function useInvalidateOnRebuild() {
  const qc = useQueryClient();
  const { data } = useBuild();
  const seen = useRef<string | null | undefined>(undefined);
  useEffect(() => {
    if (!data) return;
    const key = buildKey(data);
    if (seen.current !== undefined && seen.current !== key) void qc.invalidateQueries({ queryKey: ["tool"] });
    seen.current = key;
  }, [data, qc]);
}
