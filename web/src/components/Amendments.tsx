// The amendments azleg.gov posted as adopted for a bill (get_amendments, 1997 on): a committee's or a floor
// amendment, whether it struck everything after the enacting clause, the sections it names and its text. Each is
// named from its own heading ("COMMITTEE ON APPROPRIATIONS", "BIGGS FLOOR AMENDMENT"), since the file's code is only a
// clue ("DG" is a sponsor's initials, "RUL.WPD" a suffix). Adopted is not enacted.
import { WebLink } from "./WebLink.tsx";
import { Fragment, useState } from "react";
import { Link } from "react-router";
import { useTool } from "../api.ts";
import { mcCased, num, sessionName, voteDate } from "../format.ts";
import { billHref } from "./BillVersions.tsx";
import { Caveats } from "./Envelope.tsx";
import { Failed } from "./Failed.tsx";
import { Skeleton } from "./Skeleton.tsx";
import { actHref } from "./Text.tsx";
import { billLabel } from "./Votes.tsx";

export type Amendment = {
  session_slug: string;
  year: number;
  bill: string;
  act_id: number | null;
  chamber: "house" | "senate" | string | null;
  /** the code in the file's name: a committee ("APPROP"), a floor amendment ("F1-BIGGS") or a sponsor ("DG") */
  committee: string | null;
  /** the committee as a heading prints it ("Natural Resources, Energy & Water"), where the index read one */
  committee_name?: string | null;
  floor_sponsor: string | null;
  /** the floor sponsor's persons key, where the index settled who it is */
  floor_sponsor_person_id?: string | null;
  strike_everything: boolean;
  /** "adopted", or "proposed" for one offered that azleg.gov does not post as adopted (held since main f803f17) */
  status?: "adopted" | "proposed" | string | null;
  cites: string[];
  chars: number;
  text?: string | null;
  file: string;
  source_url: string | null;
};

/** azleg.gov posted adopted amendments from the 43rd Legislature (1997) on. */
export function hasAmendments(session: string) {
  if (/^\d{4}$/.test(session)) return Number(session) >= 1997;
  return Number(/^(\d+)/.exec(session)?.[1]) >= 43;
}

const SMALL = new Set(["and", "of", "the", "on", "for", "to", "in", "&"]);

/** "TRANSPORTATION AND INFRASTRUCTURE" → "Transportation and Infrastructure"; a word already mixed-case is kept. */
export function titleCase(s: string) {
  // a Scots surname keeps its inner capital, whether the file printed MCCOMISH or Mccomish
  return mcCased(
    s
      .split(/\s+/)
      .filter(Boolean)
      .map((w, i) => {
        if (!/^[A-Z0-9&'.,:;-]+$/.test(w)) return w;
        const l = w.toLowerCase();
        return i > 0 && SMALL.has(l) ? l : l.charAt(0).toUpperCase() + l.slice(1);
      })
      .join(" "),
  );
}

export type AmendmentHead = {
  committee: string | null;
  sponsor: string | null;
  /** the member a proposed amendment's foot names ("Proposed by Senator Bundgaard"), where no floor heading does */
  proposedBy?: string | null;
  chamber: string | null;
  /** what the amendment is to: "the Senate engrossed bill", "the printed bill", "the Appropriations Committee amendment" */
  reference: string | null;
  /** the staff's explanation (2024 on), one entry per bullet */
  explanation: string[];
  /** where the amendment's own text begins */
  bodyAt: number;
};

// the newer files print each line's number at its start ("1 Strike everything …")
/** The header's legislature line with the committee (or sponsor) printed in it, before the session's name. */
const LEG_LINE =
  /(?:Forty|Fifty|Sixty)-\w+ Legislature (.+?) (?:First|Second|Third|Fourth|Fifth|Sixth|Seventh|Eighth|Ninth|Tenth) (?:Regular|Special) Session/;

/** Where a code's committee was renamed, its name by the session's year and the chamber. */
type ByEra = (year: number | undefined, chamber: "house" | "senate" | null) => string;

// The codes the headers and file names carry for a committee where they do not print its name ("Forty-fifth
// Legislature WM First Regular Session"). The Legislature's own list (azleg.gov/faq/abbreviations, 2016) gives the
// conference committees and "Jud"; it names no other committee, so the rest were read from the files that print both
// the code and the committee's full heading (scratchpad amend_codes.mts over all 23,394 amendments: every code below
// pairs with its name in at least eight files, most in hundreds). Four codes named different committees in different
// years; those follow the year and chamber the files show. A code not here is left to "filed as".
const COMMITTEE_CODES: Record<string, string | ByEra> = {
  // azleg.gov's list
  FCC: "Free Conference",
  SCC: "Simple Conference",
  JUD: "Judiciary",
  // the files' own headings
  APP: "Appropriations",
  APPROP: "Appropriations",
  APPROPS: "Appropriations",
  CANR: "Commerce, Agriculture and Natural Resources",
  CED: "Commerce and Economic Development",
  COM: "Commerce", // azleg.gov's list has COM as "Committee" in a bill's history; in an amendment's file it pairs with Commerce (260 files)
  ED: (y, ch) =>
    y === 2005
      ? "K-12 Education"
      : y === 2008 && ch === "house"
        ? "Education (K-12)"
        : y === 2009 && ch === "senate"
          ? "Education Accountability and Reform"
          : "Education",
  EDUC: "Education",
  ELECT: "Elections",
  ENV: "Environment",
  FII: "Financial Institutions and Insurance",
  FIN: "Finance",
  FS: "Family Services",
  GES: "Government and Environmental Stewardship",
  GHE: "Government and Higher Education",
  GOV: (y, ch) =>
    (y === 1998 || y === 1999) && ch === "house"
      ? "Government Operations"
      : y === 2009 && ch === "senate"
        ? "Government Institutions"
        : y === 2012 && ch === "senate"
          ? "Government Reform"
          : "Government",
  HED: "Higher Education",
  HHS: "Health and Human Services",
  HS: "Human Services",
  INS: "Insurance",
  MAPS: (y, ch) =>
    (y ?? 0) >= 2023 && ch === "senate"
      ? "Military Affairs, Public Safety and Border Security"
      : "Military Affairs and Public Safety",
  NRAE: "Natural Resources, Agriculture and Environment",
  NRRA: "Natural Resources and Rural Affairs",
  RGO: "Retirement and Government Operations",
  RUL: "Rules",
  RULES: "Rules",
  TI: (y) =>
    (y ?? 0) >= 2011 && (y ?? 0) <= 2014 ? "Technology and Infrastructure" : "Transportation and Infrastructure",
  TRANS: "Transportation",
  WM: "Ways and Means",
};

/** What a header or file code stands for, or null for a code the table does not know. */
export function codeName(code: string, year?: number, chamber: "house" | "senate" | null = null): string | null {
  const v = COMMITTEE_CODES[code.toUpperCase()];
  return v == null ? null : typeof v === "string" ? v : v(year, chamber);
}

/** A committee's name as a header prints it, or null: a code is looked up, and a short word that is not a known code
 * ("GRGFA"), the words "PROPOSED AMENDMENT", a bare dash, a bill number or a code with figures are not names. */
export function committeeName(raw: string, year?: number, chamber: "house" | "senate" | null = null): string | null {
  // a corrected print or a rereferral says so before the name ("- C O R R E C T E D - Transportation",
  // "*** on Rereferral *** Banking, Insurance and Elections")
  const t = raw
    .replace(/\s+/g, " ")
    .trim()
    .replace(/^(?:[-*]+ ?)?(?:C ?O ?R ?R ?E ?C ?T ?E ?D|on Rereferral)(?: ?[-*]+)? /i, "");
  if (!t || t.length >= 60 || /[\d#]/.test(t.replace(/K-12/g, "")) || /\b(?:proposed|amendments?)\b/i.test(t))
    return null;
  if (/^[A-Za-z&]+$/.test(t)) return codeName(t, year, chamber) ?? (t.length >= 6 ? t : null);
  return /[A-Za-z]/.test(t) ? t : null;
}

/** A committee the legislature line names in one word; any other single mixed-case word there is a surname. */
const ONE_WORD_COMMITTEE =
  /^(?:Appropriations?|Judiciary|Gover[a-z]*ment|GovOp|Finance|Education|Commerce|Health|Transportation|Elections|Insurance|Technology|Federalism|Rules|Environment|Energy|Agriculture|Veterans|Ethics|Retirement)$/i;

/** The words between the session's name and the chamber's "AMENDMENTS TO" line: the committee, where one is printed. */
const AFTER_SESSION =
  /(?:First|Second|Third|Fourth|Fifth|Sixth|Seventh|Eighth|Ninth|Tenth) (?:Regular|Special) Session ([^()]+?) (?:HOUSE OF REPRESENTATIVES|SENATE) AMENDMENTS TO/;

const BODY_START =
  /(?:^|\n)\s*(?:\d{1,3} )?(?=Strike\s+everything\s+after\s+the\s+(?:enacting|resolving)\s+clause|Page \d+|Line \d+|Lines \d+|Between lines)/;

/** The heading read from the text's start: the lines before the amendment's first instruction, whitespace collapsed. */
export function amendmentHead(text: string, year?: number): AmendmentHead {
  const start = BODY_START.exec(text);
  const bodyAt = start ? start.index + start[0].length : Math.min(text.length, 1500);
  const head = text.slice(0, bodyAt).replace(/\s+/g, " ");
  const chamberWord = /(HOUSE OF REPRESENTATIVES|SENATE) AMENDMENTS TO/.exec(head)?.[1] ?? null;
  const chamber = chamberWord === "SENATE" ? "senate" : chamberWord ? "house" : null;
  let committee = /COMMITTEE ON (.+?) (?:HOUSE OF REPRESENTATIVES|SENATE) AMENDMENTS/.exec(head)?.[1] ?? null;
  let sponsor =
    /(?:^|[^A-Za-z.])((?:[A-Z][A-Z'.-]*)(?: [A-Z][A-Z'.-]*)*) FLOOR AMENDMENT(?! EXPLANATION)/.exec(head)?.[1] ?? null;
  // a proposed amendment's header prints its committee (or its sponsor and number) between the legislature and the
  // session: "Forty-fourth Legislature Family Services Second Regular Session", "Forty-sixth Legislature LOPEZ #3 First
  // Regular Session"; a bare dash, a bill number or a code with figures is not a name
  if (!committee && !sponsor) {
    const between = LEG_LINE.exec(head)?.[1]?.trim() ?? "";
    const numbered = /^([A-Z][A-Z'.-]+(?: [A-Z][A-Z'.-]+)*)\s*#\s*\d+$/.exec(between);
    if (numbered) sponsor = numbered[1];
    // one word there that is neither a code nor a committee's name is the member who offered it ("Forty-eighth
    // Legislature McClure Second Regular Session"; the file is F1-MCCLURE)
    else if (
      /^[A-Z][a-z]+(?:[A-Z][a-z]+|-[A-Z][a-z]+)?$/.test(between) &&
      !codeName(between) &&
      !ONE_WORD_COMMITTEE.test(between)
    )
      sponsor = between;
    else committee = committeeName(between, year, chamber);
  }
  // the 1997-2000 files print the committee on its own line after the session ("First Regular Session GOVERNMENT
  // REFORM SENATE AMENDMENTS TO H.B. 2005"); a Rules committee report names itself ("Your Committee on Rules reports")
  if (!committee && !sponsor) {
    const after = AFTER_SESSION.exec(head)?.[1] ?? /Your Committee on (.+?) reports/.exec(head)?.[1] ?? "";
    committee = committeeName(after, year, chamber);
  }
  // the 1997 files sign off after the body ("3/21/97 … Proposed by Senator Bundgaard"), so the whole text is read
  const proposedBy =
    /Proposed by (?:Senator|Representative|Sen\.|Rep\.) ([A-Z][A-Za-z'.-]+(?: [A-Z][A-Za-z'.-]+)*)/.exec(
      text.replace(/\s+/g, " "),
    )?.[1] ?? null;
  // a reference to a draft can carry its drafting stamp ("proposed Griffin S/E amendment dated: 2/10/23; 2:57 PM"):
  // the stamp is the draft's version, not its name, and the row gives the amendment's own date
  const ref =
    /\(Reference to (.+?)\)/
      .exec(head)?.[1]
      ?.replace(/\s+dated:?\s+\d{1,2}\/\d{1,2}\/\d{2,4}\b.*$/i, "")
      .trim() || null;
  const explanation: string[] = [];
  const ex = /AMENDMENT EXPLANATION (.+?)(?= - \d+ - | (?:Forty|Fifty|Sixty)-\w+ Legislature|$)/.exec(head);
  if (ex) {
    for (const b of ex[1].split(/\s*•\s*/)) {
      const t = b.trim();
      if (t) explanation.push(t);
    }
  }
  return {
    committee: committee ? titleCase(committee) : null,
    sponsor: sponsor ? titleCase(sponsor) : null,
    proposedBy: proposedBy ? titleCase(proposedBy) : null,
    chamber,
    reference: ref ? (/^the /i.test(ref) ? titleCase(ref) : `the ${titleCase(ref)}`) : null,
    explanation,
    bodyAt,
  };
}

/** The day the drafting stamp at the text's foot gives ("3/10/97", "2/7/00"), as an ISO day, where one is printed in
 * the session's year or the next; the body's own dates (an effective date, a deadline) are not read. */
export function amendmentDate(text: string | null | undefined, year: number): string | null {
  if (!text) return null;
  let found: string | null = null;
  for (const m of text.slice(-600).matchAll(/\b(\d{1,2})\/(\d{1,2})\/(\d{4}|\d{2})\b/g)) {
    const y = m[3].length === 4 ? Number(m[3]) : Number(m[3]) + (Number(m[3]) < 50 ? 2000 : 1900);
    const mo = Number(m[1]);
    const d = Number(m[2]);
    if (y - year > 1 || y - year < 0 || mo < 1 || mo > 12 || d < 1 || d > 31) continue;
    found = `${y}-${String(mo).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
  }
  return found;
}

const CHAMBER: Record<string, string> = { house: "House", senate: "Senate" };

/** "Senate Appropriations committee amendment", "House floor amendment by Biggs", "strike-everything" first where
 * it struck everything. Without the text, the file's code stands in, as printed. */
export function amendmentWords(a: Amendment, head: AmendmentHead | null) {
  const chamber = CHAMBER[head?.chamber ?? a.chamber ?? ""] ?? "";
  const strike = a.strike_everything ? "strike-everything " : "";
  // a proposed amendment was offered in a committee, not adopted by it
  const proposed = a.status === "proposed";
  if (head?.committee)
    return proposed
      ? `${chamber} ${strike}amendment proposed in the ${head.committee} committee`.trim()
      : `${chamber} ${head.committee} committee ${strike}amendment`.trim();
  if (head?.sponsor || a.floor_sponsor)
    return `${chamber} ${strike}floor amendment by ${head?.sponsor ?? titleCase(a.floor_sponsor!)}`.trim();
  if (head?.proposedBy) return `${chamber} ${strike}amendment proposed by ${head.proposedBy}`.trim();
  const floor = /^F\d-(.+)$/.exec(a.committee ?? "");
  if (floor) return `${chamber} ${strike}floor amendment by ${titleCase(floor[1])}`.trim();
  // the file's own code ("RUL.WPD", "148.FIN", "FCC"), where the table knows one of its letter groups; a bare
  // two-letter code ("WM" on a file whose foot says "2335wm") can be a drafter's mark, so two letters count only in
  // the Senate's "148.FIN" form or before an extension
  // the committee as a heading prints it, where the index read one; else a committee the heading names in full
  // where the session had no code ("Artificial Intelligence & Innovation",
  // "HEALTH  HUMAN SERVICES"): its name as printed, in title case where printed in capitals
  const full =
    a.committee_name ??
    (a.committee && /[A-Za-z]{2,} +[A-Za-z&]/.test(a.committee) ? committeeName(a.committee, a.year) : null);
  if (full) {
    const name = titleCase(full.replace(/\s+/g, " "));
    return proposed
      ? `${chamber} ${strike}amendment proposed in the ${name} committee`.trim()
      : `${chamber} ${name} committee ${strike}amendment`.trim();
  }
  const file = a.committee ?? "";
  const code = file.replace(/\.\w+$/, "");
  const ch = (head?.chamber ?? a.chamber) as "house" | "senate" | null;
  const dotted = /^\d+\.[A-Za-z&]+$|^[A-Za-z&]+\.\w+$/.test(file);
  const named = file
    .match(/[A-Za-z&]+/g)
    ?.reduce<string | null>((n, w) => n ?? (w.length <= 2 && !dotted ? null : codeName(w, a.year, ch)), null);
  if (named)
    return proposed
      ? `${chamber} ${strike}amendment proposed in the ${named} committee`.trim()
      : `${chamber} ${named} committee ${strike}amendment`.trim();
  if (code) return `${chamber} ${strike}amendment filed as ${code}`.trim();
  return `${chamber} ${strike}amendment`.trim();
}

/** A line that opens a part of the text: a section ("Sec. 2.", "Section 1."), a statute's number and heading
 * ("28-101. Definitions"), a subsection or paragraph label ("A.", "1.", "(a)"), or a drafting instruction. */
const OPENS =
  /^(?:"?(?:Sec(?:tion)?\.? (?:AUTONUM )?\d+[A-Z]?\.|\d{1,2}[A-Z]?-\d+(?:\.\d+)?(?: \d{1,2}[A-Z]?-\d+(?:\.\d+)?)? ?\.|[A-Z]\.|\d{1,3}\.|\([a-z]{1,3}\)|\([ivx]+\)|START_STATUTE)|Renumber |Reletter |Amend title|Strike everything|Page \d|Line \d|Lines \d|Between lines)/;

const PAGE_MARK = /^(?:-\s*\d+\s*-|(?:House|Senate) Amendments to [HS]\.?\s?[A-Z]{1,3}\.?\s?\d+)$/i;

/** The amendment's own text in paragraphs: the line numbers the print carries ("1", "2") dropped, hard-wrapped lines
 * run together, a blank line or a line that opens a part a new paragraph, the 1999 pages' "++" heading marks a break. */
export function amendmentParagraphs(text: string, from = 0) {
  const out: string[] = [];
  let cur = "";
  const flush = () => {
    const t = cur.replace(/\s+/g, " ").trim();
    if (t) out.push(t);
    cur = "";
  };
  const lines = text
    .slice(from)
    .replaceAll("\r", "")
    .replaceAll("++", "\n\n")
    .split("\n")
    .map((l) => l.trim());
  // the newer files (2024 on) print each line's number at its start ("4 25-419. Therapeutic intervention"); where
  // most lines carry one, it is dropped
  const body = lines.filter(Boolean);
  const numbered = body.filter((l) => /^\d{1,3} \S/.test(l)).length >= body.length * 0.4;
  for (const raw of lines) {
    const l = numbered ? raw.replace(/^\d{1,3} (?=\S)/, "") : raw;
    if (!l) {
      flush();
      continue;
    }
    // the print's line numbers and each page's running head and number
    if (/^\d{1,3}$/.test(l) || PAGE_MARK.test(l)) continue;
    if (OPENS.test(l)) flush();
    cur += (cur ? " " : "") + l;
  }
  flush();
  return out;
}

/** The first part of what a strike-everything amendment puts in: a statute's number and heading ("15-120.05",
 * "Digital citizenship and media literacy standards; annual attestation; posting requirement"), or a session law's
 * own first heading ("Voter registrants; satisfactory proof of citizenship; delayed repeal") where it amends no
 * statute first. Null where the text holds neither (a scan with no text, or one cut before its first heading). */
export function strikerSubject(text: string | null | undefined): { section: string | null; heading: string } | null {
  if (!text) return null;
  const head = amendmentHead(text);
  const ps = amendmentParagraphs(text, head.bodyAt);
  // a statute's number and heading opening a paragraph, or inside the instruction that adds or amends it ("… is
  // amended to read: 38-727. Eligibility; options"); the 1999 files print the number twice ("38-727 38-727 .")
  const number = "(\\d{1,2}[A-Z]?-\\d+(?:\\.\\d+)?)(?: \\d{1,2}[A-Z]?-\\d+(?:\\.\\d+)?)? ?\\.\\]? +(.+)$";
  const statute = new RegExp(`^(?:START_STATUTE )?"?\\[?${number}`);
  const inline = new RegExp(
    `to read:(?: (?:CHAPTER|ARTICLE) \\d+\\.? [A-Z][A-Z ,;'-]*?)? ?(?:START_STATUTE )?"?\\[?${number}`,
  );
  // a new chapter or article with no section yet, and an amendment to an appropriations act's section
  const part = /to read: (?:CHAPTER|ARTICLE) \d+\.? ([A-Z][A-Z ,;'-]+?)(?= (?:CHAPTER|ARTICLE|START_STATUTE)\b|$)/;
  const session =
    /\b(Laws \d{4}(?:, [a-z]+ special session)?, chapter \d+, section \d+),? is amended to read:(?:\s*Sec\.?\|?\s*\d+\.\|*\s*([A-Z][A-Z ,;&'-]{3,}?)(?=\s\d|\s[A-Z][a-z]|$))?/;
  const law = /^"?Section (?:AUTONUM )?1\. +(?!(?:Title|Titles|Section|Sections|Chapter|Laws)\b)(.+)$/;
  // a statute's heading anywhere in the first screens before a session law's own first heading, which may be a
  // provision's text ("Section 1. Subject to the requirements of …") rather than a heading
  for (const [i, p] of ps.entries()) {
    const s = statute.exec(p) ?? inline.exec(p);
    if (s) return { section: s[1], heading: joinHeading(trimHeading(s[2]), ps[i + 1]) };
  }
  for (const [i, p] of ps.entries()) {
    const l = law.exec(p);
    if (l) return { section: null, heading: joinHeading(trimHeading(l[1]), ps[i + 1]) };
    const c = part.exec(p);
    if (c) return { section: null, heading: titleCase(c[1].trim()) };
    const a = session.exec(p);
    if (a) return { section: null, heading: a[2] ? `${a[1]}, ${titleCase(a[2].trim())}` : a[1] };
  }
  // a resolution, or a text with no heading read: its first words
  const first = ps
    .map((p) => p.replace(/^Strike everything after the \w+ clause(?: and insert)?:?\s*"?/, ""))
    .find((p) => !/^"?Sec(?:tion)?\.? /.test(p) && p.length > 20);
  return first ? { section: null, heading: first.length > 120 ? `${first.slice(0, 117).trimEnd()}…` : first } : null;
}

/** A heading the print broke before its last words ("…; prohibition;" then "definition") made whole again. */
const joinHeading = (heading: string, next: string | undefined) =>
  heading.endsWith(";") && next && next.length < 80 && !/^[A-Z]\./.test(next)
    ? `${heading} ${trimHeading(next)}`
    : heading;

// a heading ends where the text proper begins: a subsection label, a run of capitals, a sentence's first word
const STARTERS =
  /\s+(?:A|An|The|Each|Every|In|On|For|Notwithstanding|Beginning|If|This|Any|All|No|Except|Before|After|At|By|During|Upon|Within|It|There|Unless|When|Whenever|Subject|Pursuant|Beginning|Effective)\s.*$/;
/** A heading cut where the text proper begins, without a trailing quote or stop. */
export const trimHeading = (s: string) =>
  s
    .replace(/^\[[^\]]*\]\s*/, "")
    .replace(/\s+(?:START_STATUTE|END_STATUTE)\b.*$/, "")
    .replace(/\s+[A-Z]{2,}\b.*$/, "")
    .replace(/\s+[A-Z]\.\s.*$/, "")
    .replace(STARTERS, "")
    .replace(/["'\]]+$/, "")
    .replace(/\s+/g, " ")
    .trim();

const LIST_CHARS = 2500;
const FULL_CHARS = 400_000;

// a strike-everything amendment is a whole bill; its first screens show, the rest on request
const FOLD = 40;

/** How many of a bill's amendments the list reads, and so the full read too: more than any bill has had. */
const AMENDMENTS_LIMIT = 100;

function AmendmentBody({ a, head }: { a: Amendment; head: AmendmentHead }) {
  const [rest, setRest] = useState(false);
  // the list call holds a short amendment whole; a long one is read in full once any of the bill's is opened
  const whole = a.text != null && a.chars <= LIST_CHARS;
  const res = useTool(
    "get_amendments",
    // the list's own limit, so an amendment past the tool's default 50 is in the full read too
    { bill: a.bill, year_or_slug: a.session_slug, max_chars: FULL_CHARS, limit: AMENDMENTS_LIMIT },
    { enabled: !whole },
  );
  const full: Amendment | undefined = whole ? a : (res.data?.result ?? []).find((r: Amendment) => r.file === a.file);
  if (!whole && res.isPending) return <Skeleton label="Reading the amendment…" rows={4} />;
  if (!whole && res.error) return <Failed what="the amendment" error={res.error} retry={() => res.refetch()} />;
  const text = full?.text;
  if (!text) return <p className="muted small">The amendment's text is not held.</p>;
  const paragraphs = amendmentParagraphs(text, whole ? head.bodyAt : amendmentHead(text).bodyAt);
  const shown = rest ? paragraphs : paragraphs.slice(0, FOLD);
  return (
    <div className="sheet-text">
      {shown.map((p, i) => (
        <p key={i}>{p}</p>
      ))}
      {paragraphs.length > shown.length && (
        <p>
          <button type="button" className="link" onClick={() => setRest(true)}>
            Show the rest ({num(paragraphs.length - shown.length)} more paragraphs)
          </button>
        </p>
      )}
      {rest && text.length >= FULL_CHARS && (
        <p className="muted small">The text is cut here; the archived file holds the rest.</p>
      )}
    </div>
  );
}

function Cites({ cites }: { cites: string[] }) {
  const [all, setAll] = useState(false);
  const FIRST = 12;
  const shown = all ? cites : cites.slice(0, FIRST);
  return (
    <p className="small">
      Names{" "}
      {shown.map((s, i) => (
        <Fragment key={s}>
          {i > 0 && ", "}
          <Link to={`/ars/${encodeURIComponent(s)}`}>§ {s}</Link>
        </Fragment>
      ))}
      {cites.length > FIRST && !all && (
        <>
          {" "}
          <button type="button" className="link" onClick={() => setAll(true)}>
            and {num(cites.length - FIRST)} more
          </button>
        </>
      )}
      .
    </p>
  );
}

/** One amendment: its name and reference in the summary, the staff's explanation where printed, and on opening its
 * sections and text. */
/** What a strike-everything amendment puts in, under its name: "puts in § 25-419, Therapeutic intervention; …". */
function StrikerSubject({ text }: { text: string | null | undefined }) {
  const subject = strikerSubject(text);
  if (!subject) return null;
  return (
    <span className="sheet-title small">
      puts in {subject.section && <>§ {subject.section}, </>}
      {subject.heading}
    </span>
  );
}

/** A session's roster member, as get_legislature lists them: "SURNAME, Given" with the person's id where known. */
export type RosterMember = { chamber: string; name: string; person_id?: string | null };

/** The person behind a floor amendment's sponsor surname ("Livingston"): the one member of the amendment's chamber
 * with that surname, or of either chamber where the chamber is not known; null where none or more than one fits. */
export function sponsorPerson(
  name: string | null | undefined,
  chamber: string | null | undefined,
  members: RosterMember[] | undefined,
): string | null {
  if (!name || !members?.length) return null;
  const surname = name.trim().toLowerCase();
  const fits = (m: RosterMember) => (m.name.split(",")[0] ?? "").trim().toLowerCase() === surname && !!m.person_id;
  const inChamber = chamber ? members.filter((m) => m.chamber === chamber && fits(m)) : [];
  const pool = inChamber.length ? inChamber : members.filter(fits);
  const ids = new Set(pool.map((m) => m.person_id!));
  return ids.size === 1 ? [...ids][0] : null;
}

/** The sponsor's person: the index's own key where the name shown is the floor sponsor's, else the one member of
 * the session the surname fits. */
export function amendmentSponsorId(
  a: Pick<Amendment, "floor_sponsor" | "floor_sponsor_person_id" | "chamber">,
  head: Pick<AmendmentHead, "sponsor" | "chamber"> | null,
  name: string,
  members: RosterMember[] | undefined,
): string | null {
  const floor = a.floor_sponsor ? titleCase(a.floor_sponsor) : null;
  if (a.floor_sponsor_person_id && floor?.toLowerCase() === name.toLowerCase()) return a.floor_sponsor_person_id;
  return sponsorPerson(name, head?.chamber ?? a.chamber, members);
}

/** The amendment's words with its sponsor's surname linked to the person, where one member fits. */
function SponsorWords({ a, head, members }: { a: Amendment; head: AmendmentHead | null; members?: RosterMember[] }) {
  const words = amendmentWords(a, head);
  const name = head?.sponsor ?? (a.floor_sponsor ? titleCase(a.floor_sponsor) : null);
  const id = name && words.endsWith(` by ${name}`) ? amendmentSponsorId(a, head, name, members) : null;
  if (!id) return <>{words}</>;
  return (
    <>
      {words.slice(0, -name!.length)}
      <Link to={`/people/${encodeURIComponent(id)}`}>{name}</Link>
    </>
  );
}

function Row({ a, members }: { a: Amendment; members?: RosterMember[] }) {
  const [open, setOpen] = useState(false);
  const head = a.text ? amendmentHead(a.text, a.year) : null;
  const dated = amendmentDate(a.text, a.year);
  return (
    <li>
      <details onToggle={(e) => setOpen(e.currentTarget.open)}>
        <summary>
          <span className="sheet-stage">
            <SponsorWords a={a} head={head} members={members} />
          </span>
          {head?.reference && <span className="muted small"> to {head.reference}</span>}
          {/* the drafting stamp's day, the only date the file carries: it orders a bill's amendments in time */}
          {dated && <span className="muted small">, dated {voteDate(dated)}</span>}
          {head?.explanation.length ? (
            <span className="sheet-title small">{head.explanation.join(" ")}</span>
          ) : (
            a.strike_everything && <StrikerSubject text={a.text} />
          )}
        </summary>
        {open && (
          <>
            {a.cites.length > 0 && <Cites cites={a.cites} />}
            <AmendmentBody a={a} head={head ?? amendmentHead("")} />
            {a.source_url && (
              <p className="small">
                <WebLink href={a.source_url}>
                  The amendment as archived<span className="sr-only"> (opens in a new tab)</span>
                </WebLink>
              </p>
            )}
          </>
        )}
      </details>
    </li>
  );
}

/** "3 adopted, 2 proposed": the amendments by status, the adopted first; one status alone stands by itself. */
export function statusWords(rows: Pick<Amendment, "status">[]) {
  const adopted = rows.filter((a) => a.status !== "proposed").length;
  const proposed = rows.length - adopted;
  return [adopted && `${num(adopted)} adopted`, proposed && `${num(proposed)} proposed`].filter(Boolean).join(", ");
}

/** One status's amendments, in the order filed, with what the strike-everything ones did. */
function StatusList({
  rows,
  status,
  members,
}: {
  rows: Amendment[];
  status: "adopted" | "proposed";
  members?: RosterMember[];
}) {
  if (!rows.length) return null;
  const strikes = rows.filter((a) => a.strike_everything).length;
  return (
    <>
      <h3>
        {status === "adopted" ? "Adopted" : "Proposed"} <span className="muted">({num(rows.length)})</span>
      </h3>
      <p className="muted small">
        {status === "adopted"
          ? "The amendments azleg.gov posted as adopted, in the order filed"
          : "Offered in committee or on the floor and posted by azleg.gov, but not among those it posted as adopted"}
        {strikes > 0 && (
          <>
            ; {strikes === 1 ? "one" : num(strikes)} {status === "adopted" ? "struck" : "would strike"} everything after
            the enacting clause and put in a new bill
          </>
        )}
        . Open one to read it.
      </p>
      <ul className="sheets">
        {rows.map((a, i) => (
          <Row key={i} a={a} members={members} />
        ))}
      </ul>
    </>
  );
}

export function Amendments({
  session,
  bill,
  label,
  members,
}: {
  session: string;
  bill: string;
  label: string;
  /** the session's roster, so a floor amendment's sponsor links to the person */
  members?: RosterMember[];
}) {
  const held = hasAmendments(session);
  // both statuses: the tool's default; the adopted ones are listed first
  const res = useTool(
    "get_amendments",
    { bill, year_or_slug: session, max_chars: LIST_CHARS, limit: AMENDMENTS_LIMIT },
    { enabled: held },
  );
  if (!held) return null;
  const rows: Amendment[] = res.data?.result ?? [];
  const adopted = rows.filter((a) => a.status !== "proposed");
  const proposed = rows.filter((a) => a.status === "proposed");
  return (
    <section className="card">
      <h2>Amendments {res.data && rows.length > 0 && <span className="muted">({statusWords(rows)})</span>}</h2>
      {res.isPending && <Skeleton label="Reading the amendments…" rows={3} />}
      {res.error && <Failed what="the amendments" error={res.error} retry={() => res.refetch()} />}
      {res.data &&
        (rows.length ? (
          <>
            <Caveats
              caveats={(res.data.caveats ?? []).filter((c: { code: string }) => !["not_found"].includes(c.code))}
            />
            <StatusList rows={adopted} status="adopted" members={members} />
            <StatusList rows={proposed} status="proposed" members={members} />
          </>
        ) : (
          <p className="muted">
            No amendment of {label}, adopted or proposed, is held. azleg.gov posts them from 1997 on; one the Wayback
            Machine did not capture, or a scanned file with no text, is missing.
          </p>
        ))}
    </section>
  );
}

/** The amendments of one bill that name a section, newest session first; within a session, bills in order. */
export function byBillNaming(rows: Amendment[]) {
  const bills = new Map<string, Amendment[]>();
  for (const a of rows) {
    const k = `${a.session_slug}|${a.bill}`;
    bills.set(k, [...(bills.get(k) ?? []), a]);
  }
  return [...bills.values()].toSorted(
    (a, b) =>
      b[0].year - a[0].year || b[0].session_slug.localeCompare(a[0].session_slug) || a[0].bill.localeCompare(b[0].bill),
  );
}

const count = (n: number) => (n === 1 ? "one" : num(n));

/** One bill's amendments in words: "2 Senate", "one House, 2 Senate", "one Senate, striking everything", "3; one
 * struck everything"; a count stands alone where the file names give no chamber. */
export function namingWords(rows: Amendment[]) {
  const house = rows.filter((a) => a.chamber === "house").length;
  const senate = rows.filter((a) => a.chamber === "senate").length;
  let n = `${count(rows.length)} ${rows.length === 1 ? "amendment" : "amendments"}`;
  if (house + senate === rows.length && rows.length > 0) {
    const parts = [house && `${count(house)} House`, senate && `${count(senate)} Senate`].filter(Boolean);
    n = parts.join(", ");
  }
  const strikes = rows.filter((a) => a.strike_everything).length;
  if (!strikes) return n;
  return strikes === rows.length ? `${n}, striking everything` : `${n}; ${count(strikes)} struck everything`;
}

/** How many match where the tool stopped at its limit: "714 amendments match; 500 returned." */
export const matchTotal = (caveats: { code: string; text: string }[] | undefined) =>
  Number(/^(\d+) amendments match;/.exec(caveats?.find((c) => c.code === "truncated")?.text ?? "")?.[1]) || 0;

const BILLS_SHOWN = 30;

/** A statute's page: the bills whose adopted amendments name the section, which the bills' act heads may not. */
export function AmendmentsNaming({ section }: { section: string }) {
  const [every, setEvery] = useState(false);
  // the adopted ones alone: a proposed amendment naming the section may never have been taken up
  const res = useTool("get_amendments", { section, text: false, limit: 500, newest_first: true, status: "adopted" });
  if (res.isPending) return <Skeleton label="Finding the adopted amendments that name it…" rows={3} />;
  if (res.error) return <Failed what="the adopted amendments" error={res.error} retry={() => res.refetch()} />;
  const rows: Amendment[] = res.data.result ?? [];
  const bills = byBillNaming(rows);
  const enacted = bills.filter((b) => b.some((a) => a.act_id)).length;
  const total = matchTotal(res.data.caveats);
  const shown = every ? bills : bills.slice(0, BILLS_SHOWN);
  return (
    <section className="card">
      <h2>Adopted amendments naming it</h2>
      {bills.length === 0 ? (
        <p className="muted">
          No adopted amendment names this section. azleg.gov posts the amendments adopted from 1997 on; one the Wayback
          Machine did not capture, or a scanned file with no text, is missing.
        </p>
      ) : (
        <>
          <p className="small muted">
            {num(rows.length)} adopted {rows.length === 1 ? "amendment" : "amendments"} of {count(bills.length)}{" "}
            {bills.length === 1 ? "bill names" : "bills name"} § {section}
            {total > rows.length && (
              <>
                : the newest {num(rows.length)} of {num(total)}, the oldest not shown
              </>
            )}
            . An amendment can bring in a section the introduced bill did not name, so a bill here may be missing from
            the list above; adopted is not enacted. {count(enacted).replace(/^o/, "O")} of the bills{" "}
            {enacted === 1 ? "is" : "are"} linked to the act {enacted === 1 ? "it" : "they"} became.
          </p>
          <Caveats
            caveats={(res.data.caveats ?? []).filter(
              (c: { code: string }) => !["not_found", "truncated"].includes(c.code),
            )}
            inline
          />
          <div className="table-wrap">
            <table className="proposed stack-table">
              <caption className="sr-only">
                Bills whose adopted amendments name this section, newest session first
              </caption>
              <thead>
                <tr>
                  <th>Session</th>
                  <th>Bill</th>
                  <th>Amendments naming it</th>
                  <th>Became</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((as) => {
                  const a = as[0];
                  const act = as.find((x) => x.act_id) ?? null;
                  return (
                    <tr key={`${a.session_slug}|${a.bill}`}>
                      <td className="small stack-wide" data-label="Session">
                        <Link to={`/sessions/${encodeURIComponent(a.session_slug)}`}>
                          {sessionName({ slug: a.session_slug })}
                        </Link>
                      </td>
                      <td className="nowrap stack-head">
                        <Link to={billHref(a.session_slug, a.bill)}>{billLabel(a.bill)}</Link>
                      </td>
                      <td className="small" data-label="Amendments naming it">
                        {namingWords(as)}
                      </td>
                      <td className="nowrap" data-label="Became">
                        {act ? (
                          <Link to={actHref({ year: act.year, session_slug: act.session_slug, bill: act.bill })}>
                            the act it became
                          </Link>
                        ) : (
                          <span className="muted">no act found</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          {bills.length > shown.length && (
            <p className="small">
              <button type="button" className="link" onClick={() => setEvery(true)}>
                Show all {num(bills.length)} bills
              </button>
            </p>
          )}
        </>
      )}
    </section>
  );
}
