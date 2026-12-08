// Candidates' votes from the Secretary of State's canvasses (get_election_results), grouped into races.
import { WebLink } from "./WebLink.tsx";
import { KIND_NAME, MAPS, districtHref, mapOf, onCurrentMap } from "./District.tsx";
import { Failed, FailedInline } from "./Failed.tsx";
import { Caveats } from "./Envelope.tsx";
import { Info } from "./Info.tsx";
import { Skeleton } from "./Skeleton.tsx";
import { useTool } from "../api.ts";
import { isUnofficial, mcCased, num, ordinal, unofficialWords } from "../format.ts";
import { Link } from "react-router";

/** "2012 Special Primary" is "special-primary" in the address. */
export const electionKind = (name: string) =>
  name
    .replace(/^\d{4}\s+/, "")
    .toLowerCase()
    .replace(/\s+/g, "-");

/** The Elections page at this election, its legislative offices and this district. */
export function electionHref(c: Pick<Candidate, "election" | "election_year" | "office" | "district">) {
  const q = new URLSearchParams({ year: String(c.election_year) });
  const kind = electionKind(c.election);
  if (kind !== "general") q.set("election", kind);
  const group = officeGroup(c.office);
  if (group !== "legislature") q.set("office", group);
  if (c.district != null && group !== "statewide") q.set("district", String(c.district));
  return `/elections?${q}`;
}

/** Every race a legislator ran in, newest first: the legislative races linked to their roster entries, and any
 * other race (Congress, a statewide office) the index ties to the same person by name. */
export function PersonRaces({
  id,
  name,
  self,
  seats = [],
}: {
  id: string;
  /** the surname, for the name search that finds the other races */
  name: string;
  /** the page's full name, so a ballot name is shown only where it was printed differently */
  self?: string;
  seats?: Seat[];
}) {
  const res = useTool("get_election_results", { person_id: id });
  const named = useTool("find_person", { name });
  if (res.isPending || named.isPending) return <Skeleton label="Reading the races run…" shape="table" rows={4} />;
  // a failure keeps the section and its anchor, so the page's contents still lead here
  if (res.error)
    return (
      <section className="card" id="races">
        <h2>Ran for office</h2>
        <Failed what="the races run" error={res.error} retry={() => res.refetch()} />
      </section>
    );
  // the races tied by name failing would leave the list looking complete: said beside what loaded
  const namedFailed = named.error ? (
    <p className="small">
      <FailedInline what="the races tied to this person by name" retry={() => named.refetch()} />
    </p>
  ) : null;
  const rows = personRaceRows(
    id,
    res.data.result?.candidates ?? [],
    (named.data?.result?.candidacies as Candidate[] | undefined) ?? [],
  );
  if (!rows.length && !namedFailed) return null;
  return (
    <section className="card" id="races">
      <h2>Ran for office</h2>
      {namedFailed}
      <p className="small muted">
        The races in the Secretary of State's canvasses held (from 1978, earlier years in part) that the index ties to
        this person: legislative races through the rosters, and others by name. Each election opens with every
        candidate's votes.
      </p>
      <Caveats caveats={ownRaceNotes(res.data.caveats)} />
      <RacesTable rows={rows} seats={seats} self={self ?? name} />
    </section>
  );
}

/** The index counts a person's races as "candidates" ("1 of 14 candidates are an unofficial count"), which on their
 *  own page reads as fourteen people: there the notes count this person's races. */
export function ownRaceNotes<C extends { code: string; text: string }>(caveats: C[] = []): C[] {
  return caveats.map((c) => ({
    ...c,
    text: c.text
      .replace(
        /^(\d+) of (\d+) candidates are an unofficial count/,
        (_, n, m) => `${n} of this person's ${m} races ${n === "1" ? "is" : "are"} an unofficial count`,
      )
      .replace(
        /^(\d+) of (\d+) candidates' figures are not checked/,
        (_, n, m) => `${n} of this person's ${m} races ${n === "1" ? "has" : "have"} figures that are not checked`,
      ),
  }));
}

/** A legislature seat a person held, as their page's terms give it. */
export type Seat = {
  legislature: number;
  chamber: string;
  district: number | null;
  partial_term?: { joined_mid_term?: boolean; replaced?: string } | null;
};

/** A legislative race the row says was lost, for the seat the rosters show the person then held (the legislature
 * that sits from the January after the election): one of the two is misread, or the race is not this person's. */
export function seatConflict(
  c: Pick<Candidate, "winner" | "office" | "district" | "election_year"> & { race_winner_marked?: boolean | null },
  seats: Seat[],
) {
  if (c.winner || c.race_winner_marked !== true || c.district == null) return null;
  const chamber = /\bState Senator\b/i.test(c.office)
    ? "senate"
    : /\bState Representative\b/i.test(c.office)
      ? "house"
      : null;
  // the nth legislature sits from 1911 + 2n; a recall or special election in an odd year matches none
  const n = (c.election_year + 1 - 1911) / 2;
  return seats.find((s) => s.legislature === n && s.chamber === chamber && s.district === c.district) ?? null;
}

/** A person's legislative races and the other races tied to them, once each. */
export function personRaceRows(id: string, legislative: Candidate[], candidacies: Candidate[]) {
  const key = (c: Candidate) => [c.election, c.office, c.district ?? "", partyCode(c) ?? ""].join("|");
  const seen = new Set(legislative.map(key));
  return [...legislative, ...candidacies.filter((c) => c.person_id === id && !seen.has(key(c)))];
}

/** A looser-check row's note as a sentence, with what still stands: the total two readings bear out. */
export const readNoteWords = (note: string) =>
  `${note.charAt(0).toUpperCase()}${note.slice(1).replace(/\.?$/, ".")} The total is borne out by two readings and stands.`;

/** "KYRSTEN SINEMA", as some canvasses print a name, in the case the rest of the page uses. */
export const candidateName = (name: string) =>
  /[a-z]/.test(name) || !/[A-Z]{2}/.test(name)
    ? name
    : mcCased(
        name.toLowerCase().replace(/(^|[\s'(-])(\p{L})/gu, (_, pre: string, ch: string) => pre + ch.toUpperCase()),
      );

/** Races a candidate (or every candidate of a name) ran in, the latest first, a primary after its year's general;
 * with `named`, a column for the candidate, linked where the index ties them to a legislator. */
/** A name's words, lowered and sorted, letters only: "Kavanagh, John" and "JOHN KAVANAGH" come out the same. */
const nameKey = (n: string) =>
  n
    .toLowerCase()
    .replace(/[^\p{L}\s]/gu, " ")
    .split(/\s+/)
    .filter(Boolean)
    .toSorted()
    .join(" ");
export const sameName = (a: string, b: string) => nameKey(a) === nameKey(b);

export function RacesTable({
  rows,
  named = false,
  seats = [],
  self,
}: {
  rows: Candidate[];
  named?: boolean;
  seats?: Seat[];
  /** on a person's own page, their name: the ballot name is shown only where it was printed differently */
  self?: string;
}) {
  // a joint ticket is no other spelling of the name: its cell names the running mate
  const ticket = (c: Candidate) => ticketWords(c.candidate_printed, c.office);
  const ballotName = (c: Candidate) => {
    const t = ticket(c);
    return t ? t.replace(/^w/, "W") : candidateName(c.candidate_printed ?? c.candidate);
  };
  const differs = (c: Candidate) => !self || !sameName(ballotName(c), self);
  const showNames = !named && (!self || rows.some(differs));
  const races = rows.toSorted(
    (a, b) => b.election_year - a.election_year || Number(isPrimary(a.election)) - Number(isPrimary(b.election)),
  );
  return (
    <div className="table-wrap">
      <table className="stack-table">
        <thead>
          <tr>
            <th>Election</th>
            {named && <th>Candidate</th>}
            <th>Race</th>
            <th>Party</th>
            {showNames && <th>{self ? "Printed on the ballot as" : "Name on the ballot"}</th>}
            <th className="r">Votes</th>
            <th>Result</th>
          </tr>
        </thead>
        <tbody>
          {races.map((c) => {
            const held = seatConflict(c, seats);
            // a seat joined during the term (appointed after losing the race) is no contradiction
            const appointed = !!held?.partial_term?.joined_mid_term;
            return (
              <tr
                key={[c.election, c.office, c.district, partyCode(c), c.candidate].join("|")}
                className={held && !appointed ? "exception" : undefined}
              >
                <td className="nowrap stack-head">
                  <Link to={electionHref(c)}>
                    {c.election}
                    {/* one person can stand in two races of an election: the office tells the links apart */}
                    {c.office && (
                      <span className="sr-only">
                        {" "}
                        ({c.office}
                        {c.district ? `, district ${c.district}` : ""})
                      </span>
                    )}
                  </Link>
                </td>
                {named && (
                  <td data-label="Candidate">
                    {typeof c.person_id === "string" ? (
                      <Link to={`/people/${encodeURIComponent(c.person_id)}`}>{candidateName(c.candidate)}</Link>
                    ) : (
                      candidateName(c.candidate)
                    )}
                  </td>
                )}
                <td data-label="Race">{c.district != null ? `${c.office}, district ${c.district}` : c.office}</td>
                <td data-label="Party">{partyWord(partyCode(c), c.election_year)}</td>
                {showNames &&
                  (differs(c) ? (
                    <td data-label={self ? "Printed on the ballot as" : "Name on the ballot"}>{ballotName(c)}</td>
                  ) : (
                    <td className="stack-hide" />
                  ))}
                <td className="r" data-label="Votes">
                  {c.votes == null ? <span className="muted">not read</span> : num(c.votes)}
                </td>
                <td data-label="Result">
                  {isUnofficial(c) ? (
                    <span className="muted">{unofficialWords(c.as_of, c.checks)}, not canvassed</span>
                  ) : c.winner && !doubtfulWinner(c) ? (
                    <Result c={c} primary={isPrimary(c.election)} />
                  ) : (
                    <NotWon c={c} />
                  )}
                  {held &&
                    (appointed ? (
                      <div className="small muted exception-why">
                        Joined the seat later, during the {ordinal(held.legislature)} Legislature
                        {held.partial_term?.replaced ? `, succeeding ${held.partial_term.replaced}` : ""}.
                      </div>
                    ) : (
                      <div className="small exception-why">
                        Yet the rosters seat this person for district {held.district} in the {ordinal(held.legislature)}{" "}
                        Legislature: this result, or its tie to this person, may be misread.
                      </div>
                    ))}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/** The race a row ran in: the same election, office and district, and in a primary the same party's ballot. */
export const sameRace = (a: Candidate, b: Candidate) =>
  a.election === b.election &&
  a.office === b.office &&
  a.district === b.district &&
  (!isPrimary(a.election) || partyCode(a) === partyCode(b));

/** A winner the index filled in from the roster in a recall or special election: the member on the roster sat
 * before that election too, so the roster does not show they won it (Russell Pearce, recalled in 2011). */
export const doubtfulWinner = (c: Pick<Candidate, "winner" | "winner_by" | "election">) =>
  c.winner && c.winner_by === "roster" && /recall|special/i.test(c.election);

/** The rows with a doubtful winner unmarked where the canvass marks someone else the winner of the same race. */
export function settleWinners(rows: Candidate[]): Candidate[] {
  return rows.map((c) =>
    doubtfulWinner(c) && rows.some((r) => r !== c && r.winner && r.winner_by === "canvass" && sameRace(r, c))
      ? { ...c, winner: false, winner_by: null }
      : c,
  );
}

/** A candidate not marked a winner lost only where the race marks someone else; the canvass (as read) marks no
 * winner in some races (the Corporation Commission's, say), and there a missing mark is not read as a loss. */
function NotWon({ c }: { c: Candidate }) {
  // the index says whether the race marks a winner (4c3e888); only an older index needs the race read
  const known = typeof c.race_winner_marked === "boolean" && !doubtfulWinner(c);
  const res = useTool(
    "get_election_results",
    { year: c.election_year, office: c.office, district: c.district ?? undefined },
    { enabled: !known },
  );
  if (known) return c.race_winner_marked ? <>Lost</> : <span className="muted">No winner marked in this race</span>;
  const rows = settleWinners(res.data?.result?.candidates ?? []);
  const beaten = rows.some((r) => r.winner && sameRace(r, c) && r.candidate !== c.candidate);
  if (beaten) return <>Lost</>;
  if (res.isPending) return <span className="muted">Reading the race…</span>;
  // a failed call is said, not read as "No winner marked"; a doubtful winner's own mark is not shown either, since
  // the race it would be checked against could not be read
  if (res.error) return <FailedInline what="the race" retry={() => res.refetch()} />;
  // a doubtful winner no one else beat keeps its mark
  if (c.winner) return <Result c={c} primary={isPrimary(c.election)} />;
  return <span className="muted">No winner marked in this race</span>;
}

export type Candidate = {
  election: string;
  election_year: number;
  office: string;
  district: number | null;
  party: string | null;
  /** one code per party however the canvass printed it ("I" and "IND" are both IND), from the index's parties table
   * (041e8fc3, ed8c6b46); null where the row names no party, absent from an index built before it */
  party_code?: string | null;
  candidate: string;
  /** the name as the canvass was read, where the roster's spelling replaced a misreading (171f4f0) */
  candidate_printed?: string | null;
  write_in: boolean;
  winner: boolean;
  votes: number | null;
  counties: Record<string, number>;
  checked: boolean;
  checks: string | null;
  page: number | null;
  read: string | null;
  source_url: string | null;
  member_id: number | null;
  /** the person's id for get_person; a number (an internal row id) is not one and is not linked */
  person_id?: string | number | null;
  /** how many the race elects or nominates, where the index knows (4c3e888) */
  seats?: number | null;
  /** whether any row of this row's race is marked a winner (find_person and get_election_results(person_id), 4c3e888) */
  race_winner_marked?: boolean;
  /** why a general race has no winner, on each of its rows where the index says (e.g. a candidate's row unread) */
  race_note?: string | null;
  /** on a row settled by a looser check than two readings laid out alike: how, and what in it may be off */
  read_note?: string | null;
  /** how the winner is known: the canvass's mark, or worked out by the index (absent before it fills them) */
  winner_by?: "canvass" | "roster" | "general" | "votes" | "votes and officials" | null;
  /** "unofficial" on a row counted but not yet canvassed (the 2026 general until its canvass): no winner is marked
   * and the figures are not checked; "official" on a canvass row */
  status?: "official" | "unofficial" | null;
  /** when an unofficial count was taken, Arizona time ("2026-11-12T09:06:28-07:00"); absent on canvass rows */
  as_of?: string | null;
};

const WINNER_BY_SHORT: Record<string, string> = {
  roster: "by the roster",
  general: "by the general ballot",
  votes: "by the votes",
  "votes and officials": "by the votes and officials list",
};

const WINNER_BY: Record<string, string> = {
  roster: "The canvass marks no winner; this candidate is on the roster of the Legislature the election seated.",
  general: "The canvass marks no winner; this candidate is the party's candidate in that year's general election.",
  votes:
    "The canvass marks no winner; this candidate has the most votes in a one-seat race whose figures are all checked.",
  "votes and officials":
    "The canvass marks no winner; this candidate has one of the most votes, one for each seat, and is on the officials list of the next term.",
};

/** "Elected" or "Nominated", and where the index's own reading of a winner comes from. */
export function resultWords(c: Pick<Candidate, "winner" | "winner_by">, primary: boolean) {
  if (!c.winner) return null;
  const by = c.winner_by && c.winner_by !== "canvass" ? c.winner_by : null;
  return {
    word: primary ? "Nominated" : "Elected",
    short: by ? (WINNER_BY_SHORT[by] ?? null) : null,
    basis: by ? (WINNER_BY[by] ?? null) : null,
  };
}

/** The years whose canvasses are held (a fallback until the index lists them): every even year from 1996, and 2026's primary so far. */
export const ELECTION_YEARS = Array.from({ length: (2026 - 1996) / 2 + 1 }, (_, i) => 2026 - 2 * i);

export type OfficeGroup = "legislature" | "congress" | "statewide";
export const OFFICE_GROUPS: [OfficeGroup, string][] = [
  ["legislature", "Legislature"],
  ["congress", "Congress"],
  ["statewide", "Statewide offices"],
];

export function officeGroup(office: string): OfficeGroup {
  if (/^State (Senator|Representative)/i.test(office)) return "legislature";
  if (/^U\.?S\.? /i.test(office)) return "congress";
  return "statewide";
}

const PARTY: Record<string, string> = {
  DEM: "Democratic",
  REP: "Republican",
  LBT: "Libertarian",
  LIB: "Libertarian",
  GRN: "Green",
  IND: "Independent",
  RPA: "Reform",
  NOL: "No Labels",
  NON: "No party",
  NONE: "No party",
  // the codes the index's parties table expands from a canvass key or the same candidates' filings
  AEL: "Americans Elect",
  NPD: "No Party Designated",
  ND: "No designation",
  PBP: "People Before Profits",
  SW: "Socialist Workers",
  SWP: "Socialist Workers",
  I: "Independent",
  G: "Green",
  N: "No party",
};

/** A canvass's party code in words; a code not known here is shown as the canvass prints it. No Labels is the
 * Arizona Independent Party from 2026, renamed (azlex_tools/people/parties.py). */
export const partyWord = (code: string | null | undefined, year?: number | null) =>
  code === "NOL" && year != null && year >= 2026
    ? "Arizona Independent"
    : code
      ? (PARTY[code] ?? `Listed as “${code}”`)
      : "No party on the ballot";

/** A candidate's party as one code: the index's party_code where it has one, else the code as the canvass printed it
 * (an index built before party_code, or a printed code it reads as no party). Races and primaries group on this, so
 * "I" and "IND" are one party. */
export const partyCode = (c: Pick<Candidate, "party" | "party_code">) => c.party_code ?? c.party;

/** Where an unofficial count was read: the Secretary of State's results export (the file its results site links;
 * the build after 2026-11-20), else its results site. */
export const countSource = (rows: { read?: string | null }[]) =>
  rows.some((r) => r.read === "results export")
    ? "the Secretary of State's results export"
    : "the Secretary of State's results site";

/** A joint ticket as the results site prints it ("Katie Hobbs (DEM) / John Giles (PND)", for Governor and
 *  Lieutenant Governor) in words: "with John Giles, listed as “PND”, for Lieutenant Governor". Null when the
 *  printed name is no ticket. */
export function ticketWords(printed: string | null | undefined, office: string): string | null {
  const m = /^.+? \(([A-Z]{2,4})\) \/ (.+?) \(([A-Z]{2,4})\)$/.exec(printed ?? "");
  if (!m) return null;
  const word = partyWord(m[3]);
  const party = word.startsWith("Listed as") ? word.replace(/^L/, "l") : word;
  const second = / and (.+)$/.exec(office)?.[1];
  return `with ${candidateName(m[2])}, ${party}, ${second ? `for ${second}` : "on the same ticket"}`;
}

export type Race = {
  key: string;
  election: string;
  year: number;
  office: string;
  district: number | null;
  /** a primary's party; null for a general election */
  party: string | null;
  candidates: Candidate[];
  total: number;
};

/** A primary, or a presidential preference election: each party's candidates are a race of their own. */
const isPrimary = (election: string) => /primary|presidential preference/i.test(election);

/** Candidates grouped into races, in the canvass's order: a primary is one race per party. */
export function groupRaces(candidates: Candidate[]): Race[] {
  const races = new Map<string, Race>();
  for (const c of settleWinners(candidates)) {
    const party = isPrimary(c.election) ? partyCode(c) : null;
    const key = [c.election, c.office, c.district ?? "", party ?? ""].join("|");
    const r = races.get(key) ?? {
      key,
      election: c.election,
      year: c.election_year,
      office: c.office,
      district: c.district,
      party,
      candidates: [],
      total: 0,
    };
    r.candidates.push(c);
    r.total += c.votes ?? 0;
    races.set(key, r);
  }
  for (const r of races.values()) r.candidates.sort((a, b) => (b.votes ?? 0) - (a.votes ?? 0));
  return [...races.values()].toSorted(
    (a, b) =>
      officeRank(a.office) - officeRank(b.office) ||
      (a.district ?? 0) - (b.district ?? 0) ||
      (partyCode(a) ?? "").localeCompare(partyCode(b) ?? "") ||
      b.office.localeCompare(a.office), // "State Senator" before "State Representative"
  );
}

// Statewide offices in the order the constitution lists the executive, then the commission; legislators by
// district with the Senate first (the district is compared before the office for those).
const ORDER = [
  /^Governor/i,
  /^Secretary of State/i,
  /^Attorney General/i,
  /^State Treasurer|^Treasurer/i,
  /^Superintendent/i,
  /^State Mine Inspector|^Mine Inspector/i,
  /^Corporation Commission/i,
  /^U\.?S\.? Senator/i,
  /^U\.?S\.? Representative/i,
  /^State (Senator|Representative)/i,
];
export function officeRank(office: string) {
  const i = ORDER.findIndex((re) => re.test(office));
  return i < 0 ? ORDER.length - 1.5 : i;
}

/** How many a race elects or nominates, from its winner marks. */
export const seatsOf = (r: Race) => {
  // the index's own count where it gives one (4c3e888: 1 a one-seat office, 2 the House, a printed "Three Seats");
  // else as many as the race marks winners
  const given = Math.max(0, ...r.candidates.map((c) => c.seats ?? 0));
  return given || r.candidates.filter((c) => c.winner).length;
};

/** A race with no more names on the ballot than winners (write-ins aside): the vote was not a contest. */
export const unopposed = (r: Race) => {
  const seats = seatsOf(r);
  // only where the canvass itself marks the winners: a winner the index worked out may stand alone because rows
  // were filed elsewhere
  return (
    seats > 0 &&
    r.candidates.filter((c) => c.winner).every((c) => !c.winner_by || c.winner_by === "canvass") &&
    !missingCandidates(r) &&
    r.candidates.filter((c) => !c.write_in).length <= seats
  );
};

/** "State Senator, district 4", "Governor, Republican primary". */
export function raceName(r: Pick<Race, "office" | "district" | "party"> & { election?: string; year?: number }) {
  const office = r.district != null ? `${r.office}, district ${r.district}` : r.office;
  const contest = /presidential preference/i.test(r.election ?? "") ? "presidential preference" : "primary";
  return r.party ? `${office}, ${partyWord(r.party, r.year)} ${contest}` : office;
}

/** The Legislature an election chose: 2022's chose the 56th. */
export const legislatureElected = (year: number) => (year - 1910) / 2;

function DistrictLink({ r }: { r: Race }) {
  if (r.district == null) return null;
  const legislature = legislatureElected(r.year);
  const group = officeGroup(r.office);
  // a congressional district's page is held for the current map only; a legislative one from the 47th on
  const linkable =
    group === "legislature" ? mapOf(legislature) != null : group === "congress" && onCurrentMap(legislature);
  if (!linkable) return null;
  const kind = group === "legislature" ? "legislative" : "congressional";
  return (
    <Link className="small" to={districtHref(r.district, kind, legislature)}>
      {KIND_NAME[kind]} {r.district} on {mapOf(legislature)?.name ?? MAPS[0].name}
    </Link>
  );
}

const share = (votes: number | null, total: number) => (total > 0 && votes != null ? (100 * votes) / total : null);

/** The candidates whose figures keep a race's shares from being worked out: a total not read, or (a write-in
 * aside, whose few votes cannot move a share) a total the counties do not add up to. */
export const unreadRows = (r: Race) =>
  r.candidates.filter((c) => c.votes == null || (!c.checked && !c.write_in && !isUnofficial(c)));

/** Offices with one seat a race (the index's own list, azlex_tools/index.py _ONE_SEAT). */
const ONE_SEAT =
  /^(Governor|Secretary of State|Attorney General|State Treasurer|Treasurer|Superintendent|State Mine Inspector|Mine Inspector|U\.?S\.? Senator|U\.?S\.? Representative|State Senator)/i;

/** A one-seat general whose candidates look like part of the ballot: no Democrat or Republican, or two of
 * one of them. Rows filed under the wrong district leave a race like this (2012's 1st congressional). */
export function missingCandidates(r: Race) {
  if (isPrimary(r.election) || !/general/i.test(r.election) || !ONE_SEAT.test(r.office)) return false;
  const named = r.candidates.filter((c) => !c.write_in);
  const dem = named.filter((c) => partyCode(c) === "DEM").length;
  const rep = named.filter((c) => partyCode(c) === "REP").length;
  return dem + rep === 0 || dem > 1 || rep > 1;
}

const listNames = (names: string[]) =>
  names.length <= 2 ? names.join(" and ") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;

/** The race's answer in a line: who won, and in a one-seat race by how much, once every figure is read. */
export function verdictWords(r: Race): string {
  const primary = isPrimary(r.election);
  const verb = primary ? "Nominated" : "Elected";
  const winners = r.candidates.filter((c) => c.winner);
  const unread = unreadRows(r);
  const ranked = r.candidates.filter((c) => c.votes != null).toSorted((a, b) => (b.votes ?? 0) - (a.votes ?? 0));
  // a margin, or a leader, means something only where one candidate takes the seat
  const given = r.candidates.find((c) => c.seats != null)?.seats;
  const oneSeat = given != null ? given === 1 : ONE_SEAT.test(r.office);
  const margin = (a: Candidate, b: Candidate | undefined) => {
    if (!oneSeat || !b || a.votes == null || b.votes == null || unread.length) return "";
    const points = (100 * (a.votes - b.votes)) / r.total;
    return `, by ${num(a.votes - b.votes)} votes (${points.toFixed(1)} points) over ${candidateName(b.candidate)}`;
  };
  // a count before the canvass marks no winner: who leads, in a one-seat race, is the line's news
  if (r.candidates.length && r.candidates.every(isUnofficial)) {
    const when = unofficialWords(...r.candidates.flatMap((c) => [c.as_of, c.checks]));
    const lead = ranked[0];
    // where several take seats, the news is who holds them now and how far the last of them is ahead
    if (lead && !unread.length && given != null && given > 1 && ranked.length >= given) {
      const ahead = ranked.slice(0, given);
      const last = ahead[given - 1];
      const next = ranked[given];
      const names = listNames(ahead.map((c) => candidateName(c.candidate)));
      const seats = `the ${num(given)} seats`;
      if (!next)
        return `${when}: no winner is marked before the canvass; ${names} are the only candidates for ${seats}.`;
      const gap = (last.votes ?? 0) - (next.votes ?? 0);
      if (gap > 0)
        return `${when}: no winner is marked before the canvass; ${names} lead for ${seats}, ${candidateName(last.candidate)} by ${num(gap)} ${gap === 1 ? "vote" : "votes"} over ${candidateName(next.candidate)}.`;
    }
    if (!lead || unread.length || !oneSeat) return `${when}: no winner is marked before the canvass.`;
    return `${when}: no winner is marked before the canvass; ${candidateName(lead.candidate)} leads${margin(lead, ranked[1])}.`;
  }
  if (!winners.length) {
    // the index's own word on why a general has no winner (a row it could not read, the next holder not among them)
    const note = r.candidates.find((c) => c.race_note)?.race_note;
    if (note) return note;
    const lead = ranked[0];
    if (!lead || unread.length || !oneSeat) return "No winner is marked in what was read of the canvass.";
    return `No winner is marked in what was read of the canvass; ${candidateName(lead.candidate)} has the most votes${margin(lead, ranked[1])}.`;
  }
  const how = winners.every((c) => !c.winner_by || c.winner_by === "canvass")
    ? ""
    : ` (${winners.some((c) => c.winner_by === "canvass") ? "partly " : ""}worked out by the index, not marked in the canvass)`;
  if (winners.length === 1) {
    const w = winners[0];
    const next = ranked.find((c) => c !== w);
    return `${verb}: ${candidateName(w.candidate)}${margin(w, next)}${how}.`;
  }
  return `${verb}: ${listNames(winners.map((c) => candidateName(c.candidate)))}${how}.`;
}

export function RaceTable({
  race,
  level = 3,
  districtLink = true,
}: {
  race: Race;
  /** 4 under a page's own h3 (a district page's year headings) */
  level?: 3 | 4;
  /** false on the district's own page */
  districtLink?: boolean;
}) {
  const counties = [...new Set(race.candidates.flatMap((c) => Object.keys(c.counties)))].toSorted();
  const source = race.candidates.find((c) => c.source_url);
  const civic = race.candidates.find((c) => c.read === "civicAPI");
  const page = race.candidates.find((c) => c.page != null)?.page;
  const unchecked = race.candidates.filter((c) => !c.checked && !isUnofficial(c));
  const counting = race.candidates.some(isUnofficial);
  const unread = unreadRows(race);
  // rows settled by a looser check: the total stands, a county's figure may be off (marked in the county table)
  const looselyRead = race.candidates.filter((c) => c.read_note).length;
  const missing = missingCandidates(race);
  // many write-ins (five on 2018's governor ballot, most under 0.1%) fold into one line below the table
  const writeIns = race.candidates.filter((c) => c.write_in);
  const foldWriteIns = writeIns.length >= 3 && writeIns.every((c) => !c.winner);
  const rows = foldWriteIns ? race.candidates.filter((c) => !c.write_in) : race.candidates;
  const anyWinner = race.candidates.some((c) => c.winner);
  const primary = isPrimary(race.election);
  const id = `race-${race.key.replace(/[^\w-]+/g, "-")}`;
  const H = level === 4 ? "h4" : "h3";
  return (
    // under a district's year headings the same office recurs each election: the region's name carries the election
    <section
      className="race"
      {...(level === 4 ? { "aria-label": `${raceName(race)}, ${race.election}` } : { "aria-labelledby": id })}
    >
      <div className="race-head">
        <H id={id}>{raceName(race)}</H>
        {districtLink && <DistrictLink r={race} />}
      </div>
      <p className="race-verdict">{verdictWords(race)}</p>
      {missing && (
        <p className="small">
          <span className="flag">candidates may be missing</span> A one-seat general election should list a Democrat and
          a Republican once each; this one does not, so some of its rows may have been read under another race.
        </p>
      )}
      {unread.length > 0 && (
        <p className="small muted">
          No shares are given: {unread.length === 1 ? "one candidate's" : `${num(unread.length)} candidates'`} figures
          could not be {unread.some((c) => c.votes == null) ? "read" : "checked"} from the canvass.
        </p>
      )}
      {/* beside the notes rail a race's table scrolls in its wrapper, so a keyboard can reach and scroll it */}
      <div
        className="table-wrap"
        role="region"
        aria-label={`Votes for each candidate, ${raceName(race)}, ${race.election}`}
        tabIndex={0}
      >
        <table className="race-table">
          <caption className="sr-only">
            {raceName(race)}, {race.election}
          </caption>
          <thead>
            <tr>
              <th>Candidate</th>
              <th>Party</th>
              <th className="r">Votes</th>
              <th className="r">Share</th>
              <th aria-hidden="true" />
              <th>Result</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((c) => {
              const s = unread.length ? null : share(c.votes, race.total);
              return (
                <tr key={c.candidate + partyCode(c)} className={c.winner ? "race-winner" : undefined}>
                  <td>
                    {typeof c.person_id === "string" ? (
                      <Link to={`/people/${encodeURIComponent(c.person_id)}`}>{candidateName(c.candidate)}</Link>
                    ) : (
                      candidateName(c.candidate)
                    )}
                    {c.candidate_printed &&
                      c.candidate_printed !== c.candidate &&
                      (isUnofficial(c) ? (
                        // a joint ticket ("Katie Hobbs (DEM) / John Giles (PND)") as the results site prints it
                        <span className="muted small">
                          {" "}
                          ({ticketWords(c.candidate_printed, c.office) ?? `on the ballot as “${c.candidate_printed}”`})
                        </span>
                      ) : (
                        <span className="muted small"> (read from the canvass as “{c.candidate_printed}”)</span>
                      ))}
                    {c.write_in && <span className="muted small"> (write-in)</span>}
                    {!c.checked && !isUnofficial(c) && (
                      <>
                        {" "}
                        {/* the flag and its note wrap together, never the button alone on a line */}
                        <span className="flag-with-note">
                          <span className="flag">figures not checked</span>
                          {c.checks && (
                            <Info label={`Why ${c.candidate}'s figures are not checked`} text={checksWords(c.checks)} />
                          )}
                        </span>
                      </>
                    )}
                    {/* on a phone the party and result columns fold under the name (styles.css .race-table) */}
                    <div className="race-fold small">
                      <span className="muted">{partyWord(partyCode(c), c.election_year)}</span>
                      {resultWords(c, isPrimary(race.election)) && (
                        <span className="race-fold-result">
                          <Result c={c} primary={isPrimary(race.election)} />
                        </span>
                      )}
                    </div>
                  </td>
                  <td>{partyWord(partyCode(c), c.election_year)}</td>
                  <td className="r">
                    {c.votes == null ? <span className="muted small">not read</span> : num(c.votes)}
                  </td>
                  <td className="r">{s == null ? "—" : `${s.toFixed(1)}%`}</td>
                  <td className="race-bar-cell" aria-hidden="true">
                    {s != null && (
                      <span className="race-bar" aria-hidden="true">
                        <span style={{ width: `${s}%` }} />
                      </span>
                    )}
                  </td>
                  <td>
                    <Result c={c} primary={primary} />
                    {isUnofficial(c) && <span className="sr-only">Not yet canvassed</span>}
                    {anyWinner && !c.winner && (
                      // a blank cell says nothing to a screen reader
                      <span className="sr-only">{primary ? "Not nominated" : "Not elected"}</span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {foldWriteIns && (
        <details className="race-writeins small">
          <summary>
            Write-ins ({writeIns.length}): {num(writeIns.reduce((a, c) => a + (c.votes ?? 0), 0))} votes
          </summary>
          <ul className="plain">
            {writeIns.map((c) => (
              <li key={c.candidate + partyCode(c)}>
                {candidateName(c.candidate)}, {partyWord(partyCode(c), c.election_year)}, {num(c.votes)}
              </li>
            ))}
          </ul>
        </details>
      )}
      {unopposed(race) && (
        <p className="small muted">
          Unopposed on the ballot:{" "}
          {seatsOf(race) === 1 ? "one candidate for the seat" : "no more candidates than seats"}
          {race.candidates.some((c) => c.write_in) ? ", write-ins aside" : ""}.
        </p>
      )}
      {seatsOf(race) > 1 && (
        <p className="small muted">
          {isPrimary(race.election) ? "Nominates" : "Elects"} {seatsOf(race)}: each voter could choose up to{" "}
          {seatsOf(race)}, so a share is of all the votes cast in the race.
        </p>
      )}
      {counties.length > 1 && (
        <details className="race-counties">
          <summary>
            Votes by county
            {looselyRead > 0 && (
              <span className="muted small">
                {" "}
                ({looselyRead === 1 ? "one candidate's" : `${num(looselyRead)} candidates'`} county figures read with
                some doubt)
              </span>
            )}
          </summary>
          <div className="table-wrap" role="region" aria-label={`Votes by county, ${raceName(race)}`} tabIndex={0}>
            <table>
              <thead>
                <tr>
                  <th>County</th>
                  {race.candidates.map((c) => (
                    <th key={c.candidate + partyCode(c)} className="r">
                      {c.read_note ? (
                        <>
                          <span className="unsure">{c.candidate}</span>
                          <Info
                            label={`How ${c.candidate}'s county figures were read`}
                            text={readNoteWords(c.read_note)}
                          />
                        </>
                      ) : (
                        c.candidate
                      )}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {counties.map((county) => (
                  <tr key={county}>
                    <td>{county}</td>
                    {race.candidates.map((c) => (
                      <td key={c.candidate + partyCode(c)} className="r">
                        {num(c.counties[county])}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
      <p className="small muted">
        {unchecked.length > 0 && "The flagged figures could not be checked against the canvass's totals. "}
        {counting &&
          `These are the votes counted so far, as ${civic ? "civicAPI" : countSource(race.candidates)} showed them; the official canvass replaces them. `}
        {/* civicAPI's terms ask to be named or linked wherever its figures appear */}
        {civic?.source_url && counting ? (
          <>
            <WebLink href={civic.source_url}>civicAPI's count of this race</WebLink> (
            <a href="https://civicapi.org" target="_blank" rel="noreferrer">
              civicapi.org
            </a>
            )
          </>
        ) : source?.source_url && counting ? (
          <WebLink href={source.source_url}>{countSource(race.candidates).replace(/^the/, "The")}</WebLink>
        ) : source?.source_url ? (
          // the index gives the page in the link (5e408fe: "…Canvass2012GE.pdf#page=4"); an older one gives it apart
          <WebLink
            href={
              source.page && !source.source_url.includes("#")
                ? `${source.source_url}#page=${source.page}`
                : source.source_url
            }
          >
            The Secretary of State's canvass{source.page ? `, page ${source.page}` : ""}
          </WebLink>
        ) : (
          page != null && (
            <>
              From the Secretary of State's {race.election} canvass, page {page}.
            </>
          )
        )}
      </p>
    </section>
  );
}

/** A canvass check as a sentence: "no TOTAL" says the canvass prints no total for the candidate. */
export function checksWords(checks: string) {
  if (/^no TOTAL$/i.test(checks)) return "The canvass prints no total for this candidate.";
  const m = /^counties sum to ([\d,]+), TOTAL ([\d,]+)$/i.exec(checks);
  if (m) return `The counties add up to ${m[1]}, but the canvass prints a total of ${m[2]}.`;
  return checks;
}

function Result({ c, primary }: { c: Candidate; primary: boolean }) {
  const r = resultWords(c, primary);
  if (!r) return null;
  return (
    <>
      {r.word}
      {r.short && <span className="muted small"> {r.short}</span>}
      {r.basis && <Info label={`How ${candidateName(c.candidate)}'s result is known`} text={r.basis} />}
    </>
  );
}
