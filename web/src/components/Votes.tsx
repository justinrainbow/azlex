// Floor roll calls from the chambers' journals (get_floor_votes) and the sponsors they name (get_sponsors): the
// bill page's full record, and the short block an act or a veto shows.
import { WebLink } from "./WebLink.tsx";
import { Failed, FailedInline } from "./Failed.tsx";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { useTool } from "../api.ts";
import { mcCased, num, ordinal, regularSessionYear, sessionName, voteDate } from "../format.ts";
import { Caveats } from "./Envelope.tsx";
import { Info } from "./Info.tsx";
import { HemiKey, Hemicycle, partyName, partySplit, voteFinding, voteSeats } from "./Hemicycle.tsx";
import { PAGE, Pager, Segmented } from "./Segmented.tsx";
import { Skeleton } from "./Skeleton.tsx";
import { actHref } from "./Text.tsx";
import { useParamGroup, useParamState } from "../urlState.ts";

export type Vote = {
  session_slug: string;
  chamber: string;
  date: string | null;
  measure: string | null;
  act_id?: number;
  motion: string;
  outcome: string | null;
  outcome_basis: string | null;
  emergency: boolean;
  title?: string;
  context?: string;
  yes: number | null;
  no: number | null;
  not_voting: number | null;
  excused: number | null;
  absent: number | null;
  vacant: number | null;
  checks: string[];
  notes?: string[];
  page: number | null;
  source_url: string | null;
  read_by?: string;
  votes?: Record<string, { printed: string; member?: string; member_id?: number; person_id?: string }[]>;
  question?: "measure" | "amendment" | "procedure" | "nomination" | null;
  /** the floor amendment's author where the journal names one, else the member who moved it (main 763b868d) */
  amendment_by?: string;
  /** 1962-1996: whether the journal's history of bills prints the same tally ("confirmed by …", "… prints 77-2-1; the
   * day page 0-2-1"); null where no history prints it */
  history_check?: string | null;
  member_vote?: string | null;
  with_majority?: boolean | null;
};

/** A roll call from azleg.gov's bill status pages (1997-2002), which print no result and no page of a journal. */
export const fromBillStatus = (v: Pick<Vote, "notes">) =>
  !!v.notes?.some((n) => n.startsWith("azleg.gov's bill status roll call"));

/** Whether a bill's page has anything to show for this session: roll calls, which the journals give from the 18th
 * Legislature (1947, 1dfd2d27; the Senate's every session, the House's 1949 and 1954 only), or sponsors (1997 on). */
export function hasBillRecord(slug: string) {
  const n = Number(/^(\d+)(?:st|nd|rd|th)-legislature/.exec(slug)?.[1]);
  return n >= 18;
}

/** Whether the index holds sponsors for this session: from the 43rd Legislature (1997) on. */
export function sponsorsHeld(slug: string) {
  const n = Number(/^(\d+)(?:st|nd|rd|th)-legislature/.exec(slug)?.[1]);
  return n >= 43;
}

export const billHref = (session: string, bill: string) =>
  `/bills/${encodeURIComponent(session)}/${encodeURIComponent(bill)}`;

/** "SB1729" → "SB 1729", as the journals and azleg.gov print a bill. */
export const billLabel = (bill: string) => bill.replace(/^([A-Z]+)(\d)/, "$1 $2");

export const chamberName = (c: string) => ({ senate: "Senate", house: "House", joint: "Joint" })[c] ?? c;

export function motionName(m: string) {
  if (m === "unknown") return "Motion not read";
  // the bill status pages' heading for an amendment voted on in the Committee of the Whole (1997-2002)
  if (m === "cow motion to amend") return "Committee of the whole, motion to amend";
  return m.charAt(0).toUpperCase() + m.slice(1);
}

/** What the roll call decided, when it was not the measure itself: a failed amendment is not a failed bill. */
/** A procedural vote on a "miscellaneous motion" (most of them, 1947-1996) is named once: "Procedural motion". */
const procedural = (v: Pick<Vote, "question" | "motion">) =>
  v.question === "procedure" && /^miscellaneous motion$/i.test(v.motion);

/** The motion's name, or "Procedural motion" where the question says what the miscellaneous motion was. */
export const motionLabel = (v: Pick<Vote, "question" | "motion">) =>
  procedural(v) ? "Procedural motion" : motionName(v.motion);

export function questionName(v: Pick<Vote, "question" | "amendment_by"> & { motion?: string }) {
  if (v.question === "amendment") return v.amendment_by ? `on ${v.amendment_by}'s amendment` : "on an amendment";
  if (v.question === "procedure") return v.motion && procedural(v as Vote) ? null : "on a procedural motion";
  if (v.question === "nomination") return "on a nomination";
  return null;
}

/** "Committee of the whole, on Miranda's amendment", with the journal's sentence before the vote as its tooltip. */
function MotionCell({ v }: { v: Vote }) {
  const q = questionName(v);
  return (
    <td data-label="Motion">
      {motionLabel(v)}
      {v.context && <Info label="The journal's sentence before this vote" text={v.context} />}
      {q && <div className="small">{q}</div>}
    </td>
  );
}

// a day in a reader's words ("Jan 9, 2023"); lives in format.ts, kept here for the pages that import it from here
export { voteDate } from "../format.ts";

/** The tally in words: "25 yes, 5 no", with the rest only when there are any. */
export function tally(v: Vote) {
  // a roll call known only from its count of ayes (2001 SB1223 final, from its overview row): its nays are not known
  const parts = [`${num(v.yes ?? 0)} yes`, v.no == null ? "nays not printed" : `${num(v.no)} no`];
  const rest: [number | null, string][] = [
    [v.not_voting, "not voting"],
    [v.excused, "excused"],
    [v.absent, "absent"],
    [v.vacant, "vacant"],
  ];
  for (const [n, word] of rest) if (n) parts.push(`${num(n)} ${word}`);
  return parts.join(", ");
}

/** How the result is known, in words. A count names the larger vote a measure needs where one of its votes records
 * it ("count: past the three-fourths a voter-protected measure needs (art. IV, pt. 1, sec. 1)"); that wording is
 * the server's, passed through. A bare "count" assumes a majority. */
export function basis(v: Vote) {
  const b = v.outcome_basis;
  if (b === "count")
    return "Result worked out from the count: a majority of the members. A bill that needs more (a tax increase, a change to a voter-approved law) may have failed with a majority; the journal page says.";
  if (b?.startsWith("count: ")) return `Result worked out from the count: ${b.slice(7)}.`;
  // the bill status pages print the tally and no result (1997-2002); a Committee of the Whole vote is ayes against
  // nays, with no majority of the chamber to reach
  if (b?.startsWith("counted: ") && !/majority/.test(b))
    return `Result worked out from the count: ${b.slice(9)}; a vote in the Committee of the Whole carries with more ayes than nays. The bill status page prints the tally but no result.`;
  if (b?.startsWith("counted: "))
    return `Result worked out from the count: ${b.slice(9)}. The bill status page prints the tally but no result, so a bill that needed more than a majority may still have failed.`;
  if (b === "journal" || b === "stated") return "Result as the journal states it.";
  return null;
}

/** "Short of two-thirds": a majority that did not reach the larger vote the measure needs, so the count cannot
 * call it passed, and the journal did not say. */
const shortOf = (v: Vote) => /short of the (two-thirds|three-fourths)/.exec(v.outcome_basis ?? "")?.[1];

/** "Passed" or "Failed"; one worked out from the count says so beside it, since the count knows a larger vote a
 * measure needs only where the journal records it. */
export function Outcome({ v, captioned = false, plain = false }: { v: Vote; captioned?: boolean; plain?: boolean }) {
  const short = shortOf(v);
  if (!v.outcome && !short) return <span className="muted">result not read</span>;
  const word = short
    ? `Short of ${short}`
    : v.outcome === "passed"
      ? "Passed"
      : v.outcome === "failed"
        ? "Failed"
        : v.outcome;
  return (
    <span>
      <span className={`outcome ${short ? "failed" : v.outcome}`}>{word}</span>
      {v.outcome_basis?.startsWith("count") && <span className="by-count"> by count</span>}
      {/* a plain majority count is explained once, in the table's caption, where the table has several */}
      {!plain && v.outcome_basis?.startsWith("count") && !(captioned && v.outcome_basis === "count") && (
        <Info label="How this result is known" text={basis(v)} />
      )}
    </span>
  );
}

export function Journal({ v }: { v: Vote }) {
  if (!v.source_url) return null;
  return (
    <WebLink href={v.page ? `${v.source_url}#page=${v.page}` : v.source_url}>
      {fromBillStatus(v)
        ? `${chamberName(v.chamber)} roll call on azleg.gov's bill status page (archived copy)`
        : `${chamberName(v.chamber)} journal${v.page ? `, PDF page ${v.page}` : ""}`}
    </WebLink>
  );
}

/** A roll call's note for a reader: "undated: no row of ..." says no date was found, and why; "emergency: the act
 * is ..." says where the emergency clause mark came from (a 2003-2008 journal prints none). */
export const noteWords = (n: string) =>
  n.startsWith("undated: ")
    ? `No date found: ${n.slice(9)}.`
    : n.startsWith("emergency: ")
      ? `Emergency clause: ${n.slice(11)}.`
      : sentence(headingNote(countRead(n)).replace(/\b(\d{4}-\d\d-\d\d)\b/g, (d) => voteDate(d) ?? d));

/** A count the scan garbles, taken from the names (1947-1996): "yes count read 17, 18 named" → "The yes count reads 17
 * in the scan; the 18 names printed are counted instead". */
const countRead = (n: string) =>
  n.replace(
    /^(yes|no|not voting|excused|absent|vacant) count read (\S+), (\d+) named$/,
    (_, side, read, named) =>
      `The ${side} count reads ${read} in the scan; the ${named} names printed are counted instead`,
  );

/** The vote's heading and the journal's line after it naming different measures (1947-1996): which one the vote is
 * listed under. "measure read …" means the later name was taken; "the heading reads …" that the heading's was kept. */
const headingNote = (n: string) =>
  n.replace(
    /^(measure read|the heading reads) ([A-Z]+\d+)(?: in the heading)?; the journal names ([A-Z]+\d+) after the vote$/,
    (_, how, head, later) =>
      `The heading reads ${billLabel(head)}, but the journal names ${billLabel(later)} after the vote; it is listed under ${
        how === "measure read" ? billLabel(later) : `${billLabel(head)}, as the heading reads`
      }`,
  );

/** A note as a sentence: a capital first letter and a closing stop. */
const sentence = (t: string) => {
  const s = t.charAt(0).toUpperCase() + t.slice(1);
  return /[.!?”"]$/.test(s) ? s : `${s}.`;
};

/** A tally as the history of bills or day page writes it ("77-2-1") in words: "77 yes, 2 no, 1 not voting". */
const tallyWords = (t: string) => {
  const [y, n, nv] = t.split("-");
  return [`${y} yes`, n != null && `${n} no`, nv != null && `${nv} not voting`].filter(Boolean).join(", ");
};

/** Whether the journal's history of bills prints a different tally from the day page's. */
export const historyDiffers = (v: Pick<Vote, "history_check">) =>
  !!v.history_check && !/^confirmed\b/.test(v.history_check);

/** The history of bills' check for a reader: "Confirmed by the House journal's history of bills (p. 943)." or "The
 * House journal's history of bills (p. 733) prints 77 yes, 2 no, 1 not voting; the day page, 0 yes, 2 no, 1 not
 * voting." */
export function historyWords(h: string): string {
  const s = h.replace(/\b\d+(?:-\d+){1,2}\b/g, tallyWords).replace(/; the day page /, "; the day page, ");
  return `${s.charAt(0).toUpperCase()}${s.slice(1)}${s.endsWith(".") ? "" : "."}`;
}

/** A roll call's flags; `plain` leaves out their notes, for a disclosure's summary row, which may hold no button of its
 * own (the opened roll call says the same in its body). */
function Flags({ v, plain = false }: { v: Vote; plain?: boolean }) {
  return (
    <>
      {v.checks.length > 0 && (
        <>
          <span className="flag">counts do not add up</span>
          {!plain && <Info label="Why the counts are in doubt" text={v.checks.join("; ")} />}
        </>
      )}
      {historyDiffers(v) && (
        <>
          <span className="flag">history of bills differs</span>
          {!plain && <Info label="How the history of bills differs" text={historyWords(v.history_check!)} />}
        </>
      )}
      {v.read_by && (
        <>
          <span className="tag">re-read</span>
          {!plain && <Info label="What re-read means" text={READ_WORDS} />}
        </>
      )}
      {v.emergency && <span className="tag">emergency clause</span>}
    </>
  );
}

const READ_WORDS = "The counts two vision models agree on, where the scanned text does not add up.";

const MEMBER_VOTE: Record<string, string> = { yes: "Yes", no: "No", "not voting": "Not voting", excused: "Excused" };

/** The roll calls as a table: an act's or a veto's, a session's (with the bill) or one member's (with their vote). */
const lowerFirst = (t: string) => t.charAt(0).toLowerCase() + t.slice(1);

/** How many roll calls a page shows before "Show the next 50": a page of 200 is 40,000px of stacked blocks on a
 * phone; fifty is a screen or two of them, and the rest come on request with the keyboard put on the first new row. */
const FOLD = 50;

export function VoteTable({ votes, showBill, mine }: { votes: Vote[]; showBill?: boolean; mine?: boolean }) {
  // where several results are worked out from a plain majority count, one caption says so, not a button on each row
  const captioned = votes.filter((v) => v.outcome_basis === "count").length > 1;
  const [shown, setShown] = useState(FOLD);
  const firstNew = useRef<HTMLTableRowElement>(null);
  const [focusAt, setFocusAt] = useState<number | null>(null);
  // a new page of roll calls starts folded again: the state is adjusted as the new rows arrive, not in an effect
  const [folded, setFolded] = useState(votes);
  if (folded !== votes) {
    setFolded(votes);
    setShown(FOLD);
    setFocusAt(null);
  }
  useEffect(() => {
    if (focusAt != null) firstNew.current?.focus();
  }, [focusAt]);
  const rows = votes.slice(0, shown);
  const more = votes.length - rows.length;
  return (
    <>
      <table className="votes stack-table">
        {captioned && (
          <caption className="small muted">
            “By count”: {lowerFirst(basis({ outcome_basis: "count" } as Vote) ?? "")}
          </caption>
        )}
        <thead>
          <tr>
            <th>Date</th>
            <th>Chamber</th>
            {showBill && <th>Bill</th>}
            <th>Motion</th>
            {mine && <th>Voted</th>}
            <th>Result</th>
            <th className="r">Count</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((v, i) => (
            <tr key={i} ref={i === focusAt ? firstNew : undefined} tabIndex={i === focusAt ? -1 : undefined}>
              <td className="nowrap stack-head">{voteDate(v.date) ?? <span className="muted">no date</span>}</td>
              <td data-label="Chamber">{chamberName(v.chamber)}</td>
              {showBill && (
                <td className="nowrap" data-label="Bill">
                  {v.measure ? (
                    <Link to={billHref(v.session_slug, v.measure)}>{billLabel(v.measure)}</Link>
                  ) : (
                    <span className="muted">no bill</span>
                  )}
                </td>
              )}
              <MotionCell v={v} />
              {mine && (
                <td className="nowrap" data-label="Voted">
                  {v.member_vote ? (
                    (MEMBER_VOTE[v.member_vote] ?? v.member_vote)
                  ) : (
                    <span className="muted">not listed</span>
                  )}
                  {v.with_majority === false && <span className="tag">on the losing side</span>}
                </td>
              )}
              <td className="nowrap" data-label="Result">
                <Outcome v={v} captioned={captioned} />
                <Flags v={v} />
              </td>
              <td className="nowrap r" data-label="Count">
                {v.no == null ? (
                  <>
                    {num(v.yes ?? 0)} yes<div className="small muted">nays not printed</div>
                  </>
                ) : (
                  <>
                    {num(v.yes ?? 0)}–{num(v.no)}
                  </>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {more > 0 && (
        <p className="small">
          <button
            type="button"
            className="link"
            onClick={() => {
              setFocusAt(shown);
              setShown(shown + FOLD);
            }}
          >
            Show the next {num(Math.min(FOLD, more))} roll calls ({num(more)} more on this page)
          </button>
        </p>
      )}
    </>
  );
}

const SIDES: [string, string][] = [
  ["yes", "Yes"],
  ["no", "No"],
  ["not voting", "Not voting"],
  ["excused", "Excused"],
  ["absent", "Absent"],
  ["present", "Present"],
];

/** Each side of a roll call and its names, linked to their pages: a floor vote's, or a committee's (1997-2002). */
/** The names on each side of a roll call, under "Yes", "No" and "Not voting" headings; `of` names the roll call for a
 * screen reader's heading list, where several roll calls' headings would otherwise read alike. */
export function VoteSides({ votes, of }: { votes: NonNullable<Vote["votes"]>; of?: string }) {
  const sides = SIDES.filter(([k]) => votes[k]?.length);
  if (!sides.length) return null;
  return (
    <div className="vote-sides">
      {sides.map(([k, label]) => (
        <div key={k}>
          <h3>
            {label} <span className="muted">({num(votes[k].length)})</span>
            {of && <span className="sr-only">, {of}</span>}
          </h3>
          <Names names={votes[k]} />
        </div>
      ))}
    </div>
  );
}

function Names({ names }: { names: NonNullable<Vote["votes"]>[string] }) {
  return (
    <ul className="vote-names">
      {names.map((n, i) => (
        <li key={i} title={n.member && n.member !== n.printed ? `Printed “${n.printed}”` : undefined}>
          {/* the name as the journal printed it, where the roster's differs: a tooltip for a mouse, read out for a
              screen reader */}
          {n.member && n.member !== n.printed && <span className="sr-only">(printed “{n.printed}”) </span>}
          {n.person_id ? (
            <Link to={`/people/${encodeURIComponent(n.person_id)}`}>{n.member ?? n.printed}</Link>
          ) : n.member ? (
            n.member
          ) : (
            <span className="muted" title="Not matched to the session's roster">
              {n.printed}
            </span>
          )}
        </li>
      ))}
    </ul>
  );
}

/** How often a member's yes or no went with most of their own party's yes and no votes (get_floor_votes by_party's
 * counts.with_party): "Voted with most of their own party 6,817 times and against it 1,346; …". */
export function withPartyWords(
  w: { with: number; against: number; ties: number; party_unknown: number } | null | undefined,
): string | null {
  if (!w || w.with + w.against === 0) return null;
  const rest = [
    w.ties ? `${num(w.ties)} ${w.ties === 1 ? "was an even split" : "were even splits"} in the party` : null,
    w.party_unknown ? `the party was not known on ${num(w.party_unknown)}` : null,
  ].filter(Boolean);
  return `Voted with most of their own party ${num(w.with)} times and against it ${num(w.against)}${rest.length ? `; ${rest.join(", and ")}` : ""}.`;
}

/** A roll call's names as a half-circle by party, with each party's split in words beside it. */
function PartyVote({ v, parties }: { v: Vote; parties: Map<string, string> }) {
  const seats = voteSeats(v.votes ?? {}, parties);
  const split = partySplit(seats);
  if (!split.some(([p]) => p)) return null; // no name matched a roster member with a party
  const others = seats.some((s) => s.mark === "pale");
  const finding = voteFinding(split);
  return (
    <>
      {finding && <p className="chart-finding">{finding}</p>}
      <div className="party-vote">
        <div>
          <Hemicycle
            seats={seats}
            label={`${chamberName(v.chamber)} roll call by party: ${split.map(([p, r]) => `${partyName(p)} ${r.yes} yes, ${r.no} no`).join("; ")}`}
            center={v.no == null ? `${num(v.yes ?? 0)} yes` : `${num(v.yes ?? 0)}–${num(v.no)}`}
          />
          <HemiKey
            marks={[["filled", "yes"], ["ring", "no"], ...(others ? [["pale", "not voting"] as ["pale", string]] : [])]}
          />
        </div>
        <table className="party-split">
          <thead>
            <tr>
              <th>Party</th>
              <th className="r">Yes</th>
              <th className="r">No</th>
              {others && <th className="r">Not voting</th>}
            </tr>
          </thead>
          <tbody>
            {split.map(([p, r]) => (
              <tr key={p}>
                <td>
                  <span className={`swatch ${p === "D" ? "d" : p === "R" ? "r" : p ? "other" : "unknown"}`} />
                  {partyName(p)}
                </td>
                <td className="r">{num(r.yes)}</td>
                <td className="r">{num(r.no)}</td>
                {others && <td className="r">{num(r.other)}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

/** One roll call, opening to the names on each side, and to how each party voted where the roster gives parties. */
export function RollCall({ v, parties }: { v: Vote; parties?: Map<string, string> }) {
  const sides = SIDES.filter(([k]) => v.votes?.[k]?.length);
  return (
    <details className="rollcall">
      <summary>
        <span className="rc-date">{voteDate(v.date) ?? "no date"}</span>
        <span className="rc-what">
          {chamberName(v.chamber)}, {motionLabel(v).toLowerCase()}
          {questionName(v) && `, ${questionName(v)}`}
        </span>
        <span className="rc-result">
          {/* no button inside the summary (a nested control): the notes are in the body below */}
          <Outcome v={v} plain />
          <Flags v={v} plain />
        </span>
        <span className="rc-count">{tally(v)}</span>
      </summary>
      <div className="rc-body">
        {v.context && <p className="muted small">{v.context}</p>}
        {basis(v) && <p className="small">{basis(v)}</p>}
        {v.notes?.map((n) => (
          <p key={n} className="small">
            {noteWords(n)}
          </p>
        ))}
        {v.checks.length > 0 && (
          <p className="small">
            {fromBillStatus(v) ? "The bill status page's counts are in doubt" : "The journal text is in doubt"}:{" "}
            {v.checks.join("; ")}.
          </p>
        )}
        {v.history_check && <p className="small">{historyWords(v.history_check)}</p>}
        {v.read_by && <p className="small">Re-read: {READ_WORDS.charAt(0).toLowerCase() + READ_WORDS.slice(1)}</p>}
        {sides.length > 0 && parties && <PartyVote v={v} parties={parties} />}
        {sides.length > 0 ? (
          <VoteSides
            votes={v.votes!}
            of={[voteDate(v.date) ?? "no date", chamberName(v.chamber), v.motion].filter(Boolean).join(", ")}
          />
        ) : (
          <p className="muted small">The names were not read for this roll call.</p>
        )}
        <p className="small">
          <Journal v={v} />
        </p>
      </div>
    </details>
  );
}

export type Sponsor = {
  session_slug: string;
  year?: number;
  measure: string;
  printed: string;
  member?: string;
  member_id?: number;
  person_id?: string;
  district?: number;
  role: string;
  chapter?: number;
  /** the act the bill became, where it became one */
  act_id?: number | null;
  vetoed: boolean;
  title?: string;
  checks?: string[];
  /** whose sponsor: a bill's history names both chambers'; an index without it held the Senate's only */
  chamber?: string;
};

/** Whether the House's own sponsors of a House measure are held: the histories of bills name them, the Senate's index does not. */
export const houseSponsorsMissing = (bill: string, ss: Sponsor[]) =>
  bill.toUpperCase().startsWith("H") && !ss.some((s) => s.chamber === "house");

/** A SHOUTED name in reading case; a Mc or Mac keeps its small letter ("McCUNE DAVIS" reads "McCune Davis"). */
const CASED = (s: string) =>
  /[a-z]/.test(s.replace(/\bMa?c(?=\p{Lu})/gu, ""))
    ? s
    : mcCased(s.toLowerCase().replace(/(^|[\s'(-])(\p{L})/gu, (_, pre: string, ch: string) => pre + ch.toUpperCase()));

/** A sponsor's name as a person's: the journal index prints "CREWS, Quantá" and "ABOUD, PAULA", the bill status
 * pages "Proud,Terri" and "Gowan, David M., Sr", which read "Quantá Crews", "Paula Aboud", "Terri Proud" and
 * "David M. Gowan, Sr"; a name already in reading order is kept. */
export function sponsorName(printed: string) {
  const parts = printed
    .replace(/["”]/g, "")
    .split(",")
    .map((x) => x.trim());
  if (parts.length < 2 || parts.length > 3 || !parts[0] || !parts[1]) return printed;
  const [surname, given, suffix] = parts;
  if (suffix !== undefined && !/^(?:Sr|Jr|II|III|IV)\.?$/.test(suffix)) return printed;
  return `${CASED(given)} ${CASED(surname)}${suffix ? `, ${suffix}` : ""}`;
}

/** The Senate index's title taken apart: "income tax brackets; inflation index - Identical to SB 1088; See HB 2083"
 * is the title and the index's note on related bills; "technical correction; transition (now: fire sprinklers;
 * permits)" is the title as introduced and, after a strike-everything amendment, its subject now. */
export function indexTitle(t: string): { title: string; now: string | null; note: string | null } {
  let title = t.trim().replace(/^\.\s*/, "");
  let note: string | null = null;
  const cut = /\s*-\s+(?=(?:See|Identical)\b)/.exec(title);
  if (cut) {
    note = title.slice(cut.index + cut[0].length).trim();
    title = title.slice(0, cut.index).trim();
  } else if (/^(?:See|Identical)\b/.test(title)) {
    note = title;
    title = "";
  }
  let now: string | null = null;
  title = title
    .replace(/\s*\(now:\s*([^)]*)\)\s*/, (_, n: string) => {
      now = n.trim();
      return " ";
    })
    .trim()
    .replace(/[.;,]+$/, "");
  return { title, now, note };
}

/** The words to find other bills on the same subject by: a short title's first clause ("vacation rentals" from
 * "vacation rentals; short-term rentals; restrictions"), lower-cased, where it is one to six plain words; nothing for
 * a bare year or number, a one-letter word, or a title that is all punctuation. The search wants every word. */
export function subjectQuery(title: string | null | undefined): string | null {
  const clause = (title ?? "")
    .split(/[;:(]/)[0]
    .trim()
    .toLowerCase()
    .replace(/[.,]+$/, "");
  const words = clause.split(/\s+/).filter(Boolean);
  if (!words.length || words.length > 6) return null;
  if (!words.some((w) => /[a-z]{2,}/.test(w))) return null;
  return words.join(" ");
}

export type NotePart = string | { bill: string; label: string } | { chapter: string; label: string };

/** The note's text with each bill it names: "See HB's 2104 and 2679; SB's 1109, Ch 16" names HB 2104, HB 2679 and
 * SB 1109, and SB 1109's chapter ("Ch 16", the act it became) is a part of its own, for a link to the act. A note the
 * index cut short ("See HBs 2577 and") says so. */
export function noteParts(note: string): NotePart[] {
  const out: NotePart[] = [];
  let prefix: string | null = null;
  let at = 0;
  const re =
    /\b(HB|SB|HCR|SCR|HCM|SCM|HJR|SJR|HR|SR)(?:'s|s)?\s+(\d{3,4})\b|\bCh\.?\s+(\d{1,4})\b|(?<!Ch\.? )\b(\d{4})\b/g;
  for (const m of note.matchAll(re)) {
    if (m[3]) {
      if (m.index! > at) out.push(note.slice(at, m.index));
      out.push({ chapter: m[3], label: `ch. ${m[3]}` });
      at = m.index! + m[0].length;
      continue;
    }
    const p: string | null = m[1] ?? prefix;
    if (!p) continue;
    prefix = p;
    const n = m[2] ?? m[4];
    if (m.index! > at) out.push(note.slice(at, m.index));
    out.push({ bill: `${p}${n}`, label: `${p} ${n}` });
    at = m.index! + m[0].length;
  }
  if (at < note.length) out.push(note.slice(at));
  // a line the index cut short ("See HBs 2577 and"): the dangling joiner goes, and the bills named stand for the rest
  if (noteCut(note)) {
    const last = out.at(-1);
    if (typeof last === "string") {
      const kept = last.replace(/\s*(?:\band|,)\s*$/, "");
      if (kept) out[out.length - 1] = kept;
      else out.pop();
    }
    if (out.some((p) => typeof p !== "string")) out.push(" and others");
  }
  return out;
}

/** Whether the index's line ends mid-list ("See HBs 2577 and", "See HB 2104,"): its last bills are lost. */
export const noteCut = (note: string) => /(?:\band|,|\b(?:HB|SB)(?:'s|s)?)$/.test(note.trim());

/** "House: prime sponsor Steve Yarbrough; co-sponsor Rick Murphy", each chamber on a line of its own. */
export function SponsorLine({ sponsors }: { sponsors: Sponsor[] }) {
  const who = (s: Sponsor) => {
    const name = sponsorName(s.member ?? s.printed);
    return s.person_id ? <Link to={`/people/${encodeURIComponent(s.person_id)}`}>{name}</Link> : name;
  };
  const list = (ss: Sponsor[]) =>
    ss.map((s, i) => (
      <span key={i}>
        {i > 0 && (i === ss.length - 1 ? " and " : ", ")}
        {who(s)}
      </span>
    ));
  const chambers = [...new Set(sponsors.map((s) => s.chamber ?? "senate"))];
  return (
    <>
      {chambers.map((c) => {
        const ss = sponsors.filter((s) => (s.chamber ?? "senate") === c);
        const prime = ss.filter((s) => s.role === "prime");
        const co = ss.filter((s) => s.role === "cosponsor");
        // named without a role: an introduced bill's "Introduced by" read in builds before 2026-12-04, a bill file, or a
        // senator the Senate journal's index stars beside a House measure (from 2026-12-06)
        const named = ss.filter((s) => s.role === "sponsor");
        return (
          <div key={c}>
            {chamberName(c)}:{" "}
            {prime.length > 0 && (
              <>
                {prime.length === 1 ? "prime sponsor" : "prime sponsors"} {list(prime)}
              </>
            )}
            {prime.length > 0 && co.length > 0 && "; "}
            {co.length > 0 && (
              <>
                {co.length === 1 ? "co-sponsor" : "co-sponsors"} {list(co)}
              </>
            )}
            {(prime.length > 0 || co.length > 0) && named.length > 0 && "; "}
            {named.length > 0 && (
              <>
                {named.length === 1 ? "sponsor" : "sponsors"} {list(named)}{" "}
                <span className="muted small">(the records read here do not say which is prime)</span>
              </>
            )}
          </div>
        );
      })}
      {sponsors.some((s) => s.checks?.length) && <span className="flag">roles in doubt</span>}
    </>
  );
}

/** The short block an act or a veto page shows: the bill's roll calls and sponsors, linked to its page. */
export function BillVotes({ session, bill: given }: { session: string; bill: string }) {
  // a veto page's route keeps the bill as typed ("hb2162"); the block prints it as the journals do
  const bill = given.toUpperCase();
  const votes = useTool("get_floor_votes", { year_or_slug: session, bill });
  const sponsors = useTool("get_sponsors", { year_or_slug: session, bill });
  if (votes.isPending || sponsors.isPending)
    return (
      <section className="card">
        <h2>Floor votes and sponsors</h2>
        <Skeleton label={`Reading the votes on ${billLabel(bill)}…`} shape="table" rows={3} />
      </section>
    );
  // both failed: said, not shown as "nothing held"; one failed: the other is shown, the failure said beside it
  if (votes.error && sponsors.error)
    return (
      <section className="card">
        <h2>Floor votes and sponsors</h2>
        <Failed
          what={`the votes and sponsors of ${billLabel(bill)}`}
          error={votes.error ?? sponsors.error}
          retry={() => {
            if (votes.error) void votes.refetch();
            if (sponsors.error) void sponsors.refetch();
          }}
        />
      </section>
    );
  const vs: Vote[] = votes.data?.result?.floor_votes ?? [];
  const ss: Sponsor[] = sponsors.data?.result?.sponsors ?? [];
  // nothing held (2003-2006 and before 1997 have no roll calls), so an older act says nothing here
  if (!vs.length && !ss.length && !votes.error && !sponsors.error) return null;
  // the votes' OCR warning, and the sponsors' own notes (how their roles were read) where any are shown
  const warn = [
    ...(votes.data?.caveats ?? []).filter((c: any) => c.code === "ocr_text"),
    ...(ss.length ? (sponsors.data?.caveats ?? []).filter((c: any) => c.code !== "not_found") : []),
  ];
  return (
    <section className="card">
      <h2>Floor votes and sponsors</h2>
      {sponsors.error && (
        <p className="small">
          <FailedInline what={`the sponsors of ${billLabel(bill)}`} retry={() => sponsors.refetch()} />
        </p>
      )}
      {votes.error && (
        <p className="small">
          <FailedInline what={`the floor votes on ${billLabel(bill)}`} retry={() => votes.refetch()} />
        </p>
      )}
      {ss.length > 0 && (
        <div>
          <SponsorLine sponsors={ss} />
          {houseSponsorsMissing(bill, ss) && <p className="muted small">No House sponsor of it is held.</p>}
        </div>
      )}
      <Caveats caveats={warn} />
      {vs.length > 0 ? (
        <VoteTable votes={vs} />
      ) : votes.error ? null : (
        <p className="muted">No floor roll call on {billLabel(bill)} is held.</p>
      )}
      <p className="small">
        <Link to={billHref(session, bill)}>
          {vs.length ? `Names on each vote, on the ${billLabel(bill)} page` : `The ${billLabel(bill)} page`}
        </Link>
      </p>
    </section>
  );
}

const sessionYear = (s: Sponsor) => s.year ?? regularSessionYear(s.session_slug);

/** A member's measures across every term, prime or co-sponsor (the journals' histories of bills, 2007 on). */
type Outcome = "law" | "vetoed" | "none";
/** What became of a sponsored measure: an act (its chapter, or a tie to its act), a whole-bill veto, or neither. */
export const sponsorOutcome = (s: Pick<Sponsor, "chapter" | "act_id" | "vetoed">): Outcome =>
  s.chapter || s.act_id ? "law" : s.vetoed ? "vetoed" : "none";

/** "50th-legislature-1st-regular-session" → 50. */
const legislatureOf = (slug: string) => {
  const m = /^(\d+)(?:st|nd|rd|th)-legislature/.exec(slug);
  return m ? Number(m[1]) : null;
};

/** How many of a member's sponsorships are asked for: the tool's cap, above any member's count. */
export const SPONSORS_LIMIT = 3000;

export function PersonSponsors({ id }: { id: string }) {
  const [roleParam, setRole] = useParamState("sponsor", "prime");
  type Role = "prime" | "cosponsor" | "sponsor";
  const asked: Role = roleParam === "cosponsor" || roleParam === "sponsor" ? roleParam : "prime";
  const [outcomeParam, setOutcome] = useParamState("became", "all");
  const outcome = (["law", "vetoed", "none"].includes(outcomeParam) ? outcomeParam : "all") as "all" | Outcome;
  // one legislature at a time (the latest unless the reader picks another), so a long career is not one long list
  const [legislatureParam, setLegislatureParam] = useParamState("legislature", "");
  const legislature: number | "all" | null =
    legislatureParam === "all" ? "all" : Number(legislatureParam) > 0 ? Number(legislatureParam) : null;
  const setLegislature = (l: number | "all") => setLegislatureParam(String(l));
  // a member's whole list (the busiest has about 1,600), not the tool's default 500; the summary asks the same
  const res = useTool("get_sponsors", { person_id: id, limit: SPONSORS_LIMIT });
  if (res.isPending) return <Skeleton label="Reading the measures sponsored…" shape="table" rows={4} />;
  // a failure keeps the section and its anchor, so the page's contents still lead here
  if (res.error)
    return (
      <section className="card" id="sponsored">
        <h2>Measures sponsored</h2>
        <Failed what="the measures sponsored" error={res.error} retry={() => res.refetch()} />
      </section>
    );
  const all: Sponsor[] = res.data.result?.sponsors ?? [];
  if (!all.length) return null;
  const legislatures = [...new Set(all.map((s) => legislatureOf(s.session_slug)).filter((n) => n != null))].toSorted(
    (a, b) => b - a,
  );
  const pick =
    legislature != null && (legislature === "all" || legislatures.includes(legislature))
      ? legislature
      : (legislatures[0] ?? "all");
  const inPick = (s: Sponsor) => pick === "all" || legislatureOf(s.session_slug) === pick;
  const n = (r: string) => all.filter((s) => s.role === r && inPick(s)).length;
  // a legislature of 1999-2006 can hold only sponsors whose role the introduced bill does not print: the role asked
  // for falls back to one the legislature holds, rather than an empty list
  const role: Role = n(asked) ? asked : ((["prime", "cosponsor", "sponsor"] as Role[]).find((r) => n(r)) ?? asked);
  const mine = all.filter((s) => s.role === role && inPick(s));
  const rows = mine.filter((s) => outcome === "all" || sponsorOutcome(s) === outcome);
  const m = (o: Outcome) => mine.filter((s) => sponsorOutcome(s) === o).length;
  return (
    <section className="card" id="sponsored">
      <h2>
        Measures sponsored{" "}
        <span className="muted">
          ({num(all.length)}
          {legislatures.length > 1 ? ` across ${legislatures.length} legislatures` : ""})
        </span>
      </h2>
      <Caveats caveats={res.data.caveats} />
      <div className="filters">
        {legislatures.length > 1 && (
          <label className="small">
            Legislature{" "}
            <select
              value={String(pick)}
              onChange={(e) => setLegislature(e.target.value === "all" ? "all" : Number(e.target.value))}
            >
              {legislatures.map((l) => (
                <option key={l} value={l}>
                  {ordinal(l)} ({l === 1 ? "1912" : 1911 + 2 * l}–{l === 1 ? 1913 : 1912 + 2 * l})
                </option>
              ))}
              <option value="all">Every legislature</option>
            </select>
          </label>
        )}
        <Segmented
          legend="Role"
          name="sponsor-role"
          value={role}
          onChange={setRole}
          options={[
            ["prime", "Prime sponsor", n("prime")],
            ["cosponsor", "Co-sponsor", n("cosponsor")],
            ...(n("sponsor") ? [["sponsor", "Sponsor, role not printed", n("sponsor")] as [Role, string, number]] : []),
          ]}
        />
        <Segmented
          legend="What became of them"
          name="sponsor-outcome"
          value={outcome}
          onChange={setOutcome}
          options={[
            ["all", "All", mine.length],
            ["law", "Became law", m("law")],
            ["vetoed", "Vetoed", m("vetoed")],
            ["none", "No act found", m("none")],
          ]}
        />
      </div>
      <p className="small muted" role="status">
        {pick !== "all" && legislatures.length > 1 && <>In the {ordinal(pick)} Legislature, </>}
        {num(mine.length)} {mine.length === 1 ? "measure" : "measures"} as{" "}
        {role === "prime"
          ? "prime sponsor"
          : role === "cosponsor"
            ? "co-sponsor"
            : "sponsor (the records read here do not say which is prime)"}
        : {num(m("law"))} became law, {num(m("vetoed"))} vetoed, and {num(m("none"))} with no act found (the index may
        not hold one, so these did not all fail).
      </p>
      {rows.length ? (
        <table>
          <thead>
            <tr>
              <th>Bill</th>
              <th>Short title</th>
              <th>Became</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((s, i) => [
              s.session_slug !== rows[i - 1]?.session_slug && (
                <tr key={`${s.session_slug}-head`} className="group-row">
                  <th colSpan={3} scope="colgroup">
                    <Link to={`/sessions/${encodeURIComponent(s.session_slug)}`}>
                      {sessionName({ slug: s.session_slug })}
                    </Link>
                    {sessionYear(s) && <span className="muted"> {sessionYear(s)}</span>}
                  </th>
                </tr>
              ),
              <tr key={i}>
                <td className="nowrap">
                  <Link to={billHref(s.session_slug, s.measure)}>{billLabel(s.measure)}</Link>
                </td>
                <td>
                  {s.title ?? <span className="muted">no title listed</span>}
                  {s.checks?.length ? (
                    <>
                      <span className="flag">role in doubt</span>
                      <Info label="Why this sponsor's role is in doubt" text={s.checks.join("; ")} />
                    </>
                  ) : null}
                </td>
                <td className="nowrap">
                  {s.chapter ? (
                    <Link to={actHref({ session_slug: s.session_slug, chapter: String(s.chapter), year: 0 })}>
                      ch. {s.chapter}
                    </Link>
                  ) : s.act_id ? (
                    // the index ties the sponsorship to its act (act_id) but seldom copies the chapter onto it: the
                    // bill's page names the chapter
                    <Link to={billHref(s.session_slug, s.measure)}>
                      became law<span className="sr-only"> ({billLabel(s.measure)})</span>
                    </Link>
                  ) : s.vetoed ? (
                    <Link to={`/vetoes/${encodeURIComponent(s.session_slug)}/${encodeURIComponent(s.measure)}`}>
                      vetoed<span className="sr-only"> ({billLabel(s.measure)})</span>
                    </Link>
                  ) : (
                    // no act or veto is tied to the sponsorship: the index does not hold one, which is not proof
                    // that the bill failed (a veto is seldom tied yet)
                    <span className="muted">no act found</span>
                  )}
                </td>
              </tr>,
            ])}
          </tbody>
        </table>
      ) : (
        <p className="muted">None listed.</p>
      )}
    </section>
  );
}

type Side = "" | "true" | "false";

/** One person's roll calls across every term, newest first and paged by the server; the votes on the losing side
 * are one switch away, since those are the ones a reader usually looks for. */
/** The years a list of roll calls falls in, oldest first. */
export const spanYears = (votes: Pick<Vote, "date">[]) =>
  [...new Set(votes.map((v) => (v.date ?? "").slice(0, 4)).filter((y) => /^\d{4}$/.test(y)))].toSorted();

/** A bill number as a reader types it ("sb 1227", "SB1227") in the journals' form, or null until it is one. */
export function billQuery(s: string) {
  const m = /^\s*([shSH](?:[bB]|[cC][rR]|[cC][mM]|[jJ][rR]|[rR]))\s*(\d{1,4})\s*$/.exec(s);
  return m ? `${m[1].toUpperCase()}${m[2]}` : null;
}

/** One person's roll calls across every term, newest first and paged by the server; the votes on the losing side
 * are one switch away, since those are the ones a reader usually looks for, and a bill or a year narrows them. */
export function PersonVotes({ id }: { id: string }) {
  const [f, update] = useParamGroup({ votes: "", "votes-from": "0", "votes-bill": "", "votes-year": "" });
  const offset = Math.max(0, Math.floor(Number(f["votes-from"])) || 0);
  const setOffset = (o: number) => update({ "votes-from": String(o) });
  const side: Side = f.votes === "true" || f.votes === "false" ? f.votes : "";
  const bill = billQuery(f["votes-bill"]);
  const year = /^\d{4}$/.test(f["votes-year"]) ? f["votes-year"] : "";
  // the career's counts, whatever the filters say
  // with by_party, the counts say how often the member voted with most of their own party
  const career = useTool("get_floor_votes", { person_id: id, limit: 1, by_party: true, compact: true });
  const res = useTool("get_floor_votes", {
    person_id: id,
    bill: bill ?? undefined,
    year_or_slug: year || undefined,
    with_majority: side || undefined,
    offset: offset || undefined,
  });
  if (career.isPending) return <Skeleton label="Reading the floor votes…" shape="table" rows={6} />;
  if (career.error)
    return (
      <section className="card" id="votes">
        <h2>Floor votes</h2>
        <Failed what="the floor votes" error={career.error} retry={() => career.refetch()} />
      </section>
    );
  const c = career.data?.result?.counts;
  if (!c || !career.data?.result?.total) return null;
  const all = c.yes + c.no + c.not_voting;
  const r = res.data?.result;
  const votes: Vote[] = r?.floor_votes ?? [];
  // the filtered set's own counts, for the switch and its sentence
  const fc = r?.counts ?? c;
  const filtered = !!(bill || year);
  const years: number[] = [];
  if (c.years?.[0]) for (let y = c.years[1]; y >= c.years[0]; y--) years.push(y);
  // a new choice starts at the first page
  const pick = (v: Side) => update({ votes: v, "votes-from": "0" });
  const pager = r && (
    <Pager offset={offset} shown={votes.length} total={r.total} noun="Roll calls" onOffset={setOffset} />
  );
  const filterWords = [bill && `on ${bill.replace(/^([A-Z]+)/, "$1 ")}`, year && `in ${year}`]
    .filter(Boolean)
    .join(" ");
  return (
    <section className="card" id="votes">
      <h2>
        Floor votes <span className="muted">({num(all)})</span>
      </h2>
      <p>
        {num(all)} roll calls{" "}
        {c.years?.[0] && (c.years[0] === c.years[1] ? `in ${c.years[0]}` : `from ${c.years[0]} to ${c.years[1]}`)}:
        voted yes {num(c.yes)} times and no {num(c.no)}
        {c.not_voting ? `, and did not vote on ${num(c.not_voting)}` : ""}. Voted with the side that won{" "}
        {num(c.with_majority)} times and against it {num(c.against_majority)}.
        {withPartyWords(c.with_party) && (
          <>
            {" "}
            {withPartyWords(c.with_party)}
            <Info
              label="How a vote with the party is counted"
              text="A yes or no counts as with the party where it went the way most of the member's own party voted, yes against no, on that session's roster; a vote the party split evenly on counts as neither."
            />
          </>
        )}
      </p>
      {/* the pager says what the "truncated" caveat would */}
      {/* the notes of the roll calls listed (how many do not add up, which journals), not of the one-row count; the
          pager says what the "truncated" note would */}
      <Caveats caveats={res.data?.caveats?.filter((x: any) => x.code !== "truncated")} />
      <div className="filters">
        <label className="small">
          Bill{" "}
          <input
            type="search"
            value={f["votes-bill"]}
            onChange={(e) => update({ "votes-bill": e.target.value, "votes-from": "0" })}
            placeholder="SB 1227"
            size={9}
          />
        </label>
        {years.length > 1 && (
          <label className="small">
            Year{" "}
            <select value={year} onChange={(e) => update({ "votes-year": e.target.value, "votes-from": "0" })}>
              <option value="">Every year</option>
              {years.map((y) => (
                <option key={y} value={y}>
                  {y}
                </option>
              ))}
            </select>
          </label>
        )}
        <Segmented
          legend="Which votes"
          name="with-majority"
          value={side}
          onChange={pick}
          options={[
            ["", "Every vote", fc.yes + fc.no + fc.not_voting],
            ["false", "On the losing side", fc.against_majority],
            ["true", "With the winning side", fc.with_majority],
          ]}
        />
      </div>
      {filtered && r?.counts && (
        <p role="status">
          {fc.yes + fc.no + fc.not_voting === 0
            ? `No roll call ${filterWords}.`
            : `${filterWords.charAt(0).toUpperCase()}${filterWords.slice(1)}: ${num(fc.yes + fc.no + fc.not_voting)} ${fc.yes + fc.no + fc.not_voting === 1 ? "roll call" : "roll calls"}, yes ${num(fc.yes)} and no ${num(fc.no)}${fc.not_voting ? `, not voting ${num(fc.not_voting)}` : ""}.`}
          {bill && !year && spanYears(votes).length > 1 && (
            <>
              {" "}
              A bill's number is used again each session: these are from {spanYears(votes).join(" and ")}, so not one
              bill; choose a year.
            </>
          )}{" "}
          <button
            type="button"
            className="link"
            onClick={() => update({ "votes-bill": "", "votes-year": "", "votes-from": "0" })}
          >
            Every bill and year
          </button>
        </p>
      )}
      {res.isPending ? (
        <Skeleton label="Reading the floor votes…" shape="table" rows={6} />
      ) : res.error ? (
        <Failed what="the floor votes" error={res.error} retry={() => res.refetch()} />
      ) : (
        <>
          {pager}
          {votes.length ? <VoteTable votes={votes} showBill mine /> : <p className="muted">None.</p>}
          {votes.length > PAGE / 4 && pager}
        </>
      )}
    </section>
  );
}
