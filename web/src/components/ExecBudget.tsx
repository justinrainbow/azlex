// A fiscal year whose Annual Financial Report is not held (none since fc96145, FY2002-2025 all held), answered from the Governor's
// budget office's agency books (ADR 0014, get_executive_budget): each agency's actual spending from its appropriated
// funds, in OSPB's own figures, labelled as theirs and never added to the report's.
import { WebLink } from "./WebLink.tsx";
import { useState } from "react";
import { useTool } from "../api.ts";
import { Link } from "react-router";
import { AgencyHeading, agencyHref, bigDollars, dollars, fiscalYearWords, reportName } from "./Appropriations.tsx";
import { Caveats } from "./Envelope.tsx";
import { Failed } from "./Failed.tsx";
import { Info } from "./Info.tsx";
import { ScrollBox } from "./ScrollCard.tsx";
import { Skeleton } from "./Skeleton.tsx";

type Source = { book: number; label: string; page: number | null; source_url: string | null };
export type ExecRow = {
  agency: string;
  agency_key?: string | null;
  table: string;
  name: string;
  fiscal_year: number;
  thousands: Partial<Record<"actual" | "appropriation" | "expenditure_plan" | "recommendation" | "change", number>>;
  from: Partial<Record<string, Source>>;
  reorganisation?: Reorg[];
};

/** An agency split, merged or renamed in the years given, from the reviewed list the money tools attach. */
export type Reorg = {
  kind: string;
  fiscal_years: number[];
  effective?: string | null;
  act?: string | null;
  note: string;
  role: "from" | "to" | "same" | string;
};

/** The reorganisations on some rows, each once. */
export const reorgsOf = (rows: { reorganisation?: Reorg[] | null }[]) => {
  const seen = new Map<string, Reorg>();
  for (const r of rows) for (const g of r.reorganisation ?? []) seen.set(`${g.kind}|${g.role}|${g.note}`, g);
  return [...seen.values()];
};

/** "fiscal 2015", "fiscal 2020 to 2023". */
const yearsWords = (ys: number[]) => {
  const s = ys.toSorted((a, b) => a - b);
  return s.length > 1 ? `fiscal ${s[0]} to ${s.at(-1)}` : `fiscal ${s[0]}`;
};

/** A reorganisation in short words, from this agency's side: "Part split off to another agency in fiscal 2015". */
export function reorgWords(g: Reorg) {
  const ys = yearsWords(g.fiscal_years);
  if (g.kind === "split")
    return g.role === "to" ? `Formed from another agency in ${ys}` : `Part split off to another agency in ${ys}`;
  if (g.kind === "merged")
    return g.role === "to" ? `Took in another agency in ${ys}` : `Merged into another agency in ${ys}`;
  if (g.kind === "renamed") return `Printed under another name in ${ys}`;
  return `Reorganised in ${ys}`;
}

/** Each reorganisation as a line under the agency's name, its full note and act a tap away, so a year's figures
 * that move because the agency changed are not read as a choice. */
export function ReorgNotes({ reorgs }: { reorgs: Reorg[] }) {
  if (!reorgs.length) return null;
  return (
    <>
      {reorgs.map((g) => (
        <span className="small muted reorg" key={`${g.kind}|${g.role}|${g.note}`}>
          {reorgWords(g)}
          <Info
            label={`About: ${reorgWords(g).toLowerCase()}`}
            text={`${g.note} ${g.act ? `${g.act}.` : "No act is named for it."}`}
          />
        </span>
      ))}
    </>
  );
}

/** OSPB prints thousands: the figure in dollars. */
export const fromThousands = (k: number | undefined) => (k == null ? null : Math.round(k * 1000));

/** One agency's appropriated funds for the year, and its total as the book prints it. */
export type ExecAgency = { agency: string; total: ExecRow | null; funds: ExecRow[]; actual: number };

/** The year's rows by agency: only the appropriated funds (the report's own scope), the agency's total apart from
 * its funds, the largest actual first. */
export function execAgencies(rows: ExecRow[]): ExecAgency[] {
  const mine = rows.filter((r) => /^BY APPROPRIATED FUND/i.test(r.table));
  const names = [...new Set(mine.map((r) => r.agency))];
  return names
    .map((agency) => {
      const these = mine.filter((r) => r.agency === agency);
      const total = these.find((r) => /^agency total/i.test(r.name)) ?? null;
      const funds = these
        .filter((r) => r !== total)
        .toSorted((a, b) => (b.thousands.actual ?? 0) - (a.thousands.actual ?? 0));
      const actual =
        fromThousands(total?.thousands.actual) ??
        funds.reduce((t, r) => t + (fromThousands(r.thousands.actual) ?? 0), 0);
      return { agency, total, funds, actual };
    })
    .filter((a) => a.actual > 0 || a.funds.length > 0)
    .toSorted((a, b) => b.actual - a.actual);
}

/** The year in a sentence: what is not held, what stands in, and whose figures they are. */
export function execYearWords(fy: number, agencies: ExecAgency[]) {
  const total = agencies.reduce((t, a) => t + a.actual, 0);
  const book = agencies.find((a) => a.total?.from.actual)?.total?.from.actual?.book;
  return `The State's Annual Financial Report for ${fiscalYearWords(fy)} is not held. In its place, the Governor's budget office (OSPB) printed each agency's actual spending from its appropriated funds${book ? ` in its fiscal ${book} agency book` : ""}: ${bigDollars(total)} across ${agencies.length === 1 ? "one agency" : `${agencies.length.toLocaleString("en-US")} agencies`}. These are OSPB's figures, by agency and fund, not the report's lines, and are never added to them.`;
}

const FIRST = 20;

export function ExecYear({ fy }: { fy: number }) {
  const res = useTool("get_executive_budget", { fiscal_year: fy, table: "FUND", limit: 3000 }, { paged: true });
  const [all, setAll] = useState(false);
  if (res.isPending) return <Skeleton label={`Reading the budget office's fiscal ${fy}…`} shape="table" rows={10} />;
  if (res.error)
    return <Failed what={`the budget office's fiscal ${fy}`} error={res.error} retry={() => res.refetch()} />;
  const agencies = execAgencies((res.data?.result ?? []) as ExecRow[]);
  const listed = all ? agencies : agencies.slice(0, FIRST);
  return (
    <section className="card" id="money">
      <h2>Fiscal {fy}, from the budget office</h2>
      <Caveats caveats={res.data?.caveats} />
      {agencies.length ? (
        <>
          <p>{execYearWords(fy, agencies)}</p>
          <p className="small muted">
            By agency, the largest actual first; open one for its appropriated funds, each with the book and page it is
            printed on. Thousands as printed, written here in dollars.
          </p>
          <AgencyHeading figure="Actual" spent="" count="Funds" />
          <div className="money-agencies">
            {listed.map((a) => (
              <ExecAgencyRow key={a.agency} a={a} />
            ))}
          </div>
          {agencies.length > FIRST && (
            <button type="button" className="link" onClick={() => setAll(!all)} aria-expanded={all}>
              {all ? `Show the ${FIRST} largest only` : `Show all ${agencies.length.toLocaleString("en-US")} agencies`}
            </button>
          )}
        </>
      ) : (
        <p className="muted">The budget office's books held give no actual spending for fiscal {fy}.</p>
      )}
    </section>
  );
}

const cite = (s: Source | undefined) =>
  s ? (
    s.source_url ? (
      <WebLink href={`${s.source_url}${s.page ? `#page=${s.page}` : ""}`}>
        Fiscal {s.book} book{s.page ? `, p.\u00a0${s.page}` : ""}
      </WebLink>
    ) : (
      `Fiscal ${s.book} book${s.page ? `, p.\u00a0${s.page}` : ""}`
    )
  ) : null;

function ExecAgencyRow({ a }: { a: ExecAgency }) {
  const [open, setOpen] = useState(false);
  const has = (k: "appropriation" | "expenditure_plan") => a.funds.some((f) => f.thousands[k] != null);
  const planKey = has("appropriation") ? "appropriation" : has("expenditure_plan") ? "expenditure_plan" : null;
  return (
    <details className="money-agency" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>
        <span className="money-agency-name">{reportName(a.agency)}</span>
        <span className="muted small">
          {a.funds.length === 1 ? "1 fund" : `${a.funds.length.toLocaleString("en-US")} funds`}
        </span>
        <span className="money-figure">
          {dollars(a.actual)}
          <span className="money-unit"> actual</span>
        </span>
        <span className="muted small money-spent" />
      </summary>
      {open && (
        <ScrollBox label={`${reportName(a.agency)}: its funds`}>
          <table className="money stack-table">
            <thead>
              <tr>
                <th>Appropriated fund</th>
                {planKey && <th className="r">{planKey === "appropriation" ? "Appropriation" : "Expenditure plan"}</th>}
                <th className="r">Actual</th>
                <th>Printed in</th>
              </tr>
            </thead>
            <tbody>
              {a.funds.map((f, i) => (
                <tr key={i}>
                  <td className="stack-head">{reportName(f.name)}</td>
                  {planKey && (
                    <td className="r" data-label={planKey === "appropriation" ? "Appropriation" : "Expenditure plan"}>
                      {f.thousands[planKey] == null ? (
                        <span className="muted">not printed</span>
                      ) : (
                        dollars(fromThousands(f.thousands[planKey]))
                      )}
                    </td>
                  )}
                  <td className="r" data-label="Actual">
                    {f.thousands.actual == null ? (
                      <span className="muted">not printed</span>
                    ) : (
                      dollars(fromThousands(f.thousands.actual))
                    )}
                  </td>
                  <td className="small" data-label="Printed in">
                    {cite(f.from.actual ?? f.from[planKey ?? ""])}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </ScrollBox>
      )}
      {open && a.funds[0]?.agency_key && (
        <p className="money-agency-foot small">
          <Link to={agencyHref(a.funds[0].agency_key)}>{reportName(a.agency)} across the years</Link>
        </p>
      )}
    </details>
  );
}

/** One fiscal year of an agency's appropriated funds in the budget office's own books: what the Governor
 * recommended (that year's Executive Budget) and the appropriation as the next year's book prints it. */
export type AskYear = {
  fy: number;
  recommended: number | null;
  recommendedFrom?: Source;
  appropriated: number | null;
  appropriatedFrom?: Source;
};

/** The agency's total rows by year, the figures of each kind merged across the books that print them; years with
 * neither figure are left out, the newest first. */
export function askYears(rows: ExecRow[]): AskYear[] {
  const by = new Map<number, AskYear>();
  for (const r of rows) {
    if (!/^BY APPROPRIATED FUND/i.test(r.table) || !/^agency total/i.test(r.name)) continue;
    const y = by.get(r.fiscal_year) ?? { fy: r.fiscal_year, recommended: null, appropriated: null };
    if (y.recommended == null && r.thousands.recommendation != null) {
      y.recommended = fromThousands(r.thousands.recommendation);
      y.recommendedFrom = r.from.recommendation;
    }
    if (y.appropriated == null && r.thousands.appropriation != null) {
      y.appropriated = fromThousands(r.thousands.appropriation);
      y.appropriatedFrom = r.from.appropriation;
    }
    by.set(r.fiscal_year, y);
  }
  return [...by.values()]
    .filter((y) => y.recommended != null || y.appropriated != null)
    .toSorted((a, b) => b.fy - a.fy);
}

/** The difference in words: "$1.6M more than recommended", "the same as recommended". */
export function askDifference(y: AskYear) {
  if (y.recommended == null || y.appropriated == null) return null;
  const d = y.appropriated - y.recommended;
  if (Math.abs(d) < 500) return "the same as recommended";
  return `${bigDollars(Math.abs(d))} ${d > 0 ? "more" : "less"} than recommended`;
}

/** The finding, from the newest year with both figures, and the newest recommendation not yet appropriated. */
export function askWords(years: AskYear[]) {
  const both = years.filter((y) => y.recommended != null && y.appropriated != null);
  const pending = years.find((y) => y.recommended != null && y.appropriated == null && y.fy > (both[0]?.fy ?? 0));
  const parts: string[] = [];
  if (both[0]) {
    const y = both[0];
    // rounded alike, the two would read as the same figure beside a difference
    const close = bigDollars(y.recommended!) === bigDollars(y.appropriated!);
    const rec = close ? dollars(y.recommended!) : bigDollars(y.recommended!);
    const app = close ? dollars(y.appropriated!) : bigDollars(y.appropriated!);
    parts.push(
      `For ${fiscalYearWords(y.fy)}, the Governor recommended ${rec} from the agency's appropriated funds; the appropriation was ${app}, ${askDifference(y)}.`,
    );
    const more = both.filter((x) => x.appropriated! - x.recommended! >= 500).length;
    const less = both.filter((x) => x.recommended! - x.appropriated! >= 500).length;
    if (both.length > 1)
      parts.push(
        `Across the ${both.length} years with both figures, the appropriation came in above the recommendation in ${more} and below it in ${less}.`,
      );
  }
  if (pending)
    parts.push(
      `For ${fiscalYearWords(pending.fy)}, the Governor has recommended ${bigDollars(pending.recommended!)}; no appropriation for it is in a book held yet.`,
    );
  return parts.join(" ");
}

/** What the Governor asked for and what was appropriated, year by year, both in the budget office's books. */
export function GovernorAsk({ agencyKey, name }: { agencyKey: string; name: string }) {
  const res = useTool("get_executive_budget", {
    agency_key: agencyKey,
    table: "BY APPROPRIATED FUND",
    name: "Agency Total",
    limit: 400,
  });
  if (res.isPending) return <Skeleton label="Reading the Governor's recommendations…" shape="table" rows={6} />;
  if (res.error) return <Failed what="the Governor's recommendations" error={res.error} retry={() => res.refetch()} />;
  const years = askYears((res.data?.result ?? []) as ExecRow[]);
  if (!years.some((y) => y.recommended != null)) return null;
  return (
    <section className="card" id="recommended">
      <h2>What the Governor recommended</h2>
      <p>
        {askWords(years)} A year opens <Link to="/appropriations/governor">every agency's recommendation</Link> for it.
      </p>
      <p className="small muted">
        Both figures are the budget office's, for the agency's appropriated funds: the recommendation from that year's
        Executive Budget, the appropriation as the next year's book prints it. They are not the Annual Financial
        Report's appropriated figure above, which counts the report's lines.
      </p>
      <ScrollBox label={`${name}: recommended and appropriated`}>
        <table className="money stack-table">
          <thead>
            <tr>
              <th>Fiscal year</th>
              <th className="r">Governor recommended</th>
              <th className="r">Appropriated</th>
              <th>Difference</th>
            </tr>
          </thead>
          <tbody>
            {years.map((y) => (
              <tr key={y.fy}>
                <td className="stack-head nowrap">
                  {/* the year opens every agency's recommendation, this one among them */}
                  {y.recommended != null ? (
                    <Link
                      to={`/appropriations/governor?fy=${y.fy}`}
                      aria-label={`Fiscal ${y.fy}: every agency's recommendation`}
                    >
                      {y.fy}
                    </Link>
                  ) : (
                    y.fy
                  )}
                </td>
                <td className="r" data-label="Governor recommended">
                  {y.recommended != null ? (
                    <>
                      {dollars(y.recommended)}
                      <span className="agency-cite small">{cite(y.recommendedFrom)}</span>
                    </>
                  ) : (
                    <span className="muted">not in a book held</span>
                  )}
                </td>
                <td className="r" data-label="Appropriated">
                  {y.appropriated != null ? (
                    <>
                      {dollars(y.appropriated)}
                      <span className="agency-cite small">{cite(y.appropriatedFrom)}</span>
                    </>
                  ) : (
                    <span className="muted">not in a book held</span>
                  )}
                </td>
                <td data-label="Difference">{askDifference(y) ?? <span className="muted">no comparison</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollBox>
      {/* the budget-basis note speaks of actual spending; the paragraph above says what these two figures are */}
      <Caveats caveats={res.data?.caveats?.filter((c: any) => c.code !== "budgetary_basis")} inline />
    </section>
  );
}
