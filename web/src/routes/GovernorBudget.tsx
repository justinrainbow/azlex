// The Governor's Executive Budget, agency by agency (get_executive_budget): each agency's recommended total for its
// appropriated funds in a fiscal year, beside the year before's appropriation as the same book prints it, and the
// year's own appropriation once the next book is held. All the budget office's figures, never the AFR's.
import { WebLink } from "../components/WebLink.tsx";

import { Link } from "react-router";
import { useTool } from "../api.ts";
import {
  agencyHref,
  agencyName,
  bigDollars,
  dollars,
  fiscalYearWords,
  type Funds,
} from "../components/Appropriations.tsx";
import { truncatedOf } from "../components/Envelope.tsx";
import { Entry, type Vital } from "../components/Entry.tsx";
import { fromThousands, ReorgNotes, reorgsOf, type ExecRow, type Reorg } from "../components/ExecBudget.tsx";
import { Failed } from "../components/Failed.tsx";
import { ScrollCard } from "../components/ScrollCard.tsx";
import { Skeleton } from "../components/Skeleton.tsx";
import { Segmented } from "../components/Segmented.tsx";
import { useParamGroup } from "../urlState.ts";

type Source = NonNullable<ExecRow["from"][string]>;

/** One agency in one fiscal year's Executive Budget. */
export type Ask = {
  key: string;
  agency: string;
  /** null for an agency the next book appropriates that this one recommends nothing for */
  recommended: number | null;
  recommendedFrom?: Source;
  /** the year before's appropriation, as the same book prints it; null where it prints none */
  prior: number | null;
  /** the year's appropriation as the next book prints it; undefined where that book is not held */
  appropriated?: number | null;
  appropriatedFrom?: Source;
  /** the agency's splits, mergers and renamings in these years, from the rows compared */
  reorgs?: Reorg[];
};

/** Which of an agency's rows: its total for all its appropriated funds, or its General Fund alone. */
export type { Funds };
const ROW_NAME: Record<Funds, string> = { all: "Agency Total", general: "General Fund" };
const rowsOf = (funds: Funds) => ({ table: "BY APPROPRIATED FUND", name: ROW_NAME[funds] });

/** The fiscal years whose book prints a recommendation by agency, newest first. */
export const askFiscalYears = (rows: ExecRow[]) =>
  [...new Set(rows.filter((r) => r.thousands.recommendation != null).map((r) => r.fiscal_year))].toSorted(
    (a, b) => b - a,
  );

const isRow = (r: ExecRow, funds: Funds) =>
  /^BY APPROPRIATED FUND/i.test(r.table) &&
  (funds === "all" ? /^agency total/i.test(r.name) : /^general fund$/i.test(r.name.trim()));
const keyOf = (r: ExecRow) => r.agency_key ?? `name:${r.agency.toUpperCase()}`;
const agencies = (k: number) =>
  k === 0 ? "no agency" : k === 1 ? "one agency" : `${k.toLocaleString("en-US")} agencies`;

/** The year's agencies: its recommendations (book `fy`), the year before's appropriations as book `fy` prints
 * them, and, when book `fy + 1` is held, the year's own appropriations as it prints them. */
export function asks(
  fy: number,
  recs: ExecRow[],
  approps: ExecRow[],
  nextBookHeld: boolean,
  funds: Funds = "all",
): Ask[] {
  const prior = new Map<string, number>();
  const later = new Map<string, { agency: string; dollars: number; from?: Source }>();
  const used = new Map<string, ExecRow[]>();
  const use = (r: ExecRow) => used.set(keyOf(r), [...(used.get(keyOf(r)) ?? []), r]);
  for (const r of approps) {
    if (!isRow(r, funds) || r.thousands.appropriation == null) continue;
    const book = r.from.appropriation?.book;
    if ((r.fiscal_year === fy - 1 && book === fy) || (r.fiscal_year === fy && book === fy + 1)) use(r);
    if (r.fiscal_year === fy - 1 && book === fy) prior.set(keyOf(r), fromThousands(r.thousands.appropriation)!);
    if (r.fiscal_year === fy && book === fy + 1)
      later.set(keyOf(r), {
        agency: r.agency,
        dollars: fromThousands(r.thousands.appropriation)!,
        from: r.from.appropriation,
      });
  }
  const seen = new Set<string>();
  const out: Ask[] = [];
  for (const r of recs) {
    if (!isRow(r, funds) || r.fiscal_year !== fy || r.thousands.recommendation == null) continue;
    const key = keyOf(r);
    if (seen.has(key)) continue;
    seen.add(key);
    use(r);
    out.push({
      key,
      agency: agencyName(r.agency),
      recommended: fromThousands(r.thousands.recommendation)!,
      recommendedFrom: r.from.recommendation,
      prior: prior.get(key) ?? null,
      appropriated: nextBookHeld ? (later.get(key)?.dollars ?? null) : undefined,
      appropriatedFrom: later.get(key)?.from,
    });
  }
  // an agency the year's appropriation names that the recommendation does not, kept with a reason, not dropped
  if (nextBookHeld)
    for (const [key, l] of later)
      if (!seen.has(key))
        out.push({
          key,
          agency: agencyName(l.agency),
          recommended: null,
          prior: prior.get(key) ?? null,
          appropriated: l.dollars,
          appropriatedFrom: l.from,
        });
  for (const a of out) {
    const g = reorgsOf(used.get(a.key) ?? []);
    if (g.length) a.reorgs = g;
  }
  return out;
}

/** The change from the year before, in short words: "+$144.7M (8.8%)", "−$1.6M (0.1%)", "no change". */
export function changeWords(a: Ask) {
  if (a.prior == null || a.recommended == null) return null;
  const d = a.recommended - a.prior;
  if (Math.abs(d) < 500) return "no change";
  // a percent of nothing is no figure
  if (a.prior === 0) return `+${dollars(d)} (from none)`;
  const pct = Math.abs((d / a.prior) * 100);
  return `${d > 0 ? "+" : "−"}${dollars(Math.abs(d))} (${pct < 0.1 ? "under 0.1" : pct.toFixed(1)}%)`;
}

/** The year's appropriation against its recommendation, in short words: "$1.2M above the recommendation". */
export function againstWords(a: Ask) {
  if (a.appropriated == null || a.recommended == null) return null;
  const d = a.appropriated - a.recommended;
  if (Math.abs(d) < 500) return "as recommended";
  return `${dollars(Math.abs(d))} ${d > 0 ? "above" : "below"} the recommendation`;
}

/** The year's appropriations against the recommendations, in counts only: the later book's figure can carry
 * supplementals and agencies split or merged since, so no one agency's difference is headlined. */
export function againstYearWords(fy: number, list: Ask[]) {
  const both = list.filter((a) => a.appropriated != null && a.recommended != null);
  if (!both.length) return null;
  const d = (a: Ask) => a.appropriated! - a.recommended!;
  const above = both.filter((a) => d(a) >= 500).length;
  const below = both.filter((a) => d(a) <= -500).length;
  const same = both.length - above - below;
  return `Fiscal ${fy}'s appropriation, as the fiscal ${fy + 1} book prints it, was above the recommendation for ${agencies(above)}, below it for ${below.toLocaleString("en-US")}${same ? ` and the same for ${same.toLocaleString("en-US")}` : ""}. The later figure can include supplemental appropriations, and an agency split, merged or renamed between the two books is printed differently, so a difference is not only the Legislature's choice.`;
}

const change = (a: Ask) => (a.prior == null || a.recommended == null ? null : a.recommended - a.prior);

/** The year in sentences: how many agencies the Governor asked more or less for, and the largest of each. */
export function askYearWords(fy: number, list: Ask[], funds: Funds = "all") {
  return askYearParts(fy, list, funds).join(" ");
}

/** The same sentences one by one: the first, the counts, is the page's finding; the rest follow the filters. */
export function askYearParts(fy: number, list: Ask[], funds: Funds = "all") {
  const asked = list.filter((a) => a.recommended != null);
  const compared = asked.filter((a) => a.prior != null);
  const up = compared.filter((a) => change(a)! >= 500).toSorted((a, b) => change(b)! - change(a)!);
  const down = compared.filter((a) => change(a)! <= -500).toSorted((a, b) => change(a)! - change(b)!);
  const same = compared.length - up.length - down.length;
  const fresh = asked.length - compared.length;
  const unasked = list.length - asked.length;
  const parts = [
    `For ${fiscalYearWords(fy)}, the Governor's Executive Budget recommended more ${funds === "general" ? "General Fund money " : ""}than fiscal ${fy - 1}'s ${funds === "general" ? "General Fund " : ""}appropriation for ${agencies(up.length)}, less for ${down.length.toLocaleString("en-US")}${same ? ` and the same for ${same.toLocaleString("en-US")}` : ""}.`,
  ];
  if (up[0]) parts.push(`The largest increase was for ${up[0].agency}: ${bigDollars(change(up[0])!)} more.`);
  if (down[0]) parts.push(`The largest cut was for ${down[0].agency}: ${bigDollars(-change(down[0])!)} less.`);
  if (fresh) parts.push(`No fiscal ${fy - 1} appropriation is read from the book for ${agencies(fresh)}.`);
  if (unasked)
    parts.push(
      `A fiscal ${fy} appropriation is read from the fiscal ${fy + 1} book for ${agencies(unasked)} with no recommendation read here.`,
    );
  const reorganised = list.filter((a) => a.reorgs?.length).length;
  if (reorganised)
    parts.push(
      `Of the agencies here, ${reorganised === 1 ? "one was" : `${reorganised.toLocaleString("en-US")} were`} split, merged or renamed in these years; each is marked under its name.`,
    );
  return parts;
}

const n = (k: number) => k.toLocaleString("en-US");

/** The opening's finding, short: how many agencies the Governor asked more and less for than the year before's
 * appropriation (the body's sentences name the largest of each). */
export function askFinding(fy: number, list: Ask[], funds: Funds = "all") {
  const compared = list.filter((a) => a.recommended != null && a.prior != null);
  const up = compared.filter((a) => change(a)! >= 500).length;
  const down = compared.filter((a) => change(a)! <= -500).length;
  const same = compared.length - up - down;
  const what =
    funds === "general" ? `fiscal ${fy - 1}'s General Fund appropriation` : `fiscal ${fy - 1}'s appropriation`;
  return `The Governor asked more than ${what} for ${agencies(up)}, less for ${down.toLocaleString("en-US")}${same ? ` and the same for ${same.toLocaleString("en-US")}` : ""}.`;
}

/** The opening's figures: the agencies, how many the Governor asked more and less for, and, once the next book is
 * held, how many were appropriated above and below the recommendation (counts only, as againstYearWords). */
export function askVitals(fy: number, list: Ask[], nextHeld: boolean): Vital[] {
  const asked = list.filter((a) => a.recommended != null);
  const compared = asked.filter((a) => a.prior != null);
  const out: Vital[] = [
    { label: "Agencies", value: n(list.length), note: `${n(asked.length)} with a recommendation` },
    {
      label: "Asked more",
      value: n(compared.filter((a) => change(a)! >= 500).length),
      note: `than fiscal ${fy - 1}`,
    },
    {
      label: "Asked less",
      value: n(compared.filter((a) => change(a)! <= -500).length),
      note: `than fiscal ${fy - 1}`,
    },
  ];
  if (nextHeld) {
    const both = list.filter((a) => a.appropriated != null && a.recommended != null);
    const d = (a: Ask) => a.appropriated! - a.recommended!;
    out.push(
      {
        label: "Appropriated more",
        value: n(both.filter((a) => d(a) >= 500).length),
        note: `than asked, in the fiscal ${fy + 1} book`,
      },
      { label: "Appropriated less", value: n(both.filter((a) => d(a) <= -500).length), note: "than asked" },
    );
  }
  return out;
}

const SORTS = {
  up: "Largest increase first",
  down: "Largest cut first",
  size: "Largest recommendation first",
  name: "By name",
  above: "Most above the recommendation",
  below: "Most below the recommendation",
} as const;
/** The orders that need the year's appropriation, offered only once the next book is held. */
const AGAINST: Sort[] = ["above", "below"];
type Sort = keyof typeof SORTS;

export function sortAsks(list: Ask[], sort: Sort) {
  // an agency with nothing to compare goes last in a sort by change
  const c = (a: Ask) => change(a) ?? (sort === "down" ? Infinity : -Infinity);
  if (sort === "up") return list.toSorted((a, b) => c(b) - c(a));
  if (sort === "down") return list.toSorted((a, b) => c(a) - c(b));
  if (sort === "above" || sort === "below") {
    // an agency with no appropriation or no recommendation goes last
    const d = (a: Ask) =>
      a.appropriated == null || a.recommended == null
        ? -Infinity
        : (a.appropriated - a.recommended) * (sort === "above" ? 1 : -1);
    return list.toSorted((a, b) => d(b) - d(a));
  }
  if (sort === "size") return list.toSorted((a, b) => (b.recommended ?? -1) - (a.recommended ?? -1));
  return list.toSorted((a, b) => a.agency.localeCompare(b.agency));
}

const pageLink = (s: Source | undefined, words: string) =>
  s?.source_url ? (
    <WebLink href={`${s.source_url}${s.page ? `#page=${s.page}` : ""}`} className="small agency-cite">
      {words}
    </WebLink>
  ) : null;

export function GovernorBudget() {
  const [f, update] = useParamGroup({ fy: "", q: "", sort: "up", funds: "all" });
  const funds: Funds = f.funds === "general" ? "general" : "all";
  const TOTAL = rowsOf(funds);
  const recs = useTool("get_executive_budget", { ...TOTAL, kind: "recommendation", limit: 3000 }, { paged: true });
  const years = askFiscalYears((recs.data?.result ?? []) as ExecRow[]);
  const fy = Number(f.fy) || years[0] || null;
  const approps = useTool(
    "get_executive_budget",
    { ...TOTAL, kind: "appropriation", fiscal_year: fy ?? undefined, limit: 1000 },
    { enabled: fy != null, paged: true },
  );
  const prior = useTool(
    "get_executive_budget",
    { ...TOTAL, kind: "appropriation", fiscal_year: fy ? fy - 1 : undefined, limit: 1000 },
    { enabled: fy != null, paged: true },
  );
  const books = (recs.data?.coverage?.books ?? []) as number[];
  const nextHeld = fy != null && books.includes(fy + 1);
  const asked = f.sort in SORTS ? (f.sort as Sort) : "up";
  const sort: Sort = !nextHeld && AGAINST.includes(asked) ? "up" : asked;
  const ready = recs.data && approps.data && prior.data && fy != null;
  const list = ready
    ? asks(
        fy,
        recs.data.result as ExecRow[],
        [...(prior.data.result ?? []), ...(approps.data.result ?? [])] as ExecRow[],
        nextHeld,
        funds,
      )
    : [];
  const q = f.q.trim().toLowerCase();
  const shown = sortAsks(q ? list.filter((a) => a.agency.toLowerCase().includes(q)) : list, sort);
  const failed = recs.error ?? approps.error ?? prior.error;
  // a skeleton only while a call is out: an index with no book answers in words, not a skeleton that never ends
  const waiting = !recs.data || (fy != null && !(approps.data && prior.data));
  const book = list.find((a) => a.recommendedFrom)?.recommendedFrom;
  const parts = ready ? askYearParts(fy, list, funds) : [];

  return (
    <div>
      <Entry
        run={
          <p className="crumbs muted small">
            <Link to="/appropriations">Appropriations</Link> › The Governor's recommendations
          </p>
        }
        title="The Governor's recommendations"
        titleKey={fy ? `fiscal ${fy}` : undefined}
        subject="What the Governor's Executive Budget recommended for each agency's appropriated funds, beside the year before's appropriation as the same book prints it, and what was then appropriated once the next book is held."
        finding={ready ? askFinding(fy, list, funds) : null}
        vitals={ready ? askVitals(fy, list, nextHeld) : undefined}
        caveats={
          ready
            ? [
                ...(recs.data.caveats?.filter((c: any) => c.code !== "budgetary_basis") ?? []),
                // the year's and the year before's appropriations are totalled beside the recommendations: a cut is said
                ...truncatedOf(approps.data, prior.data),
              ]
            : undefined
        }
        contents={ready ? [{ href: "#agencies", label: "Each agency", count: list.length }] : undefined}
      />
      {failed && (
        <Failed
          what="the Executive Budget"
          error={failed}
          retry={() => {
            recs.refetch();
            approps.refetch();
            prior.refetch();
          }}
        />
      )}
      {!failed && waiting && <Skeleton label="Reading the Executive Budget…" shape="table" rows={12} />}
      {recs.data && !years.length && <p className="muted">No book held prints a recommendation by agency.</p>}
      {ready && (
        <>
          <div className="filters money-filters">
            <label className="small">
              Fiscal year{" "}
              <select
                value={fy}
                onChange={(e) => update({ fy: e.target.value === String(years[0]) ? "" : e.target.value })}
              >
                {years.map((y) => (
                  <option key={y} value={y}>
                    {y} (July {y - 1} to June {y})
                  </option>
                ))}
              </select>
            </label>
            <label className="small">
              Find an agency{" "}
              <input
                type="search"
                value={f.q}
                onChange={(e) => update({ q: e.target.value })}
                placeholder="Corrections, AHCCCS"
              />
            </label>
            <label className="small">
              Order{" "}
              <select value={sort} onChange={(e) => update({ sort: e.target.value })}>
                {Object.entries(SORTS)
                  .filter(([k]) => nextHeld || !AGAINST.includes(k as Sort))
                  .map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
              </select>
            </label>
            <Segmented
              legend="Funds"
              name="funds"
              value={funds}
              onChange={(v) => update({ funds: v })}
              options={[
                ["all", "All appropriated funds"],
                ["general", "General Fund"],
              ]}
            />
          </div>
          {parts.length > 1 && <p>{parts.slice(1).join(" ")}</p>}
          {nextHeld && againstYearWords(fy, list) && <p>{againstYearWords(fy, list)}</p>}
          <p className="small muted">
            All figures are the Governor's budget office's (OSPB's), from its agency books, for each agency's
            {funds === "general" ? " General Fund" : " appropriated funds"}: the recommendation and the year before's
            appropriation from{" "}
            {book?.source_url ? (
              <WebLink href={book.source_url}>the fiscal {fy} agency book</WebLink>
            ) : (
              `the fiscal ${fy} agency book`
            )}
            {nextHeld
              ? `, the year's appropriation from the fiscal ${fy + 1} book.`
              : `; the fiscal ${fy + 1} book, which prints the year's appropriation, is not held.`}{" "}
            The book prints no statewide total of these rows, so none is given here. They are not the Annual Financial
            Report's figures and are never added to them.
          </p>
          <ScrollCard label={`Fiscal ${fy}: the Governor's recommendations`} id="agencies">
            <h2>
              {funds === "general" ? "Each agency's General Fund" : "Each agency"}{" "}
              <span className="muted">
                (
                {q
                  ? `${shown.length.toLocaleString("en-US")} of ${list.length.toLocaleString("en-US")}`
                  : list.length.toLocaleString("en-US")}
                )
              </span>
            </h2>
            {shown.length ? (
              <table className="money stack-table">
                <thead>
                  <tr>
                    <th>Agency</th>
                    <th className="r">Appropriated, fiscal {fy - 1}</th>
                    <th className="r">Recommended, fiscal {fy}</th>
                    <th className="r">Change</th>
                    {nextHeld && <th className="r">Appropriated, fiscal {fy}</th>}
                  </tr>
                </thead>
                <tbody>
                  {shown.map((a) => (
                    <tr key={a.key}>
                      <td className="stack-head">
                        <Link to={agencyHref(a.key)}>{a.agency}</Link>
                        {a.reorgs && <ReorgNotes reorgs={a.reorgs} />}
                      </td>
                      <td className="r" data-label={`Appropriated, fiscal ${fy - 1}`}>
                        {a.prior != null ? dollars(a.prior) : <span className="muted">none read from the book</span>}
                      </td>
                      <td className="r" data-label={`Recommended, fiscal ${fy}`}>
                        {a.recommended == null ? (
                          <span className="muted">none read from the fiscal {fy} book</span>
                        ) : (
                          dollars(a.recommended)
                        )}
                        {pageLink(
                          a.recommendedFrom,
                          a.recommendedFrom?.page
                            ? `fiscal ${fy} book, p. ${a.recommendedFrom.page}`
                            : `fiscal ${fy} book`,
                        )}
                      </td>
                      <td className="r" data-label="Change">
                        {changeWords(a) ?? <span className="muted">nothing to compare</span>}
                      </td>
                      {nextHeld && (
                        <td className="r" data-label={`Appropriated, fiscal ${fy}`}>
                          {a.appropriated != null ? (
                            <>
                              {dollars(a.appropriated)}
                              {againstWords(a) && <span className="small muted against">{againstWords(a)}</span>}
                              {pageLink(
                                a.appropriatedFrom,
                                a.appropriatedFrom?.page
                                  ? `fiscal ${fy + 1} book, p. ${a.appropriatedFrom.page}`
                                  : `fiscal ${fy + 1} book`,
                              )}
                            </>
                          ) : (
                            <span className="muted">none read from the fiscal {fy + 1} book</span>
                          )}
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <p className="muted">
                No agency's name has “{f.q}” in it.{" "}
                <button type="button" className="link" onClick={() => update({ q: "" })}>
                  Clear the search
                </button>
              </p>
            )}
          </ScrollCard>
        </>
      )}
    </div>
  );
}
