// Small renderers shared by the query screens.
import { useState, useRef, Fragment } from "react";
import { Link } from "react-router";
import { councilMark, mcCased, specialSessionOf, specialSessionWords } from "../format.ts";

/** The words of a filter marked in a heading, case apart ("Medical Marijuana" for "marijuana"); the text alone when
 * no word is given or none is in it. A mark is the same highlight a search hit gets. */
export function Marked({ text, words }: { text: string; words: string[] }) {
  const terms = words.map((w) => w.trim()).filter(Boolean);
  if (!terms.length) return <>{text}</>;
  const re = new RegExp(`(${terms.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "gi");
  const parts = text.split(re);
  if (parts.length === 1) return <>{text}</>;
  return (
    <>
      {parts.map((part, i) =>
        i % 2 === 1 ? <mark key={i}>{part}</mark> : part ? <Fragment key={i}>{part}</Fragment> : null,
      )}
    </>
  );
}

/** A search snippet: FTS marks hits as [word]; shown as <mark>, everything else as plain text. A section found by
 * its citation, not its words, has none. */
export function Snippet({ text }: { text: string | null | undefined }) {
  if (!text) return null;
  const parts = text
    .trim()
    .replace(/\s*\n+\s*/g, " ")
    .split(/(\[[^\]]+\])/g);
  return (
    <span className="snippet">
      {parts.map((p, i) => (p.startsWith("[") && p.endsWith("]") ? <mark key={i}>{p.slice(1, -1)}</mark> : p))}
    </span>
  );
}

/** "Laws 1997, ch. 1 (SB1009), § 143" */
export function actLabel(a: {
  year: number;
  chapter?: string | null;
  bill?: string | null;
  act_section?: string | null;
  act_kind?: string | null;
  kind?: string | null;
  /** a special session's act is named with its session: Laws 1980, ch. 8 is a regular session's act too */
  session_slug?: string | null;
}) {
  const section = a.act_section ? `, § ${a.act_section}` : "";
  // "SB1001" reads "SB 1001", as a bill's own page and the votes name it
  const bill = a.bill ? ` (${a.bill.replace(/^([A-Z]+)(\d)/, "$1 $2")})` : "";
  // a measure or resolution is filed under the index's key, not a chapter: "PROP-202", "BALLOT-304-305" (its pages
  // in the volume), "MEASURE-1", "HCR-3"; the reader gets the thing's name
  const key = /^([A-Z]+)-(.+)$/.exec(a.chapter ?? "");
  if (key) {
    const [, pre, rest] = key;
    if (pre === "PROP") return `Proposition ${rest}, in the ${a.year} Session Laws${section}`;
    if (pre === "BALLOT")
      return `Ballot measure at pages ${rest.replace("-", "–")} of the ${a.year} Session Laws${bill}${section}`;
    if (pre === "MEASURE") return `Measure ${rest}, in the ${a.year} Session Laws${bill}${section}`;
    const words = RESOLUTIONS[pre];
    // the bill is the resolution itself ("HCR3"); name it only where it differs
    if (words) return `${words} ${rest} (${a.year})${a.bill && a.bill !== pre + rest ? bill : ""}${section}`;
  }
  const kind = a.act_kind ?? a.kind;
  const sp = specialSessionOf(a.session_slug);
  const head = `${kind && kind !== "act" ? `${a.year} ${kind}` : `Laws ${a.year}`}${sp ? `, ${sp}` : ""}`;
  return [a.chapter ? `${head}, ch. ${a.chapter}` : head, bill, section].join("");
}

/** The index's key for a resolution or measure, as a table's chapter column shows it: "HCR 3", "Prop. 202",
 * "pp. 304–305" (a ballot measure keyed by its pages), "Measure 1". Null for a chapter number. */
export function actKeyLabel(chapter: string | null | undefined) {
  const key = /^([A-Z]+)-(.+)$/.exec(chapter ?? "");
  if (!key) return null;
  const [, pre, rest] = key;
  if (pre === "PROP") return `Prop. ${rest}`;
  if (pre === "BALLOT") return `pp. ${rest.replace("-", "–")}`;
  if (pre === "MEASURE") return `Measure ${rest}`;
  return RESOLUTIONS[pre] ? `${pre} ${rest}` : chapter;
}

/** A server sentence's "Laws 2017, ch. PROP-205" or "Laws 1984, ch. SCR-1001" with the measure or resolution named,
 * as the history's rows name them: "Proposition 205 (Laws 2017)", "Senate Concurrent Resolution 1001 (1984)"; and its
 * "Laws 1968, 4th S.S., ch. 6" with the session written out, as the rows' labels do ("Laws 1968, 4th Special Session,
 * ch. 6"). */
export const keyedLawsWords = (text: string) =>
  specialSessionWords(text).replace(
    /\bLaws (\d{4}), ch\. ([A-Z]+)-([\w.-]+)/g,
    (whole, year: string, pre: string, rest: string) =>
      pre === "PROP"
        ? `Proposition ${rest} (Laws ${year})`
        : RESOLUTIONS[pre]
          ? `${RESOLUTIONS[pre]} ${rest} (${year})`
          : whole,
  );

const RESOLUTIONS: Record<string, string> = {
  HR: "House Resolution",
  HCR: "House Concurrent Resolution",
  HJR: "House Joint Resolution",
  HM: "House Memorial",
  HCM: "House Concurrent Memorial",
  HJM: "House Joint Memorial",
  SR: "Senate Resolution",
  SCR: "Senate Concurrent Resolution",
  SJR: "Senate Joint Resolution",
  SM: "Senate Memorial",
  SCM: "Senate Concurrent Memorial",
  SJM: "Senate Joint Memorial",
};

type ActRef = { year: number; session_slug?: string | null; chapter?: string | null; bill?: string | null };

/** An act's page: by session slug when known (a year can hold several sessions, each numbering its chapters from 1). */
export function actHref(a: ActRef) {
  const session = encodeURIComponent(a.session_slug ?? String(a.year));
  if (a.chapter) return `/acts/${session}/${encodeURIComponent(a.chapter)}`;
  return a.bill ? `/acts/${session}?bill=${encodeURIComponent(a.bill)}` : `/acts/${session}`;
}

/** The words a title keeps in lower case after its first: "State of the State Address", "Message of the Governor". */
const QUIET_SMALL = new Set(["a", "an", "and", "as", "at", "by", "for", "in", "of", "on", "or", "the", "to"]);

/** A governor's message's title as the page prints it, or "Governor's message" where the printed heading runs
 * over several lines and only its first was kept ("MESSAGE", "GOVERNOR'S MESSAGE TO THE"). */
export function messageTitle(t: string | null | undefined) {
  const words = (t ?? "").trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length || (words.length === 1 && words[0] === "message") || QUIET_SMALL.has(words[words.length - 1]))
    return "Governor's message";
  return quiet(t);
}

/** Title-case a SHOUTED subject or title line from the Session Laws: "STATE OF THE STATE ADDRESS" → "State of the
 * State Address". A word after a colon, semicolon or an opening bracket starts a part of its own, so it is capitalised
 * whatever it is ("Day of Racial Healing; Observed"). */
export const quiet = (s: string | null | undefined) =>
  s
    ? // a Scots surname keeps its inner capital: "ERNEST W. McFARLAND" is Ernest W. McFarland
      mcCased(
        s.toLowerCase().replace(/(^|[\s(-])([a-z]+)/g, (_, p: string, w: string, at: number, whole: string) => {
          const first = at === 0 || /[:;(]\s*$/.test(whole.slice(0, at + p.length));
          return p + (!first && QUIET_SMALL.has(w) ? w : w.charAt(0).toUpperCase() + w.slice(1));
        }),
      )
    : "";

const OCR_TOKEN = /(~~[\s\S]+?~~|\+\+[\s\S]+?\+\+|<!--\s*[\s\S]*?\s*-->)/g;

/** Where each part of a long marked OCR text starts: a part ends at the first point at or after `page` characters
 * from its start that is outside every ~~struck~~, ++added++ and <!-- page --> span, as the whole text pairs its
 * marks. A part cut inside a span would pair its marks the wrong way round (the bill's additions plain, the words
 * between them marked added); so a part may run past `page` to close a span. The cuts depend on the text alone, so
 * part N is the same however it is reached, and a shared link opens the text its sender saw. */
export function partStarts(text: string, page: number): number[] {
  if (!(page > 0)) return [0];
  const spans = [...text.matchAll(OCR_TOKEN)].map((m) => [m.index ?? 0, (m.index ?? 0) + m[0].length] as const);
  const inSpan = (p: number) => spans.some(([a, b]) => a < p && p < b);
  const starts = [0];
  let k = 0;
  for (let at = page; at < text.length;) {
    while (k < spans.length && spans[k][1] <= at) k++;
    // inside a span: the part runs on to its end
    let cut = k < spans.length && spans[k][0] < at ? spans[k][1] : at;
    // then on to the next space within a short way, so a word is not split, where that space is outside every span
    const space = text.slice(cut, cut + WORD_WINDOW).search(/\s/);
    if (space > 0 && !inSpan(cut + space)) cut += space;
    if (cut >= text.length) break;
    starts.push(cut);
    at = cut + page;
  }
  return starts;
}

/** How far a part's cut may move on to reach a space, so a word is not split across parts. */
const WORD_WINDOW = 200;

/** Session-law OCR text: ~~struck~~ and ++added++ marked, page markers as labels, paragraphs kept. */
/** A letter's printed lines rejoined where a sentence runs on: a line break before a lower-case word is the page's
 * width, not the writer's. A break before a capital, a number or a blank line stays. A bar standing alone is the
 * OCR's "I". */
export const reflowed = (t: string) =>
  t
    .replace(/([^\n])\n(?=[a-z])/g, "$1 ")
    // the OCR reads a letter's "I" as a bar: "| stood before the legislature"
    .replace(/(^|[\s"“])\|(?=[\s'’])/gm, "$1I")
    // and as a one, before a verb only the pronoun takes: "1 would like", "1 stood"
    .replace(
      /(^|[\s"“])1(?= (?:am|was|have|had|would|will|can|cannot|could|do|did|must|want|wanted|ask|urge|believe|know|think|hope|thank|stood|spoke|signed|vetoed|proposed|delivered|look|look forward|appreciate)\b)/gm,
      "$1I",
    );

export function OcrText({ text, reflow = false }: { text: string; reflow?: boolean }) {
  const body = text.replace(/^#{1,6} /gm, "");
  const parts = (reflow ? reflowed(body) : body).split(OCR_TOKEN);
  return (
    <div className="ocr">
      {parts.map((p, i) => {
        if (p.startsWith("~~") && p.endsWith("~~"))
          return (
            <del key={i} title="struck by the bill">
              {p.slice(2, -2)}
            </del>
          );
        if (p.startsWith("++") && p.endsWith("++"))
          return (
            <ins key={i} title="added by the bill">
              {p.slice(2, -2)}
            </ins>
          );
        if (p.startsWith("<!--"))
          return (
            <span key={i} className="page-mark">
              {p
                .replace(/<!--\s*|\s*-->/g, "")
                .replace(/^.*\/|^.*\s(?=p\d+$)/, "")
                .replace(/^p0*(\d+)$/, "page $1")}
            </span>
          );
        return <span key={i}>{p}</span>;
      })}
    </div>
  );
}

export function SectionLink({ section, children }: { section: string; children?: React.ReactNode }) {
  // a section number is one word: "§ 41-2501" never breaks at its space or hyphen in a narrow column
  return (
    <Link className="nowrap" to={`/ars/${encodeURIComponent(section)}`}>
      {children ?? section}
    </Link>
  );
}

/** 20100827210954 → 2010-08-27 */
const CAPTURED = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });
/** A Wayback capture's timestamp ("20260118020049") as a reader writes the day: "Jan 18, 2026". */
export const waybackDate = (ts: string | null | undefined) =>
  ts && /^\d{8}/.test(ts) ? CAPTURED.format(new Date(`${ts.slice(0, 4)}-${ts.slice(4, 6)}-${ts.slice(6, 8)}`)) : null;

/** A citation string the reader can copy. The button says what it did, in a live region as well as on its face;
 * where the clipboard is not available (an insecure page, a browser that asks), the citation is selected instead so
 * the reader can copy it with the keyboard. */
export function Citation({ text }: { text: string }) {
  const [state, setState] = useState<"idle" | "copied" | "selected">("idle");
  const code = useRef<HTMLElement>(null);
  const select = () => {
    const el = code.current;
    if (!el) return;
    const range = document.createRange();
    range.selectNodeContents(el);
    const sel = window.getSelection();
    sel?.removeAllRanges();
    sel?.addRange(range);
  };
  const copy = async () => {
    try {
      if (!navigator.clipboard) throw new Error("no clipboard");
      await navigator.clipboard.writeText(text);
      setState("copied");
    } catch {
      select();
      setState("selected");
    }
    setTimeout(() => setState("idle"), 2500);
  };
  return (
    <div className="citation">
      <code ref={code}>{text}</code>
      <button className="link" aria-label="Copy the citation" onClick={() => void copy()}>
        {state === "copied" ? "Copied" : state === "selected" ? "Selected" : "Copy"}
      </button>
      <span className="sr-only" role="status">
        {state === "copied"
          ? "The citation is on the clipboard."
          : state === "selected"
            ? "The citation is selected; copy it with the keyboard."
            : ""}
      </span>
    </div>
  );
}

// subsection labels in ARS text: A. then 1. then (a) then (i)
const SUB = /^(\(?(?:[A-Z]|\d{1,3}|[a-z]{1,4})[.)])\s+([\s\S]*)$/;
const ROMAN = /^\((?:i{1,3}|iv|v|vi{1,3}|ix|x|xi{1,3})\)$/;
const ROMAN_BEFORE: Record<string, string> = { "(i)": "", "(v)": "(iv)", "(x)": "(ix)" };

/** A label's depth. "(i)", "(v)" and "(x)" are letters unless they open or continue a run of roman numerals. */
export function depth(label: string, prev: { level: number; label: string } | null): number {
  if (/^[A-Z]\.$/.test(label)) return 0;
  if (/^\d{1,3}\.$/.test(label)) return 1;
  if (ROMAN.test(label)) {
    if (!(label in ROMAN_BEFORE)) return 3;
    const continues = prev?.level === 3 && (ROMAN_BEFORE[label] === "" || prev.label === ROMAN_BEFORE[label]);
    const opens = label === "(i)" && prev?.level === 2 && prev.label !== "(h)";
    if (continues || opens) return 3;
  }
  return /^\([a-z]+\)$/.test(label) ? 2 : 0;
}

/** A section's compiled text: the "# number. heading" line is dropped (the page shows it), and subsection labels
 * hang in the margin at their depth, as the printed statutes set them. */
const NUM = String.raw`\d{1,2}[A-Z]?-\d{3,4}(?:\.\d{1,2})?`;
// "section 13-4521", "sections 13-4501, 13-4517 and 13-4518", "§ 36-501"; and "title 36, chapter 5", "title 14",
// but not a federal one ("title 42, United States Code", "title 26 of the United States Code")
const CITE = new RegExp(
  String.raw`(\bsections?|§§?)(\s+)(${NUM}(?:(?:,\s*(?:and\s+|or\s+)?|\s+(?:and|or|through)\s+)${NUM})*)|\b(title)\s+(\d{1,2})(?:,\s+(chapter)\s+(\d{1,2}(?:\.\d)?[A-Z]?))?\b(?!\.\d)(?!(?:\s+or\s+\d{1,2})?(?:,?\s+chapter\s+[\d.]+[A-Z]?)?(?:,?\s+section\s+[\d.]+)?,?\s+(?:of\s+the\s+)?(?:United\s+States\s+Code|U\.\s?S\.\s?C|Code\s+of\s+Federal))`,
  "gi",
);
const ONE = new RegExp(NUM, "g");

/** Statute text with each section it cites linked to that section, and each title (and chapter) to its contents;
 * a number keeps its hyphen on one line. */
export function lawText(text: string): React.ReactNode[] {
  const out: React.ReactNode[] = [];
  let at = 0;
  for (const m of text.matchAll(CITE)) {
    const start = m.index ?? 0;
    out.push(text.slice(at, start));
    if (m[1]) {
      out.push(m[1] + m[2]);
      let i = 0;
      for (const n of m[3].matchAll(ONE)) {
        out.push(m[3].slice(i, n.index));
        out.push(
          <Link key={`${start}-${n.index}`} className="cite" to={`/ars/${encodeURIComponent(n[0])}`}>
            {n[0]}
          </Link>,
        );
        i = (n.index ?? 0) + n[0].length;
      }
      out.push(m[3].slice(i));
    } else {
      const hash = m[7] ? `#chapter-${m[7]}` : "";
      out.push(
        <Link key={start} className="cite" to={`/titles/${m[5]}${hash}`}>
          {m[0]}
        </Link>,
      );
    }
    at = start + m[0].length;
  }
  out.push(text.slice(at));
  return out.filter((x) => x !== "");
}

export function SectionBody({ body }: { body: string }) {
  const paras = body
    .replace(/^# .*\n+/, "")
    .split(/\n{2,}/)
    .filter((p) => p.trim());
  const parsed: (RegExpExecArray | null)[] = paras.map((p) => SUB.exec(p.trim()));
  const levels: number[] = [];
  let prev: { level: number; label: string } | null = null;
  for (const m of parsed) {
    levels.push(m ? depth(m[1], prev) : 0);
    if (m) prev = { level: levels[levels.length - 1], label: m[1] };
  }
  return (
    <div className="statute">
      {paras.map((p, i) => {
        const m = parsed[i];
        if (!m) return <p key={i}>{lawText(p)}</p>;
        const level = levels[i];
        return (
          <p key={i} className={`sub lvl${level}`}>
            <span className="lbl">{m[1]}</span>
            <span>{lawText(m[2])}</span>
          </p>
        );
      })}
    </div>
  );
}

/** A staff summary's text without the web page's own pointers ("Click here for the Governor's veto letter."), which
 * point at nothing here. */
export const summaryText = (t: string) => t.replace(/\s*Click here (?:for|to) [^.]*\.?/gi, "").trim();

/** A clause a reviewer wrote in place of the act's words: a date and the review row it came from. */
export const reviewerClause = (clause: string) => /\(review row \d+\)\s*$/.test(clause);

/** A note without the reviewers' row number it ends on ("…; review row 1370"), which points at nothing a reader has. */
export const withoutReviewRow = (t: string) => t.replace(/(?:;\s*|\s*\()review row \d+\)?\s*$/, "");

/** The clause behind a section's own effective date: the act's sentence, quoted as law, or Legislative Council's
 * table mark in words. With `fold`, the act's sentence sits behind a disclosure (a table of a hundred rows may repeat
 * one sentence); the Council's words always show. */
export function ClauseNote({
  clause,
  fold = false,
  short = false,
}: {
  clause: string | null | undefined;
  fold?: boolean;
  /** the row's date is the act's own, so the mark only names its source; its words wait in the tooltip */
  short?: boolean;
}) {
  // a date a human reviewer set ("from and after 1986-04-14 (review row 125)") is not the act's sentence: the row's
  // date already says it, so nothing is quoted as law
  if (!clause || reviewerClause(clause)) return null;
  const words = councilMark(clause);
  if (words) {
    return (
      <div className="muted small clause-mark" title={short ? words : clause}>
        {short ? "per Legislative Council's table" : words}
        {/* the short form's words wait in the tooltip for a mouse; a screen reader hears them here */}
        {short && <span className="sr-only">: {words}</span>}
      </div>
    );
  }
  if (!fold) return <blockquote className="clause small">{clause}</blockquote>;
  return (
    <details className="small clause-fold">
      <summary>in the act's words</summary>
      <blockquote className="clause small">{clause}</blockquote>
    </details>
  );
}
