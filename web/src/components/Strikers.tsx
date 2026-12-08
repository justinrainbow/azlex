// A session's strike-everything amendments (get_amendments with strike_everything): each puts a new bill in place of
// everything after a bill's enacting clause, often on another subject, under the bill's old number. What each puts in
// is read from its own text: the staff's explanation where there is one (2024 on), else the first statute heading or
// the new session law's first heading. Adopted is not enacted.
import { Link } from "react-router";
import { useTool } from "../api.ts";
import { num } from "../format.ts";
import {
  type Amendment,
  type AmendmentHead,
  type RosterMember,
  amendmentHead,
  amendmentWords,
  hasAmendments,
  amendmentSponsorId,
  strikerSubject,
  titleCase,
} from "./Amendments.tsx";

// the subject readers live beside the other text readers; the tests and the bill page reach them from either module
export { strikerSubject, trimHeading } from "./Amendments.tsx";
import { billHref } from "./BillVersions.tsx";
import { Caveats } from "./Envelope.tsx";
import { Failed } from "./Failed.tsx";
import { Skeleton } from "./Skeleton.tsx";
import { Segmented } from "./Segmented.tsx";
import { SectionLink, actHref } from "./Text.tsx";
import { billLabel } from "./Votes.tsx";
import { useParamState } from "../urlState.ts";

/** Rows in the order of the bills' numbers, the House's amendment before the Senate's where a bill had both. */
const CHAMBER_ORDER: Record<string, number> = { house: 0, senate: 1 };
export const byBill = (a: Amendment, b: Amendment) =>
  a.bill.localeCompare(b.bill, undefined, { numeric: true }) ||
  (CHAMBER_ORDER[a.chamber ?? ""] ?? 2) - (CHAMBER_ORDER[b.chamber ?? ""] ?? 2);

/** Who adopted it, from the amendment's words with "amendment" left out, since every row is one: "Senate Health
 * committee", "House floor, by Biggs", "Senate, filed as RAM", "House". */
export const adoptedBy = (a: Amendment, head: AmendmentHead | null) =>
  amendmentWords(a, head)
    .replace(/ strike-everything/, "")
    .replace(/ committee amendment$/, " committee")
    .replace(/ floor amendment by /, " floor, by ")
    .replace(/ amendment filed as /, ", filed as ")
    .replace(/ amendment$/, "");

const HEAD_CHARS = 1500;

type Status = "adopted" | "proposed";
const STATUSES = [
  ["adopted", "Adopted"],
  ["proposed", "Proposed"],
] as const;

/** The tab's opening sentence: how many strikers of the status, on how many bills, how many linked to an act. */
export function strikerWords(status: Status, rows: number, bills: number, enacted: number) {
  const verb =
    status === "adopted" ? (rows === 1 ? "was adopted" : "were adopted") : rows === 1 ? "was offered" : "were offered";
  const what = `${num(rows)} strike-everything ${rows === 1 ? "amendment" : "amendments"} ${verb} this session, on ${bills === 1 ? "one bill" : `${num(bills)} bills`}`;
  const acts = `${num(enacted)} of which ${enacted === 1 ? "is" : "are"} linked to the act ${enacted === 1 ? "it" : "they"} became`;
  return `${what}, ${acts}.`;
}

/** "House floor, by Biggs" with the surname linked to the person where one member of the chamber carries it. */
function ByWords({ a, head, members }: { a: Amendment; head: AmendmentHead | null; members?: RosterMember[] }) {
  const words = adoptedBy(a, head);
  const name = head?.sponsor ?? (a.floor_sponsor ? titleCase(a.floor_sponsor) : null);
  const id = name && words.endsWith(`, by ${name}`) ? amendmentSponsorId(a, head, name, members) : null;
  if (!id) return <>{words}</>;
  return (
    <>
      {words.slice(0, -name!.length)}
      <Link to={`/people/${encodeURIComponent(id)}`}>{name}</Link>
    </>
  );
}

export function Strikers({ slug, members }: { slug: string; members?: RosterMember[] }) {
  const held = hasAmendments(slug);
  // the adopted ones by default: the tab says who adopted each; the proposed ones (offered, not posted as adopted,
  // 2,992 of them) on request, each with who offered it
  const [statusParam, setStatus] = useParamState("strikers", "adopted");
  const status: Status = statusParam === "proposed" ? "proposed" : "adopted";
  const res = useTool(
    "get_amendments",
    { year_or_slug: slug, strike_everything: true, text: true, max_chars: HEAD_CHARS, limit: 500, status },
    { enabled: held },
  );
  if (!held)
    return (
      <section className="card">
        <p className="muted">
          azleg.gov posted adopted amendments from 1997 on (the 43rd Legislature), so none is held for this session.
        </p>
      </section>
    );
  const control = (
    <div className="filters">
      <Segmented legend="Which strikers" name="strikers" value={status} options={STATUSES} onChange={setStatus} />
    </div>
  );
  if (res.isPending)
    return (
      <>
        {control}
        <Skeleton label="Reading the strike-everything amendments…" shape="table" rows={4} />
      </>
    );
  if (res.error)
    return <Failed what="the strike-everything amendments" error={res.error} retry={() => res.refetch()} />;
  const rows: Amendment[] = (res.data.result ?? []).toSorted(byBill);
  const bills = new Set(rows.map((a) => a.bill)).size;
  const enacted = new Set(rows.filter((a) => a.act_id).map((a) => a.bill)).size;
  const who = status === "adopted" ? "Adopted by" : "Offered by";
  return (
    <>
      <Caveats caveats={(res.data.caveats ?? []).filter((c: { code: string }) => !["not_found"].includes(c.code))} />
      {control}
      <section className="card">
        {rows.length === 0 ? (
          <p className="muted">
            No strike-everything amendment {status === "adopted" ? "adopted" : "offered"} this session is held.
            azleg.gov posts amendments from 1997 on; one the Wayback Machine did not capture, or a scanned file with no
            text, is missing.
          </p>
        ) : (
          <>
            {/* the sentence changes with the Adopted / Proposed control, so a screen reader hears the new count */}
            <p className="small muted" role="status">
              {strikerWords(status, rows.length, bills, enacted)} A striker puts a new bill in place of everything after
              a bill's enacting clause, often on another subject, under the bill's old number
              {status === "adopted"
                ? "; the committee's name says who adopted it. Adopted is not enacted."
                : "; these were offered in committee or on the floor and are not among those azleg.gov posted as adopted. The bill may have become law without them."}{" "}
              The bill's page holds the amendment's text.
            </p>
            <div className="table-wrap">
              <table className="strikers stack-table">
                <caption className="sr-only">
                  Strike-everything amendments {status === "adopted" ? "adopted" : "offered"} this session, by bill
                </caption>
                <thead>
                  <tr>
                    <th>Bill</th>
                    <th>{who}</th>
                    <th>What it puts in</th>
                    <th>Became</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((a, i) => {
                    const head = a.text ? amendmentHead(a.text, a.year) : null;
                    const subject = strikerSubject(a.text);
                    return (
                      <tr key={i}>
                        <td className="nowrap stack-head">
                          <Link to={billHref(a.session_slug, a.bill)}>{billLabel(a.bill)}</Link>
                        </td>
                        <td className="small stack-wide" data-label={who}>
                          <ByWords a={a} head={head} members={members} />
                          {head?.reference && <span className="muted">, to {head.reference}</span>}
                        </td>
                        <td className="stack-wide" data-label="What it puts in">
                          {head?.explanation.length ? (
                            head.explanation.join(" ")
                          ) : subject ? (
                            <>
                              {subject.section && (
                                <>
                                  <SectionLink section={subject.section}>§ {subject.section}</SectionLink>,{" "}
                                </>
                              )}
                              {subject.heading}
                            </>
                          ) : a.cites.length ? (
                            <span className="muted">
                              names § {a.cites.slice(0, 3).join(", § ")}
                              {a.cites.length > 3 && ` and ${num(a.cites.length - 3)} more`}
                            </span>
                          ) : (
                            <span className="muted">no text held</span>
                          )}
                        </td>
                        <td className="nowrap" data-label="Became">
                          {a.act_id ? (
                            <Link to={actHref({ year: a.year, session_slug: a.session_slug, bill: a.bill })}>
                              the act it became
                            </Link>
                          ) : (
                            <span className="muted">no act found</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>
    </>
  );
}
