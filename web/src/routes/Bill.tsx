// One bill in one session: its sponsors, what became of it (an act, a veto) and every floor roll call the
// journals print on it, each opening to the names on either side.
import { BillFile, vetoNote } from "../components/BillFile.tsx";
import { Link, useParams } from "react-router";
import { Failed } from "../components/Failed.tsx";
import { useTool } from "../api.ts";
import { CommitteeVoteTable, aboutBill, fromReport, type CommitteeVote } from "../components/CommitteeVotes.tsx";
import { BillVersions } from "../components/BillVersions.tsx";
import { Caveats } from "../components/Envelope.tsx";
import { NarrowNotes, NarrowWarnings } from "../components/Entry.tsx";
import { FactSheets } from "../components/FactSheets.tsx";
import { FiscalEstimateRow, FiscalNotes } from "../components/FiscalNotes.tsx";
import { Amendments } from "../components/Amendments.tsx";
import { partiesOf } from "../components/Hemicycle.tsx";
import { Skeleton } from "../components/Skeleton.tsx";
import { actHref, actLabel, quiet } from "../components/Text.tsx";
import {
  RollCall,
  SponsorLine,
  billHref,
  billLabel,
  indexTitle,
  noteCut,
  noteParts,
  sponsorsHeld,
  subjectQuery,
  type Sponsor,
  type Vote,
} from "../components/Votes.tsx";
import { Fragment } from "react";
import { num, printedDay, sessionName, voteDate } from "../format.ts";

const THIS_YEAR = new Date().getFullYear();
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** How many of an act's sections were vetoed: its rows can name one section more than once (a section and its
 * subsection, or two readings). */
export const vetoedSections = (items: { act_section?: string | null; section?: string | null }[]) =>
  new Set(items.map((v) => v.act_section ?? v.section ?? "")).size;

/** A run of years in words: "1997 to 2002", "2009". */
const runWords = ([a, b]: [number, number]) => (a === b ? String(a) : `${a} to ${b}`);
const listWords = (xs: string[]) => (xs.length > 1 ? `${xs.slice(0, -1).join(", ")} and ${xs.at(-1)}` : (xs[0] ?? ""));

/** The roll calls' years held, each chamber's, from coverage's floor_votes.years: "the Senate for 1997 to 2002 and
 * 2007 to 2025, and the House for 1997 to 2002, 2009 and 2014 to 2025". */
export function floorYearsWords(years: Record<string, [number, number][]>) {
  const chamber = (c: string, name: string) =>
    years[c]?.length ? `the ${name} for ${listWords(years[c].map(runWords))}` : null;
  return [chamber("senate", "Senate"), chamber("house", "House")].filter(Boolean).join(", and ");
}

/** A bill's veto page. */
const vetoHref = (slug: string, b: string) => `/vetoes/${encodeURIComponent(slug)}/${encodeURIComponent(b)}`;

/** A date in a vitals cell, its year under it. */
function Dated({ iso }: { iso: string }) {
  const words = voteDate(iso) ?? iso;
  const [md, y] = words.split(/,\s*/);
  return (
    <>
      {md}
      {y && <small>{y}</small>}
    </>
  );
}

/** What became of a bill, in a sentence from what is held: its act (signed or not, sections vetoed), or its veto, or
 * neither held; then how many floor roll calls the record holds on it. "It became law as Laws 2023, ch. 133, signed
 * May 11, 2023; the record holds 4 floor roll calls on it." */
export function billFinding({
  act,
  vetoDates,
  vetoedSectionCount = 0,
  rollCalls,
  fileVeto: filed = null,
  pending = false,
}: {
  act?: { label: string; signed?: string | null; withoutSignature?: boolean; overridden?: boolean } | null;
  vetoDates?: (string | null)[];
  vetoedSectionCount?: number;
  rollCalls: number;
  /** no veto letter held, but the bill file records a veto: its date, where the file gives one (1970s-90s files) */
  fileVeto?: { date: string | null } | null;
  /** the session has not ended (its year is this year or later and no sine die is held) */
  pending?: boolean;
}) {
  let fate: string;
  if (act) {
    // over a veto, a signing date (if one is held) is not how it became law
    if (act.overridden) fate = `It became law over the governor's veto as ${act.label}`;
    else {
      fate = `It became law as ${act.label}`;
      if (act.withoutSignature) fate += " without the governor's signature";
      else if (act.signed) fate += `, signed ${voteDate(act.signed) ?? act.signed}`;
    }
    if (vetoedSectionCount)
      fate += `, ${vetoedSectionCount === 1 ? "one section" : `${num(vetoedSectionCount)} sections`} vetoed`;
  } else if (vetoDates?.length) {
    const day = vetoDates.map((d) => (d ? voteDate(d) : null)).find(Boolean);
    fate = `The governor vetoed it${day ? ` on ${day}` : ""}`;
  } else if (filed) {
    const day = filed.date ? voteDate(filed.date) : null;
    fate = `The governor vetoed it${day ? ` on ${day}` : ""}, as its bill file records (no veto letter is held)`;
  } else
    fate = pending
      ? "The session has not ended, so no act or veto is held for it yet"
      : "No act or veto of this session is held for it";
  const votes = rollCalls
    ? `; the record holds ${rollCalls === 1 ? "one floor roll call" : `${num(rollCalls)} floor roll calls`} on it`
    : "";
  return `${fate}${votes}.`;
}

/** The veto a bill file records ("vetoed"), with the date its note gives: the bill page's fate where no veto letter
 * or act is held (1975 SB1156). */
export function fileVeto(files?: { outcome?: string | null; notes?: string[] | null }[] | null) {
  const f = files?.find((x) => x.outcome === "vetoed");
  return f ? { date: vetoNote(f.notes ?? []).date } : null;
}

/** Whether the bill became law over a veto: its file says so, or both chambers passed a motion to override. */
export function overridden(
  votes: { chamber?: string | null; motion?: string | null; outcome?: string | null }[],
  files?: { outcome?: string | null }[] | null,
) {
  if (files?.some((f) => f.outcome === "veto overridden")) return true;
  const passed = new Set(
    votes.filter((v) => /overrid/i.test(v.motion ?? "") && v.outcome === "passed").map((v) => v.chamber),
  );
  return passed.has("senate") && passed.has("house");
}

/** A bill's short title from its versions, the latest first ("permanent early voting list"), capitalised. */
export function versionTitle(versions: { title?: string | null; bill_title?: string | null }[]): string | null {
  const t = versions.toReversed().find((v) => v.bill_title || v.title);
  const words = t?.bill_title || t?.title;
  return words ? cap(words) : null;
}

export function Bill() {
  const { session = "", bill = "" } = useParams();
  const votes = useTool("get_floor_votes", { year_or_slug: session, bill });
  const sponsors = useTool("get_sponsors", { year_or_slug: session, bill });
  const act = useTool("get_act", { year_or_slug: session, bill });
  // the years the index holds roll calls for, said where this bill has none
  const coverage = useTool("coverage", {});
  const floorYears = (coverage.data?.result as any)?.floor_votes?.years as
    | Record<string, [number, number][]>
    | undefined;
  const committee = useTool("get_committee_votes", { year_or_slug: session, bill });
  // the session's roster gives each member's party for the roll calls; the page does not wait on it
  const roster = useTool("get_legislature", { year_or_slug: session });
  // a 1969-1996 bill's file (its sponsors and steps as the clerks' forms give them); the page does not wait on it
  const billFile = useTool("get_bill_file", { bill, year_or_slug: session });
  const hasFile = !!billFile.data?.result?.bill_files?.length;
  // the versions (the same call as the list of them below): a bill held only as introduced is titled from them
  const versions = useTool("get_bill_versions", { bill: bill.toUpperCase(), year_or_slug: session });
  const ownVersions: { session_slug: string; year: number; title: string | null; bill_title?: string | null }[] = (
    versions.data?.result?.versions ?? []
  ).filter((v: { session_slug: string }) => /^\d{4}$/.test(session) || v.session_slug === session);
  const label = billLabel(bill.toUpperCase());

  const head = (
    <p className="crumbs">
      <Link to="/sessions">Sessions</Link> ›{" "}
      <Link to={`/sessions/${encodeURIComponent(session)}`}>{sessionName({ slug: session })}</Link> › {label}
    </p>
  );
  if (votes.isPending || sponsors.isPending || act.isPending || committee.isPending)
    return (
      <div className="almanac" data-world="almanac">
        <div className="entry-run">{head}</div>
        <h1>{label}</h1>
        <Skeleton label={`Reading ${label}…`} rows={6} />
      </div>
    );
  const error = votes.error ?? sponsors.error ?? act.error ?? committee.error;
  if (error)
    return (
      <div className="almanac" data-world="almanac">
        <div className="entry-run">{head}</div>
        <h1>{label}</h1>
        <Failed
          what={label}
          error={error}
          retry={() => [votes, sponsors, act, committee].forEach((q) => q.error && q.refetch())}
        />
      </div>
    );

  const vs: Vote[] = votes.data?.result?.floor_votes ?? [];
  const ss: Sponsor[] = sponsors.data?.result?.sponsors ?? [];
  // a roll call the minutes file under this bill's heading but whose motion names another bill is left out
  const cs: CommitteeVote[] = (committee.data?.result?.votes ?? []).filter((v: CommitteeVote) => aboutBill(v, bill));
  // the session's year beside the bill's number, so the tab's title tells one year's HB 2001 from another's
  const year: number | undefined = roster.data?.result?.sessions?.[0]?.session?.year ?? ownVersions[0]?.year;
  const parties = roster.data?.result?.sessions?.[0]?.members
    ? partiesOf(roster.data.result.sessions[0].members)
    : undefined;
  const a = act.data?.result;
  const enacted = a && !a.vetoed ? a : null;
  const vetoed: any[] = a?.vetoed ?? [];
  // the Senate index's short title ("state board of optometry"), else the journal's, else the act's subject
  const index = indexTitle(ss.find((s) => s.title)?.title ?? "");
  const title = index.now
    ? cap(index.now)
    : index.title
      ? cap(index.title)
      : (vs.find((v) => v.title)?.title ??
        (enacted?.subject ? quiet(enacted.subject) : null) ??
        versionTitle(ownVersions));
  // the words other bills on the subject are found by: the current short title's first clause
  const subject = subjectQuery(index.now ?? index.title ?? title);
  // a not-found caveat only says the tool had nothing; the page says that in its own words below
  const caveats = [
    // the act's item veto: parts of it never became law
    ...(enacted ? (act.data?.caveats ?? []).filter((c: any) => c.code === "item_veto") : []),
    ...(votes.data?.caveats ?? []),
    ...(ss.length ? (sponsors.data?.caveats ?? []) : []),
    ...(cs.length ? (committee.data?.caveats ?? []) : []),
  ].filter((c: any) => c.code !== "not_found");

  const prime = ss.find((x) => x.role === "prime");
  const finding = billFinding({
    act: enacted
      ? {
          // the act by its chapter: the bill's own number is the page's title
          label:
            enacted.chapter && !/-/.test(enacted.chapter)
              ? actLabel({ ...enacted, bill: null, act_section: null })
              : actLabel(enacted),
          signed: enacted.signed_date,
          withoutSignature: !!enacted.without_signature,
          overridden: !!enacted.over_veto || overridden(vs, billFile.data?.result?.bill_files),
        }
      : null,
    vetoDates: vetoed.map((v) => printedDay(v.date)),
    vetoedSectionCount: enacted?.item_vetoed?.length ? vetoedSections(enacted.item_vetoed) : 0,
    rollCalls: vs.length,
    fileVeto: fileVeto(billFile.data?.result?.bill_files),
    // only once the roster is read: its session row holds the sine die
    pending:
      !roster.isPending && year != null && year >= THIS_YEAR && !roster.data?.result?.sessions?.[0]?.session?.sine_die,
  });
  const cells: [string, React.ReactNode][] = [];
  // the act and the veto are links from the figure itself, so the record under the opening need not repeat them
  const struck = enacted?.item_vetoed?.length ? vetoedSections(enacted.item_vetoed) : 0;
  cells.push([
    "Became",
    enacted ? (
      <>
        <Link to={actHref(enacted)}>Ch. {enacted.chapter}</Link>
        <small>
          Laws {enacted.year}
          {/* signed with sections struck: those sections never became law */}
          {struck > 0 && (
            <>
              {", "}
              <Link to={vetoHref(enacted.session_slug, enacted.bill ?? bill)}>
                {struck === 1 ? "one section" : `${num(struck)} sections`} vetoed
              </Link>
            </>
          )}
        </small>
      </>
    ) : vetoed.length ? (
      <Link key="v" to={vetoHref(vetoed[0].session_slug, vetoed[0].bill)}>
        Vetoed
      </Link>
    ) : fileVeto(billFile.data?.result?.bill_files) ? (
      <>
        Vetoed
        <small>by its bill file; no veto letter held</small>
      </>
    ) : (
      <>
        None held
        <small>no act or veto</small>
      </>
    ),
  ]);
  if (enacted?.signed_date || enacted?.without_signature)
    cells.push([
      "Signed",
      enacted.without_signature ? (
        <>
          Unsigned
          <small>law without the governor's signature</small>
        </>
      ) : (
        <Dated key="s" iso={enacted.signed_date} />
      ),
    ]);
  if (!enacted && vetoed[0]?.date)
    cells.push(["Vetoed on", <Dated key="v" iso={printedDay(vetoed[0].date) ?? vetoed[0].date} />]);
  if (enacted?.effective_date) cells.push(["Effective", <Dated key="e" iso={enacted.effective_date} />]);
  if (prime) cells.push(["Prime sponsor", prime.member ?? quiet(prime.printed)]);
  // before 1997 no sponsor list is held, so a count of none would say less than it seems
  if (ss.length || sponsorsHeld(session)) cells.push(["Sponsors", num(ss.length)]);
  // the committee votes' count is in the contents beside the vitals, which keeps them one row of six
  cells.push(["Floor roll calls", num(vs.length)]);

  return (
    <div className="almanac bill-page" data-world="almanac">
      <div className="entry-run">{head}</div>
      <div className="entry">
        <div className="entry-main">
          <h1>
            {label}
            {year && (
              <>
                {" "}
                <span className="entry-year">{year}</span>
              </>
            )}
          </h1>
          {title && <p className="entry-subject">{title}</p>}
          <NarrowWarnings caveats={caveats} />
          <p className="entry-finding">{finding}</p>
          <dl className="vitals">
            {cells.map(([k, v]) => (
              <div key={k}>
                <dt>{k}</dt>
                <dd>{v}</dd>
              </div>
            ))}
          </dl>
          <NarrowNotes caveats={caveats} />
        </div>
        <aside className="entry-side" aria-label="Notes and contents">
          <div className="entry-caveats-wide">
            <Caveats caveats={caveats} inline />
          </div>
          <nav className="entry-contents" aria-label="On this page">
            {hasFile && <a href="#bill-file">The bill file</a>}
            <a href="#committee-votes">
              Committee votes <span className="tab-count">{num(cs.length)}</span>
            </a>
            <a href="#floor-votes">
              Floor votes <span className="tab-count">{num(vs.length)}</span>
            </a>
          </nav>
        </aside>
      </div>
      <section className="entry-record" aria-label="The record">
        <dl className="kv">
          <dt>Sponsors</dt>
          <dd>
            {ss.length ? (
              <SponsorLine sponsors={ss} />
            ) : (
              <span className="muted">
                {sponsorsHeld(session) ? (
                  "none held"
                ) : hasFile ? (
                  <>
                    as printed in <a href="#bill-file">the bill file</a>
                  </>
                ) : (
                  "not held before 1997"
                )}
              </span>
            )}
          </dd>
          {subject && (
            <>
              <dt>Same subject</dt>
              <dd>
                <Link to={`/search?q=${encodeURIComponent(subject)}&kind=bills`}>
                  Bills titled “{subject}”, every session since 1997
                </Link>
              </dd>
            </>
          )}
          <FiscalEstimateRow session={session} bill={bill.toUpperCase()} />
          {index.now && index.title && (
            <>
              <dt>Introduced as</dt>
              <dd>
                {cap(index.title)}
                <span className="muted small"> (an amendment changed its subject)</span>
              </dd>
            </>
          )}
          {index.note && (
            <>
              <dt>Related bills</dt>
              <dd>
                {noteParts(index.note).map((p, i) =>
                  typeof p === "string" ? (
                    <Fragment key={i}>{p}</Fragment>
                  ) : "chapter" in p ? (
                    // the Senate's index writes a bill's chapter after it: the act the related bill became
                    <Link key={i} to={actHref({ year: year ?? 0, session_slug: session, chapter: p.chapter })}>
                      {p.label}
                    </Link>
                  ) : (
                    <Link key={i} to={billHref(session, p.bill)}>
                      {p.label}
                    </Link>
                  ),
                )}
                <span className="muted small">
                  {" "}
                  (the Senate's index of bills{noteCut(index.note) ? ", its line cut short" : ""})
                </span>
              </dd>
            </>
          )}
        </dl>
      </section>

      <BillFile session={session} bill={bill} label={label} />
      <BillVersions session={session} bill={bill.toUpperCase()} />
      <FactSheets session={session} bill={bill.toUpperCase()} label={label} />
      <FiscalNotes session={session} bill={bill.toUpperCase()} label={label} />
      <Amendments
        session={session}
        bill={bill.toUpperCase()}
        label={label}
        members={roster.data?.result?.sessions?.[0]?.members}
      />

      <section className="card" id="committee-votes">
        <h2>
          Committee votes <span className="muted">({num(cs.length)})</span>
        </h2>
        {cs.length ? (
          <>
            <p className="muted small">
              {cs.some((c) => c.votes)
                ? "In the order taken. A roll call from azleg.gov's bill status pages (1997 to 2002) names each member's vote; its committee is named from the minutes filed under the code it printed, or stays that code (GES, CANR) where no minutes name it. The committee minutes give the count only."
                : "In the order taken. The record gives the count, not how each member voted."}
              {cs.some((c) => fromReport(c.notes)) &&
                " A House roll call from 2023 to 2025 is read from the committee's report, a scanned page read by machine (OCR), which gives the motion's label and the count but not its words."}
            </p>
            <div className="table-wrap">
              <CommitteeVoteTable votes={cs} />
            </div>
          </>
        ) : (
          <p className="muted">
            No committee vote on {label} is held. They come from committee minutes saved by the Wayback Machine, which
            cover about 1997 to 2016, and from the committees' records of 2023 to 2025 (in 2023, only some House
            committees). A bill from 2017 to 2022 or from 2026 shows none even where a committee heard it.
          </p>
        )}
      </section>

      <section className="card" id="floor-votes">
        <h2>
          Floor votes <span className="muted">({num(vs.length)})</span>
        </h2>
        {vs.length ? (
          <>
            <p className="muted small">In the order taken. Open one for the names on each side.</p>
            <div className="rollcalls">
              {vs.map((v, i) => (
                <RollCall key={i} v={v} parties={parties} />
              ))}
            </div>
          </>
        ) : (
          // the years the index holds roll calls for, each chamber's, from its coverage
          <p className="muted">
            No floor roll call on {label} is held.
            {floorYears && (
              <>
                {" "}
                The index holds roll calls for {floorYearsWords(floorYears)} (from 1997 until the journals begin,
                azleg.gov's bill status pages: third and final readings, and the Committee of the Whole's votes and
                motions to amend; then the journals), and not every vote is a roll call.
              </>
            )}
          </p>
        )}
      </section>
    </div>
  );
}
