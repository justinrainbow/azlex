// A 1969-1996 bill's file (get_bill_file): the forms each chamber's clerks kept as the bill moved, held by the
// Arizona Memory Project and read by machine. Each reading has a confidence; the doubtful ones carry the mark.
import { Link } from "react-router";
import { useTool } from "../api.ts";
import { Info } from "./Info.tsx";
import { WebLink } from "./WebLink.tsx";
import { voteDate } from "../format.ts";

export type BillFileSponsor = {
  name: string;
  role: string | null;
  member: string | null;
  person_id: string | null;
  confidence: string | null;
  source: string | null;
};

export type BillFileEvent = {
  date: string | null;
  chamber: string | null;
  event: string;
  committee: string | null;
  action: string | null;
  counts: string | null;
  counts_confidence: string | null;
  confidence: string | null;
  source: string | null;
  floor_vote_check: string | null;
};

export type BillFileRow = {
  bill: string;
  chamber: string | null;
  title: string | null;
  title_confidence: string | null;
  title_source: string | null;
  title_now: string | null;
  outcome: string | null;
  outcome_printed: string | null;
  outcome_confidence: string | null;
  chapter: string | null;
  signed_date: string | null;
  act_check: string | null;
  act_note: string | null;
  files: { node_id: string; collection: string; source_url: string }[];
  notes: string[];
  sponsors: BillFileSponsor[];
  events: BillFileEvent[];
};

const CHAMBER: Record<string, string> = { house: "House", senate: "Senate" };

/** Between sponsors: a semicolon where a name is "Barr, Burton", so the list does not read as more people. */
export const sponsorSep = (sponsors: Pick<BillFileSponsor, "member" | "name" | "person_id">[]) =>
  sponsors.some((s) => ((s.person_id && s.member) || s.name).includes(",")) ? "; " : ", ";

/** Who read a value, from the tool's reader tags ("Tesseract", "glm+deepseek", "glm+floor_votes"). */
export function readerWords(tags: string): string {
  const parts = tags.split("+").map((t) => t.trim().toLowerCase());
  const models = parts.filter((t) => /glm|deepseek/.test(t)).length;
  const journal = parts.includes("floor_votes");
  const ocr = parts.includes("tesseract");
  const read = ocr
    ? "read by OCR"
    : models > 1
      ? "read alike by two vision models"
      : models
        ? "read by a vision model"
        : "read by machine";
  return journal ? `${read} and matched to the journal's roll call` : read;
}

/** The tool's source ("house file 298897 p. 1, house form (Tesseract)") in words: the file, page and form, and the
 * reader. */
export function sourceWords(source: string | null | undefined): string | null {
  if (!source) return null;
  const m = /^(house|senate) file \d+ p\. (\d+), (.+?) \(([^)]+)\)/i.exec(source);
  if (!m) return source;
  return `The ${CHAMBER[m[1].toLowerCase()]}'s file, page ${m[2]} (the ${m[3]}), ${readerWords(m[4])}.`;
}

/** How a tally compares with the journal's roll call that day, in words; nothing where it agrees or was settled. */
export function journalWords(check: string | null | undefined): string | null {
  if (!check || check === "agrees" || check === "settled by the journal") return null;
  if (check === "no roll call that day") return "No roll call in the journal that day.";
  if (check === "the journal's counts not read") return "The journal's count that day was not read.";
  const d = /^differs: the journal (\d+)-(\d+)-(\w+)$/.exec(check);
  if (d)
    return `The journal's roll call that day reads ${d[1]}–${d[2]}${d[3] !== "None" ? `, ${d[3]} not voting` : ""}.`;
  return check.charAt(0).toUpperCase() + check.slice(1) + ".";
}

/** How the file's outcome and chapter compare with the act, in words; nothing where they agree. */
export function actWords(check: string | null | undefined): string | null {
  const words: Record<string, string> = {
    "chapter differs": "The chapter the file gives differs from the act's.",
    "another bill's chapter": "The chapter the file gives is another bill's act.",
    "no act": "The file says it became law, but no act of this bill is held.",
    "act exists": "An act of this bill is held, though the file does not say it passed.",
    "no veto known": "The file says vetoed; no veto of it is held.",
    "veto exists": "A veto of it is held, though the file does not say so.",
    "not read": "The file's outcome was not read.",
  };
  return check ? (words[check] ?? null) : null;
}

/** A value the machine read with less than high confidence: under the mark, its source a press away. */
function Read({
  v,
  confidence,
  source,
  what,
}: {
  v: React.ReactNode;
  confidence: string | null;
  source: string | null;
  what: string;
}) {
  if (!confidence || confidence === "high") return <>{v}</>;
  return (
    <>
      <span className="unsure">{v}</span>
      <Info
        label={`How ${what} was read`}
        text={`${confidence === "low" ? "A doubtful reading" : "Read with some doubt"}. ${sourceWords(source) ?? ""}`}
      />
    </>
  );
}

export const OUTCOME: Record<string, string> = {
  signed: "Signed",
  "law without signature": "Law without the governor's signature",
  "veto overridden": "Law over the governor's veto",
  vetoed: "Vetoed",
  filed: "Filed",
  failed: "Failed",
  held: "Held",
};

/** The veto's date, which builds from 2026-12-04 move from signed_date into a note ("the file dates its veto
 * 1975-03-03 (house file 298897 p. 1, house form (Tesseract))"): the date and its source, and the other notes. */
export function vetoNote(notes: string[]): { date: string | null; source: string | null; rest: string[] } {
  let date: string | null = null;
  let source: string | null = null;
  const rest = notes.filter((n) => {
    const m = /^the file dates its veto (\d{4}-\d{2}-\d{2})(?: \((.*)\))?\.?$/.exec(n.trim());
    if (!m || date) return true;
    date = m[1];
    source = m[2] && m[2] !== "None" ? m[2] : null;
    return false;
  });
  return { date, source, rest };
}

function eventWords(e: BillFileEvent) {
  const what = e.event.charAt(0).toUpperCase() + e.event.slice(1);
  return e.committee ? `${what}, ${e.committee}` : what;
}

export function BillFile({ session, bill, label }: { session: string; bill: string; label: string }) {
  const res = useTool("get_bill_file", { bill, year_or_slug: session });
  const files: BillFileRow[] = res.data?.result?.bill_files ?? [];
  if (res.isPending || res.error || !files.length) return null;
  return (
    <section className="card" id="bill-file" aria-labelledby="bill-file-h">
      <h2 id="bill-file-h">The bill file</h2>
      <p className="muted small">
        The forms each chamber's clerks kept as {label} moved, held by the Arizona Memory Project and read by machine. A
        reading underlined in dotted ochre is in doubt; press the note beside it for where it was read.
      </p>
      {files.map((f, i) => {
        const veto = vetoNote(f.notes);
        return (
          <div key={i}>
            <dl className="kv">
              {f.title && (
                <>
                  <dt>Title as filed</dt>
                  <dd>
                    <Read v={f.title} confidence={f.title_confidence} source={f.title_source} what="the title" />
                    {f.title_now && <span className="muted small"> (amended to: {f.title_now})</span>}
                  </dd>
                </>
              )}
              <dt>Outcome</dt>
              <dd>
                {f.outcome && OUTCOME[f.outcome] ? (
                  <Read v={OUTCOME[f.outcome]} confidence={f.outcome_confidence} source={null} what="the outcome" />
                ) : (
                  <span className="muted">not read</span>
                )}
                {f.chapter && <>, chapter {f.chapter}</>}
                {f.signed_date && <>, signed {voteDate(f.signed_date)}</>}
                {veto.date && (
                  <>
                    , dated {voteDate(veto.date)}
                    {veto.source && (
                      <Info label="Where the veto's date was read" text={sourceWords(veto.source) ?? ""} />
                    )}
                  </>
                )}
                {actWords(f.act_check) && <span className="small since-note">{actWords(f.act_check)}</span>}
              </dd>
              {f.sponsors.length > 0 && (
                <>
                  <dt>Sponsors as printed</dt>
                  <dd>
                    {f.sponsors.map((s, j) => (
                      <span key={j}>
                        {j > 0 && sponsorSep(f.sponsors)}
                        {s.person_id ? (
                          <Link to={`/people/${encodeURIComponent(s.person_id)}`}>{s.member ?? s.name}</Link>
                        ) : (
                          <Read v={s.name} confidence={s.confidence} source={s.source} what={`“${s.name}”`} />
                        )}
                      </span>
                    ))}
                    <span className="small muted since-note">
                      A name linked is the one member of the session it fits; the others are as the form prints them.
                    </span>
                  </dd>
                </>
              )}
              <dt>{f.files.length === 1 ? "File" : "Files"}</dt>
              <dd>
                {f.files.map((x, j) => (
                  <span key={x.node_id}>
                    {j > 0 && ", "}
                    <WebLink href={x.source_url}>The {CHAMBER[x.collection] ?? x.collection}'s file</WebLink>
                  </span>
                ))}{" "}
                <span className="muted small">at Arizona Memory</span>
              </dd>
            </dl>
            {f.events.length > 0 && (
              <div className="table-wrap">
                <table className="stack-table">
                  <caption className="sr-only">What the file records of {label}, by date</caption>
                  <thead>
                    <tr>
                      <th>Date</th>
                      <th>Chamber</th>
                      <th>Step</th>
                      <th>Action</th>
                      <th className="r">Count</th>
                    </tr>
                  </thead>
                  <tbody>
                    {f.events.map((e, j) => (
                      <tr key={j}>
                        <td className="nowrap stack-head">
                          <Read
                            v={voteDate(e.date) ?? "no date"}
                            confidence={e.confidence}
                            source={e.source}
                            what="this step"
                          />
                        </td>
                        <td data-label="Chamber">{e.chamber ? (CHAMBER[e.chamber] ?? e.chamber) : "—"}</td>
                        <td className="stack-wide" data-label="Step">
                          {eventWords(e)}
                        </td>
                        <td data-label="Action">{e.action ?? ""}</td>
                        <td className="r nowrap" data-label="Count">
                          {e.counts ? (
                            <Read
                              v={e.counts.replace(/-/g, "–")}
                              confidence={e.counts_confidence}
                              source={e.source}
                              what="the count"
                            />
                          ) : (
                            ""
                          )}
                          {journalWords(e.floor_vote_check) && (
                            <span className="small muted since-note">{journalWords(e.floor_vote_check)}</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {veto.rest.length > 0 && (
              <ul className="small muted">
                {veto.rest.map((n, j) => (
                  <li key={j}>{n.charAt(0).toUpperCase() + n.slice(1).replace(/\.?$/, ".")}</li>
                ))}
              </ul>
            )}
          </div>
        );
      })}
    </section>
  );
}
