// A person's record across sessions, and who held each statewide office.
import { useState } from "react";
import { FilingsTable, type Filing } from "../components/Filings.tsx";
import { Failed } from "../components/Failed.tsx";
import { Link, useSearchParams } from "react-router";
import { useTool, useBuild } from "../api.ts";
import { Entry } from "../components/Entry.tsx";
import { EnvelopeView } from "../components/Envelope.tsx";
import { messageTitle } from "../components/Text.tsx";
import { RacesTable, type Candidate } from "../components/Elections.tsx";
import { memberParty } from "../components/Hemicycle.tsx";
import { num, sessionName, latestRegularSession, regularSessionYear } from "../format.ts";
import { SeatsTable } from "../components/Seats.tsx";
import { chamberName } from "../components/Votes.tsx";
import { Skeleton } from "../components/Skeleton.tsx";

const OFFICES = [
  "Governor",
  "Secretary of State",
  "Attorney General",
  "Treasurer",
  "Superintendent",
  "Mine Inspector",
  "Corporation Commissioner",
  "Supreme Court",
  "Congress",
];

export function People() {
  const [params, setParams] = useSearchParams();
  const name = params.get("name") ?? "";
  const office = params.get("office") ?? "";
  const [draft, setDraft] = useState(name);
  // what the index holds of people, for the page's opening before a name or office is asked
  const cov = useTool("coverage", {});
  const officeButtons = (
    <div className="tabs" role="group" aria-labelledby="who-held">
      <span className="muted small" id="who-held">
        Who held:
      </span>
      {OFFICES.map((o) => (
        <button
          key={o}
          type="button"
          aria-pressed={office === o}
          className={office === o ? "on" : ""}
          onClick={() => setParams({ office: o })}
        >
          {o}
        </button>
      ))}
    </div>
  );
  const held = cov.data?.result?.people;
  return (
    <div>
      {/* the name searched, or the office chosen, sits in the heading, so the tab is named for it */}
      {name || office ? (
        <h1>
          People
          {name ? <span className="heading"> “{name}”</span> : <span className="heading">: {office}</span>}
        </h1>
      ) : (
        <Entry
          title="People"
          finding={
            held
              ? `${num(held.member_rows)} legislators' terms from ${num(held.sessions_with_rosters)} sessions' rosters, with the officials of ${num(held.sessions_with_officials)} sessions and the committees of ${num(held.sessions_with_committees)}.`
              : null
          }
          vitals={
            held
              ? [
                  { label: "Legislators' terms", value: num(held.member_rows) },
                  { label: "Sessions with rosters", value: num(held.sessions_with_rosters) },
                  { label: "With officials", value: num(held.sessions_with_officials) },
                  { label: "With committees", value: num(held.sessions_with_committees) },
                ]
              : undefined
          }
        />
      )}
      <form
        className="filters"
        onSubmit={(e) => {
          e.preventDefault();
          if (draft.trim()) setParams({ name: draft.trim() });
        }}
      >
        <input
          type="search"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="A legislator's or official's name"
          aria-label="Name"
        />
        <button type="submit">Find</button>
      </form>
      {/* the office buttons answer a different question from the name search: once a name is asked, they fold away */}
      {name ? (
        <details className="who-held">
          <summary>Who held an office</summary>
          {officeButtons}
        </details>
      ) : (
        officeButtons
      )}
      {name && <Person name={name} />}
      {office && !name && <Office office={office} />}
      {!name && !office && (
        <>
          <p className="muted">
            Names are matched as printed and read by OCR; try a surname alone if a full name finds nothing.
          </p>
          <CurrentMembers />
        </>
      )}
    </div>
  );
}

/** A way in without a name: the newest session's roster, with its members and officials. */
function CurrentMembers() {
  const { data: b } = useBuild();
  const slug = latestRegularSession(b?.manifest);
  if (!slug) return null;
  const year = regularSessionYear(slug);
  return (
    <p>
      Or start from the roster:{" "}
      <Link to={`/sessions/${encodeURIComponent(slug)}?tab=members`}>
        the members of the {sessionName({ slug })}
        {year ? ` (${year})` : ""}
      </Link>
      , each with a page of their seats, votes and sponsorships.
    </p>
  );
}

/** A name close to one that matched nothing (find_person's near). */
export type Near = {
  person_id: string | null;
  name: string;
  kind: "legislator" | "official";
  chambers?: string[];
  office?: string;
  first_year: number | null;
  last_year: number | null;
};

/** "the House and Senate, 1983–1990" or "Secretary of State, 1991": where and when a near name served. */
export function nearServed(n: Near): string {
  const years =
    n.first_year == null
      ? ""
      : n.last_year && n.last_year !== n.first_year
        ? `${n.first_year}–${n.last_year}`
        : `${n.first_year}`;
  const where =
    n.kind === "official"
      ? (n.office ?? "an official")
      : `the ${(n.chambers ?? []).map((c) => chamberName(c)).join(" and ") || "Legislature"}`;
  return years ? `${where}, ${years}` : where;
}

function nearWords(n: Near) {
  return (
    <>
      {n.person_id ? <Link to={`/people/${encodeURIComponent(n.person_id)}`}>{n.name}</Link> : n.name}
      <span className="muted small"> {nearServed(n)}</span>
    </>
  );
}

function Person({ name }: { name: string }) {
  // where nothing matches, the people whose surname is one letter from a word of the name or inside it (opt-in)
  const res = useTool("find_person", { name, near: true });
  if (res.isPending) return <Skeleton label={`Looking for ${name}…`} shape="table" />;
  if (res.error) return <Failed what={`the people named ${name}`} error={res.error} retry={() => res.refetch()} />;
  const r = res.data.result;
  // the most recent first: a reader looking a name up most often means a member sitting now or lately
  const persons: any[] = (r?.persons ?? []).toSorted(
    (a: any, b: any) => (b.last_year ?? 0) - (a.last_year ?? 0) || (b.first_year ?? 0) - (a.first_year ?? 0),
  );
  const members: any[] = r?.members ?? [];
  const officials: any[] = r?.officials ?? [];
  const committees: any[] = r?.committees ?? [];
  // every statewide, legislative or congressional race the name ran in, won or lost (3f11ca4)
  const candidacies: Candidate[] = r?.candidacies ?? [];
  // who filed to run, wrote in, withdrew or was removed (from 1998: a9769b5, ceb4880, ad6ba2b)
  const filings: Filing[] = r?.filings ?? [];
  const unlinked = committees.filter((c) => !c.person_id);
  // an index built before persons were linked has none: then the roster entries are the answer
  const entries = (
    <table>
      <thead>
        <tr>
          <th>Year</th>
          <th>Session</th>
          <th>Name as printed</th>
          <th>Chamber</th>
          <th className="r">District</th>
          <th>Party</th>
          <th>Home</th>
          <th>Role</th>
        </tr>
      </thead>
      <tbody>
        {members.map((m: any, i: number) => (
          <tr key={i}>
            <td>{m.year}</td>
            <td className="small">
              <Link to={`/sessions/${encodeURIComponent(m.session_slug)}`}>
                {sessionName({ slug: m.session_slug })}
              </Link>
            </td>
            <td>{m.name_printed ?? m.name}</td>
            <td>{chamberName(m.chamber)}</td>
            <td className="r">{m.district ?? <span className="muted">not listed</span>}</td>
            <td>{memberParty(m.party)}</td>
            <td>{m.home ?? <span className="muted">not listed</span>}</td>
            <td className="small">{m.role ?? ""}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
  const asked = `“${name}”`;
  const nothing =
    !persons.length &&
    !members.length &&
    !candidacies.length &&
    !filings.length &&
    !officials.length &&
    !committees.length &&
    !r?.governor_messages?.length;
  // the note on the rosters' gaps explains a legislator missing from them, so it stays only where one may be
  // the near names' note is said in the page's own words beside them
  const near: Near[] = nothing ? (r?.near ?? []) : [];
  const caveats = res.data.caveats.filter((c) => !(c.code === "ambiguous" && c.text.startsWith("Nothing matches")));
  const env = {
    ...res.data,
    caveats: members.length ? caveats : caveats.filter((c) => !c.text.startsWith("No roster is printed")),
  };
  // what the name found, in one sentence a screen reader hears when the results change in place
  const found = [
    [persons.length, "person", "people"],
    [members.length, "roster entry", "roster entries"],
    [officials.length, "official", "officials"],
    [committees.length, "committee seat", "committee seats"],
    [candidacies.length, "candidacy", "candidacies"],
    [filings.length, "filing", "filings"],
    [r?.governor_messages?.length ?? 0, "governor's message", "governor's messages"],
  ]
    .filter(([n]) => (n as number) > 0)
    .map(([n, one, many]) => `${num(n as number)} ${n === 1 ? one : many}`);
  return (
    <EnvelopeView env={env}>
      {nothing ? (
        <>
          <p className="lede" role="status">
            No one named {asked} is in the rosters, the lists of officials or the election results.{" "}
            {near.length
              ? "These names are close to it: a surname one letter from a word of it, or held within one. Each is a guess."
              : "Try the surname alone, or a shorter part of it: a name read from a scan may be misspelled."}
          </p>
          {near.length > 0 && (
            <ul className="plain">
              {near.map((n, i) => (
                <li key={`${n.person_id ?? n.name}-${i}`}>{nearWords(n)}</li>
              ))}
            </ul>
          )}
        </>
      ) : (
        <p className="sr-only" role="status">
          Found for {asked}: {found.join(", ")}.
        </p>
      )}
      {persons.length > 0 ? (
        <>
          <p className="lede">
            {persons.length === 1 ? "One legislator" : `${num(persons.length)} legislators`} named {asked}
            {r.summary?.first_year && (
              <>
                , {r.summary.first_year}–{r.summary.last_year}
              </>
            )}
            {persons.length > 1 && ", the most recent first"}.
          </p>
          <section className="card">
            <h2>Legislators</h2>
            <ul className="plain person-list">
              {persons.map((p) => {
                const rows = members.filter((m) => m.person_id === p.person_id);
                const chambers = [...new Set(rows.map((m) => (m.chamber === "senate" ? "Senate" : "House")))];
                // the index's own list, OCR misreadings folded into the place they nearly spell (81ebea5); the rows'
                // homes only where an older index gives none
                const homes: string[] = p.homes ?? [...new Set(rows.map((m) => m.home).filter(Boolean))];
                const offices = officials.filter((o) => o.person_id && o.person_id === p.person_id);
                const seats = committees.filter((c) => c.person_id === p.person_id).length;
                return (
                  <li key={p.person_id}>
                    <Link to={`/people/${encodeURIComponent(p.person_id)}`}>{p.name}</Link>{" "}
                    <span className="muted">
                      {chambers.join(" and ")}{" "}
                      {p.first_year === p.last_year ? p.first_year : `${p.first_year}–${p.last_year}`},{" "}
                      {p.legislatures === 1 ? "one legislature" : `${num(p.legislatures)} legislatures`}
                      {homes.length > 0 && `, of ${homes.join(" and ")}`}
                      {seats > 0 && `, ${seats === 1 ? "one committee seat" : `${num(seats)} committee seats`}`}
                    </span>
                    {offices.length > 0 && (
                      <span className="small">
                        {" "}
                        Also {[...new Set(offices.map((o) => o.office))].join(", ")} {offices[0].year}
                        {offices[offices.length - 1].year !== offices[0].year && `–${offices[offices.length - 1].year}`}
                        .
                      </span>
                    )}
                  </li>
                );
              })}
            </ul>
            {members.some((m) => !m.person_id) && (
              <p className="muted small">Some roster entries below are not yet joined to a legislator.</p>
            )}
          </section>
          <details className="card">
            <summary>Every roster entry ({num(members.length)} sessions)</summary>
            {entries}
          </details>
        </>
      ) : members.length === 0 && candidacies.length > 0 ? (
        // a name that never sat: a candidate who lost, or ran only for an office the rosters do not list
        <p className="lede">
          No legislator named {asked} is in the rosters, but the name ran in {candidaciesWords(r.summary, candidacies)}.
        </p>
      ) : (
        members.length > 0 && (
          <>
            <p className="lede">
              Seen as a legislator in {num(r.summary.sessions_as_member)} sessions, {r.summary.first_year}–
              {r.summary.last_year}.
            </p>
            <section className="card">
              <h2>In the legislature</h2>
              {entries}
            </section>
          </>
        )
      )}
      {candidacies.length > 0 && (
        <section className="card">
          <h2>On the ballot</h2>
          <p className="small muted">
            Every race the name ran in on the Secretary of State's canvasses held (from 1978, earlier years in part),
            won or lost
            {candidacies.some((c) => c.person_id) ? "; a candidate tied to a legislator links to their page" : ""}.
          </p>
          <RacesTable rows={candidacies} named />
        </section>
      )}
      {filings.length > 0 && (
        <section className="card">
          <h2>Filed to run</h2>
          <p className="small muted">
            The Secretary of State's lists of who filed to run (from 1998), with write-ins and those who withdrew or
            were removed, whom a canvass can leave out
            {filings.some((f) => f.person_id) ? "; a candidate tied to a legislator links to their page" : ""}. The
            election links to the list it came from.
          </p>
          <FilingsTable rows={filings} named />
        </section>
      )}
      {officials.length > 0 && (
        <section className="card">
          <h2>Offices</h2>
          <table className="stack-table">
            <thead>
              <tr>
                <th>Office</th>
                <th>Body</th>
                <th>Years</th>
                <th>Name as printed</th>
              </tr>
            </thead>
            <tbody>
              {officeRuns(r.officials).map((o) => (
                <tr key={o.key}>
                  <td className="stack-head">{o.office}</td>
                  <td className="muted" data-label="Body">
                    {o.body}
                  </td>
                  <td data-label="Years">
                    {o.runs.map((run, k) => (
                      <span key={run.first}>
                        {k > 0 && ", "}
                        <Link to={`/sessions/${encodeURIComponent(run.slug)}`}>
                          {run.first === run.last ? run.first : `${run.first}–${run.last}`}
                        </Link>
                      </span>
                    ))}
                  </td>
                  <td data-label="Name as printed">{o.name}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
      {committees.length > 0 &&
        (persons.length > 0 ? (
          // seats tied to a legislator are counted on their line above and listed on their page
          unlinked.length > 0 && (
            <details className="card">
              <summary>
                {unlinked.length < committees.length ? "Committee seats not tied to a legislator" : "Committee seats"} (
                {num(unlinked.length)})
              </summary>
              <SeatsTable seats={unlinked} />
            </details>
          )
        ) : (
          <section className="card">
            <h2>Committees</h2>
            <SeatsTable seats={committees} />
          </section>
        ))}
      {r?.governor_messages?.length > 0 && (
        <section className="card">
          <h2>Governor's messages</h2>
          <ul className="results compact">
            {r.governor_messages.map((m: any, i: number) => (
              <li key={i}>
                <Link to={`/messages/${encodeURIComponent(m.session_slug)}`}>
                  {m.year}: {messageTitle(m.title)}
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </EnvelopeView>
  );
}

/** "6 races from 2010 to 2018, winning 2 primaries", from find_person's summary. */
export function candidaciesWords(
  summary: { primaries_won?: number; generals_won?: number } | undefined,
  rows: { election_year: number }[],
) {
  const years = rows.map((c) => c.election_year);
  const from = Math.min(...years);
  const to = Math.max(...years);
  const span = from === to ? `in ${from}` : `from ${from} to ${to}`;
  const won = [
    summary?.generals_won ? `${summary.generals_won} ${summary.generals_won === 1 ? "general" : "generals"}` : null,
    summary?.primaries_won ? `${summary.primaries_won} ${summary.primaries_won === 1 ? "primary" : "primaries"}` : null,
  ].filter(Boolean);
  return `${rows.length} ${rows.length === 1 ? "race" : "races"} ${span}${won.length ? `, winning ${won.join(" and ")}` : ""}`;
}

/** The officials lists' rows, one per year, as one row per office and name with its years in runs ("1965–1968,
 * 1993"), each run linked to its first session. */
export function officeRuns(
  rows: { year: number; session_slug: string; body?: string; office: string; name?: string; name_printed?: string }[],
) {
  const by = new Map<string, { key: string; office: string; body: string; name: string; years: Map<number, string> }>();
  for (const o of rows) {
    const name = o.name_printed ?? o.name ?? "";
    const key = `${o.body}|${o.office}|${name}`;
    const g = by.get(key) ?? { key, office: o.office, body: o.body ?? "", name, years: new Map() };
    if (!g.years.has(o.year)) g.years.set(o.year, o.session_slug);
    by.set(key, g);
  }
  return [...by.values()]
    .map((g) => {
      const years = [...g.years.keys()].toSorted((a, b) => a - b);
      const runs: { first: number; last: number; slug: string }[] = [];
      for (const y of years) {
        const last = runs[runs.length - 1];
        if (last && y - last.last <= 1) last.last = y;
        else runs.push({ first: y, last: y, slug: g.years.get(y)! });
      }
      return { key: g.key, office: g.office, body: g.body, name: g.name, runs };
    })
    .toSorted((a, b) => a.runs[0].first - b.runs[0].first);
}

const EVIDENCE: Record<string, string> = {
  signature: "acts signed",
  "officials list": "the officials list",
  "governor's message (heading)": "messages",
  "governor's message (signature)": "messages",
};

/** "Acts signed and messages (11 citations)": where the Session Laws show a holder in office (acts signed, the
 * volume's list of state officials, the governor's messages),
 * from get_officeholders' evidence (one row per session) and evidence_count (every page). */
export function evidenceWords(h: { evidence?: { source: string }[] | null; evidence_count?: number | null }) {
  const kinds = [...new Set((h.evidence ?? []).map((e) => EVIDENCE[e.source] ?? e.source))];
  if (!kinds.length) return "";
  const list = kinds.length > 1 ? `${kinds.slice(0, -1).join(", ")} and ${kinds.at(-1)}` : kinds[0];
  const n = h.evidence_count ?? h.evidence?.length ?? 0;
  const count = n > 1 ? ` (${num(n)} citations)` : "";
  return `${list[0].toUpperCase()}${list.slice(1)}${count}`;
}

function Office({ office }: { office: string }) {
  const res = useTool("get_officeholders", { office });
  if (res.isPending) return <Skeleton label={`Reading who held ${office}…`} shape="table" />;
  if (res.error) return <Failed what={`who held ${office}`} error={res.error} retry={() => res.refetch()} />;
  const r = res.data.result;
  return (
    <EnvelopeView env={res.data}>
      {r?.holders?.length > 0 && (
        <section className="card">
          <h2>{r.office}</h2>
          <table className="stack-table">
            <caption className="sr-only">Who held the office of {office}, in the order first seen</caption>
            <thead>
              <tr>
                <th>Name</th>
                <th>Seen</th>
                <th className="r">Sessions</th>
                <th>Known from</th>
                <th>Also printed as</th>
                <th>Notes</th>
              </tr>
            </thead>
            <tbody>
              {r.holders.map((h: any, i: number) => (
                <tr key={i}>
                  <td className="stack-head">
                    <Link
                      to={
                        h.person_id
                          ? `/people/${encodeURIComponent(h.person_id)}`
                          : `/people?name=${encodeURIComponent(h.name)}`
                      }
                    >
                      {h.name}
                    </Link>
                  </td>
                  <td className="nowrap" data-label="Seen">
                    {h.first_year}
                    {h.last_year !== h.first_year && <>–{h.last_year}</>}
                  </td>
                  <td className="r" data-label="Sessions">
                    {num(h.sessions?.length)}
                  </td>
                  <td className="small stack-wide" data-label="Known from">
                    {evidenceWords(h)}
                  </td>
                  {/* an empty cell has no label on a phone, so a holder printed one way only shows no blank field */}
                  {h.variants?.length ? (
                    <td className="small muted stack-wide" data-label="Also printed as">
                      {h.variants.join("; ")}
                    </td>
                  ) : (
                    <td className="small muted stack-hide" />
                  )}
                  {h.partial_term || h.note ? (
                    <td className="small stack-wide" data-label="Notes">
                      {h.partial_term && <span className="flag">partial term (inferred)</span>}
                      {h.note}
                    </td>
                  ) : (
                    <td className="small stack-hide" />
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </EnvelopeView>
  );
}
