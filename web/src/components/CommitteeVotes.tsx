// Committee roll calls from the chambers' committee minutes (get_committee_votes): counts, the motion put (its
// `recommendation` is what the motion proposed, not what the committee did) and whether it carried. The minutes reach mostly 1997-2016, through the Wayback Machine; azleg.gov's bill status roll calls
// (1997-2002, 2893032) add each member's vote.
import { WebLink } from "./WebLink.tsx";
import { Fragment } from "react";
import { num } from "../format.ts";
import { Info } from "./Info.tsx";
import { chamberName, voteDate, VoteSides, type Vote } from "./Votes.tsx";

export type CommitteeVote = {
  session_slug: string;
  year: number;
  date?: string;
  chamber: string;
  committee: string;
  bill?: string;
  act_id?: number;
  recommendation?: string;
  outcome?: string;
  ayes?: number;
  nays?: number;
  counts?: string;
  mover?: string;
  nominee?: string;
  office?: string;
  motion?: string;
  notes?: string;
  source_url?: string;
  wayback_url?: string;
  /** each member's vote, where the roll call names them (the bill status pages, 1997-2002) */
  votes?: Vote["votes"];
};

const RECOMMENDATION: Record<string, string> = {
  DP: "Do pass",
  DPA: "Do pass amended",
  "DPA/SE": "Do pass amended, strike everything",
  DNP: "Do not pass",
  "C&P": "Constitutional and in proper form",
  "AMEND C&P": "Constitutional and in proper form, as amended",
  confirm: "Confirm the nominee",
  // the rest from azleg.gov's abbreviations page (/faq/abbreviations); HELD INDEF and DP W/MIN RPT are not on it,
  // so they print as the minutes give them
  PFC: "Proper for consideration",
  PFCA: "Proper for consideration amended",
  CONCUR: "Concurred",
  "NOT CONCUR": "Not concurred",
  "W/D": "Withdrawn",
};

const AFTER: Record<string, string> = { RECON: "on reconsideration", REREF: "rereferred" };

/** A clerk's code in words: "DPA ON RECON" is do pass amended on reconsideration, "DP/PFC" do pass and proper for
 * consideration. A code with any part the page does not define stays as printed. */
export function codeName(code: string): string {
  if (RECOMMENDATION[code]) return RECOMMENDATION[code];
  const on = / ON (RECON|REREF)$/.exec(code);
  if (on) {
    const head = codeName(code.slice(0, on.index));
    return head === code.slice(0, on.index) ? code : `${head}, ${AFTER[on[1]]}`;
  }
  const parts = code.split("/");
  if (parts.length === 2 && RECOMMENDATION[parts[0]] && RECOMMENDATION[parts[1]]) {
    const [a, b] = parts.map((x) => RECOMMENDATION[x]);
    return `${a}; ${b.charAt(0).toLowerCase()}${b.slice(1)}`;
  }
  return code;
}

/** Whether the motion carried: the roll call's outcome, or a bill status page's FAILED, which prints the result
 * where the motion would be (1997-2002). */
export function committeeOutcome(v: Pick<CommitteeVote, "recommendation" | "outcome">) {
  return v.outcome || (v.recommendation === "FAILED" ? "failed" : undefined);
}

/** "Do pass amended" for DPA. A motion that an amendment be adopted is that, whatever recommendation the minutes'
 * reading gave it; a motion with no recommendation (a rules motion) says so. */
export function recommendationName(
  v: Pick<CommitteeVote, "recommendation" | "motion"> & Partial<Pick<CommitteeVote, "outcome" | "notes">>,
) {
  const m = v.motion ?? "";
  const passing = /\brecommendation\b|\bdo pass\b/i.test(m);
  if (/\bamendment\b.*\bbe adopted\b|\badopt the\b.*\bamendment\b/i.test(m) && !passing) return "Adopt an amendment";
  if (!v.recommendation && /\bconstitutional and in proper form\b/i.test(m)) return "Constitutional and in proper form";
  // a bill status page prints FAILED in place of the motion, so the motion itself is not known
  // (builds from 2026-12-06 leave the recommendation empty and the outcome failed on those rows)
  if (v.recommendation === "FAILED") return "Motion not printed";
  if (!v.recommendation && v.outcome === "failed" && (v.notes ?? "").startsWith("azleg.gov's bill status"))
    return "Motion not printed";
  return v.recommendation ? codeName(v.recommendation) : "Other motion";
}

/** The minutes' counts in parts: the House's are ayes-nays-present-absent, the Senate's ayes-nays-not voting. */
export function countParts(v: Pick<CommitteeVote, "chamber" | "counts" | "ayes" | "nays">) {
  const n = (v.counts ?? "").split("-").map(Number);
  const ayes = v.ayes ?? n[0] ?? 0;
  const nays = v.nays ?? n[1] ?? 0;
  const rest: [number, string][] =
    v.chamber === "house"
      ? [
          [n[2] || 0, "present"],
          [n[3] || 0, "absent"],
        ]
      : [[n[2] || 0, "not voting"]];
  return { ayes, nays, rest: rest.filter(([k]) => k > 0) };
}

export function committeeTally(v: CommitteeVote) {
  const { ayes, nays, rest } = countParts(v);
  return [`${num(ayes)} aye`, `${num(nays)} nay`, ...rest.map(([k, w]) => `${num(k)} ${w}`)].join(", ");
}

const BILL = /\b([HS])\.?\s?(?:B|C\.?\s?R|J\.?\s?R|C\.?\s?M|M|R)\.?\s?(\d{4,5})\b/g;

/** Whether a roll call filed under this bill is about it: a motion that names only other bills, or a governor's
 * nominee, was filed under the wrong heading. A motion naming no bill (an amendment) is kept. */
export function aboutBill(v: CommitteeVote, bill: string) {
  if (v.nominee || v.recommendation === "confirm" || /\bconfirmation of\b/i.test(v.motion ?? "")) return false;
  const digits = /\d+/.exec(bill)?.[0];
  const named = [...(v.motion ?? "").matchAll(BILL)].map((m) => m[2]);
  return !named.length || named.includes(digits ?? "");
}

/** Ayes, nays and the rest as one bar, ayes from the left; the words beside it carry the numbers. */
export function VoteBar({ yes, no, rest = 0 }: { yes: number; no: number; rest?: number }) {
  const total = yes + no + rest;
  if (!total) return null;
  const pct = (n: number) => `${(100 * n) / total}%`;
  return (
    <span className="vote-bar" aria-hidden="true">
      <span className="vb-yes" style={{ width: pct(yes) }} />
      <span className="vb-no" style={{ width: pct(no) }} />
    </span>
  );
}

/** A note a reader needs ("the minutes print the motion FAILED by 9-0-0"), sentence-cased. "Under the heading
 * of" only says where the motion sat in the minutes, so it is left out. */
export function readerNote(n?: string) {
  if (!n || /^under the heading of\b/i.test(n)) return null;
  // a bill status roll call's notes (1997-2002): its file, how its committee is named, why it has no date
  const parts = n
    .split("; ")
    // the file is said once, above the table; the committee's printed code sits under its name
    .filter((p) => !p.startsWith("azleg.gov's bill status roll call") && !committeeNote(p) && !fromReport(p))
    .map((p) => (p.startsWith("undated: ") ? `no date found: ${p.slice(9)}` : p));
  if (!parts.length) return null;
  const t = parts.join("; ");
  return t.charAt(0).toUpperCase() + t.slice(1) + (/[.!?]$/.test(t) ? "" : ".");
}

/** Whether a roll call was read from a House committee report's Committee Action table (2023-25, OCR of a scanned
 * page): said once above the table, not on each row. */
export const fromReport = (n?: string | null) => !!n && /\bread from the report's Committee Action table\b/i.test(n);

/**
 * How a bill status roll call (1997-2002) names its committee: "printed as GOV" when the name comes from the
 * minutes filed under that code, "code as printed" when no minutes name it and the code stands as the committee.
 */
export function committeeNote(n?: string) {
  if (!n) return null;
  for (const p of n.split("; ")) {
    const m = /^committee code (\S+), named by /.exec(p);
    if (m) return `printed as ${m[1]}`;
    if (p === "committee by its printed code") return "code as printed";
  }
  return null;
}

/** What a committee roll call's link opens: the minutes' PDF, or a bill status page's roll call. */
export const sourceWords = (url: string) => (/\.pdf$/i.test(url) ? "PDF" : "Roll call page");

/** The minutes' motion, without the page header OCR runs into it ("Committee on Health 4 January 16, 2001"). */
const motionText = (m?: string) => m?.replace(/^Committee on .*?\b\d{4}\s+(?:Page \d+\s+)?/, "");

/** A committee's name as the minutes' index title-cases it ("Public Safety And Human Services"), with its small
 * words lowered ("Public Safety and Human Services"); the first word and a name in other casing are left alone. */
export function committeeTitle(name: string) {
  return name.replace(/(?<=\S )\b(And|Of|On|The|For|To|In|At|By)\b(?= )/g, (w) => w.toLowerCase());
}

export function CommitteeVoteTable({ votes }: { votes: CommitteeVote[] }) {
  return (
    <table className="votes committee-votes stack-table">
      <caption className="sr-only">Committee roll calls on the bill, in the order taken</caption>
      <thead>
        <tr>
          <th>Date</th>
          <th>Committee</th>
          <th>Motion</th>
          <th>Result</th>
          <th className="r">Count</th>
          <th>Source</th>
        </tr>
      </thead>
      <tbody>
        {votes.map((v, i) => {
          const { ayes, nays, rest } = countParts(v);
          const url = v.wayback_url ?? v.source_url;
          const outcome = committeeOutcome(v);
          return (
            <Fragment key={i}>
              <tr className={v.votes ? "has-names" : undefined}>
                <td className="nowrap stack-head">
                  {voteDate(v.date ?? null) ?? <span className="muted">no date</span>}
                </td>
                <td data-label="Committee">
                  {committeeTitle(v.committee)}
                  <div className="small muted">
                    {chamberName(v.chamber)}
                    {committeeNote(v.notes) && `, ${committeeNote(v.notes)}`}
                  </div>
                </td>
                <td data-label="Motion">
                  {recommendationName(v)}
                  {motionText(v.motion) && (
                    <Info label="The motion as the minutes give it" text={motionText(v.motion)} />
                  )}
                  {v.mover && <div className="small muted">moved by {v.mover}</div>}
                </td>
                <td data-label="Result">
                  {outcome ? (
                    <span className={`outcome ${outcome === "failed" ? "failed" : ""}`}>
                      {outcome === "carried" ? "Carried" : outcome === "failed" ? "Failed" : outcome}
                    </span>
                  ) : (
                    <span className="muted">result not read</span>
                  )}
                  {readerNote(v.notes) && <div className="small">{readerNote(v.notes)}</div>}
                </td>
                <td className="nowrap r" data-label="Count" title={committeeTally(v)}>
                  <span className="cv-count">
                    {num(ayes)}–{num(nays)}
                  </span>
                  <VoteBar yes={ayes} no={nays} rest={rest.reduce((s, [k]) => s + k, 0)} />
                </td>
                <td className="nowrap" data-label="Source">
                  {url && (
                    <WebLink href={url}>
                      {sourceWords(url)}
                      {/* every row's link says "PDF": the committee and day tell them apart for a screen reader */}
                      <span className="sr-only">
                        {" "}
                        ({committeeTitle(v.committee)}
                        {v.date ? `, ${voteDate(v.date)}` : ""}; opens in a new tab)
                      </span>
                    </WebLink>
                  )}
                </td>
              </tr>
              {v.votes && (
                <tr className="cv-names">
                  <td colSpan={6}>
                    <details>
                      <summary>How each member voted</summary>
                      <VoteSides
                        votes={v.votes}
                        of={`${committeeTitle(v.committee)}, ${voteDate(v.date ?? null) ?? "no date"}`}
                      />
                    </details>
                  </td>
                </tr>
              )}
            </Fragment>
          );
        })}
      </tbody>
    </table>
  );
}
