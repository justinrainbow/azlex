// A chamber as a half-circle of seats, one dot per member: Democrats from the left, Republicans from the right.
// A session shows who sat; a floor roll call shows how each side voted (filled yes, ring no, pale not voting).
// The dots are a picture of what the words beside them say; every count is also given in text.
import { useNavigate } from "react-router";

export type Seat = {
  key: string;
  party: string;
  /** filled: sat or voted yes; ring: voted no; pale: did not vote */
  mark: "filled" | "ring" | "pale";
  title: string;
  person_id?: string;
};

export const PARTY_NAME: Record<string, string> = {
  D: "Democrats",
  R: "Republicans",
  I: "Independents",
  L: "Libertarians",
  "": "Party not known",
};
export const partyName = (p: string) => PARTY_NAME[p] ?? p;

const MEMBER_PARTY: Record<string, string> = { D: "Democrat", R: "Republican", I: "Independent", L: "Libertarian" };
/** One member's party in a roster table: "Republican" for R; a code not known here as the roster prints it. */
export const memberParty = (p: string | null | undefined) => (p ? (MEMBER_PARTY[p] ?? p) : "not listed");

/** D first, R last, any other party between them, and a member whose party is not known in the middle. */
export function partyRank(p: string) {
  return p === "D" ? 0 : p === "R" ? 4 : p === "" ? 2 : p < "R" ? 1 : 3;
}

const partyClass = (p: string) => (p === "D" ? "d" : p === "R" ? "r" : p === "" ? "unknown" : "other");

/** The seats a chamber has had since the 28th Legislature (1967): 30 senators and 60 representatives. */
export function chamberSize(slug: string, chamber: string) {
  const n = Number(/^(\d+)(?:st|nd|rd|th)-legislature/.exec(slug)?.[1]);
  return n >= 28 ? (chamber === "senate" ? 30 : 60) : null;
}

/** Row spacing d for n seats in `rows` rows from radius 1 inward, when the seats along each row sit d apart
 * too: row i (radius 1 - i·d) holds π·r/d + 1 seats, and the rows together hold n. */
function rowSpacing(n: number, rows: number) {
  return (Math.PI * rows) / (n - rows + (Math.PI * rows * (rows - 1)) / 2);
}

/** Seat positions for n dots: rows of half-circles, the seats as far apart along a row as the rows are from
 * each other, so the dots spread evenly. The row count is the one that leaves an inner radius nearest 0.45
 * (room for the count in the middle). */
export function layout(n: number) {
  if (n <= 0) return { points: [] as { x: number; y: number }[], r: 0 };
  let rows = 1;
  let best = Infinity;
  for (let k = 2; k <= 12; k++) {
    const inner = 1 - (k - 1) * rowSpacing(n, k);
    if (inner < 0.3) break;
    if (Math.abs(inner - 0.45) < best) {
      best = Math.abs(inner - 0.45);
      rows = k;
    }
  }
  const d = rows === 1 ? 0.5 : rowSpacing(n, rows);
  const radii = Array.from({ length: rows }, (_, i) => (rows === 1 ? 1 : 1 - (rows - 1 - i) * d));
  const per = radii.map((r) => (rows === 1 ? n : Math.max(1, Math.round((Math.PI * r) / d) + 1)));
  // the rounding error goes to the outer rows, which have room
  let diff = n - per.reduce((a, b) => a + b, 0);
  for (let i = rows - 1; diff !== 0; i = (i - 1 + rows) % rows) {
    if (diff > 0) {
      per[i]++;
      diff--;
    } else if (per[i] > 1) {
      per[i]--;
      diff++;
    }
  }
  const seats: { x: number; y: number; a: number; row: number }[] = [];
  per.forEach((k, row) => {
    const r = radii[row];
    for (let j = 0; j < k; j++) {
      const a = k === 1 ? Math.PI / 2 : Math.PI * (1 - j / (k - 1));
      seats.push({ x: r * Math.cos(a), y: -r * Math.sin(a), a, row });
    }
  });
  // left to right by angle, inner row first where two seats share one
  seats.sort((p, q) => q.a - p.a || p.row - q.row);
  const arcGap = Math.min(...per.map((k, i) => (k > 1 ? (Math.PI * radii[i]) / (k - 1) : 1)));
  const r = 0.42 * Math.min(d, arcGap);
  return { points: seats.map(({ x, y }) => ({ x, y })), r };
}

export function Hemicycle({ seats, label, center }: { seats: Seat[]; label: string; center?: string }) {
  const navigate = useNavigate();
  const { points, r } = layout(seats.length);
  if (!points.length) return null;
  const pad = r * 1.6;
  return (
    <svg
      className="hemicycle"
      viewBox={`${-1 - pad} ${-1 - pad} ${2 + 2 * pad} ${1 + 2 * pad}`}
      role="img"
      aria-label={label}
    >
      {seats.map((s, i) => {
        const p = points[i];
        const ring = s.mark === "ring";
        return (
          <circle
            key={s.key}
            cx={p.x}
            cy={p.y}
            r={ring ? r * 0.82 : s.mark === "pale" ? r * 0.7 : r}
            strokeWidth={ring ? r * 0.36 : 0}
            className={`seat ${partyClass(s.party)} ${s.mark}${s.person_id ? " linked" : ""}`}
            onClick={s.person_id ? () => navigate(`/people/${encodeURIComponent(s.person_id!)}`) : undefined}
          >
            <title>{s.title}</title>
          </circle>
        );
      })}
      {center && (
        <text x={0} y={-0.06} textAnchor="middle" className="hemi-center">
          {center}
        </text>
      )}
    </svg>
  );
}

/** "Democrats 16, Republicans 14": the parties with seats, D first, as words. */
export function partyCounts(seats: Pick<Seat, "party">[]) {
  const by = new Map<string, number>();
  for (const s of seats) by.set(s.party, (by.get(s.party) ?? 0) + 1);
  return [...by.entries()].toSorted((a, b) => partyRank(a[0]) - partyRank(b[0]));
}

/** The key under a diagram: one swatch per mark used, each with its word. */
export function HemiKey({ marks }: { marks: [Seat["mark"], string][] }) {
  return (
    <p className="hemi-key small muted">
      {marks.map(([m, word]) => (
        <span key={m}>
          <svg viewBox="-1 -1 2 2" aria-hidden="true">
            <circle
              r={m === "ring" ? 0.7 : m === "pale" ? 0.6 : 0.9}
              className={`seat unknown ${m}`}
              strokeWidth={0.4}
            />
          </svg>
          {word}
        </span>
      ))}
    </p>
  );
}

type Member = {
  chamber: string;
  name: string;
  party?: string | null;
  district?: number | null;
  person_id?: string;
  partial_term?: { left_mid_term?: boolean; replaced_by?: string };
  /** false on a borrowed roster's member who had left by this session */
  present?: boolean;
};

/** Whether a member who left mid-term gave up the seat on this roster: one with no successor named (a vacancy), or
 * one whose successor the roster lists too. A successor seated only at a later session leaves them in the seat. */
export function seatGiven(m: Member, members: Member[]) {
  const by = m.partial_term?.replaced_by;
  if (!m.partial_term?.left_mid_term) return false;
  // a printed roster can carry a mark before the successor's name ("Deceased; H. S. Corbett")
  return !by || members.some((x) => x.chamber === m.chamber && (x.name === by || x.name.endsWith(` ${by}`)));
}

/** A chamber's seats in a session: a member who left mid-term gives the seat to the successor listed, and a borrowed
 * roster's member gone by this session is left out. */
export function chamberSeats(members: Member[], chamber: string): Seat[] {
  return members
    .filter((m) => m.chamber === chamber && m.present !== false && !seatGiven(m, members))
    .toSorted((a, b) => partyRank(a.party ?? "") - partyRank(b.party ?? "") || (a.district ?? 0) - (b.district ?? 0))
    .map((m, i) => ({
      key: `${m.person_id ?? m.name}-${i}`,
      party: m.party ?? "",
      mark: "filled" as const,
      title: `${m.name}${m.party ? ` (${m.party})` : ""}${m.district ? `, district ${m.district}` : ""}`,
      person_id: m.person_id,
    }));
}

/** Party by person, for joining a roll call's names to the session's roster. */
export const partiesOf = (members: Member[]) =>
  new Map(members.filter((m) => m.person_id).map((m) => [m.person_id!, m.party ?? ""]));

const SIDE_MARK: Record<string, Seat["mark"]> = { yes: "filled", no: "ring" };
const SIDE_WORD: Record<string, string> = {
  yes: "yes",
  no: "no",
  "not voting": "not voting",
  excused: "excused",
  absent: "absent",
};

type Names = Record<string, { printed: string; member?: string; person_id?: string }[]>;

/** Where a vote sits: each party in turn, a left-hand party's yes first and a right-hand party's yes last. */
function seatOrder(party: string, side: string) {
  const k = side === "yes" ? 0 : side === "no" ? 1 : 2;
  return partyRank(party) * 10 + (partyRank(party) < 2 ? k : 2 - k);
}

/** A roll call's names as seats: each party's yes votes at its own end, its no votes next, those not voting
 * toward the middle. */
export function voteSeats(votes: Names, parties: Map<string, string>): Seat[] {
  const seats: (Seat & { o: number })[] = [];
  for (const [side, names] of Object.entries(votes)) {
    names.forEach((n, i) => {
      const party = (n.person_id && parties.get(n.person_id)) || "";
      seats.push({
        key: `${side}-${i}`,
        party,
        mark: SIDE_MARK[side] ?? "pale",
        title: `${n.member ?? n.printed}${party ? ` (${party})` : ""}: ${SIDE_WORD[side] ?? side}`,
        person_id: n.person_id,
        o: seatOrder(party, side),
      });
    });
  }
  return seats.toSorted((a, b) => a.o - b.o);
}

/** Each party's yes, no and not voting, for the table beside a roll call's diagram. */
export function partySplit(seats: Seat[]) {
  const rows = new Map<string, { yes: number; no: number; other: number }>();
  for (const s of seats) {
    const r = rows.get(s.party) ?? { yes: 0, no: 0, other: 0 };
    if (s.mark === "filled") r.yes++;
    else if (s.mark === "ring") r.no++;
    else r.other++;
    rows.set(s.party, r);
  }
  return [...rows.entries()].toSorted((a, b) => partyRank(a[0]) - partyRank(b[0]));
}

const PLURAL: Record<string, string> = { D: "Democrats", R: "Republicans" };
export const plural = (p: string) => PLURAL[p] ?? `${partyName(p)} members`;

/** Whether a roster's count can say who held the majority: never from one listing more people than `seats` (an
 * unmarked successor or a name twice can tip it), and from one listing fewer only where the leader has a majority of
 * every seat, whoever is missing. */
const tellable = (top: number, total: number, seats?: number) =>
  !(seats && (total > seats || (total < seats && top * 2 <= seats)));

/** The party that held a chamber's majority by the roster's counts, or null: a tie, no party past half, or a count
 * that cannot tell (see majorityWords for `seats`). */
export function majorityParty(counts: [string, number][], seats?: number): string | null {
  const known = counts.filter(([p]) => p).toSorted((a, b) => b[1] - a[1]);
  const total = counts.reduce((a, [, n]) => a + n, 0);
  const [top, second] = known;
  if (!top || !tellable(top[1], total, seats) || (second && top[1] === second[1]) || top[1] * 2 <= total) return null;
  return top[0];
}

/** A chamber's makeup as its finding: "Republicans had a majority, 17 to 13." With `seats`, the chamber's size where
 * the roster lists a different number: a roster listing more people than seats (a successor not marked as one, a
 * name twice) gives no majority at all, since its extras can tip the count; one listing fewer gives a majority only
 * where it is one of every seat, whoever the missing members were. */
export function majorityWords(counts: [string, number][], chamber: string, current: boolean, seats?: number) {
  const known = counts.filter(([p]) => p).toSorted((a, b) => b[1] - a[1]);
  if (!known.length) return null;
  const total = counts.reduce((a, [, n]) => a + n, 0);
  const [top, second] = known;
  const which = `which party ${current ? "has" : "had"} the ${chamber}'s majority is not given here`;
  if (seats && !tellable(top[1], total, seats))
    return total > seats
      ? `The roster lists ${total} people for ${seats} seats, so ${which}.`
      : `The roster lists ${total} of the ${seats} members, too few to tell, so ${which}.`;
  const tense = current ? "have" : "had";
  if (second && top[1] === second[1])
    return `The ${chamber} ${current ? "is" : "was"} tied, ${top[1]} to ${second[1]}.`;
  if (top[1] * 2 <= total)
    return `No party ${tense === "have" ? "has" : "had"} a majority; ${plural(top[0])} ${tense === "have" ? "hold" : "held"} the most seats, ${top[1]} of ${total}.`;
  return second
    ? `${plural(top[0])} ${tense} a majority, ${top[1]} to ${second[1]}.`
    : top[1] < total
      ? // a successor the sources add can come with no party held
        `${plural(top[0])} ${tense === "have" ? "hold" : "held"} every seat whose party is known, ${top[1]} of ${total}.`
      : `${plural(top[0])} ${tense === "have" ? "hold" : "held"} every seat listed.`;
}

const side = (r: { yes: number; no: number }) => (r.yes > r.no ? "yes" : r.no > r.yes ? "no" : "split");
const all = (x: { yes: number; no: number }) => x.yes === 0 || x.no === 0;

/** A roll call by party as its finding: a party-line vote, both parties on one side, or the two apart. */
export function voteFinding(split: [string, { yes: number; no: number; other: number }][]) {
  const d = split.find(([p]) => p === "D")?.[1];
  const r = split.find(([p]) => p === "R")?.[1];
  if (!d || !r || d.yes + d.no === 0 || r.yes + r.no === 0) return null;
  const ds = side(d);
  const rs = side(r);
  if (ds === "split" || rs === "split") {
    const even = ds === "split" ? "Democrats" : "Republicans";
    return `${even} split evenly; ${ds === "split" ? `Republicans voted ${rs}, ${r[rs as "yes"]} to ${r[rs === "yes" ? "no" : "yes"]}` : `Democrats voted ${ds}, ${d[ds as "yes"]} to ${d[ds === "yes" ? "no" : "yes"]}`}.`;
  }
  if (ds === rs) {
    return all(d) && all(r)
      ? `Every Democrat and every Republican who voted said ${ds}.`
      : `Both parties voted mostly ${ds}: Republicans ${r[rs]} to ${r[rs === "yes" ? "no" : "yes"]}, Democrats ${d[ds]} to ${d[ds === "yes" ? "no" : "yes"]}.`;
  }
  if (all(d) && all(r)) return `A party-line vote: every Republican who voted said ${rs}, every Democrat ${ds}.`;
  return `The parties split: Republicans voted ${rs}, ${r[rs]} to ${r[rs === "yes" ? "no" : "yes"]}; Democrats ${ds}, ${d[ds]} to ${d[ds === "yes" ? "no" : "yes"]}.`;
}
