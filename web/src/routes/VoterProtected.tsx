// The sections the voters enacted or amended by initiative or referendum, which Proposition 105 (1998) protects:
// Legislative Council's list (get_voter_protected), by measure, with the later acts Council lists against each.
import { Link } from "react-router";
import { useTool, type Caveat } from "../api.ts";
import { Entry } from "../components/Entry.tsx";
import { Coverage } from "../components/Envelope.tsx";
import { Failed } from "../components/Failed.tsx";
import { Skeleton } from "../components/Skeleton.tsx";
import { Info } from "../components/Info.tsx";
import { WebLink } from "../components/WebLink.tsx";
import { num } from "../format.ts";

type Measure = { election: number; proposition: number; kind: string | null; subject: string | null };
export type LaterAction = {
  text: string;
  year: number | null;
  action: string | null;
  session_law?: { year: number; chapter: number; section: string; special_session: string | null } | null;
  measure?: { election: number; proposition: number; section: string } | null;
};
export type Protected = {
  section: string;
  action: string;
  measure: Measure;
  later_action: LaterAction[];
  /** "section", or a whole "article", "chapter" or "title" with its label ("Title 38, chapter 38, article 4") */
  unit?: string;
  title?: number;
  label?: string;
  /** where the section has more than one version in force (13-1204) */
  version?: number;
  /** where the index corrected Council's listing, the reason in words */
  corrected?: string;
};

/** A later action's page: a regular session's act, or the measure; nothing for a special session's act, whose
 * session the year alone does not name. */
export function laterHref(a: LaterAction): string | null {
  if (a.session_law && !a.session_law.special_session) return `/acts/${a.session_law.year}/${a.session_law.chapter}`;
  if (a.measure) return `/ballot-measures/${a.measure.election}/${a.measure.proposition}`;
  return null;
}

/** The rows by measure, the newest election first, each measure's sections in their order. */
export function byMeasure(rows: Protected[]): { measure: Measure; rows: Protected[] }[] {
  const out = new Map<string, { measure: Measure; rows: Protected[] }>();
  for (const r of rows) {
    // Council's fund mark can ride on the year ("2006 $"): the election is the year alone
    const measure = { ...r.measure, election: Number.parseInt(String(r.measure.election), 10) };
    const k = `${measure.election}-${measure.proposition}`;
    if (!out.has(k)) out.set(k, { measure, rows: [] });
    const g = out.get(k)!;
    // a listing Council prints twice word for word is shown once
    const same = (x: Protected) =>
      x.section === r.section &&
      x.action === r.action &&
      JSON.stringify(x.later_action) === JSON.stringify(r.later_action);
    if (!g.rows.some(same)) g.rows.push(r);
  }
  return [...out.values()].toSorted(
    (a, b) => b.measure.election - a.measure.election || a.measure.proposition - b.measure.proposition,
  );
}

/** A section's link; a whole title, chapter or article by its label ("Title 38, chapter 38, article 4"), linked to
 * its title (an older answer, with no unit, names it "T38, C38, A4"). */
function SectionCell({ r }: { r: Protected }) {
  const title = r.title ?? Number(/^T(\d+)\b/.exec(r.section)?.[1] ?? Number.NaN);
  if ((r.unit && r.unit !== "section") || (!Number.isNaN(title) && !r.unit))
    return <Link to={`/titles/${title}`}>{r.label ?? r.section}</Link>;
  return (
    <>
      <Link to={`/ars/${encodeURIComponent(r.section)}`}>{r.section}</Link>
      {r.version != null && <span className="muted small"> version {r.version}</span>}
    </>
  );
}

const KIND: Record<string, string> = { initiative: "Initiative", referendum: "Referendum" };

export function VoterProtected() {
  const res = useTool("get_voter_protected", { limit: 2000 });
  const rows: Protected[] = res.data?.result?.sections ?? [];
  const groups = byMeasure(rows);
  const cov = res.data?.coverage as { source?: string; source_url?: string; sections?: number } | undefined;
  const changed = rows.filter((r) => r.later_action.length).length;
  return (
    <div>
      <Entry
        title="Voter-protected sections"
        subject="The sections the voters enacted or amended by initiative or referendum. Under Proposition 105 (1998), the Legislature may amend such a section only by three-fourths of each house and only to further the measure's purpose, and may not repeal it."
        finding={
          rows.length
            ? `${num(cov?.sections ?? new Set(rows.map((r) => r.section)).size)} sections from ${num(groups.length)} measures; ${num(changed)} of the listings name a later act or measure that changed the section.`
            : null
        }
        caveats={res.data?.caveats as Caveat[] | undefined}
      />
      {res.isPending ? (
        <Skeleton label="Reading the voter-protected sections…" shape="table" rows={12} />
      ) : res.error ? (
        <Failed what="the voter-protected sections" error={res.error} retry={() => res.refetch()} />
      ) : !rows.length ? (
        <p className="muted">This index holds no list of voter-protected sections.</p>
      ) : (
        <>
          {groups.map(({ measure: m, rows: rs }) => {
            const id = `prop-${m.election}-${m.proposition}`;
            return (
              <section key={id} className="card" aria-labelledby={`${id}-h`}>
                <h2 id={`${id}-h`}>
                  <span id={id}>
                    <Link to={`/ballot-measures/${m.election}/${m.proposition}`}>
                      Proposition {m.proposition}, {m.election}
                    </Link>
                  </span>
                  {m.subject && <span className="muted small"> {m.subject}</span>}
                </h2>
                {m.kind && <p className="small muted">{KIND[m.kind] ?? m.kind}</p>}
                <div className="table-wrap">
                  <table className="stack-table">
                    <caption className="sr-only">
                      The sections Proposition {m.proposition} of {m.election} enacted or changed
                    </caption>
                    <thead>
                      <tr>
                        <th>Section</th>
                        <th>By the measure</th>
                        <th>Changed since</th>
                      </tr>
                    </thead>
                    <tbody>
                      {rs.map((r, i) => (
                        <tr key={`${r.section}-${i}`}>
                          <td className="stack-head">
                            <SectionCell r={r} />
                            {r.corrected && (
                              <>
                                {" "}
                                <Info label={`The correction to ${r.label ?? r.section}`} text={r.corrected} />
                              </>
                            )}
                          </td>
                          <td data-label="By the measure">{r.action}</td>
                          <td className="small stack-wide" data-label="Changed since">
                            {r.later_action.length ? (
                              r.later_action.map((a, j) => {
                                const href = laterHref(a);
                                return (
                                  <span key={j} className="since-note">
                                    {href ? <Link to={href}>{a.text}</Link> : a.text}
                                  </span>
                                );
                              })
                            ) : (
                              <span className="muted">—</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            );
          })}
          {cov?.source && (
            <p className="small muted">
              Council's list: {cov.source_url ? <WebLink href={cov.source_url}>{cov.source}</WebLink> : cov.source}.
              Each later change is as Council prints it.
            </p>
          )}
          <Coverage coverage={res.data?.coverage} />
        </>
      )}
    </div>
  );
}
