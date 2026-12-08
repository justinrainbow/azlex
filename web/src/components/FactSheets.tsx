// The legislative staff's fact sheets of a bill (get_bill_summaries): azleg.gov posted one for each stage a bill of
// 1999-2006 reached in each chamber, and the Wayback Machine kept them. Staff's words, not the bill's.
import { WebLink } from "./WebLink.tsx";
import { Fragment } from "react";
import { useTool } from "../api.ts";
import { num, voteDate } from "../format.ts";
import { Caveats } from "./Envelope.tsx";
import { Failed } from "./Failed.tsx";
import { Skeleton } from "./Skeleton.tsx";

export type Sheet = {
  session_slug: string;
  year: number;
  bill: string;
  act_id: number | null;
  chamber: "house" | "senate" | string;
  /** the tail of the file's name: a committee's code, a stage, or both ("jud", "caucuscow", "gov-approp_revised") */
  stage: string;
  date: string | null;
  title: string | null;
  chars: number;
  text: string | null;
  source_url: string | null;
};

/** azleg.gov posted the sheets for the 44th to 47th Legislatures (1999-2006). */
export function hasFactSheets(slug: string) {
  const n = Number(/^(\d+)(?:st|nd|rd|th)-legislature/.exec(slug)?.[1]);
  return n >= 44 && n <= 47;
}

// the stage words the file names use, as the reader says them
const STAGES: Record<string, string> = {
  cow: "Caucus and COW",
  caucuscow: "Caucus and COW",
  "caucus-floor": "caucus and floor",
  aph: "as passed the House",
  aspassedthehouse: "as passed the House",
  aspassedhouse: "as passed the House",
  asengrossedaspassedhouse: "as engrossed and passed the House",
  asengrossedandaspassedhouse: "as engrossed and passed the House",
  aspassedbysenate: "as passed the Senate",
  aspassedbythesenate: "as passed the Senate",
  aspassedthesenate: "as passed the Senate",
  astransmittedtogovernor: "as transmitted to the Governor",
  astransmittedtothegovernor: "as transmitted to the Governor",
  astransmitted: "as transmitted to the Governor",
  asenacted: "as enacted",
  thirdread: "third reading",
  finalpassage: "final passage",
  failed: "failed",
  failedtopass: "failed to pass",
  revised: "revised",
  finalrevised: "final, revised",
  corrected: "corrected",
  correctedrevised: "corrected and revised",
  strikermemo: "strike-everything amendment memo",
  strikermemo2: "second strike-everything amendment memo",
  table: "table",
};
// a bill type's letters at the front of a file's tail ("scmnrae", "sjr_nrae", "sr_strikermemo")
const BILL_TYPE = /^(?:hcm|hcr|hjr|scm|scr|sjr|hb|sb|hr|sr)(?=[a-z_-])/;

/** A file's tail in words: "For the JUD committee", "Caucus and COW", "As passed the House, revised", "For the GOV
 * and APPROP committees". A code the file names is kept as printed, in capitals. */
export function stageWords(stage: string) {
  const tail = stage
    .toLowerCase()
    .replace(BILL_TYPE, "")
    .replace(/^[_-]+/, "");
  const parts = tail
    .split(/_+/)
    .filter(Boolean)
    .map((t) => {
      if (STAGES[t]) return STAGES[t];
      // two codes joined by a hyphen are two committees; "k-12ed" is one
      const two = /^([a-z]{2,})-([a-z]{2,})$/.exec(t);
      if (two) return `for the ${two[1].toUpperCase()} and ${two[2].toUpperCase()} committees`;
      return `for the ${t.toUpperCase()} committee`;
    });
  const s = parts.join(", ");
  return s.charAt(0).toUpperCase() + s.slice(1);
}

export const chamberWords = (c: string) => (c === "house" ? "House" : c === "senate" ? "Senate" : c);

/** The sheet's text as azleg.gov's page gave it, in paragraphs: the header lines before the first "++" kept line by
 * line, each run between "++" marks a heading, the rest run together. */
/** Hard-wrapped lines run together again: a line joins the next where it ran long (over 55 characters), or where
 * the next starts with a lowercase letter and this one has words and no closing stop ("HB 2001" / "removes the
 * need"); a short line that stands alone (a header's "House of Representatives", a bare "2001") stays a line. */
export function unwrap(paragraph: string) {
  const lines = paragraph
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);
  let out = lines[0] ?? "";
  for (let i = 1; i < lines.length; i++) {
    const prev = lines[i - 1];
    const runsOn = prev.length > 55 || (/^[a-z]/.test(lines[i]) && /[A-Za-z]/.test(prev) && !/[.:;!?]$/.test(prev));
    out += (runsOn ? " " : "\n") + lines[i];
  }
  return out;
}

export function sheetParagraphs(text: string): { kind: "head" | "heading" | "body"; text: string }[] {
  const out: { kind: "head" | "heading" | "body"; text: string }[] = [];
  const runs = text.replaceAll("\r", "").split("++");
  runs.forEach((run, i) => {
    const t = (i % 2 === 0 ? run : run.replaceAll("\n", " ")).trim();
    if (!t) return;
    if (i === 0) {
      // the header lines (and, where the sheet has no "++" marks, the whole sheet): a blank line is a paragraph, and
      // one whose lines stand alone is kept line by line
      for (const p of t.split(/\n\s*\n/)) {
        const w = unwrap(p);
        if (w) out.push({ kind: w.includes("\n") ? "head" : "body", text: w });
      }
    } else if (i % 2 === 1) out.push({ kind: "heading", text: t.replace(/\s+/g, " ") });
    else {
      // the body is hard-wrapped; a blank line is a paragraph
      for (const p of t.split(/\n\s*\n/)) {
        const w = p.replace(/\s+/g, " ").trim();
        if (w) out.push({ kind: "body", text: w });
      }
    }
  });
  return out;
}

export function FactSheets({ session, bill, label }: { session: string; bill: string; label: string }) {
  const held = hasFactSheets(session);
  const res = useTool(
    "get_bill_summaries",
    { bill, year_or_slug: session, max_chars: 40000, limit: 60 },
    { enabled: held },
  );
  if (!held) return null;
  const rows: Sheet[] = res.data?.result ?? [];
  return (
    <section className="card">
      <h2>Staff fact sheets {res.data && <span className="muted">({num(rows.length)})</span>}</h2>
      {res.isPending && <Skeleton label="Reading the staff's fact sheets…" rows={3} />}
      {res.error && <Failed what="the staff's fact sheets" error={res.error} retry={() => res.refetch()} />}
      {res.data &&
        (rows.length ? (
          <>
            <Caveats
              caveats={(res.data.caveats ?? []).filter((c: { code: string }) => !["not_found"].includes(c.code))}
            />
            <p className="muted small">
              The legislative staff's summary of the bill at each stage it reached, as azleg.gov posted it (1999 to
              2006): the staff's words, not the bill's. Open one to read it.
            </p>
            <ul className="sheets">
              {rows.map((s, i) => (
                <li key={i}>
                  <details>
                    <summary>
                      <span className="sheet-stage">
                        {chamberWords(s.chamber)}, {stageWords(s.stage).replace(/^./, (c) => c.toLowerCase())}
                      </span>
                      {s.date && <span className="muted small"> {voteDate(s.date)}</span>}
                      {s.title && <span className="sheet-title small muted">{s.title}</span>}
                    </summary>
                    {s.text ? (
                      <div className="sheet-text">
                        {sheetParagraphs(s.text).map((p, j) => (
                          <Fragment key={j}>
                            {p.kind === "head" && <p className="muted small sheet-head">{p.text}</p>}
                            {p.kind === "heading" && (
                              <p>
                                <strong>{p.text}</strong>
                              </p>
                            )}
                            {p.kind === "body" && <p>{p.text}</p>}
                          </Fragment>
                        ))}
                      </div>
                    ) : (
                      <p className="muted small">The sheet's text is not held.</p>
                    )}
                    {s.source_url && (
                      <p className="small">
                        <WebLink href={s.source_url}>
                          The sheet as archived<span className="sr-only"> (opens in a new tab)</span>
                        </WebLink>
                      </p>
                    )}
                  </details>
                </li>
              ))}
            </ul>
          </>
        ) : (
          <p className="muted">
            No staff fact sheet on {label} is held. azleg.gov posted them for 1999 to 2006; one the Wayback Machine did
            not capture is missing.
          </p>
        ))}
    </section>
  );
}
