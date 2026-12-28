// One session: who sat, who led, the committees, the vetoes, the ballot measures and the governor's message.
import { WebLink } from "../components/WebLink.tsx";
import { useMemo, useState } from "react";
import { Failed, FailedInline } from "../components/Failed.tsx";
import { Link, useParams, useSearchParams } from "react-router";
import { useTool } from "../api.ts";
import { Caveats, EnvelopeView } from "../components/Envelope.tsx";
import { NarrowNotes, NarrowWarnings } from "../components/Entry.tsx";
import {
  Hemicycle,
  chamberSeats,
  seatGiven,
  chamberSize,
  majorityParty,
  majorityWords,
  partyCounts,
  memberParty,
  partyName,
} from "../components/Hemicycle.tsx";
import { Info } from "../components/Info.tsx";
import { SessionBudget, budgetActs } from "../components/Appropriations.tsx";
import { MeasureTable } from "../components/Measures.tsx";
import { Strikers } from "../components/Strikers.tsx";
import { SessionFiscalNotes } from "../components/FiscalNotes.tsx";
import { Marked, messageTitle } from "../components/Text.tsx";
import { datesInWords, num, printedDate, sessionName, tableDates } from "../format.ts";
import { Skeleton } from "../components/Skeleton.tsx";
import { PAGE, Pager, Segmented } from "../components/Segmented.tsx";
import { ScrollCard } from "../components/ScrollCard.tsx";
import { useParamGroup, useParamState } from "../urlState.ts";
import { VoteTable, billLabel, chamberName, voteDate, type Vote } from "../components/Votes.tsx";
import { councilNote, effectiveSourceWords, noGeneralDate } from "../sessionDates.ts";
import { noteWords } from "./Sessions.tsx";
import { readerText, rosterGaps } from "../caveats.ts";
import { TabPanel, Tabs, useTabsId } from "../components/Tabs.tsx";
import { districtHref, electionYear, legislatureOf, mapOf } from "../components/District.tsx";
import { addressedTo, isPrintedBill, vetoRows } from "./Documents.tsx";
import { SessionBills } from "../components/Bills.tsx";
import { SessionTimeline } from "../components/SessionTimeline.tsx";
import {
  type ChamberCell,
  SessionPager,
  Vitals,
  YearIndex,
  sessionFinding,
  useSessionCounts,
} from "../components/SessionEntry.tsx";

const TABS = [
  ["members", "Members"],
  ["bills", "Bills"],
  ["committees", "Committees"],
  ["vetoes", "Vetoes"],
  ["votes", "Floor votes"],
  ["measures", "Ballot measures"],
  ["strikers", "Strikers"],
  ["fiscal", "Fiscal notes"],
] as const;

/** How a date is known, in parentheses after it. */
function Qualifier({ words }: { words: string | null }) {
  return words ? <span className="muted small"> ({words})</span> : null;
}

export type Recess = { began?: string | null; ended?: string | null; note?: string | null };

/** "Feb 5, 1927 to Mar 1, 1927": a recess's span, or the one date that is read. */
export function recessWords(r: Recess): string {
  const from = voteDate(r.began ?? null);
  const to = voteDate(r.ended ?? null);
  return from && to ? `${from} to ${to}` : from ? `from ${from}` : to ? `until ${to}` : "dates not read";
}

/** What a recess's note adds to its dates: "Recessed March 13 to March 18, 1927; reconvened Friday, March 18" says
 *  the dates again, so only "reconvened Friday, March 18" is kept. */
export function recessNote(note: string | null | undefined): string | null {
  const rest = datesInWords(note ?? "")
    .replace(/^Recessed [^;]*?\d{4}[;,.]?\s*/i, "")
    .trim();
  return rest || null;
}

/** "Mar 13 to Mar 18, 1927": a recess's span, the year said once where both dates share it. */
function recessSpan(r: Recess): string {
  const same = r.began && r.ended && r.began.slice(0, 4) === r.ended.slice(0, 4);
  return same ? recessWords(r).replace(/, \d{4} to /, " to ") : recessWords(r);
}

/** A session's long recesses, between convening and sine die; nothing where none is recorded (most sessions). */
function Recesses({ slug }: { slug: string }) {
  const res = useTool("coverage", { session: slug, recesses: true });
  // a failed call is said in the row, not read as no recess
  if (res.error)
    return (
      <>
        <dt>Recesses</dt>
        <dd>
          <FailedInline what="the session's recesses" retry={() => res.refetch()} />
        </dd>
      </>
    );
  const rows = res.data?.result?.sessions?.rows ?? [];
  const recesses: Recess[] = rows.find((r: { slug: string }) => r.slug === slug)?.recesses ?? [];
  if (!recesses.length) return null;
  return (
    <>
      <dt>{recesses.length === 1 ? "Recess" : "Recesses"}</dt>
      <dd>
        <ul className="plain">
          {recesses.map((r, i) => (
            <li key={i}>
              {recessSpan(r)}
              {recessNote(r.note) && <span className="muted small"> ({recessNote(r.note)})</span>}
            </li>
          ))}
        </ul>
      </dd>
    </>
  );
}

export function Session() {
  const { slug = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "members";
  const tabsId = useTabsId();
  const leg = useTool("get_legislature", { year_or_slug: slug });
  const s = leg.data?.result?.sessions?.[0];
  // a session with no roster yet (the 58th before it sits) still has its row in the sessions summary, the one cached
  // call the pager reads: its convening day, and that it has not adjourned
  const cov = useTool("coverage", { detail: true });
  const covRow = s ? undefined : cov.data?.result?.sessions?.rows?.find((r: { slug: string }) => r.slug === slug);
  // a session the index holds no row for at all keeps the year its slug gives
  const row = s?.session ?? covRow ?? { slug, year: regularYear(slug) };

  // the session's own slug: an address may name a year ("/sessions/1990"), and a year's calls take in its special
  // sessions too, under this one session's title
  const own: string = s?.session?.slug ?? covRow?.slug ?? slug;
  const current = sitsNow(own);
  const counts = useSessionCounts(s?.session?.slug ?? covRow?.slug);
  const facts = s ? chamberFacts(s.members ?? [], own, s.seats).filter((f) => f.seats.length) : [];
  // the diagram's parties are the roster's; a roster that names none gives no chamber cells (the table says so)
  const chambers: ChamberCell[] = facts.some((f) => f.seats.some((x) => x.party))
    ? facts.map((f) => ({
        chamber: f.chamber,
        listed: f.seats.length,
        size: f.size,
        check: f.check,
        party: f.party,
        counts: f.counts,
      }))
    : [];
  const finding = sessionFinding({
    senate: chambers.find((c) => c.chamber === "senate")?.party ?? null,
    house: chambers.find((c) => c.chamber === "house")?.party ?? null,
    current,
    bills: counts.bills,
  });
  // the roll calls' own notes are in their section while it is open, so they are not said twice
  const sideCaveats = () => [
    ...(rosterCaveats ?? []),
    ...counts.billCaveats,
    ...(tab === "votes" ? [] : counts.voteCaveats),
  ];
  const rosterCaveats = leg.data?.caveats
    // the members' own lead says whose roster it is and which seats changed hands since; with no roster at all it
    // says so itself, and a note on how rosters were read has nothing to qualify
    ?.filter((c: any) => (s ? !["roster_from_other_session", "seat_changes_from_journals"].includes(c.code) : false))
    .map((c: any) => (c.code === "parser_recall" ? { ...c, text: rosterGaps(c.text, s?.session?.year) } : c));

  return (
    <div className="almanac" data-world="almanac">
      <div className="entry-run">
        <p className="crumbs">
          <Link to="/sessions">Sessions</Link>
          <span className="crumb-here"> › {sessionName(row)}</span>
        </p>
        {row.slug && leg.data && <SessionPager slug={row.slug} />}
      </div>
      {row.slug && leg.data && <YearIndex slug={row.slug} />}
      <div className="entry">
        <div className="entry-main">
          <h1>
            {sessionName(row)}
            {row.year && (
              <>
                {" "}
                <span className="entry-year">{row.year}</span>
              </>
            )}
          </h1>
          {leg.isPending && <Skeleton label="Reading the session…" rows={4} />}
          {leg.error && <Failed what="the session" error={leg.error} retry={() => leg.refetch()} />}
          {leg.data && (
            <>
              {/* a narrow screen reads the warnings before the figures and the other notes folded after them; a wide
                  one has them all in the rail */}
              <NarrowWarnings caveats={sideCaveats()} />
              {finding && <p className="entry-finding">{finding}</p>}
              <Vitals
                row={row}
                chambers={chambers}
                current={current}
                bills={counts.bills}
                rollCalls={counts.rollCalls}
                governor={s?.governor}
                governorId={s?.governor_person_id}
                governorFrom={s?.governor_from}
                vetoSigners={s?.veto_signers}
                ocr={(leg.data?.caveats ?? []).some((c: { code: string }) => c.code === "ocr_text")}
                effectiveHow={effectiveSourceWords(row.general_effective_date_source)}
              />
              <SessionTimeline slug={own} convened={row.convened} sineDie={row.sine_die} />
              <NarrowNotes caveats={sideCaveats()} />
            </>
          )}
        </div>
        {leg.data && (
          <aside className="entry-side" aria-label="Notes and contents">
            <div className="entry-caveats-wide">
              <Caveats caveats={sideCaveats()} inline />
            </div>
            <Tabs
              id={tabsId}
              label="Parts of the session"
              vertical
              // the floor votes' part is left out once the count says the session has none
              items={TABS.filter(([k]) => k !== "votes" || counts.rollCalls !== 0).map(
                ([k, text]) =>
                  [
                    k,
                    text,
                    // the counts the opening holds; a section without one (the vetoes list letters, which need not
                    // match the bills vetoed) shows none
                    k === "members"
                      ? (s?.counts?.senate ?? 0) + (s?.counts?.house ?? 0) || null
                      : k === "bills"
                        ? counts.bills?.total
                        : k === "votes"
                          ? counts.rollCalls
                          : null,
                  ] as const,
              )}
              value={tab as (typeof TABS)[number][0]}
              onChange={(k) =>
                // a tab is a step in the history; each tab's filters stay in the address for a return to it
                setParams(() => {
                  const next = new URLSearchParams(window.location.search);
                  if (k === "members") next.delete("tab");
                  else next.set("tab", k);
                  return next;
                })
              }
            />
          </aside>
        )}
      </div>
      {leg.data && (
        <>
          <section className="entry-record" aria-label="The record">
            <dl className="kv">
              {!(row.convened || row.sine_die || row.general_effective_date) && (
                <>
                  <dt>Dates</dt>
                  <dd className="muted">
                    Not in the index{s?.volumes?.length ? "; the printed volume below may give them" : ""}.
                  </dd>
                </>
              )}
              <Recesses slug={own} />
              {/* the date and how it is known are in the vitals; here only what a cell cannot hold */}
              {/* an open session has no general date yet, which its sine die cell says; Council has not withheld one */}
              {((noGeneralDate(row) && !row.sine_die_note) || councilNote(row)) && (
                <>
                  <dt>General effective date</dt>
                  <dd>
                    {noGeneralDate(row) && !row.sine_die_note ? (
                      <span className="muted">
                        None: Legislative Council gives no general effective date for this special session, so an act
                        without a date of its own takes effect on a date that is uncertain.
                      </span>
                    ) : (
                      <>
                        {voteDate(row.general_effective_date ?? null) ?? <Missing />}
                        <Qualifier words={effectiveSourceWords(row.general_effective_date_source, true)} />
                      </>
                    )}
                    {councilNote(row) && (
                      <p className="small council-note">Legislative Council's note: “{councilNote(row)}”</p>
                    )}
                  </dd>
                </>
              )}
              {(() => {
                const legislature = legislatureOf(own);
                const year = legislature == null ? null : electionYear(legislature);
                return year != null && year >= 1998 ? (
                  <>
                    <dt>Elected</dt>
                    <dd>
                      <Link to={`/elections?year=${year}`}>The {year} general election</Link>
                    </dd>
                  </>
                ) : null;
              })()}
              {!s?.governor && (
                <>
                  <dt>Governor</dt>
                  <dd>
                    <span className="muted">not named in the lists read</span>
                  </dd>
                </>
              )}
              <dt>In the session laws</dt>
              <dd>
                {row.acts_indexed == null ? (
                  // a session the index holds no row for has no acts yet to count
                  <span className="muted">No act or resolution is held for this session yet.</span>
                ) : (
                  <Link to={`/acts/${encodeURIComponent(own)}`}>
                    {row.acts_indexed === 1 ? "One act or resolution" : `${num(row.acts_indexed)} acts and resolutions`}
                  </Link>
                )}
              </dd>
              <SessionBudgetRow slug={own} />
              {Array.isArray(s?.volumes) && (
                <>
                  <dt>Printed in</dt>
                  <dd>
                    {s.volumes?.length ? (
                      <ul className="plain">
                        {s.volumes.map((v: any) => (
                          <li key={v.source_url}>
                            <WebLink href={v.source_url}>{volumeLabel(v.title, s.volumes.length)}</WebLink>{" "}
                            <span className="muted small">
                              Arizona Memory{v.page_count ? `, ${num(v.page_count)} pages` : ""}
                            </span>
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <span className="muted">not yet in a printed volume</span>
                    )}
                  </dd>
                </>
              )}
              {s?.governor_message && (
                <>
                  <dt>Governor's message</dt>
                  <dd>
                    <Link to={`/messages/${encodeURIComponent(own)}`}>{messageTitle(s.governor_message.title)}</Link>{" "}
                    <span className="muted small">{printedDate(s.governor_message.date)}</span>
                  </dd>
                </>
              )}
              {row.source_note && (
                <>
                  <dt>Note</dt>
                  <dd className="muted">{noteWords(row.source_note)}</dd>
                </>
              )}
            </dl>
          </section>
          <TabPanel id={tabsId} value={tab}>
            {tab === "members" && <Members env={leg.data} slug={own} />}
            {tab === "bills" && <SessionBills slug={own} />}
            {tab === "committees" && <Committees slug={own} />}
            {tab === "vetoes" && <Vetoes slug={own} />}
            {tab === "votes" && <FloorVotes slug={own} />}
            {tab === "measures" && <Measures slug={own} />}
            {tab === "strikers" && <Strikers slug={own} members={s?.members} />}
            {tab === "fiscal" && <SessionFiscalNotes slug={own} />}
          </TabPanel>
        </>
      )}
    </div>
  );
}

/** A value the index does not hold, said in words rather than a dash (DESIGN.md, Words). */
const Missing = () => <span className="muted">not in the index</span>;

/** "Session Laws" or, for a session printed in more than one volume, the chapters each holds. */
function volumeLabel(title: string | null, count: number) {
  const m = title?.match(/Chapter (\w+) to Chapter (\w+)/i);
  return count > 1 && m ? `Session Laws, chapters ${m[1]} to ${m[2].toLowerCase()}` : "Session Laws";
}

const THIS_YEAR = new Date().getFullYear();

/** Each chamber's seats by party, as a half-circle with the counts in words under it. */
/** A clause's first letter lowered, unless it opens an acronym ("OCR misread as..."). */
const lower = (t: string) => (/^[A-Z]{2}/.test(t) ? t : t.charAt(0).toLowerCase() + t.slice(1));

/** A note's clauses, split at "; " outside parentheses: "carried from the earlier roster (47th...; party and seat as
 * there)" stays one clause. */
export function noteClauses(note: string): string[] {
  const out: string[] = [];
  let depth = 0;
  let start = 0;
  for (let i = 0; i < note.length; i++) {
    const c = note[i];
    if (c === "(") depth++;
    else if (c === ")") depth = Math.max(0, depth - 1);
    else if (c === ";" && depth === 0) {
      out.push(note.slice(start, i));
      start = i + 1;
    }
  }
  out.push(note.slice(start));
  return out.map((x) => x.trim()).filter(Boolean);
}

/** A session's slug written into a note ("47th-legislature-1st-regular-session") as its name. */
export const slugsInWords = (t: string) =>
  t.replace(/\b\d+(?:st|nd|rd|th)-legislature-\d+(?:st|nd|rd|th)-(?:regular|special)-session\b/g, (slug) =>
    sessionName({ slug }),
  );

/** Where a member's row or a part of it comes from, said short, or null for a clause on what happened: "not on the
 * session's printed roster: added from the record of the change (the State Library's page)" is "not on the printed
 * roster, added from the State Library's page"; a row carried from the legislature's earlier roster says whose;
 * "party from …", "OCR misread as …" and a footnote mark's note ("marked * on the roster: deceased") stay as they
 * are. */
export function sourceClause(clause: string): string | null {
  const added = /^not on the session's printed roster: added from the record of the change \((.+)\)$/i.exec(clause);
  if (added) return `not on the printed roster, added from ${added[1]}`;
  // "…earlier roster, that of the 47th Legislature, 1st Regular Session (party and seat as there), as …", or as
  // builds before 2026-11-30 wrote it, "…earlier roster (47th-legislature-1st-regular-session; party and seat as there)"
  const carried =
    /^not on the session's printed roster: carried from the legislature's earlier roster(?:, that of (?:the )?([^()]+?) \(|\s*\(([^;()]+); )party and seat as there\), as the record of the change has them leave during this session \((.+)\)$/i.exec(
      clause,
    );
  if (carried)
    return `not on the printed roster, carried with the party and seat from the roster of the ${slugsInWords(carried[1] ?? carried[2])}, since ${carried[3]} has them leave during this session`;
  // a footnote mark: "marked * on the roster: deceased", "the roster prints “*Deceased” before the name: …"
  if (/^(?:party from |OCR misread as |marked \S+ on the roster\b|the roster prints )/i.test(clause)) return clause;
  return null;
}

/** A note with what happened first and where the row comes from after it, each source clause short; the row and its
 * party from the same page said once ("added with the party from the State Library's page"). */
export function eventsFirst(note: string): { events: string[]; sources: string[] } {
  const events: string[] = [];
  const sources: string[] = [];
  for (const c of noteClauses(note)) {
    const said = sourceClause(c);
    if (said) sources.push(said);
    else events.push(slugsInWords(c));
  }
  const party = sources.findIndex((f) => f.startsWith("party from "));
  const added = sources.findIndex(
    (f) => party >= 0 && f.endsWith(`added from ${sources[party].slice("party from ".length)}`),
  );
  if (party >= 0 && added >= 0) {
    sources[added] = sources[added].replace(/added from /, "added with the party from ");
    sources.splice(party, 1);
  }
  return { events, sources };
}

const MONTHS = [
  "january",
  "february",
  "march",
  "april",
  "may",
  "june",
  "july",
  "august",
  "september",
  "october",
  "november",
  "december",
];

/** A note's words for comparing: lower case, each date as one token whichever way it is written. */
/** Two notes' keys hold the same words. */
const sameKey = (a: string[], b: string[]) => a.length === b.length && a.every((w) => b.includes(w));

function noteKey(part: string) {
  return (
    part
      .toLowerCase()
      .replace(/\b(\d{1,2})\/(\d{1,2})\/(\d{2,4})\b/g, (_, m, d, y) => `${y.length === 4 ? y : "20" + y}-${m}-${d}`)
      // the change's own date, in figures ("expelled 2023-04-12"), keyed as the roster's "4/12/23" is
      .replace(/\b(\d{4})-0?(\d{1,2})-0?(\d{1,2})\b/g, "$1-$2-$3")
      // the roster's "Deceased" and the change's "died" say one thing
      .replace(/\bdied\b/g, "deceased")
      .replace(/\b([a-z]+)\.? (\d{1,2}), (\d{4})\b/g, (whole, mon, d, y) => {
        const i = MONTHS.findIndex((x) => x.startsWith(mon.slice(0, 3)));
        return i < 0 ? whole : `${y}-${i + 1}-${d}`;
      })
      .split(/[^a-z0-9-]+/)
      .filter(Boolean)
  );
}

/** A roster's note without its repeated half: "Resigned 2/1/24; Amish Shah resigned on February 1, 2024." keeps the
 * sentence, since the short form says nothing it does not; dates left in figures are put in words. */
export function rosterNote(note: string) {
  // "Resigned on 3/2 to run for Congress (2026-03-02)": the date in figures is the note's, the year the roster's
  // addition; said once, with its year: "Resigned on 3/2/2026 to run for Congress", put in words below
  const dated = /\s*\((\d{4})-(\d{2})-(\d{2})\)\s*$/.exec(note);
  if (dated) {
    const [, y, m, d] = dated;
    const short = new RegExp(`\\b0?${Number(m)}/0?${Number(d)}\\b(?!/)`);
    const rest = note.slice(0, dated.index);
    if (short.test(rest)) note = rest.replace(short, `${Number(m)}/${Number(d)}/${y}`);
  }
  const { events, sources } = eventsFirst(note);
  const parts = [...events, ...sources];
  const keys = parts.map(noteKey);
  const kept = parts.filter(
    (_, i) =>
      // a lone word ("resigned") is the leaving itself, not a repeat of another part that happens to use it
      keys[i].length < 2 ||
      (!keys.some((other, j) => j !== i && keys[i].length < other.length && keys[i].every((w) => other.includes(w))) &&
        // the change's words after the roster's ("Expelled 4/12/23; expelled 2023-04-12"): said once, the first way
        !keys.some((other, j) => j < i && sameKey(keys[i], other))),
  );
  return datesInWords(tableDates(kept.join("; ")));
}

/** A roster note as a clause: an OCR'd "Swommn in" read as "Sworn in", the member's own title and name dropped from
 * its start ("Senator Jake Flake passed away..." is "passed away..."), no closing full stop. */
export function noteClause(note: string, name = "") {
  let t = note.trim().replace(/^Sw[a-z]{2,4}n in\b/, "Sworn in");
  const own = new RegExp(
    `^(?:Senator|Representative|Rep\\.|Sen\\.)?\\s*${name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\s+`,
    "i",
  );
  if (name) t = t.replace(own, "");
  t = datesInWords(t.replace(/\.$/, ""));
  // a clause that opens on a name ("Jerry Lewis sworn in...") keeps its capitals; "Resigned Jan. 8" is not a name
  return /^[A-Z][a-z]+ [A-Z][a-z]*\b(?!\.)/.test(t) ? t : lower(t);
}

/** A seat that changed hands, as get_legislature's seat_changes give it (from the journals and Richards' History). */
export type SeatChange = {
  chamber: string;
  county?: string | null;
  district?: number | null;
  left: { person_id?: string | null; name: string };
  how?: string | null;
  left_date?: string | null;
  successor: { person_id?: string | null; name: string };
  appointed_date?: string | null;
  seated_date?: string | null;
  source?: string | null;
};

/** How a member left, as a verb: "resigned", "died", "was expelled"; a change the sources name no cause for "left". */
export const leftHow = (how?: string | null) =>
  how === "resigned" || how === "died" || how === "declined to take the oath"
    ? how
    : how === "expelled"
      ? "was expelled"
      : "left";

/** "Harry W. Hill resigned Jul 10, 1933, succeeded by C. C. Olney, seated Jul 18, 1933": a seat's change in words. */
export function seatChangeWords(c: SeatChange) {
  const left = `${c.left.name} ${leftHow(c.how)}${c.left_date ? ` ${voteDate(c.left_date)}` : ""}`;
  const when = [
    c.appointed_date && `appointed ${voteDate(c.appointed_date)}`,
    c.seated_date && `seated ${voteDate(c.seated_date)}`,
  ].filter(Boolean);
  return `${left}, succeeded by ${c.successor.name}${when.length ? `, ${when.join(" and ")}` : ""}`;
}

/** Where a seat is: "Senate, district 4", or before districts "Senate, Greenlee County". */
export function seatPlace(m: {
  chamber: string;
  district?: number | null;
  county?: string | null;
  counties?: string | null;
}) {
  const where = m.district != null ? `district ${m.district}` : (m.county ?? m.counties);
  return `${m.chamber === "senate" ? "Senate" : "House"}${where ? `, ${m.district == null ? `${where} County` : where}` : ""}`;
}

/** A leaver's row as a seat change, where the journals or Richards' History name the change (not inferred from a
 * roster's note): its successor's seating is in the note ("…, seated 1933-07-20"). */
export function memberChange(m: any): SeatChange | null {
  const pt = m.partial_term;
  if (pt?.inferred !== false || !pt.left_mid_term || !pt.replaced_by) return null;
  return {
    chamber: m.chamber,
    district: m.district,
    county: m.counties,
    left: { person_id: m.person_id, name: m.name },
    how: pt.how,
    left_date: pt.left_date,
    successor: { name: pt.replaced_by },
    seated_date: /\bseated (\d{4}-\d\d-\d\d)\b/.exec(m.note ?? "")?.[1] ?? null,
    source: pt.source,
  };
}

/** What a member's row says beyond their role: a roster's note, a member who had left by a borrowed roster's
 * session, and a successor the sources add who is on no printed roster. */
export function memberNote(m: any): string | null {
  const parts: string[] = [];
  if (m.added) {
    const pt = m.partial_term ?? {};
    const seated = pt.seated_date ? `, seated ${voteDate(pt.seated_date)}` : "";
    parts.push(`Added, not on a printed roster: succeeded ${m.fills?.name ?? pt.replaced ?? "a member"}${seated}.`);
  }
  if (m.present === false) {
    const how = m.not_member?.how;
    parts.push(`Not a member at this session${!m.note && how ? `: ${leftHow(how)}` : ""}.`);
  }
  if (m.note) {
    const t = datesInWords(rosterNote(m.note));
    parts.push(t.charAt(0).toUpperCase() + t.slice(1));
  }
  return parts.length ? parts.join(" ") : null;
}

/** A member who left or joined mid-term with no other member paired: "Mark DeSimone left (resigned
 * on July 24, 2008)". */
export function changeWords(m: { name: string; partial_term?: { joined_mid_term?: boolean; note?: string } }) {
  const parts = eventsFirst(m.partial_term?.note ?? "");
  const said = [...parts.events, ...parts.sources].join("; ");
  const note = said ? noteClause(said, m.name) : "";
  return `${m.name} ${m.partial_term?.joined_mid_term ? "joined" : "left"}${note ? ` (${note})` : ""}`;
}

/** A successor's note said once: the index's "to succeed X (resigned)" goes where the roster's "to replace X who
 * resigned" says it already, and "to succeed X" goes where X is the member the sentence has just named. */
export function successorNote(note: string, predecessor: string) {
  // split outside brackets: "(the 2021 Senate journal; the 2022 House journal gives …)" is one clause
  const parts = noteClauses(note)
    .map((p) => p.replace(/\.$/, ""))
    .filter(Boolean);
  const replaces = parts.some((p) => /\bto replace\b/i.test(p));
  const esc = predecessor.trim().replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const named = esc ? new RegExp(`\\s*\\bto succeed\\s+${esc}(?:\\s*\\([^)]*\\))?`, "i") : null;
  return parts
    .filter((p) => !(replaces && /^to succeed\b/i.test(p)))
    .map((p) => (named ? p.replace(named, "") : p))
    .filter(Boolean)
    .join("; ");
}

/** "Russell Pearce, then Jerry Lewis (sworn in on 11/22/2011)": a seat that changed hands mid-term. Where the
 * successor's own roster note says whom they replaced and it is someone else, the pairing is not claimed. */
export function replacementWords(
  m: { name: string; note?: string | null; partial_term?: { replaced_by?: string } },
  successor?: { partial_term?: { note?: string } },
) {
  const by = m.partial_term?.replaced_by;
  if (!by) return null;
  const note = noteClause(successorNote(successor?.partial_term?.note ?? "", m.name)).replace(/^./, (c) =>
    c.toUpperCase(),
  );
  const surname = m.name.trim().split(/\s+/).at(-1) ?? "";
  const shown = /sworn|appointed|elected/i.test(note)
    ? ` (${note.charAt(0).toLowerCase()}${note.slice(1).replace(/\.$/, "")})`
    : "";
  if (/replac/i.test(note) && surname && !note.toLowerCase().includes(surname.toLowerCase()))
    return `${m.name} left, and ${by} joined${shown}; the note names another member as the one replaced`;
  // "Sworn in January 19, 2018 to replace Debbie Lesko who resigned January 8, 2018.": each half to its member
  const split = /^(.+?)\s+to replace\s+(?:Senator\s+|Representative\s+)?.+?(?:\s+who\s+(?:was\s+)?(.+?))?\.?$/i.exec(
    note,
  );
  if (split && surname && note.toLowerCase().includes(surname.toLowerCase())) {
    // the successor's note may not say why the seat fell empty; the member's own roster note may ("Resigned on...")
    const why = split[2] ? lower(split[2]) : m.note ? noteClause(m.note, m.name) : "";
    return `${m.name}${why ? ` (${why})` : ""}, then ${by} (${lower(split[1])})`;
  }
  // "appointed to succeed W. G. Rosenbaum (died)": the reason the sentence drops with his name goes to him
  const esc = m.name.trim().replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const why = new RegExp(`\\bto succeed\\s+${esc}\\s*\\(([^)]+)\\)`, "i").exec(
    successor?.partial_term?.note ?? "",
  )?.[1];
  const said = why && !/^left the seat$/i.test(why.trim()) ? ` (${datesInWords(why.trim())})` : "";
  return `${m.name}${said}, then ${by}${shown}`;
}

/** Each chamber as the seat diagram draws it (the member serving last in each seat): its party counts, its size,
 * whether a seat short is a vacancy the roster notes, the size to check the count against where the roster lists a
 * different number for no reason it gives, and the party that held the majority where the count can tell. */
export function chamberFacts(members: any[], slug: string, seatsGiven?: { senate?: number; house?: number } | null) {
  const vacated = (c: string) => members.some((m) => m.chamber === c && m.partial_term?.left_mid_term);
  return (["senate", "house"] as const).map((c) => {
    const seats = chamberSeats(members, c);
    const size = seatsGiven?.[c] ?? chamberSize(slug, c);
    const vacancy = !!size && seats.length < size && vacated(c);
    const check = size && size !== seats.length && !vacancy ? size : undefined;
    const counts = partyCounts(seats);
    return { chamber: c, seats, size, vacancy, check, counts, party: majorityParty(counts, check) };
  });
}

/** Whether a legislature sits now: the Nth sits in 1911 + 2N and the year after, so it is spoken of in the present. */
export function sitsNow(slug: string) {
  const leg = Number(/^(\d+)(?:st|nd|rd|th)-legislature/.exec(slug)?.[1]);
  return leg > 0 && 1911 + 2 * leg >= THIS_YEAR - 1;
}

function ChamberMakeup({
  members,
  slug,
  seatsGiven,
  seatChanges = [],
}: {
  members: any[];
  slug: string;
  /** a borrowed roster's seats that changed hands by this session */
  seatChanges?: SeatChange[];
  /** the chamber sizes the index gives (0632c87), where it gives them */
  seatsGiven?: { senate?: number; house?: number } | null;
}) {
  const current = sitsNow(slug);
  const facts = chamberFacts(members, slug, seatsGiven).filter((f) => f.seats.length);
  const chambers = facts.map((f) => [f.chamber, f.seats] as const);
  // a roster that gives no member's party would draw every seat grey: the table below says as much
  if (!chambers.some(([, seats]) => seats.some((x) => x.party))) return null;
  // a borrowed roster's changes are the sources' own list; otherwise each leaver's row pairs them
  const replaced = seatChanges.length
    ? []
    : members.filter((m) => m.partial_term?.left_mid_term && m.partial_term?.replaced_by);
  const changes = seatChanges.toSorted((a, b) => (a.seated_date ?? "9").localeCompare(b.seated_date ?? "9"));
  // the comings and goings not paired with another member, by seat
  const unpaired = members
    .filter(
      (m) =>
        (m.partial_term?.left_mid_term && !m.partial_term?.replaced_by) ||
        (m.partial_term?.joined_mid_term && !m.partial_term?.replaced),
    )
    .toSorted((a, b) =>
      a.chamber === b.chamber ? (a.district ?? 0) - (b.district ?? 0) : a.chamber === "senate" ? -1 : 1,
    );
  return (
    <section className="card makeup">
      <div className="makeup-grid">
        {facts.map(({ chamber: c, seats, counts, size, vacancy, check }) => {
          const words = counts.map(([p, n]) => `${partyName(p)} ${num(n)}`).join(", ");
          return (
            <figure key={c}>
              <figcaption>
                <h2>
                  {c === "senate" ? "Senate" : "House"}{" "}
                  <span className="muted">
                    (
                    {vacancy
                      ? `${num(seats.length)} serving, of ${num(size)} seats`
                      : size && size !== seats.length
                        ? `${num(seats.length)} listed, of ${num(size)} seats`
                        : `${num(seats.length)} seats`}
                    )
                  </span>
                </h2>
                {/* a seat short for a resignation the roster notes is a vacancy, so the count stands; any other
                    difference from the chamber's size makes the majority the roster's guess, said as such */}
                {(() => {
                  const finding = majorityWords(counts, c === "senate" ? "Senate" : "House", current, check);
                  return finding && <p className="chart-finding">{finding}</p>;
                })()}
              </figcaption>
              <Hemicycle seats={seats} label={`${c === "senate" ? "Senate" : "House"}: ${words}`} />
              <p className="makeup-counts">
                {counts.map(([p, n]) => (
                  <span key={p}>
                    <span className={`swatch ${p === "D" ? "d" : p === "R" ? "r" : p ? "other" : "unknown"}`} />
                    {partyName(p)} <strong>{num(n)}</strong>
                  </span>
                ))}
              </p>
            </figure>
          );
        })}
      </div>
      {/* a seat left empty by a resignation the roster notes is a vacancy, not a gap in the reading */}
      {facts.some((f) => f.check) && (
        <p className="small">
          The roster lists more or fewer members than the chamber has seats: it misses a member, or lists a successor
          without saying whom they replaced. The party split is the roster's, so check it against the journal before
          relying on it.
        </p>
      )}
      {changes.length > 0 && (
        <div className="small">
          <p className="replaced-head">
            {changes.length === 1 ? "A seat changed hands" : `${num(changes.length)} seats changed hands`} by this
            session; the diagram shows the members sitting at it.
          </p>
          <ul className="plain replaced">
            {changes.map((c, i) => (
              <li key={i}>
                {seatPlace(c)}: {seatChangeWords(c)}
                {c.source === "richards" && <span className="muted"> (Richards' History only)</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
      {replaced.length > 0 && (
        <div className="small">
          <p className="replaced-head">
            {replaced.length === 1 ? "A seat changed hands" : `${num(replaced.length)} seats changed hands`} during the
            legislature;{" "}
            {/* a successor seated only at a later session is not on this roster, so the member who left keeps the seat */}
            {replaced.every((m) => seatGiven(m, members))
              ? "the diagram shows the member serving last."
              : "the diagram shows each successor this roster lists, and otherwise the member who sat at this session."}
          </p>
          <ul className="plain replaced">
            {replaced.map((m) => (
              <li key={m.name}>
                {seatPlace(m)}:{" "}
                {memberChange(m)
                  ? seatChangeWords(memberChange(m)!)
                  : datesInWords(
                      replacementWords(
                        m,
                        members.find((x) => x.name === m.partial_term.replaced_by),
                      ) ?? "",
                    )}
                {m.partial_term.inferred && <span className="muted"> (worked out from the later rosters)</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
      {unpaired.length > 0 && (
        <div className="small">
          <p className="replaced-head">
            {replaced.length ? "Other members who" : "Members who"} left or joined during the legislature:
          </p>
          <ul className="plain replaced">
            {unpaired.map((m) => (
              <li key={`${m.chamber}-${m.name}`}>
                {seatPlace(m)}: {datesInWords(changeWords(m))}
              </li>
            ))}
          </ul>
        </div>
      )}
      <p className="muted small">Hover a seat for the member, or click it for their career.</p>
    </section>
  );
}

/** The year of a regular session from its slug: from the 2nd legislature (1915) the Nth's first sits in 1911 + 2N,
 * its second the year after (the 1st sat in 1912). A special session's year is not in its slug. */
export function regularYear(slug: string): number | undefined {
  const m = /^(\d+)(?:st|nd|rd|th)-legislature-([12])(?:st|nd)-regular-session$/.exec(slug);
  return m && Number(m[1]) >= 2 ? 1910 + 2 * Number(m[1]) + Number(m[2]) : undefined;
}

/** What the Members part says where no roster is held: a sitting or coming legislature's is not yet read. */
export function noRosterWords(slug: string): { text: string; election: number | null } {
  const legislature = legislatureOf(slug);
  if (!sitsNow(slug) || legislature == null)
    return { text: "No roster or officials list is held for this session.", election: null };
  return {
    text: "No roster is held for this session yet. Rosters are read from the printed session laws and the chambers' journals, which come after a session sits.",
    election: electionYear(legislature) >= 1998 ? electionYear(legislature) : null,
  };
}

function NoRoster({ slug }: { slug: string }) {
  const { text, election } = noRosterWords(slug);
  return (
    <section className="card">
      <p className="muted">
        {text}
        {election != null && (
          <>
            {" "}
            The members were chosen in <Link to={`/elections?year=${election}`}>the {election} general election</Link>.
          </>
        )}
      </p>
    </section>
  );
}

function Members({ env, slug }: { env: any; slug: string }) {
  const s = env.result?.sessions?.[0];
  const [chamber, setChamber] = useParamState("chamber");
  const [q, setQ] = useParamState("member");
  const members = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return (s?.members ?? []).filter(
      (m: any) =>
        (!chamber || m.chamber === chamber) &&
        (!needle || `${m.name} ${m.home ?? ""} ${m.district ?? ""} ${m.party ?? ""}`.toLowerCase().includes(needle)),
    );
  }, [s, chamber, q]);
  // no roster: the part says so in words, once (the rail holds no roster note then)
  if (!s || (!s.members?.length && !s.officials?.length)) return <NoRoster slug={slug} />;
  return (
    <>
      {/* the roster's caveats are beside the opening, whose chamber counts are the roster's; the line below says
          whose roster this is, and links it */}
      {s.roster_from && (
        <p>
          No roster is printed for this session. These are the members as listed for the{" "}
          <Link to={`/sessions/${encodeURIComponent(s.roster_from)}`}>{sessionName({ slug: s.roster_from })}</Link>
          {s.seat_changes?.length
            ? `, with the ${s.seat_changes.length === 1 ? "seat" : `${num(s.seat_changes.length)} seats`} that changed hands by then, from the journals and Richards' History of the Arizona State Legislature: a member who had left is marked, and a successor is added. A member's role is the one held in that session`
            : "; a seat filled or vacated in between is not shown, and a member's role is the one held in that session"}
          {/* a special session's own journal can name another Speaker (1934's third: W. G. Rosenbaum, not S. A. Spear) */}
          {s.officials?.length > 0 && " (this session's own officers are listed under the members)"}.
        </p>
      )}
      {env.coverage?.roster_gaps && (
        <p className="muted small">
          {rosterGaps(readerText("parser_recall", env.coverage.roster_gaps), s.session?.year)}
        </p>
      )}
      <ChamberMakeup
        members={s.members ?? []}
        slug={s.session_slug}
        seatsGiven={s.seats}
        seatChanges={s.roster_from ? (s.seat_changes ?? []) : []}
      />
      <div className="filters">
        <Segmented
          legend="Chamber"
          name="chamber"
          value={chamber}
          onChange={setChamber}
          options={[
            ["", "Both", (s.counts?.senate ?? 0) + (s.counts?.house ?? 0)],
            ["senate", "Senate", s.counts?.senate ?? 0],
            ["house", "House", s.counts?.house ?? 0],
          ]}
        />
        <input
          type="search"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Filter by name, home, district or party"
          aria-label="Filter members"
        />
        <span className="muted small" role="status">
          {num(members.length)} shown
        </span>
      </div>
      <ScrollCard label="Members">
        {!members.length ? (
          // a filter that matches no one is not a missing roster
          <p className="muted">
            {(s.members ?? []).length ? (
              <>
                No member matches the filter.{" "}
                <button
                  type="button"
                  className="link"
                  onClick={() => {
                    setQ("");
                    setChamber("");
                  }}
                >
                  Show every member
                </button>
              </>
            ) : (
              "No roster is held for this session."
            )}
          </p>
        ) : (
          <table>
            <caption className="sr-only">Members of the session, by chamber and district</caption>
            <thead>
              <tr>
                <th>Name</th>
                <th>Chamber</th>
                <th className="r">District</th>
                <th>Party</th>
                <th>Home</th>
                {/* a borrowed roster's roles are the other session's */}
                <th>{s.roster_from ? "Role in that session" : "Role"}</th>
              </tr>
            </thead>
            <tbody>
              {members.map((m: any, i: number) => (
                <tr key={i}>
                  <td>
                    <Link
                      to={
                        m.person_id
                          ? `/people/${encodeURIComponent(m.person_id)}`
                          : `/people?name=${encodeURIComponent(m.name)}`
                      }
                    >
                      {m.name}
                    </Link>
                  </td>
                  <td>{chamberName(m.chamber)}</td>
                  <td className="r">
                    {m.district == null ? (
                      <span className="muted">{m.counties ?? "not listed"}</span>
                    ) : mapOf(legislatureOf(s.session_slug)) ? (
                      <Link to={districtHref(m.district, "legislative", legislatureOf(s.session_slug))}>
                        {m.district}
                      </Link>
                    ) : (
                      m.district
                    )}
                  </td>
                  <td>
                    {m.party_source === "predecessor" ? (
                      <>
                        <span className="unsure">{memberParty(m.party)}</span>
                        <Info
                          label={`How ${m.name}'s party is known`}
                          text={`No roster prints ${m.name}'s party; it is taken from ${m.fills?.name ?? "the member succeeded"}'s, since an appointed successor was of the departed member's party.`}
                        />
                      </>
                    ) : (
                      memberParty(m.party)
                    )}
                    {m.party_note && <span className="muted small"> {m.party_note}</span>}
                  </td>
                  <td>{m.home ?? <span className="muted">not listed</span>}</td>
                  {/* a roster note ("Sworn in February 8, 2024 to replace …") keeps a readable measure, so the row does not
                      grow tall and blank where the table scrolls on a phone */}
                  <td className={memberNote(m) ? "small role-note" : "small"}>
                    {m.role ?? ""}
                    {memberNote(m) && <span className="muted"> {memberNote(m)}</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </ScrollCard>
      {s.officials?.length > 0 && (
        <ScrollCard label="Officers and officials">
          <h2>Officers and officials</h2>
          <table>
            <thead>
              <tr>
                <th>Body</th>
                <th>Office</th>
                <th>Name</th>
                {/* where each is read: a journal's officers page (linked), else the Session Laws' list */}
                {s.officials.some((o: any) => o.journal_page) && <th>Read from</th>}
              </tr>
            </thead>
            <tbody>
              {s.officials.map((o: any, i: number) => (
                <tr key={i}>
                  <td className="muted">{o.body}</td>
                  <td>{o.office}</td>
                  <td>
                    {/* an official may have sat in the legislature before or after: the person's page where the index
                        links one, else every record under the name (terms, offices held, elections) */}
                    <Link
                      to={
                        o.person_id
                          ? `/people/${encodeURIComponent(o.person_id)}`
                          : `/people?name=${encodeURIComponent(o.name)}`
                      }
                    >
                      {o.name}
                    </Link>
                    {o.party && <span className="muted"> ({o.party})</span>}
                    {officialNote(o.note) && <span className="muted small"> {officialNote(o.note)}</span>}
                  </td>
                  {s.officials.some((x: any) => x.journal_page) && (
                    <td className="small">
                      <JournalPage at={o.journal_page} />
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </ScrollCard>
      )}
    </>
  );
}

/** An official's note as the list prints it ("resigned effective 7/21/06", a Court of Appeals judge's "Division 1,
 * Department B"), less the congressional list's word on where to send mail, which says nothing of the person. */
export function officialNote(note: string | null | undefined) {
  const n = (note ?? "").trim();
  return !n || /^Addresses as given are/i.test(n) ? null : n;
}

/** "38778 p3", an Arizona Memory item and page, as the item's page there; "38778" alone, the item. */
export function journalPageOf(at: string | null | undefined): { href: string; page: number | null } | null {
  const m = /^(\d+)(?:\s+p0*(\d+))?$/.exec((at ?? "").trim());
  return m ? { href: `https://azmemory.azlibrary.gov/nodes/view/${m[1]}`, page: m[2] ? Number(m[2]) : null } : null;
}

/** An official's source: the journal's officers page, linked, else the Session Laws' list of officers. */
function JournalPage({ at }: { at?: string | null }) {
  const j = journalPageOf(at);
  if (!at) return <span className="muted">the Session Laws</span>;
  if (!j) return <span className="muted">{at}</span>;
  return (
    <a href={j.href} target="_blank" rel="noreferrer">
      Journal{j.page != null && `, page ${j.page}`}
    </a>
  );
}

function Committees({ slug }: { slug: string }) {
  const res = useTool("get_committees", { year_or_slug: slug });
  // a session has ninety-odd committees: a filter by committee or member narrows them, its words marked where they fell
  const [q, setQ] = useState("");
  if (res.isPending) return <Skeleton label="Reading the committees…" shape="table" rows={4} />;
  if (res.error) return <Failed what="the committees" error={res.error} retry={() => res.refetch()} />;
  const all: any[] = res.data.result?.committees ?? [];
  const needle = q.trim().toLowerCase();
  const list = needle
    ? all.filter(
        (c) =>
          `${c.committee} ${c.chamber}`.toLowerCase().includes(needle) ||
          c.members.some((m: any) => String(m.name).toLowerCase().includes(needle)),
      )
    : all;
  const words = needle ? [q.trim()] : [];
  // each session's roster source is given once, in sources; older indexes put it on every committee
  const sources: Record<string, string> = res.data.result?.sources ?? {};
  return (
    <EnvelopeView env={res.data}>
      {!all.length && <section className="card muted">No committee rosters are held for this session.</section>}
      {all.length > 0 && (
        <div className="filters">
          <input
            type="search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Filter by committee or member"
            aria-label="Filter committees by committee or member"
          />
          <span className="muted small" role="status">
            {needle
              ? `${num(list.length)} of ${num(all.length)} committees match “${q.trim()}”`
              : `${num(all.length)} committees`}
          </span>
        </div>
      )}
      {needle && !list.length && <p className="muted">No committee or member of this session has those words.</p>}
      <div className="committee-grid">
        {list.map((c: any, i: number) => (
          <section className="card" key={i}>
            <h3 className="committee-name">
              <Marked text={c.committee} words={words} /> <span className="muted small">{c.chamber}</span>
            </h3>
            <ul className="plain small">
              {c.members.map((m: any, j: number) => (
                <li key={j}>
                  <Link to={`/people?name=${encodeURIComponent(m.name)}`}>
                    <Marked text={m.name} words={words} />
                  </Link>
                  {/* a role's date ("member until 2024-06-13") is read as a day */}
                  {m.role && m.role !== "member" && (
                    <span className="muted"> ({datesInWords(m.role.replace(/_/g, " "))})</span>
                  )}
                </li>
              ))}
            </ul>
            <p className="muted small">
              {/^\d/.test(c.as_of ?? "") ? `Roster as of ${voteDate(c.as_of)}` : "Roster date varies"}
              <Info
                label={`Where the ${c.committee} roster comes from`}
                text={
                  <>
                    {!/^\d/.test(c.as_of ?? "") && <span className="info-line">As of {c.as_of}.</span>}
                    {(sources[c.session_slug] ?? c.source) && (
                      <span className="info-line">Source: {sources[c.session_slug] ?? c.source}</span>
                    )}
                  </>
                }
              />
            </p>
          </section>
        ))}
      </div>
    </EnvelopeView>
  );
}

function Vetoes({ slug }: { slug: string }) {
  const res = useTool("get_vetoes", { year_or_slug: slug });
  if (res.isPending) return <Skeleton label="Reading the vetoes…" shape="table" rows={4} />;
  if (res.error) return <Failed what="the vetoes" error={res.error} retry={() => res.refetch()} />;
  const r = res.data.result;
  // a column of signers only where two governors signed the session's letters (2009: Napolitano, then Brewer)
  const signers = new Set((r?.vetoes ?? []).map((v: any) => v.signer).filter(Boolean));
  const bySigner = signers.size > 1;
  return (
    <EnvelopeView env={res.data}>
      <p className="muted small">
        {num(r?.bills_total)} bills vetoed
        {r?.bills_unnamed ? `, ${num(r.bills_unnamed)} of them not named in the letters read` : ""}.
      </p>
      <section className="card">
        {!r?.vetoes?.length ? (
          <p className="muted">No vetoes are held for this session.</p>
        ) : (
          <table className="stack-table">
            <caption className="sr-only">The session's vetoes, each with its date, subject and addressee</caption>
            <thead>
              <tr>
                <th>Bill</th>
                <th>Date</th>
                <th>Subject</th>
                <th>To</th>
                {bySigner && <th>Signed by</th>}
              </tr>
            </thead>
            <tbody>
              {vetoRows(r.vetoes as any[]).map((v: any, i: number) => (
                <tr key={i}>
                  <td className="nowrap stack-head">
                    {v.bill ? (
                      <Link to={`/vetoes/${encodeURIComponent(v.session_slug)}/${encodeURIComponent(v.bill)}`}>
                        {billLabel(v.bill)}
                      </Link>
                    ) : (
                      <span className="muted">unnamed</span>
                    )}
                    {/* the bill was signed and items in it struck: not a bill that failed */}
                    {v.line_item && <span className="flag">item veto, signed</span>}
                  </td>
                  <td className="nowrap" data-label="Date">
                    {voteDate(v.date ?? null) ?? (
                      <span className="muted">{isPrintedBill(v) ? "no letter held; the bill printed" : "no date"}</span>
                    )}
                  </td>
                  <td className="stack-wide" data-label="Subject">
                    {v.summaries?.[0]?.title ?? v.subject ?? <span className="muted">not read</span>}
                  </td>
                  <td className="muted small" data-label="To">
                    {addressedTo(v.addressee)?.replace(/^to /, "")}
                  </td>
                  {bySigner && (
                    <td className="small" data-label="Signed by">
                      {v.signer ?? <span className="muted">not read</span>}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </EnvelopeView>
  );
}

const MOTIONS = [
  "third reading",
  "final reading",
  "committee of the whole",
  "conference report",
  "concur",
  "reconsider",
  "confirmation",
  "veto override",
];

/** The session's roll calls, newest last, filtered by motion and result and paged by the server. */
function FloorVotes({ slug }: { slug: string }) {
  // a new filter starts at the first page, in the same update
  const [f, update] = useParamGroup({ motion: "", result: "", "voted-on": "", "votes-from": "0" });
  const patch = (changes: { motion?: string; result?: string; "voted-on"?: string }) =>
    update({ ...changes, "votes-from": "0" });
  const motion = f.motion;
  const outcome: "" | "passed" | "failed" = f.result === "passed" || f.result === "failed" ? f.result : "";
  const question = f["voted-on"];
  const offset = Math.max(0, Math.floor(Number(f["votes-from"])) || 0);
  const setOffset = (o: number) => update({ "votes-from": String(o) });
  const res = useTool("get_floor_votes", {
    year_or_slug: slug,
    motion: motion || undefined,
    question: question || undefined,
    outcome: outcome || undefined,
    offset: offset || undefined,
  });
  const r = res.data?.result;
  const votes: Vote[] = r?.floor_votes ?? [];
  const pager = r && (
    <Pager offset={offset} shown={votes.length} total={r.total} noun="Roll calls" onOffset={setOffset} />
  );
  return (
    <>
      <div className="filters">
        {/* visible labels, as the Elections controls have: the chosen option alone does not say what it narrows */}
        <label>
          Motion{" "}
          <select value={motion} onChange={(e) => patch({ motion: e.target.value })}>
            <option value="">Every motion</option>
            {MOTIONS.map((m) => (
              <option key={m} value={m}>
                {m.charAt(0).toUpperCase() + m.slice(1)}
              </option>
            ))}
          </select>
        </label>
        <label>
          Voted on{" "}
          <select value={question} onChange={(e) => patch({ "voted-on": e.target.value })}>
            <option value="">Bills, amendments and motions</option>
            <option value="measure">Bills only</option>
            <option value="amendment">Amendments only</option>
            <option value="procedure">Procedural motions only</option>
            <option value="nomination">Nominations only</option>
          </select>
        </label>
        <Segmented
          legend="Result"
          name="outcome"
          value={outcome}
          onChange={(v) => patch({ result: v })}
          options={[
            ["", "Any result"],
            ["passed", "Passed"],
            ["failed", "Failed"],
          ]}
        />
      </div>
      {res.isPending && <Skeleton label="Reading the roll calls…" shape="table" rows={8} />}
      {res.error && <Failed what="the roll calls" error={res.error} retry={() => res.refetch()} />}
      {res.data && (
        <EnvelopeView env={{ ...res.data, caveats: res.data.caveats?.filter((c: any) => c.code !== "truncated") }}>
          {pager}
          <section className="card">
            {votes.length ? (
              <VoteTable votes={votes} showBill />
            ) : (
              <p className="muted">No roll call of this session matches.</p>
            )}
          </section>
          {votes.length > PAGE / 4 && pager}
        </EnvelopeView>
      )}
    </>
  );
}

function Measures({ slug }: { slug: string }) {
  const res = useTool("get_ballot_measures", { year_or_slug: slug });
  if (res.isPending) return <Skeleton label="Reading the ballot measures…" shape="table" rows={4} />;
  if (res.error) return <Failed what="the ballot measures" error={res.error} retry={() => res.refetch()} />;
  return (
    <EnvelopeView env={res.data}>
      <MeasureTable
        measures={res.data.result?.measures ?? []}
        caption={`Ballot measures in ${sessionName({ slug })}`}
      />
    </EnvelopeView>
  );
}

/** The "Budget acts" row of the session's card, only where the Annual Financial Report ties lines to its acts. */
function SessionBudgetRow({ slug }: { slug: string }) {
  const res = useTool("get_appropriations", { session: slug, limit: 2000 }, { enabled: !!slug, paged: true });
  // a failed call keeps the row and says so here: mounting SessionBudget on the error would
  // refetch the failed query, and the row would flicker between pending and failed without end
  if (res.error)
    return (
      <>
        <dt>Budget acts</dt>
        <dd>
          <FailedInline what="the session's budget acts" retry={() => res.refetch()} />
        </dd>
      </>
    );
  if (!budgetActs(res.data?.result ?? [], slug).length) return null;
  return (
    <>
      <dt>Budget acts</dt>
      <dd>
        <SessionBudget slug={slug} />
      </dd>
    </>
  );
}
