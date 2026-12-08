// Committee seats as the rosters list them, for a name search and a person's page.
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { voteDate } from "../format.ts";
import { chamberName } from "./Votes.tsx";

/** A roster's date in a reader's form, ISO days inside a sentence included ("the rest Sep 14, 2015 to ..."). */
export const rosterDate = (s: string | null | undefined) =>
  s ? s.replace(/\b\d{4}-\d\d-\d\d\b/g, (d) => voteDate(d) ?? d) : "";

/** A seat's session as short as it can be said: the year for a regular session, "2009, 3rd special" for another
 * (two rows of the same year are otherwise told apart by nothing). */
export function seatSession(c: { year: number; session_slug?: string | null }) {
  const m = /-(\d+(?:st|nd|rd|th))-special-session$/.exec(c.session_slug ?? "");
  return m ? `${c.year}, ${m[1]} special` : String(c.year);
}

/** One row per seat: the same committee, role and year read off two rosters is one seat, with both rosters' dates. */
export function seatRows(seats: any[]) {
  const rows = new Map<string, any & { dates: string[] }>();
  for (const c of seats) {
    const key = [c.session_slug, c.year, c.name, c.chamber, c.committee, c.role].join("|");
    const row = rows.get(key) ?? { ...c, dates: [] };
    const d = rosterDate(c.as_of);
    if (d && !row.dates.includes(d)) row.dates.push(d);
    rows.set(key, row);
  }
  return [...rows.values()];
}

const ROLE_ORDER = ["chair", "cochair", "co-chair", "vice chair", "vice_chair"];
const roleRank = (r: string | null | undefined) => {
  const i = ROLE_ORDER.indexOf((r ?? "").toLowerCase());
  return i < 0 ? ROLE_ORDER.length : i;
};
/** "Roster dated Jan 9, 2017", or where the date is a phrase, "Roster: the session's start, as its journal prints
 * the roster". */
export const rosterLabel = (d: string) => (/^[A-Z][a-z]{2} \d/.test(d) ? `Roster dated ${d}` : `Roster: ${d}`);

const roleWords = (r: string | null | undefined) =>
  r ? r.charAt(0).toUpperCase() + r.slice(1).replace(/_/g, " ") : "";

/** A person's seats by session, the latest first, chairs first within one; the roster date most of a session's seats
 * share is said once, in its heading, and a seat from another roster says its own. */
export function seatGroups(seats: any[]) {
  const groups = new Map<string, { key: string; first: any; rows: any[] }>();
  for (const c of seatRows(seats)) {
    const key = `${c.session_slug}|${c.chamber}`;
    const g = groups.get(key) ?? { key, first: c, rows: [] };
    g.rows.push(c);
    groups.set(key, g);
  }
  return [...groups.values()]
    .toSorted((a, b) => b.first.year - a.first.year || String(b.first.session_slug).localeCompare(a.first.session_slug))
    .map((g) => {
      const rows = g.rows.toSorted(
        (a, b) => roleRank(a.role) - roleRank(b.role) || String(a.committee).localeCompare(b.committee),
      );
      // the roster most of the session's seats come from is said once, in the heading; a seat from another roster (a
      // subcommittee's own page) says its own under its name
      const dates = rows.map((r) => r.dates.join("; "));
      const counts = new Map<string, number>();
      for (const d of dates) if (d) counts.set(d, (counts.get(d) ?? 0) + 1);
      let shared: string | null = null;
      let best = 0;
      for (const [d, n] of counts) if (n > best) [shared, best] = [d, n];
      if (best < 2 && rows.length > 1) shared = null;
      return { ...g, rows, shared };
    });
}

/** How many sessions' seats a person's table shows before "Show the earlier sessions": a long career (166 seats
 * over 40 session-and-chamber groups) was 12,000px of stacked rows on a phone. */
const SEAT_GROUPS = 6;

/** One person's seats, grouped by session (routes/Person.tsx). */
export function PersonSeats({ seats }: { seats: any[] }) {
  const groups = seatGroups(seats);
  const [all, setAll] = useState(false);
  const firstEarlier = useRef<HTMLTableCellElement>(null);
  const [focusEarlier, setFocusEarlier] = useState(false);
  useEffect(() => {
    if (focusEarlier) firstEarlier.current?.focus();
  }, [focusEarlier]);
  const shown = all ? groups : groups.slice(0, SEAT_GROUPS);
  const earlier = groups.length - shown.length;
  return (
    <>
      <table className="seats">
        <caption className="small muted">
          Each seat as a roster gives it, the latest session first. A roster is dated when it was printed or its web
          page captured, which can be after the session.
        </caption>
        <thead>
          <tr>
            <th>Committee</th>
            <th>Role</th>
          </tr>
        </thead>
        <tbody>
          {shown.flatMap((g, gi) => [
            <tr key={`${g.key}-head`} className="group-row">
              <th
                colSpan={2}
                scope="colgroup"
                ref={gi === SEAT_GROUPS ? firstEarlier : undefined}
                tabIndex={gi === SEAT_GROUPS ? -1 : undefined}
              >
                <Link to={`/sessions/${encodeURIComponent(g.first.session_slug)}?tab=committees`}>
                  {seatSession(g.first)}
                </Link>{" "}
                {chamberName(g.first.chamber)}
                {g.shared && <span className="muted small seat-date"> {rosterLabel(g.shared)}</span>}
              </th>
            </tr>,
            ...g.rows.map((c, i) => (
              <tr key={`${g.key}-${i}`}>
                <td>
                  {c.committee}
                  {c.dates.length > 0 && c.dates.join("; ") !== g.shared && (
                    <div className="muted small">{rosterLabel(c.dates.join("; "))}</div>
                  )}
                </td>
                <td>{roleWords(c.role)}</td>
              </tr>
            )),
          ])}
        </tbody>
      </table>
      {earlier > 0 && (
        <p className="small">
          <button
            type="button"
            className="link"
            onClick={() => {
              setAll(true);
              setFocusEarlier(true);
            }}
          >
            Show the earlier sessions ({earlier} more)
          </button>
        </p>
      )}
    </>
  );
}

export function SeatsTable({ seats }: { seats: any[] }) {
  const named = seats.some((c) => c.name);
  return (
    <table>
      <caption className="small muted">
        Each seat as a roster gives it. The date is when that roster was printed or its web page captured, which can be
        after the session.
      </caption>
      <thead>
        <tr>
          <th>Session</th>
          {named && <th>Name as listed</th>}
          <th>Chamber</th>
          <th>Committee</th>
          <th>Role</th>
          <th>Roster dated</th>
        </tr>
      </thead>
      <tbody>
        {seatRows(seats).map((c, i) => (
          <tr key={i}>
            <td>
              <Link to={`/sessions/${encodeURIComponent(c.session_slug)}?tab=committees`}>{seatSession(c)}</Link>
            </td>
            {named && <td>{c.name ?? <span className="muted">not listed</span>}</td>}
            <td>{chamberName(c.chamber)}</td>
            <td>{c.committee}</td>
            <td>{roleWords(c.role)}</td>
            <td className="muted small">{c.dates.join("; ")}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
