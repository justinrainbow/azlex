// A row of tabs that switches the panel under it (a session's members, committees, votes; search's kinds).
// Keyboard as the ARIA tabs pattern has it: Tab reaches the selected tab only, the arrow keys, Home and End
// move between tabs and select the one reached. The panel goes in <TabPanel>, which names its tab.
import { useId, useRef, type KeyboardEvent, type ReactNode } from "react";
import { num } from "../format.ts";

/** A tab: its key, its name, and (in a contents list) how many things it holds, read as part of its name. */
type Item<T extends string> = readonly [T, string] | readonly [T, string, number | null | undefined];

const tabIds = (base: string, k: string) => ({ tab: `${base}-tab-${k}`, panel: `${base}-panel` });

/** Which tab a key moves to from index i of n, or null for a key the row does not handle; a column of tabs
 * (`vertical`) moves on the up and down arrows instead. */
export function tabStep(key: string, i: number, n: number, vertical = false) {
  if (key === (vertical ? "ArrowDown" : "ArrowRight")) return (i + 1) % n;
  if (key === (vertical ? "ArrowUp" : "ArrowLeft")) return (i - 1 + n) % n;
  if (key === "Home") return 0;
  if (key === "End") return n - 1;
  return null;
}

export function useTabsId() {
  return useId().replace(/:/g, "");
}

export function Tabs<T extends string>({
  id,
  label,
  items,
  value,
  onChange,
  children,
  vertical = false,
}: {
  /** from useTabsId(), shared with the TabPanel */
  id: string;
  label: string;
  items: readonly Item<T>[];
  value: T;
  onChange: (v: T) => void;
  /** anything after the tabs in the same row, outside the tablist */
  children?: ReactNode;
  /** a column of tabs, as a contents list beside the page's opening */
  vertical?: boolean;
}) {
  const row = useRef<HTMLDivElement>(null);
  const onKeyDown = (e: KeyboardEvent, i: number) => {
    const next = tabStep(e.key, i, items.length, vertical);
    if (next == null) return;
    e.preventDefault();
    onChange(items[next][0]);
    row.current?.querySelectorAll<HTMLButtonElement>('[role="tab"]')[next]?.focus();
  };
  return (
    <div className="tabs">
      <div
        role="tablist"
        aria-label={label}
        aria-orientation={vertical ? "vertical" : undefined}
        ref={row}
        className="tablist"
      >
        {items.map(([k, text, count], i) => {
          const on = k === value;
          const ids = tabIds(id, k);
          return (
            <button
              key={k}
              id={ids.tab}
              type="button"
              role="tab"
              aria-selected={on}
              aria-controls={ids.panel}
              tabIndex={on ? 0 : -1}
              className={on ? "on" : ""}
              onClick={() => onChange(k)}
              onKeyDown={(e) => onKeyDown(e, i)}
            >
              {text}
              {count != null && <span className="tab-count"> {num(count)}</span>}
            </button>
          );
        })}
      </div>
      {children}
    </div>
  );
}

export function TabPanel({ id, value, children }: { id: string; value: string; children: ReactNode }) {
  const ids = tabIds(id, value);
  return (
    <div role="tabpanel" id={ids.panel} aria-labelledby={ids.tab}>
      {children}
    </div>
  );
}
