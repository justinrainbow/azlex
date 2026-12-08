// A fiscal year's budget as a story in four pictures, each headed by its finding in a sentence: the run of years the
// report covers, where the year's money goes, what became of it, and who gained and lost against the year before. The
// bars are HTML, so their names wrap and read as text; the years are an SVG line in the page's type. Every figure is
// also in words: the finding over each picture, the rows below the story, and the years' own table.
import { FailedInline } from "./Failed.tsx";
import { useState } from "react";
import { useTool } from "../api.ts";
import {
  agencyName,
  appropriated,
  bigDollars,
  fiscalYearWords,
  isGeneralFund,
  shortDollars,
} from "./Appropriations.tsx";
import type { Line } from "./Appropriations.tsx";
import { ChartTip, useWidth, type Tip } from "./Chart.tsx";
import { pctShort } from "./YearChange.tsx";
import { axisDollars, dollarSteps } from "./Chart.tsx";

/** One agency of the year, as the rows below the story have it. */
export type StoryRow = {
  agency: string;
  lines: Line[];
  approp: number;
  change: number | null;
  before: number | null;
  countedWith: string | null;
};

type YearAfr = { general: number | null; capital: number | null; supplemental: number | null; expended: number | null };
type YearTotal = { fiscal_year: number; afr: YearAfr | null };
/** A year's appropriation with its supplementals, the figure a published budget total compares with. */
const withSupplementals = (a: YearAfr | null | undefined) =>
  a ? (a.general ?? 0) + (a.capital ?? 0) + (a.supplemental ?? 0) : null;

const TOP_N = 10;
const CHANGES = 5;

const andList = (xs: string[]) =>
  xs.length > 1 ? `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}` : (xs[0] ?? "");
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const pct = (part: number, whole: number) => (whole > 0 ? Math.round((100 * part) / whole) : 0);
/** A share in words: "83%", or "under 1%" for a part too small to round to one. */
const pctWords = (part: number, whole: number) =>
  part > 0 && pct(part, whole) === 0 ? "under 1%" : `${pct(part, whole)}%`;
const sum = (lines: Line[], k: "net" | "expended" | "lapsed" | "carry_out" | "supplemental") =>
  lines.reduce((t, l) => t + (l.figures[k] ?? 0), 0);
/** Appropriated with the year's supplementals, the figure the story and the rows compare. */
const withSup = (lines: Line[]) =>
  lines.reduce((t, l) => t + appropriated(l.figures) + (l.figures.supplemental ?? 0), 0);

/** An agency's name as a sentence says it: "the Department of Transportation", "AHCCCS", "Arizona State University". */
export function theName(name: string) {
  return /^(Arizona )?(Department|Board|Office|Commission|Court|Corporation|Registrar|Governor|Legislature|Judiciary|Secretary|Attorney|Treasurer|Superintendent|State (?!University)|Auditor|Industrial|Residential|Supreme|Criminal|Health Care|Historical|Game|Navigable|Power|Exposition|Medical|Pioneers|Radiation|Water|Early|Schools?|House|Senate|Universit(y|ies) of)\b/.test(
    name,
  )
    ? `the ${name}`
    : name;
}

export type GoesBar = { name: string; key: string | null; total: number; gf: number; others: number };

/** The year's largest agencies by what was appropriated with supplementals, and the rest in one bar. */
export function goesBars(rows: StoryRow[], funds: "all" | "general", top = TOP_N): GoesBar[] {
  const ranked = rows
    .map((r) => ({
      name: agencyName(r.agency),
      key: r.lines[0]?.agency_key ?? null,
      total: withSup(r.lines),
      gf: funds === "general" ? withSup(r.lines) : withSup(r.lines.filter(isGeneralFund)),
      others: 0,
    }))
    .filter((b) => b.total > 0)
    .toSorted((a, b) => b.total - a.total);
  const head = ranked.slice(0, top);
  const rest = ranked.slice(top);
  if (rest.length) {
    head.push({
      name: `All other ${rest.length.toLocaleString("en-US")} agencies`,
      key: null,
      total: rest.reduce((t, b) => t + b.total, 0),
      gf: rest.reduce((t, b) => t + b.gf, 0),
      others: rest.length,
    });
  }
  return head;
}

/** "AHCCCS, the Department of Education and the universities take 62% of fiscal 2025's $45.3 billion." */
export function goesFinding(fy: number, bars: GoesBar[], funds: "all" | "general", q: string) {
  const total = bars.reduce((t, b) => t + b.total, 0);
  const named = bars.filter((b) => !b.others);
  if (!total || !named.length) return `Nothing was appropriated in ${fiscalYearWords(fy)} on these lines.`;
  const pool = q
    ? `the ${bigDollars(total)} on the lines that match “${q}”`
    : `fiscal ${fy}'s ${bigDollars(total)}${funds === "general" ? " from the General Fund" : ""}`;
  const first = named[0];
  if (named.length === 1) return `${cap(theName(first.name))} takes all of ${pool}.`;
  if (first.total > total / 2) return `${cap(theName(first.name))} alone takes ${pct(first.total, total)}% of ${pool}.`;
  const lead = named.slice(0, 3);
  const share = pct(
    lead.reduce((t, b) => t + b.total, 0),
    total,
  );
  return `${cap(andList(lead.map((b) => theName(b.name))))} take ${share}% of ${pool}.`;
}

export type Became = { net: number; spent: number; carried: number; reverted: number };

export function became(lines: Line[]): Became {
  return {
    net: sum(lines, "net"),
    spent: sum(lines, "expended"),
    carried: sum(lines, "carry_out"),
    reverted: sum(lines, "lapsed"),
  };
}

/** "Of the $48.8 billion available in fiscal 2025, 83% was expended, 6% carried forward and 11% reverted." */
export function becameFinding(fy: number, b: Became) {
  if (b.net <= 0) return `The report gives no money available on these lines in ${fiscalYearWords(fy)}.`;
  const parts = [`${pctWords(b.spent, b.net)} was expended`];
  if (b.carried > 0) parts.push(`${pctWords(b.carried, b.net)} carried forward`);
  if (b.reverted > 0) parts.push(`${pctWords(b.reverted, b.net)} reverted`);
  return `Of the ${bigDollars(b.net)} available in fiscal ${fy}, ${andList(parts)}.`;
}

export type ChangeBar = { name: string; change: number; before: number };

/** The largest increases and the largest cuts against the year before, each at most `n`, the increases first. */
export function changeBars(rows: StoryRow[], n = CHANGES): ChangeBar[] {
  const known = rows
    .filter(
      (r): r is StoryRow & { change: number; before: number } => r.change != null && r.before != null && !r.countedWith,
    )
    .map((r) => ({ name: agencyName(r.agency), change: r.change, before: r.before }));
  const up = known
    .filter((r) => r.change > 0)
    .toSorted((a, b) => b.change - a.change)
    .slice(0, n);
  const down = known
    .filter((r) => r.change < 0)
    .toSorted((a, b) => a.change - b.change)
    .slice(0, n)
    .toReversed();
  return [...up, ...down];
}

/** "From fiscal 2024, the largest increase went to AHCCCS, up $1.2 billion; the largest cut to the Department of
 * Economic Security, down $300 million." */
export function changeFinding(fy: number, bars: ChangeBar[]) {
  const up = bars.filter((b) => b.change > 0)[0];
  const down = bars.filter((b) => b.change < 0).at(-1);
  if (!up && !down) return `No agency's appropriation moved against fiscal ${fy - 1}'s report.`;
  const upWords = up
    ? `the largest increase went to ${theName(up.name)}, up ${bigDollars(up.change)}`
    : "no agency gained";
  const downWords = down
    ? `the largest cut to ${theName(down.name)}, down ${bigDollars(-down.change)}`
    : "no agency was cut";
  return `From fiscal ${fy - 1}, ${upWords}; ${downWords}.`;
}

/** ", peaking at $554.0 million in fiscal 2020" where a year between the first and the last stands at least a
 * quarter above both ends (a run that rose or fell steadily has no peak worth a word); otherwise "". */
export function peakWords(points: { fiscal_year: number; value: number }[]) {
  if (points.length < 3) return "";
  const first = points[0];
  const last = points[points.length - 1];
  let peak = first;
  for (const p of points) if (p.value > peak.value) peak = p;
  if (peak === first || peak === last || peak.value < 1.25 * Math.max(first.value, last.value)) return "";
  return `, peaking at ${bigDollars(peak.value)} in fiscal ${peak.fiscal_year}`;
}

/** "Appropriations, with supplementals, rose from $12.0 billion in fiscal 2002 to $45.3 billion in fiscal 2025." */
export function yearsFinding(years: YearTotal[], fy: number) {
  const held = years.filter((y) => y.afr).toSorted((a, b) => a.fiscal_year - b.fiscal_year);
  if (held.length < 2) return "The report's years.";
  const first = held[0];
  const last = held[held.length - 1];
  const a = withSupplementals(first.afr) ?? 0;
  const b = withSupplementals(last.afr) ?? 0;
  const verb = b > a * 1.02 ? "rose" : b < a * 0.98 ? "fell" : "held at about";
  const run =
    verb === "held at about"
      ? `held at about ${bigDollars(b)} from fiscal ${first.fiscal_year} to fiscal ${last.fiscal_year}`
      : `${verb} from ${bigDollars(a)} in fiscal ${first.fiscal_year} to ${bigDollars(b)} in fiscal ${last.fiscal_year}`;
  const peak = peakWords(held.map((y) => ({ fiscal_year: y.fiscal_year, value: withSupplementals(y.afr) ?? 0 })));
  const chosen = held.find((y) => y.fiscal_year === fy);
  const tail =
    chosen && chosen !== last ? `; fiscal ${fy}'s were ${bigDollars(withSupplementals(chosen.afr) ?? 0)}` : "";
  return `Appropriations, with supplementals, ${run}${peak}${tail}.`;
}

export function BudgetStory({
  fy,
  lines,
  rows,
  funds,
  q,
  priorFy,
  onPickYear,
}: {
  fy: number;
  lines: Line[];
  rows: StoryRow[];
  funds: "all" | "general";
  q: string;
  /** the year before, where its report is held; null hides the changes */
  priorFy: number | null;
  onPickYear: (fy: number) => void;
}) {
  const bars = goesBars(rows, funds);
  const flow = became(lines);
  const changes = priorFy != null ? changeBars(rows) : [];
  if (!lines.length) return null;
  return (
    <div className="story">
      {!q && funds === "all" && <YearsChart fy={fy} onPickYear={onPickYear} />}
      <figure className="story-figure">
        <figcaption>
          <h3>{goesFinding(fy, bars, funds, q)}</h3>
          <span className="small muted">
            Each bar is what the Legislature appropriated to the agency, with the year's supplementals
            {funds === "all" ? "; the darker part is the General Fund's" : ""}. The rows below the story give every
            agency.
          </span>
        </figcaption>
        <GoesBars bars={bars} funds={funds} />
      </figure>
      <figure className="story-figure">
        <figcaption>
          <h3>{becameFinding(fy, flow)}</h3>
          <span className="small muted">
            Available is what was appropriated plus money carried in and other adjustments. What was not expended was
            carried forward into the next year or reverted to its fund.
          </span>
        </figcaption>
        <BecameBar b={flow} />
      </figure>
      {priorFy != null && changes.length > 0 && (
        <figure className="story-figure">
          <figcaption>
            <h3>{changeFinding(fy, changes)}</h3>
            <span className="small muted">
              Appropriated with supplementals, against the year before's report, the same fund and search applied to
              both; the largest increases and cuts in dollars, with each agency's change as a share of what it had.
            </span>
          </figcaption>
          <ChangeBarsView bars={changes} />
        </figure>
      )}
    </div>
  );
}

function GoesBars({ bars, funds }: { bars: GoesBar[]; funds: "all" | "general" }) {
  const max = Math.max(...bars.map((b) => b.total), 1);
  const total = bars.reduce((t, b) => t + b.total, 0);
  return (
    <>
      {funds === "all" && bars.some((b) => b.gf > 0 && b.gf < b.total) && (
        <p className="story-key small" aria-hidden="true">
          <span>
            <i className="swatch gf" /> General Fund
          </span>
          <span>
            <i className="swatch other" /> Other appropriated funds
          </span>
        </p>
      )}
      <ol className="hbars" aria-hidden="true">
        {bars.map((b) => {
          const gf = Math.min(b.gf, b.total);
          const rest = b.total - gf;
          return (
            <li key={b.name} className={b.others ? "rest" : undefined}>
              <span className="hbar-name">{b.name}</span>
              <span className="hbar-track">
                {gf > 0 && <span className="hbar-fill gf" style={{ width: `${(100 * gf) / max}%` }} />}
                {rest > 0 && <span className="hbar-fill other" style={{ width: `${(100 * rest) / max}%` }} />}
              </span>
              <span className="hbar-value">
                {shortDollars(b.total)} <span className="muted">{pct(b.total, total)}%</span>
              </span>
            </li>
          );
        })}
      </ol>
    </>
  );
}

function BecameBar({ b }: { b: Became }) {
  const parts = [
    { k: "spent", name: "Expended", v: b.spent },
    { k: "carried", name: "Carried forward", v: b.carried },
    { k: "reverted", name: "Reverted", v: b.reverted },
  ].filter((p) => p.v > 0);
  const whole = parts.reduce((t, p) => t + p.v, 0);
  if (whole <= 0) return null;
  return (
    <div className="became" aria-hidden="true">
      <div className="became-bar">
        {parts.map((p) => (
          <span key={p.k} className={`became-part ${p.k}`} style={{ width: `${(100 * p.v) / whole}%` }} />
        ))}
      </div>
      <ul className="plain became-key small">
        {parts.map((p) => (
          <li key={p.k}>
            <i className={`swatch ${p.k}`} /> {p.name} <strong>{pct(p.v, whole)}%</strong>{" "}
            <span className="muted">{shortDollars(p.v)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function ChangeBarsView({ bars }: { bars: ChangeBar[] }) {
  const maxUp = Math.max(0, ...bars.map((b) => b.change));
  const maxDown = Math.max(0, ...bars.map((b) => -b.change));
  const span = maxUp + maxDown || 1;
  const zero = (100 * maxDown) / span;
  return (
    <ol className="hbars dbars" aria-hidden="true">
      {bars.map((b) => {
        const w = (100 * Math.abs(b.change)) / span;
        const up = b.change > 0;
        return (
          <li key={b.name}>
            <span className="hbar-name">{b.name}</span>
            <span className="hbar-track">
              <span className="dbar-zero" style={{ left: `${zero}%` }} />
              <span
                className={`hbar-fill ${up ? "up" : "down"}`}
                style={{ left: `${up ? zero : zero - w}%`, width: `${w}%` }}
              />
            </span>
            <span className="hbar-value">
              {up ? "+" : "−"}
              {shortDollars(Math.abs(b.change))}{" "}
              <span className="muted">{pctShort(b.before, b.before + b.change)}</span>
            </span>
          </li>
        );
      })}
    </ol>
  );
}

const TOP = 12;
const PLOT = 150;
const PAD_L = 56;
const PAD_R = 20;

/** The report's years as one line, appropriated with supplementals, the chosen year marked; a year is a link to it. */
function YearsChart({ fy, onPickYear }: { fy: number; onPickYear: (fy: number) => void }) {
  const res = useTool("get_appropriations", { by_year: true, limit: 1 });
  // a failed read of the years is said where the chart would be, not left out
  if (res.error)
    return (
      <p className="small">
        <FailedInline what="the years' totals for the chart" retry={() => res.refetch()} />
      </p>
    );
  const years: YearTotal[] = (res.data?.result ?? []).filter((y: YearTotal) => y.afr);
  // nothing until the years arrive: the plot measures its box when it mounts, so it must mount with the years
  if (years.length < 2) return null;
  return <YearsPlot years={years} fy={fy} onPickYear={onPickYear} />;
}

function YearsPlot({ years, fy, onPickYear }: { years: YearTotal[]; fy: number; onPickYear: (fy: number) => void }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [tip, setTip] = useState<Tip>(null);
  const sorted = years.toSorted((a, b) => a.fiscal_year - b.fiscal_year);
  const first = sorted[0].fiscal_year;
  const last = sorted[sorted.length - 1].fiscal_year;
  const value = (y: YearTotal) => withSupplementals(y.afr) ?? 0;
  const { top, ticks } = dollarSteps(Math.max(...sorted.map(value)));
  const inner = width - PAD_L - PAD_R;
  const x = (year: number) => PAD_L + ((year - first) / Math.max(1, last - first)) * inner;
  const y = (v: number) => TOP + PLOT - (v / top) * PLOT;
  let d = "";
  let prev: number | null = null;
  for (const yr of sorted) {
    d += `${prev != null && yr.fiscal_year === prev + 1 ? "L" : "M"}${x(yr.fiscal_year)},${y(value(yr))}`;
    prev = yr.fiscal_year;
  }
  const chosen = sorted.find((yr) => yr.fiscal_year === fy);
  const stepYears = width < 520 ? 8 : 4;
  const slot = inner / Math.max(1, last - first);
  const height = TOP + PLOT + 28;
  return (
    <figure className="story-figure years-chart">
      <figcaption>
        <h3>{yearsFinding(sorted, fy)}</h3>
        <span className="small muted">
          Every fiscal year the report is held for, all appropriated funds; the marked year is the one shown below.
          Choose another year on the line, or in the Fiscal year control above.
        </span>
      </figcaption>
      <div className="chart-box" ref={ref} onPointerLeave={() => setTip(null)}>
        {/* the axes, line and marks are decoration to a screen reader: the finding, the links and the table carry
            the figures; each year's hit area is a real link, so it stays outside the hidden group */}
        <svg width={width} height={height} role="group" aria-label="The report's fiscal years, each a link to it">
          <g aria-hidden="true">
            {ticks.map((t) => (
              <g key={t}>
                <line
                  x1={PAD_L}
                  x2={width - PAD_R}
                  y1={y(t)}
                  y2={y(t)}
                  className={t === 0 ? "chart-even" : "chart-grid"}
                />
                <text x={PAD_L - 8} y={y(t) + 4} textAnchor="end" className="chart-tick">
                  {axisDollars(t)}
                </text>
              </g>
            ))}
            {sorted
              .filter((yr) => (yr.fiscal_year - first) % stepYears === 0)
              .map((yr) => (
                <text
                  key={yr.fiscal_year}
                  x={x(yr.fiscal_year)}
                  y={TOP + PLOT + 20}
                  textAnchor="middle"
                  className="chart-tick"
                >
                  {yr.fiscal_year}
                </text>
              ))}
            <path d={d} className="chart-line approp" />
            {sorted.map((yr) => (
              <circle
                key={yr.fiscal_year}
                cx={x(yr.fiscal_year)}
                cy={y(value(yr))}
                r={3}
                className="chart-point approp"
              />
            ))}
            {chosen && (
              <g>
                <circle cx={x(chosen.fiscal_year)} cy={y(value(chosen))} r={6} className="chart-point approp chosen" />
                <text
                  x={x(chosen.fiscal_year) + (chosen.fiscal_year > first + (last - first) / 2 ? -12 : 12)}
                  y={y(value(chosen)) - 10}
                  textAnchor={chosen.fiscal_year > first + (last - first) / 2 ? "end" : "start"}
                  className="chart-label"
                >
                  Fiscal {chosen.fiscal_year}, {shortDollars(value(chosen))}
                </text>
              </g>
            )}
          </g>
          {sorted.map((yr) => (
            <a
              key={yr.fiscal_year}
              href={`?fy=${yr.fiscal_year}`}
              aria-label={`Fiscal ${yr.fiscal_year}, ${bigDollars(value(yr))} appropriated with supplementals`}
              onClick={(e) => {
                e.preventDefault();
                onPickYear(yr.fiscal_year);
              }}
              onPointerEnter={() =>
                setTip({
                  x: x(yr.fiscal_year),
                  y: TOP + 4,
                  lines: [
                    `Fiscal ${yr.fiscal_year}`,
                    `Appropriated, with supplementals ${shortDollars(value(yr))}`,
                    `Expended ${shortDollars(yr.afr?.expended ?? 0)}`,
                  ],
                })
              }
              onFocus={() =>
                setTip({
                  x: x(yr.fiscal_year),
                  y: TOP + 4,
                  lines: [`Fiscal ${yr.fiscal_year}`, `Appropriated, with supplementals ${shortDollars(value(yr))}`],
                })
              }
            >
              <rect x={x(yr.fiscal_year) - slot / 2} y={TOP} width={slot} height={PLOT} className="chart-hit" />
            </a>
          ))}
        </svg>
        <ChartTip tip={tip} width={width} />
      </div>
      <details className="years-table small">
        <summary>The figures by year</summary>
        <table>
          <thead>
            <tr>
              <th className="r">Fiscal year</th>
              <th className="r">Appropriated, with supplementals</th>
              <th className="r">Expended</th>
            </tr>
          </thead>
          <tbody>
            {sorted.map((yr) => (
              <tr key={yr.fiscal_year}>
                <td className="r">
                  {yr.fiscal_year === fy ? (
                    <strong>{yr.fiscal_year}</strong>
                  ) : (
                    <a
                      href={`?fy=${yr.fiscal_year}`}
                      onClick={(e) => {
                        e.preventDefault();
                        onPickYear(yr.fiscal_year);
                      }}
                    >
                      {yr.fiscal_year}
                    </a>
                  )}
                </td>
                <td className="r">{shortDollars(value(yr))}</td>
                <td className="r">{shortDollars(yr.afr?.expended ?? 0)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}
