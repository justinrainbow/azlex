// The front page: what the record is, one box to ask it, and the record's parts with the years each covers.
// The years and counts are the coverage tool's where it gives them; the rest are the index's documented spans.
import { useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router";
import { useTool } from "../api.ts";
import { lookupPath } from "../lookup.ts";
import { num } from "../format.ts";
import { Skeleton } from "../components/Skeleton.tsx";

const EXAMPLES: [string, string][] = [
  ["28-2153", "a section"],
  ["HB 2001 2023", "a bill and its year"],
  ["groundwater", "words"],
];

type Part = {
  to: string;
  name: string;
  years: ReactNode;
  held: ReactNode;
  thin?: ReactNode;
};

const span = (from?: number | null, to?: number | null) =>
  from && to && Number.isFinite(from) && Number.isFinite(to) ? (from === to ? `${from}` : `${from}–${to}`) : null;

const count = (n: unknown, what: string) => (typeof n === "number" ? `${num(n)} ${what}` : null);
const join = (...xs: (string | null)[]) => xs.filter(Boolean).join(", ");

const sentences = (...xs: (string | null)[]) => xs.filter(Boolean).join(" ") || null;

type Span = { from?: number; to?: number; gaps?: number[]; years?: number[] };

/** "1916, 1918 and 1966" */
const yearList = (ys: number[]) => (ys.length > 1 ? `${ys.slice(0, -1).join(", ")} and ${ys.at(-1)}` : `${ys[0]}`);

/** The record's parts, each with its years, what is held and where it is thin, from the coverage answer. */
export function recordParts(r: any): Part[] {
  const comps: { year: number; titles?: number }[] = r?.compilations ?? [];
  const compYears = comps.map((c) => c.year);
  const first = comps.length ? comps.reduce((a, c) => (c.year < a.year ? c : a)) : null;
  const s = r?.sessions ?? {};
  const p = r?.people ?? {};
  const b = r?.build ?? {};
  const floor: number[][] = [...(r?.floor_votes?.years?.house ?? []), ...(r?.floor_votes?.years?.senate ?? [])];
  const fy: number[] = (r?.appropriations?.fiscal_years ?? []).map((y: { fiscal_year: number }) => y.fiscal_year);
  // each part's first and last year as coverage gives them, and the years it names as missing
  const sp = (k: string): Span => r?.spans?.[k] ?? {};
  const years = (k: string, fallback: string) => span(sp(k).from, sp(k).to) ?? fallback;
  const since = (k: string, fallback: number) => sp(k).from ?? fallback;
  const gaps = (k: string, words: (ys: string) => string) => (sp(k).gaps?.length ? words(yearList(sp(k).gaps!)) : null);
  const floorFrom = Number.isFinite(Math.min(...floor.flat())) ? Math.min(...floor.flat()) : 1947;
  return [
    {
      to: "/compilations",
      name: "Statutes",
      years: span(Math.min(...compYears), Math.max(...compYears)) ?? "1997 on",
      held: "Each section's text as compiled each year, and the acts that added, amended or repealed it.",
      thin:
        first && (first.titles ?? 0) < 10
          ? `No compilation before ${first.year}, and that year's holds only part of ${first.titles} titles.`
          : "No compilation before 1997.",
    },
    {
      to: "/repeals",
      name: "Scheduled repeals",
      years: "Dates to come",
      held: "The sections an act has set to be repealed on a later date or once a condition is met, with the acts that have changed or undone a repeal since.",
      thin: "Legislative Council's list is as of its edition; a later act may have moved a date.",
    },
    {
      to: "/sessions",
      name: "Session laws",
      years: span(s.year_from, s.year_to) ?? "1912 on",
      held: join(count(s.acts_indexed, "acts and resolutions"), count(s.count, "sessions")) || "Every session's acts.",
      thin: "Read by OCR from the scanned volumes before 1997; an act's changes are joined to sections from 1997.",
    },
    {
      to: "/sessions",
      name: "Bills",
      years: span(floorFrom, Math.max(sp("bill_versions").to ?? 0, ...floor.flat())) ?? `${floorFrom} on`,
      held: `A bill's page with its floor roll calls from ${floorFrom}; its versions, amendments, sponsors, committee votes and fiscal notes from ${since("bill_versions", 1997)}.`,
      thin: sentences(
        `Before ${since("bill_versions", 1997)} a bill is known from the journals' roll calls and the act it became.`,
        gaps("committee_votes", (ys) => `No committee roll calls are held for ${ys}.`),
      ),
    },
    {
      to: "/sessions",
      name: "Floor roll calls",
      years: span(Math.min(...floor.flat()), Math.max(...floor.flat())) ?? "1947 on",
      held:
        count(b.floor_votes?.votes, "roll calls, each member's vote named") ?? "Roll calls, each member's vote named.",
      thin: "1947–1996 read by OCR from the journals, kept where their counts check against the seats.",
    },
    {
      to: "/people",
      name: "Legislators",
      years: years("rosters", span(s.year_from, s.year_to) ?? "1912 on"),
      held: join(count(b.persons?.persons, "people"), count(p.sessions_with_rosters, "sessions' rosters")),
      thin: "No roster was printed for 1975; members were elected by county until 1966.",
    },
    {
      to: "/elections",
      name: "Elections",
      years: years("election_results_general", "1974 on"),
      held: `Official canvasses by county: general elections from ${since("election_results_general", 1974)}, primaries from ${since("election_results_primary", 1992)}; who filed to run, from ${since("candidate_filings", 1998)}.`,
      thin: sentences(
        (b.election_results?.unofficial ?? 0) > 0
          ? "A recent election is the unofficial count until its canvass."
          : null,
        gaps("candidate_filings", (ys) => `No candidates' filings are held for ${ys}.`),
      ),
    },
    {
      to: "/districts",
      name: "Districts",
      years: `${since("districts", 2002)} on`,
      held: `The maps first used in ${yearList(sp("districts").years ?? [2002, 2012, 2022])}: each district's counties and members.`,
      thin: "The redistricting commission's figures for the 2022 map only.",
    },
    {
      to: "/ballot-measures",
      name: "Ballot measures",
      years: years("ballot_measures", "1914 on"),
      held: count(p.ballot_measures, "propositions, with their votes and the statutes they enacted") ?? "Propositions.",
      thin: gaps("ballot_measures", (ys) => `None are held for the elections of ${ys}.`),
    },
    {
      to: "/voter-protected",
      name: "Voter-protected sections",
      years: "1998 on",
      held: "The sections the voters enacted or amended, which the Legislature may change only by three-fourths and only to further the measure, with the later acts that changed each.",
      thin: "Legislative Council's list, as of its edition.",
    },
    {
      to: "/appropriations",
      name: "Appropriations",
      years: fy.length ? `FY${Math.min(...fy)}–${Math.max(...fy)}` : "FY2002 on",
      held: `What was appropriated and spent, by agency, linked to the acts that made it; the Governor's requests from FY${since("executive_budget", 2008)}.`,
    },
    {
      to: "/opinions",
      name: "Attorney General opinions",
      years: years("opinions", "1866 on"),
      held: "Each opinion's number, date, Attorney General, its text and the sections the text names.",
      thin: "Advice, not law. Text from a scan is read by machine: check a passage against the scan before quoting it.",
    },
    {
      to: "/sessions",
      name: "The governor",
      years:
        span(
          Math.min(since("governor_messages", 1912), since("vetoes", 1939)),
          Math.max(sp("governor_messages").to ?? 0, sp("vetoes").to ?? 0) || undefined,
        ) ?? "1912 on",
      held: join(count(p.governor_messages, "messages to the Legislature"), count(b.vetoes, "vetoes")),
      thin: sentences(
        `Veto letters from ${since("vetoes", 1939)}; each session's page holds its own.`,
        gaps("governor_messages", (ys) => `No message is held for ${ys}.`),
      ),
    },
  ];
}

export function Front() {
  const cov = useTool("coverage", {});
  const [q, setQ] = useState("");
  const go = useNavigate();
  const parts = recordParts(cov.data?.result);
  return (
    <div className="front">
      <h1>Arizona's statutes and session laws</h1>
      <p className="front-lede">
        Each statute as compiled year by year, joined to the acts that changed it, with the bills, roll calls,
        legislators and elections behind them, back to statehood where the record holds them.
      </p>
      <form
        className="front-find"
        role="search"
        aria-label="Whole index"
        onSubmit={(e) => {
          e.preventDefault();
          const to = lookupPath(q);
          if (to) go(to);
        }}
      >
        <label htmlFor="lookup">A section, a bill and its year, a legislator, or words</label>
        <div className="front-field">
          <input
            id="lookup"
            type="search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="28-2153"
            aria-keyshortcuts="/"
            autoComplete="off"
          />
          <button type="submit">Look up</button>
        </div>
        <p className="front-try">
          Try{" "}
          {EXAMPLES.map(([text, what], i) => (
            <span key={text}>
              {i > 0 && (i === EXAMPLES.length - 1 ? " or " : ", ")}
              <Link to={lookupPath(text)!} aria-label={`${text}, ${what}`}>
                {text}
              </Link>
            </span>
          ))}
          .
        </p>
      </form>

      <section className="front-record" aria-labelledby="record-h">
        <h2 id="record-h">The record</h2>
        {cov.error && (
          <p className="muted small">
            The index's own counts could not be read just now; the years below are the ones it is built to cover.
          </p>
        )}
        {cov.isPending ? (
          <Skeleton label="Reading what the index holds…" shape="table" rows={13} />
        ) : (
          <table>
            <caption className="sr-only">The parts of the record, the years each covers and what is held</caption>
            <thead>
              <tr>
                <th scope="col">Part</th>
                <th scope="col">Years</th>
                <th scope="col">What is held</th>
              </tr>
            </thead>
            <tbody>
              {parts.map((part) => (
                <tr key={part.name}>
                  <th scope="row">
                    <Link to={part.to}>{part.name}</Link>
                  </th>
                  <td className="front-years">{part.years}</td>
                  <td>
                    {part.held}
                    {part.thin && <span className="front-thin">{part.thin}</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section className="front-reading" aria-labelledby="reading-h">
        <h2 id="reading-h">Reading an answer</h2>
        <p>
          Every answer says what it rests on and what is missing. A warning, under an ochre rule, says what to check
          before relying on it; a figure the record cannot settle, such as a name read from a scan, is{" "}
          <span className="unsure">underlined in dotted ochre</span>, with its reason a press away. Where each part
          comes from is under <Link to="/sources">Sources</Link>, and what this build holds under{" "}
          <Link to="/status">Index status</Link>.
        </p>
      </section>
    </div>
  );
}
