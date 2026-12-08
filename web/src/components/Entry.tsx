// An almanac entry's opening (DESIGN.md, The entry opening): the running head, the title with its key in the spot
// green, the subject under it, one sentence of what the record shows, the vital statistics, and a rail of the
// answer's caveats over the page's contents. On a wide screen the caveats are the rail; on a narrow one the warnings
// stay above the finding and the other notes fold into one line under the figures, one copy shown at a time.
import type { ReactNode } from "react";
import type { Caveat } from "../api.ts";
import { Caveats, kind } from "./Envelope.tsx";
import { num, voteDate } from "../format.ts";

/** A vitals cell: its label, its figure, and what the figure is or how it is known, in small type under it. */
export type Vital = { label: string; value: ReactNode; note?: ReactNode };

/** A contents entry: a link to a section of the page, with its count where the page holds one. */
export type ContentsItem = { href: string; label: string; count?: number | null };

export function Entry({
  run,
  title,
  titleKey,
  subject,
  finding,
  vitals,
  caveats,
  contents,
  side,
}: {
  /** the running head: crumbs, and the way on */
  run?: ReactNode;
  title: ReactNode;
  /** the entry's key inside the h1 (a year, a span of years) */
  titleKey?: ReactNode;
  subject?: ReactNode;
  finding?: ReactNode;
  vitals?: Vital[];
  caveats?: Caveat[];
  contents?: ContentsItem[];
  /** anything else for the rail, under the contents */
  side?: ReactNode;
}) {
  const shown = vitals?.filter((v) => v.value != null && v.value !== "") ?? [];
  return (
    <>
      {run && <div className="entry-run">{run}</div>}
      <div className="entry">
        <div className="entry-main">
          <h1>
            {title}
            {/* the space is outside the key, which never breaks, so a long title can wrap before it */}
            {titleKey != null && (
              <>
                {" "}
                <span className="entry-year">{titleKey}</span>
              </>
            )}
          </h1>
          {subject && <p className="entry-subject">{subject}</p>}
          <NarrowWarnings caveats={caveats} />
          {finding && <p className="entry-finding">{finding}</p>}
          {shown.length > 0 && (
            <dl className="vitals">
              {shown.map((v) => (
                <div key={v.label}>
                  <dt>{v.label}</dt>
                  <dd>
                    {v.value}
                    {v.note && <small>{v.note}</small>}
                  </dd>
                </div>
              ))}
            </dl>
          )}
          <NarrowNotes caveats={caveats} />
        </div>
        <aside className="entry-side" aria-label="Notes and contents">
          <div className="entry-caveats-wide">
            <Caveats caveats={caveats} inline />
          </div>
          {contents && contents.length > 0 && (
            <nav className="entry-contents" aria-label="On this page">
              {contents.map((c) => (
                <a key={c.href} href={c.href}>
                  {c.label}
                  {c.count != null && <span className="tab-count">{num(c.count)}</span>}
                </a>
              ))}
            </nav>
          )}
          {side}
        </aside>
      </div>
    </>
  );
}

/** A date as a vitals cell: the month and day as the figure, the year (and how the date is known) under it. */
export function dayVital(label: string, iso: string | null | undefined, how?: string | null): Vital {
  const words = iso ? (voteDate(iso) ?? iso) : null;
  if (!words) return { label, value: null };
  const [md, year] = words.split(/,\s*/);
  return { label, value: md, note: [year, how].filter(Boolean).join(", ") || undefined };
}

/** On a narrow screen, the warnings, open above the finding: they change what the figures under them mean. */
export function NarrowWarnings({ caveats }: { caveats?: Caveat[] }) {
  const warns = caveats?.filter((c) => kind(c) === "warn") ?? [];
  if (!warns.length) return null;
  return (
    <div className="entry-caveats-narrow">
      <Caveats caveats={warns} inline />
    </div>
  );
}

/** On a narrow screen, the other notes, folded into one line under the figures; opened, each is shown whole. */
export function NarrowNotes({ caveats }: { caveats?: Caveat[] }) {
  const notes = caveats?.filter((c) => kind(c) !== "warn") ?? [];
  if (!notes.length) return null;
  return (
    <details className="entry-caveats-narrow entry-notes">
      <summary>{notesLine(notes.length)}</summary>
      <Caveats caveats={notes} inline whole />
    </details>
  );
}

/** The folded notes' line on a narrow screen: "1 note on this page", "3 notes on this page". */
export function notesLine(n: number) {
  return `${n} ${n === 1 ? "note" : "notes"} on this page`;
}
