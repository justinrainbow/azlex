// What changed in an agency's appropriations from one fiscal year to the next, line by line: the two years' lines
// of the Annual Financial Report matched by fund, division and name (a name's lines in a fund added together, since
// the report prints a name more than once), the largest change first, each with the act that made the newer amount
// where the index found one.
import { useState } from "react";
import { Link } from "react-router";
import { useTool } from "../api.ts";
import { useParamGroup } from "../urlState.ts";
import { appropriated, bigDollars, dollars, lineGroup, reportName, type Line } from "./Appropriations.tsx";
import { Caveats, truncatedOf } from "./Envelope.tsx";
import { Failed } from "./Failed.tsx";
import { ScrollCard } from "./ScrollCard.tsx";
import { Skeleton } from "./Skeleton.tsx";
import { actHref } from "./Text.tsx";

export type Change = {
  key: string;
  name: string;
  /** the line's fund (and, in an older report, its division) */
  group: string;
  /** appropriated the year before, with its supplementals; null where no line of that fund and name was in its
   * report */
  before: number | null;
  /** appropriated in the year, with its supplementals; null where none was in its report */
  now: number | null;
  /** the supplementals inside each figure (the Legislature's later additions, or cuts, to the year's appropriation) */
  beforeSup: number;
  nowSup: number;
  /** the acts tied to the year's lines */
  acts: Line["acts"];
};

const FIRST = 15;

/** A line's identity across years: its statement, division, fund and name as the report prints them, spacing and
 * case aside. The fund is left out (`withFund` false) when one of the two years' reports prints none. */
export const lineKey = (l: Pick<Line, "statement" | "division" | "fund" | "name">, withFund = true) =>
  [l.statement, l.division ?? "", withFund ? (l.fund ?? "") : "", l.name]
    .map((s) => String(s).trim().toUpperCase().replace(/\s+/g, " "))
    .join("|");

export const delta = (c: Change) => (c.now ?? 0) - (c.before ?? 0);

/** The two years' lines matched by fund, division and name, a name's lines in a fund summed; the largest change
 * first, then the larger line. The figure compared is what was appropriated with its supplementals, as the year's
 * page keeps them together, so it compares with a published budget total. */
export function compareLines(now: Line[], before: Line[]): Change[] {
  const m = new Map<string, Change>();
  // reports before fiscal 2009, and fiscal 2012's, number no funds: against one of those, lines match without the fund
  const withFund = now.some((l) => l.fund) && before.some((l) => l.fund);
  const add = (l: Line, which: "now" | "before") => {
    const k = lineKey(l, withFund);
    const c = m.get(k) ?? {
      key: k,
      name: reportName(l.name),
      group: lineGroup(l, withFund),
      before: null,
      now: null,
      beforeSup: 0,
      nowSup: 0,
      acts: [],
    };
    const sup = l.figures.supplemental ?? 0;
    c[which] = (c[which] ?? 0) + appropriated(l.figures) + sup;
    c[which === "now" ? "nowSup" : "beforeSup"] += sup;
    if (which === "now") {
      for (const a of l.acts) {
        if (!c.acts.some((x) => x.year === a.year && x.chapter === a.chapter && x.unit === a.unit)) c.acts.push(a);
      }
    }
    m.set(k, c);
  };
  for (const l of before) add(l, "before");
  for (const l of now) add(l, "now");
  return [...m.values()].toSorted((a, b) => Math.abs(delta(b)) - Math.abs(delta(a)) || (b.now ?? 0) - (a.now ?? 0));
}

/** "+$1,234,567", "−$5,000", "$0". */
export const signedDollars = (n: number) => (n > 0 ? `+${dollars(n)}` : dollars(n));

/** The change as a share of the year before: "up 6%", "down 0.4%", "unchanged"; a line only one report has is
 * said so. */
export function pctWords(c: Change) {
  if (c.before == null) return "new this year";
  if (c.now == null) return "not in this year's report";
  return pctOf(c.before, c.now);
}

/** "up 6%", "down 0.4%", "unchanged", "from $0": a figure against the year before's. */
export function pctOf(before: number, now: number) {
  const d = now - before;
  if (d === 0) return "unchanged";
  if (!before) return "from $0";
  const p = Math.abs((100 * d) / before);
  const dir = d > 0 ? "up" : "down";
  if (p < 0.05) return `${dir} less than 0.1%`;
  return `${dir} ${p < 10 ? p.toFixed(1) : Math.round(p).toLocaleString("en-US")}%`;
}

/** The percent alone, for beside a change in a narrow cell: "92%" of "down 92%", "less than 0.1%"; nothing where the
 * words are not a percent ("unchanged", "from $0"). */
export function pctShort(before: number, now: number) {
  const words = pctOf(before, now);
  return /^(up|down) /.test(words) ? words.replace(/^(up|down) /, "") : "";
}

const count = (n: number, one: string, many: string) => `${n.toLocaleString("en-US")} ${n === 1 ? one : many}`;

/** The change in a sentence: the agency's total, then how many lines the two reports share. */
export function changeWords(name: string, fy: number, rows: Change[]) {
  const now = rows.reduce((t, r) => t + (r.now ?? 0), 0);
  const before = rows.reduce((t, r) => t + (r.before ?? 0), 0);
  const d = now - before;
  const pct = before
    ? ` (${pctWords({ key: "", name: "", group: "", before, now, beforeSup: 0, nowSup: 0, acts: [] })})`
    : "";
  const how =
    d === 0
      ? `was unchanged at ${bigDollars(now)}`
      : `${d > 0 ? "rose" : "fell"} ${bigDollars(Math.abs(d))}${pct}, from ${bigDollars(before)} to ${bigDollars(now)}`;
  const kept = rows.filter((r) => r.now != null && r.before != null).length;
  const added = rows.filter((r) => r.before == null).length;
  const gone = rows.filter((r) => r.now == null).length;
  const lines = `${count(kept, "line is", "lines are")} in both years' reports (matched by fund and name, a name's lines added together), ${count(added, "is", "are")} new in fiscal ${fy} and ${count(gone, "of fiscal", "of fiscal")} ${fy - 1}'s ${gone === 1 ? "is" : "are"} not in it.`;
  const few =
    kept + added > 0 && kept / (kept + added) < 0.5
      ? " The two reports name their lines differently, so few match; the totals still compare."
      : "";
  return `From fiscal ${fy - 1} to fiscal ${fy}, ${name}'s appropriation, with supplementals, ${how}. ${lines}${few}`;
}

/** The supplementals inside a year's figure, under it: "with $1.2 million in supplementals", "less $300,000 in
 * reductions"; nothing where there were none. */
export function supNote(sup: number) {
  if (sup > 0) return `with ${dollars(sup)} in supplementals`;
  if (sup < 0) return `less ${dollars(-sup)} in reductions`;
  return null;
}

/** "Laws 2022, ch. 313, sec. 31" */
const cite = (a: Line["acts"][number]) => `Laws ${a.year}, ch. ${a.chapter}${a.unit ? `, sec. ${a.unit}` : ""}`;

/** The agency's lines in a fiscal year beside the year before's, the largest change first. `held` is the fiscal
 * years whose report is held, newest first. */
export function AgencyChanges({ agencyKey, name, held }: { agencyKey: string; name: string; held: number[] }) {
  const [f, update] = useParamGroup({ vs: "" });
  // the years with the year before held too
  const pairs = held.filter((y) => held.includes(y - 1));
  const fy = pairs.includes(Number(f.vs)) ? Number(f.vs) : (pairs[0] ?? null);
  const now = useTool(
    "get_appropriations",
    { agency_key: agencyKey, fiscal_year: fy ?? undefined, limit: 2000 },
    { enabled: fy != null, paged: true },
  );
  const before = useTool(
    "get_appropriations",
    { agency_key: agencyKey, fiscal_year: fy ? fy - 1 : undefined, limit: 2000 },
    { enabled: fy != null, paged: true },
  );
  const [all, setAll] = useState(false);
  if (fy == null) return null;
  const failed = now.error ?? before.error;
  const rows =
    now.data && before.data
      ? compareLines((now.data.result ?? []) as Line[], (before.data.result ?? []) as Line[])
      : null;
  const shown = rows && (all ? rows : rows.slice(0, FIRST));
  return (
    <ScrollCard label={`${name}: what changed from the year before`} id="changes">
      <h2>What changed from the year before</h2>
      <div className="filters money-filters">
        <label className="small">
          Fiscal year{" "}
          <select
            value={fy}
            onChange={(e) => update({ vs: e.target.value === String(pairs[0]) ? "" : e.target.value })}
          >
            {pairs.map((y) => (
              <option key={y} value={y}>
                {y}, against fiscal {y - 1}
              </option>
            ))}
          </select>
        </label>
      </div>
      {failed && (
        <Failed
          what={`the two years' lines`}
          error={failed}
          retry={() => {
            now.refetch();
            before.refetch();
          }}
        />
      )}
      {!failed && !rows && <Skeleton label={`Reading fiscal ${fy} and ${fy - 1}…`} shape="table" rows={8} />}
      {rows && shown && (
        <>
          <p>{changeWords(name, fy, rows)}</p>
          {/* an agency's year cut at the tool's limit: the comparison is of the lines read, and says so */}
          <Caveats caveats={truncatedOf(now.data, before.data)} />
          <p className="small muted">
            Each line's general and capital outlay appropriations with its supplementals (the Legislature's later
            additions or cuts, said under the figure), so the figures compare with a published budget total; the largest
            change first. The act under a line is the one that made its fiscal {fy} amount, where the index found one.
          </p>
          <table className="money year-change stack-table">
            <thead>
              <tr>
                <th>Line</th>
                <th className="r">Fiscal {fy - 1}</th>
                <th className="r">Fiscal {fy}</th>
                <th className="r">Change</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((r) => (
                <tr key={r.key}>
                  <td className="stack-head">
                    <span className="change-name">{r.name}</span>
                    {r.group && <span className="small muted"> {r.group}</span>}
                    {r.acts.length > 0 && (
                      <span className="money-made small">
                        {r.acts.map((a, j) => (
                          <span key={j}>
                            {j > 0 && "; "}
                            <Link to={actHref(a)}>{cite(a)}</Link>
                          </span>
                        ))}
                      </span>
                    )}
                  </td>
                  <td className="r" data-label={`Fiscal ${fy - 1}`}>
                    {r.before == null ? <span className="muted">not in the report</span> : dollars(r.before)}
                    {supNote(r.beforeSup) && <span className="small muted change-pct">{supNote(r.beforeSup)}</span>}
                  </td>
                  <td className="r" data-label={`Fiscal ${fy}`}>
                    {r.now == null ? <span className="muted">not in the report</span> : dollars(r.now)}
                    {supNote(r.nowSup) && <span className="small muted change-pct">{supNote(r.nowSup)}</span>}
                  </td>
                  <td className="r change" data-label="Change">
                    {signedDollars(delta(r))}
                    <span className="small muted change-pct">{pctWords(r)}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {rows.length > FIRST && (
            <p className="small">
              <button type="button" className="link" onClick={() => setAll(!all)} aria-expanded={all}>
                {all
                  ? `Show the ${FIRST} largest changes only`
                  : `Show all ${rows.length.toLocaleString("en-US")} lines`}
              </button>
            </p>
          )}
        </>
      )}
    </ScrollCard>
  );
}
