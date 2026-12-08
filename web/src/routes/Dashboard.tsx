// Status: what this build of the index is and what it holds (from MANIFEST.json and the coverage tool).
import { Licence } from "./Sources.tsx";
import { Link } from "react-router";
import { Failed } from "../components/Failed.tsx";
import { useBuild, useTool } from "../api.ts";
import { Coverage } from "../components/Envelope.tsx";
import { Entry, dayVital, type Vital } from "../components/Entry.tsx";
import { readerText } from "../caveats.ts";
import { Info } from "../components/Info.tsx";
import { ago, bytes, num, sessionName, when } from "../format.ts";
import type { Build } from "../build.ts";
import { Skeleton } from "../components/Skeleton.tsx";

type Stats = Record<string, any>;

const COUNTS: [string, string][] = [
  ["sections", "Sections"],
  ["section_versions", "Section versions"],
  ["compilations", "Compilations"],
  ["sessions", "Sessions"],
  ["acts", "Acts"],
  ["resolutions", "Resolutions"],
  ["act_sections", "Act sections"],
  ["cites", "Citations"],
  ["members", "Legislators' terms"],
  ["officials", "Officials"],
  ["committees", "Committee seats"],
  ["governor_messages", "Governor's messages"],
  ["vetoes", "Vetoes"],
  ["ballot_measures", "Ballot measures"],
  ["persons.persons", "People"],
  ["floor_votes.votes", "Floor roll calls"],
  ["committee_votes.votes", "Committee roll calls"],
  ["bill_versions.versions", "Bill versions"],
  ["bill_amendments.amendments", "Amendments, adopted and proposed"],
  ["fiscal_notes.notes", "Fiscal notes"],
  ["election_results.candidates", "Candidates' results"],
  ["districts.districts", "Districts"],
  ["candidate_filings.filings", "Candidates' filings"],
  ["appropriations.lines", "Appropriation lines"],
  ["executive_budget.figures", "Executive Budget figures"],
];

type Refresh = { parts: string[]; at: string; stats?: Stats };

/** The build's counts with each part refreshed since taking its latest refresh's numbers. */
export function currentStats(stats: Stats): Stats {
  const out = { ...stats };
  for (const r of (stats.refreshed ?? []) as Refresh[])
    for (const part of r.parts) if (r.stats?.[part] != null) out[part] = r.stats[part];
  return out;
}

const PART_NAMES: Record<string, string> = {
  appropriations: "the Annual Financial Report's appropriations",
  executive_budget: "the Executive Budget",
  election_results: "election results",
  candidate_filings: "candidates' filings",
  districts: "districts",
  sponsors: "sponsors",
  floor_votes: "floor roll calls",
  committee_votes: "committee roll calls",
  bill_versions: "bill versions",
  bill_amendments: "amendments",
  bill_summaries: "the staff's fact sheets",
  fiscal_notes: "JLBC's fiscal notes",
  persons: "people",
};

/** The parts refreshed since the build, in words, each once, newest refresh last: "the Executive Budget". */
export function refreshedParts(refreshed: Refresh[] = []) {
  const parts = [...new Set(refreshed.flatMap((r) => r.parts))].map((p) => PART_NAMES[p] ?? p.replaceAll("_", " "));
  if (parts.length < 2) return parts[0] ?? null;
  return `${parts.slice(0, -1).join(", ")} and ${parts.at(-1)}`;
}

/** A count by its key, "floor_votes.votes" reaching into the build's nested counts. */
const countOf = (stats: Stats, key: string) => key.split(".").reduce<any>((o, k) => o?.[k], stats);

/** Whether the index was changed since its build: only by a refresh its own metadata records. The file's mtime is no
 * evidence: `azlex-mcp fetch-data`, a copy or a move gives it the time of arrival, so every downloaded index would
 * look changed. */
export const refreshedSinceBuild = (refreshed: Refresh[] | undefined | null) => !!refreshed?.length;

function BuildCard({ refreshed }: { refreshed?: Refresh[] }) {
  const { data: b, error, refetch } = useBuild();
  if (error) return <Failed what="the build" error={error} retry={refetch} />;
  if (!b) return <section className="card">Reading the build…</section>;
  return <BuildDetails b={b} refreshed={refreshed} />;
}

/** The build card's body, from the build and the refreshes its metadata records. */
export function BuildDetails({ b, refreshed }: { b: Build; refreshed?: Refresh[] }) {
  return (
    <section className="card" id="build">
      <h2>This build</h2>
      {b.error && <p className="warn-text">{b.error}</p>}
      <dl className="kv">
        <dt>Built</dt>
        <dd>
          {when(b.built_at)} {b.built_at && <span className="muted">({ago(b.built_at)})</span>}
        </dd>
        <dt>From commit</dt>
        <dd>
          {b.git_sha ? <code>{b.git_sha}</code> : "not recorded"}
          {b.git_dirty && <span className="muted"> (with changes not yet committed)</span>}
        </dd>
        <dt>Artifact</dt>
        <dd>
          <code title={b.sha256 ?? ""}>{b.sha256?.slice(0, 16) ?? "—"}…</code> ({bytes(b.bytes)})
        </dd>
        <dt>License</dt>
        <dd>
          <Licence code={b.license} />
        </dd>
        <dt>Index file</dt>
        <dd>
          <code className="path">{b.index_path}</code>
          {/* an index patched in place after its build keeps the build's manifest and built_at, and records the
              refresh in its own metadata; the file's time says nothing (a download or a copy sets it) */}
          {refreshedSinceBuild(refreshed) && (
            <div className="small">
              Since the build, {refreshedParts(refreshed)}{" "}
              {new Set(refreshed!.flatMap((x) => x.parts)).size === 1 ? "was" : "were"} refreshed, last{" "}
              {when(refreshed!.at(-1)!.at)} ({ago(refreshed!.at(-1)!.at)})
            </div>
          )}
        </dd>
      </dl>
    </section>
  );
}

function Counts({ stats }: { stats: Stats }) {
  return (
    <section className="card" id="holds">
      <h2>What it holds</h2>
      <div className="tiles">
        {COUNTS.filter(([k]) => typeof countOf(stats, k) === "number").map(([k, label]) => (
          <div className="tile" key={k}>
            <div className="n">{num(countOf(stats, k))}</div>
            <div className="label">{label}</div>
          </div>
        ))}
      </div>
    </section>
  );
}

const REVIEWED = "Low-confidence readings reviewed against the page";

function Checks({ stats }: { stats: Stats }) {
  const v = stats.validation ?? {};
  const c = v.council ?? {};
  const w = v.chaptered_witness ?? {};
  const r = v.reviewed ?? {};
  const s = stats.summaries ?? {};
  const unsettled: (number | string)[] = Array.isArray(r.not_found_unsettled) ? r.not_found_unsettled : [];
  const rows: [string, [string, unknown][]][] = [
    [
      "Act parser vs. compiled text",
      [
        ["checked", v.checked],
        ["confirmed", v.confirmed],
        ["corrected", v.corrected],
        ["unknown", v.unknown],
      ],
    ],
    [
      "Act parser vs. Legislative Council tables",
      [
        ["entries", c.rows],
        ["matched", c.matched],
        ["added", c.added],
        ["corrected", c.corrected],
        ["renumbered", c.renumbered_by_council],
        ["not listed", c.not_listed],
      ],
    ],
    [
      "Act parser vs. azleg.gov's chaptered text",
      [
        ["acts with both", w.acts],
        ["matched", w.matched],
        ["added", w.added],
        ["corrected", w.corrected],
        ["unwitnessed", w.unwitnessed],
      ],
    ],
    [
      // low-confidence readings settled against the printed page (data/review/reviewed.md), by a person or by two
      // machine readers agreeing
      REVIEWED,
      [
        ["rows reviewed", r.rows],
        ["misreadings removed", r.deleted],
        ["changes added", r.added],
        ["raised to high confidence", r.raised],
        // a row whose misreading is already gone: the parser or another reader now gets the page right
        ["settled before review applied", Array.isArray(r.not_found) ? r.not_found.length : r.not_found],
        // the real warning: a reviewed correction the index does not hold (from builds after 99afb127)
        [
          "reviewed corrections missing from the index",
          Array.isArray(r.not_found_unsettled) ? r.not_found_unsettled.length : r.not_found_unsettled,
        ],
      ],
    ],
    [
      "Staff summaries",
      [
        ["entries", s.entries],
        ["attached to an act", s.attached],
        ["vetoed bills", s.vetoed],
        ["bill differs", s.bill_differs],
      ],
    ],
  ];
  return (
    <section className="card" id="checks">
      <h2>Checks</h2>
      {rows.map(([title, items]) => (
        <div className="check" key={title}>
          <h3>{title}</h3>
          <dl className="inline">
            {items
              .filter(([, n]) => n != null)
              .map(([k, n]) => (
                <div key={k}>
                  <dt>{k}</dt>
                  <dd>{num(n)}</dd>
                </div>
              ))}
          </dl>
          {title === REVIEWED && unsettled.length > 0 && (
            <p className="warn-text">Review rows missing from the index, to look into: {unsettled.join(", ")}.</p>
          )}
        </div>
      ))}
    </section>
  );
}

/** What the rosters and committee lists hold, and where they are thin (coverage's people). */
function Rosters({ people }: { people: any }) {
  if (!people) return null;
  return (
    <section className="card" id="rosters">
      <h2>Rosters and committees</h2>
      <dl className="inline">
        <div>
          <dt>Legislators' terms</dt>
          <dd>{num(people.member_rows)}</dd>
        </div>
        <div>
          <dt>Sessions with rosters</dt>
          <dd>{num(people.sessions_with_rosters)}</dd>
        </div>
        <div>
          <dt>Sessions with officials</dt>
          <dd>{num(people.sessions_with_officials)}</dd>
        </div>
        <div>
          <dt>Sessions with committees</dt>
          <dd>{num(people.sessions_with_committees)}</dd>
        </div>
      </dl>
      <h3>Roster gaps</h3>
      <p>{readerText("parser_recall", people.roster_gaps ?? "")}</p>
      <h3>Committee gaps</h3>
      <p>{readerText("parser_recall", people.committee_gaps ?? "")}</p>
    </section>
  );
}

function Sessions({ sessions }: { sessions: any }) {
  if (!sessions) return null;
  return (
    <section className="card" id="session-laws">
      <h2>Session laws</h2>
      <p>
        {num(sessions.count)} sessions from {sessions.year_from} to {sessions.year_to}; {num(sessions.with_acts)} have
        acts indexed ({num(sessions.acts_indexed)} acts and resolutions). {num(sessions.dates_read_by_ocr)} sessions'
        dates were read from the scans by OCR.
      </p>
      {sessions.exceptions?.length > 0 && (
        <>
          <h3>Exceptions ({sessions.exceptions_total})</h3>
          <table>
            <thead>
              <tr>
                <th>Session</th>
                <th>Year</th>
                <th className="r">Acts</th>
                <th className="r">Sections read</th>
              </tr>
            </thead>
            <tbody>
              {sessions.exceptions.map((e: any) => (
                <tr key={e.slug}>
                  <td>
                    <Link to={`/sessions/${encodeURIComponent(e.slug)}`}>{sessionName(e)}</Link>
                    {e.source_note && <Info label={`Note on ${sessionName(e)}`} text={e.source_note} />}
                  </td>
                  <td>{e.year}</td>
                  <td className="r">{num(e.acts_indexed)}</td>
                  <td className="r">
                    {e.parser_recall == null ? (
                      <span className="muted">{e.acts_indexed ? "not measured" : "no acts"}</span>
                    ) : (
                      `${(Math.floor(e.parser_recall * 1000) / 10).toFixed(1)}%`
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </section>
  );
}

type AfrYear = { fiscal_year: number; lines: number; checked: number; linked: number };

/** The money held, in a sentence: the reports' years, their lines, how many add up and how many are tied to an act. */
export function appropriationsWords(
  years: AfrYear[],
  missing: { fiscal_year: number; executive_budget_actual?: boolean }[],
) {
  if (!years.length) return null;
  const sum = (k: keyof AfrYear) => years.reduce((s, y) => s + y[k], 0);
  const lines = sum("lines");
  const off = lines - sum("checked");
  const pct = Math.round((100 * sum("linked")) / lines);
  const ys = years.map((y) => y.fiscal_year);
  return `${years.length} fiscal years of the State's Annual Financial Report, ${Math.min(...ys)} to ${Math.max(...ys)}: ${num(lines)} appropriation lines, ${off ? `all but ${num(off)} adding up` : "every one adding up"} as the report's own totals require, and ${pct}% tied to the act that made them.${missing.length ? ` ${missing.length === 1 ? "One year is" : `${missing.length} years are`} not held${missing.every((m) => m.executive_budget_actual) ? "; for each, the Governor's budget office's actual spending stands in" : ""}.` : ""}`;
}

function Appropriations({ afr }: { afr: any }) {
  const years: AfrYear[] = afr?.fiscal_years ?? [];
  const missing: { fiscal_year: number; why: string; executive_budget_actual?: boolean }[] = afr?.missing ?? [];
  const words = appropriationsWords(years, missing);
  if (!words) return null;
  const rows = [
    ...years.map((y) => ({ fy: y.fiscal_year, y, why: "", ospb: false })),
    ...missing.map((m) => ({ fy: m.fiscal_year, y: null, why: m.why, ospb: !!m.executive_budget_actual })),
  ].toSorted((a, b) => b.fy - a.fy);
  return (
    <section className="card" id="appropriations">
      <h2>Appropriations</h2>
      <p>
        {words} <Link to="/appropriations/governor">The Governor's recommendations, agency by agency</Link>, come from
        the budget office's books.
      </p>
      <table className="afr-years">
        <thead>
          <tr>
            <th>Fiscal year</th>
            <th className="r">Lines</th>
            <th className="r">Adding up</th>
            <th className="r">Tied to an act</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ fy, y, why, ospb }) => (
            <tr key={fy}>
              <td>{y || ospb ? <Link to={`/appropriations?fy=${fy}`}>{fy}</Link> : fy}</td>
              {y ? (
                <>
                  <td className="r">{num(y.lines)}</td>
                  <td className="r">{y.checked === y.lines ? "all" : num(y.checked)}</td>
                  <td className="r">
                    {num(y.linked)} <span className="muted small">({Math.round((100 * y.linked) / y.lines)}%)</span>
                  </td>
                </>
              ) : (
                <td colSpan={3} className="muted">
                  not held ({/cut at/i.test(why) ? "the archived copy is cut off" : "never archived"})
                  {ospb && "; the budget office's actuals stand in"}
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

/** " (1997–2026)" after a count, or " (2026)" for one year; nothing where either end is missing. */
const span = (a?: number, b?: number) => (a && b ? (a === b ? ` (${a})` : ` (${a}–${b})`) : "");

/** The index in one sentence, from the build's counts and coverage: "It holds 39,332 statute sections from 30
 * compilations (1997–2026), 25,856 acts and resolutions of 244 sessions (1912–2026), and 28,061 floor and 22,950
 * committee roll calls." A part the build does not count is left out. */
export function holdsFinding(
  stats: Stats,
  sessions?: { count?: number; acts_indexed?: number; year_from?: number; year_to?: number },
  compYears: number[] = [],
) {
  const parts: string[] = [];
  if (typeof stats.sections === "number")
    parts.push(
      `${num(stats.sections)} statute sections${compYears.length ? ` from ${num(compYears.length)} compilations${span(Math.min(...compYears), Math.max(...compYears))}` : ""}`,
    );
  if (sessions?.acts_indexed)
    parts.push(
      `${num(sessions.acts_indexed)} acts, resolutions and measures${sessions.count ? ` of ${num(sessions.count)} sessions${span(sessions.year_from, sessions.year_to)}` : ""}`,
    );
  const floor = countOf(stats, "floor_votes.votes");
  const committee = countOf(stats, "committee_votes.votes");
  if (typeof floor === "number" && typeof committee === "number")
    parts.push(`${num(floor)} floor and ${num(committee)} committee roll calls`);
  else if (typeof floor === "number") parts.push(`${num(floor)} floor roll calls`);
  if (!parts.length) return null;
  const said = parts.length > 1 ? `${parts.slice(0, -1).join(", ")}, and ${parts.at(-1)}` : parts[0];
  return `It holds ${said}.`;
}

const CONTENTS = [
  { href: "#build", label: "This build" },
  { href: "#holds", label: "What it holds" },
  { href: "#checks", label: "Checks" },
  { href: "#session-laws", label: "Session laws" },
  { href: "#rosters", label: "Rosters and committees" },
  { href: "#appropriations", label: "Appropriations" },
];

export function Dashboard() {
  const cov = useTool("coverage");
  const { data: b } = useBuild();
  const r = cov.data?.result;
  const stats = currentStats(r?.build ?? {});
  const compYears: number[] = (r?.compilations ?? []).map((c: { year: number }) => c.year);
  // the day in Arizona, as the build card's time is given: a build after 5 p.m. there is already the next day in UTC
  const built = b?.built_at
    ? dayVital("Built", new Date(b.built_at).toLocaleDateString("en-CA", { timeZone: "America/Phoenix" }))
    : null;
  const vitals: Vital[] = [
    built
      ? {
          ...built,
          note: (
            <>
              {built.note}, {ago(b!.built_at!)}
            </>
          ),
        }
      : { label: "Built", value: null },
    { label: "Statute sections", value: typeof stats.sections === "number" ? num(stats.sections) : null },
    {
      label: "Acts",
      value: r?.sessions?.acts_indexed ? num(r.sessions.acts_indexed) : null,
      note: "with resolutions and measures",
    },
    {
      label: "Floor roll calls",
      value: typeof countOf(stats, "floor_votes.votes") === "number" ? num(countOf(stats, "floor_votes.votes")) : null,
    },
    {
      label: "Committee roll calls",
      value:
        typeof countOf(stats, "committee_votes.votes") === "number"
          ? num(countOf(stats, "committee_votes.votes"))
          : null,
    },
    {
      label: "People",
      value: typeof countOf(stats, "persons.persons") === "number" ? num(countOf(stats, "persons.persons")) : null,
    },
  ];
  return (
    <div className="dashboard">
      <Entry
        title="Index status"
        subject="What this build of the index holds, where it is thin, and how its readings were checked."
        finding={r ? holdsFinding(stats, r.sessions, compYears) : null}
        vitals={vitals}
        caveats={cov.data?.caveats}
        contents={CONTENTS}
      />
      <BuildCard refreshed={r?.build?.refreshed} />
      {cov.isPending && <Skeleton label="Reading what the index holds…" shape="tiles" />}
      {cov.error && <Failed what="what the index holds" error={cov.error} retry={() => cov.refetch()} />}
      {cov.data && (
        <>
          <Counts stats={stats} />
          <Checks stats={r.build ?? {}} />
          <Sessions sessions={r.sessions} />
          <Rosters people={r.people} />
          <Appropriations afr={r.appropriations} />
          <Coverage coverage={cov.data.coverage} />
        </>
      )}
    </div>
  );
}
