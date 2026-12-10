import { SectionOpinions } from "./Opinions.tsx";
import { useMemo, useState } from "react";
import { WebLink } from "../components/WebLink.tsx";
import { Failed } from "../components/Failed.tsx";
// One ARS section: its text as of a year or date, every snapshot and indexed change, and what cites it.
import { Link, useParams, useSearchParams } from "react-router";
import { useTitleNames, useTool } from "../api.ts";
import { AmendmentsNaming } from "../components/Amendments.tsx";
import { ProposedBy } from "../components/BillVersions.tsx";
import { Caveats, Coverage } from "../components/Envelope.tsx";
import { Entry, type Vital } from "../components/Entry.tsx";
import { Info } from "../components/Info.tsx";
import {
  Citation,
  ClauseNote,
  SectionBody,
  SectionLink,
  actHref,
  actLabel,
  waybackDate,
  withoutReviewRow,
} from "../components/Text.tsx";
import { councilMark, effectiveKindWords, num, rangeBasisWords } from "../format.ts";
import { voteDate } from "../components/Votes.tsx";
import { VotersSaid, type Referral } from "../components/Measures.tsx";
import { Skeleton } from "../components/Skeleton.tsx";
import { VoterProtection } from "../components/VoterProtected.tsx";

type Snapshot = {
  compilation_year: number;
  version: number;
  heading: string;
  chars: number;
  source: string;
  wayback_timestamp: string | null;
  creation_date: string | null;
};
export type Event = {
  /** the voters' verdict on an act referred to them (get_section_history, 82887cc) */
  referred_as?: Referral | null;
  act_id: number;
  year: number;
  session_slug: string;
  act_kind: string;
  chapter: string | null;
  bill: string | null;
  act_section: string | null;
  action: string;
  new_number: string | null;
  confidence: string;
  effective: string | null;
  effective_kind: string | null;
  /** the two-thirds revenue vote (art. IX, sec. 22) where an "emergency" act's clause is that, not an emergency clause */
  enactment_requirement?: string | null;
  /** a retroactive act's date it reaches back to; effective is then the act's own date */
  applies_from?: string | null;
  uncertain: number;
  clause: string | null;
  subject: string | null;
  /** set when the act repealed the whole title, chapter or article holding the section, e.g. "Title 2" */
  scope?: string;
  basis?: string | null;
  /** a repeal that named one version of the section ("as amended by ..."): that version ended, the section went on
   * (builds from 2026-12-06), with a note in words */
  version_only?: { version: string; section_continued: string } | null;
  note?: string | null;
  /** a later act that amended this act's section and made the same change again with its own date, and that date
   * (builds from 2026-12-06x: Laws 1997, ch. 220, § 59 restated by Laws 1997, 2nd S.S., ch. 4, § 44) */
  amended_by?: ActPoint | null;
  effective_as_amended?: { date: string | null; kind: string | null } | null;
  /** a delayed repeal a later act moved: the date as enacted; effective is then the date as amended (31-291) */
  effective_as_enacted?: string | null;
  /** an amended repeal whose new date is not read: the date it had before (41-608.04's Jan 1, 2027) */
  effective_last_read?: string | null;
  /** a change undone before its date: repealed, or struck by a later amendment (20-1381) */
  never_took_effect?: { by: string; effective: string | null; struck?: boolean } | null;
  /** on the later act's own row: the earlier act's change it makes again */
  restates?: ActPoint | null;
  /** an amendment "as added by" another act whose add takes effect later: it takes effect with that add (15-1071) */
  takes_effect_with?: TakesEffectWith | null;
  /** a conditional change's date and what gives it, in words ("the act's own effective-date clause, whose condition
   * was met"; "Legislative Council's Table of Sections Affected: G") */
  effective_source?: string | null;
  /** what met the condition, in words ("the voters approved Proposition 125 (2018 General)") */
  condition_met?: string | null;
  /** a sentence: "This change never took effect: House Bill 2521 became law as Laws 2021, ch. 86." */
  condition_failed?: string | null;
};

export type TakesEffectWith = {
  act: string;
  act_section: string | null;
  action: string;
  effective: string | null;
};

/** "takes effect with Laws 1997, ch. 4, § 8's add, effective Jul 21, 1997": an amendment of a section another act adds
 * comes into force no earlier than the add, whatever date its own act states. */
export function takesEffectWithWords(t: TakesEffectWith): string {
  const what = t.action === "add" ? "add" : (ACTION[t.action] ?? t.action).toLowerCase();
  const point = `${t.act}${t.act_section ? `, § ${t.act_section}` : ""}`;
  return `takes effect with ${point}'s ${what}${t.effective ? `, effective ${voteDate(t.effective)}` : ""}`;
}

/** What gives a conditional change its date, as a reader's sentence: Council's table code in words, else the tool's
 * own words. */
export function effectiveSourceWords(src: string): string {
  // "Legislative Council's table marks it effective on the general date."
  const council = councilMark(src);
  if (council) return council;
  return `Date from ${src.replace(/\.$/, "")}.`;
}

type ActPoint = {
  session_slug: string;
  year: number;
  chapter: string | null;
  act_section: string | null;
  act_id: number;
};

const ACTION: Record<string, string> = {
  amend: "Amended",
  add: "Added",
  repeal: "Repealed",
  expire: "Expired",
  renumber: "Renumbered",
  renumber_in: "Renumbered to this number",
  renumber_out: "Renumbered away",
  mention: "Mentioned",
  add_article: "Added (with its article)",
  add_chapter: "Added (with its chapter)",
};

/** Characters to ask for when the reader wants a long section whole: more than any statute holds. */
const WHOLE_TEXT = 2_000_000;

type SectionEvent = {
  year: number;
  chapter?: string | null;
  action?: string | null;
  version_only?: unknown;
  effective?: string | null;
  new_number?: string | null;
  /** a change undone before its date (a cancelled scheduled repeal): it ended nothing */
  never_took_effect?: unknown;
  /** "conditional" for a change on a condition; condition_met where the index knows the day it was met */
  effective_kind?: string | null;
  condition_met?: string | null;
};
/** An act by its year and chapter; a ballot measure by its number ("Proposition 203 (Laws 2001)"), not "ch. PROP-203". */
const lawOf = (e: SectionEvent) => {
  const prop = /^PROP-(\d+)$/.exec(e.chapter ?? "");
  return prop ? `Proposition ${prop[1]} (Laws ${e.year})` : `Laws ${e.year}${e.chapter ? `, ch. ${e.chapter}` : ""}`;
};
/** The acts that amended a section, each once, oldest first. Events come in the tool's order, oldest first within a
 * year too (currentEvents' sort keeps it), so the events after the add are the amendments since it, even in its year. */
const amendingActs = (events: SectionEvent[]) => {
  const seen = new Map<string, SectionEvent>();
  for (const e of events) if (e.action === "amend") seen.set(lawOf(e), e);
  return [...seen.values()].toSorted((a, b) => a.year - b.year);
};

/** The events of the section held now: where a whole repeal is followed by an act of a later year adding the number
 * again (15-1061: added 1960, repealed with Title 15 in 1981, added again by Laws 1997, ch. 4), or the same act repeals
 * and adds it on one day (15-802: Laws 1993, ch. 83, §§ 2 and 4), what came before concerns an earlier section. A
 * repeal the adding act sets for a later day (15-817: added 2006, repealed from 2011) stays. */
export function currentEvents<E extends SectionEvent>(events: E[]): E[] {
  const sorted = events.toSorted((a, b) => a.year - b.year);
  // a repeal or renumbering away of the whole section (10-1003: Laws 1994, ch. 223 renumbers the old section away in
  // § 15 and adds a new 10-1003 in § 4, which the compilations hold through 2026)
  const whole = (e: E) =>
    (e.action === "repeal" || e.action === "renumber" || e.action === "renumber_out") &&
    !e.version_only &&
    !e.never_took_effect;
  const ends = (r: E, add: E) =>
    whole(r) &&
    (r.year < add.year ||
      (r.year === add.year && r.chapter === add.chapter && !!r.effective && r.effective === add.effective));
  const add = sorted.findLast((e) => e.action === "add" && sorted.some((r) => ends(r, e)));
  if (!add) return sorted;
  return sorted.filter((e) => e.year > add.year || (e.year === add.year && !ends(e, add)));
}

/** A section's history in a sentence: the act that added it, how many amended it since and the last, the act that
 * names it for repeal, and the compilations its text is held in. "Added by Laws 1995, ch. 250 and amended by 4 acts
 * since, the last Laws 2023, ch. 130; its text is held in 8 compilations, 1999 to 2026." Where the history ends in a
 * repeal that later compilations bear out as wrong or incomplete (the repealed_but_compiled caveat), the repeal is
 * not left to read as the section's end. */
export function sectionFinding(all: SectionEvent[], years: number[], compiledAfterRepeal = false): string | null {
  const events = currentEvents(all);
  const added = events.find((e) => e.action === "add");
  // amendments before the add (3-101: amended 1962-1986, added again by Laws 1989, ch. 162 with no repeal held) are
  // of the number's earlier text, not "since"
  const at = added ? events.indexOf(added) : -1;
  const amended = amendingActs(events.slice(at + 1));
  const before = added ? amendingActs(events.slice(0, at)) : [];
  // how the section ends: the last whole repeal or renumbering away that took effect (one that names a version only did
  // not end it)
  const end = events
    .filter(
      (e) =>
        (e.action === "repeal" || e.action === "renumber" || e.action === "renumber_out") &&
        !e.version_only &&
        // a repeal cancelled before its date (49-373's 1989 repeal from 2000) did not end it
        !e.never_took_effect,
    )
    .at(-1);
  const repeal = end?.action === "repeal" ? end : undefined;
  const ends = !end
    ? ""
    : repeal
      ? // a repeal on a condition nothing settles (49-1032: Laws 2004, ch. 273) may never have taken effect
        repeal.effective_kind === "conditional" && !repeal.condition_met
        ? "names it for repeal on a condition not known to be met"
        : "names it for repeal"
      : `renumbers it${end.new_number ? ` as ${end.new_number}` : ""}`;
  const parts: string[] = [];
  if (added)
    parts.push(
      `added by ${lawOf(added)}${
        !before.length
          ? ""
          : before.length === 1
            ? ` (${lawOf(before[0])} amended the number's earlier text)`
            : ` (${num(before.length)} acts amended the number's earlier text, the last ${lawOf(before.at(-1)!)})`
      }`,
    );
  if (amended.length)
    parts.push(
      amended.length === 1
        ? `amended by ${lawOf(amended[0])}`
        : `amended by ${num(amended.length)} acts${added ? " since" : ""}, the last ${lawOf(amended.at(-1)!)}`,
    );
  let s = parts.join(" and ");
  // the act that amended it last and also repeals or renumbers it (a repeal and re-add, a delayed repeal) is named once
  if (end && amended.length > 1 && lawOf(end) === lawOf(amended.at(-1)!)) s += `, which also ${ends}`;
  // the act that added it repeals or renumbers it too (a program with a sunset): "Added by Laws 1988, ch. 305, which …"
  else if (end && added && !amended.length && lawOf(end) === lawOf(added)) s += `, which also ${ends}`;
  else if (end) s += `${s ? "; " : ""}${lawOf(end)} ${ends}`;
  // no span of years here: the caveat beside it counts from the repeal's effective year, which a delayed repeal sets
  // later than the act's, so a span counted from the act would read as a second, different answer
  if (repeal && compiledAfterRepeal) s += ", yet later compilations still hold it";
  const held = years.length
    ? years.length === 1
      ? `its text is held in the ${years[0]} compilation`
      : `its text is held in ${num(years.length)} compilations, ${years[0]} to ${years.at(-1)}`
    : "";
  const out = [s, held].filter(Boolean).join("; ");
  return out ? `${out.charAt(0).toUpperCase()}${out.slice(1)}.` : null;
}

/** A vital's note under an act's year: "ch. 130", or "Proposition 203" for a ballot measure. */
const chapterNote = (e?: SectionEvent) => {
  const prop = /^PROP-(\d+)$/.exec(e?.chapter ?? "");
  return prop ? `Proposition ${prop[1]}` : e?.chapter ? `ch. ${e.chapter}` : undefined;
};

/** A section's vitals: the text shown, the compilations held, the act that added it, the amendments and the last. */
function sectionVitals(all: SectionEvent[], years: number[], shown?: number | null): Vital[] {
  const events = currentEvents(all);
  const added = events.find((e) => e.action === "add");
  // as the finding counts them: amendments since the add, not those of the number's earlier text
  const amended = amendingActs(added ? events.slice(events.indexOf(added) + 1) : events);
  const last = amended.at(-1);
  return [
    { label: "Text shown", value: shown ?? null, note: shown ? "compilation" : undefined },
    { label: "Compilations held", value: years.length ? num(years.length) : null },
    { label: "First held", value: years[0] ?? null },
    { label: "Added", value: added ? added.year : null, note: chapterNote(added) },
    { label: "Amended", value: amended.length ? num(amended.length) : null, note: amended.length ? "acts" : undefined },
    { label: "Last amended", value: last ? last.year : null, note: chapterNote(last) },
  ];
}

export function Section() {
  const { section = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const asOf = params.get("as_of") ?? "";
  const version = params.get("version") ?? "";
  const titleName = useTitleNames();
  // a text past the tool's 60,000 characters is cut (§ 16-1102 runs to 175,136); the reader can ask for the whole
  // of it, which the tool gives when asked for more; the cut text stays on screen while the whole comes. The choice
  // is in the address (?text=whole), so a shared link shows what its sender saw
  const whole = params.get("text") === "whole";
  const showWhole = () => {
    const next = new URLSearchParams(params);
    next.set("text", "whole");
    setParams(next, { replace: true });
  };
  const text = useTool(
    "get_section",
    {
      section,
      as_of: asOf || undefined,
      version: version || undefined,
      max_chars: whole ? WHOLE_TEXT : undefined,
    },
    { keep: whole },
  );
  const history = useTool("get_section_history", { section });

  const setAsOf = (v: string, ver = "") => {
    const next = new URLSearchParams();
    if (v) next.set("as_of", v);
    if (ver) next.set("version", ver);
    setParams(next);
  };

  if (text.isPending) return <Skeleton label={`Reading § ${section}…`} shape="text" heading />;
  if (text.error) return <Failed what={`§ ${section}`} error={text.error} retry={() => text.refetch()} />;
  const r = text.data.result;
  // "Body cut at 60000 characters": the size of the cut, where the tool made one
  const cutAt =
    Number(
      /^Body cut at (\d+) characters/.exec(text.data.caveats.find((c) => c.code === "truncated")?.text ?? "")?.[1],
    ) || null;
  const cov = text.data.coverage as Record<string, any>;
  const v = r?.versions?.[0];
  const snapshots: Snapshot[] = history.data?.result?.snapshots ?? [];
  const years = [...new Set(snapshots.map((s) => s.compilation_year))];

  return (
    <div className="section-page">
      <Entry
        run={
          <p className="crumbs">
            <Link to="/search">Search</Link> › A.R.S.{" "}
            {v ? (
              <>
                <Link to={`/titles/${v.title}?year=${v.compilation_year}${v.chapter ? `#chapter-${v.chapter}` : ""}`}>
                  Title {v.title}
                  {titleName(v.title, v.compilation_year) && <>, {titleName(v.title, v.compilation_year)}</>}
                  {v.chapter && <>, chapter {v.chapter}</>}
                </Link>
                {v.article && <>, article {v.article}</>}
              </>
            ) : null}
          </p>
        }
        title={<>§ {r?.section ?? section}</>}
        // the year of the text shown: the reader can tell two years' texts apart in tabs
        titleKey={v?.compilation_year}
        subject={v?.heading}
        finding={sectionFinding(
          history.data?.result?.events ?? [],
          years,
          !!history.data?.caveats?.some((c: { code: string }) => c.code === "repealed_but_compiled"),
        )}
        vitals={sectionVitals(history.data?.result?.events ?? [], years, cov.chosen_compilation_year)}
        // the cut is said under the text it cut, with the way to the rest
        caveats={oneNoTextNote(text.data.caveats, history.data?.caveats).text.filter((c) => c.code !== "truncated")}
      />

      <div className="asof card">
        <label>
          Text as of{" "}
          <select
            value={years.includes(Number(asOf)) ? asOf : ""}
            onChange={(e) => setAsOf(e.target.value)}
            aria-label="Compilation year"
          >
            <option value="">{asOf && !years.includes(Number(asOf)) ? asOf : "newest"}</option>
            {years.toReversed().map((y) => (
              <option key={y} value={y}>
                {y} compilation
              </option>
            ))}
          </select>
        </label>
        <label>
          or on date{" "}
          <input
            type="date"
            value={/^\d{4}-\d{2}-\d{2}$/.test(asOf) ? asOf : ""}
            onChange={(e) => setAsOf(e.target.value)}
          />
        </label>
        {cov.chosen_compilation_year != null && (
          <span className="muted small">
            Showing the <strong>{cov.chosen_compilation_year}</strong> compilation
            {asOf && cov.target_compilation_year !== cov.chosen_compilation_year && (
              <>
                {" "}
                (asked for {cov.target_compilation_year}: {cov.target_derived_from})
              </>
            )}
            .
          </span>
        )}
        {years.length > 1 && (
          <Link
            className="small"
            to={`/ars/${encodeURIComponent(section)}/diff?a=${years[0]}&b=${years[years.length - 1]}`}
          >
            Compare years…
          </Link>
        )}
      </div>

      {!r &&
        (version ? (
          // a version the compilation does not hold (an old link): the compilation's own text is one choice away
          <section className="card muted">
            That version of § {section} is not held.{" "}
            <Link to={`/ars/${encodeURIComponent(section)}${asOf ? `?as_of=${encodeURIComponent(asOf)}` : ""}`}>
              Show the text the compilation holds
            </Link>
            .
          </section>
        ) : (
          <section className="card muted">
            No text of § {section} is held{asOf && <> at or before {asOf}</>}.
          </section>
        ))}

      {r?.versions?.length > 1 && (
        <div className="tabs" role="group" aria-label="Show one version">
          {r.versions.map((x: any) => (
            <button
              key={x.version}
              type="button"
              aria-pressed={String(x.version) === version}
              className={String(x.version) === version ? "on" : ""}
              onClick={() => setAsOf(String(x.compilation_year), String(x.version))}
            >
              Version {x.version}
            </button>
          ))}
          <span className="muted small">
            This year holds {r.versions.length} versions (for example, one taking effect later).
          </span>
        </div>
      )}
      {r?.versions?.map((x: any) => (
        <section className="card" key={x.id}>
          {r.versions.length > 1 && (
            <h2>
              Version {x.version}: {x.heading}
            </h2>
          )}
          <SectionBody body={x.body} />
          {cutAt != null && (x.body?.length ?? 0) >= cutAt && (
            <p className="unofficial-note small">
              Only the first {num(cutAt)} characters of this text are shown.{" "}
              <button type="button" className="link" onClick={showWhole}>
                Show the whole text
              </button>
            </p>
          )}
          <div className="source-line small muted">
            From the {x.compilation_year} compilation,{" "}
            {x.source === "wayback" ? (
              <>captured {waybackDate(x.wayback_timestamp)} by the Wayback Machine</>
            ) : (
              <>fetched {voteDate(x.fetched_at?.slice(0, 10) ?? null)} from azleg.gov</>
            )}
            {x.source_url && (
              <>
                {" "}
                (<WebLink href={x.source_url.replace("id_/", "/")}>the page it was read from</WebLink>)
              </>
            )}
            .
          </div>
          {x.capture?.citation && <Citation text={x.capture.citation} />}
        </section>
      ))}

      {v?.title != null && <Neighbors title={v.title} year={v.compilation_year} section={r.section} asOf={asOf} />}
      <History env={history} section={section} said={text.data.caveats} />
      <ProposedBy section={section} />
      <AmendmentsNaming section={section} />
      <Citations section={section} />
      <SectionOpinions section={section} />
      <Coverage coverage={cov} />
    </div>
  );
}

/** "13-4517.01" against "13-4517": numbers as numbers, as the A.R.S. orders them (store._num_key). */
export function compareSections(a: string, b: string) {
  const pa = a.split(/[-.]/);
  const pb = b.split(/[-.]/);
  for (let k = 0; k < Math.max(pa.length, pb.length); k++) {
    if (pa[k] === undefined) return -1;
    if (pb[k] === undefined) return 1;
    const na = /^\d+$/.test(pa[k]);
    const nb = /^\d+$/.test(pb[k]);
    const d = na && nb ? Number(pa[k]) - Number(pb[k]) : na !== nb ? (na ? -1 : 1) : pa[k].localeCompare(pb[k]);
    if (d) return d;
  }
  return 0;
}

/** The sections before and after this one in its title, as the compilation shown orders them. */
function Neighbors({ title, year, section, asOf }: { title: number; year: number; section: string; asOf: string }) {
  // the year shown and the title's fullest compilation together, so a year still being collected (2026 holds a
  // tenth of title 13) does not skip from one section it holds to the next
  const shown = useTool("get_title", { title, year });
  const fullest = useTool("get_title", { title });
  const order = useMemo(() => {
    const by = new Map<string, { section: string; heading: string | null }>();
    for (const env of [fullest.data, shown.data])
      for (const ch of env?.result?.chapters ?? [])
        for (const x of [...ch.sections, ...ch.articles.flatMap((a: any) => a.sections)]) by.set(x.section, x);
    return [...by.values()].toSorted((a, b) => compareSections(a.section, b.section));
  }, [shown.data, fullest.data]);
  const i = order.findIndex((x) => x.section === section);
  if (shown.isPending || fullest.isPending || i < 0) return null; // both lists, or the links would change under you
  const href = (s: string) => `/ars/${encodeURIComponent(s)}${asOf ? `?as_of=${encodeURIComponent(asOf)}` : ""}`;
  const prev = order[i - 1];
  const next = order[i + 1];
  return (
    <nav className="pager" aria-label={`Sections of title ${title}`}>
      {prev ? (
        <Link className="pager-prev" to={href(prev.section)} rel="prev">
          <span className="pager-dir">Previous</span>
          <span className="pager-sec">§ {prev.section}</span>
          {prev.heading && (
            <span className="pager-heading" title={prev.heading}>
              {prev.heading}
            </span>
          )}
        </Link>
      ) : (
        <span />
      )}
      {next && (
        <Link className="pager-next" to={href(next.section)} rel="next">
          <span className="pager-dir">Next</span>
          <span className="pager-sec">§ {next.section}</span>
          {next.heading && (
            <span className="pager-heading" title={next.heading}>
              {next.heading}
            </span>
          )}
        </Link>
      )}
    </nav>
  );
}

type Note = { code: string; text: string };

/** A section no compilation holds is told so twice, by its text and by its history; the page says it once, beside the
 *  text, in the history's fuller words ("compilations are captured from 1999 on") once those have come. */
export function oneNoTextNote(text: Note[] = [], history: Note[] = []): { text: Note[]; history: Note[] } {
  const fuller = history.find((c) => c.code === "no_snapshot");
  if (!fuller || !text.some((c) => c.code === "no_snapshot")) return { text, history };
  return {
    text: text.map((c) => (c.code === "no_snapshot" ? fuller : c)),
    history: history.filter((c) => c !== fuller),
  };
}

/** The history's rows, newest first throughout. The tool gives events oldest first, within a year and within a day
 * too, in an order that means something (a day's repeal before the re-enactment the history ends on), so that order
 * is turned over, never sorted again; a year's compilation sits above the sessions it follows. */
export function timelineRows<E extends { year: number }, S extends { compilation_year: number }>(
  events: E[],
  snaps: S[],
) {
  return [
    ...events.map((e, i) => ({ year: e.year, order: 0, i, e })),
    ...snaps.map((s) => ({ year: s.compilation_year, order: 1, i: 0, s })),
  ].toSorted((a, b) => b.year - a.year || b.order - a.order || b.i - a.i);
}

function History({
  env,
  section,
  said,
}: {
  env: ReturnType<typeof useTool<any>>;
  section: string;
  /** the notes already shown beside the section's text */
  said?: Note[];
}) {
  if (env.isPending) return <Skeleton label="Reading the history…" shape="table" rows={4} />;
  if (env.error) return <Failed what="the history" error={env.error} retry={() => env.refetch()} />;
  const h = env.data!.result;
  const snaps: Snapshot[] = h.snapshots ?? [];
  const events: Event[] = (h.events ?? []).filter((e: Event) => e.action !== "mention");
  const rows = timelineRows(events, snaps);
  let prevSnap: number | null = null;
  const prevOf = new Map<number, number | null>();
  for (const s of snaps.toSorted((a, b) => a.compilation_year - b.compilation_year)) {
    prevOf.set(s.compilation_year, prevSnap);
    prevSnap = s.compilation_year;
  }

  return (
    <section className="card">
      <h2>History</h2>
      {h.predecessor && (
        <p>
          Before renumbering this was{" "}
          <SectionLink section={h.predecessor.section}>§ {h.predecessor.section}</SectionLink>
          {h.predecessor.renumbered_by && <> ({h.predecessor.renumbered_by})</>}.
        </p>
      )}
      <Caveats caveats={oneNoTextNote(said, env.data!.caveats).history} />
      <VoterProtection rows={h.voter_protected} />
      <ol className="timeline">
        {rows.map((row, i) =>
          "s" in row && row.s ? (
            <li key={`s${i}`} className="snap">
              <span className="when">{row.year}</span>
              <span>
                <Link
                  to={`/ars/${encodeURIComponent(section)}?as_of=${row.year}${row.s.version > 1 ? `&version=${row.s.version}` : ""}`}
                >
                  Compiled text{row.s.version > 1 ? `, version ${row.s.version}` : ""}
                </Link>
                <span className="muted small">
                  {" "}
                  ({row.s.source}
                  {row.s.wayback_timestamp ? `, captured ${waybackDate(row.s.wayback_timestamp)}` : ""})
                </span>
                {prevOf.get(row.year) != null && (
                  <>
                    {"; "}
                    <Link
                      className="small"
                      to={`/ars/${encodeURIComponent(section)}/diff?a=${prevOf.get(row.year)}&b=${row.year}`}
                    >
                      changes since {prevOf.get(row.year)}
                    </Link>
                  </>
                )}
              </span>
            </li>
          ) : "e" in row && row.e ? (
            <EventRow key={`e${i}`} e={row.e} />
          ) : null,
        )}
      </ol>
      <EarlierSections section={section} eras={h.reused_number_eras ?? []} />
    </section>
  );
}

type Era = { until: number; events: Event[]; note?: string | null; reuse_shown_by?: string | null };

/** How the index tells an earlier section's entries from the section held now. */
const SHOWN_BY: Record<string, string> = {
  "printed headings": "Told apart by the headings the acts print.",
  "printed and snapshot headings": "Told apart by the headings the acts print and the compiled text's heading.",
  "event order only": "Told apart only by the order of the acts: no heading shows it.",
};

/** The sections that held this number before the one held now (a title repealed and enacted anew, a section repealed
 * or renumbered and the number given again), each with its own acts, oldest first. */
function EarlierSections({ section, eras }: { section: string; eras: Era[] }) {
  if (!eras.length) return null;
  return (
    <div className="earlier-sections">
      <h3>
        {eras.length === 1 ? "The earlier section" : `The ${num(eras.length)} earlier sections`} numbered § {section}
      </h3>
      {eras
        .toSorted((a, b) => a.until - b.until)
        .map((era) => (
          <div key={era.until}>
            {era.note && <p>{era.note.charAt(0).toUpperCase() + era.note.slice(1)}</p>}
            {era.reuse_shown_by && SHOWN_BY[era.reuse_shown_by] && (
              <p className="small muted">{SHOWN_BY[era.reuse_shown_by]}</p>
            )}
            <ol className="timeline">
              {era.events
                .filter((e) => e.action !== "mention")
                .toSorted((a, b) => b.year - a.year)
                .map((e, i) => (
                  <EventRow key={i} e={e} />
                ))}
            </ol>
          </div>
        ))}
    </div>
  );
}

/** One act's change in a section's history: what it did, the act, its date and how sure the date is. */
export function EventRow({ e }: { e: Event }) {
  return (
    <li className={`event ${e.version_only ? "repeal-version" : e.action}`}>
      <span className="when">{e.year}</span>
      <span>
        <strong>{e.version_only ? "Repealed one version" : (ACTION[e.action] ?? e.action)}</strong>
        {/* a repeal of the whole title, chapter or article holding the section */}
        {e.scope && <> with {e.scope}</>}
        {e.scope && e.basis && <Info label="How this repeal reaches the section" text={withoutReviewRow(e.basis)} />}
        {/* a repeal of a range of sections this one's number falls inside */}
        {!e.scope && rangeBasisWords(e.basis) && (
          <Info label="How this repeal reaches the section" text={rangeBasisWords(e.basis)!.replace(/^n/, "N") + "."} />
        )}
        {e.new_number && (
          <>
            {" "}
            {e.action === "renumber_in" ? "from" : "as"}{" "}
            <SectionLink section={e.new_number}>§ {e.new_number}</SectionLink>
          </>
        )}
        {" by "}
        <Link to={actHref(e)}>{actLabel(e)}</Link>
        {e.subject && <span className="muted"> ({e.subject.toLowerCase()})</span>}
        <div className="small">
          {e.effective_kind === "proclamation" ? (
            <>
              effective on the governor's proclamation
              {e.effective && `, not before ${voteDate(e.effective)}`}
            </>
          ) : e.referred_as?.passed === false ||
            e.effective_kind === "rejected" ||
            e.condition_failed ||
            e.never_took_effect ? (
            // a repeal undone before its date did not take effect under this provision, but may be enacted again
            // elsewhere, which the history does not follow (the caveat says so; builds from 2026-12-10)
            <span className="voters-rejected">
              {e.never_took_effect && (e.action === "repeal" || e.action === "expire")
                ? "cancelled before its date"
                : "never took effect"}
            </span>
          ) : e.effective_kind === "conditional" && e.effective && e.effective_source ? (
            <>effective {voteDate(e.effective)}, on a condition</>
          ) : e.effective_kind === "conditional" ? (
            <>
              effective on a condition
              {e.effective && `, not before ${voteDate(e.effective)}`}
            </>
          ) : e.effective ? (
            <>effective {voteDate(e.effective)}</>
          ) : (!e.effective_kind || e.effective_last_read) && e.uncertain ? (
            <span className="muted">
              effective date not known
              {e.effective_last_read && `; last read as ${voteDate(e.effective_last_read)}`}
            </span>
          ) : (
            <span className="muted">no effective date</span>
          )}
          {e.applies_from && !e.never_took_effect ? (
            <span className="muted"> (retroactive to {voteDate(e.applies_from)})</span>
          ) : (
            e.effective_kind !== "proclamation" &&
            e.effective_kind !== "conditional" &&
            // a moved date is the amending act's, not the date this act states
            !(e.effective_as_enacted && e.effective) &&
            !e.effective_last_read &&
            !e.never_took_effect &&
            effectiveKindWords(e.effective_kind, e.enactment_requirement) && (
              <span className="muted"> ({effectiveKindWords(e.effective_kind, e.enactment_requirement)})</span>
            )
          )}
          {e.takes_effect_with && <>; {takesEffectWithWords(e.takes_effect_with)}</>}
          {e.uncertain &&
          e.effective_kind !== "proclamation" &&
          e.referred_as?.passed !== false &&
          !e.condition_failed &&
          !e.never_took_effect ? (
            <span className="flag">uncertain</span>
          ) : null}
          {e.confidence !== "high" && <span className="flag">reading in doubt: check the act</span>}
          {e.referred_as && (
            <>
              {"; "}
              <VotersSaid r={e.referred_as} short />
            </>
          )}
          {/* moved only where the new date is read; an unread one keeps "with a date not read" (41-608.04) */}
          {e.amended_by && e.effective_as_enacted && e.effective && !e.never_took_effect ? (
            <MovedFrom by={e.amended_by} from={e.effective_as_enacted} />
          ) : (
            e.amended_by && e.effective_as_amended && <AsAmended by={e.amended_by} eff={e.effective_as_amended} />
          )}
        </div>
        {e.condition_failed ? (
          <div className="small muted">{e.condition_failed}</div>
        ) : e.never_took_effect ? (
          <div className="small muted">{undoneWords(e)}</div>
        ) : (
          (e.effective_source || e.condition_met) && (
            <div className="small muted">
              {/* a source that is the met condition itself ("House Bill 2035 became law as …") is said once */}
              {e.effective && e.effective_source && e.effective_source !== e.condition_met && (
                <>{effectiveSourceWords(e.effective_source)} </>
              )}
              {e.condition_met && <>Condition met: {e.condition_met.replace(/\.$/, "")}.</>}
            </div>
          )
        )}
        {e.restates && (
          <div className="small muted">
            Makes again the change of <Link to={actHref(e.restates)}>{pointLabel(e.restates)}</Link>, which it amended,
            with its own date.
          </div>
        )}
        {e.version_only && e.note && (
          <div className="small muted">
            {e.note.charAt(0).toUpperCase()}
            {e.note.slice(1)}.
          </div>
        )}
        <ClauseNote clause={e.clause} />
      </span>
    </li>
  );
}

/** What an act's unit does with the section, from the citation's `unit_kind`; a mention ("other") says nothing. */
export const UNIT_WORDS: Record<string, string> = {
  amendment: "amends it",
  repeal: "repeals it",
  renumber: "renumbers it",
  emergency: "in its emergency clause",
  applicability: "in its applicability clause",
};

/** "(26)", or "(the first 100)" where the tool stopped at its limit and more may exist. */
export const countWords = (shown: number, limit: number) => (shown >= limit ? `the first ${num(shown)}` : num(shown));

const FIRST = 100;
const EVERY = 1000;

function Citations({ section }: { section: string }) {
  const [every, setEvery] = useState(false);
  const limit = every ? EVERY : FIRST;
  const res = useTool("get_citations", { section, limit });
  if (res.isPending) return <Skeleton label="Finding what cites it…" rows={3} />;
  if (res.error) return <Failed what="the citations" error={res.error} retry={() => res.refetch()} />;
  const r = res.data.result;
  // the counts are of the rows returned (`citing_sections`, `act_units`), so a count at the limit means "at least"
  const nSections: number = r.counts?.citing_sections ?? r.sections?.length ?? 0;
  const nActs: number = r.counts?.act_units ?? r.acts?.length ?? 0;
  const cut = Math.max(nSections, nActs) >= limit;
  return (
    <section className="card">
      <h2>Cited by</h2>
      <Caveats caveats={res.data.caveats} />
      {cut && (
        <p className="small">
          Each list stops at {num(limit)}.{" "}
          {every ? (
            <>Where it still reaches that, the index holds more than this page shows.</>
          ) : (
            <button type="button" className="link" onClick={() => setEvery(true)}>
              Show up to {num(EVERY)} of each
            </button>
          )}
        </p>
      )}
      <div className="two-col">
        <div>
          <h3>Other sections{r.sections?.length > 0 && <> ({countWords(nSections, limit)})</>}</h3>
          {!r.sections?.length && <p className="muted small">None found.</p>}
          <ul className="results compact">
            {r.sections?.map((s: any) => (
              <li key={`${s.citing_section}:${s.compilation_year}`}>
                <SectionLink section={s.citing_section}>§ {s.citing_section}</SectionLink>{" "}
                <span className="small">{s.heading}</span>
                <div className="muted small">…{s.context}…</div>
              </li>
            ))}
          </ul>
        </div>
        <div>
          <h3>Session laws{r.acts?.length > 0 && <> ({countWords(nActs, limit)})</>}</h3>
          {!r.acts?.length && <p className="muted small">None found.</p>}
          <ul className="results compact">
            {r.acts?.map((a: any, i: number) => (
              <li key={i}>
                <Link to={actHref(a)}>{actLabel(a)}</Link>
                {a.changes_it ? (
                  <span className="flag">{UNIT_WORDS[a.unit_kind] ?? "changes it"}</span>
                ) : UNIT_WORDS[a.unit_kind] ? (
                  <span className="muted small"> {UNIT_WORDS[a.unit_kind]}</span>
                ) : null}
                <div className="muted small">…{a.context}…</div>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </section>
  );
}

/** Beside an act's own date, the date a later act gave the same change when it amended the act and made the change
 * again: "; as amended by Laws 1997, ch. 4, § 44, effective July 1, 1998 (stated in the act)". */
/** "; moved from Jul 1, 2026 by Laws 2025, ch. 229, § 3": a delayed repeal a later act put off, its date now the
 * amending act's (31-291). */
function MovedFrom({ by, from }: { by: ActPoint; from: string }) {
  return (
    <span className="as-amended">
      {`; moved from ${voteDate(from)} by `}
      <Link to={actHref(by)}>{pointLabel(by)}</Link>
    </span>
  );
}

/** Why a change never took effect: the date it was set for, and the act that undid it before then. "Set for Jan 1,
 * 2014; Laws 2013, ch. 168 (SB1417) repealed it first, in effect Sep 13, 2013." A struck change (20-1381) was taken
 * out of its act by a later amendment, not repealed. */
export function undoneWords(e: Pick<Event, "effective" | "never_took_effect">): string {
  const n = e.never_took_effect!;
  const set = e.effective ? `Set for ${voteDate(e.effective)}; ` : "";
  const how = n.struck ? "struck it from its act first" : "repealed it first";
  const when = n.effective ? `, in effect ${voteDate(n.effective)}` : "";
  const text = `${set}${n.by} ${how}${when}.`;
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function AsAmended({ by, eff }: { by: ActPoint; eff: { date: string | null; kind: string | null } }) {
  const kind = effectiveKindWords(eff.kind);
  return (
    <span className="as-amended">
      {"; as amended by "}
      <Link to={actHref(by)}>{pointLabel(by)}</Link>
      {eff.date ? `, effective ${voteDate(eff.date)}` : ", with a date not read"}
      {eff.date && kind && <span className="muted"> ({kind})</span>}
    </span>
  );
}

/** An act section named with its session where it is a special one, since both acts of a restated change can be of
 * one year: "Laws 1997, 2nd Special Session, ch. 4, § 44", "Laws 1997, ch. 220, § 59". */
export function pointLabel(a: ActPoint) {
  const sp = /-(\d+(?:st|nd|rd|th))-special-session$/.exec(a.session_slug ?? "");
  const label = actLabel(a);
  return sp ? label.replace(/^Laws (\d+)/, `Laws $1, ${sp[1]} Special Session`) : label;
}
