// Every race in one election, from the Secretary of State's canvass: by year, primary or general, and office.
import { useSearchParams } from "react-router";
import { Failed } from "../components/Failed.tsx";
import { useTool } from "../api.ts";
import { Caveats } from "../components/Envelope.tsx";
import { Entry } from "../components/Entry.tsx";
import {
  ELECTION_YEARS,
  OFFICE_GROUPS,
  RaceTable,
  countSource,
  electionKind,
  groupRaces,
  officeGroup,
  type Candidate,
  type OfficeGroup,
} from "../components/Elections.tsx";
import { MarginStrip } from "../components/Margins.tsx";
import { Segmented } from "../components/Segmented.tsx";
import { Skeleton } from "../components/Skeleton.tsx";
import { TabPanel, Tabs, useTabsId } from "../components/Tabs.tsx";
import { countMoment, num, unofficialWords } from "../format.ts";

/** The latest count time among some rows of an unofficial count. */
const latestCount = (rows: Candidate[]) =>
  rows
    .map((c) => c.as_of)
    .filter((t): t is string => !!t)
    .toSorted()
    .at(-1) ?? null;

/** "as of Nov 12, 2026 at 9:06 am, Arizona time", or the day alone where no time is read. */
function asOfWords(stamp: string | null | undefined) {
  const moment = countMoment(stamp);
  return moment ? `as of ${moment}` : unofficialWords(stamp).replace(/^Unofficial count,? ?/, "");
}

const countDay = (t: string | null | undefined) =>
  t ? unofficialWords(t).replace(/^Unofficial count,? ?as of /, "") : "";

/** The "From" figure's note on an unofficial count: its time, or both days where civicAPI's later count fills some
 * races ("unofficial, as of Nov 12 and Nov 19"), so the figure does not give the older reading alone. */
export function countNote(when: string, sosStamp: string | null | undefined, civic: string | null) {
  if (!civic) return `unofficial, ${when}`;
  const sos = countDay(sosStamp);
  const later = countDay(civic);
  return sos && sos !== later ? `unofficial, as of ${sos} and ${later}` : `unofficial, as of ${later}`;
}

export function Elections() {
  const [params, setParams] = useSearchParams();
  const tabsId = useTabsId();
  // the elections held, by year: any call's coverage lists them, so a call that matches nothing fetches it
  const held = useTool("get_election_results", { office: "(the list of elections)" });
  const byYear: Record<string, string[]> = (held.data?.coverage as any)?.elections ?? {};
  const years = Object.keys(byYear).length
    ? Object.keys(byYear)
        .map(Number)
        .toSorted((a, b) => b - a)
    : ELECTION_YEARS;
  // with no year asked, the newest election the index holds (2026's general, counted or canvassed)
  const year = Number(params.get("year")) || years[0];
  // a year in the address that no canvass covers still shows in the chooser, so it never claims another year
  const yearOptions = years.includes(year) ? years : [year, ...years];
  const names = byYear[year] ?? [`${year} General`, `${year} Primary`];
  const name =
    names.find((n) => electionKind(n) === (params.get("election") ?? "general")) ??
    names.find((n) => electionKind(n) === "general") ??
    names[0];
  const kind = electionKind(name);
  const group = (OFFICE_GROUPS.find(([g]) => g === params.get("office"))?.[0] ?? "legislature") as OfficeGroup;
  const asked = Number(params.get("district")) || null;
  const set = (change: Record<string, string | null>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(change)) {
      if (v == null) next.delete(k);
      else next.set(k, v);
    }
    setParams(next, { replace: true });
  };

  // the election chosen only ("2025 Special", not its primary too), so the notes are about its rows
  const res = useTool(
    "get_election_results",
    { year, election: name, election_exact: true },
    { enabled: !held.isPending },
  );
  // the tool matches the election's name as a part ("2025 Special" also brings "2025 Special Primary"), so the rows
  // are kept to the election chosen
  const candidates: Candidate[] = ((res.data?.result?.candidates ?? []) as Candidate[]).filter(
    (c) => c.election === name,
  );
  const inGroup = candidates.filter((c) => officeGroup(c.office) === group);
  const districts = [...new Set(inGroup.map((c) => c.district).filter((d): d is number => d != null))].toSorted(
    (a, b) => a - b,
  );
  // a district kept from another year or election that this one does not have shows every district
  const district = asked != null && districts.includes(asked) ? asked : null;
  const races = groupRaces(inGroup.filter((c) => district == null || c.district === district));
  // the election's races of the offices chosen, in every district, for the page's opening
  const allRaces = groupRaces(inGroup);
  const groupWords = { legislature: "legislative", congress: "congressional", statewide: "statewide" }[group] ?? "";
  // an election counted but not yet canvassed (the 2026 general until its canvass): the index's coverage says when
  const part = (res.data?.coverage as any)?.election_parts?.[name] as { status?: string; as_of?: string } | undefined;
  const counting = part?.status === "unofficial";
  const source = counting ? "count" : "canvass";
  // each source's latest count time from its own rows: coverage's one time is the latest of either, civicAPI's
  const civicRows = candidates.filter((c) => c.read === "civicAPI");
  const sosRows = candidates.filter((c) => c.read !== "civicAPI");
  const when = asOfWords(civicRows.length ? (latestCount(sosRows) ?? part?.as_of) : part?.as_of);
  const civicWhen = asOfWords(latestCount(civicRows));
  // the note under the lede says what the index's own note on an unofficial count says, so that one is not repeated
  // a race's own note (why it has no winner) is its line below, so the race's copy among the notes is left out where
  // the race is shown
  const shownNotes = new Set(inGroup.map((c) => c.race_note).filter(Boolean));
  const notes = (res.data?.caveats ?? []).filter(
    (c) =>
      (!counting || c.code !== "unofficial_results") &&
      ![...shownNotes].some((n) => typeof c.text === "string" && c.text.endsWith(`: ${n}`)),
  );
  // races civicAPI counted later than the Secretary of State's reading: its terms ask to be named where they show
  const civicRaces = new Set(civicRows.map((c) => `${c.office} ${c.district ?? ""}`)).size;

  return (
    <div>
      <Entry
        title="Elections"
        titleKey={year || undefined}
        subject={`Every candidate's votes as the Secretary of State's official canvass prints them, from ${years[years.length - 1]} on.`}
        side={
          <p className="small">
            An election read only in part from its canvass says so, and one not yet canvassed is shown from the
            unofficial count and says that. A primary is shown one party at a time; a district's candidates can be
            followed to that district on the map it was elected on.
          </p>
        }
        finding={
          res.data && allRaces.length
            ? `The ${name}${counting ? ", from the unofficial count," : ""} holds ${num(allRaces.length)} ${groupWords} ${allRaces.length === 1 ? "race" : "races"} and ${num(inGroup.length)} candidates.`
            : null
        }
        vitals={
          res.data
            ? [
                { label: "Races", value: num(allRaces.length), note: groupWords },
                { label: "Candidates", value: num(inGroup.length) },
                { label: "Districts", value: districts.length ? num(districts.length) : null },
                {
                  label: "From",
                  value: counting ? "Count" : "Canvass",
                  note: counting
                    ? countNote(when, latestCount(sosRows) ?? part?.as_of, latestCount(civicRows))
                    : "official",
                },
              ]
            : undefined
        }
      />
      {counting && (
        <p className="unofficial-note">
          <strong>The {name} is not yet canvassed.</strong> Its figures are the unofficial count from{" "}
          {countSource(candidates)}
          {when ? `, ${when}` : ""}
          {civicRaces > 0 && (
            <>
              , and for {civicRaces === 1 ? "one race" : `${civicRaces} races`} from the later count of{" "}
              <a href="https://civicapi.org" target="_blank" rel="noreferrer">
                civicAPI
              </a>
              {civicWhen ? `, ${civicWhen}` : ""}
            </>
          )}
          . Ballots were still being counted, so a close race can turn, and no winner is marked until the official
          canvass replaces these figures. A figure quoted from it should say it is unofficial and as of when.
        </p>
      )}
      {/* year, then which election, then which offices, then the district: each choice narrows the next */}
      <div className="election-controls">
        <label>
          Year{" "}
          <select value={year} onChange={(e) => set({ year: e.target.value })}>
            {yearOptions.map((y) => (
              <option key={y} value={y}>
                {y}
              </option>
            ))}
          </select>
        </label>
        {names.length > 4 ? (
          <label>
            Election{" "}
            <select
              value={kind}
              onChange={(e) => set({ election: e.target.value === "general" ? null : e.target.value })}
            >
              {names.map((n) => (
                <option key={n} value={electionKind(n)}>
                  {n.replace(/^\d{4}\s+/, "")}
                </option>
              ))}
            </select>
          </label>
        ) : names.length > 1 ? (
          <Segmented
            legend="Which election"
            name="election"
            value={kind}
            options={names.map((n) => [electionKind(n), n.replace(/^\d{4}\s+/, "")] as const)}
            onChange={(v) => set({ election: v === "general" ? null : v })}
          />
        ) : (
          <p className="small muted">The {name} is the only election read for that year.</p>
        )}
      </div>
      <Tabs
        id={tabsId}
        label="Which offices"
        items={OFFICE_GROUPS}
        value={group}
        onChange={(g) => set({ office: g === "legislature" ? null : g, district: null })}
      />
      {group !== "statewide" && districts.length > 1 && (
        <div className="election-controls">
          <label>
            District{" "}
            <select value={district ?? ""} onChange={(e) => set({ district: e.target.value || null })}>
              <option value="">All</option>
              {districts.map((d) => (
                <option key={d} value={d}>
                  {d}
                </option>
              ))}
            </select>
          </label>
        </div>
      )}
      <TabPanel id={tabsId} value={group}>
        {/* the races are h3s; this names the set they belong to, for a reader moving by heading */}
        <h2 className="sr-only">
          {{ legislature: "Legislative", congress: "Congressional", statewide: "Statewide" }[group]} races in the {name}
        </h2>
        {res.isPending ? (
          <Skeleton label={`Reading the ${name} results…`} shape="table" rows={10} />
        ) : res.error ? (
          <Failed what={`the ${name} results`} error={res.error} retry={() => res.refetch()} />
        ) : (
          <>
            <Caveats caveats={notes} scope={`Notes on the whole ${name} ${source}, all offices included`} />
            <p className="small muted" role="status">
              {races.length === 0
                ? candidates.length === 0
                  ? `No results are held for the ${name}.`
                  : `No races for these offices in the ${name}.`
                : `${num(races.length)} ${races.length === 1 ? "race" : "races"}, ${num(races.reduce((a, r) => a + r.candidates.length, 0))} candidates.`}
            </p>
            {/* a general election's districts, all of them: each office's races by margin, before the tables */}
            {kind === "general" &&
              district == null &&
              group !== "statewide" &&
              [...new Set(races.filter((r) => r.district != null).map((r) => r.office))].map((office) => (
                <MarginStrip key={office} office={office} races={races.filter((r) => r.office === office)} />
              ))}
            {races.map((r) => (
              <RaceTable key={r.key} race={r} />
            ))}
          </>
        )}
      </TabPanel>
    </div>
  );
}
