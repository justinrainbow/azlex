// A bill's versions as azleg.gov posted them (get_bill_versions): on a bill's page, the versions themselves; on a
// statute's page, the bills whose act head proposed to change it, enacted or not.
import { WebLink } from "./WebLink.tsx";
import { Fragment } from "react";
import { Failed } from "./Failed.tsx";
import { Link } from "react-router";
import { useTool } from "../api.ts";
import { sessionName } from "../format.ts";
import { Caveats } from "./Envelope.tsx";
import { Skeleton } from "./Skeleton.tsx";
import { SectionLink, actHref, lawText, waybackDate } from "./Text.tsx";
import { billLabel } from "./Votes.tsx";

export type Version = {
  session_slug: string;
  year: number;
  bill: string;
  version: string;
  version_name: string | null;
  title: string | null;
  bill_title: string | null;
  act_head: string | null;
  sections_cited: string[];
  url: string | null;
  wayback_url: string | null;
  timestamp: string | null;
  act_id: number | null;
  act_chapter: string | null;
};

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
export const versionName = (v: Pick<Version, "version" | "version_name">) =>
  cap(v.version_name ?? `version ${v.version}`);

export const billHref = (session: string, bill: string) =>
  `/bills/${encodeURIComponent(session)}/${encodeURIComponent(bill)}`;

/** A capture's page on the Wayback Machine, shown as the archive's own page rather than the raw file. */
const captureHref = (v: Version) => v.wayback_url?.replace(/(\/web\/\d+)id_\//, "$1/") ?? v.url ?? undefined;

/** Versions grouped by bill, newest session first; within a bill, in the order posted. */
export function byBill(versions: Version[]) {
  const bills = new Map<string, Version[]>();
  for (const v of versions) {
    const k = `${v.session_slug}|${v.bill}`;
    bills.set(k, [...(bills.get(k) ?? []), v]);
  }
  return [...bills.values()].toSorted(
    (a, b) =>
      b[0].year - a[0].year || b[0].session_slug.localeCompare(a[0].session_slug) || a[0].bill.localeCompare(b[0].bill),
  );
}

/** An act head's subject, the words after "relating to" ("weapons"), lower-cased; null where it names none. */
export const subjectOf = (head: string | null | undefined) =>
  head
    ? (/relating to (.+?)\.?\s*$/is.exec(head)?.[1].trim().toLowerCase().replace(/\s+/g, " ").replace(/^the /, "") ??
      null)
    : null;

/** True where a later version's subject is not the introduced one's: a strike-everything amendment, most often. A
 * change to the sections alone is not one. */
export function subjectChanged(versions: Version[], i: number) {
  const first = subjectOf(versions[0].act_head);
  const now = subjectOf(versions[i].act_head);
  return i > 0 && first != null && now != null && now !== first;
}

/** An act head in sentence case: "Amending sections 8-341 and 13-904, Arizona Revised Statutes; relating to weapons." */
export function actHeadWords(head: string) {
  const s = head === head.toUpperCase() ? head.toLowerCase() : head;
  return cap(s.replace(/arizona revised statutes/gi, "Arizona Revised Statutes").replace(/\barizona\b/g, "Arizona"));
}

function Became({ v }: { v: Version }) {
  if (v.act_chapter)
    return (
      <Link to={actHref({ year: v.year, session_slug: v.session_slug, chapter: v.act_chapter })}>
        Chapter {v.act_chapter}
      </Link>
    );
  return <span className="muted">no act found</span>;
}

/** A bill's page: each version, its act head, the sections it names, and its capture. */
export function BillVersions({ session, bill }: { session: string; bill: string }) {
  const res = useTool("get_bill_versions", { bill, year_or_slug: session });
  if (res.isPending) return <Skeleton label="Reading the bill's versions…" shape="table" rows={3} />;
  if (res.error) return <Failed what="the bill's versions" error={res.error} retry={() => res.refetch()} />;
  // a session asked by its slug keeps that session's versions; a year (an address made from a year's act or veto
  // page) keeps the year's, which the tool already narrowed to
  const versions: Version[] = (res.data.result?.versions ?? []).filter(
    (v: Version) => /^\d{4}$/.test(session) || v.session_slug === session,
  );
  return (
    <section className="card">
      <h2>Versions</h2>
      {versions.length === 0 ? (
        <p className="muted">
          No version of this bill is held. Versions come from the Wayback Machine's captures of azleg.gov, which hold
          most bills from 2003 on and few before.
        </p>
      ) : (
        <>
          <Caveats caveats={res.data.caveats} inline />
          <div className="table-wrap">
            <table className="versions stack-table">
              <caption className="sr-only">The bill's versions as azleg.gov posted them, in order</caption>
              <thead>
                <tr>
                  <th>Version</th>
                  <th>What it does</th>
                  <th>Sections named</th>
                  <th>Captured by the Wayback Machine</th>
                </tr>
              </thead>
              <tbody>
                {versions.map((v, i) => (
                  <tr key={v.version}>
                    <td className="nowrap stack-head">{versionName(v)}</td>
                    <td className="stack-wide" data-label="What it does">
                      {v.act_head ? lawText(actHeadWords(v.act_head)) : <span className="muted">no act head read</span>}
                      {subjectChanged(versions, i) && (
                        <>
                          {" "}
                          <span className="flag">subject changed</span>
                        </>
                      )}
                    </td>
                    <td className="small stack-wide" data-label="Sections named">
                      {v.sections_cited.length
                        ? v.sections_cited.map((s, j) => (
                            // the comma and space stay outside the unbreakable "§ 13-4517", so the list wraps
                            <Fragment key={s}>
                              {j > 0 && ", "}
                              <span className="nowrap">
                                <SectionLink section={s}>§ {s}</SectionLink>
                              </span>
                            </Fragment>
                          ))
                        : "none named"}
                    </td>
                    <td className="nowrap small stack-wide" data-label="Captured by the Wayback Machine">
                      {captureHref(v) ? (
                        <WebLink href={captureHref(v)}>{waybackDate(v.timestamp)}</WebLink>
                      ) : (
                        <span className="muted">no capture</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {/* the explanation is for the mark: a bill whose versions kept their subject does not need it */}
          {versions.some((_, i) => subjectChanged(versions, i)) && (
            <p className="small muted">
              A version marked “subject changed” is about something other than the introduced bill's subject (its
              “relating to”), as a strike-everything amendment is.
            </p>
          )}
        </>
      )}
    </section>
  );
}

/** A statute's page: the bills that proposed to change it, as their versions' act heads name it. */
export function ProposedBy({ section }: { section: string }) {
  const res = useTool("get_bill_versions", { section });
  if (res.isPending) return <Skeleton label="Finding the bills that proposed to change it…" rows={3} />;
  if (res.error) return <Failed what="the bills" error={res.error} retry={() => res.refetch()} />;
  const bills = byBill(res.data.result?.versions ?? []);
  const enacted = bills.filter((b) => b.some((v) => v.act_chapter)).length;
  return (
    <section className="card">
      <h2>Bills that proposed to change it</h2>
      {bills.length === 0 ? (
        <p className="muted">
          No captured bill version names this section. Versions come from the Wayback Machine's captures of azleg.gov,
          mostly 2003 on.
        </p>
      ) : (
        <>
          <p className="small muted">
            {bills.length} {bills.length === 1 ? "bill" : "bills"} named it in a version's act head, {enacted} of them
            linked to the act they became. “No act found” means none is linked: the bill may have died, or passed in a
            form whose act is not joined to it.
          </p>
          <Caveats caveats={res.data.caveats} inline />
          <div className="table-wrap">
            <table className="proposed stack-table">
              <caption className="sr-only">Bills whose versions named this section, newest first</caption>
              <thead>
                <tr>
                  <th>Bill</th>
                  <th>Session</th>
                  <th>Title</th>
                  <th>Versions naming it</th>
                  <th>Became</th>
                </tr>
              </thead>
              <tbody>
                {bills.map((vs) => {
                  const v = vs[0];
                  const act = vs.find((x) => x.act_chapter) ?? v;
                  return (
                    <tr key={`${v.session_slug}|${v.bill}`}>
                      <td className="nowrap stack-head">
                        <Link to={billHref(v.session_slug, v.bill)}>{billLabel(v.bill)}</Link>
                      </td>
                      <td className="small" data-label="Session">
                        <Link to={`/sessions/${encodeURIComponent(v.session_slug)}`}>
                          {sessionName({ slug: v.session_slug })}
                        </Link>
                      </td>
                      <td className="stack-wide" data-label="Title">
                        {v.bill_title ? cap(v.bill_title) : <span className="muted">no title read</span>}
                      </td>
                      <td className="small stack-wide" data-label="Versions naming it">
                        {vs.map(versionName).join(", ")}
                      </td>
                      <td className="nowrap" data-label="Became">
                        <Became v={act} />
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
  );
}
