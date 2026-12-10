// Ballot measures: one election's table, and the per-election summary the Ballot measures page opens on.
import { WebLink } from "./WebLink.tsx";
import { Fragment, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { countMoment, isUnofficial, num, unofficialWords } from "../format.ts";
import { Info } from "./Info.tsx";
import { actHeadWords } from "./BillVersions.tsx";

export type Measure = {
  session_slug: string;
  year: number;
  number: number;
  election: string | null;
  yes: number | null;
  no: number | null;
  passed: boolean | null;
  /** "unofficial" on a measure counted but not yet canvassed (the 2026 general until its canvass); else absent or
   * "official" */
  status?: string | null;
  /** when an unofficial count was taken, Arizona time */
  as_of?: string | null;
  description: string | null;
  /** "act title" where the description is the referring act's own title; otherwise read off the results page */
  description_source?: string | null;
  /** Legislative Council's short subject ("Fire districts; funding; TPT increment"), on most measures */
  subject?: string | null;
  /** the concurrent resolution that sent the measure to the ballot */
  referred_by?: { id: number; label: string } | null;
  votes_source: string | null;
  /** the measure's own entry in the Session Laws, and how many sections it changes */
  act?: { id: number; chapter: string; label: string; changes: number } | null;
  /** Legislative Council's memo's section for it ("initiative", "referendum, referred by petition", …); null where
   * the memo does not list it (5d56132) */
  kind?: string | null;
  /** whether Proposition 105 (1998) protects what it enacted; null where its kind or result is unknown */
  voter_protected?: boolean | null;
  /** how many sections Council's Proposition 105 list names for it */
  voter_protected_sections?: number | null;
  /** the same contest as another volume prints it (5e408fe): a reprint folded into this row */
  also_printed?: {
    session_slug: string;
    year: number;
    yes: number | null;
    no: number | null;
    pages?: string[];
    /** the figures left out as misread against Council's memo (builds from 2026-12-06); "number" where the volume's
     * number for it is a misreading (builds from 2026-12-09) */
    misread?: ("yes" | "no" | "number")[];
    /** the number that volume prints, where it is a misreading of this one's (builds from 2026-12-09) */
    number?: number | null;
  }[];
  /** where the number asked for is a misread printing of this contest: the tool's sentence saying so */
  note?: string | null;
  /** the printed reason a measure numbered for the ballot was kept off it (no votes); absent on those voted on */
  not_on_ballot?: string | null;
  /** where the results are printed */
  citations?: string[];
  pages?: string[];
};

/** A special election's measure: Council's memo stars it, and the index names its election "<year> Special". */
export const isSpecial = (m: Pick<Measure, "election">) => /\bspecial\b/i.test(m.election ?? "");

/** A measure's address: the election's year and its number, and for a special election its election by name, since
 * a year's special and general can each have a Proposition 100 (1950's did). */
export const measureHref = (m: Pick<Measure, "election" | "year" | "number">) =>
  `/ballot-measures/${electionYear(m)}/${m.number}${isSpecial(m) ? `?election=${encodeURIComponent(m.election!)}` : ""}`;

/** The measures a proposition page holds: those numbered alike in the year, narrowed to the named election where
 * one is named and held. */
export function propositionMatches<M extends Pick<Measure, "election" | "year">>(
  measures: M[],
  year: string,
  election?: string | null,
): M[] {
  const inYear = measures.filter((m) => String(electionYear(m)) === year);
  const named = election ? inYear.filter((m) => m.election === election) : [];
  return named.length ? named : inYear;
}

/** The year the voters voted, from the election's name; where the election was not read, the year of the volume
 * that prints the result (the year after the vote, usually) stands in. */
export const electionYear = (m: Pick<Measure, "election" | "year">) =>
  Number(/^\d{4}/.exec(m.election ?? "")?.[0] ?? m.year);

/** What kind of measure it is: Legislative Council's memo's section (5d56132: "constitutional amendment, referred
 * by the Legislature") in a sentence; where the memo does not list it (or an older index has no such field), the
 * measure's own printed words ("An Initiative Measure ..."), or nothing. */
export function measureKind(
  m: Pick<Measure, "description" | "subject" | "referred_by"> & {
    kind?: string | null;
  },
): string | null {
  if (m.kind) {
    const words = m.kind.replace(/, /g, " ");
    return `${/^[aeiou]/i.test(words) ? "An" : "A"} ${words}`;
  }
  const d = `${m.subject ?? ""} ${m.description ?? ""}`;
  const constitution = /constitution/i.test(d);
  if (/\binitiative\b/i.test(d)) return constitution ? "An initiative amending the constitution" : "An initiative";
  if (/\breferendum\b|referred to the people by petition/i.test(d)) return "A referendum on an act";
  if (m.referred_by || /concurrent resolution|referred to the people by the legislature/i.test(d))
    return constitution ? "Referred by the Legislature, amending the constitution" : "Referred by the Legislature";
  return null;
}

/** Whether Proposition 105 (1998) protects it: the index's flag, or Council's list naming sections it protects (the
 * flag is missing on 2006 Prop 202 though the list names five); an older index without either guesses from a
 * passed initiative or referendum at or after the 1998 general election that became an act. */
export function voterProtected(m: Measure): boolean {
  if (m.voter_protected || (m.voter_protected_sections ?? 0) > 0) return true;
  if (m.voter_protected !== undefined) return false;
  return !!m.passed && !!m.act && electionYear(m) >= 1998 && /initiative|referendum/i.test(measureKind(m) ?? "");
}

/** "Also printed in the 1976 volume (225,488 yes; no count not read there)": a reprint, and whether its figures
 * agree with this row's. */
export function alsoPrintedWords(also: NonNullable<Measure["also_printed"]>, m: Pick<Measure, "yes" | "no">) {
  const one = (a: (typeof also)[number]) => {
    // a figure the volume misprints or its scan misreads against Council's memo is left out (builds from 2026-12-06)
    const side = (n: number | null | undefined, k: "yes" | "no") =>
      n != null ? `${num(n)} ${k}` : a.misread?.includes(k) ? `the ${k} count misread` : `${k} not read`;
    const same = a.yes === m.yes && a.no === m.no;
    const figures =
      a.yes == null && a.no == null
        ? "no count read there"
        : same
          ? "the same figures"
          : `${side(a.yes, "yes")}, ${side(a.no, "no")}`;
    const figureMisread = a.misread?.some((k) => k !== "number");
    // a volume that prints the contest under a misread number (1980's 300 as 800)
    const misnumbered = a.number != null && a.misread?.includes("number") ? `, printed as Proposition ${a.number}` : "";
    return `the ${a.year} volume${misnumbered} (${figures}${figureMisread ? "; the figure above is Legislative Council's" : ""})`;
  };
  return `Also printed in ${also.map(one).join(" and ")}.`;
}

/** The number a reader asked for, where every measure the tool gave for it is another number's (a volume's misread
 * "800" for 1980's Proposition 300): that number, so the page can go to it; null where the number is a real one. */
export function misreadNumber(matches: Pick<Measure, "number" | "note">[], asked: string): number | null {
  if (!matches.length || !matches.every((m) => String(m.number) !== asked && m.note)) return null;
  const real = new Set(matches.map((m) => m.number));
  return real.size === 1 ? matches[0].number : null;
}

/** "No Proposition 800 was on the ballot: the 1981 volume's "800" is a misreading of this one." for a page reached by
 * the misread number; null where no reprint under this measure prints that number. */
export function misreadWords(m: Pick<Measure, "also_printed">, asked: string): string | null {
  const a = m.also_printed?.find((x) => String(x.number) === asked && x.misread?.includes("number"));
  return a
    ? `No Proposition ${asked} was on the ballot: the ${a.year} volume's "${asked}" is a misreading of this one.`
    : null;
}

/** "Kept off the ballot: <the printed reason>." for a measure numbered but never voted on; null for the rest. */
export function keptOffWords(m: Pick<Measure, "not_on_ballot"> & { election?: string | null }): string | null {
  if (m.not_on_ballot == null) return null;
  const why = m.not_on_ballot.trim().replace(/\.$/, "");
  const off = m.election ? `Kept off the ${m.election} election's ballot` : "Kept off the ballot";
  return why ? `${off}: ${why}.` : `${off}.`;
}

/** Share of the yes vote, only where both counts are read. */
export const yesShare = (m: Pick<Measure, "yes" | "no">) =>
  m.yes != null && m.no != null && m.yes + m.no > 0 ? (100 * m.yes) / (m.yes + m.no) : null;

/** The measures-wide note on votes re-read from page images, cut to the measures shown ("1998 General Prop 201"),
 * or null when none of them is on its lists. */
export function scopeRereadNote(text: string, shown: Pick<Measure, "election" | "year" | "number">[]): string | null {
  const tags = new Set(shown.flatMap((m) => [`${m.election} Prop ${m.number}`, `${m.year} Prop ${m.number}`]));
  const LIST = /(?:\d{4}(?: [A-Z][a-z]+)? Prop \d+)(?:, (?:and )?\d{4}(?: [A-Z][a-z]+)? Prop \d+)*/g;
  if (!/^The votes of \d{4}/.test(text)) return text;
  const lists: string[][] = [];
  const out = text.replace(LIST, (list) => {
    const kept = list.split(/, (?:and )?/).filter((t) => tags.has(t));
    lists.push(kept);
    return kept.map((t) => t.replace(/ Prop /, " Proposition ")).join(", ");
  });
  if (!lists[0]?.length) return null;
  // the second sentence names the ones corrected; without any shown, it goes
  const trimmed = lists[1]?.length ? out : out.replace(/ For\s+they corrected[^.]*\./, "");
  return trimmed.replace(/ \(votes_source names them\)/, " (each row's source names them)");
}

/** A measure's description as a reader sees it: an act title in sentence case, without the resolution's own
 * preamble ("HOUSE CONCURRENT RESOLUTION 2001 A CONCURRENT RESOLUTION PROPOSING …" → "Proposing …"). */
export function measureWords(m: Pick<Measure, "description" | "description_source">): string {
  const d = (m.description ?? "").trim();
  // the results site's ballot wording comes in title case ("Proposed Amendment To The Constitution By The …")
  if (/^ballot wording/i.test(m.description_source ?? "") && d.split(" ").every((w) => !/^[a-z]/.test(w)))
    return d
      .split(" ")
      .map((w, i) =>
        i === 0 || /[A-Z].*[A-Z]|\d/.test(w) || /^(Legislature|Constitution|Arizona)$/.test(w) ? w : w.toLowerCase(),
      )
      .join(" ");
  if (m.description_source !== "act title") return d;
  return actHeadWords(
    d.replace(
      /^(?:house|senate)\s+concurrent\s+(?:resolution|memorial)\s+\d+\s+a\s+concurrent\s+(?:resolution|memorial)\s+/i,
      "",
    ),
  );
}

/** A long description read off a scan opens on its first words: past them it is often the page's other text. */
function Folded({ text, at = 140, label = "Show all of it" }: { text: string; at?: number; label?: string }) {
  const [open, setOpen] = useState(false);
  const shown = useRef<HTMLSpanElement>(null);
  // the button goes when pressed: the text it opened takes the focus, so a keyboard reader is not sent to the top
  useEffect(() => {
    if (open) shown.current?.focus();
  }, [open]);
  if (open)
    return (
      <span ref={shown} tabIndex={-1}>
        {text}
      </span>
    );
  if (at > 0 && text.length <= at + 20) return <>{text}</>;
  const cut = at > 0 ? text.lastIndexOf(" ", at) : 0;
  return (
    <>
      {at > 0 && <>{text.slice(0, cut > 0 ? cut : at)}… </>}
      <button type="button" className="link small" onClick={() => setOpen(true)}>
        {label}
      </button>
    </>
  );
}

/** A description read off a scanned results page (not the act's title, not the Secretary of State's canvass), which
 * the OCR can garble. */
export const descriptionByOcr = (m: Pick<Measure, "description" | "description_source" | "votes_source">) =>
  !!m.description &&
  (m.description_source ? /OCR/.test(m.description_source) : !(m.votes_source ?? "").startsWith("Secretary of State"));

/** Where a measure's votes were read from, in a word or two; the full note goes behind the info button. */
export function votesFrom(source: string | null): string {
  const s = source ?? "";
  if (!s) return "not said";
  if (/^unofficial results/i.test(s)) return /results export/.test(s) ? "Results export" : "Results site";
  if (/corrected by/.test(s)) return "Session Laws scan, corrected";
  if (s.startsWith("page OCR")) return "Session Laws scan";
  if (/Secretary of State/.test(s)) return "Secretary of State";
  if (/memo/.test(s)) return "Council memo";
  // the vision readers by name, and by role from the build after 2026-11-16 ("vision-model-3+glm-ocr")
  if (/ocr|fable|vision-model/i.test(s)) return "Re-read from the page image";
  return "Another source";
}

/** Text with its URLs as links (they point at the source, never fetched by the app). */
export const MeasureSource = ({ text }: { text: string }) => <Linked text={text} />;

/** An unofficial count's source note as the index writes it ("unofficial results: Secretary of State's results site
 *  as of 2026-11-12 09:06 MST, not canvassed https://…") for a reader: "The Secretary of State's results site as of
 *  Nov 12, 2026 at 9:06 am, Arizona time, not canvassed https://…" (the link is drawn by `MeasureSource`). */
export function unofficialSourceWords(text: string, asOf?: string | null): string {
  const moment = countMoment(asOf);
  return text
    .replace(/^unofficial results: /, "The ")
    .replace(/\bas of \d{4}-\d\d-\d\d \d\d:\d\d MST\b/, (all) => (moment ? `as of ${moment}` : all))
    .replace(/, not canvassed (https?:)/, ", not canvassed; $1");
}

/** The http(s) links in a source note, for links beside a note that cannot hold them. */
export const measureSourceLinks = (text: string) => [...new Set(text.match(/https?:\/\/[^\s,;)]+/g) ?? [])];

/** A measure's source note without its addresses, which are linked beside it: "(Legislative Council's election
 * results memo https://…)" keeps its words and both parentheses; one that held only the address goes. */
export const measureSourceWords = (text: string) =>
  text
    .replace(/,?\s*https?:\/\/[^\s,;)]+/g, "")
    .replace(/\(\s*\)/g, "")
    .replace(/\s{2,}/g, " ")
    .trim();

function Linked({ text }: { text: string }) {
  return (
    <>
      {text.split(/(https?:\/\/\S+)/).map((part, i) =>
        /^https?:\/\//.test(part) ? (
          <a key={i} href={part} target="_blank" rel="noreferrer">
            the source document
          </a>
        ) : (
          part
        ),
      )}
    </>
  );
}

function Result({ passed, m }: { passed: boolean | null; m: Measure }) {
  // no result is marked before the canvass: the count is partial
  if (isUnofficial(m))
    return (
      <span className="muted small">
        {unofficialWords(m.as_of, m.votes_source)}, <span className="nowrap">not canvassed</span>
      </span>
    );
  const kept = keptOffWords(m);
  if (kept)
    return (
      <>
        kept off the ballot
        <Info label={`Why Proposition ${m.number} was kept off the ballot`} text={kept} />
      </>
    );
  if (passed == null) return <span className="muted">not read</span>;
  return passed ? <span className="pass">passed</span> : <span className="fail">failed</span>;
}

/** The yes share as a bar from the left, the no share from the right, with a tick at half. The result column,
 * not the bar, says whether the measure passed. */
function SplitBar({ yes, no, kept }: { yes: number | null; no: number | null; kept?: boolean }) {
  const pct = yesShare({ yes, no });
  if (kept) return <span className="muted small">not voted on</span>;
  if (pct == null)
    return <span className="muted small">{yes == null && no == null ? "no count" : "one count not read"}</span>;
  return (
    <span className="split-bar" aria-hidden="true">
      <span className="sb-yes" style={{ width: `${pct}%` }} />
      <span className="sb-no" style={{ width: `${100 - pct}%` }} />
      <span className="sb-half" />
    </span>
  );
}

export function MeasureTable({
  measures,
  showElection = true,
  caption,
}: {
  measures: Measure[];
  showElection?: boolean;
  caption: string;
}) {
  if (!measures.length) return <section className="card muted">No ballot measures are held here.</section>;
  return (
    <section className="card">
      <table className="stack-table measures">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            <th className="r">Prop.</th>
            {showElection && <th>Election</th>}
            <th>Description</th>
            <th className="r">Yes</th>
            <th className="r">No</th>
            <th>
              Yes <span className="muted">and</span> no
            </th>
            <th>Result</th>
            <th>Votes from</th>
          </tr>
        </thead>
        <tbody>
          {measures.map((m) => {
            const share = yesShare(m);
            const kept = m.not_on_ballot != null;
            const kind = measureKind(m);
            const protectedBy105 = voterProtected(m);
            const words = m.description ? measureWords(m) : "";
            // Council's subject and the description are often the same words; the second copy goes
            const sameWords = !!m.subject && words.toLowerCase() === m.subject.toLowerCase();
            return (
              // keyed on the measure, not its place, so an open text stays with its row as the filter moves rows; the
              // kind and the votes tell apart two measures one election numbered alike (1950's two Prop. 100s)
              <tr
                key={`${m.election ?? electionYear(m)}-${m.number}-${m.session_slug ?? ""}-${m.kind ?? ""}-${m.yes ?? ""}-${m.no ?? ""}`}
              >
                <td className="r" data-label="Proposition">
                  <Link
                    to={measureHref(m)}
                    aria-label={`Proposition ${m.number}, ${isSpecial(m) ? m.election : electionYear(m)}`}
                  >
                    {m.number}
                  </Link>
                </td>
                {showElection && (
                  <td className="nowrap" data-label="Election">
                    {m.election ?? <span className="muted">not read ({electionYear(m)} volume)</span>}
                  </td>
                )}
                <td className="stack-head">
                  {/* Council's subject is the measure's name; the longer description (an act's title, Council's
                      memo, or the printed results read by OCR) follows it */}
                  {m.subject && <div className="measure-subject">{m.subject}</div>}
                  {(kind || protectedBy105) && (
                    <div className="small">
                      {kind}
                      {protectedBy105 && <>{kind ? "; v" : "V"}oter-protected (Proposition 105)</>}
                    </div>
                  )}
                  <div className={m.subject ? "small muted" : undefined}>
                    {sameWords ? null : !m.description ? (
                      !m.subject && <span className="muted">not read</span>
                    ) : descriptionByOcr(m) && m.subject ? (
                      // with Council's subject to name it, the scan's text is there to check, not to read first
                      <Folded text={measureWords(m)} at={0} label="Show the printed results' text (read by OCR)" />
                    ) : descriptionByOcr(m) ? (
                      <>
                        <Folded text={measureWords(m)} />
                        <span className="muted small">
                          {" "}
                          (read by OCR from the printed results, so it may be garbled)
                        </span>
                      </>
                    ) : (
                      measureWords(m)
                    )}
                  </div>
                  {m.referred_by && <div className="small muted">Sent to the ballot by {m.referred_by.label}</div>}
                  {m.also_printed?.length ? (
                    <div className="small muted">{alsoPrintedWords(m.also_printed, m)}</div>
                  ) : null}
                </td>
                <td className="r nowrap" data-label="Yes">
                  {m.yes == null ? <span className="muted">{kept ? "none" : "not read"}</span> : num(m.yes)}
                  {/* the share sits under the count, so the column is as wide as a number, not a number and a share */}
                  {/* one decimal, as the chart above: 49.6% failed and 50.1% passed are not both "50%" */}
                  {share != null && <div className="muted small">{share.toFixed(1)}%</div>}
                </td>
                <td className="r" data-label="No">
                  {m.no == null ? <span className="muted">{kept ? "none" : "not read"}</span> : num(m.no)}
                </td>
                <td className="stack-wide" data-label="Yes and no">
                  <SplitBar yes={m.yes} no={m.no} kept={kept} />
                </td>
                {/* an unofficial count's longer words wrap rather than push the table past its card */}
                <td className={isUnofficial(m) ? "result-wrap" : "nowrap"} data-label="Result">
                  <Result passed={m.passed} m={m} />
                </td>
                <td className="small votes-from" data-label="Votes from">
                  {votesFrom(m.votes_source)}
                  {m.votes_source && (
                    <>
                      {/* a tooltip holds no links (ARIA): the note says where, the source's link sits beside it */}
                      <Info
                        label={`Where the votes on Proposition ${m.number} come from`}
                        text={measureSourceWords(m.votes_source)}
                      />
                      {measureSourceLinks(m.votes_source).map((href, j) => (
                        <Fragment key={href}>
                          {" "}
                          <WebLink href={href} className="nowrap">
                            {j === 0 ? "source" : `source ${j + 1}`}
                            <span className="sr-only"> of the votes on Proposition {m.number}</span>
                          </WebLink>
                        </Fragment>
                      ))}
                    </>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </section>
  );
}

type ElectionRow = {
  election: string;
  year: number;
  measures: number;
  passed: number;
  failed: number;
  unread: number;
  /** of the unread, those counted but not yet canvassed */
  unofficial: number;
  /** of the unread, those numbered but kept off the ballot */
  keptOff: number;
};

/** One row per election, newest first; "General" before "Special" within a year. */
export function byElection(measures: Measure[]): ElectionRow[] {
  const rows = new Map<string, ElectionRow>();
  for (const m of measures) {
    const election = m.election ?? UNREAD;
    const year = Number(/^\d{4}/.exec(election)?.[0] ?? m.year);
    const r = rows.get(election) ?? {
      election,
      year,
      measures: 0,
      passed: 0,
      failed: 0,
      unread: 0,
      unofficial: 0,
      keptOff: 0,
    };
    r.measures += 1;
    if (m.passed === true) r.passed += 1;
    else if (m.passed === false) r.failed += 1;
    else r.unread += 1;
    if (m.passed == null && isUnofficial(m)) r.unofficial += 1;
    else if (m.passed == null && m.not_on_ballot != null) r.keptOff += 1;
    rows.set(election, r);
  }
  // the measures whose election was not read go last, whatever their volume's year
  return [...rows.values()].toSorted(
    (a, b) =>
      Number(a.election === UNREAD) - Number(b.election === UNREAD) ||
      b.year - a.year ||
      a.election.localeCompare(b.election),
  );
}

/** The group of measures whose election the index could not read off the page. */
export const UNREAD = "Election not read";

export function ElectionTable({ measures }: { measures: Measure[] }) {
  const rows = byElection(measures);
  return (
    <section className="card">
      <table className="elections stack-table">
        <caption className="sr-only">Ballot measures by election</caption>
        <thead>
          <tr>
            <th>Election</th>
            <th className="r">Measures</th>
            <th className="r">Passed</th>
            <th className="r">Failed</th>
            <th className="r">Result not read</th>
            <th>Passed share</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => {
            const decided = r.passed + r.failed;
            const counting = r.unofficial > 0 && r.unofficial === r.measures;
            const decade = Math.floor(r.year / 10) * 10;
            // the first election of each decade is where its jump link lands
            const first = r.election !== UNREAD && rows.findIndex((x) => Math.floor(x.year / 10) * 10 === decade) === i;
            return (
              <tr key={r.election} id={first ? `decade-${decade}` : undefined}>
                <td className="stack-head">
                  <Link to={`/ballot-measures?election=${encodeURIComponent(r.election)}`}>
                    {r.election === UNREAD ? "Measures whose election was not read" : r.election}
                  </Link>
                </td>
                <td className="r" data-label="Measures">
                  {num(r.measures)}
                </td>
                {/* an election still being counted has no results yet: "0 passed, 0 failed" would read as a verdict */}
                <td className="r nowrap" data-label="Passed">
                  {counting ? <span className="muted">not yet</span> : num(r.passed)}
                </td>
                <td className="r nowrap" data-label="Failed">
                  {counting ? <span className="muted">not yet</span> : num(r.failed)}
                </td>
                {/* a measure still being counted is not one the index failed to read */}
                <td className="r" data-label="Result not read">
                  {r.unread - r.unofficial - r.keptOff > 0 ? (
                    num(r.unread - r.unofficial - r.keptOff)
                  ) : (
                    <span className="muted">none</span>
                  )}
                  {r.keptOff > 0 && <div className="muted small">{num(r.keptOff)} kept off the ballot</div>}
                  {r.unofficial > 0 && !counting && (
                    <div className="muted small">{num(r.unofficial)} still being counted</div>
                  )}
                </td>
                {counting ? (
                  <td className="muted small stack-wide">Still being counted; not yet canvassed.</td>
                ) : (
                  // on a phone "5 of 13" says what the bar shows
                  <td className="stack-hide">
                    {decided > 0 && (
                      <span className="bar">
                        <span className="track">
                          <span className="fill" style={{ width: `${(100 * r.passed) / decided}%` }} />
                        </span>
                        <span className="bar-label">
                          {r.passed} of {decided}
                        </span>
                      </span>
                    )}
                  </td>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
    </section>
  );
}

/** An act the voters were asked to keep or reject (get_act's and get_section_history's referred_as). */
export type Referral = {
  proposition: number;
  election: string | null;
  yes: number | null;
  no: number | null;
  passed: boolean | null;
};

/** " at the 1990 General election", or " in 1974" where the index gives the election only as its year (a reprint's
 * referral, builds from 2026-12-09); "" where no election is held. */
export const atElection = (election: string | null | undefined) =>
  !election ? "" : /^\d{4}$/.test(election.trim()) ? ` in ${election.trim()}` : ` at the ${election} election`;

/** "Referred to the voters as Proposition 302 at the 1990 General election: rejected, 517,882 yes to 535,151 no", linked to
 * the proposition; a rejected act never took effect. */
export function VotersSaid({ r, short = false }: { r: Referral; short?: boolean }) {
  const year = /^\d{4}/.exec(r.election ?? "")?.[0];
  const prop = (
    <Link to={year ? `/ballot-measures/${year}/${r.proposition}` : `/ballot-measures?number=${r.proposition}`}>
      Proposition {r.proposition}
    </Link>
  );
  const verdict = r.passed === false ? "rejected" : r.passed ? "approved" : "result not read";
  const tally = r.yes != null && r.no != null ? `, ${num(r.yes)} yes to ${num(r.no)} no` : "";
  return short ? (
    <>
      {r.passed === false ? "rejected by the voters" : r.passed ? "approved by the voters" : "referred to the voters"} (
      {prop}
      {r.election ? `, ${r.election}` : ""})
    </>
  ) : (
    <>
      Referred to the voters as {prop}
      {atElection(r.election)}: {verdict}
      {tally}
      {r.passed === false && "; it never took effect"}.
    </>
  );
}
