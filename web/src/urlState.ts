// A page's filter choices kept in its address, so Back, a reload or a shared link keeps them. A default is left out
// of the address, and a change replaces the history entry (a filter is not a page of its own) without scrolling.
import { useState } from "react";
import { useSearchParams } from "react-router";

/** Changes several keys of the address in one update; an empty value or null removes its key. Built from the live
 * address, not the hook's copy, so a change made before a render does not undo another. */
export function useParamPatch() {
  const [, setParams] = useSearchParams();
  return (changes: Record<string, string | null | undefined>) =>
    setParams(
      () => {
        const next = new URLSearchParams(window.location.search);
        for (const [k, v] of Object.entries(changes)) {
          if (v == null || v === "") next.delete(k);
          else next.set(k, v);
        }
        return next;
      },
      { replace: true, preventScrollReset: true },
    );
}

const SEP = "\u0000";

/** A group of filter keys as state, each `defaults[key]` where the address lacks it. The group answers a choice at
 * once (a radio button is checked on the click, a typed key is shown on the keystroke) and writes the address in one
 * update, so choices that change together (a filter and the page it resets) never overwrite each other. The
 * address's echoes of what the group wrote are passed over in order; any other change to it (Back, a link, a reset
 * elsewhere) replaces the group's values. */
export function useParamGroup<K extends string>(
  defaults: Record<K, string>,
): [Record<K, string>, (changes: Partial<Record<K, string>>) => void] {
  const [params] = useSearchParams();
  const patch = useParamPatch();
  const keys = Object.keys(defaults) as K[];
  const fromUrl = Object.fromEntries(keys.map((k) => [k, params.get(k) ?? defaults[k]])) as Record<K, string>;
  const sig = (v: Record<K, string>) => keys.map((k) => v[k]).join(SEP);
  const [values, setValues] = useState(fromUrl);
  // React's pattern for state that follows the address: compared and adjusted during render, not in an effect
  const [seen, setSeen] = useState(sig(fromUrl));
  const [written, setWritten] = useState<string[]>([]);
  const now = sig(fromUrl);
  if (now !== seen) {
    setSeen(now);
    const at = written.indexOf(now);
    if (at >= 0) setWritten(written.slice(at + 1));
    else {
      setWritten([]);
      setValues(fromUrl);
    }
  }
  const update = (changes: Partial<Record<K, string>>) => {
    const next = { ...values, ...changes };
    setValues(next);
    setWritten((w) => [...w, sig(next)]);
    patch(
      Object.fromEntries(
        (Object.keys(changes) as K[]).map((k) => [k, changes[k] === defaults[k] ? null : (changes[k] ?? null)]),
      ),
    );
  };
  return [values, update];
}

/** One key of the address as state: `useParamGroup` with a single key. */
export function useParamState(key: string, fallback = ""): [string, (value: string) => void] {
  const [values, update] = useParamGroup({ [key]: fallback });
  return [values[key], (v: string) => update({ [key]: v })];
}
