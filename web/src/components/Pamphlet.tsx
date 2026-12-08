// A measure's publicity pamphlet (get_pamphlet): the Secretary of State's booklet of the measure's text, Legislative
// Council's analysis and the arguments for and against. The scans are in copyright, but the measure's own text is the
// law put to the voters and is given; of the rest the page gives the facts (its titles, parts and pages, the arguments'
// counts, the sections its text changes) and links the scan.
import { Fragment, useState } from "react";
import { Link } from "react-router";
import { useTool, type Caveat } from "../api.ts";
import { Caveats } from "./Envelope.tsx";
import { OcrText } from "./Text.tsx";
import { WebLink } from "./WebLink.tsx";
import { num } from "../format.ts";

type Part = { part: string; pages: [number, number] | null; chars?: number; text?: string };
type PamphletSection = {
  section: string;
  action: string;
  act_section: string | null;
  heading: string | null;
  basis: string | null;
};
export type PamphletAnswer = {
  election: string;
  number: number;
  descriptive_title: string | null;
  arguments_for: number | null;
  arguments_against: number | null;
  pages: [number, number] | null;
  pamphlet: {
    url: string | null;
    title: string | null;
    text_released: boolean;
    /** the parts whose text is given: ["text"] for an English pamphlet, none for a Spanish one */
    text_released_parts?: string[];
  } | null;
  parts: Part[];
  sections: PamphletSection[];
};

const PART: Record<string, string> = {
  official_title: "Official title",
  descriptive_title: "Descriptive title",
  text: "Text of the measure",
  analysis: "Legislative Council's analysis",
  fiscal_impact: "Fiscal impact summary",
  council_arguments_for: "Council's arguments for",
  council_arguments_against: "Council's arguments against",
  arguments_for: "Arguments for",
  arguments_against: "Arguments against",
  ballot_format: "Ballot format",
};

const ACTION: Record<string, string> = { add: "Adds", amend: "Amends", repeal: "Repeals" };

/** "page 3", "pages 3–5" */
export const pagesWords = (p: [number, number] | null | undefined) =>
  !p ? null : p[0] === p[1] ? `page ${p[0]}` : `pages ${p[0]}–${p[1]}`;

/** How many arguments were filed on a side, or that the count was not read. */
export const argumentWords = (n: number | null | undefined, side: string) =>
  n == null
    ? `the arguments ${side} not counted`
    : `${n === 0 ? "no" : num(n)} ${n === 1 ? "argument" : "arguments"} ${side}`;

/** The pamphlet's year as the tool takes it: the election's, with "Special" for a special election. */
export const pamphletYear = (year: number | string, special: boolean) => (special ? `${year} Special` : String(year));

/** The most of a measure's text the page asks for: the longest (1984 Prop 302) runs about 92,000 characters. */
const TEXT_CHARS = 200_000;

/** The text is cut where the part runs longer than the text given. */
export const textCut = (p: Pick<Part, "chars" | "text">) => !!p.text && p.chars != null && p.chars > p.text.length;

/** The measure's text, the law put to the voters, read when the reader opens it. */
function MeasureText({ year, number, url }: { year: string; number: number; url: string | null }) {
  const [open, setOpen] = useState(false);
  const res = useTool("get_pamphlet", { year, number, part: "text", max_chars: TEXT_CHARS }, { enabled: open });
  const part: Part | undefined = res.data?.result?.parts?.find((x: Part) => x.part === "text");
  return (
    <details className="pamphlet-text" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>Text of the measure, as the pamphlet prints it</summary>
      {res.isPending ? (
        <p className="muted small">Reading the measure's text…</p>
      ) : res.error ? (
        <p className="muted small">The measure's text could not be read.</p>
      ) : part?.text ? (
        <>
          <p className="muted small">
            Read from the scan by machine: a word may be misread, so check a passage against the page before quoting it.
          </p>
          <OcrText text={part.text} reflow />
          {textCut(part) && (
            <p className="muted small">
              The text is cut here; {url ? <WebLink href={url}>the scan</WebLink> : "the scan"} has the rest.
            </p>
          )}
        </>
      ) : (
        <p className="muted small">No text of the measure was read from this pamphlet.</p>
      )}
    </details>
  );
}

export function Pamphlet({ year, number }: { year: string; number: number }) {
  // the facts only: the measure's text, up to 92,000 characters, is read when the reader opens it
  const res = useTool("get_pamphlet", { year, number, max_chars: 1 });
  const p: PamphletAnswer | null = res.data?.result ?? null;
  if (res.isPending || res.error || !p?.pamphlet) return null;
  return (
    <section className="card" aria-labelledby={`pamphlet-${number}`}>
      <h2 id={`pamphlet-${number}`}>Publicity pamphlet</h2>
      <p>
        {`The Secretary of State's pamphlet for the ${p.election} election presents it on ${pagesWords(p.pages) ?? "pages not read"}, with ${argumentWords(p.arguments_for, "for")} and ${argumentWords(p.arguments_against, "against")}.`}{" "}
        {p.pamphlet.url && <WebLink href={p.pamphlet.url}>The pamphlet at Arizona Memory</WebLink>}
      </p>
      {p.descriptive_title && (
        <blockquote className="pamphlet-title">
          <span className="muted small">Descriptive title, as printed: </span>
          {p.descriptive_title}
        </blockquote>
      )}
      {/* the card asked for no text, so the note that the text was shortened is the page's own doing */}
      <Caveats caveats={(res.data?.caveats as Caveat[] | undefined)?.filter((c) => c.code !== "truncated")} />
      {p.parts.length > 0 && (
        <dl className="kv">
          {p.parts.map((x) => (
            <Fragment key={x.part}>
              <dt>{PART[x.part] ?? x.part}</dt>
              <dd>{pagesWords(x.pages) ?? <span className="muted">page not read</span>}</dd>
            </Fragment>
          ))}
        </dl>
      )}
      {p.sections.length > 0 && (
        <>
          <h3>Sections its printed text changes</h3>
          <div className="table-wrap">
            <table className="stack-table">
              <caption className="sr-only">
                The sections the measure's text in the pamphlet adds, amends or repeals
              </caption>
              <thead>
                <tr>
                  <th>Section</th>
                  <th>Action</th>
                  <th>In the measure</th>
                  <th>Heading</th>
                </tr>
              </thead>
              <tbody>
                {p.sections.map((s, i) => (
                  <tr key={i}>
                    <td className="stack-head nowrap">
                      <Link to={`/ars/${encodeURIComponent(s.section)}`}>{s.section}</Link>
                    </td>
                    <td data-label="Action">
                      {ACTION[s.action] ?? s.action}
                      {s.basis && <span className="muted small"> ({s.basis})</span>}
                    </td>
                    <td data-label="In the measure">{s.act_section ?? "—"}</td>
                    <td className="stack-wide" data-label="Heading">
                      {s.heading ?? <span className="muted">not printed</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      {/* last, so the facts above stay in place when the text (up to 92,000 characters) opens */}
      {p.pamphlet.text_released_parts?.includes("text") && p.parts.some((x) => x.part === "text") && (
        <MeasureText year={year} number={number} url={p.pamphlet.url} />
      )}
    </section>
  );
}
