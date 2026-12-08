// One legislator's career: each legislature and chamber they sat in, joined across the rosters by name and home.
import { Link, Navigate, useLocation, useParams } from "react-router";
import { Failed } from "../components/Failed.tsx";
import { useTool } from "../api.ts";
import { Coverage } from "../components/Envelope.tsx";
import { Entry } from "../components/Entry.tsx";
import type { Caveat } from "../api.ts";
import { Info } from "../components/Info.tsx";
import { PersonSeats } from "../components/Seats.tsx";
import { ScrollCard } from "../components/ScrollCard.tsx";
import { memberParty } from "../components/Hemicycle.tsx";
import { PersonSponsors, PersonVotes, SPONSORS_LIMIT } from "../components/Votes.tsx";
import { Skeleton } from "../components/Skeleton.tsx";
import { Citation } from "../components/Text.tsx";
import { districtHref, mapOf } from "../components/District.tsx";
import { PersonRaces, personRaceRows, type Candidate } from "../components/Elections.tsx";
import { PersonFilings, type Filing } from "../components/Filings.tsx";
import { datesInWords, num, ordinal, sessionName } from "../format.ts";
import { eventsFirst, noteClause, noteClauses } from "./Session.tsx";
import { yearRuns } from "./Compilations.tsx";

/** The years a legislature sat: the 1st in 1912-1913, the 2nd from 1915, then one every two years. */
export function legislatureYears(n: number) {
  const first = n === 1 ? 1912 : 1911 + 2 * n;
  return `${first}–${n === 1 ? 1913 : first + 1}`;
}

const CHAMBER: Record<string, string> = { house: "House", senate: "Senate", joint: "Joint" };

/** "the same name; home Phoenix; … as in the house of the 37th Legislature (score 7)", for a reader. */
const linkReason = (s: string) => s.replace(/\s*\(score \d+\)$/, "").replace(/; /g, ", ");

/** "38th Legislature, 1st Special Session" → "1st Special Session": the row already names the legislature. */
const shortSession = (slug: string) => sessionName({ slug }).replace(/^.*? Legislature, /, "");

const verb = (clause: string) => clause.split(" ")[0].toLowerCase();

/** A note's clauses about the leaving: those on the joining ("appointed to succeed …", "elected to succeed …",
 * "seated …", "sworn in …") left out. */
export const leavingOnly = (note: string | undefined) =>
  noteClauses(note ?? "")
    .filter(
      (c) => !/^(?:appointed|elected|chosen|named) (?:to succeed|to fill)\b|^(?:seated|sworn in)\b/i.test(c.trim()),
    )
    .join("; ");

/** A term change's note for a reader. The roster's note and the successor's can say the same thing ("resigned Jan.
 * 8, 2018; Debbie Lesko resigned from the Senate on January 8, 2018"): a later clause that opens on a verb already
 * said is left out. Dates are in words, and where the row comes from follows what happened (left out with
 * `sources` false, for the career's sentence: the term's own row says it). */
export function changeNote(note: string | undefined, name = "", sources = true) {
  const said = eventsFirst(note ?? "");
  const clauses: string[] = [];
  for (const c of said.events) {
    const words = datesInWords(noteClause(c, name));
    if (words && !clauses.some((k) => verb(k) === verb(words))) clauses.push(words);
  }
  return [...clauses, ...(sources ? said.sources : [])].join("; ");
}

/** "Left during the term, succeeded by Jerry Lewis (resigned 1/5/2012)": a term the person did not serve whole, from
 * the roster's note or the legislature's later rosters. Null for a whole term, or where the index gives no word. */
export function termChangeWords(t: {
  name?: string;
  partial_term?: {
    left_mid_term?: boolean;
    joined_mid_term?: boolean;
    note?: string;
    replaced_by?: string;
    replaced?: string;
  };
}) {
  const p = t.partial_term;
  if (!p || (!p.left_mid_term && !p.joined_mid_term)) return null;
  const note = changeNote(p.note, t.name);
  // a successor the note already names ("recalled; Jerry Lewis elected at the 2011 Recall election") is not said twice
  const other = (who?: string) => (who && !note.includes(who) ? who : "");
  const parts = [
    p.joined_mid_term && `Joined during the term${other(p.replaced) ? `, succeeding ${p.replaced}` : ""}`,
    p.left_mid_term &&
      `${p.joined_mid_term ? "left" : "Left"} during the term${other(p.replaced_by) ? `, succeeded by ${p.replaced_by}` : ""}`,
  ].filter(Boolean);
  return `${parts.join("; ")}${note ? ` (${note})` : ""}.`;
}

/** "Speaker" in the House → "Speaker of the House"; "Majority Whip" in the House → "House Majority Whip". */
function leaderTitle(role: string, chamber: string) {
  const r = role.trim().replace(/\s+/g, " ");
  if (/^(speaker|president)( pro tem(pore)?)?$/i.test(r)) return `${r} of the ${CHAMBER[chamber] ?? "Legislature"}`;
  return CHAMBER[chamber] ? `${CHAMBER[chamber]} ${r}` : r;
}

/** [39, 40] → "39th and 40th Legislatures"; [38] → "38th Legislature"; [45, 46, 47] → "45th–47th Legislatures". */
export function legislatureRuns(ns: number[]) {
  const runs: [number, number][] = [];
  for (const n of [...new Set(ns)].toSorted((a, b) => a - b)) {
    const last = runs[runs.length - 1];
    if (last && n === last[1] + 1) last[1] = n;
    else runs.push([n, n]);
  }
  const words = runs.map(([a, b]) =>
    a === b ? ordinal(a) : b === a + 1 ? `${ordinal(a)} and ${ordinal(b)}` : `${ordinal(a)}–${ordinal(b)}`,
  );
  const many = runs.length > 1 || runs[0][0] !== runs[0][1];
  const list = words.length <= 1 ? words[0] : `${words.slice(0, -1).join(", ")} and ${words[words.length - 1]}`;
  return `${list} ${many ? "Legislatures" : "Legislature"}`;
}

type Span = { label: string; first: number; last: number };
const spanYears = (o: { first: number; last: number }) => (o.first === o.last ? `${o.first}` : `${o.first}–${o.last}`);

/** The career past the lede's first sentence, for a reader who reads only that far: how the last term ended and the
 * offices the officials lists name them in before or after; and, for a line of its own, the committees they chaired
 * (newest first, four named). */
export function careerWords(
  p: { name?: string; first_year: number; last_year: number },
  terms: {
    legislature: number;
    chamber: string;
    name?: string;
    roles?: { role: string }[] | null;
    partial_term?: Parameters<typeof termChangeWords>[0]["partial_term"];
  }[],
  offices: Span[],
  seats: { year: number; committee: string; role?: string | null }[],
) {
  const out: string[] = [];
  // leadership as the rosters print it, by legislature: "Speaker of the House in the 39th and 40th Legislatures"
  const led = new Map<string, number[]>();
  for (const t of terms)
    for (const r of t.roles ?? [])
      // "Minority Leader (Effective 3/2/2023); Assistant Minority Leader": each role, without its note
      for (const one of r.role.split(/;\s*/)) {
        const bare = one.replace(/\s*\(.*\)\s*$/, "").trim();
        if (!bare) continue;
        const title = leaderTitle(bare, t.chamber);
        led.set(title, [...(led.get(title) ?? []), t.legislature]);
      }
  if (led.size) out.push(`${[...led].map(([title, ns]) => `${title} in the ${legislatureRuns(ns)}`).join("; ")}.`);
  const last = terms.at(-1);
  if (last?.partial_term?.left_mid_term) {
    // the note of a member who joined during the term too can be all about the joining ("appointed to succeed …;
    // seated …"): only what it says of the leaving goes with "Left"
    const note = changeNote(
      last.partial_term.joined_mid_term ? leavingOnly(last.partial_term.note) : last.partial_term.note,
      last.name ?? p.name,
      false,
    );
    out.push(
      `Left the ${CHAMBER[last.chamber] ?? "legislature"} during the ${ordinal(last.legislature)} Legislature${note ? ` (${note})` : ""}.`,
    );
  }
  const list = (os: Span[]) => os.map((o) => `${o.label} ${spanYears(o)}`).join(" and ");
  const before = offices.filter((o) => o.last < p.first_year);
  const after = offices.filter((o) => o.first > p.last_year);
  const during = offices.filter((o) => !before.includes(o) && !after.includes(o));
  if (before.length) out.push(`Before, listed as ${list(before)}.`);
  if (during.length) out.push(`Also listed as ${list(during)}.`);
  if (after.length) out.push(`Later listed as ${list(after)}.`);
  const chaired = new Map<string, number[]>();
  for (const s of seats) {
    if (s.role?.toLowerCase() !== "chair") continue;
    chaired.set(s.committee, [...new Set([...(chaired.get(s.committee) ?? []), s.year])]);
  }
  const chairs = [...chaired].toSorted((a, b) => Math.min(...b[1]) - Math.min(...a[1]));
  const named = chairs.slice(0, 4).map(([c, ys]) => `${c} (${yearRuns(ys)})`);
  const more = chairs.length - named.length;
  return {
    career: out,
    chairs: named.length ? `Chaired ${named.join(", ")}${more > 0 ? ` and ${more} more` : ""}.` : null,
  };
}

/** Which of the record's years a person's terms reach: sponsors are held from the 43rd Legislature (1997), floor
 * votes for the 43rd to 45th (1997-2002) and from the 48th (2007); nothing online holds 2003-2006's roll calls. */
export const heldFor = (legislatures: number[]) => ({
  sponsors: legislatures.some((l) => l >= 43),
  votes: legislatures.some((l) => (l >= 43 && l <= 45) || l >= 48),
});

/** The sections a person's page leaves out, in words, so their absence is not read as a record of nothing: "The
 * index holds no committee seats, sponsors or floor votes for this person (sponsors are held from 1997, ...)." */
export function absentWords(seats: number, held: { sponsors: boolean; votes: boolean }) {
  const none = [seats === 0 && "committee seats", !held.sponsors && "sponsors", !held.votes && "floor votes"].filter(
    (x): x is string => !!x,
  );
  if (!none.length) return null;
  const list = none.length === 1 ? none[0] : `${none.slice(0, -1).join(", ")} or ${none[none.length - 1]}`;
  const why = [
    !held.sponsors && "sponsors are held from 1997",
    !held.votes && "floor votes for 1997 to 2002 and from 2007",
  ].filter(Boolean);
  return `The index holds no ${list} for this person${why.length ? ` (${why.join("; ")})` : ""}.`;
}

/** The name a person's address holds ("moore-tom-32-senate" → "moore tom"), to look for them by when the address
 * is not held: a later build may have corrected the name the address was made from. */
/** The person's full name where the State Library's records give a longer one than the rolls print, and a word on
 * the earlier address a reader followed here, when the page was reached by one. */
export function personSubject(p: { name?: string; full_name?: string | null }, movedFrom?: string): string | null {
  const parts = [
    p.full_name && p.full_name !== p.name
      ? `The State Library's records give the full name ${p.full_name}${p.full_name.endsWith(".") ? "" : "."}`
      : null,
    movedFrom
      ? `The address you followed, /people/${movedFrom}, was made from an earlier spelling or grouping of this member's name; this is their page now.`
      : null,
  ].filter(Boolean);
  return parts.length ? parts.join(" ") : null;
}

export function nameFromKey(key: string): string {
  return key
    .replace(/-\d+-(?:house|senate)$/i, "")
    .replace(/-+/g, " ")
    .trim();
}

export function Person() {
  const { id = "" } = useParams();
  // the address a reader followed before it moved here (set by the redirect below)
  const movedFrom: string | undefined = (useLocation().state as { movedFrom?: string } | null)?.movedFrom;
  const res = useTool("get_person", { person_id: id });
  const p = res.data?.result?.person;
  const terms: any[] = res.data?.result?.terms ?? [];
  const chambers = [...new Set(terms.map((t) => CHAMBER[t.chamber] ?? t.chamber))];
  const citations: string[] = res.data?.result?.citations ?? [];
  const seats: any[] = res.data?.result?.committees ?? [];
  const offices = officeSpans(res.data?.result?.offices ?? []);
  const last = p?.name ? surname(p) : "";
  const held = heldFor(terms.map((t) => t.legislature));
  const career = p ? careerWords(p, terms, offices, seats) : { career: [], chairs: null };
  // the districts and parties of the terms held, in the order first held
  const districts = [...new Set(terms.map((t) => t.district).filter((d) => d != null))];
  const parties = [...new Set(terms.map((t) => (t.party ? memberParty(t.party) : null)).filter(Boolean))];

  return (
    <div>
      {res.isPending && (
        <>
          <div className="entry-run">
            <p className="crumbs">
              <Link to="/people">People</Link>
            </p>
          </div>
          <Skeleton label="Reading the career…" shape="table" heading />
        </>
      )}
      {res.error && <Failed what="this person" error={res.error} retry={() => res.refetch()} />}
      {/* an address the index now knows by another key (a name corrected since) moves to the current one */}
      {p?.person_id && p.person_id !== id && (
        <Navigate to={`/people/${encodeURIComponent(p.person_id)}`} replace state={{ movedFrom: id }} />
      )}
      {res.data && !p && (
        <>
          <Entry
            run={
              <p className="crumbs">
                <Link to="/people">People</Link> › Not found
              </p>
            }
            title="No such person"
            caveats={res.data.caveats as Caveat[]}
          />
          {nameFromKey(id) && (
            <p className="lede">
              A later build may have corrected the name this address was made from.{" "}
              <Link to={`/people?name=${encodeURIComponent(nameFromKey(id))}`}>Look for “{nameFromKey(id)}”</Link> among
              the people, or <Link to="/people">see everyone</Link>.
            </p>
          )}
        </>
      )}
      {res.data && p && (
        <>
          <Entry
            run={
              <p className="crumbs">
                <Link to="/people">People</Link> › {p.name}
              </p>
            }
            title={p.name}
            subject={personSubject(p, movedFrom)}
            titleKey={p.first_year === p.last_year ? p.first_year : `${p.first_year}–${p.last_year}`}
            finding={
              <>
                In the {chambers.join(" and ")}{" "}
                {p.first_year === p.last_year ? `in ${p.first_year}` : `${p.first_year}–${p.last_year}`},{" "}
                {p.legislatures === 1 ? "one legislature" : `${num(p.legislatures)} legislatures`}
                {p.homes?.length > 0 && <>, of {p.homes.join(" and ")}</>}.{" "}
                {career.career.map((w) => (
                  <span key={w}>{w} </span>
                ))}
              </>
            }
            vitals={[
              { label: "Legislatures", value: num(p.legislatures) },
              { label: "Chambers", value: chambers.join(", ") },
              {
                label: districts.length === 1 ? "District" : "Districts",
                value: districts.length ? districts.join(", ") : null,
              },
              { label: "Party", value: parties.length ? parties.join(", ") : null },
              { label: "Committee seats", value: seats.length ? num(seats.length) : null },
              { label: "Other offices", value: offices.length ? num(offices.length) : null },
            ]}
            caveats={res.data.caveats as Caveat[]}
            side={
              <>
                <Contents
                  id={id}
                  surname={last}
                  held={held}
                  terms={terms.length}
                  offices={offices.length}
                  committees={seats.length}
                />
                <p className="small entry-more">
                  <Link to={`/people?name=${encodeURIComponent(surname(p))}`}>Others named {surname(p)}</Link>
                </p>
              </>
            }
          />
          {career.chairs && (
            <p className="person-chairs">
              {career.chairs} <a href="#committees">Every committee seat</a>
            </p>
          )}
        </>
      )}
      {res.data && (
        <>
          {p && absentWords(seats.length, held) && (
            <p className="muted small person-absent">{absentWords(seats.length, held)}</p>
          )}
          {terms.length > 0 && (
            <ScrollCard label="Terms in the legislature" id="terms">
              <h2>In the legislature</h2>
              <table className="stack-table">
                <thead>
                  <tr>
                    <th>Legislature</th>
                    <th>Chamber</th>
                    <th className="r">District</th>
                    <th>Party</th>
                    <th>Home</th>
                    <th>Sessions</th>
                    <th>Printed as</th>
                  </tr>
                </thead>
                <tbody>
                  {terms.map((t, i) => (
                    <tr key={i}>
                      {/* the years may drop under the ordinal, so the table fits beside the notes rail */}
                      <td className="stack-head" data-label="Legislature">
                        {ordinal(t.legislature)}{" "}
                        <span className="muted small nowrap">{legislatureYears(t.legislature)}</span>
                        {t.linked_by && (
                          <Info
                            label={`Why the ${ordinal(t.legislature)} Legislature term is the same person as the one before`}
                            text={<>Joined to the term before by {linkReason(t.linked_by)}.</>}
                          />
                        )}
                      </td>
                      <td data-label="Chamber">{CHAMBER[t.chamber] ?? t.chamber}</td>
                      <td className="r" data-label="District">
                        {t.district == null ? (
                          <span className="muted">not listed</span>
                        ) : mapOf(t.legislature) && (t.chamber === "senate" || t.chamber === "house") ? (
                          <Link to={districtHref(t.district, "legislative", t.legislature)}>{t.district}</Link>
                        ) : (
                          t.district
                        )}
                      </td>
                      <td data-label="Party">{memberParty(t.party)}</td>
                      <td data-label="Home">{t.home ?? <span className="muted">not listed</span>}</td>
                      <td className="small person-sessions" data-label="Sessions">
                        {t.sessions.map((s: string, j: number) => (
                          <span key={s}>
                            {j > 0 && ", "}
                            {/* a session's name stays on one line; the list wraps between names */}
                            <Link className="nowrap" to={`/sessions/${encodeURIComponent(s)}`}>
                              {shortSession(s)}
                            </Link>
                          </span>
                        ))}
                        {termChangeWords(t) && <span className="person-change">{termChangeWords(t)}</span>}
                      </td>
                      <td className="small muted" data-label="Printed as">
                        {t.name}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </ScrollCard>
          )}
          {offices.length > 0 && (
            <section className="card" id="offices">
              <h2>Other offices</h2>
              <table>
                <thead>
                  <tr>
                    <th>Office</th>
                    <th>Years listed</th>
                    <th className="r">Sessions</th>
                  </tr>
                </thead>
                <tbody>
                  {offices.map((o) => (
                    <tr key={o.key}>
                      <td>
                        {OFFICE_PAGES.has(o.office) ? (
                          <Link to={`/people?office=${encodeURIComponent(o.office)}`}>{o.label}</Link>
                        ) : (
                          o.label
                        )}
                      </td>
                      <td className="nowrap">{o.first === o.last ? o.first : `${o.first}–${o.last}`}</td>
                      <td className="r">{num(o.sessions)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          )}
          {/* a policy professional's first question of a member is where they sit: committees come before the long lists */}
          {seats.length > 0 && (
            <section className="card" id="committees">
              <h2>Committees</h2>
              <PersonSeats seats={seats} />
            </section>
          )}
          {p && <PersonRaces id={id} name={last} self={p.name} seats={terms} />}
          {p && <PersonFilings id={id} name={last} />}
          {held.sponsors && <PersonSponsors id={id} />}
          {held.votes && <PersonVotes id={id} />}
          {citations.length > 0 && (
            <details className="card">
              <summary>
                Read from {citations.length === 1 ? "one printed roster" : `${num(citations.length)} printed rosters`}
              </summary>
              {citations.map((c) => (
                <Citation key={c} text={c} />
              ))}
            </details>
          )}
          <Coverage coverage={res.data.coverage} />
        </>
      )}
    </div>
  );
}

/** The offices the People page lists holders of (its "Who held" buttons). */
const OFFICE_PAGES = new Set([
  "Governor",
  "Secretary of State",
  "Attorney General",
  "Treasurer",
  "Superintendent",
  "Mine Inspector",
  "Corporation Commissioner",
  "Supreme Court",
]);

/** An office in the reader's words: a seat in Congress says so ("U.S. Representative"). */
export const officeLabel = (body: string | undefined, office: string) =>
  body === "Congress" && !/^U\.?S\.? /.test(office) ? `U.S. ${office}` : office;

/** Each office the officials lists name them in, with the first and last year listed. */
function officeSpans(rows: any[]) {
  const by = new Map<
    string,
    { key: string; office: string; label: string; first: number; last: number; sessions: number }
  >();
  for (const r of rows) {
    const key = `${r.body}|${r.office}`;
    const o = by.get(key) ?? {
      key,
      office: r.office,
      label: officeLabel(r.body, r.office),
      first: r.year,
      last: r.year,
      sessions: 0,
    };
    o.first = Math.min(o.first, r.year);
    o.last = Math.max(o.last, r.year);
    o.sessions++;
    by.set(key, o);
  }
  return [...by.values()].toSorted((a, b) => a.first - b.first);
}

/** The surname, for a search of everyone printed with it. */
export function surname(p: { name: string; name_printed?: string }) {
  // the roster's form leads with the surname only where it is "Moore, Thomas"; another form ("THOMAS MOORE") does not
  const printed = p.name_printed?.includes(",") ? p.name_printed.split(",")[0].trim() : null;
  return (
    printed ||
    p.name
      .replace(/\s*\([^)]*\)/g, "") // "Rachel Keshel (formerly Jones)": the name now, not the note
      .split(" ")
      .filter((w) => !/^(jr|sr|ii|iii)\.?$/i.test(w))
      .pop() ||
    p.name
  );
}

/** The page's sections, each with its count, so a long career can be read in any order. */
function Contents(props: {
  id: string;
  surname: string;
  held: { sponsors: boolean; votes: boolean };
  terms: number;
  offices: number;
  committees: number;
}) {
  const { id, held } = props;
  // the same calls the sections make, so these share their answers
  const races = useTool("get_election_results", { person_id: id });
  const named = useTool("find_person", { name: props.surname });
  const sponsors = useTool("get_sponsors", { person_id: id, limit: SPONSORS_LIMIT }, { enabled: held.sponsors });
  const votes = useTool("get_floor_votes", { person_id: id }, { enabled: held.votes });
  const raceRows = personRaceRows(
    id,
    (races.data?.result?.candidates as Candidate[] | undefined) ?? [],
    (named.data?.result?.candidacies as Candidate[] | undefined) ?? [],
  );
  const counts = votes.data?.result?.counts;
  const items: [string, string, number | null | undefined][] = [
    ["terms", "In the legislature", props.terms],
    ["offices", "Other offices", props.offices],
    ["committees", "Committees", props.committees],
    // a count that failed keeps its entry (null), as one still loading does: its section says what failed
    [
      "races",
      "Ran for office",
      races.isPending || named.isPending || races.error || named.error ? null : raceRows.length,
    ],
    [
      "filings",
      "Filed to run",
      named.isPending || named.error
        ? null
        : ((named.data?.result?.filings ?? []) as Filing[]).filter((f) => f.person_id === id).length,
    ],
    ...(held.sponsors
      ? ([
          [
            "sponsored",
            "Measures sponsored",
            sponsors.isPending || sponsors.error ? null : (sponsors.data?.result?.sponsors?.length ?? 0),
          ],
        ] as [string, string, number | null][])
      : []),
    ...(held.votes
      ? ([
          [
            "votes",
            "Floor votes",
            votes.isPending || votes.error ? null : counts ? counts.yes + counts.no + counts.not_voting : 0,
          ],
        ] as [string, string, number | null][])
      : []),
  ];
  // a count still loading keeps its place; a section with nothing in it is not offered
  const shown = items.filter(([, , n]) => n !== 0);
  if (shown.length < 3) return null;
  return (
    <nav className="entry-contents" aria-label="On this page">
      {shown.map(([anchor, label, n]) => (
        <a key={anchor} href={`#${anchor}`}>
          {label}
          {n != null && <span className="tab-count">{num(n)}</span>}
        </a>
      ))}
    </nav>
  );
}
