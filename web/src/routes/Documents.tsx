// Printed documents read whole: a veto letter, a governor's message; and the ballot measures by year.
import { Pamphlet, pamphletYear } from "../components/Pamphlet.tsx";
import { Fragment, useState } from "react";
import { Failed, FailedInline } from "../components/Failed.tsx";
import { Link, Navigate, useParams, useSearchParams } from "react-router";
import { useTool } from "../api.ts";
import { Coverage, EnvelopeView } from "../components/Envelope.tsx";
import { Entry, dayVital, type Vital } from "../components/Entry.tsx";
import {
  Citation,
  OcrText,
  actHref,
  actLabel,
  lawText,
  messageTitle,
  quiet,
  summaryText,
} from "../components/Text.tsx";
import {
  ElectionTable,
  MeasureSource,
  unofficialSourceWords,
  MeasureTable,
  UNREAD,
  alsoPrintedWords,
  descriptionByOcr,
  electionYear,
  isSpecial,
  measureKind,
  propositionMatches,
  atElection,
  misreadNumber,
  misreadWords,
  measureWords,
  scopeRereadNote,
  votesFrom,
  voterProtected,
  yesShare,
  type Measure,
  keptOffWords,
} from "../components/Measures.tsx";
import {
  isUnofficial,
  num,
  printedDate,
  printedDay,
  sessionName,
  signedWithLetter,
  unofficialWords,
  voteDate,
} from "../format.ts";
import { Skeleton } from "../components/Skeleton.tsx";
import { VetoedItemsList } from "../components/ItemVetoes.tsx";
import { MeasuresPlot } from "../components/MeasuresPlot.tsx";
import { BillVotes, billHref, billLabel, subjectQuery } from "../components/Votes.tsx";

/** Whether every letter held for a bill is an item veto: the Governor signed the bill and struck parts of it, so the
 *  bill is law, unlike a bill vetoed whole. */
export function itemVetoOnly(vetoes: { line_item?: boolean | null; kind?: string | null }[]): boolean {
  const letters = vetoes.filter((v) => !isPrintedBill(v));
  return letters.length > 0 && letters.every((v) => v.line_item === true);
}

/** A vetoed bill the session laws print in full (to 1971) comes as a row of its own, with no letter, date or text. */
export const isPrintedBill = (v: { kind?: string | null } | undefined) => v?.kind === "bill_printed";

/** The rows a list of vetoes shows: a printed bill's row only where no letter or journal entry of the bill is held,
 *  so a bill vetoed by letter and printed too is listed once. */
export function vetoRows<V extends { kind?: string | null; bill?: string | null; session_slug?: string | null }>(
  vetoes: V[],
): V[] {
  const key = (v: V) => `${v.session_slug ?? ""}|${v.bill ?? ""}`;
  const held = new Set(vetoes.filter((v) => !isPrintedBill(v) && v.bill).map(key));
  return vetoes.filter((v) => !isPrintedBill(v) || !held.has(key(v)));
}

/** The index's note on veto letters ends by saying a vetoed bill is law only if passed over the veto. That is about a
 *  bill vetoed whole; on an item veto's page, where the bill was signed, the sentence is left out. */
export function itemVetoNotes<C extends { text: string }>(caveats: C[]): C[] {
  return caveats.map((c) => ({
    ...c,
    text: c.text.replace(/ A vetoed bill is law only if the legislature passed it over the veto;[^.]*\./, ""),
  }));
}

/** A letter's salutation as the index holds it ("Dear Secretary Mahoney") as whom it was written to. */
export function addressedTo(addressee: string | null | undefined): string | null {
  const who = addressee
    ?.replace(/^Dear\s+/i, "")
    .replace(/[:,]\s*$/, "")
    .trim();
  return who ? `to ${who}` : null;
}

/** An item veto's page says first that the bill became law, and links the act where the index holds it. */
function SignedWithItemsVetoed({
  session,
  bill,
  label,
  dates,
}: {
  session: string;
  bill: string;
  label: string;
  /** the letters' printed dates */
  dates: (string | null | undefined)[];
}) {
  const act = useTool("get_act", { year_or_slug: session, bill });
  const a = act.data?.result;
  // the act is found by the bill number read off the letter: its signing beside the letter's date bears that out
  if (a?.chapter && !dates.some((d) => signedWithLetter(d, a.signed_date)))
    return (
      <p className="lede">
        The Governor signed the bill this letter names and vetoed items in it. The letter is filed under {label}, a
        number read from the scan; the act with that bill number is <Link to={actHref(a)}>{actLabel(a)}</Link>
        {a.signed_date ? `, signed ${voteDate(a.signed_date)}` : ""}, so read the letter to see which bill it names.
      </p>
    );
  const lede = (
    <p className="lede">
      The Governor signed {label} and vetoed items in it; the rest became law
      {a?.chapter ? (
        <>
          {" "}
          as <Link to={actHref(a)}>{actLabel(a)}</Link>
        </>
      ) : act.error ? (
        // a failed read of the act is said, not taken for no act
        <>
          {" "}
          (<FailedInline what="the act it became" retry={() => act.refetch()} />)
        </>
      ) : null}
      .{" "}
      {a?.item_vetoed?.length > 0
        ? "The sections it struck, as the index reads them from the letter and the printed act:"
        : "The letter below names what was struck."}
    </p>
  );
  return a?.item_vetoed?.length > 0 ? (
    <>
      {lede}
      <VetoedItemsList items={a.item_vetoed} />
    </>
  ) : (
    lede
  );
}

/** A veto in a sentence: who vetoed it when, and to whom the letter went; an item veto says the rest was signed. */
export function vetoFinding(
  v: { date?: string | null; addressee?: string | null; kind?: string | null } | undefined,
  items: boolean,
): string | null {
  if (!v) return null;
  const day = v.date ? (voteDate(printedDay(v.date) ?? v.date) ?? printedDate(v.date)) : null;
  const what = items ? "The governor struck items of it and signed the rest" : "The governor vetoed it";
  const to = addressedTo(v.addressee);
  if (v.kind === "journal") return `${what}${day ? ` on ${day}` : ""}; only the journal's history of bills records it.`;
  if (isPrintedBill(v)) return `${what}; no letter of it is held, but the session laws print the bill in full.`;
  return `${what}${day ? ` on ${day}` : ""}${to ? `, in a letter ${to}` : ""}.`;
}

export function Veto() {
  const { session = "", bill = "" } = useParams();
  const res = useTool("get_vetoes", { year_or_slug: session, bill, include_text: true });
  // the route keeps the bill as typed ("hb2001"); the page prints it as the journals do
  const label = billLabel(bill.toUpperCase());
  if (res.isPending) return <Skeleton label={`Reading the veto of ${label}…`} shape="text" heading />;
  if (res.error) return <Failed what={`the veto of ${label}`} error={res.error} retry={() => res.refetch()} />;
  const vetoes = res.data.result?.vetoes ?? [];
  const items = itemVetoOnly(vetoes);
  // the letter (or the journal's entry) leads; a bill printed in full has no date, addressee or text of its own
  const letters = vetoes.filter((v: any) => !isPrintedBill(v));
  const printed = vetoes.find(isPrintedBill);
  const lead = letters[0] ?? printed;
  const title = vetoes.flatMap((v: any) => v.summaries ?? [])[0]?.title;
  // a not-found caveat only says the tool had nothing; the page says that in its own words below
  const env = !vetoes.length
    ? { ...res.data, caveats: (res.data.caveats ?? []).filter((c: any) => c.code !== "not_found") }
    : items
      ? { ...res.data, caveats: itemVetoNotes(res.data.caveats ?? []) }
      : res.data;
  return (
    <div>
      <Entry
        run={
          <p className="crumbs">
            <Link to="/sessions">Sessions</Link> ›{" "}
            <Link to={`/sessions/${encodeURIComponent(session)}?tab=vetoes`}>{sessionName({ slug: session })}</Link> ›
            Vetoes › <Link to={billHref(session, bill)}>{label}</Link>
          </p>
        }
        title={`${items ? "Item veto" : "Veto"} of ${label}`}
        titleKey={vetoes[0]?.year}
        subject={title ? title.charAt(0).toUpperCase() + title.slice(1) : null}
        finding={vetoFinding(lead, !!items)}
        vitals={
          lead
            ? [
                dayVital("Dated", printedDay(lead.date) ?? lead.date),
                {
                  label: "Addressed to",
                  value: addressedTo(lead.addressee)?.replace(/^to /, "") ?? null,
                },
                // the governor who signed the letter, as read under it (builds from 2026-12-05)
                {
                  label: "Signed by",
                  value: lead.signer ?? null,
                  note: lead.signer ? "as read under the letter" : undefined,
                },
                {
                  label: "Kind",
                  value: lead.kind === "journal" ? "Journal" : isPrintedBill(lead) ? "Bill printed" : "Letter",
                  note:
                    lead.kind === "journal" || isPrintedBill(lead)
                      ? "no letter held"
                      : printed
                        ? "the bill printed too"
                        : undefined,
                },
                { label: "Items", value: items ? "Struck" : "Whole bill" },
                // a printed bill's row names the bill's place in the volume, not pages of a letter
                { label: "Pages", value: !isPrintedBill(lead) && lead.pages?.length ? num(lead.pages.length) : null },
              ]
            : undefined
        }
        caveats={env.caveats}
      />
      {subjectQuery(title) && (
        <p className="small">
          <Link to={`/search?q=${encodeURIComponent(subjectQuery(title)!)}&kind=bills`}>
            Bills titled “{subjectQuery(title)}”, every session since 1997
          </Link>
        </p>
      )}
      {items && (
        <SignedWithItemsVetoed session={session} bill={bill} label={label} dates={vetoes.map((v: any) => v.date)} />
      )}
      <>
        {vetoes.length === 0 && (
          <p className="muted">
            No veto of {label} is held for {/^\d{4}$/.test(session) ? session : `the ${sessionName({ slug: session })}`}
            . The session's vetoes are listed on{" "}
            <Link to={`/sessions/${encodeURIComponent(session)}?tab=vetoes`}>its page</Link>, and{" "}
            <Link to={billHref(session, bill)}>{label}'s page</Link> holds its sponsors, its votes and what became of
            it.
          </p>
        )}
        {letters.map((v: any, i: number) => (
          <div key={i}>
            {/* the governor's letter is what a reader opens a veto for; the staff's summary of the bill follows it */}
            <section className="card">
              <h2>
                The governor's letter{" "}
                <span className="muted small">
                  (
                  {[printedDate(v.date), addressedTo(v.addressee), v.signer ? `signed ${v.signer}` : null]
                    .filter(Boolean)
                    .join(", ")}
                  )
                </span>
              </h2>
              {v.line_item && <p className="flag">an item veto: the rest of the bill was signed</p>}
              <OcrText text={v.text ?? ""} reflow />
              {v.citations?.map((c: string) => (
                <Citation key={c} text={c} />
              ))}
            </section>
            {v.summaries?.length > 0 && (
              <section className="card">
                {/* an item veto signed the rest of the bill: it became law, less the items struck */}
                <h2>{v.line_item ? "What the bill does" : "What the bill would have done"}</h2>
                {v.summaries.map((m: any, j: number) => (
                  <div key={j} className="summary">
                    <h3>
                      {m.chamber === "house" ? "House" : "Senate"}: {m.title}
                    </h3>
                    <p>{summaryText(m.text)}</p>
                  </div>
                ))}
              </section>
            )}
          </div>
        ))}
        {printed && (
          <section className="card">
            <h2>The bill as printed</h2>
            <p>
              The session laws of {printed.year} print the vetoed bill in full
              {letters.length ? " after the governor's letter" : ""}
              {printed.subject ? `, an act relating to ${printed.subject}` : ""}.
            </p>
          </section>
        )}
        {vetoes.length > 0 && <BillVotes session={session} bill={bill} />}
        <Coverage coverage={env.coverage} />
      </>
    </div>
  );
}

// 40,000 characters a part: 85 of the 90 messages held fit in one, the longest (82,166) in three
const PAGE = 40_000;

/** The words of a measure's popular name a bill's short title would share: "Arizona Medical Marijuana Act" is
 * "medical marijuana" (bills say "medical marijuana; …", not the act's name), so a leading "the" or "Arizona" and a
 * trailing "act", "initiative" or "amendment" go before the bills search is asked. */
export function measureQuery(subject: string | null | undefined): string | null {
  const trimmed = (subject ?? "")
    .replace(/^\s*(?:the\s+)?(?:arizona\s+)?/i, "")
    .replace(/\s+(?:act|initiative|amendment|measure)(?:\s+of\s+\d{4})?\s*$/i, "");
  return subjectQuery(trimmed);
}

/** "Part 2 of 3 (characters 40,001 to 80,000 of 82,166)": where a long message's part sits. */
export function partWords(offset: number, page: number, total: number) {
  const part = Math.floor(offset / page) + 1;
  const parts = Math.ceil(total / page);
  return `Part ${part} of ${parts} (characters ${num(offset + 1)} to ${num(Math.min(total, offset + page))} of ${num(total)})`;
}

export function Message() {
  const { session = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const offset = Number(params.get("offset") ?? 0);
  const res = useTool("get_governor_message", { year_or_slug: session, max_chars: PAGE, offset: offset || undefined });
  if (res.isPending) return <Skeleton label="Reading the governor's message…" shape="text" heading />;
  if (res.error) return <Failed what="the governor's message" error={res.error} retry={() => res.refetch()} />;
  const r = res.data.result;
  const total = r?.text_total_chars ?? 0;
  const pager = total > PAGE && (
    <div className="filters">
      {/* the part changes with the buttons, so a screen reader hears where it is */}
      <span className="muted small" role="status">
        {partWords(offset, PAGE, total)}
      </span>
      {offset > 0 && (
        <button onClick={() => setParams({ offset: String(Math.max(0, offset - PAGE)) })}>Previous</button>
      )}
      {offset + PAGE < total && <button onClick={() => setParams({ offset: String(offset + PAGE) })}>Next</button>}
    </div>
  );
  return (
    <div>
      <Entry
        run={
          <p className="crumbs">
            <Link to="/sessions">Sessions</Link> ›{" "}
            <Link to={`/sessions/${encodeURIComponent(session)}`}>{sessionName({ slug: session })}</Link> › Governor's
            message
          </p>
        }
        title={r ? messageTitle(r.title) : "Governor's message"}
        titleKey={r?.year}
        subject={r ? [quiet(r.governor), printedDate(r.date)].filter(Boolean).join(", ") || null : null}
        vitals={r ? messageVitals(r, total) : undefined}
        caveats={res.data.caveats}
      />
      <>
        {pager}
        {r && (
          <section className="card">
            <OcrText text={r.text ?? ""} reflow />
            {r.citations?.map((c: string) => (
              <Citation key={c} text={c} />
            ))}
          </section>
        )}
        {pager}
        <Coverage coverage={res.data.coverage} />
      </>
    </div>
  );
}

/** A message's figures. A session that heard several messages prints them in turn as one text, and the governor
 * and date are the first one's (2009: Napolitano's January address, then Brewer's in March), so they say so. */
export function messageVitals(r: any, total: number): Vital[] {
  const several = r.messages > 1;
  const first = several ? "the first message's" : null;
  // a governor the message does not name is the one who signed the session's acts
  const signed = r.governor_from === "session_signatures" ? "signed the session's acts" : null;
  return [
    { label: "Governor", value: quiet(r.governor), note: [first, signed].filter(Boolean).join("; ") || undefined },
    dayVital("Delivered", printedDay(r.date) ?? r.date, first),
    { label: "Length", value: total ? num(Math.round(total / 1000)) : null, note: "thousand characters" },
    {
      label: "Messages this session",
      value: several ? num(r.messages) : null,
      note: several ? "one after another below" : undefined,
    },
  ];
}

/** The measures' notes, the re-read list cut to the measures shown; the unofficial-count note only where an
 * unofficial count is shown, and the printed canvass's notes only where a canvassed measure is. */
export function scopedEnv(env: any, shown: Measure[], counted: Measure[] = shown) {
  // the overview names no measure's re-reading (shown is empty) but counts over every measure
  const counting = counted.filter(isUnofficial).length;
  const canvassed = counted.length > counting;
  const caveats = (env.caveats ?? [])
    .map((c: any) => {
      if (c.code === "unofficial_results") {
        if (!counting) return null;
        const these =
          counted.length === 1
            ? "This measure's figures are"
            : counting === counted.length
              ? `All ${num(counting)} measures here are`
              : `${num(counting)} of the ${num(counted.length)} measures here are`;
        return { ...c, text: c.text.replace(/^[\d,]+ of [\d,]+ measures are/, these) };
      }
      if (!canvassed && (c.code === "ocr_text" || c.code === "parser_recall")) return null;
      if (c.code !== "ocr_text") return c;
      const text = scopeRereadNote(c.text, shown);
      return text == null ? null : { ...c, text };
    })
    .filter(Boolean);
  return { ...env, caveats };
}

/** Words to look a measure up by: its number, its election, its subject and description. */
const haystack = (m: Measure) =>
  [
    m.number,
    m.election ?? "",
    electionYear(m),
    m.subject ?? "",
    m.description ? measureWords(m) : "",
    // its kind and protection, so "initiative" or "voter-protected" finds them
    measureKind(m) ?? "",
    voterProtected(m) ? "voter-protected voter protected proposition 105" : "",
  ]
    .join(" ")
    .toLowerCase();

/** Every election's measures at a glance, or those matching a lookup; one election in full. A proposition has a
 * page of its own (Proposition, below); an old ?number= link goes there. */
export function BallotMeasures() {
  const [params, setParams] = useSearchParams();
  const election = params.get("election");
  const year = params.get("year");
  const number = params.get("number");
  const q = params.get("q") ?? "";
  const [draft, setDraft] = useState(q);
  if (number && year) return <Navigate to={`/ballot-measures/${year}/${number}`} replace />;
  return (
    <MeasuresIndex election={election} number={number} q={q} draft={draft} setDraft={setDraft} setParams={setParams} />
  );
}

function MeasuresIndex({
  election,
  number,
  q,
  draft,
  setDraft,
  setParams,
}: {
  election: string | null;
  number: string | null;
  q: string;
  draft: string;
  setDraft: (s: string) => void;
  setParams: (p: Record<string, string>) => void;
}) {
  // one call for all 410 measures, cached; the views filter it
  const res = useTool("get_ballot_measures");
  const all: Measure[] = res.data?.result?.measures ?? [];
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = election
    ? all.filter((m) => (m.election ?? UNREAD) === election)
    : number
      ? all.filter((m) => String(m.number) === number)
      : words.length
        ? all.filter((m) => words.every((w) => haystack(m).includes(w)))
        : null;
  const title = election
    ? election === UNREAD
      ? "Measures whose election was not read"
      : `${election} election`
    : number
      ? `Proposition ${number}`
      : null;
  const years = all.map((m) => Number(/^\d{4}/.exec(m.election ?? "")?.[0])).filter(Boolean);
  const decades = [...new Set(years.map((y) => Math.floor(y / 10) * 10))].toSorted((a, b) => b - a);

  return (
    <div>
      {title && (
        <p className="crumbs muted">
          <Link to="/ballot-measures">Ballot measures</Link> › {title}
        </p>
      )}
      {title ? (
        <h1>{title}</h1>
      ) : (
        <Entry
          title="Ballot measures"
          titleKey={years.length ? `${Math.min(...years)}–${Math.max(...years)}` : undefined}
          subject="Propositions and their statewide votes, as the Session Laws print the election results, with the Secretary of State's canvass and Legislative Council's memo where those were used."
          vitals={
            all.length
              ? [
                  { label: "Measures", value: num(all.length) },
                  { label: "Passed", value: num(all.filter((m) => m.passed === true).length) },
                  { label: "Failed", value: num(all.filter((m) => m.passed === false).length) },
                  {
                    label: "No result read",
                    value: num(all.filter((m) => m.passed == null && m.not_on_ballot == null).length) || null,
                  },
                  {
                    label: "Kept off the ballot",
                    value: num(all.filter((m) => m.not_on_ballot != null).length) || null,
                  },
                  { label: "Elections", value: num(new Set(all.map((m) => m.election).filter(Boolean)).size) },
                ]
              : undefined
          }
        />
      )}
      {!title && (
        <>
          <p className="small">Look one up, or choose an election.</p>
          <form
            className="filters"
            role="search"
            onSubmit={(e) => {
              e.preventDefault();
              setParams(draft.trim() ? { q: draft.trim() } : {});
            }}
          >
            <input
              type="search"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              placeholder="A number, a year or words (201, 1998, minimum wage, initiative, voter-protected)"
              aria-label="Look up a ballot measure"
            />
            <button type="submit">Look up</button>
          </form>
          {!words.length && decades.length > 0 && (
            <nav className="contents small" aria-label="Elections by decade">
              <ul className="plain">
                {decades.map((d) => (
                  <li key={d}>
                    <a href={`#decade-${d}`}>{d}s</a>
                  </li>
                ))}
              </ul>
            </nav>
          )}
        </>
      )}
      {election === UNREAD && (
        <p className="small muted">
          The page of results these come from does not name the election; each row gives the year of the volume that
          prints it, which is the year after the election.
        </p>
      )}
      {res.isPending && <Skeleton label="Reading the measures…" shape="table" />}
      {res.error && <Failed what="the ballot measures" error={res.error} retry={() => res.refetch()} />}
      {res.data &&
        (shown ? (
          <EnvelopeView env={scopedEnv(res.data, shown)}>
            {words.length > 0 && (
              <p className="small muted" role="status">
                {shown.length === 0
                  ? `No measure matches “${q}”. Try a number alone, a year, or one word of its subject.`
                  : `${num(shown.length)} ${shown.length === 1 ? "measure matches" : "measures match"} “${q}”.`}
              </p>
            )}
            {shown.length > 0 && (
              <MeasureTable
                measures={shown}
                showElection={!election || election === UNREAD}
                caption={title ?? `Ballot measures matching “${q}”`}
              />
            )}
          </EnvelopeView>
        ) : (
          <EnvelopeView env={scopedEnv(res.data, [], all)}>
            <MeasuresPlot measures={all} />
            <ElectionTable measures={all} />
          </EnvelopeView>
        ))}
    </div>
  );
}

/** One proposition: how the vote went, what kind of measure it was, the act it became and the sections it
 * changed, and where its results are printed. */
export function Proposition() {
  const { year = "", number = "" } = useParams();
  const [params] = useSearchParams();
  // the measures with this number, a light call; the election's year picks this one, and its name where a special
  // election's measure is linked
  const res = useTool("get_ballot_measures", { number });
  const matches: Measure[] = propositionMatches(res.data?.result?.measures ?? [], year, params.get("election"));
  const elections = [...new Set(matches.map((m) => m.election).filter(Boolean))] as string[];
  // a special election's measure is titled by its election ("1950 Special"), as its link names it
  const when = matches.length && matches.every(isSpecial) && elections.length === 1 ? elections[0] : year;
  const title = `Proposition ${number} (${when})`;
  const one = matches.length === 1 ? matches[0] : null;
  const env = res.data ? scopedEnv(res.data, matches) : null;
  // a number no ballot had, a volume's misreading of another (1980's "800" for 300): the page of the one it is,
  // saying how the reader got there
  const real = misreadNumber(matches, number);
  if (real != null) {
    const to = new URLSearchParams({ printed: number });
    if (params.get("election")) to.set("election", params.get("election")!);
    return <Navigate to={`/ballot-measures/${year}/${real}?${to}`} replace />;
  }
  const printed = params.get("printed");
  const misread = printed && one ? misreadWords(one, printed) : null;
  return (
    <div>
      <Entry
        run={
          <p className="crumbs muted small">
            <Link to="/ballot-measures">Ballot measures</Link> ›{" "}
            {matches[0]?.election ? (
              <Link to={`/ballot-measures?election=${encodeURIComponent(matches[0].election)}`}>
                {matches[0].election}
              </Link>
            ) : (
              year
            )}{" "}
            › Proposition {number}
          </p>
        }
        title={`Proposition ${number}`}
        titleKey={when}
        // its name, under the title as an act's is; where two measures share the number, each card names its own
        subject={one?.subject}
        finding={one ? measureOutcome(one) : null}
        vitals={one ? measureVitals(one) : undefined}
        caveats={env?.caveats}
      />
      {res.isPending && <Skeleton label={`Reading ${title}…`} shape="text" />}
      {res.error && <Failed what={title} error={res.error} retry={() => res.refetch()} />}
      {res.data && (
        <>
          {matches.length === 0 ? (
            <p className="lede" role="status">
              No Proposition {number} is held for {year}.{" "}
              <Link to={`/ballot-measures?q=${encodeURIComponent(number)}`}>Every Proposition {number}</Link>, or{" "}
              <Link to={`/ballot-measures?q=${encodeURIComponent(year)}`}>the measures of {year}</Link>.
            </p>
          ) : (
            <>
              {misread && (
                <p className="small" role="status">
                  {misread}
                </p>
              )}
              {matches.length > 1 && elections.length > 1 && (
                <p className="small">
                  {year} had a Proposition {number} at {elections.length} elections:{" "}
                  {elections.map((e, i) => (
                    <span key={e}>
                      {i > 0 && (i === elections.length - 1 ? " and " : ", ")}
                      <Link to={`/ballot-measures/${year}/${number}?election=${encodeURIComponent(e)}`}>
                        the {e} election
                      </Link>
                    </span>
                  ))}
                  . {elections.length === 2 ? "Both are" : "All are"} below; each link shows one alone.
                </p>
              )}
              {matches.length > 1 && elections.length <= 1 && (
                <p className="small">
                  <span className="flag">more than one</span> The index holds {matches.length} measures numbered{" "}
                  {number} for {year}; they may be one measure printed twice, or two read under the same number.
                </p>
              )}
              {matches.map((m, i) => (
                <Fragment key={i}>
                  <PropositionDetail m={m} named={matches.length === 1} />
                  <Pamphlet year={pamphletYear(electionYear(m), isSpecial(m))} number={Number(m.number)} />
                </Fragment>
              ))}
            </>
          )}
          <Coverage coverage={env!.coverage} />
        </>
      )}
    </div>
  );
}

/** A measure's result in a sentence: passed or failed, the count, the election. */
export function measureOutcome(m: Measure) {
  const kept = keptOffWords(m);
  if (kept) return kept;
  const share = yesShare(m);
  const outcome = isUnofficial(m)
    ? unofficialWords(m.as_of, m.votes_source)
    : m.passed == null
      ? "The result is not read"
      : m.passed
        ? "Passed"
        : "Failed";
  const tally =
    m.yes != null && m.no != null
      ? `, ${num(m.yes)} to ${num(m.no)} (${share!.toFixed(1)}% yes)`
      : m.yes != null
        ? `, ${num(m.yes)} yes (the no count is not read)`
        : "";
  const at = atElection(m.election);
  return `${outcome}${tally}${at}.${isUnofficial(m) ? " No result is marked until the canvass." : ""}`;
}

const cap = (w: string) => w.charAt(0).toUpperCase() + w.slice(1);

/** A measure's kind as a vitals cell: the index's kind split at its comma ("Constitutional amendment" over
 * "referred by the Legislature"); without one, the phrase measureKind reads from its printed words, its noun as the
 * figure. */
export function kindVital(m: Parameters<typeof measureKind>[0]): Vital {
  if (m.kind) {
    const [head, ...rest] = m.kind.split(/,\s*/);
    return { label: "Kind", value: cap(head), note: rest.join(", ") || undefined };
  }
  const words = measureKind(m);
  if (!words) return { label: "Kind", value: "Not said", note: "in what was read" };
  const noun = /^an? (initiative|referendum)\b\s*(.*)$/i.exec(words);
  if (noun) return { label: "Kind", value: cap(noun[1]), note: noun[2] || undefined };
  const referred = /^Referred (by the Legislature)(?:, (.*))?$/.exec(words);
  if (referred)
    return { label: "Kind", value: "Referred", note: [referred[1], referred[2]].filter(Boolean).join(", ") };
  return { label: "Kind", value: words };
}

/** The opening's figures for one measure: its yes and no votes, its kind, and the statutes it changed. */
export function measureVitals(m: Measure): Vital[] {
  const share = yesShare(m);
  return [
    {
      label: "Yes",
      value: m.yes != null ? num(m.yes) : null,
      note: share != null ? `${share.toFixed(1)}%` : undefined,
    },
    { label: "No", value: m.no != null ? num(m.no) : null },
    kindVital(m),
    {
      label: "Statutes changed",
      value: m.act && m.act.changes > 0 ? num(m.act.changes) : null,
      note: voterProtected(m) ? "voter-protected" : "listed on its act's page",
    },
  ];
}

function PropositionDetail({ m, named }: { m: Measure; named: boolean }) {
  const kind = measureKind(m);
  return (
    <section className="card">
      {m.subject && !named && <p className="lede">{m.subject}</p>}
      {/* a measure alone on its page has its result in the opening */}
      {!named && <p className="proposition-outcome">{measureOutcome(m)}</p>}
      <dl className="facts">
        {!named && (
          <div>
            <dt>Kind of measure</dt>
            <dd>{kind ?? <span className="muted">not said in what was read</span>}</dd>
          </div>
        )}
        {/* the bills on the measure's subject, as an act's and a bill's page offer them */}
        {measureQuery(m.subject) && (
          <div>
            <dt>Same subject</dt>
            <dd>
              <Link to={`/search?q=${encodeURIComponent(measureQuery(m.subject)!)}&kind=bills`}>
                Bills titled “{measureQuery(m.subject)}”, every session since 1997
              </Link>
            </dd>
          </div>
        )}
        {m.referred_by && (
          <div>
            <dt>Sent to the ballot by</dt>
            <dd>{m.referred_by.label}</dd>
          </div>
        )}
        {m.act && (
          <div>
            <dt>In the Session Laws</dt>
            <dd>
              <Link to={actHref({ session_slug: m.session_slug, chapter: m.act.chapter, year: m.year })}>
                {m.act.chapter.startsWith("PROP-") ? `Its text, as printed in the ${m.year} volume` : m.act.label}
              </Link>
              {m.act.changes > 0 && (
                <span className="muted">
                  {" "}
                  ({m.act.changes === 1 ? "one change" : `${num(m.act.changes)} changes`} to the statutes, listed on its
                  page)
                </span>
              )}
            </dd>
          </div>
        )}
        {m.also_printed?.length ? (
          <div>
            <dt>Printed again</dt>
            <dd>{alsoPrintedWords(m.also_printed, m)}</dd>
          </div>
        ) : null}
        <div>
          <dt>Votes from</dt>
          <dd>
            {votesFrom(m.votes_source)}
            {/* the index's full note where it says more than the short name (a canvass, its link, a correction) */}
            {m.votes_source && !/^page OCR$/.test(m.votes_source) && (
              <div className="small muted">
                <MeasureSource
                  text={isUnofficial(m) ? unofficialSourceWords(m.votes_source, m.as_of) : m.votes_source}
                />
              </div>
            )}
          </dd>
        </div>
      </dl>
      {voterProtected(m) && (
        <p className="voter-protected">
          <strong>Voter-protected.</strong> Approved by the voters at or after the 1998 general election, so Proposition
          105 (1998) applies: the Legislature may amend it only by three-fourths of each house and only to further its
          purpose, and may not repeal it.
          {m.voter_protected_sections
            ? ` Legislative Council's list names ${m.voter_protected_sections === 1 ? "one section" : `${num(m.voter_protected_sections)} sections`} it protects; each says so in its history.`
            : " Each section it made says so in its history."}
        </p>
      )}
      {m.description && (
        <>
          <h2>What the ballot said</h2>
          <p>
            {/* a section or title it names opens that section's page */}
            {lawText(measureWords(m))}
            {descriptionByOcr(m) && (
              <span className="muted small"> (read by OCR from the printed results, so it may be garbled)</span>
            )}
          </p>
        </>
      )}
      {m.citations?.map((c) => (
        <Citation key={c} text={c} />
      ))}
    </section>
  );
}
