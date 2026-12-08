// The districts of the 2022-2030 map: a list of every legislative or congressional district, and one district's
// page (its outline, members, counties, and the Independent Redistricting Commission's figures).
import { Fragment, useState } from "react";
import { Failed } from "../components/Failed.tsx";
import { Link, useParams, useSearchParams } from "react-router";
import { type Caveat, useTool } from "../api.ts";
import { Caveats } from "../components/Envelope.tsx";
import { Entry } from "../components/Entry.tsx";
import { RaceTable, groupRaces, officeGroup, type Candidate } from "../components/Elections.tsx";
import {
  GROUPS,
  KIND_NAME,
  LeanBar,
  MAPS,
  Outline,
  RACES,
  countyWords,
  deviationWords,
  districtHref,
  electionYear,
  leanWords,
  mapOf,
  onCurrentMap,
  pct,
  recounted,
  sittingYear,
  type District,
  type DistrictKind,
} from "../components/District.tsx";
import { partyName } from "../components/Hemicycle.tsx";
import { DistrictFilings } from "../components/Filings.tsx";
import { Skeleton } from "../components/Skeleton.tsx";
import { TabPanel, Tabs, useTabsId } from "../components/Tabs.tsx";
import { chamberName } from "../components/Votes.tsx";
import { num, ordinal, sessionName } from "../format.ts";
import { memberNote } from "./Session.tsx";

type Member = {
  chamber: string;
  name: string;
  party?: string | null;
  district?: number | null;
  role?: string | null;
  person_id?: string;
  note?: string | null;
  partial_term?: { left_mid_term?: boolean; joined_mid_term?: boolean; note?: string };
};

const KINDS = [
  ["legislative", "Legislative"],
  ["congressional", "Congressional"],
] as const;

/** The members a session's roster lists for each district, Senate first; a member who left mid-term is left out
 * unless `leavers` (a district's own page lists them, with the note saying when they left). */
function membersByDistrict(members: Member[], leavers = false) {
  const by = new Map<number, Member[]>();
  for (const m of members) {
    if (m.district == null || (!leavers && m.partial_term?.left_mid_term)) continue;
    by.set(m.district, [...(by.get(m.district) ?? []), m]);
  }
  for (const list of by.values()) list.sort((a, b) => (a.chamber === b.chamber ? 0 : a.chamber === "senate" ? -1 : 1));
  return by;
}

function MemberNames({ members }: { members: Member[] }) {
  return (
    <>
      {members.map((m, i) => (
        // the comma stays outside the unbreakable name, so the list wraps between members
        <Fragment key={m.person_id ?? m.name}>
          {i > 0 && ", "}
          <span className="nowrap">
            {m.person_id ? <Link to={`/people/${encodeURIComponent(m.person_id)}`}>{m.name}</Link> : m.name}
            {m.party && <span className="muted small"> ({m.party})</span>}
          </span>
        </Fragment>
      ))}
    </>
  );
}

const crumbs = (last?: string) => (
  <p className="crumbs muted small">
    <Link to="/districts">Districts</Link>
    {last && <> › {last}</>}
  </p>
);

/** How the map's districts lean on the commission's recount, as the list's finding: "On the commission's figures, 17
 * of the 30 legislative districts lean Republican and 13 Democratic." Null before the districts are read. */
export function leanCountWords(rows: District[], kind: DistrictKind): string | null {
  const leans = rows
    .map((d) => recounted(d.figures).races)
    .filter((r) => r.competitiveness_dem_pct != null && r.competitiveness_rep_pct != null);
  if (!leans.length) return null;
  const r = leans.filter((x) => x.competitiveness_rep_pct! > x.competitiveness_dem_pct!).length;
  const d = leans.filter((x) => x.competitiveness_dem_pct! > x.competitiveness_rep_pct!).length;
  const even = leans.length - r - d;
  const of = `${num(leans.length)} ${kind} districts`;
  return `On the commission's figures, ${num(r)} of the ${of} lean Republican and ${num(d)} Democratic${even ? `; ${num(even)} ${even === 1 ? "is" : "are"} even` : ""}.`;
}

export type Place = { name: string; kind: string; geoid: string; population: number; share_of_place_pct: number };

const PLACE_KIND: Record<string, string> = { city: "City", town: "Town", CDP: "Census-designated place" };

/** The census places inside a district, the most people first, each with the share of the place's people it holds. */
function PlacesTable({ places, name }: { places: Place[]; name: string }) {
  const rows = places.toSorted((a, b) => b.population - a.population);
  return (
    <section className="card" aria-labelledby="places-h">
      <h2 id="places-h">
        Places <span className="muted small">{num(rows.length)}</span>
      </h2>
      <div className="table-wrap">
        <table className="stack-table">
          <caption className="sr-only">The cities, towns and census-designated places in {name}</caption>
          <thead>
            <tr>
              <th>Place</th>
              <th>Kind</th>
              <th className="r">People in the district</th>
              <th className="r">Of the place's people</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((p) => (
              <tr key={p.geoid}>
                <td className="stack-head">
                  <Link to={`/districts?place=${encodeURIComponent(p.name)}`}>{p.name}</Link>
                </td>
                <td data-label="Kind">{PLACE_KIND[p.kind] ?? p.kind}</td>
                <td className="r" data-label="People in the district">
                  {num(p.population)}
                </td>
                <td className="r" data-label="Of the place's people">
                  {p.share_of_place_pct >= 99.95 ? "all" : `about ${Math.round(p.share_of_place_pct)}%`}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="small muted">
        From the 2020 census, counting whole block groups, so a place split between districts is split roughly. A
        place's name opens the districts that hold it.
      </p>
    </section>
  );
}

type PlaceDistrict = {
  district: number;
  population: number;
  share_pct: number;
  members: { chamber: string; name: string; party: string | null; role: string | null }[];
};

/** The districts that hold a city, town or census-designated place, the most of its people first, with their members. */
function PlaceLookup({ place }: { place: string }) {
  const res = useTool("get_district", { place });
  if (res.isPending) return <Skeleton label={`Finding the districts of ${place}…`} shape="table" rows={4} />;
  if (res.error) return <Failed what={`the districts of ${place}`} error={res.error} retry={() => res.refetch()} />;
  const r = res.data?.result;
  const ds: PlaceDistrict[] = r?.districts ?? [];
  if (!r?.place)
    return (
      <section className="card" aria-live="polite">
        <Caveats caveats={res.data?.caveats as Caveat[]} />
        <p>No city, town or census place named “{place}” is held. Try its name as the census gives it.</p>
      </section>
    );
  const p = r.place;
  return (
    <section className="card" aria-labelledby="place-h">
      <h2 id="place-h">
        {p.name}: {ds.length === 1 ? "one district" : `${num(ds.length)} legislative districts`}
      </h2>
      <p>
        {num(p.population)} people at the 2020 census
        {p.counties?.length ? `, in ${p.counties.join(" and ")} County` : ""}.
      </p>
      <Caveats caveats={res.data?.caveats as Caveat[]} />
      <div className="table-wrap">
        <table className="stack-table">
          <caption className="sr-only">The legislative districts that hold {p.name}, and their members</caption>
          <thead>
            <tr>
              <th className="r">District</th>
              <th className="r">Of the place's people</th>
              <th>Members</th>
            </tr>
          </thead>
          <tbody>
            {ds.map((d) => (
              <tr key={d.district}>
                <td className="r stack-head">
                  <Link to={districtHref(d.district, "legislative")}>
                    <span className="stack-only">District </span>
                    {d.district}
                  </Link>
                </td>
                <td className="r" data-label="Of the place's people">
                  {d.share_pct >= 99.95 ? "all" : `about ${Math.round(d.share_pct)}%`}{" "}
                  <span className="muted small">({num(d.population)})</span>
                </td>
                <td className="stack-wide" data-label="Members">
                  {d.members.map((m, i) => (
                    <span key={i}>
                      {i > 0 && "; "}
                      {m.name}
                      {m.party && <span className="muted"> ({m.party})</span>}
                      <span className="muted small"> {m.chamber === "senate" ? "Senate" : "House"}</span>
                    </span>
                  ))}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** "Which districts hold a city or town": the box, and the answer for the place in the address. */
function PlaceFinder() {
  const [params, setParams] = useSearchParams();
  const place = params.get("place") ?? "";
  const [draft, setDraft] = useState(place);
  return (
    <>
      <form
        className="filters"
        role="search"
        aria-label="Districts by place"
        onSubmit={(e) => {
          e.preventDefault();
          const next = new URLSearchParams(params);
          if (draft.trim()) next.set("place", draft.trim());
          else next.delete("place");
          setParams(next);
        }}
      >
        <label htmlFor="place">The districts of a city or town</label>
        <input id="place" type="search" value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Tempe" />
        <button type="submit">Find</button>
      </form>
      {place && <PlaceLookup place={place} />}
    </>
  );
}

export function Districts() {
  const [params, setParams] = useSearchParams();
  const kind: DistrictKind = params.get("kind") === "congressional" ? "congressional" : "legislative";
  const tabsId = useTabsId();
  const list = useTool("get_district", { kind });
  const session: string | undefined = (list.data?.coverage as any)?.members_session;
  const roster = useTool(
    "get_legislature",
    { year_or_slug: session },
    { enabled: !!session && kind === "legislative" },
  );

  const rows: District[] = list.data?.result ?? [];
  const members = membersByDistrict(roster.data?.result?.sessions?.[0]?.members ?? []);

  return (
    <div>
      <Entry
        title="Districts"
        titleKey="2022–2030"
        subject="The 2022–2030 map drawn by the Independent Redistricting Commission: 30 legislative districts, each electing one senator and two representatives, and 9 congressional districts."
        finding={leanCountWords(rows, kind)}
        caveats={list.data?.caveats}
      />
      <PlaceFinder />
      <Tabs
        id={tabsId}
        label="Which map"
        items={KINDS}
        value={kind}
        onChange={(k) => setParams(k === "legislative" ? {} : { kind: k })}
      />
      <TabPanel id={tabsId} value={kind}>
        {list.isPending ? (
          <Skeleton label="Reading the districts…" shape="table" rows={12} />
        ) : list.error ? (
          <Failed what="the districts" error={list.error} retry={() => list.refetch()} />
        ) : (
          <>
            {/* the map's notes are in the opening's rail, beside the figures they qualify */}
            <section className="card">
              <div className="table-wrap">
                <table className="districts stack-table">
                  <thead>
                    <tr>
                      <th className="r">District</th>
                      <th>Counties</th>
                      <th>Competitiveness on the 2022 lines</th>
                      {kind === "legislative" && <th>Members{session && <>, {sessionName({ slug: session })}</>}</th>}
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((d) => (
                      <tr key={d.district}>
                        <td className="r stack-head">
                          <Link to={districtHref(d.district, kind)}>
                            <span className="stack-only">District </span>
                            {d.district}
                          </Link>
                        </td>
                        <td className="stack-wide" data-label="Counties">
                          {countyWords(d.counties)}
                        </td>
                        <td className="nowrap stack-wide" data-label="Competitiveness on the 2022 lines">
                          <LeanBar f={recounted(d.figures).races} /> {leanWords(recounted(d.figures).races) ?? "—"}
                        </td>
                        {kind === "legislative" && (
                          <td
                            className="stack-wide"
                            data-label={`Members${session ? `, ${sessionName({ slug: session })}` : ""}`}
                          >
                            <MemberNames members={members.get(d.district) ?? []} />
                          </td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="small muted">
                Competitiveness is the commission's figure, built from the statewide races of 2016 to 2020 recounted
                inside each district's 2022 lines (not how the district that had the number then voted), given here as
                the larger side's lead. The bar shows the Democratic share from the left and the Republican from the
                right, with a mark at half. Counties are listed with the most of the district's people first; a
                district's own page gives each one's share.
              </p>
            </section>
          </>
        )}
      </TabPanel>
    </div>
  );
}

export function DistrictPage() {
  const { kind: kindParam = "legislative", n = "" } = useParams();
  const [params] = useSearchParams();
  const kind: DistrictKind = kindParam === "congressional" ? "congressional" : "legislative";
  const name = `${KIND_NAME[kind]} ${n}`;
  // ?legislature=50 is the district as that legislature was elected on it (2004 to 2020); without it, the current map
  const asked = Number(params.get("legislature")) || null;
  const legislature = asked != null && !onCurrentMap(asked) ? asked : null;
  const map = legislature == null ? MAPS[0] : mapOf(legislature);
  const res = useTool(
    "get_district",
    {
      district: Number(n),
      kind,
      geometry: true,
      // the 2020 census places inside it, on the current map
      include_places: legislature == null || undefined,
      ...(legislature != null && { election_year: electionYear(legislature) }),
    },
    { enabled: map != null },
  );
  const session: string | undefined = (res.data?.coverage as any)?.members_session;
  const roster = useTool(
    "get_legislature",
    legislature == null ? { year_or_slug: session } : { year_or_slug: sittingYear(legislature), district: Number(n) },
    { enabled: kind === "legislative" && (legislature != null || !!session) },
  );
  // the generals of this map's years and this kind of seat only, so the notes are about the races shown
  const results = useTool(
    "get_election_results",
    {
      district: Number(n),
      election: "general",
      office_group: kind === "legislative" ? "legislature" : "congress",
      year_from: map ? electionYear(map.first) : undefined,
      year_to: map?.last != null ? electionYear(map.last) : undefined,
    },
    { enabled: map != null },
  );
  const rosterSession: string | undefined = roster.data?.result?.sessions?.[0]?.session_slug;
  const title = legislature == null ? name : `${name}, as the ${ordinal(legislature)} Legislature was elected`;

  if (map == null)
    return (
      <div>
        {crumbs(name)}
        <h1>{name}</h1>
        <section className="card error">
          No district map is held for the {ordinal(legislature ?? 0)} Legislature; the maps held are those the 47th
          Legislature (elected in 2004) and later were elected on.
        </section>
      </div>
    );

  if (res.isPending)
    return (
      <div>
        {crumbs(name)}
        <h1>{title}</h1>
        <Skeleton label={`Reading ${name.toLowerCase()}…`} rows={8} />
      </div>
    );
  if (res.error || !res.data?.result)
    return (
      <div>
        {crumbs(name)}
        <h1>{title}</h1>
        {res.error ? (
          <Failed what={name.toLowerCase()} error={res.error} retry={() => res.refetch()} />
        ) : (
          <section className="card error">No {name.toLowerCase()} is held.</section>
        )}
      </div>
    );

  const d: District = res.data.result;
  const f = d.figures;
  const past = recounted(f);
  const lines = past.year ? `the ${past.year} district lines` : "these district lines";
  const hasRaces = past.races.competitiveness_dem_pct != null;
  const hasGroups = GROUPS.some(([k]) => f[`${k}_pct`] != null);
  const members = membersByDistrict(roster.data?.result?.sessions?.[0]?.members ?? [], true).get(d.district) ?? [];
  // the seats' holders: a member who left mid-term is listed, with its note, but not counted
  const serving = members.filter((m) => !m.partial_term?.left_mid_term);
  const notes = members.some((m) => memberNote(m));
  const counties = Object.entries(d.counties).toSorted((a, b) => b[1] - a[1]);
  const countyTotal = counties.reduce((a, [, c]) => a + c, 0);

  const where =
    counties.length === 1
      ? `all in ${counties[0][0]} County`
      : `across ${num(counties.length)} counties, the most in ${counties[0][0]}`;

  return (
    <div className="district-page">
      <Entry
        run={crumbs(name)}
        title={title}
        titleKey={legislature == null ? "2022–2030" : undefined}
        subject={
          legislature == null ? (
            <>
              On {map.name}. {num(d.population)} people at the 2020 census, {where}.
            </>
          ) : (
            <>
              On {map.name}, drawn by {map.drawnBy}, which the {ordinal(legislature)} Legislature (
              {sittingYear(legislature)}–{sittingYear(legislature) + 1}) was elected on in {electionYear(legislature)}.
              Its ground lies {where}.
            </>
          )
        }
        finding={
          hasRaces && leanWords(past.races)
            ? `${leanWords(past.races)} on the commission's recount of earlier statewide races inside ${lines}: Democrats ${pct(past.races.competitiveness_dem_pct)}, Republicans ${pct(past.races.competitiveness_rep_pct)}.`
            : null
        }
        vitals={[
          { label: "2020 census", value: d.population != null ? num(d.population) : null, note: "people" },
          {
            label: "From the ideal size",
            value: d.population != null ? deviationWords(f).split(" (")[0] : null,
            note: d.population != null ? deviationWords(f).split(" (")[1]?.replace(/\)$/, "") : undefined,
          },
          { label: "Of voting age", value: f.voting_age_population != null ? num(f.voting_age_population) : null },
          { label: counties.length === 1 ? "County" : "Counties", value: num(counties.length) },
          {
            label: "Lean",
            value: hasRaces ? leanWords(past.races) : null,
            note: hasRaces ? "the commission's" : undefined,
          },
          { label: "Members", value: kind === "legislative" && serving.length ? num(serving.length) : null },
        ]}
        caveats={res.data.caveats}
      />
      {legislature != null && (
        <p className="card">
          District numbers covered different ground on each map: this is not the district that has the number now.{" "}
          <Link to={districtHref(d.district, kind)}>
            {name} on {MAPS[0].name}
          </Link>{" "}
          is a separate page.
        </p>
      )}

      <div className="district-top">
        {d.geometry && (
          <figure className="district-map">
            <Outline g={d.geometry} label={`Outline of ${name.toLowerCase()}`} />
            <figcaption className="small muted">The district's outline, north up.</figcaption>
          </figure>
        )}
        <section>
          {kind === "legislative" && (
            <>
              <h2>Members</h2>
              {members.length ? (
                <table>
                  <thead>
                    <tr>
                      <th>Name</th>
                      <th>Chamber</th>
                      <th>Party</th>
                      <th>Role</th>
                      {notes && <th>Note</th>}
                    </tr>
                  </thead>
                  <tbody>
                    {members.map((m) => (
                      <tr key={m.person_id ?? m.name}>
                        <td>
                          {m.person_id ? (
                            <Link to={`/people/${encodeURIComponent(m.person_id)}`}>{m.name}</Link>
                          ) : (
                            m.name
                          )}
                        </td>
                        <td>{chamberName(m.chamber)}</td>
                        <td>
                          {m.party ? partyName(m.party).replace(/s$/, "") : <span className="muted">not listed</span>}
                        </td>
                        <td>{m.role ?? ""}</td>
                        {notes && <td className="small">{memberNote(m) ?? ""}</td>}
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <p className="muted">{roster.isPending ? "Reading the roster…" : "The roster lists no one for it."}</p>
              )}
              {rosterSession && (
                <p className="small muted">
                  As the roster of the{" "}
                  <Link to={`/sessions/${encodeURIComponent(rosterSession)}`}>
                    {sessionName({ slug: rosterSession })}
                  </Link>{" "}
                  lists them.
                </p>
              )}
            </>
          )}
          {d.population != null && (
            <>
              <h2>Population</h2>
              <dl className="kv">
                <dt>2020 census</dt>
                <dd>{num(d.population)}</dd>
                <dt>From the ideal size</dt>
                <dd>{deviationWords(f)}</dd>
                <dt>Of voting age</dt>
                <dd>{num(f.voting_age_population)}</dd>
                <dt>Citizens of voting age</dt>
                <dd>
                  {num(f.cvap_2015_2019)} <span className="muted small">2015–2019 estimate</span>
                </dd>
              </dl>
            </>
          )}
        </section>
      </div>

      {d.places?.length ? <PlacesTable places={d.places} name={name} /> : null}

      {hasRaces && (
        <section className="card">
          <h2>Past statewide races, recounted on {lines}</h2>
          <p>
            Competitiveness on {lines}: <LeanBar f={past.races} /> {leanWords(past.races) ?? "—"}, Democrats{" "}
            {pct(past.races.competitiveness_dem_pct)} and Republicans {pct(past.races.competitiveness_rep_pct)}, the
            commission's figure built from the races below.
          </p>
          <table className="races">
            <thead>
              <tr>
                <th>Race</th>
                <th className="r">Democratic share</th>
              </tr>
            </thead>
            <tbody>
              {RACES.filter(([k]) => past.races[`${k}_dem_pct`] != null).map(([k, label]) => (
                <tr key={k}>
                  <td>{label}</td>
                  <td className="r">{pct(past.races[`${k}_dem_pct`])}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="small muted">
            The commission's recount of earlier elections' votes inside this district's {past.year ?? ""} boundaries.
            They are not how the district that had this number voted at the time; district numbers covered other ground
            before {past.year ?? "this map"}.
          </p>
        </section>
      )}

      {hasGroups && (
        <section className="card">
          <h2>Who lives here</h2>
          <table>
            <thead>
              <tr>
                <th>Group</th>
                <th className="r">All residents</th>
                <th className="r">Citizens of voting age</th>
              </tr>
            </thead>
            <tbody>
              {GROUPS.map(([k, label]) => (
                <tr key={k}>
                  <td>{label}</td>
                  <td className="r">{pct(f[`${k}_pct`])}</td>
                  <td className="r">{pct(f[`cvap_${k}_pct`])}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="small muted">
            The commission's figures: all residents from the 2020 census, citizens of voting age from the Census
            Bureau's 2015–2019 estimates.
          </p>
        </section>
      )}

      <DistrictElections
        candidates={results.data?.result?.candidates ?? []}
        caveats={results.data?.caveats ?? []}
        pending={results.isPending}
        kind={kind}
        n={d.district}
        years={[electionYear(map.first), map.last == null ? 9999 : electionYear(map.last)]}
      />

      <DistrictFilings
        district={d.district}
        group={kind === "legislative" ? "legislature" : "congress"}
        years={[electionYear(map.first), map.last == null ? 9999 : electionYear(map.last)]}
      />

      <section className="card">
        <h2>Counties</h2>
        <table>
          <thead>
            <tr>
              <th>County</th>
              <th className="r">People in the district</th>
              <th className="r">Share of the district</th>
            </tr>
          </thead>
          <tbody>
            {counties.map(([c, people]) => (
              <tr key={c}>
                <td>{c}</td>
                <td className="r">{num(people)}</td>
                <td className="r">
                  {(100 * people) / (countyTotal || 1) < 1 ? "under 1%" : pct((100 * people) / (countyTotal || 1), 0)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {legislature != null && (
          <p className="small muted">
            People counted at the 2020 census inside these older lines, not the district's population when the map was
            drawn.
          </p>
        )}
      </section>

      {(res.data.coverage as any)?.source && (
        <p className="small muted">Source: {(res.data.coverage as any).source}.</p>
      )}
    </div>
  );
}

/** The general elections held on this map for the district's seats, newest first. */
function DistrictElections({
  candidates,
  caveats,
  pending,
  kind,
  n,
  years: [from, to],
}: {
  candidates: Candidate[];
  /** the results' own notes: a winner filled in, a canvass read in part, an unofficial count */
  caveats: Caveat[];
  pending: boolean;
  kind: DistrictKind;
  n: number;
  years: [number, number];
}) {
  const group = kind === "legislative" ? "legislature" : "congress";
  const races = groupRaces(
    candidates.filter((c) => officeGroup(c.office) === group && c.election_year >= from && c.election_year <= to),
  ).toSorted((a, b) => b.year - a.year);
  const years = [...new Set(races.map((r) => r.year))];
  return (
    <section className="card">
      <h2>Elections on this map</h2>
      {pending ? (
        <p className="muted">Reading the canvasses…</p>
      ) : races.length === 0 ? (
        <>
          <Caveats caveats={caveats} scope={`Notes on this district's general elections on this map`} />
          <p className="muted">No general election on this map is held for this district.</p>
        </>
      ) : (
        <>
          <Caveats caveats={caveats} scope={`Notes on this district's general elections on this map`} />
          {years.map((y) => (
            <div key={y}>
              <div className="race-head">
                <h3>{y} general election</h3>
                <Link
                  className="small"
                  to={`/elections?year=${y}&election=primary${kind === "congressional" ? "&office=congress" : ""}&district=${n}`}
                >
                  The {y} primaries in this district
                </Link>
              </div>
              {races
                .filter((r) => r.year === y)
                .map((r) => (
                  <RaceTable key={r.key} race={r} level={4} districtLink={false} />
                ))}
            </div>
          ))}
        </>
      )}
    </section>
  );
}
