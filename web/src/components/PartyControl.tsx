// Party control across the legislatures: for each chamber, the Republicans' share of the seats as a step line
// over a line at half, washed in the majority's colour. The counts are the session rosters' (coverage
// rows' `seats`), so a roster that misses a member or lists a successor can total other than the chamber's size.
import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { ChartTip, useWidth, type Tip } from "./Chart.tsx";
import { num, sessionName } from "../format.ts";
import { chamberSize, partyName, partyRank } from "./Hemicycle.tsx";

type Seats = Record<string, Record<string, number>>;
export type SeatRow = {
  slug: string;
  year: number;
  legislature: number;
  session: string;
  seats?: Seats;
  seats_from?: string;
};

/** One session per legislature: its first with a roster of its own. */
export function byLegislature(rows: SeatRow[]) {
  const out = new Map<number, SeatRow>();
  for (const r of rows) if (r.seats && !r.seats_from && !out.has(r.legislature)) out.set(r.legislature, r);
  return [...out.values()].toSorted((a, b) => a.legislature - b.legislature);
}

/** "Republicans 17, Democrats 13", the larger side first. */
export function seatWords(counts: Record<string, number>) {
  return Object.entries(counts)
    .toSorted((a, b) => b[1] - a[1] || partyRank(a[0]) - partyRank(b[0]))
    .map(([p, n]) => `${partyName(p)} ${num(n)}`)
    .join(", ");
}

/** The Republicans' share of a chamber's seats in one legislature, and whether its roster is short or long. */
function shareOf(r: SeatRow, chamber: "senate" | "house") {
  const counts = r.seats?.[chamber] ?? {};
  const total = Object.values(counts).reduce((a, b) => a + b, 0);
  if (!total) return null;
  const size = chamberSize(r.slug, chamber);
  return { r, counts, share: (100 * (counts.R ?? 0)) / total, doubtful: size != null && size !== total };
}

type Share = NonNullable<ReturnType<typeof shareOf>>;
const majority = (s: Share) => {
  const d = s.counts.D ?? 0;
  const r = s.counts.R ?? 0;
  return r > d ? "R" : d > r ? "D" : "";
};

/** "Republicans have held the Senate since 2003": the current majority and the legislature its run began. */
export function controlSince(shares: Share[]) {
  const last = shares[shares.length - 1];
  const party = majority(last);
  if (!party) return { party: "", since: last.r.year };
  let i = shares.length - 1;
  while (i > 0 && majority(shares[i - 1]) === party) i--;
  return { party, since: shares[i].r.year };
}

const who = (p: string) => (p === "R" ? "Republicans" : "Democrats");
const side = (s: Share) => (s.share > 50 ? "r" : s.share < 50 ? "d" : "even");

/** The headline over both chambers. */
export function controlHeadline(senate: Share[], house: Share[]) {
  const s = controlSince(senate);
  const h = controlSince(house);
  if (!s.party || !h.party) {
    const tied = !s.party ? "Senate" : "House";
    const other = !s.party ? h : s;
    return `The ${tied} is tied; ${who(other.party)} have held the ${tied === "Senate" ? "House" : "Senate"} since ${other.since}.`;
  }
  if (s.party === h.party) {
    return s.since === h.since
      ? `${who(s.party)} have held both chambers since ${s.since}.`
      : `${who(s.party)} have held the House since ${h.since} and the Senate since ${s.since}.`;
  }
  return `${who(s.party)} hold the Senate (since ${s.since}) and ${who(h.party)} the House (since ${h.since}).`;
}

const TOP = 18;
const PLOT = 120;
const PAD_L = 52;
const PAD_R = 12;

function ShareChart({ rows, chamber }: { rows: SeatRow[]; chamber: "senate" | "house" }) {
  const navigate = useNavigate();
  const [ref, width] = useWidth<HTMLDivElement>();
  const [at, setAt] = useState<number | null>(null);
  const shares = rows.map((r) => shareOf(r, chamber)).filter((s): s is Share => s != null);
  if (shares.length < 2) return null;
  const first = shares[0].r.year;
  // a legislature's line runs from its year to the next one's; the last runs two years
  const end = shares[shares.length - 1].r.year + 2;
  const x = (year: number) => PAD_L + ((year - first) / (end - first)) * (width - PAD_L - PAD_R);
  const y = (share: number) => TOP + ((100 - share) / 100) * PLOT;
  const mid = y(50);
  const height = TOP + PLOT + 26;
  // where the majority changed hands (a tie does not hand it over)
  const flips = shares.flatMap((s, i) => {
    const m = majority(s);
    const prev = shares.slice(0, i).findLast((p) => majority(p));
    return i > 0 && m && prev && majority(prev) !== m ? [s] : [];
  });
  // a flip's label ("R 1967", about 46px) sits right of its step, or left of it near the right edge; it is kept
  // where it clears the last label on its side, and the rest are in the tooltip and the table
  const LABEL_W = 46;
  const place = (fx: number) =>
    fx + 4 + LABEL_W > width - PAD_R ? { left: fx - 4 - LABEL_W, atEnd: true } : { left: fx + 4, atEnd: false };
  const lastRight: Record<string, number> = {};
  const labelled = flips.flatMap((s) => {
    const k = majority(s);
    const fx = x(s.r.year);
    const p = place(fx);
    if (lastRight[k] != null && p.left < lastRight[k] + 8) return [];
    lastRight[k] = p.left + LABEL_W;
    return [{ s, fx, atEnd: p.atEnd }];
  });
  const decades = [];
  for (let yr = Math.ceil(first / 20) * 20; yr < end; yr += 20) decades.push(yr);
  const nearest = (px: number) => {
    let best = 0;
    shares.forEach((s, i) => {
      if (x(s.r.year) <= px) best = i;
    });
    return best;
  };
  const cur = at == null ? null : shares[at];
  const tip: Tip = cur
    ? {
        x: x(cur.r.year) + (x(cur.r.year + 2) - x(cur.r.year)) / 2,
        y: TOP + 4,
        lines: [
          seatWords(cur.counts),
          `${sessionName(cur.r).split(",")[0]}, ${cur.r.year}`,
          ...(cur.doubtful ? ["The roster lists more or fewer members than the seats"] : []),
        ],
      }
    : null;
  return (
    <div
      className="chart-box"
      ref={ref}
      onPointerMove={(e) => setAt(nearest(e.clientX - e.currentTarget.getBoundingClientRect().left))}
      onPointerLeave={() => setAt(null)}
      onClick={() => cur && navigate(`/sessions/${encodeURIComponent(cur.r.slug)}`)}
    >
      <svg width={width} height={height} aria-hidden="true">
        {[0, 25, 75, 100].map((v) => (
          <line key={v} x1={PAD_L} x2={width - PAD_R} y1={y(v)} y2={y(v)} className="chart-grid" />
        ))}
        {[
          [100, "All R"],
          [75, "75% R"],
          [50, "Half"],
          [25, "75% D"],
          [0, "All D"],
        ].map(([v, label]) => (
          <text key={v} x={PAD_L - 8} y={y(v as number) + 4} textAnchor="end" className="chart-tick">
            {label}
          </text>
        ))}
        {/* the wash between the line and the majority line, in the colour of the side that held it */}
        {shares.map((s, i) => {
          const x0 = x(s.r.year);
          const x1 = i < shares.length - 1 ? x(shares[i + 1].r.year) : x(end);
          const yy = y(s.share);
          return (
            <rect
              key={`w${s.r.slug}`}
              x={x0}
              width={Math.max(0, x1 - x0)}
              y={Math.min(yy, mid)}
              height={Math.abs(yy - mid)}
              className={`share-wash ${side(s)}`}
            />
          );
        })}
        <line x1={PAD_L} x2={width - PAD_R} y1={mid} y2={mid} className="chart-even" />
        {/* the line itself, a step per legislature, each step in its majority's colour */}
        {shares.map((s, i) => {
          const x0 = x(s.r.year);
          const x1 = i < shares.length - 1 ? x(shares[i + 1].r.year) : x(end);
          const next = shares[i + 1];
          return (
            <g key={s.r.slug} className={`share-step ${side(s)}${s.doubtful ? " doubtful" : ""}`}>
              <line x1={x0} x2={x1} y1={y(s.share)} y2={y(s.share)} />
              {next && <line x1={x1} x2={x1} y1={y(s.share)} y2={y(next.share)} className="share-riser" />}
            </g>
          );
        })}
        {labelled.map(({ s, fx, atEnd }) => (
          <text
            key={`f${s.r.slug}`}
            x={atEnd ? fx - 4 : fx + 4}
            y={majority(s) === "R" ? TOP - 6 : TOP + PLOT - 6}
            textAnchor={atEnd ? "end" : "start"}
            className="chart-note"
          >
            {majority(s)} {s.r.year}
          </text>
        ))}
        {decades.map((yr) => (
          <text key={yr} x={x(yr)} y={TOP + PLOT + 20} textAnchor="middle" className="chart-tick">
            {yr}
          </text>
        ))}
        {cur && <line x1={tip!.x} x2={tip!.x} y1={TOP} y2={TOP + PLOT} className="chart-crosshair" />}
      </svg>
      <ChartTip tip={tip} width={width} />
    </div>
  );
}

/** "Republicans 17, Democrats 13", and the roster's total where it is not the chamber's size. */
export function chamberWords(r: SeatRow, chamber: "senate" | "house") {
  const counts = r.seats?.[chamber] ?? {};
  const total = Object.values(counts).reduce((a, b) => a + b, 0);
  if (!total) return "not known";
  const size = chamberSize(r.slug, chamber);
  const off = size != null && size !== total ? ` (the roster lists ${num(total)} of the ${num(size)} seats)` : "";
  return seatWords(counts) + off;
}

/** The chart's figures as text: one row per legislature, newest first. */
function SeatTable({ rows }: { rows: SeatRow[] }) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Legislature</th>
            <th>Senate</th>
            <th>House</th>
          </tr>
        </thead>
        <tbody>
          {rows.toReversed().map((r) => (
            <tr key={r.slug}>
              <td>
                <Link to={`/sessions/${encodeURIComponent(r.slug)}`}>
                  {sessionName(r).split(",")[0]}, {r.year}
                </Link>
              </td>
              <td>{chamberWords(r, "senate")}</td>
              <td>{chamberWords(r, "house")}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function PartyControl({ rows }: { rows: SeatRow[] }) {
  const legs = byLegislature(rows);
  const known = legs.filter((r) => Object.keys(r.seats?.senate ?? {}).some((p) => p));
  if (known.length < 2) return null;
  const first = known[0];
  const shares = (c: "senate" | "house") => known.map((r) => shareOf(r, c)).filter((s): s is Share => s != null);
  return (
    <section className="card">
      <h2>Party control</h2>
      <p className="share-headline">{controlHeadline(shares("senate"), shares("house"))}</p>
      <p className="small muted">
        Each line is the Republicans' share of a chamber's seats in each legislature from the {sessionName(first)},
        shaded red above half (a Republican majority) and blue below it (a Democratic one); a flip is marked with its
        year. Point at a legislature for its count, or choose it to open its session; the table gives every count in
        words.
      </p>
      {(["senate", "house"] as const).map((c) => {
        const last = shares(c).at(-1);
        return (
          <figure key={c} className="share-chart">
            <figcaption>
              <h3>{c === "senate" ? "Senate" : "House"}</h3>
              {last && (
                <span className="small muted">
                  {sessionName(last.r)}: {seatWords(last.counts)}
                </span>
              )}
            </figcaption>
            <ShareChart rows={known} chamber={c} />
          </figure>
        );
      })}
      <details className="pc-table">
        <summary>The same counts as a table</summary>
        <SeatTable rows={known} />
      </details>
      <p className="small muted">
        The counts are the members each roster lists. A paler step is a legislature whose roster lists more or fewer
        members than the chamber's 30 or 60 seats (it misses a member, or lists a successor beside the member replaced),
        so its split may be wrong. Legislatures before the rosters give a party are left out.
      </p>
    </section>
  );
}
