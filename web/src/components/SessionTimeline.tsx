// A session's weeks on one axis, from convening to sine die: the floor roll calls of each week above the line and
// the governor's vetoes below it (coverage's timeline, a few KB per session). Its title is what the weeks show;
// every week's figures are also in a table under it.
import { useTool } from "../api.ts";
import { num, voteDate } from "../format.ts";

export type TimelineDay = { date: string; roll_calls: { senate: number; house: number }; vetoes: number };
export type Timeline = {
  session: string;
  held: { roll_calls: boolean; vetoes: boolean; acts_signed: boolean };
  undated: { roll_calls: number; vetoes: number; acts_signed: number };
  dates: TimelineDay[];
};
export type Week = { start: string; rollCalls: number; vetoes: number };

const DAY = 86_400_000;
const at = (iso: string) => Date.parse(iso.slice(0, 10));
const isoOf = (t: number) => new Date(t).toISOString().slice(0, 10);

/** The session's days put into weeks counted from its first day (convening, else its first dated event) to its last
 * (sine die, else its last event); a date outside them still lands in the first or last week. */
export function weeksOf(t: Timeline, convened?: string | null, sineDie?: string | null): Week[] {
  const times = t.dates.map((d) => at(d.date)).filter((x) => !Number.isNaN(x));
  if (!times.length) return [];
  const first = convened && !Number.isNaN(at(convened)) ? Math.min(at(convened), ...times) : Math.min(...times);
  const last = sineDie && !Number.isNaN(at(sineDie)) ? Math.max(at(sineDie), ...times) : Math.max(...times);
  const n = Math.floor((last - first) / DAY / 7) + 1;
  const weeks: Week[] = Array.from({ length: n }, (_, i) => ({
    start: isoOf(first + i * 7 * DAY),
    rollCalls: 0,
    vetoes: 0,
  }));
  for (const d of t.dates) {
    const i = Math.min(n - 1, Math.max(0, Math.floor((at(d.date) - first) / DAY / 7)));
    weeks[i].rollCalls += d.roll_calls.senate + d.roll_calls.house;
    weeks[i].vetoes += d.vetoes;
  }
  return weeks;
}

const MONTH = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
];
const monthOf = (iso: string) => MONTH[Number(iso.slice(5, 7)) - 1];

/** What the weeks show, as the chart's title: the week the roll calls peaked, and the months (by each veto's own
 * date) that hold most of the vetoes. */
export function timelineFinding(weeks: Week[], t: Pick<Timeline, "held" | "dates">): string | null {
  const parts: string[] = [];
  const peak = weeks.reduce<Week | null>((best, w) => (w.rollCalls > (best?.rollCalls ?? 0) ? w : best), null);
  if (t.held.roll_calls && peak)
    parts.push(`The floor was busiest the week of ${voteDate(peak.start)}, with ${num(peak.rollCalls)} roll calls`);
  const byMonth = new Map<string, number>();
  for (const d of t.dates) if (d.vetoes) byMonth.set(monthOf(d.date), (byMonth.get(monthOf(d.date)) ?? 0) + d.vetoes);
  const total = [...byMonth.values()].reduce((a, n) => a + n, 0);
  if (t.held.vetoes && total) {
    // the fewest months that hold over half of them, said in calendar order
    const most: string[] = [];
    let sum = 0;
    for (const [m, v] of [...byMonth].toSorted((a, b) => b[1] - a[1])) {
      if (sum * 2 > total) break;
      most.push(m);
      sum += v;
    }
    const months = MONTH.filter((m) => most.includes(m));
    const said = months.length > 1 ? `${months.slice(0, -1).join(", ")} and ${months.at(-1)}` : months[0];
    // no total: the vetoes counted here are the letters and journal entries with a date, which can differ from
    // the bills the vitals count as vetoed
    parts.push(
      total === 1
        ? `the one veto came in ${said}`
        : byMonth.size === 1
          ? `every veto came in ${said}`
          : `most vetoes came in ${said}`,
    );
  }
  if (!parts.length) return null;
  const s = parts.join("; ");
  return `${s.charAt(0).toUpperCase()}${s.slice(1)}.`;
}

export function SessionTimeline({
  slug,
  convened,
  sineDie,
}: {
  slug: string;
  convened?: string | null;
  sineDie?: string | null;
}) {
  const res = useTool("coverage", { session: slug, timeline: true });
  const t: Timeline | undefined = (res.data?.result?.timeline as Timeline[] | undefined)?.find(
    (x) => x.session === slug,
  );
  // a failed or missing timeline is left out: the vitals above carry the counts, and each section its own list
  if (!t || (!t.held.roll_calls && !t.held.vetoes)) return null;
  const weeks = weeksOf(t, convened, sineDie);
  if (weeks.length < 3) return null;
  const finding = timelineFinding(weeks, t);
  const top = Math.max(1, ...weeks.map((w) => w.rollCalls));
  const topVetoes = Math.max(1, ...weeks.map((w) => w.vetoes));
  const cols = `repeat(${weeks.length}, minmax(0, 1fr))`;
  // the week the session adjourned sine die is labelled so (a veto signed after it sits to its right); the months
  // label the rest
  const sineWeek =
    sineDie && !Number.isNaN(at(sineDie)) ? Math.floor((at(sineDie) - at(weeks[0].start)) / DAY / 7) : -1;
  const labels = weeks.map((w, i) =>
    i === sineWeek
      ? "Sine die"
      : (i === 0 || monthOf(w.start) !== monthOf(weeks[i - 1].start)) && (sineWeek < 0 || Math.abs(i - sineWeek) > 2)
        ? monthOf(w.start).slice(0, 3)
        : "",
  );
  const missing = [
    !t.held.roll_calls && "no roll calls are held for this session",
    !t.held.vetoes && "no vetoes are held for it",
    t.undated.roll_calls > 0 && `${num(t.undated.roll_calls)} roll calls have no date and are not drawn`,
    t.undated.vetoes > 0 && `${num(t.undated.vetoes)} vetoes have no date and are not drawn`,
  ].filter(Boolean) as string[];
  return (
    <figure className="weeks">
      <figcaption>
        {finding && <h2 className="weeks-finding">{finding}</h2>}
        <p className="small">
          Each column is a week of the session, from {voteDate(weeks[0].start)}.{" "}
          {t.held.roll_calls && t.held.vetoes
            ? "Above the line, the floor roll calls in both chambers; below it, the governor's vetoes by their dates."
            : t.held.roll_calls
              ? "The bars are the floor roll calls in both chambers."
              : "The marks below the line are the governor's vetoes, by their dates."}
          {missing.length > 0 && ` ${missing.join("; ").replace(/^./, (c) => c.toUpperCase())}.`}
        </p>
      </figcaption>
      {/* no roll calls held: no empty band above the line, only the line */}
      {t.held.roll_calls ? (
        <div className="weeks-chart" aria-hidden="true" style={{ gridTemplateColumns: cols }}>
          {weeks.map((w) => (
            <div key={w.start} className="week">
              <span className="week-votes" style={{ height: `${(w.rollCalls / top) * 100}%` }} />
            </div>
          ))}
        </div>
      ) : (
        <div className="weeks-line" aria-hidden="true" />
      )}
      <div className="weeks-chart weeks-below" aria-hidden="true" style={{ gridTemplateColumns: cols }}>
        {weeks.map((w) => (
          <div key={w.start} className="week">
            <span className="week-vetoes" style={{ height: `${(w.vetoes / topVetoes) * 100}%` }} />
          </div>
        ))}
      </div>
      <div className="weeks-months" aria-hidden="true" style={{ gridTemplateColumns: cols }}>
        {labels.map((l, i) => (
          <span key={i}>{l}</span>
        ))}
      </div>
      <details className="weeks-table">
        <summary>The weeks in figures</summary>
        <div className="table-wrap">
          <table>
            <caption className="sr-only">Floor roll calls and vetoes by week of the session</caption>
            <thead>
              <tr>
                <th>Week of</th>
                {t.held.roll_calls && <th className="r">Roll calls</th>}
                {t.held.vetoes && <th className="r">Vetoes</th>}
              </tr>
            </thead>
            <tbody>
              {weeks.map((w) => (
                <tr key={w.start}>
                  <td>{voteDate(w.start)}</td>
                  {t.held.roll_calls && <td className="r">{num(w.rollCalls)}</td>}
                  {t.held.vetoes && <td className="r">{num(w.vetoes)}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}
