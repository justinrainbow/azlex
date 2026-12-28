const nf = new Intl.NumberFormat("en-US");

export const ordinal = (n: number) => {
  const s = ["th", "st", "nd", "rd"],
    v = n % 100;
  return n + (s[(v - 20) % 10] || s[v] || s[0]);
};

const words = (s: string) =>
  s
    .split("-")
    .map((w) => w[0].toUpperCase() + w.slice(1))
    .join(" ");

/** A Scots surname's inner capital restored after a name is cased ("Mccomish", "mcfarland" → "McComish",
 * "McFarland"); one rule for every name the pages case, in names, titles and sponsors. */
export const mcCased = (s: string) => s.replace(/\bMc(\p{L})/gu, (_, ch: string) => `Mc${ch.toUpperCase()}`);

/** "1st Legislature, 2nd Special Session", from a sessions row or, when it has no name, its slug. */
export function sessionName(r: { slug: string; legislature?: number | null; session?: string | null }) {
  if (r.legislature && r.session) return `${ordinal(r.legislature)} Legislature, ${r.session}`;
  const [leg, rest] = r.slug.split("-legislature-");
  return rest ? `${leg} Legislature, ${words(rest)}` : r.slug;
}

/** The year a regular session sat, from its slug: the 1st Legislature's in 1912, then the 1st regular session of
 * the nth in 1911 + 2n and the 2nd a year later. Null for a special session, whose year the slug does not fix. */
export function regularSessionYear(slug: string): number | null {
  const m = /^(\d+)(?:st|nd|rd|th)-legislature-(1st|2nd)-regular-session$/.exec(slug);
  if (!m) return null;
  const n = Number(m[1]);
  return (n === 1 ? 1912 : 1911 + 2 * n) + (m[2] === "2nd" ? 1 : 0);
}

export const num = (n: unknown) => (typeof n === "number" ? nf.format(n) : "—");

export function bytes(n: number | null | undefined): string {
  if (n == null) return "—";
  const units = ["B", "KB", "MB", "GB"];
  let i = 0;
  let v = n;
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024;
    i++;
  }
  return `${v.toFixed(i ? 1 : 0)} ${units[i]}`;
}

export function ago(iso: string, now = Date.now()): string {
  const s = Math.round((now - Date.parse(iso)) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} d ago`;
}

const AZ_TIME = new Intl.DateTimeFormat("en-US", {
  dateStyle: "medium",
  timeStyle: "short",
  timeZone: "America/Phoenix",
});

/** A moment (a build, a refresh) in Arizona time, named, whatever zone the reader's browser is in. */
export const when = (iso: string | null | undefined) => {
  // a date with no time is a calendar day, not midnight UTC (which is the day before in Arizona)
  if (iso && /^\d{4}-\d\d-\d\d$/.test(iso)) return voteDate(iso) ?? iso;
  const t = iso ? new Date(iso) : null;
  return t && !Number.isNaN(t.getTime()) ? `${AZ_TIME.format(t)}, Arizona time` : "not recorded";
};

/** The day alone of a moment, in Arizona: "Nov 16, 2026" (a forecast's finish, where the hour is no promise). */
export const whenDay = (iso: string | null | undefined) => {
  if (iso && /^\d{4}-\d\d-\d\d$/.test(iso)) return voteDate(iso) ?? iso;
  const t = iso ? new Date(iso) : null;
  return t && !Number.isNaN(t.getTime()) ? AZ_DAY.format(t) : "not recorded";
};
const AZ_DAY = new Intl.DateTimeFormat("en-US", { dateStyle: "medium", timeZone: "America/Phoenix" });

/** A date as a volume prints it ("JANUARY 9 2023", "January 9, 2023") in the page's own form: "January 9, 2023". */
export function printedDate(s: string | null | undefined): string {
  if (!s) return "";
  const m = /^([A-Za-z]+)\.?\s+(\d{1,2}),?\s+(\d{4})$/.exec(s.trim());
  if (!m) return s;
  const month = m[1].charAt(0).toUpperCase() + m[1].slice(1).toLowerCase();
  return `${month} ${Number(m[2])}, ${m[3]}`;
}

/** Whether "YYYY-MM-DD" names a day the calendar has. */
export const realDay = (d: string) => {
  const t = new Date(`${d}T00:00:00Z`);
  return !Number.isNaN(t.getTime()) && t.toISOString().slice(0, 10) === d;
};
const DAY = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });
/** An ISO day ("2023-01-09") as a reader writes it ("Jan 9, 2023"); anything else as given. */
export const voteDate = (d: string | null) =>
  d && /^\d{4}-\d\d-\d\d$/.test(d)
    ? realDay(d)
      ? DAY.format(new Date(d))
      : // a day no calendar has ("2008-02-30", "2008-13-01") is kept as printed, never rolled into the next month or
        // thrown on
        d
    : // a date kept as the page printed it, less its comma ("May 12 2025", a veto letter's)
      (d?.replace(/^([A-Z][a-z]+\.? \d{1,2}) (\d{4})$/, "$1, $2") ?? d);

/** A sentence from the index with its machine dates ("2008-06-16") put in the reader's words ("Jun 16, 2008"). */
export const datesInWords = (text: string) => text.replace(/\b\d{4}-\d\d-\d\d\b/g, (d) => voteDate(d) ?? d);

/** Legislative Council's Table of Sections Affected marks a section's own effective date with codes ("E (5/3/17)",
 * "G (RET)", "COND", "P105"). The parser keeps the mark as the row's clause; the reader gets it in words, or null
 * when the clause is the act's own sentence. */
export function councilMark(clause: string | null | undefined): string | null {
  const m = clause?.match(/^Legislative Council's Table of Sections Affected:\s*(.*)$/);
  if (!m) return null;
  const parts: string[] = [];
  for (const t of m[1].matchAll(/COND|RET|P\d{3}|E\b|G\b|C\b|\d{1,2}\/\d{1,2}\/\d{2,4}|[*∗]/g)) {
    const code = t[0];
    if (code === "E") parts.push("an emergency measure");
    else if (code === "G") parts.push("effective on the general date");
    else if (code === "RET") parts.push("retroactive");
    else if (code === "C" || code === "COND") parts.push("conditional");
    else if (code === "P105") parts.push("under Proposition 105 (voter protection)");
    else if (code === "P108") parts.push("under Proposition 108 (a two-thirds vote)");
    else if (code.startsWith("P")) parts.push(`under Proposition ${code.slice(1)}`);
    else if (code === "*" || code === "∗") parts.push("footnoted in the table");
    else {
      const [mo, d, y] = code.split("/").map(Number);
      // a two-digit year is the century's ("5/3/17" is 2017); four digits are the year as printed ("0000" no year)
      const year = code.split("/")[2].length <= 2 ? (y >= 50 ? 1900 + y : 2000 + y) : y;
      const iso = `${year}-${String(mo).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
      // a day no calendar has ("25/50/75", a misread) is given as the table prints it
      parts.push(`effective ${realDay(iso) ? voteDate(iso) : code}`);
    }
  }
  return parts.length ? `Legislative Council's table marks it ${parts.join(", ")}.` : "Legislative Council's table.";
}

/** Dates a table writes "1/1/33" or "12/31/1999" in words: "Jan 1, 2033", "Dec 31, 1999" (a two-figure year from 1950). */
export const tableDates = (text: string) =>
  text.replace(/\b(\d{1,2})\/(\d{1,2})\/(\d{2,4})\b/g, (_, m, d, y) => {
    const year = y.length === 4 ? Number(y) : (Number(y) >= 50 ? 1900 : 2000) + Number(y);
    const iso = `${year}-${m.padStart(2, "0")}-${d.padStart(2, "0")}`;
    // a day no calendar has is left as the table prints it, not made into a date that never was
    return realDay(iso) ? (voteDate(iso) ?? _) : _;
  });

/** An act passed by the two-thirds vote art. IX, sec. 22 requires of a revenue measure, in place of "emergency clause". */
export const TWO_THIRDS_WORDS = "on signature: two-thirds vote, Ariz. Const. art. IX, § 22";

/** How an act's or a section's effective date was set, in the reader's words: the index's "emergency" is the
 * emergency clause (in force when signed), "stated" a date the act itself gives, "conditional" a date that depends
 * on a condition, "retroactive" a date before the act; "general" (the session's ordinary date) says nothing. An
 * "emergency" act whose clause is in fact the two-thirds vote a revenue measure needs (`enactment_requirement`, the
 * Constitution's art. IX, sec. 22) took effect on signature too, but the act as enacted prints no emergency clause. */
export function effectiveKindWords(
  kind: string | null | undefined,
  enactmentRequirement?: string | null,
): string | null {
  switch (kind) {
    case "emergency":
      return enactmentRequirement ? TWO_THIRDS_WORDS : "emergency clause";
    case "stated":
      return "the date the act states";
    case "conditional":
      return "on a condition";
    case "retroactive":
      return "retroactive";
    case "proclamation":
      return "on the governor's proclamation";
    // a referred resolution the voters rejected (builds from 2026-12-05)
    case "rejected":
      return "rejected by the voters";
    // a measure the volume says never reached the ballot (1990's Prop 303, not certified)
    case "not_on_ballot":
      return "never put to the voters";
    case null:
    case undefined:
    case "general":
      return null;
    default:
      return kind;
  }
}

/** The newest regular session the build holds acts for ("57th-legislature-2nd-regular-session"), from the manifest's
 * session list, which runs oldest to newest; null for a manifest without one. */
export function latestRegularSession(manifest: { sessions_with_acts?: { slug: string }[] } | null | undefined) {
  const list = manifest?.sessions_with_acts ?? [];
  for (let i = list.length - 1; i >= 0; i--) if (list[i].slug.endsWith("-regular-session")) return list[i].slug;
  return null;
}

/** A data licence's code in words, with where to read it: "CC0-1.0" is a public-domain dedication. */
export function licenseWords(code: string | null | undefined): { words: string; href: string | null } {
  if (!code) return { words: "a licence the build does not name", href: null };
  if (/^CC0/i.test(code))
    return { words: "CC0 1.0, a public-domain dedication", href: "https://creativecommons.org/publicdomain/zero/1.0/" };
  if (/^MIT$/i.test(code)) return { words: "the MIT licence", href: "https://opensource.org/license/mit" };
  return { words: code, href: null };
}

const SHORT_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** An election result counted but not yet canvassed (the Secretary of State's results site on election night and
 * after); the canvass replaces it. */
export const isUnofficial = (x: { status?: string | null } | null | undefined) => x?.status === "unofficial";

/** "Unofficial count, as of Nov 12" from whatever note carries the as-of date (an ISO date, or "November 12, 2026");
 * without one, "Unofficial count". */
export function unofficialWords(...notes: (string | null | undefined)[]): string {
  for (const t of notes) {
    if (!t) continue;
    const iso = /\b(\d{4})-(\d{2})-(\d{2})(?!\d)/.exec(t);
    if (iso) return `Unofficial count, as of ${SHORT_MONTHS[Number(iso[2]) - 1]} ${Number(iso[3])}`;
    const named = /\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? (\d{1,2})\b/.exec(t);
    if (named) return `Unofficial count, as of ${named[1]} ${Number(named[2])}`;
  }
  return "Unofficial count";
}

const IN_RANGE =
  /^inferred from the range the act repeals \((\S+) through (\S+)\)(?:; the section is known from (.+))?$/;

/** A repeal the index adds for a decimal section inside a range an act repeals in full (the act prints the range, not
 *  the number), in the reader's words; null for any other basis. */
export function rangeBasisWords(basis: string | null | undefined): string | null {
  const m = IN_RANGE.exec(basis ?? "");
  if (!m) return null;
  return `not named in the act: it lies inside the range the act repeals (§§ ${m[1]} through ${m[2]})${m[3] ? `, and is known from ${m[3]}` : ""}`;
}

/** The moment of a count as the index stamps it ("2026-11-12T09:06:28-07:00", Arizona's own clock) in words:
 *  "Nov 12, 2026 at 9:06 am, Arizona time"; null where the stamp has no time of day. */
export function countMoment(stamp: string | null | undefined): string | null {
  const m = /^(\d{4}-\d\d-\d\d)T(\d\d):(\d\d)(?::\d\d(?:\.\d+)?)?(Z|[+-]\d\d:?\d\d)?$/.exec(stamp ?? "");
  if (!m || !voteDate(m[1])) return null;
  // a stamp with another offset than Arizona's (-07:00, all year) is moved to Arizona time first; one with none is
  // taken as Arizona's own
  let [day, hh, mm] = [m[1], Number(m[2]), m[3]];
  if (m[4] && !/^-07:?00$/.test(m[4])) {
    const t = new Date(`${m[1]}T${m[2]}:${m[3]}:00${m[4] === "Z" ? "Z" : m[4]}`);
    if (Number.isNaN(t.getTime())) return null;
    const az = new Date(t.getTime() - 7 * 3600_000).toISOString();
    [day, hh, mm] = [az.slice(0, 10), Number(az.slice(11, 13)), az.slice(14, 16)];
  }
  return `${voteDate(day)} at ${hh % 12 || 12}:${mm} ${hh < 12 ? "am" : "pm"}, Arizona time`;
}

const MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];

/** Whether a veto letter's printed date ("July 18 1992") falls within three days of the day an act was signed
 *  ("1992-07-18"). An item-veto letter is written as the Governor signs the bill, so a letter filed under an act's
 *  bill number (read from the scan by OCR) but dated weeks from its signing may belong to another bill. False where
 *  either date is missing or unread: the match is then not borne out. */
export function signedWithLetter(letterDate: string | null | undefined, signed: string | null | undefined): boolean {
  const m = /^([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2}),?\s+(\d{4})$/.exec(letterDate?.trim() ?? "");
  const month = m ? MONTHS.indexOf(m[1].toLowerCase()) : -1;
  if (!m || month < 0 || !/^\d{4}-\d\d-\d\d$/.test(signed ?? "")) return false;
  const letter = Date.UTC(Number(m[3]), month, Number(m[2]));
  return Math.abs(letter - Date.parse(`${signed}T00:00:00Z`)) <= 3 * 86_400_000;
}

/** A link from the data, kept only where it is a web address (http or https): a "javascript:" or other scheme a
 * source might carry is never made a link. */
export const webHref = (url: string | null | undefined) => (url && /^https?:\/\//i.test(url.trim()) ? url : undefined);

const MONTH_ABBR = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];

/** A veto letter's date as printed ("February 16 2023") as a day ("2023-02-16"), so it reads like every other date
 * on the page; a date it cannot read stays as printed. */
export function printedDay(s: string | null | undefined): string | null {
  if (!s) return null;
  const m = /^([A-Za-z]+)\.?\s+(\d{1,2}),?\s+(\d{4})$/.exec(s.trim());
  const month = m ? MONTH_ABBR.indexOf(m[1].slice(0, 3).toLowerCase()) : -1;
  if (!m || month < 0) return s;
  const iso = `${m[3]}-${String(month + 1).padStart(2, "0")}-${m[2].padStart(2, "0")}`;
  return realDay(iso) ? iso : s;
}

/** A served citation's special session written out, as the history's rows name it: "Laws 1984, 3rd S.S., ch. 1" →
 * "Laws 1984, 3rd Special Session, ch. 1", and the spelled "Laws 1981, 2nd S.S., chapter 2" likewise. */
export const specialSessionWords = (text: string) =>
  text.replace(
    /\bLaws (\d{4}), (?:(\d+(?:st|nd|rd|th)) )?S\.S\., (?=ch\. |chapter )/g,
    // the three special sessions whose volumes print no ordinal (1912, 1920, 1922): "Laws 1912, S.S., ch. 5"
    (_, year: string, nth?: string) => `Laws ${year}, ${nth ? `${nth} ` : ""}Special Session, `,
  );

/** A session's slug as the special session it names, or null for a regular one: "3rd Special Session" from
 * "39th-legislature-3rd-special-session", and "Special Session" from "1st-legislature-special-session" (1912, 1920 and
 * 1922 had one each, printed with no ordinal; in 1912 chapters 1 to 84 are each two acts, one of each session). */
/** A basis note's column names in words (the build writes "applies_from from the act's own clause, sec. 2: …" and a
 * review's "new_number read as 73-7409; …"); the server's later wording passes through unchanged. */
export const basisFieldWords = (text: string) =>
  text
    .replace(/\bapplies_from from the act's own clause\b/g, "the day it applies from, from the act's own clause")
    .replace(/\bnew_number read as\b/g, "the new number read as");

export function specialSessionOf(slug: string | null | undefined): string | null {
  const m = /-legislature-(?:(\d+(?:st|nd|rd|th))-)?special-session$/.exec(slug ?? "");
  return m ? `${m[1] ? `${m[1]} ` : ""}Special Session` : null;
}
