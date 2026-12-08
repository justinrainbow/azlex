// How a session's dates are known, in a reader's words (coverage's and get_legislature's session rows): the
// convened and sine die dates' sources, and the general effective date's. The sessions list and a session's page
// both say it this way.

/** A convened or sine die date's source as a qualifier beside it; null for the printed volume, the usual case. */
export function dateSourceWords(source: string | null | undefined): string | null {
  if (!source || source === "volume") return null;
  if (source === "unverified") return "not yet verified";
  if (source === "news") return "news reports";
  if (source === "journal") return "the journal";
  return source;
}

/** The general effective date's source, short (a table cell) or long (a session's page). */
export function effectiveSourceWords(source: string | null | undefined, long = false): string | null {
  if (source === "computed")
    return long ? "the 91st day after adjournment, worked out rather than printed" : "91 days after sine die";
  if (source === "printed") return long ? "as the session laws print it" : "as printed";
  if (source === "council") return long ? "as Legislative Council gives it" : "Legislative Council's date";
  if (source === "none" || !source) return null;
  return source;
}

/** A session with no general effective date because Legislative Council gives none (a special session, 1989 on). */
export const noGeneralDate = (r: {
  general_effective_date?: string | null;
  general_effective_date_source?: string | null;
}) => !r.general_effective_date && r.general_effective_date_source === "none";

/** Legislative Council's note on a session's effective dates ("Referred to the ballot by the people and was
 * rejected …", "Effective upon the Governor's signature …"), as Council writes it, or null. */
export const councilNote = (r: { council_note?: string | null } | null | undefined) => {
  const n = r?.council_note?.trim();
  return n ? n : null;
};
