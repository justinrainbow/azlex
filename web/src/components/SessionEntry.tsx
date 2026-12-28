// The opening of a session's page as an almanac entry: one sentence of what the record shows, then the vital
// statistics in a ruled block. Each clause and each cell is there only where the index holds its fact.
import { Fragment } from "react";
import { Link } from "react-router";
import { useTool } from "../api.ts";
import { num, sessionName, voteDate } from "../format.ts";
import { plural } from "./Hemicycle.tsx";
import { Info } from "./Info.tsx";
import { quiet } from "./Text.tsx";
import { dateSourceWords, noGeneralDate } from "../sessionDates.ts";

/** A session's bills by what became of them, as get_bills counts them: the measures some source the index holds
 * names, not every one introduced. `none` counts those with no known act or veto; where it is 0 the index knows the
 * session's measures only from what became of them (acts, veto letters), so the total says nothing on its own. */
export type BillCounts = { total: number; enacted: number; vetoed: number; filed: number; none: number };

/** "a, b and c". */
const listWords = (xs: string[]) => (xs.length > 1 ? `${xs.slice(0, -1).join(", ")} and ${xs.at(-1)}` : (xs[0] ?? ""));

/** The session in one sentence, from the facts held: who held each chamber (where the roster can tell), and how many
 * bills became law and were vetoed. "Republicans held both chambers; 205 bills became law and 143 were vetoed."
 * Null where neither is held. */
export function sessionFinding({
  senate,
  house,
  current,
  bills,
}: {
  senate: string | null;
  house: string | null;
  current: boolean;
  bills?: BillCounts | null;
}): string | null {
  const held = current ? "hold" : "held";
  const chambers =
    senate && house
      ? senate === house
        ? `${plural(senate)} ${held} both chambers.`
        : `${plural(senate)} ${held} the Senate and ${plural(house)} the House.`
      : senate
        ? `${plural(senate)} ${held} the Senate.`
        : house
          ? `${plural(house)} ${held} the House.`
          : "";
  // what became of the bills, in counts that stand whatever the index lacks: an act or a veto is known where it is
  // held; the measures that came to nothing are not all named, so their total stays in the vitals as "held"
  const parts: string[] = [];
  if (bills?.enacted) parts.push(`${num(bills.enacted)} ${bills.enacted === 1 ? "bill" : "bills"} became law`);
  if (bills?.vetoed)
    parts.push(
      parts.length
        ? `${num(bills.vetoed)} ${bills.vetoed === 1 ? "was" : "were"} vetoed`
        : `${num(bills.vetoed)} ${bills.vetoed === 1 ? "bill was" : "bills were"} vetoed`,
    );
  const fate = listWords(parts);
  if (!chambers && !fate) return null;
  if (!fate) return chambers;
  return chambers ? `${chambers.replace(/\.$/, "")}; ${fate}.` : `${fate.charAt(0).toUpperCase()}${fate.slice(1)}.`;
}

/** Days from convening to sine die, or null where either date is not held. */
export function sessionDays(convened?: string | null, sineDie?: string | null): number | null {
  if (!convened || !sineDie) return null;
  const a = Date.parse(convened.slice(0, 10));
  const b = Date.parse(sineDie.slice(0, 10));
  return Number.isNaN(a) || Number.isNaN(b) || b < a ? null : Math.round((b - a) / 86_400_000);
}

/** A note the opening keeps: "1 of 1,676 listed" is the short count call's own, not the reader's. */
const keep = (c: { code: string }) => c.code !== "truncated";

/** The counts the opening reads beside the roster: the bills by outcome and the roll calls' total, each one short
 * call; null while waiting or where the call failed (the sections below say a failure in their own place). */
export function useSessionCounts(slug: string | undefined) {
  // the session's own slug, never the address's year: "1990" would count that year's special sessions too
  const bills = useTool("get_bills", { year_or_slug: slug, limit: 1 }, { enabled: !!slug });
  // every session is asked: the years held grow with the journals read, and a session with none answers 0
  const votes = useTool("get_floor_votes", { year_or_slug: slug, limit: 1 }, { enabled: !!slug });
  const by = bills.data?.result?.by_outcome;
  const total: number | undefined = bills.data?.result?.total;
  // the notes on how far the counts go (a measure is held only where a source names it); "1 of 1,676 listed" is the
  // short call's own, not the reader's
  const billCaveats = (bills.data?.caveats ?? []).filter(keep);
  // a session with no roll calls has nothing for the roll calls' notes to qualify
  const voteCaveats = votes.data?.result?.total ? (votes.data?.caveats ?? []).filter(keep) : [];
  return {
    bills: total
      ? { total, enacted: by?.enacted ?? 0, vetoed: by?.vetoed ?? 0, filed: by?.filed ?? 0, none: by?.none ?? 0 }
      : (null as BillCounts | null),
    // an answer without a result is a session with no roll calls: 0, not unknown
    rollCalls: votes.data ? ((votes.data.result?.total as number | undefined) ?? 0) : null,
    billCaveats,
    voteCaveats,
  };
}

export type ChamberCell = {
  chamber: "senate" | "house";
  listed: number;
  size?: number | null;
  /** the size the count was checked against, where the roster lists a different number for no reason it gives */
  check?: number;
  party: string | null;
  counts: [string, number][];
};

/** A chamber's cell: "16–14, Republican majority"; where the roster cannot tell, its count under the uncertainty
 * mark, with the note one press away. */
function ChamberValue({ c, current, ocr }: { c: ChamberCell; current: boolean; ocr: boolean }) {
  const name = c.chamber === "senate" ? "Senate" : "House";
  // a roster that cannot tell gives its count and no majority; one short of seats whose leader still has a majority
  // of every seat gives the split below, under the mark
  if (c.check && !c.party)
    return (
      <>
        <span className="unsure">{num(c.listed)} listed</span>
        <Info
          label={`Why the ${name}'s majority is not given`}
          text={`The roster lists ${num(c.listed)} ${c.listed > c.check ? "people" : "of the members"} for ${num(c.check)} seats, so which party ${current ? "has" : "had"} the majority is not given here. Check it against the journal.`}
        />
        <small>for {num(c.check)} seats</small>
      </>
    );
  const sorted = c.counts.filter(([p]) => p).toSorted((a, b) => b[1] - a[1]);
  if (!c.party || sorted.length < 2)
    return (
      <>
        {num(c.listed)}
        <small>seats</small>
      </>
    );
  const split = `${num(sorted[0][1])}–${num(sorted[1][1])}`;
  return (
    <>
      {ocr || c.check ? (
        <>
          <span className="unsure">{split}</span>
          <Info
            label={`How the ${name}'s split is counted`}
            text={[
              c.check &&
                `The roster lists ${num(c.listed)} of the ${num(c.check)} members; the majority holds whoever is missing.`,
              ocr &&
                "Counted from a roster read from scans by OCR, each member's party as the roster prints it; a party misread would move the count.",
              "Check it against the journal before relying on it.",
            ]
              .filter(Boolean)
              .join(" ")}
          />
        </>
      ) : (
        split
      )}
      <small>{plural(c.party).replace(/s$/, "")} majority</small>
    </>
  );
}

/** The vital statistics: dates, the chambers, the bills and the roll calls, each a labelled cell. */
export function Vitals({
  row,
  chambers,
  current,
  bills,
  rollCalls,
  governor,
  governorId,
  governorFrom,
  vetoSigners,
  ocr = false,
  effectiveHow,
}: {
  row: {
    convened?: string | null;
    sine_die?: string | null;
    convened_source?: string | null;
    sine_die_source?: string | null;
    /** present only while the session has not adjourned */
    sine_die_note?: string | null;
    general_effective_date?: string | null;
  };
  chambers: ChamberCell[];
  current: boolean;
  bills: BillCounts | null;
  rollCalls: number | null;
  governor?: string | null;
  governorId?: string | null;
  /** how the governor is known ("opening message", "officials list"), and who signed the veto letters */
  governorFrom?: string | null;
  vetoSigners?: VetoSigner[] | null;
  /** the roster was read from scans by OCR: its party counts carry the uncertainty mark */
  ocr?: boolean;
  /** how the general effective date is known ("as the session laws print it") */
  effectiveHow?: string | null;
}) {
  const days = sessionDays(row.convened, row.sine_die);
  const cells: [string, React.ReactNode][] = [];
  if (row.convened)
    cells.push(["Convened", <Dated iso={row.convened} how={dateSourceWords(row.convened_source)} key="c" />]);
  if (row.sine_die)
    cells.push(["Sine die", <Dated iso={row.sine_die} how={dateSourceWords(row.sine_die_source)} key="s" />]);
  else if (row.sine_die_note)
    cells.push([
      "Sine die",
      <Fragment key="s">
        Not yet
        <small>the session has not adjourned</small>
      </Fragment>,
    ]);
  if (days != null)
    cells.push([
      "Days to sine die",
      days === 0 ? (
        "The same day"
      ) : (
        <Fragment key="d">
          {num(days)}
          <small>{days === 1 ? "day" : "days"}</small>
        </Fragment>
      ),
    ]);
  if (row.general_effective_date && !noGeneralDate(row as never))
    cells.push(["General effective date", <Dated iso={row.general_effective_date} how={effectiveHow} key="e" />]);
  for (const c of chambers)
    cells.push([
      c.chamber === "senate" ? "Senate" : "House",
      <ChamberValue c={c} current={current} ocr={ocr} key={c.chamber} />,
    ]);
  if (bills) {
    if (bills.none > 0) cells.push(["Measures held", num(bills.total)]);
    cells.push(["Bills enacted", num(bills.enacted)]);
    if (bills.vetoed) cells.push(["Vetoed", num(bills.vetoed)]);
    if (bills.filed) cells.push(["Resolutions filed", num(bills.filed)]);
  }
  if (rollCalls) cells.push(["Roll calls", num(rollCalls)]);
  if (governor) {
    const how = governorHow(governor, governorFrom, vetoSigners);
    cells.push([
      "Governor",
      <span key="g">
        {governorId ? <Link to={`/people/${encodeURIComponent(governorId)}`}>{quiet(governor)}</Link> : quiet(governor)}
        {how && <small>{how}</small>}
      </span>,
    ]);
  }
  if (!cells.length) return null;
  return (
    <dl className="vitals">
      {cells.map(([k, v]) => (
        <div key={k}>
          <dt>{k}</dt>
          <dd>{v}</dd>
        </div>
      ))}
    </dl>
  );
}

/** A date in a cell, how it is known under it ("as the session laws print it"). */
/** A governor who signed a session's veto letters (get_legislature's veto_signers). */
export type VetoSigner = { name: string; letters: number; first?: string | null; last?: string | null };

const surname = (n: string | null | undefined) => (n ?? "").trim().split(/\s+/).pop()?.toLowerCase() ?? "";

/** "Mar 3 to Jul 1, 2009", one year said once. */
function spanWords(first: string | null | undefined, last: string | null | undefined): string | null {
  const a = voteDate(first ?? null);
  const b = voteDate(last ?? null);
  if (!a || !b) return a ?? b ?? null;
  if (a === b) return a;
  const [am, ay] = a.split(/,\s*/);
  return ay === b.split(/,\s*/)[1] ? `${am} to ${b}` : `${a} to ${b}`;
}

/** Under the session's governor: how the name is known, and any other governor who signed its veto letters (2009's
 * first regular session: Napolitano's opening message, Brewer's 24 letters). */
export function governorHow(
  governor: string | null | undefined,
  from: string | null | undefined,
  signers: VetoSigner[] | null | undefined,
): string | null {
  const how =
    from === "opening message"
      ? "by the opening message"
      : from?.includes("officials list")
        ? "by the officials list"
        : // builds from 2026-12-06: no opening message or officials list names one
          from === "veto letters"
          ? "as the signer of its veto letters"
          : from === "signatures"
            ? "by the signature its Session Laws print"
            : null;
  const others = (signers ?? [])
    .filter((v) => surname(v.name) !== surname(governor))
    .map((v) => {
      const span = spanWords(v.first, v.last);
      return `${v.name} signed ${v.letters === 1 ? "a veto letter" : `${v.letters} veto letters`}${span ? ` (${span})` : ""}`;
    });
  return [how, ...others].filter(Boolean).join("; ") || null;
}

function Dated({ iso, how }: { iso: string; how?: string | null }) {
  const words = voteDate(iso) ?? iso;
  const [md, year] = words.split(/,\s*/);
  return (
    <>
      {md}
      <small>
        {year}
        {how ? `, ${how}` : ""}
      </small>
    </>
  );
}

type SessionRow = { slug: string; year: number; legislature?: number; session?: string };

/** The sessions in order, oldest first, from the summary the Sessions page reads (one cached call for every session
 * page), and where this one stands among them. */
export function useSessionOrder(slug: string) {
  const cov = useTool("coverage", { detail: true });
  const rows: SessionRow[] = cov.data?.result?.sessions?.rows ?? [];
  const i = rows.findIndex((r) => r.slug === slug);
  return { rows, i };
}

/** A session in a link: "39th Legislature, 1st Special Session (1989)". */
const rowName = (r: SessionRow) => `${sessionName(r)} (${r.year})`;

/** The running head's way on: the sessions before and after this one. */
export function SessionPager({ slug }: { slug: string }) {
  const { rows, i } = useSessionOrder(slug);
  if (i < 0) return null;
  const prev = rows[i - 1];
  const next = rows[i + 1];
  return (
    <nav className="entry-pager" aria-label="Sessions before and after">
      {prev && (
        <Link to={`/sessions/${encodeURIComponent(prev.slug)}`} rel="prev">
          Previous: {rowName(prev)}
        </Link>
      )}
      {next && (
        <Link to={`/sessions/${encodeURIComponent(next.slug)}`} rel="next">
          Next: {rowName(next)}
        </Link>
      )}
    </nav>
  );
}

/** The thumb index down the page's edge, as an almanac's printed tabs: the years around this session's, each
 * opening that year's first session, this one's notched out. Wide screens only; the running head's links serve the
 * rest. */
export function YearIndex({ slug, span = 8 }: { slug: string; span?: number }) {
  const { rows, i } = useSessionOrder(slug);
  if (i < 0) return null;
  const years = [...new Set(rows.map((r) => r.year))];
  const here = rows[i].year;
  const at = years.indexOf(here);
  const shown = years.slice(Math.max(0, at - span), at + span + 1).toReversed();
  return (
    <nav className="year-index" aria-label="Sessions by year">
      <ul>
        {shown.map((y) => {
          const first = rows.find((r) => r.year === y)!;
          return (
            <li key={y}>
              <Link
                to={`/sessions/${encodeURIComponent(first.slug)}`}
                aria-current={y === here ? "true" : undefined}
                className={y === here ? "here" : undefined}
              >
                {y}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
