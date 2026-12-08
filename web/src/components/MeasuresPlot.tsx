// Every ballot measure as a dot by its election's year and its yes share, with a line at half: what passed sits
// above it, filled; what failed, below it, hollow. The table under the chart gives every election's counts.
import { useState } from "react";
import { useNavigate } from "react-router";
import { isUnofficial, num } from "../format.ts";
import { ChartTip, useWidth, type Tip } from "./Chart.tsx";
import { electionYear, measureHref, yesShare, type Measure } from "./Measures.tsx";

type Placed = { m: Measure; year: number; share: number };

/** The finding: how many passed, of how many with a result, and the closest vote. */
export function measuresHeadline(measures: Measure[]) {
  const decided = measures.filter((m) => m.passed != null);
  if (!decided.length) return null;
  const passed = decided.filter((m) => m.passed).length;
  const first = Math.min(...decided.map(electionYear));
  return `Voters passed ${num(passed)} of the ${num(decided.length)} measures with a recorded result since ${first} (${Math.round((100 * passed) / decided.length)}%).`;
}

const name = (m: Measure) => `Proposition ${m.number} (${electionYear(m)})`;

// room above the plot for the closest measure's label
const TOP = 30;
const PLOT = 200;
const PAD_L = 48;
const PAD_R = 12;
const R = 4;

const countOf = (n: number) => `${num(n)} ${n === 1 ? "measure" : "measures"}`;

/** What the chart leaves out, in a sentence: the measures whose figures or result are not read, and apart from them
 *  the measures of an election still being counted, which have no result yet. Null where it leaves nothing out. */
export function offChartWords(unread: number, counting: number): string | null {
  const notRead = unread > 0 ? `${countOf(unread)} whose yes and no counts, or whose result, are not read` : "";
  const counted = counting > 0 ? `${countOf(counting)} still being counted, with no result until the canvass` : "";
  if (!notRead && !counted) return null;
  return `Not on the chart: ${[notRead, counted].filter(Boolean).join("; and ")}.`;
}

export function MeasuresPlot({ measures }: { measures: Measure[] }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [tip, setTip] = useState<Tip>(null);
  const navigate = useNavigate();
  const placed: Placed[] = measures.flatMap((m) => {
    const share = yesShare(m);
    return share == null || m.passed == null ? [] : [{ m, year: electionYear(m), share }];
  });
  const headline = measuresHeadline(measures);
  if (!headline || placed.length < 2) return null;
  const first = Math.min(...placed.map((p) => p.year));
  const last = Math.max(...placed.map((p) => p.year));
  const x = (yr: number) => PAD_L + ((yr - first) / Math.max(1, last - first)) * (width - PAD_L - PAD_R);
  const y = (share: number) => TOP + ((100 - share) / 100) * PLOT;
  const height = TOP + PLOT + 26;
  const closest = placed.reduce((a, b) => (Math.abs(b.share - 50) < Math.abs(a.share - 50) ? b : a));
  const on = new Set(placed.map((p) => p.m));
  const counting = measures.filter((m) => !on.has(m) && isUnofficial(m)).length;
  const offNote = offChartWords(measures.length - placed.length - counting, counting);
  const years: number[] = [];
  for (let yr = Math.ceil(first / 20) * 20; yr <= last; yr += 20) years.push(yr);
  const show = (p: Placed) =>
    setTip({
      x: x(p.year),
      y: y(p.share) - 10,
      lines: [
        `${p.share.toFixed(1)}% yes, ${p.m.passed ? "passed" : "failed"}`,
        name(p.m),
        ...(p.m.subject ? [p.m.subject] : []),
      ],
    });
  return (
    <figure className="measures-plot">
      <figcaption>
        <h2>{headline}</h2>
        <span className="small muted">
          Each dot is one measure, by its election's year and the share of its votes that were yes; a filled dot passed,
          a hollow one failed. The line is half the vote, what most measures need. The table below counts every
          election's measures; choose a dot to open its measure.
        </span>
      </figcaption>
      <div className="chart-box" ref={ref} onPointerLeave={() => setTip(null)}>
        <svg width={width} height={height} role="group" aria-label="Ballot measures by year and yes share">
          {[0, 25, 75, 100].map((v) => (
            <line key={v} x1={PAD_L} x2={width - PAD_R} y1={y(v)} y2={y(v)} className="chart-grid" />
          ))}
          {[0, 25, 50, 75, 100].map((v) => (
            <text key={v} x={PAD_L - 8} y={y(v) + 4} textAnchor="end" className="chart-tick">
              {v}%
            </text>
          ))}
          <line x1={PAD_L} x2={width - PAD_R} y1={y(50)} y2={y(50)} className="chart-even" />
          {years.map((yr) => (
            <text key={yr} x={x(yr)} y={TOP + PLOT + 20} textAnchor="middle" className="chart-tick">
              {yr}
            </text>
          ))}
          {placed.map((p) => (
            <a
              key={`${p.year}-${p.m.number}-${p.m.session_slug}-${p.m.yes ?? ""}-${p.m.no ?? ""}`}
              href={measureHref(p.m)}
              aria-label={`${name(p.m)}${p.m.subject ? `, ${p.m.subject}` : ""}: ${p.share.toFixed(1)}% yes, ${p.m.passed ? "passed" : "failed"}`}
              onClick={(e) => {
                // the app's own navigation, not a page load
                e.preventDefault();
                navigate(measureHref(p.m));
              }}
              onPointerEnter={() => show(p)}
              onFocus={() => show(p)}
              onBlur={() => setTip(null)}
            >
              <circle cx={x(p.year)} cy={y(p.share)} r={R + 5} className="chart-hit" />
              <circle
                cx={x(p.year)}
                cy={y(p.share)}
                r={R}
                className={`chart-dot ${p.m.passed ? "passed" : "failed"}`}
              />
            </a>
          ))}
          {/* the closest vote named above the plot, a hairline down to its dot */}
          <line
            x1={x(closest.year)}
            x2={x(closest.year)}
            y1={TOP - 12}
            y2={y(closest.share) - R - 2}
            className="chart-leader"
          />
          <text
            x={x(closest.year)}
            y={TOP - 16}
            textAnchor={x(closest.year) > width - 110 ? "end" : x(closest.year) < 110 ? "start" : "middle"}
            className="chart-label"
            aria-hidden="true"
          >
            Closest: Prop. {closest.m.number} ({closest.year}), {closest.share.toFixed(1)}%
          </text>
        </svg>
        <ChartTip tip={tip} width={width} />
      </div>
      {offNote && <p className="small muted">{offNote}</p>}
    </figure>
  );
}
