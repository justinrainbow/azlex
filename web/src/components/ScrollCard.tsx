// A card (or a table's box) that may be wider than a phone: while it scrolls sideways it takes focus (and a name), so
// the arrow keys can scroll it; while it fits it is no extra stop for the Tab key.
import { useEffect, useRef, useState, type ReactNode } from "react";

/** Whether an element scrolls sideways, kept up to date as it or its children resize. */
function useScrolls<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [scrolls, setScrolls] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    // wider content in a box that does not scroll (a stacked table reaching into the gutter) is no scroll region
    const measure = () =>
      setScrolls(/auto|scroll/.test(getComputedStyle(el).overflowX) && el.scrollWidth > el.clientWidth);
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    for (const c of el.children) ro.observe(c);
    return () => ro.disconnect();
  }, []);
  return [ref, scrolls] as const;
}

const named = (scrolls: boolean, label: string) =>
  scrolls ? { role: "region", "aria-label": label, tabIndex: 0 } : {};

export function ScrollCard({ label, id, children }: { label: string; id?: string; children: ReactNode }) {
  const [ref, scrolls] = useScrolls<HTMLElement>();
  return (
    <section ref={ref} id={id} className="card" {...named(scrolls, label)}>
      {children}
    </section>
  );
}

/** A table's own sideways-scrolling box inside a section (`.table-wrap`), focusable and named only while it scrolls. */
export function ScrollBox({ label, children }: { label: string; children: ReactNode }) {
  const [ref, scrolls] = useScrolls<HTMLDivElement>();
  return (
    <div ref={ref} className="table-wrap" {...named(scrolls, label)}>
      {children}
    </div>
  );
}
