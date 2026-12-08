// A section the voters enacted or amended, as Legislative Council's Proposition 105 table lists it (get_section's
// and get_section_history's `voter_protected`): the measure and its kind, and the table's "later action" column,
// the acts the legislature has passed on the section since, each a link.
import { Fragment } from "react";
import { Link } from "react-router";
import { ordinal, tableDates } from "../format.ts";

export type VoterProtectedRow = {
  /** "Added", "Amended", "Repealed", "T & R to" */
  action: string;
  election: string;
  fund?: string | null;
  /** "I" an initiative, "R" a referred measure */
  type?: string | null;
  prop: string;
  later_action?: string | null;
};

/** A session law or measure the table's later-action column names, found in its text. */
export type LaterRef =
  | { kind: "act"; year: number; special: number | null; chapter: string; section: string | null }
  | { kind: "measure"; year: number; prop: string; section: string | null };

// "L11, Ch. 336, sec. 4", "L09, 3SS, Ch. 12, sec. 29", "L22 Ch. 171, sec. 1", "L12, Ch.170, sec. 2"; "2018 Prop. 306,
// sec. 1", "2024 Prop. 311 sec. 6"
const REF =
  /L(\d{2}),?\s*(?:(\d)SS,?\s*)?Ch\.\s*(\d+)(?:,?\s*sec\.\s*(\d+))?|(\d{4}) Prop\. (\d+)(?:,?\s*sec\.\s*(\d+))?/g;

const yearOf = (yy: string) => (Number(yy) >= 50 ? 1900 : 2000) + Number(yy);

/** The column's text as words and references, in order: a string is kept as written. */
export function laterRefs(text: string): (string | LaterRef)[] {
  const out: (string | LaterRef)[] = [];
  let at = 0;
  for (const m of text.matchAll(REF)) {
    if (m.index! > at) out.push(text.slice(at, m.index));
    out.push(
      m[3]
        ? { kind: "act", year: yearOf(m[1]), special: m[2] ? Number(m[2]) : null, chapter: m[3], section: m[4] ?? null }
        : { kind: "measure", year: Number(m[5]), prop: m[6], section: m[7] ?? null },
    );
    at = m.index! + m[0].length;
  }
  if (at < text.length) out.push(text.slice(at));
  return out;
}

/** The legislature sitting in a year: the 49th sat in 2009 and 2010. */
const legislatureIn = (year: number) => Math.floor((year - 1911) / 2);

/** Where a reference opens: an act's page (a special session's by its slug), or the measure's page. */
export function laterHref(r: LaterRef) {
  if (r.kind === "measure") return `/ballot-measures/${r.year}/${r.prop}`;
  const session = r.special
    ? `${ordinal(legislatureIn(r.year))}-legislature-${ordinal(r.special)}-special-session`
    : String(r.year);
  return `/acts/${session}/${encodeURIComponent(r.chapter)}`;
}

/** "Laws 2011, chapter 336, § 4"; "Laws 2009, third special session, chapter 12, § 29"; "Proposition 306 (2018), § 1". */
export function laterLabel(r: LaterRef) {
  const section = r.section ? `, § ${r.section}` : "";
  if (r.kind === "measure") return `Proposition ${r.prop} (${r.year})${section}`;
  const special = r.special ? `, ${ORDINAL_WORDS[r.special] ?? ordinal(r.special)} special session` : "";
  return `Laws ${r.year}${special}, chapter ${r.chapter}${section}`;
}

const ORDINAL_WORDS: Record<number, string> = {
  1: "first",
  2: "second",
  3: "third",
  4: "fourth",
  5: "fifth",
  6: "sixth",
  7: "seventh",
  8: "eighth",
  9: "ninth",
};

const DID: Record<string, string> = {
  Added: "added it",
  Amended: "amended it",
  Repealed: "repealed it",
  "T & R to": "transferred and renumbered it",
};

/** "The voters added it by Proposition 203 (2010), an initiative" (the link is added by the component). */
export function measureWords(r: VoterProtectedRow) {
  const kind = r.type === "I" ? ", an initiative" : r.type === "R" ? ", a referred measure" : "";
  return { did: DID[r.action] ?? `${r.action.toLowerCase()} it`, kind };
}

/** The later-action column in a sentence: whether the table lists later acts, or only a word. */
export function laterWords(later: string | null | undefined): "none" | "words" | "refs" {
  const t = (later ?? "").trim();
  if (!t) return "none";
  return laterRefs(t).some((p) => typeof p !== "string") ? "refs" : "words";
}

export function VoterProtection({ rows }: { rows: VoterProtectedRow[] | null | undefined }) {
  if (!rows?.length) return null;
  return (
    <div className="voter-protection">
      {rows.map((r, i) => {
        const { did, kind } = measureWords(r);
        const later = laterWords(r.later_action);
        return (
          <p key={i}>
            The voters {did} by{" "}
            <Link to={`/ballot-measures/${r.election}/${r.prop}`}>
              Proposition {r.prop} ({r.election})
            </Link>
            {kind}.{" "}
            {later === "none" ? (
              <>Legislative Council's Proposition 105 table lists no later act on it.</>
            ) : later === "words" ? (
              <>
                Legislative Council's Proposition 105 table lists it as{" "}
                {r.later_action!.trim().replace(/^\((.*)\)$/, "$1")}, without naming the act.
              </>
            ) : (
              <>
                Legislative Council's Proposition 105 table lists what has been done to it since:{" "}
                {laterRefs(r.later_action!.trim()).map((p, j) =>
                  typeof p === "string" ? (
                    <Fragment key={j}>{tableDates(p)}</Fragment>
                  ) : (
                    <Link key={j} to={laterHref(p)}>
                      {laterLabel(p)}
                    </Link>
                  ),
                )}
                .
              </>
            )}
          </p>
        );
      })}
    </div>
  );
}
