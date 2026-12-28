// Every legislative session in the Session Laws: dates, acts indexed, how well the act parser read them.
import { useMemo } from "react";
import { Failed } from "../components/Failed.tsx";
import { useTool } from "../api.ts";
import { Caveats } from "../components/Envelope.tsx";
import { NarrowNotes, NarrowWarnings } from "../components/Entry.tsx";
import { Info } from "../components/Info.tsx";
import { PartyControl } from "../components/PartyControl.tsx";
import { Link } from "react-router";
import { num, sessionName } from "../format.ts";
import { Skeleton } from "../components/Skeleton.tsx";
import { useParamGroup } from "../urlState.ts";
import { voteDate } from "../components/Votes.tsx";
import { councilNote, dateSourceWords, effectiveSourceWords, noGeneralDate } from "../sessionDates.ts";

type Row = {
  slug: string;
  year: number;
  legislature: number;
  session: string;
  convened: string | null;
  sine_die: string | null;
  general_effective_date: string | null;
  general_effective_date_source: string | null;
  convened_source?: string | null;
  sine_die_source?: string | null;
  /** present only while a session has not adjourned (builds from 2026-12-13): no sine die or general date yet */
  sine_die_note?: string | null;
  council_note?: string | null;
  source_note: string | null;
  acts_indexed: number | null;
  parser_recall: number | null;
};

/** The sessions in a sentence: "Of the 244 sessions, 58 were regular and 186 special; 213 have acts indexed." */
export function sessionsFinding(n: { count: number; regular: number; special: number; withActs: number }) {
  const kinds = [n.regular && `${num(n.regular)} were regular`, n.special && `${num(n.special)} special`].filter(
    Boolean,
  );
  const acts = n.withActs === n.count ? "every one has acts indexed" : `${num(n.withActs)} have acts indexed`;
  return `Of the ${num(n.count)} sessions, ${kinds.join(" and ")}; ${acts}.`;
}

/** A session's source note in a reader's words: the Wayback Machine by name. */
export const noteWords = (note: string) =>
  note
    .replace(/\blive and Wayback\b/g, "live and the Wayback Machine")
    .replace(/\(Wayback\)/g, "(the Wayback Machine)");

/** A date with how it is known beside it, or the words for a date the record does not give. */
function DateCell(props: { label: string; iso?: string | null; qualifier?: string | null; wide?: boolean }) {
  return (
    <td className={props.wide ? "stack-wide" : undefined} data-label={props.label}>
      {props.iso ? (
        <>
          <span className="nowrap">{voteDate(props.iso)}</span>
          {props.qualifier && <span className="muted small date-how"> ({props.qualifier})</span>}
        </>
      ) : (
        <span className="muted">not in the record</span>
      )}
    </td>
  );
}

export function Sessions() {
  const cov = useTool("coverage", { detail: true });
  const [f, update] = useParamGroup({ q: "", from: "", to: "", exceptions: "" });
  const { q, from, to } = f;
  const onlyExceptions = f.exceptions === "1";
  const setQ = (v: string) => update({ q: v });
  const setFrom = (v: string) => update({ from: v });
  const setTo = (v: string) => update({ to: v });
  const setOnlyExceptions = (on: boolean) => update({ exceptions: on ? "1" : "" });

  const s = cov.data?.result.sessions;
  const exceptions = useMemo(() => new Set<string>((s?.exceptions ?? []).map((e: Row) => e.slug)), [s]);
  const rows: Row[] = useMemo(() => {
    // newest first: the server lists them oldest first, so a year's later special sessions come before its regular one
    const all: Row[] = (s?.rows ?? []).toReversed();
    const needle = q.trim().toLowerCase();
    return all.filter(
      (r) =>
        (!onlyExceptions || exceptions.has(r.slug)) &&
        (!from || r.year >= Number(from)) &&
        (!to || r.year <= Number(to)) &&
        (!needle || `${r.slug} ${r.year} ${r.source_note ?? ""}`.toLowerCase().includes(needle)),
    );
  }, [s, q, from, to, onlyExceptions, exceptions]);

  const filtered = !!(q || from || to || onlyExceptions);
  const clear = () => {
    update({ q: "", from: "", to: "", exceptions: "" });
  };
  const decades = [...new Set(rows.map((r) => Math.floor(r.year / 10) * 10))];

  if (cov.isPending) return <Skeleton label="Reading the sessions…" shape="table" rows={12} heading />;
  if (cov.error) return <Failed what="the sessions" error={cov.error} retry={() => cov.refetch()} />;

  const all: Row[] = s.rows ?? [];
  const regular = all.filter((r) => /regular/i.test(r.session)).length;
  const special = all.length - regular;
  const allDecades = [...new Set(all.map((r) => Math.floor(r.year / 10) * 10))].toReversed();

  return (
    <div className="almanac" data-world="almanac">
      <div className="entry-run">
        <p className="crumbs">Every session in the Session Laws, newest first</p>
      </div>
      {/* the decades down the window's edge on a wide screen, as an almanac's printed tabs */}
      <nav className="year-index" aria-label="Sessions by decade">
        <ul>
          {allDecades.map((d) => (
            <li key={d}>
              <a href={`#decade-${d}`}>{d}s</a>
            </li>
          ))}
        </ul>
      </nav>
      <div className="entry">
        <div className="entry-main">
          <h1>
            Sessions{" "}
            <span className="entry-year">
              {s.year_from}–{s.year_to}
            </span>
          </h1>
          <NarrowWarnings caveats={cov.data.caveats} />
          <p className="entry-finding">
            {sessionsFinding({ count: s.count, regular, special, withActs: s.with_acts })}
          </p>
          <dl className="vitals">
            <div>
              <dt>Sessions</dt>
              <dd>{num(s.count)}</dd>
            </div>
            <div>
              <dt>Regular</dt>
              <dd>{num(regular)}</dd>
            </div>
            <div>
              <dt>Special</dt>
              <dd>{num(special)}</dd>
            </div>
            <div>
              <dt>With acts indexed</dt>
              <dd>{num(s.with_acts)}</dd>
            </div>
            <div>
              <dt>Acts and resolutions</dt>
              <dd>{num(s.acts_indexed)}</dd>
            </div>
            <div>
              <dt>Exceptions</dt>
              <dd>{num(s.exceptions_total)}</dd>
            </div>
          </dl>
          <NarrowNotes caveats={cov.data.caveats} />
        </div>
        <aside className="entry-side" aria-label="Notes">
          <div className="entry-caveats-wide">
            <Caveats caveats={cov.data.caveats} inline />
          </div>
          <p className="small">
            When each session convened and adjourned sine die, and the day its laws took effect, newest first.
          </p>
        </aside>
      </div>

      <div className="filters">
        <input
          type="search"
          placeholder="Filter by name, year or note"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          aria-label="Filter sessions by name, year or note"
        />
        <label>
          From{" "}
          <input
            type="number"
            inputMode="numeric"
            value={from}
            onChange={(e) => setFrom(e.target.value)}
            placeholder={String(s.year_from)}
          />
        </label>
        <label>
          To{" "}
          <input
            type="number"
            inputMode="numeric"
            value={to}
            onChange={(e) => setTo(e.target.value)}
            placeholder={String(s.year_to)}
          />
        </label>
        <label className="check-label">
          <input type="checkbox" checked={onlyExceptions} onChange={(e) => setOnlyExceptions(e.target.checked)} />
          Exceptions only ({s.exceptions_total})
        </label>
        <span className="muted small" role="status">
          {num(rows.length)} shown
        </span>
        {filtered && (
          <button type="button" className="link small" onClick={clear}>
            Clear the filters
          </button>
        )}
        <p className="small muted filters-note">
          An exception is a session whose record differs from the rest: changes not all read, no acts, or dates from an
          unusual source. Each says why under its name. A general effective date marked “91 days after sine die” is
          worked out by the constitution's rule (Ariz. Const. art. IV, pt. 1, § 1(3)); one marked “as printed” is the
          Session Laws' own; a special session's from 1989 on is Legislative Council's, and where Council gives none the
          session has no general date (an act without a date of its own is uncertain).
        </p>
      </div>

      {decades.length > 1 && (
        <nav className="decades small" aria-label="Jump to a decade">
          {decades.map((d) => (
            <a key={d} href={`#decade-${d}`}>
              {d}s
            </a>
          ))}
        </nav>
      )}

      {rows.length === 0 ? (
        <p className="muted">
          No session matches these filters.{" "}
          <button type="button" className="link" onClick={clear}>
            Clear the filters
          </button>
        </p>
      ) : (
        <section className="card">
          <table className="sessions stack-table">
            <caption className="sr-only">Arizona legislative sessions, newest first</caption>
            <thead>
              <tr>
                <th>Year</th>
                <th>Session</th>
                <th>Convened</th>
                <th>Sine die</th>
                <th>General effective date</th>
                <th className="r">Acts</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => {
                const decade = Math.floor(r.year / 10) * 10;
                const firstOfDecade = i === 0 || Math.floor(rows[i - 1].year / 10) * 10 !== decade;
                return (
                  <tr
                    key={r.slug}
                    id={firstOfDecade ? `decade-${decade}` : undefined}
                    className={exceptions.has(r.slug) ? "exception" : ""}
                  >
                    <td className="stack-hide">{r.year}</td>
                    <td className="stack-head">
                      {exceptions.has(r.slug) && <span className="flag">exception</span>}
                      <Link to={`/sessions/${encodeURIComponent(r.slug)}`}>{sessionName(r)}</Link>
                      <span className="stack-year muted"> {r.year}</span>
                      {councilNote(r) && (
                        <div className="small council-note">Legislative Council: “{councilNote(r)}”</div>
                      )}
                      {/* an exception's note is why it is one, so it is read, not hovered; another session's stays a note */}
                      {r.source_note &&
                        (exceptions.has(r.slug) ? (
                          <div className="small muted exception-why">{noteWords(r.source_note)}</div>
                        ) : (
                          <Info label={`Note on ${sessionName(r)}`} text={noteWords(r.source_note)} />
                        ))}
                    </td>
                    {!r.convened && !r.sine_die && !r.general_effective_date && !r.sine_die_note ? (
                      <td colSpan={3} className="muted stack-wide" data-label="Dates">
                        Dates not in the record
                      </td>
                    ) : (
                      <>
                        <DateCell label="Convened" iso={r.convened} qualifier={dateSourceWords(r.convened_source)} />
                        {!r.sine_die && r.sine_die_note ? (
                          <td data-label="Sine die">
                            <span className="muted">not yet: the session has not adjourned</span>
                          </td>
                        ) : (
                          <DateCell label="Sine die" iso={r.sine_die} qualifier={dateSourceWords(r.sine_die_source)} />
                        )}
                        {!r.general_effective_date && r.sine_die_note ? (
                          <td className="stack-wide" data-label="General effective date">
                            <span className="muted">not until the session adjourns</span>
                          </td>
                        ) : noGeneralDate(r) ? (
                          <td className="stack-wide" data-label="General effective date">
                            <span className="muted">none: Legislative Council gives no general date</span>
                          </td>
                        ) : (
                          <DateCell
                            label="General effective date"
                            iso={r.general_effective_date}
                            qualifier={effectiveSourceWords(r.general_effective_date_source)}
                            wide
                          />
                        )}
                      </>
                    )}
                    <td className="r" data-label="Acts">
                      {r.acts_indexed ? num(r.acts_indexed) : <span className="muted">none</span>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </section>
      )}
      {/* the reader's answer (the dates) comes first; who held each chamber follows it */}
      <PartyControl rows={s.rows ?? []} />
    </div>
  );
}
