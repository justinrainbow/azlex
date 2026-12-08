// Money: the State's Annual Financial Report (GAO, ADR 0013), one line per appropriation with what was appropriated,
// spent, lapsed and carried forward, tied to the act section that printed its amount where the index found one.
import { WebLink } from "./WebLink.tsx";

import { useState } from "react";
import { Link } from "react-router";
import { useTool } from "../api.ts";
import { actHref } from "./Text.tsx";
import { Caveats } from "./Envelope.tsx";
import { Failed, FailedInline } from "./Failed.tsx";
import { Info } from "./Info.tsx";
import { ScrollBox } from "./ScrollCard.tsx";
import { billLabel } from "./Votes.tsx";

export type Figures = {
  carry_in: number | null;
  general: number | null;
  capital: number | null;
  supplemental: number | null;
  net: number | null;
  expended: number | null;
  lapsed: number | null;
  carry_out: number | null;
};

export type ActLink = {
  column_name: string;
  unit: string | null;
  amount: number | null;
  basis: string | null;
  confidence: string | null;
  act_id: number;
  year: number;
  session_slug: string;
  chapter: string;
  bill: string | null;
};

export type Line = {
  fiscal_year: number;
  statement: string;
  function: string | null;
  agency: string;
  /** the agency's identity across the years: its code, or its folded name (b2d95c7) */
  agency_key?: string | null;
  /** the heading under the agency in an older report (FY2002-2008): "ACUTE CARE", "CHILDREN, YOUTH AND FAMILIES" */
  division?: string | null;
  /** the fund as the report numbers it, with the name of the fund's subtotal where its lines share one ("2152
   * INFORMATION TECHNOLOGY FUND", or "2088" alone); reports since fiscal 2009 print it, fiscal 2012's and earlier
   * ones do not */
  fund?: string | null;
  agency_code: string | null;
  code: string | null;
  name: string;
  /** the budget year the line was appropriated for: an earlier one is still being spent in this report's year */
  bfy?: number | null;
  figures: Figures;
  checked: boolean;
  checks?: string | null;
  page: number | null;
  source_url: string | null;
  acts: ActLink[];
};

// words the report prints in capitals that stay so; every other word is set in title case
const ACRONYMS = new Set([
  "AHCCCS",
  "ALTCS",
  "ADOT",
  "ADEQ",
  "ADHS",
  "DES",
  "DPS",
  "DCS",
  "DEQ",
  "ASRS",
  "JLBC",
  "GITA",
  "ASU",
  "NAU",
  "UA",
  "AZ",
  "IT",
  "II",
  "III",
  "IV",
  "TANF",
  "SNAP",
  "WIC",
  "CPS",
  "COVID",
  "COVID-19",
  "K-12",
  "HIV",
  "AIDS",
  "GIS",
  "DUI",
  "EMS",
  "FEMA",
  "HUD",
  "US",
  "U.S.",
  "SFB",
  "ACA",
  "CHIP",
  "LTC",
  "DD",
  "SMI",
  "ADE",
  "AFIS",
  "HURF",
  "ARPA",
  "ARRA",
  "CARES",
  "EPD",
  "HCBS",
  "IHS",
  "LEA",
  "ADC",
  "CTE",
  "JTED",
  "STEM",
  "ESA",
  "ELL",
  "GF",
  "FY",
  "SFY",
  "IGA",
  "ADA",
  "XIX",
  "XXI",
  "ADOA",
  "DOA",
  "DHS",
  "DDD",
]);
// names spelled their own way
const SPELLED: Record<string, string> = { KIDSCARE: "KidsCare" };
const SMALL = new Set(["of", "and", "the", "for", "to", "in", "on", "by", "a", "an", "or", "at", "with", "from"]);

/** "ARIZONA HEALTH CARE COST CONTAINMENT SYSTEM" → "Arizona Health Care Cost Containment System"; an acronym the
 * report prints (AHCCCS, JLBC) keeps its capitals, and a name already in mixed case is left as printed. */
export function reportName(s: string) {
  if (/[a-z]/.test(s)) return s.trim();
  const parts = s.trim().split(/(\s+|\/|-(?=[A-Z]))/);
  return parts
    .map((w, i) => {
      if (!/[A-Z]/.test(w)) return w;
      const bare = w.replace(/[(),:;.']+$/g, "").replace(/^[(]/, "");
      // an acronym the report prints, or a word with no vowel (BHS, DPS), keeps its capitals
      if (SPELLED[bare]) return w.replace(bare, SPELLED[bare]);
      if (ACRONYMS.has(bare) || ACRONYMS.has(w) || (bare.length > 1 && !/[AEIOUY]/.test(bare))) return w;
      const lower = w.toLowerCase();
      // "U OF A": a lone "A" after "of" is a name, not the article
      if (lower === "a" && /\bOF\s*$/i.test(parts.slice(0, i).join(""))) return w;
      if (i > 0 && SMALL.has(lower)) return lower;
      return lower.replace(/(^|[(\-'])(\p{L})/gu, (_, pre: string, ch: string) => pre + ch.toUpperCase());
    })
    .join("");
}

/** An agency's name for a reader; a line whose page prints no agency heading is said so. */
export const agencyName = (a: string | null | undefined) =>
  a?.trim() ? reportName(a) : "No agency heading on the report's page";

/** The report's fund in words: "2152 INFORMATION TECHNOLOGY FUND" → "Information Technology Fund (fund 2152)"; a
 * number the report gives no name for is "fund 2088". */
export function fundWords(fund: string | null | undefined) {
  const m = fund?.trim().match(/^(\d+)\s*(.*)$/);
  if (!m) return fund?.trim() ? reportName(fund) : null;
  return m[2] ? `${reportName(m[2])} (fund ${m[1]})` : `fund ${m[1]}`;
}

/** A line's place inside its agency: the report's statement, an older report's division, and the fund where the
 * report numbers it ("Other Funds: Information Technology Fund (fund 2152)"). `withFund` false leaves the fund
 * out, for matching a year that has funds against one that does not. */
export const lineGroup = (l: Pick<Line, "statement" | "division" | "fund">, withFund = true) =>
  [reportName(l.statement), l.division ? reportName(l.division) : null, withFund ? fundWords(l.fund) : null]
    .filter(Boolean)
    .join(": ");

/** "fiscal 2023 (July 2022 to June 2023)": the state's year, which ends on June 30. */
export const fiscalYearWords = (fy: number) => `fiscal ${fy} (July ${fy - 1} to June ${fy})`;

const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
/** "$1,000,000"; a figure the report does not print is said so. */
export const dollars = (n: number | null | undefined) => (n == null ? "not printed" : usd.format(n).replace(/^-/, "−"));

/** What the Legislature appropriated on a line: its general and capital outlay appropriations, before money carried in,
 * supplementals and other adjustments. */
export const appropriated = (f: Pick<Figures, "general" | "capital">) => (f.general ?? 0) + (f.capital ?? 0);

/** The sign before the symbol: "−$112.5 million", never "$-112.5 million". */
const signed = (n: number, words: string) => `${n < 0 ? "−" : ""}$${words}`;

/** "$395.3M", "$1.2B", "$850K": a figure in a row's narrow cell. */
export function shortDollars(n: number) {
  const a = Math.abs(n);
  if (a >= 1e9) return signed(n, `${(a / 1e9).toFixed(1)}B`);
  if (a >= 1e6) return signed(n, `${(a / 1e6).toFixed(1)}M`);
  if (a >= 1e4) return signed(n, `${Math.round(a / 1e3)}K`);
  return usd.format(n);
}

/** Which of the report's funds a page shows: every appropriated fund, or the General Fund alone. */
export type Funds = "all" | "general";
/** A line of the General Fund statement, however the year's report cases it. */
export const isGeneralFund = (l: Pick<Line, "statement">) => /^general fund$/i.test(l.statement.trim());

/** The budget's own words, each said once where the figures are: the readers speak them. */
export const TERMS =
  "Appropriated is a line's general and capital outlay appropriations. Available adds money carried in from earlier years, supplementals, reductions and transfers. What was available was expended, reverted (the report's “lapsed”) or carried forward to the next year.";

/** "$4.2 billion", "$12.3 million", "$850,000": a total in a sentence. */
export function bigDollars(n: number) {
  const a = Math.abs(n);
  if (a >= 1e9) return signed(n, `${(a / 1e9).toFixed(1)} billion`);
  if (a >= 1e6) return signed(n, `${(a / 1e6).toFixed(1)} million`);
  return usd.format(n);
}

/** How a link to an act was made, for a reader: a section printing the amount and naming the agency is the evidence;
 * where two or more sections print it after the line's name, the index takes the session's budget act, an inference
 * (52e0718). */
export function linkWords(l: Pick<ActLink, "basis" | "confidence" | "unit">) {
  const where = l.unit ? `Section ${l.unit} of this act` : "This act";
  if (l.confidence === "high") return `${where} prints this amount and names the agency.`;
  return `${where} prints this amount after the line's name, but the tie is inferred: two or more sections of the session print it so, and the session's budget act was taken.`;
}

/** What a reader needs from a line's `checks` when it passes: the index notes a row printed in capitals, as a fund's
 * subtotal is, that it reads as an appropriation because the agency's total holds only with it (e1e4f156). A failing
 * line's reasons stay with the "do not add up" sentence. */
export function checksNote(checks: string | null | undefined) {
  if (!checks) return null;
  if (/^note: a row in capitals read as an appropriation\b/i.test(checks))
    return "The report prints it in capitals, as it prints a fund's subtotal; it is read as an appropriation because the agency's lines add up to its total only with it.";
  // a line whose own columns do not come to its net, kept as printed because the fund's subtotal adds up with it
  const printed =
    /^note: as printed, the fund's subtotal holding with it: expended \+ lapsed \+ carry-out ([\d,]+) is not net ([\d,]+)/i.exec(
      checks,
    );
  if (printed)
    return `As the report prints it, its spent, lapsed and carried-out amounts come to $${printed[1]}, not the $${printed[2]} available; it is kept as printed because the fund's subtotal adds up with it.`;
  return null;
}

/** The lines tied to one act, of its own session (the tool is asked for the session too; a line's links name every
 * act it has), each with the act's amount for it. */
export function actLines(lines: Line[], session: string) {
  return lines.flatMap((l) => {
    const mine = l.acts.filter((a) => a.session_slug === session);
    return mine.length ? [{ line: l, links: mine, amount: mine.reduce((s, a) => s + (a.amount ?? 0), 0) }] : [];
  });
}

type Tied = ReturnType<typeof actLines>[number];

const howMany = (k: number, one: string, many: string) => (k === 1 ? one : `${k.toLocaleString("en-US")} ${many}`);

/** The address of an agency's page across the years. */
export const agencyHref = (key: string) => `/appropriations/agency/${encodeURIComponent(key)}`;

/** The column names over a list of agencies, which each row's figures fall under (the rows are disclosure
 * summaries, not a table); a screen reader hears each figure's unit in its row instead. */
export function AgencyHeading({
  figure,
  spent,
  count = "Lines",
  change,
}: {
  figure: string;
  spent: string;
  count?: string;
  /** the heading of a change column, where the rows have one ("From fiscal 2024") */
  change?: string;
}) {
  return (
    <div className={`money-agency-head small muted${change ? " with-change" : ""}`} aria-hidden="true">
      <span />
      <span>Agency</span>
      <span>{count}</span>
      <span className="money-figure">{figure}</span>
      <span className="money-spent">{spent}</span>
      {change && <span className="money-change">{change}</span>}
    </div>
  );
}

/** "+$958.3M", "−$3.5M", "$0": a change in a row's narrow cell. */
export const signedShort = (n: number) => (n > 0 ? `+${shortDollars(n)}` : shortDollars(n));

/** The act's money, the tied and the inferred, in a sentence: both totals, so leaving the inferred out never hides how
 * much they are. */
export function inferredSentence(
  named: { lines: number; amount: number },
  inferred: { lines: number; amount: number },
  included: boolean,
) {
  const sure = `${bigDollars(named.amount)} through ${howMany(named.lines, "one line", "lines")} whose amount a section of this act prints and names the agency`;
  const more = `${bigDollars(inferred.amount)} through ${howMany(inferred.lines, "one more line", "more lines")} tied to it only by inference (two or more of the session's sections print the amount after the line's name, and this act, its budget, was taken)`;
  return included
    ? `This act: ${sure}, and ${more}. The figures below include both; each inferred line is flagged.`
    : `This act: ${sure}. Another ${more}; ${inferred.lines === 1 ? "it is" : "they are"} left out of the figures below.`;
}

/** An agency's lines with each older report's division together, in the order the divisions first appear. */
export function byDivision<T extends { line: { division?: string | null } }>(rows: T[]) {
  const order = [...new Set(rows.map((r) => r.line.division ?? ""))];
  return rows.toSorted((a, b) => order.indexOf(a.line.division ?? "") - order.indexOf(b.line.division ?? ""));
}

/** The finding in a sentence: what the act appropriated in a fiscal year, through how many lines, and what those
 * lines had available and became of it. Where the lines had less available than the act printed, it says so, so an
 * adjustment is not read as only adding. */
export function actMoneyWords(fy: number, rows: Tied[]) {
  const sum = (f: (r: Tied) => number | null) => rows.reduce((t, r) => t + (f(r) ?? 0), 0);
  const amount = sum((r) => r.amount);
  const net = sum((r) => r.line.figures.net);
  const spent = sum((r) => r.line.figures.expended);
  const reverted = sum((r) => r.line.figures.lapsed);
  const forward = sum((r) => r.line.figures.carry_out);
  const pct = net > 0 ? ` (${Math.round((100 * spent) / net)}%)` : "";
  const how =
    net < amount
      ? `${bigDollars(amount - net)} less than the act printed, reductions and transfers outweighing money carried in and supplementals`
      : "with money carried in from earlier years and supplementals";
  return `For ${fiscalYearWords(fy)}, this act appropriated ${bigDollars(amount)} through ${howMany(rows.length, "one line", "lines")} of the report. Those lines had ${bigDollars(net)} available, ${how}; ${bigDollars(spent)} of it was expended${pct}, ${bigDollars(reverted)} reverted and ${bigDollars(forward)} was carried forward.`;
}

export type BudgetAct = {
  year: number;
  chapter: string;
  bill: string | null;
  session_slug: string;
  lines: number;
  amount: number;
};

/** The acts of a session that the Annual Financial Report's lines are tied to, the largest amount first: the general
 * appropriations act, the capital outlay act, and any other act a line names. A line names an act once here however
 * many of its sections print the amount; the amount is the sections' printed total. */
export function budgetActs(lines: Line[], slug: string): BudgetAct[] {
  const by = new Map<string, BudgetAct>();
  for (const l of lines) {
    const seen = new Set<string>();
    for (const a of l.acts) {
      if (a.session_slug !== slug) continue;
      const key = `${a.year}/${a.chapter}`;
      const act = by.get(key) ?? {
        year: a.year,
        chapter: a.chapter,
        bill: a.bill ?? null,
        session_slug: slug,
        lines: 0,
        amount: 0,
      };
      if (!seen.has(key)) act.lines += 1;
      seen.add(key);
      act.amount += a.amount ?? 0;
      by.set(key, act);
    }
  }
  return [...by.values()].toSorted((a, b) => b.amount - a.amount || b.lines - a.lines);
}

/** "496 of the Annual Financial Report's lines are tied to it, $5.2 billion between them; not the act's total": the
 * sum is the tied lines' alone, and most of a budget act's lines are not tied (fiscal 2025 ties 411 of 1,659). */
export const budgetActWords = (a: BudgetAct) =>
  `${a.lines === 1 ? "1 of the Annual Financial Report's lines is" : `${a.lines.toLocaleString("en-US")} of the Annual Financial Report's lines are`} tied to it, ${bigDollars(a.amount)} ${a.lines === 1 ? "on that line" : "between them"}; not the act's total`;

/** A session's budget acts, each linked, for the session page and its list of acts: nothing where no line of the
 * report is tied to the session's acts (the reports run from fiscal 2002). */
export function SessionBudget({ slug, heading }: { slug: string; heading?: boolean }) {
  const res = useTool("get_appropriations", { session: slug, limit: 2000 }, { enabled: !!slug, paged: true });
  // a failed call is said, not shown as no budget acts
  if (res.error)
    return heading ? (
      <Failed what="the session's budget acts" error={res.error} retry={() => res.refetch()} />
    ) : (
      <FailedInline what="the session's budget acts" retry={() => res.refetch()} />
    );
  const acts = budgetActs(res.data?.result ?? [], slug);
  if (!acts.length) return null;
  const list = (
    <ul className="plain budget-acts">
      {acts.map((a) => (
        <li key={`${a.year}/${a.chapter}`}>
          <Link to={actHref(a)}>
            Laws {a.year}, ch. {a.chapter}
            {a.bill && ` (${billLabel(a.bill)})`}
          </Link>{" "}
          <span className="muted small">{budgetActWords(a)}</span>
        </li>
      ))}
    </ul>
  );
  // the report's notes (its budget basis, how lines are tied to acts, a cut) go with the sums they qualify
  const kept = (res.data?.caveats ?? []).filter((c: { code: string }) => c.code !== "not_found");
  // in the session card's row the notes stay under the list (inline), not in a rail beside the card
  if (!heading)
    return (
      <>
        {list}
        <Caveats caveats={kept} inline />
      </>
    );
  const notes = <Caveats caveats={kept} />;
  return (
    <div className="budget-acts-lead">
      <p className="small">
        The acts the Annual Financial Report's appropriation lines are tied to, the most money first; each opens to its
        lines and what became of them. A line is tied where a section of the act prints its amount and names its agency,
        so the figures are the tied lines' sums, well short of what each act appropriated.
      </p>
      {notes}
      {list}
    </div>
  );
}

/** The appropriations an act made, as the Annual Financial Report shows them spent: nothing where the index ties no
 * line to it, and a sentence where the act appropriates for a year whose report is not held. */
export function ActAppropriations({
  act,
}: {
  act: { year: number; chapter: string; session_slug: string; subject?: string | null };
}) {
  // the act's own session: a chapter number recurs in a year's special sessions
  const res = useTool(
    "get_appropriations",
    {
      session: act.session_slug,
      year: act.year,
      chapter: act.chapter,
      limit: 2000,
    },
    { paged: true },
  );
  // a tie the index inferred is in the figures, flagged, as on the year's page; the reader can leave them out
  const [withInferred, setWithInferred] = useState(true);
  if (res.isPending) return null;
  // a failed call is said, not shown as no appropriations
  if (res.error)
    return <Failed what="the appropriations tied to this act" error={res.error} retry={() => res.refetch()} />;
  const lines: Line[] = res.data?.result ?? [];
  const tied = actLines(lines, act.session_slug);
  const inferred = tied.filter((r) => r.links.some((l) => l.confidence !== "high"));
  const rows = withInferred ? tied : tied.filter((r) => !inferred.includes(r));
  const missing = (res.data?.coverage?.missing ?? []) as { fiscal_year: number; why: string }[];
  // a budget act funds the fiscal year after its session; where that year's report is not held, it is said, with or
  // without the other years' lines
  const fy = act.year + 1;
  const gap =
    /appropriat/i.test(act.subject ?? "") && !rows.some((r) => r.line.fiscal_year === fy)
      ? missing.find((m) => m.fiscal_year === fy)
      : undefined;
  const gapWords = gap && (
    <p className="muted">
      The State's Annual Financial Report for {fiscalYearWords(fy)}, where this act's appropriations for that year would
      be shown spent, is not held ({/cut at/i.test(gap.why) ? "its archived copy is cut off" : "it was never archived"}
      ).
    </p>
  );
  const named = tied.filter((r) => !inferred.includes(r));
  const inferredWords = inferred.length > 0 && (
    <p>
      {inferredSentence(
        { lines: named.length, amount: named.reduce((t, r) => t + r.amount, 0) },
        { lines: inferred.length, amount: inferred.reduce((t, r) => t + r.amount, 0) },
        withInferred,
      )}{" "}
      <button type="button" className="link" onClick={() => setWithInferred(!withInferred)}>
        {withInferred
          ? `Leave out the ${howMany(inferred.length, "inferred line", "inferred lines")}`
          : `Include the ${howMany(inferred.length, "inferred line", "inferred lines")}`}
      </button>
    </p>
  );
  if (!rows.length && !inferred.length) {
    if (!gapWords) return null;
    return (
      <section className="card" id="money">
        <h2>Appropriations and spending</h2>
        {gapWords}
      </section>
    );
  }
  const years = [...new Set(rows.map((r) => r.line.fiscal_year))].toSorted((a, b) => a - b);
  return (
    <section className="card" id="money">
      <h2>
        Appropriations and spending{" "}
        <span className="muted">
          ({howMany(rows.length, "one line", "lines")}
          {withInferred && inferred.length > 0 ? `, ${inferred.length.toLocaleString("en-US")} inferred` : ""})
        </span>
      </h2>
      {/* the missing years are said for this act in its own sentence (gapWords), not as a list for every act */}
      <Caveats
        caveats={(res.data?.caveats ?? []).filter(
          (c: { code: string }) => !["not_found", "missing_years"].includes(c.code),
        )}
      />
      {inferredWords}
      {gapWords}
      {years.map((y) => (
        <MoneyYear key={y} fy={y} rows={rows.filter((r) => r.line.fiscal_year === y)} />
      ))}
    </section>
  );
}

const FIRST = 10;

/** One fiscal year of an act's money: the finding, then each agency (the largest first, ten until asked), closed to
 * its totals and opening to its lines. */
function MoneyYear({ fy, rows }: { fy: number; rows: Tied[] }) {
  const [all, setAll] = useState(false);
  const agencies = [...new Set(rows.map((r) => r.line.agency))]
    .map((agency) => {
      const mine = rows.filter((r) => r.line.agency === agency);
      const sum = (f: (r: Tied) => number | null) => mine.reduce((s, r) => s + (f(r) ?? 0), 0);
      return {
        agency,
        rows: mine,
        amount: sum((r) => r.amount),
        net: sum((r) => r.line.figures.net),
        spent: sum((r) => r.line.figures.expended),
      };
    })
    .toSorted((a, b) => b.amount - a.amount);
  const shown = all ? agencies : agencies.slice(0, FIRST);
  const source = rows.find((r) => r.line.source_url)?.line;
  return (
    <div className="money-year">
      <p>{actMoneyWords(fy, rows)}</p>
      <p className="small muted">
        By agency, the largest first; open one for its lines. “This act” is the amount the act's section prints; the
        other figures are the whole line's. {TERMS}
        {source?.source_url && (
          <>
            {" "}
            <WebLink href={source.source_url}>The report for fiscal {fy}</WebLink>.
          </>
        )}{" "}
        <Link to={`/appropriations?fy=${fy}`}>Every line of fiscal {fy}</Link>, this act's and the rest.
      </p>
      <AgencyHeading figure="This act" spent="Its lines expended" />
      <div className="money-agencies">
        {shown.map((a) => (
          <details key={a.agency} className="money-agency">
            <summary>
              <span className="money-agency-name">{agencyName(a.agency)}</span>
              <span className="muted small">
                {a.rows.length === 1 ? "1 line" : `${a.rows.length.toLocaleString("en-US")} lines`}
              </span>
              <span className="money-figure">
                {dollars(a.amount)}
                <span className="money-unit"> in this act</span>
              </span>
              <span className="muted small money-spent">
                {shortDollars(a.spent)}
                <span className="money-unit"> expended of {shortDollars(a.net)} its lines had available</span>
              </span>
            </summary>
            <ScrollBox label={`${agencyName(a.agency)}: its lines`}>
              <table className="money stack-table">
                <thead>
                  <tr>
                    <th>Line</th>
                    <th className="r">This act</th>
                    <th className="r">Available</th>
                    <th className="r">Expended</th>
                    <th className="r">Reverted</th>
                    <th className="r">Carried forward</th>
                  </tr>
                </thead>
                <tbody>
                  {[...new Set(a.rows.map((r) => lineGroup(r.line)))].flatMap((g) => {
                    // a fund's (and an older report's division's) lines, the act's largest first, under its subtotal
                    const these = a.rows.filter((r) => lineGroup(r.line) === g).toSorted((x, y) => y.amount - x.amount);
                    const sum = (f: (r: Tied) => number | null) => these.reduce((t, r) => t + (f(r) ?? 0), 0);
                    return [
                      g && (
                        <tr key={`g-${g}`} className="money-division">
                          <th scope="colgroup">{g}</th>
                          <td className="r" data-label="This act">
                            {dollars(sum((r) => r.amount))}
                          </td>
                          <td className="r" data-label="Available">
                            {dollars(sum((r) => r.line.figures.net))}
                          </td>
                          <td className="r" data-label="Expended">
                            {dollars(sum((r) => r.line.figures.expended))}
                          </td>
                          <td className="r" data-label="Reverted">
                            {dollars(sum((r) => r.line.figures.lapsed))}
                          </td>
                          <td className="r" data-label="Carried forward">
                            {dollars(sum((r) => r.line.figures.carry_out))}
                          </td>
                        </tr>
                      ),
                      ...these.map((r, i) => {
                        const inferred = r.links.some((l) => l.confidence !== "high");
                        const f = r.line.figures;
                        return (
                          <tr key={`${g}-${i}`}>
                            <td className="stack-head">
                              {reportName(r.line.name)}
                              {inferred && <span className="flag">inferred</span>}
                              <Info
                                label={`How ${reportName(r.line.name)} is tied to this act`}
                                text={
                                  <>
                                    {r.links.map((l) => linkWords(l)).join(" ")}
                                    {r.line.page != null && ` The report prints it on page ${r.line.page}.`}
                                    {!r.line.checked &&
                                      " Its figures do not add up as the report's own totals require."}
                                    {r.line.checked && checksNote(r.line.checks) && ` ${checksNote(r.line.checks)}`}
                                  </>
                                }
                              />
                              {r.amount > 0 && (r.line.figures.net ?? 0) === 0 && (
                                <span className="money-made small muted">
                                  The report shows nothing available on this line.
                                </span>
                              )}
                            </td>
                            <td className="r" data-label="This act">
                              {dollars(r.amount)}
                            </td>
                            <td className="r" data-label="Available">
                              {dollars(f.net)}
                            </td>
                            <td className="r" data-label="Expended">
                              {dollars(f.expended)}
                            </td>
                            <td className="r" data-label="Reverted">
                              {dollars(f.lapsed)}
                            </td>
                            <td className="r" data-label="Carried forward">
                              {dollars(f.carry_out)}
                            </td>
                          </tr>
                        );
                      }),
                    ];
                  })}
                </tbody>
              </table>
            </ScrollBox>
            {a.rows[0]?.line.agency_key && (
              <p className="money-agency-foot small">
                <Link to={agencyHref(a.rows[0].line.agency_key)}>{agencyName(a.agency)} across the years</Link>
              </p>
            )}
          </details>
        ))}
      </div>
      {agencies.length > FIRST && (
        <button type="button" className="link" onClick={() => setAll(!all)} aria-expanded={all}>
          {all ? `Show the ${FIRST} largest only` : `Show all ${agencies.length.toLocaleString("en-US")} agencies`}
        </button>
      )}
    </div>
  );
}
