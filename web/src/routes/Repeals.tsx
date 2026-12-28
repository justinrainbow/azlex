// The sections an act has set to be repealed later: on a date, or once a condition is met. From Legislative Council's
// Statutory Delayed Repeals and the compilation's own note under a section's heading (get_scheduled_repeals).
import { useSearchParams, Link } from "react-router";
import { useTool } from "../api.ts";
import { Entry } from "../components/Entry.tsx";
import { Coverage } from "../components/Envelope.tsx";
import { Failed } from "../components/Failed.tsx";
import { Skeleton } from "../components/Skeleton.tsx";
import { WebLink } from "../components/WebLink.tsx";
import { num, voteDate } from "../format.ts";

export type Repeal = {
  section: string;
  date: string | null;
  kind: "repeal" | "conditional_repeal";
  condition: string | null;
  citation: string;
  act_citation: string | null;
  subject: string | null;
  source: string;
  source_url: string | null;
  edition: number | null;
  changed_since: string[];
  undone_by: string[];
  /** Council's date, where a later act states another (date_source); the row's date is the act's. */
  council_date?: string | null;
  date_source?: string | null;
  printed?: string;
  printed_date?: string;
  compilation_year: number | null;
  not_listed_in: number | null;
  title: number | null;
  heading: string | null;
  passed: boolean;
  /** builds from 2026-12-05: the acts that added the section again after its repeal's date ("Laws 2025, ch. 242") */
  added_again?: string[];
};

const PRINTED = "printed in the heading";

/** An act's page from Council's "L21, Ch. 375, sec. 4", only for that plain form (a regular session's chapter): the
 * "as amended by" chains, special sessions and propositions stay text rather than a guessed link. */
export function sessionLawHref(cite: string | null | undefined, now = new Date().getFullYear()): string | null {
  // the same citation written out ("Laws 2019, ch. 1, sec. 8"; builds after the 2026-12-13 candidate)
  const out = /^Laws (\d{4}), ch\. (\d+), sec\. \d+$/.exec(cite ?? "");
  if (out) return `/acts/${out[1]}/${out[2]}`;
  const m = /^L(\d{2}), Ch\. (\d+), sec\. \d+$/.exec(cite ?? "");
  if (!m) return null;
  const year = 2000 + Number(m[1]) <= now ? 2000 + Number(m[1]) : 1900 + Number(m[1]);
  return `/acts/${year}/${m[2]}`;
}

/** What Council's condition adds to its row: the bracketed date or bound of "Conditionally Repealed (not before June
 * 30, 2020)"; nothing for a bare "conditionally repealed" or "(no date specified)". */
export function conditionWords(c: string | null | undefined): string | null {
  const m = /\(([^)]*)\)/.exec(c ?? "");
  return m && !/\bno dated? specified\b/i.test(m[1]) ? m[1] : null;
}

/** An act's page from the tool's "Laws 2026, ch. 18". */
export function lawsHref(law: string): string | null {
  const m = /^Laws (\d{4}), ch\. (\d+)$/.exec(law);
  return m ? `/acts/${m[1]}/${m[2]}` : null;
}

/** The rows in the page's four groups: still to come by date, on a condition, already undone by a later act, and the
 * dates already passed. */
export function repealGroups(rows: Repeal[]) {
  const undone = rows.filter((r) => r.undone_by.length);
  const live = rows.filter((r) => !r.undone_by.length);
  return {
    coming: live.filter((r) => r.date && !r.passed),
    conditional: live.filter((r) => !r.date),
    passed: live.filter((r) => r.date && r.passed),
    undone,
  };
}

function Law({ law }: { law: string }) {
  const href = lawsHref(law);
  return href ? <Link to={href}>{law}</Link> : <>{law}</>;
}

const lawList = (laws: string[]) =>
  laws.map((l, i) => (
    <span key={l}>
      {i > 0 && (i === laws.length - 1 ? " and " : ", ")}
      <Law law={l} />
    </span>
  ));

/** What the Date cell must say beside a date it cannot state as fact, a line each. A repeal a later act cancelled (38-672
 * for Jan 1, 2027) keeps its row under its date, so the date is marked cancelled. A date that is only Council's, where
 * a later act Council does not cite changed the session-law section that sets it, is doubtful: the cell names that act
 * and the compilation's date when it prints one, so the old date never reads as plain fact (41-608.04: Council's Jan 1,
 * 2027, where Laws 2026, ch. 134 moved the repeal to after December 31, 2031). A date an act states over Council's
 * (council_date) is the act's own: nothing to add. */
export function dateNote(
  r: Pick<Repeal, "changed_since" | "council_date" | "undone_by" | "printed_date" | "compilation_year">,
) {
  if (r.undone_by.length) return { doubtful: false, words: ["Cancelled"] };
  if (r.changed_since.length && !r.council_date) {
    const acts = r.changed_since.join(r.changed_since.length === 2 ? " and " : ", ");
    return {
      doubtful: true,
      words: [
        `Council's date, from before ${acts}; it may have moved`,
        ...(r.printed_date
          ? [
              `${r.compilation_year ? `The ${r.compilation_year} compilation` : "The compilation"} prints ${voteDate(r.printed_date)}`,
            ]
          : []),
      ],
    };
  }
  return null;
}

/** What has happened since Council's list, and what the compilation itself prints. */
function Since({ r }: { r: Repeal }) {
  const notes = [];
  if (r.date && r.condition) notes.push(<>Conditional: it waits on a condition as well as the date.</>);
  if (r.undone_by.length)
    notes.push(
      <>
        Undone: repealed by {lawList(r.undone_by)}
        {r.passed ? "; its date has passed" : ""}.
      </>,
    );
  else if (r.council_date)
    notes.push(
      <>
        Moved by {r.date_source} from {voteDate(r.council_date)}, the date Council's list gives.
      </>,
    );
  else if (r.changed_since.length)
    notes.push(
      <>
        Changed by {lawList(r.changed_since)}, which Council's list does not cite: the date given is Council's and may
        have moved.
      </>,
    );
  if (r.printed_date)
    notes.push(
      <>
        The compilation prints {voteDate(r.printed_date)} instead: <span className="unsure">check the act</span>.
      </>,
    );
  if (r.source === PRINTED)
    notes.push(
      <>
        Not on Council's list; {r.compilation_year ? `the ${r.compilation_year} compilation` : "the compilation"} prints{" "}
        <q>{r.printed}</q> under the heading.
      </>,
    );
  if (r.added_again?.length)
    notes.push(
      <>
        Added again after its date by {lawList(r.added_again)}: <span className="unsure">it may be law again</span> in
        that act's text.
      </>,
    );
  // a later whole-title compilation without it, made after the date: the repeal went ahead
  if (r.passed && r.not_listed_in && r.date && r.not_listed_in >= Number(r.date.slice(0, 4)))
    notes.push(<>Gone from the {r.not_listed_in} compilation.</>);
  if (!notes.length) return <span className="muted">—</span>;
  return (
    <>
      {notes.map((n, i) => (
        <span key={i} className="since-note">
          {n}{" "}
        </span>
      ))}
    </>
  );
}

function RepealTable({ rows, caption, when }: { rows: Repeal[]; caption: string; when: "date" | "condition" }) {
  return (
    <div className="table-wrap">
      <table className="stack-table">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            {when === "date" && <th>Date</th>}
            <th>Section</th>
            <th>Set by</th>
            <th>Since</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const act = sessionLawHref(r.act_citation);
            const note = dateNote(r);
            return (
              <tr key={`${r.section}-${r.date}-${r.citation}`}>
                {when === "date" && (
                  <td className="nowrap stack-head">
                    {voteDate(r.date) && note ? (
                      <>
                        <span className={note.doubtful ? "unsure" : "cancelled-date"}>{voteDate(r.date)}</span>
                        {note.words.map((w) => (
                          <span key={w} className="small muted since-note">
                            {w}
                          </span>
                        ))}
                      </>
                    ) : (
                      voteDate(r.date)
                    )}
                  </td>
                )}
                <td className={when === "date" ? "stack-wide" : "stack-head"} data-label="Section">
                  <Link to={`/ars/${encodeURIComponent(r.section)}`}>{r.section}</Link> {r.heading ?? r.subject ?? ""}
                  {r.citation !== r.section && <span className="small muted since-note">With all of {r.citation}</span>}
                  {when === "condition" && conditionWords(r.condition) && (
                    <span className="small since-note">Council gives: {conditionWords(r.condition)}</span>
                  )}
                </td>
                <td className="small" data-label="Set by">
                  {r.act_citation ? act ? <Link to={act}>{r.act_citation}</Link> : r.act_citation : "—"}
                </td>
                <td className="small stack-wide" data-label="Since">
                  <Since r={r} />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function Repeals() {
  const [params, setParams] = useSearchParams();
  const title = params.get("title") ?? "";
  // every row in one call (a span of dates would leave out the conditional repeals, which have none), and the title
  // asked passed to the tool, so its notes count the rows shown; the unfiltered call names the titles to choose from
  const res = useTool("get_scheduled_repeals", { limit: 2000, title: title || undefined });
  const every = useTool("get_scheduled_repeals", { limit: 2000 }, { enabled: !!title });
  const all: Repeal[] = (title ? every.data?.result : res.data?.result) ?? [];
  const titles = [...new Set(all.map((r) => r.title).filter((t): t is number => t != null))].toSorted((a, b) => a - b);
  const rows: Repeal[] = res.data?.result ?? [];
  const g = repealGroups(rows);
  const cov = res.data?.coverage as Record<string, any> | undefined;
  const list = cov?.council_list as string | undefined;
  const listUrl = rows.find((r) => r.source === list)?.source_url;
  const groups: [string, string, Repeal[], "date" | "condition", string][] = [
    ["coming", "Coming", g.coming, "date", "Repeals still to come, by date"],
    ["condition", "On a condition", g.conditional, "condition", "Repeals that wait on a condition, with no date"],
    ["undone", "Undone by a later act", g.undone, "date", "Repeals a later act has undone"],
    ["passed", "Dates passed", g.passed, "date", "Repeals whose dates have passed"],
  ];
  return (
    <div>
      <Entry
        title="Scheduled repeals"
        subject="The sections an act has set to be repealed on a later date, or once a condition is met: Legislative Council's list of statutory delayed repeals, and the repeals the compilation prints under a section's heading."
        finding={
          res.data?.result
            ? `${num(g.coming.length)} ${g.coming.length === 1 ? "section is" : "sections are"} still to be repealed on a date, and ${g.conditional.length ? num(g.conditional.length) : "none"} once a condition is met${title ? ` in Title ${title}` : ""}.`
            : null
        }
        vitals={
          res.data?.result
            ? [
                { label: "Coming", value: num(g.coming.length) },
                { label: "On a condition", value: num(g.conditional.length) },
                { label: "Undone", value: num(g.undone.length) },
                { label: "Dates passed", value: num(g.passed.length) },
              ]
            : undefined
        }
        caveats={res.data?.caveats}
        contents={
          res.data?.result
            ? groups
                .filter(([, , rs]) => rs.length)
                .map(([id, label, rs]) => ({ href: `#${id}`, label, count: rs.length }))
            : undefined
        }
      />
      {res.isPending ? (
        <Skeleton label="Reading the scheduled repeals…" shape="table" rows={12} />
      ) : res.error ? (
        <Failed what="the scheduled repeals" error={res.error} retry={() => res.refetch()} />
      ) : !rows.length && !title ? (
        <p className="muted">This index holds no scheduled repeals.</p>
      ) : (
        <>
          <form className="filters" onSubmit={(e) => e.preventDefault()}>
            <label htmlFor="repeal-title">Title</label>
            <select
              id="repeal-title"
              value={title}
              onChange={(e) => setParams(e.target.value ? { title: e.target.value } : {})}
            >
              <option value="">Every title</option>
              {titles.map((t) => (
                <option key={t} value={t}>
                  Title {t}
                </option>
              ))}
            </select>
          </form>
          {groups.map(([id, label, rs, when, caption]) =>
            rs.length ? (
              <section key={id} className="card" aria-labelledby={`${id}-h`}>
                <h2 id={`${id}-h`}>
                  <span id={id}>{label}</span> <span className="muted small">{num(rs.length)}</span>
                </h2>
                <RepealTable rows={rs} caption={caption} when={when} />
              </section>
            ) : null,
          )}
          {list && (
            <p className="small muted">
              Council's list: {listUrl ? <WebLink href={listUrl}>{list}</WebLink> : list}, reading the sessions through{" "}
              {cov?.council_through_session}. A date is the day the repeal takes effect.
            </p>
          )}
          <Coverage coverage={res.data?.coverage} />
        </>
      )}
    </div>
  );
}
