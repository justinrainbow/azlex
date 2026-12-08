// One agency across the years (get_appropriations agency_key + by_year, b2d95c7): what the Legislature appropriated and
// what the agency expended, from GAO's Annual Financial Report, and beside them, never added in, the Governor's budget
// office's actual for the agency's appropriated funds, a second series that is never joined to the first.
import { WebLink } from "../components/WebLink.tsx";
import { peakWords } from "../components/BudgetStory.tsx";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { useTool } from "../api.ts";
import {
  agencyHref,
  agencyName,
  bigDollars,
  dollars,
  fiscalYearWords,
  reportName,
  shortDollars,
  TERMS,
} from "../components/Appropriations.tsx";
import { axisDollars, ChartTip, dollarSteps, type Tip, useWidth } from "../components/Chart.tsx";
import { Caveats, truncatedOf } from "../components/Envelope.tsx";
import { Failed } from "../components/Failed.tsx";
import { Entry, type ContentsItem, type Vital } from "../components/Entry.tsx";
import { GovernorAsk, ReorgNotes, type Reorg } from "../components/ExecBudget.tsx";
import { ScrollCard } from "../components/ScrollCard.tsx";
import { Skeleton } from "../components/Skeleton.tsx";
import { AgencyChanges, supNote } from "../components/YearChange.tsx";

type Afr = {
  lines: number;
  carry_in: number | null;
  general: number | null;
  capital: number | null;
  supplemental: number | null;
  net: number | null;
  expended: number | null;
  lapsed: number | null;
  carry_out: number | null;
};
type Ospb = { thousands: number; book: number; page: number | null; source_url: string | null };
export type AgencyYear = {
  fiscal_year: number;
  afr?: Afr | null;
  executive_budget_actual?: Ospb | null;
  reorganisation?: Reorg[] | null;
};

export const yearAppropriated = (a: Afr | null | undefined) => (a ? (a.general ?? 0) + (a.capital ?? 0) : null);
/** What was appropriated with the year's supplementals, the figure a published budget total compares with: a year
 * whose report prints the main appropriation among the supplementals (Education's fiscal 2010) reads whole. */
export const withSupplementals = (a: Afr | null | undefined) =>
  a ? (a.general ?? 0) + (a.capital ?? 0) + (a.supplemental ?? 0) : null;
export const ospbDollars = (o: Ospb | null | undefined) => (o ? Math.round(o.thousands * 1000) : null);

/** The finding in a sentence: the first and last appropriation the report holds, and the years it does not. */
export function agencyFinding(name: string, years: AgencyYear[]) {
  const afr = years.filter((y) => y.afr);
  if (afr.length < 2) {
    const o = years.filter((y) => y.executive_budget_actual);
    return o.length
      ? `${name}: the budget office's actual for its appropriated funds, ${o.length} ${o.length === 1 ? "year" : "years"}.`
      : `${name}: no figures held.`;
  }
  const first = afr[0];
  const last = afr[afr.length - 1];
  const a = withSupplementals(first.afr) ?? 0;
  const b = withSupplementals(last.afr) ?? 0;
  const verb = b > a * 1.02 ? "rose" : b < a * 0.98 ? "fell" : "held at about";
  const peak = peakWords(afr.map((y) => ({ fiscal_year: y.fiscal_year, value: withSupplementals(y.afr) ?? 0 })));
  return verb === "held at about"
    ? `Appropriations to ${name}, with supplementals, held at about ${bigDollars(b)} from fiscal ${first.fiscal_year} to fiscal ${last.fiscal_year}${peak}.`
    : `Appropriations to ${name}, with supplementals, ${verb} from ${bigDollars(a)} in fiscal ${first.fiscal_year} to ${bigDollars(b)} in fiscal ${last.fiscal_year}${peak}.`;
}

/** The opening's figures, from the newest report held: what was appropriated with supplementals and what was
 * expended, its lines, the reports held, and the budget office's newest actual, a different count shown apart. */
export function agencyVitals(years: AgencyYear[]): Vital[] {
  const afr = years.filter((y) => y.afr).toSorted((a, b) => a.fiscal_year - b.fiscal_year);
  const newest = afr[afr.length - 1];
  const all = years.map((y) => y.fiscal_year).toSorted((a, b) => a - b);
  const missing = all.length ? all[all.length - 1] - all[0] + 1 - afr.length : 0;
  const ospb = years.filter((y) => y.executive_budget_actual).toSorted((a, b) => b.fiscal_year - a.fiscal_year)[0];
  return [
    {
      label: "Reports held",
      value: afr.length ? String(afr.length) : null,
      note: afr.length
        ? `fiscal ${afr[0].fiscal_year}–${newest.fiscal_year}${missing > 0 ? `; ${missing} ${missing === 1 ? "year" : "years"} without` : ""}`
        : undefined,
    },
    {
      label: newest ? `Appropriated, fiscal ${newest.fiscal_year}` : "Appropriated",
      value: newest ? bigDollars(withSupplementals(newest.afr) ?? 0) : null,
      note: "with supplementals",
    },
    {
      label: newest ? `Expended, fiscal ${newest.fiscal_year}` : "Expended",
      value: newest ? bigDollars(newest.afr!.expended ?? 0) : null,
      note: newest?.afr?.net != null ? `of ${bigDollars(newest.afr.net)} available` : undefined,
    },
    {
      label: "Lines",
      value: newest ? String(newest.afr!.lines) : null,
      note: newest ? `in the fiscal ${newest.fiscal_year} report` : undefined,
    },
    {
      label: ospb ? `Budget office, fiscal ${ospb.fiscal_year}` : "Budget office",
      value: ospb ? bigDollars(ospbDollars(ospb.executive_budget_actual) ?? 0) : null,
      note: "its actual, counted differently",
    },
  ];
}

/** Labels at their y, pushed apart so none is closer than `gap` to the next; a label of two `lines` needs twice
 * the room below it. */
export function spaceLabels<T extends { y: number; lines?: number }>(labels: T[], gap: number): T[] {
  const out = labels.toSorted((a, b) => a.y - b.y).map((l) => ({ ...l }));
  for (let i = 1; i < out.length; i++) {
    const need = gap * (out[i - 1].lines ?? 1);
    if (out[i].y - out[i - 1].y < need) out[i].y = out[i - 1].y + need;
  }
  return out;
}

/** A series' name in the chart's right margin, level with its last mark; a second line sits under the first. */
type EndLabel = { text: string; second?: string; y: number; strong: boolean; mark: string; lines?: number };

const TOP = 16;
const PLOT = 220;
const PAD_L = 64;
const PAD_R = 152;

function AgencyChart({ years }: { years: AgencyYear[] }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [tip, setTip] = useState<Tip>(null);
  const ys = years.map((y) => y.fiscal_year);
  const first = Math.min(...ys);
  const last = Math.max(...ys);
  const values = years.flatMap((y) => [
    withSupplementals(y.afr),
    y.afr?.expended ?? null,
    ospbDollars(y.executive_budget_actual),
  ]);
  const { top, ticks } = dollarSteps(Math.max(0, ...values.filter((v): v is number => v != null)));
  const x = (fy: number) => PAD_L + ((fy - first) / Math.max(1, last - first)) * (width - PAD_L - PAD_R);
  const y = (v: number) => TOP + PLOT - (v / top) * PLOT;
  // a line through the report's years, broken where a year is not held
  const path = (f: (yr: AgencyYear) => number | null) => {
    let d = "";
    let prev: number | null = null;
    for (const yr of years.toSorted((a, b) => a.fiscal_year - b.fiscal_year)) {
      const v = f(yr);
      if (v == null) {
        prev = null;
        continue;
      }
      d += `${prev != null && yr.fiscal_year === prev + 1 ? "L" : "M"}${x(yr.fiscal_year)},${y(v)}`;
      prev = yr.fiscal_year;
    }
    return d;
  };
  const afrYears = years.filter((yr) => yr.afr);
  const lastAfr = afrYears.at(-1);
  const ospbYears = years.filter((yr) => yr.executive_budget_actual);
  const lastOspb = ospbYears.at(-1);
  // a year label every few years, fewer where the chart is narrow
  const stepYears = width < 520 ? 8 : last - first > 12 ? 4 : 2;
  const endLabels = spaceLabels<EndLabel>(
    (
      [
        lastAfr && {
          text: "Appropriated,",
          second: "with supplementals",
          y: y(withSupplementals(lastAfr.afr) ?? 0),
          strong: true,
          mark: "approp",
          lines: 2,
        },
        lastAfr && { text: "Expended", y: y(lastAfr.afr?.expended ?? 0), strong: false, mark: "spent" },
        lastOspb && {
          text: "Budget office,",
          second: "appropriated funds",
          y: y(ospbDollars(lastOspb.executive_budget_actual) ?? 0),
          strong: false,
          mark: "ring",
          // the second line sits under the first
          lines: 2,
        },
      ] as (EndLabel | undefined)[]
    ).filter((l): l is EndLabel => !!l),
    15,
  );
  const show = (yr: AgencyYear) =>
    setTip({
      x: x(yr.fiscal_year),
      y: TOP + 4,
      lines: [
        `Fiscal ${yr.fiscal_year}`,
        ...(yr.afr
          ? [
              `Appropriated, with supplementals ${shortDollars(withSupplementals(yr.afr) ?? 0)}`,
              `Expended ${shortDollars(yr.afr.expended ?? 0)}`,
            ]
          : ["The report is not held"]),
        ...(yr.executive_budget_actual
          ? [`Budget office, appropriated funds ${shortDollars(ospbDollars(yr.executive_budget_actual) ?? 0)}`]
          : []),
      ],
    });
  const height = TOP + PLOT + 28;
  return (
    <figure className="agency-chart" id="over-the-years">
      <figcaption>
        <h2>Over the years</h2>
        <span className="small muted">
          The lines are the State's Annual Financial Report: what was appropriated, with the year's supplementals (a
          report can print much of an appropriation among them, as fiscal 2010's does for school aid), and what was
          expended
          {years.some((yr) => !yr.afr) ? ", broken where a year has none of the report's figures for the agency" : ""}.
          The rings are the Governor's budget office's actual for the agency's appropriated funds, a different count,
          never joined to the lines. The table below gives every figure, and the agency's spending from non-appropriated
          funds where the budget office prints it: a dip in the rings can be spending moved to those funds, not a cut.
        </span>
      </figcaption>
      <div className="chart-box" ref={ref} onPointerLeave={() => setTip(null)}>
        <svg width={width} height={height} aria-hidden="true">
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
          {ys
            .filter((fy) => (fy - first) % stepYears === 0)
            .map((fy) => (
              <text key={fy} x={x(fy)} y={TOP + PLOT + 20} textAnchor="middle" className="chart-tick">
                {fy}
              </text>
            ))}
          <path d={path((yr) => withSupplementals(yr.afr))} className="chart-line approp" />
          <path d={path((yr) => yr.afr?.expended ?? null)} className="chart-line spent" />
          {afrYears.map((yr) => (
            <g key={yr.fiscal_year}>
              <circle
                cx={x(yr.fiscal_year)}
                cy={y(withSupplementals(yr.afr) ?? 0)}
                r={3}
                className="chart-point approp"
              />
              <circle cx={x(yr.fiscal_year)} cy={y(yr.afr?.expended ?? 0)} r={3} className="chart-point spent" />
            </g>
          ))}
          {ospbYears.map((yr) => (
            <circle
              key={yr.fiscal_year}
              cx={x(yr.fiscal_year)}
              cy={y(ospbDollars(yr.executive_budget_actual) ?? 0)}
              r={4.5}
              className="chart-ring"
            />
          ))}
          {/* each series named in the right margin, level with its last mark, not in a key */}
          {endLabels.map((l) => (
            <g key={l.text}>
              {/* the series' own mark beside its name, so the name, not the colour alone, says which is which */}
              {l.mark === "ring" ? (
                <circle cx={width - PAD_R + 17} cy={l.y} r={4} className="chart-ring" />
              ) : (
                <line
                  x1={width - PAD_R + 8}
                  x2={width - PAD_R + 26}
                  y1={l.y}
                  y2={l.y}
                  className={`chart-line ${l.mark}`}
                />
              )}
              <text x={width - PAD_R + 32} y={l.y + 4} className={l.strong ? "chart-label" : "chart-note"}>
                {l.text}
                {l.second && (
                  <tspan x={width - PAD_R + 32} dy={15} className={l.strong ? "chart-note" : undefined}>
                    {l.second}
                  </tspan>
                )}
              </text>
            </g>
          ))}
          {years.map((yr) => (
            <rect
              key={yr.fiscal_year}
              x={x(yr.fiscal_year) - (width - PAD_L - PAD_R) / Math.max(1, last - first) / 2}
              y={TOP}
              width={(width - PAD_L - PAD_R) / Math.max(1, last - first)}
              height={PLOT}
              className="chart-hit"
              onPointerEnter={() => show(yr)}
            />
          ))}
        </svg>
        <ChartTip tip={tip} width={width} />
      </div>
    </figure>
  );
}

type Printed = { name: string; lines: number };
export type NamedLine = { agency: string; agency_key: string | null; name: string; figures: { net?: number | null } };

/** The names a key's lines print in one year's report, the most used first: ["DEPARTMENT OF CORRECTIONS" (26 lines),
 * "STATE EDUCATION FUND FOR CORRECTIONAL EDUCATION" (25)]. */
export function namesPrinted(lines: Pick<NamedLine, "agency">[]): Printed[] {
  const counts = new Map<string, number>();
  for (const l of lines) counts.set(l.agency, (counts.get(l.agency) ?? 0) + 1);
  return [...counts]
    .map(([name, n]) => ({ name, lines: n }))
    .toSorted((a, b) => b.lines - a.lines || a.name.localeCompare(b.name));
}

/** The other keys a name's lines are printed under, each with its line count and its largest line, for the link to
 * the other page: the report's Department of Administration is two keys, the department and the aid it passes on. */
export function otherKeysPrinted(lines: NamedLine[], name: string, key: string) {
  const by = new Map<string, { key: string; lines: number; largest: string; net: number }>();
  for (const l of lines) {
    if (l.agency !== name || !l.agency_key || l.agency_key === key) continue;
    const o = by.get(l.agency_key) ?? { key: l.agency_key, lines: 0, largest: l.name, net: -Infinity };
    o.lines += 1;
    if ((l.figures.net ?? 0) > o.net) Object.assign(o, { largest: l.name, net: l.figures.net ?? 0 });
    by.set(l.agency_key, o);
  }
  return [...by.values()].toSorted((a, b) => b.lines - a.lines);
}

const lineCount = (n: number) => (n === 1 ? "1 line" : `${n.toLocaleString("en-US")} lines`);

/** "Fiscal 2025's report prints these lines under two names: Department of Corrections (26 lines) and State Education
 * Fund for Correctional Education (25 lines). Both are counted here." */
export function namesWords(printed: Printed[], fy: number) {
  const list = printed.map((p) => `${agencyName(p.name)} (${lineCount(p.lines)})`);
  const named = list.length > 2 ? `${list.slice(0, -1).join(", ")} and ${list[list.length - 1]}` : list.join(" and ");
  const count = ["two", "three", "four", "five"][printed.length - 2] ?? String(printed.length);
  return `Fiscal ${fy}'s report prints these lines under ${count} names: ${named}. ${printed.length === 2 ? "Both" : "All"} are counted here.`;
}

/** "The report prints a second Department of Administration under another key, with 42 lines in fiscal 2025, the
 * largest Operating State Aid - Maricopa; it is not counted here." */
export function otherKeyWords(name: string, o: { lines: number; largest: string }, fy: number) {
  return `The report prints a second ${name} under another key, with ${lineCount(o.lines)} in fiscal ${fy}, the largest ${reportName(o.largest)}; it is not counted here.`;
}

/** The newest report's lines that print no expenditure and lapse whole, in a sentence; null where there are none. The
 * universities' collections funds are printed so from fiscal 2019, which is why their expended totals fall then. */
export function noExpenditureWords(lines: any[], fy: number): string | null {
  const whole = lines.filter((x) => x.figures?.net > 0 && !x.figures?.expended && x.figures?.lapsed === x.figures?.net);
  if (!whole.length) return null;
  const one = whole.length === 1;
  const names = whole.map((x) => reportName(x.name));
  const listed = names.length <= 3 ? names : [...names.slice(0, 2), `${names.length - 2} more`];
  const list = listed.length === 1 ? listed[0] : `${listed.slice(0, -1).join(", ")} and ${listed.at(-1)}`;
  const uni = whole.some((x) => /COLLECTIONS/i.test(`${x.fund ?? ""} ${x.name}`));
  return (
    `In the fiscal ${fy} report, ${one ? "one line prints" : `${whole.length} lines print`} no expenditure and ` +
    `lapse${one ? "s" : ""} the whole appropriation (${list}): the report records none against ${one ? "it" : "them"}, ` +
    `which is not to say nothing was spent.` +
    (uni
      ? " The universities' tuition and fee collections funds are printed this way in every report from fiscal 2019, so their expended totals fall from fiscal 2018."
      : "")
  );
}

export function AgencyMoney() {
  const { key = "" } = useParams();
  const res = useTool("get_appropriations", { agency_key: key, by_year: true });
  // the agency's name, from one of its lines (the newest report's wording)
  const newestAfr =
    (res.data?.result as AgencyYear[] | undefined)
      ?.filter((y) => y.afr)
      .reduce((m, y) => Math.max(m, y.fiscal_year), 0) ?? 0;
  // the newest report's lines under the key: the agency's name is the one most of them print, and a second name it
  // prints some under (fiscal 2025 lists the State Education Fund for Correctional Education under Corrections' key)
  const inYear = useTool(
    "get_appropriations",
    { agency_key: key, fiscal_year: newestAfr || undefined, limit: 2000 },
    { enabled: !!newestAfr, paged: true },
  );
  const printed = namesPrinted(inYear.data?.result ?? []);
  const rawName = printed[0]?.name;
  // the report prints the Department of Administration under two keys: the other key's lines, for a link to its page
  const sameName = useTool(
    "get_appropriations",
    { agency: rawName, fiscal_year: newestAfr || undefined, limit: 2000 },
    { enabled: !!rawName && !!newestAfr, paged: true },
  );
  const otherKeys = otherKeysPrinted(sameName.data?.result ?? [], rawName ?? "", key);
  const exec = useTool("get_executive_budget", { agency_key: key, limit: 1 });
  // the budget office's summary row for the agency's non-appropriated funds: where appropriated spending dips, it can
  // have moved here (Corrections, fiscal 2022: $584M appropriated, $743M non-appropriated)
  const nonApprop = useTool("get_executive_budget", {
    agency_key: key,
    table: "Summary",
    name: "Non-Appropriated",
    kind: "actual",
    limit: 200,
  });
  const nonByYear = new Map<number, { dollars: number; book: number; page: number | null; url: string | null }>(
    ((nonApprop.data?.result ?? []) as any[])
      .filter((r) => /^non-appropriated funds$/i.test(String(r.name).trim()) && r.thousands?.actual != null)
      .map((r) => [
        r.fiscal_year,
        {
          dollars: Math.round(r.thousands.actual * 1000),
          book: r.from?.actual?.book,
          page: r.from?.actual?.page ?? null,
          url: r.from?.actual?.source_url ?? null,
        },
      ]),
  );
  const name = agencyName(rawName ?? exec.data?.result?.[0]?.agency ?? key);
  const years: AgencyYear[] = (res.data?.result ?? []).toSorted(
    (a: AgencyYear, b: AgencyYear) => b.fiscal_year - a.fiscal_year,
  );
  // the column is left out where no year has the budget office's figure or a non-appropriated note
  const showOspb = years.some((yr) => yr.executive_budget_actual) || nonByYear.size > 0;
  const held = years.filter((y) => y.afr).map((y) => y.fiscal_year);
  const span = years.length ? `${years[years.length - 1].fiscal_year}–${years[0].fiscal_year}` : undefined;
  const contents: ContentsItem[] = [
    { href: "#over-the-years", label: "Over the years" },
    { href: "#years", label: "Each year", count: years.length },
    // the changes are shown only where a year and the year before are both held
    ...(held.some((y) => held.includes(y - 1))
      ? [{ href: "#changes", label: "What changed from the year before" }]
      : []),
  ];
  return (
    <div>
      <Entry
        run={
          <p className="crumbs muted small">
            <Link to="/appropriations">Appropriations</Link> › {name}
          </p>
        }
        title={name}
        titleKey={span}
        subject="Its appropriations and spending in every fiscal year held: the State's Annual Financial Report from 2002, and the Governor's budget office's actual beside it, counted differently and never added in."
        finding={years.length ? agencyFinding(name, years.toReversed()) : null}
        vitals={years.length ? agencyVitals(years) : undefined}
        // the newest report's lines, read for the names it prints, can be cut too: said, not hidden
        caveats={years.length ? [...(res.data?.caveats ?? []), ...truncatedOf(inYear.data, sameName.data)] : undefined}
        contents={years.length ? contents : undefined}
      />
      {res.isPending && <Skeleton label={`Reading ${name}'s years…`} shape="table" rows={10} />}
      {res.error && <Failed what={`${name}'s years`} error={res.error} retry={() => res.refetch()} />}
      {res.data && !years.length && (
        <section className="card">
          <p className="muted">No figures are held for this agency.</p>
          <Caveats caveats={res.data.caveats} />
        </section>
      )}
      {years.length > 0 && (
        <>
          {newestAfr > 0 && (printed.length > 1 || otherKeys.length > 0) && (
            <p className="small money-names">
              {printed.length > 1 && `${namesWords(printed, newestAfr)} `}
              {otherKeys.map((o) => (
                <span key={o.key}>
                  {otherKeyWords(name, o, newestAfr)}{" "}
                  <Link to={agencyHref(o.key)}>The other {name}, across the years</Link>.{" "}
                </span>
              ))}
            </p>
          )}
          {newestAfr > 0 && noExpenditureWords(inYear.data?.result ?? [], newestAfr) && (
            <p className="small money-names">{noExpenditureWords(inYear.data?.result ?? [], newestAfr)}</p>
          )}
          <AgencyChart years={years.toReversed()} />
          <ScrollCard label={`${name}: each year`} id="years">
            <h2>Each year</h2>
            <p className="small muted">
              {TERMS}
              {!showOspb && <> The Governor's budget office's books give no actual for {name} in any year.</>}
            </p>
            <table className="money agency-years stack-table">
              <thead>
                <tr>
                  <th>Fiscal year</th>
                  <th className="r">Appropriated</th>
                  <th className="r">Available</th>
                  <th className="r">Expended</th>
                  <th className="r">Reverted</th>
                  <th className="r">Carried forward</th>
                  {showOspb && <th className="r">Budget office's actual, appropriated funds</th>}
                </tr>
              </thead>
              <tbody>
                {years.map((yr) => {
                  const a = yr.afr;
                  const o = yr.executive_budget_actual;
                  return (
                    <tr key={yr.fiscal_year}>
                      <td className="stack-head nowrap">
                        {a ? (
                          <Link to={`/appropriations?fy=${yr.fiscal_year}&q=${encodeURIComponent(name)}`}>
                            {yr.fiscal_year}
                          </Link>
                        ) : (
                          yr.fiscal_year
                        )}
                        {a && <span className="muted small"> {a.lines === 1 ? "1 line" : `${a.lines} lines`}</span>}
                        {yr.reorganisation?.length ? <ReorgNotes reorgs={yr.reorganisation} /> : null}
                      </td>
                      {a ? (
                        <>
                          <td className="r" data-label="Appropriated">
                            {dollars(yearAppropriated(a))}
                            {supNote(a.supplemental ?? 0) && (
                              <span className="agency-cite small muted">{supNote(a.supplemental ?? 0)}</span>
                            )}
                          </td>
                          <td className="r" data-label="Available">
                            {dollars(a.net)}
                          </td>
                          <td className="r" data-label="Expended">
                            {dollars(a.expended)}
                          </td>
                          <td className="r" data-label="Reverted">
                            {dollars(a.lapsed)}
                          </td>
                          <td className="r" data-label="Carried forward">
                            {dollars(a.carry_out)}
                          </td>
                        </>
                      ) : (
                        <td colSpan={5} className="muted" data-label="The report">
                          The report for {fiscalYearWords(yr.fiscal_year)} is not held
                        </td>
                      )}
                      {showOspb && (
                        <td className="r" data-label="Budget office's actual, appropriated funds">
                          {o ? (
                            <>
                              {dollars(ospbDollars(o))}
                              {o.source_url && (
                                <WebLink
                                  href={`${o.source_url}${o.page ? `#page=${o.page}` : ""}`}
                                  className="small agency-cite"
                                >
                                  fiscal {o.book} book{o.page ? `, p.\u00a0${o.page}` : ""}
                                </WebLink>
                              )}
                            </>
                          ) : (
                            <span className="muted">none held</span>
                          )}
                          {nonByYear.has(yr.fiscal_year) && (
                            <span className="agency-cite small muted">
                              and {dollars(nonByYear.get(yr.fiscal_year)!.dollars)} from non-appropriated funds
                            </span>
                          )}
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </ScrollCard>
          <AgencyChanges agencyKey={key} name={name} held={held} />
        </>
      )}
      {key && <GovernorAsk agencyKey={key} name={name} />}
    </div>
  );
}
