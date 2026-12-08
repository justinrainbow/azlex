// Who filed to run: the Secretary of State's candidate lists (from 1998: a9769b5, ceb4880, ad6ba2b), write-ins and those who withdrew
// or were removed included, who a canvass often leaves out. Addresses and phones in those files are never stored.
import { WebLink } from "./WebLink.tsx";

import { useState } from "react";
import { Link } from "react-router";
import { useTool } from "../api.ts";
import { candidateName, officeGroup, partyWord } from "./Elections.tsx";
import { Caveats } from "./Envelope.tsx";
import { Failed } from "./Failed.tsx";
import { Skeleton } from "./Skeleton.tsx";

export type Filing = {
  year: number;
  election: string;
  office: string;
  district: number | null;
  party: string | null;
  /** the party as one code (041e8fc3): "Republican" is REP, "None" and "No Party" are NONE; null where the list
   * names no party (a write-in, a misread); absent from an index built before it */
  party_code?: string | null;
  candidate: string;
  kind: string;
  status: string;
  status_date: string | null;
  filed: string | null;
  source_url: string | null;
  person_id: string | null;
};

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "06/29/2006" or "5/8/2014", as the lists print a date, in the page's form ("Jun 29, 2006"); anything else as
 * printed. */
export function filingDate(s: string | null | undefined) {
  const m = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(s?.trim() ?? "");
  if (!m || +m[1] < 1 || +m[1] > 12) return s?.trim() || null;
  return `${MONTHS[+m[1] - 1]} ${+m[2]}, ${m[3]}`;
}

/** What became of a filing, in words: "Withdrew, Jun 29, 2006"; "Removed from the ballot, Jun 17, 2014". */
export function filingStatus(f: Pick<Filing, "status" | "status_date" | "kind">) {
  const when = filingDate(f.status_date);
  const at = when ? `, ${when}` : "";
  switch (f.status) {
    case "withdrawn":
      return `Withdrew${at}`;
    case "withdrawn late":
      return `Withdrew after the deadline${at} (the name stayed on the ballot)`;
    case "removed":
      return `Removed from the ballot${at}`;
    case "deceased":
      return `Died${at}`;
    case "active":
      return f.kind === "write-in" ? "Filed as a write-in" : "Stayed in the race";
    default:
      return `${f.status.charAt(0).toUpperCase()}${f.status.slice(1)}${at}`;
  }
}

/** The party in words, one per party, from its code where the index gives one and knows its name ("None" and "No
 * Party" both "No party"); else as the list prints it. "Write-In" there is the kind of filing, not a party. */
export const partyOf = (f: Pick<Filing, "party"> & Partial<Pick<Filing, "party_code" | "year">>) => {
  const word = f.party_code ? partyWord(f.party_code, f.year) : null;
  if (word && !word.startsWith("Listed as")) return word;
  return !f.party || /^write-?in$/i.test(f.party.trim()) ? "No party" : f.party;
};

const race = (f: Filing) => (f.district != null ? `${f.office}, district ${f.district}` : f.office);
/** The elections a list can be for, in the order they fall in a year, and their names. */
const ELECTIONS: Record<string, string> = {
  ppe: "Presidential preference election",
  special_primary: "Special primary",
  primary: "Primary",
  special_general: "Special general",
  general: "General",
};
const electionRank = (e: string) => {
  const i = Object.keys(ELECTIONS).indexOf(e);
  return i < 0 ? Object.keys(ELECTIONS).length : i;
};
/** "2020 Presidential preference election", "2018 Special primary". */
export const electionWords = (f: Pick<Filing, "year" | "election">) => {
  const name = ELECTIONS[f.election] ?? f.election.replaceAll("_", " ");
  return `${f.year} ${name.charAt(0).toUpperCase()}${name.slice(1)}`;
};

/** Filings, the latest first; with `named`, a column for the candidate, linked where the index ties them to a
 * legislator. */
export function FilingsTable({ rows, named = false }: { rows: Filing[]; named?: boolean }) {
  const sorted = rows.toSorted((a, b) => b.year - a.year || electionRank(a.election) - electionRank(b.election));
  // a list that prints no filing dates (2026's nominations list) would fill the column with "no date"
  const dated = rows.some((f) => filingDate(f.filed));
  return (
    <div className="table-wrap">
      <table className="stack-table">
        {!dated && (
          <caption className="small muted">
            The {rows.length === 1 ? "list this comes from prints" : "lists these come from print"} no filing dates.
          </caption>
        )}
        <thead>
          <tr>
            <th>Election</th>
            {named && <th>Candidate</th>}
            <th>Race</th>
            <th>Party</th>
            {dated && <th>Filed</th>}
            <th>What became of it</th>
          </tr>
        </thead>
        <tbody>
          {sorted.map((f, i) => (
            <tr key={i}>
              <td className="nowrap stack-head">
                {f.source_url ? <WebLink href={f.source_url}>{electionWords(f)}</WebLink> : electionWords(f)}
              </td>
              {named && (
                <td data-label="Candidate">
                  {f.person_id ? (
                    <Link to={`/people/${encodeURIComponent(f.person_id)}`}>{candidateName(f.candidate)}</Link>
                  ) : (
                    candidateName(f.candidate)
                  )}
                </td>
              )}
              <td data-label="Race">{race(f)}</td>
              <td data-label="Party">{partyOf(f)}</td>
              {dated && (
                <td className="nowrap" data-label="Filed">
                  {filingDate(f.filed) ?? <span className="muted">not in the list</span>}
                  {f.kind === "write-in" && <span className="muted small"> as a write-in</span>}
                </td>
              )}
              <td data-label="What became of it">{filingStatus(f)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** A person's own filings, from the name search their page already makes: nothing where the lists hold none. */
export function PersonFilings({ id, name }: { id: string; name: string }) {
  const res = useTool("find_person", { name });
  // a failed call is said, not shown as no filings
  if (res.error)
    return (
      <section className="card" id="filings">
        <h2>Filed to run</h2>
        <Failed what="this person's filings" error={res.error} retry={() => res.refetch()} />
      </section>
    );
  const rows = ((res.data?.result?.filings ?? []) as Filing[]).filter((f) => f.person_id === id);
  if (!rows.length) return null;
  return (
    <section className="card" id="filings">
      <h2>Filed to run</h2>
      <p className="small muted">
        The Secretary of State's lists of who filed to run (from 1998), with write-ins and those who withdrew or were
        removed, whom the canvasses above can leave out. The election links to the list it came from.
      </p>
      <FilingsTable rows={rows} />
    </section>
  );
}

/** "2 filings for State Senator and 6 for State Representative": a year's filings by office, in the lists' order. */
export function filingsByOffice(rows: Pick<Filing, "office">[]) {
  const counts = new Map<string, number>();
  for (const f of rows) counts.set(f.office, (counts.get(f.office) ?? 0) + 1);
  const parts = [...counts].map(([o, k], i) => `${k} ${i === 0 ? (k === 1 ? "filing" : "filings") + " " : ""}for ${o}`);
  return parts.length < 2 ? parts.join("") : `${parts.slice(0, -1).join(", ")} and ${parts.at(-1)}`;
}

/** Who filed to run for a district's seats on the map it holds (get_candidate_filings, 789e903), a year at a time,
 * the newest first: the people a canvass can leave out, and the next election's field before any canvass. */
export function DistrictFilings({
  district,
  group,
  years: [from, to],
}: {
  district: number;
  group: "legislature" | "congress";
  years: [number, number];
}) {
  const res = useTool("get_candidate_filings", { district, limit: 1000 });
  const all = ((res.data?.result ?? []) as Filing[]).filter(
    (f) => officeGroup(f.office) === group && f.year >= from && f.year <= to,
  );
  const years = [...new Set(all.map((f) => f.year))].toSorted((a, b) => b - a);
  const [asked, setYear] = useState<number | null>(null);
  const year = asked != null && years.includes(asked) ? asked : years[0];
  if (res.isPending) return <Skeleton label="Reading who filed to run…" shape="table" rows={4} />;
  if (res.error) return <Failed what="who filed to run" error={res.error} retry={() => res.refetch()} />;
  const rows = all.filter((f) => f.year === year);
  return (
    <section className="card" id="filed">
      <h2>Filed to run</h2>
      {!years.length ? (
        <p className="muted">
          No candidate list held names this district on this map. The lists are held from 1998, but not for 2016.
        </p>
      ) : (
        <>
          <Caveats caveats={res.data?.caveats} inline />
          <div className="filters">
            <label className="small">
              Year{" "}
              <select value={year} onChange={(e) => setYear(Number(e.target.value))}>
                {years.map((y) => (
                  <option key={y} value={y}>
                    {y}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <p>
            In {year}, the Secretary of State's lists hold {filingsByOffice(rows)} in this district, with write-ins and
            those who withdrew or were removed. The election links to the list it came from.
          </p>
          <FilingsTable rows={rows} named />
        </>
      )}
    </section>
  );
}
