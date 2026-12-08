// The Joint Legislative Budget Committee's fiscal notes on a bill (get_fiscal_notes, 1999 on): the staff's estimate
// of what a bill would cost or bring in, at one stage of the bill, as azleg.gov posted it. An estimate, not the bill
// and not an appropriation; JLBC writes one for some bills only.
import { WebLink } from "./WebLink.tsx";
import { Fragment } from "react";
import { Link } from "react-router";
import { useTool } from "../api.ts";
import { num } from "../format.ts";
import { Caveats } from "./Envelope.tsx";
import { Failed } from "./Failed.tsx";
import { Skeleton } from "./Skeleton.tsx";
import { actHref } from "./Text.tsx";
import { codeName, titleCase } from "./Amendments.tsx";
import { billHref } from "./BillVersions.tsx";
import { billLabel } from "./Votes.tsx";

export type FiscalNote = {
  session_slug: string;
  year: number;
  bill: string;
  act_id: number | null;
  title: string | null;
  sponsor: string | null;
  /** the stage costed, as the note's header says it: "As Introduced", "As Amended by Senate APPROP" */
  status: string | null;
  requested_by: string | null;
  prepared_by: string | null;
  revised: boolean;
  chars: number;
  text?: string | null;
  file: string;
  source_url: string | null;
};

/** azleg.gov posted fiscal notes from the 44th Legislature (1999) on. */
export function hasFiscalNotes(slug: string) {
  return Number(/^(\d+)(?:st|nd|rd|th)-legislature/.exec(slug)?.[1]) >= 44;
}

/** The note's text in parts. The text is one run, its pieces set apart by two or more spaces: the header ("Fiscal
 * Note", then the BILL #, TITLE, SPONSOR, STATUS and PREPARED BY fields, which the summary line already gives) is
 * dropped; a short piece without a sentence's end ("Estimated Impact", "Local Government Impact") is a heading; the
 * rest are paragraphs. */
const SECTIONS = new Set(["description", "estimated impact", "analysis", "local government impact", "background"]);
/** A section name where it opens a part: followed by a capital, a figure or a bracket, as a body begins. */
const SECTION_AT =
  /\b(Description|Estimated Impact|Analysis|Local Government Impact|Background|FISCAL ANALYSIS|FISCAL YEAR)(?=\s+[A-Z$0-9(])/g;

/** The note's text in parts. The text is one run; in most notes its pieces are set apart by two or more spaces, and in
 * some (read from a PDF's words) by single spaces alone. The header ("Fiscal Note", then the BILL #, TITLE, SPONSOR,
 * STATUS and PREPARED BY fields, which the summary line already gives) is cut where the first section opens; a short
 * piece without a sentence's end ("Estimated Impact", "Local Government Impact") is a heading; the rest are
 * paragraphs. */
export function noteParts(text: string): { kind: "heading" | "body"; text: string }[] {
  let t = text.trim();
  // the header: everything before the first section name, where the fields come first
  // ("BILL  # HB 2466" in a 2007 note puts two spaces before the #, and another begins "# HB 2466" with the word
  // lost: any of the header's field labels marks the header)
  const fields =
    /(?:^|\s)(?:BILL\s*#|#\s*[HS][A-Z]{0,2}\s*\d{3,4}\b|(?:BILL )?TITLE:|SPONSOR:|STATUS:|PREPARED BY:)/.exec(
      t.slice(0, 600),
    );
  if (fields) {
    SECTION_AT.lastIndex = fields.index;
    const first = SECTION_AT.exec(t);
    if (first) t = t.slice(first.index);
    else t = t.replace(/^[\s\S]*?PREPARED BY:\s*(?:\S+\s+){1,3}/, "");
  }
  // a section name inside a piece opens a piece of its own, and stands alone: single-spaced runs have no other
  // marks, and a double-spaced note's tables can run a heading into the text before it
  const chunks = t.split(/\s{2,}|\n+/).flatMap((c) =>
    c
      .split(
        /\s+(?=(?:Description|Estimated Impact|Analysis|Local Government Impact|Background|FISCAL ANALYSIS)\s+[A-Z$0-9(])/,
      )
      .flatMap((piece) => {
        const m =
          /^(Description|Estimated Impact|Analysis|Local Government Impact|Background|FISCAL ANALYSIS)\s+([\s\S]+)$/.exec(
            piece,
          );
        return m ? [m[1], m[2]] : [piece];
      }),
  );
  const out: { kind: "heading" | "body"; text: string }[] = [];
  for (const raw of chunks) {
    const piece = raw.trim();
    if (!piece) continue;
    if (/^(?:JLBC )?Fiscal Note$/i.test(piece)) continue;
    const words = piece.split(" ").length;
    // a short piece right after a heading is its body ("Local Government Impact" / "None"), not another heading
    // ("FISCAL ANALYSIS" then "Description" are two headings: the notes' own section names are always headings)
    const afterHeading = out.at(-1)?.kind === "heading" && !SECTIONS.has(piece.toLowerCase());
    const heading = !afterHeading && words <= 5 && /^[A-Z]/.test(piece) && !/[.:;!?]$/.test(piece) && !/\d/.test(piece);
    out.push({ kind: heading ? "heading" : "body", text: piece });
  }
  return out;
}

/** The estimate in a sentence, for the summary line: the first sentence under "Estimated Impact", cut at 220
 * characters; nothing where the note has no such heading (the 2000-2001 notes are tables run together). */
export function impactLine(text: string | null | undefined): string | null {
  if (!text) return null;
  const parts = noteParts(text);
  const at = parts.findIndex((p) => p.kind === "heading" && /^estimated imp/i.test(p.text));
  if (at < 0) return null;
  const body = parts.slice(at + 1).find((p) => p.kind === "body")?.text;
  if (!body) return null;
  const sentence = /^.*?[.!?](?=\s|$)/.exec(body)?.[0] ?? body;
  return sentence.length > 220 ? `${sentence.slice(0, 219).replace(/\s+\S*$/, "")}…` : sentence;
}

/** The stage a note costed, in words: the header's committee code is the committee's name ("As Amended by Senate
 * APPROP" is "As amended by Senate Appropriations"; "COW" is the Committee of the Whole, from azleg.gov's list); a
 * staff name the header ran on ("As Introduced Senate Tony Vidale") is dropped; a header with no stage ("REQUESTED BY:
 * Senate") gives null. */
export function stageWords(status: string | null | undefined, year?: number): string | null {
  if (!status || /^REQUESTED BY/i.test(status)) return null;
  let t = status.replace(/\s+/g, " ").trim();
  t = t.replace(/^(As Introduced)\s+(?:House|Senate)\s+[A-Z][a-z]+(?: [A-Z][a-z]+)+$/i, "$1");
  // one committee, or several joined by "and" ("As Amended by Senate PSHS and Senate RULES")
  const m = /^As Amended by ((?:(?:House|Senate) )?\S+(?: and (?:(?:House|Senate) )?\S+)*)$/i.exec(t);
  if (m) {
    const parts = m[1].split(/ and /i).map((part) => {
      const pm = /^(?:(House|Senate) )?(\S+)$/i.exec(part)!;
      const chamber = pm[1] ? (pm[1].toLowerCase() as "house" | "senate") : null;
      const code = pm[2];
      const name =
        code.toUpperCase() === "COW"
          ? "the Committee of the Whole"
          : (codeName(code, year, chamber) ?? (/^[A-Z]{5,}$/.test(code) ? titleCase(code) : code));
      return `${pm[1] ? `${pm[1]} ` : ""}${name}`;
    });
    t = `As amended by ${parts.join(" and ")}`;
  }
  return t.replace(/^As (\w)/, (_, c: string) => `As ${c.toLowerCase()}`);
}

/** "As introduced, revised; asked for by the Senate, prepared by Benjamin Newcomb": the stage in words, then who
 * asked and who wrote. */
export function noteWords(
  n: Pick<FiscalNote, "status" | "revised" | "requested_by" | "prepared_by"> & { year?: number },
) {
  const stage = stageWords(n.status, n.year) ?? "the bill";
  const who = [
    n.requested_by && `asked for by the ${n.requested_by.replace(/^the /i, "")}`,
    n.prepared_by && `prepared by ${n.prepared_by}`,
  ]
    .filter(Boolean)
    .join(", ");
  return `${stage.charAt(0).toUpperCase()}${stage.slice(1)}${n.revised ? ", revised" : ""}${who ? `; ${who}` : ""}`;
}

/** How far along the bill was when a note costed it, from the note's stage words: introduced, then amended, then
 * engrossed, then passed or transmitted. The tool lists a bill's notes in file order, not by stage. */
export function stageRank(status: string | null | undefined) {
  const s = (status ?? "").toLowerCase();
  if (/passed|transmitted|enrolled|enacted|final/.test(s)) return 3;
  if (/engrossed/.test(s)) return 2;
  if (/amended|amendment|striker|strike/.test(s)) return 1;
  return 0;
}

/** A bill's notes in the order of the bill's stages (introduced, amended, engrossed, passed), the tool's file order
 * kept within a stage, so the list reads as the bill moved. */
export const byStage = <T extends Pick<FiscalNote, "status">>(notes: T[]) =>
  notes.toSorted((a, b) => stageRank(a.status) - stageRank(b.status));

/** The note at the bill's latest stage that has an estimate sentence (the last of equals), else null. */
export function latestNote<T extends Pick<FiscalNote, "status" | "text">>(notes: T[]): T | null {
  let best: T | null = null;
  for (const n of notes) if (impactLine(n.text) && (!best || stageRank(n.status) >= stageRank(best.status))) best = n;
  return best;
}

/** The act page's line on its bill's fiscal notes: the newest note's stage and estimate, and where the rest are.
 * "JLBC's fiscal note on the bill as amended by House APPROP estimated: “…” The bill's page holds all 3 notes." */
export function actNoteWords(
  notes: (Pick<FiscalNote, "status" | "text" | "revised"> & { year?: number })[],
): string | null {
  if (!notes.length) return null;
  const n = latestNote(notes) ?? notes[0];
  const impact = impactLine(n.text);
  const words = stageWords(n.status, n.year);
  const stage = words ? ` on the bill ${words.replace(/^As /, "as ")}` : "";
  const more = notes.length > 1 ? ` The bill's page holds all ${num(notes.length)} notes.` : "";
  return impact
    ? `JLBC's fiscal note${stage}${n.revised ? ", revised," : ""} estimated: “${impact}”${more}`
    : `JLBC wrote a fiscal note${stage}; it is on the bill's page.${more}`;
}

/** On an act's page: one line on the bill's fiscal notes, linking to the bill's page; nothing where there is none. */
export function ActFiscalNote({ session, bill, href }: { session: string; bill: string; href: string }) {
  const held = hasFiscalNotes(session);
  const res = useTool(
    "get_fiscal_notes",
    { bill, year_or_slug: session, max_chars: 12000, limit: 20 },
    { enabled: held },
  );
  const rows: FiscalNote[] = res.data?.result ?? [];
  if (!held || !rows.length) return null;
  const words = actNoteWords(rows);
  if (!words) return null;
  return (
    <p className="small">
      {words} <Link to={href}>{rows.length === 1 ? "Read the note" : "Read the notes"}</Link>
      <span className="muted"> (the staff's estimate, not an appropriation)</span>
    </p>
  );
}

/** A note's title as the reader needs it: the header strikes a bill's old subject and gives the new one after
 * "NOW:" ("~~ luxury tax; exemption ~~ NOW: taxes; corporate reduction"), so the newest subject stands as the
 * title and the struck one is kept beside it. Strike marks that remain are dropped. */
const unstruck = (s: string) => s.replace(/~~/g, " ").replace(/\s+/g, " ").trim();
export function noteTitle(t: string | null | undefined): { title: string; was: string | null } {
  const raw = (t ?? "").trim();
  if (!raw) return { title: "", was: null };
  const parts = raw.split(/\s*NOW:\s*/);
  if (parts.length === 1) return { title: unstruck(raw), was: null };
  const title = unstruck(parts.at(-1)!);
  const was = unstruck(parts[0]);
  return { title, was: was && was !== title ? was : null };
}

/** The session tab's opening sentence: "JLBC wrote 125 fiscal notes on 118 bills this session; 31 of those bills
 * became acts." */
export function sessionNoteWords(notes: number, bills: number, enacted: number) {
  const n = `${num(notes)} fiscal ${notes === 1 ? "note" : "notes"}`;
  const b = bills === 1 ? "one bill" : `${num(bills)} bills`;
  const e =
    enacted === 0
      ? "none of those bills became an act"
      : `${enacted === bills ? (bills === 1 ? "it" : "all of them") : num(enacted)} ${enacted === 1 ? "became an act" : "became acts"}`;
  return `JLBC wrote ${n} on ${b} this session; ${e}.`;
}

/** A session's notes grouped by bill, in the order of the bills' numbers; a bill's notes keep the tool's order. */
export function notesByBill<T extends Pick<FiscalNote, "bill">>(rows: T[]): [string, T[]][] {
  const by = new Map<string, T[]>();
  for (const r of rows) by.set(r.bill, [...(by.get(r.bill) ?? []), r]);
  return [...by.entries()].toSorted(([a], [b]) => a.localeCompare(b, undefined, { numeric: true }));
}

/** A session's fiscal notes as a table: each bill with a note, the stage costed and the estimate's first sentence. */
export function SessionFiscalNotes({ slug }: { slug: string }) {
  const held = hasFiscalNotes(slug);
  const res = useTool("get_fiscal_notes", { year_or_slug: slug, max_chars: 6000, limit: 500 }, { enabled: held });
  if (!held)
    return (
      <section className="card">
        <p className="muted">
          azleg.gov posted JLBC's fiscal notes from 1999 on (the 44th Legislature), so none is held for this session.
        </p>
      </section>
    );
  if (res.isPending) return <Skeleton label="Reading the session's fiscal notes…" shape="table" rows={4} />;
  if (res.error) return <Failed what="the session's fiscal notes" error={res.error} retry={() => res.refetch()} />;
  const rows: FiscalNote[] = res.data.result ?? [];
  const groups = notesByBill(rows);
  const bills = groups.length;
  const enacted = new Set(rows.filter((n) => n.act_id).map((n) => n.bill)).size;
  return (
    <>
      <Caveats caveats={(res.data.caveats ?? []).filter((c: { code: string }) => !["not_found"].includes(c.code))} />
      <section className="card">
        {rows.length === 0 ? (
          <p className="muted">
            No fiscal note of this session is held. JLBC writes one for some bills only; one the Wayback Machine did not
            capture is missing.
          </p>
        ) : (
          <>
            <p className="small muted">
              {sessionNoteWords(rows.length, bills, enacted)} A note is the staff's estimate of what a bill would cost
              or bring in at one stage, not the bill and not an appropriation. The bill's page holds each note in full.
            </p>
            <div className="table-wrap">
              <table className="stack-table">
                <caption className="sr-only">JLBC's fiscal notes this session, by bill</caption>
                <thead>
                  <tr>
                    <th>Bill</th>
                    <th>Short title</th>
                    <th>Stage costed</th>
                    <th>The estimate, in the staff's first sentence</th>
                  </tr>
                </thead>
                <tbody>
                  {groups.map(([bill, notes]) => {
                    // one row a bill: the note at its latest stage with an estimate, else its last note
                    const n = latestNote(notes) ?? notes.at(-1)!;
                    const impact = impactLine(n.text);
                    return (
                      <tr key={bill}>
                        <td className="nowrap stack-head">
                          <Link to={billHref(n.session_slug, n.bill)}>{billLabel(n.bill)}</Link>
                          {n.act_id ? (
                            <span className="small">
                              {" "}
                              <Link to={actHref({ year: n.year, session_slug: n.session_slug, bill: n.bill })}>
                                became an act
                              </Link>
                            </span>
                          ) : null}
                        </td>
                        <td className="stack-wide" data-label="Short title">
                          {noteTitle(n.title).title || <span className="muted">no title read</span>}
                          {noteTitle(n.title).was && (
                            <span className="muted small"> (was: {noteTitle(n.title).was})</span>
                          )}
                        </td>
                        <td className="small" data-label="Stage costed">
                          {stageWords(n.status, n.year) ?? <span className="muted">not stated</span>}
                          {n.revised && <span className="muted">, revised</span>}
                          {notes.length > 1 && <span className="muted"> ({num(notes.length)} notes)</span>}
                        </td>
                        <td className="stack-wide" data-label="Estimate">
                          {impact ?? <span className="muted">no estimate sentence read; open the note</span>}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>
    </>
  );
}

/** A bill's notes, asked once for the page: the summary row and the section share the answer. */
function useBillFiscalNotes(session: string, bill: string) {
  const held = hasFiscalNotes(session);
  const res = useTool(
    "get_fiscal_notes",
    { bill, year_or_slug: session, max_chars: 40000, limit: 20 },
    { enabled: held },
  );
  return { held, res, rows: (res.data?.result ?? []) as FiscalNote[] };
}

/** The bill page's summary row: the newest note's estimate in a sentence, with its stage, so the cost is seen before
 * the versions and votes; nothing where no note has an estimate sentence. */
export function FiscalEstimateRow({ session, bill }: { session: string; bill: string }) {
  const { held, rows } = useBillFiscalNotes(session, bill);
  if (!held || !rows.length) return null;
  const n = latestNote(rows);
  if (!n) return null;
  const words = stageWords(n.status, n.year);
  const stage = words ? `${words.replace(/^As /, "as ")}; ` : "";
  return (
    <>
      <dt>JLBC's estimate</dt>
      <dd>
        “{impactLine(n.text)}”{" "}
        <span className="muted small">
          ({stage}the staff's estimate, not an appropriation; the full {rows.length === 1 ? "note is" : "notes are"}{" "}
          below)
        </span>
      </dd>
    </>
  );
}

export function FiscalNotes({ session, bill, label }: { session: string; bill: string; label: string }) {
  const { held, res, rows } = useBillFiscalNotes(session, bill);
  if (!held) return null;
  return (
    <section className="card">
      <h2>Fiscal notes {res.data && <span className="muted">({num(rows.length)})</span>}</h2>
      {res.isPending && <Skeleton label="Reading the fiscal notes…" rows={2} />}
      {res.error && <Failed what="the fiscal notes" error={res.error} retry={() => res.refetch()} />}
      {res.data &&
        (rows.length ? (
          <>
            <Caveats
              caveats={(res.data.caveats ?? []).filter((c: { code: string }) => !["not_found"].includes(c.code))}
            />
            <p className="muted small">
              The Joint Legislative Budget Committee's estimate of what the bill would cost or bring in, at the stage
              named, as azleg.gov posted it: the staff's estimate, not the bill and not an appropriation. Open one to
              read it.
            </p>
            <ul className="sheets">
              {byStage(rows).map((n, i) => {
                const impact = impactLine(n.text);
                return (
                  <li key={i}>
                    <details>
                      <summary>
                        <span className="sheet-stage">{noteWords(n)}</span>
                        {impact && <span className="sheet-title small">{impact}</span>}
                      </summary>
                      {n.text ? (
                        <div className="sheet-text">
                          {noteParts(n.text).map((p, j) => (
                            <Fragment key={j}>
                              {p.kind === "heading" ? (
                                <p>
                                  <strong>{p.text}</strong>
                                </p>
                              ) : (
                                <p>{p.text}</p>
                              )}
                            </Fragment>
                          ))}
                        </div>
                      ) : (
                        <p className="muted small">The note's text is not held.</p>
                      )}
                      {n.source_url && (
                        <p className="small">
                          <WebLink href={n.source_url}>
                            The note as archived<span className="sr-only"> (opens in a new tab)</span>
                          </WebLink>
                        </p>
                      )}
                    </details>
                  </li>
                );
              })}
            </ul>
          </>
        ) : (
          <p className="muted">
            No fiscal note on {label} is held. JLBC writes one for some bills only, and azleg.gov posts them from 1999
            on; one the Wayback Machine did not capture is missing.
          </p>
        ))}
    </section>
  );
}
