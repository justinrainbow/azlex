// One session law (act, resolution or measure): what it is, when it took effect, what it changed, its text;
// or, without a chapter or bill, the list of a session's (or year's) acts.
import { useParamGroup } from "../urlState.ts";
import { WebLink } from "../components/WebLink.tsx";
import { useRef, useState } from "react";
import { Failed, FailedInline } from "../components/Failed.tsx";
import { Link, useParams, useSearchParams } from "react-router";
import { useTool, type Caveat } from "../api.ts";
import { Caveats, Coverage, ownActCaveats } from "../components/Envelope.tsx";
import { readerText } from "../caveats.ts";
import { Info } from "../components/Info.tsx";
import { Entry, dayVital, type Vital } from "../components/Entry.tsx";
import {
  Citation,
  ClauseNote,
  OcrText,
  partStarts,
  SectionLink,
  actHref,
  actKeyLabel,
  actLabel,
  quiet,
  summaryText,
  Marked,
} from "../components/Text.tsx";
import {
  councilMark,
  datesInWords,
  effectiveKindWords,
  num,
  ordinal,
  rangeBasisWords,
  regularSessionYear,
  sessionName,
  signedWithLetter,
  basisFieldWords,
  specialSessionWords,
} from "../format.ts";
import { Skeleton } from "../components/Skeleton.tsx";
import { BillVotes, billHref, billLabel, hasBillRecord, subjectQuery, voteDate } from "../components/Votes.tsx";
import { ActFiscalNote } from "../components/FiscalNotes.tsx";
import { councilNote, noGeneralDate } from "../sessionDates.ts";
import { VotersSaid } from "../components/Measures.tsx";
import { ActAppropriations, SessionBudget } from "../components/Appropriations.tsx";
import { ScrollCard } from "../components/ScrollCard.tsx";
import { type VetoedItem, VetoedItemsList } from "../components/ItemVetoes.tsx";

/** A ballot measure or referred resolution whose result the index does not hold (builds from 2026-12-05): no kind,
 * no date, uncertain, and a note saying why. */
export const resultUnknown = (a: {
  effective_kind?: string | null;
  effective_date?: string | null;
  effective_uncertain?: boolean | number | null;
  effective_note?: string | null;
}) => !a.effective_kind && !a.effective_date && !!a.effective_uncertain && !!a.effective_note;

const ACTION: Record<string, string> = {
  amend: "amends",
  add: "adds",
  repeal: "repeals",
  renumber: "renumbers",
  // the act sets the section, as it amended it, to lapse on the date in the Effective column
  expire: "expires",
  mention: "mentions",
  add_article: "adds an article",
  add_chapter: "adds a chapter",
};
const DONE: Record<string, string> = {
  amend: "amended",
  add: "added",
  repeal: "repealed",
  renumber: "renumbered",
  expire: "expired",
};

/** The parser's names for how it read a change, in the reader's words. All three are read from the act's own text
 *  (azlex_tools/session_laws/acts.py): a list of pairs in one sentence ("33-1602 as 32-2198, 33-1603 as …"), a sentence that
 *  renumbers a section, and "…, and as so renumbered, is amended to read". None is Legislative Council's table. */
const PARSER_BASIS: Record<string, string> = {
  "as so renumbered, is amended": "amended under its new number, in the section of the act that renumbers it",
  "renumbering sentence": "read from the sentence of the act that renumbers it",
  "renumbering table": "read from the act's list of old numbers, each with its new one",
};

/** Why an act's section may be missing, from get_act's not-found caveat: where the number falls between sections
 * the index holds, the page may have been dropped when the volume was divided (an act), or the units may be numbered
 * after the sections they amend (a measure or resolution); in the reader's words, or null. The
 * caveat's first sentence (the list of the sections held) is left out: the page says the section is not held. */
export function missingSectionNote(caveats?: { code: string; text: string }[] | null): string | null {
  const text = caveats?.find((c) => c.code === "not_found")?.text ?? "";
  // an act's gap, or a measure's or resolution's units numbered after the sections they amend
  const m =
    / (Section \S+ falls between sections the index holds,.*|The numbers of a measure's or resolution's units .*)$/.exec(
      text,
    );
  return m ? readerText("not_found", m[1]) : null;
}

/** A change's basis in the reader's words. A row the review settled names who settled it and its row in the review
 * file ("reviewed against the page by a human reviewer; review row 12", "by the user" before the 2026-11-15
 * wording); the reader is told who, not the row. */
export function basisWords(raw: string): string {
  const basis = basisFieldWords(raw);
  // notes appended after any other basis (builds from 2026-12-11), each worded on its own after the rest
  const [rest, notes] = trailingNotes(basis);
  if (notes.length) return [...(rest ? [basisWords(rest)] : []), ...notes].join("; ");
  const m = /^(.*); review row \d+$/.exec(basis);
  if (!m) {
    // two vision models' readings agreeing, where our OCR ran the section into its neighbour
    if (/^read by [\w.-]+\+[\w.-]+$/.test(basis))
      return "read from the page by two machine readers agreeing, not checked by a person";
    // the chaptered text azleg.gov posted, as the Wayback Machine captured it: the capture's day, the link apart
    // a decimal section inside a range the act repeals in full: the act prints the range, not this number
    const ranged = rangeBasisWords(basis);
    if (ranged) return ranged;
    // the parser's own names for where in the act it read a change
    const plain = PARSER_BASIS[basis];
    if (plain) return plain;
    const chaptered = CHAPTERED.exec(basis);
    if (chaptered) return `read from azleg.gov's chaptered text, archived ${voteDate(chaptered[2])}${chaptered[3]}`;
    return basis;
  }
  // a row a review correction raises keeps its earlier basis before the review form (builds from 2026-12-12):
  // "Civil Code; reviewed against the page by a human reviewer; review row 346"
  const split =
    /^(?:(.*); )?((?:reviewed against the page by (?:a human reviewer|the user)|read by machines)\b.*)$/.exec(m[1]);
  if (!split) return m[1];
  const [, earlier, head] = split;
  const who = head.startsWith("read by machines")
    ? "read from the page by machines, not checked by a person"
    : "checked against the printed page by a person";
  return earlier ? `${who}; earlier reading: ${basisWords(earlier)}` : who;
}

const CHAPTERED =
  /^read from azleg\.gov's chaptered version \((https?:\/\/\S+?), Wayback capture (\d{4}-\d\d-\d\d)\)(.*)$/;

/** The archived page a basis was read from, where it names one: the Wayback Machine's copy of that capture. */
export function basisHref(basis: string | null | undefined): string | null {
  const m = basis ? CHAPTERED.exec(basis) : null;
  return m ? `https://web.archive.org/web/${m[2].replaceAll("-", "")}/${m[1]}` : null;
}

/** A basis line under a change's target: its words, with the archived page linked where there is one. */
function BasisLine({ basis }: { basis: string }) {
  const href = basisHref(basis);
  const words = specialSessionWords(basisWords(basis));
  if (!href) return <>{words}</>;
  const [before, after] = words.split(/(?<=archived )/);
  return (
    <>
      {before}
      <WebLink href={href}>
        {after}
        <span className="sr-only"> (opens in a new tab)</span>
      </WebLink>
    </>
  );
}

/** Whether a basis says how the row was settled (the review file's bases) rather than which text it names
 * ("as amended by Laws 1985, chapter 78, section 1", the sentence read). The former belongs under "How it was read". */
/** Notes the index appends to a change's basis with "; ", after everything else, even a review row (builds from
 * 2026-12-11), each in the reader's words: an add found inside the range an act's lead-in sentence gives, and a date
 * taken from the act's own effective-date section. */
const lawCite = (year: string, special: string | undefined, chapter: string, sec: string) =>
  `Laws ${year}${special ? `, ${special} Special Session` : ""}, ch. ${chapter}, § ${sec}`;

const TRAILING: [RegExp, (m: RegExpExecArray) => string][] = [
  [
    /in the lead-in's range, by the unit's headings$/,
    () => "found inside the range of sections the act's opening sentence names, by the headings of its parts",
  ],
  [
    // an added section's heading printed with a comma where its period belongs ("41-151.24, Museum gift shop
    // revolving fund", 2021 ch. 187), or with no stop at all (builds from 2026-12-12; Laws 1973, ch. 116, add 6-395.02)
    /heading read (with a comma for its period|without its period)$/,
    (m) =>
      `its number read from a heading printed ${m[1] === "without its period" ? "without the period after it" : "with a comma where the period belongs"}`,
  ],
  [
    // a row that waited alone on another bill, settled where that bill is a chapter in the index (builds from
    // 2026-12-12): "condition met: H.B. 2255 became law as Laws 1997, ch. 222 (approved April 29, 1997), in force July
    // 1, 1998, the date the clause prints"
    /condition met: ([^;]+(?:; and [^;]+)*)$/,
    (m) => `the condition it waited on was met: ${m[1]}`,
  ],
  [
    // a row that waited on a law the voters rejected never took effect (builds from 2026-12-12; 42-2003): "condition
    // failed: Laws 2017, ch. 139 was rejected by the voters (2018 General Proposition 305), so this change never took
    // effect"
    /condition failed: ([^;]+(?:; and [^;]+)*)$/,
    (m) => `the condition it waited on failed: ${m[1]}`,
  ],
  [
    // the date two vision models read from the page agreeing (36-558: Laws 1985, ch. 313, sec. 7)
    /effective date read by [\w.-]+\+[\w.-]+$/,
    () => "its effective date read from the page by two machine readers agreeing, not checked by a person",
  ],
  [
    // a date another act gives these sections (builds from 2026-12-12): "effective date from sec. 7 A of Laws 1990,
    // 5th S.S., ch. 1, which dates these sections of this act" (Laws 1990, ch. 321)
    /effective date from sec\. (\d+(?: [A-Z])?) of Laws (\d{4}), (?:(\d+(?:st|nd|rd|th)) S\.S\., )?ch\. (\d+), which dates these sections of this act$/,
    ([, sec, year, special, chapter]) =>
      `its effective date from ${lawCite(year, special, chapter, sec)}, which dates these sections of the act`,
  ],
  [
    // another act made the change retroactive (builds from 2026-12-12): "applies from May 1, 1992, by sec. 3 of Laws
    // 1992, ch. 339, which makes it retroactive"
    /applies from ([A-Z][a-z]+ \d{1,2}, \d{4}), by sec\. (\d+(?: [A-Z])?) of Laws (\d{4}), (?:(\d+(?:st|nd|rd|th)) S\.S\., )?ch\. (\d+), which makes it retroactive$/,
    ([, from, sec, year, special, chapter]) =>
      `it applies from ${from}, made retroactive by ${lawCite(year, special, chapter, sec)}`,
  ],
  [
    // a heading whose title number the scan misread (builds from 2026-12-12; Laws 1981, ch. 1): "heading read with its
    // title misread, as 156-236; 15-236 by the lead-in's title and the headings around it" (its "; " is its own)
    /heading read with its title misread, as (\S+); (\S+) by the lead-in's title and the headings around it$/,
    ([, misread, number]) =>
      `its number read as ${number} from the title the act's opening sentence names and the headings around it, where the scan of its heading reads ${misread}`,
  ],
  [
    // a clause the scan misread, its sentence corrected from two vision readers (builds from 2026-12-12): "clause
    // read by machines, not checked by a person: both vision readers print 'Sections 12, 13 and 14' (p. 793) where
    // our OCR reads '12, 18 and 14'"
    /clause read by machines, not checked by a person: ([^;]+)$/,
    (m) =>
      `its effective-date sentence corrected by machines, not checked by a person: ${m[1].replace(/\bour OCR\b/, "the text read from the scan")}`,
  ],
  [
    // Council's day for a clause that names an event (builds from 2026-12-12): "effective date from Legislative
    // Council's table: the act's clause names an event with no calendar day, and Council gives November 5, 2016"
    /effective date from Legislative Council's table: ([^;]+)$/,
    (m) => `its effective date from Legislative Council's table: ${m[1]}`,
  ],
  [
    // a later act's change to the effective-date section follows in the same parenthetical (builds from 2026-12-12):
    // "(as amended by Laws 1990, ch. 379, sec. 2)", "(the remainder of the act, as amended by Laws 2001, ch. 185,
    // sec. 2, the last of 5 amendments)", a special session's act as "Laws 2003, 2nd S.S., ch. 7, sec. 6" (the first builds: "2nd s.s. ch. 7")
    /effective date from sec\. (\d+(?: [A-Z])?) of this act(?: \((?:(the remainder of the act|the act's date; (.+?) excepted)(?:, (?=as amended))?)?(?:as amended by Laws (\d{4}), (?:(\d+(?:st|nd|rd|th)) (?:s\.s\.|S\.S\.,) )?ch\. (\d+), sec\. (\d+(?: [A-Z])?)(?:, made retroactive to (\d{4}-\d\d-\d\d))?(?:, which takes out the date read by machines, (\d{4}-\d\d-\d\d))?(?:, the last of (\d+) amendments)?)?\))?$/,
    (m) => {
      const [, sec, remainder, excepted, year, special, chapter, amendingSec, retro, replaced, of] = m;
      const scope =
        remainder === "the remainder of the act"
          ? ", which dates the rest of the act"
          : excepted
            ? `, which dates the act except ${excepted}`
            : "";
      const law = year ? lawCite(year, special, chapter, amendingSec) : "";
      const changed = !law
        ? ""
        : `${of ? `, as last changed by ${law}` : `, as later changed by ${law}`}${
            // the amending act's own section made the change retroactive (builds from 2026-12-12)
            retro ? `, which that act made retroactive to ${voteDate(retro) ?? retro}` : ""
          }${
            // the change replaces a date that two machine readers read from the page
            replaced ? `, replacing a date read from the page by machines (${voteDate(replaced) ?? replaced})` : ""
          }${of ? ` (the last of ${of} changes)` : ""}`;
      return `its effective date from section ${sec} of the act${scope}${changed}`;
    },
  ],
];

/** An act's own effective-date note: its dates in words, and a note from the act's effective-date section appended
 * after it with "; " (builds from 2026-12-12) in the reader's words. */
export function effectiveNoteWords(note: string): string {
  // a settled wait leads the note as its own sentence, before any other note (builds from 2026-12-12): "In force July
  // 13, 1995, the session's general effective date: the bill this act waited on, S.B. 1158, became law as Laws 1995,
  // ch. 101 (approved April 14, 1995); not a date the act prints." Its "; " is not a list of notes, so it is kept
  // whole; a sentence ends at a stop before a word ("S.B. 1158" and "ch. 101" stop before a number).
  const settled = /^(In force .+?\.)(?:\s+(?=[A-Za-z])(.*))?$/s.exec(note);
  if (settled)
    return settled[2] ? `${datesInWords(settled[1])} ${effectiveNoteWords(settled[2])}` : datesInWords(settled[1]);
  const [rest, notes] = trailingNotes(note);
  if (!notes.length) return datesInWords(note);
  const words = [...(rest ? [datesInWords(rest)] : []), ...notes].join("; ");
  // a note that is only the appended one opens the sentence
  return rest ? words : words.charAt(0).toUpperCase() + words.slice(1);
}

/** A basis split into what comes before its appended notes and those notes in words, in their order. */
function trailingNotes(basis: string): [string, string[]] {
  const notes: string[] = [];
  let rest = basis;
  for (;;) {
    let hit = false;
    for (const [re, words] of TRAILING) {
      const m = new RegExp(`(?:^|; )(?:${re.source})`).exec(rest);
      if (!m || m.index + m[0].length !== rest.length) continue;
      const inner = re.exec(rest.slice(m.index).replace(/^; /, ""))!;
      notes.unshift(words(inner));
      rest = rest.slice(0, m.index);
      hit = true;
    }
    if (!hit) return [rest, notes];
  }
}

// a reviewed row stays reviewed when a note follows its review row (the review checked the change; the note says where
// the date or the add was found)
/** Whether a conditional row's condition is known met or failed, from the note its basis carries. */
export const conditionOutcome = (basis: string | null | undefined): "met" | "failed" | null =>
  /(?:^|; )condition failed: /.test(basis ?? "")
    ? "failed"
    : /(?:^|; )condition met: /.test(basis ?? "")
      ? "met"
      : null;

export const isReviewBasis = (basis: string | null | undefined) =>
  !!basis && /; review row \d+$/.test(trailingNotes(basis)[0]);

type Change = {
  action: string;
  section?: string | null;
  new_number?: string | null;
  scope_title?: string | null;
  scope_chapter?: string | null;
  scope_article?: string | null;
  basis?: string | null;
  target_kind?: string | null;
  target_year?: number | null;
  target_session?: string | null;
  target_chapter?: string | null;
  target_section?: string | null;
  target_session_slug?: string | null;
};

/** The title, chapter and article a change names, or null. */
export function scopeWords(c: Change) {
  if (!c.scope_title && !c.scope_chapter) return null;
  const parts = [c.scope_title ? `title ${c.scope_title}` : null];
  if (c.scope_chapter) parts.push(`ch. ${c.scope_chapter}`);
  // an article without its chapter is left out: the value is often the chapter's number misread as an article's
  // (a lead-in "adding chapter 6.1, articles 1 to 5", Laws 1960, ch. 119)
  if (c.scope_chapter && c.scope_article) parts.push(`art. ${c.scope_article}`);
  return parts.filter(Boolean).join(", ");
}

/** What an "adds a chapter" or "adds an article" row adds and where: the index carries the new chapter's or article's
 * own number in the scope (acts.py, 5767b98), so "adds a chapter" to title 28, ch. 5 reads "chapter 5 to title 28" and
 * "adds an article" to title 28, ch. 8, art. 9 reads "article 9 to title 28, ch. 8". Null for any other row, or where
 * the number is not read (then the scope alone says where). */
export function addedWords(c: Change): { added: string; where: string | null } | null {
  if (c.action === "add_chapter" && c.scope_chapter)
    return { added: `chapter ${c.scope_chapter}`, where: c.scope_title ? `title ${c.scope_title}` : null };
  // an added article is named only under its chapter (see scopeWords)
  if (c.action === "add_article" && c.scope_article && c.scope_chapter) {
    const where = [c.scope_title ? `title ${c.scope_title}` : null, `ch. ${c.scope_chapter}`]
      .filter(Boolean)
      .join(", ");
    return { added: `article ${c.scope_article}`, where };
  }
  return null;
}

/** How the scope attaches to the section: a section renumbered without a new number is moved "for placement in" the
 * article; one added goes "to" it; otherwise the scope says where the section sits. */
export function scopeJoin(c: Change) {
  if (c.action === "renumber" && !c.new_number) return "for placement in";
  if (c.action.startsWith("add")) return "to";
  return "in";
}

/** A section of an earlier code ("AC1939 67-1729a", "RS1913 Civil 3768") as the reader cites it; the basis names the
 * code. Null when the section is not from an earlier code. */
export function oldCodeCite(section: string) {
  const m = /^(AC1939|RC1928|RS1913|RS1901) (?:(Civil|Penal) )?(\S.*)$/.exec(section);
  if (!m) return null;
  return m[2] ? `${m[2]} Code § ${m[3]}` : `§ ${m[3]}`;
}

/** A session law a change names: "Laws 1915, 2nd special session, ch. 5, sec. 118". */
export function sessionLawWords(c: Change) {
  const parts = [`Laws ${c.target_year ?? "?"}`];
  const sp = /^special-(\d+)$/.exec(c.target_session ?? "");
  if (sp) parts.push(`${ordinal(Number(sp[1]))} special session`);
  if (c.target_chapter) parts.push(`ch. ${c.target_chapter}`);
  if (c.target_section) parts.push(`sec. ${c.target_section}`);
  return parts.join(", ");
}

/** Where a session-law target opens: by its session slug when the tool gives one, else by year for a regular
 * session (a year alone does not fix a special session). Null when the act cannot be found that way. */
export function sessionLawHref(c: Change) {
  if (!c.target_chapter) return null;
  if (c.target_session_slug)
    return actHref({ year: c.target_year ?? 0, session_slug: c.target_session_slug, chapter: c.target_chapter });
  if (c.target_session === "regular" && c.target_year)
    return actHref({ year: c.target_year, chapter: c.target_chapter });
  return null;
}

/** The target cell of a change row: the statute (or earlier code's section) with any new number and scope, a session
 * law by its citation, or, where the parser kept only the sentence, that sentence. Never the index's kind codes. */
function ChangeTarget({ c }: { c: Change }) {
  const review = isReviewBasis(c.basis);
  const basis =
    !review && c.basis ? (
      <div className="muted small">
        <BasisLine basis={c.basis} />
      </div>
    ) : null;
  if (c.target_kind === "session_law") {
    const href = sessionLawHref(c);
    const words = sessionLawWords(c);
    return (
      <>
        {href ? <Link to={href}>{words}</Link> : words}
        {basis}
      </>
    );
  }
  const scope = scopeWords(c);
  const added = !c.section ? addedWords(c) : null;
  if (added) {
    // the basis repeats what was added ("a new article 9"), so it is left out
    const same = c.basis && new RegExp(`\\b${added.added}\\b`, "i").test(c.basis);
    return (
      <>
        {added.added}
        {added.where && <span className="muted small"> to {added.where}</span>}
        {!same && basis}
      </>
    );
  }
  const old = c.section ? oldCodeCite(c.section) : null;
  const main = old ? (
    old
  ) : c.target_kind === "ars" && c.section ? (
    <SectionLink section={c.section}>§ {c.section}</SectionLink>
  ) : (
    c.section
  );
  if (!main && !scope) return c.basis ? <BasisLine basis={c.basis} /> : <span className="muted">not read</span>;
  return (
    <>
      {main}
      {c.new_number && (
        <>
          {" "}
          → <SectionLink section={c.new_number}>§ {c.new_number}</SectionLink>
        </>
      )}
      {scope &&
        (main ? (
          <span className="muted small">
            {" "}
            {scopeJoin(c)} {scope}
          </span>
        ) : (
          scope
        ))}
      {basis}
    </>
  );
}

/** The "How it was read" cell: a reviewed row says who settled it; the rest say how sure the parser was. */
export function readWords(c: { confidence?: string | null; basis?: string | null }) {
  const sure = c.confidence === "high" ? "clear" : c.confidence === "low" ? "check the text" : (c.confidence ?? "");
  // a repeal the index adds from a repealed range is not a reading of the page at all
  if (rangeBasisWords(c.basis)) return "worked out from the range, not printed";
  if (!isReviewBasis(c.basis)) return sure;
  const who = basisWords(c.basis!);
  return c.confidence === "high" ? who : `${sure}; ${who}`;
}

/** Whether a row of a session's acts answers the filter: its chapter, subject or title, or its bill as the page shows
 *  it ("HB 2785") or as the index writes it ("hb2785"). */
export function actMatches(
  a: { chapter?: string | null; bill?: string | null; subject?: string | null; title_text?: string | null },
  needle: string,
) {
  if (!needle) return true;
  const bill = a.bill ? `${a.bill} ${billLabel(a.bill)}` : "";
  return `${a.chapter} ${bill} ${a.subject} ${a.title_text}`.toLowerCase().includes(needle);
}

/** How many sections of the Arizona Revised Statutes an act's changes name, each once. */
export const changedSections = (changes: { section?: string | null }[]) =>
  new Set(changes.map((c) => c.section).filter(Boolean)).size;

const ACTION_WORDS: Record<string, string> = { amend: "amended", add: "added", repeal: "repealed" };

/** What an act did to the statutes, as its finding: "It amended 4 sections of the Arizona Revised Statutes, added 2
 * and repealed 1." Null where it changed none the index has read (an appropriation, a resolution, an act before
 * the full join). */
export function actFinding(
  changes: { section?: string | null; action?: string | null }[],
  total?: number | null,
  units?: { read?: number | null; total?: number | null },
): string | null {
  // where some of the act's own sections could not be read, the count is of those read, and says so
  const partly = units?.total && (units.read ?? 0) < units.total ? units : null;
  const ofRead = partly ? `${num(partly.read ?? 0)} of its ${num(partly.total!)} sections` : "";
  // a long act's list comes cut (the first 200 of 841 changes): its sections cannot be counted from it, so the
  // act's own total is said, and that the list is cut
  if (total && total > changes.length)
    return `${partly ? `In the ${ofRead} that could be read, it` : "It"} made ${num(total)} changes to the Arizona Revised Statutes; the first ${num(changes.length)} are listed below.`;
  const by = new Map<string, Set<string>>();
  for (const c of changes) {
    if (!c.section) continue;
    const w = ACTION_WORDS[c.action ?? ""] ?? "otherwise changed";
    by.set(w, (by.get(w) ?? new Set()).add(c.section));
  }
  const order = ["amended", "added", "repealed", "otherwise changed"].filter((w) => by.has(w));
  if (!order.length) return null;
  const parts = order.map((w, i) => {
    const n = by.get(w)!.size;
    return i === 0
      ? `${w} ${n === 1 ? "one section" : `${num(n)} sections`} of the Arizona Revised Statutes`
      : `${w} ${num(n)}`;
  });
  const said = parts.length > 1 ? `${parts.slice(0, -1).join(", ")} and ${parts.at(-1)}` : parts[0];
  return partly ? `In the ${ofRead} that could be read, it ${said}.` : `It ${said}.`;
}

const KIND_WORDS: Record<string, [string, string]> = {
  act: ["act", "acts"],
  resolution: ["resolution", "resolutions"],
  measure: ["ballot measure", "ballot measures"],
};

/** The acts list's finding, from the full count: "252 acts and measures, the first 200 listed below." Where the
 * whole list is held, its kinds are counted ("205 acts and 3 resolutions") and, for a year, its sessions. */
export function actsFinding(count: number, kinds: (string | null | undefined)[] | null, sessions: number | null) {
  if (!count) return null;
  if (!kinds) return `${num(count)} acts and measures in all; the list below is in parts of 200, in chapter order.`;
  const by = new Map<string, number>();
  for (const k of kinds) by.set(k ?? "act", (by.get(k ?? "act") ?? 0) + 1);
  const parts = [...by]
    .toSorted((a, b) => b[1] - a[1])
    .map(([k, n]) => {
      const w = KIND_WORDS[k] ?? [k, k];
      return `${num(n)} ${n === 1 ? w[0] : w[1]}`;
    });
  const said = parts.length > 1 ? `${parts.slice(0, -1).join(", ")} and ${parts.at(-1)}` : parts[0];
  return sessions && sessions > 1 ? `${said}, across ${num(sessions)} sessions.` : `${said}.`;
}

/** Where a signing date was read other than from the volume's own page (OCR): said under the figure in short, in
 * full behind its note. 23,374 of the acts' dates are the page's OCR, which goes unsaid. */
export function signedHow(src?: string | null): string | null {
  if (!src || src === "ocr") return null;
  if (src === "read by glm-ocr+deepseek-ocr-2") return "read by two machine readers";
  if (src === "the volume's table of acts") return "from the volume's table of acts";
  if (src.startsWith("the Senate journal's history of bills")) return "from the Senate journal";
  if (/\bby hand\b/.test(src)) return "read by hand";
  // the print's 3 misread as 8, the day taken from the filing line or the bill file (builds from 2026-12-06)
  if (src.startsWith("the print's approval day read against other records")) return "corrected from other records";
  return "from other records";
}

function signedVital(iso?: string | null, src?: string | null): Vital {
  const v = dayVital("Signed", iso);
  const how = signedHow(src);
  if (!how || v.value == null) return v;
  return {
    ...v,
    note: (
      <>
        {v.note}, {how}
        {src !== "read by glm-ocr+deepseek-ocr-2" && (
          <Info
            label="Where the signing date comes from"
            text={specialSessionWords(src!.charAt(0).toUpperCase() + src!.slice(1))}
          />
        )}
      </>
    ),
  };
}

export function ActRoute() {
  const { session = "", chapter } = useParams();
  const [params] = useSearchParams();
  const bill = params.get("bill");
  return chapter || bill ? (
    <Act session={session} chapter={chapter} bill={bill ?? undefined} />
  ) : (
    <ActList session={session} />
  );
}

function ActList({ session }: { session: string }) {
  const [params, setParams] = useSearchParams();
  const offset = Number(params.get("offset") ?? 0);
  const [q, setQ] = useState("");
  const res = useTool("get_act", { year_or_slug: session, offset: offset || undefined });
  if (res.isPending) return <Skeleton label={`Listing the acts of ${session}…`} shape="table" rows={12} heading />;
  if (res.error) return <Failed what="the acts" error={res.error} retry={() => res.refetch()} />;
  const r = res.data.result;
  // one act in the session comes back as the act itself
  if (r && !r.acts) return <ActView env={res.data} />;
  const isYear = /^\d{4}$/.test(session);
  const year = r?.acts?.[0]?.year ?? regularSessionYear(session);
  const name = isYear ? session : `${sessionName({ slug: session })}${year ? ` (${year})` : ""}`;
  const shown = r?.acts?.length ?? 0;
  const needle = q.trim().toLowerCase();
  const mixed = new Set((r?.acts ?? []).map((a: any) => a.session_slug)).size > 1;
  const acts = (r?.acts ?? []).filter((a: any) => actMatches(a, needle));
  const all = r?.acts ?? [];
  const whole = (r?.count ?? 0) <= all.length;
  const sessions = whole ? new Set(all.map((a: any) => a.session_slug)).size : null;
  return (
    <div>
      <Entry
        run={
          <p className="crumbs">
            <Link to="/sessions">Sessions</Link> ›{" "}
            {isYear ? session : <Link to={`/sessions/${encodeURIComponent(session)}`}>{name}</Link>}
          </p>
        }
        title={isYear ? "Session laws" : `Session laws of the ${sessionName({ slug: session })}`}
        titleKey={isYear ? session : (year ?? undefined)}
        finding={actsFinding(r?.count ?? 0, whole ? all.map((a: any) => a.kind) : null, isYear ? sessions : null)}
        vitals={[
          { label: "In all", value: r?.count != null ? num(r.count) : null, note: "acts and measures" },
          isYear && sessions != null
            ? {
                label: "Sessions",
                value: num(sessions),
                note: "held that year",
              }
            : { label: "Listed", value: num(all.length), note: whole ? "every one" : `from no. ${num(offset + 1)}` },
        ]}
        // the count above and the buttons below say the list is cut, so the truncation note is not repeated
        caveats={res.data.caveats?.filter((c: { code: string }) => c.code !== "truncated")}
      />
      <>
        <div className="filters">
          <input
            type="search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Filter by chapter, bill or subject"
            aria-label="Filter acts"
          />
          <span className="muted small" role="status">
            {needle ? (
              // the filter narrows the page shown, not the whole session
              <>
                {num(acts.length)} of the {num(shown)} shown match “{q.trim()}”
              </>
            ) : (
              <>
                {num(r?.count)} in all
                {r?.count > 200 && (
                  <>
                    ; showing {offset + 1}–{offset + shown}
                  </>
                )}
              </>
            )}
          </span>
          {offset > 0 && (
            <button onClick={() => setParams({ offset: String(Math.max(0, offset - 200)) })}>Previous</button>
          )}
          {r?.count > offset + shown && (
            <button onClick={() => setParams({ offset: String(offset + r.acts.length) })}>Next</button>
          )}
        </div>
        <SessionBudget slug={session} heading />
        <section className="card">
          <table>
            <thead>
              <tr>
                <th className="r">Ch.</th>
                <th>Bill</th>
                <th>Subject</th>
                {mixed && <th>Session</th>}
              </tr>
            </thead>
            <tbody>
              {acts.map((a: any) => (
                <tr key={a.id}>
                  <td className="r nowrap">
                    {/* a resolution or measure is keyed, not chaptered: the key in the reader's short form */}
                    <Link to={actHref({ ...a, year: 0 })}>
                      {actKeyLabel(a.chapter) ?? a.chapter ?? <span className="muted">no chapter</span>}
                    </Link>
                  </td>
                  <td className="nowrap">
                    {a.bill && hasBillRecord(a.session_slug) ? (
                      <Link to={billHref(a.session_slug, a.bill)} title={`Votes and sponsors of ${billLabel(a.bill)}`}>
                        {billLabel(a.bill)}
                      </Link>
                    ) : a.bill ? (
                      billLabel(a.bill)
                    ) : (
                      <span className="muted">no bill</span>
                    )}{" "}
                    {a.kind !== "act" && <span className="flag">{a.kind}</span>}
                  </td>
                  <td>
                    {/* the filter's words are marked where they fall, as on a title's table of contents */}
                    {quiet(a.subject) ? (
                      <Marked text={quiet(a.subject)} words={needle ? [q.trim()] : []} />
                    ) : (
                      <span className="muted">
                        <Marked text={quiet(a.title_text)} words={needle ? [q.trim()] : []} />
                      </span>
                    )}
                  </td>
                  {mixed && (
                    <td className="muted small">
                      <Link to={`/sessions/${encodeURIComponent(a.session_slug)}`}>
                        {sessionName({ slug: a.session_slug })}
                      </Link>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </section>
        <Coverage coverage={res.data.coverage} />
      </>
    </div>
  );
}

function Act({ session, chapter, bill }: { session: string; chapter?: string; bill?: string }) {
  const res = useTool("get_act", { year_or_slug: session, chapter, bill });
  if (res.isPending) return <Skeleton label="Reading the act…" rows={6} heading />;
  if (res.error) return <Failed what="the act" error={res.error} retry={() => res.refetch()} />;
  return <ActView env={res.data} />;
}

function ActView({ env }: { env: any }) {
  const a = env.result;
  if (!a) {
    return (
      <div>
        <h1>No act found</h1>
        <Caveats caveats={env.caveats} />
      </div>
    );
  }
  if (a.vetoed) {
    return (
      <div>
        <h1>Vetoed</h1>
        <Caveats caveats={env.caveats} />
        <ul className="results">
          {a.vetoed.map((v: any, i: number) => (
            <li key={i}>
              <Link to={`/vetoes/${encodeURIComponent(v.session_slug)}/${encodeURIComponent(v.bill)}`}>
                {billLabel(v.bill)}, vetoed {voteDate(v.date)}
              </Link>
            </li>
          ))}
        </ul>
      </div>
    );
  }
  const s = env.coverage?.session;
  // a ballot measure printed in the volume is filed as chapter "PROP-202"; its citation names the election
  const propNumber = /^PROP-(.+)$/.exec(a.chapter ?? "")?.[1];
  const propElection = /^Proposition \S+ \((\d{4})/.exec(a.citation ?? "")?.[1];
  return (
    <div className="act-page">
      <Entry
        run={
          <p className="crumbs">
            <Link to="/sessions">Sessions</Link> ›{" "}
            <Link to={`/sessions/${encodeURIComponent(a.session_slug)}`}>{sessionName({ slug: a.session_slug })}</Link>{" "}
            › <Link to={`/acts/${encodeURIComponent(a.session_slug)}`}>Acts</Link>
          </p>
        }
        title={actLabel(a)}
        subject={a.subject ? quiet(a.subject) : null}
        finding={actFinding(a.changes ?? [], a.changes_count, { read: a.units_classified, total: a.units_total })}
        vitals={[
          a.over_veto
            ? { label: "Signed", value: "Vetoed", note: "law over the governor's veto" }
            : a.without_signature
              ? { label: "Signed", value: "Unsigned", note: "law without the governor's signature" }
              : signedVital(a.signed_date, a.signed_source),
          a.referred_as?.passed === false
            ? { label: "Effective", value: "Never", note: "the voters rejected it" }
            : dayVital("Effective", a.effective_date),
          {
            label: "Bill",
            value: a.bill ? <Link to={billHref(a.session_slug, a.bill)}>{billLabel(a.bill)}</Link> : null,
          },
          a.changes_count > (a.changes?.length ?? 0)
            ? { label: "Changes", value: num(a.changes_count), note: `the first ${num(a.changes?.length ?? 0)} listed` }
            : {
                label: "Sections changed",
                value: a.changes?.length ? num(changedSections(a.changes)) : null,
                // a partly read act may have changed more
                note:
                  a.units_total && (a.units_classified ?? 0) < a.units_total
                    ? `in the ${num(a.units_classified ?? 0)} of ${num(a.units_total)} act sections read`
                    : undefined,
              },
          { label: "Act sections", value: a.units_total ? num(a.units_total) : null },
          {
            label: "Pages",
            value: a.page_first && a.page_last ? num(a.page_last - a.page_first + 1) : null,
            note: a.page_first ? `pp. ${a.page_first}–${a.page_last ?? a.page_first}` : undefined,
          },
        ]}
        // the notes on the money are said once, in its own section below; the item-veto note below names the
        // vetoed sections, so the caveat saying the same is not repeated
        caveats={ownActCaveats(env.caveats as Caveat[] | undefined)?.filter(
          (c: { code: string }) =>
            !["budgetary_basis", "appropriation_link"].includes(c.code) &&
            !(c.code === "item_veto" && a.item_vetoed?.length > 0) &&
            // a measure with no result held: the note under Effective says the same
            !(c.code === "effective_uncertain" && resultUnknown(a) && (c as Caveat).text?.includes(a.effective_note)),
        )}
      />
      {(a.bill || a.item_vetoed?.length > 0) && (
        <ItemVetoNote session={a.session_slug} bill={a.bill} signed={a.signed_date} items={a.item_vetoed} />
      )}
      {a.others?.length > 0 && (
        <p className="small">
          {a.year} also has a chapter {a.chapter} in the{" "}
          {a.others.map((o: string, i: number) => (
            <span key={o}>
              {i > 0 && (i === a.others.length - 1 ? " and the " : ", the ")}
              <Link to={`/acts/${encodeURIComponent(o)}/${encodeURIComponent(a.chapter)}`}>
                {sessionName({ slug: o })}
              </Link>
            </span>
          ))}
          .
        </p>
      )}

      <section className="card">
        <dl className="kv">
          <dt>Session</dt>
          <dd>
            <Link to={`/sessions/${encodeURIComponent(a.session_slug)}`}>
              {s?.legislature
                ? `${ordinal(s.legislature)} Legislature, ${s.session} (${a.year})`
                : sessionName({ slug: a.session_slug })}
            </Link>
          </dd>
          <dt>Signed</dt>
          <dd>
            {propNumber
              ? "not signed: the voters decide a ballot measure"
              : a.over_veto
                ? `not signed: vetoed${a.vetoed_date ? ` ${voteDate(a.vetoed_date)}` : ""}, and passed over the veto${a.overridden_date ? ` ${voteDate(a.overridden_date)}` : ""}`
                : a.without_signature
                  ? "became law without the governor's signature"
                  : (voteDate(a.signed_date ?? null) ?? <span className="muted">not read</span>)}
            {a.signed_date_printed && a.signed_date_printed !== a.signed_date && (
              <div className="muted small">
                The volume prints {voteDate(a.signed_date_printed)}; the date above is the corrected one.
              </div>
            )}
          </dd>
          <dt>Effective</dt>
          <dd>
            {/* a ballot measure: the proclamation's day is not printed, so the date is the earliest it can be */}
            {a.referred_as?.passed === false || a.effective_kind === "rejected" ? (
              <span className="voters-rejected">never took effect</span>
            ) : a.effective_kind === "proclamation" ? (
              <>on the governor's proclamation{a.effective_date && `, not before ${voteDate(a.effective_date)}`}</>
            ) : (
              <>
                {voteDate(a.effective_date ?? null) ??
                  (resultUnknown(a) ? (
                    <span className="muted">not known: no result is held for the vote</span>
                  ) : s && noGeneralDate(s) && (!a.effective_kind || a.effective_kind === "general") ? (
                    <span className="muted">
                      none: Legislative Council gives this special session no general effective date
                    </span>
                  ) : (
                    <span className="muted">no date</span>
                  ))}
                {effectiveKindWords(a.effective_kind, a.enactment_requirement) && (
                  <span className="muted"> ({effectiveKindWords(a.effective_kind, a.enactment_requirement)})</span>
                )}
                {a.effective_uncertain && a.referred_as?.passed !== false ? (
                  <span className="flag">uncertain</span>
                ) : null}
              </>
            )}
            {a.effective_clause && <blockquote className="clause small">{a.effective_clause}</blockquote>}
            {a.effective_note && <p className="small effective-note">{effectiveNoteWords(a.effective_note)}</p>}
            {a.referred_as && (
              <p className={`small ${a.referred_as.passed === false ? "voters-rejected" : ""}`}>
                <VotersSaid r={a.referred_as} />
              </p>
            )}
            {councilNote(s) && (
              <p className="small council-note">Legislative Council's note on this session: “{councilNote(s)}”</p>
            )}
          </dd>
          {a.applies_from && (
            <>
              <dt>Applies from</dt>
              <dd>{voteDate(a.applies_from)}</dd>
            </>
          )}
          {/* an act referred to the voters names its proposition under Effective; this row is a measure the act is */}
          {/* a measure printed in the volume (chapter "PROP-202"): its vote is on the proposition's page */}
          {propNumber && !a.measure_number && (
            <>
              <dt>Ballot measure</dt>
              <dd>
                <Link
                  to={
                    propElection ? `/ballot-measures/${propElection}/${propNumber}` : `/ballot-measures?q=${propNumber}`
                  }
                >
                  {propElection
                    ? `Proposition ${propNumber} (${propElection}): its vote and result`
                    : `Every Proposition ${propNumber}`}
                </Link>
              </dd>
            </>
          )}
          {a.measure_number && !a.referred_as && (
            <>
              <dt>Ballot measure</dt>
              <dd>
                <Link to={`/ballot-measures?year=${a.measure_year}&number=${a.measure_number}`}>
                  Proposition {a.measure_number} ({a.measure_year})
                </Link>
              </dd>
            </>
          )}
          {/* a resolution printed again with the election results; the tool's note names the original, and its
              `reprint` row (session_slug, chapter, bill, year), once given, lets the row link to it */}
          {a.reprint && (
            <>
              <dt>Reprint of</dt>
              <dd>
                <Link to={actHref(a.reprint)}>{actLabel(a.reprint)}</Link>, printed again with the election results
              </dd>
            </>
          )}
          <dt>{a.page_first ? "Printed" : "Source"}</dt>
          <dd>
            {a.page_first ? (
              <>
                {a.page_last && a.page_last !== a.page_first
                  ? `pages ${a.page_first}–${a.page_last}`
                  : `page ${a.page_first}`}{" "}
                of the volume
              </>
            ) : (
              <span className="muted">not yet in a printed volume</span>
            )}
            {a.source_url && (
              <>
                {" "}
                (<WebLink href={a.source_url}>{sourceLabel(a.source_url)}</WebLink>)
              </>
            )}
          </dd>
          <dt>Sections read</dt>
          <dd>
            {!a.units_total
              ? "none: the act's text was not split into sections"
              : a.units_classified === a.units_total
                ? `all ${num(a.units_total)} of the act's sections`
                : `${num(a.units_classified)} of the act's ${num(a.units_total)} sections; the rest could not be read for what they change`}
          </dd>
          {/* the act's subject line, as the bill page uses the short title: the subject's bills across sessions */}
          {subjectQuery(a.subject) && (
            <>
              <dt>Same subject</dt>
              <dd>
                <Link to={`/search?q=${encodeURIComponent(subjectQuery(a.subject)!)}&kind=bills`}>
                  Bills titled “{subjectQuery(a.subject)}”, every session since 1997
                </Link>
              </dd>
            </>
          )}
        </dl>
        {a.title_text && (
          <details className="title-text small">
            <summary>Full title</summary>
            <p>{quiet(a.title_text)}</p>
          </details>
        )}
        {a.citation && <Citation text={a.citation} />}
      </section>

      {a.bill && hasBillRecord(a.session_slug) && <BillVotes session={a.session_slug} bill={a.bill} />}
      {a.bill && <ActFiscalNote session={a.session_slug} bill={a.bill} href={billHref(a.session_slug, a.bill)} />}

      {a.summaries?.length > 0 && (
        <section className="card">
          <h2>Staff summaries</h2>
          {a.summaries.map((m: any, i: number) => (
            <div key={i} className="summary">
              <h3>
                {m.chamber === "house" ? "House" : m.chamber === "senate" ? "Senate" : m.chamber}: {m.title}
              </h3>
              <p>{summaryText(m.text)}</p>
              <p className="muted small">
                {m.effective && <>Effective {m.effective}. </>}
                {summaryMatch(m.matched_by) && <>{summaryMatch(m.matched_by)} </>}
                {m.source_url && <WebLink href={m.source_url}>Summary of Legislation, p. {m.page}</WebLink>}
              </p>
            </div>
          ))}
        </section>
      )}

      <ScrollCard label="What it changes">
        <h2>
          What it changes <span className="muted">({num(a.changes_count)})</span>
        </h2>
        {!a.changes?.length ? (
          <p className="muted">No changes to the statutes were read from this act.</p>
        ) : (
          <>
            <ChangesTable changes={a.changes} act={a} />
            {a.changes_count > a.changes.length && <LaterChanges act={a} />}
          </>
        )}
      </ScrollCard>

      <ActAppropriations act={a} />

      {a.amended_by?.length > 0 && (
        <section className="card">
          <h2>Later changed by</h2>
          <ul className="results compact">
            {a.amended_by.map((b: any, i: number) => (
              <li key={i}>
                Section {b.act_section} {DONE[b.action] ?? b.action} by{" "}
                <Link to={actHref(b)}>{actLabel({ ...b, act_section: b.by_section })}</Link>
              </li>
            ))}
          </ul>
        </section>
      )}

      <Units act={a} />
      <Coverage coverage={env.coverage} />
    </div>
  );
}

/** How a summary was tied to this act, where it is worth a word: a 1973-1981 book entry that names only its bill,
 * linked by the bill number the book prints. Confirming the act's bill does not confirm the book's reading of the
 * entry's (1974 ch. 128 is HB2189; the summary tied to it is HB2169's, OCR having read a 6 as an 8), so a confirmed
 * match says the same. A chapter match says nothing. */
export function summaryMatch(by: string | null | undefined) {
  return by === "bill" || by === "bill, confirmed"
    ? "Matched by the bill number the book prints; it prints no chapter for it."
    : null;
}

/** The rows of "What it changes": one per change an act section makes. */
function ChangesTable({ changes, act }: { changes: any[]; act: any }) {
  return (
    // on a phone each change is a block of labelled fields, so "How it was read" is never off the screen
    <table className="stack-table">
      <thead>
        <tr>
          <th className="r">Sec.</th>
          <th>Action</th>
          <th>Target</th>
          <th>Effective</th>
          <th>How it was read</th>
        </tr>
      </thead>
      <tbody>
        {changes.map((c: any, i: number) => (
          <tr key={i}>
            <td className="r" data-label="Section of the act">
              {c.act_section}
            </td>
            <td data-label="Action">{ACTION[c.action] ?? c.action}</td>
            <td className="stack-wide" data-label="Target">
              <ChangeTarget c={c} />
            </td>
            <td className={c.eff_clause && !councilMark(c.eff_clause) ? "eff-cell" : "nowrap"} data-label="Effective">
              {c.eff_kind === "conditional" && conditionOutcome(c.basis) === "failed" ? (
                // the law it waited on was rejected: the basis says which
                <span className="voters-rejected">never took effect</span>
              ) : c.eff_kind === "conditional" && conditionOutcome(c.basis) === "met" && c.eff_date ? (
                // the condition was met: the date held is the day it took effect
                <>
                  {voteDate(c.eff_date)}
                  <div className="muted small">on a condition, met</div>
                </>
              ) : c.eff_kind === "conditional" ? (
                // a condition decides the day: a date held is only the earliest it could be
                <>
                  on a condition
                  {c.eff_date && <div className="muted small">not before {voteDate(c.eff_date)}</div>}
                </>
              ) : (
                (voteDate(c.eff_date ?? null) ?? <span className="muted">as the act</span>)
              )}
              {/* the kind word stays unless the Council's mark, in words, already carries it */}
              {c.eff_kind === "conditional" ? null : c.applies_from ? (
                <div className="muted small">retroactive to {voteDate(c.applies_from)}</div>
              ) : (
                effectiveKindWords(c.eff_kind, act.enactment_requirement) &&
                !councilMark(c.eff_clause) && (
                  <div className="muted small">{effectiveKindWords(c.eff_kind, act.enactment_requirement)}</div>
                )
              )}
              {c.eff_uncertain ? <span className="flag">uncertain</span> : null}
              <ClauseNote clause={c.eff_clause} fold short={!!c.eff_date && c.eff_date === act.effective_date} />
            </td>
            <td className={c.confidence === "high" ? "muted small" : "small"} data-label="How it was read">
              {readWords(c)}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** The sections whose changes a long act's list may not reach: from the last section listed (its changes can be cut
 *  midway) to the act's end, in the act's own order. */
export function laterSections(units: { number: string }[], lastListed: string | undefined): string[] {
  // a section held in two pieces under one number is one choice
  const numbers = [...new Set(units.map((u) => u.number))];
  const at = lastListed == null ? -1 : numbers.indexOf(lastListed);
  return at < 0 ? numbers : numbers.slice(at);
}

/** A long act (1977's criminal code revision has 833 changes) lists its first 200; the rest are read a section at a
 *  time, as the reader asks for them. */
function LaterChanges({ act }: { act: any }) {
  const [unit, setUnit] = useState("");
  const [typed, setTyped] = useState("");
  const last: string | undefined = act.changes.at(-1)?.act_section;
  const sections = laterSections(act.units ?? [], last);
  const res = useTool(
    "get_act",
    {
      year_or_slug: act.session_slug,
      chapter: act.chapter ?? undefined,
      bill: act.chapter ? undefined : act.bill,
      act_section: unit,
    },
    { enabled: !!unit },
  );
  // past 200 sections the index's own list of them stops too, so there is no list to choose from
  const cut = act.units_count > (act.units?.length ?? 0);
  if (!sections.length && !cut) return null;
  const rows: any[] = res.data?.result?.changes ?? [];
  const held = `The list above holds the first ${num(act.changes.length)} of ${num(act.changes_count)} changes${last ? `, as far as section ${last}` : ""}.`;
  return (
    <div className="later-changes">
      {cut ? (
        // an act of more sections than the index lists (1978's ch. 201 has 840): the reader types the number
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setUnit(typed.trim());
          }}
        >
          <label>
            {held} See the changes of section{" "}
            <input
              type="text"
              inputMode="numeric"
              size={5}
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
              aria-describedby="later-changes-range"
            />
          </label>{" "}
          <button type="submit">Show</button>{" "}
          <span id="later-changes-range" className="muted small">
            The act has {num(act.units_count)} sections.
          </span>
        </form>
      ) : (
        <p>
          <label>
            {held} See the changes of section{" "}
            <select value={unit} onChange={(e) => setUnit(e.target.value)}>
              <option value="">choose…</option>
              {sections.map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </label>
        </p>
      )}
      <div aria-live="polite">
        {!unit ? null : res.isPending ? (
          <Skeleton label={`Reading section ${unit}…`} shape="table" rows={3} />
        ) : res.error ? (
          <Failed what={`section ${unit}`} error={res.error} retry={() => res.refetch()} />
        ) : rows.length ? (
          <ChangesTable changes={rows} act={act} />
        ) : !res.data?.result?.units?.length ? (
          <p className="muted">
            The index holds no section {unit} of this act. {missingSectionNote(res.data?.caveats)}
          </p>
        ) : (
          <p className="muted">No changes to the statutes were read from section {unit}.</p>
        )}
      </div>
    </div>
  );
}

/** The item-veto letters among a bill's veto letters: the Governor signed the act and struck parts of it. */
export function itemVetoes<V extends { line_item?: boolean | null }>(vetoes: V[] | null | undefined): V[] {
  return (vetoes ?? []).filter((v) => v.line_item === true);
}

/** An act the Governor signed with items vetoed: the printed act still shows what was struck, so the page says so
 *  before the reader relies on a section, and lists the struck sections where the index has them, or links the letter that names
 *  them. Nothing where neither is held. */
function ItemVetoNote({
  session,
  bill,
  signed,
  items,
}: {
  session: string;
  bill?: string | null;
  signed?: string | null;
  items?: VetoedItem[] | null;
}) {
  const res = useTool("get_vetoes", { year_or_slug: session, bill: bill ?? undefined }, { enabled: !!bill });
  const letters = itemVetoes(res.data?.result?.vetoes);
  const struck = items ?? [];
  // the index's own list of struck sections, settled by review against the letter or the page, is firm by itself
  if (struck.length)
    return (
      <div className="unofficial-note">
        <p>
          <strong>The Governor vetoed items in this act.</strong> The act became law without{" "}
          {struck.length === 1 ? "this section" : `these ${struck.length} sections`}, though the printed act still shows
          {struck.length === 1 ? " it" : " them"}; {struck.length === 1 ? "it is" : "they are"} not among the changes
          listed here.
          {res.error && (
            <>
              {" "}
              <FailedInline what="the Governor's letter" retry={() => res.refetch()} />
            </>
          )}
          {letters.length > 0 && bill && (
            <>
              {" "}
              <Link to={`/vetoes/${encodeURIComponent(session)}/${encodeURIComponent(bill)}`}>
                The Governor's {letters.length > 1 ? "letters" : "letter"}
              </Link>{" "}
              {letters.length > 1 ? "name" : "names"} them.
            </>
          )}
        </p>
        <VetoedItemsList items={struck} />
      </div>
    );
  // a failed read of the letters is said, not taken for no letter
  if (res.error && bill)
    return (
      <p className="small">
        <FailedInline what="whether the Governor vetoed items in this act" retry={() => res.refetch()} />
      </p>
    );
  if (!letters.length || !bill) return null;
  const dates = [...new Set(letters.map((v: any) => voteDate(v.date ?? null)).filter(Boolean))];
  const letter = (
    <Link to={`/vetoes/${encodeURIComponent(session)}/${encodeURIComponent(bill)}`}>
      {letters.length > 1 ? "Item-veto letters" : "An item-veto letter"} of the Governor
      {dates.length ? `, dated ${dates.join(" and ")},` : ""}
    </Link>
  );
  // the letter is tied to the act by its bill number, read from the scan: its date beside the signing bears that out
  if (!letters.some((v: any) => signedWithLetter(v.date, signed)))
    return (
      <p className="unofficial-note">
        <strong>The Governor may have vetoed items in this act.</strong> {letter} is filed under this act's bill number,{" "}
        {billLabel(bill)}, but{" "}
        {signed ? `the act was signed ${voteDate(signed)}` : "the act's signing date is not read"}, and the number on a
        letter is read from the scan. Read the letter to see that it names this act before relying on a section listed
        here.
      </p>
    );
  return (
    <p className="unofficial-note">
      <strong>The Governor vetoed items in this act.</strong> The act became law without them, but the printed act can
      still show what was struck, so a section listed here may not have taken effect. {letter} names them.
    </p>
  );
}

/** What a source link opens: the Arizona Memory scan of the volume, or azleg.gov's chaptered PDF (often via Wayback). */
function sourceLabel(url: string) {
  if (url.includes("azleg.gov"))
    return url.includes("web.archive.org") ? "chaptered PDF (Wayback copy)" : "chaptered PDF";
  if (url.includes("azmemory")) return "scan at Arizona Memory";
  return "source";
}

/** An act's sections for its text list, one entry to a number: a section the index holds in two pieces under one
 *  number (a page break, a misread heading) opens as one text, so it is listed once, with how many pieces. */
export function onePerNumber<U extends { number: string; heading?: string | null }>(
  units: U[],
): (U & { parts: number })[] {
  const out: (U & { parts: number })[] = [];
  const at = new Map<string, number>();
  for (const u of units) {
    const i = at.get(u.number);
    if (i == null) {
      at.set(u.number, out.length);
      out.push({ ...u, parts: 1 });
    } else {
      out[i].parts += 1;
      out[i].heading ??= u.heading;
    }
  }
  return out;
}

function Units({ act }: { act: any }) {
  // the open section and its part are in the address, so a shared link opens the text its sender saw
  const [at, update] = useParamGroup({ sec: "", part: "" });
  const open = at.sec || null;
  const setOpen = (n: string | null) => update({ sec: n ?? "", part: "" });
  const listed = new Set((act.units ?? []).map((u: any) => String(u.number)));
  return (
    <section className="card">
      <h2>
        Text{" "}
        <span className="muted">
          ({num(act.units_count)} sections, {num(act.text_total_chars)} characters of OCR)
        </span>
      </h2>
      <p className="muted small">
        The printed act, read by OCR. From 1978, wording the bill struck is shown <del>struck</del>, and where the print
        marks it, wording it added is <ins>underlined</ins>.
      </p>
      <ol className="units">
        {onePerNumber(act.units ?? []).map((u: any) => (
          <li key={u.id}>
            <button
              className="link"
              onClick={() => setOpen(open === String(u.number) ? null : String(u.number))}
              aria-expanded={open === String(u.number)}
            >
              Sec. {u.number}
              {u.heading ? `. ${u.heading}` : ""}
            </button>
            <span className="muted small">
              {" "}
              ({u.kind}
              {u.page_first ? `, p. ${u.page_first}` : ""}
              {u.parts > 1 ? `, held in ${num(u.parts)} parts` : ""})
            </span>
            {open === String(u.number) && <UnitText act={act} unit={String(u.number)} />}
          </li>
        ))}
      </ol>
      {act.units_count > (act.units?.length ?? 0) && (
        <LaterText act={act} unit={open && !listed.has(open) ? open : ""} onShow={(n) => setOpen(n || null)} />
      )}
    </section>
  );
}

/** An act of more sections than the index lists (1978's ch. 201 has 840, the list holds 200): a later section's text
 *  is read by its number. */
function LaterText({ act, unit, onShow }: { act: any; unit: string; onShow: (n: string) => void }) {
  const [typed, setTyped] = useState(unit);
  return (
    <div className="later-changes">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          onShow(typed.trim());
        }}
      >
        <label>
          The list above holds the first {num(act.units.length)} of {num(act.units_count)} sections. Read the text of
          section{" "}
          <input type="text" inputMode="numeric" size={5} value={typed} onChange={(e) => setTyped(e.target.value)} />
        </label>{" "}
        <button type="submit">Show</button>
      </form>
      <div aria-live="polite">
        {unit && (
          <>
            <h3>Sec. {unit}</h3>
            <UnitText act={act} unit={unit} />
          </>
        )}
      </div>
    </div>
  );
}

/** Characters of a long section per part, about: a part runs on past it to close a span (partStarts). */
const UNIT_PAGE = 40_000;
/** Characters to ask for when a section runs to more than one part: more than any act section holds. */
const UNIT_WHOLE = 2_000_000;

function UnitText({ act, unit }: { act: any; unit: string }) {
  // a long section is read in parts (Laws 1995, ch. 132, sec. 1 runs to 939,626 characters), the part in the address.
  // Its cuts come from the whole text (partStarts), so part N is the same however it is reached
  const [at, update] = useParamGroup({ part: "" });
  // a whole number only ("1.5" or "x" is the first part)
  const part = /^\d+$/.test(at.part) && Number(at.part) >= 1 ? Number(at.part) : 1;
  const top = useRef<HTMLDivElement>(null);
  const args = {
    year_or_slug: act.session_slug,
    chapter: act.chapter ?? undefined,
    bill: act.chapter ? undefined : act.bill,
    act_section: unit,
  };
  const first = useTool("get_act", { ...args, max_chars: UNIT_PAGE });
  const total: number = first.data?.result?.text_total_chars ?? 0;
  const long = total > UNIT_PAGE;
  const whole = useTool("get_act", { ...args, max_chars: UNIT_WHOLE }, { enabled: long });
  const res = long ? whole : first;
  if (res.isPending) return <Skeleton label="Reading…" rows={4} />;
  if (res.error) return <Failed what={`section ${unit} of this act`} error={res.error} retry={() => res.refetch()} />;
  // a number the reader typed that the act has no section for
  if (!res.data.result?.units?.length && !res.data.result?.text)
    return (
      <p className="muted">
        The index holds no section {unit} of this act. {missingSectionNote(res.data?.caveats)}
      </p>
    );
  const text: string = res.data.result?.text ?? "";
  const starts = long ? partStarts(text, UNIT_PAGE) : [0];
  const parts = starts.length;
  // a new part starts at its top, wherever the button pressed was (the lower pager included)
  const go = (n: number) => {
    update({ part: n === 1 ? "" : String(n) });
    top.current?.scrollIntoView({ block: "start" });
  };
  // the whole was read up to the tool's cap: a section past it (none today) is said to be cut
  const cut = long && (res.data.caveats ?? []).some((c) => c.code === "truncated");
  if (part > parts)
    return (
      <p className="muted">
        Section {unit} is in {parts === 1 ? "one part" : `${parts} parts`}; there is no part {part}.{" "}
        <button type="button" className="link" onClick={() => go(parts)}>
          Read its last part
        </button>
      </p>
    );
  const from = starts[part - 1];
  const to = starts[part] ?? text.length;
  const pager = (status: boolean) =>
    parts > 1 && (
      <div className="filters">
        {/* the part's place is said once, above the text (the second pager has no status of its own) */}
        <span className="muted small" role={status ? "status" : undefined}>
          Part {part} of {parts} (characters {num(from + 1)} to {num(to)} of {num(text.length)})
        </span>
        {part > 1 && (
          <button type="button" onClick={() => go(part - 1)}>
            Previous
          </button>
        )}
        {part < parts && (
          <button type="button" onClick={() => go(part + 1)}>
            Next
          </button>
        )}
      </div>
    );
  return (
    <div className="unit-text" ref={top}>
      {/* the pager says what the "text continues" note would */}
      <Caveats caveats={res.data.caveats.filter((c) => c.code !== "ocr_text" && c.code !== "truncated")} />
      {cut && (
        <p className="unofficial-note small">
          Only the first {num(text.length)} characters of this section can be read here; the rest is not shown.
        </p>
      )}
      {pager(true)}
      <OcrText text={text.slice(from, to)} />
      {pager(false)}
    </div>
  );
}
