// The caveats and coverage that come with every result. Shown, never tucked away (ADR 0003, 0012).
import { WebLink } from "./WebLink.tsx";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import type { Caveat, Envelope } from "../api.ts";
import { readerText } from "../caveats.ts";
import { actHref, actLabel, waybackDate } from "./Text.tsx";
import { sessionName, specialSessionOf, unofficialWords, voteDate } from "../format.ts";

// caveats (store.CAVEAT_CODES) that mean the text or answer shown may not be the one asked for
const WARN = new Set([
  "unofficial_results",
  "snapshot_gap",
  "no_snapshot",
  "not_found",
  "partial_title",
  "effective_uncertain",
  "referendum_rejected",
  "never_took_effect",
  // a later act repealed the session-law section that renumbered this one; the history still shows the renumbering
  "renumbering_repealed",
  "not_yet_effective",
  "ambiguous",
  "repealed",
  "scheduled_repeal",
  // the history ends in a repeal while the text shown is in force: the reader must see it before relying on either
  "repealed_but_compiled",
  // a whole title, chapter or article repeal and a later act's repeal or renumbering by number both reach the section;
  // which one ended it is not settled (builds after the 2026-12-10 release)
  "end_unsettled",
  // the history ends by enacting the section, yet no compilation holds it under this number
  "removed_unrecorded",
  "conditional_enactment",
  "truncated",
  "no_expenditure_printed",
  "opinion_advisory",
]);

// what each caveat means for the reader, in plain words; the server's code stays in the tooltip
export const LABEL: Record<string, string> = {
  snapshot_gap: "Gap in the record",
  no_snapshot: "No compiled text",
  not_found: "Not found",
  redirected: "Address moved",
  refiled_snapshot: "Text filed under another year",
  opinion_advisory: "Advice, not law",
  text_not_released: "Parts held back",
  partial_title: "Partial title",
  multiple_versions: "More than one version",
  effective_uncertain: "Effective date uncertain",
  referendum_rejected: "Rejected by the voters",
  never_took_effect: "Never took effect",
  // a change's date read by machine from the act's own words (added in 0.3.0)
  date_settled: "Date read from the act's words",
  // an amendment whose retroactive clause names only part of the section (42-1310.01; added in 0.3.0)
  retroactive_in_part: "Retroactive in part",
  // an act whose day a later act moved after that day had passed (Laws 1995, ch. 132; added in 0.3.0)
  amended_late: "Date moved late",
  end_unsettled: "End not settled",
  renumbering_repealed: "Renumbering undone",
  // a section amended under a number no act read adds it under (after a move away): it exists, its adding act unread
  add_not_read: "Adding act not read",
  not_yet_effective: "Not yet in force",
  ocr_text: "Read from scans",
  parser_recall: "Incomplete reading",
  live_crawl_in_progress: "Not all collected",
  truncated: "Shortened",
  argument_ignored: "Request detail not used",
  struck_text: "Struck wording shown",
  added_text: "Added wording shown",
  repealed: "Repealed",
  ambiguous: "Ambiguous",
  reprint: "Reprint",
  number_reused: "Number reused",
  chaptered_version: "Chaptered version",
  voter_protected: "Voter-protected",
  scheduled_repeal: "Repeal scheduled",
  conditional_enactment: "Takes effect only on a condition",
  // an act that waited on a condition the index shows was met (builds from 2026-12-09): its date is the day it was met
  condition_settled: "In force once its condition was met",
  roster_from_other_session: "Roster from another session",
  seat_changes_from_journals: "Seats that changed hands",
  inferred_link: "Linked by name",
  district_figures: "Where the figures come from",
  captured_only: "Only what the archive captured",
  emergency_disputed: "Emergency clause disputed",
  enactment_requirement: "A two-thirds vote, not an emergency clause",
  journal_only: "From the journal alone",
  older_code: "Before the Arizona Revised Statutes",
  roster_as_captured: "Roster from azleg.gov",
  winner_inferred: "Winners filled in",
  budgetary_basis: "Budget figures",
  appropriation_link: "Tied to acts by amount",
  missing_years: "Years not held",
  no_expenditure_printed: "No expenditure printed",
  agency_not_printed: "No agency printed",
  unofficial_results: "Unofficial results",
  item_veto: "Items vetoed",
  signed_uncertain: "Signing date uncertain",
  over_veto: "Passed over the veto",
  general_appropriation: "General appropriation act",
  attribution_required: "Figures from civicAPI",
  repealed_but_compiled: "Ends in a repeal, yet still compiled",
  removed_unrecorded: "Not in force under this number",
};

/** A gap with no act after the compilation and no unindexed session in between is not a gap: the text is
 * probably the same, only not confirmed by a later compilation, so it reads as a note rather than a warning. */
export const unconfirmed = (c: Caveat) =>
  c.code === "snapshot_gap" &&
  Array.isArray(c.acts) &&
  c.acts.length === 0 &&
  !(Array.isArray(c.sessions) && c.sessions.length > 0) &&
  !(Array.isArray(c.parser_recall) && c.parser_recall.length > 0);

/** The one line the server gives where every roll call or sponsor falls in the journals' years: a statement of the
 * source, not of a gap, so it is not labelled as an incomplete reading. */
const fromJournals = (c: Caveat) =>
  c.code === "parser_recall" && /^(Roll calls as the chambers' journals|Sponsors from the journals')/.test(c.text);

/** A comparison's number_reused (diff_section): a renumbering between the two years, so the diff may set two
 * different sections side by side. On a section's history the same code is a note on some entries; here it changes
 * what the whole answer means. */
export const comparesTwo = (c: Caveat) =>
  c.code === "number_reused" && typeof c.text === "string" && /may compare two sections/.test(c.text);

/** "warn" for a caveat that changes what an answer means, "note" for the rest. */
export const kind = (c: Caveat) => ((WARN.has(c.code) && !unconfirmed(c)) || comparesTwo(c) ? "warn" : "note");

/** A caveat's plain label. */
export const caveatLabel = (c: Caveat) =>
  unconfirmed(c)
    ? "Unconfirmed"
    : fromJournals(c)
      ? c.text.startsWith("Roll calls")
        ? "As printed"
        : "From the journals"
      : // letters by the Highway Department's special counsel, filed among the opinions (builds from 2026-12-06)
        Array.isArray(c.highway_counsel)
        ? "Not by the Attorney General"
        : // the hedged form, where the title's latest compilation lacks some of its sections, says "probably"
          c.code === "removed_unrecorded" && /\bprobably not in force\b/.test(c.text)
          ? "Probably not in force under this number"
          : // repeals cancelled before their date, which may be enacted again elsewhere (builds from 2026-12-10)
            c.code === "never_took_effect" &&
              /did not take effect under th(?:at|ose) provisions?/.test(c.text) &&
              !/never took effect/.test(c.text)
            ? "Cancelled before its date"
            : (LABEL[c.code] ?? c.code.replace(/_/g, " "));

/** An act's own notes: an act the voters rejected never took effect, so its date is not uncertain (it has none, and
 * the rejection says so). Only for the act's page: a section's history keeps the uncertain note, which there is about
 * other acts' events. */
export const ownActCaveats = <C extends { code: string }>(all: C[] | undefined): C[] | undefined =>
  all?.some((c) => c.code === "referendum_rejected") ? all.filter((c) => c.code !== "effective_uncertain") : all;

/** `scope` says what the notes are about when it is more than the answer beside them ("the whole 2018 General
 * canvass"): it heads the notes, in the rail on a wide screen, rather than sitting apart from them. */
/** `inline`: the notes above the answer at every width, not a rail beside it, for a section that is itself beside
 * the page's rail, where a second rail would leave its table a narrow column. */
export function Caveats({
  caveats: all,
  scope,
  inline = false,
  whole = false,
}: {
  caveats: Caveat[] | undefined;
  scope?: string;
  inline?: boolean;
  /** never fold a long note to two lines (the notes are already behind a disclosure the reader opened) */
  whole?: boolean;
}) {
  // the same note served once per event (an act's moved day, on each of its rows in a history) is shown once
  const caveats = all?.filter((c, i) => all.findIndex((x) => x.code === c.code && x.text === c.text) === i);
  if (!caveats?.length) return null;
  // notes with the same label (two "Linked by name.", one for the terms and one for the seats) read as one block
  const groups: Caveat[][] = [];
  for (const c of caveats) {
    const g = groups.find((x) => caveatLabel(x[0]) === caveatLabel(c) && kind(x[0]) === kind(c));
    if (g) g.push(c);
    else groups.push([c]);
  }
  return (
    <ul
      className={inline ? "caveats inline" : "caveats"}
      aria-label={scope ? `Before relying on this: ${scope}` : "Before relying on this"}
    >
      {/* read in the list's name; shown as its heading */}
      {scope && (
        <li className="caveats-scope" aria-hidden="true">
          {scope}
        </li>
      )}
      {groups.map((g, i) => (
        <CaveatGroup key={i} g={g} whole={whole} />
      ))}
    </ul>
  );
}

// the notes served once per event whose text says only "this act" or "the clause": on a section's history, where many
// acts' notes sit under one label (42-1310.01 has eight "Retroactive in part"), each leads with its act
const ACT_LED = new Set(["retroactive_in_part", "amended_late"]);

/** "Laws 1998, ch. 286, § 4: " before a note that names no act of its own, from the act the caveat carries. */
export function caveatLead(c: Caveat): string {
  const a = c.act as
    | { year?: number; chapter?: string | null; session_slug?: string | null; act_section?: string | null }
    | undefined;
  if (!ACT_LED.has(c.code) || !a?.year || !a.chapter) return "";
  // a special session's act with its session, as the history's rows name it ("Laws 1990, 3rd Special Session, ch. 9")
  const sp = specialSessionOf(a.session_slug);
  return `Laws ${a.year}${sp ? `, ${sp}` : ""}, ch. ${a.chapter}${a.act_section ? `, § ${a.act_section}` : ""}: `;
}

// a note this long folds to its first two lines on a narrow screen; a warning never does
const FOLD_NOTE = 110;

/** One label's caveats. On a wide screen they sit in full in the rail beside the answer; on a narrow one a long
 * note opens on its first two lines, with a button for the rest (still read whole by a screen reader). */
function CaveatGroup({ g, whole }: { g: Caveat[]; whole?: boolean }) {
  const [open, setOpen] = useState(false);
  const k = kind(g[0]);
  const long = g.reduce((n, c) => n + readerText(c.code, c.text).length, 0) > FOLD_NOTE;
  const folds = k === "note" && long && !whole;
  return (
    <li className={`${k}${folds && !open ? " folded" : ""}`}>
      <div className="caveat-body">
        <span className="caveat-label" title={g.map((c) => c.code).join(", ")}>
          {caveatLabel(g[0])}.
        </span>
        {g.map((c, j) => (
          // a label's later notes each start a line of their own, so a long one's "Show the rest" does not run into
          // the next (a bill's floor-vote, sponsor and committee notes are all "Incomplete reading")
          <span key={j} className="caveat-part">
            {j > 0 && " "}
            {c.code === "voter_protected" ? (
              <PropositionLinks text={readerText(c.code, c.text)} />
            ) : (
              <CaveatText
                text={`${caveatLead(c)}${readerText(c.code, c.text)}`}
                fold={k === "note"}
                label={caveatLabel(g[0])}
                // two long notes under one label are told apart by their place in it
                part={g.length > 1 ? `${j + 1} of ${g.length}` : undefined}
              />
            )}
            <CaveatDetail c={c} />
          </span>
        ))}
      </div>
      {folds && (
        <button className="link caveat-more" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "Less" : "More"}
          <span className="sr-only"> of the note “{caveatLabel(g[0])}”</span>
        </button>
      )}
    </li>
  );
}

// a caveat is read in full (DESIGN.md: never hidden behind a toggle); only a very long note (a list of many items, a
// page of every measure re-read) opens on its first part, and only to the eye: the rest stays in the page, read by a
// screen reader and printed, and a warning never folds
const FOLD_AT = 900;
const FOLD_TO = 600;

/** A caveat's text; a very long note shows its first part, with the rest one button away and still in the page. */
/** A note quoting an amending act's words keeps its ~~struck~~ and ++added++ marks (45-615.01: "March 31, ~~2028~~
 * 2033"); they show as struck and added text, each said in words to a screen reader. */
const MARK = /(~~[^~]+?~~|\+\+[^+]+?\+\+)/;
export function markedText(text: string) {
  return text.split(MARK).map((p, i) =>
    p.length > 4 && p.startsWith("~~") && p.endsWith("~~") ? (
      <del key={i}>
        <span className="sr-only">struck: </span>
        {p.slice(2, -2)}
      </del>
    ) : p.length > 4 && p.startsWith("++") && p.endsWith("++") ? (
      <ins key={i}>
        <span className="sr-only">added: </span>
        {p.slice(2, -2)}
      </ins>
    ) : (
      p
    ),
  );
}

function CaveatText({ text, fold, label, part }: { text: string; fold: boolean; label: string; part?: string }) {
  const [open, setOpen] = useState(false);
  const rest = useRef<HTMLSpanElement>(null);
  // the button goes once pressed: focus moves to the text it showed, not to the top of the page
  useEffect(() => {
    if (open) rest.current?.focus();
  }, [open]);
  if (!fold || text.length <= FOLD_AT) return <>{markedText(text)}</>;
  const at = text.lastIndexOf(" ", FOLD_TO);
  let cut = at > 0 ? at : FOLD_TO;
  // the fold does not split a marked span
  for (const m of text.matchAll(new RegExp(MARK, "g"))) if (m.index < cut && cut < m.index + m[0].length) cut = m.index;
  return (
    <>
      {markedText(text.slice(0, cut))}
      <span ref={rest} tabIndex={open ? -1 : undefined} className={open ? undefined : "sr-only caveat-rest"}>
        {markedText(text.slice(cut))}
      </span>
      {!open && (
        <>
          <span className="caveat-ellipsis" aria-hidden="true">
            …
          </span>{" "}
          <button type="button" className="link caveat-rest-more" onClick={() => setOpen(true)}>
            Show the rest
            <span className="sr-only">
              {" "}
              of the note “{label}”{part ? `, part ${part}` : ""}
            </span>
          </button>
        </>
      )}
    </>
  );
}

/** A voter-protection note with each proposition it names ("1998 Prop. 201") linked to its page, and Council's
 * shorthand in words ("t & r to": transferred and renumbered to). */
function PropositionLinks({ text }: { text: string }) {
  // the label already says "Voter-protected."
  const words = text
    .replace(/^Voter-protected:\s*/, "By ")
    .replace(/\(t & r to\)/g, "(transferred and renumbered to)")
    .replace(/\(t & r\)/g, "(transferred and renumbered)");
  return (
    <>
      {words.split(/(\d{4} Prop\. \d+)/).map((part, i) => {
        const m = /^(\d{4}) Prop\. (\d+)$/.exec(part);
        return m ? (
          <Link key={i} to={`/ballot-measures/${m[1]}/${m[2]}`}>
            Proposition {m[2]} ({m[1]})
          </Link>
        ) : (
          part
        );
      })}
    </>
  );
}

/** The acts or sessions a caveat names (e.g. the acts that touched a section after the snapshot shown). */
function CaveatDetail({ c }: { c: Caveat }) {
  const acts = Array.isArray(c.acts) ? (c.acts as any[]) : [];
  const sessions = Array.isArray(c.sessions) ? (c.sessions as string[]) : [];
  if (!acts.length && !sessions.length) return null;
  return (
    <ul className="caveat-list">
      {acts.map((a, i) => (
        <li key={i}>
          <Link to={actHref(a)}>{actLabel(a)}</Link>
          {(a.action || a.effective) && (
            <span className="muted">
              {" "}
              (
              {[a.action?.replace(/_/g, " "), a.effective && `effective ${voteDate(a.effective)}`]
                .filter(Boolean)
                .join(", ")}
              )
            </span>
          )}
        </li>
      ))}
      {sessions.map((s) => (
        <li key={s}>
          <Link to={`/sessions/${encodeURIComponent(s)}`}>{sessionName({ slug: s })}</Link>
        </li>
      ))}
    </ul>
  );
}

// what a tool's coverage field means for a reader; a field not named here is shown by its own name in words
const COVERAGE_LABEL: Record<string, string> = {
  target_compilation_year: "Compilation asked for",
  target_derived_from: "How it was chosen",
  chosen_compilation_year: "Compilation shown",
  snapshot_years_for_section: "Compilations that hold this section",
  acts_indexed: "Session laws indexed",
  sessions_without_acts: "Sessions with no acts indexed",
  capture: "The page this text was read from",
  roster_gaps: "Where the rosters are thin",
  committee_gaps: "Where the committee lists are thin",
  floor_vote_gaps: "Where the floor votes come from",
  sponsor_gaps: "Where the sponsors come from",
  elections: "Elections held",
  election_parts: "Elections read in part",
  years_by_chamber: "Years held, by chamber",
  few_votes: "Years with under 100 votes, by chamber",
  member_votes_years: "Years that list each member's vote",
  minutes_files: "Committee minutes files read",
  record_ends: "Where the record ends",
};
// fields another part of the page already shows in full
const COVERAGE_SHOWN_ELSEWHERE = new Set(["session", "title_completeness"]);

const words = (k: string) => k.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
const list = (xs: unknown[], max = 12, sep = ", ") =>
  xs.length > max ? `${xs.slice(0, max).join(sep)} and ${xs.length - max} more` : xs.join(sep);

/** Runs of years as the tools give them ([[1997, 2005], [2007, 2007]]), in words ("1997-2005, 2007"); null where
 * the value is not such a list. */
export function runsWords(v: unknown): string | null {
  if (!Array.isArray(v) || !v.every((r) => Array.isArray(r) && r.length === 2 && r.every(Number.isInteger)))
    return null;
  return v.length ? (v as [number, number][]).map(([a, b]) => (a === b ? `${a}` : `${a}–${b}`)).join(", ") : "none";
}

/** Each chamber's runs of years ({house: [[1997, 2005]], senate: [...]}) in words: "House 1997–2005; Senate …". */
export function chamberRunsWords(v: unknown): string | null {
  if (!v || typeof v !== "object" || Array.isArray(v)) return null;
  const parts = Object.entries(v as Record<string, unknown>).map(([c, r]) => [c, runsWords(r)] as const);
  if (!parts.length || parts.some(([, w]) => w == null)) return null;
  return parts.map(([c, w]) => `${c.charAt(0).toUpperCase() + c.slice(1)} ${w}`).join("; ");
}

/** One coverage value in a reader's words. */
function coverageValue(k: string, v: unknown): React.ReactNode {
  if (v == null || v === "") return <span className="muted">none</span>;
  if (k.endsWith("_gaps") && typeof v === "string") return readerText("parser_recall", v);
  if (k === "sessions_without_acts" && Array.isArray(v))
    // a session's name has commas of its own ("44th Legislature, 3rd Special Session"), so the list takes semicolons
    return list(
      v.map((slug) => sessionName({ slug: String(slug) })),
      12,
      "; ",
    );
  if (k === "acts_indexed" && typeof v === "object") {
    const a = v as { sessions?: number; year_from?: number; year_to?: number };
    return `${a.sessions ?? "?"} sessions, ${a.year_from ?? "?"} to ${a.year_to ?? "?"}`;
  }
  if (k === "elections" && typeof v === "object") {
    const years = Object.keys(v as object);
    return `${years.length} election years, ${years[0]} to ${years[years.length - 1]}`;
  }
  if (k === "election_parts" && typeof v === "object") {
    // each election's races read; only those read in part are named
    // and an election counted but not canvassed is named with its count's date
    const parts = Object.entries(
      v as Record<string, { complete?: boolean | null; races?: number; status?: string; as_of?: string }>,
    );
    const partial = [
      ...parts
        .filter(([, p]) => p?.status === "unofficial")
        .map(([e, p]) => `${e} (${unofficialWords(p.as_of).replace(/^U/, "u")}, not canvassed)`),
      ...parts
        .filter(([, p]) => p?.complete === false && p?.status !== "unofficial")
        .map(([e, p]) => `${e} (${p.races ?? "?"} races)`),
    ];
    return partial.length ? list(partial, 12, "; ") : "none: every election here is read whole";
  }
  if (k === "capture" && typeof v === "object") {
    const c = v as { source?: string; wayback_timestamp?: string; fetched_at?: string; source_url?: string };
    const when =
      c.source === "wayback"
        ? `captured ${waybackDate(c.wayback_timestamp)} by the Wayback Machine`
        : `fetched ${c.fetched_at?.slice(0, 10) ?? ""}`;
    return c.source_url ? <WebLink href={c.source_url.replace("id_/", "/")}>{when}</WebLink> : when;
  }
  if (typeof v === "string") return readerText("parser_recall", v);
  // a count takes the page's thousands separators; a year (record_ends) stays as written
  if (typeof v === "number") return k === "minutes_files" ? v.toLocaleString("en-US") : String(v);
  if (typeof v === "boolean") return String(v);
  const runs = runsWords(v) ?? chamberRunsWords(v);
  if (runs) return runs;
  if (Array.isArray(v) && !v.length) return <span className="muted">none</span>;
  if (Array.isArray(v)) return v.every((x) => typeof x !== "object") ? list(v) : `${v.length} items`;
  // an object: its fields one level down, in words
  return (
    <span>
      {Object.entries(v as object)
        .filter(([, x]) => x != null && typeof x !== "object")
        .map(([kk, x]) => `${words(kk).toLowerCase()} ${String(x)}`)
        .join("; ") || "details in the data"}
    </span>
  );
}

export function Coverage({ coverage }: { coverage: Record<string, unknown> | undefined }) {
  const entries = Object.entries(coverage ?? {}).filter(([k]) => !COVERAGE_SHOWN_ELSEWHERE.has(k));
  if (!entries.length) return null;
  return (
    <details className="coverage">
      <summary>Where this answer comes from</summary>
      <dl>
        {entries.map(([k, v]) => (
          <div key={k}>
            <dt>{COVERAGE_LABEL[k] ?? words(k)}</dt>
            <dd>{coverageValue(k, v)}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}

/** Caveats above, the result in the middle, coverage below. */
export function EnvelopeView<R>({ env, children }: { env: Envelope<R>; children: React.ReactNode }) {
  return (
    <>
      <Caveats caveats={env.caveats} />
      {children}
      <Coverage coverage={env.coverage} />
    </>
  );
}

/** The notes that a list was cut at the tool's limit, from any of several answers a page reads beside its main one,
 * so a cut is said wherever it happens. */
export const truncatedOf = (...envs: ({ caveats?: Caveat[] } | null | undefined)[]) =>
  envs.flatMap((e) => (e?.caveats ?? []).filter((c) => c.code === "truncated"));
