// Pieces the charts share: the width a chart has to draw in, a tooltip that follows a mark, and a margin in
// words. The charts draw in real pixels at the width they are given, so their labels keep the page's type size.
import { useEffect, useRef, useState } from "react";

/** The content width of an element, kept up to date as the page resizes. */
export function useWidth<T extends HTMLElement>(fallback = 640) {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(fallback);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const measure = () => setWidth(Math.max(240, Math.floor(el.clientWidth)));
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, width] as const;
}

/** A margin as a reader writes it: "R+12.3", "D+4.0", "even". */
export function leanLabel(lean: number, digits = 1) {
  const v = Math.abs(lean).toFixed(digits);
  if (Number(v) === 0) return "even";
  return `${lean > 0 ? "R" : "D"}+${v}`;
}

export type Tip = { x: number; y: number; lines: string[] } | null;

/** The tooltip over a chart: its first line is the value (strong), the rest name it. It repeats what the chart's
 * table or labels already give, so it is hidden from screen readers; the marks carry their own names. */
export function ChartTip({ tip, width }: { tip: Tip; width: number }) {
  if (!tip) return null;
  // kept inside the chart: flipped to the left of the pointer near the right edge
  const right = tip.x > width - 220;
  return (
    <div
      className="chart-tip"
      aria-hidden="true"
      style={{
        top: tip.y,
        left: right ? undefined : tip.x + 12,
        right: right ? width - tip.x + 12 : undefined,
      }}
    >
      <strong>{tip.lines[0]}</strong>
      {tip.lines.slice(1).map((l, i) => (
        <span key={i}>{l}</span>
      ))}
    </div>
  );
}

/** Clean axis steps: the largest of 10, 20, 25 or 50 that gives at least two ticks each side of zero. */
export function leanSteps(max: number) {
  const top = max <= 20 ? 20 : max <= 40 ? 40 : max <= 60 ? 60 : max <= 80 ? 80 : 100;
  const step = top <= 20 ? 10 : 20;
  const ticks: number[] = [];
  for (let v = -top; v <= top; v += step) ticks.push(v);
  return { top, ticks };
}

/** A clean top for the dollar axis: 1, 2 or 5 times a power of ten, with four or five steps. */
export function dollarSteps(max: number) {
  if (max <= 0) return { top: 1, ticks: [0, 1] };
  const raw = max / 4;
  const p = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * p).find((s) => s >= raw) ?? 10 * p;
  const top = Math.ceil(max / step) * step;
  const ticks: number[] = [];
  for (let v = 0; v <= top + step / 2; v += step) ticks.push(v);
  return { top, ticks };
}

/** An axis figure as short as it can be: "$0", "$500M", "$1.5B", "$2B". */
export function axisDollars(n: number) {
  if (n === 0) return "$0";
  if (n >= 1e9) return `$${Number((n / 1e9).toFixed(1))}B`;
  if (n >= 1e6) return `$${Number((n / 1e6).toFixed(1))}M`;
  if (n >= 1e3) return `$${Number((n / 1e3).toFixed(1))}K`;
  return `$${n}`;
}
