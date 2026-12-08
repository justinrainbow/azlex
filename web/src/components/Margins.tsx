// Every legislative (or congressional) race of one general election as a dot on a D+ / R+ line: the safe seats
// and the close races at a glance. The race tables below are the chart's table view; each dot opens its race.
import { useState } from "react";
import { isUnofficial, num } from "../format.ts";
import { ChartTip, leanLabel, leanSteps, useWidth, type Tip } from "./Chart.tsx";
import { candidateName, partyCode, partyWord, raceName, type Race } from "./Elections.tsx";

export type RaceLean =
  | { race: Race; lean: number }
  | { race: Race; lean: null; missing: "DEM" | "REP" }
  | { race: Race; lean: null; missing: null };

const CLOSE = 5;

/** A race's margin between the two parties: the Republicans' and the Democrats' average vote per candidate, as
 * points of their sum (in a one-seat race, the two-party margin; in the House's two-seat districts, fair to a
 * party that ran one candidate). Null where either party's figures are not read, or where a party ran no one. */
export function raceLean(race: Race): RaceLean {
  const of = (p: string) => race.candidates.filter((c) => partyCode(c) === p && !c.write_in);
  const rep = of("REP");
  const dem = of("DEM");
  if (!rep.length || !dem.length) {
    return { race, lean: null, missing: !rep.length && !dem.length ? null : !rep.length ? "REP" : "DEM" };
  }
  if ([...rep, ...dem].some((c) => c.votes == null)) return { race, lean: null, missing: null };
  const avg = (cs: typeof rep) => cs.reduce((a, c) => a + (c.votes ?? 0), 0) / cs.length;
  const r = avg(rep);
  const d = avg(dem);
  if (r + d === 0) return { race, lean: null, missing: null };
  return { race, lean: (100 * (r - d)) / (r + d) };
}

const plural = (office: string) =>
  /Senator/i.test(office) ? "Senate" : /U\.?S\.? Representative/i.test(office) ? "U.S. House" : "House";

/** The finding in a sentence: how many races were close, and the closest. */
export function marginHeadline(leans: RaceLean[], office: string) {
  const placed = leans.filter((l): l is RaceLean & { lean: number } => l.lean != null);
  if (!placed.length) return null;
  const close = placed.filter((l) => Math.abs(l.lean) < CLOSE);
  const closest = placed.toSorted((a, b) => Math.abs(a.lean) - Math.abs(b.lean))[0];
  const where = closest.race.district != null ? `district ${closest.race.district}` : raceName(closest.race);
  const body = plural(office);
  return close.length === 0
    ? `None of the ${num(placed.length)} contested ${body} races was within ${CLOSE} points; the closest, ${where}, was ${leanLabel(closest.lean)}.`
    : `${num(close.length)} of ${num(placed.length)} contested ${body} races ${close.length === 1 ? "was" : "were"} within ${CLOSE} points; the closest, ${where}, was ${leanLabel(closest.lean)}.`;
}

/** The races left off the line, in words. */
export function offLineWords(leans: RaceLean[]) {
  const noDem = leans.filter((l) => l.lean == null && l.missing === "DEM").length;
  const noRep = leans.filter((l) => l.lean == null && l.missing === "REP").length;
  const unread = leans.filter((l) => l.lean == null && l.missing === null).length;
  const parts = [
    noDem && `${num(noDem)} with no Democrat on the ballot`,
    noRep && `${num(noRep)} with no Republican`,
    unread && `${num(unread)} whose figures are not all read`,
  ].filter(Boolean);
  return parts.length ? `Not on the line: ${parts.join(", ")}.` : null;
}

const R = 5;
// room at each end for the outermost tick label ("D+60")
const PAD = 22;

/** Dots stacked up from the axis where they would touch, in order of margin. */
function stack(xs: number[]) {
  const levels: number[][] = [];
  return xs.map((x) => {
    let level = levels.findIndex((placed) => placed.every((p) => Math.abs(p - x) >= 2 * R + 2));
    if (level < 0) level = levels.push([]) - 1;
    levels[level].push(x);
    return level;
  });
}

const raceId = (r: Race) => `race-${r.key.replace(/[^\w-]+/g, "-")}`;

function winnersWords(r: Race) {
  const won = r.candidates.filter((c) => c.winner);
  if (!won.length) return "No winner marked";
  return `Elected: ${won.map((c) => `${candidateName(c.candidate)} (${partyWord(partyCode(c), c.election_year)})`).join(", ")}`;
}

export function MarginStrip({ races, office }: { races: Race[]; office: string }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [tip, setTip] = useState<Tip>(null);
  const leans = races.map(raceLean);
  const placed = leans
    .filter((l): l is RaceLean & { lean: number } => l.lean != null)
    .toSorted((a, b) => a.lean - b.lean);
  // a count before the canvass says so where the finding is stated, since a close race can still turn
  const counting = races.length > 0 && races.every((r) => r.candidates.every(isUnofficial));
  const found = marginHeadline(leans, office);
  const headline = found && counting ? `In the unofficial count, ${found[0].toLowerCase()}${found.slice(1)}` : found;
  if (!headline) return null;
  const { top, ticks } = leanSteps(Math.max(...placed.map((l) => Math.abs(l.lean))));
  const x = (v: number) => PAD + ((v + top) / (2 * top)) * (width - 2 * PAD);
  const xs = placed.map((l) => x(Math.max(-top, Math.min(top, l.lean))));
  const levels = stack(xs);
  const rows = Math.max(1, ...levels.map((l) => l + 1));
  // room above the stacks for the closest race's label
  const LABEL = 22;
  const axisY = LABEL + rows * (2 * R + 2) + 8;
  const height = axisY + 26;
  const closest = placed.reduce((a, b) => (Math.abs(b.lean) < Math.abs(a.lean) ? b : a));
  const ci = placed.indexOf(closest);
  // its label goes above the tallest stack near it, so it never sits on another dot
  const labelLevel = Math.max(...levels.filter((_, i) => Math.abs(xs[i] - xs[ci]) < 60));
  const show = (l: (typeof placed)[number], i: number) =>
    setTip({
      x: xs[i],
      y: axisY - levels[i] * (2 * R + 2) - R - 8,
      lines: [
        `${leanLabel(l.lean)}`,
        l.race.district != null ? `District ${l.race.district}` : raceName(l.race),
        winnersWords(l.race),
      ],
    });
  return (
    <figure className="margin-strip">
      <figcaption>
        <h3>{headline}</h3>
        <span className="small muted">
          Each dot is one {plural(office)} race, placed by how far the Republican ran ahead of the Democrat (in a
          two-seat district, each party's average per candidate). The races below give every figure.
        </span>
      </figcaption>
      <div className="chart-box" ref={ref} onPointerLeave={() => setTip(null)}>
        <svg width={width} height={height} role="group" aria-label={`${plural(office)} races by margin`}>
          {ticks.map((t) => (
            <g key={t}>
              <line x1={x(t)} x2={x(t)} y1={0} y2={axisY} className={t === 0 ? "chart-even" : "chart-grid"} />
              <text x={x(t)} y={axisY + 18} textAnchor="middle" className="chart-tick">
                {t === 0 ? "even" : `${t > 0 ? "R" : "D"}+${Math.abs(t)}`}
              </text>
            </g>
          ))}
          {placed.map((l, i) => {
            const cy = axisY - levels[i] * (2 * R + 2) - R - 2;
            const name = `${l.race.district != null ? `District ${l.race.district}` : raceName(l.race)}, ${leanLabel(l.lean)}. ${winnersWords(l.race)}.`;
            return (
              <a
                key={l.race.key}
                href={`#${raceId(l.race)}`}
                aria-label={name}
                onPointerEnter={() => show(l, i)}
                onFocus={() => show(l, i)}
                onBlur={() => setTip(null)}
              >
                {/* the hit area is wider than the dot */}
                <circle cx={xs[i]} cy={cy} r={R + 5} className="chart-hit" />
                <circle
                  cx={xs[i]}
                  cy={cy}
                  r={R}
                  className={`chart-dot ${l.lean > 0 ? "r" : l.lean < 0 ? "d" : "even"}`}
                />
              </a>
            );
          })}
          {/* the closest race named on the chart; the rest are in the tooltip and the tables */}
          <text
            x={xs[ci]}
            y={axisY - labelLevel * (2 * R + 2) - 2 * R - 10}
            textAnchor={xs[ci] > width - 90 ? "end" : xs[ci] < 90 ? "start" : "middle"}
            className="chart-label"
            aria-hidden="true"
          >
            {closest.race.district != null ? `District ${closest.race.district}` : "Closest"}, {leanLabel(closest.lean)}
          </text>
        </svg>
        <ChartTip tip={tip} width={width} />
      </div>
      {offLineWords(leans) && <p className="small muted">{offLineWords(leans)}</p>}
    </figure>
  );
}
