// Every line of a fiscal year's Annual Financial Report (ADR 0013: every line shown, each with its link where it has
// one): the year's finding in a sentence, then each agency, the largest first, opening to its lines, each line with
// what it had to spend, spent, lapsed and carried forward, and the act that made it where the index found one.
import { Entry } from "../components/Entry.tsx";
import { WebLink } from "../components/WebLink.tsx";

import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { useTool } from "../api.ts";
import {
  AgencyHeading,
  agencyHref,
  appropriated,
  shortDollars,
  TERMS,
  agencyName,
  lineGroup,
  bigDollars,
  dollars,
  fiscalYearWords,
  linkWords,
  reportName,
  isGeneralFund,
  signedShort,
  type Funds,
  type Line,
} from "../components/Appropriations.tsx";
import { pctOf, pctShort } from "../components/YearChange.tsx";
import { BudgetStory } from "../components/BudgetStory.tsx";
import { Caveats, truncatedOf } from "../components/Envelope.tsx";
import { ExecYear } from "../components/ExecBudget.tsx";
import { Failed } from "../components/Failed.tsx";
import { Info } from "../components/Info.tsx";
import { ScrollBox } from "../components/ScrollCard.tsx";
import { Segmented } from "../components/Segmented.tsx";
import { Skeleton } from "../components/Skeleton.tsx";
import { actHref } from "../components/Text.tsx";
import { useParamGroup } from "../urlState.ts";

const FIRST = 20;
/** The larger available first. */
const byNet = (a: Line, b: Line) => (b.figures.net ?? 0) - (a.figures.net ?? 0);
// an opened agency's lines shown until asked for the rest
const LINES = 25;
/** The General Fund's group sorts before the other funds'. */
const gfFirst = (g: string) => (/^general fund\b/i.test(g) ? 1 : 0);

// the line's group, for the pages that import it from here
export { lineGroup };

const andList = (xs: (string | number)[]) =>
  xs.length > 1 ? `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}` : String(xs[0]);

/** The agencies whose own name a search matches (not only a line of theirs), each once, for a link to it across the
 * years; at most six. */
export function matchedAgencies(lines: Line[], q: string) {
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  const seen = new Map<string, string>();
  for (const l of lines) {
    if (!l.agency_key || seen.has(l.agency_key)) continue;
    const name = l.agency.toLowerCase();
    if (words.every((w) => name.includes(w))) seen.set(l.agency_key, l.agency);
  }
  return [...seen].slice(0, 6).map(([key, name]) => ({ key, name }));
}

/** A search that matches no line of the year, in words, with where else to look. */
export const noMatchWords = (fy: number, q: string) =>
  `No line or agency in ${fiscalYearWords(fy)} matches \u201c${q}\u201d. Try fewer words, part of a name, or another year.`;

/** "Not held: fiscal 2020, 2022 and 2024 (the archived copy is cut off) and 2025 (never archived)." */
export function notHeldWords(missing: { fiscal_year: number; why: string }[]) {
  const groups = new Map<string, number[]>();
  for (const m of missing.toSorted((a, b) => a.fiscal_year - b.fiscal_year)) {
    const why = /cut at/i.test(m.why) ? "the archived copy is cut off" : "never archived";
    groups.set(why, [...(groups.get(why) ?? []), m.fiscal_year]);
  }
  return `Not held: fiscal ${andList([...groups].map(([why, ys]) => `${andList(ys)} (${why})`))}.`;
}

/** Lines that match a reader's words: in the line's name, its agency, its division or its fund ("general fund"). */
export function matchLines(lines: Line[], q: string) {
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return lines;
  return lines.filter((l) => {
    const hay = `${l.name} ${l.agency} ${l.division ?? ""} ${l.statement}`.toLowerCase();
    return words.every((w) => hay.includes(w));
  });
}

const total = (lines: Line[], k: keyof Line["figures"]) => lines.reduce((s, l) => s + (l.figures[k] ?? 0), 0);

/** The supplementals the lines add to what was appropriated, when there are any: " and $1.9 billion in
 * supplementals", or " less $112.5 million in supplemental reductions" where the year's net them out, so a reader
 * comparing a budget total sees both parts. */
const supWords = (lines: Line[]) => {
  const s = total(lines, "supplemental");
  if (s > 0) return ` and ${bigDollars(s)} in supplementals`;
  if (s < 0) return ` less ${bigDollars(-s)} in supplemental reductions`;
  return "";
};

const count = (n: number, one: string, many: string) => `${n.toLocaleString("en-US")} ${n === 1 ? one : many}`;

/** The year's finding in one sentence, in the budget's terms: how many lines and agencies, what was appropriated and
 * what was expended, as a share of what was available. The rest of the chain is yearDetail. */
export function yearWords(fy: number, lines: Line[], q: string, funds: Funds = "all", partial = false) {
  const agencies = new Set(lines.map((l) => l.agency)).size;
  const approp = lines.reduce((t, l) => t + appropriated(l.figures), 0);
  const net = total(lines, "net");
  const spent = total(lines, "expended");
  const kind = funds === "general" ? "General Fund " : "";
  const what = `${count(lines.length, `${kind}line`, `${kind}lines`)} across ${count(agencies, "agency", "agencies")}`;
  const head = q
    ? `In ${fiscalYearWords(fy)}, ${what} match “${q}”`
    : `In ${fiscalYearWords(fy)}, the report lists ${what}`;
  const share = net > 0 ? `, ${Math.round((100 * spent) / net)}% of the ${bigDollars(net)} available` : "";
  // supplementals stay beside what was appropriated: without them a year's General Fund total reads low against a
  // published budget total, which adds them in
  // a year cut at the tool's limit is never totalled as the year
  const cut = partial
    ? " The year has more lines than the index returns at once, so these are the totals of the lines shown, not the year's."
    : "";
  return `${head}: ${bigDollars(approp)} appropriated${supWords(lines)}; ${bigDollars(spent)} expended${share}.${cut}`;
}

/** The rest of the year's chain, under the finding: what made up the money available and what became of the rest,
 * the General Fund's part where the lines run beyond it, and how many lines are tied to an act. */
export function yearDetail(lines: Line[], funds: Funds = "all") {
  const flow = `Available adds money carried in${total(lines, "supplemental") ? "" : ", supplementals"} and other adjustments to that; ${bigDollars(total(lines, "lapsed"))} reverted and ${bigDollars(total(lines, "carry_out"))} was carried forward.`;
  // the report lists an earlier year's appropriation again while money of it is still being spent
  const open = lines.filter(isEarlierYears).length;
  const openWords = open
    ? ` ${count(open, "of the lines is an earlier fiscal year's appropriation", "of the lines are earlier fiscal years' appropriations")} still being spent.`
    : "";
  const gf = funds === "all" ? lines.filter(isGeneralFund) : [];
  const gfWords =
    gf.length && gf.length < lines.length
      ? ` The General Fund's part: ${bigDollars(gf.reduce((t, l) => t + appropriated(l.figures), 0))} appropriated${supWords(gf)}, ${bigDollars(total(gf, "net"))} available, ${bigDollars(total(gf, "expended"))} expended.`
      : "";
  const tied = lines.filter((l) => l.acts.length > 0);
  const inferred = tied.filter((l) => l.acts.some((a) => a.confidence !== "high")).length;
  const tiedWords = !tied.length
    ? " None of the lines is tied to an act."
    : ` ${tied.length.toLocaleString("en-US")} of the lines ${tied.length === 1 ? "is" : "are"} tied to the act that made ${tied.length === 1 ? "it" : "them"}${inferred ? `, ${inferred.toLocaleString("en-US")} of them by inference` : ""}.`;
  return `${flow}${openWords}${gfWords}${tiedWords}`;
}

/** A line the report carries from an earlier budget year: appropriated then, spent or carried on in this year. */
export const isEarlierYears = (l: Pick<Line, "bfy" | "fiscal_year">) => l.bfy != null && l.bfy !== l.fiscal_year;

/** What was appropriated with the year's supplementals, the figure compared across years. */
const withSup = (lines: Line[]) =>
  lines.reduce((t, l) => t + appropriated(l.figures) + (l.figures.supplemental ?? 0), 0);

export type AgencyRow = {
  agency: string;
  lines: Line[];
  approp: number;
  net: number;
  spent: number;
  /** against the year before, appropriated with supplementals; null where that report has no such agency, or where
   * the change is counted on another row */
  change: number | null;
  before: number | null;
  /** the other names the report prints under this row's agency keys, whose lines this row's change counts */
  withNames: string[];
  /** the row whose change counts this one's lines, where the report prints one agency key under two names */
  countedWith: string | null;
};

/** The year's agencies as the report names them, the largest appropriated first, each with its change against the
 * year before where that report is held. An agency is matched across the years by its keys, all of them: the report
 * prints the Department of Administration under two keys, and both are its. Where it prints one key under two names
 * (fiscal 2025 lists the State Education Fund for Correctional Education beside the Department of Corrections, the
 * year before all under the department), the change is counted once, on the larger row, and the other row says so. */
export function agencyRows(shown: Line[], priorLines: Line[] | null): AgencyRow[] {
  const priorByKey = new Map<string, number>();
  for (const l of priorLines ?? []) {
    if (!l.agency_key) continue;
    priorByKey.set(
      l.agency_key,
      (priorByKey.get(l.agency_key) ?? 0) + appropriated(l.figures) + (l.figures.supplemental ?? 0),
    );
  }
  const groups = [...new Set(shown.map((l) => l.agency))]
    .map((agency) => {
      const mine = shown.filter((l) => l.agency === agency);
      return {
        agency,
        lines: mine,
        keys: [...new Set(mine.map((l) => l.agency_key).filter((k): k is string => !!k))],
        approp: mine.reduce((t, l) => t + appropriated(l.figures), 0),
        net: total(mine, "net"),
        spent: total(mine, "expended"),
      };
    })
    .toSorted((a, b) => b.approp - a.approp || b.net - a.net);
  // the largest row printed under each key counts the key's change
  const owner = new Map<string, string>();
  for (const g of groups) for (const k of g.keys) if (!owner.has(k)) owner.set(k, g.agency);
  return groups.map((g) => {
    const counted = g.keys.find((k) => owner.get(k) !== g.agency);
    if (!priorLines || !g.keys.length) {
      return { ...g, change: null, before: null, withNames: [], countedWith: null };
    }
    if (counted) return { ...g, change: null, before: null, withNames: [], countedWith: owner.get(counted)! };
    const others = groups.filter((o) => o !== g && o.keys.some((k) => g.keys.includes(k)));
    const held = g.keys.filter((k) => priorByKey.has(k));
    const before = held.length ? held.reduce((t, k) => t + priorByKey.get(k)!, 0) : null;
    const now = withSup(g.lines) + others.reduce((t, o) => t + withSup(o.lines), 0);
    return {
      ...g,
      change: before == null ? null : now - before,
      before,
      withNames: others.map((o) => o.agency),
      countedWith: null,
    };
  });
}

/** The order the agencies are listed in: the largest appropriated (the default), the largest rise or fall against
 * the year before, in dollars, or by name. */
export type Order = "approp" | "up" | "down" | "name";
export const ORDERS: readonly (readonly [Order, string])[] = [
  ["approp", "Largest appropriated"],
  ["up", "Largest increase"],
  ["down", "Largest cut"],
  ["name", "Name"],
];
type Ordered = { agency: string; approp: number; net: number; change: number | null };

/** The agencies in the order asked. Ordered by change, an agency the year before's report lacks comes last, by
 * size; the rises come before the falls when the largest increase is asked, and the other way about. */
export function orderAgencies<T extends Ordered>(agencies: T[], order: Order): T[] {
  const bySize = (a: Ordered, b: Ordered) => b.approp - a.approp || b.net - a.net;
  if (order === "name") return agencies.toSorted((a, b) => agencyName(a.agency).localeCompare(agencyName(b.agency)));
  if (order === "up" || order === "down") {
    const sign = order === "up" ? 1 : -1;
    return agencies.toSorted((a, b) => {
      if (a.change == null || b.change == null)
        return (a.change == null ? 1 : 0) - (b.change == null ? 1 : 0) || bySize(a, b);
      return sign * (b.change - a.change) || bySize(a, b);
    });
  }
  return agencies.toSorted(bySize);
}

/** The caption's first words for the order: "By agency, the largest increase from fiscal 2024 first and the cuts
 * after them; an agency not in that report comes last". */
export function orderWords(order: Order, priorFy: number | null) {
  if (order === "name") return "By agency, by name";
  if ((order === "up" || order === "down") && priorFy != null) {
    const first = order === "up" ? "the largest increase" : "the largest cut";
    const then = order === "up" ? "the cuts after them" : "the increases after them";
    return `By agency, ${first} from fiscal ${priorFy} first and ${then}; an agency not in that report comes last`;
  }
  return "By agency, the largest appropriated first";
}

/** The year against the year before, in a sentence: "Against fiscal 2024's report, that is up $1.9 billion (4.7%),
 * appropriated with supplementals." */
export function againstPriorWords(fy: number, lines: Line[], prior: Line[]) {
  const now = withSup(lines);
  const before = withSup(prior);
  const d = now - before;
  if (!prior.length) return `Fiscal ${fy - 1}'s report lists no such line.`;
  const how =
    d === 0
      ? "the same"
      : `${d > 0 ? "up" : "down"} ${bigDollars(Math.abs(d))} (${pctOf(before, now).replace(/^(up|down) /, "")})`;
  return `Against fiscal ${fy - 1}'s report, that is ${how}, appropriated with supplementals.`;
}

/** "Laws 2022, ch. 313, sec. 31": the act a line's link names. */
const actWords = (a: Line["acts"][number]) => `Laws ${a.year}, ch. ${a.chapter}${a.unit ? `, sec. ${a.unit}` : ""}`;

/** How a line is tied to its act, naming the act: "Laws 2022, ch. 313, sec. 31 prints this amount and names the
 * agency." */
export const linkNote = (a: Line["acts"][number]) => linkWords({ ...a, unit: null }).replace(/^This act/, actWords(a));

export function Appropriations() {
  // the newest year held until the reader picks one; the years come from the tool's coverage
  const [f, update] = useParamGroup({ fy: "", q: "", funds: "", order: "" });
  const funds: Funds = f.funds === "general" ? "general" : "all";
  const years = useTool("get_appropriations", { limit: 1 });
  const held: number[] = (years.data?.coverage?.fiscal_years as number[] | undefined) ?? [];
  const missing = (years.data?.coverage?.missing ?? []) as { fiscal_year: number; why: string }[];
  const newest = held.length ? Math.max(...held) : null;
  const fy = Number(f.fy) || newest;
  // a year whose report is not held is answered from the budget office's books instead (ExecYear)
  const fromOspb = fy != null && missing.some((m) => m.fiscal_year === fy);
  const res = useTool(
    "get_appropriations",
    { fiscal_year: fy ?? undefined, limit: 2000 },
    { enabled: fy != null && !fromOspb, paged: true },
  );
  // the year before's lines, for each agency's change, where that report is held too
  const priorHeld = fy != null && held.includes(fy - 1);
  const prior = useTool(
    "get_appropriations",
    { fiscal_year: fy ? fy - 1 : undefined, limit: 2000 },
    { enabled: priorHeld && !fromOspb, paged: true },
  );
  const [all, setAll] = useState(false);

  const choices = [
    ...held.map((y) => ({ y, held: true, why: "" })),
    ...missing.map((m) => ({ y: m.fiscal_year, held: false, why: m.why })),
  ].toSorted((a, b) => b.y - a.y);
  const lines: Line[] = res.data?.result ?? [];
  // the tool stopped at its limit: the sentence says the totals are the lines shown, not the year's
  const partial = (res.data?.caveats ?? []).some((c: { code: string }) => c.code === "truncated");
  // the General Fund alone when asked: the lines, the agencies, their figures and the sentence are all its
  const inFund = funds === "general" ? lines.filter(isGeneralFund) : lines;
  const shown = matchLines(inFund, f.q);
  // the year before's lines under the same fund and search, summed by agency (its key holds across the years)
  // a year before cut at the tool's limit is not compared against: its totals would be the lines read, not the year's
  const priorCut = (prior.data?.caveats ?? []).some((c: { code: string }) => c.code === "truncated");
  const priorLines: Line[] | null =
    prior.data && !priorCut
      ? matchLines(funds === "general" ? prior.data.result.filter(isGeneralFund) : (prior.data.result ?? []), f.q)
      : null;
  const agencies = agencyRows(shown, priorLines);
  // an order by change needs the year before's report; without it the address's order falls back to size
  const asked = ORDERS.find(([o]) => o === f.order)?.[0] ?? "approp";
  const order: Order = (asked === "up" || asked === "down") && !priorLines ? "approp" : asked;
  const ordered = orderAgencies(agencies, order);
  const listed = all || f.q ? ordered : ordered.slice(0, FIRST);
  const source = lines.find((l) => l.source_url);

  return (
    <div>
      <Entry
        title="Appropriations"
        titleKey={fy ? `fiscal ${fy}` : undefined}
        subject="What the Legislature appropriated each fiscal year and what the agencies spent, from the State's Annual Financial Report."
        side={
          <p className="small">
            Choose a year; an agency opens to its lines and the acts that made them, and has its own page across the
            years, with what changed from one year to the next. The Governor's budget office's books give{" "}
            <Link to="/appropriations/governor">the Governor's recommendations, agency by agency</Link>.
          </p>
        }
      />
      {years.error && <Failed what="the fiscal years held" error={years.error} retry={() => years.refetch()} />}
      {years.data && !held.length && (
        <section className="card">
          <p className="muted">This index holds no appropriations yet.</p>
          <Caveats caveats={years.data.caveats} />
        </section>
      )}
      {held.length > 0 && (
        <div className="filters money-filters">
          <label className="small">
            Fiscal year{" "}
            <select
              value={fy ?? ""}
              onChange={(e) => update({ fy: e.target.value === String(newest) ? "" : e.target.value })}
            >
              {choices.map((c) => (
                <option key={c.y} value={c.y}>
                  {c.held ? `${c.y} (July ${c.y - 1} to June ${c.y})` : `${c.y}: the budget office's figures`}
                </option>
              ))}
            </select>
          </label>
          {!fromOspb && (
            <>
              <label className="small">
                Find a line or agency{" "}
                <input
                  type="search"
                  value={f.q}
                  onChange={(e) => update({ q: e.target.value })}
                  placeholder="Corrections, ARPA, school aid"
                />
              </label>
              <Segmented
                legend="Funds"
                name="funds"
                value={funds}
                onChange={(v) => update({ funds: v === "all" ? "" : v })}
                options={[
                  ["all", "All appropriated funds"],
                  ["general", "General Fund"],
                ]}
              />
              <label className="small">
                Order{" "}
                <select
                  value={order}
                  onChange={(e) => update({ order: e.target.value === "approp" ? "" : e.target.value })}
                >
                  {ORDERS.filter(([o]) => priorHeld || (o !== "up" && o !== "down")).map(([o, label]) => (
                    <option key={o} value={o}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
            </>
          )}
        </div>
      )}
      {missing.length > 0 && (
        <p className="small muted">
          {notHeldWords(missing)} For those years the Governor's budget office's figures stand in, labelled as theirs.
        </p>
      )}
      {fromOspb && fy != null && <ExecYear fy={fy} />}
      {!fromOspb && res.isPending && fy != null && <Skeleton label={`Reading fiscal ${fy}…`} shape="table" rows={10} />}
      {!fromOspb && res.error && <Failed what={`fiscal ${fy}`} error={res.error} retry={() => res.refetch()} />}
      {!fromOspb && res.data && fy != null && (
        <section className="card" id="money">
          <h2>Fiscal {fy}</h2>
          <Caveats
            caveats={[
              ...(res.data.caveats ?? []).filter((c: { code: string }) => !["not_found"].includes(c.code)),
              ...truncatedOf(prior.data),
            ]}
          />
          {priorCut && (
            <p className="small muted">
              No change against fiscal {fy - 1} is shown: its report has more lines than could be read, so its totals
              would be part of the year's.
            </p>
          )}
          {f.q && !shown.length ? (
            // a search that matches nothing is said so, with the way back, not as a finding of $0
            <p>
              {noMatchWords(fy, f.q)}{" "}
              <button type="button" className="link" onClick={() => update({ q: "" })}>
                Clear the search
              </button>
            </p>
          ) : !shown.length ? (
            <p>The report lists no General Fund line for {fiscalYearWords(fy)}.</p>
          ) : (
            <>
              <p>
                {yearWords(fy, shown, f.q, funds, partial)}
                {priorLines && ` ${againstPriorWords(fy, shown, priorLines)}`}
              </p>
              <BudgetStory
                fy={fy}
                lines={shown}
                rows={agencies}
                funds={funds}
                q={f.q}
                priorFy={priorLines ? fy - 1 : null}
                onPickYear={(y) => update({ fy: y === newest ? "" : String(y) })}
              />
              <p className="muted small money-detail">{yearDetail(shown, funds)}</p>
              {f.q && matchedAgencies(shown, f.q).length > 0 && (
                <p className="small">
                  Across the years:{" "}
                  {matchedAgencies(shown, f.q).map((a, i, found) => (
                    <span key={a.key}>
                      {i > 0 && (i === found.length - 1 ? " and " : ", ")}
                      <Link to={agencyHref(a.key)}>{agencyName(a.name)}</Link>
                    </span>
                  ))}
                  .
                </p>
              )}
            </>
          )}
          <Announce words={f.q && !shown.length ? noMatchWords(fy, f.q) : yearWords(fy, shown, f.q, funds, partial)} />
          {shown.length > 0 && (
            <>
              <p className="small muted">
                {orderWords(order, priorLines ? fy - 1 : null)}; open one for its lines, each with the act that made it
                where one was found.{" "}
                {shown.some(isEarlierYears) &&
                  "A line marked with an earlier fiscal year is that year's appropriation, spent or carried on in this one. "}
                {priorLines &&
                  `An agency's change is against fiscal ${fy - 1}'s report, appropriated with supplementals, the same fund and search applied to both. `}
                {priorLines &&
                  agencies.some((a) => a.countedWith) &&
                  "Where a report prints one agency under two names, the change is counted once, on the larger. "}
                {TERMS}
                {source?.source_url && (
                  <>
                    {" "}
                    <WebLink href={source.source_url}>
                      The report for fiscal {fy}
                      <span className="sr-only"> (opens in a new tab)</span>
                    </WebLink>
                    .
                  </>
                )}
              </p>
              <AgencyHeading
                figure="Appropriated"
                spent="Expended"
                change={priorLines ? `From fiscal ${fy - 1}` : undefined}
              />
              <div className={`money-agencies${priorLines ? " with-change" : ""}`}>
                {listed.map((a) => (
                  <Agency key={a.agency} {...a} priorFy={priorLines ? fy - 1 : null} />
                ))}
              </div>
              {!f.q && agencies.length > FIRST && (
                <button type="button" className="link" onClick={() => setAll(!all)} aria-expanded={all}>
                  {all
                    ? `Show the first ${FIRST} only`
                    : `Show all ${agencies.length.toLocaleString("en-US")} agencies`}
                </button>
              )}
            </>
          )}
        </section>
      )}
    </div>
  );
}

/** "$18.9B" to the eye; "$18.9 billion" to a screen reader, which would spell the letter. */
const Short = ({ n }: { n: number }) => (
  <>
    <span aria-hidden="true">{shortDollars(n)}</span>
    <span className="sr-only">{bigDollars(n)}</span>
  </>
);

/** The year's sentence for a screen reader, once the reader stops typing a search, not again on every key; then
 * cleared, so the sentence is not met twice in the page's reading order. */
function Announce({ words }: { words: string }) {
  const [said, setSaid] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setSaid(words), 700);
    const clear = setTimeout(() => setSaid(""), 6000);
    return () => {
      clearTimeout(t);
      clearTimeout(clear);
    };
  }, [words]);
  return (
    <p className="sr-only" role="status">
      {said}
    </p>
  );
}

/** One agency, closed to its totals; its lines are drawn only once it is opened, so a year's 1,700 lines are not all
 * in the page at once. */
function Agency({
  agency,
  lines,
  approp,
  net,
  spent,
  change,
  before,
  withNames,
  countedWith,
  priorFy,
}: AgencyRow & {
  /** the year before, where its report is held and compared; null for no change column */
  priorFy: number | null;
}) {
  const [open, setOpen] = useState(false);
  const [allLines, setAllLines] = useState(false);
  const details = useRef<HTMLDetailsElement>(null);
  // a fund's lines, the largest available first; the General Fund first among the funds (it is what a reader asks
  // after), then the largest first
  const inGroup = (g: string) => lines.filter((l) => lineGroup(l) === g).toSorted(byNet);
  const groups = [...new Set(lines.map((l) => lineGroup(l)))].toSorted(
    (a, b) => gfFirst(b) - gfFirst(a) || total(inGroup(b), "net") - total(inGroup(a), "net"),
  );
  // a long agency shows its largest lines, across all its funds, until asked: on a phone each line is a block, and
  // AHCCCS has 108; every fund's subtotal stays in view
  const ordered = lines.toSorted(byNet);
  const visible = new Set(allLines ? ordered : ordered.slice(0, LINES));
  const close = () => {
    if (details.current) details.current.open = false;
    details.current?.querySelector("summary")?.focus();
  };
  return (
    <details ref={details} className="money-agency" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>
        {/* the row's parts are grid items; the commas a screen reader needs between them sit inside the parts */}
        <h3 className="money-agency-name">{agencyName(agency)}</h3>
        <span className="muted small">
          <span className="sr-only">, </span>
          {lines.length === 1 ? "1 line" : `${lines.length.toLocaleString("en-US")} lines`}
        </span>
        {/* the row's three figures share one precision; the exact figure waits in the tooltip and the opened table */}
        <span className="money-figure" title={dollars(approp)}>
          <span className="sr-only">, </span>
          <Short n={approp} />
          <span className="money-unit"> appropriated</span>
        </span>
        <span className="muted small money-spent">
          <span className="sr-only">, </span>
          <Short n={spent} />
          <span className="money-unit">
            {" "}
            expended of <Short n={net} /> available
          </span>
        </span>
        {priorFy != null && (
          <span className="small money-change">
            <span className="sr-only">, </span>
            {countedWith ? (
              <span className="muted">counted with {agencyName(countedWith)}</span>
            ) : change == null || before == null ? (
              <span className="muted">not in fiscal {priorFy}'s report</span>
            ) : (
              <>
                <span aria-hidden="true">
                  {signedShort(change)}
                  {pctShort(before, before + change) && (
                    <span className="muted money-pct"> ({pctShort(before, before + change)})</span>
                  )}
                </span>
                <span className="sr-only">
                  {change > 0 ? "up" : change < 0 ? "down" : "unchanged"} {bigDollars(Math.abs(change))}
                </span>
                <span className="money-unit">
                  {" "}
                  from fiscal {priorFy}, {pctOf(before, before + change)}
                  {withNames.length > 0 && `, with ${andList(withNames.map(agencyName))}`}
                </span>
              </>
            )}
          </span>
        )}
      </summary>
      {open && lines[0]?.agency_key && (
        <p className="small money-agency-page">
          <Link to={agencyHref(lines[0].agency_key)}>{agencyName(agency)} across the years</Link>: every fiscal year
          held, and what changed from one year to the next.
        </p>
      )}
      {open && (
        <ScrollBox label={`${agencyName(agency)}: its lines`}>
          <table className="money stack-table">
            <thead>
              <tr>
                <th>Line</th>
                <th className="r">Appropriated</th>
                <th className="r">Available</th>
                <th className="r">Expended</th>
                <th className="r">Reverted</th>
                <th className="r">Carried forward</th>
              </tr>
            </thead>
            <tbody>
              {groups.flatMap((g) => {
                // a fund's lines, the largest first, under its subtotal
                const these = inGroup(g);
                return [
                  g && (
                    <tr key={`g-${g}`} className="money-division">
                      <th scope="colgroup">{g}</th>
                      <td className="r" data-label="Appropriated">
                        {dollars(these.reduce((t, l) => t + appropriated(l.figures), 0))}
                      </td>
                      <td className="r" data-label="Available">
                        {dollars(total(these, "net"))}
                      </td>
                      <td className="r" data-label="Expended">
                        {dollars(total(these, "expended"))}
                      </td>
                      <td className="r" data-label="Reverted">
                        {dollars(total(these, "lapsed"))}
                      </td>
                      <td className="r" data-label="Carried forward">
                        {dollars(total(these, "carry_out"))}
                      </td>
                    </tr>
                  ),
                  ...these
                    .filter((l) => visible.has(l))
                    .map((l, i) => {
                      const f = l.figures;
                      const inferred = l.acts.some((a) => a.confidence !== "high");
                      return (
                        <tr key={`${g}-${i}`}>
                          <td className="stack-head">
                            {reportName(l.name)}
                            {isEarlierYears(l) && (
                              <span className="small muted money-bfy">fiscal {l.bfy}'s appropriation</span>
                            )}
                            {l.acts.length > 0 && (
                              <span className="money-made small">
                                {l.acts.map((a, j) => (
                                  <span key={j}>
                                    {j > 0 && "; "}
                                    <Link to={actHref(a)}>{actWords(a)}</Link>
                                  </span>
                                ))}
                                {inferred && <span className="flag">inferred</span>}
                                <Info
                                  label={`How ${reportName(l.name)} is tied to its act`}
                                  text={l.acts.map((a) => linkNote(a)).join(" ")}
                                />
                              </span>
                            )}
                          </td>
                          <td className="r" data-label="Appropriated">
                            {dollars(appropriated(f))}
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
            {groups.length > 1 && (
              <tfoot>
                <tr className="money-total">
                  <th scope="row">All funds</th>
                  <td className="r" data-label="Appropriated">
                    {dollars(approp)}
                  </td>
                  <td className="r" data-label="Available">
                    {dollars(net)}
                  </td>
                  <td className="r" data-label="Expended">
                    {dollars(spent)}
                  </td>
                  <td className="r" data-label="Reverted">
                    {dollars(total(lines, "lapsed"))}
                  </td>
                  <td className="r" data-label="Carried forward">
                    {dollars(total(lines, "carry_out"))}
                  </td>
                </tr>
              </tfoot>
            )}
          </table>
        </ScrollBox>
      )}
      {open && (
        <p className="money-agency-foot small">
          {ordered.length > LINES && (
            <>
              <button type="button" className="link" onClick={() => setAllLines(!allLines)} aria-expanded={allLines}>
                {allLines
                  ? `Show the ${LINES} largest lines only`
                  : `Show all ${ordered.length.toLocaleString("en-US")} lines`}
              </button>{" "}
            </>
          )}
          {lines[0]?.agency_key && (
            <>
              <Link to={agencyHref(lines[0].agency_key)}>{agencyName(agency)} across the years</Link>{" "}
            </>
          )}
          <button type="button" className="link" onClick={close}>
            Close {agencyName(agency)}
          </button>
        </p>
      )}
    </details>
  );
}
